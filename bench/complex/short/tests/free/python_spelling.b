import re
P = re.compile(
    r"(?P<number>\d+)"
    r"|(?P<word>[a-z{]+(\.[a-z]+)?)"
    r"|\s+"
)
who = "Ann"
def kinds(s):
    return [(m.lastgroup, m.lastindex) for m in P.finditer(s)]
def told(a, b):
    raise ValueError("first "
                     f"{a} and {b}"
                     " but {who}" "{{b}}")
def message(f, *xs):
    try:
        f(*xs)
    except ValueError as e:
        return str(e)
def template(t="{who} is {what}"):
    return t.replace("{who}", who).replace("{what}", "here")
def names():
    return ["one"
            " two", "three"]
? kinds("12 a.b") == [("number", 1), (None, None), ("word", 2)]
? message(told, 1, 2) == "first 1 and 2 but " + "{who}" + "{{b}}"
? template() == "Ann is here"
? names() == ["one two", "three"]
