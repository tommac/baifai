# BAIFAI 2.0 — Language, SSA, Verification, and Evaluation Semantics

This is the reference for exact semantics. To learn to write BAIFAI, read the [language guide](https://baifai.dev/docs/guide/) ([source](https://github.com/tommac/baifai/blob/main/docs/GUIDE.md)).

## 1. Content-Addressed Module Model

A BAIFAI 2.0 module separates **immutable semantic nodes (`nodes: BTreeMap<NodeId, Node>`)** from **mutable external symbol bindings (`aliases: BTreeMap<String, NodeId>`)** and **non-semantic verification certificates (`certs`)**.

- Declaration kinds (`k`): `"fn"` and `"test"`.
- Semantic identity (`NodeId`): 32-byte SHA-256 digest over alpha-canonical structural bytes. Register numbering (`%0..%R-1`), declaration ordering, module name, and external alias names do not alter standalone `NodeId`s. A `.bf` file must number the registers of each region `0..R-1` in listed order, or it is refused with `E_MODULE_DECODE`.
- Mutual recursion forms a Strongly Connected Component (SCC) ordered by neutral structural pre-fingerprints refined via 1-dimensional Weisfeiler–Lehman (1-WL) iterative color refinement when local pre-fingerprints tie (with exact 1-WL graph-automorphism twins tie-breaking on batch-unique `bind` names); each member receives `NodeId_i = SHA256("BAIFAI2:SCC_MEMBER\0" || SccId || i)`.

## 2. Structural Type Universe

| Wire Form | Values & Semantics |
|---|---|
| `"unit"` | Singleton `null` (0-tuples canonicalize to `"unit"`) |
| `"bool"` | `false`, `true` |
| `"i64"` | Signed 64-bit two's-complement integer |
| `"bytes"` | Immutable byte array |
| `"str"` | Immutable UTF-8 string |
| `{"tuple": [T0, ...]}` | Positional product of at most 255 members (`proj` index checked statically) |
| `{"sum": [T0, T1, ...]}` | Disjoint tagged union (`2..=255` variants); destructured exclusively via exhaustive `match` |
| `{"list": T}` | Immutable persistent sequence; out-of-bounds `list_get`/`list_set` returns `{"sum": ["unit", ...]}` |
| `{"map": [K, V]}` | Immutable persistent ordered map (`BTreeMap` total structural `Ord` for deterministic iteration) |

### Interned source types

A module may include `"type_pool":[{"list":"i64"},{"sum":["unit","str"]}]`. Each entry is a closed type with no integer references. In declarations, a zero-based integer in a type position selects an entry. For example, `"in":[0,{"tuple":[0,1]}],"out":1` takes a list and a pair and returns the sum. References are valid in signatures, block parameters, and the type arguments of `inj`, `hole`, `list_new`, `list_of` and `map_new`. Numeric literals, tags and register indices keep their ordinary meanings. Missing indices fail assembly. Every use counts in full towards the [size limits](BINARY.md#size-limits). Interning is independent of the optional `wire.type_aliases` gene.

### Nothing is passed over in JSON

A module or patch in JSON is refused (`E_WIRE`, `E_PATCH`) if anything in it would not be read: a field that isn't known or stands twice, an operand too many, or an integer outside `i64`. `bind` and `name` mean the same, as do `k` and `kind`, so write one of each. `loop` is `true` or `false`, and a block with `dec` needs `"loop": true`, because only a loop compares its measure. Only a test has `mocks`. A block that no jump reaches from `b0` is refused, and so is a measure that nothing compares, of a block that no jump goes back to or of a function that doesn't call itself. In a test a comparison whose result nothing reads is `E_DISCARD`. Only a patch can leave such parts in a module: `patch_block` a block that nothing reaches, and a change of one function in a circle the measure of another one. A name is one word that `.bfc` can write, without a leading `@`; the `name` of the module isn't checked. Four fields are accepted and not read, because `inspect` writes them and an edit makes them old: `program_id` and `partial` of a module, `node_id` and `cert` of a declaration. To pin a version, use `base_program_id` in a patch. The files in [schemas](../schemas) are closed in the same way.

The [compiler source](../compiler/compiler.bf2.json) uses the same syntax. Use `@bind` for a named callee whose implementation may change, `#node_id` for an exact dependency and `call_self` for direct recursion.

## 3. Flat Typed SSA & Block-Parameter CFG

Every executable region (`pre`, `post`, `dec`, `body`) contains one or more basic blocks `b0..bk`.

- Entry block `b0` MUST have empty block parameters (`"p": []`).
- **Operands:** inline `null` (`unit`), `true`/`false` (`bool`), 64-bit integer (`i64`), `"$i"` (function parameter), `"$ret"` (`post` return value), `"^i"` (current block parameter), `"%r"` (dominating SSA register).
- **SSA Dominance Law:** Register `"%r"` defined at `(def_block, def_idx)` MAY be read at `(use_block, use_idx)` iff `(def_block == use_block && def_idx < use_idx)` or `def_block` strictly dominates `use_block` from `b0` (`E_DOMINANCE`).
- **Structured Loop & Totality Assurance Levels:** Control-flow cycles are detected via Hecht–Ullman dominator back-edges (`v in Dom(u)`); any dominating back-edge requires `v` to declare `"loop": true`, and any non-dominating cycle in `G \ B_dom` is rejected with `E_UNSTRUCTURED_LOOP`. BAIFAI distinguishes three explicit assurance levels:
  1. **Static Termination-Annotation Check (`baifai check`):** Unless a node declares `"diverge"`, recursive functions and `"loop": true` headers MUST declare an `i64`-typed, pure (`eff = []`) `"dec"` expression (`E_DIVERGE`).
  2. **Dynamic Runtime Decrease Check (`baifai run`):** Every recursive call and loop back-edge evaluates `dec` dynamically and traps unless `0 <= next_dec < prev_dec` (`E_DEC_NEGATIVE`, `E_DEC_NOT_DECREASING`).
  3. **Strict totality gate** (`baifai build-total` or `baifai check --strict-total`). Reject holes and divergence. Require a proof under the declared preconditions for every pure function, check effectful functions for supported arithmetic and contract traps, and run every test that is pure or mocks all it reaches; the others are named under `not_run`. Refuse a precondition shown to admit no input (`E_PRE_UNSAT`) and a module with no function to prove and no test that can run (`E_EMPTY_MODULE`); functions that a front end adds, such as `__comb.fold...` or `__bf2p_sadd`, don't count there. Only a successful strict build sets `FLAG_TOTAL_PROVEN`. A bounded pass is insufficient. Host resources and effect availability remain runtime concerns.

### Tail calls

A call is in tail position when the function returns its value unchanged. The guest VM recognizes a direct return and follows copies and unconditional jumps through block parameters. The returned operand must still denote the call result. An operation such as addition, a conditional branch, a loop check or an effect after the call prevents this transfer. Arguments are evaluated before replacing the caller, including when two arguments trade places.

* The **guest VM** runs a chain of such calls in a loop. `--max-depth` still counts every logical call. The VM checks preconditions and recursive measures at entry and pending postconditions on the way back. The existing rules for trusted contracts apply. A plain chain accumulates the number of delayed return steps, charged on success. A trace or a pending result check needs return data. If a compressed chain fails, the VM reconstructs the failure from the original immutable state with the same limits, mocks and buffered output. Only one result is exposed. Diagnostic history, pending checks and program values can consume memory proportional to the number of calls.
* **Native ARM64 and x86-64** reuse a frame for a self call or jump to another function when the return path is clear. A pending native postcondition needs a normal call. Recursive measures and argument checks still run.
* **WebAssembly** lowers tail calls to branches without adding a call frame. Forward jumps, including tail calls to later functions, branch directly. Tail calls to the same function restart a local loop when every ordinary edge goes forward. Other backward tail transfers use the dispatcher. It retains the backend's existing refusal of contracts by default. An explicit `--drop-contracts` build carries no guarantee for the omitted checks.

`make tail-check` exercises these paths on the local native target and in Node.js. These are execution tests. They establish no general proof of refinement, totality or heap bounds. The independent Rust bootstrap interpreter and the older embedded evaluator have separate execution paths.

### What the strict gate can prove

- **Block loops.** In a pure, nonrecursive function without a precondition, the SSA composition rule checks every incoming edge of each nested header. It recognizes a nonnegative counter that advances toward a stable signed bound with the remaining distance as its measure, guarded countdowns and selected digit loops. Neither the order of blocks nor a single successful incoming edge is evidence of descent. The exit cannot reach a returning edge without crossing the header again. Calls require proven, unconditional callees. A trap blocks this rule unless it is the unreachable absent arm of a list read guarded by the matching length, a zero entry and unit increments. Unsupported instructions and unproved invariants block it. Byte cursors may advance by one, two or six when the checked reads and guards establish the bounds. Signed division and remainder can use separate exits for a zero denominator and minimum integer divided by −1.
- **Result of counting.** A four-block traversal starting at zero with a single exit returning the index at `i >= length` can prove `! (== $ret (list_len $0))` or the corresponding `bytes_len` condition. The comparison, bound and contract must use the same input. Extra return paths or a different returned value receive no credit. See [the executable example](../verification/count.bfc).
- **Recursion.** A function that calls itself is proven by induction on its `dec` measure. The proof assumes the function's own contract at a self call only after showing `0 <= next < current` and the precondition there. It covers counted recursion and recursion over a list or bytes, such as `~ (ssub (list_len $0) $1)`. It also covers a number that is divided by a constant of at least 2, and a search that halves an interval: `(+ $1 (/ (- $2 $1) 2))` or `(sadd $1 (sdiv_or (ssub $2 $1) 2 0))` lies between the ends and can't overflow. Remainders and shifts have no known range yet. Every function it calls must be proven first. Mutual recursion and contracts that call their own function are outside this rule.
- **Guarded recursion.** For a measure equal to the positive part of an integer parameter, each recursive argument must be one smaller after a nonpositive exit, or a child known to be nonnegative and strictly smaller. The proof checks that no path bypasses the guard. List traversal can also use a successful lookup before a unit advance. A separate result check recognizes an exact error on the exhausted branch.
- **Guarded descent.** The SSA composition rule can check aligned block strides, visited worklists, guarded returns to a loop header, byte cursors, maximum indices and pairs of mutually recursive functions on fuel. A guard must constrain the value actually passed. The same spelling of a block parameter in two blocks is insufficient.
- **Return paths.** `native-return-paths` checks supported pure branches against their postconditions, including matching input projections and indexed folds. `native-bounded-induction` also checks a bounded measure, its base and all recursive calls. `native-guarded-composition` scans every block and checks the actual base case, recursive arguments, call preconditions and return paths in supported shapes. An exhausted search provides no evidence. A conditional with nonnegative constants on both branches can prove a nonnegative result even when its condition compares two lists.
- **Result equality.** `native-result-equivalence` compares supported pure acyclic bodies with their declared postconditions. It follows both branches, keeps callee identity and arguments, and checks products and lists field by field, including the list length. It can split on a Boolean and substitute equal operands in the true case. Both cases must prove the claim. It requires proved, unconditional calls. Exhausted search or unsupported terms leave the result open.
- **Folds.** `(fold xs init @step)` keeps what `@step` guarantees: the result is the initial value or satisfies the postcondition of a step. If `@step` has a precondition that doesn't mention the element, the fold requires it of the initial value unless the list is empty, and each step has to restore it. A step that needs something of its element is refused, except that a fold over `Bytes` hands it an integer from 0 to 255. `(foldi xs init @step)` also hands over the position, which starts at 0, grows by 1 and stays below the length. So the precondition may relate the accumulator to the position, as in `(<= $0 $1)` for a count. The result is the initial value for an empty list, else it satisfies the postcondition of the step at the last position, the length minus 1. This shows that a count is at most the length, or that a position found lies inside the list.
- **Effects.** The result of an effect can be any value of its type, and two identical reads can differ. A function with effects passes if it is safe for all of them. A missing capability remains the host's decision.
- **Permission.** `--guard EFFECT=ID` names a function that may perform the effect, by its content id. Repeat it to name several. Anywhere else in the module the effect is refused (`E_EFFECT_UNGUARDED`), also in a test that doesn't mock it. An effect that no `--guard` mentions isn't limited. The refusal gives the id of each function that performs the effect, and the reply lists the named ones under `guarded`. An id covers the whole function, its precondition and everything it calls, so a change to any of them needs a new id. Read them before you name the function: the gate shows where the effect stands, not that it is wise. A precondition such as `? (@may_send $0)` makes every caller prove the decision about its own address. Calls aren't counted, and the files that `cli_main` returns are no effect; for those see `files` under [native programs](#4-effects-capabilities-and-test-mocks).

A proof that needs too much work ends as unproven. The limit counts work and not time, so the verdict doesn't depend on the machine.

## 4. Effects, Capabilities, and Test Mocks

Effects: `"diverge"`, `"io.out"`, `"fs.read"`, `"fs.write"`, `"clock"`, `"rand"`, `"net"`.

`clock_now()` counts milliseconds since 1970-01-01 00:00 UTC in a native program. In `run` it needs a mock, which gives any number.

`fs.write` has three instructions. Each returns `(+ str bool)` and returns only after the change is on the drive:

| Instruction | True | False |
|---|---|---|
| `fs_write(path, bytes, replace)` | the whole file is stored under that name | `replace` is false and the name is taken; nothing changed |
| `fs_rename(from, to)` | moved to a free name | `from` does not exist |
| `fs_remove(path)` | removed (a file or an empty directory) | it did not exist |

- A name never shows part of a file, and of several processes creating one name exactly one gets true. A path that ends in `/` with empty bytes makes a directory. These instructions create no parent directories; a file that `cli_main` or `serve_line` returns does. A stored file is always a new one. If it replaces another, it doesn't take over its permission bits, but has those of any new file (`644` less the umask): a private file becomes readable for others, and a script can't be run any more.
- Errors start with a code: `E_PATH`, `E_EXISTS` (the new name is taken), `E_IO` and `E_NOT_EMPTY` mean nothing changed. `E_UNSURE` means the name is in place but the last flush failed. Without the capability the program traps with `E_CAPABILITY`.
- Only programs built with [native.bfc](../toolchain/native.bfc), for macOS on ARM64, or [native_x86.bfc](../toolchain/native_x86.bfc), for Linux on x86-64, write to a disk; the runtimes are [native_rt.bfc](../toolchain/native_rt.bfc) and [native_linux.bfc](../toolchain/native_linux.bfc). `BAIFAI_FS_FLUSH=os` skips the drive's own cache: faster, and safe when the process dies, but not when the power does. `fs_remove` is not flushed.
- **A native program does only what it was granted when it was built.** `native --allow PERMISSION,... APP.bf RUNTIME.bf OUT` takes the effects `io.out`, `fs.read`, `clock`, `rand`, `net` and `fs.write`, and two permissions that are no effects: `files` stores the files that the program returns, and `proc` starts other programs with `net_call("@proc:PROGRAM\tARGUMENT...")`. Without `--allow` a program can only compute and give its answer. The backend refuses a program that can reach an effect it wasn't granted and names the functions that perform it (`E_CAPABILITY`). Without `files` a returned file isn't stored, and without `proc` the call gives `err`, both also with `E_CAPABILITY`. `proc` is the strongest of all: a program that was started may do whatever its user may.
- **A native program starts with `cli_main([S])->(* I [(* S Bytes)] Bytes Bytes)`.** It gets the program's name and the arguments, and returns the exit code, files to store, standard output and standard error. With `serve_init()->T` and `serve_line(T S)->(* T [(* S Bytes)] Bytes)` as well, `PROGRAM serve` keeps a state of type `T` and answers each line of its input; with more arguments, `cli_main` gets them. The backend refuses a program that has only one of the two. A line comes with its line feed, which only the last one may lack, and the answer is written as it is: end it with a line feed if the other side reads lines. `cli_crash([S] S)->(* I [(* S Bytes)] Bytes Bytes)` makes the answer when one of them ends with a fault, from the arguments (`["", "serve", LINE]` for a line) and the text of the fault. Its files are stored and its text for standard error is written, also for a line. Its exit code ends the program, except after a line. If it ends with a fault itself, the program writes both texts to stderr and ends with exit code 3. A program with it keeps to a memory limit; if `BAIFAI_MAX_MEMORY` isn't a whole number of MiB, `cli_crash` says so in place of `cli_main`, from a text that starts with `E_CLI: `. `S` may stand where these have `Bytes`. The backend refuses every other type, and what it can't write: a function in which more than 500,000 values live at once, more than 130,696 arguments, more than 63 MiB of constants, and on ARM64 a jump over more than 1 MiB of instructions. Each `E_NATIVE` names the function or the limit. A module with holes is refused too, and one that is damaged (`E_MODULE_INTEGRITY`).
- Every `S` is a text. An argument that isn't UTF-8 ends the program before `cli_main` (`E_UTF8`, exit code 3). `serve_line(T S)` never sees such a line: `cli_crash` gets `""` in its place, and the program goes on; without `cli_crash` it ends. `serve_line(T Bytes)` gets every line as it came. A path with a zero byte names no file: reading gives none, writing gives `E_PATH`.
- An exit code outside 0 to 255 ends as 255. If the input can't be read or standard output can't be written, the program ends with exit code 1 and the reason on stderr (`E_IO`). If nobody reads the output any more, as in `PROGRAM | head`, it ends without a message.
- A program with `serve_line` gets one line at a time and may have read more already. The answers to all earlier lines have left the process before a line's first `fs_write`, `fs_rename` or `fs_remove`, and before a file that it returns is stored, whatever `BAIFAI_FS_FLUSH` says. So a client that sends many lines at once and loses the process finds at most one line's changes that it was not told of. Answers to lines that only read can leave together.
- `cli_main` and `serve_line` also return files, which are stored whole after the function has ended, each under a lock that native programs respect. `fs_read("@lock:PATH")` takes that lock before: it waits until no other process has it, gives empty bytes and keeps it until the files that this call returns are stored, or `PATH` alone if it is one of them, so return `PATH` first. Then nobody changes `PATH` between reading it and storing it again. It gives none if the lock can't be had or another one is held already.
- If a returned file can't be stored, the files after it are not stored either, the answer isn't printed, and the program ends with exit code 1 and the reason on stderr. A program with `cli_crash` answers with that instead, from a text that starts with `E_IO: `, and `serve_line` goes on with the state it had before the line. A file named `@try:PATH` may fail without all that. One named `@old:PATH` stores nothing: it renames `PATH` to `PATH.old` if `PATH` still holds exactly the bytes that are returned with it. A name that no file can have is found before anything is stored: an empty one, one that starts with any other `@`, ends in `/`, `/.` or `/..`, or has a zero byte. Then the call ends with `E_IO: cannot write 'NAME': E_PATH: not a writable path`, and none of its files is stored. Write `./@log` for a file whose name starts with `@`.
- Nothing is stored under a name that is a symbolic link, because a new file in its place would leave the file it points to as it was. `fs_write` gives `E_PATH: 'PATH' is a link: name the file it points to`. If a returned file or `@lock:PATH` is a link, the call ends with that text after `E_IO: `, and none of its files is stored.

- Contracts (`pre`, `post`, `dec`) MUST be pure (`eff = []`) and terminating.
- `test` declarations MAY attach `"mocks": {"clock": [...], "rand": [...], "fs": {...}, "net": {...}}`, discharging mocked capability effects deterministically without host permissions. Each reading of `clock` or `rand` takes the next value of its mock. A reading after the last one fails the test with `E_CAPABILITY`. `fs` and `net` give the same bytes for a name each time.
- A non-empty `fs` mock also serves `fs.write`: writes change the mock and later reads see them. Names are exact keys. A name that no file can have is refused as in a native program, for example with `E_PATH: not a writable path` if it is empty, starts with `@` or has a zero byte, and `fs_read` finds nothing there. `@dir:` listings in a mock do not follow writes. A mock has no directories: a write to `x/y` works there also without `x`. On a disk it fails, as does a name with a part of more than 255 bytes, so a test can't tell. Where macOS and Linux give different errors, for names that end in a slash, a mock gives those of macOS.

## 5. First-Class Typed Holes (`hole`)

`[dst, "hole", hole_id, expected_type, ...hints]` types `%dst` as `expected_type` and marks the module `partial`.

- `baifai holes` emits a `HoleBrief` containing `expected_type`, `allowed_effects`, `in_scope` dominating definitions, active `path_conditions` (`pre` + dominating branch predicates), and `post_goal`.
- `baifai run --allow-partial` executes non-hole paths normally and reports `E_HOLE_REACHED` with concrete `frame_locals` value witnesses if a hole is dynamically reached.

## 6. Two-Tier Formal Verification (`baifai verify`)

For pure functions, `verify` checks arithmetic trap-freedom (`E_OVERFLOW`, `E_DIV_ZERO`, `E_TRAP`), callee preconditions, variant decrease, and `post` compliance under `pre`:

1. **Tier 1 (built in):** Exact finite-domain exhaustion (`<= 256` states), Path-Sensitive Difference-Bound Matrix (`v_i - v_j <= c` over `i128`) relational/interval proof across `2^64` domains, and SplitMix64 inflection-boundary adversarial counterexample search confirmed on the Register VM.
2. **Tier 2 (Portable `QF_BV` SMT-LIB 2.6):** Bit-exact 64-bit bitvector lowering (`--emit-smt2`). The command starts no solver. Whoever runs one on this text learns at most an input to try: its `unsat` can't be checked, so it proves nothing.

`Proven` denotes a successful proof by a supported tactic or exhaustive enumeration of an admissible finite domain. A reply says `claimed` instead when the certificate was read from a file and not checked in the same run. A function with effects or with holes has no verdict: the reply names it under `skipped`, and `--require-proven` refuses it. The strict gate also checks functions with effects. `BoundedPass` reports only the cases tested. It leaves out inputs that need more than 250,000 steps or a text of more than 16 MiB. A resource limit during enumeration prevents an exhaustive proof. `Refuted` carries a concrete witness, except for `E_PRE_UNSAT`, where no input exists to show. After a tactic proves a function, the verifier still runs up to 256 concrete cases and a failure overrules the proof (`overruled_proof` names the tactic). That is a backstop for mistakes in a tactic, not evidence that there are none. The verifier clears stale certificates before a new run. No verdict comes from a file beside the module or from another program: `--cache`, `--no-cache` and `--verify-dirty` are still accepted and have no effect. Consult [the compiler measurements](SELF_HOSTING.md) for an example with mixed proof coverage.

## 7. Structured Failure Witnesses

Text `Span`s do not exist in BAIFAI 2.0. Every diagnostic addresses `coord: {region, block, reg, op}` and attaches `details.in_scope` (static) or `witness: {entry_args, operands, frame_locals, call_stack}` (runtime). If a call breaks a precondition, `alias` is the function that has the precondition, and the message names the author's function that calls it, as in `bad breaks the precondition of @root`. `details.arguments` are the values of the call, the caller stands next to last in `witness.call_stack`, and `details.counterexample` is the input of the function at its start, which was tried. Failed `assert` instructions automatically decompose their defining comparison register so both evaluated sides appear in `witness.operands`. The command written in BAIFAI [shortens long values](AGENT_PROTOCOL.md#bounded-replies) unless `--full` is given, and has [a reason](AGENT_PROTOCOL.md#why-a-function-is-not-proven) for each function that the strict gate cannot prove.

## 8. Ultra-Dense `.bfc` Compact Wire, Generics, ADTs, & Total Intrinsics

The `.bfc` compact prefix wire format compiles losslessly to canonical `.bf` v2 IR (`baifai assemble FILE.bfc OUT.bf`, `baifai build-total FILE.bfc OUT.bf`, and `baifai compact MODULE.bf`):

- **Type Aliases & Named ADTs:** `type Pair = (* i i)` and `adt Result [T E] = Err(E) | Ok(T)` lower directly to canonical structural `Tuple` and `Sum` types with exhaustive out-of-order variant `match`. Values don't carry the name of their type. `?` returns the first of two variants early, and the built-in operators give the error, or nothing, first. So of two variants `None` or `Err` has to be the first and `Some` or `Ok` the second. With other names, such as `Fine | Broken(S)`, the declaration stands, but `?`, `try`, `ok`, `err`, `some` and `none` are refused where the first variant is the good one. The arms of a `match` on a declared type name their variants; one arm may leave the name out, for the variant that is left. A word that resembles another variant is refused, and so is a word like `error` in the arm for `ok` of a plain sum whose two types are the same. Where several types have a variant of one name, a pattern takes the one that fits the type of the value, unless the types have the same structure and the variant has different places in them: then it needs `Result::Ok`, as every new value does. A variant of a generic type builds the return type of the function if that is an instance of its own type. Otherwise its payload has to show the type parameters, or the source names them: `(Ok [I S] 1)`.
- **Comments:** `;` starts a comment and a line feed ends it. A carriage return is allowed only before a line feed, and `\r` in a text stands for one. Behind code on a line, a comment needs a blank before its `;`, and it may not start with a bracket or with what looks like code of that form: in a `.bfc` a declaration or a clause such as `post`, in the prefix form also a statement or an expression. In an open list of `packed` or `bitstruct` it may not look like a field. Such a comment is refused, because the code in it would be lost.
- **Parametric Generics:** `fn swap [A B] (A B) -> (* B A) = (tup $1 $0)` monomorphizes with zero runtime boxing overhead and prefix type inference.
- **Total Collection Combinators:** `(range start count)`, `(map xs @fn ...env)`, `(filter xs @pred ...env)`, and `(fold xs init @step ...env)` synthesize structural-induction-proven loop nodes. After the largest number `range` goes on at the smallest. The step of `(foldi xs init @step ...env)` gets `(acc position element ...env)` and has to use both the position and the element. `map`, `filter`, `fold`, `foldi` and `scan` take a list or `Bytes`, whose elements are integers from 0 to 255. A step, and an arm of `cata`, has to be without effects (`E_EFFECT`): write a loop with effects as a function that calls itself.
- **Bytes and text:** `(bytes_to_str b)` returns `(+ unit S)`: the text when `b` is valid UTF-8, else none. It refuses truncated and overlong forms and surrogates. `(str_slice s lo hi)` counts bytes and returns none when an end would split a character. `Bytes` never becomes `S` without this check, so keep the result of an arbitrary byte transform in `Bytes`. `(str_to_bytes s)` is always safe.
- **Total Arithmetic, Wide Fixed-Point, & Formatting Intrinsics:** `(sadd a b)`, `(ssub a b)`, `(smul a b)`, `(sdiv_or a b fb)`, `(smod_or a b fb)`, `(clamp x lo hi)`, wide fixed-point `(mul_shr a b k)` / `(mul_shr_q12 a b)` ($1 \le k \le 30$, the exact product shifted right, saturated where it doesn't fit), `(i64_to_str x)` (19-digit structural fold covering `0`, negatives, `i64::MAX`, and `i64::MIN`), and `(u8_list_to_bytes xs)` (256-byte LUT binary byte-buffer packer, which keeps the low 8 bits of each number) all earn deductive `Proven` certificates under `baifai build-total`.

### Integer kernels

`fn f 4:expr` expands to `fn f(I I I I)->I:expr`. Any single digit from 0 through 8 gives that many signed 64-bit inputs and one signed 64-bit result. Ordinary signatures remain available.

`(bits word offset width)` extracts an unsigned field with a logical right shift and mask. `(putbits word offset width value)` replaces only that field with the low bits of value, so a computed value that doesn't fit loses its high bits without a word. Such a literal is refused. The offset and width are integer literals. The field must fit in 64 bits and must be nonempty. Both forms expand to existing v2 instructions. A full-width result retains the signed i64 bit pattern.

### Packed records and transactions

```text
packed Job(code u8 pending B delta i7)
fn dispatch(Job I I)->Job:(txn Job $0 (field Job pending $0) code $1 pending false delta $2)
adt Outcome = Committed | Guard | Field(I)
fn explain(Job I I)->(* B Job Outcome):
  (txn_reason Job $0 (field Job pending $0) code $1 pending false delta $2)

packed Pair(lo u8 hi u8)
fn cas 4:(cas Pair $0 $1 $2 $3)
```

`packed` gives an i64 a named structural layout. Fields occupy consecutive bits from least to most significant in declaration order. Use `B` for one boolean bit, `u1` through `u63` for unsigned integers, or `i1` through `i64` for signed two’s-complement integers. `bitstruct Name((field offset width) ...)` puts the fields at bits of your choice instead: 1 to 63 bits without a sign, or `(field offset width i)` with a sign and up to 64 bits, or `(field offset 1 B)`. They may not overlap. The layout must be nonempty, fit in 64 bits and have unique names. The layout name is an i64 type alias, so callers can pass raw words and explicitly reinterpret them with another layout.

- `(field Layout name word)` returns a boolean or a zero- or sign-extended i64.
- `(txn Layout word guard name value ...)` computes one new word. The guard must be boolean. Give each updated field once and use its declared type. All updates commit together if the guard holds and every value fits. Otherwise the result is the original word. Untouched fields and unused bits always survive. Start with zero to construct a record.
- `(txn_result Layout word guard name value ...)` returns `(* B Layout)` with the commit flag and the resulting word. This distinguishes a successful no-op from rejection.
- `(txn_reason Layout word guard name value ...)` adds a third result of type `(+ () () I)`. The `Outcome` declaration above names its variants. A successful update returns `Committed`. A false guard always returns `Guard`. Otherwise `Field(offset)` identifies the first out-of-range dynamic value in update order, by the field’s zero-based bit offset in the layout. For `Job`, code starts at 0 and delta at 9. Either rejection returns the original word.
- `(cas Layout word index expected replacement)` works on layouts with identically typed fields, side by side from bit 0 in the order they are declared. It updates the zero-based field only if its current value equals the expected value. A computed index that no field has, a mismatch and an out-of-range dynamic replacement return the original word.

Wrong types, repeated or unknown fields and out-of-range literals, also the index and the expected value of `cas`, fail during compact lowering. The BAIFAI guest compiles these forms after expansion into existing v2 operations. Arguments evaluate eagerly, even on a false guard. The transaction covers only the returned immutable word. Calls, traps and I/O in argument expressions retain their usual behavior. Shared-memory synchronization and durable storage require separate mechanisms. See [the executable example](../examples/packed.bfc) for rollback and byte replacement.

### Wrapping counters

`(newer candidate reference width)` compares the low bits of two i64 counters. The width must be an integer literal from 1 through 64. The result is true exactly when the forward distance modulo 2^width is positive and less than half a turn. Equal counters and exact half-turns both return false. For seven bits, 0 follows 127, while 64 and 0 are ambiguous in both directions. The [OS journal](../os/kernel.bfc) keeps the first valid record on a tie or an ambiguous comparison. The [recovery tests](../evolution/recovery.bfc) check every seven-bit pair.

### Checked dispatch and lookup

```text
fn allowed(S)->B:(case $0 (("GET" "HEAD") true) (_ false))
fn read({S I} S)->I:(get_or $0 $1 -1)
```

`case` evaluates its selector once. Supply one or more unique string or i64 literals of the selector’s type and finish with a mandatory `(_ fallback)`. Exactly one result expression runs. Numeric spellings of the same key count as duplicates. All arms must produce the same type.

To share one result, group at least two keys in parentheses. Groups can appear alongside individual keys. Keys must be unique across the entire table. Nested groups, mixed types and grouped defaults are errors. Compound result expressions compile once per arm, even in nested tables.

For the standalone Beacon subset, `baifai schema` publishes `beacon_operator_contexts` from the [operator table](../native/standalone/operators.json). Each entry lists the declaration kinds that permit that operator. `@` denotes a call to an earlier function. Both `fn` and `test` permit `case`, while only `test` permits `assert`.

`get_or` accepts a map and a key, or a list and an i64 index. Its last expression runs only for a missing key or an out-of-range index and must return the collection's value type. Both forms lower to v2 control flow before guest compilation. The scalar proof models each string or byte equality as an independent boolean, so it must cover both outcomes. It cannot infer that two comparisons of the same strings agree.

### Arity-prefix Polish wire (`!bf2p`) and multi-target `bindgen`

Modules starting with `!bf2p <module_name>` use fixed-arity prefix tokens so agents never need to balance nested closing parentheses across large files:

- `!use "dep.bf"`: links exported functions from an already verified `.bf` binary while preserving its content-addressed `NodeId`s. It starts a line of its own, anywhere in the file, and is allowed in `.bfc` as well. The binary holds no names of types and fields: they are read in the `.bfp` source beside it. If that source doesn't build or gives another program id, the `!use` is refused. A type comes into scope if the program names it or uses a function that takes or gives it; behind `!use "dep.bf" *` a variant names its type too. Two different types of one name are refused. Functions that call each other come in together if one of them is linked. Those that no `!use` names can't be called in the file; in the new module they keep their names, or get the next free one, such as `odd_2`.
- `!rec Name(field:Type ...)` declares a named product. Read a field with `$0.field`, `(.field x)` or `(getf Name field x)` and replace fields with `(upd x field value ...)`, whose values are computed in the order in which they are written. The type of the value decides the place of a field. If it isn't known, `E_TYPE_FIELD_UNKNOWN` asks for `getf`. A value in `mk` or `upd` that has another type than its field is `E_TYPE`, and so is a value that isn't made like the record that `getf`, `upd` or `.Record.field` names for it. A record with one field is represented by that field.
- `!tbl Name(key:I -> field:Type ...) [ rows ]` declares a total lookup table, whose last row `_ ...` is for every key that has no row. A cell is one word: a number, a text or a name. `!fsm Name [A B] [ (A 1 -> B) ]` declares checked transitions between states, with events from 0 to 1023. The states are names, separated by blanks, and `(@Name.A)` gives the number of one, an `I` counted from 0. `(@Name.step state event)` gives `(true next)`, or `(false state)` if there is no such transition, event or state.
- `!codec Name(field:u8 other:i16 ...)` synthesizes total fixed-width binary encoders and decoders. `enc` writes the fields in their order, with nothing between them and each with its lowest byte first, and keeps the low bytes of a number that doesn't fit its field.
- Without parentheses an operator takes a fixed number of values, and in parentheses any number that `.bfc` allows. Each value can again be an operator without parentheses. Forms such as `(list T ...)`, `(fold xs start @step)`, `(case x ...)` and `(mk Name ...)` always need them, and the message names the form. A value that would be thrown away is `E_DISCARD`; `%_ = VALUE` drops one on purpose.

An error in a `.bfc` file has the line and column that it has in the file, whether or not the file imports others. Columns count characters, not bytes. The declarations of a file with other lines that start with `!` are translated first. An error that is found only after that names the line where its declaration starts: `line 6: in this declaration: ...`.

Every `!bf2p` module lowers to canonical `.bf` v2 SSA, compiles through the self-hosted BAIFAI guest compiler, and can be exported via `baifai bindgen --targets js,c11,go,wgsl` or `baifai app-build`. `js` writes a JavaScript module with its TypeScript declarations. `bindgen` writes no WebAssembly. `c` is another name for `c11`.

A generated file gives the answers of `run` and stops where `run` stops: JavaScript throws an error, Go panics, and C writes to standard error and ends the program, each with the reason, such as `division by zero`. The same happens when a function of the file is given a value that is not of its declared type, such as a number that does not fit in 64 bits, a text for a number, or a map whose keys do not ascend. Define `KTR_ON_STOP(why)` to do something else with the reason. C takes its memory from an arena of 64 MiB, so call `ktr_arena_reset()` between calls or compile with a larger `KTR_ARENA_BYTES`. WGSL has no way to stop. There a function sets `ktr_stopped`, and the head of the file says what each number means.

The reply names what differs from the module:

- `left_out`: the functions that a target cannot hold. A shader has no recursion and no types but `U`, `B` and `I`.
- `renamed`: the functions that got another name in a file, because two would have had the same one or the file needs the name itself.

`bindgen` refuses a module with effects or holes. The first words of a file say whether the module is marked total-proven.

`app-build FILE OUT` builds an app into the folder OUT: the modules, the generated files under `gen/`, and the page. It also builds each module that a file names as `!use "NAME.bf"` if the source `NAME.bfp` lies beside that file and `--link` doesn't name the module. Any other module has to be built already and is found as by `build-total`: beside the file, in the current folder, or with `--link`. A link that no source of the app needs is refused. The app itself can have no effect, not even in a test (`E_BINDGEN_IMPURE`). If anything is refused, nothing is written.

`app-build` and the target `app4k` also write `App4K.html`, a page that shows an app. If `app_title` only returns a constant text, that is the title of the page. It needs these functions, and a test is not a function:

- `app_title()->S`, `app_ui_css()->S`, `app_vertex_shader()->S` and `app_fragment_shader()->S`
- `app_default_resolution()->(* I I)`: width and height
- `app_key_scene_count()->I`
- `app_key_scene_preset(I)->(* S S ..)`: name and caption of a scene, counted from 0. If there are nine values or more, the 4th to 7th and the 9th are each an `I` and move the camera when the scene is chosen. The 4th to 6th, in 1/4096, are a point `x y z`: the camera goes to `x`, `y + 1.7` (at least 1.2) and `z + 6`, or stays where it is if all three are 0. The shader gets this place as `uCamPos`. The 7th is a turn in 1/1000 radian, which only says where the keys W, A, S and D lead. The 9th is an angle of view in degrees, which the page limits to 35 to 100 and doesn't use yet.
