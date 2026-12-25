"""Cases of tests/zero.py that need more than a command line: requests for `serve`, apps to build and token studies. A test harness, not part of the product."""
import copy, hashlib, json, random, re, subprocess

FILLED = {"expect_holes": [{"target": "math.factorial_sketch", "hole_id": 0}], "operations": [{"op": "fill_hole", "target": "math.factorial_sketch", "hole_id": 0, "insts": [[99, "mul", "$0", "%2"]], "result": "%99"}]}


def first(core):
    """every method once, with what it needs, without it and with a wrong value"""
    return [
        ["schema", {}],
        ["nosuch", {}],
        ["load", {}],
        ["load", {"path": "examples/holes.bf"}],
        ["load", {"path": "nosuch.bf"}],
        ["load", {"path": "examples/core.bf", "workspace": "c"}],
        ["source", {"workspace": "c"}],
        ["inspect", {"workspace": "c"}],
        ["holes", {}],
        ["graph", {"workspace": "c"}],
        ["query", {"workspace": "c", "target": "math.clamp"}],
        ["query", {"workspace": "c"}],
        ["query", {"workspace": "c", "target": "zz"}],
        ["fork", {"from": "c", "to": "d"}],
        ["fork", {"from": "c"}],
        ["fork", {"from": "q", "to": "d"}],
        ["run", {"workspace": "d"}],
        ["run", {"workspace": "d", "trace": True}],
        ["run", {}],
        ["run", {"allow_partial": True}],
        ["verify", {"workspace": "d"}],
        ["eval_candidates", {"candidates": [FILLED, {"operations": []}, 5, {"operations": [{"op": "remove_alias", "alias": "nosuch"}]}]}],
        ["eval_candidates", {}],
        ["eval_candidates", {"candidates": [FILLED], "require_proven": True}],
        ["patch", {"transaction": FILLED}],
        ["patch", {"transaction": FILLED}],
        ["patch", {}],
        ["run", {}],
        ["verify", {}],
        ["call_export", {"workspace": "c", "export": "math.clamp", "args": [5, 1, 3]}],
        ["call_export", {"workspace": "c"}],
        ["call_export", {"workspace": "c", "export": "zz", "args": []}],
        ["assemble", {"workspace": "e", "module": core}],
        ["assemble", {"workspace": "e", "module": {"a": 1}}],
        ["assemble", {}],
        ["run", {"workspace": "e"}],
        ["save", {"workspace": "e", "path": "{o}/saved.bf"}],
        ["save", {"workspace": "e"}],
        ["save", {"workspace": "zz", "path": "x"}],
        ["evolve_report", {"workspace": "c"}],
        ["evolve_report", {"workspace": "c", "submitter_id": "x", "assessment": {"fit_for_task": "minor-friction"}}],
        ["evolve_report", {"workspace": "zz"}],
    ]


def second(full):
    """candidates that weaken a promise or a test, scalar arguments and wrong shapes of a patch"""
    core = {d['bind']: d for d in full['declarations']}
    def d(name,**k): x=copy.deepcopy(core[name]); x.update(k); return x
    def up(*ds,**k): return {"operations":[{"op":"upsert","declaration":x} for x in ds],**k}
    def drop(name,*ks): return {k:v for k,v in core[name].items() if k not in ks}
    q=[["load",{"path":"examples/core.bf"}]]
    ab=core['math.abs']; cl=core['math.clamp']
    always={"b":[{"i":[],"p":[],"t":["ret",True]}]}
    fast=d('math.sum_to',body={"b":[{"i":[[0,"add","$0",1],[1,"mul","$0","%0"],[2,"div","%1",2]],"p":[],"t":["ret","%2"]}]})
    wrong=d('math.sum_to',body={"b":[{"i":[],"p":[],"t":["ret",5050]}]})
    t=d('test.loop_sum',body={"b":[{"i":[],"p":[],"t":["ret",None]}]})
    extra={"k":"fn","bind":"extra.one","in":["i64"],"out":"i64","eff":[],"body":{"b":[{"i":[[0,"add","$0",1]],"p":[],"t":["ret","%0"]}]}}
    extra2={"k":"fn","bind":"extra.two","in":["i64"],"out":"i64","eff":[],"body":{"b":[{"i":[],"p":[],"t":["ret","$0"]}]}}
    newtest={"k":"test","bind":"test.new","in":[],"out":"unit","eff":[],"body":{"b":[{"i":[],"p":[],"t":["ret",None]}]}}
    badtype=d('math.abs',body={"b":[{"i":[],"p":[],"t":["ret",True]}]})
    cands=[up(fast),up(wrong),up(drop('math.abs','post')),up(d('math.abs',post=always)),up(d('math.abs',pre=always)),up(t),up(newtest),up(extra),up(extra2),up(extra,extra2),
      {"operations":[]},{"operations":[{"op":"remove_alias","alias":"math.abs"}]},{"operations":[{"op":"set_alias","alias":"math.abs","target":"math.factorial"}]},{"operations":[{"op":"set_alias","alias":"other","target":"math.abs"}]},
      {"operations":[{"op":"remove_alias","alias":"test.loop_sum"}]},{"operations":[{"op":"set_alias","alias":"math.abs","target":"test.loop_sum"}]},up(badtype),up(d('math.abs',body={"b":[{"i":[[0,"hole",0,"i64"]],"p":[],"t":["ret","%0"]}]})),
      {"base_program_id":"0"*64,"operations":[]},{"expected_program_id":"0"*64,"operations":[]},{"expected_aliases":{"zz":"0"},"operations":[]},{"operations":[],"gc":5},{"operations":[],"gc":False}]
    for o in ({},{"verify":False},{"require_proven":True},{"require_proven":True,"verify":False},{"allow_partial":True},{"verify":"x"}): q.append(["eval_candidates",{"candidates":cands,**o}])
    q+= [["eval_candidates",{"candidates":[]}],["eval_candidates",{"candidates":5}]]
    notests={"ir_version":2,"name":"n","declarations":[core['math.abs']]}
    q+=[["assemble",{"workspace":"n","module":notests}],["eval_candidates",{"workspace":"n","candidates":[{"operations":[]},up(extra)]}]]
    for a,args in (("math.clamp",[{"i64":5},{"i64":1},{"i64":3}]),("math.clamp",[{"i64":5}]),("math.clamp",[5,1,3]),("math.clamp",[{"i64":True},{"i64":1},{"i64":3}]),("math.factorial",[{"i64":10}]),("math.factorial",[{"i64":-3}]),("math.factorial",[{"i64":30}]),("math.sum_to",[{"i64":2000000}]),("math.sum_to",[{"i64":99999}]),("test.arithmetic",[]),("nosuch",[]),("math.abs",[{"i64":-9223372036854775808}]),("math.abs",[{"i64":9223372036854775808}]),("math.abs",[{"i64":1.5}])):
        q.append(["call_export",{"alias":a,"args":args}])
    q.append(["call_export",{"alias":"math.abs","args":7}]); q.append(["call_export",{"alias":"math.abs"}])
    ret=lambda *i,r: {"b":[{"i":list(i),"p":[],"t":["ret",r]}]}
    types={"ir_version":2,"name":"ty","declarations":[
     {"k":"fn","bind":"s","in":["str","bytes","bool"],"out":"str","eff":[],"body":ret(r="$0")},{"k":"fn","bind":"b","in":["bytes"],"out":"bytes","eff":[],"body":ret(r="$0")},{"k":"fn","bind":"o","in":["bool"],"out":"bool","eff":[],"body":ret(r="$0")},
     {"k":"fn","bind":"l","in":[{"list":{"tuple":["i64","bool"]}}],"out":"i64","eff":[],"body":ret(r=1)},{"k":"fn","bind":"m","in":[{"map":["str",{"sum":["unit","bytes"]}]}],"out":"i64","eff":[],"body":ret(r=1)},{"k":"fn","bind":"u","in":["unit"],"out":"unit","eff":[],"body":ret(r="$0")},
     {"k":"fn","bind":"t","in":["i64","str"],"out":{"tuple":["i64","str"]},"eff":[],"body":ret([0,"tup","$0","$1"],r="%0")},{"k":"fn","bind":"e","in":["str"],"out":"unit","eff":["io.out"],"body":ret([0,"emit","$0"],r=None)}]}
    q.append(["assemble",{"workspace":"t","module":types}])
    S,B,O,I=lambda v:{"str":v},lambda v:{"bytes":v},lambda v:{"bool":v},lambda v:{"i64":v}
    for a,args in (("s",[S("hé\"\n"),B("00ff"),O(True)]),("s",[S("x"),B("0"),O(True)]),("s",[S("x"),B("zz"),O(True)]),("s",[S("x"),B(""),O(1)]),("s",[I(1),B(""),O(True)]),("b",[B("00FF")]),("b",[B("")]),("b",[S("00")]),("o",[O(False)]),("o",[None]),("l",[I(1)]),("m",[I(1)]),("u",[None]),("u",[{"unit":None}]),("t",[I(-1),S("")]),("e",[S("x")])):
        q.append(["call_export",{"workspace":"t","alias":a,"args":args}])
    H="math.factorial_sketch"; q.append(["load",{"path":"examples/holes.bf"}])
    fill=lambda **k: {"op":"fill_hole","target":H,"hole_id":0,"insts":[],"result":1,**k}
    shapes=[{"operations":[fill(hole_id=-1)]},{"operations":[fill(hole_id=4294967296)]},{"operations":[fill(hole_id="0")]},{"operations":[fill(insts=5)]},{"operations":[fill(target=None)]},{"operations":[5]},{"operations":[{}]},{"operations":[{"op":5}]},{"operations":[{"op":"set_alias","alias":"x"}]},{"operations":[{"op":"set_alias","target":"x"}]},
     {"operations":[{"op":"set_alias","alias":5,"target":H}]},{"operations":[{"op":"upsert"}]},{"operations":[{"op":"upsert","declaration":5}]},{"operations":[{"op":"upsert_batch","declarations":{}}]},{"operations":[{"op":"upsert","declaration":extra,"preserve_old_callers":1}]},{"operations":[{"op":"patch_block","target":H,"block":0}]},{"operations":[{"op":"patch_block","target":H,"block":0,"replacement":{},"region":4}]},
     {"operations":[],"expect_holes":[5]},{"operations":[],"expect_holes":[{"target":H}]},{"operations":[],"expect_holes":[{"hole_id":0}]},{"operations":[],"expect_holes":None},{"operations":[],"expect_aliases":None},{"operations":[],"expect_aliases":{"a":5}},{"operations":[],"expect_aliases":{"a":None}},{"operations":[],"base_program_id":5},{"operations":[],"base_program_id":None},{"operations":None},
     {"expect_holes":[{"target":"nosuch","hole_id":0}],"operations":[{"op":"zz"}]},{"operations":[fill(result=True)]},{"operations":[fill(result="%77")]},{"operations":[fill(result={"a":1})]},{"operations":[fill(insts=[[99,"nosuch",1]])]},{"operations":[fill(insts=[5])]}]
    blk=lambda **k: {"operations":[{"op":"patch_block","target":H,"block":0,"replacement":{"p":[],"i":[],"t":["ret",1]},**k}]}
    shapes+=[blk(),blk(replacement={"p":[],"i":[],"t":["ret",True]}),blk(replacement={"p":[],"i":[[0,"call","@nosuch"]],"t":["ret",1]}),blk(replacement={"p":[],"i":[[0,"zz"]],"t":["ret",1]}),blk(replacement={"p":[],"i":[]}),blk(replacement={"p":["i64"],"i":[],"t":["ret","^0"]}),blk(target="nosuch"),
     {"operations":[{"op":"upsert","declaration":{**extra,"body":{"b":[{"i":[[0,"call","@nosuch","$0"]],"p":[],"t":["ret","%0"]}]}}}]},{"operations":[{"op":"upsert","declaration":{**extra,"out":"zz"}}]},{"operations":[{"op":"upsert","declaration":{**extra,"eff":["net"]}}]},{"operations":[{"op":"upsert","declaration":{**extra,"body":{"b":[{"i":[[0,"call","@math.factorial_sketch",True]],"p":[],"t":["ret","%0"]}]}}}]},
     {"operations":[fill(insts=[[99,"call","@nosuch",1]],result="%99")]},{"operations":[fill(insts=[[99,"call","@math.factorial_sketch",1]],result="%99")]},{"operations":[{"op":"remove_alias","alias":H}]},{"operations":[{"op":"set_alias","alias":"","target":H}]}]
    for x in shapes: q.append(["patch",{"transaction":x}])
    q.append(["eval_candidates",{"candidates":shapes}]); q.append(["source",{}]); q.append(["evolve_report",{"assessment":{"fit_for_task":"optimal","friction_node_id":"nosuch"}}]); q.append(["evolve_report",{"assessment":5}]); q.append(["query",{"target":5}]); q.append(["holes",{"workspace":5}])
    return q


def requests(rust, cwd):
    core = json.loads(subprocess.run([rust, "inspect", "examples/core.bf", "--source"], cwd=cwd, capture_output=True).stdout)
    lines = lambda q: "".join(json.dumps({"id": i, "method": m, "params": p}) + "\n" for i, (m, p) in enumerate(q)) + 'nonsense\n[1]\n{"id":9}\n'
    return {"methods": lines(first(core)), "patches": lines(second(core))}


# A module with stored proofs: `f` and `g` are proven, `h` is only tested, because the prover does not know that no square is 2.
PROOFS = {"good": "!bf2 m\nfn f(B)->I:(/ 1 (if $0 2 1))\nfn g(B)->I ! (>= $ret 0):(+ (@f $0) 1)\ntest t:(assert (== (@g true) 1))\n"}
PROOFS["mixed"] = PROOFS["good"] + "fn h(I)->I ! (>= $ret 0):(if (== (w* $0 $0) 2) -1 0)\n"
# Both functions break a contract. `claimed` writes into the file that they are proven, which no command may believe.
PROOFS["false claims"] = "!bf2 m\nfn f(B)->I ? $0 ! (> $ret 5):(if $0 1 0)\nfn g(B)->I:(@f $0)\ntest t:(assert (== (@f true) 1))\ntest u:(assert (== (@g false) 0))\n"
_ONE = {"k": "fn", "bind": "one", "in": ["i64"], "out": "i64", "eff": [], "body": {"b": [{"i": [], "p": [], "t": ["ret", 1]}]}}
CHANGES = {"none": {"operations": []}, "more": {"operations": [{"op": "upsert", "declaration": _ONE}]},
           "less": {"operations": [{"op": "upsert", "declaration": {**_ONE, "bind": "f", "in": ["bool"]}}]}}


# Genes whose file says something about its function that no check found: the word of the file must not count, for or against it.
GENE_CLAIMS = {
    "false-proof": ("!bf2 m\nfn std.f(B)->I ! (> $ret 5):(if $0 1 0)\n", b'{"status":"proven","tier":1,"solver":"native-dbm-zone"}'),
    "false-refutation": ("!bf2 m\nfn std.f(B)->I ! (>= $ret 0):(if $0 1 0)\n",
                         b'{"status":"refuted","failure_code":"E_X","counterexample":[true],"diagnostic":{"severity":"error","code":"E_X","message":"x"}}'),
    "only-tested": ("!bf2 m\nfn std.f(B)->I ! (>= $ret 0):(if $0 1 0)\n", b'{"status":"bounded_pass","cases_tested":7,"unroll_depth":1,"solver":"x"}'),
}


def claimed(file, ids, proof=GENE_CLAIMS["false-proof"][1], total=0):
    """the module `file`, which holds no proofs, with a made-up one for each function, the flag of a total module if asked, and the right length and checksum"""
    assert len(proof) < 128
    body = file[48:] + bytes([len(ids)]) + b"".join(bytes.fromhex(i) + bytes([len(proof)]) + proof for i in sorted(ids))
    return file[:8] + bytes([file[8] | 2 | total]) + file[9:12] + len(body).to_bytes(4, "little") + hashlib.sha256(body).digest() + body


def stored(path):
    """requests for `serve` about a module with stored proofs: loaded, copied, changed, and checked in between"""
    ask = lambda w: [[m, {"workspace": w, "target": "f"}] for m in ("graph", "query", "inspect", "source")]
    change = lambda w, c: ["patch", {"workspace": w, "transaction": CHANGES[c]}]
    trust = [[m, {**p, "trust_verified_contracts": True}] for m, p in (("run", {}), ("trace", {"target": "t"}), ("trace", {"target": "u"}), ("eval", {"target": "f", "args": [True]}))]
    q = [["load", {"path": path}], *trust, *ask("main"), ["fork", {"to": "b"}], change("b", "more"), *ask("b"), change("b", "less"), *ask("b"),
         ["verify", {}], *ask("main"), *ask("b"), ["fork", {"to": "c"}], *ask("c"), change("c", "more"), *ask("c"), change("c", "less"), *ask("c"),
         ["save", {"workspace": "c", "path": "c.bf"}], ["save", {"path": "main.bf"}], *ask("main"), ["run", {}], ["evolve_report", {}], *ask("main"), *trust, ["load", {"path": path}], *ask("main")]
    return "".join(json.dumps({"id": i, "method": m, "params": p}) + "\n" for i, (m, p) in enumerate(q))


DEP = """!bf2p dep_math
!rec Pair(a:I b:I)
!fn pair_sum(Pair)->I
  ret sadd $0.a $0.b
!fn app_title()->S
  ret "Two modules"
!fn app_default_resolution()->(* I I)
  ret tup2 3840 2160
!fn app_ui_css()->S
  ret "body{margin:0}"
!fn app_vertex_shader()->S
  ret "void main(){}"
!fn app_fragment_shader()->S
  ret "void main(){}"
!fn app_key_scene_count()->I
  ret 1
!fn app_key_scene_preset(I)->(* S S I I I I I B I I)
  ret (tup "S0" "C0" 0 0 0 0 0 false 70 0)
!test dep_math_ok
  req == (@pair_sum (mk Pair 12 30)) 42
"""
APP = """!bf2p root_app
!use "dep_math.bf" (@pair_sum @app_title @app_default_resolution @app_ui_css @app_vertex_shader @app_fragment_shader @app_key_scene_count @app_key_scene_preset)
!fn app_eval(I I)->I
  %p = (mk Pair $0 $1)
  ret @pair_sum %p
!test root_app_ok
  req == (@app_eval 19 23) 42
"""
# what is done to the two files before each build in the same folder: nothing twice, so that the second takes everything from the cache, then a change in each file, a failed test and a type error
APPS = [("new", {}), ("again", {}), ("app changed", {"root_app": ("19 23", "20 22")}), ("part changed", {"dep_math": ("12 30", "11 31")}), ("back", {"dep_math": ("11 31", "12 30")}),
        ("failed test", {"dep_math": ("12 30", "12 31")}), ("wrong type", {"dep_math": ("sadd $0.a $0.b", "true")}), ("mended", {"dep_math": ("  ret true\n!fn app_title", "  ret sadd $0.a $0.b\n!fn app_title"), "root_app": ("nosuch", "nosuch")})]


sha = lambda text: hashlib.sha256(text.encode()).hexdigest()


def fixture():
    plan = {"version": 1, "model": "local-model-1", "tokenizer": "test-v1", "meter": "provider_usage", "context": "retained", "budget_tokens": 300, "controls_sha256": "a" * 64,
            "arms": [{"id": "current", "revision": "1"}, {"id": "candidate", "revision": "2"}], "tasks": ["build", "edit"], "seeds": [11, 22]}
    rows = [{"plan_sha256": "", "arm": arm, "task": task, "seed": seed, "evidence_sha256": sha(f"{arm}-{task}-{seed}"), "outcome": "passed",
             "turns": [{"phase": "generation" if task == "build" else "modification", "input_tokens": 100, "output_tokens": 50 if arm == "candidate" else 100, "cached_input_tokens": 80, "reasoning_tokens": 20, "guide_tokens": 12}]}
            for seed in (11, 22) for task in ("build", "edit") for arm in ("current", "candidate")]
    return plan, rows


def put(at, value):
    """a change of the value found on the path `at`; Ellipsis removes it"""
    def change(plan, rows):
        *way, last = at
        x = {"plan": plan, "rows": rows}
        for k in way:
            x = x[k]
        if value is ...:
            del x[last]
        else:
            x[last] = value
    return change


def proofs(plan, rows):
    plan["version"] = 2
    for r in rows:
        r["outcome"] = "verified"
        r["turns"].append({"phase": "proof", "input_tokens": 5, "output_tokens": 5})


TURN = ("rows", 1, "turns", 0)
COMPARE = {"as it is": [], "repair": [lambda p, r: r[1]["turns"].append({"phase": "repair", "input_tokens": 25, "output_tokens": 5})], "timeout": [put(("rows", 1, "outcome"), "timeout")],
           "over budget": [put((*TURN, "input_tokens"), 280)], "one row less": [put(("rows", 7), ...)], "wrong seed": [put(("rows", 0, "seed"), 33)], "no turns": [put(("rows", 1, "turns"), [])],
           "guide too long": [put((*TURN, "guide_tokens"), 101)], "negative": [put((*TURN, "output_tokens"), -1)], "huge": [put((*TURN, "input_tokens"), 5000000000)], "huge budget": [put(("plan", "budget_tokens"), 5000000000)], "outcome": [put(("rows", 1, "outcome"), "skipped")], "proofs": [proofs],
           "proof unavailable": [proofs, put(("rows", 5, "outcome"), "unavailable")], "visible text": [put(("plan", "meter"), "visible_text")], "no model": [put(("plan", "model"), ...)], "extra field": [put(("plan", "extra"), 1)],
           "same evidence": [put(("rows", 0, "evidence_sha256"), sha("candidate-build-11"))], "one seed": [put(("plan", "seeds"), [11])], "population": [put(("plan", "population_sha256"), "c" * 64)]}
# the changes of the runs with model a, those with model b, and those of the design
ASSESS = {"universal": ([], [], {}), "one model": ([], [put((*TURN, "output_tokens"), 110)], {}), "failed": ([put(("rows", 0, "outcome"), "failed")], [], {}), "timeout": ([put(("rows", 1, "outcome"), "timeout")], [], {}),
          "proofs": ([proofs], [proofs], {}), "other meter": ([], [put(("plan", "tokenizer"), "other")], {}), "other budget": ([], [put(("plan", "budget_tokens"), 500)], {}), "one row less": ([], [put(("rows", 7), ...)], {}),
          "pilot": ([], [], {"held_out": False}), "no prediction": ([], [], {"prediction": ...}), "nobody": ([], [], {"roster": []}), "absent": ([], [], {"roster": [{"current": {"model": "z", "tokenizer": "t", "plan_sha256": "0" * 64}}]}),
          "unknown arm": ([], [], {"with": "nosuch"}), "not a list": ([], [], {"roster": 5})}


def trials(folder, model, changes):
    plan, rows = copy.deepcopy(fixture())
    plan["model"] = model
    for i, r in enumerate(rows):
        r["evidence_sha256"] = sha(f"{model}-{i}")
    for change in changes:
        change(plan, rows)
    text = json.dumps(plan)
    for r in rows:
        r["plan_sha256"] = sha(text)
    at = folder / model / plan["tokenizer"]
    at.mkdir(parents=True)
    (at / "plan.json").write_text(text), (at / "results.json").write_text(json.dumps(rows))
    return {"model": model, "tokenizer": plan["tokenizer"], "plan_sha256": sha(text)}


def studies(folder):
    """name and command line of each study, written to `folder`"""
    for name, changes in COMPARE.items():
        at = folder / "compare" / name.replace(" ", "-")
        trials(at, "m", changes)
        where = next((at / "m").iterdir())
        yield "compare " + name, ["evolve", "compare", str(where / "plan.json"), str(where / "results.json")]
    for name, (a, b, design) in ASSESS.items():
        at = folder / "assess" / name.replace(" ", "-")
        value = {"version": 1, "feature": "example", "rationale": "repeated tokens", "prediction": "fewer tokens", "acceptance_test": "same tasks pass", "without": "current", "with": "candidate", "held_out": True,
                 "roster": [{"current": trials(at, m, c)} for m, c in (("a", a), ("b", b))], **design}
        (at / "study.json").write_text(json.dumps({k: v for k, v in value.items() if v is not ...}))
        yield "assess " + name, ["evolve", "assess", str(at / "study.json"), str(at)]


# Modules in which block 1 uses a register of block 2, in base 85, from the sources in tests/compiler.rs. The compiler refuses to write them.
# With `eq` the register is a boolean where an i64 is needed, so each check has to refuse; with `wadd` it is an i64.
REORDERED = {
    "body eq": "LP1GJK}i4t00000fdBviyCfN2KhiF23v%o)z42(bp11}6u3R5mn<74tL=P0P0ssI21#fa>WpV)m0Rd(J0q?*}JLj`POyuf>jb=n?i^y0VF9o*N0CLT54nnkt&ME)^000310000000034000010ssI20RR>U0RsU52LJ#70RbQc00RI40RR920Pny|JLj`POyuf>jb=n?i^y0VF9o*N0CLT54nnkt&H",
    "pre eq": "LP1GJK}i4t00000hyVZp43nXO?PMONt2<)5+BK>erm|qHK9X{ANzf@rC0>|E0ssI21#fa>WpV)m0Rd(J0V#dEbRslv_}!<&@;O!hZe$^l%;?~_1{7}qk<sk1+%W(E00031000000RsR4009C300031BnJTl1po&C00032AOrvd00992009920000400031DSf+iA~bIJ-KWFyIaU5{WFe5u=-{{p6mI~L(d@9?",
    "post eq": "LP1GJK}i4t00000hX4Qo;_z-<7FfC_$kbLRc1)RDcVsHySOtob6EpBNUbods0ssI21#fa>WpV)m0Rd(J0seV?nYHn+60*5?|0?QQ`)hFL5wt3bA1!(oGq4jL$1nf@0003100000009F4000330000103`(n0RRU800032AOrvd009920RaF2000C400990d3~9+@vjoHxp@C7>RS72aOV-UDvBR1dKNRV6CTF",
    "dec eq": "LP1GJK}i4t00000hyVZp$#*Jv)3?wN6!w-I3hDgN=6RnLHk<~Fagf42<og0i0ssI21#fa>WpV)m0Rd(J0i#eic|X$tWFWXGi?g>bqQwBgH0i9q!30#DZ}xn7oiP9a00031000010{{R30RjL30096N2LS^C00#g70099Y1ONj70RaF2009920000400031qfj?_KhpqYAh;-tv$rmy#Q?!H>8!rN1XP`G_I!Dr",
    "body wadd": "LP1GJK}i4t00000fdBvi>o|`{KCIeR6mNhK;PkFp_JNej|2*I|r_wEqv*NV!0ssI21#fa>WpV)m0Rd(J0qZv~zkEsi0CJ)hdzulK`YweGE^B&S5owMn;9@Rl8!7+*000310000000034000010ssI20RR>U0RsU52LJ#70Ra{S00RI40RR920P8m}zkEsi0CJ)hdzulK`YweGE^B&S5owMn;9@Rl8v",
    "pre wadd": "LP1GJK}i4t00000hyVZpgx;w?1wX@DV?i-eVMQHUWfZBDz;DSqQS<|mOr$l10ssI21#fa>WpV)m0Rd(J0Yk~U$O-$x(Da1s%yTREI8On#aub0~Knjx`q^N_&8ZiI>00031000000RsR4009C300031BnJTl1po&C0003276bqT00992009920000400031L&>_x3H!p(^n~lob1U~aPXV@a6M;=Y3X>hAsDs8D",
    "post wadd": "LP1GJK}i4t00000hX4QoXE9(A4ksvvi-yK_{|%Vp-e9bDY%N?R6gUpOb@27E0ssI21#fa>WpV)m0Rd(J0pgC&W@*@BeH#x-NKpV?9rg+eJ^6BaJRFas+g{j<3@`uy0003100000009F4000330000103`(n0RRU80003276bqT009920RaF2000C40098vj?ZRk*kXMf4@yW;09_sS3JN{>a(X-*kE7dO*ozD",
    "dec wadd": "LP1GJK}i4t00000hyVZpO1LBG7go(%5Nf7b<0+v?yh`J;@O=orB}8>@*i#%L0ssI21#fa>WpV)m0Rd(J0k^uap=0X!b8Ej4ALa7uSQKdsgq(~H5s6vS!-HTOl`#MS00031000010{{R30RjL30096N2LS^C00#g70099O1ONj70RaF2009920000400031x4N*QW9s;GYrha5<?`xS6ln{DoQw_;iCNOagJ2t#",
    "one input": "LP1GJK}i4t000006#)PMUe!82#?d&S9h5d&<dwxm#4>Km>HTf;Cs$PvxtttM0ssI21#fa>WpV)m0s&?LX8;08pmfM|9iORc>}}gi7&>$3`>JxhO+Ve$E_pK^y$Mt~000000RR91000000R#X50RSKb00ZgBqNd**0tWyC00IC2000070RR9100RdA0099Y1ONj70RaF2;AF&F13P|C(~oSsIaqi04&;OXkbq%_q<WkLd2mDaJ^%m!00961000000099200IDD07;;9$aEc_scP(P+e;WabLac2a=cAH-PJC6GakJOQ~?A40Tu@U0|5XB0RRF3NuYGdbRD0mYV2*>OBgzH=liO1yiGsd)h>B69=!=v0pMiBS_3<NPt%WVyE#~Q_73EO|B!%ThopL(1bJ{n_5",
}


# Small modules that no encoder writes, in base 85, and the function that a source can import from each. Their checksums are right.
# The first is as it should be. In the others a decoder that believes the file takes one program for another.
FORGED = {
    "good": ("LP1GJK}i4t00000asU7TDWnz-ttSQH1HA>z&s`XHq+#XCDNu(^S=?V?n*Tt~0ssI20c`;S0Rd(J0cwW@OQkCze`gr<BWve(XCB(9pKEsIC0xwmQ2S%V-yZ+~0003100000000320006276bqTDFGG)00YDT00#g70RU=;1xuwXA%ABW^doEMcV`~jsGn<g<t1Fq;ZXZy#NP", "f"),
    "registers in another order": ("LP1GJK}i4t00000asU7TDXccbYgjltzf53R!UKcahLp<eV0=%v`ZQ&~f}K(j0ssI20c`;S0Rd(J0cwW@OQkCze`gr<BWve(XCB(9pKEsIC0xwmQ2S%V-yZ+~0003100000000320006376bqTDF7A(00YDT00#j80RU=;1xuwXA%ABW^doEMcV`~jsGn<g<t1Fq;ZXZy#NP", "f"),
    "a function outside its group": ("LP1GJK}i4t00000HUa<uPcG~ah^(1{`HU)`bw1YRn4*hWCt2EiYm?6|;2wKD0ssI20c`>S0s{eI0b&7X00Rg7ZPf~QO%b9X0mG|+G#fII3Hqk)%+4n@xKim#&uMW00000100963dTWilXv}mu2IYxXBs$rU-WMZIN~2qEddx<dCEsQK2mEc-3U^Hrq96gotAI2cGLQ-SrtZwnCpEZI=}OOO000011ONa40t5g700IC2000340Rsa7000340Rsd90RRC20|o#92LJ$iYmK{T%yc;h<%w1#I@yrk7b8weqg!u!%to0d-(~)B000000RRC20(xtWyJ*aGIR@p4RwO#vklq&~PD-O&Z+gr|nI+$4{s;VR)e3h_5uzXg!>fQa8#0gy`ljy8&L=gvQt3+1X#fBK0R#X500IO60RRF3000010|5g8000010|5g90RaF300Ra900#g7kba<uhc~(#hPa4FIlI;t&Zeki$YJTpOxHlEX$Pr_asU7T0096200Mezjk{>fbU6m)iB=>!*^u5BBTh=ATW@;IMwunwW&Q{JZPf~QO%b9X0mG|+G#fII3Hqk)%+4n@xKim#&uIVv009I50006600963000000RsU8!~g&Q009F50{{U5009641^@sD00093dTWilXv}mu2IYxXBs$rU-WMZIN~2qEddx<dCEsQK0SEkT)e3h_5uzXg!>fQa8#0gy`ljy8&L=gvQt3+1X#$XbpooVzx*LYLh(|fQ))vmDsAI@s>B&sjK&fd5sfq", "g"),
    "an id of another body": ("LP1GJK}i4t00000asU7TyR-*T7djIt7OthhQVD<CGpe~IK-aOP3l}k_#IboL0ssI20c`;S0Rd(J0cwW@OQkCze`gr<BWve(XCB(9pKEsIC0xwmQ2S%V-yZ+~0003100000000320006276bqTDghP*00YDT00#g70RU=;1xuwXA%ABW^doEMcV`~jsGn<g<t1Fq;ZXZy#NP", "f"),
}


def wide():
    """sources with deep, wide and many types; a walk that counts its steps must not run out and call what it has the whole"""
    nested = lambda n: "(* " * n + "B" + ")" * n
    s = {}
    for n in (24,31,32,33,400):
        s[f'tuple in tuple {n}']=f'fn f({nested(n)})->I:1'
        s[f'list in list {n}']=f"fn f({'['*n}B{']'*n})->I:1"
        s[f'sum in sum {n}']=f"fn f({'(+ U '*n}B{')'*n})->I:1"
        s[f'map in map {n}']=f"fn f({'{I '*n}B{'}'*n})->I:1"
        s[f'alias of tuples {n}']=f'type T = {nested(n)}\nfn f(T)->I:1'
        s[f'generic at depth {n}']=f'fn g[T](T)->I:1\nfn f({nested(n)})->I:(@g $0)'
        s[f'cons at depth {n}']='fn f(I)->I:(list_len (list_push (list_new '+nested(n)+') '+'(tup '*n+'true'+')'*n+'))'
        s[f'parens {n}']='fn f(I)->I:'+'(+ 1 '*n+'$0'+')'*n
    for n in (60,61,64,65,130,501):
        I=' I'*n; one=' 1'*n
        s[f'tuple of {n}']=f'fn f((*{I}))->I:(.{n-1} $0)'
        s[f'sum of {n}']=f'fn f((+{I}))->I:1'
        s[f'{n} parameters']=f'fn f({I})->I:(+ $0 1)'
        s[f'tup of {n}']=f'fn f(I)->I:(.{n-1} (tup{one}))'
        s[f'list of {n}']=f'fn f(I)->I:(list_len (list I{one}))'
        s[f'type with {n} variants']='type E = '+' | '.join(f'V{i}(I)' for i in range(n))+f'\nfn f(I)->E:(V{n-1} $0)'
        s[f'generic tuple of {n}']=f'fn g[T](T)->I:1\nfn f((*{I}))->I:(@g $0)\nfn h((*{I[:-2]} B))->I:(@g $0)'
        s[f'call with {n}']=f'fn g({I})->I:$0\nfn f(I)->I:(@g{one})'
        s[f'alias tuple of {n}']=f'type T = (*{I})\nfn f([T])->I:(list_len $0)'
        s[f'map to tuple of {n}']=f'fn f({{I (*{I})}})->I:(map_len $0)'
    for n in (4990,6000,12000): s[f'list of {n}']='fn f(I)->I:(list_len (list I'+' 1'*n+'))'
    s['6000 functions']='\n'.join(f'fn f{i}(I)->I:(+ $0 {i})' for i in range(6000))
    s['alias of itself']='type A = A\nfn f(A)->I:1'
    s['alias pair of itself']='type A = (* A A)\nfn f(A)->I:1'
    s['two aliases of each other']='type A = B2\ntype B2 = A\nfn f(A)->I:1'
    s['generic with a cyclic alias']='type A = [A]\nfn g[T](T)->I:1\nfn f(A)->I:(@g $0)'
    for n in (16,17,23,24,25,26):
        s[f'generics {n} deep']='\n'.join(f'fn g{i}[T](T)->I:(@g{i+1} $0)' for i in range(n))+f'\nfn g{n}[T](T)->I:1\nfn f(I)->I:(@g0 $0)'
    s['generic that never ends in lists']='fn g[T](T)->I:(@g (list T $0))\nfn f(I)->I:(@g $0)'
    s['three wide tuples in each other']='fn f((*'+' I'*200+' (*'+' B'*200+' (*'+' S'*200+' [I])))) ->I:1'
    s['wide tuple of wide tuples']='fn f((*'+(' (*'+' I'*30+')')*30+'))->I:1'
    for n in (254,255,256,257): s[f'tuple of {n}']=f'fn f((*{" I"*n}))->I:1'; s[f'sum of {n}']=f'fn f((+{" I"*n}))->I:1'
    s['bare word']='fn f(zzz)->I:1'
    s['names outside ASCII']='fn größe(I)->I:(+ $0 1)\nfn 計算(S)->I ! (< $ret 3):(str_len $0)\ntest tür:(assert (== "é€😀" "x"))'
    return s


# Refused because of a type. In most of them the type of a result is not known, since an operand has the wrong one.
UNFINISHED = {
    "list_get on a number": "fn f(I)->I:(match (list_get $0 $0) ((_) 0) ((a) a))",
    "map_get on a number": "fn f(I)->I:(match (map_get $0 1) ((_) 0) ((a) (+ a 1)))",
    "bytes_slice on a number": "fn f(I)->I:(match (bytes_slice $0 0 1) ((_) 0) ((a) (bytes_len a)))",
    "an element used twice": "fn f(I)->I:(match (list_get $0 $0) ((_) 0) ((a) (list_len (list_push (list_push (list I) a) 3))))",
    "a match in a match": "fn f(I)->I:(match (list_get $0 1) ((_) 0) ((a) (match a ((_) 1) ((b) b))))",
    "two functions": "fn g(I)->I:(+ $0 1)\nfn f(I)->I:(match (list_get $0 $0) ((_) 0) ((a) a))\nfn h(S)->I:(match (map_get $0 1) ((_) 0) ((a) a))",
    "a program with the text type?": "fn f(I)->I:(match (list_get $0 $0) ((_) 0) ((a) (str_len \"type?\")))",
    "an unknown argument": "fn g([I])->I:(list_len $0)\nfn f(S)->I:(match (list_get $0 0) ((_) 0) ((a) (@g a)))",
    "a test": "fn g([I])->I:(list_len $0)\ntest t:(match (list_get \"a\" 0) ((_) unit) ((a) (assert (== a 1))))",
    "a precondition": "fn f(I)->I ? (match (list_get $0 0) ((_) true) ((a) a)):$0",
    "a sum": "fn f(I)->(+ U I):(match (list_get $0 0) ((_) (none (+ U I))) ((a) (some (+ U I) a)))",
    "a field of a number": "fn f(I)->I:(match (proj 0 $0) ((_) 0) ((a) a))",
    "a self call": "fn f([I] I)->I ~ $1:(if (<= $1 0) 0 (@f $1 (- $1 1)))",
    "a call": "fn g([I])->I:(list_len $0)\nfn f(I)->I:(@g $0)",
    "two lists of a condition": "fn f(I B)->I:(match (if $1 (list_get $0 1) (list_get $0 2)) ((_) 0) ((a) a))",
}

OPERATORS = [["<", "<=", ">", ">=", "==", "!="], ["+", "-", "*", "/", "%", "sadd", "ssub", "smul", "w+", "w-"], ["&", "|"], ["$0", "$1", "$2", "$3"], ["true", "false"]]


def mutants(sources, count):
    """variations of programs: one or two operators, parameters or numbers become others of their kind, so that a proof just holds or just fails"""
    rnd, seen = random.Random(1), {text for _, text in sources}
    while count:
        name, text = rnd.choice(sources)
        head, _, body = text.partition("\n")
        parts = re.split(r'("(?:[^"\\]|\\.)*"|[\s()\[\]{}:]+)', body)
        spots = [i for i, x in enumerate(parts) if x.isdigit() or any(x in kind for kind in OPERATORS) and (x != "*" or parts[i - 1].endswith("("))]
        for i in rnd.sample(spots, min(len(spots), rnd.choice([1, 1, 2]))):
            x = parts[i]
            parts[i] = str(rnd.choice([max(int(x) - 1, 0), min(int(x) + 1, 2**63 - 1), int(x) // 2, 0, 1, 2])) if x.isdigit() else rnd.choice(next(k for k in OPERATORS if x in k))
        if (changed := head + "\n" + "".join(parts)) not in seen:
            seen.add(changed)
            count -= 1
            yield name, changed
