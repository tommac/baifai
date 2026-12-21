# Building scalar compact programs with BAIFAI

The [compact parser](../compiler/compact.bfc) runs as a pure BAIFAI program.
It tokenizes the input, parses declarations and expressions, allocates SSA
registers and emits core JSON. The guest compiler builds both the parser and
the resulting program. The [CLI adapter](../src/guest_compact.rs)
handles files and invokes the VM. It replaces the output atomically after the
guest passes succeed. The host still supplies the VM and static checks.

## Run the example

Run from the repository root.

```sh
make
make rebuild
target/release/baifai guest-compact \
  examples/guest_scalar.bfc target/guest-scalar.bf \
  --compiler target/baifai/rebuilt.bf --cross-check --json
target/release/baifai run target/guest-scalar.bf --no-cache --json
cargo test --release --locked --test guest_compact
```

Without `--cross-check`, the parser and guest compiler handle source translation
without invoking the Rust compact frontend. With it, the driver compares
both generated binaries with independent host assembly of their core
sources, then compares the final binary with host lowering of the original
compact input. A mismatch stops the build. The JSON report separates
`frontend_build_steps`, `frontend_steps` and final `compile_steps`.

The [example](../examples/guest_scalar.bfc) checks nested calls, a function
contract, ordinary division and both exceptional cases of signed division.
A root `if` uses branch blocks and a typed join. Only the chosen branch runs.

## Supported subset

- Start with `module name` or `!bf2 name`. Line comments start with `;`.
  Use ASCII identifiers matching `[A-Za-z_][A-Za-z0-9_.]*`. The function
  name `self` is reserved.
- Use `fn name (i b) -> i = expression` or `test name = (assert condition)`.
  Uppercase `I` and `B` also work. A colon can replace the equals sign.
  Optional clauses before the body occur in the order `~ decrease`,
  `? precondition`, `! postcondition`. Use `$ret` or `$r` in postconditions.
- Expressions include positional parameters, decimal signed 64-bit integers
  without leading zeros, booleans and named calls such as `(@twice $0)`.
  A region may start with `(if condition then else)`. Nested `if` expressions
  require further lowering work. The three-operand `sel` evaluates both choices.
- Binary operators are `+ - * / % w+ w- w* band bor bxor << >> >>> == != < <= > >= & |`.
  Unary operators include `neg`, `!` and `assert`.
- The source limit is 8,192 UTF-8 bytes. Names have at most 48 bytes,
  modules have at most 16 declarations and functions have at most 16
  parameters. Expression parsing starts with 48 levels of recursion fuel,
  including argument-list traversal. Each guest call has a 50 million
  functional step budget.

Unsupported syntax fails closed. Examples include aliases, generic functions,
collections, `let`, effect declarations and explicit CFG syntax. The full
compact language and the implementation of this parser itself still require
the Rust frontend for changes. The parser uses dynamic decrease checks.
The tests establish compatibility on selected inputs and do not prove totality.

## Refresh the parser after edits

The checked-in [core source](../compiler/compact.bf2.json) lets the guest
build its parser directly. Regenerate it from the editable compact version
only after intentional parser changes. Inspect the diff and run the parity
test, which also checks this snapshot against fresh lowering.

```sh
set -e
b=target/release/baifai
$b assemble compiler/compact.bfc target/parser-reference.bf --no-cache
$b inspect target/parser-reference.bf --source > target/parser.bf2.json
$b self-build target/parser.bf2.json target/parser-guest.bf --cross-check
cmp target/parser-reference.bf target/parser-guest.bf
cp target/parser.bf2.json compiler/compact.bf2.json
cargo test --release --locked --test guest_compact
```
