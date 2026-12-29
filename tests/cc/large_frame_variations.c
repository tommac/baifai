struct R{long a[700];int z;};
int main(){
  int a[5000];a[0]=7;a[4999]=9;
  struct R r;r.a[699]=11;r.z=3;
  if(a[0]!=7)return 1;
  if(a[4999]!=9)return 2;
  if(r.a[699]!=11)return 3;
  if(r.z!=3)return 4;
  return 42;
}
