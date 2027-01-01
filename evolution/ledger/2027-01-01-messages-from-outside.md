Demand: decode-by-type

# What a text from outside has to be is declared once

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| What a text from outside has to be is declared once | Programs take requests and records apart by hand, member by member. A member that the reader doesn't know is skipped, and a wrong type is often read as "not given". A call of the OS that gives rights skipped a limit that it didn't know and gave rights for everything. | Let a declaration say the members, their types and limits, and make the reader from it, so that whatever isn't declared is an error. Test with random declarations and damaged texts against another reader, and with each kind of recorded fault. | Implemented as `message`, `decode` and `encode`, in the section "Messages" of [the front end](../../toolchain/compact.bfc), with the [message suite](../../tests/guarantee_messages.py). Not in a release. |

**Observation.** A reader by hand asks for the members that it knows. It can't say anything about the others unless its author also counts them, and it has to keep "missing" and "wrong" apart at each member. The faults on record are of these kinds: an unknown member that should have limited a right, a wrong type taken for a missing member, members of another operation, a control character written into a text as it is, and bytes that are no UTF-8.

**What was built.**

```text
message Grant (who S 1..64) (path S) (until O<I>) (mode ("read" "write") = "read")
message Act by op (Mint "mint" (grant Grant) (uses I 1..100)) (Keys "keys")
(match (decode Grant $0) ((e) ...) ((g) ...))
```

`decode` gives `R<S,Grant>`, so the case of a text that isn't a `Grant` can't be left out. Unknown, missing and doubled members, other types, sizes outside the limits, and text behind the value are errors with the path of the place. `by op` gives a variant type, so a member of one operation is unknown in another. `encode` writes a text that `decode` reads back. The readers are functions in `.bfc` that the front end makes, and the strict gate proves each of them: they end, and no bytes make them trap. The kernel of the language and the prover didn't change.

**What it doesn't cover.** Only JSON. The proof says nothing about whether a reader takes exactly the texts of its declaration; that is tested. Numbers are whole. A message can't contain itself. An error names the first fault and not all of them. Readers by hand are possible as before, and nothing points them out.

**Measured.** 7,000 random texts for 140 random modules, 3,205 of them not a message, were taken or refused as by a reader in Python, and what was taken was written back the same. All modules pass the strict gate. 17 cases replay the kinds of fault above, and 18 wrong declarations are refused. Reading one order with three members, as the OS does it by hand, is 148 tokens (o200k). Declared, it is 53, and the error says which member is wrong. A text of 969 KB with 20,000 records is written twice, read and compared in 0.04 s. 1,470 existing sources give the same bytes as before.

**What got in the way while writing it.**

1. The first version took a text that broke off behind a comma, where all members had been given. No rule of the language could notice that. A promise "this takes exactly the texts of that grammar" has no form.
2. `run` stops a test after 100,000 steps and calls it failed, as if the assertion were wrong. Six tests looked like wrong readers and were only long.
3. Variants of two types with one name need the name of the type in front. The front end says so, but only where one of them is used.

**Proposals, unsigned.**

- *A test that ran out of steps isn't a failed one.* `run` reports it as `undecided`, with the number of steps and the option that raises them. Acceptance: a test that needs more steps than allowed is never reported as `failed`, the exit code still isn't success, and a wrong assertion is `failed` as before.
- *The schema of a message as a text.* `(schema Grant)` gives the JSON Schema of the declaration, so that a server which lists its tools can't describe other arguments than it reads. Acceptance: for random declarations, a validator for JSON Schema takes the same texts as `decode`, apart from doubled members, which a schema can't speak about.
- *Point out a reader by hand.* A strict build lists functions that look up a member by name in a text from outside and have no error for the rest. Acceptance: the reader in the observation is listed, and no reader made from a `message` is.
- *Records in bytes.* The same declaration for records with fixed places, such as a packet or a block on a disk, with the length and the order of the bytes. Acceptance: the header of an IPv4 packet is declared in one form, and a packet whose length disagrees with the bytes is an error.
