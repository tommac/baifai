"""The actual string-token behavior, including a separate open grammar witness.

Check chunk selection, escape bytes, error order and cursor advancement under
signed word semantics. This equation explicitly preserves the raw newline
counterexample. It is not evidence of strict JSON grammar compliance.
"""
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require
from self_proof_dispatch import PRELUDE, check_suite, projection, replay
from self_proof_traversals import WALK

NAME = "json.parse_string"
PINS = {NAME: "f256b1f04f2134eb3352679e52665d7c6aa0541355ddf070889b73ca359da563"}
U8, SLICE, BYTE = "bin.u8", "bin.slice_u", "bin.byte_u"
NIBBLE, BMP = "bin.hex_nibble", "json.utf8_encode_bmp"
HELPERS = {
    U8: "490121cf9c89521841a94fc8f50c11fed517296459673909611d7dadd5ae4de3",
    SLICE: "67f92989bad0b45d94a543d4a8e3c2fb2673df6c0c8523f716cfdabb3d9aaffb",
    BYTE: "83668b6d78185615964da88eeb9da0808c949fa3dfe71e1fe18ecf97355a8787",
    NIBBLE: "148081cba581b5d83ef3b0a953c763155e407affcf1a2ff3a6f9bd1dc11676ec",
    BMP: "e58fbf7dfdf7c5cc3bfd7f944c42d2bf41ef29cf1222686f9099e6ec34ad4e99",
}
CASES = {NAME: ("stringResult", 'b"22415c6e5c753030343222" 0',
                r'(ok (+ S (* S I)) (tup "A\nB" 11))', (50, 3, 9))}

BYTES = """
abbrev Response := Sum String (String × W)
def bin_u8 (x : W) : Octets := [x.setWidth 8]
def bin_slice_u (xs : Octets) (lo hi : W) : Octets :=
  if 0 ≤ lo.toInt ∧ lo.toInt ≤ hi.toInt ∧ hi.toInt ≤ xs.length then
    (xs.take hi.toNat).drop lo.toNat else []
"""

STRINGS = r"""
theorem rawControl : json_parse_string [34,10,34] 0 = some (.inr ("\n",3)) := by
  decide +kernel

abbrev Chunk := W × Octets
abbrev Move := Sum Response (W × Chunk × W)

def escaped (b : W) : W :=
  if b == 34 then 34 else if b == 92 then 92 else if b == 47 then 47 else
  if b == 98 then 8 else if b == 102 then 12 else if b == 110 then 10 else
  if b == 114 then 13 else if b == 116 then 9 else -1

def emitText (xs : Octets) (i : W) (data : Octets) : Move :=
  .inr (i,(i,data),sizeW xs-i)

def hexAt (xs : Octets) (i : W) := bin_hex_nibble (bin_byte_u xs i)
def badHex : Move := .inl (.inl "E_WIRE: bad \\u hex")

def unicodeEscape (xs : Octets) (i : W) (out : Octets) : Move :=
  let stop := i+6
  if (sizeW xs).slt stop then .inl (.inl "E_WIRE: truncated \\uXXXX escape")
  else
    match hexAt xs (i+2) with
    | none => badHex
    | some a =>
      match hexAt xs (i+3) with
      | none => badHex
      | some b =>
        match hexAt xs (i+4) with
        | none => badHex
        | some c =>
          match hexAt xs (i+5) with
          | none => badHex
          | some d =>
            let cp := ((a <<< 12) ||| (b <<< 8)) ||| ((c <<< 4) ||| d)
            emitText xs stop (out ++ json_utf8_encode_bmp cp)

def scan (xs : Octets) (i : W) (chunk : Chunk) (_ : W) : Move :=
  if (sizeW xs).sle i then .inl (.inl "E_WIRE: unterminated JSON string")
  else
    let c := bin_byte_u xs i
    let out := chunk.2 ++ bin_slice_u xs chunk.1 i
    if c == 34 then
      match decodeUtf8 out with
      | none => .inl (.inl "E_WIRE: invalid UTF-8 in JSON string")
      | some text => .inl (.inr (text,i+1))
    else if c == 92 then
      match octet xs (i+1) with
      | none => .inl (.inl "E_WIRE: trailing backslash in string")
      | some kind =>
        if kind == 117 then unicodeEscape xs i out
        else
          let e := escaped kind
          if e.slt 0 then .inl (.inl "E_WIRE: invalid JSON string escape")
          else emitText xs (i+2) (out ++ bin_u8 e)
    else .inr (i+1,chunk,sizeW xs-(i+1))

def start (xs : Octets) (i : W) :=
  let k := sizeW xs - i
  if k.slt 0 then (0 : W) else k

theorem actual (xs : Octets) (i : W) : json_parse_string xs i =
    match octet xs i with
    | none => some (.inl "E_WIRE: EOF expecting string")
    | some c =>
      if c == 34 then walk (scan xs) (steps (i+1) (sizeW xs)+1) (i+1) (i+1,[]) (start xs (i+1))
      else some (.inl "E_WIRE: expected '\"'") := by rfl

theorem inBounds (xs : Octets) (i : W) (ok : octet xs i ≠ none) :
    0 ≤ i.toInt ∧ i.toInt < xs.length := by
  have range := BitVec.toInt_lt (x:=i)
  unfold octet readAt at ok
  split at ok
  · simp at ok
  · rename_i ge
    have eq := congrArg BitVec.toNat (BitVec.ofInt_toInt (x:=i))
    rw [BitVec.toNat_ofInt] at eq
    have found : i.toNat < xs.length := by
      apply Classical.byContradiction
      intro h
      rw [List.getElem?_eq_none (by omega)] at ok
      exact ok rfl
    omega

theorem hexBounds (xs : Octets) (i : W) (ok : hexAt xs i ≠ none) :
    0 ≤ i.toInt ∧ i.toInt < xs.length := by
  apply inBounds
  intro h
  unfold hexAt bin_byte_u at ok
  rw [h] at ok
  exact ok rfl

theorem longEscape (xs : Octets) (i : W) (data : Octets) (j : W) (s : Chunk) (m : W)
    (moved : unicodeEscape xs i data = .inr (j,s,m)) :
    j = i+6 ∧ 0 ≤ (i+5).toInt ∧ (i+5).toInt < xs.length := by
  unfold unicodeEscape at moved
  dsimp only at moved
  split at moved <;> try contradiction
  cases h2 : hexAt xs (i+2) <;> rw [h2] at moved <;> try contradiction
  cases h3 : hexAt xs (i+3) <;> simp only [h3] at moved <;> try contradiction
  cases h4 : hexAt xs (i+4) <;> simp only [h4] at moved <;> try contradiction
  cases h5 : hexAt xs (i+5) <;> simp only [h5] at moved <;> try contradiction
  refine ⟨?_,hexBounds xs (i+5) (by rw [h5]; simp)⟩
  injection moved with eq
  exact (congrArg Prod.fst eq).symm

theorem boundedStep (xs : Octets) (i : W) (s : Chunk) (m j : W) (t : Chunk) (n : W)
    (moved : scan xs i s m = .inr (j,t,n)) :
    (sizeW xs).toInt > i.toInt ∧
    (j = i+1 ∨ (j = i+2 ∧ 0 ≤ (i+1).toInt ∧ (i+1).toInt < xs.length) ∨
     (j = i+6 ∧ 0 ≤ (i+5).toInt ∧ (i+5).toInt < xs.length)) := by
  unfold scan at moved
  split at moved <;> try contradiction
  rename_i less
  have hi : (sizeW xs).toInt > i.toInt := by rw [BitVec.sle_eq_decide] at less; simp only [decide_eq_true_eq] at less; omega
  refine ⟨hi,?_⟩
  dsimp only at moved
  split at moved
  · split at moved <;> contradiction
  split at moved
  · cases h : octet xs (i+1) <;> rw [h] at moved <;> try contradiction
    dsimp only at moved
    split at moved
    · exact .inr (.inr (longEscape xs i _ j t n moved))
    ·
      split at moved <;> try contradiction
      refine .inr (.inl ⟨?_,inBounds xs (i+1) (by rw [h]; simp)⟩)
      injection moved with eq
      exact (congrArg Prod.fst eq).symm
  · injection moved with eq
    exact .inl (congrArg Prod.fst eq).symm

theorem stepRange (xs : Octets) (i : W) (s : Chunk) (m j : W) (t : Chunk) (n : W)
    (moved : scan xs i s m = .inr (j,t,n))
    (fits : (sizeW xs).toInt = xs.length) (ok : 0 ≤ i.toInt) :
    i.toInt < j.toInt ∧ j.toInt ≤ xs.length := by
  have := BitVec.toInt_lt (x:=sizeW xs)
  obtain ⟨lt, shape⟩ := boundedStep xs i s m j t n moved
  have one : (i+1).toInt = i.toInt + 1 := by
    rw [BitVec.toInt_add,show (1 : W).toInt = 1 by decide,Int.bmod_eq_of_le (by omega) (by omega)]
  rcases shape with rfl | ⟨rfl,a,b⟩ | ⟨rfl,a,b⟩
  · omega
  · rw [BitVec.toInt_add,show (2 : W).toInt = 2 by decide,Int.bmod_eq_of_le (by omega) (by omega)]
    omega
  · rw [BitVec.toInt_add,show (5 : W).toInt = 5 by decide,Int.bmod_def] at a b
    have five : i.toInt + 5 < xs.length := by
      split at a <;> split at b <;> omega
    rw [BitVec.toInt_add,show (6 : W).toInt = 6 by decide,Int.bmod_eq_of_le (by omega) (by omega)]
    omega

def chunks (xs : Octets) : Nat → W → Chunk → Response
  | 0, _, _ => .inl "exhausted"
  | fuel+1, i, state =>
    match scan xs i state 0 with
    | .inl r => r
    | .inr (j,next,_) => chunks xs fuel j next

theorem noExhaustion (xs : Octets) (fits : (sizeW xs).toInt = xs.length)
    (fuel : Nat) (i rank : W) (s : Chunk) (ok : 0 ≤ i.toInt)
    (enough : steps i (sizeW xs) < fuel) :
    walk (scan xs) fuel i s rank = some (chunks xs fuel i s) := by
  induction fuel generalizing i s rank with
  | zero => omega
  | succ k ih =>
    rw [walk,chunks, show scan xs i s rank = scan xs i s 0 by rfl]
    cases h : scan xs i s 0 with
    | inl r => rfl
    | inr p =>
      rcases p with ⟨j,t,n⟩
      have range := stepRange xs i s 0 j t n h fits ok
      exact ih j n t (by omega) (by unfold steps at *; omega)

def token (xs : Octets) (i : W) : Response :=
  match octet xs i with
  | none => .inl "E_WIRE: EOF expecting string"
  | some c =>
    if c == 34 then chunks xs (steps (i+1) (sizeW xs)+1) (i+1) (i+1,[])
    else .inl "E_WIRE: expected '\"'"

theorem stringResult (xs : Octets) (i : W) (len : xs.length < 2^63) :
    json_parse_string xs i = some (token xs i) := by
  have fits : (sizeW xs).toInt = xs.length :=
    (@BitVec.toInt_ofNat 64 xs.length).trans (Int.bmod_eq_of_le (by omega) (by omega))
  rw [actual,token]
  cases h : octet xs i with
  | none => rfl
  | some c =>
    have startOk := inBounds xs i (by rw [h]; simp)
    dsimp only
    split
    · apply noExhaustion _ fits
      · rw [BitVec.toInt_add,show (1 : W).toInt = 1 by decide,Int.bmod_eq_of_le (by omega) (by omega)]
        omega
      · omega
    · rfl

-- The six-byte lookahead wraps near the upper bound. It still cannot
-- consume a missing digit, but the first error changes from truncated to bad hex.
theorem lookahead (xs : Octets)
    (len : sizeW xs = 9223372036854775807)
    (quote : octet xs 9223372036854775804 = some 34)
    (slash : octet xs 9223372036854775805 = some 92)
    (u : octet xs 9223372036854775806 = some 117)
    (missing : octet xs 9223372036854775807 = none) :
    json_parse_string xs 9223372036854775804 = some (.inl "E_WIRE: bad \\u hex") := by
  rw [actual, quote]
  dsimp only
  rw [walk,scan]
  have one : (9223372036854775804 : W) + 1 = 9223372036854775805 := by decide
  have two : (9223372036854775805 : W) + 1 = 9223372036854775806 := by decide
  have three : (9223372036854775805 : W) + 2 = 9223372036854775807 := by decide
  have first : bin_byte_u xs 9223372036854775805 = 92 := by unfold bin_byte_u; rw [slash]
  have gap : hexAt xs 9223372036854775807 = none := by unfold hexAt bin_byte_u; rw [missing]; rfl
  simp only [one,two,three,len,first,u,unicodeEscape,gap]
  rfl

theorem longPad (pad : Octets) (length : pad.length = 9223372036854775804) : ∃ xs, xs.length = 9223372036854775807 ∧
    json_parse_string xs 9223372036854775804 = some (.inl "E_WIRE: bad \\u hex") := by
  let xs : Octets := pad ++ [34,92,117]
  have size : xs.length = 9223372036854775807 := by
    rw [show xs = pad ++ [34,92,117] by rfl,List.length_append,length]
    rfl
  refine ⟨xs,size,lookahead xs (by unfold sizeW; rw [size]; rfl) ?_ ?_ ?_ ?_⟩
  all_goals
    unfold octet readAt xs
    rw [ite_eq_right (by decide), List.getElem?_append_right (by rw [length]; decide),length]
    decide +kernel

theorem wrappedLookahead : ∃ xs, xs.length = 9223372036854775807 ∧
    json_parse_string xs 9223372036854775804 = some (.inl "E_WIRE: bad \\u hex") :=
  longPad (List.replicate 9223372036854775804 0) List.length_replicate
"""


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK.split("def positions")[0], BYTES]
    for name, sig, deps in [
        (BYTE, "(x0 : Octets) (x1 : W) : W", set()),
        (NIBBLE, "(x0 : W) : Option W", set()),
        (BMP, "(x0 : W) : Octets", {U8}),
        (NAME, "(x0 : Octets) (x1 : W) : Option Response", set(HELPERS)),
    ]:
        body, actual = projection(nodes[name], refs, (5, "%0") if name == NAME else None)
        require({d["bind"] for d in actual} == deps, ("changed scanner calls", name))
        lines.append(f"def {name.replace('.', '_')} {sig} := {body}")
    lines.append(STRINGS)
    claims = {"rawControl", "actual", "inBounds", "hexBounds", "longEscape", "boundedStep",
              "stepRange", "noExhaustion", "stringResult", "lookahead", "longPad", "wrappedLookahead"}
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, "Scanner", lines, claims, "string_scanner_with_word_lookahead_and_permissive_raw_bytes")


def newline(cli, guest, root, module):
    def run(*args, fail=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=90)
        row = json.loads(proc.stdout)
        require(proc.returncode == int(fail) and not row.get("omitted"), (args, proc.stdout[:700]))
        return row

    src, raw = (root / ("raw-newline" + suffix) for suffix in (".bfc", ".bf"))
    src.write_text(r"""
!bf2 stringcheck
!use "rebuilt.bf" (@json.parse_string)
type Output = (+ S (* S I))
test observed: (assert (== (@json.parse_string b"220a22" 0) (ok Output (tup "\n" 3))))
test must_reject: (assert (not (== (@json.parse_string b"220a22" 0) (ok Output (tup "\n" 3)))))
""")
    build = run("assemble", src, raw, "--link", guest)
    view = run("inspect", raw)
    original, = [n for n in module["declarations"] if n.get("bind") == NAME]
    target, = [n for n in view["declarations"] if n.get("bind") == NAME]
    report = run("run", raw, "--no-cache", fail=True)
    rows = {row["name"]: row for row in report["tests"]}
    require(build["success"] and not build["diagnostics"] and build["guest"]["cross_checked"]
            and build["guest"]["compiler_sha256"] == digest(guest) and build["guest"]["sha256"] == digest(raw)
            and build["guest"]["program_id"] == build["program_id"] == view["program_id"] == report["program_id"]
            and not view["partial"] and target == original and target["node_id"] == PINS[NAME]
            and not report["success"] and len(report["tests"]) == len(rows) == 2
            and rows["observed"]["status"] == "passed" and rows["must_reject"]["status"] == "failed"
            and rows["must_reject"]["diagnostic"]["code"] == "E_TEST_ASSERT", "lost unescaped newline witness")
    return dict(program_id=view["program_id"], fixture_sha256=digest(src), input_hex="220a22", cursor=3,
                returned="\n", grammar="open", strict_rejection=False)


def check_scanner(cli, guest, root, module, lean, closure):
    for name, key in HELPERS.items():
        require(name in closure["proved_functions"] and module["aliases"][name] == "#" + key, name)
    report = check_suite(cli, guest, root, module, lean, CASES, PINS, kernel_test, "scanner", __file__, closure)
    report["raw_control"] = newline(cli, guest, root, module)
    return report
