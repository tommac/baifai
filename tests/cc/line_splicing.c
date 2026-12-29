#include "line_splicing_\
value.h"
#define VALUE 3\
8
#define DIFF(a,b) ((a)-(b))
int strcmp(char *a, char *b);
int main(void) {
  in\
t x = VALUE;
  x +\
= 0;
  x += 2 /\
* ignored *\
/ ;
  /\
/ ignored \
still ignored
  x += HEADER_VALUE;
  if (x != 42) return 1;
  char *s = "a\
b";
  if (strcmp(s, "ab") != 0) return 2;
  int c = 'A\
';
  if (c != 65) return 3;
  if (DIFF(__LINE__,
__LINE__) != -1) return 4;
  if (__LINE__ != 28) return 5;
  return 42;
}
