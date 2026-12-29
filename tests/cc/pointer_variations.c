struct P{int x;long y;};
int main(){
  int a[5];a[0]=5;a[1]=10;a[2]=20;a[3]=30;a[4]=40;
  int*p=a+1;int*q=3+p;
  if(q-p!=3)return 1;
  if(p-q!=-3)return 2;
  p+=2;p--;if(*p!=20)return 3;
  if(*p++!=20)return 4;
  if(*p!=30)return 5;
  if(*++p!=40)return 6;
  struct P r[2];r[1].y=77;struct P*x=r;x++;
  if(x->y!=77)return 7;
  if(x-r!=1)return 8;
  return 42;
}
