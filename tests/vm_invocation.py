"""Test the two invocation procedures extracted from the rebuilt BAIFAI VM.

Translate the inspected acyclic SSA to typed Lean let/if/match equations.
Never import cached guest or Lean verdicts. The trusted projection erases
diagnostic formatting; control, result, state and argument dataflow survive.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantee_loaded import VERSION, digest, require, same

SPEC = Path(__file__).with_suffix(".lean")
IMAGE = "1a554d1fbf21597400e73e2459cf5cbab8dc7e05921b3c4d552399651d1b70db"
CLAIMS = ["bodyExact", "invocationExact", "depthRefusal", "fuelRefusal",
          "strictVariant", "returnValue", "checkedPost", "successPath", "enforcedResult"]
# Each entry joins exactly the two successors of the named fork. All other
# targets are followed directly until the join. Never select one arm statically.
JOINS = [{2: (14, "Reply"), 16: (31, "Rank"),
                     33: (36, "Blocks"), 38: (50, "Reply")},
         {0: (12, "Reply"), 2: (5, "Store"), 5: (11, "Reply"), 7: (10, "Store")}]
FIELDS = [
    {"$3": {6: "regions"}, "%12": {0: "variant", 1: "requires", 2: "ensures", 3: "body"},
     **{v: {0: "arena", 5: "depth"} for v in ("$1", "%35", "%67", "%89", "%167", "%190")}},
    {"$2": {0: "library", 1: "cfg", 5: "frames"}, "$3": {0: "key"},
     "%0": {2: "trust", 3: "trace", 5: "limit"}, "%1": {5: "id"}, "%28": {0: "id"}}]
# Decorators operate on a diagnostic only. Their projections do not manipulate
# a guest value, machine state or the diagnostic code.
DETAILS = {"@__fmt.i64_to_str", "@cat3", "@cat5", "@json_arr",
           "@vals_to_json_list", "@val_to_json", "@broken_precondition"}
CALLS = {"@vm_eval_region": "e.region", "@vm_set_cdepth": "setDepth", "@val_bool": "e.truth",
         "@val_i64": "e.int", "@get_cert": "e.cert", "@vm_record_call_trace": "e.onCall",
         "@vm_record_return_trace": "e.onReturn", "@vm_invoke_body": "bodyImpl e"}


def atom(x, block):
    if type(x) is int:
        require(-2**63 <= x < 2**63, x)
        return f"({x} : W)"
    if type(x) is bool:
        return str(x).lower()
    if x is None:
        return "()"
    if x == "^0":
        return f"p{block}"
    require(type(x) is str and re.fullmatch(r"[%$][0-9]+", x), ("operand", x))
    return ("a" if x[0] == "$" else "r") + x[1:]


def expression(fields, calls, b, op, xs):
    def a(i):
        return atom(xs[i], b)
    if op == "const_str":
        # No candidate text interpolated as program syntax.
        return json.dumps(xs[0]) if xs[0] in {
            "pre", "dec", "body", "post", "entry", "E_PRECONDITION", "E_POSTCONDITION",
            "E_RESOURCE", "E_INTERNAL", "E_DEC_NEGATIVE", "E_DEC_NOT_DECREASING"} else '""'
    if op == "call":
        name = xs[0]
        if name in DETAILS:
            return "()"
        if name in ("@diag_with_detail", "@mk_diag", "@mk_coord_region"):
            return a(1)
        if name == "@vm_fail":
            return "fail e " + " ".join(a(i) for i in (1, 2, 3, 4, 6))
        return calls[name] + " " + " ".join(a(i) for i in range(1, len(xs)))
    if op == "copy":
        return a(0)
    if op == "proj":
        index, obj = xs
        field = fields.get(obj, {0: "1", 1: "2"})[index]
        return a(1) if field == "id" else a(1) + "." + field
    if op == "map_get":
        return calls[op]+" "+a(0)+" "+a(1)
    if op == "list_len":
        return "size " + a(0)
    if op == "list_of":
        require(len(xs) == 1, "nonempty invocation list")
        return "([] : " + {3: "Blocks", 30: "List Nat", 27: "List Nat", 214: "List Saved", "i64": "Args"}[xs[0]] + ")"
    if op == "tup":
        return "(" + ", ".join(map(lambda x: atom(x, b), xs)) + ")"
    if op == "inj":
        tag, typ, _ = xs
        kind = {78: "Measure", 187: "Reply", 206: "Rank", 202: "Retry", 209: "BodyReply", 213: "Rank"}[typ]
        return f"(Sum.{['inl','inr'][tag]} {a(2)} : {kind})"
    if op == "str_concat":
        return '""'
    if op in ("le", "ge", "lt", "gt"):
        return f"decide ({a(0)} " + {"le": "≤", "ge": "≥", "lt": "<", "gt": ">"}[op] + f" {a(1)})"
    return f"{a(0)} " + {"wsub": "-", "wadd": "+", "eq": "==", "and": "&&", "or": "||"}[op] + f" {a(1)}"


def graph(fn, joins, fields, calls, signature, output, count, header, emit=expression):
    blocks = fn["body"]["b"]
    seen = set()

    def walk(b, param, end, indent):
        require(type(b) is int and 0 <= b < len(blocks), b)
        row = blocks[b]
        require(len(row["p"]) == int(param is not None), (b, param))
        if b == end:
            require(param is not None, b)
            return indent + param
        seen.add(b)
        lines = []
        if param is not None:
            lines.append(f"let p{b} := {param}")
        for dst, op, *xs in row["i"]:
            require(type(dst) is int and dst >= 0, dst)
            lines.append(f"let r{dst} := " + emit(fields, calls, b, op, xs))
        term, test, *args = row["t"]
        if term == "ret":
            require(end is None, ("early return", b))
            lines.append(atom(test, b))
        elif term == "jmp":
            idx, val = test
            require(idx > b, (idx, b))
            lines.append(walk(idx, atom(val, b), end, indent).lstrip())
        else:
            require(term in ("br", "match"), term)
            [yes], [no] = args if term == "br" else args[0]
            require(yes > b and no > b, b)
            join, ty = joins.get(b, (end, None))
            inner = indent + ("  " if ty else "")
            if ty:
                lines.append(f"let j{join} : {ty} :=")
            condition = atom(test, b)
            if term == "br":
                fork = (f"if {condition} then\n" + walk(yes, None, join, inner+"  ")
                        + "\n" + inner + "else\n" + walk(no, None, join, inner+"  "))
            else:
                fork = (f"match {condition} with\n" + inner + "| .inl x =>\n"
                        + walk(yes, "x", join, inner+"  ") + "\n" + inner + "| .inr x =>\n"
                        + walk(no, "x", join, inner+"  "))
            lines.append(("  " if ty else "") + fork)
            if ty:
                lines.append(walk(join, f"j{join}", end, indent).lstrip())
        return indent + ("\n"+indent).join(lines)

    require(same(fn["in"], signature) and fn["out"] == output and fn["eff"] == []
            and len(blocks) == count, ("signature", fn["bind"]))
    code = walk(0, None, None, "  ")
    require(seen == set(range(len(blocks))), "unvisited invocation block")
    return "def " + header + " :=\n" + code


def project(fn, k):
    header = (("invokeImpl" if k else "bodyImpl") +
              " (e : Sem) (a0 : W) (a1 : Store) (a2 : Context) (a3 : Node) (a4 : Args)" +
              " (a5 : Measure) (a6 : Bool)" + ("" if k else " (a7 : Bool)") + " : Reply")
    return graph(fn, JOINS[k], FIELDS[k], CALLS, ["i64", 97, 62, 14, 0, 78, "bool"] +
                 ([] if k else ["bool"]), 187, 13 if k else 52, header)


def depth_setter(fs):
    # depth restoration must leave all nine other VM fields untouched
    expected = [[r, "proj", j, "$0"] for r, j in enumerate([0,1,2,3,4,6,7,8,9])]
    expected += [[9, "tup", "%0", "%1", "%2", "%3", "%4", "$1", "%5", "%6", "%7", "%8"]]
    require(same(fs["vm_set_cdepth"]["body"], {"b": [dict(i=expected, p=[], t=["ret", "%9"])]}),
            "changed contract depth setter")


def equations(fs):
    depth_setter(fs)
    return "\n\n".join(project(fs[name], i) for i, name in enumerate(["vm_invoke_body", "vm_invoke_fn"]))


def render(fs):
    return SPEC.read_text().replace("-- PROJECTED_EQUATIONS", equations(fs)) + "".join(
        f"\n#print axioms Invocation.{name}" for name in CLAIMS) + "\n"


def kernel(root, fs, name, refused=None):
    f = root / (name + ".lean")
    f.write_text(render(fs))
    p = subprocess.run(["lean", "+" + VERSION, "-j1", "-R", root, "-o", f.with_suffix(".olean"), f],
                       cwd=root, env=dict(os.environ, LEAN_PATH=str(root)), text=True, timeout=90,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if refused:
        # Only count loss of definitional equality, never a syntax or tool error.
        lines = [i for i, line in enumerate(f.read_text().splitlines(), 1)
                 if line.startswith("theorem " + refused + " ")]
        errors = re.findall(r":([0-9]+):[0-9]+: error: (.*)", p.stdout)
        require(p.returncode == 1 and len(lines) == 1 and errors and
                all("rfl" in why and "failed" in why for _, why in errors) and
                int(errors[0][0]) == lines[0] and not f.with_suffix(".olean").exists(),
                (name, p.stdout[:1400]))
        return refused
    require(p.returncode == 0 and "sorry" not in p.stdout, p.stdout[:2400])
    proofs = re.findall(r"^'Invocation\.([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        p.stdout, re.M)
    require([claim for claim, _ in proofs] == CLAIMS and
            all(set(deps.split(", ")) <= {"", "propext", "Quot.sound", "Classical.choice"}
                for _, deps in proofs), p.stdout)
    return dict(test_sha256=digest(f), axioms=dict(proofs))


def controls(root, fs):
    result = {}
    for name, fn, i, old, new in [
        ("Depth", "fn", 6, ["ge", "%3", "%5"], ["lt", "%3", "%5"]),
        ("Trust", "fn", 34, ["and", "%31", "%30"], ["or", "%31", "%30"]),
        ("Pre", "fn", 32, ["and", "%30", "$6"], ["or", "%30", "$6"]),
        ("Variant", "body", 122, ["ge", "%92", "%97"], ["lt", "%92", "%97"]),
        ("Subject", "body", 181, ["%166", "%180"], [-2, "%180"]),
        ("Result", "body", 194, ["tup", "%166", "%190"], ["tup", "%192", "%190"]),
        ("Coordinate", "body", 205, ["@mk_coord_region", "%204"], ["@mk_coord_region", "%202"]),
        ("Post", "body", 193, ["@val_bool", "%191", "%192"], ["@val_bool", "%191", "%166"]),
    ]:
        changed = dict(fs)
        key = "vm_invoke_" + fn
        changed[key] = deepcopy(fs[key])
        target, = [x for b in changed[key]["body"]["b"] for x in b["i"] if x[0] == i]
        require(same(target[-len(old):], old), target)
        target[-len(old):] = new
        result[name] = kernel(root, changed, "Bad" + name,
                              "invocationExact" if fn == "fn" else "bodyExact")
    return result


def check(cli, guest, root, report):
    image = root / "vm.bf"
    inputs = [cli, guest, image, Path(__file__), SPEC]
    before = list(map(digest, inputs))
    require(before[:3] == [report["cli_sha256"], report["compiler_sha256"], IMAGE] and
            report["vm"]["original_sha256"] == IMAGE, "invocation input mismatch")
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))
    program = json.loads(subprocess.run([cli, "inspect", image, "--source", "--json", "--full"],
                         env=env, cwd=root, capture_output=True, check=True, text=True, timeout=90).stdout)
    fs = {f["bind"]: f for f in program["declarations"] if f["k"] == "fn"}
    proof = kernel(root, fs, "VMInvocation")
    negative = controls(root, fs)
    require(before == list(map(digest, inputs)), "changed invocation evidence")
    return dict(kernel=proof, rejected=negative, vm_sha256=IMAGE, projected_blocks=65,
                boundary="invocation control under arbitrary total callbacks; diagnostic text erased",
                vm_refinement="unproven")
