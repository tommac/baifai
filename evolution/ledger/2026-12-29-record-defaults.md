# Checked compact-record defaults

## Observation

The exact-width constant family adds eight object-like and eight function-like predefined macros. Every object-like entry repeats an empty parameter list and `false`; every function-like entry repeats its kind explicitly. The proposed compact named records would remove positional projection hazards, but construction would still repeat these invariant fields throughout the large predefined-macro table. That repetition adds tokens and makes a family-wide change needlessly expensive.

## Proposal

Extend the proposed compact named records with checked default field expressions, using trailing defaults so existing positional construction remains unambiguous. For example:

```text
record Macro(name:S body:S function:B=false params:[S]=(list_new S))
```

A constructor may omit only a suffix of fields that all have defaults; supplied arguments retain their positions and override the defaults. Default expressions must be pure and well typed in the declaration context. Keep ordinary tuple-based declarations and all existing record constructions unchanged.

## Acceptance test

A guide program constructs a record with no omitted fields, one omitted field, and all trailing defaulted fields omitted, checking every resulting value. Omitting a non-trailing or non-defaulted field is rejected, as is a default of the wrong type or one with an effect. Explicit empty and false values remain distinguishable from omitted arguments. Host and guest compilers produce equivalent modules and diagnostics, `make guide` covers each boundary, and the predefined-macro fixtures distinguish an empty suffix definition from an undefined macro.

Status: proposal unsigned and unimplemented; signed population unchanged.
