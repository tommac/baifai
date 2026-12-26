!b
grep(t) = re.findall(rf"\b{t}\d+" "ab12 b3 ab4")
name(n) = "{n}"
shown(n) = "Hello {who}, {n}"
later()
  who = 3
  who
fill(t m)
  for (k v) in m.items(): t = t.replace("{" + k + "}" str(v))
  t
? shown(1) == "Hello " + "{who}, {n}"
? grep("ab") == ["ab12" "ab4"]
? U"x" + u"y" == "xy"
? "{nobody} {" == "{nobody" + "} {"
? fill("Hi [n], {k}!" {"k": "Bo"}) == "Hi [n], Bo!"
