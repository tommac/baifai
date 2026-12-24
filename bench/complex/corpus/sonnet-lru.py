def lfu(cap, ops):
    d, e, h, m, t = {}, [], 0, 0, 0
    for o in ops:
        c, k, *s = o.split()
        if c == "set":
            s = int(s[0])
            if s <= cap:
                t -= d.pop(k, 0)
                while t + s > cap:
                    x = next(iter(d))
                    t -= d.pop(x)
                    e.append(x)
                d[k] = s
                t += s
        elif c == "use":
            if k in d:
                h += 1
                d[k] = d.pop(k)
            else:
                m += 1
        else:
            t -= d.pop(k, 0)
    return h, m, e, list(d)
