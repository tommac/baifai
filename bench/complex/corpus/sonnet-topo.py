def build(deps):
    g = {}
    for s in deps:
        t, d = s.split(":", 1)
        g.setdefault(t.strip(), set()).update(d.split())
    for d in set().union(*g.values()):
        g.setdefault(d, set())
    levels, done = [], set()
    while True:
        l = sorted(t for t in g if t not in done and g[t] <= done)
        if not l:
            return levels, sorted(set(g) - done)
        levels.append(l)
        done.update(l)
