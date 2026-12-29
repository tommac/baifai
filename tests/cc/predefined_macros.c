int puts(char *text);
int strcmp(char *a, char *b);
#define STR(x) #x
#define LINE __LINE__
#define OUTER LINE
#define FUNC() __LINE__
#define DIFF(a,b) ((a)-(b))
#include "predefined_macros.h"
#define CAT_INNER(a,b) a##b
#define CAT(a,b) CAT_INNER(a,b)
#define LINE_13 "predefined_macros_generated.h"
#define GENERATED_HEADER CAT(LINE_, __LINE__)
#include GENERATED_HEADER
int main() { __INTPTR_TYPE__ ip = 0; __UINTPTR_TYPE__ up = 0; __SIZE_TYPE__ size = 0; __PTRDIFF_TYPE__ diff = 0; __INTMAX_TYPE__ im = __INTMAX_C(0); __UINTMAX_TYPE__ um = __UINTMAX_C(0); __WCHAR_TYPE__ wc = 0; __WINT_TYPE__ wi = 0; __CHAR16_TYPE__ c16 = 0; __CHAR32_TYPE__ c32 = 0;
  puts(__FILE__);
  if (__LINE__ != 16) return 1;
  if (OUTER != 17) return 2;
  if (strcmp(STR(__LINE__), "__LINE__") != 0) return 3;
  if (strcmp(STR(LINE), "LINE") != 0) return 4;
  if (DIFF(__LINE__,
__LINE__) != -1) return 5;
  if (FUNC(
) != __LINE__) return 6;
  if (predefined_header_line() != 5) return 7;
  if (predefined_generated_line() != 5) return 8;
#if __STDC__ != 1 || __STDC_HOSTED__ != 1 || __STDC_VERSION__ != 201710L || __STDC_UTF_16__ != 1 || __STDC_UTF_32__ != 1
#error standard C predefined macros are wrong
#endif
#if defined(__cplusplus)
#error C must not define __cplusplus
#endif
#if __CHAR_BIT__ != 8 || __SIZEOF_SHORT__ != 2 || __SIZEOF_INT__ != 4 || __SIZEOF_LONG__ != 8 || __SIZEOF_LONG_LONG__ != 8 || __SIZEOF_POINTER__ != 8
#error target integer layout macros are wrong
#endif
#if __SCHAR_MAX__ != 127 || __SHRT_MAX__ != 32767 || __INT_MAX__ != 2147483647 || __LONG_MAX__ != 9223372036854775807L || __LONG_LONG_MAX__ != 9223372036854775807LL
#error signed integer maximum macros are wrong
#endif
#if __INT8_MAX__ != 127 || __INT16_MAX__ != 32767 || __INT32_MAX__ != 2147483647 || __INT64_MAX__ != 9223372036854775807LL || __UINT8_MAX__ != 255 || __UINT16_MAX__ != 65535 || __UINT32_MAX__ != 4294967295U || __UINT64_MAX__ != 18446744073709551615ULL
#error fixed-width integer maximum macros are wrong
#endif
#if defined(__INT8_WIDTH__) || defined(__INT16_WIDTH__) || defined(__INT32_WIDTH__) || defined(__INT64_WIDTH__) || defined(__UINT8_WIDTH__) || defined(__UINT16_WIDTH__) || defined(__UINT32_WIDTH__) || defined(__UINT64_WIDTH__)
#error fixed-width integer WIDTH macros must remain undefined
#endif
#if __INTPTR_MAX__ != 9223372036854775807L || __UINTPTR_MAX__ != 18446744073709551615UL || __SIZE_MAX__ != 18446744073709551615UL || __PTRDIFF_MAX__ != 9223372036854775807L
#error sized integer maximum macros are wrong
#endif
#if __INTPTR_WIDTH__ != 64 || __UINTPTR_WIDTH__ != 64 || __SIZE_WIDTH__ != 64 || __PTRDIFF_WIDTH__ != 64
#error sized integer width macros are wrong
#endif
#if __INTMAX_C(7) != 7L || __UINTMAX_C(9) != 9UL || __INTMAX_MAX__ != 9223372036854775807L || __UINTMAX_MAX__ != 18446744073709551615UL
#error widest integer value macros are wrong
#endif
#if __INTMAX_WIDTH__ != 64 || __UINTMAX_WIDTH__ != 64
#error widest integer width macros are wrong
#endif
#if __SIG_ATOMIC_MAX__ != 2147483647 || __WCHAR_MAX__ != 2147483647 || __WINT_MAX__ != 2147483647
#error character-related maximum macros are wrong
#endif
#if __SIG_ATOMIC_WIDTH__ != 32 || __WCHAR_WIDTH__ != 32 || __WINT_WIDTH__ != 32
#error character-related width macros are wrong
#endif
#if defined(__SIG_ATOMIC_TYPE__)
#error SIG_ATOMIC_TYPE must remain undefined
#endif
#undef __LINE__
  if (strcmp(STR(__LINE__), "__LINE__") != 0) return 9;
#define __LINE__ 90
  if (__LINE__ != 90) return 10;
#undef __FILE__
  if (strcmp(STR(__FILE__), "__FILE__") != 0) return 11;
#define __FILE__ "replacement.c"
  if (strcmp(__FILE__, "replacement.c") != 0) return 12;
  if (strcmp(__INTMAX_FMTd__, "ld") != 0 || strcmp(__INTMAX_FMTi__, "li") != 0 || strcmp(__UINTMAX_FMTX__, "lX") != 0 || strcmp(__UINTMAX_FMTo__, "lo") != 0 || strcmp(__UINTMAX_FMTu__, "lu") != 0 || strcmp(__UINTMAX_FMTx__, "lx") != 0) return 13;
  puts(predefined_header_file());
  puts(predefined_generated_file());
  return ip + up + size + diff + im + um + wc + wi + c16 + c32 + 42;
}
