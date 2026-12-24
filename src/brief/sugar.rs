//! Rewrites comprehensions, key functions and closures into plain loops and explicit captures.

use super::parse::{Clause, Fun, E, INFINITY, K, S, SK};
use super::regex;
use super::{err, Res};
use std::collections::{BTreeMap, BTreeSet};

pub type Names = BTreeSet<String>;

pub struct Sugar {
    pub ids: usize,
    fresh: usize,
    user: Names,
    /// The defaults of every function's parameters.
    params: BTreeMap<String, Vec<Option<E>>>,
    /// Names that always hold one constant string.
    texts: BTreeMap<String, String>,
    /// Dicts from keys to functions, by variable name.
    tables: BTreeMap<String, Vec<(E, E)>>,
    /// Compiled patterns by variable name: source and flags.
    patterns: BTreeMap<String, (String, String)>,
    groups: BTreeMap<String, usize>,
    /// False inside assignment targets, where a star collects.
    value: bool,
    /// Values carry their own types: keep what static types would only blur.
    dynamic: bool,
    /// Dicts that create missing entries (true) or only read them as 0 (false).
    pub defaults: BTreeMap<String, bool>,
}

const PROCEDURES: [&str; 16] = [
    "$set",
    "move_to_end",
    "append",
    "add",
    "extend",
    "insert",
    "remove",
    "discard",
    "sort",
    "clear",
    "update",
    "reverse",
    "appendleft",
    "$push",
    "print",
    "heapify",
];

impl Sugar {
    pub fn new(ids: usize, funs: &mut [Fun], tables: Vec<(String, E)>, dynamic: bool) -> Res<Self> {
        let mut s = Self {
            ids,
            fresh: 0,
            user: funs.iter().map(|f| f.name.clone()).collect(),
            params: funs
                .iter()
                .map(|f| {
                    (
                        f.name.clone(),
                        f.params.iter().map(|p| p.2.clone()).collect(),
                    )
                })
                .collect(),
            texts: BTreeMap::new(),
            tables: BTreeMap::new(),
            patterns: BTreeMap::new(),
            groups: BTreeMap::new(),
            value: true,
            dynamic,
            defaults: BTreeMap::new(),
        };
        if !dynamic {
            s.find_defaults(funs)?;
        }
        for (n, e) in tables {
            if let K::Dict(kv) = e.k {
                s.tables.insert(n, kv);
            }
        }
        s.find_texts(funs);
        // `P = re.compile(...)` names a constant pattern.
        for f in funs.iter_mut() {
            let mut found = Vec::new();
            if let [S {
                k:
                    SK::Ret(Some(E {
                        k: K::Call(c, xs, ks),
                        line,
                        ..
                    })),
                ..
            }] = f.body.as_slice()
            {
                if c == "re.compile" && f.parent.is_none() {
                    found.push((f.name.clone(), s.pattern(*line, xs, ks)?));
                }
            }
            if !found.is_empty() {
                f.body.clear();
                s.patterns.extend(found);
                continue;
            }
            s.find_patterns(&mut f.body)?;
        }
        Ok(s)
    }
    fn find_texts(&mut self, funs: &[Fun]) {
        let mut times: BTreeMap<String, usize> = BTreeMap::new();
        let mut values: Vec<(String, E)> = Vec::new();
        for f in funs {
            for p in &f.params {
                *times.entry(p.0.clone()).or_default() += 2;
            }
            if let (
                [S {
                    k: SK::Ret(Some(v)),
                    ..
                }],
                true,
            ) = (f.body.as_slice(), f.constant)
            {
                *times.entry(f.name.clone()).or_default() += 1;
                values.push((f.name.clone(), v.clone()));
            }
            // Any other way to set a name counts as a second value.
            loops(&f.body, &mut |s| {
                if let SK::Aug(E { k: K::Name(n), .. }, ..) = &s.k {
                    *times.entry(n.clone()).or_default() += 2;
                }
            });
            visit(&f.body, &mut |e| {
                if let K::Do(ss, _) = &e.k {
                    assigns(ss, &mut |t, _| {
                        let mut names = Names::new();
                        target_names(t, &mut names);
                        names
                            .into_iter()
                            .for_each(|n| *times.entry(n).or_default() += 2);
                    });
                }
            });
            assigns(&f.body, &mut |t, v| {
                let mut names = Names::new();
                target_names(t, &mut names);
                for n in names {
                    *times.entry(n).or_default() += 1;
                }
                if let (K::Name(n), Some(v)) = (&t.k, v) {
                    values.push((n.clone(), v.clone()));
                }
            });
        }
        for (n, v) in values {
            if times[&n] == 1 {
                if let Some(t) = self.constant(&v) {
                    self.texts.insert(n, t);
                }
            }
        }
    }
    /// The value of an expression made of constant strings.
    fn constant(&self, e: &E) -> Option<String> {
        match &e.k {
            K::Str(s) => Some(s.clone()),
            K::Name(n) => self.texts.get(n).cloned(),
            K::Bin("+", a, b) => Some(self.constant(a)? + &self.constant(b)?),
            K::FStr(parts) => parts.iter().try_fold(String::new(), |s, (text, x)| {
                Some(match x {
                    Some((x, spec)) if spec.is_empty() => s + text + &self.constant(x)?,
                    Some(_) => return None,
                    None => s + text,
                })
            }),
            _ => None,
        }
    }
    /// Static types know a `defaultdict` by the name of its only variable. Any wider use fails here,
    /// which sends the program to the dynamic runtime.
    fn find_defaults(&mut self, funs: &[Fun]) -> Res<()> {
        let maker = |e: &E| matches!(&e.k, K::Call(n, ..) if n == "defaultdict" || n == "Counter");
        let wide = |line: u32| err(line, "a defaultdict needs a variable of its own");
        let (mut made, mut kept) = (0, 0);
        let mut plain = Names::new();
        for f in funs {
            plain.extend(f.params.iter().map(|p| p.0.clone()));
            assigns(&f.body, &mut |t, v| match (&t.k, v) {
                (K::Name(n), Some(v)) if maker(v) => {
                    let K::Call(c, xs, _) = &v.k else {
                        unreachable!()
                    };
                    let zero = c == "Counter"
                        || matches!(xs.as_slice(), [] | [E { k: K::Name(_), .. }])
                        || matches!(xs.as_slice(), [E { k: K::Lambda(p, b), .. }] if p.is_empty() && matches!(b.k, K::Int(0)));
                    kept += usize::from(zero);
                    let old = self.defaults.insert(n.clone(), c != "Counter");
                    if old.is_some_and(|o| o != (c != "Counter")) {
                        plain.insert(n.clone());
                    }
                }
                _ => target_names(t, &mut plain),
            });
            visit(&f.body, &mut |e| made += usize::from(maker(e)));
        }
        if made == 0 {
            return Ok(());
        }
        let mut returned = Names::new();
        for f in funs {
            let (mut fine, mut seen, mut calls) = (0, 0, Names::new());
            let known = |e: &E| matches!(&e.k, K::Name(n) if self.defaults.contains_key(n));
            assigns(&f.body, &mut |t, _| fine += usize::from(known(t)));
            visit(&f.body, &mut |e| {
                seen += usize::from(known(e));
                let mut ok = |x: &E| {
                    fine += usize::from(known(x));
                    kept += usize::from(maker(x));
                };
                match &e.k {
                    K::Idx(a, _) => fine += usize::from(known(a)),
                    K::Meth(r, ..) => ok(r),
                    K::Cmp(a, r) => {
                        ok(a);
                        r.iter().for_each(|x| ok(&x.1));
                    }
                    K::Call(n, xs, _)
                        if !self.user.contains(n)
                            && !matches!(n.as_str(), "defaultdict" | "min" | "max") =>
                    {
                        xs.iter().for_each(ok)
                    }
                    K::Call(n, ..) if self.user.contains(n) => {
                        calls.insert(n.clone());
                    }
                    K::Comp(_, _, _, cs) => cs.iter().for_each(|c| {
                        if let Clause::For(_, i) = c {
                            ok(i)
                        }
                    }),
                    K::Un("not", a) => ok(a),
                    _ => {}
                }
            });
            loops(&f.body, &mut |s| match &s.k {
                SK::For(_, i, ..) => fine += usize::from(known(i)),
                SK::Ret(Some(v)) => {
                    let mut hit = 0;
                    match &v.k {
                        K::Tup(xs) => xs.iter().for_each(|x| hit += usize::from(known(x))),
                        _ => hit += usize::from(known(v)),
                    }
                    if maker(v) {
                        kept += 1;
                        hit += 1;
                        fine -= 1;
                    }
                    fine += hit;
                    if hit > 0 {
                        returned.insert(f.name.clone());
                    }
                }
                SK::While(c, ..) | SK::If(c, ..) => fine += usize::from(known(c)),
                _ => {}
            });
            if seen > fine {
                return wide(f.line);
            }
            if !f.test && calls.iter().any(|c| returned.contains(c)) {
                return wide(f.line);
            }
        }
        if made > kept || self.defaults.keys().any(|n| plain.contains(n)) {
            return wide(funs[0].line);
        }
        Ok(())
    }
    pub fn ids(&self) -> usize {
        self.ids
    }
    fn find_patterns(&mut self, ss: &mut [S]) -> Res<()> {
        for x in ss {
            match &mut x.k {
                SK::Assign(
                    ts,
                    E {
                        k: K::Call(c, xs, ks),
                        line,
                        ..
                    },
                ) if c == "re.compile" => {
                    let K::Name(n) = &ts[0].k else {
                        return err(*line, "keep a compiled pattern in a plain variable");
                    };
                    let p = self.pattern(*line, xs, ks)?;
                    self.patterns.insert(n.clone(), p);
                    x.k = SK::Pass;
                }
                SK::For(_, _, a, b) | SK::While(_, a, b) | SK::If(_, a, b) => {
                    self.find_patterns(a)?;
                    self.find_patterns(b)?;
                }
                SK::Try(a, b, c) => {
                    self.find_patterns(a)?;
                    self.find_patterns(b)?;
                    self.find_patterns(c)?;
                }
                _ => {}
            }
        }
        Ok(())
    }
    /// Constant source and flags of a pattern argument.
    fn pattern(&self, line: u32, xs: &[E], ks: &[(String, E)]) -> Res<(String, String)> {
        fn flags(e: &E, out: &mut String) {
            match &e.k {
                K::Name(n) => out.push_str(match n.as_str() {
                    "re.I" | "re.IGNORECASE" => "I",
                    "re.S" | "re.DOTALL" => "S",
                    "re.M" | "re.MULTILINE" => "M",
                    "re.X" | "re.VERBOSE" => "X",
                    _ => "",
                }),
                K::Bin("|", a, b) => {
                    flags(a, out);
                    flags(b, out);
                }
                _ => {}
            }
        }
        if let Some(E { k: K::Name(n), .. }) = xs.first() {
            if let Some(p) = self.patterns.get(n) {
                return Ok(p.clone());
            }
        }
        let Some(p) = xs.first().and_then(|x| self.constant(x)) else {
            return err(line, "a regex must be a constant string");
        };
        let mut f = String::new();
        xs[1..]
            .iter()
            .chain(ks.iter().filter(|k| k.0 == "flags").map(|k| &k.1))
            .for_each(|e| flags(e, &mut f));
        Ok((p, f))
    }
    fn e(&mut self, line: u32, k: K) -> E {
        self.ids += 1;
        E {
            id: self.ids,
            line,
            k,
        }
    }
    fn var(&mut self) -> String {
        self.fresh += 1;
        format!("${}", self.fresh)
    }
    fn n(&mut self, line: u32, v: &str) -> E {
        self.e(line, K::Name(v.to_owned()))
    }
    fn set(&mut self, line: u32, v: &str, x: E) -> S {
        let t = self.n(line, v);
        S {
            line,
            k: SK::Assign(vec![t], x),
        }
    }

    pub fn body(&mut self, f: &mut Fun) -> Res<()> {
        let body = std::mem::take(&mut f.body);
        let mut b = self.stmts(body)?;
        if !f.test && !has_bare_return(&b) && tail(&b) {
            into_return(&mut b);
        }
        if let Some(m) = &f.memo {
            let line = f.line;
            let kv = self.var();
            let ps: Vec<E> = f.params.iter().map(|p| self.n(line, &p.0)).collect();
            let key = if ps.len() == 1 {
                ps.into_iter().next().unwrap()
            } else {
                self.e(line, K::Tup(ps))
            };
            let set = self.set(line, &kv, key);
            let (k1, m1) = (self.n(line, &kv), self.n(line, m));
            let c = self.e(line, K::Cmp(Box::new(k1), vec![("in", m1)]));
            let (k1, m1) = (self.n(line, &kv), self.n(line, m));
            let v = self.e(line, K::Idx(Box::new(m1), Box::new(k1)));
            let known = S {
                line,
                k: SK::If(
                    c,
                    vec![S {
                        line,
                        k: SK::Ret(Some(v)),
                    }],
                    vec![],
                ),
            };
            b = self.remember(b, m, &kv);
            b.splice(0..0, [set, known]);
        }
        f.body = b;
        for p in &mut f.params {
            if let Some(d) = p.2.take() {
                p.2 = Some(self.x(d)?);
            }
        }
        Ok(())
    }

    /// Every `return v` also records v under the arguments.
    fn remember(&mut self, ss: Vec<S>, m: &str, kv: &str) -> Vec<S> {
        ss.into_iter()
            .map(|s| {
                let line = s.line;
                let k = match s.k {
                    SK::Ret(Some(v)) => {
                        let r = self.var();
                        let set = self.set(line, &r, v);
                        let (a, i, v) = (self.n(line, m), self.n(line, kv), self.n(line, &r));
                        let at = self.e(line, K::Idx(Box::new(a), Box::new(i)));
                        let (one, out) = (self.e(line, K::Bool(true)), self.n(line, &r));
                        SK::If(
                            one,
                            vec![
                                set,
                                S {
                                    line,
                                    k: SK::Assign(vec![at], v),
                                },
                                S {
                                    line,
                                    k: SK::Ret(Some(out)),
                                },
                            ],
                            vec![],
                        )
                    }
                    SK::For(t, i, a, b) => {
                        SK::For(t, i, self.remember(a, m, kv), self.remember(b, m, kv))
                    }
                    SK::While(c, a, b) => {
                        SK::While(c, self.remember(a, m, kv), self.remember(b, m, kv))
                    }
                    SK::If(c, a, b) => SK::If(c, self.remember(a, m, kv), self.remember(b, m, kv)),
                    SK::Try(a, b, c) => SK::Try(
                        self.remember(a, m, kv),
                        self.remember(b, m, kv),
                        self.remember(c, m, kv),
                    ),
                    k => k,
                };
                S { line, k }
            })
            .collect()
    }

    fn c(&mut self, line: u32, n: &str, xs: Vec<E>) -> E {
        self.e(line, K::Call(n.into(), xs, vec![]))
    }
    fn m(&mut self, line: u32, r: E, n: &str, xs: Vec<E>) -> E {
        self.e(line, K::Meth(Box::new(r), n.into(), xs, vec![]))
    }
    fn int(&mut self, line: u32, n: i64) -> E {
        self.e(line, K::Int(n))
    }
    fn text(&mut self, line: u32, s: &str) -> E {
        self.e(line, K::Str(s.into()))
    }
    fn again(&mut self, e: &E) -> E {
        let mut e = e.clone();
        self.renumber(&mut e);
        e
    }
    fn block(&mut self, ss: Vec<S>, v: E) -> E {
        let line = v.line;
        self.e(line, K::Do(ss, Box::new(v)))
    }
    /// Replaces x[a:b] by the elements of `v`.
    fn splice(&mut self, line: u32, t: E, v: Option<E>) -> Res<S> {
        let K::Slice(base, ps) = t.k else {
            unreachable!()
        };
        if ps[2].is_some() {
            return err(line, "assigning to a slice with a step is not available");
        }
        let base = self.x(*base)?;
        let mut it = ps.into_iter();
        let (lo, hi) = (it.next().unwrap(), it.next().unwrap());
        let whole = lo.is_none() && hi.is_none();
        let v = match v {
            Some(v) => {
                let v = self.x(v)?;
                self.c(line, "list", vec![v])
            }
            None => self.e(line, K::List(vec![])),
        };
        let new = if whole {
            v
        } else {
            let zero = self.int(line, 0);
            let lo = match lo {
                Some(l) => self.x(l)?,
                None => zero,
            };
            let b = self.again(&base);
            let hi = match hi {
                Some(h) => self.x(h)?,
                None => {
                    let b = self.again(&base);
                    self.c(line, "len", vec![b])
                }
            };
            self.c(line, "$splice", vec![b, lo, hi, v])
        };
        let c = self.m(line, base, "$set", vec![new]);
        Ok(S {
            line,
            k: SK::Expr(c),
        })
    }

    fn stmts(&mut self, ss: Vec<S>) -> Res<Vec<S>> {
        ss.into_iter().map(|s| self.stmt(s)).collect()
    }
    fn stmt(&mut self, s: S) -> Res<S> {
        let line = s.line;
        let k = match s.k {
            // `d.pop(k, None)` for its effect.
            SK::Expr(E {
                k: K::Meth(r, m, mut xs, ks),
                line,
                ..
            }) if m == "pop"
                && ks.is_empty()
                && xs.len() == 2
                && matches!(xs[1].k, K::None | K::Int(_) | K::Str(_)) =>
            {
                let k = self.var();
                xs.pop();
                let v = self.x(xs.pop().unwrap())?;
                self.value = false;
                let r = self.x(*r)?;
                self.value = true;
                let set = self.set(line, &k, v);
                let (r2, k1, k2) = (self.again(&r), self.n(line, &k), self.n(line, &k));
                let has = self.e(line, K::Cmp(Box::new(k1), vec![("in", r2)]));
                let at = self.e(line, K::Idx(Box::new(r), Box::new(k2)));
                let one = self.e(line, K::Bool(true));
                let cut = S {
                    line,
                    k: SK::If(
                        has,
                        vec![S {
                            line,
                            k: SK::Del(at),
                        }],
                        vec![],
                    ),
                };
                SK::If(one, vec![set, cut], vec![])
            }
            SK::Expr(e) => SK::Expr(self.x(e)?),
            // `a = b = []` is one object.
            SK::Assign(ts, v)
                if ts.len() > 1
                    && !matches!(
                        v.k,
                        K::Int(_) | K::Str(_) | K::Bool(_) | K::None | K::Name(_)
                    ) =>
            {
                let t = self.var();
                let v = self.x(v)?;
                let mut ss = vec![self.set(line, &t, v)];
                for to in ts {
                    let v = self.n(line, &t);
                    ss.push(self.stmt(S {
                        line,
                        k: SK::Assign(vec![to], v),
                    })?);
                }
                let one = self.e(line, K::Bool(true));
                SK::If(one, ss, vec![])
            }
            SK::Assign(mut ts, v) if ts.len() == 1 && matches!(ts[0].k, K::Slice(..)) => {
                return self.splice(line, ts.pop().unwrap(), Some(v))
            }
            SK::Del(e) if matches!(e.k, K::Slice(..)) => return self.splice(line, e, None),
            SK::Assign(ts, v) => {
                let v = self.x(v)?;
                {
                    self.value = false;
                    let ts = ts.into_iter().map(|t| self.x(t)).collect::<Res<_>>()?;
                    self.value = true;
                    SK::Assign(ts, v)
                }
            }
            SK::Note(e, a) => SK::Note(self.x(e)?, a),
            SK::Aug(_, "/", _) => return err(line, "'/' makes a float: use //"),
            SK::Aug(t, o, v) => {
                self.value = false;
                let t = self.x(t)?;
                self.value = true;
                SK::Aug(t, o, self.x(v)?)
            }
            SK::For(t, i, b, e) => {
                self.value = false;
                let t = self.x(t)?;
                self.value = true;
                SK::For(t, self.x(i)?, self.stmts(b)?, self.stmts(e)?)
            }
            SK::While(c, b, e) => SK::While(self.x(c)?, self.stmts(b)?, self.stmts(e)?),
            SK::If(c, a, b) => SK::If(self.x(c)?, self.stmts(a)?, self.stmts(b)?),
            SK::Ret(v) => SK::Ret(v.map(|v| self.x(v)).transpose()?),
            SK::Assert(c) => SK::Assert(self.x(c)?),
            SK::Try(b, h, e) => SK::Try(self.stmts(b)?, self.stmts(h)?, self.stmts(e)?),
            SK::Del(e) => SK::Del(self.x(e)?),
            other => other,
        };
        Ok(S { line, k })
    }

    fn bx(&mut self, e: Box<E>) -> Res<Box<E>> {
        Ok(Box::new(self.x(*e)?))
    }
    fn xs(&mut self, es: Vec<E>) -> Res<Vec<E>> {
        es.into_iter().map(|e| self.x(e)).collect()
    }

    /// A format such as `08b` or `+,`: the digits come from a call, the padding stays a format.
    fn spec(&mut self, v: E, spec: String) -> Res<(E, String)> {
        let line = v.line;
        let mut v = self.x(v)?;
        // `.3` keeps the first characters of a text.
        if let Some((rest, most)) = spec.trim_end_matches('s').split_once('.') {
            if let Ok(most) = most.parse::<i64>() {
                let most = self.int(line, most);
                let v = self.e(line, K::Slice(Box::new(v), vec![None, Some(most), None]));
                return Ok((v, rest.to_owned()));
            }
        }
        let cs: Vec<char> = spec.chars().collect();
        let mut i = if cs.len() > 1 && matches!(cs[1], '<' | '>' | '^') {
            2
        } else {
            usize::from(matches!(cs.first(), Some('<' | '>' | '^')))
        };
        let align: String = cs[..i].iter().collect();
        let (mut flags, mut width) = (String::new(), String::new());
        while i < cs.len() {
            match cs[i] {
                '+' | ' ' | '#' | ',' | '_' | 'b' | 'o' | 'x' | 'X' => flags.push(cs[i]),
                '0'..='9' | '{' | '}' => width.push(cs[i]),
                'd' if i + 1 == cs.len() => {}
                _ => return Ok((v, spec)),
            }
            i += 1;
        }
        if flags.is_empty() && !(align.is_empty() && width == "0{}") {
            return Ok((v, spec));
        }
        let mut wide = None;
        if let K::Call(n, xs, _) = &mut v.k {
            if n == "$width" {
                wide = xs.pop();
                let x = xs.pop().unwrap();
                v = x;
            }
        }
        let f = self.text(line, &flags);
        v = self.c(line, "$num", vec![v, f]);
        if width.is_empty() {
            return Ok((v, String::new()));
        }
        if width.starts_with('0') && align.is_empty() {
            let w = match (wide, width.parse::<i64>()) {
                (Some(w), _) => w,
                (None, Ok(w)) => self.int(line, w),
                _ => return err(line, "this width is not a number"),
            };
            return Ok((self.m(line, v, "zfill", vec![w]), String::new()));
        }
        if let Some(w) = wide {
            v = self.c(line, "$width", vec![v, w]);
        }
        Ok((
            v,
            format!("{}{width}", if align.is_empty() { ">" } else { &align }),
        ))
    }

    fn x(&mut self, e: E) -> Res<E> {
        let (id, line) = (e.id, e.line);
        let k = match e.k {
            // A table of functions as a value: its keys.
            K::Name(n) if self.tables.contains_key(&n) => {
                let ks: Vec<E> = self.tables[&n].iter().map(|x| x.0.clone()).collect();
                K::List(ks.iter().map(|k| self.again(k)).collect())
            }
            K::FStr(ps) => K::FStr(
                ps.into_iter()
                    .map(|(t, v)| Ok((t, v.map(|(v, s)| self.spec(v, s)).transpose()?)))
                    .collect::<Res<_>>()?,
            ),
            K::Tup(xs)
                if self.value && self.dynamic && xs.iter().any(|x| matches!(x.k, K::Star(_))) =>
            {
                let l = self.e(line, K::List(xs));
                let l = self.x(l)?;
                return Ok(self.c(line, "tuple", vec![l]));
            }
            K::Tup(xs) if self.value && xs.iter().any(|x| matches!(x.k, K::Star(_))) => {
                // A starred tuple keeps the length of its parts.
                let mut acc: Option<E> = None;
                for x in xs {
                    let part = if let K::Star(i) = x.k {
                        self.x(*i)?
                    } else {
                        let v = self.x(x)?;
                        self.c(line, "$one", vec![v])
                    };
                    acc = Some(match acc {
                        None => part,
                        Some(a) => self.e(line, K::Bin("+", Box::new(a), Box::new(part))),
                    });
                }
                let acc = acc.unwrap();
                return Ok(self.c(line, "$tuple", vec![acc]));
            }
            K::Tup(xs) => {
                let xs = self.xs(xs)?;
                if xs.len() < 2 && !self.dynamic && !xs.iter().any(|x| matches!(x.k, K::Star(_))) {
                    K::List(xs)
                } else {
                    K::Tup(xs)
                }
            }
            K::Set(xs) if xs.iter().any(|x| matches!(x.k, K::Star(_))) => {
                let l = self.e(line, K::List(xs));
                return self.call(line, "set".into(), vec![l], vec![]);
            }
            K::Dict(kv) if kv.iter().any(|x| matches!(x.0.k, K::Star(_))) => {
                let r = self.var();
                let z = self.e(line, K::Dict(vec![]));
                let mut ss = vec![self.set(line, &r, z)];
                for (k, v) in kv {
                    let d = self.n(line, &r);
                    if let K::Star(k) = k.k {
                        let k = self.x(*k)?;
                        let c = self.m(line, d, "update", vec![k]);
                        ss.push(S {
                            line,
                            k: SK::Expr(c),
                        });
                    } else {
                        let k = self.x(k)?;
                        let at = self.e(line, K::Idx(Box::new(d), Box::new(k)));
                        ss.push(S {
                            line,
                            k: SK::Assign(vec![at], self.x(v)?),
                        });
                    }
                }
                let v = self.n(line, &r);
                return Ok(self.block(ss, v));
            }
            K::List(xs) if xs.iter().any(|x| matches!(x.k, K::Star(_))) => {
                let mut acc: Option<E> = None;
                let mut run = Vec::new();
                let mut segs = Vec::new();
                for x in xs {
                    if let K::Star(i) = x.k {
                        if !run.is_empty() {
                            let r = std::mem::take(&mut run);
                            segs.push(self.e(line, K::List(r)));
                        }
                        let i = self.x(*i)?;
                        segs.push(self.e(line, K::Call("list".into(), vec![i], vec![])));
                    } else {
                        run.push(self.x(x)?);
                    }
                }
                if !run.is_empty() {
                    segs.push(self.e(line, K::List(run)));
                }
                for s in segs {
                    acc = Some(match acc {
                        None => s,
                        Some(a) => self.e(line, K::Bin("+", Box::new(a), Box::new(s))),
                    });
                }
                return Ok(acc.unwrap());
            }
            K::List(xs) => K::List(self.xs(xs)?),
            K::Set(xs) => K::Set(self.xs(xs)?),
            K::Dict(kv) => K::Dict(
                kv.into_iter()
                    .map(|(a, b)| Ok((self.x(a)?, self.x(b)?)))
                    .collect::<Res<_>>()?,
            ),
            K::Bin("%", a, b) if matches!(a.k, K::Str(_)) => {
                let K::Str(f) = &a.k else { unreachable!() };
                let want = f.replace("%%", "").matches('%').count();
                let args = match b.k {
                    K::Tup(xs) if !xs.iter().any(|x| matches!(x.k, K::Star(_))) => xs,
                    _ if want == 1 && !matches!(b.k, K::Tup(_)) => vec![*b],
                    // The values are in a tuple that is only known at run time.
                    _ => {
                        let v = self.var();
                        let b = self.x(*b)?;
                        let ss = vec![self.set(line, &v, b)];
                        let args = (0..want).map(|i| {
                            let (a, i) = (self.n(line, &v), self.int(line, i as i64));
                            self.e(line, K::Idx(Box::new(a), Box::new(i)))
                        });
                        let args = args.collect();
                        let s = self.percent(line, f, args)?;
                        return Ok(self.block(ss, s));
                    }
                };
                return self.percent(line, f, args);
            }
            K::Bin("/", ..) => return err(line, "'/' makes a float: use //"),
            // `x + (y,)`: one more part, for lists and tuples alike.
            K::Bin("+", a, b) if !self.dynamic && matches!(&b.k, K::Tup(xs) if xs.len() == 1) => {
                let K::Tup(mut xs) = b.k else { unreachable!() };
                let a = self.bx(a)?;
                let v = self.x(xs.pop().unwrap())?;
                K::Bin("+", a, Box::new(self.c(line, "$one", vec![v])))
            }
            // `type(x) == type(y)`
            K::Cmp(a, r)
                if r.len() == 1
                    && matches!(r[0].0, "==" | "!=" | "is" | "is not")
                    && [&*a, &r[0].1].iter().all(
                        |e| matches!(&e.k, K::Call(n, xs, _) if n == "type" && xs.len() == 1),
                    ) =>
            {
                let (o, b) = r.into_iter().next().unwrap();
                let mut name = |e: E| {
                    let K::Call(_, mut xs, _) = e.k else {
                        unreachable!()
                    };
                    self.call(line, "$tname".into(), vec![xs.pop().unwrap()], vec![])
                };
                let (a, b) = (name(*a)?, name(b)?);
                let o = if o.ends_with("not") || o == "!=" {
                    "!="
                } else {
                    "=="
                };
                K::Cmp(Box::new(a), vec![(o, b)])
            }
            // `type(x) == int`: the exact type.
            K::Cmp(a, r)
                if r.len() == 1
                    && matches!(&a.k, K::Call(n, xs, _) if n == "type" && xs.len() == 1)
                    && match &r[0].1.k {
                        K::Tup(ts) | K::List(ts) | K::Set(ts) => ts.iter().all(is_type),
                        _ => is_type(&r[0].1),
                    } =>
            {
                let K::Call(_, mut xs, _) = a.k else {
                    unreachable!()
                };
                let (o, t) = r.into_iter().next().unwrap();
                let mut names = "!".to_owned();
                for t in if let K::Tup(ts) | K::List(ts) | K::Set(ts) = t.k {
                    ts
                } else {
                    vec![t]
                } {
                    let known = match &t.k {
                        K::Call(f, xs, _) if f == "$type" => match &xs[0].k {
                            K::Str(n) => Some(n),
                            _ => None,
                        },
                        _ => None,
                    };
                    let Some(n) = known else {
                        return err(line, "type() compares with a built-in type");
                    };
                    names = format!("{names} {n}");
                }
                let v = self.x(xs.pop().unwrap())?;
                let t = self.text(line, &names);
                let c = self.c(line, "$is", vec![v, t]);
                return Ok(if matches!(o, "==" | "in" | "is") {
                    c
                } else {
                    self.e(line, K::Un("not", Box::new(c)))
                });
            }
            K::Bin(o @ ("-" | "&" | "|" | "^"), a, b) => {
                K::Bin(o, Box::new(self.keyset(*a)?), Box::new(self.keyset(*b)?))
            }
            K::Bin(o, a, b) => K::Bin(o, self.bx(a)?, self.bx(b)?),
            K::Un(o, a) => K::Un(o, self.bx(a)?),
            K::Cmp(a, r) => {
                let a = Box::new(self.keyset(*a)?);
                let mut out = Vec::new();
                for (o, b) in r {
                    let keys = if let K::Name(n) = &b.k {
                        self.tables
                            .get(n)
                            .map(|t| t.iter().map(|x| x.0.clone()).collect::<Vec<_>>())
                    } else {
                        None
                    };
                    let b = match keys {
                        Some(ks) => {
                            let ks = ks.iter().map(|k| self.again(k)).collect();
                            self.e(line, K::List(ks))
                        }
                        None if matches!(o, "in" | "not in") => self.x(b)?,
                        None => self.keyset(b)?,
                    };
                    out.push((o, b));
                }
                K::Cmp(a, out)
            }
            K::And(a, b) => K::And(self.bx(a)?, self.bx(b)?),
            K::Or(a, b) => K::Or(self.bx(a)?, self.bx(b)?),
            K::If(c, a, b) => K::If(self.bx(c)?, self.bx(a)?, self.bx(b)?),
            K::Catch(a, b) => K::Catch(self.bx(a)?, self.bx(b)?),
            K::Star(a) => K::Star(self.bx(a)?),
            // Reading a default dict: a Counter answers 0, a defaultdict stores the new entry.
            K::Idx(a, i)
                if self.value && matches!(&a.k, K::Name(n) if self.defaults.contains_key(n)) =>
            {
                let K::Name(n) = &a.k else { unreachable!() };
                let i = self.x(*i)?;
                if !self.defaults[n] {
                    let z = self.int(line, 0);
                    return Ok(self.m(line, *a, "get", vec![i, z]));
                }
                let kv = self.var();
                let set = self.set(line, &kv, i);
                let (d, k, k2) = (self.again(&a), self.n(line, &kv), self.n(line, &kv));
                let fill = self.m(line, d, "$fill", vec![k]);
                let at = self.e(line, K::Idx(a, Box::new(k2)));
                return Ok(self.block(
                    vec![
                        set,
                        S {
                            line,
                            k: SK::Expr(fill),
                        },
                    ],
                    at,
                ));
            }
            K::Idx(a, i) => {
                let a = self.bx(a)?;
                let old = std::mem::replace(&mut self.value, true);
                let i = self.bx(i)?;
                self.value = old;
                K::Idx(a, i)
            }
            K::Slice(a, ps) => K::Slice(
                self.bx(a)?,
                ps.into_iter()
                    .map(|p| p.map(|p| self.x(p)).transpose())
                    .collect::<Res<_>>()?,
            ),
            K::Do(ss, v) => K::Do(self.stmts(ss)?, self.bx(v)?),
            K::Comp(kind, elt, val, cs) => return self.comp(line, kind, *elt, val.map(|v| *v), cs),
            K::Call(n, xs, ks) if !self.user.contains(&n) => return self.call(line, n, xs, ks),
            // `f(*t)` spreads t over the parameters of f.
            K::Call(n, xs, ks) if ks.is_empty() && xs.iter().any(|x| matches!(x.k, K::Star(_))) => {
                let mut xs = xs;
                let at = xs.iter().position(|x| matches!(x.k, K::Star(_)));
                let t = if at == Some(xs.len() - 1) {
                    let K::Star(t) = xs.pop().unwrap().k else {
                        unreachable!()
                    };
                    *t
                } else {
                    let l = xs.split_off(at.unwrap());
                    self.e(line, K::List(l))
                };
                let t = self.x(t)?;
                let v = self.var();
                let mut ss = vec![self.set(line, &v, t)];
                let mut args = self.xs(xs)?;
                let own = args.len();
                let defaults = self.params[&n].get(own..).unwrap_or(&[]).to_vec();
                let need = defaults.iter().filter(|d| d.is_none()).count();
                let len = |s: &mut Self| {
                    let l = s.n(line, &v);
                    s.c(line, "len", vec![l])
                };
                // The wrong number of arguments.
                for (op, k) in [(">", defaults.len()), ("<", need)] {
                    let (l, k) = (len(self), self.int(line, k as i64));
                    let c = self.e(line, K::Cmp(Box::new(l), vec![(op, k)]));
                    let k = SK::Raise("TypeError!".into());
                    ss.push(S {
                        line,
                        k: SK::If(c, vec![S { line, k }], vec![]),
                    });
                }
                for (i, d) in defaults.into_iter().enumerate() {
                    let (a, j) = (self.n(line, &v), self.int(line, i as i64));
                    let mut x = self.e(line, K::Idx(Box::new(a), Box::new(j)));
                    if let Some(d) = d {
                        let d = self.again(&d);
                        let (l, j, d) = (len(self), self.int(line, i as i64), self.x(d)?);
                        let c = self.e(line, K::Cmp(Box::new(l), vec![(">", j)]));
                        x = self.e(line, K::If(Box::new(c), Box::new(x), Box::new(d)));
                    }
                    args.push(x);
                }
                let c = self.e(line, K::Call(n, args, vec![]));
                return Ok(self.block(ss, c));
            }
            K::Call(n, xs, ks) => K::Call(
                n,
                self.xs(xs)?,
                ks.into_iter()
                    .map(|(k, v)| Ok((k, self.x(v)?)))
                    .collect::<Res<_>>()?,
            ),
            K::Meth(r, m, xs, ks) => return self.meth(line, *r, m, xs, ks),
            K::Lambda(..) => {
                return err(
                    line,
                    "a lambda is only allowed as key= or in map and filter",
                )
            }
            other => other,
        };
        Ok(E { id, line, k })
    }

    fn comp(&mut self, line: u32, kind: char, elt: E, val: Option<E>, cs: Vec<Clause>) -> Res<E> {
        let r = self.var();
        let init = self.e(
            line,
            match kind {
                'd' => K::Dict(vec![]),
                's' => K::Set(vec![]),
                _ => K::List(vec![]),
            },
        );
        let mut ss = vec![self.set(line, &r, init)];
        let (mut parts, cs) = self.localize(vec![Some(elt), val], cs)?;
        let val = parts.pop().unwrap();
        let elt = parts.pop().unwrap().unwrap();
        let acc = self.n(line, &r);
        let inner = if let Some(v) = val {
            let at = self.e(line, K::Idx(Box::new(acc), Box::new(elt)));
            S {
                line,
                k: SK::Assign(vec![at], v),
            }
        } else {
            let m = if kind == 's' { "add" } else { "append" };
            let c = self.e(line, K::Meth(Box::new(acc), m.into(), vec![elt], vec![]));
            S {
                line,
                k: SK::Expr(c),
            }
        };
        ss.extend(self.nest(line, cs, vec![inner], None));
        let out = self.n(line, &r);
        Ok(self.e(line, K::Do(ss, Box::new(out))))
    }

    /// Gives comprehension variables private names, then rewrites every part.
    fn localize(
        &mut self,
        parts: Vec<Option<E>>,
        cs: Vec<Clause>,
    ) -> Res<(Vec<Option<E>>, Vec<Clause>)> {
        let mut map = BTreeMap::new();
        let mut out = Vec::new();
        for c in cs {
            out.push(match c {
                Clause::For(mut t, mut it) => {
                    rename(&mut it, &map);
                    let it = self.x(it)?;
                    let mut names = Names::new();
                    target_names(&t, &mut names);
                    for n in names {
                        let v = self.var();
                        map.insert(n, v);
                    }
                    rename(&mut t, &map);
                    let old = std::mem::replace(&mut self.value, false);
                    let t = self.x(t)?;
                    self.value = old;
                    Clause::For(t, it)
                }
                Clause::If(mut c) => {
                    rename(&mut c, &map);
                    Clause::If(self.x(c)?)
                }
            });
        }
        let parts = parts
            .into_iter()
            .map(|p| {
                p.map(|mut p| {
                    rename(&mut p, &map);
                    self.x(p)
                })
                .transpose()
            })
            .collect::<Res<_>>()?;
        Ok((parts, out))
    }

    fn nest(&mut self, line: u32, cs: Vec<Clause>, inner: Vec<S>, stop: Option<&str>) -> Vec<S> {
        let mut body = inner;
        let mut depth = 0;
        for c in cs.into_iter().rev() {
            body = match c {
                Clause::If(c) => vec![S {
                    line,
                    k: SK::If(c, body, vec![]),
                }],
                Clause::For(t, it) => {
                    if let (Some(v), true) = (stop, depth > 0) {
                        let c = self.n(line, v);
                        body.push(S {
                            line,
                            k: SK::If(c, vec![S { line, k: SK::Break }], vec![]),
                        });
                    }
                    depth += 1;
                    vec![S {
                        line,
                        k: SK::For(t, it, body, vec![]),
                    }]
                }
            };
        }
        body
    }

    /// Runs `body` on every element, without building a list for a generator.
    fn each(
        &mut self,
        line: u32,
        arg: E,
        stop: Option<&str>,
        body: impl FnOnce(&mut Self, E) -> Res<Vec<S>>,
    ) -> Res<Vec<S>> {
        if let K::Comp('g' | 'l', elt, None, cs) = arg.k {
            let (mut parts, cs) = self.localize(vec![Some(*elt)], cs)?;
            let inner = body(self, parts.pop().unwrap().unwrap())?;
            return Ok(self.nest(line, cs, inner, stop));
        }
        let arg = self.x(arg)?;
        let t = self.var();
        let (tn, item) = (self.n(line, &t), self.n(line, &t));
        let b = body(self, item)?;
        Ok(vec![S {
            line,
            k: SK::For(tn, arg, b, vec![]),
        }])
    }

    /// Applies a lambda, or a function given by name, to an argument that is already rewritten.
    /// `d.keys()` and `d.items()` compare and combine as sets.
    fn keyset(&mut self, e: E) -> Res<E> {
        if matches!(&e.k, K::Meth(_, m, xs, _) if matches!(m.as_str(), "keys" | "items") && xs.is_empty())
        {
            return self.call(e.line, "set".into(), vec![e], vec![]);
        }
        self.x(e)
    }
    fn apply(&mut self, line: u32, f: &E, args: Vec<E>) -> Res<E> {
        match &f.k {
            K::Lambda(ps, body) => {
                if ps.len() != args.len() {
                    return err(line, "wrong number of lambda parameters");
                }
                let mut map = BTreeMap::new();
                let mut ss = Vec::new();
                for (p, a) in ps.iter().zip(args) {
                    let v = self.var();
                    ss.push(self.set(line, &v, a));
                    map.insert(p.clone(), v);
                }
                let mut b = (**body).clone();
                self.renumber(&mut b);
                rename(&mut b, &map);
                let b = self.x(b)?;
                Ok(self.e(line, K::Do(ss, Box::new(b))))
            }
            K::Name(n) if n.starts_with("operator.") => {
                let mut a = args.into_iter();
                let (x, y) = (a.next().unwrap(), a.next());
                let (Some(op), Some(y)) = (operator(n), y) else {
                    return err(line, format!("'{n}' is not available"));
                };
                Ok(if matches!(op, "<" | "<=" | ">" | ">=" | "==" | "!=") {
                    self.e(line, K::Cmp(Box::new(x), vec![(op, y)]))
                } else {
                    self.e(line, K::Bin(op, Box::new(x), Box::new(y)))
                })
            }
            K::Name(n) => {
                let c = self.e(line, K::Call(n.clone(), args, vec![]));
                if self.user.contains(n) {
                    return Ok(c);
                }
                self.x(c)
            }
            _ => err(line, "expected a lambda or a function name"),
        }
    }
    fn renumber(&mut self, e: &mut E) {
        let mut ids = self.ids;
        walk_mut(e, &mut |x| {
            ids += 1;
            x.id = ids;
        });
        self.ids = ids;
    }

    fn unordered(&mut self, a: E) -> E {
        let line = a.line;
        if let K::Comp(kind, elt, val, cs) = a.k {
            let cs = cs
                .into_iter()
                .map(|c| match c {
                    Clause::For(t, i) => Clause::For(t, self.unordered(i)),
                    c => c,
                })
                .collect();
            return E {
                k: K::Comp(kind, elt, val, cs),
                ..a
            };
        }
        if matches!(a.k, K::Star(_)) {
            return a;
        }
        self.e(line, K::Call("$any".into(), vec![a], vec![]))
    }

    /// Keyword arguments of the library that have a position get it. The others must be known here:
    /// one that is overlooked would change the meaning without a word.
    fn keywords(&self, line: u32, n: &str, xs: &mut Vec<E>, ks: &mut Vec<(String, E)>) -> Res<()> {
        const PLACES: [(&str, &str, usize); 21] = [
            ("sum", "start", 1),
            ("int", "base", 1),
            ("str", "object", 0),
            ("pow", "mod", 2),
            ("accumulate", "func", 1),
            ("permutations", "r", 1),
            ("combinations", "r", 1),
            ("combinations_with_replacement", "r", 1),
            ("repeat", "times", 1),
            ("enumerate", "start", 1),
            ("count", "start", 0),
            ("count", "step", 1),
            ("expandtabs", "tabsize", 0),
            ("replace", "count", 2),
            ("splitlines", "keepends", 0),
            ("round", "ndigits", 1),
            ("encode", "encoding", 0),
            ("split", "sep", 0),
            ("rsplit", "sep", 0),
            ("split", "maxsplit", 1),
            ("rsplit", "maxsplit", 1),
        ];
        for (_, k, at) in PLACES.iter().filter(|p| p.0 == n) {
            let Some(i) = ks.iter().position(|x| x.0 == *k) else {
                continue;
            };
            if xs.len() == *at {
                xs.push(ks.remove(i).1);
            } else if xs.is_empty() && *k == "maxsplit" {
                let none = K::None;
                xs.push(E {
                    id: 0,
                    line,
                    k: none,
                });
                xs.push(ks.remove(i).1);
            }
        }
        let known: &[&str] = match n {
            "sorted" | "sort" => &["key", "reverse"],
            "min" | "max" => &["key", "default"],
            "nlargest" | "nsmallest" | "groupby" => &["key"],
            "product" => &["repeat"],
            "zip_longest" => &["fillvalue"],
            "accumulate" => &["initial"],
            "popitem" => &["last"],
            "dict" | "OrderedDict" | "format" | "update" => return Ok(()),
            _ if n.starts_with('$') || n.contains('.') && n != "csv.reader" => return Ok(()),
            _ => &[],
        };
        match ks.iter().find(|k| !known.contains(&k.0.as_str())) {
            Some((k, _)) => err(line, format!("{n}() has no '{k}=' here")),
            None => Ok(()),
        }
    }
    fn call(&mut self, line: u32, n: String, mut xs: Vec<E>, mut ks: Vec<(String, E)>) -> Res<E> {
        self.keywords(line, &n, &mut xs, &mut ks)?;
        let kw = |ks: &mut Vec<(String, E)>, k: &str| {
            ks.iter().position(|x| x.0 == k).map(|i| ks.remove(i).1)
        };
        let r = self.var();
        let out = |s: &mut Self, ss: Vec<S>, r: &str| {
            let v = s.n(line, r);
            Ok(s.e(line, K::Do(ss, Box::new(v))))
        };
        // These cannot tell in what order a dict was walked.
        if matches!(
            (n.as_str(), xs.len()),
            (
                "sum" | "any" | "all" | "set" | "frozenset" | "min" | "max",
                1
            )
        ) && ks.is_empty()
            || n == "sorted" && !ks.iter().any(|k| k.0 == "key")
        {
            if let Some(a) = xs.pop() {
                xs.insert(0, self.unordered(a));
            }
        }
        if n == "accumulate" && !xs.is_empty() {
            if let Some(i) = kw(&mut ks, "initial") {
                let first = self.e(line, K::List(vec![i]));
                let all = vec![first, xs.remove(0)];
                xs.insert(0, self.e(line, K::Call("chain".into(), all, vec![])));
            }
        }
        match (n.as_str(), xs.len()) {
            ("sum", 1 | 2) => {
                let start = if xs.len() == 2 {
                    self.x(xs.pop().unwrap())?
                } else {
                    self.e(line, K::Int(0))
                };
                let mut ss = vec![self.set(line, &r, start)];
                ss.extend(self.each(line, xs.pop().unwrap(), None, |s, item| {
                    let t = s.n(line, &r);
                    Ok(vec![S {
                        line,
                        k: SK::Aug(t, "+", item),
                    }])
                })?);
                out(self, ss, &r)
            }
            ("any" | "all", 1) => {
                let all = n == "all";
                let init = self.e(line, K::Bool(all));
                let mut ss = vec![self.set(line, &r, init)];
                let flag = self.var();
                let f0 = self.e(line, K::Bool(false));
                ss.push(self.set(line, &flag, f0));
                ss.extend(self.each(line, xs.pop().unwrap(), Some(&flag), |s, item| {
                    let c = if all {
                        s.e(line, K::Un("not", Box::new(item)))
                    } else {
                        item
                    };
                    let v = s.e(line, K::Bool(!all));
                    let t = s.e(line, K::Bool(true));
                    let hit = vec![
                        s.set(line, &r, v),
                        s.set(line, &flag, t),
                        S { line, k: SK::Break },
                    ];
                    Ok(vec![S {
                        line,
                        k: SK::If(c, hit, vec![]),
                    }])
                })?);
                out(self, ss, &r)
            }
            ("next", 1 | 2) if matches!(&xs[0].k, K::Call(c, ..) if c == "iter") => {
                let K::Call(_, mut inner, _) = xs.remove(0).k else {
                    unreachable!()
                };
                let a = self.x(inner.remove(0))?;
                xs.insert(0, a);
                // Any call form is walked for its first element only.
                let a = xs.remove(0);
                let a = self.e(
                    line,
                    K::Comp(
                        'g',
                        Box::new(E {
                            id: 0,
                            line,
                            k: K::Name("$it".into()),
                        }),
                        None,
                        vec![Clause::For(
                            E {
                                id: 0,
                                line,
                                k: K::Name("$it".into()),
                            },
                            a,
                        )],
                    ),
                );
                xs.insert(0, a);
                self.call(line, n, xs, ks)
            }
            ("next", 1 | 2) if !self.dynamic && !matches!(xs[0].k, K::Comp(..) | K::Call(..)) => {
                err(line, "an iterator needs types at run time")
            }
            ("next", 1 | 2) if !matches!(xs[0].k, K::Comp(..) | K::Call(..)) => {
                let dflt = if xs.len() == 2 {
                    Some(self.x(xs.pop().unwrap())?)
                } else {
                    None
                };
                let it = xs.pop().unwrap();
                let (var, it) = (self.var(), self.x(it)?);
                let set = self.set(line, &var, it);
                let (a, b) = (self.n(line, &var), self.n(line, &var));
                let more = self.c(line, "$more", vec![a]);
                let v = self.c(line, "$next", vec![b]);
                Ok(match dflt {
                    Some(d) => {
                        let v = self.e(line, K::If(Box::new(more), Box::new(v), Box::new(d)));
                        self.block(vec![set], v)
                    }
                    None => {
                        let gone = self.e(line, K::Un("not", Box::new(more)));
                        let stop = S {
                            line,
                            k: SK::Raise("StopIteration!".into()),
                        };
                        self.block(
                            vec![
                                set,
                                S {
                                    line,
                                    k: SK::If(gone, vec![stop], vec![]),
                                },
                            ],
                            v,
                        )
                    }
                })
            }
            ("next", 1 | 2) => {
                let dflt = if xs.len() == 2 {
                    Some(self.x(xs.pop().unwrap())?)
                } else {
                    None
                };
                let flag = self.var();
                let f0 = self.e(line, K::Bool(false));
                let mut ss = vec![self.set(line, &flag, f0)];
                ss.extend(self.each(line, xs.pop().unwrap(), Some(&flag), |s, item| {
                    let t = s.e(line, K::Bool(true));
                    Ok(vec![
                        s.set(line, &r, item),
                        s.set(line, &flag, t),
                        S { line, k: SK::Break },
                    ])
                })?);
                let c = self.n(line, &flag);
                let miss = match dflt {
                    Some(d) => self.set(line, &r, d),
                    None => S {
                        line,
                        k: SK::Raise("StopIteration!".into()),
                    },
                };
                ss.push(S {
                    line,
                    k: SK::If(c, vec![S { line, k: SK::Pass }], vec![miss]),
                });
                out(self, ss, &r)
            }
            ("min" | "max", 1) if matches!(xs[0].k, K::Star(_)) => {
                let K::Star(x) = xs.pop().unwrap().k else {
                    unreachable!()
                };
                self.call(line, n, vec![*x], ks)
            }
            ("min" | "max", c) if c >= 1 => {
                let key = kw(&mut ks, "key");
                let dflt = kw(&mut ks, "default").map(|d| self.x(d)).transpose()?;
                if c > 1 && key.is_none() && !xs.iter().any(|x| matches!(x.k, K::Star(_))) {
                    let xs = self.xs(xs)?;
                    return Ok(self.e(line, K::Call(n, xs, vec![])));
                }
                let arg = if c > 1 {
                    self.e(line, K::List(xs))
                } else {
                    xs.pop().unwrap()
                };
                let (flag, best) = (self.var(), self.var());
                let f0 = self.e(line, K::Bool(false));
                let mut ss = vec![self.set(line, &flag, f0)];
                let op = if n == "min" { "<" } else { ">" };
                let (r1, b1) = (r.clone(), if key.is_some() { best } else { r.clone() });
                ss.extend(self.each(line, arg, None, |s, item| {
                    let t = s.var();
                    let mut b = vec![s.set(line, &t, item)];
                    let kv = if let Some(f) = &key {
                        let kn = s.var();
                        let a = s.n(line, &t);
                        let v = s.apply(line, f, vec![a])?;
                        b.push(s.set(line, &kn, v));
                        kn
                    } else {
                        t.clone()
                    };
                    let fl = s.n(line, &flag);
                    let first = s.e(line, K::Un("not", Box::new(fl)));
                    let (a, z) = (s.n(line, &kv), s.n(line, &b1));
                    let less = s.e(line, K::Cmp(Box::new(a), vec![(op, z)]));
                    let c = s.e(line, K::Or(Box::new(first), Box::new(less)));
                    let (tv, yes) = (s.n(line, &t), s.e(line, K::Bool(true)));
                    let mut hit = vec![s.set(line, &r1, tv), s.set(line, &flag, yes)];
                    if key.is_some() {
                        let kv = s.n(line, &kv);
                        hit.push(s.set(line, &b1, kv));
                    }
                    b.push(S {
                        line,
                        k: SK::If(c, hit, vec![]),
                    });
                    Ok(b)
                })?);
                let c = self.n(line, &flag);
                let miss = match dflt {
                    Some(d) => self.set(line, &r, d),
                    None => S {
                        line,
                        k: SK::Raise("ValueError!".into()),
                    },
                };
                ss.push(S {
                    line,
                    k: SK::If(c, vec![S { line, k: SK::Pass }], vec![miss]),
                });
                out(self, ss, &r)
            }
            ("sorted", 1) => {
                let key = kw(&mut ks, "key");
                let rev = kw(&mut ks, "reverse");
                let i = self.var();
                let (m0, i0) = (self.e(line, K::Dict(vec![])), self.e(line, K::Int(0)));
                let mut ss = vec![self.set(line, &r, m0), self.set(line, &i, i0)];
                if self.dynamic {
                    let (l0, k0, kn) = (
                        self.e(line, K::List(vec![])),
                        self.e(line, K::List(vec![])),
                        i,
                    );
                    let mut ss = vec![self.set(line, &r, l0), self.set(line, &kn, k0)];
                    ss.extend(self.each(line, xs.pop().unwrap(), None, |s, item| {
                        let t = s.var();
                        let mut b = vec![s.set(line, &t, item)];
                        let a = s.n(line, &t);
                        let kv = if let Some(f) = &key {
                            s.apply(line, f, vec![a])?
                        } else {
                            a
                        };
                        let (l, k, tv) = (s.n(line, &r), s.n(line, &kn), s.n(line, &t));
                        for (l, v) in [(k, kv), (l, tv)] {
                            let c = s.m(line, l, "append", vec![v]);
                            b.push(S {
                                line,
                                k: SK::Expr(c),
                            });
                        }
                        Ok(b)
                    })?);
                    let down = match rev {
                        Some(d) => self.x(d)?,
                        None => self.e(line, K::Bool(false)),
                    };
                    let (l, k) = (self.n(line, &r), self.n(line, &kn));
                    let v = self.c(line, "$sort", vec![l, k, down]);
                    return Ok(self.block(ss, v));
                }
                let down = match &rev {
                    None => false,
                    Some(E { k: K::Bool(b), .. }) => *b,
                    Some(_) => {
                        // Sort both ways and keep the one that was asked for.
                        let l = self.call(line, "list".into(), xs, vec![])?;
                        let set = self.set(line, &r, l);
                        let mut ways = Vec::new();
                        for b in [true, false] {
                            let mut ks = vec![("reverse".to_owned(), self.e(line, K::Bool(b)))];
                            ks.extend(key.iter().map(|k| ("key".to_owned(), k.clone())));
                            let a = self.n(line, &r);
                            ways.push(self.call(line, "sorted".into(), vec![a], ks)?);
                        }
                        let (asc, desc) = (ways.pop().unwrap(), ways.pop().unwrap());
                        let c = self.x(rev.unwrap())?;
                        let v = self.e(line, K::If(Box::new(c), Box::new(desc), Box::new(asc)));
                        return Ok(self.block(vec![set], v));
                    }
                };
                ss.extend(self.each(line, xs.pop().unwrap(), None, |s, item| {
                    let t = s.var();
                    let mut b = vec![s.set(line, &t, item)];
                    let a = s.n(line, &t);
                    let kv = if let Some(f) = &key {
                        s.apply(line, f, vec![a])?
                    } else {
                        a
                    };
                    let iv = s.n(line, &i);
                    let k = s.e(line, K::Tup(vec![kv, iv]));
                    let m = s.n(line, &r);
                    let at = s.e(line, K::Idx(Box::new(m), Box::new(k)));
                    let tv = s.n(line, &t);
                    b.push(S {
                        line,
                        k: SK::Assign(vec![at], tv),
                    });
                    let (it, one) = (s.n(line, &i), s.e(line, K::Int(1)));
                    b.push(S {
                        line,
                        k: SK::Aug(it, if down { "-" } else { "+" }, one),
                    });
                    Ok(b)
                })?);
                let m = self.n(line, &r);
                let v = self.e(line, K::Meth(Box::new(m), "values".into(), vec![], vec![]));
                let mut v = self.c(line, "$any", vec![v]);
                if down {
                    v = self.e(line, K::Call("reversed".into(), vec![v], vec![]));
                }
                let v = self.e(line, K::Call("list".into(), vec![v], vec![]));
                Ok(self.e(line, K::Do(ss, Box::new(v))))
            }
            ("map", 2..) => {
                let f = xs.remove(0);
                let l0 = self.e(line, K::List(vec![]));
                let mut ss = vec![self.set(line, &r, l0)];
                let many = xs.len() > 1;
                let arg = if many {
                    self.e(line, K::Call("zip".into(), xs, vec![]))
                } else {
                    xs.pop().unwrap()
                };
                ss.extend(self.each(line, arg, None, |s, item| {
                    let args = if many {
                        let t = s.var();
                        let set = s.set(line, &t, item);
                        let K::Lambda(ps, _) = &f.k else {
                            return err(line, "map over several lists needs a lambda");
                        };
                        let mut v = Vec::new();
                        for j in 0..ps.len() {
                            let (a, ix) = (s.n(line, &t), s.e(line, K::Int(j as i64)));
                            v.push(s.e(line, K::Idx(Box::new(a), Box::new(ix))));
                        }
                        (vec![set], v)
                    } else {
                        (vec![], vec![item])
                    };
                    let mut b = args.0;
                    let v = s.apply(line, &f, args.1)?;
                    let a = s.n(line, &r);
                    let c = s.e(line, K::Meth(Box::new(a), "append".into(), vec![v], vec![]));
                    b.push(S {
                        line,
                        k: SK::Expr(c),
                    });
                    Ok(b)
                })?);
                out(self, ss, &r)
            }
            ("filter", 2) => {
                let arg = xs.pop().unwrap();
                let mut f = xs.pop().unwrap();
                if matches!(f.k, K::None) {
                    let x = self.n(line, "$x");
                    f = self.e(line, K::Lambda(vec!["$x".into()], Box::new(x)));
                }
                let l0 = self.e(line, K::List(vec![]));
                let mut ss = vec![self.set(line, &r, l0)];
                ss.extend(self.each(line, arg, None, |s, item| {
                    let t = s.var();
                    let set = s.set(line, &t, item);
                    let a = s.n(line, &t);
                    let c = s.apply(line, &f, vec![a])?;
                    let (acc, tv) = (s.n(line, &r), s.n(line, &t));
                    let p = s.e(
                        line,
                        K::Meth(Box::new(acc), "append".into(), vec![tv], vec![]),
                    );
                    Ok(vec![
                        set,
                        S {
                            line,
                            k: SK::If(
                                c,
                                vec![S {
                                    line,
                                    k: SK::Expr(p),
                                }],
                                vec![],
                            ),
                        },
                    ])
                })?);
                out(self, ss, &r)
            }
            ("set" | "frozenset" | "Counter", 1) => {
                let counter = n == "Counter";
                let z = if counter && self.dynamic {
                    let (z, k) = (self.int(line, 0), self.int(line, 2));
                    self.c(line, "$ddict", vec![z, k])
                } else {
                    self.e(
                        line,
                        if counter {
                            K::Dict(vec![])
                        } else {
                            K::Set(vec![])
                        },
                    )
                };
                let mut ss = vec![self.set(line, &r, z)];
                ss.extend(self.each(line, xs.pop().unwrap(), None, |s, item| {
                    let acc = s.n(line, &r);
                    Ok(vec![if counter {
                        let at = s.e(line, K::Idx(Box::new(acc), Box::new(item)));
                        let one = s.e(line, K::Int(1));
                        S {
                            line,
                            k: SK::Aug(at, "+", one),
                        }
                    } else {
                        let c = s.e(
                            line,
                            K::Meth(Box::new(acc), "add".into(), vec![item], vec![]),
                        );
                        S {
                            line,
                            k: SK::Expr(c),
                        }
                    }])
                })?);
                out(self, ss, &r)
            }
            ("tuple", 1) if self.dynamic => {
                let a = self.x(xs.pop().unwrap())?;
                Ok(self.c(line, "tuple", vec![a]))
            }
            ("defaultdict" | "Counter", c) if self.dynamic && !(n == "Counter" && c == 1) => {
                let kind = if n == "Counter" { 2 } else { 1 };
                let init = if c > 1 { xs.pop() } else { None };
                let t = match xs.pop() {
                    None => self.int(line, 0),
                    Some(f) => self.fallback_value(line, f)?,
                };
                let k = self.int(line, kind);
                let d = self.c(line, "$ddict", vec![t, k]);
                let Some(init) = init else { return Ok(d) };
                let set = self.set(line, &r, d);
                let (a, i) = (self.n(line, &r), self.x(init)?);
                let u = self.m(line, a, "update", vec![i]);
                out(
                    self,
                    vec![
                        set,
                        S {
                            line,
                            k: SK::Expr(u),
                        },
                    ],
                    &r,
                )
            }
            ("list" | "tuple" | "deque", 1) => {
                let a = self.x(xs.pop().unwrap())?;
                Ok(self.e(line, K::Call("list".into(), vec![a], vec![])))
            }
            ("list" | "tuple" | "deque", 0) => Ok(self.e(line, K::List(vec![]))),
            ("set" | "frozenset", 0) => Ok(self.e(line, K::Set(vec![]))),
            ("defaultdict", 0 | 1) | ("dict" | "Counter" | "OrderedDict", 0) if ks.is_empty() => {
                Ok(self.e(line, K::Dict(vec![])))
            }
            ("dict", 1) if !ks.is_empty() => {
                let star = self.e(line, K::Star(Box::new(xs.pop().unwrap())));
                let none = self.e(line, K::None);
                let mut kv = vec![(star, none)];
                kv.extend(ks.into_iter().map(|(k, v)| (self.text(line, &k), v)));
                let d = self.e(line, K::Dict(kv));
                self.x(d)
            }
            ("dict", 1) => {
                let a = self.x(xs.pop().unwrap())?;
                Ok(self.e(line, K::Call("dict".into(), vec![a], vec![])))
            }
            ("dict" | "Counter" | "defaultdict" | "OrderedDict", 0) => {
                let kv = ks
                    .into_iter()
                    .map(|(k, v)| Ok((self.text(line, &k), self.x(v)?)))
                    .collect::<Res<_>>()?;
                Ok(self.e(line, K::Dict(kv)))
            }
            ("OrderedDict", 1) => self.call(line, "dict".into(), xs, ks),
            ("defaultdict", 2) => {
                let d = xs.pop().unwrap();
                self.call(line, "dict".into(), vec![d], ks)
            }
            ("deepcopy", 1) => {
                let a = self.x(xs.pop().unwrap())?;
                Ok(self.c(line, "$copy", vec![a]))
            }
            ("copy", 1) => self.meth(line, xs.pop().unwrap(), "copy".into(), vec![], vec![]),
            ("setrecursionlimit", _) => Ok(self.e(line, K::Unit)),
            ("getrecursionlimit", 0) => Ok(self.int(line, 1000)),
            // A generator, or `iter(x)`: with types at run time, what is left of a walk.
            ("$iter", 1) if self.dynamic => {
                let x = self.x(xs.pop().unwrap())?;
                Ok(self.c(line, "$iter", vec![x]))
            }
            ("$iter", 1) => self.x(xs.pop().unwrap()),
            ("iter", 1) if self.dynamic => self.call(line, "$iter".into(), xs, ks),
            ("iter", 1) => err(line, "an iterator needs types at run time"),
            ("$next" | "$more" | "$typename", 1) if self.dynamic => {
                let xs = self.xs(xs)?;
                Ok(self.c(line, &n, xs))
            }
            ("type", 1) if self.dynamic => {
                let xs = self.xs(xs)?;
                Ok(self.c(line, "$typeof", xs))
            }
            ("$big", 1) if self.dynamic => Ok(self.c(line, "$big", xs)),
            (
                "$float" | "$date" | "$dateof" | "$delta" | "$dateord" | "$dateiso" | "$datepart"
                | "$datereplace" | "$isleap" | "$monthrange",
                _,
            ) if self.dynamic => {
                let xs = self.xs(xs)?;
                Ok(self.c(line, &n, xs))
            }
            ("$float", _) => err(line, "no floats: scale to integers"),
            (
                "$date" | "$dateof" | "$delta" | "$dateord" | "$dateiso" | "$datepart"
                | "$datereplace" | "$isleap" | "$monthrange",
                _,
            ) => err(line, "dates need types at run time"),
            ("$big", _) => err(line, "an integer beyond 64 bits needs types at run time"),
            ("$isa", 2) if self.dynamic => {
                let xs = self.xs(xs)?;
                Ok(self.c(line, "$isa", xs))
            }
            ("$isa", _) => err(line, "a type needs types at run time"),
            ("$object" | "$isobject", _) => {
                if !self.dynamic {
                    return err(line, "objects need types at run time");
                }
                let t = xs.pop().unwrap();
                let mut xs = self.xs(xs)?;
                xs.push(t);
                Ok(self.c(line, &n, xs))
            }
            ("$type", 1) if self.dynamic => Ok(self.c(line, "$type", xs)),
            ("$type" | "$typename" | "type", 1) => err(line, "a type needs types at run time"),
            ("str", 0) => Ok(self.text(line, "")),
            ("int", 0) => Ok(self.int(line, 0)),
            ("float", 1) => match &xs[0].k {
                K::Str(t)
                    if t.trim_start_matches(['+', '-'])
                        .to_lowercase()
                        .starts_with("inf") =>
                {
                    Ok(self.int(
                        line,
                        if t.starts_with('-') {
                            -INFINITY
                        } else {
                            INFINITY
                        },
                    ))
                }
                _ => err(line, "no floats: scale to integers"),
            },
            ("int" | "floor" | "ceil", 1) if matches!(xs[0].k, K::Bin("/", ..)) => {
                let K::Bin(_, a, b) = xs.pop().unwrap().k else {
                    unreachable!()
                };
                let (a, b) = (self.bx(a)?, self.bx(b)?);
                Ok(match n.as_str() {
                    "int" => self.c(line, "$tdiv", vec![*a, *b]),
                    "floor" => self.e(line, K::Bin("//", a, b)),
                    _ => {
                        let a = self.e(line, K::Un("-", a));
                        let q = self.e(line, K::Bin("//", Box::new(a), b));
                        self.e(line, K::Un("-", Box::new(q)))
                    }
                })
            }
            ("int", 2) => {
                let xs = self.xs(xs)?;
                Ok(self.c(line, "$atob", xs))
            }
            ("bin" | "hex" | "oct", 1) => {
                let a = self.x(xs.pop().unwrap())?;
                let f = match n.as_str() {
                    "bin" => "#b",
                    "oct" => "#o",
                    _ => "#x",
                };
                let f = self.text(line, f);
                Ok(self.c(line, "$num", vec![a, f]))
            }
            ("format", 2) if matches!(xs[1].k, K::Str(_)) => {
                let K::Str(f) = xs.pop().unwrap().k else {
                    unreachable!()
                };
                let v = self.spec(xs.pop().unwrap(), f)?;
                Ok(self.e(line, K::FStr(vec![(String::new(), Some(v))])))
            }
            ("lcm", 2) | ("factorial", 1) => {
                let xs = self.xs(xs)?;
                Ok(self.c(line, &format!("${n}"), xs))
            }
            ("comb", 2) | ("perm", 2) => {
                let xs = self.xs(xs)?;
                Ok(self.c(line, &format!("$n{n}"), xs))
            }
            ("perm", 1) => self.call(line, "factorial".into(), xs, ks),
            ("prod", 1) => {
                let one = kw(&mut ks, "start").unwrap_or(E {
                    id: 0,
                    line,
                    k: K::Int(1),
                });
                let (a, b) = (self.n(line, "$a"), self.n(line, "$b"));
                let b = self.e(line, K::Bin("*", Box::new(a), Box::new(b)));
                let f = self.e(line, K::Lambda(vec!["$a".into(), "$b".into()], Box::new(b)));
                self.call(
                    line,
                    "reduce".into(),
                    vec![f, xs.pop().unwrap(), one],
                    vec![],
                )
            }
            // Every number here is an integer already.
            ("round", 1) => self.x(xs.pop().unwrap()),
            // `type(x).__name__`
            ("$tname", 1) => {
                let (v, x) = (self.var(), self.x(xs.pop().unwrap())?);
                let set = self.set(line, &v, x);
                let mut r = self.text(line, "NoneType");
                for t in ["set", "dict", "tuple", "list", "str", "int", "bool"] {
                    let (a, names) = (self.n(line, &v), self.text(line, &format!("! {t}")));
                    let (c, name) = (self.c(line, "$is", vec![a, names]), self.text(line, t));
                    r = self.e(line, K::If(Box::new(c), Box::new(name), Box::new(r)));
                }
                Ok(self.block(vec![set], r))
            }
            ("pow", 3) => {
                let xs = self.xs(xs)?;
                Ok(self.c(line, "$powmod", xs))
            }
            // The text of a caught exception.
            ("$exc" | "$excs", 3) if !self.dynamic => {
                let m = xs.pop().unwrap();
                let m2 = self.again(&m);
                for (f, m) in [("str", m), ("repr", m2)] {
                    let t = self.call(line, f.into(), vec![m], vec![])?;
                    xs.push(t);
                }
                Ok(self.c(line, &n, xs))
            }
            ("$kname", 1) if !self.dynamic => Ok(xs.pop().unwrap()),
            ("repr", 1) if matches!(&xs[0].k, K::Call(f, ..) if f == "$excr") => {
                match xs.pop().map(|x| x.k) {
                    Some(K::Call(_, xs, _)) => Ok(self.c(line, "$excrepr", xs)),
                    _ => unreachable!(),
                }
            }
            ("$exc" | "$excs" | "$kind" | "$kname", _) => Ok(self.c(line, &n, xs)),
            ("$excr" | "$excsr" | "$excargs", _) if self.dynamic => Ok(self.c(line, &n, xs)),
            ("$excr" | "$excsr" | "$excargs", _) => {
                err(line, "exceptions with fields need types at run time")
            }
            ("zip_longest", c) if c > 0 => {
                let fill = kw(&mut ks, "fillvalue").unwrap_or(E {
                    id: 0,
                    line,
                    k: K::None,
                });
                let (fv, n, i) = (self.var(), self.var(), self.var());
                let fill = self.x(fill)?;
                let mut ss = vec![self.set(line, &fv, fill)];
                let (mut lens, mut parts) = (vec![self.int(line, 0)], Vec::new());
                for x in xs {
                    let v = self.var();
                    let l = self.call(line, "list".into(), vec![x], vec![])?;
                    ss.push(self.set(line, &v, l));
                    let a = self.n(line, &v);
                    lens.push(self.c(line, "len", vec![a]));
                    let (a, b, i1, i2, f) = (
                        self.n(line, &v),
                        self.n(line, &v),
                        self.n(line, &i),
                        self.n(line, &i),
                        self.n(line, &fv),
                    );
                    let len = self.c(line, "len", vec![a]);
                    let c = self.e(line, K::Cmp(Box::new(i1), vec![("<", len)]));
                    let at = self.e(line, K::Idx(Box::new(b), Box::new(i2)));
                    parts.push(self.e(line, K::If(Box::new(c), Box::new(at), Box::new(f))));
                }
                let m = self.c(line, "max", lens);
                ss.push(self.set(line, &n, m));
                let l0 = self.e(line, K::List(vec![]));
                ss.push(self.set(line, &r, l0));
                let (acc, t) = (self.n(line, &r), self.e(line, K::Tup(parts)));
                let push = self.m(line, acc, "append", vec![t]);
                let to = self.n(line, &n);
                let (iv, range) = (self.n(line, &i), self.c(line, "range", vec![to]));
                ss.push(S {
                    line,
                    k: SK::For(
                        iv,
                        range,
                        vec![S {
                            line,
                            k: SK::Expr(push),
                        }],
                        vec![],
                    ),
                });
                out(self, ss, &r)
            }
            // A table for `translate` is a dict from characters to text.
            ("maketrans", 1) => self.x(xs.pop().unwrap()),
            ("maketrans", 2 | 3) => {
                let cut = if xs.len() == 3 { xs.pop() } else { None };
                let xs = self.xs(xs)?;
                let z = self.c(line, "zip", xs);
                let d = self.call(line, "dict".into(), vec![z], vec![])?;
                let Some(cut) = cut else { return Ok(d) };
                let mut ss = vec![self.set(line, &r, d)];
                let (c, cut) = (self.var(), self.x(cut)?);
                let (acc, cn) = (self.n(line, &r), self.n(line, &c));
                let at = self.e(line, K::Idx(Box::new(acc), Box::new(cn)));
                let t = self.text(line, "");
                let cn = self.n(line, &c);
                ss.push(S {
                    line,
                    k: SK::For(
                        cn,
                        cut,
                        vec![S {
                            line,
                            k: SK::Assign(vec![at], t),
                        }],
                        vec![],
                    ),
                });
                out(self, ss, &r)
            }
            ("isinstance", 2) => {
                let t = xs.pop().unwrap();
                let mut names = Vec::new();
                for x in if let K::Tup(ts) = t.k { ts } else { vec![t] } {
                    let K::Name(n) = x.k else {
                        return err(line, "isinstance() takes a built-in type");
                    };
                    names.push(n);
                }
                let v = self.x(xs.pop().unwrap())?;
                let t = self.text(line, &names.join(" "));
                Ok(self.c(line, "$is", vec![v, t]))
            }
            ("bisect_left" | "bisect_right" | "bisect", 2) => {
                let right = self.e(line, K::Bool(n != "bisect_left"));
                let mut xs = self.xs(xs)?;
                xs.push(right);
                Ok(self.c(line, "$bisect", xs))
            }
            ("insort" | "insort_right" | "insort_left", 2) => {
                let v = self.x(xs.pop().unwrap())?;
                let l = self.x(xs.pop().unwrap())?;
                let t = self.var();
                let ss = vec![self.set(line, &t, v)];
                let (a, x, y) = (self.again(&l), self.n(line, &t), self.n(line, &t));
                let right = self.e(line, K::Bool(n != "insort_left"));
                let i = self.c(line, "$bisect", vec![a, x, right]);
                let c = self.m(line, l, "insert", vec![i, y]);
                Ok(self.block(ss, c))
            }
            ("heappushpop" | "heapreplace", 2) => {
                let v = xs.pop().unwrap();
                let h = xs.pop().unwrap();
                let (h2, r) = (self.again(&h), self.var());
                let put = self.call(line, "heappush".into(), vec![h, v], vec![])?;
                let get = self.call(line, "heappop".into(), vec![h2], vec![])?;
                let ss = if n == "heappushpop" {
                    vec![
                        S {
                            line,
                            k: SK::Expr(put),
                        },
                        self.set(line, &r, get),
                    ]
                } else {
                    vec![
                        self.set(line, &r, get),
                        S {
                            line,
                            k: SK::Expr(put),
                        },
                    ]
                };
                let v = self.n(line, &r);
                Ok(self.block(ss, v))
            }
            ("nlargest" | "nsmallest", 2) => {
                let l = xs.pop().unwrap();
                let k = self.x(xs.pop().unwrap())?;
                if n == "nlargest" {
                    let t = self.e(line, K::Bool(true));
                    ks.push(("reverse".into(), t));
                }
                let v = self.call(line, "sorted".into(), vec![l], ks)?;
                Ok(self.e(line, K::Slice(Box::new(v), vec![None, Some(k), None])))
            }
            ("combinations", 2) => {
                let k = self.x(xs.pop().unwrap())?;
                let l = self.call(line, "list".into(), xs, vec![])?;
                Ok(self.c(line, "$comb", vec![l, k]))
            }
            ("islice", 2..=4) => {
                if matches!(xs[0].k, K::Name(_)) {
                    return err(line, "islice() of a variable: use a slice such as x[1:3]");
                }
                let mut ps: Vec<Option<E>> = xs
                    .drain(1..)
                    .map(|x| (!matches!(x.k, K::None)).then_some(x))
                    .collect();
                if ps.len() == 1 {
                    ps.insert(0, None);
                }
                ps.resize_with(3, || None);
                let l = self.call(line, "list".into(), xs, vec![])?;
                let ps = ps
                    .into_iter()
                    .map(|p| p.map(|p| self.x(p)).transpose())
                    .collect::<Res<_>>()?;
                Ok(self.e(line, K::Slice(Box::new(l), ps)))
            }
            ("permutations", 1) => {
                let l = self.call(line, "list".into(), xs, vec![])?;
                Ok(self.c(line, "$perm", vec![l]))
            }
            ("permutations", 2) => {
                let k = self.x(xs.pop().unwrap())?;
                let l = self.call(line, "list".into(), xs, vec![])?;
                Ok(self.c(line, "$permk", vec![l, k]))
            }
            ("product", _) => {
                if let Some(r) = kw(&mut ks, "repeat") {
                    let K::Int(k) = r.k else {
                        return err(line, "product() needs a constant repeat=");
                    };
                    let a = xs[0].clone();
                    xs = (0..k).map(|_| self.again(&a)).collect();
                }
                let vs: Vec<String> = xs.iter().map(|_| self.var()).collect();
                let cs = vs
                    .iter()
                    .zip(xs)
                    .map(|(v, x)| Clause::For(self.n(line, v), x))
                    .collect();
                let parts = vs.iter().map(|v| self.n(line, v)).collect();
                let t = self.e(line, K::Tup(parts));
                self.comp(line, 'l', t, None, cs)
            }
            ("accumulate", 1 | 2) => {
                let f = if xs.len() == 2 { xs.pop() } else { None };
                let l0 = self.e(line, K::List(vec![]));
                let mut ss = vec![self.set(line, &r, l0)];
                ss.extend(self.each(line, xs.pop().unwrap(), None, |s, item| {
                    let t = s.var();
                    let first = s.set(line, &t, item);
                    let (l, m) = (s.n(line, &r), s.int(line, -1));
                    let last = s.e(line, K::Idx(Box::new(l), Box::new(m)));
                    let (b, only) = (s.n(line, &t), s.n(line, &t));
                    let next = match &f {
                        Some(f) if !matches!(f.k, K::None) => s.apply(line, f, vec![last, b])?,
                        _ => s.e(line, K::Bin("+", Box::new(last), Box::new(b))),
                    };
                    let some = s.n(line, &r);
                    let v = s.e(line, K::If(Box::new(some), Box::new(next), Box::new(only)));
                    let l = s.n(line, &r);
                    let c = s.m(line, l, "append", vec![v]);
                    let k = SK::Expr(c);
                    Ok(vec![first, S { line, k }])
                })?);
                out(self, ss, &r)
            }
            ("repeat", 2) => {
                let n = self.x(xs.pop().unwrap())?;
                let v = self.x(xs.pop().unwrap())?;
                let l = self.e(line, K::List(vec![v]));
                Ok(self.e(line, K::Bin("*", Box::new(l), Box::new(n))))
            }
            ("chain", _) => {
                let xs = xs
                    .into_iter()
                    .map(|x| {
                        if let K::Star(i) = x.k {
                            let c = self.c(line, "from_iterable", vec![*i]);
                            self.e(line, K::Star(Box::new(c)))
                        } else {
                            self.e(line, K::Star(Box::new(x)))
                        }
                    })
                    .collect();
                let l = self.e(line, K::List(xs));
                self.x(l)
            }
            ("from_iterable", 1) => {
                let l = self.call(line, "list".into(), xs, vec![])?;
                Ok(self.c(line, "$merges", vec![l]))
            }
            ("fromkeys", 1 | 2) => {
                let v = if xs.len() == 2 {
                    xs.pop().unwrap()
                } else {
                    self.e(line, K::None)
                };
                let t = self.var();
                let (a, b) = (self.n(line, &t), self.n(line, &t));
                self.comp(
                    line,
                    'd',
                    a,
                    Some(v),
                    vec![Clause::For(b, xs.pop().unwrap())],
                )
            }
            ("reduce", 2 | 3) => {
                let init = if xs.len() == 3 {
                    Some(self.x(xs.pop().unwrap())?)
                } else {
                    None
                };
                let arg = xs.pop().unwrap();
                let f = xs.pop().unwrap();
                let flag = self.var();
                let known = self.e(line, K::Bool(init.is_some()));
                let mut ss = vec![self.set(line, &flag, known)];
                if let Some(i) = init {
                    ss.push(self.set(line, &r, i));
                }
                ss.extend(self.each(line, arg, None, |s, item| {
                    let t = s.var();
                    let set = s.set(line, &t, item);
                    let (a, b, c) = (s.n(line, &r), s.n(line, &t), s.n(line, &t));
                    let v = s.apply(line, &f, vec![a, b])?;
                    let (more, first) = (s.set(line, &r, v), s.set(line, &r, c));
                    let yes = s.e(line, K::Bool(true));
                    let fl = s.n(line, &flag);
                    Ok(vec![
                        set,
                        S {
                            line,
                            k: SK::If(fl, vec![more], vec![first]),
                        },
                        s.set(line, &flag, yes),
                    ])
                })?);
                out(self, ss, &r)
            }
            ("groupby", 1 | 2) => {
                let f = if xs.len() == 2 {
                    xs.pop()
                } else {
                    kw(&mut ks, "key")
                };
                let l0 = self.e(line, K::List(vec![]));
                let mut ss = vec![self.set(line, &r, l0)];
                ss.extend(self.each(line, xs.pop().unwrap(), None, |s, item| {
                    let (t, k) = (s.var(), s.var());
                    let set = s.set(line, &t, item);
                    let a = s.n(line, &t);
                    let kv = if let Some(f) = &f {
                        s.apply(line, f, vec![a])?
                    } else {
                        a
                    };
                    let mut b = vec![set, s.set(line, &k, kv)];
                    // Extend the last group when its key is the same.
                    let last = |s: &mut Self, i: i64| {
                        let (g, m, i) = (s.n(line, &r), s.int(line, -1), s.int(line, i));
                        let g = s.e(line, K::Idx(Box::new(g), Box::new(m)));
                        s.e(line, K::Idx(Box::new(g), Box::new(i)))
                    };
                    let (g, kn, k0) = (s.n(line, &r), s.n(line, &k), last(s, 0));
                    let same = s.e(line, K::Cmp(Box::new(k0), vec![("==", kn)]));
                    let c = s.e(line, K::And(Box::new(g), Box::new(same)));
                    let (l1, tv) = (last(s, 1), s.n(line, &t));
                    let more = s.m(line, l1, "append", vec![tv]);
                    let (tv, kn, g) = (s.n(line, &t), s.n(line, &k), s.n(line, &r));
                    let one = s.e(line, K::List(vec![tv]));
                    let pair = s.e(line, K::Tup(vec![kn, one]));
                    let new = s.m(line, g, "append", vec![pair]);
                    b.push(S {
                        line,
                        k: SK::If(
                            c,
                            vec![S {
                                line,
                                k: SK::Expr(more),
                            }],
                            vec![S {
                                line,
                                k: SK::Expr(new),
                            }],
                        ),
                    });
                    Ok(b)
                })?);
                out(self, ss, &r)
            }
            ("zip", 1) if matches!(xs[0].k, K::Star(_)) => {
                let K::Star(x) = xs.pop().unwrap().k else {
                    unreachable!()
                };
                let x = self.call(line, "list".into(), vec![*x], vec![])?;
                Ok(self.c(line, "$zipx", vec![x]))
            }
            ("StringIO", 1) => {
                let a = self.x(xs.pop().unwrap())?;
                Ok(self.c(line, "$lines", vec![a]))
            }
            ("csv.reader", 1) => {
                let l = self.call(line, "list".into(), xs, vec![])?;
                Ok(self.c(line, "$csv", vec![l]))
            }
            _ if n.starts_with("re.") => self.regex(line, &n[3..], xs, ks),
            ("divmod", 2) => {
                let b = self.x(xs.pop().unwrap())?;
                let a = self.x(xs.pop().unwrap())?;
                let (va, vb) = (self.var(), self.var());
                let ss = vec![self.set(line, &va, a), self.set(line, &vb, b)];
                let mut ps = Vec::new();
                for op in ["//", "%"] {
                    let (x, y) = (self.n(line, &va), self.n(line, &vb));
                    ps.push(self.e(line, K::Bin(op, Box::new(x), Box::new(y))));
                }
                let t = self.e(line, K::Tup(ps));
                Ok(self.e(line, K::Do(ss, Box::new(t))))
            }
            ("pow", 2) => {
                let b = self.x(xs.pop().unwrap())?;
                let a = self.x(xs.pop().unwrap())?;
                Ok(self.e(line, K::Bin("**", Box::new(a), Box::new(b))))
            }
            ("heappush", 2) => {
                let v = xs.pop().unwrap();
                self.meth(line, xs.pop().unwrap(), "$push".into(), vec![v], vec![])
            }
            ("heappop", 1) => {
                let z = self.e(line, K::Int(0));
                self.meth(line, xs.pop().unwrap(), "pop".into(), vec![z], vec![])
            }
            ("heapify", 1) => self.meth(line, xs.pop().unwrap(), "sort".into(), vec![], vec![]),
            _ => {
                if let Some((k, _)) = ks.first() {
                    if !(n == "enumerate" && k == "start") {
                        return err(line, format!("{n}() has no '{k}='"));
                    }
                    let (_, v) = ks.pop().unwrap();
                    xs.push(v);
                }
                if xs.iter().any(|x| matches!(x.k, K::Star(_))) {
                    return err(line, "no '*' arguments");
                }
                let xs = self.xs(xs)?;
                Ok(self.e(line, K::Call(n, xs, vec![])))
            }
        }
    }

    fn meth(
        &mut self,
        line: u32,
        r: E,
        m: String,
        mut xs: Vec<E>,
        mut ks: Vec<(String, E)>,
    ) -> Res<E> {
        // `P.match(s)` of a variable, and `re.compile("a").match(s)`.
        let pattern = match &r.k {
            K::Name(n) => self.patterns.get(n).cloned(),
            K::Call(c, a, b) if c == "re.compile" => Some(self.pattern(line, a, b)?),
            _ => None,
        };
        if let Some((p, f)) = pattern {
            let (p, f) = (self.text(line, &p), self.e(line, K::Name(f)));
            xs.insert(0, p);
            ks.push(("$flags".into(), f));
            return self.regex(line, &m, xs, ks);
        }
        if m == "$call" {
            return self.choose(line, r, xs);
        }
        self.keywords(line, &m, &mut xs, &mut ks)?;
        if let (K::Str(t), "format") = (&r.k, m.as_str()) {
            let t = t.clone();
            return self.format(line, &t, xs, ks);
        }
        // `d[k].append(v)` creates the entry by itself.
        let old = std::mem::replace(&mut self.value, !MUTATORS.contains(&m.as_str()));
        let r = self.x(r);
        self.value = old;
        let r = r?;
        match (m.as_str(), xs.len()) {
            ("group" | "groups" | "start" | "end" | "span" | "lastindex" | "lastgroup", _) => {
                let idx = |s: &mut Self, x: Option<E>| -> Res<E> {
                    Ok(match x {
                        None => s.int(line, 0),
                        Some(E { k: K::Str(n), .. }) => match s.groups.get(&n) {
                            Some(i) => s.int(line, *i as i64),
                            None => return err(line, format!("no group named '{n}'")),
                        },
                        Some(x) => s.x(x)?,
                    })
                };
                return Ok(match m.as_str() {
                    "group" if xs.is_empty() => {
                        let z = self.int(line, 0);
                        self.c(line, "$grp", vec![r, z])
                    }
                    "group" if xs.len() == 1 => {
                        let i = idx(self, xs.pop())?;
                        self.e(line, K::Idx(Box::new(r), Box::new(i)))
                    }
                    "group" => {
                        let mut parts = Vec::new();
                        for x in xs {
                            let i = idx(self, Some(x))?;
                            let r = self.again(&r);
                            parts.push(self.e(line, K::Idx(Box::new(r), Box::new(i))));
                        }
                        self.e(line, K::Tup(parts))
                    }
                    "groups" => self.c(line, "$groups", vec![r]),
                    "lastindex" => self.c(line, "$last", vec![r]),
                    "lastgroup" => {
                        let n = self.groups.values().max().copied().unwrap_or(0);
                        let mut names = vec![self.e(line, K::None); n + 1];
                        for (g, i) in self.groups.clone() {
                            if !matches!(names[i].k, K::None) {
                                return err(line, "lastgroup needs one pattern with names");
                            }
                            names[i] = self.text(line, &g);
                        }
                        names.remove(0);
                        let i = self.c(line, "$last", vec![r]);
                        let one = self.int(line, 1);
                        let i = self.e(line, K::Bin("-", Box::new(i), Box::new(one)));
                        let l = self.e(line, K::List(names));
                        self.e(line, K::Idx(Box::new(l), Box::new(i)))
                    }
                    "span" => {
                        let i = idx(self, xs.pop())?;
                        let (r2, i2) = (self.again(&r), self.again(&i));
                        let (a, b) = (self.e(line, K::Bool(false)), self.e(line, K::Bool(true)));
                        let parts = vec![
                            self.c(line, "$edge", vec![r, i, a]),
                            self.c(line, "$edge", vec![r2, i2, b]),
                        ];
                        self.e(line, K::Tup(parts))
                    }
                    _ => {
                        let i = idx(self, xs.pop())?;
                        let b = self.e(line, K::Bool(m == "end"));
                        self.c(line, "$edge", vec![r, i, b])
                    }
                });
            }
            ("most_common", 0 | 1) => {
                let k = xs.pop().map(|k| self.x(k)).transpose()?;
                let items = self.m(line, r, "items", vec![]);
                let (p, one) = (self.n(line, "$p"), self.int(line, 1));
                let v = self.e(line, K::Idx(Box::new(p), Box::new(one)));
                let v = self.e(line, K::Un("-", Box::new(v)));
                let f = self.e(line, K::Lambda(vec!["$p".into()], Box::new(v)));
                let l = self.call(line, "sorted".into(), vec![items], vec![("key".into(), f)])?;
                return Ok(match k {
                    Some(k) => self.e(line, K::Slice(Box::new(l), vec![None, Some(k), None])),
                    None => l,
                });
            }
            ("popitem", 0 | 1) => {
                let last = xs.pop().or_else(|| ks.pop().map(|k| k.1)).unwrap_or(E {
                    id: 0,
                    line,
                    k: K::Bool(true),
                });
                let last = self.again(&last);
                return Ok(self.m(line, r, "popitem", vec![last]));
            }
            ("move_to_end", 1) => {
                if ks.pop().is_some_and(|k| matches!(k.1.k, K::Bool(false))) {
                    return err(line, "move_to_end(last=False) is not available");
                }
                let k = self.x(xs.pop().unwrap())?;
                return Ok(self.m(line, r, "move_to_end", vec![k]));
            }
            ("union" | "update", _) if xs.len() != 1 || matches!(xs[0].k, K::Star(_)) => {
                if m == "union" {
                    let v = self.var();
                    let mut ss = vec![self.set(line, &v, r)];
                    for x in xs {
                        let acc = self.n(line, &v);
                        ss.push(self.absorb(line, acc, x)?);
                    }
                    let v = self.n(line, &v);
                    return Ok(self.block(ss, v));
                }
                let mut ss = Vec::new();
                for x in xs {
                    let acc = self.again(&r);
                    ss.push(self.absorb(line, acc, x)?);
                }
                for (k, v) in ks {
                    let (k, acc) = (self.text(line, &k), self.again(&r));
                    let at = self.e(line, K::Idx(Box::new(acc), Box::new(k)));
                    ss.push(S {
                        line,
                        k: SK::Assign(vec![at], self.x(v)?),
                    });
                }
                let u = self.e(line, K::Unit);
                return Ok(self.block(ss, u));
            }
            ("split" | "rsplit", 1) if matches!(xs[0].k, K::None) => xs.clear(),
            ("split" | "rsplit", 2) if !self.dynamic && matches!(xs[0].k, K::None) => {
                let k = self.x(xs.pop().unwrap())?;
                return Ok(self.m(
                    line,
                    r,
                    if m == "split" { "$fields" } else { "$rfields" },
                    vec![k],
                ));
            }
            (
                "isascii" | "isprintable" | "istitle" | "isidentifier" | "bit_length" | "bit_count",
                0,
            ) => {
                let f = match m.as_str() {
                    "isascii" => "$ascii",
                    "isprintable" => "$printable",
                    "istitle" => "$istitle",
                    "isidentifier" => "$ident",
                    "bit_length" => "$bits",
                    _ => "$ones",
                };
                return Ok(self.c(line, f, vec![r]));
            }
            ("expandtabs", 0 | 1) => {
                let k = if let Some(k) = xs.pop() {
                    self.x(k)?
                } else {
                    self.int(line, 8)
                };
                return Ok(self.c(line, "$tabs", vec![r, k]));
            }
            ("replace", 3) | ("rindex", 1) => {
                let mut v = vec![r];
                v.extend(self.xs(xs)?);
                return Ok(self.c(line, &format!("${m}"), v));
            }
            ("find", 3) | ("rfind", 2 | 3) => {
                let mut v = vec![r];
                v.extend(self.xs(xs)?);
                if v.len() == 3 {
                    v.push(self.int(line, i64::MAX));
                }
                return Ok(self.c(line, &format!("${m}"), v));
            }
            ("count", 2 | 3) => {
                let mut xs = self.xs(xs)?.into_iter();
                let x = xs.next().unwrap();
                let part = self.e(
                    line,
                    K::Slice(Box::new(r), vec![xs.next(), xs.next(), None]),
                );
                return Ok(self.m(line, part, "count", vec![x]));
            }
            ("symmetric_difference", 1) => {
                let v = self.call(line, "set".into(), vec![xs.pop().unwrap()], vec![])?;
                return Ok(self.e(line, K::Bin("^", Box::new(r), Box::new(v))));
            }
            ("casefold", 0) => return Ok(self.m(line, r, "lower", vec![])),
            ("translate", 1) | ("swapcase", 0) => {
                // One character at a time.
                let (c, p) = (self.var(), self.var());
                let mut ss = Vec::new();
                let cn = self.n(line, &c);
                let part = if let Some(t) = xs.pop() {
                    let (d, t) = (self.var(), self.x(t)?);
                    ss.push(self.set(line, &d, t));
                    let (d, cn2) = (self.n(line, &d), self.n(line, &c));
                    self.m(line, d, "get", vec![cn, cn2])
                } else {
                    let (a, b) = (self.n(line, &c), self.n(line, &c));
                    let up = self.m(line, cn, "isupper", vec![]);
                    let (a, b) = (
                        self.m(line, a, "lower", vec![]),
                        self.m(line, b, "upper", vec![]),
                    );
                    self.e(line, K::If(Box::new(up), Box::new(a), Box::new(b)))
                };
                let l0 = self.e(line, K::List(vec![]));
                ss.push(self.set(line, &p, l0));
                let acc = self.n(line, &p);
                let push = self.m(line, acc, "append", vec![part]);
                let cn = self.n(line, &c);
                ss.push(S {
                    line,
                    k: SK::For(
                        cn,
                        r,
                        vec![S {
                            line,
                            k: SK::Expr(push),
                        }],
                        vec![],
                    ),
                });
                let (e, l) = (self.text(line, ""), self.n(line, &p));
                let j = self.m(line, e, "join", vec![l]);
                return Ok(self.block(ss, j));
            }
            ("rotate", 0 | 1) => {
                let k = if let Some(k) = xs.pop() {
                    self.x(k)?
                } else {
                    self.int(line, 1)
                };
                let v = self.var();
                let z = self.int(line, 0);
                let k = self.e(line, K::Bin("-", Box::new(z), Box::new(k)));
                let (a, one) = (self.again(&r), self.int(line, 1));
                let n = self.c(line, "len", vec![a]);
                let n = self.c(line, "max", vec![one, n]);
                let k = self.e(line, K::Bin("%", Box::new(k), Box::new(n)));
                let ss = vec![self.set(line, &v, k)];
                let (a, b, k1, k2) = (
                    self.again(&r),
                    self.again(&r),
                    self.n(line, &v),
                    self.n(line, &v),
                );
                let a = self.e(line, K::Slice(Box::new(a), vec![Some(k1), None, None]));
                let b = self.e(line, K::Slice(Box::new(b), vec![None, Some(k2), None]));
                let l = self.e(line, K::Bin("+", Box::new(a), Box::new(b)));
                let s = self.m(line, r, "$set", vec![l]);
                return Ok(self.block(ss, s));
            }
            ("pop", 2) if !self.dynamic && matches!(xs[1].k, K::None) => {
                return err(line, "pop() with None needs values of any type")
            }
            ("difference_update" | "intersection_update" | "symmetric_difference_update", 1) => {
                let v = self.call(line, "set".into(), vec![xs.pop().unwrap()], vec![])?;
                let op = match m.as_str() {
                    "difference_update" => "-",
                    "intersection_update" => "&",
                    _ => "^",
                };
                let u = self.e(line, K::Unit);
                return Ok(self.block(
                    vec![S {
                        line,
                        k: SK::Aug(r, op, v),
                    }],
                    u,
                ));
            }
            ("extendleft", 1) => {
                let a = self.call(line, "list".into(), xs, vec![])?;
                let a = self.c(line, "reversed", vec![a]);
                let a = self.c(line, "list", vec![a]);
                let b = self.again(&r);
                let v = self.e(line, K::Bin("+", Box::new(a), Box::new(b)));
                return Ok(self.m(line, r, "$set", vec![v]));
            }
            ("index", 2) => {
                let (i, x) = (xs.pop().unwrap(), xs.pop().unwrap());
                let (i, x) = (self.x(i)?, self.x(x)?);
                return Ok(self.m(line, r, "$indexfrom", vec![x, i]));
            }
            _ => {}
        }
        match (m.as_str(), xs.len()) {
            ("sort", 0) => {
                let mut again = r.clone();
                self.renumber(&mut again);
                let v = self.call(line, "sorted".into(), vec![again], ks)?;
                let u = self.e(line, K::Unit);
                let c = self.m(line, r, "$set", vec![v]);
                return Ok(self.e(
                    line,
                    K::Do(
                        vec![S {
                            line,
                            k: SK::Expr(c),
                        }],
                        Box::new(u),
                    ),
                ));
            }
            ("setdefault", 2) => {
                let mut xs = self.xs(xs)?;
                let d = xs.pop().unwrap();
                let k = xs.pop().unwrap();
                let kv = self.var();
                let mut ss = vec![self.set(line, &kv, k)];
                let zero = matches!(&d.k, K::List(v) if v.is_empty())
                    || matches!(&d.k, K::Dict(v) if v.is_empty())
                    || matches!(&d.k, K::Set(v) if v.is_empty())
                    || matches!(d.k, K::Int(0));
                let (mut m1, mut m2) = (r.clone(), r.clone());
                self.renumber(&mut m1);
                self.renumber(&mut m2);
                let _ = zero;
                let k1 = self.n(line, &kv);
                let has = self.e(line, K::Cmp(Box::new(k1), vec![("not in", m1)]));
                let k2 = self.n(line, &kv);
                let at = self.e(line, K::Idx(Box::new(m2), Box::new(k2)));
                ss.push(S {
                    line,
                    k: SK::If(
                        has,
                        vec![S {
                            line,
                            k: SK::Assign(vec![at], d),
                        }],
                        vec![],
                    ),
                });
                let k3 = self.n(line, &kv);
                let v = self.e(line, K::Idx(Box::new(r), Box::new(k3)));
                return Ok(self.e(line, K::Do(ss, Box::new(v))));
            }
            _ => {}
        }
        if let Some((k, _)) = ks.first() {
            return err(line, format!(".{m}() has no '{k}='"));
        }
        let xs = self.xs(xs)?;
        Ok(self.e(line, K::Meth(Box::new(r), m, xs, vec![])))
    }
}

impl Sugar {
    /// Adds every element of `x`, or of each list in a starred `x`, to a set or dict.
    fn absorb(&mut self, line: u32, acc: E, x: E) -> Res<S> {
        if let K::Star(l) = x.k {
            let l = self.x(*l)?;
            let t = self.var();
            let (tn, item) = (self.n(line, &t), self.n(line, &t));
            let c = self.m(line, acc, "update", vec![item]);
            return Ok(S {
                line,
                k: SK::For(
                    tn,
                    l,
                    vec![S {
                        line,
                        k: SK::Expr(c),
                    }],
                    vec![],
                ),
            });
        }
        let x = self.x(x)?;
        let c = self.m(line, acc, "update", vec![x]);
        Ok(S {
            line,
            k: SK::Expr(c),
        })
    }

    /// What `defaultdict(f)` stores for a missing key.
    fn fallback_value(&mut self, line: u32, f: E) -> Res<E> {
        match f.k {
            K::Name(n) => match n.as_str() {
                "int" => Ok(self.int(line, 0)),
                "bool" => Ok(self.e(line, K::Bool(false))),
                "str" => Ok(self.text(line, "")),
                "list" | "deque" | "tuple" => Ok(self.e(line, K::List(vec![]))),
                "dict" => Ok(self.e(line, K::Dict(vec![]))),
                "set" => Ok(self.e(line, K::Set(vec![]))),
                "Counter" => self.call(line, n, vec![], vec![]),
                _ => err(
                    line,
                    "defaultdict() takes a built-in type or a constant lambda",
                ),
            },
            K::Lambda(ps, b) if ps.is_empty() => {
                let mut open = false;
                visit_e(&b, &mut |e| match &e.k {
                    K::Name(n) => {
                        open |= !matches!(
                            n.as_str(),
                            "int" | "bool" | "str" | "list" | "deque" | "dict" | "set"
                        )
                    }
                    K::Call(n, ..) => {
                        open |= !matches!(
                            n.as_str(),
                            "defaultdict" | "list" | "dict" | "set" | "deque" | "Counter"
                        )
                    }
                    _ => {}
                });
                if open {
                    return err(
                        line,
                        "defaultdict() takes a built-in type or a constant lambda",
                    );
                }
                self.x(*b)
            }
            _ => err(
                line,
                "defaultdict() takes a built-in type or a constant lambda",
            ),
        }
    }

    /// `T[k](a, b)` where T maps constants to functions.
    fn choose(&mut self, line: u32, f: E, args: Vec<E>) -> Res<E> {
        let (t, k) = match f.k {
            K::Idx(t, k) => (t, k),
            K::Lambda(..) => {
                let args = self.xs(args)?;
                return self.apply(line, &f, args);
            }
            _ => return err(line, "only named functions can be called"),
        };
        let table = match t.k {
            K::Dict(kv) => kv,
            K::Name(n) if self.tables.contains_key(&n) => self.tables[&n].clone(),
            _ => return err(line, "only a dict of lambdas can be indexed and called"),
        };
        let kv = self.var();
        let k = self.x(*k)?;
        let mut ss = vec![self.set(line, &kv, k)];
        let mut names = Vec::new();
        for a in args {
            let v = self.var();
            let a = self.x(a)?;
            ss.push(self.set(line, &v, a));
            names.push(v);
        }
        let r = self.var();
        let mut rest = vec![S {
            line,
            k: SK::Raise("KeyError!".into()),
        }];
        for (key, f) in table.into_iter().rev() {
            let args = names.iter().map(|n| self.n(line, n)).collect();
            let v = self.apply(line, &f, args)?;
            let (a, key) = (self.n(line, &kv), self.again(&key));
            let c = self.e(line, K::Cmp(Box::new(a), vec![("==", key)]));
            rest = vec![S {
                line,
                k: SK::If(c, vec![self.set(line, &r, v)], rest),
            }];
        }
        ss.extend(rest);
        let v = self.n(line, &r);
        Ok(self.block(ss, v))
    }

    /// `"%s: %3d" % (a, b)` as an f-string.
    fn percent(&mut self, line: u32, f: &str, args: Vec<E>) -> Res<E> {
        let mut named = None;
        let (mut parts, mut text) = (Vec::new(), String::new());
        let mut args = args.into_iter();
        let mut cs = f.chars().peekable();
        while let Some(c) = cs.next() {
            if c != '%' {
                text.push(c);
                continue;
            }
            let mut spec = String::new();
            loop {
                match cs.next() {
                    Some('%') if spec.is_empty() => {
                        text.push('%');
                        break;
                    }
                    // `%(name)s` with a dict.
                    Some('(') if spec.is_empty() => {
                        let name: String = cs.by_ref().take_while(|c| *c != ')').collect();
                        named = Some(name);
                    }
                    Some(k @ ('s' | 'd' | 'i' | 'r' | 'x' | 'X' | 'o' | 'c')) => {
                        let a = match named.take() {
                            Some(name) => {
                                let Some(d) = args.as_slice().first().cloned() else {
                                    return err(line, "not enough values for this format");
                                };
                                let (d, name) = (self.again(&d), self.text(line, &name));
                                self.e(line, K::Idx(Box::new(d), Box::new(name)))
                            }
                            None => match args.next() {
                                Some(a) => a,
                                None => return err(line, "not enough values for this format"),
                            },
                        };
                        let a = if k == 'r' {
                            self.call(line, "repr".into(), vec![a], vec![])?
                        } else {
                            a
                        };
                        let plain = matches!(k, 's' | 'r' | 'c');
                        let mut spec = spec;
                        let sign: String = spec
                            .chars()
                            .filter(|c| matches!(c, '+' | ' ' | '#'))
                            .collect();
                        spec.retain(|c| !matches!(c, '+' | ' ' | '#'));
                        let base = if matches!(k, 'x' | 'X' | 'o') {
                            k.to_string()
                        } else {
                            String::new()
                        };
                        let spec = if let Some(w) = spec.strip_prefix('-') {
                            format!("<{sign}{w}{base}")
                        } else if spec.is_empty()
                            || (spec.starts_with('0') && !plain)
                            || spec.starts_with('.')
                        {
                            format!("{sign}{spec}{base}")
                        } else {
                            format!(">{sign}{spec}{base}")
                        };
                        let a = self.spec(a, spec)?;
                        parts.push((std::mem::take(&mut text), Some(a)));
                        break;
                    }
                    Some(c) if c.is_ascii_digit() || matches!(c, '-' | '+' | ' ' | '#' | '.') => {
                        spec.push(c)
                    }
                    _ => return err(line, "this % format is not available"),
                }
            }
        }
        if args.next().is_some() && !f.contains("%(") {
            return err(line, "too many values for this format");
        }
        parts.push((text, None));
        Ok(self.e(line, K::FStr(parts)))
    }
    /// `"{} {0} {name:>3}".format(...)` as an f-string.
    fn format(&mut self, line: u32, f: &str, xs: Vec<E>, ks: Vec<(String, E)>) -> Res<E> {
        let xs = self.xs(xs)?;
        let ks: Vec<(String, E)> = ks
            .into_iter()
            .map(|(k, v)| Ok((k, self.x(v)?)))
            .collect::<Res<_>>()?;
        let (mut parts, mut text, mut next) = (Vec::new(), String::new(), 0);
        let cs: Vec<char> = f.chars().collect();
        let mut i = 0;
        while i < cs.len() {
            if (cs[i] == '{' || cs[i] == '}') && cs.get(i + 1) == Some(&cs[i]) {
                text.push(cs[i]);
                i += 2;
                continue;
            }
            if cs[i] != '{' {
                text.push(cs[i]);
                i += 1;
                continue;
            }
            let Some(n) = cs[i..].iter().position(|c| *c == '}') else {
                return err(line, "unclosed '{'");
            };
            let field: String = cs[i + 1..i + n].iter().collect();
            i += n + 1;
            let (name, spec) = field.split_once(':').unwrap_or((&field, ""));
            let v = if name.is_empty() {
                next += 1;
                xs.get(next - 1)
            } else if let Ok(k) = name.parse::<usize>() {
                xs.get(k)
            } else {
                ks.iter().find(|k| k.0 == name).map(|k| &k.1)
            };
            let Some(v) = v else {
                return err(line, format!("format() has no value for '{{{name}}}'"));
            };
            let v = self.again(&v.clone());
            parts.push((std::mem::take(&mut text), Some((v, spec.to_owned()))));
        }
        parts.push((text, None));
        Ok(self.e(line, K::FStr(parts)))
    }

    /// `re` functions on a constant pattern.
    fn regex(&mut self, line: u32, m: &str, mut xs: Vec<E>, mut ks: Vec<(String, E)>) -> Res<E> {
        if xs.is_empty() || m == "compile" {
            return err(line, "keep re.compile(...) in a plain variable");
        }
        // Flags come after the text, by position or name; a compiled pattern brings its own.
        let mut flags = String::new();
        if let Some(i) = ks.iter().position(|k| k.0 == "$flags") {
            if let K::Name(f) = ks.remove(i).1.k {
                flags = f;
            }
        } else {
            let from = if m == "sub" { 4 } else { 2 };
            let extra: Vec<E> = if m != "sub" && m != "split" && xs.len() > from {
                xs.split_off(from)
            } else {
                vec![]
            };
            let mut probe = vec![xs[0].clone()];
            probe.extend(extra);
            flags = self.pattern(line, &probe, &ks)?.1 + &flags;
        }
        ks.retain(|k| k.0 != "flags");
        let (src, own) = self.pattern(line, &xs[..1], &[])?;
        flags.push_str(&own);
        xs.remove(0);
        let p = regex::compile(&src, &flags, m == "fullmatch", line)?;
        for (n, i) in &p.names {
            self.groups.insert(n.clone(), *i);
        }
        let ops = p
            .ops
            .iter()
            .map(|(a, b, c)| {
                let t = [a, b, c].map(|v| self.int(line, *v));
                self.e(line, K::Tup(t.into()))
            })
            .collect();
        let prog = self.e(line, K::List(ops));
        let slots = self.int(line, p.slots);
        match m {
            "match" | "fullmatch" | "search" => {
                let at = if xs.len() > 1 { xs.pop() } else { None };
                let at = match at {
                    Some(a) => self.x(a)?,
                    None => self.int(line, 0),
                };
                let s = self.x(xs.pop().unwrap())?;
                let look = self.e(line, K::Bool(m == "search"));
                return Ok(self.c(line, "$rxone", vec![prog, slots, s, at, look]));
            }
            _ => {}
        }
        let most = if m == "sub" || m == "split" {
            ks.iter()
                .position(|k| k.0 == "count" || k.0 == "maxsplit")
                .map(|i| ks.remove(i).1)
        } else {
            None
        };
        let most = most.or_else(|| {
            if m == "sub" && xs.len() > 2 || m == "split" && xs.len() > 1 {
                xs.pop()
            } else {
                None
            }
        });
        let s = self.x(xs.pop().unwrap())?;
        let sv = self.var();
        let mut ss = vec![self.set(line, &sv, s)];
        let sn = self.n(line, &sv);
        let mut all = self.c(line, "$rxall", vec![prog, slots, sn]);
        if let Some(k) = most {
            let k = self.x(k)?;
            all = self.e(line, K::Slice(Box::new(all), vec![None, Some(k), None]));
        }
        let (mv, r) = (self.var(), self.var());
        let group = |s: &mut Self, i: usize| {
            let (a, i) = (s.n(line, &mv), s.int(line, i as i64));
            s.c(line, "$grp", vec![a, i])
        };
        match m {
            "finditer" => return Ok(self.block(ss, all)),
            "findall" => {
                let l0 = self.e(line, K::List(vec![]));
                ss.push(self.set(line, &r, l0));
                let v = match p.groups {
                    0 | 1 => group(self, p.groups),
                    n => {
                        let parts = (1..=n).map(|i| group(self, i)).collect();
                        self.e(line, K::Tup(parts))
                    }
                };
                let l = self.n(line, &r);
                let c = self.m(line, l, "append", vec![v]);
                let t = self.n(line, &mv);
                ss.push(S {
                    line,
                    k: SK::For(
                        t,
                        all,
                        vec![S {
                            line,
                            k: SK::Expr(c),
                        }],
                        vec![],
                    ),
                });
            }
            "sub" | "split" => {
                let pos = self.var();
                let (z, init) = (
                    self.int(line, 0),
                    if m == "sub" {
                        self.text(line, "")
                    } else {
                        self.e(line, K::List(vec![]))
                    },
                );
                ss.push(self.set(line, &pos, z));
                ss.push(self.set(line, &r, init));
                let edge = |s: &mut Self, end: bool| {
                    let (a, z, e) = (s.n(line, &mv), s.int(line, 0), s.e(line, K::Bool(end)));
                    s.c(line, "$edge", vec![a, z, e])
                };
                let to = edge(self, false);
                let (a, p0) = (self.n(line, &sv), self.n(line, &pos));
                let before = self.c(line, "$ss", vec![a, p0, to]);
                let mut body = Vec::new();
                if m == "sub" {
                    let t = self.n(line, &r);
                    body.push(S {
                        line,
                        k: SK::Aug(t, "+", before),
                    });
                    let f = xs.pop().unwrap();
                    let v = if let K::Str(t) = &f.k {
                        let parts = self.template(line, t, &mv)?;
                        self.e(line, K::FStr(parts))
                    } else if matches!(&f.k, K::Lambda(..))
                        || matches!(&f.k, K::Name(n) if self.user.contains(n))
                    {
                        let a = self.n(line, &mv);
                        self.apply(line, &f, vec![a])?
                    } else {
                        self.x(f)?
                    };
                    let t = self.n(line, &r);
                    body.push(S {
                        line,
                        k: SK::Aug(t, "+", v),
                    });
                } else {
                    let l = self.n(line, &r);
                    let c = self.m(line, l, "append", vec![before]);
                    body.push(S {
                        line,
                        k: SK::Expr(c),
                    });
                    for i in 1..=p.groups {
                        let (l, g) = (self.n(line, &r), group(self, i));
                        let c = self.m(line, l, "append", vec![g]);
                        body.push(S {
                            line,
                            k: SK::Expr(c),
                        });
                    }
                }
                let e = edge(self, true);
                body.push(self.set(line, &pos, e));
                let t = self.n(line, &mv);
                ss.push(S {
                    line,
                    k: SK::For(t, all, body, vec![]),
                });
                let (a, b, p0) = (self.n(line, &sv), self.n(line, &sv), self.n(line, &pos));
                let n = self.c(line, "len", vec![b]);
                let rest = self.c(line, "$ss", vec![a, p0, n]);
                if m == "sub" {
                    let t = self.n(line, &r);
                    ss.push(S {
                        line,
                        k: SK::Aug(t, "+", rest),
                    });
                } else {
                    let l = self.n(line, &r);
                    let c = self.m(line, l, "append", vec![rest]);
                    ss.push(S {
                        line,
                        k: SK::Expr(c),
                    });
                }
            }
            _ => return err(line, format!("re.{m}() is not available")),
        }
        let v = self.n(line, &r);
        Ok(self.block(ss, v))
    }
    /// A replacement text with `\1` and `\g<1>`.
    fn template(
        &mut self,
        line: u32,
        t: &str,
        mv: &str,
    ) -> Res<Vec<(String, Option<(E, String)>)>> {
        let (mut parts, mut text) = (Vec::new(), String::new());
        let cs: Vec<char> = t.chars().collect();
        let mut i = 0;
        while i < cs.len() {
            if cs[i] != '\\' || i + 1 == cs.len() {
                text.push(cs[i]);
                i += 1;
                continue;
            }
            let c = cs[i + 1];
            i += 2;
            let name: String = if c.is_ascii_digit() {
                c.to_string()
            } else if c == 'g' && cs.get(i) == Some(&'<') {
                let n: String = cs[i + 1..].iter().take_while(|c| **c != '>').collect();
                i += n.chars().count() + 2;
                n
            } else {
                text.push(match c {
                    'n' => '\n',
                    't' => '\t',
                    c => c,
                });
                continue;
            };
            let Some(k) = name
                .parse::<usize>()
                .ok()
                .or_else(|| self.groups.get(&name).copied())
            else {
                return err(line, format!("no group named '{name}'"));
            };
            let (a, k) = (self.n(line, mv), self.int(line, k as i64));
            let g = self.c(line, "$grp", vec![a, k]);
            parts.push((std::mem::take(&mut text), Some((g, String::new()))));
        }
        parts.push((text, None));
        Ok(parts)
    }
}

pub fn operator(n: &str) -> Option<&'static str> {
    Some(match n.strip_prefix("operator.")? {
        "add" | "concat" => "+",
        "sub" => "-",
        "mul" => "*",
        "floordiv" => "//",
        "mod" => "%",
        "pow" => "**",
        "and_" => "&",
        "or_" => "|",
        "xor" => "^",
        "lt" => "<",
        "le" => "<=",
        "gt" => ">",
        "ge" => ">=",
        "eq" => "==",
        "ne" => "!=",
        _ => return None,
    })
}

/// Every target with the value it takes, if it takes a whole one.
fn assigns(ss: &[S], f: &mut dyn FnMut(&E, Option<&E>)) {
    loops(ss, &mut |s| match &s.k {
        SK::Assign(ts, v) => ts.iter().for_each(|t| f(t, Some(v))),
        SK::For(t, ..) => f(t, None),
        _ => {}
    });
}
/// Every statement, nested ones included.
pub fn loops(ss: &[S], f: &mut dyn FnMut(&S)) {
    for s in ss {
        f(s);
        match &s.k {
            SK::For(_, _, a, b) | SK::While(_, a, b) | SK::If(_, a, b) => {
                loops(a, f);
                loops(b, f);
            }
            SK::Try(a, b, c) => {
                loops(a, f);
                loops(b, f);
                loops(c, f);
            }
            _ => {}
        }
    }
}

fn has_bare_return(ss: &[S]) -> bool {
    ss.iter().any(|s| match &s.k {
        SK::Ret(None) => true,
        SK::For(_, _, a, b) | SK::While(_, a, b) | SK::If(_, a, b) => {
            has_bare_return(a) || has_bare_return(b)
        }
        SK::Try(a, b, c) => has_bare_return(a) || has_bare_return(b) || has_bare_return(c),
        _ => false,
    })
}

/// Does every path end in a value that can be returned?
/// Library functions on plain values, the same in both modes: arguments, then the result.
/// `i` is an int, `s` text, `b` a bool.
pub fn plain(n: &str) -> Option<(&'static str, &'static str, char)> {
    Some(match n {
        "$lcm" => ("_lcm", "ii", 'i'),
        "$factorial" => ("_factorial", "i", 'i'),
        "$nperm" => ("_nperm", "ii", 'i'),
        "$ncomb" => ("_ncomb", "ii", 'i'),
        "$powmod" => ("_powmod", "iii", 'i'),
        "$bits" => ("_bits", "i", 'i'),
        "$ones" => ("_ones", "i", 'i'),
        "$esc" => ("_esc", "s", 's'),
        "$tabs" => ("_tabs", "si", 's'),
        "$ascii" => ("_ascii", "s", 'b'),
        "$printable" => ("_printable", "s", 'b'),
        "$istitle" => ("_istitle", "s", 'b'),
        "$ident" => ("_ident", "s", 'b'),
        "$replace" => ("_replacen", "sssi", 's'),
        "$rindex" => ("_rindex", "ss", 'i'),
        "$find" => ("_find3", "ssii", 'i'),
        "$rfind" => ("_rfind3", "ssii", 'i'),
        "$num" => ("_num", "is", 's'),
        "$bparts" => ("_bparts", "v", 'l'),
        "$bmake" => ("_bmake", "il", 'v'),
        "$bcmp" => ("_bcmp", "ll", 'i'),
        "$bplus" => ("_bplus", "ll", 'l'),
        "$bminus" => ("_bminus", "ll", 'l'),
        "$btimes" => ("_btimes", "ll", 'l'),
        "$bdivide" => ("_bdivide", "ll", 'q'),
        _ => return None,
    })
}
/// The type a letter in `plain` stands for.
pub fn plain_type(c: char) -> super::infer::Ty {
    use super::infer::{list, Ty};
    match c {
        'i' => Ty::Int,
        's' => Ty::Str,
        'l' => list(Ty::Int),
        // A value that carries its type, and a pair of lists.
        'v' => Ty::Tup(vec![Ty::Int, Ty::Int, Ty::Str]),
        'q' => Ty::Tup(vec![list(Ty::Int), list(Ty::Int)]),
        _ => Ty::Bool,
    }
}

pub fn tail(ss: &[S]) -> bool {
    match ss.last().map(|s| &s.k) {
        Some(SK::Ret(_) | SK::Raise(_)) => true,
        Some(SK::Expr(e)) => match &e.k {
            K::Meth(_, m, ..) => !PROCEDURES.contains(&m.as_str()),
            K::Call(n, ..) => !PROCEDURES.contains(&n.as_str()),
            K::Do(_, v) => !matches!(v.k, K::Unit),
            _ => true,
        },
        Some(SK::If(_, a, b)) => tail(a) && tail(b),
        Some(SK::Try(a, h, e)) => tail(h) && tail(if e.is_empty() { a } else { e }),
        _ => false,
    }
}
fn into_return(ss: &mut [S]) {
    let Some(s) = ss.last_mut() else { return };
    match &mut s.k {
        SK::Expr(e) => s.k = SK::Ret(Some(e.clone())),
        SK::If(_, a, b) => {
            into_return(a);
            into_return(b);
        }
        SK::Try(a, h, e) => {
            into_return(h);
            into_return(if e.is_empty() { a } else { e });
        }
        _ => {}
    }
}

pub fn walk_mut(e: &mut E, f: &mut dyn FnMut(&mut E)) {
    f(e);
    match &mut e.k {
        K::FStr(ps) => ps
            .iter_mut()
            .filter_map(|p| p.1.as_mut())
            .for_each(|p| walk_mut(&mut p.0, f)),
        K::Tup(xs) | K::List(xs) | K::Set(xs) | K::User(_, xs) => {
            xs.iter_mut().for_each(|x| walk_mut(x, f))
        }
        K::Dict(kv) => kv.iter_mut().for_each(|(a, b)| {
            walk_mut(a, f);
            walk_mut(b, f);
        }),
        K::Bin(_, a, b) | K::And(a, b) | K::Or(a, b) | K::Idx(a, b) | K::Catch(a, b) => {
            walk_mut(a, f);
            walk_mut(b, f);
        }
        K::Un(_, a) | K::Star(a) | K::Lambda(_, a) => walk_mut(a, f),
        K::Cmp(a, r) => {
            walk_mut(a, f);
            r.iter_mut().for_each(|x| walk_mut(&mut x.1, f));
        }
        K::If(a, b, c) => {
            walk_mut(a, f);
            walk_mut(b, f);
            walk_mut(c, f);
        }
        K::Call(_, xs, ks) => {
            xs.iter_mut().for_each(|x| walk_mut(x, f));
            ks.iter_mut().for_each(|x| walk_mut(&mut x.1, f));
        }
        K::Meth(r, _, xs, ks) => {
            walk_mut(r, f);
            xs.iter_mut().for_each(|x| walk_mut(x, f));
            ks.iter_mut().for_each(|x| walk_mut(&mut x.1, f));
        }
        K::Slice(a, ps) => {
            walk_mut(a, f);
            ps.iter_mut().flatten().for_each(|x| walk_mut(x, f));
        }
        K::Comp(_, a, b, cs) => {
            walk_mut(a, f);
            if let Some(b) = b {
                walk_mut(b, f);
            }
            for c in cs {
                match c {
                    Clause::For(t, i) => {
                        walk_mut(t, f);
                        walk_mut(i, f);
                    }
                    Clause::If(c) => walk_mut(c, f),
                }
            }
        }
        K::Do(ss, v) => {
            walk_stmts_mut(ss, f);
            walk_mut(v, f);
        }
        _ => {}
    }
}
pub fn walk_stmts_mut(ss: &mut [S], f: &mut dyn FnMut(&mut E)) {
    for s in ss {
        match &mut s.k {
            SK::Expr(e) | SK::Assert(e) | SK::Del(e) | SK::Note(e, _) | SK::Ret(Some(e)) => {
                walk_mut(e, f)
            }
            SK::Assign(ts, v) => {
                walk_mut(v, f);
                ts.iter_mut().for_each(|t| walk_mut(t, f));
            }
            SK::Aug(t, _, v) => {
                walk_mut(t, f);
                walk_mut(v, f);
            }
            SK::For(t, i, a, b) => {
                walk_mut(i, f);
                walk_mut(t, f);
                walk_stmts_mut(a, f);
                walk_stmts_mut(b, f);
            }
            SK::While(c, a, b) | SK::If(c, a, b) => {
                walk_mut(c, f);
                walk_stmts_mut(a, f);
                walk_stmts_mut(b, f);
            }
            SK::Try(a, b, c) => {
                walk_stmts_mut(a, f);
                walk_stmts_mut(b, f);
                walk_stmts_mut(c, f);
            }
            _ => {}
        }
    }
}
/// The expressions of one statement, without the statements nested in it.
pub fn visit_heads(s: &S, f: &mut dyn FnMut(&E)) {
    let k = match &s.k {
        SK::For(t, i, ..) => SK::Assign(vec![t.clone()], i.clone()),
        SK::While(c, ..) | SK::If(c, ..) => SK::Expr(c.clone()),
        SK::Try(..) => return,
        k => k.clone(),
    };
    visit(&[S { line: s.line, k }], f);
}
/// Read-only visit, through a clone so that one traversal defines the order.
pub fn visit(ss: &[S], f: &mut dyn FnMut(&E)) {
    walk_stmts_mut(&mut ss.to_vec(), &mut |e| f(e));
}
pub fn visit_e(e: &E, f: &mut dyn FnMut(&E)) {
    walk_mut(&mut e.clone(), &mut |e| f(e));
}

fn rename(e: &mut E, map: &BTreeMap<String, String>) {
    if map.is_empty() {
        return;
    }
    walk_mut(e, &mut |x| {
        if let K::Name(n) = &mut x.k {
            if let Some(v) = map.get(n) {
                *n = v.clone();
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

pub fn target_names(t: &E, out: &mut Names) {
    match &t.k {
        K::Name(n) => {
            out.insert(n.clone());
        }
        K::Tup(xs) | K::List(xs) => xs.iter().for_each(|x| target_names(x, out)),
        K::Star(x) => target_names(x, out),
        _ => {}
    }
}
/// The variable at the root of `x`, `x[i]`, `x[i][j]`, ...
pub fn root(e: &E) -> Option<&str> {
    match &e.k {
        K::Name(n) => Some(n),
        K::Idx(a, _) => root(a),
        K::Do(_, v) => root(v),
        _ => None,
    }
}
pub const MUTATORS: [&str; 18] = [
    "$fill",
    "$set",
    "popitem",
    "move_to_end",
    "append",
    "add",
    "extend",
    "insert",
    "remove",
    "discard",
    "clear",
    "update",
    "reverse",
    "appendleft",
    "$push",
    "pop",
    "popleft",
    "sort",
];

/// Names bound directly, and names whose value is updated in place.
pub fn writes(ss: &[S], bound: &mut Names, changed: &mut Names) {
    fn target(t: &E, bound: &mut Names, changed: &mut Names) {
        match &t.k {
            K::Idx(..) => {
                if let Some(r) = root(t) {
                    changed.insert(r.to_owned());
                }
            }
            K::Tup(xs) | K::List(xs) => xs.iter().for_each(|x| target(x, bound, changed)),
            _ => target_names(t, bound),
        }
    }
    fn go(ss: &[S], bound: &mut Names, changed: &mut Names) {
        for s in ss {
            match &s.k {
                SK::Assign(ts, _) => ts.iter().for_each(|t| target(t, bound, changed)),
                SK::Aug(t, ..) => target(t, bound, changed),
                SK::Del(t) => {
                    if let Some(r) = root(t) {
                        changed.insert(r.to_owned());
                    }
                }
                SK::For(t, _, a, b) => {
                    target(t, bound, changed);
                    go(a, bound, changed);
                    go(b, bound, changed);
                }
                SK::While(_, a, b) | SK::If(_, a, b) => {
                    go(a, bound, changed);
                    go(b, bound, changed);
                }
                SK::Try(a, b, c) => {
                    go(a, bound, changed);
                    go(b, bound, changed);
                    go(c, bound, changed);
                }
                _ => {}
            }
        }
    }
    go(ss, bound, changed);
    let (mut b2, mut c2) = (Names::new(), Names::new());
    visit(ss, &mut |e| match &e.k {
        K::Do(inner, _) => go(inner, &mut b2, &mut c2),
        K::Meth(r, m, ..) if MUTATORS.contains(&m.as_str()) => {
            if let Some(r) = root(r) {
                c2.insert(r.to_owned());
            }
        }
        _ => {}
    });
    bound.extend(b2);
    changed.extend(c2);
}

/// What name resolution learned about a function.
#[derive(Clone, Default, Debug)]
pub struct Info {
    pub root: usize,
    pub captures: Names,
    pub changes: Names,
    pub calls: BTreeSet<usize>,
    /// Reachable from a `try` body or the left of `??`: failure is a value.
    pub fails: bool,
    pub recursive: bool,
}

/// `globals` are variables that every function shares; their unique names start with '%'.
pub fn resolve(funs: &mut [Fun], globals: &Names) -> Res<Vec<Info>> {
    let mut top = BTreeMap::new();
    let mut kids: Vec<BTreeMap<String, usize>> = vec![BTreeMap::new(); funs.len()];
    for (i, f) in funs.iter().enumerate() {
        let m = match f.parent {
            None if f.test => continue,
            None => &mut top,
            Some(p) => &mut kids[p],
        };
        if m.insert(f.name.clone(), i).is_some() {
            return err(f.line, format!("'{}' is defined twice", f.name));
        }
    }
    let mut info = vec![Info::default(); funs.len()];
    let mut scopes: Vec<BTreeMap<String, String>> = Vec::new();
    let mut locals: Vec<Names> = Vec::new();
    let heads: Vec<_> = funs
        .iter()
        .map(|f| {
            (
                f.name.clone(),
                f.params
                    .iter()
                    .map(|p| (p.0.clone(), p.2.clone()))
                    .collect::<Vec<_>>(),
                f.parent,
            )
        })
        .collect();
    for i in 0..funs.len() {
        let parent = funs[i].parent;
        info[i].root = parent.map_or(i, |p| info[p].root);
        let outer = match parent {
            Some(p) => scopes[p].clone(),
            None if funs[i].test => BTreeMap::new(),
            None => globals
                .iter()
                .map(|g| (g.clone(), format!("%{g}")))
                .collect(),
        };
        let (mut bound, mut changed) = (Names::new(), Names::new());
        writes(&funs[i].body, &mut bound, &mut changed);
        let mut declared = Names::new();
        let mut loops = Names::new();
        scan(&funs[i].body, &mut declared, &mut loops);
        if let Some(n) = declared.iter().find(|n| !outer.contains_key(*n)) {
            return err(
                funs[i].line,
                format!("'{n}' is a global: keep changing state in a function"),
            );
        }
        let params: Names = funs[i].params.iter().map(|p| p.0.clone()).collect();
        let mut mine = params.clone();
        for n in bound {
            let outside = outer.contains_key(&n)
                && (n.starts_with('$')
                    || declared.contains(&n)
                    || (!loops.contains(&n) && reads_first(&funs[i].body, &n)));
            if params.contains(&n) || !outside {
                mine.insert(n);
            }
        }
        let mut scope = outer;
        let mut own = Names::new();
        for n in mine {
            let u = if parent.is_some() {
                format!("{n}'{i}")
            } else if funs[i].test && globals.contains(&n) {
                format!("%{n}")
            } else {
                n.clone()
            };
            own.insert(u.clone());
            scope.insert(n, u);
        }
        for p in &mut funs[i].params {
            p.0 = scope[&p.0].clone();
        }
        // `def g` and `g = ...`: which one a call means is only known when it runs.
        if let Some(n) = kids[i]
            .keys()
            .find(|n| scope.get(*n).is_some_and(|u| own.contains(u)))
        {
            return err(funs[i].line, format!("'{n}' is a function and a variable"));
        }
        // Rewrite names and calls.
        let mut problem = None;
        let mut calls = BTreeSet::new();
        let mut used = Names::new();
        let find = |n: &str| {
            let mut s = Some(i);
            while let Some(k) = s {
                if let Some(f) = kids[k].get(n) {
                    return Some(*f);
                }
                s = heads[k].2;
            }
            top.get(n).copied()
        };
        // Types of defaults come from the defaults themselves, so their calls need a target as well.
        for p in funs[i].params.iter_mut() {
            if let Some(d) = &mut p.2 {
                walk_mut(d, &mut |e| {
                    if let K::Call(n, xs, ks) = &mut e.k {
                        if let (Some(f), true) = (find(n), ks.is_empty()) {
                            if heads[f].1.len() == xs.len() {
                                calls.insert(f);
                                e.k = K::User(f, std::mem::take(xs));
                            }
                        }
                    }
                });
            }
        }
        let mut body = std::mem::take(&mut funs[i].body);
        let mut extra = 0usize;
        walk_stmts_mut(&mut body, &mut |e| {
            let line = e.line;
            match &mut e.k {
                K::Name(n) => {
                    if let Some(u) = scope.get(n) {
                        *n = u.clone();
                        used.insert(u.clone());
                    } else if let Some(f) = find(n) {
                        if heads[f].1.is_empty() {
                            calls.insert(f);
                            e.k = K::User(f, vec![]);
                        } else if problem.is_none() {
                            problem = Some((line, format!("'{n}' is a function: call it")));
                        }
                    } else if problem.is_none() {
                        problem = Some((line, format!("unknown name '{n}'")));
                    }
                }
                K::Call(n, xs, ks) => {
                    if let Some(f) = find(n) {
                        calls.insert(f);
                        let ps = &heads[f].1;
                        let mut args: Vec<Option<E>> =
                            std::mem::take(xs).into_iter().map(Some).collect();
                        if args.len() > ps.len() {
                            problem.get_or_insert((
                                line,
                                format!("'{n}' takes {} arguments, found {}", ps.len(), args.len()),
                            ));
                            return;
                        }
                        args.resize(ps.len(), None);
                        for (k, v) in std::mem::take(ks) {
                            match ps.iter().position(|p| p.0 == k) {
                                Some(j) => args[j] = Some(v),
                                None => {
                                    problem.get_or_insert((
                                        line,
                                        format!("'{n}' has no parameter '{k}'"),
                                    ));
                                }
                            }
                        }
                        for (j, a) in args.iter_mut().enumerate() {
                            if a.is_none() {
                                *a = ps[j].1.clone();
                                if let Some(a) = a {
                                    extra += 1;
                                    a.id = usize::MAX / 2 + i * 100_000 + extra;
                                }
                            }
                            if a.is_none() {
                                problem.get_or_insert((
                                    line,
                                    format!("'{n}' is missing argument '{}'", ps[j].0),
                                ));
                                return;
                            }
                        }
                        e.k = K::User(f, args.into_iter().flatten().collect());
                    }
                }
                _ => {}
            }
        });
        funs[i].body = body;
        if let Some((line, m)) = problem {
            return err(line, m);
        }
        info[i].calls = calls;
        info[i].captures = used.difference(&own).cloned().collect();
        let (mut b, mut c) = (Names::new(), Names::new());
        writes(&funs[i].body, &mut b, &mut c);
        let _ = changed;
        info[i].changes = b
            .union(&c)
            .filter(|n| !own.contains(*n) && info[i].captures.contains(*n))
            .cloned()
            .collect();
        if funs[i].test {
            own.extend(["%$k", "%$i", "%$m"].map(str::to_owned));
        }
        scopes.push(scope);
        locals.push(own);
    }
    // Captures, changes and failure flow along calls.
    loop {
        let mut again = false;
        for i in 0..funs.len() {
            for f in info[i].calls.clone() {
                let (c, m) = (info[f].captures.clone(), info[f].changes.clone());
                for n in c {
                    again |= !locals[i].contains(&n) && info[i].captures.insert(n);
                }
                for n in m {
                    again |= !locals[i].contains(&n) && info[i].changes.insert(n);
                }
            }
        }
        if !again {
            break;
        }
    }
    let mut hot = BTreeSet::new();
    for f in funs.iter() {
        guarded(&f.body, false, &mut hot);
    }
    while let Some(f) = hot.pop_first() {
        if !info[f].fails {
            info[f].fails = true;
            hot.extend(info[f].calls.iter().copied());
        }
    }
    if globals.contains("$k") {
        for i in info.iter_mut().filter(|i| i.fails) {
            for n in ["%$i", "%$k"] {
                i.captures.insert(n.to_owned());
                i.changes.insert(n.to_owned());
            }
        }
    }
    for i in 0..funs.len() {
        let mut seen = BTreeSet::new();
        let mut todo: Vec<usize> = info[i].calls.iter().copied().collect();
        while let Some(f) = todo.pop() {
            if seen.insert(f) {
                todo.extend(info[f].calls.iter().copied());
            }
        }
        info[i].recursive = seen.contains(&i);
    }
    Ok(info)
}

pub fn scan(ss: &[S], declared: &mut Names, loops: &mut Names) {
    for s in ss {
        match &s.k {
            SK::Outer(ns) => declared.extend(ns.iter().cloned()),
            SK::For(t, _, a, b) => {
                target_names(t, loops);
                scan(a, declared, loops);
                scan(b, declared, loops);
            }
            SK::While(_, a, b) | SK::If(_, a, b) => {
                scan(a, declared, loops);
                scan(b, declared, loops);
            }
            SK::Try(a, b, c) => {
                scan(a, declared, loops);
                scan(b, declared, loops);
                scan(c, declared, loops);
            }
            _ => {}
        }
    }
}

/// A name read before it is assigned cannot be a new local.
pub fn reads_first(ss: &[S], n: &str) -> bool {
    fn ex(e: &E, n: &str) -> bool {
        let mut hit = false;
        visit_e(e, &mut |x| hit |= matches!(&x.k, K::Name(m) if m == n));
        hit
    }
    fn target(t: &E, n: &str) -> Option<bool> {
        match &t.k {
            K::Name(m) if m == n => Some(false),
            K::Tup(xs) | K::List(xs) => xs.iter().find_map(|x| target(x, n)),
            K::Star(x) => target(x, n),
            K::Name(_) => None,
            _ => ex(t, n).then_some(true),
        }
    }
    fn go(ss: &[S], n: &str) -> Option<bool> {
        for s in ss {
            let r = match &s.k {
                SK::Expr(e) | SK::Assert(e) | SK::Del(e) | SK::Ret(Some(e)) => {
                    ex(e, n).then_some(true)
                }
                SK::Assign(ts, v) => ex(v, n)
                    .then_some(true)
                    .or_else(|| ts.iter().find_map(|t| target(t, n))),
                SK::Aug(t, _, v) => (ex(v, n) || ex(t, n)).then_some(true),
                SK::For(t, i, a, b) => ex(i, n)
                    .then_some(true)
                    .or_else(|| target(t, n))
                    .or_else(|| go(a, n))
                    .or_else(|| go(b, n)),
                SK::While(c, a, b) | SK::If(c, a, b) => ex(c, n)
                    .then_some(true)
                    .or_else(|| go(a, n))
                    .or_else(|| go(b, n)),
                SK::Try(a, b, c) => go(a, n).or_else(|| go(b, n)).or_else(|| go(c, n)),
                _ => None,
            };
            if r.is_some() {
                return r;
            }
        }
        None
    }
    go(ss, n) == Some(true)
}

fn guarded(ss: &[S], on: bool, out: &mut BTreeSet<usize>) {
    fn ex(e: &E, on: bool, out: &mut BTreeSet<usize>) {
        if on {
            visit_e(e, &mut |x| {
                if let K::User(f, _) = &x.k {
                    out.insert(*f);
                }
            });
            return;
        }
        visit_e(e, &mut |x| match &x.k {
            K::Catch(a, _) => ex(a, true, out),
            K::Do(ss, _) => guarded(ss, false, out),
            _ => {}
        });
    }
    for s in ss {
        match &s.k {
            SK::Expr(e) | SK::Assert(e) | SK::Del(e) | SK::Ret(Some(e)) => ex(e, on, out),
            SK::Assign(ts, v) => {
                ex(v, on, out);
                ts.iter().for_each(|t| ex(t, on, out));
            }
            SK::Aug(t, _, v) => {
                ex(t, on, out);
                ex(v, on, out);
            }
            SK::For(_, i, a, b) => {
                ex(i, on, out);
                guarded(a, on, out);
                guarded(b, on, out);
            }
            SK::While(c, a, b) | SK::If(c, a, b) => {
                ex(c, on, out);
                guarded(a, on, out);
                guarded(b, on, out);
            }
            SK::Try(a, h, e) => {
                guarded(a, true, out);
                guarded(h, on, out);
                guarded(e, on, out);
            }
            _ => {}
        }
    }
}

/// A built-in type beside a comparison.
fn is_type(e: &E) -> bool {
    matches!(&e.k, K::Call(n, ..) if n == "$type")
}
