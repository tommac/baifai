m__letter(w, i) = i >= 0 and i < len(w) and (w[i].isalpha() or w[i] == '_')
m__broken(w)
  r = []
  a = 0
  i = 1
  while i < len(w)
    j = i
    while j < len(w) and w[j] == '-': j += 1
    if j - i > 1 and j < len(w) and (w[j].isalnum() or w[j] == '_') and (w[i - 1].isalnum() or w[i - 1] in '_!"\'&.,?')
      if i > a: r.append(w[a:i])
      r.append(w[i:j])
      a = j
    elif j - i == 1 and m__letter(w, i - 1) and (m__letter(w, i - 2) or m__letter(w, i - 3) and w[i - 2] == '-') and m__letter(w, i + 1) and (m__letter(w, i + 2) or m__letter(w, i + 3) and w[i + 2] == '-'): r.append(w[a:j]); a = j
    i = max(j, i + 1)
  r + [w[a:]]
m__chunks(text) = [y for x in re.split(r'(\s+)', text) if x for y in m__broken(x)]
m__wrap(text, width=70, initial_indent='', subsequent_indent='', expand_tabs=True, replace_whitespace=True, drop_whitespace=True, break_long_words=True, break_on_hyphens=True, tabsize=8, max_lines=None, placeholder=' [...]')
  if width <= 0: raise ValueError('invalid width ' + repr(width) + ' (must be > 0)')
  if max_lines is not None and len(initial_indent if max_lines < 2 else subsequent_indent) + len(placeholder.lstrip()) > width: raise ValueError('placeholder too large for max width')
  if expand_tabs: text = text.expandtabs(tabsize)
  if replace_whitespace: text = re.sub(r'\s', ' ', text)
  t = m__chunks(text) if break_on_hyphens else [x for x in re.split(r'(\s+)', text) if x]
  t.reverse()
  out = []
  while t
    ind = subsequent_indent if out else initial_indent
    w = width - len(ind)
    if drop_whitespace and t[-1].strip() == '' and out: t.pop()
    cur = []; n = 0
    while t and n + len(t[-1]) <= w: n += len(t[-1]); cur.append(t.pop())
    if t and len(t[-1]) > w
      left = w - n if w > 0 else 1
      if break_long_words and left > 0
        c = t[-1]
        e = left
        if break_on_hyphens and len(c) > left
          h = c.rfind('-', 0, left)
          if h > 0 and any(x != '-' for x in c[:h]): e = h + 1
        cur.append(c[:e])
        t[-1] = c[e:]
        if not t[-1]: t.pop()
      elif not cur: cur.append(t.pop())
      n = sum(map(len, cur))
    if drop_whitespace and cur and cur[-1].strip() == '': n -= len(cur[-1]); cur.pop()
    if cur
      if max_lines is None or len(out) + 1 < max_lines or (not t or drop_whitespace and len(t) == 1 and not t[0].strip()) and n <= w: out.append(ind + ''.join(cur))
      else
        while cur
          if cur[-1].strip() and n + len(placeholder) <= w: cur.append(placeholder); out.append(ind + ''.join(cur)); break
          n -= len(cur[-1])
          cur.pop()
        else
          if out and len(out[-1].rstrip()) + len(placeholder) <= width: out[-1] = out[-1].rstrip() + placeholder
          else: out.append(ind + placeholder.lstrip())
        break
  out
m__fill(text, width=70, **k) = '\n'.join(m__wrap(text, width, **k))
m__shorten(text, width, **k) = m__fill(' '.join(text.strip().split()), width, max_lines=1, **k)
m__dedent(text)
  if not isinstance(text, str): raise TypeError(f"expected str object, not '{type(text).__name__}'")
  ls = [l if l.strip() else '' for l in text.split('\n')]
  ps = [re.match(r'[ \t]*', l)[0] for l in ls if l]
  if not ps: return '\n'.join(ls)
  a = min(ps); b = max(ps)
  k = 0
  while k < len(a) and k < len(b) and a[k] == b[k]: k += 1
  '\n'.join([l[k:] for l in ls])
m__indent(text, prefix, predicate=None) = ''.join([prefix + l if (predicate(l) if predicate else l.strip()) else l for l in text.splitlines(True)])
