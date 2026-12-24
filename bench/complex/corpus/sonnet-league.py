def league(results):
    t = {}
    for r in results:
        h, a, s = r.split()
        x, y = map(int, s.split("-"))
        for n, f, g in ((h, x, y), (a, y, x)):
            v = t.setdefault(n, [0, 0, 0])
            v[0] += 3 if f > g else int(f == g)
            v[1] += f
            v[2] += g
    key = lambda n: (-t[n][0], t[n][2] - t[n][1], -t[n][1])
    w = max(map(len, t), default=0)
    out = []
    last = None
    for i, n in enumerate(sorted(t, key=lambda n: (key(n), n)), 1):
        if key(n) != last:
            pos, last = i, key(n)
        p, f, g = t[n]
        out.append(f"{pos}. {n:{w}} {p} {f}:{g}")
    return out
