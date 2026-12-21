use baifai::binary::{decode_module, encode_module};
use baifai::native::{build, run};
use baifai::verify::{verify_total_proof_gate, VerifyOptions};
use baifai::vm::{Vm, VmConfig};
use serde_json::{json, Value};
use std::process::Command;

const GUEST: &[u8] = include_bytes!("../examples/selfhost.bf");
const DEMO: &[u8] = include_bytes!("../examples/native-v1.json");
const BUDGET: usize = 5_000_000;
const BYTES: &[u8] = &[0, 255, 128, 129, 10];

#[test]
fn checked_guest_binary_requires_explicit_native_runner() {
    let build = build(GUEST, DEMO, BUDGET).unwrap();
    assert_eq!(build.report["cross_checked"], true);
    let mut module = decode_module(&build.bytes).unwrap();
    assert!(module.has_holes());
    assert!(!verify_total_proof_gate(&mut module, &VerifyOptions::strict_total()).passed);
    let cfg = VmConfig::pure_default().with_io(true);
    let mut ordinary = Vm::new(&module, cfg.clone(), None);
    assert_eq!(
        ordinary
            .eval_function(module.resolve_node("main").unwrap(), vec![])
            .unwrap_err()
            .code,
        "E_HOLE_REACHED"
    );
    let denied = run(&build.bytes, "main", VmConfig::pure_default())
        .err()
        .unwrap();
    assert_eq!(denied[0].code, "E_CAPABILITY");
    let result = run(&build.bytes, "main", cfg.clone()).unwrap();
    assert_eq!(result.output, BYTES);
    assert_eq!(result.report["result"], 1_i64 << 40);
    let mut tampered = decode_module(&build.bytes).unwrap();
    tampered.aliases.insert(
        "native.v1.f64_add".into(),
        tampered.aliases["native.v1.f64_sub"],
    );
    let forged = encode_module(&tampered).unwrap();
    assert_eq!(
        run(&forged, "main", cfg).err().unwrap()[0].code,
        "E_NATIVE_ABI"
    );
}

#[test]
fn malformed_abi_fails_closed_and_requires_guest() {
    let mut wire: Value = serde_json::from_slice(DEMO).unwrap();
    let rejected = |doc: &Value| {
        build(GUEST, &serde_json::to_vec(doc).unwrap(), BUDGET)
            .err()
            .unwrap()
    };
    wire["declarations"][0]["eff"] = json!([]);
    assert!(!rejected(&wire).is_empty());
    wire["declarations"][0]["eff"] = json!(["io.out"]);
    wire["declarations"][0]["body"]["b"][0]["i"][1] = json!([1, "io.write_bytes", 5]);
    assert!(!rejected(&wire).is_empty());
    wire["declarations"][0]["body"]["b"][0]["i"][1] = json!([1, "hole", 0x4206, "i64", 5]);
    assert_eq!(rejected(&wire)[0].code, "E_NATIVE_ABI");
    assert!(build(GUEST, DEMO, 1).is_err());
    assert!(build(&[], DEMO, BUDGET).is_err());
}

#[test]
fn text_and_raw_bytes_share_order_and_budget() {
    let mut wire: Value = serde_json::from_slice(DEMO).unwrap();
    let instructions = wire["declarations"][0]["body"]["b"][0]["i"]
        .as_array_mut()
        .unwrap();
    instructions.insert(1, json!([8, "emit", 7]));
    instructions.push(json!([9, "emit", 9]));
    let binary = build(GUEST, &serde_json::to_vec(&wire).unwrap(), BUDGET).unwrap();
    let mut cfg = VmConfig::pure_default().with_io(true);
    cfg.max_output_bytes = Some(9);
    assert_eq!(
        run(&binary.bytes, "main", cfg.clone()).unwrap().output,
        b"7\n\x00\xff\x80\x81\n9\n"
    );
    for limit in [6, 8] {
        cfg.max_output_bytes = Some(limit);
        assert_eq!(
            run(&binary.bytes, "main", cfg.clone()).err().unwrap()[0].code,
            "E_RESOURCE"
        );
    }
}

#[test]
fn cli_keeps_json_separate_and_failed_runs_preserve_output() {
    let dir = std::env::temp_dir().join(format!("baifai-native-{}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let binary = dir.join("demo.bf");
    let out = dir.join("bytes");
    let command = || Command::new(env!("CARGO_BIN_EXE_baifai"));
    let built = command()
        .args(["native-build", "examples/native-v1.json"])
        .arg(&binary)
        .args(["--compiler", "examples/selfhost.bf", "--json"])
        .output()
        .unwrap();
    assert!(built.status.success(), "{built:?}");
    let runner = || {
        let mut cmd = command();
        cmd.arg("native-run").arg(&binary).arg("--allow-io");
        cmd
    };
    let raw = runner().output().unwrap();
    assert!(raw.status.success());
    assert_eq!(raw.stdout, BYTES);
    let rejected = runner().arg("--json").output().unwrap();
    assert!(!rejected.status.success());
    assert_eq!(
        serde_json::from_slice::<Value>(&rejected.stdout).unwrap()["success"],
        false
    );
    std::fs::write(&out, b"prior").unwrap();
    let limited = runner()
        .args(["--max-output-bytes", "4", "--out"])
        .arg(&out)
        .output()
        .unwrap();
    assert!(!limited.status.success());
    assert_eq!(std::fs::read(&out).unwrap(), b"prior");
    let success = runner()
        .args(["--json", "--out"])
        .arg(&out)
        .output()
        .unwrap();
    assert!(success.status.success());
    assert_eq!(
        serde_json::from_slice::<Value>(&success.stdout).unwrap()["output_bytes"],
        5
    );
    assert_eq!(std::fs::read(&out).unwrap(), BYTES);
    std::fs::remove_dir_all(dir).unwrap();
}
