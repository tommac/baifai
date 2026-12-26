#!/usr/bin/env python3
"""Does the second assembler (toolchain/assembler.bfc) agree with the compiler, and is a faulty compiler noticed?

    python3 tests/assembler.py BAIFAI COMPILER.bf [--random N] [--seed N]

Random modules in JSON, with groups of functions that call each other and look alike, shuffled registers, declarations and keys, odd names and all
kinds of constants, are built with `self-build --cross-check`. BAIFAI can also be the Rust program, which then compares its own assembler. After
that come compilers with a planted fault that passes every check of types: each command that builds has to refuse what they write. Every program
runs under the memory limit of tests/zero.py. A test harness, not part of the product.
"""
import argparse, collections, json, os, pathlib, random, sys, tempfile

import zero

ROOT = pathlib.Path(__file__).resolve().parent.parent
NAMES = ["f%d", "é%d", "a.b%d", "z'%d", "\u2028%d", "😀%d", "%dz", "self%d", "\\u%d", "ÿ%d"]
POOL = ["i64", {"list": "i64"}, {"tuple": ["i64", {"list": "str"}]}, {"tuple": []}, {"sum": ["unit", "i64"]}, {"map": ["str", {"sum": ["str", "bytes"]}]}]
PROGRAM = """fn below(I I)->B:(< $0 $1)
fn most(I I)->B:(<= $0 $1)
test t:(do (assert (@below 1 2)) (assert (@most 2 2)))
"""
FAULTS = {
    "lt and le swapped": ("wire.opcode_table", [['"lt"], [62, "tup", 34, 3]', '"lt"], [62, "tup", 35, 3]'], ['"le"], [65, "tup", 35, 3]', '"le"], [65, "tup", 34, 3]']]),
}


def module(r):
    names = []
    for _ in range(r.randint(1, 9)):
        name = r.choice(NAMES) % r.randint(0, 40)
        names += [name] if name not in names else []
    pooled, alike, density, decls = r.random() < 0.7, r.random() < 0.6, r.choice([0.1, 0.2, 0.4, 0.8]), []
    ty = lambda t: POOL.index(t) if pooled and t in POOL and r.random() < 0.8 else t
    for at, name in enumerate(names):
        body, free, last = [], r.sample(range(40), 40), "$0"
        def add(*op):
            body.append([free.pop(), *op])
            return "%%%d" % body[-1][0]
        if not alike or r.random() < 0.2:
            add("const_str", r.choice(["", "a", 'é"\\\n\t\u0001', "x" * 200, "\ud7ff\ue000"]))
            add("const_bytes", r.choice(["", "00ff", "AbCd", "7f" * 130]))
        if r.random() < 0.2:
            add("list_of", ty({"tuple": ["i64", {"list": "str"}]}))
            add("map_new", "str", {"sum": ["str", "bytes"]})
            add("inj", 1, ty({"sum": ["unit", "i64"]}), r.choice([0, -1, 63, 64, -64, -65, 2**63 - 1, -2**63]))
        if r.random() < 0.1:
            add("hole", r.randint(0, 300), ty("i64"), "$0", True, None)
        calls = [n for n in names if r.random() < density]
        if alike and r.random() < 0.7:
            calls = [names[(at + d) % len(names)] for d in r.choice([[1], [1, 2], [-1], [0, 1]])]
        for n in calls:
            last = add(*r.choice([["call_self"], ["call", "@self"]]), last) if n == name and r.random() < 0.5 else add("call", "@" + n if r.random() < 0.8 else n, last)
        if r.random() < 0.3:
            last = add("wadd", last, r.choice([1, -1, 300, 2**62]))
        blocks = [{"p": [], "i": body, "t": ["ret", last]}]
        if r.random() < 0.3:
            blocks[0]["t"] = ["jmp", [1, last]]
            test = free.pop()
            blocks += [{"p": [ty("i64")], "i": [[test, "ge", "^0", 0]], "t": ["br", "%%%d" % test, [2, "^0"], [3]]}, {"p": [ty("i64")], "i": [], "t": ["ret", "^0"]},
                       {"i": [], "t": r.choice([["trap", "no"], ["trap"], ["ret", 7]])}]
        d = {"k": "fn", "bind": name, "in": [ty("i64")], "out": ty("i64"), "eff": ["diverge"], "body": {"b": blocks}}
        if r.random() < 0.2:
            d["pre"] = {"b": [{"i": [[5, "ge", "$0", -5]], "t": ["ret", "%5"]}]}
        decls.append(d)
    if r.random() < 0.4:
        mocks = {"clock": [r.randint(-9, 2**40) for _ in range(r.randint(0, 3))], "rand": [5, -2**63], "fs": {"b": "hex:00FF", "a": "text", "é": ""}, "net": r.choice([{}, {"x": "y"}])}
        decls.append({"k": "test", "bind": "t", "mocks": {k: v for k, v in mocks.items() if r.random() < 0.5}, "eff": r.choice([[], ["clock"]]),
                      "body": {"b": [{"i": [], "t": r.choice([["ret"], ["ret", None]])}]}})
    m = {"ir_version": 2, "name": r.choice(["m", "ü", ""]), "declarations": decls}
    if pooled:
        m["type_pool"] = POOL
    if r.random() < 0.5:
        m["aliases"] = {"A": "@" + names[0], "B": r.choice(["@A", "@" + names[-1]]), "zz": "@B"}
    def mixed(d):
        return dict(r.sample(list(d.items()), len(d)))
    m["declarations"] = [mixed(d) for d in r.sample(decls, len(decls))]
    m = mixed(m)
    return json.dumps(m, indent=r.choice([None, 1]), ensure_ascii=r.random() < 0.5 and "😀" not in str(m), separators=r.choice([(",", ":"), (", ", " : ")]))


def main():
    a = argparse.ArgumentParser()
    a.add_argument("baifai"), a.add_argument("compiler"), a.add_argument("--random", type=int, default=200), a.add_argument("--seed", type=int, default=0)
    a = a.parse_args()
    baifai, good, failed = os.path.abspath(a.baifai), os.path.abspath(a.compiler), 0
    with tempfile.TemporaryDirectory() as d:
        j, out, bad, src = (os.path.join(d, n) for n in ("m.json", "o.bf", "bad.bf", "p.bfc"))
        def call(compiler, *argv):
            os.path.exists(out) and os.remove(out)
            r = zero.run([baifai, *argv, "--json"], 200, env={**os.environ, "BAIFAI_COMPILER": compiler})
            try:
                codes = [x["code"] for x in json.loads(r[1]).get("diagnostics", [])]
            except ValueError:
                codes = []
            return r[0], codes, os.path.exists(out)
        for seed in range(a.seed, a.seed + a.random):
            open(j, "w").write(module(random.Random(seed)))
            code, codes, wrote = call(good, "self-build", j, out, "--compiler", good, "--cross-check", "--allow-partial")
            if code != 0 or not wrote:
                failed += 1
                print("module", seed, code, codes)
        print(a.random, "random modules")
        text = (ROOT / "compiler/compiler.bf2.json").read_text()
        open(src, "w").write(PROGRAM)
        for fault, (name, changes) in FAULTS.items():
            m = json.loads(text)
            for i, x in enumerate(m["declarations"]):
                if x["bind"] == name:
                    s = json.dumps(x)
                    for old, new in changes:
                        assert s.count(old) == 1, old
                        s = s.replace(old, new)
                    m["declarations"][i] = json.loads(s)
            open(j, "w").write(json.dumps(m))
            assert call(good, "self-build", j, bad, "--compiler", good)[0] == 0
            assert call(good, "self-build", src, out, "--compiler", good)[0] == 0
            module_json = os.path.join(d, "p.json")
            open(module_json, "wb").write(zero.run([baifai, "inspect", out, "--source"], 60)[1])
            for argv in (["self-build", src, out, "--compiler", bad], ["self-build", module_json, out, "--compiler", bad, "--cross-check"], ["assemble", src, out, "--no-cache"],
                         ["build-total", src, out, "--no-cache"], ["patch", "examples/holes.bf", "examples/fill-factorial-hole.patch.json", out, "--no-cache"]):
                got = call(bad, *argv)
                failed += got != (1, ["E_BOOTSTRAP_MISMATCH"], False)
                print("%s: %-12s %s" % (fault, argv[0], "noticed" if got == (1, ["E_BOOTSTRAP_MISMATCH"], False) else got))
    print("FAILED: %d" % failed if failed else "OK")
    return failed > 0


if __name__ == "__main__":
    sys.exit(main())
