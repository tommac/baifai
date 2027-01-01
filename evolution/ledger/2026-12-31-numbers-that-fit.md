Demand: ranges-in-types

# A number that doesn't fit is a value, and a type can have limits

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| A number that doesn't fit is a value, and a type can have limits | The strict gate takes plain arithmetic only where it can't overflow, so programs use the operators that stop at the largest number and say nothing. Two proven library programs give wrong answers that way. | Give arithmetic a form whose result says that it doesn't fit, and let a type carry limits that the gate checks. Test with both library programs, with random expressions against whole numbers of any size, and with a false twin for each use of a range. | Implemented as `(exact E)`, `(exact E ERR)` and `type NAME = I LO..HI`, in the sections "(exact E)" and "Ranges" of [the front end](../../toolchain/compact.bfc), with the [exact suite](../../tests/guarantee_exact.py) and the [range suite](../../tests/guarantee_ranges.py). Unsigned. |

**Observation.** Two programs of the library, both proven by the strict gate:

```text
fn cross_product_2d(I I I I)->I:(ssub (smul $0 $3) (smul $1 $2))
cross_product_2d(4000000000, 3900000000, 3000000000, 3000000000) = 0          right: 300000000000000000
power_fast_exponentiation(10, 19) = 9223372036854775807                        right: 10000000000000000000
```

The proof says that they end and don't trap, which is true, and nobody is told that the number is wrong. The gate itself leads there: `+` on any two numbers is refused, `sadd` is taken. 597 of the library's 1,106 numbered programs use one of the three saturating operators.

**What was built.**

- `(exact (- (* $0 $3) (* $1 $2)))` has the type `O<I>` and is `none` if a step doesn't fit or divides by zero. With a second argument it is an `R` with that error, so `?` passes it on. The tests come first and the operation wraps, so the gate needs no precondition and the author no proof.
- `type Place = I 0..1099511627776` is an `I` with limits. In a signature it stands for a precondition on each such parameter and a postcondition on such a result, also in tuples, options and variants. The prover, callers and importers see contracts as they always did.

**What it doesn't cover.** An `exact` is `none` if a step in the middle doesn't fit, even where the end would: the cross product above is right and still `none`. A range says nothing about a number inside a function, and it is refused in lists, maps and recursive types, because no contract speaks about each element. The saturating operators are as silent as before for whoever uses them.

**Measured.** 738 random functions with 8,397 calls agree with Python's whole numbers, 4,205 of them without a number, and all pass the strict gate. The two library programs, rewritten with `exact`, are proven and say `none` for both calls. 18 programs with ranges are the same programs, by their id, as with the contracts written out. 23 false twins are refused and build with `I` in place of the range. 1,470 existing sources give the same bytes as before.

**What got in the way while writing it.**

1. A type of four unnamed fields got a fifth. That broke each place that builds one: about a dozen in this case, none of which has anything to do with the new field. A search found most of them, and the compiler named the four that it missed.
2. A long `exact` has more ways through it than the prover follows. A step beyond the first few is now a function of its own, which is proven once. An author who writes such tests by hand has to find that out.
3. A contract that comes with a type reads its parameter, and so hid that nothing else does. The front end now reports such a parameter as unread.

**Proposals, unsigned.**

- *Name the functions that can give a cut-off number.* The reply of a strict build lists each function in which the prover can't exclude that `sadd`, `ssub`, `smul` or `mul_shr` reaches the limit, as `clamps`, unless a postcondition speaks of it. Acceptance: both library programs are listed, a counter below the length of a list is not, and the list costs less than a tenth of the time of the proof.
- *Exact in the middle.* Keep the steps inside `exact` in 128 bits, and test only the end. Acceptance: the cross product above gives 300000000000000000, no expression gives another number than now, and the machine code for two products and a difference has at most one branch.
- *Limits for the elements of a list.* `[Place]` with a promise about each element, kept by `list_push`, `list_set`, `map` and the folds, as the proof rules for lists already keep a length. Acceptance: a step of a fold over `[Place]` needs no test for its element, and a list with one number outside is refused where it is made.
- *Fields with names.* A type whose fields have names, and a form that changes one, so that a new field is added in one place. Acceptance: adding the limits to the declaration of a type in the front end changes the lines that use them and no other.
