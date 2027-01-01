"""Only count compiler functions proved afresh with all their original callees.

A missing diagnostic is not a proof. Start with the observed strict refusals,
exclude their transitive callers and build the remaining closed set in one test
module. Every selected node must have its original body and a fresh proof.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require, scope

# Compact imports can include the prefix built-ins. Verify their certificates
# too, but never count these extra functions towards compiler coverage.
GENERATED = {"__bf2p_" + name for name in ("smul", "sadd", "ssub", "clamp", "smod", "sdiv", "byte")}


def same(x, y):
    return json.dumps(x, sort_keys=True) == json.dumps(y, sort_keys=True)


def partition(module, outstanding):
    fns = [n for n in module["declarations"] if n["k"] == "fn"]
    original = {fn["bind"]: fn for fn in fns}
    names = {"#" + fn["node_id"]: fn["bind"] for fn in fns}
    require(len(names) == len(original) == len(fns) > 0 and not GENERATED.intersection(original)
            and all(module["aliases"][name] == node for node, name in names.items())
            and outstanding.keys() <= original.keys() and module["partial"] is False, "inconsistent compiler inventory")
    deps = {name: set() for name in original}
    loops = set()
    for name, fn in original.items():
        for region in ("body", "pre", "post", "dec"):
            for block in fn.get(region, {}).get("b", []):
                if block.get("loop"):
                    loops.add(name)
                for inst in block["i"]:
                    if inst[1] == "call":
                        # Calls in a mutually recursive group use @alias.
                        target = inst[2]
                        if target.startswith("@"):
                            target = module["aliases"][target[1:]]
                        deps[name].add(names[target])
                    elif inst[1] != "call_self":
                        require("call" not in inst[1], ("review call dependencies", name, inst))
    blocked = set(outstanding)
    while True:
        callers = {n for n, uses in deps.items() if uses & blocked} - blocked
        if not callers:
            break
        blocked.update(callers)
    eligible = {name: fn for name, fn in original.items() if name not in blocked}
    require(eligible and all(deps[n] <= eligible.keys() for n in eligible), "no closed compiler subset")
    blocked_by = {n: sorted(deps[n] & blocked) for n in sorted(blocked - outstanding.keys())}
    return eligible, blocked_by, loops


def check_closure(cli, guest, root, module, lean, baseline, linked=None):
    linked = linked or guest
    outstanding = baseline["strict_open"]
    selected, blocked_by, loops = partition(module, outstanding)
    src, raw, image = (root / ("compiler-closure" + ext) for ext in (".bfc", ".raw.bf", ".bf"))
    imports = " ".join("@" + name for name in sorted(selected))
    src.write_text(f'!bf2 closure\n!use "rebuilt.bf" ({imports})\n')
    inputs = [cli, guest, src, Path(__file__), linked]
    hashes = [digest(p) for p in inputs]

    def run(*args):
        done = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=120)
        reply = json.loads(done.stdout)
        require(done.returncode == 0 and not reply.get("omitted") and not reply.get("diagnostics"),
                (args, str(reply)[:800]))
        return reply

    assembled = run("assemble", src, raw, "--link", linked)
    built = run("build-total", src, image, "--link", linked)
    plain = run("inspect", raw)
    certified = run("inspect", image)
    compilation = built["guest"]
    require(assembled["success"] and assembled["total_proven"] is False
            and built["success"] and built["total_proven"] is True and built["proof_scope"] == scope(image, guest)
            and compilation == assembled["guest"] and compilation["success"] and compilation["cross_checked"]
            and compilation["compiler_sha256"] == hashes[1] and compilation["sha256"] == digest(raw)
            and compilation["bf_bytes"] == raw.stat().st_size and not compilation["partial"]
            and compilation["program_id"] == assembled["program_id"] == built["program_id"]
            == plain["program_id"] == certified["program_id"] and not plain["partial"],
            "missing or stale compiler subset proof")
    fns = {fn["bind"]: fn for fn in plain["declarations"]}
    require(len(fns) == len(plain["declarations"]) == len(plain["aliases"]) == compilation["nodes"]
            == assembled["nodes"] == built["nodes"] and fns.keys() - selected.keys() <= GENERATED
            and all(name in fns and same(fns[name], fn) for name, fn in selected.items())
            and all(fn["k"] == "fn" and "cert" not in fn and plain["aliases"][name] == "#" + fn["node_id"]
                    for name, fn in fns.items()), "changed or missing compiler function in the proof module")

    def verify(reports):
        rows = {r["alias"]: r for r in reports}
        require(len(reports) == len(rows) == len(fns) and rows.keys() == fns.keys(),
                "compiler subset proof absent, repeated or misplaced")
        stripped = deepcopy(certified)
        for fn in stripped["declarations"]:
            report = rows[fn["bind"]]
            proof = report["certificate"]
            require(proof["status"] == "proven" and proof["solver"]
                    and report["node_id"] == fn["node_id"]
                    and same(fn.pop("cert"), dict(proof, status="claimed", verdict="proven")),
                    ("missing fresh strict proof", fn["bind"]))
        require(same(stripped, plain), "certificate changed the underlying compiler subset")

    reports = built["verification"]
    verify(reports)
    # The module remains unchanged and carries a stored claim. Neither that
    # claim nor a second copy of another proof can substitute for the lost one.
    lost = next(i for i, r in enumerate(reports) if r["alias"] in selected)
    for change in ("downgrade", "duplicate"):
        bad = deepcopy(reports)
        if change == "downgrade":
            bad[lost]["certificate"]["status"] = "bounded_pass"
        else:
            bad[lost] = bad[(lost + 1) % len(bad)]
        try:
            verify(bad)
        except AssertionError:
            continue
        raise AssertionError(("accepted a lost compiler proof", change))
    require([digest(p) for p in inputs] == hashes, "compiler proof input changed")
    return dict(program_id=built["program_id"], proof_scope=built["proof_scope"], cli_sha256=hashes[0],
                imports_sha256=hashes[2], harness_sha256=hashes[3], raw_sha256=compilation["sha256"],
                compiler_functions=len(selected) + len(blocked_by) + len(outstanding),
                strict_proven=len(selected), proved_functions=sorted(selected),
                declared_results=sorted(n for n in selected if "post" in selected[n]),
                strict_open=outstanding, callers_blocked_by=blocked_by,
                loop_functions=len(loops), loops_proven=sorted(loops & selected.keys()),
                loops_directly_open=sorted(loops & outstanding.keys()), loops_blocked=sorted(loops & blocked_by.keys()),
                excluded_generated_helpers=len(fns) - len(selected), rejected_controls=["downgrade", "duplicate"])
