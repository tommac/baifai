Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Distinguish compiling a proposed compiler from proving its own execution | Three [translation replays](../../tests/result_translation.py) checked 641 regions. One output proves its append result but exceeds the memory limit on its own source. | Provide a native receipt type with separate identities for translator, input and output. Grant a self-build only when the translator and output are the same bytes. Reject a changed digest, missing proof field, truncated record or attempt to promote a translation into a self-build. | Unsigned. External replay and receipt checks exist for these three builds. Native receipt validation and universal compiler correctness are open. |

A positive row count by itself would accept a smaller positive count.
The test now compares it with the execution recording. It also checks
the size and identity of each output against the two independent builds
and the recorded result. The first successful replay produced 2,628
visible o200k_base tokens, including build output. The final test used
1,257 tokens. Provider totals are unavailable.
