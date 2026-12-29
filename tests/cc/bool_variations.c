_Bool g=2;
_Bool id(int x){return x;}
int main(){
  _Bool b=2;
  if(b!=1)return 1;
  b=0;if(b)return 2;
  if(id(3)!=1)return 3;
  if(id(0))return 4;
  if(g!=1)return 5;
  int x=(b=7);if(x!=1)return 6;
  return 42;
}
