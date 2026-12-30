int strcmp(char *a, char *b);
#define N 100
#define F "generated.c"
#define EMPTY
#define L __LINE__
#define FN() __LINE__
#define D(a,b) ((a)-(b))
#define CAT_INNER(a,b) a##b
#define CAT(a,b) CAT_INNER(a,b)
#define LINE_500 "line_directive_generated.h"
#define GENERATED_HEADER CAT(LINE_, __LINE__)
#line 500
#include GENERATED_HEADER
#line 400 "outer-generated.c"
#include "line_directive.h"
#if __LINE__ != 401
#error caller line did not resume after include
#endif
int main(void) {
#line N F
  if (__LINE__ != 100) return 1;
  if (strcmp(__FILE__, "generated.c") != 0) return 2;
  if (L != 102) return 3;
  if (FN(
) != 104) return 4;
  if (D(__LINE__,
__LINE__) != -1) return 5;
#line 200 EMPTY
  if (__LINE__ != 200) return 6;
  if (strcmp(__FILE__, "generated.c") != 0) return 7;
  if (line_directive_header_line() != 73) return 8;
  if (strcmp(line_directive_header_file(), "inner-generated.h") != 0) return 9;
  if (strcmp(__FILE__, "generated.c") != 0) return 10;
#line 300 "esc\"quote\\slash\nline.c"
  if (strcmp(__FILE__, "esc\"quote\\slash\nline.c") != 0) return 11;
  if (__LINE__ != 301) return 12;
  if (line_directive_generated() != 42) return 13;
#line 350 "oct\141l-\x68\x65\x78-\u00e9-\U0001F600.c"
  if (strcmp(__FILE__, "octal-hex-é-😀.c") != 0) return 14;
  if (__LINE__ != 351) return 15;
  return 42;
}
