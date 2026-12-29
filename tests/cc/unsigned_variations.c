int main(){
  unsigned a=4294967295U;unsigned b=3;
  if(a/b!=1431655765)return 1;
  if(a%100!=95)return 2;
  if((a>>31)!=1)return 3;
  if(a<5)return 4;
  unsigned long x=0;x=x-1;
  if(x/10!=1844674407370955161)return 5;
  if(x%100!=15)return 6;
  if((x>>63)!=1)return 7;
  if(x<5)return 8;
  int n=-1;unsigned int u=1U;
  if(n<u)return 9;
  return 42;
}
