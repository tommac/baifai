# BAIFAI OS iteration feedback

Local development evidence for the [evolution protocol](../docs/EVOLUTION.md). The [machine-readable proposals](os_feedback.json) feed an unsigned draft on each OS build. Instruction projections are hypotheses. Only the observed counts and the test results are measured.

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Guest compilation | The old assembly path bypassed the guest. Compact input is now cross-checked before writing. | Provide typed compiler input for already lowered graphs. Preserve the executable and diagnostics with fewer compilation steps. | proposed |
| OS primitives | All ten bundles passed. The evaluator still generates 896 repeated call and assertion expressions per answer. | Add a typed table of test inputs and expected outputs. Require row-specific failures and fewer guest steps. | proposed |
| OS compact syntax | Both normalized submissions saved 24 answer tokens with identical guest bytes. A manifest mismatch failed the first documentation check. | Generate a small tested guide from the compact operator declarations and reject stale examples. Measure onboarding tokens. | proposed |
| Signed request audit | Six genes passed executable probes. Two signed requests have helpers and pending native operations. | Track partial operations individually so a helper cannot imply complete native support. Require a probe for each operation. | proposed |
| Kernel fields | Four replacements construct a job. A misplaced delimiter failed the first build. | Add checked packed records and variant payload types. Reject overlaps and preserve the mailbox and recovery trace. | proposed in wire.packed_record |
| Native kernel | The emitter has 68 SSA instructions. Rebuilding requires a 22-way eager selection for each word. | Lower small integer dispatch to a checked table. Require every word to match the reference and invalid forms to fail. | proposed in wire.integer_dispatch |
| Hardware access | An ingress request now yields a timer sample and is denied transmit rights. The current board ABI carries integers. | Model rights as single-use capabilities. Test all 256 pairs and reject reuse after consumption. | proposed in core.scoped_capability |
| Image packaging | A missing symbol tool required linker map extraction. The boot test independently observed both regenerated banks. | Expose a target manifest with named exports, effects, stack limits and code size. Reject any mismatched ABI before linking. | proposed |
| Signature follow-up | Fresh submissions cut the total by 42 and 8 visible tokens. Both passed. Python still used fewer tokens. | Try a typed byte-field update primitive for the compare-and-swap workload. Measure tokens and repair rate on unseen records before adopting. | proposed |
