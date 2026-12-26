//! Stateful In-Memory Speculative Agent Daemon (`baifai serve`).
//!
//! Speaks newline-delimited JSON-RPC over stdin/stdout so agents and search harnesses can
//! keep modules hot in memory, `fork` ephemeral branches, and run `eval_candidates` tournaments
//! (typecheck + verification + fixed-suite VM replay + step-cost ranking)
//! in a single request without writing trial modules to disk.

use crate::agent::{
    affected_test_ids, apply_patch, graph, language_schema, query, PatchTransaction,
};
use crate::binary::{decode_module, encode_module, FileLock};
use crate::compiler::Compiler;
use crate::diagnostic::Diagnostic;
use crate::holes::extract_holes;
use crate::ir::{Module, NodeKind, Type, VerificationCert};
use crate::source::{module_to_source, symbolic_declaration};
use crate::verify::{refuted_diagnostics, verify_module, VerifyOptions};
use crate::vm::{run_tests, RuntimeValue, Vm, VmConfig};
use crate::wire::{decode_wire_value, hex_to_bytes, module_to_wire_json};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::cmp::Reverse;
use std::collections::BTreeMap;
use std::io::{BufRead, Write};
use std::path::Path;

type Seen = BTreeMap<String, [u8; 32]>;

#[derive(Default)]
pub struct DaemonState {
    pub workspaces: BTreeMap<String, Module>,
    /// For each workspace, what it last loaded or saved under a path. `save` replaces nothing else unasked.
    seen: BTreeMap<String, Seen>,
    guest: Option<Vec<u8>>,
}

impl DaemonState {
    pub fn new() -> Self {
        Self::default()
    }

    /// Pin a guest for an embedded session without a filesystem lookup.
    pub fn with_compiler(guest: Vec<u8>) -> Self {
        Self {
            guest: Some(guest),
            ..Self::default()
        }
    }

    fn compile(&self, module: &Module) -> Result<(Module, Value), Value> {
        let configured;
        let guest = if let Some(bytes) = &self.guest {
            bytes
        } else {
            configured =
                crate::selfhost::configured_compiler().map_err(|ds| json!({"diagnostics": ds}))?;
            &configured
        };
        crate::selfhost::compile_artifact(guest, module)
            .map(|(compiled, build)| (compiled, build.report))
            .map_err(|ds| json!({"diagnostics": ds}))
    }

    pub fn handle_request(&mut self, req: &Value) -> Value {
        let id = req.get("id").cloned().unwrap_or(Value::Null);
        let Some(method) = req.get("method").and_then(Value::as_str) else {
            return json!({
                "id": id,
                "ok": false,
                "error": {"code": "E_RPC", "message": "request missing 'method' string"}
            });
        };
        let params = req.get("params").cloned().unwrap_or_else(|| json!({}));

        match self.dispatch(method, &params) {
            Ok(result) => json!({
                "id": id,
                "ok": true,
                "result": result,
            }),
            Err(err_val) => json!({
                "id": id,
                "ok": false,
                "error": err_val,
            }),
        }
    }

    fn ws_name<'p>(&self, params: &'p Value) -> &'p str {
        params
            .get("workspace")
            .and_then(Value::as_str)
            .unwrap_or("main")
    }

    fn saw(&mut self, ws: &str, path: &str, bytes: &[u8]) {
        let seen = self.seen.entry(ws.to_owned()).or_default();
        seen.insert(path.to_owned(), digest(bytes));
    }

    fn get_ws(&self, name: &str) -> Result<&Module, Value> {
        self.workspaces.get(name).ok_or_else(|| {
            json!({
                "code": "E_WORKSPACE",
                "message": format!("unknown in-memory workspace '{name}'")
            })
        })
    }

    fn dispatch(&mut self, method: &str, params: &Value) -> Result<Value, Value> {
        match method {
            "schema" => Ok(language_schema()),

            "load" => {
                let ws = self.ws_name(params).to_owned();
                let path = params
                    .get("path")
                    .and_then(Value::as_str)
                    .ok_or_else(|| json!({"code": "E_RPC", "message": "load requires 'path'"}))?;
                let failed = |d| json!({"diagnostics": [d]});
                let bytes = std::fs::read(path)
                    .map_err(|e| failed(Diagnostic::error("E_IO", e.to_string())))?;
                let module = decode_module(&bytes).map_err(failed)?;
                let checked = Compiler::without_cache().compile_module(module, path);
                if !checked.success() {
                    return Err(checked.to_dict(false));
                }
                let m = checked.module.unwrap();
                let pid = m.program_id();
                let holes = checked.holes;
                let (total_proven, total_claimed) = (m.is_total_proven(), m.is_total_claimed());
                self.workspaces.insert(ws.clone(), m);
                self.saw(&ws, path, &bytes);
                Ok(json!({
                    "workspace": ws,
                    "program_id": pid,
                    "holes": holes,
                    "total_proven": total_proven,
                    "total_claimed": total_claimed,
                }))
            }

            "assemble" => {
                let ws = self.ws_name(params).to_owned();
                let wire = params.get("module").ok_or_else(
                    || json!({"code": "E_RPC", "message": "assemble requires 'module' wire JSON"}),
                )?;
                let module =
                    decode_wire_value(wire).map_err(|diags| json!({"diagnostics": diags}))?;
                let checked = Compiler::without_cache().compile_module(module, &ws);
                if !checked.success() {
                    return Err(checked.to_dict(false));
                }
                let (m, guest) = self.compile(checked.module.as_ref().unwrap())?;
                let pid = m.program_id();
                let holes = checked.holes;
                self.workspaces.insert(ws.clone(), m);
                Ok(json!({
                    "workspace": ws,
                    "program_id": pid,
                    "guest": guest,
                    "partial": !holes.is_empty(),
                    "holes": holes,
                }))
            }

            "fork" => {
                let src = params.get("from").and_then(Value::as_str).unwrap_or("main");
                let dst = params
                    .get("to")
                    .and_then(Value::as_str)
                    .ok_or_else(|| json!({"code": "E_RPC", "message": "fork requires 'to'"}))?;
                let cloned = self.get_ws(src)?.clone();
                let pid = cloned.program_id();
                let there = self.workspaces.get(dst).map(Module::program_id);
                if there.is_some_and(|other| other != pid) && !replaces(params) {
                    return Err(json!({
                        "code": "E_WORKSPACE",
                        "message": format!("workspace '{dst}' holds another program: fork to a new name, or pass \"replace\": true")
                    }));
                }
                self.workspaces.insert(dst.to_owned(), cloned);
                let seen = self.seen.get(src).cloned().unwrap_or_default();
                self.seen.insert(dst.to_owned(), seen);
                Ok(json!({
                    "from": src,
                    "to": dst,
                    "program_id": pid,
                }))
            }

            "source" => module_to_source(self.get_ws(self.ws_name(params))?)
                .map_err(|diags| json!({"diagnostics": diags})),

            "inspect" => {
                let m = self.get_ws(self.ws_name(params))?;
                Ok(module_to_wire_json(m))
            }

            "holes" => {
                let m = self.get_ws(self.ws_name(params))?;
                let holes = extract_holes(m).map_err(|d| json!({"diagnostics": [d]}))?;
                Ok(json!({
                    "program_id": m.program_id(),
                    "holes": holes,
                }))
            }

            "graph" => {
                let m = self.get_ws(self.ws_name(params))?;
                Ok(graph(m))
            }

            "query" => {
                let m = self.get_ws(self.ws_name(params))?;
                let target = params.get("target").and_then(Value::as_str).ok_or_else(
                    || json!({"code": "E_RPC", "message": "query requires 'target'"}),
                )?;
                query(m, target).map_err(|d| json!({"diagnostics": [d]}))
            }

            "patch" => {
                let ws = self.ws_name(params).to_owned();
                let base = self.get_ws(&ws)?.clone();
                let tx_val = params.get("transaction").ok_or_else(
                    || json!({"code": "E_RPC", "message": "patch requires 'transaction'"}),
                )?;
                let tx: PatchTransaction = serde_json::from_value(tx_val.clone())
                    .map_err(|e| json!({"code": "E_PATCH", "message": e.to_string()}))?;
                let (patched, touched) =
                    apply_patch(&base, &tx).map_err(|diags| json!({"diagnostics": diags}))?;
                let checked = Compiler::without_cache().compile_module(patched, &ws);
                if !checked.success() {
                    return Err(checked.to_dict(false));
                }
                let (m, guest) = self.compile(checked.module.as_ref().unwrap())?;
                let affected: Vec<String> = affected_test_ids(&m, &touched)
                    .into_iter()
                    .map(|id| id.to_hex())
                    .collect();
                let pid = m.program_id();
                let holes = checked.holes;
                self.workspaces.insert(ws.clone(), m);
                Ok(json!({
                    "workspace": ws,
                    "program_id": pid,
                    "guest": guest,
                    "partial": !holes.is_empty(),
                    "holes": holes,
                    "affected_tests": affected,
                }))
            }

            "verify" => {
                let ws = self.ws_name(params).to_owned();
                let mut m = self.get_ws(&ws)?.clone();
                let opts = VerifyOptions::default();
                let reports = verify_module(&mut m, &opts);
                let refuted = refuted_diagnostics(&reports);
                let ok = refuted.is_empty();
                self.workspaces.insert(ws, m);
                Ok(json!({
                    "success": ok,
                    "reports": reports,
                    "diagnostics": refuted,
                }))
            }

            "run" => {
                let m = self.get_ws(self.ws_name(params))?;
                let allow_io = params
                    .get("allow_io")
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
                let allow_partial = params
                    .get("allow_partial")
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
                let record_trace = params
                    .get("trace")
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
                let mut cfg = VmConfig::pure_default().with_io(allow_io);
                cfg.allow_partial = allow_partial;
                cfg.record_trace = record_trace;
                let tests = run_tests(m, &cfg);
                let passed = tests.iter().all(|t| t.passed());
                Ok(json!({
                    "success": passed,
                    "tests": tests,
                }))
            }

            "call_export" => call_export(self.get_ws(self.ws_name(params))?, params),

            "eval_candidates" => evaluate_candidates(self.get_ws(self.ws_name(params))?, params),

            "save" => {
                let ws = self.ws_name(params);
                let path = params
                    .get("path")
                    .and_then(Value::as_str)
                    .ok_or_else(|| json!({"code": "E_RPC", "message": "save requires 'path'"}))?;
                let (m, guest) = self.compile(self.get_ws(ws)?)?;
                let failed = |d| json!({"diagnostics": [d]});
                let bytes = encode_module(&m).map_err(failed)?;
                let lock = FileLock::take(Path::new(path)).map_err(failed)?;
                if let (Ok(now), false) = (std::fs::read(path), replaces(params)) {
                    let last = self.seen.get(ws).and_then(|seen| seen.get(path));
                    if now != bytes && last != Some(&digest(&now)) {
                        return Err(json!({
                            "code": "E_STALE",
                            "message": format!("'{path}' is not what this workspace last loaded or saved there: load it and patch again, or pass \"replace\": true")
                        }));
                    }
                }
                lock.write(&bytes).map_err(failed)?;
                self.saw(ws, path, &bytes);
                Ok(json!({
                    "workspace": ws,
                    "path": path,
                    "guest": guest,
                    "program_id": m.program_id(),
                }))
            }

            "evolve_report" => {
                let ws = self.ws_name(params);
                let m = self.get_ws(ws)?;
                let encoded =
                    crate::binary::encode_module(m).map_err(|d| json!({"diagnostics": [d]}))?;
                let submitter = params
                    .get("submitter_id")
                    .and_then(Value::as_str)
                    .unwrap_or("daemon-agent");
                let assessment: crate::evolve::FrictionAssessment = params
                    .get("assessment")
                    .cloned()
                    .map(serde_json::from_value)
                    .transpose()
                    .map_err(|e| json!({"code": "E_RPC", "message": e.to_string()}))?
                    .unwrap_or_default();
                let session = crate::evolve::SessionTelemetry {
                    strain_id: params
                        .get("strain_id")
                        .and_then(Value::as_str)
                        .unwrap_or("main@2.0.0")
                        .to_owned(),
                    ..Default::default()
                };
                let receipt = crate::evolve::build_verified_receipt(
                    &encoded,
                    &session,
                    submitter,
                    assessment,
                    &Default::default(),
                )
                .map_err(|diags| json!({"diagnostics": diags}))?;
                Ok(serde_json::to_value(receipt).unwrap())
            }

            other => Err(json!({
                "code": "E_RPC_METHOD",
                "message": format!("unknown daemon method '{other}'")
            })),
        }
    }
}

fn digest(bytes: &[u8]) -> [u8; 32] {
    Sha256::digest(bytes).into()
}

/// The request may overwrite what somebody else has put there.
fn replaces(params: &Value) -> bool {
    params["replace"].as_bool().unwrap_or(false)
}

// Test hashes change when a callee changes. Compare the actual tests with
// named calls restored, including all assertions, mocks, and capabilities.
fn test_suite(module: &Module) -> Vec<String> {
    let mut suite: Vec<_> = module
        .nodes
        .values()
        .filter(|n| n.kind == NodeKind::Test)
        .map(|n| symbolic_declaration(module, n).to_string())
        .collect();
    suite.sort();
    suite
}

// Candidate edits may implement goals, but may not replace a named
// specification with a weaker one, or drop a hole by removing its API.
fn goals(module: &Module) -> BTreeMap<&str, Value> {
    module
        .aliases
        .iter()
        .filter_map(|(alias, id)| {
            let node = &module.nodes[id];
            if node.kind != NodeKind::Fn
                || (!node.has_holes() && node.pre.is_none() && node.post.is_none())
            {
                return None;
            }
            Some((alias.as_str(), signature(module, node)))
        })
        .collect()
}

fn signature(module: &Module, node: &crate::ir::Node) -> Value {
    let mut decl = symbolic_declaration(module, node);
    decl.as_object_mut()
        .unwrap()
        .retain(|key, _| matches!(key.as_str(), "k" | "in" | "out" | "pre" | "post" | "eff"));
    decl
}

fn evaluate_candidates(base: &Module, params: &Value) -> Result<Value, Value> {
    let candidates = params["candidates"].as_array().ok_or_else(
        || json!({"code":"E_RPC","message":"eval_candidates requires a candidates array"}),
    )?;
    let require_proven = params["require_proven"].as_bool().unwrap_or(false);
    let verify = require_proven || params["verify"].as_bool().unwrap_or(true);
    let allow_partial = params["allow_partial"].as_bool().unwrap_or(false);
    let opts = verify.then(VerifyOptions::strict_total);
    let config = VmConfig {
        allow_partial,
        ..VmConfig::pure_default()
    };
    let suite = test_suite(base);
    let goals = goals(base);
    let base_id = base.program_id();
    let mut scored = Vec::with_capacity(candidates.len());
    for (index, candidate) in candidates.iter().enumerate() {
        let checked = (|| {
            if !candidate.is_object() {
                return Err(json!({"error":"expected a transaction object"}));
            }
            let tx: PatchTransaction = serde_json::from_value(candidate.clone())
                .map_err(|e| json!({"error":e.to_string()}))?;
            let (patched, _) = apply_patch(base, &tx).map_err(|ds| json!({"diagnostics":ds}))?;
            let check = Compiler::without_cache().compile_module(patched, "candidate");
            if !check.success() {
                return Err(json!({"diagnostics":check.diagnostics}));
            }
            Ok(check.module.unwrap())
        })();
        let mut m = match checked {
            Ok(m) => m,
            Err(mut error) => {
                error["candidate_index"] = json!(index);
                error["valid"] = json!(false);
                error["eligible"] = json!(false);
                scored.push((None, index, error));
                continue;
            }
        };
        let complete = !m.has_holes();
        let unchanged = test_suite(&m) == suite;
        let preserves_goals = goals.iter().all(|(name, want)| {
            m.aliases
                .get(*name)
                .is_some_and(|id| signature(&m, &m.nodes[id]) == *want)
        });
        let reports = opts
            .as_ref()
            .map(|opt| verify_module(&mut m, opt))
            .unwrap_or_default();
        let proven = reports
            .iter()
            .filter(|r| matches!(r.certificate, VerificationCert::Proven { .. }))
            .count();
        let clean = !reports
            .iter()
            .any(|r| matches!(r.certificate, VerificationCert::Refuted { .. }));
        let unproven = m.nodes.values().filter(|n| n.kind == NodeKind::Fn).count() - proven;
        let tests = if unchanged {
            run_tests(&m, &config)
        } else {
            Vec::new()
        };
        let passed = !tests.is_empty() && tests.iter().all(|t| t.passed());
        let steps: usize = tests.iter().map(|t| t.steps).sum();
        let contracts: usize = tests.iter().map(|t| t.contract_steps).sum();
        let mut rejected = Vec::new();
        if !complete && !allow_partial {
            rejected.push("partial");
        }
        if !clean {
            rejected.push("refuted");
        }
        if require_proven && unproven != 0 {
            rejected.push("unproven");
        }
        if !preserves_goals {
            rejected.push("changed_goal");
        }
        if !unchanged {
            rejected.push("changed_tests");
        } else if suite.is_empty() {
            rejected.push("no_tests");
        } else if !passed {
            rejected.push("failed_tests");
        }
        let eligible = rejected.is_empty();
        // Extra trivial proved functions must not buy a candidate a higher rank.
        let rank = (
            eligible,
            complete,
            Reverse(if verify { unproven } else { 0 }),
            Reverse(steps + contracts),
            Reverse(m.nodes.len()),
        );
        scored.push((
            Some(rank),
            index,
            json!({
                "candidate_index":index,"valid":true,"eligible":eligible,"rejected":rejected,
                "complete":complete,"program_id":m.program_id(),"proven_functions":proven,
                "verify_clean":clean,"verification_run":verify,"all_tests_passed":passed,
                "total_steps":steps,"contract_steps":contracts,"verification":reports,"tests":tests
            }),
        ));
    }
    scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
    let best = scored
        .first()
        .and_then(|(rank, index, _)| rank.filter(|r| r.0).map(|_| *index));
    let transaction = best.map(|index| {
        let mut tx = candidates[index].clone();
        tx["base_program_id"] = json!(base_id);
        tx
    });
    let rankings: Vec<_> = scored.into_iter().map(|(_, _, v)| v).collect();
    Ok(
        json!({"base_program_id":base_id,"best_candidate_index":best,"best_transaction":transaction,"rankings":rankings}),
    )
}

/// Decode one scalar argument: `{"i64": n}`, `{"bool": b}`, `{"str": s}` or `{"bytes": hex}`.
fn scalar_arg(ty: &Type, arg: &Value) -> Option<RuntimeValue> {
    match ty {
        Type::I64 => arg.get("i64")?.as_i64().map(RuntimeValue::I64),
        Type::Bool => arg.get("bool")?.as_bool().map(RuntimeValue::Bool),
        Type::Str => Some(RuntimeValue::str(arg.get("str")?.as_str()?.to_owned())),
        Type::Bytes => hex_to_bytes(arg.get("bytes")?.as_str()?)
            .ok()
            .map(RuntimeValue::bytes),
        _ => None,
    }
}

/// Call one pure exported function of a loaded module with scalar arguments.
fn call_export(m: &Module, params: &Value) -> Result<Value, Value> {
    let fail = |message: String| json!({"code": "E_RPC", "message": message});
    let alias = params.get("alias").and_then(Value::as_str).unwrap_or("");
    let node = m
        .aliases
        .get(alias)
        .and_then(|id| m.nodes.get(id))
        .filter(|n| n.kind == NodeKind::Fn && n.effects.is_empty())
        .ok_or_else(|| fail(format!("no pure exported function '@{alias}'")))?;
    let args = params.get("args").and_then(Value::as_array);
    let args = args.map_or(&[][..], Vec::as_slice);
    let expected = node.params.len();
    if args.len() != expected {
        let got = args.len();
        return Err(fail(format!(
            "@{alias} takes {expected} arguments, got {got}"
        )));
    }
    let mut values = Vec::with_capacity(expected);
    for (i, (ty, arg)) in node.params.iter().zip(args).enumerate() {
        let value = scalar_arg(ty, arg)
            .ok_or_else(|| fail(format!("argument {i} of @{alias} must be {ty:?}")))?;
        values.push(value);
    }
    let mut cfg = VmConfig::pure_default();
    cfg.max_steps = 2_000_000;
    let value = Vm::new(m, cfg, None)
        .eval_function(node, values)
        .map_err(|d| json!({"diagnostics": [d]}))?;
    Ok(json!({"value": value.to_json()}))
}

pub fn run_stdio_daemon() -> std::io::Result<()> {
    let stdin = std::io::stdin();
    let mut stdout = std::io::stdout();
    let mut state = DaemonState::new();

    for line in stdin.lock().lines() {
        let line = line?;
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let resp = match serde_json::from_str::<Value>(trimmed) {
            Ok(req) => state.handle_request(&req),
            Err(e) => json!({
                "id": Value::Null,
                "ok": false,
                "error": {"code": "E_RPC_PARSE", "message": e.to_string()}
            }),
        };
        let encoded = serde_json::to_string(&resp).expect("serialize RPC response");
        writeln!(stdout, "{encoded}")?;
        stdout.flush()?;
    }
    Ok(())
}
