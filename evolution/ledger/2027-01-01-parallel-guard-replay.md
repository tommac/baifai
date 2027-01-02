# Run independent proof checks concurrently

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Schedule independent strict builds | 27 fixed guard programs took 419.6 ms with one worker, 219.3 with two and 119.1 with four. | Allow independent build steps with disjoint outputs to run within a shared worker and memory budget. Repeat every check. Require identical ordered replies, refusals, exit statuses, proof scopes and artifacts. Refuse incomplete sets, stale evidence and output conflicts. | Test harness only. Unsigned. |

Physical Apple silicon, 2.3.2 guest 82d3cc471705, compiler e1ecab698581.
Use tests/guarantee_guards.py to establish all 27 references with their
original checks, including fixed VM witnesses. Time only the subsequent
build-total --no-cache --full --json checks plus output comparisons.
Each job used a separate process and output name. Rotate the order of
worker counts. One warmup and seven timed batches per worker count.
The medians include pool startup and teardown.

Eight proven, sixteen refuted and three unproven in every batch. Entire
stdout and stderr streams, exit statuses, the absence of files on failure,
and all eight certified artifacts matched byte for byte. There were no
new agent requests, flags or source tokens. This improves throughput
across modules. A single proof was not split. Concurrent peak memory
was not measured, so available headroom must bound the pool.

Local harness 629 visible o200k_base tokens. Provider totals unknown.

Demand: builds-as-programs

## Replay on 81a809ac

Implemented for all 27 independent guard chains in the verification harness.
Five alternating full replays after warmup on Apple silicon took a median
of 1.230 seconds serial and 0.502 with four workers. All 12 reports match
89a8c71f7c16561c918f92451e3f32cd86ab225489c7280772f37cc382b72c62,
including 72 raw and 31 certified witness calls. Toolchain digests checked
before and after. The implementation diff cost 651 visible o200k_base
tokens, including context. No failed guard runs. Provider totals unknown.
