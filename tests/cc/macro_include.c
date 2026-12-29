#define QUOTED_HEADER "macro_include_empty.h"
#define STRINGIZE(x) #x
#define ANGLED_HEADER <macro_include_empty.h>
#define ANGLE(x) <x>
#include QUOTED_HEADER
#include STRINGIZE(macro_include_value.h)
#include ANGLED_HEADER
#include ANGLE(macro_include_angle.h)
int main(void) { return MACRO_INCLUDE_VALUE + MACRO_INCLUDE_ANGLE; }
