class P{int a;public:int b;private:int c;};
struct S{int x;private:int y;};
int main(){
  class P p;struct S s;
  p.b=5;s.x=7;
  if(p.b!=5)return 1;
  if(s.x!=7)return 2;
  class P *q=&p;if(q->b!=5)return 3;
  return 42;
}
