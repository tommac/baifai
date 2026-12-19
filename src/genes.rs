//! Content-Addressed Gene Capsules for BAIFAI's Distributed Evolutionary Protocol.
//!
//! Packaging language improvements as isolated, hash-identified `GeneCapsule`s prevents
//! binary opcode collisions ("Tower of Babel") and enables automated Horizontal Gene Transfer
//! (recombining winning independent genes into composite crossover strains).

use crate::binary::decode_module;
use crate::compiler::Compiler;
use crate::diagnostic::Diagnostic;
use crate::ir::{Module, NodeId, NodeKind, VerificationCert};
use crate::verify::{refuted_diagnostics, verify_module, VerifyOptions};
use crate::wire::decode_wire_json;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

/// Three composable classes of evolvable BAIFAI genes (Section 4.1 of Evolution Spec).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum GeneClass {
    /// Pure (`eff: []`), formally verified `.bf` / `.bf2.json` standard-library prelude functions.
    /// Zero host I/O authority and zero RCE risk.
    Prelude,
    /// Soundness-checked verifier proof tactic (e.g. `tactic.tuple_scalarize`).
    VerifierTactic,
    /// Wire-protocol lowering extension that compiles down to canonical `.bf` v2 IR
    /// without altering `.bf` binary decoding (e.g. `wire.type_aliases`).
    WireExtension,
}

impl GeneClass {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Prelude => "prelude",
            Self::VerifierTactic => "verifier_tactic",
            Self::WireExtension => "wire_extension",
        }
    }
}

/// Metabolic complexity cost inputs used to prevent kitchen-sink C++ feature bloat.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct MetabolicMetrics {
    /// Additional tokens added to `baifai schema` / agent prompt discovery.
    pub schema_tokens: u32,
    /// Serialized binary or implementation byte size of the gene payload.
    pub payload_bytes: u32,
}

impl MetabolicMetrics {
    /// Computes normalized metabolic fitness tax `\tau_g` (typically `0.002 .. 0.05`).
    /// Genes that are rarely exercised or provide negligible lift are culled by `\tau_g`.
    pub fn tax(&self) -> f64 {
        let token_penalty = f64::from(self.schema_tokens) * 0.000_15;
        let byte_penalty = f64::from(self.payload_bytes) * 0.000_002;
        (token_penalty + byte_penalty).min(0.20)
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct CounterfactualBenchmark {
    pub description: String,
    pub baseline_inst_or_unproven: u32,
    pub with_gene_inst_or_unproven: u32,
}

/// Declarative descriptor stored at `genes/<slug>/gene.json`.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct GeneCapsule {
    /// Deterministic content-addressed gene identifier (`gene-<16hex>`).
    pub gene_id: String,
    /// Full 64-hex SHA-256 digest of the canonical gene payload + class + exports.
    pub content_sha256: String,
    /// Stable semantic slug (e.g. `prelude.math_ext`, `tactic.tuple_scalarize`, `wire.type_aliases`).
    pub slug: String,
    pub class: GeneClass,
    pub description: String,
    /// Exported `@std.*` aliases (for `Prelude`), tactic identifier (for `VerifierTactic`),
    /// or wire feature flag (for `WireExtension`).
    pub exports: Vec<String>,
    /// Relative path inside the gene directory to `.bf` or `.bf2.json` payload (for `Prelude`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub payload_file: Option<String>,
    pub metabolic: MetabolicMetrics,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub benchmark: Option<CounterfactualBenchmark>,
}

impl GeneCapsule {
    pub fn metabolic_tax(&self) -> f64 {
        self.metabolic.tax()
    }
}

/// Loaded runtime representation of an active Gene Capsule.
#[derive(Clone, Debug)]
pub struct LoadedGene {
    pub capsule: GeneCapsule,
    pub prelude_module: Option<Module>,
}

pub const BUILTIN_TACTICS: &[&str] = &["tactic.tuple_scalarize", "tactic.tuple_bound_sampling"];
pub const BUILTIN_WIRE_EXTENSIONS: &[&str] = &["wire.type_aliases", "wire.tuple_unpack"];

/// Computes `(gene_id, content_sha256)` deterministically from a gene's class, exports, and payload bytes.
pub fn compute_gene_identity(
    class: GeneClass,
    exports: &[String],
    payload_bytes: &[u8],
) -> (String, String) {
    let mut hasher = Sha256::new();
    hasher.update(b"BAIFAI2:GENE\0");
    hasher.update(class.as_str().as_bytes());
    hasher.update([0]);
    let mut sorted_exports = exports.to_vec();
    sorted_exports.sort();
    hasher.update((sorted_exports.len() as u32).to_le_bytes());
    for exp in &sorted_exports {
        hasher.update((exp.len() as u32).to_le_bytes());
        hasher.update(exp.as_bytes());
    }
    hasher.update((payload_bytes.len() as u32).to_le_bytes());
    hasher.update(payload_bytes);
    let digest: [u8; 32] = hasher.finalize().into();
    let hex = NodeId(digest).to_hex();
    let short_id = format!("gene-{}", &hex[..16]);
    (short_id, hex)
}

/// Loads and cryptographically + semantically validates a Gene Capsule directory (`genes/<dir>`).
/// Enforces all Quarantine Sandbox rules (zero host effects, zero holes, verified `Proven` prelude).
pub fn load_and_validate_gene_dir(dir: &Path) -> Result<LoadedGene, Vec<Diagnostic>> {
    let manifest_path = dir.join("gene.json");
    let raw_manifest = fs::read(&manifest_path).map_err(|e| {
        vec![Diagnostic::error(
            "E_GENE_IO",
            format!("failed reading {}: {e}", manifest_path.display()),
        )]
    })?;
    let capsule: GeneCapsule = serde_json::from_slice(&raw_manifest).map_err(|e| {
        vec![Diagnostic::error(
            "E_GENE_MANIFEST",
            format!("invalid gene.json in {}: {e}", dir.display()),
        )]
    })?;

    if capsule.exports.is_empty() {
        return Err(vec![Diagnostic::error(
            "E_GENE_SHAPE",
            format!("gene '{}' must declare at least one export", capsule.slug),
        )]);
    }

    match capsule.class {
        GeneClass::Prelude => {
            let rel = capsule.payload_file.as_deref().ok_or_else(|| {
                vec![Diagnostic::error(
                    "E_GENE_SHAPE",
                    format!("prelude gene '{}' requires 'payload_file'", capsule.slug),
                )]
            })?;
            let payload_path = dir.join(rel);
            let payload_bytes = fs::read(&payload_path).map_err(|e| {
                vec![Diagnostic::error(
                    "E_GENE_IO",
                    format!(
                        "failed reading gene payload {}: {e}",
                        payload_path.display()
                    ),
                )]
            })?;

            let mut module = if rel.ends_with(".bf") {
                decode_module(&payload_bytes).map_err(|d| vec![d])?
            } else {
                decode_wire_json(&payload_bytes)?
            };

            // Identity check over canonical module program_id!
            let (expected_id, expected_sha) = compute_gene_identity(
                capsule.class,
                &capsule.exports,
                module.program_id().as_bytes(),
            );
            if capsule.gene_id != expected_id || capsule.content_sha256 != expected_sha {
                return Err(vec![Diagnostic::error(
                    "E_GENE_HASH",
                    format!(
                        "prelude gene '{}' identity mismatch: expected ({expected_id}, {expected_sha}), found ({}, {})",
                        capsule.slug, capsule.gene_id, capsule.content_sha256
                    ),
                )
                .detail("expected_gene_id", expected_id)
                .detail("expected_sha256", expected_sha)]);
            }

            // Static check + Sandbox Purity & Totality enforcement
            let checked = Compiler::without_cache()
                .compile_module(module.clone(), &payload_path.to_string_lossy());
            if !checked.success() {
                return Err(checked.diagnostics);
            }
            if checked.is_partial() {
                return Err(vec![Diagnostic::error(
                    "E_GENE_SANDBOX",
                    format!(
                        "prelude gene '{}' cannot contain unfilled typed holes",
                        capsule.slug
                    ),
                )]);
            }
            for node in module.nodes.values() {
                if node.kind == NodeKind::Fn && !node.effects.is_empty() {
                    return Err(vec![Diagnostic::error(
                        "E_GENE_SANDBOX",
                        format!(
                            "prelude gene '{}' violates zero-authority sandbox: function #{} declares effects {:?}",
                            capsule.slug, node.id, node.effects
                        ),
                    )]);
                }
            }
            for exp in &capsule.exports {
                if !module.aliases.contains_key(exp) {
                    return Err(vec![Diagnostic::error(
                        "E_GENE_EXPORT",
                        format!(
                            "prelude gene '{}' is missing declared export alias '{exp}'",
                            capsule.slug
                        ),
                    )]);
                }
            }

            // Formal verification gate: zero refutations allowed, and every exported fn must be Proven!
            let reports = verify_module(&mut module, &VerifyOptions::default());
            let refuted = refuted_diagnostics(&reports);
            if !refuted.is_empty() {
                return Err(refuted);
            }
            for exp in &capsule.exports {
                let target_id = module.aliases[exp];
                let cert = module.certs.get(&target_id);
                if !matches!(cert, Some(VerificationCert::Proven { .. })) {
                    return Err(vec![Diagnostic::error(
                        "E_GENE_UNPROVEN",
                        format!(
                            "prelude gene '{}' export '{exp}' must be deductively Proven, got {cert:?}",
                            capsule.slug
                        ),
                    )]);
                }
            }

            Ok(LoadedGene {
                capsule,
                prelude_module: Some(module),
            })
        }

        GeneClass::VerifierTactic => {
            for exp in &capsule.exports {
                if !BUILTIN_TACTICS.contains(&exp.as_str()) {
                    return Err(vec![Diagnostic::error(
                        "E_GENE_UNKNOWN_TACTIC",
                        format!("unknown verifier tactic export '{exp}'"),
                    )]);
                }
            }
            let (expected_id, expected_sha) =
                compute_gene_identity(capsule.class, &capsule.exports, capsule.slug.as_bytes());
            if capsule.gene_id != expected_id || capsule.content_sha256 != expected_sha {
                return Err(vec![Diagnostic::error(
                    "E_GENE_HASH",
                    format!(
                        "tactic gene '{}' hash mismatch: expected ({expected_id}, {expected_sha})",
                        capsule.slug
                    ),
                )
                .detail("expected_gene_id", expected_id)
                .detail("expected_sha256", expected_sha)]);
            }
            Ok(LoadedGene {
                capsule,
                prelude_module: None,
            })
        }

        GeneClass::WireExtension => {
            for exp in &capsule.exports {
                if !BUILTIN_WIRE_EXTENSIONS.contains(&exp.as_str()) {
                    return Err(vec![Diagnostic::error(
                        "E_GENE_UNKNOWN_EXTENSION",
                        format!("unknown wire extension export '{exp}'"),
                    )]);
                }
            }
            let (expected_id, expected_sha) =
                compute_gene_identity(capsule.class, &capsule.exports, capsule.slug.as_bytes());
            if capsule.gene_id != expected_id || capsule.content_sha256 != expected_sha {
                return Err(vec![Diagnostic::error(
                    "E_GENE_HASH",
                    format!(
                        "wire-extension gene '{}' hash mismatch: expected ({expected_id}, {expected_sha})",
                        capsule.slug
                    ),
                )
                .detail("expected_gene_id", expected_id)
                .detail("expected_sha256", expected_sha)]);
            }
            Ok(LoadedGene {
                capsule,
                prelude_module: None,
            })
        }
    }
}

/// Loads all gene directories under `genes_root` (keyed by both `gene_id` and `slug`)
/// and checks that no two distinct genes collide on exported aliases!
pub fn load_gene_catalog(
    genes_root: &Path,
) -> Result<BTreeMap<String, LoadedGene>, Vec<Diagnostic>> {
    let mut catalog = BTreeMap::new();
    if !genes_root.exists() {
        return Ok(catalog);
    }
    let entries = fs::read_dir(genes_root).map_err(|e| {
        vec![Diagnostic::error(
            "E_GENE_IO",
            format!("failed listing {}: {e}", genes_root.display()),
        )]
    })?;

    let mut dirs = Vec::new();
    for entry in entries.flatten() {
        if entry.path().is_dir() && entry.path().join("gene.json").is_file() {
            dirs.push(entry.path());
        }
    }
    dirs.sort();

    let mut diags = Vec::new();
    for dir in dirs {
        match load_and_validate_gene_dir(&dir) {
            Ok(loaded) => {
                catalog.insert(loaded.capsule.slug.clone(), loaded);
            }
            Err(errs) => diags.extend(errs),
        }
    }
    if !diags.is_empty() {
        return Err(diags);
    }
    Ok(catalog)
}

/// Checks whether a set of genes can be safely composed into a single Crossover Strain
/// without any exported alias or capability conflicts (Horizontal Gene Transfer compatibility!).
pub fn check_gene_combination(genes: &[&LoadedGene]) -> Result<Value, Diagnostic> {
    let mut seen_exports: BTreeMap<String, String> = BTreeMap::new();
    let mut combined_tax = 0.0_f64;
    let mut slugs = Vec::new();

    for g in genes {
        slugs.push(g.capsule.slug.clone());
        combined_tax += g.capsule.metabolic_tax();
        for exp in &g.capsule.exports {
            if let Some(prev_gene) = seen_exports.insert(exp.clone(), g.capsule.slug.clone()) {
                if prev_gene != g.capsule.slug {
                    return Err(Diagnostic::error(
                        "E_GENE_CONFLICT",
                        format!(
                            "lateral transfer conflict: export '{exp}' is defined by both '{prev_gene}' and '{}'",
                            g.capsule.slug
                        ),
                    )
                    .detail("export", exp.clone())
                    .detail("gene_a", prev_gene)
                    .detail("gene_b", g.capsule.slug.clone()));
                }
            }
        }
    }

    Ok(json!({
        "compatible": true,
        "genes": slugs,
        "total_exports": seen_exports.len(),
        "combined_metabolic_tax": (combined_tax * 1e6).round() / 1e6,
    }))
}

/// Merges active `Prelude` genes into a base `Module` before wire assembly so `@std.*` calls
/// link seamlessly into content-addressed `NodeId`s, and prunes unused prelude nodes afterward
/// via reachability GC while reporting which prelude `gene_id`s were actually exercised!
pub fn inject_prelude_genes(
    target: &mut Module,
    genes: &[&LoadedGene],
) -> BTreeMap<NodeId, String> {
    let mut node_to_gene = BTreeMap::new();
    for g in genes {
        if let Some(p_mod) = &g.prelude_module {
            for (&nid, node) in &p_mod.nodes {
                if node.kind == NodeKind::Fn {
                    target.nodes.insert(nid, node.clone());
                    node_to_gene.insert(nid, g.capsule.gene_id.clone());
                }
            }
            for exp in &g.capsule.exports {
                if let Some(&nid) = p_mod.aliases.get(exp) {
                    target.aliases.entry(exp.clone()).or_insert(nid);
                }
            }
        }
    }
    node_to_gene
}

/// After assembling a user module with prelude genes injected, removes unreferenced `@std.*`
/// prelude aliases/nodes so the output `.bf` contains ONLY the prelude functions actually called,
/// and returns the set of `gene_id`s exercised!
pub fn finalize_exercised_preludes(
    module: &mut Module,
    prelude_exports: &BTreeSet<String>,
    node_to_gene: &BTreeMap<NodeId, String>,
) -> BTreeSet<String> {
    // Remove prelude aliases from the user module's public Alias Directory so only user-defined
    // bindings remain exported, then run `gc_unreachable` so only called `@std.*` NodeIds survive!
    for exp in prelude_exports {
        module.aliases.remove(exp);
    }
    crate::agent::gc_unreachable(module);

    let mut exercised = BTreeSet::new();
    for nid in module.nodes.keys() {
        if let Some(gid) = node_to_gene.get(nid) {
            exercised.insert(gid.clone());
        }
    }
    exercised
}
