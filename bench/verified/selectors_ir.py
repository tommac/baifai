"""Closed translations to Lean for byte-valued selectors. No source evaluation."""
import re


def require(ok, message):
    if not ok:
        raise ValueError(message)


SPECS = {
    "byte-extrema": (2, {"larger": "max x y", "smaller": "min x y"}),
    "byte-median": (3, {"median": "max (min x y) (min (max x y) z)"}),
}


def rattle(source, task):
    argc, names = SPECS[task]
    params = "xyz"[:argc]
    lines = source.splitlines()
    require(len(lines) == len(names), "bad function count")
    result = []
    for name, line in zip(names, lines):
        tokens = re.findall(r"[a-zA-Z_0-9]+|->|\S", line)[::-1]

        def take(expected=None):
            require(tokens, "truncated Rattle expression")
            value = tokens.pop()
            require(expected is None or value == expected, f"expected {expected}, got {value}")
            return value

        def var():
            v = take()
            require(v in list(params), "invalid variable")
            return v

        def expr():
            if not tokens or tokens[-1] != "if":
                return var()
            take("if")
            a = var()
            take("<")
            b = var()
            take("{")
            yes = expr()
            take("}")
            take("else")
            take("{")
            no = expr()
            take("}")
            return f"(if {a} < {b} then {yes} else {no})"

        for token in ["pub", "fn", name, "("]:
            take(token)
        for i, arg in enumerate(params):
            if i:
                take(",")
            take(arg)
            take(":")
            take("u8")
        for token in [")", "->", "u8", "{"]:
            take(token)
        result.append(expr())
        take("}")
        require(not tokens, "extra tokens")
    return result


def baifai_ir(module, task):
    argc, names = SPECS[task]
    require(len(module["declarations"]) == len(names) and not module.get("aliases"), "bad answer")
    result = []
    for fn, name in zip(module["declarations"], names):
        block, = fn["body"]["b"]
        require(fn == {"bind": name, "in": ["i64"] * argc, "out": "i64", "k": "fn",
                       "eff": [], "body": {"b": [block]}} and set(block) == {"p", "i", "t"}
                and not block["p"], "expected a pure single-block function")
        values = {f"${i}": v for i, v in enumerate("xyz"[:argc])}
        tests = {}
        for index, (dst, op, *args) in enumerate(block["i"]):
            require(type(dst) is int and dst == index, "bad SSA destination")
            if op == "lt":
                a, b = args
                tests[f"%{dst}"] = f"{values[a]} < {values[b]}"
            else:
                require(op == "sel", "unsupported expression")
                c, yes, no = args
                values[f"%{dst}"] = f"(if {tests[c]} then {values[yes]} else {values[no]})"
        term, arg = block["t"]
        require(term == "ret", "expected return")
        result.append(values[arg])
    return result
