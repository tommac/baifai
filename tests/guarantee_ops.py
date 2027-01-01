"""Operations without a body in the guest front end and the prover: `op nvme.depth(I)->I ! (<= $ret 1024)`.

Run python3 -B tests/guarantee_ops.py target/cli/baifai target/baifai/rebuilt.bf [SEED [MODULES]].
What a machine does is only promised. Checked here: a proof uses the promise and nothing else, each claim beyond it is refused, every reply names what it
assumed, and nothing is called proven that rests on it. The same claims with an invented body are proven: that is the error this is for. Random programs
are compared with all results that a machine could give within its promise. What is not checked: whether a machine keeps a promise.
"""
from concurrent.futures import ThreadPoolExecutor
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

from guarantees import digest, require

DEPTH = "op dev.depth(I)->I ! (& (>= $ret 1) (<= $ret 1024))\n"
READ = "op dev.read(I)->I eff(rand)\n"
# built, with the operations that the reply has to name
TAKEN = {
    "promise": (DEPTH + "fn slot(I I)->I ! (& (>= $ret 0) (< $ret 1024)):(% (clamp $1 0 9999) (@dev.depth $0))", ["dev.depth"]),
    "steady": (DEPTH + "fn same(I)->B ! $ret:(== (@dev.depth $0) (@dev.depth $0))", ["dev.depth"]),
    "two": (DEPTH + READ + "fn sum(I)->I eff(rand):(wadd (@dev.read $0) (@dev.depth $0))", ["dev.depth", "dev.read"]),
    "allowed": ("op dev.get(I)->I ? (> $0 0)\nfn go(I)->I:(if (> $0 0) (@dev.get $0) 0)", ["dev.get"]),
    "answer": ("op dev.take(I)->(+ S I) eff(rand) ! (match $ret ((_) true) ((v) (> v 0)))\n"
               "fn go(I)->I eff(rand) ! (>= $ret 0):(match (@dev.take $0) ((_) 0) ((v) (- v 1)))", ["dev.take"]),
    "pair": ("op dev.swap(Bytes)->(* I Bytes) ! (== (.0 $ret) (bytes_len (.1 $ret)))\n"
             "fn go(Bytes)->B ! $ret:(let ((r (@dev.swap $0))) (== (.0 r) (bytes_len (.1 r))))", ["dev.swap"]),
    "map": ("op dev.up(I)->I\nfn go([I])->I ! (== $ret (list_len $0)):(list_len (map $0 @dev.up))", ["dev.up"]),
    "fold": ("op dev.add(I I)->I ! (>= $ret 0)\nfn go([I])->I ! (>= $ret 0):(fold $0 0 @dev.add)", ["dev.add"]),
    "range": ("type Place = I 0..7\nop dev.slot(I)->Place\nfn go(I)->I ! (<= $ret 14):(+ (@dev.slot $0) (@dev.slot (wadd $0 1)))", ["dev.slot"]),
    "measure": ("op dev.less(I)->I ? (> $0 0) ! (& (>= $ret 0) (< $ret $0))\nfn go(I)->I ~ (if (> $0 0) $0 0):(if (<= $0 0) 0 (@go (@dev.less $0)))", ["dev.less"]),
    "not_called": ("op dev.less(I)->I\nfn go(I)->I:$0", ["dev.less"]),
    "declared_later": ("fn go(I)->I ! (>= $ret 1):(@dev.depth $0)\n" + DEPTH, ["dev.depth"]),
    "word_as_a_name": ("fn op(I)->I:$0\nfn go(I)->I:(let ((op $0)) (@op op))", []),
}
# refused: the program, its code, and a body to believe in, with which it is proven, as it is usually written without the effect of the machine
REFUSED = {
    "invented_value": (DEPTH + "fn go(I)->B ! $ret:(== (@dev.depth $0) 64)", "E_TOTAL_UNPROVEN", "64"),
    "depends_on_it": ("op dev.up(I)->I\nfn go(I)->B ! $ret:(== (@dev.up $0) $0)", "E_TOTAL_UNPROVEN", "$0"),
    "register_twice": (READ + "fn go(I)->B eff(rand) ! $ret:(== (@dev.read $0) (@dev.read $0))", "E_TOTAL_UNPROVEN", "$0"),
    "one_more": (DEPTH + "fn go(I)->I ! (< $ret 1024):(@dev.depth $0)", "E_TOTAL_UNPROVEN", "1"),
    "division": ("op dev.up(I)->I\nfn go(I)->I:(/ 100 (@dev.up $0))", "E_TOTAL_UNPROVEN", "4"),
    "overflow": ("op dev.up(I)->I\nfn go(I)->I:(+ (@dev.up $0) 1)", "E_TOTAL_UNPROVEN", "4"),
    "step": ("op dev.add(I I)->I ! (>= $ret 0)\nfn go([I])->I ! (== $ret 0):(fold $0 0 @dev.add)", "E_TOTAL_UNPROVEN", None),
    "kept": ("op dev.keep(I)->B\nfn go([I])->I ! (== $ret (list_len $0)):(list_len (filter $0 @dev.keep))", "E_TOTAL_UNPROVEN", None),
    "measure": ("op dev.less(I)->I ? (> $0 0) ! (& (>= $ret 0) (<= $ret $0))\nfn go(I)->I ~ (if (> $0 0) $0 0):(if (<= $0 0) 0 (@go (@dev.less $0)))", "E_TOTAL_UNPROVEN", None),
    "not_allowed": ("op dev.get(I)->I ? (> $0 0)\nfn go(I)->I:(@dev.get $0)", "E_COUNTEREXAMPLE", None),
    "error_case": ("op dev.take(I)->(+ S I) eff(rand)\nfn go(I)->I eff(rand) ! (> $ret 0):(match (@dev.take $0) ((_) 1) ((v) v))", "E_TOTAL_UNPROVEN", None),
    "test_reaches_it": ("op dev.up(I)->I\nfn go(I)->I:(@dev.up $0)\ntest one:(assert (== (@go 1) 1))", "E_OP_REACHED", "$0"),
    "contract_acts": (READ + "fn go(I)->I eff(rand) ! (== $ret (@dev.read $0)):(@dev.read $0)", "E_CONTRACT_EFFECT", None),
    "no_result": ("op dev.up(I)->I ! (& (> $ret 3) (< $ret 3))\nfn go(I)->I:(@dev.up $0)", "E_OP", None),
    "no_result_for_one": ("op dev.up(I)->I ! (< $ret $0)\nfn go(I)->I:(@dev.up $0)", "E_OP", None),
    "no_argument": ("op dev.up(I)->I ? (& (> $0 3) (< $0 3))\nfn go(I)->I:$0", "E_OP", None),
    "body": ("op dev.up(I)->I:$0", "E_OP", None),
    "own_measure": ("op dev.up(I)->I ~ $0", "E_OP", None),
    "twice": ("op dev.up(I)->I\nop dev.up(I)->B", "E_OP", None),
    "generic": ("op dev.pick[T]([T])->O<T>", "E_OP", None),
}
# expressions over two results of one operation and one of another
SHAPES = ["(+ x y)", "(- x y)", "(* x z)", "(- (* x x) (* y z))", "(if (< x y) z (- x y))", "(if (== x y) 0 (+ z 1))", "(+ (% x 3) (/ z 2))",
          "(if (<= x z) (- z x) y)", "(- (+ x z) (+ y z))", "(if (& (> x 1) (< y 2)) (+ x 5) (- z 5))"]


def value(text, names):
    """the same expression in Python, for small numbers that aren't negative"""
    words = text.replace("(", " ( ").replace(")", " ) ").split()

    def read():
        word = words.pop(0)
        if word != "(":
            return names[word] if word in names else int(word)
        head, args = words.pop(0), []
        while words[0] != ")":
            args.append(read())
        words.pop(0)
        a, b = args[0], args[1]
        return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "%": lambda: a % b, "/": lambda: a // b, "<": lambda: a < b, ">": lambda: a > b,
                "<=": lambda: a <= b, "==": lambda: a == b, "&": lambda: a and b, "if": lambda: b if a else args[2]}[head]()

    return read()


def ops(cli, guest, tmp, seed=1, modules=6):
    hashes = digest(cli), digest(guest)
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("BAIFAI_")}, "BAIFAI_COMPILER": str(guest), "BAIFAI_MAX_MEMORY": "2048"}

    def command(*args):
        done = subprocess.run([str(cli), *map(str, args)], cwd=tmp, env=env, capture_output=True, text=True, timeout=300)
        return done.returncode, done.stdout, done.stderr

    def build(name, source):
        file = tmp / name
        file.write_text(("!bf2p " if name.endswith("p") else "!bf2 ") + "ops\n" + source + "\n")
        image = file.with_suffix(".bf")
        code, out, err = command("build-total", file.name, image.name, "--json", "--full")
        reply = json.loads(out or err)
        require(reply["success"] == image.exists() == (code == 0), (name, reply))
        return reply

    def taken(name):
        source, names = TAKEN[name]
        reply = build(name + ".bfc", source)
        require(reply["success"] and reply.get("assumed", []) == names and reply["total_proven"] == (not names), (name, reply))
        for missing in names:
            code, out, err = command("verify", name + ".bf", "--require-proven")
            require(code != 0 and f"'{missing}' has no proof" in out + err, (name, "what is assumed counts as proven", out, err))
        return dict(name=name, strict="assumed" if names else "proven", assumed=names)

    def refused(name):
        source, code, body = REFUSED[name]
        reply = build("no_" + name + ".bfc", source)
        codes = [d["code"] for d in reply.get("diagnostics", [])]
        require(not reply["success"] and any(c.startswith(code) for c in codes), (name, reply))
        if body is not None:
            invented = "\n".join("fn" + line[2:] + ":" + body if line.startswith("op ") else line for line in source.split("\n"))
            believed = build("yes_" + name + ".bfc", invented.replace(" eff(rand)", ""))
            require(believed["success"] and believed["total_proven"], (name, "wrong in another way too", believed))
        return dict(name=name, strict=code, invented_body="proven" if body is not None else None)

    def others():
        # whoever imports a module assumes what it assumes
        require(build("hw.bfc", DEPTH + "fn slot(I)->I ! (>= $ret 0):(- (@dev.depth $0) 1)")["success"], "no module")
        reply = build("use.bfc", '!use "hw.bf" *\nfn go(I)->I ! (>= $ret 0):(@slot $0)')
        require(reply["success"] and reply["assumed"] == ["dev.depth"] and not reply["total_proven"], ("an import hides what it assumes", reply))
        reply = build("prefix.bfp", "!op dev.depth(I)->I post (& (>= $ret 1) (<= $ret 1024))\n\n!fn slot(I)->I post (>= $ret 0)\n  ret (- (@dev.depth $0) 1)")
        require(reply["success"] and reply["assumed"] == ["dev.depth"], ("no second notation", reply))
        ids = [json.loads(command("inspect", name, "--json")[1])["aliases"]["slot"] for name in ("prefix.bf", "hw.bf")]
        require(ids[0] == ids[1], "another function in the prefix notation")
        # another name, effect or promise is another operation
        ids = {json.loads(command("inspect", "v.bf", "--json")[1])["aliases"]["go"]
               for text in ("dev.a(I)->I", "dev.b(I)->I", "dev.a(I)->I eff(rand)", "dev.a(I)->I eff(clock)", "dev.a(I)->I ! (> $ret 0)", "dev.a(I)->I ? (> $0 0)")
               if build("v.bfc", f"op {text}\nfn go(I)->I eff(rand clock) ? (> $0 0):(@{text.split('(')[0]} $0)")["success"]}
        require(len(ids) == 6, ("the operation isn't part of what calls it", ids))
        # an edit under an operator's pin can't replace code by a promise, and can't start from one
        plain, promised = "fn keep(I)->I ! (>= $ret $0):$0", "op dev.up(I)->I ! (>= $ret $0)\nfn keep(I)->I ! (>= $ret $0):$0"
        require(build("plain.bfc", plain)["success"] and build("promised.bfc", promised)["success"], "no base")
        node = next(d for d in json.loads(command("inspect", "promised.bf", "--json")[1])["declarations"] if d["bind"] == "dev.up")
        (tmp / "none.json").write_text('{"operations":[]}')
        (tmp / "swap.json").write_text(json.dumps(dict(operations=[dict(op="patch_block", target="keep", region="body", block=0, replacement=node["body"]["b"][0])])))
        policy = None
        for base, patch, pinned, code in (("plain", "none", True, None), ("plain", "swap", True, "E_POLICY_ASSUMED"), ("promised", "none", True, "E_POLICY_ASSUMED"),
                                          ("plain", "swap", False, "E_UNPROVEN"), ("promised", "none", False, "E_UNPROVEN")):
            pin = ("--edit-entry", "keep", "--require-base", digest(tmp / (base + ".bf"))) if pinned else ()
            done, out, err = command("commit", base + ".bf", patch + ".json", "edited.bf", "--require-proven", "--json", *pin)
            reply = json.loads(out or err)
            require(reply["success"] == (code is None) and (code is None or code in [d["code"] for d in reply["diagnostics"]]), (base, patch, pinned, reply))
            policy = policy or reply["proof_scope"]["policy_sha256"]
        done, out, err = command("commit", "plain.bf", "swap.json", "edited.bf", "--require-proven", "--json", "--edit-entry", "keep", "--require-policy", policy)
        require("E_POLICY_ASSUMED" in (out or err), ("a later edit under the policy", out or err))
        reply = json.loads(command("commit", "plain.bf", "swap.json", "edited.bf", "--json")[1])
        require(reply["success"] and reply["assumed"] == ["keep"], ("an edit hides what it assumes", reply))
        return [dict(name="others", strict="assumed")]

    def compared(number):
        rng = random.Random(seed * 1000 + number)
        lines, false, true = [], [], []
        for k in range(12):
            (a, b), (c, d), acts = sorted(rng.sample(range(5), 2)), sorted(rng.sample(range(5), 2)), rng.random() < .5
            eff, shape = " eff(rand)" if acts else "", rng.choice(SHAPES)
            lines += [f"op one{k}(I)->I{eff} ! (& (>= $ret {a}) (<= $ret {b}))", f"op two{k}(I)->I{eff} ! (& (>= $ret {c}) (<= $ret {d}))"]
            # without an effect an operation gives the same for the same argument
            results = {value(shape, dict(x=x, y=y, z=z)) for x, y, z in itertools.product(range(a, b + 1), range(a, b + 1), range(c, d + 1)) if acts or x == y}
            low, high = min(results), max(results)
            for name, lo, hi in (("all", low, high), ("low", low + 1, high), ("high", low, high - 1)):
                (true if name == "all" else false).append(name + str(k))
                lines.append(f"fn {name}{k}(I)->I{eff} ! (& (>= $ret {lo}) (<= $ret {hi})):(let ((x (@one{k} $0)) (y (@one{k} $0)) (z (@two{k} $0))) {shape})")
        reply = build(f"random{number}.bfc", "\n".join(lines))
        named = {d.get("alias") for d in reply["diagnostics"]}
        require(not reply["success"] and not set(false) - named, (number, "a false claim is taken", sorted(set(false) - named), lines))
        require(not any(d["code"] == "E_COUNTEREXAMPLE" for d in reply["diagnostics"]), (number, "an answer of a machine is made up", reply))
        return dict(claims=len(true) + len(false), false_refused=len(false), true_proven=len(set(true) - named), true=len(true))

    with ThreadPoolExecutor(6) as pool:
        last = pool.submit(others)
        drawn = list(pool.map(compared, range(modules)))
        rows = list(pool.map(taken, TAKEN)) + list(pool.map(refused, REFUSED)) + last.result()
    sums = {key: sum(row[key] for row in drawn) for key in drawn[0]}
    require(sums["true_proven"] * 2 > sums["true"], ("the prover knows too little of a promise", sums))
    require(len(rows) == len(TAKEN) + len(REFUSED) + 1 and hashes == (digest(cli), digest(guest)), "missing case, or the toolchain changed during the checks")
    return dict(cli_sha256=hashes[0], guest_sha256=hashes[1], random=sums, results=rows)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4, 5):
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(ops(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp), *map(int, sys.argv[3:]))))
