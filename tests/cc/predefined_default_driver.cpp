int streq(char *a, char *b) {
  int i = 0;
  while (a[i] == b[i]) {
    if (a[i] == 0) return 0;
    i = i + 1;
  }
  return 1;
}
#define STR_INNER(x) #x
#define STR(x) STR_INNER(x)
#if __BLOCKS__ != 1 || __NO_MATH_ERRNO__ != 1 || __FINITE_MATH_ONLY__ != 0 || __NO_INLINE__ != 1 || __HAVE_FUNCTION_MULTI_VERSIONING != 1
#error default C++ driver and target macros are wrong
#endif
#if defined(__OPTIMIZE__) || defined(__OPTIMIZE_SIZE__) || defined(__FAST_MATH__) || defined(__FAST_RELAXED_MATH__)
#error default C++ O0 precise-mode macros must remain undefined
#endif
int main(void) {
  if (streq(STR(__block), "__attribute__((__blocks__(byref)))")) return 1;
  return 42;
}
