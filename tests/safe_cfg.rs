use baifai::binary::decode_module;
use baifai::ir::{Module, VerificationCert};
use baifai::selfhost::{self_build, self_build_limited};
use baifai::verify::{verify_module, VerifyOptions};
use baifai::vm::{run_tests, VmConfig};
use serde_json::{json, Value};

const SEED: &[u8] = include_bytes!("../examples/selfhost.bf");
fn build(doc: &Value) -> Module {
    let guest = self_build(
        SEED,
        &serde_json::to_vec(doc).unwrap(),
        5_000_000,
        false,
        true,
    )
    .unwrap();
    decode_module(&guest.bytes).unwrap()
}

fn proved(doc: &Value, alias: &str) -> bool {
    let mut m = build(doc);
    let options = VerifyOptions {
        max_cases: 1,
        max_steps_per_case: 40,
        smt_solver: None,
        enabled_tactics: ["tactic.safe_cfg".into()].into(),
    };
    // A preloaded label must never be sufficient for the caller.
    for id in m.nodes.keys() {
        m.certs.insert(
            *id,
            VerificationCert::Proven {
                tier: 1,
                solver: "forged".into(),
            },
        );
    }
    verify_module(&mut m, &options);
    matches!(&m.certs[&m.aliases[alias]], VerificationCert::Proven{solver,..} if solver=="native-safe-cfg-v1")
}

#[test]
fn validates_guard_entry_recurrence_and_call_closure() {
    let doc = json!({"ir_version":2,"name":"rank","declarations":[
        {"bind":"steps","k":"fn","in":["i64"],"out":"i64","eff":[],"body":{"b":[
            {"p":[],"i":[],"t":["jmp",[1,0,"$0"]]},
            {"p":["i64","i64"],"i":[[0,"copy","^0"],[1,"copy","^1"],[2,"ge","%0","$0"]],"loop":true,"dec":"%1","t":["br","%2",[3],[2]]},
            {"p":[],"i":[[3,"wadd","%0",1],[4,"wsub","$0","%3"]],"t":["jmp",[1,"%3","%4"]]},
            {"p":[],"i":[],"t":["ret","%0"]}]}},
        {"bind":"wrapper","k":"fn","in":["i64"],"out":"i64","eff":[],"body":{"b":[
            {"p":[],"i":[[0,"call","@steps","$0"]],"t":["ret","%0"]}]}}
    ]});
    assert!(proved(&doc, "wrapper"));
    for (path, replacement) in [
        ("/0/t/1/1", json!(-1)),
        ("/0/t/1/2", json!(1)),
        ("/1/i/2/1", json!("gt")),
        ("/1/t", json!(["br", "%2", [2], [3]])),
        ("/1/dec", json!("%0")),
        ("/2/i/0/3", json!(2)),
        ("/2/i/1/3", json!("%0")),
        ("/2/t/1/1", json!("%0")),
        ("/2/t/1/2", json!("%1")),
        ("/3/t", json!(["trap", "bad"])),
        ("/2/i/0/1", json!("add")),
    ] {
        let mut bad = doc.clone();
        *bad["declarations"][0]["body"]["b"]
            .pointer_mut(path)
            .unwrap() = replacement;
        assert!(!proved(&bad, "wrapper"), "{path}");
    }
}

#[test]
fn digit_loop_cannot_omit_fuel_or_exit() {
    let doc = json!({"ir_version":2,"name":"digits","declarations":[
        {"bind":"digits","k":"fn","in":["i64"],"out":"i64","eff":[],"body":{"b":[
            {"p":[],"i":[],"t":["jmp",[1,"$0",19]]},
            {"p":["i64","i64"],"i":[[0,"copy","^0"],[1,"copy","^1"],[2,"eq","%0",0]],"loop":true,"dec":"%1","t":["br","%2",[3],[2]]},
            {"p":[],"i":[[3,"div","%0",10],[4,"wsub","%1",1]],"t":["jmp",[1,"%3","%4"]]},
            {"p":[],"i":[],"t":["ret","%0"]}]}}
    ]});
    assert!(proved(&doc, "digits"));
    for (path, replacement) in [
        ("/0/t/1/2", json!(18)),
        ("/1/i/2/3", json!(1)),
        ("/1/t", json!(["br", "%2", [2], [3]])),
        ("/2/i/0/3", json!(0)),
        ("/2/i/0/3", json!(-1)),
        ("/2/i/0/3", json!(2)),
        ("/2/i/1/3", json!(0)),
        ("/2/t/1/1", json!("%0")),
    ] {
        let mut bad = doc.clone();
        *bad["declarations"][0]["body"]["b"]
            .pointer_mut(path)
            .unwrap() = replacement;
        assert!(!proved(&bad, "digits"), "{path}");
    }
}

#[test]
fn vm_budgets_charge_before_growth_and_share_across_calls() {
    let doc = json!({"ir_version":2,"name":"limits","declarations":[
        {"bind":"msg","k":"fn","in":[],"out":"unit","eff":["io.out"],"body":{"b":[
            {"p":[],"i":[[0,"const_str","π"],[1,"emit","%0"]],"t":["ret",null]}]}},
        {"bind":"test","k":"test","in":[],"out":"unit","eff":["io.out"],"body":{"b":[
            {"p":[],"i":[[0,"call","@msg"],[1,"call","@msg"]],"t":["ret",null]}]}}
    ]});
    let m = build(&doc);
    let mut cfg = VmConfig::pure_default().with_io(true);
    cfg.max_output_bytes = Some(6);
    assert_eq!(run_tests(&m, &cfg)[0].output, "π\nπ\n");
    cfg.max_output_bytes = Some(5);
    let test = &run_tests(&m, &cfg)[0];
    assert_eq!(test.output, "π\n");
    assert_eq!(
        test.diagnostic.as_ref().unwrap().details["resource"],
        "output_bytes"
    );
    cfg.max_heap_bytes = Some(0);
    assert_eq!(
        run_tests(&m, &cfg)[0].diagnostic.as_ref().unwrap().code,
        "E_RESOURCE"
    );

    let mut code = vec![json!([0, "const_bytes", "ff"])];
    for i in 1..=40 {
        let arg = format!("%{}", i - 1);
        code.push(json!([i, "bytes_concat", arg, arg]));
    }
    let growing = build(&json!({"ir_version":2,"name":"exp","declarations":[
        {"bind":"grow","k":"test","in":[],"out":"unit","eff":[],"body":{"b":[
        {"p":[],"i":code,"t":["ret",null]}]}}]}));
    cfg.max_heap_bytes = Some(4096);
    let stopped = &run_tests(&growing, &cfg)[0];
    assert!(stopped.steps < 15);
    assert_eq!(
        stopped.diagnostic.as_ref().unwrap().details["resource"],
        "heap_bytes"
    );
}

#[test]
fn compilation_respects_both_limits() {
    let wire = include_bytes!("../examples/io.wire.json");
    let size = include_bytes!("../examples/io.bf").len();
    let compile =
        |heap, out| self_build_limited(SEED, wire, 5_000_000, false, true, heap, Some(out));
    assert!(compile(None, size).is_ok());
    assert_eq!(
        compile(None, size - 1).err().unwrap()[0].details["resource"],
        "output_bytes"
    );
    assert_eq!(
        compile(Some(0), size).err().unwrap()[0].details["resource"],
        "heap_bytes"
    );
}

#[test]
fn cyclic_type_arena_is_an_error_value_instead_of_a_recursive_trap() {
    use baifai::ir::Type;
    use baifai::vm::{RuntimeValue as V, Vm};
    let source = include_bytes!("../compiler/compiler.bf2.json");
    let m = baifai::wire::decode_wire_json(source).unwrap();
    let parser = m.resolve_node("wire.parse_type").unwrap();
    let row = V::tuple(vec![
        V::I64(5),
        V::I64(0),
        V::str(String::new()),
        V::list(Type::I64, vec![]),
        V::map(
            Type::Str,
            Type::I64,
            [(V::str("list".to_string()), V::I64(0))].into(),
        ),
    ]);
    let Type::List(ty) = &parser.params[2] else {
        panic!()
    };
    let Type::Map(key, val) = &parser.params[3] else {
        panic!()
    };
    let args = vec![
        V::list(row.runtime_type(), vec![row]),
        V::I64(0),
        V::list((**ty).clone(), vec![]),
        V::map((**key).clone(), (**val).clone(), Default::default()),
    ];
    let value = Vm::new(&m, VmConfig::pure_default(), None)
        .eval_function(parser, args)
        .unwrap();
    assert!(matches!(value,V::Sum{tag:0,payload,..} if payload.display().starts_with("E_WIRE")));
}

#[test]
fn later_block_definition_is_type_checked_before_its_uses() {
    use baifai::verify::verify_total_proof_gate;
    use baifai::vm::{RuntimeValue, Vm};
    use baifai::Compiler;

    let mut doc = json!({"ir_version":2,"name":"order","declarations":[
        {"bind":"f","k":"fn","in":[],"out":"i64","eff":[],"body":{"b":[
            {"p":[],"i":[],"t":["jmp",[2]]},
            {"p":[],"i":[[1,"wadd","%0",1]],"t":["ret","%1"]},
            {"p":[],"i":[[0,"const_str","x"]],"t":["jmp",[1]]}]}}
    ]});
    let invalid =
        Compiler::without_cache().compile_wire(&serde_json::to_vec(&doc).unwrap(), "order");
    assert!(!invalid.success());
    let mut module = invalid.module.unwrap();
    module.total_proven = true;
    let gate = verify_total_proof_gate(&mut module, &VerifyOptions::strict_total());
    assert!(!gate.passed && !module.total_proven && module.certs.is_empty());
    assert!(!gate.diagnostics.is_empty());

    doc["declarations"][0]["body"]["b"][2]["i"][0] = json!([0, "copy", 41]);
    let mut m = build(&doc);
    assert!(verify_total_proof_gate(&mut m, &VerifyOptions::strict_total()).passed);
    let value = Vm::new(&m, VmConfig::pure_default(), None)
        .eval_function(m.resolve_node("f").unwrap(), vec![])
        .unwrap();
    assert_eq!(value, RuntimeValue::I64(42));
}

#[test]
fn limited_trace_and_failure_keep_large_values_out_of_diagnostics() {
    let wire = json!({"ir_version":2,"name":"preview","declarations":[
        {"bind":"bad","k":"fn","in":["bytes"],"out":"i64","eff":[],"body":{"b":[
            {"p":[],"i":[[0,"div",1,0]],"t":["ret","%0"]}]}},
        {"bind":"test","k":"test","in":[],"out":"unit","eff":[],"body":{"b":[
            {"p":[],"i":[[0,"const_bytes","ff".repeat(4097)],[1,"call","@bad","%0"]],"t":["ret",null]}]}}
    ]});
    let m = build(&wire);
    let cfg = VmConfig {
        record_trace: true,
        max_heap_bytes: Some(65536),
        ..VmConfig::pure_default()
    };
    let result = &run_tests(&m, &cfg)[0];
    assert_eq!(result.diagnostic.as_ref().unwrap().code, "E_DIV_ZERO");
    for report in [
        serde_json::to_string(&result.diagnostic).unwrap(),
        serde_json::to_string(&result.trace).unwrap(),
    ] {
        assert!(report.contains("large VM value"));
        assert!(!report.contains("ffffffffffffffffffff"));
    }
}

#[test]
fn exceptional_divisors_need_both_guards() {
    let source: Value =
        serde_json::from_slice(include_bytes!("../compiler/compiler.bf2.json")).unwrap();
    for alias in ["vm.checked_mul", "vm.checked_div", "vm.checked_mod"] {
        let mut f = source["declarations"]
            .as_array()
            .unwrap()
            .iter()
            .find(|f| f["bind"] == alias)
            .unwrap()
            .clone();
        f["out"] = json!({"sum":["str","i64"]});
        for b in f["body"]["b"].as_array_mut().unwrap() {
            for i in b["i"].as_array_mut().unwrap() {
                if i[1] == "inj" {
                    i[3] = json!({"sum":["str","i64"]});
                }
            }
        }
        let doc = json!({"ir_version":2,"name":"divide","declarations":[f]});
        assert!(proved(&doc, alias), "{alias}");
        for b in [0, 2] {
            let mut mutant = doc.clone();
            mutant["declarations"][0]["body"]["b"][b]["t"]
                .as_array_mut()
                .unwrap()
                .swap(2, 3);
            assert!(!proved(&mutant, alias), "{alias} guard {b}");
        }
    }
}

#[test]
fn checked_offsets_do_not_wrap_at_integer_extremes() {
    use baifai::vm::{RuntimeValue as V, Vm};
    let module =
        baifai::wire::decode_wire_json(include_bytes!("../compiler/compiler.bf2.json")).unwrap();
    let eval = |name: &str, start: i64| {
        Vm::new(&module, VmConfig::pure_default(), None)
            .eval_function(
                module.resolve_node(name).unwrap(),
                vec![V::bytes(b" 42".to_vec()), V::I64(start)],
            )
            .unwrap()
    };
    for offset in [i64::MIN, -1, i64::MAX] {
        assert_eq!(eval("json.skip_ws", offset), V::I64(offset));
        for name in ["bin.parse_u32_bytes", "json.parse_int"] {
            assert!(matches!(eval(name, offset), V::Sum { tag: 0, .. }));
        }
    }
    assert_eq!(eval("json.skip_ws", 0), V::I64(1));
    assert!(
        matches!(eval("bin.parse_u32_bytes",1),V::Sum{tag:1,payload,..} if *payload==V::I64(42))
    );
}

#[test]
fn mutual_recursion_needs_descent_on_every_edge() {
    let peer = |name: &str, other: &str, answer: i64| {
        json!({
            "bind":name,"k":"fn","in":["i64"],"out":"i64","eff":[],
            "dec":{"b":[{"p":[],"i":[[0,"lt","$0",0],[1,"sel","%0",0,"$0"]],"t":["ret","%1"]}]},
            "body":{"b":[
                {"p":[],"i":[[0,"wsub","$0",1],[1,"ge","%0",0],[2,"lt","%0","$0"],[3,"and","%1","%2"]],"t":["br","%3",[1],[2]]},
                {"p":[],"i":[[4,"call",other,"%0"]],"t":["ret","%4"]},
                {"p":[],"i":[],"t":["ret",answer]}]}
        })
    };
    let doc = json!({"ir_version":2,"name":"mutual","declarations":[
        peer("a","@b",0),peer("b","@a",1)
    ]});
    assert!(proved(&doc, "a") && proved(&doc, "b"));
    for (path, value) in [
        ("/body/b/0/i/2/1", json!("le")),
        ("/body/b/0/i/1/3", json!(-1)),
        ("/body/b/1/i/0/3", json!("$0")),
        ("/dec/b/0/i/1/3", json!(1)),
    ] {
        let mut bad = doc.clone();
        *bad["declarations"][0].pointer_mut(path).unwrap() = value;
        assert!(!proved(&bad, "b"), "{path}");
    }
}

#[test]
fn guest_parser_and_byte_block_boundaries() {
    use baifai::vm::{RuntimeValue as V, Vm};
    use sha2::{Digest, Sha256};
    let module =
        baifai::wire::decode_wire_json(include_bytes!("../compiler/compiler.bf2.json")).unwrap();
    let eval = |name: &str, s: &[u8]| {
        Vm::new(
            &module,
            VmConfig {
                max_steps: 1_000_000,
                ..VmConfig::pure_default()
            },
            None,
        )
        .eval_function(
            module.resolve_node(name).unwrap(),
            vec![V::bytes(s.to_vec())],
        )
        .unwrap()
    };
    for s in [
        r#"[{"hey":[1,"a\nb","\u0041",{}]}]"#,
        r#"{"a":{"b":[[],false,null]}}"#,
    ] {
        assert!(
            matches!(eval("json.parse", s.as_bytes()), V::Sum { tag: 1, .. }),
            "{s}"
        );
    }
    for s in ["[", "[1,", "{\"a\":", "\"abc", "[1,]", "{\"a\":1,}"] {
        assert!(
            matches!(eval("json.parse", s.as_bytes()), V::Sum { tag: 0, .. }),
            "{s}"
        );
    }
    for n in [0, 1, 55, 56, 63, 64, 65, 119, 120, 127, 128, 129] {
        let bytes: Vec<u8> = (0..n).collect();
        assert_eq!(
            eval("sha256.digest", &bytes),
            V::bytes(Sha256::digest(&bytes).to_vec())
        );
    }
}

#[test]
fn compiler_proof_is_complete_and_matches_the_archived_report() {
    let mut m =
        baifai::wire::decode_wire_json(include_bytes!("../compiler/compiler.bf2.json")).unwrap();
    let opts = VerifyOptions {
        max_cases: 0,
        max_steps_per_case: 1,
        smt_solver: None,
        enabled_tactics: ["tactic.safe_cfg".into()].into(),
    };
    let reports = verify_module(&mut m, &opts);
    assert_eq!(reports.len(), 178);
    assert!(reports.iter().all(|r|matches!(&r.certificate,VerificationCert::Proven{solver,..} if solver=="native-safe-cfg-v1")));
    let archived: Value =
        serde_json::from_slice(include_bytes!("../evolution/compiler-safety.json")).unwrap();
    assert_eq!(archived["reports"], json!(reports));
}
