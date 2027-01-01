"""Run both loaded postconditions on the projected guest VM control flow."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import guarantee_loaded as witness
import vm_loader
import vm_transition as core
from guarantees import require, digest

EXTRA = {
    "vm_invoke_body": [38, 40, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51],
    "vm_set_cdepth": [0],
    "vm_eval_region": [0, 2, 4, 8, 9, 10, 11],
    "vm_read_opds_loop": range(4),
    "vm_eval_one_block": [*core.FRAGMENT["vm_eval_one_block"], 46, 49, 50],
    "vm_try_fast_inst": [*core.FRAGMENT["vm_try_fast_inst"], 3, 67, 77, 80, 81],
    "fast_read_opd": [*core.FRAGMENT["fast_read_opd"], 11, 12, 13, 14, 15],
    "vm_fast_budget": [*core.FRAGMENT["vm_fast_budget"], 3],
    "vm_add_steps": [*core.FRAGMENT["vm_add_steps"], 3],
}

PROOF = Path(__file__).with_suffix(".lean")
CLAIMS = ("targetGraph", "checkerGraph", "checkerCosts", "equivalentArms",
          "wrongTargetGraph", "wrongRuleGraph", "stepRange", "choose", "admit", "changed")


def replay(run, root, program_id):
    queries = [dict(id=0, method="load", params=dict(path=str(root / "vm.bf")))]
    expected = []

    def add(name, xs, steps, result, prefix=""):
        entry = witness.PIN[name][0]
        data = (root / (prefix + name + ".bf")).read_bytes()
        params = dict(alias="eval_export", args=[dict(bytes=data.hex()), dict(str=entry),
                      dict(str=json.dumps(xs)), dict(bool=False), dict(bool=False),
                      dict(i64=3 if name == "sentinel" else 9), dict(i64=1000)])
        queries.append(dict(id=len(queries), method="call_export", params=params))
        expected.append((entry, result, steps, 6 if name == "sentinel" else 12, bool(prefix)))

    for x, f in [(-1, 10), (witness.LOW, 0), (-1, witness.HIGH), (0, witness.LOW), (-1, -1)]:
        add("sentinel", [x, f], 3, f if x == -1 else x)
    add("checker", [0, -1, 1, 0], 9, 1)
    for j in range(4):
        args = [0, -1, 1, 0]
        args[j] = witness.LOW
        add("checker", args, 3 + 2*j, 0)
    add("sentinel", [-1, 10], 3, 10, "post-")
    add("checker", [0, -1, 1, 0], 9, 1, "post-")
    add("sentinel", [-1, 1], 3, -1, "wrong-")
    add("checker", [1, -1, 1, 1], 3, 1, "wrong-")

    data = "".join(json.dumps(q) + "\n" for q in queries)
    rows = [json.loads(line) for line in run("serve", data=data).splitlines()]
    require(witness.same([r["id"] for r in rows], list(range(len(queries))))
            and all(r["ok"] is True and not r.get("omitted") and not r["result"].get("omitted") for r in rows)
            and rows[0]["result"]["program_id"] == program_id
            and rows[0]["result"]["total_proven"] is False, "unexpected VM post replay")
    for row, (entry, result, steps, contracts, fails) in zip(rows[1:], expected):
        v = row["result"]["value"]
        if fails:
            require(witness.same(v["tag"], 0), v)
            d = json.loads(v["val"])
            require(d["code"] == "E_POSTCONDITION" and d["severity"] == "error" and d["alias"] == entry
                    and d["coord"]["region"] == "post" and witness.same(d["details"]["result"], result), d)
        else:
            require(witness.same(v, dict(tag=1, val=dict(tuple=[str(result), "", steps, contracts]))), v)
    return len(expected)


def check(cli, guest, root, report):
    """Use only the fresh exercise root immediately after vm_loader and vm_transition."""
    vm = root / "vm.bf"
    files = [cli, guest, Path(__file__), PROOF, Path(core.__file__), vm, root / "Loaded.lean"]
    files.extend(root / (prefix + name + ".bf") for prefix in ("", "wrong-", "post-")
                 for name in ("sentinel", "checker"))
    files.extend(root / (name + suffix) for name in ("Loaded", "VMLoader", "VMTransition")
                 for suffix in (".lean", ".olean"))
    pins = [digest(f) for f in files]
    require(pins[:2] == [report["cli_sha256"], report["compiler_sha256"]]
            and pins[5] == report["vm"]["original_sha256"]
            and pins[6] == report["kernel"]["test_sha256"] and report["kernel"]["version"] == witness.VERSION
            and pins[7:11] == [report["images_sha256"][k] for k in
                              ("TARGET_BYTES", "RULE_BYTES", "BROKEN_TARGET", "BROKEN_RULE")]
            and pins[11:13] == [vm_loader.NEGATIVES[k][-1] for k in ("sentinel", "checker")],
            "changed VM post input")

    def run(*args, data=""):
        return subprocess.run([cli, *args], cwd=root, env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                              input=data, text=True, capture_output=True, check=True, timeout=120).stdout

    info = json.loads(run("inspect", vm, "--full", "--json"))
    program = json.loads(run("inspect", vm, "--source", "--full", "--json"))
    require(not info.get("omitted") and not program.get("omitted"), "incomplete VM post inspection")
    calls = replay(run, root, info["program_id"])
    name = root / "VMPost.lean"
    names = ["VMPost." + item for item in CLAIMS]
    source = PROOF.read_text()
    require(source.count("-- EXTRA") == 1, "missing post graph")
    source = source.replace("-- EXTRA", core.graph(program, extra=EXTRA))
    name.write_text(source + "".join("#print axioms " + claim + "\n" for claim in names))
    before = digest(name)
    p = subprocess.run(["lean", "+" + witness.VERSION, "-j1", "-R", root, "-o", "VMPost.olean", name],
                       cwd=root, text=True, env=dict(os.environ, LEAN_PATH=str(root)), timeout=360,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    require(p.returncode == 0 and "sorry" not in p.stdout, p.stdout[:1600])
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        p.stdout, re.M)
    require(sorted(n for n, _ in claims) == sorted(names), p.stdout)
    for claim, deps in claims:
        require(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"}, (claim, deps))
    require(pins == [digest(f) for f in files] and digest(name) == before, "changed input during post replay")
    return dict(harness_sha256=pins[2], template_sha256=pins[3], vm_sha256=pins[5], vm_calls=calls,
                kernel=dict(test_sha256=before, axioms=dict(claims), version=witness.VERSION),
                proven="two_loaded_result_contracts_vm_control_projection",
                vm_refinement="unproven", native_refinement="unproven")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        cli, guest, model = (Path(arg).resolve() for arg in sys.argv[1:])
        root = Path(tmp).resolve()
        report = witness.exercise(cli, guest, model, root)
        loader = vm_loader.check(cli, guest, root, report)
        transition = core.check(cli, guest, root, report)
        print(json.dumps(dict(loaded=report, loader=loader, transition=transition,
                              post=check(cli, guest, root, report)), sort_keys=True))
