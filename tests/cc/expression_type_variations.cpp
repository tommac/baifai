int f(int a){return 1;}
int f(unsigned int a){return 2;}
int f(long a){return 3;}
int f(unsigned long a){return 4;}
int main(){
  char c=1;short s=2;
  if(f(c+s)!=1)return 1;
  if(f(1L+2)!=3)return 2;
  if(f(1+2L)!=3)return 3;
  if(f(1U+2)!=2)return 4;
  if(f(1UL+2)!=4)return 5;
  if(f(0xffffffff)!=2)return 6;
  if(f(4000000000)!=3)return 7;
  if(f(-c)!=1)return 8;
  if(f(~s)!=1)return 9;
  return 42;
}
