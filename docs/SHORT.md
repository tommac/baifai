# Short form

Write Python, but leave out what says nothing: `def`, commas (but not in `(x,)`), colons after headers, `return` before a function's last value, imports, `f` before texts. The command `baifai FILE.b` runs the program without types or Python. Plain Python spelling works too.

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

Run `baifai FILE.b` with an example such as `show top(parse("a:3" 0))` at the end of the file. Add `? top({"a": 3}) == [("a", 3)]` to test a result. A failed test exits 1. After 30 million steps the interpreter stops with exit 3.

Use `baifai check FILE.b --json` to infer types, check the program and try generated calls, even on a file with just functions. `baifai compile FILE.b NEW.bf` runs the written tests and saves the module without exploring. Both work with just the executable. See [the typed command](SHORT_REFERENCE.md#typed-command) for the response and limits. A generated value says what happened. Use a written assertion for an expected answer and a strict result contract for a proof.
