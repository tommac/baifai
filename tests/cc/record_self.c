struct N { int v; struct N *next; };
int main(void) { struct N a; a.v = 5; return a.v; }
