# OS primitive benchmark

[Protocol](PROTOCOL.md) and [oracle](oracle.py) were committed at `614ef24` before collection. [Recorded results](results.json) use the same six functions as the Pi workload. Each model used an independent fresh context for each language, one response and no tools. Each bundle passed all 896 checks without repair. The task measures small primitives. It does not establish performance on full subsystems.

| Model | Language | Visible tokens | Median process ms | Median peak RSS MiB |
|---|---|---:|---:|---:|
| gpt-6.2-astra | baifai | 843 | 4.60 | 5.16 |
| gpt-6.2-astra | c | 686 | 2.37 | 1.36 |
| gpt-6.2-astra | rust | 689 | 2.84 | 1.59 |
| gpt-6.2-astra | python | 588 | 19.60 | 14.08 |
| gpt-6.2-astra | go | 657 | 9.98 | 4.11 |
| gpt-6.2-sol | baifai | 838 | 4.71 | 5.17 |
| gpt-6.2-sol | c | 703 | 2.63 | 1.36 |
| gpt-6.2-sol | rust | 836 | 2.95 | 1.61 |
| gpt-6.2-sol | python | 594 | 20.06 | 14.16 |
| gpt-6.2-sol | go | 676 | 11.49 | 4.09 |

The visible count is prompt plus response using o200k_base. It excludes infrastructure, reasoning and any other provider overhead. Full usage is unavailable. Timings include process startup. BAIFAI loads embedded assertions in the VM, while the other harnesses read vectors from stdin. These measurements include those differences and host scheduling noise. The timings were recorded again on 2026-12-23, after `fs.write` changed the compiler. They are the middle of three full runs by total time, with other work running on the machine. The answers and token counts are unchanged. Code size, RAM on the board and time per operation require separate measurements.

Run `make os-bench-check` for the deterministic checks. Use the [tokenizer setup](../README.md) and `make os-bench` for full replay, per-model `evolve compare` reports, and the separate [signature experiment](shorten.py) under `target/bench/os/`. Replacing only the six signatures with `fn name 4:` cut 421 to 397 and 416 to 392 answer tokens on both tokenizers. The guest produced identical binaries. Those edits are retrospective and provide no evidence yet about learning the new form.

### Fresh signature trial

The [follow-up](signature-trial.md) was frozen in `084dd81`. Both fresh submissions passed all 896 checks with no repairs. The prompt shrank by four tokens. With the replies included, Astra used 801 tokens (42 fewer) and Sol used 830 (8 fewer) on both tokenizers. See the [full measurements](signature-results.json). The two models also changed their implementations. The additional variation cannot be attributed to the signature alone. The best Python result in this workload remains 588 visible tokens.

### Separating syntax from implementation

Did Sol save only eight tokens because the new spelling was less useful to it? The [study](../../evolution/studies/short-signatures.json) predicted a saving for both models. To isolate the cost of spelling, [the replay](shorten.py) shortens each original submission and expands each follow-up. Each of the four pairs produced identical guest bytes within the pair. All eight builds passed 896 checks each.

| Visible tokens saved | Prompt | Six signatures | Other code changes | Total |
|---|---:|---:|---:|---:|
| Astra | 4 | 24 | 14 | 42 |
| Sol | 4 | 24 | −20 | 8 |

The [function breakdown](signature-breakdown.json) agrees on both tokenizers. It compares complete function lines after giving both answers short signatures. In Sol's follow-up, `cas` repeats the comparison for each key and costs 20 more tokens. `pages` saved nine and `recover` cost nine more. In Astra's follow-up, `pages`, `recover` and `cas` saved 3, 9 and 6 respectively, while `packet` cost four more.

For the next model review, keep spelling and implementation separate. Test whether teaching indexed `cas` pays for itself on unseen layouts. These saved answers cannot tell us why the implementations changed. `make os-bench` checks the breakdown against the archived results. Rewrites add zero model trials and carry no provider usage estimate.

### Packed compare-and-swap replay

The [packed experiment](packed.py) replaces just the two-key store in each recorded short-signature answer. It includes both the new `packed Pair` declaration and the `cas` function from [the executable example](../../examples/packed.bfc). All four programs passed all 896 checks each. Visible source fell from 383 to 343 tokens for Astra and from 412 to 349 for Sol on both tokenizers. The [report](packed-results.json) records a retrospective edit. It measures source length only. Re-run with fresh agents to measure what it costs to teach and use the operation.

After `make rebuild`, use `python3 -B bench/os/packed.py --check-only` for correctness alone. With the [tokenizer setup](../README.md), run `target/bench-env/bin/python -B bench/os/packed.py` and compare `target/bench/os/packed.json` with `bench/os/packed-results.json`.
