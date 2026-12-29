# First duplicate list element

## Observation

The predefined-macro table now spans many integer and floating-point families. Lookup returns one matching entry, so accidentally repeating a macro name can leave a well-typed table whose later definition is unreachable. BAIFAI can express duplicate detection with nested folds and equality, but every generated table then needs its own recursive checker and proof context.

## Proposal

Add a generic checked operation:

```text
list_first_duplicate([T])->O<T>
```

Return the first element, in input order, that occurred at any earlier position; return `none` when all elements are distinct. Use the existing structural equality semantics. The input remains immutable, and the operation must not reorder elements or silently compare only adjacent entries.

## Acceptance test

Cover empty, singleton, all-distinct, adjacent duplicates, separated duplicates, several duplicate groups, structured values, and strings with identical text at different addresses. Verify exact first-duplicate selection and `none` results, including a predefined-macro table keyed by name. Require host and guest equivalence, retain unchanged input evidence, and add the examples to `make guide`.

Status: proposal unsigned and unimplemented; signed population unchanged.
