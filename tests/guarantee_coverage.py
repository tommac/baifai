"""Guest acceptance test for the frozen library, not a deployment checker.

Run with CLI GUEST. --before FILE --before-sha256 DIGEST compares a previous
report supplied by the operator. Never load a report as evidence of a proof.
"""
import argparse
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

from guarantees import digest, require, scope

ROOT = Path(__file__).resolve().parents[1]
PIN = "cfab56eeafc111b015b2d8e80886091bd0fc319e"
INDEX = "78dfc92e3f63cb98c35b480f7a4e5dccac0739379905929bb85c880cd2164770"
MANIFEST = "b97fb31d7e7a752c9447e1e25659184fdb965adf19d46ca1d5411a21b1ca392e"
# Each JSON line is [path, program_id, source_sha256, [[alias, node_id, eligibility], ...]].
# All non-test alias bindings count, including helpers. A pure function with only
# i64 inputs (possibly none) returning i64 is eligible regardless of its verdict.


def frozen():
    index = ROOT / "tests/library.txt"
    entries = ROOT / "tests/guarantees/library-entries.jsonl"
    require(digest(index) == INDEX and digest(entries) == MANIFEST, "changed library or entry manifest")
    pin, *lines = index.read_text().splitlines()
    rows = [json.loads(line) for line in entries.read_text().splitlines()]
    require(pin == PIN and len(lines) == len(rows) == 1105, "wrong library revision or count")
    require([row[:2] for row in rows] == [line.split()[:2] for line in lines], "program mismatch")
    return rows, {line.split()[0] for line in lines if line.endswith(" proven")}


def unpack(rows, root):
    repo = os.environ.get("BAIFAI_LIBRARY_REPO") or next(
        (p / "baifai-library" for p in ROOT.parents if (p / "baifai-library/.git").exists()), None)
    require(repo, "set BAIFAI_LIBRARY_REPO to the baifai-library Git checkout")
    data = subprocess.check_output(["git", "--no-replace-objects", "-C", repo, "archive",
                                    "--format=tar", PIN, "--", "0*", "1*"])
    expected = {path: sha for path, _, sha, _ in rows}
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for item in archive:
            if item.isdir():
                continue
            require(item.isfile() and item.name in expected, ("unexpected library file", item.name))
            buf = archive.extractfile(item).read()
            require(hashlib.sha256(buf).hexdigest() == expected.pop(item.name), item.name)
            dest = root / item.name
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(buf)
    require(not expected, ("missing library files", sorted(expected)))


def profile(fn):
    if fn["eff"]:
        return "effects"
    if fn["out"] != "i64" or any(v != "i64" for v in fn["in"]):
        return "signature"
    return "eligible"


def first_missing(entry, nodes, blockers):
    """Nearest named blocker in the call graph. Cycles count once."""
    todo, seen = deque([entry]), set()
    while todo:
        key = todo.popleft()
        if key in seen:
            continue
        seen.add(key)
        if key in blockers:
            return {"node_id": key, "aliases": nodes[key]["aliases"], "reason": blockers[key]}
        todo.extend(sorted(nodes[key]["dependencies"]))
    return None


def exercise(cli, guest, guest_id, root, row):
    path, pid, source_sha, aliases = row
    src = root / path
    image = src.with_suffix(".bf")

    def run(command, *args, may_fail=False):
        p = subprocess.run([cli, command, *args, "--json", "--full"], cwd=root,
                           env={**os.environ, "BAIFAI_COMPILER": str(guest)},
                           timeout=120, text=True, stdout=subprocess.PIPE)
        reply = json.loads(p.stdout)
        require(p.returncode == 0 or (may_fail and p.returncode == 1 and reply.get("success") is False),
                (path, command, reply))
        require(not reply.get("omitted") and not any("overruled_proof" in (d.get("details") or {})
                for d in reply.get("diagnostics", [])), (path, command, "missing data or false proof"))
        return reply

    build = run("build-total", src, image, may_fail=True)
    strict = build["success"]
    if strict:
        require(build["total_proven"] and build["proof_scope"] == scope(image, guest), path)
        gate = "proven"
    else:
        gate = build["diagnostics"][0]["code"]
        require(gate in ("E_TOTAL_UNPROVEN", "E_COUNTEREXAMPLE") and not image.exists()
                and "proof_scope" not in build, (path, build))
        # No strict receipt for this module. A successful ordinary build gives only test evidence.
        refused = build["diagnostics"][0]
        build = run("assemble", src, image)
        require("proof_scope" not in build and build["guest"]["sha256"] == digest(image), path)

    guest_build = build["guest"]
    require(guest_build["cross_checked"] and guest_build["compiler_sha256"] == guest_id
            and guest_build["program_id"] == build["program_id"] == pid, path)
    module = run("inspect", image)
    graph = run("graph", image)
    require(module["program_id"] == graph["program_id"] == pid and not graph["partial"], path)
    decls = {n["node_id"]: n for n in module["declarations"]}
    nodes = {n["node_id"]: n for n in graph["nodes"]}
    require(nodes.keys() == decls.keys() and graph["aliases"] ==
            {a: key[1:] for a, key in module["aliases"].items()}, path)
    found = [[a, key, profile(decls[key])] for a, key in sorted(graph["aliases"].items())
             if decls[key]["k"] == "fn"]
    require(aliases == found, (path, "entry or eligibility changed", found))
    require(all(set(n["eff"]) <= {"io.out"} for n in decls.values()), path)
    tests = run("run", image, "--allow-io")
    require(tests["success"] and tests["program_id"] == pid and tests["tests"]
            and all(t["status"] == "passed" for t in tests["tests"]), (path, tests))
    blockers = {k: "effects" for k, n in decls.items() if n["eff"]}
    if strict:
        reports = build["verification"]
        pure = {k for k, n in decls.items() if n["k"] == "fn" and not n["eff"]}
        require({r["node_id"] for r in reports} == pure and len(reports) == len(pure)
                and all(r["certificate"]["status"] == "proven" for r in reports),
                (path, "missing or inconsistent function verdicts"))
    else:
        refused_id = refused.get("node_id") or graph["aliases"][refused["alias"]]
        require(refused_id in nodes, (path, refused))
        blockers[refused_id] = gate
    entries = []
    for name, key, eligible in aliases:
        missing = first_missing(key, nodes, blockers)
        blocker = missing or ({"reason": "module_refused", "module_gate": gate, "node_id": refused_id,
                               "aliases": nodes[refused_id]["aliases"]} if not strict
                              else {"reason": "vm_refinement"})
        entries.append(dict(alias=name, node_id=key, profile=eligible,
                            strict_proven=strict and not missing, first_missing=blocker,
                            result_contract="post" in decls[key], vm_refinement="unproven",
                            native_refinement="unproven"))
    return dict(path=path, source_sha256=source_sha, program_id=pid, artifact_sha256=digest(image),
                module_gate=gate, vm_tests=len(tests["tests"]), entries=entries)


def summarize(programs):
    rows = [e for p in programs for e in p["entries"]]
    eligible = [e for e in rows if e["profile"] == "eligible"]
    require((len(rows), len(eligible)) == (2860, 732), "changed coverage denominators")

    def count(entries):
        # No concrete VM or native refinement proof is checked in this harness.
        return dict(entries=len(entries), with_postcondition=sum(e["result_contract"] for e in entries),
                    strict_proven=sum(e["strict_proven"] for e in entries),
                    first_missing=Counter(e["first_missing"]["reason"] for e in entries),
                    vm_complete=0, native_complete=0)

    return dict(programs=len(programs), module_gate=Counter(p["module_gate"] for p in programs),
                vm_tests=sum(p["vm_tests"] for p in programs), profile=Counter(e["profile"] for e in rows),
                all=count(rows), eligible=count(eligible))


def compare(before, expected, programs):
    raw = before.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "untrusted previous report")
    old = json.loads(raw)
    require(old["manifest_sha256"] == MANIFEST and old["revision"] == PIN, "different library edition")
    previous = old["programs"]
    require(len(previous) == len(programs) and old["summary"] == summarize(previous), "incomplete baseline")
    changes = []
    for a, b in zip(previous, programs):
        require(all(a[k] == b[k] for k in ("path", "source_sha256", "program_id"))
                and len(a["entries"]) == len(b["entries"]), "changed base program")
        for x, y in zip(a["entries"], b["entries"]):
            require(all(x[k] == y[k] for k in ("alias", "node_id", "profile", "result_contract")),
                    "changed base entry")
            if x != y:
                changes.append(dict(path=a["path"], alias=x["alias"], before=x, after=y))
    return dict(before_sha256=expected, before_summary=old["summary"], entries=changes)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("cli", type=Path)
    args.add_argument("guest", type=Path)
    args.add_argument("--output", type=Path, default=ROOT / "target/guarantee-coverage.json")
    args.add_argument("--before", type=Path)
    args.add_argument("--before-sha256")
    opts = args.parse_args()
    if bool(opts.before) != bool(opts.before_sha256):
        args.error("supply both --before FILE and --before-sha256 DIGEST")
    if opts.before and opts.before.resolve() == opts.output.resolve():
        args.error("preserve the previous report at a separate path")
    cli, guest = opts.cli.resolve(), opts.guest.resolve()
    hashes = digest(cli), digest(guest)
    rows, required = frozen()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        unpack(rows, root)
        with ThreadPoolExecutor(6) as pool:
            programs = list(pool.map(lambda r: exercise(cli, guest, hashes[1], root, r), rows))
    require(hashes == (digest(cli), digest(guest)), "toolchain changed during replay")
    summary = summarize(programs)
    report = dict(revision=PIN, manifest_sha256=MANIFEST, cli_sha256=hashes[0], guest_sha256=hashes[1],
                  harness_sha256=digest(Path(__file__)), summary=summary, programs=programs)
    if opts.before:
        report["changes"] = compare(opts.before, opts.before_sha256, programs)
    losses = [p["path"] for p in programs if p["path"] in required and p["module_gate"] != "proven"]
    opts.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=opts.output.parent, delete=False) as handle:
        json.dump(report, handle, sort_keys=True, separators=(",", ":"))
        handle.write("\n")
    Path(handle.name).replace(opts.output)
    print(json.dumps(dict(report=str(opts.output), sha256=digest(opts.output), summary=summary,
                          changed_entries=len(report["changes"]["entries"]) if opts.before else None,
                          lost_module_proofs=losses)))
    require(not losses, "previously strict modules lost proof")


if __name__ == "__main__":
    main()
