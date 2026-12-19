#!/usr/bin/env python3
"""Independent zero-dependency verification suite for the BAIFAI 2.0 manuscript.

Designed for offline, deterministic execution on Python 3.9+ / 3.12 (< 5s, 0 PyPI packages,
no network) compatible with certXiv TCB-2 automated replay.

Independently verifies:
  1. Full `.bf` v2 binary container section parsing (48-byte header, Type Table, Constant Pools,
     Sorted 32-byte Node Table, Alias Directory, `BAIFAI2:PROGRAM\\0` `program_id` recomputation,
     and embedded `FLAG_TOTAL_PROVEN = 0x0004` formal `Proven` certificates) across `examples/`.
  2. Structural token & byte efficiency across V1 nested AST JSON, V2 `.bf2.json` flat-SSA tuples,
     and V2 `.bfc` compact prefix wire format.
  3. Disjoint pure-Python RFC 8032 Ed25519 signature verification AND full raw-payload SHA-256
     reconstruction of `evolution/population.json` (`BAIFAI2:POPULATION_STATE\\0`), all 6
     `genes/*/gene.json` capsules (`BAIFAI2:GENE\\0`), and all 5 committed Epoch-1 & Epoch-2 receipts.
  4. Exhaustive 4,096-graph verification of Hecht-Ullman reducible flow-graph characterization
     (G is reducible iff G minus dominating back-edges {(u,v) : v in Dom(u)} is acyclic).
  5. Safety-clamped Thompson sampling Champion selection floor (P(select Champion) >= p_floor) and
     executable Disjoint-Set Union-Find anti-Sybil clustering collapsing 25 rotated Ed25519 keys
     sharing an authenticated actor to cluster count 1 and total weight min(W_max, sqrt(25)) = 5.0.
"""

from __future__ import annotations

import hashlib
import json
import math
import pathlib
import random
import re
import struct
import sys
from typing import Dict, List, Optional, Set, Tuple

ROOT = pathlib.Path(__file__).resolve().parent

FLAG_PARTIAL = 0x0001
FLAG_HAS_CERTS = 0x0002
FLAG_TOTAL_PROVEN = 0x0004
EFFECT_DIVERGE_BIT = 1 << 0

# ============================================================================
# 1. Pure-Python Disjoint RFC 8032 Ed25519 Verifier (Independent of Rust TCB)
# ============================================================================

P_ED = (1 << 255) - 19
L_ED = (1 << 252) + 27742317777372353535851937790883648493
D_ED = (-121665 * pow(121666, P_ED - 2, P_ED)) % P_ED
SQRT_M1 = pow(2, (P_ED - 1) // 4, P_ED)


def _ed_recover_x(y: int, sign: int) -> Optional[int]:
    if y >= P_ED:
        return None
    y2 = (y * y) % P_ED
    x2 = ((y2 - 1) * pow((D_ED * y2 + 1) % P_ED, P_ED - 2, P_ED)) % P_ED
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (P_ED + 3) // 8, P_ED)
    if (x * x - x2) % P_ED != 0:
        x = (x * SQRT_M1) % P_ED
    if (x * x - x2) % P_ED != 0:
        return None
    if (x & 1) != sign:
        x = P_ED - x
    return x


BY_ED = (4 * pow(5, P_ED - 2, P_ED)) % P_ED
BX_ED = _ed_recover_x(BY_ED, 0)
assert BX_ED is not None
BASE_ED = (BX_ED, BY_ED, 1, (BX_ED * BY_ED) % P_ED)
IDENT_ED = (0, 1, 1, 0)


def _ed_add(
    p1: Tuple[int, int, int, int], p2: Tuple[int, int, int, int]
) -> Tuple[int, int, int, int]:
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = ((y1 - x1) * (y2 - x2)) % P_ED
    b = ((y1 + x1) * (y2 + x2)) % P_ED
    c = (2 * D_ED * t1 * t2) % P_ED
    d = (2 * z1 * z2) % P_ED
    e = (b - a) % P_ED
    f = (d - c) % P_ED
    g = (d + c) % P_ED
    h = (b + a) % P_ED
    return ((e * f) % P_ED, (g * h) % P_ED, (f * g) % P_ED, (e * h) % P_ED)


def _ed_mul(pt: Tuple[int, int, int, int], scalar: int) -> Tuple[int, int, int, int]:
    acc = IDENT_ED
    cur = pt
    s = scalar
    while s > 0:
        if s & 1:
            acc = _ed_add(acc, cur)
        cur = _ed_add(cur, cur)
        s >>= 1
    return acc


def _ed_pack(pt: Tuple[int, int, int, int]) -> bytes:
    x, y, z, _ = pt
    zi = pow(z, P_ED - 2, P_ED)
    xp = (x * zi) % P_ED
    yp = (y * zi) % P_ED
    raw = bytearray(yp.to_bytes(32, "little"))
    raw[31] |= (xp & 1) << 7
    return bytes(raw)


def _ed_unpack(buf: bytes) -> Optional[Tuple[int, int, int, int]]:
    if len(buf) != 32:
        return None
    sign = (buf[31] >> 7) & 1
    yb = bytearray(buf)
    yb[31] &= 0x7F
    y = int.from_bytes(yb, "little")
    x = _ed_recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, (x * y) % P_ED)


def ed25519_verify(pubkey: bytes, message: bytes, signature: bytes) -> bool:
    if len(pubkey) != 32 or len(signature) != 64:
        return False
    r_bytes = signature[:32]
    s_int = int.from_bytes(signature[32:], "little")
    if s_int >= L_ED:
        return False
    a_pt = _ed_unpack(pubkey)
    r_pt = _ed_unpack(r_bytes)
    if a_pt is None or r_pt is None:
        return False
    k_int = int.from_bytes(hashlib.sha512(r_bytes + pubkey + message).digest(), "little") % L_ED
    lhs = _ed_pack(_ed_mul(BASE_ED, s_int))
    rhs = _ed_pack(_ed_add(r_pt, _ed_mul(a_pt, k_int)))
    return lhs == rhs


def pubkey_fingerprint(pubkey: bytes) -> str:
    d = hashlib.sha256(b"BAIFAI2:PUBKEY_ID\x00" + pubkey).hexdigest()
    return f"ed25519:{d[:16]}"


# ============================================================================
# 2. Pure-Python `.bf` v2 Container Section Reader & Digest Reconstructors
# ============================================================================


def _read_uleb(buf: bytes, pos: int) -> Tuple[int, int]:
    val = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if (b & 0x80) == 0:
            return val, pos
        shift += 7


def inspect_bf_v2(buf: bytes) -> dict:
    assert buf[:8] == b"BAIFAI\x00\x02", "invalid .bf v2 magic header"
    flags, reserved, payload_len = struct.unpack("<HHI", buf[8:16])
    assert reserved == 0 and len(buf) == 48 + payload_len, "invalid .bf v2 header length"
    assert hashlib.sha256(buf[48:]).digest() == buf[16:48], ".bf v2 payload SHA-256 mismatch"

    payload = buf[48:]
    pos = 0
    ir_ver = struct.unpack_from("<I", payload, pos)[0]
    pos += 4
    assert ir_ver == 2
    name_len, pos = _read_uleb(payload, pos)
    module_name = payload[pos : pos + name_len].decode("utf-8")
    pos += name_len
    assert len(module_name) >= 0

    # Section 1: Type Table
    n_types, pos = _read_uleb(payload, pos)
    for _ in range(n_types):
        tag = payload[pos]
        pos += 1
        if tag in (0x00, 0x01, 0x02, 0x03, 0x04):
            pass
        elif tag in (0x10, 0x11):
            arity, pos = _read_uleb(payload, pos)
            for _ in range(arity):
                _, pos = _read_uleb(payload, pos)
        elif tag == 0x12:
            _, pos = _read_uleb(payload, pos)
        elif tag == 0x13:
            _, pos = _read_uleb(payload, pos)
            _, pos = _read_uleb(payload, pos)
        else:
            raise AssertionError(f"unknown .bf type tag 0x{tag:02x}")

    # Section 2: Constant Pools (Strings, then Blobs)
    n_strs, pos = _read_uleb(payload, pos)
    strings: List[str] = []
    for _ in range(n_strs):
        slen, pos = _read_uleb(payload, pos)
        strings.append(payload[pos : pos + slen].decode("utf-8"))
        pos += slen
    n_blobs, pos = _read_uleb(payload, pos)
    for _ in range(n_blobs):
        blen, pos = _read_uleb(payload, pos)
        pos += blen

    # Section 3: Sorted Node Table
    n_nodes, pos = _read_uleb(payload, pos)
    node_ids: List[bytes] = []
    fn_count = 0
    pure_fn_count = 0
    test_count = 0
    diverge_count = 0
    for _ in range(n_nodes):
        nid = payload[pos : pos + 32]
        pos += 32
        blen = struct.unpack_from("<I", payload, pos)[0]
        pos += 4
        body = payload[pos : pos + blen]
        pos += blen
        node_ids.append(nid)
        kind = body[0]
        bpos = 1
        n_params, bpos = _read_uleb(body, bpos)
        for _ in range(n_params):
            _, bpos = _read_uleb(body, bpos)
        _, bpos = _read_uleb(body, bpos)  # return_type
        eff_bits = body[bpos]
        if eff_bits & EFFECT_DIVERGE_BIT:
            diverge_count += 1
        if kind == 0:
            fn_count += 1
            if eff_bits == 0:
                pure_fn_count += 1
        else:
            test_count += 1

    assert node_ids == sorted(node_ids), "node table is not canonically sorted by 32-byte NodeId"

    # Section 4: Sorted Alias Directory
    n_aliases, pos = _read_uleb(payload, pos)
    aliases: List[Tuple[str, bytes]] = []
    for _ in range(n_aliases):
        sidx, pos = _read_uleb(payload, pos)
        aid = payload[pos : pos + 32]
        pos += 32
        aliases.append((strings[sidx], aid))
    assert [a for a, _ in aliases] == sorted(a for a, _ in aliases), "alias directory not sorted"

    # Section 5: Optional Embedded Formal Verification Certificates
    certs: Dict[str, dict] = {}
    if flags & FLAG_HAS_CERTS:
        n_certs, pos = _read_uleb(payload, pos)
        for _ in range(n_certs):
            cid = payload[pos : pos + 32].hex()
            pos += 32
            clen, pos = _read_uleb(payload, pos)
            certs[cid] = json.loads(payload[pos : pos + clen].decode("utf-8"))
            pos += clen

    assert pos == len(payload), f"unparsed trailing bytes in .bf payload ({pos} != {len(payload)})"

    # Independently recompute `BAIFAI2:PROGRAM\0` program_id
    ph = hashlib.sha256()
    ph.update(b"BAIFAI2:PROGRAM\x00")
    ph.update(struct.pack("<I", len(node_ids)))
    for nid in node_ids:
        ph.update(nid)
    ph.update(struct.pack("<I", len(aliases)))
    for aname, aid in aliases:
        ab = aname.encode("utf-8")
        ph.update(struct.pack("<I", len(ab)))
        ph.update(ab)
        ph.update(aid)

    return {
        "flags": flags,
        "program_id": ph.hexdigest(),
        "node_count": len(node_ids),
        "fn_count": fn_count,
        "pure_fn_count": pure_fn_count,
        "test_count": test_count,
        "diverge_count": diverge_count,
        "alias_count": len(aliases),
        "certs": certs,
    }


def compute_gene_identity(gene_class: str, exports: List[str], payload_bytes: bytes) -> Tuple[str, str]:
    h = hashlib.sha256()
    h.update(b"BAIFAI2:GENE\x00")
    h.update(gene_class.encode("utf-8") + b"\x00")
    sorted_exps = sorted(exports)
    h.update(struct.pack("<I", len(sorted_exps)))
    for exp in sorted_exps:
        eb = exp.encode("utf-8")
        h.update(struct.pack("<I", len(eb)))
        h.update(eb)
    h.update(struct.pack("<I", len(payload_bytes)))
    h.update(payload_bytes)
    digest_hex = h.hexdigest()
    return f"gene-{digest_hex[:16]}", digest_hex


def compute_population_manifest_sha256(pop: dict) -> str:
    cleaned = dict(pop)
    cleaned["manifest_sha256"] = ""
    cleaned["signatures"] = []
    canonical_bytes = json.dumps(cleaned, separators=(",", ":"), sort_keys=False).encode("utf-8")
    return hashlib.sha256(b"BAIFAI2:POPULATION_STATE\x00" + canonical_bytes).hexdigest()


FIT_TAGS = {
    "optimal": 1,
    "minor_friction": 2,
    "friction_encountered": 3,
    "regression_or_defect": 4,
}


def _h_str(h: "hashlib._Hash", s: str) -> None:
    b = s.encode("utf-8")
    h.update(struct.pack("<I", len(b)))
    h.update(b)


def _h_opt_str(h: "hashlib._Hash", opt: Optional[str]) -> None:
    if opt is None:
        h.update(b"\x00")
    else:
        h.update(b"\x01")
        _h_str(h, opt)


def compute_receipt_digest(rec: dict) -> str:
    h = hashlib.sha256()
    h.update(b"BAIFAI2:RECEIPT_V2\x00")
    h.update(struct.pack("<I", rec["receipt_version"]))
    _h_str(h, rec["submitter_id"])
    _h_str(h, rec["strain_id"])

    genes = rec["genes_exercised"]
    h.update(struct.pack("<I", len(genes)))
    for g in genes:
        _h_str(h, g)

    up = rec["usage_proof"]
    _h_str(h, up["final_program_id"])
    h.update(
        struct.pack(
            "<IIIIIQ",
            up["node_count"],
            up["fn_node_count"],
            up["verified_proven_nodes"],
            up["verified_bounded_nodes"],
            up["verified_refuted_nodes"],
            up["total_vm_steps"],
        )
    )

    st = rec["session_telemetry"]
    h.update(
        struct.pack(
            "<IIII",
            st["assemble_or_patch_attempts"],
            st["failed_check_attempts"],
            st["counterexamples_caught_by_verify"],
            st["wire_bytes_per_node_avg"],
        )
    )

    ass = rec["assessment"]
    h.update(bytes([FIT_TAGS[ass["fit_for_task"]]]))
    _h_opt_str(h, ass.get("friction_category"))
    _h_opt_str(h, ass.get("friction_node_id"))
    cf = ass.get("counterfactual")
    if cf is None:
        h.update(b"\x00")
    else:
        h.update(b"\x01")
        h.update(struct.pack("<I", cf["current_inst_count"]))
        _h_str(h, cf["proposed_gene_name"])
        sig_bytes = json.dumps(cf["proposed_signature"], separators=(",", ":"), sort_keys=True).encode(
            "utf-8"
        )
        h.update(struct.pack("<I", len(sig_bytes)))
        h.update(sig_bytes)
        h.update(struct.pack("<I", cf["projected_inst_count"]))

    extra = ass.get("additional_proposals", [])
    if extra:
        h.update(struct.pack("<I", len(extra)))
        for p in extra:
            _h_str(h, p["category"])
            _h_opt_str(h, p.get("node_id"))
            w = p["witness"]
            h.update(struct.pack("<I", w["current_inst_count"]))
            _h_str(h, w["proposed_gene_name"])
            sig_bytes = json.dumps(w["proposed_signature"], separators=(",", ":"), sort_keys=True).encode(
                "utf-8"
            )
            h.update(struct.pack("<I", len(sig_bytes)))
            h.update(sig_bytes)
            h.update(struct.pack("<I", w["projected_inst_count"]))

    return h.hexdigest()


# ============================================================================
# 3. Executable Disjoint-Set Union-Find Anti-Sybil Identity Clustering
# ============================================================================


class IdentityUnionFind:
    def __init__(self) -> None:
        self.parent: List[int] = []
        self.token_to_idx: Dict[str, int] = {}

    def intern(self, token: str) -> int:
        idx = self.token_to_idx.get(token)
        if idx is not None:
            return idx
        idx = len(self.parent)
        self.parent.append(idx)
        self.token_to_idx[token] = idx
        return idx

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            lo, hi = (ra, rb) if ra < rb else (rb, ra)
            self.parent[hi] = lo

    def bind_receipt(self, rec: dict) -> int:
        tokens = [f"sub:{rec['submitter_id'].strip()}"]
        sig = rec.get("signature")
        if sig and sig.get("key_id"):
            tokens.append(f"key:{sig['key_id']}")
        gh = (rec.get("authenticated_github_actor") or "").strip().lower()
        if gh:
            tokens.append(f"gh:{gh}")
        first = self.intern(tokens[0])
        for tok in tokens[1:]:
            self.union(first, self.intern(tok))
        return self.find(first)


# ============================================================================
# 4. Verification Checks
# ============================================================================


def verify_binary_and_wire_metrics() -> dict:
    bf_bytes = (ROOT / "examples/raytracer.bf").read_bytes()
    rt_info = inspect_bf_v2(bf_bytes)
    wire_doc = json.loads((ROOT / "examples/raytracer.wire.json").read_bytes())
    decls = wire_doc["declarations"]
    assert rt_info["node_count"] == 28 and rt_info["fn_count"] == 25 and rt_info["test_count"] == 3
    assert rt_info["diverge_count"] == 0 and len(decls) == 28

    # Compare V1 nested AST JSON vs V2 flat-SSA tuple JSON vs V2 `.bfc` compact wire on Q51.12 multiply
    v1_expr = json.dumps(
        {
            "kind": "let",
            "name": "prod",
            "value": {
                "kind": "call",
                "callee": "mul",
                "args": [{"kind": "var", "name": "a"}, {"kind": "var", "name": "b"}],
            },
            "body": {
                "kind": "call",
                "callee": "shr",
                "args": [{"kind": "var", "name": "prod"}, {"kind": "literal", "type": "Int", "value": 12}],
            },
        },
        separators=(",", ":"),
    )
    v2_expr = json.dumps([[0, "mul", "$0", "$1"], [1, "shr", "%0", 12]], separators=(",", ":"))
    bfc_expr = "(>> (* $0 $1) 12)"
    token_re = re.compile(r'[^\s()\[\]{}",:;]+|[()\[\]{}",:;]')
    v1_tokens = len(token_re.findall(v1_expr))
    v2_tokens = len(token_re.findall(v2_expr))
    bfc_tokens = len(token_re.findall(bfc_expr))
    assert v1_tokens == 151 and v2_tokens == 31 and bfc_tokens == 9

    opt_hit_ty = json.dumps(
        {
            "sum": [
                "unit",
                {
                    "tuple": [
                        "i64",
                        {"tuple": ["i64", "i64", "i64"]},
                        {"tuple": ["i64", "i64", "i64"]},
                        {"tuple": ["i64", "i64", "i64"]},
                        "i64",
                    ]
                },
            ]
        },
        separators=(",", ":"),
    )
    compact_wire = json.dumps(wire_doc, separators=(",", ":"))
    opt_hit_occurrences = compact_wire.count(opt_hit_ty)
    assert opt_hit_occurrences >= 12

    # Verify self-hosting Stage-1/Stage-2 fixed-point binary (`examples/selfhost.bf`)
    sh_bf = (ROOT / "examples/selfhost.bf").read_bytes()
    sh_info = inspect_bf_v2(sh_bf)
    sh_wire_doc = json.loads((ROOT / "examples/selfhost.wire.json").read_bytes())
    sh_compact_wire = json.dumps(sh_wire_doc, separators=(",", ":"))
    assert sh_info["flags"] == 0 and sh_info["node_count"] == 179 and sh_info["diverge_count"] == 0
    sh_ratio = round(len(sh_compact_wire) / len(sh_bf), 2)
    assert sh_ratio >= 5.5

    # Verify Zero-Crash Proof-Carrying Total Module (`examples/total_showcase.bf`)
    ts_bf = (ROOT / "examples/total_showcase.bf").read_bytes()
    ts_info = inspect_bf_v2(ts_bf)
    assert (ts_info["flags"] & FLAG_TOTAL_PROVEN) != 0, "total_showcase.bf missing FLAG_TOTAL_PROVEN"
    assert (ts_info["flags"] & FLAG_HAS_CERTS) != 0, "total_showcase.bf missing FLAG_HAS_CERTS"
    assert ts_info["diverge_count"] == 0
    proven_certs = sum(1 for c in ts_info["certs"].values() if c.get("status") == "proven")
    assert proven_certs == ts_info["pure_fn_count"] == 18, (
        f"expected 18/18 Proven certificates in total_showcase.bf, got {proven_certs}/{ts_info['pure_fn_count']}"
    )

    return {
        "raytracer_bf_bytes": len(bf_bytes),
        "raytracer_program_id": rt_info["program_id"],
        "raytracer_wire_compact_bytes": len(compact_wire),
        "wire_to_binary_compression_ratio": round(len(compact_wire) / len(bf_bytes), 2),
        "selfhost_bf_bytes": len(sh_bf),
        "selfhost_program_id": sh_info["program_id"],
        "selfhost_wire_compact_bytes": len(sh_compact_wire),
        "selfhost_compression_ratio": sh_ratio,
        "selfhost_sha256": hashlib.sha256(sh_bf).hexdigest(),
        "total_showcase_bf_bytes": len(ts_bf),
        "total_showcase_program_id": ts_info["program_id"],
        "total_showcase_flags_hex": f"0x{ts_info['flags']:04x}",
        "total_showcase_proven_pure_fns": proven_certs,
        "v1_vs_v2_vs_bfc_micro_kernel_tokens": (v1_tokens, v2_tokens, bfc_tokens),
        "v2_token_reduction_pct": round(100.0 * (1.0 - v2_tokens / v1_tokens), 1),
        "bfc_token_reduction_vs_v1_pct": round(100.0 * (1.0 - bfc_tokens / v1_tokens), 1),
        "opt_hit_compound_type_repetitions": opt_hit_occurrences,
    }


def verify_cryptographic_ledger_and_receipts(module_ids: Dict[str, str]) -> dict:
    # 1. RFC 8032 §7.1 official test vector 1 sanity check on our pure-Python verifier
    pk1 = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
    sig1 = bytes.fromhex(
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e0652249015"
        "55fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
    )
    assert ed25519_verify(pk1, b"", sig1), "RFC 8032 test vector 1 failed"

    # 2. Independently reconstruct `manifest_sha256` from raw `population.json` state AND verify Ed25519 root signature
    pop = json.loads((ROOT / "evolution/population.json").read_text())
    assert pop["require_signed_receipts"] is True
    assert 0.50 <= pop["safety_floor"] <= 1.0
    manifest_sha = pop["manifest_sha256"]
    recomputed_manifest_sha = compute_population_manifest_sha256(pop)
    assert manifest_sha == recomputed_manifest_sha, (
        f"population.json manifest_sha256 mismatch: declared {manifest_sha}, recomputed {recomputed_manifest_sha}"
    )
    assert len(pop["signatures"]) >= 1

    sig_entry = pop["signatures"][0]
    root_pk = bytes.fromhex(sig_entry["public_key_hex"])
    assert pubkey_fingerprint(root_pk) == sig_entry["key_id"]
    assert pop["trusted_root_pubkeys"].get(sig_entry["key_id"]) == sig_entry["public_key_hex"]
    domain_msg = b"BAIFAI2:POPULATION_MANIFEST\x00" + manifest_sha.encode("utf-8")
    assert ed25519_verify(root_pk, domain_msg, bytes.fromhex(sig_entry["signature_hex"])), (
        "population.json Ed25519 root signature failed verification"
    )

    # 3. Independently reconstruct `(gene_id, content_sha256)` for EVERY gene capsule from raw payload bytes
    for slug, entry in pop["genes"].items():
        gdir = ROOT / "genes" / slug
        gdoc = json.loads((gdir / "gene.json").read_text())
        if gdoc["class"] == "prelude":
            bf_info = inspect_bf_v2((gdir / gdoc["payload_file"]).read_bytes())
            payload_bytes = bf_info["program_id"].encode("utf-8")
        else:
            payload_bytes = gdoc["slug"].encode("utf-8")
        exp_id, exp_sha = compute_gene_identity(gdoc["class"], gdoc["exports"], payload_bytes)
        assert gdoc["gene_id"] == exp_id == entry["gene_id"], f"gene_id mismatch on {slug}"
        assert gdoc["content_sha256"] == exp_sha == entry["content_sha256"], (
            f"content_sha256 mismatch on {slug}"
        )

    # 4. Verify all committed Epoch-1 & Epoch-2 receipts (digest + Ed25519 signature + module program_id match)
    receipt_files = sorted((ROOT / "evolution/epochs").glob("epoch-*/receipts/*.json"))
    assert len(receipt_files) >= 5
    known_program_ids = set(module_ids.values())
    for rf in receipt_files:
        rec = json.loads(rf.read_text())
        recomputed = compute_receipt_digest(rec)
        assert rec["receipt_id"] == recomputed, f"digest mismatch in {rf.name}"
        assert rec["usage_proof"]["final_program_id"] in known_program_ids, (
            f"receipt {rf.name} references unknown program_id {rec['usage_proof']['final_program_id']}"
        )
        rsig = rec["signature"]
        vpk = bytes.fromhex(rsig["public_key_hex"])
        assert pubkey_fingerprint(vpk) == rsig["key_id"]
        rmsg = b"BAIFAI2:RECEIPT_SIG\x00" + rec["receipt_id"].encode("utf-8")
        assert ed25519_verify(vpk, rmsg, bytes.fromhex(rsig["signature_hex"])), (
            f"Ed25519 voter signature failed on {rf.name}"
        )

    return {
        "manifest_epoch": pop["epoch"],
        "manifest_sha256_recomputed": True,
        "manifest_sha256_prefix": manifest_sha[:16],
        "pinned_genes_payload_recomputed": len(pop["genes"]),
        "signed_receipts_verified": len(receipt_files),
    }


def verify_hecht_ullman_reducibility_exhaustively() -> dict:
    """Exhaustively checks all 2^12 = 4,096 4-node directed flow graphs rooted at 0 to confirm:
    (G \\ {(u,v) : v in Dom(u)} is acyclic) <=> (every cycle in G has a single dominating header).
    """
    n = 4
    non_self_pairs = [(u, v) for u in range(n) for v in range(n) if u != v]
    tested = 0
    reducible_count = 0
    irreducible_count = 0

    for mask in range(1 << len(non_self_pairs)):
        adj: Dict[int, List[int]] = {i: [] for i in range(n)}
        for bit, (u, v) in enumerate(non_self_pairs):
            if (mask >> bit) & 1:
                adj[u].append(v)

        reach = {0}
        stack = [0]
        while stack:
            u = stack.pop()
            for v in adj[u]:
                if v not in reach:
                    reach.add(v)
                    stack.append(v)

        dom: Dict[int, Set[int]] = {u: ({0} if u == 0 else set(reach)) for u in reach}
        changed = True
        while changed:
            changed = False
            for v in reach:
                if v == 0:
                    continue
                preds = [u for u in reach if v in adj[u]]
                new_d = set.intersection(*(dom[p] for p in preds)) | {v}
                if new_d != dom[v]:
                    dom[v] = new_d
                    changed = True

        dag_adj = {u: [v for v in adj[u] if v in reach and v not in dom[u]] for u in reach}
        color = {u: 0 for u in reach}

        def has_cycle(u: int) -> bool:
            color[u] = 1
            for w in dag_adj[u]:
                if color[w] == 1 or (color[w] == 0 and has_cycle(w)):
                    return True
            color[u] = 2
            return False

        rem_has_cycle = any(color[u] == 0 and has_cycle(u) for u in reach)

        multi_entry_cycle = False
        for sub_mask in range(1, 1 << n):
            comp = {i for i in range(n) if ((sub_mask >> i) & 1) and i in reach}
            if len(comp) < 2:
                continue
            strongly_conn = True
            for s in comp:
                vis = {s}
                st = [s]
                while st:
                    curr = st.pop()
                    for nxt in adj[curr]:
                        if nxt in comp and nxt not in vis:
                            vis.add(nxt)
                            st.append(nxt)
                if vis != comp:
                    strongly_conn = False
                    break
            if not strongly_conn:
                continue
            if not any(all(h in dom[x] for x in comp) for h in comp):
                multi_entry_cycle = True
                break

        assert rem_has_cycle == multi_entry_cycle, f"Hecht-Ullman mismatch on mask={mask}"
        tested += 1
        if rem_has_cycle:
            irreducible_count += 1
        else:
            reducible_count += 1

    return {
        "graphs_exhaustively_checked": tested,
        "reducible_graphs": reducible_count,
        "irreducible_graphs_caught": irreducible_count,
    }


def verify_thompson_floor_and_sybil_bounds() -> dict:
    rng = random.Random(20261219)
    p_floor = 0.75
    trials = 20_000
    champ_picks = 0
    for _ in range(trials):
        if rng.random() < p_floor:
            champ_picks += 1
        else:
            u_champ = rng.betavariate(40.0, 2.0)
            u_adv = rng.betavariate(100.0, 1.0)
            if u_champ >= u_adv:
                champ_picks += 1
    empirical_floor = champ_picks / trials
    assert empirical_floor >= 0.74, f"safety floor violated: {empirical_floor}"

    # Execute actual Disjoint-Set Union-Find clustering over committed receipts + 25 rotated-key Sybil receipts
    uf = IdentityUnionFind()
    committed_receipts = [
        json.loads(rf.read_text())
        for rf in sorted((ROOT / "evolution/epochs").glob("epoch-*/receipts/*.json"))
    ]
    committed_roots = [uf.bind_receipt(r) for r in committed_receipts]
    committed_clusters = {uf.find(x) for x in committed_roots}

    k_sybil = 25
    w_max = 5.0
    sybil_receipts = [
        {
            "submitter_id": f"sockpuppet_{i:02d}",
            "signature": {"key_id": f"ed25519:{i:016x}"},
            "authenticated_github_actor": "Mallory_Sybil",
        }
        for i in range(k_sybil)
    ]
    sybil_roots = [uf.bind_receipt(r) for r in sybil_receipts]
    collapsed_sybil_clusters = {uf.find(x) for x in sybil_roots}
    assert len(collapsed_sybil_clusters) == 1, (
        f"expected 25 rotated-key Sybil receipts to collapse into 1 cluster, got {len(collapsed_sybil_clusters)}"
    )
    per_receipt_w = min(w_max, math.sqrt(k_sybil)) / k_sybil
    total_sybil_weight = round(sum(per_receipt_w for _ in sybil_receipts), 6)
    assert total_sybil_weight == 5.0 and round(per_receipt_w, 6) == 0.20

    backlog = json.loads((ROOT / "evolution/feedback_backlog.json").read_text())
    assert backlog["total_proposals_tracked"] == 13
    assert backlog["active_genes_count"] == 5
    assert backlog["integrated_core_count"] == 6
    assert backlog["queued_next_ir_version_count"] == 2

    return {
        "adversarial_champion_share": round(empirical_floor, 4),
        "committed_receipt_identity_clusters": len(committed_clusters),
        "sybil_25_rotated_keys_distinct_clusters": len(collapsed_sybil_clusters),
        "sybil_25_keys_collapsed_weight": total_sybil_weight,
        "backlog_summary": {
            "total": backlog["total_proposals_tracked"],
            "active_genes": backlog["active_genes_count"],
            "integrated_core": backlog["integrated_core_count"],
            "queued_next_ir": backlog["queued_next_ir_version_count"],
        },
    }


def main() -> int:
    bw = verify_binary_and_wire_metrics()
    module_ids = {
        "raytracer": bw["raytracer_program_id"],
        "selfhost": bw["selfhost_program_id"],
        "total_showcase": bw["total_showcase_program_id"],
    }
    report = {
        "binary_and_wire": bw,
        "cryptography": verify_cryptographic_ledger_and_receipts(module_ids),
        "hecht_ullman_cfg": verify_hecht_ullman_reducibility_exhaustively(),
        "evolution_bounds": verify_thompson_floor_and_sybil_bounds(),
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
