Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Track missing sources explicitly | After the 42-write control passed, each typed command still accepted five false assertions on 22 inputs. A removed element and a deeply nested reference could look independent. Carrying the cutoff prevented those successes, but cost all 11 positive typed cases and 13 previous typed decisions. Output digests stayed equal on all 700. | Expose an incomplete source set in the typed graph. A stopped search must have no verified result or artifact. Test pop after consecutive stores in a list and a map, plus nested reads through depths eight, ten and thirteen. | Unsigned. Rejected for lost coverage. |

[Trials and costs](2026-12-31-alias-completeness.md)
