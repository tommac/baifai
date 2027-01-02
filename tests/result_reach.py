"""Check path completeness against the very same graph SSA as the result equation."""
from copy import deepcopy
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require
from self_proof_dispatch import projection, replay, shape
from self_proof_graphs import REACH, PINS, REACHABILITY, graph_equation
from self_proof_lean import VERSION
from self_proof_results import ident

PROOF = Path(__file__).with_suffix('.lean')
HELPERS = {
    "sha256.word_u": "5d51102daefce08b7a2dd76314065f543a373d9cc78a5a41b50dcadf749f00c8",
    "ir.brt_u": "9f5151218c223b9b7add34e838e1e96bc7114bc38c7d3a7d940b44f4a1c00cfc",
    "check.term_targets": "aa389b6d2f58486a7bd21c80aa695b1c7a8d8ac9b43bae1f008c9d8c663c7855",
    "check.boollist_u": "ae34509ee1a869c7a5d4064bc67006c9e1aadb59be6db933b6b231e225c1eaed",
    "ir.set_bool_u": "bd1d174668bcdcd4d68d39577056dfcff7bcc370032ba61d4a9a6e692d357c34",
    "ir.block_u": "d6ad012432a3cec21a209eb9bb795a519559301fed6768f028469d75616be32a",
    "ir.bool_u": "fad7dd0d11f4f71b8e2387a5c1637d25a72ace1710e4b34a31e22ae391383340",
}


class Direct:
    # Enable the existing checked list_set projection. All helpers are
    # acyclic and closed, so there are no loop cutpoints or helper calls.
    cutpoint_headers = ()

    def cases(self, project, inputs):
        return project(0, inputs, [])

    def result(self, x):
        return x


def helper(node):
    term, deps = projection(node, {}, indexed=Direct())
    require(not deps and not node["eff"], node["bind"])
    args = " ".join(f"(x{i} : {shape(t)})" for i, t in enumerate(node["in"]))
    return f"def {ident(node['bind'])} {args} : {shape(node['out'])} :=\n  {term}\n"


def render(nodes):
    return PROOF.read_text().replace("-- HELPERS", "\n".join(helper(nodes[n]) for n in HELPERS))

CLAIMS = """
pathBounds bounds positive size positionAt positionLength indexAt memIndex getMember allMembers
capacity seeded mark add extendsQ.refl extendsQ.trans extendsQ.keeps scanOK exhausted expandOK
moreClosed searchOK initialFold sound helperWord helperBr helperSet helperBool helperRows
helperBlock helperTerm bridge graphFits rowMeaning blockMeaning insideVertex pathMeaning exactReach
cycleHit cut isolated invalid zeroStep terminal
""".split()


def negative(root, program, nodes, refs):
    # Run the same claims on separately altered SSA. In the cut example,
    # failure to mark a vertex lets duplicate successors outlive the bound.
    changes = [
        ("ir.bool_u", 1, ("t", 1), True, "cycleHit"),
        ("ir.set_bool_u", 0, ("i", 0, 4), False, "cut"),
        ("check.term_targets", 0, ("i", 2, 3), 4, "isolated"),
        (REACH, 2, ("t", 1), True, "invalid"),
        (REACH, 3, ("t", 1), False, "zeroStep"),
        (REACH, 9, ("t", 1), True, "terminal"),
    ]
    wrong = program + "\nnamespace ReachProof\n"
    expected = []
    for index, (name, block, path, value, thm) in enumerate(changes):
        node = deepcopy(nodes[name])
        row = node["body"]["b"][block]
        for key in path[:-1]:
            row = row[key]
        require(row[path[-1]] != value, (name,thm))
        row[path[-1]] = value
        if name == REACH:
            symbol = "observed_check_can_reach_dag"
            expression = graph_equation(node, refs, REACHABILITY).split("def required_")[0]
        else:
            symbol = ident(name)
            expression = helper(node)
        replacement = "wrong" + str(index)
        wrong += expression.replace("def " + symbol + " ", "def " + replacement + " ")
        start = program.index("def compiler (")
        wrapper = program[start:program.index("\n\n",start)].replace(symbol,replacement)
        wrong += wrapper.replace("def compiler ",f"def variant{index} ") + "\n"
        check = next(s for s in program.splitlines() if s.startswith("theorem "+thm+" "))
        expected.append(wrong.count("\n")+1)
        wrong += check.replace(thm,"refuse"+str(index)).replace("compiler ",f"variant{index} ")+"\n"
    script = root / "ReachWrong.lean"
    script.write_text(wrong+"\nend ReachProof\n")
    proc = subprocess.run(["lean", "+" + VERSION, "-j1", script.name], cwd=root,
                          env=dict(os.environ, LEAN_PATH=str(root)), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=90)
    errors = re.findall(r"^ReachWrong\.lean:(\d+):\d+: error: Tactic `rfl` failed:", proc.stdout, re.M)
    require(proc.returncode == 1 and list(map(int,errors)) == expected
            and proc.stdout.count("error") == len(expected) and "sorry" not in proc.stdout,
            (expected,errors,[s for s in proc.stdout.splitlines() if "error" in s][:10]))
    return [row[-1] for row in changes], digest(script)


def check_reach(root, module, graphs, lean, guarded):
    files = [Path(__file__), PROOF]
    before = list(map(digest, files))
    nodes = {n["bind"]:n for n in module["declarations"] if n["k"] == "fn"}
    pins = {REACH:PINS[REACH], **HELPERS}
    require(graphs["covered"][REACH] == pins[REACH], "different graph projection")
    for name, sha in pins.items():
        require(nodes[name]["node_id"] == guarded["proved_functions"][name] == sha
                and module["aliases"][name] == "#" + sha, ("changed reachability subject", name))
    evidence = dict(subjects=pins, harness_sha256=before[0], proof_sha256=before[1], kernel=None)
    if lean:
        graph = root / "Graphs.lean"
        require(digest(graph) == graphs["kernel"]["test_sha256"], "stale graph equations")
        base = graph.read_text().split("#print axioms ")[0]
        refs = {"#"+node["node_id"]:node for node in nodes.values()}
        require(graph_equation(nodes[REACH], refs, REACHABILITY) in base, "wrong reachability SSA")
        program = base + "\n" + render(nodes)
        names = {"ReachProof."+n for n in CLAIMS}
        claims = ["#print axioms "+n for n in sorted(names)]
        proof = replay(root, "Reach", [program,*claims], names,
                       "finite_path_iff_under_inspected_graph_and_helpers_signed_representable_sizes")
        rejected, wrong = negative(root,program,nodes,refs)
        require(digest(graph) == graphs["kernel"]["test_sha256"], "changed graph equations")
        evidence.update(kernel=proof, rejected=rejected, wrong_sha256=wrong)
    require(before == list(map(digest, files)), "changed path proof")
    return evidence
