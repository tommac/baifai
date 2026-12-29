# Source-fresh module execution

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

A direct compiler fixture run used an old native compiler after `toolchain/cc.bfc` changed and reported a preprocessing failure that disappeared after the required guest rebuild. The strict harness records the candidate binary hash, but the ordinary `baifai run module.bf` path has no option that checks the module against the source file an agent believes it is testing. This makes a stale result look like a defect in the current edit.

## Proposal

Record an optional source-content digest in compiled module metadata and add `baifai run MODULE.bf --require-source FILE.bfc`. The command must refuse execution with a distinct stale-module diagnostic when the file is absent, its digest differs, or the module has no source digest. It must not rebuild implicitly, substitute another compiler, or execute any tests after a failed check. A match leaves ordinary test selection, capabilities, limits, and results unchanged. The source digest is freshness evidence only, not proof of semantic equivalence or a replacement for content-addressed function identities.

## Acceptance test

Build a guide module, verify that `run --require-source` accepts the original source, then change one literal and verify that no test runs and the diagnostic reports both digests. Rebuild and verify acceptance again. Cover missing source, missing metadata, formatting-only changes, and a module compiled from multiple inputs. Host and guest commands must produce the same freshness decision and diagnostic. Existing `run MODULE.bf` behavior remains unchanged, and `make guide` covers the new checks.
