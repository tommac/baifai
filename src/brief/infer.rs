//! Whole-module type inference: unification plus constraints that wait for their operands.

use super::parse::{Ann, Fun, E, K, S, SK};
use super::sugar::Info;
use super::{err, Fail, Res};
use std::collections::{BTreeMap, HashMap, HashSet};

#[derive(Clone, Debug, PartialEq)]
pub enum Ty {
    V(usize),
    Int,
    Bool,
    Str,
    Bytes,
    Unit,
    Tup(Vec<Ty>),
    List(Box<Ty>),
    Set(Box<Ty>),
    /// The flag says whether insertion order can be observed.
    Map(Box<Ty>, Box<Ty>, usize),
    /// A slot that may hold None when its flag is set.
    Q(usize, Box<Ty>),
    /// A regular expression match: groups, starts, ends.
    Match,
}
use Ty::{Bool, Int, List, Map, Set, Str, Tup, Unit, Q};

/// Flags are numbered; these two are constants, the others are solved by reachability.
pub const NO: usize = 0;
pub const YES: usize = 1;

fn flag() -> usize {
    static NEXT: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(2);
    NEXT.fetch_add(1, std::sync::atomic::Ordering::Relaxed)
}
/// Every place a value can sit in carries its own None flag.
fn slot(t: Ty) -> Box<Ty> {
    Box::new(if matches!(t, Q(..)) {
        t
    } else {
        Q(flag(), Box::new(t))
    })
}
pub fn list(t: Ty) -> Ty {
    List(slot(t))
}
pub fn set(t: Ty) -> Ty {
    Set(slot(t))
}
pub fn map(k: Ty, v: Ty) -> Ty {
    Map(slot(k), slot(v), flag())
}
/// Where a variable lives: in its outermost function, or in the module for a global.
pub fn home(root: usize, n: &str) -> (usize, String) {
    (
        if n.starts_with('%') { usize::MAX } else { root },
        n.to_owned(),
    )
}
/// Slice bounds that are constants, without a step.
pub fn constant_bounds(ps: &[Option<E>]) -> Option<(Option<i64>, Option<i64>)> {
    let int = |p: &Option<E>| match p {
        None => Some(None),
        Some(E { k: K::Int(n), .. }) => Some(Some(*n)),
        _ => None,
    };
    if ps[2].is_some() {
        None
    } else {
        Some((int(&ps[0])?, int(&ps[1])?))
    }
}
/// The positions `t[a:b]` covers in a tuple of n.
pub fn part(n: usize, (a, b): (Option<i64>, Option<i64>)) -> std::ops::Range<usize> {
    let n = n as i64;
    let at = |v: i64| (if v < 0 { v + n } else { v }).clamp(0, n);
    let (a, b) = (at(a.unwrap_or(0)), at(b.unwrap_or(n)));
    a as usize..b.max(a) as usize
}
fn tup(ts: Vec<Ty>) -> Ty {
    Tup(ts.into_iter().map(|t| *slot(t)).collect())
}
pub fn opt(t: Ty) -> Ty {
    if matches!(t, Q(YES, _)) {
        t
    } else {
        Q(YES, Box::new(t))
    }
}
/// The type without its None flag, and whether it had one.
pub fn bare(t: &Ty) -> (&Ty, bool) {
    match t {
        Q(f, t) => (bare(t).0, *f == YES || bare(t).1),
        t => (t, false),
    }
}

#[derive(Clone, Debug)]
enum C {
    Arith(&'static str, Ty, Ty, Ty),
    IntLike(Ty),
    Index(Ty, Ty, Option<i64>, Ty),
    Slice(Ty, Option<(Option<i64>, Option<i64>)>, Ty),
    Iter(Ty, Ty, bool),
    Lit(Vec<Ty>, Ty),
    Unpack(Ty, Vec<Ty>, Option<usize>),
    In(Ty, Ty),
    Sized(Ty),
    Logic(Ty, Ty, Ty, bool),
    Meth(Ty, String, Vec<Ty>, Ty),
    ToDict(Ty, Ty),
    /// zip(*rows)
    Columns(Ty, Ty),
    /// Two sides of a comparison.
    Same(Ty, Ty),
}

pub struct Infer<'a> {
    funs: &'a [Fun],
    info: &'a [Info],
    sub: Vec<Option<Ty>>,
    pub ety: HashMap<usize, Ty>,
    pub vars: BTreeMap<(usize, String), Ty>,
    pub rets: Vec<Ty>,
    wait: Vec<(C, u32)>,
    cur: usize,
    /// Flag implications, and the flags known to be set.
    edges: Vec<(usize, usize)>,
    seeds: Vec<usize>,
    truth: HashSet<usize>,
    pub library: bool,
    /// Dict variables that create missing entries.
    pub defaults: BTreeMap<String, bool>,
    any: bool,
}

impl<'a> Infer<'a> {
    pub fn new(funs: &'a [Fun], info: &'a [Info]) -> Self {
        let mut s = Self {
            funs,
            info,
            sub: Vec::new(),
            ety: HashMap::new(),
            vars: BTreeMap::new(),
            rets: Vec::new(),
            wait: Vec::new(),
            cur: 0,
            edges: Vec::new(),
            seeds: vec![YES],
            truth: HashSet::new(),
            library: false,
            defaults: BTreeMap::new(),
            any: false,
        };
        s.rets = funs
            .iter()
            .map(|f| f.ret.as_ref().map_or(Ty::V(0), |a| *slot(s.ann(a))))
            .collect();
        for (i, f) in funs.iter().enumerate() {
            if f.ret.is_none() {
                s.rets[i] = if has_value(&f.body) {
                    *slot(s.fresh())
                } else {
                    Unit
                };
            }
            // Running off the end gives None.
            if has_value(&f.body) && !leaves(&f.body) {
                match s.flags(&s.rets[i]).first() {
                    Some(q) => s.seeds.push(*q),
                    None => s.rets[i] = Q(YES, Box::new(s.rets[i].clone())),
                }
            }
        }
        s
    }
    fn fresh(&mut self) -> Ty {
        self.sub.push(None);
        Ty::V(self.sub.len() - 1)
    }
    fn ann(&mut self, a: &Ann) -> Ty {
        match a {
            Ann::Int => Int,
            Ann::Bool => Bool,
            Ann::Str => Str,
            Ann::Bytes => Ty::Bytes,
            Ann::Unit => Unit,
            Ann::Any => self.fresh(),
            Ann::List(t) => list(self.ann(t)),
            Ann::Set(t) => set(self.ann(t)),
            Ann::Map(k, v) => map(self.ann(k), self.ann(v)),
            Ann::Tup(ts) if ts.is_empty() => Unit,
            Ann::Tup(ts) => tup(ts.iter().map(|t| self.ann(t)).collect()),
        }
    }
    fn head(&self, t: &Ty) -> Ty {
        let mut t = t.clone();
        loop {
            match t {
                Ty::V(v) => match &self.sub[v] {
                    Some(u) => t = u.clone(),
                    None => return t,
                },
                Q(_, u) => t = *u,
                t => return t,
            }
        }
    }
    /// The flags on the way to the head of a type.
    fn flags(&self, t: &Ty) -> Vec<usize> {
        let (mut t, mut out) = (t, Vec::new());
        loop {
            match t {
                Ty::V(v) => match &self.sub[*v] {
                    Some(u) => t = u,
                    None => return out,
                },
                Q(f, u) => {
                    out.push(*f);
                    t = u;
                }
                _ => return out,
            }
        }
    }
    fn on(&self, f: usize) -> bool {
        self.truth.contains(&f)
    }
    /// Known types carry constant flags; reuse them as they are.
    fn settle(&mut self) {
        let mut next: HashMap<usize, Vec<usize>> = HashMap::new();
        for (a, b) in &self.edges {
            next.entry(*a).or_default().push(*b);
        }
        let mut todo = self.seeds.clone();
        while let Some(f) = todo.pop() {
            if f != NO && self.truth.insert(f) {
                todo.extend(next.get(&f).into_iter().flatten());
            }
        }
    }
    pub fn full(&self, t: &Ty) -> Ty {
        let u = match self.head(t) {
            Tup(ts) => Tup(ts.iter().map(|t| self.full(t)).collect()),
            List(t) => List(Box::new(self.full(&t))),
            Set(t) => Set(Box::new(self.full(&t))),
            Map(k, v, f) => Map(
                Box::new(self.full(&k)),
                Box::new(self.full(&v)),
                usize::from(self.on(f)),
            ),
            // Nothing constrains it: any type works, so take the smallest.
            Ty::V(_) => Int,
            t => t,
        };
        if self.flags(t).iter().any(|f| self.on(*f)) {
            opt(u)
        } else {
            u
        }
    }
    fn show(&self, t: &Ty) -> String {
        match self.head(t) {
            Ty::V(_) => "?".into(),
            Int => "int".into(),
            Bool => "bool".into(),
            Str => "str".into(),
            Ty::Bytes => "bytes".into(),
            Unit => "nothing".into(),
            Tup(ts) => format!(
                "({})",
                ts.iter()
                    .map(|t| self.show(t))
                    .collect::<Vec<_>>()
                    .join(",")
            ),
            List(t) => format!("[{}]", self.show(&t)),
            Set(t) => format!("{{{}}}", self.show(&t)),
            Map(k, v, _) => format!("{{{}:{}}}", self.show(&k), self.show(&v)),
            Ty::Match => "match".into(),
            Q(..) => unreachable!(),
        }
    }
    fn occurs(&self, v: usize, t: &Ty) -> bool {
        match self.head(t) {
            Ty::V(w) => v == w,
            Tup(ts) => ts.iter().any(|t| self.occurs(v, t)),
            List(t) | Set(t) => self.occurs(v, &t),
            Map(k, w, _) => self.occurs(v, &k) || self.occurs(v, &w),
            _ => false,
        }
    }
    fn unify(&mut self, a: &Ty, b: &Ty, line: u32) -> Res<()> {
        let (x, y) = (self.head(a), self.head(b));
        let (f, g) = (self.flags(a), self.flags(b));
        for (p, q) in f.iter().flat_map(|p| g.iter().map(move |q| (*p, *q))) {
            self.edges.push((p, q));
            self.edges.push((q, p));
        }
        match (&x, &y) {
            (Ty::V(v), Ty::V(w)) if v == w => Ok(()),
            (Ty::V(v), t) | (t, Ty::V(v)) => {
                if self.occurs(*v, t) {
                    return err(
                        line,
                        "a value cannot contain its own type: use lists and indices for trees",
                    );
                }
                // An open type without a flag of its own takes over the other side's.
                let (mine, other) = if matches!(x, Ty::V(_)) {
                    (&f, b)
                } else {
                    (&g, a)
                };
                self.sub[*v] = Some(if mine.is_empty() {
                    other.clone()
                } else {
                    t.clone()
                });
                Ok(())
            }
            (List(p), List(q)) | (Set(p), Set(q)) => self.unify(p, q, line),
            (Map(k, v, f), Map(l, w, g)) => {
                self.edges.push((*f, *g));
                self.edges.push((*g, *f));
                self.unify(k, l, line)?;
                self.unify(v, w, line)
            }
            (Tup(p), Tup(q)) if p.len() == q.len() => {
                for (p, q) in p.iter().zip(q) {
                    self.unify(p, q, line)?;
                }
                Ok(())
            }
            _ if x == y => Ok(()),
            _ => err(
                line,
                format!("type {} does not match {}", self.show(&x), self.show(&y)),
            ),
        }
    }
    /// Stores a value in a slot: None may flow in, but does not flow back.
    fn flow(&mut self, from: &Ty, to: &Ty, line: u32) -> Res<()> {
        if let (Ty::V(v), true) = (self.head(from), self.flags(from).is_empty()) {
            // Still open: it may yet turn out to be None at times.
            self.sub[v] = Some(*slot(self.fresh()));
        }
        let (f, g) = (self.flags(from), self.flags(to));
        if let Some(q) = g.first() {
            self.edges.extend(f.iter().map(|p| (*p, *q)));
        }
        let (x, y) = (self.head(from), self.head(to));
        // A tuple of like parts can fill a list.
        if let (Tup(ts), List(t)) = (&x, &y) {
            return ts.iter().try_for_each(|u| self.flow(u, t, line));
        }
        self.unify(&x, &y, line)
    }

    /// Infers every function together. Tests supply concrete argument types.
    pub fn all(&mut self) -> Res<()> {
        if self.info.iter().any(|i| i.captures.contains("%$k")) {
            self.vars.insert((usize::MAX, "%$k".into()), Str);
            self.vars.insert((usize::MAX, "%$i".into()), Bool);
        }
        for i in 0..self.funs.len() {
            self.fun(i, &[])?;
        }
        self.solve()?;
        self.settle();
        Ok(())
    }
    /// Infers one library function for known argument types.
    pub fn one(&mut self, i: usize, args: &[Ty], ret: Option<&Ty>) -> Res<()> {
        self.library = true;
        self.fun(i, args)?;
        // Then the library functions it calls, each at one type per copy.
        let (mut seen, mut next) = (std::collections::BTreeSet::from([i]), vec![i]);
        while let Some(j) = next.pop() {
            let mut calls = Vec::new();
            super::sugar::visit(&self.funs[j].body, &mut |e| {
                if let K::User(f, _) = e.k {
                    calls.push(f)
                }
            });
            for f in calls {
                if seen.insert(f) {
                    self.fun(f, &[])?;
                    next.push(f);
                }
            }
        }
        if let Some(t) = ret {
            let r = self.rets[i].clone();
            self.unify(&r, t, 0)?;
        }
        self.solve()?;
        self.settle();
        Ok(())
    }
    fn fun(&mut self, i: usize, args: &[Ty]) -> Res<()> {
        self.cur = i;
        let (funs, line) = (self.funs, self.funs[i].line);
        for (j, (n, a, d)) in funs[i].params.iter().enumerate() {
            let v = self.var(n);
            if let Some(a) = a {
                let t = self.ann(a);
                self.unify(&v, &t, line)?;
            }
            if let Some(t) = args.get(j) {
                self.unify(&v, t, line)?;
            }
            if let Some(d) = d {
                let t = self.x(d)?;
                self.flow(&t, &v, line)?;
            }
        }
        self.block(&funs[i].body)?;
        if funs[i].test {
            if let Some(S { k: SK::Expr(e), .. }) = funs[i].body.last() {
                let t = self.ety[&e.id].clone();
                if self.head(&t) != Unit {
                    self.unify(&t, &Bool, line)?;
                }
            }
        }
        Ok(())
    }
    pub fn var(&mut self, n: &str) -> Ty {
        let key = home(self.info[self.cur].root, n);
        if let Some(t) = self.vars.get(&key) {
            return t.clone();
        }
        let t = *slot(self.fresh());
        self.vars.insert(key, t.clone());
        t
    }

    fn block(&mut self, ss: &[S]) -> Res<()> {
        ss.iter().try_for_each(|s| self.stmt(s))
    }
    fn stmt(&mut self, s: &S) -> Res<()> {
        let line = s.line;
        match &s.k {
            SK::Assert(e) => self.cond(e)?,
            SK::Expr(e) | SK::Del(e) => {
                self.x(e)?;
            }
            SK::Assign(ts, v) => {
                let t = self.x(v)?;
                for a in ts {
                    self.assign(a, &t, line)?;
                }
            }
            SK::Note(e, a) => {
                let (t, a) = (self.x(e)?, self.ann(a));
                self.unify(&t, &a, line)?;
            }
            SK::Aug(t, op, v) => {
                let a = self.x(t)?;
                let b = self.x(v)?;
                self.later(C::Arith(op, a.clone(), b, a), line)?;
            }
            SK::For(t, i, a, b) => {
                let (it, e) = (self.x(i)?, self.fresh());
                self.later(
                    C::Iter(
                        it,
                        e.clone(),
                        !matches!(&i.k, K::Call(n, ..) if n == "$any"),
                    ),
                    line,
                )?;
                self.assign(t, &e, line)?;
                self.block(a)?;
                self.block(b)?;
            }
            SK::While(c, a, b) | SK::If(c, a, b) => {
                self.cond(c)?;
                self.block(a)?;
                self.block(b)?;
            }
            SK::Try(a, b, c) => {
                self.block(a)?;
                self.block(b)?;
                self.block(c)?;
            }
            SK::Ret(Some(e)) => {
                let t = self.x(e)?;
                let r = self.rets[self.cur].clone();
                self.flow(&t, &r, line)?;
            }
            _ => {}
        }
        Ok(())
    }
    fn assign(&mut self, a: &E, t: &Ty, line: u32) -> Res<()> {
        match &a.k {
            K::Tup(xs) | K::List(xs) => {
                let mut ts = Vec::new();
                let mut star = None;
                for (i, x) in xs.iter().enumerate() {
                    let v = self.fresh();
                    if let K::Star(x) = &x.k {
                        star = Some(i);
                        let l = list(v.clone());
                        self.assign(x, &l, line)?;
                    } else {
                        self.assign(x, &v, line)?;
                    }
                    ts.push(v);
                }
                self.later(C::Unpack(t.clone(), ts, star), line)
            }
            K::Name(_) | K::Idx(..) => {
                let v = self.x(a)?;
                self.flow(t, &v, line)
            }
            K::Slice(..) => err(line, "cannot assign to a slice: build a new list"),
            _ => err(line, "cannot assign to this"),
        }
    }

    fn later(&mut self, c: C, line: u32) -> Res<()> {
        if !self.step(&c, false, line)? {
            self.wait.push((c, line));
        }
        Ok(())
    }

    /// A condition uses only the truth of its parts, so their types stay independent.
    fn cond(&mut self, e: &E) -> Res<()> {
        if let K::And(a, b) | K::Or(a, b) = &e.k {
            self.cond(a)?;
            self.cond(b)?;
            self.ety.insert(e.id, Bool);
            return Ok(());
        }
        self.x(e).map(|_| ())
    }
    fn x(&mut self, e: &E) -> Res<Ty> {
        let t = self.x0(e)?;
        self.ety.insert(e.id, t.clone());
        Ok(t)
    }
    fn x0(&mut self, e: &E) -> Res<Ty> {
        let line = e.line;
        Ok(match &e.k {
            K::Int(_) => Int,
            K::Str(_) => Str,
            K::Bytes(_) => Ty::Bytes,
            K::Bool(_) => Bool,
            K::Unit => Unit,
            K::None => opt(self.fresh()),
            K::Name(n) => self.var(n),
            K::FStr(ps) => {
                for (v, _) in ps.iter().filter_map(|p| p.1.as_ref()) {
                    self.x(v)?;
                }
                Str
            }
            K::Tup(xs) => {
                let mut ts = Vec::new();
                for x in xs {
                    let (t, s) = (self.x(x)?, *slot(self.fresh()));
                    self.flow(&t, &s, line)?;
                    ts.push(s);
                }
                Tup(ts)
            }
            K::List(xs) => {
                let ts = xs.iter().map(|x| self.x(x)).collect::<Res<Vec<_>>>()?;
                match ts.len() {
                    0 => list(self.fresh()),
                    1 => {
                        let s = *slot(self.fresh());
                        self.flow(&ts[0], &s, line)?;
                        list(s)
                    }
                    _ => {
                        let r = self.fresh();
                        self.later(C::Lit(ts, r.clone()), line)?;
                        r
                    }
                }
            }
            K::Set(xs) => {
                let t = *slot(self.fresh());
                for x in xs {
                    let u = self.x(x)?;
                    self.flow(&u, &t, line)?;
                }
                set(t)
            }
            K::Dict(kv) => {
                let (k, v) = (*slot(self.fresh()), *slot(self.fresh()));
                for (a, b) in kv {
                    let t = self.x(a)?;
                    self.flow(&t, &k, line)?;
                    let t = self.x(b)?;
                    self.flow(&t, &v, line)?;
                }
                map(k, v)
            }
            K::Bin(op, a, b) => {
                let (a, b, r) = (self.x(a)?, self.x(b)?, self.fresh());
                self.later(C::Arith(op, a, b, r.clone()), line)?;
                r
            }
            K::Un("not", a) => {
                self.cond(a)?;
                Bool
            }
            K::Un(_, a) => {
                let t = self.x(a)?;
                self.later(C::IntLike(t), line)?;
                Int
            }
            K::Cmp(a, rest) => {
                let mut l = self.x(a)?;
                for (op, b) in rest {
                    if op.starts_with("is") {
                        return err(line, "'is' needs types at run time");
                    }
                    let r = self.x(b)?;
                    if op.ends_with("in") {
                        self.later(C::In(l.clone(), r.clone()), line)?;
                    } else if !matches!((self.head(&l), self.head(&r)), (Int, Bool) | (Bool, Int)) {
                        self.later(C::Same(l.clone(), r.clone()), line)?;
                    }
                    l = r;
                }
                Bool
            }
            K::And(a, b) | K::Or(a, b) => {
                let and = matches!(e.k, K::And(..));
                let (a, b, r) = (self.x(a)?, self.x(b)?, self.fresh());
                self.later(C::Logic(a, b, r.clone(), and), line)?;
                r
            }
            K::If(c, a, b) => {
                self.cond(c)?;
                self.either(a, b, line)?
            }
            K::Catch(a, b) => self.either(a, b, line)?,
            K::Do(ss, v) => {
                self.block(ss)?;
                self.x(v)?
            }
            K::Idx(a, i) => {
                let (c, t, r) = (self.x(a)?, self.x(i)?, self.fresh());
                let n = if let K::Int(n) = i.k { Some(n) } else { None };
                self.later(C::Index(c, t, n, r.clone()), line)?;
                r
            }
            K::Slice(a, ps) => {
                let t = self.x(a)?;
                for p in ps.iter().flatten() {
                    let i = self.x(p)?;
                    self.unify(&i, &Int, line)?;
                }
                let r = self.fresh();
                self.later(C::Slice(t, constant_bounds(ps), r.clone()), line)?;
                r
            }
            K::User(f, xs) => {
                let funs = self.funs;
                let key = |s: &Self, n: &String| home(s.info[*f].root, n);
                for (x, p) in xs.iter().zip(&funs[*f].params) {
                    let t = self.x(x)?;
                    let k = key(self, &p.0);
                    let v = match self.vars.get(&k) {
                        Some(v) => v.clone(),
                        None => {
                            let v = *slot(self.fresh());
                            self.vars.insert(k, v.clone());
                            v
                        }
                    };
                    self.flow(&t, &v, line).map_err(|e| Fail {
                        line,
                        msg: format!(
                            "argument '{}' of {}: {}",
                            p.0.split('\'').next().unwrap(),
                            funs[*f].name,
                            e.msg
                        ),
                    })?;
                }
                self.rets[*f].clone()
            }
            K::Call(n, xs, _) => {
                self.any = n == "$any"
                    && matches!(&xs[0].k, K::Meth(_, m, ..) if matches!(m.as_str(), "items" | "keys" | "values"));
                self.call(line, n, xs)?
            }
            K::Meth(r, m, xs, _) => {
                let r = self.x(r)?;
                let ts = xs.iter().map(|x| self.x(x)).collect::<Res<Vec<_>>>()?;
                self.meth(line, r, m, ts)?
            }
            K::Star(_) => return err(line, "'*' is not allowed here"),
            K::Lambda(..) | K::Comp(..) => unreachable!("rewritten earlier"),
        })
    }

    /// Two ways to one value.
    fn either(&mut self, a: &E, b: &E, line: u32) -> Res<Ty> {
        let (a, b) = (self.x(a)?, self.x(b)?);
        let r = *slot(self.fresh());
        self.flow(&a, &r, line)?;
        self.flow(&b, &r, line)?;
        Ok(r)
    }

    fn call(&mut self, line: u32, n: &str, xs: &[E]) -> Res<Ty> {
        let ts = xs.iter().map(|x| self.x(x)).collect::<Res<Vec<_>>>()?;
        let want = |a: usize, b: usize| {
            if ts.len() < a || ts.len() > b {
                return err(line, format!("{n}() got {} arguments", ts.len()));
            }
            Ok(())
        };
        Ok(match n {
            "len" => {
                want(1, 1)?;
                self.later(C::Sized(ts[0].clone()), line)?;
                Int
            }
            "int" | "ord" | "abs" => {
                want(1, 1)?;
                if n == "abs" {
                    self.unify(&ts[0], &Int, line)?;
                } else if n == "ord" {
                    self.unify(&ts[0], &Str, line)?;
                }
                Int
            }
            "str" | "chr" => {
                want(1, 1)?;
                if n == "chr" {
                    self.unify(&ts[0], &Int, line)?;
                }
                Str
            }
            "bool" => Bool,
            "range" => {
                want(1, 3)?;
                for t in &ts {
                    self.unify(t, &Int, line)?;
                }
                list(Int)
            }
            "enumerate" => {
                want(1, 2)?;
                let e = self.fresh();
                self.later(C::Iter(ts[0].clone(), e.clone(), true), line)?;
                list(tup(vec![Int, e]))
            }
            "zip" => {
                let mut es = Vec::new();
                for t in &ts {
                    let e = self.fresh();
                    self.later(C::Iter(t.clone(), e.clone(), true), line)?;
                    es.push(e);
                }
                list(tup(es))
            }
            "reversed" | "list" => {
                want(1, 1)?;
                let e = self.fresh();
                self.later(C::Iter(ts[0].clone(), e.clone(), true), line)?;
                list(e)
            }
            "dict" => {
                want(1, 1)?;
                let r = map(self.fresh(), self.fresh());
                self.later(C::ToDict(ts[0].clone(), r.clone()), line)?;
                r
            }
            "min" | "max" => {
                for t in &ts[1..] {
                    self.unify(&ts[0], t, line)?;
                }
                ts[0].clone()
            }
            "$one" => tup(ts),
            // A 1-tuple left over is a list, as everywhere else.
            "$tuple" => ts[0].clone(),
            "$splice" => {
                self.unify(&ts[0], &ts[3], line)?;
                self.unify(&ts[1], &Int, line)?;
                self.unify(&ts[2], &Int, line)?;
                self.head(&ts[0])
            }
            "$rxone" => {
                self.unify(&ts[2], &Str, line)?;
                self.unify(&ts[3], &Int, line)?;
                opt(Ty::Match)
            }
            "$rxall" => {
                self.unify(&ts[2], &Str, line)?;
                list(Ty::Match)
            }
            "$grp" | "$groups" | "$edge" | "$last" => {
                self.unify(&ts[0], &Ty::Match, line)?;
                match n {
                    "$grp" => Str,
                    "$groups" => list(opt(Str)),
                    "$last" => opt(Int),
                    _ => Int,
                }
            }
            "$lines" => {
                self.unify(&ts[0], &Str, line)?;
                list(Str)
            }
            "$csv" => {
                self.unify(&ts[0], &list(Str), line)?;
                list(list(Str))
            }
            "$tdiv" | "gcd" | "isqrt" => {
                want(1, 2)?;
                for t in &ts {
                    self.unify(t, &Int, line)?;
                }
                Int
            }
            "$atob" => {
                self.unify(&ts[0], &Str, line)?;
                self.unify(&ts[1], &Int, line)?;
                Int
            }
            "$kind" | "$exc" | "$excs" => {
                for (t, want) in ts.iter().zip(if n != "$kind" {
                    [Str, Bool, Str, Str]
                } else {
                    [Str, Str, Str, Str]
                }) {
                    self.unify(t, &want, line)?;
                }
                if n == "$kind" {
                    Bool
                } else {
                    Str
                }
            }
            _ if super::sugar::plain(n).is_some() => {
                let (_, args, ret) = super::sugar::plain(n).unwrap();
                let ty = |c: char| {
                    if c == 'i' {
                        Int
                    } else if c == 's' {
                        Str
                    } else {
                        Bool
                    }
                };
                for (t, c) in ts.iter().zip(args.chars()) {
                    self.unify(t, &ty(c), line)?;
                }
                ty(ret)
            }
            "$base" => {
                self.unify(&ts[0], &Int, line)?;
                Str
            }
            "$bisect" => {
                self.unify(&ts[0], &list(ts[1].clone()), line)?;
                Int
            }
            "$comb" | "$perm" | "$permk" => list(ts[0].clone()),
            "$merges" => {
                let (l, e) = (self.fresh(), *slot(self.fresh()));
                self.later(C::Iter(ts[0].clone(), l.clone(), true), line)?;
                self.later(C::Iter(l, e.clone(), true), line)?;
                list(e)
            }
            "$zipx" => {
                let r = self.fresh();
                self.later(C::Columns(ts[0].clone(), r.clone()), line)?;
                r
            }
            "$is" => Bool,
            "$caps" => {
                self.unify(&ts[0], &Ty::Match, line)?;
                list(Int)
            }
            // A deep copy: values do not share.
            "$copy" => ts[0].clone(),
            "$width" => {
                self.unify(&ts[1], &Int, line)?;
                ts[0].clone()
            }
            "sqrt" => return err(line, "no floats: use isqrt() for whole square roots"),
            "print" => Unit,
            "$any" => ts[0].clone(),
            "$ss" | "$bss" | "$bstr" => Str,
            "$b1" => Ty::Bytes,
            "$byte" | "$div" | "$mod" => Int,
            "isinstance" | "type" => {
                return err(
                    line,
                    format!("{n}() is not needed: every value has one static type"),
                )
            }
            "float" | "round" => return err(line, "no floats: scale to 64-bit integers"),
            _ => return err(line, format!("unknown function '{n}'")),
        })
    }

    fn meth(&mut self, line: u32, r: Ty, m: &str, ts: Vec<Ty>) -> Res<Ty> {
        let v = *slot(self.fresh());
        let l = list(v.clone());
        let argc = |lo: usize, hi: usize| {
            if ts.len() < lo || ts.len() > hi {
                return err(line, format!(".{m}() got {} arguments", ts.len()));
            }
            Ok(())
        };
        let str_args = |s: &mut Self, ts: &[Ty]| ts.iter().try_for_each(|t| s.unify(t, &Str, line));
        match m {
            "$fields" | "$rfields" => {
                self.unify(&r, &Str, line)?;
                self.unify(&ts[0], &Int, line)?;
                Ok(list(Str))
            }
            "split" | "strip" | "lstrip" | "rstrip" | "startswith" | "endswith" | "isdigit"
            | "isdecimal" | "isnumeric" | "isalpha" | "isalnum" | "isspace" | "isupper"
            | "islower" | "isascii" | "upper" | "lower" | "replace" | "join" | "ljust"
            | "rjust" | "center" | "zfill" | "splitlines" | "find" | "rfind" | "partition"
            | "rpartition" | "rsplit" | "title" | "removeprefix" | "removesuffix"
            | "isidentifier" | "encode" | "capitalize" => {
                self.unify(&r, &Str, line)?;
                match m {
                    "split" | "rsplit" => {
                        argc(0, 2)?;
                        str_args(self, &ts[..ts.len().min(1)])?;
                        return Ok(list(Str));
                    }
                    "splitlines" => return Ok(list(Str)),
                    "strip" | "lstrip" | "rstrip" | "upper" | "lower" | "capitalize" | "title" => {
                        argc(0, 1)?;
                        str_args(self, &ts)?;
                    }
                    "replace" => {
                        argc(2, 2)?;
                        str_args(self, &ts)?;
                    }
                    "removeprefix" | "removesuffix" => {
                        argc(1, 1)?;
                        str_args(self, &ts)?;
                    }
                    "partition" | "rpartition" => {
                        argc(1, 1)?;
                        str_args(self, &ts)?;
                        return Ok(tup(vec![Str, Str, Str]));
                    }
                    "join" => {
                        argc(1, 1)?;
                        self.later(C::Iter(ts[0].clone(), Str, true), line)?;
                    }
                    "ljust" | "rjust" | "center" | "zfill" => {
                        argc(1, 2)?;
                        self.unify(&ts[0], &Int, line)?;
                    }
                    "find" | "rfind" => {
                        argc(1, 2)?;
                        str_args(self, &ts[..1])?;
                        return Ok(Int);
                    }
                    "startswith" | "endswith" => {
                        argc(1, 2)?;
                        return Ok(Bool);
                    }
                    "encode" => return Ok(Ty::Bytes),
                    _ => {
                        argc(0, 0)?;
                        return Ok(Bool);
                    }
                }
                Ok(Str)
            }
            "append" | "$push" | "appendleft" => {
                argc(1, 1)?;
                self.unify(&r, &l, line)?;
                self.flow(&ts[0], &v, line)?;
                Ok(Unit)
            }
            "insert" => {
                argc(2, 2)?;
                self.unify(&r, &l, line)?;
                self.unify(&ts[0], &Int, line)?;
                self.flow(&ts[1], &v, line)?;
                Ok(Unit)
            }
            "extend" => {
                argc(1, 1)?;
                self.unify(&r, &l, line)?;
                self.later(C::Iter(ts[0].clone(), v, true), line)?;
                Ok(Unit)
            }
            "reverse" => {
                self.unify(&r, &l, line)?;
                Ok(Unit)
            }
            "popleft" => {
                self.unify(&r, &l, line)?;
                Ok(v)
            }
            "add" | "discard" => {
                argc(1, 1)?;
                self.unify(&r, &set(v.clone()), line)?;
                self.unify(&v, &ts[0], line)?;
                Ok(Unit)
            }
            "union" | "intersection" | "difference" | "issubset" | "issuperset" | "isdisjoint" => {
                argc(1, 1)?;
                self.unify(&r, &set(v.clone()), line)?;
                self.later(C::Iter(ts[0].clone(), v, true), line)?;
                Ok(if m.starts_with("is") { Bool } else { r })
            }
            "get" | "items" | "keys" | "values" => {
                let k = self.fresh();
                let of = map(k.clone(), v.clone());
                self.unify(&r, &of, line)?;
                let Map(k, _, f) = of else { unreachable!() };
                let k = *k;
                if m != "get" && !self.library && !std::mem::take(&mut self.any) {
                    self.seeds.push(f);
                }
                match m {
                    "get" => {
                        argc(1, 2)?;
                        self.unify(&k, &ts[0], line)?;
                        let r = *slot(self.fresh());
                        self.flow(&v, &r, line)?;
                        match ts.get(1) {
                            Some(d) => self.flow(d, &r, line)?,
                            None => self.seeds.extend(self.flags(&r).first()),
                        }
                        Ok(r)
                    }
                    "items" => Ok(list(tup(vec![k, v]))),
                    "keys" => Ok(list(k)),
                    _ => Ok(l),
                }
            }
            "$set" => {
                self.unify(&r, &ts[0], line)?;
                Ok(Unit)
            }
            "pop" | "remove" | "index" | "count" | "copy" | "update" | "clear" | "popitem"
            | "move_to_end" | "$fill" | "$indexfrom" => {
                let out = match m {
                    "index" | "count" | "$indexfrom" => Int,
                    "remove" | "update" | "clear" | "move_to_end" | "$fill" => Unit,
                    "copy" => r.clone(),
                    _ => self.fresh(),
                };
                self.later(C::Meth(r, m.to_owned(), ts, out.clone()), line)?;
                Ok(out)
            }
            _ => err(line, format!("no method '.{m}()'")),
        }
    }

    fn solve(&mut self) -> Res<()> {
        loop {
            let mut moved = false;
            for (c, line) in std::mem::take(&mut self.wait) {
                if self.step(&c, false, line)? {
                    moved = true;
                } else {
                    self.wait.push((c, line));
                }
            }
            if moved {
                continue;
            }
            if self.wait.is_empty() {
                return Ok(());
            }
            // Nothing is certain any more: take the most telling guess, then propagate again.
            let i = (0..self.wait.len())
                .min_by_key(|i| self.rank(&self.wait[*i].0))
                .unwrap();
            let (c, line) = self.wait.remove(i);
            if !self.step(&c, true, line)? {
                return err(line, "cannot infer a type here: add a test or annotate a parameter, as in f(xs:[(str,int)])");
            }
        }
    }
    fn rank(&self, c: &C) -> usize {
        let known = |t: &Ty| !matches!(self.head(t), Ty::V(_));
        match c {
            C::IntLike(_) | C::Same(..) => 0,
            C::Arith(_, a, b, _) if known(a) || known(b) => 1,
            C::Index(_, i, None, _) if known(i) => 2,
            C::Unpack(..) => 3,
            C::Lit(..) => 4,
            C::Iter(..) => 5,
            C::Meth(..) => 6,
            C::Arith(..) => 7,
            C::Slice(..) => 8,
            C::Index(..) => 9,
            C::In(..) => 10,
            C::Logic(..) => 8,
            C::ToDict(..) | C::Sized(_) | C::Columns(..) => 11,
        }
    }

    /// Applies a constraint if its operands decide it; `guess` settles an open one.
    fn step(&mut self, c: &C, guess: bool, line: u32) -> Res<bool> {
        match c {
            C::IntLike(t) => match self.head(t) {
                Int | Bool => Ok(true),
                Ty::V(_) if !guess => Ok(false),
                _ => self.unify(t, &Int, line).map(|()| true),
            },
            C::Arith(op, a, b, r) => self.arith(op, a, b, r, guess, line),
            C::Index(c, i, n, r) => {
                match self.head(c) {
                    List(t) => {
                        self.unify(i, &Int, line)?;
                        self.unify(r, &t, line)?;
                    }
                    Map(k, v, _) => {
                        self.unify(i, &k, line)?;
                        self.unify(r, &v, line)?;
                    }
                    Str => {
                        self.unify(i, &Int, line)?;
                        self.unify(r, &Str, line)?;
                    }
                    Ty::Bytes => {
                        self.unify(i, &Int, line)?;
                        self.unify(r, &Int, line)?;
                    }
                    Ty::Match => {
                        self.unify(i, &Int, line)?;
                        self.unify(r, &opt(Str), line)?;
                    }
                    Tup(ts) => {
                        if let Some(n) = n {
                            let j = if *n < 0 { n + ts.len() as i64 } else { *n };
                            let Some(t) = usize::try_from(j).ok().and_then(|j| ts.get(j)) else {
                                return err(
                                    line,
                                    format!("index {n} is outside a tuple of {}", ts.len()),
                                );
                            };
                            self.unify(r, t, line)?;
                        } else {
                            self.unify(i, &Int, line)?;
                            for t in &ts {
                                self.unify(r, t, line)?;
                            }
                        }
                    }
                    Ty::V(_) if guess => {
                        let t = match self.head(i) {
                            Int | Ty::V(_) => list(r.clone()),
                            _ => map(i.clone(), r.clone()),
                        };
                        self.unify(c, &t, line)?;
                        self.unify(i, &if let List(_) = t { Int } else { i.clone() }, line)?;
                    }
                    Ty::V(_) => return Ok(false),
                    t => return err(line, format!("cannot index {}", self.show(&t))),
                }
                Ok(true)
            }
            C::Slice(a, at, r) => match self.head(a) {
                Ty::V(_) if !guess => Ok(false),
                Ty::V(_) => {
                    let l = list(self.fresh());
                    self.unify(a, &l, line)?;
                    self.unify(r, &l, line).map(|()| true)
                }
                t @ (List(_) | Str | Ty::Bytes) => self.unify(r, &t, line).map(|()| true),
                Tup(ts) if at.is_some_and(|b| part(ts.len(), b).len() > 1) => {
                    let ts = ts[part(ts.len(), at.unwrap())].to_vec();
                    self.unify(r, &Tup(ts), line).map(|()| true)
                }
                Tup(ts) => {
                    let e = self.fresh();
                    for t in at.map_or(&ts[..], |b| &ts[part(ts.len(), b)]) {
                        self.unify(&e, t, line)?;
                    }
                    self.unify(r, &list(e), line).map(|()| true)
                }
                t => err(line, format!("cannot slice {}", self.show(&t))),
            },
            C::Iter(c, e, seen) => {
                match self.head(c) {
                    Map(t, _, f) => {
                        if *seen && !self.library {
                            self.seeds.push(f);
                        }
                        self.unify(e, &t, line)?;
                    }
                    List(t) | Set(t) => self.unify(e, &t, line)?,
                    Str => self.unify(e, &Str, line)?,
                    Ty::Bytes => self.unify(e, &Int, line)?,
                    Tup(ts) => {
                        for t in &ts {
                            self.unify(e, t, line)?;
                        }
                    }
                    Ty::V(_) if guess => {
                        let l = list(e.clone());
                        self.unify(c, &l, line)?;
                    }
                    Ty::V(_) => return Ok(false),
                    t => return err(line, format!("cannot loop over {}", self.show(&t))),
                }
                Ok(true)
            }
            C::Lit(ts, r) => {
                let heads: Vec<Ty> = ts.iter().map(|t| self.head(t)).collect();
                let mixed = heads.iter().enumerate().any(|(i, a)| {
                    heads[..i].iter().any(|b| {
                        !matches!(a, Ty::V(_))
                            && !matches!(b, Ty::V(_))
                            && std::mem::discriminant(a) != std::mem::discriminant(b)
                    })
                });
                let h = self.head(r);
                match h {
                    _ if mixed || matches!(h, Tup(_)) => {
                        let mut us = Vec::new();
                        for t in ts {
                            let s = *slot(self.fresh());
                            self.flow(t, &s, line)?;
                            us.push(s);
                        }
                        self.unify(r, &Tup(us), line)?;
                    }
                    List(t) => {
                        for u in ts {
                            self.flow(u, &t, line)?;
                        }
                    }
                    _ if guess => {
                        let s = *slot(self.fresh());
                        for u in ts {
                            self.flow(u, &s, line)?;
                        }
                        self.unify(r, &list(s), line)?;
                    }
                    _ => return Ok(false),
                }
                Ok(true)
            }
            C::Unpack(t, ts, star) => {
                match self.head(t) {
                    Tup(us) if star.is_none() => {
                        if us.len() != ts.len() {
                            return err(
                                line,
                                format!(
                                    "cannot unpack {} values into {} names",
                                    us.len(),
                                    ts.len()
                                ),
                            );
                        }
                        for (a, b) in ts.iter().zip(&us) {
                            self.unify(a, b, line)?;
                        }
                    }
                    List(e) => {
                        for a in ts {
                            self.unify(a, &e, line)?;
                        }
                    }
                    Tup(us) => {
                        let s = star.unwrap();
                        if us.len() + 1 < ts.len() {
                            return err(line, "not enough values to unpack");
                        }
                        let after = ts.len() - s - 1;
                        for (i, u) in us.iter().enumerate() {
                            let j = if i < s {
                                i
                            } else if i >= us.len() - after {
                                i + ts.len() - us.len()
                            } else {
                                s
                            };
                            self.unify(&ts[j], u, line)?;
                        }
                    }
                    Str => {
                        for a in ts {
                            self.unify(a, &Str, line)?;
                        }
                    }
                    Ty::V(_) if guess && star.is_none() => self.unify(t, &tup(ts.clone()), line)?,
                    Ty::V(_) if guess => {
                        for u in &ts[1..] {
                            self.unify(&ts[0], u, line)?;
                        }
                        self.unify(t, &list(ts[0].clone()), line)?;
                    }
                    Ty::V(_) => return Ok(false),
                    u => return err(line, format!("cannot unpack {}", self.show(&u))),
                }
                Ok(true)
            }
            C::In(x, c) => {
                match self.head(c) {
                    List(t) | Set(t) | Map(t, ..) => {
                        let x = self.head(x);
                        self.unify(&x, &t, line)?;
                    }
                    Str => self.unify(x, &Str, line)?,
                    Tup(ts) => {
                        for t in &ts {
                            self.unify(x, t, line)?;
                        }
                    }
                    Ty::V(_) if guess => self.unify(c, &list(x.clone()), line)?,
                    Ty::V(_) => return Ok(false),
                    t => {
                        return err(
                            line,
                            format!("'in' needs a container, found {}", self.show(&t)),
                        )
                    }
                }
                Ok(true)
            }
            C::Logic(a, b, r, and) => {
                let (x, y) = (self.head(a), self.head(b));
                let open = matches!(x, Ty::V(_)) || matches!(y, Ty::V(_));
                if open && x != Bool && y != Bool && !guess {
                    return Ok(false);
                }
                if !open && std::mem::discriminant(&x) == std::mem::discriminant(&y)
                    || matches!(y, Ty::V(_)) && !self.flags(b).is_empty() && x != Bool
                {
                    self.unify(&x, &y, line)?;
                    let s = *slot(x);
                    // `a or b` is None only when b is; `a and b` when either is.
                    self.flow(b, &s, line)?;
                    if *and {
                        self.flow(a, &s, line)?;
                    }
                    return self.unify(r, &s, line).map(|()| true);
                }
                self.unify(r, &Bool, line).map(|()| true)
            }
            C::Sized(t) => match self.head(t) {
                Ty::V(_) if !guess => Ok(false),
                Ty::V(_) => {
                    let l = list(self.fresh());
                    self.unify(t, &l, line).map(|()| true)
                }
                Int | Bool | Unit => err(line, format!("len() of {}", self.show(t))),
                _ => Ok(true),
            },
            C::ToDict(a, r) => {
                match self.head(a) {
                    m @ Map(..) => self.unify(r, &m, line)?,
                    List(t) => {
                        let Map(k, v, _) = r else { unreachable!() };
                        self.unify(&t, &tup(vec![(**k).clone(), (**v).clone()]), line)?;
                    }
                    Ty::V(_) if guess => self.unify(a, r, line)?,
                    Ty::V(_) => return Ok(false),
                    t => return err(line, format!("dict() of {}", self.show(&t))),
                }
                Ok(true)
            }
            C::Same(a, b) => {
                let (x, y) = (self.head(a), self.head(b));
                match (&x, &y) {
                    (List(t), Tup(ts)) | (Tup(ts), List(t)) => {
                        for u in ts {
                            self.unify(u, t, line)?;
                        }
                    }
                    (Ty::V(_), Tup(_)) | (Tup(_), Ty::V(_)) if !guess => return Ok(false),
                    _ => self.unify(&x, &y, line)?,
                }
                Ok(true)
            }
            C::Columns(a, r) => {
                let List(row) = self.head(a) else {
                    return Ok(false);
                };
                match self.head(&row) {
                    Tup(ts) => {
                        let cs = ts.iter().map(|t| list(t.clone())).collect();
                        self.unify(r, &tup(cs), line)?;
                    }
                    l @ List(_) => self.unify(r, &list(l), line)?,
                    Str => self.unify(r, &list(list(Str)), line)?,
                    Ty::V(_) if guess => {
                        let l = list(self.fresh());
                        self.unify(&row, &l, line)?;
                        self.unify(r, &list(l), line)?;
                    }
                    Ty::V(_) => return Ok(false),
                    t => return err(line, format!("cannot zip rows of {}", self.show(&t))),
                }
                Ok(true)
            }
            C::Meth(r, m, ts, out) => {
                let h = self.head(r);
                match (h, m.as_str()) {
                    (Ty::V(_), _) if !guess => return Ok(false),
                    (Ty::V(_), _) => {
                        let v = self.fresh();
                        self.unify(r, &list(v), line)?;
                        return self.step(c, false, line);
                    }
                    (_, "copy" | "clear") => {}
                    (Map(k, v, f), "popitem") => {
                        self.seeds.push(f);
                        self.unify(out, &tup(vec![*k, *v]), line)?;
                    }
                    (Map(k, ..), "$fill") => self.unify(&ts[0], &k, line)?,
                    (Map(k, _, f), "move_to_end") => {
                        self.seeds.push(f);
                        self.unify(&ts[0], &k, line)?;
                    }
                    (List(t), "$indexfrom") => {
                        self.unify(&ts[0], &t, line)?;
                        self.unify(&ts[1], &Int, line)?;
                    }
                    (Str, "$indexfrom") => {
                        self.unify(&ts[0], &Str, line)?;
                        self.unify(&ts[1], &Int, line)?;
                    }
                    (List(t), "pop") => {
                        if let Some(i) = ts.first() {
                            self.unify(i, &Int, line)?;
                        }
                        self.unify(out, &t, line)?;
                    }
                    (List(t), "remove" | "index" | "count") => {
                        if let Some(x) = ts.first() {
                            self.unify(x, &t, line)?;
                        }
                    }
                    (Set(t), "remove") => self.unify(&ts[0], &t, line)?,
                    (Set(t), "pop") => self.unify(out, &t, line)?,
                    (Set(t), "update") => {
                        return self
                            .later(C::Iter(ts[0].clone(), *t, false), line)
                            .map(|()| true)
                    }
                    (Map(k, v, _), "pop") if !ts.is_empty() => {
                        self.unify(&ts[0], &k, line)?;
                        self.unify(out, &v, line)?;
                        if let Some(d) = ts.get(1) {
                            self.unify(d, &v, line)?;
                        }
                    }
                    (m @ Map(..), "update") => self.unify(&ts[0], &m, line)?,
                    (Str, "index" | "count") => self.unify(&ts[0], &Str, line)?,
                    (t, m) => {
                        return err(line, format!("{} has no method '.{m}()'", self.show(&t)))
                    }
                }
                Ok(true)
            }
        }
    }

    fn arith(&mut self, op: &str, a: &Ty, b: &Ty, r: &Ty, guess: bool, line: u32) -> Res<bool> {
        let (x, y) = (self.head(a), self.head(b));
        let num = |t: &Ty| matches!(t, Int | Bool);
        match (&x, &y) {
            (Bool, Bool) if matches!(op, "&" | "|" | "^") => {
                return self.unify(r, &Bool, line).map(|()| true)
            }
            _ if num(&x) && num(&y) => return self.unify(r, &Int, line).map(|()| true),
            (List(p), Tup(ts)) | (Tup(ts), List(p)) if op == "+" => {
                for t in ts {
                    self.unify(p, t, line)?;
                }
                return self.unify(r, &List(p.clone()), line).map(|()| true);
            }
            (Tup(p), Tup(q)) if op == "+" => {
                let t = tup(p.iter().chain(q).cloned().collect());
                return self.unify(r, &t, line).map(|()| true);
            }
            (Str | List(_) | Ty::Bytes, _) | (_, Str | List(_) | Ty::Bytes) if op == "+" => {
                self.unify(a, b, line)?;
                return self.unify(r, a, line).map(|()| true);
            }
            (Str | List(_), _) if op == "*" => {
                self.unify(b, &Int, line)?;
                return self.unify(r, a, line).map(|()| true);
            }
            (_, Str | List(_)) if op == "*" => {
                self.unify(a, &Int, line)?;
                return self.unify(r, b, line).map(|()| true);
            }
            (Str, _) if op == "%" => return err(line, "no '%' formatting: use an f-string"),
            (Set(_), _) | (_, Set(_)) if matches!(op, "&" | "|" | "^" | "-") => {
                self.unify(a, b, line)?;
                return self.unify(r, a, line).map(|()| true);
            }
            (Map(..), _) | (_, Map(..)) if op == "|" => {
                self.unify(a, b, line)?;
                return self.unify(r, a, line).map(|()| true);
            }
            (Ty::V(_), Ty::V(_)) => {
                let h = self.head(r);
                if op == "+" && matches!(h, Str | List(_)) {
                    self.unify(a, r, line)?;
                    return self.unify(b, r, line).map(|()| true);
                }
                let settled = num(&h) && op != "*" || matches!(op, "//" | "**" | "<<" | ">>");
                if !guess && !settled {
                    return Ok(false);
                }
            }
            (Ty::V(_), t) | (t, Ty::V(_)) if num(t) => {
                if op == "*" && !guess {
                    return Ok(false);
                }
            }
            _ => {
                return err(
                    line,
                    format!("cannot compute {} {op} {}", self.show(&x), self.show(&y)),
                )
            }
        }
        self.unify(r, &Int, line)?;
        self.later(C::IntLike(a.clone()), line)?;
        self.later(C::IntLike(b.clone()), line)?;
        Ok(true)
    }
}

/// Does every way through these statements leave the function?
fn leaves(ss: &[S]) -> bool {
    fn breaks(ss: &[S]) -> bool {
        ss.iter().any(|s| match &s.k {
            SK::Break => true,
            SK::If(_, a, b) => breaks(a) || breaks(b),
            SK::Try(a, b, c) => breaks(a) || breaks(b) || breaks(c),
            SK::For(_, _, _, b) | SK::While(_, _, b) => breaks(b),
            _ => false,
        })
    }
    ss.iter().any(|s| match &s.k {
        SK::Ret(_) | SK::Raise(_) => true,
        SK::If(c, a, b) => match c.k {
            K::Bool(k) => leaves(if k { a } else { b }),
            _ => leaves(a) && leaves(b),
        },
        SK::Try(a, h, e) => leaves(h) && (leaves(a) || leaves(e)),
        SK::While(c, a, b) => {
            !breaks(a)
                && (matches!(c.k, K::Bool(true)) || matches!(c.k, K::Int(n) if n != 0) || leaves(b))
        }
        SK::For(_, _, a, b) => !breaks(a) && leaves(b),
        _ => false,
    })
}
pub fn has_value(ss: &[S]) -> bool {
    ss.iter().any(|s| match &s.k {
        SK::Ret(Some(_)) => true,
        SK::For(_, _, a, b) | SK::While(_, a, b) | SK::If(_, a, b) => has_value(a) || has_value(b),
        SK::Try(a, b, c) => has_value(a) || has_value(b) || has_value(c),
        _ => false,
    })
}
