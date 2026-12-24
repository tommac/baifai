def life(rows, n):
    h = len(rows)
    w = len(rows[0]) if h else 0
    g = [[c == "#" for c in r] for r in rows]
    for _ in range(n):
        ng = [[False] * w for _ in range(h)]
        for y in range(h):
            for x in range(w):
                k = 0
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if (dy or dx) and g[(y + dy) % h][(x + dx) % w]:
                            k += 1
                ng[y][x] = k == 3 or (k == 2 and g[y][x])
        if ng == g:
            break
        g = ng
    return ["".join("#" if c else "." for c in r) for r in g]
