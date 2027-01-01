Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Derive countdown observations from the strict artifact | A separate recurrence and finite guest observations could agree even if a different instruction ran on another input. | Let BAIFAI certify each loaded region against a result, ordered effects and resource contract, then compose the certificates across recursive calls. Require the [relay test](../../tests/relay_execution.py) to reject stale instructions, jumps, ranks and charges. | Open. An external Lean test covers two functions of artifact 4de8a9621698. The guest checker does not produce this certificate. |

The [proof](../../tests/relay_execution.lean) uses the inspected instructions
for preconditions, the decreasing measure, bodies and postconditions. For
nonnegative signed count n and any signed 64-bit payload v, the caller
returns v and emits n down to 1 followed by v. The run requires n + 2
logical frames, 8n + 8 steps and 5n + 9 contract steps. The exact signed
clock debit is 13n + 17. The result assumes enabled contracts, authorized
integer output and sufficient space. The admission check uses final totals.
It does not describe failure timing or partial output. The inspector,
translation and calling convention remain trusted. This does not establish
loader or interpreter equivalence for arbitrary programs.

The Apple silicon run checked 19 results and rejected 19 typed changes at
the original region claims. The first run had deprecated tactic names.
The second failed on a redundant tactic and absent cast lemmas. Removing
those fixed the third. The fourth included fresh inspection and controls.
Their logs used 560, 314, 215 and 41 visible o200k_base tokens respectively.
The harness and Lean source used 2923 and 3157. Provider totals are
unavailable. Unsigned.
