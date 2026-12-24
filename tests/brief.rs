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
        ("def f(): return 1.5\n", "float"),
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
