!b ttt
L = [(0 1 2) (3 4 5) (6 7 8) (0 3 6) (1 4 7) (2 5 8) (0 4 8) (2 4 6)]
winner(b)
  for (x y z) in L: if b[x] != "." and b[x] == b[y] == b[z]: return b[x]
  none
turn(b)
  need len(b) == 9 and set(b) <= set("XO.") "bad board"
  (x o) = (b.count("X") b.count("O"))
  need x - o in (0 1) "wrong counts"
  "X" if x == o else "O"
score(b me)
  w = winner(b)
  if w: return 1 if w == me else -1
  if "." not in b: return 0
  t = turn(b)
  s = [score(b[:i] + t + b[i + 1:] me) for i in range(9) if b[i] == "."]
  max(s) if t == me else min(s)
best(b)
  t = turn(b)
  need winner(b) is none and "." in b "game over"
  moves = [i for i in range(9) if b[i] == "."]
  min(moves key=lambda i: (-score(b[:i] + t + b[i+1:] t) i))
