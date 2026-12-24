//! Tokens and syntax tree of the `!brief` surface: Python spelling, optional `def`, `return` and imports.

use std::collections::BTreeMap;

use super::{err, Res};

#[path = "classes.rs"]
mod classes;
#[path = "dates.rs"]
mod dates;
#[path = "raises.rs"]
mod raises;

#[derive(Clone, Debug, PartialEq)]
pub enum Tok {
    Int(i64),
    Str(String),
    FStr(String),
    Bytes(Vec<u8>),
    Name(String),
    Op(&'static str),
    Newline,
    Indent,
    Dedent,
    End,
}

const OPS: [&str; 49] = [
    "**=", "//=", "<<=", ">>=", "...", "??", "->", ":=", "**", "//", "<<", ">>", "<=", ">=", "==",
    "!=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "+", "-", "*", "/", "%", "&", "|", "^",
    "~", "<", ">", "(", ")", "[", "]", "{", "}", ",", ":", ".", ";", "=", "@", "!", "?",
];

pub fn lex(src: &str, first_line: u32) -> Res<Vec<(Tok, u32)>> {
    let b = src.as_bytes();
    let (mut out, mut i, mut line, mut depth) = (Vec::new(), 0usize, first_line, 0i32);
    let mut indents = vec![0usize];
    let mut fresh = true;
    while i < b.len() {
        if fresh && depth == 0 {
            let start = i;
            let mut col = 0;
            while i < b.len() && (b[i] == b' ' || b[i] == b'\t') {
                col += if b[i] == b'\t' { 8 - col % 8 } else { 1 };
                i += 1;
            }
            if i >= b.len() {
                break;
            }
            if b[i] == b'\n' || b[i] == b'\r' || b[i] == b'#' {
                while i < b.len() && b[i] != b'\n' {
                    i += 1;
                }
                i += 1;
                line += 1;
                continue;
            }
            let _ = start;
            if col > *indents.last().unwrap() {
                indents.push(col);
                out.push((Tok::Indent, line));
            }
            while col < *indents.last().unwrap() {
                indents.pop();
                out.push((Tok::Dedent, line));
            }
            if col != *indents.last().unwrap() {
                return err(line, "indentation does not match an outer block");
            }
            fresh = false;
        }
        let c = b[i];
        match c {
            b'\n' => {
                if depth == 0 {
                    out.push((Tok::Newline, line));
                    fresh = true;
                }
                line += 1;
                i += 1;
            }
            b' ' | b'\t' | b'\r' => i += 1,
            b'\\' if b.get(i + 1) == Some(&b'\n') => {
                i += 2;
                line += 1;
            }
            b'#' => {
                while i < b.len() && b[i] != b'\n' {
                    i += 1;
                }
            }
            b'0'..=b'9' => {
                let s = i;
                // `1or 2` is two words, as in Python.
                let based = b[i] == b'0'
                    && matches!(b.get(i + 1), Some(b'x' | b'X' | b'b' | b'B' | b'o' | b'O'));
                i += if based { 2 } else { 0 };
                while i < b.len()
                    && (b[i] == b'_'
                        || if based {
                            b[i].is_ascii_hexdigit()
                        } else {
                            b[i].is_ascii_digit()
                        })
                {
                    i += 1;
                }
                if !based
                    && matches!(b.get(i), Some(b'e' | b'E'))
                    && b.get(i + 1).is_some_and(u8::is_ascii_digit)
                {
                    i += 1;
                    while i < b.len() && b[i].is_ascii_digit() {
                        i += 1;
                    }
                }
                let t = src[s..i].replace('_', "").to_lowercase();
                let v = if let Some(h) = t.strip_prefix("0x") {
                    i64::from_str_radix(h, 16).ok()
                } else if let Some(h) = t.strip_prefix("0b") {
                    i64::from_str_radix(h, 2).ok()
                } else if let Some((m, e)) = t.split_once('e') {
                    match (m.parse::<i64>(), e.parse::<u32>()) {
                        (Ok(m), Ok(e)) => 10i64.checked_pow(e).and_then(|p| m.checked_mul(p)),
                        _ => None,
                    }
                } else {
                    t.parse().ok()
                };
                if b.get(i) == Some(&b'.') && b.get(i + 1).is_some_and(u8::is_ascii_digit) {
                    // A value of its own, for a test that passes one. It does not compute.
                    i += 1;
                    while b.get(i).is_some_and(u8::is_ascii_digit) {
                        i += 1;
                    }
                    let t = src[s..i].trim_start_matches('0').trim_end_matches('0');
                    let (a, z) = t.split_once('.').unwrap_or((t, ""));
                    let or = |x: &str| if x.is_empty() { "0" } else { x }.to_owned();
                    if t.len() > 16 || a.is_empty() && z.starts_with("0000") {
                        return err(line, "no floats: scale to integers");
                    }
                    out.extend([
                        (Tok::Name("$float".into()), line),
                        (Tok::Op("("), line),
                        (Tok::Str(or(a) + "." + &or(z)), line),
                        (Tok::Op(")"), line),
                    ]);
                    continue;
                }
                // Beyond 64 bits: decimal text.
                let big = match (t.strip_prefix("0x"), t.strip_prefix("0b")) {
                    (Some(h), _) => u128::from_str_radix(h, 16).ok().map(|n| n.to_string()),
                    (_, Some(h)) => u128::from_str_radix(h, 2).ok().map(|n| n.to_string()),
                    _ => t.bytes().all(|c| c.is_ascii_digit()).then(|| t.clone()),
                };
                match (v, big) {
                    (Some(v), _) => out.push((Tok::Int(v), line)),
                    (None, Some(t)) => out.extend([
                        (Tok::Name("$big".into()), line),
                        (Tok::Op("("), line),
                        (Tok::Str(t.trim_start_matches('0').to_owned()), line),
                        (Tok::Op(")"), line),
                    ]),
                    _ => return err(line, format!("integer '{t}' is not supported")),
                }
            }
            b'"' | b'\'' => i = string(src, i, &mut line, "", &mut out)?,
            _ if c.is_ascii_alphabetic() || c == b'_' || c == b'$' => {
                let s = i;
                while i < b.len() && (b[i].is_ascii_alphanumeric() || b[i] == b'_' || b[i] == b'$')
                {
                    i += 1;
                }
                let w = &src[s..i];
                if i < b.len()
                    && (b[i] == b'"' || b[i] == b'\'')
                    && matches!(
                        w.to_lowercase().as_str(),
                        "f" | "r" | "b" | "rf" | "fr" | "rb" | "br"
                    )
                {
                    i = string(src, i, &mut line, &w.to_lowercase(), &mut out)?;
                } else {
                    out.push((Tok::Name(w.to_owned()), line));
                }
            }
            _ => {
                let Some(op) = OPS.iter().find(|o| src[i..].starts_with(**o)) else {
                    return err(
                        line,
                        format!(
                            "unexpected character '{}'",
                            src[i..].chars().next().unwrap()
                        ),
                    );
                };
                match *op {
                    "(" | "[" | "{" => depth += 1,
                    ")" | "]" | "}" => depth -= 1,
                    _ => {}
                }
                if depth < 0 {
                    return err(line, format!("unmatched '{op}'"));
                }
                out.push((Tok::Op(op), line));
                i += op.len();
            }
        }
    }
    if depth > 0 {
        return err(line, "unclosed bracket");
    }
    out.push((Tok::Newline, line));
    for _ in 1..indents.len() {
        out.push((Tok::Dedent, line));
    }
    out.push((Tok::End, line));
    Ok(out)
}

fn string(
    src: &str,
    mut i: usize,
    line: &mut u32,
    prefix: &str,
    out: &mut Vec<(Tok, u32)>,
) -> Res<usize> {
    let b = src.as_bytes();
    let (q, start) = (b[i], *line);
    let triple = b.len() >= i + 3 && b[i + 1] == q && b[i + 2] == q;
    i += if triple { 3 } else { 1 };
    let (raw, fmt) = (prefix.contains('r'), prefix.contains('f'));
    let mut s = String::new();
    loop {
        if i >= b.len() || (!triple && b[i] == b'\n') {
            return err(start, "unterminated string");
        }
        if b[i] == q && (!triple || (b.get(i + 1) == Some(&q) && b.get(i + 2) == Some(&q))) {
            i += if triple { 3 } else { 1 };
            break;
        }
        if b[i] == b'\\' && !raw {
            i += 1;
            let e = src[i..].chars().next().unwrap_or(' ');
            i += e.len_utf8();
            match e {
                'n' => s.push('\n'),
                't' => s.push('\t'),
                'r' => s.push('\r'),
                'a' => s.push('\u{7}'),
                'b' => s.push('\u{8}'),
                'f' => s.push('\u{c}'),
                'v' => s.push('\u{b}'),
                '0'..='7' => {
                    // Up to three octal digits.
                    let mut v = e as u32 - 48;
                    for _ in 0..2 {
                        match b.get(i) {
                            Some(d @ b'0'..=b'7') => v = v * 8 + u32::from(d - 48),
                            _ => break,
                        }
                        i += 1;
                    }
                    s.extend(char::from_u32(v));
                }
                'N' => return err(*line, "no \\N{...} escapes: write the character"),
                '\n' => *line += 1,
                'x' | 'u' | 'U' => {
                    let n = match e {
                        'x' => 2,
                        'u' => 4,
                        _ => 8,
                    };
                    let v = src
                        .get(i..i + n)
                        .and_then(|h| u32::from_str_radix(h, 16).ok());
                    let Some(v) = v.and_then(char::from_u32) else {
                        return err(*line, "bad escape");
                    };
                    s.push(v);
                    i += n;
                }
                '\\' | '\'' | '"' => s.push(e),
                other => {
                    s.push('\\');
                    s.push(other);
                }
            }
            continue;
        }
        let c = src[i..].chars().next().unwrap();
        if c == '\n' {
            *line += 1;
        }
        s.push(c);
        i += c.len_utf8();
    }
    if prefix.contains('b') {
        out.push((Tok::Bytes(s.chars().map(|c| c as u8).collect()), start));
        return Ok(i);
    }
    let whole = if fmt {
        s
    } else if matches!(out.last(), Some((Tok::FStr(_), _))) {
        s.replace('{', "{{").replace('}', "}}")
    } else {
        s
    };
    match out.last_mut() {
        Some((Tok::Str(p), _)) if !fmt => p.push_str(&whole),
        Some((Tok::Str(p), _)) => {
            let joined = p.replace('{', "{{").replace('}', "}}") + &whole;
            out.pop();
            out.push((Tok::FStr(joined), start));
        }
        Some((Tok::FStr(p), _)) => p.push_str(&whole),
        _ => out.push((
            if fmt {
                Tok::FStr(whole)
            } else {
                Tok::Str(whole)
            },
            start,
        )),
    }
    Ok(i)
}

#[derive(Clone, Debug)]
pub struct E {
    pub id: usize,
    pub line: u32,
    pub k: K,
}

#[derive(Clone, Debug)]
pub enum K {
    Int(i64),
    Str(String),
    Bytes(Vec<u8>),
    Bool(bool),
    Unit,
    None,
    Name(String),
    /// Text, value and format spec of every piece.
    FStr(Vec<(String, Option<(E, String)>)>),
    Tup(Vec<E>),
    List(Vec<E>),
    Set(Vec<E>),
    Dict(Vec<(E, E)>),
    Bin(&'static str, Box<E>, Box<E>),
    Un(&'static str, Box<E>),
    Cmp(Box<E>, Vec<(&'static str, E)>),
    And(Box<E>, Box<E>),
    Or(Box<E>, Box<E>),
    If(Box<E>, Box<E>, Box<E>),
    Call(String, Vec<E>, Vec<(String, E)>),
    /// Call of a user function after name resolution.
    User(usize, Vec<E>),
    Meth(Box<E>, String, Vec<E>, Vec<(String, E)>),
    Idx(Box<E>, Box<E>),
    Slice(Box<E>, Vec<Option<E>>),
    Comp(char, Box<E>, Option<Box<E>>, Vec<Clause>),
    Lambda(Vec<String>, Box<E>),
    Star(Box<E>),
    /// Statements, then a value.
    Do(Vec<S>, Box<E>),
    /// `a ?? b`: b when a fails.
    Catch(Box<E>, Box<E>),
}

#[derive(Clone, Debug)]
pub enum Clause {
    For(E, E),
    If(E),
}

#[derive(Clone, Debug)]
pub struct S {
    pub line: u32,
    pub k: SK,
}

#[derive(Clone, Debug)]
pub enum SK {
    Expr(E),
    Assign(Vec<E>, E),
    /// `x: type`, recorded for inference.
    Note(E, Ann),
    Aug(E, &'static str, E),
    For(E, E, Vec<S>, Vec<S>),
    While(E, Vec<S>, Vec<S>),
    If(E, Vec<S>, Vec<S>),
    Ret(Option<E>),
    Break,
    Continue,
    Pass,
    /// The name of the exception; none passes on the current one.
    Raise(String),
    Assert(E),
    Try(Vec<S>, Vec<S>, Vec<S>),
    Def(usize),
    Del(E),
    Outer(Vec<String>),
}

/// A written type.
#[derive(Clone, Debug)]
pub enum Ann {
    Int,
    Bool,
    Str,
    Bytes,
    Unit,
    Any,
    List(Box<Ann>),
    Set(Box<Ann>),
    Map(Box<Ann>, Box<Ann>),
    Tup(Vec<Ann>),
}

#[derive(Clone, Debug)]
pub struct Fun {
    pub name: String,
    pub line: u32,
    pub params: Vec<(String, Option<Ann>, Option<E>)>,
    pub ret: Option<Ann>,
    pub body: Vec<S>,
    pub parent: Option<usize>,
    pub test: bool,
    /// `NAME = value` at module level.
    pub constant: bool,
    /// Variable of the enclosing function that remembers results.
    pub memo: Option<String>,
}

pub struct Parser {
    toks: Vec<(Tok, u32)>,
    pos: usize,
    pub ids: usize,
    pub funs: Vec<Fun>,
    cur: Option<usize>,
    /// Defaults that have a variable of their own: line and tokens, name.
    kept: Vec<((u32, String), String)>,
    /// Functions that use `yield`.
    gens: std::collections::BTreeSet<usize>,
    spread: bool,
    /// Functions may be stored; `values.rs` turns them into objects.
    pub values: bool,
    fresh: usize,
    /// Module names in scope, after `import x as y`.
    pub tables: Vec<(String, E)>,
    /// Exception classes of the program with their bases.
    classes: Vec<(String, String)>,
    /// Some handler looks at what was raised.
    pub kinds: bool,
    /// `isinstance(x, kinds)` with a variable.
    kinds_vary: bool,
    /// Classes of objects.
    objects: classes::Classes,
    /// Names that stand for dates.
    dates: dates::Dates,
    /// What the exception classes define: `__init__`, `__str__` and constants.
    shapes: BTreeMap<String, [bool; 3]>,
    /// Exceptions carry fields or several arguments: `$m` is a dict of them, `args` among them.
    rich: bool,
    /// Names bound by `except ... as e`, and whether the handler reads them.
    caught: Vec<(String, bool)>,
    /// Statements to run before the one just parsed.
    before: Vec<S>,
}

/// Built-in exceptions with their bases. `TypeError|AttributeError` is what using None raises.
const RAISED: [(&str, &str); 24] = [
    ("LookupError", "Exception"),
    ("KeyError", "LookupError"),
    ("IndexError", "LookupError"),
    ("ArithmeticError", "Exception"),
    ("ZeroDivisionError", "ArithmeticError"),
    ("OverflowError", "ArithmeticError"),
    ("ValueError", "Exception"),
    ("UnicodeError", "ValueError"),
    ("TypeError", "Exception"),
    ("AttributeError", "Exception"),
    ("TypeError|AttributeError", "TypeError"),
    ("TypeError|AttributeError", "AttributeError"),
    ("RuntimeError", "Exception"),
    ("RecursionError", "RuntimeError"),
    ("NotImplementedError", "RuntimeError"),
    ("AssertionError", "Exception"),
    ("StopIteration", "Exception"),
    ("NameError", "Exception"),
    ("SyntaxError", "Exception"),
    ("OSError", "Exception"),
    ("IOError", "OSError"),
    ("EOFError", "Exception"),
    ("PermissionError", "OSError"),
    ("FileNotFoundError", "OSError"),
];

const TYPES: [&str; 9] = [
    "bool",
    "int",
    "str",
    "list",
    "tuple",
    "dict",
    "set",
    "frozenset",
    "NoneType",
];

/// Where the statement that starts at `i` ends, with the block that belongs to it.
fn block_end(toks: &[(Tok, u32)], i: usize) -> usize {
    let mut k = i;
    while k < toks.len() && !matches!(toks[k].0, Tok::Newline) {
        k += 1;
    }
    let mut depth = 0;
    if matches!(toks.get(k + 1), Some((Tok::Indent, _))) {
        k += 1;
        while k < toks.len() {
            match toks[k].0 {
                Tok::Indent => depth += 1,
                Tok::Dedent => depth -= 1,
                _ => {}
            }
            if depth == 0 {
                break;
            }
            k += 1;
        }
    }
    (k + 1).min(toks.len())
}
/// Does a class define `__init__`, `__str__` and constants?
fn shape_of(class: &[(Tok, u32)]) -> [bool; 3] {
    let mut shape = [false; 3];
    let mut depth = 0;
    for (i, (t, _)) in class.iter().enumerate() {
        let starts = i > 0 && matches!(class[i - 1].0, Tok::Newline | Tok::Indent | Tok::Dedent);
        match (t, class.get(i + 1).map(|t| &t.0)) {
            (Tok::Indent, _) => depth += 1,
            (Tok::Dedent, _) => depth -= 1,
            (Tok::Name(d), Some(Tok::Name(n))) if d == "def" && depth == 1 => {
                shape[0] |= n == "__init__";
                shape[1] |= n == "__str__";
            }
            (Tok::Name(_), Some(Tok::Op("=" | ":"))) if starts && depth == 1 => shape[2] = true,
            _ => {}
        }
    }
    shape
}
/// `self.x` in the braces of an f-string.
fn fields_in(s: &str, me: &str) -> String {
    let (mut out, mut depth, mut rest) = (String::new(), 0, s);
    while let Some(c) = rest.chars().next() {
        let field = rest
            .strip_prefix(me)
            .and_then(|r| r.strip_prefix('.'))
            .filter(|_| {
                depth > 0 && !out.ends_with(|c: char| c.is_alphanumeric() || c == '_' || c == '.')
            });
        if let Some(r) = field {
            let n = r
                .find(|c: char| !(c.is_alphanumeric() || c == '_'))
                .unwrap_or(r.len());
            if !r[n..].starts_with('(') {
                out += &format!("{me}[\"{}\"]", &r[..n]);
                rest = &r[n..];
                continue;
            }
        }
        match c {
            '{' => depth += 1,
            '}' => depth -= 1,
            _ => {}
        }
        out.push(c);
        rest = &rest[c.len_utf8()..];
    }
    out
}

impl Parser {
    pub fn new(src: &str, first_line: u32) -> Res<Self> {
        let toks = renamed(lex(src, first_line)?);
        let class = |i: usize| match &toks[i..] {
            [(Tok::Name(c), _), (Tok::Name(n), _), (Tok::Op("("), _), (Tok::Name(b), _), ..]
                if c == "class" =>
            {
                Some((n.clone(), b.clone()))
            }
            _ => None,
        };
        let classes: Vec<_> = (0..toks.len()).filter_map(class).collect();
        let toks = raises::pass_parts(raises::rewrite(toks, &classes));
        let word = |i: usize| {
            if let Some((Tok::Name(n), _)) = toks.get(i) {
                n.as_str()
            } else {
                ""
            }
        };
        let op = |i: usize, o: &str| matches!(toks.get(i), Some((Tok::Op(p), _)) if *p == o);
        let (mut classes, mut kinds) = (Vec::new(), false);
        for i in 0..toks.len() {
            if word(i) == "class" && op(i + 2, "(") {
                classes.push((word(i + 1).to_owned(), word(i + 3).to_owned()));
            }
            kinds |= word(i) == "except"
                && !op(i + 1, ":")
                && !(matches!(word(i + 1), "Exception" | "BaseException") && op(i + 2, ":"));
        }
        // Do they carry more than one text?
        let mut shapes = BTreeMap::new();
        let mut rich = false;
        for i in 0..toks.len() {
            if word(i) == "class" && op(i + 2, "(") {
                let shape = shape_of(&toks[i..block_end(&toks, i)]);
                rich |= shape != [false; 3];
                shapes.insert(word(i + 1).to_owned(), shape);
            }
            if word(i) == "raise" && op(i + 2, "(") {
                let (mut depth, mut k) = (0, i + 2);
                while let Some((t, _)) = toks.get(k) {
                    match t {
                        Tok::Op("(" | "[" | "{") => depth += 1,
                        Tok::Op(")" | "]" | "}") => depth -= 1,
                        Tok::Op(",") if depth == 1 && !op(k + 1, ")") => rich = true,
                        _ => {}
                    }
                    k += 1;
                    if depth == 0 {
                        break;
                    }
                }
            }
        }
        let objects = classes::survey(&toks, |_| false);
        let dates = dates::find(&toks);
        // Where the second argument of an `isinstance` is neither a type nor a class.
        let kinds_vary = (0..toks.len()).any(|i| {
            word(i) == "isinstance" && op(i + 1, "(") && {
                let (mut depth, mut k) = (0, i + 1);
                while k < toks.len() && !(depth == 1 && op(k, ",")) {
                    match toks[k].0 {
                        Tok::Op("(" | "[" | "{") => depth += 1,
                        Tok::Op(")" | "]" | "}") => depth -= 1,
                        _ => {}
                    }
                    if depth == 0 {
                        break;
                    }
                    k += 1;
                }
                let n = word(k + 1);
                op(k, ",")
                    && op(k + 2, ")")
                    && !n.is_empty()
                    && !TYPES.contains(&n)
                    && !dates.contains_key(n)
                    && n != "float"
                    && !objects.has(n)
                    && !n.ends_with("Match")
            }
        });
        Ok(Self {
            kinds_vary,
            objects,
            dates,
            shapes,
            rich: rich && kinds,
            toks,
            pos: 0,
            ids: 0,
            funs: Vec::new(),
            cur: None,
            kept: Vec::new(),
            gens: Default::default(),
            spread: false,
            values: false,
            fresh: 0,
            tables: Vec::new(),
            classes,
            kinds,
            caught: Vec::new(),
            before: Vec::new(),
        })
    }
    fn texts(&self) -> impl Iterator<Item = (&str, u32)> {
        self.toks.iter().filter_map(|(t, l)| match t {
            Tok::Str(s) | Tok::FStr(s) => Some((s.as_str(), *l)),
            _ => None,
        })
    }
    /// Can the program hold text beyond ASCII? It writes some, or makes characters from numbers.
    pub fn wide(&self) -> bool {
        self.texts()
            .any(|t| !t.0.is_ascii() || t.0.contains("\\u") || t.0.contains("\\x"))
            || self.toks.iter().enumerate().any(|(i, t)| match &t.0 {
                Tok::Name(n) if n == "decode" => true,
                Tok::Name(n) if n == "chr" => !matches!(
                    (self.toks.get(i + 2), self.toks.get(i + 3)),
                    (Some((Tok::Int(0..=127), _)), Some((Tok::Op(")"), _)))
                ),
                _ => false,
            })
    }
    /// Names of the runtime cannot be names of the program.
    pub fn reserved(&self) -> Res<()> {
        for (t, l) in &self.toks {
            if let Tok::Name(n) = t {
                let number = |s: &str| s.starts_with(|c: char| c.is_ascii_digit());
                if n.starts_with("_d_")
                    || n.strip_prefix("_f_")
                        .is_some_and(|s| number(s) || s.starts_with("call"))
                {
                    return err(*l, format!("names like '{n}' are reserved: use another"));
                }
            }
        }
        Ok(())
    }
    /// Spaces and line ends beyond ASCII, which `split` and `strip` would have to know.
    pub fn odd_space(&self) -> Option<(char, u32)> {
        self.texts().find_map(|(s, l)| {
            s.chars()
                .find(|c| !c.is_ascii() && c.is_whitespace())
                .map(|c| (c, l))
        })
    }
    fn at(&self, n: usize) -> &Tok {
        &self.toks[(self.pos + n).min(self.toks.len() - 1)].0
    }
    fn line(&self) -> u32 {
        self.toks[self.pos.min(self.toks.len() - 1)].1
    }
    fn is(&self, op: &str) -> bool {
        matches!(self.at(0), Tok::Op(o) if *o == op)
    }
    fn is_kw(&self, w: &str) -> bool {
        matches!(self.at(0), Tok::Name(n) if n == w)
    }
    fn eat(&mut self, op: &str) -> bool {
        let y = self.is(op);
        self.pos += usize::from(y);
        y
    }
    fn eat_kw(&mut self, w: &str) -> bool {
        let y = self.is_kw(w);
        self.pos += usize::from(y);
        y
    }
    fn want(&mut self, op: &str) -> Res<()> {
        if self.eat(op) {
            return Ok(());
        }
        err(
            self.line(),
            format!("expected '{op}', found {}", show(self.at(0))),
        )
    }
    fn name(&mut self) -> Res<String> {
        if let Tok::Name(n) = self.at(0).clone() {
            self.pos += 1;
            return Ok(n);
        }
        err(
            self.line(),
            format!("expected a name, found {}", show(self.at(0))),
        )
    }
    pub fn mk(&mut self, line: u32, mut k: K) -> E {
        // `{int: "number"}`, and `(int, str)` where the program asks `isinstance(x, kinds)`.
        match &mut k {
            K::Dict(kv) => kv.iter_mut().for_each(|(k, _)| self.types(k)),
            K::Tup(xs) | K::List(xs) if self.kinds_vary => {
                xs.iter_mut().for_each(|x| {
                    if matches!(x.k, K::Name(_)) {
                        self.types(x);
                    }
                });
            }
            _ => {}
        }
        self.ids += 1;
        E {
            id: self.ids,
            line,
            k,
        }
    }

    /// Everything after `@`: a function of the program, or whether results are remembered.
    fn decorator(&mut self) -> Res<(Option<E>, bool)> {
        let line = self.line();
        let (mut memo, mut n) = (false, 0);
        let mut library = false;
        while !matches!(self.at(n), Tok::Newline | Tok::End) {
            if let Tok::Name(w) = self.at(n) {
                memo |= w.ends_with("cache");
                library |= w == "wraps" || w == "contextmanager";
            }
            n += 1;
        }
        if memo || library {
            self.pos += n;
            return Ok((None, memo));
        }
        if !self.values {
            return err(line, "a decorator of the program stores a function");
        }
        Ok((Some(self.expr()?), false))
    }
    fn decorated(&mut self, line: u32, d: E, v: E) -> E {
        let k = match d.k {
            K::Name(n) => K::Call(n, vec![v], vec![]),
            _ => K::Meth(Box::new(d), "$call".into(), vec![v], vec![]),
        };
        self.mk(line, k)
    }

    pub fn module(&mut self) -> Res<()> {
        let mut decorators = Vec::new();
        loop {
            match self.at(0) {
                Tok::End => return Ok(()),
                Tok::Newline => {
                    self.pos += 1;
                    continue;
                }
                Tok::Indent => return err(self.line(), "unexpected indentation"),
                _ => {}
            }
            let line = self.line();
            if self.eat(";") {
                continue;
            }
            if self.eat("@") {
                decorators.extend(self.decorator()?.0);
                continue;
            }
            if self.is_kw("import") || self.is_kw("from") {
                self.import()?;
                continue;
            }
            if self.is_kw("test") && matches!(self.at(1), Tok::Name(_)) {
                self.pos += 1;
                let name = self.name()?;
                self.want(":")?;
                let i = self.open(name, line, true);
                let body = self.suite()?;
                self.close(i, body);
                continue;
            }
            if self.is_def() {
                let i = self.def()?;
                if !decorators.is_empty() {
                    // The plain function gets another name, and its name holds the result.
                    let name = self.funs[i].name.clone();
                    self.funs[i].name = format!("{name}_plain");
                    let mut v = self.mk(line, K::Name(format!("{name}_plain")));
                    for d in std::mem::take(&mut decorators).into_iter().rev() {
                        v = self.decorated(line, d, v);
                    }
                    let k = self.open(name, line, false);
                    self.close(
                        k,
                        vec![S {
                            line,
                            k: SK::Ret(Some(v)),
                        }],
                    );
                    self.funs[k].constant = true;
                }
                continue;
            }
            if matches!((self.at(0), self.at(1)), (Tok::Name(_), Tok::Op("=" | ":"))) {
                let name = self.name()?;
                let ret = if self.eat(":") {
                    Some(self.ann()?)
                } else {
                    None
                };
                self.want("=")?;
                let i = self.open(name, line, false);
                self.funs[i].ret = ret;
                let v = self.tuple_expr()?;
                if let K::Lambda(ps, b) = v.k {
                    self.funs[i].params = ps.into_iter().map(|p| (p, None, None)).collect();
                    self.close(
                        i,
                        vec![S {
                            line,
                            k: SK::Ret(Some(*b)),
                        }],
                    );
                } else {
                    self.constant(i, v);
                }
                self.end_stmt()?;
                continue;
            }
            // `A, B = 1, 2`
            if matches!((self.at(0), self.at(1)), (Tok::Name(_), Tok::Op(","))) {
                let mut names = Vec::new();
                while !self.eat("=") {
                    names.push(self.name()?);
                    if !self.is("=") {
                        self.want(",")?;
                    }
                }
                self.fresh += 1;
                let all = format!("_all_{}", self.fresh);
                let i = self.open(all.clone(), line, false);
                let v = self.tuple_expr()?;
                let vs = if let K::Tup(vs) = v.k {
                    if vs.len() != names.len() {
                        return err(line, "as many names as values are needed");
                    }
                    self.funs.truncate(i);
                    self.cur = None;
                    vs
                } else {
                    let l = self.mk(line, K::Call("list".into(), vec![v], vec![]));
                    self.constant(i, l);
                    let mut vs = Vec::new();
                    for k in 0..names.len() {
                        let l = self.mk(line, K::Name(all.clone()));
                        let k = self.mk(line, K::Int(k as i64));
                        vs.push(self.mk(line, K::Idx(Box::new(l), Box::new(k))));
                    }
                    vs
                };
                for (n, v) in names.into_iter().zip(vs) {
                    let i = self.open(n, line, false);
                    self.constant(i, v);
                }
                self.end_stmt()?;
                continue;
            }
            if let Tok::Str(_) = self.at(0) {
                self.pos += 1; // module docstring
                continue;
            }
            if self.is_kw("class") {
                self.class()?;
                continue;
            }
            // `sys.setrecursionlimit(...)` and the like change nothing here.
            if self.is_kw("sys") {
                while !matches!(self.at(0), Tok::Newline | Tok::End) {
                    self.pos += 1;
                }
                continue;
            }
            return err(
                line,
                format!(
                    "expected Python such as `def f(a, b): return a + b`, found {}",
                    show(self.at(0))
                ),
            );
        }
    }

    /// A default is computed once, where its `def` stands. One that could come out differently
    /// at a call gets a variable: a global, or one of the function around, set before the `def`.
    /// The tokens from `from` on are the ones of the default.
    fn once(&mut self, name: &str, from: usize, d: E) -> E {
        let me = self.cur;
        let around = me.and_then(|i| self.funs[i].parent);
        if self.steady(&d, around.is_some()) || !self.values && is_table(&d, &self.funs) {
            return d;
        }
        let line = d.line;
        // A class passes the default on to the function that makes its objects.
        let key = (line, format!("{name} {:?}", &self.toks[from..self.pos]));
        let known = self.kept.iter().find(|k| around.is_none() && k.0 == key);
        if let Some((_, name)) = known {
            let name = K::Name(name.clone());
            return self.mk(line, name);
        }
        let taken = |n: &str| {
            self.toks
                .iter()
                .any(|t| matches!(&t.0, Tok::Name(m) if m == n))
        };
        let mut n = self.kept.len() + 1;
        while taken(&format!("_kept{n}")) {
            n += 1;
        }
        let name = format!("_kept{n}");
        self.kept.push((key, name.clone()));
        let v = self.mk(line, K::Name(name.clone()));
        if around.is_none() {
            self.cur = None;
            let k = self.open(name, line, false);
            self.constant(k, d);
        } else {
            let to = self.mk(line, K::Name(name));
            let k = SK::Assign(vec![to], d);
            self.before.push(S { line, k });
        }
        self.cur = me;
        v
    }
    /// Is this the same at every call, wherever it is computed?
    fn steady(&self, e: &E, inner: bool) -> bool {
        match &e.k {
            K::Int(_) | K::Str(_) | K::Bytes(_) | K::Bool(_) | K::Unit | K::None => true,
            K::Lambda(..) => true,
            K::Un(_, x) => !matches!(x.k, K::Name(_)) && self.steady(x, inner),
            K::Tup(xs) => xs.iter().all(|x| self.steady(x, inner)),
            K::Name(n) => {
                let known = self.funs.iter().find(|f| f.name == *n && !f.test);
                let set = |i: usize| matches!(&self.toks[i].0, Tok::Name(m) if m == n);
                let global = |i: usize| matches!(&self.toks[i].0, Tok::Name(g) if g == "global");
                let changed = || {
                    (0..self.toks.len()).filter(|i| global(*i)).any(|i| {
                        (i..self.toks.len())
                            .take_while(|k| !matches!(self.toks[*k].0, Tok::Newline))
                            .any(set)
                    })
                };
                match known {
                    Some(f) if !f.constant => true,
                    Some(_) => !inner && !changed(),
                    None => !inner || super::apply::is_function(n) || self.objects.has(n),
                }
            }
            _ => false,
        }
    }

    /// Ends function `i` as the constant `v`.
    fn constant(&mut self, i: usize, v: E) {
        let line = v.line;
        let name = self.funs[i].name.clone();
        if !self.values && is_table(&v, &self.funs) {
            self.tables.push((name, v));
            self.funs.pop();
            self.cur = None;
            return;
        }
        let k = SK::Ret(Some(v));
        self.close(i, vec![S { line, k }]);
        self.funs[i].constant = true;
    }

    /// `raise`, `raise e`, `raise X`, `raise X(...)`, each with an optional `from ...`.
    fn raise(&mut self, line: u32) -> Res<S> {
        let end = |p: &Self| matches!(p.at(0), Tok::Newline | Tok::Op(";") | Tok::End);
        let mut kind = String::new();
        if let (Tok::Name(n), false) = (self.at(0).clone(), end(self)) {
            if let Some(i) = self.caught.iter().rposition(|c| c.0 == n) {
                self.caught[i].1 = true;
                self.pos += 1;
                for part in ["$k", "$i", "$m"] {
                    let (t, v) = (
                        self.mk(line, K::Name(part.into())),
                        self.mk(line, K::Name(format!("{n}{part}"))),
                    );
                    self.before.push(S {
                        line,
                        k: SK::Assign(vec![t], v),
                    });
                }
            } else {
                self.pos += 1;
                kind = n;
                let (mut args, named) = if self.eat("(") {
                    self.args()?
                } else {
                    (vec![], vec![])
                };
                if self.rich {
                    self.fields(line, &kind, args, named)?;
                } else if self.kinds {
                    if args.len() > 1 {
                        return err(line, "an exception holds one value here");
                    }
                    let v = if let Some(a) = args.pop() {
                        a
                    } else {
                        self.mk(line, K::Str(String::new()))
                    };
                    let t = self.mk(line, K::Name("$m".into()));
                    self.before.push(S {
                        line,
                        k: SK::Assign(vec![t], v),
                    });
                }
            }
        }
        while !end(self) {
            self.pos += 1;
        }
        Ok(S {
            line,
            k: SK::Raise(kind),
        })
    }

    /// Everything after the body of a `try`.
    fn handlers(&mut self, line: u32, body: Vec<S>) -> Res<S> {
        let mut arms: Vec<(Option<E>, Vec<S>)> = Vec::new();
        while self.is_kw("except") {
            let line = self.line();
            self.pos += 1;
            let mut classes = Vec::new();
            let mut name = None;
            while !self.eat(":") {
                match self.at(0).clone() {
                    Tok::Name(n) if n == "as" => {
                        self.pos += 1;
                        name = Some(self.name()?);
                    }
                    Tok::Name(n) => {
                        self.pos += 1;
                        classes.push(n);
                    }
                    Tok::Op("(" | ")" | "," | ".") => self.pos += 1,
                    t => return err(line, format!("unexpected {} after 'except'", show(&t))),
                }
            }
            self.caught.push((name.clone().unwrap_or_default(), false));
            let mut h = self.suite()?;
            let used = self.caught.pop().unwrap().1;
            if let (Some(n), true) = (name, used) {
                for part in ["$m", "$i", "$k"] {
                    let (t, v) = (
                        self.mk(line, K::Name(format!("{n}{part}"))),
                        self.mk(line, K::Name(part.into())),
                    );
                    h.insert(
                        0,
                        S {
                            line,
                            k: SK::Assign(vec![t], v),
                        },
                    );
                }
            }
            let any = classes.is_empty()
                || classes
                    .iter()
                    .any(|c| c == "Exception" || c == "BaseException");
            let c = if any {
                None
            } else {
                let names = self.descendants(&classes);
                let (k, names) = (
                    self.mk(line, K::Name("$k".into())),
                    self.mk(line, K::Str(names)),
                );
                Some(self.mk(line, K::Call("$kind".into(), vec![k, names], vec![])))
            };
            arms.push((c, h));
        }
        let other = self.else_block()?;
        let caught = !arms.is_empty();
        let mut inner = body;
        if caught {
            let mut h = None;
            for (c, b) in arms.into_iter().rev() {
                h = Some(match c {
                    None => b,
                    Some(c) => vec![S {
                        line,
                        k: SK::If(
                            c,
                            b,
                            h.unwrap_or_else(|| {
                                vec![S {
                                    line,
                                    k: SK::Raise(String::new()),
                                }]
                            }),
                        ),
                    }],
                });
            }
            inner = vec![S {
                line,
                k: SK::Try(inner, h.unwrap(), other),
            }];
        }
        if !self.eat_kw("finally") {
            if !caught {
                return err(self.line(), "expected 'except' or 'finally'");
            }
            return Ok(inner.pop().unwrap());
        }
        self.want(":")?;
        // The last block runs on every way out: each gets a copy of its own.
        let from = self.pos;
        let mut last = self.suite()?;
        let to = self.pos;
        let inner = self.on_exit(inner, false, from)?;
        self.pos = from;
        let mut h = self.suite()?;
        self.pos = to;
        h.push(S {
            line,
            k: SK::Raise(String::new()),
        });
        let leaves = super::sugar::tail(&inner);
        let t = S {
            line,
            k: SK::Try(inner, h, vec![]),
        };
        if leaves {
            return Ok(t);
        }
        self.before.push(t);
        let end = last.pop().unwrap();
        self.before.append(&mut last);
        Ok(end)
    }
    /// Runs the block at token `from` before every statement that leaves `ss`.
    fn on_exit(&mut self, ss: Vec<S>, in_loop: bool, from: usize) -> Res<Vec<S>> {
        let mut out = Vec::new();
        for s in ss {
            let line = s.line;
            let k = match s.k {
                SK::Ret(v) => {
                    self.fresh += 1;
                    let name = format!("$out{}", self.fresh);
                    let v = if let Some(v) = v {
                        let t = self.mk(line, K::Name(name.clone()));
                        out.push(S {
                            line,
                            k: SK::Assign(vec![t], v),
                        });
                        Some(self.mk(line, K::Name(name)))
                    } else {
                        None
                    };
                    self.pos = from;
                    out.extend(self.suite()?);
                    SK::Ret(v)
                }
                k @ (SK::Break | SK::Continue) if !in_loop => {
                    self.pos = from;
                    out.extend(self.suite()?);
                    k
                }
                SK::If(c, a, b) => SK::If(
                    c,
                    self.on_exit(a, in_loop, from)?,
                    self.on_exit(b, in_loop, from)?,
                ),
                SK::While(c, a, b) => SK::While(
                    c,
                    self.on_exit(a, true, from)?,
                    self.on_exit(b, in_loop, from)?,
                ),
                SK::For(t, i, a, b) => SK::For(
                    t,
                    i,
                    self.on_exit(a, true, from)?,
                    self.on_exit(b, in_loop, from)?,
                ),
                SK::Try(a, b, c) => SK::Try(
                    self.on_exit(a, in_loop, from)?,
                    self.on_exit(b, in_loop, from)?,
                    self.on_exit(c, in_loop, from)?,
                ),
                k => k,
            };
            out.push(S { line, k });
        }
        Ok(out)
    }
    /// The named exceptions and everything derived from them.
    fn descendants(&self, classes: &[String]) -> String {
        let mut all: std::collections::BTreeSet<&str> =
            classes.iter().map(String::as_str).collect();
        loop {
            let n = all.len();
            let user = self.classes.iter().map(|c| (c.0.as_str(), c.1.as_str()));
            for (c, base) in RAISED.into_iter().chain(user) {
                if all.contains(base) {
                    all.insert(c);
                }
            }
            if all.len() == n {
                return all.into_iter().collect::<Vec<_>>().join(" ");
            }
        }
    }
    /// The name of a caught exception, read as its text; `e.args`, `type(e).__name__` too.
    fn exception(&mut self) -> Option<E> {
        let line = self.line();
        let Tok::Name(n) = self.at(0).clone() else {
            return None;
        };
        // A part of one, handed to a function.
        if let Some(base) = raises::PARTS.iter().find_map(|p| n.strip_suffix(p)) {
            let i = self.caught.iter().rposition(|c| c.0 == base)?;
            self.caught[i].1 = true;
            self.pos += 1;
            return Some(self.mk(line, K::Name(n)));
        }
        let is = |p: &Self, i: usize, w: &str| {
            matches!(p.at(i), Tok::Name(m) if m == w) || matches!(p.at(i), Tok::Op(o) if *o == w)
        };
        if n == "isinstance" && is(self, 1, "(") && is(self, 3, ",") {
            let Tok::Name(e) = self.at(2).clone() else {
                return None;
            };
            let i = self.caught.iter().rposition(|c| c.0 == e)?;
            let mut classes = Vec::new();
            let mut k = 4;
            while !is(self, k, ")") {
                match self.at(k) {
                    Tok::Name(n) => classes.push(n.clone()),
                    Tok::Op("(" | "," | ".") => {}
                    _ => return None,
                }
                k += 1;
            }
            if is(self, 4, "(") {
                k += 1;
            }
            if !is(self, k, ")") {
                return None;
            }
            self.caught[i].1 = true;
            self.pos += k + 1;
            if classes
                .iter()
                .any(|c| c == "Exception" || c == "BaseException")
            {
                return Some(self.mk(line, K::Bool(true)));
            }
            let names = self.descendants(&classes);
            let names = self.mk(line, K::Str(names));
            let kind = self.mk(line, K::Name(format!("{e}$k")));
            return Some(self.mk(line, K::Call("$kind".into(), vec![kind, names], vec![])));
        }
        let (at, used, kind) = if n == "type"
            && is(self, 1, "(")
            && is(self, 3, ")")
            && is(self, 4, ".")
            && is(self, 5, "__name__")
        {
            (2, 6, true)
        } else if is(self, 1, ".")
            && is(self, 2, "__class__")
            && is(self, 3, ".")
            && is(self, 4, "__name__")
        {
            (0, 5, true)
        } else {
            (0, 1, false)
        };
        let Tok::Name(n) = self.at(at).clone() else {
            return None;
        };
        let i = self
            .caught
            .iter()
            .rposition(|c| c.0 == n && !n.is_empty())?;
        self.caught[i].1 = true;
        self.pos += used;
        let mut parts: Vec<E> = ["$k", "$i", "$m"]
            .iter()
            .map(|p| self.mk(line, K::Name(format!("{n}{p}"))))
            .collect();
        if kind {
            parts.truncate(1);
            return Some(self.mk(line, K::Call("$kname".into(), parts, vec![])));
        }
        let (short, long) = if self.rich {
            ("$excr", "$excsr")
        } else {
            ("$exc", "$excs")
        };
        // For `baifai try`: the kind, and the text if it comes from the program.
        if self.is(".") && is(self, 1, "__str__") {
            self.pos += 2;
            return Some(self.mk(line, K::Call(long.into(), parts, vec![])));
        }
        if let (true, true, Tok::Name(field), false) = (
            self.rich,
            self.is("."),
            self.at(1).clone(),
            is(self, 2, "("),
        ) {
            self.pos += 2;
            let m = parts.pop().unwrap();
            if field == "args" {
                return Some(self.mk(line, K::Call("$excargs".into(), vec![m], vec![])));
            }
            let field = self.mk(line, K::Str(field));
            return Some(self.mk(line, K::Idx(Box::new(m), Box::new(field))));
        }
        if self.is(".") && is(self, 1, "args") {
            self.pos += 2;
            let arg = parts.pop().unwrap();
            if self.is("[") && matches!((self.at(1), self.at(2)), (Tok::Int(0), Tok::Op("]"))) {
                self.pos += 3;
                return Some(arg);
            }
            return Some(self.mk(line, K::Tup(vec![arg])));
        }
        Some(self.mk(line, K::Call(short.into(), parts, vec![])))
    }

    /// The class, from `name` up through its bases, that defines part `what` of a shape.
    fn owner(&self, name: &str, what: usize) -> Option<String> {
        let mut c = name.to_owned();
        for _ in 0..=self.classes.len() {
            if self.shapes.get(&c).is_some_and(|s| s[what]) {
                return Some(c);
            }
            c.clone_from(&self.classes.iter().find(|x| x.0 == c)?.1);
        }
        None
    }
    /// `$m` for `raise kind(args)`: what Python's constructor would leave in the exception.
    fn fields(&mut self, line: u32, kind: &str, args: Vec<E>, named: Vec<(String, E)>) -> Res<()> {
        if args.iter().any(|a| matches!(a.k, K::Star(_))) {
            return err(line, "no '*' in the arguments of an exception");
        }
        let init = self.owner(kind, 0);
        if init.is_none() && !named.is_empty() {
            return err(line, format!("{kind}() takes no keyword arguments"));
        }
        let mut names = Vec::new();
        let set = |p: &mut Self, t: E, v: E| {
            p.before.push(S {
                line,
                k: SK::Assign(vec![t], v),
            });
        };
        for a in args {
            self.fresh += 1;
            let n = format!("$r{}", self.fresh);
            let t = self.mk(line, K::Name(n.clone()));
            set(self, t, a);
            names.push(n);
        }
        let m = |p: &mut Self| p.mk(line, K::Name("$m".into()));
        let parts = names.iter().map(|n| self.mk(line, K::Name(n.clone())));
        let parts = parts.collect();
        let (t, all) = (m(self), self.mk(line, K::Tup(parts)));
        let key = self.mk(line, K::Str("args".into()));
        let d = self.mk(line, K::Dict(vec![(key, all)]));
        set(self, t, d);
        // Constants of the bases first, so that those of the class itself win.
        let (mut calls, mut c) = (Vec::new(), kind.to_owned());
        while let Some(o) = self.owner(&c, 2) {
            calls.insert(0, (format!("_consts_{o}"), vec![], vec![]));
            let Some(b) = self.classes.iter().find(|x| x.0 == o) else {
                break;
            };
            c.clone_from(&b.1);
        }
        if let Some(o) = init {
            calls.push((format!("_init_{o}"), names, named));
        }
        for (f, names, named) in calls {
            let mut xs = vec![m(self)];
            xs.extend(names.into_iter().map(|n| self.mk(line, K::Name(n))));
            let c = self.mk(line, K::Call(f, xs, named));
            self.before.push(S {
                line,
                k: SK::Expr(c),
            });
        }
        if let Some(o) = self.owner(kind, 1) {
            let (a, b) = (m(self), m(self));
            let key = self.mk(line, K::Str("$text".into()));
            let t = self.mk(line, K::Idx(Box::new(a), Box::new(key)));
            let v = self.mk(line, K::Call(format!("_str_{o}"), vec![b], vec![]));
            set(self, t, v);
        }
        Ok(())
    }
    /// The parts of a class of exceptions as functions of the dict that holds the fields.
    fn methods(&self, class: &str, base: &str, body: &[(Tok, u32)]) -> Res<Vec<(Tok, u32)>> {
        let name = |s: &str| Tok::Name(s.to_owned());
        let (mut out, mut consts) = (Vec::new(), Vec::new());
        // The body starts with a line end and an indentation, and ends with a dedent.
        let mut i = 2;
        while i + 1 < body.len() {
            let line = body[i].1;
            let end = i + block_end(&body[i..], 0);
            let part = &body[i..end];
            i = end;
            match (&part[0].0, part.get(1).map(|t| &t.0)) {
                (Tok::Newline | Tok::Str(_) | Tok::Op("..." | ";"), _) => {}
                (Tok::Name(n), _) if n == "pass" => {}
                (Tok::Name(d), Some(Tok::Name(n)))
                    if d == "def" && matches!(n.as_str(), "__init__" | "__str__") =>
                {
                    let Some((Tok::Name(me), _)) = part.get(3) else {
                        return err(line, "a method needs its first parameter");
                    };
                    let new = if n == "__str__" { "_str_" } else { "_init_" };
                    out.push((name("def"), line));
                    out.push((name(&format!("{new}{class}")), line));
                    out.extend(self.with_fields(me, base, &part[2..]));
                }
                (Tok::Name(n), Some(Tok::Op("=" | ":"))) => {
                    let Some(k) = part.iter().position(|t| matches!(t.0, Tok::Op("="))) else {
                        continue;
                    };
                    for t in [
                        name("self"),
                        Tok::Op("["),
                        Tok::Str(n.clone()),
                        Tok::Op("]"),
                    ] {
                        consts.push((t, line));
                    }
                    consts.extend_from_slice(&part[k..]);
                }
                _ => {
                    return err(
                        line,
                        "a class of exceptions has fields, __init__ and __str__ only",
                    )
                }
            }
        }
        if !consts.is_empty() {
            let l = consts[0].1;
            let head = [
                name("def"),
                name(&format!("_consts_{class}")),
                Tok::Op("("),
                name("self"),
                Tok::Op(")"),
                Tok::Op(":"),
                Tok::Newline,
                Tok::Indent,
            ];
            out.extend(head.map(|t| (t, l)));
            out.append(&mut consts);
            out.push((Tok::Dedent, l));
        }
        Ok(out)
    }
    /// Replaces `self.x` by `self["x"]`, and the call of the base's `__init__` by what it does.
    fn with_fields(&self, me: &str, base: &str, part: &[(Tok, u32)]) -> Vec<(Tok, u32)> {
        let word = |i: usize, w: &str| matches!(part.get(i), Some((Tok::Name(n), _)) if n == w);
        let op = |i: usize, w: &str| matches!(part.get(i), Some((Tok::Op(o), _)) if *o == w);
        let (mut out, mut i) = (Vec::new(), 0);
        while i < part.len() {
            let line = part[i].1;
            // `super().__init__(` or `Base.__init__(self,`
            let after = if word(i, "super") && op(i + 1, "(") && op(i + 2, ")") {
                i + 3
            } else {
                i + 1
            };
            if matches!(part[i].0, Tok::Name(_))
                && op(after, ".")
                && word(after + 1, "__init__")
                && op(after + 2, "(")
            {
                let mut k = after + 3;
                if word(k, me) && after == i + 1 {
                    k += 1 + usize::from(op(k + 1, ","));
                }
                let (from, mut depth) = (k, 1);
                while k < part.len() {
                    match part[k].0 {
                        Tok::Op("(" | "[" | "{") => depth += 1,
                        Tok::Op(")" | "]" | "}") => depth -= 1,
                        _ => {}
                    }
                    if depth == 0 {
                        break;
                    }
                    k += 1;
                }
                let args = self.with_fields(me, base, &part[from..k]);
                let head = if let Some(o) = self.owner(base, 0) {
                    vec![
                        Tok::Name(format!("_init_{o}")),
                        Tok::Op("("),
                        Tok::Name(me.to_owned()),
                        Tok::Op(","),
                    ]
                } else {
                    vec![
                        Tok::Name(me.to_owned()),
                        Tok::Op("["),
                        Tok::Str("args".into()),
                        Tok::Op("]"),
                        Tok::Op("="),
                        Tok::Op("("),
                    ]
                };
                let open = self.owner(base, 0).is_none()
                    && !args.is_empty()
                    && !matches!(args[args.len() - 1].0, Tok::Op(","));
                out.extend(head.into_iter().map(|t| (t, line)));
                out.extend(args);
                if open {
                    out.push((Tok::Op(","), line));
                }
                out.push((Tok::Op(")"), line));
                i = k + 1;
                continue;
            }
            match (&part[i].0, part.get(i + 2).map(|t| &t.0)) {
                (Tok::Name(n), Some(Tok::Name(f)))
                    if n == me && op(i + 1, ".") && !op(i + 3, "(") =>
                {
                    let t = [
                        Tok::Name(n.clone()),
                        Tok::Op("["),
                        Tok::Str(f.clone()),
                        Tok::Op("]"),
                    ];
                    out.extend(t.map(|t| (t, line)));
                    i += 3;
                    // `self.x: int = ...`
                    let starts = matches!(
                        part.get(i.wrapping_sub(4)).map(|t| &t.0),
                        Some(Tok::Newline | Tok::Indent | Tok::Dedent | Tok::Op(";"))
                    );
                    if starts && op(i, ":") {
                        while i < part.len() && !op(i, "=") && !matches!(part[i].0, Tok::Newline) {
                            i += 1;
                        }
                    }
                    continue;
                }
                (Tok::FStr(s), _) => out.push((Tok::FStr(fields_in(s, me)), line)),
                (t, _) => out.push((t.clone(), line)),
            }
            i += 1;
        }
        out
    }

    /// Exception classes only: they carry a name, and fields.
    fn class(&mut self) -> Res<()> {
        let (line, start) = (self.line(), self.pos);
        self.pos += 1;
        let name = self.name()?;
        if self.objects.has(&name) {
            return self.objects(start);
        }
        let mut base = String::new();
        if self.eat("(") {
            while !self.eat(")") {
                if let Tok::Name(n) = self.at(0) {
                    base.clone_from(n);
                }
                self.pos += 1;
            }
        }
        let mut root = base.clone();
        for _ in 0..self.classes.len() {
            if let Some(c) = self.classes.iter().find(|c| c.0 == root) {
                root.clone_from(&c.1);
            }
        }
        if !(root.ends_with("Error") || root.ends_with("Exception")) {
            return err(line, "a class cannot extend a built-in type");
        }
        self.want(":")?;
        let (start, end) = (self.pos, block_end(&self.toks, start));
        self.pos = end;
        if self.rich && self.shapes.get(&name).is_some_and(|s| *s != [false; 3]) {
            let body = self.toks[start..self.pos].to_vec();
            let new = self.methods(&name, &base, &body)?;
            self.toks.splice(self.pos..self.pos, new);
        }
        Ok(())
    }

    fn import(&mut self) -> Res<()> {
        let from = self.is_kw("from");
        self.pos += 1;
        let m = self.name()?;
        if from && matches!(m.as_str(), "datetime" | "calendar") {
            return self.date_import(&m);
        }
        if !(is_module(&m)
            || self.dates.contains_key(&m)
            || matches!(
                m.as_str(),
                "typing" | "__future__" | "dataclasses" | "operator"
            ))
        {
            return self.absent(&m);
        }
        while !matches!(self.at(0), Tok::Newline | Tok::Op(";") | Tok::End) {
            self.pos += 1;
        }
        Ok(())
    }

    /// An import of a module that is not here only matters where the program uses it.
    fn absent(&mut self, module: &str) -> Res<()> {
        let mut names = vec![module.to_owned()];
        while !matches!(self.at(0), Tok::Newline | Tok::Op(";") | Tok::End) {
            if let Tok::Name(n) = self.at(0) {
                names.push(n.clone());
            }
            self.pos += 1;
        }
        names.retain(|n| !matches!(n.as_str(), "import" | "as"));
        match self.used(&names) {
            Some((line, _)) => err(line, format!("module '{module}' is not available")),
            None => Ok(()),
        }
    }
    /// The first use of one of these names from here on.
    fn used(&self, names: &[String]) -> Option<(u32, String)> {
        (self.pos..self.toks.len()).find_map(|i| match &self.toks[i] {
            (Tok::Name(n), line) if names.contains(n) => {
                let member = matches!(self.toks[i - 1].0, Tok::Op("."));
                (!member).then(|| (*line, n.clone()))
            }
            _ => None,
        })
    }

    /// `def f(` or `f(...):` / `f(...)->T:` at the start of a statement.
    fn is_def(&self) -> bool {
        if self.is_kw("def") {
            return true;
        }
        if !matches!((self.at(0), self.at(1)), (Tok::Name(_), Tok::Op("("))) {
            return false;
        }
        let (mut n, mut depth) = (1, 0);
        loop {
            match self.at(n) {
                Tok::Op("(" | "[" | "{") => depth += 1,
                Tok::Op(")" | "]" | "}") => depth -= 1,
                Tok::Newline | Tok::End => return false,
                _ => {}
            }
            n += 1;
            if depth == 0 {
                return matches!(self.at(n), Tok::Op(":" | "->")) && !self.keyword_at(0);
            }
        }
    }
    fn keyword_at(&self, n: usize) -> bool {
        matches!(self.at(n), Tok::Name(w) if matches!(w.as_str(), "if" | "while" | "for" | "elif" | "return" | "not" | "assert" | "in" | "lambda" | "and" | "or" | "else" | "except" | "match" | "case"))
    }

    fn open(&mut self, name: String, line: u32, test: bool) -> usize {
        self.funs.push(Fun {
            name,
            line,
            params: Vec::new(),
            ret: None,
            body: Vec::new(),
            parent: self.cur,
            test,
            constant: false,
            memo: None,
        });
        self.cur = Some(self.funs.len() - 1);
        self.funs.len() - 1
    }
    fn close(&mut self, i: usize, body: Vec<S>) {
        let line = self.funs[i].line;
        self.funs[i].body = body;
        if self.gens.contains(&i) {
            // A generator is the list of what it yields.
            let body = std::mem::take(&mut self.funs[i].body);
            let (n, l) = (
                self.mk(line, K::Name("$out".into())),
                self.mk(line, K::List(vec![])),
            );
            let mut b = vec![S {
                line,
                k: SK::Assign(vec![n], l),
            }];
            b.extend(self.finish(body));
            let v = self.generated(line);
            b.push(S {
                line,
                k: SK::Ret(Some(v)),
            });
            self.funs[i].body = b;
        }
        self.cur = self.funs[i].parent;
    }

    fn generated(&mut self, line: u32) -> E {
        let n = self.mk(line, K::Name("$out".into()));
        self.mk(line, K::Call("$iter".into(), vec![n], vec![]))
    }
    fn finish(&mut self, ss: Vec<S>) -> Vec<S> {
        ss.into_iter()
            .map(|s| {
                let line = s.line;
                let k = match s.k {
                    SK::Ret(_) => SK::Ret(Some(self.generated(line))),
                    SK::For(t, i, a, b) => SK::For(t, i, self.finish(a), self.finish(b)),
                    SK::While(c, a, b) => SK::While(c, self.finish(a), self.finish(b)),
                    SK::If(c, a, b) => SK::If(c, self.finish(a), self.finish(b)),
                    SK::Try(a, b, c) => SK::Try(self.finish(a), self.finish(b), self.finish(c)),
                    k => k,
                };
                S { line, k }
            })
            .collect()
    }

    fn def(&mut self) -> Res<usize> {
        let line = self.line();
        self.eat_kw("def");
        let name = self.name()?;
        let i = self.open(name, line, false);
        self.want("(")?;
        while !self.eat(")") {
            if self.is("*") && matches!(self.at(1), Tok::Op(",")) || self.is("/") {
                self.pos += 1 + usize::from(matches!(self.at(1), Tok::Op(",")));
                continue;
            }
            if self.eat("**") {
                return err(line, "no ** parameters: pass a dict");
            }
            let star = if self.eat("*") { "*" } else { "" };
            let p = format!("{star}{}", self.name()?);
            let t = if self.eat(":") {
                Some(self.ann()?)
            } else {
                None
            };
            let d = if self.eat("=") {
                let from = self.pos;
                let d = self.expr()?;
                Some(self.once(&p, from, d))
            } else {
                None
            };
            self.funs[i].params.push((p, t, d));
            if !self.is(")") {
                self.want(",")?;
            }
        }
        if self.eat("->") {
            self.funs[i].ret = Some(self.ann()?);
        }
        self.want(":")?;
        // A parameter that is a caught exception.
        let parts = self.funs[i].params.iter();
        let given: Vec<_> = parts
            .filter_map(|p| p.0.strip_suffix("$k").map(str::to_owned))
            .collect();
        let before = self.caught.len();
        self.caught.extend(given.into_iter().map(|n| (n, false)));
        let defaults = std::mem::take(&mut self.before);
        let body = self.suite()?;
        self.before = defaults;
        self.caught.truncate(before);
        self.close(i, body);
        Ok(i)
    }

    fn ann(&mut self) -> Res<Ann> {
        let line = self.line();
        if self.eat("[") {
            let t = self.ann()?;
            self.want("]")?;
            return Ok(Ann::List(Box::new(t)));
        }
        if self.eat("{") {
            let t = self.ann()?;
            if self.eat(":") {
                let v = self.ann()?;
                self.want("}")?;
                return Ok(Ann::Map(Box::new(t), Box::new(v)));
            }
            self.want("}")?;
            return Ok(Ann::Set(Box::new(t)));
        }
        if self.eat("(") {
            let mut xs = Vec::new();
            while !self.eat(")") {
                xs.push(self.ann()?);
                if !self.is(")") {
                    self.want(",")?;
                }
            }
            return Ok(Ann::Tup(xs));
        }
        if let Tok::Str(s) = self.at(0).clone() {
            self.pos += 1;
            return Parser::new(&s, line)?.ann();
        }
        let n = self.name()?;
        let mut args = Vec::new();
        if self.eat("[") {
            while !self.eat("]") {
                if self.eat("...") {
                    args.push(Ann::Any);
                } else {
                    args.push(self.ann()?);
                }
                if !self.is("]") {
                    self.want(",")?;
                }
            }
        }
        let mut a = args.into_iter();
        let mut one = || Box::new(a.next().unwrap_or(Ann::Any));
        Ok(match n.as_str() {
            "int" | "I" => Ann::Int,
            "bool" | "B" => Ann::Bool,
            "str" | "S" => Ann::Str,
            "bytes" => Ann::Bytes,
            "None" => Ann::Unit,
            "list" | "List" | "deque" | "Iterable" | "Sequence" => Ann::List(one()),
            "set" | "Set" | "frozenset" => Ann::Set(one()),
            "dict" | "Dict" | "defaultdict" | "Counter" => Ann::Map(one(), one()),
            "tuple" | "Tuple" => {
                let xs: Vec<Ann> = a.collect();
                match xs.as_slice() {
                    [] => Ann::Any,
                    [t, Ann::Any] => Ann::List(Box::new(t.clone())),
                    _ => Ann::Tup(xs),
                }
            }
            "object" | "Any" => Ann::Any,
            // An annotation changes nothing: one that says nothing here is skipped.
            _ => Ann::Any,
        })
    }

    fn end_stmt(&mut self) -> Res<()> {
        if self.eat(";") {
            return Ok(());
        }
        match self.at(0) {
            Tok::Newline => {
                self.pos += 1;
                Ok(())
            }
            Tok::End | Tok::Dedent => Ok(()),
            t => err(self.line(), format!("unexpected {}", show(t))),
        }
    }

    fn suite(&mut self) -> Res<Vec<S>> {
        let mut out = Vec::new();
        if !matches!(self.at(0), Tok::Newline) {
            loop {
                let s = self.stmt()?;
                out.append(&mut self.before);
                out.push(s);
                match self.at(0) {
                    Tok::Newline => {
                        self.pos += 1;
                        return Ok(out);
                    }
                    Tok::Op(";") => {
                        self.pos += 1;
                        if matches!(self.at(0), Tok::Newline) {
                            self.pos += 1;
                            return Ok(out);
                        }
                    }
                    // A compound statement consumed its own newline.
                    _ if matches!(self.toks[self.pos - 1].0, Tok::Newline | Tok::Dedent) => {
                        return Ok(out)
                    }
                    t => return err(self.line(), format!("unexpected {}", show(t))),
                }
            }
        }
        self.pos += 1;
        if !matches!(self.at(0), Tok::Indent) {
            return err(self.line(), "expected an indented block");
        }
        self.pos += 1;
        while !matches!(self.at(0), Tok::Dedent | Tok::End) {
            if matches!(self.at(0), Tok::Newline | Tok::Op(";")) {
                self.pos += 1;
                continue;
            }
            if matches!(self.at(0), Tok::Indent) {
                return err(self.line(), "unexpected indentation");
            }
            let s = self.stmt()?;
            out.append(&mut self.before);
            out.push(s);
            if !matches!(self.toks[self.pos - 1].0, Tok::Newline | Tok::Dedent) {
                self.end_stmt()?;
            }
        }
        if matches!(self.at(0), Tok::Dedent) {
            self.pos += 1;
        }
        Ok(out)
    }

    fn stmt(&mut self) -> Res<S> {
        let line = self.line();
        let s = |k| Ok(S { line, k });
        if self.eat("@") {
            let (own, memo) = self.decorator()?;
            self.pos += 1;
            let d = self.stmt()?;
            if let Some(own) = own {
                // Below `d` stands the definition, perhaps with decorators of its own.
                let mut name = None;
                super::sugar::loops(std::slice::from_ref(&d), &mut |s| {
                    if let SK::Def(i) = s.k {
                        name = Some(self.funs[i].name.clone());
                    }
                });
                let Some(name) = name else {
                    return err(line, "expected a function after its decorator");
                };
                let v = self.mk(line, K::Name(name.clone()));
                let v = self.decorated(line, own, v);
                let (t, one) = (self.mk(line, K::Name(name)), self.mk(line, K::Bool(true)));
                let set = S {
                    line,
                    k: SK::Assign(vec![t], v),
                };
                return s(SK::If(one, vec![d, set], vec![]));
            }
            if let (SK::Def(i), true) = (&d.k, memo) {
                let n = format!("memo'{i}");
                self.funs[*i].memo = Some(n.clone());
                let (n, m) = (self.mk(line, K::Name(n)), self.mk(line, K::Dict(vec![])));
                let one = self.mk(line, K::Bool(true));
                return s(SK::If(
                    one,
                    vec![
                        S {
                            line,
                            k: SK::Assign(vec![n], m),
                        },
                        d,
                    ],
                    vec![],
                ));
            }
            return Ok(d);
        }
        if self.is_kw("match") && self.is_match() {
            self.pos += 1;
            return self.matching(line);
        }
        if self.is_def() {
            let i = self.def()?;
            return s(SK::Def(i));
        }
        if let Tok::Name(w) = self.at(0).clone() {
            let after = self.pos + 1;
            match w.as_str() {
                "pass" => {
                    self.pos = after;
                    return s(SK::Pass);
                }
                "break" => {
                    self.pos = after;
                    return s(SK::Break);
                }
                "continue" => {
                    self.pos = after;
                    return s(SK::Continue);
                }
                "return" => {
                    self.pos = after;
                    let none = matches!(self.at(0), Tok::Newline | Tok::Op(";") | Tok::End);
                    let v = if none { None } else { Some(self.tuple_expr()?) };
                    return s(SK::Ret(v));
                }
                "raise" => {
                    self.pos = after;
                    return self.raise(line);
                }
                "assert" => {
                    self.pos = after;
                    let c = self.expr()?;
                    if self.eat(",") {
                        // The runtime names the error that a failed check stands for.
                        if let K::Str(m) = self.expr()?.k {
                            if let Some(kind) = m.strip_prefix('!') {
                                let c = self.mk(line, K::Un("not", Box::new(c)));
                                return s(SK::If(
                                    c,
                                    vec![S {
                                        line,
                                        k: SK::Raise(format!("{kind}!")),
                                    }],
                                    vec![],
                                ));
                            }
                        }
                    }
                    return s(SK::Assert(c));
                }
                "nonlocal" | "global" => {
                    self.pos = after;
                    let mut ns = vec![self.name()?];
                    while self.eat(",") {
                        ns.push(self.name()?);
                    }
                    return s(SK::Outer(ns));
                }
                "del" => {
                    self.pos = after;
                    let e = self.postfix()?;
                    if self.is(",") {
                        let one = self.mk(line, K::Bool(true));
                        let mut ds = vec![S {
                            line,
                            k: SK::Del(e),
                        }];
                        while self.eat(",") {
                            ds.push(S {
                                line,
                                k: SK::Del(self.postfix()?),
                            });
                        }
                        return s(SK::If(one, ds, vec![]));
                    }
                    return s(SK::Del(e));
                }
                "if" => {
                    self.pos = after;
                    return self.if_rest(line);
                }
                "while" => {
                    self.pos = after;
                    let c = self.expr()?;
                    self.want(":")?;
                    let b = self.suite()?;
                    let e = self.else_block()?;
                    return s(SK::While(c, b, e));
                }
                "for" => {
                    self.pos = after;
                    let t = self.targets()?;
                    let it = if self.eat("<") {
                        let n = self.expr()?;
                        self.mk(line, K::Call("range".into(), vec![n], vec![]))
                    } else {
                        if !self.eat_kw("in") {
                            return err(line, "expected 'in' after the loop variable");
                        }
                        self.tuple_expr()?
                    };
                    self.want(":")?;
                    let b = self.suite()?;
                    let e = self.else_block()?;
                    return s(SK::For(t, it, b, e));
                }
                "try" => {
                    self.pos = after;
                    self.want(":")?;
                    let b = self.suite()?;
                    return self.handlers(line, b);
                }
                "import" | "from" => {
                    self.import()?;
                    return s(SK::Pass);
                }
                "yield" => {
                    self.pos = after;
                    let Some(f) = self.cur else {
                        return err(line, "yield outside a function");
                    };
                    self.gens.insert(f);
                    let m = if self.eat_kw("from") {
                        "extend"
                    } else {
                        "append"
                    };
                    let v = self.tuple_expr()?;
                    let out = self.mk(line, K::Name("$out".into()));
                    let c = self.mk(line, K::Meth(Box::new(out), m.into(), vec![v], vec![]));
                    return s(SK::Expr(c));
                }
                "class" => {
                    self.class()?;
                    self.pos -= 1;
                    return s(SK::Pass);
                }
                "with" | "async" => {
                    return err(line, format!("'{w}' is not available here"));
                }
                _ => {}
            }
        }
        let e = self.tuple_expr()?;
        if self.eat(":") {
            let t = self.ann()?;
            if self.eat("=") {
                let v = self.tuple_expr()?;
                let one = self.mk(line, K::Bool(true));
                let body = vec![
                    S {
                        line,
                        k: SK::Note(e.clone(), t),
                    },
                    S {
                        line,
                        k: SK::Assign(vec![e], v),
                    },
                ];
                return s(SK::If(one, body, vec![]));
            }
            return s(SK::Note(e, t));
        }
        for (op, bin) in [
            ("+=", "+"),
            ("-=", "-"),
            ("*=", "*"),
            ("/=", "/"),
            ("//=", "//"),
            ("%=", "%"),
            ("&=", "&"),
            ("|=", "|"),
            ("^=", "^"),
            ("<<=", "<<"),
            (">>=", ">>"),
            ("**=", "**"),
        ] {
            if self.eat(op) {
                let v = self.tuple_expr()?;
                return s(SK::Aug(e, bin, v));
            }
        }
        if self.is("=") {
            let mut ts = vec![e];
            while self.eat("=") {
                ts.push(self.tuple_expr()?);
            }
            let v = ts.pop().unwrap();
            if self.values {
                return s(SK::Assign(ts, v));
            }
            if let ([E { k: K::Name(n), .. }], K::Lambda(..)) = (ts.as_slice(), &v.k) {
                // A named lambda is a function.
                let K::Lambda(ps, b) = v.k else {
                    unreachable!()
                };
                self.funs.push(Fun {
                    name: n.clone(),
                    line,
                    params: ps.into_iter().map(|p| (p, None, None)).collect(),
                    ret: None,
                    body: vec![S {
                        line,
                        k: SK::Ret(Some(*b)),
                    }],
                    parent: self.cur,
                    test: false,
                    constant: false,
                    memo: None,
                });
                return s(SK::Def(self.funs.len() - 1));
            }
            if let ([E { k: K::Name(n), .. }], true) = (ts.as_slice(), is_table(&v, &self.funs)) {
                self.tables.push((n.clone(), v));
                return s(SK::Pass);
            }
            return s(SK::Assign(ts, v));
        }
        s(SK::Expr(e))
    }

    /// Is this `match` the start of a statement? Only then does a `case` follow the colon.
    fn is_match(&self) -> bool {
        let mut n = 1;
        loop {
            match self.at(n) {
                Tok::End => return false,
                Tok::Newline => {
                    return matches!((self.at(n - 1), self.at(n + 1), self.at(n + 2)), (Tok::Op(":"), Tok::Indent, Tok::Name(c)) if c == "case");
                }
                _ => n += 1,
            }
        }
    }
    fn matching(&mut self, line: u32) -> Res<S> {
        let v = self.tuple_expr()?;
        self.want(":")?;
        self.pos += 2;
        self.fresh += 1;
        let subject = format!("$m{}", self.fresh);
        let mut arms = Vec::new();
        while !matches!(self.at(0), Tok::Dedent | Tok::End) {
            if self.at(0) == &Tok::Newline {
                self.pos += 1;
                continue;
            }
            let l = self.line();
            if !self.eat_kw("case") {
                return err(l, "expected 'case'");
            }
            let at = self.mk(l, K::Name(subject.clone()));
            let (mut conds, mut binds) = (Vec::new(), Vec::new());
            self.pattern(at, true, &mut conds, &mut binds)?;
            if self.eat_kw("if") {
                let g = self.expr()?;
                let g = if binds.is_empty() {
                    g
                } else {
                    self.mk(l, K::Do(std::mem::take(&mut binds), Box::new(g)))
                };
                conds.push(g);
            }
            self.want(":")?;
            binds.extend(self.suite()?);
            let c = conds
                .into_iter()
                .reduce(|a, b| self.mk(l, K::And(Box::new(a), Box::new(b))));
            arms.push((l, c, binds));
        }
        if matches!(self.at(0), Tok::Dedent) {
            self.pos += 1;
        }
        let mut rest = Vec::new();
        for (l, c, body) in arms.into_iter().rev() {
            rest = match c {
                None => body,
                Some(c) => vec![S {
                    line: l,
                    k: SK::If(c, body, rest),
                }],
            };
        }
        let t = self.mk(line, K::Name(subject));
        rest.insert(
            0,
            S {
                line,
                k: SK::Assign(vec![t], v),
            },
        );
        let one = self.mk(line, K::Bool(true));
        Ok(S {
            line,
            k: SK::If(one, rest, vec![]),
        })
    }
    /// One pattern: what must hold for `at`, and the names it binds.
    fn pattern(&mut self, at: E, open: bool, conds: &mut Vec<E>, binds: &mut Vec<S>) -> Res<()> {
        let line = self.line();
        let from = self.pos;
        // `a, b` without brackets is a sequence.
        let mut depth = 0;
        let mut n = 0;
        let mut comma = false;
        loop {
            match self.at(n) {
                _ if !open => break,
                Tok::Op("(" | "[" | "{") => depth += 1,
                Tok::Op(")" | "]" | "}") => depth -= 1,
                Tok::Op(",") if depth == 0 => comma = true,
                Tok::Op(":") if depth == 0 => break,
                Tok::Name(n) if n == "if" && depth == 0 => break,
                Tok::Newline | Tok::End => break,
                _ => {}
            }
            n += 1;
        }
        let close = if comma {
            ""
        } else if self.eat("[") {
            "]"
        } else if self.eat("(") {
            ")"
        } else {
            // Literals joined by `|`, or a name.
            let mut any: Option<E> = None;
            loop {
                let l = self.line();
                let v = match self.at(0).clone() {
                    Tok::Name(n) if !matches!(n.as_str(), "None" | "True" | "False") => {
                        self.pos += 1;
                        if self.is("(") || self.is(".") {
                            return err(l, "a case is a literal, a name, or a list of them");
                        }
                        if n != "_" {
                            let t = self.mk(l, K::Name(n));
                            binds.push(S {
                                line: l,
                                k: SK::Assign(vec![t], at),
                            });
                        }
                        return Ok(());
                    }
                    _ => self.unary()?,
                };
                let a = self.again(&at);
                let c = self.mk(l, K::Cmp(Box::new(a), vec![("==", v)]));
                any = Some(match any {
                    None => c,
                    Some(x) => self.mk(l, K::Or(Box::new(x), Box::new(c))),
                });
                if !self.eat("|") {
                    break;
                }
            }
            conds.push(any.unwrap());
            return Ok(());
        };
        // Count the parts and find a star first.
        let start = self.pos;
        let (mut parts, mut star, mut d) = (0i64, None, 0);
        let mut last = true;
        loop {
            match self.at(0) {
                Tok::Op(c) if d == 0 && *c == close => break,
                Tok::Op(":") if d == 0 && close.is_empty() => break,
                Tok::Name(n) if n == "if" && d == 0 && close.is_empty() => break,
                Tok::Newline | Tok::End => return err(line, "unclosed pattern"),
                Tok::Op(",") if d == 0 => last = true,
                t => {
                    if last {
                        if matches!(t, Tok::Op("*")) {
                            star = Some(parts);
                        }
                        parts += 1;
                        last = false;
                    }
                    match t {
                        Tok::Op("(" | "[" | "{") => d += 1,
                        Tok::Op(")" | "]" | "}") => d -= 1,
                        _ => {}
                    }
                }
            }
            self.pos += 1;
        }
        self.pos = start;
        if close == ")"
            && parts == 1
            && star.is_none()
            && !matches!(self.toks[start..].iter().position(|t| matches!(t.0, Tok::Op(","))), Some(k) if k < 3)
        {
            // Only brackets around one pattern.
            self.pattern(at, false, conds, binds)?;
            return self.want(")");
        }
        let _ = from;
        let a = self.again(&at);
        let n = self.mk(line, K::Call("len".into(), vec![a], vec![]));
        let k = self.mk(line, K::Int(parts - i64::from(star.is_some())));
        conds.push(self.mk(
            line,
            K::Cmp(
                Box::new(n),
                vec![(if star.is_some() { ">=" } else { "==" }, k)],
            ),
        ));
        for i in 0..parts {
            let sub = self.again(&at);
            if star == Some(i) {
                self.pos += 1;
                let n = self.name()?;
                if n != "_" {
                    let lo = self.mk(line, K::Int(i));
                    let hi = if i + 1 < parts {
                        Some(self.mk(line, K::Int(i + 1 - parts)))
                    } else {
                        None
                    };
                    let v = self.mk(line, K::Slice(Box::new(sub), vec![Some(lo), hi, None]));
                    let t = self.mk(line, K::Name(n));
                    binds.push(S {
                        line,
                        k: SK::Assign(vec![t], v),
                    });
                }
            } else {
                let j = self.mk(
                    line,
                    K::Int(if star.is_some_and(|s| i > s) {
                        i - parts
                    } else {
                        i
                    }),
                );
                let sub = self.mk(line, K::Idx(Box::new(sub), Box::new(j)));
                self.pattern(sub, false, conds, binds)?;
            }
            self.eat(",");
        }
        if !close.is_empty() {
            self.want(close)?;
        }
        Ok(())
    }
    fn again(&mut self, e: &E) -> E {
        let mut e = e.clone();
        let mut ids = self.ids;
        super::sugar::walk_mut(&mut e, &mut |x| {
            ids += 1;
            x.id = ids;
        });
        self.ids = ids;
        e
    }

    fn else_block(&mut self) -> Res<Vec<S>> {
        if self.eat_kw("else") {
            self.want(":")?;
            return self.suite();
        }
        Ok(vec![])
    }

    fn if_rest(&mut self, line: u32) -> Res<S> {
        let c = self.expr()?;
        self.want(":")?;
        let a = self.suite()?;
        let l2 = self.line();
        let b = if self.eat_kw("elif") {
            vec![self.if_rest(l2)?]
        } else {
            self.else_block()?
        };
        Ok(S {
            line,
            k: SK::If(c, a, b),
        })
    }

    /// Loop targets stop before `in` and `<`.
    fn targets(&mut self) -> Res<E> {
        let line = self.line();
        let mut xs = vec![self.target()?];
        let mut many = false;
        while self.eat(",") {
            many = true;
            if self.is_kw("in") {
                break;
            }
            xs.push(self.target()?);
        }
        if many {
            return Ok(self.mk(line, K::Tup(xs)));
        }
        Ok(xs.pop().unwrap())
    }
    fn target(&mut self) -> Res<E> {
        let line = self.line();
        if self.eat("*") {
            let t = self.target()?;
            return Ok(self.mk(line, K::Star(Box::new(t))));
        }
        for (o, c) in [("(", ")"), ("[", "]")] {
            if self.eat(o) {
                let mut t = self.targets()?;
                self.want(c)?;
                if !matches!(t.k, K::Tup(_)) && o == "[" {
                    t = self.mk(line, K::Tup(vec![t]));
                }
                return Ok(t);
            }
        }
        let n = self.name()?;
        Ok(self.mk(line, K::Name(n)))
    }

    pub fn tuple_expr(&mut self) -> Res<E> {
        let line = self.line();
        let first = self.star_expr()?;
        if !self.is(",") {
            return Ok(first);
        }
        let mut xs = vec![first];
        while self.eat(",") {
            if matches!(
                self.at(0),
                Tok::Newline | Tok::End | Tok::Op(")" | "=" | ":" | "]" | ";")
            ) {
                break;
            }
            xs.push(self.star_expr()?);
        }
        Ok(self.mk(line, K::Tup(xs)))
    }
    fn star_expr(&mut self) -> Res<E> {
        let line = self.line();
        if self.eat("*") {
            let e = self.or()?;
            return Ok(self.mk(line, K::Star(Box::new(e))));
        }
        self.expr()
    }

    pub fn expr(&mut self) -> Res<E> {
        let line = self.line();
        if self.eat_kw("lambda") {
            let (mut ps, mut ds) = (Vec::new(), Vec::new());
            while !self.eat(":") {
                ps.push(self.name()?);
                if self.eat("=") {
                    if !self.values {
                        return err(line, "a lambda has no default values");
                    }
                    ds.push(self.expr()?);
                }
                if !self.is(":") {
                    self.want(",")?;
                }
            }
            let b = self.expr()?;
            let f = self.mk(line, K::Lambda(ps, Box::new(b)));
            if ds.is_empty() {
                return Ok(f);
            }
            return Ok(self.mk(line, K::Meth(Box::new(f), "$defaults".into(), ds, vec![])));
        }
        let a = self.or()?;
        if let K::Name(n) = &a.k {
            if self.is(":=") {
                let n = n.clone();
                self.pos += 1;
                let v = self.expr()?;
                let get = self.mk(line, K::Name(n));
                return Ok(self.mk(
                    line,
                    K::Do(
                        vec![S {
                            line,
                            k: SK::Assign(vec![a], v),
                        }],
                        Box::new(get),
                    ),
                ));
            }
        }
        if self.eat_kw("if") {
            let c = self.or()?;
            if !self.eat_kw("else") {
                return err(line, "expected 'else' in 'a if c else b'");
            }
            let b = self.expr()?;
            return Ok(self.mk(line, K::If(Box::new(c), Box::new(a), Box::new(b))));
        }
        Ok(a)
    }
    fn or(&mut self) -> Res<E> {
        let line = self.line();
        let mut a = self.and()?;
        while self.eat_kw("or") {
            let b = self.and()?;
            a = self.mk(line, K::Or(Box::new(a), Box::new(b)));
        }
        Ok(a)
    }
    fn and(&mut self) -> Res<E> {
        let line = self.line();
        let mut a = self.not()?;
        while self.eat_kw("and") {
            let b = self.not()?;
            a = self.mk(line, K::And(Box::new(a), Box::new(b)));
        }
        Ok(a)
    }
    fn not(&mut self) -> Res<E> {
        let line = self.line();
        if self.eat_kw("not") {
            let a = self.not()?;
            return Ok(self.mk(line, K::Un("not", Box::new(a))));
        }
        let a = self.bin(0)?;
        let mut rest = Vec::new();
        loop {
            let op = match self.at(0) {
                Tok::Op(o @ ("==" | "!=" | "<" | "<=" | ">" | ">=")) => o,
                Tok::Name(w) if w == "in" => "in",
                Tok::Name(w) if w == "is" => {
                    if matches!(self.at(1), Tok::Name(n) if n == "not") {
                        self.pos += 1;
                        "is not"
                    } else {
                        "is"
                    }
                }
                Tok::Name(w) if w == "not" && matches!(self.at(1), Tok::Name(n) if n == "in") => {
                    self.pos += 1;
                    "not in"
                }
                _ => break,
            };
            self.pos += 1;
            let mut b = self.bin(0)?;
            self.types(&mut b);
            let left = rest.last().map_or(&a, |r: &(&str, E)| &r.1);
            // `is None` is an ordinary comparison. Anything else asks for the same object.
            let none = matches!(b.k, K::None) || matches!(left.k, K::None);
            let op = match op {
                "is" if none => "==",
                "is not" if none => "!=",
                op => op,
            };
            rest.push((op, b));
        }
        if rest.is_empty() {
            return Ok(a);
        }
        let mut a = a;
        self.types(&mut a);
        Ok(self.mk(line, K::Cmp(Box::new(a), rest)))
    }
    fn bin(&mut self, level: usize) -> Res<E> {
        const LEVELS: [&[&str]; 6] = [
            &["|"],
            &["^"],
            &["&"],
            &["<<", ">>"],
            &["+", "-"],
            &["*", "/", "//", "%"],
        ];
        if level == LEVELS.len() {
            return self.unary();
        }
        let line = self.line();
        let mut a = self.bin(level + 1)?;
        while let Tok::Op(o) = *self.at(0) {
            if !LEVELS[level].contains(&o) {
                break;
            }
            self.pos += 1;
            let b = self.bin(level + 1)?;
            a = self.mk(line, K::Bin(o, Box::new(a), Box::new(b)));
        }
        Ok(a)
    }
    fn unary(&mut self) -> Res<E> {
        let line = self.line();
        for op in ["-", "+", "~"] {
            if self.eat(op) {
                let a = self.unary()?;
                return Ok(match (op, &a.k) {
                    ("-", K::Int(n)) if *n != i64::MIN => E {
                        k: K::Int(n.wrapping_neg()),
                        ..a
                    },
                    ("+", _) => a,
                    ("-", K::Call(f, xs, _))
                        if f == "$big"
                            && matches!(&xs[0].k, K::Str(s) if s == "9223372036854775808") =>
                    {
                        self.mk(line, K::Int(i64::MIN))
                    }
                    _ => self.mk(line, K::Un(op_static(op), Box::new(a))),
                });
            }
        }
        let a = self.postfix()?;
        if self.eat("**") {
            let b = self.unary()?;
            return Ok(self.mk(line, K::Bin("**", Box::new(a), Box::new(b))));
        }
        Ok(a)
    }

    fn args(&mut self) -> Res<(Vec<E>, Vec<(String, E)>)> {
        let (mut xs, mut ks) = (Vec::new(), Vec::new());
        while !self.eat(")") {
            if let (Tok::Name(n), Tok::Op("=")) = (self.at(0).clone(), self.at(1)) {
                self.pos += 2;
                ks.push((n, self.expr()?));
            } else {
                let line = self.line();
                let mut e = self.star_expr()?;
                if self.is_kw("for") {
                    let cs = self.clauses()?;
                    e = self.mk(line, K::Comp('g', Box::new(e), None, cs));
                }
                xs.push(e);
            }
            if !self.is(")") {
                self.want(",")?;
            }
        }
        Ok((xs, ks))
    }

    fn postfix(&mut self) -> Res<E> {
        let mut e = match self.exception() {
            Some(e) => e,
            None => self.atom()?,
        };
        loop {
            let line = self.line();
            if let K::Name(n) = &e.k {
                let n = n.clone();
                if let Some(d) = self.date_call(line, &n)? {
                    e = d;
                    continue;
                }
            }
            if self.is("(") {
                if let K::If(_, a, b) = &e.k {
                    if let (K::Name(a), K::Name(b)) = (&a.k, &b.k) {
                        let (a, b) = (a.clone(), b.clone());
                        let K::If(c, ..) = e.k else { unreachable!() };
                        self.pos += 1;
                        e = self.chosen(line, *c, a, b)?;
                        continue;
                    }
                }
                let K::Name(n) = &e.k else {
                    self.pos += 1;
                    let (xs, ks) = self.args()?;
                    e = self.mk(line, K::Meth(Box::new(e), "$call".into(), xs, ks));
                    continue;
                };
                let n = n.clone();
                if let (true, Some((a, b))) = (self.has_named(), self.choice(&n)) {
                    self.pos += 1;
                    let (f, m) = (self.mk(line, K::Name(n)), self.mk(line, K::Name(a.clone())));
                    let c = self.mk(line, K::Cmp(Box::new(f), vec![("is", m)]));
                    e = self.chosen(line, c, a, b)?;
                    continue;
                }
                self.pos += 1;
                let (mut xs, ks) = self.args()?;
                if n == "isinstance" {
                    if let Some(c) = self.instance(line, &mut xs) {
                        e = c;
                        continue;
                    }
                }
                e = if n == "object" && xs.is_empty() && ks.is_empty() {
                    // A value that is only itself.
                    let name = self.mk(line, K::Str(n));
                    self.mk(line, K::Call("$object".into(), vec![name], ks))
                } else {
                    self.mk(line, K::Call(n, xs, ks))
                };
            } else if self.eat("[") {
                e = self.index(e, line)?;
            } else if self.eat(".") {
                let m = self.name()?;
                if let K::Name(module) = &e.k {
                    if is_module(module) {
                        e = self.mk(line, member(module, &m));
                        continue;
                    }
                    // `chain.from_iterable`, `str.lower`, `dict.fromkeys`.
                    if matches!(
                        (module.as_str(), m.as_str()),
                        ("chain", "from_iterable") | ("dict", "fromkeys") | ("str", "maketrans")
                    ) {
                        e = self.mk(line, K::Name(m));
                        continue;
                    }
                }
                e = match self.date_part(line, e, &m)? {
                    Ok(done) => {
                        e = done;
                        continue;
                    }
                    Err(e) => e,
                };
                e = match self.member_of(line, e, &m)? {
                    Ok(done) => {
                        e = done;
                        continue;
                    }
                    Err(e) => e,
                };
                if !self.eat("(") {
                    if m == "__name__"
                        && matches!(&e.k, K::Call(n, xs, _) if n == "type" && xs.len() == 1)
                    {
                        let K::Call(_, xs, _) = e.k else {
                            unreachable!()
                        };
                        e = self.mk(line, K::Call("$tname".into(), xs, vec![]));
                        continue;
                    }
                    if m == "__name__" && matches!(&e.k, K::Name(_) | K::Idx(..)) {
                        e = self.mk(line, K::Call("$typename".into(), vec![e], vec![]));
                        continue;
                    }
                    if matches!(m.as_str(), "lastindex" | "lastgroup") {
                        e = self.mk(line, K::Meth(Box::new(e), m, vec![], vec![]));
                        continue;
                    }
                    // A method that is not called here: a function of its missing argument.
                    let x = self.mk(line, K::Name("$x".into()));
                    let ty = matches!(&e.k, K::Name(n) if matches!(n.as_str(), "str" | "list" | "dict" | "set" | "tuple"));
                    let c = if ty {
                        K::Meth(Box::new(x), m, vec![], vec![])
                    } else {
                        K::Meth(Box::new(e), m, vec![x], vec![])
                    };
                    let b = self.mk(line, c);
                    e = self.mk(line, K::Lambda(vec!["$x".into()], Box::new(b)));
                    continue;
                }
                let (xs, ks) = self.args()?;
                e = self.mk(line, K::Meth(Box::new(e), m, xs, ks));
            } else if self.eat("??") {
                let b = self.unary()?;
                e = self.mk(line, K::Catch(Box::new(e), Box::new(b)));
            } else {
                return Ok(e);
            }
        }
    }

    /// Built-in types beside a comparison are types, not functions.
    fn types(&mut self, e: &mut E) {
        let name = |e: &E| match &e.k {
            K::Name(n) if TYPES.contains(&n.as_str()) => Some(n.clone()),
            K::Call(n, xs, _) if n == "type" && matches!(xs[..], [E { k: K::None, .. }]) => {
                Some("NoneType".to_owned())
            }
            _ => None,
        };
        if let Some(n) = name(e) {
            let t = self.mk(e.line, K::Str(n));
            e.k = K::Call("$type".into(), vec![t], vec![]);
        } else if let K::Tup(xs) | K::List(xs) | K::Set(xs) = &mut e.k {
            if xs.iter().all(|x| name(x).is_some()) {
                xs.iter_mut().for_each(|x| self.types(x));
            }
        }
    }
    /// `(min if up else max)(xs, key=f)`: the call goes into both arms, so its arguments are read
    /// twice and evaluated once.
    fn chosen(&mut self, line: u32, c: E, a: String, b: String) -> Res<E> {
        let at = self.pos;
        let (xs, ks) = self.args()?;
        let a = self.mk(line, K::Call(a, xs, ks));
        self.pos = at;
        let (xs, ks) = self.args()?;
        let b = self.mk(line, K::Call(b, xs, ks));
        Ok(self.mk(line, K::If(Box::new(c), Box::new(a), Box::new(b))))
    }
    /// The two functions of `f = min if up else max`, if nothing else is ever assigned to `f`.
    fn choice(&self, f: &str) -> Option<(String, String)> {
        let name = |i: usize| match self.toks.get(i) {
            Some((Tok::Name(n), _)) => Some(n.as_str()),
            _ => None,
        };
        let op = |i: usize, o: &str| matches!(self.toks.get(i), Some((Tok::Op(p), _)) if *p == o);
        let mut found = None;
        for i in 0..self.toks.len() {
            if name(i) != Some(f) || i > 0 && op(i - 1, ".") {
                continue;
            }
            let read = op(i + 1, "(") || matches!(name(i + 1), Some("is" | "if" | "else"));
            if !op(i + 1, "=") {
                if !read {
                    return None;
                }
                continue;
            }
            let end = (i..self.toks.len()).find(|k| matches!(self.toks[*k].0, Tok::Newline))?;
            let other = (i..end).rfind(|k| name(*k) == Some("else"))?;
            if found.is_some() || name(i + 3) != Some("if") || other + 2 != end {
                return None;
            }
            found = Some((name(i + 2)?.to_owned(), name(other + 1)?.to_owned()));
        }
        found
    }
    /// Does the call that starts at the current `(` name an argument?
    fn has_named(&self) -> bool {
        let (mut depth, mut k) = (0, self.pos);
        while let Some((t, _)) = self.toks.get(k) {
            match t {
                Tok::Op("(" | "[" | "{") => depth += 1,
                Tok::Op(")" | "]" | "}") => depth -= 1,
                Tok::Op("=") if depth == 1 => return true,
                _ => {}
            }
            if depth == 0 {
                return false;
            }
            k += 1;
        }
        false
    }
    fn index(&mut self, e: E, line: u32) -> Res<E> {
        let mut parts: Vec<Option<E>> = vec![None];
        let mut slice = false;
        loop {
            if self.eat(":") {
                slice = true;
                parts.push(None);
            } else if self.eat("]") {
                break;
            } else {
                *parts.last_mut().unwrap() = Some(self.tuple_expr()?);
                if !self.is(":") && !self.is("]") {
                    return err(
                        self.line(),
                        format!("expected ']', found {}", show(self.at(0))),
                    );
                }
            }
        }
        if slice {
            parts.resize(3, None);
            return Ok(self.mk(line, K::Slice(Box::new(e), parts)));
        }
        let Some(i) = parts.pop().flatten() else {
            return err(line, "empty index");
        };
        Ok(self.mk(line, K::Idx(Box::new(e), Box::new(i))))
    }

    fn clauses(&mut self) -> Res<Vec<Clause>> {
        let mut cs = Vec::new();
        loop {
            if self.eat_kw("for") {
                let line = self.line();
                let t = self.targets()?;
                let it = if self.eat("<") {
                    let n = self.or()?;
                    self.mk(line, K::Call("range".into(), vec![n], vec![]))
                } else {
                    if !self.eat_kw("in") {
                        return err(line, "expected 'in' after the loop variable");
                    }
                    self.or()?
                };
                cs.push(Clause::For(t, it));
            } else if self.eat_kw("if") {
                cs.push(Clause::If(self.or()?));
            } else {
                return Ok(cs);
            }
        }
    }

    fn atom(&mut self) -> Res<E> {
        let line = self.line();
        let t = self.at(0).clone();
        self.pos += 1;
        let k = match t {
            Tok::Int(n) => K::Int(n),
            Tok::Str(s) => K::Str(s),
            Tok::Bytes(s) => K::Bytes(s),
            Tok::FStr(s) => self.fstring(&s, line)?,
            Tok::Name(n) => match n.as_str() {
                "True" | "true" => K::Bool(true),
                "False" | "false" => K::Bool(false),
                "None" => K::None,
                "await" | "yield" => return err(line, format!("'{n}' is not available here")),
                "if" | "else" | "for" | "in" | "and" | "or" | "return" | "while" | "elif"
                | "is" => return err(line, format!("unexpected '{n}'")),
                _ => K::Name(n),
            },
            Tok::Op("(") => {
                if self.eat(")") {
                    return Ok(self.mk(line, K::Tup(vec![])));
                }
                let mut e = self.tuple_expr()?;
                if self.is_kw("for") {
                    let cs = self.clauses()?;
                    e = self.mk(line, K::Comp('g', Box::new(e), None, cs));
                }
                self.want(")")?;
                return Ok(e);
            }
            Tok::Op("[") => {
                if self.eat("]") {
                    return Ok(self.mk(line, K::List(vec![])));
                }
                let e = self.tuple_expr()?;
                if self.is_kw("for") {
                    let cs = self.clauses()?;
                    self.want("]")?;
                    return Ok(self.mk(line, K::Comp('l', Box::new(e), None, cs)));
                }
                let paren = matches!(self.toks[self.pos - 1].0, Tok::Op(")"));
                self.want("]")?;
                match e.k {
                    // `[a, b]` parses as a tuple; `[(a, b)]` holds one.
                    K::Tup(xs) if !(paren && self.one_paren(line, e.id)) => K::List(xs),
                    _ => K::List(vec![e]),
                }
            }
            Tok::Op("{") => {
                if self.eat("}") {
                    return Ok(self.mk(line, K::Dict(vec![])));
                }
                let a = if self.is("**") {
                    self.merge_item()?
                } else {
                    self.star_expr()?
                };
                if matches!(a.k, K::Star(_))
                    && matches!(self.toks[self.pos - 1].0, _)
                    && self.spread
                {
                    self.spread = false;
                    let none = self.mk(line, K::None);
                    let mut kv = vec![(a, none)];
                    self.pairs(&mut kv)?;
                    return Ok(self.mk(line, K::Dict(kv)));
                }
                if self.eat(":") {
                    let v = self.expr()?;
                    if self.is_kw("for") {
                        let cs = self.clauses()?;
                        self.want("}")?;
                        return Ok(self.mk(line, K::Comp('d', Box::new(a), Some(Box::new(v)), cs)));
                    }
                    let mut kv = vec![(a, v)];
                    self.pairs(&mut kv)?;
                    K::Dict(kv)
                } else if self.is_kw("for") {
                    let cs = self.clauses()?;
                    self.want("}")?;
                    K::Comp('s', Box::new(a), None, cs)
                } else {
                    let mut xs = vec![a];
                    while self.eat(",") && !self.is("}") {
                        xs.push(self.star_expr()?);
                    }
                    self.want("}")?;
                    K::Set(xs)
                }
            }
            t => return err(line, format!("unexpected {}", show(&t))),
        };
        Ok(self.mk(line, k))
    }

    /// `**d` inside a dict literal.
    fn merge_item(&mut self) -> Res<E> {
        let line = self.line();
        self.pos += 1;
        self.spread = true;
        let e = self.or()?;
        Ok(self.mk(line, K::Star(Box::new(e))))
    }
    fn pairs(&mut self, kv: &mut Vec<(E, E)>) -> Res<()> {
        while self.eat(",") && !self.is("}") {
            if self.is("**") {
                let a = self.merge_item()?;
                self.spread = false;
                let none = self.mk(a.line, K::None);
                kv.push((a, none));
                continue;
            }
            let k = self.expr()?;
            self.want(":")?;
            kv.push((k, self.expr()?));
        }
        self.want("}")
    }

    /// Was the tuple that just ended written as one parenthesized group right after `[`?
    fn one_paren(&self, _line: u32, _id: usize) -> bool {
        // Walk back from the `]` just consumed to its `[`; the group is single when the
        // bracket opened by the token after `[` closes right before `]`.
        let close = self.pos - 1;
        let mut depth = 0i32;
        let mut i = close;
        loop {
            match self.toks[i].0 {
                Tok::Op(")" | "]" | "}") => depth += 1,
                Tok::Op("(" | "[" | "{") => depth -= 1,
                _ => {}
            }
            if depth == 0 {
                break;
            }
            i -= 1;
        }
        if !matches!(self.toks[i + 1].0, Tok::Op("(")) {
            return false;
        }
        let mut d = 0i32;
        for j in i + 1..close {
            match self.toks[j].0 {
                Tok::Op("(" | "[" | "{") => d += 1,
                Tok::Op(")" | "]" | "}") => d -= 1,
                _ => {}
            }
            if d == 0 {
                return j == close - 1;
            }
        }
        false
    }

    fn fstring(&mut self, s: &str, line: u32) -> Res<K> {
        let cs: Vec<char> = s.chars().collect();
        let (mut parts, mut text, mut i) = (Vec::new(), String::new(), 0);
        while i < cs.len() {
            let c = cs[i];
            if (c == '{' || c == '}') && cs.get(i + 1) == Some(&c) {
                text.push(c);
                i += 2;
                continue;
            }
            if c != '{' {
                text.push(c);
                i += 1;
                continue;
            }
            let (mut j, mut depth, mut quote, mut colon) = (i + 1, 0, None, None);
            while j < cs.len() {
                match (quote, cs[j]) {
                    (Some(q), x) if x == q => quote = None,
                    (Some(_), _) => {}
                    (None, x @ ('"' | '\'')) => quote = Some(x),
                    (None, '(' | '[' | '{') => depth += 1,
                    (None, '}') if depth == 0 => break,
                    (None, ')' | ']' | '}') => depth -= 1,
                    (None, ':') if depth == 0 && colon.is_none() => colon = Some(j),
                    _ => {}
                }
                j += 1;
            }
            if j == cs.len() {
                return err(line, "unclosed '{' in f-string");
            }
            let mut code: String = cs[i + 1..colon.unwrap_or(j)].iter().collect();
            // `{x=}` shows the expression too.
            let shown = code
                .trim_end()
                .strip_suffix('=')
                .filter(|c| !c.ends_with(['=', '!', '<', '>']))
                .map(str::to_owned);
            if let Some(c) = &shown {
                text.push_str(&code);
                code.clone_from(c);
            }
            let repr = code.ends_with("!r")
                || (shown.is_some() && colon.is_none() && !code.ends_with("!s"));
            if code.ends_with("!r") || code.ends_with("!s") {
                code.truncate(code.len() - 2);
            }
            let spec: String = colon.map_or(String::new(), |k| cs[k + 1..j].iter().collect());
            let mut p = Parser::new(code.trim(), line)?;
            p.ids = self.ids;
            p.caught = std::mem::take(&mut self.caught);
            p.rich = self.rich;
            p.objects = self.objects.clone();
            p.dates = self.dates.clone();
            p.kinds_vary = self.kinds_vary;
            let e = p.tuple_expr()?;
            if !matches!(p.at(0), Tok::Newline) {
                return err(line, format!("unexpected {} in f-string", show(p.at(0))));
            }
            self.ids = p.ids;
            self.caught = p.caught;
            let e = if repr {
                self.mk(line, K::Call("repr".into(), vec![e], vec![]))
            } else {
                e
            };
            // `{x:{w}}`: the width is an expression of its own.
            let (e, spec) = match (spec.find('{'), spec.rfind('}')) {
                (Some(a), Some(b)) if a < b => {
                    let mut p = Parser::new(spec[a + 1..b].trim(), line)?;
                    p.ids = self.ids;
                    let w = p.tuple_expr()?;
                    self.ids = p.ids;
                    (
                        self.mk(line, K::Call("$width".into(), vec![e, w], vec![])),
                        format!("{}{{}}{}", &spec[..a], &spec[b + 1..]),
                    )
                }
                _ => (e, spec),
            };
            parts.push((std::mem::take(&mut text), Some((e, spec))));
            i = j + 1;
        }
        parts.push((text, None));
        Ok(K::FStr(parts))
    }
}

/// Takes `import a as b` and `from a import b as c` back to the names that the modules use.
fn renamed(toks: Vec<(Tok, u32)>) -> Vec<(Tok, u32)> {
    let name = |i: usize| {
        if let Some((Tok::Name(n), _)) = toks.get(i) {
            n.as_str()
        } else {
            ""
        }
    };
    let ends = |i: usize| {
        matches!(
            toks.get(i),
            None | Some((Tok::Newline | Tok::End | Tok::Op(";"), _))
        )
    };
    let (mut short, mut whole) = (
        std::collections::BTreeMap::new(),
        std::collections::BTreeMap::new(),
    );
    let mut skip = std::collections::BTreeSet::new();
    let (mut i, mut import) = (0, false);
    while i < toks.len() {
        let starts = i == 0
            || ends(i - 1)
            || matches!(toks[i - 1].0, Tok::Indent | Tok::Dedent)
            || matches!(toks[i - 1].0, Tok::Op(":"));
        import |= starts
            && matches!(name(i), "import" | "from")
            && !matches!(toks.get(i + 1), Some((Tok::Op(_), _)));
        if !(import && starts) {
            i += 1;
            continue;
        }
        let from = (name(i) == "from").then(|| name(i + 1).to_owned());
        while !ends(i) {
            if name(i + 1) == "as" && matches!(toks[i].0, Tok::Name(_)) {
                skip.extend([i + 1, i + 2]);
            }
            let new = if name(i + 1) == "as" {
                name(i + 2)
            } else {
                name(i)
            };
            match &from {
                None if name(i + 1) == "as" => {
                    drop(whole.insert(new.to_owned(), name(i).to_owned()))
                }
                Some(m)
                    if name(i) != "import"
                        && name(i) != "from"
                        && name(i) != m
                        && name(i - 1) != "as" =>
                {
                    if matches!(m.as_str(), "html" | "textwrap" | "csv" | "re")
                        || m == "operator" && name(i) != "itemgetter"
                    {
                        short.insert(new.to_owned(), (Some(m.clone()), name(i).to_owned()));
                    } else if new != name(i) {
                        short.insert(new.to_owned(), (None, name(i).to_owned()));
                    }
                }
                _ => {}
            }
            skip.insert(i + usize::MAX / 2);
            i += 1;
        }
        import = false;
    }
    let mut out = Vec::with_capacity(toks.len());
    for (i, (t, line)) in toks.iter().enumerate() {
        if skip.contains(&i) {
            continue;
        }
        let member = i > 0 && matches!(toks[i - 1].0, Tok::Op("."));
        let inside = skip.contains(&(i + usize::MAX / 2));
        if let (Tok::Name(n), false, false) = (t, member, inside) {
            if let (Some(m), Some((Tok::Op("."), _))) = (whole.get(n), toks.get(i + 1)) {
                out.push((Tok::Name(m.clone()), *line));
                continue;
            }
            if let Some((m, n)) = short.get(n) {
                if let Some(m) = m {
                    out.extend([(Tok::Name(m.clone()), *line), (Tok::Op("."), *line)]);
                }
                out.push((Tok::Name(n.clone()), *line));
                continue;
            }
        }
        out.push((t.clone(), *line));
    }
    out
}

fn is_module(m: &str) -> bool {
    matches!(
        m,
        "html"
            | "textwrap"
            | "heapq"
            | "collections"
            | "functools"
            | "itertools"
            | "string"
            | "math"
            | "bisect"
            | "re"
            | "csv"
            | "io"
            | "copy"
            | "sys"
            | "operator"
    )
}
/// `module.name` as a plain name, constant or function of its arguments.
fn member(module: &str, m: &str) -> K {
    let lower = "abcdefghijklmnopqrstuvwxyz";
    let text = |s: String| K::Str(s);
    match (module, m) {
        ("operator", "itemgetter") => K::Name("itemgetter".into()),
        ("re" | "csv" | "operator" | "html" | "textwrap", _) => K::Name(format!("{module}.{m}")),
        ("math", "inf") => K::Int(INFINITY),
        ("sys", "maxsize") => K::Int(i64::MAX),
        ("string", "ascii_lowercase") => text(lower.into()),
        ("string", "ascii_uppercase") => text(lower.to_uppercase()),
        ("string", "ascii_letters") => text(format!("{lower}{}", lower.to_uppercase())),
        ("string", "digits") => text("0123456789".into()),
        ("string", "hexdigits") => text("0123456789abcdefABCDEF".into()),
        ("string", "punctuation") => text("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~".into()),
        ("string", "whitespace") => text(" \t\n\r\u{b}\u{c}".into()),
        _ => K::Name(m.into()),
    }
}
/// Stands in for `float('inf')`: larger than any count or sum in practice, with room to add.
pub const INFINITY: i64 = 1 << 62;

/// A dict from keys to functions is a choice between calls.
fn is_table(e: &E, funs: &[Fun]) -> bool {
    let fun = |n: &str| {
        n.starts_with("operator.")
            || matches!(
                n,
                "len"
                    | "str"
                    | "int"
                    | "abs"
                    | "min"
                    | "max"
                    | "sum"
                    | "sorted"
                    | "repr"
                    | "ord"
                    | "chr"
                    | "bool"
            )
            || funs.iter().any(|f| f.name == n && !f.constant && !f.test)
    };
    matches!(&e.k, K::Dict(kv) if !kv.is_empty() && kv.iter().all(|(_, v)| matches!(&v.k, K::Lambda(..)) || matches!(&v.k, K::Name(n) if fun(n))))
}

fn op_static(op: &str) -> &'static str {
    if op == "-" {
        "-"
    } else {
        "~"
    }
}

fn show(t: &Tok) -> String {
    match t {
        Tok::Int(n) => format!("'{n}'"),
        Tok::Str(_) | Tok::FStr(_) | Tok::Bytes(_) => "a string".into(),
        Tok::Name(n) => format!("'{n}'"),
        Tok::Op(o) => format!("'{o}'"),
        Tok::Newline => "end of line".into(),
        Tok::Indent => "indentation".into(),
        Tok::Dedent => "end of block".into(),
        Tok::End => "end of file".into(),
    }
}
