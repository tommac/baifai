"""Produce Lean region certificates from four independently obtained projections.

Only numeric indices, never source text, are interpolated into action syntax.
Labels intern complete operands and instruction descriptors without hashing.
"""
import json
from pathlib import Path
import re

import correspondence as bf
import passcheck

# Offsets of the three one-byte type indexes in the pipeline model's entry record.
RESULT_TYPE, DOC_TYPE, MODULE_TYPE = 39, 110, 177


def swaps(registers):
    # Apply in forward order, then reverse for numbering's outermost swap first.
    moves = []
    for dense, old in enumerate(registers):
        for a, b in moves:
            old = b if old == a else a if old == b else old
        if old != dense:
            moves.append((old, dense))
    return list(reversed(moves))


def regions(value, linked):
    nodes = value["val"]["tuple"][2]
    if linked:
        nodes = [node for _, node in nodes["map"]]
    return {(n[1]["val"], key): n[i]["val"]
            for node in nodes for n in [node["tuple"]]
            for i, key in enumerate(bf.REGIONS, 7) if n[i]["tag"] == 1}


def lean_list(values):
    return "[" + ",".join(values) + "]"


def actions(model, name, region, labels):
    def intern(key):
        return labels.setdefault(bf.show(key), len(labels))

    def arg(item):
        tag, n = item["tuple"]
        if tag == 6:
            return f".reg {n}"
        if tag == 5:
            return f".param {n}"
        return f".fixed (v.literal {intern(item)})"

    def args(items):
        return lean_list(map(arg, items))

    offsets, pc = {}, 0
    for i, block in enumerate(region):
        offsets[i] = pc
        pc += len(block["tuple"][4]) + 1

    def edge(target):
        idx, values = target["tuple"]
        return f"⟨{offsets[idx]},{args(values)}⟩"

    lines = []
    for block in region:
        *_, instructions, term = block["tuple"]
        for instruction in instructions:
            dst, *signature, operands = instruction["tuple"]
            if signature[0] == 0x60:
                _, index, _, _, _, _, kind, alias, ident = signature
                if kind == 0:
                    target = ident["bytes"]
                else:
                    target_name = {1: lambda: name, 2: lambda: model.groups[name][index],
                                   3: lambda: alias}[kind]()
                    target = model.ids[target_name].hex()
                signature = ["call", target]
            lines.append(f".inst {dst} (v.operation {intern(signature)}) {args(operands)}")
        tag, test, dests, message = term["tuple"]
        if tag == 0:
            lines.append(f".ret ({arg(test)})")
        elif tag == 1:
            lines.append(f".jump {edge(dests[0])}")
        elif tag in (2, 3):
            lines.append(f".select ({arg(test)}) (v.choose {tag}) {lean_list(map(edge, dests))}")
        elif tag == 4:
            lines.append(f".trap (v.diagnostic {intern(message)})")
        else:
            raise ValueError("unknown terminator")
    return lean_list(lines)


def entry(source, image):
    """State the entry of one compiler image in the pinned pipeline model.

    The IDs come from the source. The bytes and type indexes come from the image.
    A different sequence of blocks, calls or registers makes the theorem false.
    """
    model, rows = bf.verify(source, image)
    name = "selfhost.compile_wire_to_bf"
    start = 0
    for label, data in rows:
        if re.fullmatch(rf'declarations\[\d+\] "{re.escape(name)}" node_id and body size \d+', label):
            break
        start += len(data)
    else:
        raise ValueError("compiler has no entry")
    raw = image[start:start + 36 + int.from_bytes(image[start + 32:start + 36], "little")]
    fields = dict(zip(("entry", "parse", "link", "check", "encode"),
                      (name, "wire.parse_document", "hash.integrate_wire_doc",
                       "check.check_module", "bf.encode_module")))
    layout = [f"{key} := {list(model.ids[value])}" for key, value in fields.items()]
    layout += [f"resultTy := {raw[RESULT_TYPE]}", f"docTy := {raw[DOC_TYPE]}",
               f"moduleTy := {raw[MODULE_TYPE]}"]
    return "\n".join(["import Preservation", "open BAIFAIProver BAIFAIProver.Validated",
                      "set_option maxRecDepth 8192", "set_option maxHeartbeats 1000000",
                      f"def raw : Pipeline.Bytes := {list(raw)}", "def layout : Layout where",
                      *("  " + row for row in layout),
                      "theorem entry : record layout = raw := by decide +kernel",
                      "#print axioms entry"]) + "\n"


def emit(folder: Path, source, parsed, linked, checked, binary, decoded):
    model, _ = bf.verify(source, binary)
    original = passcheck.canonicalize(source)[0]
    # Inspect the guest bytes, then require the recovered document to re-encode
    # exactly. Bind all metadata as well as the actions projected into Lean.
    bf.verify(decoded, binary)
    recovered = passcheck.recover(source, decoded)
    passcheck._compare(recovered, linked, "decoded module")
    stages = [regions(original, False), regions(parsed, False),
              regions(linked, True), regions(recovered, True)]
    bf.require(all(s.keys() == stages[0].keys() for s in stages), "region mismatch")
    labels, manifest, shared = {}, [], {}
    lines = ["import Preservation", "open BAIFAIProver BAIFAIProver.Validated",
             "set_option maxRecDepth 16384", "set_option maxHeartbeats 8000000",
             "variable {V : Type} (v : Meaning V)"]

    def define(code):
        # Share identical action lists across passes. The only definitional
        # equality Lean must compute for distinct lists is register transport.
        if code not in shared:
            idx = len(shared)
            shared[code] = f"body{idx}"
            lines.append(f"def body{idx} (v : Meaning V) : Region V := {code}")
        return shared[code]

    bf.require(checked["val"] == model.program_id, "wrong identity")
    for idx, key in enumerate(stages[0]):
        name, part = key
        permutation = swaps(passcheck.register_map(model.nodes[name][part]))
        f = f"(numbering {permutation})"
        bodies = [define(actions(model, name, s[key], labels)) for s in stages]
        x, d, m, y = (f"({body} v)" for body in bodies)
        proof = f"region{idx}"
        lines.extend([
            f'theorem {proof} : Simulates {f} {x} {y} :=',
            f'  all_prefixes (show Certificate {f} {x} {d} {m} {y} '
            f'"{model.program_id}" "{checked["val"]}" from ⟨rfl,rfl,rfl,rfl⟩)',
            f"#print axioms {proof}"])
        manifest.append(dict(name=name, region=part, theorem=proof, swaps=permutation,
                             source=bodies[0], parsed=bodies[1], linked=bodies[2], decoded=bodies[3]))


    def library(stage):
        return lean_list(f[stage] for f in manifest)

    lines.extend(["set_option maxHeartbeats 32000000",
                  "def inputLibrary {V : Type} : Library V := " + library("source"),
                  "def outputLibrary {V : Type} : Library V := " + library("decoded"),
                  "theorem program {C : Type} (env : Interpret V C) (depth : Nat) :",
                  "    invoke inputLibrary env depth = invoke outputLibrary env depth :=",
                  "  library_correct ("])
    for proof in manifest:
        lines.append(f'    .cons (equivalent (numbering {proof["swaps"]}) {proof["theorem"]}) (')
    lines.extend(["    .nil" + ")" * (len(manifest) + 1) + " env depth", "#print axioms program"])
    (folder / "Witness.lean").write_text("\n".join(lines) + "\n")
    (folder / "labels.json").write_text(json.dumps(
        dict(labels=[json.loads(s) for s in labels], regions=manifest), indent=2) + "\n")
    return len(manifest)
