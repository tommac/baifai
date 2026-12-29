int before_include(void) { return 1; }
#include "include_value.h"
#include "include_empty.h"
int main(void) { return included_value(); }
