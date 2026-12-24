//! `fs_write`, `fs_rename` and `fs_remove`: one contract for the Rust host and the self-built guest.
use baifai::binary::encode_module;
use baifai::ir::{effects_from_bits, effects_to_bits, Effect, Module};
use baifai::vm::{run_tests, RuntimeValue, Vm, VmConfig};
use baifai::Compiler;
use serde_json::{json, Value};
use std::path::Path;

fn read(path: &str) -> Vec<u8> {
    std::fs::read(Path::new(env!("CARGO_MANIFEST_DIR")).join(path)).unwrap()
}

fn compile(source: &[u8], name: &str) -> Module {
    let res = Compiler::without_cache().compile_wire(source, name);
    assert!(res.success(), "{name}: {:?}", res.diagnostics);
    res.module.unwrap()
}

fn guest() -> Module {
    compile(&read("compiler/compiler.bf2.json"), "compiler.bf2.json")
}

fn call(guest: &Module, entry: &str, args: Vec<RuntimeValue>) -> Result<RuntimeValue, String> {
    let f = guest.nodes[&guest.aliases[entry]].clone();
    let mut cfg = VmConfig::pure_default();
    cfg.max_steps = 500_000_000;
    cfg.max_depth = 4_096;
    match Vm::new(guest, cfg, None).eval_function(&f, args) {
        Ok(RuntimeValue::Sum {
            tag: 1, payload, ..
        }) => Ok((*payload).clone()),
        Ok(RuntimeValue::Sum {
            tag: 0, payload, ..
        }) => Err(payload.display()),
        other => panic!("{entry}: {other:?}"),
    }
}

/// (name, passed, steps, contract steps, error) for every test, from the guest's own interpreter.
fn guest_tests(guest: &Module, module: &Module) -> Vec<(String, bool, String, String, String)> {
    let args = vec![
        RuntimeValue::bytes(encode_module(module).unwrap()),
        RuntimeValue::Bool(false),
        RuntimeValue::I64(50_000),
    ];
    let RuntimeValue::List(_, rows) = call(guest, "selfhost.run_bf_tests", args).unwrap() else {
        panic!("expected test reports");
    };
    rows.to_vec()
        .into_iter()
        .map(|row| {
            let RuntimeValue::Tuple(f) = row else {
                panic!("expected a report tuple");
            };
            let t = |i: usize| f[i].display();
            (t(0), f[1] == RuntimeValue::Bool(true), t(2), t(3), t(4))
        })
        .collect()
}

fn module(params: Value, inst: Value, eff: Value) -> Value {
    json!({"ir_version": 2, "name": "fs/case", "declarations": [{
        "bind": "f", "k": "fn", "in": params, "out": {"sum": ["str", "bool"]}, "eff": eff,
        "body": {"b": [{"p": [], "i": [inst], "t": ["ret", "%0"]}]}
    }]})
}

#[test]
fn example_passes_on_both_interpreters_with_equal_steps() {
    let files = compile(&read("examples/files.bfc"), "files.bfc");
    let guest = guest();
    let host = run_tests(&files, &VmConfig::pure_default());
    let on_guest = guest_tests(&guest, &files);
    assert_eq!(host.len(), 5);
    assert_eq!(on_guest.len(), host.len());
    for (h, g) in host.iter().zip(&on_guest) {
        let h = serde_json::to_value(h).unwrap();
        assert_eq!(h["status"], "passed", "{h}");
        assert!(g.1, "{g:?}");
        assert_eq!(h["name"], g.0);
        assert_eq!(h["steps"].to_string(), g.2, "{}", g.0);
        assert_eq!(h["contract_steps"].to_string(), g.3, "{}", g.0);
    }
}

#[test]
fn guest_encodes_the_operations_exactly_as_the_host_does() {
    let guest = guest();
    let eff = json!(["fs.write"]);
    for (code, params, inst) in [
        (
            0x75,
            json!(["str", "bytes", "bool"]),
            json!([0, "fs_write", "$0", "$1", "$2"]),
        ),
        (
            0x76,
            json!(["str", "str"]),
            json!([0, "fs_rename", "$0", "$1"]),
        ),
        (0x77, json!(["str"]), json!([0, "fs_remove", "$0"])),
    ] {
        let wire = serde_json::to_vec(&module(params, inst, eff.clone())).unwrap();
        let host = encode_module(&compile(&wire, "case.bf2.json")).unwrap();
        assert!(host.windows(2).any(|w| w == [0, code]), "opcode {code:#x}");
        let entry = "selfhost.compile_wire_to_bf";
        let built = call(&guest, entry, vec![RuntimeValue::bytes(wire)]).unwrap();
        assert_eq!(built, RuntimeValue::bytes(host));
    }
    assert_eq!(effects_to_bits(&[Effect::FsWrite].into()), 0x40);
    assert_eq!(effects_from_bits(0x44).unwrap().len(), 2);
    assert!(effects_from_bits(0x80).is_err());
}

#[test]
fn both_checkers_reject_the_same_mistakes() {
    let guest = guest();
    let (all, none) = (json!(["fs.write"]), json!([]));
    let read_only = json!(["fs.read"]);
    for (code, params, inst, eff) in [
        (
            "E_EFFECT",
            json!(["str"]),
            json!([0, "fs_remove", "$0"]),
            none,
        ),
        (
            "E_EFFECT",
            json!(["str"]),
            json!([0, "fs_write", "$0", "$0", true]),
            read_only,
        ),
        (
            "E_TYPE",
            json!(["str"]),
            json!([0, "fs_write", "$0", "$0", true]),
            all.clone(),
        ),
        (
            "E_TYPE",
            json!(["str", "bytes"]),
            json!([0, "fs_write", "$0", "$1", 1]),
            all.clone(),
        ),
        (
            "E_TYPE",
            json!(["str", "bytes"]),
            json!([0, "fs_rename", "$0", "$1"]),
            all.clone(),
        ),
        (
            "E_TYPE",
            json!(["bytes"]),
            json!([0, "fs_remove", "$0"]),
            all,
        ),
    ] {
        let wire = serde_json::to_vec(&module(params, inst.clone(), eff)).unwrap();
        let host = Compiler::without_cache().compile_wire(&wire, "bad.bf2.json");
        assert!(!host.success(), "{inst}");
        let entry = "selfhost.compile_wire_to_bf";
        let err = call(&guest, entry, vec![RuntimeValue::bytes(wire)]).unwrap_err();
        // The guest stops at the first problem, the host reports all of them.
        let codes: Vec<&str> = host.diagnostics.iter().map(|d| d.code.as_str()).collect();
        assert!(err.starts_with("E_"), "{inst}: {err}");
        assert!(codes.contains(&code), "{inst}: {codes:?}");
        assert!(
            codes.iter().any(|c| err.starts_with(c)),
            "{inst}: {codes:?} {err}"
        );
    }
}

#[test]
fn writing_without_a_mock_or_grant_is_denied() {
    let source = b"test t eff(fs.write):(match (fs_remove \"a\") ((_) ()) ((_) ()))";
    let m = compile(source, "denied.bfc");
    let host = serde_json::to_value(&run_tests(&m, &VmConfig::pure_default())[0]).unwrap();
    assert!(host.to_string().contains("E_CAPABILITY"), "{host}");
    assert!(host.to_string().contains("fs.write"), "{host}");
    let on_guest = &guest_tests(&guest(), &m)[0];
    assert!(
        !on_guest.1 && on_guest.4.starts_with("E_CAPABILITY"),
        "{on_guest:?}"
    );
}
