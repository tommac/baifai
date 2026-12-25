!b router
match_route(pattern path)
  a = pattern.strip("/").split("/"); b = path.strip("/").split("/")
  got = {}
  for i, p in enumerate(a)
    if p == "*": return {**got, "rest": "/".join(b[i:])}
    if i >= len(b): return none
    if p.startswith(":")
      if not b[i]: return none
      got[p[1:]] = b[i]
    elif p != b[i]: return none
  got if len(a) == len(b) else none
route(table path)
  best = none
  for i, (pattern name) in enumerate(table)
    m = match_route(pattern path)
    if m is none: continue
    score = (pattern.count("*") pattern.count(":") i)
    if best is none or score < best[0]: best = (score name m)
  need best "404 {path}"
  (best[1] best[2])
query(s)
  out = {}
  for part in s.lstrip("?").split("&")
    if not part: continue
    (k _ v) = part.partition("=")
    out.setdefault(k []).append(v.replace("+" " "))
  out
