# Keep input comparison facts through a result check

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep input comparison facts through a result check | The guest proved all 160 pinned versions, while eight ordinary edits remained open. | Track two-level arithmetic within the existing budget. Prove eight versions and refute changed operands. | Equality facts tested. Nested arithmetic open. Unsigned. |

## Observation

The [original paired trial](2026-12-29-paired-edit-trial.md) left 32
of 160 valid pinned versions unproven. All 32 repeated an equality
decision in their result checks. For example, the second arm of
`clock_hour_after` needs the information that the input differs
from 23. A single interval can contain values on both sides of 23.

## Implementation and boundary

The guest verifier now records equality as a boolean fact. It records
the actual truth value on the path, including the false arm of `!=`.
Key 84 holds a parameter index and an exact integer literal. Key 85
holds two parameter indices in ascending order. These tags are disjoint
from register, block, return and arithmetic keys. Neither a register
nor a block argument can name a reusable comparison.

The same immutable inputs reach the precondition, body and result
check. Project just these comparison facts alongside the existing
parameter information. At a join, retain a comparison only if both
states know the same truth value. Only a contradiction can rule out
a path. Once the boolean map contains 256 entries, skip new comparison
keys. The verifier self-test fills it, checks that the next fact is
forgotten and that contradicting an earlier fact still fails. It also
checks absent and conflicting facts at joins.

On Apple silicon both stages of the guest rebuild produced the same
command. The first build `5c7a16744027` added the verifier change.
The second `cc2373d26f00` added direct tests. Both used guest compiler
`e1ecab698581`. The [frozen rules](../../tests/guarantees/trial-rules.jsonl)
retain SHA-256 `506f86631deec8b92d92795cb1a3fcf53dd277221f0e24c9b499adc18b3cc5ab`.

- **Ordinary strict commit** (Earlier command `080fc6f0b9a8` · 120/160, Both new commands · 152/160)
- **Pinned strict commit** (Earlier command `080fc6f0b9a8` · 128/160, Both new commands · 160/160)

The strengthened [trial](../../tests/guarantee_trial.py) requires
these valid versions. For all 40 inverted branches on each arm it
requires an actual counterexample, checks the reported input and
replays it against guest output without a certificate. It refuses a
proof that a later sample overruled. The pinned arm rejected 40 test
deletions and 40 substituted bases. Ordinary strict edits accepted
38 deletions and all 40 substitutions. Both arms still receive the
same requests. The [focused tests](2026-12-30-branch-witness-replay.md)
cover additional programs and faults. These results do not prove the
checker sound, establish VM refinement or measure an external agent.

## Next proposal and acceptance test

The eight ordinary refusals are all versions of `overtime_units`
and `wrapped_duration`. The outer checked addition consumes a local
register holding a checked subtraction. The pinned tactics can already
prove the result. Let the ordinary checker reuse a checked two-level
expression over immutable operands if it can identify both operations,
their operand order and their complete leaves within the existing work
budget. Drop the relation when that information is unavailable.

Prove all eight remaining ordinary versions. Replace just the inner
subtraction by reversed subtraction, change its literal or argument,
and require a refutation for each incorrect implementation. Reuse the
same register number for a different result check and require rejection.
Keep the original overflow and division controls. Compare all frozen
library entries and reject lost proofs or increased limits. This
extension is open. Unsigned proposal. No signed population change.

## Measurement

Using `o200k_base`, the four submitted verifier parts took 437, 1,435,
115 and 787 visible tokens, including unchanged lines. The two updated
harness snapshots took 4,851 and 3,613, totaling 11,238 with the parts.
The focused harness is counted separately. These counts exclude
prompts, documentation, logs and generated artifacts.

Three complete 560-request runs used the original harness once and
then the strengthened harness on each new command. Each run used
70,716 ordinary and 95,234 pinned visible tokens on the valid requests,
including refusals. Controls used another 49,856 and 28,555. These
are scripted request and response counts. The replay calls are separate
tests. No provider totals or price estimates are available.
