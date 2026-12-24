//! Live-range splitting: `n = int(n)` gives the second `n` a type of its own.
//!
//! Every assignment is a definition. Definitions that reach a common use belong together; the
//! remaining groups are separate variables that happen to share a name.

use super::parse::{Fun, E, K, S, SK};
use super::sugar::{visit, walk_stmts_mut, Names};
use std::collections::{BTreeMap, BTreeSet};

type Env = BTreeMap<String, BTreeSet<usize>>;

#[derive(Default)]
struct Webs<'a> {
    parent: Vec<usize>,
    /// Definition (or a use's representative) by expression id.
    of: BTreeMap<usize, usize>,
    fixed: Names,
    env: Env,
    dead: bool,
    loops: Vec<(Vec<Env>, Vec<Env>)>,
    tries: Vec<Env>,
    noted: BTreeMap<String, Vec<usize>>,
    skip: Option<&'a Names>,
}

fn merge(a: &mut Env, b: &Env) -> bool {
    let mut grew = false;
    for (n, ds) in b {
        let e = a.entry(n.clone()).or_default();
        let before = e.len();
        e.extend(ds);
        grew |= e.len() > before;
    }
    grew
}

impl Webs<'_> {
    fn find(&mut self, mut a: usize) -> usize {
        while self.parent[a] != a {
            self.parent[a] = self.parent[self.parent[a]];
            a = self.parent[a];
        }
        a
    }
    fn union(&mut self, a: usize, b: usize) {
        let (a, b) = (self.find(a), self.find(b));
        self.parent[a.max(b)] = a.min(b);
    }
    fn fresh(&mut self) -> usize {
        self.parent.push(self.parent.len());
        self.parent.len() - 1
    }
    fn split(&self, n: &str) -> bool {
        !n.starts_with(['$', '%']) && !self.skip.is_some_and(|s| s.contains(n))
    }
    fn define(&mut self, id: usize, n: &str) {
        if !self.split(n) {
            return;
        }
        let d = if let Some(d) = self.of.get(&id) {
            *d
        } else {
            let d = self.fresh();
            self.of.insert(id, d);
            d
        };
        for i in self.noted.remove(n).unwrap_or_default() {
            self.of.insert(i, d);
        }
        self.env.insert(n.to_owned(), BTreeSet::from([d]));
        for t in &mut self.tries {
            t.entry(n.to_owned()).or_default().insert(d);
        }
    }
    fn read(&mut self, id: usize, n: &str) {
        if !self.split(n) {
            return;
        }
        if !self.env.contains_key(n) {
            let d = self.of.get(&id).copied().unwrap_or_else(|| self.fresh());
            self.env.insert(n.to_owned(), BTreeSet::from([d]));
        }
        let ds: Vec<usize> = self.env[n].iter().copied().collect();
        for d in &ds[1..] {
            self.union(ds[0], *d);
        }
        if let Some(old) = self.of.insert(id, ds[0]) {
            self.union(old, ds[0]);
        }
    }

    fn x(&mut self, e: &E) {
        match &e.k {
            K::Name(n) => self.read(e.id, n),
            K::Int(_) | K::Str(_) | K::Bytes(_) | K::Bool(_) | K::Unit | K::None => {}
            K::FStr(ps) => ps
                .iter()
                .filter_map(|p| p.1.as_ref())
                .for_each(|p| self.x(&p.0)),
            K::Tup(xs) | K::List(xs) | K::Set(xs) | K::User(_, xs) => {
                xs.iter().for_each(|x| self.x(x))
            }
            K::Call(_, xs, ks) => xs
                .iter()
                .chain(ks.iter().map(|k| &k.1))
                .for_each(|x| self.x(x)),
            K::Meth(r, _, xs, ks) => {
                self.x(r);
                xs.iter()
                    .chain(ks.iter().map(|k| &k.1))
                    .for_each(|x| self.x(x));
            }
            K::Dict(kv) => kv.iter().for_each(|(k, v)| {
                self.x(k);
                self.x(v);
            }),
            K::Bin(_, a, b) | K::Idx(a, b) => {
                self.x(a);
                self.x(b);
            }
            K::Un(_, a) | K::Star(a) | K::Lambda(_, a) => self.x(a),
            K::Cmp(a, r) => {
                self.x(a);
                r.iter().for_each(|x| self.x(&x.1));
            }
            // The right-hand side may be skipped, so what it defines only may reach later uses.
            K::And(a, b) | K::Or(a, b) => {
                self.x(a);
                let before = self.env.clone();
                self.x(b);
                merge(&mut self.env, &before);
            }
            K::Catch(a, b) => {
                self.tries.push(self.env.clone());
                self.x(a);
                let ok = std::mem::take(&mut self.env);
                self.env = self.tries.pop().unwrap();
                self.x(b);
                merge(&mut self.env, &ok);
            }
            K::If(c, a, b) => {
                self.x(c);
                let before = self.env.clone();
                self.x(a);
                let one = std::mem::replace(&mut self.env, before);
                self.x(b);
                merge(&mut self.env, &one);
            }
            K::Slice(a, ps) => {
                self.x(a);
                ps.iter().flatten().for_each(|x| self.x(x));
            }
            K::Do(ss, v) => {
                self.suite(ss);
                self.dead = false;
                self.x(v);
            }
            K::Comp(..) => {}
        }
    }
    fn target(&mut self, t: &E) {
        match &t.k {
            K::Name(n) => self.define(t.id, n),
            K::Tup(xs) | K::List(xs) => xs.iter().for_each(|x| self.target(x)),
            K::Star(x) => self.target(x),
            _ => self.x(t),
        }
    }
    fn suite(&mut self, ss: &[S]) {
        for s in ss {
            if self.dead {
                return;
            }
            self.stmt(s);
        }
    }
    fn branch(&mut self, ss: &[S], from: Env) -> Option<Env> {
        self.env = from;
        self.dead = false;
        self.suite(ss);
        (!self.dead).then(|| std::mem::take(&mut self.env))
    }
    fn meet(&mut self, ways: Vec<Option<Env>>) {
        let mut out: Option<Env> = None;
        for w in ways.into_iter().flatten() {
            match &mut out {
                None => out = Some(w),
                Some(o) => {
                    merge(o, &w);
                }
            }
        }
        self.dead = out.is_none();
        self.env = out.unwrap_or_default();
    }
    fn stmt(&mut self, s: &S) {
        match &s.k {
            SK::Expr(e) | SK::Assert(e) | SK::Del(e) => self.x(e),
            SK::Assign(ts, v) => {
                self.x(v);
                ts.iter().for_each(|t| self.target(t));
            }
            SK::Note(e, _) => {
                if let K::Name(n) = &e.k {
                    self.noted.entry(n.clone()).or_default().push(e.id);
                }
            }
            SK::Aug(t, _, v) => {
                self.x(t);
                self.x(v);
            }
            SK::If(c, a, b) => {
                self.x(c);
                if matches!(c.k, K::Bool(true)) {
                    return self.suite(a);
                }
                let env = std::mem::take(&mut self.env);
                let one = self.branch(a, env.clone());
                let two = self.branch(b, env);
                self.meet(vec![one, two]);
            }
            SK::For(_, _, a, b) | SK::While(_, a, b) => {
                if let SK::For(_, i, ..) = &s.k {
                    self.x(i);
                }
                let mut head = std::mem::take(&mut self.env);
                loop {
                    self.env = head.clone();
                    self.dead = false;
                    let exit = match &s.k {
                        SK::While(c, ..) => {
                            self.x(c);
                            self.env.clone()
                        }
                        _ => head.clone(),
                    };
                    if let SK::For(t, ..) = &s.k {
                        self.target(t);
                    }
                    self.loops.push(Default::default());
                    self.suite(a);
                    let (breaks, nexts) = self.loops.pop().unwrap();
                    let mut grew = false;
                    if !self.dead {
                        grew |= merge(&mut head, &std::mem::take(&mut self.env));
                    }
                    for n in &nexts {
                        grew |= merge(&mut head, n);
                    }
                    if !grew {
                        let forever =
                            matches!(&s.k, SK::While(c, ..) if matches!(c.k, K::Bool(true)));
                        let done = if forever { None } else { self.branch(b, exit) };
                        let mut ways: Vec<_> = breaks.into_iter().map(Some).collect();
                        ways.push(done);
                        self.meet(ways);
                        return;
                    }
                }
            }
            SK::Try(a, h, e) => {
                self.tries.push(self.env.clone());
                self.suite(a);
                let handler = self.tries.pop().unwrap();
                if !self.dead {
                    self.suite(e);
                }
                let ok = (!self.dead).then(|| std::mem::take(&mut self.env));
                let other = self.branch(h, handler);
                self.meet(vec![ok, other]);
            }
            SK::Ret(v) => {
                if let Some(v) = v {
                    self.x(v);
                }
                self.dead = true;
            }
            SK::Raise(_) => self.dead = true,
            SK::Break | SK::Continue => {
                let env = self.env.clone();
                if let Some(l) = self.loops.last_mut() {
                    if matches!(s.k, SK::Break) {
                        &mut l.0
                    } else {
                        &mut l.1
                    }
                    .push(env);
                }
                self.dead = true;
            }
            SK::Pass | SK::Def(_) | SK::Outer(_) => {}
        }
    }
}

/// Renames separate variables apart. `shared` names cross function boundaries and stay whole.
pub fn split(f: &mut Fun, shared: &Names) {
    let mut w = Webs {
        skip: Some(shared),
        ..Webs::default()
    };
    for p in &f.params {
        let d = w.fresh();
        w.env.insert(p.0.clone(), BTreeSet::from([d]));
        w.fixed.insert(p.0.clone());
    }
    w.suite(&f.body);
    let mut names: BTreeMap<String, Vec<usize>> = BTreeMap::new();
    for (i, p) in f.params.iter().enumerate() {
        let r = w.find(i);
        names.entry(p.0.clone()).or_default().push(r);
    }
    let mut pairs = Vec::new();
    visit(&f.body, &mut |e| {
        if let K::Name(n) = &e.k {
            pairs.push((e.id, n.clone()));
        }
    });
    let mut new: BTreeMap<usize, String> = BTreeMap::new();
    for (id, n) in pairs {
        let Some(d) = w.of.get(&id).copied() else {
            continue;
        };
        let r = w.find(d);
        let v = names.entry(n.clone()).or_default();
        let k = v.iter().position(|x| *x == r).unwrap_or_else(|| {
            v.push(r);
            v.len() - 1
        });
        if k > 0 {
            new.insert(id, format!("{n}'v{k}"));
        }
    }
    walk_stmts_mut(&mut f.body, &mut |e| {
        if let Some(n) = new.get(&e.id) {
            if matches!(e.k, K::Name(_)) {
                e.k = K::Name(n.clone());
            }
        }
    });
}
