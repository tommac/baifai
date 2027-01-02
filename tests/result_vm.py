"""Forward an ordinary nested call to emit through inspected VM dispatch."""
from copy import deepcopy
import os
from pathlib import Path
import re
import subprocess

from guarantee_loaded import VERSION, digest, require
import tail_operands
import vm_invocation as old

TEMPLATE = Path(__file__).with_suffix(".lean")


def inputs():
    return [Path(__file__), TEMPLATE]


def equations(fs):
    def emit(fields, calls, b, op, args):
        if op == "list_get":
            return "fetch " + " ".join(old.atom(x, b) for x in args)
        return tail_operands.emit(fields, calls, b, op, args)

    get = old.graph(fs["get_inst"], {}, {}, {"@default_inst": "fallback"},
                    [6, "i64"], 7, 3, "get (fallback : Nat) (a0 : List Nat) (a1 : W) : Nat", emit)
    write = old.graph(fs["regs_write"], {0: (6, "Args"), 2: (5, "Args")}, {},
                      {"@lset_i": "setAt", "@regs_pad_uninit": "pad"},
                      [0, "i64", "i64"], 0, 7,
                      "write (setAt : Args → W → W → Args) (pad : Args → W → Args) "
                      "(a0 : Args) (a1 a2 : W) : Args", emit)
    return get + "\n" + write


BASE = "e3554eb83657bde3a68fa760f41236661492c4b23e76080febd844ad9acb360a"
CLAIMS = """
firstGet secondGet firstWrite secondWrite charged counted linkedBatch step reads beforeCall
nested emitted last forward denied minimum tooShort
""".split()


def controls(fs, template):
    # Route both fetches to one instruction, replace the call result with
    # its destination index, or lose the earlier result on the second write.
    bad = ["import Forward", "namespace ForwardVM", "open Invocation"]
    expected = []
    for index, (name, block, item, field, value, target) in enumerate([
            ("get_inst", 0, 0, 3, 1, "firstGet"),
            ("get_inst", 0, 0, 3, 0, "secondGet"),
            ("regs_write", 1, 0, 3, "$1", "firstWrite"),
            ("regs_write", 0, 1, 2, 0, "secondWrite")]):
        changed = deepcopy(fs[name])
        row = changed["body"]["b"][block]["i"][item]
        require(row[field] != value, "inert register mutation")
        row[field] = value
        require(name in fs, "missing slot reader")
        altered = equations({**fs, name: changed}).replace("def get ", f"def fetch{index} ")
        altered = altered.replace("def write ", f"def alter{index} ")
        bad.extend(altered.splitlines())
        statement, = [s for s in template.splitlines() if s.startswith("theorem " + target + " ")]
        expected.append(len(bad) + 1)
        bad.append(statement.replace(target, "reject" + str(index)).replace(": get ", f": fetch{index} ")
                   .replace(": write ", f": alter{index} "))
    return "\n".join(bad + ["end ForwardVM", ""]), expected


def check(fs, root, progress):
    before = list(map(digest, inputs()))
    base = root / "Progress.lean"
    require(digest(base) == progress["kernel_sha256"] == BASE,
            "wrong linked interpreter equations for call and emit")
    template = TEMPLATE.read_text()
    source = template.replace("-- OBSERVED", equations(fs))
    names = ["ForwardVM." + n for n in CLAIMS]
    path = root / "Forward.lean"
    path.write_text(base.read_text() + "\n" + source +
                    "".join("#print axioms " + name + "\n" for name in names))
    wrong = root / "WrongForward.lean"
    bad, expected = controls(fs, template)
    wrong.write_text(bad)
    pins = list(map(digest, (path, wrong)))

    def run(*args):
        return subprocess.run(["lean", "+" + VERSION, "-j1", "-R", root, *args], cwd=root,
                              env=dict(os.environ, LEAN_PATH=str(root)), text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)

    lib = root / "Forward.olean"
    good = run("-o", lib, path)
    require(good.returncode == 0 and "sorry" not in good.stdout,
            [s for s in good.stdout.splitlines() if "error" in s or "sorry" in s][:8])
    ax = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                    good.stdout, re.M)
    rows = [(n, v) for n, v in ax if n.startswith("ForwardVM.")]
    require([n for n, _ in rows] == names and
            all(set(v.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"} for _, v in ax),
            "missing or unsupported forwarding proof")
    compiled = digest(lib)
    reject = run(wrong)
    errs = re.findall(r"WrongForward[.]lean:(\d+):\d+: error[^:]*: ([^\n]*)", reject.stdout)
    require(reject.returncode == 1 and len(errs) == len(expected) == reject.stdout.count(": error")
            and all(int(row) == line and "Tactic `rfl` failed" in why
                    for (row, why), line in zip(errs, expected)), (expected, errs[:8]))
    require(digest(base) == BASE and digest(lib) == compiled and list(map(digest, inputs())) == before
            and list(map(digest, (path, wrong))) == pins, "changed call and emit evidence")
    return dict(kernel_sha256=pins[0], controls_sha256=pins[1], prelude_sha256=BASE,
                harness_sha256=before[0], proof_sha256=before[1], axioms=dict(rows),
                rejected=len(expected),
                scope="successful projected CALL and EMIT batch from empty slots with valid counters, "
                      "instruction fields supplied, display and child primitives abstract",
                complete_vm_refinement="unproven")
