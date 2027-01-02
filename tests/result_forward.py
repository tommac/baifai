"""Check a two-instruction guest against the linked CALL/EMIT projection."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from guarantee_loaded import VERSION, digest, require, same
from guarantees import scope
from vm_registers import COMPILER
import tail_loaded as vm

TEMPLATE = Path(__file__).with_suffix(".lean")
FIXTURE = TEMPLATE.with_suffix(".bfc")
SOURCE = "8166b97f6b01ad34b764a4b1918fe48e5a051ce44efebc827910b49f978cb2a6"
BINARY = "ca83c817541981c7a58d411dcb46e99da3b46ca2638d6d7e84fee6aa267c528f"
WIRE = "45439a0157f095d8632a100bc70a1402fd7cd59aa5012ebc232f6cd9137756cc"
PROGRAM = "2d714df0fd3951dd0cb43bf0eeddeb3270bcc425f3df261a95e7540a50b2724a"
SEND = "4324675e9f0d3a90e678eb0e566de05a7621addc76a87a0fe72d115612b96e6f"
ECHO = "aebdb278929b7e36d254773ee5b301de0c15021f54ef808fb629209ee837dcb5"
TEST = "0348ed678268ad038ea4914476303784455f3ab2939d42954acea6efb02be5e6"
PRELUDE = "f5261c202e03ac12a08c2b3c11cc0048bb98a40b341e9c30dc1ff201dfc41cf0"
CLAIMS = """layout pair callArgument empty passes returned batchResult result
changedSource readArgument changedDestination""".split()


def inputs():
    return [Path(__file__), TEMPLATE, FIXTURE]


def inspect_pair(view, source):
    require(view["program_id"] == PROGRAM and view["partial"] is False and view["aliases"] ==
            dict(echo="#" + ECHO, send="#" + SEND, nested="#" + TEST), "changed forwarding nodes")
    require(hashlib.sha256(json.dumps(source, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            == WIRE, "changed forwarding SSA")
    nodes = {d["bind"]: d for d in source["declarations"]}
    caller, child = nodes["send"], nodes["echo"]
    require(same(caller["body"], {"b": [dict(p=[], i=[[0,"call","@echo","$0"],[1,"emit","%0"]],
                                              t=["ret","%0"])]})
            and same(child["body"], {"b":[dict(p=[], i=[], t=["ret","$0"])]})
            and all(same(fn["post"], {"b":[dict(p=[], i=[[0,"eq","$ret","$0"]], t=["ret","%0"])]})
                    for fn in (caller, child)), "different caller, child or requirement")


def failure(op, denied, steps, depth):
    coord = dict(region="body", block=0)
    slots = {"$0":27}
    if op != "ret":
        coord["reg"] = 0 if op == "call" else 1
    if op != "call":
        slots["%0"] = 27
    if op == "ret":
        slots["%1"] = None
    stack = [dict(alias="send", node_id=SEND, args=[27], **coord)]
    witness = dict(call_stack=stack, frame_locals=slots, entry_args=[27])
    if denied or op == "call":
        witness["operands"] = [dict(ref="$0" if op == "call" else "%0", type="i64", value=27)]
    details = (dict(capability="io.out") if denied else dict(resource="call_depth", limit=depth)
               if op == "call" else dict(resource="steps", limit=steps))
    return dict(alias="send", node_id=SEND, severity="error", coord=dict(op=op, **coord),
                code="E_CAPABILITY" if denied else "E_RESOURCE", details=details, witness=witness)


def observations(invoke, image, bf):
    cases = [(27,True,4,2,None), (-(1 << 63),True,4,2,None), ((1 << 63)-1,True,4,2,None),
             (27,False,4,2,"emit"), (27,True,2,2,"emit"),
             (27,True,3,2,"ret"), (27,True,4,1,"call")]
    queries = [dict(id=0, method="load", params=dict(path=str(image)))]
    for x, allow, steps, depth, _ in cases:
        args = [dict(bytes=bf.read_bytes().hex()), dict(str="send"), dict(str=json.dumps([x])),
                dict(bool=allow), dict(bool=False), dict(i64=steps), dict(i64=depth)]
        queries.append(dict(id=len(queries), method="call_export",
                            params=dict(alias="eval_export", args=args)))
    rows = [json.loads(line) for line in invoke("serve", data="".join(json.dumps(q)+"\n"
            for q in queries)).splitlines()]
    require(same([r["id"] for r in rows],list(range(len(queries))))
            and all(r["ok"] is True and not r.get("omitted") and not r["result"].get("omitted") for r in rows)
            and rows[0]["result"]["program_id"] == vm.PROGRAM_ID
            and rows[0]["result"]["total_proven"] is False, "wrong interpreter load")
    summaries = []
    for row, (x, allow, steps, depth, err) in zip(rows[1:], cases):
        answer = row["result"]["value"]
        if err is None:
            require(same(answer, dict(tag=1,val=dict(tuple=[str(x),str(x)+"\n",4,4]))), answer)
            summaries.append(answer["val"])
        else:
            expected = failure(err, not allow, steps, depth)
            require(same(answer["tag"],0) and vm.matches_failure(json.loads(answer["val"]), expected),
                    ("wrong refusal",answer))
            summaries.append(dict(code=expected["code"],coord=expected["coord"],details=expected["details"]))
    return summaries


def check(cli, compiler, image, root, linked):
    parent = root / "Forward.lean"
    paths = [*inputs(), compiler, image, parent, cli]
    pins = list(map(digest,paths))
    require(pins[2:6] == [SOURCE, COMPILER, vm.VM, PRELUDE] and linked["kernel_sha256"] == PRELUDE,
            "different guest, VM or forwarding theorem")
    env = dict(os.environ, BAIFAI_COMPILER=str(compiler))

    def invoke(*args, data=""):
        p = subprocess.run([cli,*args],cwd=root,env=env,input=data,text=True,capture_output=True,timeout=90)
        require(p.returncode == 0, (args, p.stdout[:400], p.stderr[:120]))
        return p.stdout

    def command(*args):
        return json.loads(invoke(*args,"--full","--json"))

    bf = root / "send.bf"
    built = command("build-total",FIXTURE,bf)
    guest = built["guest"]
    require(vm.complete(built, PROGRAM) and built["total_proven"] is True and built["not_run"] == ["nested"]
            and built["proof_scope"] == scope(bf,compiler) and digest(bf) == BINARY
            and guest["success"] is guest["cross_checked"] is True and not guest.get("omitted")
            and guest["partial"] is False and guest["program_id"] == PROGRAM
            and guest["wire_sha256"] == WIRE and guest["compiler_sha256"] == COMPILER,
            "changed send proof scope")
    pure, = built["verification"]
    require(pure["alias"] == "echo" and pure["node_id"] == ECHO
            and pure["certificate"]["status"] == "proven" and pure["certificate"]["solver"] == "native-dbm-zone",
            "expected a separate native verdict for echo alone")
    strict = command("check",bf,"--strict-total")
    require(vm.complete(strict,PROGRAM) and strict["not_run"] == ["nested"], "strict forwarding check")
    inspect_pair(command("inspect",bf),command("inspect",bf,"--source"))
    report = command("run",bf,"--allow-io","--max-steps","8","--max-depth","3","--no-cache")
    require(vm.complete(report,PROGRAM) and same(report["tests"],[dict(name="nested",node_id=TEST,
            status="passed",output="27\n",steps=8,contract_steps=4)]),report)
    observed = observations(invoke,image,bf)

    # Recheck the complete interpreter projection and the exact subject in
    # a single Lean input. No imported local olean is trusted.
    code = TEMPLATE.read_text().replace("-- SUBJECT", "def image : List Nat := " + str(list(bf.read_bytes())))
    names = ["LoadedForward." + n for n in CLAIMS]
    script = root / "LoadedForward.lean"
    script.write_text(parent.read_text() + "\n" + code +
                      "".join("#print axioms " + n + "\n" for n in names))
    sha = digest(script)
    proc = subprocess.run(["lean","+"+VERSION,"-j1","-R",root,script], cwd=root,
                          env=dict(os.environ, LEAN_PATH=str(root)),text=True,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,timeout=120)
    require(proc.returncode == 0 and "sorry" not in proc.stdout,
            [s for s in proc.stdout.splitlines() if "error" in s or "sorry" in s][:10])
    all_rows = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                          proc.stdout,re.M)
    rows = [(n,v) for n,v in all_rows if n.startswith("LoadedForward.")]
    require([n for n,_ in rows] == names and
            all(set(v.split(", ")) <= {"","propext","Quot.sound","Classical.choice"} for _,v in all_rows),
            "missing or unsupported forwarding theorem")
    require(list(map(digest,paths)) == pins and digest(bf)==BINARY and digest(script)==sha,
            "changed forwarding evidence")
    return dict(kernel_sha256=sha, prelude_sha256=PRELUDE, axioms=dict(rows), source_sha256=SOURCE,
                proof_sha256=pins[1], harness_sha256=pins[0], artifact_sha256=BINARY, program_id=PROGRAM,
                guest_cases=observed, strict=True, native_proof=["echo"], effectful=["send"],
                scope="pinned layout and successful projected instruction batch, plus finite guest replay",
                complete_vm_refinement="unproven")
