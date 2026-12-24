//! Read-only agent cost comparisons. A plan fixes the full matrix of trials.
//! Unlike signed V1 evolution receipts, these observations carry no voting power.
use crate::diagnostic::Diagnostic;
use crate::selfhost::sha256_hex;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

mod assess;
pub use assess::assess;

#[derive(Deserialize, Serialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Plan {
    version: u32,
    model: String,
    tokenizer: String,
    meter: Meter,
    context: Context,
    controls_sha256: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    population_sha256: Option<String>,
    budget_tokens: u32,
    arms: Vec<Arm>,
    tasks: Vec<String>,
    seeds: Vec<u64>,
}

#[derive(Deserialize, Serialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Arm {
    id: String,
    revision: String,
}

#[derive(Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Meter {
    VisibleText,
    ProviderUsage,
}

#[derive(Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Context {
    Fresh,
    Retained,
}

#[derive(Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Outcome {
    Passed,
    Verified,
    Unavailable,
    Failed,
    Timeout,
    BudgetExhausted,
}

#[derive(Deserialize, Serialize, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
#[serde(rename_all = "snake_case")]
enum Phase {
    Learning,
    Generation,
    Modification,
    Repair,
    Proof,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Turn {
    phase: Phase,
    input_tokens: u32,
    output_tokens: u32,
    #[serde(default)]
    cached_input_tokens: Option<u32>,
    #[serde(default)]
    reasoning_tokens: Option<u32>,
    // Allows a starter guide inside the first coding prompt to be attributed
    // once. This is already part of input_tokens.
    #[serde(default)]
    guide_tokens: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Trial {
    plan_sha256: String,
    arm: String,
    task: String,
    seed: u64,
    evidence_sha256: String,
    outcome: Outcome,
    turns: Vec<Turn>,
}

#[derive(Default, Serialize)]
struct Stats {
    passed: usize,
    failed: usize,
    passed_without_repair: usize,
    turns: usize,
    timeouts: usize,
    exhausted: usize,
    input_tokens: u64,
    output_tokens: u64,
    total_tokens: u64,
    tokens_on_unsolved: u64,
    cached_input_tokens: Option<u64>,
    reasoning_tokens: Option<u64>,
    tokens_by_phase: BTreeMap<Phase, u64>,
    tokens_per_success: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    verification: Option<Verification>,
}

#[derive(Default, Serialize)]
struct Verification {
    verified_tasks: usize,
    unavailable: usize,
    tokens_per_verified_task: Option<f64>,
}

#[derive(Serialize)]
struct Cost {
    passed: bool,
    tokens: u64,
}

#[derive(Serialize)]
struct Score {
    plan_sha256: String,
    plan: Plan,
    baseline: String,
    arms: BTreeMap<String, Stats>,
    comparisons: BTreeMap<String, Value>,
    trials_per_arm: usize,
    task_seed_costs: BTreeMap<String, Vec<(String, u64, Cost)>>,
    population_written: bool,
    usage_authenticated: bool,
}

fn invalid(msg: impl Into<String>) -> Diagnostic {
    Diagnostic::error("E_BENCHMARK", msg)
}

fn digest(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|b| b.is_ascii_hexdigit())
}

fn distinct<'a>(names: impl Iterator<Item = &'a str>) -> bool {
    let mut seen = BTreeSet::new();
    names
        .into_iter()
        .all(|s| !s.is_empty() && s.trim() == s && seen.insert(s))
}

impl Stats {
    fn record(&mut self, trial: &Trial, budget: u32) -> Result<Cost, Diagnostic> {
        match (&self.verification, &trial.outcome) {
            (None, Outcome::Verified | Outcome::Unavailable) | (Some(_), Outcome::Passed) => {
                return Err(invalid(
                    "verification outcomes require a version 2 plan, which disallows bare passes",
                ));
            }
            (Some(_), Outcome::Verified) => {
                let generated = |phase| {
                    trial
                        .turns
                        .iter()
                        .any(|t| t.phase == phase && t.output_tokens > 0)
                };
                if !generated(Phase::Proof)
                    || !(generated(Phase::Generation) || generated(Phase::Modification))
                {
                    return Err(invalid(
                        "verified tasks require measured source and proof generation",
                    ));
                }
            }
            _ => {}
        }
        let mut tokens = 0;
        for t in &trial.turns {
            let count = u64::from(t.input_tokens) + u64::from(t.output_tokens);
            if count == 0
                || t.guide_tokens > t.input_tokens
                || t.cached_input_tokens.is_some_and(|v| v > t.input_tokens)
                || t.reasoning_tokens.is_some_and(|v| v > t.output_tokens)
            {
                return Err(invalid("invalid inclusive usage or token breakdown"));
            }
            tokens += count;
            self.input_tokens += u64::from(t.input_tokens);
            self.output_tokens += u64::from(t.output_tokens);
            self.cached_input_tokens = self
                .cached_input_tokens
                .zip(t.cached_input_tokens)
                .map(|(a, b)| a + u64::from(b));
            self.reasoning_tokens = self
                .reasoning_tokens
                .zip(t.reasoning_tokens)
                .map(|(a, b)| a + u64::from(b));
            *self.tokens_by_phase.entry(Phase::Learning).or_default() += u64::from(t.guide_tokens);
            *self.tokens_by_phase.entry(t.phase).or_default() += count - u64::from(t.guide_tokens);
        }
        if tokens == 0 {
            return Err(invalid("missing measured usage for a trial"));
        }
        self.turns += trial.turns.len();
        self.total_tokens += tokens;
        let passed = matches!(trial.outcome, Outcome::Passed | Outcome::Verified)
            && tokens <= u64::from(budget);
        if passed {
            if !trial.turns.iter().any(|t| t.output_tokens != 0) {
                return Err(invalid("a passing trial needs measured model output"));
            }
            self.passed += 1;
            self.passed_without_repair +=
                usize::from(!trial.turns.iter().any(|t| t.phase == Phase::Repair));
        } else {
            self.tokens_on_unsolved += tokens;
            self.failed += 1;
            self.timeouts += usize::from(trial.outcome == Outcome::Timeout);
            self.exhausted += usize::from(
                trial.outcome == Outcome::BudgetExhausted || tokens > u64::from(budget),
            );
        }
        self.tokens_per_success =
            (self.passed != 0).then_some(self.total_tokens as f64 / self.passed as f64);
        if let Some(v) = &mut self.verification {
            v.unavailable += usize::from(trial.outcome == Outcome::Unavailable);
            v.verified_tasks = self.passed;
            v.tokens_per_verified_task = self.tokens_per_success;
        }
        Ok(Cost { passed, tokens })
    }
}

/// Compare identical tasks and seeds within a single model, tokenizer and
/// context regime. The plan digest covers the exact file bytes, including LF.
pub fn compare(
    plan_bytes: &[u8],
    results: &[u8],
    population: Option<&str>,
) -> Result<Value, Diagnostic> {
    let report = score(plan_bytes, results, population, &mut BTreeSet::new())?;
    Ok(json!(report))
}

// Each distinct provider trial may contribute only once, even across models.
fn score(
    plan_bytes: &[u8],
    results: &[u8],
    population: Option<&str>,
    provider_evidence: &mut BTreeSet<String>,
) -> Result<Score, Diagnostic> {
    let plan: Plan =
        serde_json::from_slice(plan_bytes).map_err(|e| invalid(format!("plan: {e}")))?;
    let hash = sha256_hex(plan_bytes);
    if !matches!(plan.version, 1 | 2)
        || plan.budget_tokens == 0
        || plan.model.trim().is_empty()
        || plan.tokenizer.trim().is_empty()
        || !digest(&plan.controls_sha256)
        || plan.arms.len() < 2
        || plan.arms.iter().any(|a| a.revision.trim().is_empty())
        || !distinct(plan.arms.iter().map(|a| a.id.as_str()))
        || plan.tasks.is_empty()
        || !distinct(plan.tasks.iter().map(String::as_str))
        || plan.seeds.is_empty()
        || plan.seeds.iter().collect::<BTreeSet<_>>().len() != plan.seeds.len()
    {
        return Err(invalid(
            "invalid plan, budget, controls, arms, tasks or seeds",
        ));
    }
    if plan.population_sha256.as_deref() != population || population.is_some_and(|s| !digest(s)) {
        return Err(invalid(
            "supply the signed population pinned by the plan, or omit both",
        ));
    }

    let trials: Vec<Trial> =
        serde_json::from_slice(results).map_err(|e| invalid(format!("trials: {e}")))?;
    let mut rows = BTreeMap::new();
    for r in &trials {
        if r.plan_sha256 != hash || !digest(&r.evidence_sha256) {
            return Err(invalid(
                "trial is for a different plan or lacks an evidence digest",
            ));
        }
        if plan.meter == Meter::ProviderUsage
            && !provider_evidence.insert(r.evidence_sha256.to_ascii_lowercase())
        {
            return Err(invalid("reused provider trial evidence"));
        }
        if rows
            .insert((r.arm.as_str(), r.task.as_str(), r.seed), r)
            .is_some()
        {
            return Err(invalid("duplicate arm/task/seed"));
        }
    }
    let mut stats = BTreeMap::new();
    let mut costs = BTreeMap::new();
    for arm in &plan.arms {
        let mut totals = Stats {
            cached_input_tokens: Some(0),
            reasoning_tokens: Some(0),
            verification: (plan.version == 2).then(Verification::default),
            ..Stats::default()
        };
        let mut observations = Vec::new();
        for &seed in &plan.seeds {
            for task in &plan.tasks {
                let r = rows
                    .remove(&(arm.id.as_str(), task.as_str(), seed))
                    .ok_or_else(|| invalid(format!("missing {} / {task} / seed {seed}", arm.id)))?;
                observations.push((task.clone(), seed, totals.record(r, plan.budget_tokens)?));
            }
        }
        stats.insert(arm.id.clone(), totals);
        costs.insert(arm.id.clone(), observations);
    }
    if !rows.is_empty() {
        return Err(invalid("unexpected trial outside the planned matrix"));
    }

    let baseline = &plan.arms[0].id;
    let mut comparisons = BTreeMap::new();
    for arm in &plan.arms[1..] {
        let mut lost = Vec::new();
        let mut gained = Vec::new();
        let (mut wins, mut ties, mut losses) = (0, 0, 0);
        let (mut base_total, mut candidate_total) = (0, 0);
        for ((task, seed, b), (_, _, c)) in costs[baseline].iter().zip(&costs[&arm.id]) {
            match (b.passed, c.passed) {
                (true, false) => lost.push(json!({"task": task, "seed": seed})),
                (false, true) => gained.push(json!({"task": task, "seed": seed})),
                (false, false) => {}
                (true, true) => {
                    base_total += b.tokens;
                    candidate_total += c.tokens;
                    match c.tokens.cmp(&b.tokens) {
                        std::cmp::Ordering::Less => wins += 1,
                        std::cmp::Ordering::Greater => losses += 1,
                        std::cmp::Ordering::Equal => ties += 1,
                    }
                }
            }
        }
        let savings = (base_total != 0).then_some(1.0 - candidate_total as f64 / base_total as f64);
        let cheaper = stats[&arm.id]
            .tokens_per_success
            .zip(stats[baseline].tokens_per_success)
            .is_some_and(|(c, b)| c < b);
        let complete = [&stats[baseline], &stats[&arm.id]]
            .iter()
            .all(|s| s.verification.as_ref().is_none_or(|v| v.unavailable == 0));
        comparisons.insert(
            arm.id.clone(),
            json!({
                "lost":lost, "gained":gained, "matched_successes":wins+ties+losses,
                "wins":wins, "ties":ties, "losses":losses, "matched_savings_fraction": savings,
                "lower_cost_for_review":complete && plan.meter == Meter::ProviderUsage &&
                    lost.is_empty() && candidate_total < base_total && cheaper
            }),
        );
    }
    Ok(Score {
        plan_sha256: hash,
        baseline: baseline.clone(),
        arms: stats,
        comparisons,
        trials_per_arm: plan.tasks.len() * plan.seeds.len(),
        task_seed_costs: costs,
        plan,
        population_written: false,
        usage_authenticated: false,
    })
}
