//! Functions as arguments, and `*rest` parameters.
//!
//! Calls in the lowered module are static. A function that takes a function is copied for every
//! function it is given, so the copy calls that one directly.

use super::parse::{Fun, E, K, S, SK};
use super::sugar::{visit, walk_stmts_mut, writes, Names};
use super::{err, Res};
use std::collections::BTreeMap;

const LIMIT: usize = 400;
/// Built-in functions of one argument or more that can be named instead of a function.
const BUILTINS: [&str; 17] = [
    "len", "str", "int", "abs", "min", "max", "sum", "ord", "chr", "sorted", "repr", "bool",
    "list", "tuple", "set", "divmod", "pow",
];

pub(super) fn is_function(name: &str) -> bool {
    BUILTINS.contains(&name)
}

/// What a parameter stands for in a copy.
#[derive(Clone, Debug)]
enum Given {
    Fun(String, Option<usize>),
    None,
}

struct Apply<'a> {
    funs: &'a mut Vec<Fun>,
    ids: &'a mut usize,
    done: BTreeMap<(usize, String, Option<usize>), String>,
    /// What `settle` found, until a body changes.
    known: std::cell::RefCell<Option<Vec<Vec<usize>>>>,
    /// The variables of each function, until a body changes.
    own: std::cell::RefCell<BTreeMap<usize, Names>>,
}

pub fn apply(funs: &mut Vec<Fun>, ids: &mut usize, tables: &[(String, E)]) -> Res<()> {
    let n = funs.len();
    for f in funs.iter_mut() {
        getters(&mut f.body, ids);
        if !tables.is_empty() {
            handlers(&mut f.body, ids, tables);
        }
    }
    let mut a = Apply {
        funs,
        ids,
        done: BTreeMap::new(),
        known: Default::default(),
        own: Default::default(),
    };
    a.rest()?;
    a.known.take();
    a.own.take();
    let mut i = 0;
    while i < a.funs.len() {
        if !a.inside(i, &Apply::open) {
            a.calls(i)?;
            a.known.take();
            a.own.take();
        }
        i += 1;
        if a.funs.len() > n + LIMIT {
            return err(a.funs[i].line, "functions are passed on without end");
        }
    }
    a.drop_originals();
    Ok(())
}

impl Apply<'_> {
    fn parents(&self, i: usize) -> Vec<Option<usize>> {
        let mut v = vec![Some(i)];
        while let Some(p) = v.last().copied().flatten() {
            v.push(self.funs[p].parent);
        }
        v
    }
    fn inside(&self, i: usize, f: &dyn Fn(&Self, usize) -> bool) -> bool {
        self.parents(i).into_iter().flatten().any(|j| f(self, j))
    }
    fn subtree(&self, i: usize) -> Vec<usize> {
        (0..self.funs.len())
            .filter(|&j| self.parents(j).contains(&Some(i)))
            .collect()
    }
    /// The variables of a function itself.
    fn locals(&self, i: usize) -> Names {
        self.with_locals(i, Names::clone)
    }
    fn with_locals<T>(&self, i: usize, f: impl FnOnce(&Names) -> T) -> T {
        let mut own = self.own.borrow_mut();
        f(own.entry(i).or_insert_with(|| {
            let (mut bound, mut changed) = (Names::new(), Names::new());
            writes(&self.funs[i].body, &mut bound, &mut changed);
            bound.extend(self.funs[i].params.iter().map(|p| p.0.clone()));
            bound
        }))
    }
    /// The function that a name means inside function `at`.
    fn find(&self, at: usize, name: &str) -> Option<usize> {
        for p in self.parents(at) {
            if let Some(p) = p {
                if self.with_locals(p, |l| l.contains(name)) {
                    return None;
                }
            }
            let hit = self
                .funs
                .iter()
                .position(|f| f.parent == p && !f.test && !f.constant && f.name == name);
            if hit.is_some() {
                return hit;
            }
        }
        None
    }
    fn variable(&self, at: usize, name: &str) -> bool {
        self.parents(at)
            .into_iter()
            .flatten()
            .any(|p| self.with_locals(p, |l| l.contains(name)))
            || self
                .funs
                .iter()
                .any(|f| f.parent.is_none() && f.constant && f.name == name)
    }
    /// Per function, the parameters that its body, or a function inside it, calls or hands on as a
    /// function. All functions are settled together, so that mutual recursion costs one more round
    /// and not one more walk for every path through it.
    fn settle(&self) -> Vec<Vec<usize>> {
        let n = self.funs.len();
        let locals: Vec<Names> = (0..n).map(|i| self.locals(i)).collect();
        let parents: Vec<_> = (0..n).map(|i| self.parents(i)).collect();
        let mut index: BTreeMap<(Option<usize>, &str), usize> = BTreeMap::new();
        for (i, f) in self.funs.iter().enumerate() {
            if !f.test && !f.constant {
                index.entry((f.parent, f.name.as_str())).or_insert(i);
            }
        }
        let find = |at: usize, name: &str| {
            for p in &parents[at] {
                if p.is_some_and(|p| locals[p].contains(name)) {
                    return None;
                }
                if let Some(i) = index.get(&(*p, name)) {
                    return Some(*i);
                }
            }
            None
        };
        // Names used as functions, and names handed to a parameter of another function.
        let mut used = vec![Names::new(); n];
        let mut given: Vec<Vec<(usize, usize, String)>> = vec![Vec::new(); n];
        for j in 0..n {
            let (mut u, mut g) = (Names::new(), Vec::new());
            let key = |ks: &[(String, E)], u: &mut Names| {
                u.extend(
                    ks.iter()
                        .filter(|x| x.0 == "key")
                        .filter_map(|x| name(&x.1)),
                );
            };
            visit(&self.funs[j].body, &mut |e| match &e.k {
                K::Call(c, xs, ks) => {
                    u.insert(c.clone());
                    if matches!(c.as_str(), "map" | "filter" | "reduce") {
                        u.extend(xs.first().and_then(name));
                    }
                    key(ks, &mut u);
                    if let Some(f) = find(j, c) {
                        for (k, p) in self.funs[f].params.iter().enumerate() {
                            let x = xs
                                .get(k)
                                .or_else(|| ks.iter().find(|x| x.0 == p.0).map(|x| &x.1));
                            g.extend(x.and_then(name).map(|x| (f, k, x)));
                        }
                    }
                }
                K::Meth(_, _, _, ks) => key(ks, &mut u),
                _ => {}
            });
            used[j] = u;
            given[j] = g;
        }
        let mut called = vec![Vec::new(); n];
        loop {
            let mut all = used.clone();
            for j in 0..n {
                let more = given[j].iter().filter(|g| called[g.0].contains(&g.1));
                all[j].extend(more.map(|g| g.2.clone()));
            }
            let mut next = vec![Vec::new(); n];
            for j in 0..n {
                for i in parents[j].iter().flatten() {
                    for (k, p) in self.funs[*i].params.iter().enumerate() {
                        if all[j].contains(&p.0) && !next[*i].contains(&k) {
                            next[*i].push(k);
                        }
                    }
                }
            }
            next.iter_mut()
                .for_each(|x: &mut Vec<usize>| x.sort_unstable());
            if next == called {
                return called;
            }
            called = next;
        }
    }
    fn called(&self, i: usize) -> Vec<usize> {
        let mut known = self.known.borrow_mut();
        known.get_or_insert_with(|| self.settle())[i].clone()
    }
    /// Takes a function, so it only makes sense as a copy.
    fn open(&self, i: usize) -> bool {
        !self.funs[i].test && !self.called(i).is_empty()
    }

    /// `def f(a, *rest)`: the calls hand over a list.
    fn rest(&mut self) -> Res<()> {
        let rest: Vec<Option<(usize, String)>> = self
            .funs
            .iter()
            .map(|f| {
                let k = f.params.iter().position(|p| p.0.starts_with('*'))?;
                Some((k, f.params[k].0.trim_start_matches('*').to_owned()))
            })
            .collect();
        if rest.iter().all(Option::is_none) {
            return Ok(());
        }
        for f in self.funs.iter_mut() {
            f.params
                .iter_mut()
                .for_each(|p| p.0 = p.0.trim_start_matches('*').to_owned());
        }
        for i in 0..self.funs.len() {
            let mut body = std::mem::take(&mut self.funs[i].body);
            let at: BTreeMap<String, (usize, String)> = {
                let mut names = Names::new();
                visit(&body, &mut |e| {
                    if let K::Call(n, ..) = &e.k {
                        names.insert(n.clone());
                    }
                });
                names
                    .into_iter()
                    .filter_map(|n| {
                        self.find(i, &n)
                            .and_then(|j| rest[j].clone())
                            .map(|r| (n, r))
                    })
                    .collect()
            };
            let ids = &mut *self.ids;
            walk_stmts_mut(&mut body, &mut |e| {
                let line = e.line;
                if let K::Call(n, xs, ks) = &mut e.k {
                    if let Some((r, name)) = at.get(n) {
                        let more = xs.split_off((*r).min(xs.len()));
                        let mut mk = |k: K| {
                            *ids += 1;
                            E { id: *ids, line, k }
                        };
                        let l = mk(K::List(more));
                        let l = mk(K::Call("tuple".into(), vec![l], vec![]));
                        if xs.len() == *r {
                            xs.push(l);
                        } else {
                            ks.push((name.clone(), l));
                        }
                    }
                }
            });
            self.funs[i].body = body;
            self.own.borrow_mut().remove(&i);
        }
        Ok(())
    }

    /// Replaces the calls in function `i` that hand over functions.
    fn calls(&mut self, i: usize) -> Res<()> {
        let mut body = std::mem::take(&mut self.funs[i].body);
        // Name lookup must see the variables of this function.
        self.funs[i].body.clone_from(&body);
        let mut failed = None;
        walk_stmts_mut(&mut body, &mut |e| {
            if failed.is_none() {
                if let Err(x) = self.one(i, e) {
                    failed = Some(x);
                }
            }
        });
        self.funs[i].body = body;
        self.own.borrow_mut().remove(&i);
        failed.map_or(Ok(()), Err)
    }

    fn one(&mut self, at: usize, e: &mut E) -> Res<()> {
        let line = e.line;
        let K::Call(n, xs, ks) = &mut e.k else {
            return Ok(());
        };
        let Some(f) = self.find(at, n) else {
            return Ok(());
        };
        let called = self.called(f);
        let params: Vec<_> = self.funs[f].params.clone();
        let mut given: BTreeMap<usize, Given> = BTreeMap::new();
        for (k, p) in params.iter().enumerate() {
            let arg = xs
                .get(k)
                .or_else(|| ks.iter().find(|x| x.0 == p.0).map(|x| &x.1));
            let from = if arg.is_some() { at } else { f };
            let Some(arg) = arg.or(p.2.as_ref()) else {
                continue;
            };
            let what = match &arg.k {
                K::Lambda(ps, b) => {
                    let (ps, b) = (ps.clone(), (**b).clone());
                    Some(self.lift(from, line, ps, b))
                }
                K::Name(g) => match self.find(from, g) {
                    Some(g) => Some(Given::Fun(self.funs[g].name.clone(), self.funs[g].parent)),
                    None if called.contains(&k)
                        && BUILTINS.contains(&g.as_str())
                        && !self.variable(from, g) =>
                    {
                        Some(Given::Fun(g.clone(), None))
                    }
                    None => None,
                },
                K::None if called.contains(&k) => Some(Given::None),
                _ => None,
            };
            if let Some(w) = what {
                given.insert(k, w);
            }
        }
        if given.is_empty() {
            return Ok(());
        }
        let copy = self.copy(at, f, &given, line)?;
        let (mut k, params2) = (0, params);
        xs.retain(|_| {
            k += 1;
            !given.contains_key(&(k - 1))
        });
        ks.retain(|(n, _)| !given.keys().any(|k| params2[*k].0 == *n));
        *n = copy;
        Ok(())
    }

    /// A lambda becomes a function inside `at`.
    fn lift(&mut self, at: usize, line: u32, ps: Vec<String>, b: E) -> Given {
        let name = format!("lambda'{}", self.funs.len());
        let params = ps.into_iter().map(|p| (p, None, None)).collect();
        self.funs.push(Fun {
            name: name.clone(),
            line,
            params,
            ret: None,
            body: vec![S {
                line,
                k: SK::Ret(Some(b)),
            }],
            parent: Some(at),
            test: false,
            constant: false,
            memo: None,
        });
        Given::Fun(name, Some(at))
    }

    /// Function `f` with some parameters fixed, visible from `at`.
    fn copy(
        &mut self,
        at: usize,
        f: usize,
        given: &BTreeMap<usize, Given>,
        line: u32,
    ) -> Res<String> {
        // The copy has to see what `f` sees and the functions it is given: all of them are around the call.
        let chain = self.parents(at);
        let deep = |p: Option<usize>| chain.iter().position(|c| *c == p).unwrap_or(0);
        let home = given
            .values()
            .filter_map(|g| {
                if let Given::Fun(_, p) = g {
                    Some(*p)
                } else {
                    None
                }
            })
            .chain([self.funs[f].parent])
            .min_by_key(|p| deep(*p))
            .unwrap();
        let key = (f, format!("{given:?}"), home);
        if let Some(n) = self.done.get(&key) {
            return Ok(n.clone());
        }
        let tree = self.subtree(f);
        let mut own = Names::new();
        for &j in &tree {
            own.extend(self.locals(j));
            own.insert(self.funs[j].name.clone());
        }
        for (k, g) in given {
            own.remove(&self.funs[f].params[*k].0);
            if let Given::Fun(n, _) = g {
                if own.contains(n) && *n != self.funs[f].name {
                    return err(
                        line,
                        format!(
                            "'{n}' means something else inside '{}': rename one of them",
                            self.funs[f].name
                        ),
                    );
                }
            }
        }
        // Moving inwards must not change what a free name means.
        for p in chain
            .iter()
            .take_while(|p| **p != self.funs[f].parent)
            .flatten()
            .filter(|p| deep(Some(**p)) >= deep(home))
        {
            let hidden = self.locals(*p);
            let mut clash = None;
            for &j in &tree {
                visit(&self.funs[j].body, &mut |e| {
                    if let K::Name(n) = &e.k {
                        if hidden.contains(n)
                            && !own.contains(n)
                            && !given.keys().any(|k| self.funs[f].params[*k].0 == *n)
                        {
                            clash = Some(n.clone());
                        }
                    }
                });
            }
            if let Some(n) = clash {
                return err(
                    line,
                    format!(
                        "'{n}' means something else where '{}' is called: rename one of them",
                        self.funs[f].name
                    ),
                );
            }
        }
        let new = format!("{}'{}", self.funs[f].name, self.funs.len());
        self.done.insert(key, new.clone());
        let first = self.funs.len();
        let place: BTreeMap<usize, usize> = tree
            .iter()
            .enumerate()
            .map(|(k, j)| (*j, first + k))
            .collect();
        let names: BTreeMap<String, Given> = given
            .iter()
            .map(|(k, g)| (self.funs[f].params[*k].0.clone(), g.clone()))
            .collect();
        for &j in &tree {
            let old = &self.funs[j];
            let mut c = Fun {
                name: old.name.clone(),
                line: old.line,
                params: old.params.clone(),
                ret: old.ret.clone(),
                body: old.body.clone(),
                parent: old.parent.map(|p| *place.get(&p).unwrap_or(&p)),
                test: false,
                constant: false,
                memo: old.memo.clone(),
            };
            if j == f {
                c.name.clone_from(&new);
                c.parent = home;
                c.params = c
                    .params
                    .into_iter()
                    .enumerate()
                    .filter(|(k, _)| !given.contains_key(k))
                    .map(|(_, p)| p)
                    .collect();
            }
            put(&mut c.body, &names);
            let ids = &mut *self.ids;
            walk_stmts_mut(&mut c.body, &mut |e| {
                *ids += 1;
                e.id = *ids;
            });
            self.funs.push(c);
        }
        Ok(new)
    }

    /// The originals call something that does not exist.
    fn drop_originals(&mut self) {
        let open: Vec<bool> = (0..self.funs.len()).map(|i| self.open(i)).collect();
        let mut wanted = Names::new();
        for i in 0..self.funs.len() {
            if !self.inside(i, &|_, j| open[j]) {
                visit(&self.funs[i].body, &mut |e| {
                    if let K::Call(n, ..) = &e.k {
                        wanted.insert(n.clone());
                    }
                });
            }
        }
        let gone: Vec<bool> = (0..self.funs.len())
            .map(|i| self.inside(i, &|a, j| open[j] && !wanted.contains(&a.funs[j].name)))
            .collect();
        if !gone.contains(&true) {
            return;
        }
        let mut place = Vec::new();
        let mut n = 0;
        for g in &gone {
            place.push(n);
            n += usize::from(!g);
        }
        let mut k = 0;
        self.funs.retain(|_| {
            k += 1;
            !gone[k - 1]
        });
        for f in self.funs.iter_mut() {
            f.parent = f.parent.map(|p| place[p]);
        }
    }
}

/// `itemgetter(1, 0)` is `lambda x: (x[1], x[0])`.
pub fn getters(body: &mut [S], ids: &mut usize) {
    walk_stmts_mut(body, &mut |e| {
        let line = e.line;
        if let K::Call(n, xs, _) = &mut e.k {
            if n == "itemgetter" && !xs.is_empty() {
                let mut mk = |k: K| {
                    *ids += 1;
                    E { id: *ids, line, k }
                };
                let mut parts: Vec<E> = std::mem::take(xs)
                    .into_iter()
                    .map(|i| {
                        let x = mk(K::Name("$x".into()));
                        mk(K::Idx(Box::new(x), Box::new(i)))
                    })
                    .collect();
                let b = if parts.len() == 1 {
                    parts.remove(0)
                } else {
                    mk(K::Tup(parts))
                };
                e.k = K::Lambda(vec!["$x".into()], Box::new(b));
            }
        }
    });
}

/// `h = TABLE[k]` or `h = TABLE.get(k)`, then `h(x)`: the variable holds the key.
fn handlers(body: &mut [S], ids: &mut usize, tables: &[(String, E)]) {
    let table = |e: &E| matches!(&e.k, K::Name(n) if tables.iter().any(|t| t.0 == *n));
    let mut from: BTreeMap<String, String> = BTreeMap::new();
    let mut seen: BTreeMap<String, usize> = BTreeMap::new();
    super::sugar::loops(body, &mut |s| {
        if let SK::Assign(ts, v) = &s.k {
            if let [E { k: K::Name(n), .. }] = ts.as_slice() {
                *seen.entry(n.clone()).or_default() += 1;
                let t = match &v.k {
                    K::Idx(t, _) if table(t) => t,
                    K::Meth(t, m, xs, _) if m == "get" && xs.len() == 1 && table(t) => t,
                    _ => return,
                };
                from.insert(n.clone(), name(t).unwrap());
            }
        }
    });
    from.retain(|n, _| seen[n] == 1);
    if from.is_empty() {
        return;
    }
    fn set(ss: &mut [S], from: &BTreeMap<String, String>, ids: &mut usize) {
        for s in ss {
            let line = s.line;
            match &mut s.k {
                SK::Assign(ts, v) if matches!(ts.as_slice(), [E { k: K::Name(n), .. }] if from.contains_key(n)) =>
                {
                    let mut mk = |k: K| {
                        *ids += 1;
                        E { id: *ids, line, k }
                    };
                    let (t, k, strict) = match std::mem::replace(&mut v.k, K::Unit) {
                        K::Idx(t, k) => (*t, *k, true),
                        K::Meth(t, _, mut xs, _) => (*t, xs.remove(0), false),
                        _ => unreachable!(),
                    };
                    let known = mk(K::Cmp(Box::new(k.clone()), vec![("in", t)]));
                    let none = mk(K::None);
                    if strict {
                        let no = mk(K::Un("not", Box::new(known)));
                        let stop = S {
                            line,
                            k: SK::If(
                                no,
                                vec![S {
                                    line,
                                    k: SK::Raise("KeyError!".into()),
                                }],
                                vec![],
                            ),
                        };
                        v.k = K::Do(vec![stop], Box::new(k));
                    } else {
                        v.k = K::If(Box::new(known), Box::new(k), Box::new(none));
                    }
                }
                SK::For(_, _, a, b) | SK::While(_, a, b) | SK::If(_, a, b) => {
                    set(a, from, ids);
                    set(b, from, ids);
                }
                SK::Try(a, b, c) => [a, b, c].into_iter().for_each(|x| set(x, from, ids)),
                _ => {}
            }
        }
    }
    set(body, &from, ids);
    walk_stmts_mut(body, &mut |e| {
        let line = e.line;
        if let K::Call(n, xs, ks) = &mut e.k {
            if let Some(t) = from.get(n) {
                let mut mk = |k: K| {
                    *ids += 1;
                    E { id: *ids, line, k }
                };
                let (t, k) = (mk(K::Name(t.clone())), mk(K::Name(n.clone())));
                let f = mk(K::Idx(Box::new(t), Box::new(k)));
                e.k = K::Meth(
                    Box::new(f),
                    "$call".into(),
                    std::mem::take(xs),
                    std::mem::take(ks),
                );
            }
        }
    });
}

fn name(e: &E) -> Option<String> {
    if let K::Name(n) = &e.k {
        Some(n.clone())
    } else {
        None
    }
}

/// Is a condition decided by what was given?
fn known(e: &E) -> Option<bool> {
    match &e.k {
        K::None => Some(false),
        K::Bool(b) => Some(*b),
        K::Name(n) if n.starts_with("given ") => Some(true),
        K::Un("not", a) => known(a).map(|b| !b),
        K::Cmp(a, r) if r.len() == 1 && matches!(r[0].1.k, K::None) => {
            let none = match &a.k {
                K::None => true,
                K::Name(n) if n.starts_with("given ") => false,
                _ => return None,
            };
            match r[0].0 {
                "is" | "==" => Some(none),
                "is not" | "!=" => Some(!none),
                _ => None,
            }
        }
        _ => None,
    }
}

fn put(body: &mut Vec<S>, names: &BTreeMap<String, Given>) {
    // Functions get a mark first, so that conditions on them can be decided.
    walk_stmts_mut(body, &mut |e| match &mut e.k {
        K::Name(n) => match names.get(n) {
            Some(Given::Fun(g, _)) => *n = format!("given {g}"),
            Some(Given::None) => e.k = K::None,
            None => {}
        },
        K::Call(n, ..) => {
            if let Some(Given::Fun(g, _)) = names.get(n) {
                n.clone_from(g);
            }
        }
        _ => {}
    });
    decide(body);
    walk_stmts_mut(body, &mut |e| {
        if let K::Call(_, _, ks) | K::Meth(_, _, _, ks) = &mut e.k {
            ks.retain(|(k, v)| k != "key" || !matches!(v.k, K::None));
        }
        if let K::Name(n) = &mut e.k {
            if let Some(g) = n.strip_prefix("given ") {
                *n = g.to_owned();
            }
        }
    });
}

fn decide(ss: &mut Vec<S>) {
    let mut out = Vec::new();
    for mut s in std::mem::take(ss) {
        walk_stmts_mut(std::slice::from_mut(&mut s), &mut |e| choose(e));
        match &mut s.k {
            SK::If(c, a, b) => {
                decide(a);
                decide(b);
                if let Some(yes) = known(c) {
                    out.append(if yes { a } else { b });
                    continue;
                }
            }
            SK::For(_, _, a, b) | SK::While(_, a, b) => {
                decide(a);
                decide(b);
            }
            SK::Try(a, b, c) => [a, b, c].into_iter().for_each(decide),
            _ => {}
        }
        out.push(s);
    }
    if out.is_empty() {
        out.push(S {
            line: 0,
            k: SK::Pass,
        });
    }
    *ss = out;
}
fn choose(e: &mut E) {
    loop {
        let next = match &e.k {
            K::If(c, a, b) => known(c).map(|y| if y { a.k.clone() } else { b.k.clone() }),
            K::And(a, b) => known(a).map(|y| if y { b.k.clone() } else { a.k.clone() }),
            K::Or(a, b) => known(a).map(|y| if y { a.k.clone() } else { b.k.clone() }),
            _ => None,
        };
        match next {
            Some(k) => e.k = k,
            None => break,
        }
    }
}
