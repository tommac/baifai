int f();int f();int f(){return 3;}int f();
int id(int x);int id(int y){return y;}
int main(){
  int a=1;
  {int a=2;if(a!=2)return 1;}
  if(a!=1)return 2;
  for(int a=0;a<2;a++){int b=a;if(b<0)return 3;}
  if(a!=1)return 4;
  for(int a=0;a<1;a++){}
  int b=f()+id(4);if(b!=7)return 5;
  return 42;
}
