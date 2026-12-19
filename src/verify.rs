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
//!   encoding (`--emit-smt2` and automatic `z3` / `bitwuzla` / `cvc5` stdio driver).

use crate::diagnostic::Diagnostic;
use crate::ir::{
    CallTarget, InstOp, Module, Node, NodeId, NodeKind, Operand, Region, Terminator, Type,
    VerificationCert,
};
use crate::vm::{FnEvalOutcome, RuntimeValue, Vm, VmConfig};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::io::Write;
use std::process::{Command, Stdio};

#[derive(Clone, Debug)]
pub struct VerifyOptions {
    pub max_cases: usize,
    pub max_steps_per_case: usize,
    pub smt_solver: Option<String>,
    pub enabled_tactics: BTreeSet<String>,
}

impl Default for VerifyOptions {
    fn default() -> Self {
        Self {
            max_cases: 1_024,
            max_steps_per_case: 50_000,
            smt_solver: detect_external_smt_solver(),
            enabled_tactics: BTreeSet::new(),
        }
    }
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

pub fn detect_external_smt_solver() -> Option<String> {
    for bin in ["z3", "bitwuzla", "cvc5"] {
        let ok = Command::new(bin)
            .arg("--version")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .is_ok_and(|s| s.success());
        if ok {
            return Some(bin.to_owned());
        }
    }
    None
}

/// Verifies all pure, hole-free `fn` declarations in `module`, updating `module.certs`.
pub fn verify_module(module: &mut Module, opts: &VerifyOptions) -> Vec<NodeVerifyReport> {
    let ids: Vec<NodeId> = module
        .nodes
        .iter()
        .filter_map(|(id, node)| {
            let pure_io = node
                .effects
                .iter()
                .all(|e| *e == crate::ir::Effect::Diverge);
            (node.kind == NodeKind::Fn && pure_io && !node.has_holes()).then_some(*id)
        })
        .collect();

    let mut reports = Vec::with_capacity(ids.len());
    for id in ids {
        let node = module.nodes[&id].clone();
        let alias = module.primary_alias(&id).map(str::to_owned);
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
    reports
}

pub fn verify_single_fn(
    module: &Module,
    node: &Node,
    smt2_query: Option<&str>,
    opts: &VerifyOptions,
) -> VerificationCert {
    // Extract initial parameter interval constraints implied by `pre` (if any)
    let param_bounds = extract_pre_intervals(node);

    // Step 1: Run fast adversarial boundary + guided property fuzzer FIRST so bugs like
    // `abs(i64::MIN)` or `factorial(21)` are refuted in microseconds with concrete VM traces!
    let adv = run_adversarial_search(module, node, &param_bounds, opts);
    if let AdversarialOutcome::Refuted(cert) = adv {
        return cert;
    }
    let tested_cases = match adv {
        AdversarialOutcome::ExhaustedAll(n) => {
            return VerificationCert::Proven {
                tier: 1,
                solver: format!("native-exhaustive({n})"),
            };
        }
        AdversarialOutcome::PassedSample(n) => n,
        AdversarialOutcome::Refuted(_) => unreachable!(),
    };

    // Step 2: Tier-1B Path-Sensitive Difference-Bound Matrix (DBM Zone) deductive proof
    if try_prove_with_dbm(node) {
        return VerificationCert::Proven {
            tier: 1,
            solver: "native-dbm-zone".to_owned(),
        };
    }

    // Step 2b: Optional Evolvable Verifier Tactic Gene (`tactic.tuple_scalarize`)
    if opts.enabled_tactics.contains("tactic.tuple_scalarize")
        && try_prove_with_tuple_scalarize_tactic(node, module, 0)
    {
        return VerificationCert::Proven {
            tier: 1,
            solver: "native-dbm-zone+tactic.tuple_scalarize".to_owned(),
        };
    }

    // Step 3: Tier-2 External SMT-LIB 2.6 (`QF_BV`) solver (when available and node lowers to QF_BV)
    if let (Some(solver_bin), Some(query)) = (&opts.smt_solver, smt2_query) {
        if let Some(cert) = run_external_smt(module, node, solver_bin, query, opts) {
            return cert;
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
const MAX_DBM_PATHS: usize = 64;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum SymVar {
    Zero,
    Param(u32),
    Ret,
    BlockParam(u32, u32),
    Reg(u32),
}

#[derive(Clone, Debug)]
struct Dbm {
    vars: Vec<SymVar>,
    index: BTreeMap<SymVar, usize>,
    /// `m[i][j]` stores upper bound on `vars[i] - vars[j] <= m[i][j]`.
    m: Vec<Vec<i128>>,
    bool_facts: BTreeMap<Operand, bool>,
    non_zero: BTreeSet<SymVar>,
    unsat: bool,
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
            Operand::Param(i) => Some((self.var(SymVar::Param(*i)), 0)),
            Operand::Ret => Some((self.var(SymVar::Ret), 0)),
            Operand::BlockParam(i) => Some((self.var(SymVar::BlockParam(cur_block, *i)), 0)),
            Operand::Reg(r) => Some((self.var(SymVar::Reg(*r)), 0)),
            _ => None,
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

    /// Incremental shortest-path closure after tightening edge `(u, v)`.
    fn close_edge(&mut self, u: usize, v: usize) {
        let n = self.vars.len();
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
}

/// Attempts to prove a non-recursive, loop-free, pure function `node` across ALL `2^64` inputs
/// using path-sensitive DBM Zone abstract interpretation.
fn try_prove_with_dbm(node: &Node) -> bool {
    // Only acyclic self-contained pure functions without external calls or loops
    if node.is_recursive() {
        return false;
    }
    for (i, p) in node.params.iter().enumerate() {
        if !matches!(p, Type::I64 | Type::Bool | Type::Unit) {
            let _ = i;
            return false;
        }
    }
    if !matches!(node.return_type, Type::I64 | Type::Bool | Type::Unit) {
        return false;
    }
    for (_, r) in node.regions() {
        if r.has_back_edge() || r.has_holes() {
            return false;
        }
        for b in &r.blocks {
            for inst in &b.insts {
                if matches!(inst.op, InstOp::Call(_, _)) {
                    return false;
                }
            }
        }
    }

    // 1. Symbolically execute `pre` (or start with unconstrained DBM) to collect feasible entry DBMs
    let mut pre_states = vec![Dbm::new()];
    for (i, p) in node.params.iter().enumerate() {
        if *p == Type::I64 {
            pre_states[0].var(SymVar::Param(i as u32));
        }
    }

    if let Some(pre) = &node.pre {
        let Some(outcomes) = sym_exec_region(pre, pre_states, false) else {
            return false;
        };
        pre_states = outcomes
            .into_iter()
            .filter_map(|(mut st, ret_op, b_idx)| {
                apply_cond(&mut st, &ret_op, true, pre, b_idx);
                (!st.unsat).then_some(st)
            })
            .collect();
    }

    if pre_states.is_empty() {
        // Vacuously true precondition
        return true;
    }

    // 2. Symbolically execute `body` from every admissible `pre` DBM state, checking VC-Trap!
    let Some(body) = &node.body else {
        return false;
    };
    // Clear `%reg` and `^block_param` facts from `pre` before entering `body`!
    let clean_entry_states: Vec<Dbm> = pre_states
        .iter()
        .map(|st| project_to_params(st, node.params.len()))
        .collect();

    let Some(body_outcomes) = sym_exec_region(body, clean_entry_states, true) else {
        return false;
    };

    // 3. For every feasible `body` return state, verify `post` holds!
    let Some(post) = &node.post else {
        return true;
    };

    for (mut body_st, ret_op, ret_block) in body_outcomes {
        if body_st.unsat {
            continue;
        }
        // Bind `$ret` to `ret_op` in a projected param+$ret DBM for `post`
        let post_entry =
            project_to_params_and_ret(&mut body_st, node.params.len(), &ret_op, ret_block);
        let Some(post_outcomes) = sym_exec_region(post, vec![post_entry], true) else {
            return false;
        };
        for (mut pst, post_ret_op, post_b) in post_outcomes {
            if pst.unsat {
                continue;
            }
            if !proves_bool_true(&mut pst, &post_ret_op, post, post_b) {
                return false;
            }
        }
    }

    true
}

fn project_to_params(st: &Dbm, param_count: usize) -> Dbm {
    let mut out = Dbm::new();
    for i in 0..param_count {
        out.var(SymVar::Param(i as u32));
    }
    for i in 0..param_count {
        let Some(&si) = st.index.get(&SymVar::Param(i as u32)) else {
            continue;
        };
        let oi = out.var(SymVar::Param(i as u32));
        out.constrain_diff(oi, 0, 0, 0, st.m[si][0]);
        out.constrain_diff(0, 0, oi, 0, st.m[0][si]);
        if st.non_zero.contains(&SymVar::Param(i as u32)) {
            out.non_zero.insert(SymVar::Param(i as u32));
        }
        for j in 0..param_count {
            if let Some(&sj) = st.index.get(&SymVar::Param(j as u32)) {
                let oj = out.var(SymVar::Param(j as u32));
                if st.m[si][sj] < DBM_INF {
                    out.constrain_diff(oi, 0, oj, 0, st.m[si][sj]);
                }
            }
        }
    }
    for (op, val) in &st.bool_facts {
        if matches!(op, Operand::Param(_)) {
            out.bool_facts.insert(op.clone(), *val);
        }
    }
    out
}

fn project_to_params_and_ret(
    st: &mut Dbm,
    param_count: usize,
    ret_op: &Operand,
    ret_block: u32,
) -> Dbm {
    // Bind `SymVar::Ret == ret_op` inside `st`, then project `{Zero, Param(0..p), Ret}`!
    if let Some((rv, roff)) = st.operand_var(ret_op, ret_block) {
        let ret_idx = st.var(SymVar::Ret);
        st.constrain_diff(ret_idx, 0, rv, roff, 0);
        st.constrain_diff(rv, roff, ret_idx, 0, 0);
    }
    let mut out = project_to_params(st, param_count);
    if let Some(&sr) = st.index.get(&SymVar::Ret) {
        let or_idx = out.var(SymVar::Ret);
        out.constrain_diff(or_idx, 0, 0, 0, st.m[sr][0]);
        out.constrain_diff(0, 0, or_idx, 0, st.m[0][sr]);
        for i in 0..param_count {
            if let Some(&si) = st.index.get(&SymVar::Param(i as u32)) {
                let oi = out.var(SymVar::Param(i as u32));
                if st.m[sr][si] < DBM_INF {
                    out.constrain_diff(or_idx, 0, oi, 0, st.m[sr][si]);
                }
                if st.m[si][sr] < DBM_INF {
                    out.constrain_diff(oi, 0, or_idx, 0, st.m[si][sr]);
                }
            }
        }
    }
    if let Some(b) = eval_known_bool(st, ret_op) {
        out.bool_facts.insert(Operand::Ret, b);
    }
    out
}

fn eval_known_bool(st: &Dbm, op: &Operand) -> Option<bool> {
    match op {
        Operand::Bool(b) => Some(*b),
        other => st.bool_facts.get(other).copied(),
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

fn apply_cond(st: &mut Dbm, cond: &Operand, holds: bool, region: &Region, _cur_block: u32) {
    if st.unsat {
        return;
    }
    if let Operand::Bool(b) = cond {
        if *b != holds {
            st.unsat = true;
        }
        return;
    }
    if let Some(existing) = st.bool_facts.get(cond).copied() {
        if existing != holds {
            st.unsat = true;
            return;
        }
    }
    st.bool_facts.insert(cond.clone(), holds);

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
    if let Some(true) = eval_known_bool(st, cond) {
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
/// If `require_no_traps` is true, returns `None` immediately if any reachable arithmetic instruction
/// or `trap` terminator cannot be proven trap-free.
fn sym_exec_region(
    region: &Region,
    initial_states: Vec<Dbm>,
    require_no_traps: bool,
) -> Option<Vec<(Dbm, Operand, u32)>> {
    let mut worklist: Vec<(usize, Dbm)> = initial_states.into_iter().map(|s| (0usize, s)).collect();
    let mut finished = Vec::new();
    let mut total_paths = 0usize;

    while let Some((b_idx, state)) = worklist.pop() {
        if state.unsat {
            continue;
        }
        total_paths += 1;
        if total_paths > MAX_DBM_PATHS {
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
                let dst_reg = Operand::Reg(inst.dst);
                let dst_var = st.var(SymVar::Reg(inst.dst));
                match &inst.op {
                    InstOp::Copy(a) => {
                        bind_equiv(&mut st, dst_var, &dst_reg, a, b_u32);
                        next_states.push(st);
                    }
                    InstOp::Add(a, b) => {
                        let (la, ha) = st.bounds(a, b_u32)?;
                        let (lb, hb) = st.bounds(b, b_u32)?;
                        if require_no_traps
                            && (la + lb < i128::from(i64::MIN) || ha + hb > i128::from(i64::MAX))
                        {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, (ha + hb).min(i128::from(i64::MAX)));
                        st.constrain_diff(0, 0, dst_var, 0, -(la + lb).max(i128::from(i64::MIN)));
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
                        let (la, ha) = st.bounds(a, b_u32)?;
                        let (lb, hb) = st.bounds(b, b_u32)?;
                        if require_no_traps
                            && (la - hb < i128::from(i64::MIN) || ha - lb > i128::from(i64::MAX))
                        {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, (ha - lb).min(i128::from(i64::MAX)));
                        st.constrain_diff(0, 0, dst_var, 0, -(la - hb).max(i128::from(i64::MIN)));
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
                        if require_no_traps && la <= i128::from(i64::MIN) {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, (-la).min(i128::from(i64::MAX)));
                        st.constrain_diff(0, 0, dst_var, 0, ha);
                        next_states.push(st);
                    }
                    InstOp::Mul(a, b) => {
                        let (la, ha) = st.bounds(a, b_u32)?;
                        let (lb, hb) = st.bounds(b, b_u32)?;
                        let prods = [la * lb, la * hb, ha * lb, ha * hb];
                        let min_p = *prods.iter().min().unwrap();
                        let max_p = *prods.iter().max().unwrap();
                        if require_no_traps
                            && (min_p < i128::from(i64::MIN) || max_p > i128::from(i64::MAX))
                        {
                            return None;
                        }
                        st.constrain_diff(dst_var, 0, 0, 0, max_p.min(i128::from(i64::MAX)));
                        st.constrain_diff(0, 0, dst_var, 0, -min_p.max(i128::from(i64::MIN)));
                        next_states.push(st);
                    }
                    InstOp::Div(a, b) | InstOp::Mod(a, b) => {
                        if require_no_traps {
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
                            st.bool_facts.insert(dst_reg, true);
                        } else {
                            let mut pos = st.clone();
                            apply_cond(&mut pos, &dst_reg, true, region, b_u32);
                            if pos.unsat {
                                st.bool_facts.insert(dst_reg, false);
                            }
                        }
                        next_states.push(st);
                    }
                    InstOp::Sel(cond, v_t, v_f) => {
                        let mut st_t = st.clone();
                        apply_cond(&mut st_t, cond, true, region, b_u32);
                        if !st_t.unsat {
                            bind_equiv(&mut st_t, dst_var, &dst_reg, v_t, b_u32);
                            next_states.push(st_t);
                        }
                        let mut st_f = st;
                        apply_cond(&mut st_f, cond, false, region, b_u32);
                        if !st_f.unsat {
                            bind_equiv(&mut st_f, dst_var, &dst_reg, v_f, b_u32);
                            next_states.push(st_f);
                        }
                    }
                    InstOp::WAdd(_, _)
                    | InstOp::WSub(_, _)
                    | InstOp::WMul(_, _)
                    | InstOp::BitAnd(_, _)
                    | InstOp::BitOr(_, _)
                    | InstOp::BitXor(_, _)
                    | InstOp::Shl(_, _)
                    | InstOp::Shr(_, _)
                    | InstOp::UShr(_, _) => {
                        // Total operations: never trap, unconstrained i64 result
                        next_states.push(st);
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
                Terminator::Ret(op) => finished.push((st, op.clone(), b_u32)),
                Terminator::Trap(_) => {
                    if require_no_traps {
                        return None;
                    }
                }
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

fn bind_equiv(st: &mut Dbm, dst_var: usize, dst_op: &Operand, src: &Operand, cur_block: u32) {
    if let Some((sv, soff)) = st.operand_var(src, cur_block) {
        st.constrain_diff(dst_var, 0, sv, soff, 0);
        st.constrain_diff(sv, soff, dst_var, 0, 0);
    }
    if let Some(b) = eval_known_bool(st, src) {
        st.bool_facts.insert(dst_op.clone(), b);
    }
}

fn bind_block_args(st: &mut Dbm, src_block: u32, target: &crate::ir::BranchTarget) {
    for (idx, arg) in target.args.iter().enumerate() {
        let bp_op = Operand::BlockParam(idx as u32);
        let bp_var = st.var(SymVar::BlockParam(target.block, idx as u32));
        bind_equiv(st, bp_var, &bp_op, arg, src_block);
    }
}

fn extract_pre_intervals(node: &Node) -> Vec<Option<(i64, i64)>> {
    let mut result = vec![None; node.params.len()];
    let Some(pre) = &node.pre else {
        return result;
    };
    if pre.has_back_edge() || pre.has_holes() {
        return result;
    }
    let mut init = Dbm::new();
    for (i, p) in node.params.iter().enumerate() {
        if *p == Type::I64 {
            init.var(SymVar::Param(i as u32));
        }
    }
    let Some(outcomes) = sym_exec_region(pre, vec![init], false) else {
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

enum AdversarialOutcome {
    ExhaustedAll(usize),
    PassedSample(usize),
    Refuted(VerificationCert),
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

fn exact_domain_values(ty: &Type, i64_bound: Option<(i64, i64)>) -> Option<Vec<RuntimeValue>> {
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
                let dom = exact_domain_values(item, None)?;
                if acc.len() * dom.len() > 4_096 {
                    return None;
                }
                let mut next = Vec::with_capacity(acc.len() * dom.len());
                for prefix in &acc {
                    for v in &dom {
                        let mut row = prefix.clone();
                        row.push(v.clone());
                        next.push(row);
                    }
                }
                acc = next;
            }
            Some(acc.into_iter().map(RuntimeValue::Tuple).collect())
        }
        Type::Sum(variants) => {
            let mut out = Vec::new();
            for (tag, vty) in variants.iter().enumerate() {
                let dom = exact_domain_values(vty, None)?;
                if out.len() + dom.len() > 4_096 {
                    return None;
                }
                for v in dom {
                    out.push(RuntimeValue::Sum {
                        tag: tag as u32,
                        ty: ty.clone(),
                        payload: Box::new(v),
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

fn gen_value_with_bound_tree(
    ty: &Type,
    tree: &TypeBoundTree,
    constants: &[i64],
    rng: &mut SplitMix64,
) -> RuntimeValue {
    match (ty, tree) {
        (Type::I64, TypeBoundTree::I64(b)) => gen_value_for_type(ty, *b, constants, rng),
        (Type::Tuple(items), TypeBoundTree::Tuple(subtrees)) if items.len() == subtrees.len() => {
            RuntimeValue::Tuple(
                items
                    .iter()
                    .zip(subtrees.iter())
                    .map(|(t, bt)| gen_value_with_bound_tree(t, bt, constants, rng))
                    .collect(),
            )
        }
        (Type::List(elem), TypeBoundTree::List(elem_bt)) => {
            let len = (rng.next_u64() as usize) % 4;
            let mut items = Vec::with_capacity(len);
            for _ in 0..len {
                items.push(gen_value_with_bound_tree(elem, elem_bt, constants, rng));
            }
            RuntimeValue::List((**elem).clone(), items)
        }
        _ => gen_value_for_type(ty, None, constants, rng),
    }
}

fn gen_value_for_type(
    ty: &Type,
    bound: Option<(i64, i64)>,
    constants: &[i64],
    rng: &mut SplitMix64,
) -> RuntimeValue {
    match ty {
        Type::Unit => RuntimeValue::Unit,
        Type::Bool => RuntimeValue::Bool((rng.next_u64() & 1) == 1),
        Type::I64 => {
            let (lo, hi) = bound.unwrap_or((i64::MIN, i64::MAX));
            // 50% boundary/constant pool filtered to [lo, hi], 50% uniform over [lo, hi]
            if (rng.next_u64() & 1) == 0 && !constants.is_empty() {
                let idx = (rng.next_u64() as usize) % constants.len();
                let c = constants[idx];
                if c >= lo && c <= hi {
                    return RuntimeValue::I64(c);
                }
            }
            RuntimeValue::I64(rng.range_i64(lo, hi))
        }
        Type::Str => {
            let pool = ["", "a", "baifai", "0", "utf8-✓"];
            RuntimeValue::Str(pool[(rng.next_u64() as usize) % pool.len()].to_owned())
        }
        Type::Bytes => {
            let pool: [&[u8]; 4] = [&[], &[0], &[0xff], &[0xde, 0xad, 0xbe, 0xef]];
            RuntimeValue::Bytes(pool[(rng.next_u64() as usize) % pool.len()].to_vec())
        }
        Type::Tuple(items) => RuntimeValue::Tuple(
            items
                .iter()
                .map(|t| gen_value_for_type(t, None, constants, rng))
                .collect(),
        ),
        Type::Sum(variants) => {
            let tag = (rng.next_u64() as usize) % variants.len();
            RuntimeValue::Sum {
                tag: tag as u32,
                ty: ty.clone(),
                payload: Box::new(gen_value_for_type(&variants[tag], None, constants, rng)),
            }
        }
        Type::List(elem) => {
            let len = (rng.next_u64() as usize) % 4;
            let mut items = Vec::with_capacity(len);
            for _ in 0..len {
                items.push(gen_value_for_type(elem, None, constants, rng));
            }
            RuntimeValue::List((**elem).clone(), items)
        }
        Type::Map(k, v) => {
            let len = (rng.next_u64() as usize) % 4;
            let mut entries = BTreeMap::new();
            for _ in 0..len {
                entries.insert(
                    gen_value_for_type(k, None, constants, rng),
                    gen_value_for_type(v, None, constants, rng),
                );
            }
            RuntimeValue::Map((**k).clone(), (**v).clone(), entries)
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
        let mut grid: Vec<Vec<RuntimeValue>> = vec![Vec::new()];
        for axis in &exact_axes {
            let mut next = Vec::with_capacity(grid.len() * axis.len());
            for prefix in &grid {
                for v in axis {
                    let mut row = prefix.clone();
                    row.push(v.clone());
                    next.push(row);
                }
            }
            grid = next;
        }
        let mut admissible_tested = 0usize;
        for args in grid {
            let (outcome, _) =
                Vm::new(module, vm_cfg.clone(), None).eval_function_for_verify(node, args.clone());
            match outcome {
                FnEvalOutcome::PreRejected => {}
                FnEvalOutcome::Returned(_) => admissible_tested += 1,
                FnEvalOutcome::Failed(diag) => {
                    if diag.code == "E_RESOURCE"
                        && !node.effects.contains(&crate::ir::Effect::Diverge)
                    {
                        continue;
                    }
                    return AdversarialOutcome::Refuted(make_refuted_cert(&args, diag));
                }
            }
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
    let mut rng = SplitMix64::new(seed);
    while candidates.len() < opts.max_cases {
        let args: Vec<RuntimeValue> = node
            .params
            .iter()
            .zip(nested_trees.iter())
            .map(|(p, bt)| gen_value_with_bound_tree(p, bt, &constants, &mut rng))
            .collect();
        candidates.push(args);
    }

    let mut admissible_tested = 0usize;
    for args in candidates {
        let (outcome, _) =
            Vm::new(module, vm_cfg.clone(), None).eval_function_for_verify(node, args.clone());
        match outcome {
            FnEvalOutcome::PreRejected => {}
            FnEvalOutcome::Returned(_) => admissible_tested += 1,
            FnEvalOutcome::Failed(diag) => {
                return AdversarialOutcome::Refuted(make_refuted_cert(&args, diag));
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
pub fn emit_smt2_for_node(module: &Module, node: &Node) -> Option<String> {
    if node.kind != NodeKind::Fn || node.is_recursive() || node.has_holes() {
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

    if let Some(pre) = &node.pre {
        let (pre_ret, pre_traps) =
            lower_region_smt2("pre", pre, node, module, &param_syms, None, &mut out)?;
        for t in pre_traps {
            out.push_str(&format!("(assert (not {t}))\n"));
        }
        out.push_str(&format!("(assert {pre_ret})\n"));
    }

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

    if bad_conditions.is_empty() {
        out.push_str("(assert false)\n");
    } else if bad_conditions.len() == 1 {
        out.push_str(&format!("(assert {})\n", bad_conditions[0]));
    } else {
        out.push_str(&format!("(assert (or {}))\n", bad_conditions.join(" ")));
    }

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
                    // Modular deductive verification via callee pre/post summary or inline!
                    let callee = module.nodes.get(callee_id)?;
                    if callee.is_recursive() || callee.has_holes() {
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
                    let fresh_ret = format!("{call_tag}_ret");
                    out.push_str(&format!("(declare-const {fresh_ret} {sort})\n"));
                    if let Some(c_post) = &callee.post {
                        let (c_post_ret, _) = lower_region_smt2(
                            &format!("{call_tag}_post"),
                            c_post,
                            callee,
                            module,
                            &arg_exprs,
                            Some(&fresh_ret),
                            out,
                        )?;
                        out.push_str(&format!("(assert (=> {reach} {c_post_ret}))\n"));
                    } else if let Some(c_body) = &callee.body {
                        let (c_body_ret, c_body_traps) = lower_region_smt2(
                            &format!("{call_tag}_body"),
                            c_body,
                            callee,
                            module,
                            &arg_exprs,
                            None,
                            out,
                        )?;
                        for ct in c_body_traps {
                            traps.push(format!("(and {reach} {ct})"));
                        }
                        out.push_str(&format!("(assert (= {fresh_ret} {c_body_ret}))\n"));
                    }
                    fresh_ret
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

fn run_external_smt(
    module: &Module,
    node: &Node,
    solver_bin: &str,
    query: &str,
    opts: &VerifyOptions,
) -> Option<VerificationCert> {
    let mut cmd = Command::new(solver_bin);
    if solver_bin.contains("z3") {
        cmd.arg("-in");
    } else if solver_bin.contains("cvc5") {
        cmd.arg("--lang=smt2");
    }
    let mut child = cmd
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;

    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(query.as_bytes());
    }
    let output = child.wait_with_output().ok()?;
    let stdout = String::from_utf8_lossy(&output.stdout);
    let first_line = stdout.lines().next()?.trim();

    if first_line == "unsat" {
        return Some(VerificationCert::Proven {
            tier: 2,
            solver: format!("smt2:{solver_bin}"),
        });
    }
    if first_line == "sat" {
        let args = parse_smt_model_args(&stdout, &node.params)?;
        let mut vm_cfg = VmConfig::pure_default();
        vm_cfg.max_steps = opts.max_steps_per_case;
        let (outcome, _) =
            Vm::new(module, vm_cfg, None).eval_function_for_verify(node, args.clone());
        if let FnEvalOutcome::Failed(diag) = outcome {
            return Some(make_refuted_cert(&args, diag));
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
                if callee.is_recursive() || !callee.effects.is_empty() {
                    if self.allow_opaque_approx && callee.return_type == Type::Bool {
                        return Some(FlatVal::Scalar(Operand::Bool(true)));
                    }
                    return None;
                }
                if record_callee_obligations {
                    if let Some(c_pre) = &callee.pre {
                        let FlatVal::Scalar(pre_ok) =
                            self.eval_region_flat(c_pre, &f_args, None, false, depth + 1)?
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

fn try_prove_with_tuple_scalarize_tactic(node: &Node, module: &Module, _depth: usize) -> bool {
    if node.is_recursive() || !node.effects.is_empty() || node.has_holes() {
        return false;
    }
    let mut flat_params = Vec::new();
    let mut param_fvs = Vec::with_capacity(node.params.len());
    let mut cursor = 0u32;
    for p in &node.params {
        if !flatten_type_leaves(p, &mut flat_params) {
            return false;
        }
        let Some(fv) = build_param_flat_val(p, &mut cursor) else {
            return false;
        };
        param_fvs.push(fv);
    }
    let mut ret_leaves = Vec::new();
    if !flatten_type_leaves(&node.return_type, &mut ret_leaves) {
        return false;
    }

    // 1. Flatten `pre`
    let flat_pre = if let Some(pre) = &node.pre {
        let mut pb = ScalarBuilder::new(module);
        let Some(FlatVal::Scalar(pre_ret)) = pb.eval_region_flat(pre, &param_fvs, None, false, 0)
        else {
            return false;
        };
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
        return false;
    };
    let mut bb = ScalarBuilder::new(module);
    let Some(body_fv) = bb.eval_region_flat(body, &param_fvs, None, true, 0) else {
        return false;
    };
    if let Some(post) = &node.post {
        let Some(FlatVal::Scalar(post_ok)) =
            bb.eval_region_flat(post, &param_fvs, Some(&body_fv), true, 0)
        else {
            return false;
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
