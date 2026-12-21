//! A small compositional totality rule for already type-checked SSA.
//! Prove every instruction safe for *all* well-typed inputs and discharge
//! termination separately. There is no sampling and no trust in stored certs.
use crate::check::compute_dominators;
use crate::ir::{CallTarget, InstOp, Node, NodeId, NodeKind, Operand, Region, Terminator};
use std::collections::{BTreeMap, BTreeSet};

pub(crate) const TACTIC: &str = "tactic.safe_cfg";

pub(crate) fn proves(node: &Node, closed: &BTreeSet<NodeId>, group: &BTreeSet<NodeId>) -> bool {
    if node.kind != NodeKind::Fn
        || !node.effects.is_empty()
        || (!node.scc_members.is_empty()
            && node.scc_members.iter().copied().collect::<BTreeSet<_>>() != *group)
        || node.pre.is_some()
        || node.post.is_some()
    {
        return false;
    }
    let Some(body) = &node.body else { return false };
    let rank = match &node.dec {
        None => None,
        Some(dec) => match measure(dec) {
            Some(index) => Some(index),
            None => return false,
        },
    };
    // A shared natural number is compared across every edge in a mutual
    // component. Reject different rank positions or different measures.
    if group.len() > 1 && rank != Some(Measure::Natural(0)) {
        return false;
    }
    let flow = Flow::new(body);
    if body.blocks.is_empty()
        || body.blocks.iter().enumerate().any(|(site, b)| {
            b.inv.is_some()
                || matches!(b.term, Terminator::Trap(_))
                || b.insts.iter().any(|i| match &i.op {
                    InstOp::Call(target, args) => {
                        let id = match target {
                            CallTarget::SelfNode => node.id,
                            CallTarget::Node(id) => *id,
                            CallTarget::Scc(i) => match node.scc_members.get(*i as usize) {
                                Some(id) => *id,
                                None => return true,
                            },
                        };
                        if group.contains(&id) {
                            !rank.is_some_and(|r| guarded_call(body, site, r, args))
                        } else {
                            !matches!(target, CallTarget::Node(_)) || !closed.contains(&id)
                        }
                    }
                    InstOp::Div(a, b) | InstOp::Mod(a, b) => {
                        !total(&i.op) && !flow.guarded_division(site, a, b)
                    }
                    op => !total(op),
                })
        })
    {
        return false;
    }
    flow.check()
}

// Recursive type walkers use max(0, parent) as a natural rank. Require
// the actual measure, both comparisons and an exclusive guarded call site.
// A preexisting proof of the callee cannot discharge a recursive edge.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Measure {
    Natural(u32),
    RemainingBytes,
}

fn measure(region: &Region) -> Option<Measure> {
    use Operand::{Param, Reg, I64};
    let [b] = region.blocks.as_slice() else {
        return None;
    };
    if b.inv.is_some() || b.is_loop || b.dec.is_some() {
        return None;
    }
    // max(0, len(bytes) - offset). No wrapping occurs on an actual
    // recursive edge because its guard establishes both indices in range.
    if let [len, diff, lt, sel] = b.insts.as_slice() {
        return (len.op == InstOp::BytesLen(Param(0))
            && diff.op == InstOp::WSub(Reg(len.dst), Param(1))
            && lt.op == InstOp::Lt(Reg(diff.dst), I64(0))
            && sel.op == InstOp::Sel(Reg(lt.dst), I64(0), Reg(diff.dst))
            && b.term == Terminator::Ret(Reg(sel.dst)))
        .then_some(Measure::RemainingBytes);
    }
    let [lt, sel] = b.insts.as_slice() else {
        return None;
    };
    let InstOp::Lt(Param(p), I64(0)) = lt.op else {
        return None;
    };
    (sel.op == InstOp::Sel(Reg(lt.dst), I64(0), Param(p))
        && b.term == Terminator::Ret(Reg(sel.dst)))
    .then_some(Measure::Natural(p))
}

fn guarded_call(body: &Region, site: usize, rank: Measure, args: &[Operand]) -> bool {
    use Operand::{Param, Reg, I64};
    let parent = match rank {
        Measure::Natural(p) => p,
        Measure::RemainingBytes => 1,
    };
    let Some(child) = args.get(parent as usize) else {
        return false;
    };
    if site == 0 || !matches!(child, Reg(_)) {
        return false;
    }
    let mut incoming = body
        .blocks
        .iter()
        .filter(|b| b.term.targets().iter().any(|e| e.block as usize == site));
    let Some(b) = incoming.next() else {
        return false;
    };
    if incoming.next().is_some() {
        return false;
    }
    let Terminator::Br {
        cond,
        then_target,
        else_target,
    } = &b.term
    else {
        return false;
    };
    if then_target.block as usize != site || else_target.block as usize == site {
        return false;
    }
    let def = |arg: &Operand| b.insts.iter().find(|i| *arg == Reg(i.dst)).map(|i| &i.op);
    let Some(InstOp::And(lower, upper)) = def(cond) else {
        return false;
    };
    if rank == Measure::RemainingBytes {
        let Some(InstOp::And(start, progress)) = def(lower) else {
            return false;
        };
        return args.first() == Some(&Param(0))
            && def(start) == Some(&InstOp::Ge(Param(1), I64(0)))
            && matches!(def(progress),Some(InstOp::Gt(c,Param(1))) if c==child)
            && matches!(def(upper),Some(InstOp::Le(c,len)) if c==child && def(len)==Some(&InstOp::BytesLen(Param(0))));
    }
    matches!(def(lower),Some(InstOp::Ge(c,I64(0))) if c==child)
        && matches!(def(upper),Some(InstOp::Lt(c,Param(p))) if c==child && *p==parent)
}

fn total(op: &InstOp) -> bool {
    use InstOp::*;
    match op {
        Div(_, Operand::I64(d)) | Mod(_, Operand::I64(d)) => !matches!(*d, -1 | 0),
        ConstStr(_) | ConstBytes(_) | Copy(_) | WAdd(..) | WSub(..) | WMul(..) | BitAnd(..)
        | BitOr(..) | BitXor(..) | Shl(..) | Shr(..) | UShr(..) | Eq(..) | Ne(..) | Lt(..)
        | Le(..) | Gt(..) | Ge(..) | Not(_) | And(..) | Or(..) | Sel(..) | Tup(_) | Proj(..)
        | Inj(..) | StrLen(_) | BytesLen(_) | StrConcat(..) | BytesConcat(..) | StrSlice(..)
        | BytesSlice(..) | ByteAt(..) | StrToBytes(_) | BytesToStr(_) | ListNew(_) | ListOf(..)
        | ListLen(_) | ListPush(..) | ListGet(..) | ListSet(..) | MapNew(..) | MapLen(_)
        | MapGet(..) | MapPut(..) | MapDel(..) | MapKeys(_) => true,
        _ => false,
    }
}

struct Flow<'a> {
    body: &'a Region,
    defs: BTreeMap<u32, (usize, &'a InstOp)>,
    dom: Vec<BTreeSet<usize>>,
}
impl<'a> Flow<'a> {
    fn new(body: &'a Region) -> Self {
        let defs = body
            .blocks
            .iter()
            .enumerate()
            .flat_map(|(b, block)| block.insts.iter().map(move |i| (i.dst, (b, &i.op))))
            .collect();
        Self {
            body,
            defs,
            dom: compute_dominators(body).1,
        }
    }

    fn at(&self, op: &Operand, block: usize) -> Option<&InstOp> {
        let Operand::Reg(r) = op else { return None };
        let &(b, def) = self.defs.get(r)?;
        (block == b).then_some(def)
    }

    // A single incoming edge proves that the branch predicate is false.
    // Inspect immediate predecessors only, so no unrelated branch can serve
    // as a guard. Block-local operands are resolved at the defining site.
    fn false_edge(&self, dest: usize) -> Option<(usize, &InstOp)> {
        if dest == 0 {
            return None;
        }
        let mut incoming = self
            .body
            .blocks
            .iter()
            .enumerate()
            .filter(|(_, b)| b.term.targets().iter().any(|e| e.block as usize == dest));
        let (s, pred) = incoming.next()?;
        let Terminator::Br {
            cond,
            then_target,
            else_target,
        } = &pred.term
        else {
            return None;
        };
        if incoming.next().is_some()
            || then_target.block as usize == dest
            || else_target.block as usize != dest
        {
            return None;
        }
        Some((s, self.at(cond, s)?))
    }

    fn guarded_division(&self, site: usize, num: &Operand, den: &Operand) -> bool {
        use InstOp::*;
        use Operand::{Param, I64};
        let Some((overflow_site, overflow)) = self.false_edge(site) else {
            return false;
        };
        let Some((zero_site, zero)) = self.false_edge(overflow_site) else {
            return false;
        };
        if !matches!(den, Param(_)) {
            return false;
        }
        let check = |op: &InstOp, n: &Operand| {
            let And(left, right) = op else { return false };
            matches!(self.at(left,overflow_site),Some(Eq(x,m))
                if x == n && matches!(self.at(m,overflow_site), Some(Shl(I64(1), I64(63)))))
                && self.at(right, overflow_site) == Some(&Eq(den.clone(), I64(-1)))
        };
        let nz = Eq(den.clone(), I64(0));
        if matches!(num, Param(_)) {
            return zero == &nz && check(overflow, num);
        }
        // For a wrapping product divided by y the exceptional y = -1
        // yields MIN precisely when x = MIN (negation modulo 2^64).
        let Some(WMul(x, y)) = self.at(num, site) else {
            return false;
        };
        if !matches!(x, Param(_)) || y != den {
            return false;
        }
        matches!(zero,Or(_,b) if self.at(b,zero_site)==Some(&nz))
            && matches!(overflow,Or(a,_) if self.at(a,overflow_site).is_some_and(|op| check(op,x)))
    }

    // A parser may begin at an arbitrary offset. Reject a negative
    // offset, or clamp it and the initial rank to zero. If start >= n
    // the guard exits immediately. Otherwise n-start is positive and exact.
    fn offset_entry(&self, s: usize, start: &Operand, n: &Operand, budget: &Operand) -> bool {
        use InstOp::*;
        use Operand::{Param, Reg, I64};
        let difference = |v: &Operand| matches!(self.at(v,s),Some(WSub(x,i)) if x==n && i==start);
        if difference(budget) && matches!(start,I64(i) if *i>=0) {
            return true;
        }
        if difference(budget)
            && matches!(start, Param(_) | Reg(_))
            && matches!(self.false_edge(s),Some((_,Lt(i,I64(0)))) if i==start)
        {
            return true;
        }
        let Some(Sel(negative, I64(0), x)) = self.at(start, s) else {
            return false;
        };
        if !matches!(self.at(negative,s),Some(Lt(i,I64(0))) if i==x) {
            return false;
        }
        matches!(self.at(budget,s),Some(Sel(test, I64(0), d)) if difference(d)
            && matches!(self.at(test,s), Some(Lt(y,I64(0))) if difference(y)))
    }

    fn even_entry(&self, s: usize, bound: &Operand) -> bool {
        use InstOp::*;
        use Operand::I64;
        let Some((site, Ne(mask, I64(0)))) = self.false_edge(s) else {
            return false;
        };
        matches!(self.at(mask,site),Some(BitAnd(n,I64(1))) if n==bound)
    }

    fn forwards(&self, h: usize, s: usize, slot: usize) -> bool {
        if s == h {
            return true;
        }
        if s == 0 {
            return false;
        }
        self.body.blocks.iter().enumerate().all(|(p, b)| {
            b.term
                .targets()
                .iter()
                .filter(|e| e.block as usize == s)
                .all(|e| {
                    p == h
                        && !matches!(b.term, Terminator::Match { .. })
                        && e.args.get(slot) == Some(&Operand::BlockParam(slot as u32))
                })
        })
    }

    fn slot(&self, op: &Operand, h: usize) -> Option<usize> {
        match (op, self.at(op, h)) {
            (Operand::BlockParam(p), _) | (_, Some(InstOp::Copy(Operand::BlockParam(p)))) => {
                Some(*p as usize)
            }
            _ => None,
        }
    }

    fn check(&self) -> bool {
        let blocks = &self.body.blocks;
        let mut indegree = vec![0; blocks.len()];
        let mut forward = vec![Vec::new(); blocks.len()];
        let mut headers = BTreeSet::new();
        for (s, b) in blocks.iter().enumerate() {
            for edge in b.term.targets() {
                let h = edge.block as usize;
                if h >= blocks.len() {
                    return false;
                }
                if self.dom[s].contains(&h) {
                    headers.insert(h);
                } else {
                    indegree[h] += 1;
                    forward[s].push(h);
                }
            }
        }
        // A cycle without a dominating header cannot use our induction rule.
        let mut roots: Vec<_> = (0..blocks.len()).filter(|&i| indegree[i] == 0).collect();
        let mut count = 0;
        while let Some(s) = roots.pop() {
            count += 1;
            for &d in &forward[s] {
                indegree[d] -= 1;
                if indegree[d] == 0 {
                    roots.push(d);
                }
            }
        }
        count == blocks.len() && headers.into_iter().all(|h| self.loop_ok(h).is_some())
    }

    // Every back edge must have taken the continuing branch on the last
    // visit. A path leaving the dominated region can only reenter through
    // the header, in which case we check its initial arguments afresh.
    fn exits(&self, h: usize, exit: usize) -> bool {
        let mut pending = vec![exit];
        let mut seen = BTreeSet::new();
        while let Some(b) = pending.pop() {
            if b == h {
                return false;
            }
            if seen.insert(b) && self.dom[b].contains(&h) {
                pending.extend(
                    self.body.blocks[b]
                        .term
                        .targets()
                        .iter()
                        .map(|e| e.block as usize),
                );
            }
        }
        true
    }

    // A digit encoder need not explicitly branch on its literal fuel. If x
    // converges by step k, the guard exits on every possible fixed point,
    // and initial fuel >= k, then each actual decrement is safe.
    fn shrinking_loop(&self, h: usize, cond: &Operand, dec: &Operand, rank: usize) -> Option<()> {
        use InstOp::*;
        use Operand::{Reg, I64};
        let header = &self.body.blocks[h];
        let Terminator::Br {
            then_target,
            else_target,
            ..
        } = &header.term
        else {
            return None;
        };
        let mut entries = Vec::new();
        let mut recurrence = None;
        for (s, block) in self.body.blocks.iter().enumerate() {
            for edge in block
                .term
                .targets()
                .into_iter()
                .filter(|e| e.block as usize == h)
            {
                if matches!(block.term, Terminator::Match { .. }) {
                    return None;
                }
                if self.dom[s].contains(&h) {
                    if recurrence.replace((s, edge)).is_some() {
                        return None;
                    }
                } else {
                    entries.push((s, edge));
                }
            }
        }
        let (s, edge) = recurrence?;
        if entries.is_empty()
            || !matches!(dec, Reg(_))
            || !matches!(self.at(edge.args.get(rank)?,s)?,WSub(d,I64(1)) if d==dec)
        {
            return None;
        }
        for (slot, next) in edge.args.iter().enumerate() {
            if slot == rank {
                continue;
            }
            let op = self.at(next, s).or_else(|| self.at(next, h));
            let (input, steps, signed) = match op {
                Some(Shr(x, I64(7))) => (x, 10, true),
                Some(UShr(x, I64(7))) => (x, 5, false),
                Some(Div(x, I64(10))) => (x, 19, false),
                _ => continue,
            };
            if !matches!(input, Reg(_)) || self.slot(input, h) != Some(slot) {
                continue;
            }
            for (src, e) in &entries {
                if !matches!(e.args.get(rank)?,I64(d) if *d>=steps) {
                    return None;
                }
                if matches!(op, Some(UShr(..)))
                    && !matches!(self.at(e.args.get(slot)?,*src)?,BitAnd(_,I64(mask)) if (0..=0xffff_ffff).contains(mask))
                {
                    return None;
                }
            }
            for &fixed in if signed { &[0, -1][..] } else { &[0][..] } {
                let exits_true = guard_at(header, slot, fixed, cond)?;
                let exit = if exits_true { then_target } else { else_target };
                if !self.exits(h, exit.block as usize) {
                    return None;
                }
            }
            return Some(());
        }
        None
    }

    fn loop_ok(&self, h: usize) -> Option<()> {
        use InstOp::*;
        use Operand::{BlockParam, Param, Reg, I64};
        let header = &self.body.blocks[h];
        if h == 0 || !header.is_loop {
            return None;
        }
        let dec = header.dec.as_ref()?;
        let rank = self.slot(dec, h)?;
        let Terminator::Br {
            cond,
            then_target,
            else_target,
        } = &header.term
        else {
            return None;
        };
        let (exit, counter) = match self.at(cond, h)? {
            Ge(i, n) => (then_target, Some((i, n))),
            Lt(i, n) => (else_target, Some((i, n))),
            Le(d, I64(0)) if d == dec => (then_target, None),
            _ => return self.shrinking_loop(h, cond, dec, rank),
        };
        if !self.exits(h, exit.block as usize) {
            return None;
        }
        let mut stride = None;
        let mut even_start_and_bound = true;
        for (s, b) in self.body.blocks.iter().enumerate() {
            for e in b
                .term
                .targets()
                .into_iter()
                .filter(|e| e.block as usize == h)
            {
                if matches!(b.term, Terminator::Match { .. }) {
                    return None;
                }
                let back = self.dom[s].contains(&h);
                let next_rank = e.args.get(rank)?;
                if let Some((idx, bound)) = counter {
                    // Only use a bound invariant throughout this loop.
                    match bound {
                        Param(_) | I64(_) => (),
                        Reg(r) if self.defs[r].0 != h && self.dom[h].contains(&self.defs[r].0) => {}
                        _ => return None,
                    }
                    let slot = self.slot(idx, h)?;
                    if slot == rank {
                        return None;
                    }
                    let next = e.args.get(slot)?;
                    if back {
                        // Verify that the increment matches the subtraction,
                        // including duplicated SSA definitions of i + step.
                        if matches!(idx, BlockParam(_)) && !self.forwards(h, s, slot) {
                            return None;
                        }
                        let add = self.at(next, s)?;
                        let WAdd(i, I64(step @ (1 | 2))) = add else {
                            return None;
                        };
                        if i != idx
                            || stride.replace(*step).is_some_and(|k| k != *step)
                            || !matches!(self.at(next_rank,s)?,WSub(n,j) if n==bound && self.at(j,s)==Some(add))
                        {
                            return None;
                        }
                    } else {
                        // With negative bounds the loop cannot take a back edge.
                        let zero = next == &I64(0) && next_rank == bound;
                        even_start_and_bound &= zero && self.even_entry(s, bound);
                        let fixed = matches!((next,bound,next_rank),(I64(i),I64(n),I64(d)) if *i>=0 && n.checked_sub(*i)==Some(*d));
                        if !(zero || fixed || self.offset_entry(s, next, bound, next_rank)) {
                            return None;
                        }
                    }
                } else if back {
                    // A positive loop-carried countdown guarded by d <= 0.
                    if matches!(dec, BlockParam(_)) && s != h {
                        return None;
                    }
                    if matches!(self.at(next_rank,s),Some(WSub(d,I64(1))) if d==dec) {
                        continue;
                    }
                    // Fuel returned by a nested interpreter need not drop by
                    // exactly one. The edge itself must assert 0 <= new < old.
                    let Terminator::Br {
                        cond,
                        then_target,
                        else_target,
                    } = &b.term
                    else {
                        return None;
                    };
                    let And(lo, hi) = self.at(cond, s)? else {
                        return None;
                    };
                    if then_target != e
                        || else_target.block as usize == h
                        || !matches!(self.at(lo,s),Some(Ge(x,I64(0))) if x==next_rank)
                        || !matches!(self.at(hi,s),Some(Lt(x,y)) if x==next_rank && y==dec)
                    {
                        return None;
                    }
                }
            }
        }
        // A common stride of two preserves parity. With both operands
        // even, i < n implies i + 2 <= n without overflow.
        (stride != Some(2) || even_start_and_bound).then_some(())
    }
}

// A partial evaluation of a typed, straight-line guard. Unknown operands
// never become constants except for a Boolean forced by its other operand.
fn guard_at(header: &crate::ir::Block, slot: usize, value: i64, cond: &Operand) -> Option<bool> {
    use InstOp::*;
    let mut known = BTreeMap::new();
    let read = |a: &Operand, regs: &BTreeMap<u32, i64>| match a {
        Operand::BlockParam(p) if *p as usize == slot => Some(value),
        Operand::I64(v) => Some(*v),
        Operand::Reg(r) => regs.get(r).copied(),
        _ => None,
    };
    for i in &header.insts {
        let eval = |a: &Operand| read(a, &known);
        let v = (|| {
            Some(match &i.op {
                Copy(a) => eval(a)?,
                BitAnd(a, b) => eval(a)? & eval(b)?,
                Shr(a, Operand::I64(7)) => eval(a)? >> 7,
                UShr(a, Operand::I64(7)) => ((eval(a)? as u64) >> 7) as i64,
                Eq(a, b) => i64::from(eval(a)? == eval(b)?),
                Ne(a, b) => i64::from(eval(a)? != eval(b)?),
                Le(a, b) => i64::from(eval(a)? <= eval(b)?),
                Or(a, b) if eval(a) == Some(1) || eval(b) == Some(1) => 1,
                Or(a, b) => eval(a)? | eval(b)?,
                And(a, b) => eval(a)? & eval(b)?,
                _ => return None,
            })
        })();
        if let Some(k) = v {
            known.insert(i.dst, k);
        }
    }
    Some(read(cond, &known)? == 1)
}
