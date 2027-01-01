import Witness

/- The pass certificates use a partial function for SSA registers. The guest
   uses lists padded with the uninitialized handle, updates in place and
   reads a missing index as zero. Prove forward preservation on every defined
   prefix; there is deliberately no converse for malformed reads. Nat stands
   for representable nonnegative indices/lengths. Slot values are signed words.
   Primitives, literals (including function inputs) and selectors have the
   meanings of the pass certificate. This does not grant those meanings. -/
namespace VMRegisters
open BAIFAIProver BAIFAIProver.SSA BAIFAIProver.Validated
set_option maxRecDepth 4096
set_option maxHeartbeats 2000000
abbrev W := Int64
abbrev Slots := List W

-- pos_or0(wsub target length) is the actual measure. The subtraction
-- may wrap when the target is negative, but then there is no back edge.
def distance (d n : W) : W := if d-n < 0 then 0 else d-n

theorem descent (n d : W) (valid : 0 ≤ n) (more : n < d) :
    n < n+1 ∧ 0 ≤ distance d (n+1) ∧ distance d (n+1) < distance d n := by
  unfold distance
  have max : d.toInt < 9223372036854775808 := d.toInt_lt
  have z : (0 : W).toInt = 0 := rfl
  have one : (1 : W).toInt = 1 := rfl
  rw [Int64.le_iff_toInt_le, z] at valid
  rw [Int64.lt_iff_toInt_lt] at more
  have next : (n+1).toInt = n.toInt + 1 := by
    rw [Int64.toInt_add, one, Int.bmod_eq_of_le] <;> omega
  have old : (d-n).toInt = d.toInt - n.toInt := by
    rw [Int64.toInt_sub, Int.bmod_eq_of_le] <;> omega
  have new : (d-(n+1)).toInt = d.toInt - (n.toInt + 1) := by
    rw [Int64.toInt_sub, next, Int.bmod_eq_of_le] <;> omega
  simp only [Int64.lt_iff_toInt_lt, Int64.le_iff_toInt_le, z, old, new, next]
  split <;> split <;> simp only [new, old, z] <;> omega

def pad : Nat → Slots → Slots
  | 0, xs => xs
  | n+1, xs => pad n (xs ++ [(-2)])

def put (xs : Slots) (d : Nat) (v : W) : Slots :=
  if d = xs.length then xs ++ [v] else
  if d < xs.length then xs.set d v else pad (d - xs.length) xs ++ [v]

def get (xs : Slots) (i : Nat) : W := xs[i]?.getD 0

theorem padding (xs : Slots) (n : Nat) : pad n xs = xs ++ List.replicate n (-2) := by
  induction n generalizing xs with
  | zero => simp [pad]
  | succ n ih => simp [pad, ih, List.replicate_succ]

def Holds (r : File Nat W) (xs : Slots) : Prop :=
  ∀ i v, r i = some v → xs[i]? = some v

theorem writeSlot (r : File Nat W) (xs : Slots) (d : Nat) (v : W) (h : Holds r xs) :
    Holds (write r d v) (put xs d v) := by
  intro i w hw
  by_cases same : i = d
  · subst i
    simp [write] at hw
    subst w
    unfold put
    split
    · next eq => simp [eq]
    · split
      · next lt => simp [lt]
      · next ge =>
        rw [padding, List.getElem?_append_right (by simp; omega)]
        simp [show d - (xs.length + (d - xs.length)) = 0 by omega]
  · simp [write, same] at hw
    have read := h i w hw
    have lt : i < xs.length := by
      exact (List.getElem?_eq_some_iff.mp read).choose
    unfold put
    split
    · exact (List.getElem?_append_left lt).trans read
    · split
      · simp [Ne.symm same, read]
      · rw [padding, List.getElem?_append_left (by simp; omega), List.getElem?_append_left lt]
        exact read

def operand (xs ps : Slots) : Arg Nat W → W
  | .reg r => get xs r
  | .param i => get ps i
  | .fixed w => w

theorem correctRead {r : File Nat W} {xs : Slots} (h : Holds r xs) (ps : Slots)
    (a : Arg Nat W) (w : W) (ok : read r ps a = some w) : operand xs ps a = w := by
  cases a with
  | reg i => simp [operand, get, h i w ok]
  | param i => simp [SSA.read] at ok; simp [operand, get, ok]
  | fixed _ => exact Option.some.inj ok

theorem reads {r : File Nat W} {xs : Slots} (h : Holds r xs) (ps : Slots)
    (as : List (Arg Nat W)) (vs : Slots) (ok : as.mapM (read r ps) = some vs) :
    as.map (operand xs ps) = vs := by
  induction as generalizing vs with
  | nil => simpa using ok
  | cons a tail ih =>
    cases hv : SSA.read r ps a with
    | none => simp [List.mapM_cons, hv] at ok
    | some v =>
      cases hr : tail.mapM (SSA.read r ps) with
      | none => simp [List.mapM_cons, hv, hr] at ok
      | some rest =>
        simp [List.mapM_cons, hv, hr] at ok
        subst vs
        simp [correctRead h ps a v hv, ih rest hr]

inductive Machine where
  | live (pc : Nat) (slots params : Slots)
  | stop (out : Except String W)

def jump (xs ps front : Slots) (dest : Target Nat W) : Machine :=
  .live dest.pc xs (front ++ dest.args.map (operand xs ps))

def performList (pc : Nat) (xs ps : Slots) : Action Nat W → Option Machine
  | .inst d op args => (op (args.map (operand xs ps))).map fun v =>
      .live (pc+1) (put xs d v) ps
  | .jump dest => some (jump xs ps [] dest)
  | .select test choose arms => do
      let (i, front) ← choose (operand xs ps test)
      let dest ← arms[i]?
      return jump xs ps front dest
  | .ret a => some (.stop (.ok (operand xs ps a)))
  | .trap reason => some (.stop (.error reason))

def tick (body : Region W) : Machine → Option Machine
  | .live pc xs ps => body[pc]?.bind (performList pc xs ps)
  | .stop _ => none

inductive Corresponds : State Nat W → Machine → Prop where
  | live {pc r xs ps} : Holds r xs → Corresponds (.live pc r ps) (.live pc xs ps)
  | stop {out} : Corresponds (.stop out) (.stop out)

theorem edge {r : File Nat W} {xs : Slots} (h : Holds r xs) (ps front : Slots)
    (dst : Target Nat W) (t : State Nat W) (ok : transfer r ps front dst = some t) :
    Corresponds t (jump xs ps front dst) := by
  simp only [transfer, Option.map_eq_some_iff] at ok
  obtain ⟨vs, hv, rfl⟩ := ok
  unfold jump
  rw [reads h ps dst.args vs hv]
  exact .live h

theorem instruction {r : File Nat W} {xs : Slots} (h : Holds r xs) (pc : Nat)
    (ps : Slots) (a : Action Nat W) (t : State Nat W) (ok : perform pc r ps a = some t) :
    ∃ u, performList pc xs ps a = some u ∧ Corresponds t u := by
  cases a with
  | inst d op args =>
    simp only [perform, Option.map_eq_some_iff, Option.bind_eq_some_iff] at ok
    obtain ⟨v, ⟨args', ha, hv⟩, rfl⟩ := ok
    simp only [performList, reads h ps args args' ha, hv, Option.map_some]
    exact ⟨_, rfl, .live (writeSlot r xs d v h)⟩
  | jump dest => exact ⟨_, rfl, edge h ps [] dest t ok⟩
  | select a choose arms =>
    simp only [perform, Option.bind_eq_some_iff] at ok
    obtain ⟨choice, ⟨v, hv, hc⟩, dst, hd, ht⟩ := ok
    simp [performList, correctRead h ps a v hv, hc, hd]
    exact edge h ps choice.2 dst t ht
  | ret a =>
    simp only [perform, Option.map_eq_some_iff] at ok
    obtain ⟨v, hv, rfl⟩ := ok
    simp only [performList, correctRead h ps a v hv]
    exact ⟨_, rfl, .stop⟩
  | trap _ =>
    simp only [perform, Option.some.injEq] at ok
    subst t
    exact ⟨_, rfl, .stop⟩

theorem prefixes (body : Region W) (fuel : Nat) {s : State Nat W} {m : Machine}
    (h : Corresponds s m) {t : State Nat W}
    (ok : Trace.run (step (view body)) fuel s = some t) :
    ∃ u, Trace.run (tick body) fuel m = some u ∧ Corresponds t u := by
  induction fuel generalizing s m with
  | zero =>
    simp only [Trace.run, Option.some.injEq] at ok
    subst t
    exact ⟨_, rfl, h⟩
  | succ n ih =>
    cases h with
    | stop => simp [Trace.run, step] at ok
    | @live pc r xs ps hr =>
      simp only [Trace.run, step, view, Option.bind_eq_some_iff] at ok
      obtain ⟨s', ⟨a, ha, hs⟩, rest⟩ := ok
      obtain ⟨m', hm, rel⟩ := instruction hr pc ps a s' hs
      simp only [Trace.run, tick, ha, Option.bind_some, hm]
      exact ih rel rest

theorem observed (body : Region W) (ps : Slots) (fuel : Nat) (out : Except String W)
    (ok : observe body ps fuel = some out) :
    Trace.run (tick body) fuel (.live 0 [] ps) = some (.stop out) := by
  unfold observe at ok
  split at ok
  · next v completed =>
    obtain rfl := Option.some.inj ok
    have empty : Holds (fun _ => none) [] := by intro i v; simp
    obtain ⟨m, run, eq⟩ := prefixes body fuel (.live empty) completed
    cases eq
    exact run
  · contradiction

/-- Apply the actual 193-region library theorem without altering the pinned
    certificate. Nested answers are the shared oracle from the pass proof. -/
theorem compiler {C : Type} (env : Interpret W C) (depth : Nat) (q : Request W C)
    (out : Except String W) (h : invoke inputLibrary env (depth+1) q = some out) :
    ∃ b, outputLibrary[q.index]? = some b ∧
      Trace.run (tick (b (env (invoke outputLibrary env depth) q))) q.fuel
        (.live 0 [] q.params) = some (.stop out) := by
  rw [program env (depth+1)] at h
  rw [invoke] at h
  obtain ⟨b, hb, ok⟩ := Option.bind_eq_some_iff.mp h
  exact ⟨b, hb, observed _ _ _ out ok⟩

-- Concrete counterexample to extending the implication to an equivalence.
theorem missingRead :
    let rr : Region W := [.ret (.reg 3)]
    observe rr [] 1 = none ∧
      tick rr (.live 0 [] []) = some (.stop (.ok 0)) := by
  exact ⟨rfl, rfl⟩

end VMRegisters
#print axioms VMRegisters.descent
#print axioms VMRegisters.padding
#print axioms VMRegisters.writeSlot
#print axioms VMRegisters.correctRead
#print axioms VMRegisters.reads
#print axioms VMRegisters.edge
#print axioms VMRegisters.instruction
#print axioms VMRegisters.prefixes
#print axioms VMRegisters.observed
#print axioms VMRegisters.compiler
#print axioms VMRegisters.missingRead
