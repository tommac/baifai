import json
from enum import Enum, IntEnum, IntFlag, Flag, StrEnum, auto
class S(IntEnum):
    LOW = 1
    MID = 2
    HIGH = 3
class C(str, Enum):
    RED = "red"
    BLUE = "blue"
class T(StrEnum):
    A = auto()
    B = "bee"
class F(Flag):
    X = auto()
    Y = auto()
    Z = auto()
class G(IntFlag):
    R = 4
    W = 2
    E = 1
class P(Enum):
    ONE = (1, "a")
    TWO = (2, "b")
    def __init__(self, n, s):
        self.n = n
        self.s = s
    @property
    def both(self): return f"{self.n}{self.s}"
    @classmethod
    def first(cls): return cls.ONE
class Q(Enum):
    M = 1
    N = 1
    O = 2
class R(Flag):
    NONE = 0
    R = auto()
    W = auto()
    X = auto()
    RW = R | W
    ALL = R | W | X
class U(Enum):
    A = 5
    B = auto()
    C = auto()
class W(Enum):
    EARTH = (3, 4)
    MARS = (1, 2)
    def __init__(self, mass, radius):
        self.mass = mass
        self.radius = radius
    def g(self): return self.mass / self.radius
class Base(Enum):
    @property
    def label(self): return self.name.title()
    def __lt__(self, o): return self.value < o.value
    def __gt__(self, o): return self.value > o.value
class Lv(Base):
    LO = 1
    HI = 2
class Color(Enum):
    RED = "r"
    BLUE = "b"
    DEFAULT = "r"
    @classmethod
    def parse(cls, s):
        for c in cls:
            if c.name.lower() == s: return c
        raise ValueError(s)
    def describe(self): return self.name, self.value
    def __str__(self): return "the " + self.name.lower()
    def __repr__(self): return "Color." + self.name
class Hidden(Enum):
    _secret = 1
    OPEN = 2
def pick(x):
    match x:
        case S.LOW: return "low"
        case C.RED: return "red"
        case Q.M: return "m"
        case _: return "other"
def said(f):
    try:
        return repr(f())
    except Exception as x:
        return type(x).__name__ + ": " + str(x)
? said(lambda: -S.LOW) == '-1'
? said(lambda: S.LOW + 1) == '2'
? said(lambda: S.HIGH > S.LOW) == 'True'
? said(lambda: S.LOW == 1) == 'True'
? said(lambda: 1 == S.LOW) == 'True'
? said(lambda: S.LOW < 2) == 'True'
? said(lambda: sorted([S.HIGH, S.LOW])) == '[<S.LOW: 1>, <S.HIGH: 3>]'
? said(lambda: max(S)) == '<S.HIGH: 3>'
? said(lambda: str(S.MID)) == "'2'"
? said(lambda: f"{S.MID}") == "'2'"
? said(lambda: f"{S.MID:>4}") == "'   2'"
? said(lambda: repr(S.MID)) == "'<S.MID: 2>'"
? said(lambda: {S.LOW: "a"}[1]) == "'a'"
? said(lambda: {1: "a"}[S.LOW]) == "'a'"
? said(lambda: [10, 20, 30][S.LOW]) == '20'
? said(lambda: S(2)) == '<S.MID: 2>'
? said(lambda: S["HIGH"]) == '<S.HIGH: 3>'
? said(lambda: S(2).name) == "'MID'"
? said(lambda: int(S.HIGH)) == '3'
? said(lambda: sum(S)) == '6'
? said(lambda: bool(S.LOW)) == 'True'
? said(lambda: isinstance(S.LOW, int)) == 'True'
? said(lambda: S.LOW in (1, 2)) == 'True'
? said(lambda: S.HIGH - S.LOW) == '2'
? said(lambda: S.HIGH * 2) == '6'
? said(lambda: list(range(S.HIGH))) == '[0, 1, 2]'
? said(lambda: abs(-S.HIGH)) == '3'
? said(lambda: S.LOW is S(1)) == 'True'
? said(lambda: [s.value for s in S]) == '[1, 2, 3]'
? said(lambda: len(S)) == '3'
? said(lambda: C.RED == "red") == 'True'
? said(lambda: "red" == C.RED) == 'True'
? said(lambda: C.RED.upper()) == "'RED'"
? said(lambda: C("blue")) == "<C.BLUE: 'blue'>"
? said(lambda: C.RED + "x") == "'redx'"
? said(lambda: {C.RED: 1}["red"]) == '1'
? said(lambda: C.RED in ("red", "blue")) == 'True'
? said(lambda: f"{C.RED.value}") == "'red'"
? said(lambda: repr(C.RED)) == '"<C.RED: \'red\'>"'
? said(lambda: isinstance(C.RED, str)) == 'True'
? said(lambda: "-".join([C.RED, C.BLUE])) == "'red-blue'"
? said(lambda: sorted([C.RED, C.BLUE])) == "[<C.BLUE: 'blue'>, <C.RED: 'red'>]"
? said(lambda: T.A) == "<T.A: 'a'>"
? said(lambda: str(T.A)) == "'a'"
? said(lambda: f"{T.B}!") == "'bee!'"
? said(lambda: T.B == "bee") == 'True'
? said(lambda: T.A.value) == "'a'"
? said(lambda: F.X | F.Y) == '<F.X|Y: 3>'
? said(lambda: (F.X | F.Y) & F.Y) == '<F.Y: 2>'
? said(lambda: F.X in (F.X | F.Y)) == 'True'
? said(lambda: F.Z in (F.X | F.Y)) == 'False'
? said(lambda: bool(F.X & F.Y)) == 'False'
? said(lambda: (F.X | F.Z).value) == '5'
? said(lambda: F.X.value + F.Z.value) == '5'
? said(lambda: F(0)) == '<F: 0>'
? said(lambda: F(3) == F.X | F.Y) == 'True'
? said(lambda: G.R | G.W) == '<G.R|W: 6>'
? said(lambda: (G.R | G.W) == 6) == 'True'
? said(lambda: int(G.R | G.E)) == '5'
? said(lambda: bool((G.R | G.W) & G.E)) == 'False'
? said(lambda: G.R & 4) == '<G.R: 4>'
? said(lambda: P.ONE.both) == "'1a'"
? said(lambda: P.first().s) == "'a'"
? said(lambda: P((2, "b")).n) == '2'
? said(lambda: P.TWO.value) == "(2, 'b')"
? said(lambda: Q.N is Q.M) == 'True'
? said(lambda: [x.name for x in Q]) == "['M', 'O']"
? said(lambda: Q.N.name) == "'M'"
? said(lambda: Q(3)) == 'ValueError: 3 is not a valid Q'
? said(lambda: Q["Z"]) == "KeyError: 'Z'"
? said(lambda: S.LOW.value.bit_length()) == '1'
? said(lambda: list(S.__members__)) == "['LOW', 'MID', 'HIGH']"
? said(lambda: S.HIGH ** 2) == '9'
? said(lambda: S.HIGH / 2) == '1.5'
? said(lambda: S.HIGH // 2) == '1'
? said(lambda: S.HIGH % 2) == '1'
? said(lambda: ~S.LOW) == '-2'
? said(lambda: hash(S.LOW) == hash(1)) == 'True'
? said(lambda: "%d" % S.HIGH) == "'3'"
? said(lambda: "%s" % S.HIGH) == "'3'"
? said(lambda: round(S.HIGH)) == '3'
? said(lambda: divmod(S.HIGH, 2)) == '(1, 1)'
? said(lambda: min(S.LOW, 0)) == '0'
? said(lambda: [S.LOW, S.HIGH].index(3)) == '1'
? said(lambda: S.LOW <= S.MID < 3) == 'True'
? said(lambda: Q.M < Q.O) == "TypeError: '<' not supported between instances of 'Q' and 'Q'"
? said(lambda: Q.M == 1) == 'False'
? said(lambda: R.RW) == '<R.RW: 3>'
? said(lambda: R.R | R.W) == '<R.RW: 3>'
? said(lambda: list(R)) == '[<R.R: 1>, <R.W: 2>, <R.X: 4>]'
? said(lambda: R.ALL) == '<R.ALL: 7>'
? said(lambda: R.ALL & ~R.R) == '<R.W|X: 6>'
? said(lambda: ~R.R) == '<R.W|X: 6>'
? said(lambda: R.NONE) == '<R.NONE: 0>'
? said(lambda: bool(R.NONE)) == 'False'
? said(lambda: R.R in R.ALL) == 'True'
? said(lambda: list(R.RW)) == '[<R.R: 1>, <R.W: 2>]'
? said(lambda: len(R.ALL)) == '3'
? said(lambda: str(R.R | R.X)) == "'R.R|X'"
? said(lambda: R.X.value) == '4'
? said(lambda: R(5)) == '<R.R|X: 5>'
? said(lambda: R.R ^ R.RW) == '<R.W: 2>'
? said(lambda: isinstance(R.R, R)) == 'True'
? said(lambda: (R.R | R.X).name) == "'R|X'"
? said(lambda: U.B.value) == '6'
? said(lambda: U.C.value) == '7'
? said(lambda: U.A < U.B) == "TypeError: '<' not supported between instances of 'U' and 'U'"
? said(lambda: U("x")) == "ValueError: 'x' is not a valid U"
? said(lambda: U(5)) == '<U.A: 5>'
? said(lambda: W.EARTH.g()) == '0.75'
? said(lambda: W.MARS.mass) == '1'
? said(lambda: [w.name for w in W]) == "['EARTH', 'MARS']"
? said(lambda: W((1, 2))) == '<W.MARS: (1, 2)>'
? said(lambda: Lv.HI.label) == "'Hi'"
? said(lambda: Lv.HI > Lv.LO) == 'True'
? said(lambda: max(Lv, key=lambda l: l.value)) == '<Lv.HI: 2>'
? said(lambda: sorted(Lv, key=lambda l: -l.value)) == '[<Lv.HI: 2>, <Lv.LO: 1>]'
? said(lambda: list(S.__members__.items())) == "[('LOW', <S.LOW: 1>), ('MID', <S.MID: 2>), ('HIGH', <S.HIGH: 3>)]"
? said(lambda: S.LOW in S) == 'True'
? said(lambda: 2 in S) == 'True'
? said(lambda: {s: s.name.lower() for s in S}) == "{<S.LOW: 1>: 'low', <S.MID: 2>: 'mid', <S.HIGH: 3>: 'high'}"
? said(lambda: {s.value: s for s in S}[3]) == '<S.HIGH: 3>'
? said(lambda: S["NO"]) == "KeyError: 'NO'"
? said(lambda: S(9)) == 'ValueError: 9 is not a valid S'
? said(lambda: Q.M.name + Q.O.name) == "'MO'"
? said(lambda: type(S.LOW)) == "<enum 'S'>"
? said(lambda: type(S.LOW).__name__) == "'S'"
? said(lambda: S.LOW.__class__ is S) == 'True'
? said(lambda: Color.parse("red")) == 'Color.RED'
? said(lambda: Color.RED.describe()) == "('RED', 'r')"
? said(lambda: str(Color.RED)) == "'the red'"
? said(lambda: f"{Color.RED}") == "'the red'"
? said(lambda: repr(Color.RED)) == "'Color.RED'"
? said(lambda: f"{Color.RED!r:>20}") == "'           Color.RED'"
? said(lambda: f"{Color.RED.name:>6}|") == "'   RED|'"
? said(lambda: json.dumps({"a": S.LOW, "b": C.RED, "c": T.A})) == '\'{"a": 1, "b": "red", "c": "a"}\''
? said(lambda: C.RED.name) == "'RED'"
? said(lambda: C.RED.startswith("r")) == 'True'
? said(lambda: "red".startswith(C.RED)) == 'True'
? said(lambda: "xredx".replace(C.RED, "-")) == "'x-x'"
? said(lambda: C.RED == C.BLUE) == 'False'
? said(lambda: C.RED < C.BLUE) == 'False'
? said(lambda: len(C.RED)) == '3'
? said(lambda: C.RED[0]) == "'r'"
? said(lambda: f"{C.RED}") == "'C.RED'"
? said(lambda: f"{C.RED:>8}|") == "'   C.RED|'"
? said(lambda: f"{S.LOW:03d}|{S.LOW:>3}") == "'001|  1'"
? said(lambda: f"{Q.M}|{Q.M:>5}") == "'Q.M|  Q.M'"
? said(lambda: f"{T.A:>4}|") == "'   a|'"
? said(lambda: "{}".format(S.HIGH)) == "'3'"
? said(lambda: "{:5}|".format(S.HIGH)) == "'    3|'"
? said(lambda: S.LOW + S.HIGH) == '4'
? said(lambda: S.LOW and 5) == '5'
? said(lambda: not S.LOW) == 'False'
? said(lambda: S.LOW == Q.M) == 'False'
? said(lambda: hash(Q.M) == hash(Q.N)) == 'True'
? said(lambda: {Q.M: 1}[Q.N]) == '1'
? said(lambda: Q.M in {Q.M}) == 'True'
? said(lambda: Q.M in [Q.O]) == 'False'
? said(lambda: [1, 2, 3][S.LOW:S.HIGH]) == '[2, 3]'
? said(lambda: "a" * S.HIGH) == "'aaa'"
? said(lambda: range(S.LOW, S.HIGH)) == 'range(1, 3)'
? said(lambda: S.HIGH == 3.0) == 'True'
? said(lambda: min(S)) == '<S.LOW: 1>'
? said(lambda: sum(s for s in S)) == '6'
? said(lambda: sum(s.value for s in S)) == '6'
? said(lambda: S.MID.value == 2 and S.MID == 2) == 'True'
? said(lambda: pick(S.LOW)) == "'low'"
? said(lambda: pick(C.RED)) == "'red'"
? said(lambda: pick(Q.O)) == "'other'"
? said(lambda: G.R | 1) == '<G.R|E: 5>'
? said(lambda: G.R & 3) == '<G: 0>'
? said(lambda: ~G.R) == '<G.W|E: 3>'
? said(lambda: G(7)) == '<G.R|W|E: 7>'
? said(lambda: G(0)) == '<G: 0>'
? said(lambda: F.X & F.Y) == '<F: 0>'
? said(lambda: str(F(0))) == "'F(0)'"
? said(lambda: str(F.X | F.Y)) == "'F.X|Y'"
? said(lambda: next(iter(S))) == '<S.LOW: 1>'
? said(lambda: list(enumerate(Q))) == '[(0, <Q.M: 1>), (1, <Q.O: 2>)]'
? said(lambda: list(zip(Q, "ab"))) == "[(<Q.M: 1>, 'a'), (<Q.O: 2>, 'b')]"
? said(lambda: dict.fromkeys(Q, 0)) == '{<Q.M: 1>: 0, <Q.O: 2>: 0}'
? said(lambda: S.LOW is S.LOW) == 'True'
? said(lambda: S.LOW is not S.HIGH) == 'True'
? said(lambda: issubclass(S, int)) == 'True'
? said(lambda: issubclass(S, Enum)) == 'True'
? said(lambda: isinstance(Q.M, Enum)) == 'True'
? said(lambda: Hidden._secret.value) == '1'
