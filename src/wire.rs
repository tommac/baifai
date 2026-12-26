//! Compact Flat-SSA Tuple JSON (`.bf2.json`) wire assembler and inspector.
//!
//! Designed for minimum LLM token entropy and fixed nesting depth (max 2 inside blocks).

use crate::binary::IR_VERSION;
use crate::compact::{has_meaning, is_one_word, reached_from};
use crate::diagnostic::{Coord, Diagnostic};
use crate::hash::{
    canonical_node_bytes, compute_scc_node_ids, compute_standalone_node_id, tarjan_sccs,
};
use crate::ir::{
    effect_names, Block, BranchTarget, CallTarget, Effect, Effects, Inst, InstOp, Module, Node,
    NodeId, NodeKind, Operand, Region, Terminator, TestMocks, Type,
};
use crate::source::TypePool;
use serde::de::{DeserializeSeed, Deserializer, Error, MapAccess, SeqAccess, Visitor};
use serde_json::{json, Map, Value};
use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};

/// Reads JSON as `serde_json` does and notes a field that stands twice in one object.
struct Fields<'a>(&'a RefCell<Option<String>>);

impl<'de> DeserializeSeed<'de> for Fields<'_> {
    type Value = Value;

    fn deserialize<D: Deserializer<'de>>(self, from: D) -> Result<Value, D::Error> {
        from.deserialize_any(self)
    }
}

impl<'de> Visitor<'de> for Fields<'_> {
    type Value = Value;

    fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
        f.write_str("any valid JSON value")
    }
    fn visit_bool<E: Error>(self, v: bool) -> Result<Value, E> {
        Ok(v.into())
    }
    fn visit_i64<E: Error>(self, v: i64) -> Result<Value, E> {
        Ok(v.into())
    }
    fn visit_u64<E: Error>(self, v: u64) -> Result<Value, E> {
        Ok(v.into())
    }
    fn visit_f64<E: Error>(self, v: f64) -> Result<Value, E> {
        Ok(v.into())
    }
    fn visit_str<E: Error>(self, v: &str) -> Result<Value, E> {
        Ok(v.into())
    }
    fn visit_unit<E: Error>(self) -> Result<Value, E> {
        Ok(Value::Null)
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut from: A) -> Result<Value, A::Error> {
        let mut items = Vec::new();
        while let Some(item) = from.next_element_seed(Fields(self.0))? {
            items.push(item);
        }
        Ok(items.into())
    }
    fn visit_map<A: MapAccess<'de>>(self, mut from: A) -> Result<Value, A::Error> {
        let mut map = Map::new();
        while let Some(name) = from.next_key::<String>()? {
            if map.contains_key(&name) {
                self.0.borrow_mut().get_or_insert(name.clone());
            }
            map.insert(name, from.next_value_seed(Fields(self.0))?);
        }
        Ok(map.into())
    }
}

/// Reads JSON. Of a field that stands twice in one object only the last value would count, so it is refused.
pub fn read_json(bytes: &[u8]) -> Result<Value, String> {
    let twice = RefCell::new(None);
    let mut text = serde_json::Deserializer::from_slice(bytes);
    let value = Fields(&twice)
        .deserialize(&mut text)
        .and_then(|value| text.end().map(|()| value))
        .map_err(|e| e.to_string())?;
    match twice.into_inner() {
        Some(name) => Err(format!("the field `{name}` stands twice in one object")),
        None => Ok(value),
    }
}

/// Nobody would read a field with another name, so what a misspelt one says would be lost.
pub(crate) fn check_fields(object: &Map<String, Value>, known: &[&str]) -> Result<(), String> {
    let Some(name) = object.keys().find(|name| !known.contains(&name.as_str())) else {
        return Ok(());
    };
    let (of, between) = match known.len() {
        1 => ("", ""),
        2 => ("", "` or `"),
        _ => ("one of ", "`, `"),
    };
    let known = known.join(between);
    Err(format!("unknown field `{name}`, expected {of}`{known}`"))
}

pub fn bytes_to_hex(bytes: &[u8]) -> String {
    let mut s = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        use std::fmt::Write;
        let _ = write!(&mut s, "{b:02x}");
    }
    s
}

pub fn hex_to_bytes(hex: &str) -> Result<Vec<u8>, String> {
    if (hex.len() & 1) != 0 {
        return Err("hex byte string must have even length".to_owned());
    }
    let raw = hex.as_bytes();
    let mut out = Vec::with_capacity(raw.len() / 2);
    let mut idx = 0;
    while idx < raw.len() {
        let nibble = |c: u8| -> Option<u8> {
            match c {
                b'0'..=b'9' => Some(c - b'0'),
                b'a'..=b'f' => Some(c - b'a' + 10),
                b'A'..=b'F' => Some(c - b'A' + 10),
                _ => None,
            }
        };
        let hi = nibble(raw[idx]).ok_or_else(|| format!("invalid hex byte in '{hex}'"))?;
        let lo = nibble(raw[idx + 1]).ok_or_else(|| format!("invalid hex byte in '{hex}'"))?;
        out.push((hi << 4) | lo);
        idx += 2;
    }
    Ok(out)
}

/// Unresolved call target during wire parsing before Tarjan SCC resolution.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum RawCallTarget {
    Node(NodeId),
    Alias(String),
    SelfNode,
    Scc(u32),
}

#[derive(Clone, Debug)]
pub struct RawInst {
    pub dst: u32,
    pub op: RawInstOp,
}

#[derive(Clone, Debug)]
pub enum RawInstOp {
    Resolved(InstOp),
    Call(RawCallTarget, Vec<Operand>),
}

#[derive(Clone, Debug)]
pub struct RawBlock {
    pub params: Vec<Type>,
    pub is_loop: bool,
    pub inv: Option<Operand>,
    pub dec: Option<Operand>,
    pub insts: Vec<RawInst>,
    pub term: Terminator,
}

#[derive(Clone, Debug)]
pub struct RawRegion {
    pub blocks: Vec<RawBlock>,
}

#[derive(Clone, Debug)]
pub struct RawNode {
    pub bind: Option<String>,
    pub kind: NodeKind,
    pub params: Vec<Type>,
    pub return_type: Type,
    pub effects: Effects,
    pub dec: Option<RawRegion>,
    pub pre: Option<RawRegion>,
    pub post: Option<RawRegion>,
    pub body: Option<RawRegion>,
    pub mocks: TestMocks,
}

impl RawNode {
    /// The declaration of `node`, where `call` says what its calls name.
    pub(crate) fn from_node(
        node: &Node,
        bind: Option<String>,
        call: impl Fn(&CallTarget) -> RawCallTarget,
    ) -> Self {
        let raw_inst = |inst: &Inst| RawInst {
            dst: inst.dst,
            op: match &inst.op {
                InstOp::Call(target, args) => RawInstOp::Call(call(target), args.clone()),
                op => RawInstOp::Resolved(op.clone()),
            },
        };
        let raw_block = |block: &Block| RawBlock {
            params: block.params.clone(),
            is_loop: block.is_loop,
            inv: block.inv.clone(),
            dec: block.dec.clone(),
            insts: block.insts.iter().map(raw_inst).collect(),
            term: block.term.clone(),
        };
        let raw_region = |region: &Region| RawRegion {
            blocks: region.blocks.iter().map(raw_block).collect(),
        };
        RawNode {
            bind,
            kind: node.kind,
            params: node.params.clone(),
            return_type: node.return_type.clone(),
            effects: node.effects.clone(),
            dec: node.dec.as_ref().map(raw_region),
            pre: node.pre.as_ref().map(raw_region),
            post: node.post.as_ref().map(raw_region),
            body: node.body.as_ref().map(raw_region),
            mocks: node.mocks.clone(),
        }
    }

    /// What its calls name.
    pub(crate) fn calls_mut(&mut self) -> impl Iterator<Item = &mut RawCallTarget> {
        [&mut self.dec, &mut self.pre, &mut self.post, &mut self.body]
            .into_iter()
            .flatten()
            .flat_map(|region| &mut region.blocks)
            .flat_map(|block| &mut block.insts)
            .filter_map(|inst| match &mut inst.op {
                RawInstOp::Call(target, _) => Some(target),
                RawInstOp::Resolved(_) => None,
            })
    }
}

/// Why no function is called `self`.
pub(crate) const SELF_NAME: &str =
    "'self' can't name a function: (@self …) calls the function it stands in";

/// Why JSON can't use this name, for a function itself or else for a test or as a further name. The strict form has to be able to write it, so that
/// the call `@name` leads there.
pub(crate) fn name_fault(name: &str, of_function: bool) -> Option<String> {
    let has_meaning = |name| has_meaning(name, of_function);
    let one_word = is_one_word(name);
    if one_word && !has_meaning(name) {
        return None;
    }
    let bare = name.trim_start_matches('@');
    Some(if name.is_empty() {
        "an empty text can't be a name: write one word".to_owned()
    } else if bare != name && bare != "self" && is_one_word(bare) && !has_meaning(bare) {
        format!(
            "'{name}' can't be a name: write '{bare}', because '@' stands only in front of a call"
        )
    } else if one_word {
        format!("'{name}' can't be a name: it already has a meaning, so choose another one")
    } else {
        format!("'{name}' can't be a name: write one word of letters, digits, '_' and '.'")
    })
}

/// What a declaration in JSON says and nobody would miss: a name that no call can write, a block that never runs, a measure that nothing compares,
/// a comparison in a test that nothing reads. The strict form refuses them too. Only a patched module may have such blocks.
pub(crate) fn idle_parts(node: &RawNode, diags: &mut Vec<Diagnostic>) {
    let who = node.bind.as_deref().filter(|name| !name.is_empty());
    let given = node.bind.as_deref();
    let wrong_name = given.and_then(|name| name_fault(name, node.kind == NodeKind::Fn));
    diags.extend(wrong_name.map(|why| Diagnostic::error("E_WIRE", why).alias_opt(who)));
    for (region, code) in [
        ("dec", &node.dec),
        ("pre", &node.pre),
        ("post", &node.post),
        ("body", &node.body),
    ] {
        let Some(RawRegion { blocks }) = code else {
            continue;
        };
        let run = reached_from(blocks, 0);
        for (n, block) in blocks.iter().enumerate() {
            let why = if n > 0 && !run.contains(&n) {
                format!("'b{n}' never runs: no jump leads to it from 'b0'")
            } else if block.dec.is_some() && !reached_from(blocks, n).contains(&n) {
                format!("no jump goes back to 'b{n}', so nothing compares its measure 'dec'")
            } else {
                continue;
            };
            diags.push(
                Diagnostic::error("E_WIRE", why)
                    .alias_opt(who)
                    .at_coord(Coord::block(region, n as u32)),
            );
        }
    }
    if let (NodeKind::Test, Some(body)) = (node.kind, &node.body) {
        for (block, register, op) in unread_truths(body) {
            let place = Coord::inst("body", block as u32, register, op);
            diags.push(discard(register).alias_opt(who).at_coord(place));
        }
    }
}

/// The comparisons in the body of a test that nothing reads: their blocks, registers and opcodes. A hole may still read them.
pub(crate) fn unread_truths(body: &RawRegion) -> Vec<(usize, u32, &'static str)> {
    let mut read = BTreeSet::new();
    let mut truths = Vec::new();
    for (n, block) in body.blocks.iter().enumerate() {
        let mut operands = block.term.operands();
        operands.extend(block.inv.iter().chain(&block.dec));
        for inst in &block.insts {
            match &inst.op {
                RawInstOp::Resolved(InstOp::Hole { .. }) => return Vec::new(),
                RawInstOp::Resolved(op) => {
                    operands.extend(op.operands());
                    if matches!(
                        op,
                        InstOp::Eq(..)
                            | InstOp::Ne(..)
                            | InstOp::Lt(..)
                            | InstOp::Le(..)
                            | InstOp::Gt(..)
                            | InstOp::Ge(..)
                            | InstOp::Not(_)
                            | InstOp::And(..)
                            | InstOp::Or(..)
                    ) {
                        truths.push((n, inst.dst, op.opcode_name()));
                    }
                }
                RawInstOp::Call(_, args) => operands.extend(args),
            }
        }
        read.extend(operands.into_iter().filter_map(|operand| match operand {
            Operand::Reg(register) => Some(*register),
            _ => None,
        }));
    }
    truths.retain(|(_, register, _)| !read.contains(register));
    truths
}

pub(crate) fn discard(register: u32) -> Diagnostic {
    Diagnostic::error(
        "E_DISCARD",
        format!("this value (bool) would be thrown away, because nothing reads '%{register}': assert it, or leave it out"),
    )
}

/// What is wrong with the functions `names` of `module` that have a measure and don't call themselves, directly or through others: nothing compares it.
/// A hole can still become such a call.
pub(crate) fn idle_measures<'a>(
    module: &Module,
    names: impl Iterator<Item = &'a str>,
) -> Vec<Diagnostic> {
    let named = names.filter_map(|name| Some((name, module.nodes.get(module.aliases.get(name)?)?)));
    named
        .filter(|(_, node)| measures_nothing(node))
        .map(|(name, _)| idle_measure(Some(name)))
        .collect()
}

fn measures_nothing(node: &Node) -> bool {
    let regions = node.regions();
    let mut insts = regions
        .iter()
        .flat_map(|(_, region)| region.blocks.iter().flat_map(|b| &b.insts));
    let calls = insts.any(|inst| matches!(inst.op, InstOp::Call(CallTarget::SelfNode, _)));
    node.dec.is_some() && node.scc_members.is_empty() && !node.has_holes() && !calls
}

fn idle_measure(name: Option<&str>) -> Diagnostic {
    let who = name.map_or("this function".to_owned(), |name| format!("'{name}'"));
    let why = format!("{who} doesn't call itself, so nothing compares its measure 'dec'");
    Diagnostic::error("E_WIRE", why)
        .alias_opt(name)
        .at_coord(Coord::region("dec"))
}

pub fn parse_operand(value: &Value) -> Result<Operand, String> {
    match value {
        Value::Null => Ok(Operand::Unit),
        Value::Bool(b) => Ok(Operand::Bool(*b)),
        Value::Number(n) => n
            .as_i64()
            .map(Operand::I64)
            .ok_or_else(|| format!("integer literal {n} is outside signed 64-bit i64 range")),
        Value::String(s) => {
            if s == "$ret" {
                return Ok(Operand::Ret);
            }
            for (sigil, what, operand) in [
                (
                    '$',
                    "parameter operand",
                    Operand::Param as fn(u32) -> Operand,
                ),
                ('^', "block-parameter operand", Operand::BlockParam),
                ('%', "SSA register operand", Operand::Reg),
            ] {
                if let Some(rest) = s.strip_prefix(sigil) {
                    // `parse` alone also takes "+1".
                    let digits = rest.bytes().all(|b| b.is_ascii_digit());
                    return match rest.parse() {
                        Ok(idx) if digits => Ok(operand(idx)),
                        _ => Err(format!("invalid {what} '{s}'")),
                    };
                }
            }
            Err(format!(
                "invalid operand string '{s}' (use '$N', '$ret', '^N', or '%N'; for string literals emit [id, \"const_str\", \"...\"])"
            ))
        }
        other => Err(format!("invalid operand JSON value: {other}")),
    }
}

pub fn operand_to_json(op: &Operand) -> Value {
    match op {
        Operand::Unit => Value::Null,
        Operand::Bool(b) => Value::Bool(*b),
        Operand::I64(n) => json!(*n),
        Operand::Param(i) => json!(format!("${i}")),
        Operand::Ret => json!("$ret"),
        Operand::BlockParam(i) => json!(format!("^{i}")),
        Operand::Reg(i) => json!(format!("%{i}")),
    }
}

fn parse_u32(val: &Value, what: &str) -> Result<u32, String> {
    val.as_u64()
        .and_then(|v| u32::try_from(v).ok())
        .ok_or_else(|| format!("{what} must be a u32 integer, got {val}"))
}

fn parse_call_target(val: &Value) -> Result<RawCallTarget, String> {
    let s = val
        .as_str()
        .ok_or_else(|| format!("call target must be a string ('@alias' or '#hash'), got {val}"))?;
    if s == "@self" {
        return Ok(RawCallTarget::SelfNode);
    }
    if let Some(alias) = s.strip_prefix('@') {
        if alias.is_empty() {
            return Err("empty '@alias' call target".to_owned());
        }
        return Ok(RawCallTarget::Alias(alias.to_owned()));
    }
    if let Some(hex) = s.strip_prefix('#') {
        let id = NodeId::from_hex(hex)?;
        return Ok(RawCallTarget::Node(id));
    }
    if s.len() == 64 && NodeId::from_hex(s).is_ok() {
        return Ok(RawCallTarget::Node(NodeId::from_hex(s)?));
    }
    // Allow bare alias names as convenience, normalizing to Alias.
    Ok(RawCallTarget::Alias(s.to_owned()))
}

pub fn parse_raw_inst(val: &Value, types: &TypePool) -> Result<RawInst, String> {
    let arr = val
        .as_array()
        .ok_or_else(|| format!("instruction must be a tuple array [dst, op, ...], got {val}"))?;
    if arr.len() < 2 {
        return Err(format!(
            "instruction tuple requires at least [dst, op], got {val}"
        ));
    }
    let dst = parse_u32(&arr[0], "instruction destination register ID")?;
    let op_name = arr[1]
        .as_str()
        .ok_or_else(|| format!("instruction opcode must be a string, got {}", arr[1]))?;
    let args = &arr[2..];

    let exact = |n: usize| -> Result<(), String> {
        if args.len() != n {
            Err(format!(
                "opcode '{op_name}' expects {n} operand(s), got {}",
                args.len()
            ))
        } else {
            Ok(())
        }
    };

    let raw_op = match op_name {
        "const_str" => {
            exact(1)?;
            let s = args[0]
                .as_str()
                .ok_or_else(|| "'const_str' payload must be a JSON string".to_owned())?;
            RawInstOp::Resolved(InstOp::ConstStr(s.to_owned()))
        }
        "const_bytes" => {
            exact(1)?;
            let hex = args[0]
                .as_str()
                .ok_or_else(|| "'const_bytes' payload must be a hex string".to_owned())?;
            RawInstOp::Resolved(InstOp::ConstBytes(hex_to_bytes(hex)?))
        }
        "copy" => {
            exact(1)?;
            RawInstOp::Resolved(InstOp::Copy(parse_operand(&args[0])?))
        }
        "add" | "sub" | "mul" | "div" | "mod" | "wadd" | "wsub" | "wmul" | "bit_and" | "bit_or"
        | "bit_xor" | "shl" | "shr" | "ushr" | "eq" | "ne" | "lt" | "le" | "gt" | "ge" | "and"
        | "or" | "str_concat" | "bytes_concat" | "byte_at" | "list_push" | "list_get"
        | "map_get" | "map_del" | "net_call" | "fs_rename" => {
            exact(2)?;
            let a = parse_operand(&args[0])?;
            let b = parse_operand(&args[1])?;
            let resolved = match op_name {
                "add" => InstOp::Add(a, b),
                "sub" => InstOp::Sub(a, b),
                "mul" => InstOp::Mul(a, b),
                "div" => InstOp::Div(a, b),
                "mod" => InstOp::Mod(a, b),
                "wadd" => InstOp::WAdd(a, b),
                "wsub" => InstOp::WSub(a, b),
                "wmul" => InstOp::WMul(a, b),
                "bit_and" => InstOp::BitAnd(a, b),
                "bit_or" => InstOp::BitOr(a, b),
                "bit_xor" => InstOp::BitXor(a, b),
                "shl" => InstOp::Shl(a, b),
                "shr" => InstOp::Shr(a, b),
                "ushr" => InstOp::UShr(a, b),
                "eq" => InstOp::Eq(a, b),
                "ne" => InstOp::Ne(a, b),
                "lt" => InstOp::Lt(a, b),
                "le" => InstOp::Le(a, b),
                "gt" => InstOp::Gt(a, b),
                "ge" => InstOp::Ge(a, b),
                "and" => InstOp::And(a, b),
                "or" => InstOp::Or(a, b),
                "str_concat" => InstOp::StrConcat(a, b),
                "bytes_concat" => InstOp::BytesConcat(a, b),
                "byte_at" => InstOp::ByteAt(a, b),
                "list_push" => InstOp::ListPush(a, b),
                "list_get" => InstOp::ListGet(a, b),
                "map_get" => InstOp::MapGet(a, b),
                "map_del" => InstOp::MapDel(a, b),
                "net_call" => InstOp::NetCall(a, b),
                "fs_rename" => InstOp::FsRename(a, b),
                _ => unreachable!(),
            };
            RawInstOp::Resolved(resolved)
        }
        "neg" | "not" | "str_len" | "bytes_len" | "str_to_bytes" | "bytes_to_str" | "list_len"
        | "map_len" | "map_keys" | "emit" | "fs_read" | "fs_remove" | "assert" => {
            exact(1)?;
            let a = parse_operand(&args[0])?;
            let resolved = match op_name {
                "neg" => InstOp::Neg(a),
                "not" => InstOp::Not(a),
                "str_len" => InstOp::StrLen(a),
                "bytes_len" => InstOp::BytesLen(a),
                "str_to_bytes" => InstOp::StrToBytes(a),
                "bytes_to_str" => InstOp::BytesToStr(a),
                "list_len" => InstOp::ListLen(a),
                "map_len" => InstOp::MapLen(a),
                "map_keys" => InstOp::MapKeys(a),
                "emit" => InstOp::Emit(a),
                "fs_read" => InstOp::FsRead(a),
                "fs_remove" => InstOp::FsRemove(a),
                "assert" => InstOp::Assert(a),
                _ => unreachable!(),
            };
            RawInstOp::Resolved(resolved)
        }
        "sel" | "str_slice" | "bytes_slice" | "list_set" | "map_put" | "fs_write" => {
            exact(3)?;
            let a = parse_operand(&args[0])?;
            let b = parse_operand(&args[1])?;
            let c = parse_operand(&args[2])?;
            let resolved = match op_name {
                "sel" => InstOp::Sel(a, b, c),
                "str_slice" => InstOp::StrSlice(a, b, c),
                "bytes_slice" => InstOp::BytesSlice(a, b, c),
                "list_set" => InstOp::ListSet(a, b, c),
                "map_put" => InstOp::MapPut(a, b, c),
                "fs_write" => InstOp::FsWrite(a, b, c),
                _ => unreachable!(),
            };
            RawInstOp::Resolved(resolved)
        }
        "tup" => {
            let ops = args
                .iter()
                .map(parse_operand)
                .collect::<Result<Vec<_>, _>>()?;
            RawInstOp::Resolved(InstOp::Tup(ops))
        }
        "proj" => {
            exact(2)?;
            let idx = parse_u32(&args[0], "tuple projection index")?;
            let a = parse_operand(&args[1])?;
            RawInstOp::Resolved(InstOp::Proj(idx, a))
        }
        "inj" => {
            exact(3)?;
            let idx = parse_u32(&args[0], "sum injection variant index")?;
            let sum_ty = types.read(&args[1])?;
            let a = parse_operand(&args[2])?;
            RawInstOp::Resolved(InstOp::Inj(idx, sum_ty, a))
        }
        "list_new" => {
            exact(1)?;
            RawInstOp::Resolved(InstOp::ListNew(types.read(&args[0])?))
        }
        "list_of" => {
            if args.is_empty() {
                return Err("'list_of' requires element type argument".to_owned());
            }
            let ty = types.read(&args[0])?;
            let ops = args[1..]
                .iter()
                .map(parse_operand)
                .collect::<Result<Vec<_>, _>>()?;
            RawInstOp::Resolved(InstOp::ListOf(ty, ops))
        }
        "map_new" => {
            exact(2)?;
            let k = types.read(&args[0])?;
            let v = types.read(&args[1])?;
            RawInstOp::Resolved(InstOp::MapNew(k, v))
        }
        "clock_now" => {
            exact(0)?;
            RawInstOp::Resolved(InstOp::ClockNow)
        }
        "rand_i64" => {
            exact(0)?;
            RawInstOp::Resolved(InstOp::RandI64)
        }
        "call" => {
            if args.is_empty() {
                return Err("'call' requires a target ('@alias' or '#hash')".to_owned());
            }
            let target = parse_call_target(&args[0])?;
            let ops = args[1..]
                .iter()
                .map(parse_operand)
                .collect::<Result<Vec<_>, _>>()?;
            RawInstOp::Call(target, ops)
        }
        "call_self" => {
            let ops = args
                .iter()
                .map(parse_operand)
                .collect::<Result<Vec<_>, _>>()?;
            RawInstOp::Call(RawCallTarget::SelfNode, ops)
        }
        "call_scc" => {
            if args.is_empty() {
                return Err("'call_scc' requires SCC member index".to_owned());
            }
            let idx = parse_u32(&args[0], "call_scc member index")?;
            let ops = args[1..]
                .iter()
                .map(parse_operand)
                .collect::<Result<Vec<_>, _>>()?;
            RawInstOp::Call(RawCallTarget::Scc(idx), ops)
        }
        "hole" => {
            if args.len() < 2 {
                return Err(
                    "'hole' requires [dst, \"hole\", hole_id, expected_type, ...hints]".to_owned(),
                );
            }
            let hole_id = parse_u32(&args[0], "hole_id")?;
            let ty = types.read(&args[1])?;
            let hints = args[2..]
                .iter()
                .map(parse_operand)
                .collect::<Result<Vec<_>, _>>()?;
            RawInstOp::Resolved(InstOp::Hole { hole_id, ty, hints })
        }
        unknown => return Err(format!("unknown opcode '{unknown}'")),
    };

    Ok(RawInst { dst, op: raw_op })
}

fn parse_branch_target(val: &Value) -> Result<BranchTarget, String> {
    let arr = val
        .as_array()
        .ok_or_else(|| format!("branch target must be [block_id, ...args], got {val}"))?;
    if arr.is_empty() {
        return Err("branch target array cannot be empty".to_owned());
    }
    let block = parse_u32(&arr[0], "target block index")?;
    let args = arr[1..]
        .iter()
        .map(parse_operand)
        .collect::<Result<Vec<_>, _>>()?;
    Ok(BranchTarget { block, args })
}

pub fn parse_terminator(val: &Value) -> Result<Terminator, String> {
    let arr = val
        .as_array()
        .ok_or_else(|| format!("terminator 't' must be a tuple array, got {val}"))?;
    if arr.is_empty() {
        return Err("terminator tuple cannot be empty".to_owned());
    }
    let tag = arr[0]
        .as_str()
        .ok_or_else(|| format!("terminator tag must be a string, got {}", arr[0]))?;
    match tag {
        "ret" => match arr.len() {
            1 => Ok(Terminator::Ret(Operand::Unit)),
            2 => Ok(Terminator::Ret(parse_operand(&arr[1])?)),
            _ => Err("'ret' expects at most 1 operand".to_owned()),
        },
        "jmp" => {
            if arr.len() != 2 {
                return Err("'jmp' expects [\"jmp\", [target_block, ...args]]".to_owned());
            }
            Ok(Terminator::Jmp(parse_branch_target(&arr[1])?))
        }
        "br" => {
            if arr.len() != 4 {
                return Err("'br' expects [\"br\", cond, [then_b, ...], [else_b, ...]]".to_owned());
            }
            Ok(Terminator::Br {
                cond: parse_operand(&arr[1])?,
                then_target: parse_branch_target(&arr[2])?,
                else_target: parse_branch_target(&arr[3])?,
            })
        }
        "match" => {
            if arr.len() != 3 {
                return Err(
                    "'match' expects [\"match\", scrutinee, [[arm0_b, ...], ...]]".to_owned(),
                );
            }
            let scrutinee = parse_operand(&arr[1])?;
            let arms_arr = arr[2]
                .as_array()
                .ok_or_else(|| "'match' arms must be an array of branch targets".to_owned())?;
            let arms = arms_arr
                .iter()
                .map(parse_branch_target)
                .collect::<Result<Vec<_>, _>>()?;
            Ok(Terminator::Match { scrutinee, arms })
        }
        "trap" => {
            if arr.len() > 2 {
                return Err("'trap' takes at most 1 reason".to_owned());
            }
            let reason = if arr.len() >= 2 {
                arr[1]
                    .as_str()
                    .ok_or_else(|| "'trap' reason must be a string".to_owned())?
                    .to_owned()
            } else {
                "unreachable".to_owned()
            };
            Ok(Terminator::Trap(reason))
        }
        other => Err(format!("unknown terminator '{other}'")),
    }
}

pub fn parse_raw_block(
    val: &Value,
    region_name: &str,
    block_idx: u32,
    alias: Option<&str>,
    types: &TypePool,
    diags: &mut Vec<Diagnostic>,
) -> Option<RawBlock> {
    let Some(obj) = val.as_object() else {
        diags.push(
            Diagnostic::error("E_WIRE", "basic block must be a JSON object")
                .alias_opt(alias)
                .at_coord(Coord::block(region_name, block_idx)),
        );
        return None;
    };

    let mut ok = true;
    if let Err(e) = check_fields(obj, &["dec", "i", "inv", "loop", "p", "t"]) {
        ok = false;
        diags.push(
            Diagnostic::error("E_WIRE", e)
                .alias_opt(alias)
                .at_coord(Coord::block(region_name, block_idx)),
        );
    }
    let mut params = Vec::new();
    if let Some(p_val) = obj.get("p") {
        if let Some(arr) = p_val.as_array() {
            for item in arr {
                match types.read(item) {
                    Ok(ty) => params.push(ty),
                    Err(e) => {
                        ok = false;
                        diags.push(
                            Diagnostic::error("E_WIRE", e)
                                .alias_opt(alias)
                                .at_coord(Coord::block(region_name, block_idx)),
                        );
                    }
                }
            }
        } else {
            ok = false;
            diags.push(
                Diagnostic::error("E_WIRE", "block 'p' must be an array of types")
                    .alias_opt(alias)
                    .at_coord(Coord::block(region_name, block_idx)),
            );
        }
    }

    let is_loop = match obj.get("loop") {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(_) => {
            ok = false;
            diags.push(
                Diagnostic::error("E_WIRE", "block 'loop' must be true or false")
                    .alias_opt(alias)
                    .at_coord(Coord::block(region_name, block_idx)),
            );
            false
        }
    };

    let mut inv = None;
    if let Some(inv_val) = obj.get("inv").filter(|v| !v.is_null()) {
        match parse_operand(inv_val) {
            Ok(op) => inv = Some(op),
            Err(e) => {
                ok = false;
                diags.push(
                    Diagnostic::error("E_WIRE", format!("block 'inv': {e}"))
                        .alias_opt(alias)
                        .at_coord(Coord::block(region_name, block_idx)),
                );
            }
        }
    }

    let mut dec = None;
    if let Some(dec_val) = obj.get("dec").filter(|v| !v.is_null()) {
        match parse_operand(dec_val) {
            Ok(op) => dec = Some(op),
            Err(e) => {
                ok = false;
                diags.push(
                    Diagnostic::error("E_WIRE", format!("block 'dec': {e}"))
                        .alias_opt(alias)
                        .at_coord(Coord::block(region_name, block_idx)),
                );
            }
        }
        if !is_loop && matches!(obj.get("loop"), None | Some(Value::Null | Value::Bool(_))) {
            ok = false;
            diags.push(
                Diagnostic::error(
                    "E_WIRE",
                    "block 'dec' needs \"loop\": true: without it nothing compares the measure",
                )
                .alias_opt(alias)
                .at_coord(Coord::block(region_name, block_idx)),
            );
        }
    }

    let mut insts = Vec::new();
    if let Some(i_val) = obj.get("i") {
        if let Some(arr) = i_val.as_array() {
            for item in arr {
                match parse_raw_inst(item, types) {
                    Ok(inst) => insts.push(inst),
                    Err(e) => {
                        ok = false;
                        diags.push(
                            Diagnostic::error("E_WIRE", e)
                                .alias_opt(alias)
                                .at_coord(Coord::block(region_name, block_idx)),
                        );
                    }
                }
            }
        } else {
            ok = false;
            diags.push(
                Diagnostic::error("E_WIRE", "block 'i' must be an array of instructions")
                    .alias_opt(alias)
                    .at_coord(Coord::block(region_name, block_idx)),
            );
        }
    }

    let term = match obj.get("t") {
        Some(t_val) => match parse_terminator(t_val) {
            Ok(t) => Some(t),
            Err(e) => {
                ok = false;
                diags.push(
                    Diagnostic::error("E_WIRE", e)
                        .alias_opt(alias)
                        .at_coord(Coord::block(region_name, block_idx)),
                );
                None
            }
        },
        None => {
            ok = false;
            diags.push(
                Diagnostic::error("E_WIRE", "basic block is missing terminator 't'")
                    .alias_opt(alias)
                    .at_coord(Coord::block(region_name, block_idx)),
            );
            None
        }
    };

    if ok {
        Some(RawBlock {
            params,
            is_loop,
            inv,
            dec,
            insts,
            term: term.unwrap(),
        })
    } else {
        None
    }
}

pub fn parse_raw_region(
    val: &Value,
    region_name: &str,
    alias: Option<&str>,
    types: &TypePool,
    diags: &mut Vec<Diagnostic>,
) -> Option<RawRegion> {
    let blocks_arr = if let Some(obj) = val.as_object() {
        if let Err(e) = check_fields(obj, &["b"]) {
            diags.push(
                Diagnostic::error("E_WIRE", e)
                    .alias_opt(alias)
                    .at_coord(Coord::region(region_name)),
            );
            return None;
        }
        obj.get("b").and_then(Value::as_array)
    } else {
        val.as_array()
    };
    let Some(arr) = blocks_arr else {
        diags.push(
            Diagnostic::error(
                "E_WIRE",
                format!("region '{region_name}' must be {{\"b\": [ ...blocks ]}}"),
            )
            .alias_opt(alias)
            .at_coord(Coord::region(region_name)),
        );
        return None;
    };
    if arr.is_empty() {
        diags.push(
            Diagnostic::error(
                "E_WIRE",
                format!("region '{region_name}' must contain at least entry block b0"),
            )
            .alias_opt(alias)
            .at_coord(Coord::region(region_name)),
        );
        return None;
    }
    let mut blocks = Vec::with_capacity(arr.len());
    let mut all_ok = true;
    for (idx, bval) in arr.iter().enumerate() {
        if let Some(b) = parse_raw_block(bval, region_name, idx as u32, alias, types, diags) {
            blocks.push(b);
        } else {
            all_ok = false;
        }
    }
    all_ok.then_some(RawRegion { blocks })
}

fn parse_mocks(val: &Value) -> Result<TestMocks, String> {
    let obj = val
        .as_object()
        .ok_or_else(|| "'mocks' must be a JSON object".to_owned())?;
    check_fields(obj, &["clock", "fs", "net", "rand"])?;
    let parse_i64_vec = |v: &Value, name: &str| -> Result<Vec<i64>, String> {
        let arr = v
            .as_array()
            .ok_or_else(|| format!("mocks.{name} must be an array of i64"))?;
        arr.iter()
            .map(|x| {
                x.as_i64()
                    .ok_or_else(|| format!("mocks.{name} entry {x} is not an i64"))
            })
            .collect()
    };
    let parse_blob_map = |v: &Value, name: &str| -> Result<BTreeMap<String, Vec<u8>>, String> {
        let map = v
            .as_object()
            .ok_or_else(|| format!("mocks.{name} must be an object"))?;
        let mut out = BTreeMap::new();
        for (k, entry) in map {
            let s = entry
                .as_str()
                .ok_or_else(|| format!("mocks.{name}['{k}'] must be a string (or 'hex:...')"))?;
            let bytes = if let Some(h) = s.strip_prefix("hex:") {
                hex_to_bytes(h)?
            } else {
                s.as_bytes().to_vec()
            };
            out.insert(k.clone(), bytes);
        }
        Ok(out)
    };

    let clock = obj
        .get("clock")
        .filter(|v| !v.is_null())
        .map(|v| parse_i64_vec(v, "clock"))
        .transpose()?;
    let rand = obj
        .get("rand")
        .filter(|v| !v.is_null())
        .map(|v| parse_i64_vec(v, "rand"))
        .transpose()?;
    let fs = obj
        .get("fs")
        .filter(|v| !v.is_null())
        .map(|v| parse_blob_map(v, "fs"))
        .transpose()?
        .unwrap_or_default();
    let net = obj
        .get("net")
        .filter(|v| !v.is_null())
        .map(|v| parse_blob_map(v, "net"))
        .transpose()?
        .unwrap_or_default();

    Ok(TestMocks {
        clock,
        rand,
        fs,
        net,
    })
}

fn check_node_fields(obj: &Map<String, Value>) -> Result<(), String> {
    check_fields(
        obj,
        &[
            "bind", "body", "cert", "dec", "eff", "in", "k", "kind", "mocks", "name", "node_id",
            "out", "post", "pre",
        ],
    )?;
    for (one, other) in [("bind", "name"), ("k", "kind")] {
        if obj.contains_key(one) && obj.contains_key(other) {
            return Err(format!(
                "'{one}' and '{other}' mean the same: write one of them"
            ));
        }
        for name in [one, other] {
            if obj
                .get(name)
                .is_some_and(|v| !v.is_string() && !v.is_null())
            {
                return Err(format!("'{name}' must be a string"));
            }
        }
    }
    Ok(())
}

pub fn parse_raw_node(
    val: &Value,
    types: &TypePool,
    diags: &mut Vec<Diagnostic>,
) -> Option<RawNode> {
    let Some(obj) = val.as_object() else {
        diags.push(Diagnostic::error(
            "E_WIRE",
            "declaration must be a JSON object",
        ));
        return None;
    };
    let bind = obj
        .get("bind")
        .or_else(|| obj.get("name"))
        .and_then(Value::as_str)
        .map(str::to_owned);
    let alias_ref = bind.as_deref();
    let mut ok = true;
    if let Err(e) = check_node_fields(obj) {
        ok = false;
        diags.push(Diagnostic::error("E_WIRE", e).alias_opt(alias_ref));
    }

    let kind_str = obj
        .get("k")
        .or_else(|| obj.get("kind"))
        .and_then(Value::as_str);
    if bind.as_deref() == Some("self") && kind_str == Some("fn") {
        ok = false;
        diags.push(Diagnostic::error("E_WIRE", SELF_NAME).alias_opt(alias_ref));
    }
    let kind = match kind_str {
        Some("fn") => NodeKind::Fn,
        Some("test") => NodeKind::Test,
        Some(other) => {
            diags.push(
                Diagnostic::error("E_WIRE", format!("unknown declaration kind '{other}'"))
                    .alias_opt(alias_ref),
            );
            return None;
        }
        None => {
            diags.push(
                Diagnostic::error("E_WIRE", "declaration missing kind 'k' ('fn' or 'test')")
                    .alias_opt(alias_ref),
            );
            return None;
        }
    };

    let mut params = Vec::new();
    if let Some(in_val) = obj.get("in") {
        if let Some(arr) = in_val.as_array() {
            for t in arr {
                match types.read(t) {
                    Ok(ty) => params.push(ty),
                    Err(e) => {
                        ok = false;
                        diags.push(
                            Diagnostic::error("E_WIRE", format!("parameter type: {e}"))
                                .alias_opt(alias_ref)
                                .at_coord(Coord::region("sig")),
                        );
                    }
                }
            }
        } else {
            ok = false;
            diags.push(
                Diagnostic::error("E_WIRE", "'in' must be an array of types")
                    .alias_opt(alias_ref)
                    .at_coord(Coord::region("sig")),
            );
        }
    }

    let return_type = match obj.get("out") {
        Some(out_val) => match types.read(out_val) {
            Ok(ty) => ty,
            Err(e) => {
                ok = false;
                diags.push(
                    Diagnostic::error("E_WIRE", format!("return type 'out': {e}"))
                        .alias_opt(alias_ref)
                        .at_coord(Coord::region("sig")),
                );
                Type::Unit
            }
        },
        None if kind == NodeKind::Test => Type::Unit,
        None => {
            ok = false;
            diags.push(
                Diagnostic::error("E_WIRE", "fn declaration requires 'out' return type")
                    .alias_opt(alias_ref)
                    .at_coord(Coord::region("sig")),
            );
            Type::Unit
        }
    };

    let mut effects = Effects::new();
    if let Some(eff_val) = obj.get("eff") {
        if let Some(arr) = eff_val.as_array() {
            for item in arr {
                match serde_json::from_value::<Effect>(item.clone()) {
                    Ok(eff) => {
                        effects.insert(eff);
                    }
                    Err(_) => {
                        ok = false;
                        diags.push(
                            Diagnostic::error("E_WIRE", format!("unknown effect {item}"))
                                .alias_opt(alias_ref)
                                .at_coord(Coord::region("sig")),
                        );
                    }
                }
            }
        } else {
            ok = false;
            diags.push(
                Diagnostic::error("E_WIRE", "'eff' must be an array of effect names")
                    .alias_opt(alias_ref)
                    .at_coord(Coord::region("sig")),
            );
        }
    }

    if kind == NodeKind::Test
        && (!params.is_empty()
            || return_type != Type::Unit
            || obj.get("pre").is_some_and(|v| !v.is_null())
            || obj.get("post").is_some_and(|v| !v.is_null())
            || obj.get("dec").is_some_and(|v| !v.is_null()))
    {
        ok = false;
        diags.push(
            Diagnostic::error(
                "E_MODULE_SHAPE",
                "test declarations cannot declare 'in' parameters, non-unit 'out', or 'pre'/'post'/'dec' regions",
            )
            .alias_opt(alias_ref)
            .at_coord(Coord::region("sig")),
        );
    }

    if kind == NodeKind::Fn && obj.get("mocks").is_some_and(|v| !v.is_null()) {
        ok = false;
        diags.push(
            Diagnostic::error(
                "E_MODULE_SHAPE",
                "fn declarations cannot declare 'mocks', which belong to a test",
            )
            .alias_opt(alias_ref)
            .at_coord(Coord::region("sig")),
        );
    }

    let parse_opt_reg =
        |key: &str, ok: &mut bool, diags: &mut Vec<Diagnostic>| -> Option<RawRegion> {
            let val = obj.get(key).filter(|v| !v.is_null())?;
            if let Some(r) = parse_raw_region(val, key, alias_ref, types, diags) {
                Some(r)
            } else {
                *ok = false;
                None
            }
        };

    let dec = parse_opt_reg("dec", &mut ok, diags);
    let pre = parse_opt_reg("pre", &mut ok, diags);
    let post = parse_opt_reg("post", &mut ok, diags);
    let body = parse_opt_reg("body", &mut ok, diags);

    let mocks = match obj.get("mocks").filter(|v| !v.is_null()) {
        None => TestMocks::default(),
        Some(mval) => match parse_mocks(mval) {
            Ok(m) => m,
            Err(e) => {
                ok = false;
                diags.push(
                    Diagnostic::error("E_WIRE", e)
                        .alias_opt(alias_ref)
                        .at_coord(Coord::region("sig")),
                );
                TestMocks::default()
            }
        },
    };

    ok.then_some(RawNode {
        bind,
        kind,
        params,
        return_type,
        effects,
        dec,
        pre,
        post,
        body,
        mocks,
    })
}

fn collect_raw_aliases(region: &RawRegion, out: &mut BTreeSet<String>) {
    for block in &region.blocks {
        for inst in &block.insts {
            if let RawInstOp::Call(RawCallTarget::Alias(name), _) = &inst.op {
                out.insert(name.clone());
            }
        }
    }
}

fn lower_raw_region<F>(
    raw: &RawRegion,
    region_name: &str,
    owner_alias: Option<&str>,
    resolve: &F,
    diags: &mut Vec<Diagnostic>,
) -> Option<Region>
where
    F: Fn(&RawCallTarget) -> Result<CallTarget, String>,
{
    let mut blocks = Vec::with_capacity(raw.blocks.len());
    let mut ok = true;
    for (b_idx, rb) in raw.blocks.iter().enumerate() {
        let mut insts = Vec::with_capacity(rb.insts.len());
        for rinst in &rb.insts {
            match &rinst.op {
                RawInstOp::Resolved(op) => insts.push(Inst {
                    dst: rinst.dst,
                    op: op.clone(),
                }),
                RawInstOp::Call(raw_target, args) => match resolve(raw_target) {
                    Ok(target) => insts.push(Inst {
                        dst: rinst.dst,
                        op: InstOp::Call(target, args.clone()),
                    }),
                    Err(msg) => {
                        ok = false;
                        diags.push(
                            Diagnostic::error("E_NAME", msg)
                                .alias_opt(owner_alias)
                                .at_coord(Coord::inst(
                                    region_name,
                                    b_idx as u32,
                                    rinst.dst,
                                    "call",
                                )),
                        );
                    }
                },
            }
        }
        blocks.push(Block {
            params: rb.params.clone(),
            is_loop: rb.is_loop,
            inv: rb.inv.clone(),
            dec: rb.dec.clone(),
            insts,
            term: rb.term.clone(),
        });
    }
    ok.then_some(Region { blocks })
}

/// Resolves a batch of `RawNode`s against an optional base `Module`, computing alpha-invariant
/// `NodeId`s across DAGs, self-recursion, and mutually recursive SCCs, and updates `target_module`.
pub fn integrate_raw_nodes(
    target_module: &mut Module,
    raw_nodes: Vec<RawNode>,
) -> Result<Vec<NodeId>, Vec<Diagnostic>> {
    let mut diags = Vec::new();
    let mut batch_bind_idx: BTreeMap<String, usize> = BTreeMap::new();

    for (idx, rnode) in raw_nodes.iter().enumerate() {
        if let Some(bind) = &rnode.bind {
            if batch_bind_idx.insert(bind.clone(), idx).is_some() {
                diags.push(
                    Diagnostic::error(
                        "E_DUPLICATE",
                        format!("duplicate bind alias '{bind}' in batch"),
                    )
                    .alias_opt(Some(bind)),
                );
            }
        }
    }
    if !diags.is_empty() {
        return Err(diags);
    }

    // Build intra-batch dependency edges for Tarjan SCC ordering.
    let n = raw_nodes.len();
    let mut edges = vec![Vec::new(); n];
    for (idx, rnode) in raw_nodes.iter().enumerate() {
        let mut called = BTreeSet::new();
        for reg in [&rnode.dec, &rnode.pre, &rnode.post, &rnode.body]
            .into_iter()
            .flatten()
        {
            collect_raw_aliases(reg, &mut called);
        }
        for alias in called {
            if let Some(&callee_idx) = batch_bind_idx.get(&alias) {
                edges[idx].push(callee_idx);
            }
        }
    }

    let sccs = tarjan_sccs(n, &edges);
    let mut hashed_ids: Vec<Option<NodeId>> = vec![None; n];
    let mut built_nodes: Vec<Option<Node>> = vec![None; n];

    for scc in sccs {
        if scc.len() == 1 {
            let idx = scc[0];
            let rnode = &raw_nodes[idx];
            let self_bind = rnode.bind.as_deref();
            let resolve = |rt: &RawCallTarget| -> Result<CallTarget, String> {
                match rt {
                    RawCallTarget::Node(id) => Ok(CallTarget::Node(*id)),
                    RawCallTarget::SelfNode => Ok(CallTarget::SelfNode),
                    RawCallTarget::Scc(k) => Ok(CallTarget::Scc(*k)),
                    RawCallTarget::Alias(name) => {
                        if Some(name.as_str()) == self_bind {
                            Ok(CallTarget::SelfNode)
                        } else if let Some(&callee_idx) = batch_bind_idx.get(name) {
                            let id = hashed_ids[callee_idx]
                                .ok_or_else(|| format!("unresolved batch alias '@{name}'"))?;
                            Ok(CallTarget::Node(id))
                        } else if let Some(&existing_id) = target_module.aliases.get(name) {
                            Ok(CallTarget::Node(existing_id))
                        } else {
                            Err(format!("unknown function alias '@{name}'"))
                        }
                    }
                }
            };

            let dec = rnode
                .dec
                .as_ref()
                .and_then(|r| lower_raw_region(r, "dec", self_bind, &resolve, &mut diags));
            let pre = rnode
                .pre
                .as_ref()
                .and_then(|r| lower_raw_region(r, "pre", self_bind, &resolve, &mut diags));
            let post = rnode
                .post
                .as_ref()
                .and_then(|r| lower_raw_region(r, "post", self_bind, &resolve, &mut diags));
            let body = rnode
                .body
                .as_ref()
                .and_then(|r| lower_raw_region(r, "body", self_bind, &resolve, &mut diags));

            if !diags.is_empty() {
                continue;
            }

            let mut node = Node {
                id: NodeId::default(),
                kind: rnode.kind,
                params: rnode.params.clone(),
                return_type: rnode.return_type.clone(),
                effects: rnode.effects.clone(),
                dec,
                pre,
                post,
                body,
                mocks: rnode.mocks.clone(),
                scc_members: Vec::new(),
            };
            node.canonicalize_structure();
            let id = compute_standalone_node_id(&node);
            node.id = id;
            hashed_ids[idx] = Some(id);
            built_nodes[idx] = Some(node);
        } else {
            // Mutual-recursion SCC (len >= 2): compute order-independent pre-fingerprints first
            // by mapping all intra-SCC calls to placeholder `CallTarget::Scc(0)`.
            let scc_set: BTreeSet<usize> = scc.iter().copied().collect();
            let mut pre_fingerprints: Vec<(Vec<u8>, Option<String>, usize)> =
                Vec::with_capacity(scc.len());

            for &idx in &scc {
                let rnode = &raw_nodes[idx];
                let self_bind = rnode.bind.as_deref();
                let neutral_resolve = |rt: &RawCallTarget| -> Result<CallTarget, String> {
                    match rt {
                        RawCallTarget::Node(id) => Ok(CallTarget::Node(*id)),
                        RawCallTarget::SelfNode => Ok(CallTarget::SelfNode),
                        RawCallTarget::Scc(_) => Ok(CallTarget::Scc(0)),
                        RawCallTarget::Alias(name) => {
                            if Some(name.as_str()) == self_bind {
                                Ok(CallTarget::SelfNode)
                            } else if let Some(&callee_idx) = batch_bind_idx.get(name) {
                                if scc_set.contains(&callee_idx) {
                                    Ok(CallTarget::Scc(0))
                                } else {
                                    let id = hashed_ids[callee_idx].ok_or_else(|| {
                                        format!("unresolved batch alias '@{name}'")
                                    })?;
                                    Ok(CallTarget::Node(id))
                                }
                            } else if let Some(&existing_id) = target_module.aliases.get(name) {
                                Ok(CallTarget::Node(existing_id))
                            } else {
                                Err(format!("unknown function alias '@{name}'"))
                            }
                        }
                    }
                };
                let dec = rnode.dec.as_ref().and_then(|r| {
                    lower_raw_region(r, "dec", self_bind, &neutral_resolve, &mut diags)
                });
                let pre = rnode.pre.as_ref().and_then(|r| {
                    lower_raw_region(r, "pre", self_bind, &neutral_resolve, &mut diags)
                });
                let post = rnode.post.as_ref().and_then(|r| {
                    lower_raw_region(r, "post", self_bind, &neutral_resolve, &mut diags)
                });
                let body = rnode.body.as_ref().and_then(|r| {
                    lower_raw_region(r, "body", self_bind, &neutral_resolve, &mut diags)
                });
                if !diags.is_empty() {
                    continue;
                }
                let mut temp = Node {
                    id: NodeId::default(),
                    kind: rnode.kind,
                    params: rnode.params.clone(),
                    return_type: rnode.return_type.clone(),
                    effects: rnode.effects.clone(),
                    dec,
                    pre,
                    post,
                    body,
                    mocks: rnode.mocks.clone(),
                    scc_members: Vec::new(),
                };
                temp.canonicalize_structure();
                pre_fingerprints.push((canonical_node_bytes(&temp), rnode.bind.clone(), idx));
            }
            if !diags.is_empty() {
                continue;
            }

            // Sort SCC members canonically so file declaration order never alters SCC NodeIds!
            // When two or more SCC members share an identical Round-0 neutral pre-fingerprint
            // (`CallTarget::Scc(0)`), run 1-dimensional Weisfeiler-Lehman (1-WL) iterative color
            // refinement (`CallTarget::Scc(color_r[callee_idx])`) for up to `scc.len()` rounds so
            // asymmetric call-graph roles separate deterministically independent of bind names;
            // only genuine 1-WL graph-automorphism orbits fall back to batch-unique `bind` names.
            let has_round0_tie = {
                let mut r0: Vec<&[u8]> = pre_fingerprints
                    .iter()
                    .map(|(fp, _, _)| fp.as_slice())
                    .collect();
                r0.sort_unstable();
                r0.windows(2).any(|w| w[0] == w[1])
            };
            if has_round0_tie {
                let assign_colors =
                    |fps: &[(Vec<u8>, Option<String>, usize)]| -> (BTreeMap<usize, u32>, usize) {
                        let mut unique_fps: Vec<&[u8]> =
                            fps.iter().map(|(fp, _, _)| fp.as_slice()).collect();
                        unique_fps.sort_unstable();
                        unique_fps.dedup();
                        let mut map = BTreeMap::new();
                        for (fp, _, idx) in fps {
                            let c = unique_fps.binary_search(&fp.as_slice()).expect("fp rank");
                            map.insert(*idx, c as u32);
                        }
                        (map, unique_fps.len())
                    };
                let (mut colors, mut num_colors) = assign_colors(&pre_fingerprints);
                for _round in 0..scc.len() {
                    if num_colors == scc.len() {
                        break;
                    }
                    let mut refined: Vec<(Vec<u8>, Option<String>, usize)> =
                        Vec::with_capacity(scc.len());
                    for &idx in &scc {
                        let rnode = &raw_nodes[idx];
                        let self_bind = rnode.bind.as_deref();
                        let wl_resolve = |rt: &RawCallTarget| -> Result<CallTarget, String> {
                            match rt {
                                RawCallTarget::Node(id) => Ok(CallTarget::Node(*id)),
                                RawCallTarget::SelfNode => Ok(CallTarget::SelfNode),
                                RawCallTarget::Scc(_) => Ok(CallTarget::Scc(0)),
                                RawCallTarget::Alias(name) => {
                                    if Some(name.as_str()) == self_bind {
                                        Ok(CallTarget::SelfNode)
                                    } else if let Some(&callee_idx) = batch_bind_idx.get(name) {
                                        if let Some(&c_rank) = colors.get(&callee_idx) {
                                            Ok(CallTarget::Scc(c_rank))
                                        } else {
                                            Ok(CallTarget::Node(hashed_ids[callee_idx].unwrap()))
                                        }
                                    } else {
                                        Ok(CallTarget::Node(target_module.aliases[name]))
                                    }
                                }
                            }
                        };
                        let mut sink = Vec::new();
                        let mut temp = Node {
                            id: NodeId::default(),
                            kind: rnode.kind,
                            params: rnode.params.clone(),
                            return_type: rnode.return_type.clone(),
                            effects: rnode.effects.clone(),
                            dec: rnode.dec.as_ref().and_then(|r| {
                                lower_raw_region(r, "dec", self_bind, &wl_resolve, &mut sink)
                            }),
                            pre: rnode.pre.as_ref().and_then(|r| {
                                lower_raw_region(r, "pre", self_bind, &wl_resolve, &mut sink)
                            }),
                            post: rnode.post.as_ref().and_then(|r| {
                                lower_raw_region(r, "post", self_bind, &wl_resolve, &mut sink)
                            }),
                            body: rnode.body.as_ref().and_then(|r| {
                                lower_raw_region(r, "body", self_bind, &wl_resolve, &mut sink)
                            }),
                            mocks: rnode.mocks.clone(),
                            scc_members: Vec::new(),
                        };
                        temp.canonicalize_structure();
                        let mut tag = colors[&idx].to_le_bytes().to_vec();
                        tag.extend_from_slice(&canonical_node_bytes(&temp));
                        refined.push((tag, rnode.bind.clone(), idx));
                    }
                    let (next_colors, next_num) = assign_colors(&refined);
                    pre_fingerprints = refined;
                    if next_colors == colors {
                        break;
                    }
                    colors = next_colors;
                    num_colors = next_num;
                }
            }

            pre_fingerprints.sort_by(|a, b| a.0.cmp(&b.0).then_with(|| a.1.cmp(&b.1)));
            let ordered_batch_indices: Vec<usize> =
                pre_fingerprints.iter().map(|(_, _, idx)| *idx).collect();
            let mut batch_to_scc_pos = BTreeMap::new();
            for (pos, &b_idx) in ordered_batch_indices.iter().enumerate() {
                batch_to_scc_pos.insert(b_idx, pos as u32);
            }

            let mut scc_nodes = Vec::with_capacity(ordered_batch_indices.len());
            for &b_idx in &ordered_batch_indices {
                let rnode = &raw_nodes[b_idx];
                let self_bind = rnode.bind.as_deref();
                let resolve = |rt: &RawCallTarget| -> Result<CallTarget, String> {
                    match rt {
                        RawCallTarget::Node(id) => Ok(CallTarget::Node(*id)),
                        RawCallTarget::SelfNode => Ok(CallTarget::SelfNode),
                        RawCallTarget::Scc(k) => Ok(CallTarget::Scc(*k)),
                        RawCallTarget::Alias(name) => {
                            if Some(name.as_str()) == self_bind {
                                Ok(CallTarget::SelfNode)
                            } else if let Some(&callee_idx) = batch_bind_idx.get(name) {
                                if let Some(&scc_pos) = batch_to_scc_pos.get(&callee_idx) {
                                    Ok(CallTarget::Scc(scc_pos))
                                } else {
                                    Ok(CallTarget::Node(hashed_ids[callee_idx].unwrap()))
                                }
                            } else {
                                Ok(CallTarget::Node(target_module.aliases[name]))
                            }
                        }
                    }
                };
                let mut err_sink = Vec::new();
                let mut node = Node {
                    id: NodeId::default(),
                    kind: rnode.kind,
                    params: rnode.params.clone(),
                    return_type: rnode.return_type.clone(),
                    effects: rnode.effects.clone(),
                    dec: rnode.dec.as_ref().and_then(|r| {
                        lower_raw_region(r, "dec", self_bind, &resolve, &mut err_sink)
                    }),
                    pre: rnode.pre.as_ref().and_then(|r| {
                        lower_raw_region(r, "pre", self_bind, &resolve, &mut err_sink)
                    }),
                    post: rnode.post.as_ref().and_then(|r| {
                        lower_raw_region(r, "post", self_bind, &resolve, &mut err_sink)
                    }),
                    body: rnode.body.as_ref().and_then(|r| {
                        lower_raw_region(r, "body", self_bind, &resolve, &mut err_sink)
                    }),
                    mocks: rnode.mocks.clone(),
                    scc_members: Vec::new(),
                };
                node.canonicalize_structure();
                scc_nodes.push(node);
            }

            let ids = compute_scc_node_ids(&scc_nodes);
            for ((pos, &b_idx), mut node) in ordered_batch_indices.iter().enumerate().zip(scc_nodes)
            {
                node.id = ids[pos];
                node.scc_members = ids.clone();
                hashed_ids[b_idx] = Some(ids[pos]);
                built_nodes[b_idx] = Some(node);
            }
        }
    }

    if !diags.is_empty() {
        return Err(diags);
    }

    let mut out_ids = Vec::with_capacity(n);
    for (idx, rnode) in raw_nodes.into_iter().enumerate() {
        let node = built_nodes[idx].take().expect("hashed node");
        let id = node.id;
        target_module.nodes.insert(id, node);
        if let Some(bind) = rnode.bind {
            target_module.aliases.insert(bind, id);
        }
        out_ids.push(id);
    }
    Ok(out_ids)
}

pub fn is_json_wire_input(bytes: &[u8]) -> bool {
    bytes
        .iter()
        .copied()
        .find(|b| !b.is_ascii_whitespace())
        .is_some_and(|first| first == b'{')
}

fn read_module_json(bytes: &[u8]) -> Result<Value, Vec<Diagnostic>> {
    read_json(bytes).map_err(|e| {
        vec![Diagnostic::error(
            "E_WIRE",
            format!("invalid module JSON: {e}"),
        )]
    })
}

/// Decodes `.bf2.json` or `.bfc` compact wire module bytes into a content-addressed `Module`.
pub fn decode_wire_json(bytes: &[u8]) -> Result<Module, Vec<Diagnostic>> {
    if !is_json_wire_input(bytes) {
        return crate::compact::decode_compact_wire(bytes);
    }
    let root = read_module_json(bytes)?;
    decode_wire_value(&root)
}

pub fn decode_wire_json_with_genes(
    bytes: &[u8],
    active_genes: &[&crate::genes::LoadedGene],
) -> Result<(Module, BTreeSet<String>), Vec<Diagnostic>> {
    decode_wire_json_with_imports(bytes, active_genes, &BTreeMap::new())
}

pub fn decode_wire_json_with_imports(
    bytes: &[u8],
    active_genes: &[&crate::genes::LoadedGene],
    imported_modules: &BTreeMap<String, Module>,
) -> Result<(Module, BTreeSet<String>), Vec<Diagnostic>> {
    decode_wire_json_with_imports_and_schemas(
        bytes,
        active_genes,
        imported_modules,
        &BTreeMap::new(),
    )
}

pub fn decode_wire_json_with_imports_and_schemas(
    bytes: &[u8],
    active_genes: &[&crate::genes::LoadedGene],
    imported_modules: &BTreeMap<String, Module>,
    imported_sources: &BTreeMap<String, crate::bf2p::Beside>,
) -> Result<(Module, BTreeSet<String>), Vec<Diagnostic>> {
    if !is_json_wire_input(bytes) {
        return crate::compact::decode_compact_wire_with_imports_and_schemas(
            bytes,
            active_genes,
            imported_modules,
            imported_sources,
        );
    }
    let root = read_module_json(bytes)?;
    decode_wire_value_with_genes(&root, active_genes)
}

fn wire_uses_tuple_unpack(root: &Value) -> bool {
    let Some(decls) = root.get("declarations").and_then(Value::as_array) else {
        return false;
    };
    for decl in decls {
        for reg_key in ["dec", "pre", "post", "body"] {
            let Some(reg) = decl.get(reg_key) else {
                continue;
            };
            let blocks = reg
                .as_object()
                .and_then(|o| o.get("b"))
                .and_then(Value::as_array)
                .or_else(|| reg.as_array());
            let Some(barr) = blocks else {
                continue;
            };
            for b in barr {
                if let Some(insts) = b.get("i").and_then(Value::as_array) {
                    for inst in insts {
                        if let Some(iarr) = inst.as_array() {
                            if iarr.len() >= 2 && iarr[1].as_str() == Some("unp") {
                                return true;
                            }
                        }
                    }
                }
                if let Some(tarr) = b.get("t").and_then(Value::as_array) {
                    if tarr.len() == 3 && tarr[0].as_str() == Some("match") {
                        if let Some(arms) = tarr[2].as_array() {
                            for arm in arms {
                                if let Some(aarr) = arm.as_array() {
                                    if aarr.first().and_then(Value::as_str) == Some("drop") {
                                        return true;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    false
}

fn lower_tuple_unpack_in_root(root: &mut Value) -> Result<(), Diagnostic> {
    let Some(decls) = root
        .as_object_mut()
        .and_then(|o| o.get_mut("declarations"))
        .and_then(Value::as_array_mut)
    else {
        return Ok(());
    };

    for decl in decls {
        let Some(dobj) = decl.as_object_mut() else {
            continue;
        };
        for reg_key in ["dec", "pre", "post", "body"] {
            let Some(reg_val) = dobj.get_mut(reg_key) else {
                continue;
            };
            let blocks_mut: Option<&mut Vec<Value>> = if let Some(robj) = reg_val.as_object_mut() {
                robj.get_mut("b").and_then(Value::as_array_mut)
            } else {
                reg_val.as_array_mut()
            };
            let Some(blocks) = blocks_mut else {
                continue;
            };

            // 1. Expand `[[r0, r1, ...], "unp", tuple_op]` inside every block's `"i"` array
            for b in blocks.iter_mut() {
                if let Some(insts) = b
                    .as_object_mut()
                    .and_then(|bo| bo.get_mut("i"))
                    .and_then(Value::as_array_mut)
                {
                    let mut rewritten = Vec::with_capacity(insts.len());
                    for inst in std::mem::take(insts) {
                        let is_unp = inst
                            .as_array()
                            .is_some_and(|a| a.len() >= 2 && a[1].as_str() == Some("unp"));
                        if !is_unp {
                            rewritten.push(inst);
                            continue;
                        }
                        let arr = inst.as_array().unwrap();
                        if arr.len() != 3 {
                            return Err(Diagnostic::error(
                                "E_WIRE",
                                "'unp' expects [[r0, r1, ...], \"unp\", tuple_operand]",
                            ));
                        }
                        let Some(dsts) = arr[0].as_array() else {
                            return Err(Diagnostic::error(
                                "E_WIRE",
                                "'unp' destination must be a non-empty register ID array [r0, r1, ...]",
                            ));
                        };
                        if dsts.is_empty() {
                            return Err(Diagnostic::error(
                                "E_WIRE",
                                "'unp' destination register array cannot be empty",
                            ));
                        }
                        let src_op = arr[2].clone();
                        for (field_idx, dst_reg) in dsts.iter().enumerate() {
                            if dst_reg.as_u64().is_none() {
                                return Err(Diagnostic::error(
                                    "E_WIRE",
                                    format!(
                                        "'unp' destination register must be u32, got {dst_reg}"
                                    ),
                                ));
                            }
                            rewritten.push(json!([
                                dst_reg.clone(),
                                "proj",
                                field_idx,
                                src_op.clone()
                            ]));
                        }
                    }
                    *insts = rewritten;
                }
            }

            // 2. Lower `["drop", target_b, ...args]` or `["drop", payload_ty, target_b, ...args]` in `match` arms
            let orig_len = blocks.len();
            let mut extra_trampolines: Vec<Value> = Vec::new();
            for block in blocks.iter_mut().take(orig_len) {
                let Some(t_arr) = block
                    .as_object_mut()
                    .and_then(|bo| bo.get_mut("t"))
                    .and_then(Value::as_array_mut)
                else {
                    continue;
                };
                if t_arr.len() != 3 || t_arr[0].as_str() != Some("match") {
                    continue;
                }
                let Some(arms) = t_arr[2].as_array_mut() else {
                    continue;
                };
                for arm in arms.iter_mut() {
                    let is_drop = arm
                        .as_array()
                        .is_some_and(|a| a.first().and_then(Value::as_str) == Some("drop"));
                    if !is_drop {
                        continue;
                    }
                    let a = arm.as_array().unwrap();
                    let (payload_ty, target_slice) = if a.len() >= 2 && a[1].is_u64() {
                        (json!("unit"), &a[1..])
                    } else if a.len() >= 3 && a[2].is_u64() {
                        (a[1].clone(), &a[2..])
                    } else {
                        return Err(Diagnostic::error(
                            "E_WIRE",
                            "'match' 'drop' arm expects [\"drop\", target_block, ...args] or [\"drop\", payload_type, target_block, ...args]",
                        ));
                    };
                    let tramp_idx = orig_len + extra_trampolines.len();
                    let jmp_target = Value::Array(target_slice.to_vec());
                    extra_trampolines.push(json!({
                        "p": [payload_ty],
                        "t": ["jmp", jmp_target]
                    }));
                    *arm = json!([tramp_idx]);
                }
            }
            blocks.extend(extra_trampolines);
        }
    }
    Ok(())
}

pub fn decode_wire_value(root: &Value) -> Result<Module, Vec<Diagnostic>> {
    decode_wire_value_with_genes(root, &[]).map(|(m, _)| m)
}

pub fn decode_wire_value_with_genes(
    root: &Value,
    active_genes: &[&crate::genes::LoadedGene],
) -> Result<(Module, BTreeSet<String>), Vec<Diagnostic>> {
    decode_module_value(root, active_genes, true)
}

/// The module that `root`, made here from a module, says. What a patch has left in it is no fault of a source.
pub(crate) fn decode_emitted_value(root: &Value) -> Result<Module, Vec<Diagnostic>> {
    decode_module_value(root, &[], false).map(|(m, _)| m)
}

/// `written`: somebody wrote it, so nothing in it may be there for nobody.
fn decode_module_value(
    root: &Value,
    active_genes: &[&crate::genes::LoadedGene],
    written: bool,
) -> Result<(Module, BTreeSet<String>), Vec<Diagnostic>> {
    let Some(orig_obj) = root.as_object() else {
        return Err(vec![Diagnostic::error(
            "E_WIRE",
            "module root must be a JSON object",
        )]);
    };
    check_fields(
        orig_obj,
        &[
            "aliases",
            "declarations",
            "ir_version",
            "name",
            "partial",
            "program_id",
            "type_pool",
            "types",
        ],
    )
    .map_err(|e| vec![Diagnostic::error("E_WIRE", e)])?;

    let mut types = TypePool::default();
    let mut exercised_genes = BTreeSet::new();

    if let Some(types_val) = orig_obj.get("types") {
        let type_alias_gene = active_genes.iter().find(|g| {
            g.capsule.class == crate::genes::GeneClass::WireExtension
                && g.capsule.exports.iter().any(|e| e == "wire.type_aliases")
        });
        let Some(gene) = type_alias_gene else {
            return Err(vec![Diagnostic::error(
                "E_GENE_REQUIRED",
                "wire module uses top-level 'types' aliases, which requires activating gene 'wire.type_aliases'",
            )
            .detail("required_gene", "wire.type_aliases")]);
        };
        let Some(types_obj) = types_val.as_object() else {
            return Err(vec![Diagnostic::error(
                "E_WIRE",
                "top-level 'types' must be an object mapping alias -> structural type",
            )]);
        };
        types.name(types_obj).map_err(|d| vec![d])?;
        if !types_obj.is_empty() {
            exercised_genes.insert(gene.capsule.gene_id.clone());
        }
    }
    types.number(root).map_err(|d| vec![d])?;

    // Optional Wire-Extension Gene #2: `wire.tuple_unpack` (Ray-Tracer Feedback #5)
    // Lowers `[[r0, r1, ...], "unp", tuple_op]` -> `[rk, "proj", k, tuple_op]` and
    // `["drop", target_b, ...args]` / `["drop", payload_ty, target_b, ...args]` in `match` arms
    // into canonical zero-overhead `.bf` v2 Flat-SSA IR!
    let mut working_root = std::borrow::Cow::Borrowed(root);
    if wire_uses_tuple_unpack(root) {
        let unpack_gene = active_genes.iter().find(|g| {
            g.capsule.class == crate::genes::GeneClass::WireExtension
                && g.capsule.exports.iter().any(|e| e == "wire.tuple_unpack")
        });
        let Some(gene) = unpack_gene else {
            return Err(vec![Diagnostic::error(
                "E_GENE_REQUIRED",
                "wire module uses 'unp' tuple unpacking or 'match' 'drop' arm, which requires activating gene 'wire.tuple_unpack'",
            )
            .detail("required_gene", "wire.tuple_unpack")]);
        };
        lower_tuple_unpack_in_root(working_root.to_mut()).map_err(|d| vec![d])?;
        exercised_genes.insert(gene.capsule.gene_id.clone());
    }

    let obj = working_root.as_object().expect("object");

    match obj.get("ir_version").and_then(Value::as_u64) {
        Some(v) if v == u64::from(IR_VERSION) => {}
        Some(v) => {
            return Err(vec![Diagnostic::error(
                "E_IR_VERSION",
                format!("unsupported wire ir_version {v}; expected {IR_VERSION}"),
            )
            .detail("expected", IR_VERSION)
            .detail("found", v)]);
        }
        None => {
            return Err(vec![Diagnostic::error(
                "E_WIRE",
                "module JSON is missing 'ir_version': 2",
            )]);
        }
    }

    let name = match obj.get("name") {
        None => "anonymous",
        Some(Value::String(name)) => name,
        Some(_) => {
            return Err(vec![Diagnostic::error(
                "E_WIRE",
                "module 'name' must be a string",
            )])
        }
    }
    .to_owned();

    let Some(decls) = obj.get("declarations").and_then(Value::as_array) else {
        return Err(vec![Diagnostic::error(
            "E_WIRE",
            "module JSON requires 'declarations' array",
        )]);
    };

    let mut diags = Vec::new();
    let mut raw_nodes = Vec::with_capacity(decls.len());
    for dval in decls {
        if let Some(rnode) = parse_raw_node(dval, &types, &mut diags) {
            raw_nodes.push(rnode);
        }
        types.budget.check().map_err(|d| vec![d])?;
    }
    if written && diags.is_empty() {
        for node in &raw_nodes {
            idle_parts(node, &mut diags);
        }
    }
    if !diags.is_empty() {
        return Err(diags);
    }

    let mut module = Module::new(name);
    let prelude_exports: BTreeSet<String> = active_genes
        .iter()
        .filter(|g| g.capsule.class == crate::genes::GeneClass::Prelude)
        .flat_map(|g| g.capsule.exports.iter().cloned())
        .collect();
    let user_binds: BTreeSet<String> = raw_nodes.iter().filter_map(|rn| rn.bind.clone()).collect();
    let unshadowed_prelude_exports: BTreeSet<String> =
        prelude_exports.difference(&user_binds).cloned().collect();
    let node_to_gene = crate::genes::inject_prelude_genes(&mut module, active_genes);

    integrate_raw_nodes(&mut module, raw_nodes)?;
    if written {
        let names = module.aliases.keys().map(String::as_str);
        diags.extend(idle_measures(&module, names));
        let idle = module.nodes.values().filter(|n| measures_nothing(n));
        let unnamed = idle.filter(|n| module.primary_alias(&n.id).is_none());
        diags.extend(unnamed.map(|_| idle_measure(None)));
        if !diags.is_empty() {
            return Err(diags);
        }
    }

    if !node_to_gene.is_empty() {
        let used_preludes = crate::genes::finalize_exercised_preludes(
            &mut module,
            &unshadowed_prelude_exports,
            &node_to_gene,
        );
        exercised_genes.extend(used_preludes);
    }

    if let Some(aliases_val) = obj.get("aliases") {
        let Some(amap) = aliases_val.as_object() else {
            return Err(vec![Diagnostic::error(
                "E_WIRE",
                "'aliases' must be an object mapping alias -> '#node_id' or '@bind'",
            )]);
        };
        for (alias, target_val) in amap {
            if let Some(why) = name_fault(alias, false).filter(|_| written) {
                diags.push(Diagnostic::error("E_WIRE", why));
                continue;
            }
            let Some(target_str) = target_val.as_str() else {
                diags.push(Diagnostic::error(
                    "E_WIRE",
                    format!("alias '{alias}' target must be a string"),
                ));
                continue;
            };
            let id = if let Some(other_bind) = target_str.strip_prefix('@') {
                module.aliases.get(other_bind).copied().ok_or_else(|| {
                    Diagnostic::error(
                        "E_NAME",
                        format!("alias '{alias}' references unknown '@{other_bind}'"),
                    )
                })
            } else {
                match NodeId::from_hex(target_str) {
                    Ok(id) if module.nodes.contains_key(&id) => Ok(id),
                    Ok(id) => Err(Diagnostic::error(
                        "E_NAME",
                        format!("alias '{alias}' references missing NodeId {id}"),
                    )),
                    Err(e) => Err(Diagnostic::error("E_WIRE", format!("alias '{alias}': {e}"))),
                }
            };
            match id {
                Ok(id) if alias == "self" && module.nodes[&id].kind == NodeKind::Fn => {
                    diags.push(Diagnostic::error("E_WIRE", SELF_NAME));
                }
                Ok(id) if module.aliases.get(alias).is_some_and(|&named| named != id) => {
                    diags.push(Diagnostic::error(
                        "E_DUPLICATE",
                        format!("alias '{alias}' has the name of another definition"),
                    ));
                }
                Ok(id) => {
                    module.aliases.insert(alias.clone(), id);
                }
                Err(fault) => diags.push(fault),
            }
        }
    }

    if diags.is_empty() {
        Ok((module, exercised_genes))
    } else {
        Err(diags)
    }
}

fn branch_target_to_json(t: &BranchTarget) -> Value {
    let mut arr = Vec::with_capacity(1 + t.args.len());
    arr.push(json!(t.block));
    for arg in &t.args {
        arr.push(operand_to_json(arg));
    }
    Value::Array(arr)
}

pub fn inst_to_json(inst: &Inst, module: &Module, node: &Node) -> Value {
    inst_to_json_with(inst, module, node, &mut Type::to_json)
}

/// Writes a type, or what stands for it.
pub(crate) type TypeWriter<'a> = &'a mut dyn FnMut(&Type) -> Value;

fn inst_to_json_with(inst: &Inst, module: &Module, node: &Node, types: TypeWriter) -> Value {
    let mut arr = Vec::new();
    arr.push(json!(inst.dst));
    match &inst.op {
        InstOp::ConstStr(s) => {
            arr.push(json!("const_str"));
            arr.push(json!(s));
        }
        InstOp::ConstBytes(b) => {
            arr.push(json!("const_bytes"));
            arr.push(json!(bytes_to_hex(b)));
        }
        InstOp::Proj(idx, a) => {
            arr.push(json!("proj"));
            arr.push(json!(*idx));
            arr.push(operand_to_json(a));
        }
        InstOp::Inj(idx, ty, a) => {
            arr.push(json!("inj"));
            arr.push(json!(*idx));
            arr.push(types(ty));
            arr.push(operand_to_json(a));
        }
        InstOp::ListNew(ty) => {
            arr.push(json!("list_new"));
            arr.push(types(ty));
        }
        InstOp::ListOf(ty, ops) => {
            arr.push(json!("list_of"));
            arr.push(types(ty));
            for op in ops {
                arr.push(operand_to_json(op));
            }
        }
        InstOp::MapNew(k, v) => {
            arr.push(json!("map_new"));
            arr.push(types(k));
            arr.push(types(v));
        }
        InstOp::Call(target, ops) => match target {
            CallTarget::SelfNode => {
                arr.push(json!("call_self"));
                for op in ops {
                    arr.push(operand_to_json(op));
                }
            }
            CallTarget::Scc(idx) => {
                if let Some(peer_id) = node.scc_members.get(*idx as usize) {
                    if let Some(alias) = module.primary_alias(peer_id) {
                        arr.push(json!("call"));
                        arr.push(json!(format!("@{alias}")));
                    } else {
                        arr.push(json!("call_scc"));
                        arr.push(json!(*idx));
                    }
                } else {
                    arr.push(json!("call_scc"));
                    arr.push(json!(*idx));
                }
                for op in ops {
                    arr.push(operand_to_json(op));
                }
            }
            CallTarget::Node(id) => {
                arr.push(json!("call"));
                arr.push(json!(format!("#{id}")));
                for op in ops {
                    arr.push(operand_to_json(op));
                }
            }
        },
        InstOp::Hole { hole_id, ty, hints } => {
            arr.push(json!("hole"));
            arr.push(json!(*hole_id));
            arr.push(types(ty));
            for h in hints {
                arr.push(operand_to_json(h));
            }
        }
        other => {
            arr.push(json!(other.opcode_name()));
            for op in other.operands() {
                arr.push(operand_to_json(op));
            }
        }
    }
    Value::Array(arr)
}

pub fn terminator_to_json(term: &Terminator) -> Value {
    match term {
        Terminator::Ret(op) => json!(["ret", operand_to_json(op)]),
        Terminator::Jmp(t) => json!(["jmp", branch_target_to_json(t)]),
        Terminator::Br {
            cond,
            then_target,
            else_target,
        } => json!([
            "br",
            operand_to_json(cond),
            branch_target_to_json(then_target),
            branch_target_to_json(else_target)
        ]),
        Terminator::Match { scrutinee, arms } => json!([
            "match",
            operand_to_json(scrutinee),
            arms.iter().map(branch_target_to_json).collect::<Vec<_>>()
        ]),
        Terminator::Trap(reason) => json!(["trap", reason]),
    }
}

pub fn region_to_json(region: &Region, module: &Module, node: &Node) -> Value {
    region_to_json_with(region, module, node, &mut Type::to_json)
}

fn region_to_json_with(region: &Region, module: &Module, node: &Node, types: TypeWriter) -> Value {
    let blocks: Vec<Value> = region
        .blocks
        .iter()
        .map(|b| {
            let mut m = Map::new();
            m.insert(
                "p".to_owned(),
                Value::Array(b.params.iter().map(&mut *types).collect()),
            );
            if b.is_loop {
                m.insert("loop".to_owned(), Value::Bool(true));
            }
            if let Some(inv) = &b.inv {
                m.insert("inv".to_owned(), operand_to_json(inv));
            }
            if let Some(dec) = &b.dec {
                m.insert("dec".to_owned(), operand_to_json(dec));
            }
            m.insert(
                "i".to_owned(),
                Value::Array(
                    b.insts
                        .iter()
                        .map(|inst| inst_to_json_with(inst, module, node, types))
                        .collect(),
                ),
            );
            m.insert("t".to_owned(), terminator_to_json(&b.term));
            Value::Object(m)
        })
        .collect();
    json!({ "b": blocks })
}

pub fn node_to_json(node: &Node, module: &Module) -> Value {
    node_to_json_with(node, module, &mut Type::to_json)
}

pub(crate) fn node_to_json_with(node: &Node, module: &Module, types: TypeWriter) -> Value {
    let mut m = Map::new();
    m.insert("k".to_owned(), json!(node.kind.as_str()));
    m.insert("node_id".to_owned(), json!(node.id.to_hex()));
    if let Some(alias) = module.primary_alias(&node.id) {
        m.insert("bind".to_owned(), json!(alias));
    }
    m.insert(
        "in".to_owned(),
        Value::Array(node.params.iter().map(&mut *types).collect()),
    );
    m.insert("out".to_owned(), types(&node.return_type));
    m.insert("eff".to_owned(), json!(effect_names(&node.effects)));
    if let Some(dec) = &node.dec {
        m.insert(
            "dec".to_owned(),
            region_to_json_with(dec, module, node, types),
        );
    }
    if let Some(pre) = &node.pre {
        m.insert(
            "pre".to_owned(),
            region_to_json_with(pre, module, node, types),
        );
    }
    if let Some(post) = &node.post {
        m.insert(
            "post".to_owned(),
            region_to_json_with(post, module, node, types),
        );
    }
    if let Some(body) = &node.body {
        m.insert(
            "body".to_owned(),
            region_to_json_with(body, module, node, types),
        );
    }
    if !node.mocks.is_empty() {
        let mut mocks_obj = Map::new();
        if let Some(c) = &node.mocks.clock {
            mocks_obj.insert("clock".to_owned(), json!(c));
        }
        if let Some(r) = &node.mocks.rand {
            mocks_obj.insert("rand".to_owned(), json!(r));
        }
        if !node.mocks.fs.is_empty() {
            let fs_map: Map<String, Value> = node
                .mocks
                .fs
                .iter()
                .map(|(k, v)| (k.clone(), json!(format!("hex:{}", bytes_to_hex(v)))))
                .collect();
            mocks_obj.insert("fs".to_owned(), Value::Object(fs_map));
        }
        if !node.mocks.net.is_empty() {
            let net_map: Map<String, Value> = node
                .mocks
                .net
                .iter()
                .map(|(k, v)| (k.clone(), json!(format!("hex:{}", bytes_to_hex(v)))))
                .collect();
            mocks_obj.insert("net".to_owned(), Value::Object(net_map));
        }
        m.insert("mocks".to_owned(), Value::Object(mocks_obj));
    }
    if let Some(cert) = module.certificate_reply(&node.id) {
        m.insert("cert".to_owned(), cert);
    }
    Value::Object(m)
}

/// Emits canonical `.bf2.json` representation suitable for `inspect` and direct re-assembly.
pub fn module_to_wire_json(module: &Module) -> Value {
    let declarations: Vec<Value> = module
        .nodes
        .values()
        .map(|node| node_to_json(node, module))
        .collect();
    let aliases: Map<String, Value> = module
        .aliases
        .iter()
        .map(|(k, v)| (k.clone(), json!(format!("#{v}"))))
        .collect();

    let mut source = json!({
        "ir_version": IR_VERSION,
        "name": module.name,
        "program_id": module.program_id(),
        "partial": module.has_holes(),
    });
    // `json!` would copy these.
    source["declarations"] = Value::Array(declarations);
    source["aliases"] = Value::Object(aliases);
    source
}
