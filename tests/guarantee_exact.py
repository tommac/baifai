"""`(exact E)` in the guest compiler against Python's whole numbers: it gives the true value, or none because a step doesn't fit, and never another number.

Run python3 -B tests/guarantee_exact.py target/cli/baifai target/baifai/rebuilt.bf [SEED [FUNCTIONS]].
Random expressions of + - * / % and neg over four parameters, constants and options, called with numbers at the edges of 64 bits. Every function also has to
pass the strict gate, which covers all inputs for traps, and none of a promise that is false may pass it.
"""
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

from guarantees import digest, require

MOST, LEAST = 2**63 - 1, -2**63
EDGES = [0, 1, -1, 2, -2, 3, 7, -7, 10, MOST, LEAST, MOST - 1, LEAST + 1, MOST // 2, LEAST // 2, MOST // 2 + 1, 2**32, -2**32, 2**31, 3037000499, 3037000500,
         -3037000500, 4 * 10**9, 3 * 10**9, 10**18, -10**18, 10**19 // 3]


def quotient(a, b):
    """rounds towards zero"""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def tree(rng, depth):
    """an expression, as text and as a function of the parameters: a number, or None where a step doesn't fit"""
    if depth == 0 or rng.random() < 0.15:
        kind = rng.random()
        if kind < 0.72:
            k = rng.randrange(4)
            return f"${k}", lambda env: env[k]
        if kind < 0.9:
            n = rng.choice(EDGES)
            return str(n), lambda env: n
        k, n = rng.randrange(4), rng.choice(EDGES)
        return f"(@unless ${k} {n})", lambda env: None if env[k] == n else env[k]
    op = rng.choice("+-**/%+-n")
    a, fa = tree(rng, depth - 1)
    if op == "n":
        return f"(neg {a})", lambda env: fits(None if fa(env) is None else -fa(env))
    b, fb = tree(rng, depth - 1)

    def value(env):
        x, y = fa(env), fb(env)
        if x is None or y is None or (op in "/%" and (y == 0 or (x, y) == (LEAST, -1) and op == "/")):
            return None
        return fits(x + y if op == "+" else x - y if op == "-" else x * y if op == "*" else quotient(x, y) if op == "/" else x - y * quotient(x, y))
    return f"({op} {a} {b})", value


def fits(x):
    return x if x is not None and LEAST <= x <= MOST else None


def calls(rng, f):
    """arguments, half of them such that the value is a number if that can be found"""
    found, tried = {True: [], False: []}, 0
    while tried < 400 and min(map(len, found.values())) < 6:
        args = tuple(rng.choice(EDGES) if rng.random() < 0.8 else rng.randrange(-50, 51) for _ in range(4))
        found[f(args) is None].append(args)
        tried += 1
    return [a for side in found.values() for a in side[:6]]


FIXED = {
    # the two calls that gave a wrong number with the operators that stop at the largest one
    "cross": ("fn cross(I I I I)->O<I>:(exact (- (* $0 $3) (* $1 $2)))",
              [("4000000000 3900000000 3000000000 3000000000", None), ("1 2 3 4", -2), ("3000000000 3 1 3000000000", 9 * 10**18 - 3), ("-3000000000 3000000000 3 1", -12 * 10**9)]),
    "power": ("fn power(I I)->O<I>:(if (< $1 0) none (loop (i 0 $1) ((p 1)) (next (exact (* p $0))?) (some p)))",
              [("10 19", None), ("10 18", 10**18), ("-2 63", LEAST), ("-2 64", None), ("2 62", 2**62), ("0 5", 0), ("7 0", 1), ("7 -1", None)]),
    "sum": ("fn add(O<I> I)->O<I>:(exact (+ $0 $1))\nfn sum([I])->O<I>:(fold $0 (some 0) @add)",
            [("(list I 1 2 3)", 6), (f"(list I {MOST} 1)", None), (f"(list I {MOST} 1 -5)", None), (f"(list I {MOST} {LEAST})", -1), ("(list I)", 0)]),
}


def exact(cli, guest, tmp, seed, count):
    hashes, rng = (digest(cli), digest(guest)), random.Random(seed)
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("BAIFAI_")}, "BAIFAI_COMPILER": str(guest), "BAIFAI_MAX_MEMORY": "2048"}

    def command(*args):
        done = subprocess.run([str(cli), *map(str, args), "--json"], cwd=tmp, env=env, capture_output=True, text=True, timeout=600)
        return json.loads(done.stdout or done.stderr)

    def shown(v):
        return "(none O<I>)" if v is None else f"(some O<I> {v})"

    source, checks, wrong = ["!bf2 exact", "fn unless(I I)->O<I>:(if (== $0 $1) none (some $0))"], 0, 0
    for name, (text, cases) in FIXED.items():
        source += [text, f"test of_{name}:(do " + " ".join(f"(assert (== (@{name} {args}) {shown(v)}))" for args, v in cases) + ")"]
        checks += len(cases)
    for i in range(count):
        text, f = tree(rng, 1 + i % 4)
        if text[0] != "(" or text.startswith("(@"):
            text, f = f"(+ {text} $1)", (lambda g: lambda e: fits(None if g(e) is None else g(e) + e[1]))(f)
        cases = calls(rng, f)
        # with an error of its own every third one that can fail
        error = i % 3 == 0 and any(f(a) is None for a in cases)
        call = f"(exact {text} \"too large\")" if error else f"(exact {text})"
        source.append(f"fn f{i}(I I I I)->{'R<S,I>' if error else 'O<I>'}:{call}")
        want = [(a, f(a)) for a in cases]
        said = [f"(err R<S,I> \"too large\")" if v is None else f"(ok R<S,I> {v})" for _, v in want] if error else [shown(v) for _, v in want]
        source.append(f"test of_f{i}:(do " + " ".join(f"(assert (== (@f{i} {' '.join(map(str, a))}) {s}))" for (a, _), s in zip(want, said)) + ")")
        checks += len(cases)
        wrong += sum(v is None for _, v in want)
    file = tmp / "exact.bfc"
    file.write_text("\n".join(source) + "\n")
    reply = command("assemble", file, tmp / "exact.bf")
    require(reply["success"], reply.get("diagnostics"))
    tests = command("run", tmp / "exact.bf")["tests"]
    failed = [t for t in tests if t["status"] != "passed"]
    require(len(tests) >= len(FIXED) + count and not failed, failed[:2])
    strict = command("build-total", file, tmp / "strict.bf")
    require(strict["success"] and strict["total_proven"], strict.get("diagnostics", [])[:2])

    # what follows a step is known to have fitted, and a false promise stays open or is refuted
    promises = {
        "fn f(I)->O<I> ! (match $ret ((_) true) ((v) (> v $0))):(exact (+ $0 1))": True,
        "fn f(I I)->O<I> ? (& (>= $0 0) (>= $1 0)) ! (match $ret ((_) true) ((v) (>= v $0))):(exact (+ $0 $1))": True,
        "fn f(I)->O<I> ! (match $ret ((_) (== $0 9223372036854775807)) ((v) (== v (w+ $0 1)))):(exact (+ $0 1))": True,
        "fn f(I)->O<I> ! (match $ret ((_) true) ((v) (< v $0))):(exact (- $0 3))": True,
        "fn f(I)->O<I> ! (match $ret ((_) false) ((v) true)):(exact (+ $0 1))": False,
        "fn f(I I)->O<I> ! (match $ret ((_) true) ((v) (>= v $0))):(exact (+ $0 $1))": False,
        "fn f(I)->O<I> ! (match $ret ((_) (== $0 9223372036854775806)) ((v) true)):(exact (+ $0 1))": False,
        "fn f(I)->O<I> ! (match $ret ((_) true) ((v) (!= v 3000000021))):(exact (* $0 3))": False,
    }
    rows = []
    for k, (text, true) in enumerate(promises.items()):
        (tmp / f"p{k}.bfc").write_text("!bf2 p\n" + text + "\n")
        said = command("build-total", tmp / f"p{k}.bfc", tmp / f"p{k}.bf")
        require(said["success"] == true, (text, said))
        rows.append("proven" if true else said["diagnostics"][0]["code"])
    require(hashes == (digest(cli), digest(guest)), "the toolchain changed during the checks")
    return dict(cli_sha256=hashes[0], guest_sha256=hashes[1], seed=seed, functions=len(tests), calls=checks, calls_without_a_number=wrong, promises=rows)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4, 5):
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(exact(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp), *(list(map(int, sys.argv[3:])) + [20261231, 120][len(sys.argv) - 3:]))))
