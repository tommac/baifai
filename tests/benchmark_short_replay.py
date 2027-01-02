#!/usr/bin/env python3
"""Check the 88 frozen BAIFAI final submissions using the standalone short interpreter.

No model calls, Python oracle execution or typed/untyped fallback. The old grader's
frozen text normalization and expected answers are used; the runtime is not the
old checkout tool. Fail closed on changed fixtures or incomplete execution.
"""
import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "benchmark_short_fixtures.json"
MANIFEST_SHA256 = "1f43751ac9d922be1f4e44da4a761361c05a574c9fc1149d07e5707cfdba802e"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pinned(root):
    if digest(MANIFEST) != MANIFEST_SHA256:
        raise ValueError("archived manifest differs from the approved fixture pin")
    manifest = json.loads(MANIFEST.read_bytes())
    for name, want in manifest.items():
        path = root / name
        if not path.is_file() or digest(path) != want:
            raise ValueError(f"changed or missing archived fixture: {name}")
    return manifest


def helpers(root):
    """Reuse only the frozen pure grading helpers, without loading model tools."""
    env = {"ast": ast, "json": json, "re": re}
    short = root / "bench/complex/short"
    def definitions(file, names, namespace):
        # The pinned source has unrelated Python 3.12 syntax. Parse only the
        # exact top-level functions used by this replay, not imported modules.
        source = (short / file).read_text()
        for name in names:
            match = re.search(r"^def " + name + r"\(.*?(?=^\S|\Z)", source, re.M | re.S)
            if not match:
                raise ValueError("missing frozen grader helper: " + name)
            tree = ast.parse(match.group())
            if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef) or tree.body[0].name != name:
                raise ValueError("unexpected frozen grader definition")
            exec(compile(tree, file, "exec"), namespace)
    definitions("b.py", {"as_line", "value"}, env)
    definitions("trial.py", {"call", "plain", "spelled", "wrong"}, env)
    change = {"ast": ast}
    definitions("change.py", {"wrong"}, change)
    return env, change


def complete(printed, calls):
    visible = [l for l in printed.splitlines() if not re.match(r"line \d+: |\d+ of \d+ tests pass$", l)]
    return bool(calls) and len(visible) >= len(calls)



def replay(root, cli, output):
    if complete("", ["a()"]) or complete("1", ["a()", "b()"]):
        raise ValueError("missing-output control unexpectedly passed")
    manifest = pinned(root)
    env, change = helpers(root)
    short = root / "bench/complex/short"
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    def report(path, calls):
        combined = path.with_name("run.b")
        combined.write_text(path.read_text().rstrip("\n") + "\n" + "".join(map(env["as_line"], calls)))
        home = path.parent / "home"
        home.mkdir()
        before = combined.read_bytes()
        proc = subprocess.run([cli, combined], cwd=path.parent, text=True, capture_output=True, timeout=60,
                              stdin=subprocess.DEVNULL, env={"HOME": str(home), "PATH": "", "LC_ALL": "C"})
        if combined.read_bytes() != before or list(home.iterdir()) or {p.name for p in path.parent.iterdir()} != {"answer.b", "run.b", "home"}:
            raise ValueError("interpreter changed its input or wrote unexpected files")
        (path.parent / "stdout.txt").write_text(proc.stdout)
        (path.parent / "stderr.txt").write_text(proc.stderr)
        if proc.returncode != 0 or proc.stderr:
            raise ValueError(f"interpreter refusal: {proc.returncode}: {proc.stderr[:400]}")
        return proc.stdout.rstrip("\n")
    env["report"] = report
    change["t"] = SimpleNamespace(report=report, call=env["call"], value=env["value"], plain=env["plain"], re=re)
    for file in manifest:
        group = Path(file).parent.name
        if group not in ("v1-change", "v1-write"):
            continue
        d = json.loads((root / file).read_bytes())
        if d["arm"] != "short":
            raise ValueError("unexpected benchmark arm")
        work = output / group / Path(file).stem
        work.mkdir(parents=True)
        path = work / "answer.b"
        path.write_text(d["final"])
        try:
            if group == "v1-change":
                name, index = re.fullmatch(r"(.*?)(\d+)", d["task"]).groups()
                c = json.loads((short / "modules" / f"{name}.json").read_bytes())["changes"][int(index)]
                want = {"calls": c["calls"], "answers": [["fails", ""] if g[0] == "!" else ["ok", g] for g in c["answers"]]}
                error = change["wrong"]("short", path, want)
            else:
                want = json.loads((short / "tasks" / f"{d['task']}.json").read_bytes())
                error = env["wrong"]("short", path, want)
            # The historic grader could treat an empty string as a success.
            # Require every expected observation in addition to its verdict.
            printed = (work / "stdout.txt").read_text().rstrip("\n")
            if not complete(printed, want["calls"]):
                error = "incomplete output"
        except (ValueError, OSError, subprocess.SubprocessError, IndexError, SyntaxError) as exc:
            error = str(exc) or type(exc).__name__
        rows.append({"file": file, "group": group, "archived_passed": d["passed"],
                     "passed": not error, "error": error})
    summary = {g: {"total": sum(x["group"] == g for x in rows),
                   "historically_passed": sum(x["group"] == g and x["archived_passed"] for x in rows),
                   "passed": sum(x["group"] == g and x["passed"] for x in rows)}
               for g in ("v1-change", "v1-write")}
    result = {"arm": "BAIFAI", "mode": "standalone untyped interpreter; tested, not proven",
              "cli_sha256": digest(cli), "manifest_sha256": digest(MANIFEST),
              "summary": summary, "rows": rows}
    (output / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(summary))
    if summary != {"v1-change": {"total": 56, "historically_passed": 42, "passed": 56},
                   "v1-write": {"total": 32, "historically_passed": 32, "passed": 32}}:
        raise SystemExit("frozen larger-program regression")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cli", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--fixtures", type=Path, default=HERE.parent)
    p.add_argument("--cli-sha256", required=True, help="approved release or freshly built CLI digest")
    a = p.parse_args()
    if digest(a.cli) != a.cli_sha256:
        raise SystemExit("CLI digest disagrees with approved input")
    replay(a.fixtures.resolve(), a.cli.resolve(), a.output.resolve())


if __name__ == "__main__":
    main()
