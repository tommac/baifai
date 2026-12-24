def poker(hands):
    def score(h):
        r = ["--23456789TJQKA".index(c[0]) for c in h.split()]
        g = sorted(((r.count(v), v) for v in set(r)), reverse=True)
        n, v = zip(*g)
        if v == (14, 5, 4, 3, 2):
            v = (5, 4, 3, 2, 1)
        s = len(n) == 5 and v[0] - v[4] == 4
        f = len({c[1] for c in h.split()}) == 1
        k = 8 if s and f else 7 if n[0] == 4 else 6 if n[:2] == (3, 2) else 5 if f else 4 if s else 3 if n[0] == 3 else 2 if n[:2] == (2, 2) else 1 if n[0] == 2 else 0
        return k, v
    x = [score(h) for h in hands]
    return [i for i, s in enumerate(x) if s == max(x)]
