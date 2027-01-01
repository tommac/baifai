Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Prove that extending a register file preserves defined reads | The linked guest runs five probes but rejects the padding loop at block 1. Returning zero for an absent slot also makes the unrestricted reverse implication false. | Give the checker an indexed list update rule that preserves every earlier defined read, covers a gap padded with −2 and proves the signed remaining distance decreases. Require the five probes, all eleven [kernel claims](../../tests/vm_registers.lean) and rejection of the six wrong instruction graphs. | Open. The external simulation is forward only. |

The original compiler and type-arena proposal passed the register simulation on
193 and 196 regions. A separate six-edit candidate used a much larger permutation
on region 149. Its duplicate kernel run was stopped during concurrent release
tests. No result transferred to it. A first descent tactic introduced a native
axiom. The final kernel proof derives signed bounds and discharges them with
integer arithmetic. The direct RPC cannot pass a list, so [the BAIFAI tests](../../tests/vm_registers.bfc)
link the original node IDs. The first link omitted the import. The next strict
attempt exposed the open loop. Separate assembly and test calls succeeded.

On Apple silicon the five proof-attempt logs used 832, 396, 186, 244 and 228
visible o200k_base tokens. Four guest replies used 64, 114, 280 and 378.
The test, proof and harness used 165, 3,035 and 2,409. Provider totals are
unavailable.

The guarded source beginning dc177a303c13 produced witness 555d9881bb10.
All 196 regions, the library and 11 slot theorems checked together. This
does not promote the candidate or state new operator requirements. A fresh
renaming case replayed 178,488 rows after binding the proof inputs through
publication. Both original certificates passed before the four altered
proofs failed at their designated theorems. The two replay logs used 114
and 117 visible o200k_base tokens.
