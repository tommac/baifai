use crate::diagnostic::{summarize_val, Diagnostic};
use serde::{Deserialize, Deserializer, Serialize, Serializer};
use serde_json::{json, Value};
use std::cell::{Cell, RefCell};
use std::collections::{BTreeMap, BTreeSet};
use std::fmt;

/// 32-byte content-addressed semantic identity of a BAIFAI 2.0 node.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Default)]
pub struct NodeId(pub [u8; 32]);

impl NodeId {
    pub fn to_hex(self) -> String {
        let mut out = String::with_capacity(64);
        for byte in self.0 {
            use std::fmt::Write;
            let _ = write!(&mut out, "{byte:02x}");
        }
        out
    }

    pub fn from_hex(hex: &str) -> Result<Self, String> {
        let trimmed = hex.strip_prefix('#').unwrap_or(hex);
        if trimmed.len() != 64 {
            return Err(format!(
                "NodeId hex must be 64 lowercase hex chars, got length {}",
                trimmed.len()
            ));
        }
        let raw = trimmed.as_bytes();
        let mut bytes = [0u8; 32];
        for (i, slot) in bytes.iter_mut().enumerate() {
            let hi = decode_nibble(raw[2 * i]).ok_or_else(|| format!("invalid hex in '{hex}'"))?;
            let lo =
                decode_nibble(raw[2 * i + 1]).ok_or_else(|| format!("invalid hex in '{hex}'"))?;
            *slot = (hi << 4) | lo;
        }
        Ok(Self(bytes))
    }
}

fn decode_nibble(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        _ => None,
    }
}

impl fmt::Debug for NodeId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "NodeId({})", &self.to_hex()[..12])
    }
}

impl fmt::Display for NodeId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.to_hex())
    }
}

impl Serialize for NodeId {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(&self.to_hex())
    }
}

impl<'de> Deserialize<'de> for NodeId {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        let s = String::deserialize(deserializer)?;
        Self::from_hex(&s).map_err(serde::de::Error::custom)
    }
}

/// A type is written out in full wherever it is used, and a few bytes can name one that doubles
/// with every step. So the parts are counted: a type and every type inside it. The largest type
/// of the toolchain has 638 parts, and its largest module writes out 794,635.
pub const MAX_TYPE_PARTS: usize = 1 << 14;
/// The limit for the type table and all uses in a module, and for the values of one region.
pub const MAX_MODULE_TYPE_PARTS: usize = 1 << 22;

/// The checker keeps the dominators of every block, which grows with the square of their number.
/// The largest region of the toolchain has 1,245 blocks.
pub const MAX_REGION_BLOCKS: usize = 1 << 12;

/// The type parts that may still be written out. Charge them before the copy is made.
#[derive(Clone, Debug)]
pub struct TypeBudget {
    left: Cell<usize>,
    failed: RefCell<Option<Diagnostic>>,
}

impl Default for TypeBudget {
    fn default() -> Self {
        Self::new(MAX_MODULE_TYPE_PARTS)
    }
}

impl TypeBudget {
    pub fn new(parts: usize) -> Self {
        Self {
            left: Cell::new(parts),
            failed: RefCell::new(None),
        }
    }

    /// Fails for a type that is too large, and for every type once the budget is used up.
    pub fn charge(&self, parts: usize) -> Result<(), Diagnostic> {
        let error = if parts > MAX_TYPE_PARTS {
            Self::type_too_large()
        } else if let Some(left) = self.left.get().checked_sub(parts) {
            self.left.set(left);
            return Ok(());
        } else {
            self.left.set(0);
            Diagnostic::error(
                "E_MODULE_SIZE",
                format!("written out, the types have more than {MAX_MODULE_TYPE_PARTS} parts"),
            )
        };
        self.failed.borrow_mut().get_or_insert(error.clone());
        Err(error)
    }

    /// The first charge that failed, for code that could not stop at once.
    pub fn check(&self) -> Result<(), Diagnostic> {
        self.failed.borrow().clone().map_or(Ok(()), Err)
    }

    pub fn type_too_large() -> Diagnostic {
        Diagnostic::error(
            "E_MODULE_SIZE",
            format!("written out, a type has more than {MAX_TYPE_PARTS} parts"),
        )
    }
}

/// Structural, immutable BAIFAI 2.0 type universe.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Type {
    Unit,
    Bool,
    I64,
    Bytes,
    Str,
    Tuple(Vec<Type>),
    Sum(Vec<Type>),
    List(Box<Type>),
    Map(Box<Type>, Box<Type>),
    /// Checker-internal error recovery state; never serializable into `.bf`.
    Unknown,
}

impl Type {
    /// This type and every type inside it, counted as often as it is written.
    pub fn parts(&self) -> usize {
        1 + match self {
            Self::Tuple(items) | Self::Sum(items) => items.iter().map(Self::parts).sum(),
            Self::List(inner) => inner.parts(),
            Self::Map(k, v) => k.parts() + v.parts(),
            _ => 0,
        }
    }

    pub fn canonicalize(&self) -> Self {
        match self {
            Self::Tuple(items) if items.is_empty() => Self::Unit,
            Self::Tuple(items) => Self::Tuple(items.iter().map(Self::canonicalize).collect()),
            Self::Sum(items) => Self::Sum(items.iter().map(Self::canonicalize).collect()),
            Self::List(inner) => Self::List(Box::new(inner.canonicalize())),
            Self::Map(k, v) => Self::Map(Box::new(k.canonicalize()), Box::new(v.canonicalize())),
            other => other.clone(),
        }
    }

    pub fn contains_unknown(&self) -> bool {
        match self {
            Self::Unknown => true,
            Self::Unit | Self::Bool | Self::I64 | Self::Bytes | Self::Str => false,
            Self::Tuple(items) | Self::Sum(items) => items.iter().any(Self::contains_unknown),
            Self::List(inner) => inner.contains_unknown(),
            Self::Map(k, v) => k.contains_unknown() || v.contains_unknown(),
        }
    }

    pub fn to_json(&self) -> Value {
        match self {
            Self::Unit => json!("unit"),
            Self::Bool => json!("bool"),
            Self::I64 => json!("i64"),
            Self::Bytes => json!("bytes"),
            Self::Str => json!("str"),
            Self::Unknown => json!("unknown"),
            Self::Tuple(items) if items.is_empty() => json!("unit"),
            Self::Tuple(items) => {
                json!({ "tuple": items.iter().map(Self::to_json).collect::<Vec<_>>() })
            }
            Self::Sum(items) => {
                json!({ "sum": items.iter().map(Self::to_json).collect::<Vec<_>>() })
            }
            Self::List(inner) => json!({ "list": inner.to_json() }),
            Self::Map(k, v) => json!({ "map": [k.to_json(), v.to_json()] }),
        }
    }

    pub fn from_json(value: &Value) -> Result<Self, String> {
        Self::from_json_with(value, &mut |_| Ok(None))
    }

    /// `named` sees every type before it is read. It can give the type itself, for a name or a
    /// number that stands for one.
    pub fn from_json_with(
        value: &Value,
        named: &mut dyn FnMut(&Value) -> Result<Option<Self>, String>,
    ) -> Result<Self, String> {
        if let Some(ty) = named(value)? {
            return Ok(ty);
        }
        match value {
            Value::String(s) => match s.as_str() {
                "unit" | "Unit" => Ok(Self::Unit),
                "bool" | "Bool" => Ok(Self::Bool),
                "i64" | "Int" => Ok(Self::I64),
                "bytes" | "Bytes" => Ok(Self::Bytes),
                "str" | "String" => Ok(Self::Str),
                other => Err(format!("unknown primitive type '{other}'")),
            },
            Value::Object(map) if map.len() == 1 => {
                if let Some(arr) = map.get("tuple") {
                    let items = arr
                        .as_array()
                        .ok_or_else(|| "'tuple' type expects an array of types".to_owned())?;
                    if items.len() > 255 {
                        return Err("tuple arity exceeds 255".to_owned());
                    }
                    let parsed = items
                        .iter()
                        .map(|item| Self::from_json_with(item, named))
                        .collect::<Result<Vec<_>, _>>()?;
                    if parsed.is_empty() {
                        Ok(Self::Unit)
                    } else {
                        Ok(Self::Tuple(parsed))
                    }
                } else if let Some(arr) = map.get("sum") {
                    let items = arr
                        .as_array()
                        .ok_or_else(|| "'sum' type expects an array of variant types".to_owned())?;
                    if items.len() < 2 || items.len() > 255 {
                        return Err("sum type must have 2..=255 variants".to_owned());
                    }
                    let parsed = items
                        .iter()
                        .map(|item| Self::from_json_with(item, named))
                        .collect::<Result<Vec<_>, _>>()?;
                    Ok(Self::Sum(parsed))
                } else if let Some(elem) = map.get("list") {
                    Ok(Self::List(Box::new(Self::from_json_with(elem, named)?)))
                } else if let Some(kv) = map.get("map") {
                    let pair = kv
                        .as_array()
                        .ok_or_else(|| "'map' type expects [K, V]".to_owned())?;
                    if pair.len() != 2 {
                        return Err("'map' type expects [K, V] of length 2".to_owned());
                    }
                    Ok(Self::Map(
                        Box::new(Self::from_json_with(&pair[0], named)?),
                        Box::new(Self::from_json_with(&pair[1], named)?),
                    ))
                } else {
                    Err(format!("unrecognized compound type object: {value}"))
                }
            }
            _ => Err(format!("invalid type specification: {value}")),
        }
    }
}

impl fmt::Display for Type {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Unit => f.write_str("unit"),
            Self::Bool => f.write_str("bool"),
            Self::I64 => f.write_str("i64"),
            Self::Bytes => f.write_str("bytes"),
            Self::Str => f.write_str("str"),
            Self::Unknown => f.write_str("unknown"),
            Self::Tuple(items) => {
                let parts: Vec<String> = items.iter().map(ToString::to_string).collect();
                write!(f, "tuple({})", parts.join(", "))
            }
            Self::Sum(items) => {
                let parts: Vec<String> = items.iter().map(ToString::to_string).collect();
                write!(f, "sum({})", parts.join(" | "))
            }
            Self::List(inner) => write!(f, "list({inner})"),
            Self::Map(k, v) => write!(f, "map({k}, {v})"),
        }
    }
}

impl Serialize for Type {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        self.to_json().serialize(serializer)
    }
}

impl<'de> Deserialize<'de> for Type {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        let value = Value::deserialize(deserializer)?;
        Self::from_json(&value).map_err(serde::de::Error::custom)
    }
}

/// Fine-grained algebraic capability and totality effect bits.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
pub enum Effect {
    #[serde(rename = "diverge")]
    Diverge,
    #[serde(rename = "io.out")]
    IoOut,
    #[serde(rename = "fs.read")]
    FsRead,
    #[serde(rename = "clock")]
    Clock,
    #[serde(rename = "rand")]
    Rand,
    #[serde(rename = "net")]
    Net,
    #[serde(rename = "fs.write")]
    FsWrite,
}

impl Effect {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Diverge => "diverge",
            Self::IoOut => "io.out",
            Self::FsRead => "fs.read",
            Self::Clock => "clock",
            Self::Rand => "rand",
            Self::Net => "net",
            Self::FsWrite => "fs.write",
        }
    }

    pub fn bit(self) -> u8 {
        match self {
            Self::Diverge => 0x01,
            Self::IoOut => 0x02,
            Self::FsRead => 0x04,
            Self::Clock => 0x08,
            Self::Rand => 0x10,
            Self::Net => 0x20,
            Self::FsWrite => 0x40,
        }
    }

    pub const ALL: [Self; 7] = [
        Self::Diverge,
        Self::IoOut,
        Self::FsRead,
        Self::Clock,
        Self::Rand,
        Self::Net,
        Self::FsWrite,
    ];
}

pub type Effects = BTreeSet<Effect>;

pub fn effects_to_bits(effects: &Effects) -> u8 {
    effects.iter().fold(0u8, |acc, eff| acc | eff.bit())
}

pub fn effects_from_bits(bits: u8) -> Result<Effects, String> {
    let valid_mask = 0x7f_u8;
    if bits & !valid_mask != 0 {
        return Err(format!("unknown effect bitmask 0x{bits:02x}"));
    }
    let mut set = BTreeSet::new();
    for eff in Effect::ALL {
        if bits & eff.bit() != 0 {
            set.insert(eff);
        }
    }
    Ok(set)
}

pub fn effect_names(effects: &Effects) -> Vec<&'static str> {
    effects.iter().map(|e| e.as_str()).collect()
}

/// Alpha-invariant positional value operand in Flat SSA.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Operand {
    Unit,
    Bool(bool),
    I64(i64),
    Param(u32),
    Ret,
    BlockParam(u32),
    Reg(u32),
}

impl Operand {
    pub fn to_wire_label(&self) -> String {
        match self {
            Self::Unit => "null".to_owned(),
            Self::Bool(b) => b.to_string(),
            Self::I64(n) => n.to_string(),
            Self::Param(i) => format!("${i}"),
            Self::Ret => "$ret".to_owned(),
            Self::BlockParam(i) => format!("^{i}"),
            Self::Reg(i) => format!("%{i}"),
        }
    }

    pub fn remap_reg(&self, map: &BTreeMap<u32, u32>) -> Self {
        match self {
            Self::Reg(r) => Self::Reg(map.get(r).copied().unwrap_or(*r)),
            other => other.clone(),
        }
    }
}

/// Content-addressed or SCC-relative call target.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum CallTarget {
    Node(NodeId),
    SelfNode,
    Scc(u32),
}

/// Flat SSA instruction operation.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum InstOp {
    ConstStr(String),
    ConstBytes(Vec<u8>),
    Copy(Operand),

    // Checked i64 arithmetic
    Add(Operand, Operand),
    Sub(Operand, Operand),
    Mul(Operand, Operand),
    Div(Operand, Operand),
    Mod(Operand, Operand),
    Neg(Operand),

    // Wrapping & bitwise i64 operations (total)
    WAdd(Operand, Operand),
    WSub(Operand, Operand),
    WMul(Operand, Operand),
    BitAnd(Operand, Operand),
    BitOr(Operand, Operand),
    BitXor(Operand, Operand),
    Shl(Operand, Operand),
    Shr(Operand, Operand),
    UShr(Operand, Operand),

    // Comparisons
    Eq(Operand, Operand),
    Ne(Operand, Operand),
    Lt(Operand, Operand),
    Le(Operand, Operand),
    Gt(Operand, Operand),
    Ge(Operand, Operand),

    // Boolean & pure mux
    Not(Operand),
    And(Operand, Operand),
    Or(Operand, Operand),
    Sel(Operand, Operand, Operand),

    // Products & Sums
    Tup(Vec<Operand>),
    Proj(u32, Operand),
    Inj(u32, Type, Operand),

    // Total String & Bytes operations
    StrLen(Operand),
    BytesLen(Operand),
    StrConcat(Operand, Operand),
    BytesConcat(Operand, Operand),
    StrSlice(Operand, Operand, Operand),
    BytesSlice(Operand, Operand, Operand),
    ByteAt(Operand, Operand),
    StrToBytes(Operand),
    BytesToStr(Operand),

    // Total Persistent Collections
    ListNew(Type),
    ListOf(Type, Vec<Operand>),
    ListLen(Operand),
    ListPush(Operand, Operand),
    ListGet(Operand, Operand),
    ListSet(Operand, Operand, Operand),

    MapNew(Type, Type),
    MapLen(Operand),
    MapGet(Operand, Operand),
    MapPut(Operand, Operand, Operand),
    MapDel(Operand, Operand),
    MapKeys(Operand),

    // Function Calls
    Call(CallTarget, Vec<Operand>),

    // Algebraic Capabilities
    Emit(Operand),
    ClockNow,
    RandI64,
    FsRead(Operand),
    NetCall(Operand, Operand),
    /// `(path, bytes, replace)`: durable and atomic. `ok false` means the name was taken.
    FsWrite(Operand, Operand, Operand),
    /// `(from, to)`: durable, never overwrites. `ok false` means `from` is absent.
    FsRename(Operand, Operand),
    /// One file or empty directory. `ok false` means it was absent.
    FsRemove(Operand),

    // Test Assertion & First-Class Typed Hole
    Assert(Operand),
    Hole {
        hole_id: u32,
        ty: Type,
        hints: Vec<Operand>,
    },
}

impl InstOp {
    pub fn opcode_name(&self) -> &'static str {
        match self {
            Self::ConstStr(_) => "const_str",
            Self::ConstBytes(_) => "const_bytes",
            Self::Copy(_) => "copy",
            Self::Add(_, _) => "add",
            Self::Sub(_, _) => "sub",
            Self::Mul(_, _) => "mul",
            Self::Div(_, _) => "div",
            Self::Mod(_, _) => "mod",
            Self::Neg(_) => "neg",
            Self::WAdd(_, _) => "wadd",
            Self::WSub(_, _) => "wsub",
            Self::WMul(_, _) => "wmul",
            Self::BitAnd(_, _) => "bit_and",
            Self::BitOr(_, _) => "bit_or",
            Self::BitXor(_, _) => "bit_xor",
            Self::Shl(_, _) => "shl",
            Self::Shr(_, _) => "shr",
            Self::UShr(_, _) => "ushr",
            Self::Eq(_, _) => "eq",
            Self::Ne(_, _) => "ne",
            Self::Lt(_, _) => "lt",
            Self::Le(_, _) => "le",
            Self::Gt(_, _) => "gt",
            Self::Ge(_, _) => "ge",
            Self::Not(_) => "not",
            Self::And(_, _) => "and",
            Self::Or(_, _) => "or",
            Self::Sel(_, _, _) => "sel",
            Self::Tup(_) => "tup",
            Self::Proj(_, _) => "proj",
            Self::Inj(_, _, _) => "inj",
            Self::StrLen(_) => "str_len",
            Self::BytesLen(_) => "bytes_len",
            Self::StrConcat(_, _) => "str_concat",
            Self::BytesConcat(_, _) => "bytes_concat",
            Self::StrSlice(_, _, _) => "str_slice",
            Self::BytesSlice(_, _, _) => "bytes_slice",
            Self::ByteAt(_, _) => "byte_at",
            Self::StrToBytes(_) => "str_to_bytes",
            Self::BytesToStr(_) => "bytes_to_str",
            Self::ListNew(_) => "list_new",
            Self::ListOf(_, _) => "list_of",
            Self::ListLen(_) => "list_len",
            Self::ListPush(_, _) => "list_push",
            Self::ListGet(_, _) => "list_get",
            Self::ListSet(_, _, _) => "list_set",
            Self::MapNew(_, _) => "map_new",
            Self::MapLen(_) => "map_len",
            Self::MapGet(_, _) => "map_get",
            Self::MapPut(_, _, _) => "map_put",
            Self::MapDel(_, _) => "map_del",
            Self::MapKeys(_) => "map_keys",
            Self::Call(CallTarget::SelfNode, _) => "call_self",
            Self::Call(CallTarget::Scc(_), _) => "call_scc",
            Self::Call(CallTarget::Node(_), _) => "call",
            Self::Emit(_) => "emit",
            Self::ClockNow => "clock_now",
            Self::RandI64 => "rand_i64",
            Self::FsRead(_) => "fs_read",
            Self::NetCall(_, _) => "net_call",
            Self::FsWrite(_, _, _) => "fs_write",
            Self::FsRename(_, _) => "fs_rename",
            Self::FsRemove(_) => "fs_remove",
            Self::Assert(_) => "assert",
            Self::Hole { .. } => "hole",
        }
    }

    /// The types written in the instruction itself.
    pub fn types(&self) -> impl Iterator<Item = &Type> {
        let (first, second) = match self {
            Self::Inj(_, ty, _) | Self::ListNew(ty) | Self::ListOf(ty, _) => (Some(ty), None),
            Self::Hole { ty, .. } => (Some(ty), None),
            Self::MapNew(k, v) => (Some(k), Some(v)),
            _ => (None, None),
        };
        first.into_iter().chain(second)
    }

    pub fn operands(&self) -> Vec<&Operand> {
        match self {
            Self::ConstStr(_)
            | Self::ConstBytes(_)
            | Self::ListNew(_)
            | Self::MapNew(_, _)
            | Self::ClockNow
            | Self::RandI64 => vec![],
            Self::Copy(a)
            | Self::Neg(a)
            | Self::Not(a)
            | Self::Proj(_, a)
            | Self::Inj(_, _, a)
            | Self::StrLen(a)
            | Self::BytesLen(a)
            | Self::StrToBytes(a)
            | Self::BytesToStr(a)
            | Self::ListLen(a)
            | Self::MapLen(a)
            | Self::MapKeys(a)
            | Self::Emit(a)
            | Self::FsRead(a)
            | Self::FsRemove(a)
            | Self::Assert(a) => vec![a],
            Self::Add(a, b)
            | Self::Sub(a, b)
            | Self::Mul(a, b)
            | Self::Div(a, b)
            | Self::Mod(a, b)
            | Self::WAdd(a, b)
            | Self::WSub(a, b)
            | Self::WMul(a, b)
            | Self::BitAnd(a, b)
            | Self::BitOr(a, b)
            | Self::BitXor(a, b)
            | Self::Shl(a, b)
            | Self::Shr(a, b)
            | Self::UShr(a, b)
            | Self::Eq(a, b)
            | Self::Ne(a, b)
            | Self::Lt(a, b)
            | Self::Le(a, b)
            | Self::Gt(a, b)
            | Self::Ge(a, b)
            | Self::And(a, b)
            | Self::Or(a, b)
            | Self::StrConcat(a, b)
            | Self::BytesConcat(a, b)
            | Self::ByteAt(a, b)
            | Self::ListPush(a, b)
            | Self::ListGet(a, b)
            | Self::MapGet(a, b)
            | Self::MapDel(a, b)
            | Self::NetCall(a, b)
            | Self::FsRename(a, b) => vec![a, b],
            Self::Sel(a, b, c)
            | Self::StrSlice(a, b, c)
            | Self::BytesSlice(a, b, c)
            | Self::ListSet(a, b, c)
            | Self::MapPut(a, b, c)
            | Self::FsWrite(a, b, c) => vec![a, b, c],
            Self::Tup(ops)
            | Self::ListOf(_, ops)
            | Self::Call(_, ops)
            | Self::Hole { hints: ops, .. } => ops.iter().collect(),
        }
    }

    pub fn remap_regs(&self, map: &BTreeMap<u32, u32>) -> Self {
        self.map_operands(&|op| op.remap_reg(map))
    }

    pub fn map_operands(&self, r: &dyn Fn(&Operand) -> Operand) -> Self {
        match self {
            Self::ConstStr(s) => Self::ConstStr(s.clone()),
            Self::ConstBytes(b) => Self::ConstBytes(b.clone()),
            Self::Copy(a) => Self::Copy(r(a)),
            Self::Add(a, b) => Self::Add(r(a), r(b)),
            Self::Sub(a, b) => Self::Sub(r(a), r(b)),
            Self::Mul(a, b) => Self::Mul(r(a), r(b)),
            Self::Div(a, b) => Self::Div(r(a), r(b)),
            Self::Mod(a, b) => Self::Mod(r(a), r(b)),
            Self::Neg(a) => Self::Neg(r(a)),
            Self::WAdd(a, b) => Self::WAdd(r(a), r(b)),
            Self::WSub(a, b) => Self::WSub(r(a), r(b)),
            Self::WMul(a, b) => Self::WMul(r(a), r(b)),
            Self::BitAnd(a, b) => Self::BitAnd(r(a), r(b)),
            Self::BitOr(a, b) => Self::BitOr(r(a), r(b)),
            Self::BitXor(a, b) => Self::BitXor(r(a), r(b)),
            Self::Shl(a, b) => Self::Shl(r(a), r(b)),
            Self::Shr(a, b) => Self::Shr(r(a), r(b)),
            Self::UShr(a, b) => Self::UShr(r(a), r(b)),
            Self::Eq(a, b) => Self::Eq(r(a), r(b)),
            Self::Ne(a, b) => Self::Ne(r(a), r(b)),
            Self::Lt(a, b) => Self::Lt(r(a), r(b)),
            Self::Le(a, b) => Self::Le(r(a), r(b)),
            Self::Gt(a, b) => Self::Gt(r(a), r(b)),
            Self::Ge(a, b) => Self::Ge(r(a), r(b)),
            Self::Not(a) => Self::Not(r(a)),
            Self::And(a, b) => Self::And(r(a), r(b)),
            Self::Or(a, b) => Self::Or(r(a), r(b)),
            Self::Sel(a, b, c) => Self::Sel(r(a), r(b), r(c)),
            Self::Tup(ops) => Self::Tup(ops.iter().map(r).collect()),
            Self::Proj(i, a) => Self::Proj(*i, r(a)),
            Self::Inj(i, ty, a) => Self::Inj(*i, ty.canonicalize(), r(a)),
            Self::StrLen(a) => Self::StrLen(r(a)),
            Self::BytesLen(a) => Self::BytesLen(r(a)),
            Self::StrConcat(a, b) => Self::StrConcat(r(a), r(b)),
            Self::BytesConcat(a, b) => Self::BytesConcat(r(a), r(b)),
            Self::StrSlice(a, b, c) => Self::StrSlice(r(a), r(b), r(c)),
            Self::BytesSlice(a, b, c) => Self::BytesSlice(r(a), r(b), r(c)),
            Self::ByteAt(a, b) => Self::ByteAt(r(a), r(b)),
            Self::StrToBytes(a) => Self::StrToBytes(r(a)),
            Self::BytesToStr(a) => Self::BytesToStr(r(a)),
            Self::ListNew(ty) => Self::ListNew(ty.canonicalize()),
            Self::ListOf(ty, ops) => Self::ListOf(ty.canonicalize(), ops.iter().map(r).collect()),
            Self::ListLen(a) => Self::ListLen(r(a)),
            Self::ListPush(a, b) => Self::ListPush(r(a), r(b)),
            Self::ListGet(a, b) => Self::ListGet(r(a), r(b)),
            Self::ListSet(a, b, c) => Self::ListSet(r(a), r(b), r(c)),
            Self::MapNew(k, v) => Self::MapNew(k.canonicalize(), v.canonicalize()),
            Self::MapLen(a) => Self::MapLen(r(a)),
            Self::MapGet(a, b) => Self::MapGet(r(a), r(b)),
            Self::MapPut(a, b, c) => Self::MapPut(r(a), r(b), r(c)),
            Self::MapDel(a, b) => Self::MapDel(r(a), r(b)),
            Self::MapKeys(a) => Self::MapKeys(r(a)),
            Self::Call(target, ops) => Self::Call(target.clone(), ops.iter().map(r).collect()),
            Self::Emit(a) => Self::Emit(r(a)),
            Self::ClockNow => Self::ClockNow,
            Self::RandI64 => Self::RandI64,
            Self::FsRead(a) => Self::FsRead(r(a)),
            Self::NetCall(a, b) => Self::NetCall(r(a), r(b)),
            Self::FsWrite(a, b, c) => Self::FsWrite(r(a), r(b), r(c)),
            Self::FsRename(a, b) => Self::FsRename(r(a), r(b)),
            Self::FsRemove(a) => Self::FsRemove(r(a)),
            Self::Assert(a) => Self::Assert(r(a)),
            Self::Hole { hole_id, ty, hints } => Self::Hole {
                hole_id: *hole_id,
                ty: ty.canonicalize(),
                hints: hints.iter().map(r).collect(),
            },
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Inst {
    pub dst: u32,
    pub op: InstOp,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct BranchTarget {
    pub block: u32,
    pub args: Vec<Operand>,
}

impl BranchTarget {
    pub fn map_operands(&self, r: &dyn Fn(&Operand) -> Operand) -> Self {
        Self {
            block: self.block,
            args: self.args.iter().map(r).collect(),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Terminator {
    Ret(Operand),
    Jmp(BranchTarget),
    Br {
        cond: Operand,
        then_target: BranchTarget,
        else_target: BranchTarget,
    },
    Match {
        scrutinee: Operand,
        arms: Vec<BranchTarget>,
    },
    Trap(String),
}

impl Terminator {
    pub fn name(&self) -> &'static str {
        match self {
            Self::Ret(_) => "ret",
            Self::Jmp(_) => "jmp",
            Self::Br { .. } => "br",
            Self::Match { .. } => "match",
            Self::Trap(_) => "trap",
        }
    }

    pub fn targets(&self) -> Vec<&BranchTarget> {
        match self {
            Self::Ret(_) | Self::Trap(_) => vec![],
            Self::Jmp(t) => vec![t],
            Self::Br {
                then_target,
                else_target,
                ..
            } => vec![then_target, else_target],
            Self::Match { arms, .. } => arms.iter().collect(),
        }
    }

    pub fn operands(&self) -> Vec<&Operand> {
        match self {
            Self::Trap(_) => vec![],
            Self::Ret(op) => vec![op],
            Self::Jmp(t) => t.args.iter().collect(),
            Self::Br {
                cond,
                then_target,
                else_target,
            } => {
                let mut ops = vec![cond];
                ops.extend(then_target.args.iter());
                ops.extend(else_target.args.iter());
                ops
            }
            Self::Match { scrutinee, arms } => {
                let mut ops = vec![scrutinee];
                for arm in arms {
                    ops.extend(arm.args.iter());
                }
                ops
            }
        }
    }

    pub fn remap_regs(&self, map: &BTreeMap<u32, u32>) -> Self {
        self.map_operands(&|op| op.remap_reg(map))
    }

    pub fn map_operands(&self, r: &dyn Fn(&Operand) -> Operand) -> Self {
        match self {
            Self::Ret(op) => Self::Ret(r(op)),
            Self::Jmp(t) => Self::Jmp(t.map_operands(r)),
            Self::Br {
                cond,
                then_target,
                else_target,
            } => Self::Br {
                cond: r(cond),
                then_target: then_target.map_operands(r),
                else_target: else_target.map_operands(r),
            },
            Self::Match { scrutinee, arms } => Self::Match {
                scrutinee: r(scrutinee),
                arms: arms.iter().map(|a| a.map_operands(r)).collect(),
            },
            Self::Trap(reason) => Self::Trap(reason.clone()),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Block {
    pub params: Vec<Type>,
    pub is_loop: bool,
    pub inv: Option<Operand>,
    pub dec: Option<Operand>,
    pub insts: Vec<Inst>,
    pub term: Terminator,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Region {
    pub blocks: Vec<Block>,
}

impl Region {
    /// Alpha-canonicalizes SSA register IDs to dense `0..R-1` if all defined register IDs
    /// are unique and all referenced `%reg` IDs are defined. Leaves raw IDs intact if malformed
    /// so the checker can report the exact wire `%reg` ID in diagnostics.
    pub fn canonicalize(&self) -> Self {
        let mut map = BTreeMap::new();
        let mut next_id = 0u32;
        for block in &self.blocks {
            for inst in &block.insts {
                if map.insert(inst.dst, next_id).is_some() {
                    return self.clone();
                }
                next_id += 1;
            }
        }
        // Verify every referenced Operand::Reg is in `map`; if not, preserve raw IDs for checker error reporting.
        for block in &self.blocks {
            for inst in &block.insts {
                for op in inst.op.operands() {
                    if let Operand::Reg(r) = op {
                        if !map.contains_key(r) {
                            return self.clone();
                        }
                    }
                }
            }
            for op in block.inv.iter().chain(block.dec.iter()) {
                if let Operand::Reg(r) = op {
                    if !map.contains_key(r) {
                        return self.clone();
                    }
                }
            }
            for op in block.term.operands() {
                if let Operand::Reg(r) = op {
                    if !map.contains_key(r) {
                        return self.clone();
                    }
                }
            }
        }

        let blocks = self
            .blocks
            .iter()
            .map(|b| Block {
                params: b.params.iter().map(Type::canonicalize).collect(),
                is_loop: b.is_loop,
                inv: b.inv.as_ref().map(|op| op.remap_reg(&map)),
                dec: b.dec.as_ref().map(|op| op.remap_reg(&map)),
                insts: b
                    .insts
                    .iter()
                    .map(|inst| Inst {
                        dst: map[&inst.dst],
                        op: inst.op.remap_regs(&map),
                    })
                    .collect(),
                term: b.term.remap_regs(&map),
            })
            .collect();
        Self { blocks }
    }

    pub fn has_holes(&self) -> bool {
        self.blocks
            .iter()
            .any(|b| b.insts.iter().any(|i| matches!(i.op, InstOp::Hole { .. })))
    }

    pub fn register_count(&self) -> usize {
        self.blocks
            .iter()
            .flat_map(|b| b.insts.iter())
            .map(|i| (i.dst as usize) + 1)
            .max()
            .unwrap_or(0)
    }

    /// Returns `true` iff `from_block` can reach `to_block` via 0 or more CFG edges in `self`.
    pub fn can_reach(&self, from_block: usize, to_block: usize) -> bool {
        let n = self.blocks.len();
        if from_block >= n || to_block >= n {
            return false;
        }
        if from_block == to_block {
            return true;
        }
        let mut visited = vec![false; n];
        let mut stack = vec![from_block];
        visited[from_block] = true;
        while let Some(cur) = stack.pop() {
            for t in self.blocks[cur].term.targets() {
                let next = t.block as usize;
                if next == to_block {
                    return true;
                }
                if next < n && !visited[next] {
                    visited[next] = true;
                    stack.push(next);
                }
            }
        }
        false
    }

    pub fn has_back_edge(&self) -> bool {
        self.blocks.iter().enumerate().any(|(src, b)| {
            b.term
                .targets()
                .iter()
                .any(|t| self.can_reach(t.block as usize, src))
        })
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum NodeKind {
    Fn,
    Test,
}

impl NodeKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Fn => "fn",
            Self::Test => "test",
        }
    }
}

/// Deterministic algebraic effect mock fixtures attached to a `test` node.
#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct TestMocks {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub clock: Option<Vec<i64>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub rand: Option<Vec<i64>>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub fs: BTreeMap<String, Vec<u8>>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub net: BTreeMap<String, Vec<u8>>,
}

impl TestMocks {
    pub fn is_empty(&self) -> bool {
        self.clock.is_none() && self.rand.is_none() && self.fs.is_empty() && self.net.is_empty()
    }
}

/// Content-addressed BAIFAI 2.0 semantic declaration node (`fn` or `test`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Node {
    pub id: NodeId,
    pub kind: NodeKind,
    pub params: Vec<Type>,
    pub return_type: Type,
    pub effects: Effects,
    pub dec: Option<Region>,
    pub pre: Option<Region>,
    pub post: Option<Region>,
    pub body: Option<Region>,
    pub mocks: TestMocks,
    /// Populated with ordered member `NodeId`s when this node belongs to a mutual-recursion SCC (`len > 1`).
    pub scc_members: Vec<NodeId>,
}

impl Node {
    pub fn canonicalize_structure(&mut self) {
        self.params = self.params.iter().map(Type::canonicalize).collect();
        self.return_type = self.return_type.canonicalize();
        self.dec = self.dec.as_ref().map(Region::canonicalize);
        self.pre = self.pre.as_ref().map(Region::canonicalize);
        self.post = self.post.as_ref().map(Region::canonicalize);
        self.body = self.body.as_ref().map(Region::canonicalize);
    }

    pub fn regions(&self) -> Vec<(&'static str, &Region)> {
        let mut out = Vec::with_capacity(4);
        if let Some(r) = &self.dec {
            out.push(("dec", r));
        }
        if let Some(r) = &self.pre {
            out.push(("pre", r));
        }
        if let Some(r) = &self.post {
            out.push(("post", r));
        }
        if let Some(r) = &self.body {
            out.push(("body", r));
        }
        out
    }

    /// Every type the node writes: in its signature, block parameters and instructions.
    pub fn types(&self) -> impl Iterator<Item = &Type> {
        let regions = self.regions().into_iter();
        let blocks = regions.flat_map(|(_, region)| &region.blocks);
        let inside = blocks.flat_map(|block| {
            let insts = block.insts.iter().flat_map(|inst| inst.op.types());
            block.params.iter().chain(insts)
        });
        self.params.iter().chain([&self.return_type]).chain(inside)
    }

    pub fn has_holes(&self) -> bool {
        self.regions().into_iter().any(|(_, r)| r.has_holes())
    }

    pub fn is_recursive(&self) -> bool {
        !self.scc_members.is_empty()
            || self.regions().into_iter().any(|(_, r)| {
                r.blocks.iter().any(|b| {
                    b.insts.iter().any(|i| {
                        matches!(
                            i.op,
                            InstOp::Call(CallTarget::SelfNode | CallTarget::Scc(_), _)
                        )
                    })
                })
            })
    }

    /// Returns all direct callee `NodeId`s referenced across all regions of this node.
    pub fn dependencies(&self) -> BTreeSet<NodeId> {
        let mut deps = BTreeSet::new();
        for (_, region) in self.regions() {
            for block in &region.blocks {
                for inst in &block.insts {
                    if let InstOp::Call(target, _) = &inst.op {
                        match target {
                            CallTarget::Node(id) => {
                                deps.insert(*id);
                            }
                            CallTarget::SelfNode => {
                                deps.insert(self.id);
                            }
                            CallTarget::Scc(idx) => {
                                if let Some(id) = self.scc_members.get(*idx as usize) {
                                    deps.insert(*id);
                                }
                            }
                        }
                    }
                }
            }
        }
        deps
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum VerificationCert {
    Proven {
        tier: u8,
        solver: String,
    },
    BoundedPass {
        cases_tested: u32,
        unroll_depth: u32,
        solver: String,
    },
    Refuted {
        failure_code: String,
        counterexample: Vec<Value>,
        diagnostic: Box<Diagnostic>,
    },
}

impl VerificationCert {
    /// With the witness of a refutation in short.
    pub fn compact_for_ai(&self) -> Self {
        match self {
            Self::Refuted {
                failure_code,
                counterexample,
                diagnostic,
            } => Self::Refuted {
                failure_code: failure_code.clone(),
                counterexample: counterexample.iter().map(summarize_val).collect(),
                diagnostic: Box::new(diagnostic.compact_for_ai()),
            },
            other => other.clone(),
        }
    }
}

/// Complete BAIFAI 2.0 content-addressed module.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Module {
    pub name: String,
    pub nodes: BTreeMap<NodeId, Node>,
    pub aliases: BTreeMap<String, NodeId>,
    pub certs: BTreeMap<NodeId, VerificationCert>,
    /// True when the module passed the Zero-Crash Proof-Carrying Total Gate (`FLAG_TOTAL_PROVEN`).
    pub total_proven: bool,
    /// True when `certs` and `total_proven` come from a check in this run. Otherwise a file supplied
    /// them, and anyone can write a file, so a reply calls them claimed.
    pub proofs_checked: bool,
    /// The generic functions of the source that nothing calls. They are neither checked nor kept.
    pub uncalled: Vec<String>,
    /// The functions of the source that stand for one of the same name from a `!use ... *`.
    pub replaced: Vec<String>,
    /// The tests that the strict gate left out, because they reach the outside without a mock.
    pub not_run: Vec<String>,
    /// What the strict gate let through, because a `--guard` names it.
    pub guarded: Vec<GuardedFn>,
}

/// A function or a test that performs a guarded effect with permission.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct GuardedFn {
    pub effect: String,
    pub node_id: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub alias: Option<String>,
}

/// Whether a front end gives this name to a function that it adds, for `fold`, `sadd` and the like. `__fee` is an author's name.
pub fn is_helper(name: &str) -> bool {
    let added = [
        "__bf2p_",
        "__bi.",
        "__cata.step.",
        "__comb.",
        "__fmt.",
        "__fp.",
        "__rec.",
    ];
    added.iter().any(|start| name.starts_with(start))
}

impl Module {
    pub fn new(name: impl Into<String>) -> Self {
        Self {
            name: name.into(),
            nodes: BTreeMap::new(),
            aliases: BTreeMap::new(),
            certs: BTreeMap::new(),
            total_proven: false,
            proofs_checked: false,
            uncalled: Vec::new(),
            replaced: Vec::new(),
            not_run: Vec::new(),
            guarded: Vec::new(),
        }
    }

    /// The certificate of a function as a reply states it: `claimed`, with what it says as the
    /// `verdict`, unless this run checked it.
    pub fn certificate_reply(&self, id: &NodeId) -> Option<Value> {
        let mut reply = serde_json::to_value(self.certs.get(id)?).expect("certificate JSON");
        if !self.proofs_checked {
            let verdict = std::mem::replace(&mut reply["status"], "claimed".into());
            reply["verdict"] = verdict;
        }
        Some(reply)
    }

    /// `total_proven` for a reply: this run established it.
    pub fn is_total_proven(&self) -> bool {
        self.total_proven && self.proofs_checked
    }

    /// `total_claimed` for a reply: a file says so, and this run did not check it.
    pub fn is_total_claimed(&self) -> bool {
        self.total_proven && !self.proofs_checked
    }

    pub fn has_holes(&self) -> bool {
        self.nodes.values().any(Node::has_holes)
    }

    pub fn primary_alias(&self, id: &NodeId) -> Option<&str> {
        self.aliases
            .iter()
            .find_map(|(alias, target)| (target == id).then_some(alias.as_str()))
    }

    /// The first name of a node, or the beginning of its id.
    pub fn label(&self, id: &NodeId) -> String {
        match self.primary_alias(id) {
            Some(name) => name.to_owned(),
            None => format!("#{}", &id.to_hex()[..12]),
        }
    }

    /// The first name that its author gave each node, or the beginning of its id if nobody named it. Functions that a front end added are left out.
    pub fn written(&self) -> BTreeMap<NodeId, String> {
        let mut names = BTreeMap::new();
        for (name, id) in self.aliases.iter().filter(|(name, _)| !is_helper(name)) {
            names.entry(*id).or_insert_with(|| name.clone());
        }
        let named: BTreeSet<&NodeId> = self.aliases.values().collect();
        for id in self.nodes.keys().filter(|id| !named.contains(id)) {
            names.insert(*id, self.label(id));
        }
        names
    }

    /// Whether a front end added the function, for `map`, `cata` and the like, and no author gave it a name.
    pub fn is_generated(&self, id: &NodeId) -> bool {
        let names = self.aliases.iter().filter(|(_, of)| *of == id);
        let mut names = names.map(|(name, _)| name).peekable();
        names.peek().is_some() && names.all(|name| is_helper(name))
    }

    /// `NAME.$I` for each parameter that nothing in its function reads, neither the body nor the contract. Often another one is read in its place.
    /// `NAME.$ret` for a postcondition that says nothing about the result. A function is listed under each of its names, because the second one can be
    /// a copy that its author forgot to change. A function with holes isn't finished.
    pub fn unread_params(&self) -> Vec<String> {
        let mut unread = Vec::new();
        for (name, id) in &self.aliases {
            let node = &self.nodes[id];
            if is_helper(name) || node.has_holes() {
                continue;
            }
            let regions = node.regions().into_iter();
            let blocks = regions.flat_map(|(_, region)| &region.blocks);
            let read: BTreeSet<&Operand> = blocks
                .flat_map(|block| {
                    let insts = block.insts.iter().flat_map(|inst| inst.op.operands());
                    let bounds = block.inv.iter().chain(&block.dec);
                    insts.chain(bounds).chain(block.term.operands())
                })
                .collect();
            let params = 0..node.params.len() as u32;
            let missing = params.filter(|i| !read.contains(&Operand::Param(*i)));
            unread.extend(missing.map(|i| format!("{name}.${i}")));
            let promises = node.post.is_some() && node.return_type != Type::Unit;
            if promises && !read.contains(&Operand::Ret) {
                unread.push(format!("{name}.$ret"));
            }
        }
        unread
    }

    pub fn resolve_node(&self, query: &str) -> Option<&Node> {
        if let Some(id) = self.aliases.get(query) {
            return self.nodes.get(id);
        }
        if let Ok(id) = NodeId::from_hex(query) {
            return self.nodes.get(&id);
        }
        let hex_prefix = query.strip_prefix('#').unwrap_or(query);
        if hex_prefix.len() >= 6 && hex_prefix.bytes().all(|b| decode_nibble(b).is_some()) {
            let matches: Vec<&Node> = self
                .nodes
                .iter()
                .filter_map(|(id, node)| id.to_hex().starts_with(hex_prefix).then_some(node))
                .collect();
            if matches.len() == 1 {
                return Some(matches[0]);
            }
        }
        None
    }

    pub fn program_id(&self) -> String {
        crate::hash::compute_program_id(self)
    }
}
