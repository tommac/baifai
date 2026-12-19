//! Stateful In-Memory Speculative Agent Daemon (`baifai serve`).
//!
//! Speaks newline-delimited JSON-RPC over stdin/stdout so agents and search harnesses can
//! keep modules hot in memory, `fork` ephemeral branches, and run `eval_candidates` tournaments
//! (typecheck + Tier-1/Tier-2 verification + incremental `affected_tests` + step-cost ranking)
//! in a single sub-millisecond call without disk roundtrips.

use crate::agent::{
    affected_test_ids, apply_patch, graph, language_schema, query, PatchTransaction,
};
use crate::binary::{read_module, write_module};
use crate::compiler::Compiler;
use crate::holes::extract_holes;
use crate::ir::{Module, VerificationCert};
use crate::verify::{refuted_diagnostics, verify_module, VerifyOptions};
use crate::vm::{run_selected_tests, run_tests, VmConfig};
use crate::wire::{decode_wire_value, module_to_wire_json};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::io::{BufRead, Write};
use std::path::Path;

#[derive(Default)]
pub struct DaemonState {
    pub workspaces: BTreeMap<String, Module>,
}

impl DaemonState {
    pub fn new() -> Self {
        Self::default()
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
                let module =
                    read_module(Path::new(path)).map_err(|d| json!({"diagnostics": [d]}))?;
                let checked = Compiler::without_cache().compile_module(module, path);
                if !checked.success() {
                    return Err(checked.to_dict(false));
                }
                let m = checked.module.unwrap();
                let pid = m.program_id();
                let holes = checked.holes;
                self.workspaces.insert(ws.clone(), m);
                Ok(json!({
                    "workspace": ws,
                    "program_id": pid,
                    "holes": holes,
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
                let m = checked.module.unwrap();
                let pid = m.program_id();
                let holes = checked.holes;
                self.workspaces.insert(ws.clone(), m);
                Ok(json!({
                    "workspace": ws,
                    "program_id": pid,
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
                self.workspaces.insert(dst.to_owned(), cloned);
                Ok(json!({
                    "from": src,
                    "to": dst,
                    "program_id": pid,
                }))
            }

            "inspect" => {
                let m = self.get_ws(self.ws_name(params))?;
                Ok(module_to_wire_json(m))
            }

            "holes" => {
                let m = self.get_ws(self.ws_name(params))?;
                Ok(json!({
                    "program_id": m.program_id(),
                    "holes": extract_holes(m),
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
                let m = checked.module.unwrap();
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

            "eval_candidates" => {
                let ws = self.ws_name(params);
                let base = self.get_ws(ws)?.clone();
                let cands = params
                    .get("candidates")
                    .and_then(Value::as_array)
                    .ok_or_else(|| {
                        json!({"code": "E_RPC", "message": "eval_candidates requires 'candidates' array"})
                    })?;
                let do_verify = params
                    .get("verify")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                let allow_partial = params
                    .get("allow_partial")
                    .and_then(Value::as_bool)
                    .unwrap_or(false);

                let vopts = VerifyOptions::default();
                type RankKey = (bool, bool, usize, bool, isize);
                let mut scored: Vec<(RankKey, usize, Value)> = Vec::with_capacity(cands.len());

                for (idx, cand_val) in cands.iter().enumerate() {
                    let tx: PatchTransaction = match serde_json::from_value(cand_val.clone()) {
                        Ok(t) => t,
                        Err(e) => {
                            scored.push((
                                (false, false, 0, false, isize::MIN),
                                idx,
                                json!({
                                    "candidate_index": idx,
                                    "valid": false,
                                    "error": e.to_string(),
                                }),
                            ));
                            continue;
                        }
                    };

                    let (patched, touched) = match apply_patch(&base, &tx) {
                        Ok(pair) => pair,
                        Err(diags) => {
                            scored.push((
                                (false, false, 0, false, isize::MIN),
                                idx,
                                json!({
                                    "candidate_index": idx,
                                    "valid": false,
                                    "diagnostics": diags,
                                }),
                            ));
                            continue;
                        }
                    };

                    let checked = Compiler::without_cache().compile_module(patched, "candidate");
                    if !checked.success() {
                        scored.push((
                            (false, false, 0, false, isize::MIN),
                            idx,
                            json!({
                                "candidate_index": idx,
                                "valid": false,
                                "diagnostics": checked.diagnostics,
                            }),
                        ));
                        continue;
                    }

                    let mut m = checked.module.unwrap();
                    let complete = checked.holes.is_empty();
                    let mut proven_count = 0usize;
                    let mut verify_clean = true;
                    let mut v_reports = Vec::new();
                    if do_verify {
                        v_reports = verify_module(&mut m, &vopts);
                        for r in &v_reports {
                            match &r.certificate {
                                VerificationCert::Proven { .. } => proven_count += 1,
                                VerificationCert::Refuted { .. } => verify_clean = false,
                                VerificationCert::BoundedPass { .. } => {}
                            }
                        }
                    }

                    let affected = affected_test_ids(&m, &touched);
                    let mut vm_cfg = VmConfig::pure_default();
                    vm_cfg.allow_partial = allow_partial;
                    let filter = (!affected.is_empty()).then_some(&affected);
                    let tests = run_selected_tests(&m, &vm_cfg, filter);
                    let all_tests_ok = verify_clean && tests.iter().all(|t| t.passed());
                    let total_steps: usize = tests.iter().map(|t| t.steps).sum();

                    let rank_key = (
                        true,
                        complete,
                        proven_count,
                        all_tests_ok,
                        -(total_steps as isize),
                    );
                    scored.push((
                        rank_key,
                        idx,
                        json!({
                            "candidate_index": idx,
                            "valid": true,
                            "complete": complete,
                            "program_id": m.program_id(),
                            "proven_functions": proven_count,
                            "verify_clean": verify_clean,
                            "all_tests_passed": all_tests_ok,
                            "total_steps": total_steps,
                            "verification": v_reports,
                            "tests": tests,
                        }),
                    ));
                }

                // Rank best candidates first!
                scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
                let best_idx = scored
                    .first()
                    .and_then(|(k, idx, _)| (k.0 && k.3).then_some(*idx));
                let rankings: Vec<Value> = scored.into_iter().map(|(_, _, v)| v).collect();

                Ok(json!({
                    "best_candidate_index": best_idx,
                    "rankings": rankings,
                }))
            }

            "save" => {
                let ws = self.ws_name(params);
                let path = params
                    .get("path")
                    .and_then(Value::as_str)
                    .ok_or_else(|| json!({"code": "E_RPC", "message": "save requires 'path'"}))?;
                let m = self.get_ws(ws)?;
                write_module(Path::new(path), m).map_err(|d| json!({"diagnostics": [d]}))?;
                Ok(json!({
                    "workspace": ws,
                    "path": path,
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
