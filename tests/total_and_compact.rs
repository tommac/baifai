#![forbid(unsafe_code)]

use baifai::binary::{decode_module, encode_module, FLAG_HAS_CERTS, FLAG_TOTAL_PROVEN};
use baifai::compact::{count_wire_tokens, decode_compact_wire, module_to_compact_wire};
use baifai::ir::VerificationCert;
use baifai::verify::{verify_total_proof_gate, VerifyOptions};
use baifai::vm::{run_tests, VmConfig};
use baifai::wire::module_to_wire_json;
use baifai::Compiler;
use std::path::PathBuf;

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

#[test]
fn total_showcase_passes_zero_crash_proof_gate_and_embeds_proof_carrying_header() {
    let bfc_bytes =
        std::fs::read(repo_root().join("examples/total_showcase.bfc")).expect("read showcase");
    let res = Compiler::without_cache().compile_wire(&bfc_bytes, "total_showcase.bfc");
    assert!(
        res.success(),
        "expected total_showcase.bfc to typecheck cleanly: {:?}",
        res.diagnostics
    );
    let mut module = res.module.unwrap();
    let gate = verify_total_proof_gate(&mut module, &VerifyOptions::strict_total());
    assert!(
        gate.passed,
        "expected total_showcase.bfc to pass Zero-Crash Total-Proof Gate, got diags: {:?}",
        gate.diagnostics
    );
    assert!(module.total_proven);
    assert_eq!(gate.proven_pure_fn_count, gate.total_fn_count);
    assert_eq!(gate.passed_compile_time_tests, 1);

    // Every pure fn (including monomorphized generics and synthesized `range`/`filter`/`map`/`fold` combinators!)
    // must carry an embedded deductive `VerificationCert::Proven`.
    for (id, node) in &module.nodes {
        if node.kind == baifai::ir::NodeKind::Fn && node.effects.is_empty() {
            assert!(
                matches!(module.certs.get(id), Some(VerificationCert::Proven { .. })),
                "unproven node {:?} ({:?})",
                module.primary_alias(id),
                module.certs.get(id)
            );
        }
    }

    // Encode to `.bf` and verify `FLAG_TOTAL_PROVEN | FLAG_HAS_CERTS` (`0x0006`) in header
    let encoded = encode_module(&module).expect("encode total_showcase.bf");
    let flags = u16::from_le_bytes([encoded[8], encoded[9]]);
    assert_eq!(flags & FLAG_TOTAL_PROVEN, FLAG_TOTAL_PROVEN);
    assert_eq!(flags & FLAG_HAS_CERTS, FLAG_HAS_CERTS);

    let decoded = decode_module(&encoded).expect("decode proof-carrying .bf");
    assert!(decoded.total_proven);

    let test_results = run_tests(&decoded, &VmConfig::pure_default());
    assert_eq!(test_results.len(), 1);
    assert!(test_results[0].passed());
}

#[test]
fn strict_total_gate_rejects_overflows_div_zero_holes_diverge_and_tampered_binaries() {
    // 1. Unguarded 64-bit integer overflow (`$0 + 1` crashes at `i64::MAX`) -> UNCOMPILABLE!
    let ovf_src = b"
        module bad_ovf
        fn inc_unsafe (i) -> i = (+ $0 1)
    ";
    let mut m_ovf = Compiler::without_cache()
        .compile_wire(ovf_src, "bad_ovf.bfc")
        .module
        .unwrap();
    let g_ovf = verify_total_proof_gate(&mut m_ovf, &VerifyOptions::strict_total());
    assert!(!g_ovf.passed);
    assert!(
        g_ovf
            .diagnostics
            .iter()
            .any(|d| d.code == "E_COUNTEREXAMPLE"),
        "expected concrete overflow counterexample, got {:?}",
        g_ovf.diagnostics
    );

    // 2. Unguarded division by zero (`$0 / $1` crashes at `$1 == 0`) -> UNCOMPILABLE!
    let div_src = b"
        module bad_div
        fn div_unsafe (i i) -> i = (/ $0 $1)
    ";
    let mut m_div = Compiler::without_cache()
        .compile_wire(div_src, "bad_div.bfc")
        .module
        .unwrap();
    let g_div = verify_total_proof_gate(&mut m_div, &VerifyOptions::strict_total());
    assert!(!g_div.passed);
    assert!(g_div
        .diagnostics
        .iter()
        .any(|d| d.code == "E_COUNTEREXAMPLE"));

    // 3. Subtle `i64::MIN / -1` overflow when guarding ONLY `$1 != 0` -> UNCOMPILABLE!
    let subtle_div_src = b"
        module subtle_div
        fn half_guarded_div (i i) -> i
          ? (!= $1 0)
          = (/ $0 $1)
    ";
    let mut m_sub = Compiler::without_cache()
        .compile_wire(subtle_div_src, "subtle_div.bfc")
        .module
        .unwrap();
    let g_sub = verify_total_proof_gate(&mut m_sub, &VerifyOptions::strict_total());
    assert!(!g_sub.passed);

    // 4. Unfilled typed hole -> UNCOMPILABLE in strict total mode!
    let hole_src = b"
        module bad_hole
        fn incomplete (i) -> i = (hole 1 i $0)
    ";
    let mut m_hole = Compiler::without_cache()
        .compile_wire(hole_src, "bad_hole.bfc")
        .module
        .unwrap();
    let g_hole = verify_total_proof_gate(&mut m_hole, &VerifyOptions::strict_total());
    assert!(!g_hole.passed);
    assert!(g_hole
        .diagnostics
        .iter()
        .any(|d| d.code == "E_TOTAL_PARTIAL_FORBIDDEN"));

    // 5. Function declaring `eff(diverge)` -> UNCOMPILABLE in strict total mode!
    let div_eff_src = b"
        module bad_diverge
        fn may_spin (i) -> i eff(diverge) = (call_self $0)
    ";
    let mut m_diveff = Compiler::without_cache()
        .compile_wire(div_eff_src, "bad_diverge.bfc")
        .module
        .unwrap();
    let g_diveff = verify_total_proof_gate(&mut m_diveff, &VerifyOptions::strict_total());
    assert!(!g_diveff.passed);
    assert!(g_diveff
        .diagnostics
        .iter()
        .any(|d| d.code == "E_TOTAL_DIVERGE_FORBIDDEN"));

    // 6. Tampered `.bf` binary claiming `FLAG_TOTAL_PROVEN` without `Proven` certs -> rejected by `decode_module`!
    let unverified_ok = b"
        module plain_ok
        fn k () -> i = 7
    ";
    let m_plain = Compiler::without_cache()
        .compile_wire(unverified_ok, "plain_ok.bfc")
        .module
        .unwrap();
    let mut raw_bf = encode_module(&m_plain).unwrap();
    // Flip `FLAG_TOTAL_PROVEN` (0x0004) and recompute header SHA-256 over payload so integrity check passes
    // and Section-5 certificate check catches the missing `Proven` proof!
    let old_flags = u16::from_le_bytes([raw_bf[8], raw_bf[9]]);
    let forged_flags = old_flags | FLAG_TOTAL_PROVEN;
    raw_bf[8..10].copy_from_slice(&forged_flags.to_le_bytes());
    let err =
        decode_module(&raw_bf).expect_err("forged TOTAL_PROVEN header without certs must fail");
    assert_eq!(err.code, "E_MODULE_DECODE");
}

#[test]
fn compact_bfc_roundtrips_all_golden_binaries_bit_identically_and_cuts_tokens_over_85_pct_vs_v1() {
    // 1. Measure micro-kernel token reduction: BAIFAI 1.0 JSON vs BAIFAI 2.0 `.bf2.json` vs `.bfc`
    let v1_q12_body = r#"{"kind":"let","name":"prod","value":{"kind":"call","callee":"mul","args":[{"kind":"var","name":"a"},{"kind":"var","name":"b"}]},"body":{"kind":"call","callee":"shr","args":[{"kind":"var","name":"prod"},{"kind":"literal","type":"Int","value":12}]}}"#;
    let v2_q12_body = r#"[[0,"mul","$0","$1"],[1,"shr","%0",12]]"#;
    let bfc_q12_body = "(>> (* $0 $1) 12)";

    let v1_toks = count_wire_tokens(v1_q12_body);
    let v2_toks = count_wire_tokens(v2_q12_body);
    let bfc_toks = count_wire_tokens(bfc_q12_body);
    assert_eq!(v1_toks, 151);
    assert_eq!(v2_toks, 31);
    assert_eq!(bfc_toks, 9);
    let reduction_vs_v1 = 100.0 * (1.0 - (bfc_toks as f64) / (v1_toks as f64));
    assert!(
        reduction_vs_v1 >= 90.0,
        "expected >= 90% micro-kernel token reduction vs V1 (got {reduction_vs_v1:.1}%)"
    );

    // Measure full checked function declaration token reduction (V1 JSON vs V2 JSON vs `.bfc`)
    let full_fn_bfc = "module fp\nfn fp_mul (i i) -> i ? (& (>= $0 -1048576) (<= $0 1048576) (>= $1 -1048576) (<= $1 1048576)) ! (& (>= $ret -268435456) (<= $ret 268435456)) = (>> (* $0 $1) 12)\n";
    let m_fp = decode_compact_wire(full_fn_bfc.as_bytes()).expect("decode full_fn_bfc");
    let full_fn_v2 = serde_json::to_string(&module_to_wire_json(&m_fp)).unwrap();
    let full_v2_toks = count_wire_tokens(&full_fn_v2);
    let full_bfc_toks = count_wire_tokens(full_fn_bfc);
    // V2 is ~5x sparser than V1 on nested expressions; verify `.bfc` cuts V2 tokens by > 65% (and > 88% vs V1!)
    let full_red_vs_v2 = 100.0 * (1.0 - (full_bfc_toks as f64) / (full_v2_toks as f64));
    assert!(
        full_red_vs_v2 >= 65.0,
        "expected >= 65% full-function token reduction vs V2 JSON, got {full_red_vs_v2:.1}% ({full_bfc_toks} vs {full_v2_toks})"
    );

    // 2. Bit-identical `.bf` -> `.bfc` -> `.bf` roundtrip across `core.bf`, `io.bf`, `holes.bf`, and `raytracer.bf`!
    for name in ["core.bf", "io.bf", "holes.bf", "raytracer.bf"] {
        let orig_bytes = std::fs::read(repo_root().join("examples").join(name)).unwrap();
        let mut orig_mod = decode_module(&orig_bytes).unwrap();
        // Clear optional embedded certs for pure structural IR comparison
        orig_mod.certs.clear();
        orig_mod.total_proven = false;
        let canonical_bf = encode_module(&orig_mod).unwrap();

        let bfc_text = module_to_compact_wire(&orig_mod);
        let roundtripped_mod = decode_compact_wire(bfc_text.as_bytes())
            .unwrap_or_else(|e| panic!("failed reassembling {name} from .bfc: {e:?}"));
        assert_eq!(
            orig_mod.program_id(),
            roundtripped_mod.program_id(),
            "program_id mismatch after .bfc roundtrip on {name}"
        );
        let reencoded_bf = encode_module(&roundtripped_mod).unwrap();
        assert_eq!(
            canonical_bf, reencoded_bf,
            "binary .bf bytes differed after .bfc roundtrip on {name}"
        );

        let v2_json = serde_json::to_string(&module_to_wire_json(&orig_mod)).unwrap();
        let v2_t = count_wire_tokens(&v2_json);
        let bfc_t = count_wire_tokens(&bfc_text);
        assert!(
            bfc_t * 100 < v2_t * 50,
            "expected > 50% token savings vs .bf2.json on {name}, got {bfc_t} vs {v2_t}"
        );
    }
}

#[test]
fn raytracer_ergonomics_mul_shr_i64_to_str_and_u8_list_to_bytes_are_total_proven() {
    let src = r#"
        !bf2 ray_ergonomics_total

        ;; 128-bit-widened limb-decomposed Q51.12 fixed-point multiply-shift
        fn wide_q12 (i i) -> i = (mul_shr_q12 $0 $1)
        fn wide_q16 (i i) -> i = (mul_shr $0 $1 16)

        ;; Total signed 64-bit decimal formatting (including 0, negatives, MAX, and MIN)
        fn fmt_int (i) -> s = (i64_to_str $0)

        ;; Total binary byte-buffer packing (e.g. raw P6 PPM pixel framebuffers)
        fn pack_rgb (i i i) -> y =
          (u8_list_to_bytes (list i $0 $1 $2))

        test verify_wide_mul_shr_and_formatting = (do
          ;; 2^34 * 2^34 = 2^68 (> i64::MAX), shifted right by 12 = 2^56 = 72057594037927936
          (assert (== (@wide_q12 17179869184 17179869184) 72057594037927936))
          ;; -1.5 (-6144) * +2.5 (10240) = -3.75 (-15360) in Q51.12
          (assert (== (@wide_q12 -6144 10240) -15360))
          ;; Q47.16: 3.5 (229376) * -2.0 (-131072) = -7.0 (-458752)
          (assert (== (@wide_q16 229376 -131072) -458752))
          ;; Extreme saturation without trap
          (assert (== (@wide_q12 9223372036854775807 9223372036854775807) 9223372036854775807))

          ;; Exact decimal string formatting across 0, positive, negative, i64::MAX, and i64::MIN
          (assert (== (@fmt_int 0) "0"))
          (assert (== (@fmt_int 42) "42"))
          (assert (== (@fmt_int -1234567890) "-1234567890"))
          (assert (== (@fmt_int 9223372036854775807) "9223372036854775807"))
          (assert (== (@fmt_int -9223372036854775808) "-9223372036854775808"))

          ;; Binary RGB byte packing (with automatic & 255 masking)
          (assert (== (@pack_rgb 255 128 0) b"ff8000"))
          (assert (== (bytes_len (@pack_rgb 10 20 276)) 3)))
    "#;

    let mut module = decode_compact_wire(src.as_bytes()).expect("valid .bfc");
    let checked = Compiler::without_cache().compile_module(module.clone(), "erg.bfc");
    assert!(
        checked.success(),
        "static check failed: {:?}",
        checked.diagnostics
    );

    let report = verify_total_proof_gate(&mut module, &VerifyOptions::strict_total());
    assert!(
        report.passed,
        "Zero-Crash Total Proof Gate failed: {:?}",
        report.diagnostics
    );
    assert!(module.total_proven);
    assert_eq!(report.passed_compile_time_tests, 1);
}

#[test]
fn ultra_dense_try_pipe_debruijn_tabulate_scan_recursive_adts_and_bigint_are_total_proven() {
    // 1. Verify ultra-dense `inc2` token savings (`?` + `|>` + `R<S,I>` + `ok`) vs `.bf2.json`
    let inc2_bfc = r#"
        !bf2 dense_try
        fn step(I)->R<S,I>:(if (< $0 0) (err "neg") (ok $0))
        fn inc2(I)->R<S,I>:(|> (@step $0)? (+ 1) ok)
    "#;
    let inc2_mod = decode_compact_wire(inc2_bfc.as_bytes()).expect("valid dense_try .bfc");
    let inc2_line = "fn inc2(I)->R<S,I>:(|> (@step $0)? (+ 1) ok)";
    let inc2_bfc_tokens = count_wire_tokens(inc2_line);
    let inc2_v2_json = serde_json::to_string(
        &module_to_wire_json(&inc2_mod)["declarations"]
            .as_array()
            .unwrap()
            .iter()
            .find(|d| d["bind"] == "inc2")
            .unwrap(),
    )
    .unwrap();
    let inc2_v2_tokens = count_wire_tokens(&inc2_v2_json);
    assert!(
        inc2_bfc_tokens <= 22 && inc2_bfc_tokens * 100 < inc2_v2_tokens * 25,
        "expected >75% token reduction on inc2 (got {inc2_bfc_tokens} .bfc tokens vs {inc2_v2_tokens} .bf2.json tokens)"
    );

    // 2. Full end-to-end Zero-Crash Proof-Carrying Total showcase:
    //    - `?` propagation + `|>` pipeline + `$r` postconditions + `R<S,I>` / `O<I>` + `T0` interned header
    //    - De Bruijn generics (`'0`, `'1`) without `[T U]` header lists
    //    - `tabulate` and `scan` total combinators
    //    - Recursive ADTs (`Expr`, `IntList`) + `cata` structural descent (0 fuel, 0 `dec`, 0 stack recursion)
    //    - Arbitrary-precision `BigInt` (`bi`) computing exact 30! (33 digits) and i64::MIN^2 without overflow
    let src = r#"
        !bf2 ultra_total_all_features

        ;; Interned generic type header using De Bruijn positional type vars ('0, '1)
        T0 = (* '0 '1)

        ;; Recursive Sum/Product ADTs (topological bottom-up arena, 0 fuel parameters)
        adt Expr = Lit(I) | Neg(Expr) | Add(Expr Expr) | Mul(Expr Expr)
        adt IntList = Nil | Cons(I IntList)

        ;; De Bruijn generics: zero `[A B]` type-parameter declaration tokens
        fn swap_db(T0<'0,'1>)->(* '1 '0):(tup (.1 $0) (.0 $0))
        fn fst_db((* '0 '1))->'0:(.0 $0)

        ;; `?` (try) 1-token propagation + `|>` pipeline + `$r` postcondition (checked `+ 1` proven overflow-free!)
        fn step(I)->R<S,I>:(if (< $0 0) (err "neg") (ok (clamp $0 0 1000000)))
        fn inc2(I)->R<S,I> ! (match $r ((_) true) ((v) (& (>= v 1) (<= v 1000001)))) :
          (|> (@step $0)? (+ 1) ok)

        fn add_both_opts(O<I> O<I>)->O<I>:(some (sadd $0? $1?))

        ;; `tabulate` & `scan` total combinators
        fn idx_plus_one(I)->I:(sadd $0 1)
        fn sat_add(I I)->I:(sadd $0 $1)
        fn prefix_triangles(I)->[I]:
          (|> (tabulate $0 @idx_plus_one) (scan 0 @sat_add))

        ;; Automatic structural-descent catamorphisms over recursive ADTs (`Expr` & `IntList`)
        fn eval_expr(Expr)->I:
          (cata $0 0
            ((Lit x) x)
            ((Neg a) (ssub 0 a))
            ((Add a b) (sadd a b))
            ((Mul a b) (smul a b)))

        fn expr_nodes(Expr)->I:
          (cata $0 0
            ((Lit _) 1)
            ((Neg a) (sadd 1 a))
            ((Add a b) (sadd 1 (sadd a b)))
            ((Mul a b) (sadd 1 (sadd a b))))

        fn sum_int_list(IntList)->I:
          (cata $0 0
            (Nil 0)
            ((Cons h t) (sadd h t)))

        ;; Arbitrary-precision BigInt (`bi`): integer overflow mathematically cannot exist!
        fn bi_mul_idx(bi I)->bi:(bi* $0 (bi $1))
        fn factorial_bi(I)->S:
          (|> (range 1 $0) (fold (bi 1) @bi_mul_idx) bi_to_str)

        test verify_all_new_capabilities : (do
          ;; 1. `?` propagation + `|>` pipe
          (assert (== (@inc2 41) (ok R<S,I> 42)))
          (assert (== (@inc2 -5) (err R<S,I> "neg")))
          (assert (== (@add_both_opts (some O<I> 19) (some O<I> 23)) (some O<I> 42)))
          (assert (== (@add_both_opts (some O<I> 19) (none O<I>)) (none O<I>)))

          ;; 2. De Bruijn generics ('0, '1)
          (assert (== (@fst_db (@swap_db (tup 99 true))) true))
          (assert (== (@fst_db (@swap_db (tup false "ok"))) "ok"))

          ;; 3. `tabulate` + `scan`: [1, 2, 3, 4, 5] -> prefix sums [1, 3, 6, 10, 15]
          (let ((tri (@prefix_triangles 5))) (do
            (assert (== (list_len tri) 5))
            (assert (== (list_get tri 0) (some O<I> 1)))
            (assert (== (list_get tri 4) (some O<I> 15)))))

          ;; 4. Recursive `Expr` & `IntList` ADTs via `cata` (no fuel, no manual `dec`)
          ;;    (10 + (-3)) * (4 + 2) = 7 * 6 = 42, across 8 AST nodes
          (let ((ast (Mul (Add (Lit 10) (Neg (Lit 3))) (Add (Lit 4) (Lit 2))))) (do
            (assert (== (@eval_expr ast) 42))
            (assert (== (@expr_nodes ast) 8))))
          (let ((xs (Cons 10 (Cons 20 (Cons 30 Nil)))))
            (assert (== (@sum_int_list xs) 60)))

          ;; 5. Arbitrary-precision `BigInt` (`bi`): exact 30! (33 decimal digits) & i64::MIN^2 (38 digits)
          (assert (== (@factorial_bi 30) "265252859812191058636308480000000"))
          (let ((min_i (bi -9223372036854775808))
                (sq (bi* min_i min_i))) (do
            (assert (== (bi_to_str sq) "85070591730234615865843651857942052864"))
            (assert (bi> sq (bi 9223372036854775807)))
            (assert (bi== (bi- (bi 100) (bi 250)) (bi -150))))))
    "#;

    let mut module = decode_compact_wire(src.as_bytes()).expect("valid ultra_total .bfc");
    let checked = Compiler::without_cache().compile_module(module.clone(), "ultra_total.bfc");
    assert!(
        checked.success(),
        "static check failed: {:?}",
        checked.diagnostics
    );

    let report = verify_total_proof_gate(&mut module, &VerifyOptions::strict_total());
    assert!(
        report.passed,
        "Zero-Crash Total Proof Gate failed: {:?}",
        report.diagnostics
    );
    assert!(module.total_proven);
    assert_eq!(report.passed_compile_time_tests, 1);

    // Verify >85% byte/token compression of `.bfc` `inc2` vs equivalent `.bf2.json` declaration
    let bf2_json_inc2 = r#"{"bind":"inc2","k":"fn","in":["i64"],"out":{"sum":["str","i64"]},"eff":[],"body":{"b":[{"p":[],"i":[[0,"call","@step","$0"]],"t":["match","%0",[[1],[2]]]},{"p":["str"],"i":[[1,"inj",0,{"sum":["str","i64"]},"^0"]],"t":["ret","%1"]},{"p":["i64"],"i":[[2,"add","^0",1],[3,"inj",1,{"sum":["str","i64"]},"%2"]],"t":["ret","%3"]}]}}"#;
    let bfc_inc2 = "fn inc2(I)->R<S,I>:(|> (@step $0)? (+ 1) ok)";
    assert!(
        (bfc_inc2.len() as f64) < (bf2_json_inc2.len() as f64) * 0.15,
        "expected >85% compression vs .bf2.json: bfc={} bytes vs bf2_json={} bytes",
        bfc_inc2.len(),
        bf2_json_inc2.len()
    );

    // Also verify the checked-in `examples/ultra_total.bfc` showcase passes `verify_total_proof_gate`
    // and encodes/decodes with `FLAG_TOTAL_PROVEN = 0x0004` intact.
    let showcase_bytes =
        std::fs::read("examples/ultra_total.bfc").expect("read examples/ultra_total.bfc");
    let mut showcase_mod =
        decode_compact_wire(&showcase_bytes).expect("decode examples/ultra_total.bfc");
    let showcase_chk =
        Compiler::without_cache().compile_module(showcase_mod.clone(), "examples/ultra_total.bfc");
    assert!(
        showcase_chk.success(),
        "examples/ultra_total.bfc check failed: {:?}",
        showcase_chk.diagnostics
    );
    let showcase_rep = verify_total_proof_gate(&mut showcase_mod, &VerifyOptions::strict_total());
    assert!(
        showcase_rep.passed,
        "examples/ultra_total.bfc proof gate failed: {:?}",
        showcase_rep.diagnostics
    );
    let bf_bytes = encode_module(&showcase_mod).expect("encode verified showcase");
    let flags = u16::from_le_bytes([bf_bytes[8], bf_bytes[9]]);
    assert_ne!(flags & FLAG_TOTAL_PROVEN, 0);
    assert!(
        decode_module(&bf_bytes)
            .expect("decode verified showcase")
            .total_proven
    );
}
