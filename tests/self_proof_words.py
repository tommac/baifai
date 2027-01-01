"""Required output of the compiler's SHA-256 helpers, with 64-bit VM operators.

This is a functional conformance test. It makes no security claim. The kernel
checks the extracted arithmetic and folds against separately specified recurrences.
The small control-flow projection, canonical inspector, pad and big-endian
encoder equations, valid VM lengths and primitive semantics are assumptions.
"""
from hashlib import sha256
import json

from guarantees import require
from self_proof_dispatch import PRELUDE, check_suite, projection, replay

PINS = {
    "sha256.schedule": "5fb9e9079dd04a32b1af1595d2ba011233ae43c1ca3ceeffc1fb0c84113d821e",
    "sha256.rotr32": "8baced5e5292b44ec83c4548949ccd1ea71c2a98c0c84c9962f754bc2eaca6ff",
    "sha256.digest": "b3fe69e90b6cbffab7e4e90543ad3a4266e2b92d85f66c52837786e025b71462",
}
# The projection below collapses branch diamonds, copies and rank registers.
# Pin the entire inspected control flow, including those erased instructions.
BODIES = {
    "sha256.schedule": "b896f235862cd9e26302ea173097872969b04cbcfe0b5eac49880e6f1cc7a8d7",
    "sha256.digest": "ac3e57342d3b190346508b91044345234d35b6c28f474af63a52ce76fec85907",
}
CASES = {
    "sha256.rotr32": ("rotate", "1 1", "2147483648", (2, 2, 31)),
    "sha256.schedule": ("expand", 'b"" 0', "(list I" + " 0" * 64 + ")", (68, 1, "bit_or")),
    "sha256.digest": ("hash", 'b"616263"',
                      'b"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"', (0, 3, 0)),
}

SPEC = """
abbrev State := W × W × W × W × W × W × W × W
def mask : W := 0xffffffff
def readWord (ws : List W) (i : W) : W := (readAt ws i).getD 0
def readByte (bs : Octets) (i : W) : W := (octet bs i).getD 0
def w (i : Nat) : W := BitVec.ofNat 64 i
def rr (x : W) (n : Nat) := (x >>> n) ||| ((x <<< (32 - n)) &&& mask)
def small0 (x : W) := rr x 7 ^^^ rr x 18 ^^^ (x >>> 3)
def small1 (x : W) := rr x 17 ^^^ rr x 19 ^^^ (x >>> 10)
def big0 (x : W) := rr x 2 ^^^ rr x 13 ^^^ rr x 22
def big1 (x : W) := rr x 6 ^^^ rr x 11 ^^^ rr x 25
def initial : State :=
  (0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19)
def roundKeys : List W := [
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]
def load (bs : Octets) (offset : W) (words : List W) (i : Nat) : List W :=
  let p := offset + (w i <<< 2)
  let high := (readByte bs p <<< 24) ||| (readByte bs (p+1) <<< 16)
  let low := (readByte bs (p+2) <<< 8) ||| readByte bs (p+3)
  words ++ [high ||| low]
def extendWords (words : List W) (i : Nat) : List W :=
  let prev := fun j => readWord words (w i - j)
  words ++ [(small1 (prev 2) + prev 7 + small0 (prev 15) + prev 16) &&& mask]
def schedule (bs : Octets) (p : W) :=
  (List.range' 16 48).foldl extendWords ((List.range' 0 16).foldl (load bs p) [])
def transform (words : List W) (s : State) (i : Nat) : State :=
  let (a,b,c,d,e,f,g,h) := s
  let majority := (a &&& b) ^^^ (a &&& c) ^^^ (b &&& c)
  let choose := (e &&& f) ^^^ ((e ^^^ mask) &&& g)
  let t := (h + big1 e + choose + readWord roundKeys (w i) + readWord words (w i)) &&& mask
  let u := (big0 a + majority) &&& mask
  ((t+u) &&& mask, a,b,c,(d+t) &&& mask,e,f,g)
def combine (s t : State) : State :=
  let (a,b,c,d,e,f,g,h) := s
  let (a',b',c',d',e',f',g',h') := t
  ((a+a') &&& mask, (b+b') &&& mask, (c+c') &&& mask, (d+d') &&& mask,
   (e+e') &&& mask, (f+f') &&& mask, (g+g') &&& mask, (h+h') &&& mask)
def compress (bs : Octets) (s : State) (block : Nat) :=
  combine s ((List.range' 0 64).foldl (transform (schedule bs (w (block*64)))) s)
def required (pad : Octets → Octets) (be : W → Octets) (msg : Octets) :=
  let bs := pad msg
  let (a,b,c,d,e,f,g,h) := (List.range' 0 (bs.length/64)).foldl (compress bs) initial
  be a ++ be b ++ be c ++ be d ++ be e ++ be f ++ be g ++ be h

def walk {α : Type} (f : α → Nat → α) (s : α) (i : Nat) : Nat → α
  | 0 => s
  | k+1 => walk f (f s i) (i+1) k

theorem order {α : Type} (f : α → Nat → α) (s : α) (i n : Nat) :
    walk f s i n = (List.range' i n).foldl f s := by
  induction n generalizing s i with
  | zero => rfl
  | succ k ih => rw [walk, List.range'_succ, List.foldl_cons, ih]
"""

def straight(rows, result):
    """Project straight-line VM arithmetic and zero-default option diamonds."""
    ops = {"bit_or": "|||", "bit_and": "&&&", "bit_xor": "^^^", "wsub": "-", "wadd": "+",
           "shl": "<<<", "ushr": ">>>", "bytes_concat": "++"}
    def arg(x):
        return "r" + x[1:] if isinstance(x, str) and x.startswith("%") else str(x)

    lines = []
    for index, op, *xs in rows:
        if op in ("copy",):
            continue
        if op in ("list_get", "byte_at"):
            fn = "readWord" if op == "list_get" else "readByte"
            a, b = xs
            expr = f"{fn} {arg(a)} {arg(b)}"
            # Both arms jump to the following copy through a zero-default phi.
            index += 1
        elif op == "call":
            require(xs[0] == "#1dc9480574c722b70cb4be306239f18ca258d2b1a8de2dccfb4042237a430305", xs)
            expr = "be " + arg(xs[1])
        elif op == "list_push":
            expr = f"{arg(xs[0])} ++ [{arg(xs[1])}]"
        else:
            expr = f"{arg(xs[0])} {ops[op]} {arg(xs[1])}"
        lines.append(f"  let r{index} := {expr}")
    lines.append("  " + ("(" + ",".join(map(arg, result)) + ")" if isinstance(result, list) else arg(result)))
    return "\n".join(lines)


def extracted(nodes):
    for name, expected in BODIES.items():
        body = nodes[name]["body"]
        require(sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == expected,
                ("changed word projection", name))
    rotate, deps = projection(nodes["sha256.rotr32"], {})
    require(not deps, "rotate dependency")
    schedule, digest = (nodes[name]["body"]["b"] for name in BODIES)
    def row(blocks, lo, hi):
        return [ins for block in blocks for ins in block["i"] if lo <= ins[0] <= hi]

    def unpack(first, var):
        return "  let (" + ",".join("r" + str(i) for i in range(first, first + 8)) + ") := " + var

    initial = "(" + ",".join(map(str, digest[0]["t"][1][2:10])) + ")"
    keys = digest[0]["i"][0][3:]
    return "\n".join([
        f"def observedRotate (x0 x1 : W) : W := {rotate}",
        f"def keys : List W := {keys}",
        f"def beginState : State := {initial}",
        "def first (input : Octets) (offset : W) (r2 : List W) (i : Nat) : List W :=",
        "  let r1 := w i",
        straight(row(schedule, 5, 25), schedule[15]["t"][1][2]).replace("$1", "offset").replace("$0", "input"),
        "def expand (r28 : List W) (i : Nat) : List W :=",
        "  let r27 := w i",
        straight(row(schedule, 31, 70), schedule[30]["t"][1][2]),
        "def observedSchedule (bs : Octets) (p : W) := walk expand (walk (first bs p) [] 0 16) 16 48",
        "def one (r29 : List W) (s : State) (i : Nat) : State :=",
        "  let r0 := keys\n  let r30 := w i", unpack(31, "s"),
        straight(row(digest, 59, 110), digest[12]["t"][1][2:10]),
        "def finish (s t : State) : State :=", unpack(4, "s"), unpack(31, "t"),
        straight(row(digest, 41, 56), digest[5]["t"][1][2:10]),
        "def output (be : W → Octets) (s : State) : Octets :=", unpack(4, "s"),
        straight(row(digest, 14, 28), digest[2]["t"][1]),
    ])


CLAIMS = """
def observedBlock (bs : Octets) (s : State) (block : Nat) :=
  finish s (walk (one (observedSchedule bs (w (block*64)))) s 0 64)
def observedDigest (pad : Octets → Octets) (be : W → Octets) (msg : Octets) :=
  let bs := pad msg
  output be (walk (observedBlock bs) beginState 0 (bs.length/64))

theorem rotateResult (x n : W) :
    observedRotate x n =
      let lo := x &&& mask
      let k := n.toNat % 64
      ((lo >>> k) ||| (lo <<< ((96 - k) % 64))) &&& mask := by
  have count : ((32 : W) - n).toNat % 64 = (96 - n.toNat % 64) % 64 := by
    rw [BitVec.toNat_sub]
    simp
    omega
  simp only [observedRotate, mask, count]

theorem firstResult : first = load := by rfl
theorem four (a b c d : W) : (a + b) + (c + d) = d + c + b + a := by
  rw [BitVec.add_comm a b, BitVec.add_comm c d, BitVec.add_comm (b+a), ← BitVec.add_assoc]
theorem expandResult : expand = extendWords := by
  funext words i
  exact congrArg (fun t : W => words ++ [t &&& mask])
    (four (readWord words (w i - 16)) (small0 (readWord words (w i - 15)))
          (readWord words (w i - 7)) (small1 (readWord words (w i - 2))))
theorem scheduleResult : observedSchedule = schedule := by
  funext bs p
  simp only [observedSchedule, schedule, order, firstResult, expandResult]

theorem keysResult : keys = roundKeys := by rfl
theorem oneResult : one = transform := by
  funext words s i
  simp only [one, transform, big0, big1, rr, mask, keysResult, BitVec.add_assoc]
theorem finishResult : finish = combine := by rfl
theorem blockResult : observedBlock = compress := by
  funext bs s block
  simp only [observedBlock, compress, order, oneResult, scheduleResult, finishResult]
theorem digestResult : observedDigest = required := by
  funext pad be msg
  have start : beginState = initial := by rfl
  simp only [observedDigest, required, output, start, order, blockResult, List.append_assoc]
"""

def kernel_test(root, nodes):
    names = {"order", "rotateResult", "firstResult", "expandResult", "scheduleResult", "keysResult",
             "oneResult", "finishResult", "blockResult", "digestResult"}
    return replay(root, "Words", [PRELUDE, SPEC, extracted(nodes), CLAIMS,
                                  *("#print axioms " + n for n in sorted(names))], names,
                  "64-bit masked rotation, exact word schedule and SHA-256 block fold under pad and big-endian equations")


def check_words(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, CASES, PINS, kernel_test, "words", __file__, closure)
