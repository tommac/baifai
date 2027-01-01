"""Ordered depth-first transitions, low links and component emission.

This verifies the bounded traversal, including its signed count and exhaustion
behavior. Maximal connectivity is a separate mathematical property.
"""
from guarantees import require
from self_proof_dispatch import PRELUDE, check_suite, projection, replay, shape
from self_proof_results import ident

NAME = "hash.tarjan_sccs"
PINS = {NAME: "5c201e7d9325cc7c4e620bd310a426d79f510b949cdaf771227a866d108b8af0"}
CASES = {NAME: (None, '3 (list [I] (list I 1) (list I 0 2) (list_new I))',
                '(list [I] (list I 2) (list I 1 0))', (117, 1, "ne"))}
W = "i64"
WS = {"list": W}
BS = {"list": "bool"}
FS = {"list": {"tuple": [W, W]}}
GS = {"list": WS}
REGISTERS = {
    4: W, 30: W, 31: W, 32: WS, 33: WS, 34: BS, 35: WS, 36: FS, 37: GS, 40: W, 44: W, 58: W,
    88: FS, 99: WS, 110: W, 115: WS, 116: BS,
}
CUTS = {
    0: ("start", []), 1: ("allocate", [4]), 4: ("visit", [4]),
    23: ("shorten", [4,30,31,32,33,34,35,36,37,40,44,58]),
    34: ("pop", [4,30,31,32,35,37,40,58,88,99]),
    37: ("retain", [4,30,31,32,35,37,40,88,99,115,116,110]),
}


class Cutpoints:
    cutpoint_headers = set(CUTS) - {0}

    def __init__(self, fn):
        self.blocks = fn["body"]["b"]
        require({i for i,b in enumerate(self.blocks) if b.get("loop")} == self.cutpoint_headers, "changed search loops")

    def cases(self, emit, initial):
        branches = []
        for index, (name, live) in CUTS.items():
            env = dict(initial)
            for r in live:
                env[f"%{r}"] = (f"r{r}", REGISTERS[r])
            slots = [f"p_{i}" for i in range(len(self.blocks[index]["p"]))]
            args = " ".join([*(f"r{i}" for i in live), *slots])
            branches.append(f"  | .{name} {args} => {emit(index,env,slots)}")
        return "\n".join(branches)

    def enter(self, index, env, params, actual, emit):
        name, live = CUTS[index]
        require(all(env[f"%{i}"][1] == REGISTERS[i] for i in live)
                and len(actual) == len(self.blocks[index]["p"]), name)
        args = " ".join([*(env[f"%{r}"][0] for r in live), *actual])
        return f"(Sum.inr (Phase.{name} {args}))"

    def result(self, value):
        return f"(Sum.inl {value})"


DEFS = """
def writeAt {α : Type} (xs : List α) (i : W) (value : α) : Option (List α) :=
  if i.toInt < 0 || i.toNat >= xs.length then none else some (xs.set i.toNat value)
abbrev Ws := List W
abbrev Bs := List Bool
abbrev Frames := List (W × W)
abbrev Groups := List Ws
inductive Phase where
  | start
  | allocate : W → W → Ws → Ws → Bs → W → W → Phase
  | visit : W → W → W → Ws → Ws → Bs → Ws → Frames → Groups → W → Phase
  | shorten : W → W → W → Ws → Ws → Bs → Ws → Frames → Groups → W → W → W → W → Frames → W → Phase
  | pop : W → W → W → Ws → Ws → Groups → W → W → Frames → Ws → W → Ws → Bs → W → Phase
  | retain : W → W → W → Ws → Ws → Groups → W → Frames → Ws → Ws → Bs → W → W → Ws → W → Phase
abbrev Transition := Phase → Sum Groups Phase
def execute (f : Transition) : Nat → Phase → Option Groups
  | 0, _ => none
  | fuel+1, s =>
    match f s with
    | .inl groups => some groups
    | .inr t => execute f fuel t
"""

FORM = """
  | .start =>
    let size := sizeW x1
    let asked := if x0.slt 0 then (0 : W) else x0
    let n := if size.slt asked then size else asked
    .inr (.allocate n 0 [] [] [] 0 n)
  | .allocate n i idx low onPath e _ =>
    if n.sle i then .inr (.visit n 0 0 idx low onPath [] [] [] (n*4 + e*2 + 4))
    else .inr (.allocate n (i+1) (idx ++ [-1]) (low ++ [0]) (onPath ++ [false])
                          (e + sizeW (ir_i64list_u x1 i)) (n-(i+1)))
  | .visit n root next idx low onPath path frames groups fuel =>
    let count := sizeW frames
    let rest := fuel-1
    let discover := fun (v newRoot : W) (pending : Frames) =>
      Phase.visit n newRoot (next+1) (ir_set_i64_u idx v next) (ir_set_i64_u low v next)
        (ir_set_bool_u onPath v true) (path ++ [v]) (pending ++ [(v,0)]) groups rest
    if fuel.sle 0 then .inl groups else
    if count == 0 then
      if n.sle root then .inl groups
      else if (0 : W).sle (sha256_word_u idx root) then
        .inr (.visit n (root+1) next idx low onPath path frames groups rest)
      else .inr (discover root (root+1) frames)
    else
      let last := count-1
      match readAt frames last with
      | none => .inl groups
      | some frame =>
        let v := frame.1
        let edges := ir_i64list_u x1 v
        let j := frame.2
        if j.slt (sizeW edges) then
          let w := sha256_word_u edges j
          match writeAt frames last (v,j+1) with
          | none => .inl groups
          | some pending =>
            if (0 : W).sle w && w.slt n then
              let id := sha256_word_u idx w
              if id.slt 0 then .inr (discover w root pending)
              else
                let before := sha256_word_u low v
                let small := if id.slt before then id else before
                let after := if ir_bool_u onPath w then small else before
                .inr (.visit n root next idx (ir_set_i64_u low v after) onPath path pending groups rest)
            else .inr (.visit n root next idx low onPath path pending groups rest)
        else .inr (.shorten n root next idx low onPath path frames groups rest last v 0 [] last)
  | .shorten n root next idx low onPath path frames groups rest last v i pending _ =>
    let value := sha256_word_u low v
    let ascend := fun (updated : Ws) =>
      if value == sha256_word_u idx v then
        Sum.inr (Phase.pop n root next idx path groups rest v pending updated
           (sizeW path - 1) [] onPath (sizeW path))
      else Sum.inr (Phase.visit n root next idx updated onPath path pending groups rest)
    let finish :=
      if (0 : W).slt last then
        match readAt pending (last-1) with
        | none => ascend low
        | some caller =>
          let old := sha256_word_u low caller.1
          ascend (ir_set_i64_u low caller.1 (if value.slt old then value else old))
      else ascend low
    if last.sle i then finish else
      match readAt frames i with
      | none => finish
      | some frame => .inr (.shorten n root next idx low onPath path frames groups rest last v
                                       (i+1) (pending ++ [frame]) (last-(i+1)))
  | .pop n root next idx path groups rest v pending updated i component onPath _ =>
    let w := sha256_word_u path i
    let more := component ++ [w]
    let marked := ir_set_bool_u onPath w false
    if w == v || i.sle 0 then .inr (.retain n root next idx path groups rest pending updated more marked i 0 [] i)
    else .inr (.pop n root next idx path groups rest v pending updated (i-1) more marked i)
  | .retain n root next idx path groups rest pending updated component onPath count i keep _ =>
    if count.sle i then .inr (.visit n root next idx updated onPath keep pending (groups ++ [component]) rest)
    else .inr (.retain n root next idx path groups rest pending updated component onPath count
                       (i+1) (keep ++ [sha256_word_u path i]) (count-(i+1)))
"""


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    fn = nodes[NAME]
    body, calls = projection(fn, refs, indexed=Cutpoints(fn))
    args = [(ident(f["bind"]), " → ".join(map(shape, [*f["in"],f["out"]]))) for f in calls]
    args.extend([("x0","W"),("x1","Groups")])
    params = " ".join(f"({n} : {t})" for n,t in args)
    values = " ".join(n for n,t in args)
    claims = {"searchStep", "searchResult"}
    lines = [PRELUDE, DEFS, f"""
def observed {params} : Transition
{body}
def required {params} : Transition
{FORM}
theorem searchStep {params} : observed {values} = required {values} := by
  funext s
  cases s <;> rfl
theorem searchResult {params} (fuel : Nat) :
    execute (observed {values}) fuel .start = execute (required {values}) fuel .start := by
  rw [searchStep]
#print axioms searchStep
#print axioms searchResult
"""]
    return replay(root, "Search", lines, claims, "all ordered SCC state transitions and resulting lists with shared reads and writes")


def check_tarjan(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, CASES, PINS, kernel_test, "tarjan", __file__, closure)
