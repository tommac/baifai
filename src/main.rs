#![forbid(unsafe_code)]

mod app_host;

use baifai::agent::{affected_test_ids, apply_patch, graph, language_schema, query, read_patch};
use baifai::bf2p::Beside;
use baifai::binary::{
    atomic_write_bytes, decode_module, encode_module, old_name, set_aside, write_files,
    write_module, FileLock, MODULE_START,
};
use baifai::compact::{count_wire_tokens, module_to_compact_source, module_to_compact_text};
use baifai::compiler::{name_unread, unread_note};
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
use baifai::ir::{Effect, Module, NodeId, VerificationCert};
use baifai::serve::run_stdio_daemon;
use baifai::verify::{
    check_solver, emit_smt2_for_node, name_skipped, refuted_diagnostics, skipped_diagnostics,
    skipped_fns, verify_module, verify_total_proof_gate, NodeVerifyReport, VerifyOptions,
};
use baifai::vm::{run_selected_tests, run_tests, under_all_names, TestResult, VmConfig};
use baifai::wire::{is_json_wire_input, module_to_wire_json};
use baifai::{CompileResult, Compiler};
use clap::error::ErrorKind;
use clap::{Args, CommandFactory, Parser, Subcommand, ValueEnum};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::io::{Read, Write};
use std::path::{Component, Path, PathBuf};
use std::process::ExitCode;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::Duration;

/// Prints what the command answers. The macros of the standard library panic if nobody reads it.
fn say(text: &str) {
    let mut out = std::io::stdout();
    if let Err(why) = out.write_all(text.as_bytes()).and_then(|()| out.flush()) {
        end_unheard(&why);
    }
}

/// Ends the command because its answer can't be written: without a word if nobody reads it any more, as in `baifai compact x.bf | head`.
fn end_unheard(why: &std::io::Error) -> ! {
    if why.kind() == std::io::ErrorKind::BrokenPipe {
        std::process::exit(141);
    }
    eprintln!("E_IO: cannot write standard output: {why}");
    std::process::exit(1);
}

macro_rules! print {
    ($($arg:tt)*) => { say(&format!($($arg)*)) };
}
macro_rules! println {
    ($($arg:tt)*) => { say(&(format!($($arg)*) + "\n")) };
}

#[derive(Parser)]
#[command(
    name = "baifai",
    version,
    about = "BAIFAI 2.0 AI-native Flat-SSA, content-addressed, SMT-verified, self-evolving binary language toolchain"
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

/// Scripts still pass these. No run reads or writes a file of earlier checks.
#[derive(Args, Clone)]
struct CacheArgs {
    /// Has no effect: every run checks everything itself.
    #[arg(long)]
    cache: Option<PathBuf>,
    /// Has no effect: every run checks everything itself.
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
        /// Optional compact signature/operator guide derived from `language_schema()` (`int`, `adt`, `total`, `core`).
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
        /// Name a function that may perform an effect, by its id: `net=6b1f...`. Needs `--strict-total`.
        #[arg(long = "guard", value_name = "EFFECT=ID", value_parser = parse_guard)]
        guards: Vec<(Effect, NodeId)>,
        /// Explicitly activate one or more Gene Capsule slugs (in addition to any synced strain).
        #[arg(long = "gene")]
        genes: Vec<String>,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        /// Additional compiled `.bf` modules available to `!use` directives.
        #[arg(long = "link")]
        links: Vec<PathBuf>,
        /// Has no effect: every run proves everything itself.
        #[arg(long)]
        verify_dirty: bool,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Compile `.bfc`, `.bfp`, or `.bf2.json` under the Zero-Crash Proof-Carrying Total Gate (`FLAG_TOTAL_PROVEN`).
    BuildTotal {
        wire: PathBuf,
        output: PathBuf,
        /// Name the only function that may perform an effect, by its id: `net=6b1f...`. The gate then
        /// refuses `net` anywhere else. Repeat it for each function that may.
        #[arg(long = "guard", value_name = "EFFECT=ID", value_parser = parse_guard)]
        guards: Vec<(Effect, NodeId)>,
        #[arg(long = "gene")]
        genes: Vec<String>,
        #[arg(long, default_value = "genes")]
        genes_dir: PathBuf,
        #[arg(long = "link")]
        links: Vec<PathBuf>,
        /// Has no effect: every run proves everything itself.
        #[arg(long)]
        verify_dirty: bool,
        #[command(flatten)]
        cache: CacheArgs,
    },
    /// Generate host & shader bindings (`js`, `c11`, `go`, `wgsl`) from a `.bf` module.
    Bindgen {
        module: PathBuf,
        #[arg(long, default_value = "js,c11,go,wgsl")]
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
        /// Name a function that may perform an effect, by its id: `net=6b1f...`. Needs `--strict-total`.
        #[arg(long = "guard", value_name = "EFFECT=ID", value_parser = parse_guard)]
        guards: Vec<(Effect, NodeId)>,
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
        #[arg(long, default_value_t = 1_024, value_parser = parse_cases)]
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
        /// Additional compiled `.bf` modules available to `!use` directives.
        #[arg(long = "link")]
        links: Vec<PathBuf>,
        /// Has no effect. Old scripts still pass it.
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
        // A command that has to do its work again gets the same input.
        static STDIN: OnceLock<Vec<u8>> = OnceLock::new();
        if let Some(bytes) = STDIN.get() {
            return Ok(bytes.clone());
        }
        let mut buf = Vec::new();
        std::io::stdin()
            .read_to_end(&mut buf)
            .map_err(|e| Diagnostic::error("E_IO", e.to_string()))?;
        Ok(STDIN.get_or_init(|| buf).clone())
    } else {
        std::fs::read(path).map_err(|e| Diagnostic::error("E_IO", e.to_string()))
    }
}

/// The lock that a command took to store its result and kept, because the module had changed in between.
static HELD: Mutex<Option<FileLock>> = Mutex::new(None);

/// Stores in `output` what was made of the module in `input`, which was `read` at that time. If another command has
/// changed that module since and `output` is the same file, to write there would undo the change: then nothing is
/// written, and the lock stays in `HELD` for a second attempt. Two files that only have equal contents cost that too.
fn store_edit(input: &Path, read: &[u8], output: &Path, m: &Module) -> Result<(), Vec<Diagnostic>> {
    let bytes = encode_module(m).map_err(|d| vec![d])?;
    let mut held = HELD.lock().unwrap();
    let lock = match held.take() {
        Some(lock) => lock,
        None => FileLock::take(output).map_err(|d| vec![d])?,
    };
    let now = std::fs::read(input).ok();
    let there = std::fs::read(output).ok();
    if input != Path::new("-")
        && now.as_deref() != Some(read)
        && now == there
        && there.as_ref() != Some(&bytes)
    {
        *held = Some(lock);
        return Err(vec![Diagnostic::error(
            "E_STALE",
            format!(
                "'{}' was changed while this command ran, so nothing was written",
                input.display()
            ),
        )]);
    }
    lock.write(&bytes).map_err(|d| vec![d])
}

/// The module that stands where a build is going to store its result. If the build is refused, whoever runs that file
/// next would take the old program for the new one. So it is renamed to `OUT.old`: it can hold edits that exist nowhere
/// else. What the build itself reads stays.
struct OldOutput {
    path: PathBuf,
    bytes: Vec<u8>,
    inputs: Vec<PathBuf>,
}

static OLD_OUTPUT: Mutex<Option<OldOutput>> = Mutex::new(None);

fn remember_old_output(output: &Path, inputs: &[&PathBuf]) {
    let there = std::fs::read(output).ok();
    let old = there.filter(|b| b.starts_with(&MODULE_START));
    *OLD_OUTPUT.lock().unwrap() = old.map(|bytes| OldOutput {
        path: output.to_owned(),
        bytes,
        inputs: inputs.iter().map(|&p| p.to_owned()).collect(),
    });
}

/// The build also reads this file: a module that its source names with `!use`.
fn remember_input(path: &Path) {
    if let Some(old) = OLD_OUTPUT.lock().unwrap().as_mut() {
        old.inputs.push(path.to_owned());
    }
}

/// The folder of an `app-build` or a `bindgen`, which may hold the files of an earlier build. They stay there after a
/// refusal, and the reply says so.
struct OldFiles {
    folder: PathBuf,
    /// The module of the app, whose name depends on its source.
    module: Option<PathBuf>,
}

static OLD_FILES: Mutex<Option<OldFiles>> = Mutex::new(None);

impl OldFiles {
    fn are_there(&self) -> bool {
        let is_module = |p: &PathBuf| std::fs::read(p).is_ok_and(|b| b.starts_with(&MODULE_START));
        let gen = self.folder.join("gen");
        let made = |name: &String| self.folder.join(name).is_file() || gen.join(name).is_file();
        self.module.as_ref().is_some_and(is_module)
            || baifai::bindgen::made_names().iter().any(made)
    }
}

/// From here on the command writes its files. If that fails, some are new.
fn forget_old_files() {
    *OLD_FILES.lock().unwrap() = None;
}

/// Where the old output is after a refusal.
struct Aside {
    now: PathBuf,
    note: String,
    /// It should have been renamed, and could not.
    fault: Option<Diagnostic>,
}

/// After a refusal for the reasons `diags`: gets the old output out of the way. If the new one could not be written, it stays.
fn set_old_output_aside(diags: &[Diagnostic]) -> Option<Aside> {
    if let Some(files) = OLD_FILES.lock().unwrap().take() {
        let now = files.are_there().then_some(files.folder)?;
        let note = format!(
            "the files of an earlier build are still in '{}'",
            now.display()
        );
        return Some(Aside {
            now,
            note,
            fault: None,
        });
    }
    let old = OLD_OUTPUT.lock().unwrap().take()?;
    let name = old.path.display().to_string();
    let unwritable = format!("cannot write '{name}'");
    let is_input = |p: &PathBuf| std::fs::read(p).is_ok_and(|b| b == old.bytes);
    let stays =
        diags.iter().any(|d| d.message.starts_with(&unwritable)) || old.inputs.iter().any(is_input);
    let moved = if stays {
        Ok(())
    } else {
        set_aside(&old.path, &old.bytes)
    };
    let fault = moved.err();
    Some(if stays || fault.is_some() {
        Aside {
            now: old.path,
            note: format!("{name} is still the module of an earlier build"),
            fault,
        }
    } else {
        let now = old_name(&old.path);
        let note = format!("the module of an earlier build is now {}", now.display());
        Aside { now, note, fault }
    })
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

fn check_bytes(module: &Path, bytes: &[u8]) -> CompileResult {
    Compiler::without_cache().compile_bytes(bytes, &module.to_string_lossy())
}

fn load_checked(module: &Path) -> Result<CompileResult, Diagnostic> {
    Ok(check_bytes(module, &read_bytes(module)?))
}

// Certificates in a file are claims, not authenticated proofs. Elide checks
// only for functions the local verifier independently establishes as proven.
fn load_runtime(
    module: &Path,
    trust_verified_contracts: bool,
) -> Result<CompileResult, Diagnostic> {
    let mut result = load_checked(module)?;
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

/// The source beside an imported module, and the folder that the module is in.
struct SourceBeside {
    path: PathBuf,
    text: String,
    module_dir: PathBuf,
}

/// The modules that a source imports, and the sources beside them.
type Imports = (BTreeMap<String, Module>, BTreeMap<String, SourceBeside>);

/// Without those that are `built` by `app-build` itself.
fn read_imports(
    wire_path: &Path,
    bytes: &[u8],
    explicit_links: &[PathBuf],
    extra_dir: Option<&Path>,
    built: &BTreeSet<String>,
) -> Result<Imports, Vec<Diagnostic>> {
    let mut map = BTreeMap::new();
    let mut sources = BTreeMap::new();
    let base_dir = wire_path.parent().unwrap_or_else(|| Path::new("."));
    let mut read_source = |key: &str, found_bf: &Path| {
        let rel_bfp = Path::new(key).with_extension("bfp");
        let mut cands = vec![found_bf.with_extension("bfp"), base_dir.join(&rel_bfp)];
        if let Some(ed) = extra_dir {
            cands.push(ed.join(&rel_bfp));
        }
        cands.push(rel_bfp);
        let Some(path) = cands.into_iter().find(|p| p.exists()) else {
            return;
        };
        if let Ok(text) = std::fs::read_to_string(&path) {
            let module_dir = found_bf.parent().unwrap_or(Path::new(".")).to_owned();
            let source = SourceBeside {
                path,
                text,
                module_dir,
            };
            sources.insert(key.to_owned(), source);
        }
    };
    let mut linked: BTreeMap<String, (&Path, String)> = BTreeMap::new();
    for lp in explicit_links {
        let b = read_bytes(lp).map_err(|d| vec![d])?;
        let m = decode_module(&b).map_err(|d| vec![no_link(lp, d)])?;
        let file_name = lp.file_name().and_then(|s| s.to_str());
        let full = lp.to_string_lossy();
        for name in file_name.into_iter().chain([&*full]) {
            let (first, id) = linked
                .entry(name.to_owned())
                .or_insert_with(|| (lp, m.program_id()));
            if *id != m.program_id() {
                return Err(vec![Diagnostic::error(
                    "E_DUPLICATE",
                    format!(
                        "two different modules are linked as '{name}': '{}' and '{}'",
                        first.display(),
                        lp.display()
                    ),
                )]);
            }
            read_source(name, lp);
            map.insert(name.to_owned(), m.clone());
        }
    }
    if let Ok(src) = std::str::from_utf8(bytes) {
        if baifai::bf2p::needs_bf2p(src) {
            // The expander finds the same fault again and reports it as one in the source.
            let uses = baifai::bf2p::extract_use_directives(src).unwrap_or_default();
            for u in uses {
                if map.contains_key(&u.path) || built.contains(&u.path) {
                    continue;
                }
                let mut candidates = vec![base_dir.join(&u.path)];
                if let Some(ed) = extra_dir {
                    candidates.push(ed.join(&u.path));
                }
                candidates.push(PathBuf::from(&u.path));
                if let Some(found) = candidates.into_iter().find(|p| p.exists()) {
                    remember_input(&found);
                    let b = read_bytes(&found).map_err(|d| vec![d])?;
                    match decode_module(&b) {
                        Ok(m) => {
                            read_source(&u.path, &found);
                            map.insert(u.path, m);
                        }
                        // The expander says so of the name, too.
                        Err(_) if baifai::bf2p::names_a_source(&u.path).is_some() => {}
                        Err(d) => {
                            let line = format!("line {}: ", u.line);
                            return Err(vec![no_module(&line, &u.path, d)]);
                        }
                    }
                }
            }
        }
    }
    Ok((map, sources))
}

/// What is wrong with the file `name` that a source or a link names as a module. `place`: where it is named.
fn no_module(place: &str, name: &str, mut fault: Diagnostic) -> Diagnostic {
    let what = std::mem::take(&mut fault.message);
    fault.message = format!("{place}'{name}' can't be read as a compiled module: {what}");
    fault
}

/// The same for the file that `--link` names.
fn no_link(link: &Path, fault: Diagnostic) -> Diagnostic {
    let name = link.to_string_lossy();
    let Some(made) = baifai::binary::module_of_source(&name) else {
        return no_module("", &name, fault);
    };
    let message = format!("'{name}' is a source, and '--link' takes a compiled module: build '{made}' from it and link that file");
    Diagnostic::error("E_CLI", message)
}

type ImportedBundle = (BTreeMap<String, Module>, BTreeMap<String, Beside>);

/// The same, where a source gives names only if it is still what its module was built from.
fn load_imported_modules(
    wire_path: &Path,
    bytes: &[u8],
    explicit_links: &[PathBuf],
    extra_dir: Option<&Path>,
    genes: &[&LoadedGene],
) -> Result<ImportedBundle, Vec<Diagnostic>> {
    let none = BTreeSet::new();
    let (modules, sources) = read_imports(wire_path, bytes, explicit_links, extra_dir, &none)?;
    let linked = !explicit_links.is_empty();
    let taken = linked.then(|| used_programs(bytes, &modules, &sources));
    if let Some(taken) = taken.flatten() {
        let is_json = is_json_wire_input(bytes);
        check_links(explicit_links, &taken, &modules, is_json)?;
    }
    let beside = names_of_imports(bytes, &modules, sources, explicit_links, genes);
    Ok((modules, beside))
}

/// What stands beside the `modules` that the source `bytes` uses.
fn names_of_imports(
    bytes: &[u8],
    modules: &BTreeMap<String, Module>,
    sources: BTreeMap<String, SourceBeside>,
    links: &[PathBuf],
    genes: &[&LoadedGene],
) -> BTreeMap<String, Beside> {
    let text = std::str::from_utf8(bytes).unwrap_or("");
    let uses = baifai::bf2p::extract_use_directives(text).unwrap_or_default();
    let used: BTreeSet<String> = uses.into_iter().map(|u| u.path).collect();
    let mut beside = BTreeMap::new();
    for (name, source) in sources {
        if used.contains(&name) {
            let names = names_beside(&name, source, &modules[&name], links, genes);
            beside.insert(name, names);
        }
    }
    beside
}

/// The modules that a source names with `!use`. `None`: these lines are wrong, which is said where they are read.
fn used_names(source: &[u8]) -> Option<BTreeSet<String>> {
    let text = std::str::from_utf8(source).ok()?;
    if is_json_wire_input(source) || !baifai::bf2p::needs_bf2p(text) {
        return Some(BTreeSet::new());
    }
    let uses = baifai::bf2p::extract_use_directives(text).ok()?;
    Some(uses.into_iter().map(|u| u.path).collect())
}

/// The programs that `source` imports, and those that the sources beside its imports need: these are read as well, so a
/// link can also be for them. `None`: the lines with `!use` of one are wrong.
fn used_programs(
    source: &[u8],
    modules: &BTreeMap<String, Module>,
    beside: &BTreeMap<String, SourceBeside>,
) -> Option<BTreeSet<String>> {
    let mut used = used_names(source)?;
    for source in used.clone().iter().filter_map(|name| beside.get(name)) {
        used.extend(used_names(source.text.as_bytes())?);
    }
    let used = used.iter().filter_map(|name| modules.get(name));
    Some(used.map(Module::program_id).collect())
}

/// A link whose program is not one of those that are `taken` does nothing, and its user counts on it. `modules` has the
/// linked ones.
fn check_links(
    links: &[PathBuf],
    taken: &BTreeSet<String>,
    modules: &BTreeMap<String, Module>,
    is_json: bool,
) -> Result<(), Vec<Diagnostic>> {
    let mut idle = Vec::new();
    for link in links {
        let path = link.to_string_lossy();
        let linked = modules.get(&*path).map(Module::program_id);
        if linked.is_some_and(|program| taken.contains(&program)) {
            continue;
        }
        let file = link.file_name().unwrap_or_default().to_string_lossy();
        let why = match is_json {
            true => "a module in JSON can't use another one: write the program as .bfc with",
            false => "no '!use' names it: write in the source",
        };
        let message =
            format!("'{path}' is linked, but {why} '!use \"{file}\" *', or leave the link out");
        idle.push(Diagnostic::error("E_CLI", message));
    }
    match idle.is_empty() {
        true => Ok(()),
        false => Err(idle),
    }
}

fn names_beside(
    name: &str,
    source: SourceBeside,
    module: &Module,
    links: &[PathBuf],
    genes: &[&LoadedGene],
) -> Beside {
    let bytes = source.text.as_bytes();
    let shown = Path::new(name).with_extension("bfp").display().to_string();
    let folder = Some(source.module_dir.as_path());
    let read = read_imports(&source.path, bytes, links, folder, &BTreeSet::new());
    let built = read.and_then(|(modules, sources)| {
        let sources = sources.into_iter();
        let sources = sources.map(|(name, s)| (name, Beside::source(s.text, &modules)));
        let (built, _) = Compiler::without_cache().compile_wire_with_imports_and_schemas(
            bytes,
            &shown,
            genes,
            &modules,
            &sources.collect(),
        );
        let id = built.module.as_ref().map(Module::program_id);
        let id = id.filter(|_| built.success()).ok_or(built.diagnostics)?;
        Ok((id, modules))
    });
    match built {
        Ok((id, modules)) if id == module.program_id() => Beside::source(source.text, &modules),
        Ok(_) => Beside::Unusable(format!("'{shown}' and '{name}' are different programs, and the names of fields are read in '{shown}': build '{name}' again, or bring '{shown}' up to date if the module is newer")),
        Err(diags) => {
            let why = diags.first().map_or("", |d| d.message.as_str());
            Beside::Unusable(format!("the names of the fields in '{name}' are read in '{shown}', which can't be built: {why}"))
        }
    }
}

fn emit_diags(diags: &[Diagnostic], json_output: bool, pretty: bool, ai_brief: bool) -> ExitCode {
    emit_refusal(
        diags,
        set_old_output_aside(diags),
        json_output,
        pretty,
        ai_brief,
    )
}

fn emit_refusal(
    diags: &[Diagnostic],
    old: Option<Aside>,
    json_output: bool,
    pretty: bool,
    ai_brief: bool,
) -> ExitCode {
    let fault = old.as_ref().and_then(|o| o.fault.as_ref());
    let diags = fault.map_or(diags, std::slice::from_ref);
    let transformed: Vec<Diagnostic>;
    let slice: &[Diagnostic] = if ai_brief {
        transformed = diags.iter().map(Diagnostic::compact_for_ai).collect();
        &transformed
    } else {
        diags
    };
    if json_output {
        let mut reply = json!({
            "success": false,
            "diagnostics": slice,
        });
        if let Some(old) = old {
            reply["old_output"] = json!(old.now);
        }
        emit(&reply, pretty);
    } else {
        for d in slice {
            eprintln!("{}", d.render());
        }
        if let Some(old) = old {
            eprintln!("{}", old.note);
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
    let mut old = None;
    if !result.success() {
        old = set_old_output_aside(&result.diagnostics);
        if old.as_ref().is_some_and(|o| o.fault.is_some()) {
            return emit_refusal(&result.diagnostics, old, json_output, pretty, ai_brief);
        }
    }
    if json_output {
        let mut dict = result.to_dict(false);
        if let Some(old) = &old {
            dict["old_output"] = json!(old.now);
        }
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
            "ok ({}): {} node(s), {} alias(es), {} hole(s); program {}{}",
            result.status_str(),
            m.nodes.len(),
            m.aliases.len(),
            result.holes.len(),
            &m.program_id()[..12],
            result.unread_note()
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
        if let Some(old) = old {
            eprintln!("{}", old.note);
        }
    }
    if result.success() {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    }
}

/// How much smaller `now` is than `before`, in percent with two decimals.
fn percent_less(now: usize, before: usize) -> f64 {
    let (now, before) = (now as i64, before.max(1) as i64);
    ((before - now) * 10_000 / before) as f64 / 100.0
}

fn parse_guard(text: &str) -> Result<(Effect, NodeId), String> {
    let (effect, id) = text
        .split_once('=')
        .ok_or("expected EFFECT=ID, with the id of the only function that may perform it")?;
    let effect = Effect::ALL
        .into_iter()
        .find(|e| *e != Effect::Diverge && e.as_str() == effect)
        .ok_or_else(|| format!("unknown effect '{effect}'"))?;
    let id = NodeId::from_hex(id).map_err(|_| {
        "expected an id of 64 hexadecimal digits after '=', because a name can mean any function"
    })?;
    Ok((effect, id))
}

fn parse_cases(text: &str) -> Result<usize, String> {
    match text.parse() {
        Ok(0) => Err("expected 1 or more: a verdict from no case says nothing".to_owned()),
        Ok(n) => Ok(n),
        Err(e) => Err(e.to_string()),
    }
}

/// An option that can do nothing beside the others is refused, because its user counts on what it does: the command and
/// what is wrong.
fn lacking(cli: &Cli) -> Option<(&'static str, &'static str)> {
    let guard = "--guard needs --strict-total";
    match &cli.command {
        Command::Assemble {
            guards,
            strict_total: false,
            ..
        } if !guards.is_empty() => Some(("assemble", guard)),
        Command::Check {
            guards,
            strict_total: false,
            ..
        } if !guards.is_empty() => Some(("check", guard)),
        Command::Commit {
            genes,
            verify: false,
            require_proven: false,
            ..
        } if !genes.is_empty() => Some(("commit", "--gene needs --verify or --require-proven")),
        Command::Commit {
            allow_io: true,
            run_affected: false,
            ..
        } => Some(("commit", "--allow-io needs --run-affected")),
        Command::Run { trace: true, .. } if !cli.json => Some(("run", "--trace needs --json")),
        Command::Inspect { compact: true, .. } if cli.json => Some((
            "inspect",
            "the argument '--json' cannot be used with '--compact'",
        )),
        Command::Serve if cli.json || cli.pretty || cli.ai_brief => Some((
            "serve",
            "serve takes no options: every answer is one line of JSON",
        )),
        _ => None,
    }
}

/// A command that would put its result in the place of what it was made from: a module in that of a source, or a source
/// in that of a module. It says so before it reads or writes anything, because that may be the only copy of a program.
fn output_fault(command: &Command) -> Result<(), Diagnostic> {
    let (output, input, what) = match command {
        Command::Assemble { wire, output, .. }
        | Command::BuildTotal { wire, output, .. }
        | Command::SelfBuild { wire, output, .. }
        | Command::Bootstrap {
            wire,
            output_stage2: Some(output),
            ..
        } => (output, wire, "source"),
        // The module itself may be changed in its place.
        Command::Patch {
            transaction,
            output,
            ..
        }
        | Command::Commit {
            transaction,
            output,
            ..
        } => (output, transaction, "transaction"),
        Command::Compact {
            module,
            out: Some(out),
            ..
        } => (out, module, "input"),
        _ => return Ok(()),
    };
    let (kind, ending) = match command {
        Command::Compact { .. } => {
            baifai::binary::no_module(output)?;
            ("a source", ".bfc")
        }
        _ => {
            baifai::binary::no_source(output)?;
            ("a module", ".bf")
        }
    };
    let parts = |path: &Path| -> Vec<_> {
        let parts = path.components();
        let parts = parts.filter(|part| *part != Component::CurDir);
        parts.map(|part| part.as_os_str().to_owned()).collect()
    };
    if input == Path::new("-") || parts(output) != parts(input) {
        return Ok(());
    }
    let message = format!(
        "'{}' is the {what} itself, and the output is {kind}: name a {ending} file",
        output.display()
    );
    Err(Diagnostic::error("E_IO", message))
}

/// With `--ai-brief`, the witnesses of the tests that failed in short.
fn brief_tests(tests: &mut [TestResult], ai_brief: bool) {
    for diag in tests.iter_mut().filter_map(|t| t.diagnostic.as_mut()) {
        if ai_brief {
            *diag = diag.compact_for_ai();
        }
    }
}

/// Why `verify --write-certs` wrote nothing. Certificates are written together or not at all.
fn no_certificate(module: &Module, reports: &[NodeVerifyReport], diags: &[Diagnostic]) -> String {
    let mut names: Vec<String> = Vec::new();
    for id in diags.iter().filter_map(|d| d.node_id.as_deref()) {
        let name = NodeId::from_hex(id).map_or_else(|_| id.to_owned(), |id| module.label(&id));
        if !names.contains(&name) {
            names.push(name);
        }
    }
    let more = names.len().saturating_sub(8);
    names.truncate(8);
    let why = match (names.is_empty(), diags.is_empty() && !reports.is_empty()) {
        (true, true) => return String::new(),
        (true, false) => "there is no function to prove".to_owned(),
        (false, _) if more > 0 => {
            format!("there are errors in {} and {more} more", names.join(", "))
        }
        (false, _) => format!("there are errors in {}", names.join(", ")),
    };
    format!("no certificate was written: {why}")
}

/// The end of a reply in words: the functions that `verify` could only test.
fn tested_note(module: &Module, reports: &[NodeVerifyReport]) -> String {
    let tested = reports
        .iter()
        .filter(|r| matches!(r.certificate, VerificationCert::BoundedPass { .. }));
    let ids = tested.filter_map(|r| NodeId::from_hex(&r.node_id).ok());
    let names: Vec<String> = ids.map(|id| module.label(&id)).collect();
    match names.is_empty() {
        true => String::new(),
        false => format!("; tested, not proven: {}", names.join(", ")),
    }
}

/// The end of a reply in words: the functions that `verify` didn't look at.
fn skipped_note(module: &Module) -> String {
    let names: Vec<String> = skipped_fns(module).into_iter().map(|f| f.0).collect();
    match names.is_empty() {
        true => String::new(),
        false => format!("; skipped by verify: {}", names.join(", ")),
    }
}

fn execute(cli: Cli) -> Result<ExitCode, Vec<Diagnostic>> {
    let json_output = cli.json;
    let pretty = cli.pretty;
    let ai_brief = cli.ai_brief;
    output_fault(&cli.command).map_err(|d| vec![d])?;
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
            verify_dirty: _,
            cache: _,
        } => {
            remember_old_output(&output, &links.iter().chain([&wire]).collect::<Vec<_>>());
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
                load_imported_modules(&wire, &bytes, &links, output.parent(), &loaded_refs)?;
            let (mut result, mut exercised_genes) = Compiler::without_cache()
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
            let mut verify_reports = Vec::new();
            if strict_total {
                let mut vopts = VerifyOptions::strict_total();
                vopts.enabled_tactics.extend(active_tactics.clone());
                vopts.guards = guards;
                let gate = verify_total_proof_gate(&mut module, &vopts);
                verify_reports = gate.reports;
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
                if verify && !strict_total {
                    name_skipped(&mut payload, result.module.as_ref().unwrap());
                }
                emit(&payload, pretty);
            } else {
                let m = result.module.as_ref().unwrap();
                let checked = match verify && !strict_total {
                    true => tested_note(m, &verify_reports) + &skipped_note(m),
                    false => String::new(),
                };
                println!(
                    "ok ({}{}): wrote {} node(s) to {}; program {}{}{checked}",
                    result.status_str(),
                    if total_proven { ", total-proven" } else { "" },
                    m.nodes.len(),
                    output.display(),
                    &m.program_id()[..12],
                    result.unread_note()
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
            cache: _,
        } => {
            *OLD_FILES.lock().unwrap() = Some(OldFiles {
                folder: out.clone(),
                module: None,
            });
            let bytes = read_bytes(&module).map_err(|d| vec![d])?;
            let checked = check_bytes(&module, &bytes);
            if !checked.success() {
                return Ok(render_check_result(&checked, json_output, pretty, ai_brief));
            }
            let m = checked.module.as_ref().unwrap();
            let made = baifai::bindgen::generate(&bytes, &targets).map_err(|d| vec![d])?;
            forget_old_files();
            let files = made.files.iter();
            let files = files.map(|(name, text)| (out.join(name), text.clone().into_bytes()));
            let files: Vec<_> = files.collect();
            write_files(&files).map_err(|d| vec![d])?;
            let written: Vec<_> = files.into_iter().map(|(path, _)| path).collect();
            if json_output {
                let names = targets.split(',').map(str::trim);
                let mut reply = json!({
                    "success": true,
                    "program_id": m.program_id(),
                    "targets": names.filter(|t| !t.is_empty()).collect::<Vec<_>>(),
                    "files": written,
                });
                reply.as_object_mut().expect("object").extend(made.fields);
                emit(&reply, pretty);
            } else {
                println!(
                    "bindgen ok: {} file(s) emitted to {} for program {}{}",
                    written.len(),
                    out.display(),
                    &m.program_id()[..12],
                    made.words
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Compact {
            module,
            out,
            cache: _,
        } => {
            let raw_bytes = read_bytes(&module).map_err(|d| vec![d])?;
            let result = if raw_bytes.starts_with(b"BAIFAI\0") {
                Compiler::without_cache().compile_bytes(&raw_bytes, &module.to_string_lossy())
            } else {
                Compiler::without_cache().compile_wire(&raw_bytes, &module.to_string_lossy())
            };
            if !result.success() {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            let m = result.module.as_ref().unwrap();
            let bfc_text = module_to_compact_source(m)?;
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
                        "byte_reduction_pct": percent_less(bfc_text.len(), v2_json.len()),
                        "v2_json_tokens": v2_tokens,
                        "bfc_tokens": bfc_tokens,
                        "token_reduction_vs_v2_pct": percent_less(bfc_tokens, v2_tokens),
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
            cache: _,
        } => {
            let mut result = load_checked(&module).map_err(|d| vec![d])?;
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
            cache: _,
        } => {
            let result = load_checked(&module).map_err(|d| vec![d])?;
            if !result.success() {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            if source {
                emit(
                    &baifai::source::module_to_source(result.module.as_ref().unwrap())?,
                    pretty,
                );
            } else if compact {
                let (text, lack) = module_to_compact_text(result.module.as_ref().unwrap())?;
                print!("{text}");
                if let Some(why) = lack {
                    eprintln!("note: this text can't be compiled to the program again: {why}");
                }
            } else {
                emit(
                    &module_to_wire_json(result.module.as_ref().unwrap()),
                    pretty,
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Holes { module, cache: _ } => {
            let result = load_checked(&module).map_err(|d| vec![d])?;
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
            cache: _,
        } => {
            let read = read_bytes(&module).map_err(|d| vec![d])?;
            let result = check_bytes(&module, &read);
            if !result.success() {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            }
            let mut m = result.module.unwrap();
            let state_dir = Path::new(".");
            let (catalog, active_slugs) = resolve_active_genes(&genes_dir, state_dir, &genes)?;
            let loaded_refs: Vec<&LoadedGene> = active_slugs.iter().map(|s| &catalog[s]).collect();
            let active_tactics: BTreeSet<String> = loaded_refs
                .iter()
                .filter(|g| g.capsule.class == GeneClass::VerifierTactic)
                .flat_map(|g| g.capsule.exports.iter().cloned())
                .collect();
            let mut opts = VerifyOptions {
                max_cases,
                enabled_tactics: active_tactics,
                ..VerifyOptions::default()
            };
            if let Some(program) = &smt_solver {
                check_solver(program).map_err(|d| vec![d])?;
            }
            opts.smt_solver = smt_solver;
            let mut reports = verify_module(&mut m, &opts);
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
                diags.extend(skipped_diagnostics(&m));
            }

            let mut note = String::new();
            if write_certs {
                note = no_certificate(&m, &reports, &diags);
                if note.is_empty() {
                    store_edit(&module, &read, &module, &m)?;
                }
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
            if ai_brief {
                diags = diags.iter().map(Diagnostic::compact_for_ai).collect();
                for r in &mut reports {
                    r.certificate = r.certificate.compact_for_ai();
                }
            }
            if json_output || emit_smt2 {
                let mut out = json!({
                    "program_id": m.program_id(),
                    "success": success,
                    "reports": reports,
                    "diagnostics": diags,
                });
                name_skipped(&mut out, &m);
                if !note.is_empty() {
                    out["note"] = json!(note);
                }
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
                for (name, _, why) in skipped_fns(&m) {
                    println!("SKIPPED {name} [{why}]");
                }
                if !note.is_empty() {
                    println!("{note}");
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
            cache: _,
        } => {
            let result = load_checked(&module).map_err(|d| vec![d])?;
            let Some(m) = result.module.as_ref().filter(|_| result.success()) else {
                return Ok(render_check_result(&result, json_output, pretty, ai_brief));
            };
            let config = VmConfig {
                max_steps,
                ..VmConfig::pure_default()
            };
            let report = plant_faults(m, &config, limit, proof)
                .map_err(|message| vec![Diagnostic::error("E_FAULTS_BASELINE", message)])?;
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
                let mut other = "";
                if !report.not_run.is_empty() {
                    let names = report.not_run.join(", ");
                    println!("not run without a permission: {names}");
                    other = "other ";
                }
                if !report.untested.is_empty() {
                    let names = report.untested.join(", ");
                    println!("no {other}test reaches: {names}");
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
            cache: _,
        } => {
            let result = load_runtime(&module, trust_verified_contracts).map_err(|d| vec![d])?;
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
            let mut tests = under_all_names(m, run_tests(m, &cfg));
            brief_tests(&mut tests, ai_brief);
            let run_steps: u64 = tests.iter().map(|t| t.steps as u64).sum();
            update_session_if_tracking(Path::new("."), |s| {
                s.total_vm_steps = s.total_vm_steps.saturating_add(run_steps);
            });

            let success = tests.iter().all(|t| t.passed());
            if json_output {
                let mut payload = result.to_dict(false);
                let obj = payload.as_object_mut().unwrap();
                // The build has named them already.
                obj.remove("unread");
                obj.insert("success".to_owned(), json!(success));
                obj.insert("tests".to_owned(), json!(tests));
                emit(&payload, pretty);
            } else {
                for t in &tests {
                    print!("{}", t.output);
                    let verdict = if t.passed() { "PASS" } else { "FAIL" };
                    match &t.same_as {
                        Some(first) => println!("{verdict} {} (same as {first})", t.name),
                        None => println!("{verdict} {} ({} steps)", t.name, t.steps),
                    }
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
            cache: _,
        } => {
            let result = load_runtime(&module, trust_verified_contracts).map_err(|d| vec![d])?;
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
            let mut results = run_selected_tests(m, &cfg, Some(&BTreeSet::from([node.id])));
            brief_tests(&mut results, ai_brief);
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
            cache: _,
        } => {
            let result = load_checked(&module).map_err(|d| vec![d])?;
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
            cache: _,
        } => {
            let read = read_bytes(&module).map_err(|d| vec![d])?;
            let base = decode_module(&read).map_err(|d| vec![d])?;
            let tx = read_patch(&read_bytes(&transaction).map_err(|d| vec![d])?)?;
            let (patched, _) = apply_patch(&base, &tx)?;
            let result =
                Compiler::without_cache().compile_module(patched, &output.to_string_lossy());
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
            store_edit(&module, &read, &output, &guest)?;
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
                    "ok ({}): patched {} node(s) -> {}; program {}{}",
                    result.status_str(),
                    m.nodes.len(),
                    output.display(),
                    &m.program_id()[..12],
                    result.unread_note()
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
            cache: _,
        } => {
            let state_dir = Path::new(".");
            let read = read_bytes(&module).map_err(|d| vec![d])?;
            let base = decode_module(&read).map_err(|d| vec![d])?;
            let tx = read_patch(&read_bytes(&transaction).map_err(|d| vec![d])?)?;
            let (patched, touched) = apply_patch(&base, &tx)?;
            let mut result =
                Compiler::without_cache().compile_module(patched, &output.to_string_lossy());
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
                let (catalog, active_slugs) = resolve_active_genes(&genes_dir, state_dir, &genes)?;
                let tactics = active_slugs
                    .iter()
                    .map(|s| &catalog[s])
                    .filter(|g| g.capsule.class == GeneClass::VerifierTactic);
                let vopts = VerifyOptions {
                    enabled_tactics: tactics
                        .flat_map(|g| g.capsule.exports.iter().cloned())
                        .collect(),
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
                    v_diags.extend(skipped_diagnostics(&m));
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
                test_results = under_all_names(&m, run_selected_tests(&m, &cfg, Some(&affected)));
                let failed: Vec<Diagnostic> = test_results
                    .iter()
                    .filter_map(|t| t.diagnostic.clone())
                    .collect();
                if !failed.is_empty() {
                    if json_output {
                        brief_tests(&mut test_results, ai_brief);
                        let failed: Vec<_> = test_results
                            .iter()
                            .filter_map(|t| t.diagnostic.as_ref())
                            .collect();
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
            store_edit(&module, &read, &output, &m)?;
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
                if verify {
                    name_skipped(&mut payload, result.module.as_ref().unwrap());
                }
                emit(&payload, pretty);
            } else {
                let m = result.module.as_ref().unwrap();
                let mut checks = String::new();
                let mut skipped = String::new();
                if verify || require_proven {
                    let is_proven = |r: &&NodeVerifyReport| {
                        matches!(r.certificate, VerificationCert::Proven { .. })
                    };
                    let proven = v_reports.iter().filter(is_proven).count();
                    checks = format!(", {proven} proven, {} bounded", v_reports.len() - proven);
                    skipped = tested_note(m, &v_reports) + &skipped_note(m);
                }
                if run_affected {
                    checks += &format!(", {} affected test(s) passed", test_results.len());
                }
                println!(
                    "committed ({}): {} node(s){checks} -> {}; program {}{}{skipped}",
                    result.status_str(),
                    m.nodes.len(),
                    output.display(),
                    &m.program_id()[..12],
                    result.unread_note()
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
            remember_old_output(&output, &[&wire, &compiler]);
            let guest = read_bytes(&compiler)
                .map_err(|d| vec![d.detail("path", compiler.display().to_string())])?;
            let source = read_bytes(&wire).map_err(|d| vec![d])?;
            let (imported, schemas) =
                load_imported_modules(&wire, &source, &[], output.parent(), &[])?;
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
                    let module = checked.module.as_ref().unwrap();
                    baifai::selfhost::compile_lowered(&guest, module, max_steps, allow_partial)
                }
            } else {
                // The compiler's own reader passes over a field that it doesn't know and takes 2^63 for a negative number.
                baifai::wire::decode_wire_json(&source)?;
                baifai::selfhost::self_build(&guest, &source, max_steps, allow_partial, cross_check)
            };
            let mut build = track_guest_build(source.len(), result)?;
            let mut made = decode_module(&build.bytes).map_err(|d| vec![d])?;
            made.uncalled = build.uncalled;
            made.replaced = build.replaced;
            atomic_write_bytes(&output, &build.bytes).map_err(|d| vec![d])?;
            build.report["output"] = json!(output);
            name_unread(&mut build.report, &made);
            if json_output {
                emit(&build.report, pretty);
            } else {
                println!(
                    "BAIFAI compiled {} bytes -> {}{}",
                    build.bytes.len(),
                    output.display(),
                    unread_note(&[build.report])
                );
            }
            Ok(ExitCode::SUCCESS)
        }

        Command::Serve => {
            run_stdio_daemon().map_err(|e| {
                if e.kind() == std::io::ErrorKind::BrokenPipe {
                    end_unheard(&e);
                }
                vec![Diagnostic::error("E_IO", e.to_string())]
            })?;
            Ok(ExitCode::SUCCESS)
        }
        Command::AppBuild {
            entry,
            out_dir,
            links,
            fast,
            page_host,
        } => {
            let name = entry.with_extension("bf");
            *OLD_FILES.lock().unwrap() = Some(OldFiles {
                folder: out_dir.clone(),
                module: name.file_name().map(|name| out_dir.join(name)),
            });
            let page = page_host.as_deref();
            let report = app_host::build_baifai_app(&entry, &out_dir, &links, fast, page)?;
            if json_output {
                emit(&report, pretty);
            } else {
                println!(
                    "app-build ok: program {} -> {}{}",
                    &report["program_id"].as_str().unwrap_or("")[..12],
                    report["app_4k_html"].as_str().unwrap_or(""),
                    unread_note(report["modules"].as_array().map_or(&[], Vec::as_slice))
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

/// The memory the program may use, in MiB, unless BAIFAI_MAX_MEMORY says otherwise. The largest
/// build of the toolchain needs 1,900. On a small computer the limit is half of its memory.
const MAX_MEMORY: u64 = 8192;

/// The number after `name` in the first line that starts with it.
fn number_after(name: &str, text: &str) -> Option<u64> {
    let value = text.lines().find_map(|line| line.trim().strip_prefix(name));
    value?.split_whitespace().next()?.parse().ok()
}

fn output_of(program: &str, args: &[&str]) -> Option<String> {
    let reply = std::process::Command::new(program).args(args).output();
    String::from_utf8(reply.ok()?.stdout).ok()
}

/// The memory of the computer, in MiB, on systems that tell.
fn total_memory() -> Option<u64> {
    if let Ok(info) = std::fs::read_to_string("/proc/meminfo") {
        return Some(number_after("MemTotal:", &info)? >> 10);
    }
    let bytes = output_of("/usr/sbin/sysctl", &["-n", "hw.memsize"])?;
    Some(number_after("", &bytes)? >> 20)
}

/// The memory in use, in MiB, on systems that tell. What is swapped out counts too, except where only `ps` can tell.
fn used_memory() -> Option<u64> {
    if let Ok(status) = std::fs::read_to_string("/proc/self/status") {
        let swapped = number_after("VmSwap:", &status).unwrap_or(0);
        return Some((number_after("VmRSS:", &status)? + swapped) >> 10);
    }
    let pid = std::process::id().to_string();
    let kib = output_of("/bin/ps", &["-o", "rss=", "-p", &pid])?;
    Some(number_after("", &kib)? >> 10)
}

/// The same on macOS, with the part that is compressed or swapped out.
fn footprint() -> Option<u64> {
    let pid = std::process::id().to_string();
    let args = ["--noCategories", "-f", "bytes", &pid];
    let text = output_of("/usr/bin/footprint", &args)?;
    Some(number_after("phys_footprint:", &text)? >> 20)
}

/// Ends the program before it takes all the memory of the computer. The limits on types, texts and
/// steps stop most inputs earlier, with an error at the right place.
fn limit_memory(json_output: bool, pretty: bool, ai_brief: bool) -> Result<(), Diagnostic> {
    let chosen = match std::env::var("BAIFAI_MAX_MEMORY") {
        Ok(text) => Some(text.parse().map_err(|_| {
            Diagnostic::error("E_CLI", "BAIFAI_MAX_MEMORY must be a whole number of MiB")
        })?),
        Err(_) => None,
    };
    std::thread::spawn(move || {
        // Most commands end before this looks at all.
        std::thread::sleep(Duration::from_millis(50));
        let limit = chosen.unwrap_or_else(|| {
            let half = total_memory().map_or(MAX_MEMORY, |total| total / 2);
            half.min(MAX_MEMORY)
        });
        // `footprint` can take seconds on a busy computer, and nothing waits for it.
        let seen = Arc::new(AtomicU64::new(0));
        if cfg!(target_os = "macos") {
            let seen = Arc::clone(&seen);
            std::thread::spawn(move || loop {
                if let Some(used) = footprint() {
                    seen.store(used, Ordering::Relaxed);
                }
                std::thread::sleep(Duration::from_millis(500));
            });
        }
        let look = || used_memory().unwrap_or(0).max(seen.load(Ordering::Relaxed));
        let mut used = look();
        while used <= limit {
            // Looks again before memory that grows by 16 GB a second reaches the limit. A single
            // step, such as doubling a very long text, can still go past it.
            let wait = ((limit - used) / 16).clamp(20, 500);
            std::thread::sleep(Duration::from_millis(wait));
            used = look();
        }
        let error = Diagnostic::error(
            "E_RESOURCE",
            format!("memory exceeded {limit} MiB; BAIFAI_MAX_MEMORY sets another limit"),
        )
        .detail("resource", "memory")
        .detail("limit", limit);
        let (done, printed) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            // Keeps the output, so that no second reply follows this one.
            let _output = (std::io::stdout().lock(), std::io::stderr().lock());
            let _ = emit_diags(&[error], json_output, pretty, ai_brief);
            let _ = done.send(());
            loop {
                std::thread::park();
            }
        });
        // The program may be holding the output itself.
        let _ = printed.recv_timeout(Duration::from_millis(200));
        std::process::exit(1);
    });
    Ok(())
}

/// Runs `work` with a large stack: thousands of brackets inside each other need more than the main thread has.
fn deep<T: Send>(work: impl FnOnce() -> T + Send) -> T {
    let work = Mutex::new(Some(work));
    let run = || {
        let work = work.lock().unwrap().take();
        work.expect("only one of the two calls below runs")()
    };
    let thread = std::thread::Builder::new().name("main".into());
    std::thread::scope(|s| match thread.stack_size(1 << 30).spawn_scoped(s, run) {
        Ok(t) => t
            .join()
            .unwrap_or_else(|panic| std::panic::resume_unwind(panic)),
        // No memory for such a stack.
        Err(_) => run(),
    })
}

fn main() -> ExitCode {
    let cli = Cli::parse();
    if let Some((command, lack)) = lacking(&cli) {
        let mut all = Cli::command();
        all.build();
        let command = all.find_subcommand_mut(command).expect("a command");
        command
            .error(ErrorKind::MissingRequiredArgument, lack)
            .exit();
    }
    let json_output = cli.json;
    let pretty = cli.pretty;
    let ai_brief = cli.ai_brief;
    // Two commands that change one module at the same time work at once. The one that comes second does its work again on
    // what the first one left, and holds the lock meanwhile.
    let edits = matches!(cli.command, Command::Commit { .. } | Command::Patch { .. });
    let changed_meanwhile = || edits && HELD.lock().unwrap().is_some();
    let result = match limit_memory(json_output, pretty, ai_brief) {
        Ok(()) => deep(|| match execute(cli) {
            Err(_) if changed_meanwhile() => execute(Cli::parse()),
            result => result,
        }),
        Err(diag) => Err(vec![diag]),
    };
    drop(HELD.lock().unwrap().take());
    match result {
        Ok(code) => code,
        Err(diags) => emit_diags(&diags, json_output, pretty, ai_brief),
    }
}
