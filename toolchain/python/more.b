def m__merge(*its, key=None, reverse=False):
    hs = []
    for xs in map(iter, its):
        for x in xs:
            hs.append([x if key is None else key(x), x, xs])
            break
    while hs:
        b = 0
        for j in range(1, len(hs)):
            if hs[b][0] < hs[j][0] if reverse else hs[j][0] < hs[b][0]: b = j
        h = hs[b]
        yield h[1]
        for x in h[2]:
            h[0] = x if key is None else key(x)
            h[1] = x
            break
        else:
            del hs[b]
m__batched(xs, n)
  if n < 1: raise ValueError('n must be at least one')
  xs = list(xs)
  iter([tuple(xs[i:i + n]) for i in range(0, len(xs), n)])
m__capwords(s, sep=None) = (sep or ' ').join([w.capitalize() for w in s.split(sep)])
