//! Export actual guest pass results alongside the checked guest build.
//! The host supplies the VM and, for compact input only, the wire frontend.
use baifai::selfhost::self_build;
use baifai::vm::{RuntimeValue as V, Vm, VmConfig};
use baifai::Compiler;
use std::fs;
use std::path::Path;

const LIMIT: usize = 500_000_000;

fn main() {
    let args: Vec<_> = std::env::args_os().collect();
    assert_eq!(args.len(), 4, "capture COMPILER INPUT OUT");
    let out = Path::new(&args[3]);
    let image = fs::read(&args[1]).expect("compiler image");
    let source = fs::read(&args[2]).expect("source");
    let built = self_build(&image, &source, LIMIT, false, true).expect("guest build");
    let wire = if source.iter().find(|b| !b.is_ascii_whitespace()) == Some(&b'{') {
        source
    } else {
        let lowered = Compiler::without_cache().compile_wire(&source, "compact");
        assert!(lowered.success());
        serde_json::to_vec(&baifai::source::module_to_source(&lowered.module.unwrap()).unwrap())
            .unwrap()
    };
    let result = Compiler::without_cache().compile_bytes(&image, "guest");
    assert!(result.success());
    let module = result.module.unwrap();
    let mut vm = Vm::new(
        &module,
        VmConfig {
            max_steps: LIMIT,
            ..VmConfig::pure_default()
        },
        None,
    );
    let mut call = |name: &str, arg| {
        let node = module.resolve_node(name).expect("guest alias");
        vm.eval_function(node, vec![arg]).expect("guest pass")
    };
    fs::create_dir_all(out).unwrap();
    let save = |path: &str, value: &serde_json::Value| {
        fs::write(out.join(path), serde_json::to_vec(value).unwrap()).unwrap();
    };
    let mut pass = |name, arg, path| {
        let value = call(name, arg);
        save(path, &value.to_json());
        match value {
            V::Sum {
                tag: 1, payload, ..
            } => (*payload).clone(),
            _ => panic!("pass rejected: {name}"),
        }
    };
    let parsed = pass("wire.parse_document", V::bytes(wire.clone()), "parsed.json");
    let linked = pass("hash.integrate_wire_doc", parsed, "linked.json");
    let checked = pass("check.check_module", linked.clone(), "checked.json");
    assert_eq!(checked.display(), built.program_id);
    let encoded = call("bf.encode_module", linked);
    assert_eq!(
        encoded,
        V::bytes(built.bytes.clone()),
        "guest entry and individual passes disagree"
    );
    fs::write(out.join("source.json"), wire).unwrap();
    fs::write(out.join("output.bf"), built.bytes).unwrap();
    save("build.json", &built.report);
}
