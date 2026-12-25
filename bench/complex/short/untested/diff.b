!b diff
lcs(a b)
  t = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
  for i in range(len(a) - 1 -1 -1)
    for j in range(len(b) - 1 -1 -1)
      t[i][j] = t[i + 1][j + 1] + 1 if a[i] == b[j] else max(t[i + 1][j] t[i][j + 1])
  t
diff(a b)
  (x y) = (a.split("\n") b.split("\n"))
  t = lcs(x y); i = j = 0; out = []
  while i < len(x) or j < len(y)
    if i < len(x) and j < len(y) and x[i] == y[j]: out.append("  " + x[i]); i += 1; j += 1
    elif j < len(y) and (i == len(x) or t[i][j + 1] >= t[i + 1][j]): out.append("+ " + y[j]); j += 1
    else: out.append("- " + x[i]); i += 1
  out
patch(lines)
  new = []; old = []
  for l in lines
    (tag rest) = (l[:2] l[2:])
    if tag != "+ ": old.append(rest)
    if tag != "- ": new.append(rest)
  ("\n".join(old) "\n".join(new))
