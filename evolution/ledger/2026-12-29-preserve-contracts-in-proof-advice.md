# Preserve the contract in proof advice

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve the contract in proof advice | Advice could remove the property that detected a wrong result. | Separate proof probes from applicable edits. Refuse an edit that changes the requirement. | Advice tested. Typed alternatives open. Unsigned. |

## Observation

The fallback example in [the original trial](2026-12-29-preserve-the-required-fallback.md)
got a suggestion to drop the condition that distinguished the required answer
from a safe wrong answer. A separate recursion diagnostic could report a proof
after assuming an argument was nonnegative. The reply harness then replaced
`true` with that restriction and counted the narrower contract as a repair.

## Change and evidence

The BAIFAI diagnostic now directs the agent to check each return path under
the original postcondition. Advice on an impossible result asks whether each
allowed input admits a result. A successful probe with an extra assumption
about sign prompts a separate check of negative values. A step that needs
more facts can use a helper while keeping the original function's contract.
These changes affect advice only. No new verdict is granted.

In an isolated build with guest `e1ecab698581`, the diagnostic module
`e09bdea32ef3` and driver passed the guest's second assembly check. With
the original verifier, the fallback case still returned `E_TOTAL_UNPROVEN`
and asked to keep the postcondition. The revised recursion example keeps
`? true` and tests a negative index. The strict build accepted it. The
isolated native harness passed 48 sessions. The reply harness passed 81
answers, 200 value pairs, 40 random replies and 300 damaged files.

The first scratch edit reused another directory's part header and was
refused. I compared the declarations and used the copy's own header.
The first build hit the 8,192 MiB limit with a stale configured compiler.
Setting `BAIFAI_COMPILER` to the rebuilt guest as well as naming it with
`--compiler` fixed that. The first reply replay tried to insert prose into
the precondition. The revised replay checks the advice and a separate
full-domain repair.

Visible source counts use `o200k_base`. The 13 declarations before editing
took 4,166 tokens. Each of three submissions, including the stale one, took
4,108 without the part header. The initial transcript additions took 1,212
tokens, the standalone repair 155, and the revised transcript additions
259. Counts exclude prompts, command output and harness overhead. Provider
totals are unavailable.

## Proposed language improvement and acceptance test

Distinguish an explanation, a restricted proof probe and an applicable edit
as separate typed alternatives in the diagnostic reply. An automatic edit
must keep the supplied contract and be rechecked on the full allowed domain.
For the negative-index example, require a probe to identify the remaining
negative case. A caller asking for an automatic edit must get either the
full-domain repair with a replayed proof or no edit. Substituting a stronger
precondition or deleting the fallback requirement must fail this test.

Status: diagnostic wording implemented and tested locally. Typed advice
remains an unsigned proposal. No signed population change.
