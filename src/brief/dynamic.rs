//! The fallback for programs that static types cannot describe.
//!
//! Values become `(tag, integer, text)` and lists, tuples, dicts and sets live in two shared heaps,
//! so names share objects and values change type exactly as in Python. Every operation turns into a
//! call to `dynamic.brief`, which is itself ordinary typed `!brief`; nothing below needs to know.

use super::parse::{Ann, Fun, Parser, E, K, S, SK};
use super::sugar::{visit, Names, Sugar};
use super::{err, Res};
use std::collections::{BTreeMap, BTreeSet};

const TEXT: &str = include_str!("dynamic.brief");

struct Dyn {
    ids: usize,
    fresh: usize,
    user: Names,
    arity: BTreeMap<String, usize>,
    /// The program holds iterators: a loop takes from them only what it reaches.
    iters: bool,
}

/// Rewrites `funs` in place and appends the runtime functions they need. Returns the global names.
pub fn rewrite(funs: &mut Vec<Fun>, ids: usize) -> Res<Names> {
    let mut p = Parser::new(TEXT, 1)?;
    p.ids = ids;
    p.module()?;
    let mut runtime = p.funs;
    let mut s = Sugar::new(p.ids, &mut runtime, p.tables, false)?;
    for f in &mut runtime {
        s.body(f)?;
    }
    let mut d = Dyn {
        ids: s.ids(),
        fresh: 0,
        user: funs.iter().map(|f| f.name.clone()).collect(),
        arity: runtime
            .iter()
            .map(|f| (f.name.clone(), f.params.len()))
            .collect(),
        iters: false,
    };
    for f in funs.iter() {
        visit(&f.body, &mut |e| {
            d.iters |= matches!(&e.k, K::Call(n, ..) if n == "$iter" || n == "$next");
        });
    }
    let mut globals = Names::from(["_d_lists".to_owned(), "_d_dicts".to_owned()]);
    let mut start = Vec::new();
    for n in ["_d_lists", "_d_dicts"] {
        let l = d.e(0, K::List(vec![]));
        start.push(d.set(0, n, l));
    }
    for f in funs.iter_mut().filter(|f| f.constant) {
        let name = f.name.clone();
        f.name.push('\'');
        let body = std::mem::take(&mut f.body);
        if let Some(S {
            k: SK::Ret(Some(v)),
            ..
        }) = body.into_iter().next()
        {
            let v = d.x(v)?;
            start.push(d.set(f.line, &name, v));
            globals.insert(name);
        }
    }
    let value = Ann::Tup(vec![Ann::Int, Ann::Int, Ann::Str]);
    for f in funs.iter_mut() {
        let body = std::mem::take(&mut f.body);
        f.ret = None;
        for p in &mut f.params {
            // Known here, also where nothing calls the function.
            // The parts of a caught exception stay as they are.
            p.1 = Some(match &p.0 {
                n if n.ends_with("$k") => Ann::Str,
                n if n.ends_with("$i") => Ann::Bool,
                _ => value.clone(),
            });
            if let Some(v) = p.2.take() {
                p.2 = Some(d.x(v)?);
            }
        }
        if f.test {
            f.body = start.iter().map(|s| d.again(s)).collect();
            let n = body.len();
            for (i, s) in body.into_iter().enumerate() {
                let last = i + 1 == n;
                match s.k {
                    SK::Expr(e) if last => {
                        let e = d.outcome(e)?;
                        f.body.push(S {
                            line: s.line,
                            k: SK::Expr(e),
                        });
                    }
                    k => d.stmt(S { line: s.line, k }, &mut f.body)?,
                }
            }
            continue;
        }
        f.body = d.stmts(body)?;
        let none = d.none(f.line);
        f.body.push(S {
            line: f.line,
            k: SK::Ret(Some(none)),
        });
    }
    // Only the runtime functions that are reachable.
    let index: BTreeMap<String, usize> = runtime
        .iter()
        .enumerate()
        .map(|(i, f)| (f.name.clone(), i))
        .collect();
    let mut need = BTreeSet::new();
    let calls = |f: &Fun, next: &mut Vec<usize>| {
        let mut one = |e: &E| {
            if let K::Call(n, ..) = &e.k {
                next.extend(index.get(n));
            }
        };
        visit(&f.body, &mut one);
        f.params
            .iter()
            .filter_map(|p| p.2.as_ref())
            .for_each(|d| super::sugar::visit_e(d, &mut one));
    };
    let mut next = Vec::new();
    funs.iter().for_each(|f| calls(f, &mut next));
    while let Some(i) = next.pop() {
        if need.insert(i) {
            calls(&runtime[i], &mut next);
        }
    }
    funs.extend(
        runtime
            .into_iter()
            .enumerate()
            .filter(|(i, _)| need.contains(i))
            .map(|x| x.1),
    );
    Ok(globals)
}

impl Dyn {
    fn e(&mut self, line: u32, k: K) -> E {
        self.ids += 1;
        E {
            id: self.ids,
            line,
            k,
        }
    }
    fn n(&mut self, line: u32, n: &str) -> E {
        self.e(line, K::Name(n.into()))
    }
    fn var(&mut self) -> String {
        self.fresh += 1;
        format!("$y{}", self.fresh)
    }
    fn set(&mut self, line: u32, n: &str, v: E) -> S {
        let t = self.n(line, n);
        S {
            line,
            k: SK::Assign(vec![t], v),
        }
    }
    fn again(&mut self, s: &S) -> S {
        let mut one = vec![s.clone()];
        let mut ids = self.ids;
        super::sugar::walk_stmts_mut(&mut one, &mut |e| {
            ids += 1;
            e.id = ids;
        });
        self.ids = ids;
        one.pop().unwrap()
    }
    fn c(&mut self, line: u32, n: &str, xs: Vec<E>) -> E {
        self.e(line, K::Call(n.into(), xs, vec![]))
    }
    fn int(&mut self, line: u32, n: i64) -> E {
        self.e(line, K::Int(n))
    }
    fn value(&mut self, line: u32, tag: i64, n: E, s: E) -> E {
        let t = self.int(line, tag);
        self.e(line, K::Tup(vec![t, n, s]))
    }
    fn number(&mut self, line: u32, n: E) -> E {
        let s = self.e(line, K::Str(String::new()));
        self.value(line, 2, n, s)
    }
    fn mark(&mut self, line: u32, tag: i64) -> E {
        let (z, s) = (self.int(line, 0), self.e(line, K::Str(String::new())));
        self.value(line, tag, z, s)
    }
    fn none(&mut self, line: u32) -> E {
        self.mark(line, 0)
    }
    fn words(&mut self, line: u32, s: E) -> E {
        let z = self.int(line, 0);
        self.value(line, 3, z, s)
    }
    fn xs(&mut self, xs: Vec<E>) -> Res<Vec<E>> {
        xs.into_iter().map(|x| self.x(x)).collect()
    }
    fn list(&mut self, line: u32, xs: Vec<E>) -> Res<E> {
        let xs = self.xs(xs)?;
        Ok(self.e(line, K::List(xs)))
    }

    /// A condition, as a plain Bool.
    fn cond(&mut self, e: E) -> Res<E> {
        let line = e.line;
        Ok(match e.k {
            K::Bool(b) => self.e(line, K::Bool(b)),
            K::Un("not", a) => {
                let a = self.cond(*a)?;
                self.e(line, K::Un("not", Box::new(a)))
            }
            K::And(a, b) => {
                let (a, b) = (self.cond(*a)?, self.cond(*b)?);
                self.e(line, K::And(Box::new(a), Box::new(b)))
            }
            K::Or(a, b) => {
                let (a, b) = (self.cond(*a)?, self.cond(*b)?);
                self.e(line, K::Or(Box::new(a), Box::new(b)))
            }
            K::Cmp(a, rest) => {
                let a = self.x(*a)?;
                self.chain(line, a, rest)?
            }
            K::Call(n, xs, _) if n == "$kind" => self.c(line, &n, xs),
            K::Call(n, mut xs, _) if n == "$is" && !self.user.contains(&n) => {
                let names = xs.pop().unwrap();
                let v = self.x(xs.pop().unwrap())?;
                self.c(line, "_d_is", vec![v, names])
            }
            k => {
                let v = self.x(E { k, ..e })?;
                self.c(line, "_d_t", vec![v])
            }
        })
    }
    fn chain(&mut self, line: u32, l: E, mut rest: Vec<(&'static str, E)>) -> Res<E> {
        let (op, r) = rest.remove(0);
        let r = self.x(r)?;
        let (f, not) = match op {
            "==" => ("_d_eq", false),
            "!=" => ("_d_eq", true),
            "is" => ("_d_one", false),
            "is not" => ("_d_one", true),
            "<" => ("_d_lt", false),
            "<=" => ("_d_le", false),
            ">" => ("_d_gt", false),
            ">=" => ("_d_ge", false),
            "in" => ("_d_in", false),
            _ => ("_d_in", true),
        };
        let (r, more) = if rest.is_empty() {
            (r, None)
        } else {
            let t = self.var();
            let (set, a, b) = (self.set(line, &t, r), self.n(line, &t), self.n(line, &t));
            (self.e(line, K::Do(vec![set], Box::new(a))), Some(b))
        };
        let mut c = self.c(line, f, vec![l, r]);
        if not {
            c = self.e(line, K::Un("not", Box::new(c)));
        }
        Ok(match more {
            None => c,
            Some(m) => {
                let next = self.chain(line, m, rest)?;
                self.e(line, K::And(Box::new(c), Box::new(next)))
            }
        })
    }
    /// The last line of a test. As with static types, a list equals a tuple of the same parts.
    fn outcome(&mut self, e: E) -> Res<E> {
        let line = e.line;
        if let K::Cmp(a, r) = e.k {
            if r.len() == 1 && r[0].0 == "==" {
                let a = self.x(*a)?;
                let b = self.x(r.into_iter().next().unwrap().1)?;
                return Ok(self.c(line, "_d_same", vec![a, b]));
            }
            return self.cond(E {
                k: K::Cmp(a, r),
                ..e
            });
        }
        self.cond(e)
    }

    /// Any expression, as a `(tag, integer, text)` value.
    fn x(&mut self, e: E) -> Res<E> {
        let line = e.line;
        Ok(match e.k {
            K::Int(n) => {
                let n = self.int(line, n);
                self.number(line, n)
            }
            K::Bool(b) => {
                let (n, s) = (
                    self.int(line, i64::from(b)),
                    self.e(line, K::Str(String::new())),
                );
                self.value(line, 1, n, s)
            }
            K::Str(s) => {
                let s = self.e(line, K::Str(s));
                self.words(line, s)
            }
            K::Unit | K::None => self.none(line),
            K::Bytes(_) => return err(line, "bytes need static types here"),
            k @ K::Name(_) => self.e(line, k),
            K::FStr(ps) => {
                let mut out = Vec::new();
                for (t, v) in ps {
                    let v = match v {
                        Some((v, spec)) => Some((self.field(v, &spec)?, String::new())),
                        None => None,
                    };
                    out.push((t, v));
                }
                let s = self.e(line, K::FStr(out));
                self.words(line, s)
            }
            K::Tup(ref xs) | K::List(ref xs) if xs.is_empty() => {
                let tag = if matches!(e.k, K::Tup(_)) { 5 } else { 4 };
                let (t, l) = (self.int(line, tag), self.e(line, K::List(vec![])));
                self.c(line, "_d_new", vec![t, l])
            }
            K::Tup(xs) => {
                let (t, l) = (self.int(line, 5), self.list(line, xs)?);
                self.c(line, "_d_new", vec![t, l])
            }
            K::List(xs) => {
                let (t, l) = (self.int(line, 4), self.list(line, xs)?);
                self.c(line, "_d_new", vec![t, l])
            }
            K::Set(xs) => {
                let l = self.list(line, xs)?;
                self.c(line, "_d_set", vec![l])
            }
            K::Dict(kv) => {
                let mut ps = Vec::new();
                for (k, v) in kv {
                    let p = vec![self.x(k)?, self.x(v)?];
                    ps.push(self.e(line, K::Tup(p)));
                }
                let (l, z, n) = (
                    self.e(line, K::List(ps)),
                    self.int(line, 0),
                    self.none(line),
                );
                self.c(line, "_d_dict", vec![l, z, n])
            }
            K::Bin(_, a, b)
                if [&a, &b]
                    .iter()
                    .any(|x| matches!(&x.k, K::Call(n, ..) if n == "$float")) =>
            {
                return err(line, "no floats: scale to integers")
            }
            K::Bin(op, a, b) => {
                let (a, b) = (self.x(*a)?, self.x(*b)?);
                self.c(line, operator(op), vec![a, b])
            }
            K::Un("not", _) | K::Cmp(..) => {
                let c = self.cond(e)?;
                self.c(line, "_d_b", vec![c])
            }
            K::Un(op, a) => {
                let a = self.x(*a)?;
                self.c(line, if op == "-" { "_d_neg" } else { "_d_inv" }, vec![a])
            }
            k @ (K::And(..) | K::Or(..)) => {
                let (and, a, b) = match k {
                    K::And(a, b) => (true, a, b),
                    K::Or(a, b) => (false, a, b),
                    _ => unreachable!(),
                };
                let t = self.var();
                let a = self.x(*a)?;
                let b = self.x(*b)?;
                let (set, t1, t2) = (self.set(line, &t, a), self.n(line, &t), self.n(line, &t));
                let c = self.c(line, "_d_t", vec![t1]);
                let c = self.e(line, K::Do(vec![set], Box::new(c)));
                self.e(
                    line,
                    if and {
                        K::If(Box::new(c), Box::new(b), Box::new(t2))
                    } else {
                        K::If(Box::new(c), Box::new(t2), Box::new(b))
                    },
                )
            }
            K::If(c, a, b) => {
                let (c, a, b) = (self.cond(*c)?, self.x(*a)?, self.x(*b)?);
                self.e(line, K::If(Box::new(c), Box::new(a), Box::new(b)))
            }
            K::Catch(a, b) => {
                let (a, b) = (self.x(*a)?, self.x(*b)?);
                self.e(line, K::Catch(Box::new(a), Box::new(b)))
            }
            K::Do(ss, v) => {
                let ss = self.stmts(ss)?;
                let v = self.x(*v)?;
                self.e(line, K::Do(ss, Box::new(v)))
            }
            K::Idx(a, i) => {
                let (a, i) = (self.x(*a)?, self.x(*i)?);
                self.c(line, "_d_idx", vec![a, i])
            }
            K::Slice(a, ps) => {
                let mut v = vec![self.x(*a)?];
                for p in ps {
                    v.push(match p {
                        Some(p) => self.x(p)?,
                        None => self.none(line),
                    });
                }
                self.c(line, "_d_slice", v)
            }
            K::Call(n, xs, ks) if self.user.contains(&n) => {
                let xs = self.xs(xs)?;
                let ks = ks
                    .into_iter()
                    .map(|(k, v)| Ok((k, self.x(v)?)))
                    .collect::<Res<_>>()?;
                self.e(line, K::Call(n, xs, ks))
            }
            K::Call(n, xs, _) => self.call(line, &n, xs)?,
            K::Meth(r, m, xs, _) => {
                let f = format!("_d_m_{}", m.trim_start_matches('$'));
                let Some(&want) = self.arity.get(&f) else {
                    return err(line, format!("no method '.{m}()'"));
                };
                if xs.len() + 1 > want {
                    return err(line, format!(".{m}() got {} arguments", xs.len()));
                }
                let mut v = vec![self.x(*r)?];
                v.extend(self.xs(xs)?);
                while v.len() < want {
                    let tag = if m == "pop" && v.len() == 2 { 9 } else { 0 };
                    v.push(self.mark(line, tag));
                }
                self.c(line, &f, v)
            }
            _ => return err(line, "unexpected form"),
        })
    }

    /// A call of a runtime function on values.
    fn of(&mut self, line: u32, f: &str, xs: Vec<E>) -> Res<E> {
        let xs = self.xs(xs)?;
        Ok(self.c(line, f, xs))
    }
    fn call(&mut self, line: u32, n: &str, mut xs: Vec<E>) -> Res<E> {
        Ok(match n {
            "$any" => return self.x(xs.pop().unwrap()),
            "$kname" => {
                let k = xs.pop().unwrap();
                self.words(line, k)
            }
            "$exc" => self.c(line, "_d_exc", xs),
            "$excs" => self.c(line, "_d_excs", xs),
            "$iter" => self.of(line, "_d_iter", xs)?,
            "$next" => self.of(line, "_d_next", xs)?,
            "$more" => {
                let c = self.of(line, "_d_more", xs)?;
                self.c(line, "_d_b", vec![c])
            }
            "$typeof" => self.of(line, "_d_typeof", xs)?,
            "$typename" => self.of(line, "_d_typename", xs)?,
            "$type" => self.c(line, "_d_type", xs),
            // Library functions that also take integers beyond 64 bits.
            "$big" => self.c(line, "_b_parse", xs),
            "$num" => {
                let f = xs.pop().unwrap();
                let v = self.x(xs.pop().unwrap())?;
                let s = self.c(line, "_b_num", vec![v, f]);
                self.c(line, "_d_w", vec![s])
            }
            "$powmod" => {
                let xs = self.xs(xs)?;
                self.c(line, "_b_powmod", xs)
            }
            "$bits" => {
                let xs = self.xs(xs)?;
                self.c(line, "_b_length", xs)
            }
            "$object" => self.c(line, "_d_object", xs),
            "$isa" => {
                let c = self.of(line, "_d_isa", xs)?;
                self.c(line, "_d_b", vec![c])
            }
            "$isobject" => {
                let t = xs.pop().unwrap();
                let v = self.x(xs.pop().unwrap())?;
                let c = self.c(line, "_d_isobject", vec![v, t]);
                self.c(line, "_d_b", vec![c])
            }
            "$excr" => self.c(line, "_d_excr", xs),
            "$excsr" => self.c(line, "_d_excsr", xs),
            "$excrepr" => self.c(line, "_d_excrepr", xs),
            "$excargs" => self.c(line, "_d_excargs", xs),
            _ if super::sugar::plain(n).is_some() => {
                let (_, args, ret) = super::sugar::plain(n).unwrap();
                let xs = xs.into_iter().zip(args.chars()).map(|(x, c)| {
                    let x = self.x(x)?;
                    Ok(self.c(line, if c == 'i' { "_d_i" } else { "_d_s" }, vec![x]))
                });
                let xs = xs.collect::<Res<_>>()?;
                let v = self.c(line, n, xs);
                match ret {
                    's' => self.words(line, v),
                    'b' => self.c(line, "_d_b", vec![v]),
                    _ => self.number(line, v),
                }
            }
            "$is" | "$kind" => {
                let c = self.cond(E {
                    id: 0,
                    line,
                    k: K::Call(n.into(), xs, vec![]),
                })?;
                self.c(line, "_d_b", vec![c])
            }
            "$ddict" => {
                let kind = xs.pop().unwrap();
                let t = self.x(xs.pop().unwrap())?;
                let l = self.e(line, K::List(vec![]));
                self.c(line, "_d_dict", vec![l, kind, t])
            }
            "print" => {
                let parts = xs.into_iter().map(|x| self.x(x)).collect::<Res<Vec<_>>>()?;
                let parts = parts
                    .into_iter()
                    .map(|x| self.c(line, "_d_str", vec![x]))
                    .collect();
                let out = self.c(line, "print", parts);
                let v = self.none(line);
                self.e(
                    line,
                    K::Do(
                        vec![S {
                            line,
                            k: SK::Expr(out),
                        }],
                        Box::new(v),
                    ),
                )
            }
            // The compiled pattern stays a plain list.
            "$rxone" | "$rxall" => {
                let rest = xs.split_off(2);
                xs.extend(self.xs(rest)?);
                self.c(line, &format!("_d_{}", &n[1..]), xs)
            }
            "min" | "max" | "range" | "enumerate" | "zip" => {
                let l = self.list(line, xs)?;
                self.c(line, &format!("_d_c_{n}"), vec![l])
            }
            "float" | "round" | "sqrt" => return err(line, "no floats: scale to integers"),
            _ => {
                let f = format!("_d_c_{}", n.trim_start_matches('$'));
                match self.arity.get(&f) {
                    None => return err(line, format!("unknown function '{n}'")),
                    Some(k) if *k != xs.len() => {
                        return err(line, format!("{n}() got {} arguments", xs.len()))
                    }
                    _ => {}
                }
                let xs = self.xs(xs)?;
                self.c(line, &f, xs)
            }
        })
    }

    /// One field of an f-string, as text.
    fn field(&mut self, v: E, spec: &str) -> Res<E> {
        let line = v.line;
        let (v, width) = match v.k {
            K::Call(n, mut xs, _) if n == "$width" => {
                let w = self.x(xs.pop().unwrap())?;
                (xs.pop().unwrap(), Some(self.c(line, "_d_i", vec![w])))
            }
            k => (E { k, ..v }, None),
        };
        let v = self.x(v)?;
        if matches!(spec, "" | "d" | "s") {
            return Ok(self.c(line, "_d_str", vec![v]));
        }
        let Some(f) = super::lower::layout(spec) else {
            return err(
                line,
                format!("format ':{spec}' is not available: use .ljust or .rjust"),
            );
        };
        let w = match (f.width, width) {
            (Some(n), _) => self.int(line, n),
            (None, Some(w)) => w,
            _ => {
                return err(
                    line,
                    format!("format ':{spec}' is not available: use .ljust or .rjust"),
                )
            }
        };
        let k = if f.zero {
            4
        } else {
            f.align.map_or(3, |a| {
                if a == '>' {
                    0
                } else if a == '^' {
                    2
                } else {
                    1
                }
            })
        };
        let (c, k) = (self.e(line, K::Str(f.fill.to_string())), self.int(line, k));
        Ok(self.c(line, "_d_fmt", vec![v, w, c, k]))
    }

    fn stmts(&mut self, ss: Vec<S>) -> Res<Vec<S>> {
        let mut out = Vec::new();
        for s in ss {
            self.stmt(s, &mut out)?;
        }
        Ok(out)
    }
    fn stmt(&mut self, s: S, out: &mut Vec<S>) -> Res<()> {
        let line = s.line;
        let k = match s.k {
            SK::Expr(e) => SK::Expr(self.x(e)?),
            SK::Ret(v) => SK::Ret(Some(match v {
                Some(v) => self.x(v)?,
                None => self.none(line),
            })),
            SK::Assert(c) => SK::Assert(self.cond(c)?),
            SK::Note(..) => SK::Pass,
            SK::Assign(mut ts, v) => {
                if ts.len() == 1 {
                    let t = ts.pop().unwrap();
                    // `a, b = x, y` needs no tuple.
                    if let (K::Tup(a), K::Tup(b)) = (&t.k, &v.k) {
                        if a.len() == b.len() && !a.iter().any(|x| matches!(x.k, K::Star(_))) {
                            let K::Tup(vs) = v.k else { unreachable!() };
                            let K::Tup(ts) = t.k else { unreachable!() };
                            let mut names = Vec::new();
                            for v in vs {
                                let n = self.var();
                                let v = self.x(v)?;
                                out.push(self.set(line, &n, v));
                                names.push(n);
                            }
                            for (t, n) in ts.into_iter().zip(names) {
                                let v = self.n(line, &n);
                                self.bind(t, v, out)?;
                            }
                            return Ok(());
                        }
                    }
                    let v = self.x(v)?;
                    return self.bind(t, v, out);
                }
                let n = self.var();
                let v = self.x(v)?;
                out.push(self.set(line, &n, v));
                for t in ts {
                    let v = self.n(line, &n);
                    self.bind(t, v, out)?;
                }
                return Ok(());
            }
            SK::Aug(t, op, v) => {
                let grow = |s: &mut Self, old: E, again: E, v: E| {
                    let new = s.c(
                        line,
                        if op == "+" { "_d_iadd" } else { operator(op) },
                        vec![old, v],
                    );
                    if matches!(op, "|" | "&" | "-" | "^") {
                        s.c(line, "_d_into", vec![again, new])
                    } else {
                        new
                    }
                };
                if let K::Idx(b, i) = t.k {
                    let (bn, kn) = (self.var(), self.var());
                    let (b, i) = (self.x(*b)?, self.x(*i)?);
                    out.push(self.set(line, &bn, b));
                    out.push(self.set(line, &kn, i));
                    let old = |s: &mut Self| {
                        let (b, k) = (s.n(line, &bn), s.n(line, &kn));
                        s.c(line, "_d_idx", vec![b, k])
                    };
                    let (a, b) = (old(self), old(self));
                    let v = self.x(v)?;
                    let v = grow(self, a, b, v);
                    let (b, k) = (self.n(line, &bn), self.n(line, &kn));
                    SK::Expr(self.c(line, "_d_setitem", vec![b, k, v]))
                } else {
                    let K::Name(n) = &t.k else {
                        return err(line, "cannot update this");
                    };
                    let (a, b) = (self.n(line, n), self.n(line, n));
                    let v = self.x(v)?;
                    let v = grow(self, a, b, v);
                    SK::Assign(vec![t], v)
                }
            }
            SK::Del(e) => match e.k {
                K::Idx(a, i) => {
                    let xs = vec![self.x(*a)?, self.x(*i)?];
                    SK::Expr(self.c(line, "_d_del", xs))
                }
                _ => SK::Pass,
            },
            SK::If(c, a, b) => SK::If(self.cond(c)?, self.stmts(a)?, self.stmts(b)?),
            SK::While(c, a, b) => SK::While(self.cond(c)?, self.stmts(a)?, self.stmts(b)?),
            SK::Try(a, b, c) => SK::Try(self.stmts(a)?, self.stmts(b)?, self.stmts(c)?),
            SK::For(t, it, a, b) => return self.each(line, t, it, a, b, out),
            k => k,
        };
        out.push(S { line, k });
        Ok(())
    }

    fn each(&mut self, line: u32, t: E, it: E, a: Vec<S>, b: Vec<S>, out: &mut Vec<S>) -> Res<()> {
        let v = self.var();
        let mut body = Vec::new();
        let it = if let K::Call(n, xs, ks) = it.k {
            if n == "range" && !self.user.contains(&n) {
                let i = self.n(line, &v);
                let i = self.number(line, i);
                self.bind(t, i, &mut body)?;
                body.extend(self.stmts(a)?);
                let xs = self
                    .xs(xs)?
                    .into_iter()
                    .map(|x| {
                        if let K::Tup(p) = &x.k {
                            p[1].clone()
                        } else {
                            self.c(line, "_d_i", vec![x])
                        }
                    })
                    .collect();
                let (r, vn) = (self.c(line, "range", xs), self.n(line, &v));
                out.push(S {
                    line,
                    k: SK::For(vn, r, body, self.stmts(b)?),
                });
                return Ok(());
            }
            E {
                k: K::Call(n, xs, ks),
                ..it
            }
        } else {
            it
        };
        // A list that may change under the loop is read again on every turn.
        let mut moves = self.iters;
        visit(&a, &mut |e| {
            moves |= matches!(&e.k, K::Meth(_, m, ..) if matches!(m.as_str(), "append" | "extend" | "insert" | "pop" | "remove" | "popleft" | "appendleft"))
                || matches!(&e.k, K::Call(n, ..) if self.user.contains(n))
        });
        super::sugar::loops(&a, &mut |s| {
            moves |= match &s.k {
                SK::Aug(_, "+" | "*", v) => !matches!(v.k, K::Int(_) | K::Str(_) | K::FStr(_)),
                SK::Del(_) => true,
                _ => false,
            }
        });
        if moves && matches!(it.k, K::Name(_) | K::Idx(..)) {
            let h = self.var();
            let it = self.x(it)?;
            let it = self.c(line, "_d_walk", vec![it]);
            out.push(self.set(line, &h, it));
            let z = self.int(line, 0);
            out.push(self.set(line, &v, z));
            let xs = vec![self.n(line, &h), self.n(line, &v)];
            let more = self.c(line, "_d_live", xs);
            let xs = vec![self.n(line, &h), self.n(line, &v)];
            let x = self.c(line, "_d_nth", xs);
            self.bind(t, x, &mut body)?;
            let (i, one) = (self.n(line, &v), self.int(line, 1));
            body.push(S {
                line,
                k: SK::Aug(i, "+", one),
            });
            body.extend(self.stmts(a)?);
            out.push(S {
                line,
                k: SK::While(more, body, self.stmts(b)?),
            });
            return Ok(());
        }
        let it = self.x(it)?;
        let l = self.c(line, "_d_seq", vec![it]);
        let x = self.n(line, &v);
        self.bind(t, x, &mut body)?;
        body.extend(self.stmts(a)?);
        let vn = self.n(line, &v);
        out.push(S {
            line,
            k: SK::For(vn, l, body, self.stmts(b)?),
        });
        Ok(())
    }

    /// Stores a value in a name, an element, or the parts of a pattern.
    fn bind(&mut self, t: E, v: E, out: &mut Vec<S>) -> Res<()> {
        let line = t.line;
        match t.k {
            K::Name(_) => out.push(S {
                line,
                k: SK::Assign(vec![t], v),
            }),
            K::Idx(b, i) => {
                let xs = vec![self.x(*b)?, self.x(*i)?, v];
                let c = self.c(line, "_d_setitem", xs);
                out.push(S {
                    line,
                    k: SK::Expr(c),
                });
            }
            K::Tup(ts) | K::List(ts) => {
                let star = ts.iter().position(|t| matches!(t.k, K::Star(_)));
                let l = self.var();
                let (n, s) = (
                    self.int(line, ts.len() as i64),
                    self.int(line, star.map_or(-1, |s| s as i64)),
                );
                let c = self.c(line, "_d_un", vec![v, n, s]);
                out.push(self.set(line, &l, c));
                for (i, t) in ts.into_iter().enumerate() {
                    let (a, i) = (self.n(line, &l), self.int(line, i as i64));
                    let v = self.e(line, K::Idx(Box::new(a), Box::new(i)));
                    let t = if let K::Star(t) = t.k { *t } else { t };
                    self.bind(t, v, out)?;
                }
            }
            _ => return err(line, "cannot assign to this"),
        }
        Ok(())
    }
}

fn operator(op: &str) -> &'static str {
    match op {
        "+" => "_d_add",
        "-" => "_d_sub",
        "*" => "_d_mul",
        "//" => "_d_div",
        "%" => "_d_mod",
        "**" => "_d_pow",
        "<<" => "_d_shl",
        ">>" => "_d_shr",
        "&" => "_d_and",
        "|" => "_d_or",
        _ => "_d_xor",
    }
}
