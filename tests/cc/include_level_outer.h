#ifndef INCLUDE_LEVEL_OUTER_H
#define INCLUDE_LEVEL_OUTER_H
#if __INCLUDE_LEVEL__ != 1
#error outer include depth must be one
#endif
#include "include_level_inner.h"
#if __INCLUDE_LEVEL__ != 1
#error outer include depth was not restored
#endif
#define OUTER_LEVEL __INCLUDE_LEVEL__
int include_level_outer(void) { return OUTER_LEVEL; }
#endif
