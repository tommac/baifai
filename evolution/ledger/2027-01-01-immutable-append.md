Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep exact list results affordable during self-compilation | The reference command retained duplicate list prefixes. At 3,584 MiB the 28-result self-build failed. At 8,192 MiB the [29-result build](2027-01-01-append-retention.md) failed. | Let the BAIFAI VM reuse an immutable append during a postcondition only with a verified source handle and equal final value. Preserve all ticks, errors and types. Require exact raw self-builds and reject same-length prefix substitutions, changed elements and swapped tuple fields. | Unsigned development experiment. Production integration and a proof for the executing binary remain open. |

The first isolated VM tried the third most recent slot. It reproduced
the pinned 29-result image at 8,192 MiB but failed at 3,584 MiB. This
position depends on the order of allocation. The [new version](../../compiler/successors/retention/list-push.bfc.inc)
instead inspects a returned list or the last field of a returned tuple.
It stores the source handle plus one in an unused list field. Zero
carries no provenance. The hit is independent of names, bytecode hashes
and temporary allocation order. A miss does the original operation.

The [model](../../tests/result_repeat.lean) establishes that an append
to an earlier list or the allocation of an unmarked list preserves
the provenance invariant. With a live prefix and a matching last value
a hit has the required contents. A forged mark with a wrong prefix is
unreachable in this model. The proof assumes valid addresses, immutable
contents, faithful decoding and nonwrapping handle arithmetic. It does
not identify arbitrary raw VM states with states of this model.

A first combined test used the new VM and an instrument-free preliminary
collector. It reproduced the 28, 29 and 31 result images at 3,584 MiB on
Apple silicon. The three JSON replies took 219, 213 and 213 visible
o200k_base tokens, counting their output paths and excluding final newlines.
The first two refusals at 3,584 MiB took 50 tokens each. The first
8,192 MiB success took 211. Provider totals are unavailable. The
[required replay](../../tests/result_retention.py) builds a new private
command with the [reviewed collector](2027-01-01-retained-tuples.md),
binds it to the SHA-256 of the VM and driver, checks changed results
against the reference VM and compares self-build charges and bytes.
