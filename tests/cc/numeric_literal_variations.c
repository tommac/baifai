int main(){
  unsigned long dec=18446744073709551615;
  unsigned long hex=0xffffffffffffffff;
  unsigned long oct=01777777777777777777777;
  unsigned long suffix=18446744073709551615UL;
  if(dec!=hex)return 1;
  if(hex!=oct)return 2;
  if(oct!=suffix)return 3;
  if(0xffffffffUL!=4294967295UL)return 4;
  if(1llu!=1UL)return 5;
  return 42;
}
