Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Separate a signed integer prefix from an admissible CLI integer token | The guarded parser consumes both bytes of `02` and returns 2. The CLI classifier returns kind 3. It also distinguishes `-0` by kind 2, while the parser returns 0. | Give BAIFAI a compositional result rule for a delimited byte span. Prove the positional sum, signed bounds, exact end cursor and caller classification together. Check both signed limits, the first overflow on each side, padded digits, minus zero and a nonzero start offset. Refuse an altered digit transition, comparison, delimiter test or minus dispatch. | Unsigned. The [Lean proof](../../tests/result_decimal.lean) and [guest inspection harness](../../tests/result_decimal.py) passed. A native proof rule remains open. |

The replay adds 40 named claims to the existing guarded decimal theorem
and rejects eight typed mutations. Raw success is characterized for every
signed cursor and every byte string whose length fits a signed word. The
CLI connection covers a nonempty sequence of digits, optionally preceded
by a minus, ending at EOF or before a byte outside the numeric alphabet.
It does not treat a fraction or exponent as an integer followed by a
delimiter. It establishes the token kind, not a whole-document verdict.

This relies on the pinned guarded parser and guest-assembled CLI core,
faithful inspection and SSA projection, and the modeled primitive operations.
The classifier and token dispatch expressions come from the inspected
graph. The range, fold and scanner loops are manually projected from pinned
nodes. Their rank, lookup and cursor obligations are checked in Lean.
VM execution, finite resource budgets and the use of this path by every
entry point remain open.

Failed iterations included an unsigned cursor conversion, a fold reduction
and the scanner's nonempty input proof. Six retained failing Lean logs in
`target/decimal` measured 5,629 visible o200k_base tokens. The passing
Lean template measured 10,079 tokens, the harness 2,966 and the replay
summary 57. These are local text counts and exclude provider totals.
