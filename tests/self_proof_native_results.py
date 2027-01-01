"""Mutate the implementation of each verifier helper, preserving all its requirements."""
from copy import deepcopy
import json
from guarantees import require


def check_native_results(run, root, module):
    decls = deepcopy(module["declarations"])
    wrong = {}
    for node in decls:
        name = node.get("bind", "")
        if not name.startswith("rank_"):
            continue
        copy = deepcopy(node)
        copy.pop("node_id")
        copy["bind"] = "wrong_" + name
        blocks = copy["body"]["b"]
        if name in ("rank_def", "rank_arg"):
            # Return a plausible successful definition for a missing operand.
            defaults = [ins for block in blocks for ins in block["i"] if ins[1:3] == ["tup", -1]]
            require(len(defaults) == 2, (name, defaults))
            for ins in defaults:
                ins[2] = 0
        else:
            block, = [block for block in blocks if block["t"][0] == "ret"]
            reg = 1 + max(ins[0] for b in blocks for ins in b["i"])
            block["i"].append([reg, "not", block["t"][1]])
            block["t"][1] = "%" + str(reg)
        wrong[copy["bind"]] = copy

    require(len(wrong) == 13, sorted(wrong))
    for i, node in enumerate(decls):
        node.setdefault("bind", "dependency_" + str(i))
        node.pop("node_id")
    wire = root / "wrong-ranks.json"
    out = root / "wrong-ranks.bf"
    wire.write_text(json.dumps(dict(ir_version=2, name="wrong_ranks", declarations=decls + list(wrong.values()))))
    verdict = run("build-total", wire, out, refuse=True)
    diagnostics = verdict["diagnostics"]
    require(not verdict["success"] and not verdict.get("total_proven") and not out.exists()
            and "proof_scope" not in verdict and {d.get("alias") for d in diagnostics} == set(wrong)
            and len(diagnostics) == len(wrong)
            and all(d["code"] == "E_COUNTEREXAMPLE" and d["details"].get("underlying_code") == "E_POSTCONDITION"
                    and "overruled_proof" not in d["details"] for d in diagnostics),
            (sorted(wrong), str(diagnostics)[:1000]))
    return sorted(wrong)
