Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| 2026-12-31, typed short form on Apple silicon | On tree `6012a8ede`, 30 incorrect successes among 80 targeted cases (78 distinct inputs). The released Mac command also accepted five incorrect programs in the smaller 19-case comparison. | Give each observation a proved input version and an explicit path through all preceding initializer steps. Cover reads through calls, failure propagation and early returns. Compare the check, explicit compilation, artifact replay and plain execution on the same unmodified requirement. | Unsigned. Conservative guard and eager execution tested below. General version tracking remains open. |

## Observation

`xs = [1]`, then `class A: xs.append(2)`, then `? len(xs) == 1` passed typed checking and replay. The interpreter saw the append. The compiler treated the class body as an uncalled definition. A failing unused initializer was also discardable. Separately, an assertion above an append could read the result from below it.

## Attempts

1. Refusing class bodies left 23 wrong successes. A first internal initializer returned a raw `True` token and failed a valid control.
2. Correcting the token removed all 30 observed errors. Eleven required controls passed. A class with only a pass and a bare true assertion now refuse. The first implementation changed 106 of 700 historical classifications, 47 entering typed mode and 59 leaving it, with no changed output. Keep the original answers.
3. Separate internal work from user checks, reject conditional exits and keep generated helpers visible. The first reruns were interrupted. The next complete one recovered all 700 records but suppressed generated calls. The interleaving error still reproduced.
4. Restore generated calls, exclude the internal step and refuse reordered effects. All 114 paired cases kept their verdicts. On the stored set, 15 valid typed cases lost their mode because a later fresh literal could not pass the ordering guard.
5. Permit a later literal with a fresh name, no inputs and no earlier or helper reference. Keep earlier reads, rebinding, dependent values and writes refused. The historical modes recovered but strings could still read a later name.

6. Add a guard for possible text reads and check forward references within initialization, including indirect reads through helpers. The released Mac guest and attempt 8 accepted nine false assertions and changed one display in a fresh set of 13. Blocking every possible text read again changed 15 historical typed modes. Using the names inside the braces restored all 700 classifications and outputs.
7. In the final development guest, all ten offending cases refused without a file and all three valid controls passed. The 80 targeted cases gave 11 typed successes, 69 refusals, none of the original wrong answers and the two known losses. The guarantee commands, injected fault checks and 40-task local scripted pilot ran on the development binary. None is an independent trial.

## Acceptance boundary

Typed execution must force a failing unused initializer even with zero written assertions. A later expected failure cannot catch it. A synthetic step must never become a generated call, a user assertion or a displayed value. A failed check must leave no new artifact. A saved successful module must reproduce its written assertions. The wrapper performs initialization before accepting a compile. Saved assertion replay alone cannot certify the original source order.

## Measurement

Development command SHA-256 `b8e7e93501042afd83e15a2afb052d1d28a31e03ba4eb00ee92b04fb9eeeba4c` uses the guest compiler and the prior driver for iteration. The command including the new guide needs a clean build. The unchanged 700 records split into 371 typed, 329 untyped, 460 with correct hidden answers, 235 runs without those answers and five refusals. The standalone harness reported 86 files, 3,578 checks and nine known differences.

Count visible text with o200k_base and tiktoken 0.12.0. The retained development sample has 41,404 tokens of part responses, 13,405 of edit input, 538 of edit replies and 4,110 in selected logs, including failed attempts. In each of the 13-input forward-read runs, source cost 213 and literal commands 312. Replies cost 4,918 in 2.3.0, 4,924 at attempt 8 and 5,264 in the development guest. The latter pays for explicit refusals. The 80-input test used 1,213 source, 2,019 request and 32,946 response tokens. Count inputs once per row, commands without final line feeds and output as returned. The separate 114-pair replay kept 44 correct acceptances and 70 correct-source refusals, with zero wrong acceptances and 44 successful replays. It used 6,678 source, 4,728 command and 103,044 response tokens. No provider totals. The tests cover finite VM behavior. They prove neither general semantic preservation nor native execution. Population and eligibility unchanged.
