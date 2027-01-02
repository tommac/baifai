Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Check reads and branch targets inside the guarded compiler | Two [additional result statements](../../compiler/successors/next-results.json) passed the strict composition rule. A different order of equivalent operations can still leave a result unproved. | Give BAIFAI contracts a typed proof of equivalence for dependency-preserving reorderings of total pure instructions. Check result types, call identities, argument positions and ordered concatenations. Accept independent byte reads in reverse evaluation order. Refuse a substituted byte, an incorrect cursor, omitted branch tag, changed error order or changed charge. | Unsigned. Exact composition passed. General reordering and runtime refinement remain open. |

The 31-result candidate has program ID
`7974dc0bac7b33bd4d1415338b955aaf284638ea29c1e032bca4cfbceb854275`.
On the pinned input with 29 results, only two new postconditions were
added. The guest strictly checked all 182 functions and ran four compiler
tests at 3,584 MiB. The two new results cover composition with the existing
byte reader at four wrapping offsets, and the list of targets for tags 1
through 3 with an empty list for every other tag. The byte reader's zero
fallback remains a separate obligation. No operator signature or new trust
root is implied.

In the local VM trial with the ordinary memory setting, the 181,222-byte
candidate rebuilt itself exactly in 132,475,510 compilation steps and
9,118,609 contract steps. The VM rejected 31 independently altered
implementations under their unchanged result statements. This trial
establishes one fixed point on that runtime. The 151 functions without
embedded results still need them. The compiler and VM remain development
candidates.

Ten sidecar drafts and logged failures were retained in
`target/native-followup`. Broader trials including nested encoders, padding
or a node identifier were interrupted before completion. A diagnostic
probe without tests was also stopped and receives no credit. The guest
left six byte, list and string access results unproved and reported an
unresolved mutually recursive caller. A first mutation harness invocation
failed to resolve its import path, and an export probe used an older
Python without strict zip. Corrected runs retained the original inputs,
tests and limits.

Visible o200k_base counts were 5,896 for the ten proposed sidecars
including 333 for the selected one, 357 for its mutation and pin module,
14,250 for the final strict build log, 687 for the two new counterexample
records and 618 for the access refusals. These are text counts. Provider
totals and internal model work were unavailable.
