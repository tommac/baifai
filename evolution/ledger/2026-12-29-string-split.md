# Checked string splitting

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

Parsing an explicit macOS deployment target required a new `driver_version_parts` fold with separate byte offsets and a final-field append merely to split `10.4.11` on dots. The guide already shows every agent copying a similar splitter. Reimplementing it makes empty-component preservation, byte indexing, and UTF-8 boundaries independent responsibilities of each caller instead of one checked operation.

## Proposal

Add `str_split text separator` returning `R<S,[S]>`. A nonempty separator splits at every nonoverlapping occurrence and preserves empty leading, trailing, and adjacent fields; absent separators return a singleton and empty input returns a singleton empty field. An empty separator is an explicit error. Because both operands are valid UTF-8 and matching uses the separator's complete byte sequence, every result remains valid UTF-8. Specify host and guest resource limits and evaluation behavior consistently.

## Acceptance test

A guide program checks `10.4.11` as `10`, `4`, `11`; `.4`, `10.`, and `10..4` retain their empty fields; empty input, absent separators, multi-byte separators, overlapping occurrences, and empty separators cover the boundaries. Replace `driver_version_parts` with the operation and require the existing deployment-version acceptance and rejection tests to pass unchanged. Host and guest modules must agree on all results and diagnostics without changing unrelated programs.
