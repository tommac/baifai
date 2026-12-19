use baifai::binary::{decode_module, encode_module};
use baifai::ir::{Effect, Module, Node, NodeId};
use baifai::vm::{RuntimeValue, Vm, VmConfig};
use baifai::wire::decode_wire_json;
use baifai::Compiler;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::path::{Path, PathBuf};

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).to_path_buf()
}

fn sha256_hex(bytes: &[u8]) -> String {
    let d: [u8; 32] = Sha256::digest(bytes).into();
    NodeId(d).to_hex()
}

fn load_stage1() -> (Vec<u8>, Module) {
    let bf_bytes = std::fs::read(root().join("examples/selfhost.bf")).expect("selfhost.bf");
    let res = Compiler::without_cache().compile_bytes(&bf_bytes, "examples/selfhost.bf");
    assert!(
        res.success(),
        "Stage-1 failed static check: {:?}",
        res.diagnostics
    );
    let m = res.module.unwrap();
    assert!(!m.has_holes(), "Stage-1 must have zero typed holes");
    assert!(
        m.nodes
            .values()
            .all(|n| !n.effects.contains(&Effect::Diverge)),
        "every function in selfhost.bf must be provably terminating (zero diverge effects)"
    );
    (bf_bytes, m)
}

fn fn_by_alias(m: &Module, alias: &str) -> Node {
    let id = m
        .aliases
        .get(alias)
        .unwrap_or_else(|| panic!("missing alias {alias}"));
    m.nodes[id].clone()
}

fn call_selfhost(m: &Module, alias: &str, args: Vec<RuntimeValue>) -> RuntimeValue {
    let f = fn_by_alias(m, alias);
    let mut cfg = VmConfig::pure_default();
    cfg.max_steps = 500_000_000;
    cfg.max_depth = 4_096;
    let mut vm = Vm::new(m, cfg, None);
    vm.eval_function(&f, args)
        .unwrap_or_else(|d| panic!("VM trap calling {alias}: {}", d.render()))
}

fn expect_ok(val: RuntimeValue) -> RuntimeValue {
    match val {
        RuntimeValue::Sum {
            tag: 1, payload, ..
        } => (*payload).clone(),
        RuntimeValue::Sum {
            tag: 0, payload, ..
        } => panic!("expected Ok(_), got Err({})", payload.display()),
        other => panic!("expected Result sum, got {}", other.display()),
    }
}

fn expect_err_str(val: RuntimeValue) -> String {
    match val {
        RuntimeValue::Sum {
            tag: 0, payload, ..
        } => payload.display(),
        RuntimeValue::Sum {
            tag: 1, payload, ..
        } => panic!("expected Err(_), got Ok({})", payload.display()),
        other => panic!("expected Result sum, got {}", other.display()),
    }
}

#[test]
fn stage0_stage1_stage2_self_compilation_fixed_point() {
    let (stage1_bytes, stage1_mod) = load_stage1();
    let self_wire =
        std::fs::read(root().join("examples/selfhost.wire.json")).expect("selfhost.wire.json");

    // Stage-0 check: assembling `selfhost.wire.json` via Rust produces `selfhost.bf` byte-for-byte
    let stage0_from_wire = decode_wire_json(&self_wire).expect("Stage-0 parse selfhost.wire.json");
    assert_eq!(stage0_from_wire.program_id(), stage1_mod.program_id());
    assert_eq!(encode_module(&stage0_from_wire).unwrap(), stage1_bytes);

    // Stage-1 -> Stage-2 check: `selfhost.bf` compiles `selfhost.wire.json` inside the BAIFAI VM!
    let stage2_res = call_selfhost(
        &stage1_mod,
        "selfhost.compile_wire_to_bf",
        vec![RuntimeValue::bytes(self_wire)],
    );
    let RuntimeValue::Bytes(stage2_rc) = expect_ok(stage2_res) else {
        panic!("expected Stage-2 bytes");
    };
    let stage2_bytes = (*stage2_rc).clone();

    assert_eq!(
        sha256_hex(&stage2_bytes),
        sha256_hex(&stage1_bytes),
        "Stage-2 SHA-256 must match Stage-1 SHA-256"
    );
    assert_eq!(
        stage2_bytes, stage1_bytes,
        "Stage-2 binary must be bit-for-bit identical to Stage-1"
    );

    // Stage-2 self-check and binary decode->encode roundtrip on itself
    let stage2_mod = decode_module(&stage2_bytes).expect("decode Stage-2");
    let pid_val = expect_ok(call_selfhost(
        &stage2_mod,
        "selfhost.check_bf",
        vec![RuntimeValue::bytes(stage2_bytes.clone())],
    ));
    assert_eq!(pid_val.display(), stage1_mod.program_id());

    let rt_val = expect_ok(call_selfhost(
        &stage2_mod,
        "selfhost.roundtrip_bf",
        vec![RuntimeValue::bytes(stage2_bytes.clone())],
    ));
    assert_eq!(rt_val, RuntimeValue::bytes(stage2_bytes));
}

#[test]
fn selfhost_compiles_golden_corpus_bit_identically_and_rejects_tampering() {
    let (_, selfhost_mod) = load_stage1();

    for name in ["core", "io", "holes", "raytracer"] {
        let wire = std::fs::read(root().join(format!("examples/{name}.wire.json"))).unwrap();
        let expected_bf = std::fs::read(root().join(format!("examples/{name}.bf"))).unwrap();
        let compiled = expect_ok(call_selfhost(
            &selfhost_mod,
            "selfhost.compile_wire_to_bf",
            vec![RuntimeValue::bytes(wire)],
        ));
        assert_eq!(
            compiled,
            RuntimeValue::bytes(expected_bf.clone()),
            "selfhost compiled {name} differently from golden .bf"
        );

        let roundtripped = expect_ok(call_selfhost(
            &selfhost_mod,
            "selfhost.roundtrip_bf",
            vec![RuntimeValue::bytes(expected_bf)],
        ));
        assert_eq!(compiled, roundtripped);
    }

    let mut tampered = std::fs::read(root().join("examples/core.bf")).unwrap();
    let last = tampered.len() - 1;
    tampered[last] ^= 0x5A;
    let err = expect_err_str(call_selfhost(
        &selfhost_mod,
        "selfhost.check_bf",
        vec![RuntimeValue::bytes(tampered)],
    ));
    assert!(
        err.starts_with("E_MODULE_INTEGRITY"),
        "expected E_MODULE_INTEGRITY, got {err}"
    );
}

#[test]
fn selfhost_static_checker_rejects_malformed_programs() {
    let (_, selfhost_mod) = load_stage1();

    let cases = [
        (
            "E_TYPE",
            json!({
                "ir_version": 2,
                "name": "bad/type",
                "declarations": [{
                    "bind": "f", "k": "fn", "in": ["i64"], "out": "i64", "eff": [],
                    "body": {"b": [{"p": [], "i": [[0, "add", true, "$0"]], "t": ["ret", "%0"]}]}
                }]
            }),
        ),
        (
            "E_DOMINANCE",
            json!({
                "ir_version": 2,
                "name": "bad/dom",
                "declarations": [{
                    "bind": "f", "k": "fn", "in": ["bool"], "out": "i64", "eff": [],
                    "body": {"b": [
                        {"p": [], "i": [], "t": ["br", "$0", [1], [2]]},
                        {"p": [], "i": [[0, "wadd", 10, 20]], "t": ["jmp", [2]]},
                        {"p": [], "i": [], "t": ["ret", "%0"]}
                    ]}
                }]
            }),
        ),
        (
            "E_EFFECT",
            json!({
                "ir_version": 2,
                "name": "bad/eff",
                "declarations": [{
                    "bind": "f", "k": "fn", "in": ["str"], "out": "unit", "eff": [],
                    "body": {"b": [{"p": [], "i": [[0, "emit", "$0"]], "t": ["ret", null]}]}
                }]
            }),
        ),
        (
            "E_DIVERGE",
            json!({
                "ir_version": 2,
                "name": "bad/div",
                "declarations": [{
                    "bind": "f", "k": "fn", "in": ["i64"], "out": "i64", "eff": [],
                    "body": {"b": [{"p": [], "i": [[0, "call_self", "$0"]], "t": ["ret", "%0"]}]}
                }]
            }),
        ),
        (
            "E_UNSTRUCTURED_LOOP",
            json!({
                "ir_version": 2,
                "name": "bad/loop",
                "declarations": [{
                    "bind": "f", "k": "fn", "in": [], "out": "i64", "eff": ["diverge"],
                    "body": {"b": [
                        {"p": [], "i": [], "t": ["jmp", [1]]},
                        {"p": [], "i": [], "t": ["jmp", [1]]}
                    ]}
                }]
            }),
        ),
        (
            "E_MATCH_EXHAUSTIVE",
            json!({
                "ir_version": 2,
                "name": "bad/match",
                "declarations": [{
                    "bind": "f", "k": "fn", "in": [{"sum": ["unit", "i64"]}], "out": "i64", "eff": [],
                    "body": {"b": [
                        {"p": [], "i": [], "t": ["match", "$0", [[1]]]},
                        {"p": ["unit"], "i": [], "t": ["ret", 0]}
                    ]}
                }]
            }),
        ),
    ];

    for (expected_code, doc) in cases {
        let raw = serde_json::to_vec(&doc).unwrap();
        let err = expect_err_str(call_selfhost(
            &selfhost_mod,
            "selfhost.compile_wire_to_bf",
            vec![RuntimeValue::bytes(raw)],
        ));
        assert!(
            err.starts_with(expected_code),
            "expected {expected_code}, got {err}"
        );
    }
}

#[test]
fn selfhost_meta_circular_vm_executes_contracts_capabilities_and_overflow_traps() {
    let (_, selfhost_mod) = load_stage1();

    // 1. Exact step & contract_step parity on `core.bf`
    let core_bf = std::fs::read(root().join("examples/core.bf")).unwrap();
    let RuntimeValue::List(_, core_reps) = expect_ok(call_selfhost(
        &selfhost_mod,
        "selfhost.run_bf_tests",
        vec![
            RuntimeValue::bytes(core_bf),
            RuntimeValue::Bool(false),
            RuntimeValue::I64(50_000),
        ],
    )) else {
        panic!("expected list of test reports");
    };
    let core_vec = core_reps.to_vec();
    assert_eq!(core_vec.len(), 2);
    assert_eq!(
        core_vec[0],
        RuntimeValue::tuple(vec![
            RuntimeValue::str("test.arithmetic".to_owned()),
            RuntimeValue::Bool(true),
            RuntimeValue::I64(52),
            RuntimeValue::I64(52),
            RuntimeValue::str(String::new()),
        ])
    );
    assert_eq!(
        core_vec[1],
        RuntimeValue::tuple(vec![
            RuntimeValue::str("test.loop_sum".to_owned()),
            RuntimeValue::Bool(true),
            RuntimeValue::I64(609),
            RuntimeValue::I64(6),
            RuntimeValue::str(String::new()),
        ])
    );

    // 2. Compile a custom module with selfhost and execute its passing, E_OVERFLOW, and E_PRECONDITION tests on selfhost's meta-VM!
    let guest_wire = serde_json::to_vec(&json!({
        "ir_version": 2,
        "name": "guest/traps",
        "declarations": [
            {
                "bind": "pos_inc",
                "k": "fn",
                "in": ["i64"],
                "out": "i64",
                "eff": [],
                "pre": {"b": [{"p": [], "i": [[0, "ge", "$0", 0]], "t": ["ret", "%0"]}]},
                "body": {"b": [{"p": [], "i": [[0, "add", "$0", 1]], "t": ["ret", "%0"]}]}
            },
            {
                "bind": "test.a_ok",
                "k": "test",
                "in": [],
                "out": "unit",
                "eff": [],
                "body": {"b": [{"p": [], "i": [[0, "call", "@pos_inc", 41], [1, "eq", "%0", 42], [2, "assert", "%1"]], "t": ["ret", null]}]}
            },
            {
                "bind": "test.b_overflow",
                "k": "test",
                "in": [],
                "out": "unit",
                "eff": [],
                "body": {"b": [{"p": [], "i": [[0, "call", "@pos_inc", i64::MAX]], "t": ["ret", null]}]}
            },
            {
                "bind": "test.c_pre",
                "k": "test",
                "in": [],
                "out": "unit",
                "eff": [],
                "body": {"b": [{"p": [], "i": [[0, "call", "@pos_inc", -1]], "t": ["ret", null]}]}
            }
        ]
    }))
    .unwrap();

    let RuntimeValue::Bytes(guest_bf) = expect_ok(call_selfhost(
        &selfhost_mod,
        "selfhost.compile_wire_to_bf",
        vec![RuntimeValue::bytes(guest_wire)],
    )) else {
        panic!("expected compiled guest .bf");
    };

    let RuntimeValue::List(_, guest_reps) = expect_ok(call_selfhost(
        &selfhost_mod,
        "selfhost.run_bf_tests",
        vec![
            RuntimeValue::Bytes(guest_bf),
            RuntimeValue::Bool(false),
            RuntimeValue::I64(10_000),
        ],
    )) else {
        panic!("expected guest test reports");
    };
    let gvec = guest_reps.to_vec();
    assert_eq!(gvec.len(), 3);
    if let RuntimeValue::Tuple(f0) = &gvec[0] {
        assert_eq!(f0[0].display(), "test.a_ok");
        assert_eq!(f0[1], RuntimeValue::Bool(true));
    }
    if let RuntimeValue::Tuple(f1) = &gvec[1] {
        assert_eq!(f1[0].display(), "test.b_overflow");
        assert_eq!(f1[1], RuntimeValue::Bool(false));
        assert!(f1[4].display().starts_with("E_OVERFLOW"));
    }
    if let RuntimeValue::Tuple(f2) = &gvec[2] {
        assert_eq!(f2[0].display(), "test.c_pre");
        assert_eq!(f2[1], RuntimeValue::Bool(false));
        assert!(f2[4].display().starts_with("E_PRECONDITION"));
    }
}
