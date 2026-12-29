# Variadic logical connectives

## Observation

The include-guard implementation initially assumed that `&` and `|` accepted only two operands and used deeply nested expressions. That assumption was wrong: existing BAIFAI code already calls these operators with more than two operands, and the guide's prefix-form section shows the same form. The guide also explicitly states that both operators evaluate all operands rather than short-circuiting.

## Proposal

Withdrawn. No language change is needed. Future preprocessor edits should use the existing variadic operators when all operands are safe to evaluate and should retain `if` for cases that require conditional evaluation. The earlier suggestion to add short-circuiting would incorrectly change established language semantics.

## Acceptance test

Not applicable to the withdrawn proposal. Existing `make guide` coverage remains the authority for variadic operators and their non-short-circuiting behavior.

Status: withdrawn; unsigned and unimplemented; signed population unchanged.
