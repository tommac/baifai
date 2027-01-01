"""Independent mock and complete module decoder equations on the guarded compiler.

The equations depend on the same typed readers, interning, digest, region and
hash verification operations. They cover their composition, order, arguments,
all early exits and the exact decoded result, not the callees' correctness.
"""
from copy import deepcopy
import json
from hashlib import sha256
import os
from pathlib import Path
import subprocess

from guarantees import digest, require
from self_proof_dispatch import MOCK, PRELUDE, TYPES, projection, replay, shape
from self_proof_guarded import IMAGE, PROGRAM
from self_proof_modules import INDEXED
from self_proof_pipeline import BINARY
from self_proof_results import ident
from self_proof_traversals import WALK

MOCKS = "bf.decode_mocks"
MODULE = "bf.decode_module"
PINS = {
    MOCKS: "2e66d7d42be8be9da0a78314deeb4ed953048c3e41e7e955be135670539a0568",
    MODULE: "3914ef2aa7fce86ae0d8cdbe87df0f6023382213f1845b51684c678b75ef96a8",
}


class Counted:
    """Project nested counted loops, including read counts and explicit arities."""

    def __init__(self, fn):
        self.blocks = fn["body"]["b"]
        self.stack = []
        self.defs = {f"%{reg}": args for b in self.blocks for reg, *args in b["i"]}
        self.loops = set()
        self.transfers = set()

    def result(self, value):
        for _ in self.stack:
            value = f"(Sum.inl {value})"
        return value

    def enter(self, head, env, params, actual, emit):
        block = self.blocks[head]
        types = block["p"]
        require(len(types) >= 3 and len(params) == len(types) and types[0] == types[-1] == "i64", head)
        regs = [row[0] for row in block["i"][:-1]]
        comparison, op, index, stop = block["i"][-1]
        branch, test, (done, *payload), (more,) = block["t"]
        require(set(block) == {"p", "i", "t", "dec", "loop"} and block["loop"] is True
                and len(regs) == len(types) and block["dec"] == f"%{regs[-1]}"
                and block["i"][:-1] == [[r, "copy", f"^{j}"] for j, r in enumerate(regs)]
                and op == "ge" and index == f"%{regs[0]}" and branch == "br" and test == f"%{comparison}"
                and env[stop][1] == "i64", head)
        start, *parts, rank = actual
        state = "(" + ", ".join(parts) + ")"
        if head in self.stack:
            require(head == self.stack[-1] and self.defs[params[0]] == ["wadd", index, 1]
                    and self.defs[params[-1]] == ["wsub", stop, params[0]], ("wrong count or transfer", head))
            self.transfers.add(head)
            return f"(Sum.inr {state})"
        require(type(params[0]) is int and params[0] == 0 and params[-1] == stop,
                ("wrong initial count", head))
        self.loops.add(head)
        i, s = f"ix{head}", f"st{head}"
        local = dict(env)
        local[index] = (i, "i64")
        for j, reg in enumerate(regs[1:-1]):
            at = ".2" * j + (".1" if j+1 < len(parts) else "")
            local[f"%{reg}"] = (s + at, types[j+1])
        # Finish in the caller's result type. A nested failure returns out
        # of every caller, while success can transfer into a surrounding loop.
        finish = emit(done, local, [local[p][0] for p in payload])
        self.stack.append(head)
        advance = emit(more, local, [])
        self.stack.pop()
        ty = " × ".join(map(shape, types[1:-1]))
        return (f"(indexed (S := {ty}) {env[stop][0]} (fun {i} {s} => {advance}) "
                f"(fun {i} {s} => {finish}) {start} {state} {rank})")


SHARED = """
abbrev Dict := String → Option Octets
abbrev Streams := Option (List W)
abbrev Mocks := Streams × Streams × Dict × Dict
abbrev MockRead := Sum String (Mocks × W)
abbrev Read (A : Type) := W → Sum String (A × W)
abbrev WordRead := Octets → Read W
abbrev Pair := W × W
abbrev Branch := W × List Pair
abbrev Term := W × Pair × List Branch × String
abbrev Inst := W × W × W × W × W × String × Octets × W × String × Octets × List Pair
abbrev Block := List W × Bool × Option Pair × Option Pair × List Inst × Term
abbrev Region := Option (List Block)
abbrev Node := Octets × Option String × W × List W × W × W × List Octets × Region × Region × Region × Region × Mocks
abbrev Pool := List (W × List W)
abbrev Reverse := (W × List W) → Option W
abbrev Nodes := Octets → Option Node
abbrev Certs := List (Octets × Octets)
abbrev Decoded := String × Pool × Nodes × Dict × Certs
abbrev Outcome := Sum String Decoded

structure Readers where
  bin_read_u8 : WordRead
  bin_read_u16_le : WordRead
  bin_read_u32_le : WordRead
  bin_read_i64_le : WordRead
  bin_read_uleb128 : WordRead
  bin_byte_u : Octets → W → W
  bin_slice_u : Octets → W → W → Octets
  bin_bytes_lt : Octets → Octets → Bool
  bin_read_raw_str : Octets → Read String
  bin_read_raw_bytes : Octets → Read Octets
  bin_read_slice : Octets → W → W → Sum String (Octets × W)
  sha256_digest : Octets → Octets
  type_pool_init : Pool × Reverse
  type_pool_intern : Pool → Reverse → W → List W → W × Pool × Reverse
  bf_read_type_ref : List W → Octets → Read W
  bf_opcode_arity_map : W → Option W
  bf_decode_opt_region : Octets → W → List W → List String → List Octets → (W → Option W) → Sum String (Region × W)
  bf_decode_mocks : Octets → W → List String → List Octets → MockRead
  ir_region_has_holes : Region → Bool
  hash_verify_module_hashes : Decoded → Sum String Unit

variable {A B : Type}
macro "bindRead" r:term:max k:term : term =>
  `(match ($r) with | .inl e => .inl e | .inr a => ($k) a)

def many (fail : String → R) (read : Read W) (count pos : W) (finish : List W → W → R) : R :=
  required (S := List W × W) count (fun _ s =>
    match read s.2 with
    | .inl e => .inl (fail e)
    | .inr a => .inr (s.1 ++ [a.1],a.2))
    (fun _ s => finish s.1 s.2) 0 ([],pos)

macro "attempt" r:term:max k:term : term =>
  `(match ($r) with | .inl e => .inl (.inl e) | .inr a => ($k) a)

def manyBlobs (fail : String → R) (read : Read Octets) (count pos : W)
    (finish : List Octets → W → R) : R :=
  required (S := List Octets × W) count (fun _ s =>
    match read s.2 with
    | .inl e => .inl (fail e)
    | .inr a => .inr (s.1 ++ [a.1],a.2))
    (fun _ s => finish s.1 s.2) 0 ([],pos)

def manyNames (read : Read String) (count pos : W) (finish : List String → W → Outcome) : Outcome :=
  required (S := List String × W) count (fun _ s =>
    match read s.2 with
    | .inl e => .inl (.inl e)
    | .inr a => .inr (s.1 ++ [a.1],a.2))
    (fun _ s => finish s.1 s.2) 0 ([],pos)
"""


MOCK_SPEC = """
def optionalSequence (env : Readers) (src : Octets) (pos : W)
    (done : Streams → W → MockRead) : MockRead :=
  bindRead (env.bin_read_u8 src pos) fun (tag : Pair) =>
    if tag.1 == 0 then done none tag.2
    else if tag.1 == 1 then
      bindRead (env.bin_read_uleb128 src tag.2) fun (count : Pair) =>
        many Sum.inl (env.bin_read_i64_le src) count.1 count.2 (fun values => done (some values))
    else .inl "E_MODULE_DECODE: invalid mock seq tag"

def dictionary (env : Readers) (src : Octets) (names : List String) (blobs : List Octets)
    (pos : W) (done : Dict → W → MockRead) : MockRead :=
  let index := env.bin_read_uleb128 src
  bindRead (index pos) fun (size : Pair) =>
    required (S := Dict × W) size.1 (fun _ state =>
      match index state.2 with
      | .inl e => .inl (.inl e)
      | .inr key =>
        match readAt names key.1 with
        | none => .inl (.inl "E_MODULE_DECODE: mock StrIdx")
        | some k =>
          match index key.2 with
          | .inl e => .inl (.inl e)
          | .inr value =>
            match readAt blobs value.1 with
            | none => .inl (.inl "E_MODULE_DECODE: mock BlobIdx")
            | some v => .inr (putMap state.1 k v,value.2))
      (fun _ s => done s.1 s.2) 0 (emptyMap,size.2)

def readMocks (env : Readers) (src : Octets) (pos : W)
    (names : List String) (blobs : List Octets) : MockRead :=
  let seq := optionalSequence env src
  let dict := dictionary env src names blobs
  bindRead (env.bin_read_u8 src pos) fun (tag : Pair) =>
    if tag.1 == 0 then .inr ((none,none,emptyMap,emptyMap),tag.2)
    else if tag.1 == 1 then
      seq tag.2 fun first a =>
      seq a fun second b =>
      dict b fun fs c =>
      dict c fun net d =>
        .inr ((first,second,fs,net),d)
    else .inl "E_MODULE_DECODE: invalid mocks tag"

theorem mocksResult (env : Readers) (bytes : Octets) (i : W) (names : List String) (blobs : List Octets) :
    observedMocks env bytes i names blobs = readMocks env bytes i names blobs := by
  unfold observedMocks
  simp only [indexedEquation]
  all_goals rfl
"""


MODULE_SPEC = """
abbrev TypeState := Pool × Reverse × List W × W
abbrev Table := Nodes × Octets × Bool × W
abbrev Directory := Dict × String × W

def typeRow (env : Readers) (p : Octets) (_ : W) (s : TypeState) : Sum Outcome TypeState :=
  let references := s.2.2.1
  attempt (env.bin_read_u8 p s.2.2.2) fun (tag : Pair) =>
    let intern := fun children pos =>
      let entry := env.type_pool_intern s.1 s.2.1 tag.1 children
      Sum.inr (α := Outcome) (entry.2.1,entry.2.2,references ++ [entry.1],pos)
    let args := many (R := Sum Outcome TypeState) (fun e => .inl (.inl e))
                  (env.bf_read_type_ref references p)
    if tag.1.sle 4 then intern [] tag.2
    else if tag.1 == 16 || tag.1 == 17 then
      attempt (env.bin_read_uleb128 p tag.2) fun (arity : Pair) =>
        let least : W := if tag.1 == 17 then 2 else 1
        if least.sle arity.1 && arity.1.sle 255 then args arity.1 arity.2 intern
        else .inl (.inl "E_MODULE_DECODE: invalid tuple/sum arity")
    else if tag.1 == 18 || tag.1 == 19 then
      args (if tag.1 == 18 then 1 else 2) tag.2 intern
    else .inl (.inl "E_MODULE_DECODE: unknown type tag")

def badNode (s : String) : Sum Outcome Table := .inl (.inl s)
def nodeRow (env : Readers) (p : Octets) (refs : List W) (names : List String) (blobs : List Octets)
    (i : W) (s : Table) : Sum Outcome Table :=
  let failure := fun e => Sum.inl (β := Table) (Sum.inl (β := Decoded) e)
  attempt (env.bin_read_slice p s.2.2.2 32) fun (id : Octets × W) =>
  if i == 0 || env.bin_bytes_lt s.2.1 id.1 then
    attempt (env.bin_read_u32_le p id.2) fun (len : Pair) =>
    attempt (env.bin_read_slice p len.2 len.1) fun (body : Octets × W) =>
    let b := body.1
    let region := fun j => env.bf_decode_opt_region b j refs names blobs env.bf_opcode_arity_map
    attempt (env.bin_read_u8 b 0) fun (kind : Pair) =>
    if kind.1.sle 1 then
      attempt (env.bin_read_uleb128 b kind.2) fun (inputs : Pair) =>
      many failure (env.bf_read_type_ref refs b) inputs.1 inputs.2 fun args pos =>
      attempt (env.bf_read_type_ref refs b pos) fun (out : Pair) =>
      attempt (env.bin_read_u8 b out.2) fun (eff : Pair) =>
      if eff.1 &&& 128 == 0 then
        attempt (env.bin_read_uleb128 b eff.2) fun (links : Pair) =>
        manyBlobs failure (fun j => env.bin_read_slice b j 32) links.1 links.2 fun deps start =>
        attempt (region start) fun (r0 : Region × W) =>
        attempt (region r0.2) fun (r1 : Region × W) =>
        attempt (region r1.2) fun (r2 : Region × W) =>
        attempt (region r2.2) fun (r3 : Region × W) =>
        attempt (env.bf_decode_mocks b r3.2 names blobs) fun (mocks : Mocks × W) =>
        if mocks.2 == sizeW b then
          let holes := env.ir_region_has_holes
          let partialNode := (holes r0.1 || holes r1.1) || (holes r2.1 || holes r3.1)
          let node : Node := (id.1,none,kind.1,args,out.1,eff.1,deps,r0.1,r1.1,r2.1,r3.1,mocks.1)
          .inr (putMap s.1 id.1 node,id.1,s.2.2.1 || partialNode,body.2)
        else badNode "E_MODULE_DECODE: trailing bytes in node body"
      else badNode "E_MODULE_DECODE: unknown effect bitmask"
    else badNode "E_MODULE_DECODE: unknown node kind"
  else badNode "E_MODULE_DECODE: Node Table not strictly sorted"

def aliasRow (env : Readers) (p : Octets) (names : List String) (nodes : Nodes)
    (i : W) (s : Directory) : Sum Outcome Directory :=
  attempt (env.bin_read_uleb128 p s.2.2) fun (index : Pair) =>
  match readAt names index.1 with
  | none => .inl (.inl "E_MODULE_DECODE: alias StrIdx")
  | some key =>
    if i == 0 || env.bin_bytes_lt (encodeUtf8 s.2.1) (encodeUtf8 key) then
      attempt (env.bin_read_slice p index.2 32) fun (target : Octets × W) =>
      match nodes target.1 with
      | none => .inl (.inl "E_MODULE_DECODE: alias targets missing NodeId")
      | some _ => .inr (putMap s.1 key target.1,key,target.2)
    else .inl (.inl "E_MODULE_DECODE: Alias Directory not strictly sorted")

def certRow (env : Readers) (p : Octets) (nodes : Nodes)
    (_ : W) (s : Certs × W) : Sum Outcome (Certs × W) :=
  attempt (env.bin_read_slice p s.2 32) fun (id : Octets × W) =>
  match nodes id.1 with
  | none => .inl (.inl "E_MODULE_DECODE: cert targets missing NodeId")
  | some _ =>
    attempt (env.bin_read_raw_bytes p id.2) fun (cert : Octets × W) =>
      .inr (s.1 ++ [(id.1,cert.1)],cert.2)

def finalize (env : Readers) (len flags : W) (name : String) (types : Pool) (nodes : Table)
    (aliases : Dict) (s : Certs × W) : Outcome :=
  if s.2 == len then
    if ((flags &&& 1) != 0) == nodes.2.2.1 then
      let m := (name,types,nodes.1,aliases,s.1)
      bindRead (env.hash_verify_module_hashes m) fun _ => .inr m
    else .inl "E_MODULE_DECODE: PARTIAL flag disagrees with holes"
  else .inl "E_MODULE_DECODE: trailing bytes in payload"

def directory (env : Readers) (p : Octets) (len flags : W) (name : String) (types : Pool)
    (names : List String) (nodes : Table) : Outcome :=
  bindRead (env.bin_read_uleb128 p nodes.2.2.2) fun (aliases : Pair) =>
    required aliases.1 (aliasRow env p names nodes.1) (fun _ s =>
      let finish := finalize env len flags name types nodes s.1
      if (flags &&& 2) != 0 then
        bindRead (env.bin_read_uleb128 p s.2.2) fun (certs : Pair) =>
          required certs.1 (certRow env p nodes.1) (fun _ => finish) 0 ([],certs.2)
      else finish ([],s.2.2)) 0 (emptyMap,"",aliases.2)

def contents (env : Readers) (p : Octets) (len flags : W) : Outcome :=
  let count := env.bin_read_uleb128 p
  bindRead (env.bin_read_u32_le p 0) fun (version : Pair) =>
  if version.1 == 2 then
    bindRead (env.bin_read_raw_str p 4) fun (name : String × W) =>
    bindRead (count name.2) fun (types : Pair) =>
    let init := env.type_pool_init
    required types.1 (typeRow env p) (fun _ s =>
      bindRead (count s.2.2.2) fun (strs : Pair) =>
      manyNames (env.bin_read_raw_str p) strs.1 strs.2 fun names start =>
      bindRead (count start) fun (bs : Pair) =>
      manyBlobs Sum.inl (env.bin_read_raw_bytes p) bs.1 bs.2 fun blobs next =>
      bindRead (count next) fun (table : Pair) =>
      required table.1 (nodeRow env p s.2.2.1 names blobs)
        (fun _ => directory env p len flags name.1 s.1 names) 0 (emptyMap,[],false,table.2))
      0 (init.1,init.2,[],types.2)
  else .inl "E_IR_VERSION: expected IR version 2"

def readModule (env : Readers) (src : Octets) : Outcome :=
  let size := sizeW src
  let slice := env.bin_slice_u src
  if (48 : W).sle size then
    if slice 0 7 == [66,65,73,70,65,73,0] then
      if env.bin_byte_u src 7 == 2 then
        bindRead (env.bin_read_u16_le src 8) fun (flags : Pair) =>
        bindRead (env.bin_read_u16_le src 10) fun (reserved : Pair) =>
        if (flags.1 &&& 65532) != 0 || reserved.1 != 0 then
          .inl "E_MODULE_DECODE: invalid header flags or reserved"
        else
          bindRead (env.bin_read_u32_le src 12) fun (len : Pair) =>
          if size == 48 + len.1 then
            let payload := slice 48 size
            if slice 16 48 == env.sha256_digest payload then contents env payload len.1 flags.1
            else .inl "E_MODULE_INTEGRITY: SHA-256 mismatch"
          else .inl "E_MODULE_LENGTH: payload length mismatch"
      else .inl "E_MODULE_VERSION: expected format version 2"
    else .inl "E_MODULE_MAGIC: invalid BAIFAI magic"
  else .inl "E_MODULE_TRUNCATED: header < 48 bytes"

theorem moduleResult (env : Readers) (src : Octets) :
    observedModule env src = readModule env src := by
  unfold observedModule
  simp only [indexedEquation]
  all_goals rfl

-- Substitute the checked mock result at each actual node decoding call.
theorem combinedResult (env : Readers) (src : Octets) :
    observedModule { env with bf_decode_mocks := observedMocks env } src =
      readModule { env with bf_decode_mocks := readMocks env } src := by
  have mocks : observedMocks env = readMocks env := by
    funext bytes pos names blobs
    exact mocksResult env bytes pos names blobs
  rw [moduleResult,mocks]
"""


def kernel_test(folder, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK, INDEXED, SHARED]
    for name, signature, spec, count in [
        (MOCKS, "observedMocks (env : Readers) (x0 : Octets) (x1 : W) "
         "(x2 : List String) (x3 : List Octets) : MockRead", MOCK_SPEC, 4),
        (MODULE, "observedModule (env : Readers) (x0 : Octets) : Outcome", MODULE_SPEC, 9),
    ]:
        fn = nodes[name]
        counted = Counted(fn)
        body, deps = projection(fn, refs, indexed=counted)
        require(len(counted.loops) == count and counted.loops == counted.transfers and not counted.stack,
                ("missing or incomplete decoder loop", name, counted.loops, counted.transfers))
        bindings = "".join(f"let {ident(d['bind'])} := env.{ident(d['bind'])}; " for d in deps)
        lines.extend([f"def {signature} := {bindings}{body}", spec])
    claims = {"advancement", "answer", "indexedEquation", "mocksResult", "moduleResult", "combinedResult"}
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(folder, "BinaryEquations", lines, claims, "guarded_counted_sections_over_typed_readers")

def pack(payload, flags=0):
    return (b"BAIFAI\0\x02" + flags.to_bytes(4, "little") + len(payload).to_bytes(4, "little")
            + sha256(payload).digest() + payload)


def examples():
    cases = {}

    def mocks(label, raw, expected, start=0):
        args = f'b"{raw.hex()}" {start} (list S "x" "y") (list Bytes b"aa" b"bb")'
        cases[label] = f'(assert (== (@{MOCKS} {args}) {expected}))'

    mocks("absent", b"\x00", f"(ok MockResult (tup {MOCK} 1))")
    raw = (b"\xff\x01\x01\x02" + (1).to_bytes(8, "little") + (-42).to_bytes(8, "little", signed=True)
           + bytes.fromhex("01000200000001010100"))
    sequences = "(some (+ U [I]) (list I 1 -42)) (some (+ U [I]) (list_new I))"
    maps = '(map_put (map_new S Bytes) "x" b"bb") (map_put (map_new S Bytes) "y" b"aa")'
    mocks("full", raw, f"(ok MockResult (tup (tup {sequences} {maps}) {len(raw)}))", 1)
    for tag, data, error in [
        ("badTag","02","invalid mocks tag"), ("badSeq","0102","invalid mock seq tag"),
        ("badSecond","010002","invalid mock seq tag"), ("shortWord","010101ff","u16 EOF"),
        ("missingName","0100000102","mock StrIdx"), ("missingBlob","010000010002","mock BlobIdx"),
        ("missingNet","010000000102","mock StrIdx"),
    ]:
        mocks(tag, bytes.fromhex(data), f'(err MockResult "E_MODULE_DECODE: {error}")')

    pool = "(list Index " + " ".join(f"(tup {i} (list_new I))" for i in range(5)) + ")"
    certs = "(list_new Certificate)"
    src = bytes.fromhex(BINARY)
    payload = src[48:]
    require(pack(payload) == src and payload[24:56] == payload[80:112], "changed identity module fixture")
    node_id = f'b"{payload[24:56].hex()}"'
    # Wire operand 04 00 denotes the first parameter, operand tag 3 in IR.
    require(payload[75:77] == b"\x04\x00", "identity operand changed")
    block = ('(tup (list_new I) false (none O<Pair>) (none O<Pair>) (list_new Inst) '
             '(tup 0 (tup 3 0) (list_new Br) ""))')
    region = f"(some Region (list Block {block}))"
    node = (f'(tup {node_id} (none O<S>) 0 (list I 2) 2 0 (list_new Bytes) '
            f'(none Region) (none Region) (none Region) {region} {MOCK})')
    table = f"(map_put (map_new Bytes Node) {node_id} {node})"
    aliases = f'(map_put (map_new S Bytes) "example" {node_id})'

    def binary(label, raw, expected):
        cases[label] = f'(assert (== (@{MODULE} b"{raw.hex()}") {expected}))'

    binary("identity", src, f'(ok ModuleResult (tup "reader" {pool} {table} {aliases} {certs}))')
    certData = payload + b"\x01" + payload[24:56] + b"\x02\xaa\xbb"
    withCert = f'(list Certificate (tup {node_id} b"aabb"))'
    binary("certified", pack(certData,2), f'(ok ModuleResult (tup "reader" {pool} {table} {aliases} {withCert}))')
    # Two primitive types, a tuple of those entries and a list of that tuple.
    nested = bytes.fromhex("02000000017004020310020001120202013101320201aa01bb0000")
    extended = pool[:-1] + " (tup 16 (list I 2 3)) (tup 18 (list I 5)))"
    binary("nested", pack(nested), f'(ok ModuleResult (tup "p" {extended} (map_new Bytes Node) '
                                   f'(map_new S Bytes) {certs}))')
    doubled = payload[:23]+b"\x02"+payload[24:78]+payload[24:56]
    padded = payload[:56]+b"\x13"+payload[57:78]+b"\x00"+payload[78:]
    for tag, raw, error in [
        ("empty", b"", "E_MODULE_TRUNCATED: header < 48 bytes"),
        ("magic", b"x"+src[1:], "E_MODULE_MAGIC: invalid BAIFAI magic"),
        ("version", src[:7]+b"\x01"+src[8:], "E_MODULE_VERSION: expected format version 2"),
        ("flags", pack(payload,4), "E_MODULE_DECODE: invalid header flags or reserved"),
        ("reserved", pack(payload,1 << 16), "E_MODULE_DECODE: invalid header flags or reserved"),
        ("length", src[:-1], "E_MODULE_LENGTH: payload length mismatch"),
        ("integrity", src[:16]+bytes(32)+payload, "E_MODULE_INTEGRITY: SHA-256 mismatch"),
        ("ir", pack(b"\x01"+payload[1:]), "E_IR_VERSION: expected IR version 2"),
        ("badType", pack(payload[:12]+b"\x1f"), "E_MODULE_DECODE: unknown type tag"),
        ("badTuple", pack(payload[:12]+b"\x11\x01"), "E_MODULE_DECODE: invalid tuple/sum arity"),
        ("nodeOrder", pack(doubled), "E_MODULE_DECODE: Node Table not strictly sorted"),
        ("nodePadding", pack(padded), "E_MODULE_DECODE: trailing bytes in node body"),
        ("nodeMocks", pack(payload[:77]+b"\x02"+payload[78:]), "E_MODULE_DECODE: invalid mocks tag"),
        ("badNode", pack(payload[:60]+b"\x02"+payload[61:]), "E_MODULE_DECODE: unknown node kind"),
        ("badEff", pack(payload[:64]+b"\x80"+payload[65:]), "E_MODULE_DECODE: unknown effect bitmask"),
        ("aliasName", pack(payload[:79]+b"\x01"), "E_MODULE_DECODE: alias StrIdx"),
        ("aliasTarget", pack(payload[:80]+bytes(32)), "E_MODULE_DECODE: alias targets missing NodeId"),
        ("certificate", pack(payload+b"\x01"+bytes(32),2), "E_MODULE_DECODE: cert targets missing NodeId"),
        ("trailing", pack(payload+b"\x00"), "E_MODULE_DECODE: trailing bytes in payload"),
        ("partial", pack(payload,1), "E_MODULE_DECODE: PARTIAL flag disagrees with holes"),
    ]:
        binary(tag, raw, f'(err ModuleResult "{error}")')
    return cases


def subjects(view):
    require(not view["partial"] and view["ir_version"] == 2, "partial binary decoder")
    result = {n["bind"]: n for n in view["declarations"] if n.get("bind") in PINS}
    for name, pin in PINS.items():
        fn = result[name]
        require(set(fn) == {"bind","k","eff","in","out","body","node_id"}
                and fn["k"] == "fn" and not fn["eff"] and view["aliases"][name] == "#" + pin
                and fn["node_id"] == pin, name)
    return result


def exercise(run, path, pid, cases, fail=False):
    out = run("run", path, "--no-cache", fail=fail)
    rows = out["tests"]
    require(out["program_id"] == pid and out["success"] is not fail and len(rows) == len(cases)
            and {r["name"] for r in rows} == set(cases), "missing decoder test")
    for row in rows:
        require(row["status"] == "failed" and row["diagnostic"]["code"] == "E_TEST_ASSERT"
                if fail else row["status"] == "passed", row)


MUTANTS = {
    "absent": (MOCKS, 11, 3, "$1"),
    "full": (MOCKS, 127, 4, "%125"),
    "badSeq": (MOCKS, 28, 2, "other sequence error"),
    "missingName": (MOCKS, 100, 2, "other name error"),
    "identity": (MODULE, 340, 3, "%303"),
    "certified": (MODULE, 371, 2, "%370"),
    "flags": (MODULE, 21, 3, 0),
    "nested": (MODULE, 87, 3, "%62"),
    "badTuple": (MODULE, 100, 3, 1),
    "trailing": (MODULE, 345, 3, "%344"),
}


def mutate(fn, tag):
    name, reg, field, value = MUTANTS[tag]
    changed = deepcopy(fn)
    changed["bind"] = "wrong." + tag
    ins, = [i for b in changed["body"]["b"] for i in b["i"] if i[0] == reg]
    require(name == fn["bind"] and ins[field] != value, ("unchanged decoder mutation", tag))
    ins[field] = value
    return changed


def controls(run, guest, folder, raw, nodes):
    doc = run("inspect", raw, "--source")
    rows = [n for n in doc["declarations"] if n["k"] != "test"]
    defs = {n["bind"]: n for n in rows if n.get("bind") in PINS}
    for test in doc["declarations"]:
        tag = test.get("bind")
        if test["k"] == "test" and tag in MUTANTS:
            name = MUTANTS[tag][0]
            call, = [i for b in test["body"]["b"] for i in b["i"] if i[1] == "call"]
            require(call[2] == "@" + name, tag)
            call[2] = "@wrong." + tag
            rows.extend([mutate(defs[name], tag), test])
    doc["declarations"] = rows
    src, bad = folder / "wrong.json", folder / "wrong.bf"
    src.write_text(json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n")
    built = run("self-build", src, bad, "--compiler", guest, "--cross-check")
    view = run("inspect", bad)
    require(built["success"] and built["cross_checked"] and built["compiler_sha256"] == digest(guest)
            and built["wire_sha256"] == digest(src) and built["sha256"] == digest(bad)
            and built["program_id"] == view["program_id"] and subjects(view) == nodes,
            "incomplete wrong decoder build")
    for tag, (name, *_) in MUTANTS.items():
        actual, = [f for f in view["declarations"] if f.get("bind") == "wrong." + tag]
        require(actual["node_id"] != PINS[name] and
                actual == dict(mutate(nodes[name], tag), node_id=actual["node_id"]), tag)
    exercise(run, bad, view["program_id"], MUTANTS, fail=True)
    return dict(program_id=view["program_id"], wrong_sha256=digest(bad), rejected=sorted(MUTANTS))


def check_binary(cli, guest, root, module, lean, guarded):
    folder = root / "binary"
    folder.mkdir(exist_ok=True)
    image = root / "guarded" / "progress.bf"
    require(guarded["strict"] == "proven" and guarded["program_id"] == PROGRAM
            and guarded["candidate_sha256"] == digest(image) == IMAGE
            and all(guarded["proved_functions"][n] == pin and module["aliases"][n] != "#" + pin
                    for n,pin in PINS.items()), "stale guarded decoders")

    def run(*args, fail=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest), LEAN_NUM_THREADS="1"), timeout=120)
        row = json.loads(proc.stdout)
        require(proc.returncode == int(fail) and not row.get("omitted"),
                (args, str(row.get("diagnostics") or [t["name"] for t in row.get("tests", [])
                                                       if t["status"] == "failed"])[:900]))
        return row

    view = run("inspect", image)
    require(view["program_id"] == PROGRAM, "changed binary decoder image")
    nodes = {n["bind"]: n for n in view["declarations"] if n.get("bind") and n["k"] == "fn"}
    require({name: fn["node_id"] for name, fn in nodes.items()} == guarded["proved_functions"],
            "incomplete strict decoder closure")
    expected = subjects(view)
    cases = examples()
    code = ['!bf2 binary', '!use "progress.bf" (@bf.decode_mocks @bf.decode_module)', TYPES,
            'type Certificate = (* Bytes Bytes)', 'type MockResult = (+ S (* Mocks I))',
            'type ModuleResult = (+ S (* S [Index] {Bytes Node} {S Bytes} [Certificate]))']
    code.extend(f"test {tag}: {assertion}" for tag, assertion in cases.items())
    src, raw = folder / "sample.bfc", folder / "sample.bf"
    src.write_text("\n".join(code)+"\n")
    build = run("assemble", src, raw, "--link", image)
    checked = run("inspect", raw)
    require(build["success"] and not build["diagnostics"] and build["guest"]["cross_checked"]
            and build["guest"]["compiler_sha256"] == digest(guest)
            and build["guest"]["sha256"] == digest(raw) and subjects(checked) == expected
            and build["guest"]["program_id"] == checked["program_id"] == build["program_id"],
            "changed linked binary decoder")
    exercise(run, raw, checked["program_id"], cases)
    refused = controls(run, guest, folder, raw, expected)
    kernel = kernel_test(folder, nodes) if lean else None
    return dict(covered=PINS if kernel else {}, kernel=kernel, program_id=PROGRAM,
                candidate_sha256=IMAGE, harness_sha256=digest(Path(__file__)), fixture_sha256=digest(src),
                examples=len(cases), tested_program_id=checked["program_id"], controls=refused)
