# 1 "virtual-system.h" 1 3 4
int marked(void) { return 40; }
int marked(int x) { return x; }
# 2 "primary.cpp" 2
int main(void) { return marked() + marked(2); }
