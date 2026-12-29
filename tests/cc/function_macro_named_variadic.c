int strcmp(char*a,char*b);
#define SUM3(a,b,c) ((a)+(b)+(c))
#define FORWARD(args...) SUM3(args)
#define FIXED(x,args...) x __VA_OPT__(+ (0 args))
#define OPT(args...) 40 __VA_OPT__(+ (0 args))
#define STR(args...) #args
#define PASTE_LEFT(args...) 4##args
#define PASTE_RIGHT(args...) args##2
#define PASTE_OPT(args...) 4##__VA_OPT__(args)
#define EXPAND(args...) (40+(args))
#define TWO 2
#define NOT_ALIAS(args...) __VA_ARGS__
#define NAMED_STANDARD(__VA_ARGS__...) SUM3(__VA_ARGS__)
int main(){
  int __VA_ARGS__=42;
  if(FORWARD(1,2,3)!=6)return 1;
  if(FIXED(42)!=42)return 2;
  if(FIXED(40,+2)!=42)return 3;
  if(FIXED(42,)!=42)return 4;
  if(OPT()!=40)return 5;
  if(OPT(+2)!=42)return 6;
  if(strcmp(STR(1, 2),"1, 2")!=0)return 7;
  if(strcmp(STR(),"")!=0)return 8;
  if(PASTE_LEFT(2)!=42)return 9;
  if(PASTE_LEFT()!=4)return 10;
  if(PASTE_RIGHT(4)!=42)return 11;
  if(PASTE_RIGHT()!=2)return 12;
  if(PASTE_OPT(2)!=42)return 13;
  if(PASTE_OPT()!=4)return 14;
  if(EXPAND(TWO)!=42)return 15;
  if(NOT_ALIAS(1,2)!=42)return 16;
  if(NAMED_STANDARD(1,2,3)!=6)return 17;
  return 42;
}
