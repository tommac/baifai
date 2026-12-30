#ifndef INCLUDE_LEVEL_INNER_H
#define INCLUDE_LEVEL_INNER_H
#if __INCLUDE_LEVEL__ != 2
#error inner include depth must be two
#endif
#define INCLUDE_LEVEL_ALIAS __INCLUDE_LEVEL__
# 50 "presumed-deeper.h" 1
#if __INCLUDE_LEVEL__ != 3
#error GNU marker did not enter a presumed include
#endif
# 60 "include_level_inner.h" 2
#if __INCLUDE_LEVEL__ != 2
#error GNU marker did not restore inner include depth
#endif
int include_level_inner(void) { return INCLUDE_LEVEL_ALIAS; }
#endif
