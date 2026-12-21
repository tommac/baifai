#!/usr/bin/env python3
"""Independent source-level replay for the pinned, typechecked BAIFAI compiler.

Assumes sound static SSA/type checks, the pinned alias mapping, total semantics
of the listed VM primitives on typed values and sufficient host resources.
Checks control flow, arithmetic safety, ranking and callee closure from source.
Optionally re-encodes the proof section against a pinned guest executable.
Does not prove compiler correctness, runtime limits or tests.
Bounded-pass entries are rejected. No Rust code or external solver runs.
"""
import argparse
import graphlib
import hashlib
import json
from pathlib import Path
import struct
import sys

SOURCE = Path(__file__).resolve().parents[1] / "compiler/compiler.bf2.json"
SOURCE_SHA = "84546af4673d3ca2c5bc09d55eda73565f567afd689df4364dde3dc899ea2131"
PROGRAM_ID = "0b00e9c9f7e0a5e66421cf92c55b3639ec98bd43e016f1e76f985d7ecb2090bc"
# SHA-256 of sorted 'alias node_id\n' records for the 178 compiler functions.
BINDINGS_SHA = "ed37cf6c31a698f9a6dd82ff48f4d3f04a3d5ed057c9145e775aca5a73ba4b17"
GUEST_SHA = "00f5274bf577c4a8f103fcbfbf82d716da7ea973d1646eec6d0ce2e0aa572e7a"
RULE = "native-safe-cfg-v1"
TOTAL = frozenset("""
    const_str const_bytes copy wadd wsub wmul bit_and bit_or bit_xor shl shr ushr
    eq ne lt le gt ge not and or sel tup proj inj str_len bytes_len str_concat
    bytes_concat str_slice bytes_slice byte_at str_to_bytes bytes_to_str list_new
    list_of list_len list_push list_get list_set map_new map_len map_get map_put
    map_del map_keys
""".split())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def reachable(graph, start, blocked=()):
    seen = set()
    todo = [start]
    while todo:
        v = todo.pop()
        if v not in seen and v not in blocked:
            seen.add(v)
            todo.extend(graph[v])
    return seen


def edges(t):
    if t[0] == "ret":
        return []
    if t[0] == "br":
        return t[2:]
    if t[0] == "jmp":
        return t[1:]
    if t[0] == "match":
        return t[2]
    raise ValueError("unhandled terminator")


def slot(local, value):
    # Restrict to a header-local copy of a parameter. A bare ^N has a
    # different meaning in each block and cannot be reused on another edge.
    rhs = local.get(value, [])
    if len(rhs) == 2 and rhs[0] == "copy" and str(rhs[1]).startswith("^"):
        return int(rhs[1][1:])
    return None


def guard_at(header, xslot, value):
    """Evaluate just the known bits of a guard at a terminal digit."""
    known = {"^" + str(xslot): value}
    for reg, op, *args in header["i"]:
        vals = [known.get(a) if isinstance(a, str) else a for a in args]
        if op == "or" and any(v is True for v in vals):
            answer = True
        elif None in vals:
            continue
        elif op == "copy":
            answer = vals[0]
        elif op == "bit_and":
            answer = vals[0] & vals[1]
        elif op in ("shr", "ushr") and vals[1] == 7:
            answer = (vals[0] if op == "shr" else vals[0] % (1 << 64)) >> 7
        elif op == "eq":
            answer = vals[0] == vals[1]
        elif op == "ne":
            answer = vals[0] != vals[1]
        elif op == "le":
            answer = vals[0] <= vals[1]
        elif op == "or":
            answer = vals[0] or vals[1]
        elif op == "and":
            answer = vals[0] and vals[1]
        else:
            continue
        known["%" + str(reg)] = answer
    return known.get(header["t"][1])


def shrinking_digits(header, local, initial, back, rank):
    """Recognize a digit recurrence, establish a finite bound and prove exit."""
    if len(back) != 1:
        return None
    latch, args = back[0]
    for i, target in enumerate(args):
        if i == rank:
            continue
        # The new digit state must be computed at the header or its latch.
        rule = local.get(target, latch.get(target, []))
        if len(rule) != 3 or slot(local, rule[1]) != i:
            continue
        op, _, step = rule
        if op == "shr" and step == 7:
            # Arithmetic shift leaves just the sign after ten steps.
            limit, finals = 10, (-1, 0)
        elif op == "ushr" and step == 7:
            # All entry values must have at most 32 significant bits.
            masks = [src.get(a[i], []) for src, a in initial]
            if not all(len(m) == 3 and m[0] == "bit_and" and m[2] == 0xffffffff
                       for m in masks):
                continue
            limit, finals = 5, (0,)
        elif op == "div" and step == 10:
            # Truncation toward zero reduces |x| <= 2^63 to zero in 19 steps.
            limit, finals = 19, (0,)
        else:
            continue
        if not all(type(a[rank]) is int and a[rank] >= limit for _, a in initial):
            continue
        decisions = [guard_at(header, i, v) for v in finals]
        if all(v is True for v in decisions):
            return 2
        if all(v is False for v in decisions):
            return 3
    return None


def false_branch(blocks, dest):
    if dest == 0:
        return None, {}
    incoming = [(k, arm) for k, b in enumerate(blocks)
                for arm in edges(b["t"]) if arm[0] == dest]
    if len(incoming) != 1:
        return None, {}
    k, arm = incoming[0]
    b = blocks[k]
    t = b["t"]
    if t[0] != "br" or t[3] != arm:
        return None, {}
    defs = {"%" + str(r): rhs for r, *rhs in b["i"]}
    return k, defs


def safe_division(blocks, site, num, den):
    if not str(den).startswith("$"):
        return False
    a, overflow = false_branch(blocks, site)
    if a is None:
        return False
    b, zero = false_branch(blocks, a)
    if b is None:
        return False
    first = zero.get(blocks[b]["t"][1], [])
    second = overflow.get(blocks[a]["t"][1], [])
    if not str(num).startswith("$"):
        product = next((i[1:] for i in blocks[site]["i"] if "%" + str(i[0]) == num), [])
        if (len(product) != 3 or product[0] != "wmul" or product[2] != den
                or not str(product[1]).startswith("$")
                or first[:1] != ["or"] or second[:1] != ["or"]):
            return False
        num = product[1]
        first, second = zero.get(first[2], []), overflow.get(second[1], [])
    if first != ["eq", den, 0] or len(second) != 3 or second[0] != "and":
        return False
    lhs = overflow.get(second[1], [])
    return (len(lhs) == 3 and lhs[:2] == ["eq", num] and
            overflow.get(lhs[2]) == ["shl", 1, 63] and
            overflow.get(second[2]) == ["eq", den, -1])


def offset_entry(blocks, site, local, start, n, budget):
    diff = ["wsub", n, start]
    if local.get(budget) == diff and type(start) is int and start >= 0:
        return True
    if local.get(budget) == diff and str(start).startswith(("$", "%")):
        pred, d = false_branch(blocks, site)
        return pred is not None and d.get(blocks[pred]["t"][1]) == ["lt", start, 0]
    initial, fuel = local.get(start, []), local.get(budget, [])
    if any(len(e) != 4 or e[0] != "sel" or e[2] != 0 for e in (initial, fuel)):
        return False
    test = local.get(fuel[1], [])
    return (local.get(initial[1]) == ["lt", initial[3], 0]
            and len(test) == 3 and test[0] == "lt" and test[2] == 0
            and local.get(test[1]) == local.get(fuel[3]) == diff)


def even_length(blocks, src, bound):
    pred, local = false_branch(blocks, src)
    if pred is None:
        return False
    check = local.get(blocks[pred]["t"][1], [])
    return (len(check) == 3 and check[0] == "ne" and check[2] == 0 and
            local.get(check[1]) == ["bit_and", bound, 1])


def ranked(blocks, graph, defs, h, outside, entries, returns):
    header = blocks[h]
    term = header["t"]
    if not h or term[0] != "br" or not header.get("loop") or not entries:
        return False
    local = defs[h]
    dec = header.get("dec")
    rank = int(dec[1:]) if str(dec).startswith("^") else slot(local, dec)
    guard = local.get(term[1], [])
    if rank is None or len(guard) != 3 or not returns:
        return False
    op, idx, bound = guard
    if op in ("ge", "lt"):
        # A value defined strictly above the header remains invariant on
        # each dominated iteration. Check this by removing its definition.
        j = int(idx[1:]) if str(idx).startswith("^") else slot(local, idx)
        if j is None or j == rank:
            return False
        if type(bound) is not int and not str(bound).startswith("$"):
            if not any(bound in defs[b] and h not in reachable(graph, 0, {b})
                       for b in outside):
                return False
        for src, args in entries:
            start, budget = args[j], args[rank]
            if start == 0 and budget == bound:
                continue
            if (type(start) is int and start >= 0 and type(bound) is int
                    and budget == bound - start):
                continue
            site = next(k for k, d in enumerate(defs) if d is src)
            if not offset_entry(blocks, site, src, start, bound, budget):
                return False
        strides = set()
        for latch, args in returns:
            if str(idx).startswith("^") and latch is not local:
                site = next(k for k, d in enumerate(defs) if d is latch)
                if not site or any(p != h or edge[1+j] != idx
                                   for p, b in enumerate(blocks)
                                   for edge in edges(b["t"]) if edge[0] == site):
                    return False
            add = latch.get(args[j], [])
            sub = latch.get(args[rank], [])
            if (len(add) != 3 or add[:2] != ["wadd", idx] or add[2] not in (1, 2)
                    or len(sub) != 3 or sub[:2] != ["wsub", bound]
                    or latch.get(sub[2]) != add):
                return False
            strides.add(add[2])
        if strides == {2}:
            for src, args in entries:
                s = next(k for k, d in enumerate(defs) if d is src)
                if args[j] != 0 or not even_length(blocks, s, bound):
                    return False
        elif strides != {1}:
            return False
        exit_arm = 2 if op == "ge" else 3
    else:
        if str(dec).startswith("^"):
            return False
        for src, a in returns:
            if src.get(a[rank]) == ["wsub", dec, 1]:
                continue
            site = next(k for k, d in enumerate(defs) if d is src)
            t = blocks[site]["t"]
            if guard != ["le", dec, 0] or t[0] != "br" or t[2] != [h, *a] or t[3][0] == h:
                return False
            test = src.get(t[1], [])
            if (len(test) != 3 or test[0] != "and"
                    or src.get(test[1]) != ["ge", a[rank], 0]
                    or src.get(test[2]) != ["lt", a[rank], dec]):
                return False
        if guard == ["le", dec, 0]:
            exit_arm = 2
        else:
            exit_arm = shrinking_digits(header, local, entries, returns, rank)
            if exit_arm is None:
                return False
    # A taken exit must never reach a back edge without reinitialization.
    return h not in reachable(graph, term[exit_arm][0], outside)


def control_flow(blocks):
    graph = {i: {a[0] for a in edges(b["t"])} for i, b in enumerate(blocks)}
    if not blocks or reachable(graph, 0) != set(graph):
        return False
    defs = [{"%" + str(r): rhs for r, *rhs in b["i"]} for b in blocks]
    acyclic = {i: set(adj) for i, adj in graph.items()}
    for h, header in enumerate(blocks):
        if not header.get("loop"):
            continue
        # A predecessor is a latch exactly when entry cannot reach it
        # after deletion of h. All other incoming edges initialize the rank.
        outside = reachable(graph, 0, {h})
        initial, back = [], []
        for s, b in enumerate(blocks):
            if h not in graph[s]:
                continue
            if b["t"][0] == "match":
                return False
            for dest, *args in edges(b["t"]):
                if dest == h:
                    (initial if s in outside else back).append((defs[s], args))
            if s not in outside:
                acyclic[s].remove(h)
        if not ranked(blocks, graph, defs, h, outside, initial, back):
            return False
    try:
        graphlib.TopologicalSorter(acyclic).prepare()
        return True
    except graphlib.CycleError:
        return False


def rank_parameter(fn):
    """Recognize the natural-valued measure max(0, $p)."""
    (block,) = fn["dec"]["b"]
    if block.get("loop") or "dec" in block or "inv" in block:
        return None
    if len(block["i"]) == 4:
        length, diff, test, select = block["i"]
        ref = lambda inst: "%" + str(inst[0])
        if (length[1:] == ["bytes_len", "$0"]
                and diff[1:] == ["wsub", ref(length), "$1"]
                and test[1:] == ["lt", ref(diff), 0]
                and select[1:] == ["sel", ref(test), 0, ref(diff)]
                and block["t"] == ["ret", ref(select)]):
            return "remaining"
        return None
    comparison, select = block["i"]
    p = comparison[2]
    if (not isinstance(p, str) or not p.startswith("$") or block.get("loop")
            or "dec" in block or "inv" in block or comparison[1:] != ["lt", p, 0]
            or select[1:] != ["sel", "%" + str(comparison[0]), 0, p]
            or block["t"] != ["ret", "%" + str(select[0])]):
        return None
    return int(p[1:])


def bounded_call(blocks, site, rank, args):
    index = 1 if rank == "remaining" else rank
    if not site or index is None or index >= len(args):
        return False
    child = args[index]
    if not str(child).startswith("%"):
        return False
    preds = [b for b in blocks if any(e[0] == site for e in edges(b["t"]))]
    if len(preds) != 1:
        return False
    (pred,) = preds
    term = pred["t"]
    if term[0] != "br" or term[2][0] != site or term[3][0] == site:
        return False
    defines = {"%" + str(r): rhs for r, *rhs in pred["i"]}
    test = defines.get(term[1], [])
    if rank == "remaining":
        if len(test) != 3 or test[0] != "and" or args[0] != "$0":
            return False
        lower, upper = defines.get(test[1], []), defines.get(test[2], [])
        return (len(lower) == 3 and lower[0] == "and"
                and defines.get(lower[1]) == ["ge", "$1", 0]
                and defines.get(lower[2]) == ["gt", child, "$1"]
                and len(upper) == 3 and upper[:2] == ["le", child]
                and defines.get(upper[2]) == ["bytes_len", "$0"])
    return (len(test) == 3 and test[0] == "and"
            and defines.get(test[1]) == ["ge", child, 0]
            and defines.get(test[2]) == ["lt", child, "$" + str(rank)])


def obligations(fn, aliases, group=()):
    if fn["eff"] or any(k in fn for k in ("pre", "post")):
        return None
    dependencies = set()
    blocks = fn["body"]["b"]
    rank = None
    if "dec" in fn:
        try:
            rank = rank_parameter(fn)
        except (KeyError, TypeError, IndexError, ValueError):
            return None
        if rank is None:
            return None
    if any(b["t"][0] not in {"ret", "jmp", "br", "match"} for b in blocks):
        return None
    for site, b in enumerate(blocks):
        if "inv" in b:
            return None
        for _, op, *args in b["i"]:
            if op in TOTAL:
                continue
            if op == "call_self":
                if not bounded_call(blocks, site, rank, args):
                    return None
            elif op == "call" and args[0].startswith("@"):
                name = args[0][1:]
                callee = aliases.get(name, args[0])[1:]
                if callee in group:
                    if rank != 0 or not bounded_call(blocks, site, 0, args[1:]):
                        return None
                else:
                    dependencies.add(callee)
            elif op in {"div", "mod"} and (
                    (type(args[1]) is int and args[1] not in (0, -1))
                    or safe_division(blocks, site, *args)):
                continue
            else:
                return None
    return dependencies if control_flow(blocks) else None


def derive(source):
    fns = {n["bind"]: n for n in source["declarations"] if n["k"] == "fn"}
    aliases = source["aliases"]
    # Use mutual reachability to discover components independently of the
    # binary member table. Each internal call must decrease the same rank.
    graph = {name: {aliases.get(i[2][1:], i[2])[1:]
                    for b in fn["body"]["b"] for i in b["i"] if i[1] == "call"}
             for name, fn in fns.items()}
    paths = {name: reachable(graph, name) for name in fns}
    groups = {frozenset(y for y in paths[x] if x in paths[y]) for x in fns}
    groups_by_name = {k: group for group in groups for k in group}
    deps = {k: obligations(f, aliases, groups_by_name[k]) for k, f in fns.items()}
    closed = set()
    while True:
        prev = len(closed)
        for group in groups:
            if all(deps[k] is not None and deps[k] <= closed for k in group):
                closed.update(group)
        if len(closed) == prev:
            return set(fns), closed


def uleb(n):
    out = bytearray()
    while n >= 128:
        out.append(128 | (n & 127))
        n >>= 7
    out.append(n)
    return bytes(out)


def container(flags, payload):
    return (b"BAIFAI\x00\x02" + struct.pack("<HHI", flags, 0, len(payload))
            + hashlib.sha256(payload).digest() + payload)


def check_binaries(guest, certified, rows):
    # The guest payload is fixed by a trusted pin. Synthesize every byte
    # of the added section from verified bindings and our own derivation.
    require(hashlib.sha256(guest).hexdigest() == GUEST_SHA, "wrong guest executable")
    require(guest == container(0, guest[48:]), "invalid guest header")
    claim = json.dumps({"status": "proven", "tier": 1, "solver": RULE},
                       separators=(",", ":")).encode()
    section = bytearray(uleb(len(rows)))
    for node in sorted(bytes.fromhex(row["node_id"]) for row in rows):
        section.extend(node + uleb(len(claim)) + claim)
    require(certified == container(6, guest[48:] + section),
            "certified executable differs from guest plus derived proofs")


def check(source_bytes, report, guest=None, certified=None):
    require(hashlib.sha256(source_bytes).hexdigest() == SOURCE_SHA, "unpinned compiler source")
    names, proven = derive(json.loads(source_bytes, object_pairs_hook=unique))
    require(report["program_id"] == PROGRAM_ID and report["success"] is True
            and report["diagnostics"] == [], "unexpected program or failed verification")
    rows = report["reports"]
    require(len(rows) == len(names) and {r["alias"] for r in rows} == names,
            "missing, unknown or duplicate function")
    require(all(isinstance(r["node_id"], str) and len(r["node_id"]) == 64
                and set(r["node_id"]) <= set("0123456789abcdef") for r in rows),
            "malformed node ID")
    bindings = "".join(sorted(r["alias"] + " " + r["node_id"] + "\n" for r in rows))
    require(hashlib.sha256(bindings.encode()).hexdigest() == BINDINGS_SHA,
            "unexpected alias to node ID mapping")
    require(names == proven, "unproved functions: " + ", ".join(sorted(names - proven)))
    for row in rows:
        name, cert = row["alias"], row["certificate"]
        require(cert == {"solver": RULE, "status": "proven", "tier": 1}
                and type(cert["tier"]) is int, "missing proof for " + name)
    if guest is not None or certified is not None:
        require(guest is not None and certified is not None, "both binaries are required")
        check_binaries(guest, certified, rows)
    return {"success": True, "rule": RULE, "source_sha256": SOURCE_SHA,
            "checked_binary_pair": guest is not None,
            "checked_proofs": len(proven), "unproved": len(names - proven),
            "checked_aliases": sorted(proven)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("report", type=Path)
    ap.add_argument("--source", type=Path, default=SOURCE)
    ap.add_argument("--guest", type=Path, help="unannotated guest compiler")
    ap.add_argument("--certified", type=Path, help="matching build-total output")
    args = ap.parse_args()
    try:
        report = json.loads(args.report.read_bytes(), object_pairs_hook=unique)
        result = check(args.source.read_bytes(), report,
                       args.guest.read_bytes() if args.guest else None,
                       args.certified.read_bytes() if args.certified else None)
        print(json.dumps(result, sort_keys=True))
    except (ValueError, TypeError, IndexError, KeyError, AttributeError, OSError) as exc:
        sys.exit("check_cfg rejected evidence: " + str(exc))


if __name__ == "__main__":
    main()
