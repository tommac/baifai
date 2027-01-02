Demand: builds-as-programs

# Replay a single release arm against a pinned benchmark

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Reproduce the deployed benchmark page on release 2.3.2, without running other language arms | The archived five-language runner pins the old compiler and executes all arms. A separate harness had to select the BAIFAI fixtures and pin the release artifacts. | Provide a BAIFAI-native benchmark replay operation accepting an immutable fixture digest, release artifact digests and an explicit arm selection. Emit observations with separate archived and current provenance, raw samples, refusals and proof boundaries. Acceptance: select only BAIFAI; retain all original fixture bytes and expected answers; reject a changed fixture or release digest, an unselected-arm execution, and any claim of newly measured model tokens from a saved transcript. | Unsigned proposal; not implemented. |

The benchmark rerun used release commit 40df4c391ed27baa7a20e80c75a889668169eeb2 and the original arithmetic workload at 363516fb5ff6571f5d364973f8d343dd33948c08. The guest-compiled and cross-checked arithmetic runner returned all twelve results; both 878-check versions passed, all 1,792 system-primitive checks passed, and the two archived Lean proofs reproduced the first failure and second success. The saved larger-program answers were also replayed against their frozen oracles using the 2.3.2 untyped short interpreter rather than the retired checkout tool's execution selection. All 56 edits and 32 new programs passed on those examples; this is not a fresh agent experiment or a proof of general correctness. No provider calls were made. The five format fixtures were identical to the archived revision. One raytracer compact-token count increased by one in each tokenizer.

The time and memory measurements include process launch and the VM. They varied between batches and do not isolate a causal regression. The host's other work was not controlled.

Local measurement harnesses replay.py, short-regrade.py and retime.py were
2,276, 805 and 485 visible o200k_base tokens respectively (not provider
usage). Retained evidence is in target/website-bench-232.6Z64uCiw, including
all four timing batches and previously failed archived submissions.
