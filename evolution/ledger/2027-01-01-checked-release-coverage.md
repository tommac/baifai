Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep proof counts attached to the reviewed compiler | At 81a809ac the released compiler lineage has strict closure for 162 of 181 functions. A different image has 182 of 182, two in-image postconditions and 29 open review findings. A version label alone cannot distinguish these claims. | Add a BAIFAI query that joins a release manifest to proof records by image and complete node identity. Report strict closure, external equations, embedded postconditions and open findings separately. Reject swapping the two image hashes, dropping a node, relabeling a projection as embedded or presenting a draft as published. | Unsigned proposal. The 2.3.3 site test checks the published wording against expected counts. The general query remains open. |

An isolated preview used a private test tag on the exact draft revision, the guest command with digest prefix `5fd5144543c7` and Prover companion `60f55f6a`. The first version used 5,637,984 aligned bytes. Shortening the verification page kept the guide intact and brought the 111 files to 5,634,112 bytes under the 5,636,096-byte limit. All three guest example runs passed. The previous public page manifest yields 47 single-request updates. The catalog, full text, Reader and main search index require an image change. No preview grants publication authority.

The two page diffs measured 3,361 and 4,018 visible `o200k_base` tokens. The failed and successful site checks used 474 and 345. The local integration harness measured 2,140. Its offline checks refused six changed drafts and a changed main branch. The 50-token preflight log records a name resolution failure before any write. Provider totals unavailable.
