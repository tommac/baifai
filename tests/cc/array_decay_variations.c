int g[2];
int sum(int*p){return p[0]+p[1];}
struct P{int a[3];int*ptrs[2];};
int main(){
  int a[3];a[0]=10;a[1]=20;a[2]=30;
  int*p[2];p[0]=a;p[1]=a+1;
  struct P r;r.a[1]=7;r.ptrs[0]=&a[2];
  struct P*rp=&r;rp->a[2]=8;
  g[1]=9;
  if(sum(a)!=30)return 1;
  if(*p[1]!=20)return 2;
  if(r.a[1]!=7)return 3;
  if(*r.ptrs[0]!=30)return 4;
  if(g[1]!=9)return 5;
  if(rp->a[2]!=8)return 6;
  return 42;
}
