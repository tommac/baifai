int strcmp(char*a,char*b);
#define ADD_OPT(x,...) x __VA_OPT__(+ (__VA_ARGS__))
#define AFTER_OPT(...) 4 ## __VA_OPT__(2)
#define BEFORE_OPT(...) __VA_OPT__(4) ## 2
#define CAT_OPT(x,...) x ## __VA_OPT__(__VA_ARGS__)
#define CAT_EMPTY(x,...) x ## __VA_OPT__()
#define TWO_OPT(x,...) x __VA_OPT__(+1) __VA_OPT__(+1)
#define TEXT_OPT(...) __VA_OPT__(#__VA_ARGS__)
int main(){
  if(ADD_OPT(40)!=40)return 1;
  if(ADD_OPT(41,)!=41)return 2;
  if(ADD_OPT(36,6)!=42)return 3;
  if(ADD_OPT(42,/* empty */)!=42)return 4;
  if(AFTER_OPT()!=4)return 7;
  if(AFTER_OPT(x)!=42)return 8;
  if(BEFORE_OPT()!=2)return 9;
  if(BEFORE_OPT(x)!=42)return 10;
  if(CAT_OPT(4,2)!=42)return 11;
  if(CAT_OPT(42,)!=42)return 12;
  if(CAT_OPT(42)!=42)return 13;
  if(CAT_EMPTY(42,1)!=42)return 14;
  if(TWO_OPT(40)!=40)return 15;
  if(TWO_OPT(40,1)!=42)return 16;
  if(strcmp(TEXT_OPT(1, 2),"1, 2")!=0)return 17;
  return 42;
}
