!b
opens(c) = c == "{" or c == '['
closes(c) = c == "}" or c == ']'
depth(t)
  d = m = 0
  for c in t
    if opens(c): d += 1
    elif closes(c): d -= 1
    m = max(m d)
  m
kinds(x) = ["{x}" "{x + 1}|{x:>3}" "{" + str(x) + "}" "{}" "{ }" '{"a": 1}' "{{x}}" "{{x}} {x}" "a{2,3}" "{0}" f"{{{x}}}" f"{{" "{x" "x}"]
pick(d k) = '{d["k"]}|{d[k]}|{"yes" if k in d else "no"}|{", ".join(d)}'
joined(xs) = "{" + ", ".join(xs) + "}"
? depth("a{b[c]{}}") == 2
? kinds(5)[0:4] == ["5" "6|  5" "{" + "5}" "{}"]
? kinds(5)[4:8] == ["{ }" "{\"a\": 1}" "{{" + "x}}" "{" + "x} 5"]
? kinds(5)[8:] == ["a{2,3}" "{0}" "{" + "5}" "{" "{x" "x}"]
? pick({"k": 7} "k") == "7|7|yes|k"
? joined(["a" "b"]) == "{" + "a, b}"
? """{"a": {"b": [1, 2]}}""" == '{"a": {"b": [1, 2]' + "}}"
? "{ color: red; }" == "{" + " color: red; }"
