# Account for repeated literal bytes across outputs

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Guide and challenge on the same image | The combined preview exceeded the aligned byte budget by 11,800. Moving three repeated presentation attributes to shared styles saved 46,792 bytes. | Let a bounded output report identify repeated literal spans and their exact contribution. Reject incomplete or stale reports. | Static assets checked locally. Language proposal unsigned and open. |

## Observation

The 2.3.0 guide fit the per-file update bound. With the challenge pages
from `7b43172f`, the pinned library and the reviewed Prover companion,
the 111-file preview took 5,647,896 bytes. The size check refused it.
The limit remains 5,636,096 after reserving 524,288 bytes.

The next preview kept all 111 paths. Across 44 HTML files the only
changes were the removal of the same three stroke attributes from 711
icons. The two stylesheets supply those values, including the Reader
footer which does not load the main sheet. All other bytes matched.
The result took 5,601,104 bytes after eight-byte alignment. The guide
page went from 128,753 to 123,011 bytes. The examples ran and all 1,105
library programs passed the website checks.

Across the 46 changed UTF-8 files, visible serialized text measured
1,716,246 then 1,702,776 tokens with `o200k_base`. This includes
markup and embedded data. Provider totals are unavailable. This is a
packaging measurement. It grants no deployment or execution authority.

## Proposal and acceptance test

For a bounded collection of named byte outputs, let an agent query
which source literals account for repeated bytes. Bind the report to
the output digests, lengths and alignment. Show raw repetition and
remeasure total allocation after a proposed change, including new
shared data. The report alone must never authorize a rewrite.

Reproduce both totals above and the exact occurrence count. Cover
overlapping spans, multibyte text and alignment boundaries. Change
one output, omit the companion or supply the same path twice and
require an explicit refusal. Retain the aggregate and per-file size
checks. The signed population is unchanged.
