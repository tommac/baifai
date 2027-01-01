# How to read and write BAIFAI code

BAIFAI 2.3.0 compact syntax (`.bfc`). Start with the sections through Repetition.

`baifai schema --guide first --source > f.bfc` gives compilable source. Add `--json` for `profile`, `format`, `source`. Bare `first` includes a trailing trial hint.

`make guide` proves and tests full `bfc` and `bfp` examples, checks `refuse` codes and runs `tested` blocks without proof.

This guide is also [a web page](https://baifai.dev/docs/guide/) and [plain text](https://baifai.dev/docs/guide.txt).

## Write for the machine

Optimize for agent edits. Specify tests, limits and requirements. [Report](https://github.com/tommac/baifai/issues) needless manual steps when authorized.

## The language in one minute

- Programs contain declarations. Expressions are numbers, names or `(operator argument ...)`. No infix, statements, mutation, classes, exceptions, null or floats.
- Use `$0`, `$1`, … for parameters and `let` for local names.
- Use `(@area 3 4)` for module calls and `(sadd 1 2)` for built-ins. Reserve built-in names.
- Every value is immutable. `list_push` and `map_put` return a new value.
- Use `loop`, `fold`, `map`, `filter` or recursion with a decreasing measure.
- Handle missing values and failures with sum types and `match`.
- Include tests. Prove termination and safety across permitted inputs, including overflow and division checks.

```bfc
!bf2 invoice
; A semicolon starts a comment, a line feed ends it.
type Line = (* S I I)                     ; name, quantity, price in cents

fn line_total(Line)->I:(smul (.1 $0) (.2 $0))
fn add_line(I Line)->I:(sadd $0 (@line_total $1))
fn total([Line])->I:(fold $0 0 @add_line)
fn describe([Line])->S:
  (let ((n (list_len $0))
        (cents (@total $0)))
    (str_concat (i64_to_str n) (str_concat " lines, " (i64_to_str cents))))

test totals:(do
  (assert (== (@total (list_new Line)) 0))
  (assert (== (@total (list Line (tup "pen" 3 120) (tup "ink" 1 550))) 910))
  (assert (== (@describe (list Line (tup "pen" 3 120))) "1 lines, 360")))
```

## Build, prove and run

```sh
baifai build-total invoice.bfc invoice.bf --json   # compile, prove every function, run the tests
baifai run invoice.bf --json                       # run the tests
```

On Apple silicon or Linux x86-64, unpack `baifai/bin/baifai` with

```sh
curl -fsSL "https://github.com/tommac/baifai/releases/latest/download/baifai-$(uname -sm | tr ' ' -).tar.gz" | tar xz
```

On Apple silicon, `make start && make rebuild` builds `target/cli/baifai` from source.

- Check `"success":true`. On failure inspect `diagnostics` for `code`, `message` and any `counterexample`. Use `--full` for `omitted` details.
- If `build-total` lacks a proof, `baifai assemble FILE.bfc FILE.bf --json` and `run` give test evidence only. Label it *tested*.
- Check each failed test’s `diagnostic` under `tests` even with empty `diagnostics`. `E_RESOURCE` indicates insufficient steps, call depth or memory.
- Inspect `unread` parameters like `fee.$1`, `replaced` imports overridden locally and `uncalled` generics omitted from the module and unchecked.
- `run` executes `test` declarations. Printing needs `--allow-io`. Mock files, clock, randomness and network.
- `build-total` grants no permissions. Mock effects in `not_run` tests or use `run --allow-io` for print-only tests.
- `run` defaults to 100,000 steps and depth 1,000 per test (`--max-steps N`, `--max-depth N`). `build-total` fixes these at 10,000,000 and 1,000.
- `baifai faults FILE.bf --json` plants faults one by one and lists those that your tests miss.
- `baifai part FILE.bfc NAME` shows a function, its dependencies and callers. `baifai put FILE.bfc` takes it back from stdin.
- `baifai guide FILE.bfc [NAME ...]` selects guidance for a file or functions. `baifai guide WORD` looks up an operator. `baifai guide short` gives a runnable `.b` example offline.

## Declarations: functions, types and tests

| Form | Meaning |
|---|---|
| `!bf2 name` or `module name` | Header. Put it first. |
| `fn name(T0 T1)->R:body` | Function. `=` works like `:`, also without blanks. Without `->R` it returns `U`. |
| `fn name 2:body` | Short for `(I I)->I`. Any digit from 0 to 8. |
| `fn name[A B](A B)->A:body` | Generic. `'0` and `'1` in the types do the same without the list of names. |
| `type Name = T` | Another name for a type. |
| `type Name = I 0..99` | A number with limits (see "Exact numbers"). |
| `sealed Name = T by f` | A type whose values only `@f` makes. |
| `message Name (field T) ...` | A JSON record (see "Messages"). |
| `op name(T)->R ! P` | Done by a machine (see "Operations"). |
| `packed Name(field u8 flag B)` | Bit fields of one word, from the lowest bit up. |
| `bitstruct Name((field lo width) ...)` | Bit fields at places you choose. |
| `test name:body` | Test without parameters. |
| `alias other = @name` | Second name for users of the module. Inside it call `@name`. |

Declare 2 to 255 variants. For generics like `Reply<S>`, specify type arguments unless inferred from return or payload, e.g. `(Done [S] "a" 1)`, `(Wait [S])`. Avoid operator names. With two variants, put `None` or `Err` first and `Some` or `Ok` second. `?` returns the first early.

```text
adt Shape = Circle(I) | Rect(I I) | Dot
adt Reply [T] = Wait | Done(T I)
```

Between the types and the body, in this order of use:

```text
fn name(T0 T1)->R eff(io.out fs.read) ~ MEASURE ? PRECONDITION ! POSTCONDITION : body
```

- `eff(...)` lists the effects of the function and of all it calls (see "Effects").
- `~` is the measure of a recursive function (see "Repetition"). `?` is what callers must guarantee, `!` what the function guarantees, where `$ret` or `$r` is the result (see "Arithmetic and proofs").

The order in the file doesn't matter. Each name is defined once and each part of a declaration stands once. There is no overloading and no default argument.

## Types and literals

| Type | Also written | Literal or constructor |
|---|---|---|
| `U` | `()`, `unit` | `()` |
| `B` | `b`, `bool` | `true` `false` |
| `I` | `i`, `i64` | `42` `-7` `1_000_000` `0xff` `0b1010`, always signed 64-bit |
| `S` | `str` | `"text"` with `\n \r \t \\ \" \0` and no other escapes. UTF-8. |
| `Bytes` | `y`, `Y`, `bytes` | `b"48690a"`, always hexadecimal digits |
| `[T]` | `L<T>` | `(list T a b c)`, `(list_new T)` |
| `{K V}` | `M<K,V>` | `(map_new K V)`, then `map_put` |
| `(* A B)` | `P<A,B>` | `(tup a b)`; read a part with `(.0 t)`, `(.1 t)` |
| `(+ A B)` | `S<A,B>` | `(inj 0 (+ A B) a)`, or `ok`, `err`, `some`, `none` |
| `O<T>` | `(+ () T)` | `(some x)`, `none` |
| `R<E,T>` | `(+ E T)` | `(ok x)`, `(err e)`. The error type comes first. |
| `BigInt`: no limit, see "Bits" | `bi` | `(bi 5)` |

Types are structural: two types with the same structure are the same type, whatever they are called. Inside `<...>` write commas, no spaces and no brackets: an optional list is `(+ () [I])`, not `O<[I]>`, and a list or an error text is `(+ S [I])`, built with `(ok (+ S [I]) xs)`. `==` and `!=` compare whole values of any type, also lists, maps, tuples and sums. `<`, `<=`, `>` and `>=` take only `I`.

`(ok x)`, `(err e)`, `(some x)` and `none` without a type build the *return type of the function they stand in*. In a test or for another type name it: `(ok R<S,I> 3)`, `(none O<I>)`.

```bfc
!bf2 values
fn swap[A B]((* A B))->(* B A):(tup (.1 $0) (.0 $0))
fn first_or(['0] '0)->'0:(get_or $0 0 $1)
fn parse(S)->R<S,I>:
  (case $0
    ("one" (ok 1))
    (("two" "pair") (ok 2))
    (_ (err (str_concat "not a number: " $0))))

test literals:(do
  (assert (== 0xff 255))
  (assert (== (@swap (tup 1 "a")) (tup "a" 1)))
  (assert (== (@first_or (list_new S) "none") "none"))
  (assert (== (@parse "pair") (ok R<S,I> 2)))
  (assert (== (@parse "x") (err R<S,I> "not a number: x")))
  (assert (== (list I 1 2) (list_push (list I 1) 2))))
```

## Sealed types: values from a maker

`type Au = (* I I)` is a name: every pair of numbers is an `Au`. With `sealed` a value of the type has to come from a maker, so a function that takes one knows that the maker has checked it:

```bfc
!bf2 ports
sealed Port = I by port
fn port(I)->O<Port>:(if (& (> $0 0) (< $0 65536)) (some $0) none)
fn host(S Port)->S:(str_concat $0 (str_concat ":" (i64_to_str $1)))
fn go(S I)->S:(match (@port $1) ((_) "no port") ((p) (@host $0 p)))
```

`(@host $0 $1)` in `go` is refused (`E_SEALED`), and so is a list, an option or a variant with such a number in it. `by (f g)` names several makers, functions of the same module without type parameters. In them a plain value becomes sealed where the result says so, everywhere else a `Port` can only be passed on. Everybody reads it as the `I` that it is, but `(sadd p 1)` is an `I` again. Two sealed types with the same inside are two types, as for metres and seconds. The program is the same as with `type`: nothing is checked while it runs, and a value from outside, as in `run --call`, is taken as it is. `!use` brings the type along with the functions that name it: don't declare it again. Change such a module in its source: a patch and a printed module no longer say what is sealed.

## Exact numbers: overflow and ranges

`sadd` and `smul` give a wrong number without a word once the right one doesn't fit, and the gate takes them: such a program is proven and wrong. `(exact E)` gives `(some n)` if every step of E fits in an `I`, and `none` if one doesn't or divides by zero. `(exact E ERR)` gives `(ok n)` or `(err ERR)` instead, so `?` passes it on:

```bfc
!bf2 exact_numbers
adt Bad = TooBig | NoRate(I)
type Place = I 0..1099511627776

fn cross(I I I I)->O<I>:(exact (- (* $0 $3) (* $1 $2)))
fn price(I I I)->R<Bad,I>:(let ((net (exact (* $0 $1) TooBig)?) (share (exact (/ net $2) (NoRate $2))?)) (exact (+ net share) TooBig))
fn total([I])->O<I>:(loop (x $0) ((s 0)) (next (exact (+ s x))?) (some s))
fn after(Place I)->I ? (& (>= $1 0) (<= $1 4096)):(+ $0 $1)
fn read(I)->O<I>:(match (@Place.of $0) ((none) none) ((some p) (some (@after p 8))))

test t:(do
  (assert (== (@cross 1 2 3 4) (some O<I> -2)))
  (assert (== (@cross 4000000000 3900000000 3000000000 3000000000) (none O<I>)))
  (assert (== (@price 5 4 0) (err R<Bad,I> (NoRate 0))))
  (assert (== (@total (list I 9223372036854775807 1)) (none O<I>)))
  (assert (== (exact (neg (- 0 5))) (some O<I> 5)))
  (assert (== (mul_shr 6144 8192 12) (mul_shr_q12 6144 8192)))
  (assert (== (sadd 9223372036854775807 1) 9223372036854775807))
  (assert (== (w- 1 (w* 2 3)) -5))
  (assert (== (@read 4) (some O<I> 12)))
  (assert (== (@read -1) (none O<I>))))
```

- Inside E, `+ - * / %` and `neg` are exact, also nested. Anything else in it is an ordinary value, an `I` or an `O<I>`: with `none` the whole is `none`. Each step has to fit: `(exact (- (* a b) c))` is `none` if `(* a b)` doesn't fit, even where the difference would. ERR is only computed when it is needed. The gate never asks for a precondition.
- `type Place = I LO..HI` is an `I` with a promise: a function requires it of each `Place` among its parameters, also in a tuple, an option or a variant, and promises it for its result. So `+` on places needs no test, and a caller who may be outside is refused. It is the same program as with the contracts written out. `(@Place.of n)` gives `O<Place>`. Inside a function a number has no range until it is passed on or returned.
- No contract can speak about each element, so a `Place` in a list, a map or a type that contains itself is refused (`E_RANGE`): store an `I` and use `@Place.of` on what you take out. `sealed Port = I 1..65535 by port` has both, a range and a maker.

## Messages: JSON from outside

A `message` says once what a JSON text has to be. `(decode Grant x)` takes an `S` or `Bytes` and gives `R<S,Grant>`; `(encode Grant v)` gives the text. A member that isn't declared, that stands twice, that is missing, or that has another type or size is an error, and the error names it. So nothing that a caller wrote is ever skipped:

```bfc
!bf2 messages
message Grant (who S 1..64) (path S) (until O<I>) (mode ("read" "write") = "read")
message Act by op (Mint "mint" (grant Grant) (uses I 1..100)) (Keys "keys") (Drop (ids [I] 1..8))

fn who(Bytes)->S:(match (decode Grant $0) ((e) (str_concat "refused: " e)) ((g) (.0 g)))
fn act(S)->R<S,I>:
  (match (decode Act $0)?
    ((Mint grant uses) (ok uses))
    ((Keys) (ok 0))
    ((Drop ids) (ok (list_len ids))))

test t:(do
  (assert (== (@who (str_to_bytes "{\"who\":\"ann\",\"path\":\"/a\"}")) "ann"))
  (assert (== (@who (str_to_bytes "{\"who\":\"ann\",\"path\":\"/a\",\"prefix\":1}")) "refused: prefix: unknown"))
  (assert (== (@act "{\"op\":\"Drop\",\"ids\":[4,5]}") (ok R<S,I> 2)))
  (assert (== (@act "{\"op\":\"keys\",\"uses\":1}") (err R<S,I> "uses: unknown")))
  (assert (== (@act "{\"op\":\"Drop\",\"ids\":[4,5.5]}") (err R<S,I> "ids.1: expected a whole number")))
  (assert (== (encode Grant (tup "ann" "/a" (none O<I>) "read")) "{\"who\":\"ann\",\"path\":\"/a\",\"mode\":\"read\"}")))
```

- A field is `(NAME TYPE)`, `(NAME TYPE LO..HI)` or either of them with `= VALUE` at the end, which is used where the member is missing. Put a name that is no word in quotes: `("content-type" S)`. Types are `S`, `I`, `B`, `O<T>`, `[T]`, `{S T}`, words such as `("low" "high")`, which are an `S`, other messages, and names that `type` gives to these. Limits count the bytes of a text and the items of a list.
- A member of type `O<T>` may be missing or `null`. Everywhere else `null` is an error. Numbers are whole: `1.0` and `1e3` are errors.
- `message Grant ...` declares `type Grant`, a tuple of the fields in their order. `message Act by op ...` declares `adt Act`: the member `op` says which kind it is, by the word behind its name or the name itself, and each kind has only its own fields.
- A field of a type with a range, `(n Place)`, keeps its promise: `(@after (.0 m) 8)` needs no test. `encode` doesn't check limits.
- The readers are ordinary functions made from the declaration. The strict gate proves that they end and don't trap on any bytes.

## Operations: what only a machine does

A register, an instruction or a linked function has no body in BAIFAI. Don't invent one, because the prover believes it. Declare what is promised:

```text
!bf2 queue
op nvme.depth(I)->I ! (& (>= $ret 1) (<= $ret 1024))
op nvme.status(I)->I eff(rand)
fn slot(I I)->I ! (& (>= $ret 0) (< $ret 1024)):(% (clamp $1 0 1000000) (@nvme.depth $0))
```

- A proof uses the types, `?` and `!` of an `op` and nothing else. Without `eff(...)` it also uses that the same arguments give the same result. Where two calls can differ, as for a register, write `eff(rand)`.
- The reply names each `op` of the module and of its imports under `assumed`, and `total_proven` is `false`: the proofs hold if the machine keeps these promises. `--require-proven` and pinned edits refuse a module with an `op`.
- Promise only what the manual of the machine says. A promise that no result can keep is refused (`E_OP`) where the prover sees it, because everything would follow from it.
- A test that reaches an `op` fails (`E_OP_REACHED`). Give its result to another function as an argument and test that one.
- `native` has no code for an `op` and refuses the module. A compiler for that machine has to put its instructions there.

## Expressions

| Form | Meaning |
|---|---|
| `(let ((a e1) (b e2)) body)` | Names, in order: `e2` can use `a`. Mind the double parenthesis. |
| `(if c a b)` | Always three arguments. Only the chosen branch runs. Effect proofs may share identical empty branches of a literal condition after checking the original path budget. |
| `(sel c a b)` | The same choice, but both values are computed. |
| `(case x (1 a) ((2 3) b) (_ c))` | Choice by integer or string literals. The last arm must be `_`. |
| `(match x (pattern body) ...)` | One arm for every variant of a sum. |
| `(do e1 e2 e3)` | Evaluates all and returns the last. The others must be `U`, as `emit` and `assert` are: a value that would get lost is refused. To drop one on purpose write `(let ((_ e)) ...)`. |
| `(@g x)?` | If the result is the first variant (error or none), return it from this function now. Otherwise the value. `(try (@g x))` is the same. |

**Pipeline.** `(|> x (f a) g)` means `(g (f x a))`: each step gets the value so far as its first argument.

**Match.** Name each `adt` variant in any order. Options use `none` and `(some v)`, results `(err e)` and `(ok v)`. Other sums require positional arms in order. `((_) ...)` ignores, `((v) ...)` binds, `((a b) ...)` unpacks a tuple. No nesting, literals or default. Unknown capitalized names and near matches like `north` fail. Qualify shared variants (`Dir::North`) in constructors and ambiguous patterns.

```bfc
!bf2 choose
adt Shape = Circle(I) | Rect(I I) | Dot

fn area(Shape)->I:
  (match $0
    ((Rect w h) (smul w h))
    ((Circle r) (smul 3 (smul r r)))
    (Dot 0))

; list_get returns O<I>: arm one is "nothing there", arm two has the value.
fn third([I])->I:(match (list_get $0 2) ((_) -1) ((v) v))
fn fourth([I])->I:(match (list_get $0 3) ((some v) v) (none -1))     ; the same with words

fn half(I)->R<S,I>:(if (== (band $0 1) 0) (ok (>> $0 1)) (err "odd"))
fn quarter(I)->R<S,I>:(let ((h (@half $0)?)) (@half h))

test chosen:(do
  (assert (== (@area (Rect 3 4)) 12))
  (assert (== (@area Dot) 0))
  (assert (== (@third (list I 7 8 9)) 9))
  (assert (== (@third (list I 7)) -1))
  (assert (== (@fourth (list I 7 8 9 10)) 10))
  (assert (== (@quarter 12) (ok R<S,I> 3)))
  (assert (== (@quarter 6) (err R<S,I> "odd"))))
```

```bfc
!bf2 generic_variants
adt Reply [T] = Wait | Done(T I)
fn answer(I)->Reply<S>:(if (== $0 0) (Wait [S]) (Done [S] "abc" $0))
fn size(Reply<S>)->I:(match $0 (Wait 0) ((Done text extra) (sadd (str_len text) extra)))
test sizes:(do (assert (== (@size (@answer 4)) 7)) (assert (== (@answer 0) (Wait [S]))))
```

**`&` and `|` don't short-circuit.** They compute all their arguments, and so do `sel` and every function call. Guard a risky expression with `if`, `match` or a checked operator.

```bfc refuse E_DIV_ZERO
!bf2 eager
fn bad(I)->B:(& (!= $0 0) (> (/ 100 $0) 3))
```

```bfc
!bf2 guarded
fn good(I)->B:(if (== $0 0) false (> (sdiv_or 100 $0 0) 3))
fn larger(I I)->I:(sel (> $0 $1) $0 $1)     ; both values are harmless here
test guarded:(do
  (assert (== (@good 0) false))
  (assert (== (@good 20) true))
  (assert (== (@larger 3 8) 8)))
```

## Repetition: loops, folds and recursion

Prefer combinators. `xs` takes a list or `Bytes` (elements 0 to 255, `map` and `filter` return lists). Convert text with `(str_to_bytes s)`. Pass a named module function, no closures. It receives the accumulator for `fold` or `scan`, then the element and any extra arguments.

| Form | Result |
|---|---|
| `(range start count)` | `count` integers from `start`. **The second argument is a count, not an end.** Zero, or a computed number below it, gives an empty list. After the largest number it goes on at the smallest. |
| `(map xs @f extra ...)` | `(@f x extra ...)` for each |
| `(filter xs @p extra ...)` | the elements for which `@p` is true |
| `(fold xs init @f extra ...)` | `acc = (@f acc x extra ...)`, from the left |
| `(foldi xs init @f extra ...)` | the same with the position `i`, from 0: `acc = (@f acc i x extra ...)`. `@f` must use both `i` and `x`. |
| `(scan xs init @f extra ...)` | all the accumulators of that fold, without `init` |
| `(tabulate n @f extra ...)` | `(@f 0)` to `(@f n-1)` |

```bfc
!bf2 loops
fn square(I)->I:(smul $0 $0)
fn above(I I)->B:(> $0 $1)
fn plus(I I)->I:(sadd $0 $1)
fn upper(I)->I:(if (& (>= $0 97) (<= $0 122)) (w- $0 32) $0)
; The sum of the elements at even positions.
fn at_even(I I I)->I:(if (== (band $1 1) 0) (sadd $0 $2) $0)
fn evens([I])->I:(foldi $0 0 @at_even)

test combinators:(do
  (assert (== (range 5 3) (list I 5 6 7)))
  (assert (== (map (range 1 3) @square) (list I 1 4 9)))
  (assert (== (filter (range 0 5) @above 2) (list I 3 4)))
  (assert (== (scan (range 1 4) 0 @plus) (list I 1 3 6 10)))
  (assert (== (tabulate 4 @square) (list I 0 1 4 9)))
  (assert (== (|> (range 1 3) (map @square) (fold 0 @plus)) 14))
  (assert (== (fold b"01ff" 0 @plus) 256))
  (assert (== (|> "aZ9" (str_to_bytes) (map @upper) (u8_list_to_bytes)) (str_to_bytes "AZ9")))
  (assert (== (@evens (list I 10 20 30)) 40)))
```

A combinator needs a function without effects, not an operator: `(fold xs 0 @plus)` with a function `plus`, never `(fold xs 0 sadd)`. A fold can't stop early. A `loop` can.

**Loops.** `(loop (i FROM TO) BODY END)` runs while `i < TO`. `(loop (x xs) BODY END)` runs over a list or `Bytes`, and `(x xs i)` names the position too. Write the body in place: it sees all names around it, and `?` returns from the function.

- Each path through BODY ends in `(next)`, which goes on, or in a value, which ends the loop with it. Without a position left, the loop gives END.
- Carry values with a list of first values before BODY: `(loop (x xs) ((sum 0) (n 0)) … (next (sadd sum x) (+ n 1)) …)`. `next` takes the new ones in this order. END sees them and `i`.
- `(i FROM TO STEP)` takes a constant step. A negative one runs down while `i > TO`: `(i (- n 1) -1 -1)`.
- `(next_at P …)` goes on at position `P`, which must lie ahead.
- `next` must be the last thing on its path. END of an inner loop is such a place, so `next` there goes on with the outer loop.

A loop needs no measure, and the prover knows `FROM <= i < TO` in BODY, so `i` is a safe index without a check. About carried values it knows only what a test in BODY says. A loop or fold uses no call depth.

```bfc
!bf2 early
fn digit(I)->B:(& (>= $0 48) (<= $0 57))
fn index_of([I] I)->I ! (< $ret (list_len $0)):(loop (x $0 i) (if (== x $1) i (next)) -1)
fn number(Bytes)->R<S,I>:
  (loop (c $0) ((n 0))
    (if (@digit c) (next (sadd (smul n 10) (- c 48))) (err "not a digit"))
    (ok n))
fn sorted([I])->B:
  (loop (i 1 (list_len $0)) (if (> (get_or $0 (- i 1) 0) (get_or $0 i 0)) false (next)) true)
; The characters without those after a backslash.
fn plain(Bytes)->I:(loop (c $0 i) ((n 0)) (if (== c 92) (next_at (sadd i 2) n) (next (sadd n 1))) n)
fn pairs([I] I)->I:
  (loop (a $0 i) ((n 0))
    (loop (j (+ i 1) (list_len $0)) ((m n)) (next (if (== (sadd a (get_or $0 j 0)) $1) (sadd m 1) m)) (next m))
    n)
test loops:(do
  (assert (== (@index_of (list I 4 5 6) 6) 2))
  (assert (== (@index_of (list I 4 5 6) 9) -1))
  (assert (== (match (@number (str_to_bytes "42")) ((_) -1) ((n) n)) 42))
  (assert (! (@sorted (list I 1 3 2))))
  (assert (== (@plain (str_to_bytes "a\\bc")) 2))
  (assert (== (@pairs (list I 1 2 3 4) 5) 2)))
```

```bfc refuse E_COMPACT_SYNTAX
!bf2 not_last
fn count([I])->I:(loop (x $0) ((n 0)) (+ 1 (next n)) n)
```

Keep a loop that several functions need, or whose proof takes long, in a function of its own.

**Recursion.** Use it for what calls itself more than once, such as trees. Only recursive functions (direct or mutual) take `~` and require it. Give a nonnegative `I` decreasing on each recursive call. Stop at the base. For list index `$1` use `(ssub (list_len $0) $1)`. For `/` by at least 2 use the dividend itself (`>>` differs). For `[$1,$2)` use `(ssub $2 $1)`, inclusive `(ssub (+ $2 1) $1)`. Capping can prevent decrease.

```bfc
!bf2 recursion
; The first position whose value is at least $3. The middle written this way can't overflow.
fn lower_in([I] I I I)->I ? (& (>= $1 0) (<= $2 (list_len $0))) ~ (ssub $2 $1):
  (if (>= $1 $2) $1
    (let ((m (+ $1 (/ (- $2 $1) 2))))
      (if (< (get_or $0 m 0) $3) (@lower_in $0 (+ m 1) $2 $3) (@lower_in $0 $1 m $3))))

; The remainder is smaller than the divisor, so the measure $1 shrinks.
fn gcd(I I)->I ~ $1 ? (& (>= $0 0) (>= $1 0)):(if (== $1 0) $0 (@gcd $1 (% $0 $1)))

test found:(do
  (assert (== (@lower_in (list I 2 4 6) 0 3 5) 2))
  (assert (== (@gcd 48 36) 12)))
```

```bfc refuse E_DIVERGE
!bf2 no_measure
fn count_down(I)->I:(if (<= $0 0) 0 (@count_down (- $0 1)))
```

```bfc refuse E_DEC_NOT_DECREASING
!bf2 measure_stands_still
fn length([I])->I ~ (list_len $0):(if (== (list_len $0) 0) 0 (sadd 1 (@length $0)))
```

The gate can't yet prove functions that call each other in a circle. A loop that really has no bound declares `eff(diverge)` instead of a measure, and so does everything that calls it. Such programs build with `assemble`:

```bfc tested
!bf2 not_proven
fn even(I)->B ~ $0 ? (>= $0 0):(if (<= $0 0) true (@odd (- $0 1)))
fn odd(I)->B ~ $0 ? (>= $0 0):(if (<= $0 0) false (@even (- $0 1)))
fn next_multiple(I I)->I eff(diverge):(if (== (smod_or $0 $1 0) 0) $0 (@next_multiple (sadd $0 1) $1))

test tested:(assert (@even 10))
test unbounded eff(diverge):(assert (== (@next_multiple 10 7) 14))
```

**Trees.** An `adt` can contain itself. Take it apart with `cata`, which works from the leaves up: in each arm the names of the recursive parts are already *results*. The second argument is the value for an empty tree and fixes the result type. An arm can read the parameters of the function, but not `$ret`, and it can't use `?` or call the function itself.

```bfc
!bf2 trees
adt Expr = Num(I) | Neg(Expr) | Add(Expr Expr)
fn eval(Expr I)->I:
  (cata $0 0
    ((Num n) (smul n $1))
    ((Neg a) (ssub 0 a))
    ((Add a b) (sadd a b)))
test scaled:(assert (== (@eval (Add (Num 4) (Neg (Num 1))) 10) 30))
```

A recursive `adt` can't be generic, and the recursion must be direct: `Node([Tree])` is refused. For such data keep the nodes in a list and refer to them by position.

## Arithmetic and proofs

| Operators | On overflow | Use when |
|---|---|---|
| `(exact (- (* a d) (* b c)))` | gives `none`, else `(some n)` | a wrong number is a wrong answer |
| `sadd` `ssub` `smul` | stay at the largest or smallest value, silently | that is right, or never reached |
| `+` `-` `*` `/` `%`, `(neg x)` or `(- x)` | stop the program (a trap) | the values are known to be small and you prove it |
| `w+` `w-` `w*` | wrap around | hashes, checksums, bit tricks |

- `(sdiv_or a b fallback)` and `(smod_or a b fallback)` return the fallback for division by zero and for the one quotient that overflows.
- Division rounds towards zero: `(/ -7 2)` is `-3` and `(% -7 2)` is `-1`. `>>` rounds down: `(>> -7 1)` is `-4`.
- `(clamp x lo hi)` limits a value, where a cut-off value is right.
- There are no floats. Use cents, thousandths or fixed point: `(mul_shr a b k)` is the exact `a*b` shifted right by `k`, a literal from 1 to 30. If that doesn't fit, it stops at the end, as `smul` does.

```bfc
!bf2 arithmetic
fn mean([I])->I:(sdiv_or (fold $0 0 @plus) (list_len $0) 0)
fn plus(I I)->I:(sadd $0 $1)
fn percent(I)->I ! (& (>= $ret 0) (<= $ret 100)):(clamp $0 0 100)
; + can't overflow here: the precondition bounds both arguments.
fn midpoint(I I)->I ? (& (>= $0 0) (<= $0 1000000) (>= $1 0) (<= $1 1000000)):(/ (+ $0 $1) 2)
fn middle_percent(I I)->I:(@midpoint (@percent $0) (@percent $1))

test numbers:(do
  (assert (== (@mean (list I 1 2 6)) 3))
  (assert (== (@mean (list_new I)) 0))
  (assert (== (w+ 9223372036854775807 1) -9223372036854775808))
  (assert (== (@middle_percent 40 500) 70)))
```

A bare `+` on arguments that can be anything is refused, with the input that breaks it:

```bfc refuse E_OVERFLOW
!bf2 unbounded
fn next(I)->I:(+ $0 1)
```

A caller has to meet the precondition, and the gate checks that it does:

```bfc refuse E_PRECONDITION
!bf2 unmet
fn root(I)->I ? (>= $0 0):$0
fn caller(I)->I:(@root $0)
```

A postcondition is a `B` over inputs and result, even a sum, as in `! (match $ret ((_) true) ((v) (>= v 0)))`. Without one the proof covers termination and safety only. Keep the tests.

The prover knows sums of several values and what the operations do: lengths after `list_push`, `str_concat` or `map`, what `map_put` and `list_set` leave, the range of a remainder, and that equal arguments give a pure call equal results. No length exceeds 2^62 - 1, so `(+ (list_len $0) 1)` needs no `sadd`. State the real requirement first:

```bfc
!bf2 stated
fn add([I] I)->[I] ! (& (== (list_len $ret) (+ (list_len $0) 1)) (== (list_get $ret (list_len $0)) (some O<I> $1))):(list_push $0 $1)
fn slot(I I)->I ? (& (>= $0 0) (> $1 0)) ! (& (>= $ret 0) (< $ret $1)):(% $0 $1)
fn seconds(I)->(* I I) ! (== (+ (* (.0 $ret) 60) (.1 $ret)) $0):(tup (/ $0 60) (% $0 60))
test three:(do (assert (== (@add (list I 1) 2) (list I 1 2))) (assert (== (@slot 7 5) 2)) (assert (== (@seconds 125) (tup 2 5))))
```

Don't make a postcondition true by testing the result and returning something else. That proves the test and accepts any mistake in the computation. A build names such functions: `only a test or limit of its own result keeps the postcondition of: f`.

**Contracts of a fold.** The step precondition must hold for `init` at position 0 and after every step. Only `Bytes` steps can constrain the element (0 to 255), and then cannot constrain the accumulator. A `foldi` step may use the position to bound a count.

```bfc
!bf2 counted
fn above(I I I I)->I ? (& (>= $0 0) (<= $0 $1)) ! (& (>= $ret 0) (<= $ret (sadd $1 1))):(if (> $2 $3) (sadd $0 1) $0)
fn count([I] I)->I ! (& (>= $ret 0) (<= $ret (list_len $0))):(foldi $0 0 @above $1)
test two:(assert (== (@count (list I 5 1 7) 3) 2))
```

**On `E_TOTAL_UNPROVEN` or slow proofs,** preserve required inputs and results. The prover tried fixes marked `proven with`. Check the behavior.

1. Where a test or precondition limits the operands, write `+ - * / %`, such as `(- n 2)` below: `sadd`, `ssub`, `smul`, `sdiv_or` and `clamp` expand into branches, and the prover follows a limited number of paths.
2. Move other arithmetic into helpers of one line, such as `fn plus(I I)->I:(sadd $0 $1)`. The gate accepts a function of any length at once if it has no arithmetic except `w+ w- w*` and bits, no contract, effect or recursion, and calls only proven functions without a precondition.
3. Where anything can arrive, use `exact`, or the saturating form if its limit is right.
4. For recursion, make the measure the work that remains, or use a `fold`.
5. Give a helper a postcondition if its caller relies on something about the result.

```bfc
!bf2 calculator
fn compute(S I I)->R<S,I>:
  (case $0
    ("+" (ok (sadd $1 $2)))
    ("-" (ok (ssub $1 $2)))
    ("/" (if (== $2 0) (err "division by zero") (ok (sdiv_or $1 $2 0))))
    (_ (err (str_concat "unknown operator " $0))))
fn keep([I] I [I])->[I]:(list_push $0 (get_or $2 $1 0))
fn take([I] I)->[I]:(fold (range 0 $1) (list_new I) @keep $0)
; Replaces the last two numbers of the stack by the result. With ssub in place of - the gate gives up.
fn apply([I] S)->(+ S [I]):
  (let ((n (list_len $0)))
    (if (< n 2)
      (err (str_concat "missing operand for " $1))
      (match (@compute $1 (get_or $0 (- n 2) 0) (get_or $0 (- n 1) 0))
        ((e) (err e))
        ((v) (ok (list_push (@take $0 (- n 2)) v))))))
test applied:(do
  (assert (== (@apply (list I 5 9 2) "-") (ok (+ S [I]) (list I 5 7))))
  (assert (== (@apply (list I 1 0) "/") (err (+ S [I]) "division by zero")))
  (assert (== (@apply (list I 1) "+") (err (+ S [I]) "missing operand for +"))))
```

## Effects: input, output and mocks

A function without `eff` is pure. One that has an effect, or calls a function that has it, must list it. Contracts and measures must be pure.

| Operator | Effect | Result |
|---|---|---|
| `(emit x)` | `io.out` | `()`. Prints any value and a line break. |
| `(fs_read path)` | `fs.read` | `O<Bytes>`: none if it can't be read |
| `(fs_write path bytes replace)` | `fs.write` | `R<S,B>`: false if the name is taken and `replace` is false |
| `(fs_rename from to)` | `fs.write` | `R<S,B>`: false if `from` doesn't exist |
| `(fs_remove path)` | `fs.write` | `R<S,B>`: false if it didn't exist |
| `(net_call endpoint bytes)` | `net` | `R<S,Bytes>` |
| `(clock_now)` | `clock` | `I`: milliseconds since 1970 (UTC) in a native program |
| `(rand_i64)` | `rand` | `I` |

Tests with `mocks` need neither permission nor `eff`. Each `clock` or `rand` read consumes a value in order. Exhaustion gives `E_CAPABILITY`, extras go unreported. File and reply names map to stable `Bytes`. Writes update mocked `fs`. Empty `(fs)` or `(net)` supplies no mock and fails. Model a missing file with `(fs ("other" b""))`.

```bfc
!bf2 outside
fn load(S)->R<S,Bytes> eff(fs.read):
  (match (fs_read $0) ((_) (err (str_concat "missing " $0))) ((b) (ok b)))
fn save(S Bytes)->R<S,B> eff(fs.write):(fs_write $0 $1 true)
fn stamp()->I eff(clock):(clock_now)
fn dice()->I eff(rand):(sadd 1 (band (rand_i64) 3))
fn ask(S)->R<S,Bytes> eff(net):(net_call "api" (str_to_bytes $0))
fn greet(S)->U eff(io.out):(emit (str_concat "Hello, " $0))

test files mocks((fs ("a.txt" b"4869"))):(do
  (assert (== (@load "a.txt") (ok R<S,Bytes> (str_to_bytes "Hi"))))
  (assert (== (@load "b.txt") (err R<S,Bytes> "missing b.txt")))
  (assert (== (@save "b.txt" b"01") (ok R<S,B> true)))
  (assert (== (@load "b.txt") (ok R<S,Bytes> b"01")))
  (assert (== (fs_rename "b.txt" "c.txt") (ok R<S,B> true)))
  (assert (== (fs_remove "b.txt") (ok R<S,B> false))))
test world mocks((clock 100 200) (rand 7) (net ("api" b"6f6b"))):(do
  (assert (== (@stamp) 100))
  (assert (== (@stamp) 200))
  (assert (== (@dice) 4))
  (assert (== (@ask "x") (ok R<S,Bytes> (str_to_bytes "ok")))))
test prints eff(io.out):(@greet "BAIFAI")
```

```bfc refuse E_EFFECT
!bf2 undeclared
fn shout(S)->U:(emit $0)
```

Disk writes require native `fs.write`. `cli_main([S])->(* I [(* S Bytes)] Bytes Bytes)` maps program name and arguments to exit code, files, stdout and stderr. See [rules](https://github.com/tommac/baifai/blob/main/docs/LANGUAGE.md#4-effects-capabilities-and-test-mocks) and [Dripstone](https://github.com/tommac/baifai/blob/main/dripstone/README.md).

## Lists, maps, text and bytes

| Operator | Result |
|---|---|
| `(list_len xs)` `(map_len m)` | `I` |
| `(list_get xs i)` `(map_get m k)` | `O<T>`: none if it isn't there |
| `(get_or xs i d)` `(get_or m k d)` | the element, or `d`, which is computed only then. Nothing counts from the end: the last one is at `(ssub (list_len xs) 1)` |
| `(list_push xs x)` | a list with `x` at the end |
| `(list_set xs i x)` | `O<[T]>`: none if `i` is out of range |
| `(map_put m k v)` `(map_del m k)` | a map |
| `(map_keys m)` | the keys in ascending order (of type `BigInt`: in a fixed order, not by size) |
| `(str_len s)` `(bytes_len b)` | the length **in bytes**, for text too |
| `(str_concat a b)` `(bytes_concat a b)` | exactly two arguments |
| `(str_slice s from to)` `(bytes_slice b from to)` | `O<S>`, `O<Bytes>`: bytes `from` up to but not including `to`. None if out of range, or if it cuts a character in two. |
| `(byte_at b i)` | `O<I>`, 0 to 255. For text use `str_to_bytes` first. |
| `(str_to_bytes s)` | `Bytes` |
| `(bytes_to_str b)` | `O<S>`: none if it isn't UTF-8 |
| `(i64_to_str n)` | decimal text |
| `(u8_list_to_bytes xs)` | `Bytes` from a list of 0 to 255. Of another computed number the low 8 bits count, such a literal is refused. |
| `(bytes_rep byte n max)` | `n` equal bytes, at most `max`, a literal up to 1048576. `byte` as above. |

There is no operator for joining lists, taking a part of one, splitting, searching or sorting. These short functions are proven and can be copied:

```bfc
!bf2 toolbox
fn push(['0] '0)->['0]:(list_push $0 $1)
fn append(['0] ['0])->['0]:(fold $1 $0 @push)

fn slice_step(['0] I ['0])->['0]:(match (list_get $2 $1) ((_) $0) ((x) (list_push $0 x)))
; $2 elements of $0 from position $1. Without the last element: (@slice xs 0 (ssub (list_len xs) 1))
fn slice(['0] I I)->['0]:(fold (range $1 $2) (list_new '0) @slice_step $0)

fn insert_step((* [I] B) I I)->(* [I] B):
  (if (& (! (.1 $0)) (< $2 $1))
    (tup (list_push (list_push (.0 $0) $2) $1) true)
    (tup (list_push (.0 $0) $1) (.1 $0)))
fn insert([I] I)->[I]:
  (let ((r (fold $0 (tup (list_new I) false) @insert_step $1)))
    (if (.1 r) (.0 r) (list_push (.0 r) $1)))
fn sort([I])->[I]:(fold $0 (list_new I) @insert)

fn join_step(S S S)->S:(if (== $0 "") $1 (str_concat $0 (str_concat $2 $1)))
fn join([S] S)->S:(fold $0 "" @join_step $1)

fn text(Bytes I I)->S:(match (bytes_slice $0 $1 $2) ((_) "") ((b) (match (bytes_to_str b) ((_) "") ((s) s))))
fn byte(Bytes I)->I:(match (byte_at $0 $1) ((_) -1) ((c) c))
; $0 is a pair: the parts so far, and where the current part starts
fn split_step((* [S] I) I Bytes I)->(* [S] I):
  (if (== (@byte $2 $1) $3)
    (tup (list_push (.0 $0) (@text $2 (.1 $0) $1)) (sadd $1 1))
    $0)
fn split(S I)->[S]:
  (let ((b (str_to_bytes $0))
        (n (bytes_len b))
        (r (fold (range 0 n) (tup (list_new S) 0) @split_step b $1)))
    (list_push (.0 r) (@text b (.1 r) n)))

fn digit_step(O<I> I)->O<I>:
  (let ((acc $0?))
    (if (& (>= $1 48) (<= $1 57)) (some (sadd (smul acc 10) (ssub $1 48))) none))
fn digits(S)->O<I>:
  (let ((b (str_to_bytes $0)))
    (if (== (bytes_len b) 0) none (fold b (some 0) @digit_step)))

fn count({S I} S)->{S I}:(map_put $0 $1 (sadd 1 (get_or $0 $1 0)))
fn counts([S])->{S I}:(fold $0 (map_new S I) @count)

test toolbox:(do
  (assert (== (@append (list I 1) (list I 2 3)) (list I 1 2 3)))
  (assert (== (@slice (list S "a" "b" "c") 1 2) (list S "b" "c")))
  (assert (== (@slice (list I 1 2) 1 9) (list I 2)))
  (assert (== (@sort (list I 3 1 2 1)) (list I 1 1 2 3)))
  (assert (== (@join (list S "a" "b" "c") ", ") "a, b, c"))
  (assert (== (@split "a,b,,c" 44) (list S "a" "b" "" "c")))
  (assert (== (@digits "0420") (some O<I> 420)))
  (assert (== (@digits "4x") (none O<I>))))
test maps:(let ((m (@counts (list S "b" "a" "b"))))
  (do
    (assert (== (map_keys m) (list S "a" "b")))
    (assert (== (map_get m "b") (some O<I> 2)))
    (assert (== (map_len (map_del m "b")) 1))))
test text_is_bytes:(do
  (assert (== (str_len "é") 2))
  (assert (== (str_slice "hello" 1 3) (some O<S> "el")))
  (assert (== (str_slice "é" 0 1) (none O<S>)))
  (assert (== (bytes_to_str b"ff") (none O<S>)))
  (assert (== (list_set (list I 1 2) 5 0) (none (+ () [I]))))
  (assert (== (bytes_concat b"01" (bytes_rep 255 2 16)) (u8_list_to_bytes (list I 1 255 255)))))
```

This `sort` compares every pair, which is right for short lists. The [code library](https://github.com/tommac/baifai-library) has faster ones.

## Bits, packed words and large numbers

`band` `bor` `bxor` `<<` `>>` (keeps the sign) `>>>` (fills with zeros). A shift distance counts modulo 64, so `(<< 1 64)` is 1.

| Form | Meaning |
|---|---|
| `(bits w offset width)` | unsigned field; offset and width are literals |
| `(putbits w offset width v)` | the word with that field replaced by the low bits of `v` |
| `(field Layout name w)` | one field of a `packed` or `bitstruct` layout |
| `(putfield Layout w name v ...)` | the word with fields replaced by the low bits of the values |
| `(field_offset Layout name)` | the lowest bit of the field |
| `(txn Layout w guard name v ...)` | all updates if the guard holds and every value fits, otherwise the old word |
| `(txn_result ...)` `(txn_reason ...)` | the same with a flag, or with the reason for a refusal |
| `(cas Layout w index expected new)` | replace one of several equal fields if it has the expected value. They lie side by side from bit 0 and are counted from 0. A literal index that no field has is refused, a computed one changes nothing. |
| `(newer a b width)` | is counter `a` ahead of `b`, when both wrap at `width` bits? |
| `(b2i c)` | 1 or 0 |

Fields are `u1` to `u63`, `i1` to `i64` for signed numbers and `B` for a boolean. In a `bitstruct`, `(field lo width)` has 1 to 63 bits and no sign. Behind the width, `i` gives it a sign and up to 64 bits, and `B` makes one bit a boolean. A literal that doesn't fit its field is refused. A computed value loses its high bits without a word in `putbits` and `putfield`; `txn` and `cas` keep the old word instead.

```bfc
!bf2 words
packed Job(code u8 pending B delta i7)
packed Pair(lo u8 hi u8)
bitstruct Page((valid 0 1 B) (frame 12 36))

fn make(I I)->Job:(txn Job 0 true code $0 pending true delta $1)
fn flagged(I)->(* B Job):(txn_result Job 0 true code $0)
fn why(I)->(* B Job (+ () () I)):(txn_reason Job 0 true code $0)   ; done, guard false, or field that didn't fit
fn popcount(I)->I:(fold (range 0 64) 0 @bit $0)
fn bit(I I I)->I:(sadd $0 (band (>>> $2 $1) 1))

test words:(do
  (assert (== (field Job delta (@make 200 -3)) -3))
  (assert (field Job pending (@make 200 -3)))
  (assert (== (@make 256 0) 0))
  (assert (== (@flagged 256) (tup false 0)))
  (assert (== (@why 256) (tup false 0 (inj 2 (+ () () I) 0))))
  (assert (== (cas Pair 0x0201 1 2 9) 0x0901))
  (assert (== (field Page frame (putfield Page 0 valid true frame 5)) 5))
  (assert (== (field_offset Page frame) 12))
  (assert (== (bits 0xabcd 4 8) 0xbc))
  (assert (== (putbits 0xabcd 4 8 0) 0xa00d))
  (assert (newer 0 127 7))
  (assert (== (bxor (bor 12 (<< 1 1)) 6) 8))
  (assert (== (<< 1 64) 1))
  (assert (== (@popcount 255) 8))
  (assert (== (b2i true) 1)))
```

For four signed 16-bit numbers in one word: `(pack4 a b c d)`, where a computed number that is too large stops at the end, `(lane4 w i)`, `(swar_add4_sat u v)`, `(swar_dot4 u v)`, and `(swar_lerp4 u v t)`, which goes from `u` for a `t` of 0 or less to `v` for 4096 or more. `(rescale from to x)` changes the number of fraction bits of a fixed-point value.

```bfc
!bf2 lanes
fn blend(I I I)->I:(swar_lerp4 $0 $1 $2)
test lanes:(do
  (assert (== (lane4 (pack4 1 -2 3 4) 1) -2))
  (assert (== (swar_dot4 (pack4 1 2 3 4) (pack4 10 20 30 40)) 300))
  (assert (== (lane4 (swar_add4_sat (pack4 32767 1 0 0) (pack4 1 1 0 0)) 0) 32767))
  (assert (== (@blend (pack4 5 5 5 5) (pack4 9 9 9 9) 0) (pack4 5 5 5 5)))
  (assert (== (rescale 12 8 4096) 256)))
```

**Large numbers.** `BigInt` has no limit: `bi`, `bi+`, `bi-`, `bi*`, `bi_neg`, `bi_cmp` (-1, 0 or 1), `bi==`, `bi<`, `bi<=`, `bi>`, `bi>=`, `bi_to_str`.

```bfc
!bf2 large
fn times(BigInt I)->BigInt:(bi* $0 (bi $1))
fn factorial(I)->S:(bi_to_str (fold (range 1 $0) (bi 1) @times))
test large:(do
  (assert (== (@factorial 25) "15511210043330985984000000"))
  (assert (bi< (bi 2) (bi+ (bi 2) (bi 1))))
  (assert (bi> (bi 2) (bi- (bi 2) (bi 1))))
  (assert (bi== (bi_neg (bi 2)) (bi -2)))
  (assert (& (bi<= (bi 2) (bi 2)) (bi>= (bi 2) (bi 2))))
  (assert (== (bi_cmp (bi 1) (bi 2)) -1)))
```

## Errors: when it doesn't compile

| Code | Usual cause |
|---|---|
| `E_COMPACT_SYNTAX` `unknown operator or expression head 'f'` | `@` is missing before a function of the module, or there is no such operator |
| `E_COMPACT_SYNTAX` `'mod' is the operator here` | a function of the module or of an import has the name of an operator or a variant, takes the same arguments and gives the same type. Without `@` it isn't called: write `(@mod ...)`, or give the function another name. Where the types differ, the operator is meant, and its complaint names the function at the end. |
| `E_COMPACT_SYNTAX` `position -1 is before the first element` | nothing counts from the end. A literal position below 0, a literal end before its start and a literal count below 0 are refused, except in a test, which may try them. |
| `E_COMPACT_SYNTAX` `unbound identifier` | parameters are `$0`, `$1`, not names |
| `E_COMPACT_SYNTAX` `unexpected ')'` | one `)` too many, before this column in the same declaration. `details.repair` names a unique byte to delete; `details.repairs` batches repairs or lists ambiguous candidates. Check that they are right. |
| `E_COMPACT_SYNTAX` `unclosed '('` | the `(` at this column has no `)`. One is missing at the end of its declaration. |
| `E_COMPACT_SYNTAX` `expects 3 argument(s), got 2` | an `if` without its third argument, or a `)` in the wrong place |
| `E_COMPACT_SYNTAX` `'ret' behind ';' is a comment` | `;` doesn't separate statements: what stands behind it on the line would be lost. Join conditions as `(& A B)`. A remark behind code may not begin with a bracket or with code. |
| `E_TYPE` `E_RETURN` | Check branches, `O<T>` vs `T`, results, `mk`, `upd`, `getf`, `.Item.price`. For a local scalar `!rec` and direct `ret (tup ...)` one field short, `details.record_gap` can name a field or its possible positions (1-based). |
| `E_NAME` | a function that doesn't exist, or `$1` in a function with one parameter |
| `E_DISCARD` | a value that nothing uses, such as a comparison in a test without `assert` |
| `E_RESERVED_NAME` | Avoid `true`, `none`, `$0`, numbers, function `self`, operator variants and types `I`, `str`, `P [T]`. Use `@` only on calls. Put success second for `Ok`, `?`, `try`, `ok`, `err`, `some`, `none` or match explicitly by variant. |
| `E_MATCH_CTOR` | a pattern that names no variant of this value, one with only names for the payload where the type has names for its variants (write `((Circle r) ...)`), `error` in the arm for `ok`, or a variant that has different places in two types |
| `E_TYPE_FIELD_UNKNOWN` | in prefix form: a field that the record doesn't have, or a value whose type isn't known at this place |
| `E_MESSAGE` | a `message` with a field, a type or limits that it can't have, or `decode` of a name that is no message. See "Messages" |
| `E_OP` | an `op` with a body, a measure or type parameters, one that is declared twice, or a promise that no result can keep. See "Operations" |
| `E_OP_REACHED` | a test or a run reached an `op`, which has no body. See "Operations" |
| `E_RANGE` | a type with a range in a list, a map or a type that contains itself: store an `I` there. See "Exact numbers" |
| `E_SEALED` | a value of a `sealed` type that none of its makers gave: call the maker that the message names, or pass on what it gave. See "Sealed types". |
| `E_DUPLICATE` | one name for two functions, tests or types; in a patch, a name given twice or a block changed twice |
| `E_WIRE` `E_PATCH` | in JSON: a field that isn't known or stands twice, an operand too many, a number that no `I` holds, a block that no jump reaches, a measure that nothing compares, or a name that `.bfc` can't write |
| `E_DIVERGE` | recursion without `~` |
| `E_EFFECT` | an effect is missing in `eff(...)`, of the function or of the test. `the step of 'fold' has to be without effects`: write the loop as a function that calls itself. |
| `E_COUNTEREXAMPLE` | `build-total` found an input that breaks the function. `underlying_code` says how, for example `E_OVERFLOW`, `E_DIV_ZERO`, `E_PRECONDITION`, `E_POSTCONDITION` or `E_DEC_NOT_DECREASING`. With `E_PRECONDITION`, `alias` is the function that has the precondition, `message` names the caller that breaks it, and `counterexample` is the input of the first function in `witness.call_stack`. |
| `E_TOTAL_UNPROVEN` | no proof and no counterexample. Check the suggested repair against the requirement. See "Arithmetic and proofs". |
| `E_TOTAL_UNPROVEN_EFFECT_FN` | The proof for an effectful function is incomplete. A direct safety proof may omit bounds for an unused fresh result tag. Every original input, effect, operation and used tag remains subject to the same checks. Check the exact guard before the call. For a divisor required to be nonzero, `(if (!= $0 0) (@per $0) 0)` guards the call directly. Use the fallback required by the contract. |
| `E_CHANGED_GOAL` | A strict guest commit changed a protected definition. Restore the base requirement and its dependencies for the named `alias`, then change the implementation. |
| `E_BASE_MISMATCH`, `E_POLICY_MISMATCH` | The base bytes or requirements differ from the operator's pin. Retrieve the approved input or policy from outside the edit. |
| `E_CHANGED_TESTS` | Restore the approved tests, names and helpers. Only direct test calls to the chosen entry follow its new implementation. |
| `E_CHANGED_NAMES`, `E_POLICY_CALLERS` | The approved tests would go on with the old code of `alias` while the name means something else. Let every caller follow the change, without `preserve_old_callers`, or keep the code and the name. |
| `E_POLICY_ENTRY`, `E_POLICY_EFFECT`, `E_POLICY_ASSUMED` | The selected entry must have a postcondition. This policy version accepts only pure modules without an `op`. |
| `E_TEST_ASSERT` | a test failed; `witness.operands` has both sides |
| `E_RESOURCE` | too many steps or nested calls, a text over 256 MiB, or half of the computer's memory or 8,192 MiB: `BAIFAI_MAX_MEMORY=N` |
| `E_INTERNAL` `E_ASSEMBLER` | the compiler failed, not your program |
| `E_MODULE_SIZE` | a type over 16,384 parts, as by `(tup v v)` 14 times: use a list |
| `E_PRECONDITION` in a test | the test calls a function with a value that its `?` forbids |

For a direct guard or result check, the verifier can reuse `==` and `!=` between an integer parameter and a literal or another parameter, in either order. A direct guard can establish a callee precondition. A compound precondition may still need a separate proof. A join keeps only shared facts. At 256 boolean facts, new comparison keys are skipped. If a proof stays open, keep the original contract.

```bfc
!bf2 sentinel
fn choose(I I)->I ! (== $ret (if (== $0 -1) $1 $0)):(if (!= -1 $0) $0 $1)
test missing:(assert (== (@choose -1 17) 17))
test present:(assert (== (@choose 0 17) 0))
```

`details.repair` describes a unique first closer deletion (`source_sha256`, `byte`, `delete`). `details.repairs` batches `alias`, `body_open`, `unexpected` and `candidates`, adding line (from 1) and col (from 0) to each deletion. Span columns start at 1. Columns count characters. Several extra closers per body can interact, suppressing the singular hint with `"exhaustive":false`.

Validate each hint. Deletion requires whole-module recovery after another closer (blanks allowed) or a one-word body. Adjacent closers share the first removable candidate. Other recovery errors or 512 misses suppress hints. Compilation fails without editing.

After a build:

- On refusal the old output moves to `FILE.bf.old` (`old_output`).
- Identical tests run once. Other names get `same_as`.

Habits from other languages that fail here:

```bfc refuse E_COMPACT_SYNTAX
!bf2 missing_at
fn twice(I)->I:(smul $0 2)
fn use(I)->I:(twice $0)
```

```bfc refuse E_COMPACT_SYNTAX
!bf2 named_parameter
fn twice(x I)->I:(smul x 2)
```

```bfc refuse E_RETURN
!bf2 option_as_value
fn first([I])->I:(list_get $0 0)
```

```bfc refuse E_NAME
!bf2 operator_as_function
fn total([I])->I:(fold $0 0 sadd)
```

**Keep the requirement when editing.** This contract requires the fallback on every zero divisor. The other answers are outside the result contract, even if the tests check some of them.

```bfc
!bf2 guarded
fn safe(I I I)->I ! (| (!= $1 0) (== $ret $2)):(sdiv_or $0 $1 $2)
test zero:(assert (== (@safe 9 0 42) 42))
```

To require the exact quotient too, specify both exceptional cases and the ordinary result. The guest prover can carry an equality across a return for a checked arithmetic operation on the same ordered arguments and literals. Each occurrence must be safe. Without a declared result contract, reusing this equality requires at least one function parameter. Two literals alone can leave a safe division unproven.

```bfc
!bf2 exact_division
fn safe(I I I)->I
  ! (== $ret (if (== $1 0) $2
      (if (== $1 -1) (if (== $0 -9223372036854775808) $2 (- 0 $0)) (/ $0 $1))))
  :(sdiv_or $0 $1 $2)
test negative:(assert (== (@safe -7 3 42) -2))
test overflow:(assert (== (@safe -9223372036854775808 -1 42) 42))
```

Guest `commit --require-proven` freezes signatures, effects, preconditions, postconditions and contract dependencies for named functions with contracts or holes, even against equivalent rewrites. For pure edits the operator pins the approved bytes externally. Keep `proof_scope.policy_sha256` outside the workspace.

```sh
baifai commit BASE.bf PATCH.json NEXT.bf --require-proven --edit-entry safe --require-base "$APPROVED_SHA256" --json
baifai commit NEXT.bf SECOND.json OUT.bf --require-proven --edit-entry safe --require-policy "$POLICY_SHA256" --json
```

Match `proof_scope.artifact_sha256` to the bytes used. Both pins freeze tests and helpers, run all tests without I/O and keep every name on the code that the tests reach under it. Select as the entry the function that the test itself calls. Adding protected aliases or contracts needs separate approval (E_POLICY_MISMATCH). Keep hidden tests external. Rebuilding alone cannot show preservation.

Guest `build-total` and `assemble --strict-total` successes include [proof_scope](https://github.com/tommac/baifai/blob/v2.3.0/docs/AGENT_PROTOCOL.md#evidence-for-a-strict-build-or-edit). `vm_refinement` and `native_refinement` stay `unproven`.

## Style

- Name distinctly. Encode behavior in types, contracts and tests.
- Build each small function.
- Comment only external facts.
- Derive expectations independently for empty, zero, negative, maximum and typical inputs.
- Prefer `fold` with an extra argument and `case` over recursion and nested `if`.
- Prefer `R<S,T>` with actionable errors over sentinels.
- Aim for `build-total`. Label tests alone.

## Other forms: prefix, instructions and holes

One program can be written in four ways. All lower to the same instructions, and `.bf` identifies a function by the hash of its content.

| Extension | What it is |
|---|---|
| `.bfc` | compact source, this guide |
| `.bfp` | the same language in prefix form without most parentheses, with records |
| `.bf2.json` | the typed instruction graph as JSON |
| `.bf` | the compiled binary |

`baifai compact FILE.bf` prints a module as `.bfc` that gives the same program again, or says why it can't. `baifai inspect FILE.bf --compact` prints that text even then, unless `.bfc` can't write a name in it, such as `my app` as the name of a module in JSON; `--source` prints the module as JSON.

**Prefix form.** Start with one `!bf2p`. Use `!fn`, `!test` and declarations below. Fixed arity omits parentheses (`& a b`), extra values require them (`(& a b c)` or `(& > a 1 < b 9 != a b)`). Always parenthesize `list`, `tup`, `let`, `case`, `match`, `map`, `filter`, `fold`, `mk`, `upd`, `getf`. Bind `%x = ...`, discard `%_ = ...`, return `ret`, assert `req`. Put `eff` after types, then `pre`, `post` and `~` each at most once before bindings. `? c a b` means `sel`. Use `tup3 a b c` for triples.

```bfp
!bf2p shop
!tag Cents I
!rec Item(id:I price:Cents sold:B)
!tbl Rate(tier:I -> percent:I bonus:Cents) [
  1  5   0
  2  10  50
  _  0   0
]
!codec Packet(id:u16 delta:i16 flags:u8)
!fsm Order [Open Paid Sent] [
  (Open 1 -> Paid)
  (Paid 2 -> Sent)
]

!fn discount(Item I)->Item
  %rate = @Rate.get $1
  %off = sadd sdiv_or smul $0.price %rate.percent 100 0 %rate.bonus
  ret (upd $0 price (clamp (ssub $0.price %off) 0 1000000))

!test shop
  %item = (mk Item 7 1000 false)
  req == (.price (@discount %item 2)) 850
  req == (@Packet.dec (@Packet.enc (mk Packet 513 -42 9))) (some O<Packet> (mk Packet 513 -42 9))
  %step = @Order.step (@Order.Open) 1
  req .0 %step
  req == .1 %step (@Order.Paid)
```

`!type`, `!adt`, `!packed`, `!bitstruct` and `!alias` take what stands behind the same words in `.bfc`. A text in three quotes, `"""..."""`, can have several lines and is raw: a backslash in it stays a backslash. `sadd`, `ssub`, `smul`, `sdiv_or`, `smod_or` and `clamp` are functions of the module here, so a program with one of them has another id than the same program in `.bfc`.

Tables use one integer key and a final `_` fallback. Keep rows whole per line, one number, string or name per cell. `!fsm` lists space-separated states indexed from 0 (`I`, e.g. `@Order.Paid`). Unknown events or states give `false` and the old state via `step`. `enc` writes fields in order, low byte first, discarding excess high bytes.

Read `%item.price`, `(@item 1).price`, `(.price x)` or `(getf Item price x)`. Use `getf` if type inference fails (`E_TYPE_FIELD_UNKNOWN`). `(upd x price 5 sold true)` evaluates replacements in order. Single-field records equal their field.

Link with a line `!use "other.bf" (@name ...)` or `!use "other.bf" *` anywhere in `.bfc` or `.bfp`. Supply adjacent modules or `--link PATH/other.bf` (unused links fail). Resolve conflicts once by explicit name after all stars. Explicit imports forbid local redefinition. Locals override star imports (`replaced`). Mutually recursive imports travel together, only selected names callable. For type and field names include the exact original `other.bfp` beside the module. Name types via `Cmd::Stop` or imported signatures. After `*`, `Stop` suffices. Type names are unique program-wide.

**Instructions.** `(cfg (b0 () ... ) ...)` exposes blocks for `compact` output or precise loops. Use `%0` for registers, `^0` for block arguments, basic operators (`+`, `w+`) and final `ret`, `jmp`, `br`, `match` or `trap`. All blocks must be reachable from `b0`. Exactly the back-edge targets take `loop` and a measure.

```bfc tested
!bf2 blocks
fn sum_to(I)->I ? (& (>= $0 0) (<= $0 1000)):
  (cfg
    (b0 () (jmp (b1 0 0)))
    (b1 (I I) loop dec=%0 (%0 - $0 ^0) (%1 < ^0 $0) (br %1 (b2 ^0 ^1) (b3 ^1)))
    (b2 (I I) (%2 + ^0 1) (%3 w+ ^1 %2) (jmp (b1 %2 %3)))
    (b3 (I) (ret ^0)))
test summed:(assert (== (@sum_to 4) 10))
```

**Holes.** `(hole 0 I $0)` stands for a missing expression of type `I`, with hints. `baifai assemble --allow-partial` accepts it and `baifai holes` describes what is missing. `build-total` refuses it.

[The agent protocol](https://baifai.dev/docs/protocol/) covers JSON source, patches and the server. Less common operators: `(copy x)`, `(proj 0 t)` for `(.0 t)`, `(ctor Name x)`, `(call @f x)`, `(@self x)` for a call to the function itself, and `fold_adt` for `cata`. Long names such as `add`, `eq`, `not`, `ushr` and `list_of` mean the same as `+`, `==`, `!`, `>>>` and `list`.

## Other forms: short form (.b, experimental)

Save these lines as `square.b`. The standalone command includes the interpreter, typed checker and built-in modules. It needs no Python, checkout or network.

```b
square(x) = x * x
show square(7)
? square(7) == 49
```

`baifai square.b` prints `49` and `1 of 1 tests pass`. `show` can display a failure and still exit 0. Require each expected result with `?`. An explicit exception may display only its message. To check the class too, catch it in the interpreter and assert both `type(e).__name__` and `str(e)`.

`baifai check square.b --json` infers types and runs the same assertion. Expect `"success":true`, `"written":{"status":"passed","assertions":1}` and `"exploration":{"status":"complete"}`. Generated calls give observations. Neither command proves the result for every input.

- `baifai FILE.b` or `baifai run FILE.b` interprets [short form](https://baifai.dev/docs/short/) or Python spelling with shared mutable values, no typing, generation or retry. Failed checks exit 1, 30 million steps exit 3.
- `baifai check FILE.b`, `baifai FILE.b --typed` and `baifai run FILE.b --typed` compile, run written checks and explore calls without expected answers. `baifai compile FILE.b NEW.bf` skips exploration and saves only on success to a new path. No interpreter fallback.
- Typed initialization runs before written checks, even for an unused binding. A failed initializer blocks the artifact and cannot satisfy a later expected failure. Initialization adds zero assertions. A fresh numeric or text literal may feed later helpers when no earlier read can reach it. A class body, a read of a later binding, interpolation of a shared value or initialization after a test or display can give `E_SHORT_LOWER`. Keep the original effects, observations and order.
- `--json` gives [typed diagnostics](https://github.com/tommac/baifai/blob/v2.3.0/docs/SHORT_REFERENCE.md#typed-command) (`line` from 1 or `null`, checked repairs). `baifai FILE.b --json` selects typed mode. Omit `--full` for `.b`. Exits 0 success, 1 refusal or failed check, 2 usage or file error, 3 limit. Checks and exploration share 30 million VM steps, depth 1,000.
- Schema 1 separates `lowering.status`, `written.status`, `written.assertions` and `exploration.status`. Zero assertions give `absent` after completion. Exploration limit after passing assertions still exits 3 without artifact digest or proof. `next_action` is advisory.
- For a proof, state the required result in a compact source contract and use strict `build-total`.
- In typed code, a top-level write can affect earlier aliases and later reads. Prefer a separate mutation statement. An assigned mutation result or an unsupported shared update can fail during lowering. A slice copies the outer list but may share its elements. A helper reading a top-level binding in a shared initializer can also cause a refusal.
- In `? actual == expected`, the equality decides the test even when `actual` is true. An explicit default argument is evaluated on a successful lookup too. This applies to short `get`, `pop`, `setdefault` and `next`. The compact operator `get_or` retains its own behavior.
- With a direct generator, `next`, `any` and `all` stop evaluating expressions after the decisive element. The typed loop can still spend steps traversing the source. A list comprehension evaluates every selected element. A key for a supported `min` or `max` generator runs before the following element. Equal keys keep the first result.
- A value stored in a collection and read back can still be the same mutable value. This includes values moved by a list insertion, removal or reversal, and values copied from one key to another. Typed lowering refuses a possible second name when it cannot preserve an observable change. Tracing a binding or store can report `too many possible sources` when the search stops before it finishes. A popped element can still refer to a live value. A deeply nested collection can hide a mutable value. Either can cause a refusal before evaluation. A search for related places that does not finish is reported separately from a known change through two names. A generator that escapes a recognized consumer can also receive `E_SHORT_LOWER`. No written checks ran in either refusal. Preserve the source, including the order of failures.
- A typed `next` through a helper can report `with types next() gives the first value each time if the iterator restarts` and ask for a direct generator. The parameter of a `min` or `max` key is local to the key. An outside name that could be captured by the loop can cause a lowering refusal.
- In the short form `"none"` is text. A missing list element read as `xs[i]` can report `no place 2 (list index)`. Written tests can match the list, text or tuple suffix. The typed `show` display shortens a message in the form `line 3: no place 2 (list index)` to `line 3: no place 2`, including when an explicit failure uses that exact diagnostic format. The portable assertion is `fails "no place 2"`.
- A missing item in `xs.index(x)` for a list raises `ValueError` without formatting `x` in the untyped interpreter. A handler sees `list.index(x): x not in list`, as on CPython 3.14. A scalar missing from a list can still appear in an uncaught `show` diagnostic such as `7 is not in list`. CPython 3.13 uses that older wording even in a handler.
- Assigned `None` is a value. Unassigned reads fail, including after zero loop iterations.
- `match` can name a local (`match = re.fullmatch(r"([a-z]+)" s)`). For patterns use `match x` with indented cases.
- In the interpreter, `m.lastindex` identifies the last capture to close, even after a repeat.
- Typed maps need one value type. Conflicts may name both literal keys. Before switching to records, preserve lookup, mutation and missing-key behavior.
- Use distinct parameters. Both modes refuse duplicate arguments, including `f(1 x=3)` for `f(x y=2)`.
- Untyped `f(x=1, **{"x": 2})` raises `TypeError` before calling `f`. Dictionary unpack keeps the last value.
- `baifai part FILE.b NAME ...` shows declarations, dependencies and callers. Add [--complete](https://github.com/tommac/baifai/blob/v2.3.0/docs/SHORT_REFERENCE.md#complete-views) for all named dependencies. Optional `--limit BYTES` (exit 3 with omissions and retry) and `--source SHA256`. No proof.
- Pipe the first header line and edited declarations alone to `baifai put FILE.b`. Reread on any file change. Separate replacements, preserving every joint binding. Dropped names, grouped statements and loose examples or assertions are refused without writes. Recheck after edits.

In untyped Python, empty dictionaries skip hashing. `{}.pop([], 7)` gives `7`, `{}.pop([])` raises `KeyError` with that list. See [map types](https://github.com/tommac/baifai/blob/v2.3.0/docs/SHORT_REFERENCE.md).

## More

- [Language reference](https://baifai.dev/docs/language/): exact semantics, effects, proof coverage and packed records.
- [Command line, JSON source, patches](https://baifai.dev/docs/protocol/) and [shorter edits](https://github.com/tommac/baifai/blob/main/docs/AGENT_FORMS.md).
- [Code library](https://github.com/tommac/baifai-library): a thousand checked programs.
- `baifai schema` prints every opcode, effect and command of the version you have.
