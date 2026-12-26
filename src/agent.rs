//! Commuting Swarm Patch Transactions, Content-Addressed Graph Queries, Reverse-Impact
//! Test Selection, and Machine Discovery Manifest for BAIFAI 2.0.

use crate::binary::{FORMAT_VERSION, IR_VERSION, MAX_MODULE_BYTES};
use crate::diagnostic::{Coord, Diagnostic};
use crate::hash::compute_standalone_node_id;
use crate::holes::extract_holes;
use crate::ir::{Block, CallTarget, Effect, Inst, InstOp, Module, Node, NodeId, NodeKind, Region};
use crate::source::TypePool;
use crate::wire::{
    integrate_raw_nodes, node_to_json, parse_operand, parse_raw_block, parse_raw_inst,
    parse_raw_node, RawCallTarget, RawInstOp,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct HoleExpectation {
    pub target: String,
    pub hole_id: u32,
}

/// Fine-grained commuting CAS transaction for parallel multi-agent swarms.
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct PatchTransaction {
    /// Optional strict module-wide compare-and-swap guard.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub base_program_id: Option<String>,
    /// Per-alias CAS preconditions: `{"math.clamp": "#<old_hash>"}` or `{"new.fn": null}`.
    /// Concurrent agents modifying disjoint aliases commute automatically!
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub expect_aliases: BTreeMap<String, Option<String>>,
    /// Per-hole CAS preconditions asserting that `(target, hole_id)` is still an unfilled hole.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub expect_holes: Vec<HoleExpectation>,
    pub operations: Vec<PatchOperation>,
    /// Whether to prune unaliased unreachable orphan nodes after applying the transaction (default: true).
    #[serde(default = "default_true")]
    pub gc: bool,
}

fn default_true() -> bool {
    true
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case")]
pub enum PatchOperation {
    /// Upsert one declaration (convenience single-item form).
    Upsert {
        declaration: Value,
        #[serde(default)]
        preserve_old_callers: bool,
    },
    /// Upsert a batch of declarations (supports mutually-recursive SCCs).
    UpsertBatch {
        declarations: Vec<Value>,
        #[serde(default)]
        preserve_old_callers: bool,
    },
    /// Surgically fill a typed hole `?hole_id` inside `target` without re-emitting the declaration!
    FillHole {
        target: String,
        hole_id: u32,
        #[serde(default)]
        insts: Vec<Value>,
        result: Value,
    },
    /// Surgically replace one basic block inside `(target, region, block)`.
    PatchBlock {
        target: String,
        #[serde(default = "default_body_region")]
        region: String,
        block: u32,
        replacement: Value,
    },
    /// Bind or repoint an alias to an existing `#node_id` or `@alias`.
    SetAlias { alias: String, target: String },
    /// Remove an alias (and garbage-collect unreferenced nodes if `gc` is enabled).
    RemoveAlias { alias: String },
}

fn default_body_region() -> String {
    "body".to_owned()
}

/// Applies a semantic `PatchTransaction` to `base`, returning `(patched_module, modified_node_ids)`.
pub fn apply_patch(
    base: &Module,
    patch: &PatchTransaction,
) -> Result<(Module, BTreeSet<NodeId>), Vec<Diagnostic>> {
    // 1. Verify CAS guards before mutating anything
    if let Some(expected_prog) = &patch.base_program_id {
        let actual = base.program_id();
        if *expected_prog != actual {
            return Err(vec![Diagnostic::error(
                "E_BASE_MISMATCH",
                "patch base_program_id does not match loaded module",
            )
            .detail("expected", expected_prog.clone())
            .detail("found", actual)]);
        }
    }

    let mut cas_diags = Vec::new();
    for (alias, expected_opt) in &patch.expect_aliases {
        let actual_opt = base.aliases.get(alias).copied();
        match (expected_opt, actual_opt) {
            (None, None) => {}
            (None, Some(found)) => {
                cas_diags.push(
                    Diagnostic::error(
                        "E_CAS_MISMATCH",
                        format!("expected alias '{alias}' to be absent, but found #{found}"),
                    )
                    .detail("alias", alias.clone())
                    .detail("expected", Value::Null)
                    .detail("found", found.to_hex()),
                );
            }
            (Some(exp_str), None) => {
                cas_diags.push(
                    Diagnostic::error(
                        "E_CAS_MISMATCH",
                        format!("expected alias '{alias}' -> {exp_str}, but alias is missing"),
                    )
                    .detail("alias", alias.clone())
                    .detail("expected", exp_str.clone())
                    .detail("found", Value::Null),
                );
            }
            (Some(exp_str), Some(found)) => {
                match NodeId::from_hex(exp_str) {
                    Ok(exp_id) if exp_id == found => {}
                    Ok(exp_id) => {
                        cas_diags.push(
                        Diagnostic::error(
                            "E_CAS_MISMATCH",
                            format!("alias '{alias}' CAS mismatch: expected #{exp_id}, found #{found}"),
                        )
                        .detail("alias", alias.clone())
                        .detail("expected", exp_id.to_hex())
                        .detail("found", found.to_hex()),
                    );
                    }
                    Err(e) => cas_diags.push(Diagnostic::error("E_PATCH", e)),
                }
            }
        }
    }

    for hexp in &patch.expect_holes {
        let Some(node) = base.resolve_node(&hexp.target) else {
            cas_diags.push(
                Diagnostic::error(
                    "E_CAS_MISMATCH",
                    format!("expect_holes target '{}' does not exist", hexp.target),
                )
                .detail("target", hexp.target.clone()),
            );
            continue;
        };
        let has_hole = node.regions().into_iter().any(|(_, r)| {
            r.blocks.iter().any(|b| {
                b.insts.iter().any(
                    |i| matches!(i.op, InstOp::Hole { hole_id, .. } if hole_id == hexp.hole_id),
                )
            })
        });
        if !has_hole {
            cas_diags.push(
                Diagnostic::error(
                    "E_CAS_MISMATCH",
                    format!(
                        "expected unfilled hole ?{} in '{}', but hole is absent or already filled",
                        hexp.hole_id, hexp.target
                    ),
                )
                .detail("target", hexp.target.clone())
                .detail("hole_id", hexp.hole_id),
            );
        }
    }

    if !cas_diags.is_empty() {
        return Err(cas_diags);
    }

    // 2. Apply operations sequentially on a working clone
    let mut module = base.clone();
    let mut touched_ids = BTreeSet::new();

    for op in &patch.operations {
        match op {
            PatchOperation::Upsert {
                declaration,
                preserve_old_callers,
            } => {
                apply_upsert_batch(
                    &mut module,
                    std::slice::from_ref(declaration),
                    *preserve_old_callers,
                    &mut touched_ids,
                )?;
            }
            PatchOperation::UpsertBatch {
                declarations,
                preserve_old_callers,
            } => {
                apply_upsert_batch(
                    &mut module,
                    declarations,
                    *preserve_old_callers,
                    &mut touched_ids,
                )?;
            }
            PatchOperation::FillHole {
                target,
                hole_id,
                insts,
                result,
            } => {
                let new_id = apply_fill_hole(
                    &mut module,
                    target,
                    *hole_id,
                    insts,
                    result,
                    &mut touched_ids,
                )?;
                touched_ids.insert(new_id);
            }
            PatchOperation::PatchBlock {
                target,
                region,
                block,
                replacement,
            } => {
                let new_id = apply_patch_block(
                    &mut module,
                    target,
                    region,
                    *block,
                    replacement,
                    &mut touched_ids,
                )?;
                touched_ids.insert(new_id);
            }
            PatchOperation::SetAlias { alias, target } => {
                let id = module.resolve_node(target).map(|n| n.id).ok_or_else(|| {
                    vec![Diagnostic::error(
                        "E_PATCH_TARGET",
                        format!("set_alias target '{target}' not found"),
                    )]
                })?;
                module.aliases.insert(alias.clone(), id);
                touched_ids.insert(id);
            }
            PatchOperation::RemoveAlias { alias } => {
                if module.aliases.remove(alias).is_none() {
                    return Err(vec![Diagnostic::error(
                        "E_PATCH_TARGET",
                        format!("cannot remove missing alias '{alias}'"),
                    )]);
                }
            }
        }
    }

    if patch.gc {
        gc_unreachable(&mut module);
    }

    // Edited tests and changed dependencies require a fresh whole-module proof.
    if !patch.operations.is_empty() || module.nodes.len() != base.nodes.len() {
        module.total_proven = false;
    }
    Ok((module, touched_ids))
}

fn apply_upsert_batch(
    module: &mut Module,
    decls: &[Value],
    preserve_old_callers: bool,
    touched: &mut BTreeSet<NodeId>,
) -> Result<(), Vec<Diagnostic>> {
    let mut diags = Vec::new();
    let mut raw_nodes = Vec::with_capacity(decls.len());
    for d in decls {
        if let Some(rn) = parse_raw_node(d, &TypePool::default(), &mut diags) {
            raw_nodes.push(rn);
        }
    }
    if !diags.is_empty() {
        return Err(diags);
    }

    // Record old NodeIds for bound aliases so we can propagate DAG caller edges when requested
    let mut old_bindings: Vec<(String, NodeId)> = Vec::new();
    for rn in &raw_nodes {
        if let Some(bind) = &rn.bind {
            if let Some(&old_id) = module.aliases.get(bind) {
                old_bindings.push((bind.clone(), old_id));
            }
        }
    }

    let new_ids = integrate_raw_nodes(module, raw_nodes)?;
    for &id in &new_ids {
        touched.insert(id);
    }

    if !preserve_old_callers {
        let mut replacements = BTreeMap::new();
        for (bind, old_id) in old_bindings {
            let new_id = module.aliases[&bind];
            if old_id != new_id {
                replacements.insert(old_id, new_id);
            }
        }
        if !replacements.is_empty() {
            for old_id in replacements.keys() {
                module.nodes.remove(old_id);
                module.certs.remove(old_id);
            }
            propagate_replacements(module, replacements, touched);
        }
    }
    Ok(())
}

fn resolve_raw_call_in_module(
    module: &Module,
    owner_id: NodeId,
    rt: &RawCallTarget,
) -> Result<CallTarget, Diagnostic> {
    match rt {
        RawCallTarget::Node(id) => Ok(CallTarget::Node(*id)),
        RawCallTarget::SelfNode => Ok(CallTarget::SelfNode),
        RawCallTarget::Scc(idx) => Ok(CallTarget::Scc(*idx)),
        RawCallTarget::Alias(alias) => {
            let Some(&id) = module.aliases.get(alias) else {
                return Err(Diagnostic::error(
                    "E_NAME",
                    format!("unknown function alias '@{alias}'"),
                ));
            };
            if id == owner_id {
                Ok(CallTarget::SelfNode)
            } else {
                Ok(CallTarget::Node(id))
            }
        }
    }
}

fn apply_fill_hole(
    module: &mut Module,
    target: &str,
    target_hole_id: u32,
    wire_insts: &[Value],
    result_val: &Value,
    touched: &mut BTreeSet<NodeId>,
) -> Result<NodeId, Vec<Diagnostic>> {
    let Some(old_node) = module.resolve_node(target).cloned() else {
        return Err(vec![Diagnostic::error(
            "E_PATCH_TARGET",
            format!("fill_hole target '{target}' not found"),
        )]);
    };
    if !old_node.scc_members.is_empty() {
        return Err(vec![Diagnostic::error(
            "E_PATCH",
            "fill_hole on a mutual-recursion SCC member requires upsert_batch",
        )]);
    }

    let result_op = parse_operand(result_val).map_err(|e| {
        vec![Diagnostic::error(
            "E_PATCH",
            format!("fill_hole result: {e}"),
        )]
    })?;

    let mut parsed_insts = Vec::with_capacity(wire_insts.len());
    for iv in wire_insts {
        let rinst = parse_raw_inst(iv, &TypePool::default())
            .map_err(|e| vec![Diagnostic::error("E_PATCH", format!("fill_hole inst: {e}"))])?;
        let op = match rinst.op {
            RawInstOp::Resolved(op) => op,
            RawInstOp::Call(rt, args) => {
                let ct =
                    resolve_raw_call_in_module(module, old_node.id, &rt).map_err(|d| vec![d])?;
                InstOp::Call(ct, args)
            }
        };
        parsed_insts.push(Inst { dst: rinst.dst, op });
    }

    let mut updated = old_node.clone();
    let mut found = false;
    let splice_region = |reg_opt: &mut Option<Region>, found: &mut bool| {
        let Some(region) = reg_opt else {
            return;
        };
        for block in &mut region.blocks {
            if let Some(pos) = block.insts.iter().position(
                |inst| matches!(inst.op, InstOp::Hole { hole_id, .. } if hole_id == target_hole_id),
            ) {
                let hole_dst = block.insts[pos].dst;
                let mut replacement = parsed_insts.clone();
                // Bind `hole_dst` seamlessly to `result_op`!
                replacement.push(Inst {
                    dst: hole_dst,
                    op: InstOp::Copy(result_op.clone()),
                });
                block.insts.splice(pos..=pos, replacement);
                *found = true;
                return;
            }
        }
    };

    splice_region(&mut updated.dec, &mut found);
    if !found {
        splice_region(&mut updated.pre, &mut found);
    }
    if !found {
        splice_region(&mut updated.post, &mut found);
    }
    if !found {
        splice_region(&mut updated.body, &mut found);
    }

    if !found {
        return Err(vec![Diagnostic::error(
            "E_PATCH_TARGET",
            format!("hole ?{target_hole_id} not found in '{target}'"),
        )]);
    }

    updated.canonicalize_structure();
    let new_id = compute_standalone_node_id(&updated);
    updated.id = new_id;
    module.nodes.insert(new_id, updated);
    module.certs.remove(&old_node.id);

    if old_node.id != new_id {
        module.nodes.remove(&old_node.id);
        for alias_target in module.aliases.values_mut() {
            if *alias_target == old_node.id {
                *alias_target = new_id;
            }
        }
        let mut map = BTreeMap::new();
        map.insert(old_node.id, new_id);
        propagate_replacements(module, map, touched);
    }
    Ok(new_id)
}

fn apply_patch_block(
    module: &mut Module,
    target: &str,
    region_name: &str,
    block_idx: u32,
    replacement: &Value,
    touched: &mut BTreeSet<NodeId>,
) -> Result<NodeId, Vec<Diagnostic>> {
    let Some(old_node) = module.resolve_node(target).cloned() else {
        return Err(vec![Diagnostic::error(
            "E_PATCH_TARGET",
            format!("patch_block target '{target}' not found"),
        )]);
    };
    if !old_node.scc_members.is_empty() {
        return Err(vec![Diagnostic::error(
            "E_PATCH",
            "patch_block on mutual-recursion SCC member requires upsert_batch",
        )]);
    }
    let alias = module.primary_alias(&old_node.id).map(str::to_owned);
    let mut diags = Vec::new();
    let Some(raw_block) = parse_raw_block(
        replacement,
        region_name,
        block_idx,
        alias.as_deref(),
        &TypePool::default(),
        &mut diags,
    ) else {
        return Err(diags);
    };

    let mut insts = Vec::with_capacity(raw_block.insts.len());
    for ri in raw_block.insts {
        let op = match ri.op {
            RawInstOp::Resolved(op) => op,
            RawInstOp::Call(rt, args) => resolve_raw_call_in_module(module, old_node.id, &rt)
                .map(|ct| InstOp::Call(ct, args))
                .map_err(|d| {
                    vec![d.at_coord(Coord::inst(region_name, block_idx, ri.dst, "call"))]
                })?,
        };
        insts.push(Inst { dst: ri.dst, op });
    }
    let new_block = Block {
        params: raw_block.params,
        is_loop: raw_block.is_loop,
        inv: raw_block.inv,
        dec: raw_block.dec,
        insts,
        term: raw_block.term,
    };

    let mut updated = old_node.clone();
    let region_slot = match region_name {
        "body" => &mut updated.body,
        "pre" => &mut updated.pre,
        "post" => &mut updated.post,
        "dec" => &mut updated.dec,
        other => {
            return Err(vec![Diagnostic::error(
                "E_PATCH",
                format!("unknown region '{other}'"),
            )])
        }
    };
    let Some(reg) = region_slot else {
        return Err(vec![Diagnostic::error(
            "E_PATCH_TARGET",
            format!("node '{target}' does not have region '{region_name}'"),
        )]);
    };
    let Some(slot) = reg.blocks.get_mut(block_idx as usize) else {
        return Err(vec![Diagnostic::error(
            "E_PATCH_TARGET",
            format!(
                "block b{block_idx} out of range in '{target}#{region_name}' (len {})",
                reg.blocks.len()
            ),
        )]);
    };
    *slot = new_block;

    updated.canonicalize_structure();
    let new_id = compute_standalone_node_id(&updated);
    updated.id = new_id;
    module.nodes.insert(new_id, updated);
    module.certs.remove(&old_node.id);

    if old_node.id != new_id {
        module.nodes.remove(&old_node.id);
        for alias_target in module.aliases.values_mut() {
            if *alias_target == old_node.id {
                *alias_target = new_id;
            }
        }
        let mut map = BTreeMap::new();
        map.insert(old_node.id, new_id);
        propagate_replacements(module, map, touched);
    }
    Ok(new_id)
}

/// Transitively updates DAG callers when a dependency `old_id` is replaced by `new_id`,
/// just like Unison's content-addressed update propagation.
fn propagate_replacements(
    module: &mut Module,
    mut mapping: BTreeMap<NodeId, NodeId>,
    touched: &mut BTreeSet<NodeId>,
) {
    loop {
        let mut newly_rewritten: Vec<(NodeId, Node)> = Vec::new();
        for (&id, node) in &module.nodes {
            if mapping.contains_key(&id) || !node.scc_members.is_empty() {
                continue;
            }
            let calls_replaced = node
                .dependencies()
                .iter()
                .any(|dep| mapping.contains_key(dep));
            if !calls_replaced {
                continue;
            }
            let mut cloned = node.clone();
            for reg in [
                &mut cloned.dec,
                &mut cloned.pre,
                &mut cloned.post,
                &mut cloned.body,
            ]
            .into_iter()
            .flatten()
            {
                for b in &mut reg.blocks {
                    for inst in &mut b.insts {
                        if let InstOp::Call(CallTarget::Node(cid), _) = &mut inst.op {
                            if let Some(&new_cid) = mapping.get(cid) {
                                *cid = new_cid;
                            }
                        }
                    }
                }
            }
            cloned.canonicalize_structure();
            let new_id = compute_standalone_node_id(&cloned);
            cloned.id = new_id;
            if new_id != id {
                newly_rewritten.push((id, cloned));
            }
        }
        if newly_rewritten.is_empty() {
            break;
        }
        for (old_id, new_node) in newly_rewritten {
            let new_id = new_node.id;
            module.nodes.remove(&old_id);
            module.nodes.insert(new_id, new_node);
            module.certs.remove(&old_id);
            mapping.insert(old_id, new_id);
            touched.insert(new_id);
            for target in module.aliases.values_mut() {
                if *target == old_id {
                    *target = new_id;
                }
            }
        }
    }
}

/// Garbage-collects unaliased non-test nodes unreachable from any alias or test root.
pub fn gc_unreachable(module: &mut Module) {
    let mut reachable = BTreeSet::new();
    let mut queue = VecDeque::new();

    for &id in module.aliases.values() {
        if reachable.insert(id) {
            queue.push_back(id);
        }
    }
    for (&id, node) in &module.nodes {
        if node.kind == NodeKind::Test && reachable.insert(id) {
            queue.push_back(id);
        }
    }

    while let Some(curr) = queue.pop_front() {
        if let Some(node) = module.nodes.get(&curr) {
            for dep in node.dependencies() {
                if reachable.insert(dep) {
                    queue.push_back(dep);
                }
            }
            for &peer in &node.scc_members {
                if reachable.insert(peer) {
                    queue.push_back(peer);
                }
            }
        }
    }

    module.nodes.retain(|id, _| reachable.contains(id));
    module.certs.retain(|id, _| reachable.contains(id));
}

/// Computes the transitive reverse-impact set of `Test` `NodeId`s affected by `seed_nodes`.
pub fn affected_test_ids(module: &Module, seed_nodes: &BTreeSet<NodeId>) -> BTreeSet<NodeId> {
    let mut reverse_deps: BTreeMap<NodeId, BTreeSet<NodeId>> = BTreeMap::new();
    for (&id, node) in &module.nodes {
        for dep in node.dependencies() {
            reverse_deps.entry(dep).or_default().insert(id);
        }
    }

    let mut visited = seed_nodes.clone();
    let mut queue: VecDeque<NodeId> = seed_nodes.iter().copied().collect();
    while let Some(curr) = queue.pop_front() {
        if let Some(callers) = reverse_deps.get(&curr) {
            for &caller in callers {
                if visited.insert(caller) {
                    queue.push_back(caller);
                }
            }
        }
    }

    visited
        .into_iter()
        .filter(|id| {
            module
                .nodes
                .get(id)
                .is_some_and(|n| n.kind == NodeKind::Test)
        })
        .collect()
}

pub fn graph(module: &Module) -> Value {
    let regions = module.nodes.values().flat_map(Node::regions);
    let insts = regions.flat_map(|(_, region)| region.blocks.iter().flat_map(|b| &b.insts));
    let holes = insts
        .filter(|inst| matches!(inst.op, InstOp::Hole { .. }))
        .count();
    let nodes: Vec<Value> = module
        .nodes
        .values()
        .map(|node| {
            let deps: Vec<String> = node
                .dependencies()
                .into_iter()
                .map(|d| d.to_hex())
                .collect();
            let aliases: Vec<&str> = module
                .aliases
                .iter()
                .filter_map(|(a, id)| (*id == node.id).then_some(a.as_str()))
                .collect();
            json!({
                "node_id": node.id.to_hex(),
                "aliases": aliases,
                "kind": node.kind.as_str(),
                "partial": node.has_holes(),
                "dependencies": deps,
                "certificate": module.certificate_reply(&node.id),
            })
        })
        .collect();

    let aliases: serde_json::Map<String, Value> = module
        .aliases
        .iter()
        .map(|(k, v)| (k.clone(), json!(v.to_hex())))
        .collect();

    json!({
        "program_id": module.program_id(),
        "partial": holes > 0,
        "hole_count": holes,
        "aliases": aliases,
        "nodes": nodes,
    })
}

pub fn query(module: &Module, target: &str) -> Result<Value, Diagnostic> {
    let Some(node) = module.resolve_node(target) else {
        return Err(Diagnostic::error(
            "E_QUERY_TARGET",
            format!("unknown alias or NodeId '{target}'"),
        )
        .detail("target", target));
    };

    let direct_deps: Vec<Value> = node
        .dependencies()
        .into_iter()
        .filter_map(|dep_id| {
            let dep = module.nodes.get(&dep_id)?;
            Some(json!({
                "node_id": dep_id.to_hex(),
                "alias": module.primary_alias(&dep_id),
                "in": dep.params.iter().map(|t| t.to_json()).collect::<Vec<_>>(),
                "out": dep.return_type.to_json(),
                "eff": crate::ir::effect_names(&dep.effects),
            }))
        })
        .collect();

    let direct_dependents: Vec<Value> = module
        .nodes
        .values()
        .filter(|other| other.dependencies().contains(&node.id))
        .map(|other| {
            json!({
                "node_id": other.id.to_hex(),
                "alias": module.primary_alias(&other.id),
                "kind": other.kind.as_str(),
            })
        })
        .collect();

    let affected: Vec<Value> = affected_test_ids(module, &BTreeSet::from([node.id]))
        .into_iter()
        .map(|tid| {
            json!({
                "node_id": tid.to_hex(),
                "alias": module.primary_alias(&tid),
            })
        })
        .collect();

    let node_holes: Vec<Value> = extract_holes(module)?
        .into_iter()
        .filter(|h| h.node_id == node.id.to_hex())
        .map(|h| serde_json::to_value(h).unwrap())
        .collect();

    Ok(json!({
        "program_id": module.program_id(),
        "node": node_to_json(node, module),
        "dependencies": direct_deps,
        "direct_dependents": direct_dependents,
        "affected_tests": affected,
        "holes": node_holes,
        "certificate": module.certificate_reply(&node.id),
    }))
}

pub fn language_schema() -> Value {
    let effects: Vec<&str> = Effect::ALL.iter().map(|e| e.as_str()).collect();
    let beacon_contexts: Value =
        serde_json::from_str(include_str!("../native/standalone/operators.json"))
            .expect("valid Beacon operator contexts");
    json!({
        "language": "BAIFAI",
        "language_version": "2.0.0",
        "ir_version": IR_VERSION,
        "binary_format_version": FORMAT_VERSION,
        "module_extension": ".bf",
        "wire_extension": ".bf2.json",
        "compact_wire_extension": ".bfc",
        "paradigm": [
            "flat_typed_ssa",
            "compact_prefix_wire_bfc",
            "zero_crash_proof_carrying_total_mode",
            "block_parameters",
            "alpha_invariant_content_addressed_sccs",
            "first_class_typed_holes",
            "two_tier_smt_counterexample_verification",
            "dependency_footprint_commuting_cas_patches",
            "register_vm_failure_witnesses"
        ],
        "binary": {
            "magic_hex": "4241494641490002",
            "endianness": "little",
            "header_bytes": 48,
            "flags": {
                "PARTIAL": "0x0001",
                "HAS_CERTS": "0x0002",
                "TOTAL_PROVEN": "0x0004"
            },
            "sections": [
                "type_table",
                "constant_pools",
                "sorted_node_table_by_32b_sha256",
                "sorted_alias_directory",
                "optional_verification_certificates"
            ],
            "maximum_module_bytes": MAX_MODULE_BYTES
        },
        "types": {
            "primitives": ["unit", "bool", "i64", "bytes", "str"],
            "compound": [
                {"tuple": ["T0", "T1"]},
                {"sum": ["T0", "T1"]},
                {"list": "T"},
                {"map": ["K", "V"]}
            ]
        },
        "operands": {
            "inline_literals": ["null (unit)", "true | false (bool)", "signed 64-bit integer (i64)"],
            "param": "$0..$N",
            "post_return": "$ret",
            "block_param": "^0..^M",
            "ssa_reg": "%0..%R"
        },
        "opcodes": [
            "const_str", "const_bytes", "copy",
            "add", "sub", "mul", "div", "mod", "neg",
            "wadd", "wsub", "wmul", "bit_and", "bit_or", "bit_xor", "shl", "shr", "ushr",
            "eq", "ne", "lt", "le", "gt", "ge",
            "not", "and", "or", "sel",
            "tup", "proj", "inj",
            "str_len", "bytes_len", "str_concat", "bytes_concat", "str_slice", "bytes_slice", "byte_at", "str_to_bytes", "bytes_to_str",
            "list_new", "list_of", "list_len", "list_push", "list_get", "list_set",
            "map_new", "map_len", "map_get", "map_put", "map_del", "map_keys",
            "call", "call_self", "call_scc",
            "emit", "clock_now", "rand_i64", "fs_read", "net_call",
            "fs_write", "fs_rename", "fs_remove",
            "assert", "hole"
        ],
        "terminators": ["ret", "jmp", "br", "match", "trap"],
        "effects": effects,
        "contracts": {
            "pre": "pure bool region over $0..$N",
            "post": "pure bool region over $0..$N and $ret",
            "dec": "pure i64 termination measure; must satisfy 0 <= next < prev across recursive/loop back-edges"
        },
        "verification": {
            "tier_1": [
                "native-exhaustive",
                "native-dbm-zone",
                "native-adt-cfg-scalarizer",
                "native-structural-induction",
                "native-measure-induction",
                "native-adversary"
            ],
            "tier_2": "SMT-LIB 2.6 QF_BV (--emit-smt2); a solver may propose a counterexample, never a proof",
            "certificates": ["proven", "bounded_pass", "refuted", "claimed"],
            "claimed": "stored in the file, not checked in this run; see `verdict`",
            "strict_total_gate": "baifai build-total / baifai check --strict-total (embeds FLAG_TOTAL_PROVEN = 0x0004)"
        },
        "beacon_operator_contexts": beacon_contexts,
        "compact_wire_intrinsics": [
            "type", "adt", "fn[T]", "fn 0..8:e", "bits", "putbits",
            "packed", "bitstruct", "field", "putfield", "field_offset", "b2i",
            "txn", "txn_result", "txn_reason", "cas", "newer", "case", "get_or",
            "sadd", "ssub", "smul", "sdiv_or", "smod_or", "clamp",
            "mul_shr", "mul_shr_q12", "i64_to_str", "u8_list_to_bytes", "bytes_rep",
            "pack4", "lane4", "swar_dot4", "swar_lerp4", "rescale",
            "range", "map", "filter", "fold", "foldi", "tabulate", "scan", "cata", "bi", "?", "|>",
            "!bf2p", "!rec", "!tbl", "!codec", "!fsm", "!use", "!tag", "upd"
        ],
        "patch_operations": [
            "upsert",
            "upsert_batch",
            "fill_hole",
            "patch_block",
            "set_alias",
            "remove_alias"
        ],
        "commands": [
            "schema", "assemble", "build-total", "compact", "check", "inspect", "holes",
            "verify", "faults", "run", "trace", "query", "graph",
            "patch", "commit", "serve", "sync", "evolve", "bootstrap", "self-build", "bindgen"
        ],
        "self_hosting": {
            "source": "compiler/compiler.bf2.json",
            "bootstrap": "baifai bootstrap --output-stage2 target/baifai/compiler.bf --json",
            "build": "baifai self-build SOURCE.bf2.json OUTPUT.bf --json",
            "input": "flat_ssa_json",
            "compact_frontend": "host lowering (.bfc), mandatory guest compilation and byte comparison",
            "emit_source": "baifai inspect MODULE.bf --source",
            "type_pool": "zero-based integer references in type positions to closed structural types",
            "host_only": ["bfc_lowering", "genes", "proof_generation"],
            "compiler_entrypoint": "selfhost.compile_wire_to_bf"
        },
        "candidate_evaluation": {
            "method": "eval_candidates",
            "required": ["candidates"],
            "options": ["workspace","verify","require_proven","allow_partial"],
            "result": ["base_program_id","best_candidate_index","best_transaction","rankings"],
            "requires_unchanged_nonempty_tests": true
        },
        "evolution_protocol": {
            "selection": "safety_clamped_thompson_sampling",
            "promotion": "evolve gate --population PATH",
            "discovery": "schema --compact",
            "default_safety_floor": 0.75,
            "anti_sybil_weighting": "min(5.0, sqrt(k)) per authenticated identity per epoch",
            "gene_classes": ["prelude", "verifier_tactic", "wire_extension"],
            "token_benchmark": {
                "command": "baifai evolve compare PLAN.json RESULTS.json --json",
                "metric": "all_input_and_output_tokens_including_failures_per_success",
                "meters": ["provider_usage", "visible_text"],
                "protocol": "bench/README.md",
                "advisory_only": true
            },
            "lateral_transfer": "automated pairwise crossover of compatible active genes",
            "final_session_cycle": "baifai evolve report MODULE.bf"
        },
        "default_runtime_limits": {
            "max_steps": 100000,
            "max_depth": 1000
        }
    })
}

/// Derives a minimal token-budgeted signature and operator guide directly from
/// `language_schema()` for a target task profile (`int`, `adt`, `total`, `core`).
pub fn profile_guide(profile: &str) -> Result<Value, Diagnostic> {
    let schema = language_schema();
    let intrinsics: BTreeSet<&str> = schema["compact_wire_intrinsics"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(Value::as_str)
        .collect();
    let opcodes: BTreeSet<&str> = schema["opcodes"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(Value::as_str)
        .collect();

    let check = |need_intr: &[&str], need_ops: &[&str]| -> Result<(), Diagnostic> {
        for k in need_intr {
            if !intrinsics.contains(k) {
                return Err(Diagnostic::error(
                    "E_SCHEMA_DRIFT",
                    format!("profile '{profile}' requires missing compact intrinsic '{k}'"),
                ));
            }
        }
        for op in need_ops {
            if !opcodes.contains(op) {
                return Err(Diagnostic::error(
                    "E_SCHEMA_DRIFT",
                    format!("profile '{profile}' requires missing core opcode '{op}'"),
                ));
            }
        }
        Ok(())
    };

    let guide = match profile {
        "first" => {
            check(&["fn 0..8:e", "clamp", "sadd"], &["add"])?;
            "fn f 2:(sadd $0 $1) clamp"
        }
        "int" => {
            check(
                &[
                    "fn 0..8:e",
                    "clamp",
                    "sadd",
                    "sdiv_or",
                    "bits",
                    "putbits",
                    "range",
                    "fold",
                ],
                &["add", "sub", "mul", "lt", "eq", "and", "or", "sel"],
            )?;
            "fn f 3:(+ $0 $1) ops:+ - * < == & | if sel clamp sadd sdiv_or bits putbits; (fold (range a n) z @g x)->g(acc,i,x)"
        }
        "adt" => {
            check(
                &[
                    "adt", "?", "|>", "cata", "map", "filter", "fold", "tabulate", "scan",
                ],
                &["tup", "proj", "inj"],
            )?;
            "T0=(* '0 '1); adt E=Lit(I)|Add(E E); fn f(I)->R<S,I>:(|> (@g $0)? (sadd 1) ok); (cata e 0 ((Lit x) x) ((Add a b) (sadd a b)))"
        }
        "total" => {
            check(
                &[
                    "sadd", "ssub", "smul", "sdiv_or", "clamp", "bi", "cata", "range", "fold",
                ],
                &["assert"],
            )?;
            "fn f(I)->R<S,I> ! (match $r ((_) true) ((v) (>= v 0))):(ok (clamp $0 0 99)); BigInt:(bi x) (bi+ a b) (bi* a b) (bi_to_str a)"
        }
        "core" => {
            check(&[], &["add", "call", "tup", "proj", "inj", "hole"])?;
            r#"{"ir_version":2,"name":"m","type_pool":[{"sum":["str","i64"]}],"declarations":[{"k":"fn","bind":"f","in":["i64"],"out":0,"eff":[],"body":{"b":[{"p":[],"i":[[0,"inj",1,0,"$0"]],"t":["ret","%0"]}]}}]}"#
        }
        "game" => {
            check(
                &[
                    "!bf2p",
                    "!rec",
                    "!tbl",
                    "!codec",
                    "!fsm",
                    "!use",
                    "upd",
                    "swar_dot4",
                ],
                &["tup", "proj"],
            )?;
            "!bf2p m; !rec R(x:I y:I); !fn f(R I)->R %nx = sadd $0.x $1 ret (upd R $0 x %nx)"
        }
        other => {
            return Err(Diagnostic::error(
                "E_PROFILE",
                format!(
                    "unknown schema guide profile '{other}' (expected first, int, adt, total, core, or game)"
                ),
            ));
        }
    };

    let structural_tokens = crate::compact::count_wire_tokens(guide);
    Ok(json!({
        "profile": profile,
        "derived_from_schema": true,
        "bytes": guide.len(),
        "structural_tokens": structural_tokens,
        "guide": guide,
    }))
}

/// Small discovery surface. Syntax metadata and the full lists come from the
/// canonical manifest, so agents can fetch details without a second vocabulary.
pub fn discovery_index(s: &Value) -> Value {
    json!({
        "language": s["language"],
        "version": s["language_version"],
        "ir": s["ir_version"],
        "formats": [".bfc",".bfp",".bf2.json",".bf"],
        "full": "schema",
        "guides": ["first", "int", "adt", "total", "core", "game"],
        "verify": ["build-total","run"],
        "types": ["unit","bool","i64","bytes","str","tuple","sum","list","map"],
        "ops": s["opcodes"],
        "compact": s["compact_wire_intrinsics"],
        "effects": s["effects"],
        "terms": s["terminators"],
        "edit": s["patch_operations"]
    })
}
