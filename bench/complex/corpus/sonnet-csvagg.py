import csv

def csvagg(text):
    d = {}
    for line in text.split("\n")[1:]:
        r = next(csv.reader([line]), [])
        try:
            k, n, p = r
            p = int(p)
        except ValueError:
            continue
        t, m, b = d.get(k, (0, p, n))
        d[k] = (t + p, max(m, p), n if p > m else b)
    return sorted(((k, v[0], v[2]) for k, v in d.items()), key=lambda x: (-x[1], x[0]))
