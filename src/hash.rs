use crate::ir::{
    effects_to_bits, BranchTarget, CallTarget, InstOp, Module, Node, NodeId, NodeKind, Operand,
    Region, Terminator, TestMocks, Type,
};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;

struct HashBuf(Vec<u8>);

impl HashBuf {
    fn new(domain: &[u8]) -> Self {
        Self(domain.to_vec())
    }

    fn u8(&mut self, v: u8) {
        self.0.push(v);
    }

    fn u32(&mut self, v: u32) {
        self.0.extend_from_slice(&v.to_le_bytes());
    }

    fn i64(&mut self, v: i64) {
        self.0.extend_from_slice(&v.to_le_bytes());
    }

    fn bytes(&mut self, b: &[u8]) {
        self.u32(b.len() as u32);
        self.0.extend_from_slice(b);
    }

    fn str(&mut self, s: &str) {
        self.bytes(s.as_bytes());
    }

    fn ty(&mut self, ty: &Type) {
        match ty.canonicalize() {
            Type::Unit => self.u8(0x00),
            Type::Bool => self.u8(0x01),
            Type::I64 => self.u8(0x02),
            Type::Bytes => self.u8(0x03),
            Type::Str => self.u8(0x04),
            Type::Unknown => self.u8(0xff),
            Type::Tuple(items) => {
                self.u8(0x10);
                self.u32(items.len() as u32);
                for item in &items {
                    self.ty(item);
                }
            }
            Type::Sum(items) => {
                self.u8(0x11);
                self.u32(items.len() as u32);
                for item in &items {
                    self.ty(item);
                }
            }
            Type::List(inner) => {
                self.u8(0x12);
                self.ty(&inner);
            }
            Type::Map(k, v) => {
                self.u8(0x13);
                self.ty(&k);
                self.ty(&v);
            }
        }
    }

    fn operand(&mut self, op: &Operand) {
        match op {
            Operand::Unit => self.u8(0),
            Operand::Bool(b) => {
                self.u8(1);
                self.u8(u8::from(*b));
            }
            Operand::I64(n) => {
                self.u8(2);
                self.i64(*n);
            }
            Operand::Param(i) => {
                self.u8(3);
                self.u32(*i);
            }
            Operand::Ret => self.u8(4),
            Operand::BlockParam(i) => {
                self.u8(5);
                self.u32(*i);
            }
            Operand::Reg(i) => {
                self.u8(6);
                self.u32(*i);
            }
        }
    }

    fn operands(&mut self, ops: &[Operand]) {
        self.u32(ops.len() as u32);
        for op in ops {
            self.operand(op);
        }
    }

    fn opt_operand(&mut self, op: Option<&Operand>) {
        match op {
            None => self.u8(0),
            Some(o) => {
                self.u8(1);
                self.operand(o);
            }
        }
    }

    fn inst_op(&mut self, op: &InstOp) {
        match op {
            InstOp::ConstStr(s) => {
                self.u8(0x01);
                self.str(s);
            }
            InstOp::ConstBytes(b) => {
                self.u8(0x02);
                self.bytes(b);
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
                self.u32(*idx);
                self.operand(a);
            }
            InstOp::Inj(idx, ty, a) => {
                self.u8(0x32);
                self.u32(*idx);
                self.ty(ty);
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
                self.ty(ty);
            }
            InstOp::ListOf(ty, ops) => {
                self.u8(0x51);
                self.ty(ty);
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
                self.ty(k);
                self.ty(v);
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
                        self.0.extend_from_slice(&id.0);
                    }
                    CallTarget::SelfNode => self.u8(1),
                    CallTarget::Scc(idx) => {
                        self.u8(2);
                        self.u32(*idx);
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
                self.u32(*hole_id);
                self.ty(ty);
                self.operands(hints);
            }
        }
    }

    fn branch_target(&mut self, t: &BranchTarget) {
        self.u32(t.block);
        self.operands(&t.args);
    }

    fn terminator(&mut self, term: &Terminator) {
        match term {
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
                self.u32(arms.len() as u32);
                for arm in arms {
                    self.branch_target(arm);
                }
            }
            Terminator::Trap(reason) => {
                self.u8(4);
                self.str(reason);
            }
        }
    }

    fn opt_region(&mut self, region: Option<&Region>) {
        let Some(region) = region else {
            self.u8(0);
            return;
        };
        self.u8(1);
        let canonical = region.canonicalize();
        self.u32(canonical.blocks.len() as u32);
        for block in &canonical.blocks {
            self.u32(block.params.len() as u32);
            for p in &block.params {
                self.ty(p);
            }
            self.u8(u8::from(block.is_loop));
            self.opt_operand(block.inv.as_ref());
            self.opt_operand(block.dec.as_ref());
            self.u32(block.insts.len() as u32);
            for inst in &block.insts {
                self.u32(inst.dst);
                self.inst_op(&inst.op);
            }
            self.terminator(&block.term);
        }
    }

    fn mocks(&mut self, mocks: &TestMocks) {
        match &mocks.clock {
            None => self.u8(0),
            Some(xs) => {
                self.u8(1);
                self.u32(xs.len() as u32);
                for x in xs {
                    self.i64(*x);
                }
            }
        }
        match &mocks.rand {
            None => self.u8(0),
            Some(xs) => {
                self.u8(1);
                self.u32(xs.len() as u32);
                for x in xs {
                    self.i64(*x);
                }
            }
        }
        self.u32(mocks.fs.len() as u32);
        for (k, v) in &mocks.fs {
            self.str(k);
            self.bytes(v);
        }
        self.u32(mocks.net.len() as u32);
        for (k, v) in &mocks.net {
            self.str(k);
            self.bytes(v);
        }
    }
}

/// Serializes the pure alpha-canonical structure of a `Node` (independent of aliases or `id`).
pub fn canonical_node_bytes(node: &Node) -> Vec<u8> {
    let mut buf = HashBuf::new(b"BAIFAI2:STRUCT\0");
    buf.u8(match node.kind {
        NodeKind::Fn => 0,
        NodeKind::Test => 1,
    });
    buf.u32(node.params.len() as u32);
    for p in &node.params {
        buf.ty(p);
    }
    buf.ty(&node.return_type);
    buf.u8(effects_to_bits(&node.effects));
    buf.opt_region(node.dec.as_ref());
    buf.opt_region(node.pre.as_ref());
    buf.opt_region(node.post.as_ref());
    buf.opt_region(node.body.as_ref());
    buf.mocks(&node.mocks);
    buf.0
}

pub fn compute_standalone_node_id(node: &Node) -> NodeId {
    let mut hasher = Sha256::new();
    hasher.update(b"BAIFAI2:NODE\0");
    hasher.update(canonical_node_bytes(node));
    NodeId(hasher.finalize().into())
}

pub fn compute_scc_node_ids(members: &[Node]) -> Vec<NodeId> {
    let mut scc_hasher = Sha256::new();
    scc_hasher.update(b"BAIFAI2:SCC\0");
    scc_hasher.update((members.len() as u32).to_le_bytes());
    for member in members {
        let bytes = canonical_node_bytes(member);
        scc_hasher.update((bytes.len() as u32).to_le_bytes());
        scc_hasher.update(&bytes);
    }
    let scc_id: [u8; 32] = scc_hasher.finalize().into();

    (0..members.len())
        .map(|idx| {
            let mut m_hasher = Sha256::new();
            m_hasher.update(b"BAIFAI2:SCC_MEMBER\0");
            m_hasher.update(scc_id);
            m_hasher.update((idx as u32).to_le_bytes());
            NodeId(m_hasher.finalize().into())
        })
        .collect()
}

/// Verifies that every node's stored `id` in `module` matches its true cryptographic content hash
/// (standalone or mutual-recursion SCC).
pub fn verify_module_hashes(module: &Module) -> Result<(), String> {
    let mut verified_sccs: BTreeMap<Vec<NodeId>, bool> = BTreeMap::new();
    for (id, node) in &module.nodes {
        if node.id != *id {
            return Err(format!(
                "node table key {id} differs from node.id {}",
                node.id
            ));
        }
        if node.scc_members.is_empty() {
            let expected = compute_standalone_node_id(node);
            if expected != *id {
                return Err(format!(
                    "content hash mismatch for standalone node {id}: computed {expected}"
                ));
            }
        } else {
            if node.scc_members.len() < 2 {
                return Err(format!("invalid singleton scc_members on node {id}"));
            }
            // Only the members are hashed, so a node outside its own list would keep any id.
            if !node.scc_members.contains(id) {
                return Err(format!("node {id} is not in its own scc_members"));
            }
            if verified_sccs.contains_key(&node.scc_members) {
                continue;
            }
            let mut members = Vec::with_capacity(node.scc_members.len());
            for member_id in &node.scc_members {
                let member = module
                    .nodes
                    .get(member_id)
                    .ok_or_else(|| format!("missing SCC sibling {member_id} for node {id}"))?;
                if member.scc_members != node.scc_members {
                    return Err(format!(
                        "inconsistent scc_members list in SCC containing {id}"
                    ));
                }
                members.push(member.clone());
            }
            let expected_ids = compute_scc_node_ids(&members);
            if expected_ids != node.scc_members {
                return Err(format!(
                    "SCC content hash mismatch for group {:?}",
                    node.scc_members
                ));
            }
            verified_sccs.insert(node.scc_members.clone(), true);
        }
    }
    Ok(())
}

pub fn compute_program_id(module: &Module) -> String {
    let mut hasher = Sha256::new();
    hasher.update(b"BAIFAI2:PROGRAM\0");
    hasher.update((module.nodes.len() as u32).to_le_bytes());
    for id in module.nodes.keys() {
        hasher.update(id.0);
    }
    hasher.update((module.aliases.len() as u32).to_le_bytes());
    for (alias, id) in &module.aliases {
        hasher.update((alias.len() as u32).to_le_bytes());
        hasher.update(alias.as_bytes());
        hasher.update(id.0);
    }
    let digest: [u8; 32] = hasher.finalize().into();
    NodeId(digest).to_hex()
}

/// Tarjan's Strongly Connected Components over `0..n` returning SCCs in reverse topological
/// order (callees before callers).
pub fn tarjan_sccs(n: usize, edges: &[Vec<usize>]) -> Vec<Vec<usize>> {
    struct State<'a> {
        index: usize,
        indices: Vec<Option<usize>>,
        lowlink: Vec<usize>,
        on_stack: Vec<bool>,
        stack: Vec<usize>,
        edges: &'a [Vec<usize>],
        sccs: Vec<Vec<usize>>,
    }

    fn strongconnect(v: usize, st: &mut State<'_>) {
        st.indices[v] = Some(st.index);
        st.lowlink[v] = st.index;
        st.index += 1;
        st.stack.push(v);
        st.on_stack[v] = true;

        for &w in &st.edges[v] {
            if st.indices[w].is_none() {
                strongconnect(w, st);
                st.lowlink[v] = st.lowlink[v].min(st.lowlink[w]);
            } else if st.on_stack[w] {
                st.lowlink[v] = st.lowlink[v].min(st.indices[w].unwrap());
            }
        }

        if st.lowlink[v] == st.indices[v].unwrap() {
            let mut scc = Vec::new();
            while let Some(w) = st.stack.pop() {
                st.on_stack[w] = false;
                scc.push(w);
                if w == v {
                    break;
                }
            }
            st.sccs.push(scc);
        }
    }

    let mut st = State {
        index: 0,
        indices: vec![None; n],
        lowlink: vec![0; n],
        on_stack: vec![false; n],
        stack: Vec::new(),
        edges,
        sccs: Vec::new(),
    };

    for v in 0..n {
        if st.indices[v].is_none() {
            strongconnect(v, &mut st);
        }
    }
    st.sccs
}
