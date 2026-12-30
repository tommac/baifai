| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Carry a remainder bound into checked subtraction | A positive dividend in 180 through 898 reduced modulo 360 was reported as MIN through MAX before subtraction of 179. The range was lost in both 2.2.0 and the e72a054 guest. A downstream clamp cannot authorize an earlier overflow. | Derive and independently check a bound for a positive constant divisor and nonnegative dividend. Include zero, exact multiples, signed operands, a zero divisor, MIN divided by minus one and true overflow after subtraction. Keep every real trap and boundary witness. Run the proof, mutation and whole compatibility suites before promotion. | Unsigned observation. No verifier, arithmetic, proof requirement or limit changed. |

Do not generalize a passing set of examples to a proof. A remainder has to
use the exact division semantics at the current target. If its sign,
divisor or trap behavior is unresolved, keep the original uncertainty.
