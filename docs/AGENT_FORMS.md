# Shorter programs and smaller edits

[forms.py](../evolution/forms.py) lets an agent send a single instruction change, choose a shorter spelling of a program or reuse patterns extracted from tested programs. It runs locally over the existing instruction set. The host handles syntax and proofs. Every accepted program goes through `self-build --cross-check` with the rebuilt BAIFAI guest.

Use the [benchmark environment](../bench/README.md) and run `make rebuild` first. The commands below assume that environment is active. They print JSON and refuse to overwrite existing files.

## Repair one extra closing parenthesis

When a compact function ends with an extra `)`, the build still fails with `E_COMPACT_SYNTAX`. The diagnostic names the function and locates the body opener and unexpected closer. The frontend suggests deleting a closer that stands behind another one, perhaps after blanks, or behind a body of one word, and only if a new lowering with the same genes yields a complete, statically valid module. It never edits the input.

The repair requires a concrete function whose name still identifies that definition. It skips generic templates, aliases that rebind the name and edits that would attach a postfix `?` to the body.

Try the archived scope policy failure with a fresh output path.

```sh
python3 evolution/forms.py repair bench/repair/scope.bfc.invalid -o target/scope-fixed.bfc --brief
```

The tool obtains a fresh diagnostic, checks the source digest and byte, and deletes exactly one ASCII `)`. It cross-checks guest compilation, requires a test that depends on the repaired function, checks strict totality and runs all tests. It writes a new file only on success. Omit `--brief` for digests of the input, output, compiler and program. Test dependency is a static check. Passing tests cannot establish the author's intent.

### Recorded repair costs

`make targets` replays [three rejected submissions](../bench/repair/cases.json). Each corrected file matches its archived SHA-256. The two scope files are successive revisions of one program. The earlier web server is a test fixture only.

| Visible tokens with o200k_base | Full resubmission | Local repair |
|---|---:|---:|
| Web dispatch | 2,156 | 1,222 |
| Scope policy | 1,719 | 1,006 |
| Scope explanations | 2,042 | 1,168 |
| Total | 5,917 | 3,396 |

Both columns charge the failed file. Full resubmission adds the original compiler diagnostic and the entire corrected file. Local repair adds the expanded diagnostic, the following command and its brief JSON reply. The replay normalizes paths and interpreter names and counts each message separately.

```sh
python3 evolution/forms.py repair bad.bfc -o fixed.bfc --brief
```

The expanded diagnostics alone cost 383 tokens across the three failures, up from 108. A targeted manual edit may cost less. See `target/bench/repair/results.json` for each component under both tokenizers. This retrospective comparison excludes prompts, context replay, tool framing, reasoning and provider totals. It gives no model-specific or universal recommendation.

## Select by measured cost

```sh
python3 evolution/forms.py select examples/core.wire.json -o target/chosen
python3 evolution/forms.py --tokenizer cl100k_base select evolution/features.bfc -o target/alternate
```

The default meter is `o200k_base`. Candidates include the input, minified editable SSA JSON, compact disassembly, shortened integer signatures and optional dictionary encodings. Pass `--also PATH` repeatedly to compete with other spellings. Only candidates producing the same guest bytes qualify. The report retains rejected candidates and their counts. Ties prefer the first candidate. The guarantee covers the enumerated candidates. The selection step checks equivalence to the input, so start from a program whose behavior you trust.

Use `format` in the report to distinguish `json` and `bfc` sources from the experimental dictionary formats described below. Counts cover the exact emitted text. Include prompt, dictionary delivery, tool responses, attempts and repairs separately when measuring a real task.

## Edit one graph location

```sh
python3 evolution/forms.py graph evolution/features.bfc swapbyte
```

The query returns dependencies, callers, affected tests, the node ID and editable SSA blocks. To change one instruction, supply the function alias and `[node_id,block,instruction,column,replacement]` to `edit`. Coordinates start at zero. Column 1 is the opcode, columns 2 onward are its arguments. The destination in column 0 is protected.

For example, changing the mask of the first instruction from `255` to `127` in this fixture preserves the tested low bits.

```sh
cat > target/mask.bfc <<'EOF'
!bf2 graph
fn inner 1:(band $0 255)
fn outer 1:(@inner $0)
test check:(assert (== (@outer 42) 42))
EOF
node=$(python3 evolution/forms.py graph target/mask.bfc inner | python3 -c 'import json,sys; print(json.load(sys.stdin)["node_id"])')
python3 evolution/forms.py edit target/mask.bfc inner "[\"$node\",0,0,3,127]" -o target/edited.json
```

A stale node ID, an uncovered function, a test edit, a failed proof or a failed test blocks output. The tool checks that the editable source round-trips before changing it. It relinks symbolic callers, guest-builds the complete module, requires proven reports using `tactic.tuple_scalarize` and runs the entire test suite. The output is a new SSA source file. The proof and tests apply to the updated module. They do not prove that every changed behavior is desirable.

## Learn reusable operations

```sh
python3 evolution/forms.py mine first.bfc second.bfc -o target/operations.json
python3 evolution/forms.py select next.bfc --library target/operations.json -o target/next
```

Use at least two distinct, complete, tested compact programs. The miner requires proven functions and passing tests. It identifies pure expression trees recurring in multiple programs, canonicalizes positional arguments by first use, and greedily keeps up to 32 templates that lower corpus cost after charging the serialized dictionary once. The miner checks every expansion against the original guest bytes. These templates are local candidates with no authority to change the signed population.

The array `["(band $0 (w- $0 1))"]` gives `(~0 $2)` the expansion `(band $2 (w- $2 1))`. Arguments must be positional inputs or integer or boolean literals. Templates exclude bindings, calls and recursive expansion. The guest checks the resulting program.

By default `select` charges the complete inline dictionary. If it chooses `bfx`, run `python3 evolution/forms.py expand target/next -o target/next.bfc` to decode and guest-build it. For a previously shared dictionary, pass both `--library target/operations.json` and `--shared DIGEST` to `select` and to `expand` for a `bfx-body` result. Use the trusted `library_sha256` returned by `mine`. A digest mismatch fails. This mode counts the new body alone. Charge every actual transmission of the dictionary and digest in a live trial.

## Replay the experiment

```sh
python3 -B evolution/test_forms.py
```

The test writes the local report at `target/bench/forms.json` after replaying the two [OS submissions and two follow-ups](../bench/os/README.md) with 896 assertions each. All six functions in each module must be proven. The original submissions supply the training data. The follow-ups use different answers to the same tasks. The experiment counts answer text retrospectively using `o200k_base` and checks byte-identical guest outputs after expansion.

| Pair of answers | Original | Shared dictionary charged once | Dictionary embedded in each answer |
|---|---:|---:|---:|
| Training | 837 | 801 | — |
| Follow-up | 795 | 759 | 915 |

The seven operations cost 156 tokens to describe. Shortening signatures as well reduced the training pair to 753 tokens including one dictionary. In the follow-up, a fresh dictionary per answer increased cost. A real trial must track whether the context already contains the dictionary. These figures exclude prompts and provider overhead and do not establish an improvement on fresh tasks.
