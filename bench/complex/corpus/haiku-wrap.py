def justify(text, width):
    words = []
    for w in text.split():
        while len(w) > width:
            words.append(w[:width])
            w = w[width:]
        if w:
            words.append(w)
    lines = []
    i = 0
    n = len(words)
    while i < n:
        j = i
        length = 0
        while j < n and length + len(words[j]) + (j - i) <= width:
            length += len(words[j])
            j += 1
        group = words[i:j]
        i = j
        if j == n or len(group) == 1:
            lines.append(" ".join(group).ljust(width))
            continue
        gaps = len(group) - 1
        spaces = width - sum(len(w) for w in group)
        base, extra = divmod(spaces, gaps)
        out = []
        for k, w in enumerate(group[:-1]):
            out.append(w)
            out.append(" " * (base + (1 if k < extra else 0)))
        out.append(group[-1])
        lines.append("".join(out))
    return lines
