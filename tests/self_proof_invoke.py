"""Guarded function invocation under the exact interface of the region evaluator.

The recursive evaluator is a universally quantified function shared by the
projected body and requirement. The guest separately checks mutual descent
and exercises the actual linked call cycle. No evaluator result is assumed
correct merely because the guest certified termination.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require
from self_proof_dispatch import MOCK, PRELUDE, TYPES, projection, replay, shape
from self_proof_guarded import IMAGE, PROGRAM
from self_proof_results import ident
from self_proof_widths import check_report

NAME, EVAL = "vm.invoke_fn", "vm.eval_region"
PINS = {NAME: "9fe7dc3dfe8767a7d82cf03380b76b1b7e17dfbd928071be2e77a73a8d3b32f9"}
DIRECT = {
    "vm.val_u": "7ded226881ee8374e08ab2affecb7d57ee78991383f348ff08e79df756abb668",
    "vm.add_depth": "a0a3c208f4fc9e4a0795dc1e86c79df5a726964a01b30ac7976a0da0808d73bc",
    "vm.add_contract_depth": "4e929144e09ec877e1a9e6997e38029e2e23d4001c8214475f5c41055dc6a24f",
}
ALL = {**PINS, **DIRECT, EVAL: "2ad7d48745ec107f3bdee4ad60cf112aacce8f8d0ab9b63b7e93fa33cb82891f"}


def selected(view):
    require(not view["partial"] and view["ir_version"] == 2, "partial invocation evidence")
    rows = {f["bind"]: f for f in view["declarations"] if f.get("bind") in ALL}
    for name, pin in ALL.items():
        fn = rows[name]
        fields = {"bind", "k", "eff", "in", "out", "body", "node_id"}
        if name in (NAME, EVAL):
            fields.add("dec")
        require(fn["k"] == "fn" and set(fn) == fields and fn["eff"] == []
                and fn["node_id"] == pin and view["aliases"][name] == "#" + pin, name)
    # The two symbolic references name the other member of this exact SCC.
    for name, other, n in [(NAME, EVAL, 4), (EVAL, NAME, 1)]:
        targets = [i[2] for b in rows[name]["body"]["b"] for i in b["i"]
                   if i[1] == "call" and i[2].startswith("@")]
        require(targets == ["@" + other] * n, "different guarded recursive group")
    return rows


# Use continuations for stages that may stop the invocation early. Preserve
# the first error, the body result ID and every returned state field.
REQUIREMENT = """
def fuelRank (f : W) : W := if f.slt 0 then 0 else f
def expired : Answer := .inl "E_RESOURCE: step fuel exhausted"

theorem depthField (s : State) (n : W) :
    let (a,b,c,d,e,f,g,h,i,j,k) := s
    vm_add_depth s n = (a,b,c,d,e,f,g,h,i,j,k+n) := by rfl

theorem contractField (s : State) (n : W) :
    let (a,b,c,d,e,f,g,h,i,j,k) := s
    vm_add_contract_depth s n = (a,b,c,d+n,e,f,g,h,i,j,k) := by rfl

def number (s : State) (id : W) := (vm_val_u s.1 id).2.1

theorem valueField (s : State) (id : W) :
    number s id = match readAt s.1 id with
      | none => 0
      | some v => v.2.1 := by
  unfold number vm_val_u
  dsimp only
  cases readAt s.1 id <;> rfl

def invokeRule (evaluate : Eval) (fuel : W) (m : Module) (node : Node)
    (args : List W) (parent : Option W) (s : State) : Answer :=
  let (_,_,_,_,_,_,_,measure,pre,post,code,_) := node
  let within := fun f => (fuelRank f).slt (fuelRank fuel)
  let contract := fun f part ret state =>
    evaluate f m node part args ret none (vm_add_contract_depth state 1)
  let finish := fun id left state => Sum.inr (α := String) (id,left,vm_add_depth state (-1))
  let checkPost := fun id left state =>
    match post with
    | none => finish id left state
    | some part =>
      if (0 : W).slt left then
        if within left then
          match contract left part id state with
          | .inl e => .inl e
          | .inr r =>
            let after := vm_add_contract_depth r.2.2 (-1)
            if number after r.1 != 0 then finish id r.2.1 after
            else .inl "E_POSTCONDITION: function postcondition evaluated to false"
        else expired
      else expired
  let runBody := fun variant left state =>
    match code with
    | none => .inl "E_BODY: missing body region"
    | some part =>
      if (0 : W).slt left then
        if within left then
          match evaluate left m node part args 0 variant state with
          | .inl e => .inl e
          | .inr r => checkPost r.1 r.2.1 r.2.2
        else expired
      else expired
  let checkMeasure := fun left state =>
    match measure with
    | none => runBody none left state
    | some part =>
      if (0 : W).slt left then
        if within left then
          match contract left part 0 state with
          | .inl e => .inl e
          | .inr r =>
            let after := vm_add_contract_depth r.2.2 (-1)
            let next := number after r.1
            match parent with
            | none => runBody (some next) r.2.1 after
            | some prev =>
              if next.slt 0 then .inl "E_DEC_NEGATIVE: recursive decreasing variant became negative"
              else if next.slt prev then runBody (some next) r.2.1 after
              else .inl "E_DEC_NOT_DECREASING: recursive decreasing variant did not decrease"
        else expired
      else expired
  if (500 : W).sle s.2.2.2.2.2.2.2.2.2.2 then .inl "E_RESOURCE: call depth limit exceeded"
  else if fuel.sle 1 then expired
  else
    let state := vm_add_depth s 1
    let left := fuel - 1
    match pre with
    | none => checkMeasure left state
    | some part =>
      if within left then
        match contract left part 0 state with
        | .inl e => .inl e
        | .inr r =>
          let after := vm_add_contract_depth r.2.2 (-1)
          if number after r.1 != 0 then checkMeasure r.2.1 after
          else .inl "E_PRECONDITION: function precondition evaluated to false"
      else expired
"""


def kernel_test(root, nodes):
    fn = nodes[NAME]
    ev = nodes[EVAL]
    lines = [PRELUDE]
    for name, ty in zip(["Fuel", "Module", "Node", "Args", "Parent", "State", "Answer"], [*fn["in"], fn["out"]]):
        lines.append(f"abbrev {name} := {shape(ty)}")
    lines.append("abbrev Eval := " + " → ".join(map(shape, [*ev["in"], ev["out"]])))
    for name in DIRECT:
        dep = nodes[name]
        body, deps = projection(dep, {})
        require(not deps, name)
        params = " ".join(f"(x{i} : {shape(t)})" for i, t in enumerate(dep["in"]))
        lines.append(f"def {ident(name)} {params} : {shape(dep['out'])} := {body}")
    lines.append(REQUIREMENT)
    refs = {"#" + key: nodes[n] for n, key in DIRECT.items()}
    refs["@" + EVAL] = ev
    body, calls = projection(fn, refs)
    require({f["bind"] for f in calls} == DIRECT.keys() | {EVAL}, "wrong invocation dependencies")
    args = "(x0 : Fuel) (x1 : Module) (x2 : Node) (x3 : Args) (x4 : Parent) (x5 : State)"
    dec, deps = projection(dict(fn, body=fn["dec"], out="i64"), {})
    require(not deps, "changed call rank")
    lines.append(f"""theorem rankEquation {args} : ({dec} : W) = fuelRank x0 := by rfl
def observed (vm_eval_region : Eval) {args} : Answer := {body}
theorem result_vm_invoke_fn (evaluate : Eval) {args} :
    observed evaluate x0 x1 x2 x3 x4 x5 = invokeRule evaluate x0 x1 x2 x3 x4 x5 := by rfl""")
    claims = {"depthField", "contractField", "valueField", "rankEquation", "result_vm_invoke_fn"}
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, "Invoke", lines, claims, "guarded_invocation_under_shared_region_evaluator")


def region(value):
    if value is None:
        return "(none Region)"
    return ('(some Region (list Block (tup (list_new I) false (none O<Pair>) (none O<Pair>) '
            f'(list_new Inst) (tup 0 (tup {value}) (list_new Br) ""))))')


ARENA = '(list V ' + ' '.join(f'(tup {tag} {n} "" b"" (list_new I) (list_new Pair))'
                              for tag, n in [(0, 0), (1, 0), (1, 1)]) + ')'
MODULE = '(tup "" (list_new Index) (map_new Bytes Node) (map_new S Bytes) (list_new (* Bytes Bytes)))'
TRUE, FALSE, RET = "1 1", "1 0", "4 0"


def state(depth, ordinary=0, contracts=0, limit=10):
    return f'(tup {ARENA} {ordinary} {contracts} 0 {limit} "start" true {MOCK} 1 2 {depth})'


def example(*, fuel=12, depth=0, pre=None, measure=None, parent=None, body=TRUE, post=None, limit=10,
            error=None, left=10, steps=0, result=2):
    sections = " ".join(map(region, (measure, pre, post, body)))
    fn = f'(tup b"01" (none O<S>) 0 (list_new I) 0 0 (list_new Bytes) {sections} {MOCK})'
    prev = f"(some O<I> {parent})" if parent is not None else "(none O<I>)"
    args = f'{fuel} {MODULE} {fn} (list_new I) {prev} {state(depth, limit=limit)}'
    expected = (f'(err Result "{error}")' if error is not None else
                f'(ok Result (tup {result} {left} {state(depth, 1, steps, limit)}))')
    return args, expected


FUEL = "E_RESOURCE: step fuel exhausted"
BAD_PRE = "E_PRECONDITION: function precondition evaluated to false"
BAD_POST = "E_POSTCONDITION: function postcondition evaluated to false"
CASES = {
    "success": example(depth=7),
    "depth": example(depth=500, fuel=1, error="E_RESOURCE: call depth limit exceeded"),
    "fuel": example(fuel=1, error=FUEL),
    "missing": example(body=None, error="E_BODY: missing body region"),
    "pre": example(pre=FALSE, body=None, error=BAD_PRE),
    "negative": example(measure="2 -1", parent=1, error="E_DEC_NEGATIVE: recursive decreasing variant became negative"),
    "stationary": example(measure=TRUE, parent=1, error="E_DEC_NOT_DECREASING: recursive decreasing variant did not decrease"),
    "post": example(body=FALSE, post=RET, error=BAD_POST),
    "full": example(pre=TRUE, measure=FALSE, parent=1, post=RET, steps=3, left=7),
    "post_value": example(body=FALSE, post=TRUE, steps=1, left=9, result=1),
    "initial": example(measure=TRUE, steps=1, left=9),
    "exhausted_after_pre": example(fuel=2, pre=TRUE, error=FUEL),
    "exhausted_after_body": example(fuel=2, post=TRUE, error=FUEL),
    "region_error": example(limit=0, error="E_RESOURCE: step budget exceeded"),
}

# Clone both members so that each typed mutant keeps the exact original
# decrease annotations. Only the local names and one instruction differ.
FAULTS = {
    "success": (88, 4, 1),
    "depth": (1, 1, "gt"),
    "fuel": (5, 2, "wrong fuel"),
    "missing": (67, 2, "wrong body"),
    "pre": (29, 1, "eq"),
    "negative": (61, 2, "wrong rank"),
    "stationary": (63, 1, "le"),
    "post": (108, 1, "eq"),
    "full": (117, 8, 0),
    "post_value": (89, 2, 0),
}


def fixture():
    imports = " ".join("@" + n for n in ALL)
    lines = ["!bf2 invoke", f'!use "progress.bf" ({imports})', TYPES, "type Result = (+ S (* I I State))"]
    for label, (args, expected) in CASES.items():
        lines.append(f"test {label}: (assert (== (@{NAME} {args}) {expected}))")
    return "\n".join(lines) + "\n"


def change(fn, label):
    changed = deepcopy(fn)
    changed["bind"] = "wrong." + label
    reg, pos, value = FAULTS[label]
    inst, = [i for b in changed["body"]["b"] for i in b["i"] if i[0] == reg]
    require(inst[pos] != value, label)
    inst[pos] = value
    return changed


def group_copy(fn, label):
    clone = change(fn, label) if fn["bind"] == NAME else deepcopy(fn)
    names = {NAME: "wrong." + label, EVAL: "evaluator." + label}
    clone["bind"] = names[fn["bind"]]
    for b in clone["body"]["b"]:
        for ins in b["i"]:
            if ins[1] == "call" and ins[2].startswith("@") and ins[2][1:] in names:
                ins[2] = "@" + names[ins[2][1:]]
    return clone


def controls(run, guest, root, image, nodes):
    wire = run("inspect", image, "--source")
    defs = [f for f in wire["declarations"] if f["k"] != "test"]
    tests = {f["bind"]: f for f in wire["declarations"] if f["k"] == "test"}
    fn, = [f for f in defs if f.get("bind") == NAME]
    ev, = [f for f in defs if f.get("bind") == EVAL]
    for label in FAULTS:
        wrong = group_copy(fn, label)
        test = tests[label]
        call, = [i for b in test["body"]["b"] for i in b["i"] if i[1] == "call"]
        require(call[2] == "@" + NAME, label)
        call[2] = "@" + wrong["bind"]
        defs.extend([wrong, group_copy(ev, label), test])
    wire["declarations"] = defs
    src, raw = root / "wrong.json", root / "wrong.bf"
    src.write_text(json.dumps(wire, sort_keys=True, separators=(",", ":")) + "\n")
    built = run("self-build", src, raw, "--compiler", guest, "--cross-check")
    view = run("inspect", raw)
    require(built["success"] and built["cross_checked"] and built["compiler_sha256"] == digest(guest)
            and built["wire_sha256"] == digest(src) and built["sha256"] == digest(raw)
            and built["program_id"] == view["program_id"] and selected(view) == nodes,
            "changed invocation controls")
    for label in FAULTS:
        for name in (NAME, EVAL):
            expected = group_copy(nodes[name], label)
            fn, = [f for f in view["declarations"] if f.get("bind") == expected["bind"]]
            expected["node_id"] = fn["node_id"]
            require(fn["node_id"] != ALL[name] and json.dumps(fn, sort_keys=True) == json.dumps(expected, sort_keys=True),
                    ("different invocation fault", label, name))
    return check_report(run, raw, view["program_id"], dict.fromkeys(FAULTS, False))


def check_invoke(cli, guest, root, lean, guarded):
    require(len(CASES) == 14 and len(FAULTS) == 10 and FAULTS.keys() <= CASES.keys(), "lost invocation cases")
    folder = root / "invoke"
    folder.mkdir(exist_ok=True)
    candidate = root / "guarded/progress.bf"
    files = [cli, guest, candidate, Path(__file__),
             *(Path(__file__).with_name(f"self_proof_{p}.py") for p in ("dispatch", "widths"))]
    hashes = list(map(digest, files))
    require(guarded["strict"] == "proven" and guarded["candidate_sha256"] == hashes[2] == IMAGE
            and guarded["program_id"] == PROGRAM and guarded["proof_scope"]["compiler_sha256"] == hashes[1]
            and all(guarded["proved_functions"].get(n) == pin for n, pin in ALL.items()),
            "missing guarded call safety proof or changed dependencies")

    def run(*args, fail=False):
        p = subprocess.run([cli, *args, "--json", "--full"], text=True, capture_output=True, timeout=90,
                           env=dict(os.environ, BAIFAI_COMPILER=str(guest), LEAN_NUM_THREADS="1"))
        require(p.returncode == int(fail), (args, p.stdout[:1000], p.stderr[:400]))
        doc = json.loads(p.stdout)
        require(not doc.get("omitted"), "incomplete invocation reply")
        if args[0] == "run":
            require(doc["status"] == "complete" and not doc["diagnostics"], "incomplete invocation tests")
        return doc

    view = run("inspect", candidate)
    require(view["program_id"] == PROGRAM, "wrong guarded program")
    nodes = selected(view)
    src, raw = folder / "invoke.bfc", folder / "invoke.bf"
    src.write_text(fixture())
    built = run("assemble", src, raw, "--link", candidate)
    linked = run("inspect", raw)
    require(built["success"] and not built["diagnostics"] and built["guest"]["cross_checked"]
            and built["guest"]["compiler_sha256"] == digest(guest) and built["guest"]["sha256"] == digest(raw)
            and built["program_id"] == linked["program_id"] == built["guest"]["program_id"]
            and selected(linked) == nodes, "changed invocation or dependencies")
    examples = check_report(run, raw, linked["program_id"], dict.fromkeys(CASES, True))
    wrong = controls(run, guest, folder, raw, nodes)
    kernel = kernel_test(folder, nodes) if lean else None
    require(hashes == list(map(digest, files)), "invocation inputs changed during replay")
    return dict(covered=PINS if kernel else {}, program_id=PROGRAM, candidate_sha256=IMAGE, kernel=kernel,
                projected_dependencies=DIRECT, shared_calls={EVAL: ALL[EVAL]},
                examples=examples["cases"], rejected_mutants=wrong["cases"], execution=examples,
                failed_controls=wrong, fixture_sha256=digest(src), harness_sha256=hashes[3],
                support_sha256={path.name: h for path, h in zip(files[4:], hashes[4:])},
                scope="guarded_invocation_equation_under_shared_region_evaluator")
