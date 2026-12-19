//! First-class Typed Hole (`?hole`) Synthesis Brief extraction for parallel swarm subagents.

use crate::check::{compute_dominators, infer_region_types};
use crate::ir::{effect_names, InstOp, Module, Node, Operand, Region, Terminator, Type};
use crate::wire::{inst_to_json, operand_to_json, region_to_json};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::BTreeMap;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ScopeSlot {
    #[serde(rename = "ref")]
    pub reference: String,
    #[serde(rename = "type")]
    pub ty: Value,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub def: Option<Value>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct HoleBrief {
    pub hole_id: u32,
    pub node_id: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub alias: Option<String>,
    pub region: String,
    pub block: u32,
    pub reg: u32,
    pub expected_type: Value,
    pub allowed_effects: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub hints: Vec<Value>,
    pub in_scope: Vec<ScopeSlot>,
    pub path_conditions: Vec<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub post_goal: Option<Value>,
}

/// Extracts complete, self-contained synthesis briefs for every `hole` instruction in `module`.
pub fn extract_holes(module: &Module) -> Vec<HoleBrief> {
    let mut briefs = Vec::new();
    for node in module.nodes.values() {
        for (region_name, region) in node.regions() {
            extract_region_holes(node, module, region_name, region, &mut briefs);
        }
    }
    briefs
}

fn extract_region_holes(
    node: &Node,
    module: &Module,
    region_name: &str,
    region: &Region,
    out: &mut Vec<HoleBrief>,
) {
    if !region.has_holes() {
        return;
    }
    let allow_ret = region_name == "post";
    let reg_types = infer_region_types(node, module, region, allow_ret);
    let (_reachable, dom) = compute_dominators(region);

    // Map each SSA register to `(block_idx, inst_idx, &Inst)`
    let mut reg_defs = BTreeMap::new();
    for (b_idx, b) in region.blocks.iter().enumerate() {
        for (i_idx, inst) in b.insts.iter().enumerate() {
            reg_defs.insert(inst.dst, (b_idx, i_idx, inst));
        }
    }

    // Build predecessor list for dominating branch predicate extraction
    let n = region.blocks.len();
    let mut preds: Vec<Vec<usize>> = vec![Vec::new(); n];
    for (b_idx, b) in region.blocks.iter().enumerate() {
        for t in b.term.targets() {
            if (t.block as usize) < n {
                preds[t.block as usize].push(b_idx);
            }
        }
    }

    let allowed_effects: Vec<String> = if region_name == "body" {
        effect_names(&node.effects)
            .into_iter()
            .map(str::to_owned)
            .collect()
    } else {
        Vec::new()
    };

    let post_goal = if region_name == "body" {
        node.post.as_ref().map(|p| region_to_json(p, module, node))
    } else {
        None
    };

    let alias = module.primary_alias(&node.id).map(str::to_owned);

    for (b_idx, block) in region.blocks.iter().enumerate() {
        for (i_idx, inst) in block.insts.iter().enumerate() {
            let InstOp::Hole { hole_id, ty, hints } = &inst.op else {
                continue;
            };

            let mut in_scope = Vec::new();
            for (p_idx, p_ty) in node.params.iter().enumerate() {
                in_scope.push(ScopeSlot {
                    reference: format!("${p_idx}"),
                    ty: p_ty.to_json(),
                    def: None,
                });
            }
            if allow_ret {
                in_scope.push(ScopeSlot {
                    reference: "$ret".to_owned(),
                    ty: node.return_type.to_json(),
                    def: None,
                });
            }
            for (bp_idx, bp_ty) in block.params.iter().enumerate() {
                in_scope.push(ScopeSlot {
                    reference: format!("^{bp_idx}"),
                    ty: bp_ty.to_json(),
                    def: None,
                });
            }
            for (&r_id, &(def_b, def_i, def_inst)) in &reg_defs {
                let dominates = if def_b == b_idx {
                    def_i < i_idx
                } else {
                    dom.get(b_idx).is_some_and(|d| d.contains(&def_b))
                };
                if dominates {
                    let r_ty = reg_types.get(&r_id).cloned().unwrap_or(Type::Unknown);
                    in_scope.push(ScopeSlot {
                        reference: format!("%{r_id}"),
                        ty: r_ty.to_json(),
                        def: Some(inst_to_json(def_inst, module, node)),
                    });
                }
            }

            let hint_vals: Vec<Value> = hints
                .iter()
                .map(|op| {
                    let hty = operand_type(op, node, &block.params, &reg_types, allow_ret);
                    json!({
                        "ref": operand_to_json(op),
                        "type": hty.to_json(),
                    })
                })
                .collect();

            // Extract active path conditions from `pre` and dominating single-edge branch decisions
            let mut path_conditions = Vec::new();
            if region_name == "body" {
                if let Some(pre) = &node.pre {
                    path_conditions.push(json!({
                        "source": "pre",
                        "region": region_to_json(pre, module, node),
                    }));
                }
            }
            if let Some(dom_set) = dom.get(b_idx) {
                for &d_block in dom_set {
                    if d_block == b_idx {
                        continue;
                    }
                    match &region.blocks[d_block].term {
                        Terminator::Br {
                            cond,
                            then_target,
                            else_target,
                        } => {
                            let t_b = then_target.block as usize;
                            let e_b = else_target.block as usize;
                            if t_b != e_b {
                                if dom_set.contains(&t_b) && preds[t_b].len() == 1 {
                                    path_conditions.push(json!({
                                        "source": format!("b{d_block}->b{t_b}"),
                                        "holds": true,
                                        "cond": describe_cond(cond, &reg_defs, module, node),
                                    }));
                                } else if dom_set.contains(&e_b) && preds[e_b].len() == 1 {
                                    path_conditions.push(json!({
                                        "source": format!("b{d_block}->b{e_b}"),
                                        "holds": false,
                                        "cond": describe_cond(cond, &reg_defs, module, node),
                                    }));
                                }
                            }
                        }
                        Terminator::Match { scrutinee, arms } => {
                            for (v_idx, arm) in arms.iter().enumerate() {
                                let a_b = arm.block as usize;
                                if dom_set.contains(&a_b) && preds[a_b].len() == 1 {
                                    path_conditions.push(json!({
                                        "source": format!("b{d_block}->b{a_b}"),
                                        "match_scrutinee": operand_to_json(scrutinee),
                                        "variant_index": v_idx,
                                    }));
                                }
                            }
                        }
                        _ => {}
                    }
                }
            }

            out.push(HoleBrief {
                hole_id: *hole_id,
                node_id: node.id.to_hex(),
                alias: alias.clone(),
                region: region_name.to_owned(),
                block: b_idx as u32,
                reg: inst.dst,
                expected_type: ty.to_json(),
                allowed_effects: allowed_effects.clone(),
                hints: hint_vals,
                in_scope,
                path_conditions,
                post_goal: post_goal.clone(),
            });
        }
    }
}

fn operand_type(
    op: &Operand,
    node: &Node,
    block_params: &[Type],
    reg_types: &BTreeMap<u32, Type>,
    allow_ret: bool,
) -> Type {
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
        Operand::BlockParam(i) => block_params
            .get(*i as usize)
            .cloned()
            .unwrap_or(Type::Unknown),
        Operand::Reg(r) => reg_types.get(r).cloned().unwrap_or(Type::Unknown),
    }
}

fn describe_cond(
    cond: &Operand,
    reg_defs: &BTreeMap<u32, (usize, usize, &crate::ir::Inst)>,
    module: &Module,
    node: &Node,
) -> Value {
    if let Operand::Reg(r) = cond {
        if let Some((_, _, def_inst)) = reg_defs.get(r) {
            return inst_to_json(def_inst, module, node);
        }
    }
    operand_to_json(cond)
}
