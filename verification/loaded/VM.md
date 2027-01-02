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
`E_RESOURCE`. This first lemma takes the register, region, budget and trace
callbacks as parameters. The composed result below instantiates the budget,
region and trace transitions and derives the stack bound.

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

These are intermediate results. The [composition check](../../tests/tail_turn.py)
uses this exact kernel input as a dependency. It builds the path and stack
bound for the instantiated control projection.

The new entry projection checks all 40 blocks of `vm_invoke_body`.
Both a completed body and a suspended transfer must have passed the
entry checks selected by the caller. If a recursive variant and a prior
measure were supplied, the current measure must be nonnegative and
strictly smaller. Correct selection of the ancestor, justification of
the precondition bypass flag and execution of the nested region are
separate obligations.

## Progress through the binary export

Run `make vm-tail-post` or `make proof-pilots`. The harness rebuilds and
cross-checks the interpreter with the pinned v3 guest, inspects the image
and regenerates the Lean equations. A changed input, missing theorem,
unexpected axiom, timeout or ill-typed negative test fails the check.
The projection applies to image
`8d8e857feb6d0208aca72cbeeda48d5cb07b154b2f94ff0d9b9364f89b56b828`.

| Layer | Checked property | Boundary |
|---|---|---|
| [Entry](../../tests/tail_export.lean) | A successful projected `eval_export` passes decode, static checks, target resolution, argument conversion and invocation. Both returned counters fit the actual configuration. The output and value handle come from the returned state. | Decoder, static checks, storage and serialization are parameters. Exact arity and an empty diagnostic list require representable lengths. [Allocation checks](../../tests/tail_allocation.py) track state provenance across successful JSON conversions. |
| [Instruction batches](../../tests/tail_cost.lean) | Signed ticks consume the applicable budget. Exhaustion refuses the next tick. The fast path carries deferred charges and flushes them before dispatch. | Requires valid counters at entry. The ordinary fast result is abstract. |
| [Call and effect paths](../../tests/tail_nested.lean) | Calls and eight effect opcodes cannot take an ordinary fast result. Normal and detailed returns write the returned handle to the caller's destination. The projection retains permissions, output, mock cursors and file overlay changes. | Native I/O and the contents of abstract stores remain outside the proof. [Ordinary routes](../../tests/tail_ordinary.py) check successful state provenance independently of the value returned. |
| [Regions](../../tests/tail_region.lean) | Each continuing block pays for its terminator. Each suspension pays for its call. `allTransfers` preserves both bounds and strictly decreases the remaining tick count at every continuing turn. | [Block inspection](../../tests/tail_region.py) follows the returned store through all 69 blocks and 36 successful counter paths. Conditions and successor values can be arbitrary. The analysis of those paths and the projection into Lean are trusted. |
| [Returns](../../tests/tail_return.lean) | Empty entry stacks, consistent configurations, bounded stack growth, exact signed debt saturation, LIFO resumes and final charges compose. No supplied path or per-turn decrease is needed. | The [tail-site calculation](../../tests/tail_site.lean) distinguishes modular cost from exact cost under its explicit size bound. [Operand order](../../tests/tail_operands.lean) requires a representable operand count. |

### From inspected region instructions to a result

The [loop extraction](../../tests/tail_loop.py) covers the entry, all nine
blocks and the back edge of `vm_eval_region_loop`. All seven successful
exits of `vm_eval_one_block` must supply the current program counter as
the predecessor. For valid initial counters the [simulation](../../tests/tail_loop.lean)
proves that running these projected transitions gives exactly the functional
region reply. The reply can be a return, error or suspension. Each back
edge resets the resume offset and supplies a strictly smaller nonnegative
tick count. Instruction and terminator semantics inside a block still use
the projection described above.

The [saved index proof](../../tests/tail_suffix.lean) follows the selected
call through the prefix, suspension and retained frames. Starting with an
empty stack, every retrieved frame has a nonnegative instruction index.
Adding one to resume cannot wrap, and the restored batch starts with a
valid signed loop measure. This does not assert that an arbitrary list
length is representable.

### Why ordinary calls need no extra depth assumption

The [capacity proof](../../tests/tail_depth.lean) takes the difference
between the configured limit and the signed depth as a mathematical integer.
A call admitted by the VM loses exactly one unit. The [instruction](../../tests/tail_depth_batch.lean)
and [region](../../tests/tail_depth_region.lean) proofs carry agreement at
smaller capacity through every call in a batch. A [saved return](../../tests/tail_depth_turn.lean)
recovers its caller’s capacity. The [chain proof](../../tests/tail_depth_chain.lean)
covers discarded frames, retained frames, charges and diagnostic retry.

The [recursion proof](../../tests/tail_depth_fixed.lean) derives a solution
of the projected runner equations. Every solution gives the same invocation
reply, including the store and error. Replacing the terminal callback by
any other callback cannot change the result once the available capacity is
covered. For an export, starting with the positive part of the configured
depth limit suffices. The signed-word bound in the proof is mathematical
and changes no runtime limit. The proof uses the interpreter’s admission
guard. A separate simulation must still connect the executing binary to
these equations.

Successful nested results carry their counters through replay and resume.
A failed speculative attempt can restart at the original store. Administrative
steps such as recording a trace need not increment either counter. The proof
uses a separate index for the unwind and signed distances for batch and
operand loops. It makes no claim that every individual VM operation spends
a tick or that failure states have the same accounting as successful ones.

### A nested result consumed by an effect

`make proof-pilots` runs the [call and emit proof](../../tests/result_vm.lean)
on top of the checked interpreter projection. It supplies the fields of an
ordinary call writing register zero followed by an emit reading that
register and writing register one. Registers start empty and both clocks
start in bounds. For a successful batch, the child invocation has the
same answer for every solution of the closed runner equations. The
[inspected register operations](../../tests/result_vm.py) make that returned
handle the actual operand of the emit.

The final output is the child's output followed by the displayed value and
a newline. The two local charges leave the child's mock and overlay changes
intact. Combined ordinary and contract ticks increase by the child's own
increase plus exactly two. The steps are checked on both billing paths.
No successful reply exists with emission disabled or with less than two
combined ticks left. This is a necessary condition. Two ticks need not
suffice for the child.

Four changed register reads and writes must fail the projected equations.
The theorem assumes the supplied instruction fields, the existing primitive
semantics including display, and a faithful projection. It does not show
that every loaded artifact reaches this batch, or describe partial output
on failure.

The [strict forwarding guest](../../tests/result_forward.bfc) now supplies a
concrete instance. The [layout proof](../../tests/result_forward.lean) reads
the CALL and EMIT fields at offsets 246 and 284 in its pinned 547 bytes.
It checks the argument, initial register state and RET operand. Three byte
changes invalidate the required pattern. On a successful projected batch,
the operand returned by the caller selects the same handle that was emitted.

[Seven direct observations](../../tests/result_forward.py) exercise the
guest through the rebuilt interpreter. At depth two with four steps,
`27` and both signed extremes are emitted and returned, using four ordinary
and four contract ticks. Denied output and a two-step budget fail at EMIT.
Three steps fail at RET and depth one fails at CALL. The pure `echo`
helper has a native proof. Strict admission of the effectful `send` function
provides no separate native verdict for that function. These observations
leave general byte decoding, callee resolution, display and failed effects
outside the theorem.

The [body proof](../../tests/next_vm.lean) starts at successful entry
to that projected one-block body. It derives the linked child invocation,
rules out suspension at the non-tail CALL and carries the child's handle
through EMIT and RET. The caller adds exactly three ticks to the child's
combined bill. With only the two instruction ticks available the return
cannot succeed. The [test](../../tests/next_vm.py) rechecks the forwarding
projection and these twelve claims together. It assumes the decoded
node, valid incoming counters, available child resolution, faithful
display and the specified body and return ports. It does not discharge
the later postcondition or prove the native implementation. These claims
apply to the pinned reference interpreter alone.

### Compare real observations

The [strict program](../../tests/tail_loaded.bfc) forwards a signed payload
through an ordinary call and a recursive countdown. On input `[3,27]` the
export returns `27`, emits four lines in order (`3`, `2`, `1`, `27`) and
reports 32 steps and 24 contract ticks. A budget of 31 or a depth limit of
4 fails. The [separate recurrence](../../tests/tail_loaded.lean) predicts
`8n + 8` and `5n + 9` for completed countdowns. The
[replay](../../tests/tail_loaded.py) checks both signed extremes, denied
permission, failed contracts, changed values, effects, trace and error replay.
For the five direct refusals the replay also checks the node identity,
coordinate, stack, arguments, locals and typed operands in the diagnostic.
Changing the caller to return zero loses strict admission and the resulting
ordinary artifact fails the VM postcondition.

The [instruction extraction](../../tests/relay_execution.py) uses the strict
553-byte artifact with digest
`4de8a9621698bdf480091a202c8a47f6842485c0ce94092e5b135220a290baa3`.
It translates seven regions across the two functions. The [induction](../../tests/relay_execution.lean)
derives the recursive result, signed subtraction, postconditions, output order
and tick counts for every nonnegative signed countdown and signed payload.
With contracts enabled, output authorized and enough space to emit it,
the projected path requires a depth limit of at least `n + 2` and a clamped
step limit of at least `8n + 8`. That step limit implies the contract budget
covers `5n + 9`. The budget test concerns completed results. It does not
specify the history of partial effects on a refused run.

The strict artifact proof and interpreter projection use separate operational
models. Concrete runs compare their predictions to the guest. Full refinement
still requires a simulation connecting those models to the executing binary for
unrestricted guest code. Open work includes value and error semantics, failed
effect histories, resource limits outside these clocks and the correctness
of the projection itself. No production trust setting changes.
