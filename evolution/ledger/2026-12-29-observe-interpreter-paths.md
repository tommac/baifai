# Observe which interpreter implementation handled an operation

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Observe which interpreter implementation handled an operation | Small additions skipped the changed arithmetic helper. | Report the executed implementation. Require both inline and checked cases without changing steps. | Fault controls tested. Operation counters open. Unsigned. |

## Observation

A scratch change to `checked_add_i64` in a temporary VM copy left
`(+ 7 3)` at 10. A second probe passed those operands through a function
and still got 10. Both reached `vm_try_fast_inst`. The changed helper
handled neither. With the first operand raised to 2⁶², the changed helper
returned 4611686018427387901 instead of 4611686018427387907. Both paths
implement the same guest instruction. Trace recording disables the fast
path, so replaying a trace can change which implementation runs.

## Local controls

Run `python3 -B tests/guarantee_faults.py target/cli/baifai target/baifai/rebuilt.bf`.
The test harness exercises the actual guest gates. Each interpreter copy
is compiled with the guest and run inside the original VM. The operator
module stays at SHA-256
`49077896a47fea7703e78bc344da30f7a82bd5c95e89cf3c1c64ae865fe44552`.
The unchanged interpreter passes all three tests. Replacing division with
remainder in the inline path changes −7 divided by 3 from −2 to −1.
Swapping the checked addition or subtraction separately changes the
large result. Each change fails exactly the expected assertion and
returns both operands in the witness.

With command `f6e47b256f0c` and guest `e1ecab698581`, two runs caught 30
faults across ten classes. The second also checked that every edit could
be applied without the gate, and that each refused compiler output had
the digest of the wrong comparison compiled separately and run on equal
operands. The two reports were identical. A separate recovery drill
accepted a substituted program against its own base, refused it against
the original pin and restored the saved artifact. The restored program
passed a fresh total check and returned −7 again after the substitute
returned 42. This was a local exercise on disposable files. Independent
fault planting, a release rollback and VM refinement remain open.

Visible source snapshots measured with `o200k_base` took 51 and 94 tokens
for the two ineffective arithmetic probes, 75 for the final operator
fixture, 54 for the shared guest wrapper, and 3,764 and 4,001 for the two
test harness versions. These counts exclude exploratory shell commands,
reused fixtures, tool output and prompts. Provider totals are unavailable.

## Proposed language improvement and acceptance test

Allow a BAIFAI test run to request counts by operation and interpreter
implementation without enabling the trace or changing the guest step
budget. Include the interpreter identity in those observations. Run one
small and one large addition in the same module and require one inline
and one checked addition. Require identical values, step counts and
resource failures with observation on and off. Mutating just one
implementation must fail only the corresponding case.

Status: the local fault controls passed. Implementation counts remain
an unsigned proposal. No signed population change.
