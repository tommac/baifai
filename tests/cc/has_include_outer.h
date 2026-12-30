#ifndef HAS_INCLUDE_OUTER_H
#define HAS_INCLUDE_OUTER_H
#if !__has_include("has_include_sibling.h")
#error nested relative lookup must succeed
#endif
#if __has_include("has_include_nested_absent.h")
#error nested missing header must evaluate to zero
#endif
#define HAS_INCLUDE_OUTER_OK 1
#endif
