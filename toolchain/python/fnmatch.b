m__as_re(p)
  r = ''; i = 0; n = len(p)
  while i < n
    c = p[i]; i += 1
    j = i
    if c == '['
      if j < n and p[j] == '!': j += 1
      if j < n and p[j] == ']': j += 1
      while j < n and p[j] != ']': j += 1
    if c == '*': r += r'[\s\S]*'
    elif c == '?': r += r'[\s\S]'
    elif c != '[' or j >= n: r += re.escape(c)
    else
      s = p[i:j]; i = j + 1; no = s[0] == '!'
      if no: s = s[1:]
      k = 0; t = ''
      while k < len(s)
        if k + 2 < len(s) and s[k + 1] == '-'
          if s[k] <= s[k + 2]: t += re.escape(s[k]) + '-' + re.escape(s[k + 2])
          k += 3
        else: t += '\\' + s[k] if s[k] in '\\]^-[' else s[k]; k += 1
      r += (r'[\s\S]' if no else r'(?!)') if not t else '[' + ('^' if no else '') + t + ']'
  r
m__fnmatchcase(name, pat) = re.fullmatch(m__as_re(pat), name) is not None
m__fnmatch(name, pat) = m__fnmatchcase(name, pat)
m__filter(names, pat)
  r = re.compile(m__as_re(pat))
  [x for x in names if r.fullmatch(x)]
