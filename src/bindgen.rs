//! Files that let other languages use a module (`baifai bindgen`), and the guest compiler as a C program.
//!
//! The generator of the files is written in BAIFAI: `toolchain/bindgen_app.bfc`. The command written in
//! BAIFAI has it built in and this one runs it in the interpreter, so both write the same bytes. Only
//! the C program of the guest compiler, which `app-build` runs instead of interpreting it, is made here.

use crate::diagnostic::Diagnostic;
use crate::ir::{CallTarget, InstOp, Module, NodeId, NodeKind, Operand, Region, Terminator};
use crate::vm::{RuntimeValue as V, Vm, VmConfig};
use serde_json::{Map, Value};
use std::collections::BTreeMap;
use std::fmt::Write as _;

/// The source of the generator.
pub const GENERATOR: &[u8] = include_bytes!("../toolchain/bindgen_app.bfc");

/// What the generator makes of a module.
pub struct Bindings {
    /// Name and content, in the order in which the command names them.
    pub files: Vec<(String, String)>,
    /// `left_out`: the functions that a target has no form for. `renamed`: the functions that have
    /// another name in a file than usual. Only what there is to say.
    pub fields: Map<String, Value>,
    /// The same in words, for the end of a reply.
    pub words: String,
}

/// Runs the public function `name` of the generator, which returns a message or a value.
fn run_generator(name: &str, args: Vec<V>) -> Result<V, Diagnostic> {
    let generator = crate::compact::decode_compact_wire(GENERATOR).map_err(|mut d| d.remove(0))?;
    // Every function of the generator ends, so its steps need no limit.
    let config = VmConfig {
        max_steps: usize::MAX,
        ..VmConfig::pure_default()
    };
    let node = &generator.nodes[&generator.aliases[name]];
    match Vm::new(&generator, config, None).eval_function(node, args)? {
        V::Sum {
            tag: 0, payload, ..
        } => Err(coded(&payload.display())),
        V::Sum { payload, .. } => Ok((*payload).clone()),
        other => Ok(other),
    }
}

/// An error of the generator, whose text starts with the code.
fn coded(text: &str) -> Diagnostic {
    let (code, message) = text.split_once(": ").unwrap_or(("E_BINDGEN", text));
    Diagnostic::error(code, message)
}

/// What is wrong with a module whose function or test `name` has an effect.
pub fn has_an_effect(name: &str) -> Diagnostic {
    match run_generator("has_an_effect", vec![V::str(name.to_owned())]) {
        Ok(text) => coded(&text.display()),
        Err(fault) => fault,
    }
}

/// Whether a `.bf` module is without effects, as everything that is generated has to be.
pub fn check_no_effects(module: &Module) -> Result<(), Diagnostic> {
    let bf = crate::binary::encode_module(module)?;
    run_generator("check_no_effects", vec![V::bytes(bf)]).map(|_| ())
}

/// The names of all files that any target writes.
pub fn made_names() -> Vec<String> {
    match run_generator("made_names", Vec::new()) {
        Ok(V::List(_, names)) => names.iter().map(V::display).collect(),
        _ => Vec::new(),
    }
}

/// The name and the text of a generated file.
fn named_file(file: &V) -> (String, String) {
    let V::Tuple(file) = file else {
        unreachable!("a file is a pair")
    };
    let V::Bytes(bytes) = &file[1] else {
        unreachable!("a file holds bytes")
    };
    let text = String::from_utf8_lossy(bytes).into_owned();
    (file[0].display(), text)
}

/// The files of a comma-separated list of targets for a pure and complete `.bf` module.
pub fn generate(bf: &[u8], targets: &str) -> Result<Bindings, Diagnostic> {
    let args = vec![V::bytes(bf.to_vec()), V::str(targets.to_owned())];
    let V::Tuple(made) = run_generator("emit_bindgen_files", args)? else {
        unreachable!("the generator returns four values")
    };
    let V::List(_, files) = &made[0] else {
        unreachable!("the first is the list of files")
    };
    let mut fields = Map::new();
    for text in made[1..3].iter().map(V::display).filter(|t| !t.is_empty()) {
        let object = format!("{{{}}}", &text[1..]);
        let field: Map<String, Value> =
            serde_json::from_str(&object).expect("a field of a JSON object");
        fields.extend(field);
    }
    Ok(Bindings {
        files: files.iter().map(named_file).collect(),
        fields,
        words: made[3].display(),
    })
}

pub fn generate_bindings(
    module: &Module,
    targets: &[String],
) -> Result<BTreeMap<String, String>, Diagnostic> {
    generate_bindings_with_page(module, targets, None)
}

/// Like [`generate_bindings`], with the application's own HTML page for the `app4k` target.
pub fn generate_bindings_with_page(
    module: &Module,
    targets: &[String],
    page_host: Option<&str>,
) -> Result<BTreeMap<String, String>, Diagnostic> {
    let bf = crate::binary::encode_module(module)?;
    let Some(page) = page_host else {
        let made = generate(&bf, &targets.join(","))?;
        return Ok(made.files.into_iter().collect());
    };
    let rest: Vec<&str> = targets
        .iter()
        .flat_map(|t| t.split(',').map(str::trim))
        .filter(|t| !matches!(*t, "app4k" | "html4k"))
        .collect();
    let mut files = BTreeMap::new();
    if !rest.is_empty() {
        files.extend(generate(&bf, &rest.join(","))?.files);
    }
    let args = vec![V::bytes(bf), V::str(page.to_owned())];
    files.extend([named_file(&run_generator("emit_app_page", args)?)]);
    Ok(files)
}

fn node_ident_map(module: &Module) -> BTreeMap<NodeId, String> {
    let mut map = BTreeMap::new();
    for (idx, nid) in module.nodes.keys().enumerate() {
        map.insert(*nid, format!("bf_n{idx}"));
    }
    map
}

// ============================================================================
// The guest compiler as a C program
// ============================================================================

fn c_op(op: &Operand) -> String {
    match op {
        Operand::Unit => "v_unit()".to_owned(),
        Operand::Bool(b) => format!("v_bool({})", i32::from(*b)),
        Operand::I64(n) => {
            if *n == i64::MIN {
                "v_i64(-9223372036854775807LL - 1LL)".to_owned()
            } else {
                format!("v_i64({n}LL)")
            }
        }
        Operand::Param(i) => format!("a{i}"),
        Operand::Ret => "res".to_owned(),
        Operand::BlockParam(i) => format!("bp[{i}]"),
        Operand::Reg(i) => format!("r[{i}]"),
    }
}

fn compute_c11_dominators(region: &Region) -> Vec<std::collections::BTreeSet<usize>> {
    use std::collections::BTreeSet;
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

fn emit_c11_region(
    module: &Module,
    own_id: NodeId,
    region: &Region,
    names: &BTreeMap<NodeId, String>,
    has_dec: bool,
    prefix: &str,
) -> Result<String, Diagnostic> {
    let own_name = names[&own_id].as_str();
    let scc = module.nodes[&own_id].scc_members.as_slice();
    let mut out = String::new();
    let max_reg = region.register_count();
    let max_bp = region
        .blocks
        .iter()
        .map(|b| b.params.len())
        .max()
        .unwrap_or(0);
    if max_reg > 0 {
        let _ = writeln!(out, "    ktr_val_t r[{max_reg}] = {{0}}; (void)r;");
    }
    if max_bp > 0 {
        let _ = writeln!(out, "    ktr_val_t bp[{max_bp}] = {{0}}; (void)bp;");
    }
    let has_loop_dec = region.blocks.iter().any(|b| b.is_loop && b.dec.is_some());
    let dom = if has_loop_dec {
        compute_c11_dominators(region)
    } else {
        Vec::new()
    };
    for (bi, blk) in region.blocks.iter().enumerate() {
        if blk.is_loop && blk.dec.is_some() {
            let _ = writeln!(
                out,
                "    int64_t lprev_{bi} = 0; int lhas_{bi} = 0; int lback_{bi} = 0;"
            );
        }
    }
    let _ = writeln!(out, "    goto {prefix}_B0;");
    for (bi, blk) in region.blocks.iter().enumerate() {
        let _ = writeln!(out, "{prefix}_B{bi}: ;");
        for inst in &blk.insts {
            let rhs = match &inst.op {
                InstOp::ConstStr(s) => {
                    let bytes = s.as_bytes();
                    format!("v_str({}, {}u)", c_byte_lit(bytes), bytes.len())
                }
                InstOp::ConstBytes(bs) => {
                    format!("v_bytes((const uint8_t*){}, {}u)", c_byte_lit(bs), bs.len())
                }
                InstOp::Copy(a) => c_op(a),
                InstOp::Add(a, b) => format!("op_add({}, {})", c_op(a), c_op(b)),
                InstOp::Sub(a, b) => format!("op_sub({}, {})", c_op(a), c_op(b)),
                InstOp::Mul(a, b) => format!("op_mul({}, {})", c_op(a), c_op(b)),
                InstOp::Div(a, b) => format!("op_div({}, {})", c_op(a), c_op(b)),
                InstOp::Mod(a, b) => format!("op_mod({}, {})", c_op(a), c_op(b)),
                InstOp::Neg(a) => format!("op_neg({})", c_op(a)),
                InstOp::WAdd(a, b) => format!("op_wadd({}, {})", c_op(a), c_op(b)),
                InstOp::WSub(a, b) => format!("op_wsub({}, {})", c_op(a), c_op(b)),
                InstOp::WMul(a, b) => format!("op_wmul({}, {})", c_op(a), c_op(b)),
                InstOp::BitAnd(a, b) => format!("v_i64(({}).i & ({}).i)", c_op(a), c_op(b)),
                InstOp::BitOr(a, b) => format!("v_i64(({}).i | ({}).i)", c_op(a), c_op(b)),
                InstOp::BitXor(a, b) => format!("v_i64(({}).i ^ ({}).i)", c_op(a), c_op(b)),
                InstOp::Shl(a, b) => format!("op_shl({}, {})", c_op(a), c_op(b)),
                InstOp::Shr(a, b) => format!("op_shr({}, {})", c_op(a), c_op(b)),
                InstOp::UShr(a, b) => format!("op_ushr({}, {})", c_op(a), c_op(b)),
                InstOp::Eq(a, b) => format!("v_bool(v_cmp({}, {}) == 0)", c_op(a), c_op(b)),
                InstOp::Ne(a, b) => format!("v_bool(v_cmp({}, {}) != 0)", c_op(a), c_op(b)),
                InstOp::Lt(a, b) => format!("v_bool(({}).i < ({}).i)", c_op(a), c_op(b)),
                InstOp::Le(a, b) => format!("v_bool(({}).i <= ({}).i)", c_op(a), c_op(b)),
                InstOp::Gt(a, b) => format!("v_bool(({}).i > ({}).i)", c_op(a), c_op(b)),
                InstOp::Ge(a, b) => format!("v_bool(({}).i >= ({}).i)", c_op(a), c_op(b)),
                InstOp::Not(a) => format!("v_bool(!({}).i)", c_op(a)),
                InstOp::And(a, b) => {
                    format!("v_bool((({}).i != 0) && (({}).i != 0))", c_op(a), c_op(b))
                }
                InstOp::Or(a, b) => {
                    format!("v_bool((({}).i != 0) || (({}).i != 0))", c_op(a), c_op(b))
                }
                InstOp::Sel(c, t, e) => {
                    format!("(({}).i ? ({}) : ({}))", c_op(c), c_op(t), c_op(e))
                }
                InstOp::Tup(xs) => {
                    if xs.is_empty() {
                        "v_unit()".to_owned()
                    } else {
                        let items: Vec<String> = xs.iter().map(c_op).collect();
                        format!(
                            "v_tup((const ktr_val_t[]){{{}}}, {}u)",
                            items.join(", "),
                            xs.len()
                        )
                    }
                }
                InstOp::Proj(idx, a) => format!("v_proj({}, {idx}u)", c_op(a)),
                InstOp::Inj(tag, _, a) => format!("v_inj({tag}u, {})", c_op(a)),
                InstOp::StrLen(a)
                | InstOp::BytesLen(a)
                | InstOp::ListLen(a)
                | InstOp::MapLen(a) => {
                    format!("v_i64((int64_t)({}).len)", c_op(a))
                }
                InstOp::StrConcat(a, b) => format!("op_scat({}, {})", c_op(a), c_op(b)),
                InstOp::BytesConcat(a, b) => format!("op_bcat({}, {})", c_op(a), c_op(b)),
                InstOp::StrSlice(s, lo, hi) => {
                    format!("op_sslice({}, {}, {})", c_op(s), c_op(lo), c_op(hi))
                }
                InstOp::BytesSlice(b, lo, hi) => {
                    format!("op_bslice({}, {}, {})", c_op(b), c_op(lo), c_op(hi))
                }
                InstOp::ByteAt(b, i) => format!("op_bat({}, {})", c_op(b), c_op(i)),
                InstOp::StrToBytes(s) => format!(
                    "v_bytes((const uint8_t*)({}).ptr, ({}).len)",
                    c_op(s),
                    c_op(s)
                ),
                InstOp::BytesToStr(b) => format!("op_b2s({})", c_op(b)),
                InstOp::ListNew(_) => "v_list(NULL, 0u)".to_owned(),
                InstOp::ListOf(_, xs) => {
                    if xs.is_empty() {
                        "v_list(NULL, 0u)".to_owned()
                    } else {
                        let items: Vec<String> = xs.iter().map(c_op).collect();
                        format!(
                            "v_list((const ktr_val_t[]){{{}}}, {}u)",
                            items.join(", "),
                            xs.len()
                        )
                    }
                }
                InstOp::ListPush(xs, v) => format!("op_lpush({}, {})", c_op(xs), c_op(v)),
                InstOp::ListGet(xs, i) => format!("op_lget({}, {})", c_op(xs), c_op(i)),
                InstOp::ListSet(xs, i, v) => {
                    format!("op_lset({}, {}, {})", c_op(xs), c_op(i), c_op(v))
                }
                InstOp::MapNew(_, _) => "v_map(NULL, 0u)".to_owned(),
                InstOp::MapGet(m, k) => format!("op_mget({}, {})", c_op(m), c_op(k)),
                InstOp::MapPut(m, k, v) => {
                    format!("op_mput({}, {}, {})", c_op(m), c_op(k), c_op(v))
                }
                InstOp::MapDel(m, k) => format!("op_mdel({}, {})", c_op(m), c_op(k)),
                InstOp::MapKeys(m) => format!("op_mkeys({})", c_op(m)),
                InstOp::Call(target, args) => {
                    let mut call_args: Vec<String> = args.iter().map(c_op).collect();
                    let fn_ident = match target {
                        CallTarget::Node(nid) => {
                            if module.nodes[nid].dec.is_some() {
                                let same_scc = *nid == own_id || scc.contains(nid);
                                if same_scc && has_dec {
                                    call_args.push("fdec".to_owned());
                                    call_args.push("1".to_owned());
                                } else {
                                    call_args.push("0LL".to_owned());
                                    call_args.push("0".to_owned());
                                }
                            }
                            names[nid].clone()
                        }
                        CallTarget::SelfNode => {
                            if has_dec {
                                call_args.push("fdec".to_owned());
                                call_args.push("1".to_owned());
                            }
                            own_name.to_owned()
                        }
                        CallTarget::Scc(k) => {
                            let target_id = scc[*k as usize];
                            if module.nodes[&target_id].dec.is_some() {
                                if has_dec {
                                    call_args.push("fdec".to_owned());
                                    call_args.push("1".to_owned());
                                } else {
                                    call_args.push("0LL".to_owned());
                                    call_args.push("0".to_owned());
                                }
                            }
                            names[&target_id].clone()
                        }
                    };
                    format!("{fn_ident}({})", call_args.join(", "))
                }
                InstOp::Assert(a) => format!("op_req({})", c_op(a)),
                _ => {
                    return Err(Diagnostic::error(
                        "E_BINDGEN_OP",
                        "impure or hole op in freestanding C11 backend",
                    ));
                }
            };
            let _ = writeln!(out, "    r[{}] = {rhs};", inst.dst);
        }
        if let Some(inv_op) = &blk.inv {
            let _ = writeln!(out, "    (void)op_req({});", c_op(inv_op));
        }
        if blk.is_loop {
            if let Some(d) = &blk.dec {
                let _ = writeln!(
                    out,
                    "    {{ int64_t _cd = ({}).i; if (lback_{bi} && (_cd < 0 || (lhas_{bi} && _cd >= lprev_{bi}))) ktr_fault(); lprev_{bi} = _cd; lhas_{bi} = 1; }}",
                    c_op(d)
                );
            }
        }
        let emit_jump = |out_s: &mut String, t: &crate::ir::BranchTarget, pay: Option<&str>| {
            let mut moves = Vec::new();
            if let Some(p) = pay {
                moves.push(p.to_owned());
            }
            for a in &t.args {
                moves.push(c_op(a));
            }
            out_s.push_str("    { ");
            for (j, m) in moves.iter().enumerate() {
                let _ = write!(out_s, "ktr_val_t _t{j} = {m}; ");
            }
            for j in 0..moves.len() {
                let _ = write!(out_s, "bp[{j}] = _t{j}; ");
            }
            let dst_b = t.block as usize;
            if let Some(dst_blk) = region.blocks.get(dst_b) {
                if dst_blk.is_loop && dst_blk.dec.is_some() {
                    let is_back = dom.get(bi).is_some_and(|dset| dset.contains(&dst_b));
                    let _ = write!(out_s, "lback_{dst_b} = {}; ", i32::from(is_back));
                }
            }
            let _ = writeln!(out_s, "goto {prefix}_B{}; }}", t.block);
        };
        match &blk.term {
            Terminator::Ret(a) => {
                let _ = writeln!(out, "    {prefix}_out = {}; goto {prefix}_EXIT;", c_op(a));
            }
            Terminator::Trap(_) => {
                out.push_str("    ktr_fault();\n");
            }
            Terminator::Jmp(t) => emit_jump(&mut out, t, None),
            Terminator::Br {
                cond,
                then_target,
                else_target,
            } => {
                let _ = writeln!(out, "    if (({}).i != 0)", c_op(cond));
                emit_jump(&mut out, then_target, None);
                emit_jump(&mut out, else_target, None);
            }
            Terminator::Match { scrutinee, arms } => {
                let _ = writeln!(
                    out,
                    "    {{ ktr_val_t _sv = {}; switch (_sv.tag) {{",
                    c_op(scrutinee)
                );
                for (tag, arm) in arms.iter().enumerate() {
                    let _ = writeln!(out, "    case {tag}:");
                    emit_jump(&mut out, arm, Some("v_payload(_sv)"));
                }
                out.push_str("    default: ktr_fault(); } }\n");
            }
        }
    }
    let _ = writeln!(out, "{prefix}_EXIT: ;");
    Ok(out)
}

fn c_byte_lit(bs: &[u8]) -> String {
    let mut s = String::from("\"");
    for b in bs {
        let _ = write!(s, "\\{b:03o}");
    }
    s.push('"');
    s
}

/// Lowers a verified pure BAIFAI guest compiler module (`bootstrap/compiler.bf`) into a standalone
/// hosted C11 AOT executable (`selfhost.compile_wire_to_bf(bytes) -> Sum<Str, Bytes>`) pinned to
/// `compiler_sha256`, with a chained 64 MiB dynamic slab arena and persistence-safe O(1) amortized
/// `list_push` / `bytes_concat` / `str_concat` buffers.
pub fn emit_c11_aot_compiler(module: &Module, compiler_sha256: &str) -> Result<String, Diagnostic> {
    use crate::ir::Type;
    for (nid, node) in &module.nodes {
        if !node.effects.is_empty() || node.has_holes() {
            return Err(Diagnostic::error(
                "E_BINDGEN_IMPURE",
                format!("AOT guest compiler must be pure and complete; offending node {nid}"),
            ));
        }
    }
    let Some(entry_node) = module.resolve_node("selfhost.compile_wire_to_bf") else {
        return Err(Diagnostic::error(
            "E_BOOTSTRAP",
            "missing compiler entrypoint selfhost.compile_wire_to_bf",
        ));
    };
    if entry_node.kind != NodeKind::Fn
        || entry_node.params != vec![Type::Bytes]
        || entry_node.return_type != Type::Sum(vec![Type::Str, Type::Bytes])
    {
        return Err(Diagnostic::error(
            "E_BOOTSTRAP",
            "incorrect compiler signature for selfhost.compile_wire_to_bf",
        ));
    }

    let names = node_ident_map(module);
    let mut c = String::with_capacity(256 * 1024);
    let _ = writeln!(
        c,
        r#"/* Auto-generated Native AOT BAIFAI Self-Hosted Guest Compiler (`compiler.bf`) */
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BAIFAI_COMPILER_SHA256 "{compiler_sha256}"

#if defined(__GNUC__) || defined(__clang__)
#define KTR_MAYBE_UNUSED __attribute__((unused))
#else
#define KTR_MAYBE_UNUSED
#endif

typedef enum {{
    KTR_V_UNIT  = 0,
    KTR_V_BOOL  = 1,
    KTR_V_I64   = 2,
    KTR_V_BYTES = 3,
    KTR_V_STR   = 4,
    KTR_V_TUP   = 5,
    KTR_V_SUM   = 6,
    KTR_V_LIST  = 7,
    KTR_V_MAP   = 8
}} ktr_vkind_t;

typedef struct ktr_val {{
    uint8_t  kind;
    uint8_t  tag;
    uint8_t  owned_cap;
    uint32_t len;
    int64_t  i;
    const void *ptr;
}} ktr_val_t;

typedef struct ktr_cap_hdr {{
    uint32_t cap;
    uint32_t claimed;
}} ktr_cap_hdr_t;

typedef struct aot_slab {{
    struct aot_slab *prev;
    size_t cap;
    size_t used;
    uint8_t data[];
}} aot_slab_t;

static aot_slab_t *g_aot_slab = NULL;

__attribute__((noreturn)) static void ktr_fault(void) {{
    fputs("E_RUNTIME: native AOT guest compiler fault\n", stderr);
    exit(3);
}}

static void aot_free_all(void) {{
    aot_slab_t *cur = g_aot_slab;
    g_aot_slab = NULL;
    while (cur) {{
        aot_slab_t *prev = cur->prev;
        free(cur);
        cur = prev;
    }}
}}

KTR_MAYBE_UNUSED static void *ktr_alloc(size_t n) {{
    size_t aligned = (n + 7u) & ~((size_t)7u);
    if (aligned == 0u) aligned = 8u;
    if (!g_aot_slab || aligned > g_aot_slab->cap - g_aot_slab->used) {{
        size_t slab_cap = 64u * 1024u * 1024u;
        if (aligned > slab_cap) slab_cap = aligned;
        aot_slab_t *slab = (aot_slab_t *)malloc(sizeof(aot_slab_t) + slab_cap);
        if (!slab) ktr_fault();
        slab->prev = g_aot_slab;
        slab->cap = slab_cap;
        slab->used = 0u;
        g_aot_slab = slab;
    }}
    void *p = &g_aot_slab->data[g_aot_slab->used];
    g_aot_slab->used += aligned;
    return p;
}}

KTR_MAYBE_UNUSED static inline ktr_val_t v_unit(void) {{ ktr_val_t v = {{KTR_V_UNIT, 0, 0, 0, 0, NULL}}; return v; }}
KTR_MAYBE_UNUSED static inline ktr_val_t v_bool(int b) {{ ktr_val_t v = {{KTR_V_BOOL, 0, 0, 0, b ? 1 : 0, NULL}}; return v; }}
KTR_MAYBE_UNUSED static inline ktr_val_t v_i64(int64_t x) {{ ktr_val_t v = {{KTR_V_I64, 0, 0, 0, x, NULL}}; return v; }}
KTR_MAYBE_UNUSED static inline ktr_val_t v_str(const char *s, uint32_t n) {{ ktr_val_t v = {{KTR_V_STR, 0, 0, n, 0, s}}; return v; }}
KTR_MAYBE_UNUSED static inline ktr_val_t v_bytes(const uint8_t *b, uint32_t n) {{ ktr_val_t v = {{KTR_V_BYTES, 0, 0, n, 0, b}}; return v; }}

KTR_MAYBE_UNUSED static ktr_val_t v_tup(const ktr_val_t *xs, uint32_t n) {{
    ktr_val_t *buf = (ktr_val_t *)ktr_alloc((size_t)n * sizeof(ktr_val_t));
    if (n > 0) memcpy(buf, xs, (size_t)n * sizeof(ktr_val_t));
    ktr_val_t v = {{KTR_V_TUP, 0, 0, n, 0, buf}};
    return v;
}}

KTR_MAYBE_UNUSED static inline ktr_val_t v_proj(ktr_val_t t, uint32_t idx) {{
    if (idx >= t.len) ktr_fault();
    return ((const ktr_val_t *)t.ptr)[idx];
}}

KTR_MAYBE_UNUSED static ktr_val_t v_inj(uint32_t tag, ktr_val_t pay) {{
    ktr_val_t *slot = (ktr_val_t *)ktr_alloc(sizeof(ktr_val_t));
    *slot = pay;
    ktr_val_t v = {{KTR_V_SUM, (uint8_t)tag, 0, 1u, 0, slot}};
    return v;
}}

KTR_MAYBE_UNUSED static inline ktr_val_t v_payload(ktr_val_t s) {{ return *((const ktr_val_t *)s.ptr); }}

KTR_MAYBE_UNUSED static ktr_val_t v_list(const ktr_val_t *xs, uint32_t n) {{
    if (n == 0u) {{
        ktr_val_t v = {{KTR_V_LIST, 0, 0, 0u, 0, NULL}};
        return v;
    }}
    uint32_t cap = n < 8u ? 8u : n;
    ktr_cap_hdr_t *hdr = (ktr_cap_hdr_t *)ktr_alloc(sizeof(ktr_cap_hdr_t) + (size_t)cap * sizeof(ktr_val_t));
    hdr->cap = cap;
    hdr->claimed = n;
    ktr_val_t *buf = (ktr_val_t *)(hdr + 1);
    memcpy(buf, xs, (size_t)n * sizeof(ktr_val_t));
    ktr_val_t v = {{KTR_V_LIST, 0, 1, n, 0, buf}};
    return v;
}}

typedef struct {{ ktr_val_t k; ktr_val_t v; }} ktr_pair_t;
KTR_MAYBE_UNUSED static ktr_val_t v_map(const ktr_pair_t *ps, uint32_t n) {{
    ktr_pair_t *buf = n ? (ktr_pair_t *)ktr_alloc((size_t)n * sizeof(ktr_pair_t)) : NULL;
    if (n > 0) memcpy(buf, ps, (size_t)n * sizeof(ktr_pair_t));
    ktr_val_t v = {{KTR_V_MAP, 0, 0, n, 0, buf}};
    return v;
}}

KTR_MAYBE_UNUSED static inline ktr_val_t op_req(ktr_val_t ok) {{ if (!ok.i) ktr_fault(); return v_unit(); }}
KTR_MAYBE_UNUSED static inline void chk_dec(int64_t *prev, int64_t cur) {{
    if (cur < 0 || (*prev >= 0 && cur >= *prev)) ktr_fault();
    *prev = cur;
}}

KTR_MAYBE_UNUSED static inline ktr_val_t op_add(ktr_val_t a, ktr_val_t b) {{
    int64_t r; if (__builtin_add_overflow(a.i, b.i, &r)) ktr_fault(); return v_i64(r);
}}
KTR_MAYBE_UNUSED static inline ktr_val_t op_sub(ktr_val_t a, ktr_val_t b) {{
    int64_t r; if (__builtin_sub_overflow(a.i, b.i, &r)) ktr_fault(); return v_i64(r);
}}
KTR_MAYBE_UNUSED static inline ktr_val_t op_mul(ktr_val_t a, ktr_val_t b) {{
    int64_t r; if (__builtin_mul_overflow(a.i, b.i, &r)) ktr_fault(); return v_i64(r);
}}
KTR_MAYBE_UNUSED static inline ktr_val_t op_div(ktr_val_t a, ktr_val_t b) {{
    if (b.i == 0 || (a.i == (-9223372036854775807LL - 1LL) && b.i == -1)) ktr_fault();
    return v_i64(a.i / b.i);
}}
KTR_MAYBE_UNUSED static inline ktr_val_t op_mod(ktr_val_t a, ktr_val_t b) {{
    if (b.i == 0 || (a.i == (-9223372036854775807LL - 1LL) && b.i == -1)) ktr_fault();
    return v_i64(a.i % b.i);
}}
KTR_MAYBE_UNUSED static inline ktr_val_t op_neg(ktr_val_t a) {{
    if (a.i == (-9223372036854775807LL - 1LL)) ktr_fault();
    return v_i64(-a.i);
}}
KTR_MAYBE_UNUSED static inline ktr_val_t op_wadd(ktr_val_t a, ktr_val_t b) {{ return v_i64((int64_t)((uint64_t)a.i + (uint64_t)b.i)); }}
KTR_MAYBE_UNUSED static inline ktr_val_t op_wsub(ktr_val_t a, ktr_val_t b) {{ return v_i64((int64_t)((uint64_t)a.i - (uint64_t)b.i)); }}
KTR_MAYBE_UNUSED static inline ktr_val_t op_wmul(ktr_val_t a, ktr_val_t b) {{ return v_i64((int64_t)((uint64_t)a.i * (uint64_t)b.i)); }}
KTR_MAYBE_UNUSED static inline ktr_val_t op_shl(ktr_val_t a, ktr_val_t b) {{ return v_i64((int64_t)((uint64_t)a.i << ((uint64_t)b.i & 63u))); }}
KTR_MAYBE_UNUSED static inline ktr_val_t op_shr(ktr_val_t a, ktr_val_t b) {{ return v_i64(a.i >> ((uint64_t)b.i & 63u)); }}
KTR_MAYBE_UNUSED static inline ktr_val_t op_ushr(ktr_val_t a, ktr_val_t b) {{ return v_i64((int64_t)((uint64_t)a.i >> ((uint64_t)b.i & 63u))); }}

KTR_MAYBE_UNUSED static int v_cmp(ktr_val_t a, ktr_val_t b) {{
    if (a.kind != b.kind) return a.kind < b.kind ? -1 : 1;
    switch (a.kind) {{
        case KTR_V_UNIT: return 0;
        case KTR_V_BOOL: case KTR_V_I64: return a.i < b.i ? -1 : (a.i > b.i ? 1 : 0);
        case KTR_V_BYTES: case KTR_V_STR: {{
            uint32_t n = a.len < b.len ? a.len : b.len;
            int c = n ? memcmp(a.ptr, b.ptr, (size_t)n) : 0;
            if (c != 0) return c < 0 ? -1 : 1;
            return a.len < b.len ? -1 : (a.len > b.len ? 1 : 0);
        }}
        case KTR_V_TUP: case KTR_V_LIST: {{
            uint32_t n = a.len < b.len ? a.len : b.len;
            const ktr_val_t *pa = (const ktr_val_t *)a.ptr, *pb = (const ktr_val_t *)b.ptr;
            for (uint32_t i = 0; i < n; i++) {{ int c = v_cmp(pa[i], pb[i]); if (c) return c; }}
            return a.len < b.len ? -1 : (a.len > b.len ? 1 : 0);
        }}
        case KTR_V_SUM:
            return a.tag != b.tag ? (a.tag < b.tag ? -1 : 1) : v_cmp(v_payload(a), v_payload(b));
        case KTR_V_MAP: {{
            uint32_t n = a.len < b.len ? a.len : b.len;
            const ktr_pair_t *pa = (const ktr_pair_t *)a.ptr, *pb = (const ktr_pair_t *)b.ptr;
            for (uint32_t i = 0; i < n; i++) {{
                int ck = v_cmp(pa[i].k, pb[i].k); if (ck) return ck;
                int cv = v_cmp(pa[i].v, pb[i].v); if (cv) return cv;
            }}
            return a.len < b.len ? -1 : (a.len > b.len ? 1 : 0);
        }}
        default: return 0;
    }}
}}

KTR_MAYBE_UNUSED static ktr_val_t op_bcat(ktr_val_t a, ktr_val_t b) {{
    if (b.len == 0u) return a;
    uint64_t total64 = (uint64_t)a.len + (uint64_t)b.len;
    if (total64 > 0xffffffffULL) ktr_fault();
    uint32_t total = (uint32_t)total64;
    if (a.owned_cap && a.ptr) {{
        ktr_cap_hdr_t *hdr = ((ktr_cap_hdr_t *)a.ptr) - 1;
        if (hdr->claimed == a.len && total <= hdr->cap) {{
            hdr->claimed = total;
            uint8_t *dst = (uint8_t *)a.ptr;
            memcpy(dst + a.len, b.ptr, (size_t)b.len);
            ktr_val_t r = {{a.kind, 0, 1, total, 0, dst}};
            return r;
        }}
    }}
    uint64_t cap64 = total64 < 32ULL ? 64ULL : (total64 * 2ULL);
    if (cap64 > 0xffffffffULL) cap64 = 0xffffffffULL;
    uint32_t cap = (uint32_t)cap64;
    ktr_cap_hdr_t *hdr = (ktr_cap_hdr_t *)ktr_alloc(sizeof(ktr_cap_hdr_t) + (size_t)cap);
    hdr->cap = cap;
    hdr->claimed = total;
    uint8_t *buf = (uint8_t *)(hdr + 1);
    if (a.len) memcpy(buf, a.ptr, (size_t)a.len);
    memcpy(buf + a.len, b.ptr, (size_t)b.len);
    ktr_val_t r = {{KTR_V_BYTES, 0, 1, total, 0, buf}};
    return r;
}}
KTR_MAYBE_UNUSED static ktr_val_t op_scat(ktr_val_t a, ktr_val_t b) {{
    ktr_val_t r = op_bcat(a, b); r.kind = KTR_V_STR; return r;
}}
KTR_MAYBE_UNUSED static ktr_val_t op_bslice(ktr_val_t b, ktr_val_t lo, ktr_val_t hi) {{
    if (lo.i < 0 || hi.i < lo.i || hi.i > (int64_t)b.len) return v_inj(0u, v_unit());
    return v_inj(1u, v_bytes(((const uint8_t *)b.ptr) + lo.i, (uint32_t)(hi.i - lo.i)));
}}
KTR_MAYBE_UNUSED static int valid_utf8(const uint8_t *p, uint32_t n) {{
    uint32_t i = 0;
    while (i < n) {{
        uint8_t c = p[i];
        if (c < 0x80) {{ i += 1; }}
        else if ((c & 0xE0) == 0xC0 && c >= 0xC2 && i + 1 < n && (p[i+1] & 0xC0) == 0x80) {{ i += 2; }}
        else if ((c & 0xF0) == 0xE0 && i + 2 < n && (p[i+1] & 0xC0) == 0x80 && (p[i+2] & 0xC0) == 0x80) {{
            if ((c == 0xE0 && p[i+1] < 0xA0) || (c == 0xED && p[i+1] >= 0xA0)) return 0;
            i += 3;
        }} else if ((c & 0xF8) == 0xF0 && c <= 0xF4 && i + 3 < n && (p[i+1] & 0xC0) == 0x80 && (p[i+2] & 0xC0) == 0x80 && (p[i+3] & 0xC0) == 0x80) {{
            if ((c == 0xF0 && p[i+1] < 0x90) || (c == 0xF4 && p[i+1] >= 0x90)) return 0;
            i += 4;
        }} else return 0;
    }}
    return 1;
}}
KTR_MAYBE_UNUSED static ktr_val_t op_b2s(ktr_val_t b) {{
    if (!valid_utf8((const uint8_t *)b.ptr, b.len)) return v_inj(0u, v_unit());
    return v_inj(1u, v_str((const char *)b.ptr, b.len));
}}
KTR_MAYBE_UNUSED static ktr_val_t op_sslice(ktr_val_t s, ktr_val_t lo, ktr_val_t hi) {{
    if (lo.i < 0 || hi.i < lo.i || hi.i > (int64_t)s.len) return v_inj(0u, v_unit());
    const uint8_t *p = ((const uint8_t *)s.ptr) + lo.i;
    uint32_t len = (uint32_t)(hi.i - lo.i);
    if (!valid_utf8(p, len)) return v_inj(0u, v_unit());
    return v_inj(1u, v_str((const char *)p, len));
}}
KTR_MAYBE_UNUSED static ktr_val_t op_bat(ktr_val_t b, ktr_val_t i) {{
    if (i.i < 0 || i.i >= (int64_t)b.len) return v_inj(0u, v_unit());
    return v_inj(1u, v_i64((int64_t)((const uint8_t *)b.ptr)[i.i]));
}}
KTR_MAYBE_UNUSED static ktr_val_t op_lpush(ktr_val_t xs, ktr_val_t v) {{
    uint32_t next_len = xs.len + 1u;
    if (xs.owned_cap && xs.ptr) {{
        ktr_cap_hdr_t *hdr = ((ktr_cap_hdr_t *)xs.ptr) - 1;
        if (hdr->claimed == xs.len && next_len <= hdr->cap) {{
            hdr->claimed = next_len;
            ktr_val_t *dst = (ktr_val_t *)xs.ptr;
            dst[xs.len] = v;
            ktr_val_t r = {{KTR_V_LIST, 0, 1, next_len, 0, dst}};
            return r;
        }}
    }}
    uint64_t cap64 = next_len < 8u ? 16ULL : ((uint64_t)next_len * 2ULL);
    if (cap64 > 0xffffffffULL) cap64 = 0xffffffffULL;
    uint32_t cap = (uint32_t)cap64;
    ktr_cap_hdr_t *hdr = (ktr_cap_hdr_t *)ktr_alloc(sizeof(ktr_cap_hdr_t) + (size_t)cap * sizeof(ktr_val_t));
    hdr->cap = cap;
    hdr->claimed = next_len;
    ktr_val_t *buf = (ktr_val_t *)(hdr + 1);
    if (xs.len) memcpy(buf, xs.ptr, (size_t)xs.len * sizeof(ktr_val_t));
    buf[xs.len] = v;
    ktr_val_t r = {{KTR_V_LIST, 0, 1, next_len, 0, buf}};
    return r;
}}
KTR_MAYBE_UNUSED static ktr_val_t op_lget(ktr_val_t xs, ktr_val_t i) {{
    if (i.i < 0 || i.i >= (int64_t)xs.len) return v_inj(0u, v_unit());
    return v_inj(1u, ((const ktr_val_t *)xs.ptr)[i.i]);
}}
KTR_MAYBE_UNUSED static ktr_val_t op_lset(ktr_val_t xs, ktr_val_t i, ktr_val_t v) {{
    if (i.i < 0 || i.i >= (int64_t)xs.len) return v_inj(0u, v_unit());
    uint32_t cap = xs.len < 8u ? 8u : xs.len;
    ktr_cap_hdr_t *hdr = (ktr_cap_hdr_t *)ktr_alloc(sizeof(ktr_cap_hdr_t) + (size_t)cap * sizeof(ktr_val_t));
    hdr->cap = cap;
    hdr->claimed = xs.len;
    ktr_val_t *buf = (ktr_val_t *)(hdr + 1);
    memcpy(buf, xs.ptr, (size_t)xs.len * sizeof(ktr_val_t));
    buf[i.i] = v;
    ktr_val_t r = {{KTR_V_LIST, 0, 1, xs.len, 0, buf}};
    return v_inj(1u, r);
}}
KTR_MAYBE_UNUSED static ktr_val_t op_mget(ktr_val_t m, ktr_val_t k) {{
    const ktr_pair_t *ps = (const ktr_pair_t *)m.ptr;
    uint32_t lo = 0u, hi = m.len;
    while (lo < hi) {{
        uint32_t mid = lo + ((hi - lo) >> 1);
        int c = v_cmp(ps[mid].k, k);
        if (c == 0) return v_inj(1u, ps[mid].v);
        if (c < 0) lo = mid + 1u;
        else hi = mid;
    }}
    return v_inj(0u, v_unit());
}}
KTR_MAYBE_UNUSED static ktr_val_t op_mput(ktr_val_t m, ktr_val_t k, ktr_val_t v) {{
    const ktr_pair_t *ps = (const ktr_pair_t *)m.ptr;
    uint32_t lo = 0u, hi = m.len;
    while (lo < hi) {{
        uint32_t mid = lo + ((hi - lo) >> 1);
        int c = v_cmp(ps[mid].k, k);
        if (c == 0) {{
            ktr_pair_t *buf = (ktr_pair_t *)ktr_alloc((size_t)m.len * sizeof(ktr_pair_t));
            memcpy(buf, ps, (size_t)m.len * sizeof(ktr_pair_t));
            buf[mid].v = v;
            ktr_val_t r = {{KTR_V_MAP, 0, 0, m.len, 0, buf}};
            return r;
        }}
        if (c < 0) lo = mid + 1u;
        else hi = mid;
    }}
    ktr_pair_t *buf = (ktr_pair_t *)ktr_alloc((size_t)(m.len + 1u) * sizeof(ktr_pair_t));
    if (lo > 0u) memcpy(buf, ps, (size_t)lo * sizeof(ktr_pair_t));
    buf[lo] = (ktr_pair_t){{k, v}};
    if (lo < m.len) memcpy(buf + lo + 1u, ps + lo, (size_t)(m.len - lo) * sizeof(ktr_pair_t));
    ktr_val_t r = {{KTR_V_MAP, 0, 0, m.len + 1u, 0, buf}};
    return r;
}}
KTR_MAYBE_UNUSED static ktr_val_t op_mdel(ktr_val_t m, ktr_val_t k) {{
    const ktr_pair_t *ps = (const ktr_pair_t *)m.ptr;
    ktr_pair_t *buf = m.len ? (ktr_pair_t *)ktr_alloc((size_t)m.len * sizeof(ktr_pair_t)) : NULL;
    uint32_t out_n = 0u;
    for (uint32_t i = 0; i < m.len; i++) if (v_cmp(ps[i].k, k) != 0) buf[out_n++] = ps[i];
    ktr_val_t r = {{KTR_V_MAP, 0, 0, out_n, 0, buf}};
    return r;
}}
KTR_MAYBE_UNUSED static ktr_val_t op_mkeys(ktr_val_t m) {{
    const ktr_pair_t *ps = (const ktr_pair_t *)m.ptr;
    if (m.len == 0u) {{
        ktr_val_t r = {{KTR_V_LIST, 0, 0, 0u, 0, NULL}};
        return r;
    }}
    uint32_t cap = m.len < 8u ? 8u : m.len;
    ktr_cap_hdr_t *hdr = (ktr_cap_hdr_t *)ktr_alloc(sizeof(ktr_cap_hdr_t) + (size_t)cap * sizeof(ktr_val_t));
    hdr->cap = cap;
    hdr->claimed = m.len;
    ktr_val_t *buf = (ktr_val_t *)(hdr + 1);
    for (uint32_t i = 0; i < m.len; i++) buf[i] = ps[i].k;
    ktr_val_t r = {{KTR_V_LIST, 0, 1, m.len, 0, buf}};
    return r;
}}
"#
    );

    for (nid, node) in &module.nodes {
        if node.kind != NodeKind::Fn {
            continue;
        }
        let own = &names[nid];
        let mut ps: Vec<String> = (0..node.params.len())
            .map(|i| format!("ktr_val_t a{i}"))
            .collect();
        if node.dec.is_some() {
            ps.push("int64_t pdec".to_owned());
            ps.push("int has_pdec".to_owned());
        }
        let sig = if ps.is_empty() {
            "void".to_owned()
        } else {
            ps.join(", ")
        };
        let _ = writeln!(c, "KTR_MAYBE_UNUSED static ktr_val_t {own}({sig});");
    }
    c.push('\n');

    for (nid, node) in &module.nodes {
        if node.kind != NodeKind::Fn {
            continue;
        }
        let own = &names[nid];
        let has_dec = node.dec.is_some();
        let mut ps: Vec<String> = (0..node.params.len())
            .map(|i| format!("ktr_val_t a{i}"))
            .collect();
        if has_dec {
            ps.push("int64_t pdec".to_owned());
            ps.push("int has_pdec".to_owned());
        }
        let sig = if ps.is_empty() {
            "void".to_owned()
        } else {
            ps.join(", ")
        };
        let _ = writeln!(c, "KTR_MAYBE_UNUSED static ktr_val_t {own}({sig}) {{");
        for i in 0..node.params.len() {
            let _ = writeln!(c, "    (void)a{i};");
        }
        if let Some(pre) = &node.pre {
            c.push_str("    { ktr_val_t PRE_out = v_unit();\n");
            c.push_str(&emit_c11_region(module, *nid, pre, &names, false, "PRE")?);
            c.push_str("      (void)op_req(PRE_out); }\n");
        }
        if let Some(dec_r) = &node.dec {
            c.push_str("    int64_t fdec = 0; { ktr_val_t DEC_out = v_unit();\n");
            c.push_str(&emit_c11_region(module, *nid, dec_r, &names, false, "DEC")?);
            c.push_str("      if (has_pdec && (DEC_out.i < 0 || DEC_out.i >= pdec)) ktr_fault(); fdec = DEC_out.i; }\n");
        }
        c.push_str("    ktr_val_t res = v_unit();\n");
        if let Some(body) = &node.body {
            c.push_str("    { ktr_val_t BODY_out = v_unit();\n");
            c.push_str(&emit_c11_region(
                module, *nid, body, &names, has_dec, "BODY",
            )?);
            c.push_str("      res = BODY_out; }\n");
        }
        if let Some(post) = &node.post {
            c.push_str("    { ktr_val_t POST_out = v_unit();\n");
            c.push_str(&emit_c11_region(module, *nid, post, &names, false, "POST")?);
            c.push_str("      (void)op_req(POST_out); }\n");
        }
        c.push_str("    return res;\n}\n\n");
    }

    let entry_fn = &names[&entry_node.id];
    let entry_call = if entry_node.dec.is_some() {
        format!("{entry_fn}(v_bytes(in_buf, (uint32_t)in_len), 0LL, 0)")
    } else {
        format!("{entry_fn}(v_bytes(in_buf, (uint32_t)in_len))")
    };
    let _ = writeln!(
        c,
        r#"int main(int argc, char **argv) {{
    if (argc == 2 && strcmp(argv[1], "--compiler-sha256") == 0) {{
        puts(BAIFAI_COMPILER_SHA256);
        return 0;
    }}
    if (argc != 3) {{
        fputs("usage: baifai_aot_compiler <wire.json> <out.bf>\n", stderr);
        return 1;
    }}
    FILE *fi = fopen(argv[1], "rb");
    if (!fi) {{
        fprintf(stderr, "E_IO: failed opening %s\n", argv[1]);
        return 1;
    }}
    if (fseek(fi, 0, SEEK_END) != 0) {{ fclose(fi); return 1; }}
    long fsz = ftell(fi);
    if (fsz < 0 || (uint64_t)fsz > 0x7fffffffULL) {{ fclose(fi); return 1; }}
    if (fseek(fi, 0, SEEK_SET) != 0) {{ fclose(fi); return 1; }}
    size_t in_len = (size_t)fsz;
    uint8_t *in_buf = (uint8_t *)malloc(in_len ? in_len : 1u);
    if (!in_buf) {{ fclose(fi); return 1; }}
    if (in_len > 0 && fread(in_buf, 1u, in_len, fi) != in_len) {{
        free(in_buf);
        fclose(fi);
        return 1;
    }}
    fclose(fi);

    ktr_val_t res = {entry_call};
    if (res.kind != KTR_V_SUM) {{
        free(in_buf);
        aot_free_all();
        fputs("E_BOOTSTRAP: invalid return kind from selfhost.compile_wire_to_bf\n", stderr);
        return 3;
    }}
    if (res.tag == 0u) {{
        ktr_val_t err = v_payload(res);
        if (err.ptr && err.len > 0u) {{
            fwrite(err.ptr, 1u, (size_t)err.len, stderr);
            fputc('\n', stderr);
        }}
        free(in_buf);
        aot_free_all();
        return 2;
    }}
    ktr_val_t out = v_payload(res);
    FILE *fo = fopen(argv[2], "wb");
    if (!fo) {{
        free(in_buf);
        aot_free_all();
        fprintf(stderr, "E_IO: failed opening output %s\n", argv[2]);
        return 1;
    }}
    if (out.len > 0u && fwrite(out.ptr, 1u, (size_t)out.len, fo) != (size_t)out.len) {{
        fclose(fo);
        free(in_buf);
        aot_free_all();
        fputs("E_IO: short write on AOT guest output\n", stderr);
        return 1;
    }}
    if (fclose(fo) != 0) {{
        free(in_buf);
        aot_free_all();
        return 1;
    }}
    free(in_buf);
    aot_free_all();
    return 0;
}}"#
    );
    Ok(c)
}
