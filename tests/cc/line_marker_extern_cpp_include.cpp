#include "line_marker_extern_cpp_include.h"
# 1 "primary-system.h" 1 3 4
# 2 "primary.cpp" 2
int ordinary_cpp(void) { return 2; }
int main(void) { return header_marked() + ordinary_cpp(); }
