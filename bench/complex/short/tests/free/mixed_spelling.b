import re
PAT = re.compile(
    r"(?P<a>[a-z]+)"
    r"|(?P<n>[0-9]+)"
)
NAMES = ["x", "y"
  "z"]
TPL = "{name}: {v}"
class K:
    MSG = ("one "
           "two")
    def __init__(self, a, b):
        self.a = a
        self.b = b
    def text(self, name):
        return TPL.replace("{name}", name).replace("{v}", f"<{self.a}>")
    both(self x)
      (self.a self.b x)
def kinds(s):
    return [m.lastgroup for m in PAT.finditer(s)]
def fill(name):
    return "{name}".replace("{name}", name) + ("a"
        "b")
pair(a b)
  "{a}-{b}"
COL = ["red" "blue"]
three(a b c) = [a b c "s" "t"]
? kinds("ab12") == ["a" "n"]
? NAMES == ["x" "yz"]
? K.MSG == "one two"
? K(1 2).text("q") == "q: <1>"
? K(1 2).both(3) == (1 2 3)
? fill("n") == "nab"
? pair(1 2) == "1-2"
? COL == ["red" "blue"]
? three(1 2 3) == [1 2 3 "s" "t"]
