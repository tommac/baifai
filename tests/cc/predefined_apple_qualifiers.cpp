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
#if !defined(__weak) || !defined(__strong) || !defined(__unsafe_unretained) || !defined(__nonnull) || !defined(__null_unspecified) || !defined(__nullable) || defined(__autoreleasing)
#error Apple and Darwin qualifier macros are wrong
#endif
int main(void) {
  if (streq(STR(__weak), "__attribute__((objc_gc(weak)))") != 0) return 1;
  if (streq(STR(__strong), "") != 0) return 2;
  if (streq(STR(__unsafe_unretained), "") != 0) return 3;
  if (streq(STR(__nonnull), "_Nonnull") != 0) return 4;
  if (streq(STR(__null_unspecified), "_Null_unspecified") != 0) return 5;
  if (streq(STR(__nullable), "_Nullable") != 0) return 6;
  return 42;
}
