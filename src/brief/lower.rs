//! Typed syntax tree to flat SSA with block parameters.

use super::infer::{bare, constant_bounds, home, list, opt, part, Infer, Ty, NO, YES};
use super::parse::{Fun, E, K, S, SK};
use super::sugar::{root, target_names, visit, visit_e, writes, Info, Names};
use super::{err, Library, Res};
use crate::ir::{
    BranchTarget, Effect, Effects, InstOp, NodeKind, Operand, Terminator, TestMocks, Type,
};
use crate::wire::{RawBlock, RawCallTarget, RawInst, RawInstOp, RawNode, RawRegion};
use std::collections::{BTreeMap, BTreeSet};
use Operand as O;

pub fn ir(t: &Ty) -> Type {
    match t {
        Ty::Int | Ty::V(_) => Type::I64,
        Ty::Bool => Type::Bool,
        Ty::Str => Type::Str,
        Ty::Bytes => Type::Bytes,
        Ty::Unit => Type::Unit,
        Ty::Tup(ts) => Type::Tuple(ts.iter().map(ir).collect()),
        Ty::List(t) => Type::List(Box::new(ir(t))),
        Ty::Set(t) => Type::Map(Box::new(ir(t)), Box::new(Type::Unit)),
        // Insertion order: key to (number, value), number to key, next number.
        Ty::Map(k, v, YES) => Type::Tuple(vec![
            Type::Map(
                Box::new(ir(k)),
                Box::new(Type::Tuple(vec![Type::I64, ir(v)])),
            ),
            Type::Map(Box::new(Type::I64), Box::new(ir(k))),
            Type::I64,
        ]),
        Ty::Map(k, v, _) => Type::Map(Box::new(ir(k)), Box::new(ir(v))),
        Ty::Q(YES, t) => Type::Sum(vec![Type::Unit, ir(bare(t).0)]),
        Ty::Q(_, t) => ir(t),
        // The text, then start and end of every group (-1 when it took no part).
        Ty::Match => Type::Tuple(vec![Type::Str, Type::List(Box::new(Type::I64))]),
    }
}
/// The plain parts of an insertion-ordered dict, as library code sees it.
fn parts(t: &Ty) -> Ty {
    let Ty::Map(k, v, _) = t else { unreachable!() };
    Ty::Tup(vec![
        Ty::Map(
            k.clone(),
            Box::new(Ty::Tup(vec![Ty::Int, (**v).clone()])),
            NO,
        ),
        Ty::Map(Box::new(Ty::Int), k.clone(), NO),
        Ty::Int,
    ])
}
fn ordered(t: &Ty) -> bool {
    match t {
        Ty::Map(_, _, YES) => true,
        Ty::Map(_, t, _) | Ty::List(t) | Ty::Q(_, t) => ordered(t),
        Ty::Tup(ts) => ts.iter().any(ordered),
        _ => false,
    }
}

struct B {
    params: Vec<Type>,
    looped: bool,
    dec: Option<O>,
    insts: Vec<RawInst>,
    term: Option<Terminator>,
}

type Env = BTreeMap<String, O>;

#[derive(Clone)]
struct State {
    block: usize,
    env: Env,
}

#[derive(Default)]
struct Loop {
    breaks: Vec<State>,
    nexts: Vec<State>,
}

/// Something a `for` can walk without building a list first.
enum It {
    Range(O, O, i64),
    List(O, Ty),
    Str(O),
    Bytes(O),
    Items(O, O, Ty),
    Values(O, O, Ty),
    Enumerate(Box<It>, O),
    Zip(Vec<It>),
    Rev(Box<It>),
    /// A list variable the loop body also changes: its length is read every time.
    Live(String, Ty),
}

/// Is a value of this type one of the named Python types? A leading `!` asks for the exact type.
fn is_kind(t: &Ty, names: &str) -> bool {
    let kind = match t {
        Ty::Int | Ty::V(_) => "int",
        Ty::Bool => "bool int",
        Ty::Str => "str",
        Ty::Bytes => "bytes",
        Ty::List(_) => "list tuple",
        Ty::Tup(_) => "tuple list",
        Ty::Set(_) => "set frozenset",
        Ty::Map(..) => "dict",
        _ => "",
    };
    let kind = if names.starts_with('!') {
        kind.split(' ').next().unwrap()
    } else {
        kind
    };
    names.split(' ').any(|n| kind.split(' ').any(|k| k == n))
}

/// Does a loop body give this name another object? `q += [x]` keeps the object.
fn rebound(body: &[S], q: &str) -> bool {
    let mut names = Names::new();
    super::sugar::loops(body, &mut |s| match &s.k {
        SK::Assign(ts, _) => ts.iter().for_each(|t| target_names(t, &mut names)),
        SK::For(t, ..) => target_names(t, &mut names),
        _ => {}
    });
    names.contains(q)
}

/// The parts of a format such as `*>8` or `05d`. A computed width reads as `{}`.
pub struct Layout {
    pub fill: char,
    pub align: Option<char>,
    pub zero: bool,
    pub width: Option<i64>,
}
pub fn layout(spec: &str) -> Option<Layout> {
    let mut cs: Vec<char> = spec.chars().collect();
    if matches!(cs.last(), Some('d' | 's')) {
        cs.pop();
    }
    let (mut fill, mut align) = (' ', None);
    if cs.len() > 1 && matches!(cs[1], '<' | '>' | '^') {
        fill = cs[0];
        align = Some(cs[1]);
        cs.drain(..2);
    } else if matches!(cs.first(), Some('<' | '>' | '^')) {
        align = Some(cs.remove(0));
    }
    let zero = cs.first() == Some(&'0') && align.is_none();
    let w: String = cs.into_iter().collect();
    let width = w.parse::<i64>().ok();
    (width.is_some() || w == "{}").then_some(Layout {
        fill,
        align,
        zero,
        width,
    })
}

pub struct Lower<'a> {
    funs: &'a [Fun],
    info: &'a [Info],
    inf: &'a Infer<'a>,
    lib: &'a mut Library,
    names: &'a [String],
    f: usize,
    blocks: Vec<B>,
    cur: usize,
    reg: u32,
    env: Env,
    dead: bool,
    loops: Vec<Loop>,
    handlers: Vec<Vec<State>>,
    keep: Vec<Names>,
    pub diverges: bool,
    prints: bool,
    pub calls: BTreeSet<String>,
}

impl<'a> Lower<'a> {
    pub fn new(
        funs: &'a [Fun],
        info: &'a [Info],
        inf: &'a Infer<'a>,
        lib: &'a mut Library,
        names: &'a [String],
        f: usize,
    ) -> Self {
        Self {
            funs,
            info,
            inf,
            lib,
            names,
            f,
            blocks: Vec::new(),
            cur: 0,
            reg: 0,
            env: Env::new(),
            dead: false,
            loops: Vec::new(),
            handlers: Vec::new(),
            keep: Vec::new(),
            diverges: false,
            prints: false,
            calls: BTreeSet::new(),
        }
    }

    fn var_ty(&self, n: &str) -> Ty {
        self.inf
            .vars
            .get(&home(self.info[self.f].root, n))
            .map_or(Ty::Int, |t| self.inf.full(t))
    }
    fn ty(&self, e: &E) -> Ty {
        bare(&self.full_ty(e)).0.clone()
    }
    fn full_ty(&self, e: &E) -> Ty {
        self.inf
            .ety
            .get(&e.id)
            .map_or(Ty::Unit, |t| self.inf.full(t))
    }
    fn ret_ty(&self) -> Ty {
        self.inf.full(&self.inf.rets[self.f])
    }

    // ---- blocks ----
    fn block(&mut self, params: Vec<Type>) -> usize {
        self.blocks.push(B {
            params,
            looped: false,
            dec: None,
            insts: Vec::new(),
            term: None,
        });
        self.blocks.len() - 1
    }
    fn emit(&mut self, op: InstOp) -> O {
        let dst = self.reg;
        self.reg += 1;
        self.blocks[self.cur].insts.push(RawInst {
            dst,
            op: RawInstOp::Resolved(op),
        });
        O::Reg(dst)
    }
    fn end(&mut self, t: Terminator) {
        let b = &mut self.blocks[self.cur];
        if b.term.is_none() {
            b.term = Some(t);
        }
    }
    fn jump(&mut self, block: usize, args: Vec<O>) {
        self.end(Terminator::Jmp(BranchTarget {
            block: block as u32,
            args,
        }));
    }
    /// Continues in `b`, with its parameters copied to registers every later block can read.
    fn enter(&mut self, b: usize) -> Vec<O> {
        self.cur = b;
        (0..self.blocks[b].params.len())
            .map(|i| self.emit(InstOp::Copy(O::BlockParam(i as u32))))
            .collect()
    }
    fn branch(&mut self, c: O, a: usize, b: usize) {
        let to = |b: usize| BranchTarget {
            block: b as u32,
            args: vec![],
        };
        self.end(Terminator::Br {
            cond: c,
            then_target: to(a),
            else_target: to(b),
        });
    }
    fn state(&self) -> State {
        State {
            block: self.cur,
            env: self.env.clone(),
        }
    }
    fn after_end(&mut self) {
        self.dead = true;
        self.cur = self.block(vec![]);
    }

    /// Merges control flow. `live` limits the variables that survive; None keeps all but temporaries.
    fn join(
        &mut self,
        states: Vec<(State, Option<O>)>,
        live: Option<&Names>,
        val: Option<&Ty>,
    ) -> Option<O> {
        if states.is_empty() {
            self.after_end();
            return val.map(|t| self.zero(t));
        }
        if states.len() == 1 {
            let (s, v) = states.into_iter().next().unwrap();
            self.cur = s.block;
            self.env = s.env;
            self.dead = false;
            return v;
        }
        let mut names: Names = states
            .iter()
            .flat_map(|s| s.0.env.keys().cloned())
            .collect();
        if let Some(l) = live {
            names.retain(|n| l.contains(n) || self.keep.iter().any(|k| k.contains(n)));
        } else {
            names.retain(|n| !n.starts_with('$') || states.iter().all(|s| s.0.env.contains_key(n)));
        }
        let mut env = Env::new();
        let mut moved = Vec::new();
        for n in names {
            let first = states[0].0.env.get(&n);
            match first {
                Some(v) if states.iter().all(|s| s.0.env.get(&n) == first) => {
                    let v = v.clone();
                    env.insert(n, v);
                }
                _ => moved.push(n),
            }
        }
        let mut params: Vec<Type> = moved.iter().map(|n| ir(&self.var_ty(n))).collect();
        params.extend(val.map(ir));
        let b = self.block(params);
        for (s, v) in states {
            self.cur = s.block;
            let mut args = Vec::new();
            for n in &moved {
                let t = self.var_ty(n);
                args.push(s.env.get(n).cloned().unwrap_or_else(|| self.zero(&t)));
            }
            args.extend(v);
            self.jump(b, args);
        }
        let mut regs = self.enter(b);
        let out = val.and_then(|_| regs.pop());
        env.extend(moved.into_iter().zip(regs));
        self.env = env;
        self.dead = false;
        out
    }

    fn zero(&mut self, t: &Ty) -> O {
        match t {
            Ty::Int | Ty::V(_) => O::I64(0),
            Ty::Bool => O::Bool(false),
            Ty::Unit => O::Unit,
            Ty::Str => self.emit(InstOp::ConstStr(String::new())),
            Ty::Bytes => self.emit(InstOp::ConstBytes(vec![])),
            Ty::Tup(ts) => {
                let xs = ts.iter().map(|t| self.zero(t)).collect();
                self.emit(InstOp::Tup(xs))
            }
            Ty::List(t) => self.emit(InstOp::ListNew(ir(t))),
            Ty::Set(t) => self.emit(InstOp::MapNew(ir(t), Type::Unit)),
            Ty::Map(k, v, YES) => {
                let a = self.emit(InstOp::MapNew(ir(k), Type::Tuple(vec![Type::I64, ir(v)])));
                let b = self.emit(InstOp::MapNew(Type::I64, ir(k)));
                self.emit(InstOp::Tup(vec![a, b, O::I64(0)]))
            }
            Ty::Map(k, v, _) => self.emit(InstOp::MapNew(ir(k), ir(v))),
            Ty::Q(YES, _) => self.emit(InstOp::Inj(0, ir(t), O::Unit)),
            Ty::Q(_, t) => self.zero(t),
            Ty::Match => {
                let a = self.emit(InstOp::ConstStr(String::new()));
                let b = self.emit(InstOp::ListNew(Type::I64));
                self.emit(InstOp::Tup(vec![a, b]))
            }
        }
    }

    // ---- values that may be None ----
    fn fit(&mut self, o: O, from: &Ty, want: &Ty) -> O {
        if let (Ty::Tup(ts), Ty::List(t)) = (bare(from).0, bare(want).0) {
            let o = self.fit(o, from, bare(from).0);
            let xs = (0..ts.len())
                .map(|i| {
                    let p = self.emit(InstOp::Proj(i as u32, o.clone()));
                    self.fit(p, &ts[i], t)
                })
                .collect();
            let l = self.emit(InstOp::ListOf(ir(t), xs));
            return self.fit(l, bare(want).0, want);
        }
        match (bare(from).1, bare(want).1) {
            (true, false) => self.some(o, &ir(bare(from).0), "E_NONE"),
            (false, true) => self.emit(InstOp::Inj(1, ir(want), o)),
            _ => o,
        }
    }
    /// The operand for `e` where a value of type `want` goes.
    fn to(&mut self, e: &E, want: &Ty) -> Res<O> {
        let (o, t) = self.raw(e)?;
        Ok(self.fit(o, &t, want))
    }
    fn is_some(&mut self, o: O, t: &Type) -> O {
        let (none, some) = (self.block(vec![Type::Unit]), self.block(vec![t.clone()]));
        let to = |b: usize| BranchTarget {
            block: b as u32,
            args: vec![],
        };
        self.end(Terminator::Match {
            scrutinee: o,
            arms: vec![to(none), to(some)],
        });
        let out = self.block(vec![Type::Bool]);
        for (b, v) in [(none, false), (some, true)] {
            self.cur = b;
            self.jump(out, vec![O::Bool(v)]);
        }
        self.enter(out).pop().unwrap()
    }

    // ---- dicts ----
    fn entry(&self, t: &Ty) -> (Ty, Type) {
        match t {
            Ty::Map(_, v, YES) => ((**v).clone(), Type::Tuple(vec![Type::I64, ir(v)])),
            Ty::Map(_, v, _) => ((**v).clone(), ir(v)),
            _ => (Ty::Unit, Type::Unit),
        }
    }
    fn lookup(&mut self, m: O, t: &Ty, k: O) -> O {
        let m = if let Ty::Map(_, _, YES) = t {
            self.emit(InstOp::Proj(0, m))
        } else {
            m
        };
        self.emit(InstOp::MapGet(m, k))
    }
    fn payload(&mut self, t: &Ty, v: O) -> O {
        if let Ty::Map(_, _, YES) = t {
            self.emit(InstOp::Proj(1, v))
        } else {
            v
        }
    }
    fn find(&mut self, m: O, t: &Ty, k: O) -> O {
        let r = self.lookup(m, t, k);
        let v = self.some(r, &self.entry(t).1, "E_KEY");
        self.payload(t, v)
    }
    fn find_or(
        &mut self,
        m: O,
        t: &Ty,
        k: O,
        want: &Ty,
        d: impl FnOnce(&mut Self) -> Res<O>,
    ) -> Res<O> {
        let r = self.lookup(m, t, k);
        let (vt, pt) = self.entry(t);
        let (none, ok) = (self.block(vec![Type::Unit]), self.block(vec![pt]));
        let to = |b: usize| BranchTarget {
            block: b as u32,
            args: vec![],
        };
        self.end(Terminator::Match {
            scrutinee: r,
            arms: vec![to(none), to(ok)],
        });
        let env = self.env.clone();
        let v = self.enter(ok).pop().unwrap();
        let v = self.payload(t, v);
        let v = self.fit(v, &vt, want);
        let a = (self.state(), Some(v));
        self.cur = none;
        self.env = env;
        let v = d(self)?;
        let b = (self.state(), Some(v));
        Ok(self.join(vec![a, b], None, Some(want)).unwrap())
    }
    fn store(&mut self, m: O, t: &Ty, k: O, v: O) -> Res<O> {
        let Ty::Map(kt, vt, f) = t else {
            unreachable!()
        };
        if *f == YES {
            let p = parts(t);
            return Ok(self
                .lib_call("_oput", &[(m, p), (k, (**kt).clone()), (v, (**vt).clone())])?
                .0);
        }
        Ok(self.emit(InstOp::MapPut(m, k, v)))
    }
    fn drop_key(&mut self, m: O, t: &Ty, k: O) -> Res<O> {
        if let Ty::Map(kt, _, YES) = t {
            return Ok(self
                .lib_call("_odel", &[(m, parts(t)), (k, (**kt).clone())])?
                .0);
        }
        Ok(self.emit(InstOp::MapDel(m, k)))
    }
    fn keys(&mut self, m: O, t: &Ty) -> Res<O> {
        if let Ty::Map(_, _, YES) = t {
            return Ok(self.lib_call("_okeys", &[(m, parts(t))])?.0);
        }
        Ok(self.emit(InstOp::MapKeys(m)))
    }
    fn count(&mut self, m: O, t: &Ty) -> O {
        let m = if let Ty::Map(_, _, YES) = t {
            self.emit(InstOp::Proj(0, m))
        } else {
            m
        };
        self.emit(InstOp::MapLen(m))
    }

    /// Folds over 0..n without naming a variable.
    fn fold(
        &mut self,
        n: O,
        init: O,
        t: &Type,
        body: impl FnOnce(&mut Self, O, O) -> Res<O>,
    ) -> Res<O> {
        let h = self.block(vec![Type::I64, t.clone()]);
        self.blocks[h].looped = true;
        self.jump(h, vec![O::I64(0), init]);
        let r = self.enter(h);
        let d = self.emit(InstOp::Sub(n.clone(), r[0].clone()));
        self.blocks[h].dec = Some(d);
        let c = self.emit(InstOp::Lt(r[0].clone(), n));
        let (go, out) = (self.block(vec![]), self.block(vec![]));
        self.branch(c, go, out);
        self.cur = go;
        let v = body(self, r[0].clone(), r[1].clone())?;
        let i = self.emit(InstOp::Add(r[0].clone(), O::I64(1)));
        self.jump(h, vec![i, v]);
        self.cur = out;
        Ok(r[1].clone())
    }
    /// Forgets insertion order, which equality ignores.
    fn plain(&mut self, o: O, t: &Ty) -> Res<(O, Ty)> {
        if !ordered(t) {
            return Ok((o, t.clone()));
        }
        fn shape(t: &Ty) -> Ty {
            match t {
                Ty::Map(k, v, _) => Ty::Map(k.clone(), Box::new(shape(v)), NO),
                Ty::List(t) => Ty::List(Box::new(shape(t))),
                Ty::Tup(ts) => Ty::Tup(ts.iter().map(shape).collect()),
                t => t.clone(),
            }
        }
        let want = shape(t);
        let v = match t {
            Ty::Tup(ts) => {
                let mut xs = Vec::new();
                for (i, t) in ts.iter().enumerate() {
                    let p = self.emit(InstOp::Proj(i as u32, o.clone()));
                    xs.push(self.plain(p, t)?.0);
                }
                self.emit(InstOp::Tup(xs))
            }
            Ty::List(e) => {
                let n = self.emit(InstOp::ListLen(o.clone()));
                let l = self.zero(&want);
                self.fold(n, l, &ir(&want), |s, i, acc| {
                    let v = s.get(o, i, e);
                    let v = s.plain(v, e)?.0;
                    Ok(s.emit(InstOp::ListPush(acc, v)))
                })?
            }
            Ty::Map(k, v, _) => {
                let ks = self.keys(o.clone(), t)?;
                let n = self.emit(InstOp::ListLen(ks.clone()));
                let m = self.zero(&want);
                self.fold(n, m, &ir(&want), |s, i, acc| {
                    let key = s.get(ks, i, k);
                    let x = s.find(o, t, key.clone());
                    let x = s.plain(x, v)?.0;
                    Ok(s.emit(InstOp::MapPut(acc, key, x)))
                })?
            }
            _ => o,
        };
        Ok((v, want))
    }

    // ---- failure ----
    fn fail(&mut self, why: &str) {
        // What is raised is known only on this way out.
        let env = self.env.clone();
        if why != "E_RAISE" {
            let kind = match why {
                "E_ASSERT_FAILED" if self.funs[self.f].name.starts_with("_d_") => "TypeError",
                "E_ASSERT_FAILED" => "AssertionError",
                "E_INDEX" => "IndexError",
                "E_KEY" => "KeyError",
                "E_DIV_ZERO" => "ZeroDivisionError",
                "E_NONE" => "TypeError|AttributeError",
                "E_STOP" => "StopIteration",
                _ => "ValueError",
            };
            self.raised(kind, true);
        }
        if self.handlers.is_empty() {
            if self.info[self.f].fails {
                let t = self.sum_ty();
                let v = self.emit(InstOp::Inj(0, t, O::Unit));
                self.leave(v);
            } else {
                self.end(Terminator::Trap(why.to_owned()));
            }
        } else {
            let s = self.state();
            self.handlers.last_mut().unwrap().push(s);
        }
        self.env = env;
    }
    /// Remembers what is raised, for programs whose handlers look at it.
    fn raised(&mut self, kind: &str, implicit: bool) {
        if self.inf.vars.contains_key(&(usize::MAX, "%$k".to_owned())) {
            let k = self.emit(InstOp::ConstStr(kind.into()));
            self.env.insert("%$k".into(), k);
            self.env.insert("%$i".into(), O::Bool(implicit));
        }
    }
    fn fail_if(&mut self, c: O, why: &str) {
        let (bad, ok) = (self.block(vec![]), self.block(vec![]));
        self.branch(c, bad, ok);
        self.cur = bad;
        self.fail(why);
        self.cur = ok;
    }
    /// The payload of an optional core result, or failure.
    fn some(&mut self, sum: O, t: &Type, why: &str) -> O {
        let (none, ok) = (self.block(vec![Type::Unit]), self.block(vec![t.clone()]));
        let to = |b: usize| BranchTarget {
            block: b as u32,
            args: vec![],
        };
        self.end(Terminator::Match {
            scrutinee: sum,
            arms: vec![to(none), to(ok)],
        });
        self.cur = none;
        self.fail(why);
        self.enter(ok).pop().unwrap()
    }
    /// The payload of an optional core result, or a default.
    fn some_or(&mut self, sum: O, t: &Ty, d: impl FnOnce(&mut Self) -> Res<O>) -> Res<O> {
        let (none, ok) = (self.block(vec![Type::Unit]), self.block(vec![ir(t)]));
        let to = |b: usize| BranchTarget {
            block: b as u32,
            args: vec![],
        };
        self.end(Terminator::Match {
            scrutinee: sum,
            arms: vec![to(none), to(ok)],
        });
        let env = self.env.clone();
        let v = self.enter(ok).pop().unwrap();
        let a = (self.state(), Some(v));
        self.cur = none;
        self.env = env;
        let v = d(self)?;
        let b = (self.state(), Some(v));
        Ok(self.join(vec![a, b], None, Some(t)).unwrap())
    }

    // ---- functions ----
    fn sum_ty(&self) -> Type {
        Type::Sum(vec![Type::Unit, ir(&self.inf.full(&self.inf.rets[self.f]))])
    }
    fn result_ty(&self, f: usize) -> (Type, Vec<Ty>) {
        let r = ir(&self.inf.full(&self.inf.rets[f]));
        let base = if self.info[f].fails {
            Type::Sum(vec![Type::Unit, r])
        } else {
            r
        };
        let ch: Vec<Ty> = self.info[f]
            .changes
            .iter()
            .map(|n| self.var_ty(n))
            .collect();
        if ch.is_empty() {
            return (base, ch);
        }
        let mut ts = vec![base];
        ts.extend(ch.iter().map(ir));
        (Type::Tuple(ts), ch)
    }
    fn leave(&mut self, base: O) {
        let ch = &self.info[self.f].changes;
        if ch.is_empty() {
            self.end(Terminator::Ret(base));
            return;
        }
        let mut xs = vec![base];
        for n in ch {
            let v = self.read(n);
            xs.push(v);
        }
        let t = self.emit(InstOp::Tup(xs));
        self.end(Terminator::Ret(t));
    }
    fn ret(&mut self, v: O) {
        let v = if self.info[self.f].fails {
            let t = self.sum_ty();
            self.emit(InstOp::Inj(1, t, v))
        } else {
            v
        };
        self.leave(v);
    }
    fn read(&mut self, n: &str) -> O {
        if let Some(v) = self.env.get(n) {
            return v.clone();
        }
        let t = self.var_ty(n);
        let z = self.zero(&t);
        self.env.insert(n.to_owned(), z.clone());
        z
    }

    pub fn node(mut self) -> Res<(RawNode, bool, BTreeSet<String>)> {
        let f = &self.funs[self.f];
        let info = &self.info[self.f];
        self.block(vec![]);
        let mut params = Vec::new();
        for n in f.params.iter().map(|p| &p.0).chain(&info.captures) {
            self.env.insert(n.clone(), O::Param(params.len() as u32));
            params.push(ir(&self.var_ty(n)));
        }
        let (return_type, _) = self.result_ty(self.f);
        if f.test {
            let (last, init) = f.body.split_last().unwrap();
            let body: Vec<S> = init.to_vec();
            let mut live = Names::new();
            visit(std::slice::from_ref(last), &mut |e| {
                if let K::Name(n) = &e.k {
                    live.insert(n.clone());
                }
            });
            self.suite(&body, &live)?;
            match &last.k {
                SK::Expr(e) if self.ty(e) == Ty::Bool => {
                    let c = self.x(e)?;
                    self.emit(InstOp::Assert(c));
                }
                _ => self.suite(std::slice::from_ref(last), &Names::new())?,
            }
            self.end(Terminator::Ret(O::Unit));
        } else {
            self.suite(&f.body, &info.changes)?;
            if !self.dead {
                let want = self.ret_ty();
                if bare(&want).1 {
                    let z = self.zero(&want);
                    self.ret(z);
                } else if ir(&want) == Type::Unit {
                    self.ret(O::Unit);
                } else {
                    self.end(Terminator::Trap("E_NO_RETURN".into()));
                }
            }
        }
        let mut effects = Effects::new();
        if self.diverges || info.recursive {
            effects.insert(Effect::Diverge);
        }
        if self.prints {
            effects.insert(Effect::IoOut);
        }
        let diverges = !effects.is_empty();
        let blocks = self.prune();
        Ok((
            RawNode {
                bind: Some(self.names[self.f].clone()),
                kind: if f.test { NodeKind::Test } else { NodeKind::Fn },
                params: if f.test { vec![] } else { params },
                return_type: if f.test { Type::Unit } else { return_type },
                effects,
                dec: None,
                pre: None,
                post: None,
                body: Some(RawRegion { blocks }),
                mocks: TestMocks::default(),
            },
            diverges,
            self.calls,
        ))
    }

    /// Drops unreachable blocks and renumbers the rest.
    fn prune(&mut self) -> Vec<RawBlock> {
        let targets = |t: &Terminator| -> Vec<u32> {
            match t {
                Terminator::Jmp(b) => vec![b.block],
                Terminator::Br {
                    then_target,
                    else_target,
                    ..
                } => vec![then_target.block, else_target.block],
                Terminator::Match { arms, .. } => arms.iter().map(|a| a.block).collect(),
                _ => vec![],
            }
        };
        let mut order = vec![0u32];
        let mut map = BTreeMap::from([(0u32, 0u32)]);
        let mut i = 0;
        while i < order.len() {
            let b = &self.blocks[order[i] as usize];
            for t in targets(b.term.as_ref().unwrap_or(&Terminator::Trap(String::new()))) {
                map.entry(t).or_insert_with(|| {
                    order.push(t);
                    order.len() as u32 - 1
                });
            }
            i += 1;
        }
        let fix = |t: BranchTarget| BranchTarget {
            block: map[&t.block],
            args: t.args,
        };
        order
            .iter()
            .map(|b| {
                let b = &mut self.blocks[*b as usize];
                RawBlock {
                    params: std::mem::take(&mut b.params),
                    is_loop: b.looped,
                    inv: None,
                    dec: b.dec.take(),
                    insts: std::mem::take(&mut b.insts),
                    term: match b
                        .term
                        .take()
                        .unwrap_or(Terminator::Trap("E_UNREACHABLE".into()))
                    {
                        Terminator::Jmp(t) => Terminator::Jmp(fix(t)),
                        Terminator::Br {
                            cond,
                            then_target,
                            else_target,
                        } => Terminator::Br {
                            cond,
                            then_target: fix(then_target),
                            else_target: fix(else_target),
                        },
                        Terminator::Match { scrutinee, arms } => Terminator::Match {
                            scrutinee,
                            arms: arms.into_iter().map(fix).collect(),
                        },
                        t => t,
                    },
                }
            })
            .collect()
    }

    // ---- liveness ----
    fn reads(&self, e: &E, out: &mut Names) {
        let info = self.info;
        visit_e(e, &mut |x| match &x.k {
            K::Name(n) => {
                out.insert(n.clone());
            }
            K::User(f, _) => out.extend(info[*f].captures.iter().cloned()),
            _ => {}
        });
    }
    fn live(&self, ss: &[S], after: &Names, lp: Option<&Names>) -> Names {
        let mut l = after.clone();
        for s in ss.iter().rev() {
            match &s.k {
                SK::Expr(e) | SK::Assert(e) | SK::Del(e) => self.reads(e, &mut l),
                SK::Assign(ts, v) => {
                    for t in ts {
                        let mut names = Names::new();
                        target_names(t, &mut names);
                        l.retain(|n| !names.contains(n));
                    }
                    for t in ts {
                        self.target_reads(t, &mut l);
                    }
                    self.reads(v, &mut l);
                }
                SK::Aug(t, _, v) => {
                    self.reads(t, &mut l);
                    self.reads(v, &mut l);
                }
                SK::If(c, a, b) => {
                    let mut x = self.live(a, &l, lp);
                    x.extend(self.live(b, &l, lp));
                    l = x;
                    self.reads(c, &mut l);
                }
                SK::For(t, i, a, b) => {
                    l = self.loop_live(Some(t), None, a, b, &l);
                    self.reads(i, &mut l);
                }
                SK::While(c, a, b) => l = self.loop_live(None, Some(c), a, b, &l),
                SK::Try(a, h, e) => {
                    let hl = self.live(h, &l, lp);
                    let el = self.live(e, &l, lp);
                    let mut x = self.live(a, &el, lp);
                    x.extend(hl);
                    l = x;
                }
                SK::Ret(v) => {
                    l = self.info[self.f].changes.clone();
                    if let Some(v) = v {
                        self.reads(v, &mut l);
                    }
                }
                SK::Break | SK::Continue => l = lp.cloned().unwrap_or(l),
                SK::Raise(_) => l = self.info[self.f].changes.clone(),
                _ => {}
            }
        }
        l
    }
    fn target_reads(&self, t: &E, l: &mut Names) {
        match &t.k {
            K::Name(_) => {}
            K::Tup(xs) | K::List(xs) => xs.iter().for_each(|x| self.target_reads(x, l)),
            K::Star(x) => self.target_reads(x, l),
            _ => self.reads(t, l),
        }
    }
    /// Names live at a loop header, including everything live after the loop.
    fn loop_live(
        &self,
        target: Option<&E>,
        cond: Option<&E>,
        body: &[S],
        other: &[S],
        after: &Names,
    ) -> Names {
        let mut l = self.live(other, after, None);
        l.extend(after.iter().cloned());
        if let Some(c) = cond {
            self.reads(c, &mut l);
        }
        for _ in 0..2 {
            let mut b = self.live(body, &l, Some(&l));
            if let Some(t) = target {
                let mut names = Names::new();
                target_names(t, &mut names);
                b.retain(|n| !names.contains(n));
                self.target_reads(t, &mut b);
            }
            l.extend(b);
        }
        l
    }
    /// Every variable a piece of code may assign or update, through calls too.
    fn touched(&self, ss: &[S]) -> Names {
        let (mut a, mut b) = (Names::new(), Names::new());
        writes(ss, &mut a, &mut b);
        a.extend(b);
        let info = self.info;
        visit(ss, &mut |e| {
            if let K::User(f, _) = &e.k {
                a.extend(info[*f].changes.iter().cloned());
            }
        });
        a
    }

    // ---- statements ----
    fn suite(&mut self, ss: &[S], after: &Names) -> Res<()> {
        for (i, s) in ss.iter().enumerate() {
            if self.dead {
                break;
            }
            let compound = matches!(s.k, SK::If(..) | SK::For(..) | SK::While(..) | SK::Try(..));
            let live = if compound {
                let lp = self.keep.last().cloned();
                self.live(
                    &ss[i + 1..],
                    after,
                    lp.as_ref().filter(|_| !self.loops.is_empty()),
                )
            } else {
                Names::new()
            };
            self.stmt(s, &live)?;
        }
        Ok(())
    }

    fn stmt(&mut self, s: &S, live: &Names) -> Res<()> {
        match &s.k {
            SK::Expr(e) => {
                self.x(e)?;
            }
            SK::Assign(ts, v) => {
                // `a, b = b, a` needs no tuple.
                if let ([E { k: K::Tup(xs), .. }], K::Tup(vs)) = (ts.as_slice(), &v.k) {
                    if xs.len() == vs.len() && !xs.iter().any(|x| matches!(x.k, K::Star(_))) {
                        let vals = vs.iter().map(|v| self.raw(v)).collect::<Res<Vec<_>>>()?;
                        for (x, (o, t)) in xs.iter().zip(vals) {
                            self.assign(x, o, &t)?;
                        }
                        return Ok(());
                    }
                }
                let (o, t) = self.raw(v)?;
                for x in ts {
                    self.assign(x, o.clone(), &t)?;
                }
            }
            SK::Aug(t, op, v) => {
                let (a, b) = (self.ty(t), self.ty(v));
                let mut lits = None;
                if let (Ty::List(t), "+", K::List(xs)) = (&a, *op, &v.k) {
                    lits = Some(xs.iter().map(|x| self.to(x, t)).collect::<Res<Vec<_>>>()?);
                }
                let o = if lits.is_none() { self.x(v)? } else { O::Unit };
                self.update(
                    t,
                    Box::new(move |s, old| {
                        if let Some(xs) = lits {
                            return Ok(xs
                                .into_iter()
                                .fold(old, |l, x| s.emit(InstOp::ListPush(l, x))));
                        }
                        s.arith(op, old, &a, o, &b, false)
                    }),
                )?;
            }
            SK::If(c, a, b) => {
                if let K::Bool(k) = c.k {
                    return self.suite(if k { a } else { b }, live);
                }
                let (yes, no) = (self.block(vec![]), self.block(vec![]));
                self.cond(c, yes, no)?;
                let env = self.env.clone();
                let mut out = Vec::new();
                for (b0, ss) in [(yes, a), (no, b)] {
                    self.cur = b0;
                    self.env = env.clone();
                    self.dead = false;
                    self.suite(ss, live)?;
                    if !self.dead {
                        out.push((self.state(), None));
                    }
                }
                self.join(out, Some(live), None);
            }
            SK::For(t, i, a, b) => self.each(t, i, a, b, live)?,
            SK::While(c, a, b) => {
                self.diverges = true;
                let l = self.loop_live(None, Some(c), a, b, live);
                let probe = [S {
                    line: s.line,
                    k: SK::Expr(c.clone()),
                }];
                let mut names = self.touched(a);
                names.extend(self.touched(&probe));
                names.retain(|n| l.contains(n) || self.keep.iter().any(|k| k.contains(n)));
                let names: Vec<String> = names.into_iter().collect();
                let vals: Vec<O> = names.iter().map(|n| self.read(n)).collect();
                let h = self.block(names.iter().map(|n| ir(&self.var_ty(n))).collect());
                self.blocks[h].looped = true;
                self.jump(h, vals);
                let regs = self.enter(h);
                self.env.extend(names.iter().cloned().zip(regs));
                let (body, out) = (self.block(vec![]), self.block(vec![]));
                let forever = matches!(c.k, K::Bool(true)) || matches!(c.k, K::Int(n) if n != 0);
                if forever {
                    self.jump(body, vec![]);
                } else {
                    self.cond(c, body, out)?;
                }
                let at_exit = State {
                    block: out,
                    env: self.env.clone(),
                };
                self.cur = body;
                self.keep.push(l.clone());
                self.loops.push(Loop::default());
                self.suite(a, &l)?;
                let mut lp = self.loops.pop().unwrap();
                self.keep.pop();
                if !self.dead {
                    lp.nexts.push(self.state());
                }
                if !lp.nexts.is_empty() {
                    self.join(
                        lp.nexts.into_iter().map(|s| (s, None)).collect(),
                        Some(&l),
                        None,
                    );
                    let vals = names.iter().map(|n| self.read(n)).collect();
                    self.jump(h, vals);
                }
                self.finish(
                    if forever { None } else { Some(at_exit) },
                    lp.breaks,
                    b,
                    live,
                )?;
            }
            SK::Ret(v) => {
                let want = self.ret_ty();
                let o = match v {
                    Some(v) => self.to(v, &want)?,
                    None if bare(&want).1 => self.zero(&want),
                    None if ir(&self.inf.full(&self.inf.rets[self.f])) == Type::Unit => O::Unit,
                    None => return err(s.line, "this return needs a value"),
                };
                self.ret(o);
                self.after_end();
            }
            SK::Break | SK::Continue => {
                let st = self.state();
                let Some(l) = self.loops.last_mut() else {
                    return err(s.line, "break or continue outside a loop");
                };
                if matches!(s.k, SK::Break) {
                    &mut l.breaks
                } else {
                    &mut l.nexts
                }
                .push(st);
                self.after_end();
            }
            SK::Raise(kind) => {
                // Not an exception of Python: no handler may take it for one.
                if kind == "$Float!" {
                    self.end(Terminator::Trap("E_FLOAT".into()));
                    self.after_end();
                    return Ok(());
                }
                if kind == "$Unsupported!" {
                    self.end(Terminator::Trap("E_UNSUPPORTED_CHARACTER".into()));
                    self.after_end();
                    return Ok(());
                }
                if !kind.is_empty() {
                    self.raised(kind.trim_end_matches('!'), kind.ends_with('!'));
                }
                self.fail("E_RAISE");
                self.after_end();
            }
            SK::Assert(c) => {
                let (ok, bad) = (self.block(vec![]), self.block(vec![]));
                self.cond(c, ok, bad)?;
                self.cur = bad;
                self.fail("E_ASSERT_FAILED");
                self.cur = ok;
            }
            SK::Try(a, h, e) => {
                let after_ok = self.live(e, live, None);
                let mut at_handler = self.live(h, live, None);
                at_handler.extend(self.info[self.f].changes.iter().cloned());
                self.handlers.push(Vec::new());
                self.keep.push(at_handler.clone());
                self.suite(a, &after_ok)?;
                self.keep.pop();
                let fails = self.handlers.pop().unwrap();
                let mut out = Vec::new();
                if !self.dead {
                    self.suite(e, live)?;
                    if !self.dead {
                        out.push((self.state(), None));
                    }
                }
                if !fails.is_empty() {
                    self.join(
                        fails.into_iter().map(|s| (s, None)).collect(),
                        Some(&at_handler),
                        None,
                    );
                    self.suite(h, live)?;
                    if !self.dead {
                        out.push((self.state(), None));
                    }
                }
                self.join(out, Some(live), None);
            }
            SK::Del(e) => {
                let K::Idx(c, i) = &e.k else {
                    return err(s.line, "del needs an element, as in del d[k]");
                };
                let t = self.ty(c);
                let i = self.x(i)?;
                self.update(c, Box::new(move |s, old| s.remove_at(old, &t, i)))?;
            }
            SK::Note(..) | SK::Pass | SK::Def(_) | SK::Outer(_) => {}
        }
        Ok(())
    }

    fn finish(
        &mut self,
        at_exit: Option<State>,
        breaks: Vec<State>,
        other: &[S],
        live: &Names,
    ) -> Res<()> {
        let mut out: Vec<_> = breaks.into_iter().map(|s| (s, None)).collect();
        if let Some(s) = at_exit {
            self.join(vec![(s, None)], None, None);
            self.suite(other, live)?;
            if !self.dead {
                out.push((self.state(), None));
            }
        }
        self.join(out, Some(live), None);
        Ok(())
    }

    fn each(&mut self, t: &E, i: &E, body: &[S], other: &[S], live: &Names) -> Res<()> {
        let mut names = self.touched(body);
        // Growing the list being walked is seen by the loop; assigning the name again is not.
        let it = match &i.k {
            K::Name(q)
                if names.contains(q) && matches!(self.ty(i), Ty::List(_)) && !rebound(body, q) =>
            {
                It::Live(q.clone(), self.ty(i))
            }
            _ => self.iter(i)?,
        };
        let mut l = self.loop_live(Some(t), None, body, other, live);
        if let It::Live(q, _) = &it {
            l.insert(q.clone());
            self.diverges = true;
        }
        let mut own = Names::new();
        target_names(t, &mut own);
        names.extend(own);
        names.retain(|n| l.contains(n) || self.keep.iter().any(|k| k.contains(n)));
        let names: Vec<String> = names.into_iter().collect();
        let fixed = if matches!(it, It::Live(..)) {
            None
        } else {
            Some(self.length(&it))
        };
        let mut args = vec![O::I64(0)];
        args.extend(names.iter().map(|n| self.read(n)).collect::<Vec<_>>());
        let mut params = vec![Type::I64];
        params.extend(names.iter().map(|n| ir(&self.var_ty(n))));
        let h = self.block(params);
        self.blocks[h].looped = true;
        self.jump(h, args);
        let mut regs = self.enter(h).into_iter();
        let at = regs.next().unwrap();
        self.env.extend(names.iter().cloned().zip(regs));
        let n = if let Some(n) = fixed {
            let d = self.emit(InstOp::Sub(n.clone(), at.clone()));
            self.blocks[h].dec = Some(d);
            n
        } else {
            self.length(&it)
        };
        let c = self.emit(InstOp::Lt(at.clone(), n));
        let (go, out) = (self.block(vec![]), self.block(vec![]));
        self.branch(c, go, out);
        let at_exit = State {
            block: out,
            env: self.env.clone(),
        };
        self.cur = go;
        self.bind(t, &it, at.clone())?;
        self.keep.push(l.clone());
        self.loops.push(Loop::default());
        self.suite(body, &l)?;
        let mut lp = self.loops.pop().unwrap();
        self.keep.pop();
        if !self.dead {
            lp.nexts.push(self.state());
        }
        if !lp.nexts.is_empty() {
            self.join(
                lp.nexts.into_iter().map(|s| (s, None)).collect(),
                Some(&l),
                None,
            );
            let mut args = vec![self.emit(InstOp::Add(at, O::I64(1)))];
            args.extend(names.iter().map(|n| self.read(n)).collect::<Vec<_>>());
            self.jump(h, args);
        }
        self.finish(Some(at_exit), lp.breaks, other, live)
    }

    /// Assigns one element without building a pair for `for k, v in ...`.
    fn bind(&mut self, t: &E, it: &It, at: O) -> Res<()> {
        if let K::Tup(xs) = &t.k {
            if xs.len() == 2 && !xs.iter().any(|x| matches!(x.k, K::Star(_))) {
                match it {
                    It::Items(ks, m, mt) => {
                        let Ty::Map(kt, vt, _) = mt else {
                            unreachable!()
                        };
                        let k = self.get(ks.clone(), at, kt);
                        let v = self.find(m.clone(), mt, k.clone());
                        self.assign(&xs[0], k, kt)?;
                        return self.assign(&xs[1], v, vt);
                    }
                    It::Enumerate(i, s) => {
                        let n = self.emit(InstOp::Add(at.clone(), s.clone()));
                        self.assign(&xs[0], n, &Ty::Int)?;
                        return self.bind(&xs[1], i, at);
                    }
                    It::Zip(is) if is.len() == 2 => {
                        self.bind(&xs[0], &is[0], at.clone())?;
                        return self.bind(&xs[1], &is[1], at);
                    }
                    _ => {}
                }
            }
        }
        let (v, vt) = self.element(it, at)?;
        self.assign(t, v, &vt)
    }

    fn get(&mut self, l: O, i: O, t: &Ty) -> O {
        let r = self.emit(InstOp::ListGet(l, i));
        self.some(r, &ir(t), "E_INDEX")
    }

    // ---- iteration ----
    fn iter(&mut self, e: &E) -> Res<It> {
        match &e.k {
            K::Call(n, xs, _) => match n.as_str() {
                "range" => {
                    let v = xs.iter().map(|x| self.x(x)).collect::<Res<Vec<_>>>()?;
                    let step = match xs.get(2).map(|x| &x.k) {
                        None => 1,
                        Some(K::Int(k)) if *k != 0 => *k,
                        _ => {
                            let mut v = v;
                            let (s, b, a) = (v.pop().unwrap(), v.pop().unwrap(), v.pop().unwrap());
                            return self.dynamic_range(a, b, s);
                        }
                    };
                    return Ok(if v.len() == 1 {
                        It::Range(O::I64(0), v[0].clone(), 1)
                    } else {
                        It::Range(v[0].clone(), v[1].clone(), step)
                    });
                }
                "enumerate" => {
                    let i = self.iter(&xs[0])?;
                    let s = if xs.len() > 1 {
                        self.x(&xs[1])?
                    } else {
                        O::I64(0)
                    };
                    return Ok(It::Enumerate(Box::new(i), s));
                }
                "zip" => {
                    return Ok(It::Zip(
                        xs.iter().map(|x| self.iter(x)).collect::<Res<_>>()?,
                    ))
                }
                "reversed" => return Ok(It::Rev(Box::new(self.iter(&xs[0])?))),
                "list" | "$any" => return self.iter(&xs[0]),
                _ => {}
            },
            K::Meth(r, m, _, _) if matches!(m.as_str(), "items" | "keys" | "values") => {
                let t = self.ty(r);
                let Ty::Map(k, ..) = t.clone() else {
                    unreachable!()
                };
                let o = self.x(r)?;
                let ks = self.keys(o.clone(), &t)?;
                return Ok(match m.as_str() {
                    "items" => It::Items(ks, o, t),
                    "keys" => It::List(ks, *k),
                    _ => It::Values(ks, o, t),
                });
            }
            _ => {}
        }
        let o = self.x(e)?;
        Ok(match self.ty(e) {
            Ty::List(t) => It::List(o, *t),
            Ty::Set(t) => It::List(self.emit(InstOp::MapKeys(o)), *t),
            ref t @ Ty::Map(ref k, ..) => It::List(self.keys(o, t)?, (**k).clone()),
            Ty::Str if self.lib.wide => {
                It::List(self.lib_call("_wchars", &[(o, Ty::Str)])?.0, Ty::Str)
            }
            Ty::Str => It::Str(o),
            Ty::Bytes => It::Bytes(o),
            Ty::Tup(ts) => {
                let xs = (0..ts.len())
                    .map(|i| self.emit(InstOp::Proj(i as u32, o.clone())))
                    .collect();
                It::List(self.emit(InstOp::ListOf(ir(&ts[0]), xs)), ts[0].clone())
            }
            _ => return err(e.line, "cannot loop over this"),
        })
    }
    fn dynamic_range(&mut self, a: O, b: O, s: O) -> Res<It> {
        // Count the steps, then list them; only a step known at run time needs this.
        let c = self.emit(InstOp::Eq(s.clone(), O::I64(0)));
        self.fail_if(c, "E_STEP");
        let (v, t) = self.lib_call("_steps", &[(a, Ty::Int), (b, Ty::Int), (s, Ty::Int)])?;
        let Ty::List(t) = t else { unreachable!() };
        Ok(It::List(v, *t))
    }
    fn length(&mut self, it: &It) -> O {
        match it {
            It::Range(a, b, 1) => {
                if *a == O::I64(0) {
                    b.clone()
                } else {
                    self.emit(InstOp::Sub(b.clone(), a.clone()))
                }
            }
            It::Range(a, b, k) => {
                let d = if *k > 0 {
                    self.emit(InstOp::Sub(b.clone(), a.clone()))
                } else {
                    self.emit(InstOp::Sub(a.clone(), b.clone()))
                };
                let m = k.abs();
                let d = self.emit(InstOp::Add(d, O::I64(m - 1)));
                self.emit(InstOp::Div(d, O::I64(m)))
            }
            It::List(l, _) | It::Items(l, ..) | It::Values(l, ..) => {
                self.emit(InstOp::ListLen(l.clone()))
            }
            It::Str(s) => self.emit(InstOp::StrLen(s.clone())),
            It::Bytes(s) => self.emit(InstOp::BytesLen(s.clone())),
            It::Enumerate(i, _) | It::Rev(i) => self.length(i),
            It::Zip(is) => {
                let mut n = self.length(&is[0]);
                for i in &is[1..] {
                    let m = self.length(i);
                    let c = self.emit(InstOp::Lt(m.clone(), n.clone()));
                    n = self.emit(InstOp::Sel(c, m, n));
                }
                n
            }
            It::Live(q, _) => {
                let v = self.read(q);
                self.emit(InstOp::ListLen(v))
            }
        }
    }
    fn element(&mut self, it: &It, at: O) -> Res<(O, Ty)> {
        Ok(match it {
            It::Range(a, _, k) => {
                let d = if *k == 1 {
                    at
                } else {
                    self.emit(InstOp::Mul(at, O::I64(*k)))
                };
                (
                    if *a == O::I64(0) {
                        d
                    } else {
                        self.emit(InstOp::Add(a.clone(), d))
                    },
                    Ty::Int,
                )
            }
            It::List(l, t) => (self.get(l.clone(), at, t), t.clone()),
            It::Str(s) => (self.char_at(s.clone(), at)?, Ty::Str),
            It::Bytes(s) => {
                let r = self.emit(InstOp::ByteAt(s.clone(), at));
                (self.some(r, &Type::I64, "E_INDEX"), Ty::Int)
            }
            It::Items(ks, m, mt) => {
                let Ty::Map(kt, vt, _) = mt else {
                    unreachable!()
                };
                let k = self.get(ks.clone(), at, kt);
                let v = self.find(m.clone(), mt, k.clone());
                (
                    self.emit(InstOp::Tup(vec![k, v])),
                    Ty::Tup(vec![(**kt).clone(), (**vt).clone()]),
                )
            }
            It::Values(ks, m, mt) => {
                let Ty::Map(kt, vt, _) = mt else {
                    unreachable!()
                };
                let k = self.get(ks.clone(), at, kt);
                (self.find(m.clone(), mt, k), (**vt).clone())
            }
            It::Enumerate(i, s) => {
                let n = self.emit(InstOp::Add(at.clone(), s.clone()));
                let (v, t) = self.element(i, at)?;
                (
                    self.emit(InstOp::Tup(vec![n, v])),
                    Ty::Tup(vec![Ty::Int, t]),
                )
            }
            It::Zip(is) => {
                let (mut vs, mut ts) = (Vec::new(), Vec::new());
                for i in is {
                    let (v, t) = self.element(i, at.clone())?;
                    vs.push(v);
                    ts.push(t);
                }
                if vs.len() == 1 {
                    return Ok((self.emit(InstOp::Tup(vs)), Ty::Tup(ts)));
                }
                (self.emit(InstOp::Tup(vs)), Ty::Tup(ts))
            }
            It::Rev(i) => {
                let n = self.length(i);
                let n = self.emit(InstOp::Sub(n, O::I64(1)));
                let j = self.emit(InstOp::Sub(n, at));
                self.element(i, j)?
            }
            It::Live(q, t) => {
                let Ty::List(t) = t else { unreachable!() };
                let v = self.read(q);
                (self.get(v, at, t), (**t).clone())
            }
        })
    }
    /// A list with every element of `e`.
    fn as_list(&mut self, e: &E) -> Res<(O, Ty)> {
        let it = self.iter(e)?;
        if let It::List(o, t) = it {
            return Ok((o, t));
        }
        let Ty::List(elem) = (match self.ty(e) {
            Ty::Str => list(Ty::Str),
            Ty::Bytes => list(Ty::Int),
            t => t,
        }) else {
            unreachable!()
        };
        Ok((self.gather(&it, e)?, *elem))
    }
    fn gather(&mut self, it: &It, e: &E) -> Res<O> {
        let elem = match self.ty(e) {
            Ty::List(t) => *t,
            Ty::Bytes => Ty::Int,
            _ => Ty::Str,
        };
        let n = self.length(it);
        let l0 = self.emit(InstOp::ListNew(ir(&elem)));
        self.fold(n, l0, &Type::List(Box::new(ir(&elem))), |s, i, acc| {
            let (v, vt) = s.element(it, i)?;
            let v = s.shape_to(v, &vt, &elem);
            Ok(s.emit(InstOp::ListPush(acc, v)))
        })
    }
    /// Refits the parts of a freshly built pair to the element type of its list.
    fn shape_to(&mut self, v: O, from: &Ty, want: &Ty) -> O {
        if let (Ty::Tup(a), Ty::Tup(b)) = (from, want) {
            if a != b && a.len() == b.len() {
                let xs = (0..a.len())
                    .map(|i| {
                        let p = self.emit(InstOp::Proj(i as u32, v.clone()));
                        self.shape_to(p, &a[i], &b[i])
                    })
                    .collect();
                return self.emit(InstOp::Tup(xs));
            }
        }
        self.fit(v, from, want)
    }

    // ---- places ----
    fn assign(&mut self, t: &E, v: O, vt: &Ty) -> Res<()> {
        let (v, vt) = if bare(vt).1 && matches!(t.k, K::Tup(_) | K::List(_)) {
            (self.fit(v, vt, bare(vt).0), bare(vt).0)
        } else {
            (v, vt)
        };
        match &t.k {
            K::Name(n) => {
                let v = self.fit(v, vt, &self.var_ty(n));
                self.env.insert(n.clone(), v);
                Ok(())
            }
            K::Idx(c, i) => {
                let ct = self.ty(c);
                let v = self.fit(v, vt, &self.full_ty(t));
                let i = self.index_value(c, i)?;
                self.update(c, Box::new(move |s, old| s.put(old, &ct, i, v)))
            }
            K::Tup(xs) | K::List(xs) => {
                let star = xs.iter().position(|x| matches!(x.k, K::Star(_)));
                match vt {
                    Ty::Tup(ts) if star.is_none() => {
                        for (i, x) in xs.iter().enumerate() {
                            let p = self.emit(InstOp::Proj(i as u32, v.clone()));
                            self.assign(x, p, &ts[i])?;
                        }
                    }
                    _ => {
                        let (l, et) = match vt {
                            Ty::List(t) => (v, (**t).clone()),
                            Ty::Tup(ts) => {
                                // A starred tuple of unlike parts binds its fixed names by position.
                                let after = xs.len() - star.unwrap() - 1;
                                for (i, x) in xs.iter().enumerate() {
                                    if let K::Star(x) = &x.k {
                                        let mid: Vec<O> = (i..ts.len() - after)
                                            .map(|j| self.emit(InstOp::Proj(j as u32, v.clone())))
                                            .collect();
                                        let Ty::List(e) = self.ty_of_target(x) else {
                                            unreachable!()
                                        };
                                        let l = if mid.is_empty() {
                                            self.emit(InstOp::ListNew(ir(&e)))
                                        } else {
                                            self.emit(InstOp::ListOf(ir(&e), mid))
                                        };
                                        self.assign(x, l, &Ty::List(e))?;
                                    } else {
                                        let j = if i < star.unwrap() {
                                            i
                                        } else {
                                            ts.len() - (xs.len() - i)
                                        };
                                        let p = self.emit(InstOp::Proj(j as u32, v.clone()));
                                        self.assign(x, p, &ts[j])?;
                                    }
                                }
                                return Ok(());
                            }
                            Ty::Str => {
                                let n = self.text_len(v.clone())?;
                                let c = self.emit(InstOp::Ne(n, O::I64(xs.len() as i64)));
                                self.fail_if(c, "E_UNPACK");
                                for (i, x) in xs.iter().enumerate() {
                                    let p = self.char_at(v.clone(), O::I64(i as i64))?;
                                    self.assign(x, p, &Ty::Str)?;
                                }
                                return Ok(());
                            }
                            _ => return err(t.line, "cannot unpack this"),
                        };
                        let n = self.emit(InstOp::ListLen(l.clone()));
                        let k = O::I64(xs.len() as i64 - i64::from(star.is_some()));
                        let c = self.emit(if star.is_some() {
                            InstOp::Lt(n.clone(), k)
                        } else {
                            InstOp::Ne(n.clone(), k)
                        });
                        self.fail_if(c, "E_UNPACK");
                        for (i, x) in xs.iter().enumerate() {
                            let from_end = |s: &mut Self, j: usize| {
                                s.emit(InstOp::Sub(n.clone(), O::I64((xs.len() - j) as i64)))
                            };
                            if let K::Star(x) = &x.k {
                                let hi = self.emit(InstOp::Sub(
                                    n.clone(),
                                    O::I64((xs.len() - i - 1) as i64),
                                ));
                                let (p, pt) = self.lib_call(
                                    "_lslice",
                                    &[
                                        (l.clone(), Ty::List(Box::new(et.clone()))),
                                        (O::I64(i as i64), Ty::Int),
                                        (hi, Ty::Int),
                                        (O::I64(1), Ty::Int),
                                    ],
                                )?;
                                self.assign(x, p, &pt)?;
                            } else {
                                let j = if star.is_some_and(|s| i > s) {
                                    from_end(self, i)
                                } else {
                                    O::I64(i as i64)
                                };
                                let p = self.get(l.clone(), j, &et);
                                self.assign(x, p, &et)?;
                            }
                        }
                    }
                }
                Ok(())
            }
            _ => err(t.line, "cannot assign to this"),
        }
    }
    fn ty_of_target(&self, x: &E) -> Ty {
        self.ty(x)
    }
    fn index_value(&mut self, c: &E, i: &E) -> Res<O> {
        if let Ty::Map(k, ..) = self.ty(c) {
            return self.to(i, &k);
        }
        self.x(i)
    }

    /// Replaces the value stored at a place by a function of the old value.
    fn update(&mut self, t: &E, f: Box<dyn FnOnce(&mut Self, O) -> Res<O> + '_>) -> Res<()> {
        match &t.k {
            K::Name(n) => {
                let old = self.read(n);
                let t = self.var_ty(n);
                let old = self.fit(old, &t, bare(&t).0);
                let new = f(self, old)?;
                let new = self.fit(new, bare(&t).0, &t);
                self.env.insert(n.clone(), new);
                Ok(())
            }
            K::Idx(c, i) => {
                let (ct, et) = (self.ty(c), self.full_ty(t));
                let i = self.index_value(c, i)?;
                // Only a default dict grows by being updated.
                let lenient = self.inf.library
                    || root(c).is_none_or(|r| {
                        r.starts_with('$')
                            || self
                                .inf
                                .defaults
                                .contains_key(r.trim_start_matches('%').split('\'').next().unwrap())
                    });
                self.update(
                    c,
                    Box::new(move |s, old| {
                        let b = bare(&et).0.clone();
                        let e = if let Ty::Map(..) = ct {
                            if lenient {
                                s.find_or(old.clone(), &ct, i.clone(), &b, |s| Ok(s.zero(&b)))?
                            } else {
                                let Ty::Map(_, t, _) = &ct else {
                                    unreachable!()
                                };
                                let e = s.find(old.clone(), &ct, i.clone());
                                s.fit(e, t, &b)
                            }
                        } else {
                            let (e, t) = s.index(old.clone(), &ct, i.clone())?;
                            s.fit(e, &t, &b)
                        };
                        let new = f(s, e)?;
                        let new = s.fit(new, &b, &et);
                        s.put(old, &ct, i, new)
                    }),
                )
            }
            K::Do(ss, v) => {
                self.suite(ss, &{
                    let mut l = Names::new();
                    self.reads(v, &mut l);
                    l.extend(self.env.keys().cloned());
                    l
                })?;
                self.update(v, f)
            }
            _ => {
                // A temporary: compute the change, keep only its result.
                let old = self.x(t)?;
                f(self, old)?;
                Ok(())
            }
        }
    }
    fn at(&mut self, i: O, n: impl FnOnce(&mut Self) -> O) -> O {
        match i {
            O::I64(k) if k >= 0 => i,
            O::I64(k) => {
                let n = n(self);
                self.emit(InstOp::Add(n, O::I64(k)))
            }
            _ => {
                let n = n(self);
                let j = self.emit(InstOp::WAdd(n, i.clone()));
                let c = self.emit(InstOp::Lt(i.clone(), O::I64(0)));
                self.emit(InstOp::Sel(c, j, i))
            }
        }
    }
    /// The stored element and its own type, which may allow None.
    fn index(&mut self, c: O, ct: &Ty, i: O) -> Res<(O, Ty)> {
        Ok(match ct {
            Ty::List(et) => {
                let l = c.clone();
                let j = self.at(i, |s| s.emit(InstOp::ListLen(l)));
                (self.get(c, j, et), (**et).clone())
            }
            Ty::Map(_, v, _) => (self.find(c, ct, i), (**v).clone()),
            Ty::Match => (
                self.lib_call(
                    "_group",
                    &[
                        (c, Ty::Tup(vec![Ty::Str, Ty::List(Box::new(Ty::Int))])),
                        (i, Ty::Int),
                    ],
                )?
                .0,
                opt(Ty::Str),
            ),
            Ty::Str => {
                let j = if self.lib.wide {
                    let l = self.text_len(c.clone())?;
                    self.at(i, |_| l)
                } else {
                    let l = c.clone();
                    self.at(i, |s| s.emit(InstOp::StrLen(l)))
                };
                (self.char_at(c, j)?, Ty::Str)
            }
            Ty::Bytes => {
                let l = c.clone();
                let j = self.at(i, |s| s.emit(InstOp::BytesLen(l)));
                let r = self.emit(InstOp::ByteAt(c, j));
                (self.some(r, &Type::I64, "E_INDEX"), Ty::Int)
            }
            Ty::Tup(ts) => match i {
                O::I64(k) => {
                    let j = if k < 0 { k + ts.len() as i64 } else { k } as usize;
                    (self.emit(InstOp::Proj(j as u32, c)), ts[j].clone())
                }
                _ => {
                    let xs = (0..ts.len())
                        .map(|j| self.emit(InstOp::Proj(j as u32, c.clone())))
                        .collect();
                    let l = self.emit(InstOp::ListOf(ir(&ts[0]), xs));
                    let j = self.at(i, |_| O::I64(ts.len() as i64));
                    (self.get(l, j, &ts[0]), ts[0].clone())
                }
            },
            _ => unreachable!(),
        })
    }
    fn char_at(&mut self, s: O, i: O) -> Res<O> {
        let j = self.emit(InstOp::WAdd(i.clone(), O::I64(1)));
        self.part(s, i, j)
    }
    /// Positions in a string count characters. In a program with nothing but ASCII they are bytes.
    fn part(&mut self, s: O, i: O, j: O) -> Res<O> {
        if self.lib.wide {
            let args = [(s, Ty::Str), (i, Ty::Int), (j, Ty::Int)];
            let r = self.lib_call("_wcut", &args)?.0;
            let ok = self.emit(InstOp::Proj(0, r.clone()));
            let bad = self.emit(InstOp::Not(ok));
            self.fail_if(bad, "E_INDEX");
            return Ok(self.emit(InstOp::Proj(1, r)));
        }
        let r = self.emit(InstOp::StrSlice(s, i, j));
        Ok(self.some(r, &Type::Str, "E_INDEX"))
    }
    fn text_len(&mut self, s: O) -> Res<O> {
        if self.lib.wide {
            return Ok(self.lib_call("_wlen", &[(s, Ty::Str)])?.0);
        }
        Ok(self.emit(InstOp::StrLen(s)))
    }
    fn put(&mut self, c: O, ct: &Ty, i: O, v: O) -> Res<O> {
        Ok(match ct {
            Ty::Map(..) => self.store(c, ct, i, v)?,
            Ty::List(_) => {
                let l = c.clone();
                let j = self.at(i, |s| s.emit(InstOp::ListLen(l)));
                let r = self.emit(InstOp::ListSet(c, j, v));
                self.some(r, &ir(ct), "E_INDEX")
            }
            Ty::Tup(ts) => {
                let O::I64(k) = i else {
                    return err(0, "a tuple index must be a constant to assign");
                };
                let k = if k < 0 { k + ts.len() as i64 } else { k } as usize;
                let xs = (0..ts.len())
                    .map(|j| {
                        if j == k {
                            v.clone()
                        } else {
                            self.emit(InstOp::Proj(j as u32, c.clone()))
                        }
                    })
                    .collect();
                self.emit(InstOp::Tup(xs))
            }
            _ => return err(0, "strings cannot be changed in place: build a new one"),
        })
    }
    fn remove_at(&mut self, c: O, t: &Ty, i: O) -> Res<O> {
        Ok(match t {
            Ty::Map(..) => {
                self.find(c.clone(), t, i.clone());
                self.drop_key(c, t, i)?
            }
            Ty::List(e) => {
                let l = c.clone();
                let j = self.at(i, |s| s.emit(InstOp::ListLen(l)));
                self.get(c.clone(), j.clone(), e);
                self.lib_call("_del", &[(c, t.clone()), (j, Ty::Int)])?.0
            }
            _ => return err(0, "del needs a dict or a list"),
        })
    }

    // ---- calls ----
    fn lib_call(&mut self, name: &str, args: &[(O, Ty)]) -> Res<(O, Ty)> {
        let ts: Vec<Ty> = args.iter().map(|a| a.1.clone()).collect();
        let (alias, ret) = self.lib.instance(name, &ts, None)?;
        self.calls.insert(alias.clone());
        let r = self.call(alias, args.iter().map(|a| a.0.clone()).collect());
        Ok((r, ret))
    }
    /// A library call that creates a dict or list of a type the arguments do not show.
    fn lib_make(&mut self, name: &str, args: &[(O, Ty)], ret: &Ty) -> Res<O> {
        let ts: Vec<Ty> = args.iter().map(|a| a.1.clone()).collect();
        let (alias, _) = self.lib.instance(name, &ts, Some(ret))?;
        self.calls.insert(alias.clone());
        Ok(self.call(alias, args.iter().map(|a| a.0.clone()).collect()))
    }
    fn call(&mut self, alias: String, args: Vec<O>) -> O {
        let dst = self.reg;
        self.reg += 1;
        self.blocks[self.cur].insts.push(RawInst {
            dst,
            op: RawInstOp::Call(RawCallTarget::Alias(alias), args),
        });
        O::Reg(dst)
    }
    fn user(&mut self, f: usize, xs: &[E]) -> Res<O> {
        let mut args = Vec::new();
        for (x, p) in xs.iter().zip(&self.funs[f].params) {
            let want = self
                .inf
                .vars
                .get(&home(self.info[f].root, &p.0))
                .map_or(Ty::Int, |t| self.inf.full(t));
            args.push(self.to(x, &want)?);
        }
        for n in &self.info[f].captures {
            let v = self.read(n);
            args.push(v);
        }
        let name = if self.inf.library && f != self.f {
            let var = |n: &String| self.inf.full(&self.inf.vars[&home(self.info[f].root, n)]);
            let ts: Vec<Ty> = self.funs[f].params.iter().map(|p| var(&p.0)).collect();
            self.lib
                .instance(
                    &self.funs[f].name,
                    &ts,
                    Some(&self.inf.full(&self.inf.rets[f])),
                )?
                .0
        } else {
            self.names[f].clone()
        };
        self.calls.insert(name.clone());
        let r = self.call(name, args);
        let changes = &self.info[f].changes;
        let base = if changes.is_empty() {
            r
        } else {
            for (i, n) in changes.iter().enumerate() {
                let v = self.emit(InstOp::Proj(i as u32 + 1, r.clone()));
                self.env.insert(n.clone(), v);
            }
            self.emit(InstOp::Proj(0, r))
        };
        if self.info[f].fails {
            let t = ir(&self.inf.full(&self.inf.rets[f]));
            return Ok(self.some(base, &t, "E_RAISE"));
        }
        Ok(base)
    }

    // ---- expressions ----
    fn truth(&mut self, v: O, t: &Ty) -> O {
        let n = match t {
            Ty::Bool => return v,
            Ty::Int | Ty::V(_) => v,
            Ty::Str => self.emit(InstOp::StrLen(v)),
            Ty::Bytes => self.emit(InstOp::BytesLen(v)),
            Ty::List(_) => self.emit(InstOp::ListLen(v)),
            Ty::Set(_) => self.emit(InstOp::MapLen(v)),
            Ty::Map(..) => self.count(v, t),
            Ty::Unit => return O::Bool(false),
            Ty::Tup(_) | Ty::Match => return O::Bool(true),
            Ty::Q(YES, _) => {
                let (t, _) = bare(t);
                let (none, some) = (self.block(vec![Type::Unit]), self.block(vec![ir(t)]));
                let to = |b: usize| BranchTarget {
                    block: b as u32,
                    args: vec![],
                };
                self.end(Terminator::Match {
                    scrutinee: v,
                    arms: vec![to(none), to(some)],
                });
                let out = self.block(vec![Type::Bool]);
                self.cur = none;
                self.jump(out, vec![O::Bool(false)]);
                let v = self.enter(some).pop().unwrap();
                let c = self.truth(v, t);
                self.jump(out, vec![c]);
                return self.enter(out).pop().unwrap();
            }
            Ty::Q(_, t) => return self.truth(v, t),
        };
        self.emit(InstOp::Ne(n, O::I64(0)))
    }
    /// Branches on a condition, stopping at the first part that decides it.
    fn cond(&mut self, e: &E, yes: usize, no: usize) -> Res<()> {
        match &e.k {
            K::Un("not", a) => self.cond(a, no, yes),
            K::And(a, b) | K::Or(a, b) if !changes_env(e, self.info) => {
                let mid = self.block(vec![]);
                if matches!(e.k, K::And(..)) {
                    self.cond(a, mid, no)?;
                } else {
                    self.cond(a, yes, mid)?;
                }
                self.cur = mid;
                self.cond(b, yes, no)
            }
            _ => {
                let (v, t) = self.raw(e)?;
                let c = self.truth(v, &t);
                self.branch(c, yes, no);
                Ok(())
            }
        }
    }
    fn choose(
        &mut self,
        c: O,
        t: &Ty,
        a: impl FnOnce(&mut Self) -> Res<O>,
        b: impl FnOnce(&mut Self) -> Res<O>,
    ) -> Res<O> {
        let (yes, no) = (self.block(vec![]), self.block(vec![]));
        self.branch(c, yes, no);
        let env = self.env.clone();
        self.cur = yes;
        let v = a(self)?;
        let x = (self.state(), Some(v));
        self.cur = no;
        self.env = env;
        let v = b(self)?;
        let y = (self.state(), Some(v));
        Ok(self.join(vec![x, y], None, Some(t)).unwrap())
    }

    /// The value of `e`; None here is a failure.
    fn x(&mut self, e: &E) -> Res<O> {
        let (o, t) = self.raw(e)?;
        Ok(self.fit(o, &t, bare(&t).0))
    }
    /// The value of `e` with its type, which may allow None.
    fn raw(&mut self, e: &E) -> Res<(O, Ty)> {
        Ok(match &e.k {
            K::Name(n) => (self.read(n), self.var_ty(n)),
            K::None => {
                let t = opt(self.ty(e));
                (self.zero(&t), t)
            }
            K::User(f, xs) => (self.user(*f, xs)?, self.inf.full(&self.inf.rets[*f])),
            // These answer None themselves.
            K::Call(n, xs, _) if matches!(n.as_str(), "$rxone" | "$last") => {
                (self.builtin(e, n, xs)?, opt(self.ty(e)))
            }
            K::Idx(a, i) => {
                let ta = self.ty(a);
                let c = self.x(a)?;
                let i = self.index_value(a, i)?;
                self.index(c, &ta, i)?
            }
            K::Do(ss, v) => {
                // Later code may still need every variable the surrounding expression can see.
                let mut l = Names::new();
                self.reads(v, &mut l);
                l.extend(self.env.keys().cloned());
                l.extend(self.touched(ss).into_iter().filter(|n| !n.starts_with('$')));
                self.suite(ss, &l)?;
                self.dead = false;
                self.raw(v)?
            }
            K::If(c, a, b) => {
                let t = self.full_ty(e);
                let (yes, no) = (self.block(vec![]), self.block(vec![]));
                self.cond(c, yes, no)?;
                let env = self.env.clone();
                self.cur = yes;
                let v = self.to(a, &t)?;
                let x = (self.state(), Some(v));
                self.cur = no;
                self.env = env;
                let v = self.to(b, &t)?;
                let y = (self.state(), Some(v));
                (self.join(vec![x, y], None, Some(&t)).unwrap(), t)
            }
            K::Catch(a, b) => {
                let t = self.full_ty(e);
                self.handlers.push(Vec::new());
                let v = self.to(a, &t)?;
                let ok = (self.state(), Some(v));
                let fails = self.handlers.pop().unwrap();
                if fails.is_empty() {
                    return Ok((ok.1.unwrap(), t));
                }
                self.join(fails.into_iter().map(|s| (s, None)).collect(), None, None);
                let v = self.to(b, &t)?;
                let other = (self.state(), Some(v));
                (self.join(vec![ok, other], None, Some(&t)).unwrap(), t)
            }
            K::And(a, b) | K::Or(a, b) => {
                let t = self.full_ty(e);
                let and = matches!(e.k, K::And(..));
                let (v, ta) = self.raw(a)?;
                let c = self.truth(v.clone(), &ta);
                let as_bool = t == Ty::Bool;
                if as_bool && cheap(b) {
                    let (w, tb) = self.raw(b)?;
                    let d = self.truth(w, &tb);
                    return Ok((
                        self.emit(if and {
                            InstOp::And(c, d)
                        } else {
                            InstOp::Or(c, d)
                        }),
                        t,
                    ));
                }
                let (t1, t2) = (t.clone(), t.clone());
                let right = |s: &mut Self| {
                    let (w, tb) = s.raw(b)?;
                    Ok(if as_bool {
                        s.truth(w, &tb)
                    } else {
                        s.fit(w, &tb, &t1)
                    })
                };
                let left = |s: &mut Self| {
                    Ok(if as_bool {
                        O::Bool(!and)
                    } else {
                        s.fit(v, &ta, &t2)
                    })
                };
                let o = if and {
                    self.choose(c, &t, right, left)?
                } else {
                    self.choose(c, &t, left, right)?
                };
                (o, t)
            }
            K::Meth(r, m, xs, _) if m == "get" && matches!(self.ty(r), Ty::Map(..)) => {
                let (t, want) = (self.ty(r), self.full_ty(e));
                let Ty::Map(kt, ..) = &t else { unreachable!() };
                let o = self.x(r)?;
                let k = self.to(&xs[0], kt)?;
                let d = xs.get(1).map(|d| self.to(d, &want)).transpose()?;
                (
                    self.find_or(o, &t, k, &want, |s| Ok(d.unwrap_or_else(|| s.zero(&want))))?,
                    want,
                )
            }
            K::Meth(..) | K::Call(..) => {
                let v = self.plain_x(e)?;
                // Removing an element hands it over as it was stored.
                (
                    v,
                    if matches!(&e.k, K::Meth(_, m, ..) if matches!(m.as_str(), "pop" | "popleft"))
                    {
                        self.full_ty(e)
                    } else {
                        self.ty(e)
                    },
                )
            }
            _ => (self.plain_x(e)?, self.ty(e)),
        })
    }

    fn plain_x(&mut self, e: &E) -> Res<O> {
        let line = e.line;
        Ok(match &e.k {
            K::Int(n) => O::I64(*n),
            K::Bool(b) => O::Bool(*b),
            K::Unit => O::Unit,
            K::Str(s) => self.emit(InstOp::ConstStr(s.clone())),
            K::Bytes(b) => self.emit(InstOp::ConstBytes(b.clone())),
            K::FStr(ps) => {
                let mut acc: Option<O> = None;
                let mut add = |s: &mut Self, o: O| {
                    acc = Some(match acc.take() {
                        None => o,
                        Some(a) => s.emit(InstOp::StrConcat(a, o)),
                    });
                };
                for (text, v) in ps {
                    if !text.is_empty() {
                        let o = self.emit(InstOp::ConstStr(text.clone()));
                        add(self, o);
                    }
                    if let Some((v, spec)) = v {
                        let (v, width) = match &v.k {
                            K::Call(n, xs, _) if n == "$width" => (&xs[0], Some(&xs[1])),
                            _ => (v, None),
                        };
                        if spec.is_empty() {
                            let o = self.shown(v)?;
                            add(self, o);
                            continue;
                        }
                        let o = self.x(v)?;
                        let t = self.ty(v);
                        let o = self.text(o, &t, line)?;
                        let width = width.map(|w| self.x(w)).transpose()?;
                        let o = self.format(o, &t, spec, width, line)?;
                        add(self, o);
                    }
                }
                acc.unwrap_or_else(|| self.emit(InstOp::ConstStr(String::new())))
            }
            K::Tup(xs) => {
                let Ty::Tup(ts) = self.ty(e) else {
                    unreachable!()
                };
                let v = xs
                    .iter()
                    .zip(&ts)
                    .map(|(x, t)| self.to(x, t))
                    .collect::<Res<_>>()?;
                self.emit(InstOp::Tup(v))
            }
            K::List(xs) => {
                let t = self.ty(e);
                let want = |i: usize| match &t {
                    Ty::List(t) => (**t).clone(),
                    Ty::Tup(ts) => ts[i].clone(),
                    _ => unreachable!(),
                };
                let v: Vec<O> = xs
                    .iter()
                    .enumerate()
                    .map(|(i, x)| self.to(x, &want(i)))
                    .collect::<Res<_>>()?;
                match self.ty(e) {
                    Ty::List(t) if v.is_empty() => self.emit(InstOp::ListNew(ir(&t))),
                    Ty::List(t) => self.emit(InstOp::ListOf(ir(&t), v)),
                    _ => self.emit(InstOp::Tup(v)),
                }
            }
            K::Set(xs) => {
                let t = self.ty(e);
                let mut m = self.zero(&t);
                let Ty::Set(want) = &t else { unreachable!() };
                for x in xs {
                    let v = self.to(x, want)?;
                    m = self.emit(InstOp::MapPut(m, v, O::Unit));
                }
                m
            }
            K::Dict(kv) => {
                let t = self.ty(e);
                let mut m = self.zero(&t);
                for (k, v) in kv {
                    let Ty::Map(kt, vt, _) = &t else {
                        unreachable!()
                    };
                    let (k, v) = (self.to(k, kt)?, self.to(v, vt)?);
                    m = self.store(m, &t, k, v)?;
                }
                m
            }
            K::Bin(op, a, b) => {
                let (ta, tb) = (self.ty(a), self.ty(b));
                let x = self.x(a)?;
                if let (Ty::List(t), "+", K::List(xs)) = (&ta, *op, &b.k) {
                    let mut l = x;
                    for y in xs {
                        let v = self.to(y, t)?;
                        l = self.emit(InstOp::ListPush(l, v));
                    }
                    return Ok(l);
                }
                let y = self.x(b)?;
                let hinted = matches!(b.k, K::Int(n) if n > 0);
                self.arith(op, x, &ta, y, &tb, hinted)?
            }
            K::Un("not", a) => {
                let (v, t) = self.raw(a)?;
                let c = self.truth(v, &t);
                self.emit(InstOp::Not(c))
            }
            K::Un(op, a) => {
                let v = self.x(a)?;
                let v = self.int(v, &self.ty(a));
                self.emit(if *op == "-" {
                    InstOp::Neg(v)
                } else {
                    InstOp::BitXor(v, O::I64(-1))
                })
            }
            K::Cmp(a, rest) => {
                if rest.len() == 1 {
                    let (l, lt) = self.raw(a)?;
                    return self.compare(l, &lt, rest[0].0, &rest[0].1);
                }
                let mut l = self.x(a)?;
                let mut lt = self.ty(a);
                let simple = rest
                    .iter()
                    .all(|r| matches!(r.1.k, K::Int(_) | K::Name(_) | K::Str(_)));
                if simple {
                    let mut acc = None;
                    for (op, b) in rest {
                        let r = self.x(b)?;
                        let rt = self.ty(b);
                        let c = self.relation(op, l, &lt, r.clone(), &rt)?;
                        acc = Some(match acc {
                            None => c,
                            Some(p) => self.emit(InstOp::And(p, c)),
                        });
                        l = r;
                        lt = rt;
                    }
                    return Ok(acc.unwrap());
                }
                self.chain(l, &lt, rest)?
            }
            K::Slice(a, ps) => self.slice(a, ps)?,
            K::Call(n, xs, _) => self.builtin(e, n, xs)?,
            K::Meth(r, m, xs, _) => self.method(e, r, m, xs)?,
            _ => return err(line, "unexpected form"),
        })
    }

    fn chain(&mut self, l: O, lt: &Ty, rest: &[(&'static str, E)]) -> Res<O> {
        let (op, b) = &rest[0];
        let r = self.x(b)?;
        let rt = self.ty(b);
        let c = self.relation(op, l, lt, r.clone(), &rt)?;
        if rest.len() == 1 {
            return Ok(c);
        }
        self.choose(
            c,
            &Ty::Bool,
            |s| s.chain(r, &rt, &rest[1..]),
            |_| Ok(O::Bool(false)),
        )
    }
    fn compare(&mut self, l: O, lt: &Ty, op: &str, b: &E) -> Res<O> {
        if op.ends_with("in") {
            let neg = op == "not in";
            let v = if let K::Tup(xs) | K::List(xs) | K::Set(xs) = &b.k {
                let mut acc = O::Bool(false);
                for (i, x) in xs.iter().enumerate() {
                    let c = if bare(lt).1 || matches!(x.k, K::None) {
                        self.compare(l.clone(), lt, "==", x)?
                    } else {
                        let (y, yt) = self.raw(x)?;
                        if bare(&yt).1 {
                            self.relation("==", l.clone(), lt, y, &yt)?
                        } else {
                            self.emit(InstOp::Eq(l.clone(), y))
                        }
                    };
                    acc = if i == 0 {
                        c
                    } else {
                        self.emit(InstOp::Or(acc, c))
                    };
                }
                acc
            } else {
                let c = self.x(b)?;
                let t = self.ty(b);
                let want = match &t {
                    Ty::Map(k, ..) | Ty::Set(k) | Ty::List(k) => (**k).clone(),
                    _ => bare(lt).0.clone(),
                };
                if bare(lt).1 && !bare(&want).1 && t != Ty::Str {
                    // None is not among values that are never None.
                    let some = self.is_some(l.clone(), &ir(bare(lt).0));
                    self.choose(
                        some,
                        &Ty::Bool,
                        |s| {
                            let l = s.fit(l, lt, &want);
                            s.contains(l, &want, c, &t)
                        },
                        |_| Ok(O::Bool(false)),
                    )?
                } else {
                    let l = self.fit(l, lt, &want);
                    self.contains(l, &want, c, &t)?
                }
            };
            return Ok(if neg { self.emit(InstOp::Not(v)) } else { v });
        }
        if let (K::None, "==" | "!=") = (&b.k, op) {
            if !bare(lt).1 {
                return Ok(O::Bool(op == "!="));
            }
            let c = self.is_some(l, &ir(bare(lt).0));
            return Ok(if op == "==" {
                self.emit(InstOp::Not(c))
            } else {
                c
            });
        }
        let (r, rt) = self.raw(b)?;
        self.relation(op, l, lt, r, &rt)
    }
    fn contains(&mut self, x: O, xt: &Ty, c: O, t: &Ty) -> Res<O> {
        Ok(match t {
            Ty::Map(..) | Ty::Set(_) => {
                let r = self.lookup(c, t, x);
                self.is_some(r, &self.entry(t).1)
            }
            Ty::Str => {
                let (r, _) =
                    self.lib_call("_find", &[(c, Ty::Str), (x, Ty::Str), (O::I64(0), Ty::Int)])?;
                self.emit(InstOp::Ge(r, O::I64(0)))
            }
            Ty::Tup(ts) => {
                let xs = (0..ts.len())
                    .map(|j| self.emit(InstOp::Proj(j as u32, c.clone())))
                    .collect();
                let l = self.emit(InstOp::ListOf(ir(&ts[0]), xs));
                self.lib_call("_has", &[(l, list(ts[0].clone())), (x, xt.clone())])?
                    .0
            }
            _ => self.lib_call("_has", &[(c, t.clone()), (x, xt.clone())])?.0,
        })
    }
    fn int(&mut self, v: O, t: &Ty) -> O {
        match (t, &v) {
            (Ty::Bool, O::Bool(b)) => O::I64(i64::from(*b)),
            (Ty::Bool, _) => self.emit(InstOp::Sel(v, O::I64(1), O::I64(0))),
            _ => v,
        }
    }
    fn relation(&mut self, op: &str, a: O, ta: &Ty, b: O, tb: &Ty) -> Res<O> {
        if op.ends_with("in") {
            let v = self.contains(a, ta, b, tb)?;
            return Ok(if op == "not in" {
                self.emit(InstOp::Not(v))
            } else {
                v
            });
        }
        if bare(ta).1 || bare(tb).1 {
            if matches!(op, "==" | "!=") && !(bare(ta).1 && bare(tb).1 && ta != tb) {
                let want = opt(bare(ta).0.clone());
                let (a, b) = (self.fit(a, ta, &want), self.fit(b, tb, &want));
                return Ok(self.emit(if op == "==" {
                    InstOp::Eq(a, b)
                } else {
                    InstOp::Ne(a, b)
                }));
            }
            let (a, b) = (self.fit(a, ta, bare(ta).0), self.fit(b, tb, bare(tb).0));
            return self.relation(op, a, bare(ta).0, b, bare(tb).0);
        }
        if ordered(ta) || ordered(tb) {
            let ((a, ta), (b, tb)) = (self.plain(a, ta)?, self.plain(b, tb)?);
            return self.relation(op, a, &ta, b, &tb);
        }
        match (ta, tb) {
            (Ty::Tup(_), Ty::List(_)) => {
                let a = self.fit(a, ta, tb);
                return self.relation(op, a, tb, b, tb);
            }
            (Ty::List(_), Ty::Tup(_)) => {
                let b = self.fit(b, tb, ta);
                return self.relation(op, a, ta, b, ta);
            }
            _ => {}
        }
        let num = |t: &Ty| matches!(t, Ty::Int | Ty::Bool | Ty::V(_));
        if ta != tb && num(ta) && num(tb) || matches!(ta, Ty::Bool) && !matches!(op, "==" | "!=") {
            let (a, b) = (self.int(a, ta), self.int(b, tb));
            return self.relation(op, a, &Ty::Int, b, &Ty::Int);
        }
        Ok(match op {
            "==" => self.emit(InstOp::Eq(a, b)),
            "!=" => self.emit(InstOp::Ne(a, b)),
            _ if num(ta) => self.emit(match op {
                "<" => InstOp::Lt(a, b),
                "<=" => InstOp::Le(a, b),
                ">" => InstOp::Gt(a, b),
                _ => InstOp::Ge(a, b),
            }),
            _ if matches!(ta, Ty::Set(_)) => {
                let (x, y) = if op.starts_with('<') { (a, b) } else { (b, a) };
                let (r, _) = self.lib_call(
                    "_subset",
                    &[(x.clone(), ta.clone()), (y.clone(), ta.clone())],
                )?;
                if op.ends_with('=') {
                    return Ok(r);
                }
                let d = self.emit(InstOp::Ne(x, y));
                self.emit(InstOp::And(r, d))
            }
            _ => {
                let (x, y) = if matches!(op, "<" | ">=") {
                    (a, b)
                } else {
                    (b, a)
                };
                let (r, _) = self.lib_call("_lt", &[(x, ta.clone()), (y, ta.clone())])?;
                if op.ends_with('=') {
                    self.emit(InstOp::Not(r))
                } else {
                    r
                }
            }
        })
    }

    fn arith(&mut self, op: &str, a: O, ta: &Ty, b: O, tb: &Ty, positive: bool) -> Res<O> {
        match (ta, op) {
            (Ty::Str, "+") => return Ok(self.emit(InstOp::StrConcat(a, b))),
            (Ty::Bytes, "+") => return Ok(self.emit(InstOp::BytesConcat(a, b))),
            (Ty::Tup(p), "+") if matches!(tb, Ty::Tup(_)) => {
                let Ty::Tup(q) = tb else { unreachable!() };
                let mut xs: Vec<O> = (0..p.len())
                    .map(|i| self.emit(InstOp::Proj(i as u32, a.clone())))
                    .collect();
                xs.extend(
                    (0..q.len())
                        .map(|i| self.emit(InstOp::Proj(i as u32, b.clone())))
                        .collect::<Vec<_>>(),
                );
                return Ok(self.emit(InstOp::Tup(xs)));
            }
            (Ty::List(_), "+") | (Ty::Tup(_), "+") => {
                let side = |s: &mut Self, o: O, t: &Ty| match t {
                    Ty::Tup(ts) => {
                        let xs = (0..ts.len())
                            .map(|i| s.emit(InstOp::Proj(i as u32, o.clone())))
                            .collect();
                        (s.emit(InstOp::ListOf(ir(&ts[0]), xs)), list(ts[0].clone()))
                    }
                    t => (o, t.clone()),
                };
                let x = side(self, a, ta);
                let y = side(self, b, tb);
                return Ok(self.lib_call("_cat", &[x, y])?.0);
            }
            (Ty::Set(_), "|" | "&" | "-" | "^") => {
                let p = [(a.clone(), ta.clone()), (b.clone(), ta.clone())];
                return Ok(match op {
                    "|" => self.lib_call("_union", &p)?.0,
                    "&" => self.lib_call("_inter", &p)?.0,
                    "-" => self.lib_call("_minus", &p)?.0,
                    _ => {
                        let x = self.lib_call("_minus", &p)?.0;
                        let y = self
                            .lib_call("_minus", &[(b, ta.clone()), (a, ta.clone())])?
                            .0;
                        self.lib_call("_union", &[(x, ta.clone()), (y, ta.clone())])?
                            .0
                    }
                });
            }
            (Ty::Map(..), "|") => {
                return Ok(self
                    .lib_call("_merge", &[(a, ta.clone()), (b, ta.clone())])?
                    .0)
            }
            (Ty::Str, "*") => return Ok(self.lib_call("_srep", &[(a, Ty::Str), (b, Ty::Int)])?.0),
            (Ty::List(_), "*") => {
                return Ok(self.lib_call("_lrep", &[(a, ta.clone()), (b, Ty::Int)])?.0)
            }
            (_, "*") if matches!(tb, Ty::Str | Ty::List(_)) => {
                return self.arith(op, b, tb, a, ta, false)
            }
            (Ty::Bool, "&") if *tb == Ty::Bool => return Ok(self.emit(InstOp::And(a, b))),
            (Ty::Bool, "|") if *tb == Ty::Bool => return Ok(self.emit(InstOp::Or(a, b))),
            (Ty::Bool, "^") if *tb == Ty::Bool => return Ok(self.emit(InstOp::Ne(a, b))),
            _ => {}
        }
        let (a, b) = (self.int(a, ta), self.int(b, tb));
        Ok(match op {
            "+" => self.emit(InstOp::Add(a, b)),
            "-" => self.emit(InstOp::Sub(a, b)),
            "*" => self.emit(InstOp::Mul(a, b)),
            "&" => self.emit(InstOp::BitAnd(a, b)),
            "|" => self.emit(InstOp::BitOr(a, b)),
            "^" => self.emit(InstOp::BitXor(a, b)),
            "<<" => {
                // Python never loses bits, so a shift that would is an overflow.
                let (r, _) = self.lib_call("_shl", &[(a, Ty::Int), (b, Ty::Int)])?;
                r
            }
            ">>" => {
                let c = self.emit(InstOp::Gt(b.clone(), O::I64(63)));
                let b = self.emit(InstOp::Sel(c, O::I64(63), b));
                self.emit(InstOp::Shr(a, b))
            }
            "**" => {
                let c = self.emit(InstOp::Lt(b.clone(), O::I64(0)));
                self.fail_if(c, "E_NEGATIVE_POWER");
                self.lib_call("_pow", &[(a, Ty::Int), (b, Ty::Int)])?.0
            }
            _ => {
                if !positive {
                    let c = self.emit(InstOp::Eq(b.clone(), O::I64(0)));
                    self.fail_if(c, "E_DIV_ZERO");
                }
                let r = self.emit(InstOp::Mod(a.clone(), b.clone()));
                let off = if positive {
                    self.emit(InstOp::Lt(r.clone(), O::I64(0)))
                } else {
                    let x = self.emit(InstOp::BitXor(r.clone(), b.clone()));
                    let x = self.emit(InstOp::Lt(x, O::I64(0)));
                    let y = self.emit(InstOp::Ne(r.clone(), O::I64(0)));
                    self.emit(InstOp::And(x, y))
                };
                if op == "%" {
                    let s = self.emit(InstOp::WAdd(r.clone(), b));
                    self.emit(InstOp::Sel(off, s, r))
                } else {
                    let q = self.emit(InstOp::Div(a, b));
                    let s = self.emit(InstOp::WSub(q.clone(), O::I64(1)));
                    self.emit(InstOp::Sel(off, s, q))
                }
            }
        })
    }

    fn slice(&mut self, a: &E, ps: &[Option<E>]) -> Res<O> {
        let t = self.ty(a);
        let mut c = self.x(a)?;
        let t = if let Ty::Tup(ts) = &t {
            if let Some(b) = constant_bounds(ps) {
                let at = part(ts.len(), b);
                let xs: Vec<O> = at
                    .clone()
                    .map(|i| self.emit(InstOp::Proj(i as u32, c.clone())))
                    .collect();
                return Ok(self.emit(if at.len() > 1 {
                    InstOp::Tup(xs)
                } else {
                    InstOp::ListOf(at.clone().next().map_or(Type::I64, |i| ir(&ts[i])), xs)
                }));
            }
            let xs = (0..ts.len())
                .map(|i| self.emit(InstOp::Proj(i as u32, c.clone())))
                .collect();
            c = self.emit(InstOp::ListOf(ir(&ts[0]), xs));
            list(ts[0].clone())
        } else {
            t
        };
        let step = match &ps[2] {
            None => 1,
            Some(E { k: K::Int(n), .. }) if *n != 0 => *n,
            Some(_) => return err(a.line, "a slice step must be a constant"),
        };
        let n = match t {
            Ty::Str => self.text_len(c.clone())?,
            Ty::Bytes => self.emit(InstOp::BytesLen(c.clone())),
            _ => self.emit(InstOp::ListLen(c.clone())),
        };
        if step < 0 {
            if step == -1 && ps[0].is_none() && ps[1].is_none() {
                return Ok(self
                    .lib_call(if t == Ty::Str { "_srev" } else { "_lrev" }, &[(c, t)])?
                    .0);
            }
            return err(a.line, "a negative step only reverses, as in x[::-1]");
        }
        let bound = |s: &mut Self, p: &Option<E>, d: O| -> Res<O> {
            let Some(p) = p else { return Ok(d) };
            let v = s.x(p)?;
            if v == O::I64(0) {
                return Ok(v);
            }
            let m = n.clone();
            let v = s.at(v, |_| m);
            let c = s.emit(InstOp::Lt(v.clone(), O::I64(0)));
            let v = s.emit(InstOp::Sel(c, O::I64(0), v));
            let c = s.emit(InstOp::Gt(v.clone(), n.clone()));
            Ok(s.emit(InstOp::Sel(c, n.clone(), v)))
        };
        let lo = bound(self, &ps[0], O::I64(0))?;
        let hi = bound(self, &ps[1], n.clone())?;
        if t == Ty::Str && step == 1 || t == Ty::Bytes {
            let x = self.emit(InstOp::Lt(hi.clone(), lo.clone()));
            let hi = self.emit(InstOp::Sel(x, lo.clone(), hi));
            if t == Ty::Str {
                return self.part(c, lo, hi);
            }
            let r = self.emit(InstOp::BytesSlice(c, lo, hi));
            return Ok(self.some(r, &ir(&t), "E_INDEX"));
        }
        let f = if t == Ty::Str { "_sstep" } else { "_lslice" };
        Ok(self
            .lib_call(
                f,
                &[
                    (c, t),
                    (lo, Ty::Int),
                    (hi, Ty::Int),
                    (O::I64(step), Ty::Int),
                ],
            )?
            .0)
    }

    /// `str(e)`, where None reads "None".
    fn shown(&mut self, e: &E) -> Res<O> {
        let (o, t) = self.raw(e)?;
        if !bare(&t).1 {
            return self.text(o, &t, e.line);
        }
        let b = bare(&t).0.clone();
        let c = self.is_some(o.clone(), &ir(&b));
        self.choose(
            c,
            &Ty::Str,
            |s| {
                let o = s.fit(o, &t, &b);
                s.text(o, &b, e.line)
            },
            |s| Ok(s.emit(InstOp::ConstStr("None".into()))),
        )
    }
    fn text(&mut self, o: O, t: &Ty, line: u32) -> Res<O> {
        Ok(match t {
            Ty::Str => o,
            Ty::Int | Ty::V(_) => match o {
                O::I64(n) => self.emit(InstOp::ConstStr(n.to_string())),
                _ => self.lib_call("_itoa", &[(o, Ty::Int)])?.0,
            },
            Ty::Bool => {
                let (a, b) = (
                    self.emit(InstOp::ConstStr("True".into())),
                    self.emit(InstOp::ConstStr("False".into())),
                );
                self.emit(InstOp::Sel(o, a, b))
            }
            _ => return err(line, "only int, str and bool turn into text"),
        })
    }
    fn format(&mut self, o: O, t: &Ty, spec: &str, computed: Option<O>, line: u32) -> Res<O> {
        if spec.is_empty() || spec == "d" || spec == "s" {
            return Ok(o);
        }
        let bad = || {
            err(
                line,
                format!("format ':{spec}' is not available: use .ljust or .rjust"),
            )
        };
        let Some(Layout {
            fill,
            align,
            zero,
            width,
        }) = layout(spec)
        else {
            return bad();
        };
        let width = match (width, computed) {
            (Some(n), _) => O::I64(n),
            (None, Some(w)) => w,
            _ => return bad(),
        };
        if zero {
            return Ok(self
                .lib_call("_zfill", &[(o, Ty::Str), (width, Ty::Int)])?
                .0);
        }
        let k = match align {
            Some('>') => 0,
            Some('^') => 2,
            Some(_) => 1,
            None => i64::from(*t == Ty::Str),
        };
        let f = self.emit(InstOp::ConstStr(fill.to_string()));
        Ok(self
            .lib_call(
                "_pad",
                &[
                    (o, Ty::Str),
                    (width, Ty::Int),
                    (f, Ty::Str),
                    (O::I64(k), Ty::Int),
                ],
            )?
            .0)
    }

    fn builtin(&mut self, e: &E, n: &str, xs: &[E]) -> Res<O> {
        let line = e.line;
        match n {
            "$any" => return self.x(&xs[0]),
            // These accept None.
            "bool" => {
                let (o, t) = self.raw(&xs[0])?;
                return Ok(self.truth(o, &t));
            }
            "str" => return self.shown(&xs[0]),
            "$is" if bare(&self.full_ty(&xs[0])).1 => {
                let (o, t) = self.raw(&xs[0])?;
                if bare(&t).1 {
                    let c = self.is_some(o, &ir(bare(&t).0));
                    let K::Str(names) = &xs[1].k else {
                        unreachable!()
                    };
                    return Ok(if is_kind(bare(&t).0, names) {
                        c
                    } else {
                        O::Bool(false)
                    });
                }
            }
            "range" | "enumerate" | "zip" | "reversed" => return Ok(self.as_list(e)?.0),
            "list" => return Ok(self.as_list(&xs[0])?.0),
            _ => {}
        }
        let v = xs.iter().map(|x| self.x(x)).collect::<Res<Vec<_>>>()?;
        let ts: Vec<Ty> = xs.iter().map(|x| self.ty(x)).collect();
        let a = v.first().cloned().unwrap_or(O::Unit);
        Ok(match n {
            "len" => self.emit(match &ts[0] {
                Ty::Str => return self.text_len(a),
                Ty::Bytes => InstOp::BytesLen(a),
                Ty::List(_) => InstOp::ListLen(a),
                Ty::Tup(t) => return Ok(O::I64(t.len() as i64)),
                Ty::Map(..) => return Ok(self.count(a, &ts[0])),
                _ => InstOp::MapLen(a),
            }),
            "int" => match &ts[0] {
                Ty::Str => {
                    let (r, _) = self.lib_call("_atoi", &[(a, Ty::Str)])?;
                    let ok = self.emit(InstOp::Proj(0, r.clone()));
                    let bad = self.emit(InstOp::Not(ok));
                    self.fail_if(bad, "E_INT");
                    self.emit(InstOp::Proj(1, r))
                }
                t => self.int(a, t),
            },
            "ord" if self.lib.wide => self.lib_call("_word1", &[(a, Ty::Str)])?.0,
            "chr" if self.lib.wide => {
                for (lo, hi) in [(i64::MIN, -1), (0xD800, 0xDFFF), (0x11_0000, i64::MAX)] {
                    let x = self.emit(InstOp::Ge(a.clone(), O::I64(lo)));
                    let y = self.emit(InstOp::Le(a.clone(), O::I64(hi)));
                    let c = self.emit(InstOp::And(x, y));
                    self.fail_if(c, "E_CHR");
                }
                self.lib_call("_wchr", &[(a, Ty::Int)])?.0
            }
            "ord" => {
                let b = self.emit(InstOp::StrToBytes(a));
                let r = self.emit(InstOp::ByteAt(b, O::I64(0)));
                self.some(r, &Type::I64, "E_INDEX")
            }
            "chr" => {
                let t = self.emit(InstOp::ConstBytes((0..128).collect()));
                let j = self.emit(InstOp::Add(a.clone(), O::I64(1)));
                let r = self.emit(InstOp::BytesSlice(t, a, j));
                let b = self.some(r, &Type::Bytes, "E_CHR");
                let r = self.emit(InstOp::BytesToStr(b));
                self.some(r, &Type::Str, "E_CHR")
            }
            "abs" => {
                let c = self.emit(InstOp::Lt(a.clone(), O::I64(0)));
                self.choose(
                    c,
                    &Ty::Int,
                    |s| Ok(s.emit(InstOp::Neg(a.clone()))),
                    |_| Ok(a.clone()),
                )?
            }
            "min" | "max" => {
                let mut m = a;
                for x in &v[1..] {
                    let c = if n == "min" {
                        self.relation("<", x.clone(), &ts[0], m.clone(), &ts[0])?
                    } else {
                        self.relation("<", m.clone(), &ts[0], x.clone(), &ts[0])?
                    };
                    m = self.emit(InstOp::Sel(c, x.clone(), m));
                }
                m
            }
            "dict" => match &ts[0] {
                Ty::Map(..) => a,
                t => {
                    let want = self.ty(e);
                    self.lib_make("_todict", &[(a, t.clone())], &want)?
                }
            },
            "print" => {
                self.prints = true;
                let mut acc = self.emit(InstOp::ConstStr(String::new()));
                for (i, (x, t)) in v.into_iter().zip(&ts).enumerate() {
                    if i > 0 {
                        let sp = self.emit(InstOp::ConstStr(" ".into()));
                        acc = self.emit(InstOp::StrConcat(acc, sp));
                    }
                    let s = self.text(x, t, line)?;
                    acc = self.emit(InstOp::StrConcat(acc, s));
                }
                let nl = self.emit(InstOp::ConstStr("\n".into()));
                acc = self.emit(InstOp::StrConcat(acc, nl));
                self.emit(InstOp::Emit(acc));
                O::Unit
            }
            "$one" => {
                let Ty::Tup(t) = self.ty(e) else {
                    unreachable!()
                };
                let o = self.fit(a, &ts[0], &t[0]);
                self.emit(InstOp::Tup(vec![o]))
            }
            "$tuple" | "$copy" => a,
            "$caps" => self.emit(InstOp::Proj(1, a)),
            "$splice" => {
                let n = self.emit(InstOp::ListLen(a.clone()));
                let clamp = |s: &mut Self, v: O| {
                    let m = n.clone();
                    let v = s.at(v, |_| m);
                    let c = s.emit(InstOp::Lt(v.clone(), O::I64(0)));
                    let v = s.emit(InstOp::Sel(c, O::I64(0), v));
                    let c = s.emit(InstOp::Gt(v.clone(), n.clone()));
                    s.emit(InstOp::Sel(c, n.clone(), v))
                };
                let (lo, hi) = (clamp(self, v[1].clone()), clamp(self, v[2].clone()));
                self.lib_call(
                    "_splice",
                    &[
                        (a, ts[0].clone()),
                        (lo, Ty::Int),
                        (hi, Ty::Int),
                        (v[3].clone(), ts[0].clone()),
                    ],
                )?
                .0
            }
            "$rxone" | "$rxall" => {
                let f = if n == "$rxone" { "_rxone" } else { "_rxall" };
                let args: Vec<(O, Ty)> = v.into_iter().zip(ts).collect();
                self.lib_call(f, &args)?.0
            }
            "$grp" | "$groups" | "$edge" | "$last" => {
                let m = (a, Ty::Tup(vec![Ty::Str, list(Ty::Int)]));
                match n {
                    "$grp" => self.lib_call("_text", &[m, (v[1].clone(), Ty::Int)])?.0,
                    "$groups" => self.lib_call("_groups", &[m])?.0,
                    "$last" => self.lib_call("_last", &[m])?.0,
                    _ => {
                        self.lib_call(
                            "_edge",
                            &[m, (v[1].clone(), Ty::Int), (v[2].clone(), Ty::Bool)],
                        )?
                        .0
                    }
                }
            }
            "$lines" => self.lib_call("_lines", &[(a, Ty::Str)])?.0,
            "$csv" => self.lib_call("_csv", &[(a, ts[0].clone())])?.0,
            "$tdiv" => {
                let c = self.emit(InstOp::Eq(v[1].clone(), O::I64(0)));
                self.fail_if(c, "E_DIV_ZERO");
                self.emit(InstOp::Div(a, v[1].clone()))
            }
            "gcd" => {
                self.lib_call("_gcd", &[(a, Ty::Int), (v[1].clone(), Ty::Int)])?
                    .0
            }
            "isqrt" => self.lib_call("_isqrt", &[(a, Ty::Int)])?.0,
            "$atob" => {
                let (r, _) = self.lib_call("_atob", &[(a, Ty::Str), (v[1].clone(), Ty::Int)])?;
                let ok = self.emit(InstOp::Proj(0, r.clone()));
                let bad = self.emit(InstOp::Not(ok));
                self.fail_if(bad, "E_INT");
                self.emit(InstOp::Proj(1, r))
            }
            "$kind" => {
                let K::Str(names) = &xs[1].k else {
                    unreachable!()
                };
                let mut c = O::Bool(false);
                for n in names.split(' ') {
                    let n = self.emit(InstOp::ConstStr(n.into()));
                    let d = self.emit(InstOp::Eq(a.clone(), n));
                    c = if c == O::Bool(false) {
                        d
                    } else {
                        self.emit(InstOp::Or(c, d))
                    };
                }
                c
            }
            "$exc" | "$excs" => {
                self.lib_call(
                    if n == "$exc" { "_exc" } else { "_excs" },
                    &[
                        (a, Ty::Str),
                        (v[1].clone(), Ty::Bool),
                        (v[2].clone(), Ty::Str),
                        (v[3].clone(), Ty::Str),
                    ],
                )?
                .0
            }
            _ if super::sugar::plain(n).is_some() => {
                let (f, args, _) = super::sugar::plain(n).unwrap();
                let ty = |c: char| {
                    if c == 'i' {
                        Ty::Int
                    } else if c == 's' {
                        Ty::Str
                    } else {
                        Ty::Bool
                    }
                };
                let args: Vec<_> = v.iter().cloned().zip(args.chars().map(ty)).collect();
                self.lib_call(f, &args)?.0
            }
            "$base" => {
                self.lib_call("_base", &[(a, Ty::Int), (v[1].clone(), Ty::Int)])?
                    .0
            }
            "$bisect" => {
                self.lib_call(
                    "_bisect",
                    &[
                        (a, ts[0].clone()),
                        (v[1].clone(), ts[1].clone()),
                        (v[2].clone(), Ty::Bool),
                    ],
                )?
                .0
            }
            "$comb" => {
                self.lib_call("_comb", &[(a, ts[0].clone()), (v[1].clone(), Ty::Int)])?
                    .0
            }
            "$permk" => {
                self.lib_call("_permk", &[(a, ts[0].clone()), (v[1].clone(), Ty::Int)])?
                    .0
            }
            "$perm" => self.lib_call("_perm", &[(a, ts[0].clone())])?.0,
            "$merges" => self.lib_call("_merges", &[(a, ts[0].clone())])?.0,
            "$zipx" => {
                let Ty::List(row) = &ts[0] else {
                    unreachable!()
                };
                match bare(row).0 {
                    Ty::Tup(us) => {
                        let n = self.emit(InstOp::ListLen(a.clone()));
                        let mut cs = Vec::new();
                        for (i, u) in us.iter().enumerate() {
                            let l0 = self.emit(InstOp::ListNew(ir(u)));
                            let l = a.clone();
                            cs.push(self.fold(
                                n.clone(),
                                l0,
                                &Type::List(Box::new(ir(u))),
                                |s, j, acc| {
                                    let r = s.get(l, j, row);
                                    let p = s.emit(InstOp::Proj(i as u32, r));
                                    Ok(s.emit(InstOp::ListPush(acc, p)))
                                },
                            )?);
                        }
                        self.emit(InstOp::Tup(cs))
                    }
                    Ty::Str => {
                        let (l, t) = self.lib_call("_chars", &[(a, ts[0].clone())])?;
                        self.lib_call("_transpose", &[(l, t)])?.0
                    }
                    _ => self.lib_call("_transpose", &[(a, ts[0].clone())])?.0,
                }
            }
            "$is" => {
                let K::Str(names) = &xs[1].k else {
                    unreachable!()
                };
                O::Bool(is_kind(&ts[0], names))
            }
            "$ss" => self.part(a, v[1].clone(), v[2].clone())?,
            "$byte" if self.lib.wide => {
                self.lib_call("_wbyte", &[(a, Ty::Str), (v[1].clone(), Ty::Int)])?
                    .0
            }
            "$b1" => {
                let t = self.emit(InstOp::ConstBytes((0..=255).collect()));
                let j = self.emit(InstOp::Add(a.clone(), O::I64(1)));
                let r = self.emit(InstOp::BytesSlice(t, a, j));
                self.some(r, &Type::Bytes, "E_CHR")
            }
            "$bstr" => {
                let r = self.emit(InstOp::BytesToStr(a));
                self.some(r, &Type::Str, "E_CHR")
            }
            "$bss" => {
                let r = self.emit(InstOp::StrSlice(a, v[1].clone(), v[2].clone()));
                self.some(r, &Type::Str, "E_INDEX")
            }
            "$byte" => {
                let b = self.emit(InstOp::StrToBytes(a));
                let r = self.emit(InstOp::ByteAt(b, v[1].clone()));
                self.some(r, &Type::I64, "E_INDEX")
            }
            "$div" => self.emit(InstOp::Div(a, v[1].clone())),
            "$mod" => self.emit(InstOp::Mod(a, v[1].clone())),
            _ => return err(line, format!("unknown function '{n}'")),
        })
    }

    fn method(&mut self, e: &E, r: &E, m: &str, xs: &[E]) -> Res<O> {
        let line = e.line;
        let rt = self.ty(r);
        // Methods that change their receiver.
        let changes = matches!(
            m,
            "append"
                | "$push"
                | "appendleft"
                | "insert"
                | "extend"
                | "reverse"
                | "popleft"
                | "add"
                | "discard"
                | "remove"
                | "clear"
                | "update"
                | "$set"
                | "$fill"
                | "popitem"
                | "move_to_end"
        ) || m == "pop";
        if changes {
            let ts: Vec<Ty> = xs.iter().map(|x| self.ty(x)).collect();
            let v = xs
                .iter()
                .enumerate()
                .map(|(i, x)| {
                    if m == "extend" || (m == "update" && matches!(rt, Ty::Set(_))) {
                        return Ok(self.as_list(x)?.0);
                    }
                    match (&rt, m, i) {
                        (Ty::List(t), "append" | "$push" | "appendleft" | "remove", 0)
                        | (Ty::List(t), "insert", 1)
                        | (Ty::Set(t), _, 0) => self.to(x, t),
                        (Ty::Map(k, ..), "pop" | "move_to_end" | "$fill", 0) => self.to(x, k),
                        (Ty::Map(_, v, _), "pop", 1) => self.to(x, v),
                        _ => self.x(x),
                    }
                })
                .collect::<Res<Vec<_>>>()?;
            let out = std::cell::RefCell::new(O::Unit);
            let (cell, m) = (&out, m.to_owned());
            let et = self.ty(e);
            self.update(
                r,
                Box::new(move |s, old| {
                    let arg = |i: usize| v[i].clone();
                    Ok(match (&rt, m.as_str()) {
                        (_, "append") => s.emit(InstOp::ListPush(old, arg(0))),
                        (Ty::List(t), "$push") => {
                            s.lib_call("_push", &[(old, rt.clone()), (arg(0), (**t).clone())])?
                                .0
                        }
                        (Ty::List(t), "appendleft") => {
                            s.lib_call(
                                "_ins",
                                &[
                                    (old, rt.clone()),
                                    (O::I64(0), Ty::Int),
                                    (arg(0), (**t).clone()),
                                ],
                            )?
                            .0
                        }
                        (Ty::List(t), "insert") => {
                            let l = old.clone();
                            let j = s.at(arg(0), |s| s.emit(InstOp::ListLen(l)));
                            s.lib_call(
                                "_ins",
                                &[(old, rt.clone()), (j, Ty::Int), (arg(1), (**t).clone())],
                            )?
                            .0
                        }
                        (Ty::List(_), "extend") => {
                            s.lib_call("_cat", &[(old, rt.clone()), (arg(0), rt.clone())])?
                                .0
                        }
                        (Ty::List(_), "reverse") => s.lib_call("_lrev", &[(old, rt.clone())])?.0,
                        (Ty::List(t), "pop" | "popleft") => {
                            let i = if m == "popleft" {
                                O::I64(0)
                            } else {
                                v.first().cloned().unwrap_or(O::I64(-1))
                            };
                            let n = s.emit(InstOp::ListLen(old.clone()));
                            let j = s.at(i.clone(), |_| n.clone());
                            *cell.borrow_mut() = s.get(old.clone(), j.clone(), t);
                            if i == O::I64(-1) {
                                s.lib_call(
                                    "_lslice",
                                    &[
                                        (old, rt.clone()),
                                        (O::I64(0), Ty::Int),
                                        (j, Ty::Int),
                                        (O::I64(1), Ty::Int),
                                    ],
                                )?
                                .0
                            } else {
                                s.lib_call("_del", &[(old, rt.clone()), (j, Ty::Int)])?.0
                            }
                        }
                        (Ty::List(t), "remove") => {
                            let (i, _) = s.lib_call(
                                "_index",
                                &[(old.clone(), rt.clone()), (arg(0), (**t).clone())],
                            )?;
                            let c = s.emit(InstOp::Lt(i.clone(), O::I64(0)));
                            s.fail_if(c, "E_VALUE");
                            s.lib_call("_del", &[(old, rt.clone()), (i, Ty::Int)])?.0
                        }
                        (Ty::Set(_), "add") => s.emit(InstOp::MapPut(old, arg(0), O::Unit)),
                        (Ty::Set(_), "discard") => s.emit(InstOp::MapDel(old, arg(0))),
                        (Ty::Set(_), "remove") => {
                            let g = s.emit(InstOp::MapGet(old.clone(), arg(0)));
                            s.some(g, &Type::Unit, "E_KEY");
                            s.emit(InstOp::MapDel(old, arg(0)))
                        }
                        (Ty::Set(t), "pop") => {
                            let ks = s.emit(InstOp::MapKeys(old.clone()));
                            let k = s.get(ks, O::I64(0), t);
                            *cell.borrow_mut() = k.clone();
                            s.emit(InstOp::MapDel(old, k))
                        }
                        (Ty::Set(t), "update") => {
                            s.lib_call(
                                "_union",
                                &[(old, rt.clone()), (arg(0), list((**t).clone()))],
                            )?
                            .0
                        }
                        (Ty::Map(..), "update") => {
                            s.lib_call("_merge", &[(old, rt.clone()), (arg(0), rt.clone())])?
                                .0
                        }
                        (Ty::Map(_, t, _), "pop") => {
                            let got = if v.len() > 1 {
                                s.find_or(old.clone(), &rt, arg(0), t, |_| Ok(arg(1)))?
                            } else {
                                s.find(old.clone(), &rt, arg(0))
                            };
                            *cell.borrow_mut() = got;
                            s.drop_key(old, &rt, arg(0))?
                        }
                        (_, "clear") => s.zero(&rt),
                        (_, "$set") => arg(0),
                        (Ty::Map(_, t, _), "$fill") => {
                            let b = bare(t).0;
                            let x = s.find_or(old.clone(), &rt, arg(0), b, |s| Ok(s.zero(b)))?;
                            let x = s.fit(x, b, t);
                            s.store(old, &rt, arg(0), x)?
                        }
                        (Ty::Map(k, ..), "popitem") => {
                            let n = s.count(old.clone(), &rt);
                            let c = s.emit(InstOp::Eq(n.clone(), O::I64(0)));
                            s.fail_if(c, "E_KEY");
                            let ks = s.keys(old.clone(), &rt)?;
                            let last = s.emit(InstOp::Sub(n, O::I64(1)));
                            let i = s.emit(InstOp::Sel(arg(0), last, O::I64(0)));
                            let key = s.get(ks, i, k);
                            let x = s.find(old.clone(), &rt, key.clone());
                            *cell.borrow_mut() = s.emit(InstOp::Tup(vec![key.clone(), x]));
                            s.drop_key(old, &rt, key)?
                        }
                        (Ty::Map(..), "move_to_end") => {
                            let x = s.find(old.clone(), &rt, arg(0));
                            let m = s.drop_key(old, &rt, arg(0))?;
                            s.store(m, &rt, arg(0), x)?
                        }
                        _ => return err(line, format!("no method '.{m}()' here")),
                    })
                }),
            )?;
            let _ = (ts, et);
            return Ok(out.into_inner());
        }
        let o = self.x(r)?;
        if m == "join" {
            let (l, _) = self.as_list(&xs[0])?;
            return Ok(self
                .lib_call("_join", &[(o, Ty::Str), (l, list(Ty::Str))])?
                .0);
        }
        let ts: Vec<Ty> = xs.iter().map(|x| self.ty(x)).collect();
        if let Ty::Tup(opts) = ts.first().unwrap_or(&Ty::Unit) {
            if matches!(m, "startswith" | "endswith") {
                let t = self.x(&xs[0])?;
                let mut acc = O::Bool(false);
                for i in 0..opts.len() {
                    let p = self.emit(InstOp::Proj(i as u32, t.clone()));
                    let c = self.affix(o.clone(), p, m == "startswith", O::I64(0))?;
                    acc = self.emit(InstOp::Or(acc, c));
                }
                return Ok(acc);
            }
        }
        if matches!(
            m,
            "union" | "intersection" | "difference" | "issubset" | "issuperset" | "isdisjoint"
        ) {
            let Ty::Set(t) = &rt else { unreachable!() };
            let (b, bt) = if ts[0] == rt {
                (self.x(&xs[0])?, rt.clone())
            } else {
                (self.as_list(&xs[0])?.0, list((**t).clone()))
            };
            let p = [(o.clone(), rt.clone()), (b.clone(), bt.clone())];
            return Ok(match m {
                "union" => self.lib_call("_union", &p)?.0,
                "intersection" => self.lib_call("_inter", &p)?.0,
                "difference" => self.lib_call("_minus", &p)?.0,
                "issubset" => self.lib_call("_subset", &p)?.0,
                "issuperset" => self.lib_call("_subset", &[(b, bt), (o, rt)])?.0,
                _ => {
                    let x = self.lib_call("_inter", &p)?.0;
                    let n = self.emit(InstOp::MapLen(x));
                    self.emit(InstOp::Eq(n, O::I64(0)))
                }
            });
        }
        let v = xs
            .iter()
            .enumerate()
            .map(|(i, x)| match &rt {
                Ty::List(t) if i == 0 => self.to(x, t),
                _ => self.x(x),
            })
            .collect::<Res<Vec<_>>>()?;
        let s = |o: &O| (o.clone(), Ty::Str);
        let i = |o: O| (o, Ty::Int);
        Ok(match (&rt, m) {
            (_, "copy") => o,
            (Ty::Map(..), "items") => {
                let ks = self.keys(o.clone(), &rt)?;
                let it = It::Items(ks, o, rt.clone());
                self.gather(&it, e)?
            }
            (Ty::Map(..), "keys") => self.keys(o, &rt)?,
            (Ty::Map(..), "values") => {
                let ks = self.keys(o.clone(), &rt)?;
                let it = It::Values(ks, o, rt.clone());
                self.gather(&it, e)?
            }
            (Ty::List(t), "index" | "count") => {
                let f = if m == "index" { "_index" } else { "_tally" };
                let (r, _) = self.lib_call(f, &[(o, rt.clone()), (v[0].clone(), (**t).clone())])?;
                if m == "index" {
                    let c = self.emit(InstOp::Lt(r.clone(), O::I64(0)));
                    self.fail_if(c, "E_VALUE");
                }
                r
            }
            (Ty::List(t), "$indexfrom") => {
                let n = self.emit(InstOp::ListLen(o.clone()));
                let (l, lt) = self.lib_call(
                    "_lslice",
                    &[
                        (o, rt.clone()),
                        (v[1].clone(), Ty::Int),
                        (n, Ty::Int),
                        (O::I64(1), Ty::Int),
                    ],
                )?;
                let (r, _) = self.lib_call("_index", &[(l, lt), (v[0].clone(), (**t).clone())])?;
                let c = self.emit(InstOp::Lt(r.clone(), O::I64(0)));
                self.fail_if(c, "E_VALUE");
                self.emit(InstOp::Add(r, v[1].clone()))
            }
            (_, "$indexfrom") => {
                let (r, _) = self.lib_call("_find", &[s(&o), s(&v[0]), i(v[1].clone())])?;
                let c = self.emit(InstOp::Lt(r.clone(), O::I64(0)));
                self.fail_if(c, "E_VALUE");
                r
            }
            (_, "title") => self.lib_call("_title", &[s(&o)])?.0,
            (_, "capitalize") => self.lib_call("_capital", &[s(&o)])?.0,
            (_, "rpartition") => self.lib_call("_rpartition", &[s(&o), s(&v[0])])?.0,
            (_, "rsplit") if v.len() == 2 => {
                self.lib_call("_rsplit", &[s(&o), s(&v[0]), i(v[1].clone())])?
                    .0
            }
            (_, "$fields") => self.lib_call("_fields", &[s(&o), i(v[0].clone())])?.0,
            (_, "$rfields") => self.lib_call("_rfields", &[s(&o), i(v[0].clone())])?.0,
            (_, "split" | "rsplit") => {
                if v.is_empty() {
                    self.lib_call("_words", &[s(&o)])?.0
                } else {
                    let most = v.get(1).cloned().unwrap_or(O::I64(-1));
                    self.lib_call("_split", &[s(&o), s(&v[0]), i(most)])?.0
                }
            }
            (_, "splitlines") => self.lib_call("_lines", &[s(&o)])?.0,
            (_, "find" | "index") => {
                let from = v.get(1).cloned().unwrap_or(O::I64(0));
                let (r, _) = self.lib_call("_find", &[s(&o), s(&v[0]), i(from)])?;
                if m == "index" {
                    let c = self.emit(InstOp::Lt(r.clone(), O::I64(0)));
                    self.fail_if(c, "E_VALUE");
                }
                r
            }
            (_, "rfind") => self.lib_call("_rfind", &[s(&o), s(&v[0])])?.0,
            (_, "count") => self.lib_call("_count", &[s(&o), s(&v[0])])?.0,
            (_, "replace") => self.lib_call("_replace", &[s(&o), s(&v[0]), s(&v[1])])?.0,
            (_, "strip" | "lstrip" | "rstrip") => {
                let cs = v
                    .first()
                    .cloned()
                    .unwrap_or_else(|| self.emit(InstOp::ConstStr(" \t\n\r\u{b}\u{c}".into())));
                let k = ["strip", "lstrip", "rstrip"]
                    .iter()
                    .position(|x| *x == m)
                    .unwrap();
                self.lib_call("_strip", &[s(&o), s(&cs), i(O::I64(k as i64))])?
                    .0
            }
            (_, "startswith" | "endswith") => {
                let from = v.get(1).cloned().unwrap_or(O::I64(0));
                self.affix(o, v[0].clone(), m == "startswith", from)?
            }
            (_, "removeprefix" | "removesuffix") => {
                let start = m == "removeprefix";
                let c = self.affix(o.clone(), v[0].clone(), start, O::I64(0))?;
                let (n, k) = (
                    self.emit(InstOp::StrLen(o.clone())),
                    self.emit(InstOp::StrLen(v[0].clone())),
                );
                let rest = self.emit(InstOp::Sub(n.clone(), k.clone()));
                let r = self.emit(if start {
                    InstOp::StrSlice(o.clone(), k, n)
                } else {
                    InstOp::StrSlice(o.clone(), O::I64(0), rest)
                });
                let r = self.some_or(r, &Ty::Str, |_| Ok(o.clone()))?;
                self.emit(InstOp::Sel(c, r, o))
            }
            (
                _,
                "isdigit" | "isdecimal" | "isnumeric" | "isalpha" | "isalnum" | "isspace"
                | "isascii",
            ) => {
                let k = match m {
                    "isalpha" => 1,
                    "isalnum" => 2,
                    "isspace" => 3,
                    "isascii" => 4,
                    _ => 0,
                };
                self.lib_call("_is", &[s(&o), i(O::I64(k))])?.0
            }
            (_, "isupper" | "islower") => {
                self.lib_call("_cased", &[s(&o), (O::Bool(m == "isupper"), Ty::Bool)])?
                    .0
            }
            (_, "upper" | "lower") => {
                self.lib_call("_case", &[s(&o), (O::Bool(m == "upper"), Ty::Bool)])?
                    .0
            }
            (_, "ljust" | "rjust" | "center") => {
                let f = v
                    .get(1)
                    .cloned()
                    .unwrap_or_else(|| self.emit(InstOp::ConstStr(" ".into())));
                let k = ["rjust", "ljust", "^", "center"]
                    .iter()
                    .position(|x| *x == m)
                    .unwrap();
                self.lib_call(
                    "_pad",
                    &[s(&o), i(v[0].clone()), s(&f), i(O::I64(k as i64))],
                )?
                .0
            }
            (_, "zfill") => self.lib_call("_zfill", &[s(&o), i(v[0].clone())])?.0,
            (_, "partition") => self.lib_call("_partition", &[s(&o), s(&v[0])])?.0,
            (_, "encode") => self.emit(InstOp::StrToBytes(o)),
            _ => return err(line, format!("no method '.{m}()' here")),
        })
    }
    fn affix(&mut self, o: O, p: O, start: bool, from: O) -> Res<O> {
        let k = self.emit(InstOp::StrLen(p.clone()));
        let (lo, hi) = if start {
            let hi = self.emit(InstOp::Add(from.clone(), k));
            (from, hi)
        } else {
            let n = self.emit(InstOp::StrLen(o.clone()));
            (self.emit(InstOp::Sub(n.clone(), k)), n)
        };
        let r = self.emit(InstOp::StrSlice(o, lo, hi));
        let (none, some) = (self.block(vec![Type::Unit]), self.block(vec![Type::Str]));
        let to = |b: usize| BranchTarget {
            block: b as u32,
            args: vec![],
        };
        self.end(Terminator::Match {
            scrutinee: r,
            arms: vec![to(none), to(some)],
        });
        let out = self.block(vec![Type::Bool]);
        self.cur = none;
        self.jump(out, vec![O::Bool(false)]);
        let v = self.enter(some).pop().unwrap();
        let c = self.emit(InstOp::Eq(v, p));
        self.jump(out, vec![c]);
        Ok(self.enter(out).pop().unwrap())
    }
}

/// Total and side-effect free, so both sides of `and` may run.
fn cheap(e: &E) -> bool {
    match &e.k {
        K::Int(_) | K::Bool(_) | K::Name(_) | K::Str(_) => true,
        K::Un("not", a) => cheap(a),
        K::Cmp(a, r) => {
            cheap(a)
                && r.iter()
                    .all(|(op, b)| matches!(*op, "==" | "!=") && cheap(b))
        }
        K::And(a, b) | K::Or(a, b) => cheap(a) && cheap(b),
        _ => false,
    }
}
fn changes_env(e: &E, info: &[Info]) -> bool {
    let mut hit = false;
    visit_e(e, &mut |x| match &x.k {
        K::Do(..) => hit = true,
        K::User(f, _) => hit |= !info[*f].changes.is_empty(),
        K::Meth(r, m, ..) => {
            hit |= super::sugar::MUTATORS.contains(&m.as_str()) && root(r).is_some()
        }
        _ => {}
    });
    hit
}
