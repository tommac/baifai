# What the interpreter proofs cover

A passing check applies to one interpreter image. Each entry below gives the
remaining assumptions. No result here authorizes skipping a check or changing a
budget. An interrupted proof gives no evidence.

## Run the 2.3.1 checks

Use the guest build on Apple silicon, Lean 4.37.1, the [five model files](../../tests/guarantee_model.py)
and the [released prover](../../evolution/prover.lock). Run from the repository root.

```sh
make vm-refinement BAIFAI_MODEL=../BAIFAIProver BAIFAI_PROVER=target/BAIFAIProver
```

The [runner](../../tests/vm_refinement.py) builds the two small modules and
interpreter with the rebuilt guest. It compiles model dependencies into a
private directory. Each kernel check audits named theorems and the permitted
logical axioms. Replays use the actual guest CLI. The report keeps all results
under the same guest, host command and interpreter hashes. Each section below
defines a separate claim.

| Evidence | What follows | Where it stops |
|---|---|---|
| [Entry](../../tests/vm_loader.lean) | The two whole images resolve their single entries, initial PC, executable region and serialized result expression. | The parser recognizes the reviewed layout. It does not establish the general loader, input JSON, hashing or certificate validation. |
| [Body](../../tests/vm_transition.lean) | For the sentinel and checker the interpreted SSA fragment reaches the expected result on each branch. The sentinel rejects two body ticks. Checker inputs survive handle allocation and later arena extension. | Assumes sufficient call fuel, correctly projected operands and primitive meanings. The starting arena length plus one for the target or three for the checker must be below 2⁶². |
| [Contract](../../tests/vm_post.lean) | For the two decoded predicates the projected postcondition graph checks the supplied subject and agrees with the parsed requirement. | Only these pure comparisons, their joins, counters and error branch. Value resolution and the primitive comparisons are assumptions. |
| [Composition](../../tests/vm_execution.lean) | After resolving handles, a successful checker decision identifies the loaded target and its required result for every signed input pair. A forged descriptor fails. | The bridge checks the projected state, carries the returned step counter, and binds the resolved subject to a symbolic handle. The host, extraction, and full arena and trace contents remain assumptions. |
| [Invocation](../../tests/vm_invocation.lean) | The projected 65 blocks of `vm_invoke_fn` and `vm_invoke_body` preserve the body return handle. With trust off, a declared post must return true on it. An existing recursive measure must strictly decrease and stay nonnegative. | The callbacks for regions, trace recording, failures, certificate lookup and slot decoding are total parameters. The proof erases diagnostic detail. With trust on it models the bypass decision without proving any certificate sound. |
| [Registers](../../tests/vm_registers.lean) | Every defined prefix in the flat SSA semantics has a matching list-register run. The compiler theorem uses the 193-region v3 certificate. | Nonnegative representable indices and lengths, common primitive, selector and nested call meanings. Exact prefix length counts flattened actions. The missing-read control gives a concrete counterexample to the converse. |
| [Arithmetic](../../tests/vm_arithmetic.py) and [lookups](../../tests/vm_collections.py) | Checked division and remainder, byte slots and option results for five compiler lookups agree with their projected operations. | Resolved typed handles, arena capacity, primitive operations, ordered map keys, coherent comparison and sufficient resources. Replay of extracted functions must preserve their actual node IDs. |

The [translation harness](../run.py) appends the register theorem to the current
generated witness in a separate file for each case. This keeps published witness
bytes intact and makes the kernel recheck the exact library used for a new
compiler proposal. The companion check on the original v3 runs independently.
A passing region proof says nothing about whether its source states the desired
answer. The linked BAIFAI [register tests](../../tests/vm_registers.bfc) retain
the open padding-loop obligation. Its signed back-edge measure has an external
Lean proof.

## Tail-call interpreter

The alternative VM source starts with SHA-256 `fcac1c54b523` and builds image
`8d8e857feb6d`. The tests compare all 64 digits. Use a checkout containing the
candidate, or point the two explicit checks to the corresponding source.

```sh
make vm-tail-post VM_TAIL_SOURCE=/path/to/toolchain/vm_host.bfc
make vm-tail-loader VM_TAIL_SOURCE=/path/to/toolchain/vm_host.bfc BAIFAI_MODEL=../BAIFAIProver
```

The [tail proof](../../tests/vm_tail_post.lean) checks the projected skip rule,
post evaluator and frame-retention guard. Folding postchecks in return order
over frames saved by that guard gives the same reply as retaining them all.
For every stack whose length fits in a signed 64-bit word, the eight-block
`vm_unwind` projection visits frames in reverse order, preserves the first
failure and never indexes a missing frame. This holds for arbitrary total
resume callbacks. The post-only specialization therefore checks the same
requirements in the same order as retaining all the frames. The projected
`vm_resume` supplies the suspended block, caller parameters, updated slots and
next instruction to the region callback. On success it applies `vm_finish`
and `vm_charge`. Positive charges exceeding the remaining budget return
`E_RESOURCE`. These results assume the register, region, budget and trace
callbacks. The semantics of those callbacks and the construction of the
initial stack by `vm_chain` remain open.

In a checkout with this VM, `make vm-tail-refinement` checks the loader,
returns, arithmetic and collections on the same interpreter image. The
older invocation and body proofs remain exclusive to `make vm-refinement`.
The test for the loader explicitly selects a separate instruction profile for
the two call-free examples. Arithmetic and collection replays identify the
checked-out VM by source, compiled bytes and inspected instructions.

The 2.3.1 invocation, control and contract graphs cannot be credited to
2.3.2. The new call loop, suspended register files, deferred charges, depth,
failure replay and traces need their own complete simulation. Neither edition
has a proof covering every instruction, recursive call, effect or backend.

### Tail-call progress and failure replay

The [signed clock](../../tests/tail_clock.lean) accounts for the separate
step and contract limits, including scaling, clamping and the four extra
ticks in the loop measure. With unchanged limits and both counters in
bounds, a positive charge that fits decreases the measure without wrapping.

The [chain test](../../tests/tail_chain.py) runs under `make vm-tail-post`.
Its [Lean model](../../tests/tail_chain.lean) checks depth and fuel
refusals, and the choice between returning a result and replaying from
the initial state. A second request for replay returns the internal error.
For any finite sequence of turns with the checked decrease and a final
stack whose length is representable, completion charges the tail debt and
resumes the saved callers in reverse order. A stalled measure cannot
supply a successful projected path.

The turn function, storage, traces, the control-flow projection and the
meaning of the charged operations remain assumptions. These lemmas do
not establish that every actual turn advances a counter, that replay
reproduces every effect, or that every loaded program meets its contract.

The new entry projection checks all 40 blocks of `vm_invoke_body`.
Both a completed body and a suspended transfer must have passed the
entry checks selected by the caller. If a recursive variant and a prior
measure were supplied, the current measure must be nonnegative and
strictly smaller. Correct selection of the ancestor, justification of
the precondition bypass flag and execution of the nested region are
separate obligations.
