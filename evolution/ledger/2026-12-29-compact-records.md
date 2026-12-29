# Named records in compact source

## Observation

The predefined-macro table stores each entry as `(* S S [S] B)`. Adding the three-parameter ACLE version encoder requires placing its name, replacement, parameter list, and function-like flag in the correct positional fields, while consumers likewise use numeric projections. The first test run demonstrated the cost: a false fourth field made invocation expansion treat the encoder as object-like despite its nonempty parameter list. Prefix source already has named records, but compact source cannot use them; this makes table construction and edits more dependent on positional conventions than the actual data model requires.

## Proposal

Support named record declarations and field access in `.bfc`, with the same structural representation and lowering as existing prefix-form records:

```bfc
rec Macro(name:S replacement:S params:[S] function_like:B)
fn macro_name(Macro)->S:(.name $0)
```

Allow `mk Macro ...` construction and `getf` / `upd` equivalents in compact expressions. Keep structural typing, cross-syntax module identity, and existing tuple behavior unchanged. Reject unknown fields, duplicate fields, and construction with missing or extra values using the same rules in both source forms.

## Acceptance test

A guide module declares and constructs a record in `.bfc`, reads and updates fields, and round-trips through compact and prefix forms without changing behavior or module identity. Add valid empty-field-list, nested-record, and immutable-update cases plus invalid unknown, duplicate, missing, and extra-field cases. Host and guest builds agree, and `make guide` covers every accepted and refused example.

Status: proposal unsigned and unimplemented; signed population unchanged.
