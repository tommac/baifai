#define BAD(...) __VA_OPT__ + 1
int main(){return BAD();}
