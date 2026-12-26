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

/// Does a line start with a directive of the prefix form? What stands in a text or a comment starts no line. A `.bfc` file has no
/// such line, and its places stay as they are.
pub fn needs_bf2p(src: &str) -> bool {
    let bytes = src.as_bytes();
    let (mut pos, mut line_start) = (0, true);
    while let Some(&b) = bytes.get(pos) {
        if b == b'!' && line_start && is_directive(&src[pos..]) {
            return true;
        }
        line_start = b == b'\n' || line_start && is_blank(b);
        pos = match b {
            b';' => pos + src[pos..].find('\n').unwrap_or(src.len() - pos),
            b'"' => behind_text(src, pos),
            _ => pos + 1,
        };
    }
    false
}

fn is_directive(line: &str) -> bool {
    let word = line.split(|c| u8::try_from(c).is_ok_and(is_blank)).next();
    let word = word.unwrap_or("");
    word.starts_with("!bf2p")
        || matches!(
            word,
            "!use"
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
        )
}

/// The place behind the text that opens at `pos`, or the end.
fn behind_text(src: &str, pos: usize) -> usize {
    if src[pos..].starts_with("\"\"\"") {
        let end = src[pos + 3..].find("\"\"\"");
        return end.map_or(src.len(), |n| pos + n + 6);
    }
    let mut escaped = false;
    let end = src[pos + 1..].find(|c| {
        let closes = c == '"' && !escaped;
        escaped = c == '\\' && !escaped;
        closes
    });
    end.map_or(src.len(), |n| pos + n + 2)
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
                    if h.is_empty() {
                        return Err(err_at(t.line, "expected a program id after '#'"));
                    }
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
                    return Err(err_at(line, "unclosed '(' in '!use'"));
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
    /// Directly behind a `)`, as the `?` of `(@f x)?` is.
    after_paren: bool,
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
                    '0' => out.push('\0'),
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

fn is_blank(b: u8) -> bool {
    matches!(b, b' ' | b'\t' | b'\r' | b'\n')
}

/// A row of a table or a transition of a machine behind `;`. Gives the word it starts with.
fn row_in_comment<'a>(directive: &str, comment: &'a str) -> Option<&'a str> {
    let words = |text: &'a str| {
        text.split([' ', '\t', '\r', '\n'])
            .filter(|w| !w.is_empty())
    };
    let is_number = |w: &str| crate::compact::parse_compact_i64_literal(w).is_some();
    let text = comment.trim_start_matches(';');
    let first = words(text).next()?;
    let is_row = match directive {
        "!tbl" => {
            let is_cell = |w: &str| {
                is_number(w)
                    || w.starts_with('"')
                    || w.starts_with("b\"")
                    || w == "true"
                    || w == "false"
            };
            (is_number(first) || first == "_") && words(text).nth(1).is_some_and(is_cell)
        }
        "!fsm" => {
            let event = text
                .split_once("->")
                .and_then(|(from, _)| words(from).next_back());
            first.starts_with('(') && event.is_some_and(is_number)
        }
        _ => false,
    };
    is_row.then_some(first)
}

/// The line of the first carriage return that no line feed follows. It ends no line: behind `;` all that follows it would be a part of
/// the comment.
fn lone_return(src: &str) -> Option<usize> {
    let bytes = src.as_bytes();
    let lone = |&at: &usize| bytes[at] == b'\r' && bytes.get(at + 1) != Some(&b'\n');
    let at = (0..bytes.len()).find(lone)?;
    Some(1 + src[..at].matches('\n').count())
}

fn lex_bf2p(src: &str) -> Result<Vec<PTok>, Diagnostic> {
    if let Some(line) = lone_return(src) {
        return Err(err_at(
            line,
            "a carriage return alone ends no line: write a line feed, or '\\r' inside a text",
        ));
    }
    let bytes = src.as_bytes();
    let mut pos = 0usize;
    let mut line = 1usize;
    let mut line_has_tok = false;
    let mut out = Vec::new();
    let mut directive = "";

    while pos < bytes.len() {
        let b = bytes[pos];
        if b == b'\n' {
            pos += 1;
            line += 1;
            line_has_tok = false;
            continue;
        }
        if is_blank(b) {
            pos += 1;
            continue;
        }
        if b == b';' {
            let start = pos;
            while pos < bytes.len() && bytes[pos] != b'\n' {
                pos += 1;
            }
            if line_has_tok {
                let comment = &src[start..pos];
                let word = crate::compact::code_in_comment(comment)
                    .or_else(|| row_in_comment(directive, comment));
                if let Some(word) = word {
                    return Err(err_at(
                        line,
                        format!("'{word}' behind ';' is a comment: put it on a line of its own"),
                    ));
                }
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
                    after_paren: false,
                });
                pos += 2;
                continue;
            }
            out.push(PTok {
                text: (b as char).to_string(),
                line,
                at_line_start,
                after_paren: false,
            });
            pos += 1;
            continue;
        }
        if b == b'-' && pos + 1 < bytes.len() && bytes[pos + 1] == b'>' {
            out.push(PTok {
                text: "->".to_owned(),
                line,
                at_line_start,
                after_paren: false,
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
                after_paren: false,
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
                after_paren: false,
            });
            continue;
        }
        if b == b'"' {
            let (start, start_line) = (pos, line);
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
                line: start_line,
                at_line_start,
                after_paren: false,
            });
            continue;
        }

        let start = pos;
        while pos < bytes.len() {
            let c = bytes[pos];
            if is_blank(c) || matches!(c, b'(' | b')' | b'[' | b']' | b'{' | b'}' | b'"' | b';') {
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
        let tok = PTok {
            text: src[start..pos].to_owned(),
            line,
            at_line_start,
            after_paren: start > 0 && bytes[start - 1] == b')',
        };
        if is_top_directive(&tok) {
            directive = &src[start..pos];
        }
        out.push(tok);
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
    /// What a name stands for that `!tag` or `!type` gives to a type.
    tags: BTreeMap<String, String>,
    /// The variants of each `!adt` and what they carry. `_` stands for the type itself, or for anything if it has type parameters.
    adts: BTreeMap<String, Vec<(String, String)>>,
    fn_arities: BTreeMap<String, usize>,
    fn_sigs: BTreeMap<String, (Vec<String>, String)>,
    imported_nodes: BTreeMap<NodeId, Node>,
    imported_aliases: BTreeMap<String, NodeId>,
    /// The module an imported name comes from, and whether its `!use` names it.
    imports: BTreeMap<String, (String, bool)>,
    /// Names that two `!use ... *` bring in for different functions, with the first of the two modules.
    unclear: BTreeMap<String, String>,
    /// A declaration has a mistake that hides names. A name that isn't known elsewhere may be one of them.
    unread: bool,
}

/// The types of the names in a function, as far as they are known. A name that is bound again gets its new type or none.
#[derive(Clone, Default)]
struct LocalTypes {
    params: Vec<String>,
    ret_ty: Option<String>,
    vars: BTreeMap<String, String>,
    /// The type parameters of a generic function. They hide types of the same name.
    tparams: Vec<String>,
}

impl LocalTypes {
    fn bind(&mut self, name: String, ty: Option<String>) {
        self.vars.insert(name, ty.unwrap_or_else(|| "_".to_owned()));
    }
}

#[derive(Clone, Debug)]
struct UpdChain {
    rec_name: String,
    base_bfc: String,
    updates: Vec<Update>,
}

/// A new value for a part of a record. The updates of a chain stand in the order in which they are written.
#[derive(Clone, Debug)]
struct Update {
    place: usize,
    value: String,
    /// It calls or does something.
    busy: bool,
}

/// An expression in `.bfc`. Its type is a text such as `P`, `[P]` or `(+ () P)`: `None` if it isn't known, with `_` for a
/// part that isn't known. A number, a text and what only computes them have the type `-`, which has no parts.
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

fn err_field(line: usize, message: String) -> Diagnostic {
    Diagnostic::error("E_TYPE_FIELD_UNKNOWN", format!("line {line}: {message}"))
}

/// `.0` reads the first part of a value.
fn is_place(name: &str) -> bool {
    !name.is_empty() && name.bytes().all(|b| b.is_ascii_digit())
}

/// A place or a number of values, as far as an `I` can hold it.
fn whole(digits: &str) -> Option<usize> {
    let n = digits.parse::<i64>().ok().filter(|_| is_place(digits))?;
    usize::try_from(n).ok()
}

/// The items of a type's text, which blanks or commas separate.
fn type_items(text: &str) -> Vec<&str> {
    let mut items = Vec::new();
    let (mut depth, mut start) = (0usize, 0usize);
    for (i, c) in text.char_indices() {
        match c {
            '(' | '[' | '{' | '<' => depth += 1,
            ')' | ']' | '}' | '>' => depth = depth.saturating_sub(1),
            ' ' | ',' if depth == 0 => {
                items.push(&text[start..i]);
                start = i + 1;
            }
            _ => {}
        }
    }
    items.push(&text[start..]);
    items.retain(|item| !item.is_empty());
    items
}

/// The type parameters `names` in a type are types that nobody knows here.
fn hide_params(ty: &str, names: &[String]) -> String {
    let mut out = String::new();
    for part in ty.split_inclusive(ends_word) {
        let word = part.trim_end_matches(ends_word);
        let is_param = word.starts_with('\'') || names.iter().any(|n| n == word);
        out.push_str(if is_param { "_" } else { word });
        out.push_str(&part[word.len()..]);
    }
    out
}

fn list_type(element: Option<String>) -> Option<String> {
    Some(format!("[{}]", element.as_deref().unwrap_or("_")))
}

fn option_type(value: Option<String>) -> Option<String> {
    Some(format!("(+ () {})", value.as_deref().unwrap_or("_")))
}

impl SchemaCtx {
    /// The mistake `d` about a name that isn't known. With `?` in front of its code it is told only if there is no other mistake:
    /// it may follow from the one in a declaration.
    fn unknown(&self, mut d: Diagnostic) -> Diagnostic {
        if self.unread {
            d.code.insert(0, '?');
        }
        d
    }

    /// Notes what `type NAME = ...` or `adt NAME = ...` stands for if it has no type parameters. Gives the types it is made of.
    fn add_type(&mut self, kind: &str, decl: &[PTok]) -> Vec<String> {
        let before = decl.iter().take_while(|t| t.text != "=");
        let mut before = before.map(|t| t.text.clone());
        let Some(name) = before.next() else {
            return Vec::new();
        };
        let mut hidden: Vec<String> = before.collect();
        let mut i = hidden.len() + 2;
        let mut parts = Vec::new();
        if kind == "type" {
            parts.extend(read_one_type_form(decl, i).map(|(ty, _)| hide_params(&ty, &hidden)));
            if hidden.is_empty() && !parts.is_empty() {
                self.tags.insert(name, parts[0].clone());
            }
        } else if kind == "adt" {
            let generic = !hidden.is_empty() || decl.iter().any(|t| t.text.starts_with('\''));
            // What a part of its own type stands for depends on where the value is taken apart.
            hidden.push(name.clone());
            let mut variants = Vec::new();
            while let Some(variant) = decl.get(i) {
                i += 1;
                if variant.text == "|" {
                    continue;
                }
                let mut carried = Vec::new();
                if decl.get(i).is_some_and(|t| t.text == "(") {
                    let end = behind_bracket(decl, i);
                    i += 1;
                    while let Some((ty, next_i)) =
                        read_one_type_form(decl, i).filter(|_| i + 1 < end)
                    {
                        carried.push(hide_params(&ty, &hidden));
                        i = next_i;
                    }
                    i = end;
                }
                let payload = match carried.as_slice() {
                    [] => "()".to_owned(),
                    [one] => one.clone(),
                    several => format!("(* {})", several.join(" ")),
                };
                parts.push(payload.clone());
                let known = if generic { "_".to_owned() } else { payload };
                variants.push((variant.text.clone(), known));
            }
            self.adts.insert(name, variants);
        }
        parts
    }

    fn add_fns(&mut self, chunk: &[PTok]) {
        for (name, params, ret) in signatures(chunk) {
            self.fn_arities.insert(name.clone(), params.len());
            self.fn_sigs.insert(name, (params, ret));
        }
    }

    /// The type that a tag or another name stands for. A record is itself, also where `type` declares it once more.
    fn base<'a>(&'a self, mut ty: &'a str) -> &'a str {
        for _ in 0..self.tags.len() {
            match self.tags.get(ty) {
                Some(next) if !self.recs.contains_key(ty) => ty = next,
                _ => break,
            }
        }
        ty
    }

    /// What a type is made of: `*` for a tuple, `+` for a choice, `[` for a list and `{` for a map, with its parts.
    fn shape(&self, ty: &str) -> Option<(char, Vec<String>)> {
        let mut ty = self.base(ty);
        for _ in 0..self.recs.len() {
            let Some(rec) = self.recs.get(ty) else { break };
            if rec.fields.len() > 1 {
                return Some(('*', rec.fields.iter().map(|(_, t)| t.clone()).collect()));
            }
            ty = self.base(&rec.fields[0].1);
        }
        if let Some(variants) = self.adts.get(ty) {
            return Some(('+', variants.iter().map(|(_, t)| t.clone()).collect()));
        }
        let open = ty.find(['(', '[', '{', '<'])?;
        let mut items = type_items(ty.get(open + 1..ty.len() - 1)?);
        let head = match &ty[open..=open] {
            "(" if items.is_empty() => return None,
            "(" => items.remove(0),
            "<" => &ty[..open],
            bracket => bracket,
        };
        let kind = match head {
            "*" | "tuple" | "P" => '*',
            "+" | "sum" | "S" | "R" | "Res" => '+',
            "O" | "Opt" => {
                items.insert(0, "()");
                '+'
            }
            "[" | "list" | "L" => '[',
            "{" | "map" | "M" => '{',
            _ => return None,
        };
        Some((kind, items.into_iter().map(str::to_owned).collect()))
    }

    /// The type of one part of a value. What isn't known of a value isn't known of its parts.
    fn part(&self, ty: Option<&str>, kind: char, place: usize) -> Option<String> {
        let ty = self.base(ty?);
        if ty.starts_with('?') {
            return Some(ty.to_owned());
        }
        let (found, mut parts) = self.shape(ty)?;
        let known = found == kind && place < parts.len();
        known.then(|| parts.swap_remove(place)).filter(|t| t != "_")
    }

    /// The type of what `get_or` finds in a list or a map.
    fn element(&self, ty: Option<&str>) -> Option<String> {
        self.part(ty, '[', 0).or_else(|| self.part(ty, '{', 1))
    }

    /// The names in a type that say how its fields are read.
    fn named<'a>(&'a self, ty: &'a str) -> Vec<&'a str> {
        let words = type_words(ty).map(|w| self.base(w));
        let says = |w: &&str| {
            *w == "_"
                || w.contains(['?', '(', '[', '{', '<'])
                || self.recs.contains_key(*w)
                || self.adts.contains_key(*w)
        };
        words.filter(says).collect()
    }

    /// The type of a value that comes from one of two places. `(tup 1 2)` can be any record with two numbers. If the two
    /// places name different types, the names of the fields aren't known.
    fn join(&self, a: Option<String>, b: Option<String>) -> Option<String> {
        let (a, b) = (a?, b?);
        let (in_a, in_b) = (self.named(&a), self.named(&b));
        if in_a.is_empty() {
            Some(b)
        } else if in_b.is_empty() || in_a == in_b {
            Some(a)
        } else {
            None
        }
    }

    /// The `!adt` that has the variant `name`, if there is one, and the place of the variant.
    fn variant(&self, name: &str) -> Option<(&str, usize)> {
        let (adt, name) = name
            .split_once("::")
            .map_or((None, name), |(a, n)| (Some(a), n));
        let mut found = self.adts.iter().filter_map(|(a, variants)| {
            let place = variants.iter().position(|(v, _)| v == name)?;
            adt.is_none_or(|adt| adt == a)
                .then_some((a.as_str(), place))
        });
        found.next().filter(|_| found.next().is_none())
    }

    /// The place of a field in a record.
    fn field_place(&self, rec: &str, field: &str, line: usize) -> Result<usize, Diagnostic> {
        let Some(known) = self.recs.get(rec) else {
            return Err(self.unknown(err_at(line, format!("unknown !rec '{rec}'"))));
        };
        let place = known.fields.iter().position(|(f, _)| f == field);
        place.ok_or_else(|| {
            let message = format!("unknown field '.{field}' on !rec '{rec}'");
            self.unknown(err_field(line, message))
        })
    }

    /// The operator that reads the field `name` of a value of type `ty`, and the type of the field. `name` is a place such as `0`,
    /// a field, or a field behind its record as in `P.x`. A record with one field is that field, so nothing has to be read.
    fn field(
        &self,
        name: &str,
        ty: Option<&str>,
        line: usize,
    ) -> Result<(Option<String>, Option<String>), Diagnostic> {
        if is_place(name) {
            let part = whole(name).and_then(|place| self.part(ty, '*', place));
            return Ok((Some(format!(".{name}")), part));
        }
        match name.split_once('.') {
            Some((rec, field)) => self.record_field(rec, field, line),
            None => {
                let rec = self.record_of(ty, name, line);
                self.record_field(rec.map_err(|d| self.unknown(d))?, name, line)
            }
        }
    }

    fn record_field(
        &self,
        rec: &str,
        field: &str,
        line: usize,
    ) -> Result<(Option<String>, Option<String>), Diagnostic> {
        let place = self.field_place(rec, field, line)?;
        let fields = &self.recs[rec].fields;
        let read = (fields.len() > 1).then(|| format!(".{place}"));
        Ok((read, Some(fields[place].1.clone())))
    }

    /// Why nothing says what the fields of a value are called, if its type is `?P`, or `?@f` if the function `f` gives it.
    fn unnamed(&self, ty: &str, instead: &str, line: usize) -> Option<Diagnostic> {
        let unknown = ty.strip_prefix('?')?;
        let from = unknown.strip_prefix('@').and_then(|f| self.imports.get(f));
        let Some((module, _)) = from else {
            return Some(err_at(
                line,
                format!("the fields of type '{unknown}' aren't known here: '!use' the module that defines it as well"),
            ));
        };
        let source = module.strip_suffix(".bf").unwrap_or(module);
        let message = format!("the fields of what '{unknown}' gives have no names here: the source '{source}.bfp' isn't beside '{module}'. Put it there, or write {instead} with a record of this program");
        Some(err_field(line, message))
    }

    /// The record that a value of type `ty` is, for reading `field`.
    fn record_of<'a>(
        &'a self,
        ty: Option<&'a str>,
        field: &str,
        line: usize,
    ) -> Result<&'a str, Diagnostic> {
        if let Some(ty) = ty.map(|t| self.base(t)) {
            if self.recs.contains_key(ty) {
                return Ok(ty);
            }
            if let Some(why) = self.unnamed(ty, &format!("(getf RECORD {field} VALUE)"), line) {
                return Err(why);
            }
            let value = if ty.contains(['-', '_', '?']) {
                "this value".to_owned()
            } else {
                format!("a value of type '{ty}'")
            };
            return Err(err_field(line, format!("{value} has no field '.{field}'")));
        }
        let has = |r: &&String| self.recs[*r].fields.iter().any(|(f, _)| f == field);
        let mut recs = self.recs.keys().filter(has);
        let rec = match (recs.next(), recs.next()) {
            (None, _) => return Err(err_at(line, format!("unknown !rec field '.{field}'"))),
            (Some(rec), None) => rec,
            _ => "RECORD",
        };
        Err(err_field(
            line,
            format!("the type of this value isn't known here: write (getf {rec} {field} VALUE)"),
        ))
    }
}

/// The source beside a module that a program imports. The names of its types and fields are read there.
pub enum Beside {
    /// `uses`: the program ids of the modules that it imports itself.
    Source {
        text: String,
        uses: BTreeSet<String>,
    },
    /// Why it can't give them: it isn't what the module was built from.
    Unusable(String),
}

impl Beside {
    /// The source `text`, which finds the modules that it imports in `modules`.
    pub fn source(text: String, modules: &BTreeMap<String, Module>) -> Self {
        let uses = extract_use_directives(&text).unwrap_or_default();
        let uses = uses.iter().filter_map(|u| modules.get(&u.path));
        let uses = uses.map(Module::program_id).collect();
        Self::Source { text, uses }
    }
}

/// What the strict front end reads of a source with directives.
pub struct Bf2pExpanded {
    /// A header, and what a source needs before its own declarations.
    pub before: String,
    /// Its declarations in `.bfc`. None: it holds them itself, and its directives are only imports.
    pub generated: Option<Generated>,
    pub imported_nodes: Vec<Node>,
    pub imported_aliases: BTreeMap<String, NodeId>,
}

/// Generated `.bfc`, and where it comes from: the first line of each declaration in `text`, and its line in the source.
#[derive(Default)]
pub struct Generated {
    pub text: String,
    places: Vec<(usize, usize)>,
}

impl Generated {
    fn push(&mut self, code: &str, line: usize) {
        let above = self.text.matches('\n').count();
        self.places.push((above + 1, line));
        self.text.push_str(code);
    }

    /// An error at a place in the text, told at the declaration in the source.
    pub fn in_source(&self, mut error: Diagnostic) -> Diagnostic {
        let told = error.message.strip_prefix("line ").and_then(|m| {
            let (line, rest) = m.split_once(", col ")?;
            let (_, what) = rest.split_once(": ")?;
            let line: usize = line.parse().ok()?;
            let above = self.places.iter().take_while(|(first, _)| *first <= line);
            let (_, line) = above.last()?;
            Some(format!("line {line}: in this declaration: {what}"))
        });
        if let Some(message) = told {
            error.message = message;
            error.details.clear();
        }
        error
    }
}

const PRELUDE_HELPERS: &str = concat!(
    "fn __bf2p_sadd 2:(sadd $0 $1)\n",
    "fn __bf2p_ssub 2:(ssub $0 $1)\n",
    "fn __bf2p_smul 2:(smul $0 $1)\n",
    "fn __bf2p_sdiv 3:(sdiv_or $0 $1 $2)\n",
    "fn __bf2p_smod 3:(smod_or $0 $1 $2)\n",
    "fn __bf2p_clamp 3:(clamp $0 $1 $2)\n",
    "fn __bf2p_byte(Y I)->I:(match (byte_at $0 $1) ((_) 0) ((b) b))\n",
);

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
    imported_sources: &BTreeMap<String, Beside>,
) -> Result<Bf2pExpanded, Vec<Diagnostic>> {
    let toks = lex_bf2p(src).map_err(|d| vec![d])?;
    let mut uses = extract_use_directives(src).map_err(|d| vec![d])?;
    let mut seen = BTreeSet::new();
    uses.retain(|u| seen.insert(u.path.clone()));
    let unusable: Vec<Diagnostic> = uses
        .iter()
        .filter_map(|u| match imported_sources.get(&u.path) {
            Some(Beside::Unusable(why)) => Some(err_at(u.line, why)),
            _ => None,
        })
        .collect();
    if !unusable.is_empty() {
        return Err(unusable);
    }
    if toks.is_empty() {
        return Ok(Bf2pExpanded {
            before: String::new(),
            generated: Some(Generated::default()),
            imported_nodes: Vec::new(),
            imported_aliases: BTreeMap::new(),
        });
    }

    // Partition token stream into top-level `!` chunks for multi-declaration fault isolation.
    let plain = is_plain(src, &toks);
    let chunks = if plain {
        plain_chunks(&toks)
    } else {
        top_chunks(&toks)
    };

    let mut diags: Vec<Diagnostic> = Vec::new();
    let mut local_type_names = BTreeSet::new();
    let mut local_fns = BTreeSet::new();
    for chunk in &chunks {
        local_fns.extend(signatures(chunk).into_iter().map(|(name, ..)| name));
        let Some(name) = chunk.get(1).map(|t| t.text.clone()) else {
            continue;
        };
        let defined = match chunk[0].text.as_str() {
            "!rec" | "!tag" | "!codec" | "!type" | "!packed" | "!bitstruct" | "!adt" => name,
            "!tbl" => format!("{name}Row"),
            "!fn" => {
                local_fns.insert(name);
                continue;
            }
            _ => continue,
        };
        if local_type_names.contains(&defined) {
            diags.push(err_at(
                chunk[0].line,
                format!("duplicate type/ADT definition '{defined}'"),
            ));
        }
        local_type_names.insert(defined);
    }
    for pair in toks.windows(2) {
        if pair[0].at_line_start && pair[0].text == "fn" {
            local_fns.insert(pair[1].text.clone());
        }
    }

    // What the source imports and all its types are known before the first function is read, so the order means nothing.
    let mut ctx = SchemaCtx::default();
    for chunk in chunks.iter().filter(|c| c[0].text == "!use") {
        if let Err(d) = expand_use(chunk, imported_modules, &local_fns, &mut ctx) {
            diags.push(d);
        }
    }
    let imported_type_defs = import_names(
        &chunks,
        &local_fns,
        &uses,
        imported_modules,
        imported_sources,
        &mut ctx,
        &mut diags,
    );

    // Pass 1: the signatures of all functions, so that a function can be called before it is defined.
    for chunk in &chunks {
        ctx.add_fns(chunk);
    }
    ctx.unread = !diags.is_empty() || !chunks.iter().all(|c| is_read(c));

    // Pass 2: Expand every top-level declaration independently with full fault recovery.
    let mut name = None;
    let mut generated = Generated::default();
    for (at, chunk) in chunks.iter().enumerate() {
        let head = chunk[0].text.as_str();
        let line = chunk[0].line;
        let res: Result<String, Diagnostic> = match head {
            "!bf2p" | "!bf2" => match (chunk.get(1), misplaced_header(&chunks[..at])) {
                (None, _) => Err(err_at(line, "expected module name after header")),
                (Some(n), Some(why)) => Err(err_at(line, why(head, &n.text))),
                (Some(n), None) => {
                    name = Some(n.text.as_str());
                    nothing_after(chunk, 2).map(|()| String::new())
                }
            },
            "!use" => Ok(String::new()),
            "!tag" => tagged_type(chunk).map(|ty| format!("type {} = {ty}\n", chunk[1].text)),
            "!packed" | "!bitstruct" | "!type" | "!adt" | "!alias" => {
                Ok(expand_passthrough_decl(&head[1..], &chunk[1..]))
            }
            "!rec" => expand_rec(chunk),
            "!tbl" => expand_tbl(chunk, &ctx),
            "!codec" => expand_codec(chunk),
            "!fsm" => expand_fsm(chunk),
            "!fn" => expand_polish_fn(chunk, &ctx),
            "!test" => expand_polish_test(chunk, &ctx),
            _ if plain => Ok(String::new()),
            _ => Ok(expand_raw_tokens(chunk)),
        };
        match res {
            Ok(code) if code.is_empty() => {}
            Ok(code) => generated.push(&code, line),
            Err(d) => diags.push(d),
        }
    }

    for tok in chunks
        .iter()
        .filter(|c| c[0].text != "!use")
        .flat_map(|c| c.iter())
    {
        let Some(name) = called(&tok.text).filter(|n| !local_fns.contains(*n)) else {
            continue;
        };
        if let Some(first) = ctx.unclear.remove(name) {
            let last = &ctx.imports[name].0;
            diags.push(err_at(tok.line, two_functions(name, &first, last)));
        }
    }

    // What may follow from another mistake is told only if there is no other.
    let follows = |d: &Diagnostic| d.code.starts_with('?');
    if !diags.iter().all(follows) {
        diags.retain(|d| !follows(d));
    }
    for d in &mut diags {
        d.code = d.code.trim_start_matches('?').to_owned();
    }
    if !diags.is_empty() {
        return Err(diags);
    }

    // A source that only imports makes an empty module, which gets nothing.
    let before = if name.is_some() || chunks.iter().any(|c| c[0].text != "!use") {
        let name = name.unwrap_or("anon");
        format!("!bf2 {name}\n{imported_type_defs}{PRELUDE_HELPERS}")
    } else {
        "!bf2 anonymous\n".to_owned()
    };
    let nodes: Vec<Node> = ctx.imported_nodes.into_values().collect();
    Ok(Bf2pExpanded {
        before,
        generated: (!plain).then_some(generated),
        imported_nodes: nodes,
        imported_aliases: ctx.imported_aliases,
    })
}

/// What is wrong with a header behind the chunks `before`, if anything is.
fn misplaced_header(before: &[&[PTok]]) -> Option<fn(&str, &str) -> String> {
    let mut heads = before.iter().map(|c| c[0].text.as_str());
    if heads.clone().any(|h| matches!(h, "!bf2p" | "!bf2")) {
        Some(|head, name| format!("a second '{head} {name}' header: one file is one module"))
    } else if heads.any(|h| h != "!use") {
        Some(|head, name| format!("'{head} {name}' has to stand before the first declaration"))
    } else {
        None
    }
}

/// The function that `@f` or `@f/2` names.
fn called(word: &str) -> Option<&str> {
    word.strip_prefix('@')?.split('/').next()
}

/// The type parameters of `!fn f[T U] ...`
fn type_params(chunk: &[PTok]) -> Vec<String> {
    if chunk.get(2).is_none_or(|t| t.text != "[") {
        return Vec::new();
    }
    let names = chunk.iter().skip(3).take_while(|t| t.text != "]");
    names.map(|t| t.text.clone()).collect()
}

/// The functions that a chunk defines: name, parameters and result of each.
fn signatures(chunk: &[PTok]) -> Vec<(String, Vec<String>, String)> {
    let Some(name) = chunk.get(1).map(|t| t.text.as_str()) else {
        return Vec::new();
    };
    let made = |part: &str, params: &[&str], ret: &str| {
        let params = params.iter().map(|t| (*t).to_owned()).collect();
        (format!("{name}.{part}"), params, ret.to_owned())
    };
    match chunk[0].text.as_str() {
        "!fn" => prescan_fn_sig(chunk).into_iter().collect(),
        "!tbl" => vec![
            made("count", &[], "I"),
            made("get", &["I"], &format!("{name}Row")),
        ],
        "!codec" => vec![
            made("size", &[], "I"),
            made("enc", &[name], "Y"),
            made("dec", &["Y"], &format!("O<{name}>")),
        ],
        "!fsm" => {
            let states = chunk.iter().skip(3).take_while(|t| t.text != "]");
            let step = made("step", &["I", "I"], "(* B I)");
            let states = states.map(|s| made(&s.text, &[], "I"));
            states.chain([step]).collect()
        }
        _ => Vec::new(),
    }
}

fn prescan_fn_sig(chunk: &[PTok]) -> Option<(String, Vec<String>, String)> {
    let tparams = type_params(chunk);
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
            params.push(hide_params(&pty, &tparams));
            i = next_i;
        }
        if chunk.get(i).is_none_or(|t| t.text != ")") {
            return None;
        }
        i += 1;
        let ret_ty = if chunk.get(i).is_some_and(|t| t.text == "->") {
            hide_params(&read_one_type_form(chunk, i + 1)?.0, &tparams)
        } else {
            "U".to_owned()
        };
        Some((fname, params, ret_ty))
    } else {
        let numbers = vec!["I".to_owned(); few(&tok.text)?];
        Some((fname, numbers, "I".to_owned()))
    }
}

/// The short signature: `2` stands for `(I I)->I`, up to `8`.
fn few(signature: &str) -> Option<usize> {
    let number = whole(signature).filter(|_| signature.len() == 1);
    number.filter(|n| *n <= 8)
}

/// What stands behind a directive without starting with `!` belongs to nothing and would be left out.
fn nothing_after(chunk: &[PTok], end: usize) -> Result<(), Diagnostic> {
    let head = chunk[0].text.as_str();
    chunk.get(end).map_or(Ok(()), |t| {
        let what = if !t.at_line_start && matches!(head, "!use" | "!bf2" | "!bf2p") {
            "put it on a line of its own".to_owned()
        } else {
            format!("after '{head}', start every declaration with '!', such as '!fn'")
        };
        Err(err_at(
            t.line,
            format!("'{}' would be left out: {what}", t.text),
        ))
    })
}

fn two_functions(name: &str, a: &str, b: &str) -> String {
    format!("two different functions '@{name}' are imported, from '{a}' and from '{b}': name the one you mean, once, after every '!use ... *'")
}

fn expand_use(
    chunk: &[PTok],
    imported_modules: &BTreeMap<String, Module>,
    local_fns: &BTreeSet<String>,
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

    let named = chunk.get(i).is_some_and(|t| t.text == "(");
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
            if local_fns.contains(s) {
                return Err(err_at(
                    chunk[i].line,
                    format!("'@{s}' is imported from '{path}' and defined here as well"),
                ));
            }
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
    for sym in &requested {
        let Some(&nid) = dep_mod.aliases.get(sym) else {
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
        let differs = ctx.imported_aliases.get(sym).is_some_and(|o| *o != nid);
        if let Some((earlier, true)) = ctx.imports.get(sym).filter(|_| differs) {
            return Err(err_at(line, two_functions(sym, earlier, &path)));
        }
    }
    for sym in requested {
        let nid = dep_mod.aliases[&sym];
        let differs = ctx.imported_aliases.get(&sym).is_some_and(|o| *o != nid);
        let (earlier, was_named) = ctx.imports.get(&sym).cloned().unwrap_or_default();
        if named {
            ctx.unclear.remove(&sym);
        } else if differs {
            ctx.unclear.insert(sym.clone(), earlier);
        }
        ctx.imports
            .insert(sym.clone(), (path.clone(), named || was_named));
        if !local_fns.contains(&sym) {
            let node = &dep_mod.nodes[&nid];
            ctx.fn_arities.insert(sym.clone(), node.params.len());
        }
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

/// The type that `!tag NAME TYPE` gives another name.
fn tagged_type(chunk: &[PTok]) -> Result<String, Diagnostic> {
    let line = chunk[0].line;
    if chunk.len() < 2 {
        return Err(err_at(line, "'!tag' requires a tag type name"));
    }
    let equals = usize::from(chunk.get(2).is_some_and(|t| t.text == "="));
    let ty = &chunk[2 + equals..];
    if ty.is_empty() {
        return Err(err_at(line, "missing type expression"));
    }
    let mut out = String::new();
    append_spaced_tokens(&mut out, ty);
    Ok(out)
}

fn expand_passthrough_decl(kw: &str, rest: &[PTok]) -> String {
    let mut out = String::from(kw);
    out.push(' ');
    append_spaced_tokens(&mut out, rest);
    out.push('\n');
    out
}

fn expand_raw_tokens(chunk: &[PTok]) -> String {
    let mut out = String::new();
    append_spaced_tokens(&mut out, chunk);
    out.push('\n');
    out
}

fn append_spaced_tokens(out: &mut String, toks: &[PTok]) {
    for (idx, t) in toks.iter().enumerate() {
        if idx > 0 {
            let prev = toks[idx - 1].text.as_str();
            let cur = t.text.as_str();
            let glued = matches!(prev, "(" | "[" | "::")
                || matches!(cur, ")" | "]" | "::")
                || t.after_paren && matches!(cur, "?" | "??");
            if !glued {
                out.push(' ');
            }
        }
        out.push_str(&t.text);
    }
}

fn parse_typed_field_list(
    toks: &[PTok],
    start: usize,
    line: usize,
) -> Result<(Vec<(String, String)>, usize), Diagnostic> {
    if toks.get(start).is_none_or(|t| t.text != "(") {
        return Err(err_at(line, "expected '(' opening field list"));
    }
    read_fields(toks, start + 1, line)
}

/// Fields such as `x:I y:B` from `i` on up to a `)`, and the place behind it.
fn read_fields(
    toks: &[PTok],
    mut i: usize,
    line: usize,
) -> Result<(Vec<(String, String)>, usize), Diagnostic> {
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

/// The fields of a record or a codec, or the columns of a table, and the place behind their list.
fn declared_fields(chunk: &[PTok]) -> Result<(Vec<(String, String)>, usize), Diagnostic> {
    let line = chunk[0].line;
    let head = chunk[0].text.as_str();
    if chunk.len() < 2 {
        let what = match head {
            "!rec" => "record",
            "!codec" => "codec",
            _ => "table",
        };
        return Err(err_at(line, format!("'{head}' requires a {what} name")));
    }
    if head != "!tbl" {
        return parse_typed_field_list(chunk, 2, line);
    }
    // `!tbl Name(id:I -> col1:I col2:B ...) [ k0 v0_1 v0_2 ... _ d1 d2 ... ]`
    if chunk.get(2).is_none_or(|t| t.text != "(") {
        return Err(err_at(
            line,
            "expected '(' in '!tbl Name(key:I -> col:T ...)'",
        ));
    }
    let Some(arrow) = chunk.iter().position(|t| t.text == "->") else {
        return Err(err_at(
            line,
            "'!tbl' header requires '->' separating key from columns",
        ));
    };
    read_fields(chunk, arrow + 1, line)
}

/// The names of the fields have to be different, and none may be a number.
fn check_fields(name: &str, fields: &[(String, String)], line: usize) -> Result<(), Diagnostic> {
    if fields.is_empty() {
        return Err(err_at(
            line,
            format!("!rec '{name}' must declare at least 1 field"),
        ));
    }
    let mut seen = BTreeSet::new();
    for (fname, _) in fields {
        if !seen.insert(fname) {
            return Err(err_at(
                line,
                format!("duplicate field '{fname}' in !rec '{name}'"),
            ));
        }
        if is_place(fname) {
            return Err(err_at(
                line,
                format!("field '{fname}' of !rec '{name}' needs a name that isn't a number: .{fname} reads the part at place {fname}, counted from 0"),
            ));
        }
    }
    Ok(())
}

/// The type that a record is.
fn record_text(name: &str, fields: &[(String, String)]) -> String {
    let types: Vec<&str> = fields.iter().map(|(_, t)| t.as_str()).collect();
    if types.len() == 1 {
        format!("type {name} = {}\n", types[0])
    } else {
        format!("type {name} = (* {})\n", types.join(" "))
    }
}

/// Can all names be read that a chunk declares? What stands behind a declaration may be another one.
fn is_read(chunk: &[PTok]) -> bool {
    let head = chunk[0].text.as_str();
    let end = match head {
        "!bf2p" | "!bf2" => 2,
        "!rec" | "!codec" | "!tbl" => match declared_fields(chunk) {
            Ok((fields, _)) if fields.is_empty() => return false,
            Ok((_, end)) if head == "!tbl" => behind_bracket(chunk, end),
            Ok((_, end)) => end,
            Err(_) => return false,
        },
        "!fsm" => behind_bracket(chunk, behind_bracket(chunk, 2)),
        "!fn" => return prescan_fn_sig(chunk).is_some(),
        "!tag" => return tagged_type(chunk).is_ok(),
        _ => return true,
    };
    end >= chunk.len()
}

fn expand_rec(chunk: &[PTok]) -> Result<String, Diagnostic> {
    let line = chunk[0].line;
    let (fields, end_idx) = declared_fields(chunk)?;
    if end_idx != chunk.len() {
        return Err(err_at(
            line,
            "unexpected trailing tokens after '!rec' declaration",
        ));
    }
    let name = &chunk[1].text;
    check_fields(name, &fields, line)?;
    Ok(record_text(name, &fields))
}

fn expand_tbl(chunk: &[PTok], ctx: &SchemaCtx) -> Result<String, Diagnostic> {
    let line = chunk[0].line;
    let (cols, mut i) = declared_fields(chunk)?;
    let tname = &chunk[1].text;
    // One key, a whole number: 'get' takes an I.
    let colon = usize::from(chunk.get(4).is_some_and(|t| t.text == ":"));
    let key_ty = read_one_type_form(chunk, 4 + colon);
    let key_ty = key_ty.filter(|(_, end)| chunk.get(*end).is_some_and(|t| t.text == "->"));
    let is_int = |ty: &str| matches!(ctx.base(ty), "I" | "i" | "i64" | "Int");
    if !key_ty.is_some_and(|(ty, _)| is_int(&ty)) {
        return Err(ctx.unknown(err_at(
            line,
            format!("'!tbl {tname}' needs one whole number as its key, as in (key:I -> ...)"),
        )));
    }
    if chunk.get(i).is_none_or(|t| t.text != "[") {
        return Err(err_at(line, "expected '[' opening '!tbl' row matrix"));
    }
    i += 1;
    let first_cell = i;
    let mut cells = Vec::new();
    while i < chunk.len() && chunk[i].text != "]" {
        cells.push(chunk[i].text.clone());
        i += 1;
    }
    if chunk.get(i).is_none_or(|t| t.text != "]") {
        return Err(err_at(line, "unclosed ']' in '!tbl' row matrix"));
    }
    if i + 1 != chunk.len() {
        return Err(err_at(line, "unexpected tokens after '!tbl'"));
    }

    let stride = 1 + cols.len();
    let rows = chunk[first_cell..i].chunk_by(|a, b| a.line == b.line);
    if let Some(row) = rows.into_iter().find(|r| r.len() % stride != 0) {
        return Err(err_at(
            row[0].line,
            format!(
                "'!tbl {tname}' has {} cell(s) on this line, and a row has {stride}",
                row.len()
            ),
        ));
    }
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
    check_fields(&row_rec_name, &cols, line)?;
    let mut out = record_text(&row_rec_name, &cols);
    let rows: Vec<&[String]> = cells.chunks(stride).collect();
    let (default_row, keyed_rows) = match rows.split_last() {
        Some((last, keyed)) if last[0] == "_" => (last, keyed),
        _ => {
            return Err(err_at(
                line,
                format!(
                    "'!tbl {tname}' needs a last row '_ ...' with the values for every other key"
                ),
            ))
        }
    };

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
    Ok(out)
}

/// Each field of a codec is a number, however many bytes it takes.
fn all_numbers(fields: Vec<(String, String)>) -> Vec<(String, String)> {
    let number = |(name, _)| (name, "I".to_owned());
    fields.into_iter().map(number).collect()
}

fn expand_codec(chunk: &[PTok]) -> Result<String, Diagnostic> {
    // `!codec Packet(tick:u32 yaw:i16 pitch:i16 flag:u8)`
    let line = chunk[0].line;
    let (raw_fields, end_idx) = declared_fields(chunk)?;
    let cname = &chunk[1].text;
    if end_idx != chunk.len() {
        return Err(err_at(line, "unexpected tokens after '!codec'"));
    }
    let mut prims = Vec::with_capacity(raw_fields.len());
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
    }
    check_fields(cname, &raw_fields, line)?;
    let mut out = record_text(cname, &all_numbers(raw_fields));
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
    Ok(out)
}

fn expand_fsm(chunk: &[PTok]) -> Result<String, Diagnostic> {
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
    if i + 1 != chunk.len() {
        return Err(err_at(line, "unexpected tokens after '!fsm'"));
    }

    let mut out = String::new();
    for (sid, sname) in states.iter().enumerate() {
        let _ = writeln!(out, "fn {fname}.{sname}()->I:{sid}");
    }
    // A state or an event that the machine doesn't have changes nothing.
    let _ = write!(out, "fn {fname}.step(I I)->(* B I):");
    if arms.is_empty() {
        let _ = writeln!(out, "(tup false $0)");
    } else {
        let max_s = states.len() - 1;
        let _ = write!(
            out,
            "(if (& (>= $0 0) (<= $0 {max_s}) (>= $1 0) (<= $1 1023)) (case (w+ (w* $0 1024) $1)"
        );
        for (k, tid) in arms {
            let _ = write!(out, " ({k} (tup true {tid}))");
        }
        let _ = writeln!(out, " (_ (tup false $0))) (tup false $0))");
    }
    Ok(out)
}

fn expand_polish_fn(chunk: &[PTok], ctx: &SchemaCtx) -> Result<String, Diagnostic> {
    let line = chunk[0].line;
    if chunk.len() < 3 {
        return Err(err_at(line, "'!fn' requires a function name and signature"));
    }
    let fname = chunk[1].text.as_str();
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
    let tparams = type_params(chunk);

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
        let Some(arity) = few(&sig_tok.text) else {
            return Err(err_at(line, format!("invalid signature in '!fn {fname}'")));
        };
        param_tys = vec!["I".to_owned(); arity];
        ret_ty = "I".to_owned();
        header.push(' ');
        header.push_str(&sig_tok.text);
        i += 1;
    }

    let ltypes = LocalTypes {
        params: param_tys.iter().map(|t| hide_params(t, &tparams)).collect(),
        ret_ty: Some(hide_params(&ret_ty, &tparams)),
        vars: BTreeMap::new(),
        tparams,
    };

    i = copy_clause("eff", chunk, i, &mut header)?;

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
    let mut header = format!("test {tname}");
    let mut i = copy_clause("eff", chunk, 2, &mut header)?;
    i = copy_clause("mocks", chunk, i, &mut header)?;
    if chunk.get(i).is_some_and(|t| t.text == ":" || t.text == "=") {
        i += 1;
    }
    let body = parse_polish_block(&chunk[i..], ctx, LocalTypes::default(), None, true, line)?;
    Ok(format!("{header}:{body}\n"))
}

/// Copies `eff (...)` or `mocks (...)` into the header if it stands at `i`.
fn copy_clause(
    word: &str,
    chunk: &[PTok],
    i: usize,
    header: &mut String,
) -> Result<usize, Diagnostic> {
    let Some(tok) = chunk.get(i).filter(|t| t.text == word) else {
        return Ok(i);
    };
    let (clause, next_i) = read_one_type_form(chunk, i + 1)
        .ok_or_else(|| err_at(tok.line, format!("expected '(...)' after '{word}'")))?;
    let _ = write!(header, " {word} {clause}");
    Ok(next_i)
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
            if let Some(why) = binds_nothing(cur) {
                let why = format!("line {}: '{cur}' can't be bound, {why}", toks[i].line);
                return Err(Diagnostic::error("E_RESERVED_NAME", why));
            }
            let raw_var = cur[1..].to_owned();
            let vname = format!("__p_{raw_var}");
            i += 2;
            let (pe, next_i) = parse_polish_expr_typed(toks, i, ctx, &ltypes, self_fn)?;
            ltypes.bind(raw_var, pe.ty);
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
            if let Some(start) = plain_value(toks, i).filter(|_| next_i < toks.len()) {
                return Err(Diagnostic::error(
                    "E_DISCARD",
                    format!(
                        "line {}: the value from '{start}' on would be thrown away. Without parentheses an operator takes a fixed number of values: write (& A B C) for more, and %_ = VALUE to drop one",
                        toks[i].line
                    ),
                ));
            }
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

/// Why `%p.x = VALUE` and `%x? = VALUE` don't bind a name, and what to write instead.
fn binds_nothing(name: &str) -> Option<String> {
    let mut parts = name.split('.');
    let root = split_tries(parts.next()?).0;
    let path: Vec<&str> = parts.collect();
    if path.is_empty() {
        return (root != name).then(|| format!("it takes a value apart: write {root} = try VALUE"));
    }
    if name.contains('?') || path.iter().any(|f| f.is_empty() || is_place(f)) {
        return Some(format!(
            "it reads a part: bind {root} to the whole new value"
        ));
    }
    let mut new = String::new();
    let mut value = root.to_owned();
    for field in &path {
        let _ = write!(new, "(upd {value} {field} ");
        let _ = write!(value, ".{field}");
    }
    let close = ")".repeat(path.len());
    Some(format!(
        "it reads a field: write {root} = {new}VALUE{close}"
    ))
}

/// The start of a name, a number, or an operator that only computes: as a statement of its own it does nothing.
fn plain_value(toks: &[PTok], start: usize) -> Option<String> {
    let text = |i: usize| toks.get(i).map_or("", |t| t.text.as_str());
    let first = text(start);
    let head = if first == "(" { text(start + 1) } else { first };
    let is_operator = matches!(
        head,
        "+" | "-"
            | "*"
            | "/"
            | "%"
            | "w+"
            | "w-"
            | "w*"
            | "=="
            | "!="
            | "<"
            | "<="
            | ">"
            | ">="
            | "&"
            | "|"
            | "!"
            | "not"
            | "neg"
            | "band"
            | "bor"
            | "bxor"
            | "<<"
            | ">>"
            | ">>>"
            | "sadd"
            | "ssub"
            | "smul"
            | "sdiv_or"
            | "smod_or"
            | "clamp"
            | "?"
            | "sel"
    );
    let is_atom = first.starts_with(['$', '%', '#'])
        || matches!(first, "true" | "false")
        || crate::compact::parse_compact_i64_literal(first).is_some();
    let shown = if first == "(" {
        format!("({head}")
    } else {
        first.to_owned()
    };
    (is_operator || is_atom).then_some(shown)
}

fn infer_callee_ret_ty(
    sym: &str,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Option<String> {
    let rest = sym.strip_prefix('@')?;
    let callee = rest.split_once('/').map(|(c, _)| c).unwrap_or(rest);
    let ty = if callee == "self" || Some(callee) == self_fn {
        ltypes.ret_ty.clone()
    } else {
        ctx.fn_sigs.get(callee).map(|(_, r)| r.clone())
    };
    ty.filter(|t| t != "_")
}

/// The type of `(head args...)`, as far as the reading of fields needs it.
fn value_type(
    head: &str,
    args: &[ParsedExpr],
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Option<String> {
    let ty = |i: usize| args.get(i).and_then(|a| a.ty.clone());
    let result_of = |i: usize| {
        let callee = args.get(i)?;
        infer_callee_ret_ty(&callee.bfc, ctx, ltypes, self_fn)
    };
    let element = |i: usize| ctx.element(ty(i).as_deref());
    let found = match head {
        "copy" | "untag" | "filter" | "list_push" | "map_put" | "map_del" => ty(0),
        "try" => ctx.part(ty(0).as_deref(), '+', 1),
        "?" if args.len() == 1 => ctx.part(ty(0).as_deref(), '+', 1),
        "if" | "sel" | "?" => ctx.join(ty(1), ty(2)),
        "get_or" => ctx.join(element(0), ty(2)),
        "list_get" | "map_get" => option_type(element(0)),
        "list_set" => option_type(ty(0)),
        "map_keys" => list_type(ctx.part(ty(0).as_deref(), '{', 0)),
        "map" | "tabulate" => list_type(result_of(1)),
        "fold" | "foldi" => ctx.join(ty(1), result_of(2)),
        "scan" => list_type(ctx.join(ty(1), result_of(2))),
        "some" | "ok" | "err" | "none" | "call_self" => ltypes.ret_ty.clone(),
        _ if head.starts_with('@') => infer_callee_ret_ty(head, ctx, ltypes, self_fn),
        _ if head.starts_with("mk@") => Some(head[3..].to_owned()),
        _ if head == "tup" || head.strip_prefix("tup").is_some_and(is_place) => {
            let parts = args.iter().map(|a| a.ty.as_deref().unwrap_or("_"));
            Some(format!("(* {})", parts.collect::<Vec<_>>().join(" ")))
        }
        _ if head == "do" || head.strip_prefix("do").is_some_and(is_place) => {
            args.last().and_then(|a| a.ty.clone())
        }
        _ if head.strip_prefix('.').is_some_and(is_place) => {
            ctx.part(ty(0).as_deref(), '*', whole(&head[1..])?)
        }
        _ if fixed_operator(head).is_some() => Some("-".to_owned()),
        _ => ctx.variant(head).map(|(adt, _)| adt.to_owned()),
    };
    found.filter(|t| t != "_")
}

/// Where the reading of one value from `start` on ends if every operator takes its fixed number of values. `None` if a closing
/// bracket or the end comes first.
fn value_end(toks: &[PTok], start: usize, ctx: &SchemaCtx, self_fn: Option<&str>) -> Option<usize> {
    let mut i = start;
    let mut wanted = 1usize;
    while wanted > 0 {
        wanted -= 1;
        let tok = toks.get(i)?;
        match tok.text.as_str() {
            ")" | "[" | "]" | "{" | "}" => return None,
            "(" => i = behind_tries(toks, behind_bracket(toks, i)),
            sym => {
                let operator = polish_operator_arity(sym, ctx, self_fn, tok.line).ok()?;
                let values = operator.map_or(usize::from(is_field_read(sym)), |(_, n)| n);
                wanted = wanted.saturating_add(values);
                i += 1;
            }
        }
    }
    Some(i)
}

/// The place behind the bracket that closes the one at `start`.
fn behind_bracket(toks: &[PTok], start: usize) -> usize {
    let mut depth = 0usize;
    for (i, tok) in toks.iter().enumerate().skip(start) {
        match tok.text.as_str() {
            "(" | "[" | "{" => depth += 1,
            ")" | "]" | "}" => depth = depth.saturating_sub(1),
            _ => {}
        }
        if depth == 0 {
            return i + 1;
        }
    }
    toks.len()
}

/// The place behind the `?` of `(@f x)?`.
fn behind_tries(toks: &[PTok], i: usize) -> usize {
    let tries = |t: &PTok| t.after_paren && t.text.bytes().all(|b| b == b'?');
    i + usize::from(toks.get(i).is_some_and(tries))
}

/// `.x` or `.P.x`
fn is_field_read(sym: &str) -> bool {
    sym.len() > 1 && sym.starts_with('.') && !is_place(&sym[1..])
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
    if matches!(sym, "[" | "{") {
        return Err(err_at(
            line,
            format!("a value can't start with '{sym}': write (list T ...) or (map_new K V)"),
        ));
    }
    if matches!(sym, ")" | "]" | "}") {
        return Err(err_at(line, format!("a value is missing before '{sym}'")));
    }

    // 2. Fixed-arity prefix operators (ZERO parentheses!)
    if let Some((op_head, arity)) = polish_operator_arity(sym, ctx, self_fn, line)? {
        let mut i = start + 1;
        let mut args = Vec::new();
        for _ in 0..arity {
            let (pe, next_i) = parse_polish_expr_typed(toks, i, ctx, ltypes, self_fn)?;
            args.push(pe);
            i = next_i;
        }
        let ty = value_type(sym, &args, ctx, ltypes, self_fn);
        let mut words = vec![op_head.as_str()];
        words.extend(args.iter().map(|p| p.bfc.as_str()));
        if sym == "clamp" {
            let literal = |i: usize| crate::compact::parse_compact_i64_literal(words[i]);
            match (literal(1), literal(2), literal(3)) {
                (_, Some(low), Some(high)) if low > high => {
                    return Err(err_at(
                        line,
                        format!("'clamp' has its lower bound {low} above its upper bound {high}"),
                    ));
                }
                // Two of the three are fixed, and the value is one of them.
                (Some(_), low, high) if low.is_some() != high.is_some() => {
                    return Err(err_at(
                        line,
                        "'clamp' takes the value first: clamp VALUE LOW HIGH",
                    ));
                }
                _ => {}
            }
        }
        return Ok((ParsedExpr::plain(format!("({})", words.join(" ")), ty), i));
    }

    // 3. Prefix `.Rec.field <expr>` or static-type-directed `.field <expr>` record lens
    if is_field_read(sym) {
        let (value, next_i) = parse_polish_expr_typed(toks, start + 1, ctx, ltypes, self_fn)?;
        return Ok((read_field(&sym[1..], value, ctx, line)?, next_i));
    }

    // 4. Atomic operand (`$0`, `%var`, `#var`, literals, or inline `$0.field` / `%var.field` chains!)
    Ok((expand_atom_token(sym, ctx, ltypes, line)?, start + 1))
}

fn read_field(
    name: &str,
    value: ParsedExpr,
    ctx: &SchemaCtx,
    line: usize,
) -> Result<ParsedExpr, Diagnostic> {
    let read = ctx.field(name, value.ty.as_deref(), line)?;
    Ok(apply_read(read, value))
}

fn apply_read((read, ty): (Option<String>, Option<String>), value: ParsedExpr) -> ParsedExpr {
    let bfc = match read {
        Some(read) => format!("({read} {})", value.bfc),
        None => value.bfc,
    };
    ParsedExpr::plain(bfc, ty)
}

/// `VALUE?` hands on a `none` or an `err`. Counts the `?` at the end of a name.
fn split_tries(word: &str) -> (&str, usize) {
    let end = word.trim_end_matches('?').len().max(1).min(word.len());
    (&word[..end], word.len() - end)
}

fn with_tries(mut value: ParsedExpr, tries: usize, ctx: &SchemaCtx) -> ParsedExpr {
    for _ in 0..tries {
        value.ty = ctx.part(value.ty.as_deref(), '+', 1);
        value.bfc.push('?');
    }
    value
}

fn resolve_root_type(name: &str, ctx: &SchemaCtx, ltypes: &LocalTypes) -> Option<String> {
    let ty = if matches!(name, "$ret" | "$r" | "none") {
        ltypes.ret_ty.clone()
    } else if let Some(place) = name.strip_prefix('$') {
        ltypes.params.get(whole(place)?).cloned()
    } else if name.len() > 1 && name.starts_with(['%', '#']) {
        ltypes.vars.get(&name[1..]).cloned()
    } else if matches!(name, "true" | "false" | "null" | "unit")
        || crate::compact::parse_compact_i64_literal(name).is_some()
    {
        Some("-".to_owned())
    } else {
        let bound = ltypes.vars.get(&format!("RAW:{name}")).cloned();
        bound.or_else(|| ctx.variant(name).map(|(adt, _)| adt.to_owned()))
    };
    ty.filter(|t| t != "_")
}

fn expand_atom_token(
    sym: &str,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    line: usize,
) -> Result<ParsedExpr, Diagnostic> {
    if sym.starts_with('"') || sym.starts_with("b\"") {
        return Ok(ParsedExpr::plain(sym.to_owned(), Some("-".to_owned())));
    }
    // `%var` stands alone or in front of a chain of fields as in `%var.f1.f2`.
    let is_var = sym.starts_with(['$', '%', '#']);
    let mut parts = sym.split('.');
    let (root, tries) = split_tries(if is_var { parts.next().unwrap() } else { sym });
    let ty = resolve_root_type(root, ctx, ltypes);
    let name = root.strip_prefix(['%', '#']).filter(|n| !n.is_empty());
    if name.is_some_and(|n| sym.contains('.') && !ltypes.vars.contains_key(n)) {
        return Err(err_at(line, format!("'{root}' has no value here")));
    }
    let bfc = name.map_or_else(|| root.to_owned(), |n| format!("__p_{n}"));
    let mut value = with_tries(ParsedExpr::plain(bfc, ty), tries, ctx);
    for field in parts.filter(|_| is_var) {
        let (field, tries) = split_tries(field);
        value = with_tries(read_field(field, value, ctx, line)?, tries, ctx);
    }
    Ok(value)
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
            let n = whole(arity_str)
                .ok_or_else(|| err_at(line, format!("invalid explicit call arity in '{sym}'")))?;
            let target = if callee == "self" || Some(callee) == self_fn {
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
            return Err(ctx.unknown(err_at(
                line,
                format!("unknown function '@{rest}' in Polish call (declare '!fn {rest}', '!use', or write '@{rest}/N')"),
            )));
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
            let message = format!("unknown !rec '{rname}' in '{sym}'");
            return Err(ctx.unknown(err_at(line, message)));
        };
        if rec.fields.len() == 1 {
            return Ok(Some(("copy".to_owned(), 1)));
        }
        return Ok(Some(("tup".to_owned(), rec.fields.len())));
    }

    // Numeric projection `.0` .. `.31`
    if sym.strip_prefix('.').is_some_and(is_place) {
        return Ok(Some((sym.to_owned(), 1)));
    }

    // Variadic arity-suffixed tuples/sequences: `tup2`..`tup16`, `do2`..`do16`
    for head in ["tup", "do"] {
        if let Some(n) = sym.strip_prefix(head).filter(|n| is_place(n)) {
            return Ok(Some((head.to_owned(), whole(n).unwrap_or(0))));
        }
    }

    Ok(fixed_operator(sym).map(|(head, n)| (head.to_owned(), n)))
}

/// The operators that take a fixed number of values.
fn fixed_operator(sym: &str) -> Option<(&str, usize)> {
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
        _ => return None,
    };
    Some(fixed)
}

fn parse_paren_form_expanded(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let (value, end) = parse_paren_form(toks, start, ctx, ltypes, self_fn)?;
    let behind = behind_tries(toks, end);
    if behind == end {
        return Ok((value, end));
    }
    let value = ParsedExpr::plain(value.bfc, value.ty);
    Ok((with_tries(value, toks[end].text.len(), ctx), behind))
}

fn parse_paren_form(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let line = toks[start].line;
    let head = toks.get(start + 1).map_or("", |t| t.text.as_str());
    match head {
        "mk" => return parse_mk(toks, start, ctx, ltypes, self_fn),
        "getf" => return parse_getf(toks, start, ctx, ltypes, self_fn),
        "upd" => return parse_upd(toks, start, ctx, ltypes, self_fn),
        "match" | "match_adt" | "case" | "cata" | "fold_adt" => {
            return parse_arms(toks, start, None, ctx, ltypes, self_fn);
        }
        "|>" | "pipe" => return parse_pipe(toks, start, ctx, ltypes, self_fn),
        "let" if toks.get(start + 2).is_some_and(|t| t.text == "(") => {
            return parse_let(toks, start, ctx, ltypes, self_fn);
        }
        _ => {}
    }

    // If `( ... )` wraps a single fixed-arity Polish expression (e.g. `(? == %a2 0 2400 900)`
    // or `(sdiv_or (smul %p %b) 10000 0)`), parse it via `parse_polish_expr_typed` so nested Polish
    // grouping works seamlessly AND modular `@__bf2p_*` arithmetic helpers are used!
    let sexpr_only = matches!(
        head,
        "let"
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
    );
    let closes = |i: usize| toks.get(i).is_some_and(|t| t.text == ")");
    if !sexpr_only && value_end(toks, start + 1, ctx, self_fn).is_some_and(closes) {
        let (value, end) = parse_polish_expr_typed(toks, start + 1, ctx, ltypes, self_fn)?;
        return Ok((value, end + 1));
    }
    if is_field_read(head) {
        return Err(one_field(head, line));
    }

    // Standard S-expression `(head arg1 arg2 ...)` — each child is a single S-expr item
    let (items, end) = parse_items(toks, start + 1, line, ctx, ltypes, self_fn)?;
    let ty = match items.split_first() {
        None => Some("-".to_owned()),
        Some((_, args)) => {
            given_type(toks, start, ltypes).or_else(|| value_type(head, args, ctx, ltypes, self_fn))
        }
    };
    Ok((ParsedExpr::plain(format!("({})", spaced(&items)), ty), end))
}

fn one_field(head: &str, line: usize) -> Diagnostic {
    err_at(
        line,
        format!("'{head}' reads a field of one value: write ({head} VALUE)"),
    )
}

fn spaced(items: &[ParsedExpr]) -> String {
    let texts: Vec<&str> = items.iter().map(|p| p.bfc.as_str()).collect();
    texts.join(" ")
}

/// The items from `i` on up to the closing `)` of the form that starts before it.
fn parse_items(
    toks: &[PTok],
    mut i: usize,
    line: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(Vec<ParsedExpr>, usize), Diagnostic> {
    let mut items = Vec::new();
    while toks.get(i).is_some_and(|t| t.text != ")") {
        let (item, next_i) = parse_sexpr_item(toks, i, ctx, ltypes, self_fn)?;
        items.push(item);
        i = next_i;
    }
    if i >= toks.len() {
        return Err(err_at(line, "unclosed '('"));
    }
    Ok((items, i + 1))
}

/// The type that stands in front of the values in `(some T x)`, `(none T)`, `(list T ...)` and `(map_new K V)`.
fn given_type(toks: &[PTok], start: usize, ltypes: &LocalTypes) -> Option<String> {
    let (first, next_i) = read_one_type_form(toks, start + 2).filter(|(t, _)| t != ")")?;
    let alone = toks.get(next_i).is_some_and(|t| t.text == ")");
    let ty = match toks[start + 1].text.as_str() {
        "some" | "ok" | "err" if !alone => first,
        "none" if alone => first,
        "list" | "list_of" | "list_new" => format!("[{first}]"),
        "map_new" => format!("{{{first} {}}}", read_one_type_form(toks, next_i)?.0),
        _ => return None,
    };
    Some(hide_params(&ty, &ltypes.tparams)).filter(|t| t != "_")
}

/// `(mk RecName e1 e2 ...)`
fn parse_mk(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let line = toks[start].line;
    let Some(rname) = toks
        .get(start + 2)
        .map(|t| t.text.as_str())
        .filter(|n| *n != ")")
    else {
        return Err(err_at(line, "'(mk RecName ...)' missing record name"));
    };
    let Some(rec) = ctx.recs.get(rname) else {
        let message = format!("unknown !rec '{rname}' in '(mk ...)'");
        return Err(ctx.unknown(err_at(line, message)));
    };
    let (vals, end) = parse_items(toks, start + 3, line, ctx, ltypes, self_fn)?;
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
        spaced(&vals)
    } else {
        format!("(tup {})", spaced(&vals))
    };
    Ok((ParsedExpr::plain(res, Some(rname.to_owned())), end))
}

/// `(getf RecName field expr)`
fn parse_getf(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let line = toks[start].line;
    let name = |i: usize| toks.get(i).filter(|t| t.text != ")");
    let (Some(rec), Some(field)) = (name(start + 2), name(start + 3)) else {
        return Err(err_at(
            line,
            "'(getf RecName field expr)' missing record or field name",
        ));
    };
    let read = ctx.record_field(&rec.text, &field.text, line)?;
    let (value, next_i) = parse_sexpr_item(toks, start + 4, ctx, ltypes, self_fn)?;
    if toks.get(next_i).is_none_or(|t| t.text != ")") {
        return Err(err_at(
            line,
            "expected ')' after '(getf RecName field expr)'",
        ));
    }
    Ok((apply_read(read, value), next_i + 1))
}

/// Is this a call or an effect? These have to happen in the order in which they are written.
fn is_busy(tok: &PTok) -> bool {
    let text = tok.text.as_str();
    let effects = [
        "try",
        "call",
        "call_self",
        "emit",
        "clock_now",
        "rand_i64",
        "net_call",
        "cfg",
        "txn",
    ];
    // `VALUE?` can leave the function. A `?` that stands alone chooses one of two values.
    let leaves = text.contains('?') && (text != "?" || tok.after_paren);
    text.starts_with('@')
        || text.starts_with("fs_")
        || effects.contains(&text)
        || leaves && !text.starts_with('"')
}

/// `(upd RecName base_expr field1 val1 ...)` OR type-directed `(upd base_expr field1 val1 ...)`
/// with automatic nested `(upd (upd base ...) ...)` single-tuple fusion!
fn parse_upd(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let line = toks[start].line;
    let Some(tok2) = toks.get(start + 2).filter(|t| t.text != ")") else {
        return Err(err_at(
            line,
            "'(upd ...)' missing record or receiver expression",
        ));
    };
    let t2 = tok2.text.as_str();
    let is_unqualified_receiver = !ctx.recs.contains_key(t2)
        && (t2 == "("
            || t2.starts_with(['$', '%', '#', '@'])
            || ltypes.vars.contains_key(&format!("RAW:{t2}")));
    let (rname, base, mut i) = if is_unqualified_receiver {
        let (base, next_i) = parse_sexpr_item(toks, start + 2, ctx, ltypes, self_fn)?;
        let inferred = base.ty.as_deref().map(|t| ctx.base(t));
        let instead = "(upd RECORD VALUE FIELD NEW)";
        if let Some(why) = inferred.and_then(|t| ctx.unnamed(t, instead, line)) {
            return Err(ctx.unknown(why));
        }
        let Some(rec) = inferred.filter(|t| ctx.recs.contains_key(*t)) else {
            return Err(ctx.unknown(err_at(
                line,
                "cannot infer !rec type for receiver in '(upd base field val ...)'; annotate !rec type or write '(upd RecName base ...)'",
            )));
        };
        (rec.to_owned(), base, next_i)
    } else {
        if !ctx.recs.contains_key(t2) {
            let message = format!("unknown !rec '{t2}' in '(upd ...)'");
            return Err(ctx.unknown(err_at(line, message)));
        }
        let (base, next_i) = parse_sexpr_item(toks, start + 3, ctx, ltypes, self_fn)?;
        (t2.to_owned(), base, next_i)
    };

    let mut updates: Vec<Update> = Vec::new();
    while let Some(field) = toks.get(i).filter(|t| t.text != ")") {
        let place = ctx.field_place(&rname, &field.text, field.line)?;
        if updates.iter().any(|u| u.place == place) {
            return Err(err_at(
                field.line,
                format!(
                    "duplicate updated field '{}' in '(upd {rname} ...)'",
                    field.text
                ),
            ));
        }
        let (value, next_i) = parse_sexpr_item(toks, i + 1, ctx, ltypes, self_fn)?;
        updates.push(Update {
            place,
            value: value.bfc,
            busy: toks[i + 1..next_i].iter().any(is_busy),
        });
        i = next_i;
    }
    if i >= toks.len() {
        return Err(err_at(line, "unclosed '(' in '(upd ...)'"));
    }
    if updates.is_empty() {
        return Err(err_at(
            line,
            "'(upd [RecName] base field val ...)' requires at least one field update",
        ));
    }

    // Fuse nested `(upd (upd base f1 v1) f2 v2)` on disjoint fields into one O(1) tuple repack!
    let is_new = |chain: &UpdChain| {
        let mut before = chain.updates.iter();
        !before.any(|b| updates.iter().any(|u| u.place == b.place))
    };
    let (base_bfc, updates) = match base.upd_chain {
        Some(mut inner) if inner.rec_name == rname && is_new(&inner) => {
            inner.updates.extend(updates);
            (inner.base_bfc, inner.updates)
        }
        _ => (base.bfc, updates),
    };
    let places = ctx.recs[&rname].fields.len();
    let bfc = if places == 1 {
        format!("(let ((__rb {base_bfc})) {})", updates[0].value)
    } else {
        // The new values stand at their places in the tuple, unless two of them would then happen in another order.
        let busy = updates.iter().filter(|u| u.busy);
        let in_place = busy.map(|u| u.place).is_sorted();
        let mut binds = format!("(__rb {base_bfc})");
        let mut slots: Vec<String> = (0..places).map(|p| format!("(.{p} __rb)")).collect();
        for Update { place, value, .. } in &updates {
            if in_place {
                slots[*place].clone_from(value);
            } else {
                let _ = write!(binds, " (__u{place} {value})");
                slots[*place] = format!("__u{place}");
            }
        }
        format!("(let ({binds}) (tup {}))", slots.join(" "))
    };
    let chain = UpdChain {
        rec_name: rname.clone(),
        base_bfc,
        updates,
    };
    let value = ParsedExpr {
        bfc,
        ty: Some(rname),
        upd_chain: Some(chain),
    };
    Ok((value, i + 1))
}

/// Standard S-expression `(let ((x e1) ...) body)` with local `!rec` type propagation
fn parse_let(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let line = toks[start].line;
    let mut scope = ltypes.clone();
    let mut binds = Vec::new();
    let mut i = start + 3;
    while let Some(open) = toks.get(i).filter(|t| t.text != ")") {
        let malformed = || err_at(open.line, "each 'let' binding must be '(name expr)'");
        let name = toks
            .get(i + 1)
            .filter(|t| !matches!(t.text.as_str(), "(" | ")" | "[" | "]"));
        let Some(name) = name.filter(|_| open.text == "(") else {
            return Err(malformed());
        };
        let (value, next_i) = parse_sexpr_item(toks, i + 2, ctx, &scope, self_fn)?;
        if toks.get(next_i).is_none_or(|t| t.text != ")") {
            return Err(malformed());
        }
        binds.push(format!("({} {})", name.text, value.bfc));
        scope.bind(format!("RAW:{}", name.text), value.ty);
        i = next_i + 1;
    }
    if i >= toks.len() {
        return Err(err_at(line, "unclosed '('"));
    }
    let (body, end) = parse_items(toks, i + 1, line, ctx, &scope, self_fn)?;
    let Some(last) = body.last() else {
        return Err(err_at(line, "'let' missing body expression"));
    };
    let bfc = format!("(let ({}) {})", binds.join(" "), spaced(&body));
    Ok((ParsedExpr::plain(bfc, last.ty.clone()), end))
}

/// `(match VALUE (PATTERN BODY) ...)` and its like. The names of a pattern stand for the parts of the value, and hide what had
/// the same name before. `value` is the type of the value if `|>` puts it in.
fn parse_arms(
    toks: &[PTok],
    start: usize,
    value: Option<Option<String>>,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let line = toks[start].line;
    let head = toks[start + 1].text.as_str();
    let mut texts = vec![head.to_owned()];
    let mut i = start + 2;
    let closes = |i: usize| toks.get(i).is_none_or(|t| t.text == ")");
    let value_ty = match value {
        Some(ty) => ty,
        None if closes(i) => None,
        None => {
            let (value, next_i) = parse_sexpr_item(toks, i, ctx, ltypes, self_fn)?;
            texts.push(value.bfc);
            i = next_i;
            value.ty
        }
    };
    let mut ty: Option<Option<String>> = None;
    if matches!(head, "cata" | "fold_adt") && !closes(i) {
        let (default, next_i) = parse_sexpr_item(toks, i, ctx, ltypes, self_fn)?;
        texts.push(default.bfc);
        ty = Some(default.ty);
        i = next_i;
    }
    let mut names = if head == "case" {
        Vec::new()
    } else {
        // A part that has the type of the whole value has already become a result.
        let result = ty.clone().flatten();
        pattern_names(toks, i, value_ty.as_deref(), result, ctx)
    }
    .into_iter();
    while !closes(i) {
        let mut scope = ltypes.clone();
        for (name, ty) in names.next().unwrap_or_default() {
            scope.bind(name, ty);
        }
        let mut arm_ty = None;
        if toks[i].text == "(" && !closes(i + 1) {
            let (pattern, next_i) = parse_sexpr_item(toks, i + 1, ctx, ltypes, self_fn)?;
            let (body, end) = parse_items(toks, next_i, toks[i].line, ctx, &scope, self_fn)?;
            let sep = if body.is_empty() { "" } else { " " };
            texts.push(format!("({}{sep}{})", pattern.bfc, spaced(&body)));
            arm_ty = body.last().and_then(|b| b.ty.clone());
            i = end;
        } else {
            let (item, next_i) = parse_sexpr_item(toks, i, ctx, ltypes, self_fn)?;
            texts.push(item.bfc);
            i = next_i;
        }
        ty = Some(match ty {
            Some(before) => ctx.join(before, arm_ty),
            None => arm_ty,
        });
    }
    if i >= toks.len() {
        return Err(err_at(line, "unclosed '('"));
    }
    let bfc = format!("({})", texts.join(" "));
    Ok((ParsedExpr::plain(bfc, ty.flatten()), i + 1))
}

/// The variant of an arm: by its name, at a place that may not be known, or by the place of the arm.
enum Arm {
    Named(Option<usize>),
    Placed,
}

/// The names that the pattern of each arm from `i` on binds, with the types of their values.
fn pattern_names(
    toks: &[PTok],
    mut i: usize,
    value_ty: Option<&str>,
    result: Option<String>,
    ctx: &SchemaCtx,
) -> Vec<Vec<(String, Option<String>)>> {
    let value_ty = value_ty.map(|t| ctx.base(t));
    let parts = match value_ty.and_then(|t| ctx.shape(t)) {
        Some(('+', parts)) => parts,
        _ => Vec::new(),
    };
    let unnamed = value_ty.filter(|t| t.starts_with('?'));
    let unit = |ty: &String| matches!(ctx.base(ty), "()" | "U" | "u" | "unit" | "Unit");
    let is_option = parts.len() == 2 && unit(&parts[0]);
    let mut arms = Vec::new();
    while toks.get(i).is_some_and(|t| t.text != ")") {
        let end = if toks[i].text == "(" {
            behind_bracket(toks, i)
        } else {
            i + 1
        };
        let grouped = toks.get(i + 1).is_some_and(|t| t.text == "(");
        let from = (i + 1 + usize::from(grouped)).min(end);
        let words = toks[from..end].iter().map(|t| t.text.as_str());
        let mut words: Vec<&str> = words.take_while(|w| !matches!(*w, "(" | ")")).collect();
        words.truncate(if grouped { usize::MAX } else { 1 });
        let word = words.first().copied().unwrap_or("");
        let arm = if let Some((adt, place)) = ctx.variant(word) {
            Arm::Named((value_ty == Some(adt)).then_some(place))
        } else {
            match word {
                "err" | "Err" if parts.len() == 2 => Arm::Named(Some(0)),
                "ok" | "Ok" if parts.len() == 2 => Arm::Named(Some(1)),
                "none" | "None" if is_option => Arm::Named(Some(0)),
                "some" | "Some" if is_option => Arm::Named(Some(1)),
                "none" | "some" | "err" | "ok" => Arm::Named(None),
                _ if word.starts_with(|c: char| c.is_ascii_uppercase()) => Arm::Named(None),
                _ => Arm::Placed,
            }
        };
        // `ok` alone names the variant and its value.
        let both =
            matches!(word, "some" | "Some" | "err" | "Err" | "ok" | "Ok") && words.len() == 1;
        if matches!(arm, Arm::Named(_)) && !both && !words.is_empty() {
            words.remove(0);
        }
        arms.push((arm, words));
        i = end;
    }
    let placed = arms
        .iter()
        .filter(|(a, _)| matches!(a, Arm::Placed))
        .count();
    let named = |place: usize| {
        arms.iter()
            .any(|(a, _)| matches!(a, Arm::Named(Some(p)) if *p == place))
    };
    let unclear = arms.iter().any(|(a, _)| matches!(a, Arm::Named(None)));
    let left = (0..arms.len()).find(|p| !named(*p)).filter(|_| !unclear);
    let fits = parts.len() == arms.len();
    let binds = arms.iter().enumerate().map(|(at, (arm, words))| {
        let place = match arm {
            Arm::Named(place) => *place,
            Arm::Placed if placed == 1 => left,
            Arm::Placed => Some(at),
        };
        let part = place.filter(|_| fits).and_then(|p| parts.get(p).cloned());
        let carried = match part.as_deref().and_then(|t| ctx.shape(t)) {
            _ if words.len() == 1 => part.into_iter().collect(),
            Some(('*', carried)) => carried,
            _ => Vec::new(),
        };
        let ty = |k: usize| match carried.get(k).map(String::as_str) {
            Some("_") => result.clone(),
            ty => ty.or(unnamed).map(str::to_owned),
        };
        let key = |w: &str| match w.strip_prefix(['%', '#']) {
            Some(name) if !name.is_empty() => name.to_owned(),
            _ => format!("RAW:{w}"),
        };
        let binds = words.iter().enumerate();
        binds.map(|(k, w)| (key(w), ty(k))).collect()
    });
    binds.collect()
}

/// `(|> VALUE STEP ...)`: the value so far is the first argument of each step.
fn parse_pipe(
    toks: &[PTok],
    start: usize,
    ctx: &SchemaCtx,
    ltypes: &LocalTypes,
    self_fn: Option<&str>,
) -> Result<(ParsedExpr, usize), Diagnostic> {
    let line = toks[start].line;
    let mut texts = vec![toks[start + 1].text.clone()];
    let mut ty = None;
    let mut i = start + 2;
    let text = |i: usize| toks.get(i).map_or("", |t| t.text.as_str());
    while i < toks.len() && text(i) != ")" {
        let grouped = text(i) == "(";
        let head = text(i + usize::from(grouped));
        let is_value = texts.len() == 1;
        let alone = !grouped || text(i + 2) == ")";
        let own_reading = matches!(
            head,
            "mk" | "getf" | "upd" | "let" | "|>" | "pipe" | "(" | ")"
        );
        let (step, step_ty, next_i) = if is_value || grouped && own_reading {
            let (item, next_i) = parse_sexpr_item(toks, i, ctx, ltypes, self_fn)?;
            (item.bfc, item.ty.filter(|_| is_value), next_i)
        } else if is_field_read(head) && !alone {
            return Err(one_field(head, toks[i].line));
        } else if alone && head.starts_with('.') && head.len() > 1 {
            let (read, field_ty) = ctx.field(&head[1..], ty.as_deref(), toks[i].line)?;
            let next_i = i + if grouped { 3 } else { 1 };
            (read.unwrap_or_else(|| "copy".to_owned()), field_ty, next_i)
        } else if grouped && matches!(head, "match" | "match_adt" | "case" | "cata" | "fold_adt") {
            let (item, next_i) = parse_arms(toks, i, Some(ty), ctx, ltypes, self_fn)?;
            (item.bfc, item.ty, next_i)
        } else {
            let mut args = vec![ParsedExpr::plain(String::new(), ty)];
            let mut step = head.to_owned();
            let mut next_i = i + 1;
            if grouped {
                let (items, end) = parse_items(toks, i + 2, toks[i].line, ctx, ltypes, self_fn)?;
                let sep = if items.is_empty() { "" } else { " " };
                step = format!("({head}{sep}{})", spaced(&items));
                args.extend(items);
                next_i = end;
            }
            let step_ty = value_type(head, &args, ctx, ltypes, self_fn);
            (step, step_ty, next_i)
        };
        texts.push(step);
        ty = step_ty;
        i = next_i;
    }
    if i >= toks.len() {
        return Err(err_at(line, "unclosed '('"));
    }
    let bfc = format!("({})", texts.join(" "));
    Ok((ParsedExpr::plain(bfc, ty), i + 1))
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
        sym @ (")" | "]") => Err(err_at(
            t0.line,
            format!("a value is missing before '{sym}'"),
        )),
        "[" => {
            let mut i = start + 1;
            let mut items = Vec::new();
            while i < toks.len() && toks[i].text != "]" {
                let (item, next_i) = parse_sexpr_item(toks, i, ctx, ltypes, self_fn)?;
                items.push(item);
                i = next_i;
            }
            if i >= toks.len() {
                return Err(err_at(t0.line, "unclosed '['"));
            }
            let bfc = format!("[{}]", spaced(&items));
            Ok((ParsedExpr::plain(bfc, None), i + 1))
        }
        sym => Ok((expand_atom_token(sym, ctx, ltypes, t0.line)?, start + 1)),
    }
}

/// The chunks of a source, one for each line that starts with `!`.
fn top_chunks(toks: &[PTok]) -> Vec<&[PTok]> {
    let mut chunks = Vec::new();
    let mut start = 0usize;
    for idx in 1..toks.len() {
        if is_top_directive(&toks[idx]) {
            chunks.push(&toks[start..idx]);
            start = idx;
        }
    }
    chunks.push(&toks[start..]);
    chunks
}

/// Does the source hold its declarations itself, in `.bfc`? Then its directives are only imports, and perhaps the header. `"""` belongs to
/// the prefix form.
fn is_plain(src: &str, toks: &[PTok]) -> bool {
    let mut directives = toks.iter().filter(|t| is_top_directive(t));
    !src.contains("\"\"\"") && directives.all(|t| matches!(t.text.as_str(), "!use" | "!bf2"))
}

/// The chunks of such a source. A declaration that starts a line behind a directive is no part of the directive.
fn plain_chunks(toks: &[PTok]) -> Vec<&[PTok]> {
    let mut chunks = Vec::new();
    for chunk in top_chunks(toks) {
        let end =
            directive_end(chunk).filter(|end| chunk.get(*end).is_some_and(|t| t.at_line_start));
        let (directive, rest) = chunk.split_at(end.unwrap_or(chunk.len()));
        chunks.push(directive);
        chunks.extend((!rest.is_empty()).then_some(rest));
    }
    chunks
}

/// Where `!bf2 NAME`, `!use "FILE" *` or `!use "FILE" #ID (@f @g)` ends, if it is whole.
fn directive_end(chunk: &[PTok]) -> Option<usize> {
    if chunk[0].text != "!use" {
        return (chunk[0].text == "!bf2").then_some(2);
    }
    let at = 2 + usize::from(chunk.get(2).is_some_and(|t| t.text.starts_with('#')));
    match chunk.get(at)?.text.as_str() {
        "*" => Some(at + 1),
        "(" => Some(at + chunk[at..].iter().position(|t| t.text == ")")? + 1),
        _ => None,
    }
}

/// A type that a source declares: its text in `.bfc`, what its fields are called, and the types that it is made of.
struct DeclaredType {
    text: String,
    fields: Vec<(String, String)>,
    parts: Vec<String>,
    line: usize,
}

impl DeclaredType {
    /// A declaration such as `type P = (* I I)` says nothing about names.
    fn same(&self, other: &Self) -> bool {
        self.text == other.text
            && (self.fields == other.fields || self.fields.is_empty() || other.fields.is_empty())
    }
}

/// The types of a source in order, tags first. A declaration with a mistake is left out here; expanding it names the mistake.
fn declared_types(chunks: &[&[PTok]], ctx: &mut SchemaCtx) -> Vec<(String, DeclaredType)> {
    let mut out = Vec::new();
    for tags in [true, false] {
        for chunk in chunks {
            let head = chunk[0].text.as_str();
            if matches!(head, "!tag" | "!type") != tags {
                continue;
            }
            if !head.starts_with('!') || matches!(head, "!bf2" | "!bf2p") {
                plain_types(chunk, ctx, &mut out);
                continue;
            }
            let Some(name) = chunk.get(1).map(|t| t.text.as_str()) else {
                continue;
            };
            let mut name = name.to_owned();
            let mut fields = Vec::new();
            let (text, parts) = match head {
                "!tag" => {
                    let Ok(tagged) = tagged_type(chunk) else {
                        continue;
                    };
                    ctx.tags.insert(name.clone(), tagged.clone());
                    (format!("type {name} = {tagged}\n"), vec![tagged])
                }
                "!rec" | "!codec" | "!tbl" => {
                    if let Ok((declared, _)) = declared_fields(chunk) {
                        fields = declared;
                    }
                    if fields.is_empty() {
                        continue;
                    }
                    if head == "!codec" {
                        fields = all_numbers(fields);
                    } else if head == "!tbl" {
                        name.push_str("Row");
                    }
                    let schema = RecSchema {
                        fields: fields.clone(),
                    };
                    ctx.recs.insert(name.clone(), schema);
                    let parts = fields.iter().map(|(_, t)| t.clone()).collect();
                    (record_text(&name, &fields), parts)
                }
                "!type" | "!packed" | "!bitstruct" | "!adt" => {
                    let parts = ctx.add_type(&head[1..], &chunk[1..]);
                    (expand_passthrough_decl(&head[1..], &chunk[1..]), parts)
                }
                _ => continue,
            };
            let ty = DeclaredType {
                text,
                fields,
                parts,
                line: chunk[0].line,
            };
            out.push((name, ty));
        }
    }
    out
}

/// The types that a chunk declares without `!`, as a `.bfc` file does.
fn plain_types(chunk: &[PTok], ctx: &mut SchemaCtx, out: &mut Vec<(String, DeclaredType)>) {
    let starts = |t: &PTok| {
        t.at_line_start
            && matches!(
                t.text.as_str(),
                "type" | "adt" | "packed" | "bitstruct" | "fn" | "test" | "alias"
            )
    };
    for (i, tok) in chunk.iter().enumerate() {
        if !starts(tok) || matches!(tok.text.as_str(), "fn" | "test" | "alias") {
            continue;
        }
        let rest = &chunk[i + 1..];
        let rest = &rest[..rest.iter().position(starts).unwrap_or(rest.len())];
        if let Some(name) = rest.first() {
            let ty = DeclaredType {
                text: expand_passthrough_decl(&tok.text, rest),
                fields: Vec::new(),
                parts: ctx.add_type(&tok.text, rest),
                line: tok.line,
            };
            out.push((name.text.clone(), ty));
        }
    }
}

fn ends_word(c: char) -> bool {
    " \t\r\n()[]{}<>,*+:|=@".contains(c)
}

/// The names that a type or an expression can be made of.
fn type_words(text: &str) -> impl Iterator<Item = &str> {
    text.split(ends_word).filter(|w| !w.is_empty())
}

/// The names of the variants that an `adt` declares.
fn variants(ty: &DeclaredType) -> impl Iterator<Item = &str> {
    let all = ty.text.strip_prefix("adt ").and_then(|t| t.split_once('='));
    let each = all.into_iter().flat_map(|(_, v)| v.split('|'));
    each.filter_map(|v| type_words(v).next())
}

/// What the source beside an imported module says: its types and the signatures of its functions.
struct Names<'a> {
    types: Vec<(String, DeclaredType)>,
    ctx: SchemaCtx,
    /// The program id of the module, and those of the modules that it imports itself.
    id: String,
    uses: &'a BTreeSet<String>,
}

impl<'a> Names<'a> {
    fn read(text: &str, id: String, uses: &'a BTreeSet<String>) -> Option<Self> {
        let toks = lex_bf2p(text).ok().filter(|t| !t.is_empty())?;
        let chunks = top_chunks(&toks);
        let mut ctx = SchemaCtx::default();
        let types = declared_types(&chunks, &mut ctx);
        for chunk in &chunks {
            ctx.add_fns(chunk);
        }
        Some(Self {
            types,
            ctx,
            id,
            uses,
        })
    }

    fn get(&self, name: &str) -> Option<&DeclaredType> {
        self.types.iter().find(|(n, _)| n == name).map(|(_, t)| t)
    }
}

type Imported<'a> = BTreeMap<&'a str, Names<'a>>;

/// Where the type `word` of the source beside `path` is defined: there, or in a module that it imports as this program does.
fn home<'a>(all: &'a Imported, path: &'a str, word: &str) -> Option<(&'a str, &'a DeclaredType)> {
    let own = &all[path];
    if let Some(ty) = own.get(word) {
        return Some((path, ty));
    }
    let also = all.iter().filter(|(_, n)| own.uses.contains(&n.id));
    also.filter_map(|(p, n)| Some((*p, n.get(word)?))).next()
}

/// A type in the source beside `path`, with `?` before each name that this program can't know.
fn as_known(all: &Imported, path: &str, text: &str) -> String {
    let mut out = String::new();
    for part in text.split_inclusive(ends_word) {
        let word = part.trim_end_matches(ends_word);
        let known = match word {
            "" | "_" => true,
            // In front of its parts: `O<P>`, `(tuple P P)`.
            "O" | "Opt" | "R" | "Res" if out.ends_with('(') => true,
            "tuple" | "sum" | "list" | "map" if out.ends_with('(') => true,
            "O" | "Opt" | "R" | "Res" | "L" | "M" | "P" | "S" if part.ends_with('<') => true,
            _ => {
                word.starts_with('\'')
                    || crate::compact::is_builtin_type(word)
                    || home(all, path, word).is_some()
            }
        };
        out.push_str(if known { "" } else { "?" });
        out.push_str(part);
    }
    out
}

/// Takes over what the sources beside the imported modules say about the types that this program uses: those it names, and
/// those that a function it uses takes or gives. The variant of an `adt` names it only behind `!use "m.bf" *`, and if no type of
/// this program has a variant of that name. One name has to mean one type among them. Returns their definitions.
fn import_names(
    chunks: &[&[PTok]],
    local_fns: &BTreeSet<String>,
    uses: &[UseDirective],
    modules: &BTreeMap<String, Module>,
    sources: &BTreeMap<String, Beside>,
    ctx: &mut SchemaCtx,
    diags: &mut Vec<Diagnostic>,
) -> String {
    let mut all = Imported::new();
    for u in uses {
        let beside = (modules.get(&u.path), sources.get(&u.path));
        if let (Some(module), Some(Beside::Source { text, uses })) = beside {
            if let Some(names) = Names::read(text, module.program_id(), uses) {
                all.insert(&u.path, names);
            }
        }
    }
    let own_types = declared_types(chunks, ctx);
    let own: BTreeMap<&str, &DeclaredType> =
        own_types.iter().map(|(n, t)| (n.as_str(), t)).collect();

    let own_variants: BTreeSet<&str> = own_types.iter().flat_map(|(_, t)| variants(t)).collect();
    let whole = chunks.iter().filter(|c| c[0].text == "!use");
    let whole = whole.filter(|c| c[c.len() - 1].text == "*");
    let whole = whole.filter_map(|c| unquote_str(&c.get(1)?.text));
    let whole: BTreeSet<String> = whole.collect();

    let mut todo: Vec<(&str, &str)> = Vec::new();
    let is_text = |t: &PTok| t.text.starts_with('"') || t.text.starts_with("b\"");
    let is_code = |c: &&&[PTok]| c[0].text != "!use";
    for tok in chunks
        .iter()
        .filter(is_code)
        .flat_map(|c| c.iter())
        .filter(|t| !is_text(t))
    {
        // `.P.x` names a type as well.
        let read = tok.text.strip_prefix('.').and_then(|t| t.split_once('.'));
        let text = read.map_or(tok.text.as_str(), |(rec, _)| rec);
        for word in type_words(text).filter(|w| !own.contains_key(w)) {
            for (path, names) in &all {
                let by_variant = whole.contains(*path) && !own_variants.contains(word);
                let named = names.types.iter();
                let named = named
                    .filter(|(n, t)| n == word || by_variant && variants(t).any(|v| v == word));
                todo.extend(named.map(|(n, _)| (*path, n.as_str())));
            }
        }
        let Some(called) = called(&tok.text).filter(|c| !local_fns.contains(*c)) else {
            continue;
        };
        let from = ctx.imports.get(called);
        if let Some((path, names)) = from.and_then(|(p, _)| all.get_key_value(p.as_str())) {
            if let Some((params, ret)) = names.ctx.fn_sigs.get(called) {
                let types = params.iter().chain([ret]);
                todo.extend(types.flat_map(|t| type_words(t)).map(|w| (*path, w)));
            }
        }
    }
    let mut reached: BTreeMap<&str, BTreeSet<&str>> = BTreeMap::new();
    while let Some((path, word)) = todo.pop() {
        if let Some((at, ty)) = home(&all, path, word) {
            if reached.entry(word).or_default().insert(at) {
                let parts = ty.parts.iter().flat_map(|t| type_words(t));
                todo.extend(parts.map(|w| (at, w)));
            }
        }
    }

    let clash = "give one of them another name";
    for (name, paths) in &reached {
        let first = paths.first().unwrap();
        let ty = own
            .get(name)
            .copied()
            .unwrap_or_else(|| all[first].get(name).unwrap());
        let Some(other) = paths.iter().find(|p| !ty.same(all[*p].get(name).unwrap())) else {
            continue;
        };
        if own.contains_key(name) {
            diags.push(err_at(
                ty.line,
                format!("type '{name}' is defined here and, in another way, in '{other}', which this program uses: {clash}"),
            ));
        } else {
            let line = uses
                .iter()
                .find(|u| u.path == **other)
                .map_or(1, |u| u.line);
            diags.push(err_at(
                line,
                format!("two different types '{name}' are imported, from '{first}' and from '{other}': {clash}"),
            ));
        }
    }

    // The first place where this program needs to know what a type is: not for the names of its fields alone.
    let needed = |name: &str, ty: &DeclaredType| {
        let names_it = |w: &str| w == name || variants(ty).any(|v| v == w);
        let in_chunk = |c: &&[PTok]| {
            let found = c.iter().enumerate().find(|(i, t)| {
                let before = i.checked_sub(1).map_or("", |b| c[b].text.as_str());
                !is_text(t)
                    && !t.text.starts_with("mk@")
                    && !matches!(before, "mk" | "getf" | "upd")
                    && type_words(&t.text).any(names_it)
            });
            found.map(|(_, t)| t.line)
        };
        chunks.iter().filter(is_code).find_map(in_chunk)
    };
    let mut defs = String::new();
    for (path, names) in &all {
        for (name, ty) in &names.types {
            let here = reached.get(name.as_str()).and_then(|p| p.first()) == Some(path);
            let defined = own.get(name.as_str());
            if !here || defined.is_some_and(|t| !t.fields.is_empty()) {
                continue;
            }
            let known = |text: &String| as_known(&all, path, text);
            if let Some(base) = names.ctx.tags.get(name) {
                ctx.tags.entry(name.clone()).or_insert_with(|| known(base));
            }
            if let Some(variants) = names.ctx.adts.get(name) {
                let variants = variants.iter().map(|(v, t)| (v.clone(), known(t)));
                let adt = ctx.adts.entry(name.clone());
                adt.or_insert_with(|| variants.collect());
            }
            let fields = ty.fields.iter().map(|(f, t)| (f.clone(), known(t)));
            let fields: Vec<_> = fields.collect();
            if !fields.is_empty() {
                ctx.recs.insert(name.clone(), RecSchema { fields });
            }
            if defined.is_some() {
                continue;
            }
            // Without all its parts the type has no definition here.
            let parts = known(&ty.parts.join(" "));
            let Some((_, unknown)) = parts.split_once('?') else {
                defs.push_str(&ty.text);
                continue;
            };
            if let Some(line) = needed(name, ty) {
                let part = type_words(unknown).next().unwrap_or("");
                diags.push(err_at(
                    line,
                    format!("type '{name}' is made of '{part}', which isn't known here: '!use' the module that defines it as well"),
                ));
            }
        }
    }
    let imports = ctx.imports.iter().filter(|(s, _)| !local_fns.contains(*s));
    for (sym, (path, _)) in imports {
        let Some(names) = all.get(path.as_str()) else {
            ctx.fn_sigs
                .insert(sym.clone(), (Vec::new(), format!("?@{sym}")));
            continue;
        };
        if let Some((params, ret)) = names.ctx.fn_sigs.get(sym) {
            let sig = (params.clone(), as_known(&all, path, ret));
            ctx.fn_sigs.insert(sym.clone(), sig);
        }
    }
    defs
}

/// Computes an 8-hex-char SHA-256 prefix for bounded `--ai-brief` digests.
pub fn sha256_prefix8(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    format!(
        "{:02x}{:02x}{:02x}{:02x}",
        digest[0], digest[1], digest[2], digest[3]
    )
}
