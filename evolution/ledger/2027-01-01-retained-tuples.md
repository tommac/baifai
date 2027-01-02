Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Reclaim storage without changing guest handles | The pinned 28-result compiler exhausted 3,584 MiB. Its unchanged rebuild completed under the same limit with the isolated collector. | Let BAIFAI state a relocation result for a typed graph of immutable values. Require preservation of every root, tuple field, shared prefix, list version, charge and failure response. Reject two different types, a difference in the last word, a stale forwarding address or a capacity below the used prefix. | Unsigned. Development replay only. A proof of the collector and native lowering remains open. |

## Evidence

On Apple silicon, the unmodified runtime refused the 28-result
self-build with `E_RESOURCE` at 3,584 MiB. The collector allows a
1,120 MiB half and refuses a retained size over 980 MiB. At the normal
8,192 MiB setting a separate instrumented run observed up to 1,283.4 MiB
retained after collection, including 413.0 MiB in eight-word records
tagged as sums. This is a sample of live heap size. Collection timing
depends on the configured limit. It does not measure process RSS.

Sharing adjacent tuples, trimming all list buffers with that change,
and then caching identical typed tuples alone each failed at 3,584 MiB.
An instrumented combination that trimmed smaller buffers and cached
tuples peaked at 778.6 MiB. A separate final build without instrumentation
reproduced all 180,903 bytes of
`b927650df1a9d64d3a3b3f87133d1430785f19e9c291a45872d28142f8883a3a`
at 3,584 MiB in 132,272,626 ordinary and 8,215,141 contract steps, with
the independent cross-check enabled. This evidence concerns the
28-result compiler in the original VM. It grants no evidence to a
different image or to a changed VM.

The [collector harness](../../tests/retention_gc.py) checks a private
copy of the original runtime and three complete replacement declarations.
The guest built runtime
`eb3d28f7114bdf6b967d7de968d130064cabec7d5438fe6886024af947362368`
from the prepared source. Eight controls rejected changed identities,
an in-place edit and a second application. The original and alternate
native runtimes gave identical answers for `maps 0 10` and
`versions 0 40`. The version test also agreed at 26 MiB. The controls
identify the approved text. The executions check particular examples.

## Review boundary

- The [collection](../../compiler/successors/retention/gc.bfc.inc)
  allocates 65,536 bytes from the destination half when the rounded
  old allocation reaches 64 MiB. It zeroes every word, sets the reserved
  global at offset 272 before traversal and clears it after list versions
  have been processed. A smaller collection installs zero. No guest
  handle names this scratch space. The same capacity and failure checks
  charge the allocation.
- The [tuple copier](../../compiler/successors/retention/gct.bfc.inc)
  uses the first three words of tuples of at least that width to select
  one of 4,096 two-word entries. Only a prior copy completed in the same
  collection can populate an entry. A hit requires an address inside
  the old half, identical type record, equality of **all** tuple bytes,
  and a nonzero forwarding entry. An empty entry cannot hit, even for
  type number zero. Collisions use the ordinary recursive copy. The
  collector updates both old forwarding entries. The guest retains
  each original value and handle.
- The [buffer copier](../../compiler/successors/retention/gco.bfc.inc)
  retains the used length of an owned buffer, including elements
  beyond a shorter visible prefix. For nonbyte buffers of up to
  131,072 elements the new capacity is the lesser of the old capacity
  and the used count plus one sixteenth. The old capacity must already
  cover that count. Borrowed storage still copies the visible length.
- This review assumes valid typed roots, one-word fields, immutable
  tuples, sound representation of persistent collections, stable old
  bytes and no reentrant collection in the numeric runtime routines.
  Two identical child words already name the same value and version.
  The ARM64 and x86-64 backends lower the comparison to their respective
  byte comparison routines. The Linux adapter imports this runtime.
  Only the Apple silicon runs above were measured here. No proof of
  raw memory operations, platform equivalence or general refinement is
  claimed. The released runtime and boot chain are unchanged.

The 13 local trial and control reports under `target/mem-pilot`
contained 1,879 visible o200k_base tokens including 250 in five memory
refusals. The three replacement fragments contained 1,236 and the test
harness 1,767. Provider totals were unavailable.
