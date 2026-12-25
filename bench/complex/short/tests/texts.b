!b texts
rec Node v l r
rec Item name price
grow(n) = Node(n none none) if n == 0 else Node(n grow(n - 1) none)
one(n) = "{grow(n)}"
opt(n) = "{grow(n) if n else None}"
f(b) = str(b) + "|" + str([b]) + "|" + str(none)
h(x) = "{x}|{[x "a\"b" "it's" "q\n"]}|{(x 1)}|{(x)}|{({x})}|{ ({x: [x]}) }"
k(x) = "{x > 1}|{[x > 1 False]}|{(x > 1)}|" + repr("a") + str(set())
m(x) = str(x if x else None) + str([x None]) + str(dict(a=(x (x x))))
z(xs) = str(xs) + str({1: {2: 3}}) + str({})
low(xs) = "smallest {min(xs) if xs else None}"
name(d k) = "is {d.get(k)}"
lots(xs) = str({x for x in xs}) + str({x: x > 1 for x in xs})
one1(x) = str((x))+ str([(x)])
pr(xs)
  for x in xs: say x
  say xs
rp(d k) = repr(d.get(k)) + repr([d.get(k)])
? one(1) == "Node(1 Node(0 none none) none)"
? opt(0) == "None"
? opt(1) == "Node(1 Node(0 none none) none)"
? h("p") == f"p|['p', 'a\"b', \"it's\", 'q\\n']|('p', 1)|p|{{'p'}}|{{'p': ['p']}}"
? k(2) == "True|[True, False]|True|'a'set()"
? m(1) == f"1[1, None]{{'a': (1, (1, 1))}}"
? m(0) == f"None[0, None]{{'a': (0, (0, 0))}}"
? z([2 3]) == f"[2, 3]{{1: {{2: 3}}}}{{}}"
? f(Item("a" 1)) == "Item(\"a\" 1)|[Item(\"a\" 1)]|None"
? low([]) == "smallest None"
? low([3 2]) == "smallest 2"
? name({"a": "b"} "a") == "is b"
? name({"a": "b"} "c") == "is None"
? lots([2 1]) == f"{{1, 2}}{{2: True, 1: False}}"
? one1(4) == "4[4]"
? pr([True]) == "True\n[True]"
? rp({"a": "b"} "a") == "'b'['b']"
? rp({"a": "b"} "c") == "None[None]"
