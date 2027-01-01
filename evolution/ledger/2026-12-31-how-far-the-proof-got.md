Demand: proof-within-a-budget

# A refusal says how far the proof got

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| A refusal says how far the proof got | A strict build of a module with a thousand functions ended with a list of diagnostics, and after an hour without any reply on one of them. Nothing said how many functions were proven, which only waited for others, and which the prover had given up on. | Judge each function on its own within a limit and count: proven, refused with a reason, waiting for a refused one, undecided by name. Test with a module of 103 functions in [the replies](../../tests/replies.bfc), and with one that used to end without a reply. | Implemented as `judged` for modules of 20 functions or more. Unsigned. |

## Implementation and boundary

The work for one function now has a limit that doesn't depend on the time of day or on the machine, so the same module gives the same answer everywhere. A function
that reaches it is `undecided`. That is no verdict against it, and the build is refused all the same.

`waiting` counts functions that fail only because of one that they call. Without `--full` the gate explains the first 100 functions without a proof, and `omitted.unexamined`
counts the rest, so `refused` is then a lower bound.

## Open

- Name the functions that nobody examined, so that the next call can ask for exactly those.
- The limit covers the tactic for sums, but not the scalarizer for variants. `os/aws/kernel.bfc` runs out of 2 GiB there, as it did before. With the sums tried first
  it is proven in 0.1 seconds. That order isn't used, because it takes 40% longer over 1,453 sources and puts another tactic into certificates whose bytes are pinned.
  Give every tactic a limit in steps, and go on with the next one. Test: this kernel is proven within 2 GiB, and the four certified digests in
  `evolution/meta_manifest.json` stay as they are.
