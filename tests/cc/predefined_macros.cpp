#if !defined(__STDC__) || __STDC__ != 1
#error C++ __STDC__ is wrong
#endif
#if !defined(__STDC_HOSTED__) || __STDC_HOSTED__ != 1
#error C++ __STDC_HOSTED__ is wrong
#endif
#if defined(__STDC_VERSION__)
#error C++ must not define __STDC_VERSION__
#endif
#if !defined(__cplusplus) || __cplusplus != 201703L
#error default C++17 __cplusplus is wrong
#endif
#if __STDC_UTF_16__ != 1 || __STDC_UTF_32__ != 1
#error C++ UTF predefined macros are wrong
#endif
#if __CHAR_BIT__ != 8 || __SIZEOF_SHORT__ != 2 || __SIZEOF_INT__ != 4 || __SIZEOF_LONG__ != 8 || __SIZEOF_LONG_LONG__ != 8 || __SIZEOF_POINTER__ != 8
#error C++ target integer layout macros are wrong
#endif
#if __SCHAR_MAX__ != 127 || __SHRT_MAX__ != 32767 || __INT_MAX__ != 2147483647 || __LONG_MAX__ != 9223372036854775807L || __LONG_LONG_MAX__ != 9223372036854775807LL
#error C++ signed integer maximum macros are wrong
#endif
int main(){return __STDC__ + __STDC_HOSTED__ + 40;}
