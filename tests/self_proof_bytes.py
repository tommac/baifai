"""VM and Lean tests of ten exact byte encoders, including the bounded ULEB loop.

The model trusts inspection and projection of v2 SSA. It interprets a signed
input by its unsigned 64-bit bit pattern. Low fields and shifts are unsigned.
Byte arrays and passed-through UTF-8 bytes are finite lists. This does not
prove the loader, UTF-8 runtime, clock, memory, VM or native machine.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require
from self_proof_lean import VERSION


# Width in octets, least significant first unless reversed.
WIDTHS = {"bin.u8": 1, "bin.u16_le": 2, "bin.u32_le": 4, "bin.u32_be": 4, "bin.i64_le": 8, "bin.u64_be": 8}
U8, LEB, FIX, RAW, TEXT = "bin.u8", "bin.uleb128", "bin.len_u32_bytes", "bin.raw_bytes", "bin.raw_str"
TYPES = {**dict.fromkeys(WIDTHS, "i64"), LEB: "i64", FIX: "bytes", RAW: "bytes", TEXT: "str"}


def example(name, value):
    if name in WIDTHS:
        n = WIDTHS[name]
        order = "big" if name.endswith("_be") else "little"
        return (value % (1 << (8*n))).to_bytes(n, order)
    if name == LEB:
        rest = value % (1 << 32)
        groups = []
        while rest >= 128:
            groups.append(128 + rest % 128)
            rest //= 128
        return bytes([*groups, rest])
    raw = value.encode("utf-8") if name == TEXT else value
    return example("bin.u32_le" if name == FIX else LEB, len(raw)) + raw


def examples(cli, image, program_id, broken):
    numbers = [0, 1, -1, 127, 128, 255, 256, 16383, 16384, 2**28, 2**32 - 1,
               2**32, 0x0102030405060708, -(2**63), 2**63-1]
    sequences = [b"", b"\x00\xff", bytes(range(127)), bytes(range(128)), bytes(range(256))]
    requests = [dict(id=0, method="load", params=dict(path=str(image)))]
    cases = []
    for name, t in TYPES.items():
        inputs = {"i64": numbers, "bytes": sequences, "str": ["", "a", "é", "é"*64, "🧪"]}[t]
        for arg in inputs:
            params = dict(alias=("bad." if broken else "") + name, args=[{t: arg.hex() if t == "bytes" else arg}])
            requests.append(dict(id=len(requests), method="call_export", params=params))
            cases.append((name, arg, example(name, arg).hex()))
    stream = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in requests)
    proc = subprocess.run([cli, "serve"], input=stream, text=True, stdout=subprocess.PIPE, timeout=60, check=True)
    rows = [json.loads(line) for line in proc.stdout.splitlines()]
    require([r["id"] for r in rows] == list(range(len(requests))) and all(r["ok"] for r in rows)
            and rows[0]["result"]["program_id"] == program_id, "wrong image or missing byte results")
    different = set()
    for (name, arg, expected), row in zip(cases, rows[1:]):
        value = row["result"]["value"]
        require(set(value) == {"bytes"} and bytes.fromhex(value["bytes"]).hex() == value["bytes"], row)
        if value["bytes"] != expected:
            require(broken, (name, arg, expected, row))
            different.add(name)
    require(not broken or different == set(TYPES), ("surviving byte mutants", set(TYPES)-different))
    return len(cases)


def declarations(nodes, refs):
    # Preserve every direct and transitive dependency. Only the selected
    # entry point in each negative example receives a fault.
    rows = []
    for name, original in nodes.items():
        node = deepcopy(original)
        del node["node_id"]
        for block in node["body"]["b"]:
            for inst in block["i"]:
                if inst[1] == "call":
                    inst[2] = "@" + refs[inst[2]]
        rows.append(node)
        bad = deepcopy(node)
        bad["bind"] = "bad." + name
        blocks = bad["body"]["b"]
        if name == U8:
            row = blocks[0]["i"][0]
            row[2] = row[2][:-2] + "00"
        elif name == LEB:
            blocks[2]["i"][0][-1] = 0
        elif name == TEXT:
            blocks[0]["i"][0] = [0, "const_bytes", ""]
        else:
            row = blocks[0]["i"][-1]
            require(row[1] == "bytes_concat", row)
            row[2], row[3] = row[3], row[2]
        rows.append(bad)
    return rows


def project(nodes, refs):
    # The two non-linear bodies have one fixed model each. Match every
    # operand, branch, call identity and back-edge measure before using it.
    def block(i, t, p=None, **more):
        return dict(i=i, t=t, p=p or [], **more)

    def exact(name, *blocks):
        require(json.dumps(nodes[name]["body"], sort_keys=True) == json.dumps(dict(b=blocks), sort_keys=True),
                ("unmodeled byte control flow", name))

    table = nodes[U8]["body"]["b"][0]["i"][0][2]
    require(bytes.fromhex(table) == bytes(range(256)), "bad byte lookup table")
    exact(U8,
          block([[0, "const_bytes", table], [1, "bit_and", "$0", 255], [2, "wadd", "%1", 1],
                 [3, "bytes_slice", "%0", "%1", "%2"]], ["match", "%3", [[1], [2]]]),
          block([[4, "const_bytes", ""]], ["ret", "%4"], ["unit"]),
          block([], ["ret", "^0"], ["bytes"]))
    u8 = "#" + nodes[U8]["node_id"]
    exact(LEB,
          block([[0, "bit_and", "$0", 4294967295], [1, "const_bytes", ""]], ["jmp", [1, "%0", "%1", 6]]),
          block([[2, "copy", "^0"], [3, "copy", "^1"], [4, "copy", "^2"], [5, "bit_and", "%2", 127],
                 [6, "ushr", "%2", 7], [7, "ne", "%6", 0]], ["br", "%7", [2], [3]],
                ["i64", "bytes", "i64"], loop=True, dec="%4"),
          block([[8, "bit_or", "%5", 128], [9, "call", u8, "%8"], [10, "bytes_concat", "%3", "%9"],
                 [11, "wsub", "%4", 1]], ["jmp", [1, "%6", "%10", "%11"]]),
          block([[12, "call", u8, "%5"], [13, "bytes_concat", "%3", "%12"]], ["ret", "%13"]))
    for name, target in ((FIX, "bin.u32_le"), (RAW, LEB)):
        exact(name, block([[0, "bytes_len", "$0"], [1, "call", "#" + nodes[target]["node_id"], "%0"],
                           [2, "bytes_concat", "%1", "$0"]], ["ret", "%2"]))
    exact(TEXT, block([[0, "str_to_bytes", "$0"], [1, "call", "#" + nodes[RAW]["node_id"], "%0"]], ["ret", "%1"]))

    source = MODEL.replace("Table", str(list(bytes.fromhex(table))))
    known = {U8: "octet"}
    for name, width in WIDTHS.items():
        if name == U8:
            continue
        candidate = nodes[name]
        b, = candidate["body"]["b"]
        exact(name, block(b["i"], b["t"]))
        values = {"$0": "x"}
        for i, (reg, op, a, c) in enumerate(b["i"]):
            require(type(reg) is int and reg == i, (name, reg))
            if op == "call":
                expr = f"({known[refs[a]]} {values[c]})"
            elif op == "ushr":
                require(type(c) is int and 0 <= c < 64, (name, c))
                expr = f"({values[a]} >>> {c})"
            else:
                require(op == "bytes_concat", op)
                expr = f"({values[a]} ++ {values[c]})"
            values[f"%{i}"] = expr
        ret, x = b["t"]
        require(ret == "ret", name)
        ident = name[4:]
        digits = [f"x / {256**i} % 256" if i else "x % 256" for i in range(width)]
        if ident.endswith("_be"):
            digits.reverse()
        source += f"""
def {ident} (x : Nat) : Bytes := {values[x]}
theorem exact_{ident} (x : Nat) : {ident} x = [{", ".join(digits)}] := by
  simp only [{", ".join([ident, *list(known.values())[1:], "exact8"])}, Nat.shiftRight_eq_div_pow, Nat.div_div_eq_div_mul]
  rfl
"""
        known[name] = ident
    return source + PREFIXES


def check_bytes(cli, guest, root, module, lean):
    inputs = [cli, guest, Path(__file__)]
    before = list(map(digest, inputs))
    nodes = {n["bind"]: n for n in module["declarations"] if n.get("bind") in TYPES}
    refs = {module["aliases"][name]: name for name in TYPES}
    require(len(nodes) == len(refs) == len(TYPES), "missing byte operation")
    for name, node in nodes.items():
        require(set(node) == {"bind", "body", "node_id", "in", "out", "k", "eff"}
                and refs["#" + node["node_id"]] == name and node["k"] == "fn" and not node["eff"]
                and node["in"] == [TYPES[name]] and node["out"] == "bytes", ("altered byte contract", name))
    script = root / "ByteResults.lean"
    script.write_text(project(nodes, refs))
    body = deepcopy(nodes)
    body[LEB]["body"]["b"][2]["i"][3][-1] = 0
    try:
        project(body, refs)
    except AssertionError:
        pass
    else:
        raise AssertionError("nondecreasing ULEB measure accepted")

    count = examples(cli, guest, module["program_id"], False)
    wire, image = root / "bad_bytes.bf2.json", root / "bad_bytes.bf"
    wire.write_text(json.dumps(dict(ir_version=2, name="bad_bytes", declarations=declarations(nodes, refs))))
    reply = json.loads(subprocess.check_output([cli, "self-build", wire, image, "--compiler", guest,
                                               "--cross-check", "--json", "--full"], timeout=90, text=True))
    require(reply["success"] and reply["cross_checked"] and reply["compiler_sha256"] == digest(guest)
            and reply["wire_sha256"] == digest(wire) and reply["sha256"] == digest(image), reply)
    require(examples(cli, image, reply["program_id"], True) == count, "incomplete mutation examples")
    kernel = run_kernel(script) if lean else None
    require(before == list(map(digest, inputs)), "changed encoder proof inputs")
    return dict(covered=sorted(nodes), kernel=kernel, examples=count, differing_mutants=len(nodes),
                rejected_nondecrease=True, mutant_sha256=digest(image), harness_sha256=before[2],
                projected_sha256=digest(script), vm_refinement="unproven", native_refinement="unproven")


def run_kernel(script):
    claims = {"tableOK", "exact8", "spinOK", "exactVar", "exactFixed", "exactRaw", "exactText",
              *("exact_" + name[4:] for name in WIDTHS if name != U8)}
    script.write_text(script.read_text() + "".join(f"\n#print axioms {name}" for name in sorted(claims)) + "\n")
    result = subprocess.run(["lean", "+" + VERSION, script.name], cwd=script.parent,
                            env=dict(os.environ, LEAN_PATH=str(script.parent)), timeout=90,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(result.returncode == 0 and "sorry" not in result.stdout, result.stdout[:1900])
    rows = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                      result.stdout, re.M)
    require(len(rows) == len(claims) and {n for n, _ in rows} == claims, result.stdout[-1200:])
    axioms = {ax for _, used in rows for ax in used.split(", ") if ax}
    require(axioms <= {"propext", "Quot.sound", "Classical.choice"}, sorted(axioms))
    return dict(version=VERSION, claims=sorted(claims), axioms=sorted(axioms),
                scope="inspected_v2_encoder_bodies_unsigned_bit_patterns_and_shared_byte_operations")


PREFIXES = """
def fixed (xs : Bytes) := u32_le (xs.length % 2^64) ++ xs
theorem exactFixed (xs : Bytes) : fixed xs =
    [xs.length % 256, xs.length / 256 % 256, xs.length / 65536 % 256,
     xs.length / 16777216 % 256] ++ xs := by
  unfold fixed
  rw [exact_u32_le]
  simp; omega

def raw (xs : Bytes) := (var (xs.length % 2^64)).map (fun n => n ++ xs)
theorem exactRaw (xs : Bytes) : raw xs = some (leb (xs.length % 4294967296) ++ xs) := by
  unfold raw
  rw [exactVar, show xs.length % 2^64 % 4294967296 = xs.length % 4294967296 by omega]
  rfl
def utf8 (s : String) := s.toUTF8.data.toList.map UInt8.toNat
def text (s : String) := raw (utf8 s)
theorem exactText (s : String) : text s = some (leb ((utf8 s).length % 4294967296) ++ utf8 s) := exactRaw _
"""

MODEL = """
set_option autoImplicit false
abbrev Bytes := List Nat
def table : Bytes := Table
theorem tableOK : table = List.range 256 := by decide +kernel
def octet (x : Nat) : Bytes :=
  let i := x &&& 255
  let j := (i + 1) % 2^64
  if i ≤ j ∧ j < 2^63 ∧ j ≤ table.length then (table.drop i).take (j-i) else []
theorem exact8 (x : Nat) : octet x = [x % 256] := by
  have h : x &&& 255 = x % 256 := Nat.and_two_pow_sub_one_eq_mod x 8
  have h1 : x % 256 < 256 := Nat.mod_lt _ (by decide)
  have h2 : x % 256 + 1 < 2^64 := by omega
  unfold octet
  rw [h, tableOK]
  dsimp only
  rw [Nat.mod_eq_of_lt h2, ite_eq_left (by rw [List.length_range]; omega)]
  rw [Nat.add_sub_cancel_left, List.take_one, List.head?_drop, List.getElem?_range h1]
  rfl

def leb (n : Nat) : Bytes :=
  if h : n < 128 then [n] else (n % 128 + 128) :: leb (n / 128)
termination_by n
decreasing_by omega

def spin : Nat → Nat → Bytes → Option Bytes
| 0, _, _ => none
| k+1, n, acc =>
  let d := n &&& 127
  let next := n >>> 7
  if next != 0 then spin k next (acc ++ octet (d ||| 128))
  else some (acc ++ octet d)

theorem spinOK (k n : Nat) (acc : Bytes) (fit : n < 128^(k+1)) :
    spin (k+1) n acc = some (acc ++ leb n) := by
  induction k generalizing n acc with
  | zero =>
    have hn : n < 128 := by simpa using fit
    have h : n &&& 127 = n := (Nat.and_two_pow_sub_one_eq_mod n 7).trans (Nat.mod_eq_of_lt hn)
    have hz : n >>> 7 = 0 := by rw [Nat.shiftRight_eq_div_pow]; omega
    rw [spin, leb]
    simp [h, hz, exact8, hn, Nat.mod_eq_of_lt (show n < 256 by omega)]
  | succ k ih =>
    have hm : n &&& 127 = n % 128 := Nat.and_two_pow_sub_one_eq_mod n 7
    have hb : n % 128 < 128 := Nat.mod_lt _ (by decide)
    have ho : n % 128 ||| 128 = n % 128 + 128 := Nat.or_two_pow_eq_add_of_lt (n:=7) hb
    have hs : n >>> 7 = n / 128 := Nat.shiftRight_eq_div_pow n 7
    rw [spin, leb]
    dsimp only
    rw [hs, hm]
    by_cases hn : n < 128
    · have hz : n / 128 = 0 := by omega
      simp [hz, hn, Nat.mod_eq_of_lt hn, exact8, Nat.mod_eq_of_lt (show n < 256 by omega)]
    · have hz : n / 128 ≠ 0 := by omega
      have hf : n / 128 < 128^(k+1) := by rw [Nat.div_lt_iff_lt_mul (by decide)]; rw [Nat.pow_succ 128 (k+1)] at fit; exact fit
      simp [hz, hn, ho, exact8, Nat.mod_eq_of_lt (show n % 128 + 128 < 256 by omega), ih _ _ hf]

def var (x : Nat) := spin 6 (x &&& 4294967295) []
theorem exactVar (x : Nat) : var x = some (leb (x % 4294967296)) := by
  have h : x &&& 4294967295 = x % 4294967296 := Nat.and_two_pow_sub_one_eq_mod x 32
  have fit : x % 4294967296 < 128^(5+1) := by omega
  unfold var
  rw [h, spinOK 5 _ _ fit, List.nil_append]

"""
