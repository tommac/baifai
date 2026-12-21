use baifai::benchmark::compare;
use baifai::selfhost::sha256_hex;
use serde_json::{json, Value};
use std::process::Command;

fn fixture() -> (Value, Value) {
    let plan = json!({
        "version":1, "model":"local-model-1", "tokenizer":"test-v1",
        "meter":"provider_usage", "context":"retained", "budget_tokens":300,
        "controls_sha256":"a".repeat(64),
        "arms":[{"id":"current","revision":"1"},{"id":"candidate","revision":"2"}],
        "tasks":["build","edit"],"seeds":[11,22]
    });
    let hash = sha256_hex(plan.to_string().as_bytes());
    let mut rows = vec![];
    for seed in [11, 22] {
        for task in ["build", "edit"] {
            for arm in ["current", "candidate"] {
                rows.push(json!({
                    "plan_sha256":hash,"arm":arm,"task":task,"seed":seed,
                    "evidence_sha256":sha256_hex(format!("{arm}-{task}-{seed}").as_bytes()),"outcome":"passed",
                    "turns":[{"phase":if task=="build" {"generation"} else {"modification"},
                        "input_tokens":100,"output_tokens":if arm=="candidate" {50} else {100},
                        "cached_input_tokens":80,"reasoning_tokens":20,"guide_tokens":12}]
                }));
            }
        }
    }
    (plan, Value::Array(rows))
}

fn report(plan: &Value, rows: &Value) -> Value {
    compare(
        plan.to_string().as_bytes(),
        rows.to_string().as_bytes(),
        None,
    )
    .unwrap()
}

#[test]
fn charges_guide_reasoning_cache_and_repairs_once() {
    let (p, mut rows) = fixture();
    rows[1]["turns"].as_array_mut().unwrap().push(json!({
        "phase":"repair","input_tokens":25,"output_tokens":5
    }));
    rows.as_array_mut().unwrap().reverse();
    let result = report(&p, &rows);
    let a = &result["arms"]["candidate"];
    assert_eq!(a["total_tokens"], 630);
    assert_eq!(a["passed_without_repair"], 3);
    assert_eq!(a["turns"], 5);
    assert_eq!(a["tokens_per_success"], 157.5);
    assert_eq!(
        a["tokens_by_phase"],
        json!({"learning":48,"generation":276,"modification":276,"repair":30})
    );
    assert_eq!(result["arms"]["current"]["reasoning_tokens"], 80);
    assert_eq!(result["arms"]["current"]["cached_input_tokens"], 320);
    assert!(a["reasoning_tokens"].is_null());
    assert_eq!(result["comparisons"]["candidate"]["wins"], 4);
    assert_eq!(
        result["comparisons"]["candidate"]["lower_cost_for_review"],
        true
    );
    assert_eq!(result["population_written"], false);
}

#[test]
fn cheap_failures_and_overruns_cannot_earn_an_improvement() {
    let (p, mut rows) = fixture();
    rows[1]["outcome"] = json!("timeout");
    rows[1]["turns"] = json!([{"phase":"learning","input_tokens":1,"output_tokens":0}]);
    let result = report(&p, &rows);
    let a = &result["arms"]["candidate"];
    assert_eq!(a["passed"], 3);
    assert_eq!(a["timeouts"], 1);
    assert_eq!(a["tokens_per_success"], json!(451.0 / 3.0));
    let c = &result["comparisons"]["candidate"];
    assert_eq!(c["lost"], json!([{"task":"build","seed":11}]));
    assert_eq!(c["lower_cost_for_review"], false);
    assert_eq!(c["matched_savings_fraction"], 0.25);
    for i in [3, 5, 7] {
        rows[i]["turns"][0]["input_tokens"] = json!(280);
    }
    let result = report(&p, &rows);
    let a = &result["arms"]["candidate"];
    assert_eq!(a["exhausted"], 3);
    assert_eq!(a["tokens_on_unsolved"], 991);
    assert!(a["tokens_per_success"].is_null());
    assert!(result["comparisons"]["candidate"]["matched_savings_fraction"].is_null());
}

#[test]
fn incomplete_or_unmatched_matrices_and_bad_telemetry_are_rejected() {
    let (p, rows) = fixture();
    let bad = |r: &Value| {
        assert!(compare(p.to_string().as_bytes(), r.to_string().as_bytes(), None).is_err())
    };
    let mut r = rows.clone();
    r[0]["evidence_sha256"] = rows[1]["evidence_sha256"].clone();
    bad(&r);
    let mut r = rows.clone();
    r.as_array_mut().unwrap().pop();
    bad(&r);
    r.as_array_mut().unwrap().push(rows[0].clone());
    bad(&r);
    let mut extra = rows.clone();
    let mut unexpected = rows[0].clone();
    unexpected["seed"] = json!(99);
    extra.as_array_mut().unwrap().push(unexpected);
    bad(&extra);
    for (path, value) in [
        ("/0/seed", json!(33)),
        ("/0/plan_sha256", json!("f".repeat(64))),
        ("/1/turns", json!([])),
        ("/1/turns/0/guide_tokens", json!(101)),
        ("/1/turns/0/reasoning_tokens", json!(51)),
        ("/1/turns/0/cached_input_tokens", json!(101)),
        ("/1/turns/0/output_tokens", json!(-1)),
        ("/1/outcome", json!("skipped")),
    ] {
        let mut r = rows.clone();
        *r.pointer_mut(path).unwrap() = value;
        bad(&r);
    }
    let mut changed = p;
    changed["model"] = json!("different");
    assert!(compare(
        changed.to_string().as_bytes(),
        rows.to_string().as_bytes(),
        None
    )
    .is_err());
}

#[test]
fn visible_text_cannot_drive_evolution_and_signed_population_pins_are_enforced() {
    let (mut p, mut rows) = fixture();
    let population = "evolution/population.json";
    let original = std::fs::read(population).unwrap();
    let manifest: Value = serde_json::from_slice(&original).unwrap();
    p["meter"] = json!("visible_text");
    p["population_sha256"] = manifest["manifest_sha256"].clone();
    let hash = sha256_hex(p.to_string().as_bytes());
    for row in rows.as_array_mut().unwrap() {
        row["plan_sha256"] = json!(hash);
    }
    for pin in [None, Some("different")] {
        assert!(compare(p.to_string().as_bytes(), rows.to_string().as_bytes(), pin).is_err());
    }
    let dir = std::env::temp_dir().join(format!("baifai-compare-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let plan = dir.join("plan.json");
    let results = dir.join("results.json");
    std::fs::write(&plan, p.to_string()).unwrap();
    std::fs::write(&results, rows.to_string()).unwrap();
    let out = Command::new(env!("CARGO_BIN_EXE_baifai"))
        .args(["evolve", "compare", "--population", population, "--json"])
        .arg(&plan)
        .arg(&results)
        .output()
        .unwrap();
    assert!(out.status.success(), "{:?}", out);
    let result: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(
        result["comparisons"]["candidate"]["lower_cost_for_review"],
        false
    );
    assert_eq!(std::fs::read(population).unwrap(), original);
    std::fs::remove_file(plan).unwrap();
    std::fs::remove_file(results).unwrap();
    std::fs::remove_dir(dir).unwrap();
}

#[test]
fn verified_trials_charge_unsolved_attempts_proofs_repairs_and_overruns() {
    let (mut p, mut rows) = fixture();
    p["version"] = json!(2);
    let hash = sha256_hex(p.to_string().as_bytes());
    for r in rows.as_array_mut().unwrap() {
        r["plan_sha256"] = json!(hash);
        r["outcome"] = json!("verified");
        r["turns"].as_array_mut().unwrap().push(json!({
            "phase":"proof", "input_tokens":30, "output_tokens":10
        }));
    }
    rows[1]["turns"].as_array_mut().unwrap().push(json!({
        "phase":"repair", "input_tokens":70, "output_tokens":20
    }));
    rows[3]["outcome"] = json!("failed");
    rows[5]["outcome"] = json!("unavailable");
    rows[7]["turns"][1]["input_tokens"] = json!(150);
    let result = report(&p, &rows);
    let stats = &result["arms"]["candidate"];
    assert_eq!(stats["verification"]["verified_tasks"], 1);
    assert_eq!(stats["verification"]["unavailable"], 1);
    assert_eq!(stats["exhausted"], 1);
    assert_eq!(stats["tokens_on_unsolved"], 690);
    assert_eq!(stats["tokens_by_phase"]["proof"], 280);
    assert_eq!(stats["tokens_by_phase"]["repair"], 90);
    assert_eq!(stats["verification"]["tokens_per_verified_task"], 970.0);
    rows[1]["outcome"] = json!("failed");
    let result = report(&p, &rows);
    assert!(result["arms"]["candidate"]["verification"]["tokens_per_verified_task"].is_null());
    let bad = |r: &Value| {
        assert!(compare(p.to_string().as_bytes(), r.to_string().as_bytes(), None).is_err());
    };
    rows[0]["outcome"] = json!("passed");
    bad(&rows);
    rows[0]["outcome"] = json!("verified");
    rows[0]["turns"][1]["output_tokens"] = json!(0);
    bad(&rows);
}
