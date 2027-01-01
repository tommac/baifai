Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Credit only complete evidence | Guest `aef63b246141e202a4dd9630698ee011c813b2fd765fa0847000c5b953c41275` refuses both sides of the 42-write pair before testing or writing. On 72 other distinct inputs it accepted no wrong answer, accepted 12 correct typed assertions and conservatively refused 24. Both typed commands agreed. Ordinary execution matched all 72. All 700 records matched, including the 371 typed decisions. | Retain an explicit traced value for each cursor and shared reference. Measure the total cost per correct edit including conservative refusals. Require the 42-write alternative to fail in check and compile, preserve the source and leave no image. Test cycles and work-list exhaustion separately. | Unsigned. The checks are finite. |

The released 2.3.0 Mac executable (SHA-256 `05a5f7a4cf939856be4207924b5630f917e13c7dd821f1e4ee111fb69ae70d23`) accepted six wrong assertions in ordinary mode and ten each in typed check and compile on the 50-program set in the [earlier log](2026-12-31-generator-consumption.md). These are overlapping targeted controls. The later Mac development guest `c8564a19ed55cab0585b23c1af6453fd4de723eb3399c315d6ad21807e93ef2b` was the subject of the separate 12-pair alias review. Guest `8693fae117c013410d73d7831c5465f6b56a1cf1175c010d6a15b31ec4e604a2` accepted the wrong 42-write result. Neither is a release. They estimate no population rate. Short tests and typed checking do not prove intent or end-to-end execution. Successful compile here means a digest-matched artifact and the recorded assertion outcome. It skips exploration.

Visible tokens measured with tiktoken 0.12.0 and o200k_base include inputs, stdout and stderr of the finite probes, including failures. Provider totals are unavailable.

### Earlier attempts

1. [Consume only the requested values](2026-12-31-early-consumption.md)
2. [Follow a mutable value through a stored reference](2026-12-31-stored-reference.md)
3. [Distinguish a token from its spelling](2026-12-31-literal-identity.md)
4. [Read after an aggregate update](2026-12-31-aggregate-sharing.md)
5. [Preserve a producer inside one pass](2026-12-31-order-of-keys.md)
6. [Stream extrema and specialize a filtered reduction](2026-12-31-filter-then-project.md)
7. [Preserve the winning pair in nested loops](2026-12-31-nested-reductions.md)
8. [Separate binding from capture](2026-12-31-capture-review.md)
9. [Name the lost guarantee](2026-12-31-consumer-refusal.md)
10. [Account for effects during source tracking](2026-12-31-alias-walk-effects.md)
11. [Follow moved elements and copies between keys](2026-12-31-moving-references.md)

### Visible token counts

Each row shows source, plain reply, typed check and typed compile, in that order.

- First 90 cases (2,753 / 1,528 / 16,977 / 16,977)
- 80 additional expressions (2,361 / 998 / 14,855 / 14,855)
- 63 value and escape cases (1,772 / 883 / 12,017 / 12,017)
- 195 value, read and alias cases (7,325 / 2,833 / 42,292 / 42,142)
- 60 ordering and capture probes (2,075 / 865 / 11,441 / 11,441)
- First 56 extrema and filter cases (1,888 / 836 / 10,649 / 10,649)
- Revised 56 extrema and filter cases (1,888 / 836 / 10,577 / 10,577)
- Revised 195 mutable, read and value cases (7,325 / 2,833 / 42,276 / 42,126)
- Revised 80 additional expressions (2,361 / 998 / 14,846 / 14,846)
- Revised 60 ordering and capture cases (2,075 / 859 / 11,435 / 11,435)
- Revised 90 cases (2,753 / 1,528 / 17,000 / 17,000)
- Other reducer review, 24 controls (858 / 350 / 4,555 / 4,555)
- Other alias review, 24 controls (1,244 / 288 / 5,362 / 5,362)
- Repeated write, failing pair (1,232 / 24 / 372 / 372)
- Revised 42-write pair (1,232 / 24 / 401 / 401)
- Follow-up on 72 distinct sources (3,638 / 922 / 16,237 / 16,237)

### Where the evidence ends

The development build passed the 19 paired verdicts and 55 pairs covering consumers or shared values. The exhaustion result covers the two bounds on the direct origin search in `al_chain2`. An exhausted search cannot establish independence. The input that exceeded the bound had 42 writes to one map key. Of the 72 additional programs, two positive and two negative cases reuse labels for a negative index. All source digests are distinct.

Other bounded searches need separate controls. In particular test extraction through `pop` after many writes, a forced stop during related-place discovery and deeply wrapped values. Check for lost origins after the last permitted step in each walk. A finite set of correct refusals gives no guarantee about arbitrary sharing or about a different entry point.
