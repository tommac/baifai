//! AI-Native BAIFAI 2.1 Delimiter-Free Arity-Prefix Polish Wire (`!bf2p`) and
//! Declarative Game-Scale Schema Expander (`!use`, `!tag`, `!rec`, `!tbl`, `!codec`, `!fsm`).
//!
//! Designed strictly "By AI, For AI" (zero human-readability weight):
//! 1. Eliminates nested closing-parenthesis counting errors completely via fixed-arity Polish prefix trees
//!    and flat `%var = expr` / `req expr` / `ret expr` statements.
//! 2. Recovers at top-level `!` declaration boundaries so all syntax/field errors across a file return in 1 turn.
//! 3. Expands `!rec` (named multi-word records + `mk`/`getf`/`upd` delta lenses + `%x.field`),
//!    `!tag` (nominal unit/ID tags), `!tbl` (dense finite rule tables), `!codec` (binary LE wire schemas),
//!    `!fsm` (exhaustive state machines), and `!use` (content-addressed `.bf` binary linking)
//!    into canonical zero-opcode `.bfc` / `.bf` v2 Flat-SSA.

use crate::diagnostic::Diagnostic;
use crate::ir::{CallTarget, Module, Node, NodeId, NodeKind};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct UseDirective {
    pub path: String,
    pub hash_prefix: Option<String>,
    pub symbols: Vec<String>,
    pub line: usize,
}

#[derive(Clone, Debug)]
struct RecSchema {
    fields: Vec<(String, String)>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum CodecPrim {
    U8,
    I8,
    U16,
    I16,
    U32,
    I32,
    I64,
}

impl CodecPrim {
    fn parse(s: &str) -> Option<Self> {
        match s {
            "u8" => Some(Self::U8),
            "i8" => Some(Self::I8),
            "u16" => Some(Self::U16),
            "i16" => Some(Self::I16),
            "u32" => Some(Self::U32),
            "i32" => Some(Self::I32),
            "i64" => Some(Self::I64),
            _ => None,
        }
    }

    fn byte_width(self) -> usize {
        match self {
            Self::U8 | Self::I8 => 1,
            Self::U16 | Self::I16 => 2,
            Self::U32 | Self::I32 => 4,
            Self::I64 => 8,
        }
    }

    fn is_signed_sub64(self) -> Option<u32> {
        match self {
            Self::I8 => Some(8),
            Self::I16 => Some(16),
            Self::I32 => Some(32),
            _ => None,
        }
    }
}

/// Fast O(n) check: returns `true` only when the input uses `!bf2p` or top-level `!` schema directives.
/// Standard `.bfc` files (`!bf2 ...`) without `!` directives bypass `bf2p` completely so byte offsets remain untouched.
pub fn needs_bf2p(src: &str) -> bool {
    for raw_line in src.lines() {
        let trimmed = raw_line.trim_start();
        if trimmed.is_empty() || trimmed.starts_with(';') {
            continue;
        }
        if trimmed.starts_with("!bf2p")
            || trimmed.starts_with("!use ")
            || trimmed.starts_with("!tag ")
            || trimmed.starts_with("!rec ")
            || trimmed.starts_with("!tbl ")
            || trimmed.starts_with("!codec ")
            || trimmed.starts_with("!fsm ")
            || trimmed.starts_with("!fn ")
            || trimmed.starts_with("!test ")
            || trimmed.starts_with("!packed ")
            || trimmed.starts_with("!bitstruct ")
            || trimmed.starts_with("!adt ")
            || trimmed.starts_with("!type ")
        {
            return true;
        }
    }
    false
}

/// Scans top-level `!use "path.bf" [#sha_prefix] (@sym1 @sym2 ...)` directives for CLI binary loading.
pub fn extract_use_directives(src: &str) -> Result<Vec<UseDirective>, Diagnostic> {
    let mut out = Vec::new();
    let toks = lex_bf2p(src)?;
    let mut i = 0usize;
    while i < toks.len() {
        if toks[i].text == "!use" && toks[i].at_line_start {
            let line = toks[i].line;
            i += 1;
            let Some(path_tok) = toks.get(i) else {
                return Err(err_at(line, "expected quoted module path after '!use'"));
            };
            let Some(path) = unquote_str(&path_tok.text) else {
                return Err(err_at(
                    path_tok.line,
                    "expected string literal path in '!use \"file.bf\" ...'",
                ));
            };
            i += 1;
            let mut hash_prefix = None;
            if let Some(t) = toks.get(i) {
                if let Some(h) = t.text.strip_prefix('#') {
                    hash_prefix = Some(h.to_owned());
                    i += 1;
                }
            }
            let mut symbols = Vec::new();
            if toks.get(i).is_some_and(|t| t.text == "(") {
                i += 1;
                while i < toks.len() && toks[i].text != ")" {
                    let sym = toks[i].text.strip_prefix('@').unwrap_or(&toks[i].text);
                    symbols.push(sym.to_owned());
                    i += 1;
                }
                if toks.get(i).is_some_and(|t| t.text == ")") {
                    i += 1;
                } else {
                    return Err(err_at(line, "unclosed '(' in '!use' symbol list"));
                }
            } else if toks.get(i).is_some_and(|t| t.text == "*") {
                i += 1;
            }
            out.push(UseDirective {
                path,
                hash_prefix,
                symbols,
                line,
            });
        } else {
            i += 1;
        }
    }
    Ok(out)
}

#[derive(Clone, Debug)]
struct PTok {
    text: String,
    line: usize,
    at_line_start: bool,
}

fn err_at(line: usize, msg: impl Into<String>) -> Diagnostic {
    Diagnostic::error("E_COMPACT_SYNTAX", format!("line {line}: {}", msg.into()))
}

fn unquote_str(s: &str) -> Option<String> {
    if s.len() >= 2 && s.starts_with('"') && s.ends_with('"') {
        let inner = &s[1..s.len() - 1];
        let mut out = String::with_capacity(inner.len());
        let mut chars = inner.chars();
        while let Some(c) = chars.next() {
            if c == '\\' {
                match chars.next()? {
                    'n' => out.push('\n'),
                    'r' => out.push('\r'),
                    't' => out.push('\t'),
                    '\\' => out.push('\\'),
                    '"' => out.push('"'),
                    other => out.push(other),
                }
            } else {
                out.push(c);
            }
        }
        Some(out)
    } else {
        None
    }
}

fn lex_bf2p(src: &str) -> Result<Vec<PTok>, Diagnostic> {
    let bytes = src.as_bytes();
    let mut pos = 0usize;
    let mut line = 1usize;
    let mut line_has_tok = false;
    let mut out = Vec::new();

    while pos < bytes.len() {
        let b = bytes[pos];
        if b == b'\n' {
            pos += 1;
            line += 1;
            line_has_tok = false;
            continue;
        }
        if b.is_ascii_whitespace() {
            pos += 1;
            continue;
        }
        if b == b';' {
            while pos < bytes.len() && bytes[pos] != b'\n' {
                pos += 1;
            }
            continue;
        }
        let at_line_start = !line_has_tok;
        line_has_tok = true;

        if matches!(b, b'(' | b')' | b'[' | b']' | b'{' | b'}' | b':') {
            if b == b':' && pos + 1 < bytes.len() && bytes[pos + 1] == b':' {
                // Keep `::` glued to adjacent identifier if any
                out.push(PTok {
                    text: "::".to_owned(),
                    line,
                    at_line_start,
                });
                pos += 2;
                continue;
            }
            out.push(PTok {
                text: (b as char).to_string(),
                line,
                at_line_start,
            });
            pos += 1;
            continue;
        }
        if b == b'-' && pos + 1 < bytes.len() && bytes[pos + 1] == b'>' {
            out.push(PTok {
                text: "->".to_owned(),
                line,
                at_line_start,
            });
            pos += 2;
            continue;
        }
        if b == b'b' && pos + 1 < bytes.len() && bytes[pos + 1] == b'"' {
            let start = pos;
            pos += 2;
            while pos < bytes.len() && bytes[pos] != b'"' {
                if bytes[pos] == b'\n' {
                    return Err(err_at(line, "unterminated byte literal"));
                }
                pos += 1;
            }
            if pos >= bytes.len() {
                return Err(err_at(line, "unterminated byte literal"));
            }
            pos += 1;
            out.push(PTok {
                text: src[start..pos].to_owned(),
                line,
                at_line_start,
            });
            continue;
        }
        if src[pos..].starts_with("\"\"\"") {
            let start_line = line;
            pos += 3;
            let content_start = pos;
            let mut end_content = None;
            while pos < src.len() {
                if src[pos..].starts_with("\"\"\"") {
                    end_content = Some(pos);
                    pos += 3;
                    break;
                }
                let ch = src[pos..].chars().next().unwrap();
                if ch == '\n' {
                    line += 1;
                }
                pos += ch.len_utf8();
            }
            let Some(end_idx) = end_content else {
                return Err(err_at(
                    start_line,
                    "unterminated '\"\"\"' multi-line string literal",
                ));
            };
            let normalized = serde_json::to_string(&src[content_start..end_idx]).unwrap();
            out.push(PTok {
                text: normalized,
                line: start_line,
                at_line_start,
            });
            continue;
        }
        if b == b'"' {
            let start = pos;
            pos += 1;
            let mut closed = false;
            while pos < src.len() {
                let ch = src[pos..].chars().next().unwrap();
                pos += ch.len_utf8();
                if ch == '\n' {
                    line += 1;
                } else if ch == '\\' {
                    if let Some(esc) = src[pos..].chars().next() {
                        pos += esc.len_utf8();
                    }
                } else if ch == '"' {
                    closed = true;
                    break;
                }
            }
            if !closed {
                return Err(err_at(line, "unterminated string literal"));
            }
            out.push(PTok {
                text: src[start..pos].to_owned(),
                line,
                at_line_start,
            });
            continue;
        }

        let start = pos;
        while pos < bytes.len() {
            let c = bytes[pos];
            if c.is_ascii_whitespace()
                || matches!(c, b'(' | b')' | b'[' | b']' | b'{' | b'}' | b'"' | b';')
            {
                break;
            }
            if c == b':' {
                if pos + 1 < bytes.len() && bytes[pos + 1] == b':' {
                    pos += 2;
                    continue;
                }
                break;
            }
            if c == b'-' && pos > start && pos + 1 < bytes.len() && bytes[pos + 1] == b'>' {
                break;
            }
            pos += 1;
        }
        out.push(PTok {
            text: src[start..pos].to_owned(),
            line,
            at_line_start,
        });
    }
    Ok(out)
}

fn is_top_directive(tok: &PTok) -> bool {
    tok.at_line_start
        && matches!(
            tok.text.as_str(),
            "!bf2p"
                | "!bf2"
                | "!use"
                | "!tag"
                | "!rec"
                | "!tbl"
                | "!codec"
                | "!fsm"
                | "!fn"
                | "!test"
                | "!packed"
                | "!bitstruct"
                | "!adt"
                | "!type"
                | "!alias"
        )
}

#[derive(Default)]
struct SchemaCtx {
    recs: BTreeMap<String, RecSchema>,
    /// Unambiguous `field -> (rec_name, idx)` lookup fallback when static receiver type is unknown.
    unique_fields: BTreeMap<String, Option<usize>>,
    tags: BTreeMap<String, String>,
    fn_arities: BTreeMap<String, usize>,
    fn_sigs: BTreeMap<String, (Vec<String>, String)>,
    imported_nodes: BTreeMap<NodeId, Node>,
    imported_aliases: BTreeMap<String, NodeId>,
}

#[derive(Clone, Default)]
struct LocalTypes {
    params: Vec<String>,
    ret_ty: Option<String>,
    vars: BTreeMap<String, String>,
}

#[derive(Clone, Debug)]
struct UpdChain {
    rec_name: String,
    base_bfc: String,
    updates: BTreeMap<usize, String>,
}

#[derive(Clone, Debug)]
struct ParsedExpr {
    bfc: String,
    ty: Option<String>,
    upd_chain: Option<UpdChain>,
}

impl ParsedExpr {
    fn plain(bfc: String, ty: Option<String>) -> Self {
        Self {
            bfc,
            ty,
            upd_chain: None,
        }
    }
}

fn err_field_unknown(line: usize, field: &str, rname: &str) -> Diagnostic {
    Diagnostic::error(
        "E_TYPE_FIELD_UNKNOWN",
        format!("line {line}: unknown field '.{field}' on !rec '{rname}'"),
    )
}

fn unwrap_try_type(ty: &str) -> Option<String> {
    let trimmed = ty.trim();
    if let Some(inner) = trimmed.strip_prefix("O<").and_then(|s| s.strip_suffix('>')) {
        return Some(inner.trim().to_owned());
    }
    if let Some(inner) = trimmed.strip_prefix("R<").and_then(|s| s.strip_suffix('>')) {
        let mut depth = 0usize;
        for (idx, ch) in inner.char_indices() {
            match ch {
                '<' | '(' | '[' => depth += 1,
                '>' | ')' | ']' => depth = depth.saturating_sub(1),
                ',' if depth == 0 => return Some(inner[idx + 1..].trim().to_owned()),
                _ => {}
            }
        }
    }
    None
}

impl SchemaCtx {
    fn register_rec(
        &mut self,
        name: String,
        fields: Vec<(String, String)>,
        line: usize,
    ) -> Result<String, Diagnostic> {
        if fields.is_empty() {
            return Err(err_at(
                line,
                format!("!rec '{name}' must declare at least 1 field"),
            ));
        }
        let mut seen = BTreeSet::new();
        for (idx, (fname, _)) in fields.iter().enumerate() {
            if !seen.insert(fname.clone()) {
                return Err(err_at(
                    line,
                    format!("duplicate field '{fname}' in !rec '{name}'"),
                ));
            }
            match self.unique_fields.get(fname) {
                None => {
                    self.unique_fields.insert(fname.clone(), Some(idx));
                }
                Some(Some(prev_idx)) if *prev_idx == idx => {}
                _ => {
                    self.unique_fields.insert(fname.clone(), None);
                }
            }
        }
        let tup_tys: Vec<&str> = fields.iter().map(|(_, t)| t.as_str()).collect();
        let bfc = if tup_tys.len() == 1 {
            format!("type {name} = {}\n", tup_tys[0])
        } else {
            format!("type {name} = (* {})\n", tup_tys.join(" "))
        };
        self.recs.insert(name, RecSchema { fields });
        Ok(bfc)
    }

    fn resolve_field_typed(
        &self,
        explicit_rec: Option<&str>,
        inferred_ty: Option<&str>,
        field: &str,
        line: usize,
    ) -> Result<(usize, Option<String>), Diagnostic> {
        if let Some(rname) = explicit_rec {
            let rec = self
                .recs
                .get(rname)
                .ok_or_else(|| err_at(line, format!("unknown !rec '{rname}'")))?;
            let idx = rec
                .fields
                .iter()
                .position(|(f, _)| f == field)
                .ok_or_else(|| err_field_unknown(line, field, rname))?;
            return Ok((idx, Some(rec.fields[idx].1.clone())));
        }
        if let Some(rname) = inferred_ty.filter(|t| self.recs.contains_key(*t)) {
            let rec = &self.recs[rname];
            let idx = rec
                .fields
                .iter()
                .position(|(f, _)| f == field)
                .ok_or_else(|| err_field_unknown(line, field, rname))?;
            return Ok((idx, Some(rec.fields[idx].1.clone())));
        }
        match self.unique_fields.get(field) {
            Some(Some(idx)) => {
                let mut common_ty: Option<String> = None;
                for rec in self.recs.values() {
                    if let Some((fnm, fty)) = rec.fields.get(*idx) {
                        if fnm == field {
                            match &common_ty {
                                None => common_ty = Some(fty.clone()),
                                Some(prev) if prev != fty => {
                                    common_ty = None;
                                    break;
                                }
                                _ => {}
                            }
                        }
                    }
                }
                Ok((*idx, common_ty))
            }
            Some(None) => Err(err_at(
                line,
                format!(
                    "ambiguous field '.{field}' across multiple !rec layouts; annotate receiver !rec type or qualify as '(getf RecName {field} expr)'"
                ),
            )),
            None => Err(err_at(line, format!("unknown !rec field '.{field}'"))),
        }
    }
}

pub struct Bf2pExpanded {
    pub bfc: String,
    pub imported_nodes: Vec<Node>,
    pub imported_aliases: BTreeMap<String, NodeId>,
}

/// Preprocesses AI-native `!bf2p` source (and binary `!use` imports) into canonical `.bfc` text
/// plus transitively linked `Node`s and alias bindings.
pub fn preprocess_bf2p(
    src: &str,
    imported_modules: &BTreeMap<String, Module>,
) -> Result<Bf2pExpanded, Vec<Diagnostic>> {
    preprocess_bf2p_with_schemas(src, imported_modules, &BTreeMap::new())
}

pub fn preprocess_bf2p_with_schemas(
    src: &str,
    imported_modules: &BTreeMap<String, Module>,
    imported_sources: &BTreeMap<String, String>,
) -> Result<Bf2pExpanded, Vec<Diagnostic>> {
    let toks = lex_bf2p(src).map_err(|d| vec![d])?;
    if toks.is_empty() {
        return Ok(Bf2pExpanded {
            bfc: String::new(),
            imported_nodes: Vec::new(),
            imported_aliases: BTreeMap::new(),
        });
    }

    // Partition token stream into top-level `!` chunks for multi-declaration fault isolation.
    let mut chunks: Vec<&[PTok]> = Vec::new();
    let mut cur_start = 0usize;
    for idx in 1..toks.len() {
        if is_top_directive(&toks[idx]) {
            chunks.push(&toks[cur_start..idx]);
            cur_start = idx;
        }
    }
    chunks.push(&toks[cur_start..]);

    let mut local_type_names = BTreeSet::new();
    for chunk in &chunks {
        if chunk.len() >= 2 {
            match chunk[0].text.as_str() {
                "!rec" | "!tag" | "!codec" | "!type" | "!packed" | "!bitstruct" | "!adt" => {
                    local_type_names.insert(chunk[1].text.clone());
                }
                "!tbl" => {
                    local_type_names.insert(format!("{}Row", chunk[1].text));
                }
                _ => {}
            }
        }
    }

    let mut ctx = SchemaCtx::default();
    let mut imported_type_defs = String::new();
    // Pre-populate `!rec`, `!tbl`, `!codec`, `!tag`, and `!fn` schemas from imported `.bfp` headers!
    for dep_src in imported_sources.values() {
        let _ = import_schema_layouts(
            dep_src,
            &local_type_names,
            &mut imported_type_defs,
            &mut ctx,
        );
    }
    let mut diags: Vec<Diagnostic> = Vec::new();

    // Pass 1: Pre-scan `!fn`, `!tbl`, `!codec`, `!fsm`, and `!use` arities so forward `@fn` Polish calls work!
    for chunk in &chunks {
        if chunk.is_empty() {
            continue;
        }
        match chunk[0].text.as_str() {
            "!bitstruct" => {
                if let Some(bname) = chunk.get(1).map(|t| t.text.clone()) {
                    if !local_type_names.contains(&bname) {
                        if let Ok(bd) = expand_passthrough_decl("bitstruct", &chunk[1..]) {
                            imported_type_defs.push_str(&bd);
                        }
                    }
                }
            }
            "!fn" => {
                if let Some((fname, param_tys, ret_ty)) = prescan_fn_sig(chunk) {
                    ctx.fn_arities.insert(fname.clone(), param_tys.len());
                    ctx.fn_sigs.insert(fname, (param_tys, ret_ty));
                }
            }
            "!tbl" => {
                if let Some(tname) = chunk.get(1).map(|t| t.text.as_str()) {
                    ctx.fn_arities.insert(format!("{tname}.count"), 0);
                    ctx.fn_arities.insert(format!("{tname}.get"), 1);
                    ctx.fn_sigs
                        .insert(format!("{tname}.count"), (vec![], "I".to_owned()));
                    ctx.fn_sigs.insert(
                        format!("{tname}.get"),
                        (vec!["I".to_owned()], format!("{tname}Row")),
                    );
                }
            }
            "!codec" => {
                if let Some(cname) = chunk.get(1).map(|t| t.text.as_str()) {
                    ctx.fn_arities.insert(format!("{cname}.size"), 0);
                    ctx.fn_arities.insert(format!("{cname}.enc"), 1);
                    ctx.fn_arities.insert(format!("{cname}.dec"), 1);
                    ctx.fn_sigs
                        .insert(format!("{cname}.size"), (vec![], "I".to_owned()));
                    ctx.fn_sigs.insert(
                        format!("{cname}.enc"),
                        (vec![cname.to_owned()], "Y".to_owned()),
                    );
                    ctx.fn_sigs.insert(
                        format!("{cname}.dec"),
                        (vec!["Y".to_owned()], format!("O<{cname}>")),
                    );
                }
            }
            "!fsm" => {
                if let Some(fname) = chunk.get(1).map(|t| t.text.as_str()) {
                    ctx.fn_arities.insert(format!("{fname}.step"), 2);
                }
            }
            _ => {}
        }
    }

    let mut out_bfc = String::with_capacity(src.len() * 2 + 512);
    let mut wrote_header = false;
    let prelude_helpers = concat!(
        "fn __bf2p_sadd 2:(sadd $0 $1)\n",
        "fn __bf2p_ssub 2:(ssub $0 $1)\n",
        "fn __bf2p_smul 2:(smul $0 $1)\n",
        "fn __bf2p_sdiv 3:(sdiv_or $0 $1 $2)\n",
        "fn __bf2p_smod 3:(smod_or $0 $1 $2)\n",
        "fn __bf2p_clamp 3:(clamp $0 $1 $2)\n",
        "fn __bf2p_byte(Y I)->I:(match (byte_at $0 $1) ((_) 0) ((b) b))\n",
    );
    let mut wrote_prelude = false;

    // Pass 2: Expand every top-level declaration independently with full fault recovery.
    for chunk in &chunks {
        if chunk.is_empty() {
            continue;
        }
        let head = chunk[0].text.as_str();
        let line = chunk[0].line;
        let res: Result<String, Diagnostic> = match head {
            "!bf2p" | "!bf2" => {
                let mname = chunk
                    .get(1)
                    .map(|t| t.text.as_str())
                    .ok_or_else(|| err_at(line, "expected module name after header"));
                match mname {
                    Ok(n) => {
                        wrote_header = true;
                        wrote_prelude = true;
                        nothing_after(chunk, 2)
                            .map(|()| format!("!bf2 {n}\n{imported_type_defs}{prelude_helpers}"))
                    }
                    Err(e) => Err(e),
                }
            }
            "!use" => expand_use(chunk, imported_modules, &mut ctx).map(|()| String::new()),
            "!tag" => expand_tag(chunk, &mut ctx),
            "!packed" => expand_passthrough_decl("packed", &chunk[1..]),
            "!bitstruct" => expand_passthrough_decl("bitstruct", &chunk[1..]),
            "!type" => expand_passthrough_decl("type", &chunk[1..]),
            "!adt" => expand_passthrough_decl("adt", &chunk[1..]),
            "!alias" => expand_passthrough_decl("alias", &chunk[1..]),
            "!rec" => expand_rec(chunk, &mut ctx),
            "!tbl" => expand_tbl(chunk, &mut ctx),
            "!codec" => expand_codec(chunk, &mut ctx),
            "!fsm" => expand_fsm(chunk, &mut ctx),
            "!fn" => expand_polish_fn(chunk, &ctx),
            "!test" => expand_polish_test(chunk, &ctx),
            _ => expand_raw_tokens(chunk, &ctx),
        };
        match res {
            Ok(code) => {
                if !wrote_header && !code.is_empty() {
                    out_bfc.push_str("!bf2 anon\n");
                    wrote_header = true;
                }
                if !wrote_prelude && !code.is_empty() {
                    out_bfc.push_str(&imported_type_defs);
                    out_bfc.push_str(prelude_helpers);
                    wrote_prelude = true;
                }
                out_bfc.push_str(&code);
            }
            Err(d) => diags.push(d),
        }
    }

    if !diags.is_empty() {
        return Err(diags);
    }

    let nodes: Vec<Node> = ctx.imported_nodes.into_values().collect();
    Ok(Bf2pExpanded {
        bfc: out_bfc,
        imported_nodes: nodes,
        imported_aliases: ctx.imported_aliases,
    })
}

fn prescan_fn_sig(chunk: &[PTok]) -> Option<(String, Vec<String>, String)> {
    let fname = chunk.get(1)?.text.clone();
    let mut i = 2usize;
    if chunk.get(i).is_some_and(|t| t.text == "[") {
        let mut depth = 1usize;
        i += 1;
        while i < chunk.len() && depth > 0 {
            if chunk[i].text == "[" {
                depth += 1;
            } else if chunk[i].text == "]" {
                depth -= 1;
            }
            i += 1;
        }
    }
    let tok = chunk.get(i)?;
    if tok.text == "(" {
        let mut params = Vec::new();
        i += 1;
        while i < chunk.len() && chunk[i].text != ")" {
            let (pty, next_i) = read_one_type_form(chunk, i)?;
            params.push(pty);
            i = next_i;
        }
        if chunk.get(i).is_none_or(|t| t.text != ")") {
            return None;
        }
        i += 1;
        let ret_ty = if chunk.get(i).is_some_and(|t| t.text == "->") {
            read_one_type_form(chunk, i + 1)?.0
        } else {
            "U".to_owned()
        };
        Some((fname, params, ret_ty))
    } else if tok.text.len() == 1 {
        let n = tok.text.parse::<usize>().ok()?;
        Some((fname, vec!["I".to_owned(); n], "I".to_owned()))
    } else {
        None
    }
}

/// What stands behind a directive without starting with `!` belongs to nothing and would be left out.
fn nothing_after(chunk: &[PTok], end: usize) -> Result<(), Diagnostic> {
    chunk.get(end).map_or(Ok(()), |t| {
        Err(err_at(
            t.line,
            format!(
                "'{}' would be left out: after '{}', start every declaration with '!', such as '!fn'",
                t.text, chunk[0].text
            ),
        ))
    })
}

fn expand_use(
    chunk: &[PTok],
    imported_modules: &BTreeMap<String, Module>,
    ctx: &mut SchemaCtx,
) -> Result<(), Diagnostic> {
    let line = chunk[0].line;
    let Some(path_tok) = chunk.get(1) else {
        return Err(err_at(line, "'!use' requires a quoted .bf path"));
    };
    let Some(path) = unquote_str(&path_tok.text) else {
        return Err(err_at(line, "'!use' path must be a string literal"));
    };
    let Some(dep_mod) = imported_modules.get(&path) else {
        return Err(err_at(
            line,
            format!("imported module '{path}' not loaded (build '{path}' first or pass --link)"),
        ));
    };
    let mut i = 2usize;
    if let Some(t) = chunk.get(i) {
        if let Some(expected_prefix) = t.text.strip_prefix('#') {
            let actual_pid = dep_mod.program_id();
            if !actual_pid.starts_with(expected_prefix) {
                return Err(err_at(
                    line,
                    format!(
                        "'!use \"{path}\"' program_id mismatch: expected prefix #{expected_prefix}, got #{actual_pid}"
                    ),
                ));
            }
            i += 1;
        }
    }

    let requested: Vec<String> = if chunk.get(i).is_some_and(|t| t.text == "*") {
        dep_mod
            .aliases
            .iter()
            .filter(|(_, nid)| {
                dep_mod
                    .nodes
                    .get(nid)
                    .is_some_and(|n| n.kind == NodeKind::Fn)
            })
            .map(|(a, _)| a.clone())
            .collect()
    } else if chunk.get(i).is_some_and(|t| t.text == "(") {
        i += 1;
        let mut syms = Vec::new();
        while i < chunk.len() && chunk[i].text != ")" {
            let s = chunk[i].text.strip_prefix('@').unwrap_or(&chunk[i].text);
            syms.push(s.to_owned());
            i += 1;
        }
        if chunk.get(i).is_none_or(|t| t.text != ")") {
            return Err(err_at(line, "unclosed '(' in '!use'"));
        }
        syms
    } else {
        return Err(err_at(line, "expected '(@fn ...)' or '*' in '!use'"));
    };
    nothing_after(chunk, i + 1)?;

    // Pull requested symbols and their transitive `NodeId` dependency cone.
    let mut worklist = Vec::new();
    for sym in requested {
        let Some(&nid) = dep_mod.aliases.get(&sym) else {
            return Err(err_at(
                line,
                format!("imported module '{path}' does not export '@{sym}'"),
            ));
        };
        let Some(node) = dep_mod.nodes.get(&nid) else {
            return Err(err_at(
                line,
                format!("corrupt node for '@{sym}' in '{path}'"),
            ));
        };
        if node.kind != NodeKind::Fn {
            return Err(err_at(
                line,
                format!("'@{sym}' in '{path}' is a test, not a function"),
            ));
        }
        ctx.fn_arities.insert(sym.clone(), node.params.len());
        ctx.imported_aliases.insert(sym, nid);
        worklist.push(nid);
    }

    while let Some(nid) = worklist.pop() {
        if ctx.imported_nodes.contains_key(&nid) {
            continue;
        }
        let Some(node) = dep_mod.nodes.get(&nid) else {
            return Err(err_at(
                line,
                format!("missing transitive node {nid} in '{path}'"),
            ));
        };
        for &scc_id in &node.scc_members {
            if !ctx.imported_nodes.contains_key(&scc_id) {
                worklist.push(scc_id);
            }
        }
        for (_, region) in node.regions() {
            for b in &region.blocks {
                for inst in &b.insts {
                    if let crate::ir::InstOp::Call(CallTarget::Node(callee_id), _) = &inst.op {
                        if !ctx.imported_nodes.contains_key(callee_id) {
                            worklist.push(*callee_id);
                        }
                    }
                }
            }
        }
        ctx.imported_nodes.insert(nid, node.clone());
    }

    Ok(())
}

fn expand_tag(chunk: &[PTok], ctx: &mut SchemaCtx) -> Result<String, Diagnostic> {
    let line = chunk[0].line;
    let Some(name_tok) = chunk.get(1) else {
        return Err(err_at(line, "'!tag' requires a tag type name"));
    };
    let mut idx = 2usize;
    if chunk.get(idx).is_some_and(|t| t.text == "=") {
        idx += 1;
    }
    let ty_str = render_type_tokens(&chunk[idx..], line)?;
    ctx.tags.insert(name_tok.text.clone(), ty_str.clone());
    Ok(format!("type {} = {ty_str}\n", name_tok.text))
}

fn expand_passthrough_decl(kw: &str, rest: &[PTok]) -> Result<String, Diagnostic> {
    let mut out = String::from(kw);
    out.push(' ');
    append_spaced_tokens(&mut out, rest);
    out.push('\n');
    Ok(out)
}

fn expand_raw_tokens(chunk: &[PTok], _ctx: &SchemaCtx) -> Result<String, Diagnostic> {
    let mut out = String::new();
    append_spaced_tokens(&mut out, chunk);
    out.push('\n');
    Ok(out)
}

fn append_spaced_tokens(out: &mut String, toks: &[PTok]) {
    for (idx, t) in toks.iter().enumerate() {
        if idx > 0 {
            let prev = toks[idx - 1].text.as_str();
            let cur = t.text.as_str();
            if prev != "(" && prev != "[" && prev != "::" && cur != ")" && cur != "]" && cur != "::"
            {
                out.push(' ');
            }
        }
        out.push_str(&t.text);
    }
}

fn render_type_tokens(toks: &[PTok], line: usize) -> Result<String, Diagnostic> {
    if toks.is_empty() {
        return Err(err_at(line, "missing type expression"));
    }
    let mut out = String::new();
    append_spaced_tokens(&mut out, toks);
    Ok(out)
}

fn parse_typed_field_list(
    toks: &[PTok],
    start: usize,
    line: usize,
) -> Result<(Vec<(String, String)>, usize), Diagnostic> {
    if toks.get(start).is_none_or(|t| t.text != "(") {
        return Err(err_at(line, "expected '(' opening field list"));
    }
    let mut i = start + 1;
    let mut fields = Vec::new();
    while i < toks.len() && toks[i].text != ")" {
        let fname = toks[i].text.clone();
        i += 1;
        if toks.get(i).is_some_and(|t| t.text == ":") {
            i += 1;
        }
        let Some((fty, next_i)) = read_one_type_form(toks, i) else {
            return Err(err_at(line, format!("missing field type after '{fname}'")));
        };
        fields.push((fname, fty));
        i = next_i;
    }
    if toks.get(i).is_none_or(|t| t.text != ")") {
        return Err(err_at(line, "unclosed '(' in field list"));
    }
    Ok((fields, i + 1))
}

fn read_one_type_form(toks: &[PTok], start: usize) -> Option<(String, usize)> {
    let t0 = toks.get(start)?;
    if matches!(t0.text.as_str(), "(" | "[" | "{") {
        let open = t0.text.as_str();
        let close = match open {
            "(" => ")",
            "[" => "]",
            _ => "}",
        };
        let mut depth = 1usize;
        let mut i = start + 1;
        while i < toks.len() && depth > 0 {
            if toks[i].text == open {
                depth += 1;
            } else if toks[i].text == close {
                depth -= 1;
            }
            i += 1;
        }
        let mut s = String::new();
        append_spaced_tokens(&mut s, &toks[start..i]);
        Some((s, i))
    } else {
        Some((t0.text.clone(), start + 1))
    }
}

fn expand_rec(chunk: &[PTok], ctx: &mut SchemaCtx) -> Result<String, Diagnostic> {
    let line = chunk[0].line;
    let Some(name_tok) = chunk.get(1) else {
        return Err(err_at(line, "'!rec' requires a record name"));
    };
    let (fields, end_idx) = parse_typed_field_list(chunk, 2, line)?;
    if end_idx != chunk.len() {
        return Err(err_at(
            line,
            "unexpected trailing tokens after '!rec' declaration",
        ));
    }
    ctx.register_rec(name_tok.text.clone(), fields, line)
}

fn expand_tbl(chunk: &[PTok], ctx: &mut SchemaCtx) -> Result<String, Diagnostic> {
    // `!tbl Name(id:I -> col1:I col2:B ...) [ k0 v0_1 v0_2 ... _ d1 d2 ... ]`
    let line = chunk[0].line;
    let Some(tname) = chunk.get(1).map(|t| t.text.clone()) else {
        return Err(err_at(line, "'!tbl' requires a table name"));
    };
    if chunk.get(2).is_none_or(|t| t.text != "(") {
        return Err(err_at(
            line,
            "expected '(' in '!tbl Name(key:I -> col:T ...)'",
        ));
    }
    let arrow_pos = chunk.iter().position(|t| t.text == "->").ok_or_else(|| {
        err_at(
            line,
            "'!tbl' header requires '->' separating key from columns",
        )
    })?;
    let mut i = arrow_pos + 1;
    let mut cols = Vec::new();
    while i < chunk.len() && chunk[i].text != ")" {
        let cname = chunk[i].text.clone();
        i += 1;
        if chunk.get(i).is_some_and(|t| t.text == ":") {
            i += 1;
        }
        let (cty, next_i) = read_one_type_form(chunk, i)
            .ok_or_else(|| err_at(line, format!("missing type for column '{cname}'")))?;
        cols.push((cname, cty));
        i = next_i;
    }
    if chunk.get(i).is_none_or(|t| t.text != ")") {
        return Err(err_at(line, "unclosed ')' in '!tbl' schema"));
    }
    i += 1;
    if chunk.get(i).is_none_or(|t| t.text != "[") {
        return Err(err_at(line, "expected '[' opening '!tbl' row matrix"));
    }
    i += 1;
    let mut cells = Vec::new();
    while i < chunk.len() && chunk[i].text != "]" {
        cells.push(chunk[i].text.clone());
        i += 1;
    }
    if chunk.get(i).is_none_or(|t| t.text != "]") {
        return Err(err_at(line, "unclosed ']' in '!tbl' row matrix"));
    }

    let stride = 1 + cols.len();
    if cols.is_empty() || cells.is_empty() || cells.len() % stride != 0 {
        return Err(err_at(
            line,
            format!(
                "'!tbl {tname}' cell count ({}) must be a non-zero multiple of 1 + {} columns ({stride})",
                cells.len(),
                cols.len()
            ),
        ));
    }

    let row_rec_name = format!("{tname}Row");
    let mut out = ctx.register_rec(row_rec_name.clone(), cols.clone(), line)?;
    let rows: Vec<&[String]> = cells.chunks(stride).collect();
    let has_explicit_default = rows.last().is_some_and(|r| r[0] == "_");
    let keyed_rows = if has_explicit_default {
        &rows[..rows.len() - 1]
    } else {
        &rows[..rows.len().saturating_sub(1)]
    };
    let default_row = rows.last().unwrap();

    let fmt_row_val = |vals: &[String]| -> String {
        if vals.len() == 1 {
            vals[0].clone()
        } else {
            format!("(tup {})", vals.join(" "))
        }
    };

    let _ = writeln!(out, "fn {tname}.count()->I:{}", rows.len());
    if keyed_rows.is_empty() {
        let _ = writeln!(
            out,
            "fn {tname}.get(I)->{row_rec_name}:{}",
            fmt_row_val(&default_row[1..])
        );
    } else {
        let mut arms = String::new();
        for r in keyed_rows {
            let _ = write!(arms, " ({} {})", r[0], fmt_row_val(&r[1..]));
        }
        let _ = write!(arms, " (_ {})", fmt_row_val(&default_row[1..]));
        let _ = writeln!(out, "fn {tname}.get(I)->{row_rec_name}:(case $0{arms})");
    }
    ctx.fn_arities.insert(format!("{tname}.count"), 0);
    ctx.fn_arities.insert(format!("{tname}.get"), 1);
    ctx.fn_sigs
        .insert(format!("{tname}.count"), (vec![], "I".to_owned()));
    ctx.fn_sigs
        .insert(format!("{tname}.get"), (vec!["I".to_owned()], row_rec_name));
    Ok(out)
}

fn expand_codec(chunk: &[PTok], ctx: &mut SchemaCtx) -> Result<String, Diagnostic> {
    // `!codec Packet(tick:u32 yaw:i16 pitch:i16 flag:u8)`
    let line = chunk[0].line;
    let Some(cname) = chunk.get(1).map(|t| t.text.clone()) else {
        return Err(err_at(line, "'!codec' requires a codec name"));
    };
    let (raw_fields, end_idx) = parse_typed_field_list(chunk, 2, line)?;
    if end_idx != chunk.len() {
        return Err(err_at(line, "unexpected tokens after '!codec'"));
    }
    let mut prims = Vec::with_capacity(raw_fields.len());
    let mut rec_fields = Vec::with_capacity(raw_fields.len());
    let mut total_bytes = 0usize;
    for (fname, fty) in &raw_fields {
        let Some(p) = CodecPrim::parse(fty) else {
            return Err(err_at(
                line,
                format!("unsupported '!codec' field type '{fty}' (expected u8, i8, u16, i16, u32, i32, or i64)"),
            ));
        };
        total_bytes += p.byte_width();
        prims.push((fname.clone(), p));
        rec_fields.push((fname.clone(), "I".to_owned()));
    }

    let mut out = ctx.register_rec(cname.clone(), rec_fields, line)?;
    let _ = writeln!(out, "fn {cname}.size()->I:{total_bytes}");

    // Synthesize total `Proven` encoder: `fn Name.enc(Name)->Y`
    let mut byte_exprs = Vec::with_capacity(total_bytes);
    let single = prims.len() == 1;
    for (fidx, (_, prim)) in prims.iter().enumerate() {
        let f_acc = if single {
            "$0".to_owned()
        } else {
            format!("(.{fidx} $0)")
        };
        let w = prim.byte_width();
        for b_i in 0..w {
            if b_i == 0 {
                byte_exprs.push(format!("(band {f_acc} 255)"));
            } else {
                byte_exprs.push(format!("(band (>>> {f_acc} {}) 255)", b_i * 8));
            }
        }
    }
    let _ = writeln!(
        out,
        "fn {cname}.enc({cname})->Y:(u8_list_to_bytes (list I {}))",
        byte_exprs.join(" ")
    );

    // Synthesize total `Proven` decoder: `fn Name.dec(Y)->O<Name>` using modular `@__bf2p_byte`
    // (1 single basic block regardless of packet byte count — eliminates 2^N match path explosion!)
    let mut offset = 0usize;
    let mut field_decoders = Vec::with_capacity(prims.len());
    for (_, prim) in &prims {
        let w = prim.byte_width();
        let mut word_expr = format!("(@__bf2p_byte $0 {offset})");
        for b_i in 1..w {
            let off = offset + b_i;
            let shifted = format!("(<< (@__bf2p_byte $0 {off}) {})", b_i * 8);
            word_expr = format!("(bor {word_expr} {shifted})");
        }
        if let Some(bits) = prim.is_signed_sub64() {
            let sh = 64 - bits;
            word_expr = format!("(>> (<< {word_expr} {sh}) {sh})");
        }
        field_decoders.push(word_expr);
        offset += w;
    }
    let constructed = if single {
        field_decoders[0].clone()
    } else {
        format!("(tup {})", field_decoders.join(" "))
    };
    let _ = writeln!(
        out,
        "fn {cname}.dec(Y)->O<{cname}>:(if (!= (bytes_len $0) {total_bytes}) (none O<{cname}>) (some O<{cname}> {constructed}))"
    );
    ctx.fn_arities.insert(format!("{cname}.size"), 0);
    ctx.fn_arities.insert(format!("{cname}.enc"), 1);
    ctx.fn_arities.insert(format!("{cname}.dec"), 1);
    ctx.fn_sigs
        .insert(format!("{cname}.size"), (vec![], "I".to_owned()));
    ctx.fn_sigs.insert(
        format!("{cname}.enc"),
        (vec![cname.clone()], "Y".to_owned()),
    );
    ctx.fn_sigs.insert(
        format!("{cname}.dec"),
        (vec!["Y".to_owned()], format!("O<{cname}>")),
    );
    Ok(out)
}

fn expand_fsm(chunk: &[PTok], ctx: &mut SchemaCtx) -> Result<String, Diagnostic> {
    // `!fsm Career [Car Busser Door Regular Stadium] [ (Car 1 -> Busser) (Busser 2 -> Door) ]`
    let line = chunk[0].line;
    let Some(fname) = chunk.get(1).map(|t| t.text.clone()) else {
        return Err(err_at(line, "'!fsm' requires a machine name"));
    };
    if chunk.get(2).is_none_or(|t| t.text != "[") {
        return Err(err_at(line, "expected '[' state list in '!fsm'"));
    }
    let mut i = 3usize;
    let mut states = Vec::new();
    let mut state_ids = BTreeMap::new();
    while i < chunk.len() && chunk[i].text != "]" {
        let sname = chunk[i].text.clone();
        if state_ids.contains_key(&sname) {
            return Err(err_at(
                line,
                format!("duplicate state '{sname}' in '!fsm {fname}'"),
            ));
        }
        let sid = states.len();
        state_ids.insert(sname.clone(), sid);
        states.push(sname);
        i += 1;
    }
    if states.len() < 2 || chunk.get(i).is_none_or(|t| t.text != "]") {
        return Err(err_at(
            line,
            "'!fsm' requires at least 2 states and closing ']'",
        ));
    }
    i += 1;
    if chunk.get(i).is_none_or(|t| t.text != "[") {
        return Err(err_at(line, "expected '[' transition rules in '!fsm'"));
    }
    i += 1;

    let mut arms = Vec::new();
    let mut seen_keys = BTreeSet::new();
    while i < chunk.len() && chunk[i].text != "]" {
        if chunk[i].text != "(" {
            return Err(err_at(
                chunk[i].line,
                "each '!fsm' transition must be '(From EvId -> To)'",
            ));
        }
        let from_s = chunk.get(i + 1).map(|t| t.text.as_str()).unwrap_or("");
        let ev_s = chunk.get(i + 2).map(|t| t.text.as_str()).unwrap_or("");
        let arrow = chunk.get(i + 3).map(|t| t.text.as_str()).unwrap_or("");
        let to_s = chunk.get(i + 4).map(|t| t.text.as_str()).unwrap_or("");
        let close = chunk.get(i + 5).map(|t| t.text.as_str()).unwrap_or("");
        if arrow != "->" || close != ")" {
            return Err(err_at(
                chunk[i].line,
                "expected '(FromState EventInt -> ToState)'",
            ));
        }
        let Some(&from_id) = state_ids.get(from_s) else {
            return Err(err_at(
                chunk[i].line,
                format!("unknown source state '{from_s}'"),
            ));
        };
        let Some(&to_id) = state_ids.get(to_s) else {
            return Err(err_at(
                chunk[i].line,
                format!("unknown target state '{to_s}'"),
            ));
        };
        let ev_id: i64 = crate::compact::parse_compact_i64_literal(ev_s).ok_or_else(|| {
            err_at(
                chunk[i].line,
                format!("event ID '{ev_s}' must be an integer 0..1023"),
            )
        })?;
        if !(0..=1023).contains(&ev_id) {
            return Err(err_at(chunk[i].line, "event ID must be in 0..=1023"));
        }
        let key = (from_id as i64) * 1024 + ev_id;
        if !seen_keys.insert(key) {
            return Err(err_at(
                chunk[i].line,
                "duplicate (state, event) transition in '!fsm'",
            ));
        }
        arms.push((key, to_id));
        i += 6;
    }
    if chunk.get(i).is_none_or(|t| t.text != "]") {
        return Err(err_at(line, "unclosed ']' in '!fsm' transitions"));
    }

    let mut out = String::new();
    for (sid, sname) in states.iter().enumerate() {
        let fn_const = format!("{fname}.{sname}");
        let _ = writeln!(out, "fn {fn_const}()->I:{sid}");
        ctx.fn_arities.insert(fn_const, 0);
    }
    let max_s = states.len() - 1;
    if arms.is_empty() {
        let _ = writeln!(
            out,
            "fn {fname}.step(I I)->(* B I):(tup false (clamp $0 0 {max_s}))"
        );
    } else {
        let mut arm_str = String::new();
        for (k, tid) in arms {
            let _ = write!(arm_str, " ({k} (tup true {tid}))");
        }
        let _ = writeln!(
            out,
            "fn {fname}.step(I I)->(* B I):(let ((cs (clamp $0 0 {max_s})) (ev (clamp $1 0 1023)) (k (w+ (w* cs 1024) ev))) (case k{arm_str} (_ (tup false cs))))"
        );
    }
    ctx.fn_arities.insert(format!("{fname}.step"), 2);
    Ok(out)
}

fn expand_polish_fn(chunk: &[PTok], ctx: &SchemaCtx) -> Result<String, Diagnostic> {
    let line = chunk[0].line;
    let Some(fname) = chunk.get(1).map(|t| t.text.as_str()) else {
        return Err(err_at(line, "'!fn' requires a function name"));
    };
    let mut i = 2usize;
    let mut header = format!("fn {fname}");

    // Optional `[T ...]`
    if chunk.get(i).is_some_and(|t| t.text == "[") {
        let start = i;
        let mut depth = 1usize;
        i += 1;
        while i < chunk.len() && depth > 0 {
            if chunk[i].text == "[" {
                depth += 1;
            } else if chunk[i].text == "]" {
                depth -= 1;
            }
            i += 1;
        }
        header.push(' ');
        append_spaced_tokens(&mut header, &chunk[start..i]);
    }

    // Signature: `(T1 T2) -> Ret` or single digit `0..8`
    let Some(sig_tok) = chunk.get(i) else {
        return Err(err_at(
            line,
            format!("'!fn {fname}' missing parameter signature"),
        ));
    };
    let mut param_tys = Vec::new();
    let mut ret_ty = "U".to_owned();
    if sig_tok.text == "(" {
        let start = i;
        let mut p_cur = i + 1;
        while p_cur < chunk.len() && chunk[p_cur].text != ")" {
            let (pty, next_p) = read_one_type_form(chunk, p_cur)
                .ok_or_else(|| err_at(line, format!("invalid parameter type in '!fn {fname}'")))?;
            param_tys.push(pty);
            p_cur = next_p;
        }
        if chunk.get(p_cur).is_none_or(|t| t.text != ")") {
            return Err(err_at(line, format!("unclosed '(' in '!fn {fname}'")));
        }
        i = p_cur + 1;
        append_spaced_tokens(&mut header, &chunk[start..i]);
        if chunk.get(i).is_some_and(|t| t.text == "->") {
            header.push_str("->");
            i += 1;
            let (ret_s, next_i) = read_one_type_form(chunk, i).ok_or_else(|| {
                err_at(
                    line,
                    format!("'!fn {fname}' missing return type after '->'"),
                )
            })?;
            header.push_str(&ret_s);
            ret_ty = ret_s;
            i = next_i;
        }
    } else {
        let arity = sig_tok.text.parse::<usize>().unwrap_or(0);
        param_tys = vec!["I".to_owned(); arity];
        ret_ty = "I".to_owned();
        header.push(' ');
        header.push_str(&sig_tok.text);
        i += 1;
    }

    let ltypes = LocalTypes {
        params: param_tys,
        ret_ty: Some(ret_ty),
        vars: BTreeMap::new(),
    };

    // Optional `eff [...]`
    if chunk.get(i).is_some_and(|t| t.text == "eff") {
        header.push_str(" eff ");
        i += 1;
        let (eff_s, next_i) = read_one_type_form(chunk, i)
            .ok_or_else(|| err_at(line, "expected '[...]' after 'eff'"))?;
        header.push_str(&eff_s);
        i = next_i;
    }

    // Optional contracts `~ <polish>`, `pre <polish>`, `post <polish>` and optional `:` / `=`
    while let Some(t) = chunk.get(i) {
        match t.text.as_str() {
            "~" | "dec" => {
                i += 1;
                let (pe, next_i) = parse_polish_expr_typed(chunk, i, ctx, &ltypes, Some(fname))?;
                let _ = write!(header, " ~ {}", pe.bfc);
                i = next_i;
            }
            "pre" => {
                i += 1;
                let (pe, next_i) = parse_polish_expr_typed(chunk, i, ctx, &ltypes, Some(fname))?;
                let _ = write!(header, " ? {}", pe.bfc);
                i = next_i;
            }
            "post" => {
                i += 1;
                let (pe, next_i) = parse_polish_expr_typed(chunk, i, ctx, &ltypes, Some(fname))?;
                let _ = write!(header, " ! {}", pe.bfc);
                i = next_i;
            }
            ":" | "=" => {
                i += 1;
                break;
            }
            _ => break,
        }
    }

    let body = parse_polish_block(&chunk[i..], ctx, ltypes, Some(fname), false, line)?;
    Ok(format!("{header}:{body}\n"))
}

fn expand_polish_test(chunk: &[PTok], ctx: &SchemaCtx) -> Result<String, Diagnostic> {
    let line = chunk[0].line;
    let Some(tname) = chunk.get(1).map(|t| t.text.as_str()) else {
        return Err(err_at(line, "'!test' requires a test name"));
    };
    let mut i = 2usize;
    if chunk.get(i).is_some_and(|t| t.text == ":" || t.text == "=") {
        i += 1;
    }
    let body = parse_polish_block(&chunk[i..], ctx, LocalTypes::default(), None, true, line)?;
    Ok(format!("test {tname}:{body}\n"))
}

enum Stmt {
    Bind(String, String),
    Do(String),
    Ret(String),
}

fn parse_polish_block(
    toks: &[PTok],
    ctx: &SchemaCtx,
    mut ltypes: LocalTypes,
    self_fn: Option<&str>,
    is_test: bool,
    line: usize,
) -> Result<String, Diagnostic> {
    if toks.is_empty() {
        return Err(err_at(line, "empty body in '!fn'/'!test'"));
    }
    let mut i = 0usize;
    let mut stmts = Vec::new();
    while i < toks.len() {
        let cur = toks[i].text.as_str();
        if (cur.starts_with('%') || cur.starts_with('#'))
            && cur.len() > 1
            && toks.get(i + 1).is_some_and(|t| t.text == "=")
        {
            let raw_var = cur[1..].to_owned();
            let vname = format!("__p_{raw_var}");
            i += 2;
            let (pe, next_i) = parse_polish_expr_typed(toks, i, ctx, &ltypes, self_fn)?;
            if let Some(ty) = pe.ty {
                ltypes.vars.insert(raw_var, ty);
            } else {
                ltypes.vars.remove(&raw_var);
            }
            stmts.push(Stmt::Bind(vname, pe.bfc));
            i = next_i;
        } else if cur == "req" {
            if !is_test {
                return Err(err_at(
                    toks[i].line,
                    "'req' assertion is only allowed inside '!test'",
                ));
            }
            i += 1;
            let (pe, next_i) = parse_polish_expr_typed(toks, i, ctx, &ltypes, self_fn)?;
            stmts.push(Stmt::Do(format!("(assert {})", pe.bfc)));
            i = next_i;
        } else if cur == "ret" {
            i += 1;
            let (pe, next_i) = parse_polish_expr_typed(toks, i, ctx, &ltypes, self_fn)?;
            stmts.push(Stmt::Ret(pe.bfc));
            i = next_i;
            if i < toks.len() {
                return Err(err_at(
                    toks[i].line,
                    format!("unexpected token '{}' after 'ret' expression", toks[i].text),
                ));
            }
        } else {
            let (pe, next_i) = parse_polish_expr_typed(toks, i, ctx, &ltypes, self_fn)?;
            if next_i == toks.len() && !is_test {
                stmts.push(Stmt::Ret(pe.bfc));
            } else {
                stmts.push(Stmt::Do(pe.bfc));
            }
            i = next_i;
        }
    }

    // Fold statements right-to-left into clean `(let ((...)) (do ...))` without unbalanced parens.
    let mut acc = if is_test {
        "()".to_owned()
    } else {
        match stmts.pop() {
            Some(Stmt::Ret(e) | Stmt::Do(e)) => e,
            Some(Stmt::Bind(_, _)) | None => {
                return Err(err_at(
                    line,
                    "'!fn' body must end with 'ret <expr>' or a value expression",
                ));
            }
        }
    };

    while let Some(st) = stmts.pop() {
        match st {
            Stmt::Bind(v, e) => {
                acc = format!("(let (({v} {e})) {acc})");
            }
            Stmt::Do(e) => {
                acc = if acc == "()" {
                    e
                } else {
                    format!("(do {e} {acc})")
                };
            }
            Stmt::Ret(e) => {
                acc = e;
            }
        }
    }
    Ok(acc)
}

fn infer_callee_ret_ty(
    sym: &str,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Option<String> {
    if let Some(rname) = sym.strip_prefix("mk@") {
        return Some(rname.to_owned());
    }
    let rest = sym.strip_prefix('@')?;
    let callee = rest.split_once('/').map(|(c, _)| c).unwrap_or(rest);
    if callee == "self" || Some(callee) == self_fn {
        return ltypes.ret_ty.clone();
    }
    ctx.fn_sigs.get(callee).map(|(_, r)| r.clone())
}

fn parse_polish_expr_typed(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let Some(t0) = toks.get(start) else {
        let ln = toks.last().map(|t| t.line).unwrap_or(1);
        return Err(err_at(ln, "unexpected end of Polish expression"));
    };
    let line = t0.line;
    let sym = t0.text.as_str();

    // 1. Parenthesized escape hatch: `( ... )` (supports `(mk Rec ...)`, `(getf ...)`, `(upd ...)`, `(case ...)`, etc.)
    if sym == "(" {
        return parse_paren_form_expanded(toks, start, ctx, ltypes, self_fn);
    }

    // 2. Fixed-arity prefix operators (ZERO parentheses!)
    if let Some((op_head, arity)) = polish_operator_arity(sym, ctx, self_fn, line)? {
        let mut i = start + 1;
        let call_ret = infer_callee_ret_ty(sym, ctx, ltypes, self_fn);
        if arity == 0 {
            return Ok((ParsedExpr::plain(format!("({op_head})"), call_ret), i));
        }
        let mut arg_pes = Vec::with_capacity(arity);
        for _ in 0..arity {
            let (pe, next_i) = parse_polish_expr_typed(toks, i, ctx, ltypes, self_fn)?;
            arg_pes.push(pe);
            i = next_i;
        }
        let inferred_ty = if call_ret.is_some() {
            call_ret
        } else if matches!(sym, "?" | "sel" | "if") && arg_pes.len() == 3 {
            arg_pes[1].ty.clone().or_else(|| arg_pes[2].ty.clone())
        } else if sym == "try" && arg_pes.len() == 1 {
            arg_pes[0].ty.as_deref().and_then(unwrap_try_type)
        } else if sym == "copy" && arg_pes.len() == 1 {
            arg_pes[0].ty.clone()
        } else if let Some(digits) = sym.strip_prefix('.') {
            if let Ok(k) = digits.parse::<usize>() {
                arg_pes[0]
                    .ty
                    .as_deref()
                    .and_then(|rn| ctx.recs.get(rn))
                    .and_then(|r| r.fields.get(k))
                    .map(|(_, t)| t.clone())
            } else {
                None
            }
        } else {
            None
        };
        let args_bfc: Vec<&str> = arg_pes.iter().map(|p| p.bfc.as_str()).collect();
        return Ok((
            ParsedExpr::plain(format!("({op_head} {})", args_bfc.join(" ")), inferred_ty),
            i,
        ));
    }

    // 3. Prefix `.Rec.field <expr>` or static-type-directed `.field <expr>` record lens
    if let Some(rest) = sym.strip_prefix('.') {
        if !rest.is_empty() && !rest.chars().all(|c| c.is_ascii_digit()) {
            let (arg_pe, next_i) = parse_polish_expr_typed(toks, start + 1, ctx, ltypes, self_fn)?;
            let (idx, fty) = if let Some((rname, fname)) = rest.split_once('.') {
                ctx.resolve_field_typed(Some(rname), arg_pe.ty.as_deref(), fname, line)?
            } else {
                ctx.resolve_field_typed(None, arg_pe.ty.as_deref(), rest, line)?
            };
            return Ok((
                ParsedExpr::plain(format!("(.{idx} {})", arg_pe.bfc), fty),
                next_i,
            ));
        }
    }

    // 4. Atomic operand (`$0`, `%var`, `#var`, literals, or inline `$0.field` / `%var.field` chains!)
    Ok((expand_atom_token(sym, ctx, ltypes, line)?, start + 1))
}

fn resolve_root_type(root_raw: &str, ltypes: &LocalTypes) -> Option<String> {
    if root_raw == "$ret" || root_raw == "$r" {
        return ltypes.ret_ty.clone();
    }
    if let Some(idx_s) = root_raw.strip_prefix('$') {
        let idx = idx_s.parse::<usize>().ok()?;
        return ltypes.params.get(idx).cloned();
    }
    if (root_raw.starts_with('%') || root_raw.starts_with('#')) && root_raw.len() > 1 {
        return ltypes.vars.get(&root_raw[1..]).cloned();
    }
    ltypes.vars.get(&format!("RAW:{root_raw}")).cloned()
}

fn expand_atom_token(
    sym: &str,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    line: usize,
) -> Result<ParsedExpr, Diagnostic> {
    if sym.starts_with('"') || sym.starts_with("b\"") {
        return Ok(ParsedExpr::plain(sym.to_owned(), None));
    }
    // Check inline dot-projection chain on `%var.f1.f2` or `$0.f1`
    if (sym.starts_with('$') || sym.starts_with('%') || sym.starts_with('#')) && sym.contains('.') {
        let mut parts = sym.split('.');
        let root_raw = parts.next().unwrap();
        let mut cur_ty = resolve_root_type(root_raw, ltypes);
        let mut expr = if root_raw.starts_with('%') || root_raw.starts_with('#') {
            format!("__p_{}", &root_raw[1..])
        } else {
            root_raw.to_owned()
        };
        for seg in parts {
            if seg.chars().all(|c| c.is_ascii_digit()) && !seg.is_empty() {
                let k = seg.parse::<usize>().ok();
                cur_ty = cur_ty
                    .as_deref()
                    .and_then(|rn| ctx.recs.get(rn))
                    .and_then(|r| r.fields.get(k?))
                    .map(|(_, t)| t.clone());
                expr = format!("(.{seg} {expr})");
            } else {
                let (idx, fty) = ctx.resolve_field_typed(None, cur_ty.as_deref(), seg, line)?;
                cur_ty = fty;
                expr = format!("(.{idx} {expr})");
            }
        }
        return Ok(ParsedExpr::plain(expr, cur_ty));
    }
    let root_ty = resolve_root_type(sym, ltypes);
    if (sym.starts_with('%') || sym.starts_with('#')) && sym.len() > 1 {
        return Ok(ParsedExpr::plain(format!("__p_{}", &sym[1..]), root_ty));
    }
    Ok(ParsedExpr::plain(sym.to_owned(), root_ty))
}

fn polish_operator_arity(
    sym: &str,
    ctx: &SchemaCtx,
    self_fn: Option<&str>,
    line: usize,
) -> Result<Option<(String, usize)>, Diagnostic> {
    // Explicit `@callee` or `@callee/N`
    if let Some(rest) = sym.strip_prefix('@') {
        if let Some((callee, arity_str)) = rest.split_once('/') {
            let n: usize = arity_str
                .parse()
                .map_err(|_| err_at(line, format!("invalid explicit call arity in '{sym}'")))?;
            let target = if Some(callee) == self_fn {
                "call_self".to_owned()
            } else {
                format!("@{callee}")
            };
            return Ok(Some((target, n)));
        }
        if rest == "self" {
            if let Some(sf) = self_fn {
                if let Some(&n) = ctx.fn_arities.get(sf) {
                    return Ok(Some(("call_self".to_owned(), n)));
                }
            }
            return Err(err_at(
                line,
                "'@self' requires known enclosing function arity (or '@self/N')",
            ));
        }
        let Some(&n) = ctx.fn_arities.get(rest) else {
            return Err(err_at(
                line,
                format!("unknown function '@{rest}' in Polish call (declare '!fn {rest}', '!use', or write '@{rest}/N')"),
            ));
        };
        let target = if Some(rest) == self_fn {
            "call_self".to_owned()
        } else {
            format!("@{rest}")
        };
        return Ok(Some((target, n)));
    }

    // Record constructor `mk@RecName`
    if let Some(rname) = sym.strip_prefix("mk@") {
        let Some(rec) = ctx.recs.get(rname) else {
            return Err(err_at(line, format!("unknown !rec '{rname}' in '{sym}'")));
        };
        if rec.fields.len() == 1 {
            return Ok(Some(("copy".to_owned(), 1)));
        }
        return Ok(Some(("tup".to_owned(), rec.fields.len())));
    }

    // Numeric projection `.0` .. `.31`
    if let Some(digits) = sym.strip_prefix('.') {
        if !digits.is_empty() && digits.chars().all(|c| c.is_ascii_digit()) {
            return Ok(Some((sym.to_owned(), 1)));
        }
    }

    // Variadic arity-suffixed tuples/sequences: `tup2`..`tup16`, `do2`..`do16`
    if let Some(n_str) = sym.strip_prefix("tup") {
        if !n_str.is_empty() && n_str.chars().all(|c| c.is_ascii_digit()) {
            let n: usize = n_str.parse().unwrap_or(0);
            return Ok(Some(("tup".to_owned(), n)));
        }
    }
    if let Some(n_str) = sym.strip_prefix("do") {
        if !n_str.is_empty() && n_str.chars().all(|c| c.is_ascii_digit()) {
            let n: usize = n_str.parse().unwrap_or(0);
            return Ok(Some(("do".to_owned(), n)));
        }
    }

    let fixed = match sym {
        "clock_now" | "rand_i64" => (sym, 0),
        "!" | "not" => ("!", 1),
        "neg" | "b2i" | "copy" | "ok" | "err" | "some" | "try" | "i64_to_str"
        | "u8_list_to_bytes" | "bi" | "bi_to_str" | "str_len" | "bytes_len" | "str_to_bytes"
        | "bytes_to_str" | "list_len" | "map_len" | "map_keys" | "emit" | "fs_read"
        | "fs_remove" | "untag" => (sym, 1),
        "sadd" => ("@__bf2p_sadd", 2),
        "ssub" => ("@__bf2p_ssub", 2),
        "smul" => ("@__bf2p_smul", 2),
        "+" | "-" | "*" | "/" | "%" | "w+" | "w-" | "w*" | "bi+" | "bi-" | "bi*" | "bi>"
        | "bi<" | "bi==" | "<<" | ">>" | ">>>" | "band" | "bor" | "bxor" | "==" | "!=" | "<"
        | "<=" | ">" | ">=" | "&" | "|" | "mul_shr_q12" | "swar_dot4" | "swar_add4_sat"
        | "lane4" | "byte_at" | "str_concat" | "bytes_concat" | "list_push" | "list_get"
        | "map_get" | "map_del" | "net_call" | "fs_rename" => (sym, 2),
        "?" | "sel" => ("sel", 3),
        "clamp" => ("@__bf2p_clamp", 3),
        "sdiv_or" => ("@__bf2p_sdiv", 3),
        "smod_or" => ("@__bf2p_smod", 3),
        "if" | "mul_shr" | "bits" | "newer" | "get_or" | "str_slice" | "bytes_slice"
        | "list_set" | "map_put" | "fs_write" | "swar_lerp4" | "bytes_rep" | "rescale" => (sym, 3),
        "putbits" | "pack4" => (sym, 4),
        "cas" => ("cas", 5),
        _ => return Ok(None),
    };
    Ok(Some((fixed.0.to_owned(), fixed.1)))
}

fn parse_paren_form_expanded(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let line = toks[start].line;
    let head = toks.get(start + 1).map(|t| t.text.as_str()).unwrap_or("");

    // `(mk RecName e1 e2 ...)`
    if head == "mk" {
        let Some(rname) = toks.get(start + 2).map(|t| t.text.as_str()) else {
            return Err(err_at(line, "'(mk RecName ...)' missing record name"));
        };
        let Some(rec) = ctx.recs.get(rname) else {
            return Err(err_at(
                line,
                format!("unknown !rec '{rname}' in '(mk ...)'"),
            ));
        };
        let mut i = start + 3;
        let mut vals = Vec::new();
        while i < toks.len() && toks[i].text != ")" {
            let (pe, next_i) = parse_paren_child(toks, i, ctx, ltypes, self_fn)?;
            vals.push(pe.bfc);
            i = next_i;
        }
        if toks.get(i).is_none_or(|t| t.text != ")") {
            return Err(err_at(line, "unclosed '(' in '(mk ...)'"));
        }
        if vals.len() != rec.fields.len() {
            return Err(err_at(
                line,
                format!(
                    "'(mk {rname} ...)' expected {} field(s), got {}",
                    rec.fields.len(),
                    vals.len()
                ),
            ));
        }
        let res = if vals.len() == 1 {
            vals.remove(0)
        } else {
            format!("(tup {})", vals.join(" "))
        };
        return Ok((ParsedExpr::plain(res, Some(rname.to_owned())), i + 1));
    }

    // `(getf RecName field expr)`
    if head == "getf" {
        let Some(rname) = toks.get(start + 2).map(|t| t.text.as_str()) else {
            return Err(err_at(
                line,
                "'(getf RecName field expr)' missing record name",
            ));
        };
        let Some(fname) = toks.get(start + 3).map(|t| t.text.as_str()) else {
            return Err(err_at(
                line,
                "'(getf RecName field expr)' missing field name",
            ));
        };
        let (idx, fty) = ctx.resolve_field_typed(Some(rname), None, fname, line)?;
        let (target, next_i) = parse_paren_child(toks, start + 4, ctx, ltypes, self_fn)?;
        if toks.get(next_i).is_none_or(|t| t.text != ")") {
            return Err(err_at(
                line,
                "expected ')' after '(getf RecName field expr)'",
            ));
        }
        return Ok((
            ParsedExpr::plain(format!("(.{idx} {})", target.bfc), fty),
            next_i + 1,
        ));
    }

    // `(upd RecName base_expr field1 val1 ...)` OR type-directed `(upd base_expr field1 val1 ...)`
    // with automatic nested `(upd (upd base ...) ...)` single-tuple fusion!
    if head == "upd" {
        let Some(tok2) = toks.get(start + 2) else {
            return Err(err_at(
                line,
                "'(upd ...)' missing record or receiver expression",
            ));
        };
        let t2 = tok2.text.as_str();
        let is_unqualified_receiver = !ctx.recs.contains_key(t2)
            && (t2.starts_with('$')
                || t2.starts_with('%')
                || t2.starts_with('#')
                || t2.starts_with('@')
                || t2 == "("
                || ltypes.vars.contains_key(&format!("RAW:{t2}")));

        let (rname, base_pe, mut i) = if is_unqualified_receiver {
            let (b_pe, next_i) = parse_paren_child(toks, start + 2, ctx, ltypes, self_fn)?;
            let inferred = b_pe
                .ty
                .as_deref()
                .filter(|rn| ctx.recs.contains_key(*rn))
                .ok_or_else(|| {
                    err_at(
                        line,
                        "cannot infer !rec type for receiver in '(upd base field val ...)'; annotate !rec type or write '(upd RecName base ...)'",
                    )
                })?
                .to_owned();
            (inferred, b_pe, next_i)
        } else {
            if !ctx.recs.contains_key(t2) {
                return Err(err_at(line, format!("unknown !rec '{t2}' in '(upd ...)'")));
            }
            let (b_pe, next_i) = parse_paren_child(toks, start + 3, ctx, ltypes, self_fn)?;
            (t2.to_owned(), b_pe, next_i)
        };

        let rec = &ctx.recs[&rname];
        let mut updates: BTreeMap<usize, String> = BTreeMap::new();
        while i < toks.len() && toks[i].text != ")" {
            let fname = toks[i].text.as_str();
            let f_line = toks[i].line;
            let (idx, _) = ctx.resolve_field_typed(Some(&rname), None, fname, f_line)?;
            if updates.contains_key(&idx) {
                return Err(err_at(
                    f_line,
                    format!("duplicate updated field '{fname}' in '(upd {rname} ...)'"),
                ));
            }
            let (v_pe, next_i) = parse_paren_child(toks, i + 1, ctx, ltypes, self_fn)?;
            updates.insert(idx, v_pe.bfc);
            i = next_i;
        }
        if toks.get(i).is_none_or(|t| t.text != ")") {
            return Err(err_at(line, "unclosed '(' in '(upd ...)'"));
        }
        if updates.is_empty() {
            return Err(err_at(
                line,
                "'(upd [RecName] base field val ...)' requires at least one field update",
            ));
        }

        // Fuse nested `(upd (upd base f1 v1) f2 v2)` on disjoint fields into one O(1) tuple repack!
        let (effective_base, merged_updates) = match base_pe.upd_chain {
            Some(mut inner_uc)
                if inner_uc.rec_name == rname
                    && !updates.keys().any(|k| inner_uc.updates.contains_key(k)) =>
            {
                inner_uc.updates.extend(updates);
                (inner_uc.base_bfc, inner_uc.updates)
            }
            _ => (base_pe.bfc, updates),
        };

        if rec.fields.len() == 1 {
            let v = merged_updates.get(&0).cloned().unwrap();
            let out_bfc = format!("(let ((__rb {effective_base})) {v})");
            return Ok((
                ParsedExpr {
                    bfc: out_bfc,
                    ty: Some(rname.clone()),
                    upd_chain: Some(UpdChain {
                        rec_name: rname,
                        base_bfc: effective_base,
                        updates: merged_updates,
                    }),
                },
                i + 1,
            ));
        }

        let mut slots = Vec::with_capacity(rec.fields.len());
        for f_i in 0..rec.fields.len() {
            if let Some(v) = merged_updates.get(&f_i) {
                slots.push(v.clone());
            } else {
                slots.push(format!("(.{f_i} __rb)"));
            }
        }
        let out_bfc = format!("(let ((__rb {effective_base})) (tup {}))", slots.join(" "));
        return Ok((
            ParsedExpr {
                bfc: out_bfc,
                ty: Some(rname.clone()),
                upd_chain: Some(UpdChain {
                    rec_name: rname,
                    base_bfc: effective_base,
                    updates: merged_updates,
                }),
            },
            i + 1,
        ));
    }

    // If `( ... )` wraps a single fixed-arity Polish expression (e.g. `(? == %a2 0 2400 900)`
    // or `(sdiv_or (smul %p %b) 10000 0)`), parse it via `parse_polish_expr_typed` so nested Polish
    // grouping works seamlessly AND modular `@__bf2p_*` arithmetic helpers are used!
    let sexpr_only = matches!(
        head,
        "case"
            | "match"
            | "cata"
            | "let"
            | "do"
            | "tup"
            | "list"
            | "list_of"
            | "list_new"
            | "map_new"
            | "txn"
            | "txn_result"
            | "txn_reason"
            | "field"
            | "field_offset"
            | "putfield"
            | "some"
            | "none"
            | "ok"
            | "err"
            | "assert"
            | "range"
            | "map"
            | "filter"
            | "fold"
            | "foldi"
            | "tabulate"
            | "scan"
            | "|>"
    );
    if !sexpr_only && !head.is_empty() && head != ")" {
        if let Ok((p_pe, end_p)) = parse_polish_expr_typed(toks, start + 1, ctx, ltypes, self_fn) {
            if toks.get(end_p).is_some_and(|t| t.text == ")") {
                return Ok((p_pe, end_p + 1));
            }
        }
    }

    // Standard S-expression `(let ((x e1) ...) body)` with local `!rec` type propagation
    if head == "let" && toks.get(start + 2).is_some_and(|t| t.text == "(") {
        let mut sub_ltypes = ltypes.clone();
        let mut bi = start + 3;
        let mut bind_strs = Vec::new();
        while bi < toks.len() && toks[bi].text != ")" {
            if toks[bi].text == "(" {
                if let Some(bname) = toks.get(bi + 1).map(|t| t.text.clone()) {
                    let (val_pe, next_bi) =
                        parse_sexpr_item(toks, bi + 2, ctx, &sub_ltypes, self_fn)?;
                    if toks.get(next_bi).is_some_and(|t| t.text == ")") {
                        if let Some(ty) = val_pe.ty {
                            sub_ltypes.vars.insert(format!("RAW:{bname}"), ty);
                        }
                        bind_strs.push(format!("({bname} {})", val_pe.bfc));
                        bi = next_bi + 1;
                        continue;
                    }
                }
            }
            break;
        }
        if toks.get(bi).is_some_and(|t| t.text == ")") {
            let mut body_items = Vec::new();
            let mut cur_i = bi + 1;
            let mut last_ty = None;
            while cur_i < toks.len() && toks[cur_i].text != ")" {
                let (b_pe, next_ci) = parse_sexpr_item(toks, cur_i, ctx, &sub_ltypes, self_fn)?;
                last_ty = b_pe.ty;
                body_items.push(b_pe.bfc);
                cur_i = next_ci;
            }
            if !body_items.is_empty() && toks.get(cur_i).is_some_and(|t| t.text == ")") {
                return Ok((
                    ParsedExpr::plain(
                        format!("(let ({}) {})", bind_strs.join(" "), body_items.join(" ")),
                        last_ty,
                    ),
                    cur_i + 1,
                ));
            }
        }
    }

    // Standard S-expression `(head arg1 arg2 ...)` — each child is a single S-expr item
    let mut i = start + 1;
    let mut items = Vec::new();
    let mut item_tys = Vec::new();
    while i < toks.len() && toks[i].text != ")" {
        let (child, next_i) = parse_sexpr_item(toks, i, ctx, ltypes, self_fn)?;
        item_tys.push(child.ty);
        items.push(child.bfc);
        i = next_i;
    }
    if toks.get(i).is_none_or(|t| t.text != ")") {
        return Err(err_at(line, "unclosed '('"));
    }
    let sexpr_ty = if let Some(first_head) = items.first().map(String::as_str) {
        if first_head.starts_with('@') {
            infer_callee_ret_ty(first_head, ctx, ltypes, self_fn)
        } else if first_head == "if" && item_tys.len() == 4 {
            item_tys[2].clone().or_else(|| item_tys[3].clone())
        } else if first_head == "do" {
            item_tys.last().cloned().flatten()
        } else {
            None
        }
    } else {
        None
    };
    Ok((
        ParsedExpr::plain(format!("({})", items.join(" ")), sexpr_ty),
        i + 1,
    ))
}

fn parse_paren_child(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    parse_sexpr_item(toks, start, ctx, ltypes, self_fn)
}

fn parse_sexpr_item(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let Some(t0) = toks.get(start) else {
        let ln = toks.last().map(|t| t.line).unwrap_or(1);
        return Err(err_at(ln, "unexpected end inside '(...)'"));
    };
    match t0.text.as_str() {
        "(" => parse_paren_form_expanded(toks, start, ctx, ltypes, self_fn),
        "[" => {
            let mut i = start + 1;
            let mut items = Vec::new();
            while i < toks.len() && toks[i].text != "]" {
                let (c, next_i) = parse_sexpr_item(toks, i, ctx, ltypes, self_fn)?;
                items.push(c.bfc);
                i = next_i;
            }
            if toks.get(i).is_none_or(|t| t.text != "]") {
                return Err(err_at(t0.line, "unclosed '['"));
            }
            Ok((
                ParsedExpr::plain(format!("[{}]", items.join(" ")), None),
                i + 1,
            ))
        }
        sym => {
            let mut pe = expand_atom_token(sym, ctx, ltypes, t0.line)?;
            if sym.ends_with('?') && sym.len() > 1 {
                pe.ty = pe.ty.as_deref().and_then(unwrap_try_type);
            }
            Ok((pe, start + 1))
        }
    }
}

/// Imports `!rec`, `!tbl` (`NameRow`), `!codec`, `!tag`, and `!fn` type signatures from an external `.bfp` source
/// so static-type-directed dot-field lenses, `upd` updates, and imported `!rec` type annotations work across `!use`.
fn import_schema_layouts(
    dep_src: &str,
    local_type_names: &BTreeSet<String>,
    imported_type_defs: &mut String,
    ctx: &mut SchemaCtx,
) -> Result<(), Diagnostic> {
    let toks = lex_bf2p(dep_src)?;
    if toks.is_empty() {
        return Ok(());
    }
    let mut chunks: Vec<&[PTok]> = Vec::new();
    let mut cur_start = 0usize;
    for idx in 1..toks.len() {
        if is_top_directive(&toks[idx]) {
            chunks.push(&toks[cur_start..idx]);
            cur_start = idx;
        }
    }
    chunks.push(&toks[cur_start..]);
    for chunk in chunks {
        if chunk.is_empty() {
            continue;
        }
        match chunk[0].text.as_str() {
            "!tag" => {
                if let Some(tname) = chunk.get(1).map(|t| t.text.clone()) {
                    if !ctx.tags.contains_key(&tname) && !local_type_names.contains(&tname) {
                        if let Ok(td) = expand_tag(chunk, ctx) {
                            imported_type_defs.push_str(&td);
                        }
                    }
                }
            }
            "!rec" => {
                if let Some(rname) = chunk.get(1).map(|t| t.text.clone()) {
                    if !ctx.recs.contains_key(&rname) {
                        if let Ok(td) = expand_rec(chunk, ctx) {
                            if !local_type_names.contains(&rname) {
                                imported_type_defs.push_str(&td);
                            }
                        }
                    }
                }
            }
            "!tbl" => {
                if let Some(tname) = chunk.get(1).map(|t| t.text.clone()) {
                    let row_name = format!("{tname}Row");
                    if !ctx.recs.contains_key(&row_name) {
                        if let Ok(expanded) = expand_tbl(chunk, ctx) {
                            if !local_type_names.contains(&row_name) {
                                if let Some(first_line) = expanded.lines().next() {
                                    if first_line.starts_with("type ") {
                                        imported_type_defs.push_str(first_line);
                                        imported_type_defs.push('\n');
                                    }
                                }
                            }
                        }
                    }
                }
            }
            "!codec" => {
                if let Some(cname) = chunk.get(1).map(|t| t.text.clone()) {
                    if !ctx.recs.contains_key(&cname) {
                        if let Ok(expanded) = expand_codec(chunk, ctx) {
                            if !local_type_names.contains(&cname) {
                                if let Some(first_line) = expanded.lines().next() {
                                    if first_line.starts_with("type ") {
                                        imported_type_defs.push_str(first_line);
                                        imported_type_defs.push('\n');
                                    }
                                }
                            }
                        }
                    }
                }
            }
            "!bitstruct" => {
                if let Some(bname) = chunk.get(1).map(|t| t.text.clone()) {
                    if !local_type_names.contains(&bname) {
                        if let Ok(bd) = expand_passthrough_decl("bitstruct", &chunk[1..]) {
                            imported_type_defs.push_str(&bd);
                        }
                    }
                }
            }
            "!fn" => {
                if let Some((fname, param_tys, ret_ty)) = prescan_fn_sig(chunk) {
                    ctx.fn_sigs.entry(fname).or_insert((param_tys, ret_ty));
                }
            }
            _ => {}
        }
    }
    Ok(())
}

/// Computes an 8-hex-char SHA-256 prefix for bounded `--ai-brief` digests.
pub fn sha256_prefix8(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    format!(
        "{:02x}{:02x}{:02x}{:02x}",
        digest[0], digest[1], digest[2], digest[3]
    )
}
