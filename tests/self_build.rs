use baifai::binary::{decode_module, encode_module};
use baifai::selfhost::self_build;
use baifai::source::{expand_type_pool, module_to_source};
use baifai::wire::{decode_wire_json, decode_wire_value};
use serde_json::{json, Value};
use std::process::Command;

const SOURCE: &[u8] = include_bytes!("../compiler/compiler.bf2.json");

fn compiler() -> Vec<u8> {
    encode_module(&decode_wire_json(SOURCE).unwrap()).unwrap()
}

#[test]
fn compiler_source_has_no_stale_references_and_roundtrips() {
    let mut source: Value = serde_json::from_slice(SOURCE).unwrap();
    let module = decode_wire_value(&source).unwrap();
    assert_eq!(module_to_source(&module).unwrap(), source);
    assert!(!source.to_string().contains("\"call\",\"#"));
    assert!(!module.has_holes());
    assert!(module.nodes.values().all(|n| n.effects.is_empty()));
    expand_type_pool(&mut source).unwrap();
    assert!(SOURCE.len() * 2 < serde_json::to_vec(&source).unwrap().len());
    assert_eq!(decode_wire_value(&source).unwrap(), module);
    for name in ["core", "io", "holes", "raytracer", "selfhost"] {
        let binary = std::fs::read(format!("examples/{name}.bf")).unwrap();
        let editable = module_to_source(&decode_module(&binary).unwrap()).unwrap();
        let rebuilt = encode_module(&decode_wire_value(&editable).unwrap()).unwrap();
        assert_eq!(rebuilt, binary);
    }
}

#[test]
fn both_compilers_understand_pooled_types_and_reject_invalid_references() {
    let guest = compiler();
    let mut doc = json!({"ir_version":2,"name":"novel","type_pool":[{"list":"i64"},{"sum":["unit","str"]}],
        "declarations":[{"k":"fn","bind":"make","in":[{"tuple":[0,1]}],"out":0,"eff":[],
            "body":{"b":[{"p":[],"i":[[0,"list_of","i64",0,1,999],[1,"map_new","str",0],[2,"inj",0,1,null]],"t":["ret","%0"]}]}}]});
    let wire = serde_json::to_vec(&doc).unwrap();
    let build = self_build(&guest, &wire, 5_000_000, false, true).unwrap();
    assert_eq!(build.report["cross_checked"], true);
    assert_eq!(
        build.bytes,
        encode_module(&decode_wire_json(&wire).unwrap()).unwrap()
    );
    let mut changed = doc.clone();
    changed["declarations"][0]["body"]["b"][0]["i"][0][5] = json!(1234);
    let changed = self_build(
        &guest,
        &serde_json::to_vec(&changed).unwrap(),
        5_000_000,
        false,
        false,
    )
    .unwrap();
    assert_ne!(build.bytes, changed.bytes);
    for pool in [json!([]), json!([0]), json!([{"list":0}]), json!({})] {
        doc["type_pool"] = pool;
        assert!(decode_wire_value(&doc).is_err());
        let result = self_build(
            &guest,
            &serde_json::to_vec(&doc).unwrap(),
            5_000_000,
            false,
            false,
        );
        assert!(matches!(result,Err(ref d) if d[0].code=="E_WIRE"));
    }
}

#[test]
fn guest_build_checks_abi_holes_and_budget_before_returning_bytes() {
    let guest = compiler();
    let wire = include_bytes!("../examples/holes.wire.json");
    assert!(
        matches!(self_build(&guest,wire,2_000_000,false,false),Err(ref d) if d[0].code=="E_PARTIAL_MODULE")
    );
    assert_eq!(
        self_build(&guest, wire, 2_000_000, true, false)
            .unwrap()
            .bytes,
        include_bytes!("../examples/holes.bf")
    );
    assert!(matches!(self_build(&guest,wire,1,false,false),Err(ref d) if d[0].code=="E_RESOURCE"));
    let mut bad = decode_module(&guest).unwrap();
    bad.aliases.insert(
        "selfhost.compile_wire_to_bf".to_owned(),
        bad.aliases["selfhost.check_bf"],
    );
    assert!(
        matches!(self_build(&encode_module(&bad).unwrap(),wire,1,false,false),Err(ref d) if d[0].code=="E_BOOTSTRAP")
    );
}

#[test]
fn failed_bootstrap_and_failed_build_preserve_previous_output() {
    let out = std::env::temp_dir().join(format!("baifai-build-{}-sentinel.bf", std::process::id()));
    std::fs::write(&out, b"last good build").unwrap();
    for args in [
        vec![
            "bootstrap",
            "--stage1",
            "examples/core.bf",
            "--wire",
            "examples/io.wire.json",
            "--output-stage2",
        ],
        vec![
            "self-build",
            "--compiler",
            "examples/selfhost.bf",
            "examples/holes.wire.json",
        ],
    ] {
        let output = Command::new(env!("CARGO_BIN_EXE_baifai"))
            .arg("--json")
            .args(args)
            .arg(&out)
            .output()
            .unwrap();
        assert!(!output.status.success());
        let response: Value = serde_json::from_slice(&output.stdout).unwrap();
        assert!(matches!(
            response["diagnostics"][0]["code"].as_str(),
            Some("E_BOOTSTRAP_MISMATCH" | "E_PARTIAL_MODULE")
        ));
        assert_eq!(std::fs::read(&out).unwrap(), b"last good build");
    }
    std::fs::remove_file(out).unwrap();
}

/// The layout of a download: `bin/baifai` next to `baifai/compiler.bf`, called
/// through a link from a folder on the search path.
#[cfg(unix)]
#[test]
fn a_linked_command_finds_the_compiler_of_its_own_download() {
    let dir = std::env::temp_dir().join(format!("baifai-download-{}", std::process::id()));
    for part in ["bin", "baifai", "path"] {
        std::fs::create_dir_all(dir.join(part)).unwrap();
    }
    std::fs::copy(env!("CARGO_BIN_EXE_baifai"), dir.join("bin/baifai")).unwrap();
    std::fs::write(dir.join("baifai/compiler.bf"), compiler()).unwrap();
    std::fs::write(
        dir.join("hello.bfc"),
        "!bf2 hello\nfn greet(S)->S:(str_concat \"Hello, \" $0)\ntest run eff(io.out):(emit (@greet \"BAIFAI\"))\n",
    )
    .unwrap();
    std::os::unix::fs::symlink("../bin/baifai", dir.join("path/baifai")).unwrap();
    let build = || {
        let output = Command::new(dir.join("path/baifai"))
            .args(["--json", "build-total", "hello.bfc", "hello.bf"])
            .current_dir(&dir)
            .env_remove("BAIFAI_COMPILER")
            .output()
            .unwrap();
        let response: Value = serde_json::from_slice(&output.stdout).unwrap();
        (output.status.success(), response)
    };
    let (ok, response) = build();
    assert!(ok, "{response}");
    std::fs::remove_file(dir.join("baifai/compiler.bf")).unwrap();
    let (ok, response) = build();
    assert!(!ok);
    let message = response["diagnostics"][0]["message"].as_str().unwrap();
    assert!(message.contains("baifai/compiler.bf"), "{message}");
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn compiler_refines_tied_mutual_recursion_independently_of_source_order() {
    let guest = compiler();
    for n in [2, 3, 5] {
        let mut ids = Vec::new();
        for reverse in [false, true] {
            let name = |i: usize| format!("role{}", if reverse { n - 1 - i } else { i });
            let mut decls: Vec<_>=(0..n).map(|i|json!({
                "k":"fn","bind":name(i),"in":["i64"],"out":"i64","eff":[],
                "dec":{"b":[{"p":[],"i":[],"t":["ret","$0"]}]},
                "body":{"b":[
                    {"p":[],"i":[[0,"le","$0",0]],"t":["br","%0",[1],[2]]},
                    {"p":[],"i":[],"t":["ret",if n>2 && i==n-1 {7} else {0}]},
                    {"p":[],"i":[[1,"sub","$0",1],[2,"call",format!("@{}",name((i+1)%n)),"%1"]],"t":["ret","%2"]}
                ]}
            })).collect();
            if reverse {
                decls.reverse();
            }
            let wire =
                serde_json::to_vec(&json!({"ir_version":2,"name":"cycle","declarations":decls}))
                    .unwrap();
            let built = self_build(&guest, &wire, 5_000_000, false, true).unwrap();
            let module = decode_module(&built.bytes).unwrap();
            ids.push(module.aliases[&name(0)]);
        }
        // With no distinguishing constant the two-cycle has a genuine symmetry.
        if n > 2 {
            assert_eq!(ids[0], ids[1]);
        }
    }
}

#[test]
fn source_export_preserves_reserved_names_and_tied_scc_identities() {
    let guest = compiler();
    let mut base = decode_wire_value(&json!({
        "ir_version":2, "name":"aliases", "declarations":[
            {"k":"fn","bind":"z","in":[],"out":"i64","eff":[],
             "body":{"b":[{"p":[],"i":[],"t":["ret",42]}]}},
            {"k":"fn","bind":"caller","in":[],"out":"i64","eff":[],
             "body":{"b":[{"p":[],"i":[[0,"call","@z"]],"t":["ret","%0"]}]}}
        ]
    }))
    .unwrap();
    let target = base.aliases.remove("z").unwrap();
    base.aliases.insert("self".into(), target);
    let refused = module_to_source(&base).unwrap_err();
    assert_eq!(refused[0].code, "E_WIRE", "{refused:?}");
    base.aliases.remove("self");
    // An old module may have a name that no source can give any more. The export shows it.
    base.aliases.insert("".into(), target);
    let source = serde_json::to_vec(&module_to_source(&base).unwrap()).unwrap();
    let refused = self_build(&guest, &source, 5_000_000, false, true).err();
    assert_eq!(refused.unwrap()[0].code, "E_WIRE");
    base.aliases.remove("");
    base.aliases.insert("none".into(), target);
    let mut both = base.clone();
    both.aliases.insert("z".into(), target);
    let peer = |name: &str, other: &str| {
        json!({
            "k":"fn","bind":name,"in":["i64"],"out":"i64","eff":[],
            "dec":{"b":[{"p":[],"i":[],"t":["ret","$0"]}]},
            "body":{"b":[
                {"p":[],"i":[[0,"le","$0",0]],"t":["br","%0",[1],[2]]},
                {"p":[],"i":[],"t":["ret",0]},
                {"p":[],"i":[[1,"sub","$0",1],[2,"call",other,"%1"]],"t":["ret","%2"]}
            ]}
        })
    };
    let tied = decode_wire_value(&json!({"ir_version":2,"name":"tied",
        "aliases":{"a":"@right"},
        "declarations":[peer("left","@right"),peer("right","@left")]
    }))
    .unwrap();
    for module in [base, both, tied] {
        let source = module_to_source(&module).unwrap();
        let rebuilt = self_build(
            &guest,
            &serde_json::to_vec(&source).unwrap(),
            5_000_000,
            false,
            true,
        )
        .unwrap();
        assert_eq!(rebuilt.bytes, encode_module(&module).unwrap());
    }
}

#[test]
fn guest_rejects_wrong_json_kinds_instead_of_reading_empty_collections() {
    let guest = compiler();
    let valid = json!({"ir_version":2,"name":"kinds","aliases":{},"declarations":[{
        "k":"test","bind":"t","in":[],"out":"unit","eff":[],
        "mocks":{"clock":[1],"fs":{"x":"ok"}},
        "body":{"b":[{"p":[],"i":[],"t":["ret",null]}]}
    }]});
    self_build(
        &guest,
        &serde_json::to_vec(&valid).unwrap(),
        5_000_000,
        false,
        true,
    )
    .unwrap();
    for (path, wrong) in [
        ("/aliases", json!([])),
        ("/aliases", json!({"other":12})),
        ("/declarations/0/in", json!("i64")),
        ("/declarations/0/eff", json!("io.out")),
        ("/declarations/0/body/b/0/p", json!(false)),
        ("/declarations/0/body/b/0/i", json!({})),
        ("/declarations/0/mocks", json!([])),
        ("/declarations/0/mocks/clock", json!(1)),
        ("/declarations/0/mocks/clock/0", json!(true)),
        ("/declarations/0/mocks/fs", json!([])),
        ("/declarations/0/mocks/fs/x", json!(1)),
    ] {
        let mut bad = valid.clone();
        *bad.pointer_mut(path).unwrap() = wrong;
        assert!(decode_wire_value(&bad).is_err(), "{path}");
        let result = self_build(
            &guest,
            &serde_json::to_vec(&bad).unwrap(),
            5_000_000,
            false,
            false,
        );
        assert!(matches!(result,Err(ref d) if d[0].code=="E_WIRE"), "{path}");
    }
}

#[test]
fn self_build_contributes_measured_work_only_to_active_sessions() {
    use baifai::evolve::SessionTelemetry;
    let dir = std::env::temp_dir().join(format!("baifai-guest-session-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let session = dir.join(".baifai-session.json");
    std::fs::write(dir.join("compiler.bf"), compiler()).unwrap();
    let run = |name: &str| {
        let input = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join(format!("examples/{name}.wire.json"));
        Command::new(env!("CARGO_BIN_EXE_baifai"))
            .current_dir(&dir)
            .args(["self-build", "--compiler", "compiler.bf", "--json"])
            .arg(input)
            .arg("out.bf")
            .output()
            .unwrap()
    };
    assert!(run("core").status.success());
    assert!(!session.exists());
    SessionTelemetry::default().save(&session);
    let built = run("core");
    assert!(built.status.success());
    let report: Value = serde_json::from_slice(&built.stdout).unwrap();
    assert!(!run("holes").status.success());
    let tele = SessionTelemetry::load_or_init(&session, None);
    assert_eq!(tele.assemble_or_patch_attempts, 2);
    assert_eq!(tele.failed_check_attempts, 1);
    assert_eq!(tele.diagnostics_encountered["E_PARTIAL_MODULE"], 1);
    assert_eq!(
        tele.last_program_id.as_deref(),
        report["program_id"].as_str()
    );
    assert_eq!(
        tele.total_vm_steps,
        report["compile_steps"].as_u64().unwrap()
    );
    assert_eq!(
        tele.wire_bytes_per_node_avg as usize,
        include_bytes!("../examples/core.wire.json").len() / 6
    );
    assert!(tele.genes_exercised.is_empty());
    // The refused build has put the module of the first one aside.
    for f in ["compiler.bf", "out.bf.old", ".baifai-session.json"] {
        std::fs::remove_file(dir.join(f)).unwrap();
    }
    std::fs::remove_dir(dir).unwrap();
}

#[test]
fn compact_guest_preserves_short_signatures_and_checked_fields() {
    let guest = compiler();
    let src = b"!bf2 os\nfn read 1:(bits $0 63 1)\nfn set 2:(putbits $0 8 8 $1)";
    let explicit = b"!bf2 os\nfn read(I)->I:(band (>>> $0 63) 1)\nfn set(I I)->I:(bor (band $0 -65281) (<< (band $1 255) 8))";
    let built = self_build(&guest, src, 5000000, false, false).unwrap();
    assert_eq!(built.report["frontend"], "compact");
    assert_eq!(built.report["cross_checked"], true);
    assert_eq!(
        built.bytes,
        encode_module(&decode_wire_json(explicit).unwrap()).unwrap()
    );
    assert!(self_build(&guest, src, 1, false, false).is_err());
    for bad in [
        "(bits $0 63 2)",
        "(bits $0 0 0)",
        "(putbits $0 -1 1 0)",
        "(bits $0 $0 1)",
        "(bits $0 0 4294967295)",
    ] {
        assert!(decode_wire_json(format!("!bf2 bad\nfn f 1:{bad}").as_bytes()).is_err());
    }
    assert!(decode_wire_json(b"!bf2 bad\nfn f 9:0").is_err());
}

#[test]
fn assemble_requires_the_guest_and_keeps_the_last_good_output() {
    let path = std::env::temp_dir().join(format!("baifai-guest-{}.bf", std::process::id()));
    std::fs::write(&path, b"prior").unwrap();
    for command in ["assemble", "build-total"] {
        let output = Command::new(env!("CARGO_BIN_EXE_baifai"))
            .args([command, "experiments/pi3/kernel.bfc"])
            .arg(&path)
            .args(["--json", "--no-cache"])
            .env("BAIFAI_COMPILER", "examples/core.bf")
            .output()
            .unwrap();
        assert!(!output.status.success());
        assert_eq!(
            serde_json::from_slice::<Value>(&output.stdout).unwrap()["diagnostics"][0]["code"],
            "E_BOOTSTRAP"
        );
        assert_eq!(std::fs::read(&path).unwrap(), b"prior");
    }
    std::fs::remove_file(path).unwrap();
}

#[test]
fn packed_transactions_validate_before_publishing_a_word() {
    use baifai::ir::Type;
    use baifai::vm::{run_tests, RuntimeValue as V, Vm, VmConfig};

    let guest = match std::env::var_os("BAIFAI_COMPILER") {
        Some(pin) => std::fs::read(pin).unwrap(),
        None => compiler(), // Stage 0 for a standalone cargo test.
    };
    let mut src = include_str!("../examples/packed.bfc").to_owned();
    src.push_str(
        r#"
packed Full(v i64)
packed Edge(lo u63 sign i1)
packed Signed(z i4 a i4)
packed Flags(a B b B)
adt Outcome = Committed | Guard | Field(I)
fn explain(Job I I)->(* B Job Outcome):
  (txn_reason Job $0 (field Job pending $0) code $1 pending false delta $2)
fn reverse(Job I I)->(* B Job Outcome):
  (txn_reason Job $0 true delta $2 code $1)
test extremes:(do
  (assert (== (@reverse -1 256 64) (tup false -1 (Field 9))))
  (assert (== (@reverse -1 256 63) (tup false -1 (Field 0))))
  (assert (== (txn_reason Full -1 true v -1) (tup true -1 Committed)))
  (assert (== (field Full v (txn Full 0 true v -9223372036854775808)) -9223372036854775808))
  (assert (== (txn Edge 0 true sign -1 lo 9223372036854775807) -1))
  (assert (== (field Edge sign -1) -1))
  (assert (== (field Edge lo -1) 9223372036854775807))
  (assert (== (cas Signed 248 0 -8 -1) 255))
  (assert (== (cas Signed 248 1 -1 7) 120))
  (assert (== (cas Flags 2 1 true false) 0))
  (assert (== (cas Flags 2 0 false true) 3))
  (assert (== (@cas 513 -1 1 0) 513))
  (assert (== (@cas 513 -9223372036854775808 1 0) 513))
  (assert (== (@cas 513 8 1 0) 513))
  (assert (== (@cas 513 1 2 256) 513))
  (assert (== (@cas 513 0 1 -1) 513)))
"#,
    );
    let built = self_build(&guest, src.as_bytes(), 5_000_000, false, true).unwrap();
    assert_eq!(built.report["cross_checked"], true);
    let module = decode_module(&built.bytes).unwrap();
    let tests = run_tests(&module, &VmConfig::pure_default());
    assert_eq!(tests.len(), 3);
    assert!(tests.iter().all(|t| t.passed()), "{tests:?}");

    let checked = module.resolve_node("checked").unwrap();
    let explain = module.resolve_node("explain").unwrap();
    let outcome = Type::Sum(vec![Type::Unit, Type::Unit, Type::I64]);
    // Exhaust every signed delta, its two neighboring invalid values, both
    // guard states and unsigned boundaries. Also retain unrelated high bits.
    for old in [-1, -257] {
        for code in [-1, 0, 255, 256] {
            for delta in -65..=64 {
                let commit = old == -1 && (0..256).contains(&code) && (-64..64).contains(&delta);
                let word = if commit {
                    (old & !65535) | ((delta & 127) << 9) | code
                } else {
                    old
                };
                let result = Vm::new(&module, VmConfig::pure_default(), None)
                    .eval_function(checked, vec![V::I64(old), V::I64(code), V::I64(delta)])
                    .unwrap();
                assert_eq!(result, V::tuple(vec![V::Bool(commit), V::I64(word)]));
                let (tag, payload) = if old != -1 {
                    (1, V::Unit)
                } else if !(0..256).contains(&code) {
                    (2, V::I64(0))
                } else if !(-64..64).contains(&delta) {
                    (2, V::I64(9))
                } else {
                    (0, V::Unit)
                };
                let detailed = Vm::new(&module, VmConfig::pure_default(), None)
                    .eval_function(explain, vec![V::I64(old), V::I64(code), V::I64(delta)])
                    .unwrap();
                assert_eq!(
                    detailed,
                    V::tuple(vec![
                        V::Bool(commit),
                        V::I64(word),
                        V::sum(tag, outcome.clone(), payload)
                    ])
                );
            }
        }
    }
}

#[test]
fn packed_layouts_and_transactions_reject_invalid_inputs() {
    for bad in [
        "packed R()",
        "packed R(x)",
        "packed R(x i0)",
        "packed R(x u64)",
        "packed R(x i65)",
        "packed R(x u4294967295)",
        "packed R(x B y i64)",
        "packed R(x u1 x u1)",
        "packed R(x B) packed R(y B)",
        "packed R(x B) type R = I",
        "type R = I packed R(x B)",
        "packed B(x B)",
        "packed R(x S)",
    ] {
        assert!(
            decode_wire_json(format!("!bf2 m\n{bad}\nfn f 1:$0").as_bytes()).is_err(),
            "{bad}"
        );
    }
    for bad in [
        "(field R z $0)",
        "(field X a $0)",
        "(field R a true)",
        "(txn R $0 1 a 1)",
        "(txn R $0 true)",
        "(txn R $0 true a)",
        "(txn R $0 true a 0 a 1)",
        "(txn R $0 true a true)",
        "(txn R $0 true b 1)",
        "(txn R $0 true a 4)",
        "(txn R $0 true a -1)",
        "(txn_result R $0 true c -3)",
        "(txn_result R $0 true c 2)",
        "(txn_reason R $0 true c 2)",
        "(txn_reason R $0 true a 0 a 1)",
        "(txn_reason R $0 true b 1)",
        "(txn_reason R $0 1 b false)",
        "(txn_reason R $0 true x 0)",
        "(newer 1 0 0)",
        "(newer 1 0 65)",
        "(newer 1 0 $0)",
        "(newer true 0 8)",
        "(newer 0 false 8)",
        "(cas R $0 0 1 1)",
        "(cas X $0 0 1 1)",
        "(cas P $0 false 1 1)",
        "(cas P $0 0 1 true)",
        "(cas P $0 0 true 1)",
        "(cas P $0 0 1 4)",
    ] {
        let src = format!("!bf2 m\npacked R(a u2 b B c i2)\npacked P(a u2 b u2)\nfn f 1:{bad}");
        assert_eq!(
            decode_wire_json(src.as_bytes()).unwrap_err()[0].code,
            "E_COMPACT_SYNTAX",
            "{bad}"
        );
    }
}
