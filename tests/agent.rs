use baifai::agent::{
    affected_test_ids, apply_patch, graph, language_schema, query, HoleExpectation, PatchOperation,
    PatchTransaction,
};
use baifai::binary::{decode_module, encode_module};
use baifai::serve::DaemonState;
use baifai::vm::{run_tests, VmConfig};
use baifai::wire::{decode_wire_json, module_to_wire_json};
use baifai::Compiler;
use serde_json::json;
use std::collections::BTreeMap;

fn daemon_with_guest() -> DaemonState {
    let source = include_bytes!("../compiler/compiler.bf2.json");
    DaemonState::with_compiler(encode_module(&decode_wire_json(source).unwrap()).unwrap())
}

fn base_module() -> baifai::ir::Module {
    let doc = json!({
        "ir_version": 2,
        "name": "swarm_base",
        "declarations": [
            {
                "k": "fn",
                "bind": "fn.alpha",
                "in": [],
                "out": "i64",
                "body": {"b": [{"t": ["ret", 1]}]}
            },
            {
                "k": "fn",
                "bind": "fn.beta",
                "in": [],
                "out": "i64",
                "body": {"b": [{"t": ["ret", 10]}]}
            },
            {
                "k": "test",
                "bind": "test.alpha",
                "body": {"b": [{"i": [
                    [0, "call", "@fn.alpha"],
                    [1, "eq", "%0", 1],
                    [2, "assert", "%1"]
                ], "t": ["ret", null]}]}
            },
            {
                "k": "test",
                "bind": "test.beta",
                "body": {"b": [{"i": [
                    [0, "call", "@fn.beta"],
                    [1, "eq", "%0", 10],
                    [2, "assert", "%1"]
                ], "t": ["ret", null]}]}
            }
        ]
    });
    let bytes = serde_json::to_vec(&doc).unwrap();
    Compiler::without_cache()
        .compile_wire(&bytes, "swarm.bf2.json")
        .module
        .unwrap()
}

#[test]
fn binary_v2_integrity_versioning_and_inspect_reassembly() {
    let m = base_module();
    let encoded = encode_module(&m).unwrap();
    assert!(encoded.starts_with(b"BAIFAI\0\x02"));

    // Inspect -> decode_wire_json -> encode_module roundtrips byte-identically
    let inspected = serde_json::to_vec(&module_to_wire_json(&m)).unwrap();
    let reassembled = decode_wire_json(&inspected).unwrap();
    assert_eq!(reassembled.program_id(), m.program_id());
    assert_eq!(encode_module(&reassembled).unwrap(), encoded);

    // Bit flip triggers E_MODULE_INTEGRITY
    let mut corrupt = encoded.clone();
    let last = corrupt.len() - 1;
    corrupt[last] ^= 0x01;
    assert_eq!(
        decode_module(&corrupt).unwrap_err().code,
        "E_MODULE_INTEGRITY"
    );

    // Truncated payload triggers E_MODULE_LENGTH
    let mut short = encoded.clone();
    short.pop();
    assert_eq!(decode_module(&short).unwrap_err().code, "E_MODULE_LENGTH");

    // V1 container version byte (0x01) triggers E_MODULE_VERSION
    let mut v1_header = encoded;
    v1_header[7] = 1;
    assert_eq!(
        decode_module(&v1_header).unwrap_err().code,
        "E_MODULE_VERSION"
    );
}

#[test]
fn parallel_swarm_patches_on_disjoint_aliases_commute_without_conflict() {
    let initial = base_module();
    let old_alpha_hash = initial.aliases["fn.alpha"].to_hex();
    let old_beta_hash = initial.aliases["fn.beta"].to_hex();

    // Agent A prepares a patch on `fn.alpha` & `test.alpha` using per-alias CAS
    let patch_a = PatchTransaction {
        base_program_id: None,
        expect_aliases: BTreeMap::from([("fn.alpha".to_owned(), Some(old_alpha_hash.clone()))]),
        expect_holes: vec![],
        operations: vec![PatchOperation::UpsertBatch {
            declarations: vec![
                json!({"k": "fn", "bind": "fn.alpha", "in": [], "out": "i64", "body": {"b": [{"t": ["ret", 2]}]}}),
                json!({"k": "test", "bind": "test.alpha", "body": {"b": [{"i": [[0, "call", "@fn.alpha"], [1, "eq", "%0", 2], [2, "assert", "%1"]], "t": ["ret", null]}]}}),
            ],
            preserve_old_callers: false,
        }],
        gc: true,
    };

    // Agent B CONCURRENTLY prepares a patch on `fn.beta` & `test.beta` against the OLD snapshot!
    let patch_b = PatchTransaction {
        base_program_id: None,
        expect_aliases: BTreeMap::from([("fn.beta".to_owned(), Some(old_beta_hash))]),
        expect_holes: vec![],
        operations: vec![PatchOperation::UpsertBatch {
            declarations: vec![
                json!({"k": "fn", "bind": "fn.beta", "in": [], "out": "i64", "body": {"b": [{"t": ["ret", 20]}]}}),
                json!({"k": "test", "bind": "test.beta", "body": {"b": [{"i": [[0, "call", "@fn.beta"], [1, "eq", "%0", 20], [2, "assert", "%1"]], "t": ["ret", null]}]}}),
            ],
            preserve_old_callers: false,
        }],
        gc: true,
    };

    // Agent A commits first, changing `program_id`!
    let (after_a, touched_a) = apply_patch(&initial, &patch_a).expect("Agent A commit");
    assert_ne!(after_a.program_id(), initial.program_id());
    // Reverse impact affects ONLY `test.alpha`, NOT `test.beta`!
    let affected_a = affected_test_ids(&after_a, &touched_a);
    assert_eq!(affected_a.len(), 1);
    assert_eq!(
        after_a.primary_alias(affected_a.iter().next().unwrap()),
        Some("test.alpha")
    );

    // Agent B commits second against `after_a` — COMMUTES CLEANLY!
    let (after_ab, _) = apply_patch(&after_a, &patch_b).expect("Agent B commuting commit");
    let checked = Compiler::without_cache().compile_module(after_ab, "merged.bf");
    assert!(checked.success());
    let tests = run_tests(checked.module.as_ref().unwrap(), &VmConfig::pure_default());
    assert!(tests.iter().all(|t| t.passed()));

    // A stale conflicting Agent C attempt against `fn.alpha` using `old_alpha_hash` is rejected with E_CAS_MISMATCH!
    let stale_c = PatchTransaction {
        base_program_id: None,
        expect_aliases: BTreeMap::from([("fn.alpha".to_owned(), Some(old_alpha_hash))]),
        expect_holes: vec![],
        operations: vec![],
        gc: true,
    };
    let err = apply_patch(checked.module.as_ref().unwrap(), &stale_c).unwrap_err();
    assert_eq!(err[0].code, "E_CAS_MISMATCH");
}

#[test]
fn multi_version_coexistence_and_patch_block_and_graph_query() {
    let base = base_module();
    let v1_alpha_id = base.aliases["fn.alpha"];

    // Upsert `fn.alpha` with `preserve_old_callers: true` so `test.alpha` keeps calling `#v1_alpha_id`
    // while `fn.alpha` points to `#v2_alpha_id`!
    let tx = PatchTransaction {
        base_program_id: Some(base.program_id()),
        expect_aliases: BTreeMap::new(),
        expect_holes: vec![],
        operations: vec![PatchOperation::Upsert {
            declaration: json!({
                "k": "fn",
                "bind": "fn.alpha",
                "in": [],
                "out": "i64",
                "body": {"b": [{"t": ["ret", 999]}]}
            }),
            preserve_old_callers: true,
        }],
        gc: true,
    };
    let (coexisting, _) = apply_patch(&base, &tx).unwrap();
    assert!(
        coexisting.nodes.contains_key(&v1_alpha_id),
        "legacy v1 node remains reachable via test.alpha while fn.alpha points to v2"
    );
    assert_ne!(coexisting.aliases["fn.alpha"], v1_alpha_id);
    let tests = run_tests(&coexisting, &VmConfig::pure_default());
    assert!(tests.iter().all(|t| t.passed()));

    // Surgical `patch_block` on `fn.beta` + `test.beta`
    let block_tx = PatchTransaction {
        base_program_id: None,
        expect_aliases: BTreeMap::new(),
        expect_holes: vec![],
        operations: vec![
            PatchOperation::PatchBlock {
                preserve_old_callers: false,
                target: "fn.beta".to_owned(),
                region: "body".to_owned(),
                block: 0,
                replacement: json!({"t": ["ret", 77]}),
            },
            PatchOperation::PatchBlock {
                preserve_old_callers: false,
                target: "test.beta".to_owned(),
                region: "body".to_owned(),
                block: 0,
                replacement: json!({
                    "i": [[0, "call", "@fn.beta"], [1, "eq", "%0", 77], [2, "assert", "%1"]],
                    "t": ["ret", null]
                }),
            },
        ],
        gc: true,
    };
    let (block_patched, _) = apply_patch(&coexisting, &block_tx).unwrap();
    let g = graph(&block_patched);
    assert!(g["nodes"].as_array().unwrap().len() >= 4);
    let q = query(&block_patched, "fn.beta").unwrap();
    assert_eq!(q["affected_tests"][0]["alias"], "test.beta");
}

#[test]
fn daemon_eval_candidates_tournament_selects_proven_hole_synthesis() {
    let mut daemon = daemon_with_guest();
    let assemble_resp = daemon.handle_request(&json!({
        "id": 1,
        "method": "assemble",
        "params": {
            "workspace": "main",
            "module": {
                "ir_version": 2,
                "name": "tournament",
                "declarations": [
                    {
                        "k": "fn",
                        "bind": "inc_bounded",
                        "in": ["i64"],
                        "out": "i64",
                        "pre": {"b": [{"i": [
                            [0, "ge", "$0", 0],
                            [1, "le", "$0", 100],
                            [2, "and", "%0", "%1"]
                        ], "t": ["ret", "%2"]}]},
                        "post": {"b": [{"i": [[0, "gt", "$ret", "$0"]], "t": ["ret", "%0"]}]},
                        "body": {"b": [{"i": [
                            [0, "hole", 0, "i64", "$0"]
                        ], "t": ["ret", "%0"]}]}
                    },
                    {
                        "k": "test",
                        "bind": "test.inc",
                        "body": {"b": [{"i": [
                            [0, "call", "@inc_bounded", 10],
                            [1, "eq", "%0", 11],
                            [2, "assert", "%1"]
                        ], "t": ["ret", null]}]}
                    }
                ]
            }
        }
    }));
    assert_eq!(assemble_resp["ok"], true);
    assert_eq!(assemble_resp["result"]["partial"], true);
    assert_eq!(assemble_resp["result"]["guest"]["cross_checked"], true);

    // Candidate 0: Type error (returns bool instead of i64)
    let cand_0 = PatchTransaction {
        expect_holes: vec![HoleExpectation {
            target: "inc_bounded".to_owned(),
            hole_id: 0,
        }],
        operations: vec![PatchOperation::FillHole {
            preserve_old_callers: false,
            target: "inc_bounded".to_owned(),
            hole_id: 0,
            insts: vec![],
            result: json!(true),
        }],
        ..Default::default()
    };
    // Candidate 1: Typechecks, passes `test.inc(10)`? No, overflows on `$0 = 10` (`$0 + i64::MAX`)!
    let cand_1 = PatchTransaction {
        expect_holes: vec![HoleExpectation {
            target: "inc_bounded".to_owned(),
            hole_id: 0,
        }],
        operations: vec![PatchOperation::FillHole {
            preserve_old_callers: false,
            target: "inc_bounded".to_owned(),
            hole_id: 0,
            insts: vec![json!([50, "add", "$0", i64::MAX])],
            result: json!("%50"),
        }],
        ..Default::default()
    };
    // Candidate 2: Optimal & deductively proven `$0 + 1`!
    let cand_2 = PatchTransaction {
        expect_holes: vec![HoleExpectation {
            target: "inc_bounded".to_owned(),
            hole_id: 0,
        }],
        operations: vec![PatchOperation::FillHole {
            preserve_old_callers: false,
            target: "inc_bounded".to_owned(),
            hole_id: 0,
            insts: vec![json!([50, "add", "$0", 1])],
            result: json!("%50"),
        }],
        ..Default::default()
    };

    let eval_resp = daemon.handle_request(&json!({
        "id": 2,
        "method": "eval_candidates",
        "params": {
            "workspace": "main",
            "verify": true,
            "candidates": [cand_0, cand_1, cand_2]
        }
    }));
    assert_eq!(eval_resp["ok"], true);
    assert_eq!(eval_resp["result"]["best_candidate_index"], json!(2));
    assert_eq!(
        eval_resp["result"]["rankings"][0]["proven_functions"],
        json!(1)
    );

    // Language schema manifest sanity check
    let schema = language_schema();
    assert_eq!(schema["language_version"], "2.0.0");
    assert_eq!(schema["ir_version"], 2);
}

#[test]
fn tournament_protects_the_suite_and_returns_a_guarded_winner() {
    let mut daemon = daemon_with_guest();
    let base = base_module();
    let pid = base.program_id();
    daemon.workspaces.insert("main".to_owned(), base);
    let bad =
        json!({"op":"patch_block","target":"fn.alpha","block":0,"replacement":{"t":["ret",42]}});
    let extra = json!({"op":"upsert","declaration":{"k":"fn","bind":"padding","out":"i64","body":{"b":[{"t":["ret",123]}]}}});
    let change_test = json!({"op":"patch_block","target":"test.alpha","block":0,"replacement":{"t":["ret",null]}});
    let good = json!({"op":"patch_block","target":"fn.alpha","block":0,"replacement":{"i":[[0,"copy",1]],"t":["ret","%0"]}});
    let result=daemon.handle_request(&json!({"method":"eval_candidates","params":{"require_proven":true,"candidates":[
        {"operations":[bad,extra]},{"operations":[bad,change_test]},{"operations":[good]},{"operations":[good]},null
    ]}}))["result"].clone();
    assert_eq!(result["best_candidate_index"], 2, "{result}");
    assert_eq!(result["rankings"][0]["tests"].as_array().unwrap().len(), 2);
    let ranks = result["rankings"].as_array().unwrap();
    assert!(ranks
        .iter()
        .any(|r| r["rejected"] == json!(["changed_tests"])));
    assert!(ranks
        .iter()
        .any(|r| r["rejected"] == json!(["failed_tests"]) && r["proven_functions"] == 3));
    assert_eq!(daemon.workspaces["main"].program_id(), pid);
    assert_eq!(result["best_transaction"]["base_program_id"], pid);
    let patch = json!({"method":"patch","params":{"transaction":result["best_transaction"]}});
    assert_eq!(daemon.handle_request(&patch)["ok"], true);
    assert_eq!(
        daemon.handle_request(&patch)["error"]["diagnostics"][0]["code"],
        "E_BASE_MISMATCH"
    );
}

#[test]
fn no_vacuous_winners_or_stale_total_flags() {
    use baifai::verify::{verify_total_proof_gate, VerifyOptions};
    let mut base = base_module();
    assert!(verify_total_proof_gate(&mut base, &VerifyOptions::strict_total()).passed);
    let edit=serde_json::from_value(json!({"operations":[{"op":"patch_block","target":"fn.alpha","block":0,"replacement":{"t":["ret",3]}}]})).unwrap();
    let (patched, _) = apply_patch(&base, &edit).unwrap();
    assert!(!patched.total_proven);
    assert!(
        !decode_module(&encode_module(&patched).unwrap())
            .unwrap()
            .total_proven
    );
    let mut daemon = daemon_with_guest();
    daemon.workspaces.insert("main".into(), base);
    let hole = json!({"operations":[{"op":"upsert","declaration":{"bind":"future","k":"fn","out":"i64","body":{"b":[{"i":[[0,"hole",0,"i64"]],"t":["ret","%0"]}]}}}]});
    let eval = |candidate, allow| json!({"method":"eval_candidates","params":{"candidates":[candidate],"allow_partial":allow}});
    assert!(
        daemon.handle_request(&eval(hole.clone(), false))["result"]["best_candidate_index"]
            .is_null()
    );
    assert_eq!(
        daemon.handle_request(&eval(hole, true))["result"]["best_candidate_index"],
        0
    );
    daemon
        .workspaces
        .insert("main".into(), baifai::ir::Module::new("empty"));
    let result = daemon.handle_request(&eval(json!({"operations":[]}), false));
    assert!(result["result"]["best_transaction"].is_null());
    assert_eq!(
        result["result"]["rankings"][0]["rejected"],
        json!(["no_tests"])
    );
}

#[test]
fn candidate_cannot_win_by_weakening_a_goal() {
    let mut daemon = daemon_with_guest();
    let module = Compiler::without_cache().compile_wire(
        b"module goal\nfn id(i)->i ! (== $r $0) : $0\ntest same : (assert (== (@id 42) 42))",
        "goal.bfc",
    );
    assert!(module.success(), "{:?}", module.diagnostics);
    daemon
        .workspaces
        .insert("main".into(), module.module.unwrap());
    let response=daemon.handle_request(&json!({"method":"eval_candidates","params":{"candidates":[{"operations":[
        {"op":"patch_block","region":"post","target":"id","block":0,"replacement":{"t":["ret",true]}},
        {"op":"patch_block","target":"id","block":0,"replacement":{"t":["ret",42]}}
    ]}]}}));
    assert_eq!(
        response["result"]["rankings"][0]["rejected"],
        json!(["changed_goal"]),
        "{response}"
    );
    assert!(response["result"]["best_candidate_index"].is_null());
}

#[test]
fn daemon_save_requires_a_real_guest_before_replacing_a_file() {
    let path = std::env::temp_dir().join(format!("baifai-rpc-{}.bf", std::process::id()));
    std::fs::write(&path, b"prior").unwrap();
    let request = json!({"method":"save","params":{"path":path,"replace":true}});
    let mut bad = DaemonState::with_compiler(include_bytes!("../examples/core.bf").to_vec());
    bad.workspaces.insert("main".into(), base_module());
    assert_eq!(bad.handle_request(&request)["ok"], false);
    assert_eq!(std::fs::read(&path).unwrap(), b"prior");
    let mut daemon = daemon_with_guest();
    daemon.workspaces.insert("main".into(), base_module());
    let saved = daemon.handle_request(&request);
    assert_eq!(saved["result"]["guest"]["cross_checked"], true, "{saved}");
    assert_eq!(
        std::fs::read(&path).unwrap(),
        encode_module(&base_module()).unwrap()
    );
    std::fs::remove_file(path).unwrap();
}

#[test]
fn daemon_calls_exported_functions_with_checked_scalar_arguments() {
    let mut daemon = daemon_with_guest();
    let assembled = daemon.handle_request(
        &json!({"id": 1, "method": "assemble", "params": {"module": {
            "ir_version": 2,
            "name": "calls",
            "declarations": [{
                "k": "fn", "bind": "add_one", "in": ["i64"], "out": "i64",
                "body": {"b": [{"i": [[0, "add", "$0", 1]], "t": ["ret", "%0"]}]}
            }]
        }}}),
    );
    assert_eq!(assembled["ok"], true, "{assembled}");
    let mut call = |alias: &str, args: serde_json::Value| {
        daemon.handle_request(&json!({
            "id": 2, "method": "call_export", "params": {"alias": alias, "args": args}
        }))
    };
    assert_eq!(call("add_one", json!([{"i64": 41}]))["result"]["value"], 42);
    for (alias, args) in [
        ("add_one", json!([])),
        ("add_one", json!([{"bool": true}])),
        ("missing", json!([])),
    ] {
        let failed = call(alias, args);
        assert_eq!(failed["ok"], false, "{failed}");
        assert_eq!(failed["error"]["code"], "E_RPC", "{failed}");
    }
}

/// The example requests of docs/AGENT_PROTOCOL.md, and a module with too many holes to list.
#[test]
fn daemon_lists_the_holes_of_a_workspace() {
    let mut daemon = DaemonState::new();
    let mut ask = |method: &str, params: serde_json::Value| {
        daemon.handle_request(&json!({"id": 1, "method": method, "params": params}))
    };
    let loaded = ask("load", json!({"path": "examples/holes.bf"}));
    ask("fork", json!({"from": "main", "to": "trial"}));
    let source = ask("source", json!({"workspace": "trial"}));
    assert_eq!(source["ok"], true, "{source}");
    let listed = ask("holes", json!({"workspace": "trial"}));
    assert_eq!(listed["result"]["holes"][0]["hole_id"], 0, "{listed}");
    assert_eq!(listed["result"]["holes"], loaded["result"]["holes"]);
    assert_eq!(
        listed["result"]["program_id"],
        loaded["result"]["program_id"]
    );

    let insts: serde_json::Value = (0..2000).map(|i| json!([i, "hole", i, "i64"])).collect();
    let module = json!({"ir_version": 2, "name": "m", "declarations": [{
        "k": "fn", "bind": "f", "in": ["i64"], "out": "i64",
        "body": {"b": [{"i": insts, "t": ["ret", "$0"]}]}
    }]});
    let module = decode_wire_json(&serde_json::to_vec(&module).unwrap()).unwrap();
    daemon.workspaces.insert("main".into(), module);
    let refused = daemon.handle_request(&json!({"id": 2, "method": "holes"}));
    assert_eq!(refused["ok"], false, "{refused}");
    assert_eq!(refused["error"]["diagnostics"][0]["code"], "E_MODULE_SIZE");
}
