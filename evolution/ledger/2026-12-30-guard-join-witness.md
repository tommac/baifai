| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve a violating input through a branch join | The guest leaves the safety-only join unproven. The VM traps on caller arguments [0, 0] when the second call receives [0]. | When a guard cannot be established after a join, retain a candidate path to the call. Replay its caller arguments against the original module under the existing budget before reporting a refutation. Require separate caller and callee arguments, no claimed witness for a safe join and no certificate on exhaustion. | Proposed (unsigned). The verifier refutes the variant with a result requirement. The same body without one still has no generated witness. |

Run `python3 -B tests/guarantee_guards.py target/cli/baifai target/baifai/rebuilt.bf`.
The second guest stage `0382c69e33d8` and standalone `2318b9bd1b3c` with compiler
`e1ecab698581` agreed on all 27 distinct pure modules. Strict builds proved
8, refuted 16 and left 3 unproven. The VM reproduced all 17 fixed violations
and the 16 generated counterexamples. No violating module gained a certificate.

Two remaining refusals concern the same guarded call requiring a nonzero
second argument and a first argument other than minus one. Safety alone and
the exact output condition stayed unproven. The zero-fallback variant proved
its own requirement only. Each run checked 72 raw and 31 certified artifact
calls. The samples establish neither VM nor native refinement. No requirement
or operator policy changed.

Visible source counts with tiktoken 0.12.0 and `o200k_base` include the final
newline. The 34 retained exploratory inputs took 2,162 tokens. The draft and final test
harness took 2,425 and 2,463. Each run generated 1,682 tokens of BAIFAI across
all 27 modules, including 1,206 for refused builds. These counts exclude
prompts and replies. Provider totals are unavailable.
