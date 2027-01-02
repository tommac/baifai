# Repeated execution of an unchanged module

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Reuse an existing guest process within one trust context | A twelve-run batch on the arithmetic workload fell from 4.85 to 0.91 ms per run. Reloading every time cost more on both systems programs. | Bind each request to the expected immutable artifact and policy. Reject a stale workspace after any failed load. Require unchanged per-request checks, output, limits and caller-visible metadata. Never reuse a decision to skip proof. | Existing serve measured. Transparent routing and stale protection open. Unsigned. |

Apple silicon guest 82d3cc471705, compiler e1ecab698581, release 2.3.2.
Seven rotating batches after a warmup. Each batch includes twelve requests,
startup and teardown. All runs used the ordinary checked VM. Hash the input
on each cold launch and reload, or once at the start of an immutable batch.
Recheck after the batch. Median elapsed milliseconds per request.

Each line gives cold CLI, reload per request and a single load, in that order.

- Arithmetic measured 4.8493, 1.3894, 0.9124 ms.
- Astra measured 12.3356, 14.8060, 9.4154 ms.
- Sol measured 13.1616, 15.4317, 9.8121 ms.
- Total showcase measured 5.6520, 3.5860, 1.9803 ms.

Compare program identity on load and all test objects on each run,
including outputs, steps, contract steps and any diagnostic. The showcase
kept all 24 contract steps. A one-step limit and a missing output permission
failed as expected. The RPC envelope is different. An ok reply can contain
a failed run. A failed second load left the previous module runnable.
Never proceed after a failed load. A loaded total claim was not itself a
proof. Keep verification and externally pinned edits separate. Close the
session on any change to authority, compiler, limits or immutable inputs.
The original cold website benchmark remains a separate measurement.

The timing harness measured 1,038 visible o200k_base tokens. No model
requests were made by the harness. The cost of a production adapter and
provider totals are unknown.

Demand: builds-as-programs

## Guest implementation after 81a809ac

A failed load, assembly or fork marks the existing destination as stale.
Preserve edits and save guards. Refuse execution and proof requests on
that snapshot until a successful replacement. Optional require_artifact
checks the raw bytes on load, run or export. A client must also stop on
a lost reply, parse error, process fault or allocation failure. No cache
of authorization, proof decisions, decoded modules or VM state.

The tail harness uses a dedicated process per batch. Check the load
against the immutable artifact before sending work. A separate driver
comparison on Apple silicon ran all ten tests at each of 57 step limits.
Across five alternating pairs after warmup, 223.339 ms cold versus
128.657 ms persistent, with all 570 result objects identical per batch.
This excludes the independent trace checks, which remain cold. A separate
78-request regression exercise covered destination isolation, incorrect
pins, failed replacements, refusal to fork and recovery. Driver and
documentation diff 4723 visible o200k_base tokens with context. The
load pin is optional for existing users. No change to BAIFAI programs.
Unsigned. Transparent cross-session routing remains out of scope.

The checked client and stale controls add 1600 visible o200k_base tokens
of test diff plus 427 for the frozen-command transcript. The new driver
passed deep recursion, precise contract and memory controls and all
57 independent cold traces. For a failed load, assemble and fork, the
frozen command executed the old program three times. The guest refused
all three with E_STALE.
