#if __BITINT_MAXWIDTH__ != 128
#error BITINT_MAXWIDTH is wrong
#endif
#if __clang_major__ >= 23
#if !defined(__SIG_ATOMIC_MIN__) || __SIG_ATOMIC_MIN__ != (-2147483647 - 1)
#error SIG_ATOMIC_MIN is wrong
#endif
#if !defined(__WCHAR_MIN__) || __WCHAR_MIN__ != (-2147483647 - 1)
#error WCHAR_MIN is wrong
#endif
#if !defined(__WINT_MIN__) || __WINT_MIN__ != (-2147483647 - 1)
#error WINT_MIN is wrong
#endif
#else
#if defined(__SIG_ATOMIC_MIN__) || defined(__WCHAR_MIN__) || defined(__WINT_MIN__)
#error development oracle must not define pinned integer minima
#endif
#endif
int main(void) { return 42; }
