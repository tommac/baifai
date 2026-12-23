"""Small ahead-of-time adapter for Skyreef's pure subset of inspected .bf v2."""
import json

CHECKED = {"add": "+", "sub": "-", "mul": "*", "div": "/"}
INFIX = {"bit_and": "&", "bit_or": "|", "bit_xor": "^", "and": "&&", "or": "||",
         "ge": ">=", "gt": ">", "le": "<=", "lt": "<", "eq": "==="}


def value(x):
    if x is None or isinstance(x, bool):
        return json.dumps(x)
    if isinstance(x, int):
        return f"({x}n)"
    if x == "$ret":
        return "result"
    index = int(x[1:])
    return {"%": f"r{index}", "$": f"a{index}", "^": f"p[{index}]"}[x[0]]


def expr(op, args, names, own):
    if op == "const_bytes":
        return f"Uint8Array.of({','.join(map(str, bytes.fromhex(args[0])))})"
    if op == "call":
        return names[args[0]] + "(" + ",".join(map(value, args[1:])) + ")"
    if op == "proj":
        return f"{value(args[1])}[{int(args[0])}]"
    a = list(map(value, args))
    if op == "call_self":
        return own + "(" + ",".join(a + ["measure"]) + ")"
    if op in CHECKED:
        return f"checked({a[0]} {CHECKED[op]} {a[1]})"
    if op in INFIX:
        return f"{a[0]} {INFIX[op]} {a[1]}"
    if op == "wmul":
        return f"BigInt.asIntN(64,{a[0]}*{a[1]})"
    if op == "shl":
        return f"BigInt.asIntN(64,{a[0]}<<({a[1]}&63n))"
    if op == "shr":
        return f"{a[0]}>>({a[1]}&63n)"
    if op == "sel":
        return f"{a[0]}?{a[1]}:{a[2]}"
    if op == "tup":
        return "[" + ",".join(a) + "]"
    if op == "byte_at":
        return f"byte({a[0]},{a[1]})"
    if op == "bytes_concat":
        return f"concat({a[0]},{a[1]})"
    return {"assert": f"require({a[0]})", "copy": a[0],
            "neg": f"checked(-{a[0]})", "not": f"!{a[0]}"}[op]


def region(blocks, names, own):
    def edge(target, payload=None):
        args = ([payload] if payload else []) + list(map(value, target[1:]))
        return f"p=[{','.join(args)}];pc={int(target[0])};continue;"

    lines = []
    registers = [f"r{i[0]}" for b in blocks for i in b["i"]]
    if registers:
        lines.append(f"let {','.join(registers)};")
    if len(blocks) > 1:
        lines.append("let pc=0,p=[],prior;for(;;)switch(pc){")
    for n, block in enumerate(blocks):
        if len(blocks) > 1:
            lines.append(f"case {n}:")
        for dst, op, *args in block["i"]:
            lines.append(f"r{dst}={expr(op, args, names, own)};")
        if block.get("loop"):
            lines.append(f"prior=decrease({value(block['dec'])},prior);")
        term, *args = block["t"]
        if term == "ret":
            lines.append(f"return {value(args[0])};")
        elif term == "jmp":
            lines.append(edge(args[0]))
        elif term == "br":
            lines.append(f"if({value(args[0])}){{{edge(args[1])}}}{edge(args[2])}")
        elif term == "match":
            # The only sum in this profile is byte_at's Option<I>.
            v = value(args[0])
            miss, hit = args[1]
            lines.append(f"if({v}===null){{{edge(miss,'null')}}}{edge(hit,v)}")
        else:
            raise ValueError(term)
    if len(blocks) > 1:
        lines.append("}")
    return "\n".join(lines)


def emit(module):
    names = {"#" + d["node_id"]: f"fn{i}" for i, d in enumerate(module["declarations"])}
    js = ["""const bf = (() => {
function require(ok){if(!ok) throw Error("Skyreef guest assertion failed");return null}
function checked(x){require(BigInt.asIntN(64,x)===x);return x}
function decrease(x,prev){require(x>=0n && (prev===undefined || x<prev));return x}
function byte(b,i){return i<0n || i>=b.length ? null : BigInt(b[Number(i)])}
function concat(a,b){const result=new Uint8Array(a.length+b.length);result.set(a);result.set(b,a.length);return result}
"""]
    tests = []
    for d in module["declarations"]:
        if d["eff"]:
            raise ValueError("This adapter requires a pure guest")
        own = names["#" + d["node_id"]]
        params = [f"a{i}" for i in range(len(d["in"]))]
        if "dec" in d:
            params.append("parent")
        js.append(f"function {own}({','.join(params)}){{")
        for label in ["pre", "dec", "body", "post"]:
            if label not in d:
                continue
            code = region(d[label]["b"], names, own)
            if label == "body" and "post" not in d:
                js.append(code)
                continue
            call = f"(()=>{{{code}}})()"
            if label == "dec":
                js.append(f"const measure=decrease({call},parent);")
            elif label == "body":
                js.append(f"const result={call};")
            else:
                js.append(f"require({call});")
        if "post" in d:
            js.append("return result;")
        js.append("}")
        if d["k"] == "test":
            tests.append(own + "();")
    exports = [json.dumps(alias) + ":" + names[node] for alias, node in module["aliases"].items()]
    js.extend(tests)
    js.append("return {" + ",".join(exports) + "};})();")
    return "\n".join(js)
