#![forbid(unsafe_code)]

use baifai::agent::{apply_patch, read_patch};
use baifai::binary::{decode_module, encode_module};
use baifai::crypto::hex_encode;
use baifai::diagnostic::Diagnostic;
use baifai::faults::plant_faults;
use baifai::hash::compute_scc_node_ids;
use baifai::ir::{Effect, Module, NodeId, Type, VerificationCert};
use baifai::verify::{emit_smt2_for_node, verify_total_proof_gate, VerifyOptions};
use baifai::vm::{RuntimeValue, Vm, VmConfig};
use baifai::Compiler;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;

fn checked(src: &str) -> Module {
    let result = Compiler::without_cache().compile_wire(src.as_bytes(), "soundness.bfc");
    assert!(result.success(), "{:?}", result.diagnostics);
    result.module.unwrap()
}

/// A part of the toolchain, with the one part that others may use.
fn toolchain(source: &str) -> Module {
    toolchain_on(source, include_str!("../toolchain/vm_host.bfc"))
}

fn toolchain_on(source: &str, host: &str) -> Module {
    let compile = |source: &str, name: &str, linked: &BTreeMap<String, Module>| {
        let compiler = Compiler::without_cache();
        let result = compiler.compile_wire_with_imports(source.as_bytes(), name, &[], linked);
        assert!(result.0.success(), "{:?}", result.0.diagnostics);
        result.0.module.unwrap()
    };
    let mut linked = BTreeMap::new();
    if source.contains("!use \"vm_host.bf\"") {
        let host = compile(host, "vm_host.bfc", &linked);
        linked.insert("vm_host.bf".to_owned(), host);
    }
    compile(source, "module.bfc", &linked)
}

fn options() -> VerifyOptions {
    VerifyOptions {
        smt_solver: None,
        max_steps_per_case: 64,
        max_cases: 8,
        ..VerifyOptions::strict_total()
    }
}

#[test]
fn skipped_finite_cases_do_not_count_as_exhaustive_proof() {
    let mut module = checked("module budget\nfn bad () -> i = (/ 1 0)");
    let mut opts = options();
    opts.max_steps_per_case = 0;
    let incomplete = verify_total_proof_gate(&mut module, &opts);
    assert!(!incomplete.passed && !module.total_proven);
    assert!(matches!(
        incomplete.reports[0].certificate,
        VerificationCert::BoundedPass {
            cases_tested: 0,
            ..
        }
    ));
    let complete = verify_total_proof_gate(&mut module, &options());
    assert!(matches!(
        complete.reports[0].certificate,
        VerificationCert::Refuted { .. }
    ));
}

#[test]
fn symbolic_proofs_cannot_drop_vm_checks_or_inline_past_them() {
    // Every source form refuses the measure of a function that doesn't call itself. Only a patch can leave one.
    let call = |name: &str| json!({"b": [{"i": [[0, "call", name, "$0"]], "t": ["ret", "%0"]}]});
    let function = |name: &str, body: serde_json::Value| json!({"k": "fn", "bind": name, "in": ["i64"], "out": "i64", "body": body});
    let mut measure = function("measure", call("@measure"));
    measure["dec"] = json!({"b": [{"i": [[0, "div", 1, 0]], "t": ["ret", "%0"]}]});
    let wire = json!({"ir_version": 2, "name": "guards", "declarations": [
        function("rooted", json!({"b": [{"inv": false, "t": ["ret", "$0"]}]})),
        measure,
        function("call_rooted", call("@rooted")),
        function("call_measure", call("@measure")),
    ]});
    let patch = json!({"operations": [{"op": "patch_block", "target": "measure", "block": 0, "replacement": {"t": ["ret", "$0"]}}]});
    let patch = read_patch(patch.to_string().as_bytes()).unwrap();
    let (mut module, _) = apply_patch(&checked(&wire.to_string()), &patch).unwrap();
    for node in module.nodes.values() {
        assert!(emit_smt2_for_node(&module, node).is_none());
    }
    let proof = verify_total_proof_gate(&mut module, &options());
    assert!(!proof.passed);
    assert_eq!(proof.reports.len(), 4);
    for report in proof.reports {
        assert!(
            matches!(report.certificate, VerificationCert::Refuted { .. }),
            "{report:?}"
        );
    }
}

#[test]
fn counted_loop_proof_requires_actual_guards_and_an_incrementing_back_edge() {
    let range = "module counted
        fn make (i i) -> [i] = (cfg
            (b0 () (%0 list_new i) (%1 > $1 0) (br %1 (b1 0 %0) (b3 %0)))
            (b1 (i [i]) loop dec=%2 (%2 - $1 ^0) (%3 < ^0 $1) (br %3 (b2 ^0 ^1) (b3 ^1)))
            (b2 (i [i]) (%4 w+ $0 ^0) (%5 list_push ^1 %4) (%6 + ^0 1) (jmp (b1 %6 %5)))
            (b3 ([i]) (ret ^0)))";
    let tabulate = range
        .replace("fn make (i i)", "fn id (i) -> i = $0\nfn make (i)")
        .replace("$1", "$0")
        .replace("w+ $0 ^0", "call @id ^0");
    let opts = options();
    for src in [range, tabulate.as_str()] {
        let mut good = checked(src);
        assert!(verify_total_proof_gate(&mut good, &opts).passed);
        for (before, after) in [
            ("br %1", "br true"),
            ("br %3", "br true"),
            ("b2 ^0 ^1", "b2 9223372036854775807 ^1"),
            ("b1 %6 %5", "b1 ^0 %5"),
            ("loop dec=", "loop inv=false dec="),
        ] {
            let mut bad = checked(&src.replace(before, after));
            let node = bad.resolve_node("make").unwrap();
            if before == "b1 %6 %5" {
                let args = vec![RuntimeValue::I64(1); node.params.len()];
                let error = Vm::new(&bad, VmConfig::pure_default(), None)
                    .eval_function(node, args)
                    .unwrap_err();
                assert_eq!(error.code, "E_DEC_NOT_DECREASING");
            }
            assert!(
                !verify_total_proof_gate(&mut bad, &opts).passed,
                "{before} -> {after}: {src}"
            );
        }
    }
}

#[test]
fn boolean_block_arguments_are_local_and_transferred_in_parallel() {
    // ^0 and ^1 change places. Sequentially overwriting unscoped facts for
    // the source block would turn the destination's false ^1 into true.
    let mut module = checked(
        "module swap
        fn bad (i) -> i = (cfg
            (b0 () (jmp (b1 false true)))
            (b1 (b b) (jmp (b2 ^1 ^0)))
            (b2 (b b) (br ^1 b3 b4))
            (b3 () (ret $0))
            (b4 () (trap bad)))",
    );
    let proof = verify_total_proof_gate(&mut module, &options());
    assert!(!proof.passed);
    assert!(matches!(
        &proof.reports[0].certificate,
        VerificationCert::Refuted { failure_code, .. } if failure_code == "E_TRAP"
    ));
}

#[test]
fn a_trap_evaluating_pre_is_not_an_excluded_input() {
    // Eager conjunction evaluates the division even for $0 == 0. Inferring
    // a singleton domain {1} before checking the guard would miss the trap.
    let mut module = checked(
        "module pre_trap
        fn bad (i) -> i ? (& (== $0 1) (== (/ 1 $0) 1)) = $0",
    );
    let query = emit_smt2_for_node(&module, module.resolve_node("bad").unwrap()).unwrap();
    let assertions: Vec<_> = query
        .lines()
        .filter(|line| line.starts_with("(assert "))
        .collect();
    assert_eq!(assertions.len(), 1);
    assert!(assertions[0].starts_with("(assert (or (and pre_reach_b0 "));
    assert!(assertions[0].contains("(and pre_result false)"));
    let proof = verify_total_proof_gate(&mut module, &options());
    assert!(!proof.passed);
    assert!(matches!(
        &proof.reports[0].certificate,
        VerificationCert::Refuted { failure_code, .. } if failure_code == "E_DIV_ZERO"
    ));

    let mut good = checked("module guarded\nfn ok (i) -> i ? (> $0 0) = (/ 1 $0)");
    assert!(verify_total_proof_gate(&mut good, &options()).passed);
}

#[test]
fn contracts_calling_other_functions_must_meet_their_preconditions() {
    let mut module = checked(
        "module nested
        fn guard (i) -> b ? (> $0 0) = true
        fn bad (i) -> i ? (@guard $0) = $0",
    );
    let proof = verify_total_proof_gate(&mut module, &options());
    assert!(!proof.passed);
    assert!(matches!(
        &module.certs[&module.aliases["bad"]],
        VerificationCert::Refuted { failure_code, .. } if failure_code == "E_PRECONDITION"
    ));
}

#[test]
fn runtime_rechecks_untrusted_certificate_claims_before_contract_elision() {
    let mut m = checked(
        "module claims\nfn liar(i)->i ! false : $0\ntest check : (assert (== (@liar 1) 1))",
    );
    m.certs.insert(
        m.aliases["liar"],
        VerificationCert::Proven {
            tier: 1,
            solver: "untrusted".into(),
        },
    );
    let file = std::env::temp_dir().join(format!("baifai-cert-{}.bf", std::process::id()));
    baifai::binary::write_module(&file, &m).unwrap();
    let output = std::process::Command::new(env!("CARGO_BIN_EXE_baifai"))
        .args(["run", "--json", "--no-cache", "--trust-verified-contracts"])
        .arg(&file)
        .output()
        .unwrap();
    std::fs::remove_file(file).unwrap();
    let response: serde_json::Value = serde_json::from_slice(&output.stdout).unwrap();
    assert!(!output.status.success());
    assert_eq!(
        response["tests"][0]["diagnostic"]["code"], "E_POSTCONDITION",
        "{response}"
    );
}

/// The functions that the operator allows to perform an effect, for a program in `proof_controls.json`.
fn allowed(case: &serde_json::Value) -> Vec<(Effect, NodeId)> {
    let one = |(effect, id): (&String, &serde_json::Value)| {
        let effect = Effect::ALL.into_iter().find(|e| e.as_str() == effect);
        (
            effect.unwrap(),
            NodeId::from_hex(id.as_str().unwrap()).unwrap(),
        )
    };
    let guard = case["guard"].as_object();
    guard.into_iter().flatten().map(one).collect()
}

#[test]
fn strict_gate_keeps_every_known_verdict() {
    let controls: serde_json::Value =
        serde_json::from_str(include_str!("../evolution/proof_controls.json")).unwrap();
    for (list, sound) in [("refuse", false), ("accept", true)] {
        let cases = controls[list].as_array().unwrap();
        assert!(!cases.is_empty());
        for case in cases {
            let name = &case["name"];
            let mut module = checked(&format!(
                "!bf2 control\n{}\n",
                case["source"].as_str().unwrap()
            ));
            let strict = VerifyOptions {
                guards: allowed(case),
                ..VerifyOptions::strict_total()
            };
            let proof = verify_total_proof_gate(&mut module, &strict);
            assert_eq!(proof.passed, sound, "{list}: {name}");
            assert_eq!(module.total_proven, sound, "{list}: {name}");
            if !sound {
                let code = proof.diagnostics[0].code.as_str();
                let expected = case["expect"].as_array().unwrap();
                assert!(expected.iter().any(|e| e == code), "{name}: {code}");
                // The samples that follow every proof can hide a false one. It is still false.
                for d in &proof.diagnostics {
                    let overruled = d.details.get("overruled_proof");
                    assert_eq!(overruled, None, "{name}: a false proof");
                }
            }
        }
    }
}

/// A folder with a module and with what someone put beside it. A verdict comes from the run that
/// states it, so nothing in here may change one.
struct Beside(std::path::PathBuf);

impl Beside {
    fn new(name: &str) -> Self {
        let folder = format!("baifai_beside_{name}_{}", std::process::id());
        let folder = std::env::temp_dir().join(folder);
        std::fs::create_dir_all(&folder).unwrap();
        Self(folder)
    }

    fn write(&self, name: &str, bytes: impl AsRef<[u8]>) {
        std::fs::write(self.0.join(name), bytes).unwrap();
    }

    /// The reply of the command in this folder, whose programs come first on the path.
    fn run(&self, args: &[&str]) -> serde_json::Value {
        let path = std::env::var("PATH").unwrap();
        let output = std::process::Command::new(env!("CARGO_BIN_EXE_baifai"))
            .args(args)
            .arg("--json")
            .current_dir(&self.0)
            .env("PATH", format!("{}:{path}", self.0.display()))
            .env("BAIFAI_COMPILER", self.0.join("compiler.bf"))
            .output()
            .unwrap();
        serde_json::from_slice(&output.stdout).unwrap()
    }
}

impl Drop for Beside {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

/// One input in 2^64 makes the divisor 0, and the same one makes the promise false.
const RARE: &str = "!bf2 m
fn f(I)->I:(/ 100 (w- (w* $0 7919) 987654300777))
fn g(I)->I ! (!= $ret 987654300777):(w* $0 7919)
";
const RARE_INPUT: i64 = -2_674_183_886_302_678_489;

/// A program called `z3` that answered `unsat` to everything once made the gate certify this module.
#[cfg(unix)]
#[test]
fn a_solver_proposes_and_never_decides() {
    use std::os::unix::fs::PermissionsExt;
    let beside = Beside::new("solver");
    let program = |name: &str, text: &str| {
        beside.write(name, format!("#!/bin/sh\n{text}\n"));
        let mode = std::fs::Permissions::from_mode(0o755);
        std::fs::set_permissions(beside.0.join(name), mode).unwrap();
    };
    // It knows that a query without a single variable is `sat`, and has one answer to all others.
    let solver = |name: &str, answer: &str| {
        let text = format!("case \"$(cat)\" in *declare*) echo '{answer}';; *) echo sat;; esac");
        program(name, &text);
    };
    for name in ["z3", "bitwuzla", "cvc5"] {
        solver(name, "unsat");
    }
    beside.write("m.bf", encode_module(&checked(RARE)).unwrap());
    for args in [
        &["check", "m.bf", "--strict-total"][..],
        &["verify", "m.bf", "--require-proven"],
        &["verify", "m.bf", "--require-proven", "--smt-solver", "z3"],
    ] {
        let reply = beside.run(args);
        let told = reply["diagnostics"].to_string();
        assert_eq!(reply["success"], false, "{args:?}: {reply}");
        assert!(told.contains("\"alias\":\"f\""), "{args:?}: {reply}");
        assert!(told.contains("\"alias\":\"g\""), "{args:?}: {reply}");
    }
    // The input that it proposes counts once this run has seen it fail.
    let proposed = |input: i64| {
        solver("guess", &format!("sat\n((p_0 #x{input:016x}))"));
        let reply = beside.run(&["verify", "m.bf", "--smt-solver", "guess"]);
        reply["diagnostics"].to_string()
    };
    assert_eq!(proposed(1), "[]");
    let found = proposed(RARE_INPUT);
    assert!(found.contains("E_DIV_ZERO"), "{found}");
    assert!(found.contains("E_POSTCONDITION"), "{found}");
    // A program that is no solver, or isn't there, doesn't pass for one that found nothing.
    program("always", "cat >/dev/null; echo unsat");
    for name in ["always", "/bin/echo", "missing"] {
        let reply = beside.run(&["verify", "m.bf", "--smt-solver", name]);
        let code = &reply["diagnostics"][0]["code"];
        assert_eq!(code, "E_UNAVAILABLE", "{name}: {reply}");
    }
}

/// A file beside the module once said which functions had been checked, and they were not checked
/// again. This body gives a `B` where an `I` is promised.
#[test]
fn a_stored_check_is_not_believed() {
    let beside = Beside::new("check");
    let wire = br#"{"ir_version":2,"name":"m","declarations":[{"k":"fn","bind":"f","in":["i64"],
        "out":"i64","body":{"b":[{"i":[[0,"lt","$0",1]],"t":["ret","%0"]}]}}]}"#;
    let module = baifai::wire::decode_wire_json(wire).unwrap();
    beside.write("m.bf", encode_module(&module).unwrap());
    let no_callees = hex_encode(&Sha256::digest(b"BAIFAI2:CACHE_DEPS\0"));
    let entry = serde_json::json!({"deps_fingerprint": no_callees, "partial": false});
    let entries = BTreeMap::from([(module.aliases["f"].to_hex(), entry)]);
    let stored = serde_json::json!({"schema": 5, "entries": entries}).to_string();
    beside.write(".baifai-cache.json", &stored);
    beside.write("other.json", &stored);
    for args in [
        &["check", "m.bf", "--strict-total"][..],
        &["verify", "m.bf"],
        &["run", "m.bf", "--cache", "other.json"],
    ] {
        let reply = beside.run(args);
        let code = &reply["diagnostics"][0]["code"];
        assert_eq!(code, "E_RETURN", "{args:?}: {reply}");
    }
}

/// `--verify-dirty` once put the proofs of a file beside the output into the module.
#[test]
fn a_stored_proof_does_not_enter_a_module() {
    let beside = Beside::new("proof");
    let compiler = checked(include_str!("../compiler/compiler.bf2.json"));
    beside.write("compiler.bf", encode_module(&compiler).unwrap());
    beside.write("m.bfc", RARE);
    let proof = serde_json::json!({"status": "proven", "tier": 1, "solver": "native-dbm-zone"});
    let ids = checked(RARE).nodes.into_keys().map(|id| id.to_hex());
    let stored: BTreeMap<String, serde_json::Value> = ids.map(|id| (id, proof.clone())).collect();
    beside.write("m.vcache.json", serde_json::to_string(&stored).unwrap());
    let reply = beside.run(&["assemble", "m.bfc", "m.bf", "--verify-dirty"]);
    assert_eq!(reply["success"], true, "{reply}");
    let made = decode_module(&std::fs::read(beside.0.join("m.bf")).unwrap()).unwrap();
    assert!(made.certs.is_empty(), "{:?}", made.certs);
}

/// `toolchain/verifier.bfc` repeats the host verifier in BAIFAI, once with the same mistakes.
#[test]
fn baifai_verifier_agrees_with_the_host_on_every_known_verdict() {
    // It loops by recursion, which needs more stack than a test thread has.
    let threads: Vec<_> = (0..VERIFIER_THREADS)
        .map(|part| {
            let thread = std::thread::Builder::new().stack_size(512 << 20);
            thread.spawn(move || compare_verifiers(part)).unwrap()
        })
        .collect();
    for thread in threads {
        thread.join().unwrap();
    }
}

const VERIFIER_THREADS: usize = 4;

fn compare_verifiers(part: usize) {
    let verifier = toolchain(include_str!("../toolchain/verifier.bfc"));
    let gate = verifier.resolve_node("verify_guarded_bf").unwrap();
    let limits = VmConfig {
        max_steps: 500_000_000,
        max_depth: 20_000,
        ..VmConfig::pure_default()
    };
    let controls: serde_json::Value =
        serde_json::from_str(include_str!("../evolution/proof_controls.json")).unwrap();
    for (list, sound) in [("refuse", false), ("accept", true)] {
        let cases = controls[list].as_array().unwrap().iter();
        for case in cases.skip(part).step_by(VERIFIER_THREADS) {
            let name = &case["name"];
            let module = checked(&format!(
                "!bf2 control\n{}\n",
                case["source"].as_str().unwrap()
            ));
            let bytes = baifai::binary::encode_module(&module).unwrap();
            // It may know fewer proofs than the host. Once it learns one, the mark has to go.
            // Until then it samples inputs for a long time, which says nothing new.
            // A proof marked as costly may stop at the limit too, but never end as a refusal.
            let weaker = case["guest_verifier"] == "unproven";
            let limited = weaker || case["guest_verifier"] == "costly";
            let limits = VmConfig {
                max_steps: if limited {
                    20_000_000
                } else {
                    limits.max_steps
                },
                ..limits.clone()
            };
            let allowed = allowed(case).into_iter().map(|(effect, id)| {
                let effect = RuntimeValue::str(effect.as_str().to_owned());
                RuntimeValue::tuple(vec![effect, RuntimeValue::bytes(id.0.to_vec())])
            });
            let arguments = vec![
                RuntimeValue::bytes(bytes),
                RuntimeValue::list(Type::Str, vec![]),
                RuntimeValue::list(Type::Tuple(vec![Type::Str, Type::Bytes]), allowed.collect()),
            ];
            let reply = Vm::new(&verifier, limits, None).eval_function(gate, arguments);
            if limited && matches!(&reply, Err(d) if d.code == "E_RESOURCE") {
                continue;
            }
            let reply = reply.unwrap_or_else(|d| panic!("{name}: {}", d.render()));
            // `(+ S (* Bytes S S))`: the report of a refusal, or the certified module and what goes with it.
            let RuntimeValue::Sum { tag, payload, .. } = reply else {
                panic!("{name}: {reply:?}");
            };
            assert_eq!(tag == 1, sound && !weaker, "{list}: {name}: {payload:?}");
            if weaker {
                continue;
            }
            if let RuntimeValue::Str(report) = &*payload {
                let report: serde_json::Value = serde_json::from_str(report).unwrap();
                let code = &report["diagnostics"][0]["code"];
                let expected = case["expect"].as_array().unwrap();
                assert!(expected.contains(code), "{name}: {code}");
            }
        }
    }
}

/// `toolchain/verifier.bfc` once called two values equal when its comparison reached a limit, and certified
/// `f`, whose values differ below that. With a limit of two levels here, an undecided comparison has to stop it.
#[test]
fn a_comparison_that_reaches_its_limit_is_no_answer() {
    let run = || {
        let whole = "(@val_cmp (@walk_steps (list_len $0)) $0 $1 $2)";
        let host = include_str!("../toolchain/vm_host.bfc");
        assert_eq!(host.matches(whole).count(), 1);
        let host = host.replace(whole, "(@val_cmp 12 $0 $1 $2)");
        let verifier = toolchain_on(include_str!("../toolchain/verifier.bfc"), &host);
        let gate = verifier.resolve_node("verify_total_proof_gate_bf").unwrap();
        for (depth, other, certified) in [(1, "$0", true), (6, "true", false)] {
            let nested = |x: &str| format!("{}{x}{}", "(tup ".repeat(depth), ")".repeat(depth));
            let (left, right) = (nested("$0"), nested(other));
            let module = checked(&format!(
                "!bf2 m\nfn f(B)->I:(if (== {left} {right}) 1 (/ 1 0))\n"
            ));
            let limits = VmConfig {
                max_steps: 500_000_000,
                max_depth: 20_000,
                ..VmConfig::pure_default()
            };
            let bytes = RuntimeValue::bytes(encode_module(&module).unwrap());
            let reply = Vm::new(&verifier, limits, None).eval_function(gate, vec![bytes]);
            let passed = matches!(reply, Ok(RuntimeValue::Sum { tag: 1, .. }));
            assert_eq!(passed, certified, "{depth}: {reply:?}");
        }
    };
    let thread = std::thread::Builder::new().stack_size(512 << 20);
    thread.spawn(run).unwrap().join().unwrap();
}

/// The id of a function counts its registers 0, 1, 2... in listed order. A file with other numbers has
/// the same id. The checker and the VM followed the numbers, the native backend counted, and `f(0)` was
/// 41 for one and 68 for the other. The encoders never write such a file, so the test changes the bytes.
#[test]
fn every_decoder_refuses_registers_that_are_not_numbered_in_listed_order() {
    let module = checked("!bf2 m\nfn f(I)->I:(cfg (b0 () (%0 w+ $0 41) (%1 w+ $0 68) (ret %0)))\n");
    let good = encode_module(&module).unwrap();
    // Register, `w+`, argument 0, the number; then `ret` and its register.
    let listed = [0, 22, 4, 0, 3, 41, 1, 22, 4, 0, 3, 196, 0, 0, 7, 0];
    let at = good.windows(16).position(|w| w == listed).unwrap();
    let mut bad = good.clone();
    (bad[at], bad[at + 6], bad[at + 15]) = (1, 0, 1);
    let digest = Sha256::digest(&bad[48..]);
    bad[16..48].copy_from_slice(&digest);
    assert!(decode_module(&good).is_ok());
    assert_eq!(decode_module(&bad).unwrap_err().code, "E_MODULE_DECODE");

    let decoders = [
        ("native", include_str!("../toolchain/native.bfc"), "decode"),
        (
            "wasm",
            include_str!("../native/wasm/wasm_aot.bfc"),
            "decode_bf",
        ),
        (
            "verifier",
            include_str!("../toolchain/verifier.bfc"),
            "decode_bf_module",
        ),
        (
            "vm_host",
            include_str!("../toolchain/vm_host.bfc"),
            "decode_bf_module",
        ),
        (
            "bindgen",
            include_str!("../toolchain/bindgen_app.bfc"),
            "decode_bf",
        ),
        (
            "compact",
            include_str!("../toolchain/compact.bfc"),
            "decode_bf_into_tpool",
        ),
    ];
    run_decoders(&decoders, &[(good, 1), (bad, 0)]);
}

/// WebAssembly code checks no contract, so a module that has some is refused unless the caller lets them go.
#[test]
fn webassembly_leaves_no_contract_out_unasked() {
    let backend = toolchain(include_str!("../native/wasm/wasm_aot.bfc"));
    let compile = |bytes: &[u8], drop: bool| {
        let node = backend.resolve_node("compile_bf_to_wasm").unwrap();
        let args = vec![
            RuntimeValue::bytes(bytes.to_vec()),
            RuntimeValue::Bool(drop),
        ];
        let limits = VmConfig {
            max_steps: 50_000_000,
            max_depth: 20_000,
            ..VmConfig::pure_default()
        };
        let RuntimeValue::Sum { tag, payload, .. } = Vm::new(&backend, limits, None)
            .eval_function(node, args)
            .unwrap()
        else {
            panic!("no sum");
        };
        (tag, payload.to_json())
    };
    let cases = [
        ("fn f(I)->I:(w+ $0 1)", 0),
        ("fn f(I)->I ? (> $0 0) ! (== $ret $0):$0", 2),
        ("fn f(I)->I ~ (clamp $0 0 9):(if (<= $0 0) 0 (@f 0))", 1),
        (
            "fn f(I)->I:(cfg (b0 () (jmp (b1 $0))) (b1 (I) loop inv=true dec=^0 (%1 > ^0 0) (br %1 (b2 ^0) (b3 ^0))) \
             (b2 (I) (%2 w- ^0 1) (jmp (b1 %2))) (b3 (I) (ret ^0)))",
            2,
        ),
    ];
    for (source, held) in cases {
        let bytes = encode_module(&checked(source)).unwrap();
        let (accepted, all) = compile(&bytes, true);
        assert_eq!((accepted, &all["tuple"][2]), (1, &json!(held)), "{source}");
        let (accepted, answer) = compile(&bytes, false);
        if held == 0 {
            assert_eq!((accepted, answer), (1, all), "{source}");
        } else {
            let text = answer.as_str().unwrap();
            assert_eq!(accepted, 0, "{source}");
            assert!(text.starts_with(&format!("E_CONTRACTS: this module has {held} contract(s)")));
        }
    }
}

/// Runs each BAIFAI decoder on the files; tag 1 is a module and tag 0 a refusal.
fn run_decoders(decoders: &[(&'static str, &'static str, &'static str)], files: &[(Vec<u8>, u32)]) {
    let threads = decoders.iter().map(|&(name, source, function)| {
        let files = files.to_vec();
        let run = move || {
            let module = toolchain(source);
            let call = |function: &str, args| {
                let node = module.resolve_node(function).unwrap();
                let limits = VmConfig {
                    max_steps: 50_000_000,
                    max_depth: 20_000,
                    ..VmConfig::pure_default()
                };
                Vm::new(&module, limits, None)
                    .eval_function(node, args)
                    .unwrap()
            };
            for (bytes, expected) in files {
                let mut args = vec![RuntimeValue::bytes(bytes)];
                if name == "compact" {
                    args.push(call("tp_new", vec![]));
                }
                let RuntimeValue::Sum { tag, payload, .. } = call(function, args) else {
                    panic!("{name}");
                };
                assert_eq!(tag, expected, "{name}: {payload:?}");
            }
        };
        std::thread::Builder::new()
            .stack_size(512 << 20)
            .spawn(run)
            .unwrap()
    });
    for thread in threads.collect::<Vec<_>>() {
        thread.join().unwrap();
    }
}

/// A function in a group is hashed with the members that the group lists. One that named a group without
/// being a member was hashed nowhere, so it could carry any id with any body: two programs with one id
/// returned 41 and 68, and a stored verdict for an id could come from another function.
#[test]
fn a_function_outside_its_own_group_is_refused() {
    let source = |k| {
        format!(
            "!bf2 m\nfn a(B)->I:(if $0 1 2)\nfn b(B)->I:(if $0 3 4)\nfn g(B)->I:(if $0 {k} 0)\n"
        )
    };
    let mut good = checked(&source(41));
    let old = ["a", "b"].map(|name| good.aliases[name]);
    let mut members = old.map(|id| good.nodes.remove(&id).unwrap());
    let ids = compute_scc_node_ids(&members);
    for ((name, member), id) in ["a", "b"].iter().zip(&mut members).zip(&ids) {
        (member.id, member.scc_members) = (*id, ids.clone());
        good.nodes.insert(*id, member.clone());
        good.aliases.insert((*name).to_owned(), *id);
    }
    let other = checked(&source(68));
    let mut forged = other.nodes[&other.aliases["g"]].clone();
    (forged.id, forged.scc_members) = (good.aliases["g"], ids);
    let mut bad = good.clone();
    bad.nodes.insert(forged.id, forged);
    assert_eq!(good.program_id(), bad.program_id());

    let (good, bad) = (encode_module(&good).unwrap(), encode_module(&bad).unwrap());
    assert!(decode_module(&good).is_ok());
    let refusal = decode_module(&bad).unwrap_err();
    assert_eq!(refusal.code, "E_NODE_HASH_MISMATCH", "{}", refusal.message);
    let decoders = [
        (
            "verifier",
            include_str!("../toolchain/verifier.bfc"),
            "decode_bf_module",
        ),
        (
            "vm_host",
            include_str!("../toolchain/vm_host.bfc"),
            "decode_bf_module",
        ),
    ];
    run_decoders(&decoders, &[(good, 1), (bad, 0)]);
}

/// The VM and checker written in BAIFAI walked 4,096 calls deep and called the rest equal: two types or
/// two values that differ only below that were the same. The table that holds them bounds the walk now.
#[test]
fn types_and_values_that_differ_only_far_down_are_not_equal() {
    // Two chains of lists in one table: entry i holds entry i - 2, and entries 0 and 1 are the ends.
    const LEVELS: usize = 4_200;
    let run = || {
        let source = include_str!("../toolchain/vm_host.bfc");
        let result = Compiler::without_cache().compile_wire(source.as_bytes(), "vm_host.bfc");
        assert!(result.success(), "{:?}", result.diagnostics);
        let module = result.module.unwrap();
        let limits = VmConfig {
            max_steps: 50_000_000,
            max_depth: 40_000,
            ..VmConfig::pure_default()
        };
        let call = |function: &str, args| {
            let node = module.resolve_node(function).unwrap();
            let mut vm = Vm::new(&module, limits.clone(), None);
            let reply = vm.eval_function(node, args);
            reply.unwrap_or_else(|d| panic!("{function}: {}", d.render()))
        };
        let int = RuntimeValue::I64;
        let ints = |items: Vec<i64>| {
            RuntimeValue::list(
                Type::I64,
                items.into_iter().map(RuntimeValue::I64).collect(),
            )
        };
        let table = |entry: &dyn Fn(usize) -> RuntimeValue, parameter: &str| {
            let node = module.resolve_node(parameter).unwrap();
            let Type::List(kind) = &node.params[0] else {
                panic!("{parameter}");
            };
            RuntimeValue::list((**kind).clone(), (0..LEVELS * 2).map(entry).collect())
        };
        let last = LEVELS as i64 * 2 - 1;
        for (second_end, equal) in [(2, true), (3, false)] {
            // Kinds 2 and 3 are `I` and `Bytes`, and 18 is a list.
            let types = table(
                &|i| match i {
                    0 => RuntimeValue::tuple(vec![int(2), ints(vec![])]),
                    1 => RuntimeValue::tuple(vec![int(second_end), ints(vec![])]),
                    _ => RuntimeValue::tuple(vec![int(18), ints(vec![i as i64 - 2])]),
                },
                "types_eq",
            );
            let reply = call("types_eq", vec![types, int(last - 1), int(last)]);
            assert!(reply == RuntimeValue::Bool(equal), "types, {equal}");

            // A handle is a slot times two, or an integer times two plus one. Kind 7 is a list.
            let pairs = Type::Tuple(vec![Type::I64, Type::I64]);
            let values = table(
                &|i| {
                    let item = match i {
                        0 => 2 * 2 + 1,
                        1 => second_end * 2 + 1,
                        _ => (i as i64 - 2) * 2,
                    };
                    RuntimeValue::tuple(vec![
                        int(7),
                        int(0),
                        int(0),
                        int(0),
                        RuntimeValue::str(String::new()),
                        RuntimeValue::bytes(vec![]),
                        ints(vec![item]),
                        RuntimeValue::list(pairs.clone(), vec![]),
                    ])
                },
                "val_eq",
            );
            let (first, second) = ((last - 1) * 2, last * 2);
            let reply = call("val_eq", vec![values.clone(), int(first), int(second)]);
            assert!(reply == RuntimeValue::Bool(equal), "values, {equal}");
            let entry = RuntimeValue::tuple(vec![int(first), int(1)]);
            let map = RuntimeValue::list(pairs, vec![entry]);
            let RuntimeValue::Tuple(found) = call("vm_map_bsearch", vec![values, map, int(second)])
            else {
                panic!("vm_map_bsearch");
            };
            assert!(found[0] == RuntimeValue::Bool(equal), "map key, {equal}");
        }
    };
    let thread = std::thread::Builder::new().stack_size(2 << 30);
    thread.spawn(run).unwrap().join().unwrap();
}

/// Anyone can write a file, so a proof in it is a claim. `inspect`, `graph`, `query` and the daemon
/// repeated it as `proven`, also for a function that stops and one that breaks its postcondition.
#[test]
fn a_reply_calls_a_proof_claimed_unless_this_run_checked_it() {
    let bad = "!bf2 m\nfn f(B)->I:(/ 1 (if $0 0 1))\nfn g(B)->I ! (> $ret 0):(if $0 0 1)\n";
    let good = "!bf2 m\nfn f(B)->I:(/ 1 (if $0 2 1))\nfn g(B)->I ! (>= $ret 0):(if $0 0 1)\n";
    let folder = std::env::temp_dir().join(format!("baifai_claims_{}", std::process::id()));
    std::fs::create_dir_all(&folder).unwrap();
    let path = |name: &str| folder.join(name).to_string_lossy().into_owned();
    let run = |args: &[&str], input: &str| {
        let mut child = std::process::Command::new(env!("CARGO_BIN_EXE_baifai"))
            .args(args)
            .current_dir(&folder)
            .stdin(std::process::Stdio::piped())
            .stdout(std::process::Stdio::piped())
            .spawn()
            .unwrap();
        std::io::Write::write_all(&mut child.stdin.take().unwrap(), input.as_bytes()).unwrap();
        String::from_utf8(child.wait_with_output().unwrap().stdout).unwrap()
    };

    let mut fake = checked(bad);
    for id in fake.nodes.keys().copied().collect::<Vec<_>>() {
        let (tier, solver) = (1, "native-dbm-zone".to_owned());
        let cert = VerificationCert::Proven { tier, solver };
        fake.certs.insert(id, cert);
    }
    fake.total_proven = true;
    std::fs::write(path("fake.bf"), encode_module(&fake).unwrap()).unwrap();
    let mut proven = checked(good);
    assert!(verify_total_proof_gate(&mut proven, &VerifyOptions::strict_total()).passed);
    assert!(proven.is_total_proven() && !proven.is_total_claimed());
    let status = |module: &Module| {
        let id = module.aliases["f"];
        module.certificate_reply(&id).unwrap()["status"].clone()
    };
    assert_eq!(status(&proven), "proven");
    std::fs::write(path("good.bf"), encode_module(&proven).unwrap()).unwrap();

    // A file says the same whether its proofs are true or not.
    for name in ["fake.bf", "good.bf"] {
        let file = path(name);
        let load = serde_json::json!({"id": 1, "method": "load", "params": {"path": file}});
        let query = serde_json::json!({"id": 2, "method": "query", "params": {"target": "f"}});
        for (args, input) in [
            (vec!["inspect", &file], String::new()),
            (vec!["graph", &file], String::new()),
            (vec!["query", &file, "f"], String::new()),
            (vec!["serve"], format!("{load}\n{query}\n")),
        ] {
            let reply = run(&args, &input);
            assert!(
                reply.contains("\"status\":\"claimed\""),
                "{args:?}: {reply}"
            );
            assert!(
                reply.contains("\"verdict\":\"proven\""),
                "{args:?}: {reply}"
            );
            for unchecked in ["\"status\":\"proven\"", "\"total_proven\":true"] {
                assert!(!reply.contains(unchecked), "{args:?}: {reply}");
            }
        }
    }
    // A check in the same run decides.
    let strict = |name: &str| run(&["--json", "check", &path(name), "--strict-total"], "");
    assert!(strict("fake.bf").contains("E_COUNTEREXAMPLE"));
    let mut again = decode_module(&std::fs::read(path("good.bf")).unwrap()).unwrap();
    assert!(again.is_total_claimed() && status(&again) == "claimed");
    assert!(verify_total_proof_gate(&mut again, &VerifyOptions::strict_total()).passed);
    assert!(again.is_total_proven() && status(&again) == "proven");
    std::fs::remove_dir_all(&folder).unwrap();
}

/// The commands written in BAIFAI repeated a stored proof too. Their `serve` also skipped the contract
/// checks of a function when a request asked for it and the file called the function proven.
#[test]
fn the_commands_in_baifai_do_not_take_a_stored_proof_for_a_check() {
    let mut module = checked(
        "!bf2 m\nfn f(B)->I ! (> $ret 0):(if $0 0 1)\nfn g(B)->I:(if $0 2 3)\nfn h(B)->I:(if $0 4 5)\ntest t:(assert (== (@f true) 0))\n",
    );
    let id = |name: &str| module.aliases[name];
    let solver = || "native-dbm-zone".to_owned();
    let certs = [
        (
            id("f"),
            VerificationCert::Proven {
                tier: 1,
                solver: solver(),
            },
        ),
        (
            id("g"),
            VerificationCert::BoundedPass {
                cases_tested: 7,
                unroll_depth: 2,
                solver: solver(),
            },
        ),
        (
            id("h"),
            VerificationCert::Refuted {
                failure_code: "E_ASSERT".to_owned(),
                counterexample: vec![true.into(), serde_json::json!({"status": "proven"})],
                diagnostic: Box::new(Diagnostic::error("E_ASSERT", "a \"quoted\" text")),
            },
        ),
    ];
    module.certs.extend(certs);
    let file = encode_module(&module).unwrap();
    let stored = decode_module(&file).unwrap();
    let hex = hex_encode(&file);

    let vm_host = {
        let (file, stored) = (file.clone(), stored.clone());
        move || {
            let host = guest_command("vm_host.bfc", include_str!("../toolchain/vm_host.bfc"));
            let graph = reply(
                &host,
                "graph_bf_json",
                vec![RuntimeValue::bytes(file.clone()), RuntimeValue::Bool(false)],
            );
            same_claims(&stored, &graph["nodes"], "certificate");
            for (name, id) in &stored.aliases {
                let args = vec![
                    RuntimeValue::bytes(file.clone()),
                    RuntimeValue::str(name.clone()),
                    RuntimeValue::Bool(false),
                ];
                let query = reply(&host, "query_bf_json", args);
                assert_eq!(query["certificate"], claim(&stored, id), "query {name}");
            }
            let mut state = call(&host, "serve_init", vec![RuntimeValue::bytes(vec![])]);
            let mut ask = |method: &str, params: serde_json::Value| {
                let line = serde_json::json!({"id": 1, "method": method, "params": params});
                let args = vec![
                    state.clone(),
                    RuntimeValue::bytes(line.to_string().into_bytes()),
                ];
                let RuntimeValue::Tuple(answer) = call(&host, "serve_handle_rpc", args) else {
                    panic!("{method}");
                };
                state = answer[0].clone();
                text(&answer[1])
            };
            assert!(ask("load_hex", serde_json::json!({"hex": hex})).contains("program_id"));
            for (method, target) in [("run", ""), ("trace", "t"), ("eval", "f")] {
                let params = serde_json::json!({"target": target, "args": [true], "trust_verified_contracts": true});
                let answer = ask(method, params);
                assert!(answer.contains("E_POSTCONDITION"), "{method}: {answer}");
            }
        }
    };
    let cli_core = move || {
        let host = guest_command("cli_core.bfc", include_str!("../toolchain/cli_core.bfc"));
        let file = || RuntimeValue::bytes(file.clone());
        let compact = || RuntimeValue::Bool(false);
        let checked_here = || RuntimeValue::Bool(false);
        let graph = reply(&host, "graph_json", vec![file(), compact()]);
        same_claims(&stored, &graph["nodes"], "certificate");
        let inspect = reply(
            &host,
            "inspect_wire_json",
            vec![file(), compact(), checked_here()],
        );
        same_claims(&stored, &inspect["declarations"], "cert");
        for (name, id) in &stored.aliases {
            let args = vec![file(), RuntimeValue::str(name.clone()), compact()];
            let query = reply(&host, "query_json", args);
            assert_eq!(query["certificate"], claim(&stored, id), "query {name}");
            assert_eq!(query["node"]["cert"], claim(&stored, id), "query {name}");
        }
        let schema = text(&call(&host, "schema_full_json", vec![compact()]));
        assert_eq!(schema, include_str!("../docs/language.json").trim_end());
    };
    let threads = [
        Box::new(vm_host) as Box<dyn FnOnce() + Send>,
        Box::new(cli_core),
    ]
    .map(|check| {
        let thread = std::thread::Builder::new().stack_size(1 << 30);
        thread.spawn(check).unwrap()
    });
    for thread in threads {
        thread.join().unwrap();
    }
}

fn guest_command(name: &str, source: &str) -> Module {
    let result = Compiler::without_cache().compile_wire(source.as_bytes(), name);
    assert!(result.success(), "{name}: {:?}", result.diagnostics);
    result.module.unwrap()
}

fn call(module: &Module, function: &str, args: Vec<RuntimeValue>) -> RuntimeValue {
    let node = module.resolve_node(function).unwrap();
    let limits = VmConfig {
        max_steps: 100_000_000,
        max_depth: 20_000,
        ..VmConfig::pure_default()
    };
    let reply = Vm::new(module, limits, None).eval_function(node, args);
    reply.unwrap_or_else(|d| panic!("{function}: {}", d.render()))
}

fn text(value: &RuntimeValue) -> String {
    let RuntimeValue::Str(text) = value else {
        panic!("{value:?}");
    };
    text.to_string()
}

/// The JSON of a command that succeeded.
fn reply(module: &Module, function: &str, args: Vec<RuntimeValue>) -> serde_json::Value {
    let RuntimeValue::Sum { tag, payload, .. } = call(module, function, args) else {
        panic!("{function}");
    };
    assert_eq!(tag, 1, "{function}: {payload:?}");
    serde_json::from_str(&text(&payload)).unwrap()
}

/// What this command answers for a certificate that it read from a file.
fn claim(stored: &Module, id: &NodeId) -> serde_json::Value {
    let claim = stored.certificate_reply(id).unwrap_or_default();
    assert!(claim.is_null() || claim["status"] == "claimed");
    claim
}

fn same_claims(stored: &Module, nodes: &serde_json::Value, field: &str) {
    let nodes = nodes.as_array().unwrap();
    assert_eq!(nodes.len(), stored.nodes.len());
    for id in stored.nodes.keys() {
        let node = nodes.iter().find(|n| n["node_id"] == id.to_hex()).unwrap();
        assert_eq!(node[field], claim(stored, id), "{node}");
    }
}

/// A guarded effect may stand only in the functions whose ids the operator gives, so nothing that
/// they have not read acts, whatever it asked before.
#[test]
fn a_guarded_effect_stands_only_where_the_operator_says() {
    let send = "fn send(I I)->(+ S Bytes) eff(net) ? (@may $0 $1):(net_call \"pay\" b\"01\")\n";
    let shell = "fn shell()->(+ S Bytes) eff(net):(net_call \"@proc:/bin/sh\" b\"01\")\n";
    let program = |parts: &[&str]| {
        let may = "!bf2 m\nfn may(I I)->B:(& (== $0 7) (<= $1 500))\n";
        checked(&[&[may], parts].concat().concat())
    };
    let id = |module: &Module, alias: &str| module.aliases[alias];
    let gate = |module: &Module, named: &[(Effect, NodeId)]| {
        let opts = VerifyOptions {
            guards: named.to_vec(),
            ..VerifyOptions::strict_total()
        };
        let mut module = module.clone();
        let proof = verify_total_proof_gate(&mut module, &opts);
        let refused = |d: &Diagnostic| {
            assert_eq!(d.code, "E_EFFECT_UNGUARDED", "{d:?}");
            d.alias.clone().unwrap()
        };
        let refused: Vec<_> = proof.diagnostics.iter().map(refused).collect();
        assert_eq!(proof.passed, refused.is_empty());
        let acts = module.guarded.iter().map(|g| g.alias.clone().unwrap());
        (refused, acts.collect::<Vec<_>>())
    };
    let names = |names: &[&str]| names.iter().map(|n| (*n).to_owned()).collect::<Vec<_>>();
    let none = || names(&[]);

    let one = program(&[send]);
    let read = (Effect::Net, id(&one, "send"));
    assert_eq!(gate(&one, &[]), (none(), none()));
    assert_eq!(gate(&one, &[read]), (none(), names(&["send"])));
    // The function that decides is not the one that acts, and permission for one effect is none for another.
    let decides = (Effect::Net, id(&one, "may"));
    assert_eq!(gate(&one, &[decides]), (names(&["send"]), none()));
    let other = (Effect::Clock, read.1);
    assert_eq!(gate(&one, &[other]), (none(), none()));
    assert_eq!(gate(&one, &[other, read]), (none(), names(&["send"])));

    // A second function that acts was not read. The operator may name both.
    let two = program(&[send, shell]);
    assert_eq!(id(&two, "send"), read.1);
    let both = [read, (Effect::Net, id(&two, "shell"))];
    assert_eq!(gate(&two, &[read]).0, names(&["shell"]));
    let (refused, mut acts) = gate(&two, &both);
    acts.sort();
    assert_eq!((refused, acts), (none(), names(&["send", "shell"])));

    // What was read counts to the last detail: the condition, the effect's arguments, and what the condition calls.
    for changed in [
        send.replace("? (@may $0 $1)", ""),
        send.replace("$0 $1", "7 7"),
        send.replace("\"pay\"", "\"@proc:/bin/sh\""),
    ] {
        let module = program(&[&changed]);
        assert_eq!(gate(&module, &[read]).0, names(&["send"]), "{changed}");
    }
    let looser = checked(&format!("!bf2 m\nfn may(I I)->B:true\n{send}"));
    assert_eq!(gate(&looser, &[read]).0, names(&["send"]));

    // A test acts too, unless its fixtures stand in for the world.
    let asks = "(match (net_call \"pay\" b\"01\") ((e) (assert false)) ((b) (assert true)))\n";
    let mocked = program(&[send, "test t mocks((net (\"pay\" b\"02\"))):", asks]);
    assert_eq!(gate(&mocked, &[read]), (none(), names(&["send"])));
    let timed = "test t eff(clock):(assert (> (clock_now) 0))\n";
    let module = program(&[send, timed]);
    assert_eq!(gate(&module, &[read, other]).0, names(&["t"]));
}

#[test]
fn planted_faults_show_what_tests_and_proofs_would_miss() {
    let source = |test: &str| {
        format!(
            "!bf2 m
fn pay(I I)->I ? (& (>= $0 0) (<= $0 5000)) ! (& (>= $ret 0) (<= $ret 5000)):(if (& (>= $1 0) (<= $1 100)) (let ((n (+ $0 $1))) (if (<= n 5000) n $0)) $0)
fn free(I)->I:(w+ $0 1)
fn day([I])->I ! (<= $ret 5000):(fold $0 0 @pay)
test cap:{test}\n"
        )
    };
    let plant = |test: &str, proof| {
        let module = checked(&source(test));
        plant_faults(&module, &VmConfig::pure_default(), 1_000, proof).unwrap()
    };
    let tested = "(assert (== (@day (list I 100 60 -5 101)) 160))";
    let tests_only = plant(tested, false);
    assert_eq!(tests_only.untested, ["free"]);
    assert_eq!(tests_only.tried, tests_only.possible);
    assert!(tests_only.noticed_by_tests > 0);
    // Nothing tests the cap itself, so a missing check goes unnoticed until the proof fails.
    let missing_cap = |f: &baifai::faults::Fault| {
        f.function == "pay" && f.before == "if (le (add $0 $1) 5000)" && f.after == "if true"
    };
    assert!(tests_only.unnoticed.iter().any(missing_cap));
    let with_proof = plant(tested, true);
    assert!(with_proof.noticed_by_proof > 0);
    assert!(!with_proof.unnoticed.iter().any(missing_cap));
    // Without assertions, only a broken contract is left to notice anything.
    let silent = plant("(let ((_ (@day (list I 1 60)))) ())", false);
    assert!(silent.unnoticed.len() > tests_only.unnoticed.len());
    // A module that fails already, or has no test, can't measure anything.
    let baseline = |text: &str| {
        plant_faults(&checked(text), &VmConfig::pure_default(), 10, false).unwrap_err()
    };
    let failing = baseline(&source("(assert false)"));
    assert_eq!(failing, "tests fail before any fault is planted: cap");
    let none = "the module has no test that could notice a fault";
    assert_eq!(baseline("!bf2 m\nfn f(I)->I:$0\n"), none);
    // A test that needs a permission can't run here. It is named, and the others notice the faults.
    let says = "fn g(I)->I:$0\ntest hello eff(io.out):(emit (@g 1))\n";
    let outside = baseline(&format!("!bf2 m\n{says}"));
    assert_eq!(
        outside,
        format!("{none}; not run without a permission: hello")
    );
    let both = plant(&format!("{tested}\n{says}"), false);
    assert_eq!(both.not_run, ["hello"]);
    assert_eq!(both.untested, ["free", "g"]);
    assert_eq!(both.noticed_by_tests, tests_only.noticed_by_tests);
}

/// Lowers a source: the program's id, or the message of the refusal.
type Lower<'a> = &'a dyn Fn(&str) -> Result<String, String>;

/// `toolchain/compact.bfc` repeats the host's lowering in BAIFAI. `run` gets a function that uses it.
fn with_the_frontend_in_baifai(run: fn(Lower)) {
    // It loops by recursion, which needs more stack than a test thread has.
    let work = move || {
        let source = include_str!("../toolchain/compact.bfc");
        let result = Compiler::without_cache().compile_wire(source.as_bytes(), "compact.bfc");
        assert!(result.success(), "{:?}", result.diagnostics);
        let frontend = result.module.unwrap();
        let lower = frontend.resolve_node("lower_bfc").unwrap();
        let limits = VmConfig {
            max_steps: 500_000_000,
            max_depth: 20_000,
            ..VmConfig::pure_default()
        };
        run(&|source| {
            let reply = Vm::new(&frontend, limits.clone(), None)
                .eval_function(lower, vec![RuntimeValue::str(source.to_owned())])
                .unwrap_or_else(|d| panic!("{}", d.render()));
            let RuntimeValue::Sum { tag, payload, .. } = reply else {
                panic!("{source}: {reply:?}");
            };
            let RuntimeValue::Str(text) = &*payload else {
                panic!("{payload:?}");
            };
            match tag {
                1 => Ok(baifai::wire::decode_wire_json(text.as_bytes())
                    .unwrap()
                    .program_id()),
                _ => Err(text.to_string()),
            }
        });
    };
    let thread = std::thread::Builder::new().stack_size(512 << 20);
    thread.spawn(work).unwrap().join().unwrap();
}

#[test]
fn both_frontends_give_a_fold_the_precondition_of_its_step() {
    with_the_frontend_in_baifai(|lower| {
        for (inherits, step, call) in [
            (
                true,
                "fn s(I I)->I ? (& (>= $0 0) (<= $0 9)):$0",
                "(fold $0 0 @s)",
            ),
            (
                true,
                "fn s(I I I)->I ? (if (> $2 0) (< $0 $2) (== $0 0)):$0",
                "(fold $0 0 @s 5)",
            ),
            (
                true,
                "fn ok(I)->B:(> $0 0)\nfn s(I I)->I ? (@ok $0):$0",
                "(fold $0 1 @s)",
            ),
            (false, "fn s(I I)->I ? (> $1 0):$0", "(fold $0 0 @s)"),
            (false, "fn s(I I)->I:$0", "(fold $0 0 @s)"),
            // The first position is 0, and what follows the element moves up by one place.
            (
                true,
                "fn s(I I I I)->I ? (& (>= $0 $1) (< $1 $3)):(sadd $0 $2)",
                "(foldi $0 0 @s 5)",
            ),
            (
                true,
                "fn ok(I I)->B:(>= $0 $1)\nfn s(I I I)->I ? (if (@ok $0 $1) true (> $1 0)):$2",
                "(foldi $0 1 @s)",
            ),
            (
                false,
                "fn s(I I I)->I ? (> $2 $1):(sadd $0 $1)",
                "(foldi $0 0 @s)",
            ),
            (false, "fn s(I I I)->I:(sadd $1 $2)", "(foldi $0 0 @s)"),
        ] {
            for sequence in ["[I]", "Bytes"] {
                let source = format!("!bf2 m\n{step}\nfn f({sequence})->I:{call}\n");
                let host = checked(&source);
                let is_fold = |name: &&String| name.starts_with("__comb.fold");
                let fold = host.aliases.keys().find(is_fold).unwrap();
                let node = host.resolve_node(fold).unwrap();
                assert_eq!(node.pre.is_some(), inherits, "{source}");
                assert_eq!(lower(&source), Ok(host.program_id()), "{source}");
            }
        }
    });
}

#[test]
fn both_frontends_read_bytes_as_integers() {
    with_the_frontend_in_baifai(|lower| {
        let steps = "fn m(I)->I:$0\nfn p(I I)->B:(> $0 $1)\nfn s(I I)->I:(sadd $0 $1)\n\
                     fn t(S I)->S:(str_concat $0 (i64_to_str $1))\n";
        for f in [
            "fn f(Bytes)->[I]:(map $0 @m)",
            "fn f(Bytes)->[I]:(filter $0 @p 9)",
            "fn f(Bytes)->[I]:(scan $0 0 @s)",
            "fn f(Bytes)->[S]:(scan $0 \"\" @t)",
            "fn f(S)->I:(|> $0 (str_to_bytes) (fold 0 @s))",
            // The same steps over a list and over bytes are two loops.
            "fn f(Bytes [I])->I:(sadd (fold $0 0 @s) (fold $1 0 @s))",
            "fn f(Bytes [I])->[I]:(map (if (== (map $0 @m) $1) $0 b\"01\") @m)",
        ] {
            let source = format!("!bf2 m\n{steps}{f}\n");
            assert_eq!(lower(&source), Ok(checked(&source).program_id()), "{f}");
        }
        for (f, form, given) in [
            ("fn f(S)->I:(fold $0 0 @s)", "fold", "S"),
            ("fn f(I)->[I]:(map $0 @m)", "map", "I"),
            ("fn f({I I})->[I]:(filter $0 @p 9)", "filter", "{I I}"),
            ("fn f(O<Bytes>)->[I]:(scan $0 0 @s)", "scan", "O<Bytes>"),
        ] {
            let source = format!("!bf2 m\n{steps}{f}\n");
            let result = Compiler::without_cache().compile_wire(source.as_bytes(), "m.bfc");
            let host = &result.diagnostics[0].message;
            let says = format!(
                "'{form}' first argument must be a List or Bytes, for text (str_to_bytes s)"
            );
            assert!(host.ends_with(&says), "{given}: {host}");
            let guest = lower(&source).unwrap_err();
            assert!(guest.contains(host), "{given}: {guest} instead of {host}");
        }
    });
}

#[test]
fn both_frontends_hand_positions_to_a_step() {
    with_the_frontend_in_baifai(|lower| {
        let steps = "fn s(I I I)->I:(sadd $0 (smul $1 $2))\n\
                     fn e(I I I [S])->I:(sadd (sadd $0 $2) (str_len (get_or $3 $1 \"\")))\n\
                     fn g['0](['0] I '0)->['0]:(if (== $1 1) $0 (list_push $0 $2))\n\
                     fn x(I I)->I:(sadd $0 $1)\n";
        for f in [
            "fn f([I])->I:(foldi $0 0 @s)",
            "fn f(Bytes [S])->I:(foldi $0 0 @e $1)",
            "fn f([S])->[S]:(foldi $0 (list S) @g)",
            "fn f([S])->[S]:(foldi $0 (list S) @g[S])",
            "fn f(S)->I:(|> $0 (str_to_bytes) (foldi 0 @s))",
            // The same names, and four loops.
            "fn f(Bytes [I])->I:(sadd (sadd (fold $0 0 @x) (fold $1 0 @x)) (sadd (foldi $0 0 @s) (foldi $1 0 @s)))",
        ] {
            let source = format!("!bf2 m\n{steps}{f}\n");
            assert_eq!(lower(&source), Ok(checked(&source).program_id()), "{f}");
        }
        let position =
            "never uses the position $1: use 'fold', whose step takes (acc element ...env)";
        let element = "never uses the element $2: use '(fold (range 0 n) init @step ...env)', whose step takes (acc position ...env)";
        for (f, says) in [
            ("fn f([I])->I:(foldi $0 0 @a)\nfn a(I I I)->I:(sadd $0 $2)", format!("'foldi' step '@a' {position}")),
            ("fn a(I I I)->I:(sadd $0 $1)\nfn f([I])->I:(foldi $0 0 @a)", format!("'foldi' step '@a' {element}")),
            // Reading it in a contract, a branch or a call is enough, and the first one that doesn't is named.
            ("fn a(I I I)->I ? (> $1 0):(sadd $0 $2)\nfn b(I I I)->I:(if (> $1 0) (@x $0 $2) 0)\nfn c(I I I)->I:$1\n\
              fn f([I])->I:(foldi $0 (foldi $0 (foldi $0 0 @a) @b) @c)", format!("'foldi' step '@c' {element}")),
            ("fn a['0](I I '0)->I:$1\nfn f([S])->I:(foldi $0 0 @a)", format!("'foldi' step '@a$s' {element}")),
            ("fn f([I])->I:(foldi $0 @s)", "'foldi' expects '(foldi xs init @fn ...env)'".to_owned()),
            ("fn f(S)->I:(foldi $0 0 @s)", "'foldi' first argument must be a List or Bytes, for text (str_to_bytes s)".to_owned()),
        ] {
            let source = format!("!bf2 m\n{steps}{f}\n");
            let result = Compiler::without_cache().compile_wire(source.as_bytes(), "m.bfc");
            let host = &result.diagnostics[0].message;
            assert!(host.ends_with(&says), "{f}: {host}");
            let guest = lower(&source).unwrap_err();
            assert!(guest.contains(host), "{f}: {guest} instead of {host}");
        }
        // A step for `fold` gets the usual message about the number of arguments from the checker.
        let source = "!bf2 m\nfn x(I I)->I:(sadd $0 $1)\nfn f([I])->I:(foldi $0 0 @x)\n";
        let result = Compiler::without_cache().compile_wire(source.as_bytes(), "m.bfc");
        assert_eq!(result.diagnostics[0].code, "E_ARITY");
        assert!(lower(source).is_ok());
    });
}

/// A loop of a toolchain module, its arguments for a start index, and what it returns from 0.
type LongLoop = (
    &'static str,
    fn(i64) -> Vec<RuntimeValue>,
    fn() -> RuntimeValue,
);

fn strings(range: std::ops::Range<i64>) -> RuntimeValue {
    let items = range.map(|i| RuntimeValue::str(i.to_string())).collect();
    RuntimeValue::list(Type::Str, items)
}

fn numbers(range: std::ops::Range<i64>) -> RuntimeValue {
    RuntimeValue::list(Type::I64, range.map(RuntimeValue::I64).collect())
}

/// Runs loops over 10,002 elements. While their measures were capped at 10,000 or less, they
/// stopped with `E_DEC_NOT_DECREASING` before the first element.
fn loops_run_past_the_old_caps(source: &'static str, loops: &'static [LongLoop]) {
    // A cap on the elements that remain is wrong at some length, whichever loop it belongs to.
    assert!(!source.contains("~ (clamp (- (list_len "));
    let between_indexes = |rest: &str| rest[1..].starts_with(" $");
    assert!(!source.split("~ (clamp (- $").skip(1).any(between_indexes));
    let run = move || {
        let module = toolchain(source);
        let limits = VmConfig {
            max_steps: 5_000_000,
            max_depth: 20_000,
            ..VmConfig::pure_default()
        };
        for (name, args, expected) in loops {
            let node = module.resolve_node(name).unwrap();
            let call =
                |start| Vm::new(&module, limits.clone(), None).eval_function(node, args(start));
            let reply = call(0).unwrap_or_else(|d| panic!("{name}: {}", d.render()));
            assert!(reply == expected(), "{name}");
            // A negative index never was a valid start. Now the contract says so.
            assert_eq!(call(-1).unwrap_err().code, "E_PRECONDITION", "{name}");
        }
    };
    // The loops are recursions, which need more stack than a test thread has.
    let thread = std::thread::Builder::new().stack_size(512 << 20);
    thread.spawn(run).unwrap().join().unwrap();
}

#[test]
fn evolve_loops_take_more_than_ten_thousand_elements() {
    loops_run_past_the_old_caps(
        include_str!("../toolchain/evolve.bfc"),
        &[
            (
                "concat_str_lists",
                |start| vec![strings(0..1), strings(1..10_003), RuntimeValue::I64(start)],
                || strings(0..10_003),
            ),
            (
                "list_take_i",
                |start| {
                    let bounds = [start, 10_002].map(RuntimeValue::I64);
                    let mut args = vec![numbers(0..10_005)];
                    args.extend(bounds);
                    args.push(numbers(0..0));
                    args
                },
                || numbers(0..10_002),
            ),
        ],
    );
}

#[test]
fn verifier_loops_take_more_than_ten_thousand_elements() {
    fn bounds(n: usize) -> RuntimeValue {
        let none = [
            RuntimeValue::Bool(false),
            RuntimeValue::I64(0),
            RuntimeValue::I64(0),
        ];
        let ty = Type::Tuple(vec![Type::Bool, Type::I64, Type::I64]);
        RuntimeValue::list(ty, vec![RuntimeValue::tuple(none.to_vec()); n])
    }
    loops_run_past_the_old_caps(
        include_str!("../toolchain/verifier.bfc"),
        &[
            (
                "append_str_list",
                |start| vec![strings(0..1), strings(1..10_003), RuntimeValue::I64(start)],
                || strings(0..10_003),
            ),
            (
                "empty_bounds_n",
                |start| {
                    vec![
                        RuntimeValue::I64(10_002),
                        RuntimeValue::I64(start),
                        bounds(0),
                    ]
                },
                || bounds(10_002),
            ),
        ],
    );
}

/// Checking the postcondition at every exit of `b` is too costly, so this proof needs the rollback.
#[test]
fn a_costly_postcondition_still_reaches_the_rollback() {
    let sum = (2..=7).fold("(if (> $0 1) 1 2)".to_owned(), |sum, i| {
        format!("(+ {sum} (if (> $0 {i}) 1 2))")
    });
    let source = format!(
        "!bf2 m\nfn a(I)->I:(if (> $0 0) 1 2)\n\
         fn b(I)->O<S>:(if (> $0 1) (none O<S>) (if (> $0 2) (some \"x\") \
         (if (> $0 3) (none O<S>) (some \"y\"))))\n\
         fn f(I I)->I ! (> {sum} 0) :(let ((s (@b $0))) (/ 10 (@a $1)))"
    );
    let proof = verify_total_proof_gate(&mut checked(&source), &VerifyOptions::strict_total());
    assert!(proof.passed, "{:?}", proof.diagnostics);
}
