!b python_names
? "a".ljust(5 ".") == "a...."
? "+7".zfill(5) == "+0007"
? "+7".rsplit("ab" 1) == ["+7"]
? "\ta\r\nb\n\nc\r".split("ab") == ["\ta\r\nb\n\nc\r"]
? "A1 b2".strip("a") == "A1 b2"
? "a,b,,c".rsplit(" a" 1) == ["a,b,,c"]
? set([2 3]).symmetric_difference([1 2]) == set([1 3])
? set([1]).isdisjoint([1]) == false
? "-5".split("ab" 1) == ["-5"]
? 4611686018427387903 | 0 == 4611686018427387903
? 1 >> 0 == 1
? "a".startswith(" a") == false
? 0 ^ 0 == 0
? "A1 b2".rfind("a") == -1
? "  a b ".rsplit("a" 0) == ["  a b "]
? "a".strip("a") == ""
? "a".zfill(0) == "a"
? "\ta\r\nb\n\nc\r".isspace() == false
? "A1 b2".find("-") == -1
? "xx--yy--".upper() == "XX--YY--"
? int("ff" 16) == 255
? "".split("ab" 1) == [""]
? "aaa".removesuffix(" a") == "aaa"
? set([1 2]).intersection([1 2]) == set([1 2])
? "a,b,,c".isdigit() == false
? "A1 b2".split("a") == ["A1 b2"]
? "aXbXc".lstrip() == "aXbXc"
? "AB".lstrip("-") == "AB"
? "aXbXc".find("ab") == -1
? (set([1 2 3]) > set([1 2 3])) == false
? "ab".endswith("a") == false
? "xx--yy--".find("a") == -1
? "a,b,,c".count("a") == 1
? "aaa".split(" a" 2) == ["aaa"]
? set([1]).intersection([1 2 3]) == set([1])
? "-5".rjust(5 "é") == "ééé-5"
? -256 | 63 == -193
? "a".rstrip("-") == "a"
? set([1 2]).difference([2 3]) == set([1])
? "  a b ".rsplit("-" 0) == ["  a b "]
? "AB".upper() == "AB"
? "\ta\r\nb\n\nc\r".rpartition(" a") == ("" "" "\ta\r\nb\n\nc\r")
? "ab".split("-" 2) == ["ab"]
? "xx--yy--".rstrip("ab") == "xx--yy--"
? (255 & 63) + (255 | 63) * 0 + (255 ^ 63) * 0 == 63
? "é€é".startswith("-") == false
? set([1 2]).symmetric_difference([1 2 3]) == set([3])
? "+7".partition("ab") == ("+7" "" "")
? "aab".endswith("ab") == true
? "é€é".lstrip(" a") == "é€é"
? "xx--yy--".center(4) == "xx--yy--"
? "A1 b2".strip() == "A1 b2"
? -7 >> 63 == -1
? "  a b ".split("a" 0) == ["  a b "]
? 1 | 1 == 1
? set([1]).issubset([1]) == true
? "".endswith("ab") == false
? "a,b,,c".split("ab") == ["a,b,,c"]
? "é€é".rsplit("-" 1) == ["é€é"]
? "é€é".split(" a" 1) == ["é€é"]
? "aXbXc".isupper() == false
? "-5".isalnum() == false
? 0 << 40 == 0
? set([2 3]).isdisjoint([1]) == true
? "aab".removesuffix("-") == "aab"
? "AB".ljust(0 ".") == "AB"
? pow(-256 0) == 1
? "\ta\r\nb\n\nc\r".count("-") == 0
? (set([1 2]) >= set([1 2 3])) == false
? 1 << 40 == 1099511627776
? "  a b ".zfill(5) == "  a b "
? "-5".isalpha() == false
? "xx--yy--".rsplit(" a" 2) == ["xx--yy--"]
? "-5".rsplit(" a" 0) == ["-5"]
? "a,b,,c".startswith("a") == true
? "+7".rjust(5 "é") == "ééé+7"
? "  a b ".rstrip("ab") == "  a b "
? (255) ** 1 == 255
? "".split("ab") == [""]
? "+7".rsplit(" a" 0) == ["+7"]
? set([1 2 3]).intersection([1 2 3]) == set([1 2 3])
? "ab".splitlines() == ["ab"]
? "\ta\r\nb\n\nc\r".zfill(0) == "\ta\r\nb\n\nc\r"
? "aXbXc".rsplit("ab" 0) == ["aXbXc"]
? (set([1 2 3]) & set([1 2])) == set([1 2])
? "a,b,,c".find("ab") == -1
? "a".split("-" 1) == ["a"]
? 0 ^ 40 == 40
? "AB".rstrip("-") == "AB"
? "\ta\r\nb\n\nc\r".zfill(4) == "\ta\r\nb\n\nc\r"
? "\ta\r\nb\n\nc\r".rpartition("ab") == ("" "" "\ta\r\nb\n\nc\r")
? "  a b ".startswith(" a") == false
? "aaa".rpartition(" a") == ("" "" "aaa")
? "A1 b2".find("ab") == -1
? hex(0) == "0x0"
? set([1 2]).difference([1]) == set([2])
? -7 ^ 63 == -58
? (set([1 2 3]) | set([1 2])) == set([1 2 3])
? "ab".strip("a") == "b"
? "A1 b2".rsplit("ab" 0) == ["A1 b2"]
? "+7".islower() == false
? "é€é".rsplit("a" 1) == ["é€é"]
? 7 | 0 == 7
? (set([1 2]) | set([1 2])) == set([1 2])
? 4611686018427387903 >> 0 == 4611686018427387903
? "aXbXc".center(0) == "aXbXc"
? "+7".startswith("-") == false
? "ab".partition("ab") == ("" "ab" "")
? "+7".rstrip("ab") == "+7"
? (set([2 3]) - set([2 3])) == set([])
? 4611686018427387903 | 40 == 4611686018427387903
? set([2 3]).union([1 2 3]) == set([1 2 3])
? "+7".split("-" 0) == ["+7"]
? "+7".rfind("ab") == -1
? "+7".rpartition("ab") == ("" "" "+7")
? "aab".split("ab" 2) == ["a" ""]
? "a".rfind(" a") == -1
? "-5".split(" a" 1) == ["-5"]
? 0 << 0 == 0
? "a".split(" a" 1) == ["a"]
? "aaa".rfind("a") == 2
? "a,b,,c".removesuffix(" a") == "a,b,,c"
? "-5".center(0) == "-5"
? "A1 b2".removeprefix("ab") == "A1 b2"
? "AB".strip() == "AB"
? "xx--yy--".isspace() == false
? "AB".split(" a" 0) == ["AB"]
? "a,b,,c".rjust(5 "é") == "a,b,,c"
? 255 >> 1 == 127
? "xx--yy--".isdigit() == false
? "é€é".count("ab") == 0
? "xx--yy--".zfill(0) == "xx--yy--"
? "aab".split("ab" 1) == ["a" ""]
? 0 >> 0 == 0
? "ab".split() == ["ab"]
? "\ta\r\nb\n\nc\r".count("ab") == 0
? "aab".split("ab" 0) == ["aab"]
? "ab".ljust(0 ".") == "ab"
? "".rsplit("a") == [""]
? "aXbXc".lstrip(" a") == "XbXc"
? set([1]).issubset([1 2 3]) == true
? set([1]).intersection([2 3]) == set([])
? "aaa".find("-") == -1
? set([2 3]).difference([1]) == set([2 3])
? "aab".isupper() == false
? "aXbXc".rsplit("-" 1) == ["aXbXc"]
? "AB".rpartition("-") == ("" "" "AB")
? "\ta\r\nb\n\nc\r".rsplit("ab" 1) == ["\ta\r\nb\n\nc\r"]
? "\ta\r\nb\n\nc\r".rfind(" a") == -1
? (set([1 2 3]) - set([1])) == set([2 3])
? set([1 2]).intersection([1]) == set([1])
? "aXbXc".count("ab") == 0
? "A1 b2".rfind("ab") == -1
? "a".split("a" 1) == ["" ""]
? "-5".split("a" 2) == ["-5"]
? "".rsplit("ab" 0) == [""]
? "AB".strip(" a") == "AB"
? set([2 3]).difference([2 3]) == set([])
? "".split(" a" 2) == [""]
? "é€é".rsplit(" a" 1) == ["é€é"]
? "xx--yy--".split(" a" 2) == ["xx--yy--"]
? (set([2 3]) > set([1 2 3])) == false
? "a".partition("-") == ("a" "" "")
? "\ta\r\nb\n\nc\r".strip("-") == "\ta\r\nb\n\nc\r"
? "a,b,,c".strip(" a") == ",b,,c"
? "-5".ljust(5 ".") == "-5..."
? (-7 & 63) + (-7 | 63) * 0 + (-7 ^ 63) * 0 == 57
? "aab".split("-" 1) == ["aab"]
? "ab".rfind("-") == -1
? int("-101" 2) == -5
? "xx--yy--".split("ab" 1) == ["xx--yy--"]
? "aaa".rstrip(" a") == ""
? pow(-7 1) == -7
? "A1 b2".ljust(0 ".") == "A1 b2"
? "a,b,,c".ljust(5 ".") == "a,b,,c"
? "ab".removesuffix("-") == "ab"
? "xx--yy--".split("-" 2) == ["xx" "" "yy--"]
? -4611686018427387903 | 1 == -4611686018427387903
? "a,b,,c".removesuffix("ab") == "a,b,,c"
? "A1 b2".endswith("ab") == false
? "".rstrip("ab") == ""
? "A1 b2".strip("ab") == "A1 b2"
? "  a b ".lstrip("-") == "  a b "
? "xx--yy--".endswith("-") == true
? "".rpartition("ab") == ("" "" "")
? (set([1 2]) <= set([1])) == false
? "aaa".isspace() == false
? "xx--yy--".removesuffix(" a") == "xx--yy--"
? "é€é".rsplit("a" 0) == ["é€é"]
? (set([1 2]) - set([2 3])) == set([1])
? "a,b,,c".removeprefix("ab") == "a,b,,c"
? "".center(5) == "     "
? "".endswith("a") == false
? "a".rjust(5 "é") == "ééééa"
? "xx--yy--".rjust(5 "é") == "xx--yy--"
? 7 << 1 == 14
? "é€é".removesuffix("-") == "é€é"
? (set([1 2]) >= set([2 3])) == false
? (set([1 2 3]) >= set([1 2])) == true
? "+7".zfill(0) == "+7"
? "xx--yy--".split("ab" 0) == ["xx--yy--"]
? (set([2 3]) - set([1 2 3])) == set([])
? "".rsplit("ab") == [""]
? "aaa".ljust(0 ".") == "aaa"
? "  a b ".center(0) == "  a b "
? "\ta\r\nb\n\nc\r".split(" a" 0) == ["\ta\r\nb\n\nc\r"]
? 0 ^ 3 == 3
? "  a b ".split("-" 0) == ["  a b "]
? "".removesuffix(" a") == ""
? "é€é".rjust(0 "é") == "é€é"
? "a,b,,c".rsplit("a" 0) == ["a,b,,c"]
? "-5".rsplit("-" 1) == ["" "5"]
? "é€é".center(5) == " é€é "
? "xx--yy--".count("a") == 0
? (set([2 3]) - set([1 2])) == set([3])
? "a,b,,c".rsplit(" a" 2) == ["a,b,,c"]
? "A1 b2".strip("-") == "A1 b2"
? "aXbXc".rsplit("ab") == ["aXbXc"]
? "".rsplit("a" 1) == [""]
? "\ta\r\nb\n\nc\r".split(" a") == ["\ta\r\nb\n\nc\r"]
? "ab".lstrip("-") == "ab"
? "aab".split() == ["aab"]
? -256 ^ 3 == -253
? "aXbXc".removesuffix(" a") == "aXbXc"
? pow(255 0) == 1
? "ab".removeprefix("ab") == ""
? "  a b ".rstrip(" a") == "  a b"
? "  a b ".split("a") == ["  " " b "]
? 255 >> 40 == 0
? set([1 2 3]).issuperset([1 2 3]) == true
? 4611686018427387903 | 1 == 4611686018427387903
? "".endswith(" a") == false
? "a".zfill(4) == "000a"
? "+7".rsplit("-") == ["+7"]
? set([2 3]).issubset([1]) == false
? "AB".split("-" 1) == ["AB"]
? "A1 b2".center(0) == "A1 b2"
? "+7".removeprefix("-") == "+7"
? "A1 b2".split("a" 1) == ["A1 b2"]
? "  a b ".lstrip(" a") == "b "
? set([2 3]).issuperset([1 2 3]) == false
? "A1 b2".rjust(5 "é") == "A1 b2"
? (set([1 2]) - set([1])) == set([2])
? "\ta\r\nb\n\nc\r".partition("a") == ("\t" "a" "\r\nb\n\nc\r")
? "é€é".split("a") == ["é€é"]
? "a".rfind("-") == -1
? "".ljust(5 ".") == "....."
? "ab".partition("a") == ("" "a" "b")
? "é€é".rsplit("-") == ["é€é"]
? "ab".zfill(0) == "ab"
? "é€é".rpartition("-") == ("" "" "é€é")
? "-5".rsplit("-") == ["" "5"]
? "AB".ljust(4 ".") == "AB.."
? "a,b,,c".zfill(0) == "a,b,,c"
? "a,b,,c".split("a" 2) == ["" ",b,,c"]
? set([1 2 3]).symmetric_difference([1 2 3]) == set([])
? "aXbXc".rstrip("-") == "aXbXc"
? "".rfind("a") == -1
? "".splitlines() == []
? "xx--yy--".rstrip("-") == "xx--yy"
? "a,b,,c".title() == "A,B,,C"
? 1 ^ 40 == 41
? "+7".center(5) == "  +7 "
? 4611686018427387903 | 63 == 4611686018427387903
? "AB".rjust(5 "é") == "éééAB"
? -4611686018427387903 ^ 2 == -4611686018427387901
? "aXbXc".ljust(0 ".") == "aXbXc"
? oct(0) == "0o0"
? "a".lower() == "a"
? "ab".rjust(5 "é") == "éééab"
? "aab".ljust(4 ".") == "aab."
? "\ta\r\nb\n\nc\r".split("a" 2) == ["\t" "\r\nb\n\nc\r"]
? (-4611686018427387903 & 40) + (-4611686018427387903 | 40) * 0 + (-4611686018427387903 ^ 40) * 0 == 0
? "a".split("-") == ["a"]
? "\ta\r\nb\n\nc\r".removesuffix("-") == "\ta\r\nb\n\nc\r"
? "AB".rjust(0 "é") == "AB"
? "xx--yy--".rstrip(" a") == "xx--yy--"
? "AB".rstrip("a") == "AB"
? "ab".removesuffix(" a") == "ab"
? (set([1 2 3]) | set([2 3])) == set([1 2 3])
? set([2 3]).symmetric_difference([1 2 3]) == set([1])
? "a,b,,c".count(" a") == 0
? "a,b,,c".center(4) == "a,b,,c"
? "aab".lstrip("ab") == ""
? (set([2 3]) & set([1 2 3])) == set([2 3])
? "aaa".rsplit(" a" 2) == ["aaa"]
? "+7".removeprefix("ab") == "+7"
? (set([2 3]) == set([2 3])) == true
? "é€é".removesuffix("ab") == "é€é"
? "".removeprefix("a") == ""
? "a,b,,c".split("-") == ["a,b,,c"]
? "xx--yy--".splitlines() == ["xx--yy--"]
? "é€é".partition(" a") == ("é€é" "" "")
? "é€é".strip(" a") == "é€é"
? (set([1 2 3]) <= set([1 2])) == false
? "\ta\r\nb\n\nc\r".rjust(4 "é") == "\ta\r\nb\n\nc\r"
? "aab".find("ab") == 1
? "aaa".rsplit("-" 1) == ["aaa"]
? "ab".removeprefix("-") == "ab"
? "a".find("a") == 0
? (set([1]) | set([1 2 3])) == set([1 2 3])
? "a".rpartition("a") == ("" "a" "")
? "é€é".rsplit("ab" 2) == ["é€é"]
? "+7".rpartition(" a") == ("" "" "+7")
? "aab".rsplit("a" 1) == ["a" "b"]
? "a,b,,c".removeprefix("-") == "a,b,,c"
? "é€é".rstrip(" a") == "é€é"
? "".isalnum() == false
? "A1 b2".rstrip(" a") == "A1 b2"
? bin(255) == "0b11111111"
? (set([1]) > set([2 3])) == false
? "  a b ".center(4) == "  a b "
? "".lstrip("ab") == ""
? "AB".zfill(0) == "AB"
? "-5".rstrip("a") == "-5"
? "A1 b2".islower() == false
? "AB".rsplit("a") == ["AB"]
? "a,b,,c".isalpha() == false
? "aab".removeprefix("-") == "aab"
? "aXbXc".removeprefix("a") == "XbXc"
? set([2 3]).issubset([1 2]) == false
? "aab".capitalize() == "Aab"
? "\ta\r\nb\n\nc\r".rsplit(" a" 2) == ["\ta\r\nb\n\nc\r"]
? "\ta\r\nb\n\nc\r".removesuffix("a") == "\ta\r\nb\n\nc\r"
? "aXbXc".split("ab") == ["aXbXc"]
? pow(-7 0) == 1
? "aaa".zfill(0) == "aaa"
? (set([1]) == set([1 2])) == false
? "xx--yy--".lstrip(" a") == "xx--yy--"
? "".rsplit("a" 0) == [""]
grow(xs)
  out = []
  seen = set()
  by = {}
  m = {"a": 1}
  out.extend(xs)
  out.extend(reversed(xs))
  out.insert(1 99)
  out.insert(-1 98)
  seen.add(3)
  seen.update(xs)
  seen.discard(1)
  seen.discard(1)
  seen |= set([8])
  m.update({"b": 2 "a": 5})
  m.setdefault("c" 9)
  m.setdefault("a" 9)
  for xs: by.setdefault(it % 2 []).append(it)
  g = m.pop("zz" 7)
  h = m.pop("b" 7)
  m.pop("zz" none)
  n = m.pop("zz" none)
  (out seen by m (g h) n == none)
? grow([1 2 3]) == ([1 99 2 3 3 2 98 1] set([2 3 8]) {0: [2] 1: [1 3]} {"a": 5 "c": 9} (7 2) true)
bits(n)
  a = n
  a <<= 3
  a |= 1
  a ^= 2
  a &= 255
  b = n
  b **= 2
  b //= 3
  b %= 5
  b >>= 1
  (a b)
? bits(7) == (59 0)
? map([[] [3 4]] next(it none)) == [none 3]
? map([[] [3 4]] next(it 9)) == [9 3]
? next([] + [1][1:]) fails "the first of nothing"
? bool([1][1:]) == false
? 2 ** -1 fails "a negative power is no whole number"
? 1 << -1 fails "a shift by a negative number"
? int("12" 2) fails "not a number: '12'"
? tuple("ab") == ["a" "b"]
