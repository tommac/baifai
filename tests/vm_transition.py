"""Replay the inspected guest VM's control-flow fragment in the Lean kernel."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import guarantee_loaded as witness
from guarantees import require, digest

HERE = Path(__file__).resolve().parent
# Unsupported blocks stay absent. A jump to one cannot produce a successful proof.
FRAGMENT = {
    "vm_eval_region_loop": range(6),
    "vm_eval_one_block": [0, 1, 2, 4, 5, 6, 7, 8, 13, 14, 15, 17, 36, 37, *range(38,46),
                          47, 51, 53, 54, 55, 56, 58, 67, 68],
    "vm_eval_insts_cfg": range(6),
    "vm_step_cap": range(7),
    "vm_contract_cap": range(4),
    "vm_rem_ticks": [0],
    "vm_fast_budget": [0, 2, 4, 5, 6],
    "vm_add_steps": [0, 1, 2, 4, 5, 6],
    "vm_tick": [0, 2, 7, 13, 14, 15, 16, 17],
    "vm_try_fast_inst": [0, 2, 4, 6, 11, 13, 15, 17, 19, 21, 23, 66, 69, 70, 71, 72, 73, 75, 76, 100, 101],
    "fast_read_opd": [0, 2, 4, 5, 6, 7, 9, 10, 16],
    "is_inline_i64": [0],
    "inline_i64_h": [0],
    "bool_h": range(4),
    "vm_mk_i64": [0, 1, 3],
    "regs_write": [0, 1, 6],
    "vm_read_opd": range(4),
    "reg_env_read": [0, 2, 4, 6, 7, 8, 10, 12, 13],
    "val_bool": [0, 1, 2, 3, 5, 6],
    **{f: (0, 2) for f in ("get_brt", "get_inst", "get_i", "get_block", "get_opd")},
}


def graph(program, single=None, extra=None):
    """Encode data only. Never paste unrestricted inspector output into a Lean module."""
    functions = [f for f in program["declarations"] if f["k"] == "fn"]
    fs = {f["bind"]: f["body"]["b"] for f in functions}
    require(len(functions) == len(fs), "ambiguous function binding")

    def number(n):
        require(type(n) is int and n >= 0, ("bad SSA index", n))
        return str(n)

    def operand(a):
        if type(a) is int:
            return ".num (" + str(a) + ")"
        if type(a) is bool:
            return ".flag " + str(a).lower()
        require(isinstance(a, str) and re.fullmatch(r"[$%^][0-9]+", a), ("bad operand", a))
        return {"$": ".input ", "%": ".reg ", "^": ".param "}[a[0]] + number(int(a[1:]))

    def operands(xs):
        return "[" + ", ".join(map(operand, xs)) + "]"

    def inst(item):
        dst, op, *args = item
        if op == "call":
            fn, *args = args
            require(fn.startswith("@"), "not a function")
            op = "fmt" if fn == "@__fmt.i64_to_str" else fn[1:]
        elif extra and op == "inj" and witness.same(args, [0, 78, None]):
            op, args = "emptyOpt", []
        elif op == "const_str":
            require(len(args) == 1 and type(args[0]) is str, "expected string")
            strings = {"E_RESOURCE": "resource"}
            if extra:
                strings.update({"E_POSTCONDITION": "postcondition", "body": "bodyName", "post": "postName"})
            op, args = strings.get(args[0], "text"), []
        elif op in ("list_of", "list_new", "map_new"):
            require(args in (["i64"], [30], ["i64", "i64"]) or (extra and args == [27]), "nonempty initializer")
            args = []
        require(re.fullmatch(r"[a-z_0-9]+", op) or (extra and op in ("emptyOpt", "bodyName", "postName")),
                "unexpected mnemonic")
        return "⟨" + number(dst) + ", ." + op + ", " + operands(args) + "⟩"

    def edge(e):
        n, *xs = e
        return "⟨" + number(n) + ", " + operands(xs) + "⟩"

    def term(t):
        k, *xs = t
        if k == "ret":
            x, = xs
            return ".ret (" + operand(x) + ")"
        if k == "jmp":
            e, = xs
            return ".jmp " + edge(e)
        if k == "br":
            x, a, b = xs
            return ".br (" + operand(x) + ") " + edge(a) + " " + edge(b)
        require(k == "match", "unsupported terminator")
        x, ((a,), (b,)) = xs
        return ".cases (" + operand(x) + ") " + number(a) + " " + number(b)

    def block(name, pc, b):
        dec = {("vm_eval_region_loop", 1): "^6", ("vm_eval_insts_cfg", 1): "^5"}.get((name, pc))
        if extra and (name, pc) == ("vm_read_opds_loop", 1):
            dec = "^3"
        meta = {k: v for k, v in b.items() if k not in ("i", "t", "p")}
        expected = {"loop": True, "dec": dec} if dec else {}
        require(witness.same(meta, expected), ("unexpected loop annotations", name, pc, meta))
        return "some ⟨" + number(len(b["p"])) + ", [" + ", ".join(map(inst, b["i"])) + "], " + term(b["t"]) + "⟩"

    selected = extra or FRAGMENT

    def body(name):
        return "[" + ",\n    ".join(block(name, i, b) if i in selected[name] else "none"
                                  for i, b in enumerate(fs[name])) + "]"

    if single:
        return body(single)
    return "\n".join("  | ." + name + " => " + body(name) for name in selected)


def replay(run, root, vm, pid, name):
    """Exercise each reachable checker route with exact body fuel and a one-step deficit."""
    queries = [dict(id=0, method="load", params=dict(path=str(vm)))]
    results = []

    def call(module, xs, budget, expected):
        entry = witness.PIN[module][0]
        data = (root / (module + ".bf")).read_bytes()
        params = dict(alias="eval_export", args=[dict(bytes=data.hex()), dict(str=entry),
                      dict(str=json.dumps(xs)), dict(bool=False), dict(bool=False),
                      dict(i64=budget), dict(i64=1000)])
        queries.append(dict(id=len(queries), method="call_export", params=params))
        results.append((expected, budget))

    if name == "boxed":
        call("checker", [0, witness.LOW, 1, 0], 9, 1)
    else:
        call("sentinel", [-1, 10], 3, {"swapped": -1, "vm": 10, "early": None}[name])
    if name == "vm":
        for x in [-1, 0, witness.LOW, witness.HIGH]:
            call("sentinel", [x, witness.LOW], 3, witness.LOW if x == -1 else x)
            call("sentinel", [x, witness.LOW], 2, None)
        good = [0, -1, 1, 0]
        call("checker", good, 9, 1)
        call("checker", good, 8, None)
        for n in range(4):
            for value in [2, witness.LOW, witness.HIGH]:
                args = good[:n] + [value] + good[n+1:]
                call("checker", args, 3 + 2*n, 0)
                call("checker", args, 2 + 2*n, None)

    text = run("serve", data="".join(json.dumps(q) + "\n" for q in queries))
    replies = [json.loads(line) for line in text.splitlines()]
    require(witness.same([r["id"] for r in replies], list(range(len(queries))))
            and all(r["ok"] is True and not r.get("omitted") and not r["result"].get("omitted") for r in replies)
            and replies[0]["result"]["program_id"] == pid
            and replies[0]["result"]["total_proven"] is False, "bad loaded VM calls")
    for r, (expected, budget) in zip(replies[1:], results):
        row = r["result"]["value"]
        if expected is None:
            require(witness.same(row["tag"], 0) and json.loads(row["val"])["code"] == "E_RESOURCE", row)
        else:
            require(witness.same(row["tag"], 1)
                    and witness.same(row["val"]["tuple"][:3], [str(expected), "", budget]), row)
    return len(results)


PROOF = HERE / "vm_transition.lean"
CLAIMS = ("branch", "short", "depth", "swapped", "premature", "choose", "depleted", "refinement",
          "pointValid", "routes", "admit", "selfCheck", "extension", "readLiteralExact",
          "prepareExact", "fourInputs", "admittedResult", "forgedDescriptor")
VM_SOURCE = HERE.parent / "toolchain/vm_host.bfc"


def kernel(root, original, swapped, early):
    def lean(*args):
        p = subprocess.run(["lean", "+" + witness.VERSION, "-j1", "-R", root, *args], cwd=root,
                           env=dict(os.environ, LEAN_PATH=str(root)), text=True, timeout=240,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(p.returncode == 0 and "sorry" not in p.stdout, (args, p.stdout[:2000]))
        return p.stdout

    if not (root / "Loaded.olean").exists():
        lean("-o", "Loaded.olean", "Loaded.lean")
    source = PROOF.read_text()
    for key, text in (("INSPECTED", graph(original)), ("SWAPPED", graph(swapped, "vm_eval_one_block")),
                      ("EARLY", graph(early, "vm_tick"))):
        require(source.count("-- " + key) == 1, "missing VM data slot")
        source = source.replace("-- " + key, text)
    names = ["Transition." + k for k in CLAIMS]
    check_file = root / "VMTransition.lean"
    check_file.write_text(source + "".join("#print axioms " + name + "\n" for name in names))
    before = digest(check_file)
    output = lean("-o", "VMTransition.olean", "VMTransition.lean")
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        output, re.M)
    require(sorted(n for n, _ in claims) == sorted(names) and digest(check_file) == before, output)
    for name, deps in claims:
        require(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"}, (name, deps))
    return dict(test_sha256=before, axioms=dict(claims), version=witness.VERSION)


def check(cli, guest, root, report):
    """Run in the fresh temporary directory of guarantee_loaded.exercise."""
    vm, swapped = root / "vm.bf", root / "swapped.bf"
    files = [cli, guest, Path(__file__), PROOF, VM_SOURCE, vm, swapped,
             root / "sentinel.bf", root / "checker.bf", root / "boxed.bf", root / "Loaded.lean"]
    before = [digest(f) for f in files]
    require(before[:2] == [report["cli_sha256"], report["compiler_sha256"]]
            and before[4] == "63be7d2f91d265fc827b10b2241c752998c31d07fd9e61f5aeb650fab834a532"
            and before[5:7] == [report["vm"][k] for k in ("original_sha256", "swapped_sha256")]
            and before[7:9] == [witness.PIN[k][2] for k in ("sentinel", "checker")]
            and before[9] == report["vm"]["corrupt_sha256"]
            and before[-1] == report["kernel"]["test_sha256"]
            and report["kernel"]["version"] == witness.VERSION, "changed inputs after loaded replay")

    def run(*args, data=""):
        return subprocess.run([cli, *args], cwd=root, env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                              input=data, text=True, capture_output=True, check=True, timeout=120).stdout

    def command(*args):
        row = json.loads(run(*args, "--full", "--json"))
        require(not row.get("omitted") and "overruled_proof" not in row
                and all("overruled_proof" not in d.get("details", {}) for d in row.get("diagnostics", [])),
                "incomplete or overruled evidence")
        return row

    # Change only the VM's inclusive body step limit, independently of the earlier swapped BR.
    src, early = root / "early.bfc", root / "early.bf"
    src.write_bytes(VM_SOURCE.read_bytes())
    part = run("part", src, "vm_tick").split("\n;;", 1)[0] + "\n"
    old = "(if (> s1 scap)"
    require(part.startswith(";; part ") and part.count(old) == 1, "wrong limit control")
    run("put", src, data=part.replace(old, "(if (>= s1 scap)"))
    info = command("self-build", src, early, "--compiler", guest, "--cross-check")
    require(info["success"] is True and info["cross_checked"] is True
            and info["source_sha256"] == digest(src) and info["compiler_sha256"] == before[1]
            and info["sha256"] == digest(early) == "258ac5153aae9b367930c437d623dd36e7c8b703a7e4587f8ea044ffa7dc93b1",
            "unexpected early-limit VM")

    images = [vm, swapped, early]
    pids = [command("inspect", f)["program_id"] for f in images]
    require(len(set(pids)) == 3 and pids[-1] == info["program_id"], "VM identity")
    programs = [command("inspect", f, "--source") for f in images]
    functions = [{fn["bind"]: fn["body"] for fn in p["declarations"] if fn["k"] == "fn"} for p in programs]
    for fs, key in zip(functions[1:], ("vm_eval_one_block", "vm_tick")):
        require(set(fs) == set(functions[0])
                and [k for k in fs if not witness.same(fs[k], functions[0][k])] == [key], "nonlocal VM change")
    calls = [replay(run, root, f, pid, name) for f, pid, name in zip(images, pids, ("vm", "swapped", "early"))]
    boxed = root / "boxed.bf"
    calls.append(replay(run, root, boxed, command("inspect", boxed)["program_id"], "boxed"))
    proof = kernel(root, *programs)
    require(before == [digest(f) for f in files] and info["sha256"] == digest(early)
            and info["source_sha256"] == digest(src), "changed inputs during VM replay")
    return dict(harness_sha256=before[2], template_sha256=before[3], base_sha256=before[-1],
                vm_sha256=before[5], swapped_sha256=before[6], early_sha256=info["sha256"], boxed_sha256=before[9],
                kernel=proof, vm_calls=calls, inspected_functions=len(FRAGMENT),
                proven="sentinel_and_checker_body_control_projection",
                vm_refinement="unproven", native_refinement="unproven")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        cli, guest, model = (Path(arg).resolve() for arg in sys.argv[1:])
        root = Path(tmp).resolve()
        report = witness.exercise(cli, guest, model, root)
        print(json.dumps(dict(loaded=report, transition=check(cli, guest, root, report)), sort_keys=True))
