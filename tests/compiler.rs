use baifai::binary::{decode_module, encode_module};
use baifai::hash::compute_standalone_node_id;
use baifai::ir::{Inst, InstOp, Module, Type};
use baifai::vm::{run_tests, VmConfig};
use baifai::Compiler;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

struct ScratchDir(PathBuf);

impl ScratchDir {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("clock")
            .as_nanos();
        let path =
            std::env::temp_dir().join(format!("baifai2-test-{}-{nonce}", std::process::id()));
        std::fs::create_dir_all(&path).expect("scratch dir");
        Self(path)
    }

    fn cache(&self) -> PathBuf {
        self.0.join("cache.json")
    }
}

impl Drop for ScratchDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn compile_wire_ok(doc: &Value) -> baifai::ir::Module {
    let bytes = serde_json::to_vec(doc).unwrap();
    let res = Compiler::without_cache().compile_wire(&bytes, "test.bf2.json");
    assert!(
        res.success(),
        "expected clean compile, got:\n{}",
        res.diagnostics
            .iter()
            .map(|d| d.render())
            .collect::<Vec<_>>()
            .join("\n")
    );
    res.module.unwrap()
}

fn compile_wire_codes(doc: &Value) -> Vec<String> {
    let bytes = serde_json::to_vec(doc).unwrap();
    let res = Compiler::without_cache().compile_wire(&bytes, "bad.bf2.json");
    res.diagnostics
        .into_iter()
        .map(|d| d.code.clone())
        .collect()
}

#[test]
fn core_and_io_examples_compile_and_execute() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));

    let core_bytes = std::fs::read(root.join("examples/core.bf")).unwrap();
    let core_res = Compiler::without_cache().compile_bytes(&core_bytes, "core.bf");
    assert!(core_res.success());
    let tests = run_tests(core_res.module.as_ref().unwrap(), &VmConfig::pure_default());
    assert_eq!(tests.len(), 2);
    assert!(tests.iter().all(|t| t.passed()));

    // Verify massive token/byte reduction vs V1's 15,841-byte core.wire.json!
    let core_wire_len = std::fs::metadata(root.join("examples/core.wire.json"))
        .unwrap()
        .len();
    assert!(
        core_wire_len < 6_500,
        "V2 wire JSON should be <6.5KB even with 4 functions + 2 tests, got {core_wire_len}"
    );

    let io_bytes = std::fs::read(root.join("examples/io.bf")).unwrap();
    let io_res = Compiler::without_cache().compile_bytes(&io_bytes, "io.bf");
    assert!(io_res.success());
    let denied = run_tests(io_res.module.as_ref().unwrap(), &VmConfig::pure_default());
    assert_eq!(denied[0].diagnostic.as_ref().unwrap().code, "E_CAPABILITY");

    let allowed = run_tests(
        io_res.module.as_ref().unwrap(),
        &VmConfig::pure_default().with_io(true),
    );
    assert!(allowed[0].passed());
    assert_eq!(allowed[0].output, "hello swarm\n1700000000\n");
}

#[test]
fn alpha_invariant_register_numbering_and_mutual_recursion_scc_hashing() {
    // Same function written with different sparse SSA register IDs and different aliases
    let m1 = compile_wire_ok(&json!({
        "ir_version": 2,
        "name": "m1",
        "declarations": [{
            "k": "fn",
            "bind": "alpha.name_one",
            "in": ["i64", "i64"],
            "out": "i64",
            "body": {"b": [{"t": ["ret", "%1"], "i": [
                [0, "add", "$0", "$1"],
                [1, "mul", "%0", 2]
            ]}]}
        }]
    }));
    let m2 = compile_wire_ok(&json!({
        "ir_version": 2,
        "name": "m2",
        "declarations": [{
            "k": "fn",
            "bind": "completely.different_alias",
            "in": ["i64", "i64"],
            "out": "i64",
            "body": {"b": [{"t": ["ret", "%99"], "i": [
                [42, "add", "$0", "$1"],
                [99, "mul", "%42", 2]
            ]}]}
        }]
    }));
    assert_eq!(
        m1.nodes.keys().next().unwrap(),
        m2.nodes.keys().next().unwrap(),
        "alpha-equivalent SSA functions must produce identical 32-byte NodeIds"
    );

    // Mutual recursion SCC: [even, odd] vs [odd, even] order must yield identical NodeIds AND .bf bytes!
    let even_decl = json!({
        "k": "fn",
        "bind": "even",
        "in": ["i64"],
        "out": "bool",
        "dec": {"b": [{"t": ["ret", "$0"]}]},
        "body": {"b": [
            {"i": [[0, "eq", "$0", 0]], "t": ["br", "%0", [1], [2]]},
            {"t": ["ret", true]},
            {"i": [[1, "sub", "$0", 1], [2, "call", "@odd", "%1"]], "t": ["ret", "%2"]}
        ]}
    });
    let odd_decl = json!({
        "k": "fn",
        "bind": "odd",
        "in": ["i64"],
        "out": "bool",
        "dec": {"b": [{"t": ["ret", "$0"]}]},
        "body": {"b": [
            {"i": [[0, "eq", "$0", 0]], "t": ["br", "%0", [1], [2]]},
            {"t": ["ret", false]},
            {"i": [[1, "sub", "$0", 1], [2, "call", "@even", "%1"]], "t": ["ret", "%2"]}
        ]}
    });

    let scc_ab = compile_wire_ok(&json!({
        "ir_version": 2,
        "name": "scc",
        "declarations": [even_decl.clone(), odd_decl.clone()]
    }));
    let scc_ba = compile_wire_ok(&json!({
        "ir_version": 2,
        "name": "scc",
        "declarations": [odd_decl, even_decl]
    }));
    assert_eq!(scc_ab.program_id(), scc_ba.program_id());
    assert_eq!(
        encode_module(&scc_ab).unwrap(),
        encode_module(&scc_ba).unwrap(),
        "declaration order in wire JSON must not change .bf binary output"
    );
}

#[test]
fn dominance_exhaustiveness_totality_and_batched_diagnostics() {
    // 1. Non-dominating register read across sibling branches (`b1` defines `%1`, `b3` reads `%1`
    // even though `b0 -> b2 -> b3` bypasses `b1`)
    let dom_bytes = serde_json::to_vec(&json!({
        "ir_version": 2,
        "name": "dom_bad",
        "declarations": [{
            "k": "fn",
            "bind": "bad_dom",
            "in": ["bool"],
            "out": "i64",
            "body": {"b": [
                {"t": ["br", "$0", [1], [2]]},
                {"i": [[1, "add", 10, 20]], "t": ["jmp", [3]]},
                {"t": ["jmp", [3]]},
                {"t": ["ret", "%1"]}
            ]}
        }]
    }))
    .unwrap();
    let dom_res = Compiler::without_cache().compile_wire(&dom_bytes, "dom.bf2.json");
    assert!(!dom_res.success());
    let d = &dom_res.diagnostics[0];
    assert_eq!(d.code, "E_DOMINANCE");
    assert!(
        d.details.contains_key("in_scope"),
        "static diagnostic must include in_scope context"
    );

    // 2. Non-exhaustive sum match + missing `dec`/`diverge` batched in ONE compile pass
    let codes = compile_wire_codes(&json!({
        "ir_version": 2,
        "name": "batched_errors",
        "declarations": [
            {
                "k": "fn",
                "bind": "non_exhaustive",
                "in": [{"sum": ["unit", "i64", "bool"]}],
                "out": "i64",
                "body": {"b": [
                    {"t": ["match", "$0", [[1], [2]]]},
                    {"p": ["unit"], "t": ["ret", 0]},
                    {"p": ["i64"], "t": ["ret", "^0"]}
                ]}
            },
            {
                "k": "fn",
                "bind": "unproven_inf_loop",
                "in": ["i64"],
                "out": "i64",
                "body": {"b": [
                    {"i": [[0, "call_self", "$0"]], "t": ["ret", "%0"]}
                ]}
            }
        ]
    }));
    assert!(codes.contains(&"E_MATCH_EXHAUSTIVE".to_owned()));
    assert!(codes.contains(&"E_DIVERGE".to_owned()));
}

/// The strict gate used to certify the last program here, and `(@g 987654300777)` then stopped
/// the VM. The guest compiler refuses its source, so it can't stand in `proof_controls.json`.
#[test]
fn a_dominator_with_a_higher_index_is_typed_first() {
    let check = |blocks: &str, rest: &str| {
        let src = format!("!bf2 order\nfn f(I)->I:(cfg {blocks})\n{rest}");
        let result = Compiler::without_cache().compile_wire(src.as_bytes(), "order.bfc");
        result.diagnostics.first().map(|d| d.code.clone())
    };
    let add = "(b0 () (jmp b2)) (b1 () (%1 w+ %0 1) (ret %1))";
    let bool_in_b2 = "(b2 () (%0 == $0 0) (jmp b1))";
    let int_in_b2 = "(b2 () (%0 w+ $0 7) (jmp b1))";
    let wrong_add = check(&format!("{add} {bool_in_b2}"), "");
    assert_eq!(wrong_add.as_deref(), Some("E_TYPE"));
    assert_eq!(check(&format!("{add} {int_in_b2}"), ""), None);
    let one_input = "(b0 () (%9 == $0 987654300777) (br %9 b3 b2)) (b1 () (ret %0)) \
                     (b2 () (ret 7)) (b3 () (%0 == $0 0) (jmp b1))";
    let false_proof = check(one_input, "fn g(I)->I:(w+ (@f $0) 1)\n");
    assert_eq!(false_proof.as_deref(), Some("E_RETURN"));
}

/// Contracts and measures are regions of their own. In each, b1 adds 1 to the `%0` of b2.
#[test]
fn contracts_and_measures_type_dominators_first_too() {
    let regions = [
        ("pre", json!([1, "gt", "%0", 5])),
        ("post", json!([1, "ge", "$ret", "%0"])),
        ("dec", json!([1, "wadd", "%0", 1])),
    ];
    for (region, use_of_0) in regions {
        for (op, code) in [("eq", Some("E_TYPE")), ("wadd", None)] {
            let mut f = json!({"k": "fn", "bind": "f", "in": ["i64"], "out": "i64",
                "body": {"b": [{"t": ["ret", "$0"]}]}});
            f[region] = json!({"b": [
                {"t": ["jmp", [2]]},
                {"i": [use_of_0], "t": ["ret", "%1"]},
                {"i": [[0, op, "$0", 0]], "t": ["jmp", [1]]}
            ]});
            let doc = json!({"ir_version": 2, "name": "regions", "declarations": [f]});
            let bytes = serde_json::to_vec(&doc).unwrap();
            let result = Compiler::without_cache().compile_wire(&bytes, "regions.bf2.json");
            let first = result.diagnostics.first().map(|d| d.code.as_str());
            assert_eq!(first, code, "{region} {op}");
        }
    }
}

/// A brief gives the types that the checker found. The hole is in b1, after b3 and b2.
#[test]
fn a_hole_after_blocks_with_a_higher_index_knows_every_type() {
    let doc = json!({"ir_version": 2, "name": "late", "declarations": [{"k": "fn", "bind": "f",
    "in": ["i64"], "out": "i64", "body": {"b": [
        {"t": ["jmp", [3]]},
        {"i": [[3, "tup", "%2", true], [1, "hole", 0, "i64", "%2", "%3"]], "t": ["ret", "%1"]},
        {"i": [[2, "copy", "%0"]], "t": ["jmp", [1]]},
        {"i": [[0, "wadd", "$0", 7]], "t": ["jmp", [2]]}
    ]}}]});
    let bytes = serde_json::to_vec(&doc).unwrap();
    let result = Compiler::without_cache().compile_wire(&bytes, "late.bf2.json");
    let brief = serde_json::to_value(&result.holes[0]).unwrap();
    let hints: Vec<&Value> = brief["hints"]
        .as_array()
        .unwrap()
        .iter()
        .map(|h| &h["type"])
        .collect();
    assert_eq!(
        hints,
        [&json!("i64"), &json!({"tuple": ["i64", "bool"]})],
        "{brief}"
    );
    assert!(
        !brief["in_scope"].to_string().contains("unknown"),
        "{brief}"
    );
}

#[test]
fn collections_tuples_sums_5000_iter_loop_and_failure_witnesses() {
    let module = compile_wire_ok(&json!({
        "ir_version": 2,
        "name": "rich_vm",
        "declarations": [
            {
                "k": "fn",
                "bind": "count_5000",
                "in": ["i64"],
                "out": "i64",
                "dec": {"b": [{"t": ["ret", "$0"]}]},
                "body": {"b": [
                    {"t": ["jmp", [1, 0]]},
                    {"p": ["i64"], "loop": true, "dec": "%1", "i": [
                        [0, "lt", "^0", "$0"],
                        [1, "sub", "$0", "^0"]
                    ], "t": ["br", "%0", [2, "^0"], [3, "^0"]]},
                    {"p": ["i64"], "i": [[2, "add", "^0", 1]], "t": ["jmp", [1, "%2"]]},
                    {"p": ["i64"], "t": ["ret", "^0"]}
                ]}
            },
            {
                "k": "test",
                "bind": "test.collections_and_loop",
                "mocks": {
                    "rand": [777],
                    "fs": {"cfg": "ok"}
                },
                "body": {"b": [{"i": [
                    [0, "call", "@count_5000", 5000],
                    [1, "eq", "%0", 5000],
                    [2, "assert", "%1"],
                    [3, "tup", 10, true],
                    [4, "proj", 0, "%3"],
                    [5, "eq", "%4", 10],
                    [6, "assert", "%5"],
                    [7, "list_of", "i64", 10, 20],
                    [8, "list_push", "%7", 30],
                    [9, "list_len", "%8"],
                    [10, "eq", "%9", 3],
                    [11, "assert", "%10"],
                    [12, "map_new", "str", "i64"],
                    [13, "const_str", "b"],
                    [14, "const_str", "a"],
                    [15, "map_put", "%12", "%13", 2],
                    [16, "map_put", "%15", "%14", 1],
                    [17, "map_keys", "%16"],
                    [18, "list_of", "str", "%14", "%13"],
                    [19, "eq", "%17", "%18"],
                    [20, "assert", "%19"],
                    [21, "rand_i64"],
                    [22, "eq", "%21", 777],
                    [23, "assert", "%22"],
                    [24, "const_str", "cfg"],
                    [25, "fs_read", "%24"],
                    [26, "const_bytes", "6f6b"],
                    [27, "inj", 1, {"sum": ["unit", "bytes"]}, "%26"],
                    [28, "eq", "%25", "%27"],
                    [29, "assert", "%28"]
                ], "t": ["ret", null]}]}
            },
            {
                "k": "test",
                "bind": "test.decomposed_assert_witness",
                "body": {"b": [{"i": [
                    [0, "add", 40, 2],
                    [1, "eq", "%0", 99],
                    [2, "assert", "%1"]
                ], "t": ["ret", null]}]}
            }
        ]
    }));

    let mut cfg = VmConfig::pure_default();
    cfg.record_trace = true;
    let results = run_tests(&module, &cfg);
    assert!(results[0].passed(), "{:?}", results[0].diagnostic);
    assert!(
        results[0].trace.as_ref().unwrap().total_steps > 20_000,
        "5,000-iteration loop ran in O(1) call stack depth without hitting max_depth=1000"
    );

    assert!(!results[1].passed());
    let diag = results[1].diagnostic.as_ref().unwrap();
    assert_eq!(diag.code, "E_TEST_ASSERT");
    assert_eq!(diag.details["predicate"], "eq");
    let witness = diag.witness.as_ref().unwrap();
    assert_eq!(witness.operands.len(), 2);
    assert_eq!(witness.operands[0].reference, "%0");
    assert_eq!(witness.operands[0].value, json!(42));
    assert_eq!(witness.operands[1].value, json!(99));
}

#[test]
fn persistent_content_addressed_cache_reuses_valid_nodes() {
    let scratch = ScratchDir::new();
    let module = compile_wire_ok(&json!({
        "ir_version": 2,
        "name": "cached",
        "declarations": [{
            "k": "fn",
            "bind": "id",
            "in": ["i64"],
            "out": "i64",
            "body": {"b": [{"t": ["ret", "$0"]}]}
        }]
    }));
    let bytes = encode_module(&module).unwrap();
    let first = Compiler::new(Some(scratch.cache())).compile_bytes(&bytes, "cached.bf");
    assert!(first.success());
    assert_eq!(first.cache_stats.misses, 1);

    let second = Compiler::new(Some(scratch.cache())).compile_bytes(&bytes, "cached.bf");
    assert!(second.success());
    assert_eq!(second.cache_stats.hits, 1);
    assert_eq!(second.cache_stats.misses, 0);

    let decoded = decode_module(&bytes).unwrap();
    assert_eq!(decoded.program_id(), module.program_id());
}

#[test]
fn scc_1wl_color_refinement_orders_locally_tied_sccs_across_permutation_and_renaming() {
    // 3-node mutual recursion cycle `A -> B -> C -> A` where `A` and `B` have IDENTICAL local code
    // (`if $0 <= 0 then 0 else next($0 - 1)`), while `C` has a distinct constant (`7`).
    // Under Round-0 neutralization (`Scc(0)`), `A` and `B` tie; 1-WL color refinement must
    // separate `A` (calls `B`) from `B` (calls `C`) invariantly across BOTH declaration order AND bind renaming!
    let make_cycle = |name_a: &str, name_b: &str, name_c: &str, order: [usize; 3]| -> Value {
        let decl_a = json!({
            "k": "fn", "bind": name_a, "in": ["i64"], "out": "i64",
            "dec": {"b": [{"t": ["ret", "$0"]}]},
            "body": {"b": [
                {"i": [[0, "le", "$0", 0]], "t": ["br", "%0", [1], [2]]},
                {"t": ["ret", 0]},
                {"i": [[1, "sub", "$0", 1], [2, "call", format!("@{name_b}"), "%1"]], "t": ["ret", "%2"]}
            ]}
        });
        let decl_b = json!({
            "k": "fn", "bind": name_b, "in": ["i64"], "out": "i64",
            "dec": {"b": [{"t": ["ret", "$0"]}]},
            "body": {"b": [
                {"i": [[0, "le", "$0", 0]], "t": ["br", "%0", [1], [2]]},
                {"t": ["ret", 0]},
                {"i": [[1, "sub", "$0", 1], [2, "call", format!("@{name_c}"), "%1"]], "t": ["ret", "%2"]}
            ]}
        });
        let decl_c = json!({
            "k": "fn", "bind": name_c, "in": ["i64"], "out": "i64",
            "dec": {"b": [{"t": ["ret", "$0"]}]},
            "body": {"b": [
                {"i": [[0, "le", "$0", 0]], "t": ["br", "%0", [1], [2]]},
                {"t": ["ret", 7]},
                {"i": [[1, "sub", "$0", 1], [2, "call", format!("@{name_a}"), "%1"]], "t": ["ret", "%2"]}
            ]}
        });
        let all = [decl_a, decl_b, decl_c];
        json!({
            "ir_version": 2,
            "name": "wl_scc",
            "declarations": [all[order[0]].clone(), all[order[1]].clone(), all[order[2]].clone()]
        })
    };

    let m1 = compile_wire_ok(&make_cycle("alpha_a", "beta_b", "gamma_c", [0, 1, 2]));
    // Reverse lexical priority of A vs B ("z_role_a" > "a_role_b") AND permute declaration order [1, 2, 0]
    let m2 = compile_wire_ok(&make_cycle("z_role_a", "a_role_b", "m_role_c", [1, 2, 0]));

    assert_eq!(m1.aliases["alpha_a"], m2.aliases["z_role_a"]);
    assert_eq!(m1.aliases["beta_b"], m2.aliases["a_role_b"]);
    assert_eq!(m1.aliases["gamma_c"], m2.aliases["m_role_c"]);
}

#[test]
fn scc_automorphism_tie_break_is_permutation_invariant() {
    // Exact 2-node graph automorphism `left <-> right` with identical local bodies:
    // permuting `[left, right]` to `[right, left]` must preserve `NodeId_sigma(f_i) == NodeId(f_i)`
    // and produce byte-identical `.bf` binaries.
    let left = json!({
        "k": "fn", "bind": "sym.left", "in": ["i64"], "out": "i64",
        "dec": {"b": [{"t": ["ret", "$0"]}]},
        "body": {"b": [
            {"i": [[0, "le", "$0", 0]], "t": ["br", "%0", [1], [2]]},
            {"t": ["ret", 1]},
            {"i": [[1, "sub", "$0", 1], [2, "call", "@sym.right", "%1"]], "t": ["ret", "%2"]}
        ]}
    });
    let right = json!({
        "k": "fn", "bind": "sym.right", "in": ["i64"], "out": "i64",
        "dec": {"b": [{"t": ["ret", "$0"]}]},
        "body": {"b": [
            {"i": [[0, "le", "$0", 0]], "t": ["br", "%0", [1], [2]]},
            {"t": ["ret", 1]},
            {"i": [[1, "sub", "$0", 1], [2, "call", "@sym.left", "%1"]], "t": ["ret", "%2"]}
        ]}
    });

    let m_fwd = compile_wire_ok(&json!({
        "ir_version": 2, "name": "auto", "declarations": [left.clone(), right.clone()]
    }));
    let m_rev = compile_wire_ok(&json!({
        "ir_version": 2, "name": "auto", "declarations": [right, left]
    }));

    assert_eq!(m_fwd.aliases["sym.left"], m_rev.aliases["sym.left"]);
    assert_eq!(m_fwd.aliases["sym.right"], m_rev.aliases["sym.right"]);
    assert_eq!(
        encode_module(&m_fwd).unwrap(),
        encode_module(&m_rev).unwrap()
    );
}

// A small file must not be able to fill the memory. Each test below stays small without the
// limit too, so that a lost limit fails a test instead of the computer.

/// A `.bf` payload by hand: a table of `levels` types, each a pair of the one before (the last
/// has 2^levels - 1 parts), one text, and a function with the same instruction `uses` times. Its
/// node id is wrong, which shows only after everything has been read.
fn repeating_file(levels: u8, text: usize, inst: [u8; 2], uses: usize) -> Vec<u8> {
    let uleb = |mut n: usize, out: &mut Vec<u8>| {
        while n > 127 {
            out.push(n as u8 | 128);
            n >>= 7;
        }
        out.push(n as u8);
    };
    let mut body = vec![0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0]; // fn, no parameters, returns unit
    uleb(uses, &mut body);
    for i in 0..uses {
        uleb(i, &mut body);
        body.extend(inst);
    }
    body.extend([0, 0, 0]); // ret unit, no mocks
    let mut payload = vec![2, 0, 0, 0, 1, b'm', levels, 0];
    for i in 1..levels {
        payload.extend([0x10, 2, i - 1, i - 1]);
    }
    payload.push(1); // one text
    uleb(text, &mut payload);
    payload.resize(payload.len() + text, b'a');
    payload.extend([0, 1]); // no blobs, one node
    payload.extend([0; 32]);
    payload.extend((body.len() as u32).to_le_bytes());
    payload.extend(body);
    payload.push(0); // no aliases
    payload
}

fn repeating_module(op: InstOp, uses: usize) -> Module {
    let source = "!bf2 m\nfn f(U)->U:()";
    let result = Compiler::without_cache().compile_wire(source.as_bytes(), "m.bfc");
    let mut module = result.module.unwrap();
    let (_, mut node) = module.nodes.pop_first().unwrap();
    let insts = &mut node.body.as_mut().unwrap().blocks[0].insts;
    insts.extend((0..uses).map(|i| Inst {
        dst: i as u32,
        op: op.clone(),
    }));
    node.id = compute_standalone_node_id(&node);
    module.aliases.insert("f".to_owned(), node.id);
    module.nodes.insert(node.id, node);
    module
}

#[test]
fn a_type_or_text_that_a_small_file_repeats_does_not_fill_the_memory() {
    let read = |levels, text, inst, uses| {
        let file = repeating_file(levels, text, inst, uses);
        let error = baifai::binary::decode_payload(&file, 0).unwrap_err();
        error.code.clone()
    };
    let list_new = |levels: u8| [0x50, levels - 1];
    // One type may have 16,384 parts.
    assert_eq!(read(14, 0, list_new(14), 1), "E_NODE_HASH_MISMATCH");
    assert_eq!(read(15, 0, list_new(15), 0), "E_MODULE_SIZE");
    // The table writes out 32,752 parts and every use 16,383. A module may have 4,194,304.
    assert_eq!(read(14, 0, list_new(14), 254), "E_NODE_HASH_MISMATCH");
    assert_eq!(read(14, 0, list_new(14), 255), "E_MODULE_SIZE");
    // All uses of a text together may take 128 MiB.
    assert_eq!(read(1, 1 << 20, [1, 0], 129), "E_MODULE_SIZE");

    // The writer counts like the reader.
    let pair = |ty: Type, _| Type::Tuple(vec![ty.clone(), ty]);
    let list_new = InstOp::ListNew((1..14).fold(Type::Unit, pair));
    let largest = encode_module(&repeating_module(list_new.clone(), 254)).unwrap();
    assert!(decode_module(&largest).is_ok());
    let text = InstOp::ConstStr("a".repeat(1 << 20));
    for module in [repeating_module(list_new, 255), repeating_module(text, 128)] {
        assert_eq!(encode_module(&module).unwrap_err().code, "E_MODULE_SIZE");
    }
}

fn source_codes(source: &str) -> Vec<String> {
    let result = Compiler::without_cache().compile_wire(source.as_bytes(), "m.bfc");
    result.diagnostics.iter().map(|d| d.code.clone()).collect()
}

fn one_function(body: Value) -> Value {
    json!({"ir_version": 2, "name": "m", "declarations": [
        {"k": "fn", "bind": "f", "in": ["i64"], "out": "i64", "body": {"b": body}}]})
}

#[test]
fn values_and_names_that_double_are_refused_in_every_source_form() {
    let steps = |n: usize, step: &dyn Fn(usize) -> String| (1..=n).map(step).collect::<String>();
    let values = |n| {
        let lets = steps(n, &|i| format!("(v{i} (tup v{0} v{0}))", i - 1));
        format!("!bf2 m\nfn f(I)->I:(let ((v0 $0){lets}) $0)")
    };
    let names = |n| {
        let types = steps(n, &|i| format!("type A{i} = (* A{0} A{0})\n", i - 1));
        format!("!bf2 m\ntype A0 = I\n{types}fn f(A{n})->I:1")
    };
    let generic = |n| {
        let fns = steps(n, &|i| {
            format!("fn g{i}[T](T)->I:(@g{} (tup $0 $0))\n", i - 1)
        });
        format!("!bf2 m\nfn g0[T](T)->I:1\n{fns}fn f(I)->I:(@g{n} $0)")
    };
    let none: [&str; 0] = [];
    for source in [values(13), names(13), generic(13)] {
        assert_eq!(source_codes(&source), none, "{source}");
    }
    for source in [values(14), names(14), generic(14)] {
        assert_eq!(source_codes(&source), ["E_MODULE_SIZE"], "{source}");
    }
    let instructions = |n: usize| {
        let pair = |i: usize| match i {
            0 => json!([0, "tup", "$0", "$0"]),
            _ => json!([i, "tup", format!("%{}", i - 1), format!("%{}", i - 1)]),
        };
        one_function(json!([{"i": (0..n).map(pair).collect::<Value>(), "t": ["ret", "$0"]}]))
    };
    assert_eq!(compile_wire_codes(&instructions(13)), none);
    assert_eq!(compile_wire_codes(&instructions(14)), ["E_MODULE_SIZE"]);
    // One entry of the pool, 256 parts, used 16,384 times.
    let uses: Value = (0..1 << 14).map(|i| json!([i, "list_new", 0])).collect();
    let mut pooled = one_function(json!([{"i": uses, "t": ["ret", "$0"]}]));
    pooled["type_pool"] = json!([{"tuple": vec!["i64"; 255]}]);
    assert_eq!(compile_wire_codes(&pooled), ["E_MODULE_SIZE"]);
}

#[test]
fn errors_briefs_and_blocks_of_a_small_file_stay_small() {
    let insts = |inst: &dyn Fn(usize) -> Value, n: usize| {
        let insts: Value = (0..n).map(inst).collect();
        let doc = one_function(json!([{"i": insts, "t": ["ret", "$0"]}]));
        Compiler::without_cache().compile_wire(&serde_json::to_vec(&doc).unwrap(), "m.json")
    };
    // Each error lists all values before it. After 64 MB the rest is only counted.
    let wrong = insts(&|i| json!([i, "add", true, 1]), 2000).diagnostics;
    let last = wrong.last().unwrap();
    assert_eq!(last.code, "E_MODULE_SIZE");
    assert!(wrong[..wrong.len() - 1].iter().all(|d| d.code == "E_TYPE"));
    let left_out = 2001 - wrong.len();
    assert_eq!(
        last.message,
        format!("{left_out} more errors are not listed")
    );
    assert!((900..1900).contains(&left_out), "{left_out}");
    // The brief of a hole lists them too.
    let hole = |i| json!([i, "hole", i, "i64"]);
    assert_eq!(insts(&hole, 300).holes[299].in_scope.len(), 300);
    let many = insts(&hole, 2000);
    assert_eq!(many.diagnostics[0].code, "E_MODULE_SIZE");
    assert!(many.holes.is_empty());
    // The dominators of every block are kept.
    let chain = |n: usize| {
        let mut blocks = vec![json!({"i": [], "t": ["ret", "$0"]}); n];
        for (i, block) in blocks.iter_mut().enumerate().take(n - 1) {
            block["t"] = json!(["jmp", [i + 1]]);
        }
        one_function(json!(blocks))
    };
    let none: [&str; 0] = [];
    assert_eq!(compile_wire_codes(&chain(1000)), none);
    assert_eq!(compile_wire_codes(&chain(4097)), ["E_MODULE_SIZE"]);
}
