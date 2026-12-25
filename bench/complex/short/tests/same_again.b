!b same_again
runs(s) = [(m[1] len(m[0])) for m in re.finditer(r"(.)\1*" s)]
twice(s) = re.findall(r"(\w)\1" s)
three(s) = re.sub(r"([a-z])\1{2,}" r"<\1>" s)
two(s) = [m[0] for m in re.finditer(r"([ab])\1\1+" s)]
pre(s) = re.search(r"x(.)\1*y" s)
low(s n)
  if n == 0: return (s 0)
  r = low(s + "a" n - 1)
  best = (r.0 r.1 + 1)
  best
? runs("aaabcc") == [("a" 3) ("b" 1) ("c" 2)]
? runs("") == []
? twice("hello aabbb") == ["l" "a" "b"]
? three("aaab bbb cc") == "<a>b <b> cc"
? two("aaabbaab") == ["aaa"]
? pre("aaxbbby") == ["xbbby" "b"]
? pre("xabby") == none
? low("" 3) == ("aaa" 3)
