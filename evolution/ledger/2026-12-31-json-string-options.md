Demand: python-spelling

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Evaluate only the options needed to quote a JSON string | Mac comparison 1c54b156b4 failed on the empty string with a 57-digit indent. Text quoted with ASCII escaping also left U+007F literal. | Derive library compatibility tests from the order of validation, conversion and allocation. Test positive and negative oversized indents, malformed separator pairs, non-string values and nested control bytes against CPython. | Unsigned local repair. |

The original returned an index-size failure. Only a top-level string bypasses indentation, after the separator pair is unpacked. Non-string inputs still evaluate indentation. The earlier exception for odd indentation was removed from the differential harness. All 17 paired calls matched on Python 3.14. The full eight-batch python_calls replay of 1c54b156b4 with guest 1cc4a0289b1515e2cca488716b95dda21d80ff13a3a4897bfb7b101ef797e25f reported zero unexpected differences. Its other recorded exceptions still apply.

Saved declaration replies cost 1,409 visible tokens, edits 890, receipts 21 and three logs including the old failure 1,046 using o200k_base with tiktoken 0.12.0. Provider totals unavailable. No population authorization.
