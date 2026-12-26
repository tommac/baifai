//! Two-Tier Formal Verification & Counterexample Synthesis Engine (`baifai verify`).
//!
//! - **Tier 1A (Native Exhaustive):** Exact finite-domain exhaustion on the Register VM when
//!   `pre` restricts inputs to a small finite lattice (`<= 4,096` states, e.g. `factorial` over `0..=20`).
//! - **Tier 1B (Native DBM Zone Prover):** Path-sensitive Difference-Bound Matrix (`x_i - x_j <= c`
//!   over `i128`) relational & interval prover over `2^64` domains (proves `clamp`, `safe_abs`,
//!   guarded `div`, linear bounds in `<1ms` with zero external dependencies).
//! - **Tier 1C (Native Adversarial & Property Fuzzer):** Inflection-constant boundary lattice +
//!   SplitMix64 PRNG sampling inside `pre` bounds, replayed on the Register VM for zero-false-positive
//!   concrete counterexamples (`E_COUNTEREXAMPLE`).
//! - **Tier 2 (Portable `QF_BV` SMT-LIB 2.6 Backend):** Exact 64-bit two's-complement bitvector
//!   encoding (`--emit-smt2`). With `--smt-solver` a solver proposes counterexamples. It never
//!   proves anything: this verifier cannot check its `unsat`, nor that it is a solver at all.

use crate::diagnostic::Diagnostic;
use crate::ir::{
    CallTarget, GuardedFn, InstOp, Module, Node, NodeId, NodeKind, Operand, Region, Terminator,
    Type, VerificationCert,
};
use crate::vm::{FnEvalOutcome, RuntimeValue, Vm, VmConfig};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::cell::Cell;
use std::collections::{BTreeMap, BTreeSet};
use std::io::Write;
use std::process::{Command, Stdio};
use std::rc::Rc;

#[derive(Clone, Debug)]
pub struct VerifyOptions {
    pub max_cases: usize,
    pub max_steps_per_case: usize,
    /// A program that may propose failing inputs. No verdict rests on its word.
    pub smt_solver: Option<String>,
    pub enabled_tactics: BTreeSet<String>,
    /// Effects that need permission, each with a function that may perform it. A name could mean
    /// any function, so it is given by its id.
    pub guards: Vec<(crate::ir::Effect, NodeId)>,
}

impl Default for VerifyOptions {
    fn default() -> Self {
        Self {
            max_cases: 1_024,
            max_steps_per_case: 250_000,
            smt_solver: None,
            enabled_tactics: BTreeSet::new(),
            guards: Vec::new(),
        }
    }
}

impl VerifyOptions {
    /// Returns strict Zero-Crash Total-Proof options activating all sound deductive tactics.
    pub fn strict_total() -> Self {
        Self {
            enabled_tactics: BTreeSet::from([
                "tactic.tuple_scalarize".to_owned(),
                "tactic.adt_scalarize".to_owned(),
                "tactic.structural_induction".to_owned(),
                "tactic.tuple_bound_sampling".to_owned(),
                "tactic.acyclic_select_join_coalescing".to_owned(),
                "tactic.measure_induction".to_owned(),
            ]),
            ..Self::default()
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TotalProofReport {
    pub passed: bool,
    pub total_fn_count: usize,
    pub proven_pure_fn_count: usize,
    pub verified_effectful_fn_count: usize,
    pub passed_compile_time_tests: usize,
    pub reports: Vec<NodeVerifyReport>,
    pub diagnostics: Vec<Diagnostic>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct NodeVerifyReport {
    pub node_id: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub alias: Option<String>,
    pub certificate: VerificationCert,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub smt2_available: Option<bool>,
}

/// No input satisfies the precondition. A gate must not count such a function as proven.
const E_PRE_UNSAT: &str = "E_PRE_UNSAT";
/// The module declares nothing that a gate could prove or test.
const E_EMPTY_MODULE: &str = "E_EMPTY_MODULE";

/// Verifies all pure, hole-free `fn` declarations in `module`, updating `module.certs`.
/// Processes callees before callers in topological SCC order so higher-order/caller tactics
/// can inspect already-issued callee `Proven` certificates.
pub fn verify_module(module: &mut Module, opts: &VerifyOptions) -> Vec<NodeVerifyReport> {
    verify_module_with_trusted_certs(module, opts, &BTreeMap::new())
}

/// The functions that `verify_module` doesn't look at, by their names, and what each has instead of a proof.
pub fn skipped_fns(module: &Module) -> Vec<(String, NodeId, &'static str)> {
    let why = |n: &Node| match n.has_holes() {
        true => Some("it still has holes"),
        false if touches_outside(n) => Some("it has effects"),
        false => None,
    };
    let fns = module.nodes.iter().filter(|(_, n)| n.kind == NodeKind::Fn);
    let mut found: Vec<_> = fns
        .filter_map(|(id, n)| Some((module.label(id), *id, why(n)?)))
        .collect();
    found.sort();
    found
}

/// Names in the reply of `verify_module` what it didn't look at.
pub fn name_skipped(reply: &mut Value, module: &Module) {
    let names: Vec<String> = skipped_fns(module).into_iter().map(|f| f.0).collect();
    if !names.is_empty() {
        reply["skipped"] = json!(names);
    }
}

/// Whether the author wrote a function. The ones that a front end adds are in every module that it makes.
fn has_functions(module: &Module) -> bool {
    let written = module.written();
    let is_fn = |id: &NodeId| module.nodes[id].kind == NodeKind::Fn;
    written.keys().any(is_fn)
}

/// The refusal of what `verify_module` doesn't look at, where every function has to be proven, and of a module without one.
pub fn skipped_diagnostics(module: &Module) -> Vec<Diagnostic> {
    if !has_functions(module) {
        let nothing = "there is no function to prove (--require-proven)";
        return vec![Diagnostic::error(E_EMPTY_MODULE, nothing)];
    }
    let refusal = |(name, id, why): (String, NodeId, &str)| {
        let hint = match why {
            "it has effects" => ", and only 'check --strict-total' looks at such functions",
            _ => "",
        };
        Diagnostic::error(
            "E_UNPROVEN",
            format!("function '{name}' has no proof (--require-proven): {why}{hint}"),
        )
        .node(id.to_hex())
        .alias_opt(module.primary_alias(&id))
    };
    skipped_fns(module).into_iter().map(refusal).collect()
}

/// Orders functions so that each comes after those it calls. Mutual recursion stays together.
fn callees_first(module: &Module, ids: &[NodeId]) -> Vec<NodeId> {
    let id_to_idx: BTreeMap<NodeId, usize> =
        ids.iter().enumerate().map(|(i, &id)| (id, i)).collect();
    let mut edges = vec![Vec::new(); ids.len()];
    for (i, id) in ids.iter().enumerate() {
        for dep in module.nodes[id].dependencies() {
            if dep != *id {
                if let Some(&dep_idx) = id_to_idx.get(&dep) {
                    edges[i].push(dep_idx);
                }
            }
        }
    }
    // `tarjan_sccs` emits sink SCCs (callees) before source SCCs (callers).
    crate::hash::tarjan_sccs(ids.len(), &edges)
        .into_iter()
        .flat_map(|scc| scc.into_iter().map(|idx| ids[idx]))
        .collect()
}

/// One that only may not end doesn't touch the outside.
fn touches_outside(node: &Node) -> bool {
    let mut effects = node.effects.iter();
    effects.any(|e| *e != crate::ir::Effect::Diverge)
}

fn effectful_fns(module: &Module) -> Vec<NodeId> {
    let provable = |n: &Node| n.kind == NodeKind::Fn && touches_outside(n) && !n.has_holes();
    let found = module.nodes.iter().filter(|(_, n)| provable(n));
    found.map(|(&id, _)| id).collect()
}

/// Proves that in functions with effects nothing can fail but the outside. Callers of such a function
/// rely on its contract, so it has to be proven before them. The proofs, which `module.certs` gets,
/// assume that the host grants the effect. Returns how many hold, and a refusal for each other.
fn prove_effectful_fns(
    module: &mut Module,
    trusted_proven: &BTreeMap<NodeId, VerificationCert>,
) -> (usize, Vec<Diagnostic>) {
    let mut proven = 0;
    let mut refused = Vec::new();
    for id in callees_first(module, &effectful_fns(module)) {
        if let Some(cert) = trusted_proven.get(&id) {
            module.certs.insert(id, cert.clone());
            proven += 1;
            continue;
        }
        let node = &module.nodes[&id];
        let mut proof = try_prove_with_adt_cfg_scalarizer_ext(node, module, true);
        if proof == Proof::Unproven {
            proof = try_prove_by_measure_induction(node, module);
        }
        if proof == Proof::Proven && excludes_every_input(module, node) {
            proof = Proof::PreUnsat;
        }
        let (code, message) = match proof {
            Proof::Proven => {
                proven += 1;
                let cert = VerificationCert::Proven {
                    tier: 1,
                    solver: "native-effects".to_owned(),
                };
                module.certs.insert(id, cert);
                continue;
            }
            Proof::PreUnsat => (
                E_PRE_UNSAT,
                "no input satisfies the precondition, so there is nothing to prove",
            ),
            Proof::Unproven => (
                "E_TOTAL_UNPROVEN_EFFECT_FN",
                "strict total mode could not prove effectful function free of arithmetic/contract traps",
            ),
        };
        refused.push(
            Diagnostic::error(code, message)
                .node(id.to_hex())
                .alias_opt(module.primary_alias(&id)),
        );
    }
    (proven, refused)
}

/// The proof of each function that has one, with all tactics of the strict gate. Those of
/// `trusted_proven` are taken as they are. Unlike the gate this says something about a module with a
/// function that the gate refuses, too.
pub fn proofs(
    module: &mut Module,
    trusted_proven: &BTreeMap<NodeId, VerificationCert>,
) -> BTreeMap<NodeId, VerificationCert> {
    verify_module_with_trusted_certs(module, &VerifyOptions::strict_total(), trusted_proven);
    prove_effectful_fns(module, trusted_proven);
    let mut certs = std::mem::take(&mut module.certs);
    certs.retain(|_, cert| matches!(cert, VerificationCert::Proven { .. }));
    certs
}

/// Counts `trusted_proven` as checked in this run. A caller that read it from a file has to clear
/// `proofs_checked` afterwards.
pub fn verify_module_with_trusted_certs(
    module: &mut Module,
    opts: &VerifyOptions,
    trusted_proven: &BTreeMap<NodeId, VerificationCert>,
) -> Vec<NodeVerifyReport> {
    // A new run must establish all evidence itself, reusing only caller-supplied
    // content-addressed certificates whose transitive callees are also proven.
    module.total_proven = false;
    module.certs.clear();
    module.proofs_checked = true;
    let ids: Vec<NodeId> = module
        .nodes
        .iter()
        .filter_map(|(id, node)| {
            (node.kind == NodeKind::Fn && !touches_outside(node) && !node.has_holes())
                .then_some(*id)
        })
        .collect();

    let ordered_ids = callees_first(module, &ids);

    let mut reports = Vec::with_capacity(ordered_ids.len());
    for id in ordered_ids {
        let alias = module.primary_alias(&id).map(str::to_owned);
        if let Some(cert @ VerificationCert::Proven { .. }) = trusted_proven.get(&id) {
            let scc_set: BTreeSet<NodeId> = module.nodes[&id]
                .scc_members
                .iter()
                .copied()
                .chain(std::iter::once(id))
                .collect();
            let all_deps_proven = module.nodes[&id].dependencies().into_iter().all(|dep| {
                if scc_set.contains(&dep) {
                    matches!(
                        trusted_proven.get(&dep),
                        Some(VerificationCert::Proven { .. })
                    )
                } else {
                    matches!(
                        module.certs.get(&dep),
                        Some(VerificationCert::Proven { .. })
                    )
                }
            });
            if all_deps_proven {
                module.certs.insert(id, cert.clone());
                reports.push(NodeVerifyReport {
                    node_id: id.to_hex(),
                    alias,
                    certificate: cert.clone(),
                    smt2_available: None,
                });
                continue;
            }
        }
        let node = module.nodes[&id].clone();
        let smt2 = emit_smt2_for_node(module, &node);
        let cert = verify_single_fn(module, &node, smt2.as_deref(), opts);
        module.certs.insert(id, cert.clone());
        reports.push(NodeVerifyReport {
            node_id: id.to_hex(),
            alias,
            certificate: cert,
            smt2_available: Some(smt2.is_some()),
        });
    }
    reports.sort_by(|a, b| a.node_id.cmp(&b.node_id));
    reports
}

/// Budget of the search that double-checks a proof. It added 8% to the prover's CPU time
/// and caught a deliberately broken mask tactic in 182 of 200 single-function modules.
/// Few steps suffice: a counted loop over a sampled 10^18 bound would exhaust any budget.
const PROOF_CHECK_CASES: usize = 256;
const PROOF_CHECK_STEPS: usize = 500;

/// Runs the deductive tactics in order of cost. Returns the outcome and the tactic behind it.
fn deductive_proof(
    module: &Module,
    node: &Node,
    finite_domain: bool,
    opts: &VerifyOptions,
) -> (Proof, &'static str) {
    let enabled = |tactic: &str| opts.enabled_tactics.contains(tactic);
    let holds = |yes: bool| {
        if yes {
            Proof::Proven
        } else {
            Proof::Unproven
        }
    };
    type Tactic<'a> = (&'static str, bool, &'a dyn Fn() -> Proof);
    let tactics: [Tactic<'_>; 7] = [
        (
            "native-structural-induction",
            enabled("tactic.structural_induction"),
            &|| holds(try_prove_structural_combinator(node, module)),
        ),
        // Exhausting a finite domain is exact, so the tactics below don't run for one.
        ("native-dbm-zone", !finite_domain, &|| {
            try_prove_with_dbm(node)
        }),
        (
            "native-dbm-zone+tactic.tuple_scalarize",
            !finite_domain && enabled("tactic.tuple_scalarize"),
            &|| try_prove_with_tuple_scalarize_tactic(node, module, 0),
        ),
        (
            "native-dbm-zone+tactic.adt_scalarize",
            !finite_domain && enabled("tactic.adt_scalarize"),
            &|| try_prove_with_adt_cfg_scalarizer(node, module),
        ),
        (
            "native-total-ssa-composition",
            !finite_domain && enabled("tactic.adt_scalarize"),
            &|| holds(try_prove_by_total_ssa_composition(node, module)),
        ),
        (
            "native-dbm-zone+tactic.acyclic_select_join_coalescing",
            !finite_domain && enabled("tactic.acyclic_select_join_coalescing"),
            &|| try_prove_with_dbm_ext(node, true),
        ),
        (
            "native-measure-induction",
            !finite_domain && enabled("tactic.measure_induction"),
            &|| try_prove_by_measure_induction(node, module),
        ),
    ];
    for (solver, applies, prove) in tactics {
        if applies {
            let proof = prove();
            if proof != Proof::Unproven {
                return (proof, solver);
            }
        }
    }
    (Proof::Unproven, "")
}

/// The tactics and the VM are separate implementations. A concrete failure overrules a proof,
/// so a mistake in a tactic is less likely to certify a program that traps. This is a backstop:
/// sampling misses rare inputs, and only a sound tactic rules those out.
fn confirm_proof(
    module: &Module,
    node: &Node,
    param_bounds: &[Option<(i64, i64)>],
    opts: &VerifyOptions,
    solver: &str,
) -> VerificationCert {
    let check = VerifyOptions {
        max_cases: opts.max_cases.min(PROOF_CHECK_CASES),
        max_steps_per_case: opts.max_steps_per_case.min(PROOF_CHECK_STEPS),
        ..opts.clone()
    };
    match run_adversarial_search(module, node, param_bounds, &check) {
        AdversarialOutcome::Refuted(_, failure) => overruled_cert(failure, solver),
        AdversarialOutcome::PassedSample(0) | AdversarialOutcome::ExhaustedAll(0)
            if excludes_every_input(module, node) =>
        {
            unsatisfiable_pre_cert()
        }
        _ => VerificationCert::Proven {
            tier: 1,
            solver: solver.to_owned(),
        },
    }
}

/// The function fails for an input that was tried, so the proof that `solver` claims is false.
fn overruled_cert(failure: VerificationCert, solver: &str) -> VerificationCert {
    let VerificationCert::Refuted {
        failure_code,
        counterexample,
        diagnostic,
    } = failure
    else {
        return failure;
    };
    VerificationCert::Refuted {
        failure_code,
        counterexample,
        diagnostic: Box::new(diagnostic.detail("overruled_proof", solver)),
    }
}

/// Whether the precondition can be shown to admit no input, whatever the function does with one.
/// Only worth asking when no sample met it.
fn excludes_every_input(module: &Module, node: &Node) -> bool {
    if node.pre.is_none() {
        return false;
    }
    let nothing = Region {
        blocks: vec![crate::ir::Block {
            params: vec![],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![],
            term: Terminator::Ret(Operand::Unit),
        }],
    };
    let probe = Node {
        return_type: Type::Unit,
        effects: crate::ir::Effects::default(),
        dec: None,
        post: None,
        body: Some(nothing),
        scc_members: vec![],
        ..node.clone()
    };
    try_prove_with_dbm_ext(&probe, true) == Proof::PreUnsat
        || try_prove_with_tuple_scalarize_tactic(&probe, module, 0) == Proof::PreUnsat
        || try_prove_with_adt_cfg_scalarizer(&probe, module) == Proof::PreUnsat
}

/// A contract that admits no input is a mistake in the contract. Nothing was proven.
fn unsatisfiable_pre_cert() -> VerificationCert {
    VerificationCert::Refuted {
        failure_code: E_PRE_UNSAT.to_owned(),
        counterexample: vec![],
        diagnostic: Box::new(
            Diagnostic::error(
                E_PRE_UNSAT,
                "no input satisfies the precondition, so there is nothing to prove",
            )
            .detail("verification", "refuted"),
        ),
    }
}

pub fn verify_single_fn(
    module: &Module,
    node: &Node,
    smt2_query: Option<&str>,
    opts: &VerifyOptions,
) -> VerificationCert {
    // Extract initial parameter interval constraints implied by `pre` (if any)
    let param_bounds = extract_pre_intervals(node);

    // Check if Tier-1A exact finite-domain exhaustion applies (`<= 4,096` states, e.g. `factorial(0..=20)`),
    // otherwise check Tier-1B DBM Zone & Scalarizer provers before Tier-1C random fuzzing!
    let finite_domain = node
        .params
        .iter()
        .enumerate()
        .try_fold(1usize, |acc, (i, p)| {
            let dom = exact_domain_values(p, param_bounds[i])?;
            let next = acc.saturating_mul(dom.len());
            (next <= 4_096).then_some(next)
        })
        .is_some();

    // Step 1: Fast deductive proof checks (<1ms) BEFORE running 1,024-sample VM fuzzing.
    let (proof, solver) = deductive_proof(module, node, finite_domain, opts);
    match proof {
        Proof::PreUnsat => return unsatisfiable_pre_cert(),
        Proof::Proven => return confirm_proof(module, node, &param_bounds, opts, solver),
        Proof::Unproven => {}
    }

    // Step 2: Run Tier-1A exact finite-domain exhaustion / Tier-1C adversarial boundary + property fuzzer
    let mut failure = None;
    let tested_cases = match run_adversarial_search(module, node, &param_bounds, opts) {
        // The callers of this function decide what it gets, so an input that fails when it is tried
        // alone is no verdict about the program.
        AdversarialOutcome::Refuted(passed, cert) if module.is_generated(&node.id) => {
            failure = Some(cert);
            passed
        }
        AdversarialOutcome::Refuted(_, cert) => return cert,
        AdversarialOutcome::ExhaustedAll(0) if node.pre.is_some() => {
            return unsatisfiable_pre_cert();
        }
        AdversarialOutcome::PassedSample(0) if excludes_every_input(module, node) => {
            return unsatisfiable_pre_cert();
        }
        AdversarialOutcome::ExhaustedAll(n) => {
            return VerificationCert::Proven {
                tier: 1,
                solver: format!("native-exhaustive({n})"),
            };
        }
        AdversarialOutcome::PassedSample(n) => n,
    };

    // The tactics that a finite domain left out, now that running all of its inputs didn't decide
    if finite_domain {
        let (proof, solver) = deductive_proof(module, node, false, opts);
        match (proof, failure) {
            (Proof::Proven, Some(failure)) => return overruled_cert(failure, solver),
            (Proof::Proven, None) => {
                return VerificationCert::Proven {
                    tier: 1,
                    solver: solver.to_owned(),
                };
            }
            (Proof::PreUnsat, _) => return unsatisfiable_pre_cert(),
            (Proof::Unproven, _) => {}
        }
    }

    // Step 3: a solver that the caller names may know an input that the search missed
    let solver = opts.smt_solver.as_ref();
    let solver = solver.filter(|_| !module.is_generated(&node.id));
    if let (Some(solver_bin), Some(query)) = (solver, smt2_query) {
        if let Some(refuted) = solver_counterexample(module, node, solver_bin, query, opts) {
            return refuted;
        }
    }

    let solver_label = if opts.enabled_tactics.contains("tactic.tuple_bound_sampling") {
        "native-adversary+tactic.tuple_bound_sampling"
    } else {
        "native-adversary"
    };
    VerificationCert::BoundedPass {
        cases_tested: tested_cases as u32,
        unroll_depth: 1,
        solver: solver_label.to_owned(),
    }
}

// ============================================================================
// Tier 1B: Difference-Bound Matrix (DBM Zone Abstract Domain: `v_i - v_j <= c`)
// ============================================================================

const DBM_INF: i128 = i128::MAX / 8;
const MAX_DBM_PATHS: usize = 512;
const MAX_DBM_BLOCK_VISITS: usize = 4096;
/// Matrix entries that one attempt at induction may visit. It bounds the time without a clock, so
/// that the verdict is the same on every machine.
const INDUCTION_WORK: u64 = 10_000_000;
/// Blocks that a function may be unrolled into. Every branch copies what comes after it.
const LOWER_STEPS: usize = 2_048;
/// A second attempt at a recursive function that divides by a constant and whose first attempt ran
/// out. A search that halves an interval with `sadd`, `ssub` and `sdiv_or` needs it, because each
/// of them branches about four times. For other functions it cost minutes and proved nothing.
const LARGE_LOWER_STEPS: usize = 16_384;
const LARGE_INDUCTION_WORK: u64 = 1_000_000_000;

/// How much an attempt at a proof may do. Running out ends it as unproven.
#[derive(Debug)]
struct Budget {
    steps: usize,
    work: u64,
    left: Cell<u64>,
    ran_out: Cell<bool>,
}

impl Budget {
    fn new(steps: usize, work: u64) -> Rc<Self> {
        Rc::new(Self {
            steps,
            work,
            left: Cell::new(work),
            ran_out: Cell::new(false),
        })
    }

    fn normal() -> Rc<Self> {
        Self::new(LOWER_STEPS, INDUCTION_WORK)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum SymVar {
    Zero,
    Param(u32),
    Ret,
    BlockParam(u32, u32),
    Reg(u32),
}

impl SymVar {
    // ^i denotes a different variable in every block. A branch or parallel
    // transfer must never reuse the source block's fact for its destination.
    fn from_operand(op: &Operand, block: u32) -> Option<Self> {
        match op {
            Operand::Param(i) => Some(Self::Param(*i)),
            Operand::Ret => Some(Self::Ret),
            Operand::BlockParam(i) => Some(Self::BlockParam(block, *i)),
            Operand::Reg(r) => Some(Self::Reg(*r)),
            _ => None,
        }
    }
}

#[derive(Clone, Debug)]
struct Dbm {
    vars: Vec<SymVar>,
    index: BTreeMap<SymVar, usize>,
    /// `m[i][j]` stores upper bound on `vars[i] - vars[j] <= m[i][j]`.
    m: Vec<Vec<i128>>,
    bool_facts: BTreeMap<SymVar, bool>,
    non_zero: BTreeSet<SymVar>,
    unsat: bool,
    /// Set only by induction: relate exact sums to their operands and to each other, and count
    /// down this shared budget, so that a hopeless attempt ends.
    work: Option<Rc<Budget>>,
    sums: Vec<ExactSum>,
}

/// `x = a + b`, or `x = a - b`, computed without overflow. Operands are `(variable, offset)`.
#[derive(Clone, Copy, Debug)]
struct ExactSum {
    x: usize,
    a: (usize, i128),
    b: (usize, i128),
    minus: bool,
}

impl Dbm {
    fn new() -> Self {
        let mut index = BTreeMap::new();
        index.insert(SymVar::Zero, 0);
        Self {
            vars: vec![SymVar::Zero],
            index,
            m: vec![vec![0]],
            bool_facts: BTreeMap::new(),
            non_zero: BTreeSet::new(),
            unsat: false,
            work: None,
            sums: Vec::new(),
        }
    }

    fn var(&mut self, sv: SymVar) -> usize {
        if let Some(&idx) = self.index.get(&sv) {
            return idx;
        }
        let idx = self.vars.len();
        self.vars.push(sv);
        self.index.insert(sv, idx);
        for row in &mut self.m {
            row.push(DBM_INF);
        }
        let mut new_row = vec![DBM_INF; idx + 1];
        new_row[idx] = 0;
        self.m.push(new_row);
        // Bound every i64 variable inside `[i64::MIN, i64::MAX]` relative to `Zero` (index 0):
        // sv - 0 <= i64::MAX  and  0 - sv <= -i64::MIN
        self.m[idx][0] = i128::from(i64::MAX);
        self.m[0][idx] = -i128::from(i64::MIN);
        idx
    }

    fn operand_var(&mut self, op: &Operand, cur_block: u32) -> Option<(usize, i128)> {
        // Returns `(var_idx, offset)` representing `vars[var_idx] + offset`
        match op {
            Operand::I64(c) => Some((0, i128::from(*c))),
            _ => Some((self.var(SymVar::from_operand(op, cur_block)?), 0)),
        }
    }

    /// Adds constraint `(v_i + off_i) - (v_j + off_j) <= bound`, i.e., `v_i - v_j <= bound - off_i + off_j`.
    fn constrain_diff(&mut self, i: usize, off_i: i128, j: usize, off_j: i128, bound: i128) {
        if self.unsat {
            return;
        }
        let rhs = bound - off_i + off_j;
        if rhs < self.m[i][j] {
            self.m[i][j] = rhs;
            self.close_edge(i, j);
        }
    }

    /// Counts one pass over the matrix. Returns false once the budget is used up.
    fn spend(&self) -> bool {
        let Some(work) = &self.work else {
            return true;
        };
        let cost = self.vars.len() * self.vars.len();
        work.left.set(work.left.get().saturating_sub(cost as u64));
        if work.left.get() == 0 {
            work.ran_out.set(true);
        }
        work.left.get() > 0
    }

    /// Incremental shortest-path closure after tightening edge `(u, v)`.
    fn close_edge(&mut self, u: usize, v: usize) {
        let n = self.vars.len();
        self.spend();
        let uv = self.m[u][v];
        for i in 0..n {
            let iu = self.m[i][u];
            if iu >= DBM_INF {
                continue;
            }
            for j in 0..n {
                let vj = self.m[v][j];
                if vj >= DBM_INF {
                    continue;
                }
                let cand = iu + uv + vj;
                if cand < self.m[i][j] {
                    self.m[i][j] = cand;
                }
            }
        }
        for k in 0..n {
            if self.m[k][k] < 0 {
                self.unsat = true;
                return;
            }
        }
    }

    /// A zone holds only bounds on `v - w`, so `n - i` and `n - (i + 1)` look unrelated.
    /// For exact sums, `(a - b) - (c - d) = (a - c) + (d - b)`, and both terms have a bound.
    /// The caller must know that `x` didn't wrap.
    fn relate_exact_sum(&mut self, x: usize, a: &Operand, b: &Operand, minus: bool, block: u32) {
        if self.work.is_none() || self.unsat {
            return;
        }
        let (Some(a), Some(b)) = (self.operand_var(a, block), self.operand_var(b, block)) else {
            return;
        };
        let sum = ExactSum { x, a, b, minus };
        let (x, zero) = ((x, 0), (0, 0));
        let gap = |p, q| self.gap(p, q);
        let add = |p: Option<i128>, q: Option<i128>| Some(p? + q?);
        let mut facts = Vec::new();
        if minus {
            facts.push((x, a, gap(zero, b)));
            facts.push((a, x, gap(b, zero)));
        } else {
            for (one, other) in [(a, b), (b, a)] {
                facts.push((x, one, gap(other, zero)));
                facts.push((one, x, gap(zero, other)));
            }
        }
        for old in self.sums.iter().filter(|old| old.minus == minus) {
            let y = (old.x, 0);
            if minus {
                facts.push((x, y, add(gap(a, old.a), gap(old.b, b))));
                facts.push((y, x, add(gap(old.a, a), gap(b, old.b))));
                // The same equation, solved for `x - d`.
                facts.push((x, old.b, add(gap(a, old.a), gap(y, b))));
                facts.push((old.b, x, add(gap(old.a, a), gap(b, y))));
            } else {
                for (c, d) in [(old.a, old.b), (old.b, old.a)] {
                    facts.push((x, y, add(gap(a, c), gap(b, d))));
                    facts.push((y, x, add(gap(c, a), gap(d, b))));
                }
            }
        }
        // `x = a + b` and `y = c - d` give `x - c = (a - d) + (b - y)`. So `d + q` is at most `c`
        // if `q` is at most `c - d`: a midpoint stays between the two ends.
        for old in self.sums.iter().filter(|old| old.minus && !minus) {
            let y = (old.x, 0);
            for (one, other) in [(a, b), (b, a)] {
                facts.push((x, old.a, add(gap(one, old.b), gap(other, y))));
                facts.push((old.a, x, add(gap(old.b, one), gap(y, other))));
            }
        }
        for (p, q, bound) in facts {
            if let Some(bound) = bound {
                self.constrain_diff(p.0, p.1, q.0, q.1, bound);
            }
        }
        self.sums.push(sum);
    }

    /// Facts about `x = a / b`, rounded toward zero. Only for a divisor of at least 1.
    /// The caller must know that the division doesn't trap.
    fn relate_quotient(&mut self, x: usize, a: &Operand, b: &Operand, block: u32) {
        let (Some((la, ha)), Some((lb, hb))) = (self.bounds(a, block), self.bounds(b, block))
        else {
            return;
        };
        let Some((a, off)) = self.operand_var(a, block) else {
            return;
        };
        if self.unsat || lb < 1 {
            return;
        }
        // The quotient never shrinks when `a` grows, and a larger divisor moves it toward zero.
        self.constrain_diff(x, 0, 0, 0, (ha / lb).max(ha / hb));
        self.constrain_diff(0, 0, x, 0, -(la / lb).min(la / hb));
        // For `a >= 0`, the distance `a - a / b` never shrinks when `a` or `b` grows, so it is
        // smallest at the lower bounds. For `a <= 0` the same holds for `-a`.
        if la >= 0 {
            self.constrain_diff(x, 0, a, off, la / lb - la);
        }
        if ha <= 0 {
            self.constrain_diff(a, off, x, 0, ha - ha / lb);
        }
    }

    /// The largest possible `p - q`.
    fn gap(&self, p: (usize, i128), q: (usize, i128)) -> Option<i128> {
        let bound = self.m[p.0][q.0];
        (bound < DBM_INF).then(|| bound + p.1 - q.1)
    }

    /// Bounds on the mathematical value of `a + b` or `a - b`, before any wrapping.
    /// With relational facts, a guard such as `a <= MAX - b` also shows that `a + b` fits.
    fn sum_range(
        &mut self,
        a: &Operand,
        b: &Operand,
        minus: bool,
        block: u32,
    ) -> Option<(i128, i128)> {
        let (la, ha) = self.bounds(a, block)?;
        let (lb, hb) = self.bounds(b, block)?;
        let (mut lo, mut hi) = if minus {
            (la - hb, ha - lb)
        } else {
            (la + lb, ha + hb)
        };
        if self.work.is_none() {
            return Some((lo, hi));
        }
        let (a, b) = (self.operand_var(a, block)?, self.operand_var(b, block)?);
        // `p - q + c` equals the sum. A difference is that already.
        let mut equal = |p, q, c: i128| {
            hi = hi.min(self.gap(p, q).map_or(hi, |d| d + c));
            lo = lo.max(self.gap(q, p).map_or(lo, |d| c - d));
        };
        if minus {
            equal(a, b, 0);
        }
        for old in &self.sums {
            let x = (old.x, 0);
            // `x = c - b`, so `a + b = a - x + c`. `x = c + b`, so `a - b = a - x + c`.
            let pairs = if minus {
                vec![(a, b)]
            } else {
                vec![(a, b), (b, a)]
            };
            for (one, other) in pairs {
                if old.minus != minus && old.a.0 == 0 && old.b == other {
                    equal(one, x, old.a.1);
                }
                if minus && !old.minus && old.b.0 == 0 && old.a == other {
                    equal(one, x, old.b.1);
                }
            }
        }
        // `y = c - d` gives `a + b = c + (a - d) + (b - y)`. So a midpoint is at most the upper
        // end of its interval, and it fits however large the two ends are.
        let bound = |p, q, r, s, t, u| Some(self.gap(p, q)? + self.gap(r, s)? + self.gap(t, u)?);
        for old in self.sums.iter().filter(|old| old.minus && !minus) {
            let (y, zero) = ((old.x, 0), (0, 0));
            for (one, other) in [(a, b), (b, a)] {
                hi = hi.min(bound(old.a, zero, one, old.b, other, y).unwrap_or(hi));
                lo = lo.max(bound(zero, old.a, old.b, one, y, other).map_or(lo, |d| -d));
            }
        }
        Some((lo, hi))
    }

    /// Returns `(lo, hi)` bounds of `op` in `i128` (`lo <= op <= hi`).
    fn bounds(&mut self, op: &Operand, cur_block: u32) -> Option<(i128, i128)> {
        let (v, off) = self.operand_var(op, cur_block)?;
        let hi = self.m[v][0] + off;
        let lo = -self.m[0][v] + off;
        Some((lo, hi))
    }

    /// Checks if `a - b <= max_diff` holds in every state of this DBM.
    fn proves_le_diff(&mut self, a: &Operand, b: &Operand, max_diff: i128, cur_block: u32) -> bool {
        if self.unsat {
            return true;
        }
        let Some((va, oa)) = self.operand_var(a, cur_block) else {
            return false;
        };
        let Some((vb, ob)) = self.operand_var(b, cur_block) else {
            return false;
        };
        // (va + oa) - (vb + ob) <= m[va][vb] + oa - ob
        self.m[va][vb] < DBM_INF && (self.m[va][vb] + oa - ob) <= max_diff
    }

    fn proves_non_zero(&mut self, op: &Operand, cur_block: u32) -> bool {
        if let Some((lo, hi)) = self.bounds(op, cur_block) {
            if lo > 0 || hi < 0 {
                return true;
            }
        }
        if let Some((v, 0)) = self.operand_var(op, cur_block) {
            if self.non_zero.contains(&self.vars[v]) {
                return true;
            }
        }
        false
    }

    /// Moves a bound that rests on zero past it for every variable known to be non-zero.
    /// Afterwards `unsat` is exact for these facts: assigning each variable its upper
    /// bound meets every difference constraint, and no non-zero variable gets zero.
    fn exclude_zeros(&mut self) {
        let vars: Vec<usize> = self
            .non_zero
            .iter()
            .filter_map(|sv| self.index.get(sv).copied())
            .collect();
        let mut changed = true;
        while changed && !self.unsat {
            changed = false;
            for &v in &vars {
                if self.m[v][0] == 0 {
                    self.constrain_diff(v, 0, 0, 0, -1);
                    changed = true;
                }
                if self.m[0][v] == 0 && !self.unsat {
                    self.constrain_diff(0, 0, v, 0, -1);
                    changed = true;
                }
            }
        }
    }

    /// Sound Zone Lattice Least-Upper-Bound (`self ⊔ other`):
    /// Over-approximates `γ(self) ∪ γ(other)` via pointwise `max` over closed difference bounds,
    /// intersecting boolean and non-zero facts so no trap or postcondition violation can ever hide.
    fn join(&self, other: &Self) -> Self {
        if self.unsat {
            return other.clone();
        }
        if other.unsat {
            return self.clone();
        }
        let mut vars = self.vars.clone();
        let mut index = self.index.clone();
        for &sv in &other.vars {
            index.entry(sv).or_insert_with(|| {
                let idx = vars.len();
                vars.push(sv);
                idx
            });
        }
        let bound_in = |dbm: &Self, u: SymVar, v: SymVar| -> i128 {
            if u == v {
                0
            } else if let (Some(&iu), Some(&iv)) = (dbm.index.get(&u), dbm.index.get(&v)) {
                dbm.m[iu][iv]
            } else if v == SymVar::Zero {
                i128::from(i64::MAX)
            } else if u == SymVar::Zero {
                -i128::from(i64::MIN)
            } else {
                DBM_INF
            }
        };
        let n = vars.len();
        let mut m = vec![vec![DBM_INF; n]; n];
        for i in 0..n {
            for j in 0..n {
                m[i][j] = bound_in(self, vars[i], vars[j])
                    .max(bound_in(other, vars[i], vars[j]))
                    .min(DBM_INF);
            }
        }
        // Maintain closure through `Zero` when a variable was allocated in only one branch.
        let row0 = m[0].clone();
        for (i, row_i) in m.iter_mut().enumerate().skip(1) {
            let i0 = row_i[0];
            if i0 < DBM_INF {
                for (j, mij) in row_i.iter_mut().enumerate() {
                    if i != j && row0[j] < DBM_INF {
                        let via_zero = i0 + row0[j];
                        if via_zero < *mij {
                            *mij = via_zero;
                        }
                    }
                }
            }
        }
        let mut bool_facts = BTreeMap::new();
        for (&k, &v) in &self.bool_facts {
            if other.bool_facts.get(&k) == Some(&v) {
                bool_facts.insert(k, v);
            }
        }
        let mut non_zero = BTreeSet::new();
        for &sv in &self.non_zero {
            if other.non_zero.contains(&sv) {
                non_zero.insert(sv);
            }
        }
        for (idx, &sv) in vars.iter().enumerate().skip(1) {
            if -m[0][idx] > 0 || m[idx][0] < 0 {
                non_zero.insert(sv);
            }
        }
        Self {
            vars,
            index,
            m,
            bool_facts,
            non_zero,
            unsat: false,
            work: self.work.clone(),
            sums: Vec::new(), // They name variables by the old positions.
        }
    }
}

/// The VM evaluates the function's decreasing measure on entry and every block's
/// invariant before its terminator. The symbolic backends don't model these
/// obligations. Only an exhaustive VM proof may cover them for now.
fn has_unmodeled_checks(node: &Node) -> bool {
    node.dec.is_some()
        || node
            .regions()
            .into_iter()
            .any(|(_, r)| r.blocks.iter().any(|b| b.inv.is_some()))
}

/// True if nothing in this run has shown that the function keeps its own postcondition. Putting its
/// body in the place of a call doesn't show it either.
fn may_break_own_post(module: &Module, callee: &Node) -> bool {
    callee.post.is_some()
        && !matches!(
            module.certs.get(&callee.id),
            Some(VerificationCert::Proven { .. })
        )
}

fn region_branch_splits(region: &Region) -> usize {
    let mut splits = 0usize;
    for b in &region.blocks {
        for inst in &b.insts {
            if matches!(inst.op, InstOp::Sel(_, _, _)) {
                splits += 1;
            }
        }
        if matches!(b.term, Terminator::Br { .. }) {
            splits += 1;
        }
    }
    splits
}

/// What stays of the state at the end of a path. A region can have thousands of paths, and every state holds a matrix of all its values.
#[derive(Clone, Copy)]
enum Keep<'a> {
    Everything,
    Nothing,
    /// what it says about the result and these parameters
    Contract(&'a [u32]),
}

impl Keep<'_> {
    fn push(self, exits: &mut Vec<(Dbm, Operand, u32)>, mut st: Dbm, result: &Operand, block: u32) {
        match self {
            Keep::Everything => exits.push((st, result.clone(), block)),
            Keep::Nothing => {}
            Keep::Contract(params) => {
                let kept = project_to_params_and_ret(&mut st, params, result, block);
                exits.push((kept, Operand::Ret, 0));
            }
        }
    }
}

fn exec_dbm_region(
    region: &Region,
    initial_states: Vec<Dbm>,
    precise_arith: bool,
    keep: Keep,
) -> Option<Vec<(Dbm, Operand, u32)>> {
    // Joining paths forgets which index check led to an element, so induction tries exact paths first.
    let work = initial_states.first().and_then(|st| st.work.clone());
    let exact_first = work.is_some();
    let refill = || {
        if let Some(work) = &work {
            work.left.set(work.work);
        }
    };
    refill();
    if precise_arith && !exact_first && region_branch_splits(region) >= 9 {
        return sym_exec_region_coalesced(region, initial_states, keep);
    }
    match sym_exec_region(region, initial_states.clone(), precise_arith, keep) {
        Some(out) => Some(out),
        None if precise_arith => {
            refill();
            sym_exec_region_coalesced(region, initial_states, keep)
        }
        None => None,
    }
}

/// Result of a deductive tactic. A precondition that excludes every input makes any
/// body and postcondition hold, so it is reported as such and never as a proof.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Proof {
    Proven,
    PreUnsat,
    Unproven,
}

/// Attempts to prove a non-recursive, loop-free, pure function `node` across ALL `2^64` inputs
/// using path-sensitive DBM Zone abstract interpretation.
fn try_prove_with_dbm(node: &Node) -> Proof {
    try_prove_with_dbm_ext(node, false)
}

fn try_prove_with_dbm_ext(node: &Node, precise_arith: bool) -> Proof {
    try_prove_with_zones(node, precise_arith, None)
}

fn try_prove_with_zones(node: &Node, precise_arith: bool, relational: Option<Rc<Budget>>) -> Proof {
    // Only acyclic self-contained pure functions without external calls or loops
    if node.is_recursive() || has_unmodeled_checks(node) {
        return Proof::Unproven;
    }
    for (i, p) in node.params.iter().enumerate() {
        if !matches!(p, Type::I64 | Type::Bool | Type::Unit) {
            let _ = i;
            return Proof::Unproven;
        }
    }
    if !matches!(node.return_type, Type::I64 | Type::Bool | Type::Unit) {
        return Proof::Unproven;
    }
    for (_, r) in node.regions() {
        if r.has_back_edge() || r.has_holes() {
            return Proof::Unproven;
        }
        for b in &r.blocks {
            for inst in &b.insts {
                if matches!(inst.op, InstOp::Call(_, _)) {
                    return Proof::Unproven;
                }
            }
        }
    }

    // 1. Symbolically execute `pre` (or start with unconstrained DBM) to collect feasible entry DBMs
    let mut pre_states = vec![Dbm::new()];
    pre_states[0].work = relational;
    for (i, p) in node.params.iter().enumerate() {
        if *p == Type::I64 {
            pre_states[0].var(SymVar::Param(i as u32));
        }
    }

    if let Some(pre) = &node.pre {
        let Some(outcomes) = exec_dbm_region(pre, pre_states, precise_arith, Keep::Everything)
        else {
            return Proof::Unproven;
        };
        pre_states = outcomes
            .into_iter()
            .filter_map(|(mut st, ret_op, b_idx)| {
                apply_cond(&mut st, &ret_op, true, pre, b_idx);
                st.exclude_zeros();
                (!st.unsat).then_some(st)
            })
            .collect();
    }

    if pre_states.is_empty() {
        return Proof::PreUnsat;
    }

    // 2. Symbolically execute `body` from every admissible `pre` DBM state, checking VC-Trap!
    let Some(body) = &node.body else {
        return Proof::Unproven;
    };
    // The body starts without facts about the registers of `pre`, and without the parameters that nothing reads from here on. A function that was made
    // flat has hundreds of those.
    let read = read_params([Some(body), node.post.as_ref()]);
    let clean_entry_states: Vec<Dbm> = pre_states
        .iter()
        .map(|st| project_to_params(st, &read))
        .collect();

    let keep = match node.post {
        Some(_) => Keep::Contract(&read),
        None => Keep::Nothing,
    };
    let Some(body_outcomes) = exec_dbm_region(body, clean_entry_states, precise_arith, keep) else {
        return Proof::Unproven;
    };

    // 3. For every feasible `body` return state, verify `post` holds!
    let Some(post) = &node.post else {
        return Proof::Proven;
    };

    for (post_entry, _, _) in body_outcomes {
        if post_entry.unsat {
            continue;
        }
        let Some(post_outcomes) =
            exec_dbm_region(post, vec![post_entry], precise_arith, Keep::Everything)
        else {
            return Proof::Unproven;
        };
        for (mut pst, post_ret_op, post_b) in post_outcomes {
            if pst.unsat {
                continue;
            }
            if !proves_bool_true(&mut pst, &post_ret_op, post, post_b) {
                return Proof::Unproven;
            }
        }
    }

    Proof::Proven
}

/// The parameters that these regions read, in order.
fn read_params(regions: [Option<&Region>; 2]) -> Vec<u32> {
    let blocks = regions.into_iter().flatten().flat_map(|r| &r.blocks);
    let operands = blocks.flat_map(|b| {
        let insts = b.insts.iter().flat_map(|inst| inst.op.operands());
        insts.chain(b.term.operands())
    });
    let read: BTreeSet<u32> = operands
        .filter_map(|op| match op {
            Operand::Param(i) => Some(*i),
            _ => None,
        })
        .collect();
    read.into_iter().collect()
}

/// What a state says about these parameters, as a state of its own.
fn project_to_params(st: &Dbm, params: &[u32]) -> Dbm {
    let mut out = Dbm::new();
    out.work.clone_from(&st.work);
    for i in params {
        out.var(SymVar::Param(*i));
    }
    for i in params {
        let param = SymVar::Param(*i);
        if let Some(known) = st.bool_facts.get(&param) {
            out.bool_facts.insert(param, *known);
        }
        let Some(&si) = st.index.get(&param) else {
            continue;
        };
        let oi = out.var(param);
        out.constrain_diff(oi, 0, 0, 0, st.m[si][0]);
        out.constrain_diff(0, 0, oi, 0, st.m[0][si]);
        if st.non_zero.contains(&param) {
            out.non_zero.insert(param);
        }
        for j in params {
            if let Some(&sj) = st.index.get(&SymVar::Param(*j)) {
                let oj = out.var(SymVar::Param(*j));
                if st.m[si][sj] < DBM_INF {
                    out.constrain_diff(oi, 0, oj, 0, st.m[si][sj]);
                }
            }
        }
    }
    out
}

fn project_to_params_and_ret(
    st: &mut Dbm,
    params: &[u32],
    ret_op: &Operand,
    ret_block: u32,
) -> Dbm {
    // Bind `SymVar::Ret == ret_op` inside `st`, then keep zero, the parameters and the result.
    if let Some((rv, roff)) = st.operand_var(ret_op, ret_block) {
        let ret_idx = st.var(SymVar::Ret);
        st.constrain_diff(ret_idx, 0, rv, roff, 0);
        st.constrain_diff(rv, roff, ret_idx, 0, 0);
    }
    let mut out = project_to_params(st, params);
    if let Some(&sr) = st.index.get(&SymVar::Ret) {
        let or_idx = out.var(SymVar::Ret);
        out.constrain_diff(or_idx, 0, 0, 0, st.m[sr][0]);
        out.constrain_diff(0, 0, or_idx, 0, st.m[0][sr]);
        for i in params {
            if let Some(&si) = st.index.get(&SymVar::Param(*i)) {
                let oi = out.var(SymVar::Param(*i));
                if st.m[sr][si] < DBM_INF {
                    out.constrain_diff(or_idx, 0, oi, 0, st.m[sr][si]);
                }
                if st.m[si][sr] < DBM_INF {
                    out.constrain_diff(oi, 0, or_idx, 0, st.m[si][sr]);
                }
            }
        }
    }
    if let Some(b) = eval_known_bool(st, ret_op, ret_block) {
        out.bool_facts.insert(SymVar::Ret, b);
    }
    out
}

fn eval_known_bool(st: &Dbm, op: &Operand, block: u32) -> Option<bool> {
    match op {
        Operand::Bool(b) => Some(*b),
        other => st
            .bool_facts
            .get(&SymVar::from_operand(other, block)?)
            .copied(),
    }
}

fn find_reg_def(region: &Region, r: u32) -> Option<(u32, &InstOp)> {
    for (b_idx, b) in region.blocks.iter().enumerate() {
        for inst in &b.insts {
            if inst.dst == r {
                return Some((b_idx as u32, &inst.op));
            }
        }
    }
    None
}

fn is_zero_under_low_mask(
    op: &Operand,
    mask: i64,
    width: u32,
    region: &Region,
    depth: usize,
) -> bool {
    if depth > 16 {
        return false;
    }
    match op {
        Operand::I64(c) => (*c & mask) == 0,
        Operand::Reg(r) => {
            let Some((_, def)) = find_reg_def(region, *r) else {
                return false;
            };
            match def {
                InstOp::Copy(x) => is_zero_under_low_mask(x, mask, width, region, depth + 1),
                InstOp::UShr(x, Operand::I64(k)) if ((*k as u32) & 63) == 0 => {
                    is_zero_under_low_mask(x, mask, width, region, depth + 1)
                }
                InstOp::Shl(_, Operand::I64(k)) => ((*k as u32) & 63) >= width,
                InstOp::BitAnd(_, Operand::I64(m)) => (*m & mask) == 0,
                InstOp::BitOr(a, b) => {
                    is_zero_under_low_mask(a, mask, width, region, depth + 1)
                        && is_zero_under_low_mask(b, mask, width, region, depth + 1)
                }
                _ => false,
            }
        }
        _ => false,
    }
}

/// Sound 64-bit algebraic reduction for `op & mask` where `mask = (1 << width) - 1` (`1 <= width <= 62`).
/// Strips identity masks `(x & m)` with `(m & mask) == mask` and disjoint high bitfields `(x | (y << k))`
/// with `k >= width` so `(bits (putbits w0 16 8 act) 0 16)` recovers `w0 & 0xffff` without losing bounds.
/// Returns the reduced operand with the block that owns it: `^i` names a different
/// variable in every block, so the caller must not read it in the block of the mask.
fn reduce_under_low_mask(
    op: &Operand,
    block: u32,
    mask: i64,
    width: u32,
    region: &Region,
    depth: usize,
) -> (Operand, u32) {
    let unreduced = || (op.clone(), block);
    if depth > 24 {
        return unreduced();
    }
    let Operand::Reg(r) = op else {
        return unreduced();
    };
    let Some((def_b, def)) = find_reg_def(region, *r) else {
        return unreduced();
    };
    match def {
        InstOp::Copy(x) => reduce_under_low_mask(x, def_b, mask, width, region, depth + 1),
        InstOp::UShr(x, Operand::I64(k)) if ((*k as u32) & 63) == 0 => {
            reduce_under_low_mask(x, def_b, mask, width, region, depth + 1)
        }
        InstOp::BitAnd(x, Operand::I64(m)) if (*m & mask) == mask => {
            reduce_under_low_mask(x, def_b, mask, width, region, depth + 1)
        }
        InstOp::BitAnd(Operand::I64(m), x) if (*m & mask) == mask => {
            reduce_under_low_mask(x, def_b, mask, width, region, depth + 1)
        }
        InstOp::BitOr(x, y) => {
            if is_zero_under_low_mask(y, mask, width, region, 0) {
                reduce_under_low_mask(x, def_b, mask, width, region, depth + 1)
            } else if is_zero_under_low_mask(x, mask, width, region, 0) {
                reduce_under_low_mask(y, def_b, mask, width, region, depth + 1)
            } else {
                unreduced()
            }
        }
        _ => unreduced(),
    }
}

fn apply_precise_bitand(
    st: &mut Dbm,
    dst_var: usize,
    a: &Operand,
    b: &Operand,
    region: &Region,
    b_u32: u32,
) {
    let pair = match (a, b) {
        (x, Operand::I64(m)) => Some((x, *m)),
        (Operand::I64(m), x) => Some((x, *m)),
        _ => None,
    };
    let Some((src, m)) = pair else {
        return;
    };
    if m >= 0 {
        let um = m as u64;
        let is_low_mask = um > 0 && um < (u64::MAX >> 1) && (um + 1).is_power_of_two();
        if is_low_mask {
            let width = um.count_ones();
            let (base, base_b) = reduce_under_low_mask(src, b_u32, m, width, region, 0);
            if let Some((lo, hi)) = st.bounds(&base, base_b) {
                if lo >= 0 && hi <= i128::from(m) {
                    bind_equiv(st, dst_var, &base, base_b);
                    return;
                }
            }
        }
        st.constrain_diff(0, 0, dst_var, 0, 0);
        st.constrain_diff(dst_var, 0, 0, 0, i128::from(m));
    } else {
        // Negative mask clearing an upper bitfield (e.g. `putbits` `word & !(field_mask << off)`):
        // if the low `k` bits of `m` are all 1s and `0 <= src < (1 << k)`, `src & m == src`!
        let low_ones = (!(m as u64)).trailing_zeros();
        if (1..63).contains(&low_ones) {
            if let Some((lo, hi)) = st.bounds(src, b_u32) {
                if lo >= 0 && hi < (1i128 << low_ones) {
                    bind_equiv(st, dst_var, src, b_u32);
                }
            }
        }
    }
}

fn apply_cond(st: &mut Dbm, cond: &Operand, holds: bool, region: &Region, cur_block: u32) {
    if st.unsat {
        return;
    }
    if let Operand::Bool(b) = cond {
        if *b != holds {
            st.unsat = true;
        }
        return;
    }
    let Some(key) = SymVar::from_operand(cond, cur_block) else {
        return;
    };
    if let Some(existing) = st.bool_facts.get(&key).copied() {
        if existing != holds {
            st.unsat = true;
            return;
        }
    }
    st.bool_facts.insert(key, holds);

    let Operand::Reg(r) = cond else {
        return;
    };
    let Some((def_b, op)) = find_reg_def(region, *r) else {
        return;
    };
    match (op, holds) {
        (InstOp::Not(a), h) => apply_cond(st, a, !h, region, def_b),
        (InstOp::And(a, b), true) => {
            apply_cond(st, a, true, region, def_b);
            apply_cond(st, b, true, region, def_b);
        }
        (InstOp::Or(a, b), false) => {
            apply_cond(st, a, false, region, def_b);
            apply_cond(st, b, false, region, def_b);
        }
        // One of them is false. If it can't be one, it is the other.
        (InstOp::And(a, b), false) if st.work.is_some() => {
            if proves_bool_true(st, a, region, def_b) {
                apply_cond(st, b, false, region, def_b);
            } else if proves_bool_true(st, b, region, def_b) {
                apply_cond(st, a, false, region, def_b);
            }
        }
        // a < b  <=>  a - b <= -1
        (InstOp::Lt(a, b), true)
        | (InstOp::Gt(b, a), true)
        | (InstOp::Ge(a, b), false)
        | (InstOp::Le(b, a), false) => {
            if let (Some((va, oa)), Some((vb, ob))) =
                (st.operand_var(a, def_b), st.operand_var(b, def_b))
            {
                st.constrain_diff(va, oa, vb, ob, -1);
            }
        }
        // a <= b  <=>  a - b <= 0
        (InstOp::Le(a, b), true)
        | (InstOp::Ge(b, a), true)
        | (InstOp::Gt(a, b), false)
        | (InstOp::Lt(b, a), false) => {
            if let (Some((va, oa)), Some((vb, ob))) =
                (st.operand_var(a, def_b), st.operand_var(b, def_b))
            {
                st.constrain_diff(va, oa, vb, ob, 0);
            }
        }
        (InstOp::Eq(a, b), true) | (InstOp::Ne(a, b), false) => {
            if let (Some((va, oa)), Some((vb, ob))) =
                (st.operand_var(a, def_b), st.operand_var(b, def_b))
            {
                st.constrain_diff(va, oa, vb, ob, 0);
                st.constrain_diff(vb, ob, va, oa, 0);
            }
        }
        (InstOp::Ne(a, Operand::I64(0)), true)
        | (InstOp::Ne(Operand::I64(0), a), true)
        | (InstOp::Eq(a, Operand::I64(0)), false)
        | (InstOp::Eq(Operand::I64(0), a), false) => {
            if let Some((va, 0)) = st.operand_var(a, def_b) {
                let sv = st.vars[va];
                st.non_zero.insert(sv);
            }
        }
        _ => {}
    }
}

fn proves_bool_true(st: &mut Dbm, cond: &Operand, region: &Region, cur_block: u32) -> bool {
    if st.unsat {
        return true;
    }
    if let Some(true) = eval_known_bool(st, cond, cur_block) {
        return true;
    }
    // Refutation check: clone `st`, assert `cond == false`; if `unsat`, then `cond == true` is proven!
    let mut negated = st.clone();
    apply_cond(&mut negated, cond, false, region, cur_block);
    if negated.unsat {
        return true;
    }
    let Operand::Reg(r) = cond else {
        return false;
    };
    let Some((def_b, op)) = find_reg_def(region, *r) else {
        return false;
    };
    match op {
        InstOp::And(a, b) => {
            proves_bool_true(st, a, region, def_b) && proves_bool_true(st, b, region, def_b)
        }
        InstOp::Or(a, b) => {
            proves_bool_true(st, a, region, def_b) || proves_bool_true(st, b, region, def_b)
        }
        InstOp::Not(a) => {
            let mut pos = st.clone();
            apply_cond(&mut pos, a, true, region, def_b);
            pos.unsat
        }
        InstOp::Lt(a, b) => st.proves_le_diff(a, b, -1, def_b),
        InstOp::Le(a, b) => st.proves_le_diff(a, b, 0, def_b),
        InstOp::Gt(a, b) => st.proves_le_diff(b, a, -1, def_b),
        InstOp::Ge(a, b) => st.proves_le_diff(b, a, 0, def_b),
        InstOp::Eq(a, b) => st.proves_le_diff(a, b, 0, def_b) && st.proves_le_diff(b, a, 0, def_b),
        _ => false,
    }
}

/// Symbolically executes an acyclic `Region`, splitting paths at `br` and `sel` (bounded by `MAX_DBM_PATHS`).
/// Every reachable instruction must be trap-free, including while computing
/// preconditions. A false precondition excludes an input, a trap does not.
fn sym_exec_region(
    region: &Region,
    initial_states: Vec<Dbm>,
    precise_arith: bool,
    keep: Keep,
) -> Option<Vec<(Dbm, Operand, u32)>> {
    let mut worklist: Vec<(usize, Dbm)> = initial_states.into_iter().map(|s| (0usize, s)).collect();
    let mut finished = Vec::new();
    let mut total_paths = 0usize;

    while let Some((b_idx, state)) = worklist.pop() {
        if state.unsat {
            continue;
        }
        total_paths += 1;
        if total_paths > MAX_DBM_BLOCK_VISITS {
            return None;
        }
        let block = &region.blocks[b_idx];
        let b_u32 = b_idx as u32;

        // Execute block instructions, allowing `sel` to split paths cleanly!
        let mut block_states = vec![state];
        for inst in &block.insts {
            let mut next_states = Vec::new();
            for mut st in block_states {
                if st.unsat {
                    continue;
                }
                if !st.spend() {
                    return None;
                }
                let dst_reg = Operand::Reg(inst.dst);
                let dst_var = st.var(SymVar::Reg(inst.dst));
                match &inst.op {
                    InstOp::Copy(a) => {
                        bind_equiv(&mut st, dst_var, a, b_u32);
                        next_states.push(st);
                    }
                    InstOp::Add(a, b) => {
                        let (lo, hi) = st.sum_range(a, b, false, b_u32)?;
                        if lo < i128::from(i64::MIN) || hi > i128::from(i64::MAX) {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, hi);
                        st.constrain_diff(0, 0, dst_var, 0, -lo);
                        st.relate_exact_sum(dst_var, a, b, false, b_u32);
                        if let Operand::I64(c) = b {
                            if let Some((va, oa)) = st.operand_var(a, b_u32) {
                                st.constrain_diff(dst_var, 0, va, oa + i128::from(*c), 0);
                                st.constrain_diff(va, oa + i128::from(*c), dst_var, 0, 0);
                            }
                        } else if let Operand::I64(c) = a {
                            if let Some((vb, ob)) = st.operand_var(b, b_u32) {
                                st.constrain_diff(dst_var, 0, vb, ob + i128::from(*c), 0);
                                st.constrain_diff(vb, ob + i128::from(*c), dst_var, 0, 0);
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::Sub(a, b) => {
                        let (lo, hi) = st.sum_range(a, b, true, b_u32)?;
                        if lo < i128::from(i64::MIN) || hi > i128::from(i64::MAX) {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, hi);
                        st.constrain_diff(0, 0, dst_var, 0, -lo);
                        st.relate_exact_sum(dst_var, a, b, true, b_u32);
                        if let Operand::I64(c) = b {
                            if let Some((va, oa)) = st.operand_var(a, b_u32) {
                                st.constrain_diff(dst_var, 0, va, oa - i128::from(*c), 0);
                                st.constrain_diff(va, oa - i128::from(*c), dst_var, 0, 0);
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::Neg(a) => {
                        let (la, ha) = st.bounds(a, b_u32)?;
                        if la <= i128::from(i64::MIN) {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, (-la).min(i128::from(i64::MAX)));
                        st.constrain_diff(0, 0, dst_var, 0, ha);
                        next_states.push(st);
                    }
                    InstOp::Mul(a, b) => {
                        let (la, ha) = st.bounds(a, b_u32)?;
                        let (lb, hb) = st.bounds(b, b_u32)?;
                        let is_square = precise_arith
                            && (a == b
                                || (st.proves_le_diff(a, b, 0, b_u32)
                                    && st.proves_le_diff(b, a, 0, b_u32)));
                        let (min_p, max_p) = if is_square {
                            let s1 = la * la;
                            let s2 = ha * ha;
                            let lo = if la <= 0 && 0 <= ha { 0 } else { s1.min(s2) };
                            (lo, s1.max(s2))
                        } else {
                            let prods = [la * lb, la * hb, ha * lb, ha * hb];
                            (*prods.iter().min().unwrap(), *prods.iter().max().unwrap())
                        };
                        if min_p < i128::from(i64::MIN) || max_p > i128::from(i64::MAX) {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, max_p.min(i128::from(i64::MAX)));
                        st.constrain_diff(0, 0, dst_var, 0, -min_p.max(i128::from(i64::MIN)));
                        next_states.push(st);
                    }
                    InstOp::Div(a, b) | InstOp::Mod(a, b) => {
                        if !st.proves_non_zero(b, b_u32) {
                            return None;
                        }
                        let (la, _) = st.bounds(a, b_u32)?;
                        let (lb, hb) = st.bounds(b, b_u32)?;
                        let can_be_min = la <= i128::from(i64::MIN);
                        let can_be_neg1 = lb <= -1 && -1 <= hb;
                        if can_be_min && can_be_neg1 {
                            return None;
                        }
                        if matches!(inst.op, InstOp::Div(..)) {
                            st.relate_quotient(dst_var, a, b, b_u32);
                        }
                        next_states.push(st);
                    }
                    InstOp::Lt(_, _)
                    | InstOp::Le(_, _)
                    | InstOp::Gt(_, _)
                    | InstOp::Ge(_, _)
                    | InstOp::Eq(_, _)
                    | InstOp::Ne(_, _)
                    | InstOp::Not(_)
                    | InstOp::And(_, _)
                    | InstOp::Or(_, _) => {
                        if proves_bool_true(&mut st, &dst_reg, region, b_u32) {
                            st.bool_facts.insert(SymVar::Reg(inst.dst), true);
                        } else {
                            let mut pos = st.clone();
                            apply_cond(&mut pos, &dst_reg, true, region, b_u32);
                            if pos.unsat {
                                st.bool_facts.insert(SymVar::Reg(inst.dst), false);
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::Sel(cond, v_t, v_f) => {
                        let mut st_t = st.clone();
                        apply_cond(&mut st_t, cond, true, region, b_u32);
                        if !st_t.unsat {
                            bind_equiv(&mut st_t, dst_var, v_t, b_u32);
                            next_states.push(st_t);
                        }
                        let mut st_f = st;
                        apply_cond(&mut st_f, cond, false, region, b_u32);
                        if !st_f.unsat {
                            bind_equiv(&mut st_f, dst_var, v_f, b_u32);
                            next_states.push(st_f);
                        }
                    }
                    InstOp::BitAnd(a, b) => {
                        if precise_arith {
                            apply_precise_bitand(&mut st, dst_var, a, b, region, b_u32);
                        }
                        next_states.push(st);
                    }
                    InstOp::Shr(a, b) => {
                        if precise_arith {
                            if let Operand::I64(k) = b {
                                if (0..64).contains(k) {
                                    if let Some((la, ha)) = st.bounds(a, b_u32) {
                                        let lo = (la >> k).max(i128::from(i64::MIN));
                                        let hi = (ha >> k).min(i128::from(i64::MAX));
                                        st.constrain_diff(dst_var, 0, 0, 0, hi);
                                        st.constrain_diff(0, 0, dst_var, 0, -lo);
                                    }
                                }
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::WAdd(a, b) => {
                        if let Some((lo, hi)) = st.sum_range(a, b, false, b_u32) {
                            if lo >= i128::from(i64::MIN) && hi <= i128::from(i64::MAX) {
                                st.constrain_diff(dst_var, 0, 0, 0, hi);
                                st.constrain_diff(0, 0, dst_var, 0, -lo);
                                st.relate_exact_sum(dst_var, a, b, false, b_u32);
                                if let Operand::I64(c) = b {
                                    if let Some((va, oa)) = st.operand_var(a, b_u32) {
                                        st.constrain_diff(dst_var, 0, va, oa + i128::from(*c), 0);
                                        st.constrain_diff(va, oa + i128::from(*c), dst_var, 0, 0);
                                    }
                                } else if let Operand::I64(c) = a {
                                    if let Some((vb, ob)) = st.operand_var(b, b_u32) {
                                        st.constrain_diff(dst_var, 0, vb, ob + i128::from(*c), 0);
                                        st.constrain_diff(vb, ob + i128::from(*c), dst_var, 0, 0);
                                    }
                                }
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::WSub(a, b) => {
                        if let Some((lo, hi)) = st.sum_range(a, b, true, b_u32) {
                            if lo >= i128::from(i64::MIN) && hi <= i128::from(i64::MAX) {
                                st.constrain_diff(dst_var, 0, 0, 0, hi);
                                st.constrain_diff(0, 0, dst_var, 0, -lo);
                                st.relate_exact_sum(dst_var, a, b, true, b_u32);
                                if let Operand::I64(c) = b {
                                    if let Some((va, oa)) = st.operand_var(a, b_u32) {
                                        st.constrain_diff(dst_var, 0, va, oa - i128::from(*c), 0);
                                        st.constrain_diff(va, oa - i128::from(*c), dst_var, 0, 0);
                                    }
                                }
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::WMul(a, b) => {
                        if let (Some((la, ha)), Some((lb, hb))) =
                            (st.bounds(a, b_u32), st.bounds(b, b_u32))
                        {
                            let prods = [la * lb, la * hb, ha * lb, ha * hb];
                            let min_p = *prods.iter().min().unwrap();
                            let max_p = *prods.iter().max().unwrap();
                            if min_p >= i128::from(i64::MIN) && max_p <= i128::from(i64::MAX) {
                                st.constrain_diff(dst_var, 0, 0, 0, max_p);
                                st.constrain_diff(0, 0, dst_var, 0, -min_p);
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::BitOr(a, b) => {
                        if precise_arith {
                            if let (Some((la, ha)), Some((lb, hb))) =
                                (st.bounds(a, b_u32), st.bounds(b, b_u32))
                            {
                                if la >= 0 && lb >= 0 {
                                    let lo = la.max(lb);
                                    let combined = (ha as u64) | (hb as u64);
                                    let mask_hi = if combined == 0 {
                                        0
                                    } else {
                                        i128::from(u64::MAX >> combined.leading_zeros())
                                    };
                                    let hi = mask_hi.min(ha + hb).min(i128::from(i64::MAX));
                                    st.constrain_diff(0, 0, dst_var, 0, -lo);
                                    st.constrain_diff(dst_var, 0, 0, 0, hi);
                                }
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::Shl(a, b) => {
                        if precise_arith {
                            if let Operand::I64(k) = b {
                                let shift = (*k as u32) & 63;
                                if let Some((la, ha)) = st.bounds(a, b_u32) {
                                    if la >= 0 && ha <= (i128::from(i64::MAX) >> shift) {
                                        st.constrain_diff(0, 0, dst_var, 0, -(la << shift));
                                        st.constrain_diff(dst_var, 0, 0, 0, ha << shift);
                                    }
                                }
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::UShr(a, b) => {
                        if precise_arith {
                            if let Operand::I64(k) = b {
                                let shift = (*k as u32) & 63;
                                if shift == 0 {
                                    bind_equiv(&mut st, dst_var, a, b_u32);
                                } else if let Some((la, ha)) = st.bounds(a, b_u32) {
                                    if la >= 0 && ha <= i128::from(i64::MAX) {
                                        st.constrain_diff(0, 0, dst_var, 0, -(la >> shift));
                                        st.constrain_diff(dst_var, 0, 0, 0, ha >> shift);
                                    } else {
                                        let max_hi = i128::from((u64::MAX >> shift) as i64);
                                        st.constrain_diff(0, 0, dst_var, 0, 0);
                                        st.constrain_diff(dst_var, 0, 0, 0, max_hi);
                                    }
                                } else {
                                    let max_hi = i128::from((u64::MAX >> shift) as i64);
                                    st.constrain_diff(0, 0, dst_var, 0, 0);
                                    st.constrain_diff(dst_var, 0, 0, 0, max_hi);
                                }
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::BitXor(_, _) => {
                        // Total operations: never trap, unconstrained i64 result
                        next_states.push(st);
                    }
                    InstOp::ListLen(_)
                    | InstOp::StrLen(_)
                    | InstOp::BytesLen(_)
                    | InstOp::MapLen(_) => {
                        // Runtime lengths are non-negative `usize` in `[0, i64::MAX]`: `0 - dst <= 0`.
                        st.constrain_diff(0, 0, dst_var, 0, 0);
                        next_states.push(st);
                    }
                    InstOp::Assert(cond) => {
                        if !proves_bool_true(&mut st, cond, region, b_u32) {
                            return None;
                        }
                        apply_cond(&mut st, cond, true, region, b_u32);
                        if !st.unsat {
                            next_states.push(st);
                        }
                    }
                    _ => return None,
                }
            }
            block_states = next_states;
            if block_states.len() > MAX_DBM_PATHS {
                return None;
            }
        }

        // Process terminator for each surviving block state
        for mut st in block_states {
            if st.unsat {
                continue;
            }
            match &block.term {
                Terminator::Ret(op) => keep.push(&mut finished, st, op, b_u32),
                Terminator::Trap(_) => return None,
                Terminator::Jmp(t) => {
                    bind_block_args(&mut st, b_u32, t);
                    worklist.push((t.block as usize, st));
                }
                Terminator::Br {
                    cond,
                    then_target,
                    else_target,
                } => {
                    let mut st_t = st.clone();
                    apply_cond(&mut st_t, cond, true, region, b_u32);
                    if !st_t.unsat {
                        bind_block_args(&mut st_t, b_u32, then_target);
                        worklist.push((then_target.block as usize, st_t));
                    }
                    apply_cond(&mut st, cond, false, region, b_u32);
                    if !st.unsat {
                        bind_block_args(&mut st, b_u32, else_target);
                        worklist.push((else_target.block as usize, st));
                    }
                }
                Terminator::Match { .. } => return None,
            }
        }
    }

    Some(finished)
}

/// Topological DAG abstract interpretation with DBM Zone Join-Coalescing (`tactic.acyclic_select_join_coalescing`):
/// - Coalesces sibling `(st_t, st_f)` states immediately after every `sel` diamond (`st_t ⊔ st_f`),
///   preventing `2^N` path explosion across wide pure routers/dispatchers (`<= 16` states per block).
/// - Visits each basic block in topological DAG order once, capping per-block disjuncts via `Dbm::join`
///   while preserving interval/relational invariants, trap checks (`div`/`mod`/overflow/`assert`), and `post`.
fn sym_exec_region_coalesced(
    region: &Region,
    initial_states: Vec<Dbm>,
    keep: Keep,
) -> Option<Vec<(Dbm, Operand, u32)>> {
    const MAX_JOIN_DISJUNCTS: usize = 16;
    let n_blocks = region.blocks.len();
    if n_blocks == 0 || region.has_back_edge() {
        return None;
    }

    let push_capped = |bucket: &mut Vec<Dbm>, st: Dbm| {
        if st.unsat {
            return;
        }
        if bucket.len() < MAX_JOIN_DISJUNCTS {
            bucket.push(st);
        } else if let Some(last) = bucket.last_mut() {
            *last = last.join(&st);
        }
    };

    // Topological block ordering over the acyclic CFG
    let mut indeg = vec![0usize; n_blocks];
    for b in &region.blocks {
        match &b.term {
            Terminator::Jmp(t) => {
                let tb = t.block as usize;
                if tb >= n_blocks {
                    return None;
                }
                indeg[tb] += 1;
            }
            Terminator::Br {
                then_target,
                else_target,
                ..
            } => {
                let tb = then_target.block as usize;
                let eb = else_target.block as usize;
                if tb >= n_blocks || eb >= n_blocks {
                    return None;
                }
                indeg[tb] += 1;
                indeg[eb] += 1;
            }
            Terminator::Match { arms, .. } => {
                for a in arms {
                    let ab = a.block as usize;
                    if ab >= n_blocks {
                        return None;
                    }
                    indeg[ab] += 1;
                }
            }
            Terminator::Ret(_) | Terminator::Trap(_) => {}
        }
    }
    let mut queue: std::collections::VecDeque<usize> =
        (0..n_blocks).filter(|&i| indeg[i] == 0).collect();
    let mut topo = Vec::with_capacity(n_blocks);
    while let Some(u) = queue.pop_front() {
        topo.push(u);
        match &region.blocks[u].term {
            Terminator::Jmp(t) => {
                let tb = t.block as usize;
                indeg[tb] -= 1;
                if indeg[tb] == 0 {
                    queue.push_back(tb);
                }
            }
            Terminator::Br {
                then_target,
                else_target,
                ..
            } => {
                for &tb in &[then_target.block as usize, else_target.block as usize] {
                    indeg[tb] -= 1;
                    if indeg[tb] == 0 {
                        queue.push_back(tb);
                    }
                }
            }
            Terminator::Match { arms, .. } => {
                for a in arms {
                    let ab = a.block as usize;
                    indeg[ab] -= 1;
                    if indeg[ab] == 0 {
                        queue.push_back(ab);
                    }
                }
            }
            Terminator::Ret(_) | Terminator::Trap(_) => {}
        }
    }
    if topo.len() != n_blocks {
        return None;
    }

    let mut incoming: Vec<Vec<Dbm>> = vec![Vec::new(); n_blocks];
    for st in initial_states {
        push_capped(&mut incoming[0], st);
    }
    let mut finished = Vec::new();

    for b_idx in topo {
        let mut block_states = std::mem::take(&mut incoming[b_idx]);
        if block_states.is_empty() {
            continue;
        }
        let block = &region.blocks[b_idx];
        let b_u32 = b_idx as u32;

        for inst in &block.insts {
            let mut next_states = Vec::with_capacity(block_states.len());
            for mut st in block_states {
                if st.unsat {
                    continue;
                }
                if !st.spend() {
                    return None;
                }
                let dst_reg = Operand::Reg(inst.dst);
                let dst_var = st.var(SymVar::Reg(inst.dst));
                match &inst.op {
                    InstOp::Copy(a) => {
                        bind_equiv(&mut st, dst_var, a, b_u32);
                        push_capped(&mut next_states, st);
                    }
                    InstOp::Add(a, b) => {
                        let (lo, hi) = st.sum_range(a, b, false, b_u32)?;
                        if lo < i128::from(i64::MIN) || hi > i128::from(i64::MAX) {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, hi);
                        st.constrain_diff(0, 0, dst_var, 0, -lo);
                        st.relate_exact_sum(dst_var, a, b, false, b_u32);
                        if let Operand::I64(c) = b {
                            if let Some((va, oa)) = st.operand_var(a, b_u32) {
                                st.constrain_diff(dst_var, 0, va, oa + i128::from(*c), 0);
                                st.constrain_diff(va, oa + i128::from(*c), dst_var, 0, 0);
                            }
                        } else if let Operand::I64(c) = a {
                            if let Some((vb, ob)) = st.operand_var(b, b_u32) {
                                st.constrain_diff(dst_var, 0, vb, ob + i128::from(*c), 0);
                                st.constrain_diff(vb, ob + i128::from(*c), dst_var, 0, 0);
                            }
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::Sub(a, b) => {
                        let (lo, hi) = st.sum_range(a, b, true, b_u32)?;
                        if lo < i128::from(i64::MIN) || hi > i128::from(i64::MAX) {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, hi);
                        st.constrain_diff(0, 0, dst_var, 0, -lo);
                        st.relate_exact_sum(dst_var, a, b, true, b_u32);
                        if let Operand::I64(c) = b {
                            if let Some((va, oa)) = st.operand_var(a, b_u32) {
                                st.constrain_diff(dst_var, 0, va, oa - i128::from(*c), 0);
                                st.constrain_diff(va, oa - i128::from(*c), dst_var, 0, 0);
                            }
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::Neg(a) => {
                        let (la, ha) = st.bounds(a, b_u32)?;
                        if la <= i128::from(i64::MIN) {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, (-la).min(i128::from(i64::MAX)));
                        st.constrain_diff(0, 0, dst_var, 0, ha);
                        push_capped(&mut next_states, st);
                    }
                    InstOp::Mul(a, b) => {
                        let (la, ha) = st.bounds(a, b_u32)?;
                        let (lb, hb) = st.bounds(b, b_u32)?;
                        let is_square = a == b
                            || (st.proves_le_diff(a, b, 0, b_u32)
                                && st.proves_le_diff(b, a, 0, b_u32));
                        let (min_p, max_p) = if is_square {
                            let s1 = la * la;
                            let s2 = ha * ha;
                            let lo = if la <= 0 && 0 <= ha { 0 } else { s1.min(s2) };
                            (lo, s1.max(s2))
                        } else {
                            let prods = [la * lb, la * hb, ha * lb, ha * hb];
                            (*prods.iter().min().unwrap(), *prods.iter().max().unwrap())
                        };
                        if min_p < i128::from(i64::MIN) || max_p > i128::from(i64::MAX) {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, max_p.min(i128::from(i64::MAX)));
                        st.constrain_diff(0, 0, dst_var, 0, -min_p.max(i128::from(i64::MIN)));
                        push_capped(&mut next_states, st);
                    }
                    InstOp::Div(a, b) | InstOp::Mod(a, b) => {
                        if !st.proves_non_zero(b, b_u32) {
                            return None;
                        }
                        let (la, _) = st.bounds(a, b_u32)?;
                        let (lb, hb) = st.bounds(b, b_u32)?;
                        if la <= i128::from(i64::MIN) && lb <= -1 && -1 <= hb {
                            return None;
                        }
                        if matches!(inst.op, InstOp::Div(..)) {
                            st.relate_quotient(dst_var, a, b, b_u32);
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::Lt(_, _)
                    | InstOp::Le(_, _)
                    | InstOp::Gt(_, _)
                    | InstOp::Ge(_, _)
                    | InstOp::Eq(_, _)
                    | InstOp::Ne(_, _)
                    | InstOp::Not(_)
                    | InstOp::And(_, _)
                    | InstOp::Or(_, _) => {
                        if proves_bool_true(&mut st, &dst_reg, region, b_u32) {
                            st.bool_facts.insert(SymVar::Reg(inst.dst), true);
                        } else {
                            let mut pos = st.clone();
                            apply_cond(&mut pos, &dst_reg, true, region, b_u32);
                            if pos.unsat {
                                st.bool_facts.insert(SymVar::Reg(inst.dst), false);
                            }
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::Sel(cond, v_t, v_f) => {
                        let mut st_t = st.clone();
                        apply_cond(&mut st_t, cond, true, region, b_u32);
                        if !st_t.unsat {
                            bind_equiv(&mut st_t, dst_var, v_t, b_u32);
                        }
                        let mut st_f = st;
                        apply_cond(&mut st_f, cond, false, region, b_u32);
                        if !st_f.unsat {
                            bind_equiv(&mut st_f, dst_var, v_f, b_u32);
                        }
                        match (!st_t.unsat, !st_f.unsat) {
                            (true, true) => push_capped(&mut next_states, st_t.join(&st_f)),
                            (true, false) => push_capped(&mut next_states, st_t),
                            (false, true) => push_capped(&mut next_states, st_f),
                            (false, false) => {}
                        }
                    }
                    InstOp::BitAnd(a, b) => {
                        apply_precise_bitand(&mut st, dst_var, a, b, region, b_u32);
                        push_capped(&mut next_states, st);
                    }
                    InstOp::BitOr(a, b) => {
                        if let (Some((la, ha)), Some((lb, hb))) =
                            (st.bounds(a, b_u32), st.bounds(b, b_u32))
                        {
                            if la >= 0 && lb >= 0 {
                                let lo = la.max(lb);
                                let combined = (ha as u64) | (hb as u64);
                                let mask_hi = if combined == 0 {
                                    0
                                } else {
                                    i128::from(u64::MAX >> combined.leading_zeros())
                                };
                                let hi = mask_hi.min(ha + hb).min(i128::from(i64::MAX));
                                st.constrain_diff(0, 0, dst_var, 0, -lo);
                                st.constrain_diff(dst_var, 0, 0, 0, hi);
                            }
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::Shl(a, b) => {
                        if let Operand::I64(k) = b {
                            let shift = (*k as u32) & 63;
                            if let Some((la, ha)) = st.bounds(a, b_u32) {
                                if la >= 0 && ha <= (i128::from(i64::MAX) >> shift) {
                                    st.constrain_diff(0, 0, dst_var, 0, -(la << shift));
                                    st.constrain_diff(dst_var, 0, 0, 0, ha << shift);
                                }
                            }
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::Shr(a, b) => {
                        if let Operand::I64(k) = b {
                            if (0..64).contains(k) {
                                if let Some((la, ha)) = st.bounds(a, b_u32) {
                                    let lo = (la >> k).max(i128::from(i64::MIN));
                                    let hi = (ha >> k).min(i128::from(i64::MAX));
                                    st.constrain_diff(dst_var, 0, 0, 0, hi);
                                    st.constrain_diff(0, 0, dst_var, 0, -lo);
                                }
                            }
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::UShr(a, b) => {
                        if let Operand::I64(k) = b {
                            let shift = (*k as u32) & 63;
                            if shift == 0 {
                                bind_equiv(&mut st, dst_var, a, b_u32);
                            } else if let Some((la, ha)) = st.bounds(a, b_u32) {
                                if la >= 0 && ha <= i128::from(i64::MAX) {
                                    st.constrain_diff(0, 0, dst_var, 0, -(la >> shift));
                                    st.constrain_diff(dst_var, 0, 0, 0, ha >> shift);
                                } else {
                                    let max_hi = i128::from((u64::MAX >> shift) as i64);
                                    st.constrain_diff(0, 0, dst_var, 0, 0);
                                    st.constrain_diff(dst_var, 0, 0, 0, max_hi);
                                }
                            } else {
                                let max_hi = i128::from((u64::MAX >> shift) as i64);
                                st.constrain_diff(0, 0, dst_var, 0, 0);
                                st.constrain_diff(dst_var, 0, 0, 0, max_hi);
                            }
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::WAdd(a, b) => {
                        if let Some((lo, hi)) = st.sum_range(a, b, false, b_u32) {
                            if lo >= i128::from(i64::MIN) && hi <= i128::from(i64::MAX) {
                                st.constrain_diff(dst_var, 0, 0, 0, hi);
                                st.constrain_diff(0, 0, dst_var, 0, -lo);
                                st.relate_exact_sum(dst_var, a, b, false, b_u32);
                                if let Operand::I64(c) = b {
                                    if let Some((va, oa)) = st.operand_var(a, b_u32) {
                                        st.constrain_diff(dst_var, 0, va, oa + i128::from(*c), 0);
                                        st.constrain_diff(va, oa + i128::from(*c), dst_var, 0, 0);
                                    }
                                } else if let Operand::I64(c) = a {
                                    if let Some((vb, ob)) = st.operand_var(b, b_u32) {
                                        st.constrain_diff(dst_var, 0, vb, ob + i128::from(*c), 0);
                                        st.constrain_diff(vb, ob + i128::from(*c), dst_var, 0, 0);
                                    }
                                }
                            }
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::WSub(a, b) => {
                        if let Some((lo, hi)) = st.sum_range(a, b, true, b_u32) {
                            if lo >= i128::from(i64::MIN) && hi <= i128::from(i64::MAX) {
                                st.constrain_diff(dst_var, 0, 0, 0, hi);
                                st.constrain_diff(0, 0, dst_var, 0, -lo);
                                st.relate_exact_sum(dst_var, a, b, true, b_u32);
                                if let Operand::I64(c) = b {
                                    if let Some((va, oa)) = st.operand_var(a, b_u32) {
                                        st.constrain_diff(dst_var, 0, va, oa - i128::from(*c), 0);
                                        st.constrain_diff(va, oa - i128::from(*c), dst_var, 0, 0);
                                    }
                                }
                            }
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::WMul(a, b) => {
                        if let (Some((la, ha)), Some((lb, hb))) =
                            (st.bounds(a, b_u32), st.bounds(b, b_u32))
                        {
                            let prods = [la * lb, la * hb, ha * lb, ha * hb];
                            let min_p = *prods.iter().min().unwrap();
                            let max_p = *prods.iter().max().unwrap();
                            if min_p >= i128::from(i64::MIN) && max_p <= i128::from(i64::MAX) {
                                st.constrain_diff(dst_var, 0, 0, 0, max_p);
                                st.constrain_diff(0, 0, dst_var, 0, -min_p);
                            }
                        }
                        push_capped(&mut next_states, st);
                    }
                    InstOp::BitXor(_, _) => {
                        push_capped(&mut next_states, st);
                    }
                    InstOp::ListLen(_)
                    | InstOp::StrLen(_)
                    | InstOp::BytesLen(_)
                    | InstOp::MapLen(_) => {
                        st.constrain_diff(0, 0, dst_var, 0, 0);
                        push_capped(&mut next_states, st);
                    }
                    InstOp::Assert(cond) => {
                        if !proves_bool_true(&mut st, cond, region, b_u32) {
                            return None;
                        }
                        apply_cond(&mut st, cond, true, region, b_u32);
                        if !st.unsat {
                            push_capped(&mut next_states, st);
                        }
                    }
                    _ => return None,
                }
            }
            block_states = next_states;
        }

        for mut st in block_states {
            if st.unsat {
                continue;
            }
            match &block.term {
                Terminator::Ret(op) => keep.push(&mut finished, st, op, b_u32),
                Terminator::Trap(_) => return None,
                Terminator::Jmp(t) => {
                    bind_block_args(&mut st, b_u32, t);
                    push_capped(&mut incoming[t.block as usize], st);
                }
                Terminator::Br {
                    cond,
                    then_target,
                    else_target,
                } => {
                    let mut st_t = st.clone();
                    apply_cond(&mut st_t, cond, true, region, b_u32);
                    if !st_t.unsat {
                        bind_block_args(&mut st_t, b_u32, then_target);
                        push_capped(&mut incoming[then_target.block as usize], st_t);
                    }
                    apply_cond(&mut st, cond, false, region, b_u32);
                    if !st.unsat {
                        bind_block_args(&mut st, b_u32, else_target);
                        push_capped(&mut incoming[else_target.block as usize], st);
                    }
                }
                Terminator::Match { .. } => return None,
            }
        }
    }

    Some(finished)
}

fn bind_equiv(st: &mut Dbm, dst_var: usize, src: &Operand, cur_block: u32) {
    if let Some((sv, soff)) = st.operand_var(src, cur_block) {
        st.constrain_diff(dst_var, 0, sv, soff, 0);
        st.constrain_diff(sv, soff, dst_var, 0, 0);
    }
    if let Some(b) = eval_known_bool(st, src, cur_block) {
        st.bool_facts.insert(st.vars[dst_var], b);
    }
}

fn bind_block_args(st: &mut Dbm, src_block: u32, target: &crate::ir::BranchTarget) {
    for (idx, arg) in target.args.iter().enumerate() {
        let bp_var = st.var(SymVar::BlockParam(target.block, idx as u32));
        bind_equiv(st, bp_var, arg, src_block);
    }
}

fn extract_pre_intervals(node: &Node) -> Vec<Option<(i64, i64)>> {
    let mut result = vec![None; node.params.len()];
    let Some(pre) = &node.pre else {
        return result;
    };
    if pre.has_back_edge() || pre.has_holes() || pre.blocks.iter().any(|b| b.inv.is_some()) {
        return result;
    }
    let mut init = Dbm::new();
    for (i, p) in node.params.iter().enumerate() {
        if *p == Type::I64 {
            init.var(SymVar::Param(i as u32));
        }
    }
    let Some(outcomes) = sym_exec_region(pre, vec![init], false, Keep::Everything) else {
        return result;
    };
    let sat_states: Vec<Dbm> = outcomes
        .into_iter()
        .filter_map(|(mut st, ret_op, b_idx)| {
            apply_cond(&mut st, &ret_op, true, pre, b_idx);
            (!st.unsat).then_some(st)
        })
        .collect();
    if sat_states.is_empty() {
        return result;
    }
    for (i, p) in node.params.iter().enumerate() {
        if *p != Type::I64 {
            continue;
        }
        let mut union_lo = i128::MAX;
        let mut union_hi = i128::MIN;
        for mut st in sat_states.clone() {
            if let Some((lo, hi)) = st.bounds(&Operand::Param(i as u32), 0) {
                union_lo = union_lo.min(lo);
                union_hi = union_hi.max(hi);
            }
        }
        if union_lo <= union_hi {
            let lo64 = union_lo.clamp(i128::from(i64::MIN), i128::from(i64::MAX)) as i64;
            let hi64 = union_hi.clamp(i128::from(i64::MIN), i128::from(i64::MAX)) as i64;
            result[i] = Some((lo64, hi64));
        }
    }
    result
}

// ============================================================================
// Tier 1A & 1C: Finite-Domain Exhaustion + Adversarial Boundary & PRNG Search
// ============================================================================

/// Each with the number of admitted inputs that the function returned for.
enum AdversarialOutcome {
    ExhaustedAll(usize),
    PassedSample(usize),
    /// The first input that failed ends the search.
    Refuted(usize, VerificationCert),
}

struct SplitMix64(u64);

impl SplitMix64 {
    fn new(seed: u64) -> Self {
        Self(seed)
    }

    fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        z ^ (z >> 31)
    }

    fn range_i64(&mut self, lo: i64, hi: i64) -> i64 {
        if lo >= hi {
            return lo;
        }
        let span = (i128::from(hi) - i128::from(lo)) as u128 + 1;
        if span == 0 {
            return self.next_u64() as i64;
        }
        let r = (u128::from(self.next_u64()) << 64 | u128::from(self.next_u64())) % span;
        (i128::from(lo) + (r as i128)) as i64
    }
}

fn collect_i64_constants(node: &Node) -> BTreeSet<i64> {
    let mut set = BTreeSet::from([
        0,
        1,
        -1,
        2,
        -2,
        10,
        20,
        21,
        63,
        64,
        i64::MIN,
        i64::MIN + 1,
        i64::MAX - 1,
        i64::MAX,
    ]);
    for (_, reg) in node.regions() {
        for b in &reg.blocks {
            for inst in &b.insts {
                for op in inst.op.operands() {
                    if let Operand::I64(c) = op {
                        set.insert(*c);
                        if let Some(m1) = c.checked_sub(1) {
                            set.insert(m1);
                        }
                        if let Some(p1) = c.checked_add(1) {
                            set.insert(p1);
                        }
                    }
                }
            }
            for op in b.term.operands() {
                if let Operand::I64(c) = op {
                    set.insert(*c);
                    if let Some(m1) = c.checked_sub(1) {
                        set.insert(m1);
                    }
                    if let Some(p1) = c.checked_add(1) {
                        set.insert(p1);
                    }
                }
            }
        }
    }
    set
}

/// Parts a sample may have before its lists and maps stay empty. They get up to three elements at
/// every level, so the samples of a list nested 20 deep once took 1.7 GB, and every further level
/// half as much again. The largest sample for a function of the toolchain has 14,111 parts.
const MAX_SAMPLE_PARTS: usize = 1 << 16;

/// Bytes that one text or byte block may have while a sample runs. A longer one leaves the input
/// undecided, like too many steps. A function that returns `n` zero bytes needs few steps to double
/// a block 60 times, so a sample with a large `n` once took all the memory there is. Where all
/// inputs are tried the usual limit applies, since that is a proof.
const MAX_SAMPLE_TEXT: usize = 1 << 24;

/// Whether a run that failed says nothing about its input, since it reached a limit of the search.
fn undecided(failure: &Diagnostic) -> bool {
    failure.code == "E_RESOURCE"
}

fn exact_domain_values(ty: &Type, i64_bound: Option<(i64, i64)>) -> Option<Vec<RuntimeValue>> {
    let mut left = MAX_SAMPLE_PARTS;
    domain_values(ty, i64_bound, &mut left)
}

fn domain_values(
    ty: &Type,
    i64_bound: Option<(i64, i64)>,
    left: &mut usize,
) -> Option<Vec<RuntimeValue>> {
    match ty {
        Type::Unit => Some(vec![RuntimeValue::Unit]),
        Type::Bool => Some(vec![RuntimeValue::Bool(false), RuntimeValue::Bool(true)]),
        Type::I64 => {
            let (lo, hi) = i64_bound?;
            let count = i128::from(hi) - i128::from(lo) + 1;
            if (1..=128).contains(&count) {
                Some((lo..=hi).map(RuntimeValue::I64).collect())
            } else {
                None
            }
        }
        Type::Tuple(items) if items.len() <= 4 => {
            let mut acc = vec![Vec::new()];
            for item in items {
                let dom = domain_values(item, None, left)?;
                let count = acc.len() * dom.len();
                if count > 4_096 {
                    return None;
                }
                *left = left.checked_sub(count)?;
                let mut next = Vec::with_capacity(count);
                for prefix in &acc {
                    for v in &dom {
                        let mut row = prefix.clone();
                        row.push(v.clone());
                        next.push(row);
                    }
                }
                acc = next;
            }
            Some(acc.into_iter().map(RuntimeValue::tuple).collect())
        }
        Type::Sum(variants) => {
            let mut out = Vec::new();
            *left = left.checked_sub(ty.parts())?;
            let ty = Rc::new(ty.clone());
            for (tag, vty) in variants.iter().enumerate() {
                let dom = domain_values(vty, None, left)?;
                if out.len() + dom.len() > 4_096 {
                    return None;
                }
                for v in dom {
                    out.push(RuntimeValue::Sum {
                        tag: tag as u32,
                        ty: ty.clone(),
                        payload: Rc::new(v),
                    });
                }
            }
            Some(out)
        }
        _ => None,
    }
}

#[derive(Clone, Debug)]
enum TypeBoundTree {
    Any,
    I64(Option<(i64, i64)>),
    Tuple(Vec<TypeBoundTree>),
    List(Box<TypeBoundTree>),
}

impl TypeBoundTree {
    fn from_scalar_opt(b: Option<(i64, i64)>) -> Self {
        match b {
            Some(pair) => Self::I64(Some(pair)),
            None => Self::Any,
        }
    }

    fn collect_endpoints(&self, out: &mut BTreeSet<i64>) {
        match self {
            Self::Any => {}
            Self::I64(Some((lo, hi))) => {
                out.insert(*lo);
                out.insert(*hi);
                if let Some(p) = lo.checked_add(1) {
                    out.insert(p);
                }
                if let Some(m) = hi.checked_sub(1) {
                    out.insert(m);
                }
            }
            Self::I64(None) => {}
            Self::Tuple(items) => {
                for it in items {
                    it.collect_endpoints(out);
                }
            }
            Self::List(elem) => elem.collect_endpoints(out),
        }
    }
}

/// Makes random values for the parameters of a function.
struct Sampler<'a> {
    constants: &'a [i64],
    rng: SplitMix64,
    /// The parts of the sample so far, with those of the types that its values carry.
    parts: usize,
}

impl Sampler<'_> {
    /// The length of a list or map whose type has this many parts.
    fn len(&mut self, type_parts: usize) -> usize {
        let len = (self.rng.next_u64() as usize) % 4;
        self.parts += type_parts;
        if self.parts > MAX_SAMPLE_PARTS {
            0
        } else {
            len
        }
    }
}

fn gen_value_with_bound_tree(
    ty: &Type,
    tree: &TypeBoundTree,
    sampler: &mut Sampler,
) -> RuntimeValue {
    match (ty, tree) {
        (Type::I64, TypeBoundTree::I64(b)) => gen_value_for_type(ty, *b, sampler),
        (Type::Tuple(items), TypeBoundTree::Tuple(subtrees)) if items.len() == subtrees.len() => {
            RuntimeValue::tuple(
                items
                    .iter()
                    .zip(subtrees.iter())
                    .map(|(t, bt)| gen_value_with_bound_tree(t, bt, sampler))
                    .collect(),
            )
        }
        (Type::List(elem), TypeBoundTree::List(elem_bt)) => {
            let len = sampler.len(elem.parts());
            let mut items = Vec::with_capacity(len);
            for _ in 0..len {
                items.push(gen_value_with_bound_tree(elem, elem_bt, sampler));
            }
            RuntimeValue::list((**elem).clone(), items)
        }
        _ => gen_value_for_type(ty, None, sampler),
    }
}

fn gen_value_for_type(ty: &Type, bound: Option<(i64, i64)>, sampler: &mut Sampler) -> RuntimeValue {
    sampler.parts += 1;
    let constants = sampler.constants;
    match ty {
        Type::Unit => RuntimeValue::Unit,
        Type::Bool => RuntimeValue::Bool((sampler.rng.next_u64() & 1) == 1),
        Type::I64 => {
            let (lo, hi) = bound.unwrap_or((i64::MIN, i64::MAX));
            // 50% boundary/constant pool filtered to [lo, hi], 50% uniform over [lo, hi]
            if (sampler.rng.next_u64() & 1) == 0 && !constants.is_empty() {
                let idx = (sampler.rng.next_u64() as usize) % constants.len();
                let c = constants[idx];
                if c >= lo && c <= hi {
                    return RuntimeValue::I64(c);
                }
            }
            RuntimeValue::I64(sampler.rng.range_i64(lo, hi))
        }
        Type::Str => {
            let pool = ["", "a", "baifai", "0", "utf8-✓"];
            RuntimeValue::str(pool[(sampler.rng.next_u64() as usize) % pool.len()].to_owned())
        }
        Type::Bytes => {
            let pool: [&[u8]; 4] = [&[], &[0], &[0xff], &[0xde, 0xad, 0xbe, 0xef]];
            RuntimeValue::bytes(pool[(sampler.rng.next_u64() as usize) % pool.len()].to_vec())
        }
        Type::Tuple(items) => RuntimeValue::tuple(
            items
                .iter()
                .map(|t| gen_value_for_type(t, None, sampler))
                .collect(),
        ),
        Type::Sum(variants) => {
            let tag = (sampler.rng.next_u64() as usize) % variants.len();
            sampler.parts += ty.parts();
            RuntimeValue::sum(
                tag as u32,
                ty.clone(),
                gen_value_for_type(&variants[tag], None, sampler),
            )
        }
        Type::List(elem) => {
            let len = sampler.len(elem.parts());
            let mut items = Vec::with_capacity(len);
            for _ in 0..len {
                items.push(gen_value_for_type(elem, None, sampler));
            }
            RuntimeValue::list((**elem).clone(), items)
        }
        Type::Map(k, v) => {
            let len = sampler.len(k.parts() + v.parts());
            let mut entries = BTreeMap::new();
            for _ in 0..len {
                entries.insert(
                    gen_value_for_type(k, None, sampler),
                    gen_value_for_type(v, None, sampler),
                );
            }
            RuntimeValue::map((**k).clone(), (**v).clone(), entries)
        }
        Type::Unknown => RuntimeValue::Unit,
    }
}

fn run_adversarial_search(
    module: &Module,
    node: &Node,
    param_bounds: &[Option<(i64, i64)>],
    opts: &VerifyOptions,
) -> AdversarialOutcome {
    let mut vm_cfg = VmConfig::pure_default();
    vm_cfg.max_steps = opts.max_steps_per_case;
    vm_cfg.max_depth = 128;

    // 1. Try exact finite-domain exhaustion if total Cartesian product `<= 4,096`!
    let mut exact_axes = Vec::with_capacity(node.params.len());
    let mut total_exact = 1usize;
    let mut can_exhaust = true;
    for (i, p) in node.params.iter().enumerate() {
        if let Some(dom) = exact_domain_values(p, param_bounds[i]) {
            total_exact = total_exact.saturating_mul(dom.len());
            if total_exact > 4_096 {
                can_exhaust = false;
                break;
            }
            exact_axes.push(dom);
        } else {
            can_exhaust = false;
            break;
        }
    }

    if can_exhaust {
        let mut admissible_tested = 0usize;
        let mut incomplete = false;
        for row in 0..total_exact {
            let mut rest = row;
            let mut args: Vec<RuntimeValue> = Vec::with_capacity(exact_axes.len());
            for axis in exact_axes.iter().rev() {
                args.push(axis[rest % axis.len()].clone());
                rest /= axis.len();
            }
            args.reverse();
            let (outcome, _) =
                Vm::new(module, vm_cfg.clone(), None).eval_function_for_verify(node, args.clone());
            match outcome {
                FnEvalOutcome::PreRejected => {}
                FnEvalOutcome::Returned(_) => admissible_tested += 1,
                FnEvalOutcome::Failed(diag) => {
                    if undecided(&diag) {
                        // A resource limit leaves this input undecided. Keep looking
                        // for a concrete failure on the rest of the finite grid.
                        incomplete = true;
                        continue;
                    }
                    let cert = make_refuted_cert(&args, diag);
                    return AdversarialOutcome::Refuted(admissible_tested, cert);
                }
            }
        }
        if incomplete {
            return AdversarialOutcome::PassedSample(admissible_tested);
        }
        return AdversarialOutcome::ExhaustedAll(admissible_tested);
    }

    // 2. Construct deterministic adversarial boundary candidates + SplitMix64 guided samples
    let nested_trees: Vec<TypeBoundTree> =
        if opts.enabled_tactics.contains("tactic.tuple_bound_sampling") {
            extract_nested_fuzzer_bounds(module, node, param_bounds)
        } else {
            param_bounds
                .iter()
                .copied()
                .map(TypeBoundTree::from_scalar_opt)
                .collect()
        };

    let mut const_set = collect_i64_constants(node);
    for bt in &nested_trees {
        bt.collect_endpoints(&mut const_set);
    }
    let constants: Vec<i64> = const_set.into_iter().collect();

    let mut candidates: Vec<Vec<RuntimeValue>> = Vec::new();
    // Single-parameter i64 deterministic sweep of ALL extracted boundary constants first!
    if node.params.len() == 1 && node.params[0] == Type::I64 {
        let (lo, hi) = param_bounds[0].unwrap_or((i64::MIN, i64::MAX));
        for &c in &constants {
            if c >= lo && c <= hi {
                candidates.push(vec![RuntimeValue::I64(c)]);
            }
        }
        for small in 0..=30i64 {
            if small >= lo && small <= hi {
                candidates.push(vec![RuntimeValue::I64(small)]);
            }
        }
    }

    // Deterministic seed derived from node's content hash!
    let seed = u64::from_le_bytes(node.id.0[..8].try_into().unwrap());
    let mut sampler = Sampler {
        constants: &constants,
        rng: SplitMix64::new(seed),
        parts: 0,
    };
    let random = opts.max_cases.saturating_sub(candidates.len());
    // One sample is made at a time, since all of them together can be large.
    let samples = std::iter::repeat_with(|| {
        sampler.parts = 0;
        let params = node.params.iter().zip(nested_trees.iter());
        params
            .map(|(p, bt)| gen_value_with_bound_tree(p, bt, &mut sampler))
            .collect()
    });

    vm_cfg.max_text = MAX_SAMPLE_TEXT;
    let mut admissible_tested = 0usize;
    for args in candidates.into_iter().chain(samples.take(random)) {
        let (outcome, _) =
            Vm::new(module, vm_cfg.clone(), None).eval_function_for_verify(node, args.clone());
        match outcome {
            FnEvalOutcome::PreRejected => {}
            FnEvalOutcome::Returned(_) => admissible_tested += 1,
            FnEvalOutcome::Failed(diag) => {
                if undecided(&diag) {
                    continue;
                }
                let cert = make_refuted_cert(&args, diag);
                return AdversarialOutcome::Refuted(admissible_tested, cert);
            }
        }
    }
    AdversarialOutcome::PassedSample(admissible_tested)
}

fn make_refuted_cert(args: &[RuntimeValue], underlying: Diagnostic) -> VerificationCert {
    let cex_json: Vec<Value> = args.iter().map(RuntimeValue::to_json).collect();
    let code = underlying.code.clone();
    let wrapped = underlying
        .detail("counterexample", Value::Array(cex_json.clone()))
        .detail("verification", "refuted");
    VerificationCert::Refuted {
        failure_code: code,
        counterexample: cex_json,
        diagnostic: Box::new(wrapped),
    }
}

// ============================================================================
// Tier 2: Portable Canonical SMT-LIB 2.6 (`QF_BV`) Lowering & Solver Driver
// ============================================================================

/// Emits a standalone, standards-compliant SMT-LIB 2.6 (`QF_BV`) counterexample query
/// for acyclic `Bool`/`I64`/`Unit` functions. `unsat` proves totality & postcondition compliance;
/// `sat` produces a concrete 64-bit bitvector counterexample model!
/// Sound linear-time deductive totality proof for acyclic, pure, postcondition-free Flat-SSA functions
/// composed exclusively of total BAIFAI 2.0 primitives (wrapping/bitwise math, comparisons, mux/branch/match,
/// tuples/sums, option-returning string/byte/collection ops) and calls to already-`Proven` precondition-free callees.
fn try_prove_by_total_ssa_composition(node: &Node, module: &Module) -> bool {
    if node.kind != NodeKind::Fn
        || !node.effects.is_empty()
        || node.is_recursive()
        || node.dec.is_some()
        || node.pre.is_some()
        || node.post.is_some()
        || node.has_holes()
    {
        return false;
    }
    let Some(body) = &node.body else {
        return false;
    };
    if body.has_back_edge()
        || body
            .blocks
            .iter()
            .any(|b| b.is_loop || b.inv.is_some() || b.dec.is_some())
    {
        return false;
    }
    for b in &body.blocks {
        if matches!(b.term, Terminator::Trap(_)) {
            return false;
        }
        for inst in &b.insts {
            match &inst.op {
                InstOp::Add(_, _)
                | InstOp::Sub(_, _)
                | InstOp::Mul(_, _)
                | InstOp::Div(_, _)
                | InstOp::Mod(_, _)
                | InstOp::Neg(_)
                | InstOp::Assert(_)
                | InstOp::Hole { .. }
                | InstOp::Emit(_)
                | InstOp::ClockNow
                | InstOp::RandI64
                | InstOp::FsRead(_)
                | InstOp::NetCall(_, _)
                | InstOp::FsWrite(_, _, _)
                | InstOp::FsRename(_, _)
                | InstOp::FsRemove(_) => return false,
                InstOp::Call(target, _) => {
                    let CallTarget::Node(cid) = target else {
                        return false;
                    };
                    let Some(callee) = module.nodes.get(cid) else {
                        return false;
                    };
                    if !callee.effects.is_empty() || callee.pre.is_some() {
                        return false;
                    }
                    if !matches!(module.certs.get(cid), Some(VerificationCert::Proven { .. })) {
                        return false;
                    }
                }
                _ => {}
            }
        }
    }
    true
}

pub fn emit_smt2_for_node(module: &Module, node: &Node) -> Option<String> {
    if node.kind != NodeKind::Fn
        || node.is_recursive()
        || node.has_holes()
        || has_unmodeled_checks(node)
    {
        return None;
    }
    for p in &node.params {
        if !matches!(p, Type::I64 | Type::Bool | Type::Unit) {
            return None;
        }
    }
    if !matches!(node.return_type, Type::I64 | Type::Bool | Type::Unit) {
        return None;
    }
    let body = node.body.as_ref()?;
    for (_, r) in node.regions() {
        if r.has_back_edge() {
            return None;
        }
    }

    let mut out = String::new();
    let alias = module.primary_alias(&node.id).unwrap_or("anonymous");
    out.push_str(&format!(
        "; BAIFAI 2.0 QF_BV Verification Query for {alias} (#{})\n",
        node.id
    ));
    out.push_str("(set-logic QF_BV)\n");
    out.push_str("(set-option :produce-models true)\n");

    let mut param_syms = Vec::with_capacity(node.params.len());
    for (i, p) in node.params.iter().enumerate() {
        let sym = format!("p_{i}");
        match p {
            Type::I64 => out.push_str(&format!("(declare-const {sym} (_ BitVec 64))\n")),
            Type::Bool => out.push_str(&format!("(declare-const {sym} Bool)\n")),
            Type::Unit => out.push_str(&format!("(declare-const {sym} Bool)\n")),
            _ => return None,
        }
        param_syms.push(sym);
    }

    let precondition = if let Some(pre) = &node.pre {
        Some(lower_region_smt2(
            "pre",
            pre,
            node,
            module,
            &param_syms,
            None,
            &mut out,
        )?)
    } else {
        None
    };

    let (body_ret, mut bad_conditions) =
        lower_region_smt2("body", body, node, module, &param_syms, None, &mut out)?;

    if let Some(post) = &node.post {
        let (post_ret, post_traps) = lower_region_smt2(
            "post",
            post,
            node,
            module,
            &param_syms,
            Some(&body_ret),
            &mut out,
        )?;
        bad_conditions.extend(post_traps);
        bad_conditions.push(format!("(not {post_ret})"));
    }

    let disjunction = |mut terms: Vec<String>| match terms.len() {
        0 => "false".to_owned(),
        1 => terms.pop().unwrap(),
        _ => format!("(or {})", terms.join(" ")),
    };
    let mut violation = disjunction(bad_conditions);
    if let Some((pre_ret, mut pre_traps)) = precondition {
        // A failed evaluation of pre is itself a counterexample. Only the
        // body and postcondition are conditional on a successful true result.
        pre_traps.push(format!("(and {pre_ret} {violation})"));
        violation = disjunction(pre_traps);
    }
    out.push_str(&format!("(assert {violation})\n"));

    out.push_str("(check-sat)\n");
    if !param_syms.is_empty() {
        out.push_str(&format!("(get-value ({}))\n", param_syms.join(" ")));
    }
    Some(out)
}

fn smt_sort(ty: &Type) -> Option<&'static str> {
    match ty {
        Type::I64 => Some("(_ BitVec 64)"),
        Type::Bool | Type::Unit => Some("Bool"),
        _ => None,
    }
}

fn bv64_hex(n: i64) -> String {
    format!("#x{:016x}", n as u64)
}

fn lower_region_smt2(
    prefix: &str,
    region: &Region,
    node: &Node,
    module: &Module,
    param_syms: &[String],
    ret_sym: Option<&str>,
    out: &mut String,
) -> Option<(String, Vec<String>)> {
    let allow_ret = ret_sym.is_some();
    let reg_types = crate::check::infer_region_types(node, module, region, allow_ret);
    let n_blocks = region.blocks.len();

    // Active block reachability predicates `reach_b0, reach_b1, ...`
    // Incoming edges collected in topological block order `0..n_blocks`.
    let mut incoming: Vec<Vec<(usize, String, Vec<String>)>> = vec![Vec::new(); n_blocks];
    let mut reach_syms = Vec::with_capacity(n_blocks);
    let mut bp_syms: Vec<Vec<String>> = vec![Vec::new(); n_blocks];
    let mut reg_syms: BTreeMap<u32, String> = BTreeMap::new();
    let mut traps: Vec<String> = Vec::new();
    let mut ret_cases: Vec<(String, String)> = Vec::new();

    let op_expr = |op: &Operand,
                   cur_b: usize,
                   bp_syms: &[Vec<String>],
                   reg_syms: &BTreeMap<u32, String>|
     -> Option<String> {
        match op {
            Operand::Unit => Some("true".to_owned()),
            Operand::Bool(b) => Some(b.to_string()),
            Operand::I64(n) => Some(bv64_hex(*n)),
            Operand::Param(i) => param_syms.get(*i as usize).cloned(),
            Operand::Ret => ret_sym.map(str::to_owned),
            Operand::BlockParam(i) => bp_syms[cur_b].get(*i as usize).cloned(),
            Operand::Reg(r) => reg_syms.get(r).cloned(),
        }
    };

    for (b_idx, block) in region.blocks.iter().enumerate() {
        let reach = format!("{prefix}_reach_b{b_idx}");
        if b_idx == 0 {
            out.push_str(&format!("(define-fun {reach} () Bool true)\n"));
        } else if incoming[b_idx].is_empty() {
            out.push_str(&format!("(define-fun {reach} () Bool false)\n"));
        } else {
            let conds: Vec<&str> = incoming[b_idx].iter().map(|(_, c, _)| c.as_str()).collect();
            let disj = if conds.len() == 1 {
                conds[0].to_owned()
            } else {
                format!("(or {})", conds.join(" "))
            };
            out.push_str(&format!("(define-fun {reach} () Bool {disj})\n"));
        }

        // Block parameters via `ite` mux across incoming topological edges
        for (p_idx, p_ty) in block.params.iter().enumerate() {
            let sort = smt_sort(p_ty)?;
            let bps = format!("{prefix}_b{b_idx}_p{p_idx}");
            let default_lit = if *p_ty == Type::I64 {
                bv64_hex(0)
            } else {
                "false".to_owned()
            };
            let mut expr = default_lit;
            for (_, edge_cond, edge_args) in incoming[b_idx].iter().rev() {
                let val = &edge_args[p_idx];
                expr = format!("(ite {edge_cond} {val} {expr})");
            }
            out.push_str(&format!("(define-fun {bps} () {sort} {expr})\n"));
            bp_syms[b_idx].push(bps);
        }

        // Lower instructions
        for inst in &block.insts {
            let rty = reg_types.get(&inst.dst)?;
            let sort = smt_sort(rty)?;
            let rsym = format!("{prefix}_r{}", inst.dst);
            let expr = match &inst.op {
                InstOp::Copy(a) => op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                InstOp::Add(a, b) => {
                    let ea = op_expr(a, b_idx, &bp_syms, &reg_syms)?;
                    let eb = op_expr(b, b_idx, &bp_syms, &reg_syms)?;
                    let sum = format!("(bvadd {ea} {eb})");
                    let ovf = format!(
                        "(and {reach} (= ((_ extract 63 63) {ea}) ((_ extract 63 63) {eb})) (distinct ((_ extract 63 63) {ea}) ((_ extract 63 63) {sum})))"
                    );
                    traps.push(ovf);
                    sum
                }
                InstOp::Sub(a, b) => {
                    let ea = op_expr(a, b_idx, &bp_syms, &reg_syms)?;
                    let eb = op_expr(b, b_idx, &bp_syms, &reg_syms)?;
                    let diff = format!("(bvsub {ea} {eb})");
                    let ovf = format!(
                        "(and {reach} (distinct ((_ extract 63 63) {ea}) ((_ extract 63 63) {eb})) (distinct ((_ extract 63 63) {ea}) ((_ extract 63 63) {diff})))"
                    );
                    traps.push(ovf);
                    diff
                }
                InstOp::Mul(a, b) => {
                    let ea = op_expr(a, b_idx, &bp_syms, &reg_syms)?;
                    let eb = op_expr(b, b_idx, &bp_syms, &reg_syms)?;
                    let p128 =
                        format!("(bvmul ((_ sign_extend 64) {ea}) ((_ sign_extend 64) {eb}))");
                    let ovf = format!(
                        "(and {reach} (distinct {p128} ((_ sign_extend 64) ((_ extract 63 0) {p128}))))"
                    );
                    traps.push(ovf);
                    format!("(bvmul {ea} {eb})")
                }
                InstOp::Neg(a) => {
                    let ea = op_expr(a, b_idx, &bp_syms, &reg_syms)?;
                    traps.push(format!("(and {reach} (= {ea} #x8000000000000000))"));
                    format!("(bvneg {ea})")
                }
                InstOp::Div(a, b) | InstOp::Mod(a, b) => {
                    let ea = op_expr(a, b_idx, &bp_syms, &reg_syms)?;
                    let eb = op_expr(b, b_idx, &bp_syms, &reg_syms)?;
                    traps.push(format!(
                        "(and {reach} (or (= {eb} #x0000000000000000) (and (= {ea} #x8000000000000000) (= {eb} #xffffffffffffffff))))"
                    ));
                    let safe_b =
                        format!("(ite (= {eb} #x0000000000000000) #x0000000000000001 {eb})");
                    if matches!(inst.op, InstOp::Div(_, _)) {
                        format!("(bvsdiv {ea} {safe_b})")
                    } else {
                        format!("(bvsrem {ea} {safe_b})")
                    }
                }
                InstOp::WAdd(a, b) => format!(
                    "(bvadd {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::WSub(a, b) => format!(
                    "(bvsub {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::WMul(a, b) => format!(
                    "(bvmul {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::BitAnd(a, b) => format!(
                    "(bvand {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::BitOr(a, b) => format!(
                    "(bvor {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::BitXor(a, b) => format!(
                    "(bvxor {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Shl(a, b) => format!(
                    "(bvshl {} (bvand {} #x000000000000003f))",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Shr(a, b) => format!(
                    "(bvashr {} (bvand {} #x000000000000003f))",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::UShr(a, b) => format!(
                    "(bvlshr {} (bvand {} #x000000000000003f))",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Eq(a, b) => format!(
                    "(= {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Ne(a, b) => format!(
                    "(distinct {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Lt(a, b) => format!(
                    "(bvslt {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Le(a, b) => format!(
                    "(bvsle {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Gt(a, b) => format!(
                    "(bvsgt {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Ge(a, b) => format!(
                    "(bvsge {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Not(a) => format!("(not {})", op_expr(a, b_idx, &bp_syms, &reg_syms)?),
                InstOp::And(a, b) => format!(
                    "(and {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Or(a, b) => format!(
                    "(or {} {})",
                    op_expr(a, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(b, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Sel(c, t, f) => format!(
                    "(ite {} {} {})",
                    op_expr(c, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(t, b_idx, &bp_syms, &reg_syms)?,
                    op_expr(f, b_idx, &bp_syms, &reg_syms)?
                ),
                InstOp::Call(CallTarget::Node(callee_id), args) => {
                    let callee = module.nodes.get(callee_id)?;
                    if callee.is_recursive() || callee.has_holes() || has_unmodeled_checks(callee) {
                        return None;
                    }
                    let mut arg_exprs = Vec::with_capacity(args.len());
                    for arg in args {
                        arg_exprs.push(op_expr(arg, b_idx, &bp_syms, &reg_syms)?);
                    }
                    let call_tag = format!("{prefix}_call_b{b_idx}_r{}", inst.dst);
                    if let Some(c_pre) = &callee.pre {
                        let (c_pre_ret, c_pre_traps) = lower_region_smt2(
                            &format!("{call_tag}_pre"),
                            c_pre,
                            callee,
                            module,
                            &arg_exprs,
                            None,
                            out,
                        )?;
                        for ct in c_pre_traps {
                            traps.push(format!("(and {reach} {ct})"));
                        }
                        traps.push(format!("(and {reach} (not {c_pre_ret}))"));
                    }
                    // A postcondition is an obligation. Assuming it holds on a
                    // rejected call would hide a precondition violation.
                    let (result, body_traps) = lower_region_smt2(
                        &format!("{call_tag}_body"),
                        callee.body.as_ref()?,
                        callee,
                        module,
                        &arg_exprs,
                        None,
                        out,
                    )?;
                    for ct in body_traps {
                        traps.push(format!("(and {reach} {ct})"));
                    }
                    if let Some(c_post) = &callee.post {
                        let (c_post_ret, post_traps) = lower_region_smt2(
                            &format!("{call_tag}_post"),
                            c_post,
                            callee,
                            module,
                            &arg_exprs,
                            Some(&result),
                            out,
                        )?;
                        for ct in post_traps {
                            traps.push(format!("(and {reach} {ct})"));
                        }
                        traps.push(format!("(and {reach} (not {c_post_ret}))"));
                    }
                    result
                }
                _ => return None,
            };
            out.push_str(&format!("(define-fun {rsym} () {sort} {expr})\n"));
            reg_syms.insert(inst.dst, rsym);
        }

        // Lower terminator (forward DAG edges `dst > b_idx`)
        match &block.term {
            Terminator::Ret(op) => {
                let val = op_expr(op, b_idx, &bp_syms, &reg_syms)?;
                ret_cases.push((reach.clone(), val));
            }
            Terminator::Trap(_) => {
                traps.push(reach.clone());
            }
            Terminator::Jmp(t) => {
                let dst = t.block as usize;
                if dst <= b_idx {
                    return None;
                }
                let mut eargs = Vec::with_capacity(t.args.len());
                for a in &t.args {
                    eargs.push(op_expr(a, b_idx, &bp_syms, &reg_syms)?);
                }
                incoming[dst].push((b_idx, reach.clone(), eargs));
            }
            Terminator::Br {
                cond,
                then_target,
                else_target,
            } => {
                let t_dst = then_target.block as usize;
                let e_dst = else_target.block as usize;
                if t_dst <= b_idx || e_dst <= b_idx {
                    return None;
                }
                let c_expr = op_expr(cond, b_idx, &bp_syms, &reg_syms)?;
                let mut t_args = Vec::with_capacity(then_target.args.len());
                for a in &then_target.args {
                    t_args.push(op_expr(a, b_idx, &bp_syms, &reg_syms)?);
                }
                let mut e_args = Vec::with_capacity(else_target.args.len());
                for a in &else_target.args {
                    e_args.push(op_expr(a, b_idx, &bp_syms, &reg_syms)?);
                }
                incoming[t_dst].push((b_idx, format!("(and {reach} {c_expr})"), t_args));
                incoming[e_dst].push((b_idx, format!("(and {reach} (not {c_expr}))"), e_args));
            }
            Terminator::Match { .. } => return None,
        }

        reach_syms.push(reach);
    }

    let ret_ty = if ret_sym.is_some()
        || prefix == "pre"
        || prefix.ends_with("_pre")
        || prefix.ends_with("_post")
    {
        Type::Bool
    } else if prefix == "dec" {
        Type::I64
    } else {
        node.return_type.clone()
    };
    let ret_sort = smt_sort(&ret_ty)?;
    let default_ret = if ret_ty == Type::I64 {
        bv64_hex(0)
    } else {
        "false".to_owned()
    };
    let mut ret_expr = default_ret;
    for (rcond, rval) in ret_cases.iter().rev() {
        ret_expr = format!("(ite {rcond} {rval} {ret_expr})");
    }
    let final_ret_sym = format!("{prefix}_result");
    out.push_str(&format!(
        "(define-fun {final_ret_sym} () {ret_sort} {ret_expr})\n"
    ));

    Some((final_ret_sym, traps))
}

fn start_solver(program: &str) -> std::io::Result<std::process::Child> {
    let mut cmd = Command::new(program);
    if program.contains("z3") {
        cmd.arg("-in");
    } else if program.contains("cvc5") {
        cmd.arg("--lang=smt2");
    }
    let (stdin, stdout) = (Stdio::piped(), Stdio::piped());
    cmd.stdin(stdin)
        .stdout(stdout)
        .stderr(Stdio::null())
        .spawn()
}

/// Asks the solver a question with a known answer, so that a program that can't be started, or that
/// is no solver, doesn't pass for one that found nothing.
pub fn check_solver(program: &str) -> Result<(), Diagnostic> {
    let refuse = |why: String| {
        let message = format!("the solver '{program}' can't be used: {why}");
        Diagnostic::error("E_UNAVAILABLE", message)
    };
    let mut child = start_solver(program).map_err(|e| refuse(e.to_string()))?;
    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(b"(set-logic QF_BV)\n(check-sat)\n");
    }
    let output = child
        .wait_with_output()
        .map_err(|e| refuse(e.to_string()))?;
    let said = String::from_utf8_lossy(&output.stdout);
    let first = said.lines().next().unwrap_or_default().trim();
    if first == "sat" {
        return Ok(());
    }
    let said: String = first.chars().take(80).collect();
    Err(refuse(format!(
        "it answered '{said}' to a query that is 'sat'"
    )))
}

/// The refutation of a function by the input that a solver proposes, if it really fails there.
fn solver_counterexample(
    module: &Module,
    node: &Node,
    solver_bin: &str,
    query: &str,
    opts: &VerifyOptions,
) -> Option<VerificationCert> {
    let mut child = start_solver(solver_bin).ok()?;

    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(query.as_bytes());
    }
    let output = child.wait_with_output().ok()?;
    let stdout = String::from_utf8_lossy(&output.stdout);
    let first_line = stdout.lines().next()?.trim();

    if first_line == "sat" {
        let args = parse_smt_model_args(&stdout, &node.params)?;
        let mut vm_cfg = VmConfig::pure_default();
        vm_cfg.max_steps = opts.max_steps_per_case;
        vm_cfg.max_text = MAX_SAMPLE_TEXT;
        let (outcome, _) =
            Vm::new(module, vm_cfg, None).eval_function_for_verify(node, args.clone());
        match outcome {
            FnEvalOutcome::Failed(diag) if !undecided(&diag) => {
                return Some(make_refuted_cert(&args, diag));
            }
            _ => {}
        }
    }
    None
}

fn parse_smt_model_args(stdout: &str, params: &[Type]) -> Option<Vec<RuntimeValue>> {
    let mut out = Vec::with_capacity(params.len());
    for (i, ty) in params.iter().enumerate() {
        let needle = format!("(p_{i} ");
        let pos = stdout.find(&needle)?;
        let tail = &stdout[pos + needle.len()..];
        let end = tail.find(')')?;
        let raw = tail[..end].trim();
        let val = match ty {
            Type::Unit => RuntimeValue::Unit,
            Type::Bool => RuntimeValue::Bool(raw == "true"),
            Type::I64 => {
                if let Some(hex) = raw.strip_prefix("#x") {
                    let u = u64::from_str_radix(hex, 16).ok()?;
                    RuntimeValue::I64(u as i64)
                } else {
                    let bin = raw.strip_prefix("#b")?;
                    let u = u64::from_str_radix(bin, 2).ok()?;
                    RuntimeValue::I64(u as i64)
                }
            }
            _ => return None,
        };
        out.push(val);
    }
    Some(out)
}

/// Converts a verification report containing any `Refuted` certificate into structured diagnostics.
pub fn refuted_diagnostics(reports: &[NodeVerifyReport]) -> Vec<Diagnostic> {
    let mut out = Vec::new();
    for r in reports {
        if let VerificationCert::Refuted {
            failure_code,
            counterexample,
            diagnostic,
        } = &r.certificate
        {
            let mut d = (**diagnostic).clone();
            if failure_code == E_PRE_UNSAT {
                // There is no input to show. Keep the code that names the mistake.
                d.node_id = Some(r.node_id.clone());
                d.alias.clone_from(&r.alias);
                out.push(d);
                continue;
            }
            d.code = "E_COUNTEREXAMPLE".to_owned();
            d.details
                .insert("underlying_code".to_owned(), json!(failure_code));
            d.details
                .insert("counterexample".to_owned(), json!(counterexample));
            out.push(d);
        }
    }
    out
}

// ============================================================================
// Evolvable Verifier Tactic Gene: `tactic.tuple_scalarize`
// Flattens structural `Tuple` values into scalar SSA wires and modularly inlines
// non-recursive pure callees (verifying all callee preconditions & traps via DBM).
// ============================================================================

#[derive(Clone, Debug)]
enum FlatVal {
    Scalar(Operand),
    Tuple(Vec<FlatVal>),
    /// Placeholder used ONLY during approximate fuzzer `pre` interval extraction for `List`/`Map`/`Sum`.
    Opaque,
}

fn flatten_type_leaves(ty: &Type, out: &mut Vec<Type>) -> bool {
    match ty.canonicalize() {
        Type::Unit | Type::Bool | Type::I64 => {
            out.push(ty.canonicalize());
            true
        }
        Type::Tuple(items) => items.iter().all(|t| flatten_type_leaves(t, out)),
        _ => false,
    }
}

fn build_param_flat_val(ty: &Type, cursor: &mut u32) -> Option<FlatVal> {
    match ty.canonicalize() {
        Type::Unit | Type::Bool | Type::I64 => {
            let p = Operand::Param(*cursor);
            *cursor += 1;
            Some(FlatVal::Scalar(p))
        }
        Type::Tuple(items) => {
            let mut fields = Vec::with_capacity(items.len());
            for item in &items {
                fields.push(build_param_flat_val(item, cursor)?);
            }
            Some(FlatVal::Tuple(fields))
        }
        _ => None,
    }
}

struct ScalarBuilder<'a> {
    module: &'a Module,
    next_reg: u32,
    insts: Vec<crate::ir::Inst>,
    obligations: Vec<Operand>,
    allow_opaque_approx: bool,
}

impl<'a> ScalarBuilder<'a> {
    fn new(module: &'a Module) -> Self {
        Self {
            module,
            next_reg: 0,
            insts: Vec::new(),
            obligations: Vec::new(),
            allow_opaque_approx: false,
        }
    }

    fn new_fuzzer_approx(module: &'a Module) -> Self {
        Self {
            module,
            next_reg: 0,
            insts: Vec::new(),
            obligations: Vec::new(),
            allow_opaque_approx: true,
        }
    }

    fn emit(&mut self, op: InstOp) -> Operand {
        let dst = self.next_reg;
        self.next_reg += 1;
        self.insts.push(crate::ir::Inst { dst, op });
        Operand::Reg(dst)
    }

    fn eval_region_flat(
        &mut self,
        region: &Region,
        params: &[FlatVal],
        ret_binding: Option<&FlatVal>,
        record_callee_obligations: bool,
        depth: usize,
    ) -> Option<FlatVal> {
        if depth > 6 || region.has_back_edge() || region.has_holes() {
            return None;
        }
        // Support 1-block straight-line regions AND constant-folded multi-block DAGs (like `vec3.in_bounds`!)
        let mut cur_block = 0usize;
        let mut reg_env: BTreeMap<u32, FlatVal> = BTreeMap::new();
        let mut block_params: Vec<FlatVal> = Vec::new();

        let lookup_op = |op: &Operand,
                         params: &[FlatVal],
                         ret_b: Option<&FlatVal>,
                         bps: &[FlatVal],
                         regs: &BTreeMap<u32, FlatVal>|
         -> Option<FlatVal> {
            match op {
                Operand::Unit => Some(FlatVal::Scalar(Operand::Unit)),
                Operand::Bool(b) => Some(FlatVal::Scalar(Operand::Bool(*b))),
                Operand::I64(n) => Some(FlatVal::Scalar(Operand::I64(*n))),
                Operand::Param(i) => params.get(*i as usize).cloned(),
                Operand::Ret => ret_b.cloned(),
                Operand::BlockParam(i) => bps.get(*i as usize).cloned(),
                Operand::Reg(r) => regs.get(r).cloned(),
            }
        };

        for _step in 0..16 {
            let block = region.blocks.get(cur_block)?;
            for inst in &block.insts {
                let fv = self.lower_inst(
                    &inst.op,
                    params,
                    ret_binding,
                    &block_params,
                    &reg_env,
                    record_callee_obligations,
                    depth,
                )?;
                reg_env.insert(inst.dst, fv);
            }
            match &block.term {
                Terminator::Ret(op) => {
                    return lookup_op(op, params, ret_binding, &block_params, &reg_env);
                }
                Terminator::Jmp(t) => {
                    let mut next_bp = Vec::with_capacity(t.args.len());
                    for a in &t.args {
                        next_bp.push(lookup_op(a, params, ret_binding, &block_params, &reg_env)?);
                    }
                    block_params = next_bp;
                    cur_block = t.block as usize;
                }
                Terminator::Br {
                    cond,
                    then_target,
                    else_target,
                } => {
                    let FlatVal::Scalar(c_op) =
                        lookup_op(cond, params, ret_binding, &block_params, &reg_env)?
                    else {
                        return None;
                    };
                    // Constant-fold statically known branch condition (e.g., `vec3.in_bounds(v, 1073741824)`)
                    if let Some(known) = self.try_const_bool(&c_op) {
                        let chosen = if known { then_target } else { else_target };
                        let mut next_bp = Vec::with_capacity(chosen.args.len());
                        for a in &chosen.args {
                            next_bp.push(lookup_op(
                                a,
                                params,
                                ret_binding,
                                &block_params,
                                &reg_env,
                            )?);
                        }
                        block_params = next_bp;
                        cur_block = chosen.block as usize;
                    } else if then_target.args.is_empty()
                        && else_target.args.is_empty()
                        && matches!(
                            region
                                .blocks
                                .get(then_target.block as usize)
                                .map(|b| &b.term),
                            Some(Terminator::Ret(_))
                        )
                        && matches!(
                            region
                                .blocks
                                .get(else_target.block as usize)
                                .map(|b| &b.term),
                            Some(Terminator::Ret(_))
                        )
                    {
                        // Diamond 2-leaf return branch: evaluate pure leaves and mux with `sel`!
                        // Only safe when leaf blocks contain no potentially-trapping instructions,
                        // OR when we guard leaf instructions. Allow pure non-trapping leaf blocks!
                        let tb = &region.blocks[then_target.block as usize];
                        let eb = &region.blocks[else_target.block as usize];
                        if !Self::block_is_trap_free(tb) || !Self::block_is_trap_free(eb) {
                            return None;
                        }
                        for i in &tb.insts {
                            let fv = self.lower_inst(
                                &i.op,
                                params,
                                ret_binding,
                                &[],
                                &reg_env,
                                record_callee_obligations,
                                depth,
                            )?;
                            reg_env.insert(i.dst, fv);
                        }
                        for i in &eb.insts {
                            let fv = self.lower_inst(
                                &i.op,
                                params,
                                ret_binding,
                                &[],
                                &reg_env,
                                record_callee_obligations,
                                depth,
                            )?;
                            reg_env.insert(i.dst, fv);
                        }
                        let Terminator::Ret(t_op) = &tb.term else {
                            unreachable!()
                        };
                        let Terminator::Ret(e_op) = &eb.term else {
                            unreachable!()
                        };
                        let tv = lookup_op(t_op, params, ret_binding, &[], &reg_env)?;
                        let ev = lookup_op(e_op, params, ret_binding, &[], &reg_env)?;
                        return self.mux_flat(&c_op, &tv, &ev);
                    } else {
                        return None;
                    }
                }
                _ => return None,
            }
        }
        None
    }

    fn block_is_trap_free(b: &crate::ir::Block) -> bool {
        b.insts.iter().all(|i| {
            !matches!(
                i.op,
                InstOp::Add(_, _)
                    | InstOp::Sub(_, _)
                    | InstOp::Mul(_, _)
                    | InstOp::Div(_, _)
                    | InstOp::Mod(_, _)
                    | InstOp::Neg(_)
                    | InstOp::Call(_, _)
            )
        })
    }

    fn try_const_i64(&self, op: &Operand) -> Option<i64> {
        match op {
            Operand::I64(n) => Some(*n),
            Operand::Reg(r) => {
                let inst = self.insts.get(*r as usize)?;
                match &inst.op {
                    InstOp::Copy(a) => self.try_const_i64(a),
                    InstOp::Neg(a) => self.try_const_i64(a)?.checked_neg(),
                    _ => None,
                }
            }
            _ => None,
        }
    }

    fn try_const_bool(&self, op: &Operand) -> Option<bool> {
        match op {
            Operand::Bool(b) => Some(*b),
            Operand::Reg(r) => {
                let inst = self.insts.get(*r as usize)?;
                match &inst.op {
                    InstOp::Copy(a) => self.try_const_bool(a),
                    InstOp::Not(a) => Some(!self.try_const_bool(a)?),
                    InstOp::And(a, b) => Some(self.try_const_bool(a)? && self.try_const_bool(b)?),
                    InstOp::Or(a, b) => Some(self.try_const_bool(a)? || self.try_const_bool(b)?),
                    InstOp::Gt(a, b) => Some(self.try_const_i64(a)? > self.try_const_i64(b)?),
                    InstOp::Ge(a, b) => Some(self.try_const_i64(a)? >= self.try_const_i64(b)?),
                    InstOp::Lt(a, b) => Some(self.try_const_i64(a)? < self.try_const_i64(b)?),
                    InstOp::Le(a, b) => Some(self.try_const_i64(a)? <= self.try_const_i64(b)?),
                    InstOp::Eq(a, b) => Some(self.try_const_i64(a)? == self.try_const_i64(b)?),
                    _ => None,
                }
            }
            _ => None,
        }
    }

    fn mux_flat(&mut self, cond: &Operand, t: &FlatVal, f: &FlatVal) -> Option<FlatVal> {
        match (t, f) {
            (FlatVal::Scalar(a), FlatVal::Scalar(b)) => Some(FlatVal::Scalar(
                self.emit(InstOp::Sel(cond.clone(), a.clone(), b.clone())),
            )),
            (FlatVal::Tuple(xs), FlatVal::Tuple(ys)) if xs.len() == ys.len() => {
                let mut out = Vec::with_capacity(xs.len());
                for (x, y) in xs.iter().zip(ys.iter()) {
                    out.push(self.mux_flat(cond, x, y)?);
                }
                Some(FlatVal::Tuple(out))
            }
            _ => None,
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn lower_inst(
        &mut self,
        op: &InstOp,
        params: &[FlatVal],
        ret_b: Option<&FlatVal>,
        bps: &[FlatVal],
        regs: &BTreeMap<u32, FlatVal>,
        record_callee_obligations: bool,
        depth: usize,
    ) -> Option<FlatVal> {
        let get_fv = |o: &Operand| -> Option<FlatVal> {
            match o {
                Operand::Unit => Some(FlatVal::Scalar(Operand::Unit)),
                Operand::Bool(b) => Some(FlatVal::Scalar(Operand::Bool(*b))),
                Operand::I64(n) => Some(FlatVal::Scalar(Operand::I64(*n))),
                Operand::Param(i) => params.get(*i as usize).cloned(),
                Operand::Ret => ret_b.cloned(),
                Operand::BlockParam(i) => bps.get(*i as usize).cloned(),
                Operand::Reg(r) => regs.get(r).cloned(),
            }
        };
        let get_sc = |o: &Operand| -> Option<Operand> {
            match get_fv(o)? {
                FlatVal::Scalar(s) => Some(s),
                FlatVal::Tuple(_) | FlatVal::Opaque => None,
            }
        };

        match op {
            InstOp::Copy(a) => get_fv(a),
            InstOp::Tup(ops) => {
                let mut items = Vec::with_capacity(ops.len());
                for o in ops {
                    items.push(get_fv(o)?);
                }
                Some(FlatVal::Tuple(items))
            }
            InstOp::Proj(idx, tup_op) => match get_fv(tup_op)? {
                FlatVal::Tuple(mut items) => {
                    let i = *idx as usize;
                    (i < items.len()).then(|| items.swap_remove(i))
                }
                FlatVal::Scalar(_) | FlatVal::Opaque => None,
            },
            InstOp::Sel(c, t, f) => {
                let cs = get_sc(c)?;
                let tv = get_fv(t)?;
                let fv = get_fv(f)?;
                self.mux_flat(&cs, &tv, &fv)
            }
            InstOp::Add(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Add(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Sub(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Sub(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Mul(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Mul(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Div(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Div(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Mod(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Mod(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Neg(a) => Some(FlatVal::Scalar(self.emit(InstOp::Neg(get_sc(a)?)))),
            InstOp::WAdd(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::WAdd(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::WSub(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::WSub(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::WMul(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::WMul(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::BitAnd(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::BitAnd(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::BitOr(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::BitOr(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::BitXor(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::BitXor(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Shl(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Shl(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Shr(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Shr(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::UShr(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::UShr(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Lt(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Lt(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Le(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Le(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Gt(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Gt(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Ge(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Ge(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Eq(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Eq(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Ne(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Ne(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Not(a) => Some(FlatVal::Scalar(self.emit(InstOp::Not(get_sc(a)?)))),
            InstOp::And(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::And(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Or(a, b) => Some(FlatVal::Scalar(
                self.emit(InstOp::Or(get_sc(a)?, get_sc(b)?)),
            )),
            InstOp::Call(CallTarget::Node(cid), args) => {
                let callee = self.module.nodes.get(cid)?;
                let mut f_args = Vec::with_capacity(args.len());
                let mut has_opaque = false;
                for a in args {
                    let fv = get_fv(a)?;
                    if matches!(fv, FlatVal::Opaque) {
                        has_opaque = true;
                    }
                    f_args.push(fv);
                }
                if has_opaque {
                    if self.allow_opaque_approx && callee.return_type == Type::Bool {
                        return Some(FlatVal::Scalar(Operand::Bool(true)));
                    }
                    return None;
                }
                if callee.is_recursive()
                    || !callee.effects.is_empty()
                    || has_unmodeled_checks(callee)
                    || may_break_own_post(self.module, callee)
                {
                    if self.allow_opaque_approx && callee.return_type == Type::Bool {
                        return Some(FlatVal::Scalar(Operand::Bool(true)));
                    }
                    return None;
                }
                if record_callee_obligations {
                    if let Some(c_pre) = &callee.pre {
                        let FlatVal::Scalar(pre_ok) =
                            self.eval_region_flat(c_pre, &f_args, None, true, depth + 1)?
                        else {
                            return None;
                        };
                        self.obligations.push(pre_ok);
                    }
                }
                let c_body = callee.body.as_ref()?;
                self.eval_region_flat(c_body, &f_args, None, record_callee_obligations, depth + 1)
            }
            _ => None,
        }
    }
}

fn try_prove_with_tuple_scalarize_tactic(node: &Node, module: &Module, _depth: usize) -> Proof {
    if node.is_recursive()
        || !node.effects.is_empty()
        || node.has_holes()
        || has_unmodeled_checks(node)
    {
        return Proof::Unproven;
    }
    let mut flat_params = Vec::new();
    let mut param_fvs = Vec::with_capacity(node.params.len());
    let mut cursor = 0u32;
    for p in &node.params {
        if !flatten_type_leaves(p, &mut flat_params) {
            return Proof::Unproven;
        }
        let Some(fv) = build_param_flat_val(p, &mut cursor) else {
            return Proof::Unproven;
        };
        param_fvs.push(fv);
    }
    let mut ret_leaves = Vec::new();
    if !flatten_type_leaves(&node.return_type, &mut ret_leaves) {
        return Proof::Unproven;
    }

    // 1. Flatten `pre`
    let flat_pre = if let Some(pre) = &node.pre {
        let mut pb = ScalarBuilder::new(module);
        let Some(FlatVal::Scalar(pre_ret)) = pb.eval_region_flat(pre, &param_fvs, None, true, 0)
        else {
            return Proof::Unproven;
        };
        for obligation in std::mem::take(&mut pb.obligations) {
            pb.emit(InstOp::Assert(obligation));
        }
        Some(Region {
            blocks: vec![crate::ir::Block {
                params: vec![],
                is_loop: false,
                inv: None,
                dec: None,
                insts: pb.insts,
                term: Terminator::Ret(pre_ret),
            }],
        })
    } else {
        None
    };

    // 2. Flatten `body` (collecting all inlined callee `pre` obligations!) and inline `post`!
    let Some(body) = &node.body else {
        return Proof::Unproven;
    };
    let mut bb = ScalarBuilder::new(module);
    let Some(body_fv) = bb.eval_region_flat(body, &param_fvs, None, true, 0) else {
        return Proof::Unproven;
    };
    if let Some(post) = &node.post {
        let Some(FlatVal::Scalar(post_ok)) =
            bb.eval_region_flat(post, &param_fvs, Some(&body_fv), true, 0)
        else {
            return Proof::Unproven;
        };
        bb.obligations.push(post_ok);
    }

    let obligations = std::mem::take(&mut bb.obligations);
    let final_bool = if obligations.is_empty() {
        Operand::Bool(true)
    } else {
        let mut acc = obligations[0].clone();
        for ob in &obligations[1..] {
            acc = bb.emit(InstOp::And(acc, ob.clone()));
        }
        acc
    };

    let flat_body = Region {
        blocks: vec![crate::ir::Block {
            params: vec![],
            is_loop: false,
            inv: None,
            dec: None,
            insts: bb.insts,
            term: Terminator::Ret(final_bool),
        }],
    };
    let flat_post = Region {
        blocks: vec![crate::ir::Block {
            params: vec![],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![],
            term: Terminator::Ret(Operand::Ret),
        }],
    };

    let synthetic_node = Node {
        id: node.id,
        kind: NodeKind::Fn,
        params: flat_params,
        return_type: Type::Bool,
        effects: Default::default(),
        dec: None,
        pre: flat_pre,
        post: Some(flat_post),
        body: Some(flat_body),
        mocks: Default::default(),
        scc_members: vec![],
    };

    try_prove_with_dbm(&synthetic_node)
}

fn build_bound_tree_from_leaves(
    ty: &Type,
    leaf_bounds: &[Option<(i64, i64)>],
    cursor: &mut usize,
) -> TypeBoundTree {
    match ty.canonicalize() {
        Type::Unit | Type::Bool => {
            *cursor += 1;
            TypeBoundTree::Any
        }
        Type::I64 => {
            let b = leaf_bounds.get(*cursor).copied().flatten();
            *cursor += 1;
            TypeBoundTree::I64(b)
        }
        Type::Tuple(items) => TypeBoundTree::Tuple(
            items
                .iter()
                .map(|it| build_bound_tree_from_leaves(it, leaf_bounds, cursor))
                .collect(),
        ),
        _ => TypeBoundTree::Any,
    }
}

/// Extracts nested `Tuple` and `List(Tuple)` interval bounds from `node.pre` (inlining pure
/// validators like `vec3.in_bounds` and `rt.sphere_valid`) so Tier-1C fuzzing never starves
/// (`0 cases`) on compound 3D/numeric parameters (Ray-Tracer Feedback #2).
fn extract_nested_fuzzer_bounds(
    module: &Module,
    node: &Node,
    scalar_fallback: &[Option<(i64, i64)>],
) -> Vec<TypeBoundTree> {
    let fallback = || -> Vec<TypeBoundTree> {
        scalar_fallback
            .iter()
            .copied()
            .map(TypeBoundTree::from_scalar_opt)
            .collect()
    };

    let mut flat_params = Vec::new();
    let mut param_fvs = Vec::with_capacity(node.params.len());
    let mut cursor = 0u32;
    let mut any_compound = false;

    for p in &node.params {
        let mut p_leaves = Vec::new();
        if flatten_type_leaves(p, &mut p_leaves) {
            if matches!(p, Type::Tuple(_)) {
                any_compound = true;
            }
            if let Some(fv) = build_param_flat_val(p, &mut cursor) {
                flat_params.extend(p_leaves);
                param_fvs.push(fv);
                continue;
            }
        }
        if matches!(p, Type::List(_)) {
            any_compound = true;
        }
        param_fvs.push(FlatVal::Opaque);
    }

    if !any_compound {
        return fallback();
    }

    let leaf_bounds: Vec<Option<(i64, i64)>> = if let Some(pre) = &node.pre {
        let mut pb = ScalarBuilder::new_fuzzer_approx(module);
        if let Some(FlatVal::Scalar(pre_ret)) = pb.eval_region_flat(pre, &param_fvs, None, false, 0)
        {
            let flat_pre = Region {
                blocks: vec![crate::ir::Block {
                    params: vec![],
                    is_loop: false,
                    inv: None,
                    dec: None,
                    insts: pb.insts,
                    term: Terminator::Ret(pre_ret),
                }],
            };
            let synth = Node {
                id: node.id,
                kind: NodeKind::Fn,
                params: flat_params.clone(),
                return_type: Type::Bool,
                effects: Default::default(),
                dec: None,
                pre: Some(flat_pre),
                post: None,
                body: None,
                mocks: Default::default(),
                scc_members: vec![],
            };
            extract_pre_intervals(&synth)
        } else {
            vec![None; flat_params.len()]
        }
    } else {
        vec![None; flat_params.len()]
    };

    let mut read_cursor = 0usize;
    let mut out = Vec::with_capacity(node.params.len());
    for (idx, p) in node.params.iter().enumerate() {
        let mut dummy = Vec::new();
        if flatten_type_leaves(p, &mut dummy) {
            out.push(build_bound_tree_from_leaves(
                p,
                &leaf_bounds,
                &mut read_cursor,
            ));
        } else if let Type::List(elem_ty) = p {
            // Check if the module defines a 1-arg pure boolean validator `Fn(elem_ty) -> bool`
            // (e.g. `rt.sphere_valid(Sphere) -> bool` used by `rt.scene_valid(List(Sphere))`)!
            let elem_tree = extract_list_element_validator_bounds(module, elem_ty)
                .unwrap_or(TypeBoundTree::Any);
            out.push(TypeBoundTree::List(Box::new(elem_tree)));
        } else {
            out.push(TypeBoundTree::from_scalar_opt(
                scalar_fallback.get(idx).copied().flatten(),
            ));
        }
    }
    out
}

fn extract_list_element_validator_bounds(module: &Module, elem_ty: &Type) -> Option<TypeBoundTree> {
    let canon_elem = elem_ty.canonicalize();
    let mut elem_leaves = Vec::new();
    if !flatten_type_leaves(&canon_elem, &mut elem_leaves) {
        return None;
    }
    for cand in module.nodes.values() {
        if cand.kind == NodeKind::Fn
            && cand.effects.is_empty()
            && !cand.is_recursive()
            && cand.params.len() == 1
            && cand.params[0].canonicalize() == canon_elem
            && cand.return_type == Type::Bool
        {
            let Some(v_body) = &cand.body else {
                continue;
            };
            let mut cursor = 0u32;
            let fv = build_param_flat_val(&canon_elem, &mut cursor)?;
            let mut pb = ScalarBuilder::new_fuzzer_approx(module);
            let Some(FlatVal::Scalar(ret_op)) = pb.eval_region_flat(v_body, &[fv], None, false, 0)
            else {
                continue;
            };
            let flat_pre = Region {
                blocks: vec![crate::ir::Block {
                    params: vec![],
                    is_loop: false,
                    inv: None,
                    dec: None,
                    insts: pb.insts,
                    term: Terminator::Ret(ret_op),
                }],
            };
            let synth = Node {
                id: cand.id,
                kind: NodeKind::Fn,
                params: elem_leaves.clone(),
                return_type: Type::Bool,
                effects: Default::default(),
                dec: None,
                pre: Some(flat_pre),
                post: None,
                body: None,
                mocks: Default::default(),
                scc_members: vec![],
            };
            let bounds = extract_pre_intervals(&synth);
            if bounds.iter().any(Option::is_some) {
                let mut rc = 0usize;
                return Some(build_bound_tree_from_leaves(&canon_elem, &bounds, &mut rc));
            }
        }
    }
    None
}

// ============================================================================
// Path-Guarded Multi-Block CFG & Algebraic Data Type Scalarizer (`tactic.adt_scalarize`)
// + Structural Collection Combinator Induction (`tactic.structural_induction`)
// + Zero-Crash Proof-Carrying Total Compilation Gate (`verify_total_proof_gate`)
// ============================================================================

#[derive(Clone, Debug, PartialEq)]
enum AdtVal {
    Scalar(Operand),
    Tuple(Vec<AdtVal>),
    Sum {
        tag: Operand,
        variants: Vec<AdtVal>,
    },
    /// Opaque verified value (`List`, `Map`, `Str`, `Bytes`) returned by or passed to an
    /// unconditionally `Proven` (`pre == None`) total combinator/function. The operand is its
    /// length, where known: reading one value's length twice has to give one number.
    Opaque(Type, Option<Operand>),
}

impl AdtVal {
    fn contains_opaque(&self) -> bool {
        match self {
            Self::Scalar(_) => false,
            Self::Opaque(..) => true,
            Self::Tuple(xs) => xs.iter().any(Self::contains_opaque),
            Self::Sum { variants, .. } => variants.iter().any(Self::contains_opaque),
        }
    }

    /// True if two equal descriptions always mean the same value. A list, string or map has its
    /// own length parameter only when it was named as a whole, so that parameter identifies it.
    fn is_identified(&self) -> bool {
        match self {
            Self::Scalar(_) => true,
            Self::Tuple(xs) => xs.iter().all(Self::is_identified),
            Self::Sum { variants, .. } => variants.iter().all(Self::is_identified),
            Self::Opaque(_, len) => matches!(len, Some(Operand::Param(_))),
        }
    }

    fn without_length(self) -> Self {
        match self {
            Self::Opaque(ty, _) => Self::Opaque(ty, None),
            other => other,
        }
    }
}

fn flatten_adt_type_leaves(ty: &Type, out: &mut Vec<Type>) -> bool {
    match ty.canonicalize() {
        Type::Unit | Type::Bool | Type::I64 => {
            out.push(ty.canonicalize());
            true
        }
        Type::Tuple(items) => items.iter().all(|t| flatten_adt_type_leaves(t, out)),
        Type::Sum(items) => {
            out.push(Type::I64);
            items.iter().all(|t| flatten_adt_type_leaves(t, out))
        }
        Type::Str | Type::Bytes | Type::List(_) | Type::Map(_, _) => true,
        Type::Unknown => false,
    }
}

fn flatten_adt_val_operands(av: &AdtVal, out: &mut Vec<Operand>) -> bool {
    match av {
        AdtVal::Scalar(op) => {
            out.push(op.clone());
            true
        }
        AdtVal::Tuple(xs) => xs.iter().all(|x| flatten_adt_val_operands(x, out)),
        AdtVal::Sum { tag, variants } => {
            out.push(tag.clone());
            variants.iter().all(|v| flatten_adt_val_operands(v, out))
        }
        AdtVal::Opaque(..) => false,
    }
}

fn rebuild_adt_val_from_block_params(
    ty: &Type,
    b: &mut AdtCfgBuilder<'_>,
    join_sb: usize,
    bp_idx: &mut u32,
) -> Option<AdtVal> {
    match ty.canonicalize() {
        Type::Unit => {
            *bp_idx += 1;
            Some(AdtVal::Scalar(Operand::Unit))
        }
        Type::Bool | Type::I64 => {
            let r = b.emit_in(join_sb, InstOp::Copy(Operand::BlockParam(*bp_idx)));
            *bp_idx += 1;
            Some(AdtVal::Scalar(r))
        }
        Type::Tuple(items) => {
            let mut xs = Vec::with_capacity(items.len());
            for it in &items {
                xs.push(rebuild_adt_val_from_block_params(it, b, join_sb, bp_idx)?);
            }
            Some(AdtVal::Tuple(xs))
        }
        Type::Sum(items) => {
            let tag = b.emit_in(join_sb, InstOp::Copy(Operand::BlockParam(*bp_idx)));
            *bp_idx += 1;
            let mut vs = Vec::with_capacity(items.len());
            for it in &items {
                vs.push(rebuild_adt_val_from_block_params(it, b, join_sb, bp_idx)?);
            }
            Some(AdtVal::Sum { tag, variants: vs })
        }
        _ => None,
    }
}

fn build_adt_param_val(
    ty: &Type,
    cursor: &mut u32,
    tag_bounds: &mut Vec<(Operand, usize)>,
) -> Option<AdtVal> {
    let canon = ty.canonicalize();
    match &canon {
        Type::Unit | Type::Bool | Type::I64 => {
            let p = Operand::Param(*cursor);
            *cursor += 1;
            Some(AdtVal::Scalar(p))
        }
        Type::Tuple(items) => {
            let mut fields = Vec::with_capacity(items.len());
            for item in items {
                fields.push(build_adt_param_val(item, cursor, tag_bounds)?);
            }
            Some(AdtVal::Tuple(fields))
        }
        Type::Sum(items) => {
            let tag = Operand::Param(*cursor);
            *cursor += 1;
            tag_bounds.push((tag.clone(), items.len()));
            let mut variants = Vec::with_capacity(items.len());
            for item in items {
                variants.push(build_adt_param_val(item, cursor, tag_bounds)?);
            }
            Some(AdtVal::Sum { tag, variants })
        }
        Type::Str | Type::Bytes | Type::List(_) | Type::Map(_, _) => {
            Some(AdtVal::Opaque(canon, None))
        }
        Type::Unknown => None,
    }
}

/// Gives every list, string, byte string and map inside a value a parameter for its length.
fn name_lengths(value: &mut AdtVal, cursor: &mut u32, lengths: &mut Vec<Operand>) {
    match value {
        AdtVal::Scalar(_) => {}
        AdtVal::Tuple(parts) => {
            for part in parts {
                name_lengths(part, cursor, lengths);
            }
        }
        AdtVal::Sum { variants, .. } => {
            for variant in variants {
                name_lengths(variant, cursor, lengths);
            }
        }
        AdtVal::Opaque(_, len) => {
            let name = Operand::Param(*cursor);
            *cursor += 1;
            lengths.push(name.clone());
            *len = Some(name);
        }
    }
}

fn default_adt_val(ty: &Type) -> Option<AdtVal> {
    let canon = ty.canonicalize();
    match &canon {
        Type::Unit => Some(AdtVal::Scalar(Operand::Unit)),
        Type::Bool => Some(AdtVal::Scalar(Operand::Bool(false))),
        Type::I64 => Some(AdtVal::Scalar(Operand::I64(0))),
        Type::Tuple(items) => {
            let mut fields = Vec::with_capacity(items.len());
            for item in items {
                fields.push(default_adt_val(item)?);
            }
            Some(AdtVal::Tuple(fields))
        }
        Type::Sum(items) => {
            let mut variants = Vec::with_capacity(items.len());
            for item in items {
                variants.push(default_adt_val(item)?);
            }
            Some(AdtVal::Sum {
                tag: Operand::I64(0),
                variants,
            })
        }
        Type::Str | Type::Bytes | Type::List(_) | Type::Map(_, _) => {
            Some(AdtVal::Opaque(canon, None))
        }
        Type::Unknown => None,
    }
}

struct AdtCfgBuilder<'a> {
    module: &'a Module,
    blocks: Vec<crate::ir::Block>,
    next_reg: u32,
    extra_params: Vec<Type>,
    base_param_count: u32,
    extra_tag_bounds: Vec<(Operand, usize)>,
    /// Lengths among the parameters. None is negative.
    lengths: Vec<Operand>,
    allow_effect_ops: bool,
    prefer_modular_proven: bool,
    /// Replace a call by its proven contract: check what it requires, assume what it guarantees.
    contracts: bool,
    /// The function under proof and its measure on entry. A self call has to go below it.
    own: Option<(&'a Node, Operand)>,
    /// Results of pure calls by contract. The same function gives the same arguments the same result.
    results: Vec<(NodeId, Vec<AdtVal>, AdtVal)>,
    /// Text and byte constants by their type and contents.
    constants: Vec<(Type, Vec<u8>, AdtVal)>,
    /// Where the calls being inlined return, innermost last. Undoing blocks undoes these too:
    /// a leftover exit would name blocks and registers that now mean something else.
    exits: Vec<(usize, AdtVal)>,
    step_budget: usize,
    budget: Rc<Budget>,
}

impl<'a> AdtCfgBuilder<'a> {
    fn new(
        module: &'a Module,
        base_param_count: u32,
        allow_effect_ops: bool,
        prefer_modular_proven: bool,
    ) -> Self {
        Self {
            module,
            blocks: Vec::new(),
            next_reg: 0,
            extra_params: Vec::new(),
            base_param_count,
            extra_tag_bounds: Vec::new(),
            lengths: Vec::new(),
            allow_effect_ops,
            prefer_modular_proven,
            contracts: false,
            own: None,
            results: Vec::new(),
            constants: Vec::new(),
            exits: Vec::new(),
            step_budget: 0,
            budget: Budget::normal(),
        }
    }

    fn alloc_unconstrained_ret(&mut self, ty: &Type) -> AdtVal {
        let mut cursor = self.base_param_count + self.extra_params.len() as u32;
        let mut leaves = Vec::new();
        if flatten_adt_type_leaves(ty, &mut leaves) {
            if let Some(av) = build_adt_param_val(ty, &mut cursor, &mut self.extra_tag_bounds) {
                self.extra_params.extend(leaves);
                return av;
            }
        }
        AdtVal::Opaque(ty.canonicalize(), None)
    }

    /// Any value of the type. With contracts on, the lengths inside it are named.
    fn fresh(&mut self, ty: &Type) -> AdtVal {
        let mut value = self.alloc_unconstrained_ret(ty);
        if self.contracts {
            let mut cursor = self.base_param_count + self.extra_params.len() as u32;
            let before = self.lengths.len();
            name_lengths(&mut value, &mut cursor, &mut self.lengths);
            let named = self.lengths.len() - before;
            self.extra_params
                .extend(std::iter::repeat_n(Type::I64, named));
        }
        value
    }

    /// The option that `list_get` and `byte_at` return: an element exactly when `0 <= i < len`.
    fn element_at(&mut self, sb: usize, i: Operand, len: Operand, element: AdtVal) -> AdtVal {
        let from_start = self.emit_in(sb, InstOp::Ge(i.clone(), Operand::I64(0)));
        let before_end = self.emit_in(sb, InstOp::Lt(i, len));
        let inside = self.emit_in(sb, InstOp::And(from_start, before_end));
        let tag = self.emit_in(sb, InstOp::Sel(inside, Operand::I64(1), Operand::I64(0)));
        AdtVal::Sum {
            tag,
            variants: vec![AdtVal::Scalar(Operand::Unit), element],
        }
    }

    fn jump(&mut self, from: usize, to: usize) {
        self.blocks[from].term = Terminator::Jmp(crate::ir::BranchTarget {
            block: to as u32,
            args: vec![],
        });
    }

    fn branch(&mut self, from: usize, cond: Operand, yes: usize, no: usize) {
        let to = |block: usize| crate::ir::BranchTarget {
            block: block as u32,
            args: vec![],
        };
        self.blocks[from].term = Terminator::Br {
            cond,
            then_target: to(yes),
            else_target: to(no),
        };
    }

    /// Continues only where `cond` holds. The other branch returns with nothing left to prove,
    /// so the caller must know that it cannot happen.
    fn assume(&mut self, sb: usize, cond: Operand) -> usize {
        let holds = self.new_block();
        let impossible = self.new_block();
        self.branch(sb, cond, holds, impossible);
        holds
    }

    /// Evaluates a contract region from block `sb` and uses its result at the end of every path.
    /// Returns the block where the paths meet again.
    fn with_contract(
        &mut self,
        region: &Region,
        sb: usize,
        args: &[AdtVal],
        ret: Option<&AdtVal>,
        depth: usize,
        use_result: &mut dyn FnMut(&mut Self, usize, Operand) -> usize,
    ) -> Option<usize> {
        // A contract that calls its own function, or checks something inside a block, is not modeled.
        let modeled = region.blocks.iter().all(|b| {
            !b.is_loop
                && b.inv.is_none()
                && b.insts.iter().all(|i| {
                    !matches!(
                        i.op,
                        InstOp::Call(CallTarget::SelfNode | CallTarget::Scc(_), _)
                    )
                })
        });
        if !modeled {
            return None;
        }
        let meet = self.new_block();
        let mut at_end = |b: &mut Self, leaf: usize, value: AdtVal| {
            let AdtVal::Scalar(value) = value else {
                return false;
            };
            let end = use_result(b, leaf, value);
            b.jump(end, meet);
            true
        };
        self.lower_region_from(
            region,
            0,
            0,
            sb,
            args,
            ret,
            &[],
            BTreeMap::new(),
            depth + 1,
            &mut at_end,
        )
        .then_some(meet)
    }

    fn require(
        &mut self,
        pre: Option<&Region>,
        sb: usize,
        args: &[AdtVal],
        depth: usize,
    ) -> Option<usize> {
        let Some(pre) = pre else { return Some(sb) };
        self.with_contract(pre, sb, args, None, depth, &mut |b, leaf, holds| {
            b.emit_in(leaf, InstOp::Assert(holds));
            leaf
        })
    }

    fn suppose(
        &mut self,
        contract: Option<&Region>,
        sb: usize,
        args: &[AdtVal],
        ret: Option<&AdtVal>,
        depth: usize,
    ) -> Option<usize> {
        let Some(contract) = contract else {
            return Some(sb);
        };
        self.with_contract(contract, sb, args, ret, depth, &mut |b, leaf, holds| {
            b.assume(leaf, holds)
        })
    }

    /// Replaces a call by its contract. For the function under proof this is the induction
    /// hypothesis, and it may be used only after showing `0 <= next < previous` for the measure,
    /// which is also what the VM checks on every recursive call.
    fn call_by_contract(
        &mut self,
        callee: &Node,
        args: &[AdtVal],
        sb: usize,
        previous: Option<&Operand>,
        depth: usize,
    ) -> Option<(usize, AdtVal)> {
        let mut sb = self.require(callee.pre.as_ref(), sb, args, depth)?;
        if let Some(previous) = previous {
            let dec = callee.dec.as_ref()?;
            sb = self.with_contract(dec, sb, args, None, depth, &mut |b, leaf, next| {
                let floor = b.emit_in(leaf, InstOp::Ge(next.clone(), Operand::I64(0)));
                b.emit_in(leaf, InstOp::Assert(floor));
                let down = b.emit_in(leaf, InstOp::Lt(next, previous.clone()));
                b.emit_in(leaf, InstOp::Assert(down));
                leaf
            })?;
        }
        let ret = self.result_of(callee, args);
        sb = self.suppose(callee.post.as_ref(), sb, args, Some(&ret), depth)?;
        if let Some((id, indexed)) = fold_step(callee) {
            if let Some(step) = self.module.nodes.get(&id) {
                sb = self.fold_result(callee, step, indexed, args, &ret, sb, depth)?;
            }
        }
        Some((sb, ret))
    }

    fn result_of(&mut self, callee: &Node, args: &[AdtVal]) -> AdtVal {
        let repeatable = callee.effects.is_empty() && args.iter().all(AdtVal::is_identified);
        let known = self
            .results
            .iter()
            .find(|(id, before, _)| repeatable && *id == callee.id && before == args);
        if let Some((_, _, ret)) = known {
            return ret.clone();
        }
        let ret = self.fresh(&callee.return_type);
        if repeatable {
            self.results.push((callee.id, args.to_vec(), ret.clone()));
        }
        ret
    }

    fn constant(&mut self, ty: Type, contents: &[u8]) -> AdtVal {
        if !self.contracts {
            return AdtVal::Opaque(ty, None);
        }
        let known = self
            .constants
            .iter()
            .find(|(t, c, _)| *t == ty && c == contents);
        if let Some((_, _, value)) = known {
            return value.clone();
        }
        let value = self.fresh(&ty);
        self.constants.push((ty, contents.to_vec(), value.clone()));
        value
    }

    /// What a proven fold returns: its initial value, or a result of the step function. An indexed
    /// fold says which: the initial value for an empty list, else the result at the last position.
    #[allow(clippy::too_many_arguments)]
    fn fold_result(
        &mut self,
        fold: &Node,
        step: &Node,
        indexed: bool,
        args: &[AdtVal],
        ret: &AdtVal,
        sb: usize,
        depth: usize,
    ) -> Option<usize> {
        let (Some(post), [list, init, env @ ..]) = (&step.post, args) else {
            return Some(sb);
        };
        let len = match list {
            AdtVal::Opaque(_, Some(len)) if indexed => Some(len.clone()),
            _ => None,
        };
        let untouched = match &len {
            Some(len) => self.emit_in(sb, InstOp::Le(len.clone(), Operand::I64(0))),
            None => match self.fresh(&Type::Bool) {
                AdtVal::Scalar(any) => any,
                _ => return None,
            },
        };
        let (unchanged, stepped, meet) = (self.new_block(), self.new_block(), self.new_block());
        self.branch(sb, untouched, unchanged, stepped);
        let mut same = Vec::new();
        self.equal_parts(unchanged, ret, init, &mut same);
        let end = same
            .into_iter()
            .fold(unchanged, |sb, part| self.assume(sb, part));
        self.jump(end, meet);
        let last = len.map(|len| self.emit_in(stepped, InstOp::Sub(len, Operand::I64(1))));
        let position = indexed.then(|| last.unwrap_or_else(|| self.any_position()));
        let step_args = self.any_step_args(fold, step, None, position, env);
        let end = self.suppose(step.pre.as_ref(), stepped, &step_args, None, depth)?;
        let end = self.suppose(Some(post), end, &step_args, Some(ret), depth)?;
        self.jump(end, meet);
        Some(meet)
    }

    /// Conditions that follow from `a == b`. Leaving one out only weakens what is known.
    fn equal_parts(&mut self, sb: usize, a: &AdtVal, b: &AdtVal, out: &mut Vec<Operand>) {
        match (a, b) {
            (AdtVal::Scalar(Operand::Unit), _) | (_, AdtVal::Scalar(Operand::Unit)) => {}
            (AdtVal::Scalar(x), AdtVal::Scalar(y))
            | (AdtVal::Sum { tag: x, .. }, AdtVal::Sum { tag: y, .. })
            | (AdtVal::Opaque(_, Some(x)), AdtVal::Opaque(_, Some(y))) => {
                out.push(self.emit_in(sb, InstOp::Eq(x.clone(), y.clone())));
            }
            (AdtVal::Tuple(xs), AdtVal::Tuple(ys)) if xs.len() == ys.len() => {
                for (x, y) in xs.iter().zip(ys) {
                    self.equal_parts(sb, x, y, out);
                }
            }
            _ => {}
        }
    }

    /// A position in a list of unknown length. Nothing else is known about it.
    fn any_position(&mut self) -> Operand {
        match self.fresh(&Type::I64) {
            AdtVal::Scalar(any) => any,
            _ => unreachable!("an integer is one scalar"),
        }
    }

    /// Arguments of a step function: an accumulator, the position in an indexed fold, any element,
    /// and the unchanging rest. `fold` says what is folded: an element of bytes is at least 0 and
    /// below 256.
    fn any_step_args(
        &mut self,
        fold: &Node,
        step: &Node,
        acc: Option<&AdtVal>,
        position: Option<Operand>,
        env: &[AdtVal],
    ) -> Vec<AdtVal> {
        let acc = acc.cloned().unwrap_or_else(|| self.fresh(&step.params[0]));
        let element = self.fresh(&step.params[1 + usize::from(position.is_some())]);
        if let (Type::Bytes, AdtVal::Scalar(byte)) = (fold.params[0].canonicalize(), &element) {
            self.extra_tag_bounds.push((byte.clone(), 256));
        }
        let position = position.map(AdtVal::Scalar);
        std::iter::once(acc)
            .chain(position)
            .chain(std::iter::once(element))
            .chain(env.iter().cloned())
            .collect()
    }

    fn new_block(&mut self) -> usize {
        let id = self.blocks.len();
        self.blocks.push(crate::ir::Block {
            params: Vec::new(),
            is_loop: false,
            inv: None,
            dec: None,
            insts: Vec::new(),
            term: Terminator::Ret(Operand::Bool(true)),
        });
        id
    }

    fn emit_in(&mut self, sb: usize, op: InstOp) -> Operand {
        let dst = self.next_reg;
        self.next_reg += 1;
        self.blocks[sb].insts.push(crate::ir::Inst { dst, op });
        Operand::Reg(dst)
    }

    fn mux_adt(&mut self, sb: usize, cond: &Operand, t: &AdtVal, f: &AdtVal) -> Option<AdtVal> {
        match (t, f) {
            (AdtVal::Scalar(a), AdtVal::Scalar(b)) => Some(AdtVal::Scalar(
                self.emit_in(sb, InstOp::Sel(cond.clone(), a.clone(), b.clone())),
            )),
            (AdtVal::Tuple(xs), AdtVal::Tuple(ys)) if xs.len() == ys.len() => {
                let mut out = Vec::with_capacity(xs.len());
                for (x, y) in xs.iter().zip(ys.iter()) {
                    out.push(self.mux_adt(sb, cond, x, y)?);
                }
                Some(AdtVal::Tuple(out))
            }
            (
                AdtVal::Sum {
                    tag: tx,
                    variants: vx,
                },
                AdtVal::Sum {
                    tag: ty,
                    variants: vy,
                },
            ) if vx.len() == vy.len() => {
                let m_tag = self.emit_in(sb, InstOp::Sel(cond.clone(), tx.clone(), ty.clone()));
                let mut vars = Vec::with_capacity(vx.len());
                for (x, y) in vx.iter().zip(vy.iter()) {
                    vars.push(self.mux_adt(sb, cond, x, y)?);
                }
                Some(AdtVal::Sum {
                    tag: m_tag,
                    variants: vars,
                })
            }
            (AdtVal::Opaque(t1, l1), AdtVal::Opaque(_, l2)) => {
                let len = match (l1, l2) {
                    (Some(a), Some(b)) => {
                        Some(self.emit_in(sb, InstOp::Sel(cond.clone(), a.clone(), b.clone())))
                    }
                    _ => None,
                };
                Some(AdtVal::Opaque(t1.clone(), len))
            }
            _ => None,
        }
    }

    fn eq_adt(&mut self, sb: usize, a: &AdtVal, b: &AdtVal) -> Option<Operand> {
        match (a, b) {
            // Opaque text and byte strings have no arithmetic model. Give
            // each comparison its own unknown boolean so both paths must
            // be safe, even when two comparisons would be correlated.
            (AdtVal::Opaque(x, _), AdtVal::Opaque(y, _))
                if x == y && matches!(x, Type::Str | Type::Bytes) =>
            {
                match self.alloc_unconstrained_ret(&Type::Bool) {
                    AdtVal::Scalar(result) => Some(result),
                    _ => None,
                }
            }
            (AdtVal::Scalar(Operand::Unit), AdtVal::Scalar(Operand::Unit)) => {
                Some(Operand::Bool(true))
            }
            (AdtVal::Scalar(x), AdtVal::Scalar(y)) => {
                Some(self.emit_in(sb, InstOp::Eq(x.clone(), y.clone())))
            }
            (AdtVal::Tuple(xs), AdtVal::Tuple(ys)) if xs.len() == ys.len() => {
                let mut acc = Operand::Bool(true);
                for (x, y) in xs.iter().zip(ys.iter()) {
                    let eq_f = self.eq_adt(sb, x, y)?;
                    acc = if acc == Operand::Bool(true) {
                        eq_f
                    } else {
                        self.emit_in(sb, InstOp::And(acc, eq_f))
                    };
                }
                Some(acc)
            }
            (
                AdtVal::Sum {
                    tag: tx,
                    variants: vx,
                },
                AdtVal::Sum {
                    tag: ty,
                    variants: vy,
                },
            ) if vx.len() == vy.len() => {
                let tags_eq = self.emit_in(sb, InstOp::Eq(tx.clone(), ty.clone()));
                let mut pay_eq = Operand::Bool(false);
                for k in 0..vx.len() {
                    let is_k = self.emit_in(sb, InstOp::Eq(tx.clone(), Operand::I64(k as i64)));
                    let vk_eq = self.eq_adt(sb, &vx[k], &vy[k])?;
                    pay_eq = self.emit_in(sb, InstOp::Sel(is_k, vk_eq, pay_eq));
                }
                Some(self.emit_in(sb, InstOp::And(tags_eq, pay_eq)))
            }
            _ => None,
        }
    }

    fn lookup(
        op: &Operand,
        params: &[AdtVal],
        ret_b: Option<&AdtVal>,
        bps: &[AdtVal],
        regs: &BTreeMap<u32, AdtVal>,
    ) -> Option<AdtVal> {
        match op {
            Operand::Unit => Some(AdtVal::Scalar(Operand::Unit)),
            Operand::Bool(b) => Some(AdtVal::Scalar(Operand::Bool(*b))),
            Operand::I64(n) => Some(AdtVal::Scalar(Operand::I64(*n))),
            Operand::Param(i) => params.get(*i as usize).cloned(),
            Operand::Ret => ret_b.cloned(),
            Operand::BlockParam(i) => bps.get(*i as usize).cloned(),
            Operand::Reg(r) => regs.get(r).cloned(),
        }
    }

    /// Walks an acyclic `Region` starting at `(b_idx, inst_idx)` into scalar block `cur_sb`,
    /// invoking `on_ret(builder, leaf_sb, ret_val)` at every `Terminator::Ret` exit!
    #[allow(clippy::too_many_arguments)]
    fn lower_region_from(
        &mut self,
        region: &Region,
        b_idx: usize,
        inst_idx: usize,
        mut cur_sb: usize,
        params: &[AdtVal],
        ret_b: Option<&AdtVal>,
        bps: &[AdtVal],
        mut regs: BTreeMap<u32, AdtVal>,
        depth: usize,
        on_ret: &mut dyn FnMut(&mut Self, usize, AdtVal) -> bool,
    ) -> bool {
        if depth > 7 || region.has_back_edge() || region.has_holes() {
            return false;
        }
        self.step_budget += 1;
        if self.step_budget > self.budget.steps {
            self.budget.ran_out.set(true);
            return false;
        }
        let Some(block) = region.blocks.get(b_idx) else {
            return false;
        };

        for (idx, inst) in block.insts.iter().enumerate().skip(inst_idx) {
            let get_av = |o: &Operand, regs_map: &BTreeMap<u32, AdtVal>| -> Option<AdtVal> {
                Self::lookup(o, params, ret_b, bps, regs_map)
            };
            let get_sc = |o: &Operand, regs_map: &BTreeMap<u32, AdtVal>| -> Option<Operand> {
                match get_av(o, regs_map)? {
                    AdtVal::Scalar(s) => Some(s),
                    _ => None,
                }
            };

            if let (true, InstOp::Call(CallTarget::SelfNode, args)) = (self.contracts, &inst.op) {
                // Contracts never call their own function here, and a recursive callee is never
                // inlined, so this can only be a self call of the function under proof.
                let Some((own, previous)) = self.own.clone() else {
                    return false;
                };
                let Some(args) = args
                    .iter()
                    .map(|a| get_av(a, &regs))
                    .collect::<Option<Vec<_>>>()
                else {
                    return false;
                };
                let Some((next, ret_av)) =
                    self.call_by_contract(own, &args, cur_sb, Some(&previous), depth)
                else {
                    return false;
                };
                cur_sb = next;
                regs.insert(inst.dst, ret_av);
                continue;
            }

            if let InstOp::Call(CallTarget::Node(cid), args) = &inst.op {
                let Some(callee) = self.module.nodes.get(cid) else {
                    return false;
                };
                let acts = !callee.effects.is_empty();
                if callee.has_holes() || (acts && !(self.contracts && self.allow_effect_ops)) {
                    return false;
                }
                let mut f_args = Vec::with_capacity(args.len());
                let mut has_opaque_arg = false;
                for a in args {
                    let Some(av) = get_av(a, &regs) else {
                        return false;
                    };
                    if av.contains_opaque() {
                        has_opaque_arg = true;
                    }
                    f_args.push(av);
                }
                // Modular certificate shortcut: if `callee` is ALREADY deductively `Proven` with
                // `pre == None` (unconditionally total across all inputs!), and either involves
                // loops/recursion or `Opaque` collection values (`List`/`Map`/`Str`), trust its
                // `Proven` certificate and bind its output to a fresh unconstrained `AdtVal`!
                let callee_has_loop = callee.body.as_ref().is_some_and(Region::has_back_edge);
                let mut ret_test_leaves = Vec::new();
                let ret_is_scalarizable =
                    flatten_adt_type_leaves(&callee.return_type, &mut ret_test_leaves);
                let callee_proven = matches!(
                    self.module.certs.get(cid),
                    Some(VerificationCert::Proven { .. })
                );
                if (self.contracts && !callee_proven) || may_break_own_post(self.module, callee) {
                    return false;
                }
                if (self.prefer_modular_proven
                    || has_opaque_arg
                    || callee_has_loop
                    || callee.is_recursive()
                    || !ret_is_scalarizable
                    || acts)
                    && (self.contracts || callee.pre.is_none())
                    && callee_proven
                {
                    if self.contracts {
                        let Some((next, ret_av)) =
                            self.call_by_contract(callee, &f_args, cur_sb, None, depth)
                        else {
                            return false;
                        };
                        cur_sb = next;
                        regs.insert(inst.dst, ret_av);
                        continue;
                    }
                    let ret_av = self.alloc_unconstrained_ret(&callee.return_type);
                    regs.insert(inst.dst, ret_av);
                    continue;
                }
                if callee.is_recursive() || has_opaque_arg || has_unmodeled_checks(callee) {
                    return false;
                }
                // 1. Check `callee.pre(f_args)` via `InstOp::Assert` along every pre-exit path!
                let after_pre_sb = if let Some(c_pre) = &callee.pre {
                    let join_pre_sb = self.new_block();
                    let mut pre_ok_cb =
                        |b: &mut Self, pre_leaf_sb: usize, pre_val: AdtVal| -> bool {
                            let AdtVal::Scalar(p_bool) = pre_val else {
                                return false;
                            };
                            b.emit_in(pre_leaf_sb, InstOp::Assert(p_bool));
                            b.blocks[pre_leaf_sb].term = Terminator::Jmp(crate::ir::BranchTarget {
                                block: join_pre_sb as u32,
                                args: vec![],
                            });
                            true
                        };
                    if !self.lower_region_from(
                        c_pre,
                        0,
                        0,
                        cur_sb,
                        &f_args,
                        None,
                        &[],
                        BTreeMap::new(),
                        depth + 1,
                        &mut pre_ok_cb,
                    ) {
                        return false;
                    }
                    join_pre_sb
                } else {
                    cur_sb
                };

                // 2. Inline `callee.body` starting at `after_pre_sb`; for each return leaf of `callee`,
                // continue lowering the remainder of `block` (`idx + 1 ..`)!
                // If exact multi-branch inlining exceeds `step_budget` AND `callee` already holds an
                // unconditional (`pre == None`) deductive `Proven` certificate, soundly fall back to
                // modular return over-approximation (`alloc_unconstrained_ret`)!
                let Some(c_body) = &callee.body else {
                    return false;
                };
                let can_modular_fallback = callee.pre.is_none()
                    && matches!(
                        self.module.certs.get(cid),
                        Some(VerificationCert::Proven { .. })
                    );
                let snap = can_modular_fallback.then(|| {
                    (
                        self.blocks.clone(),
                        self.next_reg,
                        self.extra_params.clone(),
                        self.extra_tag_bounds.clone(),
                        self.lengths.clone(),
                        self.results.len(),
                        self.constants.len(),
                        self.exits.len(),
                        self.step_budget,
                    )
                });
                let dst_reg = inst.dst;
                let first_exit = self.exits.len();
                let inlined_ok = {
                    let mut collect_cb =
                        |b: &mut Self, callee_ret_sb: usize, ret_av: AdtVal| -> bool {
                            b.exits.push((callee_ret_sb, ret_av));
                            true
                        };
                    self.lower_region_from(
                        c_body,
                        0,
                        0,
                        after_pre_sb,
                        &f_args,
                        None,
                        &[],
                        BTreeMap::new(),
                        depth + 1,
                        &mut collect_cb,
                    )
                };
                let mut callee_exits = self.exits.split_off(first_exit);
                if inlined_ok {
                    if callee_exits.is_empty() {
                        return true;
                    }
                    if callee_exits.len() == 1 {
                        let (callee_ret_sb, ret_av) = callee_exits.pop().unwrap();
                        regs.insert(dst_reg, ret_av);
                        return self.lower_region_from(
                            region,
                            b_idx,
                            idx + 1,
                            callee_ret_sb,
                            params,
                            ret_b,
                            bps,
                            regs,
                            depth,
                            on_ret,
                        );
                    }
                    let mut join_param_tys = Vec::new();
                    let can_join_exits = !callee_exits.iter().any(|(_, av)| av.contains_opaque())
                        && flatten_adt_type_leaves(&callee.return_type, &mut join_param_tys);
                    if can_join_exits {
                        let mut exit_arg_lists = Vec::with_capacity(callee_exits.len());
                        let mut all_match = true;
                        for (_, av) in &callee_exits {
                            let mut ops = Vec::with_capacity(join_param_tys.len());
                            if !flatten_adt_val_operands(av, &mut ops)
                                || ops.len() != join_param_tys.len()
                            {
                                all_match = false;
                                break;
                            }
                            exit_arg_lists.push(ops);
                        }
                        if all_match {
                            let join_sb = self.new_block();
                            self.blocks[join_sb].params = join_param_tys;
                            let mut bp_cursor = 0u32;
                            if let Some(joined_av) = rebuild_adt_val_from_block_params(
                                &callee.return_type,
                                self,
                                join_sb,
                                &mut bp_cursor,
                            ) {
                                for ((leaf_sb, _), args_ops) in
                                    callee_exits.into_iter().zip(exit_arg_lists)
                                {
                                    self.blocks[leaf_sb].term =
                                        Terminator::Jmp(crate::ir::BranchTarget {
                                            block: join_sb as u32,
                                            args: args_ops,
                                        });
                                }
                                regs.insert(dst_reg, joined_av);
                                return self.lower_region_from(
                                    region,
                                    b_idx,
                                    idx + 1,
                                    join_sb,
                                    params,
                                    ret_b,
                                    bps,
                                    regs,
                                    depth,
                                    on_ret,
                                );
                            }
                        }
                    }
                    let saved_regs = regs.clone();
                    let mut all_cont_ok = true;
                    for (callee_ret_sb, ret_av) in callee_exits {
                        let mut next_regs = saved_regs.clone();
                        next_regs.insert(dst_reg, ret_av);
                        if !self.lower_region_from(
                            region,
                            b_idx,
                            idx + 1,
                            callee_ret_sb,
                            params,
                            ret_b,
                            bps,
                            next_regs,
                            depth,
                            on_ret,
                        ) {
                            all_cont_ok = false;
                            break;
                        }
                    }
                    if all_cont_ok {
                        return true;
                    }
                }
                if let Some((
                    b_snap,
                    r_snap,
                    ep_snap,
                    et_snap,
                    len_snap,
                    n_ret,
                    n_const,
                    n_exit,
                    sb_snap,
                )) = snap
                {
                    self.blocks = b_snap;
                    self.next_reg = r_snap;
                    self.extra_params = ep_snap;
                    self.extra_tag_bounds = et_snap;
                    self.lengths = len_snap;
                    self.results.truncate(n_ret);
                    self.constants.truncate(n_const);
                    self.exits.truncate(n_exit);
                    self.step_budget = sb_snap;
                    if self.contracts {
                        let Some((next, ret_av)) =
                            self.call_by_contract(callee, &f_args, cur_sb, None, depth)
                        else {
                            return false;
                        };
                        cur_sb = next;
                        regs.insert(inst.dst, ret_av);
                        continue;
                    }
                    let ret_av = self.alloc_unconstrained_ret(&callee.return_type);
                    regs.insert(inst.dst, ret_av);
                    continue;
                }
                return false;
            }

            let lowered: Option<AdtVal> = match &inst.op {
                InstOp::Copy(a) => get_av(a, &regs),
                InstOp::ConstStr(s) => Some(self.constant(Type::Str, s.as_bytes())),
                InstOp::ConstBytes(b) => Some(self.constant(Type::Bytes, b)),
                InstOp::StrConcat(a, b) => {
                    if get_av(a, &regs).is_none() || get_av(b, &regs).is_none() {
                        return false;
                    }
                    Some(AdtVal::Opaque(Type::Str, None))
                }
                InstOp::BytesConcat(a, b) => {
                    if get_av(a, &regs).is_none() || get_av(b, &regs).is_none() {
                        return false;
                    }
                    Some(AdtVal::Opaque(Type::Bytes, None))
                }
                InstOp::StrToBytes(s) => {
                    get_av(s, &regs).map(|_| AdtVal::Opaque(Type::Bytes, None))
                }
                InstOp::StrSlice(s, lo, hi) => {
                    if get_av(s, &regs).is_none()
                        || get_sc(lo, &regs).is_none()
                        || get_sc(hi, &regs).is_none()
                    {
                        return false;
                    }
                    Some(self.alloc_unconstrained_ret(&Type::Sum(vec![Type::Unit, Type::Str])))
                }
                InstOp::BytesSlice(b, lo, hi) => {
                    if get_av(b, &regs).is_none()
                        || get_sc(lo, &regs).is_none()
                        || get_sc(hi, &regs).is_none()
                    {
                        return false;
                    }
                    Some(self.alloc_unconstrained_ret(&Type::Sum(vec![Type::Unit, Type::Bytes])))
                }
                InstOp::BytesToStr(b) => {
                    if get_av(b, &regs).is_none() {
                        return false;
                    }
                    Some(self.alloc_unconstrained_ret(&Type::Sum(vec![Type::Unit, Type::Str])))
                }
                InstOp::ByteAt(b, idx) => {
                    let (Some(bytes), Some(i)) = (get_av(b, &regs), get_sc(idx, &regs)) else {
                        return false;
                    };
                    Some(match bytes {
                        AdtVal::Opaque(_, Some(len)) => {
                            let byte = self.alloc_unconstrained_ret(&Type::I64);
                            if let AdtVal::Scalar(byte) = &byte {
                                self.extra_tag_bounds.push((byte.clone(), 256));
                            }
                            self.element_at(cur_sb, i, len, byte)
                        }
                        _ => self.alloc_unconstrained_ret(&Type::Sum(vec![Type::Unit, Type::I64])),
                    })
                }
                InstOp::StrLen(s)
                | InstOp::BytesLen(s)
                | InstOp::ListLen(s)
                | InstOp::MapLen(s) => match get_av(s, &regs) {
                    Some(AdtVal::Opaque(_, Some(len))) => Some(AdtVal::Scalar(len)),
                    Some(_) => Some(self.alloc_unconstrained_ret(&Type::I64)),
                    None => return false,
                },
                InstOp::ListNew(ety) => Some(AdtVal::Opaque(
                    Type::List(Box::new(ety.canonicalize())),
                    self.contracts.then_some(Operand::I64(0)),
                )),
                InstOp::MapNew(kty, vty) => Some(AdtVal::Opaque(
                    Type::Map(Box::new(kty.canonicalize()), Box::new(vty.canonicalize())),
                    self.contracts.then_some(Operand::I64(0)),
                )),
                InstOp::ListOf(ety, ops) => {
                    for o in ops {
                        if get_av(o, &regs).is_none() {
                            return false;
                        }
                    }
                    Some(AdtVal::Opaque(
                        Type::List(Box::new(ety.canonicalize())),
                        self.contracts.then_some(Operand::I64(ops.len() as i64)),
                    ))
                }
                InstOp::ListPush(xs, v) => {
                    let Some(x_av) = get_av(xs, &regs) else {
                        return false;
                    };
                    if get_av(v, &regs).is_none() {
                        return false;
                    }
                    Some(match x_av {
                        AdtVal::Opaque(ty, Some(len)) => {
                            let longer = self.emit_in(cur_sb, InstOp::WAdd(len, Operand::I64(1)));
                            AdtVal::Opaque(ty, Some(longer))
                        }
                        other => other,
                    })
                }
                InstOp::MapDel(m, k) => {
                    let Some(m_av) = get_av(m, &regs) else {
                        return false;
                    };
                    if get_av(k, &regs).is_none() {
                        return false;
                    }
                    Some(m_av.without_length())
                }
                InstOp::ListGet(xs, idx) => match (get_av(xs, &regs), get_sc(idx, &regs)) {
                    (Some(AdtVal::Opaque(Type::List(ety), Some(len))), Some(i)) => {
                        let element = self.fresh(&ety);
                        Some(self.element_at(cur_sb, i, len, element))
                    }
                    (Some(AdtVal::Opaque(Type::List(ety), None)), Some(_)) => {
                        Some(self.alloc_unconstrained_ret(&Type::Sum(vec![Type::Unit, *ety])))
                    }
                    _ => return false,
                },
                InstOp::ListSet(xs, idx, v) => {
                    match (get_av(xs, &regs), get_sc(idx, &regs), get_av(v, &regs)) {
                        (Some(AdtVal::Opaque(lty @ Type::List(_), _)), Some(_), Some(_)) => {
                            Some(self.alloc_unconstrained_ret(&Type::Sum(vec![Type::Unit, lty])))
                        }
                        _ => return false,
                    }
                }
                InstOp::MapGet(m, k) => match (get_av(m, &regs), get_av(k, &regs)) {
                    (Some(AdtVal::Opaque(Type::Map(_, vty), _)), Some(_)) => {
                        Some(self.alloc_unconstrained_ret(&Type::Sum(vec![Type::Unit, *vty])))
                    }
                    _ => return false,
                },
                InstOp::MapPut(m, k, v) => {
                    let Some(m_av) = get_av(m, &regs) else {
                        return false;
                    };
                    if get_av(k, &regs).is_none() || get_av(v, &regs).is_none() {
                        return false;
                    }
                    Some(m_av.without_length())
                }
                InstOp::MapKeys(m) => match get_av(m, &regs) {
                    Some(AdtVal::Opaque(Type::Map(kty, _), len)) => {
                        Some(AdtVal::Opaque(Type::List(kty), len))
                    }
                    _ => return false,
                },
                InstOp::Emit(_) if self.allow_effect_ops => Some(AdtVal::Scalar(Operand::Unit)),
                // The world may answer with any value of the type. A capability that was not
                // granted stops the program, but that is a decision of the host.
                InstOp::ClockNow | InstOp::RandI64 if self.allow_effect_ops => {
                    Some(self.fresh(&Type::I64))
                }
                op @ (InstOp::FsRead(_)
                | InstOp::NetCall(_, _)
                | InstOp::FsWrite(_, _, _)
                | InstOp::FsRename(_, _)
                | InstOp::FsRemove(_))
                    if self.allow_effect_ops =>
                {
                    if op.operands().iter().any(|o| get_av(o, &regs).is_none()) {
                        return false;
                    }
                    let answer = match op {
                        InstOp::FsRead(_) => vec![Type::Unit, Type::Bytes],
                        InstOp::NetCall(_, _) => vec![Type::Str, Type::Bytes],
                        _ => vec![Type::Str, Type::Bool],
                    };
                    Some(self.fresh(&Type::Sum(answer)))
                }
                InstOp::Tup(ops) => {
                    let mut items = Vec::with_capacity(ops.len());
                    for o in ops {
                        let Some(v) = get_av(o, &regs) else {
                            return false;
                        };
                        items.push(v);
                    }
                    Some(AdtVal::Tuple(items))
                }
                InstOp::Proj(k, tup_op) => match get_av(tup_op, &regs) {
                    Some(AdtVal::Tuple(mut items)) if (*k as usize) < items.len() => {
                        Some(items.swap_remove(*k as usize))
                    }
                    _ => None,
                },
                InstOp::Inj(k, sum_ty, payload_op) => match sum_ty.canonicalize() {
                    Type::Sum(vtys) if (*k as usize) < vtys.len() => {
                        let Some(pv) = get_av(payload_op, &regs) else {
                            return false;
                        };
                        let mut variants = Vec::with_capacity(vtys.len());
                        for (j, vty) in vtys.iter().enumerate() {
                            if j == *k as usize {
                                variants.push(pv.clone());
                            } else {
                                let Some(dv) = default_adt_val(vty) else {
                                    return false;
                                };
                                variants.push(dv);
                            }
                        }
                        Some(AdtVal::Sum {
                            tag: Operand::I64(i64::from(*k)),
                            variants,
                        })
                    }
                    _ => None,
                },
                InstOp::Sel(c, t, f) => {
                    let (Some(cs), Some(tv), Some(fv)) =
                        (get_sc(c, &regs), get_av(t, &regs), get_av(f, &regs))
                    else {
                        return false;
                    };
                    self.mux_adt(cur_sb, &cs, &tv, &fv)
                }
                InstOp::Assert(c) => {
                    let Some(cs) = get_sc(c, &regs) else {
                        return false;
                    };
                    self.emit_in(cur_sb, InstOp::Assert(cs));
                    Some(AdtVal::Scalar(Operand::Unit))
                }
                InstOp::Add(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Add(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Sub(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Sub(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Mul(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Mul(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Div(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Div(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Mod(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Mod(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Neg(a) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Neg(match get_sc(a, &regs) {
                        Some(x) => x,
                        None => return false,
                    }),
                ))),
                InstOp::WAdd(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::WAdd(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::WSub(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::WSub(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::WMul(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::WMul(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::BitAnd(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::BitAnd(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::BitOr(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::BitOr(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::BitXor(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::BitXor(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Shl(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Shl(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Shr(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Shr(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::UShr(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::UShr(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Lt(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Lt(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Le(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Le(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Gt(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Gt(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Ge(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Ge(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Eq(a, b) => {
                    let (Some(av), Some(bv)) = (get_av(a, &regs), get_av(b, &regs)) else {
                        return false;
                    };
                    self.eq_adt(cur_sb, &av, &bv).map(AdtVal::Scalar)
                }
                InstOp::Ne(a, b) => {
                    let (Some(av), Some(bv)) = (get_av(a, &regs), get_av(b, &regs)) else {
                        return false;
                    };
                    self.eq_adt(cur_sb, &av, &bv)
                        .map(|eq_op| AdtVal::Scalar(self.emit_in(cur_sb, InstOp::Not(eq_op))))
                }
                InstOp::Not(a) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Not(match get_sc(a, &regs) {
                        Some(x) => x,
                        None => return false,
                    }),
                ))),
                InstOp::And(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::And(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                InstOp::Or(a, b) => Some(AdtVal::Scalar(self.emit_in(
                    cur_sb,
                    InstOp::Or(
                        match get_sc(a, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                        match get_sc(b, &regs) {
                            Some(x) => x,
                            None => return false,
                        },
                    ),
                ))),
                _ => None,
            };
            let Some(av) = lowered else {
                return false;
            };
            regs.insert(inst.dst, av);
        }

        match &block.term {
            Terminator::Ret(op) => {
                let Some(rv) = Self::lookup(op, params, ret_b, bps, &regs) else {
                    return false;
                };
                on_ret(self, cur_sb, rv)
            }
            Terminator::Trap(reason) => {
                self.blocks[cur_sb].term = Terminator::Trap(reason.clone());
                true
            }
            Terminator::Jmp(t) => {
                let mut next_bps = Vec::with_capacity(t.args.len());
                for a in &t.args {
                    let Some(v) = Self::lookup(a, params, ret_b, bps, &regs) else {
                        return false;
                    };
                    next_bps.push(v);
                }
                let child_sb = self.new_block();
                self.blocks[cur_sb].term = Terminator::Jmp(crate::ir::BranchTarget {
                    block: child_sb as u32,
                    args: vec![],
                });
                self.lower_region_from(
                    region,
                    t.block as usize,
                    0,
                    child_sb,
                    params,
                    ret_b,
                    &next_bps,
                    regs,
                    depth,
                    on_ret,
                )
            }
            Terminator::Br {
                cond,
                then_target,
                else_target,
            } => {
                let Some(AdtVal::Scalar(c_op)) = Self::lookup(cond, params, ret_b, bps, &regs)
                else {
                    return false;
                };
                let mut then_bps = Vec::with_capacity(then_target.args.len());
                for a in &then_target.args {
                    let Some(v) = Self::lookup(a, params, ret_b, bps, &regs) else {
                        return false;
                    };
                    then_bps.push(v);
                }
                let mut else_bps = Vec::with_capacity(else_target.args.len());
                for a in &else_target.args {
                    let Some(v) = Self::lookup(a, params, ret_b, bps, &regs) else {
                        return false;
                    };
                    else_bps.push(v);
                }
                let then_sb = self.new_block();
                let else_sb = self.new_block();
                self.blocks[cur_sb].term = Terminator::Br {
                    cond: c_op,
                    then_target: crate::ir::BranchTarget {
                        block: then_sb as u32,
                        args: vec![],
                    },
                    else_target: crate::ir::BranchTarget {
                        block: else_sb as u32,
                        args: vec![],
                    },
                };
                self.lower_region_from(
                    region,
                    then_target.block as usize,
                    0,
                    then_sb,
                    params,
                    ret_b,
                    &then_bps,
                    regs.clone(),
                    depth,
                    on_ret,
                ) && self.lower_region_from(
                    region,
                    else_target.block as usize,
                    0,
                    else_sb,
                    params,
                    ret_b,
                    &else_bps,
                    regs,
                    depth,
                    on_ret,
                )
            }
            Terminator::Match { scrutinee, arms } => {
                let Some(AdtVal::Sum { tag, variants }) =
                    Self::lookup(scrutinee, params, ret_b, bps, &regs)
                else {
                    return false;
                };
                if arms.len() != variants.len() || arms.len() < 2 {
                    return false;
                }
                // Static constant-tag shortcut (e.g. matching on `Some(x)`)
                if let Operand::I64(known_k) = tag {
                    let k = known_k as usize;
                    if k >= arms.len() {
                        return false;
                    }
                    let arm = &arms[k];
                    let mut arm_bps = Vec::with_capacity(1 + arm.args.len());
                    arm_bps.push(variants[k].clone());
                    for a in &arm.args {
                        let Some(v) = Self::lookup(a, params, ret_b, bps, &regs) else {
                            return false;
                        };
                        arm_bps.push(v);
                    }
                    let arm_sb = self.new_block();
                    self.blocks[cur_sb].term = Terminator::Jmp(crate::ir::BranchTarget {
                        block: arm_sb as u32,
                        args: vec![],
                    });
                    return self.lower_region_from(
                        region,
                        arm.block as usize,
                        0,
                        arm_sb,
                        params,
                        ret_b,
                        &arm_bps,
                        regs,
                        depth,
                        on_ret,
                    );
                }

                // General path-guarded tag dispatch chain `tag == 0 ? arm_0 : (tag == 1 ? arm_1 : ...)`
                let mut dispatch_sb = cur_sb;
                for k in 0..arms.len() {
                    let arm = &arms[k];
                    let mut arm_bps = Vec::with_capacity(1 + arm.args.len());
                    arm_bps.push(variants[k].clone());
                    for a in &arm.args {
                        let Some(v) = Self::lookup(a, params, ret_b, bps, &regs) else {
                            return false;
                        };
                        arm_bps.push(v);
                    }
                    if k + 1 == arms.len() {
                        if !self.lower_region_from(
                            region,
                            arm.block as usize,
                            0,
                            dispatch_sb,
                            params,
                            ret_b,
                            &arm_bps,
                            regs.clone(),
                            depth,
                            on_ret,
                        ) {
                            return false;
                        }
                    } else {
                        let eq_k = self
                            .emit_in(dispatch_sb, InstOp::Eq(tag.clone(), Operand::I64(k as i64)));
                        let arm_sb = self.new_block();
                        let next_dispatch_sb = self.new_block();
                        self.blocks[dispatch_sb].term = Terminator::Br {
                            cond: eq_k,
                            then_target: crate::ir::BranchTarget {
                                block: arm_sb as u32,
                                args: vec![],
                            },
                            else_target: crate::ir::BranchTarget {
                                block: next_dispatch_sb as u32,
                                args: vec![],
                            },
                        };
                        if !self.lower_region_from(
                            region,
                            arm.block as usize,
                            0,
                            arm_sb,
                            params,
                            ret_b,
                            &arm_bps,
                            regs.clone(),
                            depth,
                            on_ret,
                        ) {
                            return false;
                        }
                        dispatch_sb = next_dispatch_sb;
                    }
                }
                true
            }
        }
    }
}

fn try_prove_with_adt_cfg_scalarizer_ext(
    node: &Node,
    module: &Module,
    allow_effect_ops: bool,
) -> Proof {
    match try_prove_with_adt_cfg_mode(node, module, allow_effect_ops, true) {
        Proof::Unproven => try_prove_with_adt_cfg_mode(node, module, allow_effect_ops, false),
        proof => proof,
    }
}

fn try_prove_with_adt_cfg_mode(
    node: &Node,
    module: &Module,
    allow_effect_ops: bool,
    prefer_modular_proven: bool,
) -> Proof {
    if node.is_recursive() || node.has_holes() || has_unmodeled_checks(node) {
        return Proof::Unproven;
    }
    if !allow_effect_ops && !node.effects.is_empty() {
        return Proof::Unproven;
    }
    if node.effects.contains(&crate::ir::Effect::Diverge) {
        return Proof::Unproven;
    }
    let mode = FlatMode {
        allow_effect_ops,
        prefer_modular_proven,
        contracts: false,
        budget: Budget::normal(),
    };
    prove_flat(node, module, mode, &mut |b, entry, params| {
        lower_body_and_post(b, node, entry, params)
    })
}

struct FlatMode {
    allow_effect_ops: bool,
    prefer_modular_proven: bool,
    contracts: bool,
    budget: Rc<Budget>,
}

/// Lowers the body from block `entry` and checks the postcondition at every return.
fn lower_body_and_post(
    b: &mut AdtCfgBuilder<'_>,
    node: &Node,
    entry: usize,
    params: &[AdtVal],
) -> bool {
    let Some(body) = &node.body else {
        return false;
    };
    let mut body_ret_cb = |b: &mut AdtCfgBuilder<'_>, leaf_sb: usize, ret_av: AdtVal| -> bool {
        if let Some(post) = &node.post {
            let mut post_cb =
                |b2: &mut AdtCfgBuilder<'_>, p_leaf_sb: usize, p_val: AdtVal| -> bool {
                    let AdtVal::Scalar(p_bool) = p_val else {
                        return false;
                    };
                    b2.emit_in(p_leaf_sb, InstOp::Assert(p_bool));
                    b2.blocks[p_leaf_sb].term = Terminator::Ret(Operand::Bool(true));
                    true
                };
            b.lower_region_from(
                post,
                0,
                0,
                leaf_sb,
                params,
                Some(&ret_av),
                &[],
                BTreeMap::new(),
                1,
                &mut post_cb,
            )
        } else {
            b.blocks[leaf_sb].term = Terminator::Ret(Operand::Bool(true));
            true
        }
    };
    b.lower_region_from(
        body,
        0,
        0,
        entry,
        params,
        None,
        &[],
        BTreeMap::new(),
        0,
        &mut body_ret_cb,
    )
}

/// Flattens the parameters of `node`, lets `build` write what has to be shown as asserts in
/// straight-line scalar code, and proves that code under the precondition of `node`.
fn prove_flat<'a>(
    node: &Node,
    module: &'a Module,
    mode: FlatMode,
    build: &mut dyn FnMut(&mut AdtCfgBuilder<'a>, usize, &[AdtVal]) -> bool,
) -> Proof {
    let mut flat_params = Vec::new();
    let mut param_avs = Vec::with_capacity(node.params.len());
    let mut tag_bounds = Vec::new();
    let mut cursor = 0u32;
    for p in &node.params {
        let mut p_leaves = Vec::new();
        if flatten_adt_type_leaves(p, &mut p_leaves) {
            let Some(av) = build_adt_param_val(p, &mut cursor, &mut tag_bounds) else {
                return Proof::Unproven;
            };
            flat_params.extend(p_leaves);
            param_avs.push(av);
        } else {
            param_avs.push(AdtVal::Opaque(p.canonicalize(), None));
        }
    }
    let mut lengths = Vec::new();
    if mode.contracts {
        for value in &mut param_avs {
            name_lengths(value, &mut cursor, &mut lengths);
        }
        flat_params.resize(cursor as usize, Type::I64);
    }

    // 1. Build scalar `flat_body` FIRST so any modular `Proven` callee calls allocate their
    // unconstrained return `extra_params` before we finalize `flat_params` & `flat_pre`!
    let mut body_builder = AdtCfgBuilder::new(
        module,
        cursor,
        mode.allow_effect_ops,
        mode.prefer_modular_proven,
    );
    body_builder.contracts = mode.contracts;
    body_builder.budget = Rc::clone(&mode.budget);
    let body_entry = body_builder.new_block();
    if !build(&mut body_builder, body_entry, &param_avs) {
        return Proof::Unproven;
    }

    flat_params.extend(body_builder.extra_params);
    tag_bounds.extend(body_builder.extra_tag_bounds);
    lengths.extend(body_builder.lengths);
    let total_flat_cursor = flat_params.len() as u32;

    // 2. Build scalar `flat_pre` (conjoining Sum tag domain invariants `0 <= $tag < k`)
    let mut pre_builder =
        AdtCfgBuilder::new(module, total_flat_cursor, false, mode.prefer_modular_proven);
    pre_builder.contracts = mode.contracts;
    pre_builder.budget = Rc::clone(&mode.budget);
    let pre_entry = pre_builder.new_block();
    let mut domain = Vec::new();
    for (tag_op, k) in &tag_bounds {
        let ge0 = pre_builder.emit_in(pre_entry, InstOp::Ge(tag_op.clone(), Operand::I64(0)));
        let ltk = pre_builder.emit_in(
            pre_entry,
            InstOp::Lt(tag_op.clone(), Operand::I64(*k as i64)),
        );
        domain.push(pre_builder.emit_in(pre_entry, InstOp::And(ge0, ltk)));
    }
    for len in lengths {
        domain.push(pre_builder.emit_in(pre_entry, InstOp::Ge(len, Operand::I64(0))));
    }
    let tag_cond = domain
        .into_iter()
        .reduce(|acc, ok| pre_builder.emit_in(pre_entry, InstOp::And(acc, ok)));

    let flat_pre = if let Some(pre) = &node.pre {
        let mut pre_ret_cb = |b: &mut AdtCfgBuilder<'_>, leaf_sb: usize, val: AdtVal| -> bool {
            let AdtVal::Scalar(p_op) = val else {
                return false;
            };
            let combined = match &tag_cond {
                None => p_op,
                Some(tc) => b.emit_in(leaf_sb, InstOp::And(tc.clone(), p_op)),
            };
            b.blocks[leaf_sb].term = Terminator::Ret(combined);
            true
        };
        if !pre_builder.lower_region_from(
            pre,
            0,
            0,
            pre_entry,
            &param_avs,
            None,
            &[],
            BTreeMap::new(),
            0,
            &mut pre_ret_cb,
        ) {
            return Proof::Unproven;
        }
        Some(Region {
            blocks: pre_builder.blocks,
        })
    } else if let Some(tc) = tag_cond {
        pre_builder.blocks[pre_entry].term = Terminator::Ret(tc);
        Some(Region {
            blocks: pre_builder.blocks,
        })
    } else {
        None
    };

    // Fresh unknowns introduced by the precondition are independent
    // of body values. Omitting their tag bounds only widens the domain.
    flat_params.extend(pre_builder.extra_params);
    let synth = Node {
        id: node.id,
        kind: NodeKind::Fn,
        params: flat_params,
        return_type: Type::Bool,
        effects: Default::default(),
        dec: None,
        pre: flat_pre,
        post: None,
        body: Some(Region {
            blocks: body_builder.blocks,
        }),
        mocks: Default::default(),
        scc_members: vec![],
    };

    try_prove_with_zones(&synth, true, mode.contracts.then_some(mode.budget))
}

/// Proves a function by induction on its measure, and lets it use the contracts of the functions
/// it calls (`tactic.measure_induction`).
///
/// For a function with precondition `P`, postcondition `Q` and measure `D`, assume for every `y`
/// with `P(y)` and `0 <= D(y) < D(x)` that `f(y)` returns without a trap and satisfies `Q`.
/// It remains to show, for every `x` with `P(x)`, that the body doesn't trap, that each self call
/// meets `P` and `0 <= D(y) < D(x)`, and that the result satisfies `Q`. The VM enforces the same
/// three conditions at run time. Mutual recursion and loops written as blocks are not covered.
fn try_prove_by_measure_induction(node: &Node, module: &Module) -> Proof {
    if node.effects.contains(&crate::ir::Effect::Diverge) || node.has_holes() {
        return Proof::Unproven;
    }
    let allow_effect_ops = !node.effects.is_empty();
    if let Some((step, indexed)) = fold_step(node) {
        return prove_fold_contract(node, step, indexed, module);
    }
    let block_checks = node.regions().into_iter().any(|(_, r)| {
        r.blocks
            .iter()
            .any(|b| b.is_loop || b.inv.is_some() || b.dec.is_some())
    });
    let calls_itself = |region: &Region| {
        region.blocks.iter().any(|b| {
            b.insts
                .iter()
                .any(|i| matches!(i.op, InstOp::Call(CallTarget::SelfNode, _)))
        })
    };
    let calls = |region: &Region| {
        region.blocks.iter().any(|b| {
            b.insts
                .iter()
                .any(|i| matches!(i.op, InstOp::Call(CallTarget::Node(_), _)))
        })
    };
    let contract_recursion = [&node.pre, &node.post, &node.dec]
        .into_iter()
        .flatten()
        .any(calls_itself);
    if !node.scc_members.is_empty()
        || block_checks
        || contract_recursion
        || (node.is_recursive() && node.dec.is_none())
    {
        return Proof::Unproven;
    }
    let Some(own) = module.nodes.get(&node.id) else {
        return Proof::Unproven;
    };
    let halves = node.dec.is_some()
        && node.body.iter().flat_map(|r| &r.blocks).any(|b| {
            b.insts
                .iter()
                .any(|i| matches!(i.op, InstOp::Div(_, Operand::I64(2..))))
        });
    for budget in [
        Budget::normal(),
        Budget::new(LARGE_LOWER_STEPS, LARGE_INDUCTION_WORK),
    ] {
        for prefer_modular_proven in [true, false] {
            let mode = FlatMode {
                allow_effect_ops,
                prefer_modular_proven,
                contracts: true,
                budget: Rc::clone(&budget),
            };
            let proof = prove_flat(node, module, mode, &mut |b, entry, params| {
                // The precondition holds here. Its calls and those of the body share their results.
                let Some(mut entry) = b.suppose(
                    node.pre.as_ref().filter(|p| calls(p)),
                    entry,
                    params,
                    None,
                    0,
                ) else {
                    return false;
                };
                if let Some(dec) = &node.dec {
                    let AdtVal::Scalar(measure) = b.fresh(&Type::I64) else {
                        return false;
                    };
                    let named =
                        b.with_contract(dec, entry, params, None, 0, &mut |b, leaf, value| {
                            let same = b.emit_in(leaf, InstOp::Eq(measure.clone(), value));
                            b.assume(leaf, same)
                        });
                    let Some(after) = named else {
                        return false;
                    };
                    entry = after;
                    b.own = Some((own, measure));
                }
                lower_body_and_post(b, node, entry, params)
            });
            if proof != Proof::Unproven {
                return proof;
            }
        }
        if !halves || !budget.ran_out.get() {
            break;
        }
    }
    Proof::Unproven
}

/// Proves a generated fold whose step function has a precondition `P(acc, element, rest)`.
/// The loop runs over any list, so `P` has to hold for every element: first for the initial
/// value if the list isn't empty, then for each result of a step that itself met `P`.
///
/// An indexed fold has `P(acc, position, element, rest)`. The first position is 0, and each step
/// is followed by one at the next position if that is still below the length. So `P` can relate
/// the accumulator to the position.
fn prove_fold_contract(node: &Node, step: NodeId, indexed: bool, module: &Module) -> Proof {
    let Some(step) = module.nodes.get(&step) else {
        return Proof::Unproven;
    };
    if node.post.is_some()
        || has_unmodeled_checks(node)
        || !matches!(
            module.certs.get(&step.id),
            Some(VerificationCert::Proven { .. })
        )
    {
        return Proof::Unproven;
    }
    let mode = FlatMode {
        allow_effect_ops: !node.effects.is_empty(),
        prefer_modular_proven: true,
        contracts: true,
        budget: Budget::normal(),
    };
    prove_flat(node, module, mode, &mut |b, entry, params| {
        let [AdtVal::Opaque(_, Some(len)), init, env @ ..] = params else {
            return false;
        };
        let mut steps = || -> Option<usize> {
            let pre = step.pre.as_ref();
            let not_empty = b.emit_in(entry, InstOp::Gt(len.clone(), Operand::I64(0)));
            let sb = b.assume(entry, not_empty);
            let start = indexed.then_some(Operand::I64(0));
            let first = b.any_step_args(node, step, Some(init), start, env);
            let mut sb = b.require(pre, sb, &first, 0)?;
            // A position `i` that has a next one: `0 <= i` and `i < len - 1`, where `len > 0`.
            let mut at = None;
            let mut then = None;
            if indexed {
                let i = b.any_position();
                let from_start = b.emit_in(sb, InstOp::Ge(i.clone(), Operand::I64(0)));
                sb = b.assume(sb, from_start);
                let last = b.emit_in(sb, InstOp::Sub(len.clone(), Operand::I64(1)));
                let has_next = b.emit_in(sb, InstOp::Lt(i.clone(), last));
                sb = b.assume(sb, has_next);
                then = Some(b.emit_in(sb, InstOp::Add(i.clone(), Operand::I64(1))));
                at = Some(i);
            }
            let earlier = b.any_step_args(node, step, None, at, env);
            let sb = b.suppose(pre, sb, &earlier, None, 0)?;
            let acc = b.fresh(&step.return_type);
            let sb = b.suppose(step.post.as_ref(), sb, &earlier, Some(&acc), 0)?;
            let next = b.any_step_args(node, step, Some(&acc), then, env);
            b.require(pre, sb, &next, 0)
        };
        let Some(end) = steps() else {
            return false;
        };
        b.blocks[end].term = Terminator::Ret(Operand::Bool(true));
        true
    })
}

fn try_prove_with_adt_cfg_scalarizer(node: &Node, module: &Module) -> Proof {
    try_prove_with_adt_cfg_scalarizer_ext(node, module, false)
}

/// Structurally proves canonical total collection combinators (`range`, `map`, `fold`, `filter`)
/// over bounded `0 <= idx < len <= i64::MAX` induction without manual loop verification boilerplate.
fn try_prove_structural_combinator(node: &Node, module: &Module) -> bool {
    if !node.effects.is_empty()
        || node.is_recursive()
        || node.has_holes()
        || node.pre.is_some()
        || node.post.is_some()
        || has_unmodeled_checks(node)
    {
        return false;
    }
    let Some(body) = &node.body else {
        return false;
    };

    // Both range and tabulate use this counted loop. The induction requires
    // the *actual* guards and edge arguments to carry 0 <= idx <= count.
    // Matching the instruction list alone would let an unrelated value
    // replace the increment or force entry into the loop for negative counts.
    if let [entry, header, step, done] = body.blocks.as_slice() {
        use Operand::{BlockParam as Bp, Param, Reg, I64};
        let Type::List(elem) = node.return_type.canonicalize() else {
            return false;
        };
        let list = Type::List(elem.clone());
        let ([empty, positive], [remaining, more], [value, push, inc]) = (
            entry.insts.as_slice(),
            header.insts.as_slice(),
            step.insts.as_slice(),
        ) else {
            return false;
        };

        let count = match &value.op {
            InstOp::WAdd(Param(0), Bp(0))
                if node.params == [Type::I64, Type::I64] && *elem == Type::I64 =>
            {
                Param(1)
            }
            InstOp::Call(CallTarget::Node(id), args)
                if node.params.first() == Some(&Type::I64)
                    && args.first() == Some(&Bp(0))
                    && args.len() == node.params.len()
                    && args
                        .iter()
                        .enumerate()
                        .skip(1)
                        .all(|(i, arg)| *arg == Param(i as u32))
                    && module
                        .nodes
                        .get(id)
                        .is_some_and(|f| f.effects.is_empty() && f.pre.is_none())
                    && matches!(module.certs.get(id), Some(VerificationCert::Proven { .. })) =>
            {
                Param(0)
            }
            _ => return false,
        };
        return entry.params.is_empty()
            && !entry.is_loop
            && empty.op == InstOp::ListNew(*elem)
            && positive.op == InstOp::Gt(count.clone(), I64(0))
            && matches!(&entry.term,
                Terminator::Br { cond, then_target, else_target }
                    if *cond == Reg(positive.dst)
                    && then_target.block == 1 && then_target.args == [I64(0), Reg(empty.dst)]
                    && else_target.block == 3 && else_target.args == [Reg(empty.dst)])
            && header.params == [Type::I64, list.clone()]
            && header.is_loop
            && remaining.op == InstOp::Sub(count.clone(), Bp(0))
            && header.dec == Some(Reg(remaining.dst))
            && more.op == InstOp::Lt(Bp(0), count)
            && matches!(&header.term,
                Terminator::Br { cond, then_target, else_target }
                    if *cond == Reg(more.dst)
                    && then_target.block == 2 && then_target.args == [Bp(0), Bp(1)]
                    && else_target.block == 3 && else_target.args == [Bp(1)])
            && step.params == [Type::I64, list.clone()]
            && !step.is_loop
            && push.op == InstOp::ListPush(Bp(1), Reg(value.dst))
            && inc.op == InstOp::Add(Bp(0), I64(1))
            && matches!(&step.term, Terminator::Jmp(t)
                if t.block == 1 && t.args == [Reg(inc.dst), Reg(push.dst)])
            && done.params == [list]
            && !done.is_loop
            && done.insts.is_empty()
            && done.term == Terminator::Ret(Bp(0));
    }

    let Some(b4) = sequence_loop_step(node) else {
        return false;
    };

    // Check `b4` (`^0: elem_ty, ^1: idx, ^2: acc_ty`): every instruction is either a `Call` to an
    // unconditionally `Proven` (`pre == None`, pure) step function, `ListPush`, `Sel`, or `add(^1, 1)`!
    let mut saw_idx_inc: Option<u32> = None;
    for inst in &b4.insts {
        match &inst.op {
            InstOp::Call(CallTarget::Node(step_id), _) => {
                let Some(step_fn) = module.nodes.get(step_id) else {
                    return false;
                };
                if !step_fn.effects.is_empty()
                    || step_fn.pre.is_some()
                    || !matches!(
                        module.certs.get(step_id),
                        Some(VerificationCert::Proven { .. })
                    )
                {
                    return false;
                }
            }
            InstOp::ListPush(_, _) | InstOp::Sel(_, _, _) | InstOp::Copy(_) => {}
            InstOp::Add(Operand::BlockParam(1), Operand::I64(1)) => {
                saw_idx_inc = Some(inst.dst);
            }
            _ => return false,
        }
    }
    let Some(inc_dst) = saw_idx_inc else {
        return false;
    };
    matches!(
        &b4.term,
        Terminator::Jmp(t) if t.block == 1 && t.args.len() == 2 && t.args[0] == Operand::Reg(inc_dst)
    )
}

/// The step block of a generated `map`, `fold` or `filter` over `$0: List(T)` or `$0: Bytes`, if
/// the function is one. Its six blocks are entry, loop, get, none, some and done. Contracts and the
/// step itself are left to the caller. Bytes have `bytes_len` and `byte_at` where a list has
/// `list_len` and `list_get`: a length from 0 to `i64::MAX`, and an element at every index below it.
fn sequence_loop_step(node: &Node) -> Option<&crate::ir::Block> {
    use Operand::{BlockParam, Param};
    let body = node.body.as_ref()?;
    let (elem_ty, length, element) = match node.params.first()?.canonicalize() {
        Type::List(elem_ty) => (
            *elem_ty,
            InstOp::ListLen(Param(0)),
            InstOp::ListGet(Param(0), BlockParam(0)),
        ),
        Type::Bytes => (
            Type::I64,
            InstOp::BytesLen(Param(0)),
            InstOp::ByteAt(Param(0), BlockParam(0)),
        ),
        _ => return None,
    };
    if body.blocks.len() != 6 {
        return None;
    }
    let b0 = &body.blocks[0];
    let b1 = &body.blocks[1];
    let b2 = &body.blocks[2];
    let b3 = &body.blocks[3];
    let b4 = &body.blocks[4];
    let b5 = &body.blocks[5];
    let acc_ty = node.return_type.canonicalize();

    let len_reg = b0.insts.iter().find(|i| i.op == length)?.dst;
    let b0_total = b0
        .insts
        .iter()
        .all(|i| i.op == length || matches!(i.op, InstOp::ListNew(_) | InstOp::Copy(_)))
        && matches!(
            &b0.term,
            Terminator::Jmp(t) if t.block == 1 && t.args.first() == Some(&Operand::I64(0)) && t.args.len() == 2
        );
    let b1_ok = b1.params == [Type::I64, acc_ty.clone()]
        && b1.is_loop
        && b1.insts.len() == 2
        && matches!(
            b1.insts[0].op,
            InstOp::Sub(Operand::Reg(lr), Operand::BlockParam(0)) if lr == len_reg
        )
        && b1.dec == Some(Operand::Reg(b1.insts[0].dst))
        && matches!(
            b1.insts[1].op,
            InstOp::Lt(Operand::BlockParam(0), Operand::Reg(lr)) if lr == len_reg
        )
        && matches!(
            &b1.term,
            Terminator::Br {
                cond,
                then_target,
                else_target,
            } if *cond == Operand::Reg(b1.insts[1].dst)
                && then_target.block == 2
                && then_target.args == [Operand::BlockParam(0), Operand::BlockParam(1)]
                && else_target.block == 5
                && else_target.args == [Operand::BlockParam(1)]
        );
    let b2_ok = b2.params == [Type::I64, acc_ty.clone()]
        && !b2.is_loop
        && b2.insts.len() == 1
        && b2.insts[0].op == element
        && matches!(
            &b2.term,
            Terminator::Match { scrutinee, arms }
                if *scrutinee == Operand::Reg(b2.insts[0].dst)
                    && arms.len() == 2
                    && arms[0].block == 3
                    && arms[0].args == [Operand::BlockParam(1)]
                    && arms[1].block == 4
                    && arms[1].args == [Operand::BlockParam(0), Operand::BlockParam(1)]
        );
    let b3_ok = b3.params == [Type::Unit, acc_ty.clone()]
        && b3.insts.is_empty()
        && b3.term == Terminator::Ret(Operand::BlockParam(1));
    let b5_ok = b5.params == [acc_ty.clone()]
        && b5.insts.is_empty()
        && b5.term == Terminator::Ret(Operand::BlockParam(0));

    (b0_total
        && b1_ok
        && b2_ok
        && b3_ok
        && b5_ok
        && b4.params == [elem_ty, Type::I64, acc_ty]
        && !b4.is_loop)
        .then_some(b4)
}

/// The step function of a generated `fold`, `acc = step(acc, element, ...rest)` for each element,
/// and false. Or that of a `foldi`, `acc = step(acc, position, element, ...rest)`, and true.
fn fold_step(node: &Node) -> Option<(NodeId, bool)> {
    use Operand::{BlockParam, Param, Reg, I64};
    let step = sequence_loop_step(node)?;
    let [call, next] = step.insts.as_slice() else {
        return None;
    };
    let InstOp::Call(CallTarget::Node(id), args) = &call.op else {
        return None;
    };
    let entry = &node.body.as_ref()?.blocks[0];
    let rest: Vec<_> = (2..node.params.len()).map(|i| Param(i as u32)).collect();
    let passes = |handed: &[Operand]| args.iter().eq(handed.iter().chain(&rest));
    let indexed = passes(&[BlockParam(2), BlockParam(1), BlockParam(0)]);
    ((indexed || passes(&[BlockParam(2), BlockParam(0)]))
        && next.op == InstOp::Add(BlockParam(1), I64(1))
        && matches!(&entry.term, Terminator::Jmp(t) if t.args == [I64(0), Param(1)])
        && matches!(&step.term, Terminator::Jmp(t)
            if t.block == 1 && t.args == [Reg(next.dst), Reg(call.dst)]))
    .then_some((*id, indexed))
}

/// Enforces the Zero-Crash Proof-Carrying Total Compilation Gate (`--strict-total` / `build-total`):
/// 1. Forbids typed holes (`?h`),
/// 2. Forbids `Effect::Diverge` (all loops and recursion must be provably terminating),
/// 3. Requires 100% of pure `fn` declarations to earn deductive `VerificationCert::Proven`,
/// 4. Requires all effectful `fn` entrypoints to be proven free of arithmetic/contract/explicit traps,
/// 5. Executes every `test` that mocks all its effects or has none, and requires 100% pass. The others are named in `module.not_run`.
pub fn verify_total_proof_gate(module: &mut Module, opts: &VerifyOptions) -> TotalProofReport {
    verify_total_proof_gate_with_trusted_certs(module, opts, &BTreeMap::new())
}

pub fn verify_total_proof_gate_with_trusted_certs(
    module: &mut Module,
    opts: &VerifyOptions,
    trusted_proven: &BTreeMap<NodeId, VerificationCert>,
) -> TotalProofReport {
    let mut diags = Vec::new();
    module.total_proven = false;

    if module.has_holes() {
        for (id, node) in &module.nodes {
            if node.has_holes() {
                diags.push(
                    Diagnostic::error(
                        "E_TOTAL_PARTIAL_FORBIDDEN",
                        "strict total mode forbids unfilled typed holes ('?h')",
                    )
                    .node(id.to_hex())
                    .alias_opt(module.primary_alias(id)),
                );
            }
        }
    }

    for (id, node) in &module.nodes {
        if node.effects.contains(&crate::ir::Effect::Diverge) {
            diags.push(
                Diagnostic::error(
                    "E_TOTAL_DIVERGE_FORBIDDEN",
                    "strict total mode forbids 'diverge' effect; all functions and tests must be provably terminating",
                )
                .node(id.to_hex())
                .alias_opt(module.primary_alias(id)),
            );
        }
    }

    if !diags.is_empty() {
        return TotalProofReport {
            passed: false,
            total_fn_count: module
                .nodes
                .values()
                .filter(|n| n.kind == NodeKind::Fn)
                .count(),
            proven_pure_fn_count: 0,
            verified_effectful_fn_count: 0,
            passed_compile_time_tests: 0,
            reports: Vec::new(),
            diagnostics: diags,
        };
    }

    let mut strict_opts = opts.clone();
    strict_opts
        .enabled_tactics
        .insert("tactic.tuple_scalarize".to_owned());
    strict_opts
        .enabled_tactics
        .insert("tactic.adt_scalarize".to_owned());
    strict_opts
        .enabled_tactics
        .insert("tactic.structural_induction".to_owned());
    strict_opts
        .enabled_tactics
        .insert("tactic.tuple_bound_sampling".to_owned());
    strict_opts
        .enabled_tactics
        .insert("tactic.acyclic_select_join_coalescing".to_owned());
    strict_opts
        .enabled_tactics
        .insert("tactic.measure_induction".to_owned());

    let reports = verify_module_with_trusted_certs(module, &strict_opts, trusted_proven);
    diags.extend(refuted_diagnostics(&reports));

    let mut total_fn_count = 0usize;
    let mut proven_pure_fn_count = 0usize;

    for (id, node) in &module.nodes {
        if node.kind != NodeKind::Fn {
            continue;
        }
        total_fn_count += 1;
        if node.effects.is_empty() {
            match module.certs.get(id) {
                Some(VerificationCert::Proven { .. }) => {
                    proven_pure_fn_count += 1;
                }
                Some(VerificationCert::Refuted { .. }) => {
                    // Already converted into `E_COUNTEREXAMPLE` above
                }
                other => {
                    diags.push(
                        Diagnostic::error(
                            "E_TOTAL_UNPROVEN",
                            format!(
                                "strict total mode requires deductive proof of zero crashes/overflows across all 2^64 inputs (got {other:?})"
                            ),
                        )
                        .node(id.to_hex())
                        .alias_opt(module.primary_alias(id)),
                    );
                }
            }
        }
    }

    let (verified_effectful_fn_count, refused) = prove_effectful_fns(module, &BTreeMap::new());
    diags.extend(refused);
    for id in effectful_fns(module) {
        module.certs.remove(&id);
    }

    module.guarded = check_guards(module, &opts.guards, &mut diags);

    let mut passed_tests = 0usize;
    if diags.is_empty() {
        let (inside, outside) = tests_inside(module);
        module.not_run = outside;
        let mut vm_cfg = VmConfig::pure_default();
        vm_cfg.max_steps = 10_000_000;
        let test_reps = crate::vm::run_selected_tests(module, &vm_cfg, Some(&inside));
        for tr in test_reps {
            if tr.passed() {
                passed_tests += 1;
            } else if let Some(d) = tr.diagnostic {
                diags.push(d);
            }
        }
    }

    if diags.is_empty() && passed_tests == 0 && !has_functions(module) {
        diags.push(Diagnostic::error(
            E_EMPTY_MODULE,
            "strict total mode found no function to prove and no pure test to run",
        ));
    }

    let passed = diags.is_empty();
    if passed {
        module.total_proven = true;
    }

    TotalProofReport {
        passed,
        total_fn_count,
        proven_pure_fn_count,
        verified_effectful_fn_count,
        passed_compile_time_tests: passed_tests,
        reports,
        diagnostics: diags,
    }
}

/// A guarded effect may stand only in the functions that the operator names. An id covers the whole
/// function, its precondition and all it calls, so what the operator has read is what acts. What it
/// does with its arguments is for that reader to judge, who gets the list of these functions.
fn check_guards(
    module: &Module,
    guards: &[(crate::ir::Effect, NodeId)],
    diags: &mut Vec<Diagnostic>,
) -> Vec<GuardedFn> {
    let mut found = Vec::new();
    for effect in crate::ir::Effect::ALL {
        let named: Vec<_> = guards.iter().filter(|g| g.0 == effect).collect();
        for (id, node) in &module.nodes {
            if named.is_empty() || !acts(node, effect) {
                continue;
            }
            let alias = module.primary_alias(id);
            if named.iter().any(|g| g.1 == *id) {
                found.push(GuardedFn {
                    effect: effect.as_str().to_owned(),
                    node_id: id.to_hex(),
                    alias: alias.map(str::to_owned),
                });
                continue;
            }
            let effect = effect.as_str();
            let kind = match node.kind {
                NodeKind::Fn => "function",
                NodeKind::Test => "test",
            };
            diags.push(
                Diagnostic::error(
                    "E_EFFECT_UNGUARDED",
                    format!(
                        "this {kind} performs {effect}, and no '--guard {effect}=ID' names it: read it and what it calls before you allow it"
                    ),
                )
                .node(id.to_hex())
                .alias_opt(alias),
            );
        }
    }
    found
}

/// True if the test has a mock for the effect, which then stays inside.
fn is_mocked(test: &Node, effect: crate::ir::Effect) -> bool {
    use crate::ir::Effect;
    match effect {
        Effect::Clock => test.mocks.clock.is_some(),
        Effect::Rand => test.mocks.rand.is_some(),
        Effect::Net => !test.mocks.net.is_empty(),
        Effect::FsRead | Effect::FsWrite => !test.mocks.fs.is_empty(),
        Effect::Diverge | Effect::IoOut => false,
    }
}

/// The tests that need no permission, and the names of the others in order.
pub(crate) fn tests_inside(module: &Module) -> (BTreeSet<NodeId>, Vec<String>) {
    let stays = |test: &Node| test.effects.iter().all(|&effect| is_mocked(test, effect));
    let tests = module.nodes.iter();
    let tests = tests.filter(|(_, n)| n.kind == NodeKind::Test);
    let (inside, outside): (Vec<_>, Vec<_>) = tests.partition(|(_, test)| stays(test));
    let names: BTreeSet<_> = outside.iter().map(|(id, _)| module.label(id)).collect();
    let inside = inside.into_iter().map(|(id, _)| *id).collect();
    (inside, names.into_iter().collect())
}

/// True if the function or test performs the effect itself.
fn acts(node: &Node, effect: crate::ir::Effect) -> bool {
    let mocked = node.kind == NodeKind::Test && is_mocked(node, effect);
    let mut insts = node
        .body
        .iter()
        .flat_map(|r| &r.blocks)
        .flat_map(|b| &b.insts);
    !mocked && insts.any(|i| performs(&i.op) == Some(effect))
}

/// The effect an instruction performs itself. Calls are judged in the function they reach.
fn performs(op: &InstOp) -> Option<crate::ir::Effect> {
    use crate::ir::Effect;
    Some(match op {
        InstOp::Emit(_) => Effect::IoOut,
        InstOp::ClockNow => Effect::Clock,
        InstOp::RandI64 => Effect::Rand,
        InstOp::FsRead(_) => Effect::FsRead,
        InstOp::NetCall(_, _) => Effect::Net,
        InstOp::FsWrite(_, _, _) | InstOp::FsRename(_, _) | InstOp::FsRemove(_) => Effect::FsWrite,
        _ => return None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_concrete_failure_overrules_a_wrong_proof() {
        let checked = |source: &str| {
            let result = crate::Compiler::without_cache().compile_wire(source.as_bytes(), "t.bfc");
            result.module.unwrap()
        };
        let confirm = |module: &Module| {
            let node = module.resolve_node("f").unwrap();
            let opts = VerifyOptions::strict_total();
            confirm_proof(module, node, &[None], &opts, "wrong-tactic")
        };
        // Claim a proof for a function that divides by zero, as a broken tactic would.
        let VerificationCert::Refuted {
            failure_code,
            diagnostic,
            ..
        } = confirm(&checked("module m\nfn f(i)->i = (/ 10 $0)"))
        else {
            panic!("the wrong proof was kept");
        };
        assert_eq!(failure_code, "E_DIV_ZERO");
        assert_eq!(diagnostic.details["overruled_proof"], "wrong-tactic");
        let sound = checked("module m\nfn f(i)->i = (w+ 10 $0)");
        assert!(matches!(confirm(&sound), VerificationCert::Proven { .. }));
    }
}
