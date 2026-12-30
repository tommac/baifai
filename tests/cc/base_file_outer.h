#ifndef BASE_FILE_OUTER_H
#define BASE_FILE_OUTER_H
#include "base_file_inner.h"
#if !defined(__BASE_FILE__)
#error base file macro must be defined in an outer header
#endif
int base_file_outer(char *expected) {
  if (strcmp(__BASE_FILE__, expected) != 0) return 1;
  if (strcmp(__BASE_FILE__, __FILE__) == 0) return 2;
  return base_file_inner(expected);
}
#endif
