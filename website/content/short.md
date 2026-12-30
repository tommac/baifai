# Short form

This experimental form accepts a subset of Python spelling and some shorter forms. Check the result on your inputs. Save this example as `shop.b`.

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

`need` rejects a false condition. Generated calls show observations. Write an expected result to check intent on a particular input.
