int f(int a){return 1;}int f(long a){return 2;}int main(){int a=1;long b=2;return f(a+b)*10+f(b+a);}
