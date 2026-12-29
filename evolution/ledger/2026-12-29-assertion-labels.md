# Assertion labels

## Observation

The GNU and C++ predefined-macro test contains several long expansion and conditional assertions. A failure identifies the test and its operands, but the agent must map a large token sequence back to the language and macro family before locating the defect. Splitting every group into a separate test would add repetitive setup and make small compatibility slices disproportionately expensive.

## Proposal

Allow an optional literal diagnostic label on assertions:

```text
(assert condition "GNU C++ exact expansion")
```

Successful assertions retain their current behavior. A failed assertion includes the label alongside the existing test name and operands; compilation and proof behavior do not change. Labels must be literal text so diagnostics require no effects or runtime formatting.

## Acceptance test

A guide module has passing and failing labeled assertions in one test. Host and guest runs report the exact label on failure, retain ordinary operand diagnostics, and leave unlabeled assertions compatible. Verify that labels introduce no effect requirements and do not alter proof results or test deduplication.

Status: proposal unsigned and unimplemented; signed population unchanged.
