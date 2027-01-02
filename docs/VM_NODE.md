# Node integrity and VM progress

Measured January 1, 2027 on physical Apple silicon, macOS 26.7.3.
This is a development build from `81a809ac306981ce71cb7b552f461eb8424b51c2`
(2.3.3). It starts from main independently of the earlier
[loader experiment](https://github.com/tommac/baifai/commit/72fd3dbdf22a3a1eff0170a72770a757c811d31c).
The released 2.3.2 and main baseline VM images are byte-identical.
The two checkers already differ on the loop proofs in
`sha256_compress` and `sha256_schedule`.

**The VM still fails strict verification.** Whole-VM refinement, checker
soundness and compiler correctness remain open. Nothing here grants a
trusted-contract execution path or changes an operator pin.

## What changed in memory

The [paired replay](../tests/vm_node_memory.py) rebuilds Astra and Sol with the
guest compiler and checks exact workload digests. Each pair runs in fresh
processes in alternating order after one warm-up pair. The table uses
medians of 21 retained pairs. Each child runs with the cache off. Exit
status and full JSON must match, including all six named tests on each
valid workload. Only BAIFAI ran. Other builds and proofs were running
on this machine, so treat wall times as indicative.

| Standalone comparison | After tables, MiB | After node checks, MiB | Difference, MiB | Full Astra, MiB | Full Astra, ms |
|---|---:|---:|---:|---:|---:|
| [2.3.2 release](../bench/os/vm-node/release.json) | 10.06 | 25.33 | 15.27 | 30.88 | 17.26 |
| Candidate paired with release | 6.72 | 13.05 | 6.33 | 18.48 | 16.13 |
| [Previous 2.3.2 loader experiment](../bench/os/vm-node/loader.json) | 10.08 | 25.38 | 15.30 | 29.28 | 13.11 |
| Candidate paired with previous loader | 6.72 | 13.05 | 6.33 | 18.48 | 12.55 |
| [Unmodified 2.3.3](../bench/os/vm-node/main.json) | 10.12 | 25.44 | 15.31 | 30.94 | 13.23 |
| Candidate paired with main | 6.72 | 13.05 | 6.33 | 18.48 | 10.99 |

The earlier loader comparison saves about 8.97 MiB (58.6%) of the estimated
growth. These are differences of median process high-water marks from
Darwin `wait4`. A rehashed extra payload byte stops decoding after the tables.
Toggling the header's partial bit stops after node integrity checks. Both
fail with `E_MODULE_DECODE`. Peaks can include different allocations, and the
difference does not measure live objects, retained bytes or a memory leak.

An [isolated guest-built decoder](../bench/os/vm-node/isolated.json) helped
identify two causes. With the same Astra bytes, a native test driver read
the file and evaluated just its digest or the module decoder. For each
variant, the median of 11 post-warm-up samples gave the following peaks.

| Intermediate variant | Digest only, MiB | End of tables, MiB | Decode, MiB |
|---|---:|---:|---:|
| Original | 5.95 | 8.12 | 23.30 |
| Eight scalar words across each compression loop | 2.56 | 4.73 | 13.97 |
| Also skip identity register maps | 2.56 | 4.73 | 10.92 |

The intermediate isolated decoder was a timing probe. Its whole-module
strict check still reported 44 unproven obligations and 13 counterexamples.
The isolated samples store wall ns, CPU ns and peak bytes. They include
the warm-up as the first sample, as do the additional paired trials
against [main](../bench/os/vm-node/main-extra.json) and the
[previous loader](../bench/os/vm-node/loader-extra.json). The latter
use 21 retained pairs for arithmetic, Astra and Sol, five for raytracing and
loading the reference VM. Raytracing against the previous loader was
slower (275.35 vs 260.93 ms median) with essentially flat peak memory.
Against main it measured 237.94 vs 239.04 ms. No general speedup is claimed.

The [larger-program replay](../bench/os/vm-node/short.json) passed 56/56
change cases and 32/32 write cases, including the 14 previously missed
change cases. It used the frozen BAIFAI-only short replay from
[the benchmark work](https://github.com/tommac/baifai/blob/77892995d1c1d47c7c0ebf5fc3d1c3e56461b9ca/tests/benchmark_short_replay.py).
A further 46 paired commands matched main in exit status, stdout and
stderr, including traces, restricted execution, malformed requests and
a failed load followed by reuse of the previous workspace.

## Proof boundary

The [replay](../tests/vm_node.py) rebuilds both VM images with the pinned
guest compiler and cross-checks the results. It compares all 752 inspected
declarations and replays the [Lean proofs](../tests/vm_node.lean). These
cover the following projections.

* A compression round has the same arguments, operations, order and eight
  results as the original tuple-based helper. Induction on rounds proves
  equality for the shared step and final combination. This is a functional
  equivalence result. It relies on the existing word operations. Thirteen
  independent digest vectors include padding and block boundaries.
* For dense destinations in traversal order, collecting the destination map
  succeeds with a diagonal map or falls back to the original input. Mapping
  every bound register to itself preserves the region. Unbound operands
  already return the original region. Only the identity reconstruction is
  skipped. Non-dense input still traverses the original fallback. Module
  decoding, group membership, register validation, body hashes, contracts,
  external authority and resource checks remain in place.
* Fuel measures cover 86 recursive call sites in 60 unchanged function
  bodies. A tier counts unguarded hops before a fuel test. The proof handles
  wrapping signed minimum, guarded decrements of one and two, and
  saturation. The implementation changes the measure, leaving the fuel
  guards and costs intact.
* The replay checks 123 counted loop headers and three scanner headers.
  For 112 edits, the stable nonnegative bound is computed once. The
  translation checks the preserved operations, branch arguments and rank
  updates. Loop progress alone says nothing about the result of a loop.
  The string scanner now uses a distance that cannot wrap at the maximum
  signed end. The old one-byte failure is a negative control.
* Arithmetic lemmas cover bisection across the signed domain, the last
  pair insertion, signed and unsigned variable-length integer cursors,
  search descent and spending in range. Negative internal charges and
  negative decoder indices now follow existing failure or omission paths.
  This deliberately changes those malformed helper calls. No caller
  precondition was added, and no budget increased.

Trusted links include the guest builder and inspector, test projections,
primitive byte, collection, branch and arithmetic meanings and Lean's
kernel. The scanner proofs rely on byte reads outside the input returning
zero and on successful escapes consuming their final digit. The replay
tests altered guards, rank updates, fallback branches, incorrect digests
and corrupt modules. The original proof profiles remain separately pinned. The frozen 2.3.2
loader replay passed, and both directions of profile substitution failed.
No theorem about a different interpreter is imported by version number.

## Strict diagnostics

Each comparison runs the indicated checker on the VM module with
`check --strict-total --full --json --no-cache`. Counts are reports,
including repeated failures from different entry points. All rows below
are complete rejections. The [diagnostic inventory](../verification/loaded/vm-node-diagnostics.json)
records the input identifiers, report hashes and outstanding obligations.

| Checker | VM image | Unproven | Counterexamples |
|---|---|---:|---:|
| 2.3.2 | Released VM | 144 | 76 |
| 2.3.2 loader experiment | Previous loader | 144 | 76 |
| 2.3.2 | Candidate | 158 | 20 |
| 2.3.3 | Main | 142 | 76 |
| 2.3.3 | First attempt before hoisting | 156 | 22 |
| 2.3.3 | Candidate | 46 | 19 |
| Rebuilt candidate | Candidate | 46 | 19 |

On the **2.3.2 checker**, the unproven count rose by 14, even as
counterexamples fell by 56. This checker still leaves 134 loop reports.
It cannot obtain the same results from the invariant bound as 2.3.3.
The number of failing entries fell from 220 to 178. On the **2.3.3
checker**, it fell from 218 to 65. For each checker, every failing entry
was already in its baseline's failure set. This comparison uses the
outermost witness frame for counterexamples and the named function for
unproven obligations. The innermost failure may be in a different helper.

The rebuilt and unmodified 2.3.3 checkers produced identical full JSON
for the candidate, byte for byte, including every witness. With the
2.3.3 checker the open loop reports fell from 126 to 21.
The remaining unproven reports cover 12 mutually recursive components or
entries, six path budgets, three overflow checks, three quotient overflow
checks and one descent check. Fifteen overflow counterexamples fell to zero.
The number of reported failures depends on the witnesses reached in a
given image. Report deltas by themselves do not establish a proof.

Thirteen reports reach `walk_ended`, an explicit division-by-zero trap
when a walk exhausts its fuel. Eight reports reached that trap originally.
Returning an ordinary value there could falsely accept a partial comparison
or hash. It still traps. A safe replacement needs checked propagation
through all callers.

Six reports reach a zero-to-zero rank transition in `vm_eval_region_loop`.
The [audit](../tests/vm_node_audit.py) projects the actual innermost frames
and proves each violates `Clock.Bounded` using the existing
[signed clock model](../tests/tail_clock.lean). A guest-built strict test
checks the same three inputs to `vm_rem_ticks` in all six cases and a
bounded control. The control also makes a false classification fail in
Lean. This does not prove that arbitrary entry points preserve valid
counters. All six counterexamples remain visible.

The six runtime tests in [vm_node.bfc](../tests/vm_node.bfc) pass.
Their 104-node module with imported VM code separately reports seven
unproven obligations and four trap witnesses during strict checking.

## Reproduce

Use a full checkout containing the reference commit, the guest build on
Apple silicon and the pinned Lean toolchain. The proof pilots also require
the model and prover described in [verification](VERIFICATION.md).
Keep a separately built standalone baseline for the paired comparison.

```sh
make zero
make vm-node
make self-proof self-proof-lean guarantees guarantees-faults guarantees-replay
make tail-vm-check cli-check proof-pilots
python3 -B tests/vm_node_memory.py "$BASELINE" target/cli/baifai
make vm-node-audit
target/cli/baifai check target/cli/2/vm_host.bf --strict-total --full --json --no-cache
```

The audit checks an expected rejection and fails on drift. The final
command is the actual strict verdict and exits with status 1. The primary
new image has SHA-256
`903faeab107e38748fa6569f4e986a1b03e5d2f10d77b2c6fcf6858690d14d97`.
The CLI and guest digests are in each paired memory file.
