#![forbid(unsafe_code)]

use baifai::bindgen::{generate_bindings, generate_bindings_with_page};
use baifai::compact::{count_wire_tokens, decode_compact_wire_with_imports};
use baifai::diagnostic::{Coord, Diagnostic, FailureWitness, OperandWitness};
use baifai::verify::{verify_total_proof_gate, VerifyOptions};
use baifai::vm::{run_tests, VmConfig};
use serde_json::json;
use std::collections::BTreeMap;

#[test]
fn bf2p_polish_schemas_total_proof_and_token_efficiency() {
    let bf2p_src = r#"!bf2p demo_polish
!tag Chips I
!rec Wallet(owner:I balance:Chips vip:B)
!tbl Bonus(tier:I -> mult:I flat:Chips) [
  1  2  100
  2  3  250
  _  1    0
]
!codec MiniPkt(id:u16 delta:i16 flags:u8)
!fsm StageState [Idle Live Encore] [
  (Idle 1 -> Live)
  (Live 2 -> Encore)
]

!fn apply_bonus(Wallet I)->Wallet
  %row = @Bonus.get $1
  %add_amt = sadd (smul %row.mult 50) %row.flat
  %nb = clamp (sadd $0.balance %add_amt) 0 1000000
  ret (upd Wallet $0 balance %nb vip (>= %nb 500))

!fn voice_match(I I)->I
  ret swar_dot4 $0 $1

!test all_features
  %w0 = (mk Wallet 7 200 false)
  %w1 = @apply_bonus %w0 2
  req == %w1.balance 600
  req %w1.vip
  %pkt = (mk MiniPkt 513 -42 9)
  %enc = @MiniPkt.enc %pkt
  req == (bytes_len %enc) 5
  req == (@MiniPkt.dec %enc) (some O<MiniPkt> %pkt)
  %st = @StageState.step (@StageState.Idle) 1
  req (.0 %st)
  req == (.1 %st) (@StageState.Live)
  %v1 = pack4 100 -50 20 10
  %v2 = pack4 10 20 30 40
  req == (@voice_match %v1 %v2) 1000
  %rep = bytes_rep 65 12 32
  req == (bytes_len %rep) 12
"#;

    let (mut module, _) =
        decode_compact_wire_with_imports(bf2p_src.as_bytes(), &[], &BTreeMap::new())
            .expect("bf2p decode");

    // 1. Every synthesized & Polish function must earn deductive `Proven` under strict-total gate!
    let gate = verify_total_proof_gate(&mut module, &VerifyOptions::strict_total());
    assert!(
        gate.passed && module.total_proven,
        "expected 100% total proven: {:?}",
        gate.diagnostics
    );

    // 2. All VM tests must pass!
    let reports = run_tests(&module, &VmConfig::pure_default());
    assert_eq!(reports.len(), 1);
    assert!(reports[0].passed(), "VM test failed: {:?}", reports[0]);

    // 3. 4-target bindgen must emit valid Wasm/JS, C11/PS5, Go, and WGSL artifacts!
    let targets = vec![
        "wasm".to_owned(),
        "c11".to_owned(),
        "go".to_owned(),
        "wgsl".to_owned(),
    ];
    let files = generate_bindings(&module, &targets).expect("bindgen");
    assert!(files.contains_key("ktr_guest.js"));
    assert!(files.contains_key("ktr_abi.h"));
    assert!(files.contains_key("ktr_guest.c"));
    assert!(files.contains_key("ktr_guest.go"));
    assert!(files.contains_key("ktr_shared.wgsl"));

    // 4. Verify `!bf2p` uses fewer tokens than equivalent disassembled `.bfc`!
    let disassembled_bfc = baifai::compact::module_to_compact_wire(&module);
    assert!(
        count_wire_tokens(bf2p_src) < count_wire_tokens(&disassembled_bfc),
        "bf2p should be strictly more token-compact than expanded S-expression .bfc"
    );
}

#[test]
fn bf2p_multiline_raw_strings_and_app4k_ps5_bindgen() {
    let incomplete = "!bf2p incomplete_demo\n!fn only()->I\n  ret 1\n";
    let (inc_mod, _) =
        decode_compact_wire_with_imports(incomplete.as_bytes(), &[], &BTreeMap::new())
            .expect("decode incomplete");
    let err = generate_bindings(&inc_mod, &["app4k".to_owned()]).expect_err("must enforce ABI");
    assert_eq!(err.code, "E_BINDGEN_APP4K_ABI");

    let src = r####"!bf2p shader_demo
!fn app_title()->S
  ret "Demo 4K"
!fn app_default_resolution()->(* I I)
  ret tup2 3840 2160
!fn app_ui_css()->S
  ret """
body { margin: 0; }
"""
!fn app_vertex_shader()->S
  ret """#version 300 es
void main() { gl_Position = vec4(0.0); }
"""
!fn app_fragment_shader()->S
  ret """#version 300 es
void main() {
  // "quoted" multi-line GLSL shader inside BAIFAI
}
"""
!fn app_key_scene_count()->I
  ret 1
!fn app_key_scene_preset(I)->(* S S I I I I I B I I)
  ret (tup "Scene" "Caption" 0 0 0 0 0 false 70 0)
!test ok
  req > (str_len (@app_fragment_shader)) 20
"####;
    let (mut module, _) =
        decode_compact_wire_with_imports(src.as_bytes(), &[], &BTreeMap::new()).expect("decode");
    let gate = verify_total_proof_gate(&mut module, &VerifyOptions::strict_total());
    assert!(gate.passed && module.total_proven);
    let reports = run_tests(&module, &VmConfig::pure_default());
    assert_eq!(reports.len(), 1);
    assert!(reports[0].passed());

    let files = generate_bindings(&module, &["c11".to_owned(), "app4k".to_owned()]).expect("gen");
    assert!(files.contains_key("ktr_ps5_pal.h"));
    let html = files.get("KillTheRoom4K.html").expect("app4k html");
    assert!(html.contains("<!doctype html>"));
    assert!(html.contains("const createBaifaiGuest"));

    let app4k = ["app4k".to_owned()];
    let page = "<p>before</p><script>/*{{BAIFAI_GUEST}}*/</script><p>after</p>";
    let files = generate_bindings_with_page(&module, &app4k, Some(page)).expect("own page");
    let html = &files["KillTheRoom4K.html"];
    assert!(html.starts_with("<p>before</p><script>") && html.ends_with("</script><p>after</p>"));
    assert!(html.contains("const createBaifaiGuest"));
    for bad in ["no slot", "/*{{BAIFAI_GUEST}}*/ /*{{BAIFAI_GUEST}}*/"] {
        let err = generate_bindings_with_page(&module, &app4k, Some(bad)).expect_err("slot");
        assert_eq!(err.code, "E_BINDGEN_PAGE_HOST");
    }
}

#[test]
fn bf2p_multi_declaration_error_recovery_and_ai_brief_witness_cap() {
    let broken = r#"!bf2p multi_err
!fn bad_one 1
  ret @nonexistent_callee_a $0

!fn good_mid 1
  ret sadd $0 1

!fn bad_two 1
  ret @nonexistent_callee_b $0
"#;
    let errs = decode_compact_wire_with_imports(broken.as_bytes(), &[], &BTreeMap::new())
        .expect_err("expected multi-fn errors");
    assert_eq!(
        errs.len(),
        2,
        "must recover at top-level !fn boundaries and report both errors in 1 pass"
    );

    // Verify `--ai-brief` caps megabyte witness payloads safely
    let huge_hex = "ff".repeat(50_000);
    let mut locals = BTreeMap::new();
    locals.insert("%0".to_owned(), json!(huge_hex));
    let bloated = Diagnostic::error("E_ASSERT", "assertion failed on world slab buffer")
        .at_coord(Coord::inst("body", 0, 4, "assert"))
        .with_witness(FailureWitness {
            entry_args: vec![json!(huge_hex)],
            operands: vec![
                OperandWitness {
                    reference: "%1".to_owned(),
                    ty: json!("i64"),
                    value: json!(0),
                },
                OperandWitness {
                    reference: "%2".to_owned(),
                    ty: json!("i64"),
                    value: json!(98),
                },
            ],
            frame_locals: locals,
            call_stack: vec![],
        });
    let compact = bloated.compact_for_ai();
    let serialized = serde_json::to_string(&compact).unwrap();
    assert!(
        serialized.len() < 320,
        "compact_for_ai must stay under 320 bytes (<40 tokens), got {} bytes: {serialized}",
        serialized.len()
    );
}

/// A false test behind `!use` or a header used to vanish, and the rest was reported as total-proven.
#[test]
fn nothing_behind_a_directive_is_left_out() {
    use baifai::compact::decode_compact_wire_with_imports_and_schemas;
    let build = |src: &str, mods: &BTreeMap<String, baifai::ir::Module>| {
        decode_compact_wire_with_imports_and_schemas(src.as_bytes(), &[], mods, &BTreeMap::new())
    };
    let lib = "!bf2 lib\nfn twice(I)->I:(sadd $0 $0)\nfn half(I)->I:(sdiv_or $0 2 0)\n";
    let (lib, _) = build(lib, &BTreeMap::new()).expect("the library");
    let mods = BTreeMap::from([("lib.bf".to_owned(), lib)]);
    for (src, word) in [
        (
            "!bf2 a\n!use \"lib.bf\" *\ntest t:(assert false)\n",
            "line 3: 'test'",
        ),
        (
            "!bf2 a\n!use \"lib.bf\" (@twice)\nfn f(I)->I:(nonsense $0)\n",
            "line 3: 'fn'",
        ),
        (
            "!bf2 a\nfn f(I)->I:(nonsense $0)\n!use \"lib.bf\" *\n",
            "line 2: 'fn'",
        ),
        (
            "!use \"lib.bf\" *\ntest t:(assert false)\n",
            "line 2: 'test'",
        ),
        (
            "!bf2p a\ntest t:(assert false)\n!use \"lib.bf\" *\n",
            "line 2: 'test'",
        ),
    ] {
        let errors = build(src, &mods).expect_err(src);
        assert!(
            errors.iter().any(|d| d.message.contains(word)),
            "{src}: {errors:?}"
        );
    }
    let good = "!bf2p a\n!use \"lib.bf\" (@twice)\n!fn four(I)->I\n  ret @twice @twice $0\n";
    let (good, _) = build(good, &mods).expect("declarations that start with '!'");
    assert!(good.aliases.contains_key("four") && good.aliases.contains_key("twice"));
}

#[test]
fn bf2p_type_directed_field_resolution_across_use_imports_and_nested_upd_fusion() {
    use baifai::compact::decode_compact_wire_with_imports_and_schemas;

    // Dependency module defines `VehicleState` with `.id`, `.x_fx12`, `.y_fx12`, `.z_fx12`, `.yaw_mrad`
    // at tuple indices `(1, 2, 3, 4, 5)` (after `veh_kind` at index 0).
    let dep_src = r#"!bf2p dep_vehicles
!rec VehicleState(veh_kind:I id:I x_fx12:I y_fx12:I z_fx12:I yaw_mrad:I)
!fn spawn_vehicle(I I)->VehicleState
  ret (mk VehicleState $0 $1 4096 0 8192 1571)
!fn advance_vehicle(VehicleState I)->VehicleState
  ret (upd $0 x_fx12 (sadd $0.x_fx12 $1) z_fx12 (sadd $0.z_fx12 $1))
"#;
    let (mut dep_mod, _) = decode_compact_wire_with_imports_and_schemas(
        dep_src.as_bytes(),
        &[],
        &BTreeMap::new(),
        &BTreeMap::new(),
    )
    .expect("compile dep_vehicles");
    assert!(verify_total_proof_gate(&mut dep_mod, &VerifyOptions::strict_total()).passed);

    let mut imported_mods = BTreeMap::new();
    imported_mods.insert("dep_vehicles.bf".to_owned(), dep_mod);
    let mut imported_schemas = BTreeMap::new();
    imported_schemas.insert("dep_vehicles.bf".to_owned(), dep_src.to_owned());

    // Importer module defines `PlayerTransform` sharing `.id`, `.x_fx12`, `.y_fx12`, `.z_fx12`, `.yaw_mrad`
    // at DIFFERENT tuple indices `(0, 1, 2, 3, 4)` plus nested `WorldPair(player:PlayerTransform car:VehicleState)`.
    let main_src = r#"!bf2p main_world
!use "dep_vehicles.bf" (@spawn_vehicle @advance_vehicle)
!rec PlayerTransform(id:I x_fx12:I y_fx12:I z_fx12:I yaw_mrad:I sprinting:B)
!rec WorldPair(player:PlayerTransform car:VehicleState)

!fn relative_z_gap(PlayerTransform VehicleState)->I
  ret ssub $1.z_fx12 $0.z_fx12

!fn sync_player_to_car(PlayerTransform VehicleState)->PlayerTransform
  ; Nested `upd` on the same `!rec` fuses into a single tuple construction (`<= 6` SSA ops)!
  ret (upd (upd $0 x_fx12 $1.x_fx12 z_fx12 $1.z_fx12) yaw_mrad $1.yaw_mrad)

!fn step_world_pair(WorldPair I)->WorldPair
  %c1 = @advance_vehicle $0.car $1
  %p1 = @sync_player_to_car $0.player %c1
  ret (upd $0 player %p1 car %c1)

!test shared_field_names_and_nested_lenses
  %car0 = @spawn_vehicle 2 99
  %ply0 = (mk PlayerTransform 7 1024 0 2048 0 true)
  req == %car0.id 99
  req == %ply0.id 7
  req == (@relative_z_gap %ply0 %car0) 6144
  req == (.z_fx12 (@advance_vehicle %car0 1000)) 9192
  %wp0 = (mk WorldPair %ply0 %car0)
  %wp1 = @step_world_pair %wp0 512
  req == %wp1.car.z_fx12 8704
  req == %wp1.player.z_fx12 8704
  req == %wp1.player.yaw_mrad 1571
  req == %wp1.player.id 7
"#;

    let (mut main_mod, _) = decode_compact_wire_with_imports_and_schemas(
        main_src.as_bytes(),
        &[],
        &imported_mods,
        &imported_schemas,
    )
    .expect("compile main_world with overlapping !rec field names");
    let gate = verify_total_proof_gate(&mut main_mod, &VerifyOptions::strict_total());
    assert!(
        gate.passed && main_mod.total_proven,
        "expected 100% total proven: {:?}",
        gate.diagnostics
    );

    // Check nested `upd` fusion in `sync_player_to_car`: only 1 `Tup` instruction and <= 8 total SSA ops!
    let sync_id = main_mod.aliases["sync_player_to_car"];
    let sync_insts = &main_mod.nodes[&sync_id].body.as_ref().unwrap().blocks[0].insts;
    let tup_count = sync_insts
        .iter()
        .filter(|i| matches!(i.op, baifai::ir::InstOp::Tup(_)))
        .count();
    assert_eq!(
        tup_count, 1,
        "nested upd must fuse into a single Tup repack"
    );
    assert!(
        sync_insts.len() <= 7,
        "expected <= 7 SSA ops in sync_player_to_car, got {}",
        sync_insts.len()
    );

    let reports = run_tests(&main_mod, &VmConfig::pure_default());
    assert_eq!(reports.len(), 1);
    assert!(reports[0].passed(), "{:?}", reports[0]);

    // Cross-check through rebuilt self-hosted guest compiler
    let guest_path =
        std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("target/baifai/rebuilt.bf");
    let guest = std::fs::read(guest_path).expect("rebuilt guest compiler");
    let (_, build) = baifai::selfhost::compile_artifact(&guest, &main_mod).expect("guest check");
    assert_eq!(build.report["cross_checked"], true);

    // Unknown field on inferred `!rec` MUST emit `E_TYPE_FIELD_UNKNOWN`!
    let bad_field_src = r#"!bf2p bad_field_mod
!use "dep_vehicles.bf" (@spawn_vehicle)
!rec PlayerTransform(id:I x_fx12:I z_fx12:I)
!fn bad_proj(VehicleState)->I
  ret $0.sprinting
"#;
    let errs = decode_compact_wire_with_imports_and_schemas(
        bad_field_src.as_bytes(),
        &[],
        &imported_mods,
        &imported_schemas,
    )
    .expect_err("must reject unknown field on VehicleState");
    assert_eq!(errs[0].code, "E_TYPE_FIELD_UNKNOWN");
}

#[test]
fn aot_guest_compiler_and_incremental_app_build_parity_and_tamper_detection() {
    use std::process::Command;
    use std::time::Instant;

    let manifest_dir = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let guest_path = manifest_dir.join("target/baifai/rebuilt.bf");
    let guest_bytes = std::fs::read(&guest_path).expect("rebuilt.bf must exist");
    let guest_sha = baifai::selfhost::sha256_hex(&guest_bytes);

    let tmp_dir = manifest_dir.join("target/test_aot_incremental");
    let _ = std::fs::remove_dir_all(&tmp_dir);
    std::fs::create_dir_all(&tmp_dir).unwrap();

    // 1. Test `emit_c11_aot_compiler` directly on a module with recursive `dec` + nested loops
    let compiler_mod = baifai::Compiler::without_cache()
        .compile_bytes(&guest_bytes, "rebuilt.bf")
        .module
        .expect("valid rebuilt.bf");
    let c_src = baifai::bindgen::emit_c11_aot_compiler(&compiler_mod, &guest_sha)
        .expect("emit_c11_aot_compiler");
    let aot_c = tmp_dir.join("aot_compiler.c");
    let aot_bin = tmp_dir.join("aot_compiler_bin");
    std::fs::write(&aot_c, c_src.as_bytes()).unwrap();

    let cc_ok = Command::new("cc")
        .args(["-std=c11", "-O1", "-w"])
        .arg(&aot_c)
        .arg("-o")
        .arg(&aot_bin)
        .status()
        .is_ok_and(|s| s.success());
    assert!(
        cc_ok,
        "cc must compile emit_c11_aot_compiler output cleanly"
    );

    let sha_out = Command::new(&aot_bin)
        .arg("--compiler-sha256")
        .output()
        .expect("run --compiler-sha256");
    assert!(sha_out.status.success());
    assert_eq!(String::from_utf8_lossy(&sha_out.stdout).trim(), guest_sha);

    let rec_src = r#"!bf2 rec_parity
fn sum_down (I) -> I
  dec (sel (> $0 0) $0 0)
  = (if (<= $0 0) 0 (sadd $0 (@self (- $0 1))))

fn grid_acc (I I) -> I =
  (fold (range 0 (clamp $0 0 8)) 0 @sadd_pair)

fn sadd_pair (I I) -> I = (sadd $0 $1)

test check_rec_and_fold =
  (let ((a (@sum_down 6))
        (b (@sum_down -3))
        (g (@grid_acc 5 0)))
    (assert (== a 21))
    (assert (== b 0))
    (assert (== g 10)))
"#;
    let lowered = baifai::compact::decode_compact_wire(rec_src.as_bytes()).expect("decode rec_src");
    let (_, vm_build) =
        baifai::selfhost::compile_artifact(&guest_bytes, &lowered).expect("VM guest compile");
    let wire_json =
        serde_json::to_vec(&baifai::source::module_to_source(&lowered).unwrap()).unwrap();
    let wire_file = tmp_dir.join("rec_wire.json");
    let aot_bf_file = tmp_dir.join("rec_aot.bf");
    std::fs::write(&wire_file, &wire_json).unwrap();
    let aot_status = Command::new(&aot_bin)
        .arg(&wire_file)
        .arg(&aot_bf_file)
        .status()
        .expect("invoke AOT guest compiler");
    assert!(aot_status.success());
    let aot_bytes = std::fs::read(&aot_bf_file).unwrap();
    assert_eq!(
        aot_bytes, vm_build.bytes,
        "AOT-lowered compiler.bf must emit 100% byte-identical .bf binary to interpreted VM guest"
    );

    // 2. Test `baifai app-build` content-addressed incremental caching + tamper invalidation
    let src_dir = tmp_dir.join("src_app");
    let out_dir = tmp_dir.join("out_app");
    std::fs::create_dir_all(&src_dir).unwrap();
    let dep_bfp = src_dir.join("dep_math.bfp");
    let root_bfp = src_dir.join("root_app.bfp");
    std::fs::write(
        &dep_bfp,
        r#"!bf2p dep_math
!rec Pair(a:I b:I)
!fn pair_sum(Pair)->I
  ret sadd $0.a $0.b
!fn app_title()->S
  ret "Incremental AOT Demo"
!fn app_default_resolution()->(* I I)
  ret tup2 3840 2160
!fn app_ui_css()->S
  ret "body{margin:0}"
!fn app_vertex_shader()->S
  ret "void main(){}"
!fn app_fragment_shader()->S
  ret "void main(){}"
!fn app_key_scene_count()->I
  ret 1
!fn app_key_scene_preset(I)->(* S S I I I I I B I I)
  ret (tup "S0" "C0" 0 0 0 0 0 false 70 0)
!test dep_math_ok
  req == (@pair_sum (mk Pair 12 30)) 42
"#,
    )
    .unwrap();
    let use_line = "!use \"dep_math.bf\" (@pair_sum @app_title @app_default_resolution @app_ui_css @app_vertex_shader @app_fragment_shader @app_key_scene_count @app_key_scene_preset)";
    std::fs::write(
        &root_bfp,
        format!(
            "!bf2p root_app\n{use_line}\n!fn app_eval(I I)->I\n  %p = (mk Pair $0 $1)\n  ret @pair_sum %p\n!test root_app_ok\n  req == (@app_eval 19 23) 42\n"
        ),
    )
    .unwrap();

    let baifai_bin = env!("CARGO_BIN_EXE_baifai");
    let run_app_build = || -> serde_json::Value {
        let out = Command::new(baifai_bin)
            .args([
                "app-build",
                root_bfp.to_str().unwrap(),
                out_dir.to_str().unwrap(),
                "--json",
            ])
            .env("BAIFAI_COMPILER", &guest_path)
            .output()
            .expect("invoke baifai app-build");
        assert!(
            out.status.success(),
            "app-build failed: {}",
            String::from_utf8_lossy(&out.stdout)
        );
        serde_json::from_slice(&out.stdout).expect("valid app-build JSON")
    };

    let rep1 = run_app_build();
    assert_eq!(rep1["modules"][0]["cached"], false);
    assert_eq!(rep1["modules"][1]["cached"], false);
    for module in rep1["modules"].as_array().unwrap() {
        assert_eq!(
            (&module["total_proven"], &module["total_claimed"]),
            (&true.into(), &false.into())
        );
    }
    let pid1 = rep1["program_id"].as_str().unwrap().to_owned();

    // Incremental leaf edit on `root_app.bfp`: `dep_math.bf` MUST hit cache and finish < 1.0 s!
    std::fs::write(
        &root_bfp,
        format!(
            "!bf2p root_app\n{use_line}\n!fn app_eval(I I)->I\n  %p = (mk Pair (sadd $0 1) $1)\n  ret @pair_sum %p\n!test root_app_ok\n  req == (@app_eval 18 23) 42\n"
        ),
    )
    .unwrap();
    let t0 = Instant::now();
    let rep2 = run_app_build();
    let elapsed_inc = t0.elapsed();
    assert_eq!(
        rep2["modules"][0]["cached"], true,
        "dep_math.bf must reuse verified cache"
    );
    assert_eq!(
        rep2["modules"][1]["cached"], false,
        "modified root_app.bf must rebuild"
    );
    // A reused file is not checked again, and the proof of its importer relies on it.
    for module in rep2["modules"].as_array().unwrap() {
        assert_eq!(
            (&module["total_proven"], &module["total_claimed"]),
            (&false.into(), &true.into())
        );
    }
    assert_ne!(rep2["program_id"].as_str().unwrap(), pid1);
    assert!(
        elapsed_inc.as_secs_f64() < 1.0,
        "incremental app-build took {:.3}s (expected < 1.0s)",
        elapsed_inc.as_secs_f64()
    );

    // Tamper with `dep_math.bf` on disk: next `app-build` MUST detect SHA-256 mismatch and rebuild!
    let dep_bf_path = out_dir.join("dep_math.bf");
    let orig_dep_bytes = std::fs::read(&dep_bf_path).unwrap();
    let mut tampered = orig_dep_bytes.clone();
    *tampered.last_mut().unwrap() ^= 0xff;
    std::fs::write(&dep_bf_path, &tampered).unwrap();

    let rep3 = run_app_build();
    assert_eq!(
        rep3["modules"][0]["cached"], false,
        "tampered dependency .bf must invalidate cache and rebuild via guest compiler"
    );
    assert_eq!(std::fs::read(&dep_bf_path).unwrap(), orig_dep_bytes);

    let _ = std::fs::remove_dir_all(&tmp_dir);
}
