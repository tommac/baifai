//! Functions of the brief library on text and on large integers that the VM runs natively.
//!
//! Each does what the function in `lib.brief`, `lib_wide.brief` or `dynamic.brief` does, step for
//! step where the form of the result depends on it. Anything unusual is left to that function.

use crate::ir::NodeId;
use crate::vm::{PersistentList, RuntimeValue as V};
use std::cmp::Ordering;
use std::rc::{Rc, Weak};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Exact {
    /// `_wlen(s)`: characters of a text.
    Len,
    /// `_wat(y, i, k)`: the byte `k` characters after byte `i`, or -1.
    At,
    /// `_wcut(s, a, b)`: whether there are characters `a` to `b`, and they.
    Cut,
    /// `_itoa(n)` and `_atoi(s)`.
    Text,
    Number,
    /// Large integers as lists of nine decimal digits each, the lowest first.
    Parts,
    Make,
    Compare,
    Plus,
    Minus,
    Times,
    Divide,
}

/// The hashes of these functions, which are their names in a module: in a program that may hold
/// characters beyond ASCII, and in one that does not and counts bytes.
pub(crate) const EXACT: [(Exact, &str, [&str; 2]); 12] = [
    (
        Exact::Len,
        "__brief.wlen.s",
        [
            "51cd77a3ab0014e9b708dca02615741f3df167decdc69eaab43affeb4875aec9",
            "",
        ],
    ),
    (
        Exact::At,
        "__brief.wat.y.i.i.i",
        [
            "1446a9e2f04c3045138fed4567d11661f3c3146c256ae39872dc580874108843",
            "",
        ],
    ),
    (
        Exact::Cut,
        "__brief.wcut.s.i.i",
        [
            "657eaa2802bcb5b86a69852562943a2e6c978e2b2c67806742f87290e5c9b6cc",
            "",
        ],
    ),
    (
        Exact::Text,
        "__brief.itoa.i",
        [
            "7909e633ed62c1391908144704338a51af0ba50de57424af9c7d8778c5eb310b",
            "322ed9f4b767bac868e8e361a9b33801386e05bc70769eefa1bf3e2a2128469b",
        ],
    ),
    (
        Exact::Number,
        "__brief.atoi.s",
        [
            "aac49c952b1f27067db071abb07bf6d7b2b6350e3e78c8f06d85a087e22aef0c",
            "a77c133a6a9be518264327b91f3471e1bbbca8014059c46c64bcc10e43cde652",
        ],
    ),
    (
        Exact::Parts,
        "__brief.bparts",
        [
            "60d2073c4b030b4a389b37093d7cd1bc17f4a414b6d263dc11d5072830b94d3b",
            "8e2dbe9f1d02dabcaee6e782242d26a899858491be1adeec0e239e326bc1b774",
        ],
    ),
    (
        Exact::Make,
        "__brief.bmake",
        [
            "dc954fd18f7b22ef7e6ec737cdf66ca0adac1ee099902980ffc3c9557b5e4d6a",
            "b094e98b7d09986a19e0a3d09ea585bf4a86af2b64a86414c4a86537e7b1e85d",
        ],
    ),
    (
        Exact::Compare,
        "__brief.bcmp",
        [
            "490617bfa90b7d640bed969b13e799e0050df3e89962942bf90848f5d268c8be",
            "490617bfa90b7d640bed969b13e799e0050df3e89962942bf90848f5d268c8be",
        ],
    ),
    (
        Exact::Plus,
        "__brief.bplus",
        [
            "5613ce6d9a8f5cc71096e7d45a9204a12cbe3e12d8f10e37412ada8e75026993",
            "5613ce6d9a8f5cc71096e7d45a9204a12cbe3e12d8f10e37412ada8e75026993",
        ],
    ),
    (
        Exact::Minus,
        "__brief.bminus",
        [
            "e754ae86b7fca536ca3d90613462b7279ada12e48ab427a69aa2bfef44d5c4e7",
            "e754ae86b7fca536ca3d90613462b7279ada12e48ab427a69aa2bfef44d5c4e7",
        ],
    ),
    (
        Exact::Times,
        "__brief.btimes",
        [
            "263b949e841625efad705948ab504d53fc569f24277e75085b8f3b96d654728b",
            "263b949e841625efad705948ab504d53fc569f24277e75085b8f3b96d654728b",
        ],
    ),
    (
        Exact::Divide,
        "__brief.bdivide",
        [
            "5e437d44c3027bc8658b27e5a731f16d3d05b6b3b2a083a64468b9218211735c",
            "5e437d44c3027bc8658b27e5a731f16d3d05b6b3b2a083a64468b9218211735c",
        ],
    ),
];

const BASE: i64 = 1_000_000_000;

/// Characters between two marks in a text.
const STRIDE: usize = 64;

/// Where the characters of a text are.
pub(crate) struct Text {
    /// While this exists, a change of the text makes a new one: `Rc::make_mut` moves it away.
    text: Weak<String>,
    chars: usize,
    /// The byte of every `STRIDE`th character. None if every character is one byte.
    marks: Vec<usize>,
}

impl Text {
    fn new(s: &Rc<String>) -> Self {
        let chars = s.chars().count();
        let marks = if chars == s.len() {
            Vec::new()
        } else {
            s.char_indices().step_by(STRIDE).map(|c| c.0).collect()
        };
        Self {
            text: Rc::downgrade(s),
            chars,
            marks,
        }
    }
    /// The byte at which character `k` starts, or the end of the text.
    fn byte(&self, s: &str, k: usize) -> usize {
        match self.marks.get(k / STRIDE) {
            None if self.marks.is_empty() => k,
            None => s.len(),
            Some(m) => at(s.as_bytes(), *m, (k % STRIDE) as i64) as usize,
        }
    }
}

/// The texts looked at last, so that a loop over the characters of one need not count them again.
#[derive(Default)]
pub(crate) struct Texts {
    last: Vec<Text>,
    next: usize,
}

impl Texts {
    const KEPT: usize = 4;

    /// What is known about a text, and what it took to find out.
    fn look(&mut self, s: &Rc<String>) -> (&Text, usize) {
        let same = |t: &Text| std::ptr::eq(t.text.as_ptr(), Rc::as_ptr(s));
        if let Some(k) = self.last.iter().position(same) {
            return (&self.last[k], 0);
        }
        let k = if self.last.len() < Self::KEPT {
            self.last.push(Text::new(s));
            self.last.len() - 1
        } else {
            self.next = (self.next + 1) % Self::KEPT;
            self.last[self.next] = Text::new(s);
            self.next
        };
        (&self.last[k], s.len())
    }
}

impl Exact {
    pub(crate) fn find(id: &NodeId) -> Option<Self> {
        let hex = id.to_hex();
        let known = EXACT.iter().find(|e| e.2.contains(&&*hex));
        known.map(|e| e.0)
    }

    /// The result and its price in steps, or nothing where the function has to decide.
    pub(crate) fn run(self, args: &[V], texts: &mut Texts) -> Option<(V, usize)> {
        let (r, work) = match (self, args) {
            (Exact::Len, [V::Str(s)]) => {
                let (t, work) = texts.look(s);
                (V::I64(t.chars as i64), work)
            }
            (Exact::At, [V::Bytes(y), V::I64(i), V::I64(k)]) => {
                let i = usize::try_from(*i).ok()?;
                let j = at(y, i, *k);
                (V::I64(j), (j.max(0) as usize).saturating_sub(i))
            }
            (Exact::Cut, [V::Str(s), V::I64(a), V::I64(b)]) => {
                let (t, work) = texts.look(s);
                if *a < 0 || b < a || *b > t.chars as i64 {
                    let no = vec![V::Bool(false), V::str(String::new())];
                    (V::tuple(no), work)
                } else {
                    let (i, j) = (t.byte(s, *a as usize), t.byte(s, *b as usize));
                    let part = s.get(i..j)?.to_owned();
                    let yes = vec![V::Bool(true), V::str(part)];
                    (V::tuple(yes), work + STRIDE + j - i)
                }
            }
            (Exact::Text, [V::I64(n)]) => (V::str(n.to_string()), 20),
            (Exact::Number, [V::Str(s)]) => (number(s)?, s.len()),
            (Exact::Parts, [V::Tuple(t)]) => {
                let [_, V::I64(i), V::Str(s)] = &t[..] else {
                    return None;
                };
                let r = parts(*i, s)?;
                (list(r), s.len())
            }
            (Exact::Make, [V::I64(g @ (1 | -1)), x @ V::List(..)]) => {
                let x = limbs(x)?;
                (make(*g, &x), 9 * x.len())
            }
            (_, [xs @ V::List(..), ys @ V::List(..)]) => {
                let (x, y) = (limbs(xs)?, limbs(ys)?);
                let long = x.len() + y.len();
                match self {
                    Exact::Compare => (V::I64(compare(&x, &y) as i64), long),
                    Exact::Plus => (list(plus(&x, &y)), long),
                    Exact::Minus => (list(minus(&x, &y)), long),
                    Exact::Times => (list(times(&x, &y)), long + x.len() * y.len()),
                    Exact::Divide => {
                        let (q, r) = divide(&x, &y)?;
                        let work = long + 4 * x.len() * y.len();
                        (V::tuple(vec![list(q), list(r)]), work)
                    }
                    _ => return None,
                }
            }
            _ => return None,
        };
        Some((r, 1 + work / 32))
    }
}

/// The byte `k` characters after byte `i` of `y`, or -1.
fn at(y: &[u8], mut i: usize, mut k: i64) -> i64 {
    while k > 0 && i < y.len() {
        i += 1;
        while i < y.len() && (128..192).contains(&y[i]) {
            i += 1;
        }
        k -= 1;
    }
    if k == 0 {
        i as i64
    } else {
        -1
    }
}

fn number(s: &str) -> Option<V> {
    let no = || Some(V::tuple(vec![V::Bool(false), V::I64(0)]));
    let s = s.as_bytes();
    let space = |c: &u8| *c <= 32;
    let Some(a) = s.iter().position(|c| !space(c)) else {
        return no();
    };
    let b = s.iter().rposition(|c| !space(c))? + 1;
    let (g, digits) = match &s[a..b] {
        [b'-', d @ ..] => (-1, d),
        [b'+', d @ ..] => (1, d),
        d => (1, d),
    };
    if digits.is_empty() {
        return no();
    }
    let mut v = 0i64;
    for c in digits {
        if !c.is_ascii_digit() {
            return no();
        }
        v = v.checked_mul(10)?.checked_add(i64::from(c - b'0') * g)?;
    }
    Some(V::tuple(vec![V::Bool(true), V::I64(v)]))
}

fn list(x: Vec<i64>) -> V {
    let x = x.into_iter().map(V::I64).collect();
    V::List(Rc::new(crate::ir::Type::I64), PersistentList::from_vec(x))
}

fn limbs(v: &V) -> Option<Vec<i64>> {
    let V::List(_, x) = v else { return None };
    x.iter()
        .map(|v| match v {
            V::I64(n @ 0..BASE) => Some(*n),
            _ => None,
        })
        .collect()
}

fn parts(i: i64, s: &str) -> Option<Vec<i64>> {
    let mut r = Vec::new();
    if s.is_empty() {
        let mut i = i.unsigned_abs();
        while i != 0 {
            r.push((i % BASE as u64) as i64);
            i /= BASE as u64;
        }
        return Some(r);
    }
    if !s.bytes().all(|c| c.is_ascii_digit()) {
        return None;
    }
    for d in s.as_bytes().rchunks(9) {
        r.push(d.iter().fold(0, |v, c| 10 * v + i64::from(c - b'0')));
    }
    Some(r)
}

/// Up to 64 bits the number itself, beyond them its sign and digits.
fn make(g: i64, r: &[i64]) -> V {
    let n = r.iter().rposition(|x| *x != 0).map_or(0, |k| k + 1);
    let whole = |i: i64, s: String| V::tuple(vec![V::I64(2), V::I64(i), V::str(s)]);
    if n <= 3 {
        let i = r[..n]
            .iter()
            .rev()
            .fold(0i128, |i, x| i * i128::from(BASE) + i128::from(*x));
        if let Ok(i) = i64::try_from(i * i128::from(g)) {
            return whole(i, String::new());
        }
    }
    let mut s = r[n - 1].to_string();
    for x in r[..n - 1].iter().rev() {
        s += &format!("{x:09}");
    }
    whole(g, s)
}

fn compare(x: &[i64], y: &[i64]) -> Ordering {
    let long = x.len().cmp(&y.len());
    long.then_with(|| x.iter().rev().cmp(y.iter().rev()))
}

fn plus(x: &[i64], y: &[i64]) -> Vec<i64> {
    let mut c = 0;
    let mut r = Vec::with_capacity(x.len().max(y.len()) + 1);
    for k in 0..x.len().max(y.len()) {
        c += x.get(k).unwrap_or(&0) + y.get(k).unwrap_or(&0);
        r.push(c % BASE);
        c /= BASE;
    }
    if c > 0 {
        r.push(c);
    }
    r
}

fn strip(mut r: Vec<i64>) -> Vec<i64> {
    while r.last() == Some(&0) {
        r.pop();
    }
    r
}

fn minus(x: &[i64], y: &[i64]) -> Vec<i64> {
    let mut c = 0;
    let mut r = Vec::with_capacity(x.len());
    for (k, x) in x.iter().enumerate() {
        c += x - y.get(k).unwrap_or(&0);
        r.push(c.rem_euclid(BASE));
        c = c.div_euclid(BASE);
    }
    strip(r)
}

fn times(x: &[i64], y: &[i64]) -> Vec<i64> {
    let mut r = vec![0; x.len() + y.len()];
    for (i, u) in x.iter().enumerate() {
        let mut c = 0;
        for (j, v) in y.iter().enumerate() {
            c += r[i + j] + u * v;
            r[i + j] = c % BASE;
            c /= BASE;
        }
        r[i + y.len()] = c;
    }
    strip(r)
}

fn divide(x: &[i64], y: &[i64]) -> Option<(Vec<i64>, Vec<i64>)> {
    let top = *y.last().filter(|t| **t != 0)?;
    if let [y] = y {
        let mut q = vec![0; x.len()];
        let mut c = 0;
        for k in (0..x.len()).rev() {
            c = c * BASE + x[k];
            q[k] = c / y;
            c %= y;
        }
        return Some((q, if c > 0 { vec![c] } else { Vec::new() }));
    }
    // Scaled so that the first digit of `y` is large, a guess is at most two too high.
    let f = BASE / (top + 1);
    let (x, y) = (times(x, &[f]), times(y, &[f]));
    let (top, n) = (*y.last()?, y.len());
    let mut q = vec![0; x.len()];
    let mut r: Vec<i64> = Vec::new();
    for k in (0..x.len()).rev() {
        if !r.is_empty() || x[k] > 0 {
            r.insert(0, x[k]);
        }
        let mut g = 0;
        if r.len() >= n {
            let last = r[r.len() - 1];
            g = if r.len() == n {
                last / top
            } else {
                (BASE - 1).min((last * BASE + r[r.len() - 2]) / top)
            };
            let mut z = if g > 0 { times(&y, &[g]) } else { Vec::new() };
            while compare(&z, &r).is_gt() {
                g -= 1;
                z = minus(&z, &y);
            }
            r = minus(&r, &z);
        }
        q[k] = g;
    }
    Some((q, if f > 1 { divide(&r, &[f])?.0 } else { r }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::vm::{run_selected_tests, VmConfig};

    const PROGRAM: &str = r#"!brief t dynamic
def text(s):
    r = [len(s), s[2:5], s[-3:], s[::-1], s.find('é'), [ord(c) for c in s]]
    for i in range(-len(s), len(s)): r.append(s[i])
    for i in range(4): r.append(s[i:i + 3])
    return r
def try_int(s):
    try: return int(s)
    except ValueError: return 'no'
def pair(a, b):
    r = [a + b, a - b, a * b, a < b, a == b, str(a), a > b]
    if b: r += [a // b, a % b, divmod(b, 7), a // 999999999]
    return r
def shown():
    print([text(s) for s in ('', 'a', 'abc', 'aébc€d', '😀b\n\u0300xyz', 'é' * 9, 'xyz€' * 50)])
    t = ''; r = []
    for i in range(300):
        t += 'é' if i % 7 == 3 else 'b'
        if i % 5 == 0: r.append(t[-1] + t[i // 2] + t[i - 3:i + 9] + str(len(t)))
    print(r)
    print([try_int(s) for s in ('', ' ', '-', '+', '12', ' -7\n', '+08', '1x', 'x', '1 2', '--1', '9223372036854775807', '-9223372036854775808')])
    xs = [0, 1, -1, 7, 999999999, 1000000000, -1000000001, 2**62, 2**63 - 1, -2**63, 2**63, -2**63 - 1]
    xs += [10**18, 10**27 - 1, -10**27, 9 * 10**18, 999999998999999999000000000, 2**200 + 12345, -3**150, 10**90 // 7]
    for a in xs:
        print([pair(a, b) for b in xs])
    print([try_int('9' * n) for n in (18, 19, 20, 27, 28, 100)], 7**300 % (10**50 + 1))
    return True
test shown_t:shown()
"#;

    #[test]
    fn native_functions_do_what_the_interpreted_ones_do() {
        let ascii = PROGRAM.replace('é', "e").replace('€', "E");
        let ascii = ascii.replace('😀', ":").replace("\\u0300", "~");
        check(PROGRAM, 0);
        check(&ascii, 1);
    }

    fn check(program: &str, variant: usize) {
        let module = crate::brief::compile(program).unwrap();
        for (what, name, ids) in EXACT {
            // The alias of a library function ends with the types of what it takes.
            let known = module.aliases.iter().find(|a| {
                let rest = a.0.strip_prefix(name);
                rest.is_some_and(|r| r.is_empty() || r.starts_with('.'))
            });
            match known {
                Some((_, id)) => assert_eq!(id.to_hex(), ids[variant], "{what:?} is {name}"),
                None => assert_eq!("", ids[variant], "{what:?} is {name}"),
            }
        }
        let run = |interpret_all: bool| {
            let mut config = VmConfig::pure_default().with_io(true);
            config.max_steps = 2_000_000_000;
            config.interpret_all = interpret_all;
            let r = run_selected_tests(&module, &config, None).remove(0);
            assert!(r.diagnostic.is_none(), "{:?}", r.diagnostic);
            (r.output, r.steps)
        };
        let (slow, fast) = (run(true), run(false));
        assert_eq!(slow.0, fast.0);
        assert!(fast.1 * 3 < slow.1, "{} steps, {} before", fast.1, slow.1);
    }
}
