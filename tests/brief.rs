//! The `!brief` surface: Python functions compiled to checked BAIFAI modules.
//! `bench/complex/same.py` compares many more programs with Python itself.

use baifai::binary::{decode_module, encode_module};
use baifai::brief::{compile, session, view};
use baifai::selfhost::self_build;
use baifai::source::module_to_source;

fn show(src: &str, calls: &[&str]) -> Vec<String> {
    let calls: Vec<String> = calls.iter().map(|s| (*s).to_owned()).collect();
    let out = session(&format!("!brief t\n{src}"), &calls, 50_000_000).unwrap();
    out.lines().map(str::to_owned).collect()
}
fn refused(src: &str) -> String {
    compile(&format!("!brief t\n{src}"))
        .unwrap_err()
        .message
        .clone()
}

const STATIC: &str = "from collections import Counter\nimport re\nWORD = r'[a-z]+'\ndef top(s, n=2):\n    c = Counter(re.findall(WORD, s))\n    return [f'{w}:{k:>2}' for w, k in sorted(c.items(), key=lambda p: (-p[1], p[0]))[:n]]\n";
const MIXED: &str =
    "def flat(x):\n    return [y for v in x for y in flat(v)] if isinstance(x, list) else [x]\n";
const VALUES: &str = "def counter():\n    n = 0\n    def inc(k=1):\n        nonlocal n\n        n += k\n        return n\n    return inc\ndef f():\n    a, b = counter(), counter()\n    a(); a(5); b()\n    ops = {'max': max, 'neg': lambda x: -x}\n    return a(), b(), ops['neg'](3), ops['max'](2, 9), max is ops['max']\n";
const WIDE: &str = "def f(s): return len(s), s[1:], s[::-1], s.upper(), ord(s[0])\n";

#[test]
fn programs_print_what_python_prints() {
    assert_eq!(
        show(STATIC, &["top('b a b c a b')", "top('')"]),
        ["['b: 3', 'a: 2']", "[]"]
    );
    assert_eq!(show(MIXED, &["flat([1, [2, ['x']], []])"]), ["[1, 2, 'x']"]);
    assert_eq!(show(VALUES, &["f()"]), ["(7, 2, -3, 9, True)"]);
    assert_eq!(
        show(WIDE, &["f('é日x')"]),
        ["(3, '日x', 'x日é', 'É日X', 233)"]
    );
}

#[test]
fn objects_and_iterators_keep_their_state() {
    const SRC: &str = "class E(Exception):\n    def __init__(self, at, why):\n        super().__init__(why)\n        self.at = at\nclass P:\n    N = 2\n    def __init__(self, s): self.s = iter(s); self.k = 0\n    def next(self):\n        self.k += self.N\n        c = next(self.s, None)\n        if c is None: raise E(self.k, 'end')\n        return c\nclass Q(P):\n    N = 5\n    def next(self): return super().next() * 2\ndef f(s, n):\n    p, q = P(s), Q(s)\n    try: return [(p.next(), q.next()) for _ in range(n)], p.k, isinstance(q, P), 1 is True\n    except E as e: return e.at, str(e), e.args\n";
    assert_eq!(
        show(SRC, &["f('abc', 2)", "f('a', 2)"]),
        [
            "([('a', 'aa'), ('b', 'bb')], 4, True, False)",
            "(4, 'end', ('end',))"
        ]
    );
}

#[test]
fn long_lists_and_deep_calls_are_cheap_or_an_error() {
    const SRC: &str = "def f(s):\n    st = []\n    for c in s: st.append(c)\n    n = 0\n    while st: st.pop(); n += 1\n    return n\ndef deep(n): return 0 if n == 0 else 1 + deep(n - 1)\n";
    let out = show(SRC, &["f('ab' * 10000)", "deep(900)", "deep(100000)"]);
    assert_eq!(out[..2], ["20000", "900"]);
    assert!(out[2].contains("RecursionError"), "{out:?}");
}

#[test]
fn a_failing_line_does_not_hide_the_ones_after_it() {
    let calls = ["f(1)", "f(0)", "[1][3]", "g(2)", "f(2)", "'\u{df}'.upper()"];
    let out = show("def f(x): return 10 // x\n", &calls);
    assert_eq!(out[..3], ["10", "ZeroDivisionError", "IndexError"]);
    assert!(out[3].starts_with("error:"), "{out:?}");
    assert_eq!(out[4], "5");
    assert_eq!(
        out[5],
        "error: this value or character is not supported here"
    );
}

#[test]
fn what_has_no_equal_meaning_is_refused() {
    for (src, why) in [
        ("def f(x): return x / 2\n", "float"),
        ("class A(list): pass\n", "cannot extend a built-in type"),
        (
            "class A:\n    def __eq__(self, o): return True\n",
            "no special methods",
        ),
        ("def f(x): return sorted(x, wrong=1)\n", "wrong="),
        (
            "from dataclasses import dataclass\n@dataclass\nclass A:\n    x: int = 1\ndef f(): return A().x\n",
            "no decorators for classes",
        ),
        (
            "from decimal import Decimal\ndef f(x): return Decimal(x)\n",
            "decimal",
        ),
        ("def f(x): return x * 1.5\n", "float"),
        ("def _d_add(a): return a\n", "reserved"),
        ("def f(): return '\u{a0}'.split()\n", "U+00A0"),
    ] {
        let e = refused(src);
        assert!(e.contains(why), "{src}: {e}");
    }
    // An import that nothing uses is harmless.
    compile("!brief t\nfrom decimal import Decimal\ndef f(x): return x\n").unwrap();
}

#[test]
fn definitions_can_be_taken_away() {
    let src = "!brief t\nA = 1\ndef f(): return A\ndef g(): return 2\n";
    let out = view::edit(src, "del g\ndef f(): return 3\n").unwrap();
    assert_eq!(out, "!brief t\nA = 1\ndef f(): return 3\n");
}

#[test]
fn the_guest_compiler_builds_the_same_bytes() {
    let guest = std::fs::read("compiler/compiler.bf2.json").unwrap();
    let guest = encode_module(&baifai::wire::decode_wire_json(&guest).unwrap()).unwrap();
    for src in [STATIC, VALUES] {
        let host = encode_module(&compile(&format!("!brief t\n{src}")).unwrap()).unwrap();
        let wire = module_to_source(&decode_module(&host).unwrap()).unwrap();
        let wire = serde_json::to_vec(&wire).unwrap();
        let build = self_build(&guest, &wire, 500_000_000, false, true).unwrap();
        assert_eq!(build.report["cross_checked"], true);
        assert_eq!(build.bytes, host);
    }
}

/// Integers go on beyond 64 bits, dates and `object()` work, and a float is only a value.
#[test]
fn integers_dates_and_floats() {
    let src = "!brief m\nfrom datetime import date, timedelta\nNONE = object()\n\
        def fact(n): return 1 if n < 2 else n * fact(n - 1)\n\
        def due(s, n): return f\"{date.fromisoformat(s) + timedelta(days=n)}\"\n\
        def kind(x): return 'none' if x is NONE else 'int' if isinstance(x, int) else 'other'\n\
        def unused(s): return s.isupper() or ord(s) ** 2\n";
    let steps = [
        "fact(25)",
        "fact(25) // fact(24) - 2**70",
        "-7**30 % 10**20",
        "hex(-2**65), bin(-5), f'{10**21:,}'",
        "due('2024-02-28', 2)",
        "date(2024, 3, 1) - date(2024, 2, 1)",
        "date(2023, 2, 29)",
        "[kind(x) for x in (1, 1.5, NONE, 2**80)]",
        "1.5 * 2",
    ];
    let steps: Vec<String> = steps.iter().map(|s| s.to_string()).collect();
    let shown = baifai::brief::session(src, &steps, 200_000_000).unwrap();
    let want = [
        "15511210043330985984000000",
        "-1180591620717411303399",
        "59709307741912136751",
        "('-0x20000000000000000', '-0b101', '1,000,000,000,000,000,000,000')",
        "'2024-03-01'",
        "datetime.timedelta(days=29)",
        "ValueError",
        "['int', 'other', 'none', 'int']",
        "error: no floats: scale to integers",
    ];
    assert_eq!(shown.lines().collect::<Vec<_>>(), want);
}

/// `self.term` as a value, a helper that returns the exception to raise, and methods sent alone.
#[test]
fn methods_and_exceptions_from_helpers() {
    let src = "class Bad(Exception): pass\n\
        def fail(k, i): return Bad(f'{k}{i}')\n\
        class P:\n def __init__(self, s): self.s, self.i = s, 0\n \
        def take(self):\n  self.i += 1\n  return self.s[self.i - 1:self.i]\n \
        def chain(self, sub, op):\n  v = sub()\n  while self.s[self.i:self.i + 1] == op:\n   self.take()\n   v = (op, v, sub())\n  return v\n \
        def add(self): return self.chain(self.mul, '+')\n \
        def mul(self): return self.chain(self.one, '*')\n \
        def one(self):\n  c = self.take()\n  if not c.isdigit(): raise fail(c, self.i) from None\n  return int(c)\n\
        def parse(s):\n try: return P(s).add()\n except Bad as e: return str(e)\n";
    let shown = show(src, &["parse('1+2*3+4')", "parse('1+x')", "parse('')"]);
    assert_eq!(shown, ["('+', ('+', 1, ('*', 2, 3)), 4)", "'x3'", "'1'"]);
    // An exception that is kept, or a method of a variable that changes, has no meaning here.
    assert!(
        refused("def f(a): return ValueError(a)\ndef g():\n e = f(1)\n raise e\n")
            .contains("ValueError")
    );
    assert!(
        refused("class A:\n def m(self): return 1\ndef f(x):\n g = x.m\n return g()\n")
            .contains("where it is needed")
    );
    let out = view::edit(
        "!brief t\nclass A:\n    def f(self):\n        return 1\n    def g(self): return 2\n",
        "def f(self):\n    # new\n    return self.g()\ndef h(self): return 3\n",
    )
    .unwrap();
    assert_eq!(out, "!brief t\nclass A:\n    def f(self):\n        # new\n        return self.g()\n    def g(self): return 2\n    def h(self): return 3\n");
}

/// Programs whose results were printed by Python 3.13.
fn as_python(src: &str, calls: &str, want: &str) {
    let calls: Vec<&str> = calls.lines().map(|l| &l[4..]).collect();
    assert_eq!(show(src, &calls), want.lines().collect::<Vec<_>>());
}

/// A caught exception handed to a function, `isinstance` and `repr` of one.
#[test]
fn caught_exceptions_in_functions() {
    as_python(
        r##"class Bad(Exception):
    def __init__(self, code, detail):
        super().__init__(code)
        self.code = code
        self.detail = detail
class Worse(Bad): pass
def error_dict(e): return {"error": e.args[0], "detail": e.args[1]}
def fields(name, e):
    out = [name, e.code, e.detail, str(e), type(e).__name__, repr(e), isinstance(e, Worse), isinstance(e, (KeyError, Bad))]
    return out
def deep(e): return error_dict(e)
def a(x):
    try:
        if x == 1: raise ValueError("big", x)
        if x == 2: raise KeyError(x, "k")
        return x
    except (ValueError, KeyError) as e: return error_dict(e), deep(e), isinstance(e, KeyError), repr(e), f"{e!r} {e}"
def b(x):
    try:
        if x == 1: raise Bad("c", 5)
        if x == 2: raise Worse("d", [6])
        raise RuntimeError()
    except Bad as err: return fields("f", err)
    except Exception as ex: return repr(ex), isinstance(ex, Exception), isinstance(ex, ValueError), str(ex) == ""
def twice(e, e2): return str(e) + str(e2) + e.args[0]
def c(x):
    try: raise ValueError("p")
    except ValueError as one:
        try: raise TypeError("q")
        except TypeError as two: return twice(one, two) + twice(two, one)
"##,
        r##">>> a(1)
>>> a(2)
>>> a(3)
>>> b(1)
>>> b(2)
>>> b(3)
>>> c(0)"##,
        r##"({'error': 'big', 'detail': 1}, {'error': 'big', 'detail': 1}, False, "ValueError('big', 1)", "ValueError('big', 1) ('big', 1)")
({'error': 2, 'detail': 'k'}, {'error': 2, 'detail': 'k'}, True, "KeyError(2, 'k')", "KeyError(2, 'k') (2, 'k')")
3
['f', 'c', 5, 'c', 'Bad', "Bad('c')", False, True]
['f', 'd', [6], 'd', 'Worse', "Worse('d')", True, True]
('RuntimeError()', True, False, True)
'pqpqpq'"##,
    );
}

/// Methods of a class that are named like those of a pattern, a text or a match.
#[test]
fn methods_named_like_built_in_ones() {
    as_python(
        r##"import re
WORD = re.compile(r"[a-z]+")
class F:
    def __init__(self, n, d=1): self.n, self.d = n, d
    def mul(self, o): return F(self.n * o.n, self.d * o.d)
    def sub(self, o): return F(self.n * o.d - o.n * self.d, self.d * o.d)
    def add(self, o): return F(self.n * o.d + o.n * self.d, self.d * o.d)
    def match(self, o): return self.n * o.d == o.n * self.d
    def search(self, s): return WORD.search(s).group() + WORD.sub("_", s) + re.sub("b", "c", s)
    def format(self): return "{}/{}".format(self.n, self.d)
    def split(self): return [self.n, self.d]
    def group(self, k): return [self.n] * k
    def start(self): return self.n
def f(a, b):
    rem = F(a)
    for i in range(b): rem = rem.sub(F(i).mul(F(1, 2)))
    s = {1}; s.add(2)
    m = WORD.search("  abc")
    return rem.format(), rem.add(F(1)).split(), "a b".split(), rem.match(rem), rem.search("ab1"), len(s), m.group(), m.start(), rem.group(2), rem.start(), WORD.match("1") is None
"##,
        r##">>> f(7, 3)"##,
        r##"('44/8', [52, 8], ['a', 'b'], True, 'ab_1ac1', 2, 'abc', 2, [44, 44], 44, True)"##,
    );
}

/// Python converts no more than 4,300 digits between text and integers.
#[test]
fn integers_as_text_have_a_limit() {
    as_python(
        r##"def p(s):
    try: return int(s) % 1000
    except ValueError: return "bad"
def q(n):
    try: return len(str(10 ** n))
    except ValueError: return "bad"
def r(n):
    try: return len(f"{10 ** n}") + len(repr([10 ** n]))
    except ValueError: return "bad"
def h(n): return len(hex(10 ** n)), len(bin(7 ** n)), 10 ** n > 5, 10 ** n % 77
"##,
        r##">>> p("9" * 4300), p("9" * 4301), p("0" * 5000 + "5"), p("-" + "9" * 4300), p("9_" * 4299 + "9"), p(" 12 ")
>>> q(4299), q(4300), q(100)
>>> r(4299), r(4300)
>>> h(5000)
>>> p("0" * 19 + "5"), p("0" * 4300), p("0" * 4301)"##,
        r##"(999, 'bad', 'bad', 1, 999, 12)
(4300, 'bad', 101)
(8602, 'bad')
(4155, 14039, True, 23)
(5, 0, 'bad')"##,
    );
}

/// Reading a long text by position must not walk it every time.
#[test]
fn long_texts_are_read_in_time() {
    let src = "def f(n):\n s = 'aé' * n\n k = 0\n for i in range(len(s)):\n  if s[i] == 'a' and s[i:i + 2] == 'aé': k += 1\n return k\n";
    assert_eq!(show(src, &["f(20000)"]), ["20000"]);
}

/// A default value is made once, when `def` runs, and kept from call to call.
#[test]
fn defaults_are_made_once() {
    as_python(
        r##"N = []
M = 3
def keep(n, m=N):
    m.append(n)
    return m
def new(n, m=[]):
    m.append(n)
    return m
def num(n, m=M):
    return n + m
def change():
    global M
    M = 10
    return num(1), M
def cnt(k, d={}):
    d[k] = d.get(k, 0) + 1
    return dict(d)
def memo(n, m={}):
    if n < 2:
        return n
    if n not in m:
        m[n] = memo(n - 1) + memo(n - 2)
    return m[n]
def two(a=[], b=[]):
    a.append(1)
    return a, b
def twice(x):
    return 2 * x
def called(n, m=twice(3)):
    return n + m
def ap(x, f=twice):
    return f(x)
def ap2(x, key=lambda v: -v):
    return key(x)
def ap3(xs, key=len):
    return [key(x) for x in xs]
def both(x, t=(N, M), u=-M, names=["p", "q"]):
    return x in names, t[1], u
"##,
        r##">>> keep(1), keep(2), len(N)
>>> keep(3) == N, len(N)
>>> new(1)
>>> new(2), new(3, []), new(4)
>>> num(1), change(), num(1), num(1, 1)
>>> cnt("a"), cnt("b"), cnt("a"), cnt("a", {}), cnt("a")
>>> memo(300), memo(100, {})
>>> two(), two()
>>> called(1), called(1, 1), ap(3), ap(3, abs), ap2(3), ap3(["a", "bcd"])
>>> both("p"), both("z")"##,
        r##"([1, 2], [1, 2], 2)
(True, 3)
[1]
([1, 2, 4], [3], [1, 2, 4])
(4, (4, 10), 4, 2)
({'a': 1}, {'a': 1, 'b': 1}, {'a': 2, 'b': 1}, {'a': 1}, {'a': 3, 'b': 1})
(222232244629420445529739893461909967206666939096499764990979600, 354224848179261915075)
(([1, 1], []), ([1, 1], []))
(7, 2, 6, 3, -3, [1, 3])
((True, 3, -3), (False, 3, -3))"##,
    );
}

/// The same for functions inside functions, in loops and in classes.
#[test]
fn nested_and_class_defaults() {
    as_python(
        r##"def inner():
    def f(n, m=[]):
        m.append(n)
        return list(m)
    return f(1), f(2)
def early():
    k = 3
    def f(n, m=k):
        return n + m
    k = 5
    return f(1), f(2), k
def size():
    k = [3]
    def f(n, m=len(k)):
        return n + m
    k.append(5)
    return f(1), f(2)
def loop():
    fs = []
    for i in range(3):
        def f(x, i=i):
            return x + i
        fs.append(f)
    return [f(10) for f in fs]
def own():
    fs = []
    for i in range(3):
        def f(x, acc=[]):
            acc.append(x + i)
            return acc
        fs.append(f)
        f(100)
    return [f(10) for f in fs]
class K:
    def __init__(self, xs=[], n=1):
        self.xs = xs
        self.n = n
    def add(self, x):
        self.xs.append(x)
        return len(self.xs)
class L(K):
    pass
class M(K):
    def __init__(self):
        super().__init__()
def ks():
    a = K(); b = K(); c = L(); d = M()
    return a.add(1), b.add(2), c.add(3), d.add(4), a.xs, K([7]).xs
"##,
        r##">>> inner(), inner()
>>> early(), size()
>>> loop(), own()
>>> ks()
>>> ks()"##,
        r##"(([1], [1, 2]), ([1], [1, 2]))
((4, 5, 5), (2, 3))
([10, 11, 12], [[100, 12], [101, 12], [102, 12]])
(1, 2, 3, 4, [1, 2, 3, 4], [7])
(5, 6, 7, 8, [1, 2, 3, 4, 1, 2, 3, 4], [7])"##,
    );
}
