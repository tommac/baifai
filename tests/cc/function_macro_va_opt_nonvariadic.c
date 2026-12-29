#define BAD(x) x __VA_OPT__(+1)
int main(){if(BAD(1)!=1)return 1;return 42;}
