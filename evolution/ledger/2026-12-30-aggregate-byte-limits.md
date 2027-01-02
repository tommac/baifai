Demand: memory-limits

# Check the combined byte budget of a complete set of outputs

## Observation

A static challenge announcement grew the homepage from 30,755 to 31,168 bytes. Removing just its 413 bytes recovers the earlier homepage byte for byte. The full checked build with the companion site and library grew from 5,635,096 to 5,635,504 bytes. The site's eight-byte alignment accounts for the 408-byte increase. A raw sum of the new files gives 5,635,135 bytes and overstates remaining space by 369 bytes. A deployment that replaces only six files on the previous site is another distinct byte set.

## Proposal

Support an exact, checked fold over the final values of a keyed set of byte strings. Give the evaluator a per-value limit, a combined byte limit, an alignment and an entry limit. Accumulate both raw and individually aligned sizes. Report the final count and byte sum, or a typed error naming the first failing bound. Account for replacements only once. Require explicit decisions on duplicate keys before calculating the sum. Do not infer a grant to write anything.

## Acceptance test

Check the 111-file candidate under a 5,636,096-byte cap with eight-byte alignment. It leaves 592 bytes. A unique 592-byte value should fit and a 593-byte value should fail after rounding to 600. Test a same-length replacement at the limit, a duplicate key without a policy, multibyte UTF-8 data and integer overflow. Reject an incomplete set. Compare against independent byte counts on the exact output files. The result describes these bytes only and says nothing about the state of a running server.

## Evidence

The existing site checker measured both builds and validated all internal links. The guest schema inspected on the build of 0e2474c lists no dedicated aggregate byte budget check. A combination of existing operations may suffice. This is an unsigned proposal. No new operation, capability or limit is implemented here.

The visible homepage HTML measured 10,699 and 10,806 o200k_base tokens before and after the announcement. Provider totals are unknown. Local checks ran on Apple silicon. The production connection failed during read-only preflight, so no live outcome is inferred.
