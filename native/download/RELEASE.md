The ready-made download of BAIFAI, the programming language made by AI for AI. You need no Rust, Python or Make.

**One repair: please update**

- **A function could be called proven although one that it calls had a promise nobody had proven.** `baifai verify --gene tactic.tuple_scalarize` did so, and the request `eval_candidates` of `baifai serve` without any option. `build-total`, `check --strict-total` and `verify` without the gene were never fooled by it. The repair is in the command for every system. If you relied on one of the two, check again with 2.2.0.
- If you still have 2.0.0 or 2.0.1: there, a program called `z3` on your path or a stored file could make a wrong program pass as proven, and edits by several processes at once could get lost. Version 2.1.0 repaired both.

**New in 2.2.0: no wrong answer without a word**

- **More than a hundred kinds of mistakes that passed in silence are now refused**, each with its line and what to write instead: a test that threw away the result of its comparison, code that stood behind a `;` on the same line, a clause that a second one replaced, an operator without operands, a name with a meaning of its own, a JSON field that nothing reads. What is allowed but often a slip gets named: `unread` parameters, `uncalled` generic functions, tests that were `not_run`.
- **A permission covers the act itself.** `--guard net=ID` names the one function that may perform an effect, by its content. Before, a function only had to ask for the permission, and could then do something else. A native program can do only what `native --allow` gave it when it was built. Starting another program is a permission of its own.
- **A refused build leaves no old module behind** under the name you gave: the old one becomes `OUT.bf.old`, so nothing runs it by mistake.
- **Wide multiplication is exact** (`mul_shr`, `mul_shr_round`) between factors of different sign. Programs that use it get new IDs.
- **`foldi`** is a fold whose step also gets the position.
- **Surplus closing brackets come with their repair.** One reply names, for each function that has one, the brackets that can go, as `details.repairs` with their places in the file. Each was tried on the whole module. Where one function has several, `"exhaustive":false` says that there may be other ways to repair it.
- **`!use "other.bf" (@name)` works in `.bfc` files**, and also for functions that call each other.
- **Eight of the nine short guides of `baifai schema --guide NAME` are programs that pass `build-total`.** In 2.1.0 only `total`, `core` and `game` did. `first` still prints a line that doesn't compile: put a `;` before its last word.
- **Proofs need far less memory.** One of our own parts took 15.5 GB and now takes 0.7 GB.
- **Native programs answer every fault with a text** and an exit code, refuse impossible file names, and aren't made from a module with holes or damage.
- **A population file that was changed or has a forged signature is refused** by `evolve score`, `evolve recombine` and `evolve status` on a Mac with an Apple chip, as the Rust command does.
- On a Mac with an Apple chip, **`baifai part` and `baifai put`** show and replace single declarations of a `.bfc` file with what they use and who uses them, so an agent never has to print the whole file.

**In the source, not in the download**

- **The [short form](https://github.com/tommac/baifai/blob/main/docs/SHORT.md) gives Python's answer or refuses the program** in cases where 2.1.0 was wrong without a word: `d[k] += 1` on a missing key in Python's spelling, and, in programs that need more than 30 million steps, a loop that changes the list it goes through, one list that stands in two places, a function that changes a list or map outside of it, or a name that a function first sets inside `if` or a loop while the same name stands outside.
- **Dripstone:** in `scan`, a function with two or more parameters gets a single name as that name. Before, it got a list of one, and the answer could be `null`.

**What may need a change in your programs**

- A source that relied on one of those silent mistakes gets a message now. None of the 1,105 programs of our [library](https://github.com/tommac/baifai-library) did, and all their IDs stay the same.
- `--guard EFFECT=@name` is refused: give the content ID, which the refusal prints.
- `native` needs `--allow` for each effect, for example `--allow fs.read,files`.
- No value may be called `none`, `true` or like another built-in word. A comment behind code needs a blank before its `;` and may not start with a bracket.
- Of two variants that `?` or the built-in operators work on, the failing one comes first: `adt R = Ok(I) | Err(S)` is refused, `adt R = Err(S) | Ok(I)` is right.
- A `~` measure on a function that doesn't call itself is refused. WebAssembly drops contracts only with `--drop-contracts`.
- A `serve_line` that takes `S` never sees a line that isn't UTF-8. Take `Bytes` to see every line.

**What the command for Apple chips can't do yet**

- **`app-serve`:** BAIFAI can't listen on a socket yet.
- **External proof solvers:** `verify --smt-solver` is refused, and a solver such as `z3` on your path is not used. `verify --emit-smt2` still prints the queries.
- **Other options that start a program:** `app-build --page-host`, `sync --verify-binary`, `evolve gate`, `evolve sign-manifest`, `evolve score --auto-promote`, `evolve report --submit` and `evolve propose --submit-pr` are refused.
- **Very large programs:** running one takes more memory than with the Rust command, so it can end with `E_RESOURCE` where that one finishes. Proving one can take several times as long.
- **Step counts of the compiler:** `compile_steps` and `contract_steps` are 0, and `--max-steps` limits only the programs you run.

If you need one of these on such a Mac, build the Rust command from the [source](https://github.com/tommac/baifai) of this version with `cargo build --release`.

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
