def life(rows,n):
    h=len(rows)
    for _ in range(n):
        w=len(rows[0]) if h else 0
        new=[''.join('#' if (t:=sum(rows[(y+a)%h][(x+b)%w]=='#' for a in(-1,0,1) for b in(-1,0,1)))==3 or t==4 and rows[y][x]=='#' else '.' for x in range(w)) for y in range(h)]
        if new==rows:break
        rows=new
    return rows
