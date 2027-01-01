"""Require the guest to reject broken return paths under the original contracts."""
from copy import deepcopy
import json

from guarantees import digest, require


def path_faults(module):
    nodes = deepcopy(module["declarations"])
    for i, node in enumerate(nodes):
        node.setdefault("bind", "path_dependency_" + str(i))
        node.pop("cert", None)
        node.pop("node_id")
    by_name = {n["bind"]: n for n in nodes}
    faults = {}

    def fault(name, host=None):
        node = deepcopy(by_name[host or name])
        node["bind"] = alias = "broken_" + name
        faults[alias] = node
        return node["body"]["b"]

    # The old length must be the index of the newly appended term. A
    # successful existing index must have been checked against that term.
    fault("q_intern")[5]["i"][-1][-1] = -1
    fault("unchecked", "q_intern")[6]["i"][-1][1] = "ne"
    fault("q_term")[0]["i"][1][2] = "$2"
    # Discard a check on the final result or the failure sentinel.
    for name, block, register in (("q_ext", 3, 18), ("q_reduce", 78, 129)):
        ins = fault(name)[block]["i"][-1]
        require(ins[:2] == [register, "call"], name)
        ins[1:3] = ["tup"]
    for name, block in (("q_primitive", 8), ("q_product", 1), ("q_read", 1)):
        ins = fault(name)[block]["i"][-1]
        require(ins[1] == "call", name)
        ins[1:] = ["tup", "$0", -1]
    # Return the old list instead of appending, or append a different item.
    fault("q_choice")[19]["t"][1] = "$0"
    fault("q_input")[0]["i"][-1][-1] = "%6"
    fault("q_step")[17]["i"][-1][-1] = "%1"
    fault("q_operand")[0]["i"][-2][-1] = 0
    # Alter only the guard, the recursive descent, or the returned value.
    fault("q_premise")[0]["i"][3][-1] = 0
    fault("static_fuel", "q_premise")[5]["i"][0][-1] = 0
    fault("q_prove")[3]["i"][0][-1] = 0
    fault("q_both")[5]["t"][1][1] = True
    # An arbitrary fold seed is not a witnessed element of the input.
    fault("q_select")[3]["i"][1][4] = 7
    fault("cursor_sources")[4]["i"][-1][-1] = 0
    fault("third", "cursor_sources")[0]["i"][-1][-1] = 3
    # Verify the initial result, cap and each recursive argument even
    # when another branch has a valid child.
    fail = fault("q_lower")[1]["i"][0]
    require(fail[1] == "call" and fail[-1] == "$2", fail)
    fail[1:] = ["tup", "$2", -1]
    fault("lower_cap", "q_lower")[0]["i"][1][-1] = 385
    child, = (i for i in fault("lower_child", "q_lower")[41]["i"] if i[1] == "call_self")
    child[2] = "$0"
    out = fault("path_result")[-1]["i"][-1]
    require(out[1] == "call" and len(out) == 5, out)
    out[1:] = ["tup", "$2", -1]
    for name in ("q_safe", "q_attempt", "try_result_equivalence"):
        jump = fault(name)[1]["t"]
        require(jump[0] == "jmp" and jump[1][1] is False, jump)
        jump[1][1] = True
    # A call with a literal must satisfy the actual precondition. All
    # recursive arms must advance the same index. On the base arm no
    # checked addition may execute, even if its result is unused.
    call = fault("negative_entry", "q_safe")[5]["i"][1]
    require(call[1] == "call" and call[-2] == 0, call)
    call[-2] = -1
    walk, = (n["bind"] for n in nodes if n.get("pre") and len(n["body"]["b"]) == 11
             and n["pre"]["b"][0]["i"] == [[0, "ge", "$3", 0]])
    second = fault("stalled_index", walk)[8]["i"][-1]
    require(second[1] == "call_self" and second[5] == "%17", second)
    second[5] = "$3"
    fault("unguarded_add", walk)[1]["i"].append([21, "add", "$3", 1])
    return nodes + list(faults.values()), faults.keys()


def check_path_results(run, root, module, reports, guest):
    expected = {
        "q_intern", "q_term", "q_read", "q_primitive", "q_ext", "q_product", "cursor_sources", "q_select",
        "q_operand", "q_input", "q_step", "q_choice", "q_reduce", "q_rebuild",
    }
    actual = {r["alias"] for r in reports.values() if r.get("alias")
              and r["certificate"]["solver"] == "native-return-paths"}
    require(expected <= actual, ("missing return path proof", sorted(expected - actual)))
    induction = {r["alias"] for r in reports.values() if r.get("alias")
                 and r["certificate"]["solver"] == "native-bounded-induction"}
    require({"q_prove", "q_premise"} <= induction, "missing induction proof")
    guarded = {r["alias"] for r in reports.values() if r.get("alias")
               and r["certificate"]["solver"] == "native-guarded-composition"}
    require({"q_lower", "q_safe", "path_result", "try_result_equivalence"} <= guarded,
            ("missing guarded result", sorted(guarded)))
    nodes, names = path_faults(module)
    require(len(names) == 29, "missing guarded control")
    wire, raw, out = (root / ("faults" + ext) for ext in (".json", ".bf", ".strict.bf"))
    wire.write_text(json.dumps(dict(ir_version=2, name="path_faults", declarations=nodes)))
    built = run("self-build", wire, raw, "--compiler", guest, "--cross-check")
    require(built["success"] and built["cross_checked"] and built["compiler_sha256"] == digest(guest)
            and built["sha256"] == digest(raw) and built["wire_sha256"] == digest(wire),
            "changed return path controls")
    verdict = run("build-total", wire, out, refuse=True)
    errors = {e.get("alias"): e for e in verdict["diagnostics"]}
    require(not verdict["success"] and not verdict.get("total_proven") and not out.exists()
            and "proof_scope" not in verdict and len(errors) == len(verdict["diagnostics"])
            and errors.keys() == names, ("missing return path refusal", sorted(errors)))
    for name, error in errors.items():
        require("overruled_proof" not in error["details"], error)
        if name in {"broken_unchecked", "broken_q_select", "broken_static_fuel",
                    "broken_lower_cap", "broken_lower_child", "broken_negative_entry"}:
            require(error["code"] == "E_TOTAL_UNPROVEN", error)
        else:
            code = {"broken_stalled_index": "E_DEC_NOT_DECREASING",
                    "broken_unguarded_add": "E_OVERFLOW"}.get(name, "E_POSTCONDITION")
            require(error["code"] == "E_COUNTEREXAMPLE" and error["details"]["underlying_code"] == code, error)

    # Construct an inconsistent table whose key points past the last cell.
    # Both functions must satisfy the same postcondition here. The mutant
    # breaks it even though the search did not find this particular input.
    witness, image = (root / ("path-witness" + ext) for ext in (".bfc", ".bf"))
    witness.write_text("""!bf2 witness
!use "faults.bf" (@broken_unchecked @q_intern)
type Key = (* I I Bytes [I])
test original:
 (let ((key (tup 0 0 b"" (list I)))
       (arena (tup (list Key) (map_put (map_new Key I) key 0) 2)))
   (assert (== (.1 (@q_intern arena key)) -1)))
test unchecked:
 (let ((key (tup 0 0 b"" (list I)))
       (arena (tup (list Key) (map_put (map_new Key I) key 0) 2)))
   (assert (== (.1 (@broken_unchecked arena key)) -1)))
""")
    compiled = run("assemble", witness, image, "--link", raw)
    result = run("run", image, "--no-cache", refuse=True)
    rows = {t["name"]: t for t in result["tests"]}
    bad = rows["unchecked"]["diagnostic"]
    require(compiled["success"] and compiled["guest"]["cross_checked"]
            and compiled["guest"]["compiler_sha256"] == digest(guest)
            and compiled["guest"]["sha256"] == digest(image) and compiled["program_id"] == result["program_id"]
            == "d15264b3103b0f2635565679d2b673fdd88316d5af3e6067e004bddae21fec95"
            and not result["success"] and result["status"] == "complete" and not result["diagnostics"]
            and len(result["tests"]) == len(rows) == 2 and all(t["contract_steps"] > 0 for t in rows.values())
            and rows["original"]["status"] == "passed" and rows["unchecked"]["status"] == "failed"
            and bad["alias"] == "broken_unchecked" and bad["code"] == "E_POSTCONDITION",
            "the missing-cell check did not distinguish the broken implementation")
    # A nonmatching fold seed and unchanged recursion fuel both require
    # particular arenas. Replay them independently of the search budget.
    extra, replay = (root / ("induction-witness" + ext) for ext in (".bfc", ".bf"))
    extra.write_text("""!bf2 induction
!use "faults.bf" (@q_select @q_premise @broken_q_select @broken_static_fuel)
type Key = (* I I Bytes [I])
test selection:
 (let ((a (tup 34 0 b"" (list I 0 1))) (b (tup 82 0 b"" (list I)))
       (arena (tup (list Key a b) (map_new Key I) 10)))
   (do (assert (== (@q_select arena 0) 0))
       (assert (== (@broken_q_select arena 0) 0))))
test fuel:
 (let ((a (tup 39 0 b"" (list I 2 2)))
       (arena (tup (list Key a a a) (map_new Key I) 10)))
   (do (assert (== (@q_premise 1 arena 2 1) -1))
       (assert (== (@broken_static_fuel 1 arena 2 1) -1))))
""")
    assembled = run("assemble", extra, replay, "--link", raw)
    control = run("run", replay, "--no-cache", refuse=True)
    tests = {t["name"]: t for t in control["tests"]}
    require(assembled["success"] and assembled["guest"]["cross_checked"]
            and assembled["guest"]["compiler_sha256"] == digest(guest)
            and assembled["guest"]["sha256"] == digest(replay)
            and assembled["program_id"] == control["program_id"]
            == "7301690d28b20c00828e80f3559c64ccc9e1fcfac6a010df0c95de75babd9083"
            and not control["success"] and control["status"] == "complete" and not control["diagnostics"]
            and len(control["tests"]) == len(tests) == 2
            and all(t["contract_steps"] > 0 and t["status"] == "failed" for t in tests.values())
            and tests["selection"]["diagnostic"]["alias"] == "broken_q_select"
            and tests["selection"]["diagnostic"]["code"] == "E_POSTCONDITION"
            and tests["fuel"]["diagnostic"]["alias"] == "broken_static_fuel"
            and tests["fuel"]["diagnostic"]["code"] == "E_DEC_NOT_DECREASING",
            "missing induction counterexample")
    # Both wrong fuel arguments and the literal precondition need
    # structured inputs that the finite adversary did not construct.
    src, binary = (root / ("guard-witness" + ext) for ext in (".bfc", ".bf"))
    src.write_text("""!bf2 input_guards
!use "faults.bf" (@broken_lower_cap @broken_lower_child @broken_negative_entry @q_initial)
type Op = (* I I)
type Inst = (* I I I I S Bytes [Op])
type Edge = (* I [Op])
type Blk = (* [I] B (* B Op) (* B Op) [Inst] (* I Op [Edge] S))
test lower_cap:
 (let ((m (tup "" (list (* I [I])) (map_new (* I [I]) I) (map_new Bytes (* Bytes I [I] I I [Bytes] (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* (* B [I]) (* B [I]) {S Bytes} {S Bytes}))) (map_new S Bytes) (map_new Bytes (* I I S S (* S S S S (* B S I I S) S {S S}))) false (tup (tup "" 0 (list (* I [I])) (map_new Bytes (* Bytes I [I] I I [Bytes] (* (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))])) (* (+ U [I]) (+ U [I]) {S Bytes} {S Bytes}))) (map_new S Bytes) (map_new Bytes (* I S)) (map_new Bytes S)) (tup 0 0 0 0 0 0 0 0 0) (map_new Bytes [[B]]) (tup (list (* I I I I S Bytes [I] [(* I I)])) (list (* I [I])) (map_new Bytes I) 0 0 0 "" (tup 0 0 (map_new S (+ U Bytes))) (list (* Bytes [I] S I I)) (tup (list S) (map_new S I) 0 false)))))
       (none_b (tup false (tup 0 0))) (arm (tup 1 (list Op)))
       (blk (tup (list I) false none_b none_b (list Inst)
                 (tup 2 (tup 1 1) (list Edge arm arm) "")))
       (env (tup (list I) -1 (list I) (map_new I I))))
   (assert (== (.1 (@broken_lower_cap 385 m (@q_initial) (list Blk blk) 0 0 env 0)) -1)))
test lower_child:
 (let ((m (tup "" (list (* I [I])) (map_new (* I [I]) I) (map_new Bytes (* Bytes I [I] I I [Bytes] (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* (* B [I]) (* B [I]) {S Bytes} {S Bytes}))) (map_new S Bytes) (map_new Bytes (* I I S S (* S S S S (* B S I I S) S {S S}))) false (tup (tup "" 0 (list (* I [I])) (map_new Bytes (* Bytes I [I] I I [Bytes] (* (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))])) (* (+ U [I]) (+ U [I]) {S Bytes} {S Bytes}))) (map_new S Bytes) (map_new Bytes (* I S)) (map_new Bytes S)) (tup 0 0 0 0 0 0 0 0 0) (map_new Bytes [[B]]) (tup (list (* I I I I S Bytes [I] [(* I I)])) (list (* I [I])) (map_new Bytes I) 0 0 0 "" (tup 0 0 (map_new S (+ U Bytes))) (list (* Bytes [I] S I I)) (tup (list S) (map_new S I) 0 false)))))
       (none_b (tup false (tup 0 0))) (arm (tup 1 (list Op)))
       (blk (tup (list I) false none_b none_b (list Inst)
                 (tup 2 (tup 1 1) (list Edge arm arm) "")))
       (env (tup (list I) -1 (list I) (map_new I I))))
   (assert (== (.1 (@broken_lower_child 3 m (@q_initial) (list Blk blk) 0 0 env 0)) -1)))
test negative_entry:
 (assert (@broken_negative_entry (tup "" (list (* I [I])) (map_new (* I [I]) I) (map_new Bytes (* Bytes I [I] I I [Bytes] (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* B [(* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (* (* B [I]) (* B [I]) {S Bytes} {S Bytes}))) (map_new S Bytes) (map_new Bytes (* I I S S (* S S S S (* B S I I S) S {S S}))) false (tup (tup "" 0 (list (* I [I])) (map_new Bytes (* Bytes I [I] I I [Bytes] (* (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))]) (+ U [(* [I] B (+ U (* I I)) (+ U (* I I)) [(* I I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S))])) (* (+ U [I]) (+ U [I]) {S Bytes} {S Bytes}))) (map_new S Bytes) (map_new Bytes (* I S)) (map_new Bytes S)) (tup 0 0 0 0 0 0 0 0 0) (map_new Bytes [[B]]) (tup (list (* I I I I S Bytes [I] [(* I I)])) (list (* I [I])) (map_new Bytes I) 0 0 0 "" (tup 0 0 (map_new S (+ U Bytes))) (list (* Bytes [I] S I I)) (tup (list S) (map_new S I) 0 false)))) (tup b"" 0 (list I) 0 0 (list Bytes) (tup false (list (* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S)))) (tup false (list (* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S)))) (tup true (list (* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S)))) (tup true (list (* [I] B (* B (* I I)) (* B (* I I)) [(* I I I I S Bytes [(* I I)])] (* I (* I I) [(* I [(* I I)])] S)))) (tup (tup false (list I)) (tup false (list I)) (map_new S Bytes) (map_new S Bytes)))))
""")
    emitted = run("assemble", src, binary, "--link", raw)
    observed = run("run", binary, "--no-cache", refuse=True)
    entries = {t["name"]: t for t in observed["tests"]}
    calls = next(n["body"]["b"][5]["i"] for n in nodes if n["bind"] == "q_safe")
    negative = entries["negative_entry"]["diagnostic"]
    require(emitted["success"] and emitted["guest"]["cross_checked"]
            and emitted["guest"]["compiler_sha256"] == digest(guest)
            and emitted["guest"]["sha256"] == digest(binary)
            and emitted["program_id"] == observed["program_id"]
            == "b6c72b5ba08ba04413d1366450712ca2c872bedc942c0b253d52e5d01fcaa8c4"
            and not observed["success"] and observed["status"] == "complete" and not observed["diagnostics"]
            and len(observed["tests"]) == len(entries) == 3
            and all(t["contract_steps"] > 0 and t["status"] == "failed" for t in entries.values())
            and all(entries[k]["diagnostic"]["alias"] == "broken_" + k and
                    entries[k]["diagnostic"]["code"] == "E_DEC_NOT_DECREASING"
                    for k in ("lower_child", "lower_cap"))
            and negative["code"] == "E_PRECONDITION" and negative["details"]["arguments"][2] == -1
            and "#" + negative["node_id"] == calls[1][2], "missing guarded counterexample")
    return dict(guarded=sorted(guarded), guard_witness=observed["program_id"],
                solver="native-return-paths", aliases=sorted(actual), induction=sorted(induction), faults=sorted(names),
                controls_sha256=digest(wire), witness=result["program_id"], induction_witness=control["program_id"])
