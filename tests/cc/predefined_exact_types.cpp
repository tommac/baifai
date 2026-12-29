int streq(char *a, char *b) {
  int i = 0;
  while (a[i] == b[i]) {
    if (a[i] == 0) return 0;
    i = i + 1;
  }
  return 1;
}
#if defined(__UINT8_FMTb__) || defined(__UINT8_FMTB__) || defined(__UINT16_FMTb__) || defined(__UINT16_FMTB__) || defined(__UINT32_FMTb__) || defined(__UINT32_FMTB__) || defined(__UINT64_FMTb__) || defined(__UINT64_FMTB__)
#error default C++17 must not define C23 binary format macros
#endif
int main(void) {
  __INT8_TYPE__ a = 0; __INT16_TYPE__ b = 0; __INT32_TYPE__ c = 0; __INT64_TYPE__ d = 0;
  __UINT8_TYPE__ e = 0; __UINT16_TYPE__ f = 0; __UINT32_TYPE__ g = 0; __UINT64_TYPE__ h = 0;
  if (streq(__INT8_FMTd__, "hhd")) return 1;
  if (streq(__INT8_FMTi__, "hhi")) return 2;
  if (streq(__INT16_FMTd__, "hd")) return 3;
  if (streq(__INT16_FMTi__, "hi")) return 4;
  if (streq(__INT32_FMTd__, "d")) return 5;
  if (streq(__INT32_FMTi__, "i")) return 6;
  if (streq(__INT64_FMTd__, "lld")) return 7;
  if (streq(__INT64_FMTi__, "lli")) return 8;
  if (streq(__UINT8_FMTo__, "hho")) return 9;
  if (streq(__UINT8_FMTu__, "hhu")) return 10;
  if (streq(__UINT8_FMTx__, "hhx")) return 11;
  if (streq(__UINT8_FMTX__, "hhX")) return 12;
  if (streq(__UINT16_FMTo__, "ho")) return 13;
  if (streq(__UINT16_FMTu__, "hu")) return 14;
  if (streq(__UINT16_FMTx__, "hx")) return 15;
  if (streq(__UINT16_FMTX__, "hX")) return 16;
  if (streq(__UINT32_FMTo__, "o")) return 17;
  if (streq(__UINT32_FMTu__, "u")) return 18;
  if (streq(__UINT32_FMTx__, "x")) return 19;
  if (streq(__UINT32_FMTX__, "X")) return 20;
  if (streq(__UINT64_FMTo__, "llo")) return 21;
  if (streq(__UINT64_FMTu__, "llu")) return 22;
  if (streq(__UINT64_FMTx__, "llx")) return 23;
  if (streq(__UINT64_FMTX__, "llX")) return 24;
  return 42;
}
