"""Translate the inspected strict relay's finite SSA regions to Lean test equations."""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from guarantee_loaded import VERSION, digest, require
import tail_loaded

TEMPLATE = Path(__file__).with_suffix(".lean")
CLOCK = TEMPLATE.with_name("tail_clock.lean")
REGIONS = {"relay": ("pre", "dec", "body", "post"), "caller": ("pre", "body", "post")}


def equation(fn, region, blocks, name):
    """Inline acyclic jumps with their typed arguments. Calls remain dynamic."""
    body = region == "body"
    result_type = "W" if region == "dec" else "Bool"
    types = "(child : Call) " if body else ""
    types += "(x v result : W)" if region == "post" else "(x v : W)"
    ret = "Answer" if body else result_type + " × State"
    lines = [f"def {name} {types} (s : State) : {ret} :="]
    visited = set()
    charge = "step" if body else "contract"

    def walk(edge, env, stack, pad):
        idx, *params = edge
        require(type(idx) is int and 0 <= idx < len(blocks) and idx not in stack, edge)
        visited.add(idx)
        block = blocks[idx]
        require(set(block) == {"i", "p", "t"} and block["p"] == ["i64"] * len(params), block)
        scope = env.copy()

        def operand(a, ty="W"):
            if type(a) is int:
                require(ty == "W" and -(1 << 63) <= a < (1 << 63), a)
                return f"({a} : W)"
            require(a in scope and scope[a][1] == ty, (a, ty))
            return scope[a][0]

        args = [operand(a) for a in params]
        scope = {k: w for k, w in scope.items() if not k.startswith("^")}
        for j, val in enumerate(args):
            lines.append(pad + f"let p{idx}_{j} := {val}")
            scope[f"^{j}"] = (f"p{idx}_{j}", "W")
        for dest, op, *args in block["i"]:
            require(type(dest) is int and dest >= 0 and f"%{dest}" not in scope, dest)
            r, ty = f"r{dest}", "W"
            lines.append(pad + f"let s := {charge} s")
            if op in ("ge", "gt", "le", "lt", "eq"):
                a, b = map(operand, args)
                rel = {"ge": "≥", "gt": ">", "le": "≤", "lt": "<", "eq": "="}[op]
                lines.append(pad + f"let {r} := decide ({a} {rel} {b})")
                ty = "Bool"
            elif op == "copy":
                a, = args
                lines.append(pad + f"let {r} := {operand(a)}")
            elif op == "emit" and body:
                a, = args
                lines.append(pad + f"let s := emit s {operand(a)}")
                ty = "Unit"
            elif op in ("sub", "call", "call_self") and body:
                if op == "call":
                    target, *args = args
                    require(fn == "caller" and target == "@relay", target)
                if op == "call_self":
                    require(fn == "relay", fn)
                a, b = map(operand, args)
                expr = f"checkedSub {a} {b}" if op == "sub" else f"child {a} {b} s"
                pat = r if op == "sub" else f"({r}, s)"
                lines.extend([pad + f"match {expr} with", pad + "| none => none",
                              pad + f"| some {pat} =>"])
                pad += "  "
            else:
                raise AssertionError((op, args))
            scope[f"%{dest}"] = (r, ty)
        lines.append(pad + f"let s := {charge} s")
        term, *args = block["t"]
        if term == "ret":
            a, = args
            val = operand(a, "W" if body else result_type)
            lines.append(pad + ("some " if body else "") + f"({val}, s)")
        elif term == "jmp":
            edge, = args
            walk(edge, scope, stack + [idx], pad)
        elif term == "br":
            cond, yes, no = args
            lines.append(pad + f"if {operand(cond, 'Bool')} then")
            walk(yes, scope, stack + [idx], pad + "  ")
            lines.append(pad + "else")
            walk(no, scope, stack + [idx], pad + "  ")
        else:
            raise AssertionError(block)

    env = {"$0": ("x", "W"), "$1": ("v", "W")}
    if region == "post":
        env["$ret"] = ("result", "W")
    walk([0], env, [], "  ")
    require(visited == set(range(len(blocks))), blocks)
    return "\n".join(lines) + "\n"


def render(program):
    require(program["ir_version"] == 2 and program["name"] == "relay", program.keys())
    fns = {f["bind"]: f for f in program["declarations"]}
    require(len(program["declarations"]) == 3 and set(fns) == {"relay","caller","nested"}, fns.keys())
    eqs = []
    for fn, regions in REGIONS.items():
        f = fns[fn]
        require(set(f) == {"bind","in","out","eff","k",*regions} and f["k"] == "fn"
                and f["in"] == ["i64","i64"] and f["out"] == "i64" and f["eff"] == ["io.out"], f)
        for region in regions:
            require(set(f[region]) == {"b"}, region)
            eqs.append(equation(fn, region, f[region]["b"], fn + region.title()))
    template = TEMPLATE.read_text()
    require(template.count("-- REGIONS") == 1, "missing equations")
    return (CLOCK.read_text() + "\n" + tail_loaded.TEMPLATE.read_text() + "\n"
            + template.replace("-- REGIONS", "\n".join(eqs)))


NAMES = [fn + r.title() + "Exact" for fn, regions in REGIONS.items() for r in regions] + [
    "signed", "decrement", "nonnegative", "relayRunExact", "callerRunExact",
    "relayBridge", "callerBridge", "relayShallow", "callerShallow",
    "exactBoundary", "signedPrefix", "exactCharge"]


def controls(program, code):
    """Replace typed operands or instructions. Reuse the *same* region theorem."""
    changes = [
        ("relay", "pre", (0,"i",0,1), "gt"),
        ("relay", "dec", (0,"t",1), "$1"),
        ("relay", "post", (0,"i",0,3), "$0"),
        ("relay", "body", (0,"i",0,1), "lt"),
        ("relay", "body", (0,"t",2), [2]),
        ("relay", "body", (1,"t",1,1), "$0"),
        ("relay", "body", (2,"i",0,2), "$1"),
        ("relay", "body", (2,"i",1,3), 2),
        ("relay", "body", (2,"i",2,2), "$0"),
        ("relay", "body", (2,"i",2,3), "$0"),
        ("relay", "body", (2,"t",1,1), "$0"),
        ("relay", "body", (3,"i",0,2), "$0"),
        ("caller", "pre", (0,"i",0,1), "gt"),
        ("caller", "body", (0,"i",0,3), "$1"),
        ("caller", "body", (0,"i",1,2), "$0"),
        ("caller", "body", (0,"t",1), "$0"),
        ("caller", "post", (0,"i",0,3), "$0"),
        ("relay", "body", (1,"i"), [[5,"copy","$1"]]),
        ("caller", "post", (0,"i"), [[0,"eq","$ret","$1"],[1,"copy","$1"]])]
    fns = {f["bind"]: f for f in program["declarations"]}
    expected = []
    bad = code + "\nnamespace RelayExecution\nset_option linter.unusedVariables false\n"
    for i, (fn, region, path, value) in enumerate(changes):
        blocks = copy.deepcopy(fns[fn][region]["b"])
        at = blocks
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = value
        if path == (0,"t",2):
            blocks[0]["t"][3] = [1]  # swap both edges so all blocks remain reachable
        name, wrong = fn + region.title(), f"changed{i}"
        bad += equation(fn, region, blocks, wrong)
        claim = code.split(f"theorem {name}Exact ", 1)[1].split("\n\n", 1)[0]
        require(claim.count(name) == 1 and claim.endswith(":= by rfl"), claim)
        bad += f"theorem reject{i} " + claim.replace(name, wrong) + "\n"
        expected.append(bad.count("\n"))
    return bad + "end RelayExecution\n", expected


def check(cli, compiler, image, root, expected_vm=tail_loaded.VM):
    """Run after tail_loaded.test, on that same freshly built strict artifact."""
    bf = root / "relay.bf"
    paths = [Path(__file__), TEMPLATE, CLOCK, tail_loaded.TEMPLATE, cli,
             compiler, image, tail_loaded.STRICT, bf]
    pins = list(map(digest, paths))
    require(expected_vm in (tail_loaded.VM, tail_loaded.VM_NODE["original"])
            and pins[-4:] == [tail_loaded.COMPILER, expected_vm, tail_loaded.STRICT_SHA,
                          tail_loaded.STRICT_BF], "wrong relay bytes, compiler, VM or fixture")
    inspected = subprocess.run([cli, "inspect", bf, "--source", "--full", "--json"],
                               cwd=root, env=dict(os.environ, BAIFAI_COMPILER=str(compiler)),
                               capture_output=True, text=True, timeout=90, check=True)
    program = json.loads(inspected.stdout)
    projection = hashlib.sha256(json.dumps(program, sort_keys=True, separators=(",",":")).encode()).hexdigest()
    require(projection == tail_loaded.STRICT_IR, "unexpected relay projection")

    def lean(path):
        return subprocess.run(["lean", "+"+VERSION, "-j1", "-R", root, path], cwd=root,
                              env=dict(os.environ, LEAN_PATH=str(root)), text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)

    code = render(program) + "".join(f"#print axioms RelayExecution.{n}\n" for n in NAMES)
    file = root / "RelayExecution.lean"
    file.write_text(code)
    before = digest(file)
    result = lean(file)
    require(result.returncode == 0 and "sorry" not in result.stdout, result.stdout[-1600:])
    rows = re.findall(r"^'RelayExecution[.]([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                      result.stdout, re.M)
    require([k for k,_ in rows] == NAMES and
            all(set(a.split(", ")) <= {"","propext","Classical.choice","Quot.sound"} for _,a in rows),
            result.stdout[-1600:])

    wrong = root / "WrongRelay.lean"
    bad, expected = controls(program, code)
    wrong.write_text(bad)
    altered = digest(wrong)
    denied = lean(wrong)
    errors = re.findall(r"WrongRelay[.]lean:(\d+):\d+: error[^:]*: ([^\n]*)", denied.stdout)
    require(denied.returncode == 1 and [int(k) for k,_ in errors] == expected and
            all("Tactic `rfl` failed" in msg for _,msg in errors) and
            denied.stdout.count(": error") == len(expected), (expected, errors, denied.stdout[-900:]))
    require(pins == list(map(digest, paths)) and before == digest(file) and altered == digest(wrong),
            "changed relay proof or inputs")
    return dict(kernel_sha256=before, controls_sha256=altered, axioms=dict(rows),
                rejected=len(expected), artifact_sha256=pins[-1], wire_sha256=projection,
                inputs={f.name:d for f,d in zip(paths,pins)},
                scope="relay and caller projected SSA with contracts, authorized integer output and "
                      "sufficient output space, signed counters and depth, successful observations",
                complete_vm_refinement="unproven")
