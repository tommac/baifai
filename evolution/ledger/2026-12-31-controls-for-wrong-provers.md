Demand: planted-faults

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Ask of every rule of the prover who would notice if it were wrong | 20 provers were built, each [with one rule of 2.3.0 broken](../../tests/wrong_provers.py). The 114 stored controls and the tests with the newer rules noticed 14 of them, six only because a sample happened to fail. Nothing noticed a literal branch that takes the other arm, two calls with effects taken for equal, operands of a quotient confused between body and contract, the range of inputs read from one way through a precondition, and the last input or the last variant of a sum left out. 18 small programs now expose all 20, and the released prover and the command of 2.2.0 refuse all 18. | `baifai faults` plants faults in a program and says which no test notices. Let it do the same for the prover's rules, with the stored controls as its tests, so that a new rule without a control is named by the command itself. Test: for the 20 rules here it must name the control that notices each, and with that control left out it must name the rule. | The controls and `make wrong-provers` are in. The command is proposed |

What made the controls work:

- **Keep samples away.** A wrong proof that a random input overrules looks like a correct refusal. Most controls go wrong only where `$2` equals a multiple of a hash of `$3`, or in a function with an effect, which gets no sample.
- **One value decides.** A rule about "all inputs" is only tested by a program that goes wrong at the last one.
- **Two ways in both orders.** A rule that reads one way through a precondition is right for half of the programs. One control goes wrong in the first range and one in the second.

More random programs are no substitute. In 694 random functions, the six provers that nothing noticed gave the same verdicts as the released one. No visible tokens were counted for this iteration.
