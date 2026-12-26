!b random
from random import choice as pick, randint
drawn()
  random.seed(5)
  xs = [random.randint(3 5) for _ in range(300)]
  ys = [random.randrange(0 10 3) for _ in range(300)]
  zs = list(range(20))
  random.shuffle(zs)
  s = random.sample(range(50) 7)
  c = [pick("ab") for _ in range(100)]
  u = [random.random() for _ in range(1000)]
  (sorted(set(xs)) sorted(set(ys)) sorted(zs) == list(range(20)) zs != list(range(20)) len(set(s)) sorted(set(c)) all(0 <= x < 1 for x in u) 0.45 < sum(u) / 1000 < 0.55)
again(n)
  r = random.Random(n)
  a = [r.randrange(100) for _ in range(9)]
  r = random.Random(n)
  b = [r.randrange(100) for _ in range(9)]
  r = random.Random(n + 1)
  (a == b a == [r.randrange(100) for _ in range(9)] len(r.choices([1 2] k=4)) 2 <= r.uniform(2 3) <= 3)
some(k) = len(random.sample([1 2] k))
? drawn() == ([3 4 5] [0 3 6 9] True True 7 ["a" "b"] True True)
? again(3) == (True False 4 True)
? again("x" and 8) == (True False 4 True)
? some(2) == 2
? some(3) fails "Sample larger than population"
? randint(4 4) == 4
? pick([]) fails "Cannot choose from an empty sequence"
