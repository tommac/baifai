!b dense7
valid(s) = s and s.isalpha()
named(n) = n > 2 and "big"
good(s)
  if len(s) > 5: return false
  s and s[0] == "a"
used(s)
  if valid(s): return "yes"
  "no" if not valid(s) else "?"
closed(t) = t and t[0] == t[-1]
both(a b) = a and b and a[0] == b
? bool(valid("ab"))
? not valid("")
? valid("ab") == true
? valid("") != false
? used("ab") == "yes"
? used("a1") == "no"
? keep(["a" "" "b1"] valid(it)) == ["a"]
? "{bool(closed([1 2 1]))}" == "true"
? bool(both([1] 1))
? not both([] 1)
? any(["" "a"] x: x and x == "a")
? named(3) and not named(1)
? good("abc") == true and good("abcdefg") == false and good("") != false
