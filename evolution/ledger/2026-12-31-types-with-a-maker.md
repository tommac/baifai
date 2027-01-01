Demand: sealed-types

# A type says who may make its values

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| A type says who may make its values | A strict build proved a program that passes off two numbers of its own as a right that another function should have given. A contract can't refuse it, because where a value comes from isn't a property of the value. | Let a type name its makers and refuse every other way to one. Test with that program, with a false twin for each way in, and with all existing programs, which have to stay the same byte for byte. | Implemented as `sealed NAME = TYPE by MAKER`, in the section "Sealed types" of [the front end](../../toolchain/compact.bfc), with [the seal suite](../../tests/guarantee_seals.py). Unsigned. |

**Observation.** A type was only a name for its structure. In this program `go` passes off two numbers of its own as a right that `grant` should have given, and a strict build proved it, contract included, because the pair happens to look right:

```text
type Au = (* I I)
fn ok(Au)->B:(== (.1 $0) 7)
fn act(I Au)->I ? (@ok $1):$0
fn go(I)->I:(@act $0 (tup 0 7))
```

No contract on `act` can tell the two apart: where a value comes from isn't a property of the value.

**What was built.** `sealed Au = (* I I) by grant`. Only the body of `@grant` may turn its inside into an `Au`. The front end types every function, contract, measure and test with the seals, refuses the module with `E_SEALED` and the place, and then takes the seals out, so the functions are byte for byte those of the program with `type`. Anybody can read a sealed value as what is inside, which keeps all operators usable. A module whose functions name sealed types carries a text with their declarations and signatures, and an import checks the importer against it, also over several modules and under other names.

**What it doesn't cover.** The check belongs to the source. In the finished module a sealed value looks like its inside, so a patch, a printed text and JSON are refused instead of being trusted, and a value from outside the program is taken as it is. Nothing is said about whether the maker itself is right.

**Measured.** 15 programs that use seals in every way the language has are proven and have the functions of their twins with `type`. 41 false twins are refused, and where the seal alone stands against one, the same text with `type` builds. The same holds for 7 importing modules and for the ways around the source.

**What got in the way while writing it.**

1. A recursive function can't be the step of a `fold` that it contains (`E_DIVERGE`), even with a measure that shrinks. Three helpers with a fixed number of rounds stand where one function would do.
2. `O<[Id]>` isn't read: a list inside angle brackets needs the form `(O [Id])`, and the message speaks of an unclosed `<`.
3. `(ok x)` in an arm of an `if` inside a `let` takes the type of the function's result, not that of the other arm.

**Proposals, unsigned.**

- *A sealed value keeps its maker's promise.* If `grant` ends in `! (@ok $ret)`, every `Au` satisfies `@ok`, because nobody else makes one and values never change. Then `act` needs no `? (@ok $1)`, and its callers have nothing to show. Acceptance: the program above without the precondition proves `(@ok $1)` inside `act`; with a second maker that promises less it doesn't; a value from `run --call` is checked against the promise before the call.
- *Patches that carry types.* Let `patch` take `.bfc` text for the functions that it changes and check them against the table of the module. Acceptance: the false twins of `tests/guarantee_seals.py` are refused as patches, the true ones are taken, and no module has to be built from its whole source to change one function.
- *Lists inside angle brackets.* Read `O<[Id]>` and `R<S,[I]>` like `(O [Id])`. Acceptance: both spellings give one program id, and the message about `<` only comes where one is missing.
