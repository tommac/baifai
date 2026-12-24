//! Functions as values.
//!
//! Calls in the lowered module are static. Here a function that is stored, returned or handed on
//! becomes an object of the dynamic runtime: a number that says which function it is, then the
//! variables it uses from around it, then its default values. `_f_callN` compares the number and
//! calls the function. A variable that changes after a function captured it lives in a list of one
//! element that both share, so the function sees the change, as in Python.

use super::parse::{Clause, Fun, E, K, S, SK};
use super::sugar::{loops, reads_first, scan, target_names, visit, visit_e, walk_mut};
use super::sugar::{operator, walk_stmts_mut, writes, Names};
use super::{err, Res};
use std::collections::{BTreeMap, BTreeSet};

/// Built-in functions that can be stored, with the numbers of arguments they take.
const BUILTINS: [(&str, usize, usize); 20] = [
    ("len", 1, 1),
    ("str", 1, 1),
    ("int", 1, 1),
    ("abs", 1, 1),
    ("bool", 1, 1),
    ("repr", 1, 1),
    ("ord", 1, 1),
    ("chr", 1, 1),
    ("list", 1, 1),
    ("tuple", 1, 1),
    ("set", 1, 1),
    ("sorted", 1, 1),
    ("sum", 1, 1),
    ("any", 1, 1),
    ("all", 1, 1),
    ("min", 1, 6),
    ("max", 1, 6),
    ("divmod", 2, 2),
    ("pow", 2, 2),
    ("print", 0, 6),
];

/// Arguments of a built-in that must be functions: position and number of parameters.
fn places(n: &str, args: usize) -> Vec<(usize, usize)> {
    match n {
        "map" => vec![(0, args.saturating_sub(1))],
        "filter" | "takewhile" | "dropwhile" => vec![(0, 1)],
        "reduce" => vec![(0, 2)],
        "groupby" => vec![(1, 1)],
        "accumulate" => vec![(1, 2)],
        "defaultdict" | "$ddict" => vec![(0, 0)],
        _ => vec![],
    }
}

/// What a name stands for.
#[derive(Clone, PartialEq, Debug)]
enum At {
    /// Variable of a function.
    Var(usize),
    /// Variable of a comprehension or of a lambda that stays in place.
    Inner,
    Global,
    Fun(usize),
    Other,
}

struct Values<'a> {
    funs: &'a mut Vec<Fun>,
    ids: &'a mut usize,
    fresh: usize,
    /// Comprehension variables and parameters of lambdas in place, with their functions.
    inner: BTreeMap<String, Option<usize>>,
    looped: Names,
    /// Functions inside functions that are used as values.
    stored: BTreeSet<usize>,
    mine: Vec<Names>,
    /// Captured variables, and those among them that need a shared cell.
    caps: BTreeMap<usize, BTreeSet<(String, Option<usize>)>>,
    cells: BTreeSet<(usize, String)>,
    /// Variables with an assignment, wherever it stands.
    assigned: BTreeSet<(usize, String)>,
    /// Defaults of the stored functions.
    given: BTreeMap<usize, usize>,
    tags: Vec<Result<usize, String>>,
    arities: BTreeSet<usize>,
    many: bool,
}

pub fn convert(funs: &mut Vec<Fun>, ids: &mut usize) -> Res<()> {
    let mut v = Values {
        funs,
        ids,
        fresh: 0,
        inner: BTreeMap::new(),
        looped: Names::new(),
        stored: BTreeSet::new(),
        mine: Vec::new(),
        caps: BTreeMap::new(),
        cells: BTreeSet::new(),
        assigned: BTreeSet::new(),
        given: BTreeMap::new(),
        tags: Vec::new(),
        arities: BTreeSet::new(),
        many: false,
    };
    let mut i = 0;
    while i < v.funs.len() {
        v.lift(i);
        i += 1;
    }
    v.settle();
    v.capture();
    for i in 0..v.funs.len() {
        v.rewrite(i)?;
    }
    v.finish()
}

fn starred(p: &str) -> &str {
    p.trim_start_matches('*')
}

impl Values<'_> {
    fn e(&mut self, line: u32, k: K) -> E {
        *self.ids += 1;
        E {
            id: *self.ids,
            line,
            k,
        }
    }
    fn n(&mut self, line: u32, n: &str) -> E {
        self.e(line, K::Name(n.into()))
    }
    fn int(&mut self, line: u32, n: usize) -> E {
        self.e(line, K::Int(n as i64))
    }
    fn c(&mut self, line: u32, n: &str, xs: Vec<E>) -> E {
        self.e(line, K::Call(n.into(), xs, vec![]))
    }
    fn chain(&self, at: Option<usize>) -> Vec<usize> {
        let mut out = Vec::new();
        let mut p = at;
        while let Some(i) = p {
            out.push(i);
            p = self.funs[i].parent;
        }
        out
    }
    fn within(&self, j: usize, g: usize) -> bool {
        self.chain(Some(j)).contains(&g)
    }

    /// Gives inner variables names of their own and takes lambdas out of expressions.
    fn lift(&mut self, i: usize) {
        let mut body = std::mem::take(&mut self.funs[i].body);
        walk_stmts_mut(&mut body, &mut |e| self.own_names(Some(i), e));
        let mut keep = BTreeSet::new();
        walk_stmts_mut(&mut body, &mut |e| self.lambda(Some(i), e, &mut keep));
        self.funs[i].body = body;
        let parent = self.funs[i].parent;
        for k in 0..self.funs[i].params.len() {
            if let Some(mut d) = self.funs[i].params[k].2.take() {
                walk_mut(&mut d, &mut |e| self.own_names(parent, e));
                walk_mut(&mut d, &mut |e| self.lambda(parent, e, &mut keep));
                self.funs[i].params[k].2 = Some(d);
            }
        }
    }

    fn own_names(&mut self, at: Option<usize>, e: &mut E) {
        fn rename(e: &mut E, map: &BTreeMap<String, String>) {
            walk_mut(e, &mut |x| {
                if let K::Name(n) | K::Call(n, ..) = &mut x.k {
                    if let Some(v) = map.get(n) {
                        n.clone_from(v);
                    }
                }
                // A parameter of the same name stays the same variable as its uses.
                if let K::Lambda(ps, _) = &mut x.k {
                    for p in ps {
                        if let Some(v) = map.get(p) {
                            p.clone_from(v);
                        }
                    }
                }
            });
        }
        let mut new = |ns: Names, looped: bool| -> BTreeMap<String, String> {
            ns.into_iter()
                .map(|n| {
                    self.fresh += 1;
                    let u = format!("{}_c{}", n.trim_start_matches('$'), self.fresh);
                    self.inner.insert(u.clone(), at);
                    if looped {
                        self.looped.insert(u.clone());
                    }
                    (n, u)
                })
                .collect()
        };
        match &mut e.k {
            K::Comp(_, a, b, cs) => {
                for i in 0..cs.len() {
                    let mut ns = Names::new();
                    let Clause::For(t, _) = &mut cs[i] else {
                        continue;
                    };
                    target_names(t, &mut ns);
                    let map = new(ns, true);
                    rename(t, &map);
                    for c in &mut cs[i + 1..] {
                        match c {
                            Clause::For(t, it) => {
                                rename(t, &map);
                                rename(it, &map);
                            }
                            Clause::If(c) => rename(c, &map),
                        }
                    }
                    rename(a, &map);
                    if let Some(b) = b {
                        rename(b, &map);
                    }
                }
            }
            K::Lambda(ps, b) => {
                let map = new(ps.iter().cloned().collect(), false);
                for p in ps {
                    p.clone_from(&map[p]);
                }
                rename(b, &map);
            }
            _ => {}
        }
    }

    /// Lambdas that a built-in calls at once stay where they are.
    fn lambda(&mut self, at: Option<usize>, e: &mut E, keep: &mut BTreeSet<usize>) {
        let line = e.line;
        let lambda = |x: &E| matches!(x.k, K::Lambda(..)).then_some(x.id);
        match &mut e.k {
            K::Call(n, xs, ks) => {
                let own = self
                    .funs
                    .iter()
                    .any(|f| f.name == *n || f.params.iter().any(|p| p.0 == *n));
                if !own {
                    for (k, _) in places(n, xs.len()) {
                        keep.extend(xs.get(k).and_then(lambda));
                    }
                    if n == "re.sub" {
                        keep.extend(xs.get(1).and_then(lambda));
                    }
                    keep.extend(
                        ks.iter()
                            .filter(|k| k.0 == "key")
                            .filter_map(|k| lambda(&k.1)),
                    );
                }
            }
            K::Meth(f, m, xs, ks) => {
                if m == "$call" {
                    keep.extend(lambda(f));
                }
                if m == "sub" {
                    keep.extend(xs.first().and_then(lambda));
                }
                if m == "sort" {
                    keep.extend(ks.iter().filter_map(|k| lambda(&k.1)));
                }
            }
            _ => {}
        }
        if keep.contains(&e.id) {
            return;
        }
        let (f, defaults) = match std::mem::replace(&mut e.k, K::Unit) {
            K::Meth(f, m, ds, _) if m == "$defaults" => (*f, ds),
            k @ K::Lambda(..) => (E { id: e.id, line, k }, vec![]),
            k => {
                e.k = k;
                return;
            }
        };
        let K::Lambda(ps, b) = f.k else {
            unreachable!()
        };
        let plain = ps.len() - defaults.len();
        let mut ds = std::iter::repeat_with(|| None)
            .take(plain)
            .chain(defaults.into_iter().map(Some));
        let name = format!("_f_{}", self.funs.len());
        for p in &ps {
            self.inner.remove(p);
        }
        self.stored.insert(self.funs.len());
        self.funs.push(Fun {
            name: name.clone(),
            line,
            params: ps
                .into_iter()
                .map(|p| (p, None, ds.next().flatten()))
                .collect(),
            ret: None,
            body: vec![S {
                line,
                k: SK::Ret(Some(*b)),
            }],
            parent: at,
            test: false,
            constant: false,
            memo: None,
        });
        // What stood inside the lambda belongs to the new function.
        let n = self.funs.len() - 1;
        let mut inside = Names::new();
        visit(&self.funs[n].body, &mut |x| match &x.k {
            K::Comp(_, _, _, cs) => cs.iter().for_each(|c| {
                if let Clause::For(t, _) = c {
                    target_names(t, &mut inside);
                }
            }),
            K::Lambda(ps, _) => inside.extend(ps.iter().cloned()),
            _ => {}
        });
        for x in inside {
            self.inner.insert(x, Some(n));
        }
        e.k = K::Name(name);
    }

    /// The variables of every function, by the rules of `sugar::resolve`.
    fn scopes(&mut self) {
        let globals: Names = self
            .funs
            .iter()
            .filter(|f| f.constant)
            .map(|f| f.name.clone())
            .collect();
        self.mine = Vec::new();
        for i in 0..self.funs.len() {
            let f = &self.funs[i];
            let mut outer = globals.clone();
            for p in self.chain(f.parent) {
                outer.extend(self.mine[p].iter().cloned());
            }
            let (mut bound, mut changed) = (Names::new(), Names::new());
            writes(&f.body, &mut bound, &mut changed);
            let (mut declared, mut inside) = (Names::new(), Names::new());
            scan(&f.body, &mut declared, &mut inside);
            let mut mine: Names = f.params.iter().map(|p| starred(&p.0).to_owned()).collect();
            for n in bound {
                let outside = outer.contains(&n)
                    && (declared.contains(&n) || !inside.contains(&n) && reads_first(&f.body, &n));
                if !n.starts_with('$') && !outside {
                    mine.insert(n);
                }
            }
            for k in &self.stored {
                if self.funs[*k].parent == Some(i) {
                    mine.insert(self.funs[*k].name.clone());
                }
            }
            self.mine.push(mine);
        }
    }

    fn look(&self, at: Option<usize>, n: &str) -> At {
        if n.starts_with('$') {
            return At::Other;
        }
        if self.inner.contains_key(n) {
            return At::Inner;
        }
        let fun = |p: Option<usize>| {
            self.funs
                .iter()
                .position(|f| f.parent == p && !f.test && f.name == n)
        };
        for p in self.chain(at) {
            if self.mine[p].contains(n) {
                return At::Var(p);
            }
            if let Some(k) = fun(Some(p)) {
                return At::Fun(k);
            }
        }
        match fun(None) {
            Some(k) if self.funs[k].constant => At::Global,
            Some(k) => At::Fun(k),
            None => At::Other,
        }
    }

    /// The names used in the scope of `j`, and whether each is only called there.
    fn used(&self, j: usize) -> Vec<(String, bool)> {
        let mut out: Vec<(String, bool)> = Vec::new();
        let mut direct = BTreeSet::new();
        let mut one = |e: &E| match &e.k {
            K::Call(n, xs, ks) => {
                out.push((n.clone(), true));
                if self.look(Some(j), n) == At::Other {
                    for (k, _) in places(n, xs.len()) {
                        direct.extend(xs.get(k).map(|x| x.id));
                    }
                    direct.extend(ks.iter().filter(|k| k.0 == "key").map(|k| k.1.id));
                }
            }
            K::Meth(_, m, _, ks) if m == "sort" => direct.extend(ks.iter().map(|k| k.1.id)),
            K::Name(n) => out.push((n.clone(), direct.contains(&e.id))),
            _ => {}
        };
        visit(&self.funs[j].body, &mut one);
        for f in self.funs.iter().filter(|f| f.parent == Some(j)) {
            f.params
                .iter()
                .filter_map(|p| p.2.as_ref())
                .for_each(|d| visit_e(d, &mut one));
        }
        out
    }

    /// Finds the inner functions that must become values.
    fn settle(&mut self) {
        loop {
            self.scopes();
            let mut more = BTreeSet::new();
            for (i, f) in self.funs.iter().enumerate() {
                let Some(p) = f.parent else { continue };
                let twice = self
                    .funs
                    .iter()
                    .filter(|g| g.parent == Some(p) && g.name == f.name)
                    .count()
                    > 1;
                if twice || self.mine[p].contains(&f.name) {
                    more.insert(i);
                }
            }
            for j in 0..self.funs.len() {
                // The outermost stored function around `j` that does not hold the callee.
                let around: Vec<usize> = self
                    .chain(Some(j))
                    .into_iter()
                    .filter(|g| self.stored.contains(g))
                    .collect();
                for (n, called) in self.used(j) {
                    if let At::Fun(k) = self.look(Some(j), &n) {
                        let nested = self.funs[k].parent.is_some();
                        if nested
                            && (!called || around.iter().any(|g| !self.within(k, *g) || k == *g))
                        {
                            more.insert(k);
                        }
                    }
                }
            }
            let n = self.stored.len();
            self.stored.extend(more);
            if self.stored.len() == n {
                return;
            }
        }
    }

    /// Captured variables of every stored function, and which of them need a cell.
    fn capture(&mut self) {
        for j in 0..self.funs.len() {
            let (mut bound, mut changed) = (Names::new(), Names::new());
            writes(&self.funs[j].body, &mut bound, &mut changed);
            for n in bound {
                if let At::Var(p) = self.look(Some(j), &n) {
                    self.assigned.insert((p, n));
                }
            }
        }
        for g in &self.stored {
            let n = self.funs[*g]
                .params
                .iter()
                .filter(|p| p.2.is_some())
                .count();
            self.given.insert(*g, n);
        }
        for &g in &self.stored {
            let mut caps = BTreeSet::new();
            for j in (0..self.funs.len()).filter(|j| self.within(*j, g)) {
                let mut names: Names = self.used(j).into_iter().map(|x| x.0).collect();
                names.extend(self.funs[j].memo.clone());
                for n in names {
                    match self.look(Some(j), &n) {
                        At::Var(p) if !self.within(p, g) => {
                            caps.insert((n, Some(p)));
                        }
                        At::Inner if !self.inner[&n].is_some_and(|p| self.within(p, g)) => {
                            caps.insert((n, None));
                        }
                        _ => {}
                    }
                }
            }
            self.caps.insert(g, caps);
        }
        let all: BTreeSet<(String, usize)> = self
            .caps
            .values()
            .flatten()
            .filter_map(|(n, p)| p.map(|p| (n.clone(), p)))
            .collect();
        for (n, p) in all {
            if !self.fixed(&n, p) {
                self.cells.insert((p, n));
            }
        }
        // Loop variables of comprehensions change, so a function that outlives a step shares them.
        let used: Names = self.caps.values().flatten().map(|x| x.0.clone()).collect();
        self.looped.retain(|n| used.contains(n));
    }

    /// Has a variable its only value before any function captures it?
    fn fixed(&self, n: &str, p: usize) -> bool {
        let binds = |ss: &[S]| {
            let (mut bound, mut changed) = (Names::new(), Names::new());
            writes(ss, &mut bound, &mut changed);
            let mut def = false;
            loops(ss, &mut |s| {
                if let SK::Def(k) = s.k {
                    def |= self.funs[k].name == n && self.stored.contains(&k);
                }
            });
            def || bound.contains(n)
        };
        let outside = (0..self.funs.len())
            .any(|j| j != p && self.look(Some(j), n) == At::Var(p) && binds(&self.funs[j].body));
        let body = &self.funs[p].body;
        let at: Vec<usize> = (0..body.len()).filter(|i| binds(&body[*i..=*i])).collect();
        if outside {
            return false;
        }
        if self.funs[p].params.iter().any(|x| starred(&x.0) == n) {
            return at.is_empty();
        }
        let [at] = at.as_slice() else { return false };
        if !matches!(body[*at].k, SK::Assign(..) | SK::Def(_)) {
            return false;
        }
        // Every child that captures it, or holds a function that does, is made later.
        self.funs.iter().enumerate().all(|(c, f)| {
            let holds = f.parent == Some(p)
                && self
                    .caps
                    .iter()
                    .any(|(g, caps)| self.within(*g, c) && caps.contains(&(n.to_owned(), Some(p))));
            if !holds {
                return true;
            }
            let made = body.iter().position(|s| {
                let mut hit = false;
                loops(std::slice::from_ref(s), &mut |s| {
                    hit |= matches!(s.k, SK::Def(k) if k == c)
                });
                visit(std::slice::from_ref(s), &mut |e| {
                    hit |= matches!(&e.k, K::Name(m) if *m == f.name);
                });
                hit
            });
            made.is_some_and(|m| m > *at)
        })
    }

    fn tag(&mut self, what: Result<usize, String>) -> usize {
        self.tags
            .iter()
            .position(|t| *t == what)
            .unwrap_or_else(|| {
                self.tags.push(what);
                self.tags.len() - 1
            })
    }
    /// The object for a function: its number, what it captured, its defaults.
    fn make(&mut self, line: u32, g: usize) -> E {
        let tag = self.tag(Ok(g));
        let mut parts = vec![self.int(line, tag)];
        for (n, p) in self.caps.get(&g).cloned().unwrap_or_default() {
            let n = self.stored_name(&n, p);
            parts.push(self.n(line, &n));
        }
        if self.stored.contains(&g) {
            for k in 0..self.funs[g].params.len() {
                parts.extend(self.funs[g].params[k].2.take());
            }
        }
        let l = self.e(line, K::List(parts));
        self.c(line, "$fn", vec![l])
    }
    /// The name that holds a captured variable, or its cell.
    fn stored_name(&self, n: &str, p: Option<usize>) -> String {
        let cell = p.map_or(self.looped.contains(n), |p| {
            self.cells.contains(&(p, n.to_owned()))
        });
        if cell {
            format!("{n}_cell")
        } else {
            n.to_owned()
        }
    }
    /// A call of a function value.
    fn invoke(&mut self, line: u32, f: E, mut xs: Vec<E>, ks: &[(String, E)]) -> Res<K> {
        if !ks.is_empty() {
            return err(line, "a stored function takes its arguments by position");
        }
        if xs.iter().any(|x| matches!(x.k, K::Star(_))) {
            self.many = true;
            let l = self.e(line, K::List(xs));
            return Ok(K::Call("_f_callv".into(), vec![f, l], vec![]));
        }
        self.arities.insert(xs.len());
        let n = format!("_f_call{}", xs.len());
        xs.insert(0, f);
        Ok(K::Call(n, xs, vec![]))
    }

    fn rewrite(&mut self, i: usize) -> Res<()> {
        let mut failed = None;
        let mut skip = BTreeSet::new();
        let mut body = std::mem::take(&mut self.funs[i].body);
        // Name lookup asks for functions by index and never reads bodies from here on.
        for k in 0..self.funs.len() {
            if self.funs[k].parent != Some(i) && !(k == i && self.funs[i].parent.is_none()) {
                continue;
            }
            let at = self.funs[k].parent;
            for q in 0..self.funs[k].params.len() {
                if let Some(mut d) = self.funs[k].params[q].2.take() {
                    walk_mut(&mut d, &mut |e| {
                        failed = failed.take().or(self.one(at, e, &mut skip).err());
                    });
                    self.funs[k].params[q].2 = Some(d);
                }
            }
        }
        walk_stmts_mut(&mut body, &mut |e| {
            failed = failed.take().or(self.one(Some(i), e, &mut skip).err());
        });
        if let Some(x) = failed {
            return Err(x);
        }
        self.statements(&mut body);
        let line = self.funs[i].line;
        let cells: Vec<String> = self
            .cells
            .iter()
            .filter(|c| c.0 == i)
            .map(|c| c.1.clone())
            .collect();
        for n in cells {
            let param = self.funs[i].params.iter().any(|p| starred(&p.0) == n);
            let v = if param {
                self.n(line, &n)
            } else {
                self.e(line, K::None)
            };
            let (t, v) = (
                self.n(line, &format!("{n}_cell")),
                self.e(line, K::List(vec![v])),
            );
            body.insert(
                0,
                S {
                    line,
                    k: SK::Assign(vec![t], v),
                },
            );
        }
        self.funs[i].body = body;
        Ok(())
    }

    fn statements(&mut self, ss: &mut [S]) {
        for s in ss {
            let line = s.line;
            match &mut s.k {
                SK::For(_, _, a, b) | SK::While(_, a, b) | SK::If(_, a, b) => {
                    self.statements(a);
                    self.statements(b);
                }
                SK::Try(a, b, c) => {
                    self.statements(a);
                    self.statements(b);
                    self.statements(c);
                }
                SK::Note(..) => s.k = SK::Pass,
                SK::Outer(ns) => {
                    let cells = &self.cells;
                    ns.retain(|n| !cells.iter().any(|c| c.1 == *n));
                }
                SK::Def(g) if self.stored.contains(g) => {
                    let g = *g;
                    let (p, n) = (self.funs[g].parent, self.funs[g].name.clone());
                    let v = self.make(line, g);
                    let held = self.stored_name(&n, p);
                    let mut t = self.n(line, &held);
                    if held != n {
                        let zero = self.int(line, 0);
                        t = self.e(line, K::Idx(Box::new(t), Box::new(zero)));
                    }
                    s.k = SK::Assign(vec![t], v);
                }
                _ => {}
            }
        }
    }

    fn one(&mut self, at: Option<usize>, e: &mut E, skip: &mut BTreeSet<usize>) -> Res<()> {
        let line = e.line;
        match &mut e.k {
            K::Name(n) => {
                let n = n.clone();
                match self.look(at, &n) {
                    At::Var(p) => {
                        let lifted = self
                            .stored
                            .iter()
                            .copied()
                            .find(|g| self.funs[*g].name == n && n.starts_with("_f_"));
                        if let Some(g) = lifted {
                            e.k = self.make(line, g).k;
                        } else if self.cells.contains(&(p, n.clone())) {
                            self.cell(e, &n);
                        }
                    }
                    At::Inner if self.looped.contains(&n) => self.cell(e, &n),
                    At::Fun(g) if !skip.contains(&e.id) => e.k = self.make(line, g).k,
                    At::Other if !skip.contains(&e.id) => {
                        let known = BUILTINS.iter().any(|b| b.0 == n) || operator(&n).is_some();
                        if known {
                            let tag = self.tag(Err(n));
                            let parts = vec![self.int(line, tag)];
                            let l = self.e(line, K::List(parts));
                            e.k = K::Call("$fn".into(), vec![l], vec![]);
                        }
                    }
                    _ => {}
                }
            }
            K::Call(n, xs, ks) if !n.starts_with("_f_") => {
                let n = n.clone();
                match self.look(at, &n) {
                    At::Fun(_) => {}
                    At::Other => {
                        for (k, arity) in places(&n, xs.len()) {
                            if let Some(x) = xs.get_mut(k) {
                                self.wrap(at, x, arity, skip)?;
                            }
                        }
                        for (k, v) in ks.iter_mut() {
                            if k == "key" {
                                self.wrap(at, v, 1, skip)?;
                            }
                        }
                        // `isinstance(x, (int, str))`, `defaultdict(list)`: types, not functions.
                        for x in xs.iter() {
                            match &x.k {
                                K::Name(m) if self.look(at, m) == At::Other => {
                                    skip.insert(x.id);
                                }
                                K::Tup(ts) if n == "isinstance" => {
                                    skip.extend(ts.iter().map(|t| t.id))
                                }
                                _ => {}
                            }
                        }
                    }
                    _ => {
                        let (xs, ks) = (std::mem::take(xs), std::mem::take(ks));
                        // A function that calls itself has everything it captured at hand.
                        let this = at.filter(|g| {
                            self.stored.contains(g)
                                && self.funs[*g].name == n
                                && self.funs[*g].params.len() == xs.len()
                                && ks.is_empty()
                                && !self.funs[*g].params.iter().any(|p| p.0.starts_with('*'))
                                && !xs.iter().any(|x| matches!(x.k, K::Star(_)))
                                && self.only(*g)
                        });
                        if let Some(g) = this {
                            let mut all = Vec::new();
                            for (n, p) in self.caps[&g].clone() {
                                let n = self.stored_name(&n, p);
                                all.push(self.n(line, &n));
                            }
                            all.extend(xs);
                            e.k = K::Call(format!("_f_{g}"), all, vec![]);
                            return Ok(());
                        }
                        let (xs, ks) = self.places_of(at, &n, xs, ks);
                        let f = self.n(line, &n);
                        e.k = self.invoke(line, f, xs, &ks)?;
                    }
                }
            }
            K::Meth(f, m, xs, ks) if m == "$call" && !matches!(f.k, K::Lambda(..)) => {
                let (xs, ks) = (std::mem::take(xs), std::mem::take(ks));
                let f = std::mem::replace(
                    &mut **f,
                    E {
                        id: 0,
                        line,
                        k: K::Unit,
                    },
                );
                e.k = self.invoke(line, f, xs, &ks)?;
            }
            K::Meth(_, m, _, ks) if m == "sort" => {
                for (k, v) in ks.iter_mut() {
                    if k == "key" {
                        self.wrap(at, v, 1, skip)?;
                    }
                }
            }
            K::Cmp(a, r) => {
                for x in std::iter::once(&**a).chain(r.iter().map(|x| &x.1)) {
                    if let K::Name(n) = &x.k {
                        // `type(x) is int` is about a type, `f is max` about a function.
                        let named = matches!(
                            n.as_str(),
                            "int" | "str" | "bool" | "list" | "tuple" | "set"
                        );
                        if named && self.look(at, n) == At::Other {
                            skip.insert(x.id);
                        }
                    }
                }
            }
            K::Comp(_, _, _, cs) => {
                let mut held = Vec::new();
                let mut out = Vec::new();
                for c in std::mem::take(cs) {
                    let Clause::For(mut t, it) = c else {
                        out.push(c);
                        continue;
                    };
                    let mut ns = Names::new();
                    target_names(&t, &mut ns);
                    ns.retain(|n| self.looped.contains(n));
                    walk_mut(&mut t, &mut |x| {
                        if let K::Name(n) = &mut x.k {
                            if ns.contains(n) {
                                n.push_str("_raw");
                            }
                        }
                    });
                    out.push(Clause::For(t, it));
                    for n in ns {
                        let (c, z) = (self.n(line, &format!("{n}_cell")), self.int(line, 0));
                        let t = self.e(line, K::Idx(Box::new(c), Box::new(z)));
                        let v = self.n(line, &format!("{n}_raw"));
                        let set = S {
                            line,
                            k: SK::Assign(vec![t], v),
                        };
                        let yes = self.e(line, K::Bool(true));
                        out.push(Clause::If(self.e(line, K::Do(vec![set], Box::new(yes)))));
                        let none = self.e(line, K::None);
                        let l = self.e(line, K::List(vec![none]));
                        let t = self.n(line, &format!("{n}_cell"));
                        held.push(S {
                            line,
                            k: SK::Assign(vec![t], l),
                        });
                    }
                }
                *cs = out;
                if !held.is_empty() {
                    let k = std::mem::replace(&mut e.k, K::Unit);
                    let v = self.e(line, k);
                    e.k = K::Do(held, Box::new(v));
                }
            }
            _ => {}
        }
        Ok(())
    }

    fn cell(&mut self, e: &mut E, n: &str) {
        let (c, z) = (self.n(e.line, &format!("{n}_cell")), self.int(e.line, 0));
        e.k = K::Idx(Box::new(c), Box::new(z));
    }
    /// Is the definition of `g` the only thing its name ever means?
    fn only(&self, g: usize) -> bool {
        let Some(p) = self.funs[g].parent else {
            return false;
        };
        let n = &self.funs[g].name;
        self.funs
            .iter()
            .filter(|f| f.parent == Some(p) && f.name == *n)
            .count()
            == 1
            && !self.assigned.contains(&(p, n.clone()))
    }
    /// Arguments by name become arguments by position when the function is known.
    fn places_of(
        &self,
        at: Option<usize>,
        n: &str,
        mut xs: Vec<E>,
        mut ks: Vec<(String, E)>,
    ) -> (Vec<E>, Vec<(String, E)>) {
        let At::Var(p) = self.look(at, n) else {
            return (xs, ks);
        };
        let g = self
            .stored
            .iter()
            .find(|g| self.funs[**g].parent == Some(p) && self.funs[**g].name == n);
        if let Some(g) = g.filter(|g| self.only(**g)) {
            while let Some(p) = self.funs[*g].params.get(xs.len()) {
                let Some(k) = ks.iter().position(|k| k.0 == p.0) else {
                    break;
                };
                xs.push(ks.remove(k).1);
            }
        }
        (xs, ks)
    }

    /// A function given to a built-in: known ones stay names, values are called through a lambda.
    fn wrap(
        &mut self,
        at: Option<usize>,
        x: &mut E,
        arity: usize,
        skip: &mut BTreeSet<usize>,
    ) -> Res<()> {
        let line = x.line;
        match &x.k {
            K::Lambda(..) | K::None => return Ok(()),
            K::Name(n) if matches!(self.look(at, n), At::Fun(_) | At::Other) => {
                skip.insert(x.id);
                return Ok(());
            }
            _ => {}
        }
        let f = std::mem::replace(
            x,
            E {
                id: 0,
                line,
                k: K::Unit,
            },
        );
        let ps: Vec<String> = (0..arity)
            .map(|_| {
                self.fresh += 1;
                format!("_a_c{}", self.fresh)
            })
            .collect();
        let args = ps.iter().map(|p| self.n(line, p)).collect();
        let k = self.invoke(line, f, args, &[])?;
        let b = self.e(line, k);
        *x = self.e(line, K::Lambda(ps, Box::new(b)));
        Ok(())
    }

    /// Stored functions move to the top, and the functions that call them are written.
    fn finish(mut self) -> Res<()> {
        for g in self.stored.clone() {
            let mut ps: Vec<_> = self.caps[&g]
                .clone()
                .iter()
                .map(|(n, p)| (self.stored_name(n, *p), None, None))
                .collect();
            let f = &mut self.funs[g];
            if f.memo
                .as_ref()
                .is_some_and(|m| !ps.iter().any(|p| p.0 == *m))
            {
                f.memo = None;
            }
            ps.append(&mut f.params);
            f.params = ps;
            f.name = format!("_f_{g}");
            f.parent = None;
        }
        if self.many {
            self.arities.extend(0..=self.widest());
        }
        for k in self.arities.clone() {
            self.caller(k);
        }
        if self.many {
            self.spread();
        }
        Ok(())
    }
    /// Parameters of a target without what it captured, and how many of them need a value.
    fn shape(&self, t: &Result<usize, String>) -> (usize, usize, bool) {
        match t {
            Ok(g) => {
                let caps = self.caps.get(g).map_or(0, BTreeSet::len);
                let ps = &self.funs[*g].params[caps..];
                let rest = ps.last().is_some_and(|p| p.0.starts_with('*'));
                let n = ps.len() - usize::from(rest);
                let given = self.given.get(g).copied();
                (
                    n,
                    n - given.unwrap_or(ps.iter().filter(|p| p.2.is_some()).count()),
                    rest,
                )
            }
            Err(n) => BUILTINS
                .iter()
                .find(|b| b.0 == n)
                .map_or((2, 2, false), |b| (b.2, b.1, false)),
        }
    }
    fn widest(&self) -> usize {
        self.tags
            .iter()
            .map(|t| self.shape(t).0 + 3 * usize::from(self.shape(t).2))
            .max()
            .unwrap_or(0)
    }
    fn caller(&mut self, arity: usize) {
        let line = 0;
        let f = self.n(line, "f");
        let t = self.n(line, "t");
        let v = self.c(line, "$tag", vec![f]);
        let mut body = vec![S {
            line,
            k: SK::Assign(vec![t], v),
        }];
        for (tag, what) in self.tags.clone().into_iter().enumerate() {
            let (most, least, rest) = self.shape(&what);
            if arity < least || arity > most && !rest {
                continue;
            }
            let mut args: Vec<E> = (0..arity).map(|k| self.n(line, &format!("a{k}"))).collect();
            let v = match &what {
                Ok(g) => {
                    let caps = self.caps.get(g).map_or(0, BTreeSet::len);
                    let mut all = Vec::new();
                    let cap = |s: &mut Self, k: usize| {
                        let (f, k) = (s.n(line, "f"), s.int(line, k + 1));
                        s.c(line, "$cap", vec![f, k])
                    };
                    for k in 0..caps {
                        all.push(cap(self, k));
                    }
                    all.append(&mut args);
                    if self.stored.contains(g) {
                        for k in arity..most {
                            all.push(cap(self, caps + k - least));
                        }
                    }
                    let name = self.funs[*g].name.clone();
                    self.c(line, &name, all)
                }
                Err(n) => match operator(n) {
                    Some(op) => {
                        let (b, a) = (args.pop().unwrap(), args.pop().unwrap());
                        if matches!(op, "<" | "<=" | ">" | ">=" | "==" | "!=") {
                            self.e(line, K::Cmp(Box::new(a), vec![(op, b)]))
                        } else {
                            self.e(line, K::Bin(op, Box::new(a), Box::new(b)))
                        }
                    }
                    None => self.c(line, n, args),
                },
            };
            let (t, k) = (self.n(line, "t"), self.int(line, tag));
            let c = self.e(line, K::Cmp(Box::new(t), vec![("==", k)]));
            body.push(S {
                line,
                k: SK::If(
                    c,
                    vec![S {
                        line,
                        k: SK::Ret(Some(v)),
                    }],
                    vec![],
                ),
            });
        }
        body.push(S {
            line,
            k: SK::Raise("TypeError!".into()),
        });
        let params = std::iter::once("f".to_owned()).chain((0..arity).map(|k| format!("a{k}")));
        self.add(format!("_f_call{arity}"), params.collect(), body);
    }
    /// `f(*xs)`: by the number of values.
    fn spread(&mut self) {
        let line = 0;
        let mut body = Vec::new();
        for k in 0..=self.widest() {
            let x = self.n(line, "xs");
            let (l, n) = (self.c(line, "len", vec![x]), self.int(line, k));
            let c = self.e(line, K::Cmp(Box::new(l), vec![("==", n)]));
            let mut args = vec![self.n(line, "f")];
            for j in 0..k {
                let (x, j) = (self.n(line, "xs"), self.int(line, j));
                args.push(self.e(line, K::Idx(Box::new(x), Box::new(j))));
            }
            let v = self.c(line, &format!("_f_call{k}"), args);
            body.push(S {
                line,
                k: SK::If(
                    c,
                    vec![S {
                        line,
                        k: SK::Ret(Some(v)),
                    }],
                    vec![],
                ),
            });
        }
        body.push(S {
            line,
            k: SK::Raise("TypeError!".into()),
        });
        self.add("_f_callv".into(), vec!["f".into(), "xs".into()], body);
    }
    fn add(&mut self, name: String, params: Vec<String>, body: Vec<S>) {
        self.funs.push(Fun {
            name,
            line: 0,
            params: params.into_iter().map(|p| (p, None, None)).collect(),
            ret: None,
            body,
            parent: None,
            test: false,
            constant: false,
            memo: None,
        });
    }
}
