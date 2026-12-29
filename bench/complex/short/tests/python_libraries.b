b python_libraries
import itertools
from math import gcd
from collections import Counter
best(xs) = max([a * b for a, b in combinations(xs 2)])
three(xs n) = len([1 for (a b c) in itertools.combinations(xs 3) if a + b + c == n])
some(xs n) = [c for n in range(1 n + 1) for c in combinations(xs n)]
orders(s) = sort(["".join(p) for p in permutations(s len(s))])
two(xs) = list(permutations(xs 2))
gaps(xs) = [b - a for a, b in pairwise(xs)]
run(xs) = list(accumulate(xs))
tally(s) = Counter(s)
cells(w h) = [(x y) for x, y in product(range(w) range(h))]
bits(n) = ["".join(p) for p in product("01" n)]
once_each(xs) = list(dict.fromkeys(xs))
zeros(xs) = dict.fromkeys(xs 0)
nums(a b) = (gcd(a b) math.gcd(a b) lcm(a b) isqrt(a))
? best([3 1 5]) == 15
? three([1 2 3 4 5] 8) == 2
? map(some([1 2 3] 2) sum(it)) == [1 2 3 3 4 5]
? some([1 2 3] 2)[3:] == [(1 2) (1 3) (2 3)]
? orders("abc") == ["abc" "acb" "bac" "bca" "cab" "cba"]
? two([1 2 3]) == [(1 2) (1 3) (2 1) (2 3) (3 1) (3 2)]
? gaps([1 4 9]) == [3 5]
? gaps([]) == []
? run([1 2 3]) == [1 3 6]
? tally("abca") == {"a": 2 "b": 1 "c": 1}
? cells(2 2) == [(0 0) (0 1) (1 0) (1 1)]
? bits(2) == ["00" "01" "10" "11"]
? once_each(["b" "a" "b"]) == ["b" "a"]
? zeros(["b" "a"]) == {"a": 0 "b": 0}
? nums(12 18) == (6 6 36 3)
? [gcd(-12 18) gcd(0 5) gcd(0 0) lcm(4 0) lcm(-4 6)] == [6 5 0 0 12]
? [isqrt(x) for x in [0 1 3 4 99 100 4611686018427387903]] == [0 1 1 2 9 10 2147483647]
? combinations([1 2] 3) == []
# a value may be called like a library
marks(math) = [k for k, v in math.items() if v > 1]
words_in(dict w) = w in dict and dict.get(w) > 0
? marks({"a": 1 "b": 2}) == ["b"]
? words_in({"a": 1} "a")
? collections.Counter("aab") == {"a": 2 "b": 1}
