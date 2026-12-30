# Record tool compatibility with release evidence

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Reproducible tokenizer setup | [Release attempt 8](https://github.com/tommac/baifai/actions/runs/52844030263) on 494fe8ea failed before the guest rebuild. The default Python was 3.15. PyO3 0.26.0 in the source build of tiktoken 0.12.0 supports through 3.14. | Let a build declare a required tool version and bind the observed version to the measurement. Test a matching interpreter, an incompatible one and missing version evidence. Only the first can yield a fresh measurement. | Release configuration aligned with the promotion check at Python 3.12. Language change proposed, unsigned. |

The tokenizer version, checks, budgets and signed population stay fixed.
The packaged README also names the input and execution boundary of totality.
With o200k_base the workflow and README measured 568 and 718 visible
tokens before the edits, then 605 and 732. Provider totals are unavailable.
A successful setup alone establishes neither a verified build nor a published
release. Check the guest rebuilds, both package tests and the provenance
records for the release commit.
