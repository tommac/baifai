int main() {
  int x = 0;
  0 && (x = 1);
  1 || (x = 2);
  if (!x) return 42;
  return 1;
}
