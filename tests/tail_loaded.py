"""Check fresh, byte-bound guest observations against independent finite Lean runs."""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from guarantee_loaded import VERSION, VM_NODE, digest, require, same
from vm_registers import COMPILER

TEMPLATE = Path(__file__).with_suffix(".lean")
FIXTURE = TEMPLATE.with_name("tail_vm.bfc")
STRICT = TEMPLATE.with_suffix(".bfc")
FIXTURE_SHA = "7e9bbe7b8895165245eb3fa609e09255151ace9656e7c3e4958b08d592a1723b"
VM = "8d8e857feb6d0208aca72cbeeda48d5cb07b154b2f94ff0d9b9364f89b56b828"
PROGRAM_ID = "d4e753315ddac465394ab8f764946dff955edda94cecd40d546b46f461bff87e"
PROGRAMS = {VM: PROGRAM_ID,
            VM_NODE["original"]: "75f79bab26a8fa61f5e94a5aa8c0f6d361567e29f6c82a78b622ec7e281279ba"}
PINS = {
    "clocked": ("51f2d583f6a1da0313f7520681086c701890f5152313ba57b9f43b44c5286cb8",
                "e3a7e8d125ce9b672f2d014b43b7326a456da5dfc34898b5dce4d9422392c0f8"),
    "output": ("6b4d27071883cf1065394f320179638a5f32122f7dd39257a5d1492183726f6b",
               "fef4af79da77bfa1047de1e9b99886d0206028401870ad27ebfcad74c1262807"),
    "mutant-clocked": ("e85b081bc224a0b5eb17fc5afb42993f24acf26b211509373b477446fb9a39c7",
                       "ea394e19761afdaac7cc581eff7b25094b24e0bbdac81c67ad727b9e70d40eac"),
    "mutant-output": ("b44bacb15a535dc41ff26c3661ad947b90cccde6536169977ad057decab7d0ec",
                      "1088df841dec47300711a0c1e64aed90779ae021ee053e4a55e09a255dab3362")}
CASES = [
    ("exact", "clocked",36,5,True,"passed"),
    ("short", "clocked",35,5,True,"steps"),
    ("shallow", "clocked",36,4,True,"depth"),
    ("replay", "output",24,6,True,"divZero"),
    ("beforeTrap", "output",23,6,True,"steps"),
    ("permission", "output",24,6,False,"denied"),
    ("partialReplay", "output",12,6,True,"steps"),
    ("changedValue", "mutant-clocked",36,5,True,"assertion"),
    ("changedEffect", "mutant-output",24,6,True,"divZero")]
CODES = {"steps":"E_RESOURCE", "depth":"E_RESOURCE", "denied":"E_CAPABILITY",
         "divZero":"E_DIV_ZERO", "assertion":"E_TEST_ASSERT"}


def review(program, case, corrupt):
    """Require all blocks and operands before interpreting the two small paths."""
    clock = case == "clocked"
    fn = "read" if clock else "noisy"
    n, args = (3,[0]) if clock else (4,[])
    test = dict(k="test", bind=case, eff=[] if clock else ["io.out"], out="unit", body={"b":[
        dict(p=[], i=[[0,"call","@"+fn,n,*args],[1,"eq","%0",33 if clock else 0],[2,"assert","%1"]],
             t=["ret","%2"])]})
    test["in"] = []
    if clock:
        test["mocks"] = {"clock":[10,11,12]}
    branch = ([[1,"sub","$0",1],[2,"clock_now"],[3,"sub" if corrupt else "add","$1","%2"],
               [4,"call_self","%1","%3"]] if clock else
              [[2,"emit",1 if corrupt else "$0"],[3,"wsub","$0",1],[4,"call_self","%3"]])
    helper = dict(k="fn", bind=fn, eff=["clock"] if clock else ["io.out"], out="i64",
                  dec={"b":[dict(p=[],i=[],t=["ret","$0"])]}, body={"b":[
        dict(p=[],i=[[0,"le" if clock else "eq","$0",0]],t=["br","%0",[1],[2]]),
        dict(p=[],i=[] if clock else [[1,"div",1,"$0"]],t=["jmp",[3,"$1" if clock else "%1"]]),
        dict(p=[],i=branch,t=["jmp",[3,"%4"]]),
        dict(p=["i64"],i=[[5,"copy","^0"]],t=["ret","%5"])]})
    helper["in"] = ["i64","i64"] if clock else ["i64"]
    expected = dict(name="cases", ir_version=2, declarations=sorted([test,helper],key=lambda d:d["bind"]))
    require(same(program,expected),("unreviewed guest case",case))


def observe(row, trace, name, case, limit, depth, stop):
    """Unify compressed and traced observations including failure witnesses."""
    ok, report = row["val"]["tuple"]
    data = json.loads(report)
    result, = data["tests"]
    detailed = json.loads(trace["val"])
    log = detailed.pop("trace")
    require(same(data["program_id"],PINS[name][1]) and data["status"] == "complete"
            and data["diagnostics"] == data["holes"] == [] and not data.get("omitted")
            and ok is data["success"] is (stop=="passed") and result["name"] == case
            and result["status"] == ("passed" if ok else "failed")
            and same(detailed,result) and log["truncated"] is False, (name,result,detailed))
    fn = "read" if case == "clocked" else "noisy"
    events = log["events"]
    calls, returns = [], []
    stack = [(case,[])]
    for e in events:
        if e["event"] == "call":
            require(e["alias"] == fn and same(e["depth"],len(stack)),e)
            stack.append((fn,e["args"]))
            calls.append([e["depth"],e["args"]])
        elif e["event"] == "return":
            require(len(stack)>1 and same(e["depth"],len(stack)-1),e)
            stack.pop()
            returns.append([e["depth"],e["value"]])
        else:
            require(e["event"] in ("block","failure"),e)
    if not ok:
        d = result["diagnostic"]
        require(d["severity"] == "error" and d["code"] == CODES[stop]
                and d["alias"] == stack[-1][0] and events[-1]["event"] == "failure"
                and same(events[-1]["coord"],d["coord"]) and events[-1]["code"] == d["code"]
                and same([(f["alias"],f["args"]) for f in d["witness"]["call_stack"]],stack), d)
        if stop in ("steps","depth","denied"):
            require(same(d["details"], {"steps":dict(limit=limit,resource="steps"),
                "depth":dict(limit=depth,resource="call_depth"), "denied":dict(capability="io.out")}[stop]),d)
    else:
        require("diagnostic" not in result and len(stack)==1,"successful residual frame")
    text = result["output"]
    require(re.fullmatch(r"(?:[1-4]\n)*", text),repr(text))
    emitted = [int(s) for s in text.splitlines()]
    caller = log["node_steps"][case]
    steps, contracts = result["steps"], result["contract_steps"]
    require(same(log["total_steps"], steps) and
            same(log["node_steps"],{case:caller,fn:steps-caller}),log)
    return steps,contracts,caller,len(stack)-1,emitted,calls,returns


def integer(n):
    require(type(n) is int and -100 <= n <= 100, n)
    return str(n)


def ints(xs):
    return "[" + ",".join(integer(n) for n in xs) + "]"


def observation(stop, steps, contracts, caller, depth, output, calls, returns):
    entered = "[" + ",".join(f"({integer(n)},{ints(a)})" for n,a in calls) + "]"
    left = "[" + ",".join(f"({integer(n)},{integer(x)})" for n,x in returns) + "]"
    return "⟨." + stop + "," + ",".join([*map(integer,[steps,contracts,caller,depth]),ints(output),entered,left]) + "⟩"



STRICT_SHA = "2fc0b1c525551a19a0b48d2ede6e0ef7feb94744a752874d24033428d514a2ac"
STRICT_BF = "4de8a9621698bdf480091a202c8a47f6842485c0ce94092e5b135220a290baa3"
STRICT_IR = "57a42c3c392f323342ec8b6a487c0fd034a12f7df57b88d455473e91d743ae5a"
BAD_BF = "31a5beacf0ff7bece024bccc18ca30087193e1d725d376479e3bea27aaa68976"


STRICT_ID = "40b5204ff31c46b1ce0ad3c37291795aac25a49b110c950bd64e0bd7a189e9db"
BAD_ID = "3def3bfacf051ae45ed758c37231eb4a30db84931faf22d982caadf5e3cf7f02"
CALLER = "c048d0575b9e2bd1678a311b35d18244624bbf91d1ab04da5422b0d251c2f80c"
RELAY = "13b4937070f0c285472383a732743af61a41af4b556058b2e9c58448332cda77"
CHANGED = "7131aec368338249901769ddad6448a71926f939309618245c103e0b5391893c"


def complete(report, program):
    return (report["success"] is True and report["status"] == "complete"
            and report["program_id"] == program and not report.get("omitted")
            and report["diagnostics"] == report["holes"] == [])


def relay_failures():
    """Expected machine-readable errors for the five exact direct invocations."""
    def frame(node, n, reg=None, region="body"):
        f = dict(alias="relay" if node == RELAY else "caller", node_id=node,
                 args=[n,27], block=2 if node == RELAY else 0, region=region)
        if reg is not None:
            f["reg"] = reg
        return f

    def error(code, stack, coord, details, registers, operands=None):
        top = stack[-1]
        witness = dict(call_stack=stack, entry_args=top["args"],
                       frame_locals={"$0":top["args"][0], "$1":27, **registers})
        if operands is not None:
            witness["operands"] = [dict(ref=r, type="i64", value=v) for r,v in operands]
        return dict(alias=top["alias"], node_id=top["node_id"], severity="error", code=code,
                    coord=coord, details=details, witness=witness)

    return {
        "short": error("E_RESOURCE", [frame(CALLER,3)], dict(region="body",block=0,op="ret"),
                       dict(limit=31,resource="steps"), {"%0":27,"%1":None}),
        "shallow": error("E_RESOURCE", [frame(CALLER,3,0), *[frame(RELAY,n,3) for n in (3,2,1)]],
                         dict(region="body",block=2,reg=3,op="call_self"),
                         dict(limit=4,resource="call_depth"), {"%0":False,"%1":None,"%2":0},
                         [("%2",0),("$1",27)]),
        "denied": error("E_CAPABILITY", [frame(CALLER,3,0),frame(RELAY,3,1)],
                        dict(region="body",block=2,reg=1,op="emit"),
                        dict(capability="io.out"), {"%0":False}, [("$0",3)]),
        "negative": error("E_PRECONDITION", [frame(CALLER,-1,region="pre")],
                          dict(region="pre"), dict(arguments=[-1,27]), {}),
        "changed": error("E_POSTCONDITION", [frame(CHANGED,3,region="post")],
                         dict(region="post"), dict(result=0), {})}


def matches_failure(actual, expected):
    # Textual diagnostics are outside the claim. Scope, types and the complete
    # witness are checked even if the surrounding error code already matches.
    return not actual.get("omitted") and same({k:actual[k] for k in expected}, expected)


def reject_witnesses(observed, expected):
    controls = [
        ("short", ("witness","frame_locals","%0"), 0),
        ("shallow", ("witness","call_stack",2,"args",0), 3),
        ("shallow", ("witness","entry_args",0), 3),
        ("shallow", ("witness","operands",0,"value"), False),
        ("shallow", ("coord","reg"), 2),
        ("denied", ("coord","block"), 0),
        ("denied", ("witness","call_stack",1,"reg"), 3),
        ("negative", ("witness","frame_locals","$0"), 0),
        ("changed", ("witness","call_stack",0,"node_id"), CALLER)]
    require(observed.keys() == expected.keys(), "missing direct failure")
    for name, path, value in controls:
        changed = copy.deepcopy(observed[name])
        target = changed
        for key in path[:-1]:
            target = target[key]
        require(not same(target[path[-1]],value), ("ineffective witness control", name, path))
        target[path[-1]] = value
        require(not matches_failure(changed,expected[name]), ("accepted changed witness",name,path))
    return len(controls)


def exported(invoke, root, image, expected_vm):
    """The same VM's eval_export boundary used in the projected entry proof."""
    bf = root/"relay.bf"
    built = json.loads(invoke("build-total",STRICT,bf,"--full","--json"))
    guest, proof = built["guest"],built["proof_scope"]
    require(complete(built,STRICT_ID) and built["total_proven"] is True
            and guest["success"] is guest["cross_checked"] is True and not guest.get("omitted")
            and guest["program_id"]==STRICT_ID and guest["partial"] is False
            and guest["compiler_sha256"]==proof["compiler_sha256"]==COMPILER
            and proof["gate"]=="strict_total" and built["not_run"]==["nested"]
            and proof["artifact_sha256"]==digest(bf)==STRICT_BF, built)
    loaded = json.loads(invoke("inspect",bf,"--source","--full","--json"))
    require(hashlib.sha256(json.dumps(loaded,sort_keys=True,separators=(",",":")).encode()).hexdigest()
            == guest["wire_sha256"]==STRICT_IR,"changed relay SSA")
    # Strict build defers the IO test. Run it with captured output and exact
    # budgets including the four instructions of the test itself.
    report = json.loads(invoke("run",bf,"--allow-io","--max-steps","36","--max-depth","6","--full","--json"))
    case, = report["tests"]
    require(complete(report,STRICT_ID) and case["status"]=="passed" and case["name"]=="nested"
            and "diagnostic" not in case and not case.get("omitted")
            and case["node_id"]=="2e35a122825aa232b22e661895d011a486a086ce20e8554ec279de577d918ecc"
            and same([case["steps"],case["contract_steps"],case["output"]],[36,24,"3\n2\n1\n27\n"]),report)

    # Hold both postconditions fixed while replacing the forwarded value.
    changed, bad = root/"changed-relay.bfc",root/"bad-value.bf"
    changed.write_bytes(STRICT.read_bytes())
    part = invoke("part",changed,"caller").split("\n;;",1)[0]+"\n"
    require(part.count("(emit v) v)")==1,"changed caller")
    invoke("put",changed,data=part.replace("(emit v) v)","(emit v) 0)"))
    denied = json.loads(invoke("build-total",changed,bad,"--full","--json",fail=True))
    diag, = denied["diagnostics"]
    require(denied["success"] is False and not bad.exists() and diag["alias"]=="caller"
            and not denied.get("omitted") and diag["severity"]=="error"
            and diag["code"]=="E_TOTAL_UNPROVEN_EFFECT_FN"
            and same(diag["coord"],dict(region="post",block=0,op="eq",reg=0))
            and diag["details"]["obligation"]=="postcondition",denied)
    raw = json.loads(invoke("assemble",changed,bad,"--full","--json"))
    require(complete(raw,BAD_ID) and raw["total_proven"] is False
            and raw["guest"]["success"] is raw["guest"]["cross_checked"] is True
            and raw["guest"]["partial"] is False and not raw["guest"].get("omitted")
            and raw["guest"]["program_id"]==BAD_ID
            and raw["guest"]["compiler_sha256"]==COMPILER
            and raw["guest"]["sha256"]==digest(bad)==BAD_BF,raw)

    calls = [
        ("forwarded",3,27,32,5,True),
        ("maxPayload",0,2**63-1,8,2,True),
        ("minPayload",3,-2**63,32,5,True),
        ("short",3,27,31,5,True),
        ("shallow",3,27,32,4,True),
        ("denied",3,27,32,5,False),
        ("negative",-1,27,32,5,True),
        ("changed",3,27,32,5,True)]
    failures, observed = relay_failures(), {}
    queries = [dict(id=0,method="load",params=dict(path=str(image)))]
    for name,n,v,steps,depth,allow in calls:
        subject = bad if name=="changed" else bf
        args = [dict(bytes=subject.read_bytes().hex()),dict(str="caller"),dict(str=json.dumps([n,v])),
                dict(bool=allow),dict(bool=False),dict(i64=steps),dict(i64=depth)]
        queries.append(dict(id=len(queries),method="call_export",params=dict(alias="eval_export",args=args)))
    rows = [json.loads(line) for line in invoke("serve",
            data="".join(json.dumps(q)+"\n" for q in queries)).splitlines()]
    require(same([r["id"] for r in rows],list(range(len(queries))))
            and all(r["ok"] is True and not r.get("omitted") and not r["result"].get("omitted") for r in rows)
            and rows[0]["result"]["program_id"]==PROGRAMS[expected_vm]
            and rows[0]["result"]["total_proven"] is False,"wrong relay replay")
    claims = {}
    for row,(name,n,v,limit,_,_) in zip(rows[1:],calls):
        value = row["result"]["value"]
        if name in failures:
            require(same(value["tag"],0),name)
            d = json.loads(value["val"])
            require(matches_failure(d,failures[name]),(name,d))
            observed[name] = d
        else:
            require(same(value["tag"],1),name)
            result,output,steps,contracts = value["val"]["tuple"]
            emitted = [*range(n,0,-1),v]
            require(result==str(v) and output=="".join(str(x)+"\n" for x in emitted)
                    and same(steps,limit),value)
            # Only literal integer payloads selected above enter the code.
            claimed = f"⟨{v},{emitted},{integer(steps)},{integer(contracts)}⟩"
            claims[name] = f"caller {n} ({v}) = {claimed}"
    require(digest(bf)==STRICT_BF and digest(bad)==BAD_BF,"changed strict artifact")
    return claims,len(calls),reject_witnesses(observed,failures)


def test(cli, compiler, image, root, expected_vm=VM):
    paths = [Path(__file__),TEMPLATE,FIXTURE,cli,compiler,image,STRICT]
    pins = list(map(digest,paths))
    require(expected_vm in (VM, VM_NODE["original"]) and pins[2]==FIXTURE_SHA
            and pins[4:]==[COMPILER,expected_vm,STRICT_SHA],"wrong guest, VM or fixture")
    env = dict(os.environ, BAIFAI_COMPILER=str(compiler))

    def invoke(*args, data="", fail=False):
        p = subprocess.run([cli,*args],cwd=root,env=env,input=data,text=True,
                              capture_output=True,timeout=90)
        require(p.returncode==int(fail),(args,p.returncode,p.stdout[:800],p.stderr[:400]))
        return p.stdout

    queries = [dict(id=0,method="load",params=dict(path=str(image)))]
    cases = {}
    for name,(sha,program_id) in PINS.items():
        # Isolate each pair of unmodified declarations to keep the nested
        # interpreter under its normal outer budget. Do not raise any cap.
        case = name.split("-")[-1]
        fn = "read" if case == "clocked" else "noisy"
        src, bf = root/(name+".bfc"),root/(name+".bf")
        part = invoke("part",FIXTURE,fn,case).splitlines()
        require(part[0].startswith(";; part ") and part[1].startswith("fn "+fn+"(")
                and part[2].startswith("test "+case+" "),part[:3])
        src.write_text("!bf2 cases\n"+"\n".join(part[1:3])+"\n")
        if name != case:
            old,new = ("(+ $1","(- $1") if case == "clocked" else ("(emit $0)","(emit 1)")
            part = invoke("part",src,fn).split("\n;;",1)[0]+"\n"
            require(part.startswith(";; part ") and part.count(old)==1,"unreviewed negative case")
            invoke("put",src,data=part.replace(old,new))
        built = json.loads(invoke("assemble",src,bf,"--full","--json"))
        guest = built["guest"]
        require(built["success"] is guest["success"] is guest["cross_checked"] is True
                and not built["diagnostics"] and not built.get("omitted") and guest["partial"] is False
                and guest["compiler_sha256"] == COMPILER and guest["program_id"]==program_id
                and guest["sha256"]==sha==digest(bf),built)
        review(json.loads(invoke("inspect",bf,"--source","--full","--json")),case,name!=case)
        cases[name] = bf

    for label,name,steps,depth,allow,stop in CASES:
        case = name.split("-")[-1]
        for traced in (False,True):
            args = [dict(bytes=cases[name].read_bytes().hex())]
            if traced:
                args.append(dict(str=case))
            args += [dict(bool=allow),dict(bool=False)]
            if not traced:
                args.append(dict(bool=False))
            args += [dict(i64=steps),dict(i64=depth)]
            params = dict(alias="trace_bf_json" if traced else "run_bf_json",args=args)
            queries.append(dict(id=len(queries),method="call_export",params=params))
    replies = [json.loads(line) for line in invoke("serve",
               data="".join(json.dumps(q)+"\n" for q in queries)).splitlines()]
    require(same([r["id"] for r in replies],list(range(len(queries))))
            and all(r["ok"] is True and not r.get("omitted") and not r["result"].get("omitted") for r in replies)
            and replies[0]["result"]["program_id"]==PROGRAMS[expected_vm]
            and replies[0]["result"]["total_proven"] is False,"wrong loaded VM or response")
    results = [r["result"]["value"] for r in replies[1:]]
    require(all(same(v["tag"],1) for v in results),"one guest program refused to load")

    observations, models, checks = {}, {}, []
    for j,(label,name,limit,depth,allow,stop) in enumerate(CASES):
        case = name.split("-")[-1]
        v = observe(*results[2*j:2*j+2],name,case,limit,depth,stop)
        observations[label] = (stop,*v)
        changed = str(case != name).lower()
        body = "clocked "+changed if case=="clocked" else "noisy "+changed+" 4"
        models[label] = f"run {limit} {depth} {str(allow).lower()} ({body})"
        checks.append(f"theorem {label} : {models[label]} = {observation(stop,*v)} := by rfl")
        checks.append("#print axioms "+label)
    direct, count, witness_rejected = exported(invoke,root,image,expected_vm)
    for label,statement in direct.items():
        checks.extend([f"theorem {label} : {statement} := by rfl","#print axioms "+label])
    code = TEMPLATE.read_text().replace("-- OBSERVED","\n".join(checks))
    file = root/"LoadedEffects.lean"
    file.write_text(code)
    before = digest(file)

    def lean(f):
        return subprocess.run(["lean","+"+VERSION,"-j1","-R",root,f],cwd=root,
                              env=dict(os.environ,LEAN_PATH=str(root)),text=True,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)

    p = lean(file)
    require(p.returncode==0 and "sorry" not in p.stdout,p.stdout[:1500])
    rows = re.findall(r"^'LoadedEffects[.]([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                      p.stdout,re.M)
    require([k for k,_ in rows]==['relayCosts','callerCosts',*models,*direct] and
            all(set(a.split(", ")) <= {"","propext","Classical.choice","Quot.sound"} for _,a in rows),p.stdout[:1200])

    # Fail only on the intended, well-typed discrepancy. In particular a
    # doubled output during replay must fail even if every other field agrees.
    wrong = root/"WrongEffects.lean"
    controls = {"exact":dict(steps=35), "short":dict(stop="passed"), "shallow":dict(contracts=4),
                "replay":dict(output=[4,3,2,1]*2), "beforeTrap":dict(stop="divZero"),
                "permission":dict(output=[4]), "partialReplay":dict(output=[4,3,2]),
                "changedValue":dict(returns=observations["exact"][-1]),
                "changedEffect":dict(output=observations["replay"][5])}
    bad, expected = code+"\nnamespace LoadedEffects\n",[]
    for label,updates in controls.items():
        keys = ("stop","steps","contracts","caller","depth","output","calls","returns")
        claims = dict(zip(keys,observations[label]))
        claims.update(updates)
        bad += f"theorem reject_{label} : {models[label]} = {observation(**claims)} := by rfl\n"
        expected.append(bad.count("\n"))
    bad += "theorem lostPost : caller 3 27 = ⟨27,[3,2,1,27],32,22⟩ := by rfl\n"
    expected.append(bad.count("\n"))
    wrong.write_text(bad+"end LoadedEffects\n")
    denied = lean(wrong)
    errors = re.findall(r"WrongEffects[.]lean:(\d+):\d+: error[^:]*: ([^\n]*)",denied.stdout)
    require(denied.returncode==1 and [int(k) for k,_ in errors]==expected
            and all("Tactic `rfl` failed" in msg for _,msg in errors)
            and denied.stdout.count(": error")==len(expected), (expected,errors,denied.stdout[-700:]))
    require(before==digest(file) and pins==list(map(digest,paths))
            and all(digest(path)==PINS[name][0] for name,path in cases.items()),"loaded input changed")
    return dict(vm_sha256=expected_vm, guest_sha256=COMPILER, fixture_sha256=FIXTURE_SHA,
                inputs={f.name:d for f,d in zip(paths,pins)}, artifacts={k:v[0] for k,v in PINS.items()},
                kernel_sha256=before, axioms=dict(rows), rejected=len(expected), replays=len(results)+count,
                witness_rejected=witness_rejected, strict_artifact_sha256=STRICT_BF, changed_artifact_sha256=BAD_BF, postcondition_control=True,
                scope="finite loaded observations, call and return values, effect order, failure and exact budgets",
                complete_vm_refinement="unproven")
