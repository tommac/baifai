# Specialized lookup for closed tables

## Observation

The predefined-macro table continues to grow with target capability entries. `pmacro_find` starts every lookup at index zero and delegates to recursive `pmacro_find_from`, so each expansion scans an immutable list whose keys are all known in the source. BAIFAI exposes maps, but rewriting every generated table and lookup by hand loses the direct first-match rule and adds construction plumbing.

## Proposal

Add a generic `lookup_first` operation for immutable lists with a pure key projection. It returns the first matching entry or `none`, preserving current recursive-list behavior even when keys repeat. Where the list and projected keys are closed literals, the compiler may specialize the operation to a checked lookup structure without changing program identity semantics or evaluation of user code. Open and computed lists retain the ordinary linear behavior unless an explicit immutable index is requested.

This is distinct from sharing a module constant or diagnosing duplicate keys: the operation must remain correct for both shared and independently constructed tables, and duplicates retain first-match behavior.

## Acceptance test

A guide program looks up present, absent, empty-string, UTF-8, and duplicate keys and agrees with the existing recursive helper for every case. Host and guest builds return identical values for open and closed tables. A measured predefined-macro benchmark reports steps and allocations before and after specialization, with no regression in expansion results. `make guide` covers first-match behavior and proves that failed lookups return `none` rather than a default entry.

Status: proposal unsigned and unimplemented; signed population unchanged.
