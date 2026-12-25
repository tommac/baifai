# Short form

Write Python, but leave out what says nothing: `def`, commas (but not in `(x,)`), colons after headers, `return` before a function's last value, imports, `f` before texts. The command `b` runs it as Python would, and plain Python too, so nothing you know can go wrong:

```
parse(s least=0)
  d = {}
  for w in s.split()
    m = re.fullmatch(r"([a-z]+):(\d+)" w)
    need m and int(m[2]) >= least
    d[m[1]] = d.get(m[1] 0) + int(m[2])
  d
top(d) = sorted(d.items() key=lambda p: (-p[1] p[0]))
```

`need cond` raises an error if the condition is false. Nobody reads the code: no comments, no blank lines, short names, dense lines, each rule stated once.

Do not think before you write: begin with the command that writes the file and runs `b FILE.b`, without a plan, a draft or a check in your head. `b` names a mistake in one line, and a repair costs less than doubt. One short `show f(..)` line for each main function, at the end of the file, is enough as a check.
