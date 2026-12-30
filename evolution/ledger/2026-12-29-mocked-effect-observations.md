# Mocked effect observations

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The `__has_include` tests use mocked files to check selected branches and exact dependency lists. Those results cannot distinguish a skipped branch that performed no lookup from one that performed a lookup and discarded its result. They also cannot directly show that include search stopped at the first readable candidate. Missing-path attempts are especially invisible because no mocked value exists to consume. Adding a host logging effect would change permissions and would not provide deterministic per-test evidence.

## Proposal

Add an opt-in test-mock trace for effect operations, beginning with `fs.read`. A traced test's JSON result carries an ordered `mock_events` list; each filesystem entry records the operation, requested path, and found/missing outcome, including unsuccessful candidates. The trace is test metadata, not a new program effect, and cannot grant a capability or alter the mocked result. Normal execution, module identity, resource limits, and untracked JSON remain unchanged. Selection of a single test must report only that test's events.

## Acceptance test

Run one module with active, missing, repeated, and skipped `__has_include` conditions under traced mocks. Require the exact ordered candidate paths and outcomes, prove that a first-hit search emits no later candidate events, prove that skipped and unevaluated branches emit none, and show repeated probes separately even when dependency output deduplicates them. Verify that tracing does not change the `.bf` bytes or test outcomes, untraced replies have no event list, and an unmocked capability is still refused. Host and guest runs must agree.

## Compiler implementation evidence

The `__has_include` slice reuses the ordinary include parser and ordered search candidates, supports direct and macro-generated conditional forms, rejects malformed uses, and threads first-discovery dependency state through conditional transitions. Successful probes retain resolved paths and system classification without expanding the header; skipped and unevaluated branches retain no dependency. Direct mocked assertions cover values, errors, relative and system lookup, wrappers, and deduplication. C and C++ fixtures additionally prove that probed header definitions do not leak.

Guest self-build with cross-checking passed; the compiler remains tested rather than formally proven (`total_proven:false`). Native compiler SHA-256: `31b690dc78e44f652eab649fd5548c199d9d2b3383f1ddd20f4a4be16e91087f`.

Validation passed 93 BAIFAI unit tests, 155 end-to-end cases, 108 differential programs, 43 differential rejections, 37 driver cases, and 80 exact dependency scenarios. The unchanged strict comparison reported 64 of 64 agreements and zero faults (63 matches and one allowed refusal). The separate Lean gate passed 10 theorems with no `sorryAx` or nonstandard axioms; those theorems cover only the existing record-layout and name-resolution models, not `__has_include`, preprocessing semantics, or emitted assembly.
