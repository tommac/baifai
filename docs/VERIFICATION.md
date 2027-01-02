# Guarantees that survive an edit

An operator sets the contract before an agent starts. The agent should learn which requirements still hold on the selected runtime, where the evidence ends and what it can fix. Another machine should be able to replay the decision from the bytes that will run.

This is the implementation plan for the [charter](CHARTER.md#guarantees-survive-edits). It follows the phases in [PLAN.md](../PLAN.md). A checked box records a local implementation and its acceptance test. Release and independent replication are separate decisions.

## Self-proof checks

A compiler can reproduce a defect byte for byte. Track reproducibility, safety, the required result and execution separately. Work on the checker, compiler and execution proofs takes precedence over benchmarks and new features. A confirmed false proof stops all other development until the defect has a failing control and a repair.

### Checks to run

| Command | Required evidence |
|---|---|
| `make self-proof` | Recompile the exact compiler with itself, compare the output with the recorded guest, run its tests and obtain fresh verdicts for every function. Attempt a strict build of the whole compiler. Check the [named baseline](../tests/guarantees/self-proof.json), four exact constants and five lookup paths. |
| `make self-proof-lean` | Repeat the same checks and require the Lean 4.37.1 kernel tests of the extracted lookup rule. Reject the broken rule in both systems. Also run the loader comparison below. |
| `make loader-reuse` | Rebuild both VM images and check the projected loader, reuse proof, negative controls and runtime cases. |
| `make guarantees-replay BAIFAI_PROVER=../BAIFAIProver` | Rebuild the locked companion and independently validate this self-compilation and five division examples. Require exact source, guest, output, witness, label and entry identities. |

The first check runs in `make rebuild` wherever it builds the guest command, and in `silent-check`. A passing check preserves the recorded evidence. Read `compiler.strict` and `compiler.strict_blockers` to see the outstanding work. The [test](../tests/self_proof.py) reports stale or missing results, a proof transferred to another function and changes in the named obligations. When a proof closes, record the stronger requirement with its failing control. Never reset the baseline to accommodate a regression. The baseline lives in the repository and depends on review of changes to the gate. Operator-controlled edits still require the external pin.

### Evidence on 1 January 2027

The [v3 guest](../lineage/v3/compiler.bf) has 181 functions and four passing tests. Ordinary `verify --max-cases 256` proves five safety claims and tests the other 176 within bounds. No function in that compiler image declares a result. The separate, whole-compiler `build-total` run refuses to certify it. Its 78 diagnostics cover 73 loops, three possible division overflows, one decreasing measure and one mutually recursive group. Functions with no diagnostic in a refused module earn no proof credit.

1. **Four exact initial values.** The [constant tests](../tests/self_proof_constants.py) supply the complete expected opcode table, arity map, initial type pool and VM arena independently of the candidate. They add result contracts to temporary copies of the four zero-argument definitions and compare each compiled body with the original. The guest proves the single possible input of each and refutes four changed results. These proofs apply to the test modules. The original compiler carries no such certificates.
2. **Five lookups.** A [search-free BAIFAI rule](../verification/lookup.bfc) checks the opcode, missing-value default and successful return operand. Its own exact verdict is strictly proven for six unrestricted signed integers. The [kernel test](../tests/self_proof_lean.py) extracts its six blocks, proves the verdict and proves that acceptance gives the required result for every possible optional read. It checks the actual projections of `bin.byte_u`, `sha256.word_u` and the three `ir.map_*_i64_get` helpers. Byte and list lookups default to 0, map lookups to −1. All five must return the payload on success. The five positive cases alone would miss a checker that accepted a wrong default. Both BAIFAI and Lean reject that changed rule. The inspector, the three-block shape and type checks, and the projection to common read and branch meanings are trusted. This is one proof rule under test. The production verifier still decides general builds.
3. **One translation.** The [replay](../tests/guarantee_compiler.py) checks 193 projected regions and the whole region table for this guest under common operation meanings. Its independent execution record has 145,757,644 rows and returns the same 175,630 bytes. This leaves arbitrary other compilations, concrete loader and VM behavior, native code and resource exhaustion open.

### Module loading and normalization

Run `make loader-reuse` in a checkout containing commit `40df4c391ed27baa7a20e80c75a889668169eeb2`. The [test](../tests/loader_reuse.py) rebuilds the v2.3.2 and candidate VM images with the same guest compiler. It checks both source and image digests, the two build stages and the [Lean statements](../tests/loader_reuse.lean). It compares all 752 inspected declarations after resolving type references. Missing history, a different compiler, a changed image or an unexpected theorem dependency fails the check. A new image needs a fresh comparison.

**What can be reused.** A run first checks the decoded module. The public entry points still refuse static diagnostics and resolve requested tests against that first result. Bootstrap and replay keep their original single pass. The regular, selected and legacy server runners can omit a second check only when both calls would start with equal initialized pools. This is structural equality of all entries, the byte-key index and nine primitive IDs. The first call returns the seed that it actually used. No caller supplies evidence of prior checking.

Only the type table changes during normalization. The traversal can also read the node map and primary names, which stay fixed. The test follows module values through 23 functions to check this restriction. Equal seeds therefore produce the same table and node diagnostics. Checking briefs on the resulting module also produces the same diagnostics. On inequality the original second check runs and its output supplies the execution pool. This matters for programs that intern more types during checking. The index builder also reuses the exact key it just probed on a miss.

**Proof boundary.** Lean checks the version 2 header, little-endian joins, size and flag bounds, payload acceptance conditions, backward reference and type-walk bounds, group reuse, index construction, normalization, and the composition with an unchanged execution continuation. Group reuse preserves the first failing key and still compares each stored ID. A stopped deterministic call cannot become a successful use of its result. The type-walk bound applies to decoded tables of at most one million entries with backward references. It gives no guarantee for an arbitrary helper invocation.

The guest inspector and the test's translation from instructions to these models remain trusted. The tests check the projected reader order, guards, returned fields, diagnostic paths, effects and limits passed to execution. They assume the usual semantics of primitive operations, deterministic shared callees, and consistent map keys and lookups. Payload table readers, canonicalization, digest computation, certificate validity, native execution, physical resource exhaustion and the VM as a whole have no new correctness theorem here. The proof gives no permission to reuse a result across loads or to skip integrity, size, hole or totality checks.

The gate rejects two broken Lean variants and 40 instruction changes. Thirteen executable tests cover ordinary and type-growing programs, malformed files, incorrect node IDs, denied I/O, partial modules, depth and step exhaustion. A failed server load must leave the previous workspace intact. The existing compiler, guarantee and tail-call checks remain separate.

#### Whole-VM strict check

On 1 January 2027, each build ran `check` on its own `vm_host.bf` with `--strict-total --full --json --no-cache`. **Both failed.** Each reported 144 unproven obligations and 76 counterexamples (53 decreasing measures, 15 overflows and 8 division-by-zero reports). The multiset of aliases, locations where present, codes, messages, severities, obligation kinds, underlying errors and witness entry functions matched. Of 220 records, 215 matched exactly after reordering. Three `walk_ended` witnesses varied, including one caller count. The remaining changes were caller counts on `json_obj_pairs_loop` and `resolve_targets_filter_loop`.

The checker can invoke helpers on arbitrary values, including negative fuel and cyclic tables. The narrower loader result does not discharge those obligations. In particular, the built-in prover still reports the loop in `build_type_index_loop` as unproven. The separate Lean statement proves equivalence of the two indexing algorithms under the stated assumptions. Keep both results visible.

#### Local measurements on 1 January 2027

These are development measurements on physical macOS arm64. The published release and the candidate identify themselves as 2.3.2, so use the exact hashes in the [raw samples](../verification/loader-reuse-2027-01-01.json). Each pair ran the same BAIFAI file in fresh processes with alternating order. Discard the first warm-up pair. Standard output matched byte for byte and exit status agreed in every pair.

| BAIFAI workload | Pairs | Release ms | Candidate ms | Release peak MiB | Candidate peak MiB |
|---|---:|---:|---:|---:|---:|
| Arithmetic | 21 | 3.448 | 3.362 | 5.219 | 5.109 |
| Astra | 21 | 11.340 | 10.589 | 30.875 | 29.281 |
| Sol | 21 | 11.347 | 10.508 | 30.891 | 29.281 |
| Ray tracer | 5 | 223.509 | 215.987 | 334.344 | 334.516 |
| Release VM image | 5 | 204.906 | 207.300 | 282.562 | 283.609 |

The columns give median wall time and median peak process RSS. Astra and Sol each improved in 19 of 21 time pairs. The last two inputs required the fallback. Five pairs give little evidence for a speed difference there. These results include startup, loading and output. They do not measure isolated interpreter dispatch.

The Astra boundary samples ran eleven pairs after warm-up. A trailing byte with updated length and digest caused a refusal after table parsing at 10.078 MiB. A mismatched partial flag caused a refusal after node verification at 25.375 MiB. A one-step limit stopped execution at 28.312 MiB. These are high-water marks from separate processes. They locate most of the remaining increase between those first two refusals without attributing it to a specific allocation.

### Next proof obligations

First close the gap between the actual lookup bytecode and its projection, keeping reversed arms, wrong operands and extra preconditions as refusals. Extend the small checker with loop invariants and decreasing measures, starting with `ir.remap_ops`. Require an independently checked result for every permitted input, including the empty sequence. A wrong output element and a nondecreasing back edge must fail independently. Then cover the three quotient checks, recursive measures and calls. Track the interpreter and each backend separately. End-to-end credit requires the full path from the operator's requirement to the bytes on the named runtime.

### Release checks

Quarantine and release preparation require the independent lookup and loader checks. Before packaging, the release job also requires the locked compiler replay and fault controls. Both archives must contain the replayed compiler. The command for each platform and the Mac backend must match the digests recorded before verification. The draft job checks these again before running the Linux download. A changed file blocks the draft. Matching hashes establish which files were packaged, without proving native semantics.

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
