"""Require the original truth value, failure and argument order from each short entry point."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def check(command):
    command = Path(command).resolve()
    # Label, function body, right assertion, wrong assertion, reason types may decline.
    cases = [
        ("boolean", "return True", "== True", "== False", ""),
        ("numeric", "return True", "== 1", "== 2", ""),
        ("reverse", "return False", "== False", "== True", ""),
        ("nested lookup", "return {1:2}.get(1, {1:3}.get(1, 1//0))", 'fails "division by zero"', "== 2", ""),
        ("found", "return {1:2}.get(1, 6)", "== 2", "== 6", ""),
        ("missing", "return {1:2}.get(5, 6)", "== 6", "== 2", ""),
        ("next default", "return next((x for x in [2,3]), 1//0)", 'fails "division by zero"', "== 2", ""),
        ("next empty", "return next((x for x in [2] if x > 2), 9)", "== 9", "== 2", ""),
        ("next filtered", "return next((w for w in ['a','cd'] if len(w) == 2), 'none')", "== 'cd'", "== 'a'", ""),
    ]
    for method in ("get", "pop", "setdefault"):
        body = "m = {}\n    m[1] = (2,3)\n    return m." + method + "(1,(1//0,2))"
        cases.append((method, body, 'fails "division by zero"', "== (2,3)", ""))
    for label, expr, right in [
        ("first only", "next(10 // x for x in [2,0])", "== 5"),
        ("with default", "next((10 // x for x in [2,0]), 9)", "== 5"),
        ("filter", "next((x for x in [2,0] if 10 // x), 9)", "== 2"),
        ("any", "any(10 // x for x in [2,0])", "== True"),
        ("all", "all(1 // x for x in [2,0])", "== False"),
        ("default first", "next((1 // 0 for x in [2]), [1][2])", 'fails "index"'),
    ]:
        cases.append((label, "return " + expr, right, 'fails "division by zero"', "generator"))
    cases.append(("reuse", "", "== [2,3]", "== [2,2]", "generator"))
    with tempfile.TemporaryDirectory() as directory:
        def run(*args):
            return subprocess.run([command, *args], input=b"", cwd=directory, capture_output=True,
                                  env={"HOME": directory, "PATH": "", "LC_ALL": "C"}, timeout=40)

        f = Path(directory, "entry.b")
        image = Path(directory, "image.bf")
        for label, body, right, wrong, reason in cases:
            for good, assertion in ((True, right), (False, wrong)):
                src = f"def f():\n    {body}\n? f() {assertion}\n"
                if label == "reuse":
                    src = f"f()\n  g = (x for x in [2,3])\n  [next(g,9),next(g,9)]\n? f() {assertion}\n"
                data = src.encode()
                f.write_bytes(data)
                plain = run(f.name)
                if plain.returncode != int(not good) or f.read_bytes() != data:
                    raise AssertionError((label, src, plain))
                for args in [("check", f.name)] + ([] if good else [("compile", f.name, image.name)]):
                    p = run(*args, "--json")
                    r = json.loads(p.stdout)
                    if (p.stderr or r["source_sha256"] != hashlib.sha256(data).hexdigest() or
                            image.exists() or f.read_bytes() != data):
                        raise AssertionError((label, src, p))
                    # A wrong assertion always fails. A correct one can be refused only
                    # for the identified generator boundary, and never credited then.
                    if good and p.returncode == 0:
                        if (not r["success"] or not r["artifact_sha256"] or
                                r["written"] != {"status": "passed", "assertions": 1} or
                                r["exploration"]["status"] != "complete"):
                            raise AssertionError((label, assertion, r))
                        continue
                    if (p.returncode != 1 or r["success"] or r["status"] != "failed" or
                            r["artifact_sha256"] or r["exploration"]["status"] != "not_run"):
                        raise AssertionError((label, assertion, r))
                    fault = r["diagnostics"][0]
                    if fault["code"] == "E_SHORT_LOWER":
                        if not reason or reason not in fault["message"] or r["written"]["status"] != "not_run":
                            raise AssertionError((label, assertion, r))
                    elif good or fault["code"] != "E_SHORT_TEST" or r["written"] != {"status": "failed", "assertions": 1}:
                        raise AssertionError((label, assertion, r))
    print(f"{len(cases)} paired verdicts, argument and generator checks")
