#if __LINE__ != 1
#error predefined header line is wrong
#endif
#define HEADER_LINE __LINE__
int predefined_header_line(){return HEADER_LINE;}
char *predefined_header_file(){return __FILE__;}
