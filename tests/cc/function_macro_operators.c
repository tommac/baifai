int strcmp(char*a,char*b);
#define STR(x) #x
#define XSTR(x) STR(x)
#define VALUE 42
#define CAT(a,b) a##b
#define XCAT(a,b) CAT(a,b)
#define A 1
#define B 2
#define AB 30
#define OBJECT 4##2
#define VCAT(x,...) x##__VA_ARGS__
#define VSTR(...) #__VA_ARGS__
int main(){
  if(strcmp(STR(VALUE),"VALUE")!=0)return 1;
  if(strcmp(XSTR(VALUE),"42")!=0)return 2;
  if(strcmp(STR(a +  b),"a + b")!=0)return 3;
  if(strcmp(STR("x"),"\"x\"")!=0)return 4;
  if(strcmp(VSTR(1, 2),"1, 2")!=0)return 5;
  if(CAT(4,2)!=42)return 6;
  if(OBJECT!=42)return 7;
  if(CAT(A,B)!=30)return 8;
  if(XCAT(A,B)!=12)return 9;
  if(CAT(,42)!=42)return 10;
  if(CAT(42,)!=42)return 11;
  if(VCAT(4,2)!=42)return 12;
  if(VCAT(42,)!=42)return 13;
  if(VCAT(,42)!=42)return 14;
  if(strcmp(VSTR(1,2),"1,2")!=0)return 15;
  if(strcmp(VSTR(1, 2),"1, 2")!=0)return 16;
  if(strcmp(STR(a/* comment */+  b),"a + b")!=0)return 17;
  return CAT(,)42;
}
