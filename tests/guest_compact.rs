use baifai::binary::{decode_module, encode_module};
use baifai::compact::decode_compact_wire;
use baifai::guest_compact::{Frontend, SOURCE_LIMIT};
use baifai::source::module_to_source;
use baifai::vm::{run_tests, RuntimeValue as V, Vm, VmConfig};
use baifai::wire::decode_wire_json;

fn seed() -> Vec<u8> {
    let module = decode_wire_json(include_bytes!("../compiler/compiler.bf2.json")).unwrap();
    encode_module(&module).unwrap()
}

#[test]
fn guest_compiles_its_parser_and_builds_bit_identical_nested_code() {
    let compiler = seed();
    let frontend = Frontend::load(&compiler, true).unwrap();
    let reference = decode_compact_wire(include_bytes!("../compiler/compact.bfc")).unwrap();
    let snapshot: serde_json::Value =
        serde_json::from_slice(include_bytes!("../compiler/compact.bf2.json")).unwrap();
    assert_eq!(
        module_to_source(&reference).unwrap(),
        snapshot,
        "refresh compiler/compact.bf2.json"
    );
    assert_eq!(
        encode_module(&frontend.parser).unwrap(),
        encode_module(&reference).unwrap()
    );

    let source = include_str!("../examples/guest_scalar.bfc");
    let built = frontend.build(source, true).unwrap();
    assert!(built.report["frontend_steps"].as_u64().unwrap() > 0);
    assert!(built.report["frontend_build_steps"].as_u64().unwrap() > 0);
    assert_eq!(frontend.build(source, false).unwrap().bytes, built.bytes);
    let module = decode_module(&built.bytes).unwrap();
    let mut vm = Vm::new(&module, VmConfig::pure_default(), None);
    let output = vm
        .eval_function(
            module.resolve_node("combine").unwrap(),
            vec![V::I64(20), V::I64(4)],
        )
        .unwrap();
    assert_eq!(output, V::I64(42));
    let tests = run_tests(&module, &VmConfig::pure_default());
    assert_eq!(tests.len(), 5);
    assert!(tests.iter().all(|test| test.passed()));
    for case in [
        "!bf2 vm\n; Unicode in a comment π\nfn x(I I)->I:(w+ (w- $0 $1) (w* $1 $0))",
        "module edges fn lo () -> i = -9223372036854775808 fn hi () -> i = 9223372036854775807 fn zero()->i:-0",
        "module logic fn test1(i i)->b:(<= (band $0 255) (>>> $1 1))",
        "module calls fn first () -> i = (@later) fn later () -> i = 42",
        "module nested fn bits(i i)->i:(bor (bxor $0 $1) (<< $1 3))",
        "module branches fn t(i)->b:(if (>= $0 1) true (< $0 0))",
        "module recursive fn f(i)->i ~ $0 ? (>= $0 0) = (if (== $0 0) 0 (@f (- $0 1)))",
        "module extended fn choose(b i i)->i:(sel $0 $1 $2) fn left(b b)->b:(& (! $0) $1) fn modulo(i)->i:(% (neg $0) 3)",
        "module same fn f(i)->i:$0 fn g(i)->i:$0",
    ] {
        frontend.build(case, true).unwrap();
    }
}

#[test]
fn guest_rejects_unsupported_forms_bad_literals_and_malformed_input() {
    let compiler = seed();
    let frontend = Frontend::load(&compiler, false).unwrap();
    for invalid in [
        "",
        "module m",
        "module m fn self () -> i = 1",
        "module m fn f (s) -> s = $0",
        "module m fn f(i)->i:(+ 1 (if true 1 2))",
        "module m fn f(i)->i:(+ $0)",
        "module m fn f(i)->i:(if true 1)",
        "module m fn f(i)->i:(if true 1 2 3)",
        "module m fn f(i)->i ? (< $0 1) ? true = 2",
        "module m fn f(i)->i:(+ $0 1 2)",
        "module m fn f(i)->i:(+ $0 1",
        "module m fn f(i)->i:$0 trailing",
        "module m fn f(i)->i:01",
        "module m fn f(i)->i:9223372036854775808",
        "module m fn f(i)->i:-9223372036854775809",
        "module m fn f(i)->i:$-1",
        "module m fn f(i)->i:$1,2",
        "module m fn f(i)->i:(@evil\" $0)",
        "module m fn f(i)->i:$0 test bad = ()",
        "module 🦀 fn f(i)->i:$0",
    ] {
        let err = frontend.lower(invalid).expect_err(invalid);
        assert_eq!(err[0].code, "E_GUEST_COMPACT", "{invalid}");
    }
    for invalid in [
        format!("module m fn {} () -> i = 0", "x".repeat(49)),
        format!("module m fn many ({}) -> i = 0", "i ".repeat(17)),
        format!(
            "module m {}",
            (0..17)
                .map(|n| format!("fn f{n}()->i:0"))
                .collect::<Vec<_>>()
                .join(" ")
        ),
    ] {
        assert!(frontend.lower(&invalid).is_err());
    }
    let huge = " ".repeat(SOURCE_LIMIT as usize + 1);
    assert!(frontend.lower(&huge).is_err());
    let deep = format!(
        "module m fn f()->i:{}0{}",
        "(+ 1 ".repeat(30),
        ")".repeat(30)
    );
    assert!(frontend.lower(&deep).is_err());
    // These errors require linking or type checking by the second guest pass.
    for invalid in [
        "module m fn f(i)->i:$1",
        "module m fn f(i)->i:true",
        "module m fn f(i)->i:(@unknown $0)",
        "module m fn f(i)->i:(+ $0 false)",
    ] {
        assert!(frontend.lower(invalid).is_ok(), "{invalid}");
        assert!(frontend.build(invalid, false).is_err(), "{invalid}");
    }
    assert!(Frontend::load(include_bytes!("../examples/core.bf"), false).is_err());
}
