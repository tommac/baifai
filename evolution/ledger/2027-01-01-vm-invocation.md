Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Specify the result at a mutual call boundary | A strictly terminating invocation can still report the wrong error, use the wrong result for a postcondition or restore an incorrect depth. | Add a compositional result equation for each mutually recursive entry. Check the exact first error, evaluator arguments, child rank, result ID, remaining fuel and every state component. Keep both members and their declared measures intact in all ten [negative controls](../../tests/self_proof_invoke.py). | Unsigned. The guarded guest passed 14 examples and rejected ten changed implementations. Five independent kernel claims passed. The native result contract and machine refinement remain open. |

For guarded compiler image `2c6891f4e08dde0219fa41fe6382aae36cfc63efde109b87a1724236e451b53d`, the Lean equation quantifies over every common evaluator function. It projects the actual state updates, value read, declared fuel measure and all branch choices. The evaluator's behavior is a separate obligation. The guest checks the guarded group's safety independently. Five stale identities were refused and a run without Lean gave no result credit.

The first negative fixture duplicated one function without its recursive partner. The guest correctly refused its orphaned measure. The repaired fixture duplicates the group, redirects its internal calls and verifies that only one instruction changed. Visible o200k_base counts for the first kernel log, refused fixture, successful replay and run without Lean were 118, 628, 1,004 and 794. The harness, generated kernel test and guest fixture measured 4,724, 29,867 and 5,250 tokens. Provider totals were unavailable.
