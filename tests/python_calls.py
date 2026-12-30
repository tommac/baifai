#!/usr/bin/env python3
"""tests/python_calls.py [values|names|small|blanks|patterns|fractions|sums|letters ...] [-n PROGRAMS] [-s SEED] [--jobs N] [--show N] [-m TEXT]: single calls in the short form, whose answers Python itself gives. A test harness.

tests/pythons.py writes whole programs. Here is what those meet too seldom:
  values     every built-in function, method and operator with values of every kind, fitting ones and others, without types
  names      every built-in function and method with each value given by its name, and with a name that it doesn't have
  small      the small functions of tests/python_calls.txt with random values: without types and with them, in Python's spelling and in the short one. Each that has had types has to get them still
  blanks     the same small functions in Python's spelling with other blanks and line ends between their parts, wherever Python allows them
  patterns   random patterns with groups, classes, flags and what stands ahead or behind, over random texts
  fractions  every operator and function of numbers with each pair of special ones, such as nan, inf and -0.0
  sums       sums and means of random lists with whole numbers of any size, floats and a start, to the last digit
  letters    every character there is, with each method that asks for its kind or gives its other case, and with classes in patterns
An answer has to be Python's, and a failure has to be of Python's kind. A call may be refused, or fail where Python goes on, only for a reason that stands in KNOWN."""
import argparse, ast, collections, concurrent.futures as cf, functools, inspect, io, os, random, re, signal, subprocess, sys, symtable, tempfile, textwrap, tokenize, unicodedata, warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.dont_write_bytecode = True
import pythons as p

warnings.simplefilter("ignore")
IMPORTS = "import math, itertools, collections, functools, json, statistics, re, copy, string, textwrap, operator, heapq, bisect\n"
# what the short form refuses or says otherwise on purpose: (what it says, what the call holds, why). None of them is an answer.
KNOWN = [(re.compile(a), re.compile(b), c) for a, b, c in (
    *([(r"", r"\\B", "\\B is in an empty text since Python 3.14")] if sys.version_info < (3, 14) else []),
    (r"sets are in order only in part", r"", "a list of sets isn't sorted: they are in order only in part"),
    (r"names with a colon stand only in a list function", r"key ?= ?str", "with types, a method of a type as the key where the program changes a parameter: it runs again without them"),
    (r"expected str object, not 'type'", r"textwrap\.dedent\(str\)", "Python 3.14 answers when the type itself is given, by the way it is made"),
    (r"unexpected keyword argument 'older'", r"\bsum\(", "a parameter of this check's own `sum`"),
    (r"^true$", r"^float\('nan'\) in \{float\('nan'\)\}$", "nan is found in a set of nan, as if both were the same one"),
    (r'^"-?0x[0-9a-f]+"$', r"^\(+(-?\d+|True|False)\)+\.hex\(\)$", "hex of a float that is a whole number and is written so"),
    (r"there is no function '", r"", "a function that isn't there yet"),
    (r"patterns work on text here, not on bytes", r"", "patterns over bytes"),
    (r"more than 62 bits|the recursion is too deep|a negative power is no whole number|no whole number comes of inf|: with types ", r"", "with types: the program runs again without them"),
    (r"has no attribute 'replace'", r"copy\.replace", "copy.replace of what can't be replaced"),
    (r"can't multiply sequence", r"json\.dumps", "an odd indent is noticed also where nothing gets indented"),
    (r"object is not callable", r"\b(map|filter|filterfalse|takewhile|dropwhile|starmap|accumulate|reduce)\(|(sorted|min|max)\(.*key=", "what isn't a function is noticed before there is anything to call it with"),
    (r"'dict' object is not subscriptable|unhashable type: 'slice'", r"\)\[.*:|(del|set)(slice|item)|slice\(", "a map asked for a part"),
    (r"object cannot be interpreted as an integer", r"heapq\.n(small|larg)est\((1\.0|True)", "nsmallest and nlargest ask for a whole number always"),
    (r"slice indices must be", r"textwrap\.\w+\(.*\.\d", "a width with a fraction"),
    (r"no key|a key is missing", r"defaultdict|Counter", "with types, a map with values of its own for missing keys: the program runs again without them"),
    (r"E_HEAP_LIMIT|too large to work with", r"", "one text of more than 256 MiB"))]


class Late(BaseException): pass


def plain(v):
    """Is it made of what has the same writing in both?"""
    if v is None or isinstance(v, (int, float, str, bytes)): return type(v) in (int, float, str, bytes, bool, type(None))
    if type(v) in (list, tuple, set, frozenset): return all(map(plain, v))
    return type(v) is dict and all(plain(k) and plain(x) for k, x in v.items())


def answer(call, world, seconds=0.3):
    """What Python says to a call, or None where it takes too long, gives something without a writing of its own, or says something else each time."""
    def late(*_): raise Late()
    old = signal.signal(signal.SIGALRM, late); signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        v = eval(call, world)
        if type(v) in (collections.deque, range): v = list(v)
        s = None
    except (Late, MemoryError, RecursionError): return None
    except Exception as e: s = f"fails: {type(e).__name__}: {e}"
    finally: signal.setitimer(signal.ITIMER_REAL, 0); signal.signal(signal.SIGALRM, old)
    if s is None:
        try: s = p.shown(v) if plain(v) else None
        except (TypeError, ValueError): return None   # a set whose elements have no order, a number with more than 4,300 digits
        if s is None: return None
    return None if len(s) > 4000 or re.search(r"\bat 0x[0-9a-f]+", s) else s


CURES = ("[3, 1, 2]", "2", "0", "1", "'ab'", "{'a': 1}", "{1, 2}", "len", "None", "b'ab'", "[[3, 1], [2, 0]]", "['a', 'b']")


def cured(call, world, got):
    """Python fails with a call and the short form fails otherwise: is that what Python says too as soon as one of the values is a better one? Then there are two wrong values, and here the other one is noticed first."""
    g = p.FAILS.fullmatch(got); tree = ast.parse(call, mode="eval"); same = lambda s: re.sub(r"\d+|'[^']*'", "_", s)
    inner = [(n, f, i) for n in ast.walk(tree) for f, v in ast.iter_fields(n) if f != "func" for i, x in enumerate(v if isinstance(v, list) else [v]) if isinstance(x, ast.expr)]
    for n, f, i in inner:
        for c in CURES:
            v = getattr(n, f); old = v[i] if isinstance(v, list) else v; new = ast.parse(c, mode="eval").body
            if isinstance(v, list): v[i] = new
            else: setattr(n, f, new)
            try: w = answer(ast.unparse(tree), world)
            except (ValueError, SyntaxError): w = None
            if isinstance(v, list): v[i] = old
            else: setattr(n, f, old)
            if w and (w := p.FAILS.fullmatch(w)) and w[2] == g[2] and same(w[3]) == same(g[3]): return True
    return False


# One function with its calls: what it is known by, its text, the calls, and what Python says to each
Item = collections.namedtuple("Item", "name text calls want")


def item(name, expression, world, **more):
    f = f"t_{name}"; text = f"def {f}():\n    return {expression}\n"
    try: compile(text, "p.b", "exec")
    except SyntaxError: return None
    w = answer(expression, world, **more); return None if w is None else Item(expression, text, [f"{f}()"], [w])


def judged(way, head, items, types=()):
    """Runs all functions in one program: [(function, call, what Python says, what the short form says)] for each call with another answer. One that is refused is taken out, and the rest runs without it."""
    bad = []; todo = list(items)
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        while todo:
            text = head + "".join(x.text for x in todo); calls = [c for x in todo for c in x.calls]
            if way == "typed": how, got = p.typed(d, text, calls)
            else: code, got = p.free(d, text, calls, 60 if way == "slow" else 8); how = "late" if code == 124 else "refused" if p.REFUSED.match(got) and p.MARK not in got else "ran"
            if how != "ran":
                m = re.search(r"\bline (\d+): (.*)", got) if how == "refused" else None; at = int(m[1]) - head.count("\n") if m else 0
                for i, x in enumerate(todo):
                    if 0 < at <= x.text.count("\n"): break
                    at -= x.text.count("\n")
                else: i = None
                if m and i is None and way == "typed":   # a line with a call: which function it asks for
                    n = int(m[1]) - head.count("\n") - sum(x.text.count("\n") for x in todo); n = (n - 1) // 2
                    for i, x in enumerate(todo):
                        if 0 <= n < len(x.calls): break
                        n -= len(x.calls)
                    else: i = None
                if m and i is not None or len(todo) == 1: x = todo.pop(i or 0); bad.append((x, x.calls[0], x.want[0], f"{how}: {m[2] if m else got[-300:]}")); continue
                h = len(todo) // 2; return bad + judged(way, head, todo[:h]) + judged(way, head, todo[h:])
            if p.MARK not in got and sum(len(x.calls) for x in todo) > 1:   # it stopped, and what it had printed is lost with it: which call was it?
                if len(todo) == 1: x = todo[0]; h = len(x.calls) // 2; halves = [x._replace(calls=x.calls[:h], want=x.want[:h])], [x._replace(calls=x.calls[h:], want=x.want[h:])]
                else: h = len(todo) // 2; halves = todo[:h], todo[h:]
                return bad + judged(way, head, halves[0]) + judged(way, head, halves[1])
            rest = []
            for n, (i, x, c, w) in enumerate((i, x, c, w) for i, x in enumerate(todo) for c, w in zip(x.calls, x.want)):
                g, there, got = got.partition(f'"{p.MARK}{n}"\n'); g = g.rstrip("\n")
                if not there:   # the program ended here: the calls behind it run in a new one
                    bad.append((x, c, w, f"stops: {g[-300:]}")); k = x.calls.index(c) + 1; rest = ([x._replace(calls=x.calls[k:], want=x.want[k:])] if x.calls[k:] else []) + todo[i + 1:]; break
                if not p.alike(w, g, "typed" if way == "typed" else "free", x.name): bad.append((x, c, w, g))
            todo = rest
    return bad


# ---------------------------------------------------------------- every function with values of every kind
VALUES = """0 | 1 | -1 | 2 | 3 | 7 | True | False | None | 10**30 | -10**30 | 2**63 | -2**63 | 2**63-1 | 2**64+5 | 1.5 | -0.5 | 2.0 | -0.0 | 1e300 | 1e22 | 0.1 | float('inf') | float('nan') | 'a' | '' | 'abc' | '12' | ' 7 ' | 'a,b,,c' | 'Ab cD' | 'é' | '-3.5' | '0x1f' |
b'ab' | b'' | [1, 2] | [] | [3, 1, 2] | ['a', 'b'] | ['b', 'a', 'c'] | [1.5, 2] | [None] | [[1, 2], [3]] | [('a', 1), ('b', 2)] | (1, 2) | () | ('a', 'b') | {'a': 1} | {} | {1: 2, 3: 4} | {1, 2} | set() | {'a'} | range(3) | range(5, 0, -2) | range(0) | len | str | int | list | (lambda x: x)"""
VALUES = [v.strip() for v in VALUES.replace("\n", " ").split(" | ")]; NUMBERS = [v for v in VALUES if re.match(r"[-\d]|True|False|float", v)]
ONE = """abs all any ascii bin bool callable chr dict float frozenset hex int len list max min next oct ord repr reversed round set sorted str sum tuple type_name enumerate zip iter bytes bytearray math.sqrt math.floor math.ceil math.trunc math.factorial math.gcd math.lcm math.isqrt math.log math.log2 math.log10 math.exp math.sin
math.isnan math.isinf math.isfinite math.fabs math.degrees math.modf math.prod math.fsum math.cbrt itertools.chain itertools.accumulate itertools.groupby itertools.pairwise itertools.permutations itertools.chain.from_iterable itertools.count itertools.cycle itertools.repeat collections.Counter collections.deque collections.OrderedDict json.dumps
json.loads statistics.mean statistics.median statistics.mode statistics.stdev statistics.variance statistics.pstdev re.escape re.compile copy.copy copy.deepcopy string.capwords textwrap.dedent operator.neg operator.not_ operator.truth heapq.heapify functools.partial functools.lru_cache""".split()
TWO = """round divmod pow max min int isinstance zip map filter enumerate sorted sum range getattr hasattr format math.gcd math.lcm math.log math.pow math.atan2 math.fmod math.copysign math.comb math.perm math.dist math.isclose math.hypot itertools.combinations itertools.permutations itertools.product itertools.repeat itertools.islice
itertools.zip_longest itertools.takewhile itertools.dropwhile itertools.filterfalse itertools.accumulate itertools.compress itertools.starmap itertools.combinations_with_replacement itertools.batched functools.reduce collections.deque collections.defaultdict bisect.bisect_left bisect.bisect_right heapq.nsmallest heapq.nlargest heapq.merge
operator.add operator.sub operator.mul operator.floordiv operator.mod operator.eq operator.lt operator.contains operator.getitem operator.concat operator.countOf operator.indexOf re.findall re.split re.match re.search textwrap.wrap textwrap.fill textwrap.shorten textwrap.indent str bytes dict issubclass""".split()
THREE = "pow max min range zip map functools.reduce itertools.islice itertools.zip_longest bisect.bisect_left bisect.bisect_right math.isclose math.hypot math.gcd heapq.merge getattr sorted".split()
SIGNS = "+ - * / // % & | ^ == != < <= > >= in is and or".split(); SMALL = "<< >> **".split()
METHODS = {   # the kinds with the values that are asked, and the methods
    "s": ("'a,b,,c' | 'Hello World' | '' | ' x  y ' | 'abcabc' | 'éA1' | '12' | 'a\\tb\\nc'", "upper lower strip lstrip rstrip split rsplit splitlines join find rfind index rindex count replace startswith endswith isdigit isdecimal isnumeric isalpha isalnum isspace isupper islower istitle isascii isidentifier isprintable title capitalize swapcase casefold center ljust rjust zfill partition rpartition removeprefix removesuffix format translate encode expandtabs format_map"),
    "l": ("[3,1,2] | [] | ['b','a'] | [1,1,2] | [None,1]", "append extend insert remove pop clear index count sort reverse copy"), "t": ("(3,1,2) | () | ('b','a')", "index count"),
    "d": ("{'a':1,'b':2} | {} | {1:'x'}", "get items keys values pop popitem setdefault update copy clear"),
    "e": ("{1,2,3} | set() | {'a'}", "add remove discard pop clear update union intersection difference symmetric_difference issubset issuperset isdisjoint copy difference_update intersection_update symmetric_difference_update"),
    "i": ("5 | 0 | -7 | 10**30 | True | -2**63", "bit_length bit_count conjugate is_integer as_integer_ratio to_bytes"), "f": ("1.5 | -0.0 | 2.0 | 1e300 | float('inf')", "is_integer conjugate hex as_integer_ratio"),
    "b": ("b'a,b' | b'' | b'Hello' | b'\\x00\\xff'", "decode hex upper lower strip split join find rfind index count replace startswith endswith isdigit isalpha isalnum isspace isupper islower title capitalize swapcase center ljust rjust zfill partition splitlines"),
    "q": ("collections.deque([3,1,2]) | collections.deque([1,2,3],maxlen=3) | collections.deque()", "append appendleft pop popleft extend extendleft rotate insert remove index count clear copy reverse"),
    "c": ("collections.Counter('abca') | collections.Counter()", "most_common elements total subtract update get pop items"), "g": ("collections.defaultdict(int,{'a':1}) | collections.defaultdict(list)", "get items setdefault pop update copy")}
# @ stands for a value
FORMS = """@[@] | @[@:@] | @[@:@:@] | @[::@] | @[@:] | @[:@] | format(@, '>5') | '%s' % @ | '%d' % @ | '%5.2f' % @ | '%s-%s' % (@, @) | '{}'.format(@) | sorted(@, reverse=@) | sorted(@, key=@) | max(@, default=@) | min(@, key=@) | int(@, base=@) | round(@, ndigits=@) | sum(@, start=@) | enumerate(@, start=@) | zip(@, @, strict=@) | dict(a=@) | dict(@, a=@) |
' '.join(@) | ','.join(map(str, @)) | json.dumps(@, indent=@) | json.dumps(@, sort_keys=@) | not @ | -@ | +@ | ~@ | @ if @ else @ | [*@, *@] | {**@} | (lambda *a: a)(*@) | (lambda **k: k)(**@) | [x for x in @] | {x for x in @} | {k: v for k, v in @} | len(@) + @ | str(@)[@] | @.real | isinstance(@, (int, str)) | @ == @ == @ | @ < @ < @ | list(@)[@:@] |
'{:{}}'.format(@, @) | bool(@) == bool(@) | @ is @ | @ not in @ | setitem(@, @, @) | delitem(@, @) | setslice(@, @, @, @) | delslice(@, @, @) | iadd(@, @) | imul(@, @) | unpack(@) | unpack2(@) | hash(@) == hash(@) | f'{@!r}' | f'{@}' | f'{@:>6}'"""
FORMS = [f.strip() for f in FORMS.replace("\n", " ").split(" | ")]
HELP = """def type_name(x): return type(x).__name__
def setitem(x, i, v):
    x = copy.copy(x); x[i] = v; return x
def delitem(x, i):
    x = copy.copy(x); del x[i]; return x
def setslice(x, i, j, v):
    x = copy.copy(x); x[i:j] = v; return x
def delslice(x, i, j):
    x = copy.copy(x); del x[i:j]; return x
def iadd(x, y):
    x = copy.copy(x); x += y; return x
def imul(x, y):
    x = copy.copy(x); x *= y; return x
def unpack(x):
    a, b = x; return [a, b]
def unpack2(x):
    a, *b = x; return [a, b]
""" + "".join(f"def {k}_{m}(x, *a):\n    x = copy.copy(x); v = x.{m}(*a); return [v, x]\n" for k, (_, ms) in METHODS.items() for m in ms.split())
LAZY = re.compile(r"(map|filter|enumerate|zip|reversed|iter|itertools\.[\w.]+|heapq\.merge)\(")
# what takes far too much memory or time, or what Python answers otherwise from run to run
NEVER = re.compile(r"(pow|\*\*|<<|perm|comb|factorial|repeat|range|zfill|just|center|expandtabs|lru_cache|partial).*(10\*\*30|2\*\*6|1e)|round\(-?10\*\*30|hash\(.*None|re\.compile|^\((.+)\) is \(\3\)")


def anumber(r):
    """A number of any size."""
    k = r.random(); s = r.choice(("", "", "-"))
    if k < 0.3: return s + str(r.getrandbits(r.randint(1, 200)))
    if k < 0.6: return s + repr(round(r.uniform(0, 10 ** r.randint(0, 5)), r.randint(0, 6)))
    return s + repr(r.uniform(1, 10) * 10.0 ** (r.randint(-306, 307) if r.random() < 0.5 else r.randint(-20, 40)))


def greedy(e):
    """Would Python take gigabytes for this call before it notices anything? `bytes(73332442936)` does, and the system then ends the process. Numbers past 2**63 fail at once."""
    if not re.search(r"(?<![\d.])\d{9,19}(?![\d.e])", e): return False
    return bool(re.search(r"\b(bytes|bytearray|imul|mul|repeat|format)\b|just|center|zfill|expandtabs|^f'", e) or "*" in e and re.search(r"['\[{]|\(\)", e))


def values(seed, n):
    p.WORDS = False   # what a failure says to odd values, Python words anew with every version: the kind of the failure counts
    r = random.Random(f"values/{seed}/{n}"); world = {}; exec(IMPORTS + HELP, world); v = lambda: r.choice(VALUES) if (k := r.random()) < 0.75 else r.choice(NUMBERS) if k < 0.9 else anumber(r); items = []
    while len(items) < 150:
        k = r.random()
        if k < 0.12: e = f"{r.choice(ONE)}({v()})"
        elif k < 0.32: e = f"{r.choice(TWO)}({v()}, {v()})"
        elif k < 0.38: e = f"{r.choice(THREE)}({v()}, {v()}, {v()})"
        elif k < 0.52: e = f"({v()}) {r.choice(SMALL)} {r.choice(('0', '1', '2', '5', '-1', 'True'))}" if r.random() < 0.15 else f"({v()}) {r.choice(SIGNS)} ({v()})"
        elif k < 0.72:
            f = r.choice(FORMS); inside = f.startswith("f'"); take = [x for x in VALUES if not set(x) & set("'{}:!")] if inside else None
            e = re.sub("@", lambda _: "(" + (r.choice(take) if inside else v()) + ")", f)
        else: q = r.choice("sssslltdeeifbqcg"); of, ms = METHODS[q]; e = f"{q}_{r.choice(ms.split())}({', '.join([r.choice(of.split(' | '))] + [v() for _ in range(r.choice((0, 1, 1, 1, 2, 3)))])})"
        if NEVER.search(e) or greedy(e): continue
        if LAZY.match(e): e = f"list(itertools.islice({e}, 9))"
        if x := item(len(items), e, world): items.append(x)
    return len(items), [b for b in judged("free", IMPORTS + HELP, items) if sort(*b[2:]) != "another failure" or not cured(b[0].name, world, b[3])]


# ---------------------------------------------------------------- values by their names
PLAIN = """abs all any ascii bin bool bytes bytearray callable chr dict divmod enumerate filter float format frozenset getattr hasattr hash hex int isinstance issubclass iter len list map max min next oct ord pow range repr reversed round set sorted str sum tuple zip
print input""".split("\n")[0].split()
OWN = {"'a,b'": "upper split rsplit join find replace startswith strip splitlines center ljust zfill count index encode format partition expandtabs", "[3, 1, 2]": "append sort pop index insert extend remove reverse copy count", "{'a': 1}": "get pop update setdefault items keys values popitem", "{1, 2}": "add union update intersection discard", "5": "bit_length to_bytes", "2.5": "is_integer hex", "b'a,b'": "split decode hex find", "(1, 2)": "index count"}
SOME = "start step stop object times repeat iterable iterables r n k func initial key data selectors x base ndigits number exp mod reverse default source encoding errors strict maxlen a b rel_tol abs_tol p q default_factory fillvalue obj sep".split()
UNLIKE = re.compile(r"(cycle|repeat|partial|lru_cache|cache|cmp_to_key|cached_property|reduce|wraps|update_wrapper|total_ordering|singledispatch|singledispatchmethod|namedtuple|tee|deepcopy|Error|RLock|GenericAlias|recursive_repr|get_cache_token|abc|CmpToKey)$")


@functools.lru_cache
def named():
    """All calls: those with a name that isn't there, those with the names that Python itself tells, and for functions that tell none every name that some function has."""
    world = {}; exec(IMPORTS, world); fs = list(PLAIN); out = []
    for m in "itertools math functools heapq bisect statistics json copy textwrap collections operator".split():
        of = world[m]; fs += [f"{m}.{x}" for x in dir(of) if x[0] != "_" and callable(getattr(of, x)) and not UNLIKE.search(x) and getattr(getattr(of, x), "__module__", m).lstrip("_") in (m, "builtins", "json", "collections", "itertools", "functools", "math", "operator", "heapq", "bisect")]
    fs = [f for f in fs if f not in ("statistics.count", "statistics.repeat", "statistics.groupby", "statistics.reduce", "statistics.namedtuple", "statistics.mul", "statistics.itemgetter", "statistics.Counter", "statistics.defaultdict", "statistics.bisect_left", "statistics.bisect_right", "statistics.sumprod", "json.load", "json.dump")]
    for f in fs: out += [f"{f}({a}{', ' if a else ''}zzz=1)" for a in ("[3, 1, 2]", "'ab'", "5", "2.5", "{'a': 1}", "len", "(1, 2)", "0", "[3, 1, 2], len", "len, [3, 1, 2]", "2, [3, 1, 2]", "[3, 1, 2], 2", "'ab', 2", "5, 2", "")]
    for r, ms in OWN.items(): out += [f"({r}).{m}({a}{', ' if a else ''}zzz=1)" for m in ms.split() for a in ("", "'a'", "1", "[1]", "len")]
    for f in fs:
        try: names = [q.name for q in inspect.signature(eval(f, world)).parameters.values() if q.kind not in (q.VAR_POSITIONAL, q.VAR_KEYWORD)]
        except (TypeError, ValueError): names = []
        out += [f"{f}({a}{', ' if a else ''}{k}={v})" for k in names for a in ("", "[3, 1, 2]", "5, 2", "'ab'", "len, [3, 1, 2]", "2, [3, 1, 2]") for v in ("2", "[3, 1, 2]", "None", "True", "'a'", "len")]
    for f in "itertools.count itertools.islice itertools.repeat itertools.product itertools.permutations itertools.zip_longest itertools.accumulate itertools.groupby itertools.compress enumerate int str sum round pow sorted min max bytes dict zip range collections.deque collections.Counter collections.defaultdict collections.OrderedDict math.isclose math.log math.comb math.perm math.prod math.dist".split():
        out += [f"{f}({a}{', ' if a else ''}{k}={v})" for a in ("", "[3, 1, 2]", "5", "5, 2", "'ab'", "'12'") for k in SOME for v in ("2", "[1, 0]", "None")]
    return list(dict.fromkeys(e for e in out if not re.search(r"repeat\((?!.*times=\d)|str\(object|hash\(", e)))


def names(seed, n, of):
    p.WORDS = False; world = {}; exec(IMPORTS, world); items = []
    for i, e in enumerate(named()[n::of]):
        if LAZY.match(e): e = f"list(itertools.islice({e}, 9))"
        if x := item(i, e, world): items.append(x)
    return len(items), [b for i in range(0, len(items), 150) for b in judged("free", IMPORTS, items[i:i + 150])]


# ---------------------------------------------------------------- small functions, with and without types
TEXTS = ["", "a", "abc", "a,b,,c", " x  y ", "12", "-5", "é", "Hello World", "a\nb", "0x1f", "ab12cd", "aaa", "b", ",", " ", "l", "0", "1e5", "ÉÀ", "x=1", "aXbX", "\t", "z", "ab"]
WIDE = [0, 1, -1, 2, 3, -3, 5, 7, -7, 10, 16, 63, 64, 100, 255, 1000, -1000, 10**9, 2**31, 2**40, 2**60, -2**60, 2**61 - 1, -2**61]; NEAR = [0, 1, -1, 2, -2, 3, -3, 4, 5, 6, 10]
near = lambda r: r.choice(NEAR); number = lambda r: r.choice(NEAR if r.random() < 0.6 else WIDE); text = lambda r: r.choice(TEXTS); several = lambda r: range(r.choice((0, 1, 2, 3, 4)))
KINDS = {**dict.fromkeys("stu", text), **dict.fromkeys("ijk", number), "n": lambda r: r.choice((0, 1, 2, 3, 4, 7, 12, 20)), **dict.fromkeys("bc", lambda r: r.random() < 0.5), "xs": lambda r: [r.choice(NEAR if r.random() < 0.8 else WIDE) for _ in range(r.choice((0, 1, 2, 3, 4, 6)))], "ys": lambda r: [near(r) for _ in several(r)],
         "ws": lambda r: [text(r) for _ in several(r)], "d": lambda r: {text(r): near(r) for _ in several(r)}, "m": lambda r: {near(r): near(r) for _ in several(r)}, **dict.fromkeys("eg", lambda r: {near(r) for _ in several(r)}), "h": lambda r: {text(r)}, "q": lambda r: (near(r), text(r)),
         "ps": lambda r: [(near(r), text(r)) for _ in several(r)], "xss": lambda r: [[near(r) for _ in range(r.choice((0, 1, 2, 3)))] for _ in range(r.choice((0, 1, 2, 3)))]}


def templates():
    """The functions of the file: (which spellings get types, is it an expression, its text, its parameters)."""
    out = []
    for block in re.split(r"\n(?=[-+ps][= ] )", re.sub(r"^;.*\n", "", (Path(__file__).parent / "python_calls.txt").read_text(encoding="utf-8"), flags=re.M).rstrip("\n")):
        code = "\n".join(l[3:] for l in block.split("\n")); out.append((block[0], block[1] == "=", code, parameters(code)))
    return out


def parameters(code):
    """The names of KINDS that a function reads before it gives them a value of its own."""
    text = "def f():\n" + textwrap.indent(code, "    "); own = next(c for c in symtable.symtable(text, "p", "exec").get_children() if c.get_name() == "f"); free = set()
    def look(t):
        for s in t.get_symbols():
            if s.is_global() and s.is_referenced(): free.add(s.get_name())
        for c in t.get_children(): look(c)
    look(own); first = {}
    tree = ast.parse(text); steps = {id(x.target) for x in ast.walk(tree) if isinstance(x, ast.AugAssign)}
    values = {id(n) for x in ast.walk(tree) if isinstance(x, (ast.Assign, ast.AnnAssign)) and x.value for n in ast.walk(x.value)}
    for n in sorted((n for n in ast.walk(tree) if isinstance(n, ast.Name)), key=lambda n: (n.lineno, 0 if id(n) in values else 1, n.col_offset)):
        first.setdefault(n.id, isinstance(n.ctx, ast.Load) or id(n) in steps)
    local = {s.get_name() for s in own.get_symbols() if s.is_local()}
    return [k for k in KINDS if k in free or k in local and first.get(k)]


def written(f, code, whole, names, short):
    """The function in one of the two spellings."""
    if short: return f"{f}({' '.join(names)})\n" + textwrap.indent(code, "    ") + "\n"
    return f"def {f}({', '.join(names)}):\n" + textwrap.indent(f"return {code}" if whole else code, "    ") + "\n"


def small(seed, n, of, short):
    """Every function that gets types is there once in each run, a third of those without any as well."""
    r = random.Random(f"small/{short}/{seed}"); all_ = [t for t in templates() if t[0] in ("+", "s" if short else "p")]; r.shuffle(all_); mine = all_[n::of]
    rest = [t for t in templates() if t[0] not in ("+", "s" if short else "p")]; r.shuffle(rest); rest = rest[n::of * 3]; r = random.Random(f"small/{short}/{seed}/{n}"); tried = 0; bad = []
    def made(ts):
        items = []
        for i, (_, whole, code, names) in enumerate(ts):
            f = f"t_{i}"; world = {}; exec(IMPORTS + written(f, code, whole, names, False), world); calls, want = [], []
            for _ in range(6 if names else 1):
                c = f"{f}({', '.join(repr(near(r) if x in 'ijkn' and 'range(' in code else KINDS[x](r)) for x in names)})"
                if c not in calls and (w := answer(c, world, 0.5)) is not None: calls.append(c); want.append(w)
            if calls: items.append(Item(code, written(f, code, whole, names, short), calls, want))
        return items
    items = made(mine); plain_ = made(rest)
    if short:   # here the run without types says what is right: the two spellings differ on purpose
        for part in (items, plain_):
            with tempfile.TemporaryDirectory() as d: _, got = p.free(Path(d), IMPORTS + "".join(x.text for x in part), [c for x in part for c in x.calls])
            for x in part:
                for i in range(len(x.calls)): g, there, got = got.partition(f'"{p.MARK}'); got = got.partition("\n")[2]; x.want[i] = re.sub(r"^fails: line \d+: ", "fails: ", g.rstrip("\n")) if there else "stops"
            if bad_ := [x for x in part if "stops" in x.want]: bad.append((bad_[0], bad_[0].calls[0], "", "the run without types ends before its time"))
    else: bad += judged("free", IMPORTS, items + [x._replace(text=x.text.replace("t_", "u_"), calls=[c.replace("t_", "u_", 1) for c in x.calls]) for x in plain_])
    bad += [(x, c, w, g.replace("refused: ", "gets no types any more: ", 1)) for x, c, w, g in judged("typed", IMPORTS, items)]
    return sum(len(x.calls) for x in items + plain_), bad


# ---------------------------------------------------------------- blanks
def spaced(r, code):
    """The same code to Python, as its tree shows, with other blanks between its parts."""
    tree = ast.dump(ast.parse(textwrap.dedent(code)))
    for _ in range(6):
        lines = code.split("\n"); cuts = []; last = None; depth = inside = 0
        for t in tokenize.generate_tokens(io.StringIO(code).readline):
            kind = tokenize.tok_name[t.type]
            if kind in ("NEWLINE", "NL", "INDENT", "DEDENT", "COMMENT", "ENDMARKER"): last = None; continue
            if kind.endswith("STRING_END"): inside -= 1
            if last and last.end[0] == t.start[0] and not inside and not kind.endswith("STRING_END"):
                a, b = last.end[1], t.start[1]; line = lines[t.start[0] - 1]; apart = all(c.isalnum() or c in "_\"'" for c in (line[a - 1], line[b])); k = r.random()
                new = line[a:b] if k < 0.5 else " " if k < 0.8 else "  " if k < 0.85 else " \\\n  " if k < 0.88 else "\n  " if k < 0.93 and depth else " " if apart else ""
                cuts.append((t.start[0] - 1, a, b, new))
            if kind.endswith("STRING_START"): inside += 1
            if kind == "OP": depth += (t.string in "([{") - (t.string in ")]}")
            last = t
        for row, a, b, new in reversed(cuts): lines[row] = lines[row][:a] + new + lines[row][b:]
        other = "\n".join(lines)
        try:
            if other != code and ast.dump(ast.parse(textwrap.dedent(other))) == tree: return other
        except SyntaxError: pass
    return code


def blanks(seed, n, of):
    r = random.Random(f"blanks/{seed}/{n}"); ts = templates(); random.Random(f"blanks/{seed}").shuffle(ts); items, typed = [], []
    for i, (mark, whole, code, names) in enumerate(t for t in ts[n::of] if t[0] != "s"):
        f = f"t_{i}"; world = {}; other = spaced(r, written(f, code, whole, names, False)); exec(IMPORTS + other, world); calls, want = [], []
        for _ in range(3 if names else 1):
            c = f"{f}({', '.join(repr(near(r) if x in 'ijkn' and 'range(' in code else KINDS[x](r)) for x in names)})"
            if c not in calls and (w := answer(c, world, 0.5)) is not None: calls.append(c); want.append(w)
        if calls: items.append(Item(f"{code}\n   as\n{other}".rstrip("\n"), other, calls, want)); typed += items[-1:] if mark in "+p" else []
    bad = judged("free", IMPORTS, items) + [(x, c, w, g.replace("refused: ", "gets no types any more: ", 1)) for x, c, w, g in judged("typed", IMPORTS, typed) if not g.startswith("refused")]   # which programs get types is for `small`
    return sum(len(x.calls) for x in items), bad


# ---------------------------------------------------------------- patterns
LETTERS = ("abc-", "aAbB1_ .-\n\tzZéÉßſK²٣ñǅΣσς中\u00a0\u0130\u0131µμ")
EDGES = ("^", "$", r"\b", r"\B", r"\A", r"\Z", "(?=", "(?!", "(?<")


def pattern(r, wide):
    def cls(): return "[" + r.choice(("", "^")) + "".join(r.choice((r"\w", r"\d", r"\s", r"\W", r"\D", r"\S", "a-c", "A-Z", "0-9", "x", ".", "é", "é-ñ", "-", r"\n", r"\]", "_", "^") if wide else ("a", "b", "a-c", "-", "^")) for _ in range(r.randint(1, 3))) + "]"
    def atom(d):
        k = r.randint(0, 13)
        if k < 5: return r.choice(("a", "b", "A", "é", "1", "_", " ", "ß", "z", "Σ", "ſ", "µ") if wide else ("a", "b", "c", "-"))
        if k == 5: return r.choice((r"\w", r"\d", r"\s", r"\W", r"\D", r"\S", "."))
        if k < 8: return cls()
        if k == 8: return r.choice((r"\b", "^", "$", r"\B", r"\A", r"\Z", "(?=a)", "(?!b)", "(?<=a)", "(?<!a)"))
        if k == 9: return r.choice((r"\.", r"\-", r"\n", r"\t", r"\\", r"\x41", r"\u00e9", r"\/"))
        return "a" if d <= 0 else ("(" if k < 12 else "(?:") + alt(d - 1) + ")"
    def piece(d): a = atom(d); return a if a.startswith(EDGES) else a + r.choice(("", "", "", "", "*", "+", "?", "*?", "+?", "??", "{2}", "{1,2}", "{,2}", "{0,1}", "{2,}"))
    def alt(d): return "|".join("".join(piece(d) for _ in range(r.randint(1, 3))) for _ in range(r.choice((1, 1, 2, 2, 3))))
    while True:
        q = (r.choice(("", "", "(?i)", "(?m)", "(?s)", "(?a)", "(?im)", "(?ia)", "(?is)")) if wide else "") + alt(r.choice((0, 1, 2, 2, 3)))
        try: re.compile(q); return q
        except re.error: pass


def patterns(seed, n):
    r = random.Random(f"patterns/{seed}/{n}"); world = {}; exec(IMPORTS, world); items = []; wide = n % 2; some = """[m.span() for m in re.finditer(P, S)] | re.findall(P, S) | re.sub(P, '#', S) | re.split(P, S) | re.sub(P, '#', S, count=2) | re.split(P, S, maxsplit=1) | [m.groups() for m in [re.match(P, S)] if m] | [m.span() for m in [re.fullmatch(P, S)] if m] |
[(m.span(), m.groups('')) for m in [re.search(P, S)] if m] | [m.span(m.lastindex or 0) for m in re.finditer(P, S)] | re.subn(P, r'<\\g<0>>', S) | re.sub(P, lambda m: m[0].upper() + str(m.start()), S)""".replace("\n", " ").split(" | ")
    while len(items) < 300:
        q = pattern(r, wide); s = "".join(r.choice(LETTERS[wide]) for _ in range(r.randint(0, 8))); e = re.sub(r"\b[PS]\b", lambda m: repr(q if m[0] == "P" else s), r.choice(some))
        if x := item(len(items), e, world, seconds=0.05): items.append(x)
    return len(items), judged("free", IMPORTS, items)


# ---------------------------------------------------------------- special numbers
SPECIAL = "0.0 -0.0 1.0 -1.0 2.0 -2.0 0.5 -0.5 3.0 -3.0 1e300 -1e300 1e-300 float('inf') float('-inf') float('nan') 0 1 -1 2 -3 7 True".split(); MORE = "1.5 -1.5 2.5 0.1 123456789.125 1e16 1e22 5e-324".split()
PAIRS = """@ ** % | math.pow(@, %) | math.fmod(@, %) | @ % % | @ // % | @ / % | math.isclose(@, %) | math.copysign(@, %) | math.hypot(@, %) | max(@, %) | min(@, %) | @ == % | @ < % | @ >= % | [@] == [%] | @ in [%] | @ in {%} | divmod(@, %) | @ * % | @ + % | @ - % | math.atan2(@, %) | round(@, int(abs(%)) if % == % and abs(%) < 9 else 1)"""
SINGLE = """math.sqrt(@) | math.floor(@) | math.ceil(@) | math.trunc(@) | int(@) | round(@) | abs(@) | -@ | str(@) | bool(@) | math.isnan(@) | math.isinf(@) | math.isfinite(@) | (@).is_integer() | (@).hex() | math.modf(@) | '%d' % @ | '%.2f' % @ | '%g' % @ | f'{@:.3e}' | f'{@:,.1f}' | f'{@:08.2f}' | f'{@:+}' | math.degrees(@) | math.radians(@) | math.fabs(@) | (@).real | (@).imag |
(@).as_integer_ratio() | json.dumps(@) | math.fsum([@, 0.1]) | """ + " | ".join(f"math.{f}(@)" for f in "exp expm1 log log2 log10 log1p sin cos tan asin acos atan sinh cosh tanh cbrt gamma lgamma erf erfc".split())


def fractions(seed, n, of):
    """No chance here: every pair of special numbers, a part of them in each program."""
    b = lambda x: f"({x})" if x.startswith("-") else x; world = {}; exec(IMPORTS, world); split = lambda t: [x.strip() for x in t.replace("\n", " ").split(" | ")]
    es = [re.sub(r"%(?! )", lambda _: b(y), f.replace("@", b(x))) if " % %" not in f else f"{b(x)} % {b(y)}" for f in split(PAIRS) for x in SPECIAL for y in SPECIAL] + [f.replace("@", b(x)) for f in split(SINGLE) for x in SPECIAL + MORE]
    items = [x for i, e in enumerate(es[n::of]) if (x := item(i, e, world))]; return len(items), judged("free", IMPORTS, items)


# ---------------------------------------------------------------- sums and means
def anaddend(r):
    k = r.random()
    if k < 0.4: return repr(r.randint(-20, 100))
    if k < 0.45: return r.choice("10**16 2**53+1 10**17+3 -10**16 True 2**62 2**63 -2**63 2**64 10**25 False".split())
    if k < 0.9: return repr(round(r.uniform(-10, 100), r.randint(0, 3)))
    return r.choice("0.1 0.2 0.3 1e16 -1e16 1e-9 1e100 -1e100 0.5 -0.0 float('inf') 1/3 9.3e18 -9.3e18".split())


MEANS = """mean(@) | fmean(@) | fmean(@, #) | variance(@) | pvariance(@) | stdev(@) | pstdev(@) | median(@) | median_low(@) | median_high(@) | mode(@) | multimode(@) | harmonic_mean(+) | harmonic_mean(+, #) | geometric_mean(+) | quantiles(@) | quantiles(@, n=5) | quantiles(@, n=3, method='inclusive') | variance(@, 1) | pvariance(@, 0.5) | stdev(@, 2.5) | pstdev(@, 1)""".split(" | ")
SUMS = """sum(@) | sum(@) | sum(@) | sum(@, 0.5) | sum(@, 7) | sum(@, -0.0) | sum(@, True) | sum(@, 2**63) | math.fsum(@) | sum(v * 0.1 for v in @) | sum(tuple(@)) | round(sum(@), 2) | collections.Counter(dict(enumerate(@))).total() | math.prod(@) | math.hypot(*@) | math.dist(@, @[::-1]) | max(@, default=0) - min(@, default=0) | list(itertools.accumulate(@)) | functools.reduce(lambda x, y: x + y, @, 0.0)""".split(" | ")


def sums(seed, n):
    r = random.Random(f"sums/{seed}/{n}"); world = {}; exec(IMPORTS, world); items = []; p.WORDS = False
    while len(items) < 300:
        k = r.randint(0, 7); xs = [anaddend(r) for _ in range(k)]
        if r.random() < 0.6: e = r.choice(SUMS)
        else: e = "statistics." + r.choice(MEANS); xs = [x for x in xs if "1e100" not in x] if r.random() < 0.9 else xs
        near = [repr(round(r.uniform(0.1, 50), r.randint(0, 2))) if r.random() < 0.6 else str(r.randint(0 if r.random() < 0.1 else 1, 60)) for _ in range(k)]
        for a, b in (("@", xs), ("+", near)): e = e.replace(a, f"[{', '.join(b)}]") if a == "@" or e.startswith("statistics.") else e
        e = e.replace("#", str([r.choice((1, 2, 3, 0.5, 0.25, 0)) for _ in range(k)]))
        if x := item(len(items), e, world): items.append(x)
    return len(items), judged("free", IMPORTS, items)


# ---------------------------------------------------------------- every character
ALL = "[r for r in (range(1, 0x3000), range(0x3000, 0xd800), range(0xe001, 0x20000), range(0x20000, 0x110000, 97))]"
ASKED = [f"[(c, chr(c).{m}()) for r in {ALL} for c in r if chr(c).{m}() != chr(c)]" for m in ("upper", "lower", "title", "capitalize", "casefold", "swapcase")] + [f"[c for r in {ALL} for c in r if {x}]" for x in (
    *(f"chr(c).{m}() != chr(c - 1).{m}()" for m in "isalpha isdigit isdecimal isnumeric isalnum isspace isupper islower istitle isprintable".split()), "chr(c).strip() == ''", "len(('a' + chr(c) + 'b').split()) != 1", "len(('a' + chr(c) + 'b').splitlines()) != 1", "len(repr(chr(c))) != 3", "('1' + chr(c) + 'A').title()[-1] == 'a'",
    "('A' + chr(c) + 'Σ').lower()[-1] == 'ς'", "('1' + chr(c) + 'Σ').lower()[-1] == 'ς'", "('AΣ' + chr(c) + 'a').lower()[1] == 'ς'", r"len(re.findall(r'\b', 'a' + chr(c) + 'a')) != 2",
    *(f"re.match({q!r}, chr(c))" for q in (r"\w", r"\d", r"\s", r"\W", r"(?a)\w", "(?i)[a-z]", "(?i)[A-Z0-9]", "(?i)k", "(?i)[^a-z]", "(?i)µ", "(?i)[σ-ω]", "(?i)[\u0080-\uffff]", r"(?i)\w", "(?ia)[a-z]", "(?i)ß", "(?i)[А-я]", "(?i)[\u0300-\u036f]", "(?i)ǆ", "(?i)[\u2000-\u24cf]")))]


def letters(seed, n):
    """An edition of Unicode knows more than the last one. What this Python's doesn't know yet, or knew otherwise, is left out."""
    e = ASKED[n]; world = {}; exec(IMPORTS, world); w = answer(e, world, 60)
    if w is None: return 0, []
    w = p.shown(eval(e, world)); x = Item(e, f"def t_0():\n    return {e}\n", ["t_0()"], [w]); bad = judged("slow", IMPORTS, [x])
    if bad and unicodedata.unidata_version != "16.0.0" and "stops" not in bad[0][3]:
        old = lambda s: {c for c in re.findall(r"\d+", s) if unicodedata.category(chr(int(c))) != "Cn" and int(c) not in (0x19b, 0x264, 0xa7cb, 0xa7dc)}; a, b = old(w), old(bad[0][3]); bad = [(x, x.calls[0], str(sorted(a - b)[:20]), str(sorted(b - a)[:20]))] if a != b else []
    return 0x110000, bad


# ---------------------------------------------------------------- the check
def known(name, got): return next((c for a, b, c in KNOWN if a.search(got) and b.search(name)), "")


def sort(want, got):
    if re.match(r"stops|defect|late|gets no types", got): return got.split(":")[0]
    w, g = (p.FAILS.fullmatch(x) for x in (want, got))
    return "refused" if got.startswith("refused") else "another answer" if not w and not g else "an answer where Python fails" if not g else "a failure where Python answers" if not w else "another failure"


def one(job): f, *more = job; return f, *globals()[f](*more)


def main():
    if sys.version_info < (3, 13): sys.exit("this asks Python 3.13 or newer, because the short form answers as these do: make pythons-check finds one")
    a = argparse.ArgumentParser(); a.add_argument("which", nargs="*", default=[]); a.add_argument("-n", type=int, default=16); a.add_argument("-s", default=None); a.add_argument("--jobs", type=int, default=5); a.add_argument("--show", type=int, default=40); a.add_argument("-m", default="")
    o = a.parse_args(); which = o.which or ["values", "names", "small", "blanks", "patterns", "fractions", "sums", "letters"]; seed = o.s or subprocess.run(["git", "rev-parse", "--short=10", "HEAD^{tree}"], cwd=p.ROOT, capture_output=True, text=True).stdout.strip() or "0"; jobs = []
    if "letters" in which: jobs += [("letters", seed, i) for i in range(len(ASKED))]
    if "small" in which: n = max(1, len(templates()) // 40); jobs += [("small", seed, i, n, s) for i in range(n) for s in (False, True)]
    if "blanks" in which: n = max(1, len(templates()) // 60); jobs += [("blanks", seed, i, n) for i in range(n)]
    if "values" in which: jobs += [("values", seed, i) for i in range(o.n)]
    if "names" in which: jobs += [("names", seed, i, 16) for i in range(16)]
    if "sums" in which: jobs += [("sums", seed, i) for i in range(o.n)]
    if "patterns" in which: jobs += [("patterns", seed, i) for i in range(o.n)]
    if "fractions" in which: jobs += [("fractions", seed, i, 64) for i in range(64)]
    count = collections.Counter(); found = collections.defaultdict(dict); aside = collections.Counter()
    with cf.ProcessPoolExecutor(o.jobs) as pool:
        for f, n, bad in pool.map(one, jobs):
            count[f] += n
            for x, c, w, g in bad:
                if o.m and o.m not in x.name: continue
                if why := known(x.name, g): aside[why] += 1; continue
                k = sort(w, g)
                if k == "refused" and w.startswith("fails"): continue
                found[k].setdefault(re.sub(r"\([^()]*\)|'[^']*'|\d+", "_", x.name)[:60], []).append((x.name, c, w, g))
    for k, sorts in sorted(found.items()):
        print(f"{k}: {sum(map(len, sorts.values()))} of {len(sorts)} sorts")
        for name, c, w, g in sorted((min(xs, key=lambda x: len(x[0]) + len(x[1])) for xs in sorts.values()), key=lambda x: len(x[0]))[:o.show]: print(f"  {name}" + (f"\n    {c}" if not c.endswith("()") else "") + f"\n    Python {w[:200]}\n    short  {g[:200]}")
    for why, n in aside.most_common(): print(f"  {n:5} {why}")
    # two failures with other words, or of another kind, stop a program all the same: they are shown and don't count as a fault
    print(f"{', '.join(f'{n} {f}' for f, n in count.items())} of {seed}: {sum(len(xs) for s in found.values() for xs in s.values())} calls say something else than Python")
    return int(bool(found.keys() - {"another failure"}))


if __name__ == "__main__": sys.exit(main())
