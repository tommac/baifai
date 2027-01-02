# Direct branches and local restarts in WebAssembly

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| WebAssembly forward transfers and local restarts | Direct branches alone left mixed self calls about twice as costly as standalone in a first trial. The local restart brought them within 1% in the final run. | Extend the language's proof support for byte equality, concatenation and case splits over checked results. Replay all three routes below independently, including a cycle that combines them. Reject missing group targets and all four mutations. | Backend implemented. Execution and byte checks pass. Arithmetic and full correspondence proofs remain open. Unsigned proposal with no change to the signed population. |

## Required checks

- A later block already has an enclosing label. Give the checker a rule
  for label depths. A branch to a later target must skip exactly depth
  minus (size minus target) labels. Refuse an underflow, an out-of-range
  target or an extra label.
- Incoming tail calls can put a self-recursive function in the shared
  dispatcher even when its own CFG only moves forward. Verify the local
  restart against the original target and simultaneous argument assignment.
  Keep ordinary back edges on the general path. Reject a wrong swap, lost
  trap or skipped caller work.
- A later function entry can be reached directly after parameter
  assignment. Earlier entries still need the shared loop.

## Measurement

The baseline is release 2.3.2 at 40df4c39. The guest CLI 82d3cc471705
and rebuilt compiler e1ecab698581 assembled the backend and cross-checked
its build. Candidate backend source SHA-256 starts 5ba459184d10.
Both backend versions received the same checked inputs. The second fixture in
native/wasm/test_tail.mjs is dc91fce3b54c. Its standalone rotate control
is 0c36baef4b2f. The mixed output changed from fb018064d55c (2,742
bytes) to be9414215f57 (2,663). Standalone changed from 31d06e0eb9f1
(1,912) to d8a64b07e9c2 (1,884). Zero unsupported instructions.

Node 24.12.0 on physical Darwin arm64, elapsed milliseconds.
Each pair gives the release and candidate medians, respectively.
Each value is the median of seven fresh process medians with 12 timed
samples per arm, alternating or rotating order. Discard two warmups
for the short runs and four for the long runs. Check every result.

- 1,000 calls of entry(1000) took 1.7468 and 0.3666 ms.
- Mutual entry(1000000) took 1.7304 and 0.3463 ms.
- Mixed rotate(1000001,5,6) took 1.6901 and 0.2853 ms.
- Mixed rotate(10000001,5,6) took 16.8437 and 2.7972 ms.
- Standalone rotate(10000001,5,6) took 12.4424 and 2.7790 ms.

Mixed self calls were 0.65% above standalone on elapsed time and 0.67%
on thread CPU time. An earlier, busier seven-process run with identical
Wasm measured 3.1425 vs 3.0313 ms (3.67%) and 2.9625 vs 2.9150 ms
of thread CPU time (1.63%). Both meet the 10% target. These are
microbenchmarks on one engine. They exclude build and startup time.

## Boundaries and controls

The engine still uses MVP plus bulk memory. No runtime tail-call extension
or additional permission is needed. The default build refused contracts
and left no output. Timing deliberately dropped four contracts for the
mixed module and one for the standalone control. Omitted checks carry
no guarantee. VM logical depth and fuel accounting are unchanged.

The Node harness also passed with a 256 KiB stack setting. It covers a
million alternating transfers of differing arity, self and cross edges
from the same function, a live caller, parameter swaps, a real CFG back
edge, match payloads, non-tail work, division traps and forwarding through
40 joins. The added fixture drops eight contracts only after refusal.
A separate 256 KiB Node run completed 100,000,000 mutual and mixed
steps, the retained caller and 100,000,001 swaps. The ordinary recursion
control reached the stack limit as expected. Across 1,792 comparisons of
the added fixture (acbea66e312c), the release and candidate agreed for
depths 0 through 255, including arguments near both signed 64-bit limits.

Four separate guest mutations failed their expected byte or layout checks.
They disabled local restart, omitted the extra loop depth on exit, routed
an absent target to pc zero, and advanced the direct branch one label too far.

The project tail, guarantee and self-proof gates exercise existing bounded
claims. The backend's separate strict-total check remains open. The
baseline reported 41 counterexample diagnostics and 16 unproven. The
candidate reported 36 and 21. The refuted helper names are a subset of
the baseline set. Counterexample sampling can change with module IDs.
There is no general stack or semantic refinement proof. Preserve the exact
postconditions for forward_depth, has_self and restart_step. Their proofs
remain open, and blocks_code and node_code exceed the checker's path
budget. Prove the fixture's mutual result, loop and retained caller result
as well. A truth-table expression proved forward_edge where direct boolean
equality did not. The mutation accepting equal indices was refuted.

## Iteration record

Local visible o200k_base token counts for the successive edited BAIFAI
declarations were 343, 2,510, 2,587, 3,314, 1,127 (controls) and 1,242.
The final source, test and manual diff measured 7,212. The new fixture
measured 717. Helper and arithmetic probes measured 3,438 and 3,863
including unsuccessful proof attempts. The four mutation inputs measured
2,212. The small-stack differential harness measured 362.
Baseline adaptation, paired CPU harnesses and timing checks
measured 547, 613 and 387. These counts overlap and exclude provider
overhead. Provider totals are unavailable. A nonportable sed expression
failed before execution. The first scratch replay included a caller comment
and put refused it. Replaying just the declarations matched byte for byte.

The first index check rejected the missing demand link. Regenerating
the index with the existing demand updated its row count from three
to four. The demand for checked live-frame evidence is still open.

## Integration on 2.3.3

The guest command 5fd5144543c7 and compiler e1ecab698581 on 81a809ac
reproduced all 90,576 backend bytes (SHA-256 prefix 360d0fff69e0).
The four backend tests, tail checks, guarantees, self-proof regression
checks and guide passed. The demands checks passed while probe 199
again reached its CPU limit. The full release gate is separate.

With this verifier, the unchanged backend produced 41 counterexample
reports and 14 unproven diagnostics. The candidate produced 36 and 17.
No new helper name had a counterexample. The new unproven diagnostics
by name and code concern blocks_code, forward_depth and node_code.
The strict build refused both modules. Missing diagnostics for has_self
and restart_step give no independent proof of either result.

The declaration replay used 4,863 visible o200k_base tokens and returned
169. The guide diff used 255. These overlap the original edits. Provider
totals are unavailable. A shell variable conflict stopped the first
test wrapper before any checks ran. The rerun used one job at a time.

GitHub run 53243280984 rejected the original ledger layout. The parser
requires one proposal per file and treats every pipe-delimited row as a
proposal. The corrected record keeps the three cases and all timings
under one proposal. The parser and its negative controls are unchanged.

Demand: tail-transfer-evidence
