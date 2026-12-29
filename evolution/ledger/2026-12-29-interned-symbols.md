# Interned source symbols

## Observation

`pmacro_find_from` compares the requested macro name with each entry using structural string equality. As predefined target families grow, the same identifier bytes are repeatedly stored and compared during lookup, conditional evaluation, and dependency traversal. Closed-table specialization can reduce the number of probes, but each remaining probe still treats identifier text as an arbitrary `S`.

## Proposal

Add an immutable `Symbol` representation for interned UTF-8 source identifiers, with explicit `symbol_from_str` and `symbol_to_str` conversions and content-based equality. The runtime may hash-cons symbols so equality uses a stable process-local handle after interning; hash collisions must still compare the underlying bytes. Handles are never serialized as stable identities and do not affect module IDs or reproducible output.

Keep textual-domain types orthogonal: a `MacroName` newtype can wrap a `Symbol`, while replacement text and paths remain ordinary strings unless their own domain calls for symbols. Closed-table lookup can then compare handles without exposing interning semantics to user programs.

## Acceptance test

A guide program interns equal and distinct ASCII and UTF-8 identifiers, including two forced hash-collision cases, and obtains the same equality results as direct string comparison. Round trips preserve exact text, serialized modules contain canonical text rather than process handles, and host and guest module IDs agree. A benchmark measures macro-lookup steps and allocations, while all predefined-macro differential outputs remain unchanged.

Status: proposal unsigned and unimplemented; signed population unchanged.
