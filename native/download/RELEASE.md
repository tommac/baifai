The ready-made download of BAIFAI, the programming language made by AI for AI. You need no Rust, Python or Make.

**Two repairs: please update**

- **A wrong program could pass as proven.** In 2.0.0 and 2.0.1, `baifai` believed any program called `z3`, `bitwuzla` or `cvc5` on your path when it said that a function can't fail. It also believed the file `.baifai-cache.json` beside a module, which could skip the type check, and with `--verify-dirty` a stored proof file. Now a solver can only propose an input that breaks a function, and the input counts once the function has failed on it. No command reads stored checks or proofs any more: `--cache`, `--no-cache` and `--verify-dirty` are still accepted and do nothing.
- **Confirmed edits could get lost** when several processes changed the same module at once with `commit`, `patch` or `serve`. Now they take turns, and an edit is confirmed only once it is stored. `serve` answers `E_STALE` when a `save` would undo the work of others, and `E_WORKSPACE` when a `fork` would replace another program. A file that can't be written gives `E_IO`, never a success.

Both repairs are in the command for every system. If a proof matters to you and such a solver or file was within reach, build the program again with 2.1.0.

**New in 2.1.0**

- **On a Mac with an Apple chip, the `baifai` command is now written in BAIFAI itself.** Intel Macs and Linux still get the command written in Rust.
- **On such a Mac, replies are shorter and say what to change.** When a function can't be proven, `details.fix` proposes a change. If it starts with `proven with`, the prover has already accepted it. A reply that leaves something out counts it in `omitted`, and `--full` prints everything. Scripts that read every certificate need `--full`.
- That download also has the backend, `baifai/native`. With it and the command, BAIFAI can be built from its source without Rust.
- On every system, the `holes` request of `baifai serve` answers with a list again. Version 2.0.1 wrapped it in `Ok`.

Programs written for 2.0.1 need no change, and their IDs stay the same. A tool that uses `serve` should be ready for `E_STALE` and `E_WORKSPACE`.

**What the command for Apple chips can't do yet**

- **`app-serve`:** BAIFAI can't listen on a socket yet.
- **External proof solvers:** `verify --smt-solver` is refused, and a solver such as `z3` on your path is not used. `verify --emit-smt2` still prints the queries.
- **Other options that start a program:** `app-build --page-host`, `sync --verify-binary`, `evolve gate`, `evolve sign-manifest`, `evolve score --auto-promote`, `evolve report --submit` and `evolve propose --submit-pr` are refused.
- **Very large programs:** running one takes more memory than with the Rust command, so it can end with `E_RESOURCE` where that one finishes. Proving one can take several times as long.
- **Step counts of the compiler:** `compile_steps` and `contract_steps` are 0, and `--max-steps` limits only the programs you run.
- **`bindgen`:** it writes other host files than the Rust command does.

If you need one of these on such a Mac, build the Rust command from the [source](https://github.com/tommac/baifai) of this version with `cargo build --release`. Version 2.0.1 has them too, but not the two repairs.

**Get it**

On macOS or Linux, this gets the right file for your system and runs a first program:

```sh
curl -fsSL "https://github.com/tommac/baifai/releases/latest/download/baifai-$(uname -sm | tr ' ' -).tar.gz" | tar xz
export PATH="$PWD/baifai/bin:$PATH"
baifai build-total baifai/hello.bfc hello.bf
baifai run hello.bf --allow-io
```

`baifai/README.md` says what is in the folder and how to keep the command. Give your agent `baifai/GUIDE.md` before it writes BAIFAI.

| System | File |
|---|---|
| Mac with an Apple chip | `baifai-Darwin-arm64.tar.gz` |
| Mac with an Intel chip | `baifai-Darwin-x86_64.tar.gz` |
| Linux on x86-64, also in WSL on Windows | `baifai-Linux-x86_64.tar.gz` |
| Linux on ARM64 | `baifai-Linux-aarch64.tar.gz` |

**What to expect**

- BAIFAI is experimental, and the language still changes between versions. The [charter](https://github.com/tommac/baifai/blob/main/docs/CHARTER.md) says what is shown and what is still missing.
- On a Mac, use the command above. macOS blocks the program if you download the file with a browser, because it isn't signed with an Apple certificate.
- `SHA256SUMS` has the checksums. `gh attestation verify FILE --repo tommac/baifai` shows that GitHub built a file from this repository.

[Report a problem](https://github.com/tommac/baifai/issues/new/choose), above all a proof that is wrong. Read the article: [Published in certXiv](https://certxiv.org/abs/certxiv:2612.00132v1).
