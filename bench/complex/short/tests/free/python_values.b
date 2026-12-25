import math, re, string, colorsys, urllib.parse, collections, os.path
from fractions import Fraction
from decimal import Decimal
from collections import OrderedDict, defaultdict, Counter
from string import digits, ascii_uppercase, punctuation
from urllib.parse import quote, unquote, urlencode, parse_qs, urlsplit, urljoin
class V:
    def __init__(self, x): self.x = x
    def __eq__(self, o):
        if not isinstance(o, V): return NotImplemented
        return self.x == o.x
    def __hash__(self): return hash(self.x)
    def __lt__(self, o):
        if not isinstance(o, V): return NotImplemented
        return self.x < o.x
    def __le__(self, o):
        if not isinstance(o, V): return NotImplemented
        return self.x <= o.x
    def __add__(self, o):
        if isinstance(o, V): return V(self.x + o.x)
        if isinstance(o, int): return V(self.x + o)
        return NotImplemented
    def __mul__(self, o): return NotImplemented
    def __repr__(self): return f"V({self.x})"
class W2:
    def __radd__(self, o): return "radd"
    def __rmul__(self, o): return "rmul"
    def __gt__(self, o): return "gt"
    def __repr__(self): return "W2"
m = re.match(r"(\w+) (?P<b>\d+)(x)?", "abc 123")
ms = list(re.finditer(r"(a)(b)?(?P<n>\d*)", "a1 ab22 ab a"))
fm = re.compile(r"(\w)(\w*)").search("  héllo wörld", 8)
def said(f):
    try:
        return repr(f())
    except Exception as x:
        return type(x).__name__ + ": " + str(x)
? said(lambda: V(1) + 2) == 'V(3)'
? said(lambda: V(1) + V(2)) == 'V(3)'
? said(lambda: V(1) + "a") == "TypeError: unsupported operand type(s) for +: 'V' and 'str'"
? said(lambda: 2 + V(1)) == "TypeError: unsupported operand type(s) for +: 'int' and 'V'"
? said(lambda: V(1) + W2()) == "'radd'"
? said(lambda: V(1) * W2()) == "'rmul'"
? said(lambda: V(1) * 2) == "TypeError: unsupported operand type(s) for *: 'V' and 'int'"
? said(lambda: V(1) == V(1)) == 'True'
? said(lambda: V(1) == 1) == 'False'
? said(lambda: V(1) != 1) == 'True'
? said(lambda: V(1) == None) == 'False'
? said(lambda: V(1) < V(2)) == 'True'
? said(lambda: V(1) > V(2)) == 'False'
? said(lambda: V(1) < 2) == "TypeError: '<' not supported between instances of 'V' and 'int'"
? said(lambda: V(1) > 2) == "TypeError: '>' not supported between instances of 'V' and 'int'"
? said(lambda: V(1) <= 2) == "TypeError: '<=' not supported between instances of 'V' and 'int'"
? said(lambda: V(1) <= V(1)) == 'True'
? said(lambda: V(1) >= V(2)) == 'False'
? said(lambda: V(1) in [1, 2, V(1)]) == 'True'
? said(lambda: sorted([V(3), V(1)])) == '[V(1), V(3)]'
? said(lambda: NotImplemented) == 'NotImplemented'
? said(lambda: {V(1): 2}[V(1)]) == '2'
? said(lambda: 1 < "a") == "TypeError: '<' not supported between instances of 'int' and 'str'"
? said(lambda: 1 > "a") == "TypeError: '>' not supported between instances of 'int' and 'str'"
? said(lambda: 1 >= "a") == "TypeError: '>=' not supported between instances of 'int' and 'str'"
? said(lambda: "a" <= 1) == "TypeError: '<=' not supported between instances of 'str' and 'int'"
? said(lambda: [1] > [None]) == "TypeError: '>' not supported between instances of 'int' and 'NoneType'"
? said(lambda: None < 1) == "TypeError: '<' not supported between instances of 'NoneType' and 'int'"
? said(lambda: max([1, "a"])) == "TypeError: '>' not supported between instances of 'str' and 'int'"
? said(lambda: sorted([1, "a"])) == "TypeError: '<' not supported between instances of 'str' and 'int'"
? said(lambda: m.start(1)) == '0'
? said(lambda: m.end(1)) == '3'
? said(lambda: m.span(2)) == '(4, 7)'
? said(lambda: m.span("b")) == '(4, 7)'
? said(lambda: m.start("b")) == '4'
? said(lambda: m.span(3)) == '(-1, -1)'
? said(lambda: m.span()) == '(0, 7)'
? said(lambda: m.span(0)) == '(0, 7)'
? said(lambda: m.start(9)) == 'IndexError: no such group'
? said(lambda: m.end("zz")) == 'IndexError: no such group'
? said(lambda: [(x.span(1), x.span(2), x.span("n"), x.span()) for x in ms]) == '[((0, 1), (-1, -1), (1, 2), (0, 2)), ((3, 4), (4, 5), (5, 7), (3, 7)), ((8, 9), (9, 10), (10, 10), (8, 10)), ((11, 12), (-1, -1), (12, 12), (11, 12))]'
? said(lambda: fm.span(1)) == '(8, 9)'
? said(lambda: fm.span(2)) == '(9, 13)'
? said(lambda: fm.span()) == '(8, 13)'
? said(lambda: f"{'a'!r:>8}|") == '"     \'a\'|"'
? said(lambda: f"{'a'!r}|") == '"\'a\'|"'
? said(lambda: f"{'a'!s:>4}|") == "'   a|'"
? said(lambda: f"{V(1)!r:<8}|") == "'V(1)    |'"
? said(lambda: f"{1.5!r:>8}|") == "'     1.5|'"
? said(lambda: OrderedDict.fromkeys("abca")) == "OrderedDict({'a': None, 'b': None, 'c': None})"
? said(lambda: list(OrderedDict.fromkeys([3, 1, 3]))) == '[3, 1]'
? said(lambda: dict.fromkeys("ab", 0)) == "{'a': 0, 'b': 0}"
? said(lambda: {0: "z"}[Fraction(0)]) == "'z'"
? said(lambda: {Fraction(0): "z"}[0]) == "'z'"
? said(lambda: {(Fraction(2), 1): "z"}[(2, 1)]) == "'z'"
? said(lambda: {Fraction(1, 2): "z"}[0.5]) == "'z'"
? said(lambda: {Decimal("0.5"): "z"}[0.5]) == "'z'"
? said(lambda: {Decimal("2.00"): "z"}[2]) == "'z'"
? said(lambda: {Decimal("1.10"): "z"}[Decimal("1.1")]) == "'z'"
? said(lambda: {Fraction(1, 3): "z"}.get(Fraction(2, 6))) == "'z'"
? said(lambda: {Fraction(1, 3): "z"}.get(Decimal("0.3"))) == 'None'
? said(lambda: len({Fraction(2), 2, 2.0, Decimal(2)})) == '1'
? said(lambda: len({Fraction(1, 3), Fraction(2, 3), Fraction(1, 3)})) == '2'
? said(lambda: {Decimal("1E+3"): 1}[1000]) == '1'
? said(lambda: {Decimal("0.1"): 1}.get(0.1)) == 'None'
? said(lambda: Fraction(2) in {2}) == 'True'
? said(lambda: hash(Fraction(5)) == hash(5)) == 'True'
? said(lambda: math.isclose("ten", 10)) == 'TypeError: must be real number, not str'
? said(lambda: math.isclose(1, 1 + 1e-12)) == 'True'
? said(lambda: math.isclose(1, None)) == 'TypeError: must be real number, not NoneType'
? said(lambda: math.sqrt("a")) == 'TypeError: must be real number, not str'
? said(lambda: math.floor("a")) == 'TypeError: must be real number, not str'
? said(lambda: math.floor([1])) == 'TypeError: must be real number, not list'
? said(lambda: math.gcd(2.0, 4)) == "TypeError: 'float' object cannot be interpreted as an integer"
? said(lambda: math.gcd("a", 4)) == "TypeError: 'str' object cannot be interpreted as an integer"
? said(lambda: math.gcd()) == '0'
? said(lambda: math.lcm(4, 6)) == '12'
? said(lambda: math.factorial(2.5)) == "TypeError: 'float' object cannot be interpreted as an integer"
? said(lambda: math.factorial("a")) == "TypeError: 'str' object cannot be interpreted as an integer"
? said(lambda: math.comb(5, 2)) == '10'
? said(lambda: math.comb(5.0, 2)) == "TypeError: 'float' object cannot be interpreted as an integer"
? said(lambda: math.isnan("a")) == 'TypeError: must be real number, not str'
? said(lambda: math.isinf(None)) == 'TypeError: must be real number, not NoneType'
? said(lambda: math.fabs("1")) == 'TypeError: must be real number, not str'
? said(lambda: math.hypot(3, 4, 12)) == '13.0'
? said(lambda: math.hypot("a", 1)) == 'TypeError: must be real number, not str'
? said(lambda: math.sin("a")) == 'TypeError: must be real number, not str'
? said(lambda: math.exp(None)) == 'TypeError: must be real number, not NoneType'
? said(lambda: math.log("a")) == 'TypeError: must be real number, not str'
? said(lambda: math.pow("a", 1)) == 'TypeError: must be real number, not str'
? said(lambda: math.atan2("a", 1)) == 'TypeError: must be real number, not str'
? said(lambda: math.isqrt(2.0)) == "TypeError: 'float' object cannot be interpreted as an integer"
? said(lambda: math.degrees("a")) == 'TypeError: must be real number, not str'
? said(lambda: abs("a")) == "TypeError: bad operand type for abs(): 'str'"
? said(lambda: round("a")) == "TypeError: type str doesn't define __round__ method"
? said(lambda: sum(["a"])) == "TypeError: unsupported operand type(s) for +: 'int' and 'str'"
? said(lambda: int([1])) == "TypeError: int() argument must be a string, a bytes-like object or a real number, not 'list'"
? said(lambda: float([1])) == "TypeError: float() argument must be a string or a real number, not 'list'"
? said(lambda: digits) == "'0123456789'"
? said(lambda: ascii_uppercase) == "'ABCDEFGHIJKLMNOPQRSTUVWXYZ'"
? said(lambda: punctuation) == '\'!"#$%&\\\'()*+,-./:;<=>?@[\\\\]^_`{|}~\''
? said(lambda: digits + "x") == "'0123456789x'"
? said(lambda: "5" in digits) == 'True'
? said(lambda: isinstance(Fraction(1), (int, Fraction))) == 'True'
? said(lambda: isinstance(3, (Fraction, Decimal))) == 'False'
? said(lambda: colorsys.rgb_to_hsv(0.2, 0.4, 0.6)) == '(0.5833333333333334, 0.6666666666666666, 0.6)'
? said(lambda: quote("a b/c?d=é&")) == "'a%20b/c%3Fd%3D%C3%A9%26'"
? said(lambda: quote("a/b", safe="")) == "'a%2Fb'"
? said(lambda: unquote("a%20b%C3%A9%zz%e2%82")) == "'a bé%zz�'"
? said(lambda: urlencode({"a": 1, "b": "x y", "c": [1, 2]})) == "'a=1&b=x+y&c=%5B1%2C+2%5D'"
? said(lambda: urlencode({"c": [1, 2]}, doseq=True)) == "'c=1&c=2'"
? said(lambda: parse_qs("a=1&a=2&b=&c=%20x+y")) == "{'a': ['1', '2'], 'c': [' x y']}"
? said(lambda: urlsplit("https://u:p@Host.com:81/p/a?q=1#f")) == "SplitResult(scheme='https', netloc='u:p@Host.com:81', path='/p/a', query='q=1', fragment='f')"
? said(lambda: urlsplit("https://u:p@Host.com:81/p/a?q=1#f").hostname) == "'host.com'"
? said(lambda: urlsplit("https://u:p@Host.com:81/p/a?q=1#f").port) == '81'
? said(lambda: urljoin("http://a/b/c/d;p?q", "../g")) == "'http://a/b/g'"
? said(lambda: urllib.parse.quote_plus("a b+c")) == "'a+b%2Bc'"
? said(lambda: urllib.parse.urlparse("http://a/b;c?d#e").params) == "'c'"
? said(lambda: os.path.join("a", "b")) == "'a/b'"
