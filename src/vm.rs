//! Contiguous Register-File VM, Algebraic Mock Handlers, Pure Tracer, and Failure Witnesses.

use crate::diagnostic::{Coord, Diagnostic, FailureWitness, OperandWitness, StackFrameWitness};
use crate::ir::{
    CallTarget, Effect, Inst, InstOp, Module, Node, NodeId, NodeKind, Operand, Region, Terminator,
    TestMocks, Type, VerificationCert,
};
use crate::wire::bytes_to_hex;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;

const LIST_CHUNK_BITS: usize = 8;
const LIST_CHUNK_SIZE: usize = 1 << LIST_CHUNK_BITS;
const LIST_CHUNK_MASK: usize = LIST_CHUNK_SIZE - 1;

/// O(1)-indexed persistent chunked sequence (`256`-element CoW `Rc` chunks) eliminating quadratic
/// copying when persistent arena lists grow across SSA stack frames.
#[derive(Clone, Debug, Default)]
pub struct PersistentList {
    chunks: Rc<Vec<Rc<Vec<RuntimeValue>>>>,
    len: usize,
}

impl PersistentList {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn from_vec(items: Vec<RuntimeValue>) -> Self {
        let len = items.len();
        if len == 0 {
            return Self::new();
        }
        let mut chunks = Vec::with_capacity(len.div_ceil(LIST_CHUNK_SIZE));
        let mut cur = Vec::with_capacity(len.min(LIST_CHUNK_SIZE));
        for v in items {
            cur.push(v);
            if cur.len() == LIST_CHUNK_SIZE {
                chunks.push(Rc::new(cur));
                cur = Vec::new();
            }
        }
        if !cur.is_empty() {
            chunks.push(Rc::new(cur));
        }
        Self {
            chunks: Rc::new(chunks),
            len,
        }
    }

    pub fn len(&self) -> usize {
        self.len
    }

    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    pub fn get(&self, idx: usize) -> Option<&RuntimeValue> {
        if idx >= self.len {
            None
        } else {
            Some(&self.chunks[idx >> LIST_CHUNK_BITS][idx & LIST_CHUNK_MASK])
        }
    }

    pub fn push(&mut self, val: RuntimeValue) {
        let outer = Rc::make_mut(&mut self.chunks);
        if (self.len & LIST_CHUNK_MASK) == 0 {
            let mut chunk = Vec::with_capacity(16);
            chunk.push(val);
            outer.push(Rc::new(chunk));
        } else if let Some(last) = outer.last_mut() {
            Rc::make_mut(last).push(val);
        }
        self.len += 1;
    }

    pub fn set(&mut self, idx: usize, val: RuntimeValue) -> bool {
        if idx >= self.len {
            return false;
        }
        let outer = Rc::make_mut(&mut self.chunks);
        Rc::make_mut(&mut outer[idx >> LIST_CHUNK_BITS])[idx & LIST_CHUNK_MASK] = val;
        true
    }

    pub fn iter(&self) -> impl Iterator<Item = &RuntimeValue> {
        self.chunks.iter().flat_map(|c| c.iter())
    }

    pub fn to_vec(&self) -> Vec<RuntimeValue> {
        let mut out = Vec::with_capacity(self.len);
        out.extend(self.iter().cloned());
        out
    }
}

impl PartialEq for PersistentList {
    fn eq(&self, other: &Self) -> bool {
        self.len == other.len
            && (Rc::ptr_eq(&self.chunks, &other.chunks) || self.iter().eq(other.iter()))
    }
}

impl Eq for PersistentList {}

impl PartialOrd for PersistentList {
    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}

impl Ord for PersistentList {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        if Rc::ptr_eq(&self.chunks, &other.chunks) && self.len == other.len {
            std::cmp::Ordering::Equal
        } else {
            self.iter().cmp(other.iter())
        }
    }
}

/// Canonical runtime value with total structural ordering (`Ord`) for deterministic maps and equality.
/// Heap payloads use copy-on-write `Rc` handles for O(1) persistent SSA register passing.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum RuntimeValue {
    Unit,
    Bool(bool),
    I64(i64),
    Bytes(Rc<Vec<u8>>),
    Str(Rc<String>),
    Tuple(Rc<Vec<RuntimeValue>>),
    Sum {
        tag: u32,
        ty: Rc<Type>,
        payload: Rc<RuntimeValue>,
    },
    List(Rc<Type>, PersistentList),
    Map(Rc<Type>, Rc<Type>, Rc<BTreeMap<RuntimeValue, RuntimeValue>>),
}

impl RuntimeValue {
    pub fn bytes(b: Vec<u8>) -> Self {
        Self::Bytes(Rc::new(b))
    }

    pub fn str(s: String) -> Self {
        Self::Str(Rc::new(s))
    }

    pub fn tuple(items: Vec<RuntimeValue>) -> Self {
        if items.is_empty() {
            Self::Unit
        } else {
            Self::Tuple(Rc::new(items))
        }
    }

    pub fn sum(tag: u32, ty: Type, payload: RuntimeValue) -> Self {
        Self::Sum {
            tag,
            ty: Rc::new(ty),
            payload: Rc::new(payload),
        }
    }

    pub fn list(elem_ty: Type, items: Vec<RuntimeValue>) -> Self {
        Self::List(Rc::new(elem_ty), PersistentList::from_vec(items))
    }

    pub fn map(key_ty: Type, val_ty: Type, entries: BTreeMap<RuntimeValue, RuntimeValue>) -> Self {
        Self::Map(Rc::new(key_ty), Rc::new(val_ty), Rc::new(entries))
    }

    pub fn runtime_type(&self) -> Type {
        match self {
            Self::Unit => Type::Unit,
            Self::Bool(_) => Type::Bool,
            Self::I64(_) => Type::I64,
            Self::Bytes(_) => Type::Bytes,
            Self::Str(_) => Type::Str,
            Self::Tuple(items) => {
                if items.is_empty() {
                    Type::Unit
                } else {
                    Type::Tuple(items.iter().map(Self::runtime_type).collect())
                }
            }
            Self::Sum { ty, .. } => (**ty).clone(),
            Self::List(t, _) => Type::List(Box::new((**t).clone())),
            Self::Map(k, v, _) => Type::Map(Box::new((**k).clone()), Box::new((**v).clone())),
        }
    }

    pub fn display(&self) -> String {
        match self {
            Self::Unit => "unit".to_owned(),
            Self::Bool(b) => b.to_string(),
            Self::I64(n) => n.to_string(),
            Self::Bytes(b) => format!("0x{}", bytes_to_hex(b)),
            Self::Str(s) => (**s).clone(),
            _ => self.to_json().to_string(),
        }
    }

    pub fn to_json(&self) -> Value {
        match self {
            Self::Unit => Value::Null,
            Self::Bool(b) => Value::Bool(*b),
            Self::I64(n) => json!(*n),
            Self::Bytes(b) => json!({ "bytes": bytes_to_hex(b) }),
            Self::Str(s) => json!(**s),
            Self::Tuple(items) => {
                json!({ "tuple": items.iter().map(Self::to_json).collect::<Vec<_>>() })
            }
            Self::Sum { tag, payload, .. } => {
                json!({ "tag": *tag, "val": payload.to_json() })
            }
            Self::List(_, items) => Value::Array(items.iter().map(Self::to_json).collect()),
            Self::Map(_, _, entries) => {
                let pairs: Vec<Value> = entries
                    .iter()
                    .map(|(k, v)| json!([k.to_json(), v.to_json()]))
                    .collect();
                json!({ "map": pairs })
            }
        }
    }

    pub fn option_none(inner_ty: Type) -> Self {
        Self::sum(0, Type::Sum(vec![Type::Unit, inner_ty]), Self::Unit)
    }

    pub fn option_some(inner_ty: Type, val: RuntimeValue) -> Self {
        Self::sum(1, Type::Sum(vec![Type::Unit, inner_ty]), val)
    }

    fn option_none_i64() -> Self {
        OPT_I64_CACHE.with(|c| c.none.clone())
    }

    fn option_some_u8(b: u8) -> Self {
        OPT_I64_CACHE.with(|c| c.some_u8[b as usize].clone())
    }

    fn option_none_str() -> Self {
        OPT_STR_CACHE.with(|c| c.none.clone())
    }

    fn option_some_str(s: String) -> Self {
        OPT_STR_CACHE.with(|c| Self::Sum {
            tag: 1,
            ty: c.ty.clone(),
            payload: Rc::new(Self::str(s)),
        })
    }

    fn option_none_bytes() -> Self {
        OPT_BYTES_CACHE.with(|c| c.none.clone())
    }

    fn option_some_bytes(b: Vec<u8>) -> Self {
        OPT_BYTES_CACHE.with(|c| Self::Sum {
            tag: 1,
            ty: c.ty.clone(),
            payload: Rc::new(Self::bytes(b)),
        })
    }
}

struct OptI64Cache {
    none: RuntimeValue,
    some_u8: Vec<RuntimeValue>,
}

struct OptTyCache {
    ty: Rc<Type>,
    none: RuntimeValue,
}

thread_local! {
    static OPT_I64_CACHE: OptI64Cache = {
        let ty = Rc::new(Type::Sum(vec![Type::Unit, Type::I64]));
        let unit = Rc::new(RuntimeValue::Unit);
        let none = RuntimeValue::Sum {
            tag: 0,
            ty: ty.clone(),
            payload: unit,
        };
        let some_u8 = (0..=255i64)
            .map(|n| RuntimeValue::Sum {
                tag: 1,
                ty: ty.clone(),
                payload: Rc::new(RuntimeValue::I64(n)),
            })
            .collect();
        OptI64Cache { none, some_u8 }
    };
    static OPT_STR_CACHE: OptTyCache = {
        let ty = Rc::new(Type::Sum(vec![Type::Unit, Type::Str]));
        let none = RuntimeValue::Sum {
            tag: 0,
            ty: ty.clone(),
            payload: Rc::new(RuntimeValue::Unit),
        };
        OptTyCache { ty, none }
    };
    static OPT_BYTES_CACHE: OptTyCache = {
        let ty = Rc::new(Type::Sum(vec![Type::Unit, Type::Bytes]));
        let none = RuntimeValue::Sum {
            tag: 0,
            ty: ty.clone(),
            payload: Rc::new(RuntimeValue::Unit),
        };
        OptTyCache { ty, none }
    };
}

/// Bytes that one text or byte block may have. Native code stops at the same length.
pub const MAX_TEXT: usize = 1 << 28;

#[derive(Clone, Debug, Default)]
pub struct VmConfig {
    pub allowed_capabilities: BTreeSet<Effect>,
    pub allow_partial: bool,
    /// Elide redundant runtime `pre`/`post` re-evaluation on callees carrying `VerificationCert::Proven`
    /// (Ray-Tracer Feedback #3: `+2.4x` speedup on verified inner-loop math/vector kernels).
    pub trust_verified_contracts: bool,
    pub max_steps: usize,
    pub max_depth: usize,
    /// Bytes that one text or byte block may have.
    pub max_text: usize,
    pub record_trace: bool,
    pub max_trace_events: usize,
    /// No call starts when the stack has grown down to this address. 0: not looked at.
    pub stack_floor: usize,
}

impl VmConfig {
    pub fn pure_default() -> Self {
        Self {
            allowed_capabilities: BTreeSet::new(),
            allow_partial: false,
            trust_verified_contracts: false,
            max_steps: 100_000,
            max_depth: 1_000,
            max_text: MAX_TEXT,
            record_trace: false,
            max_trace_events: 2_048,
            stack_floor: 0,
        }
    }

    pub fn with_io(mut self, allow_io: bool) -> Self {
        if allow_io {
            self.allowed_capabilities.insert(Effect::IoOut);
        }
        self
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(tag = "event", rename_all = "snake_case")]
pub enum TraceEvent {
    Call {
        depth: usize,
        node_id: String,
        #[serde(skip_serializing_if = "Option::is_none")]
        alias: Option<String>,
        args: Vec<Value>,
    },
    Block {
        node_id: String,
        region: String,
        block: u32,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        block_args: Vec<Value>,
    },
    Return {
        depth: usize,
        node_id: String,
        value: Value,
    },
    Failure {
        node_id: String,
        code: String,
        coord: Coord,
    },
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ExecutionTrace {
    pub total_steps: usize,
    pub node_steps: BTreeMap<String, usize>,
    pub truncated: bool,
    pub events: Vec<TraceEvent>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TestResult {
    pub name: String,
    pub node_id: String,
    pub status: String,
    pub steps: usize,
    #[serde(default)]
    pub contract_steps: usize,
    pub output: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub diagnostic: Option<Diagnostic>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub trace: Option<ExecutionTrace>,
    /// The name under which this test ran, when it has several.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub same_as: Option<String>,
}

impl TestResult {
    pub fn passed(&self) -> bool {
        self.status == "passed"
    }
}

/// Outcome of direct function invocation used by the Tier-1/Tier-2 verifier.
#[derive(Clone, Debug)]
pub enum FnEvalOutcome {
    /// Input did not satisfy the function's own `pre` contract (inadmissible test input).
    PreRejected,
    /// Input satisfied `pre` and returned cleanly, passing `post` as well.
    Returned(RuntimeValue),
    /// Input satisfied `pre`, then triggered a runtime trap, variant violation, callee pre failure, or post failure!
    Failed(Diagnostic),
}

#[derive(Clone, Copy)]
struct ActiveFrame {
    node_id: NodeId,
    args_start: usize,
    args_len: usize,
    region: &'static str,
    block: u32,
    reg: Option<u32>,
}

const FS_BAD_PATH: &str = "E_PATH: not a writable path";

enum FsChange {
    Write(String, Vec<u8>, bool),
    Rename(String, String),
    Remove(String),
}

struct MockCursor<'a> {
    mocks: &'a TestMocks,
    clock_idx: usize,
    rand_idx: usize,
    /// Names written (`Some`) or removed (`None`) since the test started.
    fs: BTreeMap<String, Option<Vec<u8>>>,
}

impl<'a> MockCursor<'a> {
    fn new(mocks: &'a TestMocks) -> Self {
        Self {
            mocks,
            clock_idx: 0,
            rand_idx: 0,
            fs: BTreeMap::new(),
        }
    }

    fn file(&self, name: &str) -> Option<&Vec<u8>> {
        match self.fs.get(name) {
            Some(changed) => changed.as_ref(),
            None => self.mocks.fs.get(name),
        }
    }

    /// What `fs_read` gives for a mocked file. On a disk nothing can be read under such a name as
    /// these, whatever the mock says: an empty one, one with a zero byte or of 1,024 bytes, or the
    /// name of a directory.
    fn fs_read(&self, name: &str) -> Option<&Vec<u8>> {
        let directory = name.ends_with('/') && !name.starts_with('@');
        let odd = name.is_empty() || name.len() >= 1024 || name.contains('\0') || directory;
        self.file(name).filter(|_| !odd)
    }

    /// The key of the file or directory that a program means by `name`. Slashes at the end don't
    /// belong to the name: a file is stored under it, a directory under it and one slash.
    fn stored(&self, name: &str) -> Option<String> {
        let bare = name.trim_end_matches('/');
        let mut keys = [bare.to_owned(), format!("{bare}/")].into_iter();
        keys.find(|key| self.file(key).is_some())
    }

    /// The host contract of `fs_write`, `fs_rename` and `fs_remove` on the mocked files, with the
    /// words of a native program on a Mac. The mock neither requires nor moves the contents of a
    /// directory. `okp` in `toolchain/native_rt.bfc` refuses the same paths.
    fn fs_change(&mut self, op: FsChange) -> Result<bool, &'static str> {
        const NO_DIRECTORY: &str = "E_IO: rename: Not a directory";
        let ok = |p: &str| (1..984).contains(&p.len()) && !p.starts_with('@') && !p.contains('\0');
        let dir = |p: &str| p.ends_with('/');
        let key = |p: &str, dir| p.trim_end_matches('/').to_owned() + if dir { "/" } else { "" };
        match op {
            FsChange::Write(p, b, _) if !ok(&p) || (dir(&p) && !b.is_empty()) => Err(FS_BAD_PATH),
            FsChange::Write(p, b, replace) => match self.stored(&p) {
                Some(old) if dir(&p) && !dir(&old) => Err("E_IO: make directory: Not a directory"),
                Some(_) if !replace => Ok(false),
                Some(old) if dir(&old) && !dir(&p) => {
                    Err("E_IO: write; the name is unchanged: Is a directory")
                }
                _ => {
                    self.fs.insert(key(&p, dir(&p)), Some(b));
                    Ok(true)
                }
            },
            FsChange::Rename(a, b) if !ok(&a) || !ok(&b) => Err(FS_BAD_PATH),
            FsChange::Rename(a, b) => match (self.stored(&a), self.stored(&b)) {
                (None, _) => Ok(false),
                _ if a == b => Err("E_EXISTS: target name is taken"),
                (Some(from), _) if dir(&a) && !dir(&from) => Err(NO_DIRECTORY),
                (_, Some(to)) if dir(&b) && !dir(&to) => Err(NO_DIRECTORY),
                (Some(from), Some(to)) if from != to => Err("E_EXISTS: target name is taken"),
                (_, Some(_)) => Ok(true),
                (Some(from), None) if dir(&b) && !dir(&from) => {
                    Err("E_IO: rename: No such file or directory")
                }
                (Some(from), None) => {
                    let moved = self.file(&from).cloned();
                    self.fs.insert(key(&b, dir(&from)), moved);
                    self.fs.insert(from, None);
                    Ok(true)
                }
            },
            FsChange::Remove(p) if !ok(&p) => Err(FS_BAD_PATH),
            FsChange::Remove(p) => match self.stored(&p) {
                Some(old) if dir(&old) || !dir(&p) => {
                    self.fs.insert(old, None);
                    Ok(true)
                }
                _ => Ok(false),
            },
        }
    }

    /// The next value of the `clock` or `rand` mock, or what is wrong when none is left. `None` without such a mock.
    fn next(&mut self, kind: &str) -> Option<Result<i64, String>> {
        let (values, read) = match kind {
            "clock" => (&self.mocks.clock, &mut self.clock_idx),
            _ => (&self.mocks.rand, &mut self.rand_idx),
        };
        let values = values.as_ref()?;
        *read += 1;
        let value = values.get(*read - 1).copied();
        Some(value.ok_or_else(|| {
            let n = values.len();
            format!(
                "the mock of '{kind}' has run out: it has {n} value(s), and this is reading {read}"
            )
        }))
    }
}

pub struct Vm<'a> {
    module: &'a Module,
    config: VmConfig,
    mocks: MockCursor<'a>,
    steps: usize,
    contract_steps: usize,
    in_contract_depth: usize,
    output: String,
    frames: Vec<ActiveFrame>,
    call_args_stack: Vec<RuntimeValue>,
    reg_pool: Vec<Vec<Option<RuntimeValue>>>,
    bparam_pool: Vec<Vec<RuntimeValue>>,
    trace: ExecutionTrace,
    dom_cache: BTreeMap<(NodeId, &'static str), Rc<Vec<BTreeSet<usize>>>>,
}

static EMPTY_MOCKS: std::sync::OnceLock<TestMocks> = std::sync::OnceLock::new();

impl<'a> Vm<'a> {
    pub fn new(module: &'a Module, config: VmConfig, mocks: Option<&'a TestMocks>) -> Self {
        let m = mocks.unwrap_or_else(|| EMPTY_MOCKS.get_or_init(TestMocks::default));
        Self {
            module,
            config,
            mocks: MockCursor::new(m),
            steps: 0,
            contract_steps: 0,
            in_contract_depth: 0,
            output: String::new(),
            frames: Vec::with_capacity(64),
            call_args_stack: Vec::with_capacity(256),
            reg_pool: Vec::with_capacity(64),
            bparam_pool: Vec::with_capacity(128),
            trace: ExecutionTrace::default(),
            dom_cache: BTreeMap::new(),
        }
    }

    pub fn steps(&self) -> usize {
        self.steps
    }

    pub fn contract_steps(&self) -> usize {
        self.contract_steps
    }

    pub fn output(&self) -> &str {
        &self.output
    }

    fn record_event(&mut self, ev: TraceEvent) {
        if !self.config.record_trace {
            return;
        }
        if self.trace.events.len() < self.config.max_trace_events {
            self.trace.events.push(ev);
        } else {
            self.trace.truncated = true;
        }
    }

    // Coordinates own strings. Materialize them only on the diagnostic path.
    fn tick(
        &mut self,
        node: &Node,
        coord: impl FnOnce() -> Coord,
        state: &RegionState<'_>,
    ) -> Result<(), Diagnostic> {
        if self.in_contract_depth > 0 {
            // Pure contract verification steps (`pre`, `post`, `dec` and their pure validators)
            // are tracked separately so rich contracts never starve functional `max_steps`!
            self.contract_steps += 1;
            let contract_cap = self.config.max_steps.saturating_mul(8).max(500_000);
            if self.contract_steps > contract_cap {
                return Err(self
                    .fail(
                        node,
                        "E_RESOURCE",
                        format!("contract evaluation exceeded {contract_cap} steps"),
                        coord(),
                        &[],
                        state,
                    )
                    .detail("resource", "contract_steps")
                    .detail("limit", contract_cap));
            }
            return Ok(());
        }
        self.steps += 1;
        if self.config.record_trace {
            self.trace.total_steps = self.steps;
            let key = self
                .module
                .primary_alias(&node.id)
                .map(str::to_owned)
                .unwrap_or_else(|| node.id.to_hex());
            *self.trace.node_steps.entry(key).or_insert(0) += 1;
        }
        if self.steps > self.config.max_steps {
            return Err(self
                .fail(
                    node,
                    "E_RESOURCE",
                    format!("execution exceeded {} steps", self.config.max_steps),
                    coord(),
                    &[],
                    state,
                )
                .detail("resource", "steps")
                .detail("limit", self.config.max_steps));
        }
        Ok(())
    }

    /// The error has no witness, since that would hold the long texts themselves.
    fn text_fits(
        &self,
        node: &Node,
        coord: impl FnOnce() -> Coord,
        len: usize,
    ) -> Result<(), Diagnostic> {
        let limit = self.config.max_text;
        if len <= limit {
            return Ok(());
        }
        let message = format!("a text or byte block exceeded {limit} bytes");
        Err(Diagnostic::error("E_RESOURCE", message)
            .node(node.id.to_hex())
            .alias_opt(self.module.primary_alias(&node.id))
            .at_coord(coord())
            .detail("resource", "text")
            .detail("limit", limit))
    }

    fn build_stack_witness(&self) -> Vec<StackFrameWitness> {
        self.frames
            .iter()
            .map(|f| {
                let slice = &self.call_args_stack[f.args_start..f.args_start + f.args_len];
                StackFrameWitness {
                    node_id: f.node_id.to_hex(),
                    alias: self.module.primary_alias(&f.node_id).map(str::to_owned),
                    args: slice.iter().map(RuntimeValue::to_json).collect(),
                    region: f.region.to_owned(),
                    block: f.block,
                    reg: f.reg,
                }
            })
            .collect()
    }

    /// The precondition of `callee` is broken, in words. The call is wrong, not what it calls, so
    /// this names the caller. A function that a front end added, for `map` and the like, only
    /// passes on what it got, and a precondition of its own is that of the step it runs.
    fn broken_precondition(&self, callee: &Node) -> String {
        let written = self.module.written();
        let callers = &self.frames[..self.frames.len().saturating_sub(1)];
        let Some(caller) = callers.iter().rev().find_map(|f| written.get(&f.node_id)) else {
            return "function precondition evaluated to false".to_owned();
        };
        let calls = callee.body.iter().flat_map(|r| &r.blocks);
        let step = calls.flat_map(|b| &b.insts).find_map(|i| match &i.op {
            InstOp::Call(CallTarget::Node(id), _) => written.get(id),
            _ => None,
        });
        let at = |name: &String| match name.starts_with('#') {
            true => name.clone(),
            false => format!("@{name}"),
        };
        let name = written.get(&callee.id).or(step).map(at);
        let name = name.unwrap_or_else(|| self.module.label(&callee.id));
        format!("{caller} breaks the precondition of {name}")
    }

    fn fail(
        &mut self,
        node: &Node,
        code: &str,
        message: impl Into<String>,
        coord: Coord,
        operands: &[Operand],
        state: &RegionState<'_>,
    ) -> Diagnostic {
        if let Some(top) = self.frames.last_mut() {
            top.region = state.region_name;
            top.block = state.cur_block as u32;
            top.reg = coord.reg;
        }
        self.record_event(TraceEvent::Failure {
            node_id: node.id.to_hex(),
            code: code.to_owned(),
            coord: coord.clone(),
        });

        let op_witnesses: Vec<OperandWitness> = operands
            .iter()
            .map(|op| {
                let val = state.read(&self.call_args_stack, op);
                OperandWitness {
                    reference: op.to_wire_label(),
                    ty: val.runtime_type().to_json(),
                    value: val.to_json(),
                }
            })
            .collect();

        let entry_slice =
            &self.call_args_stack[state.params_start..state.params_start + state.params_len];
        let witness = FailureWitness {
            entry_args: entry_slice.iter().map(RuntimeValue::to_json).collect(),
            operands: op_witnesses,
            frame_locals: state.snapshot_locals(&self.call_args_stack),
            call_stack: self.build_stack_witness(),
        };

        Diagnostic::error(code, message)
            .node(node.id.to_hex())
            .alias_opt(self.module.primary_alias(&node.id))
            .at_coord(coord)
            .with_witness(witness)
    }

    fn eval_region(
        &mut self,
        node: &Node,
        region: &Region,
        region_name: &'static str,
        params_range: (usize, usize),
        ret_val: Option<&RuntimeValue>,
        caller_dec_for_self: Option<i64>,
    ) -> Result<RuntimeValue, Diagnostic> {
        let (params_start, params_len) = params_range;
        let reg_len = region.register_count();
        let mut regs = self.reg_pool.pop().unwrap_or_default();
        regs.clear();
        regs.resize(reg_len, None);
        let mut block_params = self.bparam_pool.pop().unwrap_or_default();
        block_params.clear();
        let mut scratch_params = self.bparam_pool.pop().unwrap_or_default();
        scratch_params.clear();

        let mut state = RegionState {
            region_name,
            params_start,
            params_len,
            ret_val,
            block_params,
            regs,
            cur_block: 0,
        };

        let has_loop_dec = region.blocks.iter().any(|b| b.is_loop && b.dec.is_some());
        let dom = if has_loop_dec {
            Some(
                self.dom_cache
                    .entry((node.id, region_name))
                    .or_insert_with(|| Rc::new(compute_region_dominators(region)))
                    .clone(),
            )
        } else {
            None
        };
        let mut loop_last_dec: Vec<Option<i64>> = if has_loop_dec {
            vec![None; region.blocks.len()]
        } else {
            Vec::new()
        };
        let mut prev_block: Option<usize> = None;

        loop {
            let b_idx = state.cur_block;
            let block = &region.blocks[b_idx];
            if self.config.record_trace {
                self.record_event(TraceEvent::Block {
                    node_id: node.id.to_hex(),
                    region: region_name.to_owned(),
                    block: b_idx as u32,
                    block_args: state
                        .block_params
                        .iter()
                        .map(RuntimeValue::to_json)
                        .collect(),
                });
            }

            // Execute flat SSA instructions in block
            for inst in &block.insts {
                self.tick(node, || state.inst_coord(inst), &state)?;
                let val = self.exec_inst(node, region, inst, &state, caller_dec_for_self)?;
                state.regs[inst.dst as usize] = Some(val);
            }

            // Enforce loop invariant & decreasing variant on loop headers
            let bcoord = || Coord::block(region_name, b_idx as u32);
            if let Some(inv_op) = &block.inv {
                if state.read(&self.call_args_stack, inv_op) == RuntimeValue::Bool(false) {
                    return Err(self.fail(
                        node,
                        "E_LOOP_INVARIANT",
                        format!("loop invariant failed at block b{b_idx}"),
                        bcoord(),
                        std::slice::from_ref(inv_op),
                        &state,
                    ));
                }
            }
            if block.is_loop {
                if let Some(dec_op) = &block.dec {
                    let RuntimeValue::I64(curr_dec) = state.read(&self.call_args_stack, dec_op)
                    else {
                        return Err(self.fail(
                            node,
                            "E_RUNTIME",
                            "non-i64 loop decreasing measure",
                            bcoord(),
                            &[],
                            &state,
                        ));
                    };
                    if let Some(p_idx) = prev_block {
                        let is_own_back_edge = dom
                            .as_ref()
                            .and_then(|d| d.get(p_idx))
                            .is_some_and(|dset| dset.contains(&b_idx));
                        if is_own_back_edge {
                            // True dominating loop back-edge re-entry: must satisfy 0 <= curr_dec < prev_dec
                            if curr_dec < 0 {
                                return Err(self
                                    .fail(
                                        node,
                                        "E_DEC_NEGATIVE",
                                        format!(
                                            "loop variant at b{b_idx} became negative ({curr_dec}) on back-edge from b{p_idx}"
                                        ),
                                        bcoord(),
                                        std::slice::from_ref(dec_op),
                                        &state,
                                    )
                                    .detail("curr_dec", curr_dec));
                            }
                            if let Some(prev_dec) = loop_last_dec[b_idx] {
                                if curr_dec >= prev_dec {
                                    return Err(self
                                        .fail(
                                            node,
                                            "E_DEC_NOT_DECREASING",
                                            format!(
                                                "loop variant at b{b_idx} did not decrease ({prev_dec} -> {curr_dec})"
                                            ),
                                            bcoord(),
                                            std::slice::from_ref(dec_op),
                                            &state,
                                        )
                                        .detail("prev_dec", prev_dec)
                                        .detail("curr_dec", curr_dec));
                                }
                            }
                        }
                    }
                    loop_last_dec[b_idx] = Some(curr_dec);
                }
            }

            // Execute block terminator
            let tcoord = || Coord::term(region_name, b_idx as u32, block.term.name());
            self.tick(node, tcoord, &state)?;
            match &block.term {
                Terminator::Ret(op) => {
                    let ret = state.read(&self.call_args_stack, op);
                    state.regs.clear();
                    self.reg_pool.push(state.regs);
                    state.block_params.clear();
                    self.bparam_pool.push(state.block_params);
                    scratch_params.clear();
                    self.bparam_pool.push(scratch_params);
                    return Ok(ret);
                }
                Terminator::Jmp(target) => {
                    scratch_params.clear();
                    for a in &target.args {
                        scratch_params.push(state.read(&self.call_args_stack, a));
                    }
                    prev_block = Some(b_idx);
                    std::mem::swap(&mut state.block_params, &mut scratch_params);
                    state.cur_block = target.block as usize;
                }
                Terminator::Br {
                    cond,
                    then_target,
                    else_target,
                } => {
                    let target = match cond {
                        Operand::Bool(true) => then_target,
                        Operand::Bool(false) => else_target,
                        _ => match state.read_ref(&self.call_args_stack, cond) {
                            Some(RuntimeValue::Bool(true)) => then_target,
                            Some(RuntimeValue::Bool(false)) => else_target,
                            _ => {
                                return Err(self.fail(
                                    node,
                                    "E_RUNTIME",
                                    "non-bool branch condition",
                                    tcoord(),
                                    std::slice::from_ref(cond),
                                    &state,
                                ));
                            }
                        },
                    };
                    scratch_params.clear();
                    for a in &target.args {
                        scratch_params.push(state.read(&self.call_args_stack, a));
                    }
                    prev_block = Some(b_idx);
                    std::mem::swap(&mut state.block_params, &mut scratch_params);
                    state.cur_block = target.block as usize;
                }
                Terminator::Match { scrutinee, arms } => {
                    let (tag, payload_val) = match state.read_ref(&self.call_args_stack, scrutinee)
                    {
                        Some(RuntimeValue::Sum { tag, payload, .. }) => (*tag, (**payload).clone()),
                        _ => {
                            return Err(self.fail(
                                node,
                                "E_RUNTIME",
                                "non-sum match scrutinee",
                                tcoord(),
                                std::slice::from_ref(scrutinee),
                                &state,
                            ));
                        }
                    };
                    let Some(target) = arms.get(tag as usize) else {
                        return Err(self.fail(
                            node,
                            "E_RUNTIME",
                            format!("match tag {tag} out of arms range"),
                            tcoord(),
                            std::slice::from_ref(scrutinee),
                            &state,
                        ));
                    };
                    scratch_params.clear();
                    scratch_params.push(payload_val);
                    for a in &target.args {
                        scratch_params.push(state.read(&self.call_args_stack, a));
                    }
                    prev_block = Some(b_idx);
                    std::mem::swap(&mut state.block_params, &mut scratch_params);
                    state.cur_block = target.block as usize;
                }
                Terminator::Trap(reason) => {
                    return Err(self
                        .fail(
                            node,
                            "E_TRAP",
                            format!("executed explicit trap: {reason}"),
                            tcoord(),
                            &[],
                            &state,
                        )
                        .detail("reason", reason.clone()));
                }
            }
        }
    }

    fn exec_inst(
        &mut self,
        node: &Node,
        region: &Region,
        inst: &Inst,
        state: &RegionState<'_>,
        caller_dec_for_self: Option<i64>,
    ) -> Result<RuntimeValue, Diagnostic> {
        let coord = || state.inst_coord(inst);
        let args_stack = &self.call_args_stack;
        let i64_val = |op: &Operand| -> i64 {
            match op {
                Operand::I64(n) => *n,
                _ => match state.read_ref(args_stack, op) {
                    Some(RuntimeValue::I64(n)) => *n,
                    other => panic!("typechecked VM expected i64, got {other:?}"),
                },
            }
        };
        let bool_val = |op: &Operand| -> bool {
            match op {
                Operand::Bool(b) => *b,
                _ => match state.read_ref(args_stack, op) {
                    Some(RuntimeValue::Bool(b)) => *b,
                    other => panic!("typechecked VM expected bool, got {other:?}"),
                },
            }
        };

        match &inst.op {
            InstOp::ConstStr(s) => Ok(RuntimeValue::str(s.clone())),
            InstOp::ConstBytes(b) => Ok(RuntimeValue::bytes(b.clone())),
            InstOp::Copy(a) => Ok(state.read(args_stack, a)),

            InstOp::Add(a, b) => i64_val(a)
                .checked_add(i64_val(b))
                .map(RuntimeValue::I64)
                .ok_or_else(|| {
                    self.fail(
                        node,
                        "E_OVERFLOW",
                        "signed 64-bit integer overflow in 'add'",
                        coord(),
                        &[a.clone(), b.clone()],
                        state,
                    )
                }),
            InstOp::Sub(a, b) => i64_val(a)
                .checked_sub(i64_val(b))
                .map(RuntimeValue::I64)
                .ok_or_else(|| {
                    self.fail(
                        node,
                        "E_OVERFLOW",
                        "signed 64-bit integer overflow in 'sub'",
                        coord(),
                        &[a.clone(), b.clone()],
                        state,
                    )
                }),
            InstOp::Mul(a, b) => i64_val(a)
                .checked_mul(i64_val(b))
                .map(RuntimeValue::I64)
                .ok_or_else(|| {
                    self.fail(
                        node,
                        "E_OVERFLOW",
                        "signed 64-bit integer overflow in 'mul'",
                        coord(),
                        &[a.clone(), b.clone()],
                        state,
                    )
                }),
            InstOp::Neg(a) => i64_val(a)
                .checked_neg()
                .map(RuntimeValue::I64)
                .ok_or_else(|| {
                    self.fail(
                        node,
                        "E_OVERFLOW",
                        "signed 64-bit integer overflow in 'neg' (i64::MIN)",
                        coord(),
                        std::slice::from_ref(a),
                        state,
                    )
                }),
            InstOp::Div(a, b) => {
                let lhs = i64_val(a);
                let rhs = i64_val(b);
                if rhs == 0 {
                    return Err(self.fail(
                        node,
                        "E_DIV_ZERO",
                        "integer division by zero in 'div'",
                        coord(),
                        &[a.clone(), b.clone()],
                        state,
                    ));
                }
                lhs.checked_div(rhs).map(RuntimeValue::I64).ok_or_else(|| {
                    self.fail(
                        node,
                        "E_OVERFLOW",
                        "signed 64-bit integer overflow in 'div' (i64::MIN / -1)",
                        coord(),
                        &[a.clone(), b.clone()],
                        state,
                    )
                })
            }
            InstOp::Mod(a, b) => {
                let lhs = i64_val(a);
                let rhs = i64_val(b);
                if rhs == 0 {
                    return Err(self.fail(
                        node,
                        "E_DIV_ZERO",
                        "integer division by zero in 'mod'",
                        coord(),
                        &[a.clone(), b.clone()],
                        state,
                    ));
                }
                lhs.checked_rem(rhs).map(RuntimeValue::I64).ok_or_else(|| {
                    self.fail(
                        node,
                        "E_OVERFLOW",
                        "signed 64-bit integer overflow in 'mod' (i64::MIN % -1)",
                        coord(),
                        &[a.clone(), b.clone()],
                        state,
                    )
                })
            }

            InstOp::WAdd(a, b) => Ok(RuntimeValue::I64(i64_val(a).wrapping_add(i64_val(b)))),
            InstOp::WSub(a, b) => Ok(RuntimeValue::I64(i64_val(a).wrapping_sub(i64_val(b)))),
            InstOp::WMul(a, b) => Ok(RuntimeValue::I64(i64_val(a).wrapping_mul(i64_val(b)))),
            InstOp::BitAnd(a, b) => Ok(RuntimeValue::I64(i64_val(a) & i64_val(b))),
            InstOp::BitOr(a, b) => Ok(RuntimeValue::I64(i64_val(a) | i64_val(b))),
            InstOp::BitXor(a, b) => Ok(RuntimeValue::I64(i64_val(a) ^ i64_val(b))),
            InstOp::Shl(a, b) => {
                let shift = (i64_val(b) as u32) & 63;
                Ok(RuntimeValue::I64(i64_val(a).wrapping_shl(shift)))
            }
            InstOp::Shr(a, b) => {
                let shift = (i64_val(b) as u32) & 63;
                Ok(RuntimeValue::I64(i64_val(a).wrapping_shr(shift)))
            }
            InstOp::UShr(a, b) => {
                let shift = (i64_val(b) as u32) & 63;
                Ok(RuntimeValue::I64(
                    ((i64_val(a) as u64).wrapping_shr(shift)) as i64,
                ))
            }

            InstOp::Eq(a, b) => Ok(RuntimeValue::Bool(state.eq_operands(args_stack, a, b))),
            InstOp::Ne(a, b) => Ok(RuntimeValue::Bool(!state.eq_operands(args_stack, a, b))),
            InstOp::Lt(a, b) => Ok(RuntimeValue::Bool(i64_val(a) < i64_val(b))),
            InstOp::Le(a, b) => Ok(RuntimeValue::Bool(i64_val(a) <= i64_val(b))),
            InstOp::Gt(a, b) => Ok(RuntimeValue::Bool(i64_val(a) > i64_val(b))),
            InstOp::Ge(a, b) => Ok(RuntimeValue::Bool(i64_val(a) >= i64_val(b))),

            InstOp::Not(a) => Ok(RuntimeValue::Bool(!bool_val(a))),
            InstOp::And(a, b) => Ok(RuntimeValue::Bool(bool_val(a) && bool_val(b))),
            InstOp::Or(a, b) => Ok(RuntimeValue::Bool(bool_val(a) || bool_val(b))),
            InstOp::Sel(c, t, f) => {
                if bool_val(c) {
                    Ok(state.read(args_stack, t))
                } else {
                    Ok(state.read(args_stack, f))
                }
            }

            InstOp::Tup(ops) => {
                if ops.is_empty() {
                    Ok(RuntimeValue::Unit)
                } else {
                    Ok(RuntimeValue::tuple(
                        ops.iter().map(|o| state.read(args_stack, o)).collect(),
                    ))
                }
            }
            InstOp::Proj(idx, tup) => match state.read_ref(args_stack, tup) {
                Some(RuntimeValue::Tuple(items)) => Ok(items[*idx as usize].clone()),
                _ => unreachable!("checked tuple"),
            },
            InstOp::Inj(idx, ty, val) => Ok(RuntimeValue::sum(
                *idx,
                ty.canonicalize(),
                state.read(args_stack, val),
            )),

            InstOp::StrLen(s) => match state.read_ref(args_stack, s) {
                Some(RuntimeValue::Str(text)) => Ok(RuntimeValue::I64(text.len() as i64)),
                _ => unreachable!(),
            },
            InstOp::BytesLen(b) => match state.read_ref(args_stack, b) {
                Some(RuntimeValue::Bytes(bytes)) => Ok(RuntimeValue::I64(bytes.len() as i64)),
                _ => unreachable!(),
            },
            InstOp::StrConcat(a, b) => {
                match (state.read(args_stack, a), state.read_ref(args_stack, b)) {
                    (RuntimeValue::Str(mut left), Some(RuntimeValue::Str(right))) => {
                        self.text_fits(node, coord, left.len() + right.len())?;
                        Rc::make_mut(&mut left).push_str(right);
                        Ok(RuntimeValue::Str(left))
                    }
                    _ => unreachable!(),
                }
            }
            InstOp::BytesConcat(a, b) => {
                match (state.read(args_stack, a), state.read_ref(args_stack, b)) {
                    (RuntimeValue::Bytes(mut left), Some(RuntimeValue::Bytes(right))) => {
                        self.text_fits(node, coord, left.len() + right.len())?;
                        Rc::make_mut(&mut left).extend_from_slice(right);
                        Ok(RuntimeValue::Bytes(left))
                    }
                    _ => unreachable!(),
                }
            }
            InstOp::StrSlice(s, lo, hi) => {
                let Some(RuntimeValue::Str(text)) = state.read_ref(args_stack, s) else {
                    unreachable!()
                };
                let l = i64_val(lo);
                let h = i64_val(hi);
                if l < 0 || h < l || (h as usize) > text.len() {
                    return Ok(RuntimeValue::option_none_str());
                }
                match text.get((l as usize)..(h as usize)) {
                    Some(sub) => Ok(RuntimeValue::option_some_str(sub.to_owned())),
                    None => Ok(RuntimeValue::option_none_str()),
                }
            }
            InstOp::BytesSlice(b, lo, hi) => {
                let Some(RuntimeValue::Bytes(bytes)) = state.read_ref(args_stack, b) else {
                    unreachable!()
                };
                let l = i64_val(lo);
                let h = i64_val(hi);
                if l < 0 || h < l || (h as usize) > bytes.len() {
                    return Ok(RuntimeValue::option_none_bytes());
                }
                Ok(RuntimeValue::option_some_bytes(
                    bytes[(l as usize)..(h as usize)].to_vec(),
                ))
            }
            InstOp::ByteAt(b, idx) => {
                let Some(RuntimeValue::Bytes(bytes)) = state.read_ref(args_stack, b) else {
                    unreachable!()
                };
                let i = i64_val(idx);
                if i < 0 || (i as usize) >= bytes.len() {
                    Ok(RuntimeValue::option_none_i64())
                } else {
                    Ok(RuntimeValue::option_some_u8(bytes[i as usize]))
                }
            }
            InstOp::StrToBytes(s) => match state.read_ref(args_stack, s) {
                Some(RuntimeValue::Str(text)) => Ok(RuntimeValue::bytes(text.as_bytes().to_vec())),
                _ => unreachable!(),
            },
            InstOp::BytesToStr(b) => match state.read_ref(args_stack, b) {
                Some(RuntimeValue::Bytes(bytes)) => match std::str::from_utf8(bytes) {
                    Ok(s) => Ok(RuntimeValue::option_some_str(s.to_owned())),
                    Err(_) => Ok(RuntimeValue::option_none_str()),
                },
                _ => unreachable!(),
            },

            InstOp::ListNew(ty) => Ok(RuntimeValue::List(
                Rc::new(ty.canonicalize()),
                PersistentList::new(),
            )),
            InstOp::ListOf(ty, ops) => Ok(RuntimeValue::list(
                ty.canonicalize(),
                ops.iter().map(|o| state.read(args_stack, o)).collect(),
            )),
            InstOp::ListLen(xs) => match state.read_ref(args_stack, xs) {
                Some(RuntimeValue::List(_, items)) => Ok(RuntimeValue::I64(items.len() as i64)),
                _ => unreachable!(),
            },
            InstOp::ListPush(xs, v) => match state.read(args_stack, xs) {
                RuntimeValue::List(ty, mut items) => {
                    items.push(state.read(args_stack, v));
                    Ok(RuntimeValue::List(ty, items))
                }
                _ => unreachable!(),
            },
            InstOp::ListGet(xs, idx) => match state.read_ref(args_stack, xs) {
                Some(RuntimeValue::List(ty, items)) => {
                    let i = i64_val(idx);
                    if i < 0 {
                        Ok(RuntimeValue::option_none((**ty).clone()))
                    } else if let Some(elem) = items.get(i as usize) {
                        Ok(RuntimeValue::option_some((**ty).clone(), elem.clone()))
                    } else {
                        Ok(RuntimeValue::option_none((**ty).clone()))
                    }
                }
                _ => unreachable!(),
            },
            InstOp::ListSet(xs, idx, v) => match state.read(args_stack, xs) {
                RuntimeValue::List(ty, mut items) => {
                    let i = i64_val(idx);
                    let list_ty = Type::List(Box::new((*ty).clone()));
                    if i < 0 || !items.set(i as usize, state.read(args_stack, v)) {
                        Ok(RuntimeValue::option_none(list_ty))
                    } else {
                        Ok(RuntimeValue::option_some(
                            list_ty,
                            RuntimeValue::List(ty, items),
                        ))
                    }
                }
                _ => unreachable!(),
            },

            InstOp::MapNew(k, v) => Ok(RuntimeValue::map(
                k.canonicalize(),
                v.canonicalize(),
                BTreeMap::new(),
            )),
            InstOp::MapLen(m) => match state.read_ref(args_stack, m) {
                Some(RuntimeValue::Map(_, _, entries)) => {
                    Ok(RuntimeValue::I64(entries.len() as i64))
                }
                _ => unreachable!(),
            },
            InstOp::MapGet(m, k) => match state.read_ref(args_stack, m) {
                Some(RuntimeValue::Map(_, vty, entries)) => {
                    let key = state.read(args_stack, k);
                    match entries.get(&key) {
                        Some(val) => Ok(RuntimeValue::option_some((**vty).clone(), val.clone())),
                        None => Ok(RuntimeValue::option_none((**vty).clone())),
                    }
                }
                _ => unreachable!(),
            },
            InstOp::MapPut(m, k, v) => match state.read(args_stack, m) {
                RuntimeValue::Map(kty, vty, mut entries) => {
                    Rc::make_mut(&mut entries)
                        .insert(state.read(args_stack, k), state.read(args_stack, v));
                    Ok(RuntimeValue::Map(kty, vty, entries))
                }
                _ => unreachable!(),
            },
            InstOp::MapDel(m, k) => match state.read(args_stack, m) {
                RuntimeValue::Map(kty, vty, mut entries) => {
                    let key = state.read(args_stack, k);
                    Rc::make_mut(&mut entries).remove(&key);
                    Ok(RuntimeValue::Map(kty, vty, entries))
                }
                _ => unreachable!(),
            },
            InstOp::MapKeys(m) => match state.read_ref(args_stack, m) {
                Some(RuntimeValue::Map(kty, _, entries)) => Ok(RuntimeValue::List(
                    kty.clone(),
                    PersistentList::from_vec(entries.keys().cloned().collect()),
                )),
                _ => unreachable!(),
            },

            InstOp::Call(target, arg_ops) => {
                let (callee, is_same_scc) = match target {
                    CallTarget::SelfNode => (node, true),
                    CallTarget::Scc(idx) => {
                        let id = node.scc_members[*idx as usize];
                        (&self.module.nodes[&id], true)
                    }
                    CallTarget::Node(id) => {
                        let c = &self.module.nodes[id];
                        let same_scc = *id == node.id || node.scc_members.contains(id);
                        (c, same_scc)
                    }
                };
                if let Some(top) = self.frames.last_mut() {
                    top.region = state.region_name;
                    top.block = state.cur_block as u32;
                    top.reg = Some(inst.dst);
                }
                let args_start = self.call_args_stack.len();
                self.call_args_stack.reserve(arg_ops.len());
                for o in arg_ops {
                    let val = state.read(&self.call_args_stack, o);
                    self.call_args_stack.push(val);
                }
                let caller_dec = if is_same_scc {
                    caller_dec_for_self
                } else {
                    None
                };
                self.invoke_fn(
                    callee,
                    args_start,
                    arg_ops.len(),
                    caller_dec,
                    Some((node, inst, state, arg_ops)),
                )
            }

            InstOp::Emit(a) => {
                if !self.config.allowed_capabilities.contains(&Effect::IoOut) {
                    return Err(self
                        .fail(
                            node,
                            "E_CAPABILITY",
                            "runtime capability 'io.out' was not granted (pass --allow-io)",
                            coord(),
                            std::slice::from_ref(a),
                            state,
                        )
                        .detail("capability", "io.out"));
                }
                let disp = state.read(&self.call_args_stack, a).display();
                self.output.push_str(&disp);
                self.output.push('\n');
                Ok(RuntimeValue::Unit)
            }
            InstOp::ClockNow | InstOp::RandI64 => {
                let (kind, effect) = match &inst.op {
                    InstOp::ClockNow => ("clock", Effect::Clock),
                    _ => ("rand", Effect::Rand),
                };
                let message = match self.mocks.next(kind) {
                    Some(Ok(value)) => return Ok(RuntimeValue::I64(value)),
                    Some(Err(message)) => message,
                    None if self.config.allowed_capabilities.contains(&effect) => {
                        return Ok(RuntimeValue::I64(0));
                    }
                    None => format!("capability '{kind}' not granted and no test mock provided"),
                };
                let failure = self.fail(node, "E_CAPABILITY", message, coord(), &[], state);
                Err(failure.detail("capability", kind))
            }
            InstOp::FsRead(key_op) => {
                let RuntimeValue::Str(key) = state.read(&self.call_args_stack, key_op) else {
                    unreachable!()
                };
                if !self.mocks.mocks.fs.is_empty() {
                    return Ok(match self.mocks.fs_read(key.as_str()) {
                        Some(blob) => RuntimeValue::option_some_bytes(blob.clone()),
                        None => RuntimeValue::option_none_bytes(),
                    });
                }
                if !self.config.allowed_capabilities.contains(&Effect::FsRead) {
                    return Err(self
                        .fail(
                            node,
                            "E_CAPABILITY",
                            "capability 'fs.read' not granted and no test mock provided",
                            coord(),
                            std::slice::from_ref(key_op),
                            state,
                        )
                        .detail("capability", "fs.read"));
                }
                Ok(RuntimeValue::option_none_bytes())
            }
            InstOp::NetCall(ep_op, payload_op) => {
                let RuntimeValue::Str(ep) = state.read(&self.call_args_stack, ep_op) else {
                    unreachable!()
                };
                if !self.mocks.mocks.net.is_empty() {
                    let sum_ty = Type::Sum(vec![Type::Str, Type::Bytes]);
                    return Ok(match self.mocks.mocks.net.get(ep.as_str()) {
                        Some(blob) => {
                            RuntimeValue::sum(1, sum_ty, RuntimeValue::bytes(blob.clone()))
                        }
                        None => RuntimeValue::sum(
                            0,
                            sum_ty,
                            RuntimeValue::str(format!("unmocked endpoint '{ep}'")),
                        ),
                    });
                }
                Err(self
                    .fail(
                        node,
                        "E_CAPABILITY",
                        "capability 'net' not granted and no test mock provided",
                        coord(),
                        &[ep_op.clone(), payload_op.clone()],
                        state,
                    )
                    .detail("capability", "net"))
            }
            InstOp::FsWrite(_, _, _) | InstOp::FsRename(_, _) | InstOp::FsRemove(_) => {
                let sum_ty = Type::Sum(vec![Type::Str, Type::Bool]);
                let args: Vec<RuntimeValue> = inst
                    .op
                    .operands()
                    .into_iter()
                    .map(|o| state.read(&self.call_args_stack, o))
                    .collect();
                let done = if !self.mocks.mocks.fs.is_empty() {
                    let text = |i: usize| match &args[i] {
                        RuntimeValue::Str(s) => s.to_string(),
                        _ => unreachable!(),
                    };
                    self.mocks.fs_change(match &inst.op {
                        InstOp::FsWrite(_, _, _) => match (&args[1], &args[2]) {
                            (RuntimeValue::Bytes(b), RuntimeValue::Bool(r)) => {
                                FsChange::Write(text(0), b.to_vec(), *r)
                            }
                            _ => unreachable!(),
                        },
                        InstOp::FsRename(_, _) => FsChange::Rename(text(0), text(1)),
                        _ => FsChange::Remove(text(0)),
                    })
                } else if self.config.allowed_capabilities.contains(&Effect::FsWrite) {
                    Err("E_IO: this VM has no file system")
                } else {
                    let ops: Vec<Operand> = inst.op.operands().into_iter().cloned().collect();
                    return Err(self
                        .fail(
                            node,
                            "E_CAPABILITY",
                            "capability 'fs.write' not granted and no test mock provided",
                            coord(),
                            &ops,
                            state,
                        )
                        .detail("capability", "fs.write"));
                };
                Ok(match done {
                    Ok(b) => RuntimeValue::sum(1, sum_ty, RuntimeValue::Bool(b)),
                    Err(e) => RuntimeValue::sum(0, sum_ty, RuntimeValue::str(e.to_owned())),
                })
            }

            InstOp::Assert(cond_op) => {
                if bool_val(cond_op) {
                    return Ok(RuntimeValue::Unit);
                }
                // Automatic Assertion Decomposition: if `cond_op` is `%r`, inspect its defining
                // comparison instruction so the AI sees both evaluated operands (e.g., actual vs expected)!
                let mut witness_ops = vec![cond_op.clone()];
                let mut pred_name: Option<&str> = None;
                if let Operand::Reg(r) = cond_op {
                    let def_inst = region
                        .blocks
                        .iter()
                        .flat_map(|b| b.insts.iter())
                        .find(|cand| cand.dst == *r);
                    if let Some(def_inst) = def_inst {
                        pred_name = Some(def_inst.op.opcode_name());
                        witness_ops = def_inst.op.operands().into_iter().cloned().collect();
                    }
                }
                let mut diag = self.fail(
                    node,
                    "E_TEST_ASSERT",
                    "test assertion evaluated to false",
                    coord(),
                    &witness_ops,
                    state,
                );
                if let Some(p) = pred_name {
                    diag = diag.detail("predicate", p);
                }
                Err(diag)
            }

            InstOp::Hole { hole_id, ty, hints } => Err(self
                .fail(
                    node,
                    "E_HOLE_REACHED",
                    format!("execution reached unfilled typed hole ?{hole_id} (expected {ty})"),
                    coord(),
                    hints,
                    state,
                )
                .detail("hole_id", *hole_id)
                .detail("expected_type", ty.to_json())),
        }
    }

    fn invoke_fn(
        &mut self,
        callee: &Node,
        args_start: usize,
        args_len: usize,
        caller_dec: Option<i64>,
        caller_site: Option<(&Node, &Inst, &RegionState<'_>, &[Operand])>,
    ) -> Result<RuntimeValue, Diagnostic> {
        let stack_ends = here() < self.config.stack_floor;
        if self.frames.len() >= self.config.max_depth || stack_ends {
            if stack_ends {
                self.config.max_depth = self.frames.len();
            }
            self.call_args_stack.truncate(args_start);
            if let Some((c_node, c_inst, c_state, c_ops)) = caller_site {
                return Err(self
                    .fail(
                        c_node,
                        "E_RESOURCE",
                        format!("call depth exceeded {}", self.config.max_depth),
                        c_state.inst_coord(c_inst),
                        c_ops,
                        c_state,
                    )
                    .detail("resource", "call_depth")
                    .detail("limit", self.config.max_depth));
            }
            return Err(Diagnostic::error(
                "E_RESOURCE",
                format!("call depth exceeded {}", self.config.max_depth),
            )
            .detail("resource", "call_depth")
            .detail("limit", self.config.max_depth));
        }

        let depth = self.frames.len();
        if self.config.record_trace {
            let args_json: Vec<Value> = self.call_args_stack[args_start..args_start + args_len]
                .iter()
                .map(RuntimeValue::to_json)
                .collect();
            self.record_event(TraceEvent::Call {
                depth,
                node_id: callee.id.to_hex(),
                alias: self.module.primary_alias(&callee.id).map(str::to_owned),
                args: args_json,
            });
        }

        self.frames.push(ActiveFrame {
            node_id: callee.id,
            args_start,
            args_len,
            region: "entry",
            block: 0,
            reg: None,
        });

        let callee_is_proven = matches!(
            self.module.certs.get(&callee.id),
            Some(VerificationCert::Proven { .. })
        );
        let caller_is_proven = caller_site.is_some_and(|(c_node, _, _, _)| {
            matches!(
                self.module.certs.get(&c_node.id),
                Some(VerificationCert::Proven { .. })
            )
        });
        let elide_pre =
            self.config.trust_verified_contracts && callee_is_proven && caller_is_proven;
        let elide_post = self.config.trust_verified_contracts && callee_is_proven;

        let outcome = (|| -> Result<RuntimeValue, Diagnostic> {
            // 1. Precondition check
            if !elide_pre {
                if let Some(pre) = &callee.pre {
                    self.in_contract_depth += 1;
                    let pre_res =
                        self.eval_region(callee, pre, "pre", (args_start, args_len), None, None);
                    self.in_contract_depth -= 1;
                    let ok = pre_res?;
                    if ok == RuntimeValue::Bool(false) {
                        let dummy = RegionState::empty_entry("pre", args_start, args_len);
                        let args_json: Vec<Value> = self.call_args_stack
                            [args_start..args_start + args_len]
                            .iter()
                            .map(RuntimeValue::to_json)
                            .collect();
                        let message = self.broken_precondition(callee);
                        return Err(self
                            .fail(
                                callee,
                                "E_PRECONDITION",
                                message,
                                Coord::region("pre"),
                                &[],
                                &dummy,
                            )
                            .detail("arguments", Value::Array(args_json)));
                    }
                }
            }

            // 2. Termination variant (`dec`) check across recursive/SCC edges
            let my_dec = if let Some(dec_reg) = &callee.dec {
                self.in_contract_depth += 1;
                let dec_res =
                    self.eval_region(callee, dec_reg, "dec", (args_start, args_len), None, None);
                self.in_contract_depth -= 1;
                let val = dec_res?;
                let RuntimeValue::I64(d) = val else {
                    unreachable!("checked i64 dec")
                };
                if let Some(prev_d) = caller_dec {
                    let dummy = RegionState::empty_entry("dec", args_start, args_len);
                    if d < 0 {
                        return Err(self
                            .fail(
                                callee,
                                "E_DEC_NEGATIVE",
                                format!("recursive decreasing variant became negative ({d})"),
                                Coord::region("dec"),
                                &[],
                                &dummy,
                            )
                            .detail("curr_dec", d)
                            .detail("prev_dec", prev_d));
                    }
                    if d >= prev_d {
                        return Err(self
                            .fail(
                                callee,
                                "E_DEC_NOT_DECREASING",
                                format!(
                                    "recursive decreasing variant did not decrease ({prev_d} -> {d})"
                                ),
                                Coord::region("dec"),
                                &[],
                                &dummy,
                            )
                            .detail("prev_dec", prev_d)
                            .detail("curr_dec", d));
                    }
                }
                Some(d)
            } else {
                None
            };

            // 3. Body execution
            let body = callee.body.as_ref().expect("checked body");
            let ret =
                self.eval_region(callee, body, "body", (args_start, args_len), None, my_dec)?;

            // 4. Postcondition check
            if !elide_post {
                if let Some(post) = &callee.post {
                    self.in_contract_depth += 1;
                    let post_res = self.eval_region(
                        callee,
                        post,
                        "post",
                        (args_start, args_len),
                        Some(&ret),
                        None,
                    );
                    self.in_contract_depth -= 1;
                    let ok = post_res?;
                    if ok == RuntimeValue::Bool(false) {
                        let dummy = RegionState::empty_entry("post", args_start, args_len);
                        return Err(self
                            .fail(
                                callee,
                                "E_POSTCONDITION",
                                "function postcondition evaluated to false",
                                Coord::region("post"),
                                &[],
                                &dummy,
                            )
                            .detail("result", ret.to_json()));
                    }
                }
            }

            Ok(ret)
        })();

        self.frames.pop();
        self.call_args_stack.truncate(args_start);
        if self.config.record_trace {
            if let Ok(val) = &outcome {
                self.record_event(TraceEvent::Return {
                    depth,
                    node_id: callee.id.to_hex(),
                    value: val.to_json(),
                });
            }
        }
        outcome
    }

    /// Direct entrypoint to invoke a checked `NodeKind::Fn` on concrete arguments.
    pub fn eval_function(
        &mut self,
        func: &Node,
        args: Vec<RuntimeValue>,
    ) -> Result<RuntimeValue, Diagnostic> {
        let args_start = self.call_args_stack.len();
        let args_len = args.len();
        self.call_args_stack.extend(args);
        self.invoke_fn(func, args_start, args_len, None, None)
    }

    pub fn exec_test(mut self, test: &Node) -> TestResult {
        let name = self
            .module
            .primary_alias(&test.id)
            .map(str::to_owned)
            .unwrap_or_else(|| format!("#{}", &test.id.to_hex()[..12]));

        if !self.config.allow_partial && self.module.has_holes() {
            let diag = Diagnostic::error(
                "E_PARTIAL_MODULE",
                "module contains unfilled typed holes (pass --allow-partial to run non-hole paths)",
            )
            .node(test.id.to_hex())
            .alias_opt(self.module.primary_alias(&test.id));
            return TestResult {
                name,
                node_id: test.id.to_hex(),
                status: "failed".to_owned(),
                steps: 0,
                contract_steps: 0,
                output: String::new(),
                diagnostic: Some(diag),
                trace: None,
                same_as: None,
            };
        }

        self.frames.push(ActiveFrame {
            node_id: test.id,
            args_start: 0,
            args_len: 0,
            region: "body",
            block: 0,
            reg: None,
        });

        let body = test.body.as_ref().expect("checked test body");
        let res = self.eval_region(test, body, "body", (0, 0), None, None);
        self.frames.pop();

        let trace = self.config.record_trace.then_some(self.trace);
        match res {
            Ok(_) => TestResult {
                name,
                node_id: test.id.to_hex(),
                status: "passed".to_owned(),
                steps: self.steps,
                contract_steps: self.contract_steps,
                output: self.output,
                diagnostic: None,
                trace,
                same_as: None,
            },
            Err(diag) => TestResult {
                name,
                node_id: test.id.to_hex(),
                status: "failed".to_owned(),
                steps: self.steps,
                contract_steps: self.contract_steps,
                output: self.output,
                diagnostic: Some(diag),
                trace,
                same_as: None,
            },
        }
    }

    /// Evaluates a `NodeKind::Fn` directly on concrete arguments for verification/counterexample replay.
    /// Distinguishes top-level `pre` rejection (inadmissible candidate input) from genuine body/callee/post failures.
    pub fn eval_function_for_verify(
        mut self,
        func: &Node,
        args: Vec<RuntimeValue>,
    ) -> (FnEvalOutcome, Option<ExecutionTrace>) {
        let args_start = self.call_args_stack.len();
        let args_len = args.len();
        self.call_args_stack.extend(args);
        if let Some(pre) = &func.pre {
            self.frames.push(ActiveFrame {
                node_id: func.id,
                args_start,
                args_len,
                region: "pre",
                block: 0,
                reg: None,
            });
            let pre_res = self.eval_region(func, pre, "pre", (args_start, args_len), None, None);
            self.frames.pop();
            match pre_res {
                Ok(RuntimeValue::Bool(false)) => {
                    self.call_args_stack.truncate(args_start);
                    return (
                        FnEvalOutcome::PreRejected,
                        self.config.record_trace.then_some(self.trace),
                    );
                }
                Ok(_) => {}
                Err(diag) => {
                    self.call_args_stack.truncate(args_start);
                    return (
                        FnEvalOutcome::Failed(diag),
                        self.config.record_trace.then_some(self.trace),
                    );
                }
            }
        }

        let res = self.invoke_fn(func, args_start, args_len, None, None);
        let trace = self.config.record_trace.then_some(self.trace);
        match res {
            Ok(val) => (FnEvalOutcome::Returned(val), trace),
            Err(diag) => (FnEvalOutcome::Failed(diag), trace),
        }
    }
}

struct RegionState<'a> {
    region_name: &'static str,
    params_start: usize,
    params_len: usize,
    ret_val: Option<&'a RuntimeValue>,
    block_params: Vec<RuntimeValue>,
    regs: Vec<Option<RuntimeValue>>,
    cur_block: usize,
}

impl RegionState<'_> {
    fn empty_entry(region_name: &'static str, params_start: usize, params_len: usize) -> Self {
        Self {
            region_name,
            params_start,
            params_len,
            ret_val: None,
            block_params: Vec::new(),
            regs: Vec::new(),
            cur_block: 0,
        }
    }

    fn inst_coord(&self, inst: &Inst) -> Coord {
        Coord::inst(
            self.region_name,
            self.cur_block as u32,
            inst.dst,
            inst.op.opcode_name(),
        )
    }

    fn read_ref<'b>(
        &'b self,
        args_stack: &'b [RuntimeValue],
        op: &Operand,
    ) -> Option<&'b RuntimeValue> {
        match op {
            Operand::Unit | Operand::Bool(_) | Operand::I64(_) => None,
            Operand::Param(i) => Some(&args_stack[self.params_start + (*i as usize)]),
            Operand::Ret => Some(self.ret_val.expect("$ret bound in post")),
            Operand::BlockParam(i) => Some(&self.block_params[*i as usize]),
            Operand::Reg(r) => Some(
                self.regs[*r as usize]
                    .as_ref()
                    .expect("dominating SSA register initialized"),
            ),
        }
    }

    fn read(&self, args_stack: &[RuntimeValue], op: &Operand) -> RuntimeValue {
        match op {
            Operand::Unit => RuntimeValue::Unit,
            Operand::Bool(b) => RuntimeValue::Bool(*b),
            Operand::I64(n) => RuntimeValue::I64(*n),
            Operand::Param(i) => args_stack[self.params_start + (*i as usize)].clone(),
            Operand::Ret => self.ret_val.expect("$ret bound in post").clone(),
            Operand::BlockParam(i) => self.block_params[*i as usize].clone(),
            Operand::Reg(r) => self.regs[*r as usize]
                .as_ref()
                .expect("dominating SSA register initialized")
                .clone(),
        }
    }

    fn eq_operands(&self, args_stack: &[RuntimeValue], a: &Operand, b: &Operand) -> bool {
        match (a, b) {
            (Operand::I64(x), Operand::I64(y)) => x == y,
            (Operand::Bool(x), Operand::Bool(y)) => x == y,
            (Operand::Unit, Operand::Unit) => true,
            (Operand::I64(x), other) | (other, Operand::I64(x)) => {
                matches!(self.read_ref(args_stack, other), Some(RuntimeValue::I64(y)) if x == y)
            }
            (Operand::Bool(x), other) | (other, Operand::Bool(x)) => {
                matches!(self.read_ref(args_stack, other), Some(RuntimeValue::Bool(y)) if x == y)
            }
            (Operand::Unit, other) | (other, Operand::Unit) => {
                matches!(self.read_ref(args_stack, other), Some(RuntimeValue::Unit))
            }
            _ => match (self.read_ref(args_stack, a), self.read_ref(args_stack, b)) {
                (Some(va), Some(vb)) => va == vb,
                _ => false,
            },
        }
    }

    fn snapshot_locals(&self, args_stack: &[RuntimeValue]) -> BTreeMap<String, Value> {
        let mut map = BTreeMap::new();
        let params = &args_stack[self.params_start..self.params_start + self.params_len];
        for (i, v) in params.iter().enumerate() {
            map.insert(format!("${i}"), v.to_json());
        }
        if let Some(ret) = self.ret_val {
            map.insert("$ret".to_owned(), ret.to_json());
        }
        for (i, v) in self.block_params.iter().enumerate() {
            map.insert(format!("^{i}"), v.to_json());
        }
        for (r, v_opt) in self.regs.iter().enumerate() {
            if let Some(v) = v_opt {
                map.insert(format!("%{r}"), v.to_json());
            }
        }
        map
    }
}

/// Runs all `test` declarations in deterministic order (aliased tests sorted by alias first,
/// followed by unaliased tests sorted by `NodeId`).
pub fn run_tests(module: &Module, config: &VmConfig) -> Vec<TestResult> {
    run_selected_tests(module, config, None)
}

/// `results` with an entry of its own for each further name of a test. Tests with the same body are one, which runs once.
pub fn under_all_names(module: &Module, results: Vec<TestResult>) -> Vec<TestResult> {
    let by_id = |r: TestResult| (r.node_id.clone(), r);
    let mut left: BTreeMap<String, TestResult> = results.into_iter().map(by_id).collect();
    let mut ran: BTreeMap<NodeId, (String, String)> = BTreeMap::new();
    let mut all = Vec::new();
    for (name, id) in &module.aliases {
        if let Some((first, status)) = ran.get(id) {
            all.push(TestResult {
                name: name.clone(),
                node_id: id.to_hex(),
                status: status.clone(),
                steps: 0,
                contract_steps: 0,
                output: String::new(),
                diagnostic: None,
                trace: None,
                same_as: Some(first.clone()),
            });
        } else if let Some(result) = left.remove(&id.to_hex()) {
            ran.insert(*id, (result.name.clone(), result.status.clone()));
            all.push(result);
        }
    }
    all.extend(left.into_values());
    all
}

pub fn run_selected_tests(
    module: &Module,
    config: &VmConfig,
    only_ids: Option<&BTreeSet<NodeId>>,
) -> Vec<TestResult> {
    let mut ordered_tests: Vec<&Node> = Vec::new();
    let mut seen = BTreeSet::new();

    for id in module.aliases.values() {
        if let Some(node) = module.nodes.get(id) {
            if node.kind == NodeKind::Test
                && only_ids.is_none_or(|filter| filter.contains(id))
                && seen.insert(*id)
            {
                ordered_tests.push(node);
            }
        }
    }
    for (id, node) in &module.nodes {
        if node.kind == NodeKind::Test
            && only_ids.is_none_or(|filter| filter.contains(id))
            && seen.insert(*id)
        {
            ordered_tests.push(node);
        }
    }

    let run = |config: &VmConfig| -> Vec<TestResult> {
        let exec =
            |test: &&Node| Vm::new(module, config.clone(), Some(&test.mocks)).exec_test(test);
        ordered_tests.iter().map(exec).collect()
    };
    // Each nested call takes some KiB of the stack, more than the main thread has for a depth above the usual one.
    let usual = VmConfig::pure_default().max_depth;
    if config.max_depth <= usual {
        return run(config);
    }
    let size = config
        .max_depth
        .saturating_mul(16 << 10)
        .clamp(16 << 20, 1 << 30);
    std::thread::scope(|s| {
        let deep = std::thread::Builder::new()
            .stack_size(size)
            .spawn_scoped(s, || {
                let mut config = config.clone();
                config.stack_floor = here() - size + (1 << 20);
                run(&config)
            });
        match deep {
            Ok(t) => t
                .join()
                .unwrap_or_else(|panic| std::panic::resume_unwind(panic)),
            // No memory for such a stack: at least the usual depth works.
            Err(_) => {
                let mut config = config.clone();
                config.max_depth = usual;
                run(&config)
            }
        }
    })
}

/// About where the stack ends now.
#[inline(never)]
fn here() -> usize {
    let mark = 0u8;
    std::ptr::from_ref(std::hint::black_box(&mark)) as usize
}

fn compute_region_dominators(region: &Region) -> Vec<BTreeSet<usize>> {
    let n = region.blocks.len();
    if n == 0 {
        return Vec::new();
    }
    let mut preds: Vec<Vec<usize>> = vec![Vec::new(); n];
    let mut reachable = vec![false; n];
    let mut stack = vec![0usize];
    reachable[0] = true;
    while let Some(u) = stack.pop() {
        for t in region.blocks[u].term.targets() {
            let v = t.block as usize;
            if v < n {
                preds[v].push(u);
                if !reachable[v] {
                    reachable[v] = true;
                    stack.push(v);
                }
            }
        }
    }
    let all_reach: BTreeSet<usize> = (0..n).filter(|&i| reachable[i]).collect();
    let mut dom: Vec<BTreeSet<usize>> = (0..n)
        .map(|i| {
            if i == 0 {
                BTreeSet::from([0])
            } else if reachable[i] {
                all_reach.clone()
            } else {
                BTreeSet::new()
            }
        })
        .collect();
    let mut changed = true;
    while changed {
        changed = false;
        for b in 1..n {
            if !reachable[b] {
                continue;
            }
            let mut reach_preds = preds[b].iter().copied().filter(|&p| reachable[p]);
            let Some(first_p) = reach_preds.next() else {
                continue;
            };
            let mut new_set = dom[first_p].clone();
            for p in reach_preds {
                new_set.retain(|x| dom[p].contains(x));
            }
            new_set.insert(b);
            if new_set != dom[b] {
                dom[b] = new_set;
                changed = true;
            }
        }
    }
    dom
}
