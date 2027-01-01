Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Reproduce an unchanged proof image | All 11 functions proved and eight Beacon tests passed, but one changed solver shortened the certified image by eight bytes. | Report the first certificate change, including the alias and both solver names, before accepting a rebuilt application. Require identical node coverage and both digests. | The build test checks Beacon. A general guest comparison remains open. Unsigned. |

# Reproduce the certificates as well as the program

Linux job 164779606893 stopped at byte 13. With the three-dependency
threshold the proof of `route` used total SSA composition before ADT
scalarization. Both the program ID and the raw guest image matched.
The new certified digest began with `d4d52d66`. The first-stage guest
restored all 9,660 bytes under the existing `bfbb4d84` pin by keeping the
original tactic order through three dependencies. The early path still
applies to the six-callee parser.

The local build check rejected the original mismatch by alias, a missing
or duplicated row, a different guest, a truncated image and a claimed
verdict. The standalone comparison still runs independently. Exercise a
future BAIFAI comparison on these six failures and on the exact image.
Do not infer correctness from identical certificates.

The initial code and test diff used 675 visible o200k_base tokens.
The failing build report used 1,230. Provider totals are unavailable.
