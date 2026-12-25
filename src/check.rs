//! Static SSA dominance, structural type, algebraic effect, totality, and contract checker.

use crate::cache::CheckCache;
use crate::diagnostic::{Coord, Diagnostic};
use crate::hash::tarjan_sccs;
use crate::ir::{
    effect_names, BranchTarget, CallTarget, Effect, Effects, InstOp, Module, Node, NodeId,
    NodeKind, Operand, Region, Terminator, Type, TypeBudget, MAX_REGION_BLOCKS, MAX_TYPE_PARTS,
};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

fn types_compatible(actual: &Type, expected: &Type) -> bool {
    *actual == Type::Unknown
        || *expected == Type::Unknown
        || actual.canonicalize() == expected.canonicalize()
}

/// Computes CFG reachability and exact dominator sets `dom[b]` for every block `0..n` from entry `0`.
pub fn compute_dominators(region: &Region) -> (Vec<bool>, Vec<BTreeSet<usize>>) {
    let n = region.blocks.len();
    if n == 0 {
        return (vec![], vec![]);
    }
    let mut preds: Vec<Vec<usize>> = vec![Vec::new(); n];
    let mut succs: Vec<Vec<usize>> = vec![Vec::new(); n];
    for (i, block) in region.blocks.iter().enumerate() {
        for target in block.term.targets() {
            let dst = target.block as usize;
            if dst < n {
                succs[i].push(dst);
                preds[dst].push(i);
            }
        }
    }

    let mut reachable = vec![false; n];
    let mut stack = vec![0usize];
    reachable[0] = true;
    while let Some(u) = stack.pop() {
        for &v in &succs[u] {
            if !reachable[v] {
                reachable[v] = true;
                stack.push(v);
            }
        }
    }

    let all_reachable: BTreeSet<usize> = (0..n).filter(|&i| reachable[i]).collect();
    let mut dom: Vec<BTreeSet<usize>> = (0..n)
        .map(|i| {
            if i == 0 {
                BTreeSet::from([0])
            } else if reachable[i] {
                all_reachable.clone()
            } else {
                BTreeSet::from([i])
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
            let mut new_dom = dom[first_p].clone();
            for p in reach_preds {
                new_dom = new_dom.intersection(&dom[p]).copied().collect();
            }
            new_dom.insert(b);
            if new_dom != dom[b] {
                dom[b] = new_dom;
                changed = true;
            }
        }
    }

    (reachable, dom)
}

/// The order in which blocks are typed: each after its dominators. A dominator can have a higher
/// index, and a register that has no type yet would pass as any type.
fn typing_order(dom: &[BTreeSet<usize>]) -> Vec<usize> {
    let mut order: Vec<usize> = (0..dom.len()).collect();
    order.sort_by_key(|&b| dom[b].len());
    order
}

/// Checks an entire `Module`, collecting ALL diagnostics across all declarations without
/// failing fast on the first error.
pub fn check_module(module: &Module, cache: &mut CheckCache) -> Vec<Diagnostic> {
    let mut errors = Errors::default();

    // Detect inter-node call cycles across `CallTarget::Node` edges as well as `SelfNode`/`Scc`
    // so mutual recursion via explicit `#node_id` cannot bypass the `diverge` / `dec` totality rule.
    let node_ids: Vec<NodeId> = module.nodes.keys().copied().collect();
    let id_to_idx: BTreeMap<NodeId, usize> = node_ids
        .iter()
        .enumerate()
        .map(|(i, id)| (*id, i))
        .collect();
    let mut edges = vec![Vec::new(); node_ids.len()];
    let mut self_loop = vec![false; node_ids.len()];
    for (idx, id) in node_ids.iter().enumerate() {
        let node = &module.nodes[id];
        for dep in node.dependencies() {
            if dep == *id {
                self_loop[idx] = true;
            }
            if let Some(&dep_idx) = id_to_idx.get(&dep) {
                edges[idx].push(dep_idx);
            }
        }
    }
    let sccs = tarjan_sccs(node_ids.len(), &edges);
    let mut in_cycle = BTreeSet::new();
    for scc in sccs {
        if scc.len() > 1 || (scc.len() == 1 && self_loop[scc[0]]) {
            for idx in scc {
                in_cycle.insert(node_ids[idx]);
            }
        }
    }

    for (id, node) in &module.nodes {
        let is_cyclic = in_cycle.contains(id) || node.is_recursive();
        if !is_cyclic && cache.is_cached_valid(node, module) {
            continue;
        }
        let before = errors.count();
        check_node(node, module, is_cyclic, &mut errors);
        if errors.count() == before {
            cache.record_valid(node, module);
        }
    }

    cache.save();
    errors.finish()
}

/// Memory for the errors of a module, in bytes, and for the values one error lists, in parts of
/// their types.
const MAX_ERRORS_SIZE: usize = 1 << 26;
const MAX_SCOPE_PARTS: usize = 1 << 13;

/// The errors of a module. Each can list every value in scope, so a small file could fill the
/// memory with them. When they get too large, the rest is only counted.
#[derive(Default)]
struct Errors {
    list: Vec<Diagnostic>,
    size: usize,
    left_out: usize,
}

impl Errors {
    fn push(&mut self, error: Diagnostic) {
        self.size += 512 + error.message.len();
        self.size += error.details.values().map(json_size).sum::<usize>();
        if self.list.is_empty() || self.size <= MAX_ERRORS_SIZE {
            self.list.push(error);
        } else {
            self.left_out += 1;
        }
    }

    fn count(&self) -> usize {
        self.list.len() + self.left_out
    }

    fn finish(mut self) -> Vec<Diagnostic> {
        if self.left_out > 0 {
            self.list.push(Diagnostic::error(
                "E_MODULE_SIZE",
                format!("{} more errors are not listed", self.left_out),
            ));
        }
        self.list
    }
}

/// Roughly the memory of a JSON value in bytes. A map takes a block of 640 for up to 11 entries.
fn json_size(value: &Value) -> usize {
    32 + match value {
        Value::String(s) => s.len(),
        Value::Array(items) => items.iter().map(json_size).sum(),
        Value::Object(map) => {
            let entries = map.iter().map(|(key, item)| key.len() + json_size(item));
            640 * map.len().div_ceil(6) + entries.sum::<usize>()
        }
        _ => 0,
    }
}

fn check_node(node: &Node, module: &Module, is_cyclic: bool, errors: &mut Errors) {
    let mut checker = NodeChecker {
        node,
        module,
        node_hex: node.id.to_hex(),
        alias: module.primary_alias(&node.id),
        seen_holes: BTreeSet::new(),
        too_large: false,
        diagnostics: errors,
    };
    checker.run(is_cyclic);
}

struct NodeChecker<'a> {
    node: &'a Node,
    module: &'a Module,
    node_hex: String,
    alias: Option<&'a str>,
    seen_holes: BTreeSet<u32>,
    too_large: bool,
    diagnostics: &'a mut Errors,
}

/// Information about a defined SSA register inside a region.
#[derive(Clone, Debug)]
pub struct RegDefInfo {
    pub block: usize,
    pub order_in_block: usize,
    pub ty: Type,
}

impl NodeChecker<'_> {
    fn diag(&self, code: &str, msg: impl Into<String>, coord: Coord) -> Diagnostic {
        Diagnostic::error(code, msg)
            .node(&self.node_hex)
            .alias_opt(self.alias)
            .at_coord(coord)
    }

    /// The type of a value that holds too many parts is dropped. One error per node says so.
    fn too_large(&mut self, error: Diagnostic, coord: &Coord) -> Type {
        if !std::mem::replace(&mut self.too_large, true) {
            let error = self.diag(&error.code, error.message.as_str(), coord.clone());
            self.diagnostics.push(error);
        }
        Type::Unknown
    }

    fn run(&mut self, is_cyclic: bool) {
        // 1. Signature & shape checks
        if self.node.return_type.contains_unknown()
            || self.node.params.iter().any(Type::contains_unknown)
        {
            self.diagnostics.push(self.diag(
                "E_MODULE_SHAPE",
                "Unknown type cannot appear in node signature",
                Coord::region("sig"),
            ));
        }

        if self.node.kind == NodeKind::Test
            && (!self.node.params.is_empty()
                || self.node.return_type != Type::Unit
                || self.node.pre.is_some()
                || self.node.post.is_some()
                || self.node.dec.is_some())
        {
            self.diagnostics.push(self.diag(
                "E_MODULE_SHAPE",
                "test node must have empty params, unit return type, and no pre/post/dec regions",
                Coord::region("sig"),
            ));
        }

        // Totality check on recursive functions: must either declare `dec` region or `"diverge"` effect.
        if is_cyclic && !self.node.effects.contains(&Effect::Diverge) && self.node.dec.is_none() {
            self.diagnostics.push(
                self.diag(
                    "E_DIVERGE",
                    "recursive function must either provide a 'dec' termination region or declare effect 'diverge'",
                    Coord::region("sig"),
                )
                .detail("required_effect_or_region", json!(["dec", "diverge"])),
            );
        }

        // 2. Check optional `dec`, `pre`, `post` contracts
        if let Some(dec_reg) = &self.node.dec {
            let effs = self.check_region(dec_reg, "dec", &Type::I64, false, false);
            if !effs.is_empty() {
                self.diagnostics.push(
                    self.diag(
                        "E_CONTRACT_EFFECT",
                        format!(
                            "'dec' region must be pure and terminating; found {:?}",
                            effect_names(&effs)
                        ),
                        Coord::region("dec"),
                    )
                    .detail("effects", json!(effect_names(&effs))),
                );
            }
        }

        if let Some(pre_reg) = &self.node.pre {
            let effs = self.check_region(pre_reg, "pre", &Type::Bool, false, false);
            if !effs.is_empty() {
                self.diagnostics.push(
                    self.diag(
                        "E_CONTRACT_EFFECT",
                        format!(
                            "'pre' precondition must be pure; found {:?}",
                            effect_names(&effs)
                        ),
                        Coord::region("pre"),
                    )
                    .detail("effects", json!(effect_names(&effs))),
                );
            }
        }

        if let Some(post_reg) = &self.node.post {
            let effs = self.check_region(post_reg, "post", &Type::Bool, true, false);
            if !effs.is_empty() {
                self.diagnostics.push(
                    self.diag(
                        "E_CONTRACT_EFFECT",
                        format!(
                            "'post' postcondition must be pure; found {:?}",
                            effect_names(&effs)
                        ),
                        Coord::region("post"),
                    )
                    .detail("effects", json!(effect_names(&effs))),
                );
            }
        }

        // 3. Check required `body`
        let Some(body_reg) = &self.node.body else {
            self.diagnostics.push(self.diag(
                "E_BODY",
                "declaration has no 'body' region",
                Coord::region("body"),
            ));
            return;
        };

        let mut body_effects = self.check_region(
            body_reg,
            "body",
            &self.node.return_type,
            false,
            self.node.effects.contains(&Effect::Diverge),
        );

        // In `test` nodes, mocked algebraic capabilities are discharged by deterministic fixtures!
        if self.node.kind == NodeKind::Test {
            if self.node.mocks.clock.is_some() {
                body_effects.remove(&Effect::Clock);
            }
            if self.node.mocks.rand.is_some() {
                body_effects.remove(&Effect::Rand);
            }
            if !self.node.mocks.fs.is_empty() {
                body_effects.remove(&Effect::FsRead);
                body_effects.remove(&Effect::FsWrite);
            }
            if !self.node.mocks.net.is_empty() {
                body_effects.remove(&Effect::Net);
            }
        }

        let unpermitted: Effects = body_effects
            .difference(&self.node.effects)
            .copied()
            .collect();
        if !unpermitted.is_empty() {
            self.diagnostics.push(
                self.diag(
                    "E_EFFECT",
                    format!(
                        "body uses undeclared effect(s): {}",
                        effect_names(&unpermitted).join(", ")
                    ),
                    Coord::region("body"),
                )
                .detail("found", json!(effect_names(&body_effects)))
                .detail("allowed", json!(effect_names(&self.node.effects)))
                .detail("missing", json!(effect_names(&unpermitted))),
            );
        }
    }

    fn in_scope_snapshot(
        &self,
        region: &Region,
        dom: &[BTreeSet<usize>],
        regs: &BTreeMap<u32, RegDefInfo>,
        cur_block: usize,
        cur_order: usize,
        allow_ret: bool,
    ) -> Value {
        let mut map = serde_json::Map::new();
        if self.diagnostics.left_out > 0 {
            return Value::Object(map);
        }
        let (mut room, mut more) = (MAX_SCOPE_PARTS, 0);
        let mut list = |name: String, ty: &Type| match room.checked_sub(ty.parts()) {
            Some(left) => {
                room = left;
                map.insert(name, ty.to_json());
            }
            None => more += 1,
        };
        for (i, ty) in self.node.params.iter().enumerate() {
            list(format!("${i}"), ty);
        }
        if allow_ret {
            list("$ret".to_owned(), &self.node.return_type);
        }
        if let Some(block) = region.blocks.get(cur_block) {
            for (i, ty) in block.params.iter().enumerate() {
                list(format!("^{i}"), ty);
            }
        }
        // The latest values first: they are the likeliest to matter when not all fit.
        for (&reg_id, info) in regs.iter().rev() {
            let visible = if info.block == cur_block {
                info.order_in_block < cur_order
            } else {
                dom.get(cur_block).is_some_and(|d| d.contains(&info.block))
            };
            if visible {
                list(format!("%{reg_id}"), &info.ty);
            }
        }
        if more > 0 {
            map.insert("more".to_owned(), json!(more));
        }
        Value::Object(map)
    }

    #[allow(clippy::too_many_arguments)]
    fn resolve_operand(
        &mut self,
        op: &Operand,
        region: &Region,
        region_name: &str,
        dom: &[BTreeSet<usize>],
        regs: &BTreeMap<u32, RegDefInfo>,
        cur_block: usize,
        cur_order: usize,
        allow_ret: bool,
        coord: &Coord,
    ) -> Type {
        match op {
            Operand::Unit => Type::Unit,
            Operand::Bool(_) => Type::Bool,
            Operand::I64(_) => Type::I64,
            Operand::Param(idx) => {
                if let Some(ty) = self.node.params.get(*idx as usize) {
                    ty.clone()
                } else {
                    let scope =
                        self.in_scope_snapshot(region, dom, regs, cur_block, cur_order, allow_ret);
                    self.diagnostics.push(
                        self.diag(
                            "E_NAME",
                            format!(
                                "parameter '${idx}' out of range (arity {})",
                                self.node.params.len()
                            ),
                            coord.clone(),
                        )
                        .detail("operand", format!("${idx}"))
                        .detail("in_scope", scope),
                    );
                    Type::Unknown
                }
            }
            Operand::Ret => {
                if allow_ret {
                    self.node.return_type.clone()
                } else {
                    self.diagnostics.push(
                        self.diag(
                            "E_NAME",
                            "'$ret' is only bound inside 'post' regions",
                            coord.clone(),
                        )
                        .detail("operand", "$ret"),
                    );
                    Type::Unknown
                }
            }
            Operand::BlockParam(idx) => {
                let bparams = &region.blocks[cur_block].params;
                if let Some(ty) = bparams.get(*idx as usize) {
                    ty.clone()
                } else {
                    let scope =
                        self.in_scope_snapshot(region, dom, regs, cur_block, cur_order, allow_ret);
                    self.diagnostics.push(
                        self.diag(
                            "E_NAME",
                            format!(
                                "block parameter '^{idx}' out of range for block b{cur_block} (arity {})",
                                bparams.len()
                            ),
                            coord.clone(),
                        )
                        .detail("operand", format!("^{idx}"))
                        .detail("in_scope", scope),
                    );
                    Type::Unknown
                }
            }
            Operand::Reg(r) => {
                let Some(info) = regs.get(r) else {
                    let scope =
                        self.in_scope_snapshot(region, dom, regs, cur_block, cur_order, allow_ret);
                    self.diagnostics.push(
                        self.diag(
                            "E_UNBOUND_REG",
                            format!("unbound SSA register '%{r}' in region '{region_name}'"),
                            coord.clone(),
                        )
                        .detail("operand", format!("%{r}"))
                        .detail("in_scope", scope),
                    );
                    return Type::Unknown;
                };
                let dominates = if info.block == cur_block {
                    info.order_in_block < cur_order
                } else {
                    dom.get(cur_block).is_some_and(|d| d.contains(&info.block))
                };
                if !dominates {
                    let scope =
                        self.in_scope_snapshot(region, dom, regs, cur_block, cur_order, allow_ret);
                    self.diagnostics.push(
                        self.diag(
                            "E_DOMINANCE",
                            format!(
                                "register '%{r}' (defined in b{}) does not dominate use in b{cur_block}",
                                info.block
                            ),
                            coord.clone(),
                        )
                        .detail("operand", format!("%{r}"))
                        .detail("defined_in_block", info.block)
                        .detail("used_in_block", cur_block)
                        .detail("in_scope", scope),
                    );
                    return Type::Unknown;
                }
                info.ty.clone()
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn expect_operand_type(
        &mut self,
        op: &Operand,
        expected: &Type,
        region: &Region,
        region_name: &str,
        dom: &[BTreeSet<usize>],
        regs: &BTreeMap<u32, RegDefInfo>,
        cur_block: usize,
        cur_order: usize,
        allow_ret: bool,
        coord: &Coord,
    ) -> Type {
        let actual = self.resolve_operand(
            op,
            region,
            region_name,
            dom,
            regs,
            cur_block,
            cur_order,
            allow_ret,
            coord,
        );
        if !types_compatible(&actual, expected) {
            let scope = self.in_scope_snapshot(region, dom, regs, cur_block, cur_order, allow_ret);
            self.diagnostics.push(
                self.diag(
                    "E_TYPE",
                    format!(
                        "operand '{}' has type {}, expected {}",
                        op.to_wire_label(),
                        actual,
                        expected
                    ),
                    coord.clone(),
                )
                .detail("operand", op.to_wire_label())
                .detail("expected", expected.to_json())
                .detail("found", actual.to_json())
                .detail("in_scope", scope),
            );
        }
        actual
    }

    fn check_region(
        &mut self,
        region: &Region,
        region_name: &str,
        expected_ret: &Type,
        allow_ret: bool,
        allow_diverge: bool,
    ) -> Effects {
        let mut effects = Effects::new();
        if region.blocks.is_empty() {
            self.diagnostics.push(self.diag(
                "E_MODULE_SHAPE",
                format!("region '{region_name}' has no basic blocks"),
                Coord::region(region_name),
            ));
            return effects;
        }
        if !region.blocks[0].params.is_empty() {
            self.diagnostics.push(self.diag(
                "E_ENTRY_PARAMS",
                "entry block b0 cannot declare block parameters",
                Coord::block(region_name, 0),
            ));
        }
        if region.blocks.len() > MAX_REGION_BLOCKS {
            self.diagnostics.push(self.diag(
                "E_MODULE_SIZE",
                format!("a region has more than {MAX_REGION_BLOCKS} blocks"),
                Coord::region(region_name),
            ));
            return effects;
        }

        let (_reachable, dom) = compute_dominators(region);
        let mut regs: BTreeMap<u32, RegDefInfo> = BTreeMap::new();
        let budget = TypeBudget::default();

        // Pre-scan register definitions in listed order so that dominance checks can distinguish
        // `E_UNBOUND_REG` vs `E_DOMINANCE` cleanly, and detect `E_DUPLICATE_REG`.
        for (b_idx, block) in region.blocks.iter().enumerate() {
            for p in &block.params {
                if p.contains_unknown() {
                    self.diagnostics.push(self.diag(
                        "E_MODULE_SHAPE",
                        "Unknown type in block parameter",
                        Coord::block(region_name, b_idx as u32),
                    ));
                }
            }
            for (i_idx, inst) in block.insts.iter().enumerate() {
                if let Some(prev) = regs.insert(
                    inst.dst,
                    RegDefInfo {
                        block: b_idx,
                        order_in_block: i_idx,
                        ty: Type::Unknown,
                    },
                ) {
                    self.diagnostics.push(
                        self.diag(
                            "E_DUPLICATE_REG",
                            format!(
                                "duplicate SSA register definition '%{}' (already defined in b{})",
                                inst.dst, prev.block
                            ),
                            Coord::inst(region_name, b_idx as u32, inst.dst, inst.op.opcode_name()),
                        )
                        .detail("reg", inst.dst),
                    );
                }
            }
        }

        for b_idx in typing_order(&dom) {
            let block = &region.blocks[b_idx];
            for (i_idx, inst) in block.insts.iter().enumerate() {
                let coord = Coord::inst(region_name, b_idx as u32, inst.dst, inst.op.opcode_name());
                let (ty, inst_eff) = self.check_inst_op(
                    &inst.op,
                    region,
                    region_name,
                    &dom,
                    &regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    &coord,
                );
                effects.extend(inst_eff);
                let ty = match budget.charge(ty.parts()) {
                    Ok(()) => ty,
                    Err(error) => self.too_large(error, &coord),
                };
                if let Some(entry) = regs.get_mut(&inst.dst) {
                    if entry.block == b_idx && entry.order_in_block == i_idx {
                        entry.ty = ty;
                    }
                }
            }

            let post_inst_order = block.insts.len();
            if let Some(inv_op) = &block.inv {
                let coord = Coord::block(region_name, b_idx as u32);
                self.expect_operand_type(
                    inv_op,
                    &Type::Bool,
                    region,
                    region_name,
                    &dom,
                    &regs,
                    b_idx,
                    post_inst_order,
                    allow_ret,
                    &coord,
                );
            }
            if let Some(dec_op) = &block.dec {
                let coord = Coord::block(region_name, b_idx as u32);
                self.expect_operand_type(
                    dec_op,
                    &Type::I64,
                    region,
                    region_name,
                    &dom,
                    &regs,
                    b_idx,
                    post_inst_order,
                    allow_ret,
                    &coord,
                );
            }

            // Check Terminator
            let tcoord = Coord::term(region_name, b_idx as u32, block.term.name());
            match &block.term {
                Terminator::Ret(op) => {
                    let actual = self.resolve_operand(
                        op,
                        region,
                        region_name,
                        &dom,
                        &regs,
                        b_idx,
                        post_inst_order,
                        allow_ret,
                        &tcoord,
                    );
                    if !types_compatible(&actual, expected_ret) {
                        let code = if region_name == "body" {
                            "E_RETURN"
                        } else {
                            "E_CONTRACT_TYPE"
                        };
                        let scope = self.in_scope_snapshot(
                            region,
                            &dom,
                            &regs,
                            b_idx,
                            post_inst_order,
                            allow_ret,
                        );
                        self.diagnostics.push(
                            self.diag(
                                code,
                                format!(
                                    "region '{region_name}' returns {actual}, expected {expected_ret}"
                                ),
                                tcoord,
                            )
                            .detail("expected", expected_ret.to_json())
                            .detail("found", actual.to_json())
                            .detail("in_scope", scope),
                        );
                    }
                }
                Terminator::Jmp(target) => {
                    self.check_branch_edge(
                        target,
                        None,
                        region,
                        region_name,
                        &dom,
                        &regs,
                        b_idx,
                        post_inst_order,
                        allow_ret,
                        allow_diverge,
                        &mut effects,
                        &tcoord,
                    );
                }
                Terminator::Br {
                    cond,
                    then_target,
                    else_target,
                } => {
                    let cty = self.resolve_operand(
                        cond,
                        region,
                        region_name,
                        &dom,
                        &regs,
                        b_idx,
                        post_inst_order,
                        allow_ret,
                        &tcoord,
                    );
                    if !types_compatible(&cty, &Type::Bool) {
                        self.diagnostics.push(
                            self.diag(
                                "E_CONDITION",
                                format!("'br' condition must be bool, found {cty}"),
                                tcoord.clone(),
                            )
                            .detail("expected", Type::Bool.to_json())
                            .detail("found", cty.to_json()),
                        );
                    }
                    self.check_branch_edge(
                        then_target,
                        None,
                        region,
                        region_name,
                        &dom,
                        &regs,
                        b_idx,
                        post_inst_order,
                        allow_ret,
                        allow_diverge,
                        &mut effects,
                        &tcoord,
                    );
                    self.check_branch_edge(
                        else_target,
                        None,
                        region,
                        region_name,
                        &dom,
                        &regs,
                        b_idx,
                        post_inst_order,
                        allow_ret,
                        allow_diverge,
                        &mut effects,
                        &tcoord,
                    );
                }
                Terminator::Match { scrutinee, arms } => {
                    let sty = self.resolve_operand(
                        scrutinee,
                        region,
                        region_name,
                        &dom,
                        &regs,
                        b_idx,
                        post_inst_order,
                        allow_ret,
                        &tcoord,
                    );
                    match sty {
                        Type::Sum(variants) => {
                            if arms.len() != variants.len() {
                                self.diagnostics.push(
                                    self.diag(
                                        "E_MATCH_EXHAUSTIVE",
                                        format!(
                                            "'match' on {} requires {} arms, found {}",
                                            Type::Sum(variants.clone()),
                                            variants.len(),
                                            arms.len()
                                        ),
                                        tcoord.clone(),
                                    )
                                    .detail("expected_arms", variants.len())
                                    .detail("found_arms", arms.len()),
                                );
                            }
                            for (v_idx, arm) in arms.iter().enumerate() {
                                let payload_ty = variants.get(v_idx).cloned();
                                self.check_branch_edge(
                                    arm,
                                    payload_ty.as_ref(),
                                    region,
                                    region_name,
                                    &dom,
                                    &regs,
                                    b_idx,
                                    post_inst_order,
                                    allow_ret,
                                    allow_diverge,
                                    &mut effects,
                                    &tcoord,
                                );
                            }
                        }
                        Type::Unknown => {}
                        other => {
                            self.diagnostics.push(
                                self.diag(
                                    "E_TYPE",
                                    format!("'match' scrutinee must be a sum type, found {other}"),
                                    tcoord,
                                )
                                .detail("expected", "sum")
                                .detail("found", other.to_json()),
                            );
                        }
                    }
                }
                Terminator::Trap(_) => {}
            }
        }

        effects
    }

    #[allow(clippy::too_many_arguments)]
    fn check_branch_edge(
        &mut self,
        target: &BranchTarget,
        implicit_first_param: Option<&Type>,
        region: &Region,
        region_name: &str,
        dom: &[BTreeSet<usize>],
        regs: &BTreeMap<u32, RegDefInfo>,
        src_block: usize,
        src_order: usize,
        allow_ret: bool,
        allow_diverge: bool,
        effects: &mut Effects,
        coord: &Coord,
    ) {
        let dst_idx = target.block as usize;
        let Some(dst_block) = region.blocks.get(dst_idx) else {
            self.diagnostics.push(
                self.diag(
                    "E_BLOCK_RANGE",
                    format!(
                        "branch target block b{} out of range (0..{})",
                        target.block,
                        region.blocks.len()
                    ),
                    coord.clone(),
                )
                .detail("target_block", target.block)
                .detail("block_count", region.blocks.len()),
            );
            return;
        };

        // True Reducible-CFG Back-Edge Check (Hecht-Ullman / Dragon Book Theorem 9.8, Ray-Tracer Feedback #4):
        // 1. An edge `src -> dst` is a structured loop back-edge iff `dst` dominates `src` (`dom[src].contains(&dst)`).
        // 2. A flow graph is irreducible iff removing all dominating back-edges `{u -> v | v dom u}` still leaves a cycle!
        // Thus early-exit DAG sinks (`b2 -> b1` where `b1` returns) and diamond joins inside loops (`b3 -> b4 -> b1`)
        // are NEVER falsely flagged as `E_UNSTRUCTURED_LOOP`, while every true loop header and irreducible cycle is caught.
        let dst_dominates_src = dom
            .get(src_block)
            .is_some_and(|dset| dset.contains(&dst_idx));
        let irreducible_cycle =
            !dst_dominates_src && can_reach_without_dom_back_edges(region, dom, dst_idx, src_block);

        if dst_dominates_src || irreducible_cycle {
            if !dst_dominates_src || !dst_block.is_loop {
                self.diagnostics.push(
                    self.diag(
                        "E_UNSTRUCTURED_LOOP",
                        format!(
                            "cycle back-edge b{src_block} -> b{dst_idx} requires dominating loop header b{dst_idx} to set \"loop\": true"
                        ),
                        coord.clone(),
                    )
                    .detail("from_block", src_block)
                    .detail("to_block", dst_idx),
                );
            } else if dst_block.dec.is_none() {
                effects.insert(Effect::Diverge);
                if !allow_diverge {
                    self.diagnostics.push(
                        self.diag(
                            "E_DIVERGE",
                            format!(
                                "loop header b{dst_idx} has no 'dec' decreasing variant and node does not declare 'diverge'"
                            ),
                            coord.clone(),
                        )
                        .detail("loop_block", dst_idx),
                    );
                }
            }
        }

        let implicit_count = usize::from(implicit_first_param.is_some());
        let expected_explicit = dst_block.params.len().saturating_sub(implicit_count);
        if dst_block.params.len() < implicit_count || target.args.len() != expected_explicit {
            self.diagnostics.push(
                self.diag(
                    "E_ARITY",
                    format!(
                        "edge to b{dst_idx} supplies {} explicit arg(s) (+{implicit_count} match payload), but b{dst_idx} expects {} block param(s)",
                        target.args.len(),
                        dst_block.params.len()
                    ),
                    coord.clone(),
                )
                .detail("target_block", dst_idx)
                .detail("expected", expected_explicit)
                .detail("found", target.args.len()),
            );
            return;
        }

        if let Some(payload_ty) = implicit_first_param {
            if !types_compatible(payload_ty, &dst_block.params[0]) {
                self.diagnostics.push(
                    self.diag(
                        "E_TYPE",
                        format!(
                            "match arm target b{dst_idx} param ^0 has type {}, expected unpacked variant {}",
                            dst_block.params[0], payload_ty
                        ),
                        coord.clone(),
                    )
                    .detail("target_block", dst_idx)
                    .detail("expected", payload_ty.to_json())
                    .detail("found", dst_block.params[0].to_json()),
                );
            }
        }

        for (i, arg) in target.args.iter().enumerate() {
            let expected_ty = &dst_block.params[implicit_count + i];
            self.expect_operand_type(
                arg,
                expected_ty,
                region,
                region_name,
                dom,
                regs,
                src_block,
                src_order,
                allow_ret,
                coord,
            );
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn check_inst_op(
        &mut self,
        op: &InstOp,
        region: &Region,
        region_name: &str,
        dom: &[BTreeSet<usize>],
        regs: &BTreeMap<u32, RegDefInfo>,
        b_idx: usize,
        i_idx: usize,
        allow_ret: bool,
        coord: &Coord,
    ) -> (Type, Effects) {
        let pure = Effects::new();
        match op {
            InstOp::ConstStr(_) => (Type::Str, pure),
            InstOp::ConstBytes(_) => (Type::Bytes, pure),
            InstOp::Copy(a) => {
                let t = self.resolve_operand(
                    a,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (t, pure)
            }
            InstOp::Add(a, b)
            | InstOp::Sub(a, b)
            | InstOp::Mul(a, b)
            | InstOp::Div(a, b)
            | InstOp::Mod(a, b)
            | InstOp::WAdd(a, b)
            | InstOp::WSub(a, b)
            | InstOp::WMul(a, b)
            | InstOp::BitAnd(a, b)
            | InstOp::BitOr(a, b)
            | InstOp::BitXor(a, b)
            | InstOp::Shl(a, b)
            | InstOp::Shr(a, b)
            | InstOp::UShr(a, b) => {
                self.expect_operand_type(
                    a,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    b,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::I64, pure)
            }
            InstOp::Neg(a) => {
                self.expect_operand_type(
                    a,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::I64, pure)
            }
            InstOp::Lt(a, b) | InstOp::Le(a, b) | InstOp::Gt(a, b) | InstOp::Ge(a, b) => {
                self.expect_operand_type(
                    a,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    b,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Bool, pure)
            }
            InstOp::Eq(a, b) | InstOp::Ne(a, b) => {
                let ta = self.resolve_operand(
                    a,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                let tb = self.resolve_operand(
                    b,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                if !types_compatible(&ta, &tb) {
                    let scope = self.in_scope_snapshot(region, dom, regs, b_idx, i_idx, allow_ret);
                    self.diagnostics.push(
                        self.diag(
                            "E_TYPE",
                            format!(
                                "equality operands must have identical types, found {ta} and {tb}"
                            ),
                            coord.clone(),
                        )
                        .detail("expected", ta.to_json())
                        .detail("found", tb.to_json())
                        .detail("in_scope", scope),
                    );
                }
                (Type::Bool, pure)
            }
            InstOp::Not(a) => {
                self.expect_operand_type(
                    a,
                    &Type::Bool,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Bool, pure)
            }
            InstOp::And(a, b) | InstOp::Or(a, b) => {
                self.expect_operand_type(
                    a,
                    &Type::Bool,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    b,
                    &Type::Bool,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Bool, pure)
            }
            InstOp::Sel(c, t, f) => {
                self.expect_operand_type(
                    c,
                    &Type::Bool,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                let tt = self.resolve_operand(
                    t,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                let tf = self.resolve_operand(
                    f,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                let res = if !types_compatible(&tt, &tf) {
                    self.diagnostics.push(
                        self.diag(
                            "E_BRANCH",
                            format!("'sel' arms differ: {tt} vs {tf}"),
                            coord.clone(),
                        )
                        .detail("expected", tt.to_json())
                        .detail("found", tf.to_json()),
                    );
                    Type::Unknown
                } else if tt == Type::Unknown {
                    tf
                } else {
                    tt
                };
                (res, pure)
            }
            InstOp::Tup(ops) => {
                let mut items = Vec::with_capacity(ops.len());
                let mut parts = 1;
                for o in ops {
                    let ty = self.resolve_operand(
                        o,
                        region,
                        region_name,
                        dom,
                        regs,
                        b_idx,
                        i_idx,
                        allow_ret,
                        coord,
                    );
                    parts += ty.parts();
                    if parts <= MAX_TYPE_PARTS {
                        items.push(ty);
                    }
                }
                if parts > MAX_TYPE_PARTS {
                    (self.too_large(TypeBudget::type_too_large(), coord), pure)
                } else if items.is_empty() {
                    (Type::Unit, pure)
                } else {
                    (Type::Tuple(items), pure)
                }
            }
            InstOp::Proj(idx, tup_op) => {
                let tty = self.resolve_operand(
                    tup_op,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                match tty {
                    Type::Tuple(items) => {
                        if let Some(elem) = items.get(*idx as usize) {
                            (elem.clone(), pure)
                        } else {
                            self.diagnostics.push(
                                self.diag(
                                    "E_TYPE",
                                    format!(
                                        "tuple projection index {idx} out of bounds for arity {}",
                                        items.len()
                                    ),
                                    coord.clone(),
                                )
                                .detail("index", *idx)
                                .detail("arity", items.len()),
                            );
                            (Type::Unknown, pure)
                        }
                    }
                    Type::Unknown => (Type::Unknown, pure),
                    other => {
                        self.diagnostics.push(
                            self.diag(
                                "E_TYPE",
                                format!("'proj' expects tuple operand, found {other}"),
                                coord.clone(),
                            )
                            .detail("expected", "tuple")
                            .detail("found", other.to_json()),
                        );
                        (Type::Unknown, pure)
                    }
                }
            }
            InstOp::Inj(idx, sum_ty, val) => {
                let canon_sum = sum_ty.canonicalize();
                match &canon_sum {
                    Type::Sum(variants) => {
                        if let Some(vty) = variants.get(*idx as usize) {
                            self.expect_operand_type(
                                val,
                                vty,
                                region,
                                region_name,
                                dom,
                                regs,
                                b_idx,
                                i_idx,
                                allow_ret,
                                coord,
                            );
                            (canon_sum, pure)
                        } else {
                            self.diagnostics.push(
                                self.diag(
                                    "E_TYPE",
                                    format!(
                                        "sum injection index {idx} out of range for {}",
                                        variants.len()
                                    ),
                                    coord.clone(),
                                )
                                .detail("index", *idx)
                                .detail("arity", variants.len()),
                            );
                            (Type::Unknown, pure)
                        }
                    }
                    _ => {
                        self.diagnostics.push(
                            self.diag(
                                "E_TYPE",
                                format!("'inj' target type must be a sum type, got {canon_sum}"),
                                coord.clone(),
                            )
                            .detail("expected", "sum")
                            .detail("found", canon_sum.to_json()),
                        );
                        (Type::Unknown, pure)
                    }
                }
            }
            InstOp::StrLen(s) => {
                self.expect_operand_type(
                    s,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::I64, pure)
            }
            InstOp::BytesLen(b) => {
                self.expect_operand_type(
                    b,
                    &Type::Bytes,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::I64, pure)
            }
            InstOp::StrConcat(a, b) => {
                self.expect_operand_type(
                    a,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    b,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Str, pure)
            }
            InstOp::BytesConcat(a, b) => {
                self.expect_operand_type(
                    a,
                    &Type::Bytes,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    b,
                    &Type::Bytes,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Bytes, pure)
            }
            InstOp::StrSlice(s, lo, hi) => {
                self.expect_operand_type(
                    s,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    lo,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    hi,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Sum(vec![Type::Unit, Type::Str]), pure)
            }
            InstOp::BytesSlice(b, lo, hi) => {
                self.expect_operand_type(
                    b,
                    &Type::Bytes,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    lo,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    hi,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Sum(vec![Type::Unit, Type::Bytes]), pure)
            }
            InstOp::ByteAt(b, idx) => {
                self.expect_operand_type(
                    b,
                    &Type::Bytes,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    idx,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Sum(vec![Type::Unit, Type::I64]), pure)
            }
            InstOp::StrToBytes(s) => {
                self.expect_operand_type(
                    s,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Bytes, pure)
            }
            InstOp::BytesToStr(b) => {
                self.expect_operand_type(
                    b,
                    &Type::Bytes,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Sum(vec![Type::Unit, Type::Str]), pure)
            }
            InstOp::ListNew(ty) => {
                let elem = ty.canonicalize();
                if elem.contains_unknown() {
                    self.diagnostics.push(self.diag(
                        "E_MODULE_SHAPE",
                        "Unknown type in list_new",
                        coord.clone(),
                    ));
                }
                (Type::List(Box::new(elem)), pure)
            }
            InstOp::ListOf(ty, ops) => {
                let elem = ty.canonicalize();
                for o in ops {
                    self.expect_operand_type(
                        o,
                        &elem,
                        region,
                        region_name,
                        dom,
                        regs,
                        b_idx,
                        i_idx,
                        allow_ret,
                        coord,
                    );
                }
                (Type::List(Box::new(elem)), pure)
            }
            InstOp::ListLen(xs) => {
                let xty = self.resolve_operand(
                    xs,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                if !matches!(xty, Type::List(_) | Type::Unknown) {
                    self.diagnostics.push(
                        self.diag(
                            "E_TYPE",
                            format!("'list_len' expects list, found {xty}"),
                            coord.clone(),
                        )
                        .detail("expected", "list")
                        .detail("found", xty.to_json()),
                    );
                }
                (Type::I64, pure)
            }
            InstOp::ListPush(xs, v) => {
                let xty = self.resolve_operand(
                    xs,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                match xty {
                    Type::List(elem) => {
                        self.expect_operand_type(
                            v,
                            &elem,
                            region,
                            region_name,
                            dom,
                            regs,
                            b_idx,
                            i_idx,
                            allow_ret,
                            coord,
                        );
                        (Type::List(elem), pure)
                    }
                    Type::Unknown => (Type::Unknown, pure),
                    other => {
                        self.diagnostics.push(
                            self.diag(
                                "E_TYPE",
                                format!("'list_push' expects list, found {other}"),
                                coord.clone(),
                            )
                            .detail("expected", "list")
                            .detail("found", other.to_json()),
                        );
                        (Type::Unknown, pure)
                    }
                }
            }
            InstOp::ListGet(xs, idx) => {
                let xty = self.resolve_operand(
                    xs,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    idx,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                match xty {
                    Type::List(elem) => (Type::Sum(vec![Type::Unit, *elem]), pure),
                    Type::Unknown => (Type::Unknown, pure),
                    other => {
                        self.diagnostics.push(
                            self.diag(
                                "E_TYPE",
                                format!("'list_get' expects list, found {other}"),
                                coord.clone(),
                            )
                            .detail("expected", "list")
                            .detail("found", other.to_json()),
                        );
                        (Type::Unknown, pure)
                    }
                }
            }
            InstOp::ListSet(xs, idx, v) => {
                let xty = self.resolve_operand(
                    xs,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    idx,
                    &Type::I64,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                match xty {
                    Type::List(elem) => {
                        self.expect_operand_type(
                            v,
                            &elem,
                            region,
                            region_name,
                            dom,
                            regs,
                            b_idx,
                            i_idx,
                            allow_ret,
                            coord,
                        );
                        (Type::Sum(vec![Type::Unit, Type::List(elem)]), pure)
                    }
                    Type::Unknown => (Type::Unknown, pure),
                    other => {
                        self.diagnostics.push(
                            self.diag(
                                "E_TYPE",
                                format!("'list_set' expects list, found {other}"),
                                coord.clone(),
                            )
                            .detail("expected", "list")
                            .detail("found", other.to_json()),
                        );
                        (Type::Unknown, pure)
                    }
                }
            }
            InstOp::MapNew(k, v) => {
                let kc = k.canonicalize();
                let vc = v.canonicalize();
                (Type::Map(Box::new(kc), Box::new(vc)), pure)
            }
            InstOp::MapLen(m) => {
                let mty = self.resolve_operand(
                    m,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                if !matches!(mty, Type::Map(_, _) | Type::Unknown) {
                    self.diagnostics.push(
                        self.diag(
                            "E_TYPE",
                            format!("'map_len' expects map, found {mty}"),
                            coord.clone(),
                        )
                        .detail("expected", "map")
                        .detail("found", mty.to_json()),
                    );
                }
                (Type::I64, pure)
            }
            InstOp::MapGet(m, k) => {
                let mty = self.resolve_operand(
                    m,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                match mty {
                    Type::Map(kty, vty) => {
                        self.expect_operand_type(
                            k,
                            &kty,
                            region,
                            region_name,
                            dom,
                            regs,
                            b_idx,
                            i_idx,
                            allow_ret,
                            coord,
                        );
                        (Type::Sum(vec![Type::Unit, *vty]), pure)
                    }
                    Type::Unknown => (Type::Unknown, pure),
                    other => {
                        self.diagnostics.push(
                            self.diag(
                                "E_TYPE",
                                format!("'map_get' expects map, found {other}"),
                                coord.clone(),
                            )
                            .detail("expected", "map")
                            .detail("found", other.to_json()),
                        );
                        (Type::Unknown, pure)
                    }
                }
            }
            InstOp::MapPut(m, k, v) => {
                let mty = self.resolve_operand(
                    m,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                match mty {
                    Type::Map(kty, vty) => {
                        self.expect_operand_type(
                            k,
                            &kty,
                            region,
                            region_name,
                            dom,
                            regs,
                            b_idx,
                            i_idx,
                            allow_ret,
                            coord,
                        );
                        self.expect_operand_type(
                            v,
                            &vty,
                            region,
                            region_name,
                            dom,
                            regs,
                            b_idx,
                            i_idx,
                            allow_ret,
                            coord,
                        );
                        (Type::Map(kty, vty), pure)
                    }
                    Type::Unknown => (Type::Unknown, pure),
                    other => {
                        self.diagnostics.push(
                            self.diag(
                                "E_TYPE",
                                format!("'map_put' expects map, found {other}"),
                                coord.clone(),
                            )
                            .detail("expected", "map")
                            .detail("found", other.to_json()),
                        );
                        (Type::Unknown, pure)
                    }
                }
            }
            InstOp::MapDel(m, k) => {
                let mty = self.resolve_operand(
                    m,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                match mty {
                    Type::Map(kty, vty) => {
                        self.expect_operand_type(
                            k,
                            &kty,
                            region,
                            region_name,
                            dom,
                            regs,
                            b_idx,
                            i_idx,
                            allow_ret,
                            coord,
                        );
                        (Type::Map(kty, vty), pure)
                    }
                    Type::Unknown => (Type::Unknown, pure),
                    other => {
                        self.diagnostics.push(
                            self.diag(
                                "E_TYPE",
                                format!("'map_del' expects map, found {other}"),
                                coord.clone(),
                            )
                            .detail("expected", "map")
                            .detail("found", other.to_json()),
                        );
                        (Type::Unknown, pure)
                    }
                }
            }
            InstOp::MapKeys(m) => {
                let mty = self.resolve_operand(
                    m,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                match mty {
                    Type::Map(kty, _) => (Type::List(kty), pure),
                    Type::Unknown => (Type::Unknown, pure),
                    other => {
                        self.diagnostics.push(
                            self.diag(
                                "E_TYPE",
                                format!("'map_keys' expects map, found {other}"),
                                coord.clone(),
                            )
                            .detail("expected", "map")
                            .detail("found", other.to_json()),
                        );
                        (Type::Unknown, pure)
                    }
                }
            }
            InstOp::Call(target, args) => {
                let callee_opt: Option<&Node> = match target {
                    CallTarget::SelfNode => Some(self.node),
                    CallTarget::Scc(idx) => self
                        .node
                        .scc_members
                        .get(*idx as usize)
                        .and_then(|id| self.module.nodes.get(id)),
                    CallTarget::Node(id) => self.module.nodes.get(id),
                };
                let Some(callee) = callee_opt else {
                    for arg in args {
                        self.resolve_operand(
                            arg,
                            region,
                            region_name,
                            dom,
                            regs,
                            b_idx,
                            i_idx,
                            allow_ret,
                            coord,
                        );
                    }
                    self.diagnostics.push(self.diag(
                        "E_NAME",
                        format!("call targets missing node {target:?}"),
                        coord.clone(),
                    ));
                    return (Type::Unknown, pure);
                };
                if callee.kind != NodeKind::Fn {
                    self.diagnostics.push(self.diag(
                        "E_CALL_TARGET",
                        "test nodes cannot be invoked via 'call'",
                        coord.clone(),
                    ));
                }
                if args.len() != callee.params.len() {
                    self.diagnostics.push(
                        self.diag(
                            "E_ARITY",
                            format!(
                                "callee expects {} argument(s), found {}",
                                callee.params.len(),
                                args.len()
                            ),
                            coord.clone(),
                        )
                        .detail("expected", callee.params.len())
                        .detail("found", args.len()),
                    );
                }
                for (a_idx, arg) in args.iter().enumerate() {
                    if let Some(expected_ty) = callee.params.get(a_idx) {
                        self.expect_operand_type(
                            arg,
                            expected_ty,
                            region,
                            region_name,
                            dom,
                            regs,
                            b_idx,
                            i_idx,
                            allow_ret,
                            coord,
                        );
                    } else {
                        self.resolve_operand(
                            arg,
                            region,
                            region_name,
                            dom,
                            regs,
                            b_idx,
                            i_idx,
                            allow_ret,
                            coord,
                        );
                    }
                }
                (callee.return_type.clone(), callee.effects.clone())
            }
            InstOp::Emit(a) => {
                self.resolve_operand(
                    a,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (Type::Unit, BTreeSet::from([Effect::IoOut]))
            }
            InstOp::ClockNow => (Type::I64, BTreeSet::from([Effect::Clock])),
            InstOp::RandI64 => (Type::I64, BTreeSet::from([Effect::Rand])),
            InstOp::FsRead(key) => {
                self.expect_operand_type(
                    key,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (
                    Type::Sum(vec![Type::Unit, Type::Bytes]),
                    BTreeSet::from([Effect::FsRead]),
                )
            }
            InstOp::NetCall(endpoint, payload) => {
                self.expect_operand_type(
                    endpoint,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    payload,
                    &Type::Bytes,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (
                    Type::Sum(vec![Type::Str, Type::Bytes]),
                    BTreeSet::from([Effect::Net]),
                )
            }
            InstOp::FsWrite(path, bytes, replace) => {
                self.expect_operand_type(
                    path,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    bytes,
                    &Type::Bytes,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    replace,
                    &Type::Bool,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (
                    Type::Sum(vec![Type::Str, Type::Bool]),
                    BTreeSet::from([Effect::FsWrite]),
                )
            }
            InstOp::FsRename(from, to) => {
                self.expect_operand_type(
                    from,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                self.expect_operand_type(
                    to,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (
                    Type::Sum(vec![Type::Str, Type::Bool]),
                    BTreeSet::from([Effect::FsWrite]),
                )
            }
            InstOp::FsRemove(path) => {
                self.expect_operand_type(
                    path,
                    &Type::Str,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                (
                    Type::Sum(vec![Type::Str, Type::Bool]),
                    BTreeSet::from([Effect::FsWrite]),
                )
            }
            InstOp::Assert(cond) => {
                self.expect_operand_type(
                    cond,
                    &Type::Bool,
                    region,
                    region_name,
                    dom,
                    regs,
                    b_idx,
                    i_idx,
                    allow_ret,
                    coord,
                );
                if self.node.kind != NodeKind::Test {
                    self.diagnostics.push(self.diag(
                        "E_ASSERT_CONTEXT",
                        "'assert' is only valid inside 'test' declarations (use 'pre'/'post' contracts on 'fn')",
                        coord.clone(),
                    ));
                }
                (Type::Unit, pure)
            }
            InstOp::Hole { hole_id, ty, hints } => {
                if !self.seen_holes.insert(*hole_id) {
                    self.diagnostics.push(
                        self.diag(
                            "E_DUPLICATE_HOLE",
                            format!("duplicate hole_id {hole_id} inside the same node"),
                            coord.clone(),
                        )
                        .detail("hole_id", *hole_id),
                    );
                }
                let canon = ty.canonicalize();
                if canon.contains_unknown() {
                    self.diagnostics.push(self.diag(
                        "E_MODULE_SHAPE",
                        "Unknown type in typed hole",
                        coord.clone(),
                    ));
                }
                for h in hints {
                    self.resolve_operand(
                        h,
                        region,
                        region_name,
                        dom,
                        regs,
                        b_idx,
                        i_idx,
                        allow_ret,
                        coord,
                    );
                }
                (canon, pure)
            }
        }
    }
}

/// Infers SSA register types across all blocks of a valid `Region` for inspection,
/// hole synthesis briefs, and SMT-LIB2 lowering.
pub fn infer_region_types(
    node: &Node,
    module: &Module,
    region: &Region,
    allow_ret: bool,
) -> BTreeMap<u32, Type> {
    let mut regs = BTreeMap::new();
    let lookup = |op: &Operand, b_params: &[Type], regs: &BTreeMap<u32, Type>| -> Type {
        match op {
            Operand::Unit => Type::Unit,
            Operand::Bool(_) => Type::Bool,
            Operand::I64(_) => Type::I64,
            Operand::Param(i) => node
                .params
                .get(*i as usize)
                .cloned()
                .unwrap_or(Type::Unknown),
            Operand::Ret => {
                if allow_ret {
                    node.return_type.clone()
                } else {
                    Type::Unknown
                }
            }
            Operand::BlockParam(i) => b_params.get(*i as usize).cloned().unwrap_or(Type::Unknown),
            Operand::Reg(r) => regs.get(r).cloned().unwrap_or(Type::Unknown),
        }
    };

    let (_reachable, dom) = compute_dominators(region);
    for b_idx in typing_order(&dom) {
        let block = &region.blocks[b_idx];
        for inst in &block.insts {
            let ty = match &inst.op {
                InstOp::ConstStr(_) | InstOp::StrConcat(_, _) => Type::Str,
                InstOp::ConstBytes(_) | InstOp::BytesConcat(_, _) | InstOp::StrToBytes(_) => {
                    Type::Bytes
                }
                InstOp::Copy(a) => lookup(a, &block.params, &regs),
                InstOp::Add(_, _)
                | InstOp::Sub(_, _)
                | InstOp::Mul(_, _)
                | InstOp::Div(_, _)
                | InstOp::Mod(_, _)
                | InstOp::Neg(_)
                | InstOp::WAdd(_, _)
                | InstOp::WSub(_, _)
                | InstOp::WMul(_, _)
                | InstOp::BitAnd(_, _)
                | InstOp::BitOr(_, _)
                | InstOp::BitXor(_, _)
                | InstOp::Shl(_, _)
                | InstOp::Shr(_, _)
                | InstOp::UShr(_, _)
                | InstOp::StrLen(_)
                | InstOp::BytesLen(_)
                | InstOp::ListLen(_)
                | InstOp::MapLen(_)
                | InstOp::ClockNow
                | InstOp::RandI64 => Type::I64,
                InstOp::Eq(_, _)
                | InstOp::Ne(_, _)
                | InstOp::Lt(_, _)
                | InstOp::Le(_, _)
                | InstOp::Gt(_, _)
                | InstOp::Ge(_, _)
                | InstOp::Not(_)
                | InstOp::And(_, _)
                | InstOp::Or(_, _) => Type::Bool,
                InstOp::Sel(_, t, _) => lookup(t, &block.params, &regs),
                InstOp::Tup(ops) => {
                    if ops.is_empty() {
                        Type::Unit
                    } else {
                        Type::Tuple(
                            ops.iter()
                                .map(|o| lookup(o, &block.params, &regs))
                                .collect(),
                        )
                    }
                }
                InstOp::Proj(idx, a) => match lookup(a, &block.params, &regs) {
                    Type::Tuple(items) => {
                        items.get(*idx as usize).cloned().unwrap_or(Type::Unknown)
                    }
                    _ => Type::Unknown,
                },
                InstOp::Inj(_, sum_ty, _) => sum_ty.canonicalize(),
                InstOp::StrSlice(_, _, _) | InstOp::BytesToStr(_) => {
                    Type::Sum(vec![Type::Unit, Type::Str])
                }
                InstOp::BytesSlice(_, _, _) | InstOp::FsRead(_) => {
                    Type::Sum(vec![Type::Unit, Type::Bytes])
                }
                InstOp::ByteAt(_, _) => Type::Sum(vec![Type::Unit, Type::I64]),
                InstOp::ListNew(t) | InstOp::ListOf(t, _) => Type::List(Box::new(t.canonicalize())),
                InstOp::ListPush(xs, _) => lookup(xs, &block.params, &regs),
                InstOp::ListGet(xs, _) => match lookup(xs, &block.params, &regs) {
                    Type::List(elem) => Type::Sum(vec![Type::Unit, *elem]),
                    _ => Type::Unknown,
                },
                InstOp::ListSet(xs, _, _) => match lookup(xs, &block.params, &regs) {
                    Type::List(elem) => Type::Sum(vec![Type::Unit, Type::List(elem)]),
                    _ => Type::Unknown,
                },
                InstOp::MapNew(k, v) => {
                    Type::Map(Box::new(k.canonicalize()), Box::new(v.canonicalize()))
                }
                InstOp::MapGet(m, _) => match lookup(m, &block.params, &regs) {
                    Type::Map(_, v) => Type::Sum(vec![Type::Unit, *v]),
                    _ => Type::Unknown,
                },
                InstOp::MapPut(m, _, _) | InstOp::MapDel(m, _) => lookup(m, &block.params, &regs),
                InstOp::MapKeys(m) => match lookup(m, &block.params, &regs) {
                    Type::Map(k, _) => Type::List(k),
                    _ => Type::Unknown,
                },
                InstOp::Call(target, _) => {
                    let callee = match target {
                        CallTarget::SelfNode => Some(node),
                        CallTarget::Scc(idx) => node
                            .scc_members
                            .get(*idx as usize)
                            .and_then(|id| module.nodes.get(id)),
                        CallTarget::Node(id) => module.nodes.get(id),
                    };
                    callee
                        .map(|c| c.return_type.clone())
                        .unwrap_or(Type::Unknown)
                }
                InstOp::NetCall(_, _) => Type::Sum(vec![Type::Str, Type::Bytes]),
                InstOp::FsWrite(_, _, _) | InstOp::FsRename(_, _) | InstOp::FsRemove(_) => {
                    Type::Sum(vec![Type::Str, Type::Bool])
                }
                InstOp::Emit(_) | InstOp::Assert(_) => Type::Unit,
                InstOp::Hole { ty, .. } => ty.canonicalize(),
            };
            regs.insert(inst.dst, ty);
        }
    }
    regs
}

fn can_reach_without_dom_back_edges(
    region: &Region,
    dom: &[BTreeSet<usize>],
    from_block: usize,
    to_block: usize,
) -> bool {
    let n = region.blocks.len();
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
        for t in region.blocks[cur].term.targets() {
            let next = t.block as usize;
            if next >= n {
                continue;
            }
            // Skip dominating back-edges `{cur -> next | next dominates cur}`
            if dom.get(cur).is_some_and(|dset| dset.contains(&next)) {
                continue;
            }
            if next == to_block {
                return true;
            }
            if !visited[next] {
                visited[next] = true;
                stack.push(next);
            }
        }
    }
    false
}
