import calendar, colorsys, difflib, fnmatch, io, itertools, os, posixpath, re, urllib.parse
from collections import Counter, OrderedDict, defaultdict
from decimal import Decimal, InvalidOperation, DivisionByZero
from string import digits
def printed(*xs, **kw):
    out = io.StringIO()
    print(*xs, file=out, **kw)
    return out.getvalue()
class Log:
    def __init__(self, quiet):
        self.seen = []
        self.quiet = quiet
    def __enter__(self):
        self.seen.append("in")
        return self
    def __exit__(self, kind, value, trace):
        self.seen.append(kind.__name__ if kind else None)
        return self.quiet
def guarded(quiet, fail):
    log = Log(quiet)
    try:
        with log as l:
            l.seen.append("body")
            if fail:
                raise KeyError("k")
            l.seen.append("end")
    except KeyError as e:
        log.seen.append("out " + str(e))
    return log.seen
def early():
    with Log(False) as l:
        return l.seen
def lines(t):
    with io.StringIO(t) as f:
        return [l.rstrip() for l in f]
def reading(t):
    f = io.StringIO(t)
    return f.readline(), f.read(2), f.tell(), f.read(), f.read()
class Route:
    def __init__(self, path):
        self.path = path
    def match(self, path):
        return path[len(self.path):] if path.startswith(self.path) else None
def numbered(n):
    ids = itertools.count(5, 2)
    return [next(ids) for i in range(n)]
def tried(d, x):
    try:
        return Decimal(d) / Decimal(x)
    except DivisionByZero:
        return "zero"
    except InvalidOperation:
        return "invalid"
def groups(rows):
    d = defaultdict(list)
    for k, v in rows:
        d[k].append(v)
    return d
def said(f):
    try:
        return repr(f())
    except Exception as x:
        return type(x).__name__ + ": " + str(x)
? said(lambda: printed("a", 1, sep="-", end="!")) == "'a-1!'"
? said(lambda: (guarded(True, True), guarded(False, True), guarded(False, False))) == '([\'in\', \'body\', \'KeyError\'], [\'in\', \'body\', \'KeyError\', "out \'k\'"], [\'in\', \'body\', \'end\', None])'
? said(lambda: early()) == "['in', None]"
? said(lambda: lines("a\nb \nc")) == "['a', 'b', 'c']"
? said(lambda: reading("one\ntwo")) == "('one\\n', 'tw', 6, 'o', '')"
? said(lambda: (Route("/a").match("/a/b"), Route("/x").match("/a"))) == "('/b', None)"
? said(lambda: numbered(3)) == '[5, 7, 9]'
? said(lambda: (tried("1", "0"), tried("0", "0"), tried("1", "x"))) == "('zero', 'invalid', 'invalid')"
? said(lambda: (int("0x1f", 0), int("0b11", 0), int("12", 0), int("ff", 16))) == '(31, 3, 12, 255)'
? said(lambda: int("0x", 0)) == "ValueError: invalid literal for int() with base 0: '0x'"
? said(lambda: "a\tb\x1b[0m\x7f") == "'a\\tb\\x1b[0m\\x7f'"
? said(lambda: ("straße".casefold(), "ẞ".casefold())) == "('strasse', 'ss')"
? said(lambda: re.findall(r"""(\d+)  # number\n?""", "12 # 7x", re.VERBOSE)) == "['12', '7']"
? said(lambda: groups([("a", 1), ("b", 2), ("a", 3)])) == "defaultdict(<class 'list'>, {'a': [1, 3], 'b': [2]})"
? said(lambda: (defaultdict(int, {"x": 2}), type(defaultdict(int)).__name__)) == "(defaultdict(<class 'int'>, {'x': 2}), 'defaultdict')"
? said(lambda: (OrderedDict([("a", 1), ("b", 2)]), OrderedDict())) == "(OrderedDict({'a': 1, 'b': 2}), OrderedDict())"
? said(lambda: (OrderedDict(a=1, b=2) == OrderedDict(b=2, a=1), OrderedDict(a=1, b=2) == {"b": 2, "a": 1})) == '(False, True)'
? said(lambda: (isinstance({}, OrderedDict), isinstance(OrderedDict(), dict), isinstance(Counter(), dict), type(Counter("a")))) == "(False, True, True, <class 'collections.Counter'>)"
def empty_pop(d):
    k = []
    if d.pop(k, 41) != 41:
        return False
    try:
        d.pop(k)
    except KeyError as e:
        return e.args[0] is k and len(d) == 0
    return False
def after_pop():
    d = {"a": 3}
    return (d.pop("a"), d.pop({"a"}, 17))
class NoHash:
    def __hash__(self):
        raise ValueError("hashed")
def pop_default(d, k):
    return d.pop(k, 7)
def get_default(d, k):
    return d.get(k, 7)
def delete_key(d, k):
    del d[k]
def pop_key(d, k):
    return d.pop(k)
? empty_pop({})
? empty_pop(Counter())
? empty_pop(defaultdict(list))
? after_pop() == (3, 17)
? pop_default({}, NoHash()) == 7
? said(lambda: pop_default({"a": 1}, NoHash())) == 'ValueError: hashed'
? said(lambda: pop_default({"a": 1}, [])) == "TypeError: unhashable type: 'list'"
? said(lambda: pop_default(OrderedDict(), [])) == "TypeError: unhashable type: 'list'"
? said(lambda: get_default({}, [])) == "TypeError: unhashable type: 'list'"
? said(lambda: delete_key({}, [])) == "TypeError: unhashable type: 'list'"
? said(lambda: pop_key(defaultdict(list), {"a"})) == "KeyError: {'a'}"
? said(lambda: digits + "x") == "'0123456789x'"
? said(lambda: (os.path.join("a", "b", "/c", "d"), os.path.join("a/", "b"))) == "('/c/d', 'a/b')"
? said(lambda: (os.path.splitext("x/a.tar.gz"), os.path.splitext(".bashrc"))) == "(('x/a.tar', '.gz'), ('.bashrc', ''))"
? said(lambda: (os.path.basename("/a/b.c"), os.path.dirname("/a/b.c"), os.path.normpath("a/./b/../c//d"))) == "('b.c', '/a', 'a/c/d')"
? said(lambda: (posixpath.relpath("/a/b/c", "/a/d"), posixpath.commonpath(["/a/b/c", "/a/b/d"]), posixpath.isabs("a"))) == "('../b/c', '/a/b', False)"
? said(lambda: posixpath.relpath("")) == 'ValueError: no path specified'
? said(lambda: difflib.get_close_matches("appel", ["ape", "apple", "peach", "puppy"])) == "['apple', 'ape']"
? said(lambda: difflib.SequenceMatcher(None, "abcd", "bcde").ratio()) == '0.75'
? said(lambda: difflib.SequenceMatcher(None, "qabxcd", "abycdf").get_opcodes()) == "[('delete', 0, 1, 0, 0), ('equal', 1, 3, 0, 2), ('replace', 3, 4, 2, 3), ('equal', 4, 6, 3, 5), ('insert', 6, 6, 5, 6)]"
? said(lambda: list(difflib.unified_diff(["a", "b", "c"], ["a", "x", "c"], "old", "new", lineterm=""))) == "['--- old', '+++ new', '@@ -1,3 +1,3 @@', ' a', '-b', '+x', ' c']"
? said(lambda: (fnmatch.fnmatch("a.py", "*.py"), fnmatch.fnmatch("ab", "a[!b]"), fnmatch.filter(["a.c", "b.h"], "*.[ch]"))) == "(True, False, ['a.c', 'b.h'])"
? said(lambda: (calendar.month_name[2], calendar.day_abbr[0], calendar.monthrange(2024, 2)[1], calendar.isleap(1900))) == "('February', 'Mon', 29, False)"
? said(lambda: calendar.Calendar(6).monthdayscalendar(2024, 9)) == '[[1, 2, 3, 4, 5, 6, 7], [8, 9, 10, 11, 12, 13, 14], [15, 16, 17, 18, 19, 20, 21], [22, 23, 24, 25, 26, 27, 28], [29, 30, 0, 0, 0, 0, 0]]'
? said(lambda: calendar.TextCalendar().formatmonth(2025, 2)) == "'   February 2025\\nMo Tu We Th Fr Sa Su\\n                1  2\\n 3  4  5  6  7  8  9\\n10 11 12 13 14 15 16\\n17 18 19 20 21 22 23\\n24 25 26 27 28\\n'"
? said(lambda: (colorsys.rgb_to_hls(1.0, 0.5, 0.25), colorsys.hsv_to_rgb(0.5, 1, 1))) == '((0.05555555555555556, 0.625, 1.0), (0.0, 1.0, 1))'
? said(lambda: (urllib.parse.quote("a b/ü?"), urllib.parse.quote_plus("a b/ü?"), urllib.parse.unquote("a%20b%C3%BC%zz"))) == "('a%20b/%C3%BC%3F', 'a+b%2F%C3%BC%3F', 'a bü%zz')"
? said(lambda: (urllib.parse.urlencode({"q": "x y", "n": 3}), urllib.parse.urlencode({"q": [1, 2]}, doseq=True))) == "('q=x+y&n=3', 'q=1&q=2')"
? said(lambda: (urllib.parse.parse_qsl("a=1&b=&c=x+y", keep_blank_values=True), urllib.parse.parse_qs("a=1&a=2"))) == "([('a', '1'), ('b', ''), ('c', 'x y')], {'a': ['1', '2']})"
? said(lambda: urllib.parse.urlsplit("https://u:p@Ho.st:81/p/a;x?q=1#f")) == "SplitResult(scheme='https', netloc='u:p@Ho.st:81', path='/p/a;x', query='q=1', fragment='f')"
? said(lambda: (urllib.parse.urlparse("https://u:p@Ho.st:81/p/a;x?q=1#f").hostname, urllib.parse.urlparse("//h:81/p").port)) == "('ho.st', 81)"
? said(lambda: urllib.parse.urlsplit("http://h:x/").port) == "ValueError: Port could not be cast to integer value as 'x'"
? said(lambda: urllib.parse.urlsplit("http://[::1").netloc) == 'ValueError: Invalid IPv6 URL'
? said(lambda: (urllib.parse.urljoin("http://a/b/c/d;p?q", "../../g?y#s"), urllib.parse.urljoin("http://a/b", "//c/d"))) == "('http://a/g?y#s', 'http://c/d')"
? said(lambda: (urllib.parse.urlunsplit(("ftp", "", "/a", "", "")), urllib.parse.urlsplit("HTTP://a/b?#").geturl())) == "('ftp:///a', 'http://a/b')"
? said(lambda: urllib.parse.urldefrag("http://a/b#c")) == "DefragResult(url='http://a/b', fragment='c')"
