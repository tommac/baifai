import re

def sheet(cells):
    memo = {}

    def ev(name, stack):
        if name in memo:
            return memo[name]
        if name not in cells:
            return '#REF'
        if name in stack:
            return '#CYCLE'
        t = cells[name].replace(' ', '')
        body = t[1:] if t.startswith('=') else t
        stack.add(name)
        total, err = 0, None
        for sg, a in re.findall(r'([+-]?)([^+-]+)', body):
            if a.isdigit():
                v = int(a)
            else:
                v = ev(a, stack)
            if isinstance(v, str):
                if v == '#CYCLE':
                    err = '#CYCLE'
                elif err is None:
                    err = '#REF'
            elif sg == '-':
                total -= v
            else:
                total += v
        stack.discard(name)
        res = err if err else total
        memo[name] = res
        return res

    out = {}
    for k in cells:
        v = ev(k, set())
        out[k] = v if isinstance(v, str) else str(v)
    return out
