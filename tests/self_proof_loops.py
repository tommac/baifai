"""Check the local decrease of individual compiler loop headers, including in blocked functions.

Test of a projection from fresh, typed guest inspection. The inspector, dominance
calculation, SSA binding and guard/operand projection are trusted. The kernel checks
the signed arithmetic of each rule, not this test, the production verifier or VM.
A step assumes the body reaches its latch. Calls, other traps, return values,
nested body progress and resource limits require their own evidence.
"""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require, HIGH, LOW
from self_proof_lean import VERSION

HEX_ID = "148081cba581b5d83ef3b0a953c763155e407affcf1a2ff3a6f9bd1dc11676ec"
BYTE_ID = "83668b6d78185615964da88eeb9da0808c949fa3dfe71e1fe18ecf97355a8787"
BASELINE = Path(__file__).with_name("guarantees") / "loop-headers.json"


def integer(x):
    return type(x) is int and LOW <= x <= HIGH


def successors(term):
    if term[0] == "jmp":
        return [term[1]]
    if term[0] == "br":
        return term[2:]
    if term[0] == "match":
        return term[2]
    require(term[0] in ("ret", "trap"), "unknown terminator")
    return []


def same(x, y):
    return json.dumps(x, sort_keys=True) == json.dumps(y, sort_keys=True)


class Graph:
    """Fixed point over predecessor sets, independent of block numbering."""
    def __init__(self, fn):
        self.blocks = fn["body"]["b"]
        self.inputs = fn["in"]
        self.defs = {}
        self.edges = [successors(b["t"]) for b in self.blocks]
        self.pred = [[] for _ in self.blocks]
        nodes = set(range(len(self.blocks)))
        for pos, block in enumerate(self.blocks):
            for reg, *inst in block["i"]:
                name = f"%{reg}"
                require(integer(reg) and name not in self.defs, "non-SSA register")
                self.defs[name] = (pos, inst)
            for dst, *args in self.edges[pos]:
                require(integer(dst) and dst in nodes, "bad edge")
                self.pred[dst].append((pos, args))
        require(self.reachable(0, None) == nodes, "unreachable compiler block")
        self.dom = [{0}] + [nodes for _ in self.blocks[1:]]
        changed = True
        while changed:
            changed = False
            for j in range(1, len(self.blocks)):
                dom = {j} | set.intersection(*(self.dom[p] for p, _ in self.pred[j]))
                if self.dom[j] != dom:
                    self.dom[j] = dom
                    changed = True
        # Count exactly the targets of dominator back edges.
        self.heads = {i for i, incoming in enumerate(self.pred) if any(i in self.dom[p] for p, _ in incoming)}
        require(self.heads == {i for i, b in enumerate(self.blocks) if b.get("loop") is True},
                (fn["bind"], "inconsistent loop markers"))

    def reachable(self, start, stop):
        todo, seen = [start], set()
        while todo:
            i = todo.pop()
            if i != stop and i not in seen:
                seen.add(i)
                todo.extend(e[0] for e in self.edges[i])
        return seen

    def definition(self, reg, use):
        block, op = self.defs.get(reg, (None, []))
        return op if block in self.dom[use] else []

    def stable(self, bound, h):
        if integer(bound):
            return True
        if not isinstance(bound, str):
            return False
        if bound.startswith("$"):
            return any(bound == f"${j}" and ty == "i64" for j, ty in enumerate(self.inputs))
        # A strict dominator cannot execute between this visit and a back edge.
        return self.defs.get(bound, (None,))[0] in self.dom[h] - {h}

    def masked_u32(self, value, p):
        inst = self.definition(value, p)
        return len(inst) == 3 and inst[0] == "bit_and" and inst[2] == 4294967295

    def positive_start(self, p, start, rank, bound):
        # Prove both selections. Equal SSA spelling for a block argument would
        # not establish equal values in two blocks, so require a parameter here.
        a, b = self.definition(start, p), self.definition(rank, p)
        if (len(a) != 4 or len(b) != 4 or not same(a[0::2], ["sel", 0])
                or not same(b[0::2], ["sel", 0])):
            return False
        cond, delta = self.definition(b[1], p), ["wsub", bound, start]
        return (isinstance(a[3], str) and a[3].startswith("$")
                and same(self.definition(a[1], p), ["lt", a[3], 0])
                and len(cond) == 3 and same(cond[0::2], ["lt", 0])
                and same(self.definition(cond[1], p), delta)
                and same(self.definition(b[3], p), delta))

    def even_bound(self, n, h):
        t = self.blocks[0]["t"]
        if t[0] != "br" or h in self.reachable(t[2][0], None):
            return False
        cmp = self.definition(t[1], 0)
        return (len(cmp) == 3 and same(cmp[0::2], ["ne", 0])
                and same(self.definition(cmp[1], 0), ["bit_and", n, 1]))

    def string_stride(self, p, start, data):
        inc, t = self.definition(start, p), self.blocks[0]["t"]
        return (len(inc) == 3 and same(inc[0::2], ["wadd", 1]) and str(inc[1]).startswith("$")
                and t[0] == "match" and self.definition(t[1], 0) == ["byte_at", data, inc[1]]
                and p not in self.reachable(t[2][0][0], None))

    def takes_bytes(self, p, i, n, target):
        inc = self.definition(target, p)
        if len(inc) != 3 or inc[:2] != ["wadd", i] or not integer(inc[2]):
            return False
        if inc[2] == 1:
            return True
        if inc[2] not in (2, 6):
            return False
        data = self.definition(n, p)[1]
        # Only a successful read of the last byte of the escape admits a
        # latch. Testing i+6 <= n alone would miss signed wraparound.
        for j in self.dom[p] - {p}:
            t = self.blocks[j]["t"]
            if t[0] != "match" or p in self.reachable(t[2][0][0], None):
                continue
            read = self.definition(t[1], j)
            if inc[2] == 2 and len(read) == 3 and read[:2] == ["byte_at", data]:
                if same(self.definition(read[2], j), ["wadd", i, 1]):
                    return True
            elif inc[2] == 6 and read[:2] == ["call", "#" + HEX_ID]:
                inner = self.definition(read[2], j)
                if inner[:3] == ["call", "#" + BYTE_ID, data] and same(self.definition(inner[3], j), ["wadd", i, 5]):
                    return True
        return False

    def byte_cursor(self, h, p, start, rank, i, n, body, latches):
        # A byte match on the entry path establishes a valid initial index.
        # A read in the body can establish a valid index just for the taken
        # back edge, even when the entry index is an arbitrary signed integer.
        length = self.definition(n, h)
        if (len(length) != 2 or length[0] != "bytes_len" or not str(length[1]).startswith("$")
                or not str(start).startswith(("$", "%"))):
            return None
        data = length[1]
        diff = ["wsub", n, start]
        raw = self.definition(rank, p)
        if raw == diff:
            for j in self.dom[p] - {p}:
                t = self.blocks[j]["t"]
                if (t[0] == "match" and self.definition(t[1], j) == ["byte_at", data, start]
                        and p not in self.reachable(t[2][0][0], None)):
                    return "byte_entry"
        else:
            if len(raw) != 4 or not same(raw[0::2], ["sel", 0]):
                return None
            test = self.definition(raw[1], p)
            if len(test) != 3 or not same(test[0::2], ["lt", 0]) or any(
                    self.definition(d, p) != diff for d in (test[1], raw[3])):
                return None
            if self.string_stride(p, start, data):
                return "byte_stride"
        if not start.startswith("$"):
            # Register cursors require the entry proof, independently of the fallback.
            return None
        t = self.blocks[body]["t"]
        if (t[0] != "br" or body in latches or latches & self.reachable(t[3][0], h)
                or not latches <= self.reachable(t[2][0], h)):
            return None

        # Compare the expression that controls this edge, including every
        # operand. Stop at the read, whose body is independently pinned below.
        def expr(x, depth):
            op = self.definition(x, body)
            if op == ["call", "#" + BYTE_ID, data, i]:
                return "read"
            if not op or depth == 0 or self.defs[x][0] != body:
                return x
            return [op[0], *(expr(a, depth-1) for a in op[1:])]

        guard = expr(t[1], 3)
        digit = ["and", ["ge", "read", 48], ["le", "read", 57]]
        white = ["or", ["or", ["eq", "read", 32], ["eq", "read", 10]],
                 ["or", ["eq", "read", 13], ["eq", "read", 9]]]
        return "byte_guard" if guard == digit or guard == white else None

    def classify(self, h):
        b = self.blocks[h]
        t, ps = b["t"], b["p"]
        if not ps or t[0] != "br" or "inv" in b or "dec" not in b:
            return "open"
        incoming = self.pred[h]
        if any(self.blocks[p]["t"][0] == "match" or len(args) != len(ps) for p, args in incoming):
            return "open"
        entry = [(p, a) for p, a in incoming if h not in self.dom[p]]
        back = [(p, a) for p, a in incoming if h in self.dom[p]]
        if not entry or not back or h in {p for p, _ in back}:
            return "open"

        def local(reg):
            owner, inst = self.defs.get(reg, (None, []))
            return inst if owner == h else []

        rank = b["dec"]
        slots = [k for k, ty in enumerate(ps) if ty == "i64" and
                 (rank == f"^{k}" or local(rank) == ["copy", f"^{k}"])]
        if len(slots) != 1:
            return "open"
        k, guard = slots[0], local(t[1])
        if len(guard) != 3:
            return "open"
        op, i, n = guard
        body, exit_edge = (t[2], t[3]) if op in ("lt", "ne") else (t[3], t[2])
        latches = {p for p, _ in back}
        if (not latches <= self.reachable(body[0], h)
                or self.reachable(exit_edge[0], h) & latches):
            return "open"

        def stops(test):
            return len(test) == 3 and test[:2] == ["le", rank] and integer(test[2]) and test[2] == 0

        if stops(guard) or op == "or" and (stops(local(i)) or stops(local(n))):
            if not local(rank):  # ^k is block-local, require a named register at other blocks.
                return "open"
            for p, args in back:
                dec = self.definition(args[k], p)
                if len(dec) != 3 or dec[:2] != ["wsub", rank] or not integer(dec[2]) or dec[2] != 1:
                    return "open"
            return "countdown"

        # Allow a zero test instead of a sign test only with a nonnegative start.
        if op == "or":
            for test in (local(i), local(n)):
                if (len(test) == 3 and test[0] == "eq" and integer(test[2]) and test[2] == 0
                        and local(test[1]) == ["copy", f"^{k}"]
                        and all(self.definition(a[k], p)[:1] == ["list_len"] for p, a in entry)):
                    for p, a in back:
                        choice = self.definition(a[k], p)
                        if (len(choice) != 4 or choice[0] != "sel" or not integer(choice[2]) or choice[2] != 0
                                or not same(self.definition(choice[3], p), ["wsub", test[1], 1])):
                            return "open"
                    return "conditional"

        # A reverse index carries the remaining length separately. The entry
        # index may be -1, but each actual latch is reached only when i > 0.
        if op == "or" and k > 0:
            for test in (local(i), local(n)):
                if (len(test) == 3 and same(test[0::2], ["le", 0])
                        and local(test[1]) == ["copy", "^0"]
                        and all(self.definition(a[k], p)[:1] == ["list_len"]
                                and same(self.definition(a[0], p), ["wsub", a[k], 1]) for p, a in entry)
                        and all(a[k] == test[1] and same(self.definition(a[0], p), ["wsub", test[1], 1])
                                for p, a in back)):
                    return "reverse"

        # Fixed fuel bounds a sequence of radix divisions even when no branch tests the fuel.
        if op in ("le", "ne", "or") and k > 0 and ps[0] == "i64" and local(rank):
            if not all(same(self.definition(a[k], p), ["wsub", rank, 1]) for p, a in back):
                return "open"
            if op == "le":
                if (integer(n) and n == 0 and local(i) == ["copy", "^0"]
                        and all(integer(a[k]) and a[k] >= 19 for _, a in entry)
                        and all(same(self.definition(a[0], p), ["div", i, 10]) for p, a in back)):
                    return "decimal"
            if op == "ne":
                q = local(i)
                if (integer(n) and n == 0 and len(q) == 3 and q[0] == "ushr" and q[2] == 7
                        and local(q[1]) == ["copy", "^0"]
                        and all(integer(a[k]) and a[k] >= 5 and self.masked_u32(a[0], p) for p, a in entry)
                        and all(a[0] == i for _, a in back)):
                    return "uleb"
            if op == "or":
                # Both stop cases must inspect exactly the next quotient and bit 6 of
                # the very same x. No inference from names of encoding functions.
                left, right = local(i), local(n)
                if len(left) == len(right) == 3 and left[0] == right[0] == "and":
                    low, zero = local(left[2]), local(left[1])
                    if len(low) == len(zero) == 3:
                        q, sign = zero[1], low[1]
                        shifted, bit = local(q), local(sign)
                        if (len(shifted) == len(bit) == 3 and shifted[0] == "shr" and shifted[2] == 7
                                and bit[0] == "bit_and" and bit[2] == 64
                                and local(shifted[1]) == ["copy", "^0"]
                                and local(bit[1]) == ["bit_and", shifted[1], 127]
                                and same(zero, ["eq", q, 0]) and same(low, ["eq", sign, 0])
                                and same(local(right[1]), ["eq", q, -1]) and same(local(right[2]), ["ne", sign, 0])
                                and all(integer(a[k]) and a[k] >= 10 for _, a in entry)
                                and all(a[0] == q for _, a in back)):
                            return "sleb"
            return "open"

        if (op not in ("ge", "lt") or ps[0] != "i64" or k != len(ps) - 1 or k == 0
                or not self.stable(n, h)):
            return "open"
        if i == "^0":
            # The two block parameters spelled ^0 need an explicit connection.
            if (len(body) < 2 or body[1] != "^0" or len(self.pred[body[0]]) != 1
                    or latches != {body[0]}):
                return "open"
        elif local(i) != ["copy", "^0"]:
            return "open"

        rule = "forwarded" if i == "^0" else "counted"
        stride = 1
        if (i != "^0" and all(integer(a[0]) and a[0] == 0 and same(a[k], n) for _, a in entry)
                and self.even_bound(n, h)):
            stride, rule = 2, "even_stride"
        for p, args in entry:
            start, initial = args[0], args[k]
            if rule == "counted" and len(entry) == 1 and self.positive_start(p, start, initial, n):
                rule = "clamped"
                continue
            if rule == "counted" and len(entry) == 1 and not integer(start):
                cursor = self.byte_cursor(h, p, start, initial, i, n, body[0], latches)
                if cursor:
                    rule = cursor
                    continue
            if not integer(start) or start < 0 or type(initial) is bool:
                return "open"
            if start == 0 and initial == n:
                continue
            if integer(n) and integer(initial) and start <= n and initial == n - start:
                continue
            sub = self.definition(initial, p)
            if len(sub) != 3 or sub[0] != "wsub" or not same(sub[1:], [n, start]) or not integer(sub[2]):
                return "open"
        for p, args in back:
            sub = self.definition(args[k], p)
            if len(sub) != 3 or not same(sub[:2], ["wsub", n]):
                return "open"
            if rule == "byte_stride":
                if args[0] != sub[2] or not self.takes_bytes(p, i, n, args[0]):
                    return "open"
                continue
            # The rank sometimes recomputes i+1 in a second register.
            for value in (args[0], sub[2]):
                inc = self.definition(value, p)
                if (len(inc) != 3 or inc[:2] != ["wadd", i] or not integer(inc[2]) or inc[2] != stride
                        or i == "^0" and self.defs[value][0] != p):
                    return "open"
        return rule


def projections(functions):
    reader = functions["bin.byte_u"]
    require(same(reader, dict(k="fn", bind="bin.byte_u", node_id=BYTE_ID, eff=[], out="i64",
            **{"in": ["bytes", "i64"]}, body={"b": [
                dict(p=[], i=[[0, "byte_at", "$0", "$1"]], t=["match", "%0", [[1], [2]]]),
                dict(p=["unit"], i=[], t=["ret", 0]),
                dict(p=["i64"], i=[], t=["ret", "^0"]),
            ]})), "unreviewed byte lookup")
    # Only the three guards and return tags of the nibble reader matter.
    nibble = functions["bin.hex_nibble"]
    bs = nibble["body"]["b"]
    require(nibble["node_id"] == HEX_ID and len(bs) == 7, "unreviewed hex helper")
    ty = {"sum": ["unit", "i64"]}
    for j, (lo, hi) in enumerate(((48, 57), (97, 102), (65, 70))):
        base = j * 5
        require(same(bs[j*2], dict(p=[], i=[
            [base, "ge", "$0", lo], [base+1, "le", "$0", hi],
            [base+2, "and", f"%{base}", f"%{base+1}"]],
            t=["br", f"%{base+2}", [j*2+1], [j*2+2]])), "changed nibble guard")
    require(same(bs[6], dict(p=[], i=[[15, "inj", 0, ty, None]], t=["ret", "%15"])),
            "changed nibble failure")
    headers = {}
    for name, fn in functions.items():
        graph = Graph(fn)
        if graph.heads:
            headers[name] = {str(h): graph.classify(h) for h in sorted(graph.heads)}
    return headers


# Signed 64-bit wrapping, with the initial measure checked only on the back edge.
# A nonpositive bound at index 0 therefore needs no artificial input restriction.
LOOP_TEST = """
def signed (x : Int) : Int :=
  (x + 9223372036854775808) % 18446744073709551616 - 9223372036854775808

def fits (x : Int) : Prop := -9223372036854775808 ≤ x ∧ x ≤ 9223372036854775807
def nextIndex (i : Int) := signed (i + 1)
def lessFuel (r : Int) := signed (r - 1)

theorem inRange (x : Int) (h : fits x) : signed x = x := by
  unfold fits at h
  unfold signed
  rw [Int.emod_eq_of_lt (by omega) (by omega)]
  omega

theorem initial (n i r : Int) (hn : fits n) (hi : fits i) (h0 : 0 ≤ i)
    (edge : (i = 0 ∧ r = n) ∨ (i ≤ n ∧ r = n - i) ∨ r = signed (n - i)) :
    0 ≤ i ∧ r = signed (n - i) := by
  refine ⟨h0, ?_⟩
  rcases edge with ⟨zero, rank⟩ | ⟨h, rank⟩ | rank
  · simp [zero, rank, inRange n hn]
  · unfold fits at hn hi
    rw [inRange (n-i) (by unfold fits; omega)]
    exact rank
  · exact rank

theorem counted (i n r : Int) (hn : fits n) (hi : fits i)
    (inv : 0 ≤ i ∧ r = signed (n - i)) (guard : i < n ∨ ¬ i ≥ n) :
    let j := nextIndex i
    let s := signed (n - j)
    fits j ∧ j = i + 1 ∧ 0 ≤ j ∧ j ≤ n ∧ s = n - j ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat := by
  unfold fits at hn hi
  rw [inRange (n-i) (by unfold fits; omega)] at inv
  dsimp [nextIndex]
  rw [inRange _ (by unfold fits; omega), inRange _ (by unfold fits; omega)]
  unfold fits
  omega

-- The four-block length rule initializes i = 0 and can return only
-- on the upper guard. The counter never skips the endpoint.
theorem countExit (n i : Int) (bounds : 0 ≤ i ∧ i ≤ n) (guard : i ≥ n) : i = n := by
  omega

theorem countdown (r : Int) (extra : Prop) (hr : fits r)
    (guard : ¬ (r ≤ 0 ∨ extra)) :
    let s := lessFuel r
    fits s ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat := by
  dsimp [lessFuel]
  unfold fits at *
  rw [inRange _ (by unfold fits; omega)]
  omega


theorem conditional (r : Int) (stop : Bool) (extra : Prop) (hr : fits r)
    (nonnegative : 0 ≤ r) (guard : ¬ (r = 0 ∨ extra)) :
    let s := if stop then 0 else lessFuel r
    fits s ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat := by
  have drop := countdown r False hr (by simp; omega)
  cases stop
  · exact drop
  · show fits 0 ∧ 0 ≤ (0:Int) ∧ 0 < r ∧ (0:Int).toNat < r.toNat
    unfold fits
    omega

-- |x| is bounded by this radix raised to the number of steps remaining.
def span (base r : Int) := base ^ r.toNat
def budget (base x r : Int) := 0 ≤ r ∧ -span base r ≤ x ∧ x < span base r
theorem spanBound (base r : Int) (n : Nat) (hb : 1 < base) (hr : n ≤ r) :
    base^n ≤ span base r := by
  unfold span
  by_cases h : n = r.toNat
  · rw [h]
    omega
  · have := Int.pow_lt_pow_of_lt hb (show n < r.toNat from by omega)
    omega

theorem decimalEntry (x r : Int) (hx : fits x) (hr : 19 ≤ r) : budget 10 x r := by
  have := spanBound 10 r 19 (by decide) hr
  change 10000000000000000000 ≤ _ at this
  unfold budget fits at *
  omega

theorem unsignedEntry (x r : Int) (hr : 5 ≤ r) :
    0 ≤ x % 4294967296 ∧ budget 128 (x % 4294967296) r := by
  have := spanBound 128 r 5 (by decide) hr
  change 34359738368 ≤ _ at this
  unfold budget
  omega

theorem signedEntry (x r : Int) (hx : fits x) (hr : 10 ≤ r) : budget 128 x r := by
  have := spanBound 128 r 10 (by decide) hr
  change 1180591620717411303424 ≤ _ at this
  unfold budget fits at *
  omega

theorem digit (base x r : Int) (b : base = 10 ∨ base = 128)
    (hr : fits r) (inv : budget base x r) (progress : x < -1 ∨ 0 < x) :
    let s := lessFuel r
    fits s ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat ∧ budget base (x / base) s := by
  unfold budget at inv
  have pos : 0 < r := by
    apply Classical.byContradiction
    intro h
    have zero : r = 0 := by omega
    simp [zero, span] at inv
    omega
  have drop := countdown r False hr (by simp; omega)
  refine ⟨drop.1, drop.2.1, drop.2.2.1, drop.2.2.2, ?_⟩
  have step : span base r = span base (lessFuel r) * base := by
    unfold span lessFuel
    rw [inRange _ (by unfold fits at *; omega),
        show r.toNat = (r-1).toNat.succ from by omega, Int.pow_succ]
  rw [step] at inv
  unfold budget
  rcases b with h | h <;> subst base <;> omega

theorem decimalStep (x r : Int) (hr : fits r) (inv : budget 10 x r)
    (guard : ¬ x ≤ 0) :
    let s := lessFuel r
    fits s ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat ∧ budget 10 (x.tdiv 10) s := by
  rw [Int.tdiv_eq_ediv_of_nonneg (by omega)]
  exact digit 10 x r (by decide) hr inv (by omega)

theorem unsignedStep (x r : Int) (hr : fits r) (inv : budget 128 x r)
    (pos : 0 ≤ x) (guard : x / 128 ≠ 0) :
    let s := lessFuel r
    0 ≤ x / 128 ∧ fits s ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat ∧ budget 128 (x / 128) s := by
  exact ⟨by omega, digit 128 x r (by decide) hr inv (by omega)⟩

theorem signedStep (x r : Int) (hr : fits r) (inv : budget 128 x r)
    (guard : ¬ ((x / 128 = 0 ∧ (x % 128) / 64 = 0) ∨
                 (x / 128 = -1 ∧ (x % 128) / 64 ≠ 0))) :
    let s := lessFuel r
    fits s ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat ∧ budget 128 (x / 128) s := by
  refine digit 128 x r (by decide) hr inv ?_
  omega


theorem reverseStart (n : Int) (hn : fits n) (pos : 0 ≤ n) :
    signed (n - 1) = n - 1 ∧ 0 ≤ n := by
  exact ⟨inRange _ (by unfold fits at *; omega), pos⟩

theorem reverseStep (i r : Int) (hr : fits r) (inv : i = r - 1)
    (extra : Prop) (guard : ¬ (i ≤ 0 ∨ extra)) :
    let s := i
    let j := signed (i - 1)
    fits s ∧ j = s - 1 ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat := by
  dsimp
  unfold fits at *
  rw [inRange _ (by unfold fits; omega)]
  omega

theorem clampedEntry (x n : Int) (hn : fits n) :
    let i := if x < 0 then 0 else x
    let diff := signed (n - i)
    let r := if diff < 0 then 0 else diff
    i < n → 0 ≤ i ∧ r = signed (n - i) := by
  dsimp
  have hi : 0 ≤ (if x < 0 then 0 else x) := by split <;> omega
  intro guard
  rw [inRange _ (by unfold fits at *; omega)]
  split <;> omega

theorem evenStep (i n r : Int) (hn : fits n) (hi : fits i)
    (inv : 0 ≤ i ∧ r = signed (n - i) ∧ i % 2 = 0)
    (parity : n % 2 = 0) (guard : i < n) :
    let j := signed (i + 2)
    let s := signed (n - j)
    fits j ∧ 0 ≤ j ∧ j ≤ n ∧ j % 2 = 0 ∧ s = n - j ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat := by
  unfold fits at hn hi
  rw [inRange (n-i) (by unfold fits; omega)] at inv
  dsimp
  rw [inRange _ (by unfold fits; omega), inRange _ (by unfold fits; omega)]
  unfold fits
  omega

-- Only the taken edge needs an in-bounds cursor. The missing byte is zero.
def readAt (n i byte : Int) : Option Int :=
  if 0 ≤ i ∧ i < n then some byte else none

theorem byteEntry (n i byte : Int) (found : (readAt n i byte).isSome) :
    0 ≤ i ∧ i < n := by
  unfold readAt at found
  split at found
  · assumption
  · contradiction

theorem byteGuard (n i byte : Int)
    (branch : let b := (readAt n i byte).getD 0
              (48 ≤ b ∧ b ≤ 57) ∨ ((b = 32 ∨ b = 10) ∨ (b = 13 ∨ b = 9))) :
    0 ≤ i ∧ i < n := by
  unfold readAt at branch
  split at branch
  · assumption
  · simp at branch

theorem byteStep (n i r : Int) (hn : fits n) (hi : fits i)
    (available : 0 ≤ i ∧ i < n)
    (rank : r = signed (n-i) ∨ r = (if signed (n-i) < 0 then 0 else signed (n-i))) :
    let j := nextIndex i
    let s := signed (n-j)
    fits j ∧ j = i + 1 ∧ 0 ≤ j ∧ j ≤ n ∧ s = n - j ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat := by
  have pos : 0 ≤ signed (n-i) := by
    rw [inRange _ (by unfold fits at *; omega)]
    omega
  rw [if_neg (Int.not_lt.mpr pos)] at rank
  exact counted i n r hn hi ⟨available.1, by omega⟩ (Or.inl available.2)

theorem hexHit (n i byte : Int)
    (accepted : let x := (readAt n i byte).getD 0
                (48 ≤ x ∧ x ≤ 57) ∨ (97 ≤ x ∧ x ≤ 102) ∨ (65 ≤ x ∧ x ≤ 70)) :
    0 ≤ i ∧ i < n := by
  unfold readAt at accepted
  split at accepted
  · assumption
  · simp at accepted

theorem quotedEntry (n i : Int) (hn : fits n) (hit : 0 ≤ i ∧ i < n) :
    let j := signed (i + 1)
    let d := signed (n - j)
    0 ≤ j ∧ j ≤ n ∧ (if d < 0 then 0 else d) = n-j := by
  unfold fits at hn
  dsimp
  rw [inRange _ (by unfold fits; omega), inRange _ (by unfold fits; omega)]
  split <;> omega

theorem quotedStep (n i d r : Int) (hn : fits n) (inv : 0 ≤ i ∧ i < n ∧ r = n-i)
    (stride : d = 1 ∨ d = 2 ∨ d = 6)
    (lastByte : 0 ≤ signed (i + (d-1)) ∧ signed (i + (d-1)) < n) :
    let j := signed (i + d)
    let s := signed (n-j)
    0 ≤ j ∧ j ≤ n ∧ s = n-j ∧ 0 ≤ s ∧ s < r ∧ s.toNat < r.toNat := by
  unfold fits at hn
  have nowrap : fits (i+(d-1)) := by
    unfold signed at lastByte
    unfold fits
    omega
  rw [inRange _ nowrap] at lastByte
  dsimp
  rw [inRange _ (by unfold fits; omega), inRange _ (by unfold fits; omega)]
  omega

theorem noInfiniteBackEdges (rank : Nat → Nat) :
    ¬ ∀ k, rank (k + 1) < rank k := by
  intro falls
  have bound : ∀ k, rank k + k ≤ rank 0 := by
    intro k
    induction k with
    | zero => simp
    | succ k prev => have := falls k; omega
  have := bound (rank 0 + 1)
  omega

-- Concrete counterexamples for the two no-progress substitutions below.
theorem stationary : signed ((0 : Int) + 0) = 0 ∧ signed ((1 : Int) - 0) = 1 := by
  decide +kernel
"""
CLAIMS = ("inRange", "initial", "counted", "countExit", "countdown", "noInfiniteBackEdges", "stationary",
          "conditional", "spanBound", "decimalEntry", "unsignedEntry", "signedEntry",
          "digit", "decimalStep", "unsignedStep", "signedStep",
          "reverseStart", "reverseStep", "clampedEntry", "evenStep",
          "byteEntry", "byteGuard", "byteStep", "hexHit", "quotedEntry", "quotedStep")


def check_kernel(root):
    script = root / "LoopRankTest.lean"

    def run(source):
        script.write_text(source + "".join(f"#print axioms {name}\n" for name in CLAIMS))
        return subprocess.run(["lean", "+" + VERSION, script.name], cwd=root, text=True,
                              env=dict(os.environ, LEAN_PATH=str(root)), timeout=60,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    for step in ("def nextIndex (i : Int) := signed (i + 1)", "def lessFuel (r : Int) := signed (r - 1)"):
        require(LOOP_TEST.count(step) == 1, step)
        result = run(LOOP_TEST.replace(step, step.replace("1", "0")))
        require(result.returncode == 1 and "error:" in result.stdout and "omega" in result.stdout,
                ("expected refusal for stationary step", step, result.stdout[:1000]))
    result = run(LOOP_TEST)
    require(result.returncode == 0 and "sorry" not in result.stdout, result.stdout[:1500])
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        result.stdout, re.M)
    require(len(claims) == len(CLAIMS) and {name for name, _ in claims} == set(CLAIMS), result.stdout)
    for name, deps in claims:
        require(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"}, (name, deps))
    return dict(version=VERSION, test_sha256=digest(script), axioms=dict(claims), refused_mutations=2,
                property="signed_i64_projected_back_edge_decrease")


def fault_controls(functions):
    refused = []

    def change(label, alias, h, path, value):
        fn = deepcopy(functions[alias])
        target = fn["body"]["b"]
        for key in path[:-1]:
            target = target[key]
        require(target[path[-1]] != value, ("invalid mutation", label))
        target[path[-1]] = value
        graph = Graph(fn)
        require(graph.classify(h) == "open", ("accepted loop mutation", label))
        refused.append(label)

    def remap(label, path, value):
        change(label, "ir.remap_ops", 1, path, value)

    remap("negative_start", [0, "t", 1, 1], -1)
    remap("wrong_initial_rank", [0, "t", 1, -1], 0)
    remap("swapped_arms", [1, "t"], ["br", "%6", [3], [2]])
    remap("exit_reaches_latch", [2, "t"], ["jmp", [3]])
    remap("wrong_guard", [1, "i", -1, 1], "gt")
    remap("bound_varies", [1, "i", -1, 3], "%5")
    remap("wrong_rank_slot", [1, "dec"], "%2")
    remap("stationary", [3, "i", -2, 3], 0)
    remap("overshoot", [3, "i", -2, 3], 2)
    remap("wrong_rank_bound", [3, "i", -1, 2], "%5")
    remap("old_rank", [3, "t", 1, -1], "%5")
    remap("old_index", [3, "t", 1, 1], "%2")
    change("wrong_second_increment", "vm.primary_alias", 1, [4, "i", 1, -1], 2)
    change("unchanged_second_latch", "vm.primary_alias", 1, [7, "t", 1, -1], "%3")
    change("nonzero_start_bad_rank", "sha256.schedule", 16, [2, "t", 1, -1], 49)
    change("lost_forwarded_index", "wire.init_type_pool", 7, [7, "t", 2, 1], 0)
    change("wrong_branch_polarity", "hash.scc_colors", 1, [1, "i", -1, 1], "ge")
    change("missed_zero", "bin.read_uleb128", 1, [1, "i", -1, 1], "lt")
    change("stationary_fuel", "bin.read_uleb128", 1, [9, "i", -1, -1], 0)
    change("missed_fuel_guard", "vm.i64_to_str", 5, [5, "i", -1, 1], "and")
    change("conditional_equal_but_negative", "hash.refine_scc", 1, [0, "t", 1, 1], -1)
    change("conditional_select_stalls", "hash.refine_scc", 1, [6, "i", -1, 3], "%2")
    change("decimal_insufficient_fuel", "bin.i64_to_str", 5, [4, "t", 1, -1], 18)
    change("decimal_same_quotient", "bin.i64_to_str", 5, [7, "i", 1, -1], 1)
    change("unsigned_wrong_mask", "bin.uleb128", 1, [0, "i", 0, -1], -1)
    change("unsigned_insufficient_fuel", "bin.uleb128", 1, [0, "t", 1, -1], 4)
    change("unsigned_guard_reversed", "bin.uleb128", 1, [1, "i", -1, 1], "eq")
    change("unsigned_wrong_quotient", "bin.uleb128", 1, [2, "t", 1, 1], "%2")
    change("signed_insufficient_fuel", "bin.sleb64", 1, [0, "t", 1, -1], 9)
    change("signed_wrong_bit", "bin.sleb64", 1, [1, "i", 5, -1], 32)
    change("signed_missing_negative_stop", "bin.sleb64", 1, [1, "i", 9, -1], 0)
    change("signed_logical_shift", "bin.sleb64", 1, [1, "i", 4, 1], "ushr")
    change("reverse_bad_first_index", "hash.tarjan_sccs", 34, [32, "i", 1, -1], 0)
    change("reverse_wrong_successor", "hash.tarjan_sccs", 34, [36, "t", 1, -1], "%121")
    change("negative_index_clamp", "wire.parse_operands_from", 1, [0, "i", 2, 3], -1)
    change("rank_clamp_stale", "wire.parse_operands_from", 1, [0, "i", 5, -1], "$2")
    change("stride_odd_bound", "bin.hex_to_bytes", 3, [0, "i", 2, -1], 3)
    change("stride_reversed_test", "bin.hex_to_bytes", 3, [0, "t"], ["br", "%3", [2], [1]])
    change("stride_wrong_successor", "bin.hex_to_bytes", 3, [9, "i", -2, -1], 3)
    # The same ^3 spelling in a different block may carry a completely
    # different value. A fresh argument of 100 would increase fuel from 5 to 99.
    fn = deepcopy(functions["bin.read_uleb128"])
    bs = fn["body"]["b"]
    bs[1]["dec"] = "^3"
    bs[1]["i"][-1][2] = "^3"
    bs[7]["t"][3] = [9, 0, 0, 0, 100]
    bs[9]["p"] = ["i64"] * 4
    bs[9]["i"][-1][2] = "^3"
    require(Graph(fn).classify(1) == "open", "confused two block-local fuel operands")
    refused.append("different_block_argument")
    change("different_entry_byte", "json.parse_int", 7, [2, "i", -1, -1], "$1")
    change("missing_entry_byte_allowed", "json.parse_int", 7, [2, "t"], ["match", "%8", [[4], [3]]])
    change("wrong_initial_subtraction", "json.parse_int", 7, [5, "i", 0, -1], "$1")
    change("zero_treated_as_space", "json.skip_ws", 1, [3, "i", 1, -1], 0)
    change("stale_whitespace_byte", "json.skip_ws", 1, [3, "i", 0, -1], "$1")
    change("wrong_cursor_clamp", "json.skip_ws", 1, [0, "i", -1, 3], 1)
    change("zero_treated_as_digit", "bin.parse_u32_bytes", 3, [5, "i", 1, -1], 0)
    change("digit_guard_reversed", "bin.parse_u32_bytes", 3, [5, "t"], ["br", "%13", [7], [6]])
    change("wrong_cursor_callee", "bin.parse_u32_bytes", 3, [5, "i", 0, 2], "#" + "0" * 64)
    wrong = deepcopy(functions["bin.byte_u"])
    wrong["body"]["b"][1]["t"][1] = 32
    try:
        projections({"bin.byte_u": wrong})
    except AssertionError:
        refused.append("forged_missing_byte")
    else:
        raise AssertionError("accepted a nonzero fallback for a missing byte")
    change("wrong_string_start", "json.parse_string", 5, [3, "i", 0, -1], 2)
    change("unvalidated_second_byte", "json.parse_string", 5, [12, "i", 0, -1], 0)
    change("unvalidated_last_hex", "json.parse_string", 5, [27, "i", 1, -1], 4)
    change("overshoot_escape", "json.parse_string", 5, [16, "i", 0, -1], 7)
    change("missing_last_hex_allowed", "json.parse_string", 5, [27, "t"], ["match", "%90", [[29], [28]]])
    wrong_hex = deepcopy(functions["bin.hex_nibble"])
    wrong_hex["body"]["b"][0]["i"][0][-1] = 0
    try:
        projections({"bin.byte_u": functions["bin.byte_u"], "bin.hex_nibble": wrong_hex})
    except AssertionError:
        refused.append("forged_hex_sentinel")
    else:
        raise AssertionError("accepted a missing byte as hex")
    return refused


def check_loops(cli, guest, root, module, lean):
    """Called only on the full, freshly inspected and lineage-checked guest."""
    require(not module.get("omitted") and module["partial"] is False, "partial loop inspection")
    functions = {fn["bind"]: fn for fn in module["declarations"] if fn["k"] == "fn"}
    require(len(functions) == sum(fn["k"] == "fn" for fn in module["declarations"])
            and all(module["aliases"][name] == "#" + fn["node_id"] for name, fn in functions.items()),
            "duplicate or missing loop alias")
    headers = projections(functions)
    def unique(pairs):
        require(len(pairs) == len(dict(pairs)), "duplicate pinned loop obligation")
        return dict(pairs)

    expected = json.loads(BASELINE.read_bytes(), object_pairs_hook=unique)
    require(headers == expected, ("review changed compiler loop projections", {
        name: [expected.get(name), headers.get(name)] for name in expected.keys() | headers.keys()
        if expected.get(name) != headers.get(name)
    }))
    closed = sorted(name for name, heads in headers.items() if "open" not in heads.values())
    return dict(headers=headers, classified=Counter(rule for heads in headers.values() for rule in heads.values()),
                closed_local=closed, controls=fault_controls(functions),
                kernel=check_kernel(root) if lean else None, compiler_sha256=digest(guest),
                baseline_sha256=digest(BASELINE), harness_sha256=digest(Path(__file__)),
                scope="local_rank_decrease_assuming_typed_SSA_and_body_reaches_latch",
                callee_totality="unproven_here", result_contract="unproven_here")
