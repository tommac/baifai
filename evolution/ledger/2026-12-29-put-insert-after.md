# Declaration insertion without an unchanged anchor

## Observation

Adding each focused predefined-macro test through `baifai put` requires sending the complete preceding declaration unchanged so the new declaration has an insertion point. The declaration is not part of the edit, but its full text must be copied and parsed again. This spends agent tokens, enlarges every patch transaction, and creates another chance to alter an unrelated test accidentally.

## Proposal

Add checked insertion anchors to the BAIFAI source command:

```text
baifai put FILE.bfc --after NAME < NEW
```

`NAME` must identify one existing declaration. Insert the new declarations immediately after it without requiring that declaration's source in standard input. Require the current `;; part NAME HEX` marker in the input, preserving the existing stale-read protection and file lock. Keep replacement, deletion, and insertion all-or-nothing; reject duplicate names and declarations that would change name resolution.

## Acceptance test

Insert one and several declarations after a named function and test, verifying their order and that every other source byte remains unchanged. Reject an unknown anchor, a duplicate declaration, a missing or stale marker, and a name-resolution conflict without modifying the file. Demonstrate that a changed anchor is detected between `part` and `put`, and that host and guest command behavior agrees. Update the guide and protocol examples, and measure the reduction in transmitted source text for adding `preprocess_floating_evaluation_macros` without its unchanged anchor.

Status: proposal unsigned and unimplemented; signed population unchanged.
