Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Bind exported evidence to each observable field | Reporting the contract counter as ordinary steps can keep a plausible total. The public export erases diagnostic details and reads output and both counters from the returned state. | Add a typed observation contract covering the value, ordered output, both charges and error class. Reject a field swap even when the counters agree in a test case. Require an explicit link to the primitive and decoder semantics for claims about all guest code. | Unsigned. The [export check](../../tests/tail_export.lean) verifies all 25 projected blocks and the [loaded controls](../../tests/tail_loaded.py) exercise concrete artifacts. General bytecode and runtime simulation remain open. |

The shared run, failed attempts and token measurements are recorded with [region progress](2027-01-01-region-progress.md).

Integration of tree a68c678911 stopped at the ledger check. The demand writer counted one row per file while the rebuild rejected multiple entries in one file. Make the BAIFAI demand writer reject a second entry before writing the index. Test a two-entry file and its split equivalent. After the split all six original rows matched byte for byte and the index counted 758 entries. The visible split and index diff before this note measured 2,606 o200k_base tokens. Provider totals are unavailable.
