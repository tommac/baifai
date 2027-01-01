Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Derive the returning-edge variant from the charged transitions | A signed decrease theorem can leave the caller supplying the entire execution path, including every decrease. A positive debt may also exceed the maximum signed value. | Give the BAIFAI verifier a compositional rule for a pair of bounded counters, a separate deferred charge and a caller stack. Infer the stack bound from one push at most per decreasing turn. Reject cross-wired counters, a skipped call tick, a wrong saturation comparison and an unpaid terminator in the [turn checks](../../tests/tail_turn.py). | Unsigned. The [turn theorem](../../tests/tail_turn.lean) derives the path and the [region proof](../../tests/tail_region.lean) checks the counter obligations at arbitrary finite nesting depth in the interpreter projection. Native synthesis remains open. |
| Bind exported evidence to each observable field | Reporting the contract counter as ordinary steps can keep a plausible total. The public export erases diagnostic details and reads output and both counters from the returned state. | Add a typed observation contract covering the value, ordered output, both charges and error class. Reject a field swap even when the counters agree in a test case. Require an explicit link to the primitive and decoder semantics for claims about all guest code. | Unsigned. The [export check](../../tests/tail_export.lean) verifies all 25 projected blocks and the [loaded controls](../../tests/tail_loaded.py) exercise concrete artifacts. General bytecode and runtime simulation remain open. |

The first saturation proof lacked the signed input bounds. The first path proof
misidentified a case equation. The first region trial failed at the arena update.
A later trial exhausted kernel reduction while unfolding the whole loop at a
callback boundary. Factoring out the option elimination made the dependencies
explicit. The first two combined mutation runs hit reduction limits on the signed
words or the invocation engine. Both runs failed. Checking the same equations
with protected reductions on the positive and negative paths isolated the intended
equality failures. The arithmetic and invocation theorems check those dependencies
separately. No runtime or proof limits changed.

Measured visible text with o200k_base on the working revision before the final
integration. The turn, region and export test sources contained 5,699, 10,202
and 3,667 tokens respectively. Six retained diagnostic logs contained 10,298
tokens. Two passing control summaries contained four tokens. These measurements
exclude model internals and do not estimate provider totals.
