"""Check the isolated signed decimal repair without replacing a compiler."""
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require, scope
from self_proof_lean import VERSION

SLICE = Path(__file__).resolve().parents[1] / "compiler/successors/signed-json.bf2.json"
SOURCE = "b12aa8fb585ceab2f4d29afed817a2c4727e4a2c597c823d6fc7f9d113e526ee"
NAME = "json.parse_int"
OLD = "7ac86feb0aaeb3decbc762d482fd3d8de618676151924a490aabbb68115eed27"
NEW = "bb4fa2ff7073062a613024f39a5116518875d41b173d339e9758b2c213782e6c"
BYTE = "83668b6d78185615964da88eeb9da0808c949fa3dfe71e1fe18ecf97355a8787"
RANGE = "E_WIRE: integer literal overflows i64"
LOW = -(1 << 63)
HIGH = (1 << 63) - 1
V3 = {
    "positiveWrap": (str(HIGH + 1), 0, (LOW, 19)),
    "negativeWrap": (str(LOW - 1), 0, (HIGH, 20)),
}
CASES = {
    "maxOk": (str(HIGH), 0, (HIGH, 19)),
    "minOk": (str(LOW), 0, (LOW, 20)),
    "tooHigh": (str(HIGH + 1), 0, RANGE),
    "tooLow": (str(LOW - 1), 0, RANGE),
    "prefixOver": ("9223372036854775810", 0, RANGE),
    "overTwice": ("18446744073709551616", 0, RANGE),
    "many": ("9" * 100, 0, RANGE),
    "prefixed": ("x-000000000000000000000042,", 1, (-42, 26)),
    "signedZero": ("-0]", 0, (0, 2)),
    "plus": ("+1", 0, "E_WIRE: invalid JSON integer"),
    "empty": ("", 0, "E_WIRE: EOF expecting number"),
    "missing": ("-", 0, "E_WIRE: missing digit after '-'"),
    "wrong": ("-a", 0, "E_WIRE: invalid JSON integer"),
    "short": ("17,", 0, (17, 2)),
    "negativeIndex": ("1", LOW, "E_WIRE: EOF expecting number"),
    "largeIndex": ("1", HIGH, "E_WIRE: EOF expecting number"),
}


def check_signed(cli, guest, root, module, lean):
    def run(*args, reject=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=60)
        row = json.loads(proc.stdout)
        require(proc.returncode == int(reject) and not row.get("omitted"), (args, str(row)[:700]))
        return row

    def tests(label, linked, expected_id, cases, reject=False):
        src, image = root / ("signed-" + label + ".bfc"), root / ("signed-" + label + ".bf")
        code = [f'!bf2 signed\n!use "{linked.name}" (@{NAME})']
        for tag, (text, index, expected) in cases.items():
            value = ("(err (+ S (* I I)) " + json.dumps(expected) + ")" if isinstance(expected, str)
                     else f"(ok (+ S (* I I)) (tup {expected[0]} {expected[1]}))")
            code.append(f'test {tag}:(assert (== (@{NAME} (str_to_bytes {json.dumps(text)}) {index}) {value}))')
        src.write_text("\n".join(code) + "\n")
        assembled = run("assemble", src, image, "--link", linked)
        view = run("inspect", image)
        require(assembled["guest"]["cross_checked"] and assembled["guest"]["sha256"] == digest(image)
                and assembled["guest"]["compiler_sha256"] == digest(guest)
                and view["aliases"][NAME] == "#" + expected_id and not view["partial"], label)
        done = run("run", image, "--no-cache", reject=reject)
        rows = done["tests"]
        require(done["program_id"] == assembled["program_id"] == view["program_id"]
                and done["success"] == (not reject) and len(rows) == len(cases)
                and {x["name"] for x in rows} == set(cases), label)
        if reject:
            require(all(x["status"] == "failed" and x["diagnostic"]["code"] == "E_TEST_ASSERT" for x in rows), rows)
        else:
            require(all(x["status"] == "passed" for x in rows), rows)
        return done["program_id"]

    require(digest(SLICE) == SOURCE and module["aliases"][NAME] == "#" + OLD
            and module["aliases"]["bin.byte_u"] == "#" + BYTE, "unreviewed decimal input")
    old = tests("v3", guest, OLD, V3)
    target = root / "signed-subject.bf"
    built = run("build-total", SLICE, target)
    require(built["success"] and built["total_proven"] and not built["diagnostics"]
            and built["proof_scope"] == scope(target, guest) and built["guest"]["cross_checked"]
            and {p["node_id"] for p in built["verification"]} == {BYTE, NEW}, "decimal safety scope")
    inspected = run("inspect", target)
    original, = [x for x in module["declarations"] if x.get("bind") == NAME]
    candidate, = [x for x in inspected["declarations"] if x.get("bind") == NAME]
    require(candidate["node_id"] == NEW and candidate["body"]["b"][:10] == original["body"]["b"][:10]
            and all(candidate[k] == original[k] for k in ("in", "out", "k", "eff"))
            and "pre" not in candidate and "post" not in candidate, "changed cursor or input requirements")
    accepted = tests("fixed", target, NEW, CASES)
    controls = {}
    for label, block, index, field, wrong, witness in [
        ("positive", 10, 3, 4, 8, "tooHigh"), ("negative", 10, 3, 3, 7, "minOk"),
        ("prefix", 10, 1, 3, -922337203685477581, "prefixOver"), ("radix", 12, 0, 3, 9, "short")
    ]:
        data = json.loads(SLICE.read_bytes())
        subject = data["declarations"][1]
        require(subject["bind"] == NAME, label)
        subject["body"]["b"][block]["i"][index][field] = wrong
        wire, out = root / ("mut-" + label + ".json"), root / ("mut-" + label + ".bf")
        wire.write_text(json.dumps(data))
        # Even the mutants are safe. A safety-only certificate cannot stand
        # in for the proof of the decimal value.
        result = run("build-total", wire, out)
        changed, = [p for p in result["verification"] if p["alias"] == NAME]
        require(result["total_proven"] and changed["node_id"] != NEW, label)
        controls[label] = tests(label, out, changed["node_id"], {witness: CASES[witness]}, reject=True)
    kernel = None
    if lean:
        script = root / "Signed.lean"
        script.write_text(CLAIMS)
        proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root, env=dict(os.environ, LEAN_PATH=str(root)),
                              text=True, timeout=60, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        expected = [f"'{n}' depends on axioms: [propext, Classical.choice, Quot.sound]"
                    for n in ("cutoff", "exactStep", "parseDigits")]
        require(proc.returncode == 0 and proc.stdout.strip().splitlines() == expected, proc.stdout[:900])
        kernel = dict(test_sha256=digest(script), version=VERSION, node_id=NEW,
                      scope="digit loop over valid decimal digits and signed cursor positions")
    return dict(v3_wrap=old, subject=NEW, tests=accepted, controls=controls, proof_scope=built["proof_scope"],
                kernel=kernel, installed=False, harness_sha256=digest(Path(__file__)))


CLAIMS = """
set_option autoImplicit false

def word (x : Int) := (x + 9223372036854775808) % 18446744073709551616 - 9223372036854775808
def bound (neg : Bool) : Int := if neg then 9223372036854775808 else 9223372036854775807
def signValue (neg : Bool) (a : Int) := if neg then -a else a

-- The implementation keeps a nonpositive accumulator so that MIN fits.
def reject (neg : Bool) (acc digit : Int) : Prop :=
  acc < -922337203685477580 ∨ (acc = -922337203685477580 ∧ digit > (if neg then 8 else 7))
instance (neg : Bool) (acc digit : Int) : Decidable (reject neg acc digit) := by
  unfold reject
  infer_instance

def magnitude : List Int → Int → Int
  | [], a => a
  | d :: ds, a => magnitude ds (10 * a + d)

def readDigits (neg : Bool) : List Int → Int → Int → Option (Int × Int)
  | [], acc, i => some (if neg then acc else word (0 - acc), i)
  | d :: ds, acc, i =>
    if reject neg acc d then none
    else readDigits neg ds (word (word (acc * 10) - d)) (word (i + 1))

theorem cutoff (neg : Bool) (a d : Int) (good : 0 ≤ d ∧ d ≤ 9) :
    reject neg (-a) d ↔ bound neg < 10 * a + d := by
  cases neg <;> simp [reject, bound] <;> omega

theorem monotoneDigits (ds : List Int) (a : Int)
    (pos : 0 ≤ a) (digits : ∀ x ∈ ds, 0 ≤ x ∧ x ≤ 9) : a ≤ magnitude ds a := by
  induction ds generalizing a with
  | nil => exact Int.le_refl _
  | cons d ds ih =>
    have hd := digits d (by simp)
    have h := ih (10 * a + d) (by omega) (fun x hx => digits x (by simp [hx]))
    rw [magnitude]
    omega

theorem exactStep (neg : Bool) (a d : Int) (good : 0 ≤ d ∧ d ≤ 9)
    (pos : 0 ≤ a) (fits : 10 * a + d ≤ bound neg) :
    word (word (-a * 10) - d) = -(10 * a + d) := by
  cases neg <;> simp [bound] at fits <;> unfold word <;> omega

theorem parseDigits (neg : Bool) (ds : List Int) (a i : Int) (pos : 0 ≤ a)
    (fits : a ≤ bound neg) (digits : ∀ x ∈ ds, 0 ≤ x ∧ x ≤ 9)
    (start : 0 ≤ i) (stop : i + ds.length ≤ 9223372036854775807) :
    readDigits neg ds (-a) i =
      if magnitude ds a ≤ bound neg then some (signValue neg (magnitude ds a), i + ds.length)
      else none := by
  induction ds generalizing a i with
  | nil =>
    rw [readDigits, magnitude, ite_eq_left fits]
    cases neg <;> simp [signValue, word, bound] at * <;> omega
  | cons d ds ih =>
    have hd := digits d (by simp)
    have rest : ∀ x ∈ ds, 0 ≤ x ∧ x ≤ 9 := fun x hx => digits x (by simp [hx])
    have next : 0 ≤ 10 * a + d := by omega
    rw [readDigits, magnitude, List.length_cons]
    rw [List.length_cons] at stop
    split
    · next h =>
      have cut := (cutoff neg a d hd).mp h
      have grow := monotoneDigits ds (10 * a + d) next rest
      rw [ite_eq_right (by omega)]
    · next h =>
      have ok : 10 * a + d ≤ bound neg := by
        have := mt (cutoff neg a d hd).mpr h
        omega
      have cursor : word (i + 1) = i + 1 := by unfold word; omega
      rw [exactStep neg a d hd pos ok, cursor,
          ih (10 * a + d) (i + 1) next ok rest (by omega) (by omega)]
      congr 1
      all_goals simp; omega

#print axioms cutoff
#print axioms exactStep
#print axioms parseDigits
"""
