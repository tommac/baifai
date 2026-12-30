# Independent refusal cases

## Observation

At c2bb60a the second of three refusal jobs hit the 20 minute limit on [attempt 1](https://github.com/tommac/baifai/actions/runs/52693608808/attempts/1) and [attempt 2](https://github.com/tommac/baifai/actions/runs/52693608808/attempts/2). The local comparison passed in 653 seconds. Four builds from versions 07 through 10 of one session took 142 to 158 seconds each on that Mac. Reconstructing a version depends on earlier edits, checking it does not.

The test harness now partitions the reconstructed versions in their original order. The original groups contained 333, 298 and 403 cases. The new groups contain 173, 173, 172, 172, 172 and 172. A local comparison against c2bb60a found the same 1,034 named inputs byte for byte, each once, and the same recorded verdicts. The comparison rejected missing, duplicated and substituted groups. This measures coverage, not runner time. Visible changed lines of the workflow and harness measured 116 tokens before and 148 after with o200k_base, including line endings. Provider totals are unavailable.

## Unsigned proposal

Let a BAIFAI agent declare an ordered sequence of independent checks on immutable inputs. The runtime could reuse an identical check result under the same command, policy, compiler and input digests and present results in input order. A failed or interrupted computation must never yield a successful result. This proposal changes no runtime or signed population.

## Acceptance test

Use the same 1,034 inputs and both commands. Compare ordered verdicts and repair identities with a serial run, with one worker and with six workers. Require every input exactly once in each command's results. Drop a result, repeat one, change a digest and interrupt a worker in separate controls. Each must prevent a complete receipt. Measure elapsed time and total work against the current harness.
