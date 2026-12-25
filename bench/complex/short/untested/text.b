!b text
words(t) = [w.lower() for w in re.findall(r"[A-Za-z']+" t)]
top(t n)
  c = {}
  for w in words(t): c[w] = c.get(w, 0) + 1
  return sorted(c.items(), key=lambda x: (-x[1], x[0]))[:n]
title(s)
  small = {"a" "an" "of" "the" "and"}
  out = []
  for i, w in enumerate(s.split())
    out.append(w.lower() if i > 0 and w.lower() in small else w[0].upper() + w[1:].lower())
  return " ".join(out)
caesar(s k)
  r = ""
  for c in s
    if c.isupper(): r += chr((ord(c) - ord("A") + k) % 26 + ord("A"))
    elif c.islower(): r += chr((ord(c) - ord("a") + k) % 26 + ord("a"))
    else: r += c
  return r
rle(s)
  out = ""; i = 0
  while i < len(s)
    j = i
    while j < len(s) and s[j] == s[i]: j += 1
    out += f"{j - i}{s[i]}"
    i = j
  return out
unrle(s) = "".join(c * int(n) for (n c) in re.findall(r"(\d+)(\D)" s))
palindromes(t)
  return sorted({w for w in words(t) if len(w) > 2 and w == w[::-1]}, key=len, reverse=True)
