"""Independent equations for the guarded VM region state machine.

Each cut has a fixed live interface. Between cuts project all typed SSA
operations and every edge. Check universal transition and observation
equations against a separately written instruction and control specification.
Shared pure operations include vm.invoke_fn. They are not proven here.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require
from self_proof_dispatch import NODE, TYPES, replay
from self_proof_guarded import IMAGE, PROGRAM
from self_proof_invoke import ARENA, MODULE, state
from self_proof_widths import check_report

NAME = "vm.eval_region"
PIN = "2ad7d48745ec107f3bdee4ad60cf112aacce8f8d0ab9b63b7e93fa33cb82891f"
INVOKE = "vm.invoke_fn"
ID = "9fe7dc3dfe8767a7d82cf03380b76b1b7e17dfbd928071be2e77a73a8d3b32f9"

# Function inputs are immutable. Each interface starts with all block
# parameters, then the following dominating registers in the stated order.
BLOCK = (2, 14, 15, 16, 18, 20, 24)
INS = BLOCK + (25, 26, 27, 28)
SAVE = INS + (42,)
TERM = (2, 14, 16, 20, 24, 28)
CUT = {
    0: ("start", 0, ()), 1: ("seed", 3, (0, 2)), 4: ("fetch", 7, (2,)),
    7: ("tick", 5, BLOCK + (25, 26)), 13: ("decode", 0, INS + (36, 37)),
    14: ("save", 3, SAVE), 147: ("keys", 3, SAVE + (37, 53, 54, 621, 622)),
    163: ("member", 3, SAVE + (37, 48, 52, 54, 641, 663, 664)),
    156: ("call", 2, SAVE + (37, 52, 54)),
    8: ("invariant", 0, BLOCK + (28, 29, 30)),
    197: ("measure", 1, BLOCK + (28, 30)),
    200: ("finish", 2, TERM + (30,)),
    213: ("term", 0, TERM + (829, 853, 854)),
    222: ("payload", 3, (2, 14, 20, 28, 829, 853, 854, 904, 905, 907, 908)),
    233: ("jump", 7, (2, 20)),
}
LOOPS = {1: 6, 4: 20, 7: 31, 147: 627, 163: 669, 222: 915}
ARITY = {name: n + len(regs) for name, n, regs in CUT.values()}


def expr(v):
    if isinstance(v, tuple):
        return v
    if type(v) in (int, bool) or v is None:
        return (json.dumps(v), ())
    raise ValueError(v)


def op(tag, *args):
    return tag, tuple(map(expr, args))


def text(s):
    return op("text:" + s)


def field(x, i):
    return op("field:" + str(i), x)


def inj(i, x):
    return op("sum:" + str(i), x)


def jump(label, *xs):
    require(len(xs) == ARITY[label], (label, len(xs)))
    return "goto", label, tuple(map(expr, xs))


def ret(x):
    return "return", expr(x)


def branch(c, yes, no):
    return "if", expr(c), yes, no


def case(v, left, right):
    return "match", expr(v), left, right


def item(x):
    return op("payload", x)


def fail(s):
    return ret(inj(0, text(s)))


def local(i):
    return op("slot:" + str(i))


INPUTS = tuple(op("arg:" + str(i)) for i in range(8))
FUEL = fail("E_RESOURCE: step fuel exhausted")
OPS = set("""list_len ge le lt gt eq ne not or and sel wadd wsub wmul list_push map_put map_get
bit_and bit_or bit_xor shl shr ushr tup str_len bytes_len str_concat bytes_concat str_slice
bytes_slice byte_at str_to_bytes bytes_to_str list_get list_set map_len""".split())


def extract(fn, aliases):
    """Unfold acyclic paths, keeping all loop headers and joins explicit."""
    blocks = fn["body"]["b"]
    visited, used = set(), set()

    def walk(bi, args, regs, active, start=False):
        b = blocks[bi]
        require(len(args) == len(b["p"]), bi)
        if bi in CUT and not start:
            name, n, live = CUT[bi]
            require(len(args) == n, bi)
            return jump(name, *args, *(regs[r] for r in live))
        require(bi not in active, ("uncut cycle", bi))
        visited.add(bi)
        env = dict(regs)

        def value(a):
            if type(a) is not str:
                return expr(a)
            return {"$": INPUTS, "^": args, "%": env}[a[0]][int(a[1:])]

        def lower(code, operands):
            if code == "call":
                callee = aliases[operands[0]]
                used.add(callee)
                return op(callee, *map(value, operands[1:]))
            if code == "proj":
                return field(value(operands[1]), operands[0])
            if code == "inj":
                return inj(operands[0], value(operands[2]))
            if code == "const_str":
                return text(operands[0])
            if code == "const_bytes":
                return op("hex:" + operands[0])
            if code in ("list_new", "map_new"):
                return op(code)
            if code == "list_of":
                return op(code, *map(value, operands[1:]))
            if code == "copy":
                return value(operands[0])
            require(code in OPS, code)
            return op(code, *map(value, operands))

        for r, code, *operands in b["i"]:
            require(r not in env, r)
            env[r] = lower(code, operands)

        def edge(e, prefix=()):
            return walk(e[0], (*prefix, *map(value, e[1:])), env, active | {bi})

        code, x, *rest = b["t"]
        if code == "ret":
            return ret(value(x))
        if code == "jmp":
            return edge(x)
        if code == "br":
            return branch(value(x), edge(rest[0]), edge(rest[1]))
        require(code == "match", code)
        (left, right), = rest
        payload = (item(value(x)),)
        return case(value(x), edge(left, payload), edge(right, payload))

    require(set(fn["body"]) == {"b"} and len(blocks) == 234 and len(fn["in"]) == 8,
            "changed evaluator shape")
    # The guest certifies termination separately. Retain its exact called
    # function measure and the slot through which every local rank flows.
    rank = dict(b=[dict(p=[], i=[[0, "lt", "$0", 0], [1, "sel", "%0", 0, "$0"]], t=["ret", "%1"])])
    require(json.dumps(fn["dec"], sort_keys=True) == json.dumps(rank, sort_keys=True),
            "different mutual fuel measure")
    for i, b in enumerate(blocks):
        keys = {"p", "i", "t"}
        if i in LOOPS:
            keys.update(("loop", "dec"))
            slot = len(b["p"]) - 1
            require(b["loop"] is True and b["dec"] == f"%{LOOPS[i]}"
                    and b["i"][slot] == [LOOPS[i], "copy", f"^{slot}"], ("changed loop measure", i))
        require(b.keys() == keys, i)
    trees = {}
    for bi, (name, n, live) in CUT.items():
        regs = {r: local(i+n) for i, r in enumerate(live)}
        trees[name] = walk(bi, tuple(map(local, range(n))), regs, set(), True)
    require(visited == set(range(len(blocks))), "missing evaluation paths")
    return trees, used


def inc(i):
    return op("wadd", i, 1)


def sub(x, y):
    return op("wsub", x, y)


def word(xs, i):
    return op("sha256.word_u", xs, i)


def val(heap, i):
    return op("vm.val_u", heap, i)


def heap_of(s):
    return field(s, 0)


def replace(s, h):
    return op("vm.set_arena", s, h)


def split(v, success):
    return case(v, ret(inj(0, item(v))), success(item(v)))


def from_state(state, overrides):
    return op("tup", *(overrides.get(i, field(state, i)) for i in range(11)))


def span(label):
    return tuple(map(local, range(ARITY[label])))


def dispatch():
    """Required instruction results, including all errors and mock updates."""
    fuel, module, node, _, args, caller, variant, _ = INPUTS
    *context, s, left = span("decode")
    slots, instructions, j, regs = context[3], context[7], context[9], context[10]
    ins = op("ir.inst_u", instructions, j)
    dst, code, tag, literal, data, kind, target, ops = (field(ins, i) for i in (0, 1, 2, 5, 6, 7, 9, 10))
    read = op("vm.read_ops", ops, args, caller, slots, regs, heap_of(s))
    ids, heap = field(read, 0), field(read, 1)
    state = replace(s, heap)
    mocks = field(state, 7)
    ctx = (*context, dst)

    def save(v, st=state):
        return jump("save", v, st, left, *ctx)

    def alloc(pair):
        return save(field(pair, 0), replace(state, field(pair, 1)))

    def wrap(result, arm):
        return alloc(op("vm.alloc_sum", field(result, 1), arm, field(result, 0)))

    def allocate(ty, x):
        return alloc(op("vm.alloc_" + ty, heap, x))

    def option(result, ty=None):
        absent = alloc(op("vm.alloc_sum", heap, 0, 0))
        present = (wrap(op("vm.alloc_" + ty, heap, item(result)), 1) if ty
                   else alloc(op("vm.alloc_sum", heap, 1, item(result))))
        return case(result, absent, present)

    a, b, c = (word(ids, i) for i in range(3))
    x, y, z = (val(heap, v) for v in (a, b, c))
    xn, yn, zn = (field(v, 1) for v in (x, y, z))
    xs, ys = field(x, 2), field(y, 2)
    xb, yb = field(x, 3), field(y, 3)
    xl, xm = field(x, 4), field(x, 5)
    nz, nz2 = op("ne", xn, 0), op("ne", yn, 0)
    arms = {1: allocate("str", literal), 2: allocate("bytes", data), 3: save(a)}
    for k, name in enumerate(("add", "sub", "mul", "div", "mod", "neg"), 16):
        operands = [xn] if k == 21 else [xn, yn]
        arms[k] = split(op("vm.checked_" + name, *operands), lambda v: allocate("i64", v))
    for k, name in enumerate(("wadd", "wsub", "wmul", "bit_and", "bit_or", "bit_xor", "shl", "shr", "ushr"), 22):
        arms[k] = allocate("i64", op(name, xn, op("bit_and", yn, 63) if k >= 28 else yn))
    cmp = op("vm.val_cmp", heap, a, b)
    for k, test in enumerate((op("eq", cmp, 0), op("ne", cmp, 0), op("lt", xn, yn), op("le", xn, yn),
                              op("gt", xn, yn), op("ge", xn, yn), op("not", nz),
                              op("and", nz, nz2), op("or", nz, nz2)), 32):
        arms[k] = save(op("sel", test, 2, 1))
    arms[41] = save(op("sel", nz, b, c))
    tuple_value = op("tup", 5, 0, text(""), op("hex:"), ids, op("list_new"))
    arms[48] = branch(op("eq", op("list_len", ids), 0), save(0), allocate("val", tuple_value))
    arms[49] = save(word(xl, tag))
    arms[50] = alloc(op("vm.alloc_sum", heap, tag, a))
    arms[64] = allocate("i64", op("str_len", xs))
    arms[65] = allocate("i64", op("bytes_len", xb))
    arms[66] = allocate("str", op("str_concat", xs, ys))
    arms[67] = allocate("bytes", op("bytes_concat", xb, yb))
    arms[68] = option(op("str_slice", xs, yn, zn), "str")
    arms[69] = option(op("bytes_slice", xb, yn, zn), "bytes")
    arms[70] = option(op("byte_at", xb, yn), "i64")
    arms[71] = allocate("bytes", op("str_to_bytes", xs))
    arms[72] = option(op("bytes_to_str", xb), "str")
    arms[80] = allocate("list", op("list_new"))
    arms[81] = allocate("list", ids)
    arms[82] = allocate("i64", op("list_len", xl))
    arms[83] = allocate("list", op("list_push", xl, b))
    arms[84] = option(op("list_get", xl, yn))
    arms[85] = option(op("list_set", xl, yn, c), "list")
    arms[86] = allocate("map", op("list_new"))
    arms[87] = allocate("i64", op("list_len", xm))
    arms[88] = option(op("vm.map_get_vid", heap, xm, b))
    arms[89] = allocate("map", op("vm.map_put_vid", heap, xm, b, c))
    arms[90] = allocate("map", op("vm.map_del_vid", heap, xm, b))
    n = op("list_len", xm)
    arms[91] = jump("keys", 0, op("list_new"), n, *ctx, left, heap, state, xm, n)
    group, table = field(node, 6), field(module, 2)
    by_slot = op("map_get", table, op("ir.bytes_u", group, tag))
    by_id = op("map_get", table, target)
    n = op("list_len", group)

    def call(callee):
        return jump("call", callee, True, *ctx, left, ids, state)

    named = case(by_id, fail("E_NAME: missing callee node"),
                 jump("member", 0, op("eq", target, field(node, 0)), n, *ctx, left, target, ids, state, group, item(by_id), n))
    member = case(by_slot, fail("E_NAME: missing SCC callee"), call(item(by_slot)))
    arms[96] = branch(op("gt", left, 0), branch(op("eq", kind, 1), call(node),
                      branch(op("eq", kind, 2), member, named)), FUEL)
    out = op("str_concat", field(state, 5), op("str_concat", op("vm.val_display", heap, a), text("\n")))
    arms[112] = branch(field(state, 6), save(0, from_state(state, {0: heap, 5: out})),
                       fail("E_CAPABILITY: capability 'io.out' not granted"))
    for k, name in enumerate(("clock", "rand"), 113):
        source = field(mocks, k-113)
        values = item(source)
        size = op("list_len", values)
        pos = field(state, k-105)
        i = op("sel", op("ge", pos, size), sub(size, 1), pos)
        v = op("vm.alloc_i64", heap, op("sel", op("eq", size, 0), 0, word(values, i)))
        after = from_state(state, {0: field(v, 1), 8: op("wadd", field(state, 8), int(k == 113)),
                                   9: op("wadd", field(state, 9), int(k == 114))})
        arms[k] = case(source, fail(f"E_CAPABILITY: capability '{name}' not mocked"), save(field(v, 0), after))
    files, net = field(mocks, 2), field(mocks, 3)
    arms[115] = branch(op("gt", op("map_len", files), 0), option(op("map_get", files, xs), "bytes"),
                       fail("E_CAPABILITY: capability 'fs.read' not mocked"))
    reply = op("map_get", net, xs)
    missing = wrap(op("vm.alloc_str", heap, op("str_concat", text("unmocked endpoint "), xs)), 0)
    arms[116] = branch(op("gt", op("map_len", net), 0),
                       case(reply, missing, wrap(op("vm.alloc_bytes", heap, item(reply)), 1)),
                       fail("E_CAPABILITY: capability 'net' not mocked"))
    change = op("vm.fs_change", files, code, xs, ys, yb, op("ne", zn, 0))
    updated = op("tup", field(mocks, 0), field(mocks, 1), field(item(change), 0), net)
    res = op("vm.alloc_sum", heap, 1, op("sel", field(item(change), 1), 2, 1))
    success = save(field(res, 0), from_state(state, {0: field(res, 1), 7: updated}))
    arms[117] = branch(op("gt", op("map_len", files), 0),
                       case(change, wrap(op("vm.alloc_str", heap, item(change)), 0), success),
                       fail("E_CAPABILITY: capability 'fs.write' not mocked"))
    arms[120] = branch(nz, save(0), fail("E_TEST_ASSERT: test assertion evaluated to false"))
    default = fail("E_HOLE_REACHED: execution reached unfilled typed hole")
    for k in reversed(sorted(arms)):
        condition = op("and", op("ge", code, 117), op("le", code, 119)) if k == 117 else op("eq", code, k)
        default = branch(condition, arms[k], default)
    return default


def required():
    """From initialization to first return, including latches and nested scans."""
    fuel, module, node, code, args, caller, variant, initial = INPUTS
    spec = {"decode": dispatch()}
    n = op("list_len", code)
    dom = field(op("check.compute_dominators", code), 1)
    spec["start"] = jump("seed", 0, op("list_new"), n, n, dom)
    i, history, _, size, dom = span("seed")
    spec["seed"] = branch(op("ge", i, size),
        jump("fetch", 0, -1, op("list_new"), op("map_new"), history, initial, fuel, dom),
        jump("seed", inc(i), op("list_push", history, inj(0, None)), sub(size, inc(i)), size, dom))
    pc, prev, slots, regs, ranks, state, current, dom = span("fetch")
    block = op("ir.block_u", code, pc)
    ins = field(block, 4)
    n = op("list_len", ins)
    spec["fetch"] = branch(op("le", current, 0), FUEL,
        jump("tick", 0, regs, state, current, n, dom, pc, prev, slots, ranks, current, block, ins, n))
    j, regs, state, left, _, *ctx = span("tick")
    n = ctx[-1]
    spec["tick"] = branch(op("ge", j, n), jump("invariant", *ctx[:7], regs, state, left),
        split(op("vm.tick", state), lambda st: branch(op("lt", sub(left, 1), 0), FUEL,
              jump("decode", *ctx, j, regs, st, sub(left, 1)))))
    result, state, left, *ctx = span("save")
    n, j, regs, dst = ctx[-4:]
    spec["save"] = jump("tick", inc(j), op("map_put", regs, dst, result), state, left, sub(n, inc(j)), *ctx[:-3])
    i, acc, _, *ctx = span("keys")
    left, heap, state, pairs, n = ctx[-5:]
    v = op("vm.alloc_list", heap, acc)
    spec["keys"] = branch(op("ge", i, n),
        jump("save", field(v, 0), replace(state, field(v, 1)), left, *ctx[:-5]),
        jump("keys", inc(i), op("list_push", acc, field(op("ir.op_u", pairs, i), 0)), sub(n, inc(i)), *ctx))
    i, seen, _, *ctx = span("member")
    left, target, ids, state, group, callee, n = ctx[-7:]
    spec["member"] = branch(op("ge", i, n), jump("call", callee, seen, *ctx[:-7], left, ids, state),
        jump("member", inc(i), op("or", seen, op("eq", target, op("ir.bytes_u", group, i))), sub(n, inc(i)), *ctx))
    callee, recursive, *ctx = span("call")
    left, ids, state = ctx[-3:]
    rank = lambda i: op("sel", op("lt", i, 0), 0, i)
    result = op(INVOKE, left, module, callee, ids, op("sel", recursive, variant, inj(0, None)), state)
    spec["call"] = branch(op("lt", rank(left), rank(fuel)),
        split(result, lambda r: jump("save", field(r, 0), field(r, 2), field(r, 1), *ctx[:-3])), FUEL)

    def read(test, st):
        return op("vm.read_op", test, args, caller, slots, regs, heap_of(st))

    def number(value):
        return field(val(field(value, 1), field(value, 0)), 1)

    *ctx, regs, state, left = span("invariant")
    dom, pc, prev, slots, ranks, current, block = ctx
    inv = field(block, 2)
    v = read(item(inv), state)
    spec["invariant"] = case(inv, jump("measure", state, *ctx, regs, left),
        branch(op("ne", number(v), 0), jump("measure", replace(state, field(v, 1)), *ctx, regs, left),
               fail("E_LOOP_INVARIANT: loop invariant failed")))
    state, dom, pc, prev, slots, ranks, current, block, regs, left = span("measure")
    def finish(rs, st):
        return jump("finish", rs, st, dom, pc, slots, current, block, regs, left)
    old = op("vm.opt_i64_u", ranks, pc)
    dec = field(block, 3)
    v = read(item(dec), state)
    now = number(v)
    updated = finish(op("vm.set_opt_i64_u", ranks, pc, inj(1, now)), replace(state, field(v, 1)))
    back = op("and", op("ge", prev, 0), op("ir.bool_u", op("check.boollist_u", dom, prev), pc))
    valid = branch(op("lt", now, 0), fail("E_DEC_NEGATIVE: loop variant became negative"),
                   case(old, updated, branch(op("lt", now, item(old)), updated,
                        fail("E_DEC_NOT_DECREASING: loop variant did not decrease"))))
    bypass = finish(ranks, state)
    spec["measure"] = branch(field(block, 1), case(dec, bypass, branch(back, valid, updated)), bypass)
    ranks, state, *ctx = span("finish")
    left = sub(ctx[-1], 1)
    spec["finish"] = split(op("vm.tick", state), lambda st:
        branch(op("lt", left, 0), FUEL, jump("term", *ctx[:-1], ranks, st, left)))
    dom, pc, slots, current, block, regs, ranks, state, left = span("term")
    term = field(block, 5)
    tag, operand, edges, message = (field(term, i) for i in range(4))
    tested = read(operand, state)
    heap = field(tested, 1)
    value = val(heap, field(tested, 0))

    def transfer(i, arena, payload=None):
        edge = op("ir.brt_u", edges, i)
        values = op("vm.read_ops", field(edge, 1), args, caller, slots, regs, arena)
        params, updated = field(values, 0), field(values, 1)
        if payload is None:
            return jump("jump", field(edge, 0), pc, params, regs, ranks, replace(state, updated), left, dom, current)
        n = op("list_len", params)
        return jump("payload", 0, op("list_of", payload), n, dom, pc, current, regs, ranks, state,
                    left, params, n, field(edge, 0), updated)

    alt = op("sel", op("ne", field(value, 1), 0), 0, 1)
    spec["term"] = branch(op("eq", tag, 0),
        ret(inj(1, op("tup", field(tested, 0), left, replace(state, heap)))),
        branch(op("eq", tag, 1), transfer(0, heap_of(state)),
        branch(op("eq", tag, 2), transfer(alt, heap),
        branch(op("eq", tag, 3), transfer(field(value, 1), heap, word(field(value, 4), 0)),
               ret(inj(0, op("str_concat", text("E_TRAP: "), message)))))))
    i, acc, _, *ctx = span("payload")
    dom, pc, current, regs, ranks, state, left, params, n, target, heap = ctx
    spec["payload"] = branch(op("ge", i, n),
        jump("jump", target, pc, acc, regs, ranks, replace(state, heap), left, dom, current),
        jump("payload", inc(i), op("list_push", acc, word(params, i)), sub(n, inc(i)), *ctx))
    *ctx, current = span("jump")
    left = ctx[6]
    spec["jump"] = branch(op("and", op("ge", left, 0), op("lt", left, current)), jump("fetch", *ctx), FUEL)
    require(spec.keys() == ARITY.keys(), "unaccounted evaluator phase")
    return spec


SEMANTICS = """
set_option autoImplicit false
set_option maxRecDepth 12000
set_option maxHeartbeats 3000000
set_option linter.unusedVariables false
-- A common carrier can be the disjoint union of typed VM values. This
-- theorem does not assume a particular implementation of any primitive.
variable {V : Type}
structure Operations (V : Type) where
  apply : String → List V → V
  truth : V → Bool
  right : V → Bool

abbrev Frame (V : Type) := String × List V
abbrev Result (V : Type) := Sum V (Frame V)
abbrev Transition (V : Type) := Frame V → Result V

def observe (step : Transition V) : Nat → Frame V → Option V
  | 0, _ => none
  | n+1, state =>
    match step state with
    | .inl result => some result
    | .inr next => observe step n next
"""


def render(tree):
    """Let-bind repeated pure terms. The two transition systems are emitted independently."""
    terms, lines = {}, []

    def term(e):
        if e not in terms:
            tag, args = e
            if tag.startswith("slot:"):
                value = f"s[{int(tag[5:])}]?.getD (g 0)"
            elif tag.startswith("arg:"):
                value = "g " + str(int(tag[4:]))
            else:
                args = ", ".join(map(term, args))
                value = f"o.apply {json.dumps(tag)} [{args}]"
            terms[e] = "v" + str(len(terms))
            lines.append(f"  let {terms[e]} := {value}")
        return terms[e]

    def action(node):
        kind, key, *tail = node
        if kind == "return":
            return f"(.inl {term(key)})"
        if kind == "goto":
            return f'(.inr ("{key}", [{", ".join(map(term, tail[0]))}]))'
        require(kind in ("if", "match"), kind)
        test = "truth" if kind == "if" else "right"
        yes, no = tail if kind == "if" else tail[::-1]
        return f"(if o.{test} {term(key)} then {action(yes)} else {action(no)})"

    result = action(tree)
    return "\n".join(lines) + "\n  " + result


def phase_controls(fn, aliases, expected):
    # In-memory substitutions test the projector, independently of the
    # runnable wrong-result clones. Change a live expression at every cut.
    changes = {
        "seed": (7, 1, "gt"), "fetch": (21, 1, "lt"), "tick": (32, 1, "gt"),
        "decode": (55, 3, -1), "save": (60, 3, -1), "keys": (635, 2, 1),
        "member": (674, 1, "and"), "call": (649, 2, False), "invariant": (823, 1, "eq"),
        "measure": (849, 1, "le"), "finish": (855, 1, "le"), "term": (863, 3, 1),
        "payload": (919, 4, 0), "jump": (977, 1, "le"),
    }
    require(changes.keys() | {"start"} == ARITY.keys(), "lost transition control")
    for label in ARITY:
        fault = deepcopy(fn)
        blocks = fault["body"]["b"]
        if label == "start":
            blocks[0]["t"][1][1] = 1
        else:
            reg, pos, value = changes[label]
            ins, = [i for b in blocks for i in b["i"] if i[0] == reg]
            ins[pos] = value
        changed, _ = extract(fault, aliases)
        require({k for k in ARITY if expected[k] != changed[k]} == {label}
                and render(expected[label]) != render(changed[label]), ("unobserved VM fault", label))
        if label == "start":
            bad_seed = changed[label]
    return bad_seed


def kernel_test(folder, observed, expected, bad_seed):
    lines = [SEMANTICS]
    claims = {"sameTransition", "sameResult", "terminatingResult"}
    args = "(o : Operations V) (g : Nat → V)"
    for name in ARITY:
        for prefix, table in (("actual", observed), ("spec", expected)):
            lines.append(f"def {prefix}_{name} {args} (s : List V) : Result V :=\n{render(table[name])}")
        label = "equation_" + name
        claims.add(label)
        lines.append(f"theorem {label} {args} (s : List V) : actual_{name} o g s = spec_{name} o g s := by rfl")
    lines.append(f"""def badSeed {args} (s : List V) : Result V :=
{render(bad_seed)}
theorem wrongSeed :
    let ops : Operations String := ⟨fun name _ => name, fun _ => false, fun _ => false⟩
    badSeed ops (fun _ => "") [] ≠ spec_start ops (fun _ => "") [] := by decide
""")
    claims.add("wrongSeed")
    for prefix in ("actual", "spec"):
        lines.append(f"def {prefix} {args} (f : Frame V) : Result V :=")
        for name in ARITY:
            lines.append(f'  if f.1 == "{name}" then {prefix}_{name} o g f.2 else')
        lines.append("  .inr f")
    rewrites = ", ".join("equation_" + name for name in ARITY)
    lines.append(f"""theorem sameTransition {args} : actual o g = spec o g := by
  funext f
  unfold actual spec
  simp only [{rewrites}]

-- The observation index counts projected transitions, not physical steps
-- or an externally imposed execution budget. No fixed cutoff is assumed.
theorem sameResult {args} (n : Nat) :
    observe (actual o g) n ("start",[]) = observe (spec o g) n ("start",[]) := by
  rw [sameTransition]

theorem terminatingResult {args} (r : V) :
    (∃ n, observe (actual o g) n ("start",[]) = some r) ↔
    (∃ n, observe (spec o g) n ("start",[]) = some r) := by
  rw [sameTransition]
""")
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(folder, "Region", lines, claims, "all_evaluator_observations_under_shared_pure_operations_and_calls")


def block(tag=0, value="1 1", branches=(), opcode=None, operands=(), check=False):
    edges = "".join(f' (tup {i} (list_new Pair))' for i in branches)
    xs = "".join(f" (tup {p})" for p in operands)
    inst = "" if opcode is None else f' (tup 0 {opcode} 0 0 0 "" b"" 0 "" b"02" (list Pair{xs}))'
    inv = "(some O<Pair> (tup 1 0))" if check else "(none O<Pair>)"
    return (f'(tup (list_new I) false {inv} (none O<Pair>) (list Inst{inst}) '
            f'(tup {tag} (tup {value}) (list Br{edges}) "stop"))')


def example(*blocks, vid=2, steps=1, fuel=9, error=None, payload=False):
    def vm(n):
        s = state(0, n)
        if payload:
            extra = '(tup 6 1 "" b"" (list I 2) (list_new Pair))'
            s = s.replace(ARENA, ARENA[:-1] + " " + extra + ")")
        return s

    args = "(list I 3)" if payload else "(list_new I)"
    bs = " ".join(blocks)
    inputs = f"{fuel} {MODULE} {NODE} (list Block {bs}) {args} 0 (none O<I>) {vm(0)}"
    want = (f'(err Result "{error}")' if error else f'(ok Result (tup {vid} {fuel-steps} {vm(steps)}))')
    return inputs, want


CASES = {
    "direct": example(block()),
    "exhausted": example(block(), fuel=0, error="E_RESOURCE: step fuel exhausted"),
    "invariant": example(block(check=True), error="E_LOOP_INVARIANT: loop invariant failed"),
    "copied": example(block(0, "6 0", opcode=3, operands=["1 1"]), steps=2),
    "less": example(block(0, "6 0", opcode=34, operands=["1 0", "1 1"]), steps=2),
    "overflow": example(block(opcode=16, operands=["2 9223372036854775807", "2 1"]),
                        error="E_OVERFLOW: signed 64-bit overflow in 'add'"),
    "assertion": example(block(opcode=120, operands=["1 0"]), error="E_TEST_ASSERT: test assertion evaluated to false"),
    "jump": example(block(1, "0 0", [1]), block(), steps=2),
    "branch": example(block(2, "1 1", [1, 2]), block(), block(0, "1 0"), steps=2),
    "match": example(block(3, "3 0", [1, 2]), block(0, "0 0"), block(0, "5 0"), steps=2, payload=True),
    "trap": example(block(4), error="E_TRAP: stop"),
    "unknown": example(block(opcode=96), error="E_NAME: missing callee node"),
    "mock": example(block(opcode=113), error="E_CAPABILITY: capability 'clock' not mocked"),
}
FAULTS = {
    "direct": (868, 2, 0),
    "exhausted": (22, 2, "wrong fuel"),
    "invariant": (823, 1, "eq"),
    "copied": (60, 3, -1),
    "less": (284, 1, "gt"),
    "overflow": (73, 3, 15),
    "assertion": (811, 1, "eq"),
    "branch": (885, 3, 1),
    "match": (900, 4, 1),
    "trap": (909, 2, "wrong trap"),
    "unknown": (661, 2, "wrong callee"),
    "mock": (704, 2, "wrong mock"),
}


def fixture():
    lines = ["!bf2 vm", '!use "progress.bf" (@vm.eval_region @vm.invoke_fn)',
             TYPES, "type Result = (+ S (* I I State))"]
    for label, (args, expected) in CASES.items():
        lines.append(f"test {label}: (assert (== (@{NAME} {args}) {expected}))")
    return "\n".join(lines) + "\n"


def clone(fn, label):
    copied = deepcopy(fn)
    names = {NAME: "wrong." + label, INVOKE: "call." + label}
    copied["bind"] = names[fn["bind"]]
    for b in copied["body"]["b"]:
        for i in b["i"]:
            if i[1] == "call" and i[2].startswith("@") and i[2][1:] in names:
                i[2] = "@" + names[i[2][1:]]
    if fn["bind"] == NAME:
        reg, pos, val = FAULTS[label]
        ins, = [i for b in copied["body"]["b"] for i in b["i"] if i[0] == reg]
        require(ins[pos] != val, label)
        ins[pos] = val
    return copied


def selected(view):
    require(not view["partial"] and view["ir_version"] == 2, "partial evaluation evidence")
    rows = {f["bind"]: f for f in view["declarations"] if f.get("bind") in (NAME, INVOKE)}
    for name, pin, other, count in ((NAME, PIN, INVOKE, 1), (INVOKE, ID, NAME, 4)):
        fn = rows[name]
        targets = [ins[2] for b in fn["body"]["b"] for ins in b["i"]
                   if ins[1] == "call" and ins[2].startswith("@")]
        require(fn["k"] == "fn" and set(fn) == {"bind", "k", "eff", "in", "out", "body", "node_id", "dec"}
                and not fn["eff"] and fn["node_id"] == pin and view["aliases"][name] == "#" + pin
                and targets == ["@" + other] * count, name)
    return rows


def controls(run, guest, root, image, nodes, aliases, expected):
    wire = run("inspect", image, "--source")
    defs = [f for f in wire["declarations"] if f["k"] != "test"]
    tests = {f["bind"]: f for f in wire["declarations"] if f["k"] == "test"}
    group = [f for f in defs if f.get("bind") in (NAME, INVOKE)]
    require(len(group) == 2, "missing recursive group")
    for label in FAULTS:
        test = tests[label]
        call, = [i for b in test["body"]["b"] for i in b["i"] if i[1] == "call"]
        require(call[2] == "@" + NAME, label)
        call[2] = "@wrong." + label
        defs.extend([clone(f, label) for f in group] + [test])
    wire["declarations"] = defs
    src, raw = root / "wrong.json", root / "wrong.bf"
    src.write_text(json.dumps(wire, sort_keys=True, separators=(",", ":")) + "\n")
    built = run("self-build", src, raw, "--compiler", guest, "--cross-check")
    view = run("inspect", raw)
    require(built["success"] and built["cross_checked"] and built["compiler_sha256"] == digest(guest)
            and built["wire_sha256"] == digest(src) and built["sha256"] == digest(raw)
            and built["program_id"] == view["program_id"] and selected(view) == nodes, "changed evaluation controls")
    for label in FAULTS:
        for name in (NAME, INVOKE):
            wanted = clone(nodes[name], label)
            fn, = [f for f in view["declarations"] if f.get("bind") == wanted["bind"]]
            wanted["node_id"] = fn["node_id"]
            require(fn["node_id"] != nodes[name]["node_id"]
                    and json.dumps(fn, sort_keys=True) == json.dumps(wanted, sort_keys=True),
                    ("wrong VM mutation", label, name))
            if name == NAME:
                changed, _ = extract(fn, {**aliases, "@call." + label: INVOKE})
                require(changed != expected, ("mutant passed region equations", label))
    return check_report(run, raw, view["program_id"], dict.fromkeys(FAULTS, False))


def check_region(cli, guest, root, lean, guarded):
    require(len(CASES) == 13 and len(FAULTS) == 12 and FAULTS.keys() <= CASES.keys(), "lost VM cases")
    folder = root / "region"
    folder.mkdir(exist_ok=True)
    candidate = root / "guarded/progress.bf"
    files = [cli, guest, candidate, Path(__file__),
             *(Path(__file__).with_name(f"self_proof_{p}.py") for p in ("dispatch", "invoke", "widths"))]
    hashes = list(map(digest, files))
    proof = guarded["proved_functions"]
    require(guarded["strict"] == "proven" and guarded["candidate_sha256"] == hashes[2] == IMAGE
            and guarded["program_id"] == PROGRAM and guarded["proof_scope"]["compiler_sha256"] == hashes[1]
            and proof[NAME] == PIN and proof[INVOKE] == ID, "wrong guarded evaluator")

    def run(*args, fail=False):
        p = subprocess.run([cli, *args, "--json", "--full"], text=True, capture_output=True, timeout=90,
                           env=dict(os.environ, BAIFAI_COMPILER=str(guest), LEAN_NUM_THREADS="1"))
        require(p.returncode == int(fail), (args, p.stdout[:1000], p.stderr[:400]))
        doc = json.loads(p.stdout)
        require(not doc.get("omitted"), "incomplete VM reply")
        if args[0] == "run":
            require(doc["status"] == "complete" and not doc["diagnostics"], "incomplete VM tests")
        return doc

    view = run("inspect", candidate)
    require(view["program_id"] == PROGRAM, "wrong guarded program")
    nodes = selected(view)
    functions = {fn["bind"]: fn for fn in view["declarations"] if fn["k"] == "fn"}
    aliases = {"#" + fn["node_id"]: n for n, fn in functions.items()}
    aliases["@" + INVOKE] = INVOKE
    observed, deps = extract(nodes[NAME], aliases)
    require(len(deps) == 36 and all("#" + proof[n] == view["aliases"][n] == "#" + functions[n]["node_id"]
                                    and not functions[n]["eff"] and "pre" not in functions[n] for n in deps),
            "unproven evaluation dependencies")
    required_tree = required()
    require(observed == required_tree, "evaluator violates instruction or control equations")
    bad_seed = phase_controls(nodes[NAME], aliases, required_tree)
    src, raw = folder / "region.bfc", folder / "region.bf"
    src.write_text(fixture())
    built = run("assemble", src, raw, "--link", candidate)
    linked = run("inspect", raw)
    require(built["success"] and not built["diagnostics"] and built["guest"]["cross_checked"]
            and built["guest"]["compiler_sha256"] == digest(guest) and built["guest"]["sha256"] == digest(raw)
            and built["program_id"] == linked["program_id"] == built["guest"]["program_id"]
            and selected(linked) == nodes, "changed evaluator or dependencies")
    examples = check_report(run, raw, linked["program_id"], dict.fromkeys(CASES, True))
    wrong = controls(run, guest, folder, raw, nodes, aliases, required_tree)
    kernel = kernel_test(folder, observed, required_tree, bad_seed) if lean else None
    require(hashes == list(map(digest, files)), "evaluation inputs changed during replay")
    return dict(covered={NAME: PIN} if kernel else {}, program_id=PROGRAM, candidate_sha256=IMAGE, kernel=kernel,
                shared_calls={n: proof[n] for n in sorted(deps)}, interfaces=ARITY,
                blocks=len(nodes[NAME]["body"]["b"]), phase_refusals=sorted(ARITY),
                examples=examples["cases"], rejected_mutants=wrong["cases"], execution=examples,
                failed_controls=wrong, fixture_sha256=digest(src), harness_sha256=hashes[3],
                support_sha256={path.name: h for path, h in zip(files[4:], hashes[4:])},
                scope="projected_region_equations_under_shared_pure_operations_and_calls")
