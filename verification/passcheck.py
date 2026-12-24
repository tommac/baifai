"""Validate four guest pass results independently against one core wire source.

The input profile is BAIFAIProver correspondence v2 without partial modules.
We reconstruct the complete JSON trees produced by RuntimeValue.to_json(), not
a projection of opcodes or hashes. The checker returns the program identity,
not a transformed module. Matching its response does not prove type safety.
"""
from typing import Optional

import correspondence as bf


def _tuple(*fields):
    return {"tuple": list(fields)}


def _some(value):
    return {"tag": 1, "val": value}


def _opt(fields, key, encode):
    return _some(encode(fields[key])) if key in fields else {"tag": 0, "val": None}


def _bytes(value=b""):
    return {"bytes": value.hex()}


def _map(items, key=lambda x: x, val=lambda x: x):
    return {"map": [[key(k), val(items[k])] for k in sorted(items)]}


def register_map(region: dict) -> dict[int, int]:
    """Number destinations across all blocks in a region, starting at zero."""
    result = {}
    for block in region["b"]:
        for dest, *_ in block["i"]:
            bf.require(type(dest) is int and 0 <= dest < 2**32, "invalid destination")
            bf.require(dest not in result, "duplicate destination")
            result[dest] = len(result)
    return result


def _operand(x, regs):
    if x is None:
        return _tuple(0, 0)
    if type(x) is bool:
        return _tuple(1, int(x))
    if type(x) is int:
        return _tuple(2, x)
    if x == "$ret":
        return _tuple(4, 0)
    index = int(x[1:])
    return _tuple({"$": 3, "^": 5, "%": 6}[x[0]], regs[index] if x[0] == "%" else index)


def _term(term, operand):
    op, *args = term
    code = ("ret", "jmp", "br", "match", "trap").index(op)
    test = operand(args[0]) if op in ("ret", "br", "match") else operand(None)
    targets = {"jmp": args, "br": args[1:], "match": args[-1]}.get(op, [])
    edges = [_tuple(t[0], [operand(o) for o in t[1:]]) for t in targets]
    return _tuple(code, test, edges, args[0] if op == "trap" else "")


def _mocks(m):
    def blob(s):
        return _bytes(bf.raw_hex(s[4:]) if s.startswith("hex:") else s.encode())

    return _tuple(_opt(m, "clock", list), _opt(m, "rand", list),
                  _map(m.get("fs", {}), val=blob), _map(m.get("net", {}), val=blob))


class _Rebuild:
    """Construct a parse document or linked module solely from the wire model."""

    def __init__(self, model, linked, order=()):
        self.model, self.linked = model, linked
        self.types, self.index = [], {}
        for tree in order:
            self.intern(tree)
        # Guest pool allocation order differs from the binary's pooled layout.
        for kind in ("unit", "bool", "i64", "bytes", "str"):
            self.intern((kind,))
        for tree in model.pool:
            self.intern(tree)

    def intern(self, tree):
        if tree not in self.index:
            kind, *children = tree
            entries = [self.intern(t) for t in children]
            self.index[tree] = len(self.types)
            self.types.append(_tuple(bf.TYPES[kind], entries))
        return self.index[tree]

    def ty(self, value):
        return self.intern(bf.type_tree(value, self.model.pool))

    def instruction(self, name, ins, regs, operand):
        dest, op, *args = ins
        opcode, fmt = bf.OPS[op]
        number, types, string, blob, operands = 0, [], "", b"", []
        kind, alias, target = int(op == "call_self"), "", b""
        for i, field in enumerate(fmt):
            if field == "*":
                operands.extend(operand(x) for x in args[i:])
                break
            x = args[i]
            if field == "o":
                operands.append(operand(x))
            elif field == "t":
                types.append(self.ty(x))
            elif field == "n":
                number = x
            elif field == "s":
                string = x
            elif field == "h":
                blob = bf.raw_hex(x)
            elif field == "c":
                ref = x[1:]
                if x.startswith("#"):
                    target = bf.raw_hex(ref)
                elif ref == "self" or (self.linked and ref == name):
                    kind = 1
                elif not self.linked:
                    kind, alias = 3, ref
                elif ref in self.model.groups[name]:
                    kind, number = 2, self.model.groups[name].index(ref)
                else:
                    target = self.model.ids[ref]
            else:
                raise ValueError(f"unsupported instruction field {field!r}")
        first, second = (types + [0, 0])[:2]
        return _tuple(regs[dest], opcode, number, first, second, string,
                      _bytes(blob), kind, alias, _bytes(target), operands)

    def region(self, name, region):
        regs = register_map(region)
        if not self.linked:
            regs = {k: k for k in regs}

        def operand(x):
            return _operand(x, regs)

        return [_tuple([self.ty(t) for t in b.get("p", [])], b.get("loop", False),
                       _opt(b, "inv", operand), _opt(b, "dec", operand),
                       [self.instruction(name, i, regs, operand) for i in b["i"]],
                       _term(b["t"], operand)) for b in region["b"]]

    def node(self, name):
        d = self.model.nodes[name]
        group = self.model.groups[name] if self.linked else []
        ident = self.model.ids[name] if self.linked else b""
        return _tuple(_bytes(ident), _some(name), ("fn", "test").index(d["k"]),
                      [self.ty(t) for t in d.get("in", [])], self.ty(d["out"]),
                      sum(1 << bf.EFFECTS.index(e) for e in d.get("eff", [])),
                      [_bytes(self.model.ids[n]) for n in group],
                      *(_opt(d, key, lambda r: self.region(name, r)) for key in bf.REGIONS),
                      _mocks(d.get("mocks", {})))

    def result(self):
        model = self.model
        nodes = {model.ids[name]: self.node(name) for name in model.nodes}
        header = (model.root["name"], self.types)
        if self.linked:
            return _some(_tuple(*header, _map(nodes, key=_bytes), _map(model.aliases, val=_bytes), []))
        return _some(_tuple(*header, list(nodes.values()), _map(model.root.get("aliases", {}))))


def _expected(source, encoded: Optional[bytes]):
    if encoded is None:
        model, rows = bf.reconstruct(source)
    else:
        # This also checks every length, pool, instruction, digest and trailing byte.
        model, rows = bf.verify(source, encoded)
    bf.require(not model.partial, "partial modules outside preservation profile")
    bf.require(bool(model.nodes), "empty module outside preservation profile")
    return (model, _Rebuild(model, False).result(), _Rebuild(model, True).result(),
            _some(model.program_id), rows)


def canonicalize(source: bytes) -> tuple[dict, dict, dict, bytes]:
    """Independent expected values for witnesses. Never used as build outputs."""
    _, parsed, linked, checked, rows = _expected(source, None)
    return parsed, linked, checked, b"".join(piece for _, piece in rows)


def recover(source: bytes, decoded: bytes) -> dict:
    """The linked module in `decoded`, with its types numbered as `source` numbers them.

    An inspected binary always has a type_pool, in the binary's order. A source
    without one numbers types as they first appear. Both must use the same types.
    """
    tables = []
    for wire in (source, decoded):
        rebuilt = _Rebuild(bf.reconstruct(wire)[0], True)
        rebuilt.result()
        tables.append(rebuilt.index)
    bf.require(tables[0].keys() == tables[1].keys(), "decoded module uses other types")
    return _Rebuild(bf.reconstruct(decoded)[0], True, list(tables[0])).result()


def _compare(actual, expected, path):
    # JSON equality in Python otherwise confuses 0/1 with false/true.
    if type(actual) is not type(expected):
        raise ValueError(f"{path}: expected {type(expected).__name__}")
    if isinstance(expected, dict):
        if actual.keys() != expected.keys():
            raise ValueError(f"{path}: unexpected fields")
        for key, value in expected.items():
            _compare(actual[key], value, f"{path}.{key}")
    elif isinstance(expected, list):
        if len(actual) != len(expected):
            raise ValueError(f"{path}: expected {len(expected)} entries")
        for i, value in enumerate(expected):
            _compare(actual[i], value, f"{path}[{i}]")
    elif actual != expected:
        raise ValueError(f"{path}: expected {expected!r}, found {actual!r}")


def validate(source: bytes, parsed: dict, linked: dict, checked: dict, encoded: bytes) -> dict:
    """Reject on the first discrepancy between any guest result and the source."""
    bf.require(type(encoded) is bytes, "missing binary")
    model, doc, mod, identity, rows = _expected(source, encoded)
    _compare(parsed, doc, "wire.parse_document")
    _compare(linked, mod, "hash.integrate_wire_doc")
    _compare(checked, identity, "check.check_module")
    regions = [d[r] for d in model.nodes.values() for r in bf.REGIONS if r in d]
    regs = [register_map(r) for r in regions]
    return {
        "program_id": model.program_id, "nodes": len(model.nodes),
        "aliases": len(model.aliases), "regions": len(regions),
        "blocks": sum(len(r["b"]) for r in regions),
        "instructions": sum(len(m) for m in regs),
        "renamed_registers": sum(k != v for m in regs for k, v in m.items()),
        "checked_byte_spans": len(rows), "checked_bytes": len(encoded),
        "wire.parse_document": "exact document",
        "hash.integrate_wire_doc": "exact linked module",
        "check.check_module": "success and program identity",
        "bf.encode_module": "exact bytes",
    }
