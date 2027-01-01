# Tail transfers in WebAssembly

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Check Wasm transfers between functions | Copy and mutual transfers that previously overflowed ran a million steps in Node. | Check dispatch targets and stack bounds. Reject a changed column, invalid layout or skipped trap. | Execution tested. Layout and refinement proofs remain open. Unsigned. |

The WebAssembly backend recognized self calls through at most 32 simple
forwarding blocks. A return through a copy in the call block and a pair of
mutually recursive functions exhausted the Node stack at a million steps.
The same input module (`bcc39dad8dab`, SHA-256 prefix) produced 2,463
bytes before the change and 2,491 after it. The new output
(`a810f73856b8`) returned 17 for the copy and 3,500,003 for the pair.
The non-tail addition still exhausted the stack at that depth.

The backend follows copies and unconditional jumps, bounded by the number
of blocks. Cross-function transfers branch inside one shared dispatch
loop. Normal calls still use independent frames. The Wasm profile remains
MVP plus bulk memory. The loop saves stack space, with no claim about
allocation in the Wasm arena.

Run `node native/wasm/test_tail.mjs` after a guest build. Node 24.12.0
on Apple silicon and guest command `cc2373d26f00` passed the deep cases,
multi-argument forwarding, nested calls, a post-call division trap and
returning the wrong column as a non-tail control. Contract refusal was
checked first. The execution tests explicitly omit the fixtures' recursive
measures. No Wasm refinement or termination proof is claimed.

The release-mode independent decoder and contract-refusal tests in
`tests/proof_soundness.rs` passed. The debug Rust contract harness overflowed
its own thread stack with both the original and changed backend. An initial
trap probe used `assert` in a function and was refused with
`E_ASSERT_CONTEXT`. The regression uses checked division.

## Language proposal

Expose the tail position of a call as a checked property of the typed
instruction graph. An agent could request a bounded-stack implementation
and receive the first blocking instruction when a target cannot provide
one. Require agreement across targets on a two-member cycle with different
arities and 40 forwarding joins. Reject a changed return column, an
intervening trap or a pending contract check. This requirement and its
cross-target check remain unsigned and unimplemented. No population change.

Visible `o200k_base` counts cover added backend lines (2,631), the test
harness (1,265), and four probe snapshots (229, 263, 178 and 174, including
the rejected assertion). They exclude prompts, tool output and intermediate
edits. Provider totals are unavailable.

## Strict follow-up

With guest command `3e291affff19`, the original backend had 43 refuted
entries and three unproven ones. The first dispatch change had 46 refuted
and two unproven. The four additional refuted names were `plan_node`,
`dispatch`, `entry_stub` and `is_fwd`. The obsolete `any_tail` disappeared.
Several synthetic internal inputs gave negative indices, missing layouts
or values close to signed overflow. The signed calculations now reject
unencodable layouts before evaluating them. The shared jump table and
argument padding use folds over their actual counts.

Run the guest `assemble` on `native/wasm/wasm_aot.bfc`, then `run` on its
output to replay `reject_tail_layout`. Its six controls include the bad
selector, count overflow, invalid arity, invalid scratch base, jump target
and invalid dispatch range. Run `check FILE.bf --strict-total --json --full`
to inspect the open obligations. The updated backend (`9b75f3382995`
source, `fefcda7f870d` guest output) passed both backend tests and the Node
suite. For `bcc39dad8dab` it emitted the same `a810f73856b8` bytes.

Strict verification still refuses the backend. The final attempt has
41 refuted entries, all names already refuted on the baseline, and 16
unproven entries. The latter include new postconditions involving map,
tuple, byte and list equality. No proof follows from a missing diagnostic.
The remaining refutations include `blocks_code` evaluating its old measure
with an initial index of MIN, `match_arms` with scratch or depth MAX, and
`insts_code` with a register index of MAX. At the compiler entry, block
walks start at zero. The checked 64 MiB input and dense register numbering
exclude these particular values. The entire path from decoding to Wasm
execution remains unproven. No assertion is made that every other
counterexample is unreachable.

Unsigned proposal. Teach the prover to relate each checked layout index to
its decoded region and each map update to later reads of its key. Require
a proof of the relocated target and its argument count on every edge.
Changing a target, dropping one argument or overflowing the pc must fail.
Visible added source across the three follow-up snapshots measured 1,948,
872 and 1,326 `o200k_base` tokens. The counts include repeated changes and
exclude edits between snapshots. Provider totals remain unavailable.

Demand: tail-transfer-evidence
