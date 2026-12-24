import BAIFAIProver.Pipeline
import BAIFAIProver.Rename

/-!
A translation validator for the four outer guest calls. The extraction boundary
is a flattened region per node/contract. Symbol and type references have been
resolved by the time they become labels. The proof is parametric in the
interpretation of each resolved operation, literal, selector and trap.
-/
namespace BAIFAIProver.Validated
open SSA

variable {V : Type}
abbrev Region (V : Type) := List (Action Nat V)

structure Meaning (V : Type) where
  literal : Nat → V
  operation : Nat → List V → Option V
  choose : Nat → V → Option (Nat × List V)
  diagnostic : Nat → String

def view (xs : Region V) : Code Nat V := fun pc => xs[pc]?

-- Extend a finite, possibly overlapping renumbering to a permutation of Nat.
def exchange (a b i : Nat) := if i = a then b else if i = b then a else i

theorem involution (a b i : Nat) : exchange a b (exchange a b i) = i := by
  by_cases h : i = a
  · subst i
    by_cases e : a = b <;> simp [exchange, e, Ne.symm]
  · by_cases e : i = b
    · subst i
      simp [exchange, h]
    · simp [exchange, h, e]

def numbering : List (Nat × Nat) → Naming Nat Nat
  | [] => ⟨id, id, fun _ => rfl, fun _ => rfl⟩
  | (a,b)::xs =>
    let g := numbering xs
    ⟨exchange a b ∘ g.tag, g.orig ∘ exchange a b,
      fun i => by simp only [Function.comp_apply, involution, g.left],
      fun i => by simp only [Function.comp_apply, g.right, involution]⟩

/-- A check success does not replace register 5. The receipt must also
identify the independently reconstructed program. -/
structure Certificate (f : Naming Nat Nat) (src doc linked decoded : Region V)
    (expected receipt : String) : Prop where
  parse : doc = src
  link : linked = doc.map (action f)
  check : receipt = expected
  encode : decoded = linked

def Simulates (f : Naming Nat Nat) (src dst : Region V) : Prop :=
  ∀ (s : State Nat V) (fuel : Nat),
    Trace.run (step (view dst)) fuel (state f s) =
    (Trace.run (step (view src)) fuel s).map (state f)

theorem all_prefixes {f : Naming Nat Nat} {x d m y : Region V} {id note : String}
    (cert : Certificate f x d m y id note) : Simulates f x y := by
  have eq : view y = renamed f (view x) := by
    funext pc
    simp only [cert.encode, cert.link, cert.parse, view, renamed, List.getElem?_map]
  intro s fuel
  rw [eq, run_same]

theorem returns_iff {f : Naming Nat Nat} {x y : Region V} (h : Simulates f x y)
    (s : State Nat V) (fuel : Nat) (out : Except String V) :
    Trace.run (step (view y)) fuel (state f s) = some (.stop out) ↔
    Trace.run (step (view x)) fuel s = some (.stop out) := by
  rw [h]
  cases Trace.run (step (view x)) fuel s with
  | none => simp
  | some t => cases t <;> simp [state]

/-- Attach a certificate to the pass values of a *particular successful*
guest invocation. No assumptions about preservation by arbitrary APIs. -/
theorem pipeline {D M : Type} (a : Pipeline.API D M)
    (source target : Pipeline.Data → Region V) (document : D → Region V)
    (linked : M → Region V) (identity : M → String) (f : Naming Nat Nat)
    (x y : Pipeline.Data) (log : List Pipeline.Pass)
    (run : Pipeline.run a Pipeline.code 4 0 (.input x) [] = some (log, .ok y))
    (validated : ∀ d m note, a.parse x = .ok d → a.link d = .ok m →
      a.check m = .ok note → a.encode m = y →
      Certificate f (source x) (document d) (linked m) (target y) (identity m) note) :
    log = [.parse, .link, .check, .encode] ∧ Simulates f (source x) (target y) := by
  obtain ⟨order, d, m, n, p, l, c, e⟩ := (Pipeline.success_iff a x y log).mp run
  exact ⟨order, all_prefixes (validated d m n p l c e)⟩

/-- What varies between the entry functions of different compilers. Defined here
because the Prover's own layout gained a field between its revisions. -/
structure Layout where
  entry : Pipeline.Bytes
  parse : Pipeline.Bytes
  link : Pipeline.Bytes
  check : Pipeline.Bytes
  encode : Pipeline.Bytes
  resultTy : Nat
  docTy : Nat
  moduleTy : Nat

def blockBytes (l : Layout) : Pipeline.Block → Pipeline.Bytes
  | .parse bad good =>
    [0,0,1] ++ Pipeline.call 0 l.parse [4,0] ++ Pipeline.branch 0 bad good
  | .link bad good =>
    [1,l.docTy,0,2, 2,3,6,0] ++ Pipeline.call 3 l.link [7,2] ++ Pipeline.branch 3 bad good
  | .check bad good =>
    [1,l.moduleTy,0,2, 5,3,6,0] ++ Pipeline.call 6 l.check [7,5] ++ Pipeline.branch 6 bad good
  | .fail dst =>
    [1,6,0,1, dst,0x32,0,l.resultTy,6,0, 0,7,dst]
  | .emit =>
    [1,6,0,3, 8,3,6,0] ++ Pipeline.call 9 l.encode [7,5] ++ [10,0x32,1,l.resultTy,7,9, 0,7,10]

/-- The bytes of an entry function that runs `Pipeline.code`. -/
def record (l : Layout) : Pipeline.Bytes :=
  let body := [0,1,7,l.resultTy,0,0,0,0,0,1,Pipeline.code.length] ++
    Pipeline.code.flatMap (blockBytes l) ++ [0]
  l.entry ++ [body.length % 256, body.length / 256,0,0] ++ body

set_option maxRecDepth 8192 in
set_option maxHeartbeats 1000000 in
/-- This model gives the entry bytes that the Prover pins for the first two compilers. -/
theorem record_pinned :
    record ⟨Pipeline.layoutSeed.entry, Pipeline.layoutSeed.parse, Pipeline.layoutSeed.link,
      Pipeline.layoutSeed.check, Pipeline.layoutSeed.encode, 61, 66, 32⟩ = Pipeline.rawSeed ∧
    record ⟨Pipeline.layoutCurrent.entry, Pipeline.layoutCurrent.parse, Pipeline.layoutCurrent.link,
      Pipeline.layoutCurrent.check, Pipeline.layoutCurrent.encode, 66, 80, 32⟩ = Pipeline.rawCurrent := by
  decide +kernel

/-- Resolve each node and region to its index in the extracted manifest.
The environment can call any other region, including itself, using one less
unit of call depth. Instruction fuel is local to each invocation. -/
abbrev Body (V : Type) := Meaning V → Region V
abbrev Library (V : Type) := List (Body V)

structure Request (V C : Type) where
  index : Nat
  params : List V
  context : C
  fuel : Nat

abbrev Answers (V C : Type) := Request V C → Option (Except String V)
abbrev Interpret (V C : Type) := Answers V C → Request V C → Meaning V

variable {C : Type}

def observe (code : Region V) (ps : List V) (fuel : Nat) : Option (Except String V) :=
  match Trace.run (step (view code)) fuel (.live 0 (fun _ => none) ps) with
  | some (.stop value) => some value
  | _ => none

def Equivalent (x y : Body V) : Prop :=
  ∀ (v : Meaning V) ps fuel, observe (x v) ps fuel = observe (y v) ps fuel

theorem equivalent {x y : Body V} (f : Naming Nat Nat)
    (ok : ∀ v, Simulates f (x v) (y v)) : Equivalent x y := by
  intro v ps fuel
  have h := ok v (.live 0 (fun _ => none) ps) fuel
  simp only [state, Function.comp_def] at h
  unfold observe
  rw [h]
  cases Trace.run (step (view (x v))) fuel (.live 0 (fun _ => none) ps) with
  | none => rfl
  | some s => cases s <;> rfl

def invoke (lib : Library V) (env : Interpret V C) : Nat → Answers V C
  | 0 => fun _ => none
  | n+1 => fun req => do
    let body ← lib[req.index]?
    observe (body (env (invoke lib env n) req)) req.params req.fuel

inductive Compatible : Library V → Library V → Prop
  | nil : Compatible [] []
  | cons {x y : Body V} {xs ys : Library V} :
    Equivalent x y → Compatible xs ys → Compatible (x::xs) (y::ys)

theorem dispatch {xs ys : Library V} (h : Compatible xs ys)
    (i : Nat) (v : Meaning V) (ps : List V) (fuel : Nat) :
    (xs[i]?.bind fun b => observe (b v) ps fuel) =
    (ys[i]?.bind fun b => observe (b v) ps fuel) := by
  induction h generalizing i with
  | nil => simp
  | cons eq _ ih =>
    cases i with
    | zero => exact eq v ps fuel
    | succ j => exact ih j

theorem library_correct {xs ys : Library V} (h : Compatible xs ys)
    (env : Interpret V C) (depth : Nat) : invoke xs env depth = invoke ys env depth := by
  induction depth with
  | zero => rfl
  | succ n ih =>
    funext req
    simp only [invoke, ih]
    exact dispatch h _ _ _ _

#print axioms library_correct
#print axioms record_pinned

#print axioms all_prefixes
#print axioms returns_iff
#print axioms pipeline
end BAIFAIProver.Validated
