!b look_around
code(c) = re.fullmatch(r"[A-Z](?!00)[0-9]{2}" c) is not None
groups(n) = re.sub(r"\B(?=(?:\d{3})+$)" "," n)
after(s) = re.findall(r"(?<=id=)\w+" s)
words(s) = re.findall(r"\b(?!the\b|a\b)\w+" s)
strong(s) = bool(re.match(r"(?=.*\d)(?=.*[a-z]).{6,}$" s))
low(s) = re.findall(r"(?i)(?<!no )cat" s)
? code("A05")
? not code("A00")
? groups("1234567") == "1,234,567"
? after("id=ab uid=c1 d=x") == ["ab" "c1"]
? words("the cat then a dog") == ["cat" "then" "dog"]
? strong("abc123")
? not strong("abcdef")
? low("Cat no cat NO CAT cat") == ["Cat" "cat"]
