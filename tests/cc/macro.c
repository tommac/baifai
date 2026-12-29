#define INNER 40
#define OUTER INNER
#include "macro.h"
#define REMOVED 100
#undef REMOVED
#define REMOVED 0
#define EMPTY // empty replacement
int main(void) { EMPTY return OUTER + HEADER + REMOVED; }
