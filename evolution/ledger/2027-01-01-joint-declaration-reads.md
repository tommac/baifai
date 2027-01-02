# Group related declaration reads

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Read four declarations in one part request | Joint reads took 13.49 vs 34.28 ms on the Wasm backend and 333.10 vs 713.27 ms on the driver. | Group reads from a single snapshot when the complete set is already known. Check each requested body and preserve the shared edit header. Reject stale edits and never combine reads across a write. | Current CLI feature measured. Unsigned. |

Seven alternating paired medians after warmup, physical Apple silicon,
2.3.2 guest. Commands and replies measured with o200k_base.
The Wasm source 5ba459184d10 is the local dispatch candidate.
Reading forward_edge, forward_block, has_self and restart_step together
reduced 607 visible tokens to 450. On release driver 14fea798039d,
serve_init, rpc_ok, rpc_err and rpc_code fell from 632 to 559.
The requested declarations were identical. Caller and dependency notes
were grouped, so the full replies differ. No edit or proof was requested.
Harness 479 visible tokens. Provider totals unknown.

Demand: edit-in-parts

## Grouping on 81a809ac

The guest coalesces repeated paths and selectors, reuses one snapshot
and avoids rebuilding the same declaration index. Two fault injection
suites now collect each independent mutation set automatically and
submit a single checked edit. Five alternating guest trials on Apple
silicon produced identical files. Median preparation time for arithmetic
fell from 256.52 to 157.50 ms and collections from 303.34 to 172.02 ms.
Seven malformed or misdirected cases per suite and stale edits refused.
These measurements exclude compilation and proof. Combined part output
and put input fell from 3407 to 3375 visible o200k_base tokens. The
implementation diff measured 3388 including context. The driver passed
the strict-form cases but cannot exercise short-form commands. The
standalone CLI is required for the full transcript. Provider totals unknown.
