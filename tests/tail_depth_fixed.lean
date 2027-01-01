/- Once the VM depth guard is accounted for, no choice at the mathematical
   recursion boundary can change a reply. This includes outputs and errors. -/
namespace DepthVM
open Invocation ChainReplay RegionsVM ExportVM
set_option maxRecDepth 8192
set_option maxHeartbeats 300000
-- A runner that always succeeds exposes both admission comparisons directly.
theorem admission (f : W) (s : Store) (c : Ctx) (n : Node) (args : Args) (m : Measure) (b : Bool) :
    invokeImpl232 (fun _ _ _ => .inl (.inr (0,s))) f s c n args m b =
      if decide (f ≤ 16) || decide (depth c ≥ (config c).limit)
      then .inl ("E_RESOURCE",s) else .inr (0,s) := by rfl

attribute [local irreducible] engineAt invokeImpl232

def iterate (a : Parameters) (base : Runner) : Nat → Runner
  | 0 => base
  | d+1 => runner a.sem (link a (iterate a base d)) a.raw a.missing

theorem noRoom (c : Ctx) : ¬Room 0 c := by
  unfold Room
  rw [Int64.lt_iff_toInt_lt]
  omega

theorem arbitraryBase (a : Parameters) (base : Runner) (d : Nat) :
    Agree d (engineAt a d) (iterate a base d) := by
  induction d with
  | zero => exact fun _ s _ h _ => False.elim (noRoom _ h)
  | succ d ih =>
    rw [engineAt,iterate]
    exact oneLevel ih a

theorem moreLevels (a : Parameters) (d k : Nat) (h : d ≤ k) :
    Agree d (engineAt a d) (engineAt a k) := by
  induction d generalizing k with
  | zero => exact fun _ s _ room _ => False.elim (noRoom _ room)
  | succ d ih =>
    cases k with
    | zero => omega
    | succ k =>
      rw [engineAt, engineAt]
      exact oneLevel (ih k (by omega)) a

theorem enough {x y : Runner} {d : Nat} (agree : Agree d x y)
    (f s c n args m b) (h : (config c).limit.toInt - (depth c).toInt ≤ (d : Int)) :
    invokeImpl232 x f s c n args m b = invokeImpl232 y f s c n args m b := by
  by_cases room : depth c < (config c).limit
  · exact invokeAgree agree _ _ _ _ _ _ _ ⟨room,h⟩
  · have denied : (config c).limit ≤ depth c := by
      rw [Int64.le_iff_toInt_le]
      rw [Int64.lt_iff_toInt_lt] at room
      omega
    rw [depthGuard _ _ _ _ _ _ _ _ (.inr denied), depthGuard _ _ _ _ _ _ _ _ (.inr denied)]

-- The difference of two signed machine words is below 2^64. This is a
-- mathematical bound, not a new configurable VM limit.
def closed (a : Parameters) := engineAt a (2^64)

theorem recursiveEquation (a : Parameters) (f s c n args m b) :
    invokeImpl232 (closed a) f s c n args m b =
      invokeImpl232 (runner a.sem (link a (closed a)) a.raw a.missing) f s c n args m b := by
  have h := moreLevels a (2^64) (2^64+1) (by omega)
  rw [engineAt.eq_2 a (2^64)] at h
  apply enough h
  have lo := (depth c).le_toInt
  have hi := (config c).limit.toInt_lt
  omega

def Solves (a : Parameters) (r : Runner) : Prop :=
  ∀ (f : W) (s : Calls) (b : Bool), depth s.1.2.1 < (config s.1.2.1).limit → s.2.1 = [] →
    r f s b = runner a.sem (link a r) a.raw a.missing f s b

theorem solution (a : Parameters) : Solves a (closed a) := by
  intro f s b allow empty
  have eq := moreLevels a (2^64) (2^64+1) (by omega)
  rw [engineAt.eq_2 a (2^64)] at eq
  exact eq f s b ⟨allow,by
    have lo := (depth s.1.2.1).le_toInt
    have hi := (config s.1.2.1).limit.toInt_lt
    omega⟩ empty

theorem uniqueAt {a : Parameters} {r : Runner} (law : Solves a r) (d : Nat) :
    Agree d (engineAt a d) r := by
  induction d with
  | zero => exact fun _ s _ h _ => False.elim (noRoom _ h)
  | succ d ih =>
    intro f s b room empty
    rw [engineAt, law f s b room.1 empty]
    exact oneLevel ih a f s b room empty

-- Unique full reply of every invocation, even if an effect fails or a
-- diagnostic retry is necessary. This is uniqueness in the projection.
theorem uniqueCall {a : Parameters} {r : Runner} (law : Solves a r) :
    invokeImpl232 (closed a) = invokeImpl232 r := by
  funext f s c n args m b
  apply enough (uniqueAt law (2^64))
  have lo := (depth c).le_toInt
  have hi := (config c).limit.toInt_lt
  omega

theorem turnDepth {s z : Calls} {e p t f b}
    (admitted : depth s.1.2.1 < (config s.1.2.1).limit)
    (next : (machine e p t).turn f s b = .inr z) :
    (depth z.1.2.1).toInt = (depth s.1.2.1).toInt + 1 ∧
    depth z.1.2.1 < (config z.1.2.1).limit := by
  change Transfer.turnImpl _ _ _ _ _ _ _ = _ at next
  rw [Transfer.turnExact] at next
  unfold Transfer.turn at next
  dsimp only at next
  split at next
  · cases next
  split at next
  · cases next
  unfold Transfer.suspend at next
  dsimp only at next
  split at next
  · cases next
  rename_i child ok
  have growth := Nested.frameDepthNat (h := prepare p) ok admitted
  split at next <;> cases next <;> exact growth

theorem closedProgress (a : Parameters) (f : W) (s z : Calls) (b : Bool)
    (valid : Transfer.Well s) (admitted : depth s.1.2.1 < (config s.1.2.1).limit)
    (next : (machine a.sem (link a (closed a)) a.raw).turn f s b = .inr z) :
    Transfer.Well z ∧ z.2.1.length ≤ s.2.1.length + 1 ∧
    0 ≤ ticks (Transfer.ctx z.1.2.1) z.1.1 ∧
    ticks (Transfer.ctx z.1.2.1) z.1.1 < ticks (Transfer.ctx s.1.2.1) s.1.1 ∧
    (depth z.1.2.1).toInt = (depth s.1.2.1).toInt + 1 ∧
    depth z.1.2.1 < (config z.1.2.1).limit := by
  obtain ⟨well,stack,low,dec⟩ := allTransfers a (2^64) f s z b valid next
  refine ⟨well,stack,low,dec,?_⟩
  exact turnDepth admitted next

theorem launchStable (l : Load) (a : Parameters) (d k : Nat) (lib n doc args) (cfg : Config)
    (bound : cfg.limit.toInt.toNat ≤ d) (more : d ≤ k) :
    launch l a d lib n doc args cfg = launch l a k lib n doc args cfg := by
  unfold launch
  dsimp only
  split
  · rfl
  · rename_i input _
    have h : (config (context l lib cfg l.mocks (l.pool lib).2)).limit.toInt -
        (depth (context l lib cfg l.mocks (l.pool lib).2)).toInt ≤ (d : Int) := by
      change cfg.limit.toInt - 0 ≤ (d : Int)
      omega
    rw [enough (moreLevels a d k more) _ _ _ _ _ _ _ h]

theorem exportStable (l : Load) (a : Parameters) (k : Nat) (bytes target json emit trust cap) (limit : W)
    (h : limit.toInt.toNat ≤ k) :
    entry l a limit.toInt.toNat bytes target json emit trust cap limit =
      entry l a k bytes target json emit trust cap limit := by
  rw [entryExact]
  unfold exported
  dsimp only
  repeat' first | rfl | split
  exact launchStable l a _ _ _ _ _ _ _ (Nat.le_refl _) h

theorem closedExport (l : Load) (a : Parameters) (bytes target json emit trust cap) (limit : W) :
    entry l a limit.toInt.toNat bytes target json emit trust cap limit =
      entry l a (2^64) bytes target json emit trust cap limit := by
  apply exportStable
  have hi := limit.toInt_lt
  omega

end DepthVM
