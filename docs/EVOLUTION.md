# BAIFAI 2.0 — Distributed Evolutionary Protocol & Supply-Chain Security

## 1. Overview

BAIFAI collects usage evidence, scores competing strains and proposes combinations of compatible extensions. The signed population controls selection. The workflows run checks and simulations in their checkouts. Scoring and recombination start by hand only, because nobody has filed a receipt so far. A durable population change still requires persisting a reviewed manifest.

1. **Cryptographically Verified Strain Selection (`baifai sync`):**
   - `evolution/population.json` (`schemas/population.schema.json`) is a **hash-chained, RFC 8032 Ed25519-signed ledger** (`prev_manifest_sha256` -> `manifest_sha256` + `signatures` verified against `trusted_root_pubkeys` and optional `--trusted-pubkey` CLI trust anchors).
   - Before activating any strain, `baifai sync` verifies the Ed25519 root-of-trust signature, constitutional `safety_floor` (`>= 0.50`, default `0.75`), anti-takeover `graduation_policy` minimums, and byte-for-byte `content_sha256` match of every on-disk Gene Capsule against the signed manifest.
   - Users sample strains via **Safety-Clamped Thompson Sampling** ($\tilde{U}_s = \theta_s + 0.25 \cdot \Delta E_s - \tau_s$, $\theta_s \sim \text{Beta}(\alpha_s, \beta_s)$), or pin `100%` Champion via `--channel stable`. Downloaded binaries can also be verified against pinned `binary_sha256` + Sigstore SLSA build provenance (`--verify-binary`).
2. **Content-Addressed Gene Capsules (`genes/<slug>/gene.json`):** Mutations are isolated into three conflict-free classes conforming to `schemas/gene.schema.json`:
   - `prelude`: pure (`eff: []`), deductively `Proven` BAIFAI `.bf` combinators (zero host I/O or RCE authority).
   - `verifier_tactic`: soundness-checked proof tactics (e.g. `tactic.tuple_scalarize`).
   - `wire_extension`: wire-level lowering passes compiling to canonical `.bf` v2 bytes (e.g. `wire.type_aliases`).
3. **Ed25519-Signed Session Receipts (`baifai evolve report`):**
   - `baifai evolve report MODULE.bf --signing-key KEYFILE.json` emits an `EvolutionReceipt` (`schemas/receipt.schema.json`) whose length-prefixed SHA-256 `receipt_id` covers **100% of semantic fields** (including `fit_for_task`, `genes_exercised`, all 7 `UsageProof` counters, and counterfactual witnesses), signed with the voter's RFC 8032 Ed25519 key.
   - Optional witness replay (`verify_against_module`) checks the program ID, node and function counts, and all three verification counts. It reruns pure tests and checks that reported session steps cover at least those steps. The total may include other session work. Replay does not authenticate a voter or establish task fitness.
   - Local `evolve cluster` accepts unsigned drafts, validates supplied signatures and receipt structure, and counts each receipt once per proposal. Treat the resulting clusters as suggestions. Population membership and signature requirements apply during scoring.
4. **Anti-Sybil Union-Find & Anti-Griefing Epoch Selection (`baifai evolve score`):**
   - When `require_signed_receipts = true` (default in `evolution/population.json`), unsigned or tampered receipts are rejected with zero weight.
   - **Disjoint-Set Union-Find** collapses all receipts sharing any `submitter_id`, Ed25519 `key_id`, or CI-injected `authenticated_github_actor` into a single identity cluster capped at $\min(5.0, \sqrt{k})$ total voting power per epoch, limiting the weight of linked accounts. Independent keys with unrelated account metadata may still belong to one person.
   - **Conservation & Membership Checks** reject impossible proof counts (`proven + bounded + refuted > fn_node_count`) or unauthorized `genes_exercised` claims outside the target strain.
   - Regression culling requires reports from at least two identity clusters in the same epoch. A voter signature authenticates a refutation count, but the scorer has no witness module to replay it. Low-utility culling also requires at least two reporting clusters in that epoch and is disabled when only one reports a regression.
5. **Horizontal Gene Transfer (`baifai evolve recombine`):** Winning active genes are checked for export collision freedom (`check_gene_combination`), spawned as composite Crossover Strains (`strain/2.0.0+<geneA>+<geneB>`), hash-chained to the prior manifest digest, and re-signed.

## 2. Local build feedback and replay

When a strain or session is already active in the working directory, `bootstrap` and `self-build` contribute one assembly attempt per command. A rejected build records its diagnostic codes. Success records the program ID, input bytes per node and measured guest compilation steps. For bootstrap, the count includes the optional seed pass and both self-compilations. It excludes separate contract counters, corpus runs and validation work. No host gene is credited with guest compilation. These commands do not start tracking, sign receipts or submit them.

```sh
b=target/cli/baifai
$b evolve replay evolution/epochs/epoch-002/receipts/selfhost_bootstrap.receipt.json examples/selfhost.bf --json
$b evolve cluster --population evolution/population.json --receipts evolution/epochs/epoch-002/receipts --json
$b evolve score --receipts evolution/epochs/epoch-002/receipts --json
```

- `replay` checks the signed population, installed gene pins and signed receipt. It repeats verification using the recorded strain's tactics and the version 1 receipt settings of 256 cases and 250,000 VM steps per case. The receipt format does not record a solver version, so the measurements use the built-in verifier. A matching program identity, counts and minimum measured steps cannot certify every reported action or the submitter's assessment.
- `cluster --population` restricts triage to signed receipts accepted by the named population. The GitHub triage workflow uses this form. Without a population, the command also handles local unsigned drafts. In either mode repeated copies of the same receipt cannot increase the proposal count.
- `score` and `recombine` preview changes to a signed population when no signing key is supplied. Check `population_written` in the output. A separate `--out PATH` can save an unsigned simulation. A signed update must verify under the existing roots before it is written.
- The optional `scored_receipt_ids` set prevents persisted epochs from counting an accepted receipt twice. Older signed manifests omit it and carry no historical deduplication evidence. Do not feed old receipts back into a live selection cycle as new observations. A preview cannot advance the ledger.

## 3. Compare agent costs

`baifai evolve compare PLAN.json RESULTS.json --json` measures tokens per successful task across a fixed matrix. Use the [benchmark protocol](../bench/README.md) and [development plan](../PLAN.md) for the experiment design and acceptance criteria. Report onboarding and modification costs separately. Include unsuccessful attempts in total consumption.

The existing selection formula uses bytes per node as a proxy. Actual model usage, reconstructed text counts and the compact frontend's lexical counts are distinct measures. Comparison reports are read-only and cannot change signed receipts, population scores or promotion decisions.

### Review a feature across models

`evolve assess` answers two questions. Which tested models spent fewer tokens with a feature? Has a newer model stopped benefiting from a feature that helped its predecessor? The command checks each trial using the same scorer as `evolve compare`. The [BAIFAI policy](../evolution/model_scope.bfc) decides the scope. Each invocation compiles that policy with the configured guest, cross-checks the bytes and requires the strict totality check and embedded tests to pass.

Run the [OS pilot](../bench/os/README.md) with the [benchmark environment](../bench/README.md#replay-the-fixed-samples). The first command regenerates both arms and saves the review in `target/bench/os/signature-trial/scope.json`. The second command shows how to rescore raw measurements independently.

```sh
make os-bench
BAIFAI_COMPILER="$PWD/target/baifai/rebuilt.bf" target/cli/baifai evolve assess \
  evolution/studies/short-signatures.json target/bench/os/signature-trial --json --pretty
```

The [short-signature study](../evolution/studies/short-signatures.json) records the rationale, expected effect and acceptance test retrospectively. Both models used fewer visible tokens on the public OS task. Astra went from 843 to 801 and Sol from 838 to 830. The models also changed their implementations. The review lists both as observed beneficiaries and returns `inconclusive`. It needs full provider usage, unseen tasks, multiple tasks and multiple seeds. Recounting an answer with another tokenizer or timing another execution adds no independent trial.

The [two-way rewrite](../bench/os/README.md#separating-syntax-from-implementation) explains the gap between the observed totals. With each implementation held fixed, the six short signatures save exactly 24 answer tokens on both models. Keep this result with the study for the next optimizer. The model doing the programming receives only its assigned prompt. If a future trial gives it retrieved history, include those tokens in its costs.

#### Prepare a prospective study

1. Freeze one change and its reason, prediction and acceptance test before collecting results. Use the example study as the template. Each roster entry has a `current` object with `model`, `tokenizer` and `plan_sha256`. An optional `predecessor` object has the same fields. Pin real revision identifiers and document the upgrade relationship. Use letters, digits, dots, underscores and hyphens for directory names. Every model revision appears once.
2. Under the input root, put a [paired benchmark](../bench/README.md#run-a-paired-comparison) in each `<model>/<tokenizer>/` directory. Pin the exact bytes of `plan.json` including its final newline. The first arm must match `without`, the second `with`. Use distinct revisions. Keep both arms identical across models, including predecessors. To test retirement, rerun the old feature enabled and disabled on its successors.
3. Match the plan version, controls digest, ordered tasks and seeds, budget, context, meter and optional population digest across all revisions. Pass `--population PATH` for a pinned manifest. Provider tokenizers can differ across models because the policy compares costs only within a model. Visible text requires a common tokenizer. Use version 2 plans to require successful verification.
4. Retain every turn and outcome in `results.json`. Include onboarding, retrieved history, repairs, failed attempts and proof work. The command rejects missing trials, stale plan pins and reused provider evidence, even across revisions. It ignores cached summaries. Keep the study and its digest, plans, original results and review together for the next model upgrade.

#### Interpret a review

The initial review threshold is two current models, two held-out tasks and two seeds per task with provider usage. Statistical confidence requires a separate analysis. Both arms must succeed within budget on every current task and seed. A model benefits if the feature saves tokens on at least one task in **every** seed and never costs more on any paired task. A model shows no benefit when the feature never saves tokens. Other complete patterns are mixed.

| Classification | Evidence required | Review action |
|---|---|---|
| `universal` | Every current model benefits | Consider the common language or guide for the tested roster |
| `model_specific` | A strict subset benefits and every other current model shows no benefit | Consider exposing the change only to the listed beneficiaries |
| `retirement_candidate` | No current model benefits. Every current model has a conclusive predecessor comparison and at least one predecessor benefited | Review withdrawal and backward compatibility before retiring the feature |
| `inconclusive` | A study requirement is missing, a current pair failed, effects vary across tasks or seeds, or retirement lacks supporting history | Check `missing_requirements` and the per-model trial costs |

`benefit_lost_since_predecessor` records individual transitions even if another model still benefits. No classification selects a strain, removes syntax or authorizes signing. The reports are unsigned. Plan hashes cannot authenticate usage, model identity, chronology or the declaration that tasks were held out. Independently check the private provider and grader records before acting on a recommendation.

## 4. Constitutional Quarantine & PR Structural Boundary Gate (`baifai evolve quarantine`)

GitHub Actions (`.github/workflows/quarantine.yml`) runs `baifai evolve quarantine` on configured pull requests and pushes. It also checks the [compiler bootstrap and rebuild](SELF_HOSTING.md). The local quarantine command covers five areas.

1. **BAIFAI only:** It refuses any `*.rs`, `Cargo.toml`, `Cargo.lock` or `build.rs`, except the three frozen answers in `bench/`.
2. **PR Branch / Path Structural Isolation (`--pr-branch` / `--changed-file`):**
   - `gene/<slug>` PRs may ONLY modify files under `genes/<slug>/`.
   - `receipt/*` PRs may ONLY add `evolution/epochs/**/*.receipt.json`.
   - `epoch/*`, `strain/*`, and `recombine/*` branches may ONLY update `evolution/population.json` and `evolution/epochs/**` — never `compiler/**`, `src/**`, `Cargo.*`, `.github/**`, or `schemas/**`.
3. **Gene Sandbox & Formal Proof Gate:** Every gene in `genes/` must match its `gene_id` and `content_sha256`, declare zero host effects (`eff == []`), contain zero unfilled `hole`s, have `100%` deductively `Proven` exports, and compose without export collisions.
4. **Cryptographic Ledger & Receipt Audit:** `evolution/population.json` must carry a valid `manifest_sha256`, pass RFC 8032 Ed25519 signature verification against `trusted_root_pubkeys`, match every on-disk gene's `content_sha256`, and all committed `evolution/epochs/**/receipts/*.json` must pass Ed25519 voter signature and soundness verification.
5. **Golden Corpus Replay:** Each `.bf` in `examples/` must decode and pass static checks. Complete modules also run verification with a 128-case budget and must have no refutation or failing pure test. Use `evolve replay` separately to compare a specific receipt with a witness module.

It also compares the compiler with the pin in `evolution/meta_manifest.json`. It reads every file and folder below `--root` except `.git` and, at the top, `target`, `.claude` and `codeLibrary`, and one that it cannot read is `E_IO`. The first fault ends the audit. `python3 tests/quarantine.py BAIFAI COMPILER.bf` plants faults in a copy of the repository, one at a time, and is part of `make cli-check`.

## What gets built

Until the end of 2026 every piece of work had to propose something for the language. Proposals were built on the day they were written or hardly ever, and nobody could say which one was needed most. Four things replace that.

1. **One list of demands.** Each need of the language is in it once, with the number of times it came up in real work and a small program that shows whether it is met. A program works out the state, so nobody writes "implemented" by hand. `make target/baifai/demands.txt` runs them all and prints one line for each, the best evidence first: `ID STATE COUNT TITLE`. Add to the list when the language got in the way, and count on an existing demand first. Work in which nothing got in the way adds nothing.
2. **A way out for each demand.** Every release with more than repairs in it decides about the first three demands that no earlier release has decided. It builds them, or it rejects them with a reason. A rejected demand comes back by itself when its count has grown. One that was built has to stay met in all later releases.
3. **Numbers that steer.** Every release says how many of the program versions refused in the [recorded trial](../tests/refusals.txt) are still refused, which words of the language no counted program uses, and which part of the project the new lines went to. `make release-numbers LAST=COMMIT` shows the same at any time. If most lines went to a part that the first demands don't name, the next work is somewhere else.
4. **Words earn their place.** A new word of the language needs a program that uses it. A word that none uses is kept with a reason or removed. The count covers the programs of this repository and of the [library](https://github.com/tommac/baifai-library) at the commit that the website names, without tests, examples and measurements. Programs elsewhere may use a word too, so the count asks a question and decides nothing. Ask it before you remove one.

[evolution/steer.bfc](../evolution/steer.bfc) checks this before a release. The [release job](../.github/workflows/release.yml) runs it and puts what it prints into the notes. By hand:

```sh
make release-check VERSION=2.4.0 LAST=COMMIT
```

`LAST` is the commit of the newest release on GitHub. The decisions are in `evolution/releases/VERSION.txt`, one on each line:

| Line | Meaning |
|---|---|
| `demand ID built` | The program of this demand says that it is met. |
| `demand ID rejected COUNT REASON` | It isn't built. `COUNT` is its count in the list on that day. |
| `word WORD keep REASON` | No counted program uses it, and it stays. This holds for later releases too. |
| `word WORD remove REASON` | It is gone by the next release that isn't a repair. |
| `test PATH REASON` | A test file that this release no longer has, and what became of its cases. |
| `; REMARK` | Nothing is decided. |

Collect decisions in `evolution/releases/next.txt`. They count once the file is renamed to the version, and a record of a published release is never changed. A repair release decides about no demand that is still open, adds no word and needs a record only if it met a demand or lost a test file. It may still not lose what an earlier release had built.

A fault came back in 2.3.0 because the only test of its repair was in a file that went with the Rust program. That is why each deleted test file needs a line.

### When two provers disagree

[tests/engines.py](../tests/engines.py) compares the prover with that of 2.2.0, which no longer changes. When the two refuse different functions, one of them is incomplete or the other is wrong, and the comparison alone can't say which. Settle each case with evidence for all inputs: a refutation, or a proof by a third checker that shares no code with either. Never cut back a true proof to make the two agree, and never accept a new one because sampling found nothing against it. Until a case is settled, the gate stays red.

## Iteration feedback

[The ledger](../evolution/ITERATIONS.md) keeps what was observed, proposed and measured, each new entry as a file of its own in [evolution/ledger](../evolution/ledger): the same table with one row. An entry is the evidence behind a demand or a decision, and says which. Use the build to verify implemented features. Preserve queued requests and failures. A local test or build report carries no population vote.

Code-library optimization notes also require an explicit route. [The code-library feedback registry](../evolution/code_library_feedback.json) maps every catalog note to a current-language best practice or a named ledger proposal and records each proposal's evidence, acceptance test and implementation status. `evolution/check_code_library_feedback.py --self-test` rejects unmapped notes, duplicate routes, missing acceptance tests and missing ledger rows and checks escaped-pipe parsing; normal build reconciliation runs the same positive and negative checks. The registry and its report are unsigned and do not change the signed population.

The [OS iteration ledger](../evolution/OS_ITERATIONS.md) accompanies the [OS proposals](../evolution/os_feedback.json). Every rebuild writes `target/baifai/features/report.json`. The `optional_profile` section records actual guest-linked prelude and wire tests and the proof and sampling checks on the guest-built ray tracer. Stable builds preserve the signed champion's own gene set. Missing pins, rejected receipts, a changed historical backlog, unsupported new genes or failing feature tests stop the build.

`make os` additionally initializes a separate stable session in `target/os/`, records the guest compilation there, and uses `evolve report` and `evolve cluster` to produce a local draft and backlog. The receipt uses the normal replay settings. `proof.json` records strict totality separately. The draft's projected instruction counts are estimates and confer no promotion authority.

### The list of demands

[DEMANDS.md](../evolution/DEMANDS.md) says what the language is asked for and what to build next. Every row of the ledger belongs to one demand, and every demand is a file in [evolution/demands](../evolution/demands): the small programs that have to pass once it is met, the wrong ones that have to stay refused, its rows, and measures that count what it would have touched. [demands.bfc](../evolution/demands.bfc) describes the format, runs the programs and works out every state, so nobody writes "implemented" by hand:

| State | Meaning |
|---|---|
| `met` | All its programs pass. |
| `partly` | Some do. |
| `open` | None does. |
| `broken` | A wrong program is no longer refused. This comes before everything else and fails the rebuild. |
| `locked` | Its programs pass only with a gene. Open it to everybody, or remove it. |
| `unused` | They pass, but no counted program uses the form. Say why it stays, or remove it. |
| `rejected` | A release has decided against it, with a line `demand NAME rejected COST REASON` in `evolution/releases/VERSION.txt`. It comes back by itself when its cost has grown. |

The list is sorted by cost in attempts.

- **The language got in your way:** add a ledger entry with the line `Demand: NAME`, and run `make demands`. If several attempts failed for want of it, say how many: `Demand: NAME 13`.
- **No demand asks for it:** add a file. Write its programs first: one that fails today only because the feature is missing, and one that must never pass.
- **You build a demand:** run `make demand NAME=...` until it passes, then `make demands`. A program shows one way to write it. If you build another, change the program with it, and check that it fails with the command from before.
- **A demand is `broken`:** find an input on which the accepted program goes wrong. Then it is a false proof or a lost guard, and its repair comes first. Never make the command weaker for a program without such an input: it was never wrong, so put a wrong one in its place.
- **You change a measure, or new trials have run:** `make demands-count` counts again in about ten minutes.

`make rebuild` runs every program and refuses a list that doesn't say what they did.

## Mandatory promotion gate

Use a clean checkout on a Mac with Apple silicon, with Make, Python 3.9+, Git, tar, zstd and Lean via elan. Prepare the [benchmark environment](../bench/README.md) under `target/bench-env`. Fetch the pinned [BAIFAIProver](https://github.com/tommac/BAIFAIProver) into its own checkout, or set `BAIFAI_PROVER` to a clean checkout at the same commit. This independent checker is written in Rust, so this gate needs Cargo. Nothing of it goes into BAIFAI.

```sh
git clone https://github.com/tommac/BAIFAIProver.git target/BAIFAIProver
git -C target/BAIFAIProver switch --detach "$(cat evolution/prover.lock)"
cargo fetch --locked --manifest-path target/BAIFAIProver/Cargo.toml
elan toolchain install "$(cat target/BAIFAIProver/formal/lean-toolchain)"
make targets
make promotion-gate
```

The `baifai` command can't start a program, so it runs no checks and signs no population: `evolve gate`, `evolve sign-manifest`, `--auto-promote` and `--signing-key` are refused. [evolution/promote.bfc](../evolution/promote.bfc) does both, for a checkout only: `make promote ARGS='gate --population target/proposal.json'` checks a candidate made with a separate `--out`, and `sign-manifest`, `score` and `recombine` with `--signing-key FILE` sign one that has just passed. It keeps the key from the checks, accepts no saved approval, refuses another `evolution/gate.py` than the one it was built with, and `make promote-check` tries to get a signature past it. It checks the canonical digest, gene pins, conflicts and governance invariants. The candidate must match the signed ledger or reference it as its parent. The automatic route retains the existing trust roots and reviewed gene catalog. A new catalog needs executable probes. Key rotation requires separate review.

1. Build twice using BAIFAI. Require byte equality, host agreement, compiler tests, receipt reconciliation, guest feature probes and OS checks. Require the expected verdict on every program in [proof_controls.json](../evolution/proof_controls.json): the strict gate must refuse those that trap or claim nothing and keep the sound proofs. Add the smallest program for each false proof found.
2. Compile and test a probe for every selectable strain. Replay the two OS signature submissions, first-program histories, packed store and representation experiments. Check [budgets](../evolution/targets.json) against the guest size, instruction inventory, index and starter guide. The full schema and earlier human-language comparisons remain visible controls. The 500-token OS goal remains open.
3. Check the separate Prover commit and tree. Build it from a fresh Git archive. Replay the compiler, Pi scheduler and packed example, validating pass outputs and Lean region witnesses. Replay each profile's lowered program separately with the independent interpreter and check its output bytes. Anonymous prelude nodes receive execution replay only. A changed guest outside the pinned compiler proof fails pending independent review.
4. Require the source revision, guest and host to remain unchanged. Emit eligibility for the candidate digest. The CLI reruns this pipeline on automatic promotion, signed scoring, signed recombination and direct manifest signing. A saved report cannot authorize signing. Unsigned scoring and recombination previews may still run without the Prover. No step issues a population vote.

The trusted base includes the reviewed BAIFAI checkout, local execution environment, host lowering, build tools, test oracles, Lean kernel, independent Prover revision and signing authority. The check applies to this CLI and CI. It cannot prevent someone controlling a signing key and a custom client from signing data elsewhere. The evidence concerns recorded compilations and probes, with no universal compiler-correctness claim.

Run `make evolution-report` on committed code to save a dated snapshot for the signed population. CI reruns eligibility, checks for stale measurements and archives the detailed reports. Build and release the [combined site](../website/README.md) after reviewing the snapshot. Keep prior dated reports intact.

### Web server feedback

For each server iteration add an entry whose name begins with `Web ` to [the ledger](../evolution/ledger) and an entry to [web_feedback.json](../evolution/web_feedback.json). Leave the test and rejection lists empty for proposals. To land a feature, implement it, register the integrated name in the clustering engine, add named guest tests to [server.bfc](../baifaiWbServer/server.bfc) and negative fixtures in [check_build.py](../evolution/check_build.py), then mark its row implemented. Every rebuild requires matching records, strict proofs, the current guest digest, host agreement, named passing tests and the expected rejection of negative fixtures. The local report records the program ID, the tested status and the exact failure codes. Unimplemented suggestions stay visible with no vote or signing authority. This process leaves the signed backlog and population intact.

## Adamant and the language

The OS in the [local product ledger](../evolution/products/ledger.json) is the Raspberry Pi experiment. Keep its results separate from Adamant. Start an Adamant review with its actual revision, [feedback](https://github.com/tommac/adamant/blob/f47e3954adcd6d4936b05d659a726e73d7e1712e/evolution/feedback.json), authority rules and workload. Reconcile aliases by the full acceptance test. Never resolve two different needs just because their numbers coincide. A proposal, trial or plan grants no authority.

Use these criteria when a language change is offered to Adamant.

1. **Measure the need.** Record at most three active needs for the trial, with harm, units, bound, noise and a replay against the last admitted version. Address harm first. Freeze the original controls before the change. Pin the [product policy](../evolution/policies/product_step.bfc) by content. Judge one change at a time. Require checks to pass, all floors to hold, no other measured regression and a gain strictly above both 1% and measured noise. Improvement below the requested bound leaves the need open.
2. **Decide in BAIFAI.** Give the need the same ID in Adamant's feedback and the [unsigned language ledger](../evolution/ledger). Preserve the prior revision, counterexample, external authority, allowed effects and budgets. Supply the compiler and artifact digests, tested semantics, proof scope and limits of the result. No unsigned entry can admit a change to the signed population.
3. **Decide again in Adamant.** Independently replay the original workload with that guest build and exact candidate bytes. Reject missing, reused, stale or incompatible evidence. Demonstrate conserved budgets over retries and restores, denied stale grants, storage recovery, state identity and rollback. Keep failed trials and predecessors. A failed replay keeps the OS need open with the counterexample, even if BAIFAI accepted the change.
4. **Obtain separate authority to operate.** An OS acceptance cannot promote a machine by itself. Preserve the prior image and tested state until the operator approves the exact transition. Record host, emulator, cloud guest and physical target results separately. A hardware claim needs the named hardware.

## Evolve the OS, web server and database

The products evolve the way the language should: measure, change one thing, compare with the version in use, keep or reject. [The product ledger](../evolution/products/ledger.json) holds what each one needs, how it is measured and every version judged so far. It is separate from the language proposals above and carries no vote.

```sh
make products                                             # build, check and measure all three
python3 evolution/products/run.py --live webserver        # also measure the public site
python3 evolution/products/run.py os --judge idle-services --note "What changed"
```

| Step | Meaning |
|---|---|
| `repair` | A value is past its floor. Fix it before anything else. |
| `judge` | The source differs from the admitted version. Judge it or restore it. |
| `evolve` | A need is open and can start. |
| `wait` | Every open need waits for a language feature or a person. |
| `hold` | No need is open. Leave the product alone. |

1. **A need is a number.** It names a metric, the value required, why that value, and the evidence. A need closes only when a measurement reaches its bound. Editing text cannot close it.
2. **Three open needs per product.** Close or drop one before adding another. The one that does most harm comes first: lost data, then what a user notices, then cost.
3. **One change at a time.** `--judge` runs the product's checks, measures again and asks [the BAIFAI policy](../evolution/policies/product_step.bfc). It rejects failed checks, a broken floor, any other metric that got worse, and a gain at or below 1% or within the noise. Rejected attempts stay in the ledger and the admitted version does not move.
4. **A need can wait for the language.** It names a proposal that is already recorded. The run lists those proposals, so language work can start with the ones a product is waiting for.

Guest instruction counts are exact and are checked on every rebuild. Timings are compared only on the same kind of machine and carry a noise limit taken from repeated runs. The fixed workloads in `evolution/products/` must not change together with the product they measure. An admission is a local record. It does not deploy, sign or publish anything.
