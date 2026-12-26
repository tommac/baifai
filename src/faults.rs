//! Plants one fault at a time in the functions of a module and reports the faults that nothing
//! notices. A test suite that passes says little until it is known which mistakes it would catch.

use crate::hash::canonical_node_bytes;
use crate::ir::{
    CallTarget, Inst, InstOp, Module, Node, NodeId, NodeKind, Operand, Terminator, VerificationCert,
};
use crate::verify::{proofs, tests_inside};
use crate::vm::{run_selected_tests, VmConfig};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Serialize)]
pub struct Fault {
    pub function: String,
    /// Block and instruction in the body. A branch has no instruction.
    pub block: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub inst: Option<usize>,
    pub before: String,
    pub after: String,
}

#[derive(Clone, Debug, Default, Serialize)]
pub struct FaultReport {
    /// Faults possible in the functions that some test reaches, and how many of them were tried.
    pub possible: usize,
    pub tried: usize,
    pub noticed_by_tests: usize,
    /// Faults that every test missed and that took a function its proof.
    pub noticed_by_proof: usize,
    pub unnoticed: Vec<Fault>,
    /// Functions that no test reaches. Tests notice nothing there, so no fault is planted.
    pub untested: Vec<String>,
    /// Tests that need a permission, which nobody can give here. They notice nothing.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub not_run: Vec<String>,
}

/// Tries at most `limit` faults, spread evenly over the module. With `proof`, a fault that all
/// tests miss is also given to the strict gate's prover, for functions that it had proven.
/// Says why not if the module doesn't pass its own tests or has none that can run.
pub fn plant_faults(
    module: &Module,
    config: &VmConfig,
    limit: usize,
    proof: bool,
) -> Result<FaultReport, String> {
    let (inside, not_run) = tests_inside(module);
    let before = run_selected_tests(module, config, Some(&inside));
    let failing = before.iter().filter(|t| !t.passed());
    let failing: Vec<&str> = failing.map(|t| t.name.as_str()).collect();
    if !failing.is_empty() {
        let failing = failing.join(", ");
        return Err(format!("tests fail before any fault is planted: {failing}"));
    }
    if before.is_empty() {
        let mut message = "the module has no test that could notice a fault".to_owned();
        if !not_run.is_empty() {
            message += &format!("; not run without a permission: {}", not_run.join(", "));
        }
        return Err(message);
    }
    // A fault can stop a loop from ending. Ten times the usual work is enough to tell.
    let most_steps = before.iter().map(|t| t.steps).max().unwrap_or(0);
    let config = VmConfig {
        max_steps: config.max_steps.min(most_steps * 10 + 1_000),
        trust_verified_contracts: false,
        record_trace: false,
        ..config.clone()
    };
    let callers = callers(module);
    let proven = if proof {
        proofs(&mut module.clone(), &BTreeMap::new())
    } else {
        BTreeMap::new()
    };

    let mut report = FaultReport {
        not_run,
        ..FaultReport::default()
    };
    let mut faults = Vec::new();
    let written = module.written();
    for (id, node) in &module.nodes {
        let Some(name) = written.get(id).filter(|_| node.kind == NodeKind::Fn) else {
            continue;
        };
        let affected = reachable(&callers, *id);
        let tests: BTreeSet<NodeId> = affected.intersection(&inside).copied().collect();
        if tests.is_empty() {
            report.untested.push(name.clone());
            continue;
        }
        let same = canonical_node_bytes(node);
        let planted = faults_in(module, node)
            .into_iter()
            .filter(|(changed, ..)| canonical_node_bytes(changed) != same);
        faults.extend(planted.map(|fault| (*id, tests.clone(), affected.clone(), fault)));
    }

    report.possible = faults.len();
    let step = faults.len().div_ceil(limit.max(1)).max(1);
    for (id, tests, affected, (changed, block, inst, texts)) in faults.into_iter().step_by(step) {
        report.tried += 1;
        // The id stays, so callers need no change. Nothing here is written to a file.
        let mut faulty = module.clone();
        faulty.nodes.insert(id, changed);
        let results = run_selected_tests(&faulty, &config, Some(&tests));
        if results.iter().any(|t| !t.passed()) {
            report.noticed_by_tests += 1;
        } else if proof && proof_fails(&mut faulty, &proven, &affected) {
            report.noticed_by_proof += 1;
        } else {
            report.unnoticed.push(Fault {
                function: written[&id].clone(),
                block,
                inst,
                before: texts.0,
                after: texts.1,
            });
        }
    }
    Ok(report)
}

/// True if a function that was proven, and that the fault can affect, can't be proven now.
fn proof_fails(
    faulty: &mut Module,
    proven: &BTreeMap<NodeId, VerificationCert>,
    affected: &BTreeSet<NodeId>,
) -> bool {
    let mut others = proven.clone();
    others.retain(|id, _| !affected.contains(id));
    let now = proofs(faulty, &others);
    let mut lost = proven.keys().filter(|id| !now.contains_key(id));
    lost.any(|id| affected.contains(id))
}

fn callers(module: &Module) -> BTreeMap<NodeId, Vec<NodeId>> {
    let mut callers: BTreeMap<NodeId, Vec<NodeId>> = BTreeMap::new();
    for (id, node) in &module.nodes {
        for callee in node.dependencies() {
            callers.entry(callee).or_default().push(*id);
        }
    }
    callers
}

/// The function itself and everything that calls it, directly or not.
fn reachable(callers: &BTreeMap<NodeId, Vec<NodeId>>, from: NodeId) -> BTreeSet<NodeId> {
    let mut seen = BTreeSet::from([from]);
    let mut todo = vec![from];
    while let Some(id) = todo.pop() {
        for caller in callers.get(&id).into_iter().flatten() {
            if seen.insert(*caller) {
                todo.push(*caller);
            }
        }
    }
    seen
}

type Planted = (Node, usize, Option<usize>, (String, String));

/// Every copy of the function with one operator or constant changed, or one check decided.
fn faults_in(module: &Module, node: &Node) -> Vec<Planted> {
    let show = |op: &InstOp| show(module, node, op);
    let operand = |value: &Operand| operand(module, node, value);
    let Some(body) = &node.body else {
        return Vec::new();
    };
    let mut out = Vec::new();
    for (b, block) in body.blocks.iter().enumerate() {
        for (i, inst) in block.insts.iter().enumerate() {
            let changed = other_operator(&inst.op)
                .into_iter()
                .chain(other_constants(&inst.op));
            for op in changed {
                let texts = (show(&inst.op), show(&op));
                let mut copy = node.clone();
                copy.body.as_mut().unwrap().blocks[b].insts[i] = Inst { dst: inst.dst, op };
                out.push((copy, b, Some(i), texts));
            }
        }
        // A check that always passes is a missing check.
        if let Terminator::Br { cond, .. } = &block.term {
            for decided in [true, false] {
                let mut copy = node.clone();
                let term = &mut copy.body.as_mut().unwrap().blocks[b].term;
                if let Terminator::Br { cond, .. } = term {
                    *cond = Operand::Bool(decided);
                }
                let texts = (format!("if {}", operand(cond)), format!("if {decided}"));
                out.push((copy, b, None, texts));
            }
        }
        if let Terminator::Ret(value) = &block.term {
            if let Some(other) = other_constant(value) {
                let texts = (operand(value), operand(&other));
                let mut copy = node.clone();
                copy.body.as_mut().unwrap().blocks[b].term = Terminator::Ret(other);
                out.push((copy, b, None, texts));
            }
        }
        for place in 0..passed(&mut block.term.clone()).len() {
            let mut copy = node.clone();
            let term = &mut copy.body.as_mut().unwrap().blocks[b].term;
            let value = passed(term).swap_remove(place);
            let Some(other) = other_constant(value) else {
                continue;
            };
            let texts = (operand(value), operand(&other));
            *value = other;
            out.push((copy, b, None, texts));
        }
    }
    out
}

/// The values that a jump or a branch hands on: what the arms of an `if` give, and where a loop starts.
fn passed(term: &mut Terminator) -> Vec<&mut Operand> {
    let targets: Vec<_> = match term {
        Terminator::Jmp(target) => vec![target],
        Terminator::Br {
            then_target,
            else_target,
            ..
        } => vec![then_target, else_target],
        Terminator::Match { arms, .. } => arms.iter_mut().collect(),
        Terminator::Ret(_) | Terminator::Trap(_) => Vec::new(),
    };
    targets.into_iter().flat_map(|t| &mut t.args).collect()
}

fn other_operator(op: &InstOp) -> Option<InstOp> {
    use InstOp::{
        Add, And, BitAnd, BitOr, Copy, Eq, Ge, Gt, Le, Lt, Ne, Not, Or, Shl, Shr, Sub, UShr, WAdd,
        WSub,
    };
    let (Some(a), b) = (op.operands().first().map(|a| (*a).clone()), op.operands()) else {
        return None;
    };
    if matches!(op, Not(_)) {
        return Some(Copy(a));
    }
    let b = (*b.get(1)?).clone();
    Some(match op {
        Add(..) => Sub(a, b),
        Sub(..) => Add(a, b),
        WAdd(..) => WSub(a, b),
        WSub(..) => WAdd(a, b),
        Lt(..) => Le(a, b),
        Le(..) => Lt(a, b),
        Gt(..) => Ge(a, b),
        Ge(..) => Gt(a, b),
        Eq(..) => Ne(a, b),
        Ne(..) => Eq(a, b),
        And(..) => Or(a, b),
        Or(..) => And(a, b),
        BitAnd(..) => BitOr(a, b),
        BitOr(..) => BitAnd(a, b),
        Shl(..) => Shr(a, b),
        Shr(..) | UShr(..) => Shl(a, b),
        _ => return None,
    })
}

fn other_constant(value: &Operand) -> Option<Operand> {
    match value {
        Operand::I64(n) => Some(Operand::I64(n.wrapping_add(1))),
        Operand::Bool(b) => Some(Operand::Bool(!b)),
        _ => None,
    }
}

/// The instruction with each constant changed in turn.
fn other_constants(op: &InstOp) -> Vec<InstOp> {
    (0..op.operands().len())
        .filter_map(|target| {
            let other = other_constant(op.operands()[target])?;
            let seen = std::cell::Cell::new(0);
            Some(op.map_operands(&|value| {
                let position = seen.replace(seen.get() + 1);
                if position == target {
                    other.clone()
                } else {
                    value.clone()
                }
            }))
        })
        .collect()
}

/// An instruction as an expression of the parameters, as far as its registers can be followed.
fn show(module: &Module, node: &Node, op: &InstOp) -> String {
    let name = match op {
        InstOp::Call(CallTarget::SelfNode, _) => "@self".to_owned(),
        InstOp::Call(CallTarget::Node(id), _) => {
            format!("@{}", module.primary_alias(id).unwrap_or_default())
        }
        other => other.opcode_name().to_owned(),
    };
    let args: Vec<String> = op
        .operands()
        .iter()
        .map(|a| operand(module, node, a))
        .collect();
    format!("({name} {})", args.join(" "))
}

fn operand(module: &Module, node: &Node, value: &Operand) -> String {
    let shown = match value {
        Operand::Reg(r) => {
            let blocks = node.body.iter().flat_map(|body| &body.blocks);
            let mut insts = blocks.flat_map(|b| &b.insts);
            insts
                .find(|i| i.dst == *r)
                .map(|i| show(module, node, &i.op))
        }
        _ => None,
    };
    shown
        .filter(|text| text.len() <= 60)
        .unwrap_or_else(|| match value {
            Operand::Unit => "()".to_owned(),
            Operand::Bool(b) => b.to_string(),
            Operand::I64(n) => n.to_string(),
            Operand::Param(i) => format!("${i}"),
            Operand::BlockParam(i) => format!("^{i}"),
            Operand::Reg(r) => format!("%{r}"),
            Operand::Ret => "$ret".to_owned(),
        })
}
