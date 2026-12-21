use baifai::agent::{apply_patch, language_schema, PatchTransaction};
use baifai::binary::{decode_module, encode_module};
use baifai::wire::decode_wire_json;
use baifai::Compiler;
use serde_json::Value;
use std::path::{Path, PathBuf};

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).to_path_buf()
}

#[test]
fn generated_language_manifest_matches_active_binary() {
    let documented: Value = serde_json::from_slice(
        &std::fs::read(root().join("docs/language.json")).expect("language manifest"),
    )
    .expect("manifest JSON");
    assert_eq!(documented, language_schema());
}

#[test]
fn documented_wire_examples_reassemble_byte_identically() {
    for name in ["core", "io", "holes", "raytracer", "selfhost"] {
        let binary = std::fs::read(root().join(format!("examples/{name}.bf"))).unwrap();
        let wire = std::fs::read(root().join(format!("examples/{name}.wire.json"))).unwrap();
        let from_binary = decode_module(&binary).expect("binary example");
        let from_wire = decode_wire_json(&wire).expect("wire example");
        assert_eq!(from_binary.program_id(), from_wire.program_id());
        assert_eq!(encode_module(&from_wire).unwrap(), binary);
    }
}

#[test]
fn documented_hole_fill_patch_example_completes_and_checks() {
    let base =
        decode_module(&std::fs::read(root().join("examples/holes.bf")).expect("holes binary"))
            .expect("holes module");
    assert!(base.has_holes());
    let tx: PatchTransaction = serde_json::from_slice(
        &std::fs::read(root().join("examples/fill-factorial-hole.patch.json"))
            .expect("patch example"),
    )
    .expect("patch JSON");
    let (patched, _) = apply_patch(&base, &tx).expect("documented fill_hole patch");
    assert!(!patched.has_holes());
    let checked = Compiler::without_cache().compile_module(patched, "filled.bf");
    assert!(checked.success());
    assert!(!checked.is_partial());
}

#[test]
fn all_normative_documents_and_schemas_are_present_and_valid_json() {
    for path in [
        "AGENTS.md",
        "TLDR.md",
        "Makefile",
        "PLAN.md",
        "bench/README.md",
        "bench/pilot.py",
        "bench/os/PROTOCOL.md",
        "bench/os/oracle.py",
        "bench/os/replay.py",
        "docs/SELF_HOSTING.md",
        "docs/AGENT_INDEX.md",
        "docs/LANGUAGE.md",
        "docs/BINARY.md",
        "docs/AGENT_PROTOCOL.md",
        "docs/IMPLEMENTATION.md",
        "docs/VERSIONING.md",
        "docs/EVOLUTION.md",
        "docs/language.json",
        "schemas/module.schema.json",
        "schemas/patch.schema.json",
        "schemas/diagnostic.schema.json",
        "schemas/population.schema.json",
        "schemas/gene.schema.json",
        "schemas/receipt.schema.json",
        "evolution/population.json",
        "evolution/feedback_backlog.json",
        "evolution/ITERATIONS.md",
        "evolution/check_build.py",
        "evolution/features.bfc",
        "evolution/DOGFOODING_FEEDBACK_ARCHIVE.md",
        "evolution/FORMAL_VERIFICATION_AUDIT.md",
        "evolution/epochs/epoch-001/friction_clusters.json",
        "evolution/epochs/epoch-001/selection_report.json",
        "evolution/epochs/epoch-001/receipts/raytracer_baseline.receipt.json",
        "evolution/epochs/epoch-001/receipts/raytracer_tuple_scalarize.receipt.json",
        "evolution/epochs/epoch-001/receipts/raytracer_tuple_bound_sampling.receipt.json",
        "evolution/epochs/epoch-002/friction_clusters.json",
        "evolution/epochs/epoch-002/selection_report.json",
        "evolution/epochs/epoch-002/receipts/selfhost_bootstrap.receipt.json",
        "evolution/epochs/epoch-002/receipts/total_showcase_bfc.receipt.json",
        "examples/total_showcase.bfc",
        "examples/total_showcase.bf",
        "examples/ultra_total.bfc",
        "experiments/pi3/kernel.bfc",
        "experiments/pi3/build.sh",
        "experiments/pi3/lower.py",
        "experiments/pi3/check.py",
        ".github/workflows/quarantine.yml",
        ".github/workflows/select.yml",
        ".github/workflows/recombine.yml",
        ".github/workflows/triage.yml",
    ] {
        assert!(root().join(path).is_file(), "missing {path}");
    }

    for json_path in [
        "bench/prompts.json",
        "bench/edits.json",
        "bench/pilot-results.json",
        "bench/os/languages.json",
        "compiler/compiler.bf2.json",
        "docs/language.json",
        "schemas/module.schema.json",
        "schemas/patch.schema.json",
        "schemas/diagnostic.schema.json",
        "schemas/population.schema.json",
        "schemas/gene.schema.json",
        "schemas/receipt.schema.json",
        "evolution/population.json",
        "evolution/feedback_backlog.json",
        "evolution/epochs/epoch-001/friction_clusters.json",
        "evolution/epochs/epoch-001/selection_report.json",
        "evolution/epochs/epoch-001/receipts/raytracer_baseline.receipt.json",
        "evolution/epochs/epoch-001/receipts/raytracer_tuple_scalarize.receipt.json",
        "evolution/epochs/epoch-001/receipts/raytracer_tuple_bound_sampling.receipt.json",
        "evolution/epochs/epoch-002/friction_clusters.json",
        "evolution/epochs/epoch-002/selection_report.json",
        "evolution/epochs/epoch-002/receipts/selfhost_bootstrap.receipt.json",
        "evolution/epochs/epoch-002/receipts/total_showcase_bfc.receipt.json",
        "genes/prelude.fixed_point/gene.json",
        "genes/prelude.fixed_point/fixed_point.wire.json",
        "genes/prelude.math_ext/gene.json",
        "genes/tactic.tuple_bound_sampling/gene.json",
        "genes/tactic.tuple_scalarize/gene.json",
        "genes/wire.tuple_unpack/gene.json",
        "genes/wire.type_aliases/gene.json",
        "examples/core.wire.json",
        "examples/io.wire.json",
        "examples/holes.wire.json",
        "examples/raytracer.wire.json",
        "examples/selfhost.wire.json",
        "examples/fill-factorial-hole.patch.json",
    ] {
        serde_json::from_slice::<Value>(
            &std::fs::read(root().join(json_path)).expect("read JSON artifact"),
        )
        .unwrap_or_else(|e| panic!("invalid JSON in {json_path}: {e}"));
    }
}
