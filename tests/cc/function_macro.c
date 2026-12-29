#include "function_macro.h"
int main(){
  int ID=9;
  if(ADD(2,3)!=5)return 1;
  if(TWICE(4)!=8)return 2;
  if(ID(ADD(3,4))!=7)return 3;
  if(ADD(ADD(1,2),ADD(3,4))!=10)return 4;
  if(EMPTY(999)!=42)return 5;
  if(ZERO()!=0)return 6;
  if(ADD(
    5,6
  )!=11)return 7;
  if(ID!=9)return 8;
  if(EMPTY()!=42)return 9;
  return 42;
}
