# How to read and write BAIFAI code

BAIFAI 2.4.0 compact syntax (`.bfc`). Start with the sections through Repetition.

`baifai schema --guide first --source > f.bfc` gives compilable source. Add `--json` for `profile`, `format`, `source`. Bare `first` includes a trailing trial hint.

`make guide` proves and tests full `bfc` and `bfp` examples, checks `refuse` codes and runs `tested` blocks without proof.

This guide is also [a web page](https://baifai.dev/docs/guide/) and [plain text](https://baifai.dev/docs/guide.txt).

## Write for the machine

State the required result of each new function with `!` and prove it with `build-total`. Keep the original input domain and requirements if the proof fails. Report the missing proof. A safety proof alone allows wrong answers. A branch can meet a result bound even when its test compares lists. For example, both branches of `(if (== $0 $1) 0 1)` meet `(>= $ret 0)`. A negative branch must still be ruled out or rejected. Specify tests, limits and requirements. [Report](https://github.com/tommac/baifai/issues) needless manual steps when authorized.

## The language in one minute

- Programs contain declarations. Expressions are numbers, names or `(operator argument ...)`. No infix, statements, loops, mutation, classes, exceptions, null or floats.
- Use `$0`, `$1`, … for parameters and `let` for local names.
- Use `(@area 3 4)` for module calls and `(sadd 1 2)` for built-ins. Reserve built-in names.
- Every value is immutable. `list_push` and `map_put` return a new value.
- Use `fold`, `map`, `filter` or recursion with a decreasing measure.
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
- `baifai part FILE.bfc NAME ...` groups reads, shares dependencies and skips repeats. Return the group header and edits to `baifai put FILE.bfc` on stdin.
- `baifai guide FILE.bfc [NAME ...]` selects guidance for a file or functions. `baifai guide WORD` looks up an operator. `baifai guide short` gives a runnable `.b` example offline.

## Declarations: functions, types and tests

| Form | Meaning |
|---|---|
| `!bf2 name` or `module name` | Header. Put it first. |
| `fn name(T0 T1)->R:body` | Function. `=` works like `:`, also without blanks. Without `->R` it returns `U`. |
| `fn name 2:body` | Short for `(I I)->I`. Any digit from 0 to 8. |
| `fn name[A B](A B)->A:body` | Generic. `'0` and `'1` in the types do the same without the list of names. |
| `type Name = T` | Another name for a type. |
| `packed Name(field u8 flag B)` | Bit fields of one word, from the lowest bit up. |
| `bitstruct Name((field lo width) ...)` | Bit fields at places you choose. |
| `test name:body` | Test without parameters. |
| `alias other = @name` | Second name for users of the compiled module. Inside the module call `@name`. |

Declare 2 to 255 variants. For generics like `Reply<S>`, specify type arguments unless inferred from return or payload, e.g. `(Done [S] "a" 1)`, `(Wait [S])`. Avoid operator names. With two variants, put `None` or `Err` first and `Some` or `Ok` second. `?` returns the first early.

```text
adt Shape = Circle(I) | Rect(I I) | Dot
adt Reply [T] = Wait | Done(T I)
```

Between the types and the body a function can have these, in this order of use:

```text
fn name(T0 T1)->R eff(io.out fs.read) ~ MEASURE ? PRECONDITION ! POSTCONDITION : body
```

- `eff(...)` lists the effects that the function and everything it calls can have (see "Effects").
- `~` is the measure of a recursive function (see "Repetition"). `?` is what callers must guarantee, `!` what the function guarantees, where `$ret` or `$r` is the result (see "Arithmetic and proofs").

Order in the file doesn't matter: a function can call one that is declared later. Each name is defined once and each part of a declaration stands once. There is no overloading and no default argument.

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

A combinator needs a function without effects, not an operator: `(fold xs 0 @plus)` with a function `plus`, never `(fold xs 0 sadd)`. A fold can't stop early. Carry a "done" flag in a tuple, or recurse.

**Recursion.** Only recursive functions (direct or mutual) take `~` and require it. Give a nonnegative `I` decreasing on each recursive call. Stop at the base. For list index `$1` use `(ssub (list_len $0) $1)`. For `/` by at least 2 use the dividend itself (`>>` differs). For `[$1,$2)` use `(ssub $2 $1)`, inclusive `(ssub (+ $2 1) $1)`. Capping can prevent decrease.

```bfc
!bf2 recursion
fn index_from([I] I I)->I ~ (ssub (list_len $0) $2) ? (>= $2 0):
  (match (list_get $0 $2)
    ((_) -1)
    ((x) (if (== x $1) $2 (@index_from $0 $1 (+ $2 1)))))
fn index_of([I] I)->I:(@index_from $0 $1 0)

; The first position whose value is at least $3. The middle written this way can't overflow.
fn lower_in([I] I I I)->I ? (& (>= $1 0) (<= $2 (list_len $0))) ~ (ssub $2 $1):
  (if (>= $1 $2) $1
    (let ((m (+ $1 (/ (- $2 $1) 2))))
      (if (< (get_or $0 m 0) $3) (@lower_in $0 (+ m 1) $2 $3) (@lower_in $0 $1 m $3))))

; The clamp changes nothing, but it shows the prover that the measure $1 shrinks.
fn gcd(I I)->I ~ $1 ? (& (>= $0 0) (>= $1 0)):
  (if (<= $1 0) $0 (@gcd $1 (clamp (smod_or $0 $1 0) 0 (ssub $1 1))))

test found:(do
  (assert (== (@index_of (list I 4 5 6) 6) 2))
  (assert (== (@index_of (list I 4 5 6) 9) -1))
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

The guest VM runs [tail calls](https://github.com/tommac/baifai/blob/v2.4.0/docs/LANGUAGE.md#tail-calls) like those in `lower_in` in a loop. Each still counts toward `--max-depth`.

End a recursion with `<` or `<=`: the prover doesn't see that a number that is `>= 0` and `!= 0` is at least 1. A `fold` that carries the result along needs no measure or deep nesting:

```bfc
!bf2 powers
fn power(I I)->I ~ $1 ? (>= $1 0):(if (<= $1 0) 1 (smul $0 (@power $0 (- $1 1))))
fn times(I I I)->I:(smul $0 $2)
fn power2(I I)->I:(fold (range 0 $1) 1 @times $0)
test same:(assert (== (@power 2 10) (@power2 2 10)))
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

Three families, and the choice matters:

| Operators | On overflow | Use when |
|---|---|---|
| `sadd` `ssub` `smul` | stay at the largest or smallest value | default |
| `+` `-` `*` `/` `%`, `(neg x)` or `(- x)` | stop the program (a trap) | the values are known to be small and you prove it |
| `w+` `w-` `w*` | wrap around | hashes, checksums, bit tricks |

- `(sdiv_or a b fallback)` and `(smod_or a b fallback)` return the fallback for division by zero and for the one quotient that overflows.
- Division rounds towards zero: `(/ -7 2)` is `-3` and `(% -7 2)` is `-1`. `>>` rounds down: `(>> -7 1)` is `-4`.
- `(clamp x lo hi)` limits a value and is the easiest way to give the prover a bound.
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
  (assert (== (sadd 9223372036854775807 1) 9223372036854775807))
  (assert (== (w+ 9223372036854775807 1) -9223372036854775808))
  (assert (== (/ -7 2) -3))
  (assert (== (% -7 2) -1))
  (assert (!= (>> -7 1) (/ -7 2)))
  (assert (== (>>> -1 60) 15))
  (assert (== (- 5) (neg 5)))
  (assert (== (- (* 6 7) 2) 40))
  (assert (== (w- 1 (w* 2 3)) -5))
  (assert (== (mul_shr 6144 8192 12) (mul_shr_q12 6144 8192)))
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

An unproven generated helper flags each direct caller. `details.callers_blocked` counts the rest. No proof is granted.

**Contracts of a fold.** The step precondition must hold for `init` at position 0 and after every step. Only `Bytes` steps can constrain the element (0 to 255), and then cannot constrain the accumulator. A `foldi` step may use the position to bound a count.

```bfc
!bf2 counted
fn above(I I I I)->I ? (& (>= $0 0) (<= $0 $1)) ! (& (>= $ret 0) (<= $ret (sadd $1 1))):(if (> $2 $3) (sadd $0 1) $0)
fn count([I] I)->I ! (& (>= $ret 0) (<= $ret (list_len $0))):(foldi $0 0 @above $1)
test two:(assert (== (@count (list I 5 1 7) 3) 2))
```

**On `E_TOTAL_UNPROVEN` or slow proofs,** preserve required inputs and results. The prover tried fixes marked `proven with`. Check the behavior.

1. Where a test or precondition limits the operands, write `+ - * / %`, such as `(- n 2)` below: `sadd`, `ssub`, `smul`, `sdiv_or` and `clamp` expand into branches, and the prover follows at most 512 paths.
2. Move other arithmetic into helpers of one line, such as `fn plus(I I)->I:(sadd $0 $1)`. The gate accepts a function of any length at once if it has no arithmetic except `w+ w- w*` and bits, no contract, effect or recursion, and calls only proven functions without a precondition.
3. Where anything can arrive, use the saturating or checked form, or `clamp` the inputs.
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
| `E_POLICY_ENTRY`, `E_POLICY_EFFECT` | The selected entry must have a postcondition. This policy version accepts only pure modules. |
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

Guest `build-total` and `assemble --strict-total` successes include [proof_scope](https://github.com/tommac/baifai/blob/v2.4.0/docs/AGENT_PROTOCOL.md#evidence-for-a-strict-build-or-edit). `vm_refinement` and `native_refinement` stay `unproven`.

Strict checking also handles more counted loops, bounded worklists and path-dependent return values. A safety and termination proof covers only the declared properties. The separate [compiler self-proof checks](https://github.com/tommac/baifai/blob/v2.4.0/docs/VERIFICATION.md#self-proof-checks) distinguish native postconditions from equations replayed in Lean. The guarded successor is an independently checked candidate. The installed guest still follows the pinned compiler lineage.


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

**Instructions.** `(cfg (b0 () ... ) ...)` exposes blocks for `compact` output or precise loops. Use `%0` for registers, `^0` for block arguments, basic operators (`+`, `w+`) and final `ret`, `jmp`, `br`, `match` or `trap`. All blocks must be reachable from `b0`. Exactly the back-edge targets take `loop` and a measure. The strict gate checks [counted loops](https://github.com/tommac/baifai/blob/main/docs/LANGUAGE.md#what-the-strict-gate-can-prove), including the exact final index of a list or byte traversal. It also checks guarded recursive descent, safe division and selected equalities between pure results and their contracts. A decreasing measure alone proves no result.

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

For repeated execution in `baifai serve`, wait for a successful `load` of the expected program before issuing `run`. Check every ID, `ok` and run's `result.success`. Optional `require_artifact` pins `load`, `run` or `call_export` to the lowercase SHA-256 of the exact module bytes. A mismatch or execution after a failed replacement gives `E_STALE`. Save any unsaved work and load again. Use a fresh session if inputs or authority change.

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
- `--json` gives [typed diagnostics](https://github.com/tommac/baifai/blob/v2.4.0/docs/SHORT_REFERENCE.md#typed-command) (`line` from 1 or `null`, checked repairs). `baifai FILE.b --json` selects typed mode. Omit `--full` for `.b`. Exits 0 success, 1 refusal or failed check, 2 usage or file error, 3 limit. Checks and exploration share 30 million VM steps, depth 1,000.
- Schema 1 separates `lowering.status`, `written.status`, `written.assertions` and `exploration.status`. Zero assertions give `absent` after completion. Exploration limit after passing assertions still exits 3 without artifact digest or proof. `next_action` is advisory.
- For a proof, state the required result in a compact source contract and use strict `build-total`.
- In typed code, a top-level write can affect earlier aliases and later reads. Prefer a separate mutation statement. An assigned mutation result or an unsupported shared update can fail during lowering. A slice copies the outer list but may share its elements. A helper reading a top-level binding in a shared initializer can also cause a refusal.
- In `? actual == expected`, the equality decides the test even when `actual` is true. An explicit default argument is evaluated on a successful lookup too. This applies to short `get`, `pop`, `setdefault` and `next`. The compact operator `get_or` retains its own behavior.
- With a direct generator, `next`, `any` and `all` stop evaluating expressions after the decisive element. The typed loop can still spend steps traversing the source. A list comprehension evaluates every selected element. A key for a supported `min` or `max` generator runs before the following element. Equal keys keep the first result.
- A value stored in a collection and read back can still be the same mutable value. This includes values moved by a list insertion, removal or reversal, and values copied from one key to another. Typed lowering refuses a possible second name when it cannot preserve an observable change. Tracing a binding or store can report `too many possible sources` when the search stops before it finishes. A popped element can still refer to a live value. A deeply nested collection can hide a mutable value. Either can cause a refusal before evaluation. A search for related places that does not finish is reported separately from a known change through two names. A generator that escapes a recognized consumer can also receive `E_SHORT_LOWER`. No written checks ran in either refusal. Preserve the source, including the order of failures.
- A typed `next` through a helper can report `with types next() gives the first value each time if the iterator restarts` and ask for a direct generator. The parameter of a `min` or `max` key is local to the key. An outside name that could be captured by the loop can cause a lowering refusal.
- In the short form `"none"` is text. A missing list element read as `xs[i]` can report `no place 2 (list index)`. Written tests can match the list, text or tuple suffix. The typed `show` display shortens a message in the form `line 3: no place 2 (list index)` to `line 3: no place 2`, including when an explicit failure uses that exact diagnostic format. The portable assertion is `fails "no place 2"`.
- A missing item in `xs.index(x)` for a list raises `ValueError` without formatting `x` in the untyped interpreter. A handler sees `list.index(x): x not in list`, as on CPython 3.14. A scalar missing from a list can still appear in an uncaught `show` diagnostic such as `7 is not in list`. CPython 3.13 uses that older wording even in a handler.
- In untyped Python, empty bytes decode to empty text without looking up the codec. The encoding and error names must still be text without embedded NULs. In `bisect`, a negative integer `lo` raises `ValueError` before the sequence is inspected. With a valid bound, a dictionary or set still gets the sequence argument’s `TypeError`.
- An empty untyped `range` can have integer bounds or a step beyond signed 64 bits. A zero step still raises `ValueError`. A nonempty range with any argument beyond signed 64 bits still raises `OverflowError`.
- Assigned `None` is a value. Unassigned reads fail, including after zero loop iterations.
- `match` can name a local (`match = re.fullmatch(r"([a-z]+)" s)`). For patterns use `match x` with indented cases.
- In the interpreter, `m.lastindex` identifies the last capture to close, even after a repeat.
- Typed maps need one value type. Conflicts may name both literal keys. Before switching to records, preserve lookup, mutation and missing-key behavior.
- Use distinct parameters. Both modes refuse duplicate arguments, including `f(1 x=3)` for `f(x y=2)`.
- Untyped `f(x=1, **{"x": 2})` raises `TypeError` before calling `f`. Dictionary unpack keeps the last value.
- `baifai part FILE.b NAME ...` shows declarations, dependencies and callers. Add [--complete](https://github.com/tommac/baifai/blob/v2.4.0/docs/SHORT_REFERENCE.md#complete-views) for all named dependencies. Optional `--limit BYTES` (exit 3 with omissions and retry) and `--source SHA256`. No proof.
- Pipe the first header line and edited declarations alone to `baifai put FILE.b`. Reread on any file change. Separate replacements, preserving every joint binding. Dropped names, grouped statements and loose examples or assertions are refused without writes. Recheck after edits.

In untyped Python, empty dictionaries skip hashing. `{}.pop([], 7)` gives `7`, `{}.pop([])` raises `KeyError` with that list. See [map types](https://github.com/tommac/baifai/blob/v2.4.0/docs/SHORT_REFERENCE.md).

## More

- [Language reference](https://baifai.dev/docs/language/): exact semantics, effects, proof coverage and packed records.
- [Command line, JSON source, patches](https://baifai.dev/docs/protocol/) and [shorter edits](https://github.com/tommac/baifai/blob/main/docs/AGENT_FORMS.md).
- [Code library](https://github.com/tommac/baifai-library): a thousand checked programs.
- `baifai schema` prints every opcode, effect and command of the version you have.
