Demand: closing-brackets 13

# Decisions before a release

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Decisions before a release | While [steer.bfc](../steer.bfc) was written, 282 lines, a function had one closing bracket too many 13 times and no other fault. A tab inside a shell script that was handed to `@proc:` split it into two arguments without a word. | Accept a function whose only fault is surplus brackets at its very end, and say so in the reply. Give `@proc:` its arguments as a list. Test: a function with one surplus bracket at its end builds at the first call, and a script with a tab arrives whole. | The release check is implemented and tested. Both demands are open. Unsigned. |

## What was built

`steer release` lets a version out only when its decisions are complete and true, and `steer numbers` says what became of the refusals of the recorded trial, which words no counted program uses, and where the new lines went. [The protocol](../../docs/EVOLUTION.md#what-gets-built) has the rules, [next.txt](../releases/next.txt) the first decisions.

Checked with 11 tests in the program and 20 cases in a repository of its own ([tests/steer.py](../../tests/steer.py)). Each rule has a case that it refuses. The list of demands is [DEMANDS.md](../DEMANDS.md). Between 2.2.0 and 2.3.0 the numbers say: 84 new lines for the strict language, 233 for the prover, 7,945 for the short form. The refusals stayed at 925 of 1,034.

`evolve score` and `evolve cluster` of 2.3.0 stop at a folder without receipts, which is what a week without receipts leaves. They count zero again, as 2.2.0 did, and a missing folder is still refused ([tests/quarantine.py](../../tests/quarantine.py)).

## What got in the way

- **Surplus brackets.** 13 times a function had one bracket too many and no other fault. The reply named the one to delete, and that was right every time. A script applied it, or each would have cost a call of its own. In two more functions, one of them in the driver, brackets were missing in one place and surplus in another, and no repair was offered.
- **Arguments of a program.** `net_call "@proc:/bin/sh\t-c\tSCRIPT\tARG"` separates them with tabs. A script with a tab in it ran cut short and failed with a message of the shell. Nothing in the language or the reply pointed at the cause.
- **An empty answer looks like a true one.** A command that failed gave no text, and the count built on it said "used by nobody". The program now treats nothing as an error. `@proc:` already reports an exit code, but not for the earlier parts of a pipe.

## Not done

No third checker decides yet when the prover and that of 2.2.0 disagree. The rule for such a case is written down, and until one is settled the gate stays red, as before.
