/- Semantic order for the inspected guarded comparator. The two roots may
   share subtrees or use distinct handles for the same content. -/
namespace ValueOrder
set_option linter.unusedVariables false

attribute [local instance] lexOrd
abbrev Cell := W × W × String × Octets × List W × List (W × W)

-- Materialized keys at any common depth sufficient for the two subgraphs.
def Key : Nat → Type
  | 0 => Int
  | d+1 => Int × Int × Octets × List (Key d) × List (Key d × Key d)

instance keyOrd : (d : Nat) → Ord (Key d)
  | 0 => inferInstanceAs (Ord Int)
  | d+1 =>
    letI := keyOrd d
    inferInstanceAs (Ord (Int × Int × Octets × List (Key d) × List (Key d × Key d)))

instance keyLaw (d : Nat) : Std.LawfulEqOrd (Key d) := by
  induction d with
  | zero => exact inferInstanceAs (Std.LawfulEqOrd Int)
  | succ d ih =>
    exact inferInstanceAs (Std.LawfulEqOrd (Int × Int × Octets × List (Key d) × List (Key d × Key d)))

instance keyTrans (d : Nat) : Std.TransOrd (Key d) := by
  induction d with
  | zero => exact inferInstanceAs (Std.TransOrd Int)
  | succ d ih =>
    exact inferInstanceAs (Std.TransOrd (Int × Int × Octets × List (Key d) × List (Key d × Key d)))

def sign : Ordering → W
  | .lt => -1
  | .eq => 0
  | .gt => 1

theorem signZero (c : Ordering) : sign c = 0 ↔ c = .eq := by cases c <;> decide
theorem signNeg (c : Ordering) : sign c = -1 ↔ c = .lt := by cases c <;> decide

theorem signCmp {α : Type} [Ord α] [Std.LawfulEqOrd α] (x y : α) (h : x ≠ y) :
    signOf (decide (compare x y = .lt)) = sign (compare x y) := by
  have ne := mt Std.compare_eq_iff_eq.mp h
  cases eq : compare x y <;> first | rfl | contradiction

theorem wordCmp (x y : W) : orderW x y = sign (compare x.toInt y.toInt) := by
  unfold orderW
  split
  · rename_i eq
    rw [eq_of_beq eq, Std.compare_self]
    rfl
  · rename_i ne
    have neq : x.toInt ≠ y.toInt := fun h => ne (beq_iff_eq.mpr (BitVec.toInt_inj.mp h))
    simpa only [Int.compare_eq_lt,BitVec.slt_eq_decide] using signCmp _ _ neq

theorem sizeExact {α : Type} (xs : List α) (h : xs.length < 2^63) :
    (sizeW xs).toInt = xs.length := by
  have small : (sizeW xs).toNat = xs.length := by
    rw [sizeW, BitVec.toNat_ofNat, Nat.mod_eq_of_lt (by omega)]
  rw [BitVec.toInt_eq_toNat_of_lt (by omega), small]

theorem indexOfNat (i : Nat) (bound : i < 2^63) :
    (BitVec.ofNat 64 i).toInt = i ∧ (BitVec.ofNat 64 i).toNat = i := by
  have small : (BitVec.ofNat 64 i).toNat = i := by
    rw [BitVec.toNat_ofNat, Nat.mod_eq_of_lt (by omega)]
  rw [BitVec.toInt_eq_toNat_of_lt (by omega), small]
  exact ⟨rfl,rfl⟩

theorem indexRead {α : Type} {xs : List α} {i : Nat} {a : α}
    (fits : xs.length < 2^63) (hx : xs[i]? = some a) :
    readAt xs (BitVec.ofNat 64 i) = some a := by
  have h := indexOfNat i (Nat.lt_trans (List.getElem?_eq_some_iff.mp hx).choose fits)
  simp [readAt, h.1, h.2, hx]

theorem positionsCount {α : Type} (xs ys : List α)
    (fx : xs.length < 2^63) (fy : ys.length < 2^63) :
    steps 0 (if (sizeW xs).slt (sizeW ys) then sizeW xs else sizeW ys) =
      min xs.length ys.length := by
  simp only [steps, BitVec.slt_eq_decide, decide_eq_true_eq, sizeExact _ fx, sizeExact _ fy]
  split
  · rw [sizeExact _ fx,show (0 : W).toInt = 0 by rfl]; omega
  · rw [sizeExact _ fy,show (0 : W).toInt = 0 by rfl]; omega

def stepSign (o : Ordering) : Sum W Unit := nonzero (sign o)

def stepBy {X : Type} (f : Ordering → X) (o : Ordering) : Sum X Unit :=
  if o == .eq then .inr () else .inl (f o)

theorem stepAsSign (o : Ordering) : stepSign o = stepBy sign o := by cases o <;> rfl

theorem lexWalk {A B X : Type} (f : Ordering → X) [Ord B] (toB : A → B) (xs ys : List A) (start : W) (last : X)
    (inspect : W → Sum X Unit)
    (finish : last = f (compare (xs.length : Int) (ys.length : Int)))
    (per : ∀ (i : Nat) (a b : A), xs[i]? = some a → ys[i]? = some b →
      inspect (start + BitVec.ofNat 64 i) = stepBy f (compare (toB a) (toB b))) :
    foldUntil (fun i _ => inspect i) (fun _ _ => last)
        (positions (min xs.length ys.length) start) start () =
      f (compare (xs.map toB) (ys.map toB)) := by
  induction xs generalizing ys start with
  | nil =>
    cases ys with
    | nil => exact finish
    | cons b ys =>
      rw [Int.compare_eq_lt.mpr (by simp)] at finish
      exact finish
  | cons a xs ih =>
    cases ys with
    | nil =>
      rw [Int.compare_eq_gt.mpr (by simp)] at finish
      simp only [List.length_nil,Nat.min_zero,positions,foldUntil]
      exact finish
    | cons b ys =>
      have head : inspect start = stepBy f (compare (toB a) (toB b)) := by
        simpa using per 0 a b rfl rfl
      have tail : last = f (compare (xs.length : Int) (ys.length : Int)) := by
        rw [finish]
        cases h : compare (xs.length : Int) (ys.length : Int) with
        | eq => rw [Std.compare_eq_iff_eq] at h; simp [h,Std.compare_self]
        | lt => rw [Int.compare_eq_lt] at h; rw [Int.compare_eq_lt.mpr (by simp [h])]
        | gt => rw [Int.compare_eq_gt] at h; rw [Int.compare_eq_gt.mpr (by simp [h])]
      have next := ih ys (start+1) tail (by
        intro j x y hx hy
        have skip : start+1+BitVec.ofNat 64 j = start + BitVec.ofNat 64 (j+1) := by
          rw [BitVec.ofNat_add, BitVec.add_assoc, BitVec.add_comm 1]; rfl
        rw [skip]
        exact per (j+1) x y hx hy)
      simp only [List.length_cons,show min (xs.length+1) (ys.length+1) = min xs.length ys.length + 1 by omega,positions,foldUntil,head,
        List.map_cons,List.compare_cons_cons]
      cases h : compare (toB a) (toB b) with
      | lt | gt => rfl
      | eq => exact next

theorem firstLex {A B : Type} [Ord B] (toB : A → B) (xs ys : List A)
    (fx : xs.length < 2^63) (fy : ys.length < 2^63) (inspect : W → Sum W Unit)
    (per : ∀ (i : Nat) (a b : A), readAt xs (BitVec.ofNat 64 i) = some a →
      readAt ys (BitVec.ofNat 64 i) = some b → a ∈ xs → b ∈ ys →
      inspect (BitVec.ofNat 64 i) = stepSign (compare (toB a) (toB b))) :
    firstDifference (sizeW xs) (sizeW ys) inspect =
      sign (compare (xs.map toB) (ys.map toB)) := by
  unfold firstDifference required
  rw [positionsCount _ _ fx fy]
  refine lexWalk sign toB xs ys 0 _ inspect ?_ ?_
  · rw [wordCmp,sizeExact xs fx,sizeExact ys fy]
  · intro i a b ha hb
    simp only [show (0:W) + BitVec.ofNat 64 i = BitVec.ofNat 64 i by simp]
    rw [← stepAsSign]
    exact per i a b (indexRead fx ha) (indexRead fy hb)
      (List.mem_of_getElem? ha) (List.mem_of_getElem? hb)

-- Validity only concerns the storage read by the comparator. A map is
-- compared in its stored entry order. No sorting or canonicalization
-- assumption enters the ordering proof.
def Live (xs : Heap) (a : W) := 0 ≤ a.toInt ∧ a.toNat < xs.length

def Child (xs : Heap) (a c : W) := Live xs c ∧ c.toInt < a.toInt

def ids (x : Cell) := x.2.2.2.2.1
def entries (x : Cell) := x.2.2.2.2.2
def asWord (x : Cell) := x.2.1
def asBytes (x : Cell) := x.2.2.2.1
def asText (x : Cell) := encodeUtf8 x.2.2.1

structure Good (xs : Heap) (a : W) (x : Cell) : Prop where
  tag : x.1 ∈ ([0,1,2,3,4,5,6,7,8] : List W)
  bytes : x.1 = 3 → (asBytes x).length < 2^63
  text : x.1 = 4 → (asText x).length < 2^63
  variant : x.1 = 6 → ∃ i, ids x = [i]
  indices : x.1 = 5 ∨ x.1 = 6 ∨ x.1 = 7 →
    (ids x).length < 2^63 ∧ ∀ c ∈ ids x, Child xs a c
  pairs : x.1 = 8 → (entries x).length < 2^63 ∧
    ∀ t ∈ entries x, Child xs a t.1 ∧ Child xs a t.2

def Arena (xs : Heap) := ∀ i, Live xs i → Good xs i (vm_val_u xs i)

def entry {d : Nat} (key : W → Key d) (p : W × W) := (key p.1,key p.2)

abbrev Data (d : Nat) := Int × Octets × List (Key d) × List (Key d × Key d)
def fields {d : Nat} (key : W → Key d) (x : Cell) : Data d :=
  if x.1 == 1 || x.1 == 2 then ((asWord x).toInt,[],[],[]) else
  if x.1 == 3 then (0,asBytes x,[],[]) else
  if x.1 == 4 then (0,asText x,[],[]) else
  if x.1 == 5 || x.1 == 7 then (0,[],(ids x).map key,[]) else
  if x.1 == 6 then ((asWord x).toInt,[],(ids x).map key,[]) else
  if x.1 == 8 then (0,[],[],(entries x).map (entry key)) else
  (0,[],[],[])

def unfoldKey (xs : Heap) : (d : Nat) → W → Key d
  | 0, _ => (0 : Int)
  | d+1, i => ((vm_val_u xs i).1.toInt,fields (unfoldKey xs d) (vm_val_u xs i))

theorem pairCmp {A B : Type} [Ord A] [Ord B] (a c : A) (b d : B) :
    compare (a,b) (c,d) = (compare a c).then (compare b d) := by rfl

theorem keyCmp (xs : Heap) (d : Nat) (a b : W) :
    compare (unfoldKey xs (d+1) a) (unfoldKey xs (d+1) b) =
    (compare (vm_val_u xs a).1.toInt (vm_val_u xs b).1.toInt).then
      (compare (fields (unfoldKey xs d) (vm_val_u xs a))
               (fields (unfoldKey xs d) (vm_val_u xs b))) := by
  rfl

theorem natOfLive {xs : Heap} {a : W} (ha : Live xs a) : a.toInt = a.toNat := by
  have h := ha.1
  rw [BitVec.toInt_eq_toNat_cond] at h ⊢
  have lo := BitVec.isLt a
  split <;> omega

theorem childDepth {xs : Heap} {a c : W} {d : Nat} (hc : Child xs a c)
    (ha : Live xs a) (h : a.toNat < d+1) : c.toNat < d := by
  have lt := hc.2
  rw [natOfLive ha, natOfLive hc.1] at lt
  omega

theorem strictRank {xs : Heap} {a b c f : W} (hc : Child xs a c)
    (hf : Child xs b f) : (pairRank c f).slt (pairRank a b) := by
  have pc := hc.1.1
  have pf := hf.1.1
  have lc := hc.2
  have lf := hf.2
  simp only [pairRank,BitVec.slt_eq_decide,decide_eq_true_eq,show (0:W).toInt = 0 by rfl]
  split <;> split <;> split <;> split <;> omega

abbrev Assumption {d : Nat} (key : W → Key d) (xs : Heap) (a b : W) (g : Children) :=
  ∀ c f, Child xs a c → Child xs b f →
    g c f = some (sign (compare (key c) (key f)))

def elements (g : Children) (a b : W) (l r : List W) :=
  firstDifference (sizeW l) (sizeW r) fun i =>
    let c := sha256_word_u l i
    let f := sha256_word_u r i
    if c.slt a && f.slt b then attempt g c f nonzero (.inl 0) else .inr ()

def associations (g : Children) (a b : W) (l r : List (W × W)) :=
  firstDifference (sizeW l) (sizeW r) fun i =>
    let p := ir_op_u l i
    let q := ir_op_u r i
    if (p.1.slt a && p.2.slt a) && (q.1.slt b && q.2.slt b) then
      attempt g p.1 q.1 (fun k => if k != 0 then .inl k else
        attempt g p.2 q.2 nonzero (.inl 0)) (.inl 0)
    else .inr ()

theorem sltChild {xs : Heap} {a c : W} (h : Child xs a c) : c.slt a = true := by
  simpa only [BitVec.slt_eq_decide,decide_eq_true_eq] using h.2

theorem elementsExact {d : Nat} {key : W → Key d} {xs : Heap} {a b : W} {g : Children}
    (ih : Assumption key xs a b g) (l r : List W)
    (left : l.length < 2^63 ∧ ∀ c ∈ l, Child xs a c)
    (right : r.length < 2^63 ∧ ∀ f ∈ r, Child xs b f) :
    elements g a b l r = sign (compare (l.map key) (r.map key)) := by
  apply firstLex key l r left.1 right.1
  intro i c f lc rf cm fm
  have hc := left.2 c cm
  have hf := right.2 f fm
  simp only [sha256_word_u, lc, rf, sltChild hc, sltChild hf, Bool.true_and, ite_true,
             attempt, ih _ _ hc hf, stepSign]

theorem pairStep (u v : Ordering) :
    (if sign u != 0 then (Sum.inl (sign u) : Sum W Unit) else stepSign v) =
      stepSign (u.then v) := by cases u <;> rfl

theorem associationsExact {d : Nat} {key : W → Key d} {xs : Heap} {a b : W} {g : Children}
    (ih : Assumption key xs a b g) (l r : List (W × W))
    (left : l.length < 2^63 ∧ ∀ t ∈ l, Child xs a t.1 ∧ Child xs a t.2)
    (right : r.length < 2^63 ∧ ∀ t ∈ r, Child xs b t.1 ∧ Child xs b t.2) :
    associations g a b l r =
      sign (compare (l.map (entry key)) (r.map (entry key))) := by
  apply firstLex (entry key) l r left.1 right.1
  intro i p q lp rq pm qm
  obtain ⟨p1,p2⟩ := left.2 p pm
  obtain ⟨q1,q2⟩ := right.2 q qm
  simp only [ir_op_u,lp,rq,sltChild p1,sltChild p2,sltChild q1,sltChild q2,Bool.true_and,
             ite_true,attempt,ih _ _ p1 q1,ih _ _ p2 q2,entry,pairCmp]
  exact pairStep _ _

def variant (g : Children) (a b u v : W) (l r : List W) :=
  if u != v then signOf (u.slt v) else
    let c := sha256_word_u l 0
    let f := sha256_word_u r 0
    if c.slt a && f.slt b then attempt g c f id 0 else 0

theorem scalarUnequal (x y : W) (ne : (x != y) = true) :
    signOf (x.slt y) = sign (compare x.toInt y.toInt) := by
  rw [← wordCmp, orderW]
  simp [bne_iff_ne.mp ne]

theorem variantExact {d : Nat} {key : W → Key d} {xs : Heap} {a b : W} {g : Children}
    (ih : Assumption key xs a b g) (u v : W) (l r : List W)
    (one : ∃ i, l = [i]) (two : ∃ j, r = [j])
    (left : l.length < 2^63 ∧ ∀ c ∈ l, Child xs a c)
    (right : r.length < 2^63 ∧ ∀ f ∈ r, Child xs b f) :
    variant g a b u v l r =
      sign ((compare u.toInt v.toInt).then (compare (l.map key) (r.map key))) := by
  rcases one with ⟨i,rfl⟩
  rcases two with ⟨j,rfl⟩
  unfold variant
  split
  · rename_i ne
    rw [scalarUnequal _ _ ne]
    have n : compare u.toInt v.toInt ≠ .eq :=
      fun eq => (bne_iff_ne.mp ne) (BitVec.toInt_inj.mp (Std.compare_eq_iff_eq.mp eq))
    cases h : compare u.toInt v.toInt <;> first | rfl | contradiction
  · rename_i eq
    have same : u = v := by simpa using eq
    have hi := left.2 i (by simp)
    have hj := right.2 j (by simp)
    have read (x : W) : sha256_word_u [x] 0 = x := by rfl
    simp only [same,Std.compare_self,Ordering.eq_then, List.map_cons,List.map_nil,
      List.compare_cons_cons,Ordering.then_eq,read,sltChild hi,
      sltChild hj,Bool.true_and,ite_true,attempt,ih _ _ hi hj,id_eq]

-- INSPECTED_BYTES

def unsigned (o : Ordering) := decide (o = .lt)

theorem byteInt (i : BitVec 8) : (i.setWidth 64).toInt = i.toNat := by
  have f : (i.setWidth 64).toNat = i.toNat := BitVec.toNat_setWidth_of_le (by decide)
  rw [BitVec.toInt_eq_toNat_of_lt (by have := BitVec.isLt i; omega), f]

theorem byteStep (x y : BitVec 8) :
    (if x.setWidth 64 != y.setWidth 64 then
        (Sum.inl ((x.setWidth 64).slt (y.setWidth 64)) : Sum Bool Unit) else .inr ()) =
       stepBy unsigned (compare x y) := by
  by_cases eq : x = y
  · rw [eq,Std.compare_self]; simp [stepBy]
  · have nx : x.setWidth 64 ≠ y.setWidth 64 := by
      intro same
      have h := congrArg BitVec.toInt same
      rw [byteInt, byteInt] at h
      exact eq (BitVec.toNat_eq.mpr (by omega))
    have ne : compare x y ≠ .eq := mt Std.compare_eq_iff_eq.mp eq
    have lt : compare x y = .lt ↔ x.toNat < y.toNat := by
      change compareOfLessAndEq x y = .lt ↔ _
      simp [compareOfLessAndEq, BitVec.lt_def,eq]
    simp only [stepBy, unsigned, bne_iff_ne.mpr nx, ite_true, beq_iff_eq, ne, ite_false,
      BitVec.slt_eq_decide,byteInt]
    simp [lt]

theorem bytesLex (x y : Octets) (fx : x.length < 2^63) (fy : y.length < 2^63) :
    bin_bytes_lt x y = unsigned (compare x y) := by
  unfold bin_bytes_lt
  rw [indexedEquation]
  unfold required
  dsimp only
  rw [positionsCount x y fx fy]
  have eq := lexWalk unsigned id x y 0 ((sizeW x).slt (sizeW y))
    (fun i => let a := bin_byte_u x i; let b := bin_byte_u y i;
              if a != b then .inl (a.slt b) else .inr ()) (by
      simp [BitVec.slt_eq_decide,sizeExact _ fx,sizeExact _ fy,unsigned,Int.compare_eq_lt]) (by
      intro i a b ha hb
      simp only [show (0:W) + BitVec.ofNat 64 i = BitVec.ofNat 64 i by simp,
        bin_byte_u,octet,indexRead fx ha,indexRead fy hb,Option.map_some,id_eq]
      exact byteStep _ _)
  rw [List.map_id,List.map_id] at eq
  exact eq

def byteResult (s t : Octets) := if s == t then (0 : W) else signOf (bin_bytes_lt s t)

theorem bytesExact (s t : Octets) (fs : s.length < 2^63) (ft : t.length < 2^63) :
    byteResult s t = sign (compare s t) := by
  unfold byteResult
  rw [bytesLex s t fs ft]
  split
  · rename_i h
    rw [eq_of_beq h,Std.compare_self]
    rfl
  · rename_i h
    exact signCmp _ _ (fun e => h (beq_iff_eq.mpr e))

def core (g : Children) (a b tag : W) (x y : Cell) :=
  if tag == 0 then 0 else
  if tag.sle 2 then orderW (asWord x) (asWord y) else
  if tag.sle 4 then
    byteResult (if tag == 3 then asBytes x else asText x)
               (if tag == 3 then asBytes y else asText y)
  else if tag == 6 then
    variant g a b (asWord x) (asWord y) (ids x) (ids y)
  else if tag == 5 || tag == 7 then
    elements g a b (ids x) (ids y)
  else associations g a b (entries x) (entries y)

theorem coreExact {d : Nat} {key : W → Key d} {xs : Heap} {a b : W} {g : Children}
    (ih : Assumption key xs a b g) (x y : Cell) (fx : Good xs a x) (fy : Good xs b y)
    (tag : W) (ex : x.1 = tag) (ey : y.1 = tag) :
    core g a b tag x y = sign (compare (fields key x) (fields key y)) := by
  have tags := ex ▸ fx.tag
  simp only [List.mem_cons,List.not_mem_nil,or_false] at tags
  rcases tags with rfl|rfl|rfl|rfl|rfl|rfl|rfl|rfl|rfl
  all_goals
    simp +decide only [core,fields,ex,ey,pairCmp,Std.compare_self,Ordering.then_eq,
      Ordering.eq_then,ite_true,ite_false]
  · exact wordCmp _ _
  · exact wordCmp _ _
  · exact bytesExact _ _ (fx.bytes ex) (fy.bytes ey)
  · exact bytesExact _ _ (fx.text ex) (fy.text ey)
  · exact elementsExact ih _ _ (fx.indices (.inl ex)) (fy.indices (.inl ey))
  · exact variantExact ih _ _ _ _ (fx.variant ex) (fy.variant ey)
      (fx.indices (.inr (.inl ex))) (fy.indices (.inr (.inl ey)))
  · exact elementsExact ih _ _ (fx.indices (.inr (.inr ex))) (fy.indices (.inr (.inr ey)))
  · exact associationsExact ih _ _ (fx.pairs ex) (fy.pairs ey)

theorem observedRule (g : Children) (xs : Heap) (a b : W) :
    compareRule bin_bytes_lt xs a b g =
      if a == b then 0 else
      let x := vm_val_u xs a
      let y := vm_val_u xs b
      if x.1 != y.1 then signOf (x.1.slt y.1)
      else core g a b x.1 x y := by rfl

def Realizes (real : Cmp) :=
  ∀ xs a b, real xs a b = observedCmp bin_bytes_lt real xs a b

theorem tagUnequal (a b : W) (c : Ordering) (ne : (a != b) = true) :
    signOf (a.slt b) = sign ((compare a.toInt b.toInt).then c) := by
  rw [scalarUnequal _ _ ne]
  have bad := bne_iff_ne.mp ne
  have neq : compare a.toInt b.toInt ≠ .eq := by
    rw [ne_eq,Std.compare_eq_iff_eq,BitVec.toInt_inj]; exact bad
  cases h : compare a.toInt b.toInt <;> first | rfl | contradiction

theorem semantics {xs : Heap} (wf : Arena xs) {real : Cmp} (exec : Realizes real)
    (d : Nat) (a b : W) (ha : Live xs a) (hb : Live xs b)
    (da : a.toNat < d) (db : b.toNat < d) :
    real xs a b = sign (compare (unfoldKey xs d a) (unfoldKey xs d b)) := by
  induction d generalizing a b with
  | zero => omega
  | succ d ih =>
    have recurses : Assumption (unfoldKey xs d) xs a b (gate real xs a b) := by
      intro i j hi hj
      unfold gate
      rw [ite_eq_left (strictRank hi hj)]
      exact congrArg some (ih _ _ hi.1 hj.1 (childDepth hi ha da) (childDepth hj hb db))
    rw [exec, result_vm_val_cmp, observedRule]
    split
    · rename_i same
      rw [eq_of_beq same, Std.compare_self]
      rfl
    rw [keyCmp]
    dsimp only
    split
    · rename_i ne
      exact tagUnequal _ _ _ ne
    · rename_i same
      have t : (vm_val_u xs b).1 = (vm_val_u xs a).1 := by
        exact Eq.symm (by simpa using same)
      rw [t, Std.compare_self,Ordering.eq_then]
      exact coreExact recurses _ _ (wf a ha) (wf b hb) _ rfl t

def content (xs : Heap) := unfoldKey xs xs.length

theorem exactOrder {xs : Heap} (wf : Arena xs) {real : Cmp} (exec : Realizes real)
    (a b : W) (ha : Live xs a) (hb : Live xs b) :
    real xs a b = sign (compare (content xs a) (content xs b)) :=
  semantics wf exec _ a b ha hb ha.2 hb.2

theorem equalityIff {xs : Heap} (wf : Arena xs) {real : Cmp} (exec : Realizes real)
    (a b : W) (ha : Live xs a) (hb : Live xs b) :
    real xs a b = 0 ↔ content xs a = content xs b := by
  rw [exactOrder wf exec a b ha hb,signZero,Std.compare_eq_iff_eq]

theorem strictTransitive {xs : Heap} (wf : Arena xs) {real : Cmp} (exec : Realizes real)
    (a b c : W) (ha : Live xs a) (hb : Live xs b) (hc : Live xs c)
    (ab : real xs a b = -1) (bc : real xs b c = -1) : real xs a c = -1 := by
  rw [exactOrder wf exec a b ha hb, signNeg] at ab
  rw [exactOrder wf exec b c hb hc, signNeg] at bc
  rw [exactOrder wf exec a c ha hc, signNeg]
  exact Std.TransCmp.lt_trans ab bc

theorem antisymmetric {xs : Heap} (wf : Arena xs) {real : Cmp} (exec : Realizes real)
    (a b : W) (ha : Live xs a) (hb : Live xs b) :
    real xs a b = -(real xs b a) := by
  rw [exactOrder wf exec a b ha hb,exactOrder wf exec b a hb ha, Std.OrientedOrd.eq_swap]
  cases compare (content xs b) (content xs a) <;> decide

theorem trichotomy {xs : Heap} (wf : Arena xs) {real : Cmp} (exec : Realizes real)
    (a b : W) (ha : Live xs a) (hb : Live xs b) :
    real xs a b = -1 ∨ content xs a = content xs b ∨ real xs b a = -1 := by
  rw [exactOrder wf exec a b ha hb, exactOrder wf exec b a hb ha, signNeg, signNeg,
      ← Std.compare_eq_iff_eq (a := content xs a) (b := content xs b), Std.OrientedOrd.eq_swap (a := content xs b)]
  cases compare (content xs a) (content xs b) <;> decide

theorem projectedOrder {xs : Heap} (wf : Arena xs) (a b : W)
    (ha : Live xs a) (hb : Live xs b) :
    compareAnswer bin_bytes_lt xs a b = sign (compare (content xs a) (content xs b)) :=
  exactOrder wf (comparisonExists bin_bytes_lt) a b ha hb

-- Extra unfolding cannot influence the semantic ordering.
theorem stableKeys {xs : Heap} (wf : Arena xs) (d : Nat) (a b : W)
    (ha : Live xs a) (hb : Live xs b) (da : a.toNat < d) (db : b.toNat < d) :
    compare (content xs a) (content xs b) =
      compare (unfoldKey xs d a) (unfoldKey xs d b) := by
  have signEq := (projectedOrder wf a b ha hb).symm.trans
    (semantics wf (comparisonExists bin_bytes_lt) d a b ha hb da db)
  generalize compare (content xs a) (content xs b) = i at *
  generalize compare (unfoldKey xs d a) (unfoldKey xs d b) = j at *
  cases i <;> cases j <;> revert signEq <;> decide

-- Two forward references in an acyclic, incorrectly ordered heap. The
-- comparator skips a non-descending pair and would report equality.
def forward : Heap :=
  [(7,0,"",[],[2],[]), (7,0,"",[],[3],[]), (2,4,"",[],[],[]), (2,5,"",[],[],[])]

theorem requireDescending :
    compareAnswer bin_bytes_lt forward 0 1 = 0 ∧
    compare (content forward 0) (content forward 1) = .lt := by
  constructor
  · rw [comparisonExists, result_vm_val_cmp]
    rfl
  · rfl

-- INSPECTED_ALLOCATORS

inductive Request where
  | integer : W → Request
  | bytes : Octets → Request
  | text : String → Request
  | tuple : List W → Request
  | variant : W → W → Request
  | list : List W → Request
  | map : List (W × W) → Request

def allocate (xs : Heap) : Request → W × Heap
  | .integer n => vm_alloc_i64 xs n
  | .bytes b => vm_alloc_bytes xs b
  | .text s => vm_alloc_str xs s
  | .tuple is => vm_alloc_tuple xs is
  | .variant t i => vm_alloc_sum xs t i
  | .list is => vm_alloc_list xs is
  | .map ps => vm_alloc_map xs ps

def record : Request → Cell
  | .integer n => (2,n,"",[],[],[])
  | .bytes b => (3,0,"",b,[],[])
  | .text s => (4,0,s,[],[],[])
  | .tuple is => (5,0,"",[],is,[])
  | .variant t i => (6,t,"",[],[i],[])
  | .list is => (7,0,"",[],is,[])
  | .map ps => (8,0,"",[],[],ps)

def Allowed (xs : Heap) : Request → Prop
  | .integer _ => True
  | .bytes b => b.length < 2^63
  | .text s => (encodeUtf8 s).length < 2^63
  | .variant _ i => Live xs i
  | .tuple is | .list is => is.length < 2^63 ∧ ∀ i ∈ is, Live xs i
  | .map ps => ps.length < 2^63 ∧ ∀ p ∈ ps, Live xs p.1 ∧ Live xs p.2

theorem allocationExact (xs : Heap) (req : Request) :
    allocate xs req = (sizeW xs, xs ++ [record req]) := by cases req <;> rfl

theorem initial : Arena vm_arena_init := by
  intro i ok
  have small : i.toNat < 3 := ok.2
  have cases : i = 0 ∨ i = 1 ∨ i = 2 := by
    simp only [BitVec.toNat_eq,show (0:W).toNat = 0 by rfl, show (1:W).toNat = 1 by rfl,
      show (2:W).toNat = 2 by rfl]
    omega
  rcases cases with rfl|rfl|rfl <;> constructor <;> first | decide | (intro h; exfalso; revert h; decide)

theorem oldLive {xs : Heap} (y : Cell) {a : W} (h : Live xs a) : Live (xs ++ [y]) a :=
  ⟨h.1,by have := h.2; simp; omega⟩

theorem oldCell {xs : Heap} (y : Cell) {a : W} (h : Live xs a) :
    vm_val_u (xs ++ [y]) a = vm_val_u xs a := by
  have nonneg := Int.not_lt.mpr h.1
  simp only [vm_val_u,readAt,nonneg,ite_false, List.getElem?_append_left h.2]

theorem oldGood {xs : Heap} (y : Cell) (a : W) {x : Cell} (h : Good xs a x) :
    Good (xs ++ [y]) a x := by
  have grow (i : W) (v : Child xs a i) : Child (xs ++ [y]) a i :=
    ⟨oldLive y v.1,v.2⟩
  refine ⟨h.tag,h.bytes,h.text,h.variant,?_,?_⟩
  · exact fun t => ⟨(h.indices t).1,fun i m => grow i ((h.indices t).2 i m)⟩
  · intro t
    refine ⟨(h.pairs t).1,?_⟩
    intro p m
    have b := (h.pairs t).2 p m
    exact ⟨grow p.1 b.1,grow p.2 b.2⟩

theorem newHandle {xs : Heap} (y : Cell) (space : xs.length < 2^63) :
    Live (xs ++ [y]) (sizeW xs) ∧ vm_val_u (xs ++ [y]) (sizeW xs) = y := by
  have len := sizeExact xs space
  have pos : 0 ≤ (sizeW xs).toInt := by rw [len]; omega
  have idx : (sizeW xs).toNat = xs.length := (indexOfNat _ space).2
  constructor
  · exact ⟨pos,by simp [idx]⟩
  · simp only [vm_val_u, readAt, Int.not_lt.mpr pos, ite_false, idx,
               List.getElem?_append_right (Nat.le_refl xs.length), Nat.sub_self,
               List.getElem?_cons_zero]

theorem newGood {xs : Heap} {req : Request} (space : xs.length < 2^63) (ok : Allowed xs req) :
    Good (xs ++ [record req]) (sizeW xs) (record req) := by
  have descend (y : Cell) (c : W) (hc : Live xs c) : Child (xs ++ [y]) (sizeW xs) c := by
    refine ⟨oldLive y hc,?_⟩
    rw [natOfLive hc, sizeExact xs space]
    exact Int.ofNat_lt.mpr hc.2
  cases req <;> constructor <;> simp +decide [record,asText,asBytes,ids,entries]
  all_goals first
    | exact ok
    | exact descend _ _ ok
    | exact ⟨ok.1,fun c m => descend _ _ (ok.2 c m)⟩
    | exact ⟨ok.1,fun k v h => ⟨descend _ _ (ok.2 (k,v) h).1,descend _ _ (ok.2 (k,v) h).2⟩⟩

theorem growth {xs : Heap} {req : Request} (wf : Arena xs)
    (space : xs.length < 2^63) (ok : Allowed xs req) :
    Arena (allocate xs req).2 ∧ Live (allocate xs req).2 (allocate xs req).1 ∧
    vm_val_u (allocate xs req).2 (allocate xs req).1 = record req := by
  rw [allocationExact]
  dsimp only
  have handle := newHandle (record req) space
  refine ⟨?_,handle⟩
  intro i hi
  by_cases old : i.toNat < xs.length
  · have live : Live xs i := ⟨hi.1,old⟩
    rw [oldCell _ live]
    exact oldGood _ _ (wf i live)
  · have same : i = sizeW xs := by
      have h := hi.2
      rw [List.length_append,List.length_singleton] at h
      rw [BitVec.toNat_eq,show (sizeW xs).toNat = xs.length from (indexOfNat _ space).2]
      omega
    rw [same,handle.2]
    exact newGood space ok

-- A child is compared by value regardless of heap sharing. Appending
-- another cell cannot change a key already present at any depth.
theorem stableFields {xs : Heap} {d : Nat} {i : W} (x : Cell)
    (ok : Good xs i x) (f g : W → Key d) (same : ∀ j, Live xs j → f j = g j) :
    fields f x = fields g x := by
  have is (k : x.1 = 5 ∨ x.1 = 6 ∨ x.1 = 7) :
      (ids x).map f = (ids x).map g := by
    apply List.map_congr_left
    intro j h
    exact same j ((ok.indices k).2 _ h).1
  have ps (k : x.1 = 8) :
      (entries x).map (entry f) = (entries x).map (entry g) := by
    apply List.map_congr_left
    intro j h
    obtain ⟨a,b⟩ := (ok.pairs k).2 j h
    unfold entry
    rw [same _ a.1,same _ b.1]
  have tags := ok.tag
  simp only [List.mem_cons,List.not_mem_nil,or_false] at tags
  rcases tags with t|t|t|t|t|t|t|t|t
  all_goals simp +decide only [fields,t,ite_true,ite_false]
  · rw [is (.inl t)]
  · rw [is (.inr (.inl t))]
  · rw [is (.inr (.inr t))]
  · rw [ps t]

theorem oldKey {xs : Heap} (wf : Arena xs) (y : Cell) (d : Nat)
    (i : W) (hi : Live xs i) :
    unfoldKey (xs ++ [y]) d i = unfoldKey xs d i := by
  induction d generalizing i with
  | zero => rfl
  | succ d ih =>
    simp only [unfoldKey, oldCell y hi]
    exact congrArg (fun z => Prod.mk (vm_val_u xs i).1.toInt z)
      (stableFields _ (wf _ hi) _ _ ih)

theorem preserved {xs : Heap} {real : Cmp} (exec : Realizes real)
    (wf : Arena xs) (req : Request) (space : xs.length < 2^63) (ok : Allowed xs req)
    (a b : W) (ha : Live xs a) (hb : Live xs b) :
    real (allocate xs req).2 a b = real xs a b := by
  have new := (growth wf space ok).1
  rw [allocationExact] at new ⊢
  rw [semantics new exec xs.length a b (oldLive _ ha) (oldLive _ hb) ha.2 hb.2,
      semantics wf exec xs.length a b ha hb ha.2 hb.2]
  dsimp only
  rw [oldKey wf _ _ a ha,oldKey wf _ _ b hb]

-- Constructed heaps start from the actual projected initial three cells.
-- The only step preconditions concern the current size, lengths and live
-- operands. No postulated arena invariant or comparison law is needed.
inductive Built : Heap → Prop
  | init : Built vm_arena_init
  | step {xs : Heap} (prior : Built xs) (req : Request) (space : xs.length < 2^63)
         (ok : Allowed xs req) : Built (allocate xs req).2

theorem builtArena {xs : Heap} (built : Built xs) : Arena xs := by
  induction built with
  | init => exact initial
  | step prior req space ok ih => exact (growth ih space ok).1

theorem builtOrder {xs : Heap} (built : Built xs) (a b : W) (ha : Live xs a) (hb : Live xs b) :
    compareAnswer bin_bytes_lt xs a b = sign (compare (content xs a) (content xs b)) ∧
    (compareAnswer bin_bytes_lt xs a b = 0 ↔ content xs a = content xs b) := by
  have wf := builtArena built
  exact ⟨projectedOrder wf a b ha hb,equalityIff wf (comparisonExists bin_bytes_lt) a b ha hb⟩

theorem compareNew {xs : Heap} (built : Built xs) (req : Request)
    (space : xs.length < 2^63) (ok : Allowed xs req) (j : W) (hj : Live xs j) :
    let result := allocate xs req
    compareAnswer bin_bytes_lt result.2 result.1 j =
      sign (compare (content result.2 result.1) (content result.2 j)) := by
  have live : Live (allocate xs req).2 j := by
    rw [allocationExact]
    exact oldLive _ hj
  have next := Built.step built req space ok
  exact (builtOrder next _ _ (growth (builtArena built) space ok).2.1 live).1

-- Bounds are essential. A container pointing to its own next handle
-- cannot be obtained by a valid allocation step.
theorem noSelfReference (xs : Heap) (space : xs.length < 2^63) :
    ¬Allowed xs (.list [sizeW xs]) := by
  intro h
  have bad := (h.2 _ (List.mem_singleton_self _)).2
  rw [show (sizeW xs).toNat = xs.length from (indexOfNat _ space).2] at bad
  exact Nat.lt_irrefl _ bad

-- MAP_RESULTS
def byContent (xs : Heap) (a b : W) :=
  sign (compare (content xs a) (content xs b))

theorem coincides (xs : Heap) (a b : W) :
    (byContent xs a b == 0) = true ↔ content xs a = content xs b := by
  rw [beq_iff_eq,byContent,signZero,Std.compare_eq_iff_eq]

def LiveKeys (xs : Heap) (rows : Entries) := ∀ p ∈ rows, Live xs p.1

theorem lookupCons (cmp : Compare) (k : W) (p : KV) (tail : Entries) :
    lookup cmp k (p :: tail) =
      if cmp p.1 k == 0 then some p.2 else lookup cmp k tail := by
  cases h : cmp p.1 k == 0 <;> simp only [lookup,List.find?_cons,h] <;> simp

theorem eraseCons (cmp : Compare) (k : W) (p : KV) (tail : Entries) :
    erase cmp k (p :: tail) =
      if cmp p.1 k == 0 then erase cmp k tail else p :: erase cmp k tail := by
  cases h : cmp p.1 k == 0 <;> simp only [erase,List.filter_cons,h] <;> simp

theorem mapContents {real : Cmp} (exec : Realizes real) {xs : Heap} (wf : Arena xs)
    (k v : W) (hk : Live xs k) (rows : Entries) (valid : LiveKeys xs rows) :
    lookup (real xs) k rows = lookup (byContent xs) k rows ∧
    erase (real xs) k rows = erase (byContent xs) k rows ∧
    put (real xs) (k,v) rows = put (byContent xs) (k,v) rows := by
  induction rows with
  | nil => exact ⟨rfl,rfl,rfl⟩
  | cons p tail ih =>
    have hp := valid p (List.mem_cons_self)
    obtain ⟨get,del,insert⟩ := ih (fun q m => valid q (List.mem_cons_of_mem _ m))
    have left : real xs p.1 k = byContent xs p.1 k := exactOrder wf exec _ _ hp hk
    have right : real xs k p.1 = byContent xs k p.1 := exactOrder wf exec _ _ hk hp
    simp only [lookupCons,eraseCons,put,left,right,get,del,insert]
    exact ⟨True.intro,True.intro,True.intro⟩

-- These laws refer to the key contents even if the queried handle differs
-- from the handle stored at insertion. No ordering premise is needed.
theorem lookupAfterPut (xs : Heap) (rows : Entries) (k v q : W) :
    lookup (byContent xs) q (put (byContent xs) (k,v) rows) =
      if byContent xs k q == 0 then some v else lookup (byContent xs) q rows := by
  induction rows with
  | nil => rw [put,lookupCons]
  | cons p tail ih =>
    rw [put]
    split
    · rw [lookupCons]
    split
    · rename_i same
      have h : content xs k = content xs p.1 := (coincides xs _ _).mp same
      rw [lookupCons,lookupCons]
      simp only [byContent,h]
      split <;> simp_all
    · rw [lookupCons,lookupCons,ih]
      split
      · rename_i hm
        have equal := (coincides xs _ _).mp hm
        split
        · rename_i eq
          have hit : content xs k = content xs q := (coincides xs _ _).mp eq
          have found := (coincides xs k p.1).mpr (hit.trans equal.symm)
          contradiction
        · rfl
      · rfl

theorem lookupAfterErase (xs : Heap) (rows : Entries) (k q : W) :
    lookup (byContent xs) q (erase (byContent xs) k rows) =
      if byContent xs k q == 0 then none else lookup (byContent xs) q rows := by
  induction rows with
  | nil => split <;> rfl
  | cons p tail ih =>
    rw [eraseCons,lookupCons]
    split
    · rename_i same
      have h := (coincides xs _ _).mp same
      rw [ih]
      simp only [byContent,h]
      split <;> simp_all
    · rw [lookupCons,ih]
      split
      · rename_i hm
        have equal := (coincides xs _ _).mp hm
        split
        · rename_i eq
          have hit := (coincides xs _ _).mp eq
          have found := (coincides xs p.1 k).mpr (equal.trans hit.symm)
          contradiction
        · rfl
      · rfl

theorem keysPut (xs : Heap) (rows : Entries) (k v : W) (keys : LiveKeys xs rows) (hk : Live xs k) :
    LiveKeys xs (put (byContent xs) (k,v) rows) := by
  induction rows with
  | nil => simp [LiveKeys,put,hk]
  | cons p tail ih =>
    have hp := keys p List.mem_cons_self
    have rest : LiveKeys xs tail := fun q h => keys q (List.mem_cons_of_mem _ h)
    rw [put]
    have done := ih rest
    have cons (q : KV) (xs' : Entries) (good : Live xs q.1) (r : LiveKeys xs xs') :
        LiveKeys xs (q :: xs') := by
      intro p' m
      rcases List.mem_cons.mp m with rfl|h
      · exact good
      · exact r _ h
    split
    · exact cons _ _ hk keys
    split
    · exact cons _ _ hk rest
    · exact cons _ _ hp done

theorem keysErase (xs : Heap) (rows : Entries) (k : W) (keys : LiveKeys xs rows) :
    LiveKeys xs (erase (byContent xs) k rows) :=
  fun p h => keys p (List.mem_filter.mp h |>.1)

-- INSPECTED_MAPS

theorem putLength (cmp : Compare) (k v : W) (rows : Entries) :
    (put cmp (k,v) rows).length ≤ rows.length + 1 := by
  induction rows with
  | nil => simp [put]
  | cons p tail ih =>
    rw [put]
    split
    · exact Nat.le_refl _
    split
    · simp
    · simp only [List.length_cons]; omega

theorem getExact {real : Cmp} (exec : Realizes real) {xs : Heap} (wf : Arena xs)
    (rows : Entries) (fits : rows.length < 2^63) (keys : LiveKeys xs rows)
    (q : W) (hq : Live xs q) :
    vm_map_get_vid real xs rows q = some (lookup (byContent xs) q rows) := by
  rw [← (mapContents exec wf q 0 hq rows keys).1]
  exact result_vm_map_get_vid real xs rows q fits

theorem eraseExact {real : Cmp} (exec : Realizes real) {xs : Heap} (wf : Arena xs)
    (rows : Entries) (fits : rows.length < 2^63) (keys : LiveKeys xs rows)
    (k : W) (hk : Live xs k) :
    vm_map_del_vid real xs rows k = some (erase (byContent xs) k rows) := by
  rw [← (mapContents exec wf k 0 hk rows keys).2.1]
  exact result_vm_map_del_vid real xs rows k fits

theorem putExact {real : Cmp} (exec : Realizes real) {xs : Heap} (wf : Arena xs)
    (rows : Entries) (fits : rows.length < 2^63) (keys : LiveKeys xs rows)
    (k v : W) (hk : Live xs k) :
    vm_map_put_vid real xs rows k v = some (put (byContent xs) (k,v) rows) := by
  rw [← (mapContents exec wf k v hk rows keys).2.2]
  exact result_vm_map_put_vid real xs rows k v fits

-- Read-after-write and read-after-delete on the inspected loops, with
-- explicit bounds on the lengths actually read by each call.
theorem readWrite {real : Cmp} (exec : Realizes real) {xs : Heap} (wf : Arena xs)
    (rows : Entries) (fits : rows.length < 2^63) (keys : LiveKeys xs rows)
    (k v q : W) (hk : Live xs k) (hq : Live xs q)
    (fits' : (put (byContent xs) (k,v) rows).length < 2^63) :
    (vm_map_put_vid real xs rows k v).bind (fun out => vm_map_get_vid real xs out q) =
      if byContent xs k q == 0 then some (some v) else vm_map_get_vid real xs rows q := by
  rw [putExact exec wf rows fits keys k v hk,Option.bind_some]
  rw [getExact exec wf _ fits' (keysPut xs rows k v keys hk) q hq,
      getExact exec wf rows fits keys q hq,lookupAfterPut]
  split <;> rfl

theorem readDelete {real : Cmp} (exec : Realizes real) {xs : Heap} (wf : Arena xs)
    (rows : Entries) (fits : rows.length < 2^63) (keys : LiveKeys xs rows)
    (k q : W) (hk : Live xs k) (hq : Live xs q) :
    (vm_map_del_vid real xs rows k).bind (fun out => vm_map_get_vid real xs out q) =
      if byContent xs k q == 0 then some none else vm_map_get_vid real xs rows q := by
  have fits' : (erase (byContent xs) k rows).length < 2^63 :=
    Nat.lt_of_le_of_lt (List.length_filter_le _ _) fits
  rw [eraseExact exec wf rows fits keys k hk,Option.bind_some]
  rw [getExact exec wf _ fits' (keysErase xs rows k keys) q hq,
      getExact exec wf rows fits keys q hq,lookupAfterErase]
  split <;> rfl

theorem projectedReadWrite {xs : Heap} (built : Built xs)
    (rows : Entries) (room : rows.length + 1 < 2^63) (keys : LiveKeys xs rows)
    (k v q : W) (hk : Live xs k) (hq : Live xs q) (same : content xs k = content xs q) :
    let real := compareAnswer bin_bytes_lt
    (vm_map_put_vid real xs rows k v).bind (fun out => vm_map_get_vid real xs out q) =
      some (some v) := by
  dsimp only
  rw [readWrite (comparisonExists bin_bytes_lt) (builtArena built) rows (by omega) keys k v q hk hq
      (Nat.lt_of_le_of_lt (putLength _ _ _ _) room),ite_eq_left ((coincides xs k q).mpr same)]

end ValueOrder
