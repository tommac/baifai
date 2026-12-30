# BAIFAI

This folder has everything to compile, prove, run and test BAIFAI programs. You need no Rust, Python or Make.

## Start

Run these in the folder that contains `baifai/`:

```sh
export PATH="$PWD/baifai/bin:$PATH"
baifai build-total baifai/hello.bfc hello.bf
baifai run hello.bf --allow-io
```

`build-total` requires a totality proof for inputs allowed by the contracts under the verifier’s semantics. It also runs the silent tests. Equivalence to the full VM and native execution remains open. `run` executes all tests, and `--allow-io` lets them print. The last command prints `Hello, BAIFAI`.

To run a short program without Python, put `square(x) = x * x`, `show square(7)` and `? square(7) == 49` on separate lines in `square.b`. Run `baifai square.b`. The command prints `49` and reports the test. This checks the example only. The interpreter stops at 30 million steps. See `GUIDE.md` for editing individual declarations.

The `PATH` line lasts until you close the shell. To keep the command, move `baifai/` where you want it and link `baifai/bin/baifai` from a folder on your `PATH`. Keep the folder in one piece, because the command reads its compiler from there.

## Contents

| File | What it is |
|---|---|
| `GUIDE.md` | The whole language. Give this to your agent first. |
| `hello.bfc` | A first program |
| `bin/baifai` | The command. `baifai --help` lists what it does. |
| `baifai/compiler.bf` | The BAIFAI compiler, written in BAIFAI and compiled by itself |
| `baifai/native` | Only for a Mac with an Apple chip: the backend that turns compiled BAIFAI into a program. A build of BAIFAI from its source starts with this and `bin/baifai`. |
| `LICENSE`, `LICENSES.txt` | BAIFAI's licence, and those of any other code in this folder |

`baifai part FILE.bfc NAME` shows one declaration with what it uses and who uses it, and `baifai put FILE.bfc` takes a changed one back from stdin, so an agent can work on single functions. This download is for a Mac with an Apple chip or for Linux on x86-64. Up to version 2.2.0 only the one for Apple chips had `part` and `put`, and Intel Macs and Linux on ARM64 have no download after 2.2.0.

`baifai evolve`, `baifai sync` and `baifai bootstrap` work on BAIFAI itself and need its [source](https://github.com/tommac/baifai).

## More

- [baifai.dev](https://baifai.dev/) has the documentation, and an MCP server for agents at `https://baifai.dev/mcp`.
- [The library](https://github.com/tommac/baifai-library) has checked programs to learn from.
- [Report a problem](https://github.com/tommac/baifai/issues/new/choose). A proof that is wrong matters most.
