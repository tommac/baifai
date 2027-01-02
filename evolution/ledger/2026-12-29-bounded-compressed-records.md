Demand: memory-limits

# Bound record sizes when reading compressed training data

## Observation

The external BAIFAI adapter test harness checked both compressed JSON Lines files in `Baifai/baifai-code-library` at `dd5d1d261dc2dd5a38529f05b6b25fa8796a18fa`. The core stream contains 1,105 records in 233,542 compressed bytes and 1,748,218 decoded bytes. The generated stream contains 8,954 records in 1,713,426 compressed bytes and 16,830,943 decoded bytes. The longest lines including LF measure 34,299 and 2,898 bytes respectively. A 32 KiB record limit would reject valid core data.

Reading one record at a time suffices to compare every decoded source with the exact published UTF-8 length and digest. A separate adapter path requires intact examples. Replacing an oversized record with its prefix would corrupt that test. The guest `target/cli/baifai` identified itself as 2.2.0. Its `schema` and `schema --compact` outputs list no gzip, deflate or JSONL operation. This checks public schema exposure only.

## Proposal

Expose a pure, bounded fold over gzip-compressed lines of bytes. Require explicit limits on compressed input, total decompressed bytes, line bytes and record count. Return a typed error identifying the exceeded limit or malformed stream and the record index. Permit no partial success on a bad trailer. Preserve source bytes exactly and leave JSON parsing, digest validation and external read permissions to the caller.

## Acceptance test

Run the same fixtures on host and guest. With a 64 KiB line cap, a 2 MiB input cap, a 20 MiB output cap and 10,000 rows per file, recover all 10,059 records in release order, matching each published source digest. Tighten the core line cap to 32 KiB and require a deterministic length error. Cover truncated gzip trailers, bad CRC, an oversized final line without LF, empty input, split UTF-8 sequences and a stream exceeding the expansion budget. Require agreement on the first failure and no returned accumulator on error.

## Evidence

Three external notebook revisions contained 2,475, 2,479 and 2,492 visible Python lexical tokens using Python 3.9 `tokenize`, excluding comments, layout and end markers. Provider token totals are unavailable. The final default path checked 10,059 records, selected 9,954 with the strict totality label and reserved 942 eligible examples across two families. Deliberate rejection fixtures covered a bad compressed digest and a one-token limit. Offline stand-ins exercised the optional training control flow. No model weights were downloaded, no actual training ran and no inference token counts are claimed.

Unsigned language proposal. No implementation or signed population change.
