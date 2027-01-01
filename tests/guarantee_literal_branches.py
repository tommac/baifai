#!/usr/bin/env python3
"""python3 -B tests/guarantee_literal_branches.py GUEST_CLI REBUILT_BF

Strict guest proof and guard decisions only. Never run the effectful programs.
This standalone replay supplements the two-engine gate and does not run it.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

import engines


def sha(data):
    return hashlib.sha256(data).hexdigest()


def diagnostic(d):
    if d["severity"] != "error":
        raise ValueError(d)
    code, alias = d["code"], d["alias"]
    if code == "E_EFFECT_UNGUARDED":
        return alias, re.search(r"performs ([a-z.]+),", d["message"])[1], d["node_id"]
    if code == "E_TOTAL_UNPROVEN_EFFECT_FN":
        return alias, d["details"]["obligation"], d["details"]["fix"]
    return alias, code, ""


def replay(guest, compiler):
    compiler_id = sha(compiler.read_bytes())
    env = dict(os.environ, BAIFAI_COMPILER=str(compiler))
    print("guest", sha(guest.read_bytes()), "compiler", compiler_id, flush=True)

    def check(name, source, guards=(), errors=(), artifact=None, seconds=30):
        if bool(errors) == bool(artifact):
            raise ValueError(name)
        with tempfile.TemporaryDirectory(prefix="branch-proof-") as tmp:
            target = Path(tmp) / "g2.bf"
            (Path(tmp) / "g.bfc").write_bytes(source)
            args = [guest, "build-total", "g.bfc", "g2.bf",
                    *(f"--guard={effect}={node}" for effect, node in guards), "--json", "--full"]
            start = time.monotonic()
            p = subprocess.run(args, cwd=tmp, env=env, capture_output=True, timeout=seconds)
            print(name, p.returncode, f"{time.monotonic() - start:.3f}s", len(p.stdout), flush=True)
            r = json.loads(p.stdout)
            ok = artifact is not None
            if (p.returncode != int(not ok) or p.stderr or r["success"] is not ok or
                    sorted(map(diagnostic, r["diagnostics"])) != sorted(errors)):
                raise AssertionError((name, p.stderr, r, errors))
            if ok:
                scope = {"gate": "strict_total", "compiler_sha256": compiler_id, "artifact_sha256": artifact,
                         "vm_refinement": "unproven", "native_refinement": "unproven"}
                grants = [{"effect": e, "node_id": n, "alias": "f"} for e, n in guards]
                if (r["total_proven"] is not True or r["proof_scope"] != scope or
                        r.get("guarded", []) != grants or sha(target.read_bytes()) != artifact):
                    raise AssertionError((name, r))
            elif target.exists() or any(k in r for k in ("total_proven", "proof_scope", "guarded", "output")):
                raise AssertionError((name, r))

    def probe(body, effects="io.out", args="I"):
        return f"!bf2 probe\nfn f({args})->I eff({effects}):{body}\n".encode()

    def emit(expr):
        return '(let ((_ (emit "x"))) ' + expr + ')'

    wrong = "1" * 64
    for bit, node, artifact in (
        ("true", "0d342a444ddf0b51792cc3b9ff148d1c7025c05192425f8301d0ecf3741033f3",
         "7dfc0a3e1bd1a9a7f1e6465b2eb5686ffc8afe4a15a91aa9bc6a40e04b817190"),
        ("false", "fdac36d4d7af19815c67bcd1c51180d6eb4a4cdc1a58eb37623c32e904234afe",
         "83fd8e7ae5d38889c8626d6d2a823cf7cec5f144025f6ade8b9cce8bb2373c2b"),
    ):
        src = probe(emit(f"(if {bit} $0 $0)"))
        check("allow-" + bit, src, [("io.out", node)], artifact=artifact)
        check("deny-" + bit, src, [("io.out", wrong)], [("f", "io.out", node)])

    zero = [("f", "zero divisor", "(sdiv_or 1 0 0)")]
    check("lazy", probe(emit("(if true 7 (/ 1 0))")),
          artifact="b2fdfa3d1029675f3cb424ff37122e3678624f0f268aa0b7527965d29b1edf34")
    check("eager", probe(emit("(sel true 7 (/ 1 0))")), errors=zero)
    check("dynamic", probe(emit("(if $1 (/ 1 0) 7)"), args="I B"), errors=zero)
    check("before", probe("(let ((x (neg $0)) (_ (emit 1))) (if true x x))"),
          errors=[("f", "overflow", "(ssub 0 $0)")])
    check("after", probe(emit("(neg (if true $0 $0))")),
          errors=[("f", "overflow", "use (ssub 0 X) instead of (neg X)")])
    check("hidden-type", probe('(if true $0 (let ((_ (emit "oops"))) true))'), errors=[("f", "E_TYPE", "")])
    check("hidden-write", probe('(if true $0 (let ((_ (fs_remove "a"))) $0))', "fs.write"),
          [("fs.write", wrong)], [("f", "fs.write", "9b589f577eb4497d0c885baf168074212cb5cb126a2030dae90d616319d81713")])

    def repeated(tail):
        body = ('(let ((x (if true $0 $0)) (y (if false x x)) (z (if true y y)) '
                '(w (match (fs_remove "a") ((_) 1) ((b) 2))) (q (match (fs_rename "b" "c") ((_) 3) ((b) 4)))) ')
        return probe(emit(body + tail + ")"), "io.out fs.write")

    def both(node):
        return [("io.out", node), ("fs.write", node)]

    # Both ran out of paths until the prover judged sums of cases. The first never traps. The second traps for the smallest number, and that is what
    # has to be reported, not that there were too many paths.
    check("preserve-fix", repeated("(sadd (sadd w q) z)"),
          both("f727252e6992888ab327f7f5dd3d37034f868cfea5b5a128f24ccf409b13ace2"),
          artifact="3c4a8e3c6007c4abea228681ab716cf9b4990c05ace0e86f4ec91e54a2106df5")
    denied = "c70ed6f88b30b2f7fc77c9ddc46860340ffc9b744dc152e91b5bfe60034d26e4"
    check("preserve-obligation", repeated("(neg z)"), both(wrong),
          [("f", "overflow", "use (ssub 0 X) instead of (neg X)"), ("f", "io.out", denied), ("f", "fs.write", denied)])
    check("safe", repeated("z"), both("c3ea3e3b9702d8f24d0fbba32aca819190aa1dbbf528665f8030ec9fcf45fe74"),
          artifact="f64fbdaf43e474a5c79e9dce7732cfed6193770de838505e201a3cc5866b0231")

    # Clock and random values lead to many optional string results. Keep the
    # original proof request and the independently compiled successful function.
    seed = "d1fa5b35db/180"
    fns = engines.functions(engines.Chance(seed).calls)
    def tag_source(names):
        return ("!bf2 proofs\n" + "\n".join(engines.declare(f) for f in fns if f.name in names) + "\n").encode()
    source = tag_source({"f0", "f1", "f2", "f3", "f4", "f8", "f10", "f11", "f12", "f13"})
    if sha(source) != "d20c46cdbc1876fa4714f04b87a4105834e774929047841ae56fec944ff6d886":
        raise AssertionError((seed, sha(source)))
    check(seed, source, errors=[("f2", "E_COUNTEREXAMPLE", "")] * 2 + [
        ("f12", "E_COUNTEREXAMPLE", ""), ("f13", "E_TOTAL_UNPROVEN", ""), ("f11", "overflow", "use ssub instead of -")], seconds=60)
    check("fresh-tags", tag_source({"f1"}), artifact="e8ee85d3101b3d05cc0d64f780108286bf082e9a21d3259a0dc80fc8e937ec75")
    # An unused answer cannot hide a trap. A used tag must retain both outcomes.
    option = '(str_slice "q" 0 (clock_now))'
    for ident, tail in (
            ("unused", f"(let ((x {option})) (/ 7 $0))"),
            ("none", f"(match {option} ((_) (/ 7 $0)) ((s) 1))"),
            ("some", f"(match {option} ((_) 1) ((s) (/ 7 $0)))")):
        check("tag-" + ident, probe(tail, "clock"), errors=[("f", "zero divisor", "(sdiv_or 7 $0 0)")])

    # Only the deterministic generator from engines.permitted. Freeze the actual
    # input and grants independently of any answer from the guest under test.
    seed = "8ef3ec9230/38"
    fns = engines.functions(engines.Acts(seed).calls)
    selected = [f for f in fns if all(engines.forks(g) <= 8 for g in engines.functions([(f, ())]))]
    source = ("\n".join(["!bf2 guards", *map(engines.declare, selected)]) + "\n").encode()
    if sha(source) != "7b48c82a0d834ce50b684c4366468102e7c3e10cd37d3d27f4cbc0808e1eb042":
        raise AssertionError((seed, sha(source)))
    read = "cc8c4e7526699e651fd5962937c4a301fc29275baa371069a05496f023c26405"
    guards = [("fs.read", read), ("fs.write", "5cfe7792265b5627eeb8c65f51cbcc1cfdf724d2ac75f8771687b330bd803778"),
              ("io.out", "541b0fc313ed3f160b94983ee47fe9718be9fbcf71aa6f3c21ee97b66ccc27cf"), ("io.out", read)]
    f0 = "adadb0c70dde14d0ab1c76267126a47062f3a5fd84ea05bdd0187a169efc394f"
    f3 = "0301e5ad88d5f9fd64cd228d567abd1f0849ed5dc35a2c333ee62430ad200f86"
    check(seed, source, guards, [("f2", "overflow", "(ssub 0 $7)"), ("f3", "overflow", "(ssub 0 $1)"),
                                 ("f0", "path budget", "move some of them into a function with a postcondition"), ("f0", "fs.write", f0),
                                 ("f0", "io.out", f0), ("f3", "io.out", f3)], seconds=599)


if __name__ == "__main__":
    _, cli_path, bf_path = sys.argv
    replay(Path(cli_path).resolve(strict=True), Path(bf_path).resolve(strict=True))
