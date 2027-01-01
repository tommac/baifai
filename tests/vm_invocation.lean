/- Control and result semantics at the *actual callback boundary* of vm_invoke_fn
   and vm_invoke_body. The test inserts the equations of the inspected guest at
   the marker below. Regions, slots, declarations and frames have opaque names.
   Diagnostic messages and JSON details are erased. The failure code and state,
   both trace operations, variant, result, check depth and body arguments remain.
   Subcalls are arbitrary total interpretations, including failure returns. -/
namespace Invocation
set_option maxRecDepth 8192
set_option maxHeartbeats 4000000
set_option linter.unusedVariables false

abbrev W := Int64
abbrev Args := List W
abbrev Blocks := List Nat
abbrev Measure := Unit ⊕ W
abbrev Code := Unit ⊕ Blocks
structure Store where
  arena : Nat
  depth : W
  steps : W
  contracts : W
  output : String
  mocks : W × W × Nat
  trace : List String × Nat × W × Bool
  rest : Nat
structure Config where
  trust : Bool
  trace : Bool
  limit : W
  cap : W
  emit : Bool
  rest : Nat
structure Context where
  library : Nat
  cfg : Config
  frames : List Nat
  rest : Nat
  literals : Nat
  types : Nat
  omitted : W
  verbose : Bool
structure Regions where
  variant : Code
  requires : Code
  ensures : Code
  body : Code
structure Node where
  key : Nat
  regions : Regions
  rest : Nat

abbrev Failure := String × Store
abbrev Reply := Failure ⊕ (W × Store)
abbrev Rank := Failure ⊕ (Measure × Store)
structure Sem where
  region : W → Store → Context → Node → Blocks → String → Args → W → Measure → Reply
  int : Nat → W → W
  truth : Nat → W → Bool
  cert : Nat → Nat → W
  onCall : Store → Context → Node → Args → W → Store
  onReturn : Store → Config → Node → W → W → Store
  onFailure : Store → Context → Node → String → String → Store

def setDepth (s : Store) (d : W) := {s with depth := d}
def fail (e : Sem) (s : Store) (c : Context) (n : Node) (code coord : String) : Failure :=
  (code, e.onFailure s c n code coord)
def size {α} (l : List α) := Int64.ofInt l.length

-- PROJECTED_EQUATIONS

def enter (e : Sem) (f : W) (s : Store) (c : Context) (n : Node) (a : Args)
    (skip : Bool) : Reply :=
  let ok : Reply := .inr (4,s)
  if skip then ok else
    match n.regions.requires with
    | .inl _ => ok
    | .inr p =>
      match e.region (f-1) (setDepth s (s.depth+1)) c n p "pre" a (-2) (.inl ()) with
      | .inl err => .inl (err.1, setDepth err.2 s.depth)
      | .inr r =>
        let t := setDepth r.2 s.depth
        if e.truth t.arena r.1 then .inr (4,t)
        else .inl (fail e t c n "E_PRECONDITION" "pre")

def rank (e : Sem) (f : W) (s : Store) (c : Context) (n : Node) (a : Args)
    (previous : Measure) : Rank :=
  match n.regions.variant with
  | .inl _ => .inr (.inl (),s)
  | .inr p =>
    match e.region (f-1) (setDepth s (s.depth+1)) c n p "dec" a (-2) (.inl ()) with
    | .inl err => .inl (err.1, setDepth err.2 s.depth)
    | .inr r =>
      let t := setDepth r.2 s.depth
      let now := e.int t.arena r.1
      let ok : Rank := .inr (.inr now,t)
      match previous with
      | .inl _ => ok
      | .inr prev =>
        if decide (now < 0) then .inl (fail e t c n "E_DEC_NEGATIVE" "dec")
        else if decide (now ≥ prev) then .inl (fail e t c n "E_DEC_NOT_DECREASING" "dec")
        else ok

def leave (e : Sem) (f : W) (s : Store) (c : Context) (n : Node) (a : Args)
    (value : W) (skip : Bool) : Reply :=
  if skip then .inr (value,s) else
    match n.regions.ensures with
    | .inl _ => .inr (value,s)
    | .inr p =>
      match e.region (f-1) (setDepth s (s.depth+1)) c n p "post" a value (.inl ()) with
      | .inl err => .inl (err.1, setDepth err.2 s.depth)
      | .inr r =>
        let t := setDepth r.2 s.depth
        if e.truth t.arena r.1 then .inr (value,t)
        else .inl (fail e t c n "E_POSTCONDITION" "post")

def bodySpec (e : Sem) (f : W) (s : Store) (c : Context) (n : Node) (a : Args)
    (previous : Measure) (skipPre skipPost : Bool) : Reply :=
  if decide (f ≤ 16) then .inl (fail e s c n "E_RESOURCE" "entry") else
    match enter e f s c n a skipPre with
    | .inl err => .inl err
    | .inr r =>
      match rank e f r.2 c n a previous with
      | .inl err => .inl err
      | .inr k =>
        let p := match n.regions.body with | .inl _ => [] | .inr b => b
        match e.region (f-1) k.2 c n p "body" a (-2) k.1 with
        | .inl err => .inl err
        | .inr out => leave e f out.2 c n a out.1 skipPost

def start (e : Sem) (s : Store) (c : Context) (n : Node) (a : Args) :=
  if c.cfg.trace then e.onCall s c n a (size c.frames) else s

def bypass (e : Sem) (c : Context) (n : Node) :=
  c.cfg.trust && (e.cert c.library n.key == 1)

def invokeSpec (e : Sem) (f : W) (s : Store) (c : Context) (n : Node) (a : Args)
    (previous : Measure) (internal : Bool) : Reply :=
  if decide (f ≤ 16) || decide (size c.frames ≥ c.cfg.limit) then .inl ("E_RESOURCE",s)
  else
    let pass := e.cert c.library n.key == 1
    match bodySpec e (f-1) (start e s c n a) c n a previous
        (c.cfg.trust && (pass && internal)) (bypass e c n) with
    | .inl err => .inl err
    | .inr out =>
      let t := if c.cfg.trace then e.onReturn out.2 c.cfg n (size c.frames) out.1 else out.2
      .inr (out.1,t)

theorem bodyExact : bodyImpl = bodySpec := by rfl
theorem invocationExact : invokeImpl = invokeSpec := by rfl

variable (e : Sem) (f : W) (s : Store) (c : Context) (n : Node)
    (a : Args) (prev : Measure) (internal : Bool)

theorem depthRefusal (h : size c.frames ≥ c.cfg.limit) :
    invokeImpl e f s c n a prev internal = .inl ("E_RESOURCE",s) := by
  simp [invocationExact, invokeSpec, h]

theorem fuelRefusal (h : f ≤ 16) :
    invokeImpl e f s c n a prev internal = .inl ("E_RESOURCE",s) := by
  simp [invocationExact, invokeSpec, h]

theorem strictVariant (p : Blocks) (h : n.regions.variant = .inr p)
    (v : W) (t : Store) (k : Measure) (ok : rank e f s c n a (.inr v) = .inr (k,t)) :
    ∃ w, k = .inr w ∧ 0 ≤ w ∧ w < v := by
  unfold rank at ok
  rw [h] at ok
  simp at ok
  split at ok
  · contradiction
  · split at ok
    · contradiction
    · split at ok
      · contradiction
      · simp at ok
        exact ⟨_, ok.1.symm, Int64.not_lt.mp (by assumption), Int64.not_le.mp (by assumption)⟩

theorem returnValue (v w : W) (t : Store) (skip : Bool)
    (ok : leave e f s c n a v skip = .inr (w,t)) : w = v := by
  unfold leave at ok
  split at ok
  · exact (Prod.mk.inj (Sum.inr.inj ok)).1.symm
  · split at ok
    · exact (Prod.mk.inj (Sum.inr.inj ok)).1.symm
    · split at ok
      · contradiction
      · simp only at ok
        split at ok
        · exact (Prod.mk.inj (Sum.inr.inj ok)).1.symm
        · contradiction

theorem checkedPost (p : Blocks) (h : n.regions.ensures = .inr p)
    (v w : W) (t : Store) (ok : leave e f s c n a v false = .inr (w,t)) :
    ∃ r, e.region (f-1) (setDepth s (s.depth+1)) c n p "post" a v (.inl ()) = .inr r ∧
      e.truth r.2.arena r.1 = true ∧ t.depth = s.depth ∧ w = v := by
  simp only [leave, h, Bool.false_eq_true, ite_false] at ok
  split at ok
  · contradiction
  · next r ev =>
    split at ok
    · next truth =>
      obtain ⟨rfl, rfl⟩ := Prod.mk.inj (Sum.inr.inj ok)
      exact ⟨r, ev, truth, rfl, rfl⟩
    · contradiction

def code (n : Node) : Blocks :=
  match n.regions.body with | .inl _ => [] | .inr b => b

/-- Every reported success has a body evaluation at precisely that value.
    No assumption on the caller, certificate or behavior of the subcalls. -/
theorem successPath (w : W) (t : Store)
    (ok : invokeImpl e f s c n a prev internal = .inr (w,t)) :
    ∃ first k body final,
      enter e (f-1) (start e s c n a) c n a
        (c.cfg.trust && ((e.cert c.library n.key == 1) && internal)) = .inr first ∧
      rank e (f-1) first.2 c n a prev = .inr k ∧
      e.region (f-1-1) k.2 c n (code n) "body" a (-2) k.1 = .inr (w,body) ∧
      leave e (f-1) body c n a w (bypass e c n) = .inr (w,final) ∧
      t = (if c.cfg.trace then e.onReturn final c.cfg n (size c.frames) w else final) := by
  rw [invocationExact] at ok
  simp only [invokeSpec] at ok
  split at ok
  · contradiction
  · split at ok
    · contradiction
    · next out result =>
      obtain ⟨rfl, rfl⟩ := Prod.mk.inj (Sum.inr.inj ok)
      simp only [bodySpec] at result
      split at result
      · contradiction
      · split at result
        · contradiction
        · next first h₁ =>
          split at result
          · contradiction
          · next k h₂ =>
            split at result
            · contradiction
            · next returned h₃ =>
              have eq := returnValue e (f-1) returned.2 c n a returned.1 out.1 out.2 _ result
              refine ⟨first, k, returned.2, out.2, h₁, h₂, ?_, ?_, rfl⟩
              · rw [eq]
                exact h₃
              · rw [← eq] at result
                exact result

/-- If trust is off, even a certified image must run the declared post
    with the original arguments and the same returned handle. -/
theorem enforcedResult (p : Blocks) (h : n.regions.ensures = .inr p)
    (untrusted : c.cfg.trust = false) (w : W) (t : Store)
    (ok : invokeImpl e f s c n a prev internal = .inr (w,t)) :
    ∃ k : Measure × Store, ∃ body checked,
      e.region (f-1-1) k.2 c n (code n) "body" a (-2) k.1 = .inr (w,body) ∧
      e.region (f-1-1) (setDepth body (body.depth+1)) c n p "post" a w (.inl ()) =
        .inr checked ∧ e.truth checked.2.arena checked.1 = true := by
  obtain ⟨_, k, body, final, _, _, ran, passed, _⟩ := successPath e f s c n a prev internal w t ok
  simp [bypass, untrusted] at passed
  obtain ⟨checked, post, truth, _, _⟩ :=
    checkedPost e (f-1) body c n a p h w w final passed
  exact ⟨k, body, checked, ran, post, truth⟩

end Invocation
