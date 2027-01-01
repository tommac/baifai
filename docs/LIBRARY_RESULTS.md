# Three proposed library results

The [frozen inventory](VERIFICATION.md#frozen-library-results) still has **zero declared results in 2,860 named entries**. This separate experiment starts with three of those entries. It grants no release credit, changes no library files and enrolls no policy.

The source for each requirement is the entry's stated purpose and examples at [cfab56ee](https://github.com/tommac/baifai-library/tree/cfab56eeafc111b015b2d8e80886091bd0fc319e), together with BAIFAI's [signed arithmetic](GUIDE.md#arithmetic-and-proofs). A second AI agent checked the proposed results against those sources before implementation. Independent operator review remains open. The [exact clauses](../tests/guarantees/library-postconditions.json) have SHA-256 `8a997a31320c775d97617f886126bd6563479e3783881bed88acafb1f3c0504b`.

| Pure entry | Required result for every signed 64-bit input | Wrong implementation that still passes all original examples | One refutation |
|---|---|---|---|
| `safe_division(x,y,k)` | Return `k` when `y=0` or when `x=−2⁶³` and `y=−1`. Otherwise divide toward zero. | Always use −1 as the fallback. | `(0, 0, 2⁶³−1)` must return `2⁶³−1`. |
| `minimum_of_two(x,y)` | Return one of the two inputs and a value no greater than either input. | Return zero for every tie. | `(64,64)` must return `64`. |
| `clamp_percentage(x)` | Return 0 below 0, 100 above 100 and exactly `x` throughout the closed interval. | Round every value above 50 up to 100. | `51` must remain `51`. |

## Replay

Use a rebuilt guest command and a sibling `baifai-library` checkout containing the frozen Git object. Set `BAIFAI_LIBRARY_REPO` to the library checkout if it is elsewhere.

```sh
python3 -B tests/guarantee_library_results.py target/cli/baifai target/baifai/rebuilt.bf
```

The [test harness](../tests/guarantee_library_results.py) verifies the frozen source hashes, rebuilds the three originals, then inserts only the proposed postconditions in temporary copies. It checks the compiled bodies for equality, both program identities, the fresh strict certificates, their exact byte digests and the original tests. It refuses a changed set of clauses. A change to any expected program identity requires a fresh review. The fixture digest in the test protects against accidental drift. An operator must keep any deployment authority outside that checkout.

For each deliberately wrong implementation, the original examples must still run successfully. The strict build must leave no artifact and report a concrete result violation. The harness compares the answer with an independent integer calculation and replays that witness on both the raw negative control and the freshly certified positive artifact.

## Proof boundary

The guest checker accepts safety, termination and the three stated results under its modeled operations. The test also checks 720 division calls, 144 minimum calls and 17 clamping calls on the guest VM, including both signed extremes. Those 881 calls and the witness replays give sampled evidence. Correctness of the checker, complete VM refinement and native behavior remain open. The report records the guest command and compiler hashes, each source, program, node and module identity, and each refusal. It confers no authority on a later run.

To extend this edition, review the next requirement separately from its implementation. Include exceptional inputs, an oracle and a wrong implementation that the earlier examples miss. Preserve all existing obligations and controls. Count a result only after a fresh strict proof. Keep refusals and unsupported cases visible.
