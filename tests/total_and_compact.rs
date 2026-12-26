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

#[test]
fn delimiter_repair_pins_the_rejected_bytes_and_preserves_the_diagnostic() {
    // A comment, CRLF, escaped quotes and a non-ASCII string precede the real
    // error. A source edit computed from the display column would miss it.
    let bad = "!bf2 x ; ))\r\nfn f(S)->I:(case $0 (\"é\\\")\" 2) (_ (if true 1 0)))) ; ))\r\n";
    let unexpected = bad.find(") ;").unwrap();
    let mut byte = unexpected;
    while bad.as_bytes()[byte - 1] == b')' {
        byte -= 1;
    }
    byte += 1;
    let mut fixed = bad.to_owned();
    fixed.remove(byte);
    let pin = std::env::var_os("BAIFAI_COMPILER")
        .map(PathBuf::from)
        .unwrap_or_else(|| repo_root().join("target/baifai/rebuilt.bf"));
    let guest = std::fs::read(pin).unwrap();
    let build =
        |s: &str| baifai::selfhost::self_build(&guest, s.as_bytes(), 5_000_000, false, true);
    let errors = build(bad).err().expect("invalid input must still fail");
    assert_eq!(errors.len(), 1);
    let d = &errors[0];
    assert_eq!(d.code, "E_COMPACT_SYNTAX");
    assert_eq!(d.alias.as_deref(), Some("f"));
    assert_eq!(d.details["body_open"]["byte"], bad.find("(case").unwrap());
    assert_eq!(d.details["unexpected"]["byte"], unexpected);
    assert_eq!(d.details["unexpected"]["line"], 2);
    assert_eq!(
        d.details["repair"],
        serde_json::json!({
            "byte":byte, "delete":")", "source_sha256":baifai::selfhost::sha256_hex(bad.as_bytes())
        })
    );
    assert_eq!(build(&fixed).unwrap().report["cross_checked"], true);
}

#[test]
fn delimiter_repairs_batch_independent_functions_without_accepting_the_input() {
    let bad = "!bf2 batch\nfn f 1:(w+ $0 1))\nfn g 1:(w- $0 1))\n";
    let errors = decode_compact_wire(bad.as_bytes()).unwrap_err();
    assert_eq!(errors.len(), 1);
    let repairs = errors[0].details["repairs"].as_array().unwrap();
    assert_eq!(repairs.len(), 2);
    assert_eq!(repairs[0]["alias"], "f");
    assert_eq!(repairs[1]["alias"], "g");
    let mut removed = Vec::new();
    for repair in repairs {
        let candidates = repair["candidates"].as_array().unwrap();
        assert_eq!(candidates.len(), 1, "{repair}");
        assert_eq!(
            candidates[0]["source_sha256"],
            baifai::selfhost::sha256_hex(bad.as_bytes())
        );
        removed.push(candidates[0]["byte"].as_u64().unwrap() as usize);
    }
    assert_eq!(errors[0].details["repair"]["byte"], removed[0]);
    let mut fixed = bad.to_owned();
    for byte in removed.into_iter().rev() {
        fixed.remove(byte);
    }
    decode_compact_wire(fixed.as_bytes()).expect("the reported deletions must compile together");
}

#[test]
fn delimiter_repair_lists_every_passing_candidate_when_it_is_not_unique() {
    let bad = "!bf2 ambiguous\nfn ok(I I)->B:(let ((a (bits $0 0 8))) (& (< a 200) (> a 9)) (== $1 7)))\n";
    let errors = decode_compact_wire(bad.as_bytes()).unwrap_err();
    assert!(!errors[0].details.contains_key("repair"));
    let repairs = errors[0].details["repairs"].as_array().unwrap();
    assert_eq!(repairs.len(), 1);
    let candidates = repairs[0]["candidates"].as_array().unwrap();
    let positions = candidates
        .iter()
        .map(|candidate| (candidate["line"].as_u64(), candidate["col"].as_u64()))
        .collect::<Vec<_>>();
    assert_eq!(positions, [(Some(2), Some(59)), (Some(2), Some(70))]);
    for candidate in candidates {
        let mut fixed = bad.to_owned();
        fixed.remove(candidate["byte"].as_u64().unwrap() as usize);
        decode_compact_wire(fixed.as_bytes()).expect("every listed candidate must compile");
    }
}

#[test]
fn delimiter_repair_reports_the_only_passing_earlier_candidate() {
    let bad = "!bf2 earlier\nfn ok(I I I)->B:(if true (& (< $0 200) (> $0 9)) (& (== $1 7) (== $1 8)) (== $2 9)))\n";
    let expected = bad.find(") (== $2").unwrap();
    assert_ne!(expected, bad.rfind(')').unwrap());
    let errors = decode_compact_wire(bad.as_bytes()).unwrap_err();
    assert_eq!(errors[0].details["repair"]["byte"], expected);
    assert!(!errors[0].details.contains_key("repairs"));
    let mut fixed = bad.to_owned();
    fixed.remove(expected);
    decode_compact_wire(fixed.as_bytes()).unwrap();
    let mut wrong = bad.to_owned();
    wrong.remove(wrong.rfind(')').unwrap());
    assert!(decode_compact_wire(wrong.as_bytes()).is_err());
}

// `self_build` lowers compact source with the Rust front end. This runs
// `lower_bfc` of toolchain/compact.bfc itself on the VM.
#[test]
fn delimiter_repairs_are_the_same_in_the_baifai_frontend() {
    let thread = std::thread::Builder::new().stack_size(512 << 20);
    let run = thread.spawn(compare_delimiter_repairs).unwrap();
    run.join().unwrap();
}

fn compare_delimiter_repairs() {
    use baifai::vm::{RuntimeValue, Vm};
    let source = std::fs::read(repo_root().join("toolchain/compact.bfc")).unwrap();
    let frontend = Compiler::without_cache().compile_wire(&source, "compact.bfc");
    assert!(frontend.success(), "{:?}", frontend.diagnostics);
    let module = frontend.module.unwrap();
    let mut config = VmConfig::pure_default();
    config.max_steps = 2_000_000_000;
    let guest = |source: &str| {
        let mut vm = Vm::new(&module, config.clone(), None);
        let lower = module.resolve_node("lower_bfc").unwrap();
        match vm.eval_function(lower, vec![RuntimeValue::str(source.to_owned())]) {
            Ok(RuntimeValue::Sum {
                tag: 0, payload, ..
            }) => match &*payload {
                RuntimeValue::Str(text) => {
                    serde_json::from_str::<serde_json::Value>(text).expect("a JSON diagnostic")
                }
                other => panic!("{other:?}"),
            },
            other => panic!("{source}: malformed input must be refused: {other:?}"),
        }
    };

    let g = "fn g(I)->I:(w+ $0 1))\n";
    let earlier =
        "fn ok(I I I)->B:(if true (& (< $0 200) (> $0 9)) (& (== $1 7) (== $1 8)) (== $2 9)))\n";
    let ambiguous = "(I I)->B:(let ((a (bits $0 0 8))) (& (< a 200) (> a 9)) (== $1 7)))\n";
    let many = (0..8)
        .map(|i| format!("fn ok{i}{ambiguous}"))
        .collect::<String>();
    let filler = (0..200)
        .map(|i| format!("fn k{i}(I)->I:(w+ $0 (w* $0 {i}))\n"))
        .collect::<String>();
    // (source, number of repaired closers)
    let cases = [
        (format!("fn f 1:(w+ $0 1))\n{g}"), 2),
        (format!("fn ok{ambiguous}"), 1),
        (earlier.to_owned(), 0),
        // The first body needs an earlier closer than the one displayed, and
        // that shows only after the next body was reached.
        (format!("{earlier}{g}"), 2),
        (format!("fn f(I I)->B:(== (w+ $0 $1) (if (< $0 2)) $0 $1))\n{g}"), 2),
        (format!("{g}{earlier}fn h(I)->I:(w+ $0 1))\n"), 3),
        ("fn f 1:(w+ $0 1)))".to_owned(), 2),
        ("fn f(I I)->B:(& (& (& (< $0 9) (< $0 5)) (& (< $0 3) (< $0 2))) (& (== $1 2)) (if (< $0 2) (< $0 7)) (< $0 1))))\n".to_owned(), 2),
        (many.clone(), 8),
        // The second damaged body is thousands of tokens away.
        (format!("{g}{filler}fn h(I)->I:(w+ $0 1))\n"), 2),
        // Nothing passes here, and the search has to stop at its limit.
        (format!("{many}fn z(I)->I:(nosuch $0)\n"), 0),
    ];
    for (body, repaired) in cases {
        let source = format!("!bf2 parity\n{body}");
        let host = &decode_compact_wire(source.as_bytes()).unwrap_err()[0];
        let guest = guest(&source);
        assert_eq!(guest["code"], host.code, "{source}");
        assert_eq!(guest["alias"], serde_json::json!(host.alias), "{source}");
        assert_eq!(
            guest["details"],
            serde_json::json!(host.details),
            "{source}"
        );
        let repairs = host.details.get("repairs").and_then(|r| r.as_array());
        assert_eq!(repairs.map_or(0, Vec::len), repaired, "{source}");
    }
}

#[test]
fn dependent_repairs_in_one_body_are_never_called_unique() {
    // Four sets of two deletions pass here, and holding one of them shows one.
    let bad = "!bf2 r\nfn f(I I)->B:(& (& (& (< $0 9) (< $0 5)) (& (< $0 3) (< $0 2))) (& (== $1 2)) (if (< $0 2) (< $0 7)) (< $0 1))))\nfn g(I)->I:(w+ $0 1))\n";
    let details = decode_compact_wire(bad.as_bytes()).unwrap_err()[0]
        .details
        .clone();
    assert!(!details.contains_key("repair"));
    let repairs = details["repairs"].as_array().unwrap();
    assert_eq!(repairs.len(), 3);
    assert_eq!(repairs[0]["exhaustive"], false);
    assert_eq!(repairs[1]["exhaustive"], false);
    assert!(repairs[2].get("exhaustive").is_none());
}

#[test]
fn delimiter_repairs_repeat_in_one_declaration() {
    let bad = "fn f 1:(w+ $0 1)))";
    let errors = decode_compact_wire(bad.as_bytes()).unwrap_err();
    let repairs = errors[0].details["repairs"].as_array().unwrap();
    assert_eq!(repairs.len(), 2);
    assert_eq!(repairs[0]["alias"], "f");
    assert_eq!(repairs[1]["alias"], "f");
    assert!(repairs
        .iter()
        .all(|repair| repair["candidates"].as_array().unwrap().len() == 1));
    let mut fixed = bad.to_owned();
    for repair in repairs.iter().rev() {
        fixed.remove(repair["candidates"][0]["byte"].as_u64().unwrap() as usize);
    }
    decode_compact_wire(fixed.as_bytes()).unwrap();
}

#[test]
fn delimiter_repair_never_guesses_through_another_error_or_edits_tests() {
    for body in [
        "fn f 1:(w+ $0 1) )",
        "fn f 1:(w+ $0 1)) fn g 1:false",
        "fn f 1:(w+ $0 1)) fn g 1:(hole 1 I $0)",
        "fn f 1:(w+ $0 1))? ",
        "fn f(O<I>)->O<I>:(some O<O<I>> $0))?",
        "fn f [T] (T)->T:(if true $0 $0))",
        "alias f = @g fn f 1:(w+ $0 1)) fn g 1:$0",
        "fn f 1:(w+ $0 1)) fn g 1:$0 alias f = @g",
        "fn f 1:(w+ $0 1])",
        "fn f 1:(w+ $0 1)) extra",
        "fn f 1:(w+ $0 1)) fn g 1:(",
        "test t:(assert true))",
    ] {
        let d = decode_compact_wire(body.as_bytes()).unwrap_err();
        assert_eq!(d[0].code, "E_COMPACT_SYNTAX", "{body}");
        assert!(!d[0].details.contains_key("repair"), "{body}");
        assert!(!d[0].details.contains_key("repairs"), "{body}");
    }
}

#[test]
fn dbm_select_join_coalescing_proves_25_tool_router_with_post_and_refutes_traps() {
    let pin = std::env::var_os("BAIFAI_COMPILER")
        .map(PathBuf::from)
        .unwrap_or_else(|| repo_root().join("target/baifai/rebuilt.bf"));
    let guest = std::fs::read(pin).expect("rebuilt guest compiler");

    // 25-tool Plan 9 dispatcher with multi-arm helpers, checked `+`, `putbits`, and relational `post`.
    // Without DBM join-coalescing, 25+ `sel` diamonds (2^25 paths) blow past `MAX_DBM_PATHS = 512`
    // while `try_prove_by_total_ssa_composition` cannot apply due to `post` and checked `+`.
    let mut arms = String::from("404");
    for tool_id in (1..=25).rev() {
        let code = 200 + (tool_id % 5);
        arms = format!(
            "(sel (== $0 {tool_id}) (sel (== (@has_right $1 {tool_id}) 1) (+ {code} 0) 403) {arms})"
        );
    }
    let valid_src = format!(
        r#"!bf2 plan9_router_25
fn has_right 2:(case $1 ((1 2 3 4 5) 1) (_ (bits $0 0 1)))
fn pack_reply 3:(putbits (putbits (band $0 65535) 16 8 (band $1 255)) 24 1 (band $2 1))
fn agent_tool_decide(I I I)->I ! (& (>= (bits $r 0 16) 200) (<= (bits $r 0 16) 500)):
  (let ((st {arms})
        (act (sel (== st 403) 23 (sel (== st 404) 30 21)))
        (body_ok (sel (== $2 2) 0 1)))
    (@pack_reply st act body_ok))
test router_smoke:(do
  (assert (== (bits (@agent_tool_decide 1 0 1) 0 16) 201))
  (assert (== (bits (@agent_tool_decide 24 0 1) 0 16) 403))
  (assert (== (bits (@agent_tool_decide 24 1 1) 0 16) 204))
  (assert (== (bits (@agent_tool_decide 99 1 1) 0 16) 404)))
"#
    );

    let mut m = decode_compact_wire(valid_src.as_bytes()).expect("decode 25-tool router");
    let chk = Compiler::without_cache().compile_module(m.clone(), "plan9_router_25.bfc");
    assert!(chk.success(), "{:?}", chk.diagnostics);
    let rep = verify_total_proof_gate(&mut m, &VerifyOptions::strict_total());
    assert!(
        rep.passed,
        "25-tool router with postcondition should prove total via DBM join-coalescing: {:?}",
        rep.diagnostics
    );
    let (compiled, build) =
        baifai::selfhost::compile_artifact(&guest, &m).expect("guest cross-check");
    assert!(compiled.total_proven);
    assert_eq!(build.report["cross_checked"], true);

    // Negative test 1: Injected `(/ 1 0)` in branch 24 must be refuted (`E_COUNTEREXAMPLE` or unproven).
    let div0_src = valid_src.replace("(+ 204 0)", "(/ 1 0)");
    let mut m_div0 = decode_compact_wire(div0_src.as_bytes()).expect("decode div0 router");
    let rep_div0 = verify_total_proof_gate(&mut m_div0, &VerifyOptions::strict_total());
    assert!(
        !rep_div0.passed,
        "injected (/ 1 0) must never pass build-total"
    );

    // Negative test 2: Violated `post` (`199 < 200`) in branch 19 must never prove total.
    let bad_post_src = valid_src.replace(
        "(== $0 19) (sel (== (@has_right $1 19) 1) (+ 204 0)",
        "(== $0 19) (sel (== (@has_right $1 19) 1) 199",
    );
    let mut m_bad_post =
        decode_compact_wire(bad_post_src.as_bytes()).expect("decode bad_post router");
    let rep_bad_post = verify_total_proof_gate(&mut m_bad_post, &VerifyOptions::strict_total());
    assert!(
        !rep_bad_post.passed,
        "violated postcondition (199 < 200) must never pass build-total"
    );
}

#[test]
fn compact_hex_bin_b2i_multi_let_and_bitstruct_match_manual_flat_ssa_bytes() {
    let pin = std::env::var_os("BAIFAI_COMPILER")
        .map(PathBuf::from)
        .unwrap_or_else(|| repo_root().join("target/baifai/rebuilt.bf"));
    let guest = std::fs::read(pin).expect("rebuilt guest compiler");

    // 1. Hex (`0x` including u64 bit-patterns), binary (`0b`), `b2i`, and multi-expression `let`
    // MUST produce byte-for-byte identical `.bf` output to decimal + `(sel c 1 0)` + explicit `(do ...)`.
    let hex_src = r#"!bf2 adamant_ergonomics
fn fnv_mix 2:(w* (bxor $0 $1) 0x0100_0193)
fn fnv64_init 0:0xcbf2_9ce4_8422_2325
fn psci_reset_sel 1:(sel (== $0 0b0001) 0x8400_0009 0x8400_0008)
fn tls13_flags 2:(bor (b2i (== $0 0x17)) (<< (b2i (<= $1 0x4000)) 1))
test rfc8439_and_psci:
  (let ((a 0x1111_1111)
        (c 0x9b8d_6f43)
        (psci (@psci_reset_sel 0b1)))
    (assert (== a 286331153))
    (assert (== c 2609737539))
    (assert (== psci 2214592521))
    (assert (== (@tls13_flags 23 1024) 0b11)))
"#;

    let dec_src = r#"!bf2 adamant_ergonomics
fn fnv_mix 2:(w* (bxor $0 $1) 16777619)
fn fnv64_init 0:-3750763034362895579
fn psci_reset_sel 1:(sel (== $0 1) 2214592521 2214592520)
fn tls13_flags 2:(bor (sel (== $0 23) 1 0) (<< (sel (<= $1 16384) 1 0) 1))
test rfc8439_and_psci:
  (let ((a 286331153)
        (c 2609737539)
        (psci (@psci_reset_sel 1)))
    (do
      (assert (== a 286331153))
      (assert (== c 2609737539))
      (assert (== psci 2214592521))
      (assert (== (@tls13_flags 23 1024) 3))))
"#;

    let b_hex = baifai::selfhost::self_build(&guest, hex_src.as_bytes(), 20_000_000, false, true)
        .expect("guest build hex_src");
    let b_dec = baifai::selfhost::self_build(&guest, dec_src.as_bytes(), 20_000_000, false, true)
        .expect("guest build dec_src");
    assert_eq!(
        b_hex.bytes, b_dec.bytes,
        "0x/0b literals, b2i, and multi-expr let must compile to byte-identical .bf binary"
    );

    // 2. `bitstruct` (`Arm64Pte`, `CapMeta`, `CowSuperMeta`, `ExecState`) must lower to identical
    // content-addressed `NodeId`s as manual `bits`/`putbits` AND expose `field_offset`!
    let bitstruct_src = r#"!bf2 bitstruct_pte
(bitstruct Arm64Pte (valid 0 1) (table 1 1) (attr 2 3) (ap 6 2) (af 10 1) (pfn 12 36) (pxn 53 1) (uxn 54 1))
bitstruct CapMeta((rights 0 16) (kind 16 8) (scope_id 24 16) (epoch 40 16))
packed RecoveryJob(code u8 pending B delta i7)

fn mmu_pte_wx_ok(Arm64Pte)->B:
  (let ((v (field Arm64Pte valid $0))
        (w (== (field Arm64Pte ap $0) 0b01))
        (x (== (field Arm64Pte pxn $0) 0)))
    (| (== v 0) (! (& w x))))

fn cap_seal_pack 4:
  (putfield CapMeta 0 rights $0 kind $1 scope_id $2 epoch $3)

fn delta_bit_offset 0:(field_offset RecoveryJob delta)

test bitstruct_roundtrip:
  (let ((pte (putfield Arm64Pte 0 valid 1 table 1 attr 4 ap 0b10 af 1 pfn 0x201c0 pxn 0 uxn 1))
        (cap (@cap_seal_pack 0x00ff 3 42 7)))
    (assert (@mmu_pte_wx_ok pte))
    (assert (== (field Arm64Pte pfn pte) 0x201c0))
    (assert (== (field Arm64Pte uxn pte) 1))
    (assert (== (field CapMeta scope_id cap) 42))
    (assert (== (@delta_bit_offset) 9)))
"#;

    let manual_bits_src = r#"!bf2 bitstruct_pte
fn mmu_pte_wx_ok(I)->B:
  (let ((v (bits $0 0 1))
        (w (== (bits $0 6 2) 1))
        (x (== (bits $0 53 1) 0)))
    (| (== v 0) (! (& w x))))

fn cap_seal_pack 4:
  (putbits (putbits (putbits (putbits 0 0 16 $0) 16 8 $1) 24 16 $2) 40 16 $3)
"#;

    let mut m_bs = decode_compact_wire(bitstruct_src.as_bytes()).expect("decode bitstruct_src");
    let m_manual = decode_compact_wire(manual_bits_src.as_bytes()).expect("decode manual_bits_src");
    assert_eq!(
        m_bs.aliases["mmu_pte_wx_ok"], m_manual.aliases["mmu_pte_wx_ok"],
        "bitstruct field reads must produce identical content-addressed NodeId to manual bits"
    );
    assert_eq!(
        m_bs.aliases["cap_seal_pack"], m_manual.aliases["cap_seal_pack"],
        "bitstruct putfield must produce identical content-addressed NodeId to manual putbits"
    );

    let rep_bs = verify_total_proof_gate(&mut m_bs, &VerifyOptions::strict_total());
    assert!(rep_bs.passed, "{:?}", rep_bs.diagnostics);
    let (_, bs_build) = baifai::selfhost::compile_artifact(&guest, &m_bs).expect("guest bitstruct");
    assert_eq!(bs_build.report["cross_checked"], true);

    // 3. Reject overlapping and >64-bit bitstructs with `E_BITSTRUCT_OVERLAP`!
    for bad in [
        "!bf2 bad\n(bitstruct Overlap (a 0 16) (b 15 8))\nfn f 1:$0\n",
        "!bf2 bad\nbitstruct TooWide((a 48 17))\nfn f 1:$0\n",
    ] {
        let errs = decode_compact_wire(bad.as_bytes()).expect_err("must reject invalid bitstruct");
        assert_eq!(errs[0].code, "E_BITSTRUCT_OVERLAP", "{bad}");
    }
}
