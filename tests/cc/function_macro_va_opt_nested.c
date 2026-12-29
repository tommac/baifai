#define BAD(...) 1 __VA_OPT__(+ __VA_OPT__(1))
int main(){return BAD(1);}
