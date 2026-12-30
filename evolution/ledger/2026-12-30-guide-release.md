# Bound the encoded size of an output

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Standalone proof guide | A relative link broke away from the repository and the HTML took 130,442 bytes. The revised page with the Prover companion takes 128,661. | Let the checker track a UTF-8 byte bound on a string. Test multi-byte characters on both sides of a limit. | Packaging checks added. Language change open and unsigned. |

## Observation

The first 2.3.0 rehearsal failed on a relative link to the proof
protocol. The HTML also exceeded the single-file uploader's bound.
The second rehearsal cleared the links and sizes, then stopped
because the reference CLI was still building. All 38 fenced blocks
match the first candidate byte for byte. The download now links to
the protocol for its own release.

The first local gate also ran out of time on the library under load.
The per-command limit stays at 120 seconds. A timeout grants no proof.

## Proposal and acceptance test

Let a result contract bound the UTF-8 byte length of a string
before a caller stores or transmits it. Carry bounds through
concatenation, counting the encoded bytes of each operand.
For an output strictly below 129,008 bytes, accept 129,005 ASCII
bytes followed by é and reject 129,006 followed by é. A character
count alone must leave the byte bound unproven. Check both lengths
against the bytes written by the guest. No signed change.

## Measurement

The complete guide went from 16,658 to 16,247 visible `o200k_base`
tokens. The added test lines took 176. These counts exclude prompts,
repeated runs, tool output and this report. Provider totals unavailable.
