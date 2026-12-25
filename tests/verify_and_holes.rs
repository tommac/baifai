use baifai::holes::extract_holes;
use baifai::ir::VerificationCert;
use baifai::verify::{emit_smt2_for_node, verify_module, VerifyOptions};
use baifai::vm::{run_tests, VmConfig};
use baifai::Compiler;
use serde_json::json;

fn compile_ok(doc: &serde_json::Value) -> baifai::ir::Module {
    let bytes = serde_json::to_vec(doc).unwrap();
    let res = Compiler::without_cache().compile_wire(&bytes, "verify.bf2.json");
    assert!(res.success(), "{:?}", res.diagnostics);
    res.module.unwrap()
}

#[test]
fn verifier_catches_both_v1_showcase_overflow_bugs_with_exact_counterexamples() {
    // Bug 1 from V1 `examples/core.bf`: `absolute(x)` with `pre: null` overflows on `i64::MIN`!
    // Bug 2 from V1 `examples/core.bf`: `factorial(n)` with `pre: n >= 0` overflows at `n = 21`!
    let mut v1_buggy = compile_ok(&json!({
        "ir_version": 2,
        "name": "v1_bugs",
        "declarations": [
            {
                "k": "fn",
                "bind": "v1.absolute",
                "in": ["i64"],
                "out": "i64",
                "post": {"b": [{"i": [[0, "ge", "$ret", 0]], "t": ["ret", "%0"]}]},
                "body": {"b": [
                    {"i": [[0, "lt", "$0", 0]], "t": ["br", "%0", [1], [2]]},
                    {"i": [[1, "neg", "$0"]], "t": ["ret", "%1"]},
                    {"t": ["ret", "$0"]}
                ]}
            },
            {
                "k": "fn",
                "bind": "v1.factorial",
                "in": ["i64"],
                "out": "i64",
                "dec": {"b": [{"t": ["ret", "$0"]}]},
                "pre": {"b": [{"i": [[0, "ge", "$0", 0]], "t": ["ret", "%0"]}]},
                "post": {"b": [{"i": [[0, "ge", "$ret", 1]], "t": ["ret", "%0"]}]},
                "body": {"b": [
                    {"i": [[0, "le", "$0", 1]], "t": ["br", "%0", [1], [2]]},
                    {"t": ["ret", 1]},
                    {"i": [
                        [1, "sub", "$0", 1],
                        [2, "call_self", "%1"],
                        [3, "mul", "$0", "%2"]
                    ], "t": ["ret", "%3"]}
                ]}
            }
        ]
    }));

    let reports = verify_module(&mut v1_buggy, &VerifyOptions::default());
    assert_eq!(reports.len(), 2);

    let abs_rep = reports
        .iter()
        .find(|r| r.alias.as_deref() == Some("v1.absolute"))
        .unwrap();
    match &abs_rep.certificate {
        VerificationCert::Refuted {
            failure_code,
            counterexample,
            diagnostic,
        } => {
            assert_eq!(failure_code, "E_OVERFLOW");
            assert_eq!(counterexample, &vec![json!(i64::MIN)]);
            assert!(diagnostic.witness.is_some());
        }
        other => panic!("expected v1.absolute to be Refuted on i64::MIN, got {other:?}"),
    }

    let fact_rep = reports
        .iter()
        .find(|r| r.alias.as_deref() == Some("v1.factorial"))
        .unwrap();
    match &fact_rep.certificate {
        VerificationCert::Refuted {
            failure_code,
            counterexample,
            ..
        } => {
            assert_eq!(failure_code, "E_OVERFLOW");
            assert_eq!(counterexample[0].as_i64().unwrap(), 21);
        }
        other => panic!("expected v1.factorial to be Refuted at n=21, got {other:?}"),
    }
}

#[test]
fn dbm_zone_prover_deductively_proves_2_to_64_domains_and_emits_portable_qf_bv_smt2() {
    let mut proven_mod = compile_ok(&json!({
        "ir_version": 2,
        "name": "v2_proven",
        "declarations": [
            {
                "k": "fn",
                "bind": "safe_abs",
                "in": ["i64"],
                "out": "i64",
                "pre": {"b": [{"i": [[0, "gt", "$0", -9223372036854775808i64]], "t": ["ret", "%0"]}]},
                "post": {"b": [{"i": [[0, "ge", "$ret", 0]], "t": ["ret", "%0"]}]},
                "body": {"b": [
                    {"i": [[0, "lt", "$0", 0]], "t": ["br", "%0", [1], [2]]},
                    {"i": [[1, "neg", "$0"]], "t": ["ret", "%1"]},
                    {"t": ["ret", "$0"]}
                ]}
            },
            {
                "k": "fn",
                "bind": "safe_div",
                "in": ["i64", "i64"],
                "out": "i64",
                "pre": {"b": [{"i": [[0, "gt", "$1", 0]], "t": ["ret", "%0"]}]},
                "body": {"b": [{"i": [[0, "div", "$0", "$1"]], "t": ["ret", "%0"]}]}
            },
            {
                "k": "fn",
                "bind": "clamp",
                "in": ["i64", "i64", "i64"],
                "out": "i64",
                "pre": {"b": [{"i": [[0, "le", "$1", "$2"]], "t": ["ret", "%0"]}]},
                "post": {"b": [{"i": [
                    [0, "ge", "$ret", "$1"],
                    [1, "le", "$ret", "$2"],
                    [2, "and", "%0", "%1"]
                ], "t": ["ret", "%2"]}]},
                "body": {"b": [{"i": [
                    [0, "lt", "$0", "$1"],
                    [1, "gt", "$0", "$2"],
                    [2, "sel", "%1", "$2", "$0"],
                    [3, "sel", "%0", "$1", "%2"]
                ], "t": ["ret", "%3"]}]}
            }
        ]
    }));

    let reports = verify_module(&mut proven_mod, &VerifyOptions::default());
    for rep in &reports {
        assert!(
            matches!(rep.certificate, VerificationCert::Proven { .. }),
            "expected {} to be deductively Proven, got {:?}",
            rep.alias.as_deref().unwrap_or("?"),
            rep.certificate
        );
    }

    // Verify portable QF_BV SMT-LIB 2.6 generation
    let clamp_node = proven_mod.resolve_node("clamp").unwrap();
    let smt2 = emit_smt2_for_node(&proven_mod, clamp_node).expect("SMT-LIB2 output");
    assert!(smt2.contains("(set-logic QF_BV)"));
    assert!(smt2.contains("(_ BitVec 64)"));
    assert!(smt2.contains("(check-sat)"));
}

#[test]
fn typed_holes_produce_synthesis_briefs_and_capture_live_witnesses_on_partial_runs() {
    let partial_mod = compile_ok(&json!({
        "ir_version": 2,
        "name": "holes_test",
        "declarations": [
            {
                "k": "fn",
                "bind": "double_positive",
                "in": ["i64"],
                "out": "i64",
                "pre": {"b": [{"i": [[0, "le", "$0", 1000]], "t": ["ret", "%0"]}]},
                "post": {"b": [{"i": [[0, "ge", "$ret", 0]], "t": ["ret", "%0"]}]},
                "body": {"b": [
                    {"i": [[0, "le", "$0", 0]], "t": ["br", "%0", [1], [2]]},
                    {"t": ["ret", 0]},
                    {"i": [[1, "hole", 7, "i64", "$0"]], "t": ["ret", "%1"]}
                ]}
            },
            {
                "k": "test",
                "bind": "test.zero_branch_passes",
                "body": {"b": [{"i": [
                    [0, "call", "@double_positive", -5],
                    [1, "eq", "%0", 0],
                    [2, "assert", "%1"]
                ], "t": ["ret", null]}]}
            },
            {
                "k": "test",
                "bind": "test.hole_branch_captures_inputs",
                "body": {"b": [{"i": [
                    [0, "call", "@double_positive", 21],
                    [1, "eq", "%0", 42],
                    [2, "assert", "%1"]
                ], "t": ["ret", null]}]}
            }
        ]
    }));

    let holes = extract_holes(&partial_mod).unwrap();
    assert_eq!(holes.len(), 1);
    assert_eq!(holes[0].hole_id, 7);
    assert_eq!(holes[0].expected_type, json!("i64"));
    assert_eq!(holes[0].path_conditions.len(), 2);
    assert!(holes[0].post_goal.is_some());

    // Without allow_partial, tests refuse to execute partial modules
    let blocked = run_tests(&partial_mod, &VmConfig::pure_default());
    assert_eq!(
        blocked[0].diagnostic.as_ref().unwrap().code,
        "E_PARTIAL_MODULE"
    );

    // With allow_partial, non-hole paths pass while hole paths emit E_HOLE_REACHED + live register values!
    let mut cfg = VmConfig::pure_default();
    cfg.allow_partial = true;
    let results = run_tests(&partial_mod, &cfg);
    let zero_res = results
        .iter()
        .find(|r| r.name == "test.zero_branch_passes")
        .unwrap();
    let hole_res = results
        .iter()
        .find(|r| r.name == "test.hole_branch_captures_inputs")
        .unwrap();
    assert!(zero_res.passed());
    assert!(!hole_res.passed());
    let hole_diag = hole_res.diagnostic.as_ref().unwrap();
    assert_eq!(hole_diag.code, "E_HOLE_REACHED");
    assert_eq!(hole_diag.details["hole_id"], json!(7));
    assert_eq!(
        hole_diag.witness.as_ref().unwrap().frame_locals["$0"],
        json!(21)
    );
}

/// Runs a command on a compiled source with a limit on the memory, in MiB.
fn run_within(mib: u32, command: &[&str], source: &str) -> (bool, serde_json::Value) {
    let result = Compiler::without_cache().compile_wire(source.as_bytes(), "memory.bfc");
    let bytes = baifai::binary::encode_module(&result.module.unwrap()).unwrap();
    static FILES: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
    let number = FILES.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
    let file = format!("baifai-memory-{}-{number}.bf", std::process::id());
    let path = std::env::temp_dir().join(file);
    std::fs::write(&path, bytes).unwrap();
    let output = std::process::Command::new(env!("CARGO_BIN_EXE_baifai"))
        .args(command)
        .arg(&path)
        .arg("--json")
        .env("BAIFAI_MAX_MEMORY", mib.to_string())
        .output()
        .unwrap();
    std::fs::remove_file(&path).unwrap();
    let reply = serde_json::from_slice(&output.stdout).unwrap();
    (output.status.success(), reply)
}

#[test]
fn a_program_is_stopped_before_it_fills_the_memory() {
    // Holds 256 MB while it counts.
    let source = "!bf2 m
fn twice(S I)->S:(str_concat $0 $0)
fn next(I I)->I:(wadd $0 $1)
test t:(let ((text (fold (range 0 28) \"a\" @twice)))
  (assert (> (+ (fold (range 0 1000000) 0 @next) (str_len text)) 0)))";
    let (success, reply) = run_within(100, &["run", "--max-steps", "100000000"], source);
    assert!(!success, "{reply}");
    let error = &reply["diagnostics"][0];
    assert_eq!(error["code"], "E_RESOURCE", "{reply}");
    let details = json!({"resource": "memory", "limit": 100});
    assert_eq!(error["details"], details, "{reply}");
}

#[test]
fn a_run_refuses_a_text_that_native_code_cannot_hold() {
    let source = "!bf2 m
fn twice(S I)->S:(str_concat $0 $0)
test t:(assert (> (str_len (fold (range 0 40) \"a\" @twice)) 0))";
    let (success, reply) = run_within(4000, &["run"], source);
    assert!(!success, "{reply}");
    let error = &reply["tests"][0]["diagnostic"];
    assert_eq!(error["code"], "E_RESOURCE", "{reply}");
    assert_eq!(error["alias"], "twice", "{reply}");
    let details = json!({"resource": "text", "limit": 1 << 28});
    assert_eq!(error["details"], details, "{reply}");
}

#[test]
fn samples_of_a_deep_type_stay_small() {
    // A list gets up to three elements at every level. All samples together once took 800 MB here.
    let list = format!("{}B{}", "[".repeat(18), "]".repeat(18));
    let (success, reply) = run_within(100, &["verify"], &format!("!bf2 m\nfn f({list})->I:1"));
    assert!(success, "{reply}");
}

#[test]
fn samples_that_make_long_texts_are_undecided() {
    // A sample with a large number once doubled the bytes until the memory was full.
    let source = "!bf2 m
fn zeros(I)->Y ~ (clamp $0 0 4611686018427387904):
  (if (<= $0 0) b\"\" (if (== $0 1) b\"00\"
    (let ((half (@zeros (ushr $0 1)))) (bytes_concat half half))))
fn stars(I)->S ~ (clamp $0 0 4611686018427387904):
  (if (<= $0 0) \"*\" (let ((half (@stars (ushr $0 1)))) (str_concat half half)))
fn large(B)->I:(bytes_len (@zeros (if $0 33554432 1)))";
    let (success, reply) = run_within(1000, &["verify", "--max-cases", "64"], source);
    assert!(success, "{reply}");
    let reports = reply["reports"].as_array().unwrap();
    let status = |alias: &str| {
        let report = reports.iter().find(|report| report["alias"] == alias);
        &report.unwrap()["certificate"]["status"]
    };
    assert_eq!(status("zeros"), "bounded_pass", "{reply}");
    assert_eq!(status("stars"), "bounded_pass", "{reply}");
    // All inputs of this one are tried, so a text may be longer.
    assert_eq!(status("large"), "proven", "{reply}");
}
