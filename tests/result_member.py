"""Member-checked successor. Keep the old guarded compiler as a regression control.

Rebuild both stages, inspect every changed identity and reprove the decoder,
three public entry equations and the member rule against their own bytes.
The new artifact never changes the installed compiler or its external pins.
"""
import base64
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require, scope
import self_proof_binary as binary
from self_proof_dispatch import PRELUDE, projection, replay, shape
import self_proof_guarded as base
from self_proof_lean import VERSION
from self_proof_modules import Indexed
import self_proof_pipeline as pipeline
import result_pair
from self_proof_results import ident
from zero_cases import FORGED

RULE = "hash.verify_module_hashes"
PROOF = Path(__file__).with_suffix(".lean")
PATCH = base.PATCH.with_name("member-checked.bf2.json")
CHANGE = "a9dc5701df8955ab9b1df5735e267e53f5f935a1055ce013115326be9f08ee79"
SOURCE = "16a7602c97aeea184dd1f7aea0121af5d7c7121e2028f3a92f417070c67b2f22"
IMAGE = "9bc2aa2755f196a7449bada76eeebebdf38d6628292c8fb8f9ae8518cd3bb81c"
PROGRAM = "0d00a9bd33507520f7ece51906f60d3133fd677caea1a826172d4f162c79feb0"
CHANGED = {
    RULE: "25f45e6630796df8aede2b12ac86d028e5f100b510f4fc7caf22122c0e3cbf1c",
    "bf.decode_module": "990f8738251056c3d02a2fc09a80e16f7a0b63523153f71b5e2808d21ffaa8d3",
    "selfhost.check_bf": "f1d73ff58bb4e96fa20d7261cc2e1bb05774314c2c1362acfb847e4fc17daa93",
    "selfhost.roundtrip_bf": "6f23bef8f8c57b8b017affa5d50d58d59b33ba854fbc1b6a4f6dc7830c066d22",
    "selfhost.run_bf_tests": "03ad2aaf4bd351148f309dcc9c9420a62cfd037c3eddea0fba62958b7c201a4f",
}
READER = "25ec2a621a38d0d9f8115658bf009b57ecbcfc297e47b8398332374803fab9a9"
REFUSAL = "E_NODE_HASH_MISMATCH: node missing from scc_members"
CLAIMS = """exactResult sizeFits positionCount positionAt visit scanIff rowIff noEarly rowRefusal
rowsIff identities membership reachedFinish afterMany afterBlobs refused typesCannotAccept
nodesCannotAccept directoryChecked contentsChecked decoderChecked decode roundtrip checked tested""".split()


def edition(source):
    require(digest(source) == base.SOURCE and digest(PATCH) == CHANGE, "different compiler input")
    doc, part = json.loads(source.read_bytes()), json.loads(PATCH.read_bytes())
    change, = part.pop("declarations")
    decls = doc.pop("declarations")
    require(part == dict(doc, aliases={}) and change["bind"] == RULE, "changed compiler environment")
    i, = [i for i, f in enumerate(decls) if f["bind"] == RULE]
    require(change == dict(decls[i], body=change["body"]), "changed identity interface or contract")
    decls[i] = change
    return json.dumps(dict(doc, declarations=decls), sort_keys=True, separators=(",", ":")) + "\n"


def render(nodes, name, label):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    fn = nodes[name]
    indexed = Indexed(fn)
    body, calls = projection(fn, refs, indexed=indexed)
    args = [(ident(f["bind"]), " → ".join(map(shape, [*f["in"], f["out"]]))) for f in calls]
    args += list(indexed.keys.items()) + [(f"x{i}", shape(t)) for i, t in enumerate(fn["in"])]
    params = " ".join(f"({n} : {t})" for n, t in args)
    return f"def {label} {params} : {shape(fn['out'])} :=\n  {body}\n"


def negatives(folder, nodes, program):
    # The real typed instruction graph is changed, but the contract stays fixed.
    changes = [(10, ("t",1,3), True), (17, ("i",-1,1), "and"),
               (17, ("i",-2,3), "%33"), (17, ("t",1,3), "%43"),
               (21, ("t",1), True), (21, ("t",1), False)]
    expected = []
    equation = PROOF.read_text().split("theorem exactResult ",1)[1].split("\n\n",1)[0]
    code = program + "\nnamespace MemberCheck\n"
    for j,(pc,loc,value) in enumerate(changes):
        changed = {**nodes, RULE:deepcopy(nodes[RULE])}
        ref = changed[RULE]["body"]["b"][pc]
        for step in loc[:-1]:
            ref = ref[step]
        ref[loc[-1]] = value
        name = "wrong"+str(j)
        code += render(changed, RULE, name)
        code += "theorem reject"+str(j)+" "+equation.replace("observed_hash_verify_module_hashes",name)+"\n"
        expected.append(code.count("\n"))
    bad = folder / "MemberMutations.lean"
    bad.write_text(code+"end MemberCheck\n")
    proc = subprocess.run(["lean", "+" + VERSION, "-j1", bad.name], cwd=folder,
                          env=dict(os.environ, LEAN_PATH=str(folder)), text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
    errors = re.findall(r"MemberMutations[.]lean:(\d+):\d+: error[^:]*: ([^\n]*)",proc.stdout)
    require(proc.returncode == 1 and len(errors) == proc.stdout.count(": error") == len(changes)
            and all(int(row) == want and "Tactic `rfl` failed" in text
                    for (row,text),want in zip(errors,expected)),
            (expected,errors[:10],proc.stdout[-350:]))
    return dict(rejected=len(changes), test_sha256=digest(bad))


def kernel(folder, nodes):
    decoder = binary.kernel_test(folder,nodes)
    entries = pipeline.kernel_test(folder,nodes)
    first,second = folder/"BinaryEquations.lean",folder/"Pipeline.lean"
    require(digest(first) == decoder["test_sha256"] and digest(second) == entries["test_sha256"]
            and second.read_text().startswith(PRELUDE), "stale decoder or entry equations")
    # Decode under the exact identity check, including the byte-list getter.
    components = [first.read_text(),second.read_text()[len(PRELUDE):],
                  "abbrev Entry := W × List W\nabbrev Decl := Node",
                  render(nodes,"ir.bytes_u","observed_ir_bytes_u"),
                  render(nodes,RULE,"observed_hash_verify_module_hashes"),PROOF.read_text()]
    program = "\n".join(components)
    claims = {"MemberCheck."+s for s in CLAIMS}
    names = claims | set(decoder["claims"]) | set(entries["claims"])
    checked = replay(folder,"Member",[program,*("#print axioms "+s for s in sorted(claims))],
                     names,"module_identities_and_decoder_success_under_key_enumeration_and_representable_lengths")
    return dict(**checked, negative=negatives(folder,nodes,program))

PAIR = PROOF.with_name("member_pair.bf2.json")
PAIR_INPUT = "e78c744778914a2fff48d44b6ae2ca51d48b54f2fd34e1029073adbec62889f9"
PAIR_IMAGE = "41ff81cf3bf5bd824715c631109be41d6dc2725ef7fd02888dfc66bec418803d"
PAIR_ID = "759127b10d535ead7264b1ef0cd6fd92724a1f7110508e399c9b3086e44e59bf"
GOOD_ID = "270e7162d421b7aae3b89113ab589311bf38eccf3250e967982b3ebdc20f4af2"
SAMPLES = {
    "good": "694f494d40e3cc70a6444dd1f113b7dbc93a9c2c5c67810019e0636ea28a6446",
    "a function outside its group": "b1b0cd5c32feec5a86c35440a31654e51ffce4134231051e36e937b6fa264d25",
    "an id of another body": "3af7759c49b2d4f1e2b57094c3e3d890d78df5ed7426f20a5de82be7e33a14eb",
}


def check_exports(cli, image, pair, prior, program=PROGRAM):
    samples = {n:base64.b85decode(FORGED[n][0]) for n in SAMPLES}
    require({n:sha256(v).hexdigest() for n,v in samples.items()} == SAMPLES and digest(pair) == PAIR_IMAGE,
            "changed identity controls")
    samples["pair"] = pair.read_bytes()
    ids = {"pair":PAIR_ID,"good":GOOD_ID}
    failures = {"a function outside its group":REFUSAL,
                "an id of another body":"E_NODE_HASH_MISMATCH: standalone node hash mismatch"}
    queries = [dict(id=0,method="load",params=dict(path=str(image)))]
    expected = []
    for name,data in samples.items():
        for alias,answer in [("check_bf",ids.get(name)), ("roundtrip_bf",dict(bytes=data.hex())),
                             ("run_bf_tests",[])]:
            args = [dict(bytes=data.hex())]
            if alias == "run_bf_tests":
                args += [dict(bool=False), dict(i64=100)]
            queries.append(dict(id=len(queries),method="call_export",
                                params=dict(alias="selfhost."+alias,args=args)))
            expected.append(dict(tag=0,val=failures[name]) if name in failures else dict(tag=1,val=answer))
    old = len(queries)
    queries.append(dict(id=old,method="load",params=dict(path=str(prior))))
    queries.append(dict(id=old+1,method="call_export",
                        params=dict(alias="selfhost.roundtrip_bf",
                                    args=[dict(bytes=samples["a function outside its group"].hex())])))
    run = subprocess.run([cli,"serve"],input="".join(json.dumps(q)+"\n" for q in queries),
                         text=True,capture_output=True,timeout=120,check=True)
    rows = [json.loads(line) for line in run.stdout.splitlines()]
    require([r["id"] for r in rows] == list(range(len(queries))) and
            all(r["ok"] is True and not r.get("omitted") and not r["result"].get("omitted") for r in rows)
            and rows[0]["result"]["program_id"] == program and rows[old]["result"]["program_id"] == base.PROGRAM,
            "incomplete direct export run")
    for req,want,row in zip(queries[1:old],expected,rows[1:old],strict=True):
        got = row["result"]["value"]
        require(type(got["tag"]) is int and got == want, ("wrong binary outcome",req["id"],str(got)[:170]))
    old_reply = rows[-1]["result"]["value"]
    require(old_reply["tag"] == 1 and old_reply["val"]["bytes"] == samples["a function outside its group"].hex(),
            "lost original out-of-group control")
    return dict(calls=len(expected), valid=6, refused=6, previous_roundtrip_accepted=True)


def candidate_ledger(nodes, guarded, ledger, evidence):
    ids = {name:fn["node_id"] for name,fn in nodes.items()}
    before = guarded["proved_functions"]
    require(len(ids) == len(set(ids.values())) == 182 and ids.keys() == before.keys()
            and {n:v for n,v in ids.items() if before[n] != v} == CHANGED
            and ids["ir.bytes_u"] == READER, "unexpected successor node changes")
    prev = ledger["guarded"]["functions"]
    checks = {}
    for name,node in ids.items():
        if name in CHANGED:
            fresh = bool(evidence and evidence["covered"].get(name) == node)
        else:
            fresh = prev[name]["node_id"] == node and prev[name]["external_equation"]
        checks[name] = dict(node_id=node, strict=True, external_equation=fresh,
                            declared_result_proven="post" in nodes[name])
    missing = sorted(n for n,r in checks.items() if not r["external_equation"])
    if evidence:
        require(not missing, ("missing member-checked result",missing))
    return dict(functions=checks, no_equation=missing)


def check_member(cli, guest, root, guarded, ledger, lean):
    source = root / "guarded/progress.json"
    prior = root / "guarded/progress.bf"
    deps = [cli,guest,source,prior,PATCH,PAIR,PROOF,Path(__file__)]
    pins = list(map(digest,deps))
    require(pins[2:6] == [base.SOURCE,base.IMAGE,CHANGE,PAIR_INPUT] and
            guarded["candidate_sha256"] == base.IMAGE and guarded["strict"] == "proven",
            "missing trusted starting image")
    folder = root / "member-checked"
    folder.mkdir()

    def run(*args, refusal=False):
        proc = subprocess.run([cli,*args,"--full","--json"],env=dict(os.environ,BAIFAI_COMPILER=str(guest)),
                              capture_output=True,text=True,timeout=300)
        msg = json.loads(proc.stdout)
        require(proc.returncode == int(refusal) and not msg.get("omitted") and not msg.get("partial")
                and (refusal or not msg.get("diagnostics")), (args,str(msg)[:300]))
        return msg

    src,image,again,total,pair = [folder/p for p in ("member.json","member.bf","again.bf","total.bf","pair.bf")]
    src.write_text(edition(source))
    require(digest(src) == SOURCE,"wrong successor program")
    for seed,dest in [(guest,image),(image,again)]:
        built = run("self-build",src,dest,"--compiler",seed,"--cross-check")
        require(built["success"] is built["cross_checked"] is True and built["compiler_sha256"] == digest(seed)
                and built["wire_sha256"] == SOURCE and built["sha256"] == digest(dest) == IMAGE
                and built["program_id"] == PROGRAM, "changed member compiler bytes")
    view = run("inspect",image)
    proof = run("build-total",src,total)
    strict = run("check",total,"--strict-total")
    checked = run("inspect",total)
    require(proof["total_proven"] is proof["success"] is strict["success"] is True and
            proof["proof_scope"] == scope(total,guest) and proof["guest"]["cross_checked"] is True and
            proof["guest"]["sha256"] == IMAGE and proof["guest"]["compiler_sha256"] == digest(guest) and
            proof["program_id"] == checked["program_id"] == view["program_id"] == strict["program_id"] == PROGRAM,
            "member checker proof binding")
    verdicts = {r["alias"]:r for r in proof["verification"]}
    nodes = {f["bind"]:f for f in checked["declarations"] if f["k"] == "fn"}
    require(nodes.keys() == verdicts.keys() and len(proof["verification"]) == len(verdicts) == 182,
            "member checker inventory")
    for name,node in nodes.items():
        v = verdicts[name]
        c = v["certificate"]
        require(v["node_id"] == node["node_id"] and view["aliases"][name] == "#"+node["node_id"]
                and c["solver"] and c["status"] == "proven"
                and node.pop("cert") == dict(c,status="claimed",verdict="proven"), name)
    require(checked == view and {n for n,v in nodes.items() if "post" in v} == set(guarded["declared_results"])
            and {n:[k for k,b in enumerate(v["body"]["b"]) if b.get("loop")] for n,v in nodes.items()}
                == guarded["headers"],"different certified declarations")
    tests = run("run",image,"--no-cache","--max-steps","50000000")
    require(tests["program_id"] == PROGRAM and tests["success"] and tests["status"] == "complete" and
            len(tests["tests"]) == 4 and all(t["status"] == "passed" for t in tests["tests"]), "compiler self-tests")
    built = run("self-build",PAIR,pair,"--compiler",image,"--cross-check")
    require(built["success"] is built["cross_checked"] is True and built["compiler_sha256"] == IMAGE
            and built["sha256"] == digest(pair) == PAIR_IMAGE and built["wire_sha256"] == PAIR_INPUT
            and built["program_id"] == PAIR_ID, "mutual fixture")
    pair_view = run("inspect",pair)
    require(pair_view["program_id"] == PAIR_ID, "different mutual pair")
    pair_semantics = result_pair.check(folder, pair_view, lean)
    # Native mutual recursion remains an open obligation. It cannot gain
    # native credit from a proof about the inspected program in Lean.
    blocked = folder/"pair-total.bf"
    denied = run("build-total",PAIR,blocked,refusal=True)
    require(denied["success"] is False and not blocked.exists() and len(denied["diagnostics"]) == 1 and
            denied["diagnostics"][0]["code"] == "E_TOTAL_UNPROVEN" and
            denied["diagnostics"][0]["details"]["obligation"] == "mutual recursion", "mutual proof boundary")
    outcomes = check_exports(cli,image,pair,prior)
    evidence = dict(kernel=kernel(folder,nodes),covered=CHANGED) if lean else None
    rows = candidate_ledger(nodes,guarded,ledger,evidence)
    if lean:
        stale = deepcopy(evidence)
        stale["covered"][RULE] = guarded["proved_functions"][RULE]
        try:
            candidate_ledger(nodes,guarded,ledger,stale)
        except AssertionError as exc:
            require(exc.args[0] == ("missing member-checked result",[RULE]), exc)
        else:
            raise AssertionError("credited stale identity rule")
    import result_contracts
    native = result_contracts.check(cli,guest,folder,lean,run)
    require(list(map(digest,deps)) == pins and digest(src) == SOURCE and digest(image) == digest(again) == IMAGE
            and proof["proof_scope"] == scope(total,guest) and digest(pair) == PAIR_IMAGE, "changed member evidence")
    return dict(source_sha256=SOURCE, candidate_sha256=IMAGE, program_id=PROGRAM,
                proof_scope=proof["proof_scope"], strict="proven", self_rebuilt=True, compiler_tests=4,
                inputs=[dict(name=f.name,sha256=h) for f,h in zip(deps,pins)], exports=outcomes,
                native_contracts=native, pair_native="unproven", pair_semantics=pair_semantics, result_ledger=rows, changed=evidence,
                complete_compiler_self_proof="unproven", released=False)
