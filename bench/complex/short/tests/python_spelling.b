!b python_spelling
f0(xs ws m ps rows) = [x * 2 for x in xs if x > 1]
f1(xs ws m ps rows) = [x for x in xs]
f2(xs ws m ps rows) = [x for x in xs if x > 1 if x < 3]
f3(xs ws m ps rows) = [(i, x) for i, x in enumerate(xs)]
f4(xs ws m ps rows) = [k for k, n in ps if n == 2]
f5(xs ws m ps rows) = [k + str(n) for k, n in m.items()]
f6(xs ws m ps rows) = [y for r in rows for y in r if y % 2 == 1]
f7(xs ws m ps rows) = [(x, y) for x in xs if x > 1 for y in ws if y != "c"]
f8(xs ws m ps rows) = {x % 2 for x in xs}
f9(xs ws m ps rows) = {k: n + 1 for k, n in m.items() if n > 1}
f10(xs ws m ps rows) = {n: k for k, n in ps}
f11(xs ws m ps rows) = {y: len(r) for r in rows for y in r}
f12(xs ws m ps rows) = {1, 2, 1}
f13(xs ws m ps rows) = {5}
f14(xs ws m ps rows) = {"a": 1, "b": 2}
f15(xs ws m ps rows) = {"a": [1, 2], "b": [3]}
f16(xs ws m ps rows) = sum(x * x for x in xs)
f17(xs ws m ps rows) = sum(n for _, n in ps)
f18(xs ws m ps rows) = any(x > 2 for x in xs)
f19(xs ws m ps rows) = all(len(w) == 1 for w in ws)
f20(xs ws m ps rows) = ",".join(str(x) for x in xs)
f21(xs ws m ps rows) = "".join(w for w in ws if len(w) == 1)
f22(xs ws m ps rows) = len([w for w in ws if "a" in w])
f23(xs ws m ps rows) = max(len(w) for w in ws)
f24(xs ws m ps rows) = max((x for x in xs if x > 9), default=0)
f25(xs ws m ps rows) = min(xs, default=7)
f26(xs ws m ps rows) = next((w for w in ws if len(w) == 2), "none")
f27(xs ws m ps rows) = sorted(ps, key=lambda p: p[1])
f28(xs ws m ps rows) = sorted(ps, key=lambda p: (-p[1], p[0]))
f29(xs ws m ps rows) = sorted(ps, key=lambda p: p[1], reverse=True)
f30(xs ws m ps rows) = sorted(xs, reverse=True)
f31(xs ws m ps rows) = sorted(xs, reverse=False)
f32(xs ws m ps rows) = sorted(ws, key=len)
f33(xs ws m ps rows) = sorted(ws, key=len, reverse=True)
f34(xs ws m ps rows) = sorted(set(xs))
f35(xs ws m ps rows) = min(ps, key=lambda p: p[1])
f36(xs ws m ps rows) = max(ps, key=lambda p: p[1])
f37(xs ws m ps rows) = max(ws, key=len)
f38(xs ws m ps rows) = list(map(str, xs))
f39(xs ws m ps rows) = list(map(lambda x: x + 1, xs))
f40(xs ws m ps rows) = list(filter(lambda x: x > 1, xs))
f41(xs ws m ps rows) = dict((k, n) for k, n in ps)
f42(xs ws m ps rows) = set(len(w) for w in ws)
f43(xs ws m ps rows) = list(enumerate(ws, start=1))
f44(xs ws m ps rows) = "a-b-c".split("-", maxsplit=1)
f45(xs ws m ps rows) = [p[0] for p in ps]
f46(xs ws m ps rows) = [p[-1] for p in ps]
f47(xs ws m ps rows) = [[y for y in r if y > 1] for r in rows]
f48(xs ws m ps rows) = [c for c in "a#b" if c != "#"]
f49(xs ws m ps rows) = sorted([c for c in "cab" if c != "#" and c != "/"])
f50(xs ws m ps rows) = [x if x > 1 else 0 for x in xs]
f51(xs ws m ps rows) = sorted(m)
f52(xs ws m ps rows) = sorted(m.items(), key=lambda kv: (-kv[1], kv[0]))
f53(xs ws m ps rows) = [1, 2] == [1, 2] and True
f54(xs ws m ps rows) = None is None
f55(xs ws m ps rows) = xs is not None
? f0([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [6 4 4]
? f1([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [3 1 2 2]
? f2([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [2 2]
? f3([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [(0 3) (1 1) (2 2) (3 2)]
? f4([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ["b" "a"]
? f5([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ["a1" "k2" "x3"]
? f6([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [1 3 5]
? f7([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [(3 "b") (3 "aa") (2 "b") (2 "aa") (2 "b") (2 "aa")]
? f8([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == set([0 1])
? f9([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == {"k": 3 "x": 4}
? f10([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == {2: "a" 1: "c"}
? f11([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == {1: 2 2: 2 3: 1 4: 2 5: 2}
? f12([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == set([1 2])
? f13([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == set([5])
? f14([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == {"a": 1 "b": 2}
? f15([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == {"a": [1 2] "b": [3]}
? f16([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == 18
? f17([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == 5
? f18([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == true
? f19([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == false
? f20([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == "3,1,2,2"
? f21([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == "bc"
? f22([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == 1
? f23([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == 2
? f24([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == 0
? f25([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == 1
? f26([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == "aa"
? f27([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [("c" 1) ("b" 2) ("a" 2)]
? f28([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [("a" 2) ("b" 2) ("c" 1)]
? f29([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [("b" 2) ("a" 2) ("c" 1)]
? f30([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [3 2 2 1]
? f31([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [1 2 2 3]
? f32([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ["b" "c" "aa"]
? f33([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ["aa" "b" "c"]
? f34([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [1 2 3]
? f35([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ("c" 1)
? f36([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ("b" 2)
? f37([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == "aa"
? f38([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ["3" "1" "2" "2"]
? f39([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [4 2 3 3]
? f40([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [3 2 2]
? f41([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == {"b": 2 "a": 2 "c": 1}
? f42([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == set([1 2])
? f43([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [(1 "b") (2 "aa") (3 "c")]
? f44([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ["a" "b-c"]
? f45([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ["b" "a" "c"]
? f46([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [2 2 1]
? f47([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [[2] [3] [4 5]]
? f48([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ["a" "b"]
? f49([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ["a" "b" "c"]
? f50([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [3 0 2 2]
? f51([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == ["a" "k" "x"]
? f52([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == [("x" 3) ("k" 2) ("a" 1)]
? f53([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == true
? f54([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == true
? f55([3 1 2 2] ["b" "aa" "c"] {"a": 1 "k": 2 "x": 3} [("b" 2) ("a" 2) ("c" 1)] [[1 2] [3] [4 5]]) == true
loops(ps m)
  out = []
  for a, n in ps: out.append(n)
  for (k n) in m: out.append(n)
  for k, n in m.items(): out.append(n)
  for i, (a, n) in enumerate(ps, 5): out.append(i + n)
  if not out: raise ValueError("nothing")
  elif len(out) > 90: pass
  assert len(out) > 0, "empty"
  out
? loops([("a" 1) ("b" 2)] {"x": 7}) == [1 2 7 7 6 8]
sign(n)
  if n < 0: "neg"
  elif n == 0 
    "0"
  else "pos"
? map([-1 0 5] sign) == ["neg" "0" "pos"]
pay(who amount=1 note="-") = "{who} {amount} {note}"
? pay("al" note="hi") == "al 1 hi"
? pay("al", amount=3) == "al 3 -"
? pay(note="n" who="bo") == "bo 1 n"
twice(g)
  r = []
  for k in sort(g -it): r += k
  for k in map(sort(g it) it + 1): r += k
  r
? twice([1 2]) == [2 1 2 3]
rec Pt x y
? sorted([Pt(2 1), Pt(y=5, x=1)], key=lambda p: p.x)[0].y == 5
