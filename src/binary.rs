//! Sectioned canonical `.bf` v2 binary container and payload encoder/decoder.

use crate::diagnostic::Diagnostic;
use crate::hash::verify_module_hashes;
use crate::ir::{
    effects_from_bits, effects_to_bits, BranchTarget, CallTarget, Inst, InstOp, Module, Node,
    NodeId, NodeKind, Operand, Region, Terminator, TestMocks, Type, TypeBudget, VerificationCert,
    MAX_TYPE_PARTS,
};
use sha2::{Digest, Sha256};
use std::cell::Cell;
use std::collections::{BTreeMap, BTreeSet};
use std::ffi::OsString;
use std::fs::{self, File, OpenOptions};
use std::io;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

pub const FORMAT_VERSION: u8 = 2;
pub const IR_VERSION: u32 = 2;
pub const MAX_MODULE_BYTES: usize = 64 * 1024 * 1024;
const MAGIC_PREFIX: &[u8; 7] = b"BAIFAI\0";
/// How every compiled module of this format starts.
pub const MODULE_START: [u8; 8] = *b"BAIFAI\0\x02";
const HEADER_BYTES: usize = 8 + 2 + 2 + 4 + 32; // 48 bytes

pub const FLAG_PARTIAL: u16 = 0x0001;
pub const FLAG_HAS_CERTS: u16 = 0x0002;
pub const FLAG_TOTAL_PROVEN: u16 = 0x0004;
const KNOWN_FLAGS: u16 = FLAG_PARTIAL | FLAG_HAS_CERTS | FLAG_TOTAL_PROVEN;

const MAX_ITEMS: usize = 1_000_000;
/// The limit for the texts and byte blocks of a module, counted at every use.
const MAX_MODULE_TEXT_BYTES: usize = 2 * MAX_MODULE_BYTES;
static TEMP_NONCE: AtomicU64 = AtomicU64::new(1);

fn decode_err(msg: impl Into<String>) -> Diagnostic {
    Diagnostic::error("E_MODULE_DECODE", msg)
}

fn encode_err(msg: impl Into<String>) -> Diagnostic {
    Diagnostic::error("E_MODULE_ENCODE", msg)
}

/// The bytes that texts and byte blocks may still take. A file names them by number, but every
/// use holds a copy, so charge each use before it is made.
struct TextBudget {
    left: Cell<usize>,
}

impl Default for TextBudget {
    fn default() -> Self {
        Self {
            left: Cell::new(MAX_MODULE_TEXT_BYTES),
        }
    }
}

impl TextBudget {
    fn charge(&self, text: &[u8]) -> Result<(), Diagnostic> {
        let left = self.left.get().checked_sub(text.len()).ok_or_else(|| {
            Diagnostic::error(
                "E_MODULE_SIZE",
                format!("written out, the texts have more than {MAX_MODULE_TEXT_BYTES} bytes"),
            )
        })?;
        self.left.set(left);
        Ok(())
    }
}

/// Canonical bottom-up deduplicated Type Table + Constant Pools.
struct Pools {
    types: Vec<Type>,
    type_idx: BTreeMap<Type, u32>,
    type_budget: TypeBudget,
    strings: Vec<String>,
    str_idx: BTreeMap<String, u32>,
    blobs: Vec<Vec<u8>>,
    blob_idx: BTreeMap<Vec<u8>, u32>,
}

impl Pools {
    fn new() -> Self {
        Self {
            types: Vec::new(),
            type_idx: BTreeMap::new(),
            type_budget: TypeBudget::default(),
            strings: Vec::new(),
            str_idx: BTreeMap::new(),
            blobs: Vec::new(),
            blob_idx: BTreeMap::new(),
        }
    }

    fn intern_type(&mut self, ty: &Type) -> Result<u32, Diagnostic> {
        let canon = ty.canonicalize();
        if canon == Type::Unknown {
            return Err(encode_err("Type::Unknown cannot be serialized into .bf"));
        }
        if let Some(&idx) = self.type_idx.get(&canon) {
            return Ok(idx);
        }
        // Intern child types first so child indices are strictly `< parent_idx`.
        match &canon {
            Type::Unit | Type::Bool | Type::I64 | Type::Bytes | Type::Str => {}
            Type::Unknown => unreachable!(),
            Type::Tuple(items) | Type::Sum(items) => {
                for item in items {
                    self.intern_type(item)?;
                }
            }
            Type::List(inner) => {
                self.intern_type(inner)?;
            }
            Type::Map(k, v) => {
                self.intern_type(k)?;
                self.intern_type(v)?;
            }
        }
        let idx = u32::try_from(self.types.len())
            .map_err(|_| encode_err("type table exceeds u32 capacity"))?;
        self.type_budget.charge(canon.parts())?;
        self.types.push(canon.clone());
        self.type_idx.insert(canon, idx);
        Ok(idx)
    }

    /// Counts the texts as the reader counts them, so every file written here can be read again.
    fn collect_strings_and_blobs(&mut self, module: &Module) -> Result<(), Diagnostic> {
        let mut str_set = BTreeSet::new();
        let mut blob_set = BTreeSet::new();
        let budget = TextBudget::default();
        let mut add_str = |s: &String| {
            budget.charge(s.as_bytes())?;
            str_set.insert(s.clone());
            Ok(())
        };
        let mut add_blob = |b: &Vec<u8>| {
            budget.charge(b)?;
            blob_set.insert(b.clone());
            Ok(())
        };

        for alias in module.aliases.keys() {
            add_str(alias)?;
        }
        for node in module.nodes.values() {
            for (_, region) in node.regions() {
                for block in &region.blocks {
                    for inst in &block.insts {
                        match &inst.op {
                            InstOp::ConstStr(s) => add_str(s)?,
                            InstOp::ConstBytes(b) => add_blob(b)?,
                            _ => {}
                        }
                    }
                    if let Terminator::Trap(reason) = &block.term {
                        add_str(reason)?;
                    }
                }
            }
            for (k, v) in node.mocks.fs.iter().chain(&node.mocks.net) {
                add_str(k)?;
                add_blob(v)?;
            }
        }

        for s in str_set {
            let idx = u32::try_from(self.strings.len())
                .map_err(|_| encode_err("string pool exceeds u32"))?;
            self.str_idx.insert(s.clone(), idx);
            self.strings.push(s);
        }
        for b in blob_set {
            let idx =
                u32::try_from(self.blobs.len()).map_err(|_| encode_err("byte pool exceeds u32"))?;
            self.blob_idx.insert(b.clone(), idx);
            self.blobs.push(b);
        }
        Ok(())
    }

    /// Collects in deterministic NodeId order. The parts are counted as the reader counts them,
    /// so every file written here can be read again.
    fn collect_types(&mut self, module: &Module) -> Result<(), Diagnostic> {
        for ty in module.nodes.values().flat_map(Node::types) {
            self.type_budget.charge(ty.parts())?;
            self.intern_type(ty)?;
        }
        Ok(())
    }
}

struct Encoder {
    bytes: Vec<u8>,
}

impl Encoder {
    fn new() -> Self {
        Self { bytes: Vec::new() }
    }

    fn u8(&mut self, v: u8) {
        self.bytes.push(v);
    }

    fn u32(&mut self, v: u32) {
        self.bytes.extend_from_slice(&v.to_le_bytes());
    }

    fn i64(&mut self, v: i64) {
        self.bytes.extend_from_slice(&v.to_le_bytes());
    }

    fn uleb(&mut self, mut v: u32) {
        loop {
            let mut byte = (v & 0x7f) as u8;
            v >>= 7;
            if v != 0 {
                byte |= 0x80;
            }
            self.bytes.push(byte);
            if v == 0 {
                break;
            }
        }
    }

    fn sleb64(&mut self, mut v: i64) {
        loop {
            let byte = (v as u8) & 0x7f;
            v >>= 7;
            let done = (v == 0 && (byte & 0x40) == 0) || (v == -1 && (byte & 0x40) != 0);
            if done {
                self.bytes.push(byte);
                break;
            } else {
                self.bytes.push(byte | 0x80);
            }
        }
    }

    fn raw_bytes(&mut self, slice: &[u8]) -> Result<(), Diagnostic> {
        let len = u32::try_from(slice.len())
            .map_err(|_| encode_err("byte sequence exceeds u32 capacity"))?;
        self.uleb(len);
        self.bytes.extend_from_slice(slice);
        Ok(())
    }

    fn raw_str(&mut self, s: &str) -> Result<(), Diagnostic> {
        self.raw_bytes(s.as_bytes())
    }

    fn node_id(&mut self, id: &NodeId) {
        self.bytes.extend_from_slice(&id.0);
    }

    fn operand(&mut self, op: &Operand) {
        match op {
            Operand::Unit => self.u8(0),
            Operand::Bool(false) => self.u8(1),
            Operand::Bool(true) => self.u8(2),
            Operand::I64(n) => {
                self.u8(3);
                self.sleb64(*n);
            }
            Operand::Param(i) => {
                self.u8(4);
                self.uleb(*i);
            }
            Operand::Ret => self.u8(5),
            Operand::BlockParam(i) => {
                self.u8(6);
                self.uleb(*i);
            }
            Operand::Reg(i) => {
                self.u8(7);
                self.uleb(*i);
            }
        }
    }

    fn operands(&mut self, ops: &[Operand]) {
        self.uleb(ops.len() as u32);
        for op in ops {
            self.operand(op);
        }
    }

    fn inst(&mut self, inst: &Inst, pools: &Pools) {
        self.uleb(inst.dst);
        match &inst.op {
            InstOp::ConstStr(s) => {
                self.u8(0x01);
                self.uleb(pools.str_idx[s]);
            }
            InstOp::ConstBytes(b) => {
                self.u8(0x02);
                self.uleb(pools.blob_idx[b]);
            }
            InstOp::Copy(a) => {
                self.u8(0x03);
                self.operand(a);
            }
            InstOp::Add(a, b) => {
                self.u8(0x10);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Sub(a, b) => {
                self.u8(0x11);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Mul(a, b) => {
                self.u8(0x12);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Div(a, b) => {
                self.u8(0x13);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Mod(a, b) => {
                self.u8(0x14);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Neg(a) => {
                self.u8(0x15);
                self.operand(a);
            }
            InstOp::WAdd(a, b) => {
                self.u8(0x16);
                self.operand(a);
                self.operand(b);
            }
            InstOp::WSub(a, b) => {
                self.u8(0x17);
                self.operand(a);
                self.operand(b);
            }
            InstOp::WMul(a, b) => {
                self.u8(0x18);
                self.operand(a);
                self.operand(b);
            }
            InstOp::BitAnd(a, b) => {
                self.u8(0x19);
                self.operand(a);
                self.operand(b);
            }
            InstOp::BitOr(a, b) => {
                self.u8(0x1a);
                self.operand(a);
                self.operand(b);
            }
            InstOp::BitXor(a, b) => {
                self.u8(0x1b);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Shl(a, b) => {
                self.u8(0x1c);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Shr(a, b) => {
                self.u8(0x1d);
                self.operand(a);
                self.operand(b);
            }
            InstOp::UShr(a, b) => {
                self.u8(0x1e);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Eq(a, b) => {
                self.u8(0x20);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Ne(a, b) => {
                self.u8(0x21);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Lt(a, b) => {
                self.u8(0x22);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Le(a, b) => {
                self.u8(0x23);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Gt(a, b) => {
                self.u8(0x24);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Ge(a, b) => {
                self.u8(0x25);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Not(a) => {
                self.u8(0x26);
                self.operand(a);
            }
            InstOp::And(a, b) => {
                self.u8(0x27);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Or(a, b) => {
                self.u8(0x28);
                self.operand(a);
                self.operand(b);
            }
            InstOp::Sel(a, b, c) => {
                self.u8(0x29);
                self.operand(a);
                self.operand(b);
                self.operand(c);
            }
            InstOp::Tup(ops) => {
                self.u8(0x30);
                self.operands(ops);
            }
            InstOp::Proj(idx, a) => {
                self.u8(0x31);
                self.uleb(*idx);
                self.operand(a);
            }
            InstOp::Inj(idx, ty, a) => {
                self.u8(0x32);
                self.uleb(*idx);
                self.uleb(pools.type_idx[&ty.canonicalize()]);
                self.operand(a);
            }
            InstOp::StrLen(a) => {
                self.u8(0x40);
                self.operand(a);
            }
            InstOp::BytesLen(a) => {
                self.u8(0x41);
                self.operand(a);
            }
            InstOp::StrConcat(a, b) => {
                self.u8(0x42);
                self.operand(a);
                self.operand(b);
            }
            InstOp::BytesConcat(a, b) => {
                self.u8(0x43);
                self.operand(a);
                self.operand(b);
            }
            InstOp::StrSlice(a, b, c) => {
                self.u8(0x44);
                self.operand(a);
                self.operand(b);
                self.operand(c);
            }
            InstOp::BytesSlice(a, b, c) => {
                self.u8(0x45);
                self.operand(a);
                self.operand(b);
                self.operand(c);
            }
            InstOp::ByteAt(a, b) => {
                self.u8(0x46);
                self.operand(a);
                self.operand(b);
            }
            InstOp::StrToBytes(a) => {
                self.u8(0x47);
                self.operand(a);
            }
            InstOp::BytesToStr(a) => {
                self.u8(0x48);
                self.operand(a);
            }
            InstOp::ListNew(ty) => {
                self.u8(0x50);
                self.uleb(pools.type_idx[&ty.canonicalize()]);
            }
            InstOp::ListOf(ty, ops) => {
                self.u8(0x51);
                self.uleb(pools.type_idx[&ty.canonicalize()]);
                self.operands(ops);
            }
            InstOp::ListLen(a) => {
                self.u8(0x52);
                self.operand(a);
            }
            InstOp::ListPush(a, b) => {
                self.u8(0x53);
                self.operand(a);
                self.operand(b);
            }
            InstOp::ListGet(a, b) => {
                self.u8(0x54);
                self.operand(a);
                self.operand(b);
            }
            InstOp::ListSet(a, b, c) => {
                self.u8(0x55);
                self.operand(a);
                self.operand(b);
                self.operand(c);
            }
            InstOp::MapNew(k, v) => {
                self.u8(0x56);
                self.uleb(pools.type_idx[&k.canonicalize()]);
                self.uleb(pools.type_idx[&v.canonicalize()]);
            }
            InstOp::MapLen(a) => {
                self.u8(0x57);
                self.operand(a);
            }
            InstOp::MapGet(a, b) => {
                self.u8(0x58);
                self.operand(a);
                self.operand(b);
            }
            InstOp::MapPut(a, b, c) => {
                self.u8(0x59);
                self.operand(a);
                self.operand(b);
                self.operand(c);
            }
            InstOp::MapDel(a, b) => {
                self.u8(0x5a);
                self.operand(a);
                self.operand(b);
            }
            InstOp::MapKeys(a) => {
                self.u8(0x5b);
                self.operand(a);
            }
            InstOp::Call(target, ops) => {
                self.u8(0x60);
                match target {
                    CallTarget::Node(id) => {
                        self.u8(0);
                        self.node_id(id);
                    }
                    CallTarget::SelfNode => self.u8(1),
                    CallTarget::Scc(idx) => {
                        self.u8(2);
                        self.uleb(*idx);
                    }
                }
                self.operands(ops);
            }
            InstOp::Emit(a) => {
                self.u8(0x70);
                self.operand(a);
            }
            InstOp::ClockNow => self.u8(0x71),
            InstOp::RandI64 => self.u8(0x72),
            InstOp::FsRead(a) => {
                self.u8(0x73);
                self.operand(a);
            }
            InstOp::NetCall(a, b) => {
                self.u8(0x74);
                self.operand(a);
                self.operand(b);
            }
            InstOp::FsWrite(a, b, c) => {
                self.u8(0x75);
                self.operand(a);
                self.operand(b);
                self.operand(c);
            }
            InstOp::FsRename(a, b) => {
                self.u8(0x76);
                self.operand(a);
                self.operand(b);
            }
            InstOp::FsRemove(a) => {
                self.u8(0x77);
                self.operand(a);
            }
            InstOp::Assert(a) => {
                self.u8(0x78);
                self.operand(a);
            }
            InstOp::Hole { hole_id, ty, hints } => {
                self.u8(0x7f);
                self.uleb(*hole_id);
                self.uleb(pools.type_idx[&ty.canonicalize()]);
                self.operands(hints);
            }
        }
    }

    fn branch_target(&mut self, t: &BranchTarget) {
        self.uleb(t.block);
        self.operands(&t.args);
    }

    fn opt_region(&mut self, region: Option<&Region>, pools: &Pools) {
        let Some(region) = region else {
            self.u8(0);
            return;
        };
        self.u8(1);
        let canonical = region.canonicalize();
        self.uleb(canonical.blocks.len() as u32);
        for block in &canonical.blocks {
            self.uleb(block.params.len() as u32);
            for p in &block.params {
                self.uleb(pools.type_idx[&p.canonicalize()]);
            }
            let mut bflags = 0u8;
            if block.is_loop {
                bflags |= 1;
            }
            if block.inv.is_some() {
                bflags |= 2;
            }
            if block.dec.is_some() {
                bflags |= 4;
            }
            self.u8(bflags);
            if let Some(inv) = &block.inv {
                self.operand(inv);
            }
            if let Some(dec) = &block.dec {
                self.operand(dec);
            }
            self.uleb(block.insts.len() as u32);
            for inst in &block.insts {
                self.inst(inst, pools);
            }
            match &block.term {
                Terminator::Ret(op) => {
                    self.u8(0);
                    self.operand(op);
                }
                Terminator::Jmp(t) => {
                    self.u8(1);
                    self.branch_target(t);
                }
                Terminator::Br {
                    cond,
                    then_target,
                    else_target,
                } => {
                    self.u8(2);
                    self.operand(cond);
                    self.branch_target(then_target);
                    self.branch_target(else_target);
                }
                Terminator::Match { scrutinee, arms } => {
                    self.u8(3);
                    self.operand(scrutinee);
                    self.uleb(arms.len() as u32);
                    for arm in arms {
                        self.branch_target(arm);
                    }
                }
                Terminator::Trap(reason) => {
                    self.u8(4);
                    self.uleb(pools.str_idx[reason]);
                }
            }
        }
    }

    fn mocks(&mut self, mocks: &TestMocks, pools: &Pools) {
        if mocks.is_empty() {
            self.u8(0);
            return;
        }
        self.u8(1);
        match &mocks.clock {
            None => self.u8(0),
            Some(xs) => {
                self.u8(1);
                self.uleb(xs.len() as u32);
                for x in xs {
                    self.i64(*x);
                }
            }
        }
        match &mocks.rand {
            None => self.u8(0),
            Some(xs) => {
                self.u8(1);
                self.uleb(xs.len() as u32);
                for x in xs {
                    self.i64(*x);
                }
            }
        }
        self.uleb(mocks.fs.len() as u32);
        for (k, v) in &mocks.fs {
            self.uleb(pools.str_idx[k]);
            self.uleb(pools.blob_idx[v]);
        }
        self.uleb(mocks.net.len() as u32);
        for (k, v) in &mocks.net {
            self.uleb(pools.str_idx[k]);
            self.uleb(pools.blob_idx[v]);
        }
    }
}

pub fn encode_payload(module: &Module) -> Result<Vec<u8>, Diagnostic> {
    let mut pools = Pools::new();
    pools.collect_types(module)?;
    pools.collect_strings_and_blobs(module)?;

    let mut enc = Encoder::new();
    enc.u32(IR_VERSION);
    enc.raw_str(&module.name)?;

    // Section 1: Type Table
    enc.uleb(pools.types.len() as u32);
    for ty in &pools.types {
        match ty {
            Type::Unit => enc.u8(0x00),
            Type::Bool => enc.u8(0x01),
            Type::I64 => enc.u8(0x02),
            Type::Bytes => enc.u8(0x03),
            Type::Str => enc.u8(0x04),
            Type::Unknown => return Err(encode_err("Type::Unknown is not serializable")),
            Type::Tuple(items) => {
                enc.u8(0x10);
                enc.uleb(items.len() as u32);
                for item in items {
                    enc.uleb(pools.type_idx[item]);
                }
            }
            Type::Sum(items) => {
                enc.u8(0x11);
                enc.uleb(items.len() as u32);
                for item in items {
                    enc.uleb(pools.type_idx[item]);
                }
            }
            Type::List(inner) => {
                enc.u8(0x12);
                enc.uleb(pools.type_idx[inner]);
            }
            Type::Map(k, v) => {
                enc.u8(0x13);
                enc.uleb(pools.type_idx[k]);
                enc.uleb(pools.type_idx[v]);
            }
        }
    }

    // Section 2: Constant Pools (Strings, then Blobs)
    enc.uleb(pools.strings.len() as u32);
    for s in &pools.strings {
        enc.raw_str(s)?;
    }
    enc.uleb(pools.blobs.len() as u32);
    for b in &pools.blobs {
        enc.raw_bytes(b)?;
    }

    // Section 3: Node Table (sorted by 32-byte NodeId via BTreeMap)
    enc.uleb(module.nodes.len() as u32);
    for (id, node) in &module.nodes {
        enc.node_id(id);
        let mut body_enc = Encoder::new();
        body_enc.u8(match node.kind {
            NodeKind::Fn => 0,
            NodeKind::Test => 1,
        });
        body_enc.uleb(node.params.len() as u32);
        for p in &node.params {
            body_enc.uleb(pools.type_idx[&p.canonicalize()]);
        }
        body_enc.uleb(pools.type_idx[&node.return_type.canonicalize()]);
        body_enc.u8(effects_to_bits(&node.effects));
        body_enc.uleb(node.scc_members.len() as u32);
        for member in &node.scc_members {
            body_enc.node_id(member);
        }
        body_enc.opt_region(node.dec.as_ref(), &pools);
        body_enc.opt_region(node.pre.as_ref(), &pools);
        body_enc.opt_region(node.post.as_ref(), &pools);
        body_enc.opt_region(node.body.as_ref(), &pools);
        body_enc.mocks(&node.mocks, &pools);

        let body_len = u32::try_from(body_enc.bytes.len())
            .map_err(|_| encode_err("node body exceeds u32 bytes"))?;
        enc.u32(body_len);
        enc.bytes.extend_from_slice(&body_enc.bytes);
    }

    // Section 4: Alias Directory (sorted by alias string)
    enc.uleb(module.aliases.len() as u32);
    for (alias, id) in &module.aliases {
        enc.uleb(pools.str_idx[alias]);
        enc.node_id(id);
    }

    // Section 5: Certificates (if any)
    if !module.certs.is_empty() {
        enc.uleb(module.certs.len() as u32);
        for (id, cert) in &module.certs {
            enc.node_id(id);
            let json_bytes =
                serde_json::to_vec(cert).map_err(|e| encode_err(format!("cert encode: {e}")))?;
            enc.raw_bytes(&json_bytes)?;
        }
    }

    Ok(enc.bytes)
}

pub fn encode_module(module: &Module) -> Result<Vec<u8>, Diagnostic> {
    let payload = encode_payload(module)?;
    let payload_len = u32::try_from(payload.len())
        .map_err(|_| Diagnostic::error("E_MODULE_SIZE", "payload exceeds u32 limit"))?;
    if HEADER_BYTES + payload.len() > MAX_MODULE_BYTES {
        return Err(Diagnostic::error(
            "E_MODULE_SIZE",
            format!("module exceeds {MAX_MODULE_BYTES} bytes"),
        ));
    }
    let mut flags = 0u16;
    if module.has_holes() {
        flags |= FLAG_PARTIAL;
    }
    if !module.certs.is_empty() {
        flags |= FLAG_HAS_CERTS;
    }
    if module.total_proven {
        flags |= FLAG_TOTAL_PROVEN;
    }

    let mut out = Vec::with_capacity(HEADER_BYTES + payload.len());
    out.extend_from_slice(MAGIC_PREFIX);
    out.push(FORMAT_VERSION);
    out.extend_from_slice(&flags.to_le_bytes());
    out.extend_from_slice(&0u16.to_le_bytes());
    out.extend_from_slice(&payload_len.to_le_bytes());
    out.extend_from_slice(&Sha256::digest(&payload));
    out.extend_from_slice(&payload);
    Ok(out)
}

/// The types of a file with the number of their parts. Every use copies the whole type and is
/// charged first.
#[derive(Default)]
struct TypeTable {
    entries: Vec<(Type, usize)>,
    budget: TypeBudget,
}

impl TypeTable {
    fn add(&mut self, ty: Type) -> Result<(), Diagnostic> {
        let parts = ty.parts();
        if parts > MAX_TYPE_PARTS {
            return Err(TypeBudget::type_too_large());
        }
        // The types inside were charged when they were copied into this one.
        self.budget.charge(1)?;
        self.entries.push((ty, parts));
        Ok(())
    }
}

/// The texts and byte blocks of a file.
struct ConstPools {
    strings: Vec<String>,
    blobs: Vec<Vec<u8>>,
    budget: TextBudget,
}

struct Decoder<'a> {
    bytes: &'a [u8],
    pos: usize,
}

impl<'a> Decoder<'a> {
    fn new(bytes: &'a [u8]) -> Self {
        Self { bytes, pos: 0 }
    }

    fn take(&mut self, n: usize) -> Result<&'a [u8], Diagnostic> {
        let end = self
            .pos
            .checked_add(n)
            .ok_or_else(|| decode_err("offset overflow"))?;
        if end > self.bytes.len() {
            return Err(decode_err("unexpected end of binary payload"));
        }
        let s = &self.bytes[self.pos..end];
        self.pos = end;
        Ok(s)
    }

    fn u8(&mut self) -> Result<u8, Diagnostic> {
        Ok(self.take(1)?[0])
    }

    fn u32(&mut self) -> Result<u32, Diagnostic> {
        Ok(u32::from_le_bytes(self.take(4)?.try_into().unwrap()))
    }

    fn i64(&mut self) -> Result<i64, Diagnostic> {
        Ok(i64::from_le_bytes(self.take(8)?.try_into().unwrap()))
    }

    fn uleb(&mut self) -> Result<u32, Diagnostic> {
        let mut result = 0u32;
        let mut shift = 0;
        for _ in 0..5 {
            let byte = self.u8()?;
            let low = (byte & 0x7f) as u32;
            if shift == 28 && (byte & 0xf0) != 0 {
                return Err(decode_err("uleb128 overflow"));
            }
            result |= low << shift;
            if (byte & 0x80) == 0 {
                return Ok(result);
            }
            shift += 7;
        }
        Err(decode_err("unterminated uleb128"))
    }

    fn sleb64(&mut self) -> Result<i64, Diagnostic> {
        let mut result = 0i64;
        let mut shift = 0;
        for _ in 0..10 {
            let byte = self.u8()?;
            if shift == 63 && byte != 0x00 && byte != 0x7f {
                return Err(decode_err("sleb64 overflow"));
            }
            result |= ((byte & 0x7f) as i64) << shift;
            shift += 7;
            if (byte & 0x80) == 0 {
                if shift < 64 && (byte & 0x40) != 0 {
                    result |= !0i64 << shift;
                }
                return Ok(result);
            }
        }
        Err(decode_err("unterminated sleb64"))
    }

    fn count(&mut self) -> Result<usize, Diagnostic> {
        let c = self.uleb()? as usize;
        if c > MAX_ITEMS {
            return Err(decode_err(format!(
                "collection count {c} exceeds {MAX_ITEMS}"
            )));
        }
        Ok(c)
    }

    fn raw_bytes(&mut self) -> Result<Vec<u8>, Diagnostic> {
        let len = self.uleb()? as usize;
        Ok(self.take(len)?.to_vec())
    }

    fn raw_str(&mut self) -> Result<String, Diagnostic> {
        let bytes = self.raw_bytes()?;
        String::from_utf8(bytes).map_err(|_| decode_err("invalid UTF-8 in binary payload"))
    }

    fn node_id(&mut self) -> Result<NodeId, Diagnostic> {
        let mut arr = [0u8; 32];
        arr.copy_from_slice(self.take(32)?);
        Ok(NodeId(arr))
    }

    fn operand(&mut self) -> Result<Operand, Diagnostic> {
        match self.u8()? {
            0 => Ok(Operand::Unit),
            1 => Ok(Operand::Bool(false)),
            2 => Ok(Operand::Bool(true)),
            3 => Ok(Operand::I64(self.sleb64()?)),
            4 => Ok(Operand::Param(self.uleb()?)),
            5 => Ok(Operand::Ret),
            6 => Ok(Operand::BlockParam(self.uleb()?)),
            7 => Ok(Operand::Reg(self.uleb()?)),
            tag => Err(decode_err(format!("unknown operand tag {tag}"))),
        }
    }

    fn operands(&mut self) -> Result<Vec<Operand>, Diagnostic> {
        let n = self.count()?;
        let mut out = Vec::with_capacity(n.min(4096));
        for _ in 0..n {
            out.push(self.operand()?);
        }
        Ok(out)
    }

    fn get_type(&mut self, types: &TypeTable) -> Result<Type, Diagnostic> {
        let idx = self.uleb()? as usize;
        let (ty, parts) = types
            .entries
            .get(idx)
            .ok_or_else(|| decode_err(format!("out-of-bounds TypeIdx {idx}")))?;
        types.budget.charge(*parts)?;
        Ok(ty.clone())
    }

    fn get_str(&mut self, consts: &ConstPools) -> Result<String, Diagnostic> {
        let idx = self.uleb()? as usize;
        let text = consts.strings.get(idx);
        let text = text.ok_or_else(|| decode_err(format!("out-of-bounds StrIdx {idx}")))?;
        consts.budget.charge(text.as_bytes())?;
        Ok(text.clone())
    }

    fn get_blob(&mut self, consts: &ConstPools) -> Result<Vec<u8>, Diagnostic> {
        let idx = self.uleb()? as usize;
        let blob = consts.blobs.get(idx);
        let blob = blob.ok_or_else(|| decode_err(format!("out-of-bounds BlobIdx {idx}")))?;
        consts.budget.charge(blob)?;
        Ok(blob.clone())
    }

    fn inst(&mut self, types: &TypeTable, consts: &ConstPools) -> Result<Inst, Diagnostic> {
        let dst = self.uleb()?;
        let op = match self.u8()? {
            0x01 => InstOp::ConstStr(self.get_str(consts)?),
            0x02 => InstOp::ConstBytes(self.get_blob(consts)?),
            0x03 => InstOp::Copy(self.operand()?),
            0x10 => InstOp::Add(self.operand()?, self.operand()?),
            0x11 => InstOp::Sub(self.operand()?, self.operand()?),
            0x12 => InstOp::Mul(self.operand()?, self.operand()?),
            0x13 => InstOp::Div(self.operand()?, self.operand()?),
            0x14 => InstOp::Mod(self.operand()?, self.operand()?),
            0x15 => InstOp::Neg(self.operand()?),
            0x16 => InstOp::WAdd(self.operand()?, self.operand()?),
            0x17 => InstOp::WSub(self.operand()?, self.operand()?),
            0x18 => InstOp::WMul(self.operand()?, self.operand()?),
            0x19 => InstOp::BitAnd(self.operand()?, self.operand()?),
            0x1a => InstOp::BitOr(self.operand()?, self.operand()?),
            0x1b => InstOp::BitXor(self.operand()?, self.operand()?),
            0x1c => InstOp::Shl(self.operand()?, self.operand()?),
            0x1d => InstOp::Shr(self.operand()?, self.operand()?),
            0x1e => InstOp::UShr(self.operand()?, self.operand()?),
            0x20 => InstOp::Eq(self.operand()?, self.operand()?),
            0x21 => InstOp::Ne(self.operand()?, self.operand()?),
            0x22 => InstOp::Lt(self.operand()?, self.operand()?),
            0x23 => InstOp::Le(self.operand()?, self.operand()?),
            0x24 => InstOp::Gt(self.operand()?, self.operand()?),
            0x25 => InstOp::Ge(self.operand()?, self.operand()?),
            0x26 => InstOp::Not(self.operand()?),
            0x27 => InstOp::And(self.operand()?, self.operand()?),
            0x28 => InstOp::Or(self.operand()?, self.operand()?),
            0x29 => InstOp::Sel(self.operand()?, self.operand()?, self.operand()?),
            0x30 => InstOp::Tup(self.operands()?),
            0x31 => InstOp::Proj(self.uleb()?, self.operand()?),
            0x32 => {
                let idx = self.uleb()?;
                let ty = self.get_type(types)?;
                InstOp::Inj(idx, ty, self.operand()?)
            }
            0x40 => InstOp::StrLen(self.operand()?),
            0x41 => InstOp::BytesLen(self.operand()?),
            0x42 => InstOp::StrConcat(self.operand()?, self.operand()?),
            0x43 => InstOp::BytesConcat(self.operand()?, self.operand()?),
            0x44 => InstOp::StrSlice(self.operand()?, self.operand()?, self.operand()?),
            0x45 => InstOp::BytesSlice(self.operand()?, self.operand()?, self.operand()?),
            0x46 => InstOp::ByteAt(self.operand()?, self.operand()?),
            0x47 => InstOp::StrToBytes(self.operand()?),
            0x48 => InstOp::BytesToStr(self.operand()?),
            0x50 => InstOp::ListNew(self.get_type(types)?),
            0x51 => InstOp::ListOf(self.get_type(types)?, self.operands()?),
            0x52 => InstOp::ListLen(self.operand()?),
            0x53 => InstOp::ListPush(self.operand()?, self.operand()?),
            0x54 => InstOp::ListGet(self.operand()?, self.operand()?),
            0x55 => InstOp::ListSet(self.operand()?, self.operand()?, self.operand()?),
            0x56 => InstOp::MapNew(self.get_type(types)?, self.get_type(types)?),
            0x57 => InstOp::MapLen(self.operand()?),
            0x58 => InstOp::MapGet(self.operand()?, self.operand()?),
            0x59 => InstOp::MapPut(self.operand()?, self.operand()?, self.operand()?),
            0x5a => InstOp::MapDel(self.operand()?, self.operand()?),
            0x5b => InstOp::MapKeys(self.operand()?),
            0x60 => {
                let target = match self.u8()? {
                    0 => CallTarget::Node(self.node_id()?),
                    1 => CallTarget::SelfNode,
                    2 => CallTarget::Scc(self.uleb()?),
                    t => return Err(decode_err(format!("unknown call target tag {t}"))),
                };
                InstOp::Call(target, self.operands()?)
            }
            0x70 => InstOp::Emit(self.operand()?),
            0x71 => InstOp::ClockNow,
            0x72 => InstOp::RandI64,
            0x73 => InstOp::FsRead(self.operand()?),
            0x74 => InstOp::NetCall(self.operand()?, self.operand()?),
            0x75 => InstOp::FsWrite(self.operand()?, self.operand()?, self.operand()?),
            0x76 => InstOp::FsRename(self.operand()?, self.operand()?),
            0x77 => InstOp::FsRemove(self.operand()?),
            0x78 => InstOp::Assert(self.operand()?),
            0x7f => {
                let hole_id = self.uleb()?;
                let ty = self.get_type(types)?;
                let hints = self.operands()?;
                InstOp::Hole { hole_id, ty, hints }
            }
            code => {
                return Err(decode_err(format!(
                    "unknown instruction opcode 0x{code:02x}"
                )))
            }
        };
        Ok(Inst { dst, op })
    }

    fn branch_target(&mut self) -> Result<BranchTarget, Diagnostic> {
        Ok(BranchTarget {
            block: self.uleb()?,
            args: self.operands()?,
        })
    }

    fn opt_region(
        &mut self,
        types: &TypeTable,
        consts: &ConstPools,
    ) -> Result<Option<Region>, Diagnostic> {
        match self.u8()? {
            0 => Ok(None),
            1 => {
                let bcount = self.count()?;
                let mut blocks = Vec::with_capacity(bcount.min(4096));
                let mut next_reg = 0u32;
                for _ in 0..bcount {
                    let pcount = self.count()?;
                    let mut params = Vec::with_capacity(pcount.min(256));
                    for _ in 0..pcount {
                        params.push(self.get_type(types)?);
                    }
                    let bflags = self.u8()?;
                    if bflags & !0x07 != 0 {
                        return Err(decode_err(format!("unknown block flags 0x{bflags:02x}")));
                    }
                    let is_loop = (bflags & 1) != 0;
                    let inv = if (bflags & 2) != 0 {
                        Some(self.operand()?)
                    } else {
                        None
                    };
                    let dec = if (bflags & 4) != 0 {
                        Some(self.operand()?)
                    } else {
                        None
                    };
                    let icount = self.count()?;
                    let mut insts = Vec::with_capacity(icount.min(4096));
                    for _ in 0..icount {
                        let inst = self.inst(types, consts)?;
                        // A node id counts registers in listed order. A file with other numbers
                        // would share that id, and a backend that counts would run another program.
                        if inst.dst != next_reg {
                            return Err(decode_err(format!(
                                "register %{} is listed where %{next_reg} belongs",
                                inst.dst
                            )));
                        }
                        next_reg += 1;
                        insts.push(inst);
                    }
                    let term = match self.u8()? {
                        0 => Terminator::Ret(self.operand()?),
                        1 => Terminator::Jmp(self.branch_target()?),
                        2 => Terminator::Br {
                            cond: self.operand()?,
                            then_target: self.branch_target()?,
                            else_target: self.branch_target()?,
                        },
                        3 => {
                            let scrutinee = self.operand()?;
                            let acount = self.count()?;
                            let mut arms = Vec::with_capacity(acount.min(256));
                            for _ in 0..acount {
                                arms.push(self.branch_target()?);
                            }
                            Terminator::Match { scrutinee, arms }
                        }
                        4 => Terminator::Trap(self.get_str(consts)?),
                        t => return Err(decode_err(format!("unknown terminator tag {t}"))),
                    };
                    blocks.push(crate::ir::Block {
                        params,
                        is_loop,
                        inv,
                        dec,
                        insts,
                        term,
                    });
                }
                Ok(Some(Region { blocks }))
            }
            tag => Err(decode_err(format!("invalid optional region tag {tag}"))),
        }
    }

    fn mocks(&mut self, consts: &ConstPools) -> Result<TestMocks, Diagnostic> {
        match self.u8()? {
            0 => Ok(TestMocks::default()),
            1 => {
                let clock = match self.u8()? {
                    0 => None,
                    1 => {
                        let n = self.count()?;
                        let mut xs = Vec::with_capacity(n.min(4096));
                        for _ in 0..n {
                            xs.push(self.i64()?);
                        }
                        Some(xs)
                    }
                    t => return Err(decode_err(format!("invalid clock mock tag {t}"))),
                };
                let rand = match self.u8()? {
                    0 => None,
                    1 => {
                        let n = self.count()?;
                        let mut xs = Vec::with_capacity(n.min(4096));
                        for _ in 0..n {
                            xs.push(self.i64()?);
                        }
                        Some(xs)
                    }
                    t => return Err(decode_err(format!("invalid rand mock tag {t}"))),
                };
                let fs_count = self.count()?;
                let mut fs_map = BTreeMap::new();
                for _ in 0..fs_count {
                    let k = self.get_str(consts)?;
                    let v = self.get_blob(consts)?;
                    fs_map.insert(k, v);
                }
                let net_count = self.count()?;
                let mut net_map = BTreeMap::new();
                for _ in 0..net_count {
                    let k = self.get_str(consts)?;
                    let v = self.get_blob(consts)?;
                    net_map.insert(k, v);
                }
                Ok(TestMocks {
                    clock,
                    rand,
                    fs: fs_map,
                    net: net_map,
                })
            }
            t => Err(decode_err(format!("invalid mocks tag {t}"))),
        }
    }
}

pub fn decode_payload(bytes: &[u8], flags: u16) -> Result<Module, Diagnostic> {
    let mut dec = Decoder::new(bytes);
    let ir_ver = dec.u32()?;
    if ir_ver != IR_VERSION {
        return Err(Diagnostic::error(
            "E_IR_VERSION",
            format!("unsupported IR version {ir_ver}; expected {IR_VERSION}"),
        )
        .detail("expected", IR_VERSION)
        .detail("found", ir_ver));
    }
    let module_name = dec.raw_str()?;

    // Section 1: Type Table
    let type_count = dec.count()?;
    let mut types = TypeTable::default();
    for _ in 0..type_count {
        let ty = match dec.u8()? {
            0x00 => Type::Unit,
            0x01 => Type::Bool,
            0x02 => Type::I64,
            0x03 => Type::Bytes,
            0x04 => Type::Str,
            0x10 => {
                let arity = dec.count()?;
                if arity == 0 || arity > 255 {
                    return Err(decode_err(format!(
                        "invalid tuple arity {arity} in TypeTable"
                    )));
                }
                let mut items = Vec::with_capacity(arity);
                for _ in 0..arity {
                    items.push(dec.get_type(&types)?);
                }
                Type::Tuple(items)
            }
            0x11 => {
                let arity = dec.count()?;
                if !(2..=255).contains(&arity) {
                    return Err(decode_err(format!(
                        "invalid sum arity {arity} in TypeTable"
                    )));
                }
                let mut items = Vec::with_capacity(arity);
                for _ in 0..arity {
                    items.push(dec.get_type(&types)?);
                }
                Type::Sum(items)
            }
            0x12 => Type::List(Box::new(dec.get_type(&types)?)),
            0x13 => {
                let k = dec.get_type(&types)?;
                let v = dec.get_type(&types)?;
                Type::Map(Box::new(k), Box::new(v))
            }
            tag => return Err(decode_err(format!("unknown type tag 0x{tag:02x}"))),
        };
        types.add(ty)?;
    }

    // Section 2: Constant Pools
    let str_count = dec.count()?;
    let mut strings = Vec::with_capacity(str_count.min(4096));
    for _ in 0..str_count {
        strings.push(dec.raw_str()?);
    }
    let blob_count = dec.count()?;
    let mut blobs = Vec::with_capacity(blob_count.min(4096));
    for _ in 0..blob_count {
        blobs.push(dec.raw_bytes()?);
    }
    let consts = ConstPools {
        strings,
        blobs,
        budget: TextBudget::default(),
    };

    // Section 3: Node Table (enforced ascending NodeId order)
    let node_count = dec.count()?;
    let mut nodes = BTreeMap::new();
    let mut prev_id: Option<NodeId> = None;
    for _ in 0..node_count {
        let id = dec.node_id()?;
        if let Some(prev) = prev_id {
            if id <= prev {
                return Err(decode_err("Node Table is not strictly sorted by NodeId"));
            }
        }
        prev_id = Some(id);
        let body_len = dec.u32()? as usize;
        let body_slice = dec.take(body_len)?;
        let mut ndec = Decoder::new(body_slice);
        let kind = match ndec.u8()? {
            0 => NodeKind::Fn,
            1 => NodeKind::Test,
            k => return Err(decode_err(format!("unknown node kind {k}"))),
        };
        let pcount = ndec.count()?;
        let mut params = Vec::with_capacity(pcount.min(256));
        for _ in 0..pcount {
            params.push(ndec.get_type(&types)?);
        }
        let return_type = ndec.get_type(&types)?;
        let effects = effects_from_bits(ndec.u8()?).map_err(decode_err)?;
        let scc_count = ndec.count()?;
        let mut scc_members = Vec::with_capacity(scc_count.min(256));
        for _ in 0..scc_count {
            scc_members.push(ndec.node_id()?);
        }
        let dec_reg = ndec.opt_region(&types, &consts)?;
        let pre = ndec.opt_region(&types, &consts)?;
        let post = ndec.opt_region(&types, &consts)?;
        let body = ndec.opt_region(&types, &consts)?;
        let mocks = ndec.mocks(&consts)?;
        if ndec.pos != body_slice.len() {
            return Err(decode_err("trailing bytes inside encoded node entry"));
        }
        nodes.insert(
            id,
            Node {
                id,
                kind,
                params,
                return_type,
                effects,
                dec: dec_reg,
                pre,
                post,
                body,
                mocks,
                scc_members,
            },
        );
    }

    // Section 4: Alias Directory
    let alias_count = dec.count()?;
    let mut aliases: BTreeMap<String, NodeId> = BTreeMap::new();
    for _ in 0..alias_count {
        let alias = dec.get_str(&consts)?;
        if let Some((prev, _)) = aliases.last_key_value() {
            if alias <= *prev {
                return Err(decode_err("Alias Directory is not strictly sorted"));
            }
        }
        let target = dec.node_id()?;
        if !nodes.contains_key(&target) {
            return Err(decode_err(format!(
                "alias '{alias}' targets missing NodeId {target}"
            )));
        }
        aliases.insert(alias, target);
    }

    // Section 5: Optional Certificates
    let mut certs = BTreeMap::new();
    if (flags & FLAG_HAS_CERTS) != 0 {
        let cert_count = dec.count()?;
        for _ in 0..cert_count {
            let id = dec.node_id()?;
            if !nodes.contains_key(&id) {
                return Err(decode_err(format!(
                    "certificate targets missing NodeId {id}"
                )));
            }
            let raw = dec.raw_bytes()?;
            let cert: VerificationCert = serde_json::from_slice(&raw)
                .map_err(|e| decode_err(format!("invalid certificate payload: {e}")))?;
            certs.insert(id, cert);
        }
    }

    if dec.pos != bytes.len() {
        return Err(decode_err("trailing bytes in binary payload"));
    }

    let header_total = (flags & FLAG_TOTAL_PROVEN) != 0;
    let module = Module {
        name: module_name,
        nodes,
        aliases,
        certs,
        total_proven: header_total,
        proofs_checked: false,
        uncalled: Vec::new(),
        replaced: Vec::new(),
        not_run: Vec::new(),
        guarded: Vec::new(),
    };

    verify_module_hashes(&module).map_err(|msg| Diagnostic::error("E_NODE_HASH_MISMATCH", msg))?;

    let actual_partial = module.has_holes();
    let header_partial = (flags & FLAG_PARTIAL) != 0;
    if actual_partial != header_partial {
        return Err(decode_err(format!(
            "header PARTIAL flag ({header_partial}) disagrees with actual hole presence ({actual_partial})"
        )));
    }
    if header_total {
        if actual_partial {
            return Err(decode_err(
                "header TOTAL_PROVEN flag cannot be set on a partial module with holes",
            ));
        }
        for (id, n) in &module.nodes {
            if n.effects.contains(&crate::ir::Effect::Diverge) {
                return Err(decode_err(format!(
                    "header TOTAL_PROVEN violation: node {id} declares 'diverge' effect"
                )));
            }
            if n.kind == NodeKind::Fn
                && n.effects.is_empty()
                && !matches!(module.certs.get(id), Some(VerificationCert::Proven { .. }))
            {
                return Err(decode_err(format!(
                    "header TOTAL_PROVEN violation: pure fn {id} lacks an embedded Proven certificate"
                )));
            }
        }
    }

    Ok(module)
}

pub fn decode_module(bytes: &[u8]) -> Result<Module, Diagnostic> {
    if bytes.len() > MAX_MODULE_BYTES {
        return Err(Diagnostic::error(
            "E_MODULE_SIZE",
            format!("module exceeds {MAX_MODULE_BYTES} bytes"),
        ));
    }
    if bytes.len() < HEADER_BYTES {
        return Err(Diagnostic::error(
            "E_MODULE_TRUNCATED",
            "module header is truncated (< 48 bytes)",
        ));
    }
    if &bytes[..7] != MAGIC_PREFIX {
        return Err(Diagnostic::error(
            "E_MODULE_MAGIC",
            "invalid BAIFAI module magic",
        ));
    }
    if bytes[7] != FORMAT_VERSION {
        return Err(Diagnostic::error(
            "E_MODULE_VERSION",
            format!(
                "unsupported binary format version {}; expected {FORMAT_VERSION}",
                bytes[7]
            ),
        )
        .detail("expected", FORMAT_VERSION)
        .detail("found", bytes[7]));
    }
    let flags = u16::from_le_bytes([bytes[8], bytes[9]]);
    if flags & !KNOWN_FLAGS != 0 {
        return Err(decode_err(format!("unknown container flags 0x{flags:04x}")));
    }
    let reserved = u16::from_le_bytes([bytes[10], bytes[11]]);
    if reserved != 0 {
        return Err(decode_err("non-zero reserved header field"));
    }
    let payload_len = u32::from_le_bytes(bytes[12..16].try_into().unwrap()) as usize;
    if bytes.len() != HEADER_BYTES + payload_len {
        return Err(Diagnostic::error(
            "E_MODULE_LENGTH",
            "module payload length does not match container header",
        ));
    }
    let payload = &bytes[HEADER_BYTES..];
    if Sha256::digest(payload).as_slice() != &bytes[16..48] {
        return Err(Diagnostic::error(
            "E_MODULE_INTEGRITY",
            "module payload failed SHA-256 integrity verification",
        ));
    }
    decode_payload(payload, flags)
}

/// The right to be the only one who writes a file, until this value is dropped. Whoever reads a file, changes what
/// it says and stores it again would undo what another process has stored in between.
///
/// The lock of a file `NAME` is the file `.NAME.lock` beside it, which is never replaced: a lock on `NAME` itself would
/// stay with the contents that the next writer throws away. The holder takes the name of the lock file away before it
/// lets go, and whoever gets the lock looks whether the name still leads to the file it has open. A killed process
/// leaves the name behind, which does no harm. The command written in BAIFAI keeps to the same rules
/// (`toolchain/native_rt.bfc`, "one writer at a time").
pub struct FileLock {
    path: PathBuf,
    name: PathBuf,
    _file: File,
}

impl FileLock {
    /// Waits until nobody else has the lock of `path`. Where a file system knows no locks, all go on without.
    pub fn take(path: &Path) -> Result<Self, Diagnostic> {
        no_link(path)?;
        Self::wait(path).map_err(|e| cannot("write", path, &e))
    }

    fn wait(path: &Path) -> io::Result<Self> {
        if let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
            match fs::create_dir_all(parent) {
                // It is a file. The lock can't be opened then, and that says so.
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
                made => made?,
            }
        }
        let mut name = OsString::from(".");
        name.push(path.file_name().unwrap_or("module.bf".as_ref()));
        name.push(".lock");
        let name = path.with_file_name(name);
        for _ in 0..10_000 {
            let (file, locked) = open_locked(&name)?;
            if !locked || leads_to(&name, &file) {
                return Ok(Self {
                    path: path.to_owned(),
                    name,
                    _file: file,
                });
            }
        }
        Err(io::Error::other("its lock can't be had"))
    }

    /// Stores `bytes` whole: the file has its old contents or these, whatever happens.
    pub fn write(&self, bytes: &[u8]) -> Result<(), Diagnostic> {
        let pid = std::process::id();
        let nonce = TEMP_NONCE.fetch_add(1, Ordering::Relaxed);
        let file_name = self
            .path
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("module.bf");
        let temp_path = self
            .path
            .with_file_name(format!(".{file_name}.{pid}.{nonce}.tmp"));
        fs::write(&temp_path, bytes)
            .and_then(|()| fs::rename(&temp_path, &self.path))
            .map_err(|e| {
                let _ = fs::remove_file(&temp_path);
                cannot("write", &self.path, &e)
            })
    }
}

/// `NAME.old` for the file `NAME`.
pub fn old_name(path: &Path) -> PathBuf {
    let mut name = path.as_os_str().to_owned();
    name.push(".old");
    name.into()
}

/// Whether the name ends with one of these endings. Some file systems take `A.BFC` and `a.bfc` for one file.
fn ends_with(path: &Path, endings: &[&str]) -> bool {
    let name = path.to_string_lossy().to_ascii_lowercase();
    endings.iter().any(|ending| name.ends_with(ending))
}

/// The name of the module that is built from the source `name`, as `lib.bf` from `lib.bfc`. `None`: no source is called so.
pub fn module_of_source(name: &str) -> Option<String> {
    let at = name.rfind('.')?;
    let ending = name[at..].to_ascii_lowercase();
    let is_source = matches!(&*ending, ".bfc" | ".bfp" | ".b" | ".json");
    is_source.then(|| format!("{}.bf", &name[..at]))
}

/// A module that takes the place of a source may be the end of the only copy of a program.
pub fn no_source(output: &Path) -> Result<(), Diagnostic> {
    if !ends_with(output, &[".bfc", ".bfp", ".b", ".json"]) {
        return Ok(());
    }
    let message = format!(
        "'{}' has the name of a source, and the output is a module: name a .bf file",
        output.display()
    );
    Err(Diagnostic::error("E_IO", message))
}

/// The same for a source that takes the place of a module.
pub fn no_module(output: &Path) -> Result<(), Diagnostic> {
    if !ends_with(output, &[".bf"]) {
        return Ok(());
    }
    let message = format!(
        "'{}' has the name of a module, and the output is a source: name a .bfc file",
        output.display()
    );
    Err(Diagnostic::error("E_IO", message))
}

/// A new file in the place of a link would leave the file that the link points to as it was.
fn no_link(path: &Path) -> Result<(), Diagnostic> {
    if !path.is_symlink() {
        return Ok(());
    }
    let message = format!("'{}' is a link: name the file it points to", path.display());
    Err(Diagnostic::error("E_IO", message))
}

/// Renames the file to `NAME.old` if it still holds exactly `bytes`.
pub fn set_aside(path: &Path, bytes: &[u8]) -> Result<(), Diagnostic> {
    no_link(path)?;
    let rename = || {
        let _lock = FileLock::wait(path)?;
        if fs::read(path).is_ok_and(|now| now == bytes) {
            fs::rename(path, old_name(path))?;
        }
        Ok(())
    };
    rename().map_err(|e| cannot("rename", path, &e))
}

impl Drop for FileLock {
    fn drop(&mut self) {
        // The name goes first. The lock ends when the file is closed, right after this.
        let _ = fs::remove_file(&self.name);
    }
}

fn cannot(act: &str, path: &Path, why: &io::Error) -> Diagnostic {
    let path = path.display();
    Diagnostic::error("E_IO", format!("cannot {act} '{path}': {why}"))
}

/// Opens the lock file, also one that another user has left behind.
fn open_lock_file(name: &Path, prepare: impl Fn(&mut OpenOptions)) -> io::Result<File> {
    let open = |write: bool| {
        let mut options = OpenOptions::new();
        options
            .read(true)
            .write(write)
            .create(write)
            .truncate(false);
        prepare(&mut options);
        options.open(name)
    };
    open(true).or_else(|e| match e.kind() {
        io::ErrorKind::PermissionDenied => open(false).map_err(|_| e),
        _ => Err(e),
    })
}

/// Opens the lock file and waits for its lock. `false`: there are no locks here.
#[cfg(target_os = "macos")]
fn open_locked(name: &Path) -> io::Result<(File, bool)> {
    use std::os::unix::fs::OpenOptionsExt;
    const O_EXLOCK: i32 = 0x20;
    let open = |flags| {
        open_lock_file(name, |options| {
            options.custom_flags(flags);
        })
    };
    match open(O_EXLOCK) {
        // ENOTSUP, EOPNOTSUPP, EINVAL, ENOLCK, ENOSYS
        Err(e) if matches!(e.raw_os_error(), Some(45 | 102 | 22 | 77 | 78)) => {
            Ok((open(0)?, false))
        }
        other => Ok((other?, true)),
    }
}

/// Opens the lock file and waits for its lock. `false`: there are no locks here.
#[cfg(not(target_os = "macos"))]
fn open_locked(name: &Path) -> io::Result<(File, bool)> {
    let file = open_lock_file(name, |_| ())?;
    loop {
        match file.lock() {
            Ok(()) => return Ok((file, true)),
            Err(e) if e.kind() == io::ErrorKind::Interrupted => {}
            // EOPNOTSUPP, EINVAL, ENOLCK, ENOSYS
            Err(e)
                if e.kind() == io::ErrorKind::Unsupported
                    || matches!(e.raw_os_error(), Some(95 | 22 | 37 | 38)) =>
            {
                return Ok((file, false));
            }
            Err(e) => return Err(e),
        }
    }
}

#[cfg(unix)]
fn leads_to(name: &Path, file: &File) -> bool {
    use std::os::unix::fs::MetadataExt;
    match (fs::metadata(name), file.metadata()) {
        (Ok(a), Ok(b)) => a.dev() == b.dev() && a.ino() == b.ino(),
        _ => false,
    }
}

#[cfg(not(unix))]
fn leads_to(_: &Path, _: &File) -> bool {
    true
}

/// Replaces a file as a whole, under its lock.
pub fn atomic_write_bytes(path: &Path, bytes: &[u8]) -> Result<(), Diagnostic> {
    FileLock::take(path)?.write(bytes)
}

/// Stores several files in their order, but none if one of the names is a link.
pub fn write_files(files: &[(PathBuf, Vec<u8>)]) -> Result<(), Diagnostic> {
    files.iter().try_for_each(|(path, _)| no_link(path))?;
    let mut files = files.iter();
    files.try_for_each(|(path, bytes)| atomic_write_bytes(path, bytes))
}

pub fn write_module(path: &Path, module: &Module) -> Result<(), Diagnostic> {
    let bytes = encode_module(module)?;
    atomic_write_bytes(path, &bytes)
}

pub fn read_module(path: &Path) -> Result<Module, Diagnostic> {
    let bytes = fs::read(path).map_err(|e| Diagnostic::error("E_IO", e.to_string()))?;
    decode_module(&bytes)
}
