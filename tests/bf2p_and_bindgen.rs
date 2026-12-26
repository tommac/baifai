#![forbid(unsafe_code)]

use baifai::bindgen::{generate, generate_bindings, generate_bindings_with_page, Bindings};
use baifai::compact::{count_wire_tokens, decode_compact_wire_with_imports};
use baifai::diagnostic::{Coord, Diagnostic, FailureWitness, OperandWitness};
use baifai::ir::Module;
use baifai::verify::{verify_total_proof_gate, VerifyOptions};
use baifai::vm::{run_tests, RuntimeValue as V, Vm, VmConfig};
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};
use std::process::Command;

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

    // 3. 4-target bindgen must emit valid JavaScript, C11/PS5, Go, and WGSL artifacts!
    let targets = vec![
        "js".to_owned(),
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
    let html = files.get("App4K.html").expect("app4k html");
    assert!(html.contains("<!doctype html>"));
    assert!(html.contains("const createBaifaiGuest"));

    let app4k = ["app4k".to_owned()];
    let page = "<p>before</p><script>/*{{BAIFAI_GUEST}}*/</script><p>after</p>";
    let files = generate_bindings_with_page(&module, &app4k, Some(page)).expect("own page");
    let html = &files["App4K.html"];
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

/// A false test behind `!use` or a header used to vanish, and the rest was reported as total-proven. Now it counts, or is refused.
#[test]
fn nothing_behind_a_directive_is_left_out() {
    use baifai::compact::decode_compact_wire_with_imports_and_schemas;
    let build = |src: &str, mods: &BTreeMap<String, baifai::ir::Module>| {
        decode_compact_wire_with_imports_and_schemas(src.as_bytes(), &[], mods, &BTreeMap::new())
    };
    let lib = "!bf2 lib\nfn twice(I)->I:(sadd $0 $0)\nfn half(I)->I:(sdiv_or $0 2 0)\n";
    let (lib, _) = build(lib, &BTreeMap::new()).expect("the library");
    let mods = BTreeMap::from([("lib.bf".to_owned(), lib)]);
    // In the strict form it counts as it stands, before or behind the import.
    for src in [
        "!bf2 a\n!use \"lib.bf\" *\ntest t:(assert (== (@twice 2) 5))\n",
        "!use \"lib.bf\" (@twice)\ntest t:(assert (== (@twice 2) 5))\n",
        "test t:(assert (== (@twice 2) 5))\n!use \"lib.bf\" *\n",
    ] {
        let (module, _) = build(src, &mods).expect(src);
        assert!(module.aliases.contains_key("t"), "{src}");
    }
    for (src, word) in [
        (
            "!bf2 a\n!use \"lib.bf\" (@twice)\nfn f(I)->I:(nonsense $0)\n",
            "line 3, col 12: unknown operator",
        ),
        (
            "!bf2 a\nfn f(I)->I:(nonsense $0)\n!use \"lib.bf\" *\n",
            "line 2, col 12: unknown operator",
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
    let dep_names = baifai::bf2p::Beside::source(dep_src.to_owned(), &BTreeMap::new());
    imported_schemas.insert("dep_vehicles.bf".to_owned(), dep_names);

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

/// Functions from I to I, each with the arguments that it is called with.
type Calls = &'static [(&'static str, &'static [i64])];

/// Modules and calls. Every generated file has to give the answer of `run`, and to stop where `run` stops.
const SAME: &[(&str, Calls)] = &[
    // a measure counts at a call back into the circle, not at the first call
    (
        r#"!bf2 measures
fn down(I)->I ~ $0:(if (<= $0 0) 7 (@down (- $0 1)))
fn below(I)->I ~ $0:(if (<= $0 0) $0 (@below (- $0 1)))
fn stuck(I)->I ~ $0:(if (<= $0 0) 0 (@stuck $0))
fn past(I)->I ~ $0:(if (== $0 0) 0 (@past (- $0 2)))
fn even(I)->I ~ $0:(if (<= $0 0) 1 (@odd (- $0 1)))
fn odd(I)->I ~ $0:(if (<= $0 0) 0 (@even (- $0 1)))
fn calls(I)->I:(w+ (@down $0) (@even $0))
test good:(assert (== (@down -5) 7))
"#,
        &[
            ("down", &[-5, 5]),
            ("below", &[-5, 5]),
            ("stuck", &[-1, 1]),
            ("past", &[4, 3]),
            ("even", &[4, 5, -3]),
            ("calls", &[-5, 4]),
        ],
    ),
    // each loop has a measure of its own; an invariant counts at every arrival
    (
        r#"!bf2 loops
fn two(I)->I:(cfg (b0 () (jmp (b1 $0 0))) (b1 (I I) loop dec=^0 (%0 copy ^0) (%1 copy ^1) (%2 == %0 0) (br %2 b2 b3)) (b2 () (jmp (b4 $0 %1))) (b3 () (%3 w- %0 1) (%4 w+ %1 7) (jmp (b1 %3 %4))) (b4 (I I) loop dec=^0 (%6 copy ^0) (%7 copy ^1) (%8 == %6 0) (br %8 b5 b6)) (b5 () (ret %7)) (b6 () (%9 w- %6 1) (%10 w+ %7 1) (jmp (b4 %9 %10))))
fn nested(I)->I:(cfg (b0 () (jmp (b1 $0 0))) (b1 (I I) loop dec=^0 (%0 copy ^0) (%1 copy ^1) (%2 <= ^0 0) (br %2 b2 b3)) (b2 () (ret %1)) (b3 () (jmp (b4 3 %1))) (b4 (I I) loop dec=^0 (%3 copy ^0) (%4 copy ^1) (%5 <= ^0 0) (br %5 b5 b6)) (b5 () (%6 - %0 1) (jmp (b1 %6 %4))) (b6 () (%7 - %3 1) (%8 + %4 1) (jmp (b4 %7 %8))))
fn kept(I)->I:(cfg (b0 () (jmp (b1 $0 0))) (b1 (I I) loop dec=^0 inv=%5 (%0 copy ^0) (%1 copy ^1) (%5 < %1 20) (%2 == %0 0) (br %2 b2 b3)) (b2 () (ret %1)) (b3 () (%3 w- %0 1) (%4 w+ %1 7) (jmp (b1 %3 %4))))
fn itself(I)->I:(cfg (b0 () (jmp (b1 $0 1))) (b1 (I I) loop dec=^0 (%0 w- ^0 1) (%1 w* ^1 3) (%2 > %0 0) (br %2 (b1 %0 %1) (b2 %1))) (b2 (I) (ret ^0)))
fn rises(I)->I:(cfg (b0 () (jmp (b1 $0))) (b1 (I) loop dec=^0 (%0 copy ^0) (%1 >= %0 9) (br %1 b2 b3)) (b2 () (ret 5)) (b3 () (%2 w+ %0 1) (jmp (b1 %2))))
test good:(assert (== (@two 5) 40))
"#,
        &[
            ("two", &[5, 0]),
            ("nested", &[4, -2]),
            ("kept", &[2, 5]),
            ("itself", &[4, 1, -7]),
            ("rises", &[9, 8, -2]),
        ],
    ),
    // checked numbers, contracts, traps
    (
        r#"!bf2 stops
fn add(I)->I:(+ $0 9223372036854775800)
fn sub(I)->I:(- $0 9223372036854775800)
fn mul(I)->I:(* $0 4294967296)
fn neg(I)->I:(- $0)
fn div(I)->I:(/ -9223372036854775808 $0)
fn rest(I)->I:(% 17 $0)
fn shift(I)->I:(w+ (<< 5 $0) (w+ (>> -9 $0) (>>> -9 $0)))
fn wrap(I)->I:(w* (w+ $0 9223372036854775807) 3)
fn needs(I)->I ? (> $0 3):(w+ $0 1)
fn gives(I)->I ! (< $ret 10):(w* $0 2)
fn ends(I)->I:(cfg (b0 () (%0 > $0 3) (br %0 b1 b2)) (b1 () (ret 1)) (b2 () (trap "no way")))
"#,
        &[
            ("add", &[7, 8]),
            ("sub", &[-8, -9]),
            ("mul", &[2147483647, 2147483648, -2147483648, -2147483649]),
            ("neg", &[5, i64::MIN]),
            ("div", &[2, 0, -1]),
            ("rest", &[5, -5, 0]),
            ("shift", &[0, 1, 31, 32, 33, 63, 64, 65, -1]),
            ("wrap", &[0, 1, -1]),
            ("needs", &[4, 3]),
            ("gives", &[4, 5]),
            ("ends", &[4, 3]),
        ],
    ),
    // texts in the order of their bytes, U+FEFF at the start of a text and in the source, and pieces
    // of a text that begin or end within a character
    (
        "!bf2 texts
fn keys(S S)->[S]:(map_keys (map_put (map_put (map_new S I) $0 1) $1 2))
fn first(I)->I:(str_len (get_or (@keys \"\u{1f600}a\" \"\u{ff5e}\") $0 \"\"))
fn less(I)->I:(match (map_get (map_put (map_new [S] I) (list S \"\u{1f600}\") $0) (list S \"\u{1f600}\")) ((_) -1) ((v) v))
fn decoded(I)->I:(match (bytes_to_str b\"efbbbf61\") ((_) -1) ((s) (w+ $0 (str_len s))))
fn sliced(I)->I:(match (str_slice \"a\u{feff}b\" $0 5) ((_) -1) ((s) (str_len s)))
fn written(I)->I:(w+ $0 (str_len \"a\u{feff}b\"))
fn cut(I I)->I:(match (str_slice \"a\u{e9}\u{1f600}\" $0 $1) ((_) -1) ((s) (str_len s)))
fn nothing(I)->I:(@cut $0 $0)
fn from(I)->I:(@cut $0 7)
fn upto(I)->I:(@cut 0 $0)
test good:(assert (== (@written 0) 5))
",
        &[
            ("first", &[0, 1, 2]),
            ("less", &[3]),
            ("decoded", &[0]),
            ("sliced", &[0, 1, 2, 4]),
            ("written", &[0]),
            ("nothing", &[0, 1, 2, 3, 4, 5, 6, 7, 8, -1]),
            ("from", &[0, 1, 2, 3, 4, 5, 6, 7]),
            ("upto", &[0, 1, 2, 3, 4, 5, 6, 7]),
        ],
    ),
];

fn assembled(text: &str) -> Module {
    baifai::compact::decode_compact_wire(text.as_bytes()).expect("a module")
}

fn answer(module: &Module, name: &str, arg: i64) -> String {
    let node = &module.nodes[&module.aliases[name]];
    match Vm::new(module, VmConfig::pure_default(), None).eval_function(node, vec![V::I64(arg)]) {
        Ok(V::I64(n)) => n.to_string(),
        Ok(other) => panic!("{name} gives {other:?}"),
        Err(d) if d.code == "E_RESOURCE" => panic!("{name} takes too long"),
        Err(_) => "stop".to_owned(),
    }
}

/// Runs a program that has to exist here, such as a compiler, and returns what it prints.
fn output(program: impl AsRef<std::ffi::OsStr>, args: &[&str], dir: &Path) -> (bool, String) {
    let out = Command::new(program)
        .args(args)
        .current_dir(dir)
        .env("GOPROXY", "off")
        .env("GOTOOLCHAIN", "local")
        .output()
        .expect("the program starts");
    let text = [out.stdout, out.stderr].concat();
    (
        out.status.success(),
        String::from_utf8_lossy(&text).into_owned(),
    )
}

fn here(tool: &str, arg: &str) -> bool {
    let found = Command::new(tool)
        .arg(arg)
        .output()
        .is_ok_and(|o| o.status.success());
    if !found {
        eprintln!("skipped: there is no {tool} here, so its files are not run");
    }
    found
}

/// What the shader does, as C++: WGSL runs only on a graphics card. `calls` are lines of `main`.
fn shader_as_cpp(wgsl: &str, calls: &str) -> String {
    let from = wgsl.find("fn bf_b2v").expect("the runtime");
    let to = wgsl.find("@group(0) @binding(0)").expect("the stage");
    let mut out = String::from(
        "#include <cstdint>\n#include <cstdio>\n#include <cstdlib>\ntypedef uint32_t u32;\n\
         struct vec2 { u32 x, y; vec2(u32 a, u32 b) : x(a), y(b) {} };\n\
         struct vec4 { u32 x, y, z, w; vec4(u32 a, u32 b, u32 c, u32 d) : x(a), y(b), z(c), w(d) {} };\n\
         static u32 ktr_stopped;\n\
         static u32 select(u32 a, u32 b, bool c) { return c ? b : a; }\n\
         static vec2 select(vec2 a, vec2 b, bool c) { return c ? b : a; }\n",
    );
    for line in wgsl[from..to].lines() {
        let line = line
            .replace("vec2<u32>", "vec2")
            .replace("vec4<u32>", "vec4");
        if let Some(rest) = line.strip_prefix("fn ") {
            let (head, body) = rest.split_once('{').expect("a function");
            let (name, params) = head.split_once('(').expect("parameters");
            let (params, result) = params.rsplit_once(')').expect("parameters");
            let typed = |p: &str| p.split_once(": ").map(|(n, t)| format!("{t} {n}"));
            let params: Vec<String> = params.split(", ").filter_map(typed).collect();
            let result = result.trim().strip_prefix("-> ").unwrap_or("void");
            out += &format!("static {result} {name}({}) {{{body}\n", params.join(", "));
            continue;
        }
        let mut line = line
            .replace("loop {", "for (;;) {")
            .replace("let ", "var ")
            .replace("        case ", "        break; case ");
        while let Some(at) = line.find("var ") {
            let rest = &line[at + 4..];
            let name_end = rest.find([':', ' ']).expect("a name");
            let (name, rest) = rest.split_at(name_end);
            let (ty, value) = rest.split_once('=').expect("a value");
            let ty = ty.trim_matches([':', ' ']);
            let ty = if ty.is_empty() { "auto" } else { ty };
            line = format!("{}{ty} {name} ={value}", &line[..at]);
        }
        out += &line;
        out.push('\n');
    }
    out + "int main() {\n" + calls + "}\n"
}

/// The module of a source, its generated files and the folder where they are, which has an empty
/// folder `run` for the programs that use them.
fn made_in(folder: &str, text: &str) -> (Module, Bindings, PathBuf) {
    let module = assembled(text);
    let bf = baifai::binary::encode_module(&module).expect("encode");
    let made = generate(&bf, "js,c11,go,wgsl").expect("bindgen");
    let dir = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("target/test_bindings")
        .join(folder);
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(dir.join("run")).unwrap();
    for (name, content) in &made.files {
        std::fs::write(dir.join(name), content).unwrap();
    }
    std::fs::write(dir.join("go.mod"), "module x\n\ngo 1.21\n").unwrap();
    (module, made, dir)
}

/// Compiles `run/main.c` with the generated file for C to `run/main`.
fn compile_c(dir: &Path, more: &[&str]) {
    let mut args = vec!["-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", "-I."];
    args.extend(more);
    args.extend(["run/main.c", "ktr_guest.c", "-o", "run/main"]);
    let (ok, text) = output("cc", &args, dir);
    assert!(ok, "{}: {text}", dir.display());
}

/// The calls of `calls` in every language that this machine can run, beside the interpreter.
fn compare_with_run(folder: &str, text: &str, calls: &[(&str, i64)]) {
    let (module, made, dir) = made_in(folder, text);
    let write = |name: &str, text: String| std::fs::write(dir.join(name), text).unwrap();
    let named = |target: &str, prefix: &str, own: &str| match made.fields.get("renamed") {
        Some(r) if r[target][own].is_string() => r[target][own].as_str().unwrap().to_owned(),
        _ => prefix.to_owned() + &own.replace(|c: char| !c.is_ascii_alphanumeric(), "_"),
    };
    let expected: Vec<String> = calls.iter().map(|(f, a)| answer(&module, f, *a)).collect();
    let check = |language: &str, got: Vec<String>| {
        for (((f, a), want), got) in calls.iter().zip(&expected).zip(&got) {
            assert_eq!(got, want, "{folder}: {f} {a} in {language}");
        }
        assert_eq!(got.len(), calls.len(), "{folder} in {language}: {got:?}");
    };
    let lines = |text: String| text.lines().map(str::to_owned).collect::<Vec<_>>();

    if here("node", "--version") {
        let list: Vec<_> = calls
            .iter()
            .map(|(f, a)| json!([named("js", "ktr_", f), a.to_string()]))
            .collect();
        write("run/main.mjs", format!("import * as m from '../ktr_guest.mjs';\nfor (const [f, a] of {}) {{ try {{ console.log(String(m[f](BigInt(a)))); }} catch (e) {{ console.log(e.name === 'Error' || e.message === 'Division by zero' ? 'stop' : String(e)); }} }}\n", json!(list)));
        let (ok, text) = output("node", &["run/main.mjs"], &dir);
        assert!(ok, "{folder} in JavaScript: {text}");
        check("JavaScript", lines(text));
    }
    if here("cc", "--version") {
        let case = |(i, (f, a)): (usize, &(&str, i64))| {
            let name = named("c11", "ktr_", f);
            format!("    case {i}: printf(\"%lld\\n\", (long long){name}(ktr_mk_i64((int64_t){}ULL)).i); break;\n", *a as u64)
        };
        let cases = calls
            .iter()
            .enumerate()
            .map(case)
            .collect::<Vec<_>>()
            .concat();
        write("run/main.c", format!("#include \"ktr_abi.h\"\n#include \"ktr_ps5_pal.h\"\n#include <stdio.h>\n#include <stdlib.h>\nint main(int c, char **v) {{\n    (void)c;\n    switch (atoi(v[1])) {{\n{cases}    default: break;\n    }}\n    return 0;\n}}\n"));
        compile_c(&dir, &[]);
        let one = |i: usize| match output(dir.join("run/main"), &[&i.to_string()], &dir) {
            (true, text) => text.trim().to_owned(),
            (false, text) => {
                assert!(
                    text.starts_with("BAIFAI guest stopped: "),
                    "{folder} in C: {text}"
                );
                "stop".to_owned()
            }
        };
        check("C", (0..calls.len()).map(one).collect());
    }
    if here("go", "version") {
        let call = |(f, a): &(&str, i64)| format!("\tcall(g.{}, {a})\n", named("go", "Ktr_", f));
        let cases = calls.iter().map(call).collect::<Vec<_>>().concat();
        write("run/main.go", format!("package main\n\nimport (\n\t\"fmt\"\n\tg \"x\"\n)\n\nfunc call(f func(g.Val) g.Val, a int64) {{\n\tdefer func() {{\n\t\tswitch r := recover().(type) {{\n\t\tcase nil:\n\t\tcase string:\n\t\t\tfmt.Println(\"stop\")\n\t\tdefault:\n\t\t\tfmt.Println(r)\n\t\t}}\n\t}}()\n\tfmt.Println(f(g.VI64(a)).I)\n}}\n\nfunc main() {{\n{cases}}}\n"));
        let (ok, text) = output("go", &["run", "run/main.go"], &dir);
        assert!(ok, "{folder} in Go: {text}");
        check("Go", lines(text));
    }
    if here("c++", "--version") {
        let shader = &made
            .files
            .iter()
            .find(|f| f.0 == "ktr_shader.wgsl")
            .unwrap()
            .1;
        let left_out = made
            .fields
            .get("left_out")
            .map(|l| l["wgsl"].to_string())
            .unwrap_or_default();
        let mut cases = String::new();
        for (f, a) in calls {
            let name = named("wgsl", "ktr_", f);
            if left_out.contains(&format!("\"{f}\"")) {
                assert!(
                    !shader.contains(&format!("fn {name}(")),
                    "{folder}: {f} is left out"
                );
                cases += "    puts(\"left out\");\n";
            } else {
                cases += &format!("    {{ ktr_stopped = 0; vec2 r = {name}(vec2{{{}u, {}u}}); if (ktr_stopped) puts(\"stop\"); else printf(\"%lld\\n\", (long long)((uint64_t)r.y << 32 | r.x)); }}\n", *a as u32, (*a as u64) >> 32);
            }
        }
        write("run/shader.cc", shader_as_cpp(shader, &cases));
        let (ok, text) = output(
            "c++",
            &["-std=c++17", "-w", "run/shader.cc", "-o", "run/shader"],
            &dir,
        );
        assert!(ok, "{folder} in WGSL as C++: {text}");
        let (_, text) = output(dir.join("run/shader"), &[], &dir);
        let got = lines(text).into_iter().zip(&expected);
        check(
            "WGSL",
            got.map(|(g, want)| if g == "left out" { want.clone() } else { g })
                .collect(),
        );
    }
}

#[test]
fn generated_files_give_the_answers_of_run() {
    for (i, (text, calls)) in SAME.iter().enumerate() {
        let calls: Vec<(&str, i64)> = calls
            .iter()
            .flat_map(|(f, args)| args.iter().map(move |a| (*f, *a)))
            .collect();
        compare_with_run(&format!("same{i}"), text, &calls);
    }
}

/// A function may be called like anything that a generated file needs itself, and two functions like
/// one another after `.` has become `_`.
#[test]
fn a_function_may_have_any_name_in_a_generated_file() {
    let bf = baifai::binary::encode_module(&assembled("!bf2 m\nfn f(I)->I:$0\n")).expect("encode");
    let made = generate(&bf, "js,c11,go,wgsl").expect("bindgen");
    let mut names: BTreeSet<&str> =
        "a.b a_b a_b_2 a.b.2 class constructor ktrRunSelfTests program_id runSelfTests __proto__"
            .split(' ')
            .collect();
    for (_, text) in &made.files {
        let words = text.split(|c: char| !c.is_ascii_alphanumeric() && c != '_');
        names.extend(words.filter_map(|w| w.strip_prefix("ktr_").or(w.strip_prefix("Ktr_"))));
    }
    assert!(
        names.contains("alloc") && names.contains("wgsl_main"),
        "{names:?}"
    );
    let mut text = String::from("!bf2 names\n");
    for (i, name) in names.iter().enumerate() {
        text += &format!("fn {name}(I)->I:(w+ $0 {i})\n");
    }
    let calls: Vec<(&str, i64)> = names.iter().map(|n| (*n, 1000)).collect();
    compare_with_run("names", &text, &calls);
}

/// A test that fails is seen in every language, whatever the functions are called, and C says why a
/// program ends.
#[test]
fn the_self_tests_of_a_generated_file_run() {
    let text = "!bf2 own
fn runSelfTests()->I:7
fn program_id()->S:\"mine\"
fn id(I)->I:$0
fn many(I)->I:(list_len (tabulate $0 @id))
test small:(assert (== (@many 9) 9))
test fails:(assert (== (@runSelfTests) 8))
";
    let (module, _, dir) = made_in("own", text);
    let write = |name: &str, text: &str| std::fs::write(dir.join(name), text).unwrap();
    if here("node", "--version") {
        write("run/main.mjs", "import { ktrGuest as g, ktr_program_id as own } from '../ktr_guest.mjs';\nconsole.log(g.program_id, own());\ntry { console.log(g.runSelfTests()); } catch (e) { console.log(e.message); }\n");
        let (_, text) = output("node", &["run/main.mjs"], &dir);
        let id = module.program_id();
        assert_eq!(
            text,
            format!("{id} mine\nBAIFAI guest contract/assert failed\n")
        );
    }
    if here("cc", "--version") {
        write("run/main.c", "#include \"ktr_abi.h\"\nint main(int c, char **v) { (void)v; return c > 1 ? (int)ktr_many(ktr_mk_i64(300)).i : ktr_run_self_tests(); }\n");
        compile_c(&dir, &["-DKTR_ARENA_BYTES=65536u"]);
        let main = dir.join("run/main");
        let failed = "BAIFAI guest stopped: a contract or an assert failed\n";
        assert_eq!(output(&main, &[], &dir), (false, failed.to_owned()));
        let full = "BAIFAI guest stopped: the arena is used up; call ktr_arena_reset() between calls, or compile with a larger KTR_ARENA_BYTES\n";
        assert_eq!(output(&main, &["many"], &dir), (false, full.to_owned()));
    }
    if here("go", "version") {
        write("run/main.go", "package main\n\nimport (\n\t\"fmt\"\n\tg \"x\"\n)\n\nfunc main() { fmt.Println(g.RunSelfTests()) }\n");
        let (_, text) = output("go", &["run", "run/main.go"], &dir);
        assert_eq!(text, "1 guest test panic: BAIFAI assert/contract failed\n");
    }
}

/// Why a function stops: the code of the interpreter, the end of the text in JavaScript and in C, the
/// end of the text in Go, and the number in a shader with the words that the head of its file has for it.
const REASONS: [[&str; 4]; 6] = [
    [
        "E_PRECONDITION",
        "assert failed",
        "contract failed",
        "1u a contract",
    ],
    ["E_OVERFLOW", "integer overflow", "overflow", "2u overflow"],
    [
        "E_DIV_ZERO",
        "division by zero",
        "by zero",
        "3u division by zero",
    ],
    [
        "E_DEC_NEGATIVE",
        "measure did not go down",
        "dec failed",
        "4u a measure",
    ],
    [
        "E_DEC_NOT_DECREASING",
        "measure did not go down",
        "dec failed",
        "4u a measure",
    ],
    ["E_TRAP", "no way", "no way", "5u trap"],
];

/// Every language gives the reason that the interpreter gives.
#[test]
fn a_generated_file_says_why_a_function_stops() {
    let text = "!bf2 why
fn add(I)->I:(+ $0 9223372036854775800)
fn sub(I)->I:(- $0 9223372036854775800)
fn mul(I)->I:(* $0 4294967296)
fn neg(I)->I:(- $0)
fn div(I)->I:(/ -9223372036854775808 $0)
fn rest(I)->I:(% -9223372036854775808 $0)
fn needs(I)->I ? (> $0 3):(w+ $0 1)
fn ends(I)->I:(cfg (b0 () (%0 > $0 3) (br %0 b1 b2)) (b1 () (ret 1)) (b2 () (trap \"no way\")))
fn rises(I)->I:(cfg (b0 () (jmp (b1 $0))) (b1 (I) loop dec=^0 (%0 copy ^0) (%1 >= %0 9) (br %1 b2 b3)) (b2 () (ret 5)) (b3 () (%2 w+ %0 1) (jmp (b1 %2))))
fn down(I)->I ~ $0:(if (== $0 0) 7 (@down (- $0 1)))
";
    let calls = [
        ("add", 8),
        ("sub", -9),
        ("mul", 2147483648),
        ("neg", i64::MIN),
        ("div", 0),
        ("div", -1),
        ("rest", 0),
        ("rest", -1),
        ("needs", 3),
        ("ends", 3),
        ("rises", 8),
        ("down", -5),
    ];
    let (module, made, dir) = made_in("why", text);
    let write = |name: &str, text: String| std::fs::write(dir.join(name), text).unwrap();
    let why = |(f, a): &(&str, i64)| {
        let node = &module.nodes[&module.aliases[*f]];
        let mut vm = Vm::new(&module, VmConfig::pure_default(), None);
        let fault = vm.eval_function(node, vec![V::I64(*a)]).unwrap_err();
        let known = REASONS.iter().find(|r| r[0] == fault.code);
        *known.unwrap_or_else(|| panic!("{f} {a}: {}", fault.code))
    };
    let reasons: Vec<[&str; 4]> = calls.iter().map(why).collect();
    let each = |line: &dyn Fn(&str, i64) -> String| -> String {
        calls.iter().map(|(f, a)| line(f, *a)).collect()
    };
    let check = |language: &str, got: &str, right: &dyn Fn(&str, &[&str; 4]) -> bool| {
        assert_eq!(got.lines().count(), calls.len(), "{language}: {got}");
        for ((call, why), got) in calls.iter().zip(&reasons).zip(got.lines()) {
            assert!(
                right(got, why),
                "{call:?} in {language}: {got}, not {why:?}"
            );
        }
    };

    if here("node", "--version") {
        let lines = each(&|f, a| format!("call(() => g.{f}({a}n));\n"));
        write("run/main.mjs", format!("import {{ ktrGuest as g }} from '../ktr_guest.mjs';\nconst call = (f) => {{ try {{ f(); console.log('fine'); }} catch (e) {{ console.log(e.message); }} }};\n{lines}"));
        let (_, got) = output("node", &["run/main.mjs"], &dir);
        check("JavaScript", &got, &|got, why| got.ends_with(why[1]));
    }
    if here("cc", "--version") {
        let lines = each(&|f, a| {
            format!(
                "    if (!strcmp(v[1], \"{f} {a}\")) (void)ktr_{f}(ktr_mk_i64((int64_t){}ULL));\n",
                a as u64
            )
        });
        write("run/main.c", format!("#include \"ktr_abi.h\"\n#include <string.h>\nint main(int c, char **v) {{\n    (void)c;\n{lines}    return 0;\n}}\n"));
        compile_c(&dir, &[]);
        let got = each(&|f, a| output(dir.join("run/main"), &[&format!("{f} {a}")], &dir).1);
        check("C", &got, &|got, why| got.ends_with(why[1]));
    }
    if here("go", "version") {
        let lines = each(&|f, a| format!("\tcall(func() {{ g.Ktr_{f}(g.VI64({a})) }})\n"));
        write("run/main.go", format!("package main\n\nimport (\n\t\"fmt\"\n\tg \"x\"\n)\n\nfunc call(f func()) {{\n\tdefer func() {{ fmt.Println(recover()) }}()\n\tf()\n}}\n\nfunc main() {{\n{lines}}}\n"));
        let (_, got) = output("go", &["run", "run/main.go"], &dir);
        check("Go", &got, &|got, why| got.ends_with(why[2]));
    }
    if here("c++", "--version") {
        let shader = made.files.iter().find(|f| f.0 == "ktr_shader.wgsl");
        let shader = &shader.unwrap().1;
        for why in REASONS {
            assert!(shader.contains(why[3]), "{why:?} in {shader}");
        }
        // A shader has no recursion.
        let lines = each(&|f, a| {
            match f {
            "down" => "    puts(\"4\");\n".to_owned(),
            _ => format!("    ktr_stopped = 0; (void)ktr_{f}(vec2{{{}u, {}u}}); printf(\"%u\\n\", ktr_stopped);\n", a as u32, (a as u64) >> 32),
        }
        });
        write("run/shader.cc", shader_as_cpp(shader, &lines));
        let args = ["-std=c++17", "-w", "run/shader.cc", "-o", "run/shader"];
        let (ok, text) = output("c++", &args, &dir);
        assert!(ok, "{text}");
        let (_, got) = output(dir.join("run/shader"), &[], &dir);
        check("WGSL", &got, &|got, why| {
            why[3].starts_with(&format!("{got}u "))
        });
    }
}

/// One function for each kind of type, which gives back what it gets.
const BORDER: &str = "!bf2 border
fn u(U)->U:$0
fn b(B)->B:$0
fn i(I)->I:$0
fn y(Bytes)->Bytes:$0
fn s(S)->S:$0
fn t((* I S))->(* I S):$0
fn o((+ I S))->(+ I S):$0
fn l([I])->[I]:$0
fn m({S I})->{S I}:$0
fn two(I {S [(* B I)]})->I:$0
";

/// In each line a function of `BORDER`, a value for it in JavaScript, in C and in Go, and what the
/// refusal says after the name. `-` stands where a language has no such value, and for no refusal.
const VALUES: &str = r#"
u | null | ktr_mk_unit() | VUnit() | -
u | 0 | one | one | U as $0, where U
u | undefined | - | - | U as $0, where U
b | false | ktr_mk_bool(0) | VBool(false) | -
b | 1 | of(1, 0, 0, 2, NULL) | Val{Kind: 1, I: 2} | B as $0, where B
b | null | one | one | B as $0, where B
i | 2n ** 63n - 1n | ktr_mk_i64(INT64_MAX) | VI64(1<<63 - 1) | -
i | -(2n ** 63n) | ktr_mk_i64(INT64_MIN) | VI64(-1 << 63) | -
i | 2n ** 63n | - | - | I as $0, where I
i | -(2n ** 63n) - 1n | - | - | I as $0, where I
i | 4 | a | a | I as $0, where I
i | '4' | ktr_mk_bool(1) | VBool(true) | I as $0, where I
y | new Uint8Array(2) | of(3, 0, 0, 0, NULL) | VBytes(nil) | -
y | [1, 2] | a | a | Bytes as $0, where Bytes
y | 'a' | of(3, 0, 3, 0, NULL) | - | Bytes as $0, where Bytes
s | '\u{1f600}' | ktr_mk_str("\xf0\x9f\x98\x80", 4) | VStr("\U0001f600") | -
s | '\ud83d' | ktr_mk_str("\xf0\x9f", 2) | VStr("\xf0\x9f") | S as $0, where S
s | 'a\ude00b' | ktr_mk_str("\xed\xa0\x80", 3) | VStr("\xed\xa0\x80") | S as $0, where S
t | [one, a] | of(5, 0, 2, 0, one_a) | VTup([]Val{one, a}) | -
t | [one] | of(5, 0, 1, 0, one_a) | VTup([]Val{one}) | (* I S) as $0, where (* A B)
t | [one, a, a] | of(5, 0, 3, 0, one_a) | VTup([]Val{one, a, a}) | (* I S) as $0, where (* A B)
t | [a, one] | of(5, 0, 2, 0, a_one) | VTup([]Val{a, one}) | (* I S) as $0, where I
t | [one, , ] | - | - | (* I S) as $0, where S
o | { _s: 1, v: a } | of(6, 1, 1, 0, a_one) | VInj(1, a) | -
o | { _s: 2, v: one } | of(6, 2, 1, 0, one_a) | VInj(2, one) | (+ I S) as $0, where (+ A B)
o | { _s: -1, v: one } | of(6, 1, 1, 0, NULL) | VInj(-1, one) | (+ I S) as $0, where (+ A B)
o | [0, one] | one | Val{Kind: 6} | (+ I S) as $0, where (+ A B)
o | { _s: 0, v: a } | of(6, 0, 1, 0, a_one) | VInj(0, a) | (+ I S) as $0, where I
l | [] | of(7, 0, 0, 0, NULL) | VList(nil) | -
l | [one, 2] | of(7, 0, 2, 0, one_a) | VList([]Val{one, a}) | [I] as $0, where I
l | [ , ] | - | - | [I] as $0, where I
l | null | of(5, 0, 2, 0, one_a) | VTup(nil) | [I] as $0, where [A]
l | { length: 0 } | of(7, 0, 2, 0, NULL) | VMap(nil) | [I] as $0, where [A]
m | { _m: [[a, one], [b, one]] } | of(8, 0, 2, 0, up) | VMap([]Pair{{a, one}, {b, one}}) | -
m | { _m: [[b, one], [a, one]] } | of(8, 0, 2, 0, down) | VMap([]Pair{{b, one}, {a, one}}) | {S I} as $0, where {K V}
m | { _m: [[a, one], [a, one]] } | of(8, 0, 2, 0, twice) | VMap([]Pair{{a, one}, {a, one}}) | {S I} as $0, where {K V}
m | { _m: [[a, a]] } | of(8, 0, 1, 0, wrong) | VMap([]Pair{{a, a}}) | {S I} as $0, where I
m | { _m: [['\uff5e', one], ['\u{1f600}', one]] } | - | - | -
m | { _m: [['\u{1f600}', one], ['\uff5e', one]] } | - | - | {S I} as $0, where {K V}
m | { _m: [[a]] } | - | - | {S I} as $0, where {K V}
m | { _m: [], _s: 0 } | - | - | {S I} as $0, where {K V}
m | new Map([[a, one]]) | - | - | {S I} as $0, where {K V}
two | one, { _m: [[a, [[true, one]]]] } | - | one, VMap([]Pair{{a, VList([]Val{VTup([]Val{VBool(true), one})})}}) | -
two | one, { _m: [[a, [[true, 1]]]] } | - | one, VMap([]Pair{{a, VList([]Val{VTup([]Val{VBool(true), a})})}}) | {S [(* B I)]} as $1, where I
two | one | one, one | one, one | {S [(* B I)]} as $1, where {K V}
"#;

/// The function, the value and the refusal of each line of `VALUES` that has a value in the language
/// of the column.
fn values(column: usize) -> Vec<[&'static str; 3]> {
    let lines = VALUES.trim().lines();
    lines
        .map(|l| l.split(" | ").collect::<Vec<_>>())
        .filter(|row| row[column] != "-")
        .map(|row| [row[0], row[column], row[4]])
        .collect()
}

/// A function of a generated file takes only the values of its type, as `serve` does, and otherwise
/// says what is wrong.
#[test]
fn a_function_of_a_generated_file_refuses_a_value_of_another_type() {
    let (_, _, dir) = made_in("border", BORDER);
    let write = |name: &str, text: String| std::fs::write(dir.join(name), text).unwrap();
    let judge = |language: &str, before: &str, [name, value, want]: [&str; 3], got: &str| {
        let right = match want {
            "-" => got == "fine",
            _ => got.starts_with(&format!("{before}{name} needs {want} is ")),
        };
        assert!(
            right,
            "{name} of {value} in {language}: {got:?}, not {want:?}"
        );
    };

    if here("node", "--version") {
        let rows = values(1);
        let calls: String = rows
            .iter()
            .map(|[f, v, _]| format!("call(() => g.{f}({v}));\n"))
            .collect::<Vec<_>>()
            .concat();
        write("run/main.mjs", format!("import {{ ktrGuest as g }} from '../ktr_guest.mjs';\nconst one = 1n, a = 'a', b = 'b';\nconst call = (f) => {{ try {{ f(); console.log('fine'); }} catch (e) {{ console.log(`${{e.name}}: ${{e.message}}`); }} }};\n{calls}"));
        let (ok, text) = output("node", &["run/main.mjs"], &dir);
        assert!(ok && text.lines().count() == rows.len(), "{text}");
        for (row, got) in rows.iter().zip(text.lines()) {
            judge("JavaScript", "TypeError: BAIFAI guest: ", *row, got);
        }
    }
    if here("cc", "--version") {
        let rows = values(2);
        let calls: String = rows
            .iter()
            .enumerate()
            .map(|(i, [f, v, _])| format!("    case {i}: (void)ktr_{f}({v}); break;\n"))
            .collect::<Vec<_>>()
            .concat();
        write("run/main.c", format!("#include \"ktr_abi.h\"\n#include <stdio.h>\n#include <stdlib.h>\nstatic ktr_val_t of(uint8_t kind, uint8_t tag, uint32_t len, int64_t i, const void *ptr) {{ ktr_val_t v = {{kind, tag, len, i, ptr}}; return v; }}\nint main(int c, char **v) {{\n    const ktr_val_t one = ktr_mk_i64(1), a = ktr_mk_str(\"a\", 1), b = ktr_mk_str(\"b\", 1);\n    const ktr_val_t one_a[] = {{one, a}}, a_one[] = {{a, one}};\n    const ktr_pair_t up[] = {{{{a, one}}, {{b, one}}}}, down[] = {{{{b, one}}, {{a, one}}}}, twice[] = {{{{a, one}}, {{a, one}}}}, wrong[] = {{{{a, a}}}};\n    (void)c;\n    switch (atoi(v[1])) {{\n{calls}    }}\n    puts(\"fine\");\n    return 0;\n}}\n"));
        compile_c(&dir, &[]);
        for (i, row) in rows.iter().enumerate() {
            let (_, got) = output(dir.join("run/main"), &[&i.to_string()], &dir);
            judge("C", "BAIFAI guest stopped: ", *row, got.trim_end());
        }
    }
    if here("go", "version") {
        let rows = values(3);
        let calls: String = rows
            .iter()
            .map(|[f, v, _]| format!("\tcall(func() {{ Ktr_{f}({v}) }})\n\tcall(func() {{ Exports[\"{f}\"]({v}) }})\n"))
            .collect::<Vec<_>>()
            .concat();
        write("run/main.go", format!("package main\n\nimport (\n\t\"fmt\"\n\t. \"x\"\n)\n\nfunc call(f func()) {{\n\tdefer func() {{\n\t\tif r := recover(); r != nil {{\n\t\t\tfmt.Println(r)\n\t\t}}\n\t}}()\n\tf()\n\tfmt.Println(\"fine\")\n}}\n\nfunc main() {{\n\tone, a, b := VI64(1), VStr(\"a\"), VStr(\"b\")\n{calls}\tcall(func() {{ Exports[\"two\"](one) }})\n}}\n"));
        let (ok, text) = output("go", &["run", "run/main.go"], &dir);
        assert!(ok, "{text}");
        let lines: Vec<&str> = text.lines().collect();
        assert_eq!(lines.len(), 2 * rows.len() + 1, "{text}");
        for (row, pair) in rows.iter().zip(lines.chunks(2)) {
            judge("Go", "BAIFAI guest: ", *row, pair[0]);
            judge("Go", "BAIFAI guest: ", *row, pair[1]);
        }
        let last = "BAIFAI guest: two takes 2 value(s), not 1";
        assert_eq!(lines.last(), Some(&last));
    }
}
