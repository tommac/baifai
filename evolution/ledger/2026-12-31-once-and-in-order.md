| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Work a value out once and in the written order | `check` accepted wrong assertions in seven kinds of programs that no earlier repair covered: the middle of a chain worked out twice, chains with `is` and `not in`, `a or xs.pop()` as a truth, a later failure before an earlier one, default values made anew by every call, `is` as equality, and `a[k] += xs.pop()`. `re.compile("(")` reported nothing in the ordinary mode. Of the 40 pairs in `tests/short_once.py` the public 2.3.0 took a wrong assertion in 25, in one mode or the other, and the development build before this change in 20, all with types. Now none is taken. 26 of the 40 right assertions have types. | Give the lowering a binding: a value that is worked out once and named, without a statement in front of the expression. The middle of a pure chain is still worked out twice. That is right but costs twice, and in a recursion `a < f(n - 1) < b` exponentially. Test: `f(n) = n < 1 or 0 < f(n - 1) < 2` with n = 40 ends within 10,000 steps in both modes. | Repaired on this branch. The proposal is open. Unsigned. |

## What was wrong

- **Chains.** `0 < xs.pop() < 5` became `0 < xs.pop() and xs.pop() < 5`. Both comparisons now share one node for the middle, and the lowering takes it out once, in front of the second comparison and only after the first has held. `a == b is c` and `a not in b == c` were read from the left as `(a == b) is c`.
- **Values of `or` and `and`.** When the second side takes something out of a list, the lowering went through a condition, and the value of the first side became a truth.
- **Failures.** What stood in front of `xs.pop()` was kept in a variable only if its value depended on it. Now it is also kept if it can fail.
- **Default values.** Every call that left one out worked it out again. Python makes it once. With types only values that can't fail and can't change are taken now.
- **`is`.** It was `==`. Types can't tell two equal lists apart, so it is refused except next to `none` and between numbers, texts or truths of one type.
- **Patterns.** `re.compile` stored any text. `re.match("(")` failed, but not in a way that `except re.error` catches. Both now give CPython 3.14's failure. Of 3,812 random patterns 3,799 have the same verdict and words. 12 right ones and one wrong one end the program, because they aren't known here. None is taken for the other kind. A backslash in front of a letter such as `é` matched nothing and now matches the letter.

## The boundary

The pairs are examples and no proof. What `is` says of two equal numbers or texts isn't defined by Python. Here they are one, and CPython can differ. Group references, atomic groups and possessive repetitions aren't here yet. They end the program and can't be caught, so that no program takes them for wrong patterns. Comprehensions, `next` and `try` around such a chain have no types.
