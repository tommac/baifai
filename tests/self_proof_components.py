"""Color consecutive SCC keys and refine them up to N times or until stable."""
from guarantees import require
from self_proof_dispatch import NODE, PRELUDE, check_suite, projection, replay, shape
from self_proof_modules import Indexed, INDEXED, WALK, ident

COLOR = "hash.scc_colors"
REFINE = "hash.refine_scc"
PINS = {
    COLOR: "d2de5fec41cb58f4cda35e2fb005d8f4b72d78e762da38c67ff53886beb4692f",
    REFINE: "57c9362e15f1bed0bacda495cf6fe1b8cbb31688f5ab3fa08935796d6a6fa994",
}
K = "(* Bytes O<S> I)"
KEYS = f'(list {K} (tup b"01" (none O<S>) 0))'
SPEC = {
    COLOR: (None, f'(list {K} (tup b"" (none O<S>) 1) (tup b"" (none O<S>) 2) (tup b"01" (none O<S>) 0))',
            '(tup (map_put (map_put (map_put (map_new I I) 1 0) 2 0) 0 1) 2)', (17, 3, 0)),
    REFINE: (None, f'(list_new Index) (list Node {NODE}) (map_new S I) (list_new Bytes) {KEYS}',
             f'(ok (+ S [{K}]) {KEYS})', (7, 1, "ne")),
}


class Passes(Indexed):
    def key_op(self, ty):
        require(ty == {"map": [self.fn["in"][4]["list"], "i64"]}, ty)
        return "sortedKeys"

    def result(self, value):
        return super().result(f"(some {value})" if self.fn["bind"] == COLOR else value)

    def trap(self, index, message):
        require(self.fn["bind"] == COLOR and index == 4 and message == "E_INTERNAL: missing SCC color key",
                "unaccounted trap")
        return "(Sum.inl none)"

    def enter(self, head, env, params, actual, emit):
        h = self.blocks[head]
        colors = self.fn["bind"] == COLOR
        if not colors and head == 1:
            require(h["dec"] == "^0" and h["t"] == ["br", "%8", [2], [3]]
                    and h["i"] == [[2, "copy", "^0"], [3, "copy", "^1"], [4, "proj", 0, "^2"],
                                   [5, "proj", 1, "^2"], [6, "eq", "%2", 0], [7, "eq", "%5", "%0"],
                                   [8, "or", "%6", "%7"]], "outer counter")
            if head in self.stack:
                require(self.stack == [1] and params == ["%20", "%15", "%16"]
                        and self.defs["%20"] == ["sel", "%18", 0, "%19"]
                        and self.defs["%19"] == ["wsub", "%2", 1], params)
                return f"(Sum.inr ({', '.join(actual)}))"
            require(params == ["%0", "$4", "%1"] and self.defs["%0"] == ["list_len", "$4"], params)
            local = dict(env)
            local.update({"%2": ("left", "i64"), "%3": ("passState.1", h["p"][1]),
                          "%4": ("passState.2.1", h["p"][2]["tuple"][0]), "%5": ("passState.2.2", "i64")})
            done = emit(2, local, [])
            self.stack.append(head)
            body = emit(3, local, [])
            self.stack.pop()
            return (f"(outer (fun left passState => if (left == 0) || (passState.2.2 == r0) then "
                    f".inl ({done}) else {body}) (steps 0 r0 + 1) r0 (x4,r1))")
        arity = 5 if colors else 3
        start = 3 if colors else 11
        expected = [[start+j, "copy", f"^{j}"] for j in range(arity-1)]
        expected += [[start+arity-1, "lt", f"%{start}", "%0"]]
        require(h["i"] == expected and h["dec"] == f"^{arity-1}"
                and h["t"] == (["br", "%7", [2], [3]] if colors else ["br", "%13", [5], [6]]), head)
        data = actual[1:-1]
        state = "(" + ",".join(data) + ")" if colors else data[0]
        if head in self.stack:
            require(self.stack[-1] == head and self.defs[params[0]] == ["wadd", f"%{start}", 1]
                    and self.defs[params[-1]] == ["wsub", "%0", params[0]], params)
            return f"(Sum.inr {state})"
        require(params[0] == 0 and params[-1] == "%0", params)
        local = dict(env)
        local[f"%{start}"] = ("i", "i64")
        for j, ty in enumerate(h["p"][1:-1]):
            local[f"%{start+1+j}"] = ("s" + ([".1", ".2.1", ".2.2"][j] if colors else ""), ty)
        done = emit(h["t"][3][0], local, [])
        self.stack.append(head)
        body = emit(h["t"][2][0], local, [])
        self.stack.pop()
        kind = "Paint" if colors else "Key → Option W"
        return f"(indexed (S := {kind}) r0 (fun i s => {body}) (fun i s => {done}) 0 {state} r0)"


DEFS = """
noncomputable section
abbrev Key := Octets × Option String × W
abbrev Table := W → Option W
abbrev Paint := Octets × Table × W
abbrev Pass := List Key × Table × W
abbrev Outcome := Sum String (List Key)
local instance : BEq Table := ⟨fun x y => @decide (x = y) (Classical.propDecidable _)⟩

def outer (body : W → Pass → Sum Outcome (W × Pass)) :
    Nat → W → Pass → Option Outcome
  | 0, _, _ => none
  | n+1, left, s =>
    match body left s with
    | .inl answer => some answer
    | .inr next => outer body n next.1 next.2

def iteratePasses (body : W → Pass → Sum Outcome (W × Pass))
    (steps : List Unit) (left : W) (s : Pass) : Option Outcome :=
  let finalState := steps.foldl (fun state _ => match state with
    | Sum.inl answer => Sum.inl answer
    | Sum.inr t => body t.1 t.2) (.inr (left,s))
  match finalState with | .inl ans => some ans | .inr _ => none

theorem passFold (body : W → Pass → Sum Outcome (W × Pass)) (n : Nat) (left : W) (s : Pass) :
    outer body n left s = iteratePasses body (List.replicate n ()) left s := by
  induction n generalizing left s with
  | zero => rfl
  | succ k ih =>
    rw [outer, List.replicate_succ]
    unfold iteratePasses
    rw [List.foldl_cons]
    cases h : body left s with
    | inr next =>
      simp only [h]
      exact ih next.1 next.2
    | inl done =>
      simp only [h]
      clear h ih
      induction k with
      | zero => rfl
      | succ k ih => rw [List.replicate_succ, List.foldl_cons]; exact ih
"""

COLOR_FORM = """
  required (S := Paint) (sizeW x0) (fun i s =>
    match readAt x0 i with
    | none => .inl none
    | some entry =>
      let newGroup := (i == 0) || (s.1 != entry.1)
      let count := s.2.2 + (if newGroup then 1 else 0)
      .inr (entry.1,putMap s.2.1 entry.2.2 (count-1),count))
    (fun _ s => some (s.2.1,s.2.2)) 0 ([],emptyMap,0)
"""

REFINE_FORM = """
  let n := sizeW x4
  iteratePasses (fun left s =>
    if (left == 0) || (s.2.2 == n) then .inl (.inr s.1) else
    required (S := Key → Option W) n (fun i group =>
      match readAt s.1 i with
      | none => .inl (.inl (.inl "E_INTERNAL: SCC key index"))
      | some item =>
        let member := item.2.2
        let node := ir_node_u x1 member
        match hash_resolve_node_regions node x2 s.2.1 x3 true with
        | .inl err => .inl (.inl (.inl err))
        | .inr resolved =>
          let code := hash_canonical_node_bytes x0 resolved
          let prev := bin_u32_le (ir_map_i64_i64_get s.2.1 member)
          .inr (putMap group (prev ++ code,node.2.1,member) member))
      (fun _ group =>
        let ordered := sortedKeys group
        let next := hash_scc_colors ordered
        .inr (if next.1 == s.2.1 then 0 else left-1,ordered,next))
      0 emptyMap)
    (List.replicate (steps 0 n + 1) ()) n (x4, hash_scc_colors x4)
"""


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK, INDEXED, DEFS]
    claims = {"answer", "indexedEquation", "passFold"}
    for name, spec in [(COLOR, COLOR_FORM), (REFINE, REFINE_FORM)]:
        fn = nodes[name]
        body, calls = projection(fn, refs, indexed=Passes(fn))
        args = [(ident(f["bind"]), " → ".join(map(shape, [*f["in"], f["out"]]))) for f in calls]
        if name == REFINE:
            args.append(("sortedKeys", "(Key → Option W) → List Key"))
        args.extend((f"x{i}", shape(t)) for i, t in enumerate(fn["in"]))
        key = ident(name)
        params = " ".join(f"({k} : {t})" for k,t in args)
        ty = "Option (Table × W)" if name == COLOR else "Option Outcome"
        lines.append(f"""theorem result_{key} {params} : ({body} : {ty}) = ({spec} : {ty}) := by
  simp only [indexedEquation, passFold]
  all_goals rfl""")
        claims.add("result_" + key)
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, "Components", lines, claims, "consecutive labels and bounded rekeying under shared calls and key order")


def check_components(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "components", __file__, closure)
