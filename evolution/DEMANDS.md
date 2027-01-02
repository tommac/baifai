# What the language is asked for

<!-- `make demands` writes this file. Change evolution/demands, not this. After a merge conflict in here, run it again. -->

Each demand stands here once. Its state is what its small programs did when this list was made, and the demand with the most evidence comes first: **the top of the first table is what to build next.** Every row of the [record](ITERATIONS.md) and its [ledger](ledger) belongs to one demand. Rows that ask nothing of the language belong to `demands/none.txt`.

- `demands/NAME.txt` holds the programs that have to pass, the wrong ones that must stay refused, and the rows. `make demand NAME=loops` runs them and shows what fails. `make demands` writes this list again, and `make rebuild` refuses an old one.
- When the language got in your way, add a ledger entry that names the demand: `Demand: NAME`, or `Demand: NAME 13` if 13 attempts failed for want of it. Add a demand only if none asks for the same thing. [demands.bfc](demands.bfc) describes the format.
- Cost is in attempts: one for each version that was refused to Opus or Sonnet in the 192 runs of [bench/replies](../bench/replies) and shows this obstacle, also behind surplus brackets, one for each row, or as many as it has seen, and one for every hundred places where programs go the long way round. Such a place costs about 14 tokens, an attempt 1,404. Refusals to Haiku stand in brackets and don't count. `make demands-count` counts again.

## To build

| Demand | What will be true | Area | Cost | Refused | Places in programs | Rows | State |
|---|---|---|---|---|---|---|---|
| arithmetic-in-proofs | Safe arithmetic is one step for the prover, and ways that meet again are followed once | proof | 75 | 52 (134) | 175 in 113 | 22 | open |
| type-from-place | none, (some x), (ok x) and (err e) take their type from the place they stand in | language | 58 | 20 (12) | 3541 in 251 | 3 | open |
| free-names | A word is refused as a name only where it could be read in two ways | language | 47 | 46 (0) |  | 1 | open |
| default-for-missing | (get_or X d) takes the value out of every option and result, and reads a byte | language | 45 | 34 (0) | 1006 in 371 | 1 | open |
| short-form-with-types | What runs in the short form also compiles with types, one function at a time | short | 39 |  |  | 39 | open |
| records | The fields of a value have names, and one of them is changed without writing the others | language | 34 |  | 2916 in 109 | 5 | open |
| sealed-types | Only the functions named in its declaration make a value of a sealed type | language | 24 |  |  | 24 | open |
| short-form-replies | The short form says where a check failed and with what, tries calls that nobody wrote, and ends calls that don't | short | 23 |  |  | 23 | partly, 1 of 2 |
| everyday-operations | Sort, compare, split, find, slice, take, drop and repeat come with the language, for every type | language | 22 |  | 647 in 187 | 16 | open |
| proof-within-a-budget | Each function is proven once within a budget in steps, and the reply names the one that used it up | proof | 22 | 11 (44) |  | 11 | open |
| and-or-that-stop | "And" and "or" stop at the first argument that decides, and the prover knows it behind them | language | 19 |  | 1511 in 74 | 4 | open |
| nothing-left-out-silently | A reply is short, says what it left out, and names a file that it can't read | reply | 17 |  |  | 17 | partly, 1 of 4 |
| word-without-at | A word at the head that nothing defines is answered with what was meant: the call of a function, or the operator | reply | 16 | 14 (229) |  | 2 | open |
| guide-in-parts | The guide gives only what a file or a word needs, and every example in it builds | tool | 15 |  |  | 15 | partly, 3 of 4 |
| imports | An import says what it takes, what it replaces and which program it expects, and names everything that is missing | language | 15 |  |  | 15 | open |
| tests-that-tell | A reply says what the tests left open: branches nobody asked about, tests that compare nothing, tests that didn't run | reply | 15 |  |  | 15 | open |
| decode-by-type | A declared type reads and writes its own text and JSON, and every fault is named with its place | language | 14 |  |  | 14 | open |
| tree-in-a-list | An adt may hold itself anywhere, also in a list | language | 14 | 12 (31) |  | 2 | open |
| builds-as-programs | What is built from what is a BAIFAI program, each step runs once, and its results are stored under the hash of what it read | tool | 13 |  |  | 13 | open |
| bare-machine | A function for a kernel takes booleans and bytes, runs in bounded stack and registers, and its machine code is checked | machine | 12 |  |  | 12 | open |
| where-a-fault-is | Every fault has the line and the function that the author wrote, in generated helpers, in a stop at run time and in a native program too | reply | 12 |  |  | 12 | open |
| equal-values | What is equal is one value for the prover: the same call twice, a product turned round, an argument known to be 3 | proof | 11 |  |  | 11 | partly, 1 of 3 |
| types-of-one-base | Two types over the same base are different types, at no cost when running | language | 11 |  |  | 11 | open |
| edit-in-parts | An agent reads and changes one declaration of a file, with as much around it as it asks for | tool | 10 |  |  | 10 | partly, 1 of 3 |
| nested-types | A type between < and > is written as anywhere else: O<[I]>, R<{I S},S> | language | 9 | 8 (11) |  | 1 | open |
| nothing-added | A module, and the C and WebAssembly made from it, hold what the program says and nothing more | machine | 8 |  |  | 8 | open |
| text-of-many-parts | Texts, bytes and lists are joined in any number, with or without something between them | language | 8 |  | 731 in 154 | 1 | open |
| ways-to-say-a-condition | A condition proves the same however it is written: as a flag, with "or" or if, as a case, over texts or bits | proof | 8 |  |  | 8 | partly, 1 of 4 |
| a-failing-input | A refusal shows an input that fails, the function it belongs to and the one that stopped | reply | 7 |  |  | 7 | partly, 1 of 2 |
| closed-codes | A case over a declared set of codes names them all and needs no default | language | 7 |  |  | 7 | open |
| memory-limits | Every stage has a limit in memory as well as in steps, and what a test no longer needs is given back | machine | 7 |  |  | 7 | open |
| ranges-in-types | A type carries a range, which a caller has to keep and the prover knows | language | 7 |  |  | 7 | open |
| maps-in-place | A map that only one value holds is changed where it stands, and looking up what was just put costs nothing | machine | 6 |  |  | 6 | open |
| no-text-lost | What a source says is used or refused: leftover words, values nobody takes, names and keys given twice | language | 6 |  |  | 6 | open |
| permission-as-data | What a program may do stands as data beside it, with targets, limits and a period, and the gate proves that it does nothing else | tool | 6 |  |  | 6 | open |
| recursion-in-a-circle | Functions that call each other are proven, and a number that is at least 0 and not 0 is at least 1 | proof | 6 |  |  | 6 | open |
| every-fault-at-once | One reply names every fault, each once, and none that only follows from another | reply | 5 |  |  | 5 | open |
| layout-by-type | A declared layout gives its offsets and names to every other language that reads the same bytes | language | 5 |  |  | 5 | open |
| nothing-unread | What a program makes and nobody reads is named: parameters, parts of a result, constants passed on, functions out of reach | reply | 5 |  |  | 5 | partly, 1 of 3 |
| planted-faults | The command plants faults in a program and its checks and names those that no test notices | tool | 5 |  |  | 5 | open |
| range-with-end | A range is given by its two ends, and by a step | language | 5 |  | 202 in 75 | 3 | open |
| small-options | An option of a small value takes one machine word in lists, maps and tuples, so that nobody writes -1 for "none" | machine | 5 |  | 312 in 111 | 2 | open |
| exact-command | A reply names the exact command and compiler, and a build can ask for one of them | tool | 4 |  |  | 4 | open |
| foreign-callers | A caller in another language gets types for variants, and an input that breaks a precondition is refused the same way everywhere | tool | 4 |  |  | 4 | open |
| lengths | The length of a list, text or map is at least 0 for the prover, at no extra cost | proof | 4 | 1 (22) |  | 3 | open |
| remainders-and-shifts | A remainder and a shift to the right have a range that the prover knows | proof | 4 |  |  | 4 | open |
| vectors-and-scenes | Games ask for vectors in fixed point, tables in columns, scenes and replicated state as declarations | language | 4 |  |  | 4 | open |
| append-wait-swap | A program appends to a file, waits for a change, and replaces a file only if it still is what was read | language | 3 |  |  | 3 | open |
| compiler-as-functions | A BAIFAI program compiles, checks and runs another one with functions of the language | tool | 3 |  |  | 3 | open |
| constants-once | A value without arguments is worked out once, however often it is read | language | 3 |  |  | 3 | open |
| file-errors | A file that can't be read or written says why, and an unknown service of the host is no empty answer | language | 3 |  |  | 3 | open |
| listening-socket | A program waits for connections through typed handles, with mocks for its tests | language | 3 |  |  | 3 | open |
| names-of-twins | Functions with the same content keep their own names in calls, replies and edits | reply | 3 |  |  | 3 | open |
| needed-version | A module names the version of the language it was written for, and an older command says so first | language | 3 |  |  | 3 | open |
| one-command | One call gives everything about a program that nobody trusts yet, and a file of the wrong kind is answered with the missing step | tool | 3 |  |  | 3 | open |
| order-of-effects | A declared rule says what has to happen before or after an effect, and no path may leave it out | language | 3 |  |  | 3 | open |
| steps-with-effects | The step of a fold or map may read files, call the net or belong to a recursion, and the loop shows it | language | 3 |  |  | 3 | open |
| tail-transfer-evidence | A build can require a tail transfer and report its bound on live frames independently of call depth | machine | 3 |  |  | 3 | open |
| text-with-holes | A text has named holes, and every value goes through the escaping that the text names | language | 3 |  |  | 3 | open |
| difference-of-types | A type that doesn't fit is shown as the difference, and a wrong call with the operator's signature | reply | 2 |  |  | 2 | open |
| file-in-program | A program takes the bytes of a file beside it into itself when it is built | language | 2 |  |  | 2 | open |
| files-in-tests | The files of a test have folders and listings as on the disk | language | 2 |  |  | 2 | open |
| layout-and-tokens | The command writes a source in the layout that costs least and counts its tokens | tool | 2 |  |  | 2 | open |
| named-stop | An impossible case stops with its name, can be caught at a boundary, and the gate proves that it is never reached | language | 2 |  | 2 in 2 | 2 | open |
| overflow-as-a-value | A sum, a difference and a product say so when 64 bits don't hold them | language | 2 |  |  | 2 | open |
| parameter-names | A signature may name its parameters, and the body uses the names | language | 2 |  |  | 2 | open |
| raw-text | A text of another language stands as it is, over several lines and without escapes | language | 2 |  | 64 in 27 | 2 | open |
| settings-and-counters | A setting or a count reaches the functions that use it without being passed from one to the next | language | 2 |  |  | 2 | open |
| written-values | A literal is written in any base wherever a number stands, and a text takes bytes as \xHH | language | 2 |  |  | 2 | open |
| apply-a-fix | A repair that the command has tried is applied by a command | tool | 1 |  |  | 1 | open |
| computed-bit-offset | bits takes an offset that is computed | language | 1 |  | 88 in 28 | 1 | open |
| derived-values | What a value is gets declared, and the machine works it out on demand and once for each argument | language | 1 |  |  | 1 | open |
| effects-by-name | A set of effects has a name that grows with the language | language | 1 |  |  | 1 | open |
| hidden-names | A name that hides another one and is never read is refused | reply | 1 |  |  | 1 | open |
| local-places | A function keeps values in places of its own and changes them, and from outside it is still a pure function | language | 1 |  |  | 1 | open |
| map-with-default | A map can have a value for every key that isn't there, as part of its type | language | 1 |  |  | 1 | open |
| text-by-characters | A text has its length, its places and its parts in characters | language | 1 |  |  | 1 | open |

## Built, but locked behind a gene

| Demand | What is asked | Places in programs | Rows | State | Advice |
|---|---|---|---|---|---|
| smaller-and-larger | The smaller and the larger of two numbers, and a number without its sign, are functions of the language | 426 in 142 |  | locked | open: agents write them by hand everywhere, and a shorter name than @std.min costs nothing |
| tuple-by-names | The parts of a tuple get names in one step: (unp (a b) pair body) | 174 in 47 | 1 | locked | open: without it each part needs a line of its own in a `let` |
| fixed-point-functions | Products and blends of numbers with twelve fraction bits |  |  | locked | remove: mul_shr gives the exact product for any number of fraction bits |
| tuples-in-verify | verify proves what the strict build proves, also where values lie in tuples |  |  | locked | open: the strict build always uses both, so the two commands disagree without a reason |
| type-names-in-json | A module in JSON gives a type a name and uses it |  |  | locked | remove: type_pool does the same without a switch, and agents write .bfc |

## Built, but used by no counted program

| Demand | What is asked | Places in programs | Rows | State | Advice |
|---|---|---|---|---|---|
| prefix-form | A second form of the source, .bfp, needs fewer brackets and has records, tables, codecs and state machines |  | 1 | unused | keep: programs outside this count are written in it. Once records, decode-by-type and closed-codes give .bfc what only this form has, translate them and remove it |
| fields-at-chosen-places | The fields of a word stand at places that hardware has chosen |  |  | unused | remove: packed with a field for the gap gives the same places, and txn writes a field without dropping high bits, as putfield does |
| numbers-side-by-side | Four small numbers in one word are added, multiplied and blended at once |  |  | unused | keep pack4, lane4, swar_dot4, rescale and mul_shr_q12: a program outside this count uses them. Remove swar_add4_sat and swar_lerp4: nobody does, and a program can have them as functions of its own |
| open-places | A program with a place that is still open is checked, and the command says what belongs there |  |  | unused | keep for now: `baifai holes`, `fill_hole` and `--allow-partial` need the word. But none of the 1,034 refused versions in bench/replies had one, so ask again after the next trial |
| second-names | A second, longer name for a word: list_fold for fold, bit_and for band, bi_add for bi+, (ctor Some x) for (Some x), (untag x) for x |  |  | unused | remove: no counted program and none of the 1,034 refused versions has one. Keep add, not, ushr and the like, which agents do write, and copy, which the compiler itself writes into a printed function |

## Rejected

| Demand | What is asked | Places in programs | Rows | State | Advice |
|---|---|---|---|---|---|
| closing-brackets | A closing bracket that closes nothing is taken out when only one deletion compiles |  | 14 | rejected | A unique compiling deletion can still change a grouping or postcondition. Keep diagnosis and explicit repair until intent is protected. |
| what-a-verdict-rests-on | A verdict is never given over nothing or by mistake, and it says what it took as given and who made it |  | 95 | rejected | Artifact identity alone cannot establish trusted assumptions and prover identity for every verdict. Keep unproved cases and the independent controls visible. |
| loops | A loop is said where it is used, can stop early and needs no written measure | 8287 in 671 | 11 | rejected | Early exits and implicit measures still require termination and resource proofs. Keep the current explicit obligations. |

## Met

| Demand | What is asked | Places in programs | Rows | State | Advice |
|---|---|---|---|---|---|
| python-spelling | The short form takes Python as it is written, with Python's meaning or a refusal |  | 55 | met |  |
| fields-in-a-word | Bit fields of a word have names, and a value that doesn't fit changes nothing | 100 in 29 | 9 | met |  |
| requirements-stay | What an operator requires stays the same through every edit, also the next one |  | 10 | met |  |
| folds | Map, filter, fold and scan go over lists, bytes and places, and an option's default is computed only if it is needed |  | 7 | met |  |
| loops-without-lists | A native loop over a range builds no list, and a check guards its speed |  | 4 | met |  |
| case-over-keys | A case over numbers or texts computes one arm, several keys can share it, and no key stands twice |  | 2 | met |  |
| half-open-searches | A search between two places that move towards each other is proven |  | 2 | met |  |
| arms-by-name | An arm of a match counts by the name of its variant, in any order, and a wrong name is refused |  | 1 | met |  |
| writes-that-last | A file is written whole and under its name only when it is on the disk |  | 1 | met |  |
