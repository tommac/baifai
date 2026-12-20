use baifai::evolve::{
    build_verified_receipt, cluster_friction_receipts, contains_rust_unsafe_token,
    estimate_population_probabilities, prepare_gene_pr_payload, recombine_population,
    run_quarantine_audit, score_epoch, select_strain_thompson, submit_receipt_github,
    verify_pr_structural_boundary, CounterfactualWitness, EvolutionReceipt, FrictionAssessment,
    PopulationManifest, ReceiptTelemetry, Rng64, SessionTelemetry, StrainStatus, SyncChannel,
    TaskFit, UsageProof, RECEIPT_VERSION,
};
use baifai::genes::{check_gene_combination, load_gene_catalog, LoadedGene};
use baifai::ir::VerificationCert;
use baifai::verify::{verify_module, VerifyOptions};
use baifai::vm::{run_tests, VmConfig};
use baifai::Compiler;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;
use std::path::{Path, PathBuf};

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).to_path_buf()
}

fn deterministic_voter_seed(label: &str) -> [u8; 32] {
    let mut h = Sha256::new();
    h.update(b"BAIFAI_TEST_VOTER:");
    h.update(label.as_bytes());
    h.finalize().into()
}

fn synthetic_receipt(
    submitter: &str,
    strain_id: &str,
    nonce: u64,
    fit: TaskFit,
    proven: u32,
    exercised: Vec<String>,
) -> EvolutionReceipt {
    let mut r = EvolutionReceipt {
        receipt_version: RECEIPT_VERSION,
        receipt_id: String::new(),
        submitter_id: submitter.to_owned(),
        strain_id: strain_id.to_owned(),
        genes_exercised: exercised,
        usage_proof: UsageProof {
            final_program_id: format!("{nonce:064x}"),
            node_count: 10,
            fn_node_count: 8,
            verified_proven_nodes: proven,
            verified_bounded_nodes: 8u32.saturating_sub(proven),
            verified_refuted_nodes: 0,
            total_vm_steps: 2_500 + nonce,
        },
        session_telemetry: ReceiptTelemetry {
            assemble_or_patch_attempts: 1,
            failed_check_attempts: 0,
            counterexamples_caught_by_verify: 1,
            wire_bytes_per_node_avg: 280,
        },
        assessment: FrictionAssessment {
            fit_for_task: fit,
            friction_category: None,
            friction_node_id: None,
            counterfactual: None,
            additional_proposals: Vec::new(),
        },
        signature: None,
        authenticated_github_actor: None,
    };
    r.sign_with_seed(&deterministic_voter_seed(submitter));
    r
}

#[test]
fn quarantine_gate_passes_on_repository_genes_and_golden_corpus() {
    let report = run_quarantine_audit(&root());
    assert!(report.passed, "quarantine failed: {:?}", report.diagnostics);
    assert_eq!(report.unsafe_rust_blocks_found, 0);
    assert_eq!(report.validated_genes.len(), 6);
    assert!(report.replayed_golden_modules.len() >= 4);
}

#[test]
fn all_three_gene_classes_compose_execute_and_lift_raytracer_proofs() {
    let catalog = load_gene_catalog(&root().join("genes")).expect("load seed genes");
    let all_refs: Vec<&LoadedGene> = catalog.values().collect();
    let combo = check_gene_combination(&all_refs).expect("genes are mutually compatible");
    assert_eq!(combo["compatible"], true);

    // 1. Test `wire.type_aliases` + `prelude.math_ext` working together in a single module!
    let wire_doc = json!({
        "ir_version": 2,
        "name": "gene_combo_test",
        "types": {
            "Pair": {"tuple": ["i64", "i64"]}
        },
        "declarations": [
            {
                "k": "fn",
                "bind": "safe_manhattan",
                "in": ["&Pair"],
                "out": "i64",
                "pre": {"b": [{"i": [
                    [0, "proj", 0, "$0"],
                    [1, "proj", 1, "$0"],
                    [2, "ge", "%0", -1000000],
                    [3, "le", "%0", 1000000],
                    [4, "ge", "%1", -1000000],
                    [5, "le", "%1", 1000000],
                    [6, "and", "%2", "%3"],
                    [7, "and", "%4", "%5"],
                    [8, "and", "%6", "%7"]
                ], "t": ["ret", "%8"]}]},
                "body": {"b": [{"i": [
                    [0, "proj", 0, "$0"],
                    [1, "proj", 1, "$0"],
                    [2, "call", "@std.abs_clamped", "%0"],
                    [3, "call", "@std.abs_clamped", "%1"],
                    [4, "add", "%2", "%3"]
                ], "t": ["ret", "%4"]}]}
            },
            {
                "k": "test",
                "bind": "test.manhattan_and_min_clamp",
                "body": {"b": [{"i": [
                    [0, "tup", -15, 27],
                    [1, "call", "@safe_manhattan", "%0"],
                    [2, "eq", "%1", 42],
                    [3, "assert", "%2"],
                    [4, "call", "@std.abs_clamped", i64::MIN],
                    [5, "eq", "%4", i64::MAX],
                    [6, "assert", "%5"]
                ], "t": ["ret", null]}]}
            }
        ]
    });
    let raw_bytes = serde_json::to_vec(&wire_doc).unwrap();

    // Without genes enabled, `types` table is cleanly rejected with E_GENE_REQUIRED
    let no_gene_res = Compiler::without_cache().compile_wire(&raw_bytes, "no_gene.bf2.json");
    assert!(!no_gene_res.success());
    assert_eq!(no_gene_res.diagnostics[0].code, "E_GENE_REQUIRED");

    // With genes enabled, both `wire.type_aliases` and `prelude.math_ext` link, prune unused `@std.min`/`@std.max`, and pass!
    let (with_genes_res, exercised) =
        Compiler::without_cache().compile_wire_with_genes(&raw_bytes, "combo.bf2.json", &all_refs);
    assert!(with_genes_res.success(), "{:?}", with_genes_res.diagnostics);
    assert_eq!(
        exercised.len(),
        2,
        "both wire.type_aliases and prelude.math_ext should be recorded as exercised"
    );
    let m = with_genes_res.module.unwrap();
    // Uncalled `@std.min` and `@std.max` were garbage-collected; only `safe_manhattan`, `test`, and `std.abs_clamped` remain (3 nodes)!
    assert_eq!(m.nodes.len(), 3);
    let test_res = run_tests(&m, &VmConfig::pure_default());
    assert!(test_res[0].passed());

    // 2. Test `tactic.tuple_scalarize` measurable proof lift on `examples/raytracer.bf`!
    let rt_bytes = std::fs::read(root().join("examples/raytracer.bf")).unwrap();
    let mut rt_base = Compiler::without_cache()
        .compile_bytes(&rt_bytes, "raytracer.bf")
        .module
        .unwrap();
    let base_reports = verify_module(
        &mut rt_base,
        &VerifyOptions {
            max_cases: 64,
            ..VerifyOptions::default()
        },
    );
    let base_proven = base_reports
        .iter()
        .filter(|r| matches!(r.certificate, VerificationCert::Proven { .. }))
        .count();

    let mut rt_evolved = rt_base.clone();
    let evolved_reports = verify_module(
        &mut rt_evolved,
        &VerifyOptions {
            max_cases: 64,
            enabled_tactics: BTreeSet::from(["tactic.tuple_scalarize".to_owned()]),
            ..VerifyOptions::default()
        },
    );
    let evolved_proven = evolved_reports
        .iter()
        .filter(|r| matches!(r.certificate, VerificationCert::Proven { .. }))
        .count();

    assert_eq!(base_proven, 4);
    assert!(
        evolved_proven >= 10,
        "tactic.tuple_scalarize should lift raytracer.bf from 4 Proven to >=10 Proven, got {evolved_proven}"
    );
}

#[test]
fn thompson_sampling_safety_floor_and_automatic_regression_culling() {
    let mut manifest =
        PopulationManifest::load(&root().join("evolution/population.json")).expect("population");

    // 1. Stable channel always picks Champion
    let mut rng = Rng64::new(12345);
    for _ in 0..50 {
        let pick = select_strain_thompson(&manifest, SyncChannel::Stable, &mut rng);
        assert_eq!(pick.strain_id, "main@2.0.0");
    }

    // 2. Adaptive channel guarantees >= ~75% Champion floor while exploring active candidates
    let (shares, _) = estimate_population_probabilities(&manifest, 10_000, 99);
    let champ_share = shares["main@2.0.0"];
    assert!(
        champ_share >= 0.74,
        "expected safety-clamped champion share >= 74%, got {champ_share}"
    );
    assert!(shares["strain/2.0.0+tactic.tuple_scalarize"] > 0.01);

    // 3. Inject 4 regression receipts on `strain/2.0.0+prelude.math_ext` -> immediately culled to 0.0% share!
    let bad_strain = "strain/2.0.0+prelude.math_ext";
    let bad_receipts: Vec<EvolutionReceipt> = (0..4)
        .map(|i| {
            synthetic_receipt(
                &format!("user-{i}"),
                bad_strain,
                100 + i,
                TaskFit::RegressionOrDefect,
                0,
                vec![],
            )
        })
        .collect();

    let sel = score_epoch(&mut manifest, &bad_receipts, false);
    assert!(sel.culled_strains.contains(&bad_strain.to_owned()));
    assert_eq!(manifest.strains[bad_strain].status, StrainStatus::Extinct);
    assert_eq!(sel.live_download_shares[bad_strain], 0.0);
}

#[test]
fn signed_refutation_counts_cannot_override_the_culling_quorum() {
    let mut manifest = PopulationManifest::load(&root().join("evolution/population.json")).unwrap();
    let sid = "strain/2.0.0+prelude.math_ext";
    let mut reports = Vec::new();
    for nonce in 0..3 {
        let mut r = synthetic_receipt("single", sid, nonce, TaskFit::Optimal, 0, vec![]);
        r.usage_proof.verified_bounded_nodes -= 1;
        r.usage_proof.verified_refuted_nodes = 1;
        r.sign_with_seed(&deterministic_voter_seed("single"));
        reports.push(r);
    }
    let report = score_epoch(&mut manifest, &reports, false);
    assert_eq!(report.valid_receipts_processed, 3);
    assert_eq!(report.distinct_identities, 1);
    assert_eq!(manifest.strains[sid].status, StrainStatus::Active);

    // A very low estimated win probability used to bypass the regression guard.
    let p = &mut manifest.strains.get_mut(sid).unwrap().posterior;
    p.effective_trials = 20.0;
    p.raw_trials = 20;
    p.alpha = 1.0;
    p.beta = 100.0;
    let lone = synthetic_receipt("a", sid, 10, TaskFit::RegressionOrDefect, 0, vec![]);
    let neutral = synthetic_receipt("b", sid, 11, TaskFit::Optimal, 5, vec![]);
    let second = synthetic_receipt("c", sid, 12, TaskFit::RegressionOrDefect, 0, vec![]);
    let report = score_epoch(&mut manifest, &[lone, neutral], false);
    assert!(report.win_probabilities_vs_champion[sid] < 0.02);
    assert_eq!(manifest.strains[sid].status, StrainStatus::Active);
    let first = synthetic_receipt("a", sid, 13, TaskFit::RegressionOrDefect, 0, vec![]);
    score_epoch(&mut manifest, &[first, second], false);
    assert_eq!(manifest.strains[sid].status, StrainStatus::Extinct);
}

#[test]
fn witness_replay_checks_every_counter_and_allows_session_overhead() {
    let bytes = std::fs::read(root().join("examples/core.bf")).unwrap();
    let tactics = BTreeSet::new();
    let receipt = build_verified_receipt(
        &bytes,
        &SessionTelemetry::default(),
        "reporter",
        FrictionAssessment::default(),
        &tactics,
    )
    .unwrap();
    let proof = &receipt.usage_proof;
    assert!(proof.total_vm_steps > 0);
    let mut cumulative = receipt.clone();
    cumulative.usage_proof.total_vm_steps += 100;
    cumulative.receipt_id = cumulative.compute_digest();
    cumulative.verify_against_module(&bytes, &tactics).unwrap();

    for changed in [
        UsageProof {
            node_count: proof.node_count + 1,
            ..proof.clone()
        },
        UsageProof {
            fn_node_count: proof.fn_node_count + 1,
            ..proof.clone()
        },
        UsageProof {
            verified_proven_nodes: 0,
            ..proof.clone()
        },
        UsageProof {
            verified_bounded_nodes: proof.verified_bounded_nodes + 1,
            ..proof.clone()
        },
        UsageProof {
            verified_refuted_nodes: 1,
            ..proof.clone()
        },
        UsageProof {
            total_vm_steps: proof.total_vm_steps - 1,
            ..proof.clone()
        },
    ] {
        let mut claim = receipt.clone();
        claim.usage_proof = changed;
        claim.receipt_id = claim.compute_digest();
        let errs = claim.verify_against_module(&bytes, &tactics).unwrap_err();
        assert_eq!(errs[0].code, "E_RECEIPT_WITNESS_MISMATCH");
    }
}

#[test]
fn anti_sybil_quadratic_cap_and_graduation_and_lateral_recombination() {
    let mut manifest =
        PopulationManifest::load(&root().join("evolution/population.json")).expect("population");
    let catalog = load_gene_catalog(&root().join("genes")).expect("genes");

    let tactic_strain = "strain/2.0.0+tactic.tuple_scalarize";
    let alias_strain = "strain/2.0.0+wire.type_aliases";
    let tactic_gid = catalog["tactic.tuple_scalarize"].capsule.gene_id.clone();
    let alias_gid = catalog["wire.type_aliases"].capsule.gene_id.clone();

    let mut receipts = Vec::new();

    // 1. Trivial 1-node spam receipts -> must be ignored with 0 weight!
    for i in 0..8 {
        let mut r = synthetic_receipt("spammer", alias_strain, i, TaskFit::Optimal, 0, vec![]);
        r.usage_proof.node_count = 1;
        r.usage_proof.fn_node_count = 1;
        r.usage_proof.verified_bounded_nodes = 1;
        r.sign_with_seed(&deterministic_voter_seed("spammer"));
        receipts.push(r);
    }

    // 2. Single Sybil identity submits 64 receipts trying to inflate `alias_strain` -> capped at weight 5.0
    // (and only 1 distinct identity, so it CANNOT pass `min_distinct_identities = 10`!)
    for i in 0..64 {
        receipts.push(synthetic_receipt(
            "single-sybil-bot",
            alias_strain,
            1_000 + i,
            TaskFit::Optimal,
            8,
            vec![alias_gid.clone()],
        ));
    }

    // 3. 15 genuine distinct agent identities submit 4 strong receipts each (60 trials) for `tactic_strain`,
    // while `main@2.0.0` experiences friction on Tuple proofs (`proven = 2/8`, `FrictionEncountered`).
    for u in 0..15 {
        for k in 0..4 {
            let nonce = 5_000 + (u * 10 + k) as u64;
            receipts.push(synthetic_receipt(
                &format!("real-agent-{u}"),
                tactic_strain,
                nonce,
                TaskFit::Optimal,
                8,
                vec![tactic_gid.clone()],
            ));
            receipts.push(synthetic_receipt(
                &format!("baseline-agent-{u}"),
                "main@2.0.0",
                9_000 + nonce,
                TaskFit::FrictionEncountered,
                2,
                vec![],
            ));
        }
    }

    let report = score_epoch(&mut manifest, &receipts, false);
    assert_eq!(report.trivial_receipts_ignored, 8);
    assert!(
        !report.graduated_strains.contains(&alias_strain.to_owned()),
        "single Sybil identity must NEVER graduate a strain despite 64 receipts"
    );
    assert!(
        report.graduated_strains.contains(&tactic_strain.to_owned()),
        "broad multi-identity superior strain should qualify for graduation: {report:?}"
    );

    // 4. Horizontal Gene Transfer (`recombine_population`) merges `tactic.tuple_scalarize` + `wire.type_aliases`
    // into a composite crossover strain!
    let xover = recombine_population(&mut manifest, &catalog, 0.60, 4);
    assert!(
        xover
            .spawned_crossovers
            .contains(&"strain/2.0.0+tactic.tuple_scalarize+wire.type_aliases".to_owned()),
        "expected lateral crossover strain, got {xover:?}"
    );

    // 5. Auto-promotion graduates `tactic_strain` to new Champion!
    let promo = score_epoch(&mut manifest, &[], true);
    assert_eq!(promo.new_champion_strain_id, tactic_strain);
    assert_eq!(
        manifest.strains[tactic_strain].status,
        StrainStatus::Champion
    );
}

#[test]
fn verified_receipt_builder_friction_clustering_and_gh_dry_run_transports() {
    let core_bytes = std::fs::read(root().join("examples/core.bf")).unwrap();
    let session = SessionTelemetry {
        strain_id: "main@2.0.0".to_owned(),
        assemble_or_patch_attempts: 2,
        failed_check_attempts: 1,
        counterexamples_caught_by_verify: 1,
        wire_bytes_per_node_avg: 615,
        ..Default::default()
    };

    let mut receipts = Vec::new();
    for idx in 0..3 {
        let assessment = FrictionAssessment {
            fit_for_task: TaskFit::FrictionEncountered,
            friction_category: Some("missing_prelude_combinator".to_owned()),
            friction_node_id: Some("math.clamp".to_owned()),
            counterfactual: Some(CounterfactualWitness {
                current_inst_count: 14,
                proposed_gene_name: "str.find_byte".to_owned(),
                proposed_signature: json!({"in": ["bytes", "i64"], "out": {"sum": ["unit", "i64"]}}),
                projected_inst_count: 2,
            }),
            additional_proposals: Vec::new(),
        };
        let r = build_verified_receipt(
            &core_bytes,
            &session,
            &format!("independent-agent-{idx}"),
            assessment,
            &BTreeSet::new(),
        )
        .expect("verified receipt");
        assert!(r.usage_proof.verified_proven_nodes >= 4);
        receipts.push(r);
    }

    // 3 distinct identities reporting `str.find_byte` triggers automated synthesis!
    let clusters = cluster_friction_receipts(&receipts, 3);
    assert_eq!(clusters.len(), 1);
    assert_eq!(clusters[0].proposed_gene_name, "str.find_byte");
    assert_eq!(clusters[0].distinct_identities, 3);
    assert!(clusters[0].trigger_synthesis_pr);

    // Local drafts can be unsigned, but repeated receipts, repeated proposals
    // and entries with invalid signatures must not affect the synthesis signal.
    let mut draft = receipts[0].clone();
    draft
        .assessment
        .additional_proposals
        .push(baifai::evolve::FrictionProposal {
            category: draft.assessment.friction_category.clone().unwrap(),
            node_id: draft.assessment.friction_node_id.clone(),
            witness: draft.assessment.counterfactual.clone().unwrap(),
        });
    draft.receipt_id = draft.compute_digest();
    let mut invalid = receipts[1].clone();
    invalid.sign_with_seed(&deterministic_voter_seed("test"));
    invalid.signature.as_mut().unwrap().signature_hex.clear();
    let mut impossible = receipts[2].clone();
    impossible.usage_proof.verified_bounded_nodes = u32::MAX;
    impossible.receipt_id = impossible.compute_digest();
    let clusters = cluster_friction_receipts(&[draft.clone(), draft, invalid, impossible], 2);
    assert_eq!(clusters.len(), 1);
    assert_eq!(clusters[0].receipt_count, 1);
    assert_eq!(clusters[0].distinct_identities, 1);
    assert!(!clusters[0].trigger_synthesis_pr);

    // Dry-run GitHub receipt & PR transports validate offline payload shapes
    let gh_issue =
        submit_receipt_github(&receipts[0], "baifai-lang/baifai", true).expect("dry-run issue");
    assert_eq!(gh_issue["dry_run"], true);
    assert_eq!(gh_issue["label"], "evolution-receipt");

    let catalog = load_gene_catalog(&root().join("genes")).unwrap();
    let gh_pr = prepare_gene_pr_payload(
        &catalog["tactic.tuple_scalarize"].capsule,
        "baifai-lang/baifai",
        true,
    )
    .expect("dry-run PR");
    assert_eq!(gh_pr["dry_run"], true);
    assert_eq!(gh_pr["branch"], "gene/tactic.tuple_scalarize");
}

#[test]
fn epoch_1_raytracer_ledger_and_fixed_point_gene_are_verified() {
    let manifest =
        PopulationManifest::load(&root().join("evolution/population.json")).expect("population");
    assert!(manifest.epoch >= 2, "expected Epoch-1 scoring applied");
    assert!(manifest.genes.contains_key("prelude.fixed_point"));
    assert!(manifest
        .strains
        .contains_key("strain/2.0.0+prelude.fixed_point"));

    // Verify committed Epoch-1 ray-tracer receipts match their SHA-256 digests
    for name in [
        "raytracer_baseline.receipt.json",
        "raytracer_tuple_scalarize.receipt.json",
    ] {
        let path = root()
            .join("evolution/epochs/epoch-001/receipts")
            .join(name);
        let r: EvolutionReceipt =
            serde_json::from_slice(&std::fs::read(&path).expect("read epoch-1 receipt"))
                .expect("parse epoch-1 receipt");
        assert_eq!(
            r.receipt_id,
            r.compute_digest(),
            "digest mismatch in {name}"
        );
        assert_eq!(r.usage_proof.node_count, 28);
        assert_eq!(r.usage_proof.total_vm_steps, 376_758_857);
    }

    // Exercise `prelude.fixed_point` (`fp.mul_q12`, `fp.lerp_q12`, `fp.clamp01`) in a Q52.12 shader kernel
    let catalog = load_gene_catalog(&root().join("genes")).expect("genes");
    let fp_gene = &catalog["prelude.fixed_point"];
    let shader_doc = json!({
        "ir_version": 2,
        "name": "epoch1_q12_shader",
        "declarations": [
            {
                "k": "fn",
                "bind": "shade_blend",
                "in": ["i64"],
                "out": "i64",
                "body": {"b": [{"i": [
                    [0, "call", "@fp.clamp01", "$0"],
                    [1, "call", "@fp.mul_q12", "%0", 2048],
                    [2, "call", "@fp.lerp_q12", 1024, 4096, "%1"]
                ], "t": ["ret", "%2"]}]}
            },
            {
                "k": "test",
                "bind": "test.q12_blend",
                "body": {"b": [{"i": [
                    [0, "call", "@shade_blend", 4096],
                    [1, "eq", "%0", 2560],
                    [2, "assert", "%1"]
                ], "t": ["ret", null]}]}
            }
        ]
    });
    let raw = serde_json::to_vec(&shader_doc).unwrap();
    let (res, exercised) =
        Compiler::without_cache().compile_wire_with_genes(&raw, "q12.bf2.json", &[fp_gene]);
    assert!(res.success(), "{:?}", res.diagnostics);
    assert!(exercised.contains(&fp_gene.capsule.gene_id));
    let m = res.module.unwrap();
    let tests = run_tests(&m, &VmConfig::pure_default());
    assert!(tests[0].passed());
}

#[test]
fn red_team_cryptographic_and_structural_supply_chain_boundaries() {
    let base_manifest =
        PopulationManifest::load(&root().join("evolution/population.json")).expect("population");
    let catalog = load_gene_catalog(&root().join("genes")).expect("genes");
    assert!(base_manifest.require_signed_receipts);
    base_manifest
        .verify_integrity(Some(&catalog), None, true)
        .expect("committed population.json must pass full Ed25519 + gene pin check");

    // 1. Attack: Unsigned receipt, forged Ed25519 signature, & post-signature `fit_for_task` tampering
    let mut unsigned = synthetic_receipt(
        "attacker-unsigned",
        "strain/2.0.0+tactic.tuple_scalarize",
        701,
        TaskFit::Optimal,
        8,
        vec![],
    );
    unsigned.signature = None;

    let mut forged = synthetic_receipt(
        "attacker-forged",
        "strain/2.0.0+tactic.tuple_scalarize",
        702,
        TaskFit::Optimal,
        8,
        vec![],
    );
    forged
        .signature
        .as_mut()
        .unwrap()
        .signature_hex
        .replace_range(0..2, "00");

    let mut fit_tampered = synthetic_receipt(
        "honest-user",
        "strain/2.0.0+tactic.tuple_scalarize",
        703,
        TaskFit::Optimal,
        8,
        vec![],
    );
    // Attacker flips Optimal -> RegressionOrDefect and even recomputes receipt_id without private key
    fit_tampered.assessment.fit_for_task = TaskFit::RegressionOrDefect;
    fit_tampered.receipt_id = fit_tampered.compute_digest();

    // 2. Attack: Impossible conservation counters (`proven > fn_node_count`) & unauthorized `genes_exercised`
    let mut impossible = synthetic_receipt(
        "attacker-impossible",
        "main@2.0.0",
        704,
        TaskFit::Optimal,
        8,
        vec![],
    );
    impossible.usage_proof.verified_proven_nodes = 99;
    impossible.sign_with_seed(&deterministic_voter_seed("attacker-impossible"));

    let mut unauthorized_gene = synthetic_receipt(
        "attacker-unauth-gene",
        "main@2.0.0",
        705,
        TaskFit::Optimal,
        4,
        vec![catalog["tactic.tuple_scalarize"].capsule.gene_id.clone()],
    );
    unauthorized_gene.sign_with_seed(&deterministic_voter_seed("attacker-unauth-gene"));

    let mut m1 = base_manifest.clone();
    let rep1 = score_epoch(
        &mut m1,
        &[
            unsigned,
            forged,
            fit_tampered,
            impossible,
            unauthorized_gene,
        ],
        false,
    );
    assert_eq!(rep1.valid_receipts_processed, 0);
    assert_eq!(rep1.rejected_invalid_receipts, 5);

    // 3. Attack: Sybil Key-Rotation (1 GitHub login rotates 15 distinct Ed25519 keys & 15 fake submitter_ids)
    let mut m2 = base_manifest.clone();
    let rotated_sybils: Vec<EvolutionReceipt> = (0..15)
        .map(|i| {
            let mut r = synthetic_receipt(
                &format!("rotated-puppet-{i}"),
                "strain/2.0.0+wire.type_aliases",
                800 + i,
                TaskFit::Optimal,
                8,
                vec![catalog["wire.type_aliases"].capsule.gene_id.clone()],
            );
            r.authenticated_github_actor = Some("Single-GitHub-Attacker".to_owned());
            r
        })
        .collect();
    let rep2 = score_epoch(&mut m2, &rotated_sybils, false);
    assert_eq!(rep2.valid_receipts_processed, 15);
    assert_eq!(
        rep2.distinct_identities, 1,
        "Union-Find must collapse all 15 rotated Ed25519 keys under 1 GitHub account into 1 identity"
    );
    assert!(!rep2
        .graduated_strains
        .contains(&"strain/2.0.0+wire.type_aliases".to_owned()));

    // 4. Attack: Single-Actor Rival Griefing (1 identity submits 6 subjective RegressionOrDefect votes)
    let mut m3 = base_manifest.clone();
    let grief_votes: Vec<EvolutionReceipt> = (0..6)
        .map(|i| {
            synthetic_receipt(
                "lone-rival-griefer",
                "strain/2.0.0+tactic.tuple_scalarize",
                900 + i,
                TaskFit::RegressionOrDefect,
                0,
                vec![],
            )
        })
        .collect();
    let rep3 = score_epoch(&mut m3, &grief_votes, false);
    assert!(
        rep3.culled_strains.is_empty(),
        "single identity must not be able to assassinate an active strain via uncorroborated regression votes"
    );
    assert_eq!(
        m3.strains["strain/2.0.0+tactic.tuple_scalarize"].status,
        StrainStatus::Active
    );

    // 5. Attack: Manifest tampering, untrusted signer key injection, & on-disk gene SHA-256 mismatch
    let mut tampered_floor = base_manifest.clone();
    tampered_floor.safety_floor = 0.80; // altered after Ed25519 signing
    assert!(tampered_floor
        .verify_integrity(Some(&catalog), None, true)
        .is_err());

    let mut rogue_signed = base_manifest.clone();
    let rogue_seed = deterministic_voter_seed("rogue-root-attacker");
    rogue_signed.sign_with_seed(&rogue_seed, false); // not in trusted_root_pubkeys!
    rogue_signed
        .signatures
        .retain(|s| !base_manifest.trusted_root_pubkeys.contains_key(&s.key_id));
    assert!(rogue_signed
        .verify_integrity(Some(&catalog), None, true)
        .is_err());

    let mut wrong_gene_pin = base_manifest.clone();
    wrong_gene_pin
        .genes
        .get_mut("prelude.fixed_point")
        .unwrap()
        .content_sha256 = "f".repeat(64);
    wrong_gene_pin.sign_with_seed(&rogue_seed, true);
    assert!(wrong_gene_pin
        .verify_integrity(Some(&catalog), None, true)
        .is_err());

    // 6. Zero-Trust `.bf` Witness Module Replay Verification
    let rt_bytes = std::fs::read(root().join("examples/raytracer.bf")).unwrap();
    let core_bytes = std::fs::read(root().join("examples/core.bf")).unwrap();
    let committed_rt: EvolutionReceipt = serde_json::from_slice(
        &std::fs::read(
            root()
                .join("evolution/epochs/epoch-001/receipts/raytracer_tuple_scalarize.receipt.json"),
        )
        .unwrap(),
    )
    .unwrap();
    committed_rt
        .verify_against_module(
            &rt_bytes,
            &BTreeSet::from(["tactic.tuple_scalarize".to_owned()]),
        )
        .expect("authentic raytracer.bf witness replays cleanly");
    assert!(
        committed_rt
            .verify_against_module(&core_bytes, &BTreeSet::new())
            .is_err(),
        "mismatched .bf witness must be rejected"
    );

    // 7. PR Structural Path Isolation & Comment/Raw-String-Aware `unsafe` Scanner
    assert!(verify_pr_structural_boundary(
        "gene/prelude.fixed_point",
        &[
            "genes/prelude.fixed_point/gene.json".to_owned(),
            "genes/prelude.fixed_point/fixed_point.bf".to_owned(),
        ]
    )
    .is_ok());

    for forbidden in [
        "src/vm.rs",
        "Cargo.toml",
        "build.rs",
        ".github/workflows/quarantine.yml",
        "evolution/population.json",
        "genes/prelude.math_ext/gene.json",
        "genes/prelude.fixed_point/../../src/lib.rs",
    ] {
        assert!(
            verify_pr_structural_boundary("gene/prelude.fixed_point", &[forbidden.to_owned()])
                .is_err(),
            "gene PR touching '{forbidden}' must be blocked!"
        );
    }

    assert!(!contains_rust_unsafe_token(
        "#![forbid(unsafe_code)]\n// unsafe in comment\nlet s = r#\"unsafe in raw string\"#;"
    ));
    assert!(contains_rust_unsafe_token(
        "/* tricky comment */ unsafe { core::ptr::null::<u8>() }"
    ));
}

#[test]
fn all_eight_raytracer_feedback_items_are_in_loop_and_executable() {
    // 1. Verify `evolution/feedback_backlog.json` tracks all 9 proposals covering all 8 ray-tracer feedback items!
    let backlog_doc: serde_json::Value = serde_json::from_slice(
        &std::fs::read(root().join("evolution/feedback_backlog.json"))
            .expect("read feedback_backlog.json"),
    )
    .expect("parse feedback_backlog.json");
    assert_eq!(backlog_doc["total_proposals_tracked"], 13);
    assert_eq!(backlog_doc["active_genes_count"], 5);
    assert_eq!(backlog_doc["integrated_core_count"], 6);
    assert_eq!(backlog_doc["queued_next_ir_version_count"], 2);

    // 2. Feedback #4 + #5: Early-exit DAG sink block (`b2 -> b1` where `b1` returns) +
    // `wire.tuple_unpack` (`[[0, 1, 2], "unp", "$0"]` and `match` `["drop", target_block]`)!
    let catalog = load_gene_catalog(&root().join("genes")).expect("genes");
    let unpack_gene = &catalog["wire.tuple_unpack"];
    let alias_gene = &catalog["wire.type_aliases"];
    let doc = json!({
        "ir_version": 2,
        "name": "raytracer_feedback_4_and_5",
        "types": {
            "Vec3": {"tuple": ["i64", "i64", "i64"]},
            "OptVec3": {"sum": ["unit", "&Vec3"]}
        },
        "declarations": [
            {
                "k": "fn",
                "bind": "sum_positive_or_zero",
                "in": ["&OptVec3"],
                "out": "i64",
                "body": {"b": [
                    // b0 matches Option<Vec3>: arm 0 drops unit payload & jumps to early-return sink b1!
                    {"t": ["match", "$0", [["drop", 1], [2]]]},
                    // b1 placed BEFORE b2/b3 (previously triggered false-positive E_UNSTRUCTURED_LOOP when b2 branched to b1!)
                    {"t": ["ret", 0]},
                    // b2 unpacks Vec3 with a single `"unp"` instruction and branches back to DAG sink b1 if x < 0!
                    {"p": ["&Vec3"], "i": [
                        [[0, 1, 2], "unp", "^0"],
                        [3, "lt", "%0", 0]
                    ], "t": ["br", "%3", [1], [3, "%0", "%1", "%2"]]},
                    {"p": ["i64", "i64", "i64"], "i": [
                        [4, "add", "^0", "^1"],
                        [5, "add", "%4", "^2"]
                    ], "t": ["ret", "%5"]}
                ]}
            },
            {
                "k": "test",
                "bind": "test.unp_drop_and_dag_sink",
                "body": {"b": [{"i": [
                    [0, "inj", 0, "&OptVec3", null],
                    [1, "call", "@sum_positive_or_zero", "%0"],
                    [2, "eq", "%1", 0],
                    [3, "assert", "%2"],
                    [4, "tup", -5, 10, 20],
                    [5, "inj", 1, "&OptVec3", "%4"],
                    [6, "call", "@sum_positive_or_zero", "%5"],
                    [7, "eq", "%6", 0],
                    [8, "assert", "%7"],
                    [9, "tup", 10, 20, 30],
                    [10, "inj", 1, "&OptVec3", "%9"],
                    [11, "call", "@sum_positive_or_zero", "%10"],
                    [12, "eq", "%11", 60],
                    [13, "assert", "%12"]
                ], "t": ["ret", null]}]}
            }
        ]
    });
    let raw = serde_json::to_vec(&doc).unwrap();
    let (res, exercised) = Compiler::without_cache().compile_wire_with_genes(
        &raw,
        "fb45.bf2.json",
        &[alias_gene, unpack_gene],
    );
    assert!(res.success(), "{:?}", res.diagnostics);
    assert!(exercised.contains(&unpack_gene.capsule.gene_id));
    let m = res.module.unwrap();
    let tr = run_tests(&m, &VmConfig::pure_default());
    assert!(tr[0].passed());

    // 3. Feedback #2: `tactic.tuple_bound_sampling` eliminates `0 cases` fuzzer starvation on `raytracer.bf`!
    let rt_bytes = std::fs::read(root().join("examples/raytracer.bf")).unwrap();
    let mut rt_mod = Compiler::without_cache()
        .compile_bytes(&rt_bytes, "raytracer.bf")
        .module
        .unwrap();
    let reports = verify_module(
        &mut rt_mod,
        &VerifyOptions {
            max_cases: 32,
            enabled_tactics: BTreeSet::from([
                "tactic.tuple_scalarize".to_owned(),
                "tactic.tuple_bound_sampling".to_owned(),
            ]),
            ..VerifyOptions::default()
        },
    );
    for r in &reports {
        match &r.certificate {
            VerificationCert::Proven { .. } => {}
            VerificationCert::BoundedPass { cases_tested, .. } => {
                assert!(
                    *cases_tested > 0,
                    "expected >0 admissible test cases with tactic.tuple_bound_sampling on {:?}, got 0",
                    r.alias
                );
            }
            VerificationCert::Refuted { failure_code, .. } => {
                panic!("unexpected refutation on {:?}: {failure_code}", r.alias);
            }
        }
    }

    // 4. Feedback #3: `--trust-verified-contracts` elides proven callee contracts (`contract_steps` drops)!
    let mut cfg_untrusted = VmConfig::pure_default();
    cfg_untrusted.trust_verified_contracts = false;
    let mut cfg_trusted = VmConfig::pure_default();
    cfg_trusted.trust_verified_contracts = true;

    let pure_ids: BTreeSet<_> = rt_mod
        .nodes
        .iter()
        .filter_map(|(&id, n)| {
            (n.kind == baifai::ir::NodeKind::Test && n.effects.is_empty()).then_some(id)
        })
        .collect();
    let run_a = baifai::vm::run_selected_tests(&rt_mod, &cfg_untrusted, Some(&pure_ids));
    let run_b = baifai::vm::run_selected_tests(&rt_mod, &cfg_trusted, Some(&pure_ids));
    let csteps_a: usize = run_a.iter().map(|t| t.contract_steps).sum();
    let csteps_b: usize = run_b.iter().map(|t| t.contract_steps).sum();
    assert!(
        csteps_b < csteps_a,
        "trust_verified_contracts should elide proven callee contracts ({csteps_b} < {csteps_a})"
    );
}

#[test]
fn a_receipt_is_scored_once_across_serialized_epochs() {
    let mut m = PopulationManifest::load(&root().join("evolution/population.json")).unwrap();
    let id = "main@2.0.0";
    let receipt = synthetic_receipt("test", id, 110, TaskFit::Optimal, 5, vec![]);
    let first = score_epoch(&mut m, &[receipt.clone(), receipt.clone()], false);
    assert_eq!(first.valid_receipts_processed, 1);
    assert_eq!(first.repeated_receipts_ignored, 1);
    let trials = m.strains[id].posterior.raw_trials;
    let mut next: PopulationManifest =
        serde_json::from_slice(&serde_json::to_vec(&m).unwrap()).unwrap();
    assert_eq!(next.compute_canonical_sha256(), m.manifest_sha256);
    let second = score_epoch(&mut next, &[receipt], false);
    assert_eq!(second.repeated_receipts_ignored, 1);
    assert_eq!(second.valid_receipts_processed, 0);
    assert_eq!(next.strains[id].posterior.raw_trials, trials);
}

#[test]
fn cli_replays_signed_evidence_and_previews_without_mutating_the_population() {
    let dir = std::env::temp_dir().join(format!("baifai-epoch-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("population.json");
    let original = std::fs::read(root().join("evolution/population.json")).unwrap();
    std::fs::write(&path, &original).unwrap();
    let receipt = "evolution/epochs/epoch-001/receipts/raytracer_baseline.receipt.json";
    let cli = |args: &[&str]| {
        let res = std::process::Command::new(env!("CARGO_BIN_EXE_baifai"))
            .args(["--json", "evolve"])
            .args(args)
            .arg("--population")
            .arg(&path)
            .output()
            .unwrap();
        let body = serde_json::from_slice::<serde_json::Value>(&res.stdout).unwrap();
        (res.status.success(), body)
    };
    let (ok, report) = cli(&["score", "--receipts", receipt]);
    assert!(ok, "{report}");
    assert_eq!(report["valid_receipts_processed"], 1);
    assert_eq!(report["population_written"], false);
    let (ok, report) = cli(&["recombine"]);
    assert!(ok, "{report}");
    assert_eq!(report["population_written"], false);
    let (ok, report) = cli(&[
        "score",
        "--receipts",
        receipt,
        "--out",
        path.to_str().unwrap(),
    ]);
    assert!(!ok);
    assert_eq!(report["diagnostics"][0]["code"], "E_UNSIGNED_UPDATE");
    assert_eq!(std::fs::read(&path).unwrap(), original);
    let (ok, report) = cli(&["replay", receipt, "examples/raytracer.bf"]);
    assert!(ok, "{report}");
    assert_eq!(report["module_counters_verified"], true);
    let (ok, report) = cli(&["replay", receipt, "examples/core.bf"]);
    assert!(!ok);
    assert_eq!(
        report["diagnostics"][0]["code"],
        "E_RECEIPT_WITNESS_MISMATCH"
    );
    std::fs::remove_file(path).unwrap();
    std::fs::remove_dir(dir).unwrap();
}
