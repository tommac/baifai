Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Separate a bounded search from a negative answer | Under review at `041d04b099`, each typed command accepted five wrong assertions on 22 cases. In the repaired development guest all 114 distinct cases across three sets agreed with the ordinary oracle. Both typed commands refused all 114 before any assertions ran. All 700 recorded decisions and output digests matched. | Make the remaining work and the unresolved source set machine-readable. Keep both possible verdicts for each mutation, and add one independent positive case per rule. Require zero wrong acceptances, all original typed decisions and a measured increase in correct typed completions before granting broader coverage. | Unsigned. Targeted guest evidence only. No claim of complete alias analysis. |

## Which bytes and what they show

The short interpreter has SHA-256 `17d4835c5413ea440f9119320bc80f7d9663c447e8a7399be79e15235d54c223`. On the frozen replay it kept 371 typed and 329 untyped decisions. Outcomes remain 460 right, 235 recorded as running and five refused. These are separate classifications. Running alone does not earn correct completion.

The standalone used in the targeted probes has SHA-256 `4a7b8baedf211168952457840db8402fbd6f40f0419494810b90b271507f3843`. It used a previously built guest driver. Every negative typed outcome in the 114 inputs below reported `E_SHORT_LOWER`, `written.status=not_run`, an empty artifact digest and no emitted image. All 57 correct assertions were therefore also refused. A refusal does not count as a successful implementation. The disjoint map control remains a required typed success. The ordinary run agreed on each pair with its designated answer. The 62 and 30 input extensions were also checked by executing the generated expressions in CPython.

A separate development rebuild produced two identical standalone stages, digest `050b320882b589733d2f98711add059466e5605f670a873b908ea08316758f32`, from the guest seed `e1ecab6985814e6b205fd3bec2028c1e03b266cdecf5625962798b85ef128beb`. The short bytecode and standalone source matched the probe build. The guide, guarantees, negative controls and scripted forty-case trial passed there. This is not a release or an independent provider evaluation. No VM or native refinement follows from those checks.

## Cost and rejected attempts

Counts use tiktoken 0.12.0, o200k_base, visible text. Each four-number sequence gives program text once, ordinary replies, check replies and compile replies. Count the program three times for three separate submissions. No provider token or billing data was collected.

- Earlier 22 inputs, 2,988 / 264 / 4,818 / 4,818. Five wrong successes per typed command.
- Initial bounded search and the final 22-input replay, each 2,988 / 264 / 5,049 / 5,049.
- Additional 62 placements, removals, copies and boundaries, 8,276 / 734 / 14,969 / 14,969.
- Additional 30 repeated elements, slices and nested containers, 2,140 / 390 / 6,758 / 6,758.

The initial generate step failed without its bootstrap files. Retain that failure. One spot check and a nine-case subset cost 2,044 / 51 and 7,876 / 461 visible input and retained reply tokens. Instrumented traces on four, seven and thirteen cases cost 4,205 / 602, 6,241 / 860 and 10,614 / 1,060. The focused replays each used 10,614 input tokens. Reply counts cover only retained text and are lower bounds where diagnostics were clipped. Successful lowering prints nothing. Counts of cumulative patches overlap.

1. [Explicit search cutoff](2026-12-31-alias-shortfall.md). Lost thirteen typed decisions. The patch used 8,004 tokens.
2. [Unknown type suffix](2026-12-31-alias-unknown-tail.md). Recovered zero. 234 reply tokens and 9,259 patch tokens.
3. [Possible writes](2026-12-31-alias-write-set.md). Recovered zero. 234 reply tokens and 9,574 patch tokens.
4. [Separate source depth](2026-12-31-alias-depth.md). Recovered two. 198 reply tokens and 10,393 patch tokens.
5. [Constructor check](2026-12-31-alias-disjoint.md). Recovered nine. 72 reply tokens and 10,739 patch tokens.
6. [Tuple traversal](2026-12-31-alias-tuple-fuel.md). The editor rejected an unmatched delimiter before modification. The corrected instrumented run recovered nine. 10,959 patch tokens.
7. [Proper parts and ordering](2026-12-31-alias-proper-part.md). Recovered thirteen. Zero reply tokens and 11,959 patch tokens.
8. [Display and failure text](2026-12-31-alias-display.md). The build patch used 13,000 tokens before the extra tests, guide and ledger.

The type argument applies only to resolved, finite shapes represented by the compiler. Deep changes, unknown parameters, partial types and incompatible observations cannot establish independence. Interprocedural summaries of repeated elements use separate fixed search bounds. The generated probes cover particular paths, not all possible calls.
