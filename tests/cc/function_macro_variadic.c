#define FIRST(x,...) x
#define SUM3(a,b,c) ((a)+(b)+(c))
#define WRAP(...) SUM3(__VA_ARGS__)
#define APPLY(f,...) f(__VA_ARGS__)
#define V(x,...) ((x)+(0 __VA_ARGS__))
#define ONLY(...) 42
#define TWO 2
#define PACK(x,...) ((x)+SUM3(__VA_ARGS__))
int main(){
  if(FIRST(1,2)!=1)return 1;
  if(FIRST(2)!=2)return 2;
  if(FIRST(3,)!=3)return 3;
  if(WRAP(1,2,3)!=6)return 4;
  if(APPLY(SUM3,2,3,4)!=9)return 5;
  if(V(5)!=5)return 6;
  if(V(6,)!=6)return 7;
  if(V(7,+1)!=8)return 8;
  if(ONLY()!=42)return 9;
  if(ONLY(1,2)!=42)return 10;
  if(PACK(1,TWO,3,4)!=10)return 11;
  return 42;
}
