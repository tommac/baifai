!b
xs = [3 1 2]
moved(xs) = {c c + 32 for c in xs}
sizes(ws) = {w len(w) for w in ws if w}
none_of(f) = f()
two(s) = {w + ":" for w in s}
? sorted(xs key=x->-x) == [3 2 1]
? max(["a" "bcd" "ef"] key=w->len(w)) == "bcd"
? reduce((a b)->a * 10 + b xs) == 312
? none_of(()->5) == 5
? moved([1 2]) == {1: 33 2: 34}
? sizes(["a" "" "bcd"]) == {"a": 1 "bcd": 3}
? two("ab") == {"a:" "b:"}
? {1 2 3} == set(xs)
? [x - 1 for x in xs if x-1 > 0] == [2 1]
