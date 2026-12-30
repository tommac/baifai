#ifndef BASE_FILE_INNER_H
#define BASE_FILE_INNER_H
#if !defined(__BASE_FILE__)
#error base file macro must be defined in an inner header
#endif
int base_file_inner(char *expected) {
  if (strcmp(__BASE_FILE__, expected) != 0) return 1;
  if (strcmp(BASE_FILE_ALIAS, expected) != 0) return 2;
  if (strcmp(__BASE_FILE__, __FILE__) == 0) return 3;
  return 42;
}
#endif
