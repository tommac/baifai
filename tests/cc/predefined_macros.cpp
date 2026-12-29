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
int main(){return __STDC__ + __STDC_HOSTED__ + 40;}
