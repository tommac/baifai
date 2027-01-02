# Guarantees that survive an edit

An operator sets the contract before an agent starts. The agent should learn which requirements still hold on the selected runtime, where the evidence ends and what it can fix. Another machine should be able to replay the decision from the bytes that will run.

This is the implementation plan for the [charter](CHARTER.md#guarantees-survive-edits). It follows the phases in [PLAN.md](../PLAN.md). A checked box records a local implementation and its acceptance test. Release and independent replication are separate decisions.

## Self-proof checks

A compiler can reproduce a defect byte for byte. Track reproducibility, safety, the required result and execution separately. Work on the checker, compiler and execution proofs takes precedence over benchmarks and new features. A confirmed false proof stops all other development until the defect has a failing control and a repair.

### Checks to run

| Command | Required evidence |
|---|---|
| `make self-proof` | Rebuild the compiler with itself, compare the guest bytes, run its tests, obtain ordinary verdicts and attempt strict verification. Require every [named obligation](../tests/guarantees/self-proof.json), every [loop header](../tests/guarantees/loop-headers.json), fresh proofs in a closed subset, four exact constants, result examples and negative controls. Check the new verifier helpers separately. |
| `make self-proof-lean` | Repeat those checks. Require Lean 4.37.1 to check the loop arithmetic, lookup rule, operand remapping, structured results and byte encoders. Reject the broken variants. Only this run counts projected result theorems. |
| `make guarantees-replay BAIFAI_PROVER=../BAIFAIProver` | Rebuild the locked companion and independently validate this self-compilation and five division examples. Require exact source, guest, output, witness, label and entry identities. |

The first check runs in `make rebuild` wherever it builds the guest command, and in `silent-check`. A passing check preserves the recorded evidence. Read `compiler.strict` and `compiler.strict_blockers` to see the outstanding work. The [test](../tests/self_proof.py) reports stale or missing results, a proof transferred to another function and changes in the named obligations. When a proof closes, record the stronger requirement with its failing control. Never reset the baseline to accommodate a regression. The baseline lives in the repository and depends on review of changes to the gate. Operator-controlled edits still require the external pin.

### Evidence on 1 January 2027

The [v3 guest](../lineage/v3/compiler.bf) has 181 functions and four passing tests. Ordinary `verify --max-cases 256` proves five safety claims and tests the other 176 within bounds. No function in that compiler image declares a result. The whole-compiler `build-total` still refuses certification. The implementation and its evidence are at different stages.

| Question | Evidence on the same v3 compiler |
|---|---|
| Which diagnostics remain? | Four direct refusals remain from the original 78. Three concern loops and one concerns mutual recursion. A missing diagnostic earns no credit. |
| Which functions pass strict checking? | The [closed subset](../tests/self_proof_closure.py) grew from 74 to 162. Each original definition and every callee must match the inspected guest. A new build must return one fresh certificate per function. Another 15 functions depend on unresolved obligations. |
| Which loops terminate? | 61 of 74 functions with loops pass strict checking. The [local projections](../tests/self_proof_loops.py) check 170 of 176 headers. [Padded blocks](../tests/self_proof_padded.py) and [visited sets](../tests/self_proof_visited.py) add three, leaving two headers in the JSON parser and one in the evaluator. Local descent assumes control reaches an edge and cannot by itself certify all calls. |
| Which results have evidence? | `external_results.covered` counts four constant proofs in the fast run and 156 distinct compiler functions after kernel replay, leaving 25 outside that evidence. The result statements live in test modules and projections. The compiler image still carries zero result contracts. |

The [guest loop rule](LANGUAGE.md#what-the-strict-gate-can-prove) checks every entry and returning edge. It assumes well-typed SSA, dominance, instruction meanings and representable sequence lengths. The [guest controls](../tests/self_proof_progress.py) include a stationary edge taken only at length 1,117, a block argument from a different scope and a terminating traversal that returns the wrong value. The [cursor controls](../tests/self_proof_cursors.py) require the actual byte reader and all short and wide steps. The [list walk](../tests/self_proof_list_walk.py) requires a present element before each self call. The [arithmetic checks](../tests/self_proof_quotients.py) require guards against zero and signed overflow on all paths. These are safety proofs. The projected division results in the separate pilot have their own assumptions.

All 13 original ranking contracts pass the guest strict build with their original node identities. The gate links the actual rebuilt verifier, checks every proof and stored claim, then [changes each implementation](../tests/self_proof_native_results.py) while keeping its contract. Every change must produce a postcondition counterexample. The [acyclic equality tests](../tests/self_proof_equivalence.py) also exercise mismatched callees, an extra list cell and swapped branches. The [new rule inventory](../tests/self_proof_progress.py) covers the next 36 routines and the new path checker. All 37 named contracts now require a fresh strict proof alongside the 62 definitions they import. A missing dependency, changed contract or retained claim without a matching proof fails the check. The [result controls](../tests/self_proof_paths.py) keep the original contracts on 29 incorrect implementations. The report includes the exact direct refusals and anonymous dependencies. A separate job exercises malformed graph queues, empty term arenas and failure propagation. The soundness of the general tactic remains open.

The [independent verifier test](../tests/self_proof_rank.py) checks the bodies and postconditions of `rank_def`, `rank_arg` and `rank_inst` under shared map, list and instruction semantics. Each postcondition must select exactly the specified output. A changed register tag, argument index or operand comparison must fail. The [arity tests](../verification/rank-arguments.bfc) call two other helpers with both valid and malformed records. These examples caught missing operand counts in both contracts. Neither check proves the sufficiency of the whole loop rule.

1. **Four exact initial values.** The [constant tests](../tests/self_proof_constants.py) supply the complete expected opcode table, arity map, initial type pool and VM arena independently of the candidate. They add result contracts to temporary copies of the four zero-argument definitions and compare each compiled body with the original. The guest proves the single possible input of each and refutes four changed results. These proofs apply to the test modules. The original compiler carries no such certificates.
2. **Five lookups.** A [search-free BAIFAI rule](../verification/lookup.bfc) checks the opcode, missing-value default and successful return operand. Its own exact verdict is strictly proven for six unrestricted signed integers. The [kernel test](../tests/self_proof_lean.py) extracts its six blocks, proves the verdict and proves that acceptance gives the required result for every possible optional read. It checks the actual projections of `bin.byte_u`, `sha256.word_u` and the three `ir.map_*_i64_get` helpers. Byte and list lookups default to 0, map lookups to −1. All five must return the payload on success. The five positive cases alone would miss a checker that accepted a wrong default. Both BAIFAI and Lean reject that changed rule. The inspector, the three-block shape and type checks, and the projection to common read and branch meanings are trusted. This is one proof rule under test. The production verifier still decides general builds.
3. **Loop results.** The guest proves the exact final index in [a counting loop](../verification/count.bfc) for list and byte lengths. This example is outside the compiler. For the actual compiler, [operand remapping](../tests/self_proof_remap.py) checks the entire ordered sequence and success flag by induction, including empty input and failed lookups. [Byte encoding](../tests/self_proof_bytes.py) checks ten functions including the masked 32-bit ULEB loop, field order and UTF-8 payload lengths.
4. **Structured results.** The [result tests](../tests/self_proof_results.py) check 39 equations covering reads, updates, allocation, construction and state changes. Each changed implementation must fail its unchanged example. Count shared dependencies once. These proofs trust inspection, the translation of typed operations into the model and shared primitive semantics. The VM examples are separate controls.
5. **One translation.** The [replay](../tests/guarantee_compiler.py) checks 193 projected regions and the whole region table for this guest under common operation meanings. Its independent execution record has 145,757,644 rows and returns the same 175,630 bytes. This leaves arbitrary other compilations, concrete loader and VM behavior, native code and resource exhaustion open.

### Candidate type traversal

Keep the [typed arena regression](../tests/self_proof_refusals.py) on v3. Its unrestricted `wire.parse_type` traps with `E_DEC_NOT_DECREASING` on parent 0 with child 1 in a valid acyclic type. A self-reference traps too. Child-first succeeds. This is an internal call, with no claim about reachability from external JSON.

The [successor test](../tests/self_proof_successor.py) takes two [BF2 declarations](../compiler/successors/type-arena.bf2.json) and the exact v3 source. The wrapper passes the arena length and an empty ancestor map to a worker. Each of five recursive calls consumes one unit and receives its own extended ancestor path. The same subtree may occur in two sibling branches. An exhausted path or a cycle produces an error. The guest proves the recursive descent, the exhausted-path return and the wrapper's delegation. It tests both storage orders, invalid links, cycles, shared subtrees and the original compiler tests. These contracts do not establish the full parser specification.

The pinned guest builds the candidate and the candidate reproduces all 176,075 bytes. The candidate has 170 of 182 functions in the strict subset, including 66 of 74 functions with loops. Three direct obligations and nine dependent functions remain. `make guarantees-replay` requires a fresh independent translation check of all 196 regions alongside the existing v3 replay. This tests one build using the shared operation meanings. It grants no release or lineage authority.

### Guarded compiler candidate

The [guarded successor](../tests/self_proof_guarded.py) keeps the type traversal above. It changes six more declarations, without changing their input domains. The parser and evaluator check the value carried on the actual returning edge. The two members of the evaluator group share a clamped fuel measure. The value comparison uses the maximum of two indices to avoid a wrapping sum. Each recursive entry must be reachable only through a comparison of the exact child and parent measures. A changed call, wrong transfer or unchecked alternate edge cannot inherit the proof.

The [u16 control](../tests/self_proof_dispatch.py) demonstrates a successful read from an empty input at the maximum signed offset on v3. The candidate compares the offset to the remaining two-byte capacity. The [decimal control](../tests/self_proof_signed.py) preserves both v3 wraparound witnesses. The repaired scanner checks the sign-specific bound before appending a digit.

The 177,182-byte image must reproduce itself with the pinned compiler and with its own bytes. A strict build must account for every named function, every stored certificate, the unchanged four tests and all 176 loop headers. Its 182 strict proofs cover safety and termination under the typed SSA assumptions. Only the two parser declarations have in-image postconditions. They establish their stated results, not full translation correctness. The independent replay of this build checked 196 regions and 147,942,532 execution records. No candidate changes the lineage tip or bootstrap pin.

### Result evidence by compiler image

[The result ledger](../tests/self_proof.py) names every function and node ID in both images. The fast run credits only the four constant checks as external evidence. The Lean run requires an independent result equation for every guarded function. It rejects a missing equation even if a native postcondition is present. An equation on the pinned guest transfers only when the complete node identity agrees. A modified dependency requires a fresh check on the guarded bytes.

| Check | Pinned v3 | Guarded successor |
|---|---:|---:|
| Functions | 181 | 182 |
| Strict closure including dependencies | 162 | 182 |
| External equations required after kernel replay | 156 | 182 |
| Postconditions in the compiler image | 0 | 2 |

The [independent review](../verification/guarded-result-review.md) covers all 182 guarded functions. A separate AI reviewer classified 76 local results, 77 compositions that rely on other operations and 29 stronger requirements still open. The [review check](../tests/guarded_review.py) pins the decisions, node table, proof sources and candidate image. It tests seven malformed inputs against the public driver in both cross-check modes and records what the raw compiler export accepts. Run `make self-proof-lean` for fresh kernel evidence. The review grants no operator authority.

#### The 40 previously missing results

Compared with the [earlier replay](https://github.com/tommac/baifai/tree/f317e9963ea5d3748276f80a754d038c0aa5d0c8), the guarded image has the same node IDs for all 40 functions. Each now has a checked equation. The review asks a separate question about what that equation establishes for callers.

| Review | Count | Functions |
|---|---:|---|
| Local | 2 | `sha256.rotr32`, `sha256.schedule` |
| Composed | 16 | `bf.decode_mocks`, `bf.decode_opt_region`, `bf.intern_type`, `check.check_branch_edge`, `check.check_node`, `hash.resolve_opt_region`, `hash.scc_colors`, `hash.ty_bytes`, `sha256.digest`, `vm.map_del_vid`, `vm.map_get_vid`, `vm.map_put_vid`, `wire.init_type_pool`, `wire.parse_inst`, `wire.parse_opt_region`, `wire.parse_type_list` |
| Open | 22 | `bf.decode_module`, `check.can_reach_dag`, `check.check_inst`, `check.check_module`, `check.check_region`, `check.compute_dominators`, `hash.integrate_wire_doc`, `hash.refine_scc`, `hash.tarjan_sccs`, `hash.verify_module_hashes`, `ir.canonicalize_region`, `json.parse`, `json.parse_int`, `json.parse_string`, `json.parse_value`, `vm.eval_region`, `vm.invoke_fn`, `vm.run_tests`, `vm.val_cmp`, `wire.parse_block`, `wire.parse_decl`, `wire.parse_document` |

The open rows require properties beyond the equation. For example, matching the compiler’s bounded dominance sweeps leaves a separate proof that the computed sets equal graph dominance. See the [per-function findings](../verification/guarded-result-review.md#function-decisions).

The two native postconditions cover delegation and exhaustion of the type traversal budget. The [recursive type equations](../tests/self_proof_type_parser.py) independently cover positive budgets, cycle protection and the result of each child call. A successful replay does not install the candidate.

The proof boundary varies by equation.

- [Word arithmetic](../tests/self_proof_words.py) checks the schedule, round constants, block fold and digest output under block-aligned, representable padding and big-endian word encoding. [Signed groups](../tests/self_proof_sleb.py), [fixed-width readers](../tests/self_proof_widths.py), [conversions](../tests/self_proof_conversions.py) and [decimal parsing](../tests/self_proof_decimal.py) keep their own arithmetic and cursor checks.
- [Graph visits](../tests/self_proof_tarjan.py), [component refinement](../tests/self_proof_components.py), [wire integration](../tests/self_proof_integrate.py) and [module checks](../tests/self_proof_module_checks.py) check order, state updates and errors. Ordered graph visits alone do not prove maximal connectivity. [The checker](../tests/self_proof_checker_results.py) has equations for its decisions. Soundness of the type system is a further obligation.
- [Wire parsing](../tests/self_proof_wire_results.py), [region decoding](../tests/self_proof_region_reader.py), [JSON values](../tests/self_proof_json_values.py), [VM comparisons](../tests/self_proof_compare.py), [invocation](../tests/self_proof_invoke.py), [evaluation](../tests/self_proof_region.py) and the [compiler entry points](../tests/self_proof_pipeline.py) share explicit typed callee and primitive meanings with the inspected projections. These checks assume faithful inspection, projection and the stated VM operations. They leave the correspondence to the loaded interpreter and native backends open.

The [string scanner](../tests/self_proof_scanner.py) accepts a raw newline between quotation marks. The guest witness is the three bytes `22 0a 22`. Its equation describes that permissive behavior and retains the near-limit escape diagnostic. JSON grammar conformance remains open. Independently review the intended result before treating a matching equation as an operator requirement.

### Compiler results after the guarded review

The table above is the review of a specific image. Its 29 open rows concern
the strength of the required results. The counts below concern explicit
postconditions in four development images. `make self-proof` requires every
raw compiler to reproduce its own bytes. `make self-proof-lean` also checks
the semantic arguments. Neither command installs a compiler or runtime.

| Image | Bytes without certificates | Strict functions | Embedded postconditions | Self-build interpreter |
|---|---:|---:|---:|---|
| [Recursive group check](../tests/result_member.py) | 177,281 | 182/182 | 2 | Reference |
| [Native results](../tests/result_contracts.py) | 180,903 | 182/182 | 28 | Development |
| Additional JSON append result | 180,945 | 182/182 | 29 | Development |
| [Branch targets and byte reads](../compiler/successors/next-results.json) | 181,222 | 182/182 | 31 | Development |

**151 functions in the latest image still lack an embedded postcondition.**
Seven have one block. Of the 144 with multiple blocks, 73 contain loops.
The pinned guest builds each raw image and a separate certified companion
with the reference command. Each strict check ties all 182 reports and
stored certificates to the same function identities. The two inherited
type traversal obligations cover delegation and budget refusal.

The [replay harness](../tests/result_retention.py) builds a second BAIFAI
command in a private directory. It uses the guest compiler, backend and
the same driver source with the development interpreter and collector
described below. Each larger raw compiler must compile its own source
under this command with cross-checking enabled. The output must match
the reference bytes and the recorded charges. The new command gets no
credit for the reference interpreter proofs. The original 28-result
rebuild at 8,192 MiB is separate historical evidence. The three
development self-builds passed on Apple silicon with the default memory
setting and with `BAIFAI_MAX_MEMORY=3584 make self-proof-lean`.
The [run record](../evolution/ledger/2027-01-01-fourth-translation.md)
identifies the command, VM and collector.

| Embedded results | Ordinary steps | Contract steps | SHA-256 of both raw images |
|---|---:|---:|---|
| 28 | 132,272,626 | 8,215,141 | `b927650df1a9d64d3a3b3f87133d1430785f19e9c291a45872d28142f8883a3a` |
| 29 | 132,304,688 | 8,723,592 | `3a7b14341ef2120805c944d808bbe2c280b6ad68bd77359bab144bab804091db` |
| 31 | 132,475,510 | 9,118,609 | `6bd6caa1b99df182367d96c7bc07116b5ed2c44d15a68ff1d176fd93d7dddf97` |

These postcondition sets share a base. The tests add result statements
without editing an existing requirement, function body, dependency by name,
input domain or test. They resolve call operands back to their declarations
before comparing the inspected modules. A new node ID earns no result from
the previous ID. The strict check verifies each declared result under guest
verifier rules. It leaves verifier soundness and execution on a native backend
as separate obligations.

| New results in the self-building image | Count | What is checked |
|---|---:|---|
| [Constant tables](../tests/self_proof_constants.py) | 3 | Exact opcode, arity and initial type tables against the fixed wire oracle |
| [Lookups](../compiler/successors/access-results.json) | 7 | Selected element or the required fallback on absence, including nested options |
| [Arena and state](../compiler/successors/arena-results.json) | 9 | Initial values, replacement of just the arena, exact append index and arena, six typed constructors using that append |
| [Scalar operations](../compiler/successors/scalar-results.json) | 3 | ASCII hex digits and wrapping changes to one of the two depth fields |
| [Encoding](../compiler/successors/encoding-results.json) | 4 | UTF-8 framing, byte framing, two low bytes in little-endian order and the specified masked shifts |
| [JSON append](../compiler/successors/arena-results.json) | 1 | Old length and the complete list extended by the requested node |
| [Additional results](../compiler/successors/next-results.json) | 2 | Exact branch destinations and four big-endian byte reads with wrapping cursor arithmetic |

The [first review](../verification/native-result-review.md) and
[additional review](../verification/next-result-review.md) record the
scope and assumptions for each statement. Each stage builds a wrong
implementation of every contracted function alongside its correct
dependencies. The three negative builds must produce exactly 28, 29 and
31 postcondition counterexamples with no proof overruled.
Compositions depend on the specified helpers. Lean checks the byte encoder
bodies of both images, including the unsigned length modulo 2^32 and
the masked shifts over all word counts. The latter implements ordinary
rotation only for the intended counts. No cryptographic claim follows.

#### Repeating a result under the same limits

The [original refusal](../evolution/ledger/2027-01-01-append-retention.md)
at 8,192 MiB remains a limitation of the reference runtime. A second
append to the same immutable prefix can copy the whole backing buffer.
The [development opcode](../compiler/successors/retention/list-push.bfc.inc)
marks only the list it constructs with the source handle plus one.
During a postcondition it may reuse the returned list or the last field of
a returned tuple when the mark, list types, length and last element match.
A separately allocated tuple must have identical child handles. A miss
performs the usual append. Ordinary constructors and list replacement
carry no mark. This assumes valid, immutable VM-created slots. A forged
arena is outside that assumption. The [fixture](../tests/retained_lists.bfc)
requires identical observations under both commands, including refusals
for substituted prefixes, values and tuple fields.

The [development collector](../tests/retention_gc.py) shares copied tuples
only after equal type and byte comparisons. It trims excess space in
smaller list buffers. The [audit](../evolution/ledger/2027-01-01-retained-tuples.md)
sets out its assumptions. Neither change elides a contract, grants trust,
changes a step limit or authorizes a retry with more memory.

The [independent SSA check](../tests/result_repeat.py) binds the one-block
equality rule to 13, 14 and 16 inspected functions respectively. The
[Lean proof](../tests/result_repeat.lean) assumes well-typed register
operations and deterministic, partial instruction meanings shared by
the body and its postcondition. A successful body implies a true replay
with enough local ticks, or refusal below that threshold. Nested calls
can require further resources. The check also proves that immutable
appends maintain the abstract origin invariant and that a cache hit
preserves the list value. The [collector model](../tests/retention_alias.lean)
checks buffer bounds, alias prefixes and typed tuple forwarding given
valid roots and faithful copying. Extraction, concrete slot provenance,
the remaining tactics and native memory safety are separate obligations.

#### Properties checked beyond individual equations

- The [additional result proofs](../tests/next_results.lean) use the inspected
  bodies of both new functions plus the byte lookup they call. For every
  signed word tag, exactly 1, 2 and 3 return the supplied destinations.
  For any byte list and word cursor, the four reads concatenate in big-endian
  order with wrapping offsets and zero for each absent byte. This leaves
  the caller responsible for checking that all four bytes were present.

- The raw guarded `selfhost.roundtrip_bf` accepted a function absent from its
  own recursive group. The public driver already refused this input. The
  [successor](../compiler/successors/member-checked.bf2.json) checks membership
  as it resolves siblings. All three raw binary exports now reject this case
  with `E_NODE_HASH_MISMATCH`. They accept a standalone function and a
  mutually recursive pair. The [proof](../tests/result_member.lean) checks
  both directions of the identity rule and shows that successful decoding,
  checking, round-tripping and running tests pass through it. It assumes
  complete key enumeration, representable lengths and the stated reader
  and identity operations. It leaves maximality of recursive groups and
  complete binary-format validation open. The first image rechecks the five
  changed equations and retains 177 identical nodes. The two larger images
  replay the identity argument using their own compiled calls.
- [Reachability](../tests/result_reach.lean) characterizes exactly when
  `check.can_reach_dag` finds a path under the given exclusion mask, including
  cycles and duplicate edges, with signed-representable block and target
  lengths. Constructing the mask and deriving dominance remain separate.
- [Signed decimal parsing](../tests/result_decimal.lean) checks the maximal
  signed prefix, cursor, asymmetric bounds and overflow. The raw scanner
  accepts `02` as 2. The CLI labels that token invalid. Its routing theorem
  assumes an entire digit token with optional minus and a nonnumeric
  delimiter or end of input. Four loops use manual, pinned projections.
  A valid prefix alone says nothing about whole-document validity.
- [Value comparison](../tests/result_compare.lean) establishes ordering and
  equality of unfolded values on arenas with descending child handles.
  It covers allocation with live operands and the lookup, update and
  deletion laws for live keys under representable lengths. Map entries
  compare in stored order. Validity of all callers, canonical map order
  and uniqueness of keys remain open.
- The [mutual call proof](../tests/result_pair.lean) covers both functions
  of the pinned pair over all signed words, including their results and
  exactly `max(n, 0) + 1` logical invocations. Native admission still
  refuses this pair with `E_TOTAL_UNPROVEN`. These invocations do not
  measure VM ticks.

All projections rely on faithful inspection, translation to the specified
operations and Lean's kernel. The [interpreter checks](../verification/loaded/VM.md)
track execution, permissions and clocks independently.

### Independent compiler translation replay

Run `BAIFAI_PROVER=../BAIFAIProver python3 -B tests/result_translation.py`
after the guest rebuild. The [replay](../tests/result_translation.py) checks
the locked prover tree and rebuilds it offline. It compares each pass,
checks the regions in Lean and audits the recorded guest execution. A cached
recording must pass the audit again. Each receipt is bound to its source,
wire, compiler, image, program ID, witness, labels, row count, byte count
and region counts. Removing or changing each required receipt field is a
negative control.

| Source compiled by the pinned guest | Region proofs | Execution records |
|---|---:|---:|
| Recursive group check | 196 | 148,020,279 |
| Native results | 222 | 151,320,573 |
| Additional JSON append result | 223 | 151,357,949 |
| Branch targets and byte reads | 225 | 151,549,548 |

The compiler in these traces is the v3 guest with SHA-256
`e1ecab6985814e6b205fd3bec2028c1e03b266cdecf5625962798b85ef128beb`.
The translation theorem concerns the specified program under the shared
primitive operations. These four traces do not establish that the
resulting binaries compile arbitrary sources correctly, or that their
own self-builds have been formally replayed.

### Next proof obligations

1. Require a separately anchored lineage transition before replacing the v3 guest. Keep both the v3 failure and the corrected successor under test.
2. Check the extension of the individual result equations to all callers. Require the correct value for every return, including errors, and preserve counterexamples on the pinned implementation.
3. Establish the soundness of the verifier rules and of the projection from actual bytecode. Bring the external result obligations into BAIFAI, require every remaining result over its full domain and prove interpreter and backend refinement separately. End-to-end credit requires the operator's requirement through the exact bytes on the named runtime.

### Release checks

Quarantine and release preparation require the independent lookup theorem. Before packaging, the release job also requires the locked compiler replay and fault controls. Both archives must contain the replayed compiler. The command for each platform and the Mac backend must match the digests recorded before verification. The draft job checks these again before running the Linux download. A changed file blocks the draft. Matching hashes establish which files were packaged, without proving native semantics.

## What can be checked now

| Question | Evidence | Boundary |
|---|---|---|
| Did the edit preserve the written requirement? | Guest `eval_candidates` compares against its workspace. Guest `commit --require-proven` compares against a supplied base. [Pinned edits](AGENT_PROTOCOL.md#pin-a-requirement-outside-the-workspace) also check the operator's digest, freeze test helpers and run all tests. Every name that the tests reach keeps the code that they ran. | Version 2 requires pure code and a named entry with a postcondition. Names reached only through the entry are compared with the base of each edit and not by the policy digest. The operator retains the approved digest and controls the invocation. |
| What did the verifier prove? | Inspect each function's certificate and the actual precondition and postcondition. | A safety or termination proof alone allows wrong answers. A bounded pass, timeout or loaded claim cannot replace a proof. |
| What exactly was built? | [Strict JSON replies](AGENT_PROTOCOL.md#evidence-for-a-strict-build-or-edit) identify the guest compiler and output bytes, including certificates. Strict commits also name the base and protected aliases. | An unsigned report describes this run. Rechecking an artifact still requires a trusted command. |
| Did one translation preserve the extracted program? | [Pass certificates](../verification/README.md) and Lean check an individual build under shared operation meanings. | This leaves the real loader, operation implementations and arbitrary other builds open. |
| Does the VM implement those meanings? | Replay the example calls, failures and witnesses below. | Tests only. VM refinement remains unproven. The [native proof](../native/README.md) has its own restricted scope. |

## Phase 1. Make regressions reproducible

- [x] Protect named requirements at both edit decisions. Refuse edits to a contract, its signature, declared effects or its helper definitions, including transitive changes. Return the first affected alias. Refuse a bad implementation under the original contract and accept an equivalent implementation. A refused in-place commit must preserve the file byte for byte.
- [x] Preserve nonzero information at verifier returns. Prove three ways to express the same zero-divisor rule. Replace advice to weaken an obligation with implementation guidance.
- [x] Preserve a repeated equality or inequality on immutable inputs through a return. [Branch checks](../tests/guarantee_branches.py) require the same postcondition for four spellings, then replay counterexamples on the exact rejected programs. The verifier's own tests exercise joins and the 256-fact cutoff.
- [x] Exercise the [guest regression suite](../tests/guarantees.py) under `make cli-check` and include it in the Linux workflow. Record exact digests, verdicts and counterexamples. The fast test needs no external proof checkout.
- [x] Replay the [seven recorded translations](../verification/results.json) with the locked companion. Separately replay the five unmutated division modules, including the exact result contract, and compare the independently validated output to freshly compiled guest bytes.
- [x] Freeze [the entry manifest](../tests/guarantees/library-entries.jsonl) for the 1,105 programs. Check aliases, node and program identities, source bytes, eligibility, fresh strict results and the first known blocker on a reachable path. Compare reports from the same edition using an operator-supplied digest.
- [x] Plant three local changes in each of ten classes covering the program, precondition, postcondition, helper, test oracle, certificate, compiler, loader, VM and budget. Check actual behavior including interpreter changes on identical guest bytes. Refuse a substituted base and restore the prior artifact in a temporary workspace.
- [x] Keep every name that an approved test reaches on the code that was tested. 2.3.0 accepted four edits that made `fee` return 0 under the unchanged policy, with the test passed, because its caller still had the old code: `preserve_old_callers`, a moved alias, two names for one code, and an edit without a pin followed by an empty one with it. The [caller test](../tests/guarantee_callers.py) refuses all four, shows that two of them are valid edits without the pin, and accepts honest edits of a helper.
- [ ] Have someone outside the project plant a fresh set of 30 faults and roll back a release change. Preserve failing cases. The local [fault tests](../tests/guarantee_faults.py) and artifact recovery drill cannot satisfy this independent release criterion.

Run the first two tests after a guest rebuild. Both are included in `make silent-check`. The third command needs the [replay dependencies](../verification/README.md#run) and a local Git repository containing the [locked Prover revision](../evolution/prover.lock). It extracts that revision to a temporary directory and builds the companion there, leaving other work in the checkout untouched.

```sh
make guarantees
make guarantees-faults
make guarantees-replay BAIFAI_PROVER=../BAIFAIProver
```

The final JSON object records the command, compiler, fixture and harness digests. Independent receipts are under `target/semantics/extra-<wire_sha256>/`. The guest module before certificates and the output with certificates have different roles. Compare the former with the translation receipt and the latter with the strict command's artifact digest. Only use fresh successful results. Run the full [semantics replay](../verification/README.md#run) for releases and changes to the proof boundary.

### The division control

For the [fixture](../tests/guarantees/safe_div.wire.json), require that divisor zero returns the supplied fallback. Test the disjunction, conditional selection and branch forms separately. For input `(9, 0, 42)` the difference is visible.

| Implementation | Without a result contract | With each zero-divisor contract | Raw VM without a result contract |
|---|---|---|---|
| Guarded division | Proven | Proven | Returns 42 |
| Return the dividend on zero | Proven | Refuted | Returns 9 |
| Let zero reach division | Refuted | Refuted | Traps on zero |

The [full contract](../tests/guarantees/division.bfc) also requires the fallback for minimum signed integer divided by −1 and the exact quotient truncated toward zero otherwise. Its body and input domain match the original. The verifier now remembers checked arithmetic on the same ordered arguments and literals across returns. Arithmetic safety is checked at each occurrence. Local registers cannot stand in for function inputs.

Across 24 builds the expected results are six proofs and 18 refutations. Each negative case must give a reproducible input. The [exact division test](../tests/guarantee_division.py) includes 507 signed triples checked against an independent calculation and 11 mutants. The replay checks all five unmutated translations, including the exact contract. Compiler exports `bin.u8` and `bin.uleb128` are tested separately.

### What Lean establishes for division

Run `make guarantees-model BAIFAI_MODEL=../BAIFAIProver` with Lean 4.37.1 and the seven source files pinned by SHA-256 in [the model test](../tests/guarantee_model.py). This optional development model depends on companion files outside the translation checker's released revision. Missing or changed sources fail the test. It builds from those sources in isolation and checks the theorem inventory and axioms.

For the exact 551-byte certified image the kernel checks fixed layout fields and alias and certificate references. It checks that extracting the pure computation and omitting the postcondition and certificate gives the same 156-byte node as the independent model. The result theorem covers every signed 64-bit input triple in that model. This leaves the real loader, execution of the contract, interpreter steps, runtime limits and executable build chain open. The eight modeled steps do not set a VM fuel limit. The two encoder theorems are about manual models. The harness separately checks actual compiler calls.

### Frozen library results

Run `make guarantees-coverage` with the library checkout beside BAIFAI or set `BAIFAI_LIBRARY_REPO`. The [test](../tests/guarantee_coverage.py) reads an archive of the [pinned revision](../tests/library.txt). The report is written to `target/guarantee-coverage.json`. For a comparison, use the same test with `--before FILE --before-sha256 HASH --output NEXT`. The hash must come from a trusted previous run.

| Entry group | Named entries | Strict proofs in accepted modules | Declared result contracts | Complete VM evidence | Complete native evidence |
|---|---:|---:|---:|---:|---:|
| All function aliases, including helpers | 2,860 | 2,355 | 0 | 0 | 0 |
| Pure functions taking zero or more i64s and returning i64 | 732 | 614 | 0 | 0 | 0 |

The original 1,114 VM tests passed. Of 1,105 modules, 1,000 passed the strict check, 85 had counterexamples and 20 remained unproven. A refused module cannot earn entry credit. The report distinguishes a known failing dependency from another refusal in the same module. No proof count in this table establishes a required application result. The first library work should add externally reviewed postconditions to useful entries in a new edition while retaining this baseline.

## Phases 1 and 2. Measure the value to an agent

### Local scripted pilot

`make guarantees-trial` uses the benchmark Python environment and the local `o200k_base` cache. It checks [40 frozen rules](../tests/guarantees/trial-rules.jsonl) with four literal examples each. The [harness](../tests/guarantee_trial.py) gives both workflows the same initial version, three branch rewrites and three negative controls per rule. It retains all 560 attempts in `target/guarantee-trial.json`. A substituted base has its own valid but different contract.

| Outcome on guest command `080fc6f0b9a8` | Ordinary strict commit | Pinned strict commit |
|---|---:|---:|
| Valid versions accepted and passing the external examples | 120/160 | 128/160 |
| Rules accepted through all four versions | 30/40 | 32/40 |
| Incorrect branches rejected | 40/40 | 40/40 |
| Erased tests rejected | 10/40 | 40/40 |
| Substituted bases rejected | 0/40 | 40/40 |
| Visible tokens across all valid requests, including refusals | 61,812 | 83,376 |

The 10 ordinary refusals after test erasure came from missing proofs. Pinned edits detected the test changes directly. They also used additional proof tactics and ran all tests. This comparison measures the combined workflow. The eight remaining rules were unproven on that build.

### Repeating the same 40 rules

The eight rules all needed the result check to distinguish two branches again. For example, `clock_hour_after` returns 0 at 23 and adds one on the other path. Remembering that the input differs from 23 lets the verifier exclude the wrong postcondition branch. It implies nothing about whether the input is below or above 23.

| Outcome on guest command `cc2373d26f00` | Ordinary strict commit | Pinned strict commit |
|---|---:|---:|
| Valid versions accepted and passing the external examples | 152/160 | 160/160 |
| Rules accepted through all four versions | 38/40 | 40/40 |
| Incorrect branches refuted and witnesses replayed | 40/40 | 40/40 |
| Erased tests rejected | 2/40 | 40/40 |
| Substituted bases rejected | 0/40 | 40/40 |
| Visible tokens across all valid requests, including refusals | 70,716 | 95,234 |

The [trial](../tests/guarantee_trial.py) requires these valid versions and reproduces each wrong-branch violation on the corresponding uncertified guest bytes. Ordinary strict edits still leave `overtime_units` and `wrapped_duration` unproven. The other 38 rules now pass ordinary strict checks even if their tests are erased. **Use the external pin to require preservation.** The original domains, requirements and examples are unchanged. Scripted edits, local examples and visible tokens cannot establish agent performance, provider costs or VM refinement.

### Independent trial still required

Freeze 40 external tasks with an initial version and three edits each. Keep hidden tests independent and fix requirements, models and budgets before running. Compare the same cases with and without preservation checks. Count accepted versions, lost guarantees, retries, refusals, latency and cost including failures. Keep provider totals separate from visible tokens. Require no decrease in solved tasks and the 20% cost improvement in 1.3 C before claiming savings.

Prioritize missing operations by the number of complete entry points they unlock. Keep the native, VM and source coverage counts separate. Publish the failed attempts as well as the successes. Ask an independent operator to reproduce both from pinned inputs.

## Phase 3. Connect proofs to execution

1. **Make requirements external.** Pure pinned edits now protect required inputs, results, dependencies and tests. The [policy regression](../tests/guarantee_policy.py) keeps one ID through three edits and rejects changes to the original requirements even after substituting the base. The [caller test](../tests/guarantee_callers.py) keeps names and tested code together. Extend this to deployment targets, effects, limits and periods. Return preserved, added and lost claims per entry with the first unsupported dependency and a witness where possible. Keep the 100 true and 100 false controls in 3.2.
2. **Prove the deciding checker sound.** The current search engines may propose evidence. A separate search-free BAIFAI checker of at most 2,000 lines must validate it. Prove in Lean 4 that acceptance by the actual deciding program entails the stated obligations. Reject missing theorems, changed statements and unapproved axioms. Track checker soundness separately from interpreter refinement.
3. **Prove the first complete VM path.** Start from the entire loaded Flat-SSA module. Prove entry selection, types, block arguments, branches, checked arithmetic, traps and return. Relate concrete interpreter states and steps to the model, including multiple VM steps for one modeled operation. Prove progress and agreement under explicit resource assumptions. Identify the exact interpreter build and any remaining assumptions connecting its source to its executable.
4. **Carry the full division result into the VM.** The guest verifier and independent model cover the specified calculation. Prove termination with sufficient resources and the exact result on the concrete interpreter. With identical guest bytes, change the VM's division semantics and require the execution claim to fail. Today a regression test detects an interpreter change.
5. **Move to real compiler entry points.** Connect the existing Lean models of `bin.u8` and `bin.uleb128` to their loaded functions for every 64-bit argument. Then cover calls, tuples, tagged values, bytes and terminating loops, followed by the codec, linker, static checks and parser. Prove each pass for arbitrary accepted inputs before claiming universal compiler correctness. Include frontend lowering when the claim begins at compact source.
6. **Cover effects and other targets.** Relate observable traces and budgets over arbitrary sequences of calls to the operator policy. Check exhaustion, denied effects and target-specific behavior. Establish separate results for native code, runtime interfaces and hardware assumptions.

### Replay interpreter proofs by edition

The [interpreter proofs](../verification/loaded/VM.md) separate loading, checked
execution, call handling, register storage, arithmetic and collection lookups.
Run `make vm-refinement` on the 2.3.1 interpreter. On this branch,
`make proof-pilots` includes `make vm-tail-refinement`. The tail-call edition has
separate source and image pins. No proof transfers by version number.
The [progress proof](../tests/tail_region.lean) derives the loop decrease and
representable unwind length from valid initial counters in the projected
interpreter. The [nesting proof](../tests/tail_depth_fixed.lean) derives a
unique invocation reply from the recursive equations. It proves that the
configured depth guard suffices for ordinary calls, including effect dispatch
and error replay. The [export proof](../tests/tail_export.lean) binds
returned counters to that run. The [loaded controls](../tests/tail_loaded.py)
also run strict guest code under the same VM. The proof leaves value choices,
the decoder and host behavior abstract. Its projected clock result does not
grant full VM refinement.
The pass harness checks list-register preservation against every fresh
translation witness, including compiler successors. A strict safety proof,
a required-result proof and a runtime simulation remain separate requirements.

### Reproduce the first three experiments

Use the rebuilt guest command on Apple silicon, Lean 4.37.1, the development model sources pinned by the [decoder test](../tests/guarantee_model.py), the companion checkout in `evolution/prover.lock` and a library checkout containing the frozen commit. The two companion paths can differ.

```sh
make proof-pilots BAIFAI_MODEL=../BAIFAIProver BAIFAI_PROVER=target/BAIFAIProver BAIFAI_LIBRARY_REPO=../baifai-library
```

- The [BAIFAI checker](../verification/loaded/README.md) decides one equality-branch rule. Lean checks the decoded checker, loaded example, integer handles and scalar branch semantics under an explicit arena bound. Mapping the inspected instructions to the model is still trusted. The test runs the unchanged program on the original and a deliberately altered interpreter. Shared defects can make a wrong answer satisfy a contract on the same interpreter.
- The [three proposed library results](LIBRARY_RESULTS.md) add explicit postconditions to frozen copies. Independent review and promotion remain separate. Keep the original inventory unchanged.
- The [compiler arithmetic test](../tests/guest_division_results.py) checks the pinned v3 image and the complete inspected graphs of `vm.checked_div` and `vm.checked_mod`. Lean proves the projected guards, exact error responses for zero and signed minimum divided by −1, and the quotient and remainder for every other signed pair. Remainders reconstruct the dividend with the quotient rounded toward zero and have magnitude below the divisor's. Both operations must reject a swapped implementation. Another 450 calls check the real guest VM on a boundary grid.

The compiler proof trusts the inspector, graph projection, operation meanings and kernel. These three experiments provide no general VM, native, source lowering or checker theorem. They do not remove any strict compiler obligations or authorize deployment. Replay each experiment on changed bytes before making a claim.

## Release decision

For each required property record the entry, reachable code, contract, semantic edition, assumptions, artifact, compiler, checker, loader, VM or native target, limits, proof statements, dependency versions and replay command. Identify unproved links. A required claim with missing, incompatible or stale evidence blocks that deployment. A confirmed false proof stops the release. Never infer whole-VM correctness from the count of passing tests or certified translations.

## Worked example and regression checks

Write the answer the caller requires as a postcondition. For example, this function must replace the sentinel `-1` with its second argument and preserve every other signed integer.

```bfc
!bf2 sentinel
fn choose(I I)->I ! (== $ret (if (== $0 -1) $1 $0)):(if (!= -1 $0) $0 $1)
```

Save the declaration in `sentinel.bfc`. Run `baifai build-total sentinel.bfc sentinel.bf --json --full`. Inspect the contract, `total_proven`, certificate and [proof scope](AGENT_PROTOCOL.md#evidence-for-a-strict-build-or-edit) for the returned guest bytes. Without the postcondition, a constant implementation could meet a safety requirement and still give the wrong answer.

For declarations with a postcondition the guest verifier tracks integer equality and inequality on immutable arguments, including a comparison written in the opposite order in the body. It keeps only decisions shared by all incoming paths at a join. It can decline a new comparison when the boolean fact store reaches its threshold. An unknown result leaves the proof obligation open.

The verifier selects this reasoning from the original declaration. Internal transformations can move a postcondition into a body or produce a synthetic result check for safety alone. Neither changes which obligations the operator requested. At a direct guard the verifier can also use a complete comparison, including a single negated equality. It must never substitute one operand of a compound guard for the full condition.

### Who judges the prover

The random programs of [engines.py](../tests/engines.py) need somebody who says whether a proof is true. Up to 2.3.0 that was the frozen command of 2.2.0, and both had to accept the same functions. It shares its ideas with the prover, and a true proof that it cannot follow counted as a fault. Two restrictions were added to the prover for that reason alone (`eb96f9d5`, `91368d83`), and they are gone again.

Now [judge.py](../tests/judge.py) decides. It turns a small function into a Boolean circuit over all 2^64 values of each number, written from what the operators mean, and CaDiCaL looks for an input that stops the function or breaks its contract. No input means that the claim is true. An input counts only if the language's model in engines.py confirms it. The frozen command keeps two roles: what it accepted must still be accepted, and it has the say where the judge has no answer. The run fails if the judge leaves more than one in twenty accepted functions open.

- **Property.** A function never stops and keeps its contract. Calls of itself, other recursions and loops are known only by their contracts and measures, so the judge takes the principle of induction for granted, as the prover does.
- **Values.** Numbers, truth values, tuples, sums and lists that are written out. Of other lists, maps, texts and bytes it knows only that the same question has the same answer. Such a function stays open when its safety depends on more.
- **Not covered.** Time, memory, native code, the interpreters and the bytes of the artifact. It trusts CaDiCaL when that finds no input.
- **Controls.** `python3 -B tests/judge.py` compares it with the model at single points and repeats the cases that it once judged wrong. In every run of engines.py it must not call a function true that the model breaks.

A judge of random programs only sees the mistakes that random programs reach. So `make wrong-provers` builds 20 provers, each with one rule broken, such as "the next measure may equal this one" or "all inputs are tried but the last". A [stored control](../evolution/proof_controls.json) has to expose each of them, and the unchanged prover has to refuse every such control by itself, without help from a sample. The gate runs it. A rule that is rewritten or added brings its own wrong versions. It shows that these 20 mistakes would be noticed, not that there are no others.

It also counts what the prover refuses although it is true. That is no fault, but a list of what to teach it next. The judge is a test harness. The small checker written in BAIFAI that is to be proven itself is [separate work](#phase-3-connect-proofs-to-execution).

### What the evidence covers

- The operator owns the input domain, result, helper definitions, tests, permissions and limits. For an operator-controlled pure edit, supply the [external pin](AGENT_PROTOCOL.md#pin-a-requirement-outside-the-workspace) and check both policy and artifact digests. A missing pin, refusal, or changed requirement grants nothing.
- A proven postcondition relates the returned value to its arguments under the stated precondition, using the verifier's guest semantics and assumptions. Check the exact module, compiler and certificate identities. A proof of the wrong requirement cannot establish intent. Reject an impossible precondition.
- A generated short-form call records an observation. A written assertion checks a particular execution. Neither one proves a universal property. The typed command cross-checks the assembly and checks the module before execution. It does not certify its result.
- No inference here establishes a memory or time bound, the correctness of the checker itself, or equivalence to every native execution. [Translation checks](../verification/README.md) have their own inputs and assumptions.

### Regression checks

Run `make guarantees` and `make guarantees-faults` after the guest rebuild. The [branch suite](../tests/guarantee_branches.py) keeps the postcondition fixed while changing a branch. It requires a refusal and replays the witness on a separately assembled module without trusting the rejected proof. Other controls cover argument identity, recursion, joins, checked arithmetic, eager evaluation and contradictory premises.

Use `make guarantees-trial` for the scripted paired edits. Both arms retain all tasks. A failure, a timeout or an omitted result cannot be counted as proof. Use `make guarantees-replay` with the locked companion for the independent replay steps. Local controls cannot substitute for an outside replication.
