Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Bound the memory used by exact postconditions | Adding the verified `json.push_node` result to a self-building 28-postcondition compiler caused E_RESOURCE at 8,192 MiB. The append recomputes the complete extended list. The VM retains intermediate values of successful postconditions. | Permit temporary storage for a proven pure postcondition only after establishing that every live handle, diagnostic, frame, trace and effect is preserved. Preserve every charge and failure path. Require `BAIFAI_TEST_APPEND_REBUILD=1 make self-proof` to reproduce the 29-postcondition bytes within the unchanged limit, and reject escaping references and altered counters. | Unsigned. Strict proof and four tests pass for both images. The larger self-build remains open. |

The guest produced the 180,945-byte image
`3a7b14341ef2120805c944d808bbe2c280b6ad68bd77359bab144bab804091db`
from a document with 84,464 JSON values. Its raw self-build hit the
memory limit. Removing the rotation word lookup alone in an earlier
trial did not help. The independently constructed 28-postcondition
edition reproduced itself. Its evidence cannot certify the larger
one. Repeating an append to a shared prefix can cause another buffer
allocation. We have no measured breakdown of peak memory by operation.

The refusal contained 50 visible o200k_base tokens. The failed trial and
the two distinct positive requirements remain reproducible through the
[contract test](../../tests/result_contracts.py). Provider totals are
unavailable.
