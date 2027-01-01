# BAIFAI 2.3.1

Recheck short-form tests and pinned edits that passed under 2.3.0. Both could give a false pass.

- The short-form interpreter now rejects `? True == False`. The typed command preserves evaluation order and shared values where supported. It refuses cases it cannot lower faithfully. Check the written assertion results and the command's exit status.
- A tested name can no longer silently point at different code while its caller tests the old implementation. The command refuses changes to protected names or callers. Unrelated helper edits remain possible when their tests and contracts hold.

## Migrating pinned edits

Policy version 2 binds the names reached by approved tests. A version 1 policy returns `E_POLICY_MISMATCH`. Return to the independently approved base and its externally retained digest. Start a new enrollment with `--require-base`, keep the new policy outside the workspace, and supply it with `--require-policy` on later edits. Never enroll from the candidate or retry without a pin. Compare the returned policy and artifact digests before use. See the [operator protocol](https://github.com/tommac/baifai/blob/v2.3.1/docs/AGENT_PROTOCOL.md#pin-a-requirement-outside-the-workspace).

## Evidence and limits

The package tests exercise short-form assertions and pinned edits with each platform's extracted command and guest compiler. The release checks bind the archives to the same replayed compiler. A checked translation assumes the stated operation meanings. Full VM and native refinement, a proof of the entire checker and proofs of every application result remain open. See [verification](https://github.com/tommac/baifai/blob/v2.3.1/docs/VERIFICATION.md).

Use the Apple silicon Mac or Linux x86-64 archive. Compare its SHA-256 with `SHA256SUMS` before unpacking. The Mac package includes the native backend for rebuilding from source.
