//! Apply one guest-built policy to the paired measurements for a frozen roster.
use super::{digest, invalid, score, sha256_hex, Meter, Score};
use crate::diagnostic::Diagnostic;
use crate::ir::{Module, NodeKind, Type};
use crate::selfhost::{configured_compiler, self_build};
use crate::verify::{verify_total_proof_gate, VerifyOptions};
use crate::vm::{RuntimeValue as V, Vm, VmConfig};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;

const POLICY: &[u8] = include_bytes!("../../evolution/model_scope.bfc");

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Study {
    version: u32,
    feature: String,
    rationale: String,
    prediction: String,
    acceptance_test: String,
    held_out: bool,
    without: String,
    with: String,
    roster: Vec<Lineage>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Lineage {
    current: Pin,
    #[serde(skip_serializing_if = "Option::is_none")]
    predecessor: Option<Pin>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Pin {
    model: String,
    tokenizer: String,
    plan_sha256: String,
}

fn component(s: &str) -> bool {
    !matches!(s, "" | "." | "..")
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-._".contains(&b))
}

impl Study {
    fn validate(&self) -> Result<(), Diagnostic> {
        if self.version != 1
            || self.roster.is_empty()
            || [
                &self.feature,
                &self.rationale,
                &self.prediction,
                &self.acceptance_test,
            ]
            .iter()
            .any(|s| s.trim().is_empty())
        {
            return Err(invalid("missing study design or unsupported study version"));
        }
        let mut models = BTreeSet::new();
        for row in &self.roster {
            for pin in std::iter::once(&row.current).chain(&row.predecessor) {
                if !component(&pin.model)
                    || !component(&pin.tokenizer)
                    || !models.insert(pin.model.to_ascii_lowercase())
                    || !digest(&pin.plan_sha256)
                {
                    return Err(invalid("invalid or repeated model revision or plan pin"));
                }
            }
        }
        Ok(())
    }
}

fn call(module: &Module, name: &str, args: Vec<V>, result: Type) -> Result<V, Diagnostic> {
    let f = module
        .resolve_node(name)
        .ok_or_else(|| invalid("missing scope policy"))?;
    if f.kind != NodeKind::Fn
        || !f.effects.is_empty()
        || f.return_type != result
        || f.params.len() != args.len()
        || f.params
            .iter()
            .zip(&args)
            .any(|(t, v)| *t != v.runtime_type())
    {
        return Err(invalid("incorrect scope policy signature"));
    }
    let config = VmConfig {
        max_steps: 10_000_000,
        ..VmConfig::pure_default()
    };
    Vm::new(module, config, None).eval_function(f, args)
}

// The scorer stores a full seed-major matrix and has already applied each
// budget. Pass both success flags even on retries, timeouts and unavailable proofs.
fn effect(module: &Module, report: &Score) -> Result<String, Diagnostic> {
    let [off, on] = &report.plan.arms[..] else {
        return Err(invalid("expected exactly two arms"));
    };
    let pair = Type::Tuple(vec![Type::Bool, Type::I64, Type::Bool, Type::I64]);
    let count = report.plan.tasks.len();
    let tokens = |n| {
        i64::try_from(n)
            .map(V::I64)
            .map_err(|_| invalid("token count out of range"))
    };
    let mut seeds = Vec::new();
    for (without, with) in report.task_seed_costs[&off.id]
        .chunks_exact(count)
        .zip(report.task_seed_costs[&on.id].chunks_exact(count))
    {
        let mut rows = Vec::new();
        for ((_, _, a), (_, _, b)) in without.iter().zip(with) {
            rows.push(V::tuple(vec![
                V::Bool(a.passed),
                tokens(a.tokens)?,
                V::Bool(b.passed),
                tokens(b.tokens)?,
            ]));
        }
        seeds.push(V::list(pair.clone(), rows));
    }
    let V::Str(text) = call(
        module,
        "effect",
        vec![V::list(Type::List(Box::new(pair)), seeds)],
        Type::Str,
    )?
    else {
        return Err(invalid("invalid model effect"));
    };
    Ok(text.as_ref().clone())
}

/// The caller authenticates any population pin. No saved comparison, vote or
/// recommendation is consumed. The roster names every expected input directory.
pub fn assess(
    study_bytes: &[u8],
    root: &Path,
    population: Option<&str>,
) -> Result<Value, Vec<Diagnostic>> {
    let study: Study =
        serde_json::from_slice(study_bytes).map_err(|e| vec![invalid(format!("study: {e}"))])?;
    study.validate().map_err(|e| vec![e])?;
    let build = self_build(&configured_compiler()?, POLICY, 500_000_000, false, true)?;
    let mut module = crate::binary::decode_module(&build.bytes).map_err(|e| vec![e])?;
    let gate = verify_total_proof_gate(&mut module, &VerifyOptions::strict_total());
    if !gate.passed {
        return Err(gate.diagnostics);
    }
    let mut evidence = BTreeSet::new();
    let mut matrix = None;
    let mut models = BTreeMap::new();
    let mut effects = BTreeMap::new();
    for row in &study.roster {
        for pin in std::iter::once(&row.current).chain(&row.predecessor) {
            let dir = root.join(&pin.model).join(&pin.tokenizer);
            let read = |file: &str| {
                std::fs::read(dir.join(file))
                    .map_err(|e| vec![invalid(format!("{} / {file}: {e}", pin.model))])
            };
            let bytes = read("plan.json")?;
            let results = read("results.json")?;
            let mut report = score(&bytes, &results, population, &mut evidence)
                .map_err(|e| vec![e.detail("model", pin.model.as_str())])?;
            let p = &report.plan;
            if report.plan_sha256 != pin.plan_sha256
                || p.model != pin.model
                || p.tokenizer != pin.tokenizer
                || p.arms.len() != 2
                || p.arms[0].id != study.without
                || p.arms[1].id != study.with
                || p.arms[0]
                    .revision
                    .trim()
                    .eq_ignore_ascii_case(p.arms[1].revision.trim())
            {
                return Err(vec![invalid(format!(
                    "wrong plan, model or arms for {}",
                    pin.model
                ))]);
            }
            // Provider token counts stay within each pinned model. Reconstructed
            // text, by contrast, must use a common tokenizer for the entire study.
            report.plan.model.clear();
            if report.plan.meter == Meter::ProviderUsage {
                report.plan.tokenizer.clear();
            }
            if matrix.as_ref().is_some_and(|design| design != &report.plan) {
                return Err(vec![invalid(format!(
                    "unmatched controls for {}",
                    pin.model
                ))]);
            }
            let observed = effect(&module, &report).map_err(|e| vec![e])?;
            matrix.get_or_insert(report.plan);
            models.insert(
                &pin.model,
                json!({
                    "effect": observed, "results_sha256": sha256_hex(&results),
                    "arms": report.arms, "comparison": report.comparisons[&study.with],
                    "task_seed_costs": report.task_seed_costs
                }),
            );
            effects.insert(&pin.model, observed);
        }
    }
    let matrix = matrix.expect("validated nonempty roster");
    let mut rows = Vec::new();
    let mut beneficiaries = Vec::new();
    let mut lost_benefit = Vec::new();
    for row in &study.roster {
        let current = &effects[&row.current.model];
        if current == "benefit" {
            beneficiaries.push(&row.current.model);
        }
        let previous = row
            .predecessor
            .as_ref()
            .map(|pin| effects[&pin.model].as_str())
            .unwrap_or("missing");
        if previous == "benefit" && current == "no_benefit" {
            lost_benefit.push(&row.current.model);
        }
        rows.push(V::tuple(vec![
            V::str(current.clone()),
            V::str(previous.to_owned()),
        ]));
    }
    let tasks = matrix.tasks.len();
    let seeds = matrix.seeds.len();
    let provider = matrix.meter == Meter::ProviderUsage;
    let V::Tuple(decision) = call(
        &module,
        "scope",
        vec![
            V::list(Type::Tuple(vec![Type::Str, Type::Str]), rows),
            V::Bool(provider),
            V::Bool(study.held_out),
            V::I64(tasks as i64),
            V::I64(seeds as i64),
        ],
        Type::Tuple(vec![Type::Str, Type::List(Box::new(Type::Str))]),
    )
    .map_err(|e| vec![e])?
    else {
        return Err(vec![invalid("invalid scope decision")]);
    };
    let mut matrix = json!(matrix);
    let fields = matrix.as_object_mut().unwrap();
    fields.remove("model");
    if provider {
        fields.remove("tokenizer");
    }
    Ok(json!({
        "study": study, "study_sha256": sha256_hex(study_bytes), "matrix": matrix,
        "policy": build.report, "proven_functions": gate.proven_pure_fn_count,
        "passed_policy_tests": gate.passed_compile_time_tests,
        "models": models, "observed_beneficiaries": beneficiaries,
        "benefit_lost_since_predecessor": lost_benefit,
        "classification": decision[0].to_json(), "missing_requirements": decision[1].to_json(),
        "advisory_only": true, "population_written": false, "usage_authenticated": false
    }))
}
