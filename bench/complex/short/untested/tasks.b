!b tasks
rec Task name mins after
read(text)
  ts = {}
  for line in text.split("\n")
    m = re.fullmatch(r"(\w+)\s+(\d+)(?:\s*<\s*([\w,]+))?" line.strip())
    if m is none: fail "bad line {line}"
    (_ name mins deps) = m
    need name not in ts "{name} twice"
    ts[name] = Task(name int(mins) deps.split(",") if deps else [])
  for t in ts.values()
    for d in t.after: need d in ts "unknown {d}"
  ts
order(text)
  ts = read(text)
  done = []; left = sorted(ts.keys())
  while left
    ready = [n for n in left if all(d in done for d in ts[n].after)]
    need ready "circle"
    n = ready[0]
    done.append(n); left.remove(n)
  done
finish(text)
  ts = read(text); end = {}
  for n in order(text)
    end[n] = max([end[d] for d in ts[n].after] + [0]) + ts[n].mins
  end
critical(text)
  ts = read(text); end = finish(text)
  if not end: return []
  n = min(k for k in end if end[k] == max(end.values()))
  path = [n]
  while ts[n].after
    n = sorted(ts[n].after key=lambda d: (-end[d] d))[0]
    path.insert(0 n)
  path
