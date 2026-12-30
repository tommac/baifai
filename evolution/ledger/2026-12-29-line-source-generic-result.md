# Nested generic result for line-source parsing

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The `#line` filename reader naturally returns a list of bytes or an error. Writing its result as `R<S,[I]>` produced `E_COMPACT_SYNTAX` for an unclosed generic; the equivalent `(+ S [I])` compiled and passed the unit suite. This repeats the exact parser limitation recorded in `2026-12-28-nested-generic-types.md`, in a new compiler pass, and required another edit and guest rebuild.

## Proposal

Implement the existing balanced-delimiter generic-type proposal so `R<S,[I]>` and `(+ S [I])` denote the same structural type. Until that lands, make the diagnostic for bracketed generic arguments name the valid expanded spelling directly rather than only reporting an unclosed `<`.

## Acceptance test

Add `R<S,[I]>` to the existing nested-generic acceptance cases and verify that its module, function signature, behavior, and host/guest diagnostics match `(+ S [I])`. Cover the filename reader's recursive success and error paths without a local type alias. Also test that the interim diagnostic identifies `R<S,[I]>`, suggests `(+ S [I])`, and leaves all currently valid generic forms unchanged. Update `docs/GUIDE.md` with whichever behavior is implemented.

## Compiler implementation evidence

The `#line` slice uses `(+ S [I])` and preserves the source preceding a directive, including when the directive occurs inside a function. Guest self-build with cross-checking passed; the compiler module remains tested rather than formally proven (`total_proven:false`). The final native compiler SHA-256 is `b77e1cdf6fac9179a5146e5f130e6240f35ed7bbf255a2951f98641f6863d902`.

Validation passed 90 BAIFAI unit tests, 95 differential programs, 34 differential rejections, and 37 driver cases. The unchanged reviewed comparison reported 64 of 64 agreements and zero faults. Two prior comparison attempts produced varying five-second timeouts while unrelated compiler workloads saturated the machine; direct execution of a reported case passed, and the final unchanged comparison passed without modification.
