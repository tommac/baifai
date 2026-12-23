# Standalone BAIFAI VM

Build the compiler, register interpreter and Beacon origin on Unix with Make,
Python 3.9+ and Go 1.26+. The build uses only standard libraries. Rust and
Cargo can be absent from the machine.

```sh
make standalone
b=target/standalone/baifai
"$b" compile examples/core.wire.json target/standalone/example.bf
cmp examples/core.bf target/standalone/example.bf
"$b" check target/standalone/example.bf
"$b" test target/standalone/example.bf
make wbserver
```

Use `make wb-linux` for an additional static Linux amd64 origin and race
tests on the build host. Race tests need a local C compiler. The shipping
programs are built with cgo disabled. The build report, generated native
sources and VM bytecode are in `target/standalone/`. The local origin is
`target/release/wbserver`. See [Beacon packaging](../../baifaiWbServer/).

## Where each operation runs

The [maintained BAIFAI program](../../compiler/compiler.bf2.json) contains
the byte decoder, static checker, compiler and register interpreter. Search
its declarations for `vm.eval_region` (dispatch, control flow and effects),
`vm.invoke_fn` (frames and contracts), `vm.tick` (budgets), `vm.val_cmp` and
`vm.run_tests`. The standalone module includes two BAIFAI changes.

* [entry.bf2.json](entry.bf2.json) resolves an alias and checks kind, purity,
  arity and budgets before invoking the interpreter. It initializes the depth
  counter to 500 minus the requested depth because the existing interpreter
  enforces a ceiling of 500. Beacon uses depth 16 and 2,048 steps per entry.
* [lookup.bf2.json](lookup.bf2.json) implements binary search on the sorted
  key/value IDs maintained by `vm.map_put_vid` and `vm.map_del_vid`. Its
  decreasing measure is the width of the half-open search interval. The
  adapter orders catalog keys by UTF-8 bytes before constructing the arena.

The two declarations share the compiler's type pool. The build merges them
into `vm.bf2.json` and leaves the published compiler source unchanged.
[values.go](values.go) supplies primitive values, persistent vectors and
ordered maps. Go provides allocation, garbage collection and native code
generation. [program.go](program.go) marshals the five fixed Beacon entry
points. [origin.go](origin.go) owns file checks, Unix sockets and SCGI.
No socket request can select a function name, load code or invoke the compiler.

## Rebuild and check

1. [aot.py](aot.py) lowers the trusted BAIFAI compiler and interpreter bodies
   into Go functions and branches to create a bootstrap executable.
2. BAIFAI compiles the combined source to `first.bf`. Its own decoder and
   checker read the result. The backend lowers that linked module, including
   resolved recursive calls, to native functions in `guest.go`.
3. This second executable rebuilds `rebuilt.bf`. The builder requires byte
   equality and the same decoded graph. It separately compiles the original
   compiler source to the pinned 171,823-byte compiler. Four compiler tests,
   the core and I/O step counts and the output of the mocked I/O test must
   agree. The CLI accepts trusted local core wire JSON for compilation and
   ordinary v2 bytecode for checking and test execution.
4. [compact.py](compact.py) lowers the compact subset used by Beacon.
   Its [operator table](operators.json) lists the permitted declaration
   contexts for each operator. Grouped keys such as `(("GET" "HEAD") 1)`
   share a result and participate in the same duplicate check as single keys.
   The rebuilt guest compiles that wire document. [beacon.json](beacon.json)
   records the program ID, raw and certified digests and the 11 existing
   totality records. The builder verifies the function IDs and reproduces
   the exact certified image. The origin checks both digests and runs the
   BAIFAI decoder and checker on the core payload. The current guest decoder
   predates the certified header's totality bit.
5. CI runs an independent development build and compares the full compiler
   and certified Beacon bytes. A changed guest needs fresh proof evidence
   from the verifier and review of both the ABI and the pins. Editing a
   verification record cannot establish totality.

The local driver is for trusted development inputs. It has no OS sandbox
or per-process heap budget. The native backend targets this specific pure
implementation. It omits the compiler's own loop and recursion measure
instrumentation, rejects effects and explicit preconditions, postconditions
and invariants in native functions, and leaves test execution to the BAIFAI
interpreter. That interpreter checks guest contracts and budgets. The
fixed point and conformance checks establish reproducibility on these
inputs. They provide no general proof of backend correctness or security.
The wider development CLI, full compact language, fresh proof generation
and population governance still use the Rust toolchain.
