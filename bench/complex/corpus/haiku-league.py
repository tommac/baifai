def league(results):
    t = {}
    for r in results:
        h, a, s = r.split()
        hg, ag = map(int, s.split('-'))
        for n in (h, a):
            t.setdefault(n, [0, 0, 0])
        t[h][1] += hg; t[h][2] += ag
        t[a][1] += ag; t[a][2] += hg
        if hg > ag:
            t[h][0] += 3
        elif hg < ag:
            t[a][0] += 3
        else:
            t[h][0] += 1; t[a][0] += 1
    rows = sorted(t.items(), key=lambda x: (-x[1][0], -(x[1][1] - x[1][2]), -x[1][1], x[0]))
    w = max((len(n) for n in t), default=0)
    out = []
    prev = None
    pos = 0
    for i, (n, (p, gf, ga)) in enumerate(rows, 1):
        k = (p, gf - ga, gf)
        if k != prev:
            pos = i
            prev = k
        out.append(f"{pos}. {n.ljust(w)} {p} {gf}:{ga}")
    return out
