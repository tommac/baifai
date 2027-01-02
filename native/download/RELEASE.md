# BAIFAI 2.4.0

The guest groups repeated declaration selectors in one `part` request. Native compilation avoids scanning unrelated instructions and looking up unused diagnostic names. The source verification suite runs independent guard checks concurrently.

For repeated execution in `serve`, wait for a successful `load` and check the program identity before sending `run`. Optional `require_artifact` pins the exact module bytes on load, run and export. A failed workspace replacement preserves unsaved work and blocks stale execution with `E_STALE`. Save and reload before continuing. Every run retains fresh limits, permissions and checks.

## Verification inherited from 2.3.3

The verifier now proves additional loop and result obligations. The source checks exercise all 176 loop headers and 182 functions in a guarded compiler candidate, including a fix for the forward-reference termination failure in `wire.parse_type`. The checks reject deliberately incorrect verifier and compiler bodies.

The downloads retain the pinned v3 guest compiler. It still has four direct strict-check refusals, including the type traversal counterexample. The candidate and the independent equations checked in Lean do not replace that compiler or supply native postconditions for every function.

## Tail calls inherited from 2.3.2

The guest VM handles self and mutual [tail calls](https://github.com/tommac/baifai/blob/v2.4.0/docs/LANGUAGE.md#tail-calls) in a loop. Every logical call still counts toward `--max-depth`. Traces and pending postconditions can retain data.

Both native backends follow longer forwarding paths. A failing recursion measure must still trap. The WebAssembly backend in the source tree handles cross-function transfers and refuses contracts by default. Execution tests leave general compiler and VM refinement open.

## If upgrading from 2.3.0

Recheck short-form tests and pinned edits that passed under 2.3.0. Both could give a false pass.

- The short-form interpreter now rejects `? True == False`. The typed command preserves evaluation order and shared values where supported. It refuses cases it cannot lower faithfully. Check the written assertion results and the command's exit status.
- A tested name can no longer silently point at different code while its caller tests the old implementation. The command refuses changes to protected names or callers. Unrelated helper edits remain possible when their tests and contracts hold.

## Migrating pinned edits

Policy version 2 binds the names reached by approved tests. A version 1 policy returns `E_POLICY_MISMATCH`. Return to the independently approved base and its externally retained digest. Start a new enrollment with `--require-base`, keep the new policy outside the workspace, and supply it with `--require-policy` on later edits. Never enroll from the candidate or retry without a pin. Compare the returned policy and artifact digests before use. See the [operator protocol](https://github.com/tommac/baifai/blob/v2.4.0/docs/AGENT_PROTOCOL.md#pin-a-requirement-outside-the-workspace).

## Evidence and limits

The package tests exercise short-form assertions and pinned edits with each platform's extracted command and guest compiler. The release checks bind the archives to the same replayed compiler. A checked translation assumes the stated operation meanings. Full VM and native refinement, a proof of the entire checker and proofs of every application result remain open. See [verification](https://github.com/tommac/baifai/blob/v2.4.0/docs/VERIFICATION.md).

Use the Apple silicon Mac or Linux x86-64 archive. Compare its SHA-256 with `SHA256SUMS` before unpacking. The Mac package includes the native backend for rebuilding from source.
