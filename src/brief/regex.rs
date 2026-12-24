//! Constant regular expressions, compiled to a small program that `_rx` in the library runs.
//!
//! Instructions are `(op, a, b)`: 0 class, 1 class that also takes non-ASCII, 2 split, 3 jump, 4 save,
//! 5 accept, 6 line start, 7 line end, 8 word edge, 9 no word edge, 10 back reference, 11 byte,
//! 12 mark, 13 moved since mark, 14 text start, 15 text end, 16 look ahead, 17 last line end,
//! 18 set a slot, 19 look at the character before, 20 and 21 letters beyond ASCII and the rest there,
//! 22 a range beyond ASCII. The last three only run in `lib_wide.brief`.

use super::{err, Res};

type Op = (i64, i64, i64);

pub struct Program {
    pub ops: Vec<Op>,
    /// Slots for positions: two per group, then loop marks.
    pub slots: i64,
    pub groups: usize,
    pub names: Vec<(String, usize)>,
}

#[derive(Clone)]
enum N {
    Set(u128, bool),
    /// One character beyond ASCII, from a range.
    Range(char, char),
    /// Characters beyond ASCII that belong to `\\w`, or do not.
    Letters(bool),
    Seq(Vec<N>),
    Alt(Vec<N>),
    Repeat(Box<N>, u32, Option<u32>, bool),
    Group(usize, Box<N>),
    Back(usize),
    At(i64),
    /// One character before.
    Behind(Box<N>, bool),
    Look(Box<N>, bool),
}

struct P<'a> {
    cs: Vec<char>,
    i: usize,
    groups: usize,
    names: Vec<(String, usize)>,
    fold: bool,
    all: bool,
    multi: bool,
    verbose: bool,
    line: u32,
    src: &'a str,
}

fn bits(f: impl Fn(char) -> bool) -> u128 {
    (0..128u8)
        .filter(|c| f(*c as char))
        .fold(0, |a, c| a | 1u128 << c)
}

impl P<'_> {
    fn bad<T>(&self, why: &str) -> Res<T> {
        err(self.line, format!("regex '{}': {why}", self.src))
    }
    fn at(&self) -> Option<char> {
        self.cs.get(self.i).copied()
    }
    fn eat(&mut self, c: char) -> bool {
        let y = self.at() == Some(c);
        self.i += usize::from(y);
        y
    }
    fn alt(&mut self) -> Res<N> {
        let mut ways = vec![self.seq()?];
        while self.eat('|') {
            ways.push(self.seq()?);
        }
        Ok(if ways.len() == 1 {
            ways.pop().unwrap()
        } else {
            N::Alt(ways)
        })
    }
    fn seq(&mut self) -> Res<N> {
        let mut out = Vec::new();
        while let Some(c) = self.at() {
            if c == '|' || c == ')' {
                break;
            }
            if self.verbose && (c.is_whitespace() || c == '#') {
                self.i += 1;
                if c == '#' {
                    while self.at().is_some_and(|c| c != '\n') {
                        self.i += 1;
                    }
                }
                continue;
            }
            let a = self.atom()?;
            out.push(self.repeat(a)?);
        }
        Ok(N::Seq(out))
    }
    fn number(&mut self) -> Option<u32> {
        let from = self.i;
        while self.at().is_some_and(|c| c.is_ascii_digit()) {
            self.i += 1;
        }
        self.cs[from..self.i]
            .iter()
            .collect::<String>()
            .parse()
            .ok()
    }
    fn repeat(&mut self, mut a: N) -> Res<N> {
        loop {
            let from = self.i;
            let (lo, hi) = if self.eat('*') {
                (0, None)
            } else if self.eat('+') {
                (1, None)
            } else if self.eat('?') {
                (0, Some(1))
            } else if self.eat('{') {
                let lo = self.number();
                let hi = if self.eat(',') { self.number() } else { lo };
                let open = self.cs[from..self.i].contains(&',') && hi.is_none();
                if !self.eat('}') || (lo.is_none() && hi.is_none()) {
                    self.i = from;
                    return Ok(a);
                }
                (lo.unwrap_or(0), if open { None } else { hi })
            } else {
                return Ok(a);
            };
            if lo > 200 || hi.is_some_and(|h| h > 200) {
                return self.bad("a repeat count above 200");
            }
            let lazy = self.eat('?');
            self.eat('+');
            a = N::Repeat(Box::new(a), lo, hi, lazy);
        }
    }
    fn set(&self, mut m: u128, other: bool) -> N {
        if self.fold {
            for c in b'a'..=b'z' {
                let up = c.to_ascii_uppercase();
                if m >> c & 1 == 1 || m >> up & 1 == 1 {
                    m |= 1u128 << c | 1u128 << up;
                }
            }
        }
        N::Set(m, other)
    }
    fn literal(&self, c: char) -> N {
        if c.is_ascii() {
            return self.set(1u128 << (c as u8), false);
        }
        let mut ways: Vec<char> = vec![c];
        if self.fold {
            ways.extend(c.to_lowercase().chain(c.to_uppercase()));
            ways.sort_unstable();
            ways.dedup();
        }
        N::Alt(ways.into_iter().map(|c| N::Range(c, c)).collect())
    }
    /// `\d` and friends: the ASCII members, and whether other characters belong too.
    fn class(c: char) -> Option<(u128, bool)> {
        let m = match c.to_ascii_lowercase() {
            'd' => bits(|c| c.is_ascii_digit()),
            'w' => bits(|c| c.is_ascii_alphanumeric() || c == '_'),
            's' => bits(|c| c.is_ascii_whitespace() || c == '\u{b}'),
            _ => return None,
        };
        Some(if c.is_ascii_uppercase() {
            (!m, c != 'W')
        } else {
            (m, c == 'w')
        })
    }
    fn escape(c: char) -> char {
        match c {
            'n' => '\n',
            't' => '\t',
            'r' => '\r',
            'f' => '\u{c}',
            'v' => '\u{b}',
            '0' => '\0',
            c => c,
        }
    }
    fn hex(&mut self) -> Option<char> {
        let h: String = self.cs.get(self.i..self.i + 2)?.iter().collect();
        self.i += 2;
        u8::from_str_radix(&h, 16).ok().map(char::from)
    }
    fn atom(&mut self) -> Res<N> {
        let c = self.at().unwrap();
        self.i += 1;
        Ok(match c {
            '.' => N::Set(if self.all { !0 } else { !(1u128 << b'\n') }, true),
            '^' => N::At(if self.multi { 6 } else { 14 }),
            '$' => N::At(if self.multi { 7 } else { 17 }),
            '[' => self.brackets()?,
            '(' => self.group()?,
            '*' | '+' | '?' => return self.bad("nothing to repeat"),
            '\\' => {
                let Some(c) = self.at() else {
                    return self.bad("it ends in a backslash");
                };
                self.i += 1;
                if let Some((m, other)) = Self::class(c) {
                    return Ok(match c {
                        'w' | 'W' => N::Alt(vec![N::Set(m, false), N::Letters(c == 'w')]),
                        _ => N::Set(m, other),
                    });
                }
                match c {
                    'b' => N::At(8),
                    'B' => N::At(9),
                    'A' => N::At(14),
                    'Z' => N::At(15),
                    '1'..='9' => N::Back(c as usize - '0' as usize),
                    'x' => match self.hex() {
                        Some(c) => self.literal(c),
                        None => return self.bad("a bad \\x escape"),
                    },
                    c if c.is_ascii_alphabetic() && !"ntrfv".contains(c) => {
                        return self.bad(&format!("unknown escape \\{c}"))
                    }
                    c => self.literal(Self::escape(c)),
                }
            }
            c => self.literal(c),
        })
    }
    fn brackets(&mut self) -> Res<N> {
        let not = self.eat('^');
        let (mut m, mut other, mut first) = (0u128, false, true);
        let mut wide = Vec::new();
        loop {
            let Some(c) = self.at() else {
                return self.bad("an unclosed '['");
            };
            self.i += 1;
            if c == ']' && !first {
                break;
            }
            first = false;
            let lo = if c == '\\' {
                let Some(c) = self.at() else {
                    return self.bad("an unclosed '['");
                };
                self.i += 1;
                if let Some((n, o)) = Self::class(c) {
                    m |= n;
                    match c {
                        'w' | 'W' => wide.push(N::Letters(c == 'w')),
                        _ => other |= o,
                    }
                    continue;
                }
                match c {
                    'x' => self.hex().unwrap_or('x'),
                    'b' => '\u{8}',
                    c => Self::escape(c),
                }
            } else {
                c
            };
            let mut hi = lo;
            if self.at() == Some('-') && self.cs.get(self.i + 1).is_some_and(|c| *c != ']') {
                self.i += 1;
                hi = self.at().unwrap();
                self.i += 1;
                if hi == '\\' {
                    hi = self.at().map_or('\\', Self::escape);
                    self.i += 1;
                    if hi == 'x' {
                        hi = self.hex().unwrap_or('x');
                    }
                }
            }
            if lo > hi {
                return self.bad("a range that runs backwards");
            }
            m |= bits(|c| c >= lo && c <= hi);
            if hi == char::MAX || hi == '\u{ffff}' && lo.is_ascii() {
                other = true;
            } else if !hi.is_ascii() {
                let lo = lo.max('\u{80}');
                if self.fold && (lo..=hi).any(char::is_alphabetic) {
                    if lo != hi {
                        return self.bad("a range beyond ASCII that ignores case");
                    }
                    wide.push(self.literal(lo));
                } else {
                    wide.push(N::Range(lo, hi));
                }
            }
        }
        let N::Set(m, _) = self.set(m, other) else {
            unreachable!()
        };
        if wide.is_empty() || other {
            return Ok(if not {
                N::Set(!m, !other)
            } else {
                N::Set(m, other)
            });
        }
        wide.insert(0, N::Set(m, false));
        let any = N::Alt(wide);
        Ok(if not {
            N::Seq(vec![N::Look(Box::new(any), true), N::Set(!0, true)])
        } else {
            any
        })
    }
    fn group(&mut self) -> Res<N> {
        let mut index = None;
        let (mut look, mut behind) = (None, false);
        if self.eat('?') {
            let Some(c) = self.at() else {
                return self.bad("an unclosed '('");
            };
            self.i += 1;
            match c {
                ':' => {}
                '=' | '!' => look = Some(c == '!'),
                '<' if matches!(self.at(), Some('=' | '!')) => {
                    look = Some(self.at() == Some('!'));
                    behind = true;
                    self.i += 1;
                }
                'P' if self.eat('<') => {
                    let mut n = String::new();
                    while let Some(c) = self.at() {
                        self.i += 1;
                        if c == '>' {
                            break;
                        }
                        n.push(c);
                    }
                    self.groups += 1;
                    self.names.push((n, self.groups));
                    index = Some(self.groups);
                }
                c if "imsxau".contains(c) => {
                    self.i -= 1;
                    while let Some(c) = self.at() {
                        self.i += 1;
                        match c {
                            ')' => return Ok(N::Seq(vec![])),
                            'i' => self.fold = true,
                            's' => self.all = true,
                            'm' => self.multi = true,
                            'x' => self.verbose = true,
                            'a' | 'u' => {}
                            _ => return self.bad("this kind of group"),
                        }
                    }
                }
                _ => return self.bad("this kind of group"),
            }
        } else {
            self.groups += 1;
            index = Some(self.groups);
        }
        let n = Box::new(self.alt()?);
        if !self.eat(')') {
            return self.bad("an unclosed '('");
        }
        Ok(match (index, look) {
            (Some(i), _) => N::Group(i, n),
            (_, Some(not)) if behind => match width(&n) {
                Some(1) => N::Behind(n, not),
                _ => return self.bad("a look behind of more than one character"),
            },
            (_, Some(not)) => N::Look(n, not),
            _ => *n,
        })
    }
}

struct C {
    ops: Vec<Op>,
    slots: i64,
}

/// Characters that a pattern always takes.
fn width(n: &N) -> Option<usize> {
    match n {
        N::Set(..) | N::Range(..) | N::Letters(_) => Some(1),
        N::Look(..) | N::At(_) => Some(0),
        N::Seq(xs) => xs.iter().map(width).sum(),
        N::Alt(xs) => xs
            .iter()
            .map(width)
            .reduce(|a, b| if a == b { a } else { None })
            .flatten(),
        N::Group(_, n) => width(n),
        _ => None,
    }
}

fn empty(n: &N) -> bool {
    match n {
        N::Set(..) | N::Range(..) | N::Letters(_) => false,
        N::Seq(xs) => xs.iter().all(empty),
        N::Alt(xs) => xs.iter().any(empty),
        N::Repeat(n, lo, ..) => *lo == 0 || empty(n),
        N::Group(_, n) => empty(n),
        N::Back(_) | N::At(_) | N::Look(..) | N::Behind(..) => true,
    }
}

impl C {
    fn put(&mut self, o: Op) -> usize {
        self.ops.push(o);
        self.ops.len() - 1
    }
    fn here(&self) -> i64 {
        self.ops.len() as i64
    }
    fn go(&mut self, n: &N) {
        match n {
            N::Set(m, other) => {
                self.put((
                    i64::from(*other),
                    *m as u64 as i64,
                    (*m >> 64) as u64 as i64,
                ));
            }
            N::Range(a, b) => {
                self.put((22, i64::from(u32::from(*a)), i64::from(u32::from(*b))));
            }
            N::Letters(yes) => {
                self.put((if *yes { 20 } else { 21 }, 0, 0));
            }
            N::Seq(xs) => xs.iter().for_each(|x| self.go(x)),
            N::Alt(xs) => {
                let mut ends = Vec::new();
                for (i, x) in xs.iter().enumerate() {
                    if i + 1 == xs.len() {
                        self.go(x);
                        break;
                    }
                    let s = self.put((2, 0, 0));
                    self.ops[s].1 = self.here();
                    self.go(x);
                    ends.push(self.put((3, 0, 0)));
                    self.ops[s].2 = self.here();
                }
                let h = self.here();
                ends.into_iter().for_each(|e| self.ops[e].1 = h);
            }
            N::Repeat(n, lo, hi, lazy) => {
                for _ in 0..*lo {
                    self.go(n);
                }
                let turn = |s: &mut Self, at: usize, body: i64, out: i64| {
                    s.ops[at].1 = if *lazy { out } else { body };
                    s.ops[at].2 = if *lazy { body } else { out };
                };
                match hi {
                    None => {
                        let s = self.put((2, 0, 0));
                        let body = self.here();
                        let mark = empty(n).then(|| {
                            self.slots += 1;
                            self.put((12, self.slots - 1, 0));
                            self.slots - 1
                        });
                        self.go(n);
                        if let Some(m) = mark {
                            self.put((13, m, 0));
                        }
                        self.put((3, s as i64, 0));
                        let out = self.here();
                        turn(self, s, body, out);
                    }
                    Some(hi) => {
                        let mut splits = Vec::new();
                        for _ in *lo..*hi {
                            let s = self.put((2, 0, 0));
                            splits.push((s, self.here()));
                            self.go(n);
                        }
                        let out = self.here();
                        for (s, body) in splits {
                            turn(self, s, body, out);
                        }
                    }
                }
            }
            N::Group(i, n) => {
                self.put((4, 2 * *i as i64, 0));
                self.go(n);
                self.put((4, 2 * *i as i64 + 1, 0));
            }
            N::Back(i) => {
                self.put((10, 2 * *i as i64, 0));
            }
            N::At(k) => {
                self.put((*k, 0, 0));
            }
            N::Behind(n, not) => {
                let l = self.put((19, 0, i64::from(*not)));
                self.go(n);
                self.put((5, 0, 0));
                self.ops[l].1 = self.here();
            }
            N::Look(n, not) => {
                let l = self.put((16, 0, i64::from(*not)));
                self.go(n);
                self.put((5, 0, 0));
                self.ops[l].1 = self.here();
            }
        }
    }
}

/// `flags` holds the letters of re.I, re.S, re.M and re.X. A full match must reach the text's end.
pub fn compile(src: &str, flags: &str, full: bool, line: u32) -> Res<Program> {
    let mut p = P {
        cs: src.chars().collect(),
        i: 0,
        groups: 0,
        names: Vec::new(),
        fold: flags.contains('I'),
        all: flags.contains('S'),
        multi: flags.contains('M'),
        verbose: flags.contains('X'),
        line,
        src,
    };
    let n = p.alt()?;
    if p.i < p.cs.len() {
        return p.bad("an unmatched ')'");
    }
    let mut c = C {
        ops: Vec::new(),
        slots: 2 * p.groups as i64 + 2,
    };
    let count = c.put((18, 0, p.groups as i64 + 1));
    c.put((4, 0, 0));
    c.go(&n);
    if full {
        c.put((15, 0, 0));
    }
    c.put((4, 1, 0));
    c.put((5, 0, 0));
    // The last slot holds the number of groups plus one.
    c.ops[count].1 = c.slots;
    Ok(Program {
        ops: c.ops,
        slots: c.slots + 1,
        groups: p.groups,
        names: p.names,
    })
}
