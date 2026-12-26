# BAIFAI

This folder has everything to compile, prove, run and test BAIFAI programs. You need no Rust, Python or Make.

## Start

Run these in the folder that contains `baifai/`:

```sh
export PATH="$PWD/baifai/bin:$PATH"
baifai build-total baifai/hello.bfc hello.bf
baifai run hello.bf --allow-io
```

`build-total` accepts a program only if it can prove that no input makes it crash and the tests that print nothing pass. `run` executes all tests, and `--allow-io` lets them print. The last command prints `Hello, BAIFAI`.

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

`baifai evolve`, `baifai sync` and `baifai bootstrap` work on BAIFAI itself and need its [source](https://github.com/tommac/baifai).

## More

- [baifai.dev](https://baifai.dev/) has the documentation, and an MCP server for agents at `https://baifai.dev/mcp`.
- [The library](https://github.com/tommac/baifai-library) has checked programs to learn from.
- [Report a problem](https://github.com/tommac/baifai/issues/new/choose). A proof that is wrong matters most.
