"""Extract every vm_turn block and test progress without taking a Path as input."""
from copy import deepcopy
import os
from pathlib import Path
import re
import subprocess

from guarantee_loaded import VERSION, digest, require
import tail_allocation
import tail_chain
import tail_cost
import tail_export
import tail_loop
import tail_nested
import tail_operands
import tail_ordinary
import tail_region
import tail_site
import vm_invocation as old

TEMPLATE = Path(__file__).with_suffix(".lean")
CLAIMS = ["turnExact", "saturation", "transfer", "boundedRun", "allReturns"]


def emit(fields, calls, b, op, xs):
    def a(i):
        return old.atom(xs[i], b)
    if op == "inj" and xs[1] in (220, 89):
        label = {220: "Turn", 89: "Code"}[xs[1]]
        return f"(Sum.{['inl','inr'][xs[0]]} {a(2)} : {label})"
    if op == "list_push":
        return f"{a(0)} ++ [{a(1)}]"
    if op == "not":
        return f"!{a(0)}"
    if op == "ne":
        return f"{a(0)} != {a(1)}"
    if op == "sub":
        # Both checked threshold subtractions are in range by saturation.
        return f"{a(0)} - {a(1)}"
    if op == "tup" and len(xs) == 5:
        return f"(⟨ctx {a(0)}, {a(1)}, {a(2)}, {a(3)}, {a(4)}⟩ : Saved)"
    return old.expression(fields, calls, b, op, xs)


def project(fs):
    fields = tail_chain.fields
    return old.graph(fs["vm_turn"], {0:(3,"Store"),11:(20,"W")},
        {"$1":fields(3), "%0":fields(6), "%1":fields(8), "%4":{3:"trace"},
         "%25":fields(5), "%26":{5:"pc"}, "%30":{4:"id"},
         "%2":{6:"regions"}, "%34":{2:"ensures"}},
        {"@vm_record_call_trace":"p.record", "@vm_depth":"depth", "@vm_elide_post":"skip e",
         "@vm_invoke_body":"body e d", "@vm_finish":"finishBody e t",
         "@vm_blocks":"t.blocks", "@get_block":"t.instructions", "@get_inst":"p.inst",
         "@vm_call_args":"p.prepare"}, ["i64",201,"bool"], 220, 25,
        "turnImpl (e : Sem) (d : Dispatch) (t : Runtime) (p : Ports) "
        "(a0 : W) (a1 : Calls) (a2 : Bool) : Turn", emit=emit)


def render(fs, prelude):
    proof = TEMPLATE.read_text().replace("-- TURN_EQUATIONS", project(fs))
    return prelude + "\n" + proof + "".join(
        "#print axioms Transfer." + name + "\n" for name in CLAIMS)


RETURN = TEMPLATE.with_name("tail_return.lean")
RETURN_CLAIMS = ["calibrated", "chargeSafe", "leaveSafe", "finishValue", "finishSafe",
                 "restoreSafe", "usedMono", "resumeSpent", "stackSpent", "selected",
                 "completeSpent", "completeSafe"]
FIRST = [("Operands",tail_operands),("Ordinary",tail_ordinary),("TailSite",tail_site)]


DEPTH = [TEMPLATE.with_name("tail_depth"+suffix+".lean")
         for suffix in ("", "_batch", "_region", "_turn", "_chain", "_fixed")]
DEPTH_CLAIMS = """
childRoom invokeAgree
ordinaryCallAgree dispatchAgree oneAgree lapAgree runBatchAgree instAgree
prefixAgree blockAgree loopAgree runAgree regionAgree
bodyAgree finishAgree startAgree skipAgree suspendAgree turnAgree restoreAgree feeAgree resumedAgree
tailRoom unwindAgree completeAgree leftAgree chainAgree oneLevel
admission noRoom arbitraryBase moreLevels enough recursiveEquation solution uniqueAt uniqueCall
turnDepth closedProgress launchStable exportStable closedExport
""".split()


LOOP = TEMPLATE.with_name("tail_loop.lean")
LOOP_CLAIMS = ["beginExact","lapExact","unique","edgeFacts","backEdge","oneLap","total",
               "runExact","simulation"]
SUFFIX = TEMPLATE.with_name("tail_suffix.lean")
SUFFIX_CLAIMS = ["prefixIndex","loopIndex","runIndex","bodyIndex","turnIndex","pathIndex","restoreRank"]


def inputs():
    files = [Path(__file__), TEMPLATE, RETURN, Path(tail_allocation.__file__), *DEPTH]
    files.extend([LOOP, Path(tail_loop.__file__), SUFFIX])
    for m in [tail_cost,tail_nested,tail_operands,tail_ordinary,tail_site,tail_region,tail_export]:
        files.extend([Path(m.__file__),m.TEMPLATE])
    return files


def check(fs, root, previous, node=False):
    prelude = root / "Nested.lean"
    paths = inputs()
    pins = list(map(digest, paths))
    require(digest(prelude) == previous, "changed nested projection")
    code = prelude.read_text()
    groups = [(ns,m.CLAIMS) for ns,m in FIRST]
    for _, m in FIRST:
        code = m.render(fs, code)
    code = render(fs,code) + "\n" + RETURN.read_text() + "\n"
    code = tail_export.render(fs,tail_region.render(fs,code))
    groups.extend([("Transfer",CLAIMS), ("TailReturn",RETURN_CLAIMS),
                   ("RegionsVM",tail_region.CLAIMS), ("ExportVM",tail_export.CLAIMS)])
    code += "\n" + "\n".join(f.read_text() for f in DEPTH)
    code += "".join("#print axioms DepthVM."+name+"\n" for name in DEPTH_CLAIMS)
    groups.append(("DepthVM",DEPTH_CLAIMS))
    code += "\n" + LOOP.read_text().replace("-- INSPECTED",tail_loop.render(fs))
    code += "\n" + SUFFIX.read_text()
    for ns,claims in [("LoopImage",LOOP_CLAIMS), ("SuffixVM",SUFFIX_CLAIMS)]:
        groups.append((ns,claims))
        code += "".join("#print axioms "+ns+"."+name+"\n" for name in claims)
    names = [ns+"."+n for ns,claims in groups for n in claims]
    lemma = root / "Progress.lean"
    lemma.write_text(code)
    before = digest(lemma)

    def compile_lean(path):
        return subprocess.run(["lean", "+" + VERSION, "-j1", "-R", root, path], cwd=root,
                              env=dict(os.environ, LEAN_PATH=str(root)), text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)

    good = compile_lean(lemma)
    require(good.returncode == 0 and "sorry" not in good.stdout,
            [l for l in good.stdout.splitlines() if "error" in l or "sorry" in l][:10])
    all_rows = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                          good.stdout, re.M)
    rows = all_rows[-len(names):]
    require([name for name,_ in rows] == names and
            all(set(a.split(", ")) <= {"","propext","Classical.choice","Quot.sound"} for _,a in all_rows),
            "missing or untrusted transition proof")

    allocations = tail_allocation.validate(fs, node)
    controls = tail_allocation.controls(fs, node) + tail_loop.controls(fs) + [x for _,m in FIRST for x in m.controls(fs)]
    # These constructors and loop headers are manually projected. A stale
    # projection must fail before Lean even if the change is type correct.
    for name in tail_region.PINS:
        changed = {**fs,name:deepcopy(fs[name])}
        changed[name]["body"]["b"][0]["i"][0][-1] = "$99"
        try:
            tail_region.render(changed, "")
        except AssertionError as exc:
            require(str(exc) == name, exc)
        else:
            raise AssertionError(("stale loop",name))
        controls.append(name)
    for pc, idx, col, value in [(38,8,1,"ge"),(39,0,4,2),(48,3,-1,"%128")]:
        block = deepcopy(fs["vm_eval_one_block"])
        block["body"]["b"][pc]["i"][idx][col] = value
        try:
            tail_region.block_paths(block)
        except AssertionError as exc:
            require(str(exc) in ("term test","unchecked term charge","block counter lineage"), exc)
        else:
            raise AssertionError(("unpaid terminator",pc))
        controls.append(("vm_eval_one_block",pc))

    # One Lean run checks every counterexample. A type error or a timeout
    # must never pass as a semantic rejection.
    wrong = prelude.read_text()
    expected = []
    def add_negative(section, claim):
        nonlocal wrong
        start = section.index("theorem "+claim+" ")
        end = section.index("\n\n",start)
        low = wrong.count("\n")+section[:start].count("\n")+1
        expected.append((low,low+section[start:end].count("\n"),claim))
        wrong += section+"\n"
    for _,m in FIRST:
        add_negative(m.mutation(fs),m.MUTANT_CLAIM)

    # Exercise both guards on a successful sentinel runner. The first
    # mutation admits a frame at the limit. The second drops both single
    # refusals, allowing execution whenever just one check fails.
    start = code.index("theorem admission (f : W)")
    admission = code[start:code.index("\n\n",start)]
    for index, op in [(4,"gt"), (5,"and")]:
        changed = {**fs, "vm_invoke_fn":deepcopy(fs["vm_invoke_fn"])}
        changed["vm_invoke_fn"]["body"]["b"][0]["i"][index][1] = op
        section = tail_chain.project(changed)
        start = section.index("def invokeImpl232 ")
        body = section[start:section.index("\ndef completeImpl ",start)]
        name = "guard"+str(index)
        part = "\nnamespace DepthControl"+str(index)+"\nopen Invocation ChainReplay\n"
        part += "set_option maxRecDepth 8192\n"
        part += "attribute [local irreducible] Int64.lt Int64.decLt Int64.ofNat\n"
        part += body + "\n" + admission.replace("theorem admission ", "theorem "+name+" ")
        part += "\n\nend DepthControl"+str(index)+"\n"
        add_negative(part,name)

    negatives = [
        ("vm_turn",3,5,1,"or","turnImpl","turnExact","Transfer"),
        ("vm_turn",10,4,-1,"%48","turnImpl","turnExact","Transfer"),
        ("vm_turn",12,1,1,"lt","turnImpl","turnExact","Transfer"),
        ("vm_turn",15,0,1,"wsub","turnImpl","turnExact","Transfer"),
        ("vm_turn",19,0,1,"wsub","turnImpl","turnExact","Transfer"),
        ("vm_tail_prefix",3,2,-1,1,"prefixImpl","prefixExact","RegionsVM"),
        ("vm_tail_prefix",5,9,3,"%9","prefixImpl","prefixExact","RegionsVM"),
        ("vm_tail_prefix",7,2,2,"%21","prefixImpl","prefixExact","RegionsVM"),
        ("eval_export",14,2,6,"$6","entry","entryExact","ExportVM"),
        ("eval_export",14,9,-1,True,"entry","entryExact","ExportVM"),
        ("eval_export",16,6,2,4,"entry","entryExact","ExportVM"),
        ("eval_export",16,7,2,3,"entry","entryExact","ExportVM")]
    # For substitutions, use the unmodified dependencies and re-render just
    # the affected definition. Compare it to the independently written model.
    wrong += code[code.index("namespace Transfer\n"):]
    for j,(pc,path,value) in enumerate([
            (0,("t",1,2),0), (1,("i",8,3),2), (6,("i",2,1),"ge"),
            (5,("t",1,2),"%18"), (5,("t",1,7),"%13"), (5,("t",1,8),"%14")]):
        key = "vm_eval_region_loop"
        changed = {**fs,key:deepcopy(fs[key])}
        row = changed[key]["body"]["b"][pc]
        for k in path[:-1]:
            row = row[k]
        row[path[-1]] = value
        # Restrict the negative lap to one concrete tail flag so there is
        # exactly one failing equality for each change in the guest graph.
        name = "wrongLoop"+str(j)
        ns = "LoopControl"+str(j)
        part = "\nnamespace "+ns+"\nopen Invocation ChainReplay RegionsVM LoopImage\n"
        part += "set_option maxRecDepth 8192\n"
        part += "attribute [local irreducible] block prefixImpl ticks Int64.sub Int64.lt Int64.decLt Int64.ofNat\n"
        part += tail_loop.render(changed)
        if pc == 0:
            part += "\ntheorem "+name+" : beginImpl = beginSpec := by rfl"
        else:
            part += "\ntheorem "+name+" (e p) (r : Request) (q s prev) :\n"
            part += "    lapImpl e p {r with tail := true} q s prev =\n"
            part += "    lapSpec e p {r with tail := true} q s prev := by rfl"
        add_negative(part+"\n\nend "+ns+"\n",name)

    for j,(name,b,i,col,value,fn,claim,ns) in enumerate(negatives):
        changed = {**fs,name:deepcopy(fs[name])}
        changed[name]["body"]["b"][b]["i"][i][col] = value
        if ns == "Transfer":
            body = project(changed)
        else:
            section = (tail_export if ns == "ExportVM" else tail_region).render(changed,"")
            start = section.index("def "+fn+" ")
            body = section[start:section.index("\n\n",start)]
        start = code.index("theorem "+claim+" ")
        statement = code[start:code.index("\n",start)]
        new, thm = "changed"+str(j), "refuse"+str(j)
        modified = body.replace("def "+fn+" ","def "+new+" ")
        statement = statement.replace(claim,thm).replace(": "+fn+" =",": "+new+" =")
        part = "\nnamespace "+ns+"\nopen Invocation ChainReplay TailCost RegionsVM\n"
        part += "set_option maxRecDepth 8192\n"
        if ns == "Transfer":
            # Avoid expanding the implementation of signed words when the
            # mutated branches differ. The positive equality uses the same
            # reductions, and saturation checks the actual signed arithmetic.
            part += "attribute [local irreducible] Int64.add Int64.sub Int64.neg Int64.lt Int64.decLt Int64.ofNat\n"
        if ns == "ExportVM":
            part += "attribute [local irreducible] engineAt invokeImpl232\n"
        part += modified+"\n"+statement+"\n\nend "+ns+"\n"
        add_negative(part,thm)
    bad = root / "BadProgress.lean"
    bad.write_text(wrong)
    q = compile_lean(bad)
    errs = re.findall(r"BadProgress[.]lean:(\d+):\d+: error[^:]*: ([^\n]*)",q.stdout)
    require(q.returncode == 1 and len(errs) == len(expected) == q.stdout.count(": error")
            and all(lo <= int(row) <= hi and "Tactic `rfl` failed" in text
                    for (row,text),(lo,hi,_) in zip(errs,expected)),
            (expected,errs[:24],q.stdout[-600:]))
    require(digest(lemma) == before and digest(prelude) == previous and
            list(map(digest, paths)) == pins, "changed projected VM proofs")
    return dict(kernel_sha256=before,prelude_sha256=previous,allocation=allocations,
                inputs={p.name:h for p,h in zip(paths,pins)},axioms=dict(rows),
                rejected=len(controls)+len(expected), block_store_paths=len(tail_region.block_paths(fs["vm_eval_one_block"])),
                scope="unique recursive invocation replies, successful counters and every continuing turn in the projection",
                complete_vm_refinement="unproven")
