Demand: arithmetic-in-proofs

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Prove the two-counter VM loop measure under signed arithmetic | VM steps are clamped to 200,000,000,000,000,000. Contract ticks have an independent floor and can advance while steps stay fixed. A calculation over unbounded integers alone would miss wrapping. | Give BAIFAI a rule for bounded sums of remaining budgets. Require exact signed results for every intermediate, a pre-charge room check, and progress of at least one counter. Reject a missing contract charge, a changed clamp or a continuing turn with both counters unchanged. | Lean 4.37.1 checked the projected arithmetic. The guest rule and progress of every continuing VM turn remain open. Unsigned. |

The clock projection uses signed 64-bit operations for the step clamp, scaling by eight, the 500,000 floor, both sums, the four-tick offset, subtraction and zero clamp. The proof applies to every signed configuration value. For nonnegative counters within their respective caps the result lies between 4 and 1,800,000,000,000,000,004. Strict decrease requires the same configuration, both counter pairs within limits, neither counter moving backward and at least one advancing. The charge theorem proves those bounds for nonnegative increments that fit the available room and have positive sum.

The comparison with the 2.3.2 VM uses the projected configuration and counter fields. The arithmetic proof alone establishes neither the binding of a compiled graph nor the progress, resource safety or termination of every invocation of vm_chain. Five kernel-reduced examples exercise the signed extremes, both sides of the contract floor and exhaustion of both caps.

The first proof attempt left the scaled value opaque in one branch and failed to rewrite a dependent condition in another. The second proved the measure, and the third added exact charges. The final Lean source used 2,241 visible o200k_base tokens. Provider totals and earlier draft counts are unavailable.
