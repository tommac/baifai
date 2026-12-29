# Origin-bearing source text

## Observation

Implementing `__FILE__` and `__LINE__` required threading a separate path, base line, and relativity flag through macro rescanning, argument expansion, conditionals, and generated includes. Tokens contain only byte offsets, while replacement strings contain no origin. A compatibility wrapper using `a.c` can therefore type-check and silently report the wrong file or line whenever one call site omits the parallel context.

## Proposal

Add a standard origin-bearing `Source` scalar with explicit operations for construction, byte slicing, line lookup, and rebasing. A slice retains its resolved path and the base line corresponding to its first byte; a relative offset within the slice determines later lines. Rebase operations explicitly select invocation, replacement-body, or fixed-line semantics. Make lexer tokens reference their originating `Source` rather than an unlabelled byte position, and require an explicit lossy conversion to plain `Bytes` for interfaces that do not need provenance. Do not implicitly combine source values with different origins.

## Acceptance test

Compile a guide program that slices a multiline `Source`, rescans an object-like replacement, and expands a multiline function-like invocation. Host and guest runs must report the original path, each argument's own line, and the closing-parenthesis line without a separate parallel location argument. Omitting provenance or mixing two origins must fail at compile time; explicit fixed-line rebasing must produce identical results on both compilers. Existing plain `Bytes` programs and `make guide` remain unchanged.

Status: proposal unsigned and unimplemented; signed population unchanged.
