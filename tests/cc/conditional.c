#define A 3
#define ZERO 0
#define BIG 0xffffffffffffffffULL
#if defined A && defined(A) && !defined MISSING && A * 3 == 9 && UNKNOWN == 0
#define DEFINED_OK 1
#else
#error wrong defined branch
#endif
#if ZERO
#if 1/0
#error nested inactive expression was evaluated
#endif
#include "does-not-exist.h"
#define SKIPPED 1
#else
#define NESTED_OK 1
#endif
#if defined(SKIPPED)
#error inactive definition changed macro state
#endif
#if ZERO
#error wrong initial branch
#elif A * 7 == 21
#define ELIF_OK 1
#else
#error wrong elif branch
#endif
#if 0
#elifdef A
#define ELIFDEF_OK 1
#endif
#if 0
#elifndef A
#error wrong elifndef branch
#else
#define ELIFNDEF_OK 1
#endif
#if 0 && (1/0)
#error wrong short-circuit and
#endif
#if 1 || (1/0)
#define SHORT_OK 1
#endif
#if 1 ? 1 : (1/0)
#define TERNARY_OK 1
#endif
#if BIG / 10 == 1844674407370955161ULL && BIG % 10 == 5 && BIG > 5 && !(-1 < 1U)
#define UNSIGNED_OK 1
#endif
#if -7 / 2 == -3 && -7 % 2 == -1
#define SIGNED_OK 1
#endif
#if (1+2*3==7) && ((8>>2)==2) && ((1<<3)==8) && ((5&3)==1) && ((4|1)==5) && ((5^1)==4) && (!0) && (~0 == -1)
#define OPS_OK 1
#endif
#if 'A' == 65
#define CHAR_OK 1
#endif
int main(){
  int n=DEFINED_OK+NESTED_OK+ELIF_OK+ELIFDEF_OK+ELIFNDEF_OK+SHORT_OK+TERNARY_OK+UNSIGNED_OK+SIGNED_OK+OPS_OK+CHAR_OK;
  if(n==11)return 42;
  return 1;
}
