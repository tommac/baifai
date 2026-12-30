# BAIFAI Clang replacement

## Status

**Incomplete.** The repository currently has an initial C/C++ subset compiler,
not a Clang replacement. This document is the acceptance contract for the
complete replacement requested on 2026-12-28.

The compatibility target is **LLVM/Clang 23.1.8**, tag
[`llvmorg-23.1.8`](https://github.com/llvm/llvm-project/releases/tag/llvmorg-23.1.8),
source commit `8bd1f7f0e77138b8a5a310dd1d74e74510aa32a3`.
[The machine-readable pin](../toolchain/clang_compat.json) also records the
annotated tag object and SHA-256 digests of the source and test-suite archives.
The locally installed Apple Clang is a development oracle, not the target
version and never part of the compiler implementation.

## Scope

Complete means the public Clang 23.1.8 driver and frontend behavior, the LLVM
23.1.8 optimization functionality needed by it, and all in-tree LLVM targets at
that revision. This includes all exposed language modes and extensions, ABIs,
object and debug formats, sanitizers, profiling, LTO, inline assembly, and
required runtime builtins. Experimental upstream features remain explicitly
experimental rather than being omitted.

Unrelated subprojects such as LLDB, Flang, and MLIR are not rewritten merely
because they share the upstream repository. Linker and platform integration is
included; replacing every operating-system linker or SDK is not. Any integration
with an external tool must match the pinned Clang driver's actual dependency and
must not put C or C++ compiler implementation into another language.

All compiler implementation, generators, checkers, and build tools must be
BAIFAI. Other languages are limited to test harnesses, differential oracles, and
Lean proofs. No current or historical Clang/LLVM object code or library may be
linked into the delivered compiler.

## Differential gates

`make clang-compat-check` runs the existing Lean and compiler gates, then builds
each valid fixture with both the BAIFAI compiler and the local Clang oracle. It
compares process status, standard output, and standard error, and requires both
compilers to reject each invalid fixture. The run records its oracle version and
individual results under `target/clang-compat/`.

Function-like macro and conditional support do not complete Phase 2; the pinned
preprocessor suites and the remaining features above are still required.

`cc-check` uses `target/cli/baifai` and the guest compiler at
`target/baifai/rebuilt.bf`; the guest command, compiler, native backend, and
native runtime are explicit Make prerequisites. A failed guest build stops the
check. The Rust host is permitted only for bootstrap and independent
cross-checks, never as a substitute for guest-built test artifacts.

The reviewed semantic gate is the unchanged strict comparison at
`.claude/worktrees/cc-compare-strict/tests/cc_compare.py`, run with
`CC_BAIFAI="$PWD/target/cc/cc"`. Its baseline at commit `1118ef1` was 16 of 64
programs agreeing with Clang or fairly refused, with 48 faults. These selected
cases are regression coverage, not a failure-rate estimate. Refusing valid C is
a fault except for the comparison's explicitly temporary allowances for static
locals, `_Bool`, and frames above 4 KB. Each of its nine causes gets a direct
BAIFAI test, execution coverage, variations against Clang, and a separate small
commit. The comparison records the candidate binary hash, platform, and Clang
version; Apple Clang remains only the development oracle.

The first Phase 1 driver increment supports `--help`, `--version`,
`-dumpmachine`, and multi-input `-S INPUT... [-o OUTPUT.s]`, with `-x c` or
`-x c++`, filename-based C/C++ selection, and Clang-style basename/default `.s`
output naming. As with Clang, `-o` is rejected for multiple assembly outputs.
`-fsyntax-only` checks one or more C/C++ inputs without emitting files and takes
precedence over `-S` in either option order; `-o` is accepted but unused in this
mode. Diagnostic wording and unused-option warnings are not yet fully matched.
`-M` and `-MM` emit make-style dependency rules and take precedence over both
compilation modes. They support multiple inputs, default basename `.o` targets,
standard output, `-o`, and joined or separate `-MF FILE`; `-MF` overrides `-o`.
Joined and separate `-MT TARGET` and `-MQ TARGET` are ordered and may repeat;
any explicit targets replace the default. `-MT` preserves its argument literally,
while `-MQ` and implicit targets use Clang's Make target escaping. Dependency
filenames use Clang's distinct Make filename escaping, including spaces, `#`,
`$`, and backslashes immediately before spaces. Rules use Clang's 75-column
wrapping threshold, continuation indentation, and separate target/dependency
column accounting. `-MP` appends one phony `header:` rule for every emitted
header other than the primary source, using Make filename escaping and no blank
separator lines; this also applies to dependency sidecars. `-MG` records an
unresolved include as its literal header name and continues instead of failing;
these generated dependencies remain user-classified even under a system parent
and participate in `-MP`. As in Clang, `-MG` requires `-M` or `-MM` and is
rejected with dependency sidecars. `-MV` switches dependency and phony-header
filenames to NMake/Jom quoting: spaces, tabs, `#`, and `$` are surrounded by
double quotes instead of Make escapes. Explicit and implicit targets retain Make
escaping, and `-MV` is accepted for dependency sidecars. Joined and separate
`-iquote DIR`, `-I DIR`, `-isystem DIR`,
and `-idirafter DIR` select header search directories. Quoted literal includes
try the containing file's directory, then `-iquote` directories; angled literal
includes skip both. Both then search all `-I`, `-isystem`, and `-idirafter`
directories in that class order, regardless of option order. Directories supplied
with `-idirafter` are system-classified like `-isystem`; `-iquote` directories
remain user-classified. Quoted and angled includes are walked recursively with depth-first
first-discovery ordering, duplicate suppression, cycle rejection, and a
200-level nesting guard. `-MM` and `-MMD` omit headers reached through system
directories, while `-M` and `-MD` retain them. The scanner ignores comments and
string literals. Macro-generated includes and active conditional branches use
the same preprocessor as primary compilation. `#include_next` resumes after the
ordered search-directory entry that supplied the current file; a header found
relative to its includer inherits that origin. Primary-file and unoriginated
absolute or explicit-relative uses restart from the beginning like Clang, but
their warnings are not yet emitted. Missing successors are fatal. During `-S`,
`-MD` and `-MMD` also emit
dependency sidecars while retaining assembly output. Default sidecars replace
the assembly output's final extension with `.d`, preserving an explicit output
directory. Without `-o`, the implicit basename assembly output places the
depfile in the working directory; `-MF` overrides the name. The dependency target
is the explicit `-o` assembly path, or the default `.o` target when `-o` is absent.
For `-M` and `-MM`, `-o` selects only the output file, not the target. Multiple
inputs are supported. Sidecar combinations with `-fsyntax-only`, `-M`, or `-MM`,
and sidecar options without a supported primary mode, are explicitly rejected.
Primary compilation now recursively expands literal quoted and angled includes
using the same search-path order as dependency generation. Expansion preserves
source before and after each directive, resolves each nested include from its
own containing directory, re-expands repeated unguarded includes, and accepts
empty headers. Canonical `#ifndef NAME` / `#define NAME` / `#endif` guards
without alternate branches support repeated, self, and mutual inclusion. A
recursive guarded re-entry is skipped only when `NAME` is defined; unguarded
cycles remain errors. `#pragma once` records the resolved header path and skips
later inclusion, including mutual recursive inclusion. Extra tokens after
`#pragma once` are accepted without the oracle's warning. Both mechanisms share
macro state with ordinary preprocessing and retain dependency entries and `-MP`
phony rules for skipped headers. Other pragmas remain explicit errors during
primary compilation and are ignored during dependency-only scanning. Include
cycles, nesting beyond 200 levels, missing files, and non-UTF-8 input are
rejected. `-MD` and `-MMD` sidecars therefore work with headers containing actual
C declarations and definitions. Missing headers are never synthesized during
primary compilation, including when dependency-only `-MG` exists. Object-like
`#define` and `#undef` are supported: replacement lists are token-expanded
recursively, empty replacements remove the identifier, macro state flows into
and back out of included files, and redefinition or `#undef` changes subsequent
uses. Direct recursive self-expansion is suppressed. Differential fixtures cover
nested replacements, header-defined macros, empty replacements, and
`#undef` followed by redefinition, both with and without dependency sidecars.
Function-like macros are supported with balanced argument parsing, argument
pre-expansion, parameter substitution, empty and zero-parameter calls, multiline
invocations, and the same recursive-self-expansion suppression as object-like
macros. Variadic definitions accept standard `...` and GNU named `args...` packs,
including omitted packs, trailing commas, comma-separated forwarding, and nested
argument pre-expansion. Standard packs substitute `__VA_ARGS__`; named packs
substitute their declared identifier, which may explicitly be `__VA_ARGS__`.
Otherwise `__VA_ARGS__` is not an alias for a named pack. `__VA_OPT__` handles
balanced parentheses, empty or omitted packs, stringizing, and token-pasting
placemarkers for either variadic form. Nested `__VA_OPT__` and object-like uses
are rejected. As in the development oracle, function-like nonvariadic uses expand
empty. Warnings for nonvariadic `__VA_OPT__` and GNU named variadic extensions are
not yet emitted. Function-like definitions and uses also flow through included
files and survive `#undef` and redefinition. Function-like macros support `#`
stringizing with whitespace normalization and backslash/quote escaping. Both
function-like and object-like replacements support `##` token pasting: operands
that are parameters remain unexpanded beside `##`, empty arguments act as
placemarkers, pasted tokens are validated and rescanned, and ordinary arguments
are pre-expanded. Misplaced `#` or `##` and pastes that do not form exactly one
preprocessing token are rejected. Nonliteral `#include` operands are expanded
with the current object-like and function-like macros, then parsed as quoted or
angled header forms. Expansion preserves token separation so angled header names
retain their spelling and accepts stringized and function-generated forms.
Empty, unquoted, and missing-header results are rejected. Literal and expanded
includes accept Clang's extra-token extension; its warning is not yet emitted.
Included files use the existing recursive search and macro-state flow. Literal and
macro-generated `#include_next` forms share that flow, retain dependency order
and system classification, and preserve include guards and `#pragma once`.
Unsupported pragmas during primary compilation and unsupported directives still
fail explicitly instead of being silently discarded.

`__FILE__` and `__LINE__` expand dynamically at each invocation, including in
conditional expressions and macro-generated includes. `__FILE__` is the current
resolved source path with quotes, backslashes, and control characters escaped as
a C string literal. Object-like replacement bodies retain the invocation line;
separate function arguments retain their own source lines; and a function-like
replacement body uses its invocation's closing-parenthesis line. Stringizing
continues to use raw argument tokens. Explicit redefinition replaces the dynamic
behavior, and `#undef` leaves the identifier unexpanded. Fixtures compare direct,
nested, header, generated-header, conditional, stringized, redefined, and
multiline behavior against Clang.

`#line` macro-expands its line number and optional filename operands, accepts
decimal digit separators and zero, and retains the current presumed filename
when no filename is given. It remaps `__LINE__` and `__FILE__` in ordinary
expansion, conditional expressions, and macro-generated include operands.
Included files start with their physical locations and restore the caller's
presumed location on return. Ordinary filenames support simple, octal,
hexadecimal, and universal-character escapes. Unicode escapes validate scalar
values and encode UTF-8; generated `__FILE__` literals use fixed-width octal
escapes for control and non-ASCII bytes. Non-UTF-8 filename results remain
pending. Extra tokens after a valid filename are accepted as in Clang.
Diagnostics for zero, large lines, leading zeroes, and extra tokens are not yet
emitted. Basic GNU `# NUMBER` and `# NUMBER "FILE"` markers share the same
source remapping. Marker flags `1` and `2` maintain a presumed include stack,
including across real header entry and return; an unmatched return is rejected.
Flag `3` selects system-header state, including with flags `1` and `2`; a marker
with a filename but without flag `3` selects non-system state. Included headers
inherit the selected state, so `-M` and `-MM` classify them accordingly. In C,
flag `4` after flag `3` selects extern-C system state, with the same dependency
classification as flag `3`; sequences with entry or return flags are supported.
A numeric marker without a filename preserves the current characteristic. C++
retains ordinary C++ name mangling and overloading in flag-4 regions, matching
Clang for both primary-file and included source; dependency-only C++ modes accept
the same markers. Other predefined macro interactions remain pending. Null
directives containing only `#`, whitespace, and comments are preserved as blank
source lines, including in skipped branches.

`__INCLUDE_LEVEL__` expands dynamically in C and C++ to the combined real and presumed include depth. The primary file starts at zero, nested and repeated includes use their actual depth, and returning restores the includer's value. GNU marker flags `1` and `2` push and pop presumed levels, while `#line` and filename-only remapping leave depth unchanged. A real include entered beneath markers is one level deeper than the parent's combined value; marker changes inside that header start from that combined depth and do not leak back to the caller. Direct, indirect, ordinary, and conditional expansion share this behavior. Fixtures cover both languages, nested and repeated headers, macro aliases, mixed real/presumed nesting, and return restoration.

`__BASE_FILE__` expands dynamically to the primary file's current presumed filename, initially using its driver-supplied path spelling. Direct and indirect expansion in nested real headers retain that primary value even across header-local `#line` and GNU marker directives. At physical primary depth zero and presumed marker depth zero, `#line` updates the base filename. Entering or nesting a presumed marker region leaves it unchanged; returning to marker depth zero adopts the return marker's filename. C and C++ fixtures compare the value passed from the primary file with nested-header expansion and cover primary remapping, nested marker regions, and return transitions.

`__has_include` is recognized by `defined`, `#ifdef`, and `#ifndef`, and evaluates to `1` or `0` in `#if` and `#elif`. Quoted and angled operands use the same containing-file, `-iquote`, `-I`, `-isystem`, and `-idirafter` lookup as ordinary includes. Object-like and function-like macro operands, nested operand expansion, function-like wrappers, and object-like aliases to those wrappers are supported. A probe does not include or expand the selected header. Successful probes add its resolved path once to dependency state, including nested relative probes; `-M` and `-MM` retain or omit it according to system classification and the including file's state. Conditions in skipped groups and unevaluated `#elif` branches perform no lookup and add no dependency. Missing files evaluate to zero; empty, unquoted, unterminated, extra-token, bare, and outside-conditional uses are rejected, although diagnostic wording is not yet matched. C and C++ fixtures cover repeated include guards, macro wrappers, nested relative lookup, missing files, and proof that probing does not import header definitions.

Other predefined macros remain pending.

The currently accepted default C selection defines `__STDC__` as `1`,
`__STDC_HOSTED__` as `1`, and `__STDC_VERSION__` as `201710L`, matching the
pinned driver's default `gnu17` selection without claiming complete C17
semantics. C++ defines the first two but not `__STDC_VERSION__`; its default
GNU C++17 selection defines `__cplusplus` as `201703L`, while C leaves it
undefined. Both languages define `__STDC_UTF_16__` and `__STDC_UTF_32__` as `1`.
The Apple Clang 21 oracle defaults to C++14, so its value comparison
uses explicit `-std=gnu++17` while the candidate retains the pinned default.
Compilation, dependency-only generation, and dependency sidecars use the same
per-input language selection. Explicit `-std` selections and target-dependent
hostedness remain pending.

The default AArch64 Darwin C and C++ driver profiles define `__block` as
`__attribute__((__blocks__(byref)))`, `__BLOCKS__` as `1`,
`__NO_MATH_ERRNO__` as `1`, `__FINITE_MATH_ONLY__` as `0`, `__NO_INLINE__` as
`1`, and `__HAVE_FUNCTION_MULTI_VERSIONING` as `1`. These follow Darwin's
blocks and math-errno defaults, O0 always-inline-only code generation, and the
AArch64 target's function-multi-versioning support. The default profiles leave
`__OPTIMIZE__`, `__OPTIMIZE_SIZE__`, `__FAST_MATH__`, and
`__FAST_RELAXED_MATH__` undefined. For explicit versioned macOS targets, the
pinned default defines `__SSP__` as `1` from 10.5 onward for user code, while
10.4 leaves it undefined; `__SSP_STRONG__` and `__SSP_ALL__` remain undefined.
Apple Clang 21 instead defines `__SSP__` even for the tested 10.4 targets, so
the deployment scenarios select expectations by compiler version. Explicit
`-fstack-protector`, `-fstack-protector-strong`, `-fstack-protector-all`, and
`-fno-stack-protector` select normal, strong, all-functions, or disabled macro
behavior respectively, with the last option winning even over a target default.
The selected mode reaches ordinary compilation, dependency sidecars, and
dependency-only preprocessing. These slices implement only the predefined
macros, not stack-protector instrumentation. Unversioned host and SDK
deployment inference and kernel or kext selection remain pending.

Joined and separate `-D NAME[=VALUE]` and `-U NAME` options are applied in
command-line order after predefined macros and before the primary source file.
A definition without `=` defaults to `1`; only the first `=` separates the name
from its replacement, and `NAME=` gives an empty replacement. Function-like
definitions use the same parameter, stringizing, token-pasting, and recursive
expansion machinery as source directives. Undefinition can remove predefined or
earlier command-line macros, and later definitions can redefine either. Macro
replacements stop at the first embedded newline or carriage return as in the
pinned driver, although its warning is not yet emitted. A body ending in a
backslash after any trailing whitespace receives Clang's protective
backslash-newline, preserving the original backslash through ordinary expansion
rather than treating it as a command-line line continuation. Stringization
escapes only quoted tokens and drops the final backslash of an odd-length
terminal run, as in the pinned implementation; its warning is not yet emitted.
Missing arguments,
non-identifier definitions, malformed parameter lists, and extra undefinition
tokens are errors. `--` continues to make all later arguments filenames. The
selected operations reach ordinary compilation, dependency sidecars, and
dependency-only preprocessing without being reapplied to included files.

Logical line splicing removes backslash-LF, backslash-CR, and backslash-CRLF
before tokenization while retaining original byte offsets. Identifiers, numbers,
and punctuators may cross a splice; spliced comment openers and closers, quoted
and character literals, directive names, and quoted or angled header names use
the resulting logical spelling. Line comments and preprocessor directives end at
the first unspliced physical newline, so a `#` after a splice does not begin a
new directive. Physical `__LINE__` accounting counts LF, CR, and CRLF correctly,
including separate macro argument lines. Differential fixtures cover execution,
literal includes, and dependency-only generation with all three newline forms;
the oracle's optional splice-related warnings are not yet reproduced.

For the supported AArch64 Darwin target, `__CHAR_BIT__` is `8`,
`__SIZEOF_SHORT__` is `2`, `__SIZEOF_INT__` is `4`, and `__SIZEOF_LONG__`,
`__SIZEOF_LONG_LONG__`, and `__SIZEOF_POINTER__` are `8`. Their replacement
strings are derived from the compiler's `scalar_size` layout function rather
than maintained as independent numbers. `__SCHAR_MAX__`, `__SHRT_MAX__`,
`__INT_MAX__`, `__LONG_MAX__`, and `__LONG_LONG_MAX__` are computed from those
sizes with a checked doubling recurrence; the last two retain Clang's `L` and
`LL` suffixes. The exact-width `__INT8_MAX__`, `__INT16_MAX__`, `__INT32_MAX__`,
`__INT64_MAX__`, `__UINT8_MAX__`, `__UINT16_MAX__`, `__UINT32_MAX__`, and
`__UINT64_MAX__` macros preserve Clang's decimal values and `LL`, `U`, and `ULL`
suffixes. All eight exact-width `TYPE` macros use the target's canonical type
spellings, including `long long int` and `long long unsigned int` for 64 bits.
Their 24 default-mode `FMT` macros preserve the exact `hh`, `h`, and `ll` format
strings for signed decimal and unsigned octal, decimal, and hexadecimal output.
The C23 binary `FMTb` / `FMTB` variants remain undefined in default C17 and C++17
modes. The AArch64 Darwin predefined-macro set does not define the
corresponding `__INTn_WIDTH__` or `__UINTn_WIDTH__` macros, so these remain
undefined and the fixtures check their absence. The exact-width `__INT8_C`,
`__INT16_C`, `__INT32_C`, `__INT64_C`, `__UINT8_C`, `__UINT16_C`,
`__UINT32_C`, and `__UINT64_C` function-like macros preserve their arguments,
except for Clang's `LL`, `U`, and `ULL` pastes on 64-bit signed, 32-bit unsigned,
and 64-bit unsigned constants respectively. All eight corresponding `C_SUFFIX`
macros are defined, including empty replacements for signed 8/16/32-bit and
unsigned 8/16-bit constants. This oracle defines no `__INTPTR_C`,
`__UINTPTR_C`, or corresponding suffix macros, so those remain undefined.
`__INTPTR_TYPE__` and
`__PTRDIFF_TYPE__` are `long int`; `__UINTPTR_TYPE__` and `__SIZE_TYPE__` are
`long unsigned int`. Their signed maxima retain `L`, their unsigned maxima retain
`UL`, and all four corresponding `WIDTH` macros are `64`. The `INTPTR` and
`PTRDIFF` signed format strings are `ld` / `li`; the `UINTPTR` and `SIZE`
unsigned format strings are `lX` / `lo` / `lu` / `lx`. Signed maxima and
widths are derived from the same target layout as the fundamental limits. The
fixtures also compile declarations using these aliases, including Clang's
canonical `long int` and `long unsigned int` specifier orders. The widest
integer aliases use those same spellings, 64-bit widths, and `L` / `UL` maxima.
`__INTMAX_C` and `__UINTMAX_C` paste those suffixes onto their arguments; the
corresponding `C_SUFFIX` and signed / unsigned `FMT` string macros preserve the
oracle's exact replacement tokens. `__WCHAR_TYPE__` and `__WINT_TYPE__` are `int`;
their maxima and `__SIG_ATOMIC_MAX__` are `2147483647`, with all three widths
`32`. The pinned target defines `__BITINT_MAXWIDTH__` as `128` through the
unmodified default `TargetInfo::getMaxBitIntWidth`, and defines
`__SIG_ATOMIC_MIN__`, `__WCHAR_MIN__`, and `__WINT_MIN__` as the exact symbolic
replacement `(-..._MAX__ - 1)`. Apple Clang 21 omits all three minima; exact
unit tests enforce the pinned Clang 23 behavior while the C and C++ differential
fixtures check that version difference. This target has no
`__SIG_ATOMIC_TYPE__` macro, so the candidate leaves it undefined. `__CHAR16_TYPE__` and `__CHAR32_TYPE__` are respectively `unsigned
short` and `unsigned int`. All four signed and unsigned least-width families
now provide their exact `TYPE`, `MAX`, and `FMT` replacements; signed entries
also provide `WIDTH`. The oracle does not define `__UINT_LEASTn_WIDTH__`, and
fixtures check those absences. Canonical `long long int` and `long long unsigned
int` declarations are accepted for the 64-bit aliases. The corresponding fast
families provide the same 44 exact replacements on this target, including signed
widths and no `__UINT_FASTn_WIDTH__` definitions. Floating-evaluation predefined
macros define `__FLT_RADIX__` as `2`, `__FLT_EVAL_METHOD__` as `0`, and both
`__FP_FAST_FMA` and `__FP_FAST_FMAF` as `1`. The evaluation-method macro is
visible during ordinary expansion although this Clang omits it from `-dM` output.
The oracle leaves `FLT_ROUNDS`, other fast-FMA variants, and the queried IEC
559 / 60559 feature macros undefined; unit and end-to-end fixtures check those
absences. Floating characteristics cover mantissa, decimal, and exponent ranges:
`float` uses `24 / 6 / 9 / (-125) / (-37) / 128 / 38`, while `double` and
`long double` use `53 / 15 / 17 / (-1021) / (-307) / 1024 / 308`. `__DECIMAL_DIG__`
expands through `__LDBL_DECIMAL_DIG__` to `17`. All three `HAS_DENORM` macros
expand to `1` despite omission from `-dM`; the `HAS_SUBNORM` variants remain
undefined. Fifteen floating-limit macros preserve the exact `MAX`, `MIN`,
`EPSILON`, `DENORM_MIN`, and `NORM_MAX` literal tokens for all three types,
including `F` / `L` suffixes and exponent signs. The `TRUE_MIN` and `NORM_MIN`
variants remain undefined. Fifteen half-precision definitions cover the
`FLT16` mantissa, decimal and exponent characteristics, denormal, infinity and
quiet-NaN support, and exact `MAX`, `MIN`, `EPSILON`, `DENORM_MIN`, and
`NORM_MAX` tokens with `F16` suffixes. The queried `FLT16_TRUE_MIN`,
`FLT16_NORM_MIN`, `FLT16_HAS_SUBNORM`, `FLT16_IS_IEC_60559`, and
`FLT16_EVAL_METHOD` variants remain undefined in both languages. Atomic macros
cover six memory orders with values `0` through `5`, all ten `CLANG_ATOMIC` and
ten `GCC_ATOMIC` lock-free queries with value `2`, and
`__GCC_ATOMIC_TEST_AND_SET_TRUEVAL` as `1`. Six internal scope macros define
`SYSTEM`, `DEVICE`, `WRKGRP`, `WVFRNT`, `SINGLE`, and `CLUSTR` as `0` through
`5`. Five OpenCL scope macros define `WORK_ITEM`, `WORK_GROUP`, `DEVICE`,
`ALL_SVM_DEVICES`, and `SUB_GROUP` as `0` through `4`. Both scope families are
available unconditionally in ordinary C and C++, not only in OpenCL. Apple Clang
21 omits `__MEMORY_SCOPE_CLUSTR`; exact unit tests enforce the pinned Clang 23
value while the C and C++ differential fixtures explicitly check that version
difference. The queried HLE, 128-bit, `char8_t`,
and floating-point lock-free extension variants remain undefined. Five
`__GCC_HAVE_SYNC_COMPARE_AND_SWAP_n` macros cover widths 1, 2, 4, 8, and 16
with value `1`; the unsuffixed and 32-byte variants remain undefined. All six
`float`, `double`, and `long double` `HAS_INFINITY` and `HAS_QUIET_NAN` macros
expand to `1`, while the queried `FLT128` variants remain undefined. Other
target, integer-alias, format, and floating-point macros remain pending. Target
layout also defines the three order
constants as `1234`, `4321`, and `3412`, expands `__BYTE_ORDER__` through
`__ORDER_LITTLE_ENDIAN__`, and sets `__LITTLE_ENDIAN__` to `1`.
`__BIGGEST_ALIGNMENT__` is `8`; `__REGISTER_PREFIX__` is defined with an empty
replacement and `__USER_LABEL_PREFIX__` with `_`; both PIC spellings are `2`.
The big-endian, PDP-endian, and PIE indicator variants remain undefined. Scalar
layout adds eight remaining `SIZEOF` definitions, six fundamental or pointer
`WIDTH` definitions, and both LP64 indicators. Their values match the target:
4-byte `float` and 16-byte `__int128`, 1-bit `bool`, and 64-bit pointers and
`long`. Unsupported `FLOAT16` / `BOOL` sizes, character and `INT128` widths,
and LP32 indicators remain undefined. Standard C environment support defines
`__STDC_NO_THREADS__` as `1` and the three `STDC_EMBED` results as `2`, `1`, and
`0`. Ten `FPCLASS` macros preserve exact four-digit hexadecimal tokens for
signaling and quiet NaNs, infinities, normal and subnormal values, and signed
zeros. Aggregate `FPCLASS_NAN` / `FPCLASS_INF`, `STDC_ISO_10646`, and
`STDC_MB_MIGHT_NEQ_WC` variants remain undefined. Source-derived Clang
identification defines `__llvm__` and `__clang__` as `1`, the version components
as `23` / `1` / `8`, and literal encodings as `UTF-8` / `UTF-32`. The canonical
build has no vendor or VCS repository metadata: `__clang_version__` is exactly
`"23.1.8 "`, retaining the trailing space required by the pinned macro builder,
and `__VERSION__` is `"Clang 23.1.8"`. Vendor / repository suffix generation
remains pending. Both languages also define `__PRAGMA_REDEFINE_EXTNAME`,
`__CONSTANT_CFSTRINGS__`, and `__OBJC_BOOL_IS_BOOL` as `1`; the pragma macro has
no trailing underscores, and the misspelled trailing-underscore variant remains
undefined. Apple Clang 21 uses different version values, so end-to-end checks
select target expectations through `__clang_major__` while unit tests always
enforce the pinned values. GNU compatibility macros in both
languages define `__GNUC__` / `__GNUC_MINOR__` / `__GNUC_PATCHLEVEL__` as
`4` / `2` / `1`, `__GXX_ABI_VERSION` as `1002`, both queried GCC assembler
capabilities as `1`, and constructive / destructive sizes as `64` / `256`.
C additionally defines `__GNUC_STDC_INLINE__` as `1`. GNU C++17 instead defines
`__GNUG__` as `4`, GNU inline, RTTI, experimental-C++0x, deprecation, exception,
`STDCPP_THREADS`, and `__GXX_WEAK__` indicators as `1`, `__private_extern__` as
`extern`, default new alignment as the exact token `16UL`, and the libstdc++
128-bit integer size / type pair as `128` / `__int128`. The type replacement is
checked only through preprocessing, not used as a C++ declaration. This target
leaves `__GXX_WEAK` without trailing underscores undefined in C++ and all
thirteen queried C++-only definitions absent in C; fixtures check those absences.
The pinned target defines 57 `__cpp_*` language feature-test macros with exact
replacement tokens, including `L` suffixes and post-C++17 extension values such
as `__cpp_pack_indexing` as `202311L` and `__cpp_structured_bindings` as
`202411L`. It uses `__cpp_named_character_escapes` as `202606L` and additionally
defines `__cpp_trivial_relocatability` as `202502L`; the development oracle
respectively reports `202207L` and omits that macro. Version-aware end-to-end
groups check every value and C defines none of the 57. This is preprocessor
compatibility only and does not claim implementation of the corresponding C++
semantics.
Baseline target support adds 33 language-independent definitions: AArch64 and
`arm64` identity, little-endian and small-code-model indicators, AArch64 SIMD,
`__APPLE__` and `__MACH__`, ARMv8.2 through v8.5 architecture indicators, 64-bit
A64 state and profile `'A'`, CLZ / division / FMA / unaligned / atomic features,
IEEE FP16 arguments and format, NEON with `0xE` floating-point capability,
AAPCS64, and four-byte minimal enums and `wchar_t`. Exact expansion tests retain
the character literal and `0xE` hexadecimal tokens. Big-endian, 32-bit ARM,
other code models, 32-bit calling conventions, DSP, MVE, and SVE variants remain
undefined. Twenty-three advanced definitions cover AES, BTI, complex arithmetic,
CRC32, combined crypto, directed rounding, dot products, three FP16 arithmetic
families, FRINT, JCVT, LDREX as exact token `0xF`, numeric max / min, pointer
authentication, QRDMX, RCPC, SHA2 / SHA3 / SHA512, the NEON SVE bridge, and ZA /
ZT0 state. Sixteen queried BF16, SVE2, SM4, integer / floating matrix, LS64,
MOPS, CSSC, SME, and default-PAUTH / BTI variants remain undefined. The SVE
bridge and streaming-state indicators therefore intentionally coexist with the
absence of SVE and SME feature indicators. Source-derived Apple and ACLE support
defines `__APPLE_CC__` as `6000`, `__DYNAMIC__` as `1`, `__ARM_ACLE` as `202420`,
`__FUNCTION_MULTI_VERSIONING_SUPPORT_LEVEL` as `202430`, and
`__ARM_PREFETCH_RANGE` as `1`. The non-Objective-C Apple path defines `__weak`
as `__attribute__((objc_gc(weak)))`, gives `__strong` and `__unsafe_unretained`
empty replacements, and leaves `__autoreleasing` undefined. Darwin also defines
`__nonnull`, `__null_unspecified`, and `__nullable` as `_Nonnull`,
`_Null_unspecified`, and `_Nullable`. Exact stringized execution fixtures cover
all six replacements in C and C++. The three-parameter `__ARM_ACLE_VERSION` macro
preserves the pinned parenthesized arithmetic replacement and is tested through
both exact expansion and conditional evaluation. `__STATIC__` remains undefined
in the default dynamic mode. Explicit `arm64-apple-macosxVERSION` targets accept
one to three numeric components, with major versions 10 through 99 and minor and
patch components 0 through 99. They define both
`__ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__` and
`__ENVIRONMENT_OS_VERSION_MIN_REQUIRED__`. Versions 10.0 through 10.9 use the
legacy four-digit encoding and clamp minor and patch to 9: 10.4, 10.4.11, and
10.9.12 produce 1040, 1049, and 1099. Newer versions use
`major * 10000 + minor * 100 + patch`: 10.10.12, 14.6.0, and 99.98.97 produce
101012, 140600, and 999897. Seven C and C++ differential scenarios check exact
expansion, header conditionals, execution, `-S -MD`, and `-MM`, so one selected
target reaches primary compilation, nested includes, dependency sidecars, and
dependency-only preprocessing. Unversioned macOS targets remain accepted without
these deployment macros. Host/SDK deployment inference, raw Darwin version
canonicalization, other Apple platforms, versions above 99, and
command-line-selectable target feature variants remain pending rather than
inferred from these fixed defaults.

Primary compilation supports nested `#if`, `#ifdef`, `#ifndef`, `#elif`,
`#elifdef`, `#elifndef`, `#else`, and `#endif`, with per-file balancing and
explicit diagnostics for unmatched, duplicate, trailing-token, and unterminated
directives. `defined NAME` and `defined(NAME)` are rewritten before macro
expansion. The BAIFAI-only integer evaluator covers unary, arithmetic, shifts,
comparisons, bitwise and logical operators, character literals, and `?:`, with
unknown identifiers treated as zero, 64-bit wrapping arithmetic, unsigned-aware
division and comparisons, and short-circuit or unselected-branch suppression of
division-by-zero errors. Inactive regions retain line breaks without opening
includes or changing macro state. The same conditional evaluation and macro-state
flow drive dependency-only generation.

Other predefined macros, modules, full `-E` output, framework and built-in
search paths, path canonicalization, and other dependency options remain pending.
Redefinition and other diagnostic wording is not yet generally matched. These
preprocessor subsets do not complete Phase 2. The development oracle
is invoked with a nonexistent sysroot for exact dependency comparisons because
Apple Clang otherwise injects `SDKSettings.json` into every rule.
`--` ends option processing for inputs, config selection, target selection, and
information modes, allowing option-like filenames without changing driver state.
This follows the pinned remaining-arguments definition and input translation;
Apple Clang 21 rejects these names, so these checks are source-derived and must
still run against the pinned target before release.
Nested `@response-file` expansion supports whitespace, quotes, backslash escapes,
and empty arguments; malformed input and nesting beyond 16 levels are errors.
Explicit `--config=FILE` reads and expands configuration options before ordinary
command-line options. Bare `--config=NAME` and default discovery search user,
system, and executable directories in that order. `--config-user-dir=DIR` and
`--config-system-dir=DIR` select those directories, with the last occurrence
winning, and are collected before any config is loaded. Default discovery tries
`<target>-clang.cfg`, then `clang.cfg` and `<target>.cfg`. `--target=TRIPLE`
selects the triple; Darwin targets with a minor OS version try the full triple,
major version, and unversioned name in that order, while major-only versions do
not fall back. A target-and-mode config suppresses the other defaults; otherwise
mode and target configs load in that order. `--no-default-config` bypasses all
three. Compilation currently accepts `arm64-apple-darwin` with an optional
numeric OS version and `arm64-apple-macosx` with the bounded optional deployment
version described above; it rejects other targets. General triple normalization,
other backends, build-time default directories, tilde expansion,
`CLANG_NO_DEFAULT_CONFIG`, and executable suffix modes remain pending. The smoke
harness differentially checks user/system and target-dependent discovery;
executable-directory checks use the source-derived contract because the protected
Apple Clang executable is not relocated. The driver deliberately rejects `-E`,
`-c`, unknown options, and other languages. These checks do not establish that
Phase 1 is complete.

This small differential corpus is a Phase 0 smoke gate only. Later phases add
the pinned upstream test suites, generated programs, ABI comparisons, malformed
inputs, optimization levels, sanitizer runs, target cross-compilation, debugger
validation, and substantial external projects. Clang itself is one required
C++ corpus, built by the oracle and then by the BAIFAI compiler.

A difference is a release blocker unless the pinned upstream documentation and
contract explicitly classify it as undefined, unspecified, or platform-specific
behavior. Any expected-failure list must name the upstream test, reason, owning
phase, and resolution; an empty or absent expected-failure list is required for
final completion. Test skips for unavailable platforms must run in an appropriate
environment before release.

## Phases and exit gates

| Phase | Work | Exit gate | Status |
|---|---|---|---|
| 0 | Compatibility target and differential foundation | Version, source commit, archive hashes, complete scope, oracle metadata, smoke harness, and completion criteria are recorded and checked | complete |
| 1 | Driver and foundations | Contracted option parser, response/config files, source locations, diagnostics, target queries, dependency output, and driver job planning pass their differential suites | active |
| 2 | Preprocessor | Includes, macros, conditionals, pragmas, predefined macros, modules, and dependency generation pass the pinned preprocessor suites | active |
| 3 | C frontend | Every contracted C language mode and extension has complete parsing, AST, types, semantics, constant evaluation, and diagnostics | pending |
| 4 | C++ and other frontends | C++ overloads, templates, constexpr, exceptions, RTTI, coroutines, modules, Objective-C, GPU, and other contracted modes pass their suites | pending |
| 5 | IR and optimizer | Verifier, analyses, transformations, vectorization, sanitizers, profiling, PGO, and LTO satisfy differential and optimization-pipeline tests | pending |
| 6 | Machine backends | Every contracted target passes instruction, ABI, inline-assembly, register-allocation, unwind, object, assembly, and debug-information tests | pending |
| 7 | Toolchain integration | Runtime builtins, assembler/linker integration, SDK/framework handling, and all contracted output formats pass clean-system builds | pending |
| 8 | Compatibility hardening | All pinned applicable upstream suites and selected real-world projects pass in every contracted environment; no unresolved expected failures remain | pending |
| 9 | Verification | Lean proofs are mechanically connected to executable models or extracted implementations, with every remaining trusted boundary explicitly documented | pending |
| 10 | Release and handoff | Reproducible bootstrap and publication gates pass; release notes state exact compatibility and proof coverage; Claude receives a review/publication handoff | pending |

Phases may overlap only behind versioned interfaces and a shared conformance
suite. A green example or a proof about an isolated Lean model does not complete
a phase. Every coding iteration records a concrete BAIFAI language improvement
in `evolution/ledger/` and keeps failing attempts as evidence.

## Swarming boundaries

Independent preprocessor, frontend, optimizer, backend, runtime, test, and proof
workstreams can run in parallel after Phase 0. The compatibility manifest,
versioned AST/IR contracts, ABI definitions, integration suite, and final proof
boundary have one integration owner. Every swarm result must apply cleanly to
the same base, pass `make clang-compat-check`, and include its tests and ledger
entry before integration. A failed or unreviewed branch is not counted as
progress toward an exit gate.

## Completion and notification

Completion is false in the manifest until Phases 0–10 all have build evidence.
Progress reports distinguish implemented, tested, differentially compatible, and
formally proved behavior. The final completion report must include the exact
commit hashes, test environments, upstream results, real-world project results,
bootstrap evidence, and remaining trusted proof boundaries. The Claude handoff
is prepared at that point; publication is a separate reviewed action, never an
automatic consequence of a green local run.
