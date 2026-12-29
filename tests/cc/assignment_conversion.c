int main(){
  char c;unsigned char u;short s;
  if((c=255)!=-1)return 1;
  if((u=258)!=2)return 2;
  if((s=65535)!=-1)return 3;
  if((c=300)!=44)return 4;
  return 42;
}
