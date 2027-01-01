Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve an explicit argument even when a value is found | A typed lookup selected a present tuple and skipped division by zero or a missing-key lookup in its default. Pop, setdefault and next could also skip the failure. | Distinguish evaluated call arguments from deferred alternatives in the lowered representation. Probe both a successful lookup and a miss, ordered maps, nested defaults, failed replacement and an iterator with a default. Require the same first failure and forbid any artifact on a false assertion. | Unsigned repair under test. |

The compact get_or remains lazy. Short map lookups with explicit fallbacks call a strict wrapper, ordered maps use their strict helper and indexed values use the existing list wrapper. Guest f0e65dbce087fe8433e482cd0e8f988b3a47f13d600e17b9f5a8ced45090e15a reduced wrong typed acceptances on 31 negative controls from ten to five, in both check and compile. It also restored the correct nested expected failure. This change alone leaves generator order and the interpreter verdict unresolved.

There were 1,506 input tokens over 50 cases. Replies in plain, check and compile respectively were 952, 9,421 and 9,421 before and 952, 9,539 and 9,539 after. Eleven saved declaration and passage views cost 4,467 tokens, a saved wrapper edit 76 and two receipts 25. Counts use o200k_base in tiktoken 0.12.0. The inline text replacement arguments and provider totals are outside these counts.
