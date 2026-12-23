//! 4-Target Zero-Drift Host & Shader ABI Bindgen (`baifai bindgen`) for BAIFAI 2.1.
//!
//! Lowers any verified, pure `.bf` v2 binary module directly into:
//! 1. `wasm` (`ktr_guest.js`): Zero-dependency ahead-of-time JavaScript / BigInt / TypedArray runtime
//!    supporting all pure `.bf` v2 opcodes (tuples, arbitrary 2..255 sums, strings, bytes, persistent lists,
//!    ordered maps, checked & wrapping arithmetic, `pre`/`post`/`dec` contracts, and self-tests).
//! 2. `c11` (`ktr_abi.h` + `ktr_guest.c`): Freestanding C11 ahead-of-time runtime with a 64 MiB frame-resetting
//!    slab arena portable across Apple/Linux/Windows Clang (`x86-64` / `ARM64`) and Sony PlayStation 5
//!    Prospero SDK (`prospero-clang`, `#ifdef __PROSPERO__`, zero dynamic syscalls in simulation steps).
//! 3. `go` (`ktr_guest.go`): Standalone Go 1.27 package (`package ktrguest`) lowering pure BAIFAI nodes
//!    into native Go functions for authoritative multiplayer servers.
//! 4. `wgsl` (`ktr_shared.wgsl`): Shared WebGPU / SPIR-V fixed-point scale constants and uniform layouts.

use crate::diagnostic::Diagnostic;
use crate::ir::{Block, CallTarget, InstOp, Module, NodeId, NodeKind, Operand, Region, Terminator};
use std::collections::BTreeMap;
use std::fmt::Write as _;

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
    for (nid, node) in &module.nodes {
        if !node.effects.is_empty() {
            return Err(Diagnostic::error(
                "E_BINDGEN_IMPURE",
                format!("baifai bindgen requires a pure guest module; node {nid} declares effects"),
            ));
        }
        if node.has_holes() {
            return Err(Diagnostic::error(
                "E_BINDGEN_PARTIAL",
                format!(
                    "baifai bindgen requires a complete module without holes; node {nid} has holes"
                ),
            ));
        }
    }

    let mut files = BTreeMap::new();
    for raw_t in targets {
        for t in raw_t.split(',').map(str::trim).filter(|s| !s.is_empty()) {
            match t {
                "wasm" | "js" => {
                    files.insert("ktr_guest.js".to_owned(), emit_js_aot(module)?);
                }
                "c11" | "c" | "ps5" => {
                    files.insert("ktr_abi.h".to_owned(), emit_c11_header(module));
                    files.insert("ktr_guest.c".to_owned(), emit_c11_source(module)?);
                    files.insert("ktr_ps5_pal.h".to_owned(), emit_ps5_pal_header(module));
                }
                "go" => {
                    files.insert("ktr_guest.go".to_owned(), emit_go_aot(module)?);
                }
                "wgsl" => {
                    files.insert("ktr_shared.wgsl".to_owned(), emit_wgsl_shared(module));
                }
                "app4k" | "html4k" => {
                    files.insert(
                        "KillTheRoom4K.html".to_owned(),
                        emit_app4k_html(module, page_host)?,
                    );
                }
                "aot-compiler" | "aot_compiler" => {
                    files.insert(
                        "baifai_aot_compiler.c".to_owned(),
                        emit_c11_aot_compiler(module, &module.program_id())?,
                    );
                }
                other => {
                    return Err(Diagnostic::error(
                        "E_BINDGEN_TARGET",
                        format!(
                            "unknown bindgen target '{other}' (expected wasm, c11, go, wgsl, app4k, or aot-compiler)"
                        ),
                    ));
                }
            }
        }
    }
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
// 1. WebAssembly / JavaScript AOT Backend (`ktr_guest.js`)
// ============================================================================

fn js_op(op: &Operand) -> String {
    match op {
        Operand::Unit => "null".to_owned(),
        Operand::Bool(b) => b.to_string(),
        Operand::I64(n) => format!("({n}n)"),
        Operand::Param(i) => format!("a{i}"),
        Operand::Ret => "res".to_owned(),
        Operand::BlockParam(i) => format!("bp[{i}]"),
        Operand::Reg(i) => format!("r{i}"),
    }
}

fn emit_js_region(
    region: &Region,
    names: &BTreeMap<NodeId, String>,
    own_name: &str,
    scc: &[NodeId],
    has_dec: bool,
) -> Result<String, Diagnostic> {
    let mut out = String::new();
    let mut regs = Vec::new();
    for b in &region.blocks {
        for inst in &b.insts {
            regs.push(format!("r{}", inst.dst));
        }
    }
    if !regs.is_empty() {
        let _ = writeln!(out, "let {};", regs.join(","));
    }
    let multi = region.blocks.len() > 1;
    if multi {
        out.push_str("let pc=0,bp=[],lprev;for(;;)switch(pc){\n");
    }
    for (bi, blk) in region.blocks.iter().enumerate() {
        if multi {
            let _ = writeln!(out, "case {bi}:");
        }
        emit_js_block(blk, &mut out, names, own_name, scc, has_dec, multi)?;
    }
    if multi {
        out.push_str("}\n");
    }
    Ok(out)
}

fn emit_js_block(
    blk: &Block,
    out: &mut String,
    names: &BTreeMap<NodeId, String>,
    own_name: &str,
    scc: &[NodeId],
    has_dec: bool,
    multi: bool,
) -> Result<(), Diagnostic> {
    for inst in &blk.insts {
        let rhs = match &inst.op {
            InstOp::ConstStr(s) => serde_json::to_string(s).unwrap(),
            InstOp::ConstBytes(bs) => {
                let nums: Vec<String> = bs.iter().map(ToString::to_string).collect();
                format!("Uint8Array.of({})", nums.join(","))
            }
            InstOp::Copy(a) => js_op(a),
            InstOp::Add(a, b) => format!("chk({} + {})", js_op(a), js_op(b)),
            InstOp::Sub(a, b) => format!("chk({} - {})", js_op(a), js_op(b)),
            InstOp::Mul(a, b) => format!("chk({} * {})", js_op(a), js_op(b)),
            InstOp::Div(a, b) => format!("cdiv({}, {})", js_op(a), js_op(b)),
            InstOp::Mod(a, b) => format!("cmod({}, {})", js_op(a), js_op(b)),
            InstOp::Neg(a) => format!("chk(-{})", js_op(a)),
            InstOp::WAdd(a, b) => format!("BigInt.asIntN(64, {} + {})", js_op(a), js_op(b)),
            InstOp::WSub(a, b) => format!("BigInt.asIntN(64, {} - {})", js_op(a), js_op(b)),
            InstOp::WMul(a, b) => format!("BigInt.asIntN(64, {} * {})", js_op(a), js_op(b)),
            InstOp::BitAnd(a, b) => format!("({} & {})", js_op(a), js_op(b)),
            InstOp::BitOr(a, b) => format!("({} | {})", js_op(a), js_op(b)),
            InstOp::BitXor(a, b) => format!("({} ^ {})", js_op(a), js_op(b)),
            InstOp::Shl(a, b) => format!("BigInt.asIntN(64, {} << ({} & 63n))", js_op(a), js_op(b)),
            InstOp::Shr(a, b) => format!("({} >> ({} & 63n))", js_op(a), js_op(b)),
            InstOp::UShr(a, b) => {
                format!(
                    "BigInt.asIntN(64, BigInt.asUintN(64, {}) >> ({} & 63n))",
                    js_op(a),
                    js_op(b)
                )
            }
            InstOp::Eq(a, b) => format!("veq({}, {})", js_op(a), js_op(b)),
            InstOp::Ne(a, b) => format!("(!veq({}, {}))", js_op(a), js_op(b)),
            InstOp::Lt(a, b) => format!("({} < {})", js_op(a), js_op(b)),
            InstOp::Le(a, b) => format!("({} <= {})", js_op(a), js_op(b)),
            InstOp::Gt(a, b) => format!("({} > {})", js_op(a), js_op(b)),
            InstOp::Ge(a, b) => format!("({} >= {})", js_op(a), js_op(b)),
            InstOp::Not(a) => format!("(!{})", js_op(a)),
            InstOp::And(a, b) => format!("({} && {})", js_op(a), js_op(b)),
            InstOp::Or(a, b) => format!("({} || {})", js_op(a), js_op(b)),
            InstOp::Sel(c, t, e) => format!("({} ? {} : {})", js_op(c), js_op(t), js_op(e)),
            InstOp::Tup(xs) => {
                let items: Vec<String> = xs.iter().map(js_op).collect();
                format!("[{}]", items.join(","))
            }
            InstOp::Proj(idx, a) => format!("{}[{idx}]", js_op(a)),
            InstOp::Inj(tag, _, a) => format!("({{_s:{tag},v:{}}})", js_op(a)),
            InstOp::StrLen(a) => format!("BigInt(encUtf8({}).length)", js_op(a)),
            InstOp::BytesLen(a) => format!("BigInt({}.length)", js_op(a)),
            InstOp::StrConcat(a, b) => format!("({} + {})", js_op(a), js_op(b)),
            InstOp::BytesConcat(a, b) => format!("bcat({}, {})", js_op(a), js_op(b)),
            InstOp::StrSlice(s, lo, hi) => {
                format!("sslice({}, {}, {})", js_op(s), js_op(lo), js_op(hi))
            }
            InstOp::BytesSlice(b, lo, hi) => {
                format!("bslice({}, {}, {})", js_op(b), js_op(lo), js_op(hi))
            }
            InstOp::ByteAt(b, i) => format!("bat({}, {})", js_op(b), js_op(i)),
            InstOp::StrToBytes(s) => format!("encUtf8({})", js_op(s)),
            InstOp::BytesToStr(b) => format!("decUtf8({})", js_op(b)),
            InstOp::ListNew(_) => "[]".to_owned(),
            InstOp::ListOf(_, xs) => {
                let items: Vec<String> = xs.iter().map(js_op).collect();
                format!("[{}]", items.join(","))
            }
            InstOp::ListLen(a) => format!("BigInt({}.length)", js_op(a)),
            InstOp::ListPush(xs, v) => format!("[...{}, {}]", js_op(xs), js_op(v)),
            InstOp::ListGet(xs, i) => format!("lget({}, {})", js_op(xs), js_op(i)),
            InstOp::ListSet(xs, i, v) => format!("lset({}, {}, {})", js_op(xs), js_op(i), js_op(v)),
            InstOp::MapNew(_, _) => "({_m:[]})".to_owned(),
            InstOp::MapLen(m) => format!("BigInt({}._m.length)", js_op(m)),
            InstOp::MapGet(m, k) => format!("mget({}, {})", js_op(m), js_op(k)),
            InstOp::MapPut(m, k, v) => format!("mput({}, {}, {})", js_op(m), js_op(k), js_op(v)),
            InstOp::MapDel(m, k) => format!("mdel({}, {})", js_op(m), js_op(k)),
            InstOp::MapKeys(m) => format!("{}._m.map(e=>e[0])", js_op(m)),
            InstOp::Call(target, args) => {
                let mut call_args: Vec<String> = args.iter().map(js_op).collect();
                let fn_ident = match target {
                    CallTarget::Node(nid) => names[nid].clone(),
                    CallTarget::SelfNode => {
                        if has_dec {
                            call_args.push("fdec".to_owned());
                        }
                        own_name.to_owned()
                    }
                    CallTarget::Scc(k) => {
                        if has_dec {
                            call_args.push("fdec".to_owned());
                        }
                        names[&scc[*k as usize]].clone()
                    }
                };
                format!("{fn_ident}({})", call_args.join(","))
            }
            InstOp::Assert(a) => format!("req({})", js_op(a)),
            _ => {
                return Err(Diagnostic::error(
                    "E_BINDGEN_OP",
                    "impure or hole instruction cannot be lowered to pure JS AOT",
                ));
            }
        };
        let _ = writeln!(out, "r{}={rhs};", inst.dst);
    }
    if blk.is_loop {
        if let Some(d) = &blk.dec {
            let _ = writeln!(out, "lprev=dec({},lprev);", js_op(d));
        }
    }
    let edge = |t: &crate::ir::BranchTarget, pay: Option<&str>| -> String {
        let mut xs = Vec::new();
        if let Some(p) = pay {
            xs.push(p.to_owned());
        }
        for a in &t.args {
            xs.push(js_op(a));
        }
        format!("bp=[{}];pc={};continue;", xs.join(","), t.block)
    };
    match &blk.term {
        Terminator::Ret(a) => {
            let _ = writeln!(out, "return {};", js_op(a));
        }
        Terminator::Trap(msg) => {
            let _ = writeln!(out, "throw Error({});", serde_json::to_string(msg).unwrap());
        }
        Terminator::Jmp(t) if multi => {
            let _ = writeln!(out, "{}", edge(t, None));
        }
        Terminator::Br {
            cond,
            then_target,
            else_target,
        } if multi => {
            let _ = writeln!(
                out,
                "if({}){{{}}}{}",
                js_op(cond),
                edge(then_target, None),
                edge(else_target, None)
            );
        }
        Terminator::Match { scrutinee, arms } if multi => {
            let sv = js_op(scrutinee);
            let _ = writeln!(out, "{{const _sv={sv};switch(_sv._s){{");
            for (tag, arm) in arms.iter().enumerate() {
                let _ = writeln!(out, "case {tag}:{}", edge(arm, Some("_sv.v")));
            }
            out.push_str("default:throw Error('bad sum tag');}}\n");
        }
        _ => {}
    }
    Ok(())
}

fn emit_js_aot(module: &Module) -> Result<String, Diagnostic> {
    let names = node_ident_map(module);
    let mut js = String::from(
        r#"// Auto-generated by `baifai bindgen --targets wasm` from certified .bf v2 binary.
export const createBaifaiGuest = () => {
  const te = new TextEncoder(), td = new TextDecoder("utf-8", { fatal: true });
  const req = (ok) => { if (!ok) throw Error("BAIFAI guest contract/assert failed"); return null; };
  const chk = (x) => { req(BigInt.asIntN(64, x) === x); return x; };
  const dec = (x, prev) => { req(x >= 0n && (prev === undefined || x < prev)); return x; };
  const cdiv = (a, b) => { req(b !== 0n && !(a === -9223372036854775808n && b === -1n)); return a / b; };
  const cmod = (a, b) => { req(b !== 0n && !(a === -9223372036854775808n && b === -1n)); return a % b; };
  const encUtf8 = (s) => te.encode(s);
  const decUtf8 = (b) => { try { return { _s: 1, v: td.decode(b) }; } catch { return { _s: 0, v: null }; } };
  const bcat = (a, b) => { const c = new Uint8Array(a.length + b.length); c.set(a); c.set(b, a.length); return c; };
  const bslice = (b, lo, hi) => (lo < 0n || hi < lo || hi > BigInt(b.length))
    ? { _s: 0, v: null } : { _s: 1, v: b.slice(Number(lo), Number(hi)) };
  const sslice = (s, lo, hi) => {
    const b = te.encode(s);
    if (lo < 0n || hi < lo || hi > BigInt(b.length)) return { _s: 0, v: null };
    return decUtf8(b.slice(Number(lo), Number(hi)));
  };
  const bat = (b, i) => (i < 0n || i >= BigInt(b.length)) ? { _s: 0, v: null } : { _s: 1, v: BigInt(b[Number(i)]) };
  const lget = (xs, i) => (i < 0n || i >= BigInt(xs.length)) ? { _s: 0, v: null } : { _s: 1, v: xs[Number(i)] };
  const lset = (xs, i, v) => {
    if (i < 0n || i >= BigInt(xs.length)) return { _s: 0, v: null };
    const cp = xs.slice(); cp[Number(i)] = v; return { _s: 1, v: cp };
  };
  const vcmp = (a, b) => {
    if (a === b) return 0;
    if (a === null) return -1;
    if (typeof a === "boolean" || typeof a === "bigint" || typeof a === "string") return a < b ? -1 : 1;
    if (a instanceof Uint8Array) {
      const n = Math.min(a.length, b.length);
      for (let i = 0; i < n; i++) if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1;
      return a.length < b.length ? -1 : (a.length > b.length ? 1 : 0);
    }
    if (Array.isArray(a)) {
      const n = Math.min(a.length, b.length);
      for (let i = 0; i < n; i++) { const c = vcmp(a[i], b[i]); if (c !== 0) return c; }
      return a.length < b.length ? -1 : (a.length > b.length ? 1 : 0);
    }
    if ("_s" in a) return a._s !== b._s ? (a._s < b._s ? -1 : 1) : vcmp(a.v, b.v);
    if ("_m" in a) return vcmp(a._m, b._m);
    return 0;
  };
  const veq = (a, b) => vcmp(a, b) === 0;
  const mget = (m, k) => {
    for (const [ek, ev] of m._m) { const c = vcmp(ek, k); if (c === 0) return { _s: 1, v: ev }; if (c > 0) break; }
    return { _s: 0, v: null };
  };
  const mput = (m, k, v) => {
    const out = []; let put = false;
    for (const e of m._m) {
      const c = vcmp(e[0], k);
      if (!put && c === 0) { out.push([k, v]); put = true; }
      else if (!put && c > 0) { out.push([k, v], e); put = true; }
      else out.push(e);
    }
    if (!put) out.push([k, v]);
    return { _m: out };
  };
  const mdel = (m, k) => ({ _m: m._m.filter(e => vcmp(e[0], k) !== 0) });
"#,
    );

    let mut tests = Vec::new();
    for (nid, node) in &module.nodes {
        let own = &names[nid];
        let has_dec = node.dec.is_some();
        let mut params: Vec<String> = (0..node.params.len()).map(|i| format!("a{i}")).collect();
        if has_dec {
            params.push("pdec".to_owned());
        }
        let _ = writeln!(js, "  function {own}({}) {{", params.join(","));
        if let Some(pre) = &node.pre {
            let code = emit_js_region(pre, &names, own, &node.scc_members, false)?;
            let _ = writeln!(js, "    req((()=>{{{code}}})());");
        }
        if let Some(dec_r) = &node.dec {
            let code = emit_js_region(dec_r, &names, own, &node.scc_members, false)?;
            let _ = writeln!(js, "    const fdec = dec((()=>{{{code}}})(), pdec);");
        }
        if let Some(body) = &node.body {
            let code = emit_js_region(body, &names, own, &node.scc_members, has_dec)?;
            if node.post.is_some() {
                let _ = writeln!(js, "    const res = (()=>{{{code}}})();");
            } else {
                let _ = writeln!(js, "{code}");
            }
        }
        if let Some(post) = &node.post {
            let code = emit_js_region(post, &names, own, &node.scc_members, false)?;
            let _ = writeln!(js, "    req((()=>{{{code}}})());\n    return res;");
        }
        js.push_str("  }\n");
        if node.kind == NodeKind::Test {
            tests.push(format!("{own}()"));
        }
    }

    let _ = writeln!(
        js,
        "  function runSelfTests() {{ {}; return {}; }}",
        tests.join("; "),
        tests.len()
    );
    let mut exports = vec![
        format!("\"program_id\": \"{}\"", module.program_id()),
        "\"runSelfTests\": runSelfTests".to_owned(),
    ];
    for (alias, nid) in &module.aliases {
        if module
            .nodes
            .get(nid)
            .is_some_and(|n| n.kind == NodeKind::Fn)
        {
            exports.push(format!(
                "{}: {}",
                serde_json::to_string(alias).unwrap(),
                names[nid]
            ));
        }
    }
    let _ = writeln!(js, "  return {{ {} }};\n}};", exports.join(", "));
    Ok(js)
}

// ============================================================================
// 2. Freestanding C11 / Steam / PlayStation 5 (`prospero-clang`) Backend
// ============================================================================

fn emit_c11_header(module: &Module) -> String {
    let mut h = String::new();
    let _ = writeln!(
        h,
        r#"/* Auto-generated by `baifai bindgen --targets c11` (Steam Clang + Sony PS5 prospero-clang) */
#ifndef KTR_BAIFAI_ABI_H
#define KTR_BAIFAI_ABI_H

#include <stdint.h>
#include <stddef.h>

#ifdef __PROSPERO__
#define KTR_PLATFORM_PS5 1
#else
#define KTR_PLATFORM_PS5 0
#endif

#define KTR_PROGRAM_ID "{}"
#define KTR_FX12_ONE   4096LL
#define KTR_FX20_ONE   1048576LL
#define KTR_BPS_ONE    10000LL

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
    uint32_t len;
    int64_t  i;
    const void *ptr;
}} ktr_val_t;

_Static_assert(sizeof(ktr_val_t) <= 24, "ktr_val_t must fit in 3 registers");

void ktr_arena_reset(void);
size_t ktr_arena_used(void);
int ktr_run_self_tests(void);
"#,
        module.program_id()
    );

    for (alias, nid) in &module.aliases {
        if let Some(node) = module.nodes.get(nid) {
            if node.kind == NodeKind::Fn {
                let cname = c_export_ident(alias);
                let params = if node.params.is_empty() {
                    "void".to_owned()
                } else {
                    (0..node.params.len())
                        .map(|i| format!("ktr_val_t a{i}"))
                        .collect::<Vec<_>>()
                        .join(", ")
                };
                let _ = writeln!(h, "ktr_val_t {cname}({params});");
            }
        }
    }
    h.push_str("\n#endif /* KTR_BAIFAI_ABI_H */\n");
    h
}

fn c_export_ident(alias: &str) -> String {
    let mut s = String::from("ktr_");
    for ch in alias.chars() {
        if ch.is_ascii_alphanumeric() {
            s.push(ch);
        } else {
            s.push('_');
        }
    }
    s
}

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

fn emit_c11_source(module: &Module) -> Result<String, Diagnostic> {
    let names = node_ident_map(module);
    let mut c = String::from(
        r#"/* Auto-generated Freestanding C11 BAIFAI Guest Runtime (Steam + PS5 Prospero) */
#include "ktr_abi.h"

#ifndef KTR_ARENA_BYTES
#define KTR_ARENA_BYTES (64u * 1024u * 1024u)
#endif

#if defined(__GNUC__) || defined(__clang__)
#define KTR_MAYBE_UNUSED __attribute__((unused))
#else
#define KTR_MAYBE_UNUSED
#endif

static uint8_t g_ktr_arena[KTR_ARENA_BYTES];
static size_t  g_ktr_offset = 0u;

void ktr_arena_reset(void) { g_ktr_offset = 0u; }
size_t ktr_arena_used(void) { return g_ktr_offset; }

__attribute__((noreturn)) static void ktr_fault(void) {
    __builtin_trap();
}

KTR_MAYBE_UNUSED static void *ktr_alloc(size_t n) {
    size_t aligned = (n + 7u) & ~((size_t)7u);
    if (aligned > KTR_ARENA_BYTES - g_ktr_offset) ktr_fault();
    void *p = &g_ktr_arena[g_ktr_offset];
    g_ktr_offset += aligned;
    return p;
}

KTR_MAYBE_UNUSED static void ktr_memcpy(void *dst, const void *src, size_t n) {
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    for (size_t i = 0; i < n; i++) d[i] = s[i];
}

KTR_MAYBE_UNUSED static inline ktr_val_t v_unit(void) { ktr_val_t v = {KTR_V_UNIT, 0, 0, 0, NULL}; return v; }
KTR_MAYBE_UNUSED static inline ktr_val_t v_bool(int b) { ktr_val_t v = {KTR_V_BOOL, 0, 0, b ? 1 : 0, NULL}; return v; }
KTR_MAYBE_UNUSED static inline ktr_val_t v_i64(int64_t x) { ktr_val_t v = {KTR_V_I64, 0, 0, x, NULL}; return v; }
KTR_MAYBE_UNUSED static inline ktr_val_t v_str(const char *s, uint32_t n) { ktr_val_t v = {KTR_V_STR, 0, n, 0, s}; return v; }
KTR_MAYBE_UNUSED static inline ktr_val_t v_bytes(const uint8_t *b, uint32_t n) { ktr_val_t v = {KTR_V_BYTES, 0, n, 0, b}; return v; }

KTR_MAYBE_UNUSED static ktr_val_t v_tup(const ktr_val_t *xs, uint32_t n) {
    ktr_val_t *buf = (ktr_val_t *)ktr_alloc((size_t)n * sizeof(ktr_val_t));
    if (n > 0) ktr_memcpy(buf, xs, (size_t)n * sizeof(ktr_val_t));
    ktr_val_t v = {KTR_V_TUP, 0, n, 0, buf};
    return v;
}

KTR_MAYBE_UNUSED static inline ktr_val_t v_proj(ktr_val_t t, uint32_t idx) {
    if (idx >= t.len) ktr_fault();
    return ((const ktr_val_t *)t.ptr)[idx];
}

KTR_MAYBE_UNUSED static ktr_val_t v_inj(uint32_t tag, ktr_val_t pay) {
    ktr_val_t *slot = (ktr_val_t *)ktr_alloc(sizeof(ktr_val_t));
    *slot = pay;
    ktr_val_t v = {KTR_V_SUM, (uint8_t)tag, 1u, 0, slot};
    return v;
}

KTR_MAYBE_UNUSED static inline ktr_val_t v_payload(ktr_val_t s) { return *((const ktr_val_t *)s.ptr); }

KTR_MAYBE_UNUSED static ktr_val_t v_list(const ktr_val_t *xs, uint32_t n) {
    ktr_val_t *buf = n ? (ktr_val_t *)ktr_alloc((size_t)n * sizeof(ktr_val_t)) : NULL;
    if (n > 0) ktr_memcpy(buf, xs, (size_t)n * sizeof(ktr_val_t));
    ktr_val_t v = {KTR_V_LIST, 0, n, 0, buf};
    return v;
}

typedef struct { ktr_val_t k; ktr_val_t v; } ktr_pair_t;
KTR_MAYBE_UNUSED static ktr_val_t v_map(const ktr_pair_t *ps, uint32_t n) {
    ktr_pair_t *buf = n ? (ktr_pair_t *)ktr_alloc((size_t)n * sizeof(ktr_pair_t)) : NULL;
    if (n > 0) ktr_memcpy(buf, ps, (size_t)n * sizeof(ktr_pair_t));
    ktr_val_t v = {KTR_V_MAP, 0, n, 0, buf};
    return v;
}

KTR_MAYBE_UNUSED static inline ktr_val_t op_req(ktr_val_t ok) { if (!ok.i) ktr_fault(); return v_unit(); }
KTR_MAYBE_UNUSED static inline void chk_dec(int64_t *prev, int64_t cur) {
    if (cur < 0 || (*prev >= 0 && cur >= *prev)) ktr_fault();
    *prev = cur;
}

KTR_MAYBE_UNUSED static inline ktr_val_t op_add(ktr_val_t a, ktr_val_t b) {
    int64_t r; if (__builtin_add_overflow(a.i, b.i, &r)) ktr_fault(); return v_i64(r);
}
KTR_MAYBE_UNUSED static inline ktr_val_t op_sub(ktr_val_t a, ktr_val_t b) {
    int64_t r; if (__builtin_sub_overflow(a.i, b.i, &r)) ktr_fault(); return v_i64(r);
}
KTR_MAYBE_UNUSED static inline ktr_val_t op_mul(ktr_val_t a, ktr_val_t b) {
    int64_t r; if (__builtin_mul_overflow(a.i, b.i, &r)) ktr_fault(); return v_i64(r);
}
KTR_MAYBE_UNUSED static inline ktr_val_t op_div(ktr_val_t a, ktr_val_t b) {
    if (b.i == 0 || (a.i == (-9223372036854775807LL - 1LL) && b.i == -1)) ktr_fault();
    return v_i64(a.i / b.i);
}
KTR_MAYBE_UNUSED static inline ktr_val_t op_mod(ktr_val_t a, ktr_val_t b) {
    if (b.i == 0 || (a.i == (-9223372036854775807LL - 1LL) && b.i == -1)) ktr_fault();
    return v_i64(a.i % b.i);
}
KTR_MAYBE_UNUSED static inline ktr_val_t op_neg(ktr_val_t a) {
    if (a.i == (-9223372036854775807LL - 1LL)) ktr_fault();
    return v_i64(-a.i);
}
KTR_MAYBE_UNUSED static inline ktr_val_t op_wadd(ktr_val_t a, ktr_val_t b) { return v_i64((int64_t)((uint64_t)a.i + (uint64_t)b.i)); }
KTR_MAYBE_UNUSED static inline ktr_val_t op_wsub(ktr_val_t a, ktr_val_t b) { return v_i64((int64_t)((uint64_t)a.i - (uint64_t)b.i)); }
KTR_MAYBE_UNUSED static inline ktr_val_t op_wmul(ktr_val_t a, ktr_val_t b) { return v_i64((int64_t)((uint64_t)a.i * (uint64_t)b.i)); }
KTR_MAYBE_UNUSED static inline ktr_val_t op_shl(ktr_val_t a, ktr_val_t b) { return v_i64((int64_t)((uint64_t)a.i << ((uint64_t)b.i & 63u))); }
KTR_MAYBE_UNUSED static inline ktr_val_t op_shr(ktr_val_t a, ktr_val_t b) { return v_i64(a.i >> ((uint64_t)b.i & 63u)); }
KTR_MAYBE_UNUSED static inline ktr_val_t op_ushr(ktr_val_t a, ktr_val_t b) { return v_i64((int64_t)((uint64_t)a.i >> ((uint64_t)b.i & 63u))); }

KTR_MAYBE_UNUSED static int v_cmp(ktr_val_t a, ktr_val_t b) {
    if (a.kind != b.kind) return a.kind < b.kind ? -1 : 1;
    switch (a.kind) {
        case KTR_V_UNIT: return 0;
        case KTR_V_BOOL: case KTR_V_I64: return a.i < b.i ? -1 : (a.i > b.i ? 1 : 0);
        case KTR_V_BYTES: case KTR_V_STR: {
            uint32_t n = a.len < b.len ? a.len : b.len;
            const uint8_t *pa = (const uint8_t *)a.ptr, *pb = (const uint8_t *)b.ptr;
            for (uint32_t i = 0; i < n; i++) if (pa[i] != pb[i]) return pa[i] < pb[i] ? -1 : 1;
            return a.len < b.len ? -1 : (a.len > b.len ? 1 : 0);
        }
        case KTR_V_TUP: case KTR_V_LIST: {
            uint32_t n = a.len < b.len ? a.len : b.len;
            const ktr_val_t *pa = (const ktr_val_t *)a.ptr, *pb = (const ktr_val_t *)b.ptr;
            for (uint32_t i = 0; i < n; i++) { int c = v_cmp(pa[i], pb[i]); if (c) return c; }
            return a.len < b.len ? -1 : (a.len > b.len ? 1 : 0);
        }
        case KTR_V_SUM:
            return a.tag != b.tag ? (a.tag < b.tag ? -1 : 1) : v_cmp(v_payload(a), v_payload(b));
        case KTR_V_MAP: {
            uint32_t n = a.len < b.len ? a.len : b.len;
            const ktr_pair_t *pa = (const ktr_pair_t *)a.ptr, *pb = (const ktr_pair_t *)b.ptr;
            for (uint32_t i = 0; i < n; i++) {
                int ck = v_cmp(pa[i].k, pb[i].k); if (ck) return ck;
                int cv = v_cmp(pa[i].v, pb[i].v); if (cv) return cv;
            }
            return a.len < b.len ? -1 : (a.len > b.len ? 1 : 0);
        }
        default: return 0;
    }
}

KTR_MAYBE_UNUSED static ktr_val_t op_bcat(ktr_val_t a, ktr_val_t b) {
    uint32_t n = a.len + b.len;
    uint8_t *buf = (uint8_t *)ktr_alloc(n ? n : 1u);
    if (a.len) ktr_memcpy(buf, a.ptr, a.len);
    if (b.len) ktr_memcpy(buf + a.len, b.ptr, b.len);
    return v_bytes(buf, n);
}
KTR_MAYBE_UNUSED static ktr_val_t op_scat(ktr_val_t a, ktr_val_t b) {
    ktr_val_t r = op_bcat(a, b); r.kind = KTR_V_STR; return r;
}
KTR_MAYBE_UNUSED static ktr_val_t op_bslice(ktr_val_t b, ktr_val_t lo, ktr_val_t hi) {
    if (lo.i < 0 || hi.i < lo.i || hi.i > (int64_t)b.len) return v_inj(0u, v_unit());
    return v_inj(1u, v_bytes(((const uint8_t *)b.ptr) + lo.i, (uint32_t)(hi.i - lo.i)));
}
KTR_MAYBE_UNUSED static int valid_utf8(const uint8_t *p, uint32_t n) {
    uint32_t i = 0;
    while (i < n) {
        uint8_t c = p[i];
        if (c < 0x80) { i += 1; }
        else if ((c & 0xE0) == 0xC0 && c >= 0xC2 && i + 1 < n && (p[i+1] & 0xC0) == 0x80) { i += 2; }
        else if ((c & 0xF0) == 0xE0 && i + 2 < n && (p[i+1] & 0xC0) == 0x80 && (p[i+2] & 0xC0) == 0x80) {
            if ((c == 0xE0 && p[i+1] < 0xA0) || (c == 0xED && p[i+1] >= 0xA0)) return 0;
            i += 3;
        } else if ((c & 0xF8) == 0xF0 && c <= 0xF4 && i + 3 < n && (p[i+1] & 0xC0) == 0x80 && (p[i+2] & 0xC0) == 0x80 && (p[i+3] & 0xC0) == 0x80) {
            if ((c == 0xF0 && p[i+1] < 0x90) || (c == 0xF4 && p[i+1] >= 0x90)) return 0;
            i += 4;
        } else return 0;
    }
    return 1;
}
KTR_MAYBE_UNUSED static ktr_val_t op_b2s(ktr_val_t b) {
    if (!valid_utf8((const uint8_t *)b.ptr, b.len)) return v_inj(0u, v_unit());
    return v_inj(1u, v_str((const char *)b.ptr, b.len));
}
KTR_MAYBE_UNUSED static ktr_val_t op_sslice(ktr_val_t s, ktr_val_t lo, ktr_val_t hi) {
    if (lo.i < 0 || hi.i < lo.i || hi.i > (int64_t)s.len) return v_inj(0u, v_unit());
    const uint8_t *p = ((const uint8_t *)s.ptr) + lo.i;
    uint32_t len = (uint32_t)(hi.i - lo.i);
    if (!valid_utf8(p, len)) return v_inj(0u, v_unit());
    return v_inj(1u, v_str((const char *)p, len));
}
KTR_MAYBE_UNUSED static ktr_val_t op_bat(ktr_val_t b, ktr_val_t i) {
    if (i.i < 0 || i.i >= (int64_t)b.len) return v_inj(0u, v_unit());
    return v_inj(1u, v_i64((int64_t)((const uint8_t *)b.ptr)[i.i]));
}
KTR_MAYBE_UNUSED static ktr_val_t op_lpush(ktr_val_t xs, ktr_val_t v) {
    ktr_val_t *buf = (ktr_val_t *)ktr_alloc((size_t)(xs.len + 1u) * sizeof(ktr_val_t));
    if (xs.len) ktr_memcpy(buf, xs.ptr, (size_t)xs.len * sizeof(ktr_val_t));
    buf[xs.len] = v;
    ktr_val_t r = {KTR_V_LIST, 0, xs.len + 1u, 0, buf};
    return r;
}
KTR_MAYBE_UNUSED static ktr_val_t op_lget(ktr_val_t xs, ktr_val_t i) {
    if (i.i < 0 || i.i >= (int64_t)xs.len) return v_inj(0u, v_unit());
    return v_inj(1u, ((const ktr_val_t *)xs.ptr)[i.i]);
}
KTR_MAYBE_UNUSED static ktr_val_t op_lset(ktr_val_t xs, ktr_val_t i, ktr_val_t v) {
    if (i.i < 0 || i.i >= (int64_t)xs.len) return v_inj(0u, v_unit());
    ktr_val_t *buf = (ktr_val_t *)ktr_alloc((size_t)xs.len * sizeof(ktr_val_t));
    ktr_memcpy(buf, xs.ptr, (size_t)xs.len * sizeof(ktr_val_t));
    buf[i.i] = v;
    ktr_val_t r = {KTR_V_LIST, 0, xs.len, 0, buf};
    return v_inj(1u, r);
}
KTR_MAYBE_UNUSED static ktr_val_t op_mget(ktr_val_t m, ktr_val_t k) {
    const ktr_pair_t *ps = (const ktr_pair_t *)m.ptr;
    for (uint32_t i = 0; i < m.len; i++) {
        int c = v_cmp(ps[i].k, k);
        if (c == 0) return v_inj(1u, ps[i].v);
        if (c > 0) break;
    }
    return v_inj(0u, v_unit());
}
KTR_MAYBE_UNUSED static ktr_val_t op_mput(ktr_val_t m, ktr_val_t k, ktr_val_t v) {
    const ktr_pair_t *ps = (const ktr_pair_t *)m.ptr;
    ktr_pair_t *buf = (ktr_pair_t *)ktr_alloc((size_t)(m.len + 1u) * sizeof(ktr_pair_t));
    uint32_t out_n = 0u; int put = 0;
    for (uint32_t i = 0; i < m.len; i++) {
        int c = v_cmp(ps[i].k, k);
        if (!put && c == 0) { buf[out_n++] = (ktr_pair_t){k, v}; put = 1; }
        else if (!put && c > 0) { buf[out_n++] = (ktr_pair_t){k, v}; buf[out_n++] = ps[i]; put = 1; }
        else buf[out_n++] = ps[i];
    }
    if (!put) buf[out_n++] = (ktr_pair_t){k, v};
    ktr_val_t r = {KTR_V_MAP, 0, out_n, 0, buf};
    return r;
}
KTR_MAYBE_UNUSED static ktr_val_t op_mdel(ktr_val_t m, ktr_val_t k) {
    const ktr_pair_t *ps = (const ktr_pair_t *)m.ptr;
    ktr_pair_t *buf = m.len ? (ktr_pair_t *)ktr_alloc((size_t)m.len * sizeof(ktr_pair_t)) : NULL;
    uint32_t out_n = 0u;
    for (uint32_t i = 0; i < m.len; i++) if (v_cmp(ps[i].k, k) != 0) buf[out_n++] = ps[i];
    ktr_val_t r = {KTR_V_MAP, 0, out_n, 0, buf};
    return r;
}
KTR_MAYBE_UNUSED static ktr_val_t op_mkeys(ktr_val_t m) {
    const ktr_pair_t *ps = (const ktr_pair_t *)m.ptr;
    ktr_val_t *buf = m.len ? (ktr_val_t *)ktr_alloc((size_t)m.len * sizeof(ktr_val_t)) : NULL;
    for (uint32_t i = 0; i < m.len; i++) buf[i] = ps[i].k;
    ktr_val_t r = {KTR_V_LIST, 0, m.len, 0, buf};
    return r;
}

"#,
    );

    // Forward declarations
    for (nid, node) in &module.nodes {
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

    let mut tests = Vec::new();
    for (nid, node) in &module.nodes {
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
        if node.kind == NodeKind::Test {
            tests.push(own.clone());
        }
    }

    // Exported public alias wrappers
    for (alias, nid) in &module.aliases {
        if let Some(node) = module.nodes.get(nid) {
            if node.kind == NodeKind::Fn {
                let cname = c_export_ident(alias);
                let own = &names[nid];
                let ps = if node.params.is_empty() {
                    "void".to_owned()
                } else {
                    (0..node.params.len())
                        .map(|i| format!("ktr_val_t a{i}"))
                        .collect::<Vec<_>>()
                        .join(", ")
                };
                let mut call_args: Vec<String> =
                    (0..node.params.len()).map(|i| format!("a{i}")).collect();
                if node.dec.is_some() {
                    call_args.push("0LL".to_owned());
                    call_args.push("0".to_owned());
                }
                let _ = writeln!(
                    c,
                    "ktr_val_t {cname}({ps}) {{ return {own}({}); }}",
                    call_args.join(", ")
                );
            }
        }
    }

    let _ = writeln!(c, "\nint ktr_run_self_tests(void) {{");
    for t in &tests {
        let _ = writeln!(c, "    ktr_arena_reset(); (void){t}();");
    }
    let _ = writeln!(c, "    ktr_arena_reset();\n    return {};\n}}", tests.len());
    Ok(c)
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

// ============================================================================
// 3. Authoritative Go 1.27 Server Backend (`ktr_guest.go`)
// ============================================================================

fn go_op(op: &Operand) -> String {
    match op {
        Operand::Unit => "VUnit()".to_owned(),
        Operand::Bool(b) => format!("VBool({b})"),
        Operand::I64(n) => format!("VI64({n})"),
        Operand::Param(i) => format!("a{i}"),
        Operand::Ret => "res".to_owned(),
        Operand::BlockParam(i) => format!("bp[{i}]"),
        Operand::Reg(i) => format!("r[{i}]"),
    }
}

fn emit_go_region(
    region: &Region,
    names: &BTreeMap<NodeId, String>,
    own_name: &str,
    scc: &[NodeId],
    has_dec: bool,
) -> Result<String, Diagnostic> {
    let mut out = String::new();
    let max_reg = region.register_count().max(1);
    let max_bp = region
        .blocks
        .iter()
        .map(|b| b.params.len())
        .max()
        .unwrap_or(0)
        .max(1);
    let _ = writeln!(
        out,
        "\tvar r [{max_reg}]Val\n\tvar bp [{max_bp}]Val\n\t_ = r\n\t_ = bp"
    );
    let _ = writeln!(
        out,
        "\tpc := 0\n\tvar lprev int64 = -1\n\t_ = lprev\n\tfor {{ switch pc {{"
    );
    for (bi, blk) in region.blocks.iter().enumerate() {
        let _ = writeln!(out, "\tcase {bi}:");
        for inst in &blk.insts {
            let rhs = match &inst.op {
                InstOp::ConstStr(s) => format!("VStr({})", serde_json::to_string(s).unwrap()),
                InstOp::ConstBytes(bs) => {
                    let nums: Vec<String> = bs.iter().map(ToString::to_string).collect();
                    format!("VBytes([]byte{{{}}})", nums.join(","))
                }
                InstOp::Copy(a) => go_op(a),
                InstOp::Add(a, b) => format!("OpAdd({}, {})", go_op(a), go_op(b)),
                InstOp::Sub(a, b) => format!("OpSub({}, {})", go_op(a), go_op(b)),
                InstOp::Mul(a, b) => format!("OpMul({}, {})", go_op(a), go_op(b)),
                InstOp::Div(a, b) => format!("OpDiv({}, {})", go_op(a), go_op(b)),
                InstOp::Mod(a, b) => format!("OpMod({}, {})", go_op(a), go_op(b)),
                InstOp::Neg(a) => format!("OpNeg({})", go_op(a)),
                InstOp::WAdd(a, b) => format!("VI64(({}).I + ({}).I)", go_op(a), go_op(b)),
                InstOp::WSub(a, b) => format!("VI64(({}).I - ({}).I)", go_op(a), go_op(b)),
                InstOp::WMul(a, b) => format!("VI64(({}).I * ({}).I)", go_op(a), go_op(b)),
                InstOp::BitAnd(a, b) => format!("VI64(({}).I & ({}).I)", go_op(a), go_op(b)),
                InstOp::BitOr(a, b) => format!("VI64(({}).I | ({}).I)", go_op(a), go_op(b)),
                InstOp::BitXor(a, b) => format!("VI64(({}).I ^ ({}).I)", go_op(a), go_op(b)),
                InstOp::Shl(a, b) => {
                    format!("VI64(({}).I << (uint64(({}).I) & 63))", go_op(a), go_op(b))
                }
                InstOp::Shr(a, b) => {
                    format!("VI64(({}).I >> (uint64(({}).I) & 63))", go_op(a), go_op(b))
                }
                InstOp::UShr(a, b) => format!(
                    "VI64(int64(uint64(({}).I) >> (uint64(({}).I) & 63)))",
                    go_op(a),
                    go_op(b)
                ),
                InstOp::Eq(a, b) => format!("VBool(VCmp({}, {}) == 0)", go_op(a), go_op(b)),
                InstOp::Ne(a, b) => format!("VBool(VCmp({}, {}) != 0)", go_op(a), go_op(b)),
                InstOp::Lt(a, b) => format!("VBool(({}).I < ({}).I)", go_op(a), go_op(b)),
                InstOp::Le(a, b) => format!("VBool(({}).I <= ({}).I)", go_op(a), go_op(b)),
                InstOp::Gt(a, b) => format!("VBool(({}).I > ({}).I)", go_op(a), go_op(b)),
                InstOp::Ge(a, b) => format!("VBool(({}).I >= ({}).I)", go_op(a), go_op(b)),
                InstOp::Not(a) => format!("VBool(({}).I == 0)", go_op(a)),
                InstOp::And(a, b) => {
                    format!("VBool((({}).I != 0) && (({}).I != 0))", go_op(a), go_op(b))
                }
                InstOp::Or(a, b) => {
                    format!("VBool((({}).I != 0) || (({}).I != 0))", go_op(a), go_op(b))
                }
                InstOp::Sel(c, t, e) => format!("OpSel({}, {}, {})", go_op(c), go_op(t), go_op(e)),
                InstOp::Tup(xs) => {
                    let items: Vec<String> = xs.iter().map(go_op).collect();
                    format!("VTup([]Val{{{}}})", items.join(","))
                }
                InstOp::Proj(idx, a) => format!("({}).Arr[{idx}]", go_op(a)),
                InstOp::Inj(tag, _, a) => format!("VInj({tag}, {})", go_op(a)),
                InstOp::StrLen(a) => format!("VI64(int64(len(({}).S)))", go_op(a)),
                InstOp::BytesLen(a) => format!("VI64(int64(len(({}).B)))", go_op(a)),
                InstOp::StrConcat(a, b) => format!("VStr(({}).S + ({}).S)", go_op(a), go_op(b)),
                InstOp::BytesConcat(a, b) => format!("OpBCat({}, {})", go_op(a), go_op(b)),
                InstOp::StrSlice(s, lo, hi) => {
                    format!("OpSSlice({}, {}, {})", go_op(s), go_op(lo), go_op(hi))
                }
                InstOp::BytesSlice(b, lo, hi) => {
                    format!("OpBSlice({}, {}, {})", go_op(b), go_op(lo), go_op(hi))
                }
                InstOp::ByteAt(b, i) => format!("OpBAt({}, {})", go_op(b), go_op(i)),
                InstOp::StrToBytes(s) => format!("VBytes([]byte(({}).S))", go_op(s)),
                InstOp::BytesToStr(b) => format!("OpB2S({})", go_op(b)),
                InstOp::ListNew(_) => "VList(nil)".to_owned(),
                InstOp::ListOf(_, xs) => {
                    let items: Vec<String> = xs.iter().map(go_op).collect();
                    format!("VList([]Val{{{}}})", items.join(","))
                }
                InstOp::ListLen(a) => format!("VI64(int64(len(({}).Arr)))", go_op(a)),
                InstOp::ListPush(xs, v) => format!("OpLPush({}, {})", go_op(xs), go_op(v)),
                InstOp::ListGet(xs, i) => format!("OpLGet({}, {})", go_op(xs), go_op(i)),
                InstOp::ListSet(xs, i, v) => {
                    format!("OpLSet({}, {}, {})", go_op(xs), go_op(i), go_op(v))
                }
                InstOp::MapNew(_, _) => "VMap(nil)".to_owned(),
                InstOp::MapLen(m) => format!("VI64(int64(len(({}).Map)))", go_op(m)),
                InstOp::MapGet(m, k) => format!("OpMGet({}, {})", go_op(m), go_op(k)),
                InstOp::MapPut(m, k, v) => {
                    format!("OpMPut({}, {}, {})", go_op(m), go_op(k), go_op(v))
                }
                InstOp::MapDel(m, k) => format!("OpMDel({}, {})", go_op(m), go_op(k)),
                InstOp::MapKeys(m) => format!("OpMKeys({})", go_op(m)),
                InstOp::Call(target, args) => {
                    let mut call_args: Vec<String> = args.iter().map(go_op).collect();
                    let fn_ident = match target {
                        CallTarget::Node(nid) => names[nid].clone(),
                        CallTarget::SelfNode => {
                            if has_dec {
                                call_args.push("fdec".to_owned());
                            }
                            own_name.to_owned()
                        }
                        CallTarget::Scc(k) => {
                            if has_dec {
                                call_args.push("fdec".to_owned());
                            }
                            names[&scc[*k as usize]].clone()
                        }
                    };
                    format!("{fn_ident}({})", call_args.join(", "))
                }
                InstOp::Assert(a) => format!("OpReq({})", go_op(a)),
                _ => {
                    return Err(Diagnostic::error(
                        "E_BINDGEN_OP",
                        "impure/hole op in Go backend",
                    ));
                }
            };
            let _ = writeln!(out, "\t\tr[{}] = {rhs}", inst.dst);
        }
        if blk.is_loop {
            if let Some(d) = &blk.dec {
                let _ = writeln!(out, "\t\tlprev = ChkDec(lprev, ({}).I)", go_op(d));
            }
        }
        let go_jump = |out_s: &mut String, t: &crate::ir::BranchTarget, pay: Option<&str>| {
            let mut moves = Vec::new();
            if let Some(p) = pay {
                moves.push(p.to_owned());
            }
            for a in &t.args {
                moves.push(go_op(a));
            }
            for (j, m) in moves.iter().enumerate() {
                let _ = writeln!(out_s, "\t\t_t{j} := {m}");
            }
            for j in 0..moves.len() {
                let _ = writeln!(out_s, "\t\tbp[{j}] = _t{j}");
            }
            let _ = writeln!(out_s, "\t\tpc = {}; continue", t.block);
        };
        match &blk.term {
            Terminator::Ret(a) => {
                let _ = writeln!(out, "\t\treturn {}", go_op(a));
            }
            Terminator::Trap(msg) => {
                let _ = writeln!(out, "\t\tpanic({})", serde_json::to_string(msg).unwrap());
            }
            Terminator::Jmp(t) => go_jump(&mut out, t, None),
            Terminator::Br {
                cond,
                then_target,
                else_target,
            } => {
                let _ = writeln!(out, "\t\tif ({}).I != 0 {{", go_op(cond));
                go_jump(&mut out, then_target, None);
                out.push_str("\t\t}\n");
                go_jump(&mut out, else_target, None);
            }
            Terminator::Match { scrutinee, arms } => {
                let _ = writeln!(
                    out,
                    "\t\t_sv := {}\n\t\tswitch _sv.Tag {{",
                    go_op(scrutinee)
                );
                for (tag, arm) in arms.iter().enumerate() {
                    let _ = writeln!(out, "\t\tcase {tag}:");
                    go_jump(&mut out, arm, Some("_sv.Arr[0]"));
                }
                out.push_str("\t\tdefault: panic(\"bad sum tag\")\n\t\t}\n");
            }
        }
    }
    out.push_str("\t}}\n");
    Ok(out)
}

fn emit_go_aot(module: &Module) -> Result<String, Diagnostic> {
    let names = node_ident_map(module);
    let mut g = String::new();
    let _ = writeln!(
        g,
        r#"// Auto-generated by `baifai bindgen --targets go` from certified .bf v2 binary.
package ktrguest

import (
	"bytes"
	"fmt"
	"math"
	"unicode/utf8"
)

const ProgramID = "{}"

type Pair struct{{ K, V Val }}
type Val struct {{
	Kind uint8
	Tag  int
	I    int64
	S    string
	B    []byte
	Arr  []Val
	Map  []Pair
}}

func VUnit() Val              {{ return Val{{Kind: 0}} }}
func VBool(b bool) Val        {{ if b {{ return Val{{Kind: 1, I: 1}} }}; return Val{{Kind: 1}} }}
func VI64(x int64) Val        {{ return Val{{Kind: 2, I: x}} }}
func VBytes(b []byte) Val     {{ cp := append([]byte(nil), b...); return Val{{Kind: 3, B: cp}} }}
func VStr(s string) Val       {{ return Val{{Kind: 4, S: s}} }}
func VTup(xs []Val) Val       {{ return Val{{Kind: 5, Arr: xs}} }}
func VInj(t int, v Val) Val   {{ return Val{{Kind: 6, Tag: t, Arr: []Val{{v}}}} }}
func VList(xs []Val) Val      {{ cp := append([]Val(nil), xs...); return Val{{Kind: 7, Arr: cp}} }}
func VMap(ps []Pair) Val      {{ cp := append([]Pair(nil), ps...); return Val{{Kind: 8, Map: cp}} }}

func OpReq(v Val) Val         {{ if v.I == 0 {{ panic("BAIFAI assert/contract failed") }}; return VUnit() }}
func OpSel(c, t, e Val) Val   {{ if c.I != 0 {{ return t }}; return e }}
func ChkDec(prev, cur int64) int64 {{
	if cur < 0 || (prev >= 0 && cur >= prev) {{ panic("BAIFAI dec failed") }}
	return cur
}}
func OpAdd(a, b Val) Val {{
	r := a.I + b.I
	if (r^a.I)&(r^b.I) < 0 {{ panic("i64 add overflow") }}
	return VI64(r)
}}
func OpSub(a, b Val) Val {{
	r := a.I - b.I
	if (a.I^b.I)&(a.I^r) < 0 {{ panic("i64 sub overflow") }}
	return VI64(r)
}}
func OpMul(a, b Val) Val {{
	if a.I == 0 || b.I == 0 {{ return VI64(0) }}
	if (a.I == math.MinInt64 && b.I == -1) || (b.I == math.MinInt64 && a.I == -1) {{ panic("i64 mul overflow") }}
	r := a.I * b.I
	if r/b.I != a.I {{ panic("i64 mul overflow") }}
	return VI64(r)
}}
func OpDiv(a, b Val) Val {{
	if b.I == 0 || (a.I == math.MinInt64 && b.I == -1) {{ panic("i64 div trap") }}
	return VI64(a.I / b.I)
}}
func OpMod(a, b Val) Val {{
	if b.I == 0 || (a.I == math.MinInt64 && b.I == -1) {{ panic("i64 mod trap") }}
	return VI64(a.I % b.I)
}}
func OpNeg(a Val) Val {{
	if a.I == math.MinInt64 {{ panic("i64 neg overflow") }}
	return VI64(-a.I)
}}

func VCmp(a, b Val) int {{
	if a.Kind != b.Kind {{ if a.Kind < b.Kind {{ return -1 }}; return 1 }}
	switch a.Kind {{
	case 0: return 0
	case 1, 2: if a.I < b.I {{ return -1 }}; if a.I > b.I {{ return 1 }}; return 0
	case 3: return bytes.Compare(a.B, b.B)
	case 4: if a.S < b.S {{ return -1 }}; if a.S > b.S {{ return 1 }}; return 0
	case 5, 7:
		n := len(a.Arr); if len(b.Arr) < n {{ n = len(b.Arr) }}
		for i := 0; i < n; i++ {{ if c := VCmp(a.Arr[i], b.Arr[i]); c != 0 {{ return c }} }}
		if len(a.Arr) < len(b.Arr) {{ return -1 }}; if len(a.Arr) > len(b.Arr) {{ return 1 }}; return 0
	case 6:
		if a.Tag != b.Tag {{ if a.Tag < b.Tag {{ return -1 }}; return 1 }}
		return VCmp(a.Arr[0], b.Arr[0])
	case 8:
		n := len(a.Map); if len(b.Map) < n {{ n = len(b.Map) }}
		for i := 0; i < n; i++ {{
			if ck := VCmp(a.Map[i].K, b.Map[i].K); ck != 0 {{ return ck }}
			if cv := VCmp(a.Map[i].V, b.Map[i].V); cv != 0 {{ return cv }}
		}}
		if len(a.Map) < len(b.Map) {{ return -1 }}; if len(a.Map) > len(b.Map) {{ return 1 }}; return 0
	}}
	return 0
}}

func OpBCat(a, b Val) Val {{ out := make([]byte, 0, len(a.B)+len(b.B)); out = append(out, a.B...); out = append(out, b.B...); return Val{{Kind: 3, B: out}} }}
func OpBSlice(b, lo, hi Val) Val {{
	if lo.I < 0 || hi.I < lo.I || hi.I > int64(len(b.B)) {{ return VInj(0, VUnit()) }}
	return VInj(1, VBytes(b.B[lo.I:hi.I]))
}}
func OpSSlice(s, lo, hi Val) Val {{
	raw := []byte(s.S)
	if lo.I < 0 || hi.I < lo.I || hi.I > int64(len(raw)) {{ return VInj(0, VUnit()) }}
	sub := raw[lo.I:hi.I]
	if !utf8.Valid(sub) {{ return VInj(0, VUnit()) }}
	return VInj(1, VStr(string(sub)))
}}
func OpBAt(b, i Val) Val {{
	if i.I < 0 || i.I >= int64(len(b.B)) {{ return VInj(0, VUnit()) }}
	return VInj(1, VI64(int64(b.B[i.I])))
}}
func OpB2S(b Val) Val {{
	if !utf8.Valid(b.B) {{ return VInj(0, VUnit()) }}
	return VInj(1, VStr(string(b.B)))
}}
func OpLPush(xs, v Val) Val {{ cp := make([]Val, len(xs.Arr)+1); copy(cp, xs.Arr); cp[len(xs.Arr)] = v; return Val{{Kind: 7, Arr: cp}} }}
func OpLGet(xs, i Val) Val {{
	if i.I < 0 || i.I >= int64(len(xs.Arr)) {{ return VInj(0, VUnit()) }}
	return VInj(1, xs.Arr[i.I])
}}
func OpLSet(xs, i, v Val) Val {{
	if i.I < 0 || i.I >= int64(len(xs.Arr)) {{ return VInj(0, VUnit()) }}
	cp := make([]Val, len(xs.Arr)); copy(cp, xs.Arr); cp[i.I] = v
	return VInj(1, Val{{Kind: 7, Arr: cp}})
}}
func OpMGet(m, k Val) Val {{
	for _, p := range m.Map {{
		c := VCmp(p.K, k)
		if c == 0 {{ return VInj(1, p.V) }}
		if c > 0 {{ break }}
	}}
	return VInj(0, VUnit())
}}
func OpMPut(m, k, v Val) Val {{
	out := make([]Pair, 0, len(m.Map)+1)
	put := false
	for _, p := range m.Map {{
		c := VCmp(p.K, k)
		if !put && c == 0 {{ out = append(out, Pair{{k, v}}); put = true }} else if !put && c > 0 {{ out = append(out, Pair{{k, v}}, p); put = true }} else {{ out = append(out, p) }}
	}}
	if !put {{ out = append(out, Pair{{k, v}}) }}
	return Val{{Kind: 8, Map: out}}
}}
func OpMDel(m, k Val) Val {{
	out := make([]Pair, 0, len(m.Map))
	for _, p := range m.Map {{ if VCmp(p.K, k) != 0 {{ out = append(out, p) }} }}
	return Val{{Kind: 8, Map: out}}
}}
func OpMKeys(m Val) Val {{
	out := make([]Val, len(m.Map))
	for i, p := range m.Map {{ out[i] = p.K }}
	return Val{{Kind: 7, Arr: out}}
}}
"#,
        module.program_id()
    );

    let mut tests = Vec::new();
    for (nid, node) in &module.nodes {
        let own = &names[nid];
        let has_dec = node.dec.is_some();
        let mut ps: Vec<String> = (0..node.params.len())
            .map(|i| format!("a{i} Val"))
            .collect();
        if has_dec {
            ps.push("pdec int64".to_owned());
        }
        let _ = writeln!(g, "func {own}({}) Val {{", ps.join(", "));
        for i in 0..node.params.len() {
            let _ = writeln!(g, "\t_ = a{i}");
        }
        if let Some(pre) = &node.pre {
            let code = emit_go_region(pre, &names, own, &node.scc_members, false)?;
            let _ = writeln!(g, "\tOpReq(func() Val {{\n{code}\t}}())");
        }
        if let Some(dec_r) = &node.dec {
            let code = emit_go_region(dec_r, &names, own, &node.scc_members, false)?;
            let _ = writeln!(g, "\tfdec := ChkDec(pdec, (func() Val {{\n{code}\t}}()).I)");
        }
        if let Some(body) = &node.body {
            let code = emit_go_region(body, &names, own, &node.scc_members, has_dec)?;
            if let Some(post) = &node.post {
                let pcode = emit_go_region(post, &names, own, &node.scc_members, false)?;
                let _ = writeln!(
                    g,
                    "\tres := func() Val {{\n{code}\t}}()\n\tOpReq(func() Val {{\n{pcode}\t}}())\n\treturn res"
                );
            } else {
                g.push_str(&code);
            }
        } else {
            g.push_str("\treturn VUnit()\n");
        }
        g.push_str("}\n\n");
        if node.kind == NodeKind::Test {
            tests.push(own.clone());
        }
    }

    let _ = writeln!(g, "var Exports = map[string]func(...Val) Val{{");
    for (alias, nid) in &module.aliases {
        if let Some(node) = module.nodes.get(nid) {
            if node.kind == NodeKind::Fn {
                let own = &names[nid];
                let mut call_args: Vec<String> = (0..node.params.len())
                    .map(|i| format!("args[{i}]"))
                    .collect();
                if node.dec.is_some() {
                    call_args.push("-1".to_owned());
                }
                let _ = writeln!(
                    g,
                    "\t{}: func(args ...Val) Val {{ if len(args) != {} {{ panic(\"arity\") }}; return {own}({}) }},",
                    serde_json::to_string(alias).unwrap(),
                    node.params.len(),
                    call_args.join(", ")
                );
            }
        }
    }
    g.push_str("}\n\nfunc RunSelfTests() (n int, err error) {\n\tdefer func() {\n\t\tif r := recover(); r != nil { err = fmt.Errorf(\"guest test panic: %v\", r) }\n\t}()\n");
    for t in &tests {
        let _ = writeln!(g, "\t_ = {t}(); n++");
    }
    g.push_str("\treturn n, nil\n}\n");
    Ok(g)
}

// ============================================================================
// 4. WebGPU / SPIR-V Shared Fixed-Point & Digital Human Uniform Header
// ============================================================================

fn emit_wgsl_shared(module: &Module) -> String {
    format!(
        r#"// Auto-generated by `baifai bindgen --targets wgsl` — zero-drift BAIFAI <-> GPU constants
// Certified BAIFAI Program ID: {}

const BAIFAI_FX12_ONE: f32 = 4096.0;
const BAIFAI_FX12_INV: f32 = 0.000244140625;
const BAIFAI_FX20_ONE: f32 = 1048576.0;
const BAIFAI_BPS_INV:  f32 = 0.0001;
const BAIFAI_FACS_CHANNELS: u32 = 52u;

struct BaifaiStageFrameUniforms {{
    camera_pos_ws: vec4<f32>,
    camera_fwd_ws: vec4<f32>,
    camera_right_ws: vec4<f32>,
    camera_up_ws: vec4<f32>,
    spotlight_pos_intensity: vec4<f32>,
    spotlight_dir_cone: vec4<f32>,
    spotlight_color_haze: vec4<f32>,
    room_mood_flush_sweat_time: vec4<f32>,
}};
"#,
        module.program_id()
    )
}

fn emit_ps5_pal_header(module: &Module) -> String {
    format!(
        r#"/* Auto-generated by `baifai bindgen --targets c11` — Steam & Sony PS5 Prospero PAL */
#ifndef KTR_PS5_PROSPERO_PAL_H
#define KTR_PS5_PROSPERO_PAL_H
#include "ktr_abi.h"

#define KTR_PAL_PROGRAM_ID "{}"
#define KTR_RENDER_4K_W 3840u
#define KTR_RENDER_4K_H 2160u
#define KTR_RENDER_2K_W 2560u
#define KTR_RENDER_2K_H 1440u

typedef enum {{
    KTR_SKU_WEB_STEAM_18     = 0,
    KTR_SKU_PS5_BASE_4K      = 1,
    KTR_SKU_PS5_PRO_PSSR_4K  = 2
}} ktr_sku_t;

typedef enum {{
    KTR_ROOM_MATURE_17_PSN   = 0,
    KTR_ROOM_REDLIGHT_18_WEB = 1
}} ktr_room_tier_t;

static inline int ktr_pal_room_allowed(ktr_sku_t sku, ktr_room_tier_t tier) {{
    if ((sku == KTR_SKU_PS5_BASE_4K || sku == KTR_SKU_PS5_PRO_PSSR_4K) && tier == KTR_ROOM_REDLIGHT_18_WEB) {{
        return 0; /* Enforce Sony PSN ESRB Mature 17+ / PEGI 18 boundary */
    }}
    return 1;
}}

#endif /* KTR_PS5_PROSPERO_PAL_H */
"#,
        module.program_id()
    )
}

// ============================================================================
// 5. Standalone + Multiplayer 4K Ultra-HD (`app4k`) HTML5 Host Target
//    100% of game data, biographies, 4K shaders, CSS, scene presets, and
//    simulation rules execute directly from the compiled BAIFAI `.bf` guest.
// ============================================================================

/// Marks where a page host receives the generated guest module.
const PAGE_HOST_SLOT: &str = "/*{{BAIFAI_GUEST}}*/";
/// Page used when the application does not supply its own with `--page-host`.
const DEFAULT_PAGE_HOST: &str = include_str!("app_page.html");

fn emit_app4k_html(module: &Module, page_host: Option<&str>) -> Result<String, Diagnostic> {
    for req_fn in [
        "app_title",
        "app_default_resolution",
        "app_ui_css",
        "app_vertex_shader",
        "app_fragment_shader",
        "app_key_scene_count",
        "app_key_scene_preset",
    ] {
        if !module.aliases.contains_key(req_fn) {
            return Err(Diagnostic::error(
                "E_BINDGEN_APP4K_ABI",
                format!("app4k bindgen target requires BAIFAI export '@{req_fn}'"),
            ));
        }
    }

    let js_aot = emit_js_aot(module)?;
    let js_inline = js_aot.replacen(
        "export const createBaifaiGuest",
        "const createBaifaiGuest",
        1,
    );

    let page = page_host.unwrap_or(DEFAULT_PAGE_HOST);
    match page.split_once(PAGE_HOST_SLOT) {
        Some((before, after)) if !after.contains(PAGE_HOST_SLOT) => {
            Ok([before, js_inline.as_str(), after].concat())
        }
        _ => Err(Diagnostic::error(
            "E_BINDGEN_PAGE_HOST",
            format!("the page host must contain '{PAGE_HOST_SLOT}' exactly once"),
        )),
    }
}
