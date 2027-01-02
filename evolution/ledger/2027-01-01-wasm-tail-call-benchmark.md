Demand: tail-transfer-evidence

# Keep self transfers local in mixed WebAssembly modules

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Benchmark independent self and mutual recursion in one module | The swap loop slowed from 1.129 to 1.507 ms on Apple silicon with Node 24.12.0. A separate build of the same loop produced byte-identical Wasm in both releases. | Expose a checked tail-transfer plan distinguishing local back edges from mutual recursion groups. Reject a wrong argument permutation, a transfer past a pending check, or a new dispatch target outside its group. | Unsigned proposal. Speed and stack behavior are measured. General semantic preservation is open. |

Compare 7db7ff3d and 40df4c39. In the second fixture of native/wasm/test_tail.mjs
the one-million-step mutual call overflowed the old Node stack and returned
3,500,003 in the new runtime. Both builds refused contracts by default.
The timing profile explicitly omitted four contracts in that fixture and
one in the standalone control. No proof of dropped checks follows.

For the swap loop, the median of seven process medians over 1,000,001
transfers rose by 33%. The 10,000,001-transfer repeat over three processes
also regressed in the mixed module. Alone, both releases produced the same
1,912 bytes, SHA-256 prefix 31d06e0eb9f1. Group dispatch is a hypothesis.
Compare mixed and standalone loops on both versions in the same engine.
Require the mixed median to be within 10% of the standalone median across
seven paired processes, preserve the successful deep mutual run, and retain
division, non-tail, default contract refusal and wrong-result controls.
Keep the logical depth guard and permissions unchanged.

The local test harnesses paired.py, check_outputs.py, wasm_bench.mjs and
isolated.mjs measured 1,696, 654, 425 and 179 visible o200k_base tokens.
The first Wasm shell wrapper tried to assign a read-only shell variable
after Node finished. All 84 original rows were retained and checked. Both
standard suites used recorded answers. Provider totals are unavailable.
