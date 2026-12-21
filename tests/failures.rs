use baifai::selfhost::self_build;
use serde_json::{json, Value};
use std::{fs, path::Path, process::Command};

fn guest(pre: i64, op: &str, denominator: i64) -> Vec<u8> {
    let doc = json!({"ir_version":2,"name":"regression","declarations":[
        {"k":"fn","bind":"bug","in":["i64",{"tuple":["i64",{"list":"bytes"},"str",{"sum":["unit","i64"]},{"map":["i64","bool"]}]}],
        "out":"i64","eff":[],
        "pre":{"b":[{"p":[],"i":[[0,"ge","$0",pre]],"t":["ret","%0"]}]},
        "body":{"b":[{"p":[],"i":[[1,op,"$0",denominator]],"t":["ret","%1"]}]}}
    ]});
    self_build(
        include_bytes!("../examples/selfhost.bf"),
        &serde_json::to_vec(&doc).unwrap(),
        5_000_000,
        false,
        true,
    )
    .unwrap()
    .bytes
}

fn run(dir: &Path, args: &[&str]) -> Value {
    let out = Command::new(env!("CARGO_BIN_EXE_baifai"))
        .args(args)
        .arg("--json")
        .current_dir(dir)
        .output()
        .unwrap();
    let value: Value =
        serde_json::from_slice(&out.stdout).unwrap_or_else(|e| panic!("{e}: {out:?}"));
    assert_eq!(
        Some(out.status.success()),
        value["success"].as_bool(),
        "{value}"
    );
    value
}

#[test]
fn shrink_and_replay_guest_counterexamples() {
    let dir = std::env::temp_dir().join(format!("baifai-failures-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let path = dir.join("test.bf");
    let archive = dir.join("failure.json");
    let verify = || {
        run(
            &dir,
            &[
                "verify",
                "test.bf",
                "--no-cache",
                "--save-failures",
                "failure.json",
            ],
        )
    };
    let replay = || run(&dir, &["replay-failures", "test.bf", "failure.json"]);
    fs::write(&path, guest(7, "div", 0)).unwrap();
    let report = verify();
    assert_eq!(report["success"], false, "{report}");
    let saved = fs::read(&archive).unwrap();
    let data: Value = serde_json::from_slice(&saved).unwrap();
    let case = &data["cases"][0];
    assert_eq!(case["failure_code"], "E_DIV_ZERO");
    assert_eq!(
        case["original"],
        report["reports"][0]["certificate"]["counterexample"]
    );
    assert_ne!(case["original"], case["minimized"]);
    assert_eq!(case["minimized"][0], 7, "{case}");
    let tuple = &case["minimized"][1]["tuple"];
    assert_eq!(tuple[0], 0);
    assert_eq!(tuple[1], json!([]));
    assert_eq!(tuple[2], "");
    assert_eq!(tuple[4], json!({"map":[]}));
    assert!(case["trials"].as_u64().unwrap() <= 256);
    assert_eq!(verify()["diagnostics"][1]["code"], "E_IO");
    assert_eq!(fs::read(&archive).unwrap(), saved);
    let same = replay();
    assert_eq!(same["success"], false);
    assert_eq!(same["cases"][0]["minimized"]["status"], "same_code");
    fs::write(&path, guest(7, "add", i64::MAX)).unwrap();
    assert_eq!(
        replay()["cases"][0]["original"]["status"],
        "different_failure"
    );
    fs::write(&path, guest(8, "div", 1)).unwrap();
    let narrowed = replay();
    assert_eq!(narrowed["success"], false);
    assert_eq!(narrowed["cases"][0]["minimized"]["status"], "pre_rejected");
    fs::write(&path, guest(7, "div", 1)).unwrap();
    let fixed = replay();
    assert_eq!(fixed["success"], true, "{fixed}");
    assert_ne!(fixed["source_program_id"], fixed["program_id"]);
    assert_eq!(verify()["success"], true);
    assert_eq!(fs::read(&archive).unwrap(), saved);
    for (pointer, value) in [
        ("/version", json!(2)),
        ("/cases", json!([])),
        ("/cases/0/alias", json!("missing")),
        ("/cases/0/result", json!("str")),
        ("/cases/0/post", json!({"b":[]})),
        ("/cases/0/minimized/0", json!(true)),
        ("/cases/0/original/1/tuple/3/tag", json!(3)),
    ] {
        let mut bad = data.clone();
        *bad.pointer_mut(pointer).unwrap() = value;
        fs::write(&archive, serde_json::to_vec(&bad).unwrap()).unwrap();
        assert_eq!(
            replay()["diagnostics"][0]["code"],
            "E_FAILURE_CASE",
            "{pointer}"
        );
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn deleting_a_postcondition_does_not_repair_it() {
    use baifai::failures::FailureArchive;
    use baifai::verify::{verify_module, VerifyOptions};
    use baifai::Compiler;
    let build = |post: bool, ret: i64| {
        let mut doc = json!({"ir_version":2,"name":"post","declarations":[
            {"k":"fn","bind":"answer","in":[],"out":"i64","eff":[],
            "body":{"b":[{"p":[],"i":[],"t":["ret",ret]}]}}
        ]});
        if post {
            doc["declarations"][0]["post"] =
                json!({"b":[{"p":[],"i":[[0,"eq","$ret",42]],"t":["ret","%0"]}]});
        }
        let built = self_build(
            include_bytes!("../examples/selfhost.bf"),
            &serde_json::to_vec(&doc).unwrap(),
            5_000_000,
            false,
            true,
        )
        .unwrap();
        Compiler::without_cache()
            .compile_bytes(&built.bytes, "guest")
            .module
            .unwrap()
    };
    let mut bad = build(true, 0);
    verify_module(&mut bad, &VerifyOptions::default());
    let archive = FailureArchive::capture(&bad).unwrap().unwrap();
    assert_eq!(archive.replay(&bad).unwrap()["success"], false);
    assert!(archive.replay(&build(false, 0)).is_err());
    assert_eq!(archive.replay(&build(true, 42)).unwrap()["success"], true);
}
