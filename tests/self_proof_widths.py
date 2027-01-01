"""Full-width little-endian reads and signed cursor bounds on the guarded candidate.

V3's short physical examples at INT64_MAX do not expose the last-half overflow
in the wider readers. The kernel can test the model at a representable length
without allocating such a sequence or asserting it can be loaded on this VM.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require
from self_proof_dispatch import PRELUDE, projection
from self_proof_guarded import IMAGE, PROGRAM
from self_proof_lean import VERSION

BYTE = "83668b6d78185615964da88eeb9da0808c949fa3dfe71e1fe18ecf97355a8787"
OLD = {
    "bin.read_u16_le": "414a698824d65c430d4cf26456ea3a564db3f0cc49c5d39be36c53fa9e912304",
    "bin.read_u32_le": "318afe4c6f8fc19ff93a1de84208a828a9dec660f0e6aa7bd91ec18c3204663d",
    "bin.read_i64_le": "9113e70ac6cab5dfebb98a5b452fd6661b80fadbb6c00c03f74e029c67f35af6",
}
NEW = {
    "bin.read_u16_le": "77ee32440db723daeb967afc06b8e81aba84b8e63a3767303035e237e3bec7cc",
    "bin.read_u32_le": "5ef8dc97f08a2c92b15a0b5b13cb0177423969dd2483394c09b081d9994ae8bd",
    "bin.read_i64_le": "15cf3b6f17026fa09751ae0146bbd664ee554a97eccc31a3857f86c90057ed4e",
}
READERS = ("bin.byte_u", *OLD)
WIDTHS = (2, 4, 8)
HIGH = (1 << 63) - 1
EOF = "E_MODULE_DECODE: u16 EOF"


def select(view, pins):
    require(not view["partial"] and view["ir_version"] == 2, "partial width selection")
    nodes = {fn["bind"]: fn for fn in view["declarations"] if fn.get("bind") in READERS}
    for name, pin in {**pins, "bin.byte_u": BYTE}.items():
        fn = nodes[name]
        require(set(fn) == {"bind", "k", "eff", "in", "out", "body", "node_id"}
                and fn["k"] == "fn" and fn["eff"] == [] and fn["node_id"] == pin
                and view["aliases"][name] == "#" + pin and fn["in"] == ["bytes", "i64"]
                and fn["out"] == ("i64" if name == "bin.byte_u" else {"sum": ["str", {"tuple": ["i64", "i64"]}]}),
                ("wrong reader or domain", name))
    return nodes


MODELS = """
abbrev Answer := Sum String (W × W)
abbrev Reader := Octets → W → Answer
abbrev Byte := Octets → W → W
def eof : Answer := .inl "E_MODULE_DECODE: u16 EOF"
def legal (d n i : W) : Prop := 0 ≤ i.toInt ∧ i.toInt + d.toInt ≤ n.toInt
instance (d n i : W) : Decidable (legal d n i) := by unfold legal; infer_instance

def answer (d : W) (bits : Byte) (xs : Octets) (i : W) : Answer :=
  if legal d (sizeW xs) i then .inr (bits xs i, i+d) else eof

def pair (xs : Octets) (i : W) : W :=
  byteAt xs i ||| (byteAt xs (i+1) <<< 8)
def quartet (xs : Octets) (i : W) : W :=
  pair xs i ||| (pair xs (i+2) <<< 16)
def octetGroup (xs : Octets) (i : W) : W :=
  quartet xs i ||| (quartet xs (i+4) <<< 32)

def combine (half : Reader) (shift : Nat) (xs : Octets) (i : W) : Answer :=
  match half xs i with
  | .inl e => .inl e
  | .inr lo =>
    match half xs lo.2 with
    | .inl e => .inl e
    | .inr hi => .inr (lo.1 ||| (hi.1 <<< shift), hi.2)
"""

THEOREMS = """
theorem cursor (d n i : W) (safe : legal d n i) (pos : 0 ≤ d.toInt) :
    (i+d).toInt = i.toInt+d.toInt := by
  have bound := BitVec.toInt_lt (x := n)
  unfold legal at safe
  rw [BitVec.toInt_add]
  apply Int.bmod_eq_of_le <;> omega

theorem readTwo (xs : Octets) (i : W) (fits : 0 ≤ (sizeW xs).toInt) :
    guarded2 byteAt xs i = answer 2 pair xs i := by
  have two : (2 : W).toInt = 2 := by decide
  have zero : (0 : W).toInt = 0 := by decide
  have sub : (sizeW xs - 2).toInt = (sizeW xs).toInt - 2 := by
    have hi := BitVec.toInt_lt (x := sizeW xs)
    rw [BitVec.toInt_sub, two]
    apply Int.bmod_eq_of_le <;> omega
  unfold guarded2 answer pair eof
  dsimp only
  simp only [BitVec.slt_eq_decide, zero, sub, Bool.or_eq_true, decide_eq_true_eq, legal, two]
  split <;> split <;> first | rfl | omega

theorem twice (d : W) (pos : 0 ≤ d.toInt) (small : (d+d).toInt = d.toInt+d.toInt)
    (bits : Byte) (shift : Nat) (half : Reader) (xs : Octets) (i : W)
    (reads : ∀ j, half xs j = answer d bits xs j) :
    combine half shift xs i = answer (d+d) (fun s j => bits s j ||| (bits s (j+d) <<< shift)) xs i := by
  unfold combine
  rw [reads]
  by_cases first : legal d (sizeW xs) i
  · have advance := cursor d (sizeW xs) i first pos
    have second : legal d (sizeW xs) (i+d) ↔ legal (d+d) (sizeW xs) i := by
      unfold legal at *
      omega
    simp only [answer, ite_eq_left first, reads, second]
    by_cases full : legal (d+d) (sizeW xs) i
    · simp [full, BitVec.add_assoc]
    · simp [full, eof]
  · have miss : ¬legal (d+d) (sizeW xs) i := by unfold legal at *; omega
    simp [answer, first, miss, eof]

theorem readFour (xs : Octets) (i : W) (fits : 0 ≤ (sizeW xs).toInt) :
    guarded4 (guarded2 byteAt) xs i = answer 4 quartet xs i := by
  exact twice 2 (by decide) (by decide) pair 16 (guarded2 byteAt) xs i (fun j => readTwo xs j fits)

theorem readEight (xs : Octets) (i : W) (fits : 0 ≤ (sizeW xs).toInt) :
    guarded8 (guarded4 (guarded2 byteAt)) xs i = answer 8 octetGroup xs i := by
  exact twice 4 (by decide) (by decide) quartet 32 (guarded4 (guarded2 byteAt)) xs i (fun j => readFour xs j fits)

theorem byteLength (xs : Octets) (fits : xs.length < 2^63) :
    (sizeW xs).toInt = (xs.length : Int) := by
  have h := @BitVec.toInt_ofNat 64 xs.length
  exact h.trans (Int.bmod_eq_of_le (by omega) (by omega))

def required (d : W) (bits : Byte) (xs : Octets) (i : W) : Answer :=
  if 0 ≤ i.toInt ∧ i.toInt + d.toInt ≤ (xs.length : Int) then
    .inr (bits xs i, i+d)
  else eof

theorem allReads (xs : Octets) (i : W) (fits : xs.length < 2^63) :
    guarded2 byteAt xs i = required 2 pair xs i ∧
    guarded4 (guarded2 byteAt) xs i = required 4 quartet xs i ∧
    guarded8 (guarded4 (guarded2 byteAt)) xs i = required 8 octetGroup xs i := by
  have len := byteLength xs fits
  have safe : 0 ≤ (sizeW xs).toInt := by omega
  rw [readEight xs i safe, readFour xs i safe, readTwo xs i safe]
  simp only [answer, legal, required, len, and_self]

-- The following arguments use a symbolic list and do not allocate the bytes.
theorem zeroRead (n : Nat) (i : W) : byteAt (List.replicate n 0) i = 0 := by
  unfold byteAt octet readAt
  rw [List.getElem?_replicate]
  split <;> first | rfl | split <;> rfl

def finalWrap (xs : Octets) : Prop :=
  old4 (old2 byteAt) xs 9223372036854775804 = .inr (0,9223372036854775808) ∧
  old8 (old4 (old2 byteAt)) xs 9223372036854775800 = .inr (0,9223372036854775808) ∧
  answer 4 quartet xs 9223372036854775804 = eof ∧ answer 8 octetGroup xs 9223372036854775800 = eof

theorem wraps (xs : Octets) (size : sizeW xs = 9223372036854775807)
    (zeros : ∀ i, byteAt xs i = 0) : finalWrap xs := by
  unfold finalWrap old8 old4 old2 answer octetGroup quartet pair
  simp only [zeros, size]
  decide +kernel

theorem lastHalfWrap : ∃ xs, xs.length = 9223372036854775807 ∧ finalWrap xs := by
  let n : Nat := 9223372036854775807
  let xs : Octets := List.replicate n 0
  have size : sizeW xs = 9223372036854775807 := by
    unfold sizeW xs
    rw [List.length_replicate]
    rfl
  exact ⟨xs, List.length_replicate, wraps xs size (zeroRead n)⟩
"""


def kernel_test(root, old, new):
    body, deps = projection(old["bin.byte_u"], {})
    require(not deps and new["bin.byte_u"] == old["bin.byte_u"], "different underlying lookup")
    lines = [PRELUDE, f"def byteAt (x0 : Octets) (x1 : W) : W := {body}", MODELS]
    for prefix, nodes in (("old", old), ("guarded", new)):
        refs = {"#" + n["node_id"]: n for n in nodes.values()}
        for index, width in enumerate(WIDTHS):
            body, deps = projection(nodes[READERS[index+1]], refs)
            dep, = deps
            require(dep["bind"] == READERS[index], "changed half-reader reference")
            ty = "Byte" if index == 0 else "Reader"
            arg = dep["bind"].replace(".", "_")
            lines.append(f"def {prefix}{width} ({arg} : {ty}) (x0 : Octets) (x1 : W) : Answer := {body}")
    claims = {"cursor", "readTwo", "twice", "readFour", "readEight", "zeroRead",
              "wraps", "lastHalfWrap", "byteLength", "allReads"}
    lines += [THEOREMS, *("#print axioms " + c for c in sorted(claims))]
    path = root / "ReadWidths.lean"
    path.write_text("\n".join(lines) + "\n")
    proc = subprocess.run(["lean", "+" + VERSION, "-j1", path.name], cwd=root,
                          env=dict(os.environ, LEAN_NUM_THREADS="1", LEAN_PATH=str(root)), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=60, text=True)
    require(proc.returncode == 0 and "sorry" not in proc.stdout, proc.stdout[:1700])
    printed = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                         proc.stdout, re.M)
    require(len(printed) == len(claims) and {n for n, _ in printed} == claims, proc.stdout[:800])
    axioms = {a for _, used in printed for a in used.split(", ") if a}
    require(axioms <= {"propext", "Quot.sound", "Classical.choice"}, sorted(axioms))
    return dict(version=VERSION, claims=sorted(claims), axioms=sorted(axioms), test_sha256=digest(path),
                scope="inspected_decoders_with_representable_lengths_and_shared_byte_lookup")


def fixture(image, guarded):
    """Compute expected answers from signed cursor arithmetic and exact slices."""
    lines = ["!bf2 widths", f'!use "{image.name}" ({" ".join("@" + n for n in READERS)})',
             "type Read = (+ S (* I I))"]
    cases = {}

    def expect(label, value, should_pass=True):
        name = f"{label}_{width}"
        lines.append(f"test {name}: (assert (== (@{reader} b\"{data.hex()}\" {start}) {value}))")
        cases[name] = should_pass

    for width, reader in zip(WIDTHS, OLD):
        data, start = b"", HIGH
        expect("eof", f'(err Read "{EOF}")', guarded or width > 2)
        if not guarded:
            # u16 accepts the wrapped result. The two wider readers mask this
            # particular overflow since the next half starts at a negative index.
            expect("wrap", f"(ok Read (tup 0 {HIGH+width-(1 << 64)}))", width == 2)
        block = bytes.fromhex("123456789abcdef0")[:width]
        for label, data, start in [
            ("negative", block, -(1 << 63)), ("first_short", block[:width//2-1], 0),
            ("last_short", block[:-1], 0), ("exact", block, 0), ("offset", b"\xff"+block+b"\xff", 1),
            ("top", bytes(width-1)+b"\x80", 0), ("ones", b"\xff"*width, 0),
        ]:
            if start < 0 or start + width > len(data):
                expect(label, f'(err Read "{EOF}")')
            else:
                word = int.from_bytes(data[start:start+width], "little", signed=width == 8)
                expect(label, f"(ok Read (tup {word} {start+width}))")
    return "\n".join(lines) + "\n", cases


def check_report(run, image, pid, cases):
    ok = all(cases.values())
    report = run("run", image, "--no-cache", fail=not ok)
    results = {t["name"]: t for t in report["tests"]}
    require(report["program_id"] == pid and report["success"] is ok
            and len(report["tests"]) == len(cases) and results.keys() == cases.keys(), ("width tests", report))
    for name, desired in cases.items():
        row = results[name]
        require(row["status"] == "passed" if desired else
                row["status"] == "failed" and row["diagnostic"]["code"] == "E_TEST_ASSERT", row)
    return dict(program_id=pid, image_sha256=digest(image), cases=len(cases),
                expected_failures=sorted(n for n, ok in cases.items() if not ok))


def wrong_shifts(run, guest, root, image, pins):
    """Change one actual shift per clone, keeping each clone's own callee correct."""
    src, bad = root / "bad.json", root / "bad.bf"
    doc = run("inspect", image, "--source")
    rows = doc["declarations"]
    selected = {}
    for width, name in zip(WIDTHS, pins):
        fn, = [f for f in rows if f.get("bind") == name]
        wrong = deepcopy(fn)
        wrong["bind"] = "wrong." + name
        shift, = [i for b in wrong["body"]["b"] for i in b["i"] if i[1] == "shl"]
        require(shift[3] == width * 4, shift)
        shift[3] += 1
        rows.append(wrong)
        test = f"offset_{width}"
        check, = [f for f in rows if f.get("bind") == test]
        call, = [i for b in check["body"]["b"] for i in b["i"] if i[1] == "call"]
        require(call[2] == "@" + name, call)
        call[2] = "@" + wrong["bind"]
        selected[test] = False
    doc["declarations"] = [n for n in rows if n["k"] != "test" or n["bind"] in selected]
    src.write_text(json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n")
    built = run("self-build", src, bad, "--compiler", guest, "--cross-check")
    view = run("inspect", bad)
    nodes = select(view, pins)
    require(built["success"] and built["cross_checked"] and built["sha256"] == digest(bad)
            and built["program_id"] == view["program_id"], built)
    for name in pins:
        changed, = [n for n in view["declarations"] if n.get("bind") == "wrong." + name]
        expected = deepcopy(nodes[name])
        expected["bind"] = changed["bind"]
        expected["node_id"] = changed["node_id"]
        shift, = [i for b in expected["body"]["b"] for i in b["i"] if i[1] == "shl"]
        shift[3] += 1
        require(changed == expected and changed["node_id"] != pins[name], name)
    return check_report(run, bad, view["program_id"], selected)


def check_widths(cli, guest, root, module, lean, guarded):
    folder = root / "widths"
    folder.mkdir(exist_ok=True)
    image = root / "guarded" / "progress.bf"
    require(guarded["program_id"] == PROGRAM and guarded["candidate_sha256"] == digest(image) == IMAGE
            and guarded["strict"] == "proven" and all(guarded["proved_functions"][n] == pin
                                                      for n, pin in NEW.items()), "unproved guarded readers")

    def run(*args, fail=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, capture_output=True, timeout=90,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest), LEAN_NUM_THREADS="1"))
        require(proc.returncode == int(fail), (args, proc.stdout[:700], proc.stderr[:700]))
        row = json.loads(proc.stdout)
        require(not row.get("omitted"), "incomplete width evidence")
        return row

    view = run("inspect", image)
    require(view["program_id"] == PROGRAM, "wrong guarded program")
    old, new = select(module, OLD), select(view, NEW)
    linked = {}
    for label, compiler, nodes, pins in (("v3", guest, old, OLD), ("guarded", image, new, NEW)):
        src, raw = (folder / (label + s) for s in (".bfc", ".bf"))
        text, cases = fixture(compiler, label == "guarded")
        src.write_text(text)
        build = run("assemble", src, raw, "--link", compiler)
        inspection = run("inspect", raw)
        require(build["success"] and not build["diagnostics"] and build["guest"]["cross_checked"]
                and build["guest"]["compiler_sha256"] == digest(guest) and build["guest"]["sha256"] == digest(raw)
                and build["guest"]["program_id"] == inspection["program_id"] == build["program_id"]
                and select(inspection, pins) == nodes, "changed linked width readers")
        linked[label] = dict(fixture_sha256=digest(src), **check_report(run, raw, inspection["program_id"], cases))
    wrong = wrong_shifts(run, guest, folder, folder / "guarded.bf", NEW)
    kernel = kernel_test(folder, old, new) if lean else None
    return dict(covered=NEW if kernel else {}, kernel=kernel, harness_sha256=digest(Path(__file__)),
                candidate_sha256=IMAGE, program_id=PROGRAM, v3_nodes=OLD, linked=linked, wrong_shifts=wrong)
