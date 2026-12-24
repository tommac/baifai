def decode(s):
    def p(i, d):
        o, m = [], d
        while i < len(s):
            c = s[i]
            if c == ']':
                return ''.join(o), m, i
            if c == '[':
                raise ValueError
            if c.isdigit():
                j = i
                while j < len(s) and s[j].isdigit():
                    j += 1
                if j >= len(s) or s[j] != '[':
                    raise ValueError
                t, e, k = p(j + 1, d + 1)
                if k >= len(s):
                    raise ValueError
                o.append(t * int(s[i:j]))
                m = max(m, e)
                i = k + 1
            else:
                o.append(c)
                i += 1
        return ''.join(o), m, i
    try:
        t, m, i = p(0, 0)
    except ValueError:
        return "", -1
    if i != len(s):
        return "", -1
    return t, m
