//! Pure-Rust, `#![forbid(unsafe_code)]` RFC 8032 Ed25519 Cryptographic Engine & Supply-Chain Primitives.
//!
//! Provides zero-dependency (built solely on `sha2::Sha512` / `sha2::Sha256`) asymmetric
//! Ed25519 key generation, deterministic signing, and strict canonical signature verification
//! (enforcing both $y < 2^{255}-19$ field canonicality and $S < L$ scalar canonicality per
//! RFC 8032 §5.1.7 to prevent signature malleability).
//!
//! Used to authenticate:
//! 1. `PopulationManifest` root-of-trust releases and hash-chained epoch transitions,
//! 2. `EvolutionReceipt` anti-Sybil voter identities,
//! 3. `GeneCapsule` provenance proposals.

use crate::diagnostic::Diagnostic;
use crate::ir::NodeId;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256, Sha512};
use std::fs;
use std::path::Path;

/// Curve order $L = 2^{252} + 27742317777372353535851937790883648493$ in little-endian bytes.
const L_BYTES: [u8; 32] = [
    0xed, 0xd3, 0xf5, 0x5c, 0x1a, 0x63, 0x12, 0x58, 0xd6, 0x9c, 0xf7, 0xa2, 0xde, 0xf9, 0xde, 0x14,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x10,
];

const L_LIMBS: [i64; 32] = [
    0xed, 0xd3, 0xf5, 0x5c, 0x1a, 0x63, 0x12, 0x58, 0xd6, 0x9c, 0xf7, 0xa2, 0xde, 0xf9, 0xde, 0x14,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x10,
];

/// Field element in $\mathbb{F}_{2^{255}-19}$ represented as 16 base-$2^{16}$ signed limbs.
#[derive(Clone, Copy, Debug)]
struct Fe([i64; 16]);

impl Fe {
    const ZERO: Self = Self([0; 16]);
    const ONE: Self = Self([1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
}

const D: Fe = Fe([
    0x78a3, 0x1359, 0x4dca, 0x75eb, 0xd8ab, 0x4141, 0x0a4d, 0x0070, 0xe898, 0x7779, 0x4079, 0x8cc7,
    0xfe73, 0x2b6f, 0x6cee, 0x5203,
]);

const D2: Fe = Fe([
    0xf159, 0x26b2, 0x9b94, 0xebd6, 0xb156, 0x8283, 0x149a, 0x00e0, 0xd130, 0xeef3, 0x80f2, 0x198e,
    0xfce7, 0x56df, 0xd9dc, 0x2406,
]);

const BX: Fe = Fe([
    0xd51a, 0x8f25, 0x2d60, 0xc956, 0xa7b2, 0x9525, 0xc760, 0x692c, 0xdc5c, 0xfdd6, 0xe231, 0xc0a4,
    0x53fe, 0xcd6e, 0x36d3, 0x2169,
]);

const BY: Fe = Fe([
    0x6658, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666,
    0x6666, 0x6666, 0x6666, 0x6666,
]);

/// $\sqrt{-1} \equiv 2^{(p-1)/4} \pmod{2^{255}-19}$.
const SQRT_M1: Fe = Fe([
    0xa0b0, 0x4a0e, 0x1b27, 0xc4ee, 0xe478, 0xad2f, 0x1806, 0x2f43, 0xd7a7, 0x3dfb, 0x0099, 0x2b4d,
    0xdf0b, 0x4fc1, 0x2480, 0x2b83,
]);

fn car25519(o: &mut Fe) {
    for i in 0..16 {
        o.0[i] += 1 << 16;
        let c = o.0[i] >> 16;
        if i < 15 {
            o.0[i + 1] += c - 1;
        } else {
            o.0[0] += 38 * (c - 1);
        }
        o.0[i] -= c << 16;
    }
}

fn sel25519(p: &mut Fe, q: &mut Fe, b: i64) {
    let mask = !(b - 1);
    for i in 0..16 {
        let t = mask & (p.0[i] ^ q.0[i]);
        p.0[i] ^= t;
        q.0[i] ^= t;
    }
}

fn fe_add(a: &Fe, b: &Fe) -> Fe {
    let mut o = Fe::ZERO;
    for i in 0..16 {
        o.0[i] = a.0[i] + b.0[i];
    }
    o
}

fn fe_sub(a: &Fe, b: &Fe) -> Fe {
    let mut o = Fe::ZERO;
    for i in 0..16 {
        o.0[i] = a.0[i] - b.0[i];
    }
    o
}

fn fe_mul(a: &Fe, b: &Fe) -> Fe {
    let mut t = [0i64; 31];
    for i in 0..16 {
        for j in 0..16 {
            t[i + j] += a.0[i] * b.0[j];
        }
    }
    for i in 0..15 {
        t[i] += 38 * t[i + 16];
    }
    let mut o = Fe::ZERO;
    o.0.copy_from_slice(&t[..16]);
    car25519(&mut o);
    car25519(&mut o);
    o
}

fn fe_sqr(a: &Fe) -> Fe {
    fe_mul(a, a)
}

/// Computes $a^{p-2} = a^{2^{255}-21} \pmod p$.
fn fe_inv(a: &Fe) -> Fe {
    let mut c = *a;
    for i in (0..=253).rev() {
        c = fe_sqr(&c);
        if i != 2 && i != 4 {
            c = fe_mul(&c, a);
        }
    }
    c
}

/// Computes $a^{(p-5)/8} = a^{2^{252}-3} \pmod p$.
fn fe_pow2523(a: &Fe) -> Fe {
    let mut c = *a;
    for i in (0..=250).rev() {
        c = fe_sqr(&c);
        if i != 1 {
            c = fe_mul(&c, a);
        }
    }
    c
}

fn pack25519(n: &Fe) -> [u8; 32] {
    let mut t = *n;
    car25519(&mut t);
    car25519(&mut t);
    car25519(&mut t);
    let mut m = Fe::ZERO;
    for _ in 0..2 {
        m.0[0] = t.0[0] - 0xffed;
        for i in 1..15 {
            m.0[i] = t.0[i] - 0xffff - ((m.0[i - 1] >> 16) & 1);
            m.0[i - 1] &= 0xffff;
        }
        m.0[15] = t.0[15] - 0x7fff - ((m.0[14] >> 16) & 1);
        let b = (m.0[15] >> 16) & 1;
        m.0[14] &= 0xffff;
        sel25519(&mut t, &mut m, 1 - b);
    }
    let mut out = [0u8; 32];
    for i in 0..16 {
        out[2 * i] = (t.0[i] & 0xff) as u8;
        out[2 * i + 1] = ((t.0[i] >> 8) & 0xff) as u8;
    }
    out
}

fn unpack25519(n: &[u8; 32]) -> Fe {
    let mut o = Fe::ZERO;
    for i in 0..16 {
        o.0[i] = i64::from(n[2 * i]) + (i64::from(n[2 * i + 1]) << 8);
    }
    o.0[15] &= 0x7fff;
    o
}

/// Checks strict canonical field encoding $y < 2^{255} - 19$ (assuming bit 255 is already cleared).
fn is_canonical_fe_bytes(y_cleared: &[u8; 32]) -> bool {
    if y_cleared[31] < 0x7f {
        return true;
    }
    if y_cleared[31] > 0x7f {
        return false;
    }
    for &b in &y_cleared[1..31] {
        if b != 0xff {
            return true;
        }
    }
    y_cleared[0] < 0xed
}

fn fe_eq(a: &Fe, b: &Fe) -> bool {
    let pa = pack25519(a);
    let pb = pack25519(b);
    let mut diff = 0u8;
    for i in 0..32 {
        diff |= pa[i] ^ pb[i];
    }
    diff == 0
}

fn fe_parity(a: &Fe) -> u8 {
    pack25519(a)[0] & 1
}

/// Extended Twisted Edwards curve point $(X : Y : Z : T)$ with $x = X/Z, y = Y/Z, xy = T/Z$.
#[derive(Clone, Copy, Debug)]
struct Ge {
    x: Fe,
    y: Fe,
    z: Fe,
    t: Fe,
}

impl Ge {
    const IDENTITY: Self = Self {
        x: Fe::ZERO,
        y: Fe::ONE,
        z: Fe::ONE,
        t: Fe::ZERO,
    };

    fn base() -> Self {
        Self {
            x: BX,
            y: BY,
            z: Fe::ONE,
            t: fe_mul(&BX, &BY),
        }
    }
}

fn ge_cswap(p: &mut Ge, q: &mut Ge, b: i64) {
    sel25519(&mut p.x, &mut q.x, b);
    sel25519(&mut p.y, &mut q.y, b);
    sel25519(&mut p.z, &mut q.z, b);
    sel25519(&mut p.t, &mut q.t, b);
}

/// Complete unified extended Twisted Edwards addition (RFC 8032 §5.1.4).
fn ge_add(p: &Ge, q: &Ge) -> Ge {
    let a = fe_mul(&fe_sub(&p.y, &p.x), &fe_sub(&q.y, &q.x));
    let b = fe_mul(&fe_add(&p.y, &p.x), &fe_add(&q.y, &q.x));
    let c = fe_mul(&fe_mul(&p.t, &q.t), &D2);
    let d = fe_mul(&p.z, &fe_add(&q.z, &q.z));
    let e = fe_sub(&b, &a);
    let f = fe_sub(&d, &c);
    let g = fe_add(&d, &c);
    let h = fe_add(&b, &a);
    Ge {
        x: fe_mul(&e, &f),
        y: fe_mul(&g, &h),
        z: fe_mul(&f, &g),
        t: fe_mul(&e, &h),
    }
}

fn ge_scalarmult(p: &Ge, s: &[u8; 32]) -> Ge {
    let mut q = Ge::IDENTITY;
    let mut acc = *p;
    for i in (0..=255).rev() {
        let bit = i64::from((s[i >> 3] >> (i & 7)) & 1);
        ge_cswap(&mut q, &mut acc, bit);
        acc = ge_add(&acc, &q);
        q = ge_add(&q, &q);
        ge_cswap(&mut q, &mut acc, bit);
    }
    q
}

fn ge_pack(p: &Ge) -> [u8; 32] {
    let zi = fe_inv(&p.z);
    let tx = fe_mul(&p.x, &zi);
    let ty = fe_mul(&p.y, &zi);
    let mut out = pack25519(&ty);
    out[31] ^= fe_parity(&tx) << 7;
    out
}

fn ge_unpack(bytes: &[u8; 32]) -> Option<Ge> {
    let x_sign = (bytes[31] >> 7) & 1;
    let mut y_cleared = *bytes;
    y_cleared[31] &= 0x7f;
    if !is_canonical_fe_bytes(&y_cleared) {
        return None;
    }
    let y = unpack25519(&y_cleared);
    let y2 = fe_sqr(&y);
    let u = fe_sub(&y2, &Fe::ONE);
    let v = fe_add(&fe_mul(&y2, &D), &Fe::ONE);
    let v3 = fe_mul(&v, &fe_sqr(&v));
    let uv7 = fe_mul(&fe_mul(&u, &v3), &fe_sqr(&fe_sqr(&v)));
    let mut x = fe_mul(&fe_mul(&u, &v3), &fe_pow2523(&uv7));

    let vx2 = fe_mul(&v, &fe_sqr(&x));
    if !fe_eq(&vx2, &u) {
        let neg_u = fe_sub(&Fe::ZERO, &u);
        if fe_eq(&vx2, &neg_u) {
            x = fe_mul(&x, &SQRT_M1);
        } else {
            return None;
        }
    }

    if fe_eq(&x, &Fe::ZERO) && x_sign == 1 {
        return None;
    }
    if fe_parity(&x) != x_sign {
        x = fe_sub(&Fe::ZERO, &x);
    }

    Some(Ge {
        x,
        y,
        z: Fe::ONE,
        t: fe_mul(&x, &y),
    })
}

/// Checks strict scalar canonicality $S < L$ (RFC 8032 §5.1.7).
pub fn is_canonical_scalar(s: &[u8; 32]) -> bool {
    for i in (0..32).rev() {
        if s[i] < L_BYTES[i] {
            return true;
        }
        if s[i] > L_BYTES[i] {
            return false;
        }
    }
    false
}

/// Reduces a 64-byte signed limb array modulo $L$ into a canonical 32-byte little-endian scalar.
fn mod_l(x: &mut [i64; 64]) -> [u8; 32] {
    for i in (32..=63).rev() {
        let mut carry = 0i64;
        for j in (i - 32)..(i - 12) {
            x[j] += carry - 16 * x[i] * L_LIMBS[j - (i - 32)];
            carry = (x[j] + 128) >> 8;
            x[j] -= carry << 8;
        }
        x[i - 12] += carry;
        x[i] = 0;
    }

    let mut carry = 0i64;
    for j in 0..32 {
        x[j] += carry - (x[31] >> 4) * L_LIMBS[j];
        carry = x[j] >> 8;
        x[j] &= 0xff;
    }
    for j in 0..32 {
        x[j] -= carry * L_LIMBS[j];
    }
    let mut out = [0u8; 32];
    for i in 0..32 {
        x[i + 1] += x[i] >> 8;
        out[i] = (x[i] & 0xff) as u8;
    }
    out
}

fn reduce_sha512_mod_l(digest: &[u8; 64]) -> [u8; 32] {
    let mut x = [0i64; 64];
    for i in 0..64 {
        x[i] = i64::from(digest[i]);
    }
    mod_l(&mut x)
}

/// Derives the 32-byte RFC 8032 Ed25519 public key from a 32-byte secret seed.
pub fn ed25519_public_key(secret_seed: &[u8; 32]) -> [u8; 32] {
    let h: [u8; 64] = Sha512::digest(secret_seed).into();
    let mut a = [0u8; 32];
    a.copy_from_slice(&h[..32]);
    a[0] &= 248;
    a[31] &= 127;
    a[31] |= 64;
    let point = ge_scalarmult(&Ge::base(), &a);
    ge_pack(&point)
}

/// Produces a deterministic 64-byte RFC 8032 Ed25519 signature over `message`.
pub fn ed25519_sign(secret_seed: &[u8; 32], message: &[u8]) -> [u8; 64] {
    let h: [u8; 64] = Sha512::digest(secret_seed).into();
    let mut a = [0u8; 32];
    a.copy_from_slice(&h[..32]);
    a[0] &= 248;
    a[31] &= 127;
    a[31] |= 64;

    let pubkey = ge_pack(&ge_scalarmult(&Ge::base(), &a));

    let mut r_hasher = Sha512::new();
    r_hasher.update(&h[32..64]);
    r_hasher.update(message);
    let r_digest: [u8; 64] = r_hasher.finalize().into();
    let r_scalar = reduce_sha512_mod_l(&r_digest);

    let r_point = ge_scalarmult(&Ge::base(), &r_scalar);
    let r_bytes = ge_pack(&r_point);

    let mut k_hasher = Sha512::new();
    k_hasher.update(r_bytes);
    k_hasher.update(pubkey);
    k_hasher.update(message);
    let k_digest: [u8; 64] = k_hasher.finalize().into();
    let k_scalar = reduce_sha512_mod_l(&k_digest);

    // S = (r + k * a) mod L
    let mut x = [0i64; 64];
    for i in 0..32 {
        x[i] = i64::from(r_scalar[i]);
    }
    for i in 0..32 {
        for j in 0..32 {
            x[i + j] += i64::from(k_scalar[i]) * i64::from(a[j]);
        }
    }
    let s_bytes = mod_l(&mut x);

    let mut sig = [0u8; 64];
    sig[..32].copy_from_slice(&r_bytes);
    sig[32..64].copy_from_slice(&s_bytes);
    sig
}

/// Strictly verifies a 64-byte RFC 8032 Ed25519 signature against `pubkey` and `message`.
pub fn ed25519_verify(pubkey: &[u8; 32], message: &[u8], signature: &[u8; 64]) -> bool {
    let mut r_bytes = [0u8; 32];
    let mut s_bytes = [0u8; 32];
    r_bytes.copy_from_slice(&signature[..32]);
    s_bytes.copy_from_slice(&signature[32..64]);

    if !is_canonical_scalar(&s_bytes) {
        return false;
    }
    let Some(a_point) = ge_unpack(pubkey) else {
        return false;
    };
    let Some(r_point) = ge_unpack(&r_bytes) else {
        return false;
    };

    let mut k_hasher = Sha512::new();
    k_hasher.update(r_bytes);
    k_hasher.update(pubkey);
    k_hasher.update(message);
    let k_digest: [u8; 64] = k_hasher.finalize().into();
    let k_scalar = reduce_sha512_mod_l(&k_digest);

    let lhs = ge_scalarmult(&Ge::base(), &s_bytes);
    let ka = ge_scalarmult(&a_point, &k_scalar);
    let rhs = ge_add(&r_point, &ka);

    let lhs_packed = ge_pack(&lhs);
    let rhs_packed = ge_pack(&rhs);
    let mut diff = 0u8;
    for i in 0..32 {
        diff |= lhs_packed[i] ^ rhs_packed[i];
    }
    diff == 0
}

// ============================================================================
// Hex & Keyfile Helpers for CLI / Supply-Chain Verification
// ============================================================================

pub fn hex_encode(bytes: &[u8]) -> String {
    let mut s = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        use std::fmt::Write as _;
        let _ = write!(&mut s, "{b:02x}");
    }
    s
}

pub fn hex_decode_fixed<const N: usize>(hex: &str) -> Result<[u8; N], Diagnostic> {
    let trimmed = hex.trim();
    if trimmed.len() != N * 2 {
        return Err(Diagnostic::error(
            "E_CRYPTO_HEX",
            format!(
                "expected {}-char hex string, got {} chars",
                N * 2,
                trimmed.len()
            ),
        ));
    }
    let mut out = [0u8; N];
    let bytes = trimmed.as_bytes();
    for i in 0..N {
        let hi = decode_nibble(bytes[2 * i])?;
        let lo = decode_nibble(bytes[2 * i + 1])?;
        out[i] = (hi << 4) | lo;
    }
    Ok(out)
}

fn decode_nibble(b: u8) -> Result<u8, Diagnostic> {
    match b {
        b'0'..=b'9' => Ok(b - b'0'),
        b'a'..=b'f' => Ok(b - b'a' + 10),
        b'A'..=b'F' => Ok(b - b'A' + 10),
        _ => Err(Diagnostic::error(
            "E_CRYPTO_HEX",
            format!("invalid hex byte 0x{b:02x}"),
        )),
    }
}

/// Computes a stable short `ed25519:<16hex>` key fingerprint for anti-Sybil & root-key indexing.
pub fn pubkey_fingerprint(pubkey: &[u8; 32]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(b"BAIFAI2:PUBKEY_ID\0");
    hasher.update(pubkey);
    let digest: [u8; 32] = hasher.finalize().into();
    format!("ed25519:{}", &NodeId(digest).to_hex()[..16])
}

/// Generates a fresh 32-byte Ed25519 secret seed using OS `/dev/urandom` entropy
/// mixed with high-resolution clock + PID domain separation.
pub fn generate_ed25519_seed() -> Result<[u8; 32], Diagnostic> {
    use std::io::Read as _;
    let mut os_entropy = [0u8; 32];
    let mut f = fs::File::open("/dev/urandom").map_err(|e| {
        Diagnostic::error(
            "E_CRYPTO_ENTROPY",
            format!("failed reading OS CSPRNG /dev/urandom: {e}"),
        )
    })?;
    f.read_exact(&mut os_entropy).map_err(|e| {
        Diagnostic::error(
            "E_CRYPTO_ENTROPY",
            format!("short read from OS CSPRNG /dev/urandom: {e}"),
        )
    })?;

    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let mut hasher = Sha256::new();
    hasher.update(b"BAIFAI2:KEYGEN\0");
    hasher.update(os_entropy);
    hasher.update(nanos.to_le_bytes());
    hasher.update(std::process::id().to_le_bytes());
    Ok(hasher.finalize().into())
}

/// Stored signing keyfile format (`baifai evolve keygen --out <keyfile.json>`).
/// Secret seed files MUST remain outside git repositories.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SigningKeyFile {
    pub key_id: String,
    pub algorithm: String,
    pub public_key_hex: String,
    pub secret_seed_hex: String,
}

impl SigningKeyFile {
    pub fn from_seed(seed: &[u8; 32]) -> Self {
        let pubkey = ed25519_public_key(seed);
        Self {
            key_id: pubkey_fingerprint(&pubkey),
            algorithm: "ed25519-rfc8032".to_owned(),
            public_key_hex: hex_encode(&pubkey),
            secret_seed_hex: hex_encode(seed),
        }
    }

    pub fn load(path: &Path) -> Result<Self, Diagnostic> {
        let bytes = fs::read(path).map_err(|e| {
            Diagnostic::error(
                "E_CRYPTO_KEYFILE",
                format!("failed reading signing key {}: {e}", path.display()),
            )
        })?;
        let kf: Self = serde_json::from_slice(&bytes).map_err(|e| {
            Diagnostic::error(
                "E_CRYPTO_KEYFILE",
                format!("invalid signing keyfile JSON {}: {e}", path.display()),
            )
        })?;
        let seed = kf.seed_bytes()?;
        let expected_pub = ed25519_public_key(&seed);
        let actual_pub = kf.pubkey_bytes()?;
        if expected_pub != actual_pub {
            return Err(Diagnostic::error(
                "E_CRYPTO_KEYFILE",
                "signing keyfile public_key_hex does not match secret_seed_hex",
            ));
        }
        Ok(kf)
    }

    pub fn seed_bytes(&self) -> Result<[u8; 32], Diagnostic> {
        hex_decode_fixed::<32>(&self.secret_seed_hex)
    }

    pub fn pubkey_bytes(&self) -> Result<[u8; 32], Diagnostic> {
        hex_decode_fixed::<32>(&self.public_key_hex)
    }
}

/// Detached/embedded cryptographic signature entry attached to manifests and receipts.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Ed25519SignatureEntry {
    pub key_id: String,
    pub public_key_hex: String,
    pub signature_hex: String,
}

pub fn sign_domain_message(
    seed: &[u8; 32],
    domain: &[u8],
    payload: &[u8],
) -> Ed25519SignatureEntry {
    let pubkey = ed25519_public_key(seed);
    let mut msg = Vec::with_capacity(domain.len() + 1 + payload.len());
    msg.extend_from_slice(domain);
    msg.push(0);
    msg.extend_from_slice(payload);
    let sig = ed25519_sign(seed, &msg);
    Ed25519SignatureEntry {
        key_id: pubkey_fingerprint(&pubkey),
        public_key_hex: hex_encode(&pubkey),
        signature_hex: hex_encode(&sig),
    }
}

pub fn verify_domain_signature(
    entry: &Ed25519SignatureEntry,
    domain: &[u8],
    payload: &[u8],
) -> Result<[u8; 32], Diagnostic> {
    let pubkey = hex_decode_fixed::<32>(&entry.public_key_hex)?;
    let expected_kid = pubkey_fingerprint(&pubkey);
    if entry.key_id != expected_kid {
        return Err(Diagnostic::error(
            "E_CRYPTO_KEY_ID",
            format!(
                "signature key_id '{}' does not match derived pubkey fingerprint '{expected_kid}'",
                entry.key_id
            ),
        ));
    }
    let sig = hex_decode_fixed::<64>(&entry.signature_hex)?;
    let mut msg = Vec::with_capacity(domain.len() + 1 + payload.len());
    msg.extend_from_slice(domain);
    msg.push(0);
    msg.extend_from_slice(payload);
    if !ed25519_verify(&pubkey, &msg, &sig) {
        return Err(Diagnostic::error(
            "E_CRYPTO_BAD_SIGNATURE",
            format!(
                "Ed25519 signature verification failed for key '{}'",
                entry.key_id
            ),
        ));
    }
    Ok(pubkey)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rfc8032_section_7_1_official_test_vectors_and_malleability_rejection() {
        // Official IETF RFC 8032 §7.1 TEST 1 (empty message)
        let sk1 = hex_decode_fixed::<32>(
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
        )
        .unwrap();
        let expected_pk1 = hex_decode_fixed::<32>(
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        )
        .unwrap();
        let expected_sig1 = hex_decode_fixed::<64>(
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
        )
        .unwrap();
        assert_eq!(ed25519_public_key(&sk1), expected_pk1);
        let sig1 = ed25519_sign(&sk1, b"");
        assert_eq!(sig1, expected_sig1);
        assert!(ed25519_verify(&expected_pk1, b"", &sig1));
        assert!(!ed25519_verify(&expected_pk1, b"tampered", &sig1));

        // Official IETF RFC 8032 §7.1 TEST 2 (1-byte message 0x72)
        let sk2 = hex_decode_fixed::<32>("4ccd089btc2b7d211c2b7d21").err(); // sanity check hex length check
        assert!(sk2.is_some());
        let sk2 = hex_decode_fixed::<32>(
            "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
        )
        .unwrap();
        let expected_pk2 = hex_decode_fixed::<32>(
            "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
        )
        .unwrap();
        let expected_sig2 = hex_decode_fixed::<64>(
            "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
        )
        .unwrap();
        assert_eq!(ed25519_public_key(&sk2), expected_pk2);
        let sig2 = ed25519_sign(&sk2, &[0x72]);
        assert_eq!(sig2, expected_sig2);
        assert!(ed25519_verify(&expected_pk2, &[0x72], &sig2));

        // Official IETF RFC 8032 §7.1 TEST 3 (2-byte message 0xaf82)
        let sk3 = hex_decode_fixed::<32>(
            "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
        )
        .unwrap();
        let expected_pk3 = hex_decode_fixed::<32>(
            "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
        )
        .unwrap();
        let expected_sig3 = hex_decode_fixed::<64>(
            "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a",
        )
        .unwrap();
        assert_eq!(ed25519_public_key(&sk3), expected_pk3);
        let sig3 = ed25519_sign(&sk3, &[0xaf, 0x82]);
        assert_eq!(sig3, expected_sig3);
        assert!(ed25519_verify(&expected_pk3, &[0xaf, 0x82], &sig3));

        // Reject non-canonical scalar S >= L (signature malleability attack!)
        let mut non_canonical_sig = sig3;
        non_canonical_sig[32..64].copy_from_slice(&L_BYTES);
        assert!(!ed25519_verify(
            &expected_pk3,
            &[0xaf, 0x82],
            &non_canonical_sig
        ));

        // Reject flipped bit in signature or wrong public key
        let mut flipped = sig3;
        flipped[10] ^= 0x01;
        assert!(!ed25519_verify(&expected_pk3, &[0xaf, 0x82], &flipped));
        assert!(!ed25519_verify(&expected_pk1, &[0xaf, 0x82], &sig3));
    }
}
