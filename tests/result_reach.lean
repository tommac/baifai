/- A separate path specification for the guarded compiler's queue search.
   All vertices are signed i64 values. A path has to start and end at
   real vertices. Invalid targets and excluded edges never enter a path. -/
namespace ReachProof
set_option autoImplicit false
set_option maxRecDepth 4096

abbrev Br := W × List (W × W)
abbrev Term := W × (W × W) × List Br × String
abbrev Inst := W × W × W × W × W × String × Octets × W × String × Octets × List (W × W)
abbrev Block := List W × Bool × Option (W × W) × Option (W × W) × List Inst × Term

def writeAt {α : Type} (xs : List α) (i : W) (value : α) : Option (List α) :=
  if i.toInt < 0 || i.toNat >= xs.length then none else some (xs.set i.toNat value)

-- HELPERS

structure Graph where
  n : W
  edges : W → List Br
  excluded : W → W → Bool
  src : W
  dst : W

def Vertex (n v : W) := 0 ≤ v.toInt ∧ v.toInt < n.toInt

def Link (g : Graph) (u v : W) :=
  Vertex g.n v ∧ g.excluded u v = false ∧ ∃ a, (v,a) ∈ g.edges u

inductive Path (g : Graph) : W → Prop
  | here : Vertex g.n g.src → Path g g.src
  | next {u v} : Path g u → Link g u v → Path g v

def Answer (g : Graph) (result : Option Bool) :=
  (result = some true ∧ Path g g.dst) ∨ (result = some false ∧ ¬ Path g g.dst)

variable {g : Graph} {u v w n : W}

theorem pathBounds (p : Path g v) : Vertex g.n g.src ∧ Vertex g.n v := by
  induction p with
  | here h => exact ⟨h,h⟩
  | next _ edge ih => exact ⟨ih.1,edge.1⟩

def inRange (n v : W) := (0 : W).sle v && v.slt n

theorem bounds : inRange n v = true ↔ Vertex n v := by
  simp [inRange, Vertex, BitVec.slt_eq_decide, BitVec.sle_eq_decide]

theorem positive (ok : 0 ≤ v.toInt) : v.toInt = v.toNat := by
  have hi := v.isLt
  rw [BitVec.toInt_eq_msb_cond] at ok ⊢
  split at ok <;> simp_all <;> omega

theorem size {α : Type} {xs : List α} (h : xs.length < 2^63) :
    (sizeW xs).toInt = xs.length := by
  have eq : (sizeW xs).toNat = xs.length := by
    rw [sizeW,BitVec.toNat_ofNat,Nat.mod_eq_of_lt (by omega)]
  rw [BitVec.toInt_eq_toNat_of_lt (by rw [eq];omega),eq]

def indices (n : W) := positions (steps 0 n) 0

theorem positionAt {i : W} {k j : Nat} (room : i.toInt + k ≤ n.toInt)
    (ok : j < k) : ∃ v, (positions k i)[j]? = some v ∧ v.toInt = i.toInt + j := by
  induction k generalizing i j with
  | zero => omega
  | succ k ih =>
    cases j with
    | zero => exact ⟨i,rfl,by simp⟩
    | succ j =>
      have inc := advancement n i (by omega)
      obtain ⟨t,h,e⟩ := ih (i := i+1) (j := j) (by omega) (by omega)
      exact ⟨t,h,by omega⟩

theorem positionLength (k : Nat) (i : W) : (positions k i).length = k := by
  induction k generalizing i <;> simp [positions, *]

theorem indexAt (h : Vertex n v) : (indices n)[v.toNat]? = some v := by
  have zero : (0 : W).toInt = 0 := by decide
  have := positive h.1
  obtain ⟨t,e,f⟩ := positionAt (n := n) (i := 0) (k := steps 0 n) (j := v.toNat)
    (by unfold Vertex at h; unfold steps; omega) (by unfold Vertex at h; unfold steps; omega)
  unfold indices
  rw [e, BitVec.toInt_inj.mp (show t.toInt = v.toInt by omega)]

theorem memIndex : v ∈ indices n ↔ Vertex n v := by
  refine ⟨?_,fun h => List.mem_of_getElem? (indexAt h)⟩
  intro h
  obtain ⟨j,ok,e⟩ := List.mem_iff_getElem.mp h
  unfold indices at ok e
  have found := (List.getElem?_eq_getElem ok).trans (congrArg some e)
  rw [positionLength] at ok
  have zero : (0 : W).toInt = 0 := by decide
  obtain ⟨t,s,m⟩ := positionAt (n := n) (i := 0) (by unfold steps at ok ⊢; omega) ok
  rw [found] at s
  cases Option.some.inj s
  unfold Vertex
  unfold steps at ok
  omega

def get {α : Type} (d : α) (xs : List α) (i : W) :=
  match readAt xs i with | none => d | some v => v

def setBit (xs : List Bool) (i : W) (v : Bool) :=
  match writeAt xs i v with | none => xs | some ys => ys

theorem getMember {α : Type} {xs : List α} {d : α} {i : W} (fit : xs.length < 2^63)
    (atIndex : i ∈ indices (sizeW xs)) : get d xs i ∈ xs := by
  have hi := memIndex.mp atIndex
  have same := positive hi.1
  have : i.toNat < xs.length := by unfold Vertex at hi; rw [size fit] at hi; omega
  unfold get readAt
  rw [ite_eq_right (Int.not_lt.mpr hi.1),List.getElem?_eq_getElem this]
  exact List.getElem_mem _

theorem allMembers {α : Type} {xs : List α} (d : α) (fit : xs.length < 2^63)
    {x : α} (mem : x ∈ xs) : ∃ i ∈ indices (sizeW xs), get d xs i = x := by
  obtain ⟨j,h,eq⟩ := List.mem_iff_getElem.mp mem
  let i := BitVec.ofNat 64 j
  have n : i.toNat = j := by
    unfold i
    rw [BitVec.toNat_ofNat,Nat.mod_eq_of_lt (by omega)]
  have hi : i.toInt = j := by rw [BitVec.toInt_eq_toNat_of_lt (by rw [n]; omega),n]
  refine ⟨i,memIndex.mpr (by unfold Vertex; rw [hi,size fit];omega),?_⟩
  unfold get readAt
  rw [ite_eq_right (by omega),n,List.getElem?_eq_getElem h]
  exact eq

structure Queue (g : Graph) (q : QueueState) : Prop where
  src : g.src ∈ q.1
  noDst : g.dst ∉ q.1
  paths : ∀ v ∈ q.1, Path g v
  once : q.1.Nodup
  full : (q.2.length : Int) = g.n.toInt
  marked : ∀ v, Vertex g.n v → (get false q.2 v = true ↔ v ∈ q.1)

variable {q t : QueueState}

theorem capacity (inv : Queue g q) : (sizeW q.1).toInt = q.1.length ∧
    (q.1.length : Int) ≤ g.n.toInt := by
  have all : q.1 ⊆ indices g.n := fun v h => memIndex.mpr (pathBounds (inv.paths v h)).2
  have len := inv.once.length_le_of_subset all
  rw [indices,positionLength,steps] at len
  have sign := inv.full
  have lim := g.n.toInt_lt
  have zero : (0 : W).toInt = 0 := by decide
  exact ⟨size (by omega),by omega⟩

def seed (g : Graph) : QueueState :=
  ([g.src],(indices g.n).map fun j => j == g.src)

theorem seeded (start : Vertex g.n g.src) (diff : g.src ≠ g.dst) : Queue g (seed g) := by
  refine ⟨by simp [seed],by simp [seed,Ne.symm diff],?_,by simp [seed],?_,?_⟩
  · intro v mem
    simp [seed] at mem
    exact mem ▸ Path.here start
  · simp only [seed,List.length_map,indices,positionLength,steps]
    have zero : (0 : W).toInt = 0 := by decide
    unfold Vertex at start
    omega
  · intro v valid
    unfold seed
    dsimp only
    unfold get readAt
    rw [ite_eq_right (Int.not_lt.mpr valid.1),List.getElem?_map,indexAt valid]
    simp

theorem mark {xs : List Bool} (len : (xs.length : Int) = n.toInt)
    (vok : Vertex n v) (wok : Vertex n w) :
    get false (setBit xs v true) w = true ↔ get false xs w = true ∨ w = v := by
  have idx : v.toNat < xs.length := by
    have := positive vok.1
    unfold Vertex at vok
    omega
  have nonneg := Int.not_lt.mpr vok.1
  have nw := Int.not_lt.mpr wok.1
  simp only [get,setBit,writeAt,readAt,nonneg,nw,Nat.not_le.mpr idx,decide_false,
    Bool.false_or, Bool.false_eq_true, ↓reduceIte,List.getElem?_set,ite_eq_left idx]
  by_cases h : v.toNat = w.toNat
  · simp [BitVec.toNat_inj.mp h]
  · simp [h,show w ≠ v by intro eq; apply h; rw [eq]]

theorem add (inv : Queue g q) (pv : Path g v) (diff : v ≠ g.dst) (new : get false q.2 v = false) :
    Queue g (q.1 ++ [v],setBit q.2 v true) := by
  have vok := (pathBounds pv).2
  have fresh : v ∉ q.1 := fun mem => by
    have := (inv.marked v vok).mpr mem
    simp [new] at this
  refine ⟨by simp [inv.src],by simp [inv.noDst,Ne.symm diff],?_,?_,?_,?_⟩
  · intro w mem
    simp only [List.mem_append,List.mem_singleton] at mem
    rcases mem with m | rfl
    · exact inv.paths _ m
    · exact pv
  · simp [List.nodup_append,inv.once]
    intro x hx ex
    exact fresh (ex ▸ hx)
  · unfold setBit writeAt
    dsimp only
    split
    · exact inv.full
    · rename_i ys h
      split at h
      · contradiction
      · cases h; simpa using inv.full
  · intro w valid
    simp only [mark inv.full vok valid,inv.marked w valid,List.mem_append,List.mem_singleton]

def allow (g : Graph) (u v : W) := inRange g.n v && !(g.excluded u v)

abbrev Result := Sum (Option Bool) QueueState

def takeEdge (g : Graph) (u j : W) (s : QueueState) : Sum Result QueueState :=
  let v := (get ((0,[]) : Br) (g.edges u) j).1
  if allow g u v then
    if v == g.dst then .inl (.inl (some true))
    else
      let visited := get false s.2 v
      .inr ((if visited then s.1 else s.1 ++ [v]),
            (if visited then s.2 else setBit s.2 v true))
  else .inr s

def scan (g : Graph) (u : W) :=
  foldUntil (takeEdge g u) (fun _ s => .inr s)

def extendsQ (s t : QueueState) := ∃ tail, t.1 = s.1 ++ tail

theorem extendsQ.refl (s : QueueState) : extendsQ s s := ⟨[],by simp⟩

theorem extendsQ.trans {q r s : QueueState} (a : extendsQ q r) (b : extendsQ r s) :
    extendsQ q s := by
  obtain ⟨xs,hx⟩ := a
  obtain ⟨ys,hy⟩ := b
  exact ⟨xs ++ ys,by rw [hy,hx,List.append_assoc]⟩

theorem extendsQ.keeps (e : extendsQ q t) (old : v ∈ q.1) : v ∈ t.1 := by
  obtain ⟨xs,r⟩ := e
  rw [r]
  exact List.mem_append_left _ old

def Success (g : Graph) (q : QueueState) (out : Result) (found : QueueState → Prop) : Prop :=
  match out with
  | .inl result => result = some true ∧ Path g g.dst
  | .inr t => Queue g t ∧ extendsQ q t ∧ found t

def target (g : Graph) (u j : W) := (get ((0,[]) : Br) (g.edges u) j).1

def Fits (g : Graph) := ∀ u, Vertex g.n u → (g.edges u).length < 2^63

theorem scanOK (fit : Fits g) (path : Path g u) (js : List W)
    (valid : js ⊆ indices (sizeW (g.edges u))) (i : W) (inv : Queue g q) :
    Success g q (scan g u js i q)
      (fun t => ∀ j ∈ js, allow g u (target g u j) = true → target g u j ∈ t.1) := by
  induction js generalizing i q with
  | nil => exact ⟨inv, extendsQ.refl _, by simp⟩
  | cons j js ih =>
    have more : js ⊆ indices (sizeW (g.edges u)) := fun _ m => valid (List.mem_cons_of_mem _ m)
    have current := valid (List.mem_cons_self)
    have member := getMember (d := ((0,[]) : Br)) (fit u (pathBounds path).2) current
    let v := target g u j
    have later (s : QueueState) (inv' : Queue g s) (ext : extendsQ q s)
        (seen : allow g u v = true → v ∈ s.1) :
        Success g q (scan g u js (j+1) s)
          (fun t => ∀ k ∈ j::js, allow g u (target g u k) = true → target g u k ∈ t.1) := by
      have sub := ih more (j+1) inv'
      cases h : scan g u js (j+1) s with
      | inl r => rw [h] at sub; exact sub
      | inr t =>
        rw [h] at sub
        obtain ⟨ok,ext',all⟩ := sub
        refine ⟨ok,ext.trans ext',?_⟩
        intro k m good
        rcases List.mem_cons.mp m with rfl | rest
        · exact ext'.keeps (seen good)
        · exact all k rest good
    unfold scan
    rw [foldUntil]
    unfold takeEdge
    dsimp only
    by_cases ok : allow g u v = true
    · have link : Link g u v := by
        simp [allow,bounds] at ok
        exact ⟨ok.1,ok.2,_,member⟩
      have pv := Path.next path link
      have ha : allow g u (get ((0,[]) : Br) (g.edges u) j).1 = true := ok
      rw [ite_eq_left ha]
      by_cases hit : (get ((0,[]) : Br) (g.edges u) j).1 = g.dst
      · rw [ite_eq_left (beq_iff_eq.mpr hit)]
        exact ⟨rfl,(show v = g.dst from hit) ▸ pv⟩
      · rw [ite_eq_right (mt beq_iff_eq.mp hit)]
        cases seen : get false q.2 v with
        | true =>
          simp only [show get false q.2 (get ((0,[]) : Br) (g.edges u) j).1 = true from seen,↓reduceIte]
          exact later q inv (.refl _) (fun _ => (inv.marked v link.1).mp seen)
        | false =>
          simp only [show get false q.2 (get ((0,[]) : Br) (g.edges u) j).1 = false from seen,
            Bool.false_eq_true,↓reduceIte]
          exact later _ (add inv pv hit seen) ⟨[v],rfl⟩ (fun _ => by simp; exact Or.inr rfl)
    · have ha : ¬allow g u (get ((0,[]) : Br) (g.edges u) j).1 = true := ok
      rw [ite_eq_right ha]
      exact later q inv (.refl _) (fun h => False.elim (ok h))


def expand (g : Graph) (i : W) (s : QueueState) : Result :=
  let u := get 0 s.1 i
  scan g u (indices (sizeW (g.edges u))) 0 s

def Closed (g : Graph) (i : W) (q : QueueState) :=
  ∀ (k : Nat), (k : Int) < i.toInt → ∀ u, q.1[k]? = some u → ∀ v, Link g u v → v ∈ q.1

theorem exhausted {i : W} (inv : Queue g q) (closed : Closed g i q)
    (endAt : (q.1.length : Int) ≤ i.toInt) : ¬ Path g g.dst := by
  have contains (v : W) (p : Path g v) : v ∈ q.1 := by
    induction p with
    | here => exact inv.src
    | next _ e ih =>
      obtain ⟨k,hk⟩ := List.mem_iff_getElem?.mp ih
      have hk' := (List.getElem?_eq_some_iff.mp hk).choose
      exact closed k (by omega) _ hk _ e
  exact fun p => inv.noDst (contains _ p)

theorem expandOK {i : W} (fit : Fits g) (inv : Queue g q)
    (lo : 0 ≤ i.toInt) (hi : i.toInt < q.1.length) :
    Success g q (expand g i q) (fun t => ∀ v, Link g (get 0 q.1 i) v → v ∈ t.1) := by
  let u := get 0 q.1 i
  have mem : u ∈ q.1 := by
    unfold u get readAt
    have atI : i.toNat < q.1.length := by have := positive lo; omega
    rw [ite_eq_right (Int.not_lt.mpr lo),List.getElem?_eq_getElem atI]
    exact List.getElem_mem _
  have path := inv.paths u mem
  have ok := scanOK fit path _ (fun _ h => h) 0 inv
  change Success g q (expand g i q) _ at ok
  cases h : expand g i q with
  | inl r => rw [h] at ok; exact ok
  | inr t =>
    rw [h] at ok
    obtain ⟨valid,ext,found⟩ := ok
    refine ⟨valid,ext,?_⟩
    intro v link
    obtain ⟨validV,enabled,a,member⟩ := link
    obtain ⟨j,hj,hread⟩ := allMembers ((0,[]) : Br) (fit u (pathBounds path).2) member
    have hit : target g u j = v := by unfold target; rw [hread]
    have eligible : allow g u (target g u j) = true := by
      rw [hit]
      change g.excluded u v = false at enabled
      simp [allow,bounds,validV,enabled]
    exact hit ▸ found j hj eligible

theorem moreClosed {i : W} (inv : Queue g q) (closed : Closed g i q)
    (lo : 0 ≤ i.toInt) (hi : i.toInt < q.1.length) (extension : extendsQ q t)
    (scanned : ∀ v, Link g (get 0 q.1 i) v → v ∈ t.1) : Closed g (i+1) t := by
  have cap := (capacity inv).2
  have next := advancement g.n i (by omega)
  have exactI := positive lo
  intro k earlier u entry v link
  have line : q.1[k]? = some u := by
    obtain ⟨suffix,eq⟩ := extension
    rw [eq,List.getElem?_append_left (by omega)] at entry
    exact entry
  by_cases old : (k : Int) < i.toInt
  · exact extension.keeps (closed k old _ line _ link)
  have matchI : get 0 q.1 i = u := by
    unfold get readAt
    rw [ite_eq_right (Int.not_lt.mpr lo),show i.toNat = k by omega,line]
  rw [matchI] at scanned
  exact scanned v link

def miss (_ : W) (_ : QueueState) : Option Bool := some false

theorem searchOK (fit : Fits g) (k : Nat) (i : W) (inv : Queue g q) (closed : Closed g i q)
    (lo : 0 ≤ i.toInt) (hi : i.toInt + k = g.n.toInt) :
    Answer g (queueRun (expand g) miss k i q) := by
  induction k generalizing i q with
  | zero =>
    obtain ⟨len,cap⟩ := capacity inv
    rw [queueRun,BitVec.sle_eq_decide,decide_eq_true (by omega)]
    exact Or.inr ⟨rfl,exhausted inv closed (by omega)⟩
  | succ k ih =>
    obtain ⟨len,cap⟩ := capacity inv
    rw [queueRun,BitVec.sle_eq_decide]
    split
    · rename_i done
      exact Or.inr ⟨rfl,exhausted inv closed (by rw [len] at done; exact of_decide_eq_true done)⟩
    · rename_i more
      have room : i.toInt < q.1.length := by simp [len] at more; exact more
      have outcome := expandOK fit inv lo room
      cases h : expand g i q with
      | inl r => rw [h] at outcome; exact Or.inl outcome
      | inr t =>
        rw [h] at outcome
        obtain ⟨after,ext,done⟩ := outcome
        have next := advancement g.n i (by omega)
        exact ih (i+1) after (moreClosed inv closed lo room ext done) (by omega) (by omega)

def marks (g : Graph) (j : W) (seen : List Bool) : Sum (Option Bool) (List Bool) :=
  .inr (seen ++ [j == g.src])

def start (g : Graph) (_ : W) (marked : List Bool) : Option Bool :=
  breadth g.n (expand g) miss 0 ([g.src],marked)

theorem initialFold (g : Graph) (js : List W) (i : W) (seen : List Bool) :
    foldUntil (marks g) (start g) js i seen = start g 0 (seen ++ js.map fun j => j == g.src) := by
  induction js generalizing seen i with
  | nil => simp [foldUntil,start]
  | cons j js ih =>
    rw [foldUntil]
    change foldUntil _ _ js _ (seen ++ [j == g.src]) = _
    rw [ih]
    simp

def search (g : Graph) : Option Bool :=
  if inRange g.n g.src && inRange g.n g.dst then
    if g.src == g.dst then some true else
      required g.n (marks g) (start g) 0 []
  else some false

theorem sound (g : Graph) (fit : Fits g) : Answer g (search g) := by
  unfold search
  split
  · rename_i admitted
    simp [bounds] at admitted
    split
    · rename_i eq
      have same := beq_iff_eq.mp eq
      exact Or.inl ⟨rfl,same ▸ Path.here admitted.1⟩
    · rename_i diff
      have ready := seeded admitted.1 (mt beq_iff_eq.mpr diff)
      rw [required,initialFold,List.nil_append,start,← queueEquation]
      have lo : (0 : W).toInt = 0 := by decide
      have positive := admitted.1.1
      have upper := admitted.1.2
      exact searchOK fit _ _ ready (by intro k h;omega) (by omega) (by unfold steps; omega)
  · rename_i refused
    refine Or.inr ⟨rfl,?_⟩
    intro p
    exact refused (by simp only [Bool.and_eq_true,bounds];exact pathBounds p)

def targets (t : Term) :=
  if (1 : W).sle t.1 && t.1.sle 3 then t.2.2.1 else []

def empty : Block := ([],false,none,none,[],0,(0,0),[],"")

def graph (blocks : List Block) (excluded : Rows) (src dst : W) : Graph where
  n := sizeW blocks
  edges := fun u => targets (get empty blocks u).2.2.2.2.2
  excluded := fun u v => get false (get [] excluded u) v
  src := src
  dst := dst

def compiler (blocks : List Block) (excluded : Rows) (src dst : W) : Option Bool :=
  observed_check_can_reach_dag sha256_word_u ir_brt_u check_term_targets check_boollist_u
    ir_set_bool_u ir_block_u ir_bool_u blocks excluded src dst

theorem helperWord : sha256_word_u = get 0 := by
  funext xs i
  unfold sha256_word_u get
  dsimp only
  cases readAt xs i <;> rfl
theorem helperBr : ir_brt_u = get (0,[]) := by
  funext xs i
  unfold ir_brt_u get
  dsimp only
  cases readAt xs i <;> rfl
theorem helperSet : ir_set_bool_u = setBit := by rfl
theorem helperBool : ir_bool_u = get false := by
  funext xs i
  unfold ir_bool_u get
  dsimp only
  cases readAt xs i <;> rfl
theorem helperRows : check_boollist_u = get [] := by
  funext xs i
  unfold check_boollist_u get
  dsimp only
  cases readAt xs i <;> rfl
theorem helperBlock : ir_block_u = get empty := by
  funext xs i
  unfold ir_block_u get
  dsimp only
  cases readAt xs i <;> rfl
theorem helperTerm : check_term_targets = targets := by rfl

theorem bridge (blocks : List Block) (excluded : Rows) (src dst : W) :
    compiler blocks excluded src dst = search (graph blocks excluded src dst) := by
  unfold compiler
  rw [result_check_can_reach_dag,helperWord,helperBr,helperTerm,helperRows,helperSet,helperBlock,helperBool]
  unfold search required_check_can_reach_dag start marks expand scan takeEdge
  simp only [required,allow,inRange,graph,indices]
  all_goals rfl

theorem graphFits (blocks : List Block) (excluded : Rows) (src dst : W)
    (sizes : ∀ block ∈ blocks, block.2.2.2.2.2.2.2.1.length < 2^63)
    (fits : blocks.length < 2^63) : Fits (graph blocks excluded src dst) := by
  intro u valid
  have hm : (get empty blocks u) ∈ blocks := getMember fits (memIndex.mpr valid)
  change (targets _).length < 2^63
  unfold targets
  split
  · exact sizes _ hm
  · decide



-- This specification mentions no queue, bit set, traversal order or bound
-- on the number of steps. A missing exclusion row or bit excludes nothing.
def Inside (code : List Block) (v : W) :=
  0 ≤ v.toInt ∧ v.toInt < code.length

def Excluded (rows : Rows) (u v : W) :=
  ∃ row, rows[u.toNat]? = some row ∧ row[v.toNat]? = some true

inductive Reach (code : List Block) (rows : Rows) (src : W) : W → Prop
  | zero : Inside code src → Reach code rows src src
  | step {u v : W} {b : Block} {args : List (W × W)} :
      Reach code rows src u →
      code[u.toNat]? = some b →
      1 ≤ b.2.2.2.2.2.1.toInt →
      b.2.2.2.2.2.1.toInt ≤ 3 →
      (v,args) ∈ b.2.2.2.2.2.2.2.1 →
      Inside code v →
      ¬ Excluded rows u v →
      Reach code rows src v

variable {code : List Block} {rows : Rows} {src dst : W}

theorem rowMeaning (rows : Rows) (pos : 0 ≤ u.toInt) (dest : 0 ≤ v.toInt) :
    get false (get [] rows u) v = false ↔ ¬ Excluded rows u v := by
  unfold get readAt Excluded
  rw [ite_eq_right (Int.not_lt.mpr pos)]
  simp only [Int.not_lt.mpr dest,↓reduceIte]
  cases e : rows[u.toNat]? with
  | none => simp
  | some row =>
    dsimp only
    cases w : row[v.toNat]? with
    | none => simp [w]
    | some bit => cases bit <;> simp [w]

theorem blockMeaning (valid : Inside code u) :
    ∃ b, code[u.toNat]? = some b ∧ get empty code u = b := by
  have ok : u.toNat < code.length := by
    have := positive valid.1
    unfold Inside at valid
    omega
  unfold get readAt
  rw [ite_eq_right (Int.not_lt.mpr valid.1),List.getElem?_eq_getElem ok]
  exact ⟨_,rfl,rfl⟩

theorem insideVertex (fits : code.length < 2^63) :
    Vertex (sizeW code) u ↔ Inside code u := by
  unfold Vertex Inside
  rw [size fits]

theorem pathMeaning (fits : code.length < 2^63) :
    Path (graph code rows src dst) v ↔ Reach code rows src v := by
  constructor
  · intro path
    induction path with
    | here ok => exact .zero ((insideVertex fits).mp ok)
    | @next u v before link ih =>
      obtain ⟨valid,usable,args,edge⟩ := link
      have first := (insideVertex fits).mp (pathBounds before).2
      obtain ⟨b,found,getB⟩ := blockMeaning first
      change (v,args) ∈ targets (get empty code u).2.2.2.2.2 at edge
      rw [getB] at edge
      unfold targets at edge
      split at edge
      · rename_i accepted
        simp only [Bool.and_eq_true,BitVec.sle_eq_decide,decide_eq_true_eq,
          show (1 : W).toInt = 1 by decide,show (3 : W).toInt = 3 by decide] at accepted
        exact .step ih found accepted.1 accepted.2 edge ((insideVertex fits).mp valid)
          ((rowMeaning rows first.1 valid.1).mp usable)
      · simp at edge
  · intro path
    induction path with
    | zero h => exact .here ((insideVertex fits).mpr h)
    | @step u v b args _ found lo hi edge valid free ih =>
      have first := (insideVertex fits).mp (pathBounds ih).2
      obtain ⟨c,hc,getC⟩ := blockMeaning first
      have same : c = b := Option.some.inj (hc.symm.trans found)
      refine .next ih ⟨(insideVertex fits).mpr valid,(rowMeaning rows first.1 valid.1).mpr free,args,?_⟩
      change (v,args) ∈ targets (get empty code u).2.2.2.2.2
      rw [getC,same]
      unfold targets
      simp only [BitVec.sle_eq_decide,show (1 : W).toInt = 1 by decide,show (3 : W).toInt = 3 by decide,
        decide_eq_true lo,decide_eq_true hi,Bool.true_and,↓reduceIte]
      exact edge

-- Total and exact on representable lists. No acyclicity assumption, nor
-- a supplied path to the result or a bound on the evolving worklist.
theorem exactReach (code : List Block) (rows : Rows) (src dst : W)
    (fits : code.length < 2^63)
    (sizes : ∀ b ∈ code, b.2.2.2.2.2.2.2.1.length < 2^63) :
    compiler code rows src dst ≠ none ∧
      (compiler code rows src dst = some true ↔ Reach code rows src dst) ∧
      (compiler code rows src dst = some false ↔ ¬ Reach code rows src dst) := by
  rw [bridge, ← pathMeaning (dst := dst) fits]
  rcases sound _ (graphFits code rows src dst sizes fits) with ⟨yes,p⟩ | ⟨no,p⟩
  · change Path _ dst at p
    simp [yes,p]
  · change ¬Path _ dst at p
    simp [no,p]


def block (tag : W) (xs : List W) : Block :=
  ([],false,none,none,[],tag,(0,0),xs.map fun x => (x,[]),"")

def sample : List Block := [block 3 [1,1,1,0,3],block 2 [0,2],empty]

theorem cycleHit : compiler sample [] 0 2 = some true := by rfl
theorem cut : compiler sample [[],[false,false,true]] 0 2 = some false := by rfl
theorem isolated : compiler [block 4 [1],empty] [] 0 1 = some false := by rfl
theorem invalid : compiler sample [] (-1) (-1) = some false := by rfl
theorem zeroStep : compiler sample [] 1 1 = some true := by rfl
theorem terminal : compiler sample [] 2 0 = some false := by rfl

end ReachProof
