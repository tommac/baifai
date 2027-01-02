"""Two exact result statements for the guarded compiler.

The byte read composes four calls to the pinned bin.byte_u, with wrapping
cursor increments. Its absence behavior still depends on that helper.
The branch row is selected precisely for tags 1, 2 and 3.
"""
from pathlib import Path

PATCH = Path(__file__).resolve().parents[1] / "compiler/successors/next-results.json"
NAMES = {"bin.read_u32_be_u", "check.term_targets"}
SHA = "b5253bf0fa6d284b3f28d7c765bdbbbec1a632dcd6331d6ff6edea0baea17b0b"
SOURCE = "cbd34a45642a72870230ac711169b44513c7671a57a02ee029ef340201298a35"
IMAGE = "6bd6caa1b99df182367d96c7bc07116b5ed2c44d15a68ff1d176fd93d7dddf97"
PROGRAM = "7974dc0bac7b33bd4d1415338b955aaf284638ea29c1e032bca4cfbceb854275"


def mutate(name, blocks):
    """Change one operand in the implementation under a frozen contract."""
    ins = blocks[0]["i"]
    if name == "bin.read_u32_be_u":
        ins[12][3] = 1  # replace the low half with a constant
    elif name == "check.term_targets":
        ins[1][3] = 2  # omit tag 1
    else:
        raise AssertionError(name)


PROOF = Path(__file__).with_suffix(".lean")


def kernel(folder, nodes):
    from guarantees import digest, require
    import self_proof_dispatch as project

    names = ["bin.byte_u", "bin.read_u32_be_u", "check.term_targets"]
    refs = {"#"+n["node_id"]:n for n in nodes.values()}
    pin = digest(PROOF)
    lines = ["import Std", project.PRELUDE]
    for name in names:
        fn = nodes[name]
        expr, deps = project.projection(fn, refs)
        expected = ["bin.byte_u"] if name == "bin.read_u32_be_u" else []
        require([c["bind"] for c in deps] == expected and not fn["eff"], "different helper")
        params = " ".join(f"(x{i} : {project.shape(t)})" for i,t in enumerate(fn["in"]))
        lines.append(f"def {project.ident(name)} {params} : {project.shape(fn['out'])} :=\n  {expr}")
    lines.append(PROOF.read_text())
    claims = {"paddedRead","digits","bigEndian","exactTargets","destinations"}
    lines.extend("#print axioms " + name for name in sorted(claims))
    report = project.replay(folder, "Additional", lines, claims,
                            "all word cursors and tags under the projected byte and bitvector semantics")
    require(digest(PROOF)==pin, "changed kernel input")
    return dict(report, source_sha256=pin, node_ids={name:nodes[name]["node_id"] for name in names})
