Demand: short-form-replies

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep test truth separate from observed values | The plain interpreter accepted True == False. A successful comparison and a failed comparison with true on the left both carried true. A generator shortcut also skipped explicit defaults. | Represent a checked comparison as its own tagged observation. Keep truth, value, position and failure separate through rendering. Require the original expected value, the converse assertion, True == 1, True == 2 and a failing default with a nonempty generator. | Unsigned local repair. |

The repaired interpreter retains the equality bit, original observation and state together. The one-argument shortcut never receives a call with a default. Other calls evaluate arguments through the ordinary call path. The original accepted six of 31 wrong assertions without types. Guest 09a883d6532cc1a08a4a31890989ce4e4cf37e2b6e95d8b4f841f91179259de3 accepted zero and kept all 19 right cases. Typed check and compile still each accepted five wrong generator assertions. The paired test failed first on the Boolean case before repair and then on the tail of a generator.

This 50-case comparison used 1,506 visible source tokens and 1,010 plain reply tokens, up from 952. Both typed operations still used 9,539 reply tokens each. Counts use o200k_base in tiktoken 0.12.0 with newlines. Provider totals unavailable.
