def booking(rooms, reqs):
    order = sorted(rooms, key=lambda r: (r[1], r[0]))
    book = {n: [] for n, _ in rooms}
    rej = []

    def conf(n, s, e):
        return [b for b in book[n] if b[0] < e and s < b[1]]

    for rid, p, s, e in reqs:
        cands = [n for n, c in order if c >= p]
        done = False
        for n in cands:
            if not conf(n, s, e):
                book[n].append((s, e, rid, p))
                done = True
                break
        if done:
            continue
        for n in cands:
            c = conf(n, s, e)
            if len(c) == 1 and c[0][3] < p:
                book[n].remove(c[0])
                rej.append(c[0][2])
                book[n].append((s, e, rid, p))
                done = True
                break
        if not done:
            rej.append(rid)

    out = sorted((n, s, e, rid) for n in book for s, e, rid, _ in book[n])
    return out, sorted(rej)
