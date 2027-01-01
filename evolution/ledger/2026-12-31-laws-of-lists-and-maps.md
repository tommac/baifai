Demand: equal-values

# Laws of lists, maps and remainders

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Laws of lists, maps and remainders | The prover refused true claims such as: a list equals itself, a list is one longer after `list_push`, a remainder is smaller than its divisor, what `map_put` wrote is read back. To get a proof, programs tested their own result and returned something else if it was wrong, and the advice in the reply said so too. A mistake in the computation was then proven as well. | Teach the verifier these laws, and name a proof that rests only on a test of the own result. Prove 20 [laws and refuse a false twin of each](../../tests/guarantee_laws.py), and evaluate every claim that it proves about [random programs](../../tests/guarantee_random.py) on thousands of other inputs. | Implemented as `tactic.linear` and `self_tested`. Unsigned. |

## Implementation and boundary

Lists, texts, byte strings and maps are described by their length, by how they were made and by what is known of their elements. Two values made in the same way from
the same parts are one value. Sums of several numbers are decided exactly over the integers, with a limit for the work. A call with an effect gives a new value each time.

Every proof now assumes that no length exceeds 2^62 − 1. The zones had allowed lengths up to 2^63 − 1, which no machine can hold. Therefore `(+ (list_len $0) 1)` is accepted.

The reply of a successful build names functions whose postcondition only a test or limit of their own result keeps. It doesn't refuse them, because a limit can be what the task asks for.

While the reasons for refusals were adapted, two weaknesses of the zones were found and removed. A conjunction of n parts took 2^n steps to refute, so many lists or a long
precondition ended the search. And `x >= 0` with `x != 0` didn't give `x >= 1`.

## Open

- The precondition of the step of a `map` isn't checked against a constant argument: `(map xs @div 10)` with `? (> $1 0)` on `div` isn't proven. Test: it is, and with `0` it is refused.
- `(some x)` inside a comparison needs its type although the other side has it: `(== (list_get xs 0) (some 1))`. Test: both orders compile to the same program as with the type.
- `O<(* I Inst)>` isn't read as an option of a tuple. The message speaks of `none` and not of the type. Test: it compiles, or the message names the bracket.
- Permutations, sorting and sums over a whole list have no laws yet.
