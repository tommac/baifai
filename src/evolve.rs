//! BAIFAI Distributed Evolutionary Protocol Engine (`baifai sync` & `baifai evolve`).
//!
//! Enforces strict cryptographic and structural supply-chain boundaries:
//! 1. **RFC 8032 Ed25519 Signed & Hash-Chained `PopulationManifest`** (`prev_manifest_sha256` ->
//!    `manifest_sha256` + root-of-trust signatures + pinned `GeneCatalogEntry.content_sha256`).
//! 2. **Safety-Clamped Thompson Sampling** with constitutional `safety_floor >= 0.50` and
//!    quorum-locked `GraduationPolicy`.
//! 3. **Cryptographically Signed & Soundness-Verified `EvolutionReceipt`s** with Disjoint-Set
//!    Union-Find Anti-Sybil identity collapse across `(submitter_id, pubkey, github_actor)`,
//!    quadratic $\min(W_{\max}, \sqrt{k})$ vote capping, and multi-identity anti-griefing guards.
//! 4. **Horizontal Gene Transfer (Lateral Recombination)** across zero-conflict `GeneCapsule`s.
//! 5. **Constitutional Quarantine & PR Structural Boundary Gate** (`#![forbid(unsafe_code)]`,
//!    `Cargo.toml` allowlist & `build.rs` ban, compiler module host-capability sandbox,
//!    PR branch/path isolation, signed ledger audit, and golden `.bf` formal replay).

use crate::binary::{atomic_write_bytes, decode_module};
use crate::compiler::Compiler;
use crate::crypto::{
    ed25519_public_key, hex_encode, pubkey_fingerprint, sign_domain_message,
    verify_domain_signature, Ed25519SignatureEntry,
};
use crate::diagnostic::Diagnostic;
use crate::genes::{check_gene_combination, load_gene_catalog, GeneCapsule, GeneClass, LoadedGene};
use crate::ir::{NodeId, NodeKind, VerificationCert};
use crate::verify::{refuted_diagnostics, verify_module, VerifyOptions};
use crate::vm::VmConfig;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

pub const POPULATION_SCHEMA_VERSION: u32 = 1;
pub const RECEIPT_VERSION: u32 = 1;
pub const GENESIS_HASH_HEX: &str =
    "0000000000000000000000000000000000000000000000000000000000000000";

const UTILITY_EFFICIENCY_LAMBDA: f64 = 0.25;
const MAX_IDENTITY_EPOCH_WEIGHT: f64 = 5.0;

/// Constitutional allowlist of Cargo dependencies permitted in `Cargo.toml`.
pub const CONSTITUTIONAL_CRATE_ALLOWLIST: &[&str] = &["clap", "serde", "serde_json", "sha2"];

/// Sandboxed core Rust modules forbidden from invoking OS subprocesses (`process::Command`),
/// opening network sockets (`std::net`), or declaring `extern` FFI blocks.
pub const SANDBOXED_CORE_MODULES: &[&str] = &[
    "agent.rs",
    "benchmark.rs",
    "bf2p.rs",
    "binary.rs",
    "bindgen.rs",
    "cache.rs",
    "check.rs",
    "compact.rs",
    "compiler.rs",
    "crypto.rs",
    "diagnostic.rs",
    "genes.rs",
    "hash.rs",
    "holes.rs",
    "ir.rs",
    "lib.rs",
    "serve.rs",
    "source.rs",
    "selfhost.rs",
    "vm.rs",
    "wire.rs",
];

/// Constitutional files that no automated evolutionary branch (`gene/*`, `receipt/*`,
/// `strain/*`, `epoch/*`, `recombine/*`) is ever permitted to modify.
pub const CONSTITUTIONAL_PROTECTED_PREFIXES: &[&str] = &[
    "Cargo.toml",
    "Cargo.lock",
    "build.rs",
    ".github/",
    "src/",
    "compiler/",
    "tests/",
    "schemas/",
];

fn default_genesis_hash() -> String {
    GENESIS_HASH_HEX.to_owned()
}

fn default_true() -> bool {
    true
}

// ============================================================================
// 1. Signed & Hash-Chained Population Ledger (`evolution/population.json`)
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum StrainStatus {
    Champion,
    Active,
    Graduated,
    Extinct,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct GraduationPolicy {
    pub min_trials: u64,
    pub min_distinct_identities: usize,
    pub min_win_prob: f64,
    pub max_regression_rate: f64,
}

impl Default for GraduationPolicy {
    fn default() -> Self {
        Self {
            min_trials: 50,
            min_distinct_identities: 10,
            min_win_prob: 0.99,
            max_regression_rate: 0.02,
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct StrainPosterior {
    pub alpha: f64,
    pub beta: f64,
    /// Normalized continuous efficiency lift `\Delta E_s` in `[-1.0, +1.0]`.
    pub efficiency_ema: f64,
    /// Sum of metabolic complexity taxes `\tau_g` for all genes in this strain.
    pub metabolic_tax: f64,
    pub raw_trials: u64,
    pub effective_trials: f64,
    pub distinct_identities: usize,
    pub regression_rate: f64,
}

impl StrainPosterior {
    pub fn exploratory(metabolic_tax: f64) -> Self {
        Self {
            alpha: 2.0,
            beta: 1.0,
            efficiency_ema: 0.0,
            metabolic_tax,
            raw_trials: 0,
            effective_trials: 0.0,
            distinct_identities: 0,
            regression_rate: 0.0,
        }
    }

    pub fn champion_default() -> Self {
        Self {
            alpha: 40.0,
            beta: 2.0,
            efficiency_ema: 0.0,
            metabolic_tax: 0.0,
            raw_trials: 40,
            effective_trials: 40.0,
            distinct_identities: 20,
            regression_rate: 0.0,
        }
    }

    pub fn mean_reliability(&self) -> f64 {
        self.alpha / (self.alpha + self.beta).max(1e-9)
    }

    pub fn mean_utility(&self) -> f64 {
        self.mean_reliability() + UTILITY_EFFICIENCY_LAMBDA * self.efficiency_ema
            - self.metabolic_tax
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct StrainArtifact {
    pub release_tag: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub binary_sha256: Option<String>,
    #[serde(default = "default_true")]
    pub attestation_required: bool,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct StrainRecord {
    pub strain_id: String,
    pub base_version: String,
    pub genes: Vec<String>,
    pub status: StrainStatus,
    pub posterior: StrainPosterior,
    pub artifact: StrainArtifact,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct GeneCatalogEntry {
    pub gene_id: String,
    pub slug: String,
    pub class: GeneClass,
    pub metabolic_tax: f64,
    pub content_sha256: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PopulationManifest {
    pub schema_version: u32,
    pub epoch: u64,
    /// Hash-chain link to the prior epoch's `manifest_sha256` (`00..00` at genesis).
    #[serde(default = "default_genesis_hash")]
    pub prev_manifest_sha256: String,
    /// Canonical SHA-256 digest of this manifest's full state (excluding `manifest_sha256` and `signatures`).
    #[serde(default)]
    pub manifest_sha256: String,
    pub repository: String,
    pub champion_strain_id: String,
    /// Minimum selection probability guaranteed to the incumbent Champion (`0.75` default; constitutional floor `0.50`).
    pub safety_floor: f64,
    /// When `true`, `score_epoch` rejects any `EvolutionReceipt` lacking a valid Ed25519 voter signature.
    #[serde(default)]
    pub require_signed_receipts: bool,
    pub graduation_policy: GraduationPolicy,
    /// Trusted authority Ed25519 public keys (`key_id` -> 64-hex 32-byte public key).
    #[serde(default)]
    pub trusted_root_pubkeys: BTreeMap<String, String>,
    pub genes: BTreeMap<String, GeneCatalogEntry>,
    pub strains: BTreeMap<String, StrainRecord>,
    /// Part of the signed state once populated. Omit for compatibility with
    /// earlier, already signed manifests. Receipts have no epoch in their ID.
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub scored_receipt_ids: BTreeSet<String>,
    /// Root-of-trust Ed25519 signatures over `("BAIFAI2:POPULATION_MANIFEST", manifest_sha256)`.
    #[serde(default)]
    pub signatures: Vec<Ed25519SignatureEntry>,
}

impl PopulationManifest {
    pub fn load(path: &Path) -> Result<Self, Diagnostic> {
        let bytes = fs::read(path).map_err(|e| {
            Diagnostic::error(
                "E_EVOLVE_IO",
                format!("failed reading {}: {e}", path.display()),
            )
        })?;
        let manifest: Self = serde_json::from_slice(&bytes).map_err(|e| {
            Diagnostic::error("E_EVOLVE_SCHEMA", format!("invalid population.json: {e}"))
        })?;
        if manifest.schema_version != POPULATION_SCHEMA_VERSION {
            return Err(Diagnostic::error(
                "E_EVOLVE_VERSION",
                format!(
                    "unsupported population schema {}; expected {POPULATION_SCHEMA_VERSION}",
                    manifest.schema_version
                ),
            ));
        }
        if !manifest.strains.contains_key(&manifest.champion_strain_id) {
            return Err(Diagnostic::error(
                "E_EVOLVE_SHAPE",
                format!(
                    "champion_strain_id '{}' is missing from strains map",
                    manifest.champion_strain_id
                ),
            ));
        }
        if !manifest.manifest_sha256.is_empty() {
            let expected = manifest.compute_canonical_sha256();
            if manifest.manifest_sha256 != expected {
                return Err(Diagnostic::error(
                    "E_SUPPLY_CHAIN_TAMPERED_MANIFEST",
                    format!(
                        "population.json digest mismatch: declared '{}', computed '{expected}'",
                        manifest.manifest_sha256
                    ),
                ));
            }
        }
        if !manifest.signatures.is_empty() {
            if let Err(errs) = manifest.verify_integrity(None, None, true) {
                return Err(errs.into_iter().next().unwrap());
            }
        }
        Ok(manifest)
    }

    pub fn save(&self, path: &Path) -> Result<(), Diagnostic> {
        let pass1 = serde_json::to_vec(self)
            .map_err(|e| Diagnostic::error("E_EVOLVE_ENCODE", e.to_string()))?;
        let normalized: Self = serde_json::from_slice(&pass1)
            .map_err(|e| Diagnostic::error("E_EVOLVE_ENCODE", e.to_string()))?;
        let mut bytes = serde_json::to_vec_pretty(&normalized)
            .map_err(|e| Diagnostic::error("E_EVOLVE_ENCODE", e.to_string()))?;
        bytes.push(b'\n');
        atomic_write_bytes(path, &bytes)
    }

    /// Computes the deterministic SHA-256 state digest over the entire population ledger
    /// (with `manifest_sha256` and `signatures` zeroed out, normalized through JSON round-trip
    /// so in-memory `f64` updates and parsed `population.json` values hash bit-identically).
    pub fn compute_canonical_sha256(&self) -> String {
        let mut cleaned = self.clone();
        cleaned.manifest_sha256.clear();
        cleaned.signatures.clear();
        let pass1 = serde_json::to_vec(&cleaned).expect("PopulationManifest JSON pass1");
        let normalized: Self =
            serde_json::from_slice(&pass1).expect("PopulationManifest JSON normalize");
        let canonical_bytes =
            serde_json::to_vec(&normalized).expect("PopulationManifest canonical JSON");
        let mut hasher = Sha256::new();
        hasher.update(b"BAIFAI2:POPULATION_STATE\0");
        hasher.update(&canonical_bytes);
        let digest: [u8; 32] = hasher.finalize().into();
        NodeId(digest).to_hex()
    }

    /// Advances the hash chain after an authorized mutation (`score_epoch` / `recombine_population`),
    /// clearing stale signatures until re-signed by a trusted authority key.
    pub fn reseal_unsigned(&mut self, prior_sha: Option<String>) {
        if let Some(prev) = prior_sha.filter(|s| !s.is_empty()) {
            self.prev_manifest_sha256 = prev;
        } else if self.prev_manifest_sha256.is_empty() {
            self.prev_manifest_sha256 = GENESIS_HASH_HEX.to_owned();
        }
        self.signatures.clear();
        self.manifest_sha256 = self.compute_canonical_sha256();
    }

    /// Computes `manifest_sha256` and attaches an RFC 8032 Ed25519 signature.
    pub fn sign_with_seed(&mut self, seed: &[u8; 32], register_as_trusted_root: bool) {
        if register_as_trusted_root {
            let pubkey = ed25519_public_key(seed);
            let kid = pubkey_fingerprint(&pubkey);
            self.trusted_root_pubkeys.insert(kid, hex_encode(&pubkey));
        }
        if self.prev_manifest_sha256.is_empty() {
            self.prev_manifest_sha256 = GENESIS_HASH_HEX.to_owned();
        }
        self.manifest_sha256 = self.compute_canonical_sha256();
        let entry = sign_domain_message(
            seed,
            b"BAIFAI2:POPULATION_MANIFEST",
            self.manifest_sha256.as_bytes(),
        );
        self.signatures.retain(|s| s.key_id != entry.key_id);
        self.signatures.push(entry);
    }

    /// Verifies constitutional invariants, hash-chain digest, Ed25519 root-of-trust signatures,
    /// and byte-for-byte `content_sha256` agreement with every on-disk Gene Capsule!
    pub fn verify_integrity(
        &self,
        genes_catalog: Option<&BTreeMap<String, LoadedGene>>,
        pinned_root_pubkey_hex: Option<&str>,
        require_signature: bool,
    ) -> Result<(), Vec<Diagnostic>> {
        let mut diags = Vec::new();

        // 1. Constitutional safety & quorum bounds (prevents governance parameter tampering)
        if !(0.50..=1.0).contains(&self.safety_floor) {
            diags.push(Diagnostic::error(
                "E_SUPPLY_CHAIN_SAFETY_FLOOR",
                format!(
                    "constitutional violation: safety_floor ({}) must be in [0.50, 1.0]",
                    self.safety_floor
                ),
            ));
        }
        if self.graduation_policy.min_trials < 10
            || self.graduation_policy.min_distinct_identities < 3
            || self.graduation_policy.min_win_prob < 0.90
            || self.graduation_policy.max_regression_rate > 0.10
        {
            diags.push(Diagnostic::error(
                "E_SUPPLY_CHAIN_QUORUM_WEAKENED",
                "constitutional violation: graduation_policy falls below minimum anti-takeover thresholds",
            ));
        }
        if NodeId::from_hex(&self.prev_manifest_sha256).is_err() {
            diags.push(Diagnostic::error(
                "E_SUPPLY_CHAIN_HASH_CHAIN",
                format!(
                    "prev_manifest_sha256 '{}' is not a valid 64-hex SHA-256 link",
                    self.prev_manifest_sha256
                ),
            ));
        }

        // 2. Canonical state digest verification
        let expected_sha = self.compute_canonical_sha256();
        if self.manifest_sha256.is_empty() {
            if require_signature || !self.signatures.is_empty() {
                diags.push(Diagnostic::error(
                    "E_SUPPLY_CHAIN_UNSIGNED_MANIFEST",
                    "population manifest is missing manifest_sha256",
                ));
            }
        } else if self.manifest_sha256 != expected_sha {
            diags.push(Diagnostic::error(
                "E_SUPPLY_CHAIN_TAMPERED_MANIFEST",
                format!(
                    "population manifest tampered: declared sha256 '{}', computed '{expected_sha}'",
                    self.manifest_sha256
                ),
            ));
        }

        // 3. Ed25519 signature verification against trusted root public keys & optional CLI trust pin
        let must_check_sigs =
            require_signature || !self.signatures.is_empty() || pinned_root_pubkey_hex.is_some();
        if must_check_sigs {
            if self.signatures.is_empty() {
                diags.push(Diagnostic::error(
                    "E_SUPPLY_CHAIN_UNSIGNED_MANIFEST",
                    "population manifest carries no Ed25519 root-of-trust signatures",
                ));
            } else {
                let mut trusted_valid_signers = 0usize;
                let mut pinned_matched = false;
                for sig in &self.signatures {
                    match verify_domain_signature(
                        sig,
                        b"BAIFAI2:POPULATION_MANIFEST",
                        self.manifest_sha256.as_bytes(),
                    ) {
                        Ok(pk_bytes) => {
                            let pk_hex = hex_encode(&pk_bytes);
                            if let Some(trusted_hex) = self.trusted_root_pubkeys.get(&sig.key_id) {
                                if trusted_hex.eq_ignore_ascii_case(&pk_hex) {
                                    trusted_valid_signers += 1;
                                } else {
                                    diags.push(Diagnostic::error(
                                        "E_SUPPLY_CHAIN_KEY_MISMATCH",
                                        format!(
                                            "signer '{}' pubkey does not match trusted_root_pubkeys entry",
                                            sig.key_id
                                        ),
                                    ));
                                }
                            }
                            if let Some(pin) = pinned_root_pubkey_hex {
                                if pin.trim().eq_ignore_ascii_case(&pk_hex) {
                                    pinned_matched = true;
                                }
                            }
                        }
                        Err(d) => diags.push(d),
                    }
                }
                if trusted_valid_signers == 0 {
                    diags.push(Diagnostic::error(
                        "E_SUPPLY_CHAIN_UNTRUSTED_SIGNER",
                        "no valid Ed25519 signature on population manifest belongs to trusted_root_pubkeys",
                    ));
                }
                if let Some(pin) = pinned_root_pubkey_hex {
                    if !pinned_matched {
                        diags.push(Diagnostic::error(
                            "E_SUPPLY_CHAIN_PIN_MISMATCH",
                            format!(
                                "population manifest is not signed by pinned root public key '{pin}'"
                            ),
                        ));
                    }
                }
            }
        }

        // 4. Referential & cryptographic pinning between signed manifest and on-disk Gene Capsules
        for (sid, strain) in &self.strains {
            for gslug in &strain.genes {
                if !self.genes.contains_key(gslug) {
                    diags.push(Diagnostic::error(
                        "E_SUPPLY_CHAIN_UNREGISTERED_GENE",
                        format!(
                            "strain '{sid}' references gene '{gslug}' missing from signed manifest catalog"
                        ),
                    ));
                }
            }
        }
        if let Some(catalog) = genes_catalog {
            for (slug, entry) in &self.genes {
                match catalog.get(slug) {
                    None => diags.push(Diagnostic::error(
                        "E_SUPPLY_CHAIN_MISSING_GENE",
                        format!("signed manifest gene '{slug}' is missing from genes/ directory"),
                    )),
                    Some(loaded) => {
                        if loaded.capsule.gene_id != entry.gene_id
                            || loaded.capsule.content_sha256 != entry.content_sha256
                            || loaded.capsule.class != entry.class
                        {
                            diags.push(Diagnostic::error(
                                "E_SUPPLY_CHAIN_GENE_TAMPERED",
                                format!(
                                    "on-disk gene '{slug}' ({}, {}) does not match signed manifest pin ({}, {})",
                                    loaded.capsule.gene_id,
                                    loaded.capsule.content_sha256,
                                    entry.gene_id,
                                    entry.content_sha256
                                ),
                            ));
                        }
                    }
                }
            }
        }

        if diags.is_empty() {
            Ok(())
        } else {
            Err(diags)
        }
    }

    pub fn selectable_strains(&self) -> Vec<&StrainRecord> {
        self.strains
            .values()
            .filter(|s| matches!(s.status, StrainStatus::Champion | StrainStatus::Active))
            .collect()
    }
}

// ============================================================================
// 2. Safety-Clamped Thompson Sampling (Marsaglia-Tsang Beta/Gamma Sampler)
// ============================================================================

#[derive(Clone, Debug)]
pub struct Rng64(u64);

impl Rng64 {
    pub fn new(seed: u64) -> Self {
        Self(if seed == 0 {
            0x9e37_79b9_7f4a_7c15
        } else {
            seed
        })
    }

    pub fn from_entropy() -> Self {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos() as u64)
            .unwrap_or(1);
        let pid = u64::from(std::process::id());
        Self::new(nanos ^ (pid.rotate_left(17)) ^ 0xd1b5_4a32_d192_ed03)
    }

    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    pub fn next_f64_open(&mut self) -> f64 {
        let u = (self.next_u64() >> 11) as f64 / ((1u64 << 53) as f64);
        u.clamp(1e-15, 1.0 - 1e-15)
    }

    pub fn next_normal(&mut self) -> f64 {
        let u1 = self.next_f64_open();
        let u2 = self.next_f64_open();
        (-2.0 * u1.ln()).sqrt() * (2.0 * std::f64::consts::PI * u2).cos()
    }

    pub fn next_gamma(&mut self, shape: f64) -> f64 {
        let alpha = shape.max(1e-3);
        if alpha < 1.0 {
            let u = self.next_f64_open();
            return self.next_gamma(alpha + 1.0) * u.powf(1.0 / alpha);
        }
        let d = alpha - 1.0 / 3.0;
        let c = 1.0 / (9.0 * d).sqrt();
        loop {
            let x = self.next_normal();
            let v_root = 1.0 + c * x;
            if v_root <= 0.0 {
                continue;
            }
            let v = v_root * v_root * v_root;
            let u = self.next_f64_open();
            if u < 1.0 - 0.0331 * (x * x) * (x * x) {
                return d * v;
            }
            if u.ln() < 0.5 * x * x + d * (1.0 - v + v.ln()) {
                return d * v;
            }
        }
    }

    pub fn next_beta(&mut self, alpha: f64, beta: f64) -> f64 {
        let x = self.next_gamma(alpha.max(1e-3));
        let y = self.next_gamma(beta.max(1e-3));
        if x + y <= 0.0 {
            0.5
        } else {
            (x / (x + y)).clamp(0.0, 1.0)
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SyncChannel {
    Stable,
    Adaptive,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ActiveStrainConfig {
    pub strain_id: String,
    pub channel: SyncChannel,
    pub active_genes: Vec<String>,
    /// Pinned `slug -> content_sha256` digests verified at `baifai sync` time so subsequent
    /// `assemble` / `verify` / `commit` calls reject any local tampering of `genes/`.
    #[serde(default)]
    pub pinned_gene_hashes: BTreeMap<String, String>,
    #[serde(default)]
    pub manifest_sha256: String,
    pub selection_reason: String,
}

pub fn sample_posterior_utility(p: &StrainPosterior, rng: &mut Rng64) -> f64 {
    let theta = rng.next_beta(p.alpha, p.beta);
    theta + UTILITY_EFFICIENCY_LAMBDA * p.efficiency_ema - p.metabolic_tax
}

/// Selects a strain using Safety-Clamped Thompson Sampling (guaranteed `>= 0.50` constitutional floor).
pub fn select_strain_thompson(
    manifest: &PopulationManifest,
    channel: SyncChannel,
    rng: &mut Rng64,
) -> ActiveStrainConfig {
    let champ = &manifest.strains[&manifest.champion_strain_id];
    let pin_hashes = |genes: &[String]| -> BTreeMap<String, String> {
        genes
            .iter()
            .filter_map(|slug| {
                manifest
                    .genes
                    .get(slug)
                    .map(|g| (slug.clone(), g.content_sha256.clone()))
            })
            .collect()
    };

    if channel == SyncChannel::Stable {
        return ActiveStrainConfig {
            strain_id: champ.strain_id.clone(),
            channel,
            pinned_gene_hashes: pin_hashes(&champ.genes),
            active_genes: champ.genes.clone(),
            manifest_sha256: manifest.manifest_sha256.clone(),
            selection_reason: "stable_channel_pinned_champion".to_owned(),
        };
    }

    // Constitutional clamp: never allow safety_floor below 0.50 even on malformed in-memory structs
    let floor = manifest.safety_floor.clamp(0.50, 1.0);
    let candidates = manifest.selectable_strains();
    if candidates.len() <= 1 || rng.next_f64_open() < floor {
        return ActiveStrainConfig {
            strain_id: champ.strain_id.clone(),
            channel,
            pinned_gene_hashes: pin_hashes(&champ.genes),
            active_genes: champ.genes.clone(),
            manifest_sha256: manifest.manifest_sha256.clone(),
            selection_reason: format!("safety_floor_champion(p_floor={floor:.2})"),
        };
    }

    let mut best = champ;
    let mut best_u = f64::NEG_INFINITY;
    for s in candidates {
        let u = sample_posterior_utility(&s.posterior, rng);
        if u > best_u {
            best_u = u;
            best = s;
        }
    }

    ActiveStrainConfig {
        strain_id: best.strain_id.clone(),
        channel,
        pinned_gene_hashes: pin_hashes(&best.genes),
        active_genes: best.genes.clone(),
        manifest_sha256: manifest.manifest_sha256.clone(),
        selection_reason: format!("thompson_posterior_argmax(u={best_u:.4})"),
    }
}

pub fn estimate_population_probabilities(
    manifest: &PopulationManifest,
    samples: usize,
    seed: u64,
) -> (BTreeMap<String, f64>, BTreeMap<String, f64>) {
    let mut rng = Rng64::new(seed);
    let n = samples.max(100);
    let mut selection_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut beat_champ_counts: BTreeMap<String, usize> = BTreeMap::new();

    let candidates = manifest.selectable_strains();
    let champ = &manifest.strains[&manifest.champion_strain_id];

    for _ in 0..n {
        let picked = select_strain_thompson(manifest, SyncChannel::Adaptive, &mut rng);
        *selection_counts.entry(picked.strain_id).or_insert(0) += 1;

        let u_champ = sample_posterior_utility(&champ.posterior, &mut rng);
        for s in &candidates {
            if s.strain_id == champ.strain_id {
                *beat_champ_counts.entry(s.strain_id.clone()).or_insert(0) += 1;
            } else {
                let u_s = sample_posterior_utility(&s.posterior, &mut rng);
                if u_s > u_champ {
                    *beat_champ_counts.entry(s.strain_id.clone()).or_insert(0) += 1;
                }
            }
        }
    }

    let shares = manifest
        .strains
        .keys()
        .map(|k| {
            let c = selection_counts.get(k).copied().unwrap_or(0);
            (k.clone(), (c as f64) / (n as f64))
        })
        .collect();
    let win_probs = manifest
        .strains
        .keys()
        .map(|k| {
            let c = beat_champ_counts.get(k).copied().unwrap_or(0);
            (k.clone(), (c as f64) / (n as f64))
        })
        .collect();
    (shares, win_probs)
}

// ============================================================================
// 3. Cryptographically Signed & Soundness-Checked Usage/Friction Receipts
// ============================================================================

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct SessionTelemetry {
    pub strain_id: String,
    pub active_genes: Vec<String>,
    pub genes_exercised: BTreeSet<String>,
    pub assemble_or_patch_attempts: u32,
    pub failed_check_attempts: u32,
    pub diagnostics_encountered: BTreeMap<String, u32>,
    pub counterexamples_caught_by_verify: u32,
    pub total_vm_steps: u64,
    pub wire_bytes_per_node_avg: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_program_id: Option<String>,
}

impl SessionTelemetry {
    pub fn load_or_init(session_path: &Path, strain_cfg: Option<&ActiveStrainConfig>) -> Self {
        if let Ok(bytes) = fs::read(session_path) {
            if let Ok(mut existing) = serde_json::from_slice::<Self>(&bytes) {
                if let Some(cfg) = strain_cfg {
                    if existing.strain_id.is_empty() {
                        existing.strain_id = cfg.strain_id.clone();
                        existing.active_genes = cfg.active_genes.clone();
                    }
                }
                return existing;
            }
        }
        Self {
            strain_id: strain_cfg
                .map(|c| c.strain_id.clone())
                .unwrap_or_else(|| "main@2.0.0".to_owned()),
            active_genes: strain_cfg
                .map(|c| c.active_genes.clone())
                .unwrap_or_default(),
            ..Self::default()
        }
    }

    pub fn save(&self, session_path: &Path) {
        if let Ok(mut bytes) = serde_json::to_vec_pretty(self) {
            bytes.push(b'\n');
            let _ = atomic_write_bytes(session_path, &bytes);
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct UsageProof {
    pub final_program_id: String,
    pub node_count: u32,
    pub fn_node_count: u32,
    pub verified_proven_nodes: u32,
    pub verified_bounded_nodes: u32,
    pub verified_refuted_nodes: u32,
    pub total_vm_steps: u64,
}

impl UsageProof {
    pub fn is_non_trivial(&self) -> bool {
        self.node_count >= 2 && (self.total_vm_steps >= 5 || self.verified_proven_nodes >= 1)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TaskFit {
    Optimal,
    MinorFriction,
    FrictionEncountered,
    RegressionOrDefect,
}

impl TaskFit {
    fn tag_byte(self) -> u8 {
        match self {
            Self::Optimal => 1,
            Self::MinorFriction => 2,
            Self::FrictionEncountered => 3,
            Self::RegressionOrDefect => 4,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct CounterfactualWitness {
    pub current_inst_count: u32,
    pub proposed_gene_name: String,
    pub proposed_signature: Value,
    pub projected_inst_count: u32,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct FrictionProposal {
    pub category: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub node_id: Option<String>,
    pub witness: CounterfactualWitness,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct FrictionAssessment {
    pub fit_for_task: TaskFit,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub friction_category: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub friction_node_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counterfactual: Option<CounterfactualWitness>,
    /// Additional structured feedback proposals from the same coding session so multi-finding
    /// runs (e.g. the 8-item 3D ray-tracer build) feed every observation into the loop!
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub additional_proposals: Vec<FrictionProposal>,
}

impl Default for FrictionAssessment {
    fn default() -> Self {
        Self {
            fit_for_task: TaskFit::Optimal,
            friction_category: None,
            friction_node_id: None,
            counterfactual: None,
            additional_proposals: Vec::new(),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct ReceiptTelemetry {
    pub assemble_or_patch_attempts: u32,
    pub failed_check_attempts: u32,
    pub counterexamples_caught_by_verify: u32,
    pub wire_bytes_per_node_avg: u32,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct EvolutionReceipt {
    pub receipt_version: u32,
    pub receipt_id: String,
    pub submitter_id: String,
    pub strain_id: String,
    pub genes_exercised: Vec<String>,
    pub usage_proof: UsageProof,
    pub session_telemetry: ReceiptTelemetry,
    pub assessment: FrictionAssessment,
    /// Detached/embedded Ed25519 voter signature over `("BAIFAI2:RECEIPT_SIG", receipt_id)`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub signature: Option<Ed25519SignatureEntry>,
    /// Out-of-band GitHub-authenticated actor attached by CI ingestion (`item.author.login`).
    /// Kept separate from `submitter_id` so the submitter's Ed25519 signature over `receipt_id`
    /// stays intact while Union-Find collapses all keys used by one GitHub account!
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub authenticated_github_actor: Option<String>,
}

fn hash_len_str(hasher: &mut Sha256, s: &str) {
    hasher.update((s.len() as u32).to_le_bytes());
    hasher.update(s.as_bytes());
}

fn hash_opt_str(hasher: &mut Sha256, opt: Option<&str>) {
    match opt {
        None => hasher.update([0u8]),
        Some(s) => {
            hasher.update([1u8]);
            hash_len_str(hasher, s);
        }
    }
}

impl EvolutionReceipt {
    /// Length-prefixed SHA-256 digest covering **100% of semantic fields** in the receipt
    /// (preventing post-signature tampering of `fit_for_task`, `genes_exercised`, or counters).
    pub fn compute_digest(&self) -> String {
        let mut hasher = Sha256::new();
        hasher.update(b"BAIFAI2:RECEIPT_V2\0");
        hasher.update(self.receipt_version.to_le_bytes());
        hash_len_str(&mut hasher, &self.submitter_id);
        hash_len_str(&mut hasher, &self.strain_id);

        hasher.update((self.genes_exercised.len() as u32).to_le_bytes());
        for g in &self.genes_exercised {
            hash_len_str(&mut hasher, g);
        }

        // Complete UsageProof
        hash_len_str(&mut hasher, &self.usage_proof.final_program_id);
        hasher.update(self.usage_proof.node_count.to_le_bytes());
        hasher.update(self.usage_proof.fn_node_count.to_le_bytes());
        hasher.update(self.usage_proof.verified_proven_nodes.to_le_bytes());
        hasher.update(self.usage_proof.verified_bounded_nodes.to_le_bytes());
        hasher.update(self.usage_proof.verified_refuted_nodes.to_le_bytes());
        hasher.update(self.usage_proof.total_vm_steps.to_le_bytes());

        // Complete ReceiptTelemetry
        hasher.update(
            self.session_telemetry
                .assemble_or_patch_attempts
                .to_le_bytes(),
        );
        hasher.update(self.session_telemetry.failed_check_attempts.to_le_bytes());
        hasher.update(
            self.session_telemetry
                .counterexamples_caught_by_verify
                .to_le_bytes(),
        );
        hasher.update(self.session_telemetry.wire_bytes_per_node_avg.to_le_bytes());

        // Complete FrictionAssessment + CounterfactualWitness
        hasher.update([self.assessment.fit_for_task.tag_byte()]);
        hash_opt_str(&mut hasher, self.assessment.friction_category.as_deref());
        hash_opt_str(&mut hasher, self.assessment.friction_node_id.as_deref());
        match &self.assessment.counterfactual {
            None => hasher.update([0u8]),
            Some(cf) => {
                hasher.update([1u8]);
                hasher.update(cf.current_inst_count.to_le_bytes());
                hash_len_str(&mut hasher, &cf.proposed_gene_name);
                let sig_json = serde_json::to_vec(&cf.proposed_signature).unwrap_or_default();
                hasher.update((sig_json.len() as u32).to_le_bytes());
                hasher.update(&sig_json);
                hasher.update(cf.projected_inst_count.to_le_bytes());
            }
        }
        if !self.assessment.additional_proposals.is_empty() {
            hasher.update((self.assessment.additional_proposals.len() as u32).to_le_bytes());
            for prop in &self.assessment.additional_proposals {
                hash_len_str(&mut hasher, &prop.category);
                hash_opt_str(&mut hasher, prop.node_id.as_deref());
                hasher.update(prop.witness.current_inst_count.to_le_bytes());
                hash_len_str(&mut hasher, &prop.witness.proposed_gene_name);
                let sig_json =
                    serde_json::to_vec(&prop.witness.proposed_signature).unwrap_or_default();
                hasher.update((sig_json.len() as u32).to_le_bytes());
                hasher.update(&sig_json);
                hasher.update(prop.witness.projected_inst_count.to_le_bytes());
            }
        }

        let d: [u8; 32] = hasher.finalize().into();
        NodeId(d).to_hex()
    }

    /// Recomputes `receipt_id` and signs it with the voter's 32-byte Ed25519 secret seed.
    pub fn sign_with_seed(&mut self, seed: &[u8; 32]) {
        self.receipt_id = self.compute_digest();
        self.signature = Some(sign_domain_message(
            seed,
            b"BAIFAI2:RECEIPT_SIG",
            self.receipt_id.as_bytes(),
        ));
    }

    /// Enforces cryptographic integrity, Ed25519 voter authentication, structural conservation
    /// laws on `UsageProof` / `ReceiptTelemetry`, and strain-gene membership boundaries!
    pub fn verify_cryptography_and_soundness(
        &self,
        manifest: &PopulationManifest,
        require_signature: bool,
    ) -> Result<(), Diagnostic> {
        self.verify_receipt_fields(require_signature)?;
        // Strain existence & exercised-gene authorization boundary
        let Some(strain) = manifest.strains.get(&self.strain_id) else {
            return Err(Diagnostic::error(
                "E_RECEIPT_UNKNOWN_STRAIN",
                format!(
                    "strain '{}' is not registered in population manifest",
                    self.strain_id
                ),
            ));
        };
        let allowed_gene_ids: BTreeSet<&str> = strain
            .genes
            .iter()
            .filter_map(|slug| manifest.genes.get(slug).map(|g| g.gene_id.as_str()))
            .collect();
        for gid in &self.genes_exercised {
            if !allowed_gene_ids.contains(gid.as_str()) {
                return Err(Diagnostic::error(
                    "E_RECEIPT_UNAUTHORIZED_GENE",
                    format!(
                        "receipt claims exercised gene '{gid}' which is not part of strain '{}'",
                        self.strain_id
                    ),
                ));
            }
        }
        Ok(())
    }

    // Drafts can be clustered before a population has been chosen. Validate every
    // field that is independent of the population, including any supplied signature.
    fn verify_receipt_fields(&self, require_signature: bool) -> Result<(), Diagnostic> {
        if self.receipt_version != RECEIPT_VERSION {
            return Err(Diagnostic::error(
                "E_RECEIPT_VERSION",
                format!(
                    "unsupported receipt_version {}; expected {RECEIPT_VERSION}",
                    self.receipt_version
                ),
            ));
        }
        if self.submitter_id.trim().is_empty() {
            return Err(Diagnostic::error(
                "E_RECEIPT_IDENTITY",
                "submitter_id must not be empty",
            ));
        }
        let expected_id = self.compute_digest();
        if self.receipt_id != expected_id {
            return Err(Diagnostic::error(
                "E_RECEIPT_TAMPERED",
                format!(
                    "receipt_id mismatch: declared '{}', computed '{expected_id}'",
                    self.receipt_id
                ),
            ));
        }
        if NodeId::from_hex(&self.usage_proof.final_program_id).is_err() {
            return Err(Diagnostic::error(
                "E_RECEIPT_PROGRAM_ID",
                format!(
                    "final_program_id '{}' is not a valid 64-hex SHA-256 digest",
                    self.usage_proof.final_program_id
                ),
            ));
        }

        // Structural conservation invariants (blocks fabricated telemetry counters)
        if self.usage_proof.fn_node_count > self.usage_proof.node_count {
            return Err(Diagnostic::error(
                "E_RECEIPT_IMPOSSIBLE_PROOF",
                format!(
                    "fn_node_count ({}) exceeds total node_count ({})",
                    self.usage_proof.fn_node_count, self.usage_proof.node_count
                ),
            ));
        }
        let cert_sum = u64::from(self.usage_proof.verified_proven_nodes)
            + u64::from(self.usage_proof.verified_bounded_nodes)
            + u64::from(self.usage_proof.verified_refuted_nodes);
        if cert_sum > u64::from(self.usage_proof.fn_node_count) {
            return Err(Diagnostic::error(
                "E_RECEIPT_IMPOSSIBLE_PROOF",
                format!(
                    "proven+bounded+refuted ({cert_sum}) exceeds fn_node_count ({})",
                    self.usage_proof.fn_node_count
                ),
            ));
        }
        if self.session_telemetry.assemble_or_patch_attempts == 0
            || self.session_telemetry.failed_check_attempts
                > self.session_telemetry.assemble_or_patch_attempts
        {
            return Err(Diagnostic::error(
                "E_RECEIPT_IMPOSSIBLE_TELEMETRY",
                "invalid failed_check_attempts / assemble_or_patch_attempts ratio",
            ));
        }
        if let Some(cf) = &self.assessment.counterfactual {
            if cf.projected_inst_count >= cf.current_inst_count {
                return Err(Diagnostic::error(
                    "E_RECEIPT_COUNTERFACTUAL",
                    "counterfactual projected_inst_count must be strictly less than current_inst_count",
                ));
            }
        }
        for prop in &self.assessment.additional_proposals {
            if prop.witness.projected_inst_count >= prop.witness.current_inst_count {
                return Err(Diagnostic::error(
                    "E_RECEIPT_COUNTERFACTUAL",
                    format!(
                        "additional proposal '{}' projected_inst_count must be strictly less than current_inst_count",
                        prop.witness.proposed_gene_name
                    ),
                ));
            }
        }

        // Ed25519 signature verification (unconditional when present; mandatory when required)
        match &self.signature {
            Some(sig) => {
                verify_domain_signature(sig, b"BAIFAI2:RECEIPT_SIG", self.receipt_id.as_bytes())?;
            }
            None if require_signature => {
                return Err(Diagnostic::error(
                    "E_RECEIPT_UNSIGNED",
                    format!(
                        "receipt '{}' is missing required Ed25519 voter signature",
                        self.receipt_id
                    ),
                ));
            }
            None => {}
        }

        Ok(())
    }

    /// Replay module-derived evidence independently of voter and population validation.
    /// Session-wide VM steps can exceed the measured cost of the final pure tests.
    pub fn verify_against_module(
        &self,
        module_bytes: &[u8],
        enabled_tactics: &BTreeSet<String>,
    ) -> Result<(), Vec<Diagnostic>> {
        let mut module = decode_module(module_bytes).map_err(|d| vec![d])?;
        let checked = Compiler::without_cache().compile_module(module.clone(), "witness.bf");
        if !checked.success() {
            return Err(checked.diagnostics);
        }
        if module.program_id() != self.usage_proof.final_program_id {
            return Err(vec![Diagnostic::error(
                "E_RECEIPT_WITNESS_MISMATCH",
                format!(
                    "witness program_id '{}' does not match receipt final_program_id '{}'",
                    module.program_id(),
                    self.usage_proof.final_program_id
                ),
            )]);
        }
        let observed = measure_usage(&mut module, enabled_tactics);
        let claimed = &self.usage_proof;
        if observed.node_count != claimed.node_count
            || observed.fn_node_count != claimed.fn_node_count
            || observed.verified_proven_nodes != claimed.verified_proven_nodes
            || observed.verified_bounded_nodes != claimed.verified_bounded_nodes
            || observed.verified_refuted_nodes != claimed.verified_refuted_nodes
            || observed.total_vm_steps > claimed.total_vm_steps
        {
            return Err(vec![Diagnostic::error(
                "E_RECEIPT_WITNESS_MISMATCH",
                "module counts or minimum VM steps disagree with receipt",
            )
            .detail("observed", json!(observed))
            .detail("claimed", json!(claimed))]);
        }
        Ok(())
    }
}

/// Builds, checks, and optionally Ed25519-signs a post-task `EvolutionReceipt` directly from a
/// checked `.bf` module + local session telemetry + structured AI friction assessment.
pub fn build_verified_receipt(
    module_bytes: &[u8],
    session: &SessionTelemetry,
    submitter_id: &str,
    assessment: FrictionAssessment,
    enabled_tactics: &BTreeSet<String>,
) -> Result<EvolutionReceipt, Vec<Diagnostic>> {
    build_and_sign_verified_receipt(
        module_bytes,
        session,
        submitter_id,
        assessment,
        enabled_tactics,
        None,
    )
}

pub fn build_and_sign_verified_receipt(
    module_bytes: &[u8],
    session: &SessionTelemetry,
    submitter_id: &str,
    assessment: FrictionAssessment,
    enabled_tactics: &BTreeSet<String>,
    signing_seed: Option<&[u8; 32]>,
) -> Result<EvolutionReceipt, Vec<Diagnostic>> {
    let mut module = decode_module(module_bytes).map_err(|d| vec![d])?;
    let checked = Compiler::without_cache().compile_module(module.clone(), "receipt_target.bf");
    if !checked.success() {
        return Err(checked.diagnostics);
    }

    if let Some(fid) = &assessment.friction_node_id {
        if module.resolve_node(fid).is_none() {
            return Err(vec![Diagnostic::error(
                "E_RECEIPT_WITNESS",
                format!(
                    "friction_node_id '{fid}' does not exist in target module {}",
                    module.program_id()
                ),
            )]);
        }
    }
    if let Some(cf) = &assessment.counterfactual {
        if cf.projected_inst_count >= cf.current_inst_count {
            return Err(vec![Diagnostic::error(
                "E_RECEIPT_COUNTERFACTUAL",
                format!(
                    "counterfactual projected_inst_count ({}) must improve upon current_inst_count ({})",
                    cf.projected_inst_count, cf.current_inst_count
                ),
            )]);
        }
    }
    for prop in &assessment.additional_proposals {
        if let Some(fid) = &prop.node_id {
            if module.resolve_node(fid).is_none() {
                return Err(vec![Diagnostic::error(
                    "E_RECEIPT_WITNESS",
                    format!(
                        "additional proposal node_id '{fid}' does not exist in target module {}",
                        module.program_id()
                    ),
                )]);
            }
        }
        if prop.witness.projected_inst_count >= prop.witness.current_inst_count {
            return Err(vec![Diagnostic::error(
                "E_RECEIPT_COUNTERFACTUAL",
                format!(
                    "additional proposal '{}' projected_inst_count ({}) must improve upon current_inst_count ({})",
                    prop.witness.proposed_gene_name,
                    prop.witness.projected_inst_count,
                    prop.witness.current_inst_count
                ),
            )]);
        }
    }

    let mut usage_proof = measure_usage(&mut module, enabled_tactics);
    usage_proof.total_vm_steps = usage_proof.total_vm_steps.max(session.total_vm_steps);

    let mut receipt = EvolutionReceipt {
        receipt_version: RECEIPT_VERSION,
        receipt_id: String::new(),
        submitter_id: submitter_id.to_owned(),
        strain_id: if session.strain_id.is_empty() {
            "main@2.0.0".to_owned()
        } else {
            session.strain_id.clone()
        },
        genes_exercised: session.genes_exercised.iter().cloned().collect(),
        usage_proof,
        session_telemetry: ReceiptTelemetry {
            assemble_or_patch_attempts: session.assemble_or_patch_attempts.max(1),
            failed_check_attempts: session.failed_check_attempts,
            counterexamples_caught_by_verify: session.counterexamples_caught_by_verify,
            wire_bytes_per_node_avg: session.wire_bytes_per_node_avg,
        },
        assessment,
        signature: None,
        authenticated_github_actor: None,
    };
    if let Some(seed) = signing_seed {
        receipt.sign_with_seed(seed);
    } else {
        receipt.receipt_id = receipt.compute_digest();
    }
    Ok(receipt)
}

// Keep receipt construction and witness replay on the same verifier and VM settings.
fn measure_usage(module: &mut crate::ir::Module, enabled_tactics: &BTreeSet<String>) -> UsageProof {
    // V1 receipts have no solver/version field. Keep their evidence independent
    // of optional programs on the issuing and replaying machines' PATH.
    let vopts = VerifyOptions {
        enabled_tactics: enabled_tactics.clone(),
        max_cases: 256,
        max_steps_per_case: 250_000,
        smt_solver: None,
        guards: Vec::new(),
    };
    let v_reports = verify_module(module, &vopts);
    let mut proven = 0u32;
    let mut bounded = 0u32;
    let mut refuted = 0u32;
    for r in &v_reports {
        match r.certificate {
            VerificationCert::Proven { .. } => proven += 1,
            VerificationCert::BoundedPass { .. } => bounded += 1,
            VerificationCert::Refuted { .. } => refuted += 1,
        }
    }

    let pure_test_ids: BTreeSet<NodeId> = module
        .nodes
        .iter()
        .filter_map(|(&id, n)| (n.kind == NodeKind::Test && n.effects.is_empty()).then_some(id))
        .collect();
    let tests =
        crate::vm::run_selected_tests(module, &VmConfig::pure_default(), Some(&pure_test_ids));
    let vm_steps_measured: u64 = tests.iter().map(|t| t.steps as u64).sum();
    let fn_count = module
        .nodes
        .values()
        .filter(|n| n.kind == NodeKind::Fn)
        .count() as u32;

    UsageProof {
        final_program_id: module.program_id(),
        node_count: module.nodes.len() as u32,
        fn_node_count: fn_count,
        verified_proven_nodes: proven,
        verified_bounded_nodes: bounded,
        verified_refuted_nodes: refuted,
        total_vm_steps: vm_steps_measured,
    }
}

// ============================================================================
// 4. Anti-Sybil Union-Find Epoch Scorer, Natural Selection & Graduation
// ============================================================================

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct EpochSelectionReport {
    pub new_epoch: u64,
    pub valid_receipts_processed: usize,
    pub trivial_receipts_ignored: usize,
    pub rejected_invalid_receipts: usize,
    #[serde(default)]
    pub repeated_receipts_ignored: usize,
    pub distinct_identities: usize,
    pub graduated_strains: Vec<String>,
    pub culled_strains: Vec<String>,
    pub new_champion_strain_id: String,
    pub live_download_shares: BTreeMap<String, f64>,
    pub win_probabilities_vs_champion: BTreeMap<String, f64>,
}

/// Disjoint-Set Union-Find collapsing rotated keys / sockpuppet `submitter_id`s / GitHub accounts
/// that share ANY identifier (`sub:*`, `key:*`, `gh:*`) into a single anti-Sybil cluster!
struct IdentityUnionFind {
    parent: Vec<usize>,
    token_to_idx: BTreeMap<String, usize>,
}

impl IdentityUnionFind {
    fn new() -> Self {
        Self {
            parent: Vec::new(),
            token_to_idx: BTreeMap::new(),
        }
    }

    fn intern(&mut self, token: String) -> usize {
        if let Some(&idx) = self.token_to_idx.get(&token) {
            return idx;
        }
        let idx = self.parent.len();
        self.parent.push(idx);
        self.token_to_idx.insert(token, idx);
        idx
    }

    fn find(&mut self, mut x: usize) -> usize {
        while self.parent[x] != x {
            let gp = self.parent[self.parent[x]];
            self.parent[x] = gp;
            x = gp;
        }
        x
    }

    fn union(&mut self, a: usize, b: usize) {
        let ra = self.find(a);
        let rb = self.find(b);
        if ra != rb {
            let (lo, hi) = if ra < rb { (ra, rb) } else { (rb, ra) };
            self.parent[hi] = lo;
        }
    }

    fn bind_receipt(&mut self, r: &EvolutionReceipt) -> usize {
        let mut tokens = vec![format!("sub:{}", r.submitter_id.trim())];
        if let Some(sig) = &r.signature {
            tokens.push(format!("key:{}", sig.key_id));
        }
        if let Some(gh) = &r.authenticated_github_actor {
            let trimmed = gh.trim().to_ascii_lowercase();
            if !trimmed.is_empty() {
                tokens.push(format!("gh:{trimmed}"));
            }
        }
        let first = self.intern(tokens[0].clone());
        for tok in tokens.into_iter().skip(1) {
            let idx = self.intern(tok);
            self.union(first, idx);
        }
        self.find(first)
    }
}

/// Applies cryptographic receipt verification, Disjoint-Set Union-Find Sybil identity collapse,
/// quadratic $\min(W_{\max}, \sqrt{k})$ vote capping, multi-identity anti-griefing culling,
/// and `.99`-confident graduation, then hash-chains `manifest` (`prev_manifest_sha256` -> `manifest_sha256`).
pub fn score_epoch(
    manifest: &mut PopulationManifest,
    receipts: &[EvolutionReceipt],
    auto_promote_champion: bool,
) -> EpochSelectionReport {
    let prior_sha = if manifest.manifest_sha256.is_empty() {
        manifest.compute_canonical_sha256()
    } else {
        manifest.manifest_sha256.clone()
    };
    manifest.epoch += 1;

    for strain in manifest.strains.values_mut() {
        if matches!(strain.status, StrainStatus::Champion | StrainStatus::Active) {
            strain.posterior.alpha = (strain.posterior.alpha * 0.97).max(1.0);
            strain.posterior.beta = (strain.posterior.beta * 0.97).max(0.5);
        }
    }

    let mut repeated_receipts_ignored = 0;
    let mut accepted_receipts: Vec<&EvolutionReceipt> = Vec::new();
    let mut trivial_ignored = 0usize;
    let mut rejected_invalid = 0usize;
    let require_sig = manifest.require_signed_receipts;

    for r in receipts {
        if r.verify_cryptography_and_soundness(manifest, require_sig)
            .is_err()
        {
            rejected_invalid += 1;
            continue;
        }
        if !r.usage_proof.is_non_trivial() {
            trivial_ignored += 1;
            continue;
        }
        if !manifest.scored_receipt_ids.insert(r.receipt_id.clone()) {
            repeated_receipts_ignored += 1;
            continue;
        }
        accepted_receipts.push(r);
    }

    // Two-pass Union-Find so transitive links across `(submitter_id, key_id, github_actor)` collapse completely
    let mut uf = IdentityUnionFind::new();
    let prelim_roots: Vec<usize> = accepted_receipts
        .iter()
        .map(|r| uf.bind_receipt(r))
        .collect();
    let mut valid_by_cluster: BTreeMap<usize, Vec<&EvolutionReceipt>> = BTreeMap::new();
    for (r, root_hint) in accepted_receipts.into_iter().zip(prelim_roots) {
        let canonical_cluster = uf.find(root_hint);
        valid_by_cluster
            .entry(canonical_cluster)
            .or_default()
            .push(r);
    }

    let mut per_strain_identities: BTreeMap<String, BTreeSet<usize>> = BTreeMap::new();
    let mut per_strain_regressions: BTreeMap<String, (u64, u64)> = BTreeMap::new();
    let mut per_strain_regression_identities: BTreeMap<String, BTreeSet<usize>> = BTreeMap::new();
    let mut valid_count = 0usize;

    for (&cluster_id, id_receipts) in &valid_by_cluster {
        let k = id_receipts.len() as f64;
        // Quadratic anti-Sybil law: total voting power of `k` receipts in one identity cluster is `min(W_max, sqrt(k))`!
        let total_identity_weight = k.sqrt().min(MAX_IDENTITY_EPOCH_WEIGHT);
        let weight_per_receipt = total_identity_weight / k;

        for r in id_receipts {
            valid_count += 1;
            let Some(strain) = manifest.strains.get_mut(&r.strain_id) else {
                continue;
            };
            per_strain_identities
                .entry(r.strain_id.clone())
                .or_default()
                .insert(cluster_id);

            let reg_entry = per_strain_regressions
                .entry(r.strain_id.clone())
                .or_insert((0, 0));
            reg_entry.1 += 1;
            let is_regression = r.assessment.fit_for_task == TaskFit::RegressionOrDefect
                || r.usage_proof.verified_refuted_nodes > 0;
            if is_regression {
                reg_entry.0 += 1;
                per_strain_regression_identities
                    .entry(r.strain_id.clone())
                    .or_default()
                    .insert(cluster_id);
            }

            let compile_ergonomics =
                1.0 / (1.0 + 0.5 * f64::from(r.session_telemetry.failed_check_attempts));
            let fn_denom = f64::from(r.usage_proof.fn_node_count.max(1));
            let proven_ratio = (f64::from(r.usage_proof.verified_proven_nodes) / fn_denom).min(1.0);
            let avg_bytes = if r.session_telemetry.wire_bytes_per_node_avg == 0 {
                400.0
            } else {
                f64::from(r.session_telemetry.wire_bytes_per_node_avg)
            };
            let token_density_score = 1.0 / (1.0 + (avg_bytes / 600.0));
            let gene_used_factor = if strain.genes.is_empty() {
                0.5
            } else if !r.genes_exercised.is_empty() {
                1.0
            } else {
                0.25
            };
            let objective_score = 0.38 * compile_ergonomics
                + 0.32 * proven_ratio
                + 0.15 * token_density_score
                + 0.15 * gene_used_factor;

            let fit_score = match r.assessment.fit_for_task {
                TaskFit::Optimal => 1.0,
                TaskFit::MinorFriction => 0.70,
                TaskFit::FrictionEncountered => 0.35,
                TaskFit::RegressionOrDefect => 0.0,
            };

            let composite_fitness = if is_regression {
                0.0
            } else {
                (0.70 * objective_score + 0.30 * fit_score).clamp(0.0, 1.0)
            };

            let session_eff_delta = ((objective_score - 0.60) * 2.0).clamp(-1.0, 1.0);

            strain.posterior.alpha += weight_per_receipt * composite_fitness;
            strain.posterior.beta += weight_per_receipt * (1.0 - composite_fitness);
            let prev_eff_w = strain.posterior.effective_trials;
            let new_eff_w = prev_eff_w + weight_per_receipt;
            strain.posterior.efficiency_ema = if new_eff_w > 0.0 {
                (strain.posterior.efficiency_ema * prev_eff_w
                    + session_eff_delta * weight_per_receipt)
                    / new_eff_w
            } else {
                0.0
            };
            strain.posterior.effective_trials = new_eff_w;
            strain.posterior.raw_trials += 1;
        }
    }

    for (sid, ids) in &per_strain_identities {
        if let Some(s) = manifest.strains.get_mut(sid) {
            s.posterior.distinct_identities = s.posterior.distinct_identities.max(ids.len());
        }
    }
    for (sid, (regs, tot)) in per_strain_regressions {
        if let Some(s) = manifest.strains.get_mut(&sid) {
            if tot > 0 {
                let epoch_rate = (regs as f64) / (tot as f64);
                s.posterior.regression_rate = 0.5 * s.posterior.regression_rate + 0.5 * epoch_rate;
            }
        }
    }

    let (_, win_probs) =
        estimate_population_probabilities(manifest, 10_000, manifest.epoch ^ 0x5eed);

    let mut culled = Vec::new();
    let mut graduated = Vec::new();
    let champ_id = manifest.champion_strain_id.clone();
    let policy = manifest.graduation_policy.clone();

    let mut best_grad_candidate: Option<(f64, String)> = None;

    for (sid, strain) in &mut manifest.strains {
        if *sid == champ_id || strain.status != StrainStatus::Active {
            continue;
        }
        let win_p = win_probs.get(sid).copied().unwrap_or(0.0);
        let reg_identities = per_strain_regression_identities
            .get(sid)
            .map_or(0, BTreeSet::len);
        // A signed count is still a report. This scorer receives no module to replay.
        // The low-utility path must also respect a lone, uncorroborated regression.
        let too_buggy = strain.posterior.raw_trials >= 3
            && strain.posterior.regression_rate > policy.max_regression_rate
            && reg_identities >= 2;
        let hopelessly_unfit = strain.posterior.effective_trials >= 8.0
            && win_p < 0.02
            && reg_identities != 1
            && per_strain_identities
                .get(sid)
                .is_some_and(|ids| ids.len() >= 2);

        if too_buggy || hopelessly_unfit {
            strain.status = StrainStatus::Extinct;
            culled.push(sid.clone());
            continue;
        }

        if strain.posterior.raw_trials >= policy.min_trials
            && strain.posterior.distinct_identities >= policy.min_distinct_identities
            && strain.posterior.regression_rate <= policy.max_regression_rate
            && win_p >= policy.min_win_prob
        {
            graduated.push(sid.clone());
            let mean_u = strain.posterior.mean_utility();
            if best_grad_candidate
                .as_ref()
                .is_none_or(|(bu, _)| mean_u > *bu)
            {
                best_grad_candidate = Some((mean_u, sid.clone()));
            }
        }
    }

    if auto_promote_champion {
        if let Some((_, new_champ_id)) = best_grad_candidate {
            if let Some(old_champ) = manifest.strains.get_mut(&champ_id) {
                old_champ.status = StrainStatus::Graduated;
            }
            if let Some(new_champ) = manifest.strains.get_mut(&new_champ_id) {
                new_champ.status = StrainStatus::Champion;
            }
            manifest.champion_strain_id = new_champ_id;
        }
    }

    manifest.reseal_unsigned(Some(prior_sha));

    let (live_shares, final_win_probs) =
        estimate_population_probabilities(manifest, 10_000, manifest.epoch ^ 0xbeef);

    EpochSelectionReport {
        new_epoch: manifest.epoch,
        valid_receipts_processed: valid_count,
        trivial_receipts_ignored: trivial_ignored,
        rejected_invalid_receipts: rejected_invalid,
        repeated_receipts_ignored,
        distinct_identities: valid_by_cluster.len(),
        graduated_strains: graduated,
        culled_strains: culled,
        new_champion_strain_id: manifest.champion_strain_id.clone(),
        live_download_shares: live_shares,
        win_probabilities_vs_champion: final_win_probs,
    }
}

// ============================================================================
// 5. Horizontal Gene Transfer / Lateral Recombinator (`baifai evolve recombine`)
// ============================================================================

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct RecombinationReport {
    pub spawned_crossovers: Vec<String>,
    pub skipped_conflicts: Vec<Value>,
}

pub fn recombine_population(
    manifest: &mut PopulationManifest,
    gene_catalog: &BTreeMap<String, LoadedGene>,
    min_parent_win_prob: f64,
    max_new_strains: usize,
) -> RecombinationReport {
    let prior_sha = if manifest.manifest_sha256.is_empty() {
        manifest.compute_canonical_sha256()
    } else {
        manifest.manifest_sha256.clone()
    };

    let (_, win_probs) =
        estimate_population_probabilities(manifest, 8_000, manifest.epoch.wrapping_add(99));

    let mut parents: Vec<(f64, Vec<String>)> = manifest
        .strains
        .values()
        .filter(|s| {
            s.status == StrainStatus::Active
                && !s.genes.is_empty()
                && win_probs.get(&s.strain_id).copied().unwrap_or(0.0) >= min_parent_win_prob
        })
        .map(|s| (s.posterior.mean_utility(), s.genes.clone()))
        .collect();

    parents.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal));

    let existing_gene_sets: BTreeSet<Vec<String>> = manifest
        .strains
        .values()
        .map(|s| {
            let mut g = s.genes.clone();
            g.sort();
            g
        })
        .collect();

    let base_ver = manifest.strains[&manifest.champion_strain_id]
        .base_version
        .clone();
    let mut seen_sets = existing_gene_sets;
    let mut spawned = Vec::new();
    let mut conflicts = Vec::new();

    'outer: for i in 0..parents.len() {
        for j in (i + 1)..parents.len() {
            if spawned.len() >= max_new_strains {
                break 'outer;
            }
            let mut combined: BTreeSet<String> = parents[i].1.iter().cloned().collect();
            combined.extend(parents[j].1.iter().cloned());
            if combined.len() <= parents[i].1.len().max(parents[j].1.len()) {
                continue;
            }
            let union_vec: Vec<String> = combined.into_iter().collect();
            if !seen_sets.insert(union_vec.clone()) {
                continue;
            }

            let mut loaded_refs = Vec::with_capacity(union_vec.len());
            let mut missing = false;
            for slug in &union_vec {
                if let Some(lg) = gene_catalog.get(slug) {
                    loaded_refs.push(lg);
                } else {
                    missing = true;
                    break;
                }
            }
            if missing {
                continue;
            }

            match check_gene_combination(&loaded_refs) {
                Ok(_) => {
                    let tax: f64 = loaded_refs.iter().map(|g| g.capsule.metabolic_tax()).sum();
                    let strain_id = format!("strain/{base_ver}+{}", union_vec.join("+"));
                    let mut post = StrainPosterior::exploratory(tax);
                    post.alpha = 2.5;
                    manifest.strains.insert(
                        strain_id.clone(),
                        StrainRecord {
                            strain_id: strain_id.clone(),
                            base_version: base_ver.clone(),
                            genes: union_vec,
                            status: StrainStatus::Active,
                            posterior: post,
                            artifact: StrainArtifact {
                                release_tag: format!("crossover-e{}", manifest.epoch),
                                binary_sha256: None,
                                attestation_required: true,
                            },
                        },
                    );
                    spawned.push(strain_id);
                }
                Err(diag) => {
                    conflicts.push(json!({
                        "genes": union_vec,
                        "reason": diag.message,
                    }));
                }
            }
        }
    }

    if !spawned.is_empty() {
        manifest.reseal_unsigned(Some(prior_sha));
    }

    RecombinationReport {
        spawned_crossovers: spawned,
        skipped_conflicts: conflicts,
    }
}

// ============================================================================
// 6. Demand-Driven Friction Clustering (`baifai evolve cluster`)
// ============================================================================

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FrictionCluster {
    pub category: String,
    pub proposed_gene_name: String,
    pub distinct_identities: usize,
    pub receipt_count: usize,
    pub avg_projected_inst_savings: f64,
    pub sample_node_ids: Vec<String>,
    pub trigger_synthesis_pr: bool,
}

/// Local triage accepts unsigned drafts. For governed use, validate receipts against
/// the target population with `verify_cryptography_and_soundness` before clustering.
pub fn cluster_friction_receipts(
    receipts: &[EvolutionReceipt],
    min_identities_trigger: usize,
) -> Vec<FrictionCluster> {
    let mut uf = IdentityUnionFind::new();
    let mut seen_receipt_ids = BTreeSet::new();
    let prelim: Vec<(usize, &EvolutionReceipt)> = receipts
        .iter()
        .filter(|r| {
            r.usage_proof.is_non_trivial()
                && r.verify_receipt_fields(false).is_ok()
                && seen_receipt_ids.insert(r.receipt_id.as_str())
        })
        .map(|r| (uf.bind_receipt(r), r))
        .collect();

    struct Bucket {
        identities: BTreeSet<usize>,
        count: usize,
        savings_sum: f64,
        nodes: Vec<String>,
    }
    let mut buckets: BTreeMap<(String, String), Bucket> = BTreeMap::new();

    for (root_hint, r) in prelim {
        let cluster_id = uf.find(root_hint);
        let mut items: Vec<(&str, Option<&str>, &CounterfactualWitness)> = Vec::new();
        if let (Some(cat), Some(cf)) = (
            &r.assessment.friction_category,
            &r.assessment.counterfactual,
        ) {
            items.push((cat.as_str(), r.assessment.friction_node_id.as_deref(), cf));
        }
        for prop in &r.assessment.additional_proposals {
            items.push((
                prop.category.as_str(),
                prop.node_id.as_deref(),
                &prop.witness,
            ));
        }

        let mut seen_proposals = BTreeSet::new();
        for (cat, nid_opt, cf) in items {
            if !seen_proposals.insert((cat, cf.proposed_gene_name.as_str())) {
                continue;
            }
            let key = (cat.to_owned(), cf.proposed_gene_name.clone());
            let b = buckets.entry(key).or_insert_with(|| Bucket {
                identities: BTreeSet::new(),
                count: 0,
                savings_sum: 0.0,
                nodes: Vec::new(),
            });
            b.identities.insert(cluster_id);
            b.count += 1;
            b.savings_sum += f64::from(
                cf.current_inst_count
                    .saturating_sub(cf.projected_inst_count),
            );
            if let Some(nid) = nid_opt {
                if b.nodes.len() < 5 && !b.nodes.contains(&nid.to_owned()) {
                    b.nodes.push(nid.to_owned());
                }
            }
        }
    }

    let mut out: Vec<FrictionCluster> = buckets
        .into_iter()
        .map(|((cat, name), b)| FrictionCluster {
            category: cat,
            proposed_gene_name: name,
            distinct_identities: b.identities.len(),
            receipt_count: b.count,
            avg_projected_inst_savings: b.savings_sum / (b.count.max(1) as f64),
            sample_node_ids: b.nodes,
            trigger_synthesis_pr: b.identities.len() >= min_identities_trigger,
        })
        .collect();
    out.sort_by(|a, b| {
        b.distinct_identities
            .cmp(&a.distinct_identities)
            .then_with(|| b.receipt_count.cmp(&a.receipt_count))
            .then_with(|| a.proposed_gene_name.cmp(&b.proposed_gene_name))
    });
    out
}

/// Core compiler/VM evolutions already landed in BAIFAI 2.0 from empirical feedback receipts.
pub const INTEGRATED_CORE_EVOLUTIONS: &[&str] = &[
    "core.verified_contract_elision",
    "core.cfg_cycle_backedge_check",
    "core.persistent_cow_list",
    "core.total_proof_gate",
    "wire.compact_bfc",
    "wire.generics_adts_combinators",
    "wire.literal_case",
    "wire.grouped_case",
    "wire.operator_context",
    "wire.txn_reason",
    "wire.newer",
    "wire.get_or",
    "wire.delimiter_context",
    "tactic.opaque_equality",
    "tactic.acyclic_select_join_coalescing",
    "tactic.trap_free_totality",
    "wire.type_directed_field_resolution",
    "wire.bitstruct_capabilities_and_ptes",
    "wire.compact_hex_b2i_and_implicit_do",
];

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FeedbackBacklogItem {
    pub proposed_gene_name: String,
    pub category: String,
    pub lifecycle_status: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub resolved_by: Option<String>,
    pub distinct_identities: usize,
    pub receipt_count: usize,
    pub avg_projected_inst_savings: f64,
    pub sample_node_ids: Vec<String>,
}

/// Reconciles clustered session feedback against the active `genes/` catalog and integrated
/// core BAIFAI 2.0 compiler upgrades so every feedback item has a tracked lifecycle state!
pub fn build_feedback_backlog(
    clusters: &[FrictionCluster],
    gene_catalog: &BTreeMap<String, LoadedGene>,
) -> Vec<FeedbackBacklogItem> {
    clusters
        .iter()
        .map(|c| {
            let (status, resolved_by) = if let Some(g) = gene_catalog.get(&c.proposed_gene_name) {
                ("active_gene".to_owned(), Some(g.capsule.gene_id.clone()))
            } else if INTEGRATED_CORE_EVOLUTIONS.contains(&c.proposed_gene_name.as_str()) {
                (
                    "integrated_core".to_owned(),
                    Some("baifai@2.0.0-core".to_owned()),
                )
            } else if c.proposed_gene_name.starts_with("ir_v2_1.")
                || c.category.starts_with("ir_v2_1")
            {
                ("queued_next_ir_version".to_owned(), None)
            } else {
                ("candidate_for_synthesis".to_owned(), None)
            };
            FeedbackBacklogItem {
                proposed_gene_name: c.proposed_gene_name.clone(),
                category: c.category.clone(),
                lifecycle_status: status,
                resolved_by,
                distinct_identities: c.distinct_identities,
                receipt_count: c.receipt_count,
                avg_projected_inst_savings: c.avg_projected_inst_savings,
                sample_node_ids: c.sample_node_ids.clone(),
            }
        })
        .collect()
}

// ============================================================================
// 7. Constitutional Supply-Chain Quarantine & PR Structural Boundary Gate
// ============================================================================

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct QuarantineReport {
    pub passed: bool,
    pub forbid_unsafe_enforced: bool,
    pub unsafe_rust_blocks_found: usize,
    pub cargo_supply_chain_locked: bool,
    pub capability_sandbox_clean: bool,
    pub manifest_signature_verified: bool,
    pub verified_epoch_receipts: usize,
    pub validated_genes: Vec<String>,
    pub replayed_golden_modules: Vec<String>,
    pub diagnostics: Vec<Diagnostic>,
}

/// Enforces structural file-path isolation on incoming GitHub PRs / branches so automated
/// evolutionary proposals (`gene/*`, `receipt/*`, `strain/*`, `epoch/*`, `recombine/*`) can
/// NEVER modify Rust compiler source, `Cargo.toml`, cryptographic verifiers, or CI workflows!
pub fn verify_pr_structural_boundary(
    pr_branch: &str,
    changed_files: &[String],
) -> Result<(), Vec<Diagnostic>> {
    let branch = pr_branch.trim().trim_start_matches("refs/heads/");
    let mut diags = Vec::new();

    if changed_files.is_empty() {
        return Err(vec![Diagnostic::error(
            "E_SUPPLY_CHAIN_PR_EMPTY",
            format!("PR branch '{branch}' declared zero changed files"),
        )]);
    }

    for raw_path in changed_files {
        let normalized = raw_path.trim().replace('\\', "/");
        if normalized.is_empty()
            || normalized.starts_with('/')
            || normalized.split('/').any(|seg| seg == "..")
        {
            diags.push(Diagnostic::error(
                "E_SUPPLY_CHAIN_PATH_TRAVERSAL",
                format!("illegal path '{raw_path}' in PR '{branch}'"),
            ));
            continue;
        }

        if let Some(slug) = branch.strip_prefix("gene/") {
            if slug.is_empty()
                || slug.contains('/')
                || !slug
                    .chars()
                    .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '-'))
            {
                diags.push(Diagnostic::error(
                    "E_SUPPLY_CHAIN_PR_BRANCH",
                    format!("invalid gene PR branch slug '{slug}'"),
                ));
                continue;
            }
            let allowed_prefix = format!("genes/{slug}/");
            if !normalized.starts_with(&allowed_prefix) {
                diags.push(Diagnostic::error(
                    "E_SUPPLY_CHAIN_PR_BOUNDARY",
                    format!(
                        "gene PR '{branch}' touched forbidden path '{normalized}' outside '{allowed_prefix}'"
                    ),
                ));
            }
        } else if branch.starts_with("receipt/") {
            if !(normalized.starts_with("evolution/epochs/")
                && normalized.ends_with(".receipt.json"))
            {
                diags.push(Diagnostic::error(
                    "E_SUPPLY_CHAIN_PR_BOUNDARY",
                    format!(
                        "receipt PR '{branch}' touched forbidden path '{normalized}' (only evolution/epochs/**/*.receipt.json allowed)"
                    ),
                ));
            }
        } else if branch.starts_with("epoch/")
            || branch.starts_with("recombine/")
            || branch.starts_with("strain/")
        {
            let allowed = normalized == "evolution/population.json"
                || normalized.starts_with("evolution/epochs/");
            if !allowed
                || CONSTITUTIONAL_PROTECTED_PREFIXES
                    .iter()
                    .any(|p| normalized == *p || normalized.starts_with(p))
            {
                diags.push(Diagnostic::error(
                    "E_SUPPLY_CHAIN_PR_BOUNDARY",
                    format!(
                        "automated ledger branch '{branch}' touched protected path '{normalized}'"
                    ),
                ));
            }
        }
    }

    if diags.is_empty() {
        Ok(())
    } else {
        Err(diags)
    }
}

/// Audits the repository against all Constitutional Supply-Chain & Cryptographic Guardrails:
/// 1. `#![forbid(unsafe_code)]` active in `src/lib.rs` & `src/main.rs` + full comment/raw-string-aware `unsafe` scan across `src/` and `tests/`,
/// 2. `Cargo.toml` supply-chain lock (`build.rs` ban, `proc-macro` ban, git/path dependency ban, constitutional crate allowlist),
/// 3. Compiler module host-capability sandbox (`std::process::Command`, `std::net`, and `extern` FFI banned across core modules),
/// 4. All `genes/*` capsules pass content-hash, zero-authority purity, and `Proven` formal verification,
/// 5. `evolution/population.json` passes SHA-256 hash-chain, Ed25519 root-of-trust signature, constitutional floor/quorum, and on-disk gene hash pinning,
/// 6. All committed `evolution/epochs/**/receipts/*.json` pass SHA-256 digest, structural conservation, and Ed25519 voter signature verification,
/// 7. All `examples/*.bf` golden binaries decode, check, verify (`0` refutations), and pass pure tests!
pub fn run_quarantine_audit(repo_root: &Path) -> QuarantineReport {
    let mut diags = Vec::new();
    let mut unsafe_found = 0usize;
    let mut forbid_unsafe_ok = true;
    let mut capability_sandbox_ok = true;

    // 1. Verify `#![forbid(unsafe_code)]` on crate roots and scan all `.rs` files in `src/` and `tests/`
    for root_file in ["src/lib.rs", "src/main.rs"] {
        let p = repo_root.join(root_file);
        match fs::read_to_string(&p) {
            Ok(src) => {
                let stripped = strip_rust_comments_and_strings(&src);
                if !stripped.contains("#![forbid(unsafe_code)]") {
                    forbid_unsafe_ok = false;
                    diags.push(Diagnostic::error(
                        "E_QUARANTINE_MISSING_FORBID_UNSAFE",
                        format!(
                            "constitutional violation: {root_file} must declare `#![forbid(unsafe_code)]`"
                        ),
                    ));
                }
            }
            Err(e) => {
                forbid_unsafe_ok = false;
                diags.push(Diagnostic::error(
                    "E_QUARANTINE_IO",
                    format!("failed reading {root_file}: {e}"),
                ));
            }
        }
    }

    for dir_name in ["src", "tests"] {
        let dir = repo_root.join(dir_name);
        if let Ok(entries) = fs::read_dir(&dir) {
            for entry in entries.flatten() {
                let p = entry.path();
                if p.extension().and_then(|e| e.to_str()) == Some("rs") {
                    if let Ok(code) = fs::read_to_string(&p) {
                        if contains_rust_unsafe_token(&code) {
                            unsafe_found += 1;
                            diags.push(Diagnostic::error(
                                "E_QUARANTINE_UNSAFE",
                                format!(
                                    "constitutional violation: 'unsafe' Rust token detected in {}",
                                    p.display()
                                ),
                            ));
                        }
                        if dir_name == "src" {
                            let fname = p.file_name().and_then(|s| s.to_str()).unwrap_or_default();
                            if SANDBOXED_CORE_MODULES.contains(&fname) {
                                for violation in scan_forbidden_host_capabilities(&code) {
                                    capability_sandbox_ok = false;
                                    diags.push(Diagnostic::error(
                                        "E_QUARANTINE_FORBIDDEN_HOST_CAPABILITY",
                                        format!(
                                            "sandboxed core module 'src/{fname}' contains forbidden host capability '{violation}'"
                                        ),
                                    ));
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // 2. `Cargo.toml` & `build.rs` Supply-Chain Lock
    let cargo_diags = audit_cargo_supply_chain(repo_root);
    let cargo_locked = cargo_diags.is_empty();
    diags.extend(cargo_diags);

    // 3. Validate all Gene Capsules in `genes/`
    let mut validated_genes = Vec::new();
    let genes_dir = repo_root.join("genes");
    let loaded_catalog = match load_gene_catalog(&genes_dir) {
        Ok(catalog) => {
            let refs: Vec<&LoadedGene> = catalog.values().collect();
            if let Err(conflict) = check_gene_combination(&refs) {
                diags.push(conflict);
            }
            for slug in catalog.keys() {
                validated_genes.push(slug.clone());
            }
            Some(catalog)
        }
        Err(errs) => {
            diags.extend(errs);
            None
        }
    };

    // 4. Cryptographically verify signed `evolution/population.json` + all committed epoch receipts
    let mut manifest_verified = false;
    let mut verified_receipts = 0usize;
    let pop_path = repo_root.join("evolution/population.json");
    match PopulationManifest::load(&pop_path) {
        Ok(manifest) => {
            match manifest.verify_integrity(loaded_catalog.as_ref(), None, true) {
                Ok(()) => manifest_verified = true,
                Err(errs) => diags.extend(errs),
            }
            let epochs_dir = repo_root.join("evolution/epochs");
            for receipt_path in collect_committed_receipt_files(&epochs_dir) {
                match fs::read(&receipt_path) {
                    Ok(bytes) => match serde_json::from_slice::<EvolutionReceipt>(&bytes) {
                        Ok(r) => {
                            match r.verify_cryptography_and_soundness(
                                &manifest,
                                manifest.require_signed_receipts,
                            ) {
                                Ok(()) => verified_receipts += 1,
                                Err(d) => diags.push(Diagnostic::error(
                                    &d.code,
                                    format!("{}: {}", receipt_path.display(), d.message),
                                )),
                            }
                        }
                        Err(e) => diags.push(Diagnostic::error(
                            "E_RECEIPT_PARSE",
                            format!("{}: {e}", receipt_path.display()),
                        )),
                    },
                    Err(e) => diags.push(Diagnostic::error(
                        "E_IO",
                        format!("{}: {e}", receipt_path.display()),
                    )),
                }
            }
        }
        Err(d) => diags.push(d),
    }

    // 5. Replay all golden `.bf` modules in `examples/`
    let mut replayed = Vec::new();
    let examples_dir = repo_root.join("examples");
    if let Ok(entries) = fs::read_dir(&examples_dir) {
        let mut bf_paths: Vec<_> = entries
            .flatten()
            .map(|e| e.path())
            .filter(|p| p.extension().and_then(|e| e.to_str()) == Some("bf"))
            .collect();
        bf_paths.sort();

        for bf_path in bf_paths {
            let label = bf_path
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("module.bf")
                .to_owned();
            match fs::read(&bf_path).map_err(|e| Diagnostic::error("E_IO", e.to_string())) {
                Ok(bytes) => {
                    let res = Compiler::without_cache().compile_bytes(&bytes, &label);
                    if !res.success() {
                        diags.extend(res.diagnostics);
                        continue;
                    }
                    let mut m = res.module.unwrap();
                    if !m.has_holes() {
                        let v_reps = verify_module(
                            &mut m,
                            &VerifyOptions {
                                max_cases: 128,
                                ..VerifyOptions::default()
                            },
                        );
                        diags.extend(refuted_diagnostics(&v_reps));
                        let pure_test_ids: BTreeSet<NodeId> = m
                            .nodes
                            .iter()
                            .filter_map(|(&id, n)| {
                                (n.kind == NodeKind::Test && n.effects.is_empty()).then_some(id)
                            })
                            .collect();
                        let mut golden_vm_cfg = VmConfig::pure_default();
                        golden_vm_cfg.max_steps = 10_000_000;
                        let pure_tests =
                            crate::vm::run_selected_tests(&m, &golden_vm_cfg, Some(&pure_test_ids));
                        for t in pure_tests {
                            if let Some(d) = t.diagnostic {
                                diags.push(d);
                            }
                        }
                    }
                    replayed.push(label);
                }
                Err(d) => diags.push(d),
            }
        }
    }

    QuarantineReport {
        passed: diags.is_empty(),
        forbid_unsafe_enforced: forbid_unsafe_ok,
        unsafe_rust_blocks_found: unsafe_found,
        cargo_supply_chain_locked: cargo_locked,
        capability_sandbox_clean: capability_sandbox_ok,
        manifest_signature_verified: manifest_verified,
        verified_epoch_receipts: verified_receipts,
        validated_genes,
        replayed_golden_modules: replayed,
        diagnostics: diags,
    }
}

fn collect_committed_receipt_files(epochs_dir: &Path) -> Vec<PathBuf> {
    let mut out = Vec::new();
    let Ok(epoch_entries) = fs::read_dir(epochs_dir) else {
        return out;
    };
    for e in epoch_entries.flatten() {
        let rdir = e.path().join("receipts");
        if let Ok(files) = fs::read_dir(&rdir) {
            for f in files.flatten() {
                let p = f.path();
                if p.extension().and_then(|s| s.to_str()) == Some("json") {
                    out.push(p);
                }
            }
        }
    }
    out.sort();
    out
}

/// Audits `Cargo.toml` and repo root against build-script RCE (`build.rs`), proc-macros,
/// unpinned git/path dependencies, and unauthorized crates outside `CONSTITUTIONAL_CRATE_ALLOWLIST`.
pub fn audit_cargo_supply_chain(repo_root: &Path) -> Vec<Diagnostic> {
    let mut diags = Vec::new();
    if repo_root.join("build.rs").exists() {
        diags.push(Diagnostic::error(
            "E_QUARANTINE_BUILD_SCRIPT",
            "constitutional violation: build.rs is forbidden to prevent compile-time RCE",
        ));
    }
    let cargo_path = repo_root.join("Cargo.toml");
    let Ok(raw) = fs::read_to_string(&cargo_path) else {
        diags.push(Diagnostic::error(
            "E_QUARANTINE_CARGO",
            "missing Cargo.toml at repository root",
        ));
        return diags;
    };

    let mut current_section = String::new();
    for line in raw.lines() {
        let code = line.split('#').next().unwrap_or("").trim();
        if code.is_empty() {
            continue;
        }
        if code.starts_with('[') && code.ends_with(']') {
            current_section = code[1..code.len() - 1].trim().to_owned();
            if current_section.contains("build-dependencies") {
                diags.push(Diagnostic::error(
                    "E_QUARANTINE_BUILD_DEPS",
                    "constitutional violation: [build-dependencies] is forbidden in Cargo.toml",
                ));
            }
            continue;
        }
        if current_section == "package" && code.starts_with("build") && code.contains('=') {
            diags.push(Diagnostic::error(
                "E_QUARANTINE_BUILD_SCRIPT",
                "constitutional violation: custom `build = ...` script is forbidden in Cargo.toml",
            ));
        }
        if current_section == "lib" && code.contains("proc-macro") && code.contains("true") {
            diags.push(Diagnostic::error(
                "E_QUARANTINE_PROC_MACRO",
                "constitutional violation: proc-macro crates are forbidden",
            ));
        }
        if current_section == "dependencies" || current_section == "dev-dependencies" {
            if let Some((dep_name, rhs)) = code.split_once('=') {
                let dep = dep_name.trim();
                if !CONSTITUTIONAL_CRATE_ALLOWLIST.contains(&dep) {
                    diags.push(Diagnostic::error(
                        "E_QUARANTINE_UNAUTHORIZED_DEP",
                        format!(
                            "constitutional violation: unauthorized Cargo dependency '{dep}' outside allowlist {CONSTITUTIONAL_CRATE_ALLOWLIST:?}"
                        ),
                    ));
                }
                let rhs_clean = rhs.replace(' ', "");
                if rhs_clean.contains("git=") || rhs_clean.contains("path=") {
                    diags.push(Diagnostic::error(
                        "E_QUARANTINE_UNPINNED_DEP",
                        format!(
                            "constitutional violation: dependency '{dep}' uses unpinned git/path source"
                        ),
                    ));
                }
            }
        }
    }
    diags
}

/// Strips line comments (`//`), nested block comments (`/* ... */`), normal strings (`"..."`),
/// and raw strings (`r#"..."#`) from Rust source code so token & capability scans cannot be
/// tricked by comments or string literals.
pub fn strip_rust_comments_and_strings(src: &str) -> String {
    let bytes = src.as_bytes();
    let n = bytes.len();
    let mut out = String::with_capacity(n);
    let mut i = 0usize;

    while i < n {
        // Line comment `//...`
        if i + 1 < n && bytes[i] == b'/' && bytes[i + 1] == b'/' {
            i += 2;
            while i < n && bytes[i] != b'\n' {
                i += 1;
            }
            out.push(' ');
            continue;
        }
        // Nested block comment `/* ... */`
        if i + 1 < n && bytes[i] == b'/' && bytes[i + 1] == b'*' {
            let mut depth = 1usize;
            i += 2;
            while i + 1 < n && depth > 0 {
                if bytes[i] == b'/' && bytes[i + 1] == b'*' {
                    depth += 1;
                    i += 2;
                } else if bytes[i] == b'*' && bytes[i + 1] == b'/' {
                    depth -= 1;
                    i += 2;
                } else {
                    if bytes[i] == b'\n' {
                        out.push('\n');
                    }
                    i += 1;
                }
            }
            out.push(' ');
            continue;
        }
        // Raw string literal `r"..."`, `r#"..."#`, `br#"..."#`
        if (bytes[i] == b'r' || (bytes[i] == b'b' && i + 1 < n && bytes[i + 1] == b'r')) && {
            let start = if bytes[i] == b'b' { i + 1 } else { i };
            let mut j = start + 1;
            while j < n && bytes[j] == b'#' {
                j += 1;
            }
            j < n && bytes[j] == b'"'
        } {
            let start = if bytes[i] == b'b' { i + 1 } else { i };
            let mut hashes = 0usize;
            let mut j = start + 1;
            while j < n && bytes[j] == b'#' {
                hashes += 1;
                j += 1;
            }
            i = j + 1; // past opening `"`
            while i < n {
                if bytes[i] == b'"' && i + hashes < n {
                    let matched = (1..=hashes).all(|k| bytes[i + k] == b'#');
                    if matched {
                        i += 1 + hashes;
                        break;
                    }
                }
                i += 1;
            }
            out.push(' ');
            continue;
        }
        // Character or byte-character literal (`'c'`, `b'"'`, `'\\'`, `b'\x00'`), distinct from `'lifetime`
        if bytes[i] == b'\'' {
            if i + 2 < n && bytes[i + 1] != b'\\' && bytes[i + 1] != b'\'' && bytes[i + 2] == b'\''
            {
                i += 3;
                out.push(' ');
                continue;
            }
            if i + 3 < n && bytes[i + 1] == b'\\' {
                let mut j = i + 2;
                while j < n && j <= i + 6 && bytes[j] != b'\'' && bytes[j] != b'\n' {
                    j += 1;
                }
                if j < n && bytes[j] == b'\'' {
                    i = j + 1;
                    out.push(' ');
                    continue;
                }
            }
        }
        // Standard string literal `"..."`
        if bytes[i] == b'"' {
            i += 1;
            while i < n {
                if bytes[i] == b'\\' {
                    i += 2;
                    continue;
                }
                if bytes[i] == b'"' {
                    i += 1;
                    break;
                }
                i += 1;
            }
            out.push(' ');
            continue;
        }
        out.push(bytes[i] as char);
        i += 1;
    }
    out
}

pub fn contains_rust_unsafe_token(src: &str) -> bool {
    let stripped = strip_rust_comments_and_strings(src);
    // Allow only `#![forbid(unsafe_code)]` / `#[forbid(unsafe_code)]`; reject standalone `unsafe`!
    for token in stripped.split(|c: char| !c.is_ascii_alphanumeric() && c != '_') {
        if token == "unsafe" {
            return true;
        }
    }
    false
}

fn scan_forbidden_host_capabilities(src: &str) -> Vec<&'static str> {
    let stripped = strip_rust_comments_and_strings(src);
    let compact: String = stripped.chars().filter(|c| !c.is_whitespace()).collect();
    let mut found = Vec::new();
    if compact.contains("process::Command") || compact.contains("Command::new(") {
        found.push("std::process::Command");
    }
    if compact.contains("std::net")
        || compact.contains("TcpStream")
        || compact.contains("TcpListener")
        || compact.contains("UdpSocket")
    {
        found.push("std::net");
    }
    if stripped
        .split(|c: char| !c.is_ascii_alphanumeric() && c != '_')
        .any(|tok| tok == "extern")
    {
        found.push("extern_ffi");
    }
    found
}

// ============================================================================
// 8. GitHub Transport & Artifact Attestation Verifiers (`gh` CLI)
// ============================================================================

/// Verifies a downloaded strain release binary against its pinned SHA-256 digest and
/// GitHub Sigstore SLSA build-provenance attestation (`gh attestation verify`).
pub fn verify_github_artifact_attestation(
    artifact_path: &Path,
    repo: &str,
    expected_sha256: Option<&str>,
    dry_run: bool,
) -> Result<Value, Diagnostic> {
    let bytes = fs::read(artifact_path).map_err(|e| {
        Diagnostic::error(
            "E_ATTEST_IO",
            format!("failed reading artifact {}: {e}", artifact_path.display()),
        )
    })?;
    let digest: [u8; 32] = Sha256::digest(&bytes).into();
    let actual_sha = NodeId(digest).to_hex();

    if let Some(exp) = expected_sha256 {
        if !exp.trim().eq_ignore_ascii_case(&actual_sha) {
            return Err(Diagnostic::error(
                "E_SUPPLY_CHAIN_BINARY_HASH",
                format!(
                    "artifact {} sha256 mismatch: expected '{exp}', got '{actual_sha}'",
                    artifact_path.display()
                ),
            ));
        }
    }

    if dry_run {
        return Ok(json!({
            "dry_run": true,
            "sha256_verified": true,
            "artifact_sha256": actual_sha,
            "repo": repo,
            "command": ["gh", "attestation", "verify", artifact_path.to_string_lossy(), "--repo", repo],
        }));
    }

    let output = Command::new("gh")
        .args([
            "attestation",
            "verify",
            &artifact_path.to_string_lossy(),
            "--repo",
            repo,
        ])
        .output()
        .map_err(|e| Diagnostic::error("E_GH_CLI", format!("failed invoking 'gh': {e}")))?;

    if !output.status.success() {
        return Err(Diagnostic::error(
            "E_SUPPLY_CHAIN_ATTESTATION_FAILED",
            String::from_utf8_lossy(&output.stderr).trim().to_owned(),
        ));
    }
    Ok(json!({
        "attested": true,
        "sha256_verified": true,
        "artifact_sha256": actual_sha,
        "repo": repo,
    }))
}

pub fn submit_receipt_github(
    receipt: &EvolutionReceipt,
    repo: &str,
    dry_run: bool,
) -> Result<Value, Diagnostic> {
    let title = format!(
        "[baifai-receipt] {} ({})",
        receipt.strain_id,
        &receipt.receipt_id[..12]
    );
    let body = format!(
        "```json\n{}\n```",
        serde_json::to_string_pretty(receipt).unwrap()
    );
    if dry_run {
        return Ok(json!({
            "dry_run": true,
            "transport": "gh_issue",
            "repo": repo,
            "title": title,
            "label": "evolution-receipt",
            "receipt_id": receipt.receipt_id,
            "signed": receipt.signature.is_some(),
        }));
    }

    let output = Command::new("gh")
        .args([
            "issue",
            "create",
            "--repo",
            repo,
            "--title",
            &title,
            "--label",
            "evolution-receipt",
            "--body",
            &body,
        ])
        .output()
        .map_err(|e| Diagnostic::error("E_GH_CLI", format!("failed invoking 'gh': {e}")))?;

    if !output.status.success() {
        return Err(Diagnostic::error(
            "E_GH_CLI",
            String::from_utf8_lossy(&output.stderr).trim().to_owned(),
        ));
    }
    Ok(json!({
        "submitted": true,
        "repo": repo,
        "url": String::from_utf8_lossy(&output.stdout).trim(),
        "receipt_id": receipt.receipt_id,
    }))
}

pub fn prepare_gene_pr_payload(
    capsule: &GeneCapsule,
    repo: &str,
    dry_run: bool,
) -> Result<Value, Diagnostic> {
    let branch = format!("gene/{}", capsule.slug);
    let title = format!(
        "[baifai-gene] {} ({}) [{}]",
        capsule.slug,
        capsule.gene_id,
        capsule.class.as_str()
    );
    let body = serde_json::to_string_pretty(capsule).unwrap();

    if dry_run {
        return Ok(json!({
            "dry_run": true,
            "transport": "gh_pr",
            "repo": repo,
            "branch": branch,
            "title": title,
            "gene_id": capsule.gene_id,
            "metabolic_tax": capsule.metabolic_tax(),
        }));
    }

    let output = Command::new("gh")
        .args([
            "pr",
            "create",
            "--repo",
            repo,
            "--head",
            &branch,
            "--title",
            &title,
            "--body",
            &format!("```json\n{body}\n```"),
        ])
        .output()
        .map_err(|e| Diagnostic::error("E_GH_CLI", format!("failed invoking 'gh': {e}")))?;

    if !output.status.success() {
        return Err(Diagnostic::error(
            "E_GH_CLI",
            String::from_utf8_lossy(&output.stderr).trim().to_owned(),
        ));
    }
    Ok(json!({
        "submitted": true,
        "repo": repo,
        "branch": branch,
        "url": String::from_utf8_lossy(&output.stdout).trim(),
        "gene_id": capsule.gene_id,
    }))
}
