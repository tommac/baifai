Demand: loops

# Loops that can stop early

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Loops that can stop early | A search, a parser or a comparison written in BAIFAI needs a recursive helper with a measure, or a fold that carries a flag and runs to the end. Both repeat the end condition and every outer name that the body uses. | `(loop (i FROM TO) BODY END)` and `(loop (x xs i) ((n 0)) BODY END)`, with `(next …)` to go on and any value to stop. Build and prove the [sessions](../../tests/loops.txt), and refuse every [planted fault](../../tests/guarantee_loops.py) in a loop. | Implemented in the `.bfc` front end and the guest verifier. Unsigned. |

## Implementation and boundary

A loop becomes blocks inside the function around it, so its body sees the names there, `?` returns from that function and no call depth is used. The prover cuts
the loop at its head. It knows the range of the position, and everything established before the loop about values that no round changes. About carried values it
knows only what a test in the body says, or an invariant written in blocks. Program ids of existing sources stay the same.

The module format already had loop heads with an invariant and a measure. What was missing was a way to write one and a proof of it.

## Open

- `loop` exists in `.bfc` only. The prefix form and the short form have their own loops.
- A carried value has no written invariant. Where the prover needs one, the loop has to be a `fold` with a step that has a contract.
- The step of a `fold` may not call the function around it: `E_DIVERGE` refuses the generated loop although both functions have a measure. Accept it if the
  measures of all functions in the cycle shrink together. Test: a tree walk whose step calls the walk is proven, and one whose step passes the same node on is not.
