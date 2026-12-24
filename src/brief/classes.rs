//! Small classes: fields, methods, constants, properties and inheritance.
//!
//! An object is a dict of its fields that knows the name of its class. Before anything is parsed,
//! `survey` lists what the classes define. A class then becomes functions: its methods, with the
//! object as first argument, and its constructor under the name of the class. A call `x.m(...)`
//! goes to the method of the class of `x`. What a class cannot do here is an error, never ignored.

use super::{block_end, Parser, Tok, E, K, S, SK};
use crate::brief::{err, Res};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Default, Debug)]
pub struct Class {
    base: String,
    /// Method names, and whether they are static or properties.
    methods: BTreeMap<String, Kind>,
    /// How many arguments a method takes after `self`, if that is one number.
    takes: BTreeMap<String, usize>,
    consts: BTreeSet<String>,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Kind {
    Plain,
    Static,
    Property,
}

/// The classes of a program and every field name they use.
#[derive(Clone, Default, Debug)]
pub struct Classes {
    all: BTreeMap<String, Class>,
    fields: BTreeSet<String>,
}

type Toks = [(Tok, u32)];

/// Methods of built-in types: `x.pop()` may mean either.
const BUILT_IN: &str = " append extend insert pop remove clear index count sort reverse copy get items keys values update setdefault popitem add discard union intersection difference symmetric_difference issubset issuperset isdisjoint intersection_update difference_update split rsplit join strip lstrip rstrip startswith endswith find rfind rindex replace upper lower title capitalize swapcase casefold center ljust rjust zfill splitlines partition rpartition isdigit isalpha isalnum isspace isupper islower isdecimal isnumeric isidentifier isprintable translate encode decode format match search fullmatch findall finditer sub group groups groupdict start end span popleft appendleft rotate most_common elements move_to_end expandtabs removeprefix removesuffix total bit_length bit_count ";

/// Methods of a compiled pattern.
const PATTERN: [&str; 7] = [
    "match",
    "search",
    "fullmatch",
    "findall",
    "finditer",
    "sub",
    "subn",
];

fn word(t: &Toks, i: usize) -> &str {
    match t.get(i) {
        Some((Tok::Name(n), _)) => n,
        _ => "",
    }
}
fn name_of(e: &E) -> &str {
    match &e.k {
        K::Name(n) => n,
        _ => "",
    }
}
fn op(t: &Toks, i: usize, o: &str) -> bool {
    matches!(t.get(i), Some((Tok::Op(p), _)) if *p == o)
}
/// The position after the bracket that closes the one at `i`.
fn closed(t: &Toks, i: usize) -> usize {
    let (mut depth, mut k) = (0, i);
    while k < t.len() {
        match t[k].0 {
            Tok::Op("(" | "[" | "{") => depth += 1,
            Tok::Op(")" | "]" | "}") => depth -= 1,
            _ => {}
        }
        k += 1;
        if depth == 0 {
            break;
        }
    }
    k
}

/// Parts of a class body, one for each statement, decorators with their function.
fn parts(class: &Toks) -> Vec<&Toks> {
    let Some(start) = class.iter().position(|t| matches!(t.0, Tok::Newline)) else {
        return vec![];
    };
    if !matches!(class.get(start + 1), Some((Tok::Indent, _))) {
        return vec![];
    }
    let (mut out, mut i) = (Vec::new(), start + 2);
    while i + 1 < class.len() {
        let mut end = block_end(class, i);
        if op(class, i, "@") {
            end = block_end(class, end);
        }
        if !matches!(class[i].0, Tok::Newline | Tok::Dedent) {
            let part = &class[i..end];
            if word(part, 0) == "def" || op(part, 0, "@") {
                out.push(part);
            } else {
                // `a = 1; b = 2`
                let pieces = part.split(|t| matches!(t.0, Tok::Op(";") | Tok::Newline));
                out.extend(pieces.filter(|p| !p.is_empty()));
            }
        }
        i = end;
    }
    out
}

/// The number of parameters after the first, at the bracket. None if a call may vary it.
fn arguments(p: &Toks) -> Option<usize> {
    let (mut depth, mut n) = (0, 0);
    for k in 0..closed(p, 0) {
        match p[k].0 {
            Tok::Op("(" | "[" | "{") => depth += 1,
            Tok::Op(")" | "]" | "}") => depth -= 1,
            Tok::Op("=" | "*" | "**" | "/") if depth == 1 => return None,
            Tok::Op(",") if depth == 1 && !op(p, k + 1, ")") => n += 1,
            _ => {}
        }
    }
    Some(n)
}

/// What the classes of a program define. `plain` tells a class of objects from an exception.
pub fn survey(toks: &Toks, plain: impl Fn(&str) -> bool) -> Classes {
    let mut c = Classes::default();
    for i in 0..toks.len() {
        if word(toks, i) != "class" || word(toks, i + 1).is_empty() {
            continue;
        }
        let base = if op(toks, i + 2, "(") {
            word(toks, i + 3)
        } else {
            ""
        };
        if !(base.is_empty() || base == "object" || plain(base) || c.all.contains_key(base)) {
            continue;
        }
        if !op(toks, i + 2, "(") && !op(toks, i + 2, ":") {
            continue;
        }
        let body = &toks[i..block_end(toks, i)];
        let mut class = Class {
            base: base.to_owned(),
            ..Class::default()
        };
        for p in parts(body) {
            let kind = match word(p, 1) {
                "staticmethod" if op(p, 0, "@") => Kind::Static,
                "property" if op(p, 0, "@") => Kind::Property,
                _ => Kind::Plain,
            };
            let at = if op(p, 0, "@") { 3 } else { 0 };
            if word(p, at) == "def" {
                class.methods.insert(word(p, at + 1).to_owned(), kind);
                if let Some(n) = arguments(&p[at + 2..]) {
                    class.takes.insert(word(p, at + 1).to_owned(), n);
                }
            } else if op(p, 1, "=") || op(p, 1, ":") {
                class.consts.insert(word(p, 0).to_owned());
                c.fields.insert(word(p, 0).to_owned());
            }
        }
        c.all.insert(word(toks, i + 1).to_owned(), class);
    }
    if !c.all.is_empty() {
        // Every name that is assigned as a field somewhere.
        for i in 1..toks.len() {
            if !op(toks, i - 1, ".") {
                continue;
            }
            let set = match toks.get(i + 1) {
                Some((Tok::Op(","), _)) => {
                    // `a.x, a.y = 1, 2`
                    let (mut depth, mut k) = (0, i + 1);
                    loop {
                        match toks.get(k).map(|t| &t.0) {
                            Some(Tok::Op("(" | "[" | "{")) => depth += 1,
                            Some(Tok::Op(")" | "]" | "}")) => depth -= 1,
                            Some(Tok::Op("=")) if depth == 0 => break true,
                            None | Some(Tok::Newline | Tok::Op(";" | ":")) => break false,
                            _ => {}
                        }
                        if depth < 0 {
                            break false;
                        }
                        k += 1;
                    }
                }
                // `self.x: int = 1`
                Some((Tok::Op(":"), _)) => {
                    i < 3 || matches!(toks[i - 3].0, Tok::Newline | Tok::Indent | Tok::Dedent)
                }
                Some((Tok::Op(o), _)) => {
                    o.ends_with('=') && !matches!(*o, "==" | "<=" | ">=" | "!=")
                }
                _ => false,
            };
            if set && !word(toks, i).is_empty() {
                c.fields.insert(word(toks, i).to_owned());
            }
        }
    }
    c
}

impl Classes {
    pub fn has(&self, name: &str) -> bool {
        self.all.contains_key(name)
    }
    /// The class from `name` up through its bases for which `f` holds.
    fn find(&self, name: &str, f: impl Fn(&Class) -> bool) -> Option<&str> {
        let mut n = name;
        for _ in 0..=self.all.len() {
            let (key, c) = self.all.get_key_value(n)?;
            if f(c) {
                return Some(key);
            }
            n = &c.base;
        }
        None
    }
    fn method(&self, class: &str, m: &str) -> Option<(&str, Kind)> {
        let o = self.find(class, |c| c.methods.contains_key(m))?;
        Some((o, self.all[o].methods[m]))
    }
    /// `name` and every class below it.
    fn below(&self, name: &str) -> Vec<String> {
        let under = |c: &str| {
            let mut n = c;
            for _ in 0..=self.all.len() {
                if n == name {
                    return true;
                }
                let Some(c) = self.all.get(n) else {
                    return false;
                };
                n = &c.base;
            }
            false
        };
        self.all.keys().filter(|c| under(c)).cloned().collect()
    }
}

impl Parser {
    /// A class of objects, at its name. Its functions are put behind it, to be parsed next.
    pub(super) fn objects(&mut self, start: usize) -> Res<()> {
        let line = self.toks[start].1;
        if self.cur.is_some() {
            return err(line, "define classes outside of functions");
        }
        // A decorator on the line before would add methods.
        let mut k = start.saturating_sub(1);
        while k > 0 && !matches!(self.toks[k - 1].0, Tok::Newline | Tok::Dedent) {
            k -= 1;
        }
        if op(&self.toks, k, "@") {
            return err(line, "no decorators for classes: write __init__ yourself");
        }
        let end = block_end(&self.toks, start);
        let class = self.toks[start..end].to_vec();
        let name = word(&class, 1).to_owned();
        let id = |s: &str| Tok::Name(s.to_owned());
        let mut out: Vec<(Tok, u32)> = Vec::new();
        for p in parts(&class) {
            let line = p[0].1;
            let decorated = op(p, 0, "@");
            if decorated
                && !(matches!(word(p, 1), "staticmethod" | "property")
                    && matches!(p[2].0, Tok::Newline))
            {
                return err(
                    line,
                    "methods have no decorators but @property and @staticmethod",
                );
            }
            let p = if decorated { &p[3..] } else { p };
            if word(p, 0) == "def" {
                let m = word(p, 1);
                if m.starts_with("__") && m.ends_with("__") && m != "__init__" {
                    return err(line, format!("no special methods but __init__: '{m}'"));
                }
                out.push((id("def"), line));
                out.push((id(&format!("_m_{name}_{m}")), line));
                out.extend_from_slice(&p[2..]);
            } else if op(p, 1, "=") || op(p, 1, ":") {
                let Some(k) = p.iter().position(|t| matches!(t.0, Tok::Op("="))) else {
                    return err(line, "a field of a class needs a value");
                };
                if word(p, 0) != "__slots__" {
                    out.push((id(&format!("_c_{name}_{}", word(p, 0))), line));
                    out.extend_from_slice(&p[k..]);
                    out.push((Tok::Newline, line));
                }
            } else if !matches!(p[0].0, Tok::Str(_) | Tok::Op("...")) && word(p, 0) != "pass" {
                return err(line, "a class holds methods and constants");
            }
        }
        // def Name(params): self_ = object; constants; __init__(self_, params); return self_
        // Parameters keep their lines: a default is known by where it was written.
        let mut given = Vec::new();
        let init = self
            .objects
            .method(&name, "__init__")
            .map(|m| m.0.to_owned());
        let mut names = Vec::new();
        if let Some(o) = &init {
            let from = (0..self.toks.len())
                .find(|i| word(&self.toks, *i) == "class" && word(&self.toks, i + 1) == o)
                .unwrap_or(start);
            let base = self.toks[from..block_end(&self.toks, from)].to_vec();
            for p in parts(&base) {
                if word(p, 0) != "def" || word(p, 1) != "__init__" {
                    continue;
                }
                let params = &p[3..closed(p, 2) - 1];
                let mut k = 1 + usize::from(op(params, 1, ","));
                given.extend_from_slice(&params[k.min(params.len())..]);
                while k < params.len() {
                    let star = op(params, k, "*");
                    let n = word(params, k + usize::from(star)).to_owned();
                    if star && !n.is_empty() {
                        names.push(Tok::Op("*"));
                    }
                    if !n.is_empty() {
                        names.push(Tok::Name(n));
                        names.push(Tok::Op(","));
                    }
                    let mut depth = 0;
                    while k < params.len() && !(depth == 0 && op(params, k, ",")) {
                        match params[k].0 {
                            Tok::Op("(" | "[" | "{") => depth += 1,
                            Tok::Op(")" | "]" | "}") => depth -= 1,
                            _ => {}
                        }
                        k += 1;
                    }
                    k += 1;
                }
            }
        }
        out.extend([id("def"), id(&name), Tok::Op("(")].map(|t| (t, line)));
        out.append(&mut given);
        let mut put = |ts: Vec<Tok>| out.extend(ts.into_iter().map(|t| (t, line)));
        put(vec![Tok::Op(")"), Tok::Op(":"), Tok::Newline, Tok::Indent]);
        put(vec![
            id("self_"),
            Tok::Op("="),
            id("$object"),
            Tok::Op("("),
            Tok::Str(name.clone()),
            Tok::Op(")"),
            Tok::Newline,
        ]);
        let mut seen = BTreeSet::new();
        let mut c = name.clone();
        while let Some(class) = self.objects.all.get(&c) {
            for k in class.consts.iter().filter(|k| *k != "__slots__") {
                if seen.insert(k.clone()) {
                    put(vec![
                        id("self_"),
                        Tok::Op("["),
                        Tok::Str(k.clone()),
                        Tok::Op("]"),
                        Tok::Op("="),
                        id(&format!("_c_{c}_{k}")),
                        Tok::Newline,
                    ]);
                }
            }
            c.clone_from(&class.base);
        }
        if let Some(o) = &init {
            put(vec![
                id(&format!("_m_{o}___init__")),
                Tok::Op("("),
                id("self_"),
                Tok::Op(","),
            ]);
            put(names);
            put(vec![Tok::Op(")"), Tok::Newline]);
        }
        put(vec![id("return"), id("self_"), Tok::Newline, Tok::Dedent]);
        self.pos = end;
        self.toks.splice(end..end, out);
        Ok(())
    }

    /// `e.name` where the program has classes, at what follows the name.
    /// Is there `name = re.compile(` in the program?
    fn compiled(&self, name: &str) -> bool {
        let t = &self.toks;
        let op = |i: usize, o: &str| matches!(t.get(i), Some((Tok::Op(p), _)) if *p == o);
        (0..t.len()).any(|i| {
            word(t, i) == name
                && op(i + 1, "=")
                && (word(t, i + 2) == "re" && word(t, i + 4) == "compile"
                    || word(t, i + 2) == "compile" && op(i + 3, "("))
        })
    }
    pub(super) fn member_of(&mut self, line: u32, e: E, m: &str) -> Res<Result<E, E>> {
        if self.objects.all.is_empty() {
            return Ok(Err(e));
        }
        let call = self.is("(");
        // `Class.method(...)`, `Class.CONSTANT` and `super().method(...)`
        let mut above = None;
        if let K::Name(c) = &e.k {
            if self.objects.has(c) {
                above = Some((c.clone(), None));
            }
        }
        if matches!(&e.k, K::Call(f, xs, _) if f == "super" && xs.is_empty()) {
            let mut at = self.cur;
            while let Some(p) = at.and_then(|i| self.funs[i].parent) {
                at = Some(p);
            }
            let class = at.and_then(|i| {
                let f = &self.funs[i].name;
                let all = self.objects.all.keys();
                all.filter(|c| f.starts_with(&format!("_m_{c}_")))
                    .max_by_key(|c| c.len())
                    .cloned()
            });
            let (Some(class), Some(at)) = (class, at) else {
                return err(line, "super() belongs into a method");
            };
            let me = self.funs[at].params[0].0.clone();
            above = Some((self.objects.all[&class].base.clone(), Some(me)));
        }
        if let Some((c, me)) = above {
            if call {
                let Some(f) = self
                    .objects
                    .method(&c, m)
                    .map(|o| format!("_m_{}_{m}", o.0))
                else {
                    if m == "__init__" && me.is_some() {
                        self.pos += 1;
                        self.args()?;
                        return Ok(Ok(self.mk(line, K::None)));
                    }
                    return err(line, format!("no method '{m}' in class {c}"));
                };
                self.pos += 1;
                let (mut xs, ks) = self.args()?;
                if let Some(me) = me {
                    xs.insert(0, self.mk(line, K::Name(me)));
                }
                return Ok(Ok(self.mk(line, K::Call(f, xs, ks))));
            }
            if let Some(o) = self.objects.find(&c, |x| x.consts.contains(m)) {
                let n = K::Name(format!("_c_{o}_{m}"));
                return Ok(Ok(self.mk(line, n)));
            }
            return err(line, format!("no '{m}' in class {c}"));
        }
        // The classes whose objects have this method, by the class that defines it.
        let mut by: BTreeMap<String, Vec<String>> = BTreeMap::new();
        let mut kind = Kind::Plain;
        for c in self.objects.all.keys() {
            if let Some((o, k)) = self.objects.method(c, m) {
                by.entry(o.to_owned()).or_default().push(c.clone());
                kind = k;
            }
        }
        // Patterns are known by name, and only a text in its place is formatted.
        let named = m == "format" || PATTERN.contains(&m);
        let known = match &e.k {
            K::Name(n) => m != "format" && (n == "re" || self.compiled(n)),
            K::Str(_) => m == "format",
            K::Call(f, ..) => f == "re.compile",
            _ => false,
        };
        if call && named && known {
            return Ok(Err(e));
        }
        if by.is_empty() || !call && kind != Kind::Property {
            if self.objects.fields.contains(m) && (!call || !BUILT_IN.contains(&format!(" {m} "))) {
                let k = self.mk(line, K::Str(m.to_owned()));
                return Ok(Ok(self.mk(line, K::Idx(Box::new(e), Box::new(k)))));
            }
            if !by.is_empty() {
                // `self.term` as a value is a function that calls it.
                let mut takes = by.keys().map(|c| self.objects.all[c].takes.get(m));
                let first = takes.next().flatten().copied();
                let same = takes.all(|n| n.copied() == first);
                if let (Some(n), true, "self") = (first, same, name_of(&e)) {
                    let id = |s: String| (Tok::Name(s), line);
                    let o = |s| (Tok::Op(s), line);
                    let args = || {
                        (0..n).flat_map(|k| {
                            let comma = (k > 0).then_some(o(","));
                            comma.into_iter().chain([id(format!("$b{k}"))])
                        })
                    };
                    let mut new = vec![o("("), id("lambda".into())];
                    new.extend(args());
                    new.extend([o(":"), id("self".into()), o("."), id(m.into()), o("(")]);
                    new.extend(args());
                    new.extend([o(")"), o(")")]);
                    self.toks.splice(self.pos..self.pos, new);
                    return Ok(Ok(self.atom()?));
                }
                return err(line, format!("call the method '{m}' where it is needed"));
            }
            return Ok(Err(e));
        }
        if kind == Kind::Property && self.objects.fields.contains(m) {
            return err(line, format!("'{m}' is a property and a field"));
        }
        // Evaluate the object once.
        let (mut before, name) = (
            Vec::new(),
            match &e.k {
                K::Name(n) => Some(n.clone()),
                _ => None,
            },
        );
        let name = name.unwrap_or_else(|| {
            self.fresh += 1;
            format!("$o{}", self.fresh)
        });
        if !matches!(e.k, K::Name(_)) {
            let t = self.mk(line, K::Name(name.clone()));
            before.push(S {
                line,
                k: SK::Assign(vec![t], e),
            });
        }
        let start = self.pos;
        let arm = |p: &mut Self, f: Option<&str>| -> Res<E> {
            p.pos = start;
            let (mut xs, ks) = if kind == Kind::Property {
                (vec![], vec![])
            } else {
                p.pos += 1;
                p.args()?
            };
            let o = p.mk(line, K::Name(name.clone()));
            Ok(match f {
                Some(f) => {
                    if kind != Kind::Static {
                        xs.insert(0, o);
                    }
                    p.mk(line, K::Call(format!("_m_{f}_{m}"), xs, ks))
                }
                None => p.mk(line, K::Meth(Box::new(o), m.to_owned(), xs, ks)),
            })
        };
        // `self` is an object of the class, never a set or a list.
        let mut rest = if name != "self" && !named && BUILT_IN.contains(&format!(" {m} ")) {
            Some(arm(self, None)?)
        } else {
            None
        };
        for (f, classes) in by {
            let v = arm(self, Some(&f))?;
            // With another number of arguments it is the built-in method.
            if let (true, Kind::Plain, Some(n), K::Call(_, xs, ks)) = (
                rest.is_some(),
                kind,
                self.objects.all[&f].takes.get(m),
                &v.k,
            ) {
                let plain = ks.is_empty() && !xs.iter().any(|x| matches!(x.k, K::Star(_)));
                if plain && xs.len() != n + 1 {
                    continue;
                }
            }
            rest = Some(match rest {
                None => v,
                Some(other) => {
                    let o = self.mk(line, K::Name(name.clone()));
                    let of = self.mk(line, K::Str(classes.join(" ")));
                    let c = self.mk(line, K::Call("$isobject".into(), vec![o, of], vec![]));
                    self.mk(line, K::If(Box::new(c), Box::new(v), Box::new(other)))
                }
            });
        }
        let v = rest.unwrap();
        Ok(Ok(if before.is_empty() {
            v
        } else {
            self.mk(line, K::Do(before, Box::new(v)))
        }))
    }

    /// `isinstance(x, C)`, if `C` or one of several is a class of the program.
    pub(super) fn instance(&mut self, line: u32, xs: &mut Vec<E>) -> Option<E> {
        if let K::Tup(ts) = &mut xs.get_mut(1)?.k {
            // `(int, str)` right here is the same as anywhere else.
            for t in ts {
                if let K::Call(f, n, _) = &t.k {
                    if let (true, Some(K::Str(n))) = (f == "$type", n.first().map(|n| &n.k)) {
                        t.k = K::Name(n.clone());
                    }
                }
            }
        }
        let names: Vec<String> = match &xs.get(1)?.k {
            K::Name(n) => vec![n.clone()],
            K::Tup(ts) => ts
                .iter()
                .map(|t| match &t.k {
                    K::Name(n) => Some(n.clone()),
                    _ => None,
                })
                .collect::<Option<_>>()?,
            _ => return None,
        };
        if let ([n], true) = (&names[..], self.kinds_vary) {
            if !super::TYPES.contains(&n.as_str()) && !self.objects.has(n) && !n.ends_with("Match")
            {
                let xs = std::mem::take(xs);
                return Some(self.mk(line, K::Call("$isa".into(), xs, vec![])));
            }
        }
        if !names.iter().any(|n| self.objects.has(n)) {
            return None;
        }
        let of: Vec<String> = names
            .iter()
            .flat_map(|n| {
                if self.objects.has(n) {
                    self.objects.below(n)
                } else {
                    vec![n.clone()]
                }
            })
            .collect();
        xs.truncate(1);
        let of = self.mk(line, K::Str(of.join(" ")));
        Some(self.mk(
            line,
            K::Call("$isobject".into(), vec![xs.pop()?, of], vec![]),
        ))
    }
}
