#define QUOTED_HEADER "has_include_present.h"
#define ANGLED_HEADER <has_include_angled.h>
#define PASS_THROUGH(x) x
#define HAS_HEADER(x) __has_include(x)
#define INDIRECT_HEADER HAS_HEADER
#include "has_include_outer.h"
#include "has_include_outer.h"
#ifndef __has_include
#error __has_include must be defined
#endif
#if !defined(__has_include) || !defined __has_include
#error defined must recognize __has_include
#endif
#if !__has_include("has_include_present.h")
#error quoted header must exist
#endif
#if !__has_include(<has_include_angled.h>)
#error angled header must exist
#endif
#if !__has_include(QUOTED_HEADER) || !__has_include(ANGLED_HEADER)
#error macro-expanded header operands must work
#endif
#if !__has_include(PASS_THROUGH(QUOTED_HEADER))
#error nested operand expansion must work
#endif
#if !HAS_HEADER("has_include_present.h")
#error function-like wrapper must work
#endif
#if !INDIRECT_HEADER(<has_include_angled.h>)
#error indirect wrapper must work
#endif
#if __has_include("has_include_absent.h")
#error missing header must evaluate to zero
#endif
#if defined(HAS_INCLUDE_PROBE_LEAK) || defined(HAS_INCLUDE_ANGLED_LEAK)
#error __has_include must not include the probed header
#endif
#ifdef HAS_INCLUDE_SIBLING_LEAK
#error nested __has_include must not include its result
#endif
#ifndef HAS_INCLUDE_OUTER_OK
#error guarded outer header was not expanded
#endif
int main(void) { return 42; }
