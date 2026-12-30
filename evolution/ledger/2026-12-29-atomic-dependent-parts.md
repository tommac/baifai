# Atomic updates for dependent declaration parts

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

Changing `PLine` and then putting a separately extracted `pp_tokens_directive` part also reapplied the part's old `PLine` dependency text, silently restoring the previous type. The type change also invalidated the extracted hash of its dependent function even though that function's own body had not changed. This required re-extraction and made a multi-declaration marker-state edit transiently inconsistent between valid `put` calls.

## Proposal

Add an atomic multi-part patch operation that reads a set of declarations together, validates all original hashes against one source snapshot, and commits all declaration and dependency changes together. Dependency declarations shown below `;; uses` should be read-only context by default, not independent replacement content. If a dependency changes, the patch should refresh affected dependency hashes internally or report every stale dependent part in one diagnostic.

## Acceptance test

Extract a type and two functions that use it, change the type and both function bodies, and apply them with one atomic command. Verify that all changes land together, no old dependency text can revert the new type, and either all hashes validate or no declaration changes. Repeat with an intervening external edit and require a complete refusal naming every stale declaration. Add equivalent coverage to the `baifai part` / `baifai put` guide and command tests.

## Compiler implementation evidence

The GNU marker slice exercises dependent changes to `PLine`, `pp_line_source_at`, and `pp_tokens_directive`. Guest self-build with cross-checking succeeded and all 90 BAIFAI unit tests passed after the structural correction; the module remains tested rather than formally proven (`total_proven:false`). The final native compiler SHA-256 is `6ac1d04a7f2f75cd55eb5880eb94d655aa4092bfacfe751cea971555d79696a8`.

Validation passed 139 end-to-end cases, 98 differential programs, 37 differential rejections, and 37 driver cases. The unchanged reviewed comparison reported 64 of 64 agreements and zero faults. The separate Lean gate passed 10 theorems with no `sorryAx` or nonstandard axioms.
