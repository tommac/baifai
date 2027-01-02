/- Ordered module identities on the member-checked compiler. Calls that
   construct identities and enumerate map keys remain explicit parameters. -/
namespace MemberCheck
abbrev Table := Octets → Option Decl
abbrev Module := String × List Entry × Table × (String → Option Octets) × List (Octets × Octets)
abbrev Check := Sum String Unit
abbrev Row := Sum Check Unit
abbrev Group := List Decl × Bool
abbrev Single := List Entry → Decl → Octets
abbrev Digest := List Entry → List Decl → List Octets
abbrev Keys := Table → List Octets

def members (n : Decl) := n.2.2.2.2.2.2.1

def scan (nodes : Table) (group : List Octets) (key : Octets)
    (j : W) (state : Group) : Sum Row Group :=
  let id := observed_ir_bytes_u group j
  match nodes id with
  | none => .inl (.inl (.inl "E_NODE_HASH_MISMATCH: missing SCC sibling"))
  | some sibling =>
    if members sibling == group then .inr (state.1 ++ [sibling], state.2 || id == key)
    else .inl (.inl (.inl "E_NODE_HASH_MISMATCH: inconsistent scc_members"))

def finish (hash : List Decl → List Octets) (group : List Octets) (_ : W) (state : Group) : Row :=
  if hash state.1 == group then
    if state.2 then .inr ()
    else .inl (.inl "E_NODE_HASH_MISMATCH: node missing from scc_members")
  else .inl (.inl "E_NODE_HASH_MISMATCH: SCC digest mismatch")

def row (single : Decl → Octets) (hash : List Decl → List Octets) (nodes : Table)
    (key : Octets) : Row :=
  match nodes key with
  | none => .inl (.inl "E_NODE_HASH_MISMATCH: missing node")
  | some decl =>
    let group := members decl
    if sizeW group == 0 then
      if single decl == key then .inr ()
      else .inl (.inl "E_NODE_HASH_MISMATCH: standalone node hash mismatch")
    else if (2 : W).sle (sizeW group) then
      required (sizeW group) (scan nodes group key) (finish hash group) 0 ([],false)
    else .inl (.inl "E_NODE_HASH_MISMATCH: singleton scc_members")

def check (single : Single) (hash : Digest) (keys : Keys) (m : Module) : Check :=
  let ids := keys m.2.2.1
  required (S := Unit) (sizeW ids) (fun i _ =>
    row (single m.2.1) (hash m.2.1) m.2.2.1 (observed_ir_bytes_u ids i)) (fun _ _ => .inr ()) 0 ()

theorem exactResult (single : Single) (hash : Digest) (keys : Keys) (m : Module) :
    observed_hash_verify_module_hashes (hash_standalone_node_id := single)
      (ir_bytes_u := observed_ir_bytes_u) (hash_scc_node_ids := hash) keys m =
    check single hash keys m := by
  unfold observed_hash_verify_module_hashes check
  simp only [indexedEquation]
  rfl

theorem sizeFits (xs : List Octets) (small : xs.length < 2^63) :
    (sizeW xs).toInt = (xs.length : Int) := by
  change (BitVec.ofNat 64 xs.length).toInt = _
  exact (@BitVec.toInt_ofNat 64 xs.length).trans (Int.bmod_eq_of_le (by omega) (by omega))

theorem positionCount (n : Nat) (i : W) : (positions n i).length = n := by
  induction n generalizing i <;> simp [positions, *]

theorem positionAt (n : Nat) (i : W) (k : Nat) (h : k < (positions n i).length)
    (room : i.toNat + n < 2^63) : ((positions n i)[k]).toNat = i.toNat + k := by
  induction n generalizing i k with
  | zero => simp [positions] at h
  | succ n ih =>
    have step : (i+1).toNat = i.toNat + 1 := by
      rw [BitVec.toNat_add, show (1 : W).toNat = 1 by decide, Nat.mod_eq_of_lt (by omega)]
    cases k with
    | zero => simp [positions]
    | succ k =>
      simp only [positions,List.getElem_cons_succ]
      rw [ih _ _ _ (by omega),step]
      omega

theorem visit (xs : List Octets) (small : xs.length < 2^63) :
    (positions (steps 0 (sizeW xs)) 0).map (observed_ir_bytes_u xs) = xs := by
  have count : steps 0 (sizeW xs) = xs.length := by
    rw [steps,sizeFits xs small,show (0 : W).toInt = 0 by decide]
    omega
  rw [count]
  apply List.ext_getElem
  · simp [positionCount]
  intro k h h'
  rw [List.getElem_map]
  let j := (positions xs.length (0 : W))[k]'(by rw [positionCount]; exact h')
  have idx : j.toNat = k := by
    unfold j
    rw [positionAt _ _ _ _ (by simpa using small)]
    simp
  have js : j.toInt = (k : Int) := by
    rw [BitVec.toInt_eq_toNat_of_msb,idx]
    rw [BitVec.msb_eq_decide,idx]; simp; omega
  change observed_ir_bytes_u xs j = _
  simp [observed_ir_bytes_u,readAt,js,idx,h', show ¬(k : Int) < 0 by omega]

-- The logical relation pairs each listed identity with its actual table
-- entry in list order. It is independent of registers and accumulators.
def Resolves (nodes : Table) (group : List Octets) : List Octets → List Decl → Prop
  | [], entries => entries = []
  | id :: rest, entries =>
    ∃ d ds, entries = d :: ds ∧ nodes id = some d ∧ members d = group ∧ Resolves nodes group rest ds

def Correct (single : Decl → Octets) (hash : List Decl → List Octets)
    (nodes : Table) (key : Octets) : Prop :=
  ∃ d, nodes key = some d ∧
    ((members d = [] ∧ single d = key) ∨
     (2 ≤ (members d).length ∧ key ∈ members d ∧
       ∃ ds, Resolves nodes (members d) (members d) ds ∧ hash ds = members d))

theorem scanIff (hash : List Decl → List Octets) (nodes : Table) (group : List Octets)
    (key : Octets) (js : List W) (i : W) (s : Group) :
    foldUntil (scan nodes group key) (finish hash group) js i s = .inr () ↔
      (s.2 = true ∨ key ∈ js.map (observed_ir_bytes_u group)) ∧
      ∃ ds, Resolves nodes group (js.map (observed_ir_bytes_u group)) ds ∧
        hash (s.1 ++ ds) = group := by
  induction js generalizing i s with
  | nil =>
    simp [foldUntil,finish,Resolves]
    split <;> simp_all
  | cons j js ih =>
    rw [foldUntil,List.map_cons]
    rw [scan]
    dsimp only
    cases h : nodes (observed_ir_bytes_u group j) with
    | none => simp [Resolves,h]
    | some d =>
      by_cases eq : members d = group
      · simp only [eq,beq_self_eq_true,ite_true]
        rw [ih]
        simp only [List.mem_cons,Bool.or_eq_true, beq_iff_eq, or_assoc]
        rw [eq_comm (a := observed_ir_bytes_u group j) (b := key)]
        apply and_congr_right
        intro _
        constructor
        · rintro ⟨ds,ok,hashes⟩
          exact ⟨d::ds,⟨d,ds,rfl,h,eq,ok⟩,by simpa using hashes⟩
        · rintro ⟨ds,ok,hashes⟩
          rw [Resolves] at ok
          obtain ⟨x,xs,rfl,next,_,rest⟩ := ok
          rw [h] at next
          cases next
          exact ⟨xs,rest,by simpa using hashes⟩
      · simp only [beq_iff_eq, ite_eq_right eq]
        constructor
        · intro bad; contradiction
        · rintro ⟨_,ds,ok,_⟩
          rw [Resolves] at ok
          obtain ⟨x,_,_,atX,same,_⟩ := ok
          rw [h] at atX
          cases atX
          exact (eq same).elim

theorem rowIff (single : Decl → Octets) (hash : List Decl → List Octets)
    (nodes : Table) (key : Octets)
    (fits : ∀ d, nodes key = some d → (members d).length < 2^63) :
    row single hash nodes key = .inr () ↔ Correct single hash nodes key := by
  unfold row Correct
  cases found : nodes key with
  | none => simp
  | some d =>
    simp only [Option.some.injEq]
    have small := fits d found
    have bound := sizeFits _ small
    have zero : (sizeW (members d) == 0) = true ↔ members d = [] := by
      rw [beq_iff_eq]
      constructor
      · intro h
        rw [h, show (0 : W).toInt = 0 by decide] at bound
        exact List.length_eq_zero_iff.mp (by omega)
      · intro h
        rw [h]; rfl
    have two : (2 : W).sle (sizeW (members d)) = true ↔ 2 ≤ (members d).length := by
      rw [BitVec.sle_eq_decide,decide_eq_true_eq,bound,show (2 : W).toInt = 2 by decide]
      omega
    split
    · rename_i empty
      have h := zero.mp empty
      simp [h]
    · rename_i nz
      have nonempty := mt zero.mpr nz
      split
      · rename_i accepted
        rw [required,scanIff,visit _ small]
        simp [nonempty,two.mp accepted]
      · rename_i tooFew
        simp [nonempty, mt two.mpr tooFew]

theorem noEarly (hash : List Decl → List Octets) (nodes : Table) (group : List Octets)
    (key : Octets) (js : List W) (i : W) (s : Group) :
    foldUntil (scan nodes group key) (finish hash group) js i s ≠ .inl (.inr ()) := by
  induction js generalizing i s with
  | nil =>
    simp only [foldUntil,finish]
    split
    · split <;> simp
    · simp
  | cons j js ih =>
    rw [foldUntil,scan]
    dsimp only
    cases nodes (observed_ir_bytes_u group j) with
    | none => simp
    | some d =>
      by_cases h : members d = group
      · simp only [beq_iff_eq,h,ite_true]
        exact ih _ _
      · simp [h]

theorem rowRefusal (single : Decl → Octets) (hash : List Decl → List Octets)
    (nodes : Table) (key : Octets) :
    row single hash nodes key ≠ .inl (.inr ()) := by
  unfold row
  split
  · simp
  · dsimp only
    split
    · split <;> simp
    · split
      · exact noEarly _ _ _ _ _ _ _
      · simp

theorem rowsIff (test : Octets → Row) (early : ∀ key, test key ≠ .inl (.inr ())) (keys : List Octets) (js : List W) (i : W) :
    foldUntil (fun j (_ : Unit) => test (observed_ir_bytes_u keys j))
      (fun _ _ => .inr ()) js i () = .inr () ↔
      ∀ key ∈ js.map (observed_ir_bytes_u keys), test key = .inr () := by
  induction js generalizing i with
  | nil => simp [foldUntil]
  | cons j js ih =>
    rw [foldUntil,List.map_cons,List.forall_mem_cons]
    cases h : test (observed_ir_bytes_u keys j) with
    | inr u => exact (ih (j+1)).trans (by simp)
    | inl err =>
      cases err with
      | inl message => simp
      | inr u => exact (early _ h).elim

-- The map interface must enumerate its domain, and list sizes must fit the
-- signed width of BAIFAI indices. No ordering or uniqueness of keys is needed.
def Enumerates (keys : Keys) (nodes : Table) :=
  ∀ id, id ∈ keys nodes ↔ ∃ d, nodes id = some d

def Fits (keys : Keys) (nodes : Table) :=
  (keys nodes).length < 2^63 ∧ ∀ id d, nodes id = some d → (members d).length < 2^63

theorem identities (single : Single) (hash : Digest) (keys : Keys) (m : Module)
    (fits : Fits keys m.2.2.1) (domain : Enumerates keys m.2.2.1) :
    observed_hash_verify_module_hashes (hash_standalone_node_id := single)
      (ir_bytes_u := observed_ir_bytes_u) (hash_scc_node_ids := hash) keys m = .inr () ↔
    ∀ id d, m.2.2.1 id = some d →
      Correct (single m.2.1) (hash m.2.1) m.2.2.1 id := by
  rw [exactResult,check,required]
  rw [rowsIff _ (rowRefusal _ _ _), visit _ fits.1]
  constructor
  · intro all id d present
    exact (rowIff _ _ _ _ (fits.2 id)).mp (all id ((domain id).mpr ⟨d,present⟩))
  · intro all id mem
    obtain ⟨d,h⟩ := (domain id).mp mem
    exact (rowIff _ _ _ _ (fits.2 id)).mpr (all id d h)

theorem membership (single : Single) (hash : Digest) (keys : Keys) (m : Module)
    (fits : Fits keys m.2.2.1) (domain : Enumerates keys m.2.2.1)
    (ok : observed_hash_verify_module_hashes (hash_standalone_node_id := single)
      (ir_bytes_u := observed_ir_bytes_u) (hash_scc_node_ids := hash) keys m = .inr ())
    (id : Octets) (d : Decl) (present : m.2.2.1 id = some d) (grouped : members d ≠ []) :
    id ∈ members d := by
  obtain ⟨d',hd,rule⟩ := (identities single hash keys m fits domain).mp ok id d present
  rw [present] at hd
  cases hd
  exact (rule.resolve_left (fun h => grouped h.1)).2.1

-- The binary reader may return early on an error. The following inversion
-- rules show that no earlier directory or section can report success.
theorem reachedFinish {S R : Type} {advance : W → S → Sum R S} {finish : W → S → R}
    {stop i : W} {s : S} {v : R}
    (ok : required stop advance finish i s = v)
    (early : ∀ j t, advance j t ≠ .inl v) : ∃ j t, finish j t = v := by
  unfold required at ok
  generalize positions _ _ = js at ok
  induction js generalizing i s with
  | nil => exact ⟨i,s,ok⟩
  | cons j js ih =>
    rw [foldUntil] at ok
    cases z : advance j s with
    | inl r =>
      rw [z] at ok
      exact (early j s (by rw [z]; exact congrArg Sum.inl ok)).elim
    | inr t =>
      rw [z] at ok
      exact ih ok

theorem afterMany {R : Type} {fail : String → R} {read : Read W} {n i : W}
    {finish : List W → W → R} {v : R} (ok : many fail read n i finish = v)
    (early : ∀ e, fail e ≠ v) : ∃ a j, finish a j = v := by
  unfold many at ok
  obtain ⟨_,⟨a,j⟩,out⟩ := reachedFinish ok (by
    intro _ s
    split
    · exact fun h => early _ (Sum.inl.inj h)
    · simp)
  exact ⟨a,j,out⟩

theorem afterBlobs {R : Type} {fail : String → R} {read : Read Octets} {n i : W}
    {finish : List Octets → W → R} {v : R} (ok : manyBlobs fail read n i finish = v)
    (early : ∀ e, fail e ≠ v) : ∃ a j, finish a j = v := by
  unfold manyBlobs at ok
  obtain ⟨_,⟨a,j⟩,out⟩ := reachedFinish ok (by
    intro _ s
    split
    · exact fun h => early _ (Sum.inl.inj h)
    · simp)
  exact ⟨a,j,out⟩

theorem refused {T : Type} {e : String} {m : Decoded} :
    (Sum.inl (.inl e) : Sum Outcome T) ≠ .inl (.inr m) := by simp

theorem typesCannotAccept (env : Readers) (p : Octets) (m : Decoded) (j : W) (s : TypeState) :
    typeRow env p j s ≠ .inl (.inr m) := by
  intro ok
  unfold typeRow at ok
  dsimp only at ok
  repeat' first | contradiction | exact refused ok | split at ok
  all_goals
    obtain ⟨_,_,impossible⟩ := afterMany ok (by simp)
    contradiction

theorem nodesCannotAccept (env : Readers) (p : Octets) (refs : List W)
    (names : List String) (blobs : List Octets) (m : Decoded) (j : W) (s : _root_.Table) :
    nodeRow env p refs names blobs j s ≠ .inl (.inr m) := by
  intro ok
  unfold nodeRow at ok
  dsimp only [badNode] at ok
  repeat' first | contradiction | exact refused ok | split at ok
  obtain ⟨_,_,args⟩ := afterMany ok (by simp)
  repeat' first | contradiction | exact refused args | split at args
  obtain ⟨_,_,deps⟩ := afterBlobs args (by simp)
  repeat' first | contradiction | exact refused deps | split at deps

theorem directoryChecked (env : Readers) (p : Octets) (len flags : W) (name : String)
    (types : Pool) (names : List String) (nodes : _root_.Table) (m : Decoded)
    (ok : directory env p len flags name types names nodes = .inr m) :
    env.hash_verify_module_hashes m = .inr () := by
  unfold directory at ok
  split at ok
  · contradiction
  obtain ⟨_,s,out⟩ := reachedFinish ok (by
    intro j t h
    unfold aliasRow at h
    dsimp only at h
    repeat' first | contradiction | exact refused h | split at h)
  have checked : ∀ q, finalize env len flags name types nodes s.1 q = .inr m →
      env.hash_verify_module_hashes m = .inr () := by
    intro q h
    unfold finalize at h
    dsimp only at h
    repeat' first | contradiction | exact refused h | split at h
    rename_i passed
    rw [← Sum.inr.inj h]
    exact passed
  dsimp only at out
  split at out
  · split at out
    · contradiction
    obtain ⟨_,q,result⟩ := reachedFinish out (by
      intro j t h
      unfold certRow at h
      dsimp only at h
      repeat' first | contradiction | exact refused h | split at h)
    exact checked _ result
  · exact checked _ out

theorem contentsChecked (env : Readers) (p : Octets) (len flags : W) (m : Decoded)
    (ok : contents env p len flags = .inr m) :
    env.hash_verify_module_hashes m = .inr () := by
  unfold contents at ok
  dsimp only at ok
  repeat' first | contradiction | split at ok
  obtain ⟨_,ts,types⟩ := reachedFinish ok (typesCannotAccept _ _ _)
  split at types
  · contradiction
  unfold manyNames at types
  obtain ⟨_,ns,names⟩ := reachedFinish types (by intro j t h; split at h <;> first | contradiction | exact refused h)
  dsimp only at names
  split at names
  · contradiction
  obtain ⟨_,_,blobs⟩ := afterBlobs names (by simp)
  split at blobs
  · contradiction
  obtain ⟨_,nodes,done⟩ := reachedFinish blobs (nodesCannotAccept _ _ _ _ _ _)
  exact directoryChecked _ _ _ _ _ _ _ _ _ done

theorem decoderChecked (env : Readers) (src : Octets) (m : Decoded)
    (ok : observedModule env src = .inr m) : env.hash_verify_module_hashes m = .inr () := by
  rw [moduleResult] at ok
  unfold readModule at ok
  dsimp only at ok
  repeat' first | contradiction | split at ok
  exact contentsChecked _ _ _ _ _ ok

-- No supplied success predicate on a reader. Every success of the actual
-- projection must have passed the identity check on precisely that module.
def load (env : Readers) (single : Single) (hash : Digest) (keys : Keys) :=
  observedModule {env with
    bf_decode_mocks := observedMocks env
    hash_verify_module_hashes := observed_hash_verify_module_hashes (hash_standalone_node_id := single)
      (ir_bytes_u := observed_ir_bytes_u) (hash_scc_node_ids := hash) keys}

def ValidIdentities (single : Single) (hash : Digest) (keys : Keys) (m : Decoded) :=
  Fits keys m.2.2.1 → Enumerates keys m.2.2.1 →
    ∀ id d, m.2.2.1 id = some d → Correct (single m.2.1) (hash m.2.1) m.2.2.1 id

variable {env : Readers} {single : Single} {hash : Digest} {keys : Keys} {src : Octets}

theorem decode (m : Decoded) (ok : load env single hash keys src = .inr m) :
    ValidIdentities single hash keys m := by
  intro fits domain
  apply (identities single hash keys m fits domain).mp
  unfold load at ok
  exact decoderChecked _ _ _ ok

theorem roundtrip (encode : Decoded → Octets) (result : Octets)
    (ok : observed_selfhost_roundtrip_bf (bf_encode_module := encode) (bf_decode_module := load env single hash keys) src = .inr result) :
    ∃ m, load env single hash keys src = .inr m ∧ result = encode m ∧ ValidIdentities single hash keys m := by
  rw [result_selfhost_roundtrip_bf] at ok
  unfold required_selfhost_roundtrip_bf at ok
  split at ok
  · contradiction
  · rename_i m parsed
    exact ⟨m,parsed,(Sum.inr.inj ok).symm,decode m parsed⟩

theorem checked (checker : Decoded → Sum String String) (result : String)
    (ok : observed_selfhost_check_bf (bf_decode_module := load env single hash keys) (check_check_module := checker) src = .inr result) :
    ∃ m, load env single hash keys src = .inr m ∧ checker m = .inr result ∧ ValidIdentities single hash keys m := by
  rw [result_selfhost_check_bf] at ok
  unfold required_selfhost_check_bf at ok
  split at ok
  · contradiction
  · rename_i m parsed
    exact ⟨m,parsed,ok,decode m parsed⟩

abbrev Reports := List (String × Bool × W × W × String)

theorem tested (checker : Decoded → Sum String String) (tests : Decoded → Bool → W → Reports)
    (b : Bool) (count : W) (result : Reports)
    (ok : observed_selfhost_run_bf_tests (bf_decode_module := load env single hash keys)
      (check_check_module := checker) (vm_run_tests := tests) src b count = .inr result) :
    ∃ m id, load env single hash keys src = .inr m ∧ checker m = .inr id ∧
      result = tests m b count ∧ ValidIdentities single hash keys m := by
  rw [result_selfhost_run_bf_tests] at ok
  unfold required_selfhost_run_bf_tests at ok
  dsimp only at ok
  split at ok
  · contradiction
  · rename_i m parsed
    split at ok
    · contradiction
    · rename_i id accepted
      exact ⟨m,id,parsed,accepted,(Sum.inr.inj ok).symm,decode m parsed⟩

end MemberCheck
