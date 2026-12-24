//! Finds programs whose meaning depends on two names sharing one mutable object.
//!
//! Static `!brief` gives lists, dicts and sets value semantics. That equals Python as long as no
//! object is changed while another live reference to it can still be read. This pass proves that, or
//! names the line where it cannot, and the dynamic runtime takes over. Objects are told apart by
//! type only, so it errs on the side of the runtime.

use super::infer::{home, Infer, Ty, NO};
use super::parse::{Fun, E, K, S, SK};
use super::sugar::{root, target_names, Info, Names, MUTATORS};
use std::collections::{BTreeMap, BTreeSet, HashSet};

/// Container types, written out.
type Types = BTreeSet<String>;

#[derive(Clone, PartialEq)]
enum How {
    /// Adds elements at the end.
    Grow,
    /// Replaces the element at this variable.
    At(Option<String>),
    Other,
}

struct Event {
    line: u32,
    ty: String,
    root: Option<String>,
    live: Names,
    /// Types shared by a receiver that has no root variable.
    temp: Option<E>,
}

/// A list that a loop is walking.
struct Over {
    root: String,
    ty: String,
    direct: bool,
    index: Option<String>,
}

struct Alias<'a> {
    funs: &'a [Fun],
    info: &'a [Info],
    inf: &'a Infer<'a>,
    f: usize,
    live: Names,
    /// Name uses after which the variable is read again.
    kept: HashSet<usize>,
    /// Variables that nested functions share, by outermost function.
    open: BTreeMap<usize, Names>,
    events: BTreeMap<(usize, usize), Event>,
    calls: BTreeMap<(usize, usize), (u32, usize, Names)>,
    flows: Vec<(usize, String, E, bool)>,
    loops: Vec<(Names, Names)>,
    handlers: Vec<Names>,
    over: Vec<Over>,
    at: BTreeMap<(usize, String), Types>,
    rets: Vec<Types>,
    clash: Option<u32>,
    seq: usize,
}

fn norm(t: &Ty) -> Ty {
    let b = |t: &Ty| Box::new(norm(t));
    match t {
        Ty::Q(_, t) => norm(t),
        Ty::List(t) => Ty::List(b(t)),
        Ty::Set(t) => Ty::Set(b(t)),
        Ty::Map(k, v, _) => Ty::Map(b(k), b(v), NO),
        Ty::Tup(ts) => Ty::Tup(ts.iter().map(norm).collect()),
        t => t.clone(),
    }
}
fn name(t: &Ty) -> String {
    format!("{:?}", norm(t))
}
fn all(t: &Ty, out: &mut Types) {
    match t {
        Ty::Q(_, t) => all(t, out),
        Ty::List(u) | Ty::Set(u) => {
            out.insert(name(t));
            all(u, out);
        }
        Ty::Map(k, v, _) => {
            out.insert(name(t));
            all(k, out);
            all(v, out);
        }
        Ty::Tup(ts) => {
            out.insert(name(t));
            ts.iter().for_each(|t| all(t, out));
        }
        _ => {}
    }
}
fn whole(t: &Ty) -> Types {
    let mut s = Types::new();
    all(t, &mut s);
    s
}
fn inside(t: &Ty) -> Types {
    let mut s = Types::new();
    match t {
        Ty::Q(_, t) => return inside(t),
        Ty::List(t) | Ty::Set(t) => all(t, &mut s),
        Ty::Map(k, v, _) => {
            all(k, &mut s);
            all(v, &mut s);
        }
        Ty::Tup(ts) => ts.iter().for_each(|t| all(t, &mut s)),
        _ => {}
    }
    s
}
fn both(a: &Types, b: &Types) -> Types {
    a.intersection(b).cloned().collect()
}

/// The line of a change that another reference might see.
pub fn clash(funs: &[Fun], info: &[Info], inf: &Infer) -> Option<u32> {
    let mut open: BTreeMap<usize, Names> = BTreeMap::new();
    for i in info {
        open.entry(i.root)
            .or_default()
            .extend(i.captures.iter().cloned());
    }
    let mut a = Alias {
        funs,
        info,
        inf,
        f: 0,
        live: Names::new(),
        kept: HashSet::new(),
        open,
        events: BTreeMap::new(),
        calls: BTreeMap::new(),
        flows: Vec::new(),
        loops: Vec::new(),
        handlers: Vec::new(),
        over: Vec::new(),
        at: BTreeMap::new(),
        rets: vec![Types::new(); funs.len()],
        clash: None,
        seq: 0,
    };
    for (i, f) in funs.iter().enumerate() {
        a.f = i;
        a.live = Names::new();
        a.block(&f.body);
        a.gather(&f.body);
    }
    a.judge()
}

impl Alias<'_> {
    fn ty(&self, e: &E) -> Ty {
        self.inf
            .ety
            .get(&e.id)
            .map_or(Ty::Int, |t| self.inf.full(t))
    }
    fn var(&self, f: usize, n: &str) -> Ty {
        self.inf
            .vars
            .get(&home(self.info[f].root, n))
            .map_or(Ty::Int, |t| self.inf.full(t))
    }
    fn always(&self, f: usize, n: &str) -> bool {
        self.open
            .get(&self.info[f].root)
            .is_some_and(|s| s.contains(n))
    }

    // ---- liveness, backwards ----
    fn block(&mut self, ss: &[S]) {
        for s in ss.iter().rev() {
            self.guard();
            self.stmt(s);
        }
        self.guard();
    }
    fn guard(&mut self) {
        if let Some(h) = self.handlers.last() {
            self.live.extend(h.iter().cloned());
        }
    }
    fn stmt(&mut self, s: &S) {
        match &s.k {
            SK::Expr(e) => self.x(e),
            SK::Assert(e) => self.x(e),
            SK::Ret(v) => {
                self.live = Names::new();
                self.guard();
                if let Some(v) = v {
                    self.x(v);
                }
            }
            SK::Raise(_) => {
                self.live = Names::new();
                self.guard();
            }
            SK::Break => self.live = self.loops.last().map(|l| l.0.clone()).unwrap_or_default(),
            SK::Continue => self.live = self.loops.last().map(|l| l.1.clone()).unwrap_or_default(),
            SK::Assign(ts, v) => {
                ts.iter().rev().for_each(|t| self.target(t));
                self.x(v);
            }
            SK::Aug(t, op, v) => {
                let whole_object = matches!(
                    super::infer::bare(&self.ty(t)).0,
                    Ty::List(_) | Ty::Set(_) | Ty::Map(..)
                );
                if whole_object {
                    let grow = *op == "+" && matches!(t.k, K::Name(_));
                    self.event(t, s.line, if grow { How::Grow } else { How::Other });
                }
                if let K::Idx(b, i) = &t.k {
                    self.event(
                        b,
                        s.line,
                        How::At(if let K::Name(n) = &i.k {
                            Some(n.clone())
                        } else {
                            None
                        }),
                    );
                    self.x(v);
                    self.place(t);
                } else {
                    self.x(v);
                    self.x_read(t);
                }
            }
            SK::Del(t) => {
                if let K::Idx(b, _) = &t.k {
                    self.event(b, s.line, How::Other);
                    self.place(t);
                }
            }
            SK::If(c, a, b) => {
                let after = self.live.clone();
                self.block(a);
                let yes = std::mem::replace(&mut self.live, after);
                self.block(b);
                self.live.extend(yes);
                self.x(c);
            }
            SK::While(c, a, b) => {
                let after = self.live.clone();
                self.block(b);
                let mut head = self.live.clone();
                loop {
                    self.live.clone_from(&head);
                    self.x(c);
                    let top = self.live.clone();
                    self.loops.push((after.clone(), top.clone()));
                    self.live.clone_from(&top);
                    self.block(a);
                    self.loops.pop();
                    let n = head.len();
                    head.extend(self.live.iter().cloned());
                    if head.len() == n {
                        self.live = top;
                        return;
                    }
                }
            }
            SK::For(t, it, a, b) => {
                let after = self.live.clone();
                self.block(b);
                let mut head = self.live.clone();
                let walker = format!("#{}", it.id);
                head.insert(walker.clone());
                let over = self.over(t, it);
                let walked = over.is_some();
                self.over.extend(over);
                loop {
                    self.loops.push((after.clone(), head.clone()));
                    self.live.clone_from(&head);
                    self.block(a);
                    self.loops.pop();
                    self.target(t);
                    let n = head.len();
                    head.extend(self.live.iter().cloned());
                    if head.len() == n {
                        break;
                    }
                }
                if walked {
                    self.over.pop();
                }
                head.remove(&walker);
                self.live = head;
                self.x(it);
            }
            SK::Try(a, h, e) => {
                let after = self.live.clone();
                self.block(h);
                let rescue = std::mem::replace(&mut self.live, after);
                self.block(e);
                self.handlers.push(rescue);
                self.block(a);
                self.handlers.pop();
            }
            _ => {}
        }
    }
    /// The list variable a loop walks, if it walks one without a copy.
    fn over(&self, t: &E, it: &E) -> Option<Over> {
        let (list, direct, index) = match &it.k {
            K::Call(n, xs, _)
                if matches!(n.as_str(), "enumerate" | "reversed" | "zip" | "$any")
                    && !xs.is_empty() =>
            {
                let i = match &t.k {
                    K::Tup(ts) if n == "enumerate" && xs.len() == 1 => match &ts[0].k {
                        K::Name(n) => Some(n.clone()),
                        _ => None,
                    },
                    _ => None,
                };
                (&xs[0], n == "$any", i)
            }
            _ => (it, true, None),
        };
        let ty = self.ty(list);
        let grows = matches!(list.k, K::Name(_));
        matches!(super::infer::bare(&ty).0, Ty::List(_)).then_some(())?;
        Some(Over {
            root: root(list)?.to_owned(),
            ty: name(&ty),
            direct: direct && grows,
            index,
        })
    }
    fn target(&mut self, t: &E) {
        match &t.k {
            K::Name(n) => {
                self.live.remove(n);
            }
            K::Tup(xs) | K::List(xs) => xs.iter().rev().for_each(|x| self.target(x)),
            K::Star(x) => self.target(x),
            K::Idx(b, i) => {
                self.event(
                    b,
                    t.line,
                    How::At(if let K::Name(n) = &i.k {
                        Some(n.clone())
                    } else {
                        None
                    }),
                );
                self.place(t);
            }
            _ => {}
        }
    }
    /// Reads the parts of `x[i][j]` that lead to an object, without copying the object.
    fn place(&mut self, e: &E) {
        match &e.k {
            K::Name(n) => {
                self.live.insert(n.clone());
            }
            K::Idx(a, i) => {
                self.x(i);
                self.place(a);
            }
            K::Do(ss, v) => {
                self.place(v);
                self.block(ss);
            }
            _ => self.x(e),
        }
    }
    fn event(&mut self, base: &E, line: u32, how: How) {
        let ty = name(&self.ty(base));
        let r = root(base).map(str::to_owned);
        if let Some(r) = &r {
            for o in &self.over {
                let fine = match &how {
                    How::Grow => o.direct,
                    How::At(i) => i.is_some() && *i == o.index,
                    How::Other => false,
                };
                if o.root == *r && o.ty == ty && !fine {
                    self.clash.get_or_insert(line);
                }
            }
        }
        let live = self.live.clone();
        let temp = if r.is_none() {
            Some(base.clone())
        } else {
            None
        };
        let e = self.events.entry((self.f, base.id)).or_insert(Event {
            line,
            ty,
            root: r,
            live: Names::new(),
            temp,
        });
        e.live.extend(live);
    }
    fn x_read(&mut self, e: &E) {
        if let K::Name(n) = &e.k {
            if self.live.contains(n) || self.always(self.f, n) {
                self.kept.insert(e.id);
            }
            self.live.insert(n.clone());
        }
    }
    fn x(&mut self, e: &E) {
        match &e.k {
            K::Name(_) => self.x_read(e),
            K::FStr(ps) => ps
                .iter()
                .rev()
                .filter_map(|p| p.1.as_ref())
                .for_each(|p| self.x(&p.0)),
            K::Tup(xs) | K::List(xs) | K::Set(xs) | K::Call(_, xs, _) => {
                xs.iter().rev().for_each(|x| self.x(x))
            }
            K::User(f, xs) => {
                let live = self.live.clone();
                let c = self
                    .calls
                    .entry((self.f, e.id))
                    .or_insert((e.line, *f, Names::new()));
                c.2.extend(live);
                xs.iter().rev().for_each(|x| self.x(x));
            }
            K::Dict(kv) => kv.iter().rev().for_each(|(k, v)| {
                self.x(v);
                self.x(k);
            }),
            K::Bin(_, a, b) | K::Idx(a, b) => {
                self.x(b);
                self.x(a);
            }
            K::Un(_, a) | K::Star(a) | K::Lambda(_, a) => self.x(a),
            K::Cmp(a, r) => {
                r.iter().rev().for_each(|x| self.x(&x.1));
                self.x(a);
            }
            K::And(a, b) | K::Or(a, b) => {
                let after = self.live.clone();
                self.x(b);
                self.live.extend(after);
                self.x(a);
            }
            K::Catch(a, b) => {
                let after = self.live.clone();
                self.x(b);
                self.live.extend(after);
                self.x(a);
            }
            K::If(c, a, b) => {
                let after = self.live.clone();
                self.x(a);
                let yes = std::mem::replace(&mut self.live, after);
                self.x(b);
                self.live.extend(yes);
                self.x(c);
            }
            K::Do(ss, v) => {
                self.x(v);
                self.block(ss);
            }
            K::Slice(a, ps) => {
                ps.iter().rev().flatten().for_each(|p| self.x(p));
                self.x(a);
            }
            K::Meth(r, m, xs, _) => {
                if MUTATORS.contains(&m.as_str()) {
                    self.event(
                        r,
                        e.line,
                        if matches!(m.as_str(), "append" | "extend") {
                            How::Grow
                        } else {
                            How::Other
                        },
                    );
                    xs.iter().rev().for_each(|x| self.x(x));
                    self.place(r);
                } else {
                    xs.iter().rev().for_each(|x| self.x(x));
                    self.x(r);
                }
            }
            _ => {}
        }
    }

    // ---- what flows where ----
    fn gather(&mut self, ss: &[S]) {
        for s in ss {
            match &s.k {
                SK::Assign(ts, v) => {
                    for t in ts {
                        self.into(t, v, false);
                    }
                }
                SK::Aug(t, _, v) => {
                    if let Some(r) = root(t) {
                        self.flows.push((
                            self.f,
                            r.to_owned(),
                            v.clone(),
                            !matches!(t.k, K::Idx(..)),
                        ));
                    }
                }
                SK::Ret(Some(v)) => self.flows.push((self.f, String::new(), v.clone(), false)),
                SK::For(t, it, a, b) => {
                    self.flows
                        .push((self.f, format!("#{}", it.id), it.clone(), true));
                    let mut names = Names::new();
                    target_names(t, &mut names);
                    for n in names {
                        self.flows.push((self.f, n, it.clone(), true));
                    }
                    self.gather(a);
                    self.gather(b);
                }
                SK::While(_, a, b) | SK::If(_, a, b) => {
                    self.gather(a);
                    self.gather(b);
                }
                SK::Try(a, b, c) => {
                    self.gather(a);
                    self.gather(b);
                    self.gather(c);
                }
                _ => {}
            }
            let mut inner = Vec::new();
            super::sugar::visit_heads(s, &mut |e| match &e.k {
                K::Do(ss, _) => inner.push((Some(ss.clone()), None)),
                K::Meth(..) | K::User(..) => inner.push((None, Some(e.clone()))),
                _ => {}
            });
            for (ss, e) in inner {
                if let Some(ss) = ss {
                    self.gather_flat(&ss);
                }
                match e.map(|e| e.k) {
                    Some(K::Meth(r, m, xs, _)) if MUTATORS.contains(&m.as_str()) => {
                        if let Some(r) = root(&r) {
                            for x in &xs {
                                let only = matches!(m.as_str(), "extend" | "update" | "$set");
                                self.flows.push((self.f, r.to_owned(), x.clone(), only));
                            }
                        }
                    }
                    Some(K::User(f, xs)) => {
                        for (x, p) in xs.iter().zip(&self.funs[f].params) {
                            self.seq += 1;
                            // Evaluated in this function, stored in that one.
                            self.flows
                                .push((self.f, format!(">{f}>{}", p.0), x.clone(), false));
                        }
                    }
                    _ => {}
                }
            }
        }
    }
    /// Statements inside an expression; `visit_heads` already walks their expressions.
    fn gather_flat(&mut self, ss: &[S]) {
        for s in ss {
            match &s.k {
                SK::Assign(ts, v) => ts.iter().for_each(|t| self.into(t, v, false)),
                SK::Aug(t, _, v) => {
                    if let Some(r) = root(t) {
                        self.flows.push((
                            self.f,
                            r.to_owned(),
                            v.clone(),
                            !matches!(t.k, K::Idx(..)),
                        ));
                    }
                }
                SK::For(t, it, a, b) => {
                    self.flows
                        .push((self.f, format!("#{}", it.id), it.clone(), true));
                    let mut names = Names::new();
                    target_names(t, &mut names);
                    for n in names {
                        self.flows.push((self.f, n, it.clone(), true));
                    }
                    self.gather_flat(a);
                    self.gather_flat(b);
                }
                SK::While(_, a, b) | SK::If(_, a, b) => {
                    self.gather_flat(a);
                    self.gather_flat(b);
                }
                _ => {}
            }
        }
    }
    fn into(&mut self, t: &E, v: &E, only: bool) {
        match (&t.k, &v.k) {
            (K::Tup(ts), K::Tup(vs))
                if ts.len() == vs.len() && !ts.iter().any(|t| matches!(t.k, K::Star(_))) =>
            {
                ts.iter().zip(vs).for_each(|(t, v)| self.into(t, v, only));
            }
            (K::Tup(ts) | K::List(ts), _) => ts.iter().for_each(|t| self.into(t, v, true)),
            (K::Star(t), _) => self.into(t, v, true),
            _ => {
                if let Some(r) = root(t) {
                    self.flows.push((self.f, r.to_owned(), v.clone(), only));
                }
            }
        }
    }

    // ---- which objects a value shares ----
    fn shares(&self, f: usize, e: &E) -> Types {
        let t = self.ty(e);
        let mine = whole(&t);
        if mine.is_empty() {
            return mine;
        }
        let s = match &e.k {
            K::Name(n) => {
                if self.kept.contains(&e.id) || self.always(f, n) {
                    return mine;
                }
                self.at
                    .get(&home(self.info[f].root, n))
                    .cloned()
                    .unwrap_or_default()
            }
            K::Idx(a, _) => {
                if root(a).is_none() {
                    self.shares(f, a)
                } else if self.root_kept(f, a) {
                    return mine;
                } else {
                    self.at
                        .get(&home(self.info[f].root, root(a).unwrap()))
                        .cloned()
                        .unwrap_or_default()
                }
            }
            K::Tup(xs) | K::List(xs) | K::Set(xs) => {
                xs.iter().flat_map(|x| self.shares(f, x)).collect()
            }
            K::Dict(kv) => kv
                .iter()
                .flat_map(|(k, v)| [self.shares(f, k), self.shares(f, v)])
                .flatten()
                .collect(),
            K::If(_, a, b) | K::And(a, b) | K::Or(a, b) | K::Catch(a, b) => {
                let mut s = self.shares(f, a);
                s.extend(self.shares(f, b));
                s
            }
            K::Do(_, v) => self.shares(f, v),
            K::Slice(a, _) => both(&self.shares(f, a), &inside(&self.ty(a))),
            K::Bin("*", ..) => inside(&t),
            K::Bin(_, a, b) => [a, b]
                .iter()
                .flat_map(|x| both(&self.shares(f, x), &inside(&self.ty(x))))
                .collect(),
            K::User(g, _) => {
                if self.funs[*g].constant {
                    return mine;
                }
                self.rets[*g].clone()
            }
            K::Call(n, xs, _) => match n.as_str() {
                "$copy" => Types::new(),
                "$any" | "min" | "max" | "$one" | "$tuple" => {
                    xs.iter().flat_map(|x| self.shares(f, x)).collect()
                }
                "$comb" | "$perm" | "$permk" => inside(&t),
                _ => xs
                    .iter()
                    .flat_map(|x| both(&self.shares(f, x), &inside(&self.ty(x))))
                    .collect(),
            },
            K::Meth(r, m, xs, _) => match m.as_str() {
                "get" => {
                    if root(r).is_none() || self.root_kept(f, r) {
                        return mine;
                    }
                    let mut s = self.shares(f, r);
                    s.extend(xs.iter().flat_map(|x| self.shares(f, x)));
                    s
                }
                "pop" | "popleft" | "popitem" => {
                    let mut s = root(r)
                        .and_then(|r| self.at.get(&home(self.info[f].root, r)).cloned())
                        .unwrap_or_default();
                    s.extend(xs.iter().flat_map(|x| self.shares(f, x)));
                    s
                }
                _ => both(&self.shares(f, r), &inside(&self.ty(r))),
            },
            _ => Types::new(),
        };
        both(&s, &mine)
    }
    fn root_kept(&self, f: usize, e: &E) -> bool {
        match &e.k {
            K::Name(n) => self.kept.contains(&e.id) || self.always(f, n),
            K::Idx(a, _) => self.root_kept(f, a),
            K::Do(_, v) => self.root_kept(f, v),
            _ => true,
        }
    }

    fn judge(mut self) -> Option<u32> {
        if self.clash.is_some() {
            return self.clash;
        }
        // Types that change through variables a function shares with its surroundings.
        let mut moves: Vec<BTreeSet<(String, String)>> = vec![BTreeSet::new(); self.funs.len()];
        for ((f, _), e) in &self.events {
            if let Some(r) = &e.root {
                if self.info[*f].captures.contains(r) {
                    moves[*f].insert((e.ty.clone(), r.clone()));
                }
            }
        }
        loop {
            let mut grew = false;
            for f in 0..self.funs.len() {
                for g in self.info[f].calls.clone() {
                    let more: Vec<_> = moves[g]
                        .iter()
                        .filter(|m| self.info[f].captures.contains(&m.1))
                        .cloned()
                        .collect();
                    for m in more {
                        grew |= moves[f].insert(m);
                    }
                }
            }
            if !grew {
                break;
            }
        }
        let flows = std::mem::take(&mut self.flows);
        loop {
            let mut grew = false;
            for (f, to, e, only) in &flows {
                let mut s = self.shares(*f, e);
                if *only {
                    s = both(&s, &inside(&self.ty(e)));
                }
                if s.is_empty() {
                    continue;
                }
                if to.is_empty() {
                    let n = self.rets[*f].len();
                    self.rets[*f].extend(s);
                    grew |= self.rets[*f].len() > n;
                    continue;
                }
                let (g, n) = match to.strip_prefix('>').and_then(|t| t.split_once('>')) {
                    Some((g, n)) => (g.parse().unwrap(), n),
                    None => (*f, to.as_str()),
                };
                let s = if n.starts_with('#') {
                    s
                } else {
                    both(&s, &whole(&self.var(g, n)))
                };
                let at = self.at.entry(home(self.info[g].root, n)).or_default();
                let n = at.len();
                at.extend(s);
                grew |= at.len() > n;
            }
            if !grew {
                break;
            }
        }
        let has = |f: usize, n: &str, t: &String| {
            self.at
                .get(&home(self.info[f].root, n))
                .is_some_and(|s| s.contains(t))
        };
        for ((f, _), e) in &self.events {
            let own = match (&e.root, &e.temp) {
                (Some(r), _) => has(*f, r, &e.ty),
                (_, Some(t)) => self.shares(*f, t).contains(&e.ty),
                _ => false,
            };
            let mut near = e.live.clone();
            near.extend(
                self.open
                    .get(&self.info[*f].root)
                    .into_iter()
                    .flatten()
                    .cloned(),
            );
            if own
                || near
                    .iter()
                    .any(|w| Some(w) != e.root.as_ref() && has(*f, w, &e.ty))
            {
                return Some(e.line);
            }
        }
        for ((f, _), (line, g, live)) in &self.calls {
            for (t, r) in &moves[*g] {
                if live.iter().any(|w| w != r && has(*f, w, t)) {
                    return Some(*line);
                }
            }
        }
        None
    }
}
