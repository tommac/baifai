Demand: closing-brackets 7

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Forty-two brackets | [demands.bfc](../demands.bfc) was written in one go: 137 functions, and 42 of them had one closing bracket too many, each at its very end. `assemble` of 2.3.0 worked for 289 seconds, 231 of them processor time, and then named one of the 42, without a repair. When a script had left them out, the answer took 1.2 seconds of processor time and named the one fault that was left. Imports make it slow: forty such brackets took 0.2 seconds in a file without any and 17 in one that imports the driver (3.9 MB), ten took 5.3 and none 1.2. So each repair that is tried seems to link the imports again. Six later versions had nine more surplus brackets. | Find the brackets in the text before anything is compiled: in each declaration, those that close nothing. Leave them out, say so, and compile once. Where more than one deletion would do, try them on that declaration alone and with a limit. Test: the programs of the demand pass. One of them has a surplus bracket in each of forty functions, imports the compiler and gets two seconds. | Proposed, not built. Unsigned. |

## What was built

The [list of demands](../DEMANDS.md). The 608 rows of the record asked for some ninety things, and nobody could see which of them came up most or were done. Each row is linked to one demand now, and [demands.bfc](../demands.bfc) works out from small programs which demands are met.

Two checks outside the repository looked for mistakes. A second program, with a tokenizer, a matcher and a counter of its own, gave the same states and the same numbers for every demand. The 1,034 refused versions are byte for byte those that [tests/refusals.py](../../tests/refusals.py) makes from the same trial.
