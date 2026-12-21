# Signature follow-up

Retain the first protocol, hidden vectors, models, medium effort and one-shot scoring. Collect one more fresh answer from each model. Change only the BAIFAI signature example in the prompt from `fn f(I I I I)->I:` to `fn f 4:`. Preserve the initial attempts as the baseline. Score the entire visible prompt plus answer again on both tokenizers and retain any failures. Compare with the deterministic rewrite in shorten.py.

The benchmark compiler supports both forms. This isolates an exposed syntax change at the same compiler revision. Answer variation, order and the public disclosure of the original oracle preclude generalization. An unseen suite with repeated trials is required before any promotion decision.
