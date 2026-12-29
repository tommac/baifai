int f(){static int n=0;n++;return n;}int main(){f();f();return f();}
