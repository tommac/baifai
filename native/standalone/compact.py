"""Lower Beacon's pure compact syntax to flat BAIFAI v2 wire instructions.

This frontend uses the adjacent operator table and accepts prior declarations
only. The guest still checks the resulting module and emits .bf.
"""
from collections import Counter
import json
from pathlib import Path
import re

OPERATOR_CONTEXTS = json.loads(Path(__file__).with_name("operators.json").read_bytes())
TYPES = {"S": "str", "I": "i64", "B": "bool"}
TOKEN = re.compile(r'\s+|;[^\n]*|"[^"\\\x00-\x1f]*"|->|[(){}:]|[^\s(){}:;"]+')
INTEGER = re.compile(r"-?(?:0|[1-9][0-9]{0,18})")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def identifier(s):
    require(isinstance(s, str) and re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", s)
            and s not in ("true", "false", "_", "self"), "expected identifier")
    return s


def parse(source):
    """Tokenize strings before comments so quoted header values retain semicolons."""
    require(len(source) <= 65536, "compact source too large")
    groups = [[]]
    pos = 0
    while pos < len(source):
        match = TOKEN.match(source, pos)
        require(match, f"invalid token or unsupported escape at offset {pos}")
        token, pos = match.group(), match.end()
        if token.startswith(";") or token.isspace():
            continue
        if token == "(":
            require(len(groups) <= 64, "nesting limit")
            groups.append([])
        elif token == ")":
            require(len(groups) > 1, f"extra ')' at offset {pos - 1}")
            form = groups.pop()
            groups[-1].append(form)
        else:
            groups[-1].append(token)
    require(len(groups) == 1, "unclosed '('")
    return iter(groups[0])


def pairs(forms):
    require(isinstance(forms, list), "expected pairs")
    for form in forms:
        require(isinstance(form, list) and len(form) == 2, "expected pair")
        yield form


class Region:
    def __init__(self, functions, is_test):
        self.functions = functions
        self.is_test = is_test
        self.blocks = []
        self.current = self.block()

    def block(self, *params):
        self.blocks.append(dict(p=list(params), i=[]))
        return len(self.blocks) - 1

    def end(self, *term):
        self.blocks[self.current]["t"] = list(term)

    def emit(self, ty, op, *args):
        # Allocate SSA numbers in block order after nested branches are known.
        reg = object()
        self.blocks[self.current]["i"].append([reg, op, *args])
        return ty, reg

    def join(self, exits):
        ty = exits[0][1]
        target = self.block(ty)
        for end, actual, value in exits:
            require(actual == ty, "branch type mismatch")
            self.blocks[end]["t"] = ["jmp", [target, value]]
        self.current = target
        return self.emit(ty, "copy", "^0")

    def expr(self, x, env):
        if isinstance(x, str):
            if x.startswith('"'):
                return self.emit("str", "const_str", x[1:-1])
            if x in ("true", "false"):
                return "bool", x == "true"
            if INTEGER.fullmatch(x):
                require(-(1 << 63) <= int(x) < 1 << 63, "i64 out of range")
                return "i64", int(x)
            require(x in env, f"unbound operand {x}")
            return env[x]

        require(x and isinstance(x[0], str), "expected operation")
        op, args = x[0], x[1:]
        context = "test" if self.is_test else "fn"
        operator = "@" if op.startswith("@") else op
        require(context in OPERATOR_CONTEXTS.get(operator, ()), f"{op} unavailable in {context}")
        if op == "let":
            bindings, body = args
            local = env.copy()
            for key, value in pairs(bindings):
                identifier(key)
                require(key not in local, "shadowed variable")
                local[key] = self.expr(value, local)
            return self.expr(body, local)
        if op == "do" and args:
            for arg in args:
                result = self.expr(arg, env)
            return result
        if op in ("if", "case"):
            return self.choose(op, args, env)
        if op == "get_or":
            source, index, fallback = args
            shape, collection = self.expr(source, env)
            key, operand = self.expr(index, env)
            require(isinstance(shape, tuple) and shape[0] in ("list", "map"), "expected collection")
            require(key == ("i64" if shape[0] == "list" else shape[1]), "wrong key type")
            _, lookup = self.emit(None, shape[0] + "_get", collection, operand)
            entry = self.current
            self.current = miss = self.block("unit")
            ty, value = self.expr(fallback, env)
            require(ty == shape[-1], "wrong fallback type")
            join = self.block(ty)
            self.blocks[entry]["t"] = ["match", lookup, [[miss], [join]]]
            self.end("jmp", [join, value])
            self.current = join
            return self.emit(ty, "copy", "^0")
        if op in ("&", "|") and len(args) >= 2:
            ty, acc = self.expr(args[0], env)
            for item in args[1:]:
                right, value = self.expr(item, env)
                require(ty == right == "bool", "expected booleans")
                ty, acc = self.emit("bool", "and" if op == "&" else "or", acc, value)
            return ty, acc
        if op == "map_new":
            key, value = args
            require(key == "S" and value == "I", "only {S I} maps supported")
            return self.emit(("map", "str", "i64"), op, "str", "i64")
        if op == "list" and args and args[0] == "I":
            items = [self.expr(arg, env) for arg in args[1:]]
            require(all(t == "i64" for t, _ in items), "expected i64 list")
            return self.emit(("list", "i64"), "list_of", "i64", *(v for _, v in items))

        values = [self.expr(arg, env) for arg in args]
        types = [t for t, _ in values]
        operands = [v for _, v in values]
        if op.startswith("@") and op[1:] in self.functions:
            params, result = self.functions[op[1:]]
            require(types == params, f"bad arguments for {op}")
            return self.emit(result, "call", op, *operands)
        if op == "tup" and 1 <= len(types) <= 255:
            return self.emit(("tuple", *types), op, *operands)
        if op == "==" and len(types) == 2 and types[0] == types[1]:
            return self.emit("bool", "eq", *operands)
        if op in (">", ">=") and types == ["i64", "i64"]:
            return self.emit("bool", "gt" if op == ">" else "ge", *operands)
        if op == "map_put" and types == [("map", "str", "i64"), "str", "i64"]:
            return self.emit(types[0], op, *operands)
        if op == "str_concat" and types == ["str", "str"]:
            return self.emit("str", op, *operands)
        if op == "assert" and types == ["bool"]:
            return self.emit("unit", op, *operands)
        raise ValueError(f"unsupported expression or bad arguments for {op}")

    def case_conditions(self, literal, body, ty, selector, seen, env):
        if isinstance(literal, list):
            require(len(literal) >= 2, "grouped case needs at least two keys")
            keys = literal
        else:
            keys = [literal]
        # Match compact lowering's small-result wire format. Never duplicate
        # nested expressions or large strings for every key in a group.
        expand = isinstance(body, str) and len(body.strip('"').encode()) <= 32
        cond = None
        for item in keys:
            require(isinstance(item, str) and (item.startswith('"') if ty == "str"
                    else INTEGER.fullmatch(item)), "wrong case key")
            key = item if ty == "str" else int(item)
            require(key not in seen, "duplicate case key")
            seen.add(key)
            _, value = self.expr(item, env)
            _, eq = self.emit("bool", "eq", selector, value)
            if expand:
                yield eq
            elif cond is None:
                cond = eq
            else:
                _, cond = self.emit("bool", "or", cond, eq)
        if not expand:
            yield cond

    def choose(self, op, args, env):
        require(len(args) >= 3, f"incomplete {op}")
        ty, selector = self.expr(args[0], env)
        if op == "if":
            require(ty == "bool" and len(args) == 3, "invalid if")
            arms, default = [(None, args[1])], args[2]
        else:
            *arms, (key, default) = pairs(args[1:])
            require(key == "_" and ty in ("i64", "str"), "case requires final default")
        exits, seen = [], set()
        for literal, body in arms:
            conditions = (self.case_conditions(literal, body, ty, selector, seen, env)
                          if op == "case" else [selector])
            for cond in conditions:
                yes, no = self.block(), self.block()
                self.end("br", cond, [yes], [no])
                self.current = yes
                result = self.expr(body, env)
                exits.append((self.current, *result))
                self.current = no
        result = self.expr(default, env)
        return self.join([*exits, (self.current, *result)])

    def lower_body(self, params, result, body):
        env = {f"${i}": (t, f"${i}") for i, t in enumerate(params)}
        ty, value = self.expr(body, env)
        require(ty == result, "wrong return type")
        self.end("ret", value)
        regs = {}
        for block in self.blocks:
            for inst in block["i"]:
                reg = inst[0]
                inst[0] = len(regs)
                regs[reg] = f"%{inst[0]}"

        def resolve(items):
            return [resolve(v) if isinstance(v, list) else regs.get(v, v) for v in items]
        for block in self.blocks:
            block["i"] = resolve(block["i"])
            block["t"] = resolve(block["t"])
        return {"b": self.blocks}


def lower(source: str) -> dict:
    forms = parse(source)
    require(next(forms, None) == "!bf2", "expected !bf2")
    module = identifier(next(forms, None))
    types, functions, declarations = TYPES.copy(), {}, {}

    def lookup(token):
        require(isinstance(token, str) and token in types, "unsupported type")
        return types[token]

    for kind in forms:
        name = identifier(next(forms, None))
        if kind == "type":
            require(name not in types and next(forms, None) == "=", "bad type alias")
            form = next(forms, None)
            if form == "{":
                require([next(forms, None) for _ in range(3)] == ["S", "I", "}"], "expected {S I}")
                types[name] = ("map", "str", "i64")
            else:
                require(isinstance(form, list) and 2 <= len(form) <= 256 and form[0] == "*",
                        "expected tuple type")
                require(all(isinstance(item, str) and item in TYPES for item in form[1:]),
                        "expected scalar fields")
                types[name] = ("tuple", *map(lookup, form[1:]))
            continue
        require(name not in declarations and kind in ("fn", "test"), "bad declaration")
        params, result = [], "unit"
        if kind == "fn":
            sig = next(forms, None)
            require(isinstance(sig, list) and next(forms, None) == "->", "expected function signature")
            params, result = list(map(lookup, sig)), lookup(next(forms, None))
        require(next(forms, None) == ":", "expected ':'")
        body = next(forms, None)
        require(body is not None, "missing body")
        lowered = Region(functions, kind == "test").lower_body(params, result, body)
        declarations[name] = {"k": kind, "bind": name, "in": params, "out": result,
                              "eff": [], "body": lowered}
        if kind == "fn":
            functions[name] = params, result

    require(declarations, "missing declarations")
    decls = [declarations[k] for k in sorted(declarations)]
    # Intern repeated compound types in first-use order, as inspect --source does.
    counts = Counter(t for d in decls for t in (
        *d["in"], d["out"], *(p for b in d["body"]["b"] for p in b["p"])) if isinstance(t, tuple))
    shared = [t for t in counts if counts[t] > 1]

    def structural(t):
        if isinstance(t, str):
            return t
        children = list(map(structural, t[1:]))
        return {t[0]: children[0] if t[0] == "list" else children}

    def wire(t):
        return shared.index(t) if t in shared else structural(t)

    for d in decls:
        d["in"], d["out"] = list(map(wire, d["in"])), wire(d["out"])
        for block in d["body"]["b"]:
            block["p"] = list(map(wire, block["p"]))
    output = dict(ir_version=2, name=module, declarations=decls)
    if shared:
        output["type_pool"] = list(map(structural, shared))
    return output
