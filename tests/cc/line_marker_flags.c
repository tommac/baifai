int strcmp(char *a, char *b);
#define LINE __LINE__
int main(void) {
# 10 "outer.c" 1
  if (LINE != 10) return 1;
  if (strcmp(__FILE__, "outer.c") != 0) return 2;
# 20 "inner.c" 1
  if (LINE != 20) return 3;
  if (strcmp(__FILE__, "inner.c") != 0) return 4;
#include "line_marker_flags.h"
# 30 "outer.c" 2
  if (LINE != 30) return 5;
  if (strcmp(__FILE__, "outer.c") != 0) return 6;
# 40 "primary.c" 2
  if (LINE != 40) return 7;
  if (strcmp(__FILE__, "primary.c") != 0) return 8;
  return 42;
}
