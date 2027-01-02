/- This layout is specific to the pinned send/echo binary. The two Nat
   instruction identities in the projection are their byte offsets. The
   remainder of the program, primitive dispatch and resolution are ports. -/
namespace LoadedForward
open Invocation ChainReplay RegionsVM TailCost ForwardVM
set_option maxRecDepth 8192
set_option maxHeartbeats 1200000

-- SUBJECT

def atByte (bs : List Nat) (k : Nat) : W := Int64.ofInt (bs[k]?.getD 255)
def operand (bs : List Nat) (k : Nat) : Nested.Opd := (atByte bs k - 1, atByte bs (k+1))

-- Register and argument indices in this exact layout are one byte.
-- The uncompressed operand tags following the immediate integer differ
-- from the in-memory tags by one. The entry below checks both conversions.
def install (bs : List Nat) (a : Parameters) : Parameters :=
  let h := a.ops.primitives
  let opcode := fun k => if k = 246 ∨ k = 284 then atByte bs (k+1) else h.op k
  let dst := fun k => if k = 246 ∨ k = 284 then atByte bs k else h.dst k
  let args := fun k => if k = 246 then [operand bs 282] else
    if k = 284 then [operand bs 286] else h.operands k
  let mode := fun k => if k = 246 then atByte bs 248 else h.mode k
  let ports := {h with op := opcode, dst := dst, operands := args, mode := mode}
  {a with ops := {a.ops with primitives := ports}}

-- Check the single block, argument count, callee identity, both operands,
-- return and callee body in the exact bytes, independently of inspection.
theorem layout :
    image.length = 547 ∧ (image.drop 241).take 8 = [1,1,0,0,2,0,96,0] ∧
    (image.drop 249).take 32 = (image.drop 292).take 32 ∧
    (image.drop 281).take 11 = [1,4,0,1,112,7,0,0,7,0,0] ∧
    (image.drop 349).take 9 = [1,1,0,0,0,0,4,0,0] := by decide

theorem pair (a : Parameters) : Pair (install image a) 246 284 := by
  constructor <;> rfl

theorem callArgument (a : Parameters) :
    (install image a).ops.primitives.operands 246 = [(3,0)] := by rfl

def entry (r : Request) (s : Store) : Snapped :=
  let q := (LoopImage.beginImpl r s emptyState).1
  ⟨r.area,r.args,r.result,q.params,q.slots,q.pc⟩

theorem empty (r s) : (entry r s).slots = [] ∧ (entry r s).pc = 0 ∧
    (LoopImage.beginImpl r s emptyState).1.start = 0 := by
  rw [entry,LoopImage.beginExact]
  exact ⟨rfl,rfl,rfl⟩

theorem passes (a : Parameters) (d : Defaults) (s c n r m e v)
    (arg : r.args = [v])
    (ok : Nested.callArgs (prepare (attach (install image a) d).ops) s c n 246 r m true = .inr e) :
    e.2.2.2.1 = [v] := by
  rw [(Nested.accepted ok).1]
  let ops := (attach (install image a) d).ops
  let h := {ops.primitives with reg := Operands.reg, boolHandle := Operands.boolean, allocInt := Operands.alloc ops.primitives ops.operands}
  change (Operands.reads h s r [(3,0)] (size ([(3,0)] : List Nested.Opd)) c.2.2.2.1).2 = [v]
  rw [Operands.readsOrder _ _ _ _ _ (by decide)]
  cases r
  dsimp only at arg
  subst arg
  rfl

-- RET %0 selects the actual nested handle, even though the final
-- instruction's destination is %1 and its value is unit.
theorem returned (r : Snapped) (v : W) :
    Operands.reg {r with slots := [v,0]} (operand image 289) = v := by rfl

theorem batchResult (a : Parameters) (d : Defaults) (r : Request) (s z)
    (bounded : Valid r.c.cfg s)
    (ok : Success (attach (install image a) d) r.fuel s r.c r.node r.blocks
      246 284 (entry r s) r.m z) :
    Report (attach (install image a) d) r.fuel s r.c r.node 246 (entry r s) r.m z :=
  forward _ _ _ _ _ _ _ _ _ _ _ _ (pair a) (empty r s).1 bounded ok

theorem result (a : Parameters) (d : Defaults) (r : Request) (s z v)
    (args : r.args = [v]) (bounded : Valid r.c.cfg s)
    (ok : Success (attach (install image a) d) r.fuel s r.c r.node r.blocks
      246 284 (entry r s) r.m z) :
    r.c.cfg.emit = true ∧ ∃ g e ack,
    e.2.2.2.1 = [v] ∧
    entered (DepthVM.closed (attach (install image a) d)) g e = .inr ack ∧
    Operands.reg z.1 (operand image 289) = ack.1 ∧
    z.2.output = ack.2.output ++ (a.ops.primitives.display ack.2.arena ack.1 ++ "\n") ∧
    used z.2 - used s = (used ack.2 - used e.1) + 2 := by
  obtain ⟨permit,_,fuel,pre,child,out,_,_,_,call,_,_,_,run,_,_,_,slots,output,cost⟩ :=
    batchResult a d r s z bounded ok
  refine ⟨permit,_,child,out,passes a d _ _ _ _ _ _ _ args call,run,?_,?_,cost⟩
  · rw [slots,returned]
  · rw [output]; rfl

-- Correct opcodes alone do not suffice. A changed index or operand tag
-- breaks this forwarding proof even if both instructions still dispatch.
theorem changedSource (a : Parameters) : ¬ Pair (install (image.set 287 1) a) 246 284 := by
  intro wrong
  have bad := wrong.fromCall
  change ([(6,1)] : List Nested.Opd) = [(6,0)] at bad
  exact (by decide : ([(6,1)] : List Nested.Opd) ≠ [(6,0)]) bad

theorem readArgument (a : Parameters) : ¬ Pair (install (image.set 286 4) a) 246 284 := by
  intro wrong
  have bad := wrong.fromCall
  change ([(3,0)] : List Nested.Opd) = [(6,0)] at bad
  exact (by decide : ([(3,0)] : List Nested.Opd) ≠ [(6,0)]) bad

theorem changedDestination (a : Parameters) : ¬ Pair (install (image.set 246 1) a) 246 284 := by
  intro wrong
  have bad := wrong.dst
  change (1 : W) = 0 at bad
  exact (by decide : (1 : W) ≠ 0) bad

end LoadedForward
