"""Result equations for graph traversal, iterative dominance and branch checks.

The inspected SSA supplies all operations, data flow, guards and exits. The
requirements are separate folds. The queue result explicitly reports a missing
answer if the worklist outlives the vertex count. For the actual helpers, strict
termination and the visited-set bound are checked separately. Shared typed
callees, inspection, SSA projection and representable list lengths are trusted.
No path-completeness, dominance fixed point or runtime refinement is inferred.
"""
from copy import deepcopy
from pathlib import Path
import re
import os
import subprocess

from guarantees import digest, require
from self_proof_dispatch import NODE, PRELUDE, check_suite, mutant, projection, replay, shape
from self_proof_lean import VERSION
from self_proof_modules import INDEXED, Indexed
from self_proof_results import ident
from self_proof_traversals import WALK
from self_proof_visited import REACH, DOM, PINS as QUEUE_PINS

EDGE = "check.check_branch_edge"
PINS = {**QUEUE_PINS, EDGE: "f28606ce7d8191768a4bc90f352fc35f28841929f75124d5f01aa2128d50e5ca"}


def block(*targets):
    edges = "".join(f" (tup {v} (list_new Pair))" for v in targets)
    return ('(tup (list_new I) false (none O<Pair>) (none O<Pair>) (list_new Inst) '
            f'(tup {len(targets)} (tup 0 0) (list Br{edges}) ""))')


DIAMOND = "(list Block " + " ".join([block(1, 2), block(3), block(3), block(), block()]) + ")"
HEADER = ('(list Block (tup (list I 1 2) true (none O<Pair>) (none O<Pair>) (list_new Inst) '
          '(tup 0 (tup 0 0) (list_new Br) "")))')
MATRIX = ('(tup (list B true true true true false) (list [B] '
          '(list B true false false false false) (list B true true false false false) '
          '(list B true false true false false) (list B true false false true false) '
          '(list B false false false false true)) (list I 0 1 2 3 4))')

# Search starts with a single marked source. Ignore invalid and excluded
# edges, and return immediately when an eligible target equals the query.
REACHABILITY = """
  let n := sizeW x0
  if ((0 : W).sle x2 && x2.slt n) && ((0 : W).sle x3 && x3.slt n) then
    if x2 == x3 then some true else
    required (S := List Bool) n (fun j seen => .inr (seen ++ [j == x2]))
      (fun _ marked => breadth n (fun i curr =>
        let u := sha256_word_u curr.1 i
        let excluded := check_boollist_u x1 u
        let edges := check_term_targets (ir_block_u x0 u).2.2.2.2.2
        required (S := QueueState) (sizeW edges) (fun j s =>
          let v := (ir_brt_u edges j).1
          if ((0 : W).sle v && v.slt n) && !(ir_bool_u excluded v) then
            if v == x3 then .inl (.inl (some true))
            else
              let seen := ir_bool_u s.2 v
              .inr ((if seen then s.1 else s.1 ++ [v]),
                    (if seen then s.2 else ir_set_bool_u s.2 v true))
          else .inr s) (fun _ s => .inr s) 0 curr)
        (fun _ _ => some false) 0 ([x2],marked)) 0 []
  else some false
"""

# The result is the first diagnostic, or a flag for the unmeasured
# but explicitly permitted cycle. Match payloads consume the first slot.
BRANCH = """
  let dest := x0.1
  match readAt x2 dest with
  | none => some (.inl "E_BLOCK_RANGE: branch target block out of range")
  | some block =>
    let validate := fun (flag : W) =>
      let count := sizeW x0.2
      let types := block.1
      let arity := sizeW types
      let payload := (0 : W).sle x1
      let offset : W := if payload then 1 else 0
      let args := fun (_ : Unit) =>
        required (S := Unit) (R := Option (Sum String W)) count (fun i _ =>
          match check_expect_operand (ir_op_u x0.2 i) (sha256_word_u types (offset+i))
            x4 x5 x6 x7 x8 x9 x10 with
          | .inl reason => .inl (some (.inl reason))
          | .inr _ => .inr ()) (fun _ _ => some (.inr flag)) 0 ()
      if offset.sle arity && count == arity-offset then
        if payload then
          if x1 == sha256_word_u types 0 then args ()
          else some (.inl "E_TYPE: match arm ^0 type mismatch")
        else args ()
      else some (.inl "E_ARITY: branch argument count mismatch")
    let back := ir_bool_u x6 dest
    if back || check_can_reach_dag x2 x3 dest x8 then
      if back && block.2.1 then
        if block.2.2.2.1 != none then validate 0
        else if x11 then validate 1
        else some (.inl "E_DIVERGE: loop header missing 'dec' without 'diverge' effect")
      else some (.inl "E_UNSTRUCTURED_LOOP: cycle edge requires dominating loop header with loop=true")
    else validate 0
"""

# Build predecessor and successor rows. Enumerate a FIFO worklist from
# entry zero, then append unreachable vertices in index order. Start a
# reachable non-entry row at the whole reachable set. At each sweep meet
# reachable predecessor rows, add the vertex itself, and track change.
DOMINATORS = """
  let n := sizeW x0
  if n.sle 0 then some ([],[],[]) else
  required (S := Links × Links × List Bool) n
    (fun _ s => .inr (s.1 ++ [[]],s.2.1 ++ [[]],s.2.2 ++ [false]))
    (fun _ empty =>
      required (S := Links × Links) n (fun u graph =>
        let edges := check_term_targets (ir_block_u x0 u).2.2.2.2.2
        required (S := Links × Links) (sizeW edges) (fun i g =>
          let v := (ir_brt_u edges i).1
          if (0 : W).sle v && v.slt n then
            .inr (check_set_i64list_u g.1 v (ir_i64list_u g.1 v ++ [u]),
                  check_set_i64list_u g.2 u (ir_i64list_u g.2 u ++ [v]))
          else .inr g) (fun _ g => .inr g) 0 graph)
        (fun _ graph =>
          breadth n (fun i work =>
            let adjacent := ir_i64list_u graph.2 (sha256_word_u work.1 i)
            required (S := QueueState) (sizeW adjacent) (fun j s =>
              let v := sha256_word_u adjacent j
              let seen := ir_bool_u s.2 v
              .inr ((if seen then s.1 else s.1 ++ [v]),
                    (if seen then s.2 else ir_set_bool_u s.2 v true)))
              (fun _ s => .inr s) 0 work)
          (fun _ work =>
            let reached := work.2
            required (S := List W) n
              (fun u order => .inr (if ir_bool_u reached u then order else order ++ [u]))
              (fun _ order =>
                required (S := Rows) n (fun u rows =>
                  if (0 : W).slt u && ir_bool_u reached u then .inr (rows ++ [reached])
                  else required (S := List Bool) n
                    (fun j bits => .inr (bits ++ [j == u]))
                    (fun _ bits => .inr (rows ++ [bits])) 0 [])
                  (fun _ initial =>
                    let done := fun s : Sweep => some (reached,s.1,order)
                    rounds n (fun current =>
                      required (S := Sweep) n (fun u s =>
                        if ir_bool_u reached u then
                          let incoming := ir_i64list_u graph.1 u
                          required (S := Bool × List Bool) (sizeW incoming) (fun j acc =>
                            let v := sha256_word_u incoming j
                            if ir_bool_u reached v then
                              let row := check_boollist_u s.1 v
                              if acc.1 then
                                required (S := List Bool) n (fun k xs =>
                                  .inr (xs ++ [ir_bool_u acc.2 k && ir_bool_u row k]))
                                  (fun _ xs => .inr (true,xs)) 0 []
                              else .inr (true,row)
                            else .inr acc)
                            (fun _ acc =>
                              if acc.1 then
                                let row := ir_set_bool_u acc.2 u true
                                let change := row != check_boollist_u s.1 u
                                .inr ((if change then check_set_boollist_u s.1 u row else s.1),s.2 || change)
                              else .inr s)
                            0 (false,reached)
                        else .inr s)
                        (fun _ s => .inr s) 1 (current.1,false))
                      done (initial,true)) 0 []) 0 work.1)
            0 ([0],ir_set_bool_u empty.2.2 0 true))
        0 (empty.1,empty.2.1))
    0 ([],[],[])
"""

SPEC = {
    REACH: (REACHABILITY, f'{DIAMOND} (list_new [B]) 0 3', 'true', (47, 1, "copy")),
    DOM: (DOMINATORS, DIAMOND, MATRIX, (153, 1, "or")),
    EDGE: (BRANCH, f'(tup 0 (list Pair (tup 2 9))) 1 {HEADER} (list_new [B]) {NODE} '
           '(list_new I) (list B true) (map_new I (* I I I)) 0 0 false true',
           '(ok (+ S I) 1)', (39, 4, 0)),
}


def check_graphs(cli, guest, root, module, lean, closure=None):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "graphs", __file__, closure)

MODELS = """
abbrev QueueState := List W × List Bool
abbrev Links := List (List W)
abbrev Rows := List (List Bool)
abbrev Sweep := Rows × Bool

theorem negate (b : Bool) : (b == false) = !b := by cases b <;> rfl

theorem edgeCycle (back path : Bool) :
    (back || (!back && path)) = (back || path) := by cases back <;> rfl

-- The SSA header reads the *current* queue length. An unfinished
-- queue at the observation bound is not a successful negative answer.
def queueRun (advance : W → QueueState → Sum (Option R) QueueState)
    (finish : W → QueueState → Option R) : Nat → W → QueueState → Option R
  | 0, i, s => if (sizeW s.1).sle i then finish i s else none
  | k+1, i, s =>
    if (sizeW s.1).sle i then finish i s else
    match advance i s with
    | .inl result => result
    | .inr next => queueRun advance finish k (i+1) next

def breadth (n : W) (advance : W → QueueState → Sum (Option R) QueueState)
    (finish : W → QueueState → Option R) (i : W) (s : QueueState) : Option R :=
  required n (fun j v =>
    if (sizeW v.1).sle j then .inl (finish j v) else advance j v)
    (fun j v => if (sizeW v.1).sle j then finish j v else none) i s

theorem queueEquation (n : W) (advance : W → QueueState → Sum (Option R) QueueState)
    (finish : W → QueueState → Option R) (i : W) (s : QueueState) :
    queueRun advance finish (steps i n) i s = breadth n advance finish i s := by
  unfold breadth required
  generalize steps i n = k
  induction k generalizing i s with
  | zero => rfl
  | succ k ih =>
    rw [queueRun, positions, foldUntil]
    by_cases done : (sizeW s.1).sle i
    · simp [done]
    · simp only [done, Bool.false_eq_true, ↓reduceIte]
      cases advance i s with
      | inl r => rfl
      | inr t => exact ih (i+1) t

-- Conditional interface to the visited-bit invariant. Given the real
-- capacity bound and total exit computations, no cutoff is possible.
theorem queueComplete (n : W) (advance : W → QueueState → Sum (Option R) QueueState)
    (finish : W → QueueState → Option R) (inv : W → QueueState → Prop)
    (cap : ∀ i s, inv i s → (sizeW s.1).toInt ≤ n.toInt)
    (exit : ∀ i s, inv i s → finish i s ≠ none)
    (early : ∀ i s, inv i s → advance i s ≠ .inl none)
    (keep : ∀ i s t, inv i s → i.toInt < (sizeW s.1).toInt → advance i s = .inr t → inv (i+1) t)
    (i : W) (s : QueueState) (initial : inv i s) :
    queueRun advance finish (steps i n) i s ≠ none := by
  generalize h : steps i n = k
  induction k generalizing i s with
  | zero =>
    have cap' := cap i s initial
    have done : (sizeW s.1).toInt ≤ i.toInt := by unfold steps at h; omega
    simpa only [queueRun, BitVec.sle_eq_decide, decide_eq_true done, ↓reduceIte] using exit i s initial
  | succ k ih =>
    rw [queueRun, BitVec.sle_eq_decide]
    split
    · exact exit i s initial
    · next more =>
      have lt : i.toInt < n.toInt := by unfold steps at h; omega
      have rest : steps (i+1) n = k := by
        unfold steps at h ⊢
        rw [advancement n i lt]
        omega
      cases a : advance i s with
      | inl r => exact fun h => early i s initial (by rw [a, show r = none from h])
      | inr t => exact ih (i+1) t (keep i s t initial (by simp at more; omega) a) rest

def countdown (advance : W → Sweep → Sum (Option R) Sweep) (finish : Sweep → Option R) :
    Nat → W → Sweep → Option R
  | 0, fuel, s => if fuel.sle 0 || !s.2 then finish s else none
  | k+1, fuel, s =>
    if fuel.sle 0 || !s.2 then finish s else
    match advance fuel s with
    | .inl r => r
    | .inr t => countdown advance finish k (fuel-1) t

def rounds (n : W) (advance : Sweep → Sum R Sweep) (finish : Sweep → R) (s : Sweep) : R :=
  required n (fun _ v => if !v.2 then .inl (finish v) else advance v) (fun _ v => finish v) 0 s

theorem countEquation (n : W) (advance : Sweep → Sum (Option R) Sweep)
    (finish : Sweep → Option R) (s : Sweep) :
    countdown (fun _ => advance) finish (steps 0 n) n s = rounds n advance finish s := by
  have aux (k : Nat) (i fuel : W) (state : Sweep) (h : steps 0 fuel = k) :
      countdown (fun _ => advance) finish k fuel state =
      foldUntil (fun _ v => if !v.2 then .inl (finish v) else advance v)
        (fun _ v => finish v) (positions k i) i state := by
    induction k generalizing i fuel state with
    | zero =>
      have done : fuel.toInt ≤ (0 : W).toInt := by unfold steps at h; omega
      simp only [countdown, BitVec.sle_eq_decide, decide_eq_true done, Bool.true_or,
                 ↓reduceIte, positions, foldUntil]
    | succ k ih =>
      have h0 : (0 : W).toInt = 0 := by decide
      have positive : 0 < fuel.toInt := by unfold steps at h; rw [h0] at h; omega
      have smaller : (fuel-1).toInt = fuel.toInt-1 := by
        rw [BitVec.toInt_sub, show (1 : W).toInt = 1 from by decide]
        have := BitVec.toInt_lt (x := fuel)
        apply Int.bmod_eq_of_le <;> omega
      have nextSteps : steps 0 (fuel-1) = k := by
        unfold steps at h ⊢
        rw [h0] at h
        rw [h0, smaller]
        omega
      have running : fuel.sle 0 = false := by
        rw [BitVec.sle_eq_decide, h0]
        simp [positive]
      rw [countdown, positions, foldUntil]
      simp only [running, Bool.false_or]
      cases state.2 with
      | false => rfl
      | true =>
        cases advance state with
        | inl r => rfl
        | inr t => exact ih (i+1) (fuel-1) t nextSteps
  exact aux _ 0 n s rfl
"""


class Graph(Indexed):
    """Check loop headers and latches. Translate every body and exit via projection."""

    def __init__(self, fn):
        super().__init__(fn)
        self.queue = {REACH: 8, DOM: 14}.get(fn["bind"])
        self.countdown = 31 if fn["bind"] == DOM else None

    def result(self, value):
        return super().result(f"(some {value})")

    def enter(self, head, env, params, actual, emit):
        h = self.blocks[head]
        ty = h["p"]
        require(set(h) == {"i", "p", "loop", "dec", "t"} and h["loop"] is True
                and len(ty) == len(actual) and len(ty) >= 2 and ty[0] == "i64", h)
        copy = h["i"][:len(ty)]
        require(len(copy) == len(ty) and all(c[1:] == ["copy", f"^{j}"] for j, c in enumerate(copy)), h)
        regs = [f"%{c[0]}" for c in copy]
        idx = regs[0]
        tag, test, (done, *payload), (more,) = h["t"]
        require(tag == "br", h)
        count = head == self.countdown
        queue = head == self.queue
        guard = h["i"][len(ty):]
        if count:
            require(ty[1:] == [{"list": {"list": "bool"}}, "bool"] and h["dec"] == idx
                    and test == "%116" and guard == [[114, "le", idx, 0], [115, "eq", regs[2], False],
                                                       [116, "or", "%114", "%115"]], h)
            slots, data = regs[1:], actual[1:]
        else:
            require(ty[-1] == "i64" and h["dec"] == regs[-1], h)
            slots, data = regs[1:-1], actual[1:-1]
            reg, op, index, stop = guard[-1]
            require(test == f"%{reg}" and op == "ge" and idx == index, h)
            if queue:
                require(ty[1:-1] == [{"list": "i64"}, {"list": "bool"}] and len(guard) == 2
                        and guard[0] == [int(stop[1:]), "list_len", regs[1]], h)
            else:
                require(len(guard) == 1 and self.defs[stop][0] == "list_len", h)
        state = data[0] if len(data) == 1 else "(" + ", ".join(data) + ")"
        if head in self.stack:
            require(self.stack[-1] == head and self.defs[params[0]] ==
                    ["wsub" if count else "wadd", idx, 1], params)
            if queue:
                select, under, zero, charge = self.defs[params[-1]]
                test_op, value, threshold = self.defs[under]
                require((select, zero) == ("sel", 0) and self.defs[charge] == ["wsub", "%0", params[0]]
                        and (test_op, threshold) == ("lt", 0) and self.defs[value] == self.defs[charge], params)
            elif not count:
                require(self.defs[params[-1]] == ["wsub", stop, params[0]], params)
            return f"(Sum.inr {state})"
        require(type(params[0]) is int or count, params)
        if count:
            require(params[0] == "%0" and self.defs["%0"] == ["list_len", "$0"], params)
        elif queue:
            require(not self.stack and params[0] == 0 and params[-1] == "%0"
                    and self.defs["%0"] == ["list_len", "$0"], params)
        elif params[0] == 1:
            require(self.defs[params[-1]] == ["wsub", stop, 1], params)
        else:
            require(params[0] == 0 and params[-1] == stop, params)
        i, s = f"i{head}", f"s{head}"
        local = {key: val for key, val in env.items() if not key.startswith("^")}
        local[idx] = (i, "i64")
        for j, reg in enumerate(slots):
            field = ".2" * j + (".1" if j+1 < len(data) else "")
            local[reg] = (s + field, ty[j+1])
        finish = emit(done, local, [local[p][0] for p in payload])
        self.stack.append(head)
        advance = emit(more, local, [])
        self.stack.pop()
        start = actual[0]
        if count:
            return (f"(countdown (fun {i} {s} => {advance}) (fun {s} => {finish}) "
                    f"(steps 0 {start}) {start} {state})")
        args = f"(fun {i} {s} => {advance}) (fun {i} {s} => {finish})"
        if queue:
            return f"(queueRun {args} (steps {start} {env['%0'][0]}) {start} {state})"
        kind = " × ".join(map(shape, ty[1:-1])) or "Unit"
        return f"(indexed (S := {kind}) {env[stop][0]} {args} {start} {state} {actual[-1]})"


def graph_equation(fn, refs, spec):
    code = deepcopy(fn)
    for block in code["body"]["b"]:
        for ins in block["i"]:
            if ins[1] == "not":
                require(len(ins) == 3, ins)
                ins[1:] = ["eq", ins[2], False]
    body, callees = projection(code, refs, indexed=Graph(code))
    args = [(ident(d["bind"]), " → ".join(map(shape, [*d["in"], d["out"]]))) for d in callees]
    args.extend((f"x{i}", shape(t)) for i, t in enumerate(fn["in"]))
    params = " ".join(f"({name} : {t})" for name, t in args)
    values = " ".join(name for name, _ in args)
    key = ident(fn["bind"])
    ty = shape(fn["out"])
    rules = {REACH: "queueEquation, negate", DOM: "queueEquation, countEquation",
             EDGE: "negate, edgeCycle"}[fn["bind"]]
    return f"""
def observed_{key} {params} : Option {ty} :=
  {body}

def required_{key} {params} : Option {ty} :=
{spec}

theorem result_{key} {params} : observed_{key} {values} = required_{key} {values} := by
  unfold observed_{key} required_{key}
  simp only [indexedEquation, {rules}]
  all_goals with_reducible rfl
"""


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK, INDEXED, MODELS]
    wrong = list(lines)
    claims = {"negate", "edgeCycle", "queueComplete", "queueEquation", "countEquation",
              "indexedEquation", "advancement", "answer"}
    for name, (equation, *_) in SPEC.items():
        lines.append(graph_equation(nodes[name], refs, equation))
        wrong.append(graph_equation(mutant(nodes[name], SPEC), refs, equation))
        claims.add("result_" + ident(name))
    lines.extend("#print axioms " + name for name in sorted(claims))
    evidence = replay(root, "Graphs", lines, claims, "bounded_graph_results_under_shared_typed_helpers")
    # A syntax or type error, timeout, or failure in a shared lemma is
    # not a failing comparison. Require exactly one failed equality per body.
    script = root / "GraphsWrong.lean"
    text = "\n".join(wrong) + "\n"
    script.write_text(text)
    attempted = {i for i, line in enumerate(text.splitlines(), 1) if line.strip() == "all_goals with_reducible rfl"}
    proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root, env=dict(os.environ, LEAN_PATH=str(root)),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90, text=True)
    errors = re.findall(r"^GraphsWrong\.lean:(\d+):\d+: error: Tactic `rfl` failed:", proc.stdout, re.M)
    require(proc.returncode == 1 and len(errors) == proc.stdout.count("error:") == len(SPEC)
            and {int(n) for n in errors} == attempted and "sorry" not in proc.stdout, proc.stdout[:600])
    return dict(evidence, failed_comparisons=sorted(SPEC), wrong_test_sha256=digest(script))
