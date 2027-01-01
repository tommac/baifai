Demand: short-form-replies

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep the displayed failure separate from its cause | The parent gate changed three exact outputs and one iterator refusal. A replay of those four plus a combined show and assertion example passed, using 222 visible program and reply tokens. The detailed type suffix still matched in the written test. | Represent the cause and the displayed line as separate fields. Test the same out-of-range read in both forms, ordinary fail text ending in the suffix and a restartable iterator. Keep the canonical diagnostic format reserved in the meantime. | Unsigned. Guest development check. |

[Trials and costs](2026-12-31-alias-completeness.md)
