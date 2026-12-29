int main(void) {
#if !defined(__MEMORY_SCOPE_SYSTEM) || __MEMORY_SCOPE_SYSTEM != 0
  return 0;
#elif __MEMORY_SCOPE_DEVICE != 1
  return 0;
#elif __MEMORY_SCOPE_WRKGRP != 2
  return 0;
#elif __MEMORY_SCOPE_WVFRNT != 3
  return 0;
#elif __MEMORY_SCOPE_SINGLE != 4
  return 0;
#elif !defined(__OPENCL_MEMORY_SCOPE_WORK_ITEM) || __OPENCL_MEMORY_SCOPE_WORK_ITEM != 0
  return 0;
#elif __OPENCL_MEMORY_SCOPE_WORK_GROUP != 1
  return 0;
#elif __OPENCL_MEMORY_SCOPE_DEVICE != 2
  return 0;
#elif __OPENCL_MEMORY_SCOPE_ALL_SVM_DEVICES != 3
  return 0;
#elif __OPENCL_MEMORY_SCOPE_SUB_GROUP != 4
  return 0;
#elif __clang_major__ >= 23 && __MEMORY_SCOPE_CLUSTR != 5
  return 0;
#elif __clang_major__ >= 23
  return 42;
#elif defined(__MEMORY_SCOPE_CLUSTR)
  return 0;
#else
  return 42;
#endif
}
