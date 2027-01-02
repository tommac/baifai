"""Tie the guarded decimal parser to the CLI's separate integer-token test.

All input bytes and every signed cursor enter the raw result theorem.
Checked signed loops implement the classifier's ranges and folds. The
CLI token routing result requires a complete delimited signed digit token.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require
from self_proof_dispatch import projection, replay
from self_proof_lean import VERSION
from self_proof_signed import BYTE, NEW

PROOF = Path(__file__).with_suffix(".lean")
CORE = PROOF.parents[1] / "toolchain/cli_core.bfc"
RANGE = "__comb.range"
LEX = "__comb.fold.number_step.i.i.y"
BOUNDS = "__comb.fold.fits_step.i.T2_b_i_.y_i"
NODES = {
    "bin.byte_u": BYTE,
    "number_step": "32ce0951dea26c20f75482f437330bf7335a61c76ce81563aea37e6e88d03368",
    "fits_step": "2fa6c3cd9296e1372c86d02cdf39ba3df5fc9bb20421070506385003fcf775f8",
    "number_kind": "d27af9be4e86b35ce55f9a93cd0b759fb94c1d3de9891a5c0d23558def7920cc",
    "token_at": "30bb43931ec5beec8100bcacb014b1220ae7b686f64631343324215d2358d262",
    "text_at": "9414c9f87907c879ede66b7f4cffb35ab483c1b9d8ec278123d545753cf38f25",
    "number_end": "5d9ed3075166ed9b0b711c23396816e6cb60a61fe48ebf3668888c68d701bff0",
    "is_number_byte": "006c401102fe68eb7ca8211171ac673fb190872acee1d6208a7003cb4002080c",
    "from_zero": "61a930b40d34c8360b8308095f73bb904a1420874bbd7e6cb15adb4ed87ffc35",
    RANGE: "2b361ee2f55b0f2e93262a092fcb8e73db2da39667c7cf3a34507928d05b4be7",
    LEX: "cc87942ba27cc65039017392e8ca4f9d6816ab720f3c1e0df584846af63a93da",
    BOUNDS: "acf884f6e30be67eb42abe028f3de5e980407f9f52cdb75c78e59c9889cc2007",
}
CLAIMS = """
expansion unsigned range maximal splitDigits tailExact parseExact hasToken parsedIff cursor
letterExact growExact forBytes firstDigit laterDigit restDigits grammar stale lastCarry
rangeFold rangeWord classifyExact capacity signIdent driver connected admitted rejectPadding
guardedCounterexample space increase produceExact generatedExact collectExact indexCount foldedRange
loopAgreement rankExact segment routed
""".split()
SCOPE = ("Integer prefix, exact signed value and maximal cursor in guarded SSA. "
         "CLI token path on delimited signed digit tokens under pinned SSA projections "
         "including manually modeled loops. Requires signed-representable lengths. "
         "Whole-document parsing, runtime execution and unguarded export validation "
         "are outside this proof.")


def core(folder, cli, guest):
    def run(*args):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=90)
        require(proc.returncode == 0, proc.stdout[:650])
        row = json.loads(proc.stdout)
        require(not row.get("omitted"), "omitted decimal classifier")
        return row

    image = folder / "decimal-core.bf"
    report = run("assemble", CORE, image)
    built = report["guest"]
    require(report["success"] is built["success"] is built["cross_checked"] is True
            and not report["diagnostics"] and not report["holes"] and not built.get("omitted")
            and built["partial"] is False and built["compiler_sha256"] == digest(guest)
            and built["sha256"] == digest(image), "different decimal core build")
    view = run("inspect", image)
    require(view["program_id"] == built["program_id"] == report["program_id"]
            and view["partial"] is False and view["ir_version"] == 2, "different decimal inspection")
    selected = [fn for fn in view["declarations"] if fn.get("bind") in NODES]
    nodes = {f["bind"]: f for f in selected}
    require(len(selected) == len(nodes) == len(NODES), "incomplete decimal core")
    for name, pin in NODES.items():
        f = nodes[name]
        require(set(f) == {"eff", "k", "in", "bind", "out", "body", "node_id"}
                and f["k"] == "fn" and not f["eff"] and f["node_id"] == pin
                and view["aliases"][name] == "#" + pin, ("different decimal call", name))
    return nodes, image


def emit(nodes):
    refs = {"#" + f["node_id"]: f for f in nodes.values()}
    # The first read is identical in the two payload transitions.
    head = 'let r0 : W := bin_byte_u x2 x1; '
    letters, calls = projection(nodes["number_step"], refs)
    require({c["bind"] for c in calls} == {"bin.byte_u"} and letters.startswith(head), "different lexical reader")
    bound, calls = projection(nodes["fits_step"], refs)
    require({c["bind"] for c in calls} == {"bin.byte_u"} and bound.startswith(head), "different range reader")
    result, calls = projection(nodes["number_kind"], refs)
    require({c["bind"] for c in calls} == {RANGE, LEX, BOUNDS, "bin.byte_u"}, "different number classifier")
    return ("def number_step (x0 x1 : W) (x2 : Octets) : W := " + letters +
            "\ndef letter (x0 r0 : W) : W := " + letters[len(head):] +
            "\ndef fits_step (x0 : Bool × W) (x1 : W) (x2 : Octets) (x3 : W) : Bool × W := " + bound +
            "\ndef grow (x0 : Bool × W) (r0 x3 : W) : Bool × W := " + bound[len(head):] +
            "\n", "def number_kind (x0 : Octets) : W := " + result + "\n")


def routing(nodes):
    refs = {"#" + f["node_id"]: f for f in nodes.values()}
    rule = deepcopy(nodes["token_at"])
    op = rule["body"]["b"][3]["i"][1]
    require(op == [9, "bytes_slice", "$0", "$1", "%8"], "different token slice")
    op[1:2] = ["call", "#readSlice"]
    refs["#readSlice"] = {"bind": "readSlice", "in": ["bytes", "i64", "i64"], "out": {"sum": ["unit", "bytes"]}}
    route, calls = projection(rule, refs)
    number, _ = projection(nodes["is_number_byte"], refs)
    clamp, _ = projection(nodes["from_zero"], refs)
    return ("def from_zero (x0 : W) : W := " + clamp + "\ndef is_number_byte (x0 : W) : Bool := " + number + "\n",
            "def token_at (text_at : Octets → W → W × W) (x0 : Octets) (x1 : W) : W × W := " +
            route.replace("number_kind ", "actualKind ").replace("let r14 :", "let _r14 :") + "\n")


# Each right-hand side holds for the inspected graph. Change one typed operand
# or comparison in that graph. A timeout or unrelated type error must fail.
CHANGES = [
    ("number_step", 16, 3, 49, "0 0 [48] = 2"),
    ("number_step", 20, 3, 2, "2 0 [50] = 9"),
    ("fits_step", 6, 1, "lt", "(true,922337203685477580) 0 [55] 7 = (true,9223372036854775807)"),
    ("fits_step", 6, 1, "ge", "(true,922337203685477580) 0 [57] 8 = (false,0)"),
    ("fits_step", 3, 1, "gt", "(true,9223372036854775808) 0 [48] 8 = (false,0)"),
    ("number_kind", 9, 2, "2d31", "[45,48] = 2"),
    ("is_number_byte", 1, 3, 56, "57 = true"),
    ("token_at", 3, 3, 44, "(fun _ _ => (0,0)) [45,49,44] 0 = (2,0)"),
]


def control_script(nodes):
    good, bad, expected = [], [], []
    for j, (name, reg, col, new, args) in enumerate(CHANGES):
        good.append(f"theorem control{j} : DecimalResult.{name} {args} := by rfl")
        altered = deepcopy(nodes)
        inst, = [row for b in altered[name]["body"]["b"] for row in b["i"] if row[0] == reg]
        require(inst[col] != new, ("empty decimal mutation", name, reg))
        inst[col] = new
        steps, kind = emit(altered)
        scan, route = routing(altered)
        line, = [s for s in (steps + kind + scan + route).splitlines() if s.startswith("def " + name + " ")]
        bad.append(line.replace("def " + name + " ", f"def changed{j} "))
        expected.append(len(bad) + 1)
        bad.append(f"theorem reject{j} : changed{j} {args} := by rfl")
    return good, bad, expected


def check(folder, kernel, cli, guest):
    parent = folder / "Decimal.lean"
    inputs = [parent, PROOF, Path(__file__), CORE, cli, guest]
    before = list(map(digest, inputs))
    require(kernel["test_sha256"] == before[0] and kernel["version"] == VERSION
            and "exactInteger" in kernel["claims"], "missing guarded integer replay")
    nodes, image = core(folder, cli, guest)
    image_id = digest(image)
    steps, kind = emit(nodes)
    subject = PROOF.read_text().replace("-- STEPS", steps).replace("-- CLASSIFIER", kind)
    actual = (kind.replace("number_kind ", "actualKind ").replace("__comb_range ", "rangeLoop ")
              .replace("__comb_fold_number_step_i_i_y ", "lexLoop ")
              .replace("__comb_fold_fits_step_i_T2_b_i__y_i ", "fitsLoop "))
    scan, route = routing(nodes)
    subject = subject.replace("-- ACTUAL", actual).replace("-- SCAN_BYTE", scan).replace("-- ROUTE", route)
    claims = {"DecimalResult." + n for n in CLAIMS}
    good, bad, expected = control_script(nodes)
    lines = [parent.read_text(), subject, *good, *("#print axioms " + n for n in sorted(claims))]
    checked = replay(folder, "DecimalResult", lines, claims | set(kernel["claims"]), SCOPE)
    base = "\n".join(lines) + "\nopen DecimalResult\n"
    wrong = folder / "BadDecimalResult.lean"
    wrong.write_text(base + "\n".join(bad) + "\n")
    proc = subprocess.run(["lean", "+" + VERSION, "-j1", wrong.name], cwd=folder, text=True,
                          env=dict(os.environ, LEAN_PATH=str(folder)), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=90)
    errors = re.findall(r"BadDecimalResult[.]lean:(\d+):\d+: error[^:]*: ([^\n]*)", proc.stdout)
    require(proc.returncode == 1 and len(errors) == len(expected) == proc.stdout.count(": error")
            and all(int(row) == base.count("\n") + pos and "Tactic `rfl` failed" in text for (row, text), pos in zip(errors, expected)),
            ("unexpected decimal control", errors[:8], proc.stdout[-320:]))
    require(before == list(map(digest, inputs)) and image_id == digest(image),
            "changed decimal evidence")
    return dict(kernel=checked, additional_claims=sorted(claims), compiler_node=NEW,
                proof_sha256=before[1], harness_sha256=before[2], core_sha256=image_id,
                driver_nodes=NODES, rejected=len(expected), whole_driver="unproven",
                raw_leading_zero_refusal="refuted")
