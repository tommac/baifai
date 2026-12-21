"""Lower checked BAIFAI SSA to freestanding C11 for LLVM. No opcode dispatch."""
import re
from native.standalone.aot import OPS, ident, linked

CAPS = {
    "fs_read": {"release.manifest", "embedded.manifest", "response.body"},
    "net_call": {"unix." + name for name in
                 "socket bind listen workers accept read write close".split()}
                | {"scgi.reply", "http.read", "http.reply"},
}


def literal(data):
    return '"' + ''.join(f'\\{b:03o}' for b in data) + '"'


def ref(x):
    if x is None:
        return "(V){0}"
    if isinstance(x, bool):
        return f"vbool({int(x)})"
    if isinstance(x, int):
        if x == -(1 << 63):
            return "vint(-9223372036854775807LL-1)"
        return f"vint({x}LL)"
    if not re.fullmatch(r'[%$^][0-9]+', x):
        raise ValueError("invalid operand")
    return "a" + x[1:] if x.startswith("$") else ("%s[%s]" % ("r" if x[0] == "%" else "p", x[1:]))


def expr(op, xs, strings, os_module):
    if op in ("const_str", "const_bytes"):
        data = xs[0].encode() if op == "const_str" else bytes.fromhex(xs[0])
        return f"v{op[6:]}({literal(data)}, {len(data)})"
    if op == "copy":
        return ref(xs[0])
    if op == "call":
        return ident(xs[0][1:]) + "(" + ", ".join(map(ref, xs[1:])) + ")"
    if op == "proj":
        return f"vproj({ref(xs[1])}, {xs[0]})"
    if op == "inj":
        return f"vinj({xs[0]}, {ref(xs[2])})"
    if op == "assert":
        return f"checked({ref(xs[0])})"
    if op in ("map_new", "list_new"):
        return "v" + op[:-4] + "(0, 0)"
    if op in ("list_of", "tup"):
        fn, items = ("vlist", xs[1:]) if op == "list_of" else ("vtuple", xs)
        array = "(V[]){" + ", ".join(map(ref, items)) + "}" if items else "0"
        return f"{fn}({array}, {len(items)})"
    if op in CAPS:
        if not os_module or strings.get(xs[0]) not in CAPS[op]:
            raise ValueError("unapproved or dynamic capability")
        fn = op
    elif op in OPS.values() or op in {"add", "sub", "mul", "neg"}:
        fn = "prim_" + op
    else:
        raise ValueError("unsupported native operation " + op)
    return fn + "(" + ", ".join(map(ref, xs)) + ")"


def signature(d):
    args = ", ".join(f"V a{i}" for i in range(len(d["in"]))) or "void"
    return f'static V {ident(d["bind"])}({args})'


def function(d, os_module):
    blocks = d["body"]["b"]
    regs = max((i[0] for b in blocks for i in b["i"]), default=-1) + 1
    params = max(len(b["p"]) for b in blocks)
    if regs + params > 2048 or (d["effects"] and not os_module):
        raise ValueError("unsupported frame or effects")
    strings = {"%" + str(i[0]): i[2] for b in blocks for i in b["i"] if i[1] == "const_str"}
    yield signature(d) + " {"
    for i in range(len(d["in"])):
        yield f"(void)a{i};"
    for var, size in (("r", regs), ("p", params)):
        if size:
            yield f"V {var}[{size}] = {{0}}; (void){var};"
    for i, b in enumerate(blocks):
        if "dec" in b:
            yield f"i64 prev{i} = -1;"
        elif b.get("loop") and not (os_module and d["bind"] == "serve" and d["effects"] == 37):
            raise ValueError("unbounded loop")

    def jump(edge, payload=None):
        n, *args = edge
        moves = ([payload] if payload else []) + list(map(ref, args))
        if len(moves) != len(blocks[n]["p"]):
            raise ValueError("edge arity")
        yield "{"
        for j, src in enumerate(moves):
            yield f"V t{j} = {src};"
        for j in range(len(moves)):
            yield f"p[{j}] = t{j};"
        yield f"goto B{n}; }}"

    yield "goto B0;"
    for n, b in enumerate(blocks):
        yield f"B{n}:"
        measure = b.get("dec")
        for dest, op, *args in b["i"]:
            yield f"r[{dest}] = {expr(op, args, strings, os_module)};"
            if measure == f"%{dest}":
                yield f"decrease(&prev{n}, r[{dest}]);"
                measure = None
        if measure is not None:
            raise ValueError("measure must be defined at loop header")
        op, x, *rest = b["t"]
        if op == "ret":
            yield f"return {ref(x)};"
        elif op == "jmp":
            yield from jump(x)
        elif op == "br":
            yield f"if (truth({ref(x)}))"
            yield from jump(rest[0])
            yield from jump(rest[1])
        elif op == "match":
            yield f"{{ V s = {ref(x)}; switch (s.n) {{"
            for tag, edge in enumerate(rest[0]):
                yield f"case {tag}:"
                yield from jump(edge, "vpayload(s)")
            yield "default: fault(); } }"
        elif op == "trap":
            yield "fault();"
        else:
            raise ValueError("unknown terminator")
    yield "}"


def emit(server, linux):
    rows = [(d, os) for module, os in [(server, False), (linux, True)]
            for d in linked(module, freestanding=True)]
    if len({ident(d["bind"]) for d, _ in rows}) != len(rows):
        raise ValueError("duplicate symbol")
    for d, _ in rows:
        yield signature(d) + ";"
    for d, os in rows:
        yield from function(d, os)
    yield "static void self_test(void) {"
    for d, _ in rows:
        if d["test"]:
            yield f'reset_arena(); (void){ident(d["bind"])}();'
    yield "reset_arena(); }"
