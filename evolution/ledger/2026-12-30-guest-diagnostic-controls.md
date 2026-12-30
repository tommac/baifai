| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Bind each independent fault to its authored location | A guest build reported only the syntax fault of six. A missing boolean gave six tuple errors without its unique field name. | Return a versioned set of independent failures with source spans and structural paths. Require the six faults at once, both assertions in the same test, no dependent caller error and a successful second build. For a missing field, name Order.paid when unique and report all possible positions when ambiguous within 300 visible text tokens. | New guest controls measured. Combined diagnostic and structural paths proposed, unsigned. |

These are fresh fixtures for the two December 23 proposals. The historical
measurements used the host. No original fixture was available for direct replay.
Run `target/bench-env/bin/python -B tests/diagnostic_baseline.py target/cli/baifai target/baifai/rebuilt.bf`
using the same local tokenizer cache as the protected edit trial.

The guest's second stage `8bbe46f501c1` with compiler `e1ecab698581` gave
the same observations as `00d2e17d2042`. The 115-token source took five
failing rounds under the scripted repairs. The first reported syntax,
then a return type, then both a false postcondition and division by zero,
then one failed assertion per round. Neither dependent caller was blamed.
The sixth build passed with both assertions and the contract unchanged.
The five failed inputs took 588 tokens in total. The five text replies
took 128 tokens and the five default JSON replies took 1,099.

Six functions each omit the same field of a 14-field record. In the first
fixture only the seventh field can be missing. The other fixture admits
six positions. All six return errors appeared in each case. Neither text
reply named the missing path. The two text replies took 594 and 588 tokens,
default JSON took 1,640 and 1,620 and full JSON took 1,878 and 1,845.
The complete record built successfully. No runtime refinement follows.

Visible counts use tiktoken 0.12.0 and `o200k_base` with final newlines.
The draft and final harness took 1,779 and 1,870 tokens. Measurements cover
the named files and replies only. Provider totals are unavailable.
