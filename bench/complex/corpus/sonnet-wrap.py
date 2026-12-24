def justify(text, width):
    words = [w[i:i+width] for w in text.split() for i in range(0, len(w), width)]
    out, line, n = [], [], 0
    for w in words:
        if line and n + len(line) + len(w) > width:
            g = len(line) - 1
            if g:
                q, r = divmod(width - n, g)
                s = ''.join(x + ' ' * (q + (i < r)) for i, x in enumerate(line[:-1])) + line[-1]
            else:
                s = line[0].ljust(width)
            out.append(s)
            line, n = [], 0
        line.append(w)
        n += len(w)
    if line:
        out.append(' '.join(line).ljust(width))
    return out
