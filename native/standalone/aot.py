"""Native lowering for the pure functions in the BAIFAI compiler and VM.

The bootstrap accepts maintained flat SSA. The shipping pass takes the linked
program read back by BAIFAI's own binary decoder. Neither executes bytecode.
"""
import json
import re

OPS = {
    1: "const_str", 2: "const_bytes", 3: "copy",
    0x13: "div", 0x14: "mod", 0x16: "wadd", 0x17: "wsub", 0x18: "wmul",
    0x19: "bit_and", 0x1a: "bit_or", 0x1b: "bit_xor", 0x1c: "shl",
    0x1d: "shr", 0x1e: "ushr", 0x20: "eq", 0x21: "ne", 0x22: "lt",
    0x23: "le", 0x24: "gt", 0x25: "ge", 0x26: "not", 0x27: "and",
    0x28: "or", 0x29: "sel", 0x30: "tup", 0x31: "proj", 0x32: "inj",
    0x40: "str_len", 0x41: "bytes_len", 0x42: "str_concat",
    0x43: "bytes_concat", 0x44: "str_slice", 0x45: "bytes_slice",
    0x46: "byte_at", 0x47: "str_to_bytes", 0x48: "bytes_to_str",
    0x50: "list_new", 0x51: "list_of", 0x52: "list_len", 0x53: "list_push",
    0x54: "list_get", 0x55: "list_set", 0x56: "map_new", 0x57: "map_len",
    0x58: "map_get", 0x59: "map_put", 0x5b: "map_keys", 0x60: "call"
}


def linked(module, *, freestanding=False):
    """Project the checked decoder's module tuple into the backend subset."""
    _, _, nodes, aliases, _ = module
    names = {}
    for name, ident in aliases:
        names.setdefault(ident, bytes.fromhex(name).decode())

    def operand(pair):
        k, v = pair
        if k == 0:
            return None
        if k == 1:
            return bool(v)
        if k == 2:
            return v
        return {3: "$", 5: "^", 6: "%"}[k] + str(v)

    def term(row):
        tag, arg, edges, msg = row
        edges = [[n, *map(operand, args)] for n, args in edges]
        return (["ret", operand(arg)], ["jmp", *edges], ["br", operand(arg), *edges],
                ["match", operand(arg), edges], ["trap", bytes.fromhex(msg).decode()])[tag]

    def inst(row, node):
        dest, code, num, ty, ty2, text, data, kind, _, target, args = row
        if freestanding and code in (0x10, 0x11, 0x12, 0x15, 0x73, 0x74, 0x78):
            op = {0x10: "add", 0x11: "sub", 0x12: "mul", 0x15: "neg",
                  0x73: "fs_read", 0x74: "net_call", 0x78: "assert"}[code]
        else:
            op = OPS[code]
        if op == "call":
            if kind == 1:
                target = node[0]
            elif kind == 2:
                target = node[6][num]
            elif kind != 0:
                raise ValueError("unlinked call")
            extra = ["@" + names[target]]
        else:
            extra = {"const_str": [bytes.fromhex(text).decode()], "const_bytes": [data],
                     "inj": [num, ty], "proj": [num], "list_of": [ty],
                     "list_new": [ty], "map_new": [ty, ty2]}.get(op, [])
        return [dest, op, *extra, *map(operand, args)]

    for ident, node in nodes:
        if node[2] == 1 and (not freestanding or node[5]):
            continue
        if freestanding and (node[7][0] or node[6]):
            raise ValueError("native recursion is unsupported")
        effects = 37 if freestanding else 0
        if node[2] not in (0, 1) or node[5] & ~effects or node[8][0] or node[9][0] or not node[10][0]:
            raise ValueError("outside pure native profile")
        if any(b[2][0] for b in node[10][1]):
            raise ValueError("unsupported native invariant")
        blocks = [dict(p=b[0], i=[inst(i, node) for i in b[4]], t=term(b[5]))
                  for b in node[10][1]]
        decl = {"bind": names[ident], "in": node[3], "body": {"b": blocks}}
        if freestanding:
            decl.update(test=node[2] == 1, effects=node[5])
            for block, source in zip(blocks, node[10][1]):
                if source[1]:
                    block["loop"] = True
                    if source[3][0]:
                        block["dec"] = operand(source[3][1])
        yield decl


def ident(s):
    if not re.fullmatch(r'[A-Za-z_][a-zA-Z0-9_.]*', s):
        raise ValueError("invalid native binding")
    return "bf_" + s.replace(".", "_")


def ref(x):
    if x is None:
        return "nil"
    if isinstance(x, bool):
        return str(x).lower()
    if isinstance(x, int):
        return f"int64({x})"
    if not re.fullmatch(r'[%$^][0-9]+', x):
        raise ValueError("invalid native reference")
    return {"%": "r", "$": "a", "^": "p"}[x[0]] + "[" + x[1:] + "]"


def expression(name, op, xs, aliases):
    if op == "const_str":
        return json.dumps(xs[0], ensure_ascii=False)
    if op == "const_bytes":
        return '"' + "".join(f"\\x{b:02x}" for b in bytes.fromhex(xs[0])) + '"'
    if op in ("call", "call_self"):
        target = xs.pop(0)[1:] if op == "call" else name
        return ident(aliases.get(target, "@"+target)[1:]) + "(" + ", ".join(map(ref, xs)) + ")"
    if op == "proj":
        return f"field({ref(xs[1])},{xs[0]})"
    if op == "inj":
        return f"variant{{{xs[0]}, {ref(xs[2])}}}"
    if op == "list_new":
        return "seq{}"
    if op == "map_new":
        return "(*tree)(nil)"
    if op == "list_of":
        return "sequence(" + ", ".join(map(ref, xs[1:])) + ")"
    if op in ("copy", "str_to_bytes"):
        return ref(xs[0])
    if op == "tup":
        return "tuple{" + ", ".join(map(ref, xs)) + "}"
    if op not in OPS.values():
        raise ValueError("unsupported primitive " + op)
    return "prim_" + op + "(" + ", ".join(map(ref, xs)) + ")"


def emit(decls, aliases):
    yield "// Code generated from BAIFAI. DO NOT EDIT.\npackage main"
    for d in sorted(decls, key=lambda d: d['bind']):
        if d.get("k") == "test":
            continue
        if d.get("eff") or "pre" in d or "post" in d:
            raise ValueError("unsupported native contract")
        blocks = d["body"]["b"]
        if any("inv" in block for block in blocks):
            raise ValueError("unsupported native invariant")
        name = d["bind"]
        yield f"func {ident(name)}(a ...any) any {{"
        yield f'if len(a) != {len(d["in"])} {{ panic("wrong arity") }}'
        regs = max((i[0] for b in blocks for i in b["i"]), default=-1)+1
        params = max(len(b['p']) for b in blocks)
        if regs:
            yield f"var r [{regs}]any; _ = r"
        if params:
            yield f"var p [{params}]any; _ = p"

        def jump(edge, payload=None):
            n, *args = edge
            args = list(map(ref, args))
            if payload:
                args.insert(0, payload)
            if len(args) != len(blocks[n]["p"]):
                raise ValueError("bad edge arity")
            # A simultaneous branch assignment may keep some arguments in place.
            moves = [(f"p[{j}]", v) for j, v in enumerate(args) if v != f"p[{j}]"]
            if moves:
                left, right = zip(*moves)
                yield ",".join(left) + " = " + ",".join(right)
            yield f"goto B{n}"

        yield "goto B0"
        for n, b in enumerate(blocks):
            yield f"B{n}:"
            for dest, op, *args in b["i"]:
                yield f"r[{dest}] = " + expression(name, op, args, aliases)
            op, x, *rest = b["t"]
            if op == "ret":
                yield "return " + ref(x)
            elif op == "jmp":
                yield from jump(x)
            elif op == "br":
                yield "if truth(" + ref(x) + ") {"
                yield from jump(rest[0])
                yield "}"
                yield from jump(rest[1])
            elif op == "match":
                yield "switch v := asVariant(" + ref(x) + "); v.tag {"
                for tag, edge in enumerate(rest[0]):
                    yield f"case {tag}:"
                    yield from jump(edge, "v.value")
                yield 'default: panic("bad sum tag") }'
            elif op == "trap":
                yield "panic(" + json.dumps(x, ensure_ascii=False) + ")"
            else:
                raise ValueError("unknown terminator")
        yield "}"
