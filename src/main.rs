#![forbid(unsafe_code)]

mod app_host;

use baifai::agent::{
    affected_test_ids, apply_patch, graph, language_schema, query, PatchTransaction,
};
use baifai::binary::{atomic_write_bytes, decode_module, write_module};
use baifai::compact::{count_wire_tokens, module_to_compact_wire};
use baifai::crypto::{generate_ed25519_seed, SigningKeyFile};
use baifai::diagnostic::Diagnostic;
use baifai::evolve::{
    build_and_sign_verified_receipt, build_feedback_backlog, cluster_friction_receipts,
    estimate_population_probabilities, prepare_gene_pr_payload, recombine_population,
    run_quarantine_audit, score_epoch, select_strain_thompson, submit_receipt_github,
    verify_github_artifact_attestation, verify_pr_structural_boundary, ActiveStrainConfig,
    CounterfactualWitness, EvolutionReceipt, FrictionAssessment, FrictionProposal,
    PopulationManifest, Rng64, SessionTelemetry, SyncChannel, TaskFit,
};
use baifai::faults::plant_faults;
use baifai::genes::{load_and_validate_gene_dir, load_gene_catalog, GeneClass, LoadedGene};
use baifai::ir::{Effect, VerificationCert};
use baifai::serve::run_stdio_daemon;
use baifai::verify::{
    emit_smt2_for_node, refuted_diagnostics, verify_module, verify_total_proof_gate, VerifyOptions,
};
use baifai::vm::{run_selected_tests, run_tests, VmConfig};
use baifai::wire::module_to_wire_json;
use baifai::{CompileResult, Compiler};
use clap::{Args, Parser, Subcommand, ValueEnum};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

#[derive(Parser)]
#[command(
    name = "baifai",
    version,
    about = "BAIFAI 2.0 AI-native Flat-SSA, content-addressed, SMT-verified, self-evolving binary language toolchain",
    before_help = baifai::brief::GUIDE
)]
struct Cli {
    /// Emit machine-structured JSON command results.
    #[arg(long, global = true)]
    json: bool,
    /// Pretty-print JSON with multi-line indentation (default is token-dense compact JSON).
    #[arg(long, global = true)]
    pretty: bool,
    /// Cap diagnostic failure witnesses to <40 tokens using `{_len, _sha8}` summaries.
    #[arg(long, global = true)]
    ai_brief: bool,
    #[command(subcommand)]
    command: Command,
}

#[derive(Args, Clone)]
struct CacheArgs {
    /// Override persistent checking-cache file path.
    #[arg(long)]
    cache: Option<PathBuf>,
    /// Disable persistent checking-cache reuse.
    #[arg(long)]
    no_cache: bool,
}

#[derive(Clone, Copy, ValueEnum)]
enum ChannelArg {
    Adaptive,
    Stable,
}

impl From<ChannelArg> for SyncChannel {
    fn from(c: ChannelArg) -> Self {
        match c {
            ChannelArg::Adaptive => Self::Adaptive,
            ChannelArg::Stable => Self::Stable,
        }
    }
}

#[derive(Clone, Copy, ValueEnum)]
enum FitArg {
    Optimal,
    MinorFriction,
    FrictionEncountered,
    RegressionOrDefect,
}

impl From<FitArg> for TaskFit {
    fn from(f: FitArg) -> Self {
        match f {
            FitArg::Optimal => Self::Optimal,
            FitArg::MinorFriction => Self::MinorFriction,
            FitArg::FrictionEncountered => Self::FrictionEncountered,
            FitArg::RegressionOrDefect => Self::RegressionOrDefect,
        }
    }
}

#[derive(Subcommand)]
enum EvolveCommand {
    /// Generate an RFC 8032 Ed25519 signing keypair file outside the repository (never prints secret seed).
    Keygen {
        #[arg(long)]
        out: PathBuf,
    },
    /// Check the exact population for promotion. Never changes or signs the ledger.
    Gate {
        #[arg(long, default_value = "evolution/population.json")]
        population: PathBuf,
    },
    /// Cryptographically sign `population.json` with an authority Ed25519 signing keyfile.
    SignManifest {
        #[arg(long, default_value = "evolution/population.json")]
        population: PathBuf,
        #[arg(long)]
        signing_key: PathBuf,
        #[arg(long)]
        register_trusted_root: bool,
        #[arg(long)]
        out: Option<PathBuf>,
    },
    /// Verify `population.json` Ed25519 root-of-trust signatures, hash chain, and on-disk gene SHA-256 pins.
    VerifyManifest {
        #[arg(long, default_value = "evolution/population.json")]
        population: PathBuf,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        #[arg(long)]
        trusted_pubkey: Option<String>,
    },
    /// Show active synced strain, active Gene Capsules, and current local session telemetry.
    Status {
        #[arg(long, default_value = ".")]
        state_dir: PathBuf,
        #[arg(long, default_value = "evolution/population.json")]
        population: PathBuf,
    },
    /// Mandatory end-of-session cycle: build (and optionally Ed25519-sign) a verified Usage & Counterfactual Friction Receipt.
    Report {
        module: PathBuf,
        #[arg(long, default_value = "local-agent")]
        submitter: String,
        #[arg(long, value_enum, default_value_t = FitArg::Optimal)]
        fit: FitArg,
        #[arg(long)]
        friction_category: Option<String>,
        #[arg(long)]
        friction_node: Option<String>,
        /// Optional JSON string or `@path.json` for counterfactual `{current_inst_count, proposed_gene_name, proposed_signature, projected_inst_count}`.
        #[arg(long)]
        counterfactual: Option<String>,
        /// Optional JSON array or `@path.json` of additional `{category, node_id, witness}` proposals from the same session.
        #[arg(long)]
        additional_proposals: Option<String>,
        /// Ed25519 voter signing keyfile (`baifai evolve keygen --out ...`) used to authenticate the receipt.
        #[arg(long)]
        signing_key: Option<PathBuf>,
        #[arg(long, default_value = ".")]
        state_dir: PathBuf,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        #[arg(long)]
        out: Option<PathBuf>,
        #[arg(long)]
        submit: bool,
        #[arg(long)]
        repo: Option<String>,
        #[arg(long)]
        dry_run: bool,
    },
    /// Validate a candidate Gene Capsule locally and prepare or submit a `gene/<slug>` GitHub PR.
    Propose {
        gene_dir: PathBuf,
        #[arg(long)]
        repo: Option<String>,
        #[arg(long)]
        submit_pr: bool,
        #[arg(long)]
        dry_run: bool,
    },
    /// Run the Constitutional CI Quarantine Gate (`#![forbid(unsafe_code)]`, Cargo lock, capability sandbox, signed ledger, PR path boundary, gene proofs, golden `.bf` replay).
    Quarantine {
        #[arg(long, default_value = ".")]
        root: PathBuf,
        /// Optional PR head branch name (e.g. `gene/prelude.fixed_point`) to enforce structural path isolation.
        #[arg(long)]
        pr_branch: Option<String>,
        /// Changed file paths in the PR (repeatable `--changed-file <path>`).
        #[arg(long = "changed-file")]
        changed_files: Vec<String>,
    },
    /// Compare paired agent token costs under a fixed plan. Never modifies a population.
    Compare {
        plan: PathBuf,
        results: PathBuf,
        /// Required when the plan pins a signed population.
        #[arg(long)]
        population: Option<PathBuf>,
    },
    /// Review a feature across pinned model revisions. Never changes the population.
    Assess {
        study: PathBuf,
        /// Parent of <model>/<tokenizer>/{plan,results}.json directories.
        root: PathBuf,
        /// Required when the study plans pin a signed population.
        #[arg(long)]
        population: Option<PathBuf>,
    },
    /// Run anti-Sybil Union-Find `\sqrt{k}` Bayesian epoch scoring over verified receipts, culling bad strains and graduating winners.
    Score {
        #[arg(long, default_value = "evolution/population.json")]
        population: PathBuf,
        /// Directory of `.json` receipts or a `.jsonl` / JSON array file of `EvolutionReceipt`s.
        #[arg(long)]
        receipts: PathBuf,
        #[arg(long)]
        out: Option<PathBuf>,
        #[arg(long)]
        auto_promote: bool,
        /// Optional authority Ed25519 keyfile to sign the new hash-chained epoch manifest immediately.
        #[arg(long)]
        signing_key: Option<PathBuf>,
    },
    /// Horizontal Gene Transfer: spawn compatible composite Crossover Strains from winning active genes.
    Recombine {
        #[arg(long, default_value = "evolution/population.json")]
        population: PathBuf,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        #[arg(long, default_value_t = 0.65)]
        min_win_prob: f64,
        #[arg(long, default_value_t = 4)]
        max_new: usize,
        #[arg(long)]
        out: Option<PathBuf>,
        /// Optional authority Ed25519 keyfile to sign the updated manifest immediately.
        #[arg(long)]
        signing_key: Option<PathBuf>,
    },
    /// Recompute the module-derived counters in a signed receipt.
    Replay {
        receipt: PathBuf,
        module: PathBuf,
        #[arg(long, default_value = "evolution/population.json")]
        population: PathBuf,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
    },
    /// Cluster incoming friction receipts to trigger automated Gene PR synthesis when `>= min_identities` agree.
    Cluster {
        /// Limit the input to signed receipts authorized by this population.
        #[arg(long)]
        population: Option<PathBuf>,
        #[arg(long)]
        receipts: PathBuf,
        #[arg(long, default_value_t = 3)]
        min_identities: usize,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        /// Optional output path to write the reconciled lifecycle `feedback_backlog.json`.
        #[arg(long)]
        out_backlog: Option<PathBuf>,
    },
}

#[derive(Subcommand)]
enum Command {
    /// Emit the complete machine-consumable BAIFAI 2.0 language discovery manifest (or `--guide <profile>`).
    Schema {
        /// Optional compact signature/operator guide derived from `language_schema()` (`brief` for writing programs in Python; `int`, `adt`, `total`, `core`).
        #[arg(long)]
        guide: Option<String>,
        /// Emit the small machine-readable discovery index. Use schema for the full reference.
        #[arg(long, conflicts_with = "guide")]
        compact: bool,
    },
    /// Sample and activate a cryptographically verified BAIFAI strain via Safety-Clamped Thompson Sampling.
    Sync {
        #[arg(long, default_value = "evolution/population.json")]
        population: PathBuf,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        #[arg(long, value_enum, default_value_t = ChannelArg::Adaptive)]
        channel: ChannelArg,
        #[arg(long)]
        seed: Option<u64>,
        #[arg(long, default_value = ".")]
        state_dir: PathBuf,
        /// Optional pinned 32-byte hex Ed25519 root public key trust anchor.
        #[arg(long)]
        trusted_pubkey: Option<String>,
        /// Allow unsigned manifests for local sandbox testing only (default enforces Ed25519 root signature).
        #[arg(long)]
        allow_unsigned: bool,
        /// Optional release binary path to verify against pinned SHA-256 + GitHub SLSA provenance attestation.
        #[arg(long)]
        verify_binary: Option<PathBuf>,
        #[arg(long)]
        dry_run_attestation: bool,
    },
    /// Distributed AI-driven language evolution commands (`status`, `report`, `propose`, `quarantine`, `score`, `recombine`, `cluster`).
    Evolve {
        #[command(subcommand)]
        sub: EvolveCommand,
    },
    /// Assemble Flat-SSA `.bf2.json` or ultra-dense `.bfc` compact wire into a checked binary `.bf` v2 module.
    Assemble {
        /// Wire `.bf2.json` or `.bfc` input path, or `-` for stdin.
        wire: PathBuf,
        /// Binary `.bf` output path.
        output: PathBuf,
        #[arg(long)]
        allow_partial: bool,
        #[arg(long)]
        verify: bool,
        /// Enforce Zero-Crash Proof-Carrying Total Gate (forbids holes/diverge, requires 100% deductive Proven & passing tests, embeds FLAG_TOTAL_PROVEN).
        #[arg(long)]
        strict_total: bool,
        /// Require permission for an effect, such as `net=@may_send`. Needs `--strict-total`.
        #[arg(long = "guard", value_name = "EFFECT=FN", requires = "strict_total", value_parser = parse_guard)]
        guards: Vec<(Effect, String)>,
        /// Explicitly activate one or more Gene Capsule slugs (in addition to any synced strain).
        #[arg(long = "gene")]
        genes: Vec<String>,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        /// Additional compiled `.bf` modules available to `!use` directives.
        #[arg(long = "link")]
        links: Vec<PathBuf>,
        /// Reuse content-addressed `NodeId` verification certificates across incremental rebuilds.
        #[arg(long)]
        verify_dirty: bool,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Compile `.bfc`, `.bfp`, or `.bf2.json` under the Zero-Crash Proof-Carrying Total Gate (`FLAG_TOTAL_PROVEN`).
    BuildTotal {
        wire: PathBuf,
        output: PathBuf,
        /// Require permission for an effect: `net=@may_send` refuses a function that performs `net`
        /// unless its precondition calls `@may_send` with its own arguments. An id pins the function.
        #[arg(long = "guard", value_name = "EFFECT=FN", value_parser = parse_guard)]
        guards: Vec<(Effect, String)>,
        #[arg(long = "gene")]
        genes: Vec<String>,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        #[arg(long = "link")]
        links: Vec<PathBuf>,
        #[arg(long)]
        verify_dirty: bool,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Generate zero-drift host & shader bindings (`wasm`, `c11`, `go`, `wgsl`) from a `.bf` module.
    Bindgen {
        module: PathBuf,
        #[arg(long, default_value = "wasm,c11,go,wgsl")]
        targets: String,
        #[arg(long)]
        out: PathBuf,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Convert any `.bf` or `.bf2.json` module into ultra-dense `.bfc` compact wire format and report token reduction.
    Compact {
        module: PathBuf,
        #[arg(long)]
        out: Option<PathBuf>,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Static SSA dominance, type, effect, and totality check on a `.bf` module.
    Check {
        module: PathBuf,
        /// Also enforce the Zero-Crash Proof-Carrying Total Gate on this `.bf` module.
        #[arg(long)]
        strict_total: bool,
        /// Require permission for an effect, such as `net=@may_send`. Needs `--strict-total`.
        #[arg(long = "guard", value_name = "EFFECT=FN", requires = "strict_total", value_parser = parse_guard)]
        guards: Vec<(Effect, String)>,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Emit Flat-SSA JSON or compact wire. Rebuild proof metadata after editing.
    Inspect {
        module: PathBuf,
        /// Emit ultra-dense `.bfc` compact wire format instead of `.bf2.json`.
        #[arg(long)]
        compact: bool,
        /// Emit editable source with symbolic calls and shared structural types.
        #[arg(long, conflicts_with = "compact")]
        source: bool,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Print the part of a `!brief` source file that the named functions depend on, without comments or optional spaces.
    View {
        file: PathBuf,
        /// Functions or constants; none prints the whole file.
        names: Vec<String>,
    },
    /// Print what calls into a `!brief` source file return.
    Try {
        file: PathBuf,
        /// Expressions; none reads `>>> CALL` lines from standard input.
        calls: Vec<String>,
        #[arg(long, default_value_t = 2_000_000_000)]
        max_steps: usize,
    },
    /// Replace or add whole functions in a `!brief` source file, then print what its `>>> CALL` lines return.
    /// `del NAME` takes a definition away. A file that compiles stays as it is if the change does not.
    Edit {
        file: PathBuf,
        /// File with the changed functions; standard input if left out.
        change: Option<PathBuf>,
    },
    /// Extract self-contained Typed-Hole Synthesis Briefs for parallel subagents.
    Holes {
        module: PathBuf,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Run Two-Tier Formal Verification (DBM Zone Prover + Adversarial Counterexamples + QF_BV SMT-LIB2).
    Verify {
        module: PathBuf,
        #[arg(long)]
        emit_smt2: bool,
        #[arg(long)]
        smt_solver: Option<String>,
        #[arg(long, default_value_t = 1_024)]
        max_cases: usize,
        #[arg(long)]
        require_proven: bool,
        #[arg(long)]
        write_certs: bool,
        /// Activate verifier tactic genes (e.g. `tactic.tuple_scalarize`).
        #[arg(long = "gene")]
        genes: Vec<String>,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Execute test declarations on the contiguous Register VM under deterministic budgets.
    Run {
        module: PathBuf,
        #[arg(long)]
        allow_io: bool,
        #[arg(long)]
        allow_partial: bool,
        /// Reverify certified modules locally before eliding redundant contract checks.
        #[arg(long)]
        trust_verified_contracts: bool,
        #[arg(long)]
        trace: bool,
        #[arg(long, default_value_t = 100_000)]
        max_steps: usize,
        #[arg(long, default_value_t = 1_000)]
        max_depth: usize,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Plant one fault at a time and list the ones that no test notices.
    Faults {
        module: PathBuf,
        /// Most faults to try, spread evenly over the functions that some test reaches.
        #[arg(long, default_value_t = 300)]
        limit: usize,
        /// Give a fault that all tests miss to the strict gate as well.
        #[arg(long)]
        proof: bool,
        #[arg(long, default_value_t = 1_000_000)]
        max_steps: usize,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Capture an out-of-band pure execution trace for a single test alias or `#node_id`.
    Trace {
        module: PathBuf,
        target: String,
        #[arg(long)]
        allow_io: bool,
        #[arg(long)]
        allow_partial: bool,
        #[arg(long)]
        trust_verified_contracts: bool,
        #[arg(long, default_value_t = 100_000)]
        max_steps: usize,
        #[arg(long, default_value_t = 1_000)]
        max_depth: usize,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Query one node's signature, dependencies, dependents, holes, certificate, and affected tests.
    Query {
        module: PathBuf,
        target: String,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Emit the content-addressed dependency & alias graph.
    Graph { module: PathBuf },
    /// Apply a checked commuting CAS patch transaction (`upsert`, `fill_hole`, `patch_block`, `set_alias`).
    Patch {
        module: PathBuf,
        transaction: PathBuf,
        output: PathBuf,
        #[arg(long)]
        allow_partial: bool,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Single-turn transactional pipeline: Patch -> Check -> Verify -> Run `affected_tests` -> Atomic Write.
    Commit {
        module: PathBuf,
        transaction: PathBuf,
        output: PathBuf,
        #[arg(long)]
        verify: bool,
        #[arg(long)]
        require_proven: bool,
        #[arg(long)]
        run_affected: bool,
        #[arg(long)]
        allow_io: bool,
        #[arg(long)]
        allow_partial: bool,
        #[arg(long = "gene")]
        genes: Vec<String>,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Assemble the compiler from source, rebuild twice and verify all outputs.
    Bootstrap {
        /// Optional byte-for-byte pin for the Stage 1 compiler.
        #[arg(long)]
        stage1: Option<PathBuf>,
        /// Also build Stage 1 with a previous BAIFAI compiler using expanded types.
        #[arg(long)]
        seed: Option<PathBuf>,
        #[arg(long, default_value = "compiler/compiler.bf2.json")]
        wire: PathBuf,
        #[arg(long, default_value = "examples")]
        corpus_dir: PathBuf,
        #[arg(long)]
        output_stage2: Option<PathBuf>,
        #[arg(long, default_value_t = 500_000_000)]
        max_steps: usize,
    },
    /// Compile Flat-SSA JSON or lowered compact source with a BAIFAI compiler on the pure VM.
    SelfBuild {
        wire: PathBuf,
        output: PathBuf,
        #[arg(long, default_value = "target/baifai/compiler.bf")]
        compiler: PathBuf,
        #[arg(long)]
        allow_partial: bool,
        /// Require byte-for-byte agreement with the host assembler.
        #[arg(long)]
        cross_check: bool,
        #[arg(long, default_value_t = 500_000_000)]
        max_steps: usize,
    },
    /// Start the stateful in-memory JSON-RPC speculative daemon (`fork`, `eval_candidates`, `evolve_report`).
    Serve,
    /// Build a 100%-BAIFAI `.bfp` application graph into `FLAG_TOTAL_PROVEN` `.bf` bytecode + 4K HTML5/C11/PS5/WGSL artifacts.
    AppBuild {
        entry: PathBuf,
        out_dir: PathBuf,
        #[arg(long)]
        fast: bool,
        /// HTML page for the application. `/*{{BAIFAI_GUEST}}*/` marks where the guest module goes.
        #[arg(long)]
        page_host: Option<PathBuf>,
    },
    /// Host a compiled `.bf` multiplayer & WebRTC/FACS live application directly on the Rust BAIFAI Register VM.
    AppServe {
        module: PathBuf,
        #[arg(long)]
        html: PathBuf,
        #[arg(long, default_value = "127.0.0.1:8787")]
        addr: String,
    },
}

fn read_bytes(path: &Path) -> Result<Vec<u8>, Diagnostic> {
    if path == Path::new("-") {
        let mut buf = Vec::new();
        std::io::stdin()
            .read_to_end(&mut buf)
            .map_err(|e| Diagnostic::error("E_IO", e.to_string()))?;
        Ok(buf)
    } else {
        std::fs::read(path).map_err(|e| Diagnostic::error("E_IO", e.to_string()))
    }
}

fn cache_path(module: &Path, args: &CacheArgs) -> Option<PathBuf> {
    if args.no_cache {
        None
    } else {
        Some(args.cache.clone().unwrap_or_else(|| {
            module
                .parent()
                .filter(|p| !p.as_os_str().is_empty())
                .unwrap_or_else(|| Path::new("."))
                .join(".baifai-cache.json")
        }))
    }
}

fn load_active_strain(dir: &Path) -> Option<ActiveStrainConfig> {
    let raw = std::fs::read(dir.join(".baifai-strain.json")).ok()?;
    serde_json::from_slice(&raw).ok()
}

type ResolvedGenes = (BTreeMap<String, LoadedGene>, Vec<String>);

fn resolve_active_genes(
    genes_dir: &Path,
    state_dir: &Path,
    extra_slugs: &[String],
) -> Result<ResolvedGenes, Vec<Diagnostic>> {
    let mut wanted: BTreeSet<String> = extra_slugs.iter().cloned().collect();
    let active_cfg = load_active_strain(state_dir);
    if let Some(cfg) = &active_cfg {
        wanted.extend(cfg.active_genes.iter().cloned());
    }
    if wanted.is_empty() {
        return Ok((BTreeMap::new(), Vec::new()));
    }
    let catalog = load_gene_catalog(genes_dir)?;
    let mut ordered = Vec::new();
    for slug in wanted {
        if let Some(loaded) = catalog.get(&slug) {
            if let Some(cfg) = &active_cfg {
                if let Some(pinned_sha) = cfg.pinned_gene_hashes.get(&slug) {
                    if &loaded.capsule.content_sha256 != pinned_sha {
                        return Err(vec![Diagnostic::error(
                            "E_SUPPLY_CHAIN_GENE_TAMPERED",
                            format!(
                                "active gene '{slug}' on disk ({}) does not match synced strain pin ({pinned_sha})",
                                loaded.capsule.content_sha256
                            ),
                        )]);
                    }
                }
            }
            ordered.push(slug);
        } else {
            return Err(vec![Diagnostic::error(
                "E_GENE_NOT_FOUND",
                format!(
                    "requested gene '{slug}' was not found in {}",
                    genes_dir.display()
                ),
            )]);
        }
    }
    Ok((catalog, ordered))
}

fn update_session_if_tracking<F>(state_dir: &Path, mutator: F)
where
    F: FnOnce(&mut SessionTelemetry),
{
    let strain_cfg = load_active_strain(state_dir);
    let session_file = state_dir.join(".baifai-session.json");
    if strain_cfg.is_none() && !session_file.exists() {
        return;
    }
    let mut tele = SessionTelemetry::load_or_init(&session_file, strain_cfg.as_ref());
    mutator(&mut tele);
    tele.save(&session_file);
}

// The build system pins the rebuilt compiler. Standalone invocations can use
// the bootstrapped guest beside the release/debug directory from any cwd.
fn guest_module(
    module: &baifai::ir::Module,
) -> Result<(baifai::ir::Module, Value), Vec<Diagnostic>> {
    let result = baifai::selfhost::configured_compiler()
        .and_then(|guest| baifai::selfhost::compile_artifact(&guest, module));
    update_session_if_tracking(Path::new("."), |s| match &result {
        Ok((_, build)) => s.total_vm_steps = s.total_vm_steps.saturating_add(build.compile_steps),
        Err(ds) => {
            s.assemble_or_patch_attempts += 1;
            s.failed_check_attempts += 1;
            for d in ds {
                *s.diagnostics_encountered.entry(d.code.clone()).or_default() += 1;
            }
        }
    });
    let (compiled, build) = result?;
    Ok((compiled, build.report))
}

fn track_guest_build(
    wire_len: usize,
    result: Result<baifai::selfhost::Build, Vec<Diagnostic>>,
) -> Result<baifai::selfhost::Build, Vec<Diagnostic>> {
    // One command is one attempt, even for a multi-stage bootstrap. The guest
    // handles core wire directly, so no host Gene Capsule gets credit here.
    update_session_if_tracking(Path::new("."), |s| {
        s.assemble_or_patch_attempts = s.assemble_or_patch_attempts.saturating_add(1);
        match &result {
            Ok(build) => {
                s.last_program_id = Some(build.program_id.clone());
                s.wire_bytes_per_node_avg = (wire_len / build.nodes.max(1)) as u32;
                s.total_vm_steps = s.total_vm_steps.saturating_add(build.compile_steps);
            }
            Err(diagnostics) => {
                s.failed_check_attempts = s.failed_check_attempts.saturating_add(1);
                for d in diagnostics {
                    let count = s.diagnostics_encountered.entry(d.code.clone()).or_default();
                    *count = count.saturating_add(1);
                }
            }
        }
    });
    result
}

fn load_receipts_from_path(path: &Path) -> Result<Vec<EvolutionReceipt>, Diagnostic> {
    if path.is_dir() {
        let mut out = Vec::new();
        let entries =
            std::fs::read_dir(path).map_err(|e| Diagnostic::error("E_IO", e.to_string()))?;
        let mut files: Vec<PathBuf> = entries
            .flatten()
            .map(|e| e.path())
            .filter(|p| p.extension().and_then(|s| s.to_str()) == Some("json"))
            .collect();
        files.sort();
        for f in files {
            let bytes = std::fs::read(&f).map_err(|e| Diagnostic::error("E_IO", e.to_string()))?;
            let r: EvolutionReceipt = serde_json::from_slice(&bytes).map_err(|e| {
                Diagnostic::error("E_RECEIPT_PARSE", format!("{}: {e}", f.display()))
            })?;
            out.push(r);
        }
        return Ok(out);
    }

    let text =
        std::fs::read_to_string(path).map_err(|e| Diagnostic::error("E_IO", e.to_string()))?;
    let trimmed = text.trim();
    if trimmed.starts_with('[') {
        serde_json::from_str::<Vec<EvolutionReceipt>>(trimmed)
            .map_err(|e| Diagnostic::error("E_RECEIPT_PARSE", e.to_string()))
    } else if let Ok(single) = serde_json::from_str::<EvolutionReceipt>(trimmed) {
        Ok(vec![single])
    } else {
        // Newline-delimited JSONL
        let mut out = Vec::new();
        for (idx, line) in trimmed.lines().enumerate() {
            let l = line.trim();
            if l.is_empty() {
                continue;
            }
            let r: EvolutionReceipt = serde_json::from_str(l).map_err(|e| {
                Diagnostic::error("E_RECEIPT_PARSE", format!("line {}: {e}", idx + 1))
            })?;
            out.push(r);
        }
        Ok(out)
    }
}

fn load_checked(module: &Path, cache: &CacheArgs) -> Result<CompileResult, Diagnostic> {
    let bytes = read_bytes(module)?;
    Ok(Compiler::new(cache_path(module, cache)).compile_bytes(&bytes, &module.to_string_lossy()))
}

// Certificates in a file are claims, not authenticated proofs. Elide checks
// only for functions the local verifier independently establishes as proven.
fn load_runtime(
    module: &Path,
    cache: &CacheArgs,
    trust_verified_contracts: bool,
) -> Result<CompileResult, Diagnostic> {
    let mut result = load_checked(module, cache)?;
    if result.success() && trust_verified_contracts {
        let m = result.module.as_mut().unwrap();
        if !m.certs.is_empty() {
            verify_module(m, &VerifyOptions::strict_total());
        }
    }
    Ok(result)
}

fn emit(val: &Value, pretty: bool) {
    let text = if pretty {
        serde_json::to_string_pretty(val).expect("JSON output")
    } else {
        serde_json::to_string(val).expect("JSON output")
    };
    println!("{text}");
}

type ImportedBundle = (
    BTreeMap<String, baifai::ir::Module>,
    BTreeMap<String, String>,
);

fn load_imported_modules(
    wire_path: &Path,
    bytes: &[u8],
    explicit_links: &[PathBuf],
    extra_dir: Option<&Path>,
) -> Result<ImportedBundle, Vec<Diagnostic>> {
    let mut map = BTreeMap::new();
    let mut schemas = BTreeMap::new();
    let base_dir = wire_path.parent().unwrap_or_else(|| Path::new("."));
    let mut load_schema_for = |key: &str, found_bf: Option<&Path>| {
        let rel_bfp = Path::new(key).with_extension("bfp");
        let mut cands = vec![base_dir.join(&rel_bfp)];
        if let Some(f) = found_bf {
            cands.push(f.with_extension("bfp"));
        }
        if let Some(ed) = extra_dir {
            cands.push(ed.join(&rel_bfp));
        }
        cands.push(rel_bfp);
        if let Some(sp) = cands.into_iter().find(|p| p.exists()) {
            if let Ok(txt) = std::fs::read_to_string(&sp) {
                schemas.insert(key.to_owned(), txt);
            }
        }
    };
    for lp in explicit_links {
        let b = read_bytes(lp).map_err(|d| vec![d])?;
        let m = decode_module(&b).map_err(|d| vec![d])?;
        if let Some(fname) = lp.file_name().and_then(|s| s.to_str()) {
            load_schema_for(fname, Some(lp));
            map.insert(fname.to_owned(), m.clone());
        }
        let full_key = lp.to_string_lossy().into_owned();
        load_schema_for(&full_key, Some(lp));
        map.insert(full_key, m);
    }
    if let Ok(src) = std::str::from_utf8(bytes) {
        if baifai::bf2p::needs_bf2p(src) {
            let uses = baifai::bf2p::extract_use_directives(src).map_err(|d| vec![d])?;
            for u in uses {
                if map.contains_key(&u.path) {
                    load_schema_for(&u.path, None);
                    continue;
                }
                let mut candidates = vec![base_dir.join(&u.path)];
                if let Some(ed) = extra_dir {
                    candidates.push(ed.join(&u.path));
                }
                candidates.push(PathBuf::from(&u.path));
                if let Some(found) = candidates.into_iter().find(|p| p.exists()) {
                    let b = read_bytes(&found).map_err(|d| vec![d])?;
                    let m = decode_module(&b).map_err(|d| vec![d])?;
                    load_schema_for(&u.path, Some(&found));
                    map.insert(u.path, m);
                }
            }
        }
    }
    Ok((map, schemas))
}

fn emit_diags(diags: &[Diagnostic], json_output: bool, pretty: bool, ai_brief: bool) -> ExitCode {
    let transformed: Vec<Diagnostic>;
    let slice: &[Diagnostic] = if ai_brief {
        transformed = diags.iter().map(Diagnostic::compact_for_ai).collect();
        &transformed
    } else {
        diags
    };
    if json_output {
        emit(
            &json!({
                "success": false,
                "diagnostics": slice,
            }),
            pretty,
        );
    } else {
        for d in slice {
            eprintln!("{}", d.render());
        }
    }
    ExitCode::FAILURE
}

fn render_check_result(
    result: &CompileResult,
    json_output: bool,
    pretty: bool,
    ai_brief: bool,
) -> ExitCode {
    if json_output {
        let mut dict = result.to_dict(false);
        if ai_brief {
            let compact_ds: Vec<Diagnostic> = result
                .diagnostics
                .iter()
                .map(Diagnostic::compact_for_ai)
                .collect();
            dict["diagnostics"] = json!(compact_ds);
        }
        emit(&dict, pretty);
    } else if result.success() {
        let m = result.module.as_ref().unwrap();
        println!(
            "ok ({}): {} node(s), {} alias(es), {} hole(s); program {}",
            result.status_str(),
            m.nodes.len(),
            m.aliases.len(),
            result.holes.len(),
            &m.program_id()[..12]
        );
    } else {
        for d in &result.diagnostics {
            let cd = if ai_brief {
                d.compact_for_ai()
            } else {
                d.clone()
            };
            eprintln!("{}", cd.render());
        }
    }
    if result.success() {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    }
}

fn parse_guard(text: &str) -> Result<(Effect, String), String> {
    let (effect, guard) = text
        .split_once('=')
        .ok_or("expected EFFECT=FN, such as net=@may_send")?;
    let effect = Effect::ALL
        .into_iter()
        .find(|e| *e != Effect::Diverge && e.as_str() == effect)
        .ok_or_else(|| format!("unknown effect '{effect}'"))?;
    Ok((effect, guard.to_owned()))
}

fn execute(cli: Cli) -> Result<ExitCode, Vec<Diagnostic>> {
    let json_output = cli.json;
    let pretty = cli.pretty;
    let ai_brief = cli.ai_brief;
    match cli.command {
        Command::Schema { guide, compact } => {
            if let Some(profile) = guide {
                let g = baifai::agent::profile_guide(&profile).map_err(|d| vec![d])?;
                if json_output {
                    emit(&g, pretty);
                } else {
                    println!("{}", g["guide"].as_str().unwrap());
                }
            } else {
                let schema = language_schema();
                if compact {
                    emit(&baifai::agent::discovery_index(&schema), pretty);
                } else {
                    emit(&schema, pretty);
                }
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Sync {
            population,
            genes_dir,
            channel,
            seed,
            state_dir,
            trusted_pubkey,
            allow_unsigned,
            verify_binary,
            dry_run_attestation,
        } => {
            let manifest = PopulationManifest::load(&population).map_err(|d| vec![d])?;
            let catalog = load_gene_catalog(&genes_dir)?;
            manifest.verify_integrity(
                Some(&catalog),
                trusted_pubkey.as_deref(),
                !allow_unsigned,
            )?;

            let mut rng = seed.map_or_else(Rng64::from_entropy, Rng64::new);
            let chosen = select_strain_thompson(&manifest, channel.into(), &mut rng);

            for gslug in &chosen.active_genes {
                if !catalog.contains_key(gslug) {
                    return Err(vec![Diagnostic::error(
                        "E_GENE_NOT_FOUND",
                        format!(
                            "selected strain requires gene '{gslug}' missing from {}",
                            genes_dir.display()
                        ),
                    )]);
                }
            }

            let attestation = if let Some(bin_path) = &verify_binary {
                let strain_rec = &manifest.strains[&chosen.strain_id];
                Some(
                    verify_github_artifact_attestation(
                        bin_path,
                        &manifest.repository,
                        strain_rec.artifact.binary_sha256.as_deref(),
                        dry_run_attestation,
                    )
                    .map_err(|d| vec![d])?,
                )
            } else {
                None
            };

            let strain_file = state_dir.join(".baifai-strain.json");
            let mut strain_bytes = serde_json::to_vec_pretty(&chosen).unwrap();
            strain_bytes.push(b'\n');
            atomic_write_bytes(&strain_file, &strain_bytes).map_err(|d| vec![d])?;

            let session_file = state_dir.join(".baifai-session.json");
            let fresh_session = SessionTelemetry {
                strain_id: chosen.strain_id.clone(),
                active_genes: chosen.active_genes.clone(),
                ..Default::default()
            };
            fresh_session.save(&session_file);

            let (shares, _) = estimate_population_probabilities(&manifest, 5_000, 42);
            let payload = json!({
                "selected_strain": chosen,
                "epoch": manifest.epoch,
                "manifest_sha256": manifest.manifest_sha256,
                "signature_verified": !manifest.signatures.is_empty(),
                "attestation": attestation,
                "champion_strain_id": manifest.champion_strain_id,
                "live_download_shares": shares,
            });
            if json_output {
                emit(&payload, pretty);
            } else {
                println!(
                    "synced strain '{}' [genes: {:?}] ({})",
                    payload["selected_strain"]["strain_id"].as_str().unwrap(),
                    payload["selected_strain"]["active_genes"],
                    payload["selected_strain"]["selection_reason"]
                        .as_str()
                        .unwrap()
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Evolve { sub } => execute_evolve(sub, json_output, pretty),

        Command::Assemble {
            wire,
            output,
            allow_partial,
            verify,
            strict_total,
            guards,
            genes,
            genes_dir,
            links,
            verify_dirty,
            cache,
        } => {
            let bytes = read_bytes(&wire).map_err(|d| vec![d])?;
            let state_dir = Path::new(".");
            let (catalog, active_slugs) = resolve_active_genes(&genes_dir, state_dir, &genes)?;
            let loaded_refs: Vec<&LoadedGene> = active_slugs.iter().map(|s| &catalog[s]).collect();
            let active_tactics: BTreeSet<String> = loaded_refs
                .iter()
                .filter(|g| g.capsule.class == GeneClass::VerifierTactic)
                .flat_map(|g| g.capsule.exports.iter().cloned())
                .collect();

            let (imported, schemas) =
                load_imported_modules(&wire, &bytes, &links, output.parent())?;
            let (mut result, mut exercised_genes) = Compiler::new(cache_path(&output, &cache))
                .compile_wire_with_imports_and_schemas(
                    &bytes,
                    &output.to_string_lossy(),
                    &loaded_refs,
                    &imported,
                    &schemas,
                );

            if !result.success() {
                update_session_if_tracking(state_dir, |s| {
                    s.assemble_or_patch_attempts += 1;
                    s.failed_check_attempts += 1;
                    for d in &result.diagnostics {
                        *s.diagnostics_encountered.entry(d.code.clone()).or_insert(0) += 1;
                    }
                });
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            if result.is_partial() && (!allow_partial || strict_total) {
                let code = if strict_total {
                    "E_TOTAL_PARTIAL_FORBIDDEN"
                } else {
                    "E_PARTIAL_MODULE"
                };
                return Err(vec![Diagnostic::error(
                    code,
                    format!(
                        "module contains {} unfilled typed hole(s)",
                        result.holes.len()
                    ),
                )
                .detail("hole_count", result.holes.len())]);
            }
            let (mut module, guest) = guest_module(result.module.as_ref().unwrap())?;
            let dirty_cache_path = output.with_extension("vcache.json");
            if verify_dirty && !cache.no_cache {
                if let Ok(raw) = std::fs::read(&dirty_cache_path) {
                    if let Ok(cached_certs) = serde_json::from_slice::<
                        BTreeMap<baifai::ir::NodeId, VerificationCert>,
                    >(&raw)
                    {
                        for (nid, cert) in cached_certs {
                            if module.nodes.contains_key(&nid) {
                                module.certs.insert(nid, cert);
                            }
                        }
                    }
                }
            }
            let mut verify_reports = Vec::new();
            let mut guarded = Vec::new();
            if strict_total {
                let mut vopts = VerifyOptions::strict_total();
                vopts.enabled_tactics.extend(active_tactics.clone());
                vopts.guards = guards;
                let gate = verify_total_proof_gate(&mut module, &vopts);
                verify_reports = gate.reports;
                guarded = gate.guarded;
                if !gate.passed {
                    update_session_if_tracking(state_dir, |s| {
                        s.assemble_or_patch_attempts += 1;
                        s.failed_check_attempts += 1;
                    });
                    return Err(gate.diagnostics);
                }
            } else if verify {
                let vopts = VerifyOptions {
                    enabled_tactics: active_tactics.clone(),
                    ..VerifyOptions::default()
                };
                verify_reports = verify_module(&mut module, &vopts);
                for r in &verify_reports {
                    if let VerificationCert::Proven { solver, .. } = &r.certificate {
                        for g in &loaded_refs {
                            if g.capsule.class == GeneClass::VerifierTactic
                                && g.capsule.exports.iter().any(|e| solver.contains(e))
                            {
                                exercised_genes.insert(g.capsule.gene_id.clone());
                            }
                        }
                    }
                }
                let refuted = refuted_diagnostics(&verify_reports);
                if !refuted.is_empty() {
                    update_session_if_tracking(state_dir, |s| {
                        s.assemble_or_patch_attempts += 1;
                        s.counterexamples_caught_by_verify += refuted.len() as u32;
                    });
                    return Err(refuted);
                }
            }
            write_module(&output, &module).map_err(|d| vec![d])?;
            if verify_dirty && !cache.no_cache && !module.certs.is_empty() {
                if let Ok(vbytes) = serde_json::to_vec(&module.certs) {
                    let _ = atomic_write_bytes(&dirty_cache_path, &vbytes);
                }
            }
            let avg_bytes = (bytes.len() / module.nodes.len().max(1)) as u32;
            let pid = module.program_id();
            let total_proven = module.total_proven;
            update_session_if_tracking(state_dir, |s| {
                s.assemble_or_patch_attempts += 1;
                s.wire_bytes_per_node_avg = avg_bytes;
                s.last_program_id = Some(pid);
                s.genes_exercised.extend(exercised_genes.iter().cloned());
            });

            result.module = Some(module);
            if json_output {
                let mut payload = result.to_dict(false);
                let obj = payload.as_object_mut().unwrap();
                obj.insert("output".to_owned(), json!(output));
                obj.insert("total_proven".to_owned(), json!(total_proven));
                obj.insert("guest".to_owned(), guest);
                if !exercised_genes.is_empty() {
                    obj.insert("genes_exercised".to_owned(), json!(exercised_genes));
                }
                if verify || strict_total {
                    obj.insert("verification".to_owned(), json!(verify_reports));
                }
                if !guarded.is_empty() {
                    obj.insert("guarded".to_owned(), json!(guarded));
                }
                emit(&payload, pretty);
            } else {
                let m = result.module.as_ref().unwrap();
                println!(
                    "ok ({}{}): wrote {} node(s) to {}; program {}",
                    result.status_str(),
                    if total_proven { ", total-proven" } else { "" },
                    m.nodes.len(),
                    output.display(),
                    &m.program_id()[..12]
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::BuildTotal {
            wire,
            output,
            guards,
            genes,
            genes_dir,
            links,
            verify_dirty,
            cache,
        } => execute(Cli {
            json: json_output,
            pretty,
            ai_brief,
            command: Command::Assemble {
                wire,
                output,
                allow_partial: false,
                verify: true,
                strict_total: true,
                guards,
                genes,
                genes_dir,
                links,
                verify_dirty,
                cache,
            },
        }),

        Command::Bindgen {
            module,
            targets,
            out,
            cache,
        } => {
            let checked = load_checked(&module, &cache).map_err(|d| vec![d])?;
            if !checked.success() {
                return Ok(render_check_result(&checked, json_output, pretty, ai_brief));
            }
            let m = checked.module.as_ref().unwrap();
            let target_list: Vec<String> = targets
                .split(',')
                .map(|s| s.trim().to_owned())
                .filter(|s| !s.is_empty())
                .collect();
            let generated =
                baifai::bindgen::generate_bindings(m, &target_list).map_err(|d| vec![d])?;
            std::fs::create_dir_all(&out)
                .map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?;
            let mut written = Vec::new();
            for (fname, content) in &generated {
                let dest = out.join(fname);
                atomic_write_bytes(&dest, content.as_bytes()).map_err(|d| vec![d])?;
                written.push(dest);
            }
            if json_output {
                emit(
                    &json!({
                        "success": true,
                        "program_id": m.program_id(),
                        "targets": target_list,
                        "files": written,
                    }),
                    pretty,
                );
            } else {
                println!(
                    "bindgen ok: {} file(s) emitted to {} for program {}",
                    written.len(),
                    out.display(),
                    &m.program_id()[..12]
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Compact { module, out, cache } => {
            let raw_bytes = read_bytes(&module).map_err(|d| vec![d])?;
            let result = if raw_bytes.starts_with(b"BAIFAI\0") {
                Compiler::new(cache_path(&module, &cache))
                    .compile_bytes(&raw_bytes, &module.to_string_lossy())
            } else {
                Compiler::new(cache_path(&module, &cache))
                    .compile_wire(&raw_bytes, &module.to_string_lossy())
            };
            if !result.success() {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            let m = result.module.as_ref().unwrap();
            let bfc_text = module_to_compact_wire(m);
            let v2_json = serde_json::to_string(&module_to_wire_json(m)).unwrap();
            let v2_tokens = count_wire_tokens(&v2_json);
            let bfc_tokens = count_wire_tokens(&bfc_text);
            if let Some(out_path) = &out {
                atomic_write_bytes(out_path, bfc_text.as_bytes()).map_err(|d| vec![d])?;
            }
            if json_output {
                emit(
                    &json!({
                        "success": true,
                        "program_id": m.program_id(),
                        "nodes": m.nodes.len(),
                        "v2_json_bytes": v2_json.len(),
                        "bfc_bytes": bfc_text.len(),
                        "byte_reduction_pct": (100.0 * (1.0 - (bfc_text.len() as f64) / (v2_json.len().max(1) as f64))),
                        "v2_json_tokens": v2_tokens,
                        "bfc_tokens": bfc_tokens,
                        "token_reduction_vs_v2_pct": (100.0 * (1.0 - (bfc_tokens as f64) / (v2_tokens.max(1) as f64))),
                        "output": out,
                        "compact_wire": if out.is_none() { Value::String(bfc_text) } else { Value::Null },
                    }),
                    pretty,
                );
            } else if out.is_none() {
                print!("{bfc_text}");
            } else {
                println!(
                    "wrote {} ({} B, {} tokens; -{:.1}% tokens vs .bf2.json)",
                    out.as_ref().unwrap().display(),
                    bfc_text.len(),
                    bfc_tokens,
                    100.0 * (1.0 - (bfc_tokens as f64) / (v2_tokens.max(1) as f64))
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Check {
            module,
            strict_total,
            guards,
            cache,
        } => {
            let mut result = load_checked(&module, &cache).map_err(|d| vec![d])?;
            if result.success() && strict_total {
                let mut m = result.module.take().unwrap();
                let opts = VerifyOptions {
                    guards,
                    ..VerifyOptions::strict_total()
                };
                let gate = verify_total_proof_gate(&mut m, &opts);
                if !gate.passed {
                    return Err(gate.diagnostics);
                }
                result.module = Some(m);
            }
            Ok(render_check_result(&result, json_output, pretty, ai_brief))
        }

        Command::Inspect {
            module,
            compact,
            source,
            cache,
        } => {
            let result = load_checked(&module, &cache).map_err(|d| vec![d])?;
            if !result.success() {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            if source {
                emit(
                    &baifai::source::module_to_source(result.module.as_ref().unwrap())?,
                    pretty,
                );
            } else if compact {
                print!(
                    "{}",
                    module_to_compact_wire(result.module.as_ref().unwrap())
                );
            } else {
                emit(
                    &module_to_wire_json(result.module.as_ref().unwrap()),
                    pretty,
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::View { file, names } => {
            let src = std::fs::read_to_string(&file).map_err(|e| {
                vec![Diagnostic::error(
                    "E_IO",
                    format!("{}: {e}", file.display()),
                )]
            })?;
            let text = baifai::brief::view::view(&src, &names).map_err(brief_failed)?;
            if json_output {
                emit(&json!({ "source": text }), pretty);
            } else {
                print!("{text}");
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Try {
            file,
            calls,
            max_steps,
        } => {
            let src = std::fs::read_to_string(&file).map_err(|e| {
                vec![Diagnostic::error(
                    "E_IO",
                    format!("{}: {e}", file.display()),
                )]
            })?;
            let calls = if calls.is_empty() {
                let text = std::io::read_to_string(std::io::stdin())
                    .map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?;
                baifai::brief::prompts(&text).1
            } else {
                calls
            };
            print!(
                "{}",
                baifai::brief::session(&src, &calls, max_steps).map_err(|d| vec![d])?
            );
            Ok(ExitCode::SUCCESS)
        }

        Command::Edit { file, change } => {
            let io = |p: &std::path::Path, e: std::io::Error| {
                vec![Diagnostic::error("E_IO", format!("{}: {e}", p.display()))]
            };
            // A file that does not exist yet starts as an empty module of its name.
            let src = match std::fs::read_to_string(&file) {
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
                    let stem = file.file_stem().map_or("m".into(), |s| s.to_string_lossy());
                    let name: String = stem
                        .chars()
                        .map(|c| if c.is_ascii_alphanumeric() { c } else { '_' })
                        .collect();
                    format!("!brief {name}\n")
                }
                r => r.map_err(|e| io(&file, e))?,
            };
            let new = match &change {
                Some(p) => std::fs::read_to_string(p).map_err(|e| io(p, e))?,
                None => std::io::read_to_string(std::io::stdin())
                    .map_err(|e| io(std::path::Path::new("-"), e))?,
            };
            if !baifai::brief::is_brief(&src) {
                return Err(vec![Diagnostic::error(
                    "E_BRIEF",
                    "only !brief files can be edited by function",
                )]);
            }
            let (new, calls) = baifai::brief::prompts(&new);
            let text = baifai::brief::view::edit(&src, &new).map_err(brief_failed)?;
            if let Err(mut d) = baifai::brief::compile(&text) {
                // A file that works is never replaced by one that does not. A new one is kept, so
                // that only the wrong parts have to be sent again.
                if !src.trim_end().contains('\n') || baifai::brief::compile(&src).is_err() {
                    std::fs::write(&file, &text).map_err(|e| io(&file, e))?;
                    d.message += "\nsaved; send the functions to change";
                }
                return Err(vec![d]);
            }
            std::fs::write(&file, &text).map_err(|e| io(&file, e))?;
            let shown = if calls.is_empty() {
                String::new()
            } else {
                let (shown, wide) = baifai::brief::session_wide(&text, &calls, 2_000_000_000)
                    .map_err(|d| vec![d])?;
                // The saved program computes what was just shown.
                if let Some(wide) = wide {
                    std::fs::write(&file, wide).map_err(|e| io(&file, e))?;
                }
                shown
            };
            if json_output {
                emit(
                    &json!({ "success": true, "values": shown.lines().collect::<Vec<_>>() }),
                    pretty,
                );
            } else {
                print!("saved\n{shown}");
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Holes { module, cache } => {
            let result = load_checked(&module, &cache).map_err(|d| vec![d])?;
            if !result.success() {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            let m = result.module.as_ref().unwrap();
            emit(
                &json!({
                    "program_id": m.program_id(),
                    "partial": !result.holes.is_empty(),
                    "holes": result.holes,
                }),
                pretty,
            );
            Ok(ExitCode::SUCCESS)
        }

        Command::Verify {
            module,
            emit_smt2,
            smt_solver,
            max_cases,
            require_proven,
            write_certs,
            genes,
            genes_dir,
            cache,
        } => {
            let state_dir = Path::new(".");
            let (catalog, active_slugs) = resolve_active_genes(&genes_dir, state_dir, &genes)?;
            let loaded_refs: Vec<&LoadedGene> = active_slugs.iter().map(|s| &catalog[s]).collect();
            let active_tactics: BTreeSet<String> = loaded_refs
                .iter()
                .filter(|g| g.capsule.class == GeneClass::VerifierTactic)
                .flat_map(|g| g.capsule.exports.iter().cloned())
                .collect();

            let result = load_checked(&module, &cache).map_err(|d| vec![d])?;
            if !result.success() {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            let mut m = result.module.unwrap();
            let mut opts = VerifyOptions {
                max_cases,
                enabled_tactics: active_tactics,
                ..VerifyOptions::default()
            };
            if smt_solver.is_some() {
                opts.smt_solver = smt_solver;
            }
            let reports = verify_module(&mut m, &opts);
            let mut exercised_tactic_genes = BTreeSet::new();
            for r in &reports {
                if let VerificationCert::Proven { solver, .. } = &r.certificate {
                    for g in &loaded_refs {
                        if g.capsule.class == GeneClass::VerifierTactic
                            && g.capsule.exports.iter().any(|e| solver.contains(e))
                        {
                            exercised_tactic_genes.insert(g.capsule.gene_id.clone());
                        }
                    }
                }
            }

            let mut diags = refuted_diagnostics(&reports);
            update_session_if_tracking(state_dir, |s| {
                s.counterexamples_caught_by_verify += diags.len() as u32;
                s.genes_exercised.extend(exercised_tactic_genes);
            });

            if require_proven {
                for r in &reports {
                    if !matches!(r.certificate, VerificationCert::Proven { .. })
                        && !matches!(r.certificate, VerificationCert::Refuted { .. })
                    {
                        diags.push(
                            Diagnostic::error(
                                "E_UNPROVEN",
                                format!(
                                    "function '{}' achieved bounded_pass rather than full deductive proof (--require-proven)",
                                    r.alias.as_deref().unwrap_or(&r.node_id)
                                ),
                            )
                            .node(&r.node_id)
                            .alias_opt(r.alias.as_deref()),
                        );
                    }
                }
            }

            if write_certs && diags.is_empty() {
                write_module(&module, &m).map_err(|d| vec![d])?;
            }

            let mut smt_scripts = serde_json::Map::new();
            if emit_smt2 {
                for node in m.nodes.values() {
                    if let Some(script) = emit_smt2_for_node(&m, node) {
                        let key = m
                            .primary_alias(&node.id)
                            .map(str::to_owned)
                            .unwrap_or_else(|| node.id.to_hex());
                        smt_scripts.insert(key, json!(script));
                    }
                }
            }

            let success = diags.is_empty();
            if json_output || emit_smt2 {
                let mut out = json!({
                    "program_id": m.program_id(),
                    "success": success,
                    "reports": reports,
                    "diagnostics": diags,
                });
                if emit_smt2 {
                    out.as_object_mut()
                        .unwrap()
                        .insert("smt2".to_owned(), Value::Object(smt_scripts));
                }
                emit(&out, pretty);
            } else {
                for r in &reports {
                    let label = r.alias.as_deref().unwrap_or(&r.node_id[..12]);
                    match &r.certificate {
                        VerificationCert::Proven { tier, solver } => {
                            println!("PROVEN  {label} [tier {tier}: {solver}]");
                        }
                        VerificationCert::BoundedPass {
                            cases_tested,
                            solver,
                            ..
                        } => {
                            println!("BOUNDED {label} [{cases_tested} cases: {solver}]");
                        }
                        VerificationCert::Refuted {
                            failure_code,
                            counterexample,
                            ..
                        } => {
                            println!("REFUTED {label} [{failure_code}] cex={counterexample:?}");
                        }
                    }
                }
                for d in &diags {
                    eprintln!("{}", d.render());
                }
            }

            Ok(if success {
                ExitCode::SUCCESS
            } else {
                ExitCode::FAILURE
            })
        }

        Command::Faults {
            module,
            limit,
            proof,
            max_steps,
            cache,
        } => {
            let result = load_checked(&module, &cache).map_err(|d| vec![d])?;
            let Some(m) = result.module.as_ref().filter(|_| result.success()) else {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            };
            let config = VmConfig {
                max_steps,
                ..VmConfig::pure_default()
            };
            let report = plant_faults(m, &config, limit, proof).map_err(|failing| {
                let message = if failing.is_empty() {
                    "the module has no test that could notice a fault".to_owned()
                } else {
                    format!(
                        "tests fail before any fault is planted: {}",
                        failing.join(", ")
                    )
                };
                vec![Diagnostic::error("E_FAULTS_BASELINE", message)]
            })?;
            if json_output {
                let mut payload = serde_json::to_value(&report).unwrap();
                let obj = payload.as_object_mut().unwrap();
                obj.insert("success".to_owned(), json!(true));
                emit(&payload, pretty);
            } else {
                println!(
                    "{} of {} possible faults tried: {} noticed by tests, {} by proof, {} by nothing",
                    report.tried,
                    report.possible,
                    report.noticed_by_tests,
                    report.noticed_by_proof,
                    report.unnoticed.len()
                );
                for f in &report.unnoticed {
                    println!("  {}: {} -> {}", f.function, f.before, f.after);
                }
                if !report.untested.is_empty() {
                    println!("no test reaches: {}", report.untested.join(", "));
                }
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Run {
            module,
            allow_io,
            allow_partial,
            trust_verified_contracts,
            trace,
            max_steps,
            max_depth,
            cache,
        } => {
            let result =
                load_runtime(&module, &cache, trust_verified_contracts).map_err(|d| vec![d])?;
            if !result.success() {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            let mut cfg = VmConfig::pure_default().with_io(allow_io);
            cfg.allow_partial = allow_partial;
            cfg.trust_verified_contracts = trust_verified_contracts;
            cfg.record_trace = trace;
            cfg.max_steps = max_steps;
            cfg.max_depth = max_depth;

            let m = result.module.as_ref().unwrap();
            let tests = run_tests(m, &cfg);
            let run_steps: u64 = tests.iter().map(|t| t.steps as u64).sum();
            update_session_if_tracking(Path::new("."), |s| {
                s.total_vm_steps = s.total_vm_steps.saturating_add(run_steps);
            });

            let success = tests.iter().all(|t| t.passed());
            if json_output {
                let mut payload = result.to_dict(false);
                let obj = payload.as_object_mut().unwrap();
                obj.insert("success".to_owned(), json!(success));
                obj.insert("tests".to_owned(), json!(tests));
                emit(&payload, pretty);
            } else {
                for t in &tests {
                    print!("{}", t.output);
                    println!(
                        "{} {} ({} steps)",
                        if t.passed() { "PASS" } else { "FAIL" },
                        t.name,
                        t.steps
                    );
                    if let Some(d) = &t.diagnostic {
                        eprintln!("{}", d.render());
                    }
                }
                println!(
                    "{}/{} test(s) passed",
                    tests.iter().filter(|t| t.passed()).count(),
                    tests.len()
                );
            }
            Ok(if success {
                ExitCode::SUCCESS
            } else {
                ExitCode::FAILURE
            })
        }

        Command::Trace {
            module,
            target,
            allow_io,
            allow_partial,
            trust_verified_contracts,
            max_steps,
            max_depth,
            cache,
        } => {
            let result =
                load_runtime(&module, &cache, trust_verified_contracts).map_err(|d| vec![d])?;
            if !result.success() {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            let m = result.module.as_ref().unwrap();
            let Some(node) = m.resolve_node(&target) else {
                return Err(vec![Diagnostic::error(
                    "E_QUERY_TARGET",
                    format!("unknown test target '{target}'"),
                )]);
            };
            let mut cfg = VmConfig::pure_default().with_io(allow_io);
            cfg.allow_partial = allow_partial;
            cfg.trust_verified_contracts = trust_verified_contracts;
            cfg.record_trace = true;
            cfg.max_steps = max_steps;
            cfg.max_depth = max_depth;
            let results = run_selected_tests(m, &cfg, Some(&BTreeSet::from([node.id])));
            let Some(tr) = results.into_iter().next() else {
                return Err(vec![Diagnostic::error(
                    "E_QUERY_TARGET",
                    format!("target '{target}' is not a test node"),
                )]);
            };
            let ok = tr.passed();
            emit(&serde_json::to_value(&tr).unwrap(), pretty);
            Ok(if ok {
                ExitCode::SUCCESS
            } else {
                ExitCode::FAILURE
            })
        }

        Command::Query {
            module,
            target,
            cache,
        } => {
            let result = load_checked(&module, &cache).map_err(|d| vec![d])?;
            if !result.success() {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            let q = query(result.module.as_ref().unwrap(), &target).map_err(|d| vec![d])?;
            emit(&q, pretty);
            Ok(ExitCode::SUCCESS)
        }

        Command::Graph { module } => {
            let bytes = read_bytes(&module).map_err(|d| vec![d])?;
            let m = decode_module(&bytes).map_err(|d| vec![d])?;
            emit(&graph(&m), pretty);
            Ok(ExitCode::SUCCESS)
        }

        Command::Patch {
            module,
            transaction,
            output,
            allow_partial,
            cache,
        } => {
            let base =
                decode_module(&read_bytes(&module).map_err(|d| vec![d])?).map_err(|d| vec![d])?;
            let tx: PatchTransaction = serde_json::from_slice(
                &read_bytes(&transaction).map_err(|d| vec![d])?,
            )
            .map_err(|e| {
                vec![Diagnostic::error(
                    "E_PATCH",
                    format!("invalid patch transaction JSON: {e}"),
                )]
            })?;
            let (patched, _) = apply_patch(&base, &tx)?;
            let result = Compiler::new(cache_path(&output, &cache))
                .compile_module(patched, &output.to_string_lossy());
            if !result.success() {
                update_session_if_tracking(Path::new("."), |s| {
                    s.assemble_or_patch_attempts += 1;
                    s.failed_check_attempts += 1;
                });
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            if result.is_partial() && !allow_partial {
                return Err(vec![Diagnostic::error(
                    "E_PARTIAL_MODULE",
                    "patched module still contains typed holes; pass --allow-partial",
                )]);
            }
            let (guest, _) = guest_module(result.module.as_ref().unwrap())?;
            write_module(&output, &guest).map_err(|d| vec![d])?;
            update_session_if_tracking(Path::new("."), |s| {
                s.assemble_or_patch_attempts += 1;
                s.last_program_id = Some(result.module.as_ref().unwrap().program_id());
            });
            if json_output {
                let mut payload = result.to_dict(false);
                payload
                    .as_object_mut()
                    .unwrap()
                    .insert("output".to_owned(), json!(output));
                emit(&payload, pretty);
            } else {
                let m = result.module.as_ref().unwrap();
                println!(
                    "ok ({}): patched {} node(s) -> {}; program {}",
                    result.status_str(),
                    m.nodes.len(),
                    output.display(),
                    &m.program_id()[..12]
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Commit {
            module,
            transaction,
            output,
            verify,
            require_proven,
            run_affected,
            allow_io,
            allow_partial,
            genes,
            genes_dir,
            cache,
        } => {
            let state_dir = Path::new(".");
            let (catalog, active_slugs) = resolve_active_genes(&genes_dir, state_dir, &genes)?;
            let active_tactics: BTreeSet<String> = active_slugs
                .iter()
                .map(|s| &catalog[s])
                .filter(|g| g.capsule.class == GeneClass::VerifierTactic)
                .flat_map(|g| g.capsule.exports.iter().cloned())
                .collect();

            let base =
                decode_module(&read_bytes(&module).map_err(|d| vec![d])?).map_err(|d| vec![d])?;
            let tx: PatchTransaction = serde_json::from_slice(
                &read_bytes(&transaction).map_err(|d| vec![d])?,
            )
            .map_err(|e| {
                vec![Diagnostic::error(
                    "E_PATCH",
                    format!("invalid patch transaction JSON: {e}"),
                )]
            })?;
            let (patched, touched) = apply_patch(&base, &tx)?;
            let mut result = Compiler::new(cache_path(&output, &cache))
                .compile_module(patched, &output.to_string_lossy());
            if !result.success() {
                update_session_if_tracking(state_dir, |s| {
                    s.assemble_or_patch_attempts += 1;
                    s.failed_check_attempts += 1;
                });
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            if result.is_partial() && !allow_partial {
                return Err(vec![Diagnostic::error(
                    "E_PARTIAL_MODULE",
                    "committed module still contains typed holes; pass --allow-partial",
                )]);
            }

            let mut m = result.module.take().unwrap();
            let mut v_reports = Vec::new();
            if verify || require_proven {
                let vopts = VerifyOptions {
                    enabled_tactics: active_tactics,
                    ..VerifyOptions::default()
                };
                v_reports = verify_module(&mut m, &vopts);
                let mut v_diags = refuted_diagnostics(&v_reports);
                if require_proven {
                    for r in &v_reports {
                        if !matches!(r.certificate, VerificationCert::Proven { .. })
                            && !matches!(r.certificate, VerificationCert::Refuted { .. })
                        {
                            v_diags.push(
                                Diagnostic::error(
                                    "E_UNPROVEN",
                                    format!(
                                        "function '{}' was not deductively proven (--require-proven)",
                                        r.alias.as_deref().unwrap_or(&r.node_id)
                                    ),
                                )
                                .node(&r.node_id),
                            );
                        }
                    }
                }
                if !v_diags.is_empty() {
                    return Err(v_diags);
                }
            }

            let mut test_results = Vec::new();
            if run_affected {
                let affected = affected_test_ids(&m, &touched);
                let mut cfg = VmConfig::pure_default().with_io(allow_io);
                cfg.allow_partial = allow_partial;
                test_results = run_selected_tests(&m, &cfg, Some(&affected));
                let failed: Vec<Diagnostic> = test_results
                    .iter()
                    .filter_map(|t| t.diagnostic.clone())
                    .collect();
                if !failed.is_empty() {
                    if json_output {
                        emit(
                            &json!({
                                "success": false,
                                "tests": test_results,
                                "diagnostics": failed,
                            }),
                            pretty,
                        );
                        return Ok(ExitCode::FAILURE);
                    }
                    return Err(failed);
                }
            }

            let (m, _) = guest_module(&m)?;
            write_module(&output, &m).map_err(|d| vec![d])?;
            update_session_if_tracking(state_dir, |s| {
                s.assemble_or_patch_attempts += 1;
                s.last_program_id = Some(m.program_id());
            });
            result.module = Some(m);
            if json_output {
                let mut payload = result.to_dict(false);
                let obj = payload.as_object_mut().unwrap();
                obj.insert("output".to_owned(), json!(output));
                if verify {
                    obj.insert("verification".to_owned(), json!(v_reports));
                }
                if run_affected {
                    obj.insert("tests".to_owned(), json!(test_results));
                }
                emit(&payload, pretty);
            } else {
                let m = result.module.as_ref().unwrap();
                println!(
                    "committed ({}): {} node(s), {} verified, {} affected test(s) passed -> {}; program {}",
                    result.status_str(),
                    m.nodes.len(),
                    v_reports.len(),
                    test_results.len(),
                    output.display(),
                    &m.program_id()[..12]
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Bootstrap {
            stage1,
            seed,
            wire,
            corpus_dir,
            output_stage2,
            max_steps,
        } => {
            let read = |p: &Path| {
                read_bytes(p).map_err(|d| vec![d.detail("path", p.display().to_string())])
            };
            let source = read(&wire)?;
            let pin = stage1.as_deref().map(read).transpose()?;
            let seed = seed.as_deref().map(read).transpose()?;
            let result = baifai::selfhost::bootstrap(
                &source,
                pin.as_deref(),
                seed.as_deref(),
                max_steps,
                |name| {
                    Ok((
                        read(&corpus_dir.join(format!("{name}.wire.json")))?,
                        read(&corpus_dir.join(format!("{name}.bf")))?,
                    ))
                },
            );
            let build = track_guest_build(source.len(), result)?;
            if let Some(path) = output_stage2 {
                atomic_write_bytes(&path, &build.bytes).map_err(|d| vec![d])?;
            }
            if json_output {
                emit(&build.report, pretty);
            } else {
                println!(
                    "BOOTSTRAP FIXED POINT VERIFIED: Stage 1 == Stage 2 == Stage 3 ({} bytes)\n  sha256: {}\n  {} corpus matches, {} guest tests",
                    build.bytes.len(),
                    baifai::selfhost::sha256_hex(&build.bytes),
                    baifai::selfhost::CORPUS.len(),
                    build.report["meta_vm_tests"].as_array().unwrap().len()
                );
            }
            Ok(ExitCode::SUCCESS)
        }
        Command::SelfBuild {
            wire,
            output,
            compiler,
            allow_partial,
            cross_check,
            max_steps,
        } => {
            let guest = read_bytes(&compiler)
                .map_err(|d| vec![d.detail("path", compiler.display().to_string())])?;
            let source = read_bytes(&wire).map_err(|d| vec![d])?;
            let (imported, schemas) = load_imported_modules(&wire, &source, &[], output.parent())?;
            let result = if !imported.is_empty() || !schemas.is_empty() {
                let (checked, _) = Compiler::without_cache().compile_wire_with_imports_and_schemas(
                    &source,
                    &wire.to_string_lossy(),
                    &[],
                    &imported,
                    &schemas,
                );
                if !checked.success() {
                    Err(checked.diagnostics)
                } else {
                    baifai::selfhost::compile_lowered(
                        &guest,
                        checked.module.as_ref().unwrap(),
                        max_steps,
                        allow_partial,
                    )
                }
            } else {
                baifai::selfhost::self_build(&guest, &source, max_steps, allow_partial, cross_check)
            };
            let mut build = track_guest_build(source.len(), result)?;
            atomic_write_bytes(&output, &build.bytes).map_err(|d| vec![d])?;
            build.report["output"] = json!(output);
            if json_output {
                emit(&build.report, pretty);
            } else {
                println!(
                    "BAIFAI compiled {} bytes -> {}",
                    build.bytes.len(),
                    output.display()
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Serve => {
            run_stdio_daemon().map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?;
            Ok(ExitCode::SUCCESS)
        }
        Command::AppBuild {
            entry,
            out_dir,
            fast,
            page_host,
        } => {
            let report = app_host::build_baifai_app(&entry, &out_dir, fast, page_host.as_deref())?;
            if json_output {
                emit(&report, pretty);
            } else {
                println!(
                    "app-build ok: program {} -> {}",
                    &report["program_id"].as_str().unwrap_or("")[..12],
                    report["app_4k_html"].as_str().unwrap_or("")
                );
            }
            Ok(ExitCode::SUCCESS)
        }
        Command::AppServe { module, html, addr } => {
            app_host::serve_baifai_app(&module, &html, &addr)?;
            Ok(ExitCode::SUCCESS)
        }
    }
}

// Run a new check on the in-memory candidate before creating a signature.
// Neither a stored report nor a caller-provided "passed" flag is accepted.
fn promotion_gate(manifest: &PopulationManifest) -> Result<Value, Vec<Diagnostic>> {
    use std::io::Write;
    use std::process::{Command, Stdio};
    let fail = |s: &str| vec![Diagnostic::error("E_EVOLUTION_GATE", s)];
    let io = |e: std::io::Error| fail(&e.to_string());
    let catalog = load_gene_catalog(Path::new("genes"))?;
    manifest.verify_integrity(Some(&catalog), None, false)?;
    if manifest.manifest_sha256 != manifest.compute_canonical_sha256() {
        return Err(fail("missing candidate digest"));
    }
    for strain in manifest.strains.values() {
        let genes: Vec<_> = strain.genes.iter().map(|g| &catalog[g]).collect();
        baifai::genes::check_gene_combination(&genes).map_err(|d| vec![d])?;
    }
    let script = Path::new("evolution/gate.py");
    if std::fs::read(script).map_err(io)? != include_bytes!("../evolution/gate.py")
        || std::env::current_exe()
            .map_err(io)?
            .canonicalize()
            .map_err(io)?
            != Path::new("target/release/baifai")
                .canonicalize()
                .map_err(io)?
    {
        return Err(fail(
            "run the release CLI from its matching BAIFAI checkout",
        ));
    }
    let python = if Path::new("target/bench-env/bin/python").exists() {
        "target/bench-env/bin/python"
    } else {
        "python3"
    };
    let mut child = Command::new(python)
        .args(["-B", "evolution/gate.py"])
        .env_remove("BAIFAI_ROOT_KEY_JSON")
        .env_remove("BAIFAI_ROOT_SIGNING_KEY")
        .env_remove("GITHUB_TOKEN")
        .env_remove("GH_TOKEN")
        .env_remove("PYTHONPATH")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .map_err(io)?;
    let sent = child
        .stdin
        .take()
        .unwrap()
        .write_all(&serde_json::to_vec(manifest).unwrap());
    let result = child.wait_with_output().map_err(io)?;
    sent.map_err(io)?;
    if !result.status.success() {
        return Err(fail(
            "promotion checks failed. No population change authorized",
        ));
    }
    let proof: Value =
        serde_json::from_slice(&result.stdout).map_err(|_| fail("invalid promotion evidence"))?;
    if proof["gate"]["eligible"] != true
        || proof["gate"]["manifest_sha256"] != manifest.manifest_sha256
        || proof["prover_revision"] != include_str!("../evolution/prover.lock").trim()
        || !["rows", "regions"]
            .iter()
            .all(|k| proof["gate"][k].as_u64().unwrap_or(0) > 0)
    {
        return Err(fail("missing, stale or mismatched promotion evidence"));
    }
    Ok(proof)
}

// Never replace a signed population with an unsigned simulation. A fresh
// signature must verify under the ledger's existing roots before persistence.
fn save_population_update(
    manifest: &mut PopulationManifest,
    population: &Path,
    out: Option<&Path>,
    key: Option<&Path>,
    was_signed: bool,
) -> Result<bool, Vec<Diagnostic>> {
    if let Some(key) = key {
        promotion_gate(manifest)?;
        let kf = SigningKeyFile::load(key).map_err(|d| vec![d])?;
        manifest.sign_with_seed(&kf.seed_bytes().map_err(|d| vec![d])?, false);
        manifest.verify_integrity(None, None, true)?;
    } else {
        if was_signed && out.is_none() {
            return Ok(false);
        }
        let dest = out.unwrap_or(population);
        if (was_signed && dest == population)
            || (dest.exists()
                && PopulationManifest::load(dest)
                    .is_ok_and(|existing| !existing.signatures.is_empty()))
        {
            return Err(vec![Diagnostic::error(
                "E_UNSIGNED_UPDATE",
                "an unsigned preview cannot replace a signed population. Use a new --out path",
            )]);
        }
    }
    manifest
        .save(out.unwrap_or(population))
        .map_err(|d| vec![d])?;
    Ok(true)
}

fn benchmark_population(path: Option<&Path>) -> Result<Option<String>, Vec<Diagnostic>> {
    path.map(|path| {
        let m = PopulationManifest::load(path).map_err(|d| vec![d])?;
        m.verify_integrity(None, None, true)?;
        Ok(m.manifest_sha256)
    })
    .transpose()
}

fn execute_evolve(
    sub: EvolveCommand,
    json_output: bool,
    pretty: bool,
) -> Result<ExitCode, Vec<Diagnostic>> {
    match sub {
        EvolveCommand::Keygen { out } => {
            let seed = generate_ed25519_seed().map_err(|d| vec![d])?;
            let kf = SigningKeyFile::from_seed(&seed);
            let mut bytes = serde_json::to_vec_pretty(&kf).unwrap();
            bytes.push(b'\n');
            atomic_write_bytes(&out, &bytes).map_err(|d| vec![d])?;
            emit(
                &json!({
                    "key_id": kf.key_id,
                    "algorithm": kf.algorithm,
                    "public_key_hex": kf.public_key_hex,
                    "keyfile": out,
                }),
                pretty,
            );
            Ok(ExitCode::SUCCESS)
        }

        EvolveCommand::Gate { population } => {
            let manifest = PopulationManifest::load(&population).map_err(|d| vec![d])?;
            let proof = promotion_gate(&manifest)?;
            emit(&proof, pretty);
            Ok(ExitCode::SUCCESS)
        }
        EvolveCommand::SignManifest {
            population,
            signing_key,
            register_trusted_root,
            out,
        } => {
            let kf = SigningKeyFile::load(&signing_key).map_err(|d| vec![d])?;
            let seed = kf.seed_bytes().map_err(|d| vec![d])?;
            let raw = std::fs::read(&population)
                .map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?;
            let mut manifest: PopulationManifest = serde_json::from_slice(&raw)
                .map_err(|e| vec![Diagnostic::error("E_EVOLVE_SCHEMA", e.to_string())])?;
            if register_trusted_root {
                manifest
                    .trusted_root_pubkeys
                    .insert(kf.key_id.clone(), kf.public_key_hex.clone());
            }
            manifest.reseal_unsigned(Some(manifest.prev_manifest_sha256.clone()));
            promotion_gate(&manifest)?;
            manifest.sign_with_seed(&seed, false);
            manifest.verify_integrity(None, None, true)?;
            let target_out = out.as_ref().unwrap_or(&population);
            manifest.save(target_out).map_err(|d| vec![d])?;
            emit(
                &json!({
                    "signed": true,
                    "epoch": manifest.epoch,
                    "prev_manifest_sha256": manifest.prev_manifest_sha256,
                    "manifest_sha256": manifest.manifest_sha256,
                    "signer_key_id": kf.key_id,
                    "public_key_hex": kf.public_key_hex,
                }),
                pretty,
            );
            Ok(ExitCode::SUCCESS)
        }

        EvolveCommand::VerifyManifest {
            population,
            genes_dir,
            trusted_pubkey,
        } => {
            let manifest = PopulationManifest::load(&population).map_err(|d| vec![d])?;
            let catalog = load_gene_catalog(&genes_dir)?;
            manifest.verify_integrity(Some(&catalog), trusted_pubkey.as_deref(), true)?;
            emit(
                &json!({
                    "verified": true,
                    "epoch": manifest.epoch,
                    "prev_manifest_sha256": manifest.prev_manifest_sha256,
                    "manifest_sha256": manifest.manifest_sha256,
                    "signatures": manifest.signatures.len(),
                    "pinned_genes_verified": catalog.len(),
                }),
                pretty,
            );
            Ok(ExitCode::SUCCESS)
        }

        EvolveCommand::Status {
            state_dir,
            population,
        } => {
            let active = load_active_strain(&state_dir);
            let session = SessionTelemetry::load_or_init(
                &state_dir.join(".baifai-session.json"),
                active.as_ref(),
            );
            let pop_summary = PopulationManifest::load(&population).ok().map(|m| {
                let (shares, win_p) = estimate_population_probabilities(&m, 5_000, 7);
                json!({
                    "epoch": m.epoch,
                    "champion": m.champion_strain_id,
                    "safety_floor": m.safety_floor,
                    "strain_count": m.strains.len(),
                    "live_download_shares": shares,
                    "win_probabilities_vs_champion": win_p,
                })
            });

            emit(
                &json!({
                    "active_strain": active,
                    "session_telemetry": session,
                    "population": pop_summary,
                }),
                pretty,
            );
            Ok(ExitCode::SUCCESS)
        }

        EvolveCommand::Report {
            module,
            submitter,
            fit,
            friction_category,
            friction_node,
            counterfactual,
            additional_proposals,
            signing_key,
            state_dir,
            genes_dir,
            out,
            submit,
            repo,
            dry_run,
        } => {
            let mod_bytes = read_bytes(&module).map_err(|d| vec![d])?;
            let active = load_active_strain(&state_dir);
            let session = SessionTelemetry::load_or_init(
                &state_dir.join(".baifai-session.json"),
                active.as_ref(),
            );
            let (catalog, active_slugs) = resolve_active_genes(&genes_dir, &state_dir, &[])?;
            let tactics: BTreeSet<String> = active_slugs
                .iter()
                .map(|s| &catalog[s])
                .filter(|g| g.capsule.class == GeneClass::VerifierTactic)
                .flat_map(|g| g.capsule.exports.iter().cloned())
                .collect();

            let cf_parsed: Option<CounterfactualWitness> = match counterfactual {
                None => None,
                Some(raw) => {
                    let text = if let Some(path_str) = raw.strip_prefix('@') {
                        std::fs::read_to_string(path_str)
                            .map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?
                    } else {
                        raw
                    };
                    Some(serde_json::from_str(&text).map_err(|e| {
                        vec![Diagnostic::error(
                            "E_RECEIPT_COUNTERFACTUAL",
                            format!("invalid counterfactual JSON: {e}"),
                        )]
                    })?)
                }
            };

            let extra_parsed: Vec<FrictionProposal> = match additional_proposals {
                None => Vec::new(),
                Some(raw) => {
                    let text = if let Some(path_str) = raw.strip_prefix('@') {
                        std::fs::read_to_string(path_str)
                            .map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?
                    } else {
                        raw
                    };
                    serde_json::from_str(&text).map_err(|e| {
                        vec![Diagnostic::error(
                            "E_RECEIPT_COUNTERFACTUAL",
                            format!("invalid additional_proposals JSON: {e}"),
                        )]
                    })?
                }
            };

            let seed_opt = match &signing_key {
                None => None,
                Some(kp) => {
                    let kf = SigningKeyFile::load(kp).map_err(|d| vec![d])?;
                    Some(kf.seed_bytes().map_err(|d| vec![d])?)
                }
            };

            let assessment = FrictionAssessment {
                fit_for_task: fit.into(),
                friction_category,
                friction_node_id: friction_node,
                counterfactual: cf_parsed,
                additional_proposals: extra_parsed,
            };

            let receipt = build_and_sign_verified_receipt(
                &mod_bytes,
                &session,
                &submitter,
                assessment,
                &tactics,
                seed_opt.as_ref(),
            )?;

            if let Some(out_path) = &out {
                let mut rbytes = serde_json::to_vec_pretty(&receipt).unwrap();
                rbytes.push(b'\n');
                atomic_write_bytes(out_path, &rbytes).map_err(|d| vec![d])?;
            }

            let gh_result = if submit || dry_run {
                let target_repo = repo.as_deref().unwrap_or("baifai-lang/baifai");
                Some(submit_receipt_github(&receipt, target_repo, dry_run).map_err(|d| vec![d])?)
            } else {
                None
            };

            let mut payload = serde_json::to_value(&receipt).unwrap();
            if let Some(gh) = gh_result {
                payload
                    .as_object_mut()
                    .unwrap()
                    .insert("github_submission".to_owned(), gh);
            }
            emit(&payload, pretty);
            Ok(ExitCode::SUCCESS)
        }

        EvolveCommand::Propose {
            gene_dir,
            repo,
            submit_pr,
            dry_run,
        } => {
            let loaded = load_and_validate_gene_dir(&gene_dir)?;
            let gh_payload = if submit_pr || dry_run {
                let target_repo = repo.as_deref().unwrap_or("baifai-lang/baifai");
                Some(
                    prepare_gene_pr_payload(&loaded.capsule, target_repo, dry_run)
                        .map_err(|d| vec![d])?,
                )
            } else {
                None
            };
            emit(
                &json!({
                    "valid": true,
                    "capsule": loaded.capsule,
                    "metabolic_tax": loaded.capsule.metabolic_tax(),
                    "github_pr": gh_payload,
                }),
                pretty,
            );
            Ok(ExitCode::SUCCESS)
        }

        EvolveCommand::Quarantine {
            root,
            pr_branch,
            changed_files,
        } => {
            let mut rep = run_quarantine_audit(&root);
            if let Some(branch) = &pr_branch {
                if let Err(pr_diags) = verify_pr_structural_boundary(branch, &changed_files) {
                    rep.passed = false;
                    rep.diagnostics.extend(pr_diags);
                }
            }
            let passed = rep.passed;
            if json_output {
                emit(&serde_json::to_value(&rep).unwrap(), pretty);
            } else if passed {
                println!(
                    "quarantine PASSED: forbid(unsafe_code)={}, cargo_locked={}, sandbox_clean={}, manifest_sig={}, {} receipt(s) verified, {} gene(s) verified, {} golden module(s) replayed",
                    rep.forbid_unsafe_enforced,
                    rep.cargo_supply_chain_locked,
                    rep.capability_sandbox_clean,
                    rep.manifest_signature_verified,
                    rep.verified_epoch_receipts,
                    rep.validated_genes.len(),
                    rep.replayed_golden_modules.len()
                );
            } else {
                for d in &rep.diagnostics {
                    eprintln!("{}", d.render());
                }
            }
            Ok(if passed {
                ExitCode::SUCCESS
            } else {
                ExitCode::FAILURE
            })
        }

        EvolveCommand::Compare {
            plan,
            results,
            population,
        } => {
            let population = benchmark_population(population.as_deref())?;
            let report = baifai::benchmark::compare(
                &read_bytes(&plan).map_err(|d| vec![d])?,
                &read_bytes(&results).map_err(|d| vec![d])?,
                population.as_deref(),
            )
            .map_err(|d| vec![d])?;
            emit(&report, pretty);
            Ok(ExitCode::SUCCESS)
        }

        EvolveCommand::Assess {
            study,
            root,
            population,
        } => {
            let population = benchmark_population(population.as_deref())?;
            let report = baifai::benchmark::assess(
                &read_bytes(&study).map_err(|d| vec![d])?,
                &root,
                population.as_deref(),
            )?;
            emit(&report, pretty);
            Ok(ExitCode::SUCCESS)
        }
        EvolveCommand::Score {
            population,
            receipts,
            out,
            auto_promote,
            signing_key,
        } => {
            let mut manifest = PopulationManifest::load(&population).map_err(|d| vec![d])?;
            let was_signed = !manifest.signatures.is_empty();
            let parsed_receipts = load_receipts_from_path(&receipts).map_err(|d| vec![d])?;
            let report = score_epoch(&mut manifest, &parsed_receipts, auto_promote);
            if auto_promote && signing_key.is_none() {
                promotion_gate(&manifest)?;
            }
            let written = save_population_update(
                &mut manifest,
                &population,
                out.as_deref(),
                signing_key.as_deref(),
                was_signed,
            )?;
            let mut payload = json!(report);
            payload["population_written"] = json!(written);
            emit(&payload, pretty);
            Ok(ExitCode::SUCCESS)
        }

        EvolveCommand::Recombine {
            population,
            genes_dir,
            min_win_prob,
            max_new,
            out,
            signing_key,
        } => {
            let mut manifest = PopulationManifest::load(&population).map_err(|d| vec![d])?;
            let was_signed = !manifest.signatures.is_empty();
            let catalog = load_gene_catalog(&genes_dir)?;
            let report = recombine_population(&mut manifest, &catalog, min_win_prob, max_new);
            let written = save_population_update(
                &mut manifest,
                &population,
                out.as_deref(),
                signing_key.as_deref(),
                was_signed,
            )?;
            let mut payload = json!(report);
            payload["population_written"] = json!(written);
            emit(&payload, pretty);
            Ok(ExitCode::SUCCESS)
        }

        EvolveCommand::Replay {
            receipt,
            module,
            population,
            genes_dir,
        } => {
            let r: EvolutionReceipt =
                serde_json::from_slice(&read_bytes(&receipt).map_err(|d| vec![d])?)
                    .map_err(|e| vec![Diagnostic::error("E_RECEIPT_PARSE", e.to_string())])?;
            let manifest = PopulationManifest::load(&population).map_err(|d| vec![d])?;
            let catalog = load_gene_catalog(&genes_dir)?;
            manifest.verify_integrity(Some(&catalog), None, true)?;
            r.verify_cryptography_and_soundness(&manifest, true)
                .map_err(|d| vec![d])?;
            let tactics = manifest.strains[&r.strain_id]
                .genes
                .iter()
                .filter_map(|slug| catalog.get(slug))
                .filter(|gene| gene.capsule.class == GeneClass::VerifierTactic)
                .flat_map(|gene| gene.capsule.exports.iter().cloned())
                .collect();
            r.verify_against_module(&read_bytes(&module).map_err(|d| vec![d])?, &tactics)?;
            emit(
                &json!({"success":true,"receipt_id":r.receipt_id,"program_id":r.usage_proof.final_program_id,"module_counters_verified":true,"minimum_steps_verified":true}),
                pretty,
            );
            Ok(ExitCode::SUCCESS)
        }

        EvolveCommand::Cluster {
            population,
            receipts,
            min_identities,
            genes_dir,
            out_backlog,
        } => {
            let mut parsed = load_receipts_from_path(&receipts).map_err(|d| vec![d])?;
            let before = parsed.len();
            if let Some(path) = population {
                let manifest = PopulationManifest::load(&path).map_err(|d| vec![d])?;
                manifest.verify_integrity(None, None, true)?;
                parsed.retain(|r| r.verify_cryptography_and_soundness(&manifest, true).is_ok());
            }
            let clusters = cluster_friction_receipts(&parsed, min_identities);
            let catalog = load_gene_catalog(&genes_dir)?;
            let backlog = build_feedback_backlog(&clusters, &catalog);
            if let Some(backlog_path) = &out_backlog {
                let doc = json!({
                    "total_proposals_tracked": backlog.len(),
                    "active_genes_count": backlog.iter().filter(|b| b.lifecycle_status == "active_gene").count(),
                    "integrated_core_count": backlog.iter().filter(|b| b.lifecycle_status == "integrated_core").count(),
                    "queued_next_ir_version_count": backlog.iter().filter(|b| b.lifecycle_status == "queued_next_ir_version").count(),
                    "items": backlog,
                });
                let mut bytes = serde_json::to_vec_pretty(&doc).unwrap();
                bytes.push(b'\n');
                atomic_write_bytes(backlog_path, &bytes).map_err(|d| vec![d])?;
            }
            emit(
                &json!({
                    "rejected_by_population":before-parsed.len(),
                    "clusters": clusters,
                    "backlog": backlog,
                }),
                pretty,
            );
            Ok(ExitCode::SUCCESS)
        }
    }
}

fn brief_failed(e: baifai::brief::Fail) -> Vec<Diagnostic> {
    vec![Diagnostic::error("E_BRIEF", e.msg).detail("line", e.line)]
}

fn main() -> ExitCode {
    let cli = Cli::parse();
    let json_output = cli.json;
    let pretty = cli.pretty;
    let ai_brief = cli.ai_brief;
    match execute(cli) {
        Ok(code) => code,
        Err(diags) => emit_diags(&diags, json_output, pretty, ai_brief),
    }
}
