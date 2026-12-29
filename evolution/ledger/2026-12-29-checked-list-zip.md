# Checked list zip

## Observation

Sized integer formats form parallel families: signed macro names pair with `ld` / `li`, while unsigned macro names pair with `lX` / `lo` / `lu` / `lx`. Generating such predefined-macro entries from separate name and replacement lists currently requires an index-based recursion with checked `list_get` at every step, or duplicating every table entry. BAIFAI has `map`, `filter`, and `fold`, but no operation that safely combines two lists by position.

## Proposal

Add a checked primitive:

```text
list_zip([A] [B])->R<S,[(* A B)]>
```

It pairs elements at equal positions and preserves order. Unlike truncating zip operations, unequal lengths return a diagnostic identifying both lengths, so a missing macro definition cannot silently drop part of a family. Both inputs remain immutable and reusable.

## Acceptance test

Cover empty, singleton, and multi-element inputs, including structured values and generic type instantiation. Verify order and tuple contents, prove both inputs unchanged, and test both mismatch directions with exact diagnostics. Include a sized-format family whose names and replacements are zipped into the expected entries, require host and guest results to agree, and add all examples and rejection cases to `make guide`.

Status: proposal unsigned and unimplemented; signed population unchanged.
