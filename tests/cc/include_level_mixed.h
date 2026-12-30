#if __INCLUDE_LEVEL__ != 2
#error real and presumed include depths must add
#endif
# 10 "presumed-mixed-inner.h" 1
#if __INCLUDE_LEVEL__ != 3
#error nested marker in mixed include has wrong depth
#endif
# 20 "include_level_mixed.h" 2
#if __INCLUDE_LEVEL__ != 2
#error mixed include depth was not restored
#endif
