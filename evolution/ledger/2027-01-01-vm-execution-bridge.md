Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Connect a loaded result to its checked return | A model, instruction trace and parsed contract can each pass independently while the connection is still missing. | Let BAIFAI compose the entry, body, subject and post via a single typed witness bound to the same bytes. Require [the composition](../../tests/vm_execution.lean) over both modules and reject the forged minimum-integer descriptor. | Open. General callback and host equivalence remain unproved. |

On Apple silicon the initial two combined replays timed out while Lean
checked the loaded module during concurrent builds. Their logs used 684 and
696 visible o200k_base tokens. A separate single-worker check passed in 109
seconds. It did not grant a combined result. The composition and replay driver
used 1,006 and 903 visible tokens. Provider totals are unavailable.

Two further replays were interrupted or timed out on the shared host. The combined VMPost check exceeded 360 seconds after 14 successful VM calls. The separate 2.3.2 loader reached its 120-second timeout before the additional VM probes. No partial report counted as a pass.

The first integrated post proof hit Lean's deterministic reduction limit
on equality-arm comparison, independent of host contention. Another
rewrite selected a body lemma instead of the changed entry. Converting
each arm to its observable result and naming the correct entry fixed
both failures without a limit change. A symbolic arbitrary counter was
not definitionally equal to the contract graph. Keep the four reachable
cost cases explicit. The first rewrite tactic was unavailable in this
Lean edition. An initial exit-state proof inferred the wrong numeral type.

All ten post results, four loader composition results and eight execution
results then checked together. Each body must supply the projected state
and the step count passed to the post. An exhausted state cannot supply
a value. The exit-state proof and two-edition test harness used 1,933
and 1,404 visible o200k_base tokens. The first combined failure, split
reproduction, failed tactic and first exit check used 614, 95, 247 and
366 tokens. The successful execution log used 168. Provider totals are
unavailable.
