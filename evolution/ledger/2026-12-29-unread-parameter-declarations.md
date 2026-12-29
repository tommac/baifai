# Declaration-aware unread-parameter diagnostics

## Observation

The guest self-build reports `unread: ["env0.$2"]` for the compiler module. The generated environment name and positional parameter do not identify the declaration or its source location, so an agent must separately search candidate signatures after changing several functions. The unread analysis is useful, but its current identity is not mechanically connected back to the source declaration.

## Proposal

Report unread function parameters as structured diagnostics containing the declaration alias, parameter position, source span, and available parameter name or signature. Retain the existing aggregate `unread` field for compatibility, but add a parallel diagnostic record rather than exposing only an internal environment identifier. Host and guest compilers must resolve the same declaration and position.

## Acceptance test

Compile two functions with distinct unread parameters in one module. Each diagnostic names its own declaration and exact parameter position, with no bare `env0` identifier as the only location. A function using every parameter produces no diagnostic. JSON output is identical between host and guest, `make guide` exercises the mapping, and declaration renaming cannot leave a stale alias.

Status: proposal unsigned and unimplemented; signed population unchanged.
