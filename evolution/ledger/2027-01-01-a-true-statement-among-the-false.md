Demand: what-a-verdict-rests-on

# A true statement among the false ones

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| A true statement among the false ones | Six stored controls that had to be refused are true for every input. They were written for a prover that couldn't tell, and a stronger one proved them. | Have the exact judge decide each control that must be refused, where it can read it, and let the prover cancel the same part of a position. Test that each such control has an input that breaks it. | The six are corrected and 27 broken provers are new in [the list](../../tests/wrong_provers.py). The language proposals below are open. |

**Observation.** With proofs about sums of several values, the prover accepted six programs in [the stored controls](../proof_controls.json) that it had to refuse. For instance `sat($0 + 10) - sat($0 + 20)` was said to overflow. It lies between -10 and 0. The controls should show that two lists with different elements aren't the same list, but the result didn't depend on that. [The judge](../../tests/judge.py), which shares nothing with BAIFAI, says for five of them that they hold for all inputs. The sixth is plain: a permission that only asks for the length of a list covers each list of that length.

**What was done.** Each of the six has a sharper version in its place, where the difference counts and an input overflows. The old ones moved to the programs that must be proven. None was deleted.

The judge was made exact for lists, maps, texts and bytes that a function writes out, for loops over them, and for positions and lengths. It knows now that no input meets a precondition, so a refusal for that reason is no lost proof. An input that the model ran through isn't asked for again. Nothing that it must decide was made easier.

**Measured.** In 3,000 random programs the strict gate accepted 21,017 functions, 1,641 of which the prover of 2.2.0 refuses. None is false: the judge confirmed 21,013 for all inputs, and the other four, which rest on the prover's word, withstood 5,000 inputs each. 43 functions that 2.2.0 accepts are refused because no input meets a precondition, as the judge says too. 1,818 refused functions are true for every input, which is what the prover can still learn. In 2 programs the command of 2.2.0 ran out of 2 GiB, so there was nothing to compare. Each of 47 provers with one broken rule is exposed by a stored control, 27 of them for the rules about sums, products, quotients, bits, lists and maps.

**What 2.2.0 can't confirm.** Three recorded lists expected both commands to say the same. Of 1,034 refused versions of the recorded trial, 143 get further with our prover: 46 are proven as they stand, 12 after the repair that the reply offers, and 85 now fail in a test of their own. 2.2.0 finds no proof for any of these, and no input that breaks one. Nine programs of the library were only tested and are proven now, and each was read before it was listed. Every such difference is recorded by name with both verdicts, so that a new one fails the run.

**Proposals, unsigned.**

- *A position behind a length.* `(byte_at (bytes_concat a b) (+ (bytes_len a) 1))` is byte 1 of `b`. The prover finds the element, but writes the position as `len + 1 - len` and doesn't see that this is 1. Acceptance: the postcondition `(== (@at (bytes_concat $0 $1) (+ (bytes_len $0) 1)) (@at $1 1))` is proven where `$1` has two bytes, and with 2 in place of the last 1 it is refused.
- *A control names its input.* An entry that must be refused says for which arguments it fails, and `make rebuild` runs the function there. Acceptance: the six old entries would have been rejected on the day that they were written.
