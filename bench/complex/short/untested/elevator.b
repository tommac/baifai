!b elevator
go(start floors calls)
  need 0 <= start < floors "bad floor"
  for (f d) in calls: need 0 <= f < floors and d in ("up" "down") "bad call"
  at = start; way = 1; time = 0; served = []
  left = calls[:]
  while left
    here = [c for c in left if c[0] == at]
    if here
      served += [(f time) for (f _) in here]
      left = [c for c in left if c[0] != at]
      time += 2
      continue
    ahead = [f for (f _) in left if (f - at) * way > 0]
    if not ahead: way = -way; continue
    at += way; time += 1
  (served time)
