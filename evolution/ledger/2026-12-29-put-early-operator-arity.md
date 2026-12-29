# Validate operator arity during `baifai put`

## Observation

A multi-declaration conditional-preprocessor edit was accepted by `baifai put` even when a changed `if` had two or four operands. The error appeared only in the subsequent assembly pass. Several large nested declarations also required repeated `part` inspections to locate the malformed branch. This interrupts an agent's edit/check cycle and makes a textual delimiter repair more likely to change the wrong branch.

## Proposal

Make `baifai put` validate built-in operator arity and declaration boundaries for every changed declaration before writing any of them. Report the declaration, source-relative line and column, expected operand count, and actual count. Keep the existing all-or-none CAS guarantee. Do not silently discard trailing closing delimiters; diagnose them with their exact location.

## Acceptance test

Given a temporary copy of a valid `.bfc` module, feeding `fn f()->I:(if true 1)` through `baifai put` must fail atomically with a diagnostic naming `f` and the `if` arity, leaving the module byte-identical. Feeding a four-operand `if` or a declaration with an extra trailing `)` must do the same. A valid multi-declaration edit must still succeed atomically and preserve unchanged declarations byte-for-byte.
