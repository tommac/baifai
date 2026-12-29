int main(){int x=1;int y=2;int z=3;int*a[3];a[0]=&x;a[1]=&y;a[2]=&z;return *a[0]*100+*a[1]*10+*a[2];}
