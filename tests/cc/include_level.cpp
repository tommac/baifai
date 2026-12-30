#include "include_level_outer.h"
#include "include_level_outer.h"
#include "include_level_repeat.h"
#include "include_level_repeat.h"
#define TOP_LEVEL __INCLUDE_LEVEL__
#define INDIRECT_LEVEL TOP_LEVEL
#if __INCLUDE_LEVEL__ != 0 || TOP_LEVEL != 0 || INDIRECT_LEVEL != 0
#error primary include depth must be zero
#endif
int main(void) {
  if (include_level_outer() != 1) return 1;
  if (include_level_inner() != 2) return 2;
  if (TOP_LEVEL != 0 || INDIRECT_LEVEL != 0 || OUTER_LEVEL != 0) return 3;
#line 80 "generated.cpp"
#if __INCLUDE_LEVEL__ != 0
#error line remapping changed include depth
#endif
# 100 "presumed-inner.cpp" 1
#if __INCLUDE_LEVEL__ != 1
#error GNU marker did not enter a presumed include
#endif
#include "include_level_mixed.h"
#if __INCLUDE_LEVEL__ != 1
#error real include did not restore marker depth
#endif
  if (TOP_LEVEL != 1) return 4;
# 110 "presumed-deeper.cpp" 1
#if __INCLUDE_LEVEL__ != 2
#error nested GNU marker has wrong include depth
#endif
# 200 "presumed-inner.cpp" 2
#if __INCLUDE_LEVEL__ != 1
#error GNU marker return has wrong include depth
#endif
# 210 "include_level.cpp" 2
#if __INCLUDE_LEVEL__ != 0
#error GNU marker did not restore primary include depth
#endif
  return 42;
}
