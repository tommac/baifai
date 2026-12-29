#if __LINE__ != 1
#error generated header line is wrong
#endif
#define GENERATED_LINE __LINE__
int predefined_generated_line(){return GENERATED_LINE;}
char *predefined_generated_file(){return __FILE__;}
