!b counters
from collections import Counter, defaultdict
C1(a b) = Counter(a) - Counter(b)
C2(a b) = Counter(a) + Counter(b)
C3(a b)
  c = Counter(a)
  c.subtract(b)
  c
C4(a) = Counter(a).most_common(2)
C4b(a) = Counter(a).most_common()
C5(a) = Counter(a).total()
C6(a) = list(Counter(a).elements())
C7(a b)
  c = Counter(a)
  c.update(b)
  c
C8(a b) = Counter(a) & Counter(b)
C10(a b)
  c = Counter(a)
  c += Counter(b)
  c
C11(a b)
  c = Counter(a)
  c -= Counter(b)
  c
C12(xs)
  c = Counter()
  for x in xs: c.update(x)
  c
C13(xs)
  d = defaultdict(Counter)
  for k v in xs
    d[k].update(v)
  d
C14(xs)
  d = {}
  for x in xs: d.update(x)
  d
C15(xs)
  d = Counter()
  def go(i)
    if i < len(xs)
      d.update(xs[i])
      go(i + 1)
  go(0)
  d.most_common(1)[0]
C16(t) = [w for w n in Counter(t.split()).most_common(3)]
total(d) = len(d)
C17(d) = d.total()
kw(S) = dict(S=S E=1)
? C1("aab" "abb") == {"a": 1}
? C2("aab" "abb") == {"a": 3 "b": 3}
? C3("aab" "abb") == {"a": 1 "b": -1}
? C4("abbccc") == [("c" 3) ("b" 2)]
? C4b("babcab") == [("b" 3) ("a" 2) ("c" 1)]
? C5("abc") == 3
? C6("aba") == ["a" "a" "b"]
? C7("aab" "abb") == {"a": 3 "b": 3}
? C7("aab" {"a": 4 "z": 0}) == {"a": 6 "b": 1 "z": 0}
? C8("aab" "abbc") == {"a": 1 "b": 1}
? C10("aab" "abb") == {"a": 3 "b": 3}
? C11("aab" "abb") == {"a": 1}
? C12([{"a": 1} {"a": 2 "b": 5}]) == {"a": 3 "b": 5}
? C13([("x" "ab") ("y" "a") ("x" "b")]) == {"x": {"a": 1 "b": 2} "y": {"a": 1}}
? C14([{"a": 1} {"a": 2 "b": 5}]) == {"a": 2 "b": 5}
? C15(["ab" "bc"]) == ("b" 2)
? C16("d a b a b c") == ["a" "b" "d"]
? C17({"a": 5}) == 1
? kw(2) == {"S": 2 "E": 1}
