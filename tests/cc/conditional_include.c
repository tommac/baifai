#define ENABLE 1
#include "conditional_include.h"
#if 0
#include "does-not-exist.h"
#define SKIPPED 1
#endif
#ifdef SKIPPED
#error inactive include or definition was processed
#endif
#ifndef FROM_HEADER
#error active header branch was not processed
#endif
int main(){return HEADER_VALUE;}
