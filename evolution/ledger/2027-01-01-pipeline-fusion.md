# Check list fusion before eliminating intermediate storage

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Compare a staged map, filter and fold with one accumulator | Existing native range lowering checks for a single use. A pipeline also changes the order of calls. | Permit internal fusion only with independently checked equivalence for the actual operators. Keep the staged code when proof or cost evidence is absent. Test empty, all and no matches, wrapped arithmetic, shared lists, captures, traps, contracts and insufficient limits. | Investigation only. Unsigned. |

Start with a single-use built-in integer pipeline and callbacks with no
effects, traps or divergence. Prove the loop invariant after each prefix,
including accumulator order, exact callback arguments and captures. Keep
the original program identity, proof requirements and logical resource
accounting. Reject any rewrite that can change the first error, witness,
trace, effects or enforcement of limits. A successful run on one input
cannot certify a general transformation. No language or syntax change.

Demand: folds

## Evidence on 81a809ac

Apple silicon, native backend d7cd66ad0ceb. Take the integers from 0
through 9999, increment with wrapping addition, keep even values and sum
with wrapping addition from zero. Compare the staged pipeline to folding
the range once with the composed step. Both returned 25005000. Median
wall time including process startup was 17.068 vs 3.177 ms, peak resident
memory 159.55 vs 1.42 MiB, over seven alternating pairs after warmup.
These are native measurements of two hand-written fixtures. The large
allocation warrants a separate investigation of collection construction.
Do not extrapolate the ratio beyond this workload.

The strict guest comparison 3475ee4bf893 passed eleven cases including
empty lists, duplicates, negative values and wrapping boundaries. The
full output tuple contracts of the native timing programs remain open
(E_TOTAL_UNPROVEN). The independent arithmetic formulation of keep_sum
also remained open after inlining. The compositional postcondition
checked against the increment, predicate and sum contracts succeeded.
The first fixtures had an extra closing parenthesis. Larger runs were
stopped to bound memory use. All provider totals are unknown.

A failing control is essential. Map checked 1/x over [1, 0], keep positive
values, then fold checked addition starting at signed i64 MAX. The staged VM
reports E_DIV_ZERO in the second map call. The manually fused VM reports
E_OVERFLOW on the first addition. Strict verification refused both unsafe
programs. Purity alone cannot authorize this optimization.

Visible o200k_base tokens for the two native timing sources were 231 and
271. Keep the 40-token manual rewrite out of the user program. The paired
guest test used 867, the trap test 239 and the timing harness 752.

Across all attempts, including malformed, failed and stopped programs,
3912 BAIFAI source tokens and 965 Python harness tokens, excluding shell
commands. The 50000 series was cancelled before sampling and the million
element repeat series after warmup. Retiring those executables produced
file-not-found errors in the harness. Neither size informs this result.

## A more focused candidate

The filter helper in the guest artifact issues list_push before sel,
including when the element is rejected. Native push can append in place
only when the logical and backing lengths agree and capacity permits.
Discarding a speculative append can therefore force a later prefix copy.
Across three rotating trials after warmup with 10000 elements and 5000
survivors, keeping the first half took 21.52 ms and 200.86 MiB. Keeping
the last half took 2.94 ms and 1.98 MiB. Alternating took 16.07 ms and
159.55 MiB. Output sums were 12502500, 37502500 and 25005000 respectively.
Test conditional append at the exact single-use generated push and
selection first. Preserve stage order, sharing, allocation failures,
accounting and contracts, and refuse optimization without evidence.

The five-element first-half test initially expected zero and failed.
The independent sum is 15. Rebuilt and checked the corrected fixture
before measuring. The three full tuple postconditions remain open.
Including this follow-up brings all source attempts to 4854 BAIFAI
and 2371 harness tokens by the same method.

A seven-pair control retaining the last half found no speed benefit,
2.665 ms staged vs 2.758 ms manually fused. Both returned 37502500.
Peak resident memory was 1.984 vs 1.422 MiB.
