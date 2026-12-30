int strcmp(char *a, char *b);
#define LINE __LINE__
# 100
int main(void) {
  if (__LINE__ != 101) return 1;
# 200 "marker-generated.c"
  if (__LINE__ != 200) return 2;
  if (strcmp(__FILE__, "marker-generated.c") != 0) return 3;
  if (LINE != 202) return 4;
  return 42;
}
