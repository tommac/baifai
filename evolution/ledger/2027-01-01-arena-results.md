Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Connect typed arena constructors to exact append results | Six postconditions spelling out both the old index and the extended arena failed with E_TOTAL_UNPROVEN at equality in vm.alloc_val. Requiring that exact generic result separately and calling the verified allocator with each complete six-field record passed. | Extend the native result rule to instantiate a proved callee equality at the original arguments and discharge a caller’s fully expanded tuple and list result. Require the six expanded postconditions without any new input restriction. Reject a changed tag, a replaced payload, a dropped prefix or a constant index. Refuse to substitute an unproved or changed callee. | Unsigned. The [arena postconditions](../../compiler/successors/arena-results.json) pass as a group. Native substitution for the six expanded statements remains open. |

On the membership-checking successor, strict native verification accepted
the two existing results and these ten new ones. Four directly specify
initialization, state replacement, JSON node append and generic allocation.
Each of the other six depends on the exact result of vm.alloc_val in this
same edition. Inspection confirmed each dependency and all postconditions.
The four compiler tests passed. Changing the implementation and keeping
the contract fixed gave E_COUNTEREXAMPLE for each of the ten functions.
A second set of tests changed each contract with the original body fixed,
also giving E_COUNTEREXAMPLE. These results do not establish valid input
handles, ordered map construction or resource sufficiency.

The failed expanded trial used 1,376 o200k_base tokens of specification
and 538 of diagnostics. The four-result trial used 959 specification tokens.
Both passing build and strict reports together used 29,010 tokens. The
ten-result file uses 1,164, the three temporary test scripts 1,035, the
compiler test report 346 and the four mutation reports 81,811. These are
text measurements of retained local artifacts, excluding provider totals.
