struct Pair { int x; int y; };
int main() {
  struct Pair p;
  int values[3];
  int *q;
  values[0] = 10;
  values[1] = 20;
  values[2] = 12;
  q = &values[1];
  p.x = *q;
  p.y = values[2];
  return p.x + p.y + values[0];
}
