"""Native result obligations in the compiler that carries them.

Each edition must pass both strict replay and a byte-exact self-build.
No equation is inherited by a changed node, including callers of a new post.
"""
from copy import deepcopy
import json
import os
import re
from pathlib import Path

from guarantees import digest, require, scope
import next_results as extra
import result_member as member
import result_retention as retention
import result_repeat
import retention_alias
import self_proof_bytes as octets
import self_proof_constants as constants
import self_proof_dispatch as dispatch
import self_proof_results as structural
import self_proof_words as words

REVIEW = Path(__file__).resolve().parents[1] / "verification/native-result-review.md"
REVIEW_SHA = "8044eb38a4da5ae775d559a19c6332187fd5efc6178c5c00c97a0f8d90199609"
NEXT_REVIEW = REVIEW.with_name("next-result-review.md")
NEXT_REVIEW_SHA = "de1c14695d8f05120ba141287570a5e8826c6dd032ed27a41b812c8cf3f250b8"
FAMILIES = {
    "access": "1bb5b0c43f36af8d4ece057db490ea660099fa36132cd702c72b7a2946af6374",
    "arena": "8c9f7d07aa067eae7050f2611844e6e0c4fb89651b5ed442fa7799f440c7a119",
    "scalar": "8a62f8e8e22255e692112474adaf3d0bfc5b4f6a9394f06e36c8cffa3b8bd1fa",
    "encoding": "f87ff691e78ce3652d64f9a212c196eade8a188439fea93612dfc8f59faab651",
}
# Each is produced directly from the pinned member compiler.
REBUILD = ("72ea2b967a610d1cfa89ce5bee72578e7fd62292654609575af6add2a1092641",
           "b927650df1a9d64d3a3b3f87133d1430785f19e9c291a45872d28142f8883a3a",
           "f34312f688b74560d03db520f1fca7cc45cc1873b1e4e5ab513ab394f34fa950")
APPEND = ("37535fae1718b51e4b324ff1225ec8dcb68899d27dfc61a23a5ecc4d128d17c3",
          "3a7b14341ef2120805c944d808bbe2c280b6ad68bd77359bab144bab804091db",
          "9aa122e2591d0b5dd04f13479fe8b4e31b60259e1ee2d97d2aa07c8ce0fe9d8f")


def wire(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n"


def requirements(files):
    # Three closed constants come from the fixed v2 test oracle. The fourth
    # (vm.arena_init) has its own, separately checked, record construction.
    posts = {k: constants.postcondition(constants.RESULT_TYPES[k], v)
             for k,v in constants.expected_values().items() if k != "vm.arena_init"}
    for name, path in files.items():
        require(digest(path) == FAMILIES[name], "changed " + name + " requirements")
        group = json.loads(path.read_bytes())
        require(posts.keys().isdisjoint(group), "conflicting contracts")
        posts.update(group)
    require(len(posts) == 27 and "vm.alloc_val" in posts, "incomplete postconditions")
    return posts


def edition(base, posts):
    doc = json.loads(base.read_bytes())
    names = set()
    for n in doc["declarations"]:
        k = n["bind"]
        if k in posts:
            require(k not in names and n["k"] == "fn" and "post" not in n, k)
            names.add(k)
            n["post"] = posts[k]
    require(names == posts.keys(), "unknown contract target")
    return doc


def normalized(view, added):
    # Resolve only call operands, never matching string or byte constants.
    by_id = {"#" + n["node_id"]: "@" + n["bind"] for n in view["declarations"]}
    require(len(by_id) == len(view["declarations"]) == 186, "non-unique declarations")
    result = {}
    for node in deepcopy(view["declarations"]):
        name = node["bind"]
        require(by_id["#" + node.pop("node_id")] == "@" + name and name not in result, name)
        if name in added:
            node.pop("post")
        for field in ("pre", "body", "post", "dec"):
            region = node.get(field)
            if not region:
                continue
            for block in region["b"]:
                for i in block["i"]:
                    if i[1] == "call" and i[2].startswith("#"):
                        i[2] = by_id[i[2]]
        result[name] = node
    return wire([result,{k:by_id[v] for k,v in view["aliases"].items()}])


def observed_post(post, aliases):
    result = deepcopy(post)
    for b in result["b"]:
        for i in b["i"]:
            if i[1] == "call":
                require(i[2].startswith("@"), "unresolved postcondition call")
                i[2] = aliases[i[2][1:]]
            if i[1] == "inj" and i[3] == 45:
                i[3] = {"sum":["unit","i64"]}
    return result


def mutate(name,blocks):
    if name in extra.NAMES:
        return extra.mutate(name, blocks)
    ins = blocks[0]["i"]
    if name == "wire.parse_type":
        # Discard the delegated result, including any successfully parsed type.
        ins.extend([[3, "const_str", "E_WIRE: invalid encoding"], [4, "inj", 0, 109, "%3"]])
        blocks[0]["t"][1] = "%4"
        return
    if name == "wire.parse_type_walk":
        blocks[1]["i"][0][2] = "E_WIRE: invalid encoding"
        return
    try:
        structural.break_result(name, blocks)
    except AssertionError:
        if name in constants.RESULT_TYPES:
            reg, arg = {"wire.opcode_table":(62,2),"bf.opcode_arity_map":(5,4),
                        "type_pool.init":(5,4),"vm.arena_init":(6,3)}[name]
            ins[reg][arg]+=1
        elif name.startswith('ir.map_') or name=='sha256.word_u':
            blocks[1]["t"][1]=1
        elif name=="bin.raw_str":
            ins[0]=[0,"const_bytes",""]
        elif name=="bin.raw_bytes":
            ins[2]=[2,"bytes_concat","$0","%1"]
        elif name=="bin.u16_le":
            ins[1][3]=7
        elif name=="sha256.rotr32":
            ins[2][2]=31
        else:
            raise AssertionError(name)


def controls(run,folder,doc,posts):
    wrong = []
    for fn in doc["declarations"]:
        if fn["bind"] not in posts:
            continue
        copy = deepcopy(fn)
        mutate(fn["bind"],copy["body"]["b"])
        copy["bind"] = "wrong_" + fn["bind"]
        wrong.append(copy)
    path,out = folder/"wrong.json",folder/"wrong.bf"
    path.write_text(wire(dict(doc,declarations=doc["declarations"]+wrong)))
    denied = run("build-total",path,out,refusal=True)
    errors = denied["diagnostics"]
    require(not denied["success"] and not denied.get("total_proven") and not out.exists()
            and "proof_scope" not in denied and len(errors) == len(wrong) == len(posts)
            and {d["alias"] for d in errors} == {w["bind"] for w in wrong}
            and all(d["code"] == "E_COUNTEREXAMPLE" and d["details"].get("underlying_code") == "E_POSTCONDITION"
                    and "overruled_proof" not in d["details"] for d in errors),
            ("incorrect postcondition control",str(errors)[:300]))
    return {d["alias"].removeprefix("wrong_"):d["code"] for d in errors}


def encoders(folder,nodes,aliases):
    # The schedule has its own body pins. Recheck only rotation here.
    from self_proof_dispatch import PRELUDE, projection, replay
    selected = {k:nodes[k] for k in octets.TYPES}
    script = folder / "Encoder.lean"
    script.write_text(octets.project(selected, {aliases[k]:k for k in selected}))
    checked = octets.run_kernel(script)
    body, calls = projection(nodes["sha256.rotr32"], {})
    require(not calls,"unexpected rotation dependency")
    proof = words.CLAIMS[words.CLAIMS.index("theorem rotateResult"):words.CLAIMS.index("theorem firstResult")]
    rotate = replay(folder,"Rotate",[PRELUDE,words.SPEC,"def observedRotate (x0 x1 : W) : W := "+body,
                                    proof,"#print axioms rotateResult"],{"rotateResult"},"masked_word_shifts")
    return dict(encoder=checked,encoder_sha256=digest(script),rotate=rotate)


def reviewed(text, fixed, append):
    names = re.findall(r"^\| `([a-z0-9._]+)` \|",text,re.M)
    first,second = fixed["native_results"],append["native_results"]
    return (len(names)==len(second)==29 and set(names)==second.keys()
            and names[-1]=="json.push_node" and set(names[:-1])==first.keys()
            and all(row["node_id"]==second[name]["node_id"] for name,row in first.items())
            and all(stage["candidate_sha256"] in text for stage in (fixed,append)))


def reviewed_next(text, append, latest):
    names = re.findall(r"^\| `([a-z0-9._]+)` \|", text, re.M)
    previous, current = append["native_results"], latest["native_results"]
    return (len(names) == len(extra.NAMES) == 2 and set(names) == extra.NAMES
            and len(current) == 31 and current.keys() - previous.keys() == extra.NAMES
            and all(current[k]["node_id"] == row["node_id"] for k, row in previous.items())
            and all(current[k]["node_id"] in text for k in extra.NAMES)
            and extra.SHA in text and latest["program_id"] in text and latest["candidate_sha256"] in text)


def check(cli,guest,root,lean,run):
    base = root/"member.json"
    parent = root/"member.bf"
    files = {name:member.PATCH.with_name(name+"-results.json") for name in FAMILIES}
    sources = [constants, structural, octets, dispatch, words, extra, member, member.binary,
               member.pipeline, member.base, member.result_pair]
    paths = [base,parent,cli,guest,Path(__file__),*(Path(m.__file__) for m in sources),
             member.PROOF,member.PAIR,member.PATCH,REVIEW,NEXT_REVIEW,extra.PATCH,extra.PROOF,*files.values(),
             *retention.inputs(), *result_repeat.inputs(), *retention_alias.inputs()]
    pins = list(map(digest,paths))
    require(pins[:2] == [member.SOURCE,member.IMAGE], "different starting compiler")
    reference = run("inspect",parent)
    expected = normalized(reference,{})
    prior = {n["bind"] for n in reference["declarations"] if "post" in n}
    require(prior == {"wire.parse_type","wire.parse_type_walk"}, "lost incumbent results")
    posts = requirements(files)
    # Validate the old option, but neither value can skip a self-build.
    require(os.environ.get("BAIFAI_TEST_APPEND_REBUILD", "1") in {"0", "1"},
            "invalid append rebuild selection")
    first = {k:v for k,v in posts.items() if k != "json.push_node"}
    require(digest(extra.PATCH) == extra.SHA, "changed additional requirements")
    additional = json.loads(extra.PATCH.read_bytes())
    require(additional.keys() == extra.NAMES and posts.keys().isdisjoint(additional),
            "missing or conflicting additional contracts")
    combined = {**posts, **additional}

    alt, interpreter = retention.build(cli,guest,root/"retention")
    if lean:
        interpreter["collector_model"] = retention_alias.check(root/"retention")

    def stage(name,added,identity):
        folder = root/name
        folder.mkdir()
        src,raw,total = [folder/p for p in ("result.json","result.bf","total.bf")]
        document = edition(base,added)
        src.write_text(wire(document))
        source,image,program = identity
        require(digest(src) == source, "different native obligations")
        def build(seed,dest):
            args = ("self-build",src,dest,"--compiler",seed,"--cross-check")
            if seed == guest:
                b = run(*args)
            else:
                require(seed == raw and digest(alt) == interpreter["cli_sha256"], "wrong replay command")
                b = retention.invoke(alt,*args)
                count = len(prior) + len(added)
                require(digest(alt) == interpreter["cli_sha256"] and
                        (b["compile_steps"],b["contract_steps"]) == retention.COSTS[count],
                        "changed self-build charges")
            require(b["success"] is b["cross_checked"] is True and b["partial"] is False
                    and b["compiler_sha256"] == digest(seed) and b["wire_sha256"] == source
                    and b["sha256"] == digest(dest) == image and b["program_id"] == program,
                    "wrong source, compiler or bytes")
            return b

        build(guest,raw)
        again = folder/"again.bf"
        result = build(raw,again)
        require(again.read_bytes() == raw.read_bytes() and result["contract_steps"] > 0
                and result["compile_steps"] > 0 and result["compiler_sha256"] == image,
                "compiler failed to reproduce itself with contracts")
        rebuilt = {k:result[k] for k in ("compiler_sha256","sha256","compile_steps","contract_steps")}
        proof = run("build-total",src,total)
        strict = run("check",total,"--strict-total")
        view,seen = run("inspect",raw),run("inspect",total)
        require(proof["total_proven"] is proof["success"] is strict["success"] is True
                and proof["program_id"] == strict["program_id"] == view["program_id"] == seen["program_id"] == program
                and proof["guest"]["cross_checked"] is True and proof["guest"]["sha256"] == image
                and proof["guest"]["compiler_sha256"] == digest(guest) and proof["proof_scope"] == scope(total,guest)
                and normalized(view,added) == expected, "different compiler bodies, calls, tests or domains")
        nodes = {n["bind"]:n for n in seen["declarations"] if n["k"]=="fn"}
        reports = {v["alias"]:v for v in proof["verification"]}
        require(len(reports) == len(proof["verification"]) == len(nodes) == 182 and nodes.keys()==reports.keys()
                and {k for k,n in nodes.items() if "post" in n} == prior | added.keys(),"wrong results inventory")
        credited = {}
        for k,node in nodes.items():
            v = reports[k]
            c = v["certificate"]
            require(v["node_id"] == node["node_id"] and view["aliases"][k] == "#" + node["node_id"]
                    and c["status"] == "proven" and c["solver"].startswith("native-")
                    and node.pop("cert") == dict(c,status="claimed",verdict="proven"),k)
            if k in added:
                require(wire(node["post"]) == wire(observed_post(added[k],view["aliases"])),k)
            if "post" in node:
                credited[k] = dict(node_id=node["node_id"],solver=c["solver"])
        require(wire(view) == wire(seen), "strict build changed program")
        tests = run("run",raw,"--max-steps","50000000","--no-cache")
        require(tests["program_id"] == program and tests["success"] and tests["status"] == "complete"
                and len(tests["tests"]) == 4 and all(t["status"] == "passed" for t in tests["tests"]),
                "wrong compiler test outcomes")
        outcomes = member.check_exports(cli,raw,root/"pair.bf",root.parent/"guarded/progress.bf",program)
        replay = dict(ssa=result_repeat.check(folder,nodes,credited),
                      encoding=encoders(folder,nodes,view["aliases"]),
                      identities=member.kernel(folder,nodes)) if lean else None
        require(digest(raw) == image and digest(src) == source and scope(total,guest) == proof["proof_scope"],
                "native result evidence changed")
        if lean and image == extra.IMAGE:
            replay["additional"] = extra.kernel(folder,nodes)
        rejected = controls(run,folder,document,credited)
        return dict(source_sha256=source,candidate_sha256=image,program_id=program,strict_proofs=len(nodes),
                    proof_scope=proof["proof_scope"],native_results=credited,
                    no_postcondition=sorted(nodes.keys()-credited.keys()),self_rebuild=rebuilt,
                    compiler_tests=4, exports=outcomes, independent=replay, wrong_implementations=rejected)

    fixed = stage("native-results",first,REBUILD)
    append = stage("append-result",posts,APPEND)
    latest = stage("next-results",combined,(extra.SOURCE,extra.IMAGE,extra.PROGRAM))
    review = REVIEW.read_text()
    require(digest(REVIEW)==REVIEW_SHA and reviewed(review,fixed,append)
            and not reviewed(review.replace("`vm.alloc_val`","`vm.alloc_map`"),fixed,append)
            and not reviewed(review.replace(APPEND[1],REBUILD[1]),fixed,append),
            "missing or stale independent contract review")
    text = NEXT_REVIEW.read_text()
    require(digest(NEXT_REVIEW) == NEXT_REVIEW_SHA and reviewed_next(text,append,latest)
            and not reviewed_next(text.replace("`check.term_targets`","`bin.read_u32_be_u`"),append,latest)
            and not reviewed_next(text.replace(extra.IMAGE,APPEND[1]),append,latest),
            "missing or stale review of additional contracts")
    require(list(map(digest,paths)) == pins, "changed native proof inputs")
    return dict(interpreter=interpreter, fixed_point=fixed, append_proposal=append, next_results=latest,
                inputs={p.name:h for p,h in zip(paths,pins)}, released=False)
