#if !defined(__STDC__) || __STDC__ != 1
#error C++ __STDC__ is wrong
#endif
#if !defined(__STDC_HOSTED__) || __STDC_HOSTED__ != 1
#error C++ __STDC_HOSTED__ is wrong
#endif
#if defined(__STDC_VERSION__)
#error C++ must not define __STDC_VERSION__
#endif
int main(){return __STDC__ + __STDC_HOSTED__ + 40;}
