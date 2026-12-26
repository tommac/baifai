"""Build and kernel-check per-function Lean proofs from the linked A64 decoder."""
import argparse
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

import validate as v

MODEL = Path(__file__).with_name("Arm64.lean")
TOOLCHAIN = "leanprover/lean4:v4.37.1"


def items(values):
    return "[" + ", ".join(values) + "]"


def row(op, operands, target):
    if op == "call":
        return f".call {target} {items(operands)}"
    name = ".sel" if op == "sel" else f".pair .{op}"
    return name + " " + " ".join(operands)


class Witness(v.Decoder):
    """Recover physical slots and raw halfwords before comparison to the SSA."""
    def __init__(self, code, start, end, entries):
        super().__init__(code, start, end, entries)
        self.loads = []
        self.rows = []
        self.offsets = {name: offset for offset, name in entries.items()}

    def load(self, reg):
        start = self.pc
        value = super().load(reg)
        first, *more = (w for w, in struct.iter_unpack("<I", self.code[start:self.pc]))
        if first >> 22 == 0xF94003E0 >> 22:
            slot = (first >> 10) & 4095
            v.require(slot > 0 and not more, "unexpected stack load")
            self.loads.append(f"(.ldr {slot - 1})")
        else:
            patches = items(f"⟨{w >> 21 & 3}, {w >> 5 & 65535}⟩" for w in more)
            self.loads.append(f"(.wide {first >> 5 & 65535} {patches})")
        return value

    def operation(self):
        op, *args = super().operation()
        target = self.offsets[args[0]] if op == "call" else None
        self.rows.append(row(op, self.loads, target))
        self.loads.clear()
        return (op, *args)


def declaration(code, entries, offsets, start, end, rows, argc):
    def operand(x):
        if type(x) is int:
            return f"(.imm {x})"
        index = int(x[1:]) + (argc if x[0] == "%" else 0)
        return f"(.ref {index})"

    expected = []
    for op, *args in rows[:-1]:
        target = offsets[args.pop(0)] if op == "call" else None
        expected.append(row(op, [operand(x) for x in args], target))
    w = Witness(code, start, end, entries)
    size = w.check(argc, rows)
    native_ret, = w.loads
    source_ret = operand(rows[-1][1])
    # Function identifiers are validated numeric byte offsets, never source strings.
    return f"""
def native{start} : List (Row Load) := {items(w.rows)}
def source{start} : List (Row Arg) := {items(expected)}
def machineProc{start} : Proc Load := ⟨{argc}, native{start}, {native_ret}, {size}⟩
def vmProc{start} : Proc Arg := ⟨{argc}, source{start}, {source_ret}, {size}⟩
theorem checked{start} (calls : Calls) (args : List Word) (sp lr : Word) :
    execute calls args sp lr {size} native{start} {native_ret} =
      (vm calls {source_ret} source{start} args.length (fun i => args[i]?)).map
        (fun v => (v,lr,sp)) :=
  function_correct calls args sp lr {size} native{start} {native_ret}
    source{start} {source_ret} rfl rfl
#print axioms checked{start}
"""


def witness(module, code, offsets):
    v.validate(module, code, offsets)
    nodes, symbols = v.source_functions(module)
    entries = {offsets[name]: name for name in nodes}
    starts = sorted(entries)
    yield MODEL.read_text()
    yield "\nnamespace BAIFAIProver.Arm64\nset_option maxRecDepth 8192\n"
    for word, op in {**v.BINARY, **v.COMPARE}.items():
        yield f"example : opcode .{op} = {word} := rfl\n"
    for start, end in zip(starts, starts[1:] + [len(code)]):
        fn = nodes[entries[start]]
        rows = v.source_rows(fn, nodes, symbols)
        yield declaration(code, entries, offsets, start, end, rows, len(fn["in"]))
    yield f"""
def compiled : Program Load := {items(f"({n},machineProc{n})" for n in starts)}
def expected : Program Arg := {items(f"({n},vmProc{n})" for n in starts)}
theorem checked_program (resume : Nat → Nat → Word) (depth : Nat) (sp lr : Word)
    (target : Nat) (args : List Word) :
    enter compiled resume depth sp lr target args =
      (invoke expected depth target args).map (fun v => (v,lr,sp)) :=
  linked_correct compiled resume depth sp lr target args
#print axioms checked_program
end BAIFAIProver.Arm64
"""


def prove(module, code, offsets, path):
    generated = "".join(witness(module, code, offsets))
    path.write_text(generated)
    result = subprocess.run(["lean", "+" + TOOLCHAIN, str(path)], text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=120)
    if result.returncode:
        raise ValueError(result.stdout)
    audited = re.findall(r"^'([^']+)' depends on axioms: \[([^\]]*)\]$", result.stdout, re.M)
    v.require(len(audited) == generated.count("#print axioms "), "missing axiom audit")
    for name, deps in audited:
        v.require(set(deps.split(", ")) <= {"propext", "Classical.choice", "Quot.sound"},
                  f"unexpected axiom dependency in {name}: {deps}")
    return dict(lean=TOOLCHAIN, sha256=v.digest(generated.encode()), theorems=len(audited),
                functions=len(module["declarations"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--host", type=Path,
                        default=next((p for p in (Path("target/cli/baifai"),) if p.exists()), Path("target/release/baifai")))
    parser.add_argument("--compiler", type=Path, default=Path("target/baifai/rebuilt.bf"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--source", type=Path, help="also certify all four guest passes")
    args = parser.parse_args()
    d = args.directory
    result = v.verify_build(d, args.host, args.compiler)
    bf = d / "kernel.bf"
    module = json.loads(subprocess.check_output([args.host, "inspect", bf, "--source", "--no-cache"]))
    elf = (d / "kernel.elf").read_bytes()
    image = (d / "kernel8.img").read_bytes()
    v.require(v.digest(elf) == result["elf_sha256"] and v.digest(image) == result["image_sha256"]
              and v.digest(bf.read_bytes()) == result["total_module_sha256"], "changed build inputs")
    code, offsets, _ = v.linked_text(elf, image)
    result["proof"] = prove(module, code, offsets, args.out or d / "Checked.lean")
    if args.source:
        import contextlib
        sys.path.insert(0, str(MODEL.resolve().parents[1] / "verification"))
        import run as semantics
        with contextlib.redirect_stdout(sys.stderr):
            semantics.prepare()
            cert = semantics.verify("image-" + v.digest(args.source.read_bytes()), args.source.resolve())
        v.require(cert["output_sha256"] == result["guest_sha256"]
                  and cert["compiler_sha256"] == result["compiler_sha256"]
                  and cert["program_id"] == result["program_id"], "different guest build")
        result["passes"] = cert
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
