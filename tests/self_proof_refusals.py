"""Keep a real obstruction to certifying the unmodified v3 compiler.

wire.parse_type accepts a typed JSON arena with no precondition. Its usual
caller constructs children first, but the function's type need not enforce
this. Check the same list type in both orders, then an actual self-reference.
These are calls of a compiler helper, not claims about external JSON text.
"""
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require

NAME = "wire.parse_type"
NODE = "4c3ce1fd388cfd83d2b2c88d54c010bdb08178b998bff626c33fce468f91bb35"

# No altered compiler functions. The two acyclic tests require the same type
# index and the same extended pool, and the cyclic type should return an error.
TESTS = """
!bf2 arena
!use "rebuilt.bf" (@wire.parse_type @type_pool.init)
type JNode = (* I I S [I] {S I})

test forward:(let ((pool (@type_pool.init))
  (root (tup 5 0 "" (list_new I) (map_put (map_new S I) "list" 1)))
  (leaf (tup 3 0 "i64" (list_new I) (map_new S I)))
  (entry (tup 18 (list I 2))))
  (assert (== (@wire.parse_type (list JNode root leaf) 0 (.0 pool) (.1 pool))
    (ok (+ S (* I [(* I [I])] {(* I [I]) I}))
      (tup 5 (list_push (.0 pool) entry) (map_put (.1 pool) entry 5))))))

test backward:(let ((pool (@type_pool.init))
  (root (tup 5 0 "" (list_new I) (map_put (map_new S I) "list" 0)))
  (leaf (tup 3 0 "i64" (list_new I) (map_new S I)))
  (entry (tup 18 (list I 2))))
  (assert (== (@wire.parse_type (list JNode leaf root) 1 (.0 pool) (.1 pool))
    (ok (+ S (* I [(* I [I])] {(* I [I]) I}))
      (tup 5 (list_push (.0 pool) entry) (map_put (.1 pool) entry 5))))))

test cycle:(let ((pool (@type_pool.init))
  (root (tup 5 0 "" (list_new I) (map_put (map_new S I) "list" 0))))
  (assert (match (@wire.parse_type (list JNode root) 0 (.0 pool) (.1 pool)) ((_) true) ((_) false))))
"""


def check_refusals(cli, guest, root, module, lean):
    def run(*args, reject=False):
        done = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=60)
        reply = json.loads(done.stdout)
        require(done.returncode == int(reject) and not reply.get("omitted"), (args, str(reply)[:600]))
        return reply

    src, image, strict = (root / ("type-arena" + ext) for ext in (".bfc", ".bf", ".strict.bf"))
    src.write_text(TESTS)
    original = {n["node_id"]: n for n in module["declarations"]}
    require(module["aliases"][NAME] == "#" + NODE and "pre" not in original[NODE]
            and original[NODE]["eff"] == [], "review the type arena counterexamples")
    refusal = run("build-total", src, strict, "--link", guest, reject=True)
    require(not refusal["success"] and not strict.exists() and "proof_scope" not in refusal
            and not refusal.get("total_proven"), refusal)
    diag, = refusal["diagnostics"]
    require(diag["alias"] == NAME and (diag["code"] == "E_TOTAL_UNPROVEN" or
            (diag["code"] == "E_COUNTEREXAMPLE" and diag["details"]["underlying_code"] == "E_DEC_NOT_DECREASING")),
            ("expected strict refusal of wire.parse_type", diag))
    built = run("assemble", src, image, "--link", guest)
    require(built["success"] and not built["total_proven"] and not built["diagnostics"]
            and built["guest"]["cross_checked"] and built["guest"]["compiler_sha256"] == digest(guest)
            and built["guest"]["sha256"] == digest(image), built)
    inspected = run("inspect", image)
    linked = {n["node_id"]: n for n in inspected["declarations"]}
    require(not inspected["partial"] and inspected["aliases"][NAME] == "#" + NODE, NAME)
    for name in (NAME, "type_pool.init", "json.node_u", "sha256.word_u", "type_pool.intern"):
        key = module["aliases"][name].removeprefix("#")
        # Nonexported linked helpers may lose their public names.
        require(json.dumps(dict(linked[key], bind=name), sort_keys=True)
                == json.dumps(original[key], sort_keys=True), ("changed imported compiler helper", name))
    result = run("run", image, "--no-cache", reject=True)
    require(inspected["program_id"] == built["guest"]["program_id"] == built["program_id"] == result["program_id"]
            and result["status"] == "complete" and not result["success"] and not result["diagnostics"], result)
    tests = {t["name"]: t for t in result["tests"]}
    require(len(result["tests"]) == 3 and set(tests) == {"forward", "backward", "cycle"}
            and tests["backward"]["status"] == "passed", tests)
    witness = {}
    for name, child in (("forward", 1), ("cycle", 0)):
        d = tests[name]["diagnostic"]
        require(tests[name]["status"] == "failed" and d["code"] == "E_DEC_NOT_DECREASING"
                and d["alias"] == NAME and d["node_id"] == NODE and d["coord"]["region"] == "dec"
                and d["details"] == dict(prev_dec=0, curr_dec=child), d)
        entry, caller, callee = d["witness"]["call_stack"]
        arena = [{"tuple": [5, 0, "", [], {"map": [["list", child]]}]}]
        if child:
            arena.append({"tuple": [3, 0, "i64", [], {"map": []}]})
        require(entry["alias"] == name and caller["node_id"] == callee["node_id"] == NODE
                and caller["block"] == 28 and caller["reg"] == 117 and caller["args"][:2] == [arena, 0]
                and callee["args"] == d["witness"]["entry_args"] == [arena, child, *caller["args"][2:]], d)
        witness[name] = d["details"]
    return dict(function=NAME, node_id=NODE, compiler_sha256=digest(guest), harness_sha256=digest(Path(__file__)),
                fixture_sha256=digest(src), image_sha256=digest(image), refusal=diag["code"],
                status="refuted_on_typed_arena", runtime="guest_vm", evidence="linked_v3_compiler_tests",
                code="E_DEC_NOT_DECREASING", witnesses=witness, child_first="passed", kernel=None)
