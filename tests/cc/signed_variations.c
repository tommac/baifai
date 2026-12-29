char id(char x){return x;}
int neg(){return -7;}
int main(){
  char c=-3;short s=-5;unsigned char u=255;
  int a[3];a[0]=11;int*p=&a[2];int i=-2;
  if(id(c)!=-3)return 1;
  if(p[i]!=11)return 2;
  if((s%3)!=-2)return 3;
  if(neg()/2!=-3)return 4;
  if(u!=255)return 5;
  c++;if(c!=-2)return 6;
  s=-s;if(s!=5)return 7;
  return 42;
}
