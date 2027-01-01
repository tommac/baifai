Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Compose proofs before expanding larger call graphs | Expanding the declaration parser exhausted the strict check. | Report per-goal work and replay each dependency. Reject a substituted conditional proof. | Composition order checked. Full cost and proof traces remain open. Unsigned. |

# Reuse safety proofs before expanding calls

The repaired type traversal let verification reach a new part of the dependency graph. The strict check for its enclosing compiler exceeded 180 seconds. The closed subset also timed out. Splitting the imported declarations isolated the problem in `wire.parse_decl`. The isolated read, type list, instruction, block and region checks passed, while that declaration exhausted the 26-second experiment.

For multi-block safety goals, the guest now tries to compose unconditional callee proofs before symbolically expanding their implementations. This requires the existing ADT tactic permission. It leaves finite-domain checks, mandatory VM refutation, the permissible inputs, result requirements and resource budgets unchanged. The trial checked the declaration and all dependencies in 0.31 seconds. Its full guest trial reported 154 proofs on the 182-function successor and refused the other 28.

Add verifiable per-goal work counters and proof dependency traces to the guest. Require an independent replay of the actual call graph at the same budget, preserve all 146 original safety proofs and 154 successor proofs, and refuse a missing, altered or conditional callee. Named closure checks are implemented. Work counters and general trace replay remain open. Unsigned.

On Apple silicon the timed-out Lean gate, separate successor and closure failures logged 746, 600 and 610 visible o200k_base tokens. A split trial logged 95. The ordering trial used 650 tokens for the changed function and returned reports of 2,470 and 17,669 tokens. Provider totals are unavailable. Wall times from this busy machine do not establish relative performance.
