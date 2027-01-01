namespace ExportVM
open Invocation ChainReplay RegionsVM
set_option maxRecDepth 8192
set_option maxHeartbeats 120000
set_option linter.unusedVariables false

abbrev Payload := String × String × W × W
abbrev Export := String ⊕ Payload

-- Decoding, checking and argument conversion are parameters. The allocation
-- projection builds a new arena without replacing the fresh counters.
structure Load where
  decode : List UInt8 → String ⊕ Nat
  check : Nat → Nat × List Nat
  resolve : Nat → String → Unit ⊕ Node
  kind : Node → W
  types : Node → List W
  parse : String → String ⊕ (W × Nat)
  node : Nat → W → W × Args
  pool : Nat → Nat × Nat
  arena : Nat → Nat
  emptyFiles : Nat
  emptyHistogram : Nat
  allocate : W → Store → Nat → Args → List W → W → Nat → String ⊕ (Nat × Args)
  maxText : Nat
  mocks : Nat
  dom : Nat → Nat
  report : W → Nat → W → String

def diagnostics (_ : List Nat) := "static"

def initial (l : Load) (pool types : Nat) :=
  TailCost.initial (l.arena types) pool l.emptyFiles l.emptyHistogram

def allocate (l : Load) (f : W) (s : Store) (doc : Nat) (args types : Args) (count : W) (ty : Nat) :
    String ⊕ (Store × Args) :=
  match l.allocate f s doc args types count ty with
  | .inl err => .inl err
  | .inr pair => .inr ({s with arena := pair.1},pair.2)

def context (l : Load) (lib : Nat) (cfg : Config) (mocks types : Nat) : Ctx :=
  (lib,cfg,mocks,types,l.dom lib,[],0,false)

def fuel (cfg : Config) : W :=
  let raw := if cfg.limit < 1 then 1 else cfg.limit
  let cap := if raw > 6187468 then 6187468 else raw
  let n := (cap + 32) * 16
  let lo := if n < 512 then 512 else n
  if lo > 99000000 then 99000000 else lo

theorem fuelFits (cfg : Config) :
    (fuel cfg).toInt = (min 6187468 (max 1 cfg.limit.toInt) + 32) * 16 ∧
    512 ≤ (fuel cfg).toInt ∧ (fuel cfg).toInt ≤ 99000000 := by
  let r := if cfg.limit < 1 then 1 else cfg.limit
  let n := if r > 6187468 then (6187468 : W) else r
  have one : (1 : W).toInt = 1 := rfl
  have top : (6187468 : W).toInt = 6187468 := rfl
  have rn : r.toInt = max 1 cfg.limit.toInt := by
    unfold r
    split <;> rename_i h <;> rw [Int64.lt_iff_toInt_lt,one] at h <;> omega
  have nn : n.toInt = min 6187468 (max 1 cfg.limit.toInt) := by
    unfold n
    split <;> rename_i h <;> simp only [GT.gt,Int64.lt_iff_toInt_lt,top] at h <;> omega
  have add : (n+32).toInt = n.toInt + 32 := by
    rw [Int64.toInt_add, show (32 : W).toInt = 32 by rfl, Int.bmod_eq_of_le] <;> omega
  have mul : ((n+32)*16).toInt = (n.toInt + 32)*16 := by
    rw [Int64.toInt_mul, add, show (16 : W).toInt = 16 by rfl, Int.bmod_eq_of_le] <;> omega
  let cost := (n+32)*16
  have floor : ¬ cost < 512 := by
    unfold cost
    rw [Int64.lt_iff_toInt_lt, show (512 : W).toInt = 512 by rfl]
    omega
  have ceil : ¬ cost > 99000000 := by
    change ¬ (99000000 : W) < (n+32)*16
    rw [Int64.lt_iff_toInt_lt, show (99000000 : W).toInt = 99000000 by rfl]
    omega
  have eq : fuel cfg = cost := by
    change (let lo := if cost < 512 then (512 : W) else cost
            if lo > 99000000 then (99000000 : W) else lo) = cost
    simp [floor,ceil]
  rw [eq]
  unfold cost
  omega

attribute [local irreducible] engineAt invokeImpl232

-- EXPORT

def launch (l : Load) (p : Parameters) (d : Nat) (lib : Nat) (n : Node) (doc : Nat)
    (args : Args) (cfg : Config) : Export :=
  let tables := l.pool lib
  match allocate l 4096 (initial l tables.1 tables.2) doc args (l.types n) (size (l.types n)) tables.2 with
  | .inl err => .inl err
  | .inr input =>
    match invokeImpl232 (engineAt p d) (fuel cfg) input.1 (context l lib cfg l.mocks tables.2)
        n input.2 (.inl ()) false with
    | .inl err => .inl err.1
    | .inr v => .inr (l.report 4096 v.2.arena v.1,v.2.output,v.2.steps,v.2.contracts)

def exported (l : Load) (p : Parameters) (d : Nat) (bytes : List UInt8) (target json : String)
    (emit trust : Bool) (cap limit : W) : Export :=
  match l.decode bytes with
  | .inl err => .inl err
  | .inr raw =>
    let checked := l.check raw
    if decide (size checked.2 > 0) then .inl (diagnostics checked.2) else
    match l.resolve checked.1 target with
    | .inl _ => .inl "E_QUERY_TARGET"
    | .inr n =>
      if l.kind n != 0 then .inl "E_CALL_TARGET" else
      match l.parse json with
      | .inl err => .inl err
      | .inr doc =>
        let a := l.node doc.2 doc.1
        if a.1 != 4 || size a.2 != size (l.types n) then .inl "E_ARITY" else
        launch l p d checked.1 n doc.2 a.2 ⟨trust,false,limit,cap,emit,l.maxText⟩

theorem entryExact : entry = exported := by rfl

variable {l : Load} {p : Parameters} {d : Nat} {bytes : List UInt8} {target json : String}
         {emit trust : Bool} {cap limit : W} {payload : Payload}

theorem loadedSuccess (ok : entry l p d bytes target json emit trust cap limit = .inr payload) :
    ∃ raw n doc,
      l.decode bytes = .inr raw ∧ size (l.check raw).2 ≤ 0 ∧
      l.resolve (l.check raw).1 target = .inr n ∧ l.kind n = 0 ∧
      l.parse json = .inr doc ∧ (l.node doc.2 doc.1).1 = 4 ∧
      size (l.node doc.2 doc.1).2 = size (l.types n) ∧
      launch l p d (l.check raw).1 n doc.2 (l.node doc.2 doc.1).2
        ⟨trust,false,limit,cap,emit,l.maxText⟩ = .inr payload := by
  rw [entryExact] at ok
  unfold exported at ok
  split at ok <;> try contradiction
  rename_i raw hd
  dsimp only at ok
  split at ok <;> try contradiction
  rename_i check
  split at ok <;> try contradiction
  rename_i n resolved
  split at ok <;> try contradiction
  rename_i kind
  split at ok <;> try contradiction
  rename_i doc parsed
  split at ok <;> try contradiction
  rename_i arity
  simp at check kind arity
  exact ⟨raw,n,doc,hd,check,resolved,kind,parsed,arity.1,arity.2,ok⟩

theorem acceptedArity (ok : entry l p d bytes target json emit trust cap limit = .inr payload)
    (errors : ∀ raw, (l.check raw).2.length < 2^63)
    (params : ∀ n, (l.types n).length < 2^63)
    (args : ∀ doc key, (l.node doc key).2.length < 2^63) :
    ∃ raw n doc, l.decode bytes = .inr raw ∧ (l.check raw).2 = [] ∧
      l.resolve (l.check raw).1 target = .inr n ∧ l.kind n = 0 ∧
      l.parse json = .inr doc ∧ (l.node doc.2 doc.1).1 = 4 ∧
      (l.node doc.2 doc.1).2.length = (l.types n).length := by
  obtain ⟨raw,n,doc,decoded,checked,resolved,kind,parsed,array,arity,_⟩ := loadedSuccess ok
  have sizes : ∀ (xs : List Nat), xs.length < 2^63 → (size xs).toInt = xs.length := by
    intro xs h
    apply Int64.toInt_ofInt_of_le <;> omega
  have ns := params n
  have ds := args doc.2 doc.1
  have nlen : (size (l.types n)).toInt = (l.types n).length := by
    apply Int64.toInt_ofInt_of_le <;> omega
  have dlen : (size (l.node doc.2 doc.1).2).toInt = (l.node doc.2 doc.1).2.length := by
    apply Int64.toInt_ofInt_of_le <;> omega
  rw [Int64.le_iff_toInt_le, sizes _ (errors raw), show (0 : W).toInt = 0 by rfl] at checked
  rw [arity] at dlen
  exact ⟨raw,n,doc,decoded,List.length_eq_zero_iff.mp (by omega),resolved,kind,parsed,array,by omega⟩

theorem launchSafe (cfg : Config) (lib n doc args)
    (ok : launch l p d lib n doc args cfg = .inr payload) :
    Clock.Bounded cfg.cap payload.2.2.1 payload.2.2.2 := by
  unfold launch at ok
  dsimp only at ok
  split at ok
  · contradiction
  · rename_i input alloc
    have valid : TailCost.Valid cfg input.1 := by
      unfold allocate at alloc
      split at alloc
      · contradiction
      · rename_i pair h
        cases alloc
        exact TailCost.initialValid cfg pair.1 _ _ _
    split at ok
    · contradiction
    · rename_i v ran
      cases ok
      exact (invocation p d (fuel cfg) input.1 (context l lib cfg l.mocks (l.pool lib).2)
        n input.2 (.inl ()) false v valid ran).1

attribute [local irreducible] launch entry

theorem reportedCost (ok : entry l p d bytes target json emit trust cap limit = .inr payload) :
    Clock.Bounded cap payload.2.2.1 payload.2.2.2 := by
  obtain ⟨raw,n,doc,_,_,_,_,_,_,_,h⟩ := loadedSuccess ok
  exact launchSafe (l := l) (p := p) (d := d) (payload := payload)
    ⟨trust,false,limit,cap,emit,l.maxText⟩ (l.check raw).1 n doc.2 (l.node doc.2 doc.1).2 h

theorem exhausted (large : (Clock.stepCap cap).toInt < payload.2.2.1.toInt ∨
    (Clock.contractCap cap).toInt < payload.2.2.2.toInt) :
    entry l p d bytes target json emit trust cap limit ≠ .inr payload := by
  intro ok
  have paid := reportedCost ok
  unfold Clock.Bounded at paid
  omega

end ExportVM
