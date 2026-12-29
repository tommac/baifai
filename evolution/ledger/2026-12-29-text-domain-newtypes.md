# Newtypes for textual domains

## Observation

The builtin macro table uses `S` for macro names, replacement-token sequences, source paths, C type spellings, and string-literal tokens. Character-related aliases add more same-typed fields to this convention. A swapped name and body, or a C type spelling passed where a quoted format string is expected, remains well typed and can only be caught later by expansion tests. The existing checked-newtype proposal addresses integer index domains but does not state how textual domains should be separated.

## Proposal

Extend checked `newtype` declarations to `S` and other immutable value representations, with explicit constructors and projections and no runtime representation change. For example:

```text
newtype MacroName = S
newtype MacroBody = S
newtype CTypeSpelling = S
newtype CStringToken = S
```

Do not infer conversions merely because two domains share representation. Validated constructors can compose with these types when a domain also has a grammatical invariant, but ordinary unchecked text domains should still prevent accidental argument interchange.

## Acceptance test

A guide program constructs each text domain and passes values through lists and tuples without coercion. Passing `MacroName` where `MacroBody` or `CStringToken` is expected is rejected by host and guest compilers, while explicit projection and reconstruction round-trip exactly, including UTF-8 and embedded null bytes. Generated host and guest artifacts agree with plain `S` representation, and `make guide` covers the rejection cases.

Status: proposal unsigned and unimplemented; signed population unchanged.
