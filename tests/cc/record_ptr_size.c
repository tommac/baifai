struct A{long a;long b;};int main(){struct A x;x.b=7;struct A*a[2];a[0]=&x;a[1]=&x;return a[1]->b;}
