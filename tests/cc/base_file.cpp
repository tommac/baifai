int text_equal(char *a, char *b) {
  while (*a != 0) {
    if (*a != *b) return 0;
    a++;
    b++;
  }
  return *b == 0;
}
int strcmp(char *a, char *b) { if (text_equal(a, b)) return 0; return 1; }
#define BASE_FILE_ALIAS __BASE_FILE__
#define BASE_FILE_INDIRECT BASE_FILE_ALIAS
#include "base_file_outer.h"
#include "base_file_outer.h"
#if !defined(__BASE_FILE__)
#error base file macro must be defined in the primary file
#endif
int main(void) {
  char *base = __BASE_FILE__;
  if (strcmp(base, __FILE__) != 0) return 1;
  if (strcmp(BASE_FILE_INDIRECT, base) != 0) return 2;
  if (base_file_outer(base) != 42) return 3;
#line 100 "generated.cpp"
  char *renamed = __BASE_FILE__;
  if (strcmp(__BASE_FILE__, __FILE__) != 0) return 4;
  if (strcmp(renamed, base) == 0) return 5;
# 200 "presumed.hpp" 1
  if (strcmp(__BASE_FILE__, renamed) != 0) return 6;
  if (strcmp(__FILE__, renamed) == 0) return 7;
# 250 "nested.hpp" 1
#line 260 "nested-generated.cpp"
  if (strcmp(__BASE_FILE__, renamed) != 0) return 8;
# 270 "presumed.hpp" 2
# 300 "presumed.cpp" 2
  if (strcmp(__BASE_FILE__, __FILE__) != 0) return 9;
  if (strcmp(__BASE_FILE__, renamed) == 0) return 10;
  return 42;
}
