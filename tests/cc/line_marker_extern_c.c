int strcmp(char *a, char *b);
#define LINE __LINE__
int main(void) {
# 10 "outer.c" 1 3 4
  if (LINE != 10) return 1;
  if (strcmp(__FILE__, "outer.c") != 0) return 2;
# 20 "inner.c" 3 4
  if (LINE != 20) return 3;
  if (strcmp(__FILE__, "inner.c") != 0) return 4;
# 30 "outer.c" 2 3 4
  if (LINE != 30) return 5;
  if (strcmp(__FILE__, "outer.c") != 0) return 6;
# 40 "second.c" 1 3 4
  if (LINE != 40) return 7;
# 50 "primary.c" 2
  if (LINE != 50) return 8;
  if (strcmp(__FILE__, "primary.c") != 0) return 9;
  return 42;
}
