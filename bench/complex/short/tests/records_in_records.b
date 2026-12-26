!b records_in_records
rec Node v l r
rec Trie end kids
rec Dir name size subs
add(t x)
  if t is none: return Node(x none none)
  if x < t.v: t.l = add(t.l x)
  elif x > t.v: t.r = add(t.r x)
  t
grow(xs)
  t = none
  for xs: t = add(t it)
  t
walk(t) = walk(t.l) + [t.v] + walk(t.r) if t else []
high(t) = 1 + max(high(t.l) high(t.r)) if t else 0
put(t w)
  if not w: return Trie(true t.kids)
  k = w[0]
  t.kids[k] = put(t.kids.get(k Trie(false {})) w[1:])
  t
words(t pre)
  if t.end: emit pre
  for (k u) in sort(t.kids.items()): for w in words(u pre + k): emit w
total(d) = d.size + sum(d.subs total(it))
flat(d) = [d.name] + [n for s in d.subs for n in flat(s)]
home() = Dir("home" 1 [Dir("a" 2 []) Dir("b" 3 [Dir("c" 4 [])])])
? walk(grow([3 1 2 5 4])) == [1 2 3 4 5]
? high(grow([3 1 2 5 4])) == 3
? grow([2 1]) == Node(2 Node(1 none none) none)
? grow([2 1 3]) != grow([1 2 3])
? "{grow([2 1 3])}" == "Node(2 Node(1 none none) Node(3 none none))"
? words(put(put(put(Trie(false {}) "to") "tea") "t") "") == ["t" "tea" "to"]
? "{put(Trie(false {}) "ab")}" == f"Trie(false {{\"a\": Trie(false {{\"b\": Trie(true {{}})}})}})"
? total(home()) == 10
? flat(home()) == ["home" "a" "b" "c"]
? "{home()}" == "Dir(\"home\" 1 [Dir(\"a\" 2 []) Dir(\"b\" 3 [Dir(\"c\" 4 [])])])"
