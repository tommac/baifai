//! A leaner way to run a function, for sessions of `baifai try` and `baifai edit`.
//!
//! The first call prepares a function: values that are never alive together share a slot, the last
//! use of a value moves it, so that a list or map nobody else holds changes in place, constants are
//! made once, and a comparison or lookup is one step with the branch that follows it. Results,
//! output and the count of steps are those of `eval_region`. An error has its code and message,
//! but no witness. Functions with contracts, holes or outside effects stay there.

use super::fast::{Names, Plan};
use super::{Diagnostic, PersistentList, RuntimeValue as V, Vm};
use crate::ir::{
    Block, BranchTarget, CallTarget, Effect, Inst, InstOp, Module, Node, NodeId, NodeKind, Operand,
    Terminator, Type,
};
use crate::native::{ByFirstBytes, Native};
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::rc::Rc;

type Run<T> = Result<T, Box<Diagnostic>>;

/// Where an operand comes from: a slot that keeps its value, one that gives it away, a constant.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Arg {
    Keep(u32),
    Take(u32),
    Const(u32),
}
#[derive(Clone, Copy, Debug)]
enum Num {
    At(u32),
    Is(i64),
}
#[derive(Clone, Copy, Debug)]
enum Flag {
    At(u32),
    Is(bool),
}
#[derive(Clone, Copy, Debug)]
enum Math {
    Add,
    Sub,
    Mul,
    Div,
    Mod,
    WAdd,
    WSub,
    WMul,
    And,
    Or,
    Xor,
    Shl,
    Shr,
    UShr,
}
#[derive(Clone, Copy, Debug)]
enum Cmp {
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
}
/// A condition that is computed where it is needed.
#[derive(Debug)]
enum Cond {
    Flag(Flag),
    Not(Flag),
    Ints(Cmp, Num, Num),
    /// Values of any type; the flag says whether they shall be equal.
    Same(bool, Arg, Arg),
}
/// An operation whose result is a value or nothing.
#[derive(Debug)]
enum Get {
    List(Arg, Num),
    Map(Arg, Arg),
    Str(Arg, Num, Num),
    Bytes(Arg, Num, Num),
    Byte(Arg, Num),
    Text(Arg),
    Set(Arg, Num, Arg),
}
#[derive(Debug)]
struct Edge {
    to: u32,
    moves: Box<[(u32, Arg)]>,
    /// The moves form a circle: read everything before writing.
    circle: bool,
    /// Where the payload of a match goes.
    payload: Option<u32>,
}
#[derive(Debug)]
enum Op {
    Copy(Arg),
    Math(Math, Num, Num),
    Neg(Num),
    Cond(Cond),
    Both(Flag, Flag),
    Either(Flag, Flag),
    Sel(Flag, Arg, Arg),
    Tup(Box<[Arg]>),
    Proj(u32, Arg),
    Inj(u32, Rc<Type>, Arg),
    Get(Get, Rc<Type>),
    StrLen(Arg),
    BytesLen(Arg),
    StrConcat(Arg, Arg),
    BytesConcat(Arg, Arg),
    StrToBytes(Arg),
    ListOf(Rc<Type>, Box<[Arg]>),
    ListLen(Arg),
    ListPush(Arg, Arg),
    MapLen(Arg),
    MapPut(Arg, Arg, Arg),
    MapDel(Arg, Arg),
    MapKeys(Arg),
    Call(u32, Box<[Arg]>),
    /// A call whose result is a tuple that is only taken apart, and where each part goes.
    Parts(u32, Box<[Arg]>, Box<[Option<u32>]>),
    Emit(Arg),
    Assert(Flag),
    /// The measure of a loop, which has to fall each time round. The slot of the result keeps it.
    Falls(Num),
    // The ends of a block, with the steps the block takes.
    Ret(Arg, u32),
    /// A tuple, handed over in parts.
    RetParts(Box<[Arg]>, u32),
    Jmp(Edge, u32),
    Br(Cond, Box<(Edge, Edge)>, u32),
    /// Nothing, or a value.
    BrGet(Get, Box<(Edge, Edge)>, u32),
    Match(Arg, Box<[Edge]>, u32),
    Trap(Rc<str>, u32),
}

#[derive(Debug)]
struct Code {
    /// Operations and the slot for the result of each.
    ops: Vec<(Op, u32)>,
    consts: Vec<V>,
    slots: usize,
    fast: Option<Plan>,
}

/// The result of a call. Parts lie in `Lean::out`.
enum Out {
    One(V),
    Parts,
}

#[derive(Clone)]
enum How {
    Unknown,
    Native(Native),
    Lean(Rc<Code>),
    /// As `eval_region` does it.
    Plain,
}

#[derive(Default)]
pub(super) struct Lean<'a> {
    numbers: HashMap<NodeId, u32, ByFirstBytes>,
    names: Option<Names<'a>>,
    funs: Vec<(&'a Node, How)>,
    /// Slots of finished calls, to be used again.
    spare: Vec<Vec<V>>,
    out: Vec<V>,
    pub(super) depth: usize,
}

impl<'a> Lean<'a> {
    fn number(&mut self, module: &'a Module, id: NodeId) -> u32 {
        let next = self.funs.len() as u32;
        let funs = &mut self.funs;
        *self.numbers.entry(id).or_insert_with(|| {
            funs.push((&module.nodes[&id], How::Unknown));
            next
        })
    }
}

fn stop(code: &str, message: impl Into<String>) -> Box<Diagnostic> {
    Box::new(Diagnostic::error(code, message))
}

impl<'a> Vm<'a> {
    /// Calls a function with the arguments at the end of `call_args_stack`.
    pub(super) fn lean(&mut self, id: NodeId, start: usize) -> Result<V, Diagnostic> {
        let f = self.lean.number(self.module, id);
        let mut slots = self.lean.spare.pop().unwrap_or_default();
        slots.extend(self.call_args_stack.drain(start..));
        let r = self.enter(f, slots).map_err(|d| *d)?;
        Ok(self.whole(r))
    }

    fn whole(&mut self, r: Out) -> V {
        match r {
            Out::One(v) => v,
            Out::Parts => V::Tuple(self.lean.out.drain(..).collect()),
        }
    }

    /// Runs function `f`; the first slots hold its arguments.
    fn enter(&mut self, f: u32, mut slots: Vec<V>) -> Run<Out> {
        let (node, how) = &self.lean.funs[f as usize];
        let node: &'a Node = node;
        let code = match how {
            How::Lean(code) => code.clone(),
            How::Native(n) => {
                let n = *n;
                if let Some((r, steps)) = n.run(&slots, &mut self.natives.texts) {
                    self.steps += steps;
                    slots.clear();
                    self.lean.spare.push(slots);
                    return Ok(Out::One(r));
                }
                return self.plain(node, slots);
            }
            How::Plain => return self.plain(node, slots),
            How::Unknown => {
                let native = if self.config.interpret_all {
                    None
                } else {
                    self.natives.find(node)
                };
                let how = if let Some(n) = native {
                    How::Native(n)
                } else {
                    let module = self.module;
                    let lean = &mut self.lean;
                    let code = prepare(node, &mut |id| lean.number(module, id));
                    code.map_or(How::Plain, |mut c| {
                        let names = lean.names.get_or_insert_with(|| Names::new(module));
                        c.fast = Plan::find(node, names);
                        How::Lean(Rc::new(c))
                    })
                };
                self.lean.funs[f as usize].1 = how;
                return self.enter(f, slots);
            }
        };
        if let (Some(p), false) = (&code.fast, self.config.interpret_all) {
            if let Some((r, steps)) = p.run(&mut slots, &mut self.lean.out) {
                self.steps += steps;
                slots.clear();
                self.lean.spare.push(slots);
                return Ok(r.map_or(Out::Parts, Out::One));
            }
        }
        if self.frames.len() + self.lean.depth >= self.config.max_depth {
            let limit = self.config.max_depth;
            return Err(stop("E_RESOURCE", format!("call depth exceeded {limit}")));
        }
        self.lean.depth += 1;
        slots.resize(code.slots, V::Unit);
        let r = self.follow(&code, &mut slots);
        self.lean.depth -= 1;
        slots.clear();
        self.lean.spare.push(slots);
        r
    }

    fn plain(&mut self, node: &'a Node, mut slots: Vec<V>) -> Run<Out> {
        let start = self.call_args_stack.len();
        self.call_args_stack.append(&mut slots);
        self.lean.spare.push(slots);
        let count = self.call_args_stack.len() - start;
        self.interpret_fn(node, start, count, None, None)
            .map(Out::One)
            .map_err(Box::new)
    }

    fn follow(&mut self, code: &Code, slots: &mut [V]) -> Run<Out> {
        let mut at = 0;
        macro_rules! slot {
            ($i:expr) => {
                slots[$i as usize]
            };
        }
        // Most values are numbers: look before calling what frees the others.
        macro_rules! put {
            ($i:expr, $v:expr) => {
                match std::mem::replace(&mut slot!($i), $v) {
                    V::Unit | V::Bool(_) | V::I64(_) => {}
                    old => drop(old),
                }
            };
        }
        macro_rules! val {
            ($a:expr) => {
                match $a {
                    Arg::Keep(i) => slot!(i).clone(),
                    Arg::Take(i) => std::mem::replace(&mut slot!(i), V::Unit),
                    Arg::Const(i) => code.consts[i as usize].clone(),
                }
            };
        }
        macro_rules! see {
            ($a:expr) => {
                match $a {
                    Arg::Keep(i) | Arg::Take(i) => &slot!(i),
                    Arg::Const(i) => &code.consts[i as usize],
                }
            };
        }
        macro_rules! num {
            ($a:expr) => {
                match $a {
                    Num::Is(n) => n,
                    Num::At(i) => match slot!(i) {
                        V::I64(n) => n,
                        _ => unreachable!("checked i64"),
                    },
                }
            };
        }
        macro_rules! flag {
            ($a:expr) => {
                match $a {
                    Flag::Is(b) => b,
                    Flag::At(i) => match slot!(i) {
                        V::Bool(b) => b,
                        _ => unreachable!("checked bool"),
                    },
                }
            };
        }
        macro_rules! cond {
            ($c:expr) => {
                match $c {
                    Cond::Flag(a) => flag!(*a),
                    Cond::Not(a) => !flag!(*a),
                    Cond::Ints(c, a, b) => {
                        let (a, b) = (num!(*a), num!(*b));
                        match c {
                            Cmp::Eq => a == b,
                            Cmp::Ne => a != b,
                            Cmp::Lt => a < b,
                            Cmp::Le => a <= b,
                            Cmp::Gt => a > b,
                            Cmp::Ge => a >= b,
                        }
                    }
                    Cond::Same(want, a, b) => {
                        let same = match (see!(*a), see!(*b)) {
                            (V::I64(a), V::I64(b)) => a == b,
                            (V::Str(a), V::Str(b)) => Rc::ptr_eq(a, b) || a == b,
                            (a, b) => a == b,
                        };
                        same == *want
                    }
                }
            };
        }
        macro_rules! get {
            ($g:expr) => {
                match $g {
                    Get::List(xs, i) => {
                        let i = num!(*i);
                        match see!(*xs) {
                            V::List(_, xs) => {
                                usize::try_from(i).ok().and_then(|i| xs.get(i)).cloned()
                            }
                            _ => unreachable!("checked list"),
                        }
                    }
                    Get::Map(m, k) => match see!(*m) {
                        V::Map(_, _, m) => m.get(see!(*k)).cloned(),
                        _ => unreachable!("checked map"),
                    },
                    Get::Str(s, a, b) => {
                        let range = range(num!(*a), num!(*b));
                        match see!(*s) {
                            V::Str(s) => range.and_then(|r| s.get(r)).map(|s| V::str(s.to_owned())),
                            _ => unreachable!("checked str"),
                        }
                    }
                    Get::Bytes(s, a, b) => {
                        let range = range(num!(*a), num!(*b));
                        match see!(*s) {
                            V::Bytes(s) => {
                                range.and_then(|r| s.get(r)).map(|s| V::bytes(s.to_owned()))
                            }
                            _ => unreachable!("checked bytes"),
                        }
                    }
                    Get::Byte(s, i) => {
                        let i = num!(*i);
                        match see!(*s) {
                            V::Bytes(s) => usize::try_from(i)
                                .ok()
                                .and_then(|i| s.get(i))
                                .map(|b| V::I64(i64::from(*b))),
                            _ => unreachable!("checked bytes"),
                        }
                    }
                    Get::Text(b) => match see!(*b) {
                        V::Bytes(b) => std::str::from_utf8(b).ok().map(|s| V::str(s.to_owned())),
                        _ => unreachable!("checked bytes"),
                    },
                    Get::Set(xs, i, v) => {
                        let (i, v) = (num!(*i), val!(*v));
                        match val!(*xs) {
                            V::List(t, mut xs) => usize::try_from(i)
                                .is_ok_and(|i| xs.set(i, v))
                                .then_some(V::List(t, xs)),
                            _ => unreachable!("checked list"),
                        }
                    }
                }
            };
        }
        macro_rules! go {
            ($e:expr, $payload:expr) => {{
                let e: &Edge = $e;
                if e.circle {
                    let all: Vec<V> = e.moves.iter().map(|m| val!(m.1)).collect();
                    for (m, v) in e.moves.iter().zip(all) {
                        put!(m.0, v);
                    }
                } else {
                    for m in &e.moves {
                        let v = val!(m.1);
                        put!(m.0, v);
                    }
                }
                if let Some(i) = e.payload {
                    put!(i, $payload);
                }
                at = e.to as usize;
            }};
        }
        macro_rules! pay {
            ($steps:expr) => {
                self.steps += *$steps as usize;
                if self.steps > self.config.max_steps {
                    let limit = self.config.max_steps;
                    return Err(stop(
                        "E_RESOURCE",
                        format!("execution exceeded {limit} steps"),
                    ));
                }
            };
        }
        loop {
            let (op, dst) = &code.ops[at];
            at += 1;
            let r = match op {
                Op::Copy(a) => val!(*a),
                Op::Math(m, a, b) => V::I64(math(*m, num!(*a), num!(*b))?),
                Op::Neg(a) => match num!(*a).checked_neg() {
                    Some(n) => V::I64(n),
                    None => return Err(overflow("'neg' (i64::MIN)")),
                },
                Op::Cond(c) => V::Bool(cond!(c)),
                Op::Both(a, b) => V::Bool(flag!(*a) && flag!(*b)),
                Op::Either(a, b) => V::Bool(flag!(*a) || flag!(*b)),
                Op::Sel(c, a, b) => {
                    if flag!(*c) {
                        val!(*a)
                    } else {
                        val!(*b)
                    }
                }
                Op::Tup(xs) if xs.is_empty() => V::Unit,
                Op::Tup(xs) => V::Tuple(xs.iter().map(|x| val!(*x)).collect()),
                Op::Proj(i, t) => {
                    let i = *i as usize;
                    match t {
                        // Nobody else needs it: take the part out.
                        Arg::Take(k) => match std::mem::replace(&mut slot!(*k), V::Unit) {
                            V::Tuple(mut t) => match Rc::get_mut(&mut t) {
                                Some(t) => std::mem::replace(&mut t[i], V::Unit),
                                None => t[i].clone(),
                            },
                            _ => unreachable!("checked tuple"),
                        },
                        t => match see!(*t) {
                            V::Tuple(t) => t[i].clone(),
                            _ => unreachable!("checked tuple"),
                        },
                    }
                }
                Op::Inj(tag, ty, a) => V::Sum {
                    tag: *tag,
                    ty: ty.clone(),
                    payload: Rc::new(val!(*a)),
                },
                Op::Get(g, ty) => {
                    // The type of a part is only known here.
                    let ty = match g {
                        Get::List(a, _) | Get::Map(a, _) | Get::Set(a, ..) => match see!(*a) {
                            V::List(t, _) if matches!(g, Get::Set(..)) => {
                                option(&Type::List(Box::new((**t).clone())))
                            }
                            V::List(t, _) | V::Map(_, t, _) => option(t),
                            _ => unreachable!("checked list or map"),
                        },
                        _ => ty.clone(),
                    };
                    let r = get!(g);
                    V::Sum {
                        tag: u32::from(r.is_some()),
                        ty,
                        payload: Rc::new(r.unwrap_or(V::Unit)),
                    }
                }
                Op::StrLen(a) => match see!(*a) {
                    V::Str(s) => V::I64(s.len() as i64),
                    _ => unreachable!("checked str"),
                },
                Op::BytesLen(a) => match see!(*a) {
                    V::Bytes(s) => V::I64(s.len() as i64),
                    _ => unreachable!("checked bytes"),
                },
                Op::StrConcat(a, b) => {
                    let a = val!(*a);
                    match (a, see!(*b)) {
                        (V::Str(mut a), V::Str(b)) => {
                            Rc::make_mut(&mut a).push_str(b);
                            V::Str(a)
                        }
                        _ => unreachable!("checked str"),
                    }
                }
                Op::BytesConcat(a, b) => {
                    let a = val!(*a);
                    match (a, see!(*b)) {
                        (V::Bytes(mut a), V::Bytes(b)) => {
                            Rc::make_mut(&mut a).extend_from_slice(b);
                            V::Bytes(a)
                        }
                        _ => unreachable!("checked bytes"),
                    }
                }
                Op::StrToBytes(a) => match see!(*a) {
                    V::Str(s) => V::bytes(s.as_bytes().to_vec()),
                    _ => unreachable!("checked str"),
                },
                Op::ListOf(ty, xs) => V::List(
                    ty.clone(),
                    PersistentList::from_vec(xs.iter().map(|x| val!(*x)).collect()),
                ),
                Op::ListLen(a) => match see!(*a) {
                    V::List(_, xs) => V::I64(xs.len() as i64),
                    _ => unreachable!("checked list"),
                },
                Op::ListPush(a, v) => {
                    let v = val!(*v);
                    match val!(*a) {
                        V::List(t, mut xs) => {
                            xs.push(v);
                            V::List(t, xs)
                        }
                        _ => unreachable!("checked list"),
                    }
                }
                Op::MapLen(a) => match see!(*a) {
                    V::Map(_, _, m) => V::I64(m.len() as i64),
                    _ => unreachable!("checked map"),
                },
                Op::MapPut(m, k, v) => {
                    let (k, v) = (val!(*k), val!(*v));
                    match val!(*m) {
                        V::Map(a, b, mut m) => {
                            Rc::make_mut(&mut m).insert(k, v);
                            V::Map(a, b, m)
                        }
                        _ => unreachable!("checked map"),
                    }
                }
                Op::MapDel(m, k) => {
                    let k = val!(*k);
                    match val!(*m) {
                        V::Map(a, b, mut m) => {
                            Rc::make_mut(&mut m).remove(&k);
                            V::Map(a, b, m)
                        }
                        _ => unreachable!("checked map"),
                    }
                }
                Op::MapKeys(m) => match see!(*m) {
                    V::Map(k, _, m) => V::List(
                        k.clone(),
                        PersistentList::from_vec(m.keys().cloned().collect()),
                    ),
                    _ => unreachable!("checked map"),
                },
                Op::Call(f, xs) => {
                    let mut own = self.lean.spare.pop().unwrap_or_default();
                    own.extend(xs.iter().map(|x| val!(*x)));
                    let r = self.enter(*f, own)?;
                    self.whole(r)
                }
                Op::Parts(f, xs, to) => {
                    let mut own = self.lean.spare.pop().unwrap_or_default();
                    own.extend(xs.iter().map(|x| val!(*x)));
                    match self.enter(*f, own)? {
                        Out::Parts => {
                            for (i, v) in to.iter().zip(self.lean.out.drain(..)) {
                                if let Some(i) = i {
                                    put!(*i, v);
                                }
                            }
                        }
                        Out::One(V::Tuple(t)) => {
                            for (i, v) in to.iter().zip(t.iter()) {
                                if let Some(i) = i {
                                    put!(*i, v.clone());
                                }
                            }
                        }
                        Out::One(_) => unreachable!("checked tuple"),
                    }
                    continue;
                }
                Op::Emit(a) => {
                    if !self.config.allowed_capabilities.contains(&Effect::IoOut) {
                        return Err(stop(
                            "E_CAPABILITY",
                            "runtime capability 'io.out' was not granted (pass --allow-io)",
                        ));
                    }
                    let text = see!(*a).display();
                    self.output.push_str(&text);
                    self.output.push('\n');
                    V::Unit
                }
                Op::Assert(a) => {
                    if !flag!(*a) {
                        return Err(stop("E_TEST_ASSERT", "test assertion evaluated to false"));
                    }
                    V::Unit
                }
                Op::Falls(n) => {
                    let now = num!(*n);
                    if let V::I64(before) = slot!(*dst) {
                        if now < 0 {
                            let what = format!("loop variant became negative ({now})");
                            return Err(stop("E_DEC_NEGATIVE", what));
                        }
                        if now >= before {
                            let what = format!("loop variant did not decrease ({before} -> {now})");
                            return Err(stop("E_DEC_NOT_DECREASING", what));
                        }
                    }
                    V::I64(now)
                }
                Op::Ret(a, steps) => {
                    pay!(steps);
                    return Ok(Out::One(val!(*a)));
                }
                Op::RetParts(xs, steps) => {
                    pay!(steps);
                    for x in xs {
                        let v = val!(*x);
                        self.lean.out.push(v);
                    }
                    return Ok(Out::Parts);
                }
                Op::Jmp(e, steps) => {
                    pay!(steps);
                    go!(e, V::Unit);
                    continue;
                }
                Op::Br(c, to, steps) => {
                    pay!(steps);
                    if cond!(c) {
                        go!(&to.0, V::Unit);
                    } else {
                        go!(&to.1, V::Unit);
                    }
                    continue;
                }
                Op::BrGet(g, to, steps) => {
                    pay!(steps);
                    match get!(g) {
                        None => go!(&to.0, V::Unit),
                        Some(v) => go!(&to.1, v),
                    }
                    continue;
                }
                Op::Match(a, arms, steps) => {
                    pay!(steps);
                    let V::Sum { tag, payload, .. } = val!(*a) else {
                        unreachable!("checked sum")
                    };
                    let payload = Rc::try_unwrap(payload).unwrap_or_else(|p| (*p).clone());
                    let Some(e) = arms.get(tag as usize) else {
                        let what = format!("match tag {tag} out of arms range");
                        return Err(stop("E_RUNTIME", what));
                    };
                    go!(e, payload);
                    continue;
                }
                Op::Trap(why, steps) => {
                    pay!(steps);
                    let what = format!("executed explicit trap: {why}");
                    return Err(stop("E_TRAP", what));
                }
            };
            put!(*dst, r);
        }
    }
}

fn option(t: &Type) -> Rc<Type> {
    Rc::new(Type::Sum(vec![Type::Unit, t.clone()]))
}
fn range(a: i64, b: i64) -> Option<std::ops::Range<usize>> {
    let (a, b) = (usize::try_from(a).ok()?, usize::try_from(b).ok()?);
    (a <= b).then_some(a..b)
}
fn overflow(what: &str) -> Box<Diagnostic> {
    stop(
        "E_OVERFLOW",
        format!("signed 64-bit integer overflow in {what}"),
    )
}
fn math(m: Math, a: i64, b: i64) -> Run<i64> {
    let zero = |what: &str| {
        stop(
            "E_DIV_ZERO",
            format!("integer division by zero in '{what}'"),
        )
    };
    let shift = (b as u32) & 63;
    Ok(match m {
        Math::Add => a.checked_add(b).ok_or_else(|| overflow("'add'"))?,
        Math::Sub => a.checked_sub(b).ok_or_else(|| overflow("'sub'"))?,
        Math::Mul => a.checked_mul(b).ok_or_else(|| overflow("'mul'"))?,
        Math::Div if b == 0 => return Err(zero("div")),
        Math::Mod if b == 0 => return Err(zero("mod")),
        Math::Div => a
            .checked_div(b)
            .ok_or_else(|| overflow("'div' (i64::MIN / -1)"))?,
        Math::Mod => a
            .checked_rem(b)
            .ok_or_else(|| overflow("'mod' (i64::MIN % -1)"))?,
        Math::WAdd => a.wrapping_add(b),
        Math::WSub => a.wrapping_sub(b),
        Math::WMul => a.wrapping_mul(b),
        Math::And => a & b,
        Math::Or => a | b,
        Math::Xor => a ^ b,
        Math::Shl => a.wrapping_shl(shift),
        Math::Shr => a.wrapping_shr(shift),
        Math::UShr => (a as u64).wrapping_shr(shift) as i64,
    })
}

/// The edges at the end of a block.
fn targets(t: &Terminator) -> Vec<&BranchTarget> {
    match t {
        Terminator::Ret(_) | Terminator::Trap(_) => vec![],
        Terminator::Jmp(t) => vec![t],
        Terminator::Br {
            then_target,
            else_target,
            ..
        } => vec![then_target, else_target],
        Terminator::Match { arms, .. } => arms.iter().collect(),
    }
}

/// How values are numbered: registers, then parameters, then the parameters of each block.
struct Values {
    regs: usize,
    params: usize,
    blocks: Vec<usize>,
    /// The constant that a register is; it needs no slot.
    known: Vec<Option<u32>>,
    /// Registers that are tuples nobody makes: they are passed on in parts.
    split: Vec<bool>,
}
impl Values {
    fn of(&self, block: usize, o: &Operand) -> Option<usize> {
        match o {
            Operand::Reg(r) => {
                let r = *r as usize;
                (self.known[r].is_none() && !self.split[r]).then_some(r)
            }
            Operand::Param(p) => Some(self.regs + *p as usize),
            Operand::BlockParam(p) => Some(self.blocks[block] + *p as usize),
            _ => None,
        }
    }
}

struct Prepare<'n> {
    blocks: &'n [Block],
    v: Values,
    /// Values alive where a block begins, without its own parameters.
    alive: Vec<BTreeSet<usize>>,
    slot: Vec<u32>,
    slots: usize,
    /// The slot for the measure of each loop, and the blocks that lie on every way to a block.
    measure: Vec<Option<u32>>,
    above: Vec<BTreeSet<usize>>,
    consts: Vec<V>,
    /// For a call that is split, the registers for the parts of its result.
    parts: BTreeMap<usize, Vec<Option<usize>>>,
    /// The tuple that a block returns in parts, as the number of its instruction.
    tail: Vec<Option<usize>>,
}

/// The function in its lean form, or nothing if it has something only `eval_region` does.
fn prepare(node: &Node, number: &mut dyn FnMut(NodeId) -> u32) -> Option<Code> {
    let body = node.body.as_ref()?;
    let plain = node.kind != NodeKind::Fn
        || node.pre.is_some()
        || node.post.is_some()
        || node.dec.is_some()
        || body.blocks.iter().any(|b| b.inv.is_some());
    if plain {
        return None;
    }
    let (regs, params) = (body.register_count(), node.params.len());
    let mut count = regs + params;
    let mut starts = Vec::new();
    for b in &body.blocks {
        starts.push(count);
        count += b.params.len();
    }
    let mut p = Prepare {
        blocks: &body.blocks,
        v: Values {
            regs,
            params,
            blocks: starts,
            known: vec![None; regs],
            split: vec![false; regs],
        },
        alive: vec![BTreeSet::new(); body.blocks.len()],
        slot: vec![u32::MAX; count],
        slots: params.max(1),
        measure: Vec::new(),
        above: Vec::new(),
        consts: Vec::new(),
        parts: BTreeMap::new(),
        tail: vec![None; body.blocks.len()],
    };
    p.find_constants();
    p.find_parts();
    p.find_alive();
    let order = p.order();
    p.give_slots(&order);
    for b in &body.blocks {
        let has = b.is_loop && b.dec.is_some();
        p.measure.push(has.then_some(p.slots as u32));
        p.slots += usize::from(has);
    }
    if p.measure.iter().any(Option::is_some) {
        p.above = super::compute_region_dominators(body);
    }
    p.emit(node, &order, number)
}

impl Prepare<'_> {
    fn find_constants(&mut self) {
        for i in self.blocks.iter().flat_map(|b| &b.insts) {
            let v = match &i.op {
                InstOp::ConstStr(s) => V::str(s.clone()),
                InstOp::ConstBytes(s) => V::bytes(s.clone()),
                InstOp::ListNew(t) => V::list(t.canonicalize(), vec![]),
                InstOp::MapNew(k, v) => V::map(k.canonicalize(), v.canonicalize(), BTreeMap::new()),
                _ => continue,
            };
            self.v.known[i.dst as usize] = Some(self.consts.len() as u32);
            self.consts.push(v);
        }
    }
    /// Finds results that are only taken apart, and tuples that are only made to be returned.
    fn find_parts(&mut self) {
        let mut uses = vec![0usize; self.v.regs];
        let mut count = |o: &Operand| {
            if let Operand::Reg(r) = o {
                uses[*r as usize] += 1;
            }
        };
        for b in self.blocks {
            b.insts
                .iter()
                .flat_map(|i| i.op.operands())
                .for_each(&mut count);
            targets(&b.term)
                .iter()
                .flat_map(|t| &t.args)
                .for_each(&mut count);
            match &b.term {
                Terminator::Ret(o) => count(o),
                Terminator::Br { cond, .. } => count(cond),
                Terminator::Match { scrutinee, .. } => count(scrutinee),
                _ => {}
            }
            b.dec.iter().for_each(&mut count);
        }
        for (b, block) in self.blocks.iter().enumerate() {
            for (k, i) in block.insts.iter().enumerate() {
                let d = i.dst as usize;
                match &i.op {
                    InstOp::Call(..) if uses[d] > 0 => {
                        let mut to: Vec<Option<usize>> = Vec::new();
                        let mut found = 0;
                        for j in &block.insts[k + 1..] {
                            let InstOp::Proj(n, Operand::Reg(t)) = &j.op else {
                                continue;
                            };
                            let n = *n as usize;
                            if *t as usize != d || to.get(n).is_some_and(Option::is_some) {
                                continue;
                            }
                            to.resize(to.len().max(n + 1), None);
                            to[n] = Some(j.dst as usize);
                            found += 1;
                        }
                        if found == uses[d] {
                            self.v.split[d] = true;
                            self.parts.insert(d, to);
                        }
                    }
                    InstOp::Tup(xs) if xs.len() > 1 && uses[d] == 1 => {
                        if block.term == Terminator::Ret(Operand::Reg(i.dst)) {
                            self.v.split[d] = true;
                            self.tail[b] = Some(k);
                        }
                    }
                    _ => {}
                }
            }
        }
    }
    /// Instructions of a block with their numbers, without those that something else does.
    fn insts(&self, b: usize) -> impl DoubleEndedIterator<Item = (usize, &Inst)> {
        let all = self.blocks[b].insts.iter().enumerate();
        all.filter(move |(k, i)| {
            let part =
                matches!(&i.op, InstOp::Proj(_, Operand::Reg(t)) if self.v.split[*t as usize]);
            !part && self.tail[b] != Some(*k) && self.v.known[i.dst as usize].is_none()
        })
    }
    /// The values an instruction makes.
    fn makes(&self, i: &Inst) -> Vec<usize> {
        let d = i.dst as usize;
        match self.parts.get(&d) {
            Some(to) => to.iter().flatten().copied().collect(),
            None => vec![d],
        }
    }
    fn find_alive(&mut self) {
        loop {
            let mut changed = false;
            for (b, block) in self.blocks.iter().enumerate().rev() {
                let mut live = self.after(b);
                for o in self.end_uses(b) {
                    live.insert(o);
                }
                for (_, i) in self.insts(b).rev() {
                    for d in self.makes(i) {
                        live.remove(&d);
                    }
                    live.extend(i.op.operands().iter().filter_map(|o| self.v.of(b, o)));
                }
                let own = self.v.blocks[b];
                live.retain(|v| *v < own || *v >= own + block.params.len());
                if live != self.alive[b] {
                    self.alive[b] = live;
                    changed = true;
                }
            }
            if !changed {
                break;
            }
        }
    }
    /// Values alive after the end of a block.
    fn after(&self, b: usize) -> BTreeSet<usize> {
        let next = targets(&self.blocks[b].term);
        next.iter()
            .flat_map(|t| self.alive[t.block as usize].iter().copied())
            .collect()
    }
    fn end_uses(&self, b: usize) -> Vec<usize> {
        let t = &self.blocks[b].term;
        let own = match t {
            Terminator::Ret(o) => Some(o),
            Terminator::Br { cond, .. } => Some(cond),
            Terminator::Match { scrutinee, .. } => Some(scrutinee),
            _ => None,
        };
        let parts = self.tail[b].into_iter();
        let parts = parts.flat_map(|k| self.blocks[b].insts[k].op.operands());
        let edges = targets(t);
        let measure = self.blocks[b].dec.as_ref();
        own.into_iter()
            .chain(measure)
            .chain(parts)
            .chain(edges.iter().flat_map(|t| t.args.iter()))
            .filter_map(|o| self.v.of(b, o))
            .collect()
    }
    /// The last place in block `b` that uses each value: the number of an instruction or the end.
    fn last_uses(&self, b: usize) -> BTreeMap<usize, usize> {
        let insts = &self.blocks[b].insts;
        let mut last = BTreeMap::new();
        for (k, i) in self.insts(b) {
            for v in i.op.operands().iter().filter_map(|o| self.v.of(b, o)) {
                last.insert(v, k);
            }
        }
        for v in self.end_uses(b) {
            last.insert(v, insts.len());
        }
        last
    }
    /// Blocks that can be reached, each after the ones that dominate it.
    fn order(&self) -> Vec<usize> {
        let mut seen = vec![false; self.blocks.len()];
        let (mut done, mut stack) = (Vec::new(), vec![(0, 0)]);
        seen[0] = true;
        while let Some((b, k)) = stack.pop() {
            match targets(&self.blocks[b].term).get(k) {
                Some(t) => {
                    stack.push((b, k + 1));
                    let t = t.block as usize;
                    if !std::mem::replace(&mut seen[t], true) {
                        stack.push((t, 0));
                    }
                }
                None => done.push(b),
            }
        }
        done.reverse();
        done
    }
    fn give_slots(&mut self, order: &[usize]) {
        // A value that is handed to a parameter best has its slot already.
        let mut hints: BTreeMap<usize, Vec<usize>> = BTreeMap::new();
        for b in order {
            let term = &self.blocks[*b].term;
            let skip = usize::from(matches!(term, Terminator::Match { .. }));
            for t in targets(term) {
                for (k, a) in t.args.iter().enumerate() {
                    if let Some(v) = self.v.of(*b, a) {
                        let p = self.v.blocks[t.block as usize] + skip + k;
                        hints.entry(p).or_default().push(v);
                        hints.entry(v).or_default().push(p);
                    }
                }
            }
        }
        for i in 0..self.v.params {
            self.slot[self.v.regs + i] = i as u32;
        }
        for &b in order {
            let mut used: BTreeSet<u32> = self.alive[b].iter().map(|v| self.slot[*v]).collect();
            let (after, last) = (self.after(b), self.last_uses(b));
            let own = self.v.blocks[b]..self.v.blocks[b] + self.blocks[b].params.len();
            for v in own.clone() {
                self.give(v, &mut used, &hints);
            }
            for v in own {
                if !last.contains_key(&v) {
                    used.remove(&self.slot[v]);
                }
            }
            let insts = self.insts(b).map(|(k, i)| {
                let uses = i.op.operands().into_iter().filter_map(|o| self.v.of(b, o));
                (k, uses.collect::<Vec<_>>(), self.makes(i))
            });
            for (k, uses, makes) in insts.collect::<Vec<_>>() {
                for v in uses {
                    if last[&v] == k && !after.contains(&v) {
                        used.remove(&self.slot[v]);
                    }
                }
                for d in &makes {
                    self.give(*d, &mut used, &hints);
                }
                for d in makes {
                    if !after.contains(&d) && !last.contains_key(&d) {
                        used.remove(&self.slot[d]);
                    }
                }
            }
        }
    }
    fn give(&mut self, v: usize, used: &mut BTreeSet<u32>, hints: &BTreeMap<usize, Vec<usize>>) {
        let wanted = hints.get(&v).into_iter().flatten();
        let s = wanted
            .map(|h| self.slot[*h])
            .find(|s| *s != u32::MAX && !used.contains(s))
            .unwrap_or_else(|| (0..).find(|s| !used.contains(s)).expect("a free slot"));
        used.insert(s);
        self.slot[v] = s;
        self.slots = self.slots.max(s as usize + 1);
    }

    fn constant(&mut self, v: V) -> Arg {
        self.consts.push(v);
        Arg::Const(self.consts.len() as u32 - 1)
    }
    /// `dies` says whether this is the last use of a value.
    fn arg(&mut self, b: usize, o: &Operand, dies: &dyn Fn(usize) -> bool) -> Arg {
        if let Operand::Reg(r) = o {
            if let Some(c) = self.v.known[*r as usize] {
                return Arg::Const(c);
            }
        }
        match o {
            Operand::Unit | Operand::Ret => self.constant(V::Unit),
            Operand::Bool(x) => self.constant(V::Bool(*x)),
            Operand::I64(x) => self.constant(V::I64(*x)),
            _ => {
                let v = self.v.of(b, o).expect("a value");
                if dies(v) {
                    Arg::Take(self.slot[v])
                } else {
                    Arg::Keep(self.slot[v])
                }
            }
        }
    }
    fn num(&self, b: usize, o: &Operand) -> Option<Num> {
        match o {
            Operand::I64(n) => Some(Num::Is(*n)),
            _ => Some(Num::At(self.slot[self.v.of(b, o)?])),
        }
    }
    fn flag(&self, b: usize, o: &Operand) -> Option<Flag> {
        match o {
            Operand::Bool(x) => Some(Flag::Is(*x)),
            _ => Some(Flag::At(self.slot[self.v.of(b, o)?])),
        }
    }
    fn cond(&mut self, b: usize, op: &InstOp) -> Option<Cond> {
        let ints =
            |c, x: &Operand, y: &Operand| Some(Cond::Ints(c, self.num(b, x)?, self.num(b, y)?));
        match op {
            InstOp::Lt(x, y) => ints(Cmp::Lt, x, y),
            InstOp::Le(x, y) => ints(Cmp::Le, x, y),
            InstOp::Gt(x, y) => ints(Cmp::Gt, x, y),
            InstOp::Ge(x, y) => ints(Cmp::Ge, x, y),
            InstOp::Eq(x, y) | InstOp::Ne(x, y) => {
                let equal = matches!(op, InstOp::Eq(..));
                if matches!(x, Operand::I64(_)) || matches!(y, Operand::I64(_)) {
                    return ints(if equal { Cmp::Eq } else { Cmp::Ne }, x, y);
                }
                let (x, y) = (self.arg(b, x, &|_| false), self.arg(b, y, &|_| false));
                Some(Cond::Same(equal, x, y))
            }
            InstOp::Not(x) => Some(Cond::Not(self.flag(b, x)?)),
            _ => None,
        }
    }
    fn get(&mut self, b: usize, op: &InstOp, dies: &dyn Fn(usize) -> bool) -> Option<(Get, Type)> {
        let no = |_: usize| false;
        Some(match op {
            InstOp::ListGet(x, i) => (Get::List(self.arg(b, x, &no), self.num(b, i)?), Type::Unit),
            InstOp::MapGet(x, k) => (
                Get::Map(self.arg(b, x, &no), self.arg(b, k, &no)),
                Type::Unit,
            ),
            InstOp::StrSlice(s, i, j) => (
                Get::Str(self.arg(b, s, &no), self.num(b, i)?, self.num(b, j)?),
                Type::Str,
            ),
            InstOp::BytesSlice(s, i, j) => (
                Get::Bytes(self.arg(b, s, &no), self.num(b, i)?, self.num(b, j)?),
                Type::Bytes,
            ),
            InstOp::ByteAt(s, i) => (Get::Byte(self.arg(b, s, &no), self.num(b, i)?), Type::I64),
            InstOp::BytesToStr(s) => (Get::Text(self.arg(b, s, &no)), Type::Str),
            InstOp::ListSet(x, i, v) => (
                Get::Set(self.arg(b, x, dies), self.num(b, i)?, self.arg(b, v, dies)),
                Type::Unit,
            ),
            _ => return None,
        })
    }
    fn edge(&mut self, b: usize, t: &BranchTarget, skip: usize) -> Edge {
        let to = t.block as usize;
        let args: Vec<Option<usize>> = t.args.iter().map(|a| self.v.of(b, a)).collect();
        let mut moves = Vec::new();
        for (k, a) in t.args.iter().enumerate() {
            let (alive, args) = (self.alive[to].clone(), &args);
            let dies = move |v: usize| {
                !alive.contains(&v) && args.iter().filter(|x| **x == Some(v)).count() == 1
            };
            let a = self.arg(b, a, &dies);
            let d = self.slot[self.v.blocks[to] + skip + k];
            if a != Arg::Keep(d) && a != Arg::Take(d) {
                moves.push((d, a));
            }
        }
        // From outside, a loop starts with a new measure.
        if let Some(m) = self.measure[to] {
            if !self.above[b].contains(&to) {
                moves.push((m, self.constant(V::Unit)));
            }
        }
        // Write a slot only when nothing is left that reads it.
        let mut sorted = Vec::new();
        while let Some(k) = (0..moves.len()).find(|k| {
            let d = moves[*k].0;
            let mut others = (0..moves.len()).filter(|j| j != k);
            !others.any(|j| moves[j].1 == Arg::Keep(d) || moves[j].1 == Arg::Take(d))
        }) {
            sorted.push(moves.remove(k));
        }
        let circle = !moves.is_empty();
        sorted.extend(moves);
        Edge {
            to: t.block,
            moves: sorted.into(),
            circle,
            payload: (skip > 0).then(|| self.slot[self.v.blocks[to]]),
        }
    }

    fn emit(
        mut self,
        node: &Node,
        order: &[usize],
        number: &mut dyn FnMut(NodeId) -> u32,
    ) -> Option<Code> {
        let mut ops: Vec<(Op, u32)> = Vec::new();
        let mut start = vec![0u32; self.blocks.len()];
        for &b in order {
            start[b] = ops.len() as u32;
            let blocks = self.blocks;
            let block = &blocks[b];
            let (after, last) = (self.after(b), self.last_uses(b));
            let steps = block.insts.len() as u32 + 1;
            // The last instruction may become part of the end.
            let end = block.insts.last().filter(|i| {
                let only = Operand::Reg(i.dst);
                let used = self
                    .end_uses(b)
                    .iter()
                    .filter(|v| **v == i.dst as usize)
                    .count();
                let there = match &block.term {
                    Terminator::Br { cond, .. } => *cond == only,
                    Terminator::Match { scrutinee, arms } => *scrutinee == only && arms.len() == 2,
                    _ => false,
                };
                there && used == 1 && !after.contains(&(i.dst as usize))
            });
            let mut merged = None;
            let insts: Vec<(usize, Inst)> = self.insts(b).map(|(k, i)| (k, i.clone())).collect();
            for (k, i) in &insts {
                let k = *k;
                let uses: Vec<_> = i.op.operands().iter().map(|o| self.v.of(b, o)).collect();
                let dies = |v: usize| {
                    last.get(&v) == Some(&k)
                        && !after.contains(&v)
                        && uses.iter().filter(|x| **x == Some(v)).count() == 1
                };
                if k + 1 == block.insts.len() && end.is_some() {
                    merged = match &block.term {
                        Terminator::Br { .. } => self.cond(b, &i.op).map(Ok),
                        _ => self.get(b, &i.op, &dies).map(|g| Err(g.0)),
                    };
                    if merged.is_some() {
                        break;
                    }
                }
                let mut op = self.op(b, node, i.op.clone(), &dies, number)?;
                if let Some(to) = self.parts.get(&(i.dst as usize)) {
                    let to = to.iter().map(|d| d.map(|d| self.slot[d])).collect();
                    let Op::Call(f, xs) = op else {
                        unreachable!("only calls are split")
                    };
                    op = Op::Parts(f, xs, to);
                }
                ops.push((op, self.slot[i.dst as usize]));
            }
            if let (Some(m), Some(o)) = (self.measure[b], &block.dec) {
                ops.push((Op::Falls(self.num(b, o)?), m));
            }
            let op = match (&block.term, merged) {
                (Terminator::Ret(_), _) if self.tail[b].is_some() => {
                    let made = &block.insts[self.tail[b].unwrap_or_default()].op;
                    let uses = self.end_uses(b);
                    let once = |v: usize| uses.iter().filter(|x| **x == v).count() == 1;
                    let xs = made.operands();
                    let xs = xs.into_iter().map(|x| self.arg(b, x, &once)).collect();
                    Op::RetParts(xs, steps)
                }
                (Terminator::Ret(o), _) => {
                    let o = self.arg(b, o, &|_| true);
                    Op::Ret(o, steps)
                }
                (Terminator::Jmp(t), _) => Op::Jmp(self.edge(b, t, 0), steps),
                (
                    Terminator::Br {
                        cond,
                        then_target,
                        else_target,
                    },
                    merged,
                ) => {
                    let c = match merged {
                        Some(Ok(c)) => c,
                        _ => Cond::Flag(self.flag(b, cond)?),
                    };
                    let to = (self.edge(b, then_target, 0), self.edge(b, else_target, 0));
                    Op::Br(c, Box::new(to), steps)
                }
                (Terminator::Match { arms, .. }, Some(Err(g))) => {
                    let to = (self.edge(b, &arms[0], 1), self.edge(b, &arms[1], 1));
                    Op::BrGet(g, Box::new(to), steps)
                }
                (Terminator::Match { scrutinee, arms }, _) => {
                    let once = self.end_uses(b);
                    let dies = |v: usize| {
                        !after.contains(&v) && once.iter().filter(|x| **x == v).count() == 1
                    };
                    let a = self.arg(b, scrutinee, &dies);
                    let arms = arms.iter().map(|t| self.edge(b, t, 1)).collect();
                    Op::Match(a, arms, steps)
                }
                (Terminator::Trap(why), _) => Op::Trap(why.as_str().into(), steps),
            };
            ops.push((op, 0));
        }
        for (op, _) in &mut ops {
            let fix = |e: &mut Edge| e.to = start[e.to as usize];
            match op {
                Op::Jmp(e, _) => fix(e),
                Op::Br(_, to, _) | Op::BrGet(_, to, _) => {
                    fix(&mut to.0);
                    fix(&mut to.1);
                }
                Op::Match(_, arms, _) => arms.iter_mut().for_each(fix),
                _ => {}
            }
        }
        Some(Code {
            ops,
            consts: self.consts,
            slots: self.slots,
            fast: None,
        })
    }

    fn op(
        &mut self,
        b: usize,
        node: &Node,
        op: InstOp,
        dies: &dyn Fn(usize) -> bool,
        number: &mut dyn FnMut(NodeId) -> u32,
    ) -> Option<Op> {
        if let Some(c) = self.cond(b, &op) {
            return Some(Op::Cond(c));
        }
        if let Some((g, t)) = self.get(b, &op, dies) {
            return Some(Op::Get(g, option(&t)));
        }
        macro_rules! math {
            ($m:ident, $x:expr, $y:expr) => {
                Op::Math(Math::$m, self.num(b, &$x)?, self.num(b, &$y)?)
            };
        }
        macro_rules! arg {
            ($x:expr) => {
                self.arg(b, &$x, dies)
            };
        }
        Some(match op {
            InstOp::Copy(x) => Op::Copy(arg!(x)),
            InstOp::Add(x, y) => math!(Add, x, y),
            InstOp::Sub(x, y) => math!(Sub, x, y),
            InstOp::Mul(x, y) => math!(Mul, x, y),
            InstOp::Div(x, y) => math!(Div, x, y),
            InstOp::Mod(x, y) => math!(Mod, x, y),
            InstOp::WAdd(x, y) => math!(WAdd, x, y),
            InstOp::WSub(x, y) => math!(WSub, x, y),
            InstOp::WMul(x, y) => math!(WMul, x, y),
            InstOp::BitAnd(x, y) => math!(And, x, y),
            InstOp::BitOr(x, y) => math!(Or, x, y),
            InstOp::BitXor(x, y) => math!(Xor, x, y),
            InstOp::Shl(x, y) => math!(Shl, x, y),
            InstOp::Shr(x, y) => math!(Shr, x, y),
            InstOp::UShr(x, y) => math!(UShr, x, y),
            InstOp::Neg(x) => Op::Neg(self.num(b, &x)?),
            InstOp::And(x, y) => Op::Both(self.flag(b, &x)?, self.flag(b, &y)?),
            InstOp::Or(x, y) => Op::Either(self.flag(b, &x)?, self.flag(b, &y)?),
            InstOp::Sel(c, x, y) => {
                let c = self.flag(b, &c)?;
                Op::Sel(c, arg!(x), arg!(y))
            }
            InstOp::Tup(xs) => Op::Tup(xs.iter().map(|x| arg!(*x)).collect()),
            InstOp::Proj(i, x) => Op::Proj(i, arg!(x)),
            InstOp::Inj(i, t, x) => Op::Inj(i, Rc::new(t.canonicalize()), arg!(x)),
            InstOp::StrLen(x) => Op::StrLen(arg!(x)),
            InstOp::BytesLen(x) => Op::BytesLen(arg!(x)),
            InstOp::StrConcat(x, y) => Op::StrConcat(arg!(x), arg!(y)),
            InstOp::BytesConcat(x, y) => Op::BytesConcat(arg!(x), arg!(y)),
            InstOp::StrToBytes(x) => Op::StrToBytes(arg!(x)),
            InstOp::ListOf(t, xs) => Op::ListOf(
                Rc::new(t.canonicalize()),
                xs.iter().map(|x| arg!(*x)).collect(),
            ),
            InstOp::ListLen(x) => Op::ListLen(arg!(x)),
            InstOp::ListPush(x, v) => Op::ListPush(arg!(x), arg!(v)),
            InstOp::MapLen(x) => Op::MapLen(arg!(x)),
            InstOp::MapPut(m, k, v) => Op::MapPut(arg!(m), arg!(k), arg!(v)),
            InstOp::MapDel(m, k) => Op::MapDel(arg!(m), arg!(k)),
            InstOp::MapKeys(m) => Op::MapKeys(arg!(m)),
            InstOp::Call(f, xs) => {
                let id = match f {
                    CallTarget::SelfNode => node.id,
                    CallTarget::Scc(i) => node.scc_members[i as usize],
                    CallTarget::Node(id) => id,
                };
                Op::Call(number(id), xs.iter().map(|x| arg!(*x)).collect())
            }
            InstOp::Emit(x) => Op::Emit(arg!(x)),
            InstOp::Assert(x) => Op::Assert(self.flag(b, &x)?),
            // Clocks, files and holes; constants and the others are done above.
            _ => return None,
        })
    }
}
