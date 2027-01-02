Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Verify both outcomes of a typed lookup | The guest proved [seven lookup contracts](../../compiler/successors/access-results.json) in the full compiler, including three missing-key sentinels and both layers of an optional integer. More complex absent values and checked replacements still blocked strict admission. | Add checked reduction of a total option-valued primitive to the native result rule. Track the container, index and payload type. Prove byte lookup and list replacement at every signed index, reject either changed operand, and require exact preservation of the whole list when absent. | Unsigned. Both [contract editions](../../tests/result_contracts.py) check stored results and require a counterexample for each new wrong implementation. No new proof rule or signed population change. |

The first byte lookup returned E_TOTAL_UNPROVEN. The broader trial
reported 18 remaining direct obligations and a dependent evaluator
refusal. Wider encoding trials in the same compiler were interrupted
after more than six minutes without a verdict. No success was inferred
from those trials. The seven selected lookups use exactly the fallback
values and successful payloads from the independent review.

The initial and broader refusals contained 180 and 1,476 visible
o200k_base tokens. The seven declarations used 1,525, the initial
integrated test 3,341 and the 27 changed implementations produced 14,585
tokens of counterexamples. The test with the review checks used 3,617
tokens and the [review](../../verification/native-result-review.md) used 1,303. These are text measurements, excluding provider totals.
