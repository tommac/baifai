| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep the full dependency set on a shorter second read | Replaying 468 commands on 30 changes took 1,669,211 of 2,876,201 characters. The judge found 34 missed lines of 379, including 14 guide lines absent from the earlier count. | Let part refer to declarations already in the reader's cache by content ID with an explicit path to fetch any missing body. Retain all read dependencies. Replay all 30 changes, miss zero lines with at most 1,438,100 characters including retries, preserve every writeback and reject edits on stale reads. Then repeat with fresh agents and count whole bills. | Unsigned observation and proposal. The replay failed the reading target. |

The original judge on archived replies gave 1,669,147 characters. Guest
5f6e7bf reproduced 465 replies byte for byte. Four longer I/O messages on
three commands added 64 characters. All 28 saved listings counted. All
54 indexed names in four example files survived a complete part and put
round trip without changing the bytes.

List-only search chosen from the input took 1,581,073 characters and missed
51 lines. An optimistic trace-guided choice followed by 18 charged reads
covered all the lines in 1,591,436 characters. That still exceeds the cap by
153,336. The follow-ups used hindsight. Argument boundaries were rebuilt by
matching responses. The text judge can count equal lines elsewhere in a
case. Keep this as a sensitivity test and require a fresh blind replay.

Private aggregate SHA-256
2352f1e0f71add135c564d11c3dac253498cb46d491c72d8ceaba2ffeb5261c7.
No provider token counts are inferred from characters.
