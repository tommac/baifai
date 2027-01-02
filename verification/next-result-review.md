# Review of the two additional compiler results

A separate AI reviewer compared [both proposed contracts](../compiler/successors/next-results.json)
with requirements from consumers and the [earlier review](guarded-result-review.md).
The decisions cover the two additions at 31 embedded postconditions.
The [preceding review](native-result-review.md) covers the first 29 under
its own assumptions. The review grants no operator authority.

| Declaration | Scope | Accepted result and remaining assumptions |
|---|---|---|
| `bin.read_u32_be_u` | Composed | At each of four consecutive signed cursor positions, take the byte if present and zero otherwise. The result is their unsigned base-256 value, most significant byte first. This depends on the exact byte lookup below. |
| `check.term_targets` | Local | Preserve the complete ordered list of edges and their arguments for jump, branch and match. Return the empty list for every other signed tag, including return and trap. |

## Why these statements suffice

The [word loader](../tests/self_proof_words.py) needs an unsigned word in
the range 0 through 4,294,967,295. The [lookup rule](../tests/vm_collections.py)
requires a zero default and the byte range is 0 through 255. Each of the
four bytes occupies its own eight bits, so the contract's bitwise union
equals base-256 accumulation. Positions use wrapping signed 64-bit
addition. An overflow in a positive increment of at most three lands
at a negative index, which contributes zero. At offset −1 on
`01 02 03 04` the answer is 66,051. A partial word keeps its present
bytes. This operation gives no evidence that four bytes were available.
The lookup itself has no embedded result declaration in this image.

The [graph traversal](../tests/self_proof_loops.py) needs all possible
successors. The [edge checker](../tests/self_proof_checker_results.py)
uses tags 1, 2 and 3 for jump, branch and match. With integral tags the
closed interval in the contract selects exactly those three forms.
Structural equality preserves duplicates, order and every operand.
Returning no edges for an unknown tag does not validate that tag.
Arity, destination validity and reachability require separate checks.

## Scope of the replay

| Subject | SHA-256 or identifier |
|---|---|
| Contract file | `b5253bf0fa6d284b3f28d7c765bdbbbec1a632dcd6331d6ff6edea0baea17b0b` |
| Candidate before certificates | `6bd6caa1b99df182367d96c7bc07116b5ed2c44d15a68ff1d176fd93d7dddf97` |
| Program | `7974dc0bac7b33bd4d1415338b955aaf284638ea29c1e032bca4cfbceb854275` |
| Reader node | `655e1c5aeb040eb6ae7c5203ff13160404982e672120e3d66645eb66d234e2cc` |
| Byte lookup node | `83668b6d78185615964da88eeb9da0808c949fa3dfe71e1fe18ecf97355a8787` |
| Target selection node | `09fbfbeff36693152b7125f6b0bad083b5dd8395def9b3692b2c000f55f15605` |

The raw candidate returned the independently calculated unsigned
big-endian value in 91 direct export calls. The inputs crossed seven byte
strings of lengths zero through eight with 13 offsets including −1,
both signed extremes and the two positions before the maximum. I padded
out-of-range positions with zero before using unsigned integer conversion.

A strict guest build of the three extracted nodes preserved all three
node IDs. The probe image SHA-256 was
`10a66257d4fc25dec77ab05ba1da3cefab151535cd51e1fa43bcdbe0945bd643`.
Under VM `8d8e857feb6d0208aca72cbeeda48d5cb07b154b2f94ff0d9b9364f89b56b828`
with trust and I/O disabled, all 12 target selections agreed. The probes
used tags −1 through 5 and both signed extremes with repeated destinations,
plus empty and single-edge lists. A combined sample run reached the
75-second test timeout. The two counts above cover the completed
separate runs only.

The [negative controls](../tests/next_results.py) keep the contracts
fixed. Removing jump edges and replacing the low half of the word with
a constant both produced postcondition counterexamples. The finite
probes support the review. They establish neither universal VM refinement
nor correctness of other compiler results.
