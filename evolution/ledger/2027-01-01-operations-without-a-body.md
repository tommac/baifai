Demand: what-a-verdict-rests-on

# What a machine does is declared, not invented

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| What a machine does is declared, not invented | A register, an instruction or a linked function needed a body to be called from BAIFAI. People wrote one that only keeps it apart from the others, and the prover believed it. Statements that are false on the real machine were certified. | Let a declaration without a body carry a promise, let proofs use only that, and let the reply name what it assumed. Test that each claim beyond the promise is refused, and that the machine code of programs stays the same. | Implemented as `op`, in the section "Operations of a machine" of [the front end](../../toolchain/compact.bfc), with the [operation suite](../../tests/guarantee_ops.py). Not in a release. |

**Observation.** `fn dev.up(I)->I:$0` stands for an instruction that the backend puts in its place. `fn go(I)->B ! $ret:(== (@dev.up $0) $0)` was then "total-proven", whatever the instruction does. BAIFAI's own runtime has 37 such functions.

**What was built.**

```text
op dev.depth(I)->I ! (& (>= $ret 1) (<= $ret 1024))
op dev.status(I)->I eff(rand)
```

A call is checked against `?`, and `!` is all that is known of the result. Without an effect the same arguments give the same result, with one each call gives a new one. The reply lists the operations under `assumed`, `total_proven` is `false`, and the text says "proven if N operations keep their promises". An edit under an operator's pin can't bring one in, also not as the new body of a function with the same contract. A promise that no result can keep is refused, because everything follows from it. A test that reaches an operation fails, so that tests can't be switched off by calling one. The format of a module didn't change: an operation is a function with a hole that has a number of its own, and older tools take the module for an unfinished one.

**What it doesn't cover.** Whether a machine keeps its promise, and that it returns. A promise that is impossible only for some arguments is found for the numbers in its contract, the numbers next to zero and the largest and smallest ones, not for all. Nobody is made to use `op`: an invented body is still a function like any other.

**Measured.** In 3,024 random claims that go beyond a promise by one, compared with all results that a machine could give, none was proven. Of 1,512 that hold, 1,469 were. 13 programs are taken and 20 refused, and 7 of these are proven with an invented body, which is the old error. With all 37 stand-ins of the runtime as `op`, the `baifai` command has the same 1,096,417 instructions in 5,537 functions, and only addresses of data differ, because the texts of the invented bodies are gone. In the supervisor of an OS, 160 functions stand for the machine. As `op` they give the same image byte for byte. 74 other functions are no longer proven, because their proofs rested on invented bodies, and 253 of 270 reported counterexamples are gone, because they showed what the invented bodies do.

**What got in the way while writing it.**

1. The first check for impossible promises found one in every operation that had only a precondition. Its helper function wasn't in the module, and the prover then took its postcondition for `true`. A lookup with a default hid that. A reader of the map would have been told by `O<T>`.
2. Records of six to twelve numbered fields: the check for pinned edits first read `.9`, the postcondition, instead of `.10`, the body. Both have the same type, so nothing refused it. A test did.

**Proposals, unsigned.**

- *Answers for a test.* A test can give the results of an operation, as mocks do for effects: `test t mock(dev.depth 64):...`. Each given result is checked against the promise. Acceptance: a function that calls an `op` can be tested without an extra parameter, and a mock that breaks the promise is an error.
- *Point out an invented body.* A build lists functions whose body a backend never uses, as far as the backend gives their names. Acceptance: the 37 stand-ins of the runtime are listed before they are changed, and none after.
- *The runtime's own stand-ins.* They become `op` after the next release, since the compiler that builds the toolchain has to know the form. Acceptance: the same instructions as today.
- *A default that is never taken silently.* `(get_sure m k)` traps or asks for a proof where `get_or` with an empty record would go on. Acceptance: the first fault above is an error at the lookup.
- *Names for the fields of a record*, as proposed before: the second fault above is another case.
