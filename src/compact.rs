//! Ultra-Dense BAIFAI Compact Wire Format (`.bfc`), Parametric Generics, Named Algebraic
//! Data Types (ADTs), Total Higher-Order Collection Combinators (`range`, `map`, `fold`, `filter`),
//! and Total Zero-Crash Saturating Arithmetic Intrinsics (`sadd`, `ssub`, `smul`, `sdiv_or`, `smod_or`, `clamp`).
//!
//! Compiles directly into canonical content-addressed `.bf` v2 Flat-SSA IR with zero runtime
//! boxing overhead, and losslessly disassembles any `.bf` module (`module_to_compact_wire`).

use crate::diagnostic::Diagnostic;
use crate::genes::LoadedGene;
use crate::ir::{
    effect_names, BranchTarget, CallTarget, Effect, Effects, Inst, InstOp, Module, Node, NodeId,
    NodeKind, Operand, Region, Terminator, TestMocks, Type, TypeBudget, MAX_MODULE_TYPE_PARTS,
    MAX_TYPE_PARTS,
};
use crate::wire::{
    bytes_to_hex, hex_to_bytes, integrate_raw_nodes, RawBlock, RawCallTarget, RawInst, RawInstOp,
    RawNode, RawRegion,
};
use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};

// ============================================================================
// 1. Lexer & S-Expression / Prefix Token Tree
// ============================================================================

#[derive(Clone, Copy, Debug, Default)]
struct Span {
    line: usize,
    col: usize,
    // Absolute UTF-8 offsets cannot be recovered from display columns.
    byte: usize,
}

#[derive(Clone, Debug)]
enum TokKind {
    LParen,
    RParen,
    LBracket,
    RBracket,
    LBrace,
    RBrace,
    PostfixTry,
    Str(String),
    Bytes(Vec<u8>),
    Sym(String),
}

#[derive(Clone, Debug)]
struct Tok {
    kind: TokKind,
    span: Span,
}

fn syntax_err(span: Span, msg: impl Into<String>) -> Diagnostic {
    Diagnostic::error(
        "E_COMPACT_SYNTAX",
        format!("line {}, col {}: {}", span.line, span.col, msg.into()),
    )
}

/// The error for types that are too large, at the expression or declaration that needs them.
fn size_err(span: Span, error: Diagnostic) -> Diagnostic {
    let message = format!("line {}, col {}: {}", span.line, span.col, error.message);
    Diagnostic::error(error.code.as_str(), message)
}

fn coded_err(code: &str, span: Span, msg: impl std::fmt::Display) -> Diagnostic {
    let message = format!("line {}, col {}: {msg}", span.line, span.col);
    Diagnostic::error(code, message)
}

/// Every word that an expression can start with. `tests/guide.py` compares them with the operators that
/// `toolchain/compact.bfc` takes, and with its own list.
const OPERATORS: &str = "\
    ! != % & * + - / < << <= == > >= >> >>> ? add and assert b2i band bi bi* bi+ bi- bi< bi<= \
    bi== bi> bi>= bi_add bi_cmp bi_eq bi_from_i64 bi_ge bi_gt bi_le bi_lt bi_mul bi_neg bi_sub \
    bi_to_str bit_and bit_or bit_xor bits bor bxor byte_at bytes_concat bytes_from_u8_list \
    bytes_len bytes_rep bytes_slice bytes_to_str call call_inst call_scc call_self cas case cata \
    cfg clamp clock_now copy ctor div do emit eq err field field_offset filter fold fold_adt \
    foldi fs_read fs_remove fs_rename fs_write ge get_or gt hole i64_to_str if inj lane4 le let list \
    list_filter list_fold list_get list_len list_map list_new list_of list_push list_range \
    list_scan list_set list_tabulate lt map map_del map_get map_keys map_len map_new map_put \
    match match_adt mod mul mul_shr mul_shr_q12 ne neg net_call newer none not ok or pack4 pipe \
    proj putbits putfield rand_i64 range rescale sadd scan sdiv_or sel shl shr smod_or smul some \
    ssub str_concat str_len str_slice str_to_bytes sub swar_add4_sat swar_dot4 swar_lerp4 \
    tabulate try tup txn txn_reason txn_result u8_list_to_bytes unp untag ushr w* w+ w- wadd wmul \
    wsub | |>";

/// What an `alias` can't do.
const NO_FUNCTION: &str = "an alias names a function, as in 'alias h = @g': write 'type' for a type, and a function without parameters for a constant";

/// The compiler numbers the functions that call each other, and a source has only their names.
pub(crate) const NO_CALL_SCC: &str =
    "'call_scc' can't be written in a source: call the function by its name, as in '(@name …)'";

/// Whether a name alone, without brackets, already stands for a value.
fn is_value_word(name: &str) -> bool {
    matches!(name, "true" | "false" | "null" | "unit" | "none")
        || name.starts_with(['$', '%', '^'])
        || parse_compact_i64_literal(name).is_some()
}

/// A binding of a name that already has a meaning would be ignored: the name keeps that meaning.
fn check_binder(name: &str, span: Span) -> Result<(), Diagnostic> {
    if is_value_word(name) {
        return Err(coded_err(
            "E_RESERVED_NAME",
            span,
            format!("'{name}' can't be bound: it already has a meaning, so the new value would never be read"),
        ));
    }
    Ok(())
}

fn literal_of(op: &Operand) -> Option<i64> {
    match op {
        Operand::I64(n) => Some(*n),
        _ => None,
    }
}

/// A number in the source that doesn't fit its place would be cut or replaced without a word.
fn check_range(number: Option<i64>, low: i64, high: i64, span: Span) -> Result<(), Diagnostic> {
    if number.is_some_and(|n| n < low || n > high) {
        return Err(syntax_err(span, format!("integer outside {low} to {high}")));
    }
    Ok(())
}

/// The name of a function or test that would mean something else behind `@`.
fn check_callable(name: &str, what: &str, span: Span) -> Result<(), Diagnostic> {
    let why = if name == "self" {
        "(@self …) calls the function it stands in".to_owned()
    } else if name.starts_with('#') {
        "'#' starts a content id".to_owned()
    } else if name.starts_with('@') {
        let bare = name.trim_start_matches('@');
        format!("write '{bare}', because '@' stands only in front of a call")
    } else {
        return Ok(());
    };
    Err(coded_err(
        "E_RESERVED_NAME",
        span,
        format!("'{name}' can't name a {what}: {why}"),
    ))
}

/// Whether `(@name …)` is the call of a function that has this name.
pub(crate) fn is_one_word(name: &str) -> bool {
    let call = format!("@{name}");
    let word = lex_compact(&call);
    !name.is_empty()
        && word.is_ok_and(
            |toks| matches!(toks.as_slice(), [Tok { kind: TokKind::Sym(word), .. }] if *word == call),
        )
}

/// Whether the word `name` means something else already. `none` alone is a value, and `@none` a function.
pub(crate) fn has_meaning(name: &str, of_function: bool) -> bool {
    name.starts_with(['@', '#'])
        || name.starts_with("unaliased#")
        || of_function && name != "none" && is_value_word(name)
}

/// Of two values with one name in a pattern the first would never be read.
fn check_twice(names: &[String], name: &str, span: Span) -> Result<(), Diagnostic> {
    if name != "_" && names.iter().any(|other| other == name) {
        return Err(syntax_err(
            span,
            format!("'{name}' stands twice in one pattern"),
        ));
    }
    Ok(())
}

/// `src[start..end]` is a comment behind code. In many languages the next statement stands there, and here it would be lost, so such a comment
/// needs a blank before its `;`, starts with no bracket and with nothing that looks like code. Gives the word that breaks this rule.
/// The strict form knows no `req`, `ret` or `%name = …`.
pub(crate) fn code_in_comment(src: &str, start: usize, end: usize, strict: bool) -> Option<&str> {
    let blank = [' ', '\t', '\r', '\n'];
    let text = src[start..end].trim_start_matches(';').trim_matches(blank);
    let word = text.split(blank).next().filter(|word| !word.is_empty())?;
    if !src[..start].ends_with(blank) || word.starts_with(['(', '[', '{']) {
        return Some(word);
    }
    let rest = text[word.len()..].trim_start_matches(blank);
    let closed = text.ends_with(')');
    // what follows the name of a declaration and its `[…]`
    let name = rest.find(['(', ':', '[', '=', ' ', '\t']).unwrap_or(0);
    let mut behind = if name > 0 { &rest[name..] } else { "" };
    if behind.starts_with('[') {
        behind = behind.split_once(']').map_or("", |(_, after)| after);
    }
    let next = behind.trim_start_matches(blank);
    let is = next.strip_prefix('=').map(|b| b.trim_start_matches(blank));
    // A clause: its sign, then an expression.
    let clause = text.strip_prefix(['?', '!', '~']).is_some_and(|after| {
        let after = after.trim_start_matches(blank);
        after.starts_with(['(', '[', '{', '$', '^', '%'])
    });
    if clause {
        return Some(&text[..1]);
    }
    if text.starts_with("eff(") {
        return Some("eff");
    }
    let code = match word {
        "fn" => {
            let short = next
                .strip_prefix(|c: char| c.is_ascii_digit())
                .unwrap_or("");
            behind.starts_with('(')
                || next.starts_with('(') && next.contains("->")
                || short.trim_start_matches(blank).starts_with([':', '='])
        }
        "test" => {
            let body = is.is_some_and(|b| b.starts_with('('));
            closed && (body || [":", "eff(", "mocks("].iter().any(|s| next.starts_with(s)))
        }
        "adt" | "type" | "alias" => is.is_some_and(|b| !b.is_empty()),
        "packed" | "bitstruct" => behind.starts_with('(') && behind.contains(' ') && closed,
        "pre" | "post" | "dec" | "emit" => {
            // `post (see below)` is a remark: a clause reads a parameter or the result.
            let reads = !strict || word == "emit" || rest.contains('$');
            reads && rest.starts_with(['(', '$', '%', '<', '>', '=', '!', '&', '|', '"'])
        }
        "req" | "ret" => !strict && !rest.is_empty(),
        "!fn" | "!test" | "!rec" | "!tbl" | "!tag" | "!use" | "!type" | "!adt" | "!codec"
        | "!fsm" | "!packed" | "!bitstruct" | "!alias" => !rest.is_empty(),
        _ => !strict && word.starts_with('%') && word.len() > 1 && rest.starts_with("= "),
    };
    code.then_some(word)
}

/// A comment behind code in the open field list of a `packed` or a `bitstruct`. A name with a field type, or in a `bitstruct` with two numbers,
/// would be a field that is lost. `a u8 flag` and `bits 0 to 7` are remarks.
pub(crate) fn field_in_comment<'a>(list: &str, comment: &'a str) -> Option<&'a str> {
    let bare = |word: &'a str| word.trim_end_matches([')', ',', ';']);
    let is_number = |word| parse_compact_i64_literal(bare(word)).is_some();
    let is_type = |word| {
        let width = bare(word).strip_prefix(['u', 'i']).unwrap_or_default();
        bare(word) == "B" || !width.is_empty() && width.bytes().all(|b| b.is_ascii_digit())
    };
    let words = comment
        .trim_start_matches(';')
        .split([' ', '\t', '\r', '\n']);
    let mut words = words.filter(|w| !w.is_empty());
    let (name, kind) = (words.next()?, words.next()?);
    let (third, fourth) = (words.next(), words.next());
    let goes_on = |next: &str| !next.starts_with(|c: char| c.is_ascii_punctuation() && c != '_');
    let remark = bare(kind) == kind && third.is_some_and(goes_on) && !fourth.is_some_and(is_type);
    let numbers = list == "bitstruct" && is_number(kind) && third.is_some_and(is_number);
    (numbers || is_type(kind) && !remark).then_some(name)
}

/// Parses decimal, hexadecimal (`0x`/`-0x`, including unsigned 64-bit bit-pattern literals up to `0xffff_ffff_ffff_ffff`),
/// and binary (`0b`/`-0b`) integer literals with optional `_` digit separators.
/// A leading `+` belongs to no number.
pub fn parse_compact_i64_literal(s: &str) -> Option<i64> {
    if s.is_empty() || s.starts_with('_') || s.ends_with('_') || s.starts_with('+') {
        return None;
    }
    let parse_radix_u64 = |digits: &str, radix: u32| -> Option<u64> {
        if digits.is_empty() || digits.starts_with('_') || digits.ends_with('_') {
            return None;
        }
        let mut clean = String::with_capacity(digits.len());
        for ch in digits.chars() {
            if ch == '_' {
                continue;
            }
            if !ch.is_digit(radix) {
                return None;
            }
            clean.push(ch);
        }
        if clean.is_empty() {
            return None;
        }
        u64::from_str_radix(&clean, radix).ok()
    };

    if let Some(hex) = s.strip_prefix("0x").or_else(|| s.strip_prefix("0X")) {
        return parse_radix_u64(hex, 16).map(|u| u as i64);
    }
    if let Some(hex) = s.strip_prefix("-0x").or_else(|| s.strip_prefix("-0X")) {
        let u = parse_radix_u64(hex, 16)?;
        if u == (i64::MIN as u64) {
            return Some(i64::MIN);
        }
        return i64::try_from(u).ok()?.checked_neg();
    }
    if let Some(bin) = s.strip_prefix("0b").or_else(|| s.strip_prefix("0B")) {
        return parse_radix_u64(bin, 2).map(|u| u as i64);
    }
    if let Some(bin) = s.strip_prefix("-0b").or_else(|| s.strip_prefix("-0B")) {
        let u = parse_radix_u64(bin, 2)?;
        if u == (i64::MIN as u64) {
            return Some(i64::MIN);
        }
        return i64::try_from(u).ok()?.checked_neg();
    }
    if s.contains('_') {
        let (neg, rest) = match s.strip_prefix('-') {
            Some(r) => (true, r),
            None => (false, s),
        };
        if rest.is_empty() || rest.starts_with('_') || rest.ends_with('_') {
            return None;
        }
        let mut clean = String::with_capacity(s.len());
        if neg {
            clean.push('-');
        }
        for ch in rest.chars() {
            if ch == '_' {
                continue;
            }
            if !ch.is_ascii_digit() {
                return None;
            }
            clean.push(ch);
        }
        return clean.parse::<i64>().ok();
    }
    s.parse::<i64>().ok()
}

/// A number behind `$`, `^`, `%`, `b` or `.`: digits only, no sign.
fn parse_u32_lit(s: &str) -> Option<u32> {
    s.bytes()
        .all(|b| b.is_ascii_digit())
        .then(|| s.parse().ok())
        .flatten()
}

/// White space in the source. A form feed or a no-break space is part of a word, as in `toolchain/compact.bfc`.
fn is_space(b: u8) -> bool {
    matches!(b, b' ' | b'\t' | b'\n' | b'\r')
}

fn trim_space(s: &str) -> &str {
    s.trim_matches([' ', '\t', '\n', '\r'])
}

/// Only a line feed ends a line. Behind a carriage return alone, a comment would go on where an editor shows a new line.
fn check_line_ends(src: &str) -> Result<(), Diagnostic> {
    let bytes = src.as_bytes();
    let alone = |at: &usize| bytes[*at] == b'\r' && bytes.get(at + 1) != Some(&b'\n');
    let Some(byte) = (0..bytes.len()).find(alone) else {
        return Ok(());
    };
    let before = &src[..byte];
    let start = before.rfind('\n').map_or(0, |at| at + 1);
    let span = Span {
        line: 1 + before.matches('\n').count(),
        col: 1 + before[start..].chars().count(),
        byte,
    };
    Err(syntax_err(
        span,
        "a carriage return alone ends no line: write a line feed, or '\\r' inside a text",
    ))
}

/// What stops the reading of a `.bfc` source at its words, if anything does.
pub(crate) fn error_in_words(src: &str) -> Option<Diagnostic> {
    lex_compact(src).err()
}

fn lex_compact(src: &str) -> Result<Vec<Tok>, Diagnostic> {
    check_line_ends(src)?;
    let bytes = src.as_bytes();
    let mut pos = 0usize;
    let mut line = 1usize;
    let mut col = 1usize;
    let mut out: Vec<Tok> = Vec::new();
    // How many round brackets are open, and the first of them.
    let (mut open, mut outer) = (0usize, 0usize);

    while pos < bytes.len() {
        let c = bytes[pos];
        if c == b'\n' {
            pos += 1;
            line += 1;
            col = 1;
            continue;
        }
        if is_space(c) {
            pos += 1;
            col += 1;
            continue;
        }
        let span = Span {
            line,
            col,
            byte: pos,
        };
        // `;` line comment
        if c == b';' {
            while pos < bytes.len() && bytes[pos] != b'\n' {
                pos += 1;
            }
            if out.last().is_some_and(|t| t.span.line == line) {
                let word_at = |i: usize| match out.get(i).map(|t| &t.kind) {
                    Some(TokKind::Sym(s)) => s.as_str(),
                    _ => "",
                };
                // `packed Name(…)`, `bitstruct Name(…)` or `(bitstruct Name …)`
                let list = [outer.wrapping_sub(2), outer + 1].map(word_at);
                let list = list
                    .into_iter()
                    .find(|w| matches!(*w, "packed" | "bitstruct"));
                let field = list.filter(|_| open > 0);
                let word = code_in_comment(src, span.byte, pos, true)
                    .or_else(|| field_in_comment(field?, &src[span.byte..pos]));
                if let Some(word) = word {
                    return Err(syntax_err(
                        span,
                        format!("'{word}' behind ';' is a comment: put it on a line of its own"),
                    ));
                }
            }
            continue;
        }
        match c {
            b'(' => {
                if open == 0 {
                    outer = out.len();
                }
                open += 1;
                out.push(Tok {
                    kind: TokKind::LParen,
                    span,
                });
                pos += 1;
                col += 1;
            }
            b')' => {
                open = open.saturating_sub(1);
                out.push(Tok {
                    kind: TokKind::RParen,
                    span,
                });
                pos += 1;
                col += 1;
                while pos < bytes.len() && bytes[pos] == b'?' {
                    out.push(Tok {
                        kind: TokKind::PostfixTry,
                        span: Span {
                            line,
                            col,
                            byte: pos,
                        },
                    });
                    pos += 1;
                    col += 1;
                }
            }
            b'[' => {
                out.push(Tok {
                    kind: TokKind::LBracket,
                    span,
                });
                pos += 1;
                col += 1;
            }
            b']' => {
                out.push(Tok {
                    kind: TokKind::RBracket,
                    span,
                });
                pos += 1;
                col += 1;
                while pos < bytes.len() && bytes[pos] == b'?' {
                    out.push(Tok {
                        kind: TokKind::PostfixTry,
                        span: Span {
                            line,
                            col,
                            byte: pos,
                        },
                    });
                    pos += 1;
                    col += 1;
                }
            }
            b'{' => {
                out.push(Tok {
                    kind: TokKind::LBrace,
                    span,
                });
                pos += 1;
                col += 1;
            }
            b'}' => {
                out.push(Tok {
                    kind: TokKind::RBrace,
                    span,
                });
                pos += 1;
                col += 1;
            }
            b'b' if pos + 1 < bytes.len() && bytes[pos + 1] == b'"' => {
                pos += 2;
                col += 2;
                let start = pos;
                while pos < bytes.len() && bytes[pos] != b'"' {
                    if bytes[pos] == b'\n' {
                        return Err(syntax_err(span, "unterminated byte literal b\"...\""));
                    }
                    pos += 1;
                    col += 1;
                }
                if pos >= bytes.len() {
                    return Err(syntax_err(span, "unterminated byte literal b\"...\""));
                }
                let hex_str = &src[start..pos];
                pos += 1;
                col += 1;
                let decoded = bytes_literal(hex_str).map_err(|e| syntax_err(span, e))?;
                out.push(Tok {
                    kind: TokKind::Bytes(decoded),
                    span,
                });
            }
            b'"' => {
                pos += 1;
                col += 1;
                let mut s = String::new();
                let mut closed = false;
                while pos < src.len() {
                    let ch = src[pos..].chars().next().unwrap();
                    let ch_len = ch.len_utf8();
                    pos += ch_len;
                    if ch == '\n' {
                        line += 1;
                        col = 1;
                    } else {
                        col += 1;
                    }
                    if ch == '"' {
                        closed = true;
                        break;
                    }
                    if ch == '\\' {
                        if pos >= src.len() {
                            return Err(syntax_err(span, "unterminated string escape"));
                        }
                        let esc = src[pos..].chars().next().unwrap();
                        pos += esc.len_utf8();
                        col += 1;
                        match esc {
                            'n' => s.push('\n'),
                            'r' => s.push('\r'),
                            't' => s.push('\t'),
                            '\\' => s.push('\\'),
                            '"' => s.push('"'),
                            '0' => s.push('\0'),
                            other => {
                                return Err(syntax_err(
                                    span,
                                    format!("unsupported string escape '\\{other}'"),
                                ))
                            }
                        }
                    } else {
                        s.push(ch);
                    }
                }
                if !closed {
                    return Err(syntax_err(span, "unterminated string literal"));
                }
                out.push(Tok {
                    kind: TokKind::Str(s),
                    span,
                });
            }
            b'-' if pos + 1 < bytes.len() && bytes[pos + 1] == b'>' => {
                out.push(Tok {
                    kind: TokKind::Sym("->".to_owned()),
                    span,
                });
                pos += 2;
                col += 2;
            }
            b':' if pos + 1 >= bytes.len() || bytes[pos + 1] != b':' => {
                out.push(Tok {
                    kind: TokKind::Sym(":".to_owned()),
                    span,
                });
                pos += 1;
                col += 1;
            }
            _ => {
                let start = pos;
                while pos < bytes.len() {
                    let b = bytes[pos];
                    if is_space(b)
                        || matches!(b, b'(' | b')' | b'[' | b']' | b'{' | b'}' | b'"' | b';')
                    {
                        break;
                    }
                    if b == b':' {
                        if pos + 1 < bytes.len() && bytes[pos + 1] == b':' {
                            pos += 2;
                            continue;
                        }
                        break;
                    }
                    if b == b'-' && pos > start && pos + 1 < bytes.len() && bytes[pos + 1] == b'>' {
                        break;
                    }
                    pos += 1;
                }
                let raw_sym = &src[start..pos];
                col += raw_sym.chars().count();
                let mut base_sym = raw_sym;
                let mut try_count = 0usize;
                while base_sym.len() > 1 && base_sym.ends_with('?') {
                    base_sym = &base_sym[..base_sym.len() - 1];
                    try_count += 1;
                }
                if base_sym == "@" {
                    return Err(syntax_err(
                        span,
                        "'@' needs the name of a function right behind it, as in '(@f …)'",
                    ));
                }
                out.push(Tok {
                    kind: TokKind::Sym(base_sym.to_owned()),
                    span,
                });
                for k in 0..try_count {
                    out.push(Tok {
                        kind: TokKind::PostfixTry,
                        span: Span {
                            line,
                            col: span.col + base_sym.chars().count() + k,
                            byte: start + base_sym.len() + k,
                        },
                    });
                }
            }
        }
    }
    Ok(out)
}

/// The bytes that `b"…"` stands for: hexadecimal digits, and no text as in other languages.
fn bytes_literal(hex: &str) -> Result<Vec<u8>, String> {
    if hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        return hex_to_bytes(hex);
    }
    let shown = if hex.chars().count() > 60 { "…" } else { hex };
    Err(format!("invalid hex byte in '{shown}': write two hexadecimal digits for each byte, as in b\"00ff\", or (str_to_bytes \"{shown}\") for text"))
}

/// Outside brackets, `I=` is a type with the sign behind it, `P=A` a name, a sign and a type, and `Red|Green` in an `adt` two variants.
/// A name that is followed as names are, by `:`, `=` or an effect, and the name of a function stay whole.
fn split_signs(toks: Vec<Tok>) -> Vec<Tok> {
    let word = |i: usize| match toks.get(i).map(|t| &t.kind) {
        Some(TokKind::Sym(s)) => s.as_str(),
        _ => "",
    };
    let mut out = Vec::with_capacity(toks.len());
    let (mut open, mut variants) = (0usize, false);
    for (i, tok) in toks.iter().enumerate() {
        match &tok.kind {
            TokKind::LParen | TokKind::LBracket | TokKind::LBrace => open += 1,
            TokKind::RParen | TokKind::RBracket | TokKind::RBrace => open = open.saturating_sub(1),
            _ => {}
        }
        let text = word(i);
        if open > 0 || text.len() < 2 {
            out.push(tok.clone());
            continue;
        }
        if matches!(
            text,
            "adt" | "type" | "packed" | "bitstruct" | "fn" | "test" | "alias"
        ) {
            variants = text == "adt";
        }
        let whole = matches!(text, "==" | "!=" | "<=" | ">=")
            || i > 0 && word(i - 1) == "fn"
            || matches!(word(i + 1), ":" | "=" | "body" | "eff" | "mocks");
        let mut from = 0;
        for (at, c) in text.char_indices() {
            if whole || c != '=' && !(variants && c == '|') {
                continue;
            }
            out.extend((from < at).then(|| part_of(tok, &text[..from], &text[from..at])));
            out.push(part_of(tok, &text[..at], &text[at..=at]));
            from = at + 1;
        }
        out.extend((from < text.len()).then(|| part_of(tok, &text[..from], &text[from..])));
    }
    out
}

/// The part `text` of a word, behind the part `before`.
fn part_of(tok: &Tok, before: &str, text: &str) -> Tok {
    Tok {
        kind: TokKind::Sym(text.to_owned()),
        span: Span {
            line: tok.span.line,
            col: tok.span.col + before.chars().count(),
            byte: tok.span.byte + before.len(),
        },
    }
}

#[derive(Clone, Debug)]
enum Form {
    Sym(String, Span),
    Str(String, Span),
    Bytes(Vec<u8>, Span),
    Paren(Vec<Form>, Span),
    Bracket(Vec<Form>, Span),
    Brace(Vec<Form>, Span),
}

impl Form {
    fn span(&self) -> Span {
        match self {
            Self::Sym(_, s)
            | Self::Str(_, s)
            | Self::Bytes(_, s)
            | Self::Paren(_, s)
            | Self::Bracket(_, s)
            | Self::Brace(_, s) => *s,
        }
    }

    fn as_sym(&self) -> Option<&str> {
        match self {
            Self::Sym(s, _) => Some(s.as_str()),
            _ => None,
        }
    }

    /// Whether both say the same, wherever they stand.
    fn is_like(&self, other: &Self) -> bool {
        match (self, other) {
            (Self::Sym(a, _), Self::Sym(b, _)) | (Self::Str(a, _), Self::Str(b, _)) => a == b,
            (Self::Bytes(a, _), Self::Bytes(b, _)) => a == b,
            (Self::Paren(a, _), Self::Paren(b, _))
            | (Self::Bracket(a, _), Self::Bracket(b, _))
            | (Self::Brace(a, _), Self::Brace(b, _)) => {
                a.len() == b.len() && a.iter().zip(b).all(|(a, b)| a.is_like(b))
            }
            _ => false,
        }
    }

    fn mentions(&self, word: &str) -> bool {
        match self {
            Self::Sym(s, _) => s == word,
            Self::Paren(items, _) | Self::Bracket(items, _) | Self::Brace(items, _) => {
                items.iter().any(|item| item.mentions(word))
            }
            Self::Str(..) | Self::Bytes(..) => false,
        }
    }
}

struct FormReader {
    toks: Vec<Tok>,
    pos: usize,
}

impl FormReader {
    fn new(toks: Vec<Tok>) -> Self {
        Self { toks, pos: 0 }
    }

    fn peek(&self) -> Option<&Tok> {
        self.toks.get(self.pos)
    }

    fn peek_sym(&self) -> Option<&str> {
        match &self.peek()?.kind {
            TokKind::Sym(s) => Some(s.as_str()),
            _ => None,
        }
    }

    fn eof_span(&self) -> Span {
        self.toks.last().map(|t| t.span).unwrap_or(Span {
            line: 1,
            col: 1,
            byte: 0,
        })
    }

    fn next_form(&mut self) -> Result<Form, Diagnostic> {
        let Some(tok) = self.toks.get(self.pos).cloned() else {
            return Err(syntax_err(self.eof_span(), "unexpected end of .bfc input"));
        };
        self.pos += 1;
        let mut form = match tok.kind {
            TokKind::Sym(s) => Form::Sym(s, tok.span),
            TokKind::Str(s) => Form::Str(s, tok.span),
            TokKind::Bytes(b) => Form::Bytes(b, tok.span),
            TokKind::LParen => {
                let mut items = Vec::new();
                loop {
                    let Some(p) = self.peek() else {
                        return Err(syntax_err(tok.span, "unclosed '('"));
                    };
                    if matches!(p.kind, TokKind::RParen) {
                        self.pos += 1;
                        break;
                    }
                    items.push(self.next_form()?);
                }
                Form::Paren(items, tok.span)
            }
            TokKind::LBracket => {
                let mut items = Vec::new();
                loop {
                    let Some(p) = self.peek() else {
                        return Err(syntax_err(tok.span, "unclosed '['"));
                    };
                    if matches!(p.kind, TokKind::RBracket) {
                        self.pos += 1;
                        break;
                    }
                    items.push(self.next_form()?);
                }
                Form::Bracket(items, tok.span)
            }
            TokKind::LBrace => {
                let mut items = Vec::new();
                loop {
                    let Some(p) = self.peek() else {
                        return Err(syntax_err(tok.span, "unclosed '{'"));
                    };
                    if matches!(p.kind, TokKind::RBrace) {
                        self.pos += 1;
                        break;
                    }
                    items.push(self.next_form()?);
                }
                Form::Brace(items, tok.span)
            }
            TokKind::PostfixTry => {
                return Err(syntax_err(
                    tok.span,
                    "unexpected '?' without preceding expression",
                ))
            }
            TokKind::RParen => return Err(syntax_err(tok.span, "unexpected ')'")),
            TokKind::RBracket => return Err(syntax_err(tok.span, "unexpected ']'")),
            TokKind::RBrace => return Err(syntax_err(tok.span, "unexpected '}'")),
        };
        while matches!(self.peek().map(|t| &t.kind), Some(TokKind::PostfixTry)) {
            let qsp = self.toks[self.pos].span;
            self.pos += 1;
            form = Form::Paren(vec![Form::Sym("try".to_owned(), qsp), form], qsp);
        }
        Ok(form)
    }

    fn expect_sym(&mut self, what: &str) -> Result<(String, Span), Diagnostic> {
        match self.next_form()? {
            Form::Sym(s, sp) => Ok((s, sp)),
            other => Err(syntax_err(other.span(), format!("expected {what}"))),
        }
    }

    fn eat_sym(&mut self, target: &str) -> bool {
        if self.peek_sym() == Some(target) {
            self.pos += 1;
            true
        } else {
            false
        }
    }
}

// ============================================================================
// 2. Parametric Type Expressions, Type Aliases, and Named ADTs
// ============================================================================

#[derive(Clone, Debug, PartialEq, Eq)]
enum CType {
    Unit,
    Bool,
    I64,
    Bytes,
    Str,
    Name(String),
    Tuple(Vec<CType>),
    Sum(Vec<CType>),
    List(Box<CType>),
    Map(Box<CType>, Box<CType>),
    App(String, Vec<CType>),
}

impl CType {
    /// For a type that the source doesn't tell.
    fn nameless() -> Self {
        Self::Name(String::new())
    }

    /// A sum, where the source doesn't say whether its type is declared.
    fn unclear_sum(parts: Vec<Self>) -> Self {
        Self::App(String::new(), parts)
    }

    fn list_of(item: Self) -> Self {
        Self::List(Box::new(item))
    }

    fn told(self) -> Option<Self> {
        (self != Self::nameless()).then_some(self)
    }

    fn subst(&self, env: &BTreeMap<String, CType>) -> Self {
        match self {
            Self::Unit | Self::Bool | Self::I64 | Self::Bytes | Self::Str => self.clone(),
            Self::Name(n) => env.get(n).cloned().unwrap_or_else(|| Self::Name(n.clone())),
            Self::Tuple(xs) => Self::Tuple(xs.iter().map(|x| x.subst(env)).collect()),
            Self::Sum(xs) => Self::Sum(xs.iter().map(|x| x.subst(env)).collect()),
            Self::List(x) => Self::List(Box::new(x.subst(env))),
            Self::Map(k, v) => Self::Map(Box::new(k.subst(env)), Box::new(v.subst(env))),
            Self::App(head, args) => {
                Self::App(head.clone(), args.iter().map(|a| a.subst(env)).collect())
            }
        }
    }
}

#[derive(Clone, Debug)]
struct AdtDef {
    name: String,
    tparams: Vec<String>,
    variants: Vec<(String, CType)>,
    span: Span,
}

#[derive(Clone, Debug)]
struct TypeAliasDef {
    tparams: Vec<String>,
    body: CType,
    span: Span,
}

#[derive(Clone, Debug)]
enum RecVariantShape {
    Unit,
    Single { is_rec: bool },
    Tuple { fields: Vec<(bool, Type)> },
}

/// The types of several fields for a reader who has `own` where the type refers to itself.
fn seen_fields(fields: &[(bool, Type)], own: &Type) -> Vec<Type> {
    let seen = |(is_rec, ty): &(bool, Type)| if *is_rec { own } else { ty }.clone();
    fields.iter().map(seen).collect()
}

#[derive(Clone, Debug)]
struct RecAdtMeta {
    name: String,
    variants: Vec<(String, RecVariantShape)>,
    slot_sum_ty: Type,
    arena_list_ty: Type,
}

impl RecAdtMeta {
    /// Whether both types refer to themselves in the same fields. Then a value of one can be read as the other.
    fn same_fields(&self, other: &Self) -> bool {
        let own = |rec: &Self| -> Vec<Vec<bool>> {
            let fields = |(_, shape): &(String, RecVariantShape)| match shape {
                RecVariantShape::Unit => vec![],
                RecVariantShape::Single { is_rec } => vec![*is_rec],
                RecVariantShape::Tuple { fields } => fields.iter().map(|(rec, _)| *rec).collect(),
            };
            rec.variants.iter().map(fields).collect()
        };
        own(self) == own(other)
    }
}

fn ctype_mentions_name(cty: &CType, target: &str) -> bool {
    match cty {
        CType::Name(n) => n == target,
        CType::Tuple(xs) | CType::Sum(xs) => xs.iter().any(|x| ctype_mentions_name(x, target)),
        CType::List(x) => ctype_mentions_name(x, target),
        CType::Map(k, v) => ctype_mentions_name(k, target) || ctype_mentions_name(v, target),
        CType::App(h, xs) => h == target || xs.iter().any(|x| ctype_mentions_name(x, target)),
        _ => false,
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum FieldKind {
    Boolean,
    Unsigned,
    Signed,
}

#[derive(Clone, Copy, Eq, PartialEq)]
enum TransactionOutput {
    Word,
    Status,
    Reason,
}

#[derive(Clone, Copy, Debug)]
struct PackedField {
    offset: u32,
    width: u32,
    kind: FieldKind,
    /// Its number in the declaration, from 0.
    place: u32,
}

impl PackedField {
    fn ty(self) -> Type {
        match self.kind {
            FieldKind::Boolean => Type::Bool,
            _ => Type::I64,
        }
    }

    fn parse(ty: &Form, offset: u32, place: usize) -> Result<Self, Diagnostic> {
        let invalid = || {
            syntax_err(
                ty.span(),
                "expected packed field type B, u1..u63 or i1..i64",
            )
        };
        let name = ty.as_sym().ok_or_else(invalid)?;
        let (kind, width) = if name == "B" {
            (FieldKind::Boolean, 1)
        } else {
            let (kind, digits, max) = if let Some(n) = name.strip_prefix('u') {
                (FieldKind::Unsigned, n, 63)
            } else if let Some(n) = name.strip_prefix('i') {
                (FieldKind::Signed, n, 64)
            } else {
                return Err(invalid());
            };
            let width = digits.parse::<u32>().map_err(|_| invalid())?;
            if width == 0 || width > max || width.to_string() != digits {
                return Err(invalid());
            }
            (kind, width)
        };
        if width > 64 - offset {
            return Err(syntax_err(ty.span(), "packed record exceeds 64 bits"));
        }
        Ok(Self {
            offset,
            width,
            kind,
            place: place as u32,
        })
    }

    fn mask(self) -> u64 {
        u64::MAX >> (64 - self.width)
    }

    fn fits(self, value: i64) -> bool {
        match self.kind {
            FieldKind::Unsigned => value >= 0 && value as u64 <= self.mask(),
            FieldKind::Signed => {
                let shift = 64 - self.width;
                (value << shift) >> shift == value
            }
            FieldKind::Boolean => value == 0 || value == 1,
        }
    }

    /// A number in the source that is too wide for its field would lose its high bits.
    fn check_literal(self, value: &Operand, span: Span) -> Result<(), Diagnostic> {
        match value {
            Operand::I64(n) if !self.fits(*n) => {
                Err(syntax_err(span, "integer outside packed field range"))
            }
            _ => Ok(()),
        }
    }
}

/// In an expression such a name would mean the operator or the value, and in a pattern the variant.
fn check_variant_name(name: &str, span: Span) -> Result<(), Diagnostic> {
    if matches!(name, "some" | "ok" | "err" | "_")
        || name.starts_with(['@', '#', '.'])
        || is_value_word(name)
        || OPERATORS.split(' ').any(|word| word == name)
    {
        return Err(coded_err(
            "E_RESERVED_NAME",
            span,
            format!("'{name}' can't name a variant: it already has a meaning"),
        ));
    }
    Ok(())
}

/// A value doesn't carry the name of its type. `?` returns the first of two variants early, and the built-in operators
/// give the error, or nothing, first.
fn check_variant_order(def: &AdtDef) -> Result<(), Diagnostic> {
    let [(first, _), (second, _)] = def.variants.as_slice() else {
        return Ok(());
    };
    let is = |name: &str, words: [&str; 2]| words.iter().any(|w| name.eq_ignore_ascii_case(w));
    let last = ["some", "ok"];
    let early = ["none", "err"];
    let (name, place, both) = if is(first, last) {
        (first, "second", is(second, last))
    } else if is(second, early) {
        (second, "first", is(first, early))
    } else {
        return Ok(());
    };
    let why = "because '?' returns the first one early";
    let message = if both {
        format!("'{first}' and '{second}' both have to be the {place} of two variants, {why}: give one of them another name")
    } else {
        format!(
            "'{name}' has to be the {place} of two variants, {why}: write 'adt {} = {second}… | {first}…'",
            def.name
        )
    };
    Err(coded_err("E_RESERVED_NAME", def.span, message))
}

/// Whether the name of a variant is a word for success or for failure, in any spelling: `Okay`, `ALL_GOOD`, `NotFound`.
/// `word` is what meets it. `?` may well be meant to return `Done` or `Found` early, as in `Done(I) | More(S)`.
fn outcome(name: &str, word: &str) -> Option<bool> {
    const GOOD: &str = " ok okay good fine success succeeded successful valid pass passed just some yes accept accepted \
        allow allowed approved granted present right ";
    const BAD: &str = " err error errors fail failed failure bad broken invalid wrong none nothing nil null empty \
        missing absent lost deny denied reject rejected refused forbidden left ";
    let mut words = String::from(" ");
    let mut small = false;
    let mut letters = name.chars().peekable();
    while let Some(c) = letters.next() {
        let next = letters.peek().is_some_and(char::is_ascii_lowercase);
        if !c.is_ascii_alphabetic() || c.is_ascii_uppercase() && (small || next) {
            words.push(' ');
        }
        small = c.is_ascii_lowercase();
        words.extend(c.is_ascii_alphabetic().then(|| c.to_ascii_lowercase()));
    }
    let has = |list: &str| {
        words
            .split_whitespace()
            .any(|w| list.contains(&format!(" {w} ")))
    };
    let early = word == "?";
    let not = has(" not non ");
    let good = has(GOOD) || (not || !early) && has(" found value ") || !early && has(" done ");
    match (has(BAD), good) {
        (bad, _) if has(" no ") => Some(bad),
        (true, _) => Some(not),
        (_, true) => Some(!not),
        _ => None,
    }
}

impl AdtDef {
    fn names(&self) -> Vec<String> {
        self.variants.iter().map(|(name, _)| name.clone()).collect()
    }
}

/// `?` returns the first of two variants early, and `ok`, `err`, `some` and `none` stand for a variant by its place. Whether
/// the names of these say the opposite.
fn is_upside_down(def: &AdtDef, word: &str) -> bool {
    let [(first, _), (second, _)] = def.variants.as_slice() else {
        return false;
    };
    outcome(first, word) == Some(true) || outcome(second, word) == Some(false)
}

/// What to say where such a word meets such a type.
fn upside_down(word: &str, def: &AdtDef, span: Span) -> Diagnostic {
    let (name, first, second) = (&def.name, &def.variants[0].0, &def.variants[1].0);
    let message = if word == "?" {
        let helps = outcome(first, word) != outcome(second, word);
        let swap = format!("write 'adt {name} = {second}… | {first}…', or ");
        let swap = if helps { swap.as_str() } else { "" };
        format!("'?' returns the first variant early, and here that is '{first}': {swap}take the value apart with 'match'")
    } else {
        let (place, here) = match word.to_ascii_lowercase().as_str() {
            "err" | "none" => ("first", first),
            _ => ("second", second),
        };
        format!("'{word}' stands for the {place} variant, and here that is '{here}': write '{first}' or '{second}', whichever is meant")
    };
    coded_err("E_RESERVED_NAME", span, message)
}

/// `'A', 'B' and 'C'`, and only the first ones of more than `most`.
fn listed(items: &[String], last: &str, most: usize) -> String {
    let mut words: Vec<String> = items.iter().map(|item| format!("'{item}'")).collect();
    if words.len() > most {
        let others = words.split_off(most / 2 + 1).len();
        words.push(format!("{others} others"));
    }
    let end = words.pop().unwrap_or_default();
    if words.is_empty() {
        end
    } else {
        format!("{} {last} {end}", words.join(", "))
    }
}

fn type_names(types: &[&AdtDef]) -> String {
    let names: Vec<String> = types.iter().map(|adt| adt.name.clone()).collect();
    listed(&names, "or", 4)
}

/// Whether at most `edits` letters are missing, added, wrong or exchanged with their neighbour.
fn within_edits(a: &[u8], b: &[u8], edits: usize) -> bool {
    match (a, b) {
        ([x, a @ ..], [y, b @ ..]) if x == y => within_edits(a, b, edits),
        ([], rest) | (rest, []) => rest.len() <= edits,
        _ if edits == 0 => false,
        ([x, xs @ ..], [y, ys @ ..]) => {
            within_edits(xs, ys, edits - 1)
                || within_edits(xs, b, edits - 1)
                || within_edits(a, ys, edits - 1)
                || xs.first() == Some(y)
                    && ys.first() == Some(x)
                    && within_edits(&xs[1..], &ys[1..], edits - 1)
        }
    }
}

/// How much a word in a pattern resembles the name of a variant: 2 if they differ only in capitals, `_` and `-`. 1 if one is a
/// beginning of the other, for a typing mistake behind the first letter, and also for the name without a capital in front, as
/// `op` for `KOp`. Else 0, which holds for single letters: they are ordinary names for a payload.
fn resemblance(word: &str, variant: &str) -> u8 {
    let plain = |text: &str| -> Vec<u8> {
        let letters = text.bytes().filter(|b| !matches!(b, b'_' | b'-'));
        letters.map(|b| b.to_ascii_lowercase()).collect()
    };
    let (word, whole) = (plain(word), plain(variant));
    if word == whole && !word.is_empty() {
        return 2;
    }
    let edits = match word.len() {
        0..=2 => 0,
        3..=5 => 1,
        _ => 2,
    };
    let near = |name: &[u8]| {
        word.len() > 1
            && name.len() > 1
            && (name.starts_with(&word)
                || word.starts_with(name)
                || word[0] == name[0] && within_edits(&word, name, edits))
    };
    let prefixed = variant
        .bytes()
        .take(2)
        .filter(u8::is_ascii_uppercase)
        .count()
        == 2;
    u8::from(near(&whole) || prefixed && near(&whole[1..]))
}

/// The one variant of these types that a word resembles, without those that are `taken`.
fn resembled<'a>(word: &str, types: &[&'a AdtDef], taken: &[bool]) -> Option<(&'a AdtDef, usize)> {
    let name = word.split_once("::").map_or(word, |(_, name)| name);
    for level in [2, 1] {
        for adt in types {
            let places = (0..adt.variants.len()).filter(|&i| taken.get(i) != Some(&true));
            let mut like = places.filter(|&i| resemblance(name, &adt.variants[i].0) == level);
            if let (Some(index), None) = (like.next(), like.next()) {
                return Some((adt, index));
            }
        }
    }
    None
}

/// The variant that a word in a pattern names, bare or as `A::x`, of the declared types that the value can have.
fn named_variant(
    word: &str,
    span: Span,
    declared: &[&AdtDef],
) -> Result<Option<usize>, Diagnostic> {
    let (owner, name) = match word.split_once("::") {
        Some((adt, name)) => (Some(adt), name),
        None => (None, word),
    };
    let mut found: Option<(&str, usize)> = None;
    for adt in declared {
        let known = owner.unwrap_or(&adt.name) == adt.name;
        let index = adt.variants.iter().position(|(v, _)| known && v == name);
        match (index, found) {
            (Some(index), Some((first, other))) if index != other => {
                let second = &adt.name;
                return Err(coded_err(
                    "E_MATCH_CTOR",
                    span,
                    format!("'{word}' names different variants of '{first}' and '{second}': write '{first}::{word}' or '{second}::{word}'"),
                ));
            }
            (Some(index), None) => found = Some((&adt.name, index)),
            _ => {}
        }
    }
    Ok(found.map(|(_, index)| index))
}

/// The words that name the variants of a value whose type has no names for them.
#[derive(Clone, Copy, Eq, PartialEq)]
enum VariantWords {
    None,
    /// Any two variants: `err` and `ok`.
    Result,
    /// A unit and a value: `none` and `some` as well.
    Option,
}

impl VariantWords {
    const ALL: [&'static str; 4] = ["none", "some", "err", "ok"];

    fn of(variants: &[Type]) -> Self {
        match variants {
            [first, _] if first.canonicalize() == Type::Unit => Self::Option,
            [_, _] => Self::Result,
            _ => Self::None,
        }
    }

    fn variant(self, word: &str) -> Option<usize> {
        match (self, word) {
            (Self::Option, "none" | "None") | (Self::Option | Self::Result, "err" | "Err") => {
                Some(0)
            }
            (Self::Option, "some" | "Some") | (Self::Option | Self::Result, "ok" | "Ok") => Some(1),
            _ => None,
        }
    }
}

/// How the arms of a `match` can be meant. Types are structural, so a value of a declared type and a plain sum can look alike.
#[derive(Clone, Copy, Eq, PartialEq)]
enum Arms {
    /// The type is declared: each arm names its variant.
    Named,
    /// The source doesn't tell.
    Either,
    /// The sum has no names: the arms go by their place.
    Placed,
}

/// What the patterns of a `match` or `cata` are read with.
struct Patterns<'a> {
    /// `match` or `cata`.
    head: &'a str,
    variants: &'a [Type],
    words: VariantWords,
    arms: Arms,
    /// The declared types that a value with these variants can have.
    declared: Vec<&'a AdtDef>,
    /// Those that the source can mean here.
    meant: Vec<&'a AdtDef>,
    /// The variants that an arm has by the name that one of those gives it. No message proposes them for another arm.
    taken: Vec<bool>,
}

/// An arm of a `match` or `cata`, and the names that it binds.
struct PatternArm<'f> {
    position: usize,
    whole: &'f Form,
    pattern: &'f Form,
    body: &'f Form,
    names: Vec<String>,
}

impl PatternArm<'_> {
    /// How to write the variant that `word` stands for. If the body reads the word, it is also a name for the payload.
    fn with_variant(&self, word: &str, variant: &str) -> String {
        if !self.body.mentions(word) {
            return variant.to_owned();
        }
        let names: Vec<&str> = match self.pattern {
            Form::Paren(items, _) => items.iter().filter_map(Form::as_sym).collect(),
            _ => vec![word],
        };
        format!("(({variant} {}) …)", names.join(" "))
    }

    /// The first word of the pattern.
    fn head(&self) -> &str {
        let head = match self.pattern {
            Form::Paren(items, _) => items.first().and_then(Form::as_sym),
            pattern => pattern.as_sym(),
        };
        head.unwrap_or_default()
    }

    fn no_variant(&self, message: String) -> Diagnostic {
        coded_err("E_MATCH_CTOR", self.pattern.span(), message)
    }

    /// Whether the first of several names can be meant as the variant: the body doesn't read it.
    fn may_name_variant(&self) -> bool {
        let word = self.head();
        let several = self.names.len() > 1 && word.len() > 1;
        several && !word.starts_with('_') && !self.body.mentions(word)
    }
}

/// The message for a word that is like no variant of these types.
fn no_variant_of(word: &str, types: &[&AdtDef]) -> String {
    let whose = if types.len() > 1 { "their" } else { "its" };
    let variants = types.iter().take(3);
    let variants = variants.map(|adt| listed(&adt.names(), "and", 8));
    let all = variants.collect::<Vec<_>>().join(", or ");
    let of = type_names(types);
    format!("'{word}' names no variant of {of}: {whose} variants are {all}")
}

impl Patterns<'_> {
    /// The variant that an arm has by name. The name of another type with the same structure doesn't count, it may be meant for a
    /// different variant.
    fn taken_by(&self, arm: &Form) -> Option<usize> {
        let Form::Paren(parts, _) = arm else {
            return None;
        };
        let pattern = match parts.first()? {
            Form::Paren(items, _) => items.first()?,
            pattern => pattern,
        };
        let word = pattern.as_sym()?;
        let named = named_variant(word, pattern.span(), &self.meant);
        named.ok().flatten().or_else(|| self.words.variant(word))
    }

    /// `word` names no variant of these types. An arm can stand anywhere, so its place never tells which one is meant.
    fn unknown_variant(&self, word: &str, arm: &PatternArm, types: &[&AdtDef]) -> Diagnostic {
        arm.no_variant(
            if let Some((adt, index)) = resembled(word, types, &self.taken) {
                let (name, variant) = (&adt.name, &adt.variants[index].0);
                let write = if word.contains("::") {
                    arm.with_variant(word, &format!("{name}::{variant}"))
                } else {
                    arm.with_variant(word, variant)
                };
                format!("'{word}' names no variant of '{name}': write '{write}'")
            } else {
                no_variant_of(word, types)
            },
        )
    }

    /// Whether a word resembles a variant that the source can mean, and that no other arm has.
    fn is_like(&self, word: &str) -> bool {
        resembled(word, &self.meant, &self.taken).is_some()
    }

    /// The words for the variants of a plain sum.
    fn plain_names(&self) -> Vec<String> {
        let words: &[&str] = match self.words {
            VariantWords::Option => &["none", "some"],
            VariantWords::Result => &["err", "ok"],
            VariantWords::None => &[],
        };
        words.iter().map(|&word| word.to_owned()).collect()
    }

    /// Two arms for one variant. `word` is its name in the second one.
    fn twice(&self, variant: usize, word: &str, span: Span) -> Diagnostic {
        let name = word.split_once("::").map_or(word, |(_, name)| name);
        let owner = |adt: &&&AdtDef| adt.variants[variant].0 == name;
        let mut names = self.plain_names();
        let other = self.arms != Arms::Placed || names.is_empty();
        let first = self.meant.first().filter(|_| other);
        let types = if self.meant.is_empty() {
            &self.declared
        } else {
            &self.meant
        };
        if let Some(own) = types.iter().find(owner).or(first) {
            names = own.names();
        }
        let (name, all) = (&names[variant], listed(&names, "and", 8));
        syntax_err(
            span,
            format!("'{name}' has two arms: each variant needs one, {all}"),
        )
    }

    /// A word that can only be the name of a variant and is none here. Where the value can be a plain sum, its own words come
    /// before the variants of a declared type that are like the word.
    fn no_name(&self, word: &str, arm: &PatternArm) -> Diagnostic {
        let plain = self.plain_names();
        let all = listed(&plain, "and", 8);
        let own = plain.iter().any(|name| resemblance(word, name) > 0);
        if self.arms == Arms::Named || !own && self.is_like(word) {
            return self.unknown_variant(word, arm, &self.meant);
        }
        let declared = || no_variant_of(word, &self.meant);
        arm.no_variant(match (self.meant.is_empty(), plain.is_empty()) {
            (false, true) => declared(),
            (false, false) if self.arms == Arms::Either => {
                format!("{}, and those of a plain sum {all}", declared())
            }
            (_, false) => format!("'{word}' names no variant of this value: its variants are {all}"),
            (true, true) => {
                let ty = Type::Sum(self.variants.to_vec());
                format!("'{word}' names no variant of this value, a {ty}: declare an 'adt' with its variants in this order, or write the arms in this order, with names in lower case")
            }
        })
    }

    /// A word that looks like a variant of a declared type, where the value may be another one. If that variant has an arm of its own,
    /// this one is for another variant, and `free` are those that no arm has.
    fn looks_like(
        &self,
        word: &str,
        arm: &PatternArm,
        (adt, variant): (&AdtDef, usize),
        free: &[bool],
    ) -> Diagnostic {
        if self.taken[variant] && !self.meant.is_empty() {
            return self.unnamed(arm, free);
        }
        if self.arms == Arms::Named {
            return self.unknown_variant(word, arm, &[adt]);
        }
        let (name, variant) = (&adt.name, &adt.variants[variant].0);
        let write = arm.with_variant(word, variant);
        arm.no_variant(format!("'{word}' looks like the variant '{variant}' of '{name}': write '{write}' if it is meant, and another name for the payload if not"))
    }

    /// A variant in small letters, wherever it stands.
    fn check_spelling(&self, word: &str, arm: &PatternArm) -> Result<(), Diagnostic> {
        let types = match self.arms {
            Arms::Named => &self.meant,
            _ => &self.declared,
        };
        for adt in types {
            let mut names = adt.variants.iter().map(|(name, _)| name);
            if let Some(variant) = names.position(|name| name.eq_ignore_ascii_case(word)) {
                let free: Vec<bool> = self.taken.iter().map(|taken| !taken).collect();
                return Err(self.looks_like(word, arm, (adt, variant), &free));
            }
        }
        Ok(())
    }

    /// The name of a variant can come from another type with the same structure, and look like a different one of this type.
    fn is_foreign(&self, word: &str, variant: usize) -> bool {
        let ([own], Arms::Named) = (self.meant.as_slice(), self.arms) else {
            return false;
        };
        let known = own.variants.iter().any(|(name, _)| name == word) || word.contains("::");
        let like = resembled(word, &self.meant, &[]);
        !known && like.is_some_and(|(_, meant)| meant != variant)
    }

    /// How many values a pattern can name in the variant with this number: the fields of a tuple, else one.
    fn fields(&self, variant: usize) -> usize {
        match self.variants[variant].canonicalize() {
            Type::Tuple(fields) => fields.len(),
            _ => 1,
        }
    }

    /// An arm without the name of a variant, before it stands for the variant with this number. `sure` if no other arm could, and
    /// `free` are the variants that no arm has yet.
    fn check_loose(
        &self,
        arm: &PatternArm,
        variant: usize,
        sure: bool,
        free: &[bool],
    ) -> Result<(), Diagnostic> {
        let Some(word) = arm.names.first() else {
            return Ok(());
        };
        let (count, fields) = (arm.names.len(), self.fields(variant));
        let has_names = !self.meant.is_empty() || !self.plain_names().is_empty();
        if has_names && count != fields && arm.may_name_variant() {
            // The names don't fit the payload, so the first one is meant as the variant.
            if count == fields + 1 || resembled(word, &self.meant, &[]).is_some() {
                return Err(self.no_name(word, arm));
            }
        }
        if !sure && self.arms != Arms::Named {
            self.check_place(word, arm, variant)?;
        }
        if self.arms == Arms::Placed {
            return Ok(());
        }
        let least = if sure { 2 } else { 1 };
        for adt in &self.meant {
            let like = |i: usize| resemblance(word, &adt.variants[i].0);
            let mut all = 0..adt.variants.len();
            if let Some(other) = all.find(|&i| like(i) >= least && like(i) > like(variant)) {
                return Err(self.looks_like(word, arm, (adt, other), free));
            }
        }
        // A word alone at a variant without fields can only be meant as its name.
        let bare = matches!(arm.pattern, Form::Sym(..)) && !word.starts_with('_');
        if bare && self.variants[variant].canonicalize() == Type::Unit {
            return Err(self.unknown_variant(word, arm, &self.meant));
        }
        Ok(())
    }

    /// The arms of a plain sum go by their place. If its two types are the same, nothing else tells that they stand in the wrong
    /// order, except a word that begins like the name of the other variant. `%x` of the prefix form is `__p_x` here.
    fn check_place(&self, word: &str, arm: &PatternArm, variant: usize) -> Result<(), Diagnostic> {
        let names = self.plain_names();
        let same = self.variants[0].canonicalize() == self.variants[1].canonicalize();
        if names.is_empty() || !same {
            return Ok(());
        }
        let (own, other) = (&names[variant], &names[1 - variant]);
        let small = word
            .strip_prefix("__p_")
            .unwrap_or(word)
            .to_ascii_lowercase();
        if !small.starts_with(other.as_str()) || small.starts_with(own.as_str()) {
            return Ok(());
        }
        let (meant, placed) = (arm.with_variant(word, other), arm.with_variant(word, own));
        Err(arm.no_variant(format!(
            "'{word}' looks like '{other}', and by its place this arm is for '{own}': write '{meant}' or '{placed}'"
        )))
    }

    /// An arm that doesn't name its variant, although all variants have names. `free` are the ones that no other arm names.
    fn unnamed(&self, arm: &PatternArm, free: &[bool]) -> Diagnostic {
        let count = arm.names.len();
        let word = arm.names.first().map_or("", String::as_str);
        let names = arm.names.join(" ");
        let write = |(name, ty): (String, &Type)| match ty {
            _ if count == 0 => Some(format!("({name} …)")),
            Type::Unit if count == 1 => Some(format!("({name} …)")),
            Type::Tuple(fields) if count == fields.len() => Some(format!("(({name} {names}) …)")),
            _ => (count == 1).then(|| format!("(({name} {names}) …)")),
        };
        let variants = |adt: &&AdtDef| adt.names().into_iter().zip(self.variants).zip(free);
        let open = self
            .meant
            .iter()
            .flat_map(variants)
            .filter(|(_, free)| **free);
        let arms: Vec<String> = open.filter_map(|(variant, _)| write(variant)).collect();
        let bare = matches!(arm.pattern, Form::Sym(..));
        let named = bare && !word.starts_with('_');
        let only_names = named && self.variants.iter().all(|ty| *ty == Type::Unit);
        let fits = |i: usize| free[i] && self.fields(i) + 1 == count;
        let wrong = arm.may_name_variant() && (0..free.len()).any(fits);
        if arms.is_empty() || only_names || wrong || self.is_like(word) {
            return self.unknown_variant(word, arm, &self.meant);
        }
        let shown = if bare { names } else { format!("({names})") };
        let (of, all) = (type_names(&self.meant), listed(&arms, "or", 4));
        arm.no_variant(format!(
            "the arm '{shown}' doesn't say which variant of {of} it is for: write {all}"
        ))
    }
}

/// The operators whose result is a sum. It has no names for its variants.
fn gives_sum(op: &InstOp) -> bool {
    const OPS: [&str; 12] = [
        "bytes_slice",
        "byte_at",
        "bytes_to_str",
        "fs_read",
        "fs_remove",
        "fs_rename",
        "fs_write",
        "list_get",
        "list_set",
        "map_get",
        "net_call",
        "str_slice",
    ];
    OPS.contains(&op.opcode_name())
}

/// Whether a type is this sum or has it inside.
fn holds(ty: &Type, sum: &Type) -> bool {
    ty == sum
        || match ty {
            Type::Tuple(items) | Type::Sum(items) => items.iter().any(|t| holds(t, sum)),
            Type::List(item) => holds(item, sum),
            Type::Map(key, value) => holds(key, sum) || holds(value, sum),
            _ => false,
        }
}

#[derive(Clone, Debug, Default)]
struct TypeEnv {
    packed: BTreeMap<String, BTreeMap<String, PackedField>>,
    aliases: BTreeMap<String, TypeAliasDef>,
    adts: BTreeMap<String, AdtDef>,
    rec_adts: BTreeMap<String, RecAdtMeta>,
    /// Maps `"Adt::Variant"` (and bare `"Variant"` when unambiguous) -> `(adt_name, variant_idx)`.
    ctors: BTreeMap<String, (String, usize)>,
    ambiguous_bare_ctors: BTreeSet<String>,
    /// The recursive types that aren't stored yet: their fields may name types that are declared below them.
    open_adts: BTreeSet<String>,
    /// The sums that the source writes without names, as `R<S,I>`. A value of a declared type can look the same.
    plain_sums: RefCell<BTreeSet<Type>>,
    /// For every type that the source names and that is written into the module.
    budget: TypeBudget,
}

/// The name of a type that is built in, in any of its spellings.
pub(crate) fn is_builtin_type(name: &str) -> bool {
    matches!(name, "U" | "B" | "I" | "Y" | "S")
        || !matches!(
            parse_angle_type_str(
                name,
                Span {
                    line: 0,
                    col: 0,
                    byte: 0
                }
            ),
            Ok(CType::Name(_))
        )
}

/// `P<I>` and `(list I)` are read as built-in types whatever is declared, so a type with parameters can't have such a name.
fn check_type_name(name: &str, tparams: &[String], span: Span) -> Result<(), Diagnostic> {
    let heads = [
        "O", "Opt", "R", "Res", "L", "M", "P", "list", "map", "tuple", "sum",
    ];
    if is_builtin_type(name) || !tparams.is_empty() && heads.contains(&name) {
        return Err(coded_err(
            "E_RESERVED_NAME",
            span,
            format!("type '{name}' is built in"),
        ));
    }
    Ok(())
}

fn cyclic_type(span: Span) -> Diagnostic {
    syntax_err(span, "cyclic type alias or recursive non-boxed ADT")
}

/// A type needs a recursive one that isn't stored yet. Nobody sees this code.
const OPEN: &str = "open";

impl TypeEnv {
    /// A type that nothing uses is written out once as well, so that a mistake in it is named.
    fn check_declared(&mut self) -> Result<(), Diagnostic> {
        while let Some(first) = self.open_adts.first() {
            let first = self.adts[first].span;
            let open = self.open_adts.clone();
            for name in &open {
                let budget = self.budget.clone();
                match self.store_recursive(&self.adts[name]) {
                    Ok(stored) => {
                        self.open_adts.remove(name);
                        self.rec_adts.insert(name.clone(), stored);
                    }
                    Err(e) if e.code == OPEN => self.budget = budget,
                    Err(e) => return Err(e),
                }
            }
            if self.open_adts.len() == open.len() {
                return Err(cyclic_type(first));
            }
        }
        let aliases = self.aliases.iter().map(|(n, a)| (n, &a.tparams, a.span));
        let adts = self.adts.iter().map(|(n, a)| (n, &a.tparams, a.span));
        for (name, tparams, span) in aliases.chain(adts) {
            let ty = if tparams.is_empty() {
                CType::Name(name.clone())
            } else {
                CType::App(name.clone(), vec![CType::Unit; tparams.len()])
            };
            let plain = self.plain_sums.take();
            self.resolve_within(&ty, span, 0, &mut 0)?;
            self.plain_sums.replace(plain);
        }
        Ok(())
    }

    fn register_alias(&mut self, name: String, def: TypeAliasDef) -> Result<(), Diagnostic> {
        let sp = def.span;
        if self.packed.contains_key(&name) {
            return Err(syntax_err(
                sp,
                "cannot replace a packed record with a type alias",
            ));
        }
        check_type_name(&name, &def.tparams, sp)?;
        if self.adts.contains_key(&name) || self.aliases.contains_key(&name) {
            return Err(syntax_err(
                sp,
                format!("duplicate type/ADT definition '{name}'"),
            ));
        }
        self.aliases.insert(name, def);
        Ok(())
    }

    fn register_packed(&mut self, name: String, fields: Form, sp: Span) -> Result<(), Diagnostic> {
        if self.aliases.contains_key(&name)
            || self.adts.contains_key(&name)
            || matches!(name.as_str(), "U" | "B" | "I" | "Y" | "S")
            || !matches!(parse_angle_type_str(&name, sp)?, CType::Name(_))
        {
            return Err(syntax_err(
                sp,
                format!("duplicate or reserved packed type '{name}'"),
            ));
        }
        let Form::Paren(items, _) = fields else {
            return Err(syntax_err(sp, "expected packed Name(field type ...)"));
        };
        if items.is_empty() {
            return Err(syntax_err(sp, "packed requires field and type pairs"));
        }
        let mut layout = BTreeMap::new();
        let mut offset = 0;
        for (place, pair) in items.chunks(2).enumerate() {
            let [name, ty] = pair else {
                return Err(syntax_err(sp, "packed requires field and type pairs"));
            };
            let key = name
                .as_sym()
                .ok_or_else(|| syntax_err(name.span(), "expected field name"))?;
            let field = PackedField::parse(ty, offset, place)?;
            if layout.insert(key.to_owned(), field).is_some() {
                return Err(syntax_err(name.span(), format!("duplicate field '{key}'")));
            }
            offset += field.width;
        }
        self.packed.insert(name.clone(), layout);
        self.aliases.insert(
            name,
            TypeAliasDef {
                tparams: vec![],
                body: CType::I64,
                span: sp,
            },
        );
        Ok(())
    }

    fn register_bitstruct_specs(
        &mut self,
        name: String,
        specs: &[Form],
        sp: Span,
    ) -> Result<(), Diagnostic> {
        if self.aliases.contains_key(&name)
            || self.adts.contains_key(&name)
            || self.packed.contains_key(&name)
            || matches!(name.as_str(), "U" | "B" | "I" | "Y" | "S")
            || !matches!(parse_angle_type_str(&name, sp)?, CType::Name(_))
        {
            return Err(syntax_err(
                sp,
                format!("duplicate or reserved bitstruct type '{name}'"),
            ));
        }
        if specs.is_empty() {
            return Err(syntax_err(
                sp,
                "bitstruct requires at least one '(field lo width)' entry",
            ));
        }
        let mut layout = BTreeMap::new();
        let mut occupied: u64 = 0;
        for (place, spec) in specs.iter().enumerate() {
            let Form::Paren(items, fsp) = spec else {
                return Err(syntax_err(
                    spec.span(),
                    "each bitstruct field must be '(field lo width [u|i|B])'",
                ));
            };
            if !matches!(items.len(), 3 | 4) {
                return Err(syntax_err(
                    *fsp,
                    "bitstruct field must be '(field lo width)' or '(field lo width u|i|B)'",
                ));
            }
            let fname = items[0]
                .as_sym()
                .ok_or_else(|| syntax_err(items[0].span(), "expected bitstruct field name"))?;
            let lo = items[1]
                .as_sym()
                .and_then(parse_compact_i64_literal)
                .ok_or_else(|| syntax_err(items[1].span(), "expected integer bit offset"))?;
            let width = items[2]
                .as_sym()
                .and_then(parse_compact_i64_literal)
                .ok_or_else(|| syntax_err(items[2].span(), "expected integer bit width"))?;
            if width <= 0 {
                return Err(syntax_err(
                    items[2].span(),
                    "bitstruct field width must be >= 1",
                ));
            }
            if !(0..64).contains(&lo) || width > 64 || lo + width > 64 {
                return Err(Diagnostic::error(
                    "E_BITSTRUCT_OVERLAP",
                    format!(
                        "line {}, col {}: bitstruct '{name}' field '{fname}' [{}..{}) exceeds 64-bit word",
                        fsp.line,
                        fsp.col,
                        lo,
                        lo.saturating_add(width)
                    ),
                ));
            }
            let kind = match items.get(3).map(|k| k.as_sym()) {
                None | Some(Some("u")) if width == 64 => {
                    return Err(syntax_err(
                        items[2].span(),
                        format!("an unsigned field has at most 63 bits: write '({fname} 0 64 i)', which can be negative"),
                    ));
                }
                None | Some(Some("u")) => FieldKind::Unsigned,
                Some(Some("i")) => FieldKind::Signed,
                Some(None) => {
                    return Err(syntax_err(items[3].span(), "unknown bitstruct field kind"));
                }
                Some(Some("B")) => {
                    if width != 1 {
                        return Err(syntax_err(
                            items[3].span(),
                            "boolean bitstruct field 'B' must have width 1",
                        ));
                    }
                    FieldKind::Boolean
                }
                Some(Some(other)) => {
                    return Err(syntax_err(
                        items[3].span(),
                        format!("unknown bitstruct field kind '{other}' (expected u, i, or B)"),
                    ));
                }
            };
            let lo_u32 = lo as u32;
            let w_u32 = width as u32;
            let fmask = if w_u32 == 64 {
                u64::MAX
            } else {
                ((1u64 << w_u32) - 1) << lo_u32
            };
            if (occupied & fmask) != 0 {
                return Err(Diagnostic::error(
                    "E_BITSTRUCT_OVERLAP",
                    format!(
                        "line {}, col {}: bitstruct '{name}' field '{fname}' [{}..{}) overlaps an earlier field",
                        fsp.line,
                        fsp.col,
                        lo,
                        lo + width
                    ),
                ));
            }
            occupied |= fmask;
            if layout
                .insert(
                    fname.to_owned(),
                    PackedField {
                        offset: lo_u32,
                        width: w_u32,
                        kind,
                        place: place as u32,
                    },
                )
                .is_some()
            {
                return Err(syntax_err(
                    items[0].span(),
                    format!("duplicate field '{fname}' in bitstruct '{name}'"),
                ));
            }
        }
        self.packed.insert(name.clone(), layout);
        self.aliases.insert(
            name,
            TypeAliasDef {
                tparams: vec![],
                body: CType::I64,
                span: sp,
            },
        );
        Ok(())
    }

    fn packed_field(&self, layout: &Form, key: &Form) -> Result<PackedField, Diagnostic> {
        let fields = layout
            .as_sym()
            .and_then(|name| self.packed.get(name))
            .ok_or_else(|| syntax_err(layout.span(), "unknown packed record"))?;
        key.as_sym()
            .and_then(|name| fields.get(name))
            .copied()
            .ok_or_else(|| syntax_err(key.span(), "unknown packed field"))
    }

    fn register_adt(&mut self, def: AdtDef) -> Result<(), Diagnostic> {
        let span = def.span;
        check_type_name(&def.name, &def.tparams, span)?;
        if self.adts.contains_key(&def.name) || self.aliases.contains_key(&def.name) {
            return Err(syntax_err(
                span,
                format!("duplicate type/ADT definition '{}'", def.name),
            ));
        }
        if def.variants.len() < 2 || def.variants.len() > 255 {
            return Err(syntax_err(
                span,
                format!("ADT '{}' must declare 2..=255 variants", def.name),
            ));
        }
        let mut seen_v = BTreeSet::new();
        for (idx, (vname, _)) in def.variants.iter().enumerate() {
            if !seen_v.insert(vname.clone()) {
                return Err(syntax_err(
                    span,
                    format!("duplicate variant '{vname}' in ADT '{}'", def.name),
                ));
            }
            check_variant_name(vname, span)?;
            let qual = format!("{}::{vname}", def.name);
            self.ctors.insert(qual, (def.name.clone(), idx));
            if !self.ambiguous_bare_ctors.contains(vname) {
                if self.ctors.contains_key(vname) {
                    self.ctors.remove(vname);
                    self.ambiguous_bare_ctors.insert(vname.clone());
                } else {
                    self.ctors.insert(vname.clone(), (def.name.clone(), idx));
                }
            }
        }
        check_variant_order(&def)?;
        let is_rec = def
            .variants
            .iter()
            .any(|(_, vp)| ctype_mentions_name(vp, &def.name));
        if is_rec {
            if !def.tparams.is_empty() {
                return Err(syntax_err(
                    span,
                    format!(
                        "recursive ADT '{}' must be monomorphic (instantiate concrete element types via 'type')",
                        def.name
                    ),
                ));
            }
            self.open_adts.insert(def.name.clone());
        }
        self.adts.insert(def.name.clone(), def);
        Ok(())
    }

    /// The form in which the values of a recursive type are stored.
    fn store_recursive(&self, def: &AdtDef) -> Result<RecAdtMeta, Diagnostic> {
        let span = def.span;
        let mut shapes = Vec::with_capacity(def.variants.len());
        let mut slot_vtys = Vec::with_capacity(def.variants.len());
        for (vname, vp) in &def.variants {
            let (shape, slot_ty) = match vp {
                CType::Unit => (RecVariantShape::Unit, Type::Unit),
                CType::Name(n) if n == &def.name => {
                    (RecVariantShape::Single { is_rec: true }, Type::I64)
                }
                CType::Tuple(fs) => {
                    let mut f_meta = Vec::with_capacity(fs.len());
                    let mut f_tys = Vec::with_capacity(fs.len());
                    for f in fs {
                        if matches!(f, CType::Name(n) if n == &def.name) {
                            f_meta.push((true, Type::I64));
                            f_tys.push(Type::I64);
                        } else if ctype_mentions_name(f, &def.name) {
                            return Err(syntax_err(
                                span,
                                format!(
                                    "nested indirect recursion inside variant '{vname}' of '{}' is unsupported",
                                    def.name
                                ),
                            ));
                        } else {
                            let t = self.resolve(f, span, 0)?;
                            f_meta.push((false, t.clone()));
                            f_tys.push(t);
                        }
                    }
                    (
                        RecVariantShape::Tuple { fields: f_meta },
                        Type::Tuple(f_tys),
                    )
                }
                other => {
                    if ctype_mentions_name(other, &def.name) {
                        return Err(syntax_err(
                            span,
                            format!(
                                "nested indirect recursion inside variant '{vname}' of '{}' is unsupported",
                                def.name
                            ),
                        ));
                    }
                    let t = self.resolve(other, span, 0)?;
                    (RecVariantShape::Single { is_rec: false }, t)
                }
            };
            shapes.push((vname.clone(), shape));
            slot_vtys.push(slot_ty);
        }
        let slot_sum_ty = Type::Sum(slot_vtys);
        // The fields, the sum and the list each keep a copy of the types resolved above.
        for _ in 0..3 {
            let charged = self.budget.charge(slot_sum_ty.parts() + 1);
            charged.map_err(|e| size_err(span, e))?;
        }
        let arena_list_ty = Type::List(Box::new(slot_sum_ty.clone()));
        Ok(RecAdtMeta {
            name: def.name.clone(),
            variants: shapes,
            slot_sum_ty,
            arena_list_ty,
        })
    }

    fn resolve(&self, cty: &CType, span: Span, depth: usize) -> Result<Type, Diagnostic> {
        let mut parts = 0;
        let ty = self.resolve_within(cty, span, depth, &mut parts)?;
        let charged = self.budget.charge(parts);
        charged.map(|()| ty).map_err(|e| size_err(span, e))
    }

    /// Whether a name in the type leads back to itself. `path` holds the names around it, and `seen` those that don't lead back.
    fn is_cyclic<'a>(
        &'a self,
        cty: &'a CType,
        path: &mut Vec<&'a str>,
        seen: &mut BTreeSet<&'a str>,
    ) -> bool {
        let (name, args) = match cty {
            CType::Tuple(items) | CType::Sum(items) => {
                return items.iter().any(|i| self.is_cyclic(i, path, seen));
            }
            CType::List(inner) => return self.is_cyclic(inner, path, seen),
            CType::Map(k, v) => return [k, v].iter().any(|i| self.is_cyclic(i, path, seen)),
            CType::Name(name) => (name.as_str(), &[][..]),
            CType::App(name, args) => (name.as_str(), args.as_slice()),
            _ => return false,
        };
        if path.contains(&name) {
            return true;
        }
        if args.iter().any(|i| self.is_cyclic(i, path, seen)) {
            return true;
        }
        if self.rec_adts.contains_key(name) || !seen.insert(name) {
            return false;
        }
        let alias = self.aliases.get(name).map(|a| &a.body);
        let adt = self.adts.get(name);
        let fields = adt
            .into_iter()
            .flat_map(|a| a.variants.iter().map(|(_, ty)| ty));
        path.push(name);
        let back = alias
            .into_iter()
            .chain(fields)
            .any(|ty| self.is_cyclic(ty, path, seen));
        path.pop();
        back
    }

    /// Counts the parts while it writes them, because a few aliases can name a type that doubles.
    fn resolve_within(
        &self,
        cty: &CType,
        span: Span,
        depth: usize,
        parts: &mut usize,
    ) -> Result<Type, Diagnostic> {
        if depth > 32 {
            return Err(
                if self.is_cyclic(cty, &mut Vec::new(), &mut BTreeSet::new()) {
                    cyclic_type(span)
                } else {
                    syntax_err(span, "a type can be nested 32 deep at most, and this one is deeper: an 'adt' that refers to itself has no such limit")
                },
            );
        }
        *parts += match cty {
            CType::Name(name) | CType::App(name, _) => match self.rec_adts.get(name) {
                Some(rm) => rm.arena_list_ty.parts(),
                None => usize::from(!self.aliases.contains_key(name)),
            },
            _ => 1,
        };
        if *parts > MAX_TYPE_PARTS {
            return Err(size_err(span, TypeBudget::type_too_large()));
        }
        match cty {
            CType::Unit => Ok(Type::Unit),
            CType::Bool => Ok(Type::Bool),
            CType::I64 => Ok(Type::I64),
            CType::Bytes => Ok(Type::Bytes),
            CType::Str => Ok(Type::Str),
            CType::Tuple(items) => {
                if items.len() > 255 {
                    let n = items.len();
                    let message = format!("a tuple has at most 255 members, and this type has {n}");
                    return Err(syntax_err(span, message));
                }
                if items.is_empty() {
                    Ok(Type::Unit)
                } else {
                    let mut out = Vec::with_capacity(items.len());
                    for it in items {
                        out.push(self.resolve_within(it, span, depth + 1, parts)?);
                    }
                    Ok(Type::Tuple(out))
                }
            }
            CType::Sum(items) => {
                if items.len() < 2 {
                    return Err(syntax_err(
                        span,
                        "sum type '(+ ...)' requires >= 2 variants",
                    ));
                }
                if items.len() > 255 {
                    let n = items.len();
                    let message = format!("a sum has at most 255 variants, and this type has {n}");
                    return Err(syntax_err(span, message));
                }
                let mut out = Vec::with_capacity(items.len());
                for it in items {
                    out.push(self.resolve_within(it, span, depth + 1, parts)?);
                }
                let ty = Type::Sum(out);
                self.plain_sums.borrow_mut().insert(ty.canonicalize());
                Ok(ty)
            }
            CType::List(inner) => Ok(Type::List(Box::new(self.resolve_within(
                inner,
                span,
                depth + 1,
                parts,
            )?))),
            CType::Map(k, v) => Ok(Type::Map(
                Box::new(self.resolve_within(k, span, depth + 1, parts)?),
                Box::new(self.resolve_within(v, span, depth + 1, parts)?),
            )),
            CType::Name(name) => {
                if let Some(rm) = self.rec_adts.get(name) {
                    Ok(rm.arena_list_ty.clone())
                } else if self.open_adts.contains(name) {
                    Err(coded_err(OPEN, span, ""))
                } else if let Some(alias) = self.aliases.get(name) {
                    if !alias.tparams.is_empty() {
                        return Err(syntax_err(
                            span,
                            format!(
                                "parametric type alias '{name}' expects {} type argument(s)",
                                alias.tparams.len()
                            ),
                        ));
                    }
                    self.resolve_within(&alias.body, span, depth + 1, parts)
                } else if let Some(adt) = self.adts.get(name) {
                    if !adt.tparams.is_empty() {
                        return Err(syntax_err(
                            span,
                            format!(
                                "parametric ADT '{name}' expects {} type argument(s)",
                                adt.tparams.len()
                            ),
                        ));
                    }
                    let mut vtys = Vec::with_capacity(adt.variants.len());
                    for (_, vpay) in &adt.variants {
                        vtys.push(self.resolve_within(vpay, span, depth + 1, parts)?);
                    }
                    Ok(Type::Sum(vtys))
                } else {
                    match name.as_str() {
                        "U" => Ok(Type::Unit),
                        "B" => Ok(Type::Bool),
                        "I" => Ok(Type::I64),
                        "Y" => Ok(Type::Bytes),
                        "S" => Ok(Type::Str),
                        _ => Err(syntax_err(
                            span,
                            format!("unknown type or unbound type parameter '{name}'"),
                        )),
                    }
                }
            }
            CType::App(name, items) if name.is_empty() => {
                let items = items.iter();
                let variants = items.map(|it| self.resolve_within(it, span, depth + 1, parts));
                Ok(Type::Sum(variants.collect::<Result<_, _>>()?))
            }
            CType::App(name, args) => {
                if let Some(alias) = self.aliases.get(name) {
                    if alias.tparams.len() != args.len() {
                        return Err(syntax_err(
                            span,
                            format!(
                                "type alias '{name}' expects {} type arg(s), got {}",
                                alias.tparams.len(),
                                args.len()
                            ),
                        ));
                    }
                    let sub: BTreeMap<String, CType> = alias
                        .tparams
                        .iter()
                        .cloned()
                        .zip(args.iter().cloned())
                        .collect();
                    self.resolve_within(&alias.body.subst(&sub), span, depth + 1, parts)
                } else if let Some(adt) = self.adts.get(name) {
                    if adt.tparams.len() != args.len() {
                        return Err(syntax_err(
                            span,
                            format!(
                                "ADT '{name}' expects {} type arg(s), got {}",
                                adt.tparams.len(),
                                args.len()
                            ),
                        ));
                    }
                    let sub: BTreeMap<String, CType> = adt
                        .tparams
                        .iter()
                        .cloned()
                        .zip(args.iter().cloned())
                        .collect();
                    let mut vtys = Vec::with_capacity(adt.variants.len());
                    for (_, vpay) in &adt.variants {
                        vtys.push(self.resolve_within(
                            &vpay.subst(&sub),
                            span,
                            depth + 1,
                            parts,
                        )?);
                    }
                    Ok(Type::Sum(vtys))
                } else {
                    Err(syntax_err(
                        span,
                        format!("unknown parametric type or ADT '{name}'"),
                    ))
                }
            }
        }
    }

    /// Whether a declared type has a variant of this name.
    fn is_variant(&self, name: &str) -> bool {
        self.ctors.contains_key(name) || self.ambiguous_bare_ctors.contains(name)
    }

    /// What to say about a word that names no value. A variant that two types have needs the name of its type.
    fn unknown_word(&self, what: &str, word: &str, span: Span) -> Diagnostic {
        let has = |adt: &&AdtDef| adt.variants.iter().any(|(v, _)| v == word);
        let own: Vec<&AdtDef> = self.adts.values().filter(has).collect();
        let [a, b, ..] = own.as_slice() else {
            return syntax_err(span, format!("{what} '{word}'"));
        };
        let (a, b) = (&a.name, &b.name);
        let write = format!("write '{a}::{word}' or '{b}::{word}'");
        syntax_err(
            span,
            format!("'{word}' is a variant of '{a}' and of '{b}': {write}"),
        )
    }

    /// Whether a value of this declared type can have these variants.
    fn is_instance(&self, adt: &AdtDef, variants: &[Type]) -> bool {
        if adt.variants.len() != variants.len() {
            return false;
        }
        if let Some(rec) = self.rec_adts.get(&adt.name) {
            return matches!(rec.slot_sum_ty.canonicalize(), Type::Sum(slots) if slots == variants);
        }
        let params: BTreeSet<String> = adt.tparams.iter().cloned().collect();
        let mut bound = BTreeMap::new();
        for ((_, payload), ty) in adt.variants.iter().zip(variants) {
            unify_ctype_with_concrete(payload, ty, &params, self, &mut bound);
        }
        let ctype = |ty| concrete_type_to_ctype(ty, CType::unclear_sum);
        let known = |tp| bound.get(tp).map_or(CType::Unit, ctype);
        let sub = params.iter().map(|tp| (tp.clone(), known(tp))).collect();
        let plain = self.plain_sums.take();
        let fits = adt.variants.iter().zip(variants).all(|((_, payload), ty)| {
            let own = self.resolve_within(&payload.subst(&sub), adt.span, 0, &mut 0);
            own.is_ok_and(|own| own.canonicalize() == *ty)
        });
        self.plain_sums.replace(plain);
        fits
    }

    /// A written type without the aliases that name it.
    fn unfolded(&self, ty: &CType) -> CType {
        let mut ty = ty.clone();
        while let CType::Name(name) | CType::App(name, _) = &ty {
            let Some(alias) = self.aliases.get(name) else {
                break;
            };
            let args = match &ty {
                CType::App(_, args) => args.as_slice(),
                _ => &[],
            };
            let sub = alias.tparams.iter().cloned().zip(args.iter().cloned());
            ty = alias.body.subst(&sub.collect());
        }
        ty
    }

    /// The declared types that a value with these variants can have, because it doesn't carry the name of its type.
    fn declared_types(&self, variants: &[Type]) -> Vec<&AdtDef> {
        let adts = self.adts.values();
        adts.filter(|adt| self.is_instance(adt, variants)).collect()
    }

    /// The recursive types that a value of type `ty` can have. An arm that names a variant tells which one is meant.
    fn recursive_types(&self, ty: &Type, arms: &[Form]) -> Vec<&RecAdtMeta> {
        let mut found: Vec<&RecAdtMeta> = self.rec_adts.values().collect();
        found.retain(|rec| rec.arena_list_ty == *ty);
        for arm in arms {
            let Form::Paren(parts, _) = arm else { continue };
            let word = match parts.first() {
                Some(Form::Paren(pattern, _)) => pattern.first().and_then(Form::as_sym),
                pattern => pattern.and_then(Form::as_sym),
            };
            let names = |rec: &&RecAdtMeta| {
                let of = |(name, _): &(String, _)| {
                    word.is_some_and(|w| w == name || w == format!("{}::{name}", rec.name))
                };
                rec.variants.iter().any(of)
            };
            if found.iter().any(names) {
                found.retain(names);
            }
        }
        found
    }

    fn resolve_adt_instance(
        &self,
        adt_name: &str,
        targs: &[CType],
        span: Span,
    ) -> Result<(&AdtDef, Vec<Type>, Type), Diagnostic> {
        let Some(adt) = self.adts.get(adt_name) else {
            return Err(syntax_err(span, format!("unknown ADT '{adt_name}'")));
        };
        if adt.tparams.len() != targs.len() {
            return Err(syntax_err(
                span,
                format!(
                    "ADT '{adt_name}' expects {} type argument(s), got {}",
                    adt.tparams.len(),
                    targs.len()
                ),
            ));
        }
        let sub: BTreeMap<String, CType> = adt
            .tparams
            .iter()
            .cloned()
            .zip(targs.iter().cloned())
            .collect();
        let mut vtys = Vec::with_capacity(adt.variants.len());
        let mut parts = 1;
        for (_, vpay) in &adt.variants {
            vtys.push(self.resolve_within(&vpay.subst(&sub), span, 0, &mut parts)?);
        }
        let charged = self.budget.charge(parts);
        charged.map_err(|e| size_err(span, e))?;
        let sum_ty = Type::Sum(vtys.clone());
        Ok((adt, vtys, sum_ty))
    }
}

fn parse_angle_type_str(s: &str, sp: Span) -> Result<CType, Diagnostic> {
    let s = trim_space(s);
    if let Some(lt_pos) = s.find('<') {
        if !s.ends_with('>') {
            return Err(syntax_err(sp, format!("unclosed '<' in type '{s}'")));
        }
        let head = &s[..lt_pos];
        let inner = &s[lt_pos + 1..s.len() - 1];
        let mut args = Vec::new();
        let mut depth = 0i32;
        let mut seg_start = 0usize;
        for (i, ch) in inner.char_indices() {
            match ch {
                '<' => depth += 1,
                '>' => depth -= 1,
                ',' if depth == 0 => {
                    args.push(parse_angle_type_str(&inner[seg_start..i], sp)?);
                    seg_start = i + 1;
                }
                _ => {}
            }
        }
        if depth != 0 {
            return Err(syntax_err(sp, format!("mismatched '<>' in type '{s}'")));
        }
        let tail = trim_space(&inner[seg_start..]);
        if !tail.is_empty() {
            args.push(parse_angle_type_str(tail, sp)?);
        }
        return match (head, args.as_slice()) {
            ("O" | "Opt", [t]) => Ok(CType::Sum(vec![CType::Unit, t.clone()])),
            ("R" | "Res", [e, t]) => Ok(CType::Sum(vec![e.clone(), t.clone()])),
            ("L", [t]) => Ok(CType::List(Box::new(t.clone()))),
            ("M", [k, v]) => Ok(CType::Map(Box::new(k.clone()), Box::new(v.clone()))),
            ("P", ts) => Ok(CType::Tuple(ts.to_vec())),
            ("S", ts) => Ok(CType::Sum(ts.to_vec())),
            _ => Ok(CType::App(head.to_owned(), args)),
        };
    }
    match s {
        "u" | "unit" | "Unit" => Ok(CType::Unit),
        "b" | "bool" | "Bool" => Ok(CType::Bool),
        "i" | "i64" | "Int" => Ok(CType::I64),
        "y" | "bytes" | "Bytes" => Ok(CType::Bytes),
        "s" | "str" | "String" => Ok(CType::Str),
        "bi" | "BI" | "bigint" | "BigInt" => Ok(CType::Tuple(vec![
            CType::Bool,
            CType::List(Box::new(CType::I64)),
        ])),
        other => Ok(CType::Name(other.to_owned())),
    }
}

fn collect_debruijn_max(cty: &CType, max_idx: &mut Option<usize>) {
    match cty {
        CType::Name(s) => {
            if let Some(rest) = s.strip_prefix('\'') {
                if let Ok(idx) = rest.parse::<usize>() {
                    if idx <= 15 {
                        *max_idx = Some(max_idx.map_or(idx, |m| m.max(idx)));
                    }
                }
            }
        }
        CType::Tuple(xs) | CType::Sum(xs) | CType::App(_, xs) => {
            for x in xs {
                collect_debruijn_max(x, max_idx);
            }
        }
        CType::List(x) => collect_debruijn_max(x, max_idx),
        CType::Map(k, v) => {
            collect_debruijn_max(k, max_idx);
            collect_debruijn_max(v, max_idx);
        }
        _ => {}
    }
}

fn infer_debruijn_tparams(types: &[&CType]) -> Vec<String> {
    let mut max_idx = None;
    for ty in types {
        collect_debruijn_max(ty, &mut max_idx);
    }
    match max_idx {
        Some(k) => (0..=k).map(|i| format!("'{i}")).collect(),
        None => Vec::new(),
    }
}

fn parse_ctype(form: &Form) -> Result<CType, Diagnostic> {
    match form {
        Form::Sym(s, sp) => parse_angle_type_str(s, *sp),
        Form::Bracket(items, sp) => {
            if items.len() != 1 {
                return Err(syntax_err(
                    *sp,
                    "list type '[T]' requires exactly 1 element type",
                ));
            }
            Ok(CType::List(Box::new(parse_ctype(&items[0])?)))
        }
        Form::Brace(items, sp) => {
            if items.len() != 2 {
                return Err(syntax_err(
                    *sp,
                    "map type '{K V}' requires key and value types",
                ));
            }
            Ok(CType::Map(
                Box::new(parse_ctype(&items[0])?),
                Box::new(parse_ctype(&items[1])?),
            ))
        }
        Form::Paren(items, sp) => {
            if items.is_empty() {
                return Ok(CType::Unit);
            }
            let Some(head) = items[0].as_sym() else {
                return Err(syntax_err(
                    *sp,
                    "compound type '(...)' must start with '*', '+', 'tuple', 'sum', 'list', 'map', or ADT name",
                ));
            };
            match head {
                "*" | "tuple" => {
                    let mut out = Vec::with_capacity(items.len() - 1);
                    for f in &items[1..] {
                        out.push(parse_ctype(f)?);
                    }
                    Ok(CType::Tuple(out))
                }
                "+" | "sum" => {
                    let mut out = Vec::with_capacity(items.len() - 1);
                    for f in &items[1..] {
                        out.push(parse_ctype(f)?);
                    }
                    Ok(CType::Sum(out))
                }
                _ => {
                    let mut args = Vec::with_capacity(items.len() - 1);
                    for f in &items[1..] {
                        args.push(parse_ctype(f)?);
                    }
                    match (head, args.as_slice()) {
                        ("O" | "Opt", [t]) => Ok(CType::Sum(vec![CType::Unit, t.clone()])),
                        ("R" | "Res", [_, _]) => Ok(CType::Sum(args)),
                        ("list", [t]) => Ok(CType::List(Box::new(t.clone()))),
                        ("list", _) => Err(syntax_err(*sp, "'(list T)' requires 1 element type")),
                        ("map", [k, v]) => Ok(CType::Map(Box::new(k.clone()), Box::new(v.clone()))),
                        ("map", _) => Err(syntax_err(*sp, "'(map K V)' requires 2 types")),
                        _ => Ok(CType::App(head.to_owned(), args)),
                    }
                }
            }
        }
        other => Err(syntax_err(other.span(), "invalid type expression")),
    }
}

/// What `map`, `filter`, `fold` and `scan` hand to their function: an element of a list, or a byte.
fn sequence_element(seq_ty: &Type) -> Option<Type> {
    match seq_ty {
        Type::List(elem_ty) => Some((**elem_ty).clone()),
        Type::Bytes => Some(Type::I64),
        _ => None,
    }
}

fn sequence_length(seq_ty: &Type) -> InstOp {
    let sequence = Operand::Param(0);
    if *seq_ty == Type::Bytes {
        InstOp::BytesLen(sequence)
    } else {
        InstOp::ListLen(sequence)
    }
}

fn not_a_sequence(head: &str, span: Span) -> Diagnostic {
    syntax_err(
        span,
        format!("'{head}' first argument must be a List or Bytes, for text (str_to_bytes s)"),
    )
}

fn mangle_type(ty: &Type) -> String {
    match ty.canonicalize() {
        Type::Unit => "u".to_owned(),
        Type::Bool => "b".to_owned(),
        Type::I64 => "i".to_owned(),
        Type::Bytes => "y".to_owned(),
        Type::Str => "s".to_owned(),
        Type::Unknown => "x".to_owned(),
        Type::List(t) => format!("L_{}_", mangle_type(&t)),
        Type::Map(k, v) => format!("M_{}_{}_", mangle_type(&k), mangle_type(&v)),
        Type::Tuple(ts) => {
            let parts: Vec<String> = ts.iter().map(mangle_type).collect();
            format!("T{}_{}_", ts.len(), parts.join("_"))
        }
        Type::Sum(ts) => {
            let parts: Vec<String> = ts.iter().map(mangle_type).collect();
            format!("S{}_{}_", ts.len(), parts.join("_"))
        }
    }
}

// ============================================================================
// 3. Top-Level AST & Generic Function Monomorphizer
// ============================================================================

#[derive(Clone, Debug)]
struct FnTemplate {
    name: String,
    tparams: Vec<String>,
    params: Vec<CType>,
    ret: CType,
    effects: Effects,
    dec: Option<Form>,
    pre: Option<Form>,
    post: Option<Form>,
    body: Form,
    span: Span,
}

#[derive(Clone, Debug)]
struct TestDecl {
    name: String,
    effects: Effects,
    mocks: TestMocks,
    body: Form,
    span: Span,
}

// ============================================================================
// 4. Lowering Context: Monomorphization + Combinator Synthesis + SSA Flattening
// ============================================================================

#[derive(Clone, Debug)]
struct FnSig {
    _params: Vec<Type>,
    ret: Type,
}

/// The known signatures. Combinators and generic functions add new ones with larger types.
#[derive(Default)]
struct Sigs {
    known: BTreeMap<String, FnSig>,
    budget: TypeBudget,
}

impl Sigs {
    /// A failed charge stops the lowering after the current expression.
    fn insert(&mut self, name: String, sig: FnSig) {
        for ty in sig._params.iter().chain([&sig.ret]) {
            let _ = self.budget.charge(ty.parts());
        }
        self.known.insert(name, sig);
    }
}

impl std::ops::Deref for Sigs {
    type Target = BTreeMap<String, FnSig>;

    fn deref(&self) -> &Self::Target {
        &self.known
    }
}

/// The function `callee` runs for each element, for each number or as the arms of a `cata`.
struct Step {
    callee: String,
    /// What the source calls it. Empty for arms.
    written: String,
    operator: String,
    span: Span,
}

struct ModuleBuilder {
    tenv: TypeEnv,
    /// The signatures as the source writes them. A resolved type doesn't say which declared type it was.
    written: BTreeMap<String, (Vec<CType>, CType)>,
    /// What the type parameters of the function that is being lowered stand for.
    tparams: BTreeMap<String, CType>,
    generics: BTreeMap<String, FnTemplate>,
    /// The generic functions of which the program uses at least one instance.
    called_generics: BTreeSet<String>,
    sigs: Sigs,
    pending_mono: Vec<(FnTemplate, BTreeMap<String, CType>, String, usize)>,
    /// The instances of generic functions: name → function and types.
    instantiated_mono: BTreeMap<String, (String, Vec<Type>)>,
    synthesized_combinators: BTreeMap<String, RawNode>,
    /// The functions given to `foldi`, and where: each has to use the position it gets.
    indexed_steps: Vec<(String, Span)>,
    /// The functions that the loops of combinators and `cata` run. Such a loop has no effects.
    steps: Vec<Step>,
    /// The functions of this module, and whether it defines them itself or imports them. An operator with such a name needs a look.
    callable: BTreeMap<String, bool>,
    next_synth_id: usize,
}

impl ModuleBuilder {
    /// The type that a form names. Only here does a type parameter stand for a type: elsewhere its name is a name.
    fn named_type(&self, form: &Form) -> Result<Type, Diagnostic> {
        let ty = parse_ctype(form)?.subst(&self.tparams);
        self.tenv.resolve(&ty, form.span(), 0)
    }

    fn ensure_monomorphized(
        &mut self,
        base_name: &str,
        concrete_targs: &[Type],
        span: Span,
        mono_depth: usize,
    ) -> Result<String, Diagnostic> {
        if mono_depth > 24 {
            return Err(syntax_err(
                span,
                format!("polymorphic instantiation depth exceeded 24 on '{base_name}'"),
            ));
        }
        let Some(tmpl) = self.generics.get(base_name).cloned() else {
            return Err(syntax_err(
                span,
                format!("unknown generic function '@{base_name}'"),
            ));
        };
        if tmpl.tparams.len() != concrete_targs.len() {
            return Err(syntax_err(
                span,
                format!(
                    "generic function '@{base_name}' expects {} type argument(s), got {}",
                    tmpl.tparams.len(),
                    concrete_targs.len()
                ),
            ));
        }
        let mangled_parts: Vec<String> = concrete_targs.iter().map(mangle_type).collect();
        let spec_name = format!("{base_name}${}", mangled_parts.join("$"));
        let this = (base_name.to_owned(), concrete_targs.to_vec());
        if let Some(other) = self.instantiated_mono.get(&spec_name) {
            if *other != this {
                return Err(coded_err(
                    "E_DUPLICATE",
                    span,
                    format!("two functions would get the name '{spec_name}'"),
                ));
            }
        } else {
            self.instantiated_mono.insert(spec_name.clone(), this);
            self.called_generics.insert(base_name.to_owned());
            let mut tsub = BTreeMap::new();
            for (tp, ty) in tmpl.tparams.iter().zip(concrete_targs.iter()) {
                let charged = self.tenv.budget.charge(ty.parts());
                charged.map_err(|e| size_err(span, e))?;
                let ty = concrete_type_to_ctype(ty, CType::unclear_sum);
                tsub.insert(tp.clone(), ty);
            }
            let mut p_tys = Vec::with_capacity(tmpl.params.len());
            for p in &tmpl.params {
                p_tys.push(self.tenv.resolve(&p.subst(&tsub), tmpl.span, 0)?);
            }
            let r_ty = self.tenv.resolve(&tmpl.ret.subst(&tsub), tmpl.span, 0)?;
            // A type parameter says nothing about the type that stands for it.
            let nameless = tmpl
                .tparams
                .iter()
                .map(|tp| (tp.clone(), CType::nameless()));
            let nameless: BTreeMap<String, CType> = nameless.collect();
            let params = tmpl.params.iter().map(|p| p.subst(&nameless)).collect();
            let written = (params, tmpl.ret.subst(&nameless));
            self.written.insert(spec_name.clone(), written);
            self.sigs.insert(
                spec_name.clone(),
                FnSig {
                    _params: p_tys,
                    ret: r_ty,
                },
            );
            self.pending_mono
                .push((tmpl, tsub, spec_name.clone(), mono_depth + 1));
        }
        Ok(spec_name)
    }

    fn synthesize_range_combinator(&mut self) -> String {
        let name = "__comb.range".to_owned();
        if self.synthesized_combinators.contains_key(&name) {
            return name;
        }
        let list_i64 = Type::List(Box::new(Type::I64));
        let b0 = RawBlock {
            params: vec![],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![
                RawInst {
                    dst: 0,
                    op: RawInstOp::Resolved(InstOp::ListNew(Type::I64)),
                },
                RawInst {
                    dst: 1,
                    op: RawInstOp::Resolved(InstOp::Gt(Operand::Param(1), Operand::I64(0))),
                },
            ],
            term: Terminator::Br {
                cond: Operand::Reg(1),
                then_target: BranchTarget {
                    block: 1,
                    args: vec![Operand::I64(0), Operand::Reg(0)],
                },
                else_target: BranchTarget {
                    block: 3,
                    args: vec![Operand::Reg(0)],
                },
            },
        };
        let b1 = RawBlock {
            params: vec![Type::I64, list_i64.clone()],
            is_loop: true,
            inv: None,
            dec: Some(Operand::Reg(2)),
            insts: vec![
                RawInst {
                    dst: 2,
                    op: RawInstOp::Resolved(InstOp::Sub(Operand::Param(1), Operand::BlockParam(0))),
                },
                RawInst {
                    dst: 3,
                    op: RawInstOp::Resolved(InstOp::Lt(Operand::BlockParam(0), Operand::Param(1))),
                },
            ],
            term: Terminator::Br {
                cond: Operand::Reg(3),
                then_target: BranchTarget {
                    block: 2,
                    args: vec![Operand::BlockParam(0), Operand::BlockParam(1)],
                },
                else_target: BranchTarget {
                    block: 3,
                    args: vec![Operand::BlockParam(1)],
                },
            },
        };
        let b2 = RawBlock {
            params: vec![Type::I64, list_i64.clone()],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![
                RawInst {
                    dst: 4,
                    op: RawInstOp::Resolved(InstOp::WAdd(
                        Operand::Param(0),
                        Operand::BlockParam(0),
                    )),
                },
                RawInst {
                    dst: 5,
                    op: RawInstOp::Resolved(InstOp::ListPush(
                        Operand::BlockParam(1),
                        Operand::Reg(4),
                    )),
                },
                RawInst {
                    dst: 6,
                    op: RawInstOp::Resolved(InstOp::Add(Operand::BlockParam(0), Operand::I64(1))),
                },
            ],
            term: Terminator::Jmp(BranchTarget {
                block: 1,
                args: vec![Operand::Reg(6), Operand::Reg(5)],
            }),
        };
        let b3 = RawBlock {
            params: vec![list_i64.clone()],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![],
            term: Terminator::Ret(Operand::BlockParam(0)),
        };

        self.sigs.insert(
            name.clone(),
            FnSig {
                _params: vec![Type::I64, Type::I64],
                ret: list_i64.clone(),
            },
        );
        self.synthesized_combinators.insert(
            name.clone(),
            RawNode {
                bind: Some(name.clone()),
                kind: NodeKind::Fn,
                params: vec![Type::I64, Type::I64],
                return_type: list_i64,
                effects: Effects::new(),
                dec: None,
                pre: None,
                post: None,
                body: Some(RawRegion {
                    blocks: vec![b0, b1, b2, b3],
                }),
                mocks: TestMocks::default(),
            },
        );
        name
    }

    /// `seq_ty` is a list, or bytes, which a combinator reads as integers from 0 to 255.
    fn synthesize_list_combinator(
        &mut self,
        kind: &str, // "map", "fold", "foldi", "filter"
        seq_ty: &Type,
        out_or_acc_ty: &Type,
        callee_alias: &str,
        env_tys: &[Type],
    ) -> String {
        let over_bytes = *seq_ty == Type::Bytes;
        let folds = matches!(kind, "fold" | "foldi");
        let elem_ty = &sequence_element(seq_ty).expect("a list or bytes");
        let env_mangle: Vec<String> = env_tys.iter().map(mangle_type).collect();
        // The same step fits a list of integers and bytes, but the two loops differ.
        let name = format!(
            "__comb.{kind}.{callee_alias}.{}.{}.{}",
            if over_bytes {
                "bytes".to_owned()
            } else {
                mangle_type(elem_ty)
            },
            mangle_type(out_or_acc_ty),
            env_mangle.join("_")
        );
        if self.synthesized_combinators.contains_key(&name) {
            return name;
        }

        let acc_ty = match kind {
            "map" => Type::List(Box::new(out_or_acc_ty.clone())),
            "fold" | "foldi" => out_or_acc_ty.clone(),
            "filter" => Type::List(Box::new(elem_ty.clone())),
            _ => unreachable!(),
        };
        let length = RawInstOp::Resolved(sequence_length(seq_ty));
        let element = if over_bytes {
            InstOp::ByteAt
        } else {
            InstOp::ListGet
        };

        let mut params = vec![seq_ty.clone()];
        let env_param_offset: u32 = if folds {
            params.push(acc_ty.clone());
            2
        } else {
            1
        };
        params.extend_from_slice(env_tys);

        let (b0_insts, init_acc_op) = if folds {
            (vec![RawInst { dst: 0, op: length }], Operand::Param(1))
        } else {
            let new_elem_ty = if kind == "map" {
                out_or_acc_ty.clone()
            } else {
                elem_ty.clone()
            };
            (
                vec![
                    RawInst { dst: 0, op: length },
                    RawInst {
                        dst: 1,
                        op: RawInstOp::Resolved(InstOp::ListNew(new_elem_ty)),
                    },
                ],
                Operand::Reg(1),
            )
        };

        let b0 = RawBlock {
            params: vec![],
            is_loop: false,
            inv: None,
            dec: None,
            insts: b0_insts,
            term: Terminator::Jmp(BranchTarget {
                block: 1,
                args: vec![Operand::I64(0), init_acc_op],
            }),
        };
        let b1 = RawBlock {
            params: vec![Type::I64, acc_ty.clone()],
            is_loop: true,
            inv: None,
            dec: Some(Operand::Reg(2)),
            insts: vec![
                RawInst {
                    dst: 2,
                    op: RawInstOp::Resolved(InstOp::Sub(Operand::Reg(0), Operand::BlockParam(0))),
                },
                RawInst {
                    dst: 3,
                    op: RawInstOp::Resolved(InstOp::Lt(Operand::BlockParam(0), Operand::Reg(0))),
                },
            ],
            term: Terminator::Br {
                cond: Operand::Reg(3),
                then_target: BranchTarget {
                    block: 2,
                    args: vec![Operand::BlockParam(0), Operand::BlockParam(1)],
                },
                else_target: BranchTarget {
                    block: 5,
                    args: vec![Operand::BlockParam(1)],
                },
            },
        };
        let b2 = RawBlock {
            params: vec![Type::I64, acc_ty.clone()],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![RawInst {
                dst: 4,
                op: RawInstOp::Resolved(element(Operand::Param(0), Operand::BlockParam(0))),
            }],
            term: Terminator::Match {
                scrutinee: Operand::Reg(4),
                arms: vec![
                    BranchTarget {
                        block: 3,
                        args: vec![Operand::BlockParam(1)],
                    },
                    BranchTarget {
                        block: 4,
                        args: vec![Operand::BlockParam(0), Operand::BlockParam(1)],
                    },
                ],
            },
        };
        let b3 = RawBlock {
            params: vec![Type::Unit, acc_ty.clone()],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![],
            term: Terminator::Ret(Operand::BlockParam(1)),
        };

        let mut call_args = Vec::new();
        if folds {
            // `@fn(acc, elem, ...env)`, or `@fn(acc, index, elem, ...env)`
            call_args.push(Operand::BlockParam(2));
            if kind == "foldi" {
                call_args.push(Operand::BlockParam(1));
            }
            call_args.push(Operand::BlockParam(0));
        } else {
            // `@fn(elem, ...env)`
            call_args.push(Operand::BlockParam(0));
        }
        for i in 0..env_tys.len() {
            call_args.push(Operand::Param(env_param_offset + i as u32));
        }

        let target = if let Some(hex) = callee_alias.strip_prefix('#') {
            RawCallTarget::Node(NodeId::from_hex(hex).unwrap_or_default())
        } else {
            RawCallTarget::Alias(callee_alias.to_owned())
        };

        let (b4_insts, next_acc_op) = match kind {
            "map" => (
                vec![
                    RawInst {
                        dst: 5,
                        op: RawInstOp::Call(target, call_args),
                    },
                    RawInst {
                        dst: 6,
                        op: RawInstOp::Resolved(InstOp::ListPush(
                            Operand::BlockParam(2),
                            Operand::Reg(5),
                        )),
                    },
                    RawInst {
                        dst: 7,
                        op: RawInstOp::Resolved(InstOp::Add(
                            Operand::BlockParam(1),
                            Operand::I64(1),
                        )),
                    },
                ],
                (7u32, Operand::Reg(6)),
            ),
            "fold" | "foldi" => (
                vec![
                    RawInst {
                        dst: 5,
                        op: RawInstOp::Call(target, call_args),
                    },
                    RawInst {
                        dst: 6,
                        op: RawInstOp::Resolved(InstOp::Add(
                            Operand::BlockParam(1),
                            Operand::I64(1),
                        )),
                    },
                ],
                (6u32, Operand::Reg(5)),
            ),
            "filter" => (
                vec![
                    RawInst {
                        dst: 5,
                        op: RawInstOp::Call(target, call_args),
                    },
                    RawInst {
                        dst: 6,
                        op: RawInstOp::Resolved(InstOp::ListPush(
                            Operand::BlockParam(2),
                            Operand::BlockParam(0),
                        )),
                    },
                    RawInst {
                        dst: 7,
                        op: RawInstOp::Resolved(InstOp::Sel(
                            Operand::Reg(5),
                            Operand::Reg(6),
                            Operand::BlockParam(2),
                        )),
                    },
                    RawInst {
                        dst: 8,
                        op: RawInstOp::Resolved(InstOp::Add(
                            Operand::BlockParam(1),
                            Operand::I64(1),
                        )),
                    },
                ],
                (8u32, Operand::Reg(7)),
            ),
            _ => unreachable!(),
        };

        let b4 = RawBlock {
            params: vec![elem_ty.clone(), Type::I64, acc_ty.clone()],
            is_loop: false,
            inv: None,
            dec: None,
            insts: b4_insts,
            term: Terminator::Jmp(BranchTarget {
                block: 1,
                args: vec![Operand::Reg(next_acc_op.0), next_acc_op.1],
            }),
        };
        let b5 = RawBlock {
            params: vec![acc_ty.clone()],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![],
            term: Terminator::Ret(Operand::BlockParam(0)),
        };

        self.sigs.insert(
            name.clone(),
            FnSig {
                _params: params.clone(),
                ret: acc_ty.clone(),
            },
        );
        self.synthesized_combinators.insert(
            name.clone(),
            RawNode {
                bind: Some(name.clone()),
                kind: NodeKind::Fn,
                params,
                return_type: acc_ty,
                effects: Effects::new(),
                dec: None,
                pre: None,
                post: None,
                body: Some(RawRegion {
                    blocks: vec![b0, b1, b2, b3, b4, b5],
                }),
                mocks: TestMocks::default(),
            },
        );
        name
    }

    fn synthesize_bfc_fn(
        &mut self,
        name: &str,
        params: Vec<Type>,
        ret: Type,
        body_src: &str,
    ) -> String {
        if self.synthesized_combinators.contains_key(name) {
            return name.to_owned();
        }
        self.sigs.insert(
            name.to_owned(),
            FnSig {
                _params: params.clone(),
                ret: ret.clone(),
            },
        );
        let toks = lex_compact(body_src).expect("valid internal .bfc helper lex");
        let form = FormReader::new(toks)
            .next_form()
            .expect("valid internal .bfc helper form");
        let tparams = std::mem::take(&mut self.tparams);
        let callable = std::mem::take(&mut self.callable);
        let region = RegionBuilder::new(self, Some(name), &params, &ret, 0)
            .lower_region_form(&form)
            .expect("valid internal .bfc helper lowering");
        self.tparams = tparams;
        self.callable = callable;
        self.synthesized_combinators.insert(
            name.to_owned(),
            RawNode {
                bind: Some(name.to_owned()),
                kind: NodeKind::Fn,
                params,
                return_type: ret,
                effects: Effects::new(),
                dec: None,
                pre: None,
                post: None,
                body: Some(region),
                mocks: TestMocks::default(),
            },
        );
        name.to_owned()
    }

    /// Synthesizes `(a * b) >> shift` (`1 <= shift <= 30`), exact wherever the result fits. With `a = q*2^k + r`
    /// it is `q*b + ((r*b) >> k)`. `q` and `r` have the sign of `a`, so if `q*b` is too large, the sum is as well;
    /// the second part always fits.
    fn synthesize_mul_shr_helper(&mut self, shift: u32) -> String {
        let name = format!("__fp.mul_shr_{shift}");
        if self.synthesized_combinators.contains_key(&name) {
            return name;
        }
        self.synthesize_bfc_fn(
            "__fp.smul",
            vec![Type::I64, Type::I64],
            Type::I64,
            "(smul $0 $1)",
        );
        self.synthesize_bfc_fn(
            "__fp.sadd",
            vec![Type::I64, Type::I64],
            Type::I64,
            "(sadd $0 $1)",
        );
        let mask = (1i64 << shift) - 1;
        let scale = 1i64 << shift;
        let body = format!(
            "(let ((r (% $0 {scale})) \
                   (part (w+ (w* r (>> $1 {shift})) (>> (w* r (band $1 {mask})) {shift})))) \
               (@__fp.sadd (@__fp.smul (/ $0 {scale}) $1) part))"
        );
        self.synthesize_bfc_fn(&name, vec![Type::I64, Type::I64], Type::I64, &body)
    }

    /// Synthesizes a total, deductively `Proven` decimal formatter `i64 -> str` via 19-digit structural fold.
    fn synthesize_i64_to_str_helper(&mut self) -> String {
        let name = "__fmt.i64_to_str";
        if self.synthesized_combinators.contains_key(name) {
            return name.to_owned();
        }
        let state_ty = Type::Tuple(vec![Type::I64, Type::Str]);
        let step_body = "(let ((rem (.0 $0)) (acc (.1 $0))) \
            (if (<= rem 0) \
              $0 \
              (let ((d (band (% rem 10) 15)) \
                    (q (/ rem 10)) \
                    (hi (+ d 1)) \
                    (ch (match (str_slice \"0123456789\" d hi) ((_) \"\") ((c) c)))) \
                (tup q (str_concat ch acc)))))";
        self.synthesize_bfc_fn(
            "__fmt.digit_step",
            vec![state_ty.clone(), Type::I64],
            state_ty,
            step_body,
        );
        let main_body = "(if (== $0 0) \
            \"0\" \
            (if (== $0 -9223372036854775808) \
              \"-9223372036854775808\" \
              (let ((neg (< $0 0)) \
                    (mag (if neg (ssub 0 $0) $0)) \
                    (st (fold (range 0 19) (tup mag \"\") @__fmt.digit_step)) \
                    (digits (.1 st))) \
                (if neg (str_concat \"-\" digits) digits))))";
        self.synthesize_bfc_fn(name, vec![Type::I64], Type::Str, main_body)
    }

    /// Synthesizes a total, deductively `Proven` byte-buffer packer `List<i64> -> bytes` via 256-byte LUT slice.
    fn synthesize_u8_list_to_bytes_helper(&mut self) -> String {
        let name = "__fmt.u8_list_to_bytes";
        if self.synthesized_combinators.contains_key(name) {
            return name.to_owned();
        }
        let mut lut_hex = String::with_capacity(512);
        for b in 0u8..=255u8 {
            use std::fmt::Write;
            let _ = write!(&mut lut_hex, "{b:02x}");
        }
        let step_body = format!(
            "(let ((idx (band $1 255)) \
                   (hi (+ idx 1)) \
                   (chunk (match (bytes_slice b\"{lut_hex}\" idx hi) ((_) b\"\") ((bs) bs)))) \
               (bytes_concat $0 chunk))"
        );
        self.synthesize_bfc_fn(
            "__fmt.push_u8",
            vec![Type::Bytes, Type::I64],
            Type::Bytes,
            &step_body,
        );
        self.synthesize_bfc_fn(
            name,
            vec![Type::List(Box::new(Type::I64))],
            Type::Bytes,
            "(fold $0 b\"\" @__fmt.push_u8)",
        )
    }

    fn synthesize_tabulate_combinator(
        &mut self,
        out_elem_ty: &Type,
        callee_alias: &str,
        env_tys: &[Type],
    ) -> String {
        let env_mangle: Vec<String> = env_tys.iter().map(mangle_type).collect();
        let name = format!(
            "__comb.tabulate.{callee_alias}.{}.{}",
            mangle_type(out_elem_ty),
            env_mangle.join("_")
        );
        if self.synthesized_combinators.contains_key(&name) {
            return name;
        }
        let out_list_ty = Type::List(Box::new(out_elem_ty.clone()));
        let mut params = vec![Type::I64];
        params.extend_from_slice(env_tys);

        let b0 = RawBlock {
            params: vec![],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![
                RawInst {
                    dst: 0,
                    op: RawInstOp::Resolved(InstOp::ListNew(out_elem_ty.clone())),
                },
                RawInst {
                    dst: 1,
                    op: RawInstOp::Resolved(InstOp::Gt(Operand::Param(0), Operand::I64(0))),
                },
            ],
            term: Terminator::Br {
                cond: Operand::Reg(1),
                then_target: BranchTarget {
                    block: 1,
                    args: vec![Operand::I64(0), Operand::Reg(0)],
                },
                else_target: BranchTarget {
                    block: 3,
                    args: vec![Operand::Reg(0)],
                },
            },
        };
        let b1 = RawBlock {
            params: vec![Type::I64, out_list_ty.clone()],
            is_loop: true,
            inv: None,
            dec: Some(Operand::Reg(2)),
            insts: vec![
                RawInst {
                    dst: 2,
                    op: RawInstOp::Resolved(InstOp::Sub(Operand::Param(0), Operand::BlockParam(0))),
                },
                RawInst {
                    dst: 3,
                    op: RawInstOp::Resolved(InstOp::Lt(Operand::BlockParam(0), Operand::Param(0))),
                },
            ],
            term: Terminator::Br {
                cond: Operand::Reg(3),
                then_target: BranchTarget {
                    block: 2,
                    args: vec![Operand::BlockParam(0), Operand::BlockParam(1)],
                },
                else_target: BranchTarget {
                    block: 3,
                    args: vec![Operand::BlockParam(1)],
                },
            },
        };
        let mut call_args = Vec::with_capacity(1 + env_tys.len());
        call_args.push(Operand::BlockParam(0));
        for i in 0..env_tys.len() {
            call_args.push(Operand::Param(1 + i as u32));
        }
        let target = if let Some(hex) = callee_alias.strip_prefix('#') {
            RawCallTarget::Node(NodeId::from_hex(hex).unwrap_or_default())
        } else {
            RawCallTarget::Alias(callee_alias.to_owned())
        };
        let b2 = RawBlock {
            params: vec![Type::I64, out_list_ty.clone()],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![
                RawInst {
                    dst: 4,
                    op: RawInstOp::Call(target, call_args),
                },
                RawInst {
                    dst: 5,
                    op: RawInstOp::Resolved(InstOp::ListPush(
                        Operand::BlockParam(1),
                        Operand::Reg(4),
                    )),
                },
                RawInst {
                    dst: 6,
                    op: RawInstOp::Resolved(InstOp::Add(Operand::BlockParam(0), Operand::I64(1))),
                },
            ],
            term: Terminator::Jmp(BranchTarget {
                block: 1,
                args: vec![Operand::Reg(6), Operand::Reg(5)],
            }),
        };
        let b3 = RawBlock {
            params: vec![out_list_ty.clone()],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![],
            term: Terminator::Ret(Operand::BlockParam(0)),
        };

        self.sigs.insert(
            name.clone(),
            FnSig {
                _params: params.clone(),
                ret: out_list_ty.clone(),
            },
        );
        self.synthesized_combinators.insert(
            name.clone(),
            RawNode {
                bind: Some(name.clone()),
                kind: NodeKind::Fn,
                params,
                return_type: out_list_ty,
                effects: Effects::new(),
                dec: None,
                pre: None,
                post: None,
                body: Some(RawRegion {
                    blocks: vec![b0, b1, b2, b3],
                }),
                mocks: TestMocks::default(),
            },
        );
        name
    }

    fn ensure_fp_sat_helpers(&mut self) {
        self.synthesize_bfc_fn(
            "__fp.sadd",
            vec![Type::I64, Type::I64],
            Type::I64,
            "(sadd $0 $1)",
        );
        self.synthesize_bfc_fn(
            "__fp.ssub",
            vec![Type::I64, Type::I64],
            Type::I64,
            "(ssub $0 $1)",
        );
    }

    fn synthesize_rec_adt_shift_and_push(&mut self, rm: &RecAdtMeta) -> (String, String) {
        let shift_name = format!("__rec.shift.{}", rm.name);
        let push_name = format!("__rec.push.{}", rm.name);
        if !self.synthesized_combinators.contains_key(&push_name) {
            let p_params = vec![rm.arena_list_ty.clone(), rm.slot_sum_ty.clone()];
            let p_ret = rm.arena_list_ty.clone();
            self.sigs.insert(
                push_name.clone(),
                FnSig {
                    _params: p_params.clone(),
                    ret: p_ret.clone(),
                },
            );
            let mut rb = RegionBuilder::new(self, Some(&push_name), &p_params, &p_ret, 0);
            let pushed = rb.emit(
                InstOp::ListPush(Operand::Param(0), Operand::Param(1)),
                p_ret.clone(),
            );
            rb.blocks[rb.cur_block].term = Terminator::Ret(pushed);
            let body = RawRegion { blocks: rb.blocks };
            self.synthesized_combinators.insert(
                push_name.clone(),
                RawNode {
                    bind: Some(push_name.clone()),
                    kind: NodeKind::Fn,
                    params: p_params,
                    return_type: p_ret,
                    effects: Effects::new(),
                    dec: None,
                    pre: None,
                    post: None,
                    body: Some(body),
                    mocks: TestMocks::default(),
                },
            );
        }
        if !self.synthesized_combinators.contains_key(&shift_name) {
            self.ensure_fp_sat_helpers();
            let s_params = vec![rm.slot_sum_ty.clone(), Type::I64];
            let s_ret = rm.slot_sum_ty.clone();
            self.sigs.insert(
                shift_name.clone(),
                FnSig {
                    _params: s_params.clone(),
                    ret: s_ret.clone(),
                },
            );
            let mut rb = RegionBuilder::new(self, Some(&shift_name), &s_params, &s_ret, 0);
            let entry_b = rb.cur_block;
            let Type::Sum(vtys) = rm.slot_sum_ty.clone() else {
                unreachable!()
            };
            let mut arm_targets = Vec::with_capacity(vtys.len());
            let mut arm_exits = Vec::with_capacity(vtys.len());
            for (k, (_, shape)) in rm.variants.iter().enumerate() {
                let arm_b = rb.alloc_block(vec![vtys[k].clone()]);
                arm_targets.push(BranchTarget {
                    block: arm_b as u32,
                    args: vec![],
                });
                rb.cur_block = arm_b;
                let bp = rb.emit(InstOp::Copy(Operand::BlockParam(0)), vtys[k].clone());
                let new_pay = match shape {
                    RecVariantShape::Unit => Operand::Unit,
                    RecVariantShape::Single { is_rec: false, .. } => bp,
                    RecVariantShape::Single { is_rec: true, .. } => rb.emit_call(
                        RawCallTarget::Alias("__fp.sadd".to_owned()),
                        vec![bp, Operand::Param(1)],
                        Type::I64,
                    ),
                    RecVariantShape::Tuple { fields } => {
                        let mut f_ops = Vec::with_capacity(fields.len());
                        let mut f_tys = Vec::with_capacity(fields.len());
                        for (fi, (is_rec, fty)) in fields.iter().enumerate() {
                            let fv = rb.emit(InstOp::Proj(fi as u32, bp.clone()), fty.clone());
                            let adj = if *is_rec {
                                rb.emit_call(
                                    RawCallTarget::Alias("__fp.sadd".to_owned()),
                                    vec![fv, Operand::Param(1)],
                                    Type::I64,
                                )
                            } else {
                                fv
                            };
                            f_ops.push(adj);
                            f_tys.push(fty.clone());
                        }
                        rb.emit(InstOp::Tup(f_ops), Type::Tuple(f_tys))
                    }
                };
                let inj = rb.emit(
                    InstOp::Inj(k as u32, rm.slot_sum_ty.clone(), new_pay),
                    rm.slot_sum_ty.clone(),
                );
                arm_exits.push((rb.cur_block, inj));
            }
            let join_b = rb.alloc_block(vec![s_ret.clone()]);
            rb.blocks[entry_b].term = Terminator::Match {
                scrutinee: Operand::Param(0),
                arms: arm_targets,
            };
            for (eb, val) in arm_exits {
                rb.blocks[eb].term = Terminator::Jmp(BranchTarget {
                    block: join_b as u32,
                    args: vec![val],
                });
            }
            rb.cur_block = join_b;
            rb.blocks[join_b].term = Terminator::Ret(Operand::BlockParam(0));
            let body = RawRegion { blocks: rb.blocks };
            self.synthesized_combinators.insert(
                shift_name.clone(),
                RawNode {
                    bind: Some(shift_name.clone()),
                    kind: NodeKind::Fn,
                    params: s_params,
                    return_type: s_ret,
                    effects: Effects::new(),
                    dec: None,
                    pre: None,
                    post: None,
                    body: Some(body),
                    mocks: TestMocks::default(),
                },
            );
        }
        (shift_name, push_name)
    }

    /// Synthesizes total, deductively `Proven` base-10^9 arbitrary-precision `BigInt` (`bi`) helpers.
    fn ensure_bigint_helpers(&mut self) {
        if self.synthesized_combinators.contains_key("__bi.to_str") {
            return;
        }
        self.ensure_fp_sat_helpers();
        let _ = self.synthesize_i64_to_str_helper();
        let list_i = Type::List(Box::new(Type::I64));
        let bi_ty = Type::Tuple(vec![Type::Bool, list_i.clone()]);

        self.synthesize_bfc_fn(
            "__bi.rev_step",
            vec![list_i.clone(), Type::I64, list_i.clone(), Type::I64],
            list_i.clone(),
            "(let ((idx (@__fp.ssub (@__fp.ssub $3 1) $1)) \
                   (v (match (list_get $2 idx) ((_) 0) ((d) (clamp d 0 999999999))))) \
               (list_push $0 v))",
        );
        self.synthesize_bfc_fn(
            "__bi.rev_i64",
            vec![list_i.clone()],
            list_i.clone(),
            "(let ((n (list_len $0))) \
               (fold (range 0 n) (list_new i) @__bi.rev_step $0 n))",
        );

        let norm_st = Type::Tuple(vec![Type::Bool, list_i.clone()]);
        self.synthesize_bfc_fn(
            "__bi.norm_step",
            vec![norm_st.clone(), Type::I64, list_i.clone(), Type::I64],
            norm_st,
            "(let ((seen (.0 $0)) \
                   (kept (.1 $0)) \
                   (idx (@__fp.ssub (@__fp.ssub $3 1) $1)) \
                   (d (match (list_get $2 idx) ((_) 0) ((x) (clamp x 0 999999999))))) \
               (if (| seen (> d 0)) \
                 (tup true (list_push kept d)) \
                 $0))",
        );
        self.synthesize_bfc_fn(
            "__bi.norm_mag",
            vec![list_i.clone()],
            list_i.clone(),
            "(let ((n (list_len $0)) \
                   (st (fold (range 0 n) (tup false (list_new i)) @__bi.norm_step $0 n))) \
               (@__bi.rev_i64 (.1 st)))",
        );

        self.synthesize_bfc_fn(
            "__bi.from_i64",
            vec![Type::I64],
            bi_ty.clone(),
            "(if (== $0 0) \
               (tup false (list_new i)) \
               (if (<= $0 -9223372036854775808) \
                 (tup true (list i 854775808 223372036 9)) \
                 (let ((neg (< $0 0)) \
                       (mag (if neg (- 0 $0) $0)) \
                       (d0 (% mag 1000000000)) \
                       (q1 (/ mag 1000000000)) \
                       (d1 (% q1 1000000000)) \
                       (d2 (/ q1 1000000000))) \
                   (tup neg (@__bi.norm_mag (list i d0 d1 d2))))))",
        );

        self.synthesize_bfc_fn(
            "__bi.cmp_step",
            vec![
                Type::I64,
                Type::I64,
                list_i.clone(),
                list_i.clone(),
                Type::I64,
            ],
            Type::I64,
            "(if (!= $0 0) \
               $0 \
               (let ((idx (@__fp.ssub (@__fp.ssub $4 1) $1)) \
                     (da (match (list_get $2 idx) ((_) 0) ((x) x))) \
                     (db (match (list_get $3 idx) ((_) 0) ((x) x)))) \
                 (if (< da db) -1 (if (> da db) 1 0))))",
        );
        self.synthesize_bfc_fn(
            "__bi.cmp_mag",
            vec![list_i.clone(), list_i.clone()],
            Type::I64,
            "(let ((a (@__bi.norm_mag $0)) \
                   (b (@__bi.norm_mag $1)) \
                   (la (list_len a)) \
                   (lb (list_len b))) \
               (if (< la lb) \
                 -1 \
                 (if (> la lb) \
                   1 \
                   (fold (range 0 la) 0 @__bi.cmp_step a b la))))",
        );
        self.synthesize_bfc_fn(
            "__bi.cmp",
            vec![bi_ty.clone(), bi_ty.clone()],
            Type::I64,
            "(let ((ma (@__bi.norm_mag (.1 $0))) \
                   (mb (@__bi.norm_mag (.1 $1))) \
                   (na (& (.0 $0) (> (list_len ma) 0))) \
                   (nb (& (.0 $1) (> (list_len mb) 0)))) \
               (if (& na (! nb)) \
                 -1 \
                 (if (& (! na) nb) \
                   1 \
                   (let ((cm (@__bi.cmp_mag ma mb))) \
                     (if na (@__fp.ssub 0 cm) cm)))))",
        );

        let carry_st = Type::Tuple(vec![Type::I64, list_i.clone()]);
        self.synthesize_bfc_fn(
            "__bi.add_step",
            vec![carry_st.clone(), Type::I64, list_i.clone(), list_i.clone()],
            carry_st.clone(),
            "(let ((c (clamp (.0 $0) 0 1)) \
                   (out (.1 $0)) \
                   (da (match (list_get $2 $1) ((_) 0) ((x) (clamp x 0 999999999)))) \
                   (db (match (list_get $3 $1) ((_) 0) ((x) (clamp x 0 999999999)))) \
                   (s (+ (+ da db) c))) \
               (tup (/ s 1000000000) (list_push out (% s 1000000000))))",
        );
        self.synthesize_bfc_fn(
            "__bi.add_mag",
            vec![list_i.clone(), list_i.clone()],
            list_i.clone(),
            "(let ((la (list_len $0)) \
                   (lb (list_len $1)) \
                   (mx (if (> la lb) la lb)) \
                   (n (@__fp.sadd mx 1)) \
                   (st (fold (range 0 n) (tup 0 (list_new i)) @__bi.add_step $0 $1))) \
               (@__bi.norm_mag (.1 st)))",
        );
        self.synthesize_bfc_fn(
            "__bi.sub_step",
            vec![carry_st.clone(), Type::I64, list_i.clone(), list_i.clone()],
            carry_st.clone(),
            "(let ((bw (clamp (.0 $0) 0 1)) \
                   (out (.1 $0)) \
                   (da (match (list_get $2 $1) ((_) 0) ((x) (clamp x 0 999999999)))) \
                   (db (match (list_get $3 $1) ((_) 0) ((x) (clamp x 0 999999999)))) \
                   (df (- (- da db) bw))) \
               (if (< df 0) \
                 (tup 1 (list_push out (+ df 1000000000))) \
                 (tup 0 (list_push out df))))",
        );
        self.synthesize_bfc_fn(
            "__bi.sub_mag",
            vec![list_i.clone(), list_i.clone()],
            list_i.clone(),
            "(let ((n (list_len $0)) \
                   (st (fold (range 0 n) (tup 0 (list_new i)) @__bi.sub_step $0 $1))) \
               (@__bi.norm_mag (.1 st)))",
        );

        self.synthesize_bfc_fn(
            "__bi.add",
            vec![bi_ty.clone(), bi_ty.clone()],
            bi_ty.clone(),
            "(let ((ma (@__bi.norm_mag (.1 $0))) \
                   (mb (@__bi.norm_mag (.1 $1))) \
                   (na (& (.0 $0) (> (list_len ma) 0))) \
                   (nb (& (.0 $1) (> (list_len mb) 0)))) \
               (if (== na nb) \
                 (let ((m (@__bi.add_mag ma mb))) \
                   (tup (& na (> (list_len m) 0)) m)) \
                 (let ((cm (@__bi.cmp_mag ma mb))) \
                   (if (== cm 0) \
                     (tup false (list_new i)) \
                     (if (> cm 0) \
                       (tup na (@__bi.sub_mag ma mb)) \
                       (tup nb (@__bi.sub_mag mb ma)))))))",
        );
        self.synthesize_bfc_fn(
            "__bi.neg",
            vec![bi_ty.clone()],
            bi_ty.clone(),
            "(let ((m (@__bi.norm_mag (.1 $0)))) \
               (tup (& (! (.0 $0)) (> (list_len m) 0)) m))",
        );
        self.synthesize_bfc_fn(
            "__bi.sub",
            vec![bi_ty.clone(), bi_ty.clone()],
            bi_ty.clone(),
            "(@__bi.add $0 (@__bi.neg $1))",
        );

        self.synthesize_bfc_fn("__bi.zero_elem", vec![Type::I64], Type::I64, "0");
        self.synthesize_bfc_fn(
            "__bi.mul_limb_step",
            vec![carry_st.clone(), Type::I64, list_i.clone(), Type::I64],
            carry_st,
            "(let ((c (clamp (.0 $0) 0 999999999)) \
                   (out (.1 $0)) \
                   (da (match (list_get $2 $1) ((_) 0) ((x) (clamp x 0 999999999)))) \
                   (bd (clamp $3 0 999999999)) \
                   (p (+ (* da bd) c))) \
               (tup (/ p 1000000000) (list_push out (% p 1000000000))))",
        );
        self.synthesize_bfc_fn(
            "__bi.mul_limb",
            vec![list_i.clone(), Type::I64, Type::I64],
            list_i.clone(),
            "(let ((bd (clamp $1 0 999999999))) \
               (if (== bd 0) \
                 (list_new i) \
                 (let ((zeros (map (range 0 $2) @__bi.zero_elem)) \
                       (n (@__fp.sadd (list_len $0) 1)) \
                       (st (fold (range 0 n) (tup 0 zeros) @__bi.mul_limb_step $0 bd))) \
                   (@__bi.norm_mag (.1 st)))))",
        );
        self.synthesize_bfc_fn(
            "__bi.mul_outer_step",
            vec![list_i.clone(), Type::I64, list_i.clone(), list_i.clone()],
            list_i.clone(),
            "(let ((db (match (list_get $3 $1) ((_) 0) ((x) (clamp x 0 999999999)))) \
                   (part (@__bi.mul_limb $2 db $1))) \
               (@__bi.add_mag $0 part))",
        );
        self.synthesize_bfc_fn(
            "__bi.mul",
            vec![bi_ty.clone(), bi_ty.clone()],
            bi_ty.clone(),
            "(let ((ma (@__bi.norm_mag (.1 $0))) \
                   (mb (@__bi.norm_mag (.1 $1))) \
                   (lb (list_len mb)) \
                   (pm (fold (range 0 lb) (list_new i) @__bi.mul_outer_step ma mb)) \
                   (nz (> (list_len pm) 0)) \
                   (na (& (.0 $0) (> (list_len ma) 0))) \
                   (nb (& (.0 $1) (> lb 0)))) \
               (tup (& nz (!= na nb)) pm))",
        );

        self.synthesize_bfc_fn(
            "__bi.fmt_limb_step",
            vec![Type::Str, Type::I64, list_i.clone(), Type::I64],
            Type::Str,
            "(let ((idx (@__fp.ssub (@__fp.ssub $3 2) $1)) \
                   (d (match (list_get $2 idx) ((_) 0) ((x) (clamp x 0 999999999)))) \
                   (s10 (i64_to_str (+ 1000000000 d))) \
                   (pad9 (match (str_slice s10 1 10) ((_) \"000000000\") ((sub) sub)))) \
               (str_concat $0 pad9))",
        );
        self.synthesize_bfc_fn(
            "__bi.to_str",
            vec![bi_ty],
            Type::Str,
            "(let ((m (@__bi.norm_mag (.1 $0))) \
                   (n (list_len m))) \
               (if (== n 0) \
                 \"0\" \
                 (let ((msd_idx (@__fp.ssub n 1)) \
                       (msd (match (list_get m msd_idx) ((_) 0) ((x) (clamp x 0 999999999)))) \
                       (head (i64_to_str msd)) \
                       (rem_cnt (@__fp.ssub n 1)) \
                       (digits (fold (range 0 rem_cnt) head @__bi.fmt_limb_step m n))) \
                   (if (.0 $0) (str_concat \"-\" digits) digits))))",
        );
    }
}

/// A sum becomes one without a name: the source doesn't say here whether its type is declared.
fn concrete_type_to_ctype(ty: &Type, sum: fn(Vec<CType>) -> CType) -> CType {
    let part = |ty: &Type| concrete_type_to_ctype(ty, sum);
    match ty.canonicalize() {
        Type::Unit => CType::Unit,
        Type::Bool => CType::Bool,
        Type::I64 => CType::I64,
        Type::Bytes => CType::Bytes,
        Type::Str => CType::Str,
        Type::Unknown => CType::Unit,
        Type::List(t) => CType::list_of(part(&t)),
        Type::Map(k, v) => CType::Map(Box::new(part(&k)), Box::new(part(&v))),
        Type::Tuple(ts) => CType::Tuple(ts.iter().map(part).collect()),
        Type::Sum(ts) => sum(ts.iter().map(part).collect()),
    }
}

// ============================================================================
// 5. Region & Expression Lowering (Algebraic Expr + Guarded Intrinsics + CFG)
// ============================================================================

/// The function that the arms of a `cata` stand in. They are lowered into one of their own, which nobody sees.
#[derive(Clone)]
struct Author {
    name: String,
    arity: usize,
    ret: Type,
}

/// Where an arm of `cata` finds a parameter of its author. No source can write a name with a blank.
fn outer_param(index: usize) -> String {
    format!("__outer p{index}")
}

struct RegionBuilder<'a> {
    mb: &'a mut ModuleBuilder,
    self_name: Option<&'a str>,
    fn_params: &'a [Type],
    fn_ret: &'a Type,
    mono_depth: usize,
    blocks: Vec<RawBlock>,
    cur_block: usize,
    next_reg: u32,
    reg_types: BTreeMap<u32, Type>,
    reg_budget: TypeBudget,
    in_test: bool,
    /// For the arms of a `cata` only.
    author: Option<Author>,
    /// For each operator around this place that has the name of a function: its arguments, and the types that they turned out to have.
    watched: Vec<Vec<(*const Form, Option<Type>)>>,
    /// The types of values as the source writes them, where the instructions don't tell.
    noted: BTreeMap<u32, CType>,
}

/// The operator that a head stands for. The prefix form writes some as calls of its own functions.
fn operator_of(head: &str) -> &str {
    match head.strip_prefix("@__bf2p_") {
        Some("sdiv") => "sdiv_or",
        Some("smod") => "smod_or",
        Some(name) if name != "byte" => name,
        _ => head,
    }
}

impl<'a> RegionBuilder<'a> {
    fn new(
        mb: &'a mut ModuleBuilder,
        self_name: Option<&'a str>,
        fn_params: &'a [Type],
        fn_ret: &'a Type,
        mono_depth: usize,
    ) -> Self {
        let entry = RawBlock {
            params: vec![],
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![],
            term: Terminator::Ret(Operand::Unit),
        };
        Self {
            mb,
            self_name,
            fn_params,
            fn_ret,
            mono_depth,
            blocks: vec![entry],
            cur_block: 0,
            next_reg: 0,
            reg_types: BTreeMap::new(),
            reg_budget: TypeBudget::default(),
            in_test: false,
            author: None,
            watched: Vec::new(),
            noted: BTreeMap::new(),
        }
    }

    /// The type that `ok`, `err`, `some`, `none` and the variants of a generic type take when nothing else names one.
    fn result_type(&self) -> Type {
        let ret = self.author.as_ref().map_or(self.fn_ret, |a| &a.ret);
        ret.canonicalize()
    }

    /// The function that holds the arms of a `cata` has no measure that it could compare.
    /// `callee` is empty for a call of the function itself.
    fn check_arm_call(&self, callee: &str, written: &str, sp: Span) -> Result<(), Diagnostic> {
        let own = |a: &Author| callee.is_empty() || a.name == callee;
        if !self.author.as_ref().is_some_and(own) {
            return Ok(());
        }
        Err(syntax_err(
            sp,
            format!("an arm of 'cata' can't call '{written}': the name of a recursive part is already its result"),
        ))
    }

    fn check_assert(&self, sp: Span) -> Result<(), Diagnostic> {
        if self.in_test {
            return Ok(());
        }
        Err(coded_err(
            "E_ASSERT_CONTEXT",
            sp,
            "'assert' is only permitted inside 'test' declarations",
        ))
    }

    // These cannot stop at a type that is too large, so `lower_expr` looks for it.
    fn charge_types<'t>(&self, types: impl IntoIterator<Item = &'t Type>) {
        for ty in types {
            let _ = self.mb.tenv.budget.charge(ty.parts());
        }
    }

    fn keep_type(&mut self, reg: u32, ty: Type) {
        let fits = self.reg_budget.charge(ty.parts()).is_ok();
        self.reg_types
            .insert(reg, if fits { ty } else { Type::Unknown });
    }

    fn alloc_block(&mut self, params: Vec<Type>) -> usize {
        self.charge_types(&params);
        let id = self.blocks.len();
        self.blocks.push(RawBlock {
            params,
            is_loop: false,
            inv: None,
            dec: None,
            insts: vec![],
            term: Terminator::Ret(Operand::Unit),
        });
        id
    }

    fn emit(&mut self, op: InstOp, ty: Type) -> Operand {
        let dst = self.next_reg;
        self.next_reg += 1;
        self.charge_types(op.types());
        self.keep_type(dst, ty);
        self.blocks[self.cur_block].insts.push(RawInst {
            dst,
            op: RawInstOp::Resolved(op),
        });
        Operand::Reg(dst)
    }

    fn emit_call(&mut self, target: RawCallTarget, args: Vec<Operand>, ty: Type) -> Operand {
        let dst = self.next_reg;
        self.next_reg += 1;
        self.keep_type(dst, ty);
        self.blocks[self.cur_block].insts.push(RawInst {
            dst,
            op: RawInstOp::Call(target, args),
        });
        Operand::Reg(dst)
    }

    fn operand_type(&self, op: &Operand) -> Type {
        match op {
            Operand::Unit => Type::Unit,
            Operand::Bool(_) => Type::Bool,
            Operand::I64(_) => Type::I64,
            Operand::Param(i) => self
                .fn_params
                .get(*i as usize)
                .cloned()
                .unwrap_or(Type::Unknown),
            Operand::Ret => self.fn_ret.clone(),
            Operand::BlockParam(i) => self.blocks[self.cur_block]
                .params
                .get(*i as usize)
                .cloned()
                .unwrap_or(Type::Unknown),
            Operand::Reg(r) => self.reg_types.get(r).cloned().unwrap_or(Type::Unknown),
        }
    }

    fn lower_region_form(&mut self, form: &Form) -> Result<RawRegion, Diagnostic> {
        if let Form::Paren(items, sp) = form {
            if items.first().and_then(Form::as_sym) == Some("cfg") {
                return self.lower_explicit_cfg(&items[1..], *sp);
            }
        }
        let locals = BTreeMap::new();
        let ret_op = self.lower_expr(form, &locals)?;
        self.blocks[self.cur_block].term = Terminator::Ret(ret_op);
        Ok(RawRegion {
            blocks: std::mem::take(&mut self.blocks),
        })
    }

    fn lower_expr(
        &mut self,
        form: &Form,
        locals: &BTreeMap<String, Operand>,
    ) -> Result<Operand, Diagnostic> {
        let operand = self.lower_form(form, locals)?;
        for budget in [&self.reg_budget, &self.mb.tenv.budget, &self.mb.sigs.budget] {
            budget.check().map_err(|e| size_err(form.span(), e))?;
        }
        if let Some(mut args) = self.watched.pop() {
            if let Some((_, seen)) = args.iter_mut().find(|(arg, _)| std::ptr::eq(*arg, form)) {
                *seen = Some(self.operand_type(&operand));
            }
            self.watched.push(args);
        }
        Ok(operand)
    }

    /// Whether the operator `head` stands where a function of this module with its name could be meant: Some(false) for an imported one.
    /// In the function itself, in what this program writes for the source, and behind a postfix `?` the operator is meant.
    fn twin(&self, head: &str, args: &[Form], sp: Span) -> Option<bool> {
        let own = *self.mb.callable.get(head)?;
        if !(OPERATORS.split(' ').any(|word| word == head)
            || head.starts_with('.')
            || self.mb.tenv.ctors.contains_key(head))
        {
            return None; // `(@f 1)` beside a declaration `fn @f`, which is another name
        }
        let here = self.author.as_ref().map(|a| a.name.as_str());
        let here = here.or(self.self_name).unwrap_or_default();
        let itself = here == head || here.strip_prefix(head).is_some_and(|r| r.starts_with('$'));
        let postfix = head == "try" && args.first().is_some_and(|a| a.span().byte < sp.byte);
        (!itself && !postfix && sp.line > 0).then_some(own)
    }

    /// The function with the name of the operator that begins this list, if it takes as many values: how to call it.
    fn namesake(&self, items: &[Form], sp: Span) -> Option<(String, String)> {
        let op = operator_of(items.first()?.as_sym()?);
        let own = self.twin(op, &items[1..], sp)?;
        let generic = self.mb.generics.get(op).map(|tmpl| tmpl.params.len());
        let takes = generic.or_else(|| self.mb.sigs.get(op).map(|sig| sig._params.len()));
        let whose = if own {
            "function of this module"
        } else {
            "imported function"
        };
        let cure = format!("for the {whose} write '(@{op} …)'");
        (takes == Some(items.len() - 1)).then(|| (op.to_owned(), cure))
    }

    /// Where the list `items` is refused, or an arm of its `match` or `case`, its own operator or one in it may have been meant as the
    /// function with that name. The complaint alone would lead away from that.
    fn name_function(&self, mut fault: Diagnostic, items: &[Form], sp: Span) -> Diagnostic {
        if self.mb.callable.is_empty() {
            return fault;
        }
        let told_at = |sp: Span| fault.message.starts_with(&syntax_err(sp, "").message);
        let at_arm = |arm: &Form| match arm {
            Form::Paren(parts, sp) => {
                told_at(*sp) || parts.first().is_some_and(|part| told_at(part.span()))
            }
            _ => false,
        };
        let head = items.first().and_then(Form::as_sym);
        let has_arms = matches!(head, Some("match" | "case"));
        let itself = told_at(sp);
        if !(itself || has_arms && items.iter().skip(2).any(at_arm)) {
            return fault;
        }
        let inner = |form: &Form| match form {
            Form::Paren(items, sp) => self.namesake(items, *sp),
            _ => None,
        };
        if let Some((_, cure)) = self.namesake(items, sp).filter(|_| itself) {
            fault.message.push_str(&format!("; {cure}"));
        } else if let Some((op, cure)) = items.iter().find_map(inner) {
            let is = self.kind_of(&op);
            let hint = format!("; '{op}' is the {is} here: {cure}");
            fault.message.push_str(&hint);
        }
        fault
    }

    fn kind_of(&self, op: &str) -> &'static str {
        if self.mb.tenv.ctors.contains_key(op) {
            "variant"
        } else {
            "operator"
        }
    }

    /// Whether the function `name` of this module takes arguments of these types and gives `result`.
    fn could_be_meant(&self, name: &str, types: &[Type], result: &Type, sp: Span) -> bool {
        let same = |a: &Type, b: &Type| a.canonicalize() == b.canonicalize();
        if let Some(tmpl) = self.mb.generics.get(name) {
            let Ok(found) = infer_generic_type_args(tmpl, types, &self.mb.tenv, sp) else {
                return false;
            };
            let found = found
                .iter()
                .map(|ty| concrete_type_to_ctype(ty, CType::unclear_sum));
            let found = tmpl.tparams.iter().cloned().zip(found).collect();
            let fits = |(param, ty): (&CType, &Type)| {
                let param = self.mb.tenv.resolve(&param.subst(&found), sp, 0);
                param.is_ok_and(|p| same(&p, ty))
            };
            return tmpl.params.iter().zip(types).all(fits) && fits((&tmpl.ret, result));
        }
        self.mb.sigs.get(name).is_some_and(|sig| {
            sig._params.len() == types.len()
                && sig._params.iter().zip(types).all(|(p, ty)| same(p, ty))
                && same(&sig.ret, result)
        })
    }

    /// A tuple of these values. It stops while the type grows, not when it has filled the memory.
    fn lower_tuple(
        &mut self,
        forms: &[Form],
        locals: &BTreeMap<String, Operand>,
    ) -> Result<Operand, Diagnostic> {
        let mut ops = Vec::with_capacity(forms.len());
        let mut tys = Vec::with_capacity(forms.len());
        let mut parts = 1;
        for form in forms {
            let op = self.lower_expr(form, locals)?;
            let ty = self.operand_type(&op);
            parts += ty.parts();
            if parts > MAX_TYPE_PARTS {
                return Err(size_err(form.span(), TypeBudget::type_too_large()));
            }
            ops.push(op);
            tys.push(ty);
        }
        let ty = if tys.is_empty() {
            Type::Unit
        } else {
            Type::Tuple(tys)
        };
        let part = |op| self.written_type(op).unwrap_or(CType::nameless());
        let declared = !self.mb.tenv.adts.is_empty();
        let written = declared.then(|| CType::Tuple(ops.iter().map(part).collect()));
        Ok(self.emit_noted(InstOp::Tup(ops), ty, written))
    }

    /// The value of the last expression. The others stand for what they do, so they must be unit:
    /// a comparison without `assert` or a result that nobody looks at would vanish without a word.
    fn lower_sequence(
        &mut self,
        forms: &[Form],
        locals: &BTreeMap<String, Operand>,
    ) -> Result<Operand, Diagnostic> {
        let mut last = Operand::Unit;
        for (i, form) in forms.iter().enumerate() {
            last = self.lower_expr(form, locals)?;
            let ty = self.operand_type(&last).canonicalize();
            if i + 1 < forms.len() && !matches!(ty, Type::Unit | Type::Unknown) {
                return Err(coded_err(
                    "E_DISCARD",
                    form.span(),
                    format!("this value ({ty}) would be thrown away, only the last one counts: use it, assert it, or drop it with (let ((_ EXPR)) ...)"),
                ));
            }
        }
        Ok(last)
    }

    fn lower_form(
        &mut self,
        form: &Form,
        locals: &BTreeMap<String, Operand>,
    ) -> Result<Operand, Diagnostic> {
        match form {
            Form::Str(s, _) => Ok(self.emit(InstOp::ConstStr(s.clone()), Type::Str)),
            Form::Bytes(b, _) => Ok(self.emit(InstOp::ConstBytes(b.clone()), Type::Bytes)),
            Form::Sym(s, sp) => {
                if s == "null" || s == "unit" {
                    return Ok(Operand::Unit);
                }
                if s == "true" {
                    return Ok(Operand::Bool(true));
                }
                if s == "false" {
                    return Ok(Operand::Bool(false));
                }
                if s == "$ret" || s == "$r" {
                    if self.author.is_some() {
                        return Err(coded_err(
                            "E_NAME",
                            *sp,
                            format!("'{s}' can't be read in an arm of 'cata': bind it before, (let ((r {s})) (cata …))"),
                        ));
                    }
                    return Ok(Operand::Ret);
                }
                if s == "none" {
                    if let Type::Sum(vtys) = self.result_type() {
                        if vtys.len() == 2 && vtys[0] == Type::Unit {
                            return self.lower_outcome(s, None, Type::Sum(vtys), Operand::Unit, *sp);
                        }
                    }
                }
                if let Some(rest) = s.strip_prefix('$') {
                    let idx = parse_u32_lit(rest)
                        .ok_or_else(|| syntax_err(*sp, format!("invalid parameter '{s}'")))?;
                    let author = self.author.as_ref();
                    let arity = author.map_or(self.fn_params.len(), |a| a.arity);
                    if idx as usize >= arity {
                        return Err(coded_err(
                            "E_NAME",
                            *sp,
                            format!("parameter '{s}' out of range (arity {arity})"),
                        ));
                    }
                    if author.is_some() {
                        return Ok(locals[&outer_param(idx as usize)].clone());
                    }
                    return Ok(Operand::Param(idx));
                }
                // Out here the numbers belong to the blocks that this lowering makes, which nobody sees.
                if s.starts_with(['^', '%']) {
                    let what = if s.starts_with('^') {
                        "block parameter"
                    } else {
                        "register"
                    };
                    return Err(syntax_err(
                        *sp,
                        format!("'{s}' is a {what}, which has a meaning only inside 'cfg'"),
                    ));
                }
                if let Some(n) = parse_compact_i64_literal(s) {
                    return Ok(Operand::I64(n));
                }
                if let Some(bound) = locals.get(s) {
                    return Ok(bound.clone());
                }
                // Zero-arg monomorphic ADT constructor (e.g. `Color::Red`, `Nil`, or unambiguous `Red`)
                if let Some((adt_name, v_idx)) = self.mb.tenv.ctors.get(s).cloned() {
                    if let Some(rm) = self.mb.tenv.rec_adts.get(&adt_name).cloned() {
                        if !matches!(rm.variants[v_idx].1, RecVariantShape::Unit) {
                            return Err(syntax_err(
                                *sp,
                                format!("recursive ADT variant '{s}' requires payload arguments"),
                            ));
                        }
                        let inj = self.emit(
                            InstOp::Inj(v_idx as u32, rm.slot_sum_ty.clone(), Operand::Unit),
                            rm.slot_sum_ty.clone(),
                        );
                        return Ok(self.emit(
                            InstOp::ListOf(rm.slot_sum_ty, vec![inj]),
                            rm.arena_list_ty,
                        ));
                    }
                    let sum_ty = match self.known_instance(&adt_name, &[], *sp)? {
                        Some(ty) => ty,
                        None => self.infer_instance(s, &Type::Unit, *sp)?,
                    };
                    if let Type::Sum(vtys) = &sum_ty {
                        if vtys[v_idx] != Type::Unit {
                            return Err(syntax_err(
                                *sp,
                                format!("variant '{s}' requires payload of type {}", vtys[v_idx]),
                            ));
                        }
                    }
                    return Ok(self.emit(
                        InstOp::Inj(v_idx as u32, sum_ty.clone(), Operand::Unit),
                        sum_ty,
                    ));
                }
                let types = &self.mb.tenv;
                Err(types.unknown_word("unbound identifier or invalid literal", s, *sp))
            }
            Form::Bracket(_, sp) | Form::Brace(_, sp) => Err(syntax_err(
                *sp,
                "unexpected '[' or '{' in expression position (use '(list T ...)' or '(...)' calls)",
            )),
            Form::Paren(items, sp) => {
                if items.is_empty() {
                    return Ok(Operand::Unit);
                }
                // Check for generic call head like `(@swap[i b] a b)` where token 0 is `@swap` and token 1 is `[i b]`,
                // OR `(Option::Some[i] val)` where token 0 is `Option::Some` and token 1 is `[i]`!
                let Some(head) = items[0].as_sym() else {
                    return Err(syntax_err(*sp, "expression list '(...)' must start with an operator or '@callee'"));
                };
                let args = &items[1..];
                let op = operator_of(head);
                let Some(own) = self.twin(op, args, *sp) else {
                    let lowered = self.lower_compound_expr(head, args, *sp, locals);
                    return lowered.map_err(|fault| self.name_function(fault, items, *sp));
                };
                self.watched
                    .push(args.iter().map(|a| (std::ptr::from_ref(a), None)).collect());
                let lowered = self.lower_compound_expr(head, args, *sp, locals);
                let seen = self.watched.pop().unwrap_or_default();
                let lowered = lowered.map_err(|fault| self.name_function(fault, items, *sp))?;
                let number = |a: &Form| a.as_sym().and_then(parse_compact_i64_literal).map(|_| Type::I64);
                let types: Option<Vec<Type>> = args
                    .iter()
                    .zip(seen)
                    .map(|(a, (_, ty))| ty.or_else(|| number(a)))
                    .collect();
                // One that gives another type can't be meant where the operator's value fits, and where that doesn't fit, a message says so.
                let result = self.operand_type(&lowered);
                if types.is_some_and(|types| self.could_be_meant(op, &types, &result, *sp)) {
                    let (whose, or) = if own {
                        ("function of this module", "give the function another name")
                    } else {
                        ("imported function", "don't import it")
                    };
                    let is = self.kind_of(op);
                    return Err(syntax_err(
                        *sp,
                        format!("'{op}' is the {is} here: write '(@{op} …)' for the {whose}, or {or}"),
                    ));
                }
                Ok(lowered)
            }
        }
    }

    /// A position below 0 is a habit from languages that count from the end. `len` gives the length of what it is a position in.
    /// A test may try what lies outside.
    fn check_position(&self, at: &Operand, len: &str, span: Span) -> Result<(), Diagnostic> {
        let Some(n) = literal_of(at).filter(|n| *n < 0 && !self.in_test) else {
            return Ok(());
        };
        let (what, name) = match len {
            "list_len" => ("element", "xs"),
            "str_len" => ("byte", "s"),
            _ => ("byte", "b"),
        };
        let back = n.unsigned_abs();
        Err(syntax_err(
            span,
            format!("position {n} is before the first {what}, and there is no counting from the end: write (ssub ({len} {name}) {back})"),
        ))
    }

    /// Both ends of a part: neither lies before the start, and the second isn't a length.
    fn check_part(
        &self,
        op: &str,
        from: &Operand,
        to: &Operand,
        spans: [Span; 2],
    ) -> Result<(), Diagnostic> {
        let len = if op == "str_slice" {
            "str_len"
        } else {
            "bytes_len"
        };
        self.check_position(from, len, spans[0])?;
        self.check_position(to, len, spans[1])?;
        let (Some(a), Some(b)) = (literal_of(from), literal_of(to)) else {
            return Ok(());
        };
        if a <= b || self.in_test {
            return Ok(());
        }
        let end = a.saturating_add(b);
        Err(syntax_err(
            spans[1],
            format!("the end {b} is before the start {a}: '{op}' takes both ends, not a length: for {b} bytes from {a} on write {end}"),
        ))
    }

    /// A literal number of elements below 0 gives nothing, always.
    fn check_count(&self, count: &Operand, op: &str, span: Span) -> Result<(), Diagnostic> {
        let Some(n) = literal_of(count).filter(|n| *n < 0 && !self.in_test) else {
            return Ok(());
        };
        let takes = match op {
            "range" | "list_range" => "START and COUNT, as in (range 0 10) for 0 to 9",
            "bytes_rep" => "BYTE, COUNT and the highest COUNT",
            _ => "COUNT and a function",
        };
        Err(syntax_err(
            span,
            format!("a count of {n} gives nothing: '{op}' takes {takes}"),
        ))
    }

    /// The numbers in the source of which the list `xs`, written as `form`, is made have to be bytes, also behind a name. In a test only
    /// those that stand right here: it may try what becomes of others.
    fn check_byte_list(&self, xs: &Operand, form: &Form) -> Result<(), Diagnostic> {
        let mut list = xs;
        // The list that stands right here can say which of its numbers it is.
        let here = |i: usize| match form {
            Form::Paren(items, _) => match items.first().and_then(Form::as_sym) {
                Some("list" | "list_of") => items.get(i + 2),
                _ => None,
            },
            _ => None,
        };
        while let Operand::Reg(reg) = list {
            let mut insts = self.blocks.iter().flat_map(|b| &b.insts);
            let Some(RawInst { op, .. }) = insts.find(|i| i.dst == *reg) else {
                break;
            };
            let numbers = match op {
                RawInstOp::Resolved(InstOp::ListOf(_, numbers)) => numbers.as_slice(),
                RawInstOp::Resolved(InstOp::ListPush(_, number)) => std::slice::from_ref(number),
                _ => break,
            };
            for (i, number) in numbers.iter().enumerate() {
                let item = here(i);
                let word = item.and_then(Form::as_sym);
                if self.in_test && word.and_then(parse_compact_i64_literal).is_none() {
                    continue;
                }
                if let Some(n) = literal_of(number).filter(|n| !(0..=255).contains(n)) {
                    return Err(match item {
                        Some(item) => syntax_err(item.span(), "integer outside 0 to 255"),
                        None => syntax_err(
                            form.span(),
                            format!("this list holds {n}, which is outside 0 to 255"),
                        ),
                    });
                }
            }
            let RawInstOp::Resolved(InstOp::ListPush(rest, _)) = op else {
                break;
            };
            list = rest;
        }
        Ok(())
    }

    fn read_field(&mut self, field: PackedField, word: Operand) -> Operand {
        if matches!(field.kind, FieldKind::Signed) {
            // Slide the field's sign bit to bit 63, then sign extend.
            let shift = 64 - field.width;
            let high = self.emit(
                InstOp::Shl(word, Operand::I64((shift - field.offset) as i64)),
                Type::I64,
            );
            return self.emit(InstOp::Shr(high, Operand::I64(shift as i64)), Type::I64);
        }
        let v = self.emit(
            InstOp::UShr(word, Operand::I64(field.offset as i64)),
            Type::I64,
        );
        let low = self.emit(
            InstOp::BitAnd(v, Operand::I64(field.mask() as i64)),
            Type::I64,
        );
        if matches!(field.kind, FieldKind::Boolean) {
            self.emit(InstOp::Ne(low, Operand::I64(0)), Type::Bool)
        } else {
            low
        }
    }

    fn replace_field(&mut self, field: PackedField, word: Operand, value: Operand) -> Operand {
        let mask = field.mask();
        let keep = self.emit(
            InstOp::BitAnd(word, Operand::I64(!(mask << field.offset) as i64)),
            Type::I64,
        );
        let low = self.emit(InstOp::BitAnd(value, Operand::I64(mask as i64)), Type::I64);
        let insert = self.emit(
            InstOp::Shl(low, Operand::I64(field.offset as i64)),
            Type::I64,
        );
        self.emit(InstOp::BitOr(keep, insert), Type::I64)
    }

    fn checked_field_value(
        &mut self,
        field: PackedField,
        value: Operand,
        commit: &mut Operand,
        sp: Span,
    ) -> Result<Operand, Diagnostic> {
        if self.operand_type(&value) != field.ty() {
            return Err(syntax_err(sp, "transaction field type mismatch"));
        }
        if matches!(field.kind, FieldKind::Boolean) {
            return Ok(self.emit(
                InstOp::Sel(value, Operand::I64(1), Operand::I64(0)),
                Type::I64,
            ));
        }
        if let Operand::I64(n) = value {
            if !field.fits(n) {
                return Err(syntax_err(sp, "integer outside packed field range"));
            }
        } else if field.width < 64 {
            // A dynamic value fits iff decoding its low bits restores the input.
            let low = self.read_field(PackedField { offset: 0, ..field }, value.clone());
            let fits = self.emit(InstOp::Eq(low, value.clone()), Type::Bool);
            *commit = self.emit(InstOp::And(commit.clone(), fits), Type::Bool);
        }
        Ok(value)
    }

    fn lower_cas(
        &mut self,
        args: &[Form],
        locals: &BTreeMap<String, Operand>,
    ) -> Result<Operand, Diagnostic> {
        let layout = args[0].as_sym().unwrap_or_default();
        let fields = self.mb.tenv.packed.get(layout);
        let fields = fields.ok_or_else(|| syntax_err(args[0].span(), "unknown packed record"))?;
        let first = fields.values().find(|f| f.place == 0).copied();
        let field = first.ok_or_else(|| syntax_err(args[0].span(), "empty packed record"))?;
        let alike = |f: &PackedField| f.kind == field.kind && f.width == field.width;
        if !fields.values().all(alike) {
            return Err(syntax_err(
                args[0].span(),
                "cas requires identically typed fields",
            ));
        }
        // It finds a field by its number alone.
        if fields.values().any(|f| f.offset != f.place * f.width) {
            return Err(syntax_err(
                args[0].span(),
                format!("'cas' needs the fields of '{layout}' side by side from bit 0, in the order they are declared"),
            ));
        }
        let count = fields.len() as i64;
        let place = |place: i64| fields.iter().find(|(_, f)| i64::from(f.place) == place);
        let name = |at: i64| place(at).map_or("", |(name, _)| name.as_str());
        let known = match count - 1 {
            0 => format!(", and '{}' is the only one", name(0)),
            last => format!(" for '{}' to {last} for '{}'", name(0), name(last)),
        };
        let original = self.lower_expr(&args[1], locals)?;
        let index = self.lower_expr(&args[2], locals)?;
        let expected = self.lower_expr(&args[3], locals)?;
        let replacement = self.lower_expr(&args[4], locals)?;
        if self.operand_type(&original) != Type::I64
            || self.operand_type(&index) != Type::I64
            || self.operand_type(&expected) != field.ty()
        {
            return Err(syntax_err(
                args[1].span(),
                "cas expects i64 word, i64 index and typed field values",
            ));
        }
        match index {
            Operand::I64(at) if !(0..count).contains(&at) => {
                return Err(syntax_err(
                    args[2].span(),
                    format!("'{layout}' has no field {at}: 'cas' counts them from 0{known}"),
                ));
            }
            _ => {}
        }
        field.check_literal(&expected, args[3].span())?;
        let count = Operand::I64(count);
        // Invalid indices must leave the original intact even if the shift wraps.
        let lo = self.emit(InstOp::Ge(index.clone(), Operand::I64(0)), Type::Bool);
        let hi = self.emit(InstOp::Lt(index.clone(), count), Type::Bool);
        let valid = self.emit(InstOp::And(lo, hi), Type::Bool);
        let shift = self.emit(
            InstOp::WMul(index, Operand::I64(field.width as i64)),
            Type::I64,
        );
        let aligned = self.emit(InstOp::UShr(original.clone(), shift.clone()), Type::I64);
        let old = self.read_field(field, aligned.clone());
        let matched = self.emit(InstOp::Eq(old, expected), Type::Bool);
        let mut commit = self.emit(InstOp::And(valid, matched), Type::Bool);
        let raw = self.checked_field_value(field, replacement, &mut commit, args[4].span())?;
        let delta = self.emit(InstOp::BitXor(aligned, raw), Type::I64);
        let low = self.emit(
            InstOp::BitAnd(delta, Operand::I64(field.mask() as i64)),
            Type::I64,
        );
        let patch = self.emit(InstOp::Shl(low, shift), Type::I64);
        let next = self.emit(InstOp::BitXor(original.clone(), patch), Type::I64);
        Ok(self.emit(InstOp::Sel(commit, next, original), Type::I64))
    }

    fn lower_transaction(
        &mut self,
        args: &[Form],
        sp: Span,
        locals: &BTreeMap<String, Operand>,
        output: TransactionOutput,
    ) -> Result<Operand, Diagnostic> {
        if args.len() < 5 {
            return Err(syntax_err(
                sp,
                "expected (txn Layout word guard field value ...)",
            ));
        }
        let original = self.lower_expr(&args[1], locals)?;
        let mut commit = self.lower_expr(&args[2], locals)?;
        if self.operand_type(&original) != Type::I64 || self.operand_type(&commit) != Type::Bool {
            return Err(syntax_err(
                sp,
                "txn requires an i64 word and a boolean guard",
            ));
        }
        let guard = commit.clone();
        let mut failed_offset = Operand::I64(0);
        let mut seen = BTreeSet::new();
        let mut next = original.clone();
        for pair in args[3..].chunks(2) {
            let [key, expression] = pair else {
                return Err(syntax_err(sp, "txn requires field and value pairs"));
            };
            let field = self.mb.tenv.packed_field(&args[0], key)?;
            if !seen.insert(field.offset) {
                return Err(syntax_err(key.span(), "duplicate transaction field"));
            }
            let value = self.lower_expr(expression, locals)?;
            let before = commit.clone();
            let raw = self.checked_field_value(field, value, &mut commit, expression.span())?;
            // Only a dynamic range check can change commit. Once it is false,
            // retain the offset of the first field that failed in source order.
            if output == TransactionOutput::Reason && before != commit {
                failed_offset = self.emit(
                    InstOp::Sel(before, Operand::I64(field.offset as i64), failed_offset),
                    Type::I64,
                );
            }
            next = self.replace_field(field, next, raw);
        }
        let word = self.emit(InstOp::Sel(commit.clone(), next, original), Type::I64);
        match output {
            TransactionOutput::Word => Ok(word),
            TransactionOutput::Status => Ok(self.emit(
                InstOp::Tup(vec![commit, word]),
                Type::Tuple(vec![Type::Bool, Type::I64]),
            )),
            TransactionOutput::Reason => {
                // Structural sum: Committed | Guard | Field(bit_offset).
                let ty = Type::Sum(vec![Type::Unit, Type::Unit, Type::I64]);
                let ok = self.emit(InstOp::Inj(0, ty.clone(), Operand::Unit), ty.clone());
                let denied = self.emit(InstOp::Inj(1, ty.clone(), Operand::Unit), ty.clone());
                let invalid = self.emit(InstOp::Inj(2, ty.clone(), failed_offset), ty.clone());
                let failure = self.emit(InstOp::Sel(guard, invalid, denied), ty.clone());
                let reason = self.emit(InstOp::Sel(commit.clone(), ok, failure), ty.clone());
                Ok(self.emit(
                    InstOp::Tup(vec![commit, word, reason]),
                    Type::Tuple(vec![Type::Bool, Type::I64, ty]),
                ))
            }
        }
    }

    // Lower to ordinary branches, evaluating the selector once and only the
    // selected arm. No implicit fallthrough or shadowed cases.
    fn lower_case(
        &mut self,
        args: &[Form],
        sp: Span,
        locals: &BTreeMap<String, Operand>,
    ) -> Result<Operand, Diagnostic> {
        if args.len() < 3 {
            return Err(syntax_err(
                sp,
                "case requires a selector, literal arms and (_ default)",
            ));
        }
        let key = self.lower_expr(&args[0], locals)?;
        let ty = self.operand_type(&key);
        let mut seen = BTreeSet::new();
        let mut exits = Vec::new();
        for (i, arm) in args[1..].iter().enumerate() {
            let Form::Paren(pair, loc) = arm else {
                return Err(syntax_err(arm.span(), "expected (literal result)"));
            };
            let [literal, value] = pair.as_slice() else {
                return Err(syntax_err(*loc, "case arm needs exactly two items"));
            };
            if i == args.len() - 2 {
                if literal.as_sym() != Some("_") {
                    return Err(syntax_err(*loc, "case must end with (_ default)"));
                }
                let result = self.lower_expr(value, locals)?;
                exits.push((self.cur_block, result));
                break;
            }
            let keys = match literal {
                Form::Paren(keys, group) if keys.len() < 2 => {
                    return Err(syntax_err(*group, "grouped case needs at least two keys"));
                }
                Form::Paren(keys, _) => keys.as_slice(),
                _ => std::slice::from_ref(literal),
            };
            // Preserve the existing wire for tables of small literal results.
            // Share every compound arm, so nested groups never multiply its body.
            let expand = matches!(value, Form::Str(s, _) | Form::Sym(s, _) if s.len() <= 32);
            for group in keys.chunks(if expand { 1 } else { keys.len() }) {
                let mut matched = None;
                for item in group {
                    let canonical = match (&ty, item) {
                        (Type::Str, Form::Str(s, _)) => s.clone(),
                        (Type::I64, Form::Sym(s, _)) => parse_compact_i64_literal(s)
                            .ok_or_else(|| syntax_err(item.span(), "expected i64 literal"))?
                            .to_string(),
                        _ => {
                            return Err(syntax_err(
                                item.span(),
                                "case keys must be literals matching an i64 or string selector",
                            ))
                        }
                    };
                    if !seen.insert(canonical) {
                        return Err(syntax_err(item.span(), "duplicate case key"));
                    }
                    let operand = self.lower_expr(item, locals)?;
                    let eq = self.emit(InstOp::Eq(key.clone(), operand), Type::Bool);
                    matched = Some(match matched {
                        None => eq,
                        Some(prev) => self.emit(InstOp::Or(prev, eq), Type::Bool),
                    });
                }
                let cond = matched.expect("nonempty key group");
                let yes = self.alloc_block(vec![]);
                let no = self.alloc_block(vec![]);
                self.blocks[self.cur_block].term = Terminator::Br {
                    cond,
                    then_target: BranchTarget {
                        block: yes as u32,
                        args: vec![],
                    },
                    else_target: BranchTarget {
                        block: no as u32,
                        args: vec![],
                    },
                };
                self.cur_block = yes;
                let result = self.lower_expr(value, locals)?;
                exits.push((self.cur_block, result));
                self.cur_block = no;
            }
        }
        let output = self.operand_type(&exits[0].1);
        let written = self.agreed(&output, exits.iter().map(|(_, value)| value));
        let join = self.alloc_block(vec![output.clone()]);
        for (end, value) in exits {
            self.blocks[end].term = Terminator::Jmp(BranchTarget {
                block: join as u32,
                args: vec![value],
            });
        }
        self.cur_block = join;
        Ok(self.emit_noted(InstOp::Copy(Operand::BlockParam(0)), output, written))
    }

    fn lower_compound_expr(
        &mut self,
        head: &str,
        args: &[Form],
        sp: Span,
        locals: &BTreeMap<String, Operand>,
    ) -> Result<Operand, Diagnostic> {
        let exact = |n: usize| -> Result<(), Diagnostic> {
            if args.len() != n {
                Err(syntax_err(
                    sp,
                    format!("'{head}' expects {n} argument(s), got {}", args.len()),
                ))
            } else {
                Ok(())
            }
        };

        // 1. Control-flow, propagation (`?` / `try`), pipelines (`|>`), & lexical forms
        match head {
            "case" => return self.lower_case(args, sp, locals),
            "get_or" => {
                exact(3)?;
                let source = self.lower_expr(&args[0], locals)?;
                let index = self.lower_expr(&args[1], locals)?;
                let item = self.written_parts(&source).pop().and_then(CType::told);
                let (lookup, ty) = match self.operand_type(&source) {
                    Type::Map(_, v) => (InstOp::MapGet(source, index), *v),
                    Type::List(v) => {
                        self.check_position(&index, "list_len", args[1].span())?;
                        (InstOp::ListGet(source, index), *v)
                    }
                    _ => return Err(syntax_err(sp, "get_or requires a map or list")),
                };
                let scrutinee = self.emit(lookup, Type::Sum(vec![Type::Unit, ty.clone()]));
                let miss = self.alloc_block(vec![Type::Unit]);
                let entry = self.cur_block;
                self.cur_block = miss;
                let fallback = self.lower_expr(&args[2], locals)?;
                let both = item.zip(self.written_type(&fallback));
                let written = both.and_then(|(item, other)| self.merged(&item, &other).told());
                let join = self.alloc_block(vec![ty.clone()]);
                self.blocks[entry].term = Terminator::Match {
                    scrutinee,
                    arms: vec![
                        BranchTarget {
                            block: miss as u32,
                            args: vec![],
                        },
                        BranchTarget {
                            block: join as u32,
                            args: vec![],
                        },
                    ],
                };
                self.blocks[self.cur_block].term = Terminator::Jmp(BranchTarget {
                    block: join as u32,
                    args: vec![fallback],
                });
                self.cur_block = join;
                return Ok(self.emit_noted(InstOp::Copy(Operand::BlockParam(0)), ty, written));
            }
            "try" | "?" => {
                exact(1)?;
                if self.author.is_some() {
                    return Err(syntax_err(
                        sp,
                        "'?' can't return from an arm of 'cata': use 'match'",
                    ));
                }
                let scrut = self.lower_expr(&args[0], locals)?;
                let scrut_ty = self.operand_type(&scrut).canonicalize();
                let Type::Sum(vtys) = &scrut_ty else {
                    return Err(syntax_err(
                        sp,
                        format!(
                            "'?' / 'try' expects a 2-variant Option/Result Sum, got {scrut_ty}"
                        ),
                    ));
                };
                if vtys.len() != 2 {
                    return Err(syntax_err(
                        sp,
                        format!(
                            "'?' / 'try' expects a 2-variant Option/Result Sum, got {} variants",
                            vtys.len()
                        ),
                    ));
                }
                let ret_sum_ty = self.fn_ret.canonicalize();
                let Type::Sum(ret_vtys) = &ret_sum_ty else {
                    return Err(syntax_err(
                        sp,
                        format!(
                            "enclosing function return type must be Option/Result Sum to use '?', got {}",
                            self.fn_ret
                        ),
                    ));
                };
                if ret_vtys.len() != 2 || ret_vtys[0] != vtys[0] {
                    return Err(syntax_err(
                        sp,
                        format!(
                            "'?' error/none variant mismatch: scrutinee has {}, enclosing return expects {}",
                            vtys[0], ret_vtys[0]
                        ),
                    ));
                }
                self.check_outcomes("?", self.written_type(&scrut), &scrut_ty, sp)?;
                self.check_outcomes("?", self.written_type(&Operand::Ret), &ret_sum_ty, sp)?;
                let written = self.written_parts(&scrut).pop();
                let entry_b = self.cur_block;
                let err_b = self.alloc_block(vec![vtys[0].clone()]);
                let ok_b = self.alloc_block(vec![vtys[1].clone()]);
                self.blocks[entry_b].term = Terminator::Match {
                    scrutinee: scrut,
                    arms: vec![
                        BranchTarget {
                            block: err_b as u32,
                            args: vec![],
                        },
                        BranchTarget {
                            block: ok_b as u32,
                            args: vec![],
                        },
                    ],
                };
                self.cur_block = err_b;
                let early_val = self.emit(
                    InstOp::Inj(0, ret_sum_ty.clone(), Operand::BlockParam(0)),
                    ret_sum_ty,
                );
                self.blocks[err_b].term = Terminator::Ret(early_val);

                self.cur_block = ok_b;
                let good = InstOp::Copy(Operand::BlockParam(0));
                return Ok(self.emit_noted(good, vtys[1].clone(), written));
            }
            "|>" | "pipe" => {
                if args.is_empty() {
                    return Err(syntax_err(sp, "'|>' requires at least a seed expression"));
                }
                let mut acc = self.lower_expr(&args[0], locals)?;
                let mut pipe_locals = locals.clone();
                let slot_name = format!("__pipe {}", self.next_reg);
                for step in &args[1..] {
                    pipe_locals.insert(slot_name.clone(), acc);
                    let slot_sym = Form::Sym(slot_name.clone(), step.span());
                    let step_form = match step {
                        Form::Sym(s, ssp) => {
                            Form::Paren(vec![Form::Sym(s.clone(), *ssp), slot_sym], *ssp)
                        }
                        Form::Paren(pitems, psp) => {
                            if pitems.is_empty() {
                                return Err(syntax_err(*psp, "empty '()' step in '|>' pipeline"));
                            }
                            let mut threaded = Vec::with_capacity(pitems.len() + 1);
                            threaded.push(pitems[0].clone());
                            threaded.push(slot_sym);
                            threaded.extend_from_slice(&pitems[1..]);
                            Form::Paren(threaded, *psp)
                        }
                        other => {
                            return Err(syntax_err(
                                other.span(),
                                "pipeline '|>' step must be a symbol or '(op ...)' form",
                            ))
                        }
                    };
                    acc = self.lower_expr(&step_form, &pipe_locals)?;
                }
                return Ok(acc);
            }
            "ok" | "some" => {
                if args.len() == 1 {
                    let val = self.lower_expr(&args[0], locals)?;
                    let sum_ty = self.result_type();
                    let Type::Sum(vtys) = &sum_ty else {
                        return Err(syntax_err(
                            sp,
                            format!("1-arg '{head}' requires Option/Result function return type (or pass '({head} SumTy val)'), got {sum_ty}"),
                        ));
                    };
                    if vtys.len() != 2 {
                        return Err(syntax_err(
                            sp,
                            format!("'{head}' expects 2-variant Sum return type"),
                        ));
                    }
                    return self.lower_outcome(head, None, sum_ty, val, sp);
                } else if args.len() == 2 {
                    let sum_ty = self.mb.named_type(&args[0])?;
                    let val = self.lower_expr(&args[1], locals)?;
                    return self.lower_outcome(head, Some(&args[0]), sum_ty, val, sp);
                } else {
                    return Err(syntax_err(sp, format!("'{head}' expects 1 or 2 arguments")));
                }
            }
            "err" => {
                if args.len() == 1 {
                    let val = self.lower_expr(&args[0], locals)?;
                    let sum_ty = self.result_type();
                    let Type::Sum(vtys) = &sum_ty else {
                        return Err(syntax_err(
                            sp,
                            format!("1-arg 'err' requires Result function return type (or pass '(err SumTy val)'), got {sum_ty}"),
                        ));
                    };
                    if vtys.len() != 2 {
                        return Err(syntax_err(sp, "'err' expects 2-variant Sum return type"));
                    }
                    return self.lower_outcome(head, None, sum_ty, val, sp);
                } else if args.len() == 2 {
                    let sum_ty = self.mb.named_type(&args[0])?;
                    let val = self.lower_expr(&args[1], locals)?;
                    return self.lower_outcome(head, Some(&args[0]), sum_ty, val, sp);
                } else {
                    return Err(syntax_err(sp, "'err' expects 1 or 2 arguments"));
                }
            }
            "none" => {
                if args.is_empty() {
                    let sum_ty = self.result_type();
                    let Type::Sum(vtys) = &sum_ty else {
                        return Err(syntax_err(
                            sp,
                            "0-arg '(none)' requires Option function return type (or pass '(none O<T>)')",
                        ));
                    };
                    if vtys.len() != 2 {
                        return Err(syntax_err(sp, "'(none)' expects 2-variant Sum return type"));
                    }
                    return self.lower_outcome(head, None, sum_ty, Operand::Unit, sp);
                } else if args.len() == 1 {
                    let sum_ty = self.mb.named_type(&args[0])?;
                    let given = Some(&args[0]);
                    return self.lower_outcome(head, given, sum_ty, Operand::Unit, sp);
                } else {
                    return Err(syntax_err(sp, "'none' expects 0 or 1 type argument"));
                }
            }
            "copy" => {
                exact(1)?;
                let a = self.lower_expr(&args[0], locals)?;
                let ty = self.operand_type(&a);
                return Ok(self.emit(InstOp::Copy(a), ty));
            }
            "do" => return self.lower_sequence(args, locals),
            "let" => {
                if args.len() < 2 {
                    return Err(syntax_err(
                        sp,
                        "'let' requires '((name expr) ...)' bindings and at least 1 body expression",
                    ));
                }
                let Form::Paren(bindings, bsp) = &args[0] else {
                    return Err(syntax_err(
                        args[0].span(),
                        "'let' expects '((name expr) ...)' bindings",
                    ));
                };
                let mut sub_locals = locals.clone();
                for bf in bindings {
                    let Form::Paren(pair, psp) = bf else {
                        return Err(syntax_err(*bsp, "each 'let' binding must be '(name expr)'"));
                    };
                    if pair.len() != 2 {
                        return Err(syntax_err(
                            *psp,
                            "'let' binding must have 2 elements '(name expr)'",
                        ));
                    }
                    let Some(vname) = pair[0].as_sym() else {
                        return Err(syntax_err(*psp, "'let' variable name must be a symbol"));
                    };
                    check_binder(vname, pair[0].span())?;
                    let val = self.lower_expr(&pair[1], &sub_locals)?;
                    sub_locals.insert(vname.to_owned(), val);
                }
                return self.lower_sequence(&args[1..], &sub_locals);
            }
            "if" => {
                exact(3)?;
                let cond = self.lower_expr(&args[0], locals)?;
                let entry_b = self.cur_block;
                let then_b = self.alloc_block(vec![]);
                let else_b = self.alloc_block(vec![]);

                self.cur_block = then_b;
                let then_val = self.lower_expr(&args[1], locals)?;
                let then_end_b = self.cur_block;
                let res_ty = self.operand_type(&then_val);

                self.cur_block = else_b;
                let else_val = self.lower_expr(&args[2], locals)?;
                let else_end_b = self.cur_block;

                let written = self.agreed(&res_ty, [&then_val, &else_val]);
                let join_b = self.alloc_block(vec![res_ty.clone()]);
                self.blocks[entry_b].term = Terminator::Br {
                    cond,
                    then_target: BranchTarget {
                        block: then_b as u32,
                        args: vec![],
                    },
                    else_target: BranchTarget {
                        block: else_b as u32,
                        args: vec![],
                    },
                };
                self.blocks[then_end_b].term = Terminator::Jmp(BranchTarget {
                    block: join_b as u32,
                    args: vec![then_val],
                });
                self.blocks[else_end_b].term = Terminator::Jmp(BranchTarget {
                    block: join_b as u32,
                    args: vec![else_val],
                });
                self.cur_block = join_b;
                return Ok(self.emit_noted(InstOp::Copy(Operand::BlockParam(0)), res_ty, written));
            }
            // Structural or Named ADT `match`:
            // `(match scrutinee (None expr0) ((Some x) expr1))` or `(match scrutinee ((x i) expr0) ...)`
            "match" | "match_adt" => {
                if args.len() < 3 {
                    return Err(syntax_err(
                        sp,
                        "'match' requires scrutinee and at least 2 variant arms",
                    ));
                }
                let scrut = self.lower_expr(&args[0], locals)?;
                let scrut_ty = self.operand_type(&scrut).canonicalize();
                let Type::Sum(variant_tys) = scrut_ty else {
                    return Err(syntax_err(
                        sp,
                        format!("'match' scrutinee must have Sum/ADT type, got {scrut_ty}"),
                    ));
                };
                let arm_forms = &args[1..];
                if arm_forms.len() != variant_tys.len() {
                    return Err(syntax_err(
                        sp,
                        format!(
                            "non-exhaustive or mismatched 'match': scrutinee has {} variants, got {} arms",
                            variant_tys.len(),
                            arm_forms.len()
                        ),
                    ));
                }

                let declared = self.mb.tenv.declared_types(&variant_tys);
                let ty = Type::Sum(variant_tys.clone());
                let (arms, meant) = self.arms_for(self.written_type(&scrut), &ty, &declared);
                let with = Patterns {
                    head: "match",
                    variants: &variant_tys,
                    words: VariantWords::of(&variant_tys),
                    arms,
                    declared,
                    meant,
                    taken: vec![],
                };
                let arms = self.order_arms(arm_forms, with)?;
                let mut carried = self.written_parts(&scrut).into_iter();

                let entry_b = self.cur_block;
                let mut arm_targets = Vec::with_capacity(variant_tys.len());
                let mut arm_exits: Vec<(usize, Operand)> = Vec::with_capacity(variant_tys.len());
                let mut res_ty = Type::Unknown;

                for (v_ty, (binders, body_form)) in variant_tys.iter().zip(arms) {
                    let arm_b = self.alloc_block(vec![v_ty.clone()]);
                    arm_targets.push(BranchTarget {
                        block: arm_b as u32,
                        args: vec![],
                    });
                    self.cur_block = arm_b;
                    let payload = InstOp::Copy(Operand::BlockParam(0));
                    let payload_reg = self.emit_noted(payload, v_ty.clone(), carried.next());
                    let mut arm_locals = locals.clone();
                    match binders.len().cmp(&1) {
                        std::cmp::Ordering::Less => {}
                        std::cmp::Ordering::Equal => {
                            if binders[0] != "_" {
                                arm_locals.insert(binders[0].clone(), payload_reg);
                            }
                        }
                        std::cmp::Ordering::Greater => {
                            let Type::Tuple(field_tys) = v_ty.canonicalize() else {
                                return Err(syntax_err(
                                    body_form.span(),
                                    format!(
                                        "multi-binder pattern expects Tuple payload, got {v_ty}"
                                    ),
                                ));
                            };
                            if field_tys.len() != binders.len() {
                                return Err(syntax_err(
                                    body_form.span(),
                                    format!(
                                        "tuple pattern has {} binders, variant has {} fields",
                                        binders.len(),
                                        field_tys.len()
                                    ),
                                ));
                            }
                            for (fi, bname) in binders.iter().enumerate() {
                                if bname != "_" {
                                    let pr = self.emit(
                                        InstOp::Proj(fi as u32, payload_reg.clone()),
                                        field_tys[fi].clone(),
                                    );
                                    arm_locals.insert(bname.clone(), pr);
                                }
                            }
                        }
                    }
                    let arm_val = self.lower_expr(body_form, &arm_locals)?;
                    if res_ty == Type::Unknown {
                        res_ty = self.operand_type(&arm_val);
                    }
                    arm_exits.push((self.cur_block, arm_val));
                }

                let written = self.agreed(&res_ty, arm_exits.iter().map(|(_, value)| value));
                let join_b = self.alloc_block(vec![res_ty.clone()]);
                self.blocks[entry_b].term = Terminator::Match {
                    scrutinee: scrut,
                    arms: arm_targets,
                };
                for (end_b, val) in arm_exits {
                    self.blocks[end_b].term = Terminator::Jmp(BranchTarget {
                        block: join_b as u32,
                        args: vec![val],
                    });
                }
                self.cur_block = join_b;
                return Ok(self.emit_noted(InstOp::Copy(Operand::BlockParam(0)), res_ty, written));
            }
            // Bottom-up structural catamorphism over a recursive ADT arena without stack recursion or fuel hacks:
            // `(cata expr default_val ((Lit x) x) ((Neg a) (ssub 0 a)) ((Add a b) (sadd a b)))`
            "cata" | "fold_adt" => {
                if args.len() < 4 {
                    return Err(syntax_err(
                        sp,
                        "'cata' requires '(cata scrutinee default_val (VariantPat body) ...)'",
                    ));
                }
                let scrut = self.lower_expr(&args[0], locals)?;
                let scrut_ty = self.operand_type(&scrut).canonicalize();
                let arm_forms = &args[2..];
                let tenv = &self.mb.tenv;
                let recursive = tenv.recursive_types(&scrut_ty, arm_forms);
                let Some(rm) = recursive.first().map(|&rec| rec.clone()) else {
                    return Err(syntax_err(
                        args[0].span(),
                        format!("'cata' scrutinee must be a recursive ADT value, got {scrut_ty}"),
                    ));
                };
                let differs = |rec: &&&RecAdtMeta| !rec.same_fields(&rm);
                if let Some(other) = recursive.iter().find(differs) {
                    return Err(coded_err(
                        "E_MATCH_CTOR",
                        sp,
                        format!(
                            "this value can be '{0}' or '{1}', which refer to themselves in different fields: name the type in an arm, '{0}::{2}' or '{1}::{3}'",
                            rm.name, other.name, rm.variants[0].0, other.variants[0].0
                        ),
                    ));
                }
                if arm_forms.len() != rm.variants.len() {
                    return Err(syntax_err(
                        sp,
                        format!(
                            "non-exhaustive 'cata' on '{}': expected {} variant arms, got {}",
                            rm.name,
                            rm.variants.len(),
                            arm_forms.len()
                        ),
                    ));
                }
                let Type::Sum(slot_vtys) = rm.slot_sum_ty.clone() else {
                    unreachable!()
                };
                let declared: Vec<&AdtDef> =
                    recursive.iter().map(|r| &tenv.adts[&r.name]).collect();
                let written = self.written_type(&scrut).map(|ty| tenv.unfolded(&ty));
                let mut meant = declared.clone();
                meant.retain(|adt| written == Some(CType::Name(adt.name.clone())));
                if meant.is_empty() {
                    meant.clone_from(&declared);
                }
                let with = Patterns {
                    head: "cata",
                    variants: &slot_vtys,
                    words: VariantWords::None,
                    arms: Arms::Named,
                    declared,
                    meant,
                    taken: vec![],
                };
                let arms = self.order_arms(arm_forms, with)?;
                let def_op = self.lower_expr(&args[1], locals)?;
                let res_ty = self.operand_type(&def_op).canonicalize();

                let dp_list_ty = Type::List(Box::new(res_ty.clone()));
                let mut env_ops = vec![def_op.clone()];
                let mut env_tys = vec![res_ty.clone()];
                let mut step_base_locals = BTreeMap::new();
                for (pi, pty) in self.fn_params.iter().enumerate() {
                    let env_param_idx = 2 + env_ops.len() as u32;
                    env_ops.push(Operand::Param(pi as u32));
                    env_tys.push(pty.clone());
                    // In an arm of another `cata` these are internal, and the author's are among the names below.
                    if self.author.is_none() {
                        step_base_locals.insert(outer_param(pi), Operand::Param(env_param_idx));
                    }
                }
                let author = self.author.clone().unwrap_or_else(|| Author {
                    name: self.self_name.unwrap_or_default().to_owned(),
                    arity: self.fn_params.len(),
                    ret: self.fn_ret.clone(),
                });
                for (lname, lop) in locals {
                    let env_param_idx = 2 + env_ops.len() as u32;
                    env_ops.push(lop.clone());
                    env_tys.push(self.operand_type(lop));
                    step_base_locals.insert(lname.clone(), Operand::Param(env_param_idx));
                }

                let synth_id = self.mb.next_synth_id;
                self.mb.next_synth_id += 1;
                let step_name = format!("__cata.step.{}.{synth_id}", rm.name);
                let mut step_params = vec![dp_list_ty.clone(), rm.slot_sum_ty.clone()];
                step_params.extend_from_slice(&env_tys);
                let result = self.written_type(&def_op);
                let env = env_ops.iter().map(|op| self.written_type(op));
                let env = env.map(|ty| ty.unwrap_or(CType::nameless()));
                let own = [CType::nameless(), CType::Name(rm.name.clone())];
                let written = (own.into_iter().chain(env).collect(), CType::nameless());
                self.mb.written.insert(step_name.clone(), written);
                self.mb.sigs.insert(
                    step_name.clone(),
                    FnSig {
                        _params: step_params.clone(),
                        ret: dp_list_ty.clone(),
                    },
                );

                let step_region = {
                    let mut srb = RegionBuilder::new(
                        self.mb,
                        Some(&step_name),
                        &step_params,
                        &dp_list_ty,
                        self.mono_depth,
                    );
                    srb.author = Some(author);
                    let carried = srb.written_parts(&Operand::Param(1));
                    let s_entry = srb.cur_block;
                    let mut arm_targets = Vec::with_capacity(rm.variants.len());
                    let mut arm_exits = Vec::with_capacity(rm.variants.len());

                    for (v_idx, ((_, shape), (binders, body_form))) in
                        rm.variants.iter().zip(arms).enumerate()
                    {
                        let arm_b = srb.alloc_block(vec![slot_vtys[v_idx].clone()]);
                        arm_targets.push(BranchTarget {
                            block: arm_b as u32,
                            args: vec![],
                        });
                        srb.cur_block = arm_b;
                        let slot_pay = srb.emit_noted(
                            InstOp::Copy(Operand::BlockParam(0)),
                            slot_vtys[v_idx].clone(),
                            carried.get(v_idx).cloned(),
                        );
                        let mut arm_locals = step_base_locals.clone();

                        let fetch_dp =
                            |rb_inner: &mut RegionBuilder<'_>, idx_op: Operand| -> Operand {
                                let opt_ty = Type::Sum(vec![Type::Unit, res_ty.clone()]);
                                let opt_v = rb_inner
                                    .emit(InstOp::ListGet(Operand::Param(0), idx_op), opt_ty);
                                let cur = rb_inner.cur_block;
                                let none_b = rb_inner.alloc_block(vec![Type::Unit]);
                                let some_b = rb_inner.alloc_block(vec![res_ty.clone()]);
                                let join_dp_b = rb_inner.alloc_block(vec![res_ty.clone()]);
                                rb_inner.blocks[cur].term = Terminator::Match {
                                    scrutinee: opt_v,
                                    arms: vec![
                                        BranchTarget {
                                            block: none_b as u32,
                                            args: vec![],
                                        },
                                        BranchTarget {
                                            block: some_b as u32,
                                            args: vec![],
                                        },
                                    ],
                                };
                                rb_inner.blocks[none_b].term = Terminator::Jmp(BranchTarget {
                                    block: join_dp_b as u32,
                                    args: vec![Operand::Param(2)],
                                });
                                rb_inner.blocks[some_b].term = Terminator::Jmp(BranchTarget {
                                    block: join_dp_b as u32,
                                    args: vec![Operand::BlockParam(0)],
                                });
                                rb_inner.cur_block = join_dp_b;
                                let one = InstOp::Copy(Operand::BlockParam(0));
                                let written = rb_inner.written_type(&Operand::Param(2));
                                rb_inner.emit_noted(one, res_ty.clone(), written)
                            };

                        // As in `match`, one name binds the whole payload. The name for a tuple of one field binds that field.
                        let fields = match shape {
                            RecVariantShape::Tuple { fields } if binders.len() > 1 => fields.len(),
                            _ => binders.len().min(1),
                        };
                        if binders.len() != fields {
                            return Err(syntax_err(
                                body_form.span(),
                                format!(
                                    "pattern has {} binders, variant has {fields} fields",
                                    binders.len()
                                ),
                            ));
                        }
                        match shape {
                            RecVariantShape::Unit | RecVariantShape::Single { .. } => {
                                if let Some(bname) = binders.first() {
                                    if bname != "_" {
                                        let is_rec = matches!(
                                            shape,
                                            RecVariantShape::Single { is_rec: true }
                                        );
                                        let val = if is_rec {
                                            fetch_dp(&mut srb, slot_pay)
                                        } else {
                                            slot_pay
                                        };
                                        arm_locals.insert(bname.clone(), val);
                                    }
                                }
                            }
                            RecVariantShape::Tuple { fields } => {
                                let field = |srb: &mut RegionBuilder<'_>, fi: usize| {
                                    let (is_rec, fty) = &fields[fi];
                                    let raw_f = srb.emit(
                                        InstOp::Proj(fi as u32, slot_pay.clone()),
                                        fty.clone(),
                                    );
                                    if *is_rec {
                                        fetch_dp(srb, raw_f)
                                    } else {
                                        raw_f
                                    }
                                };
                                let one = binders.len() == 1 && fields.len() > 1;
                                for (fi, bname) in binders.iter().enumerate() {
                                    if bname == "_" {
                                        continue;
                                    }
                                    let val = if !one {
                                        field(&mut srb, fi)
                                    } else if fields.iter().any(|(is_rec, _)| *is_rec) {
                                        let ops = (0..fields.len())
                                            .map(|fi| field(&mut srb, fi))
                                            .collect();
                                        let tys = seen_fields(fields, &res_ty);
                                        srb.emit(InstOp::Tup(ops), Type::Tuple(tys))
                                    } else {
                                        slot_pay.clone()
                                    };
                                    arm_locals.insert(bname.clone(), val);
                                }
                            }
                        }

                        let arm_val = srb.lower_expr(body_form, &arm_locals)?;
                        arm_exits.push((srb.cur_block, arm_val));
                    }

                    let join_b = srb.alloc_block(vec![res_ty.clone()]);
                    srb.blocks[s_entry].term = Terminator::Match {
                        scrutinee: Operand::Param(1),
                        arms: arm_targets,
                    };
                    for (eb, val) in arm_exits {
                        srb.blocks[eb].term = Terminator::Jmp(BranchTarget {
                            block: join_b as u32,
                            args: vec![val],
                        });
                    }
                    srb.cur_block = join_b;
                    let pushed = srb.emit(
                        InstOp::ListPush(Operand::Param(0), Operand::BlockParam(0)),
                        dp_list_ty.clone(),
                    );
                    srb.blocks[join_b].term = Terminator::Ret(pushed);
                    RawRegion { blocks: srb.blocks }
                };

                self.mb.synthesized_combinators.insert(
                    step_name.clone(),
                    RawNode {
                        bind: Some(step_name.clone()),
                        kind: NodeKind::Fn,
                        params: step_params,
                        return_type: dp_list_ty.clone(),
                        effects: Effects::new(),
                        dec: None,
                        pre: None,
                        post: None,
                        body: Some(step_region),
                        mocks: TestMocks::default(),
                    },
                );
                self.mb.steps.push(Step {
                    callee: step_name.clone(),
                    written: String::new(),
                    operator: head.to_owned(),
                    span: sp,
                });

                let fold_helper = self.mb.synthesize_list_combinator(
                    "fold",
                    &rm.arena_list_ty,
                    &dp_list_ty,
                    &step_name,
                    &env_tys,
                );
                let empty_dp = self.emit(InstOp::ListNew(res_ty.clone()), dp_list_ty.clone());
                let mut call_ops = Vec::with_capacity(2 + env_ops.len());
                call_ops.push(scrut);
                call_ops.push(empty_dp);
                call_ops.extend(env_ops);
                self.mb.ensure_fp_sat_helpers();
                let dp_final =
                    self.emit_call(RawCallTarget::Alias(fold_helper), call_ops, dp_list_ty);
                let len_dp = self.emit(InstOp::ListLen(dp_final.clone()), Type::I64);
                let last_idx = self.emit_call(
                    RawCallTarget::Alias("__fp.ssub".to_owned()),
                    vec![len_dp, Operand::I64(1)],
                    Type::I64,
                );
                let opt_ans = self.emit(
                    InstOp::ListGet(dp_final, last_idx),
                    Type::Sum(vec![Type::Unit, res_ty.clone()]),
                );
                let cur = self.cur_block;
                let none_b = self.alloc_block(vec![Type::Unit]);
                let some_b = self.alloc_block(vec![res_ty.clone()]);
                let join_out_b = self.alloc_block(vec![res_ty.clone()]);
                self.blocks[cur].term = Terminator::Match {
                    scrutinee: opt_ans,
                    arms: vec![
                        BranchTarget {
                            block: none_b as u32,
                            args: vec![],
                        },
                        BranchTarget {
                            block: some_b as u32,
                            args: vec![],
                        },
                    ],
                };
                self.blocks[none_b].term = Terminator::Jmp(BranchTarget {
                    block: join_out_b as u32,
                    args: vec![def_op],
                });
                self.blocks[some_b].term = Terminator::Jmp(BranchTarget {
                    block: join_out_b as u32,
                    args: vec![Operand::BlockParam(0)],
                });
                self.cur_block = join_out_b;
                return Ok(self.emit_noted(InstOp::Copy(Operand::BlockParam(0)), res_ty, result));
            }
            _ => {}
        }

        // 2. Total Zero-Crash Saturating & Guarded Arithmetic Intrinsics
        match head {
            "clamp" => {
                exact(3)?;
                let x = self.lower_expr(&args[0], locals)?;
                let lo = self.lower_expr(&args[1], locals)?;
                let hi = self.lower_expr(&args[2], locals)?;
                match (&x, &lo, &hi) {
                    (_, Operand::I64(l), Operand::I64(h)) if l > h => {
                        return Err(syntax_err(
                            sp,
                            format!("'clamp' has its lower bound {l} above its upper bound {h}"),
                        ));
                    }
                    // Two of the three are fixed, and the value is one of them. A value above its lower bound can't be meant as the lower bound.
                    (Operand::I64(x), a, b)
                        if literal_of(a).is_some() != literal_of(b).is_some()
                            && literal_of(a).is_none_or(|low| *x <= low) =>
                    {
                        return Err(syntax_err(
                            sp,
                            "'clamp' takes the value first: (clamp VALUE LOW HIGH)",
                        ));
                    }
                    _ => {}
                }
                let c_lo = self.emit(InstOp::Lt(x.clone(), lo.clone()), Type::Bool);
                let t1 = self.emit(InstOp::Sel(c_lo, lo, x), Type::I64);
                let c_hi = self.emit(InstOp::Gt(t1.clone(), hi.clone()), Type::Bool);
                return Ok(self.emit(InstOp::Sel(c_hi, hi, t1), Type::I64));
            }
            "sadd" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                return Ok(self.emit_saturating_add(a, b));
            }
            "ssub" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                return Ok(self.emit_saturating_sub(a, b));
            }
            "smul" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                return Ok(self.emit_saturating_mul(a, b));
            }
            "sdiv_or" => {
                exact(3)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                let fb = self.lower_expr(&args[2], locals)?;
                return Ok(self.emit_safe_div_mod(a, b, fb, false));
            }
            "smod_or" => {
                exact(3)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                let fb = self.lower_expr(&args[2], locals)?;
                return Ok(self.emit_safe_div_mod(a, b, fb, true));
            }
            "mul_shr_q12" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                let helper = self.mb.synthesize_mul_shr_helper(12);
                return Ok(self.emit_call(RawCallTarget::Alias(helper), vec![a, b], Type::I64));
            }
            "mul_shr" => {
                exact(3)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                let shift = args[2]
                    .as_sym()
                    .and_then(parse_u32_lit)
                    .filter(|&k| (1..=30).contains(&k))
                    .ok_or_else(|| {
                        syntax_err(
                            args[2].span(),
                            "'mul_shr' shift must be an integer literal in 1..=30",
                        )
                    })?;
                let helper = self.mb.synthesize_mul_shr_helper(shift);
                return Ok(self.emit_call(RawCallTarget::Alias(helper), vec![a, b], Type::I64));
            }
            "i64_to_str" => {
                exact(1)?;
                let x = self.lower_expr(&args[0], locals)?;
                let helper = self.mb.synthesize_i64_to_str_helper();
                return Ok(self.emit_call(RawCallTarget::Alias(helper), vec![x], Type::Str));
            }
            "u8_list_to_bytes" | "bytes_from_u8_list" => {
                exact(1)?;
                let xs = self.lower_expr(&args[0], locals)?;
                self.check_byte_list(&xs, &args[0])?;
                let helper = self.mb.synthesize_u8_list_to_bytes_helper();
                return Ok(self.emit_call(RawCallTarget::Alias(helper), vec![xs], Type::Bytes));
            }
            "untag" => {
                exact(1)?;
                return self.lower_expr(&args[0], locals);
            }
            "rescale" => {
                exact(3)?;
                let from_b = args[0]
                    .as_sym()
                    .and_then(parse_u32_lit)
                    .filter(|&k| k <= 30)
                    .ok_or_else(|| {
                        syntax_err(args[0].span(), "'rescale' from_bits must be 0..=30")
                    })?;
                let to_b = args[1]
                    .as_sym()
                    .and_then(parse_u32_lit)
                    .filter(|&k| k <= 30)
                    .ok_or_else(|| {
                        syntax_err(args[1].span(), "'rescale' to_bits must be 0..=30")
                    })?;
                let v = self.lower_expr(&args[2], locals)?;
                match from_b.cmp(&to_b) {
                    // A value of another type goes on to the check of an operator that takes numbers.
                    std::cmp::Ordering::Equal if self.operand_type(&v) == Type::I64 => {
                        return Ok(v)
                    }
                    std::cmp::Ordering::Equal => {
                        return Ok(self.emit(InstOp::Shr(v, Operand::I64(0)), Type::I64));
                    }
                    std::cmp::Ordering::Greater => {
                        let sh = (from_b - to_b) as i64;
                        return Ok(self.emit(InstOp::Shr(v, Operand::I64(sh)), Type::I64));
                    }
                    std::cmp::Ordering::Less => {
                        let factor = 1_i64 << (to_b - from_b);
                        return Ok(self.emit_saturating_mul(v, Operand::I64(factor)));
                    }
                }
            }
            "pack4" => {
                exact(4)?;
                let mut acc = Operand::I64(0);
                for (lane, af) in args.iter().enumerate() {
                    let raw = self.lower_expr(af, locals)?;
                    check_range(literal_of(&raw), -32768, 32767, af.span())?;
                    let lo_ok =
                        self.emit(InstOp::Lt(raw.clone(), Operand::I64(-32768)), Type::Bool);
                    let cl_lo = self.emit(InstOp::Sel(lo_ok, Operand::I64(-32768), raw), Type::I64);
                    let hi_ok =
                        self.emit(InstOp::Gt(cl_lo.clone(), Operand::I64(32767)), Type::Bool);
                    let cl = self.emit(InstOp::Sel(hi_ok, Operand::I64(32767), cl_lo), Type::I64);
                    let m = self.emit(InstOp::BitAnd(cl, Operand::I64(65535)), Type::I64);
                    let sh = if lane == 0 {
                        m
                    } else {
                        self.emit(InstOp::Shl(m, Operand::I64((lane * 16) as i64)), Type::I64)
                    };
                    acc = if lane == 0 {
                        sh
                    } else {
                        self.emit(InstOp::BitOr(acc, sh), Type::I64)
                    };
                }
                return Ok(acc);
            }
            "lane4" => {
                exact(2)?;
                let w = self.lower_expr(&args[0], locals)?;
                let idx = args[1]
                    .as_sym()
                    .and_then(parse_u32_lit)
                    .filter(|&k| k < 4)
                    .ok_or_else(|| {
                        syntax_err(args[1].span(), "'lane4' index must be literal 0..=3")
                    })?;
                let sh_left = (48 - idx * 16) as i64;
                let s1 = if sh_left == 0 {
                    w
                } else {
                    self.emit(InstOp::Shl(w, Operand::I64(sh_left)), Type::I64)
                };
                return Ok(self.emit(InstOp::Shr(s1, Operand::I64(48)), Type::I64));
            }
            "swar_dot4" => {
                exact(2)?;
                let u = self.lower_expr(&args[0], locals)?;
                let v = self.lower_expr(&args[1], locals)?;
                let mut sum = Operand::I64(0);
                for idx in 0..4u32 {
                    let sh = (48 - idx * 16) as i64;
                    let ul0 = if sh == 0 {
                        u.clone()
                    } else {
                        self.emit(InstOp::Shl(u.clone(), Operand::I64(sh)), Type::I64)
                    };
                    let vl0 = if sh == 0 {
                        v.clone()
                    } else {
                        self.emit(InstOp::Shl(v.clone(), Operand::I64(sh)), Type::I64)
                    };
                    let ul = self.emit(InstOp::Shr(ul0, Operand::I64(48)), Type::I64);
                    let vl = self.emit(InstOp::Shr(vl0, Operand::I64(48)), Type::I64);
                    let prod = self.emit(InstOp::WMul(ul, vl), Type::I64);
                    sum = if idx == 0 {
                        prod
                    } else {
                        self.emit(InstOp::WAdd(sum, prod), Type::I64)
                    };
                }
                return Ok(sum);
            }
            "swar_add4_sat" => {
                exact(2)?;
                let u = self.lower_expr(&args[0], locals)?;
                let v = self.lower_expr(&args[1], locals)?;
                let mut acc = Operand::I64(0);
                for idx in 0..4u32 {
                    let sh = (48 - idx * 16) as i64;
                    let ul0 = if sh == 0 {
                        u.clone()
                    } else {
                        self.emit(InstOp::Shl(u.clone(), Operand::I64(sh)), Type::I64)
                    };
                    let vl0 = if sh == 0 {
                        v.clone()
                    } else {
                        self.emit(InstOp::Shl(v.clone(), Operand::I64(sh)), Type::I64)
                    };
                    let ul = self.emit(InstOp::Shr(ul0, Operand::I64(48)), Type::I64);
                    let vl = self.emit(InstOp::Shr(vl0, Operand::I64(48)), Type::I64);
                    let raw = self.emit(InstOp::WAdd(ul, vl), Type::I64);
                    let lo = self.emit(InstOp::Lt(raw.clone(), Operand::I64(-32768)), Type::Bool);
                    let c1 = self.emit(InstOp::Sel(lo, Operand::I64(-32768), raw), Type::I64);
                    let hi = self.emit(InstOp::Gt(c1.clone(), Operand::I64(32767)), Type::Bool);
                    let cl = self.emit(InstOp::Sel(hi, Operand::I64(32767), c1), Type::I64);
                    let m = self.emit(InstOp::BitAnd(cl, Operand::I64(65535)), Type::I64);
                    let sl = if idx == 0 {
                        m
                    } else {
                        self.emit(InstOp::Shl(m, Operand::I64((idx * 16) as i64)), Type::I64)
                    };
                    acc = if idx == 0 {
                        sl
                    } else {
                        self.emit(InstOp::BitOr(acc, sl), Type::I64)
                    };
                }
                return Ok(acc);
            }
            "swar_lerp4" => {
                exact(3)?;
                let u = self.lower_expr(&args[0], locals)?;
                let v = self.lower_expr(&args[1], locals)?;
                let t_raw = self.lower_expr(&args[2], locals)?;
                let t_lo = self.emit(InstOp::Lt(t_raw.clone(), Operand::I64(0)), Type::Bool);
                let t1 = self.emit(InstOp::Sel(t_lo, Operand::I64(0), t_raw), Type::I64);
                let t_hi = self.emit(InstOp::Gt(t1.clone(), Operand::I64(4096)), Type::Bool);
                let t = self.emit(InstOp::Sel(t_hi, Operand::I64(4096), t1), Type::I64);
                let mut acc = Operand::I64(0);
                for idx in 0..4u32 {
                    let sh = (48 - idx * 16) as i64;
                    let ul0 = if sh == 0 {
                        u.clone()
                    } else {
                        self.emit(InstOp::Shl(u.clone(), Operand::I64(sh)), Type::I64)
                    };
                    let vl0 = if sh == 0 {
                        v.clone()
                    } else {
                        self.emit(InstOp::Shl(v.clone(), Operand::I64(sh)), Type::I64)
                    };
                    let ul = self.emit(InstOp::Shr(ul0, Operand::I64(48)), Type::I64);
                    let vl = self.emit(InstOp::Shr(vl0, Operand::I64(48)), Type::I64);
                    let diff = self.emit(InstOp::WSub(vl, ul.clone()), Type::I64);
                    let scaled = self.emit(InstOp::WMul(diff, t.clone()), Type::I64);
                    let delta = self.emit(InstOp::Shr(scaled, Operand::I64(12)), Type::I64);
                    let raw = self.emit(InstOp::WAdd(ul, delta), Type::I64);
                    let lo = self.emit(InstOp::Lt(raw.clone(), Operand::I64(-32768)), Type::Bool);
                    let c1 = self.emit(InstOp::Sel(lo, Operand::I64(-32768), raw), Type::I64);
                    let hi = self.emit(InstOp::Gt(c1.clone(), Operand::I64(32767)), Type::Bool);
                    let cl = self.emit(InstOp::Sel(hi, Operand::I64(32767), c1), Type::I64);
                    let m = self.emit(InstOp::BitAnd(cl, Operand::I64(65535)), Type::I64);
                    let sl = if idx == 0 {
                        m
                    } else {
                        self.emit(InstOp::Shl(m, Operand::I64((idx * 16) as i64)), Type::I64)
                    };
                    acc = if idx == 0 {
                        sl
                    } else {
                        self.emit(InstOp::BitOr(acc, sl), Type::I64)
                    };
                }
                return Ok(acc);
            }
            "bytes_rep" => {
                exact(3)?;
                let b_val = self.lower_expr(&args[0], locals)?;
                check_range(literal_of(&b_val), 0, 255, args[0].span())?;
                let count = self.lower_expr(&args[1], locals)?;
                self.check_count(&count, head, args[1].span())?;
                let cap = args[2]
                    .as_sym()
                    .and_then(|s| s.parse::<usize>().ok())
                    .filter(|&c| (1..=1_048_576).contains(&c))
                    .ok_or_else(|| {
                        syntax_err(
                            args[2].span(),
                            "'bytes_rep' max_cap must be literal 1..=1048576",
                        )
                    })?;
                let lut: Vec<u8> = (0u8..=255u8).collect();
                let lut_op = self.emit(InstOp::ConstBytes(lut), Type::Bytes);
                let idx = self.emit(InstOp::BitAnd(b_val, Operand::I64(255)), Type::I64);
                let hi = self.emit(InstOp::WAdd(idx.clone(), Operand::I64(1)), Type::I64);
                let opt_b_ty = Type::Sum(vec![Type::Unit, Type::Bytes]);
                let one_opt = self.emit(InstOp::BytesSlice(lut_op, idx, hi), opt_b_ty.clone());
                let e0 = self.cur_block;
                let miss0 = self.alloc_block(vec![Type::Unit]);
                let hit0 = self.alloc_block(vec![Type::Bytes]);
                let join0 = self.alloc_block(vec![Type::Bytes]);
                self.blocks[e0].term = Terminator::Match {
                    scrutinee: one_opt,
                    arms: vec![
                        BranchTarget {
                            block: miss0 as u32,
                            args: vec![],
                        },
                        BranchTarget {
                            block: hit0 as u32,
                            args: vec![],
                        },
                    ],
                };
                self.cur_block = miss0;
                let empty_b = self.emit(InstOp::ConstBytes(vec![]), Type::Bytes);
                self.blocks[miss0].term = Terminator::Jmp(BranchTarget {
                    block: join0 as u32,
                    args: vec![empty_b],
                });
                self.cur_block = hit0;
                let one_b = self.emit(InstOp::Copy(Operand::BlockParam(0)), Type::Bytes);
                self.blocks[hit0].term = Terminator::Jmp(BranchTarget {
                    block: join0 as u32,
                    args: vec![one_b],
                });
                self.cur_block = join0;
                let mut cur_buf = self.emit(InstOp::Copy(Operand::BlockParam(0)), Type::Bytes);
                let mut cur_len = 1usize;
                while cur_len < cap {
                    cur_buf = self.emit(InstOp::BytesConcat(cur_buf.clone(), cur_buf), Type::Bytes);
                    cur_len *= 2;
                }
                let n_lo = self.emit(InstOp::Lt(count.clone(), Operand::I64(0)), Type::Bool);
                let n1 = self.emit(InstOp::Sel(n_lo, Operand::I64(0), count), Type::I64);
                let n_hi = self.emit(InstOp::Gt(n1.clone(), Operand::I64(cap as i64)), Type::Bool);
                let n_clamped =
                    self.emit(InstOp::Sel(n_hi, Operand::I64(cap as i64), n1), Type::I64);
                let sl_opt = self.emit(
                    InstOp::BytesSlice(cur_buf, Operand::I64(0), n_clamped),
                    opt_b_ty,
                );
                let e1 = self.cur_block;
                let miss1 = self.alloc_block(vec![Type::Unit]);
                let hit1 = self.alloc_block(vec![Type::Bytes]);
                let join1 = self.alloc_block(vec![Type::Bytes]);
                self.blocks[e1].term = Terminator::Match {
                    scrutinee: sl_opt,
                    arms: vec![
                        BranchTarget {
                            block: miss1 as u32,
                            args: vec![],
                        },
                        BranchTarget {
                            block: hit1 as u32,
                            args: vec![],
                        },
                    ],
                };
                self.cur_block = miss1;
                let empty_b2 = self.emit(InstOp::ConstBytes(vec![]), Type::Bytes);
                self.blocks[miss1].term = Terminator::Jmp(BranchTarget {
                    block: join1 as u32,
                    args: vec![empty_b2],
                });
                self.cur_block = hit1;
                let res_b = self.emit(InstOp::Copy(Operand::BlockParam(0)), Type::Bytes);
                self.blocks[hit1].term = Terminator::Jmp(BranchTarget {
                    block: join1 as u32,
                    args: vec![res_b],
                });
                self.cur_block = join1;
                return Ok(self.emit(InstOp::Copy(Operand::BlockParam(0)), Type::Bytes));
            }
            "bi" | "bi_from_i64" => {
                exact(1)?;
                let x = self.lower_expr(&args[0], locals)?;
                self.mb.ensure_bigint_helpers();
                let bi_ty = Type::Tuple(vec![Type::Bool, Type::List(Box::new(Type::I64))]);
                return Ok(self.emit_call(
                    RawCallTarget::Alias("__bi.from_i64".to_owned()),
                    vec![x],
                    bi_ty,
                ));
            }
            "bi_add" | "bi+" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                self.mb.ensure_bigint_helpers();
                let bi_ty = Type::Tuple(vec![Type::Bool, Type::List(Box::new(Type::I64))]);
                return Ok(self.emit_call(
                    RawCallTarget::Alias("__bi.add".to_owned()),
                    vec![a, b],
                    bi_ty,
                ));
            }
            "bi_sub" | "bi-" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                self.mb.ensure_bigint_helpers();
                let bi_ty = Type::Tuple(vec![Type::Bool, Type::List(Box::new(Type::I64))]);
                return Ok(self.emit_call(
                    RawCallTarget::Alias("__bi.sub".to_owned()),
                    vec![a, b],
                    bi_ty,
                ));
            }
            "bi_mul" | "bi*" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                self.mb.ensure_bigint_helpers();
                let bi_ty = Type::Tuple(vec![Type::Bool, Type::List(Box::new(Type::I64))]);
                return Ok(self.emit_call(
                    RawCallTarget::Alias("__bi.mul".to_owned()),
                    vec![a, b],
                    bi_ty,
                ));
            }
            "bi_neg" => {
                exact(1)?;
                let a = self.lower_expr(&args[0], locals)?;
                self.mb.ensure_bigint_helpers();
                let bi_ty = Type::Tuple(vec![Type::Bool, Type::List(Box::new(Type::I64))]);
                return Ok(self.emit_call(
                    RawCallTarget::Alias("__bi.neg".to_owned()),
                    vec![a],
                    bi_ty,
                ));
            }
            "bi_cmp" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                self.mb.ensure_bigint_helpers();
                return Ok(self.emit_call(
                    RawCallTarget::Alias("__bi.cmp".to_owned()),
                    vec![a, b],
                    Type::I64,
                ));
            }
            "bi_eq" | "bi==" | "bi_lt" | "bi<" | "bi_le" | "bi<=" | "bi_gt" | "bi>" | "bi_ge"
            | "bi>=" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                self.mb.ensure_bigint_helpers();
                let c = self.emit_call(
                    RawCallTarget::Alias("__bi.cmp".to_owned()),
                    vec![a, b],
                    Type::I64,
                );
                let cmp_op = match head {
                    "bi_eq" | "bi==" => InstOp::Eq(c, Operand::I64(0)),
                    "bi_lt" | "bi<" => InstOp::Lt(c, Operand::I64(0)),
                    "bi_le" | "bi<=" => InstOp::Le(c, Operand::I64(0)),
                    "bi_gt" | "bi>" => InstOp::Gt(c, Operand::I64(0)),
                    "bi_ge" | "bi>=" => InstOp::Ge(c, Operand::I64(0)),
                    _ => unreachable!(),
                };
                return Ok(self.emit(cmp_op, Type::Bool));
            }
            "bi_to_str" => {
                exact(1)?;
                let a = self.lower_expr(&args[0], locals)?;
                self.mb.ensure_bigint_helpers();
                return Ok(self.emit_call(
                    RawCallTarget::Alias("__bi.to_str".to_owned()),
                    vec![a],
                    Type::Str,
                ));
            }
            _ => {}
        }

        // 3. Total Collection Combinators (`range`, `map`, `fold`, `filter`)
        match head {
            "range" | "list_range" => {
                exact(2)?;
                let start = self.lower_expr(&args[0], locals)?;
                let count = self.lower_expr(&args[1], locals)?;
                self.check_count(&count, head, args[1].span())?;
                let helper = self.mb.synthesize_range_combinator();
                return Ok(self.emit_call(
                    RawCallTarget::Alias(helper),
                    vec![start, count],
                    Type::List(Box::new(Type::I64)),
                ));
            }
            "tabulate" | "list_tabulate" => {
                if args.len() < 2 {
                    return Err(syntax_err(
                        sp,
                        "'tabulate' expects '(tabulate count @fn ...env)'",
                    ));
                }
                let count = self.lower_expr(&args[0], locals)?;
                self.check_count(&count, head, args[0].span())?;
                let (callee_name, env_forms) =
                    self.combinator_step(head, &args[1..], &[Type::I64], sp)?;
                let callee_ret = self
                    .mb
                    .sigs
                    .get(&callee_name)
                    .map(|s| s.ret.clone())
                    .unwrap_or(Type::I64);
                let mut env_ops = Vec::with_capacity(env_forms.len());
                let mut env_tys = Vec::with_capacity(env_forms.len());
                for ef in env_forms {
                    let op = self.lower_expr(ef, locals)?;
                    env_tys.push(self.operand_type(&op));
                    env_ops.push(op);
                }
                let helper =
                    self.mb
                        .synthesize_tabulate_combinator(&callee_ret, &callee_name, &env_tys);
                let mut call_ops = Vec::with_capacity(1 + env_ops.len());
                call_ops.push(count);
                call_ops.extend(env_ops);
                let written = self.written_result(&callee_name).map(CType::list_of);
                let out_ty = Type::List(Box::new(callee_ret));
                let items = self.emit_call(RawCallTarget::Alias(helper), call_ops, out_ty);
                return Ok(self.note(items, written));
            }
            "scan" | "list_scan" => {
                if args.len() < 3 {
                    return Err(syntax_err(sp, "'scan' expects '(scan xs init @fn ...env)'"));
                }
                let xs = self.lower_expr(&args[0], locals)?;
                let seq_ty = self.operand_type(&xs).canonicalize();
                let Some(elem_ty) = sequence_element(&seq_ty) else {
                    return Err(not_a_sequence("scan", args[0].span()));
                };
                let init = self.lower_expr(&args[1], locals)?;
                let acc_ty = self.operand_type(&init).canonicalize();
                let (callee_name, env_forms) =
                    self.combinator_step(head, &args[2..], &[acc_ty.clone(), elem_ty.clone()], sp)?;
                let mut env_ops = Vec::with_capacity(env_forms.len());
                let mut env_tys = Vec::with_capacity(env_forms.len());
                for ef in env_forms {
                    let op = self.lower_expr(ef, locals)?;
                    env_tys.push(self.operand_type(&op));
                    env_ops.push(op);
                }
                let out_list_ty = Type::List(Box::new(acc_ty.clone()));
                let pair_ty = Type::Tuple(vec![acc_ty.clone(), out_list_ty.clone()]);
                let env_mangle: Vec<String> = env_tys.iter().map(mangle_type).collect();
                let step_wrapper = format!(
                    "__comb.scan_step.{callee_name}.{}.{}.{}",
                    mangle_type(&elem_ty),
                    mangle_type(&acc_ty),
                    env_mangle.join("_")
                );
                if !self.mb.synthesized_combinators.contains_key(&step_wrapper) {
                    let mut w_params = vec![pair_ty.clone(), elem_ty.clone()];
                    w_params.extend_from_slice(&env_tys);
                    let mut inner_args = vec![Operand::Reg(0), Operand::Param(1)];
                    for i in 0..env_tys.len() {
                        inner_args.push(Operand::Param(2 + i as u32));
                    }
                    let target = if let Some(hex) = callee_name.strip_prefix('#') {
                        RawCallTarget::Node(NodeId::from_hex(hex).unwrap_or_default())
                    } else {
                        RawCallTarget::Alias(callee_name.clone())
                    };
                    let wb = RawBlock {
                        params: vec![],
                        is_loop: false,
                        inv: None,
                        dec: None,
                        insts: vec![
                            RawInst {
                                dst: 0,
                                op: RawInstOp::Resolved(InstOp::Proj(0, Operand::Param(0))),
                            },
                            RawInst {
                                dst: 1,
                                op: RawInstOp::Resolved(InstOp::Proj(1, Operand::Param(0))),
                            },
                            RawInst {
                                dst: 2,
                                op: RawInstOp::Call(target, inner_args),
                            },
                            RawInst {
                                dst: 3,
                                op: RawInstOp::Resolved(InstOp::ListPush(
                                    Operand::Reg(1),
                                    Operand::Reg(2),
                                )),
                            },
                            RawInst {
                                dst: 4,
                                op: RawInstOp::Resolved(InstOp::Tup(vec![
                                    Operand::Reg(2),
                                    Operand::Reg(3),
                                ])),
                            },
                        ],
                        term: Terminator::Ret(Operand::Reg(4)),
                    };
                    self.mb.sigs.insert(
                        step_wrapper.clone(),
                        FnSig {
                            _params: w_params.clone(),
                            ret: pair_ty.clone(),
                        },
                    );
                    self.mb.synthesized_combinators.insert(
                        step_wrapper.clone(),
                        RawNode {
                            bind: Some(step_wrapper.clone()),
                            kind: NodeKind::Fn,
                            params: w_params,
                            return_type: pair_ty.clone(),
                            effects: Effects::new(),
                            dec: None,
                            pre: None,
                            post: None,
                            body: Some(RawRegion { blocks: vec![wb] }),
                            mocks: TestMocks::default(),
                        },
                    );
                }
                let fold_helper = self.mb.synthesize_list_combinator(
                    "fold",
                    &seq_ty,
                    &pair_ty,
                    &step_wrapper,
                    &env_tys,
                );
                let empty_out = self.emit(InstOp::ListNew(acc_ty), out_list_ty.clone());
                let init_pair = self.emit(InstOp::Tup(vec![init, empty_out]), pair_ty.clone());
                let mut call_ops = Vec::with_capacity(2 + env_ops.len());
                call_ops.push(xs);
                call_ops.push(init_pair);
                call_ops.extend(env_ops);
                let res_pair = self.emit_call(RawCallTarget::Alias(fold_helper), call_ops, pair_ty);
                let written = self.written_result(&callee_name).map(CType::list_of);
                return Ok(self.emit_noted(InstOp::Proj(1, res_pair), out_list_ty, written));
            }
            "map" | "list_map" | "filter" | "list_filter" => {
                if args.len() < 2 {
                    return Err(syntax_err(
                        sp,
                        format!("'{head}' expects '({head} xs @fn ...env)'"),
                    ));
                }
                let is_filter = head.contains("filter");
                let xs = self.lower_expr(&args[0], locals)?;
                let seq_ty = self.operand_type(&xs).canonicalize();
                let Some(elem_ty) = sequence_element(&seq_ty) else {
                    return Err(not_a_sequence(head, args[0].span()));
                };
                let (callee_name, env_forms) =
                    self.combinator_step(head, &args[1..], std::slice::from_ref(&elem_ty), sp)?;
                let callee_ret = self
                    .mb
                    .sigs
                    .get(&callee_name)
                    .map(|s| s.ret.clone())
                    .unwrap_or(if is_filter { Type::Bool } else { Type::I64 });
                let mut env_ops = Vec::with_capacity(env_forms.len());
                let mut env_tys = Vec::with_capacity(env_forms.len());
                for ef in env_forms {
                    let op = self.lower_expr(ef, locals)?;
                    env_tys.push(self.operand_type(&op));
                    env_ops.push(op);
                }
                let kind = if is_filter { "filter" } else { "map" };
                let helper = self.mb.synthesize_list_combinator(
                    kind,
                    &seq_ty,
                    &callee_ret,
                    &callee_name,
                    &env_tys,
                );
                let out_ty = Type::List(Box::new(if is_filter { elem_ty } else { callee_ret }));
                let written = if !is_filter {
                    self.written_result(&callee_name).map(CType::list_of)
                } else if matches!(seq_ty, Type::List(_)) {
                    self.written_type(&xs)
                } else {
                    None
                };
                let mut call_ops = Vec::with_capacity(1 + env_ops.len());
                call_ops.push(xs);
                call_ops.extend(env_ops);
                let items = self.emit_call(RawCallTarget::Alias(helper), call_ops, out_ty);
                return Ok(self.note(items, written));
            }
            "fold" | "list_fold" | "foldi" => {
                let indexed = head == "foldi";
                let kind = if indexed { "foldi" } else { "fold" };
                if args.len() < 3 {
                    return Err(syntax_err(
                        sp,
                        format!("'{kind}' expects '({kind} xs init @fn ...env)'"),
                    ));
                }
                let xs = self.lower_expr(&args[0], locals)?;
                let seq_ty = self.operand_type(&xs).canonicalize();
                let Some(elem_ty) = sequence_element(&seq_ty) else {
                    return Err(not_a_sequence(kind, args[0].span()));
                };
                let init = self.lower_expr(&args[1], locals)?;
                let acc_ty = self.operand_type(&init).canonicalize();
                let handed: &[Type] = if indexed {
                    &[acc_ty.clone(), Type::I64, elem_ty]
                } else {
                    &[acc_ty.clone(), elem_ty]
                };
                let (callee_name, env_forms) =
                    self.combinator_step(head, &args[2..], handed, sp)?;
                if indexed {
                    self.mb
                        .indexed_steps
                        .push((callee_name.clone(), args[2].span()));
                }
                let mut env_ops = Vec::with_capacity(env_forms.len());
                let mut env_tys = Vec::with_capacity(env_forms.len());
                for ef in env_forms {
                    let op = self.lower_expr(ef, locals)?;
                    env_tys.push(self.operand_type(&op));
                    env_ops.push(op);
                }
                let helper = self.mb.synthesize_list_combinator(
                    kind,
                    &seq_ty,
                    &acc_ty,
                    &callee_name,
                    &env_tys,
                );
                let both = self
                    .written_type(&init)
                    .zip(self.written_result(&callee_name));
                let written = both.and_then(|(first, next)| self.merged(&first, &next).told());
                let mut call_ops = Vec::with_capacity(2 + env_ops.len());
                call_ops.push(xs);
                call_ops.push(init);
                call_ops.extend(env_ops);
                let last = self.emit_call(RawCallTarget::Alias(helper), call_ops, acc_ty);
                return Ok(self.note(last, written));
            }
            _ => {}
        }

        // 4. Variadic Booleans (`&` / `and`, `|` / `or`) & Unary `-` / `!`
        if matches!(head, "&" | "and") {
            if args.is_empty() {
                return Err(syntax_err(sp, format!("'{head}' needs operands")));
            }
            let mut acc = self.lower_expr(&args[0], locals)?;
            for a in &args[1..] {
                let rhs = self.lower_expr(a, locals)?;
                acc = self.emit(InstOp::And(acc, rhs), Type::Bool);
            }
            // One operand alone meets no operator that would check its type.
            if self.operand_type(&acc) != Type::Bool {
                acc = self.emit(InstOp::And(acc, Operand::Bool(true)), Type::Bool);
            }
            return Ok(acc);
        }
        if matches!(head, "|" | "or") {
            if args.is_empty() {
                return Err(syntax_err(sp, format!("'{head}' needs operands")));
            }
            let mut acc = self.lower_expr(&args[0], locals)?;
            for a in &args[1..] {
                let rhs = self.lower_expr(a, locals)?;
                acc = self.emit(InstOp::Or(acc, rhs), Type::Bool);
            }
            if self.operand_type(&acc) != Type::Bool {
                acc = self.emit(InstOp::Or(acc, Operand::Bool(false)), Type::Bool);
            }
            return Ok(acc);
        }
        if head == "neg" {
            exact(1)?;
        }
        if (head == "-" || head == "neg") && args.len() == 1 {
            let a = self.lower_expr(&args[0], locals)?;
            return Ok(self.emit(InstOp::Neg(a), Type::I64));
        }
        if matches!(head, "!" | "not") {
            exact(1)?;
            let a = self.lower_expr(&args[0], locals)?;
            return Ok(self.emit(InstOp::Not(a), Type::Bool));
        }

        // 5. Named ADT Constructor `(ctor Variant [T...] payload...)` or `(Option::Some [i] val)`
        if head == "ctor" {
            if args.is_empty() {
                return Err(syntax_err(sp, "'ctor' requires variant name"));
            }
            let Some(vname) = args[0].as_sym() else {
                return Err(syntax_err(
                    args[0].span(),
                    "'ctor' variant name must be a symbol",
                ));
            };
            return self.lower_adt_ctor(vname, &args[1..], sp, locals);
        }
        if self.mb.tenv.ctors.contains_key(head) {
            return self.lower_adt_ctor(head, args, sp, locals);
        }

        // 6. Tuple projection shorthand `(.0 tup)`, `(.1 tup)`, ...
        if let Some(idx_str) = head.strip_prefix('.') {
            if let Some(idx) = parse_u32_lit(idx_str) {
                exact(1)?;
                let tup = self.lower_expr(&args[0], locals)?;
                let fty = match self.operand_type(&tup).canonicalize() {
                    Type::Tuple(ts) => ts.get(idx as usize).cloned().unwrap_or(Type::Unknown),
                    _ => Type::Unknown,
                };
                return Ok(self.emit(InstOp::Proj(idx, tup), fty));
            }
        }

        // 7. Standard BAIFAI 2.0 Flat-SSA Opcodes
        match head {
            "+" | "add" | "-" | "sub" | "*" | "mul" | "/" | "div" | "%" | "mod" | "w+" | "wadd"
            | "w-" | "wsub" | "w*" | "wmul" | "band" | "bit_and" | "bor" | "bit_or" | "bxor"
            | "bit_xor" | "<<" | "shl" | ">>" | "shr" | ">>>" | "ushr" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                let op = match head {
                    "+" | "add" => InstOp::Add(a, b),
                    "-" | "sub" => InstOp::Sub(a, b),
                    "*" | "mul" => InstOp::Mul(a, b),
                    "/" | "div" => InstOp::Div(a, b),
                    "%" | "mod" => InstOp::Mod(a, b),
                    "w+" | "wadd" => InstOp::WAdd(a, b),
                    "w-" | "wsub" => InstOp::WSub(a, b),
                    "w*" | "wmul" => InstOp::WMul(a, b),
                    "band" | "bit_and" => InstOp::BitAnd(a, b),
                    "bor" | "bit_or" => InstOp::BitOr(a, b),
                    "bxor" | "bit_xor" => InstOp::BitXor(a, b),
                    "<<" | "shl" => InstOp::Shl(a, b),
                    ">>" | "shr" => InstOp::Shr(a, b),
                    ">>>" | "ushr" => InstOp::UShr(a, b),
                    _ => unreachable!(),
                };
                return Ok(self.emit(op, Type::I64));
            }
            "==" | "eq" | "!=" | "ne" | "<" | "lt" | "<=" | "le" | ">" | "gt" | ">=" | "ge" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                let op = match head {
                    "==" | "eq" => InstOp::Eq(a, b),
                    "!=" | "ne" => InstOp::Ne(a, b),
                    "<" | "lt" => InstOp::Lt(a, b),
                    "<=" | "le" => InstOp::Le(a, b),
                    ">" | "gt" => InstOp::Gt(a, b),
                    ">=" | "ge" => InstOp::Ge(a, b),
                    _ => unreachable!(),
                };
                return Ok(self.emit(op, Type::Bool));
            }
            "field" => {
                exact(3)?;
                let field = self.mb.tenv.packed_field(&args[0], &args[1])?;
                let word = self.lower_expr(&args[2], locals)?;
                if self.operand_type(&word) != Type::I64 {
                    return Err(syntax_err(args[2].span(), "field requires an i64 word"));
                }
                return Ok(self.read_field(field, word));
            }
            "field_offset" => {
                exact(2)?;
                let field = self.mb.tenv.packed_field(&args[0], &args[1])?;
                return Ok(Operand::I64(i64::from(field.offset)));
            }
            "putfield" => {
                if args.len() < 4 || (args.len() & 1) != 0 {
                    return Err(syntax_err(
                        sp,
                        "expected (putfield Layout word field value ...)",
                    ));
                }
                let mut word = self.lower_expr(&args[1], locals)?;
                if self.operand_type(&word) != Type::I64 {
                    return Err(syntax_err(args[1].span(), "putfield requires an i64 word"));
                }
                let mut seen = BTreeSet::new();
                for pair in args[2..].chunks(2) {
                    let [k_form, v_form] = pair else {
                        return Err(syntax_err(
                            sp,
                            "expected (putfield Layout word field value ...)",
                        ));
                    };
                    let field = self.mb.tenv.packed_field(&args[0], k_form)?;
                    if !seen.insert(field.offset) {
                        return Err(syntax_err(k_form.span(), "duplicate putfield entry"));
                    }
                    let mut val = self.lower_expr(v_form, locals)?;
                    if matches!(field.kind, FieldKind::Boolean)
                        && self.operand_type(&val) == Type::Bool
                    {
                        val = self.emit(
                            InstOp::Sel(val, Operand::I64(1), Operand::I64(0)),
                            Type::I64,
                        );
                    } else if self.operand_type(&val) != Type::I64 {
                        return Err(syntax_err(
                            v_form.span(),
                            "putfield value must match field type (i64 or bool for B)",
                        ));
                    }
                    field.check_literal(&val, v_form.span())?;
                    word = self.replace_field(field, word, val);
                }
                return Ok(word);
            }
            "cas" => {
                exact(5)?;
                return self.lower_cas(args, locals);
            }
            "txn" | "txn_result" | "txn_reason" => {
                let output = match head {
                    "txn" => TransactionOutput::Word,
                    "txn_result" => TransactionOutput::Status,
                    _ => TransactionOutput::Reason,
                };
                return self.lower_transaction(args, sp, locals, output);
            }
            "newer" => {
                exact(3)?;
                let width = args[2]
                    .as_sym()
                    .and_then(parse_u32_lit)
                    .filter(|n| (1..=64).contains(n))
                    .ok_or_else(|| {
                        syntax_err(args[2].span(), "newer width must be a literal in 1..64")
                    })?;
                let candidate = self.lower_expr(&args[0], locals)?;
                let reference = self.lower_expr(&args[1], locals)?;
                if self.operand_type(&candidate) != Type::I64
                    || self.operand_type(&reference) != Type::I64
                {
                    return Err(syntax_err(sp, "newer requires two i64 counters"));
                }
                // Align the half-turn bit of the wrapping difference with the
                // sign bit. Strict positivity excludes both ties and half-turns.
                let delta = self.emit(InstOp::WSub(candidate, reference), Type::I64);
                let aligned = self.emit(
                    InstOp::Shl(delta, Operand::I64((64 - width) as i64)),
                    Type::I64,
                );
                return Ok(self.emit(InstOp::Gt(aligned, Operand::I64(0)), Type::Bool));
            }
            "bits" | "putbits" => {
                exact(if head == "bits" { 3 } else { 4 })?;
                let literal = |f: &Form| {
                    f.as_sym().and_then(parse_u32_lit).ok_or_else(|| {
                        syntax_err(
                            f.span(),
                            "field offset and width must be unsigned integer literals",
                        )
                    })
                };
                let offset = literal(&args[1])?;
                let width = literal(&args[2])?;
                if offset >= 64 || width == 0 || width > 64 - offset {
                    return Err(syntax_err(sp, "empty or out-of-range i64 bit field"));
                }
                let field = PackedField {
                    offset,
                    width,
                    kind: FieldKind::Unsigned,
                    place: 0,
                };
                let word = self.lower_expr(&args[0], locals)?;
                if head == "bits" {
                    return Ok(self.read_field(field, word));
                }
                let value = self.lower_expr(&args[3], locals)?;
                // The bits have no sign, so -1 may stand for all ones.
                let signed = PackedField {
                    kind: FieldKind::Signed,
                    ..field
                };
                if signed.check_literal(&value, sp).is_err() {
                    field.check_literal(&value, args[3].span())?;
                }
                return Ok(self.replace_field(field, word, value));
            }
            "b2i" => {
                exact(1)?;
                let c = self.lower_expr(&args[0], locals)?;
                if self.operand_type(&c) != Type::Bool {
                    return Err(Diagnostic::error(
                        "E_TYPE",
                        format!(
                            "line {}, col {}: 'b2i' requires a bool operand",
                            sp.line, sp.col
                        ),
                    ));
                }
                return Ok(self.emit(InstOp::Sel(c, Operand::I64(1), Operand::I64(0)), Type::I64));
            }
            "sel" => {
                exact(3)?;
                let c = self.lower_expr(&args[0], locals)?;
                let t = self.lower_expr(&args[1], locals)?;
                let f = self.lower_expr(&args[2], locals)?;
                let ty = self.operand_type(&t);
                let written = self.agreed(&ty, [&t, &f]);
                return Ok(self.emit_noted(InstOp::Sel(c, t, f), ty, written));
            }
            "tup" => return self.lower_tuple(args, locals),
            "proj" => {
                exact(2)?;
                let idx = args[0]
                    .as_sym()
                    .and_then(parse_u32_lit)
                    .ok_or_else(|| syntax_err(args[0].span(), "'proj' index must be u32"))?;
                let tup = self.lower_expr(&args[1], locals)?;
                let fty = match self.operand_type(&tup).canonicalize() {
                    Type::Tuple(ts) => ts.get(idx as usize).cloned().unwrap_or(Type::Unknown),
                    _ => Type::Unknown,
                };
                return Ok(self.emit(InstOp::Proj(idx, tup), fty));
            }
            "inj" => {
                exact(3)?;
                let idx = args[0]
                    .as_sym()
                    .and_then(parse_u32_lit)
                    .ok_or_else(|| syntax_err(args[0].span(), "'inj' variant index must be u32"))?;
                let sum_ty = self.mb.named_type(&args[1])?;
                let val = self.lower_expr(&args[2], locals)?;
                return Ok(self.emit(InstOp::Inj(idx, sum_ty.clone(), val), sum_ty));
            }
            "list_new" => {
                exact(1)?;
                let ety = self.mb.named_type(&args[0])?;
                let written = Some(CType::list_of(self.parse_written(&args[0])?));
                let ty = Type::List(Box::new(ety.clone()));
                return Ok(self.emit_noted(InstOp::ListNew(ety), ty, written));
            }
            "list" | "list_of" => {
                if args.is_empty() {
                    return Err(syntax_err(
                        sp,
                        "'list' requires element type '(list T ...)'",
                    ));
                }
                let ety = self.mb.named_type(&args[0])?;
                let mut ops = Vec::with_capacity(args.len() - 1);
                for a in &args[1..] {
                    ops.push(self.lower_expr(a, locals)?);
                }
                let written = Some(CType::list_of(self.parse_written(&args[0])?));
                let ty = Type::List(Box::new(ety.clone()));
                return Ok(self.emit_noted(InstOp::ListOf(ety, ops), ty, written));
            }
            "list_len" => {
                exact(1)?;
                let xs = self.lower_expr(&args[0], locals)?;
                return Ok(self.emit(InstOp::ListLen(xs), Type::I64));
            }
            "list_push" => {
                exact(2)?;
                let xs = self.lower_expr(&args[0], locals)?;
                let v = self.lower_expr(&args[1], locals)?;
                let (lty, written) = (self.operand_type(&xs), self.written_type(&xs));
                return Ok(self.emit_noted(InstOp::ListPush(xs, v), lty, written));
            }
            "list_get" => {
                exact(2)?;
                let xs = self.lower_expr(&args[0], locals)?;
                let idx = self.lower_expr(&args[1], locals)?;
                self.check_position(&idx, "list_len", args[1].span())?;
                let ety = match self.operand_type(&xs).canonicalize() {
                    Type::List(t) => *t,
                    _ => Type::Unknown,
                };
                return Ok(self.emit(InstOp::ListGet(xs, idx), Type::Sum(vec![Type::Unit, ety])));
            }
            "list_set" => {
                exact(3)?;
                let xs = self.lower_expr(&args[0], locals)?;
                let idx = self.lower_expr(&args[1], locals)?;
                let v = self.lower_expr(&args[2], locals)?;
                self.check_position(&idx, "list_len", args[1].span())?;
                let lty = self.operand_type(&xs);
                return Ok(self.emit(
                    InstOp::ListSet(xs, idx, v),
                    Type::Sum(vec![Type::Unit, lty]),
                ));
            }
            "map_new" => {
                exact(2)?;
                let kt = self.mb.named_type(&args[0])?;
                let vt = self.mb.named_type(&args[1])?;
                let key = Box::new(self.parse_written(&args[0])?);
                let written = CType::Map(key, Box::new(self.parse_written(&args[1])?));
                let ty = Type::Map(Box::new(kt.clone()), Box::new(vt.clone()));
                return Ok(self.emit_noted(InstOp::MapNew(kt, vt), ty, Some(written)));
            }
            "map_len" => {
                exact(1)?;
                let m = self.lower_expr(&args[0], locals)?;
                return Ok(self.emit(InstOp::MapLen(m), Type::I64));
            }
            "map_get" => {
                exact(2)?;
                let m = self.lower_expr(&args[0], locals)?;
                let k = self.lower_expr(&args[1], locals)?;
                let vt = match self.operand_type(&m).canonicalize() {
                    Type::Map(_, v) => *v,
                    _ => Type::Unknown,
                };
                return Ok(self.emit(InstOp::MapGet(m, k), Type::Sum(vec![Type::Unit, vt])));
            }
            "map_put" => {
                exact(3)?;
                let m = self.lower_expr(&args[0], locals)?;
                let k = self.lower_expr(&args[1], locals)?;
                let v = self.lower_expr(&args[2], locals)?;
                let (mty, written) = (self.operand_type(&m), self.written_type(&m));
                return Ok(self.emit_noted(InstOp::MapPut(m, k, v), mty, written));
            }
            "map_del" => {
                exact(2)?;
                let m = self.lower_expr(&args[0], locals)?;
                let k = self.lower_expr(&args[1], locals)?;
                let (mty, written) = (self.operand_type(&m), self.written_type(&m));
                return Ok(self.emit_noted(InstOp::MapDel(m, k), mty, written));
            }
            "map_keys" => {
                exact(1)?;
                let m = self.lower_expr(&args[0], locals)?;
                let kt = match self.operand_type(&m).canonicalize() {
                    Type::Map(k, _) => *k,
                    _ => Type::Unknown,
                };
                return Ok(self.emit(InstOp::MapKeys(m), Type::List(Box::new(kt))));
            }
            "str_len" => {
                exact(1)?;
                let s = self.lower_expr(&args[0], locals)?;
                return Ok(self.emit(InstOp::StrLen(s), Type::I64));
            }
            "bytes_len" => {
                exact(1)?;
                let b = self.lower_expr(&args[0], locals)?;
                return Ok(self.emit(InstOp::BytesLen(b), Type::I64));
            }
            "str_concat" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                return Ok(self.emit(InstOp::StrConcat(a, b), Type::Str));
            }
            "bytes_concat" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                return Ok(self.emit(InstOp::BytesConcat(a, b), Type::Bytes));
            }
            "str_slice" => {
                exact(3)?;
                let s = self.lower_expr(&args[0], locals)?;
                let l = self.lower_expr(&args[1], locals)?;
                let h = self.lower_expr(&args[2], locals)?;
                self.check_part(head, &l, &h, [args[1].span(), args[2].span()])?;
                return Ok(self.emit(
                    InstOp::StrSlice(s, l, h),
                    Type::Sum(vec![Type::Unit, Type::Str]),
                ));
            }
            "bytes_slice" => {
                exact(3)?;
                let b = self.lower_expr(&args[0], locals)?;
                let l = self.lower_expr(&args[1], locals)?;
                let h = self.lower_expr(&args[2], locals)?;
                self.check_part(head, &l, &h, [args[1].span(), args[2].span()])?;
                return Ok(self.emit(
                    InstOp::BytesSlice(b, l, h),
                    Type::Sum(vec![Type::Unit, Type::Bytes]),
                ));
            }
            "byte_at" => {
                exact(2)?;
                let b = self.lower_expr(&args[0], locals)?;
                let i = self.lower_expr(&args[1], locals)?;
                self.check_position(&i, "bytes_len", args[1].span())?;
                return Ok(self.emit(InstOp::ByteAt(b, i), Type::Sum(vec![Type::Unit, Type::I64])));
            }
            "str_to_bytes" => {
                exact(1)?;
                let s = self.lower_expr(&args[0], locals)?;
                return Ok(self.emit(InstOp::StrToBytes(s), Type::Bytes));
            }
            "bytes_to_str" => {
                exact(1)?;
                let b = self.lower_expr(&args[0], locals)?;
                return Ok(self.emit(
                    InstOp::BytesToStr(b),
                    Type::Sum(vec![Type::Unit, Type::Str]),
                ));
            }
            "emit" => {
                exact(1)?;
                let a = self.lower_expr(&args[0], locals)?;
                return Ok(self.emit(InstOp::Emit(a), Type::Unit));
            }
            "clock_now" => {
                exact(0)?;
                return Ok(self.emit(InstOp::ClockNow, Type::I64));
            }
            "rand_i64" => {
                exact(0)?;
                return Ok(self.emit(InstOp::RandI64, Type::I64));
            }
            "fs_read" => {
                exact(1)?;
                let k = self.lower_expr(&args[0], locals)?;
                return Ok(self.emit(InstOp::FsRead(k), Type::Sum(vec![Type::Unit, Type::Bytes])));
            }
            "net_call" => {
                exact(2)?;
                let ep = self.lower_expr(&args[0], locals)?;
                let p = self.lower_expr(&args[1], locals)?;
                return Ok(self.emit(
                    InstOp::NetCall(ep, p),
                    Type::Sum(vec![Type::Str, Type::Bytes]),
                ));
            }
            "fs_write" => {
                exact(3)?;
                let p = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                let r = self.lower_expr(&args[2], locals)?;
                return Ok(self.emit(
                    InstOp::FsWrite(p, b, r),
                    Type::Sum(vec![Type::Str, Type::Bool]),
                ));
            }
            "fs_rename" => {
                exact(2)?;
                let a = self.lower_expr(&args[0], locals)?;
                let b = self.lower_expr(&args[1], locals)?;
                return Ok(self.emit(
                    InstOp::FsRename(a, b),
                    Type::Sum(vec![Type::Str, Type::Bool]),
                ));
            }
            "fs_remove" => {
                exact(1)?;
                let p = self.lower_expr(&args[0], locals)?;
                return Ok(self.emit(InstOp::FsRemove(p), Type::Sum(vec![Type::Str, Type::Bool])));
            }
            "assert" => {
                self.check_assert(sp)?;
                exact(1)?;
                let c = self.lower_expr(&args[0], locals)?;
                return Ok(self.emit(InstOp::Assert(c), Type::Unit));
            }
            "hole" => {
                if args.len() < 2 {
                    return Err(syntax_err(sp, "'hole' requires '(hole id ty ...hints)'"));
                }
                let hid = args[0]
                    .as_sym()
                    .and_then(parse_u32_lit)
                    .ok_or_else(|| syntax_err(args[0].span(), "'hole' ID must be u32"))?;
                let ty = self.mb.named_type(&args[1])?;
                let mut hints = Vec::with_capacity(args.len() - 2);
                for h in &args[2..] {
                    hints.push(self.lower_expr(h, locals)?);
                }
                return Ok(self.emit(
                    InstOp::Hole {
                        hole_id: hid,
                        ty: ty.clone(),
                        hints,
                    },
                    ty,
                ));
            }
            "call_self" => {
                self.check_arm_call("", head, sp)?;
                let mut ops = Vec::with_capacity(args.len());
                for a in args {
                    ops.push(self.lower_expr(a, locals)?);
                }
                return Ok(self.emit_call(RawCallTarget::SelfNode, ops, self.fn_ret.clone()));
            }
            "call_scc" => return Err(syntax_err(sp, NO_CALL_SCC)),
            "call" | "call_inst" => {
                if args.is_empty() {
                    return Err(syntax_err(sp, "'call' requires target"));
                }
                let Some(t_sym) = args[0].as_sym() else {
                    return Err(syntax_err(
                        args[0].span(),
                        "call target must be '@alias' or '#hash'",
                    ));
                };
                return self.lower_call_target(t_sym, &args[1..], sp, locals);
            }
            _ => {}
        }

        // 8. Direct `@callee` / `#hash` call head (e.g. `(@fp_mul a b)` or `(@swap [i b] a b)`)
        if head.starts_with('@') || head.starts_with('#') {
            return self.lower_call_target(head, args, sp, locals);
        }

        let types = &self.mb.tenv;
        Err(types.unknown_word("unknown operator or expression head", head, sp))
    }

    fn lower_call_target(
        &mut self,
        target_sym: &str,
        args: &[Form],
        sp: Span,
        locals: &BTreeMap<String, Operand>,
    ) -> Result<Operand, Diagnostic> {
        if target_sym == "@self" {
            self.check_arm_call("", target_sym, sp)?;
            let mut ops = Vec::with_capacity(args.len());
            for a in args {
                ops.push(self.lower_expr(a, locals)?);
            }
            return Ok(self.emit_call(RawCallTarget::SelfNode, ops, self.fn_ret.clone()));
        }
        if let Some(hex) = target_sym.strip_prefix('#') {
            let id = NodeId::from_hex(hex).map_err(|e| syntax_err(sp, e))?;
            let mut ops = Vec::with_capacity(args.len());
            for a in args {
                ops.push(self.lower_expr(a, locals)?);
            }
            return Ok(self.emit_call(RawCallTarget::Node(id), ops, Type::Unknown));
        }

        let base_name = target_sym.strip_prefix('@').unwrap_or(target_sym);
        // Check for explicit `[T1 T2 ...]` type argument bracket at `args[0]`
        if let Some(Form::Bracket(tforms, _)) = args.first() {
            let mut concrete_targs = Vec::with_capacity(tforms.len());
            for tf in tforms {
                concrete_targs.push(self.mb.named_type(tf)?);
            }
            let spec_name =
                self.mb
                    .ensure_monomorphized(base_name, &concrete_targs, sp, self.mono_depth)?;
            self.check_arm_call(&spec_name, target_sym, sp)?;
            let mut ops = Vec::with_capacity(args.len() - 1);
            for a in &args[1..] {
                ops.push(self.lower_expr(a, locals)?);
            }
            let rty = self
                .mb
                .sigs
                .get(&spec_name)
                .map(|s| s.ret.clone())
                .unwrap_or(Type::Unknown);
            return Ok(self.emit_call(RawCallTarget::Alias(spec_name), ops, rty));
        }

        // Check if `base_name` is a generic function with omitted `[T...]` -> infer type args from value arguments!
        let mut ops = Vec::with_capacity(args.len());
        let mut arg_tys = Vec::with_capacity(args.len());
        for a in args {
            let o = self.lower_expr(a, locals)?;
            arg_tys.push(self.operand_type(&o));
            ops.push(o);
        }

        if let Some(tmpl) = self.mb.generics.get(base_name).cloned() {
            let inferred = infer_generic_type_args(&tmpl, &arg_tys, &self.mb.tenv, sp)?;
            let spec_name =
                self.mb
                    .ensure_monomorphized(base_name, &inferred, sp, self.mono_depth)?;
            self.check_arm_call(&spec_name, target_sym, sp)?;
            let rty = self
                .mb
                .sigs
                .get(&spec_name)
                .map(|s| s.ret.clone())
                .unwrap_or(Type::Unknown);
            return Ok(self.emit_call(RawCallTarget::Alias(spec_name), ops, rty));
        }

        self.check_arm_call(base_name, target_sym, sp)?;
        if Some(base_name) == self.self_name {
            return Ok(self.emit_call(RawCallTarget::SelfNode, ops, self.fn_ret.clone()));
        }
        let rty = self
            .mb
            .sigs
            .get(base_name)
            .map(|s| s.ret.clone())
            .unwrap_or(Type::Unknown);
        Ok(self.emit_call(RawCallTarget::Alias(base_name.to_owned()), ops, rty))
    }

    /// The function behind `head`, and the arguments that it gets besides the elements.
    fn combinator_step<'b>(
        &mut self,
        head: &str,
        tail: &'b [Form],
        prefix_arg_tys: &[Type],
        sp: Span,
    ) -> Result<(String, &'b [Form]), Diagnostic> {
        let (callee, rest) = self.resolve_combinator_callee(tail, prefix_arg_tys, sp)?;
        let word = tail[0].as_sym().unwrap_or_default();
        let named = word.starts_with(['@', '#']);
        self.mb.steps.push(Step {
            callee: callee.clone(),
            written: format!("{}{word}", if named { "" } else { "@" }),
            operator: head.to_owned(),
            span: tail[0].span(),
        });
        Ok((callee, rest))
    }

    fn resolve_combinator_callee<'b>(
        &mut self,
        tail: &'b [Form],
        prefix_arg_tys: &[Type],
        sp: Span,
    ) -> Result<(String, &'b [Form]), Diagnostic> {
        let Some(callee_sym) = tail[0].as_sym() else {
            return Err(syntax_err(
                tail[0].span(),
                "combinator function must be '@fn_name'",
            ));
        };
        let base = callee_sym.strip_prefix('@').unwrap_or(callee_sym);
        if let Some(Form::Bracket(tforms, _)) = tail.get(1) {
            let mut concrete_targs = Vec::with_capacity(tforms.len());
            for tf in tforms {
                concrete_targs.push(self.mb.named_type(tf)?);
            }
            let spec = self
                .mb
                .ensure_monomorphized(base, &concrete_targs, sp, self.mono_depth)?;
            return Ok((spec, &tail[2..]));
        }
        if let Some(tmpl) = self.mb.generics.get(base).cloned() {
            let inferred =
                infer_generic_type_args_prefix(&tmpl, prefix_arg_tys, &self.mb.tenv, sp)?;
            let spec = self
                .mb
                .ensure_monomorphized(base, &inferred, sp, self.mono_depth)?;
            return Ok((spec, &tail[1..]));
        }
        Ok((base.to_owned(), &tail[1..]))
    }

    fn lower_adt_ctor(
        &mut self,
        vname: &str,
        rest: &[Form],
        sp: Span,
        locals: &BTreeMap<String, Operand>,
    ) -> Result<Operand, Diagnostic> {
        let Some((adt_name, v_idx)) = self.mb.tenv.ctors.get(vname).cloned() else {
            let types = &self.mb.tenv;
            return Err(types.unknown_word("unknown ADT constructor", vname, sp));
        };
        if let Some(rm) = self.mb.tenv.rec_adts.get(&adt_name).cloned() {
            let mut arg_ops = Vec::with_capacity(rest.len());
            for vf in rest {
                arg_ops.push(self.lower_expr(vf, locals)?);
            }
            let shape = &rm.variants[v_idx].1;
            let mut cur_arena: Option<Operand> = None;
            let mut push_rec_child = |rb_inner: &mut Self, child_arena: Operand| -> Operand {
                rb_inner.mb.ensure_fp_sat_helpers();
                match cur_arena.take() {
                    None => {
                        let len0 = rb_inner.emit(InstOp::ListLen(child_arena.clone()), Type::I64);
                        let root0 = rb_inner.emit_call(
                            RawCallTarget::Alias("__fp.ssub".to_owned()),
                            vec![len0, Operand::I64(1)],
                            Type::I64,
                        );
                        cur_arena = Some(child_arena);
                        root0
                    }
                    Some(prev_arena) => {
                        let off = rb_inner.emit(InstOp::ListLen(prev_arena.clone()), Type::I64);
                        let (shift_fn, push_fn) =
                            rb_inner.mb.synthesize_rec_adt_shift_and_push(&rm);
                        let map_h = rb_inner.mb.synthesize_list_combinator(
                            "map",
                            &rm.arena_list_ty,
                            &rm.slot_sum_ty,
                            &shift_fn,
                            &[Type::I64],
                        );
                        let shifted = rb_inner.emit_call(
                            RawCallTarget::Alias(map_h),
                            vec![child_arena, off],
                            rm.arena_list_ty.clone(),
                        );
                        let fold_h = rb_inner.mb.synthesize_list_combinator(
                            "fold",
                            &rm.arena_list_ty,
                            &rm.arena_list_ty,
                            &push_fn,
                            &[],
                        );
                        let merged = rb_inner.emit_call(
                            RawCallTarget::Alias(fold_h),
                            vec![shifted, prev_arena],
                            rm.arena_list_ty.clone(),
                        );
                        let len_m = rb_inner.emit(InstOp::ListLen(merged.clone()), Type::I64);
                        let root_j = rb_inner.emit_call(
                            RawCallTarget::Alias("__fp.ssub".to_owned()),
                            vec![len_m, Operand::I64(1)],
                            Type::I64,
                        );
                        cur_arena = Some(merged);
                        root_j
                    }
                }
            };
            // Without a reference to itself the variant would take one tuple, so this takes one as well.
            let fields = match shape {
                RecVariantShape::Tuple { fields } => fields.as_slice(),
                _ => &[],
            };
            let seen = seen_fields(fields, &rm.arena_list_ty);
            let one = !seen.is_empty()
                && arg_ops.len() == 1
                && self.operand_type(&arg_ops[0]).canonicalize()
                    == Type::Tuple(seen.clone()).canonicalize();
            let whole = one && !fields.iter().any(|(is_rec, _)| *is_rec);
            if one && !whole {
                let all = arg_ops.remove(0);
                for (fi, ty) in seen.into_iter().enumerate() {
                    arg_ops.push(self.emit(InstOp::Proj(fi as u32, all.clone()), ty));
                }
            }
            let slot_payload = match shape {
                _ if whole => arg_ops.remove(0),
                RecVariantShape::Unit => {
                    if !arg_ops.is_empty() {
                        return Err(syntax_err(
                            sp,
                            format!("variant '{vname}' takes 0 arguments, got {}", arg_ops.len()),
                        ));
                    }
                    Operand::Unit
                }
                RecVariantShape::Single { is_rec, .. } => {
                    if arg_ops.len() != 1 {
                        return Err(syntax_err(
                            sp,
                            format!("variant '{vname}' takes 1 argument, got {}", arg_ops.len()),
                        ));
                    }
                    let op = arg_ops.into_iter().next().unwrap();
                    if *is_rec {
                        push_rec_child(self, op)
                    } else {
                        op
                    }
                }
                RecVariantShape::Tuple { fields } => {
                    if arg_ops.len() != fields.len() {
                        return Err(syntax_err(
                            sp,
                            format!(
                                "variant '{vname}' takes {} arguments, got {}",
                                fields.len(),
                                arg_ops.len()
                            ),
                        ));
                    }
                    let mut f_ops = Vec::with_capacity(fields.len());
                    let mut f_tys = Vec::with_capacity(fields.len());
                    for (op, (is_rec, fty)) in arg_ops.into_iter().zip(fields.iter()) {
                        let slot_op = if *is_rec {
                            push_rec_child(self, op)
                        } else {
                            op
                        };
                        f_ops.push(slot_op);
                        f_tys.push(fty.clone());
                    }
                    self.emit(InstOp::Tup(f_ops), Type::Tuple(f_tys))
                }
            };
            let inj = self.emit(
                InstOp::Inj(v_idx as u32, rm.slot_sum_ty.clone(), slot_payload),
                rm.slot_sum_ty.clone(),
            );
            return Ok(match cur_arena {
                Some(ar) => self.emit(InstOp::ListPush(ar, inj), rm.arena_list_ty),
                None => self.emit(InstOp::ListOf(rm.slot_sum_ty, vec![inj]), rm.arena_list_ty),
            });
        }

        let (targs, val_forms) = if let Some(Form::Bracket(tforms, _)) = rest.first() {
            let mut parsed = Vec::with_capacity(tforms.len());
            for tf in tforms {
                parsed.push(parse_ctype(tf)?.subst(&self.mb.tparams));
            }
            (parsed, &rest[1..])
        } else {
            (vec![], rest)
        };
        let known = self.known_instance(&adt_name, &targs, sp)?;
        let payload_op = if val_forms.is_empty() {
            Operand::Unit
        } else if val_forms.len() == 1 {
            self.lower_expr(&val_forms[0], locals)?
        } else {
            self.lower_tuple(val_forms, locals)?
        };
        let sum_ty = match known {
            Some(ty) => ty,
            None => self.infer_instance(vname, &self.operand_type(&payload_op), sp)?,
        };
        Ok(self.emit_noted(
            InstOp::Inj(v_idx as u32, sum_ty.clone(), payload_op),
            sum_ty,
            Some(CType::App(adt_name, vec![])),
        ))
    }

    /// The type that a variant of `adt` builds. For a generic one without types in the source it is the return type,
    /// if that is an instance. Otherwise only the payload can tell.
    fn known_instance(
        &self,
        adt: &str,
        targs: &[CType],
        sp: Span,
    ) -> Result<Option<Type>, Diagnostic> {
        let tenv = &self.mb.tenv;
        let open = |a: &&AdtDef| targs.is_empty() && !a.tparams.is_empty();
        if let Some(def) = tenv.adts.get(adt).filter(open) {
            let ret = self.result_type();
            let own = matches!(&ret, Type::Sum(variants) if tenv.is_instance(def, variants));
            return Ok(own.then_some(ret));
        }
        let (_, _, ty) = tenv.resolve_adt_instance(adt, targs, sp)?;
        Ok(Some(ty))
    }

    fn infer_instance(&self, ctor: &str, payload: &Type, sp: Span) -> Result<Type, Diagnostic> {
        let tenv = &self.mb.tenv;
        let (name, index) = &tenv.ctors[ctor];
        let def = &tenv.adts[name];
        let params: BTreeSet<String> = def.tparams.iter().cloned().collect();
        let mut bound = BTreeMap::new();
        let (_, field) = &def.variants[*index];
        unify_ctype_with_concrete(field, &payload.canonicalize(), &params, tenv, &mut bound);
        let mut targs = Vec::with_capacity(def.tparams.len());
        for tp in &def.tparams {
            let ty = bound.get(tp).ok_or_else(|| {
                syntax_err(
                    sp,
                    format!("could not infer type parameter '{tp}' of '{name}'; pass explicit '({ctor} [T ...])'"),
                )
            })?;
            targs.push(concrete_type_to_ctype(ty, CType::unclear_sum));
        }
        let (_, _, ty) = tenv.resolve_adt_instance(name, &targs, sp)?;
        Ok(ty)
    }

    /// What a function gives, as the source writes it. A compiled module has no names for its types: there every sum is plain.
    fn written_result(&self, name: &str) -> Option<CType> {
        if self.mb.tenv.adts.is_empty() {
            return None;
        }
        if let Some((_, ret)) = self.mb.written.get(name) {
            return ret.clone().told();
        }
        let sig = self.mb.sigs.get(name).filter(|_| !name.starts_with("__"))?;
        Some(concrete_type_to_ctype(&sig.ret, CType::Sum))
    }

    /// The type of a value as the source writes it, if it does. Only that tells a declared type from a plain sum of the same
    /// structure. A sum without parts stands for what an operator gives.
    fn written_type(&self, value: &Operand) -> Option<CType> {
        if self.mb.tenv.adts.is_empty() {
            return None;
        }
        let own = self.self_name.and_then(|name| self.mb.written.get(name));
        let ty = match value {
            Operand::Param(i) => own?.0.get(*i as usize).cloned(),
            Operand::Ret => {
                let author = self.author.as_ref().map(|a| self.mb.written.get(&a.name));
                author.unwrap_or(own).map(|(_, ret)| ret.clone())
            }
            Operand::Reg(r) if self.noted.contains_key(r) => self.noted.get(r).cloned(),
            Operand::Reg(r) => {
                let mut insts = self.blocks.iter().rev().flat_map(|b| b.insts.iter().rev());
                match &insts.find(|inst| inst.dst == *r)?.op {
                    RawInstOp::Call(RawCallTarget::SelfNode, _) => own.map(|(_, ret)| ret.clone()),
                    RawInstOp::Call(RawCallTarget::Alias(name), _) => self.written_result(name),
                    RawInstOp::Resolved(InstOp::Copy(of)) => self.written_type(of),
                    RawInstOp::Resolved(InstOp::Proj(k, of)) => {
                        self.written_parts(of).get(*k as usize).cloned()
                    }
                    RawInstOp::Resolved(InstOp::ListGet(of, _) | InstOp::MapGet(of, _)) => {
                        let item = self.written_parts(of).pop().unwrap_or(CType::nameless());
                        Some(CType::Sum(vec![CType::Unit, item]))
                    }
                    RawInstOp::Resolved(InstOp::ListSet(of, ..)) => {
                        let list = self.written_type(of).unwrap_or(CType::nameless());
                        Some(CType::Sum(vec![CType::Unit, list]))
                    }
                    RawInstOp::Resolved(op) => gives_sum(op).then(|| CType::Sum(vec![])),
                    RawInstOp::Call(..) => None,
                }
            }
            _ => None,
        };
        ty.and_then(CType::told)
    }

    /// The types that the source writes for the fields of a tuple, for what the variants of a sum carry, or for the items of a
    /// list or map. None if it doesn't tell.
    fn written_parts(&self, value: &Operand) -> Vec<CType> {
        let tenv = &self.mb.tenv;
        let carried = |name: &str, args: &[CType]| {
            let Some(adt) = tenv.adts.get(name) else {
                return vec![];
            };
            let mut args = args.iter().cloned();
            let mut arg = |tp: &String| (tp.clone(), args.next().unwrap_or(CType::nameless()));
            let sub = adt.tparams.iter().map(&mut arg).collect();
            adt.variants.iter().map(|(_, ty)| ty.subst(&sub)).collect()
        };
        match self.written_type(value).map(|ty| tenv.unfolded(&ty)) {
            Some(CType::Tuple(parts) | CType::Sum(parts)) => parts,
            Some(CType::List(item) | CType::Map(_, item)) => vec![*item],
            Some(CType::Name(name)) => carried(&name, &[]),
            Some(CType::App(name, args)) => carried(&name, &args),
            _ => vec![],
        }
    }

    /// The written type of a value that comes from one of two places. Where they differ, or one of them doesn't tell, it has no
    /// name.
    fn merged(&self, one: &CType, two: &CType) -> CType {
        if one == two {
            return one.clone();
        }
        let all = |xs: &[CType], ys: &[CType]| -> Vec<CType> {
            xs.iter().zip(ys).map(|(x, y)| self.merged(x, y)).collect()
        };
        let tenv = &self.mb.tenv;
        let named = |ty: CType| match ty {
            CType::Name(name) => (name, vec![]),
            CType::App(name, args) => (name, args),
            _ => (String::new(), vec![]),
        };
        match (tenv.unfolded(one), tenv.unfolded(two)) {
            (CType::Tuple(xs), CType::Tuple(ys)) => CType::Tuple(all(&xs, &ys)),
            (CType::Sum(xs), CType::Sum(ys)) if xs.len() == ys.len() => CType::Sum(all(&xs, &ys)),
            (CType::Sum(_), CType::Sum(_)) => CType::Sum(vec![]),
            (CType::List(x), CType::List(y)) => CType::list_of(self.merged(&x, &y)),
            (CType::Map(k, x), CType::Map(_, y)) => CType::Map(k, Box::new(self.merged(&x, &y))),
            (one, two) => {
                let ((name, xs), (other, ys)) = (named(one), named(two));
                if name.is_empty() || name != other {
                    CType::nameless()
                } else if xs.len() == ys.len() {
                    CType::App(name, all(&xs, &ys))
                } else {
                    CType::App(name, if xs.len() > ys.len() { xs } else { ys })
                }
            }
        }
    }

    /// The written type of a value of type `ty` that comes from one of these.
    fn agreed<'v>(
        &self,
        ty: &Type,
        values: impl IntoIterator<Item = &'v Operand>,
    ) -> Option<CType> {
        if !matches!(
            ty,
            Type::Sum(_) | Type::Tuple(_) | Type::List(_) | Type::Map(..)
        ) {
            return None;
        }
        let mut types = values.into_iter().map(|value| self.written_type(value));
        let first = types.next()??;
        types.try_fold(first, |all, ty| self.merged(&all, &ty?).told())
    }

    /// Keeps the type that the source writes for a value whose instruction doesn't tell it.
    fn note(&mut self, value: Operand, written: Option<CType>) -> Operand {
        if let (Operand::Reg(r), Some(written)) = (&value, written) {
            self.noted.insert(*r, written);
        }
        value
    }

    fn emit_noted(&mut self, op: InstOp, ty: Type, written: Option<CType>) -> Operand {
        let value = self.emit(op, ty);
        self.note(value, written)
    }

    /// A type in the body of a function. A type parameter says nothing about the type that stands for it.
    fn parse_written(&self, form: &Form) -> Result<CType, Diagnostic> {
        let names = self.mb.tparams.keys();
        let sub = names.map(|tp| (tp.clone(), CType::nameless())).collect();
        Ok(parse_ctype(form)?.subst(&sub))
    }

    /// Whether a value of this type can be a plain sum: the source writes such a type, a function of another module gives one, or
    /// an operator in this function.
    fn may_be_plain(&self, ty: &Type) -> bool {
        // The arms of a `cata` stand in a function of their own, and `txn_reason` puts its answer together.
        let reason = [Type::Unit, Type::Unit, Type::I64];
        if self.author.is_some() || matches!(ty, Type::Sum(variants) if *variants == reason) {
            return true;
        }
        let foreign = |(name, sig): (&String, &FnSig)| {
            let own = name.starts_with("__") || self.mb.written.contains_key(name);
            !own && holds(&sig.ret.canonicalize(), ty)
        };
        // What an operator takes out of a list or map was there before.
        let given = |inst: &RawInst| {
            let gives = self.operand_type(&Operand::Reg(inst.dst)).canonicalize();
            matches!(&inst.op, RawInstOp::Resolved(op) if gives_sum(op)) && gives == *ty
        };
        let mut insts = self.blocks.iter().flat_map(|b| &b.insts);
        self.mb.tenv.plain_sums.borrow().contains(ty)
            || insts.any(given)
            || self.mb.sigs.iter().any(foreign)
    }

    /// `?`, `ok`, `err`, `some` and `none` go by the order of two variants. A declared type can have its success first.
    fn check_outcomes(
        &self,
        word: &str,
        written: Option<CType>,
        ty: &Type,
        span: Span,
    ) -> Result<(), Diagnostic> {
        let Type::Sum(variants) = ty else {
            return Ok(());
        };
        let declared = self.mb.tenv.declared_types(variants);
        match self.arms_for(written, ty, &declared) {
            (Arms::Named, meant) if meant.iter().all(|adt| is_upside_down(adt, word)) => {
                Err(upside_down(word, meant[0], span))
            }
            _ => Ok(()),
        }
    }

    /// `ok`, `err`, `some` or `none` as a value of the type that the source gives, or else of the return type.
    fn lower_outcome(
        &mut self,
        word: &str,
        given: Option<&Form>,
        ty: Type,
        value: Operand,
        span: Span,
    ) -> Result<Operand, Diagnostic> {
        let written = match given {
            Some(form) => Some(self.parse_written(form)?),
            None => self.written_type(&Operand::Ret),
        };
        self.check_outcomes(word, written.clone(), &ty, span)?;
        let variant = u32::from(matches!(word, "ok" | "some"));
        Ok(self.emit_noted(InstOp::Inj(variant, ty.clone(), value), ty, written))
    }

    /// How the arms for a value of the sum `ty` can be meant, and which of the declared types the source can mean.
    /// `written` is its type in the source, if that is known.
    fn arms_for<'t>(
        &'t self,
        written: Option<CType>,
        ty: &Type,
        declared: &[&'t AdtDef],
    ) -> (Arms, Vec<&'t AdtDef>) {
        let tenv = &self.mb.tenv;
        let mut flat = declared.to_vec();
        flat.retain(|adt| !tenv.rec_adts.contains_key(&adt.name));
        if flat.is_empty() {
            return (Arms::Placed, flat);
        }
        match written.map(|written| tenv.unfolded(&written)) {
            Some(CType::Sum(_)) => return (Arms::Placed, flat),
            Some(CType::Name(name) | CType::App(name, _)) => {
                if let Some(own) = flat.iter().find(|adt| adt.name == name) {
                    return (Arms::Named, vec![own]);
                }
            }
            _ => {}
        }
        let arms = if self.may_be_plain(ty) {
            Arms::Either
        } else {
            Arms::Named
        };
        (arms, flat)
    }

    /// The arms of a `match` or `cata`, one for each variant and in their order. An arm that names its variant may
    /// stand anywhere. The others stand for the variant at their position, a single one for the variant that is left.
    /// If the type is declared, there may be several of these only if they say the same.
    fn order_arms<'f>(
        &self,
        arms: &'f [Form],
        mut with: Patterns,
    ) -> Result<Vec<(Vec<String>, &'f Form)>, Diagnostic> {
        with.taken = vec![false; with.variants.len()];
        let named: Vec<usize> = arms.iter().filter_map(|arm| with.taken_by(arm)).collect();
        for variant in named {
            with.taken[variant] = true;
        }
        let head = with.head;
        let mut ordered: Vec<Option<(Vec<String>, &Form)>> = vec![None; with.variants.len()];
        let mut loose: Vec<PatternArm> = Vec::new();
        for (position, whole) in arms.iter().enumerate() {
            let Form::Paren(parts, span) = whole else {
                return Err(syntax_err(
                    whole.span(),
                    format!("'{head}' arm must be '(pattern body)'"),
                ));
            };
            let [pattern, body] = parts.as_slice() else {
                return Err(syntax_err(
                    *span,
                    format!("'{head}' arm must have 2 items '(pattern body)'"),
                ));
            };
            let mut arm = PatternArm {
                position,
                whole,
                pattern,
                body,
                names: vec![],
            };
            match self.parse_match_pattern(&mut arm, &with)? {
                None => loose.push(arm),
                Some(variant) if ordered[variant].is_some() => {
                    return Err(with.twice(variant, arm.head(), *span));
                }
                Some(variant) => ordered[variant] = Some((arm.names, body)),
            }
        }
        let same = loose
            .windows(2)
            .all(|two| two[0].whole.is_like(two[1].whole));
        let single = loose.len() == 1;
        for arm in loose {
            let left = ordered.iter().position(Option::is_none);
            let variant = left.filter(|_| single).unwrap_or(arm.position);
            let free: Vec<bool> = ordered.iter().map(Option::is_none).collect();
            if !same && with.arms == Arms::Named || !free[variant] {
                return Err(with.unnamed(&arm, &free));
            }
            with.check_loose(&arm, variant, same, &free)?;
            ordered[variant] = Some((arm.names, arm.body));
        }
        Ok(ordered.into_iter().flatten().collect())
    }

    /// The variant that a pattern names, if it names one. The names that it binds go into the arm.
    fn parse_match_pattern(
        &self,
        arm: &mut PatternArm,
        with: &Patterns,
    ) -> Result<Option<usize>, Diagnostic> {
        let span = arm.pattern.span();
        let (head, rest) = match arm.pattern {
            Form::Sym(s, _) => (s, &[][..]),
            Form::Paren(items, _) => match items.split_first() {
                None => return Ok(None),
                Some((Form::Sym(s, _), rest)) => (s, rest),
                Some(_) => return Err(syntax_err(span, "invalid match arm pattern")),
            },
            _ => return Err(syntax_err(span, "invalid match arm pattern")),
        };
        let tenv = &self.mb.tenv;
        let mut binders = Vec::with_capacity(1 + rest.len());
        for b in rest {
            let Some(name) = b.as_sym() else {
                return Err(syntax_err(b.span(), "pattern binder must be a symbol"));
            };
            if name == "none" || tenv.is_variant(name) {
                return Err(coded_err(
                    "E_MATCH_CTOR",
                    b.span(),
                    format!("'{name}' inside a pattern would be a new name, not the variant: patterns don't nest"),
                ));
            }
            check_binder(name, b.span())?;
            check_twice(&binders, name, b.span())?;
            binders.push(name.to_owned());
        }
        if let Some(variant) = named_variant(head, span, &with.declared)? {
            if with.is_foreign(head, variant) {
                return Err(with.unknown_variant(head, arm, &with.meant));
            }
            arm.names = binders;
            return Ok(Some(variant));
        }
        if let Some(variant) = with.words.variant(head) {
            if with.arms == Arms::Named && with.meant.iter().all(|adt| is_upside_down(adt, head)) {
                return Err(upside_down(head, with.meant[0], span));
            }
            // `ok` alone names the variant and its payload.
            if rest.is_empty() && head != "none" && head != "None" {
                binders.push(head.clone());
            }
            arm.names = binders;
            return Ok(Some(variant));
        }
        arm.names.push(head.clone());
        arm.names.extend_from_slice(&binders);
        with.check_spelling(head, arm)?;
        if head.starts_with(|c: char| c.is_ascii_uppercase())
            || VariantWords::ALL.contains(&head.as_str())
            || head.contains("::")
            || tenv.is_variant(head)
        {
            return Err(with.no_name(head, arm));
        }
        check_binder(head, span)?;
        check_twice(&binders, head, span)?;
        Ok(None)
    }

    /// Emits DBM-provable 64-bit saturating addition `sadd(a, b)` across all `[-2^63, 2^63-1]^2`.
    fn emit_saturating_add(&mut self, a: Operand, b: Operand) -> Operand {
        let entry_b = self.cur_block;
        let b_pos_cond = self.emit(InstOp::Gt(b.clone(), Operand::I64(0)), Type::Bool);

        let pos_b = self.alloc_block(vec![]);
        let nonpos_b = self.alloc_block(vec![]);
        let pos_ovf_b = self.alloc_block(vec![]);
        let pos_ok_b = self.alloc_block(vec![]);
        let neg_b = self.alloc_block(vec![]);
        let zero_b = self.alloc_block(vec![]);
        let neg_ovf_b = self.alloc_block(vec![]);
        let neg_ok_b = self.alloc_block(vec![]);
        let join_b = self.alloc_block(vec![Type::I64]);

        self.blocks[entry_b].term = Terminator::Br {
            cond: b_pos_cond,
            then_target: BranchTarget {
                block: pos_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: nonpos_b as u32,
                args: vec![],
            },
        };

        // Branch `b > 0`: `MAX - b` is in `[0, MAX - 1]`, never traps!
        self.cur_block = pos_b;
        let lim_hi = self.emit(InstOp::Sub(Operand::I64(i64::MAX), b.clone()), Type::I64);
        let hi_ovf = self.emit(InstOp::Gt(a.clone(), lim_hi), Type::Bool);
        self.blocks[pos_b].term = Terminator::Br {
            cond: hi_ovf,
            then_target: BranchTarget {
                block: pos_ovf_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: pos_ok_b as u32,
                args: vec![],
            },
        };
        self.blocks[pos_ovf_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![Operand::I64(i64::MAX)],
        });
        self.cur_block = pos_ok_b;
        let sum_pos = self.emit(InstOp::WAdd(a.clone(), b.clone()), Type::I64);
        self.blocks[pos_ok_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![sum_pos],
        });

        // Branch `b <= 0`: split `b < 0` vs `b == 0`
        self.cur_block = nonpos_b;
        let b_neg_cond = self.emit(InstOp::Lt(b.clone(), Operand::I64(0)), Type::Bool);
        self.blocks[nonpos_b].term = Terminator::Br {
            cond: b_neg_cond,
            then_target: BranchTarget {
                block: neg_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: zero_b as u32,
                args: vec![],
            },
        };
        self.blocks[zero_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![a.clone()],
        });

        // Branch `b < 0`: `MIN - b` is in `[0, -1]`..`[0, MAX]`, `la - hb = MIN - (-1) = MIN + 1 >= MIN`, never traps!
        self.cur_block = neg_b;
        let lim_lo = self.emit(InstOp::Sub(Operand::I64(i64::MIN), b.clone()), Type::I64);
        let lo_ovf = self.emit(InstOp::Lt(a.clone(), lim_lo), Type::Bool);
        self.blocks[neg_b].term = Terminator::Br {
            cond: lo_ovf,
            then_target: BranchTarget {
                block: neg_ovf_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: neg_ok_b as u32,
                args: vec![],
            },
        };
        self.blocks[neg_ovf_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![Operand::I64(i64::MIN)],
        });
        self.cur_block = neg_ok_b;
        let sum_neg = self.emit(InstOp::WAdd(a, b), Type::I64);
        self.blocks[neg_ok_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![sum_neg],
        });

        self.cur_block = join_b;
        self.emit(InstOp::Copy(Operand::BlockParam(0)), Type::I64)
    }

    /// Emits DBM-provable 64-bit saturating subtraction `ssub(a, b)` across all `[-2^63, 2^63-1]^2`.
    fn emit_saturating_sub(&mut self, a: Operand, b: Operand) -> Operand {
        let entry_b = self.cur_block;
        let b_neg_cond = self.emit(InstOp::Lt(b.clone(), Operand::I64(0)), Type::Bool);

        let neg_b = self.alloc_block(vec![]);
        let nonneg_b = self.alloc_block(vec![]);
        let neg_ovf_b = self.alloc_block(vec![]);
        let neg_ok_b = self.alloc_block(vec![]);
        let pos_b = self.alloc_block(vec![]);
        let zero_b = self.alloc_block(vec![]);
        let pos_ovf_b = self.alloc_block(vec![]);
        let pos_ok_b = self.alloc_block(vec![]);
        let join_b = self.alloc_block(vec![Type::I64]);

        self.blocks[entry_b].term = Terminator::Br {
            cond: b_neg_cond,
            then_target: BranchTarget {
                block: neg_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: nonneg_b as u32,
                args: vec![],
            },
        };

        // `b < 0`: `MAX + b` has `b in [MIN, -1]`, `MAX + MIN = -1 >= MIN`, never traps!
        self.cur_block = neg_b;
        let lim_hi = self.emit(InstOp::Add(Operand::I64(i64::MAX), b.clone()), Type::I64);
        let hi_ovf = self.emit(InstOp::Gt(a.clone(), lim_hi), Type::Bool);
        self.blocks[neg_b].term = Terminator::Br {
            cond: hi_ovf,
            then_target: BranchTarget {
                block: neg_ovf_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: neg_ok_b as u32,
                args: vec![],
            },
        };
        self.blocks[neg_ovf_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![Operand::I64(i64::MAX)],
        });
        self.cur_block = neg_ok_b;
        let diff_neg = self.emit(InstOp::WSub(a.clone(), b.clone()), Type::I64);
        self.blocks[neg_ok_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![diff_neg],
        });

        // `b >= 0`: split `b > 0` vs `b == 0`
        self.cur_block = nonneg_b;
        let b_pos_cond = self.emit(InstOp::Gt(b.clone(), Operand::I64(0)), Type::Bool);
        self.blocks[nonneg_b].term = Terminator::Br {
            cond: b_pos_cond,
            then_target: BranchTarget {
                block: pos_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: zero_b as u32,
                args: vec![],
            },
        };
        self.blocks[zero_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![a.clone()],
        });

        // `b > 0`: `MIN + b` has `b in [1, MAX]`, `MIN + MAX = -1 <= MAX`, never traps!
        self.cur_block = pos_b;
        let lim_lo = self.emit(InstOp::Add(Operand::I64(i64::MIN), b.clone()), Type::I64);
        let lo_ovf = self.emit(InstOp::Lt(a.clone(), lim_lo), Type::Bool);
        self.blocks[pos_b].term = Terminator::Br {
            cond: lo_ovf,
            then_target: BranchTarget {
                block: pos_ovf_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: pos_ok_b as u32,
                args: vec![],
            },
        };
        self.blocks[pos_ovf_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![Operand::I64(i64::MIN)],
        });
        self.cur_block = pos_ok_b;
        let diff_pos = self.emit(InstOp::WSub(a, b), Type::I64);
        self.blocks[pos_ok_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![diff_pos],
        });

        self.cur_block = join_b;
        self.emit(InstOp::Copy(Operand::BlockParam(0)), Type::I64)
    }

    /// Emits DBM-provable 64-bit saturating multiplication `smul(a, b)` across all `[-2^63, 2^63-1]^2`
    /// using strictly convex `< 0` and `> 0` interval partitions.
    fn emit_saturating_mul(&mut self, a: Operand, b: Operand) -> Operand {
        let entry_b = self.cur_block;
        let a_gt0 = self.emit(InstOp::Gt(a.clone(), Operand::I64(0)), Type::Bool);

        let apos_b = self.alloc_block(vec![]);
        let anonpos_b = self.alloc_block(vec![]);
        let aneg_b = self.alloc_block(vec![]);
        let zero_b = self.alloc_block(vec![]);
        let pp_b = self.alloc_block(vec![]);
        let ap_bnonpos_b = self.alloc_block(vec![]);
        let pn_b = self.alloc_block(vec![]);
        let pn_m1_b = self.alloc_block(vec![]);
        let pn_lt_m1_b = self.alloc_block(vec![]);
        let np_b = self.alloc_block(vec![]);
        let an_bnonpos_b = self.alloc_block(vec![]);
        let nn_b = self.alloc_block(vec![]);
        let nn_min_b = self.alloc_block(vec![]);
        let nn_safe_b = self.alloc_block(vec![]);
        let join_b = self.alloc_block(vec![Type::I64]);

        self.blocks[entry_b].term = Terminator::Br {
            cond: a_gt0,
            then_target: BranchTarget {
                block: apos_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: anonpos_b as u32,
                args: vec![],
            },
        };

        // `a <= 0`: split `a < 0` (`a <= -1`) vs `a == 0`
        self.cur_block = anonpos_b;
        let a_lt0 = self.emit(InstOp::Lt(a.clone(), Operand::I64(0)), Type::Bool);
        self.blocks[anonpos_b].term = Terminator::Br {
            cond: a_lt0,
            then_target: BranchTarget {
                block: aneg_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: zero_b as u32,
                args: vec![],
            },
        };
        self.blocks[zero_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![Operand::I64(0)],
        });

        // `a >= 1`: split `b > 0` (`b >= 1`), `b < 0` (`b <= -1`), `b == 0`
        self.cur_block = apos_b;
        let b_gt0_1 = self.emit(InstOp::Gt(b.clone(), Operand::I64(0)), Type::Bool);
        self.blocks[apos_b].term = Terminator::Br {
            cond: b_gt0_1,
            then_target: BranchTarget {
                block: pp_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: ap_bnonpos_b as u32,
                args: vec![],
            },
        };
        self.cur_block = ap_bnonpos_b;
        let b_lt0_1 = self.emit(InstOp::Lt(b.clone(), Operand::I64(0)), Type::Bool);
        self.blocks[ap_bnonpos_b].term = Terminator::Br {
            cond: b_lt0_1,
            then_target: BranchTarget {
                block: pn_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: zero_b as u32,
                args: vec![],
            },
        };

        // `a >= 1, b >= 1`
        self.cur_block = pp_b;
        let lim_pp = self.emit(InstOp::Div(Operand::I64(i64::MAX), b.clone()), Type::I64);
        let ovf_pp = self.emit(InstOp::Gt(a.clone(), lim_pp), Type::Bool);
        let prod_pp = self.emit(InstOp::WMul(a.clone(), b.clone()), Type::I64);
        let res_pp = self.emit(
            InstOp::Sel(ovf_pp, Operand::I64(i64::MAX), prod_pp),
            Type::I64,
        );
        self.blocks[pp_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![res_pp],
        });

        // `a >= 1, b <= -1`: split `b < -1` (`b <= -2`) vs `b == -1`
        self.cur_block = pn_b;
        let b_lt_m1 = self.emit(InstOp::Lt(b.clone(), Operand::I64(-1)), Type::Bool);
        self.blocks[pn_b].term = Terminator::Br {
            cond: b_lt_m1,
            then_target: BranchTarget {
                block: pn_lt_m1_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: pn_m1_b as u32,
                args: vec![],
            },
        };
        self.cur_block = pn_m1_b;
        let neg_a = self.emit(InstOp::Sub(Operand::I64(0), a.clone()), Type::I64);
        self.blocks[pn_m1_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![neg_a],
        });
        self.cur_block = pn_lt_m1_b;
        let lim_pn = self.emit(InstOp::Div(Operand::I64(i64::MIN), b.clone()), Type::I64);
        let ovf_pn = self.emit(InstOp::Gt(a.clone(), lim_pn), Type::Bool);
        let prod_pn = self.emit(InstOp::WMul(a.clone(), b.clone()), Type::I64);
        let res_pn = self.emit(
            InstOp::Sel(ovf_pn, Operand::I64(i64::MIN), prod_pn),
            Type::I64,
        );
        self.blocks[pn_lt_m1_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![res_pn],
        });

        // `a <= -1`: split `b > 0` (`b >= 1`), `b < 0` (`b <= -1`), `b == 0`
        self.cur_block = aneg_b;
        let b_gt0_2 = self.emit(InstOp::Gt(b.clone(), Operand::I64(0)), Type::Bool);
        self.blocks[aneg_b].term = Terminator::Br {
            cond: b_gt0_2,
            then_target: BranchTarget {
                block: np_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: an_bnonpos_b as u32,
                args: vec![],
            },
        };
        self.cur_block = an_bnonpos_b;
        let b_lt0_2 = self.emit(InstOp::Lt(b.clone(), Operand::I64(0)), Type::Bool);
        self.blocks[an_bnonpos_b].term = Terminator::Br {
            cond: b_lt0_2,
            then_target: BranchTarget {
                block: nn_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: zero_b as u32,
                args: vec![],
            },
        };

        // `a <= -1, b >= 1`
        self.cur_block = np_b;
        let lim_np = self.emit(InstOp::Div(Operand::I64(i64::MIN), b.clone()), Type::I64);
        let ovf_np = self.emit(InstOp::Lt(a.clone(), lim_np), Type::Bool);
        let prod_np = self.emit(InstOp::WMul(a.clone(), b.clone()), Type::I64);
        let res_np = self.emit(
            InstOp::Sel(ovf_np, Operand::I64(i64::MIN), prod_np),
            Type::I64,
        );
        self.blocks[np_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![res_np],
        });

        // `a <= -1, b <= -1`: guard `a > MIN && b > MIN` so `a, b in [MIN + 1, -1]` => `na, nb in [1, MAX]`!
        self.cur_block = nn_b;
        let a_gt_min = self.emit(InstOp::Gt(a.clone(), Operand::I64(i64::MIN)), Type::Bool);
        let b_gt_min = self.emit(InstOp::Gt(b.clone(), Operand::I64(i64::MIN)), Type::Bool);
        let both_above_min = self.emit(InstOp::And(a_gt_min, b_gt_min), Type::Bool);
        self.blocks[nn_b].term = Terminator::Br {
            cond: both_above_min,
            then_target: BranchTarget {
                block: nn_safe_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: nn_min_b as u32,
                args: vec![],
            },
        };
        self.blocks[nn_min_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![Operand::I64(i64::MAX)],
        });
        self.cur_block = nn_safe_b;
        let na = self.emit(InstOp::Sub(Operand::I64(0), a.clone()), Type::I64);
        let nb = self.emit(InstOp::Sub(Operand::I64(0), b.clone()), Type::I64);
        let lim_nn = self.emit(InstOp::Div(Operand::I64(i64::MAX), nb), Type::I64);
        let ovf_nn = self.emit(InstOp::Gt(na, lim_nn), Type::Bool);
        let prod_nn = self.emit(InstOp::WMul(a, b), Type::I64);
        let res_nn = self.emit(
            InstOp::Sel(ovf_nn, Operand::I64(i64::MAX), prod_nn),
            Type::I64,
        );
        self.blocks[nn_safe_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![res_nn],
        });

        self.cur_block = join_b;
        self.emit(InstOp::Copy(Operand::BlockParam(0)), Type::I64)
    }

    /// Emits DBM-provable total division/modulo `sdiv_or(a, b, fb)` / `smod_or(a, b, fb)`
    /// using strictly convex interval partitions (`b > 0`, `b < -1`, `b == 0`, `b == -1 && a > MIN`).
    fn emit_safe_div_mod(&mut self, a: Operand, b: Operand, fb: Operand, is_mod: bool) -> Operand {
        let entry_b = self.cur_block;
        let b_gt0 = self.emit(InstOp::Gt(b.clone(), Operand::I64(0)), Type::Bool);

        let pos_div_b = self.alloc_block(vec![]);
        let nonpos_b = self.alloc_block(vec![]);
        let neg_div_b = self.alloc_block(vec![]);
        let zero_or_m1_b = self.alloc_block(vec![]);
        let fb_b = self.alloc_block(vec![]);
        let m1_b = self.alloc_block(vec![]);
        let m1_ok_b = self.alloc_block(vec![]);
        let m1_min_b = self.alloc_block(vec![]);
        let join_b = self.alloc_block(vec![Type::I64]);

        self.blocks[entry_b].term = Terminator::Br {
            cond: b_gt0,
            then_target: BranchTarget {
                block: pos_div_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: nonpos_b as u32,
                args: vec![],
            },
        };

        // Branch 1: `b >= 1`
        self.cur_block = pos_div_b;
        let r_pos = self.emit(
            if is_mod {
                InstOp::Mod(a.clone(), b.clone())
            } else {
                InstOp::Div(a.clone(), b.clone())
            },
            Type::I64,
        );
        self.blocks[pos_div_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![r_pos],
        });

        // `b <= 0`: check `b < -1` (`b <= -2`)
        self.cur_block = nonpos_b;
        let b_lt_m1 = self.emit(InstOp::Lt(b.clone(), Operand::I64(-1)), Type::Bool);
        self.blocks[nonpos_b].term = Terminator::Br {
            cond: b_lt_m1,
            then_target: BranchTarget {
                block: neg_div_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: zero_or_m1_b as u32,
                args: vec![],
            },
        };

        // Branch 2: `b <= -2`
        self.cur_block = neg_div_b;
        let r_neg = self.emit(
            if is_mod {
                InstOp::Mod(a.clone(), b.clone())
            } else {
                InstOp::Div(a.clone(), b.clone())
            },
            Type::I64,
        );
        self.blocks[neg_div_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![r_neg],
        });

        // `b in {-1, 0}`: check `b == 0`
        self.cur_block = zero_or_m1_b;
        let b_zero = self.emit(InstOp::Eq(b, Operand::I64(0)), Type::Bool);
        self.blocks[zero_or_m1_b].term = Terminator::Br {
            cond: b_zero,
            then_target: BranchTarget {
                block: fb_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: m1_b as u32,
                args: vec![],
            },
        };
        self.blocks[fb_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![fb.clone()],
        });

        // Branch 4: `b == -1` -> guard `a > i64::MIN` via convex `>` inequality!
        self.cur_block = m1_b;
        let a_gt_min = self.emit(InstOp::Gt(a.clone(), Operand::I64(i64::MIN)), Type::Bool);
        self.blocks[m1_b].term = Terminator::Br {
            cond: a_gt_min,
            then_target: BranchTarget {
                block: m1_ok_b as u32,
                args: vec![],
            },
            else_target: BranchTarget {
                block: m1_min_b as u32,
                args: vec![],
            },
        };
        self.blocks[m1_min_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![fb],
        });
        self.cur_block = m1_ok_b;
        let res_m1 = if is_mod {
            Operand::I64(0)
        } else {
            self.emit(InstOp::Sub(Operand::I64(0), a), Type::I64)
        };
        self.blocks[m1_ok_b].term = Terminator::Jmp(BranchTarget {
            block: join_b as u32,
            args: vec![res_m1],
        });

        self.cur_block = join_b;
        self.emit(InstOp::Copy(Operand::BlockParam(0)), Type::I64)
    }

    // ========================================================================
    // Explicit Multi-Block `(cfg (b0 (p...) [loop] [inv=...] [dec=...] (%0 ...) (term ...)) ...)`
    // ========================================================================
    fn lower_explicit_cfg(&mut self, bforms: &[Form], sp: Span) -> Result<RawRegion, Diagnostic> {
        if bforms.is_empty() {
            return Err(syntax_err(sp, "'(cfg ...)' requires at least 1 block"));
        }
        let mut out_blocks = Vec::with_capacity(bforms.len());
        // The blocks with a measure, and where it stands.
        let mut measures = Vec::new();
        for (expected_idx, bf) in bforms.iter().enumerate() {
            let Form::Paren(items, bsp) = bf else {
                return Err(syntax_err(
                    bf.span(),
                    "CFG block must be '(bN (params...) ...)'",
                ));
            };
            if items.len() < 3 {
                return Err(syntax_err(
                    *bsp,
                    "CFG block requires '(bN (params...) ... terminator)'",
                ));
            }
            let Some(blabel) = items[0].as_sym() else {
                return Err(syntax_err(
                    items[0].span(),
                    "block label must be 'b0', 'b1', ...",
                ));
            };
            if parse_u32_lit(blabel.strip_prefix('b').unwrap_or(blabel))
                != Some(expected_idx as u32)
            {
                return Err(syntax_err(
                    items[0].span(),
                    format!("expected block label 'b{expected_idx}', got '{blabel}'"),
                ));
            }
            let Form::Paren(pforms, _) = &items[1] else {
                return Err(syntax_err(
                    items[1].span(),
                    "block parameter types must be '(ty0 ty1 ...)'",
                ));
            };
            let mut bparams = Vec::with_capacity(pforms.len());
            for pf in pforms {
                bparams.push(self.mb.named_type(pf)?);
            }
            let mut pos = 2usize;
            let mut is_loop = false;
            let mut inv = None;
            let mut dec = None;
            while pos + 1 < items.len() {
                let Some(attr) = items[pos].as_sym() else {
                    break;
                };
                let twice = (is_loop && attr == "loop")
                    || (inv.is_some() && attr.starts_with("inv="))
                    || (dec.is_some() && attr.starts_with("dec="));
                if twice {
                    let name = attr.split_inclusive('=').next().unwrap_or(attr);
                    return Err(syntax_err(
                        items[pos].span(),
                        format!("'{name}' stands twice in one block"),
                    ));
                }
                if attr == "loop" {
                    is_loop = true;
                    pos += 1;
                } else if let Some(rest) = attr.strip_prefix("inv=") {
                    inv = Some(parse_cfg_atom_operand(rest, items[pos].span())?);
                    pos += 1;
                } else if let Some(rest) = attr.strip_prefix("dec=") {
                    dec = Some((parse_cfg_atom_operand(rest, items[pos].span())?, pos));
                    pos += 1;
                } else {
                    break;
                }
            }
            let dec = dec.map(|(op, at)| {
                measures.push((expected_idx, items[at].span()));
                op
            });
            let mut insts = Vec::new();
            for inst_form in &items[pos..items.len() - 1] {
                insts.push(self.parse_cfg_inst(inst_form)?);
            }
            let term = self.parse_cfg_term(items.last().unwrap())?;
            out_blocks.push(RawBlock {
                params: bparams,
                is_loop,
                inv,
                dec,
                insts,
                term,
            });
        }
        let run = reached_from(&out_blocks, 0);
        for (n, form) in bforms.iter().enumerate() {
            let block = &out_blocks[n];
            let words = match (block.is_loop, block.dec.is_some()) {
                (true, true) => "'loop' and 'dec='",
                (true, false) => "'loop'",
                (false, true) => "'dec='",
                (false, false) => "",
            };
            // Nobody would miss a block that never runs, or a loop that is none.
            if n > 0 && !run.contains(&n) {
                let lost = format!("'b{n}' never runs: no jump leads to it from 'b0'");
                return Err(syntax_err(form.span(), lost));
            }
            if words.is_empty() {
                continue;
            }
            if !reached_from(&out_blocks, n).contains(&n) {
                let once = format!("no jump goes back to 'b{n}', so it runs at most once: jump back to it, or leave out {words}");
                return Err(syntax_err(form.span(), once));
            }
            // A measure is compared when a loop comes to its block again.
            if let Some((_, at)) = measures.iter().find(|(b, _)| *b == n && !block.is_loop) {
                let lost = "'dec=' needs 'loop' in the same block: without it nothing compares the measure";
                return Err(syntax_err(*at, lost));
            }
        }
        Ok(RawRegion { blocks: out_blocks })
    }

    fn parse_cfg_inst(&mut self, form: &Form) -> Result<RawInst, Diagnostic> {
        let Form::Paren(items, sp) = form else {
            return Err(syntax_err(
                form.span(),
                "CFG instruction requires '(%dst op ...)'",
            ));
        };
        if items.len() < 2 {
            return Err(syntax_err(*sp, "CFG instruction requires '(%dst op ...)'"));
        }
        let Some(dst_s) = items[0].as_sym() else {
            return Err(syntax_err(items[0].span(), "instruction dst must be '%N'"));
        };
        // Without the `%` it would be a number, and nobody would read what was meant to go into it.
        let Some(number) = dst_s.strip_prefix('%') else {
            return Err(syntax_err(
                items[0].span(),
                "CFG instruction requires '(%dst op ...)'",
            ));
        };
        let dst = parse_u32_lit(number)
            .ok_or_else(|| syntax_err(items[0].span(), format!("invalid register '{dst_s}'")))?;
        let Some(op_name) = items[1].as_sym() else {
            return Err(syntax_err(items[1].span(), "opcode must be a symbol"));
        };
        let args = &items[2..];
        let op = self.parse_cfg_raw_op(op_name, args, *sp)?;
        Ok(RawInst { dst, op })
    }

    fn parse_cfg_raw_op(
        &mut self,
        op_name: &str,
        args: &[Form],
        sp: Span,
    ) -> Result<RawInstOp, Diagnostic> {
        if let Some(want) = cfg_arity(op_name, args.len()).filter(|want| *want != args.len()) {
            return Err(syntax_err(
                sp,
                format!("'{op_name}' expects {want} argument(s), got {}", args.len()),
            ));
        }
        let op_arg = |i: usize| parse_cfg_form_operand(&args[i]);
        match op_name {
            "const_str" => match args.first() {
                Some(Form::Str(s, _)) => Ok(RawInstOp::Resolved(InstOp::ConstStr(s.clone()))),
                _ => Err(syntax_err(sp, "'const_str' expects a string literal")),
            },
            "const_bytes" => match args.first() {
                Some(Form::Bytes(b, _)) => Ok(RawInstOp::Resolved(InstOp::ConstBytes(b.clone()))),
                Some(Form::Str(hex, _)) => Ok(RawInstOp::Resolved(InstOp::ConstBytes(
                    bytes_literal(hex).map_err(|e| syntax_err(sp, e))?,
                ))),
                _ => Err(syntax_err(sp, "'const_bytes' expects b\"...\"")),
            },
            "copy" => Ok(RawInstOp::Resolved(InstOp::Copy(op_arg(0)?))),
            "+" | "add" => Ok(RawInstOp::Resolved(InstOp::Add(op_arg(0)?, op_arg(1)?))),
            "-" | "sub" if args.len() == 2 => {
                Ok(RawInstOp::Resolved(InstOp::Sub(op_arg(0)?, op_arg(1)?)))
            }
            "-" | "neg" if args.len() == 1 => Ok(RawInstOp::Resolved(InstOp::Neg(op_arg(0)?))),
            "*" | "mul" => Ok(RawInstOp::Resolved(InstOp::Mul(op_arg(0)?, op_arg(1)?))),
            "/" | "div" => Ok(RawInstOp::Resolved(InstOp::Div(op_arg(0)?, op_arg(1)?))),
            "%" | "mod" => Ok(RawInstOp::Resolved(InstOp::Mod(op_arg(0)?, op_arg(1)?))),
            "w+" | "wadd" => Ok(RawInstOp::Resolved(InstOp::WAdd(op_arg(0)?, op_arg(1)?))),
            "w-" | "wsub" => Ok(RawInstOp::Resolved(InstOp::WSub(op_arg(0)?, op_arg(1)?))),
            "w*" | "wmul" => Ok(RawInstOp::Resolved(InstOp::WMul(op_arg(0)?, op_arg(1)?))),
            "band" | "bit_and" => Ok(RawInstOp::Resolved(InstOp::BitAnd(op_arg(0)?, op_arg(1)?))),
            "bor" | "bit_or" => Ok(RawInstOp::Resolved(InstOp::BitOr(op_arg(0)?, op_arg(1)?))),
            "bxor" | "bit_xor" => Ok(RawInstOp::Resolved(InstOp::BitXor(op_arg(0)?, op_arg(1)?))),
            "<<" | "shl" => Ok(RawInstOp::Resolved(InstOp::Shl(op_arg(0)?, op_arg(1)?))),
            ">>" | "shr" => Ok(RawInstOp::Resolved(InstOp::Shr(op_arg(0)?, op_arg(1)?))),
            ">>>" | "ushr" => Ok(RawInstOp::Resolved(InstOp::UShr(op_arg(0)?, op_arg(1)?))),
            "==" | "eq" => Ok(RawInstOp::Resolved(InstOp::Eq(op_arg(0)?, op_arg(1)?))),
            "!=" | "ne" => Ok(RawInstOp::Resolved(InstOp::Ne(op_arg(0)?, op_arg(1)?))),
            "<" | "lt" => Ok(RawInstOp::Resolved(InstOp::Lt(op_arg(0)?, op_arg(1)?))),
            "<=" | "le" => Ok(RawInstOp::Resolved(InstOp::Le(op_arg(0)?, op_arg(1)?))),
            ">" | "gt" => Ok(RawInstOp::Resolved(InstOp::Gt(op_arg(0)?, op_arg(1)?))),
            ">=" | "ge" => Ok(RawInstOp::Resolved(InstOp::Ge(op_arg(0)?, op_arg(1)?))),
            "!" | "not" => Ok(RawInstOp::Resolved(InstOp::Not(op_arg(0)?))),
            "&" | "and" => Ok(RawInstOp::Resolved(InstOp::And(op_arg(0)?, op_arg(1)?))),
            "|" | "or" => Ok(RawInstOp::Resolved(InstOp::Or(op_arg(0)?, op_arg(1)?))),
            "sel" => Ok(RawInstOp::Resolved(InstOp::Sel(
                op_arg(0)?,
                op_arg(1)?,
                op_arg(2)?,
            ))),
            "tup" => {
                let mut ops = Vec::with_capacity(args.len());
                for a in args {
                    ops.push(parse_cfg_form_operand(a)?);
                }
                Ok(RawInstOp::Resolved(InstOp::Tup(ops)))
            }
            "proj" => {
                let idx = args
                    .first()
                    .and_then(Form::as_sym)
                    .and_then(parse_u32_lit)
                    .ok_or_else(|| syntax_err(sp, "'proj' expects u32 index"))?;
                Ok(RawInstOp::Resolved(InstOp::Proj(idx, op_arg(1)?)))
            }
            "inj" => {
                let idx = args
                    .first()
                    .and_then(Form::as_sym)
                    .and_then(parse_u32_lit)
                    .ok_or_else(|| syntax_err(sp, "'inj' expects u32 variant index"))?;
                let ty_f = &args[1];
                let sum_ty = self.mb.named_type(ty_f)?;
                Ok(RawInstOp::Resolved(InstOp::Inj(idx, sum_ty, op_arg(2)?)))
            }
            "list_new" => {
                let ty_f = &args[0];
                let ety = self.mb.named_type(ty_f)?;
                Ok(RawInstOp::Resolved(InstOp::ListNew(ety)))
            }
            "list" | "list_of" => {
                let ty_f = args
                    .first()
                    .ok_or_else(|| syntax_err(sp, "'list' requires element type"))?;
                let ety = self.mb.named_type(ty_f)?;
                let mut ops = Vec::with_capacity(args.len() - 1);
                for a in &args[1..] {
                    ops.push(parse_cfg_form_operand(a)?);
                }
                Ok(RawInstOp::Resolved(InstOp::ListOf(ety, ops)))
            }
            "list_len" => Ok(RawInstOp::Resolved(InstOp::ListLen(op_arg(0)?))),
            "list_push" => Ok(RawInstOp::Resolved(InstOp::ListPush(
                op_arg(0)?,
                op_arg(1)?,
            ))),
            "list_get" | "byte_at" => {
                let (from, at) = (op_arg(0)?, op_arg(1)?);
                let list = op_name == "list_get";
                self.check_position(
                    &at,
                    if list { "list_len" } else { "bytes_len" },
                    args[1].span(),
                )?;
                Ok(RawInstOp::Resolved(if list {
                    InstOp::ListGet(from, at)
                } else {
                    InstOp::ByteAt(from, at)
                }))
            }
            "list_set" => {
                let (list, at, value) = (op_arg(0)?, op_arg(1)?, op_arg(2)?);
                self.check_position(&at, "list_len", args[1].span())?;
                Ok(RawInstOp::Resolved(InstOp::ListSet(list, at, value)))
            }
            "map_new" => {
                let (kf, vf) = (&args[0], &args[1]);
                let kt = self.mb.named_type(kf)?;
                let vt = self.mb.named_type(vf)?;
                Ok(RawInstOp::Resolved(InstOp::MapNew(kt, vt)))
            }
            "map_len" => Ok(RawInstOp::Resolved(InstOp::MapLen(op_arg(0)?))),
            "map_get" => Ok(RawInstOp::Resolved(InstOp::MapGet(op_arg(0)?, op_arg(1)?))),
            "map_put" => Ok(RawInstOp::Resolved(InstOp::MapPut(
                op_arg(0)?,
                op_arg(1)?,
                op_arg(2)?,
            ))),
            "map_del" => Ok(RawInstOp::Resolved(InstOp::MapDel(op_arg(0)?, op_arg(1)?))),
            "map_keys" => Ok(RawInstOp::Resolved(InstOp::MapKeys(op_arg(0)?))),
            "str_len" => Ok(RawInstOp::Resolved(InstOp::StrLen(op_arg(0)?))),
            "bytes_len" => Ok(RawInstOp::Resolved(InstOp::BytesLen(op_arg(0)?))),
            "str_concat" => Ok(RawInstOp::Resolved(InstOp::StrConcat(
                op_arg(0)?,
                op_arg(1)?,
            ))),
            "bytes_concat" => Ok(RawInstOp::Resolved(InstOp::BytesConcat(
                op_arg(0)?,
                op_arg(1)?,
            ))),
            "str_slice" | "bytes_slice" => {
                let (whole, from, to) = (op_arg(0)?, op_arg(1)?, op_arg(2)?);
                self.check_part(op_name, &from, &to, [args[1].span(), args[2].span()])?;
                Ok(RawInstOp::Resolved(if op_name == "str_slice" {
                    InstOp::StrSlice(whole, from, to)
                } else {
                    InstOp::BytesSlice(whole, from, to)
                }))
            }
            "str_to_bytes" => Ok(RawInstOp::Resolved(InstOp::StrToBytes(op_arg(0)?))),
            "bytes_to_str" => Ok(RawInstOp::Resolved(InstOp::BytesToStr(op_arg(0)?))),
            "emit" => Ok(RawInstOp::Resolved(InstOp::Emit(op_arg(0)?))),
            "clock_now" => Ok(RawInstOp::Resolved(InstOp::ClockNow)),
            "rand_i64" => Ok(RawInstOp::Resolved(InstOp::RandI64)),
            "fs_read" => Ok(RawInstOp::Resolved(InstOp::FsRead(op_arg(0)?))),
            "net_call" => Ok(RawInstOp::Resolved(InstOp::NetCall(op_arg(0)?, op_arg(1)?))),
            "fs_write" => Ok(RawInstOp::Resolved(InstOp::FsWrite(
                op_arg(0)?,
                op_arg(1)?,
                op_arg(2)?,
            ))),
            "fs_rename" => Ok(RawInstOp::Resolved(InstOp::FsRename(
                op_arg(0)?,
                op_arg(1)?,
            ))),
            "fs_remove" => Ok(RawInstOp::Resolved(InstOp::FsRemove(op_arg(0)?))),
            "assert" => {
                self.check_assert(sp)?;
                Ok(RawInstOp::Resolved(InstOp::Assert(op_arg(0)?)))
            }
            "hole" => {
                let hid = args
                    .first()
                    .and_then(Form::as_sym)
                    .and_then(parse_u32_lit)
                    .filter(|_| args.len() >= 2)
                    .ok_or_else(|| syntax_err(sp, "'hole' expects '(hole id ty ...hints)'"))?;
                let ty_f = &args[1];
                let ty = self.mb.named_type(ty_f)?;
                let mut hints = Vec::new();
                for h in &args[2..] {
                    hints.push(parse_cfg_form_operand(h)?);
                }
                Ok(RawInstOp::Resolved(InstOp::Hole {
                    hole_id: hid,
                    ty,
                    hints,
                }))
            }
            "call_self" => {
                let mut ops = Vec::with_capacity(args.len());
                for a in args {
                    ops.push(parse_cfg_form_operand(a)?);
                }
                Ok(RawInstOp::Call(RawCallTarget::SelfNode, ops))
            }
            "call_scc" => Err(syntax_err(sp, NO_CALL_SCC)),
            "call" => {
                let Some(tsym) = args.first().and_then(Form::as_sym) else {
                    return Err(syntax_err(sp, "'call' requires target"));
                };
                let target = parse_cfg_call_target(tsym, sp)?;
                let mut ops = Vec::with_capacity(args.len() - 1);
                for a in &args[1..] {
                    ops.push(parse_cfg_form_operand(a)?);
                }
                Ok(RawInstOp::Call(target, ops))
            }
            other if other.starts_with('@') || other.starts_with('#') => {
                let target = parse_cfg_call_target(other, sp)?;
                let mut ops = Vec::with_capacity(args.len());
                for a in args {
                    ops.push(parse_cfg_form_operand(a)?);
                }
                Ok(RawInstOp::Call(target, ops))
            }
            other => Err(syntax_err(sp, format!("unknown CFG opcode '{other}'"))),
        }
    }

    fn parse_cfg_term(&self, form: &Form) -> Result<Terminator, Diagnostic> {
        let (items, sp) = match form {
            Form::Paren(items, sp) if !items.is_empty() => (items, *sp),
            _ => {
                return Err(syntax_err(
                    form.span(),
                    "terminator must be '(ret|jmp|br|match|trap ...)'",
                ));
            }
        };
        let Some(head) = items[0].as_sym() else {
            return Err(syntax_err(sp, "terminator tag must be symbol"));
        };
        match (head, items.len()) {
            ("ret", 1) => Ok(Terminator::Ret(Operand::Unit)),
            ("ret", 2) => Ok(Terminator::Ret(parse_cfg_form_operand(&items[1])?)),
            ("ret", _) => Err(syntax_err(sp, "'ret' takes at most 1 operand")),
            ("jmp", 2) => Ok(Terminator::Jmp(parse_cfg_branch_target(&items[1])?)),
            ("jmp", _) => Err(syntax_err(sp, "'jmp' expects '(jmp target)'")),
            ("br", 4) => Ok(Terminator::Br {
                cond: parse_cfg_form_operand(&items[1])?,
                then_target: parse_cfg_branch_target(&items[2])?,
                else_target: parse_cfg_branch_target(&items[3])?,
            }),
            ("br", _) => Err(syntax_err(sp, "'br' expects '(br cond then_t else_t)'")),
            ("match", ..=2) => Err(syntax_err(
                sp,
                "'match' terminator requires scrutinee and arms",
            )),
            ("match", _) => {
                let scrutinee = parse_cfg_form_operand(&items[1])?;
                let mut arms = Vec::with_capacity(items.len() - 2);
                for af in &items[2..] {
                    arms.push(parse_cfg_branch_target(af)?);
                }
                Ok(Terminator::Match { scrutinee, arms })
            }
            ("trap", 1) => Ok(Terminator::Trap("unreachable".to_owned())),
            ("trap", 2) => match &items[1] {
                Form::Str(s, _) | Form::Sym(s, _) => Ok(Terminator::Trap(s.clone())),
                _ => Err(syntax_err(sp, "'trap' expects reason string")),
            },
            ("trap", _) => Err(syntax_err(sp, "'trap' takes at most 1 reason")),
            _ => Err(syntax_err(sp, format!("unknown terminator '{head}'"))),
        }
    }
}

/// The blocks that one or more jumps lead to from block `from`.
pub(crate) fn reached_from(blocks: &[RawBlock], from: usize) -> BTreeSet<usize> {
    let mut reached = BTreeSet::new();
    let mut open = vec![from];
    while let Some(n) = open.pop() {
        let targets = blocks.get(n).map(|b| b.term.targets()).unwrap_or_default();
        for target in targets {
            if reached.insert(target.block as usize) {
                open.push(target.block as usize);
            }
        }
    }
    reached
}

/// How many things an opcode of a `cfg` block takes behind its name, `None` when that varies.
fn cfg_arity(op: &str, given: usize) -> Option<usize> {
    Some(match op {
        "clock_now" | "rand_i64" => 0,
        "const_str" | "const_bytes" | "copy" | "neg" | "!" | "not" | "str_len" | "bytes_len"
        | "str_to_bytes" | "bytes_to_str" | "list_len" | "list_new" | "map_len" | "map_keys"
        | "emit" | "fs_read" | "fs_remove" | "assert" => 1,
        "-" if given == 1 => 1,
        "+" | "add" | "-" | "sub" | "*" | "mul" | "/" | "div" | "%" | "mod" | "w+" | "wadd"
        | "w-" | "wsub" | "w*" | "wmul" | "band" | "bit_and" | "bor" | "bit_or" | "bxor"
        | "bit_xor" | "<<" | "shl" | ">>" | "shr" | ">>>" | "ushr" | "==" | "eq" | "!=" | "ne"
        | "<" | "lt" | "<=" | "le" | ">" | "gt" | ">=" | "ge" | "&" | "and" | "|" | "or"
        | "str_concat" | "bytes_concat" | "byte_at" | "list_push" | "list_get" | "map_new"
        | "map_get" | "map_del" | "net_call" | "fs_rename" | "proj" => 2,
        "sel" | "str_slice" | "bytes_slice" | "list_set" | "map_put" | "fs_write" | "inj" => 3,
        _ => return None,
    })
}

fn parse_cfg_call_target(s: &str, sp: Span) -> Result<RawCallTarget, Diagnostic> {
    if s == "@self" {
        Ok(RawCallTarget::SelfNode)
    } else if let Some(hex) = s.strip_prefix('#') {
        Ok(RawCallTarget::Node(
            NodeId::from_hex(hex).map_err(|e| syntax_err(sp, e))?,
        ))
    } else if let Some(alias) = s.strip_prefix('@') {
        Ok(RawCallTarget::Alias(alias.to_owned()))
    } else {
        Ok(RawCallTarget::Alias(s.to_owned()))
    }
}

fn parse_cfg_branch_target(form: &Form) -> Result<BranchTarget, Diagnostic> {
    match form {
        Form::Sym(s, sp) => {
            let b = parse_u32_lit(s.strip_prefix('b').unwrap_or(s))
                .ok_or_else(|| syntax_err(*sp, format!("invalid block target '{s}'")))?;
            Ok(BranchTarget {
                block: b,
                args: vec![],
            })
        }
        Form::Paren(items, sp) if !items.is_empty() => {
            let Some(bs) = items[0].as_sym() else {
                return Err(syntax_err(
                    *sp,
                    "branch target must start with block label 'bN'",
                ));
            };
            let b = parse_u32_lit(bs.strip_prefix('b').unwrap_or(bs)).ok_or_else(|| {
                syntax_err(items[0].span(), format!("invalid block target '{bs}'"))
            })?;
            let mut args = Vec::with_capacity(items.len() - 1);
            for a in &items[1..] {
                args.push(parse_cfg_form_operand(a)?);
            }
            Ok(BranchTarget { block: b, args })
        }
        other => Err(syntax_err(
            other.span(),
            "branch target must be 'bN' or '(bN args...)'",
        )),
    }
}

fn parse_cfg_form_operand(form: &Form) -> Result<Operand, Diagnostic> {
    match form {
        Form::Paren(items, _) if items.is_empty() => Ok(Operand::Unit),
        Form::Sym(s, sp) => parse_cfg_atom_operand(s, *sp),
        other => Err(syntax_err(
            other.span(),
            "CFG operand must be atom (nested expressions are not allowed inside 'cfg' blocks)",
        )),
    }
}

fn parse_cfg_atom_operand(s: &str, sp: Span) -> Result<Operand, Diagnostic> {
    if s == "()" || s == "null" || s == "unit" {
        Ok(Operand::Unit)
    } else if s == "true" {
        Ok(Operand::Bool(true))
    } else if s == "false" {
        Ok(Operand::Bool(false))
    } else if s == "$ret" || s == "$r" {
        Ok(Operand::Ret)
    } else if let Some(r) = s.strip_prefix('$') {
        parse_u32_lit(r)
            .map(Operand::Param)
            .ok_or_else(|| syntax_err(sp, format!("invalid param '{s}'")))
    } else if let Some(r) = s.strip_prefix('^') {
        parse_u32_lit(r)
            .map(Operand::BlockParam)
            .ok_or_else(|| syntax_err(sp, format!("invalid block param '{s}'")))
    } else if let Some(r) = s.strip_prefix('%') {
        parse_u32_lit(r)
            .map(Operand::Reg)
            .ok_or_else(|| syntax_err(sp, format!("invalid register '{s}'")))
    } else if let Some(n) = parse_compact_i64_literal(s) {
        Ok(Operand::I64(n))
    } else {
        Err(syntax_err(sp, format!("invalid CFG operand '{s}'")))
    }
}

fn infer_generic_type_args(
    tmpl: &FnTemplate,
    actual_args: &[Type],
    tenv: &TypeEnv,
    sp: Span,
) -> Result<Vec<Type>, Diagnostic> {
    if tmpl.params.len() != actual_args.len() {
        return Err(syntax_err(
            sp,
            format!(
                "generic function '@{}' expects {} argument(s), got {}",
                tmpl.name,
                tmpl.params.len(),
                actual_args.len()
            ),
        ));
    }
    infer_generic_type_args_prefix(tmpl, actual_args, tenv, sp)
}

fn infer_generic_type_args_prefix(
    tmpl: &FnTemplate,
    prefix_args: &[Type],
    tenv: &TypeEnv,
    sp: Span,
) -> Result<Vec<Type>, Diagnostic> {
    if prefix_args.len() > tmpl.params.len() {
        return Err(syntax_err(
            sp,
            format!(
                "generic function '@{}' expects {} argument(s), got {}",
                tmpl.name,
                tmpl.params.len(),
                prefix_args.len()
            ),
        ));
    }
    let tparam_set: BTreeSet<String> = tmpl.tparams.iter().cloned().collect();
    let mut bindings: BTreeMap<String, Type> = BTreeMap::new();
    for (pat, act) in tmpl.params.iter().zip(prefix_args.iter()) {
        unify_ctype_with_concrete(pat, &act.canonicalize(), &tparam_set, tenv, &mut bindings);
    }
    let mut out = Vec::with_capacity(tmpl.tparams.len());
    for tp in &tmpl.tparams {
        let Some(ty) = bindings.get(tp) else {
            return Err(syntax_err(
                sp,
                format!(
                    "could not infer type parameter '{tp}' of '@{}'; pass explicit '@{} [T ...]'",
                    tmpl.name, tmpl.name
                ),
            ));
        };
        out.push(ty.clone());
    }
    Ok(out)
}

fn unify_ctype_with_concrete(
    pat: &CType,
    act: &Type,
    tparams: &BTreeSet<String>,
    tenv: &TypeEnv,
    bindings: &mut BTreeMap<String, Type>,
) {
    if *act == Type::Unknown {
        return;
    }
    match pat {
        CType::Name(n) => {
            if tparams.contains(n) {
                bindings.entry(n.clone()).or_insert_with(|| act.clone());
            } else if let Some(alias) = tenv.aliases.get(n) {
                if alias.tparams.is_empty() {
                    unify_ctype_with_concrete(&alias.body, act, tparams, tenv, bindings);
                }
            }
        }
        CType::List(inner) => {
            if let Type::List(a) = act {
                unify_ctype_with_concrete(inner, a, tparams, tenv, bindings);
            }
        }
        CType::Map(k, v) => {
            if let Type::Map(ak, av) = act {
                unify_ctype_with_concrete(k, ak, tparams, tenv, bindings);
                unify_ctype_with_concrete(v, av, tparams, tenv, bindings);
            }
        }
        CType::Tuple(xs) => {
            if let Type::Tuple(axs) = act {
                for (x, ax) in xs.iter().zip(axs.iter()) {
                    unify_ctype_with_concrete(x, ax, tparams, tenv, bindings);
                }
            }
        }
        CType::Sum(xs) => {
            if let Type::Sum(axs) = act {
                for (x, ax) in xs.iter().zip(axs.iter()) {
                    unify_ctype_with_concrete(x, ax, tparams, tenv, bindings);
                }
            }
        }
        CType::App(adt_name, args) => {
            if let Some(alias) = tenv.aliases.get(adt_name) {
                if alias.tparams.len() == args.len() {
                    let sub: BTreeMap<String, CType> = alias
                        .tparams
                        .iter()
                        .cloned()
                        .zip(args.iter().cloned())
                        .collect();
                    unify_ctype_with_concrete(
                        &alias.body.subst(&sub),
                        act,
                        tparams,
                        tenv,
                        bindings,
                    );
                    return;
                }
            }
            if let (Some(adt), Type::Sum(axs)) = (tenv.adts.get(adt_name), act) {
                if adt.tparams.len() == args.len() && adt.variants.len() == axs.len() {
                    let sub: BTreeMap<String, CType> = adt
                        .tparams
                        .iter()
                        .cloned()
                        .zip(args.iter().cloned())
                        .collect();
                    for ((_, vpay), ax) in adt.variants.iter().zip(axs.iter()) {
                        unify_ctype_with_concrete(&vpay.subst(&sub), ax, tparams, tenv, bindings);
                    }
                }
            }
        }
        _ => {}
    }
}

// ============================================================================
// 6. Top-Level `.bfc` Module Parser & Assembler
// ============================================================================

pub fn decode_compact_wire(bytes: &[u8]) -> Result<Module, Vec<Diagnostic>> {
    decode_compact_wire_with_genes(bytes, &[]).map(|(m, _)| m)
}

pub fn decode_compact_wire_with_genes(
    bytes: &[u8],
    active_genes: &[&LoadedGene],
) -> Result<(Module, BTreeSet<String>), Vec<Diagnostic>> {
    decode_compact_wire_with_imports(bytes, active_genes, &BTreeMap::new())
}

pub fn decode_compact_wire_with_imports(
    bytes: &[u8],
    active_genes: &[&LoadedGene],
    imported_modules: &BTreeMap<String, Module>,
) -> Result<(Module, BTreeSet<String>), Vec<Diagnostic>> {
    decode_compact_wire_with_imports_and_schemas(
        bytes,
        active_genes,
        imported_modules,
        &BTreeMap::new(),
    )
}

pub fn decode_compact_wire_with_imports_and_schemas(
    bytes: &[u8],
    active_genes: &[&LoadedGene],
    imported_modules: &BTreeMap<String, Module>,
    imported_sources: &BTreeMap<String, crate::bf2p::Beside>,
) -> Result<(Module, BTreeSet<String>), Vec<Diagnostic>> {
    let src = std::str::from_utf8(bytes).map_err(|e| {
        vec![Diagnostic::error(
            "E_COMPACT_UTF8",
            format!("invalid UTF-8 in .bfc input: {e}"),
        )]
    })?;
    if crate::bf2p::needs_bf2p(src) {
        let exp =
            crate::bf2p::preprocess_bf2p_with_schemas(src, imported_modules, imported_sources)?;
        let needs = Needs {
            before: &exp.before,
            nodes: &exp.imported_nodes,
            aliases: &exp.imported_aliases,
            peers: &exp.imported_peers,
            words: exp.generated.as_ref().map(|made| &made.words),
        };
        let lowered = match &exp.generated {
            None => lower_text(src, active_genes, None, true, needs),
            // A place in a generated text is of no use for a repair of the file.
            Some(made) => lower_text(&made.text, active_genes, None, false, needs)
                .map_err(|d| made.in_source(d)),
        };
        let (mut module, genes) = lowered.map_err(|d| vec![d])?;
        module.replaced = exp.replaced;
        return Ok((module, genes));
    }
    lower_text(src, active_genes, None, true, Needs::default()).map_err(|d| vec![d])
}

/// What a source needs besides its own text.
#[derive(Clone, Copy)]
struct Needs<'a> {
    /// The header of a source that has none, and declarations that stand before its own.
    before: &'a str,
    nodes: &'a [Node],
    aliases: &'a BTreeMap<String, NodeId>,
    peers: &'a BTreeSet<(String, NodeId)>,
    /// For a generated text, the words of its source.
    words: Option<&'a BTreeSet<String>>,
}

impl Default for Needs<'_> {
    fn default() -> Self {
        static NONE: BTreeMap<String, NodeId> = BTreeMap::new();
        static NO_PEERS: BTreeSet<(String, NodeId)> = BTreeSet::new();
        Self {
            before: "",
            nodes: &[],
            aliases: &NONE,
            peers: &NO_PEERS,
            words: None,
        }
    }
}

#[derive(Clone)]
struct RecoveredCloser {
    alias: String,
    open: Span,
    close: Span,
}

fn location(span: Span) -> serde_json::Value {
    serde_json::json!({"line":span.line,"col":span.col,"byte":span.byte})
}

fn trailing_paren_error(name: &str, open: Span, close: Span) -> Diagnostic {
    syntax_err(close, "unexpected ')'")
        .alias_opt(Some(name))
        .detail("body_open", location(open))
        .detail("unexpected", location(close))
}

fn diagnostic_span(error: &Diagnostic, key: &str) -> Option<Span> {
    let value = error.details.get(key)?;
    Some(Span {
        line: usize::try_from(value.get("line")?.as_u64()?).ok()?,
        col: usize::try_from(value.get("col")?.as_u64()?).ok()?,
        byte: usize::try_from(value.get("byte")?.as_u64()?).ok()?,
    })
}

/// Can the bracket at `byte` go? It stands behind another one, perhaps after blanks, or behind a body of one word, which starts at `open`.
/// Before a `?` it stays: that would belong to something else.
fn can_go(src: &str, open: usize, byte: usize) -> bool {
    let after = &src[byte + 1..];
    let behind_word = || {
        (after.is_empty() || after.starts_with([' ', '\t', '\r', '\n', ')']))
            && !src[open..byte].contains(['(', ')', '[', ']', '{', '}'])
    };
    !after.starts_with('?')
        && (src[..byte]
            .trim_end_matches([' ', '\t', '\r', '\n'])
            .ends_with(')')
            || behind_word())
}

fn without_closers(src: &str, removed: &[usize]) -> String {
    let mut candidate = src.to_owned();
    for &byte in removed.iter().rev() {
        candidate.remove(byte);
    }
    candidate
}

fn closer_candidate_passes(
    src: &str,
    active_genes: &[&LoadedGene],
    needs: Needs,
    repair_target: &str,
    removed: &[usize],
) -> bool {
    let candidate = without_closers(src, removed);
    let Ok((module, _)) = lower_text(&candidate, active_genes, Some(repair_target), false, needs)
    else {
        return false;
    };
    let checked = crate::Compiler::without_cache().compile_module(module, "repair candidate");
    checked.success() && !checked.is_partial()
}

fn original_span(src: &str, candidate: Span, removed: &[usize]) -> Option<Span> {
    let mut byte = candidate.byte;
    for &deleted in removed {
        if deleted > byte {
            break;
        }
        byte += 1;
    }
    lex_compact(src)
        .ok()?
        .into_iter()
        .find(|token| token.span.byte == byte)
        .map(|token| token.span)
}

// Where brackets can go in several places and something else is wrong as well, the ways to try are as many as the products of their places,
// and none of them compiles. So the search ends after this many, in toolchain/driver.bfc too.
const CLOSER_ATTEMPTS: usize = 512;

// Recover at independent function boundaries without changing the actual input.
// Backtrack when the displayed closer is not the one whose deletion repairs the
// declaration. Only a completely compiling recovery earns repair hints.
#[allow(clippy::too_many_arguments)]
fn recover_closers_from(
    src: &str,
    active_genes: &[&LoadedGene],
    needs: Needs,
    closers: &[Span],
    recovered: Vec<RecoveredCloser>,
    removed: Vec<usize>,
    current: RecoveredCloser,
    fuel: &mut usize,
) -> Option<(Vec<RecoveredCloser>, Vec<usize>)> {
    // Closers with only blanks between them leave the same words behind, so the last of them that can go is tried for all.
    let mut tried = None;
    for &span in closers.iter().rev() {
        if span.byte < current.open.byte
            || span.byte > current.close.byte
            || removed.last().is_some_and(|&byte| byte >= span.byte)
        {
            continue;
        }
        if tried.is_some_and(|next: usize| trim_space(&src[span.byte + 1..next]).is_empty()) {
            tried = Some(span.byte);
            continue;
        }
        tried = None;
        if !can_go(src, current.open.byte, span.byte) {
            continue;
        }
        if *fuel == 0 {
            return None;
        }
        *fuel -= 1;
        tried = Some(span.byte);
        let mut trial = removed.clone();
        trial.push(span.byte);
        let candidate = without_closers(src, &trial);
        match lower_text(&candidate, active_genes, None, false, needs) {
            Ok((module, _)) => {
                let checked =
                    crate::Compiler::without_cache().compile_module(module, "repair candidate");
                if checked.success() && !checked.is_partial() {
                    let mut items = recovered.clone();
                    items.push(current);
                    return Some((items, trial));
                }
            }
            Err(error) => {
                let Some(alias) = error.alias.clone() else {
                    continue;
                };
                let (Some(candidate_open), Some(candidate_close)) = (
                    diagnostic_span(&error, "body_open"),
                    diagnostic_span(&error, "unexpected"),
                ) else {
                    continue;
                };
                let (Some(open), Some(close)) = (
                    original_span(src, candidate_open, &trial),
                    original_span(src, candidate_close, &trial),
                ) else {
                    continue;
                };
                if close.byte <= span.byte || !can_go(src, open.byte, close.byte) {
                    continue;
                }
                let next = RecoveredCloser { alias, open, close };
                let mut items = recovered.clone();
                items.push(current.clone());
                let found = recover_closers_from(
                    src,
                    active_genes,
                    needs,
                    closers,
                    items,
                    trial,
                    next,
                    fuel,
                );
                if found.is_some() {
                    return found;
                }
            }
        }
    }
    None
}

fn recover_closers(
    src: &str,
    active_genes: &[&LoadedGene],
    needs: Needs,
    first: RecoveredCloser,
) -> Option<(Vec<RecoveredCloser>, Vec<usize>)> {
    let closers = lex_compact(src)
        .ok()?
        .into_iter()
        .filter(|token| matches!(token.kind, TokKind::RParen))
        .map(|token| token.span)
        .collect::<Vec<_>>();
    recover_closers_from(
        src,
        active_genes,
        needs,
        &closers,
        Vec::new(),
        Vec::new(),
        first,
        &mut { CLOSER_ATTEMPTS },
    )
}

// A complete function followed by one more ')' is a common generation error.
// Try every closer that can go in each damaged body, never change the actual input,
// and report all positions whose deletion compiles the whole recovered module.
fn trailing_paren(
    src: &str,
    active_genes: &[&LoadedGene],
    needs: Needs,
    name: &str,
    open: Span,
    close: Span,
) -> Diagnostic {
    let error = trailing_paren_error(name, open, close);
    if !can_go(src, open.byte, close.byte) {
        return error;
    }
    let first = RecoveredCloser {
        alias: name.to_owned(),
        open,
        close,
    };
    let Some((recovered, baseline)) = recover_closers(src, active_genes, needs, first) else {
        return error;
    };
    let Ok(tokens) = lex_compact(src) else {
        return error;
    };
    let hash = crate::selfhost::sha256_hex(src.as_bytes());
    let mut all_candidates = Vec::with_capacity(recovered.len());
    for (index, item) in recovered.iter().enumerate() {
        let mut candidates = Vec::new();
        // Closers with only blanks between them are one candidate, the first of
        // them that can go. This is the last one of a run that has been tried.
        let mut tried = None;
        for token in &tokens {
            let byte = token.span.byte;
            if !matches!(token.kind, TokKind::RParen)
                || !(item.open.byte..=item.close.byte).contains(&byte)
            {
                continue;
            }
            if tried.is_some_and(|last: usize| trim_space(&src[last + 1..byte]).is_empty()) {
                tried = Some(byte);
                continue;
            }
            tried = None;
            let mut trial = baseline.clone();
            trial[index] = byte;
            if trial.windows(2).any(|pair| pair[0] >= pair[1]) || !can_go(src, item.open.byte, byte)
            {
                continue;
            }
            tried = Some(byte);
            if closer_candidate_passes(src, active_genes, needs, &item.alias, &trial) {
                candidates.push(token.span);
            }
        }
        if candidates.is_empty() {
            return error;
        }
        all_candidates.push(candidates);
    }
    // Two surplus closers in one body depend on each other. Each list holds the other deletions still, so another set may pass as well,
    // and none of them is called the only one.
    let shares_body = |item: &RecoveredCloser| {
        let same = |other: &&RecoveredCloser| other.open.byte == item.open.byte;
        recovered.iter().filter(same).count() > 1
    };
    let sure = all_candidates[0].len() == 1 && !shares_body(&recovered[0]);
    if recovered.len() == 1 && sure {
        return error.detail(
            "repair",
            serde_json::json!({
                "source_sha256": hash,
                "byte": all_candidates[0][0].byte, "delete": ")"
            }),
        );
    }
    let repairs = recovered
        .iter()
        .zip(&all_candidates)
        .map(|(item, candidates)| {
            let mut repair = serde_json::json!({
                "alias": item.alias,
                "body_open": location(item.open),
                "unexpected": location(item.close),
                "candidates": candidates.iter().map(|&span| serde_json::json!({
                    "source_sha256": hash,
                    "byte": span.byte,
                    "col": span.col - 1,
                    "delete": ")",
                    "line": span.line
                })).collect::<Vec<_>>()
            });
            if shares_body(item) {
                repair["exhaustive"] = false.into();
            }
            repair
        })
        .collect::<Vec<_>>();
    let mut error = error.detail("repairs", serde_json::Value::Array(repairs));
    if sure {
        error = error.detail(
            "repair",
            serde_json::json!({
                "source_sha256": hash,
                "byte": all_candidates[0][0].byte, "delete": ")"
            }),
        );
    }
    error
}

/// The tokens of a source with what stands before its own declarations. Its own header goes first and is the one that counts, and its
/// `!use` lines go away: `bf2p` has read them.
fn with_needs(src: &str, before: &str) -> Result<Vec<Tok>, Diagnostic> {
    let mut own = lex_compact(src)?;
    if before.is_empty() {
        return Ok(own);
    }
    let is = |tok: &Tok, word: &str| matches!(&tok.kind, TokKind::Sym(s) if s == word);
    let header = |toks: &[Tok]| {
        let named = toks
            .first()
            .is_some_and(|t| is(t, "module") || is(t, "!bf2"));
        toks.len().min(if named { 2 } else { 0 })
    };
    let mut first = lex_compact(before)?;
    for tok in &mut first {
        tok.span = Span::default();
    }
    let mut rest = own.split_off(header(&own)).into_iter().peekable();
    let skipped = if own.is_empty() { 0 } else { header(&first) };
    own.extend(first.into_iter().skip(skipped));
    while let Some(tok) = rest.next() {
        let above = src[..tok.span.byte].trim_end_matches([' ', '\t', '\r']);
        if !is(&tok, "!use") || !(above.is_empty() || above.ends_with('\n')) {
            own.push(tok);
            continue;
        }
        // The path, perhaps an id, and `*` or the names. Their form is right.
        rest.next();
        rest.next_if(|t| matches!(&t.kind, TokKind::Sym(s) if s.starts_with('#')));
        if !rest.next().is_some_and(|t| is(&t, "*")) {
            rest.by_ref().find(|t| matches!(t.kind, TokKind::RParen));
        }
    }
    Ok(own)
}

fn lower_text(
    src: &str,
    active_genes: &[&LoadedGene],
    repair_target: Option<&str>,
    offer_repairs: bool,
    needs: Needs,
) -> Result<(Module, BTreeSet<String>), Diagnostic> {
    let toks = with_needs(src, needs.before)?;
    let mut r = FormReader::new(toks);

    let mut module_name = "anonymous".to_owned();
    // A type can be resolved for a signature, for the function and for a value in it.
    let mut tenv = TypeEnv {
        budget: TypeBudget::new(4 * MAX_MODULE_TYPE_PARTS),
        ..TypeEnv::default()
    };
    let mut generics = BTreeMap::new();
    let mut concrete_fns = Vec::new();
    let mut tests = Vec::new();
    let mut extra_aliases: Vec<(String, String, Span)> = Vec::new();

    if matches!(r.peek_sym(), Some("module" | "!bf2")) {
        r.pos += 1;
        let (mname, _) = r.expect_sym("module name")?;
        module_name = mname;
    }
    let declarations = r.toks.split_off(r.pos);
    r.toks.extend(split_signs(declarations));

    while r.peek().is_some() {
        if matches!(r.peek().map(|t| &t.kind), Some(TokKind::LParen)) {
            let top_form = r.next_form()?;
            if let Form::Paren(items, psp) = top_form {
                if items.first().and_then(Form::as_sym) == Some("bitstruct") {
                    let Some(name) = items.get(1).and_then(Form::as_sym) else {
                        return Err(syntax_err(
                            psp,
                            "expected '(bitstruct Name (field lo width) ...)'",
                        ));
                    };
                    tenv.register_bitstruct_specs(name.to_owned(), &items[2..], psp)?;
                    continue;
                }
                return Err(syntax_err(
                    psp,
                    "unexpected top-level '(...)' form (only '(bitstruct Name ...)' is supported)",
                ));
            }
        }
        let (kw, sp) = r.expect_sym(
            "top-level declaration ('type', 'packed', 'bitstruct', 'adt', 'fn', 'test', or 'alias')",
        )?;
        match kw.as_str() {
            "packed" => {
                let (name, _) = r.expect_sym("packed record name")?;
                tenv.register_packed(name, r.next_form()?, sp)?;
            }
            "bitstruct" => {
                let (name, _) = r.expect_sym("bitstruct name")?;
                let Form::Paren(specs, fsp) = r.next_form()? else {
                    return Err(syntax_err(
                        sp,
                        "expected 'bitstruct Name((field lo width) ...)'",
                    ));
                };
                tenv.register_bitstruct_specs(name, &specs, fsp)?;
            }
            "type" => {
                let (tname, _) = r.expect_sym("type alias name")?;
                let mut tparams = parse_optional_tparams(&mut r)?;
                if !r.eat_sym("=") {
                    return Err(syntax_err(sp, "expected '=' in 'type Name = ...'"));
                }
                let body_form = r.next_form()?;
                let body = parse_ctype(&body_form)?;
                if tparams.is_empty() {
                    tparams = infer_debruijn_tparams(&[&body]);
                }
                let span = sp;
                tenv.register_alias(
                    tname,
                    TypeAliasDef {
                        tparams,
                        body,
                        span,
                    },
                )?;
            }
            "adt" => {
                let (aname, _) = r.expect_sym("ADT name")?;
                let tparams = parse_optional_tparams(&mut r)?;
                if !r.eat_sym("=") {
                    return Err(syntax_err(sp, "expected '=' in 'adt Name = ...'"));
                }
                let _ = r.eat_sym("|");
                let mut variants = Vec::new();
                loop {
                    let (vname, vsp) = r.expect_sym("ADT variant name")?;
                    let payload = if matches!(r.peek().map(|t| &t.kind), Some(TokKind::LParen)) {
                        let Form::Paren(pitems, _) = r.next_form()? else {
                            unreachable!()
                        };
                        if pitems.is_empty() {
                            CType::Unit
                        } else if pitems.len() == 1 {
                            parse_ctype(&pitems[0])?
                        } else {
                            let mut fs = Vec::with_capacity(pitems.len());
                            for pf in &pitems {
                                fs.push(parse_ctype(pf)?);
                            }
                            CType::Tuple(fs)
                        }
                    } else {
                        CType::Unit
                    };
                    let _ = vsp;
                    variants.push((vname, payload));
                    if !r.eat_sym("|") {
                        break;
                    }
                }
                tenv.register_adt(AdtDef {
                    name: aname,
                    tparams,
                    variants,
                    span: sp,
                })?;
            }
            "fn" => {
                let (fname, fsp) = r.expect_sym("function name")?;
                // `none` alone is a value, `@none` is this function.
                if fname != "none" {
                    check_binder(&fname, fsp)?;
                }
                check_callable(&fname, "function", fsp)?;
                let mut tparams = parse_optional_tparams(&mut r)?;
                let pform = r.next_form()?;
                let (params, ret) = if let Form::Paren(pitems, _) = &pform {
                    let params = pitems
                        .iter()
                        .map(parse_ctype)
                        .collect::<Result<Vec<_>, _>>()?;
                    let ret = if r.eat_sym("->") {
                        parse_ctype(&r.next_form()?)?
                    } else {
                        CType::Unit
                    };
                    (params, ret)
                } else {
                    // One digit replaces a homogeneous i64 -> i64 signature.
                    let n = pform
                        .as_sym()
                        .filter(|s| s.len() == 1)
                        .and_then(|s| s.parse::<usize>().ok())
                        .filter(|n| *n <= 8)
                        .ok_or_else(|| {
                            syntax_err(
                                pform.span(),
                                "expected '(param_types...)' or an integer arity 0..8",
                            )
                        })?;
                    (vec![CType::I64; n], CType::I64)
                };
                if tparams.is_empty() {
                    let mut refs: Vec<&CType> = params.iter().collect();
                    refs.push(&ret);
                    tparams = infer_debruijn_tparams(&refs);
                }
                let effects = parse_optional_effects(&mut r)?;
                let mut dec = None;
                let mut pre = None;
                let mut post = None;
                let mut body = None;
                while let Some(sym) = r.peek_sym() {
                    let (slot, sign) = match sym {
                        "~" | "dec" => (&mut dec, "~"),
                        "?" | "pre" => (&mut pre, "?"),
                        "!" | "post" => (&mut post, "!"),
                        "=" | ":" | "body" => {
                            r.pos += 1;
                            body = Some(r.next_form()?);
                            break;
                        }
                        _ => break,
                    };
                    let at = r.toks[r.pos].span;
                    r.pos += 1;
                    if slot.is_some() {
                        let hint = if sign == "~" {
                            "one measure"
                        } else {
                            "one, joined with (& A B)"
                        };
                        return Err(syntax_err(
                            at,
                            format!("function '{fname}' has two '{sign}' clauses: write {hint}"),
                        ));
                    }
                    *slot = Some(r.next_form()?);
                }
                let Some(body_form) = body else {
                    return Err(syntax_err(
                        sp,
                        format!("function '{fname}' is missing '= <body_expr>'"),
                    ));
                };
                // On line 0 stands what the source needs before its own text.
                if repair_target.is_none() && body_form.span().line > 0 {
                    if let Some(Tok {
                        kind: TokKind::RParen,
                        span,
                    }) = r.peek()
                    {
                        let open = body_form.span();
                        return Err(if offer_repairs {
                            trailing_paren(src, active_genes, needs, &fname, open, *span)
                        } else {
                            trailing_paren_error(&fname, open, *span)
                        });
                    }
                }
                let tmpl = FnTemplate {
                    name: fname.clone(),
                    tparams,
                    params,
                    ret,
                    effects,
                    dec,
                    pre,
                    post,
                    body: body_form,
                    span: sp,
                };
                if tmpl.tparams.is_empty() {
                    concrete_fns.push(tmpl);
                } else {
                    if repair_target == Some(&fname) {
                        return Err(syntax_err(sp, "repair requires a concrete function"));
                    }
                    if generics.insert(fname.clone(), tmpl).is_some() {
                        return Err(coded_err(
                            "E_DUPLICATE",
                            fsp,
                            format!("duplicate generic function '{fname}'"),
                        ));
                    }
                }
            }
            "test" => {
                let (tname, tsp) = r.expect_sym("test name")?;
                check_callable(&tname, "test", tsp)?;
                let effects = parse_optional_effects(&mut r)?;
                let mocks = parse_optional_mocks(&mut r)?;
                if !r.eat_sym("=") && !r.eat_sym(":") && !r.eat_sym("body") {
                    return Err(syntax_err(
                        sp,
                        format!("test '{tname}' expected '= <body_expr>'"),
                    ));
                }
                let body = r.next_form()?;
                tests.push(TestDecl {
                    name: tname,
                    effects,
                    mocks,
                    body,
                    span: sp,
                });
            }
            "alias" => {
                let (aname, asp) = r.expect_sym("alias name")?;
                check_callable(&aname, "function", asp)?;
                // A later query by name must identify the repaired definition.
                // Aliases take effect after lowering, regardless of source order.
                if repair_target == Some(&aname) {
                    return Err(syntax_err(sp, "alias rebinds the repair target"));
                }
                if !r.eat_sym("=") {
                    return Err(syntax_err(sp, "expected '=' in 'alias name = @target'"));
                }
                let target = match r.next_form()? {
                    Form::Sym(target, _) => target,
                    _ => return Err(syntax_err(sp, NO_FUNCTION)),
                };
                extra_aliases.push((aname, target, sp));
            }
            other
                if other.starts_with('T')
                    && other[1..].chars().all(|c| c.is_ascii_digit())
                    && !other[1..].is_empty() =>
            {
                let mut tparams = parse_optional_tparams(&mut r)?;
                if !r.eat_sym("=") {
                    return Err(syntax_err(
                        sp,
                        format!("expected '=' after interned type header '{other}'"),
                    ));
                }
                let body = parse_ctype(&r.next_form()?)?;
                if tparams.is_empty() {
                    tparams = infer_debruijn_tparams(&[&body]);
                }
                let span = sp;
                tenv.register_alias(
                    other.to_owned(),
                    TypeAliasDef {
                        tparams,
                        body,
                        span,
                    },
                )?;
            }
            "!use" => return Err(syntax_err(sp, "'!use' has to start a line")),
            other => {
                return Err(syntax_err(
                    sp,
                    format!("unexpected top-level token '{other}'"),
                ))
            }
        }
    }

    tenv.check_declared()?;
    for (name, target, sp) in &extra_aliases {
        let bare = target.strip_prefix('@').unwrap_or(target);
        let hex = target.len() == 64 && target.bytes().all(|b| b.is_ascii_hexdigit());
        if target.starts_with('#') || hex {
            continue;
        }
        if generics.contains_key(bare) {
            return Err(syntax_err(
                *sp,
                format!("an alias names one function, and '@{bare}' is a generic one: write a function that calls it"),
            ));
        }
        if target.starts_with('@') {
            continue;
        }
        let ty = parse_angle_type_str(target, *sp).and_then(|ty| tenv.resolve(&ty, *sp, 0));
        if ty.is_ok() || is_value_word(target) {
            return Err(syntax_err(*sp, NO_FUNCTION));
        }
        return Err(syntax_err(
            *sp,
            format!("an alias names a function with '@': write 'alias {name} = @{target}'"),
        ));
    }
    if let Some(f) = concrete_fns.iter().find(|f| generics.contains_key(&f.name)) {
        return Err(coded_err(
            "E_DUPLICATE",
            f.span,
            format!(
                "function '{}' stands here with types and elsewhere as a generic one",
                f.name
            ),
        ));
    }
    let functions = concrete_fns.iter().map(|f| (&f.name, f.span));
    let mut named = BTreeSet::new();
    for (name, span) in functions.chain(tests.iter().map(|t| (&t.name, t.span))) {
        if !named.insert(name) {
            let message = format!("'{name}' is defined twice");
            return Err(coded_err("E_DUPLICATE", span, message));
        }
    }

    // Seed prelude gene signatures + binary `!use` imports + concrete module function signatures
    let mut module = Module::new(module_name);
    for n in needs.nodes {
        module.nodes.insert(n.id, n.clone());
    }
    module.aliases.extend(needs.aliases.clone());
    let prelude_exports: BTreeSet<String> = active_genes
        .iter()
        .filter(|g| g.capsule.class == crate::genes::GeneClass::Prelude)
        .flat_map(|g| g.capsule.exports.iter().cloned())
        .collect();
    let user_binds: BTreeSet<String> = concrete_fns
        .iter()
        .map(|f| f.name.clone())
        .chain(tests.iter().map(|t| t.name.clone()))
        .collect();
    let unshadowed_prelude_exports: BTreeSet<String> =
        prelude_exports.difference(&user_binds).cloned().collect();
    let node_to_gene = crate::genes::inject_prelude_genes(&mut module, active_genes);

    let mut sigs = Sigs::default();
    for (alias, nid) in &module.aliases {
        sigs.budget.check()?;
        if let Some(n) = module.nodes.get(nid) {
            sigs.insert(
                alias.clone(),
                FnSig {
                    _params: n.params.clone(),
                    ret: n.return_type.clone(),
                },
            );
        }
    }
    for f in &concrete_fns {
        let mut ps = Vec::with_capacity(f.params.len());
        for p in &f.params {
            ps.push(tenv.resolve(p, f.span, 0)?);
        }
        let rt = tenv.resolve(&f.ret, f.span, 0)?;
        sigs.insert(
            f.name.clone(),
            FnSig {
                _params: ps,
                ret: rt,
            },
        );
    }

    let imported = needs.aliases.keys().map(|name| (name, false));
    let own = concrete_fns.iter().map(|f| &f.name).chain(generics.keys());
    let callable = imported
        .chain(own.map(|name| (name, true)))
        .filter(|(name, _)| needs.words.is_none_or(|words| words.contains(*name)))
        .map(|(name, own)| (name.clone(), own))
        .collect();

    let written = concrete_fns
        .iter()
        .map(|f| (f.name.clone(), (f.params.clone(), f.ret.clone())));
    let mut mb = ModuleBuilder {
        written: written.collect(),
        tenv,
        tparams: BTreeMap::new(),
        generics,
        callable,
        called_generics: BTreeSet::new(),
        sigs,
        pending_mono: Vec::new(),
        instantiated_mono: BTreeMap::new(),
        synthesized_combinators: BTreeMap::new(),
        indexed_steps: Vec::new(),
        steps: Vec::new(),
        next_synth_id: 0,
    };

    let mut raw_nodes = Vec::new();
    for f in &concrete_fns {
        raw_nodes.push(lower_fn_template(&mut mb, f, BTreeMap::new(), &f.name, 0)?);
    }
    for t in &tests {
        let mut rb = RegionBuilder::new(&mut mb, Some(&t.name), &[], &Type::Unit, 0);
        rb.in_test = true;
        let body = rb.lower_region_form(&t.body)?;
        let _ = t.span;
        raw_nodes.push(RawNode {
            bind: (!t.name.starts_with("unaliased#")).then(|| t.name.clone()),
            kind: NodeKind::Test,
            params: vec![],
            return_type: Type::Unit,
            effects: t.effects.clone(),
            dec: None,
            pre: None,
            post: None,
            body: Some(body),
            mocks: t.mocks.clone(),
        });
    }

    // Drain demand-driven monomorphized generic functions (including transitive generic-to-generic & combinator calls!)
    while let Some((tmpl, tsub, spec_name, depth)) = mb.pending_mono.pop() {
        raw_nodes.push(lower_fn_template(&mut mb, &tmpl, tsub, &spec_name, depth)?);
    }
    // Such a function is read for the types it is called with, so nothing has read these.
    module.uncalled = mb
        .generics
        .keys()
        .filter(|name| !mb.called_generics.contains(*name))
        .cloned()
        .collect();

    for (step, span) in &mb.indexed_steps {
        let Some(node) = raw_nodes.iter().find(|n| n.bind.as_ref() == Some(step)) else {
            continue;
        };
        // One with fewer parameters gets the usual message about the number of arguments.
        if node.params.len() < 3 {
            continue;
        }
        if !reads_param(node, 1) {
            let message = format!("'foldi' step '@{step}' never uses the position $1: use 'fold', whose step takes (acc element ...env)");
            return Err(syntax_err(*span, message));
        }
        if !reads_param(node, 2) {
            let message = format!("'foldi' step '@{step}' never uses the element $2: use '(fold (range 0 n) init @step ...env)', whose step takes (acc position ...env)");
            return Err(syntax_err(*span, message));
        }
    }

    check_steps(&mb, &raw_nodes, &module)?;

    // Append any synthesized total collection combinators (`__comb.*`)
    for (_, mut comb_node) in std::mem::take(&mut mb.synthesized_combinators) {
        comb_node.pre = fold_precondition(&comb_node, &raw_nodes);
        raw_nodes.push(comb_node);
    }

    // The same order as in `resolve_extra_aliases` of toolchain/compact.bfc: the first fault decides.
    let mut named: BTreeSet<String> = raw_nodes
        .iter()
        .filter_map(|n| n.bind.clone())
        .chain(module.aliases.keys().cloned())
        .collect();
    for (aname, target, sp) in &extra_aliases {
        if target.strip_prefix('@').is_some_and(|t| !named.contains(t)) {
            return Err(syntax_err(
                *sp,
                format!("alias '{aname}' targets unknown '{target}'"),
            ));
        }
        if !named.insert(aname.clone()) {
            return Err(coded_err(
                "E_DUPLICATE",
                *sp,
                format!("alias '{aname}' has the name of another definition"),
            ));
        }
    }

    check_measures(&raw_nodes, &concrete_fns, &mb.generics)?;
    integrate_raw_nodes(&mut module, raw_nodes).map_err(|mut ds| ds.remove(0))?;

    let mut exercised_genes = BTreeSet::new();
    if !node_to_gene.is_empty() {
        let used_preludes = crate::genes::finalize_exercised_preludes(
            &mut module,
            &unshadowed_prelude_exports,
            &node_to_gene,
        );
        exercised_genes.extend(used_preludes);
    }

    for (aname, target, sp) in extra_aliases {
        let id = if let Some(other) = target.strip_prefix('@') {
            *module.aliases.get(other).ok_or_else(|| {
                syntax_err(sp, format!("alias '{aname}' targets unknown '@{other}'"))
            })?
        } else {
            let id = NodeId::from_hex(&target).map_err(|e| syntax_err(sp, e))?;
            if !module.nodes.contains_key(&id) {
                return Err(syntax_err(
                    sp,
                    format!("alias '{aname}' targets missing #{id}"),
                ));
            }
            id
        };
        module.aliases.insert(aname, id);
    }
    name_peers(&mut module, needs);

    Ok((module, exercised_genes))
}

/// Functions that call each other are written under their names, so each of an imported group gets one, also if nothing names it here: its own
/// in the module it comes from, or the next free one like it.
fn name_peers(module: &mut Module, needs: Needs) {
    let named: BTreeSet<NodeId> = module.aliases.values().copied().collect();
    for (name, id) in needs.peers.iter().filter(|(_, id)| !named.contains(id)) {
        let numbered = (2..).map(|n| format!("{name}_{n}"));
        let mut names = std::iter::once(name.clone()).chain(numbered);
        if let Some(free) = names.find(|name| !module.aliases.contains_key(name)) {
            module.aliases.insert(free, *id);
        }
    }
}

/// The loop of a combinator would need the effects of its step, and nobody can write them there.
fn check_steps(mb: &ModuleBuilder, own: &[RawNode], module: &Module) -> Result<(), Diagnostic> {
    let mut effects: BTreeMap<&str, &Effects> = BTreeMap::new();
    for (name, id) in &module.aliases {
        effects.extend(module.nodes.get(id).map(|n| (name.as_str(), &n.effects)));
    }
    effects.extend(
        own.iter()
            .filter_map(|n| Some((n.bind.as_deref()?, &n.effects))),
    );
    let node = |id: &NodeId| module.nodes.get(id).map(|n| &n.effects);
    let used = |op: &RawInstOp| -> Effects {
        let callee = match op {
            RawInstOp::Resolved(op) => return effect_of(op).into_iter().collect(),
            RawInstOp::Call(RawCallTarget::Alias(name), _) => effects.get(name.as_str()).copied(),
            RawInstOp::Call(RawCallTarget::Node(id), _) => node(id),
            RawInstOp::Call(..) => None,
        };
        callee.cloned().unwrap_or_default()
    };
    for step in &mb.steps {
        let arms = mb.synthesized_combinators.get(&step.callee);
        let has: Effects = match arms.and_then(|n| n.body.as_ref()) {
            Some(body) => {
                let insts = body.blocks.iter().flat_map(|b| &b.insts);
                insts.flat_map(|i| used(&i.op)).collect()
            }
            None => {
                let id = step.callee.strip_prefix('#').map(NodeId::from_hex);
                let of = match id {
                    Some(id) => id.ok().and_then(|id| node(&id)),
                    None => effects.get(step.callee.as_str()).copied(),
                };
                of.cloned().unwrap_or_default()
            }
        };
        if has.is_empty() {
            continue;
        }
        let (op, has) = (&step.operator, crate::ir::effect_names(&has).join(", "));
        let message = if step.written.is_empty() {
            format!("the arms of '{op}' have to be without effects, and here they have {has}: let them give a value, such as a list of lines, and use it afterwards")
        } else {
            format!("the step of '{op}' has to be without effects, and '{}' has {has}: write the loop as a function that calls itself", step.written)
        };
        return Err(coded_err("E_EFFECT", step.span, message));
    }
    Ok(())
}

/// The effect that an instruction itself has.
fn effect_of(op: &InstOp) -> Option<Effect> {
    Some(match op {
        InstOp::Emit(_) => Effect::IoOut,
        InstOp::ClockNow => Effect::Clock,
        InstOp::RandI64 => Effect::Rand,
        InstOp::FsRead(_) => Effect::FsRead,
        InstOp::NetCall(..) => Effect::Net,
        InstOp::FsWrite(..) | InstOp::FsRename(..) | InstOp::FsRemove(_) => Effect::FsWrite,
        _ => return None,
    })
}

/// The names that a node calls: its own for a call of itself, and `?` for a hole, which can become any call.
fn called_names(node: &RawNode) -> Vec<&str> {
    let own = node.bind.as_deref().unwrap_or_default();
    [&node.dec, &node.pre, &node.post, &node.body]
        .into_iter()
        .flatten()
        .flat_map(|region| region.blocks.iter().flat_map(|b| &b.insts))
        .filter_map(|inst| match &inst.op {
            RawInstOp::Call(RawCallTarget::Alias(name), _) => Some(name.as_str()),
            RawInstOp::Call(RawCallTarget::SelfNode | RawCallTarget::Scc(_), _) => Some(own),
            RawInstOp::Resolved(InstOp::Hole { .. }) => Some("?"),
            _ => None,
        })
        .collect()
}

/// A measure is compared when its function calls itself, directly or through others. Any other would be read by nobody.
fn check_measures(
    nodes: &[RawNode],
    concrete: &[FnTemplate],
    generics: &BTreeMap<String, FnTemplate>,
) -> Result<(), Diagnostic> {
    let own = |n: &RawNode| n.bind.clone().unwrap_or_default();
    let mut suspects = nodes
        .iter()
        .filter(|n| n.dec.is_some() && !called_names(n).contains(&own(n).as_str()))
        .peekable();
    if suspects.peek().is_none() {
        return Ok(());
    }
    let calls: BTreeMap<String, Vec<&str>> =
        nodes.iter().map(|n| (own(n), called_names(n))).collect();
    for node in suspects {
        let name = own(node);
        let mut seen: BTreeSet<&str> = BTreeSet::new();
        let mut open = called_names(node);
        let mut returns = false;
        while let Some(next) = open.pop() {
            returns |= next == name || next == "?";
            if seen.insert(next) {
                open.extend(calls.get(next).into_iter().flatten());
            }
        }
        if returns {
            continue;
        }
        // An instance is called `function$types`.
        let source = concrete.iter().find(|f| f.name == name).or_else(|| {
            let of = |g: &&FnTemplate| name.starts_with(&format!("{}$", g.name));
            generics.values().filter(of).max_by_key(|g| g.name.len())
        });
        if let Some((f, dec)) = source.and_then(|f| Some((f, f.dec.as_ref()?))) {
            return Err(syntax_err(
                dec.span(),
                format!(
                    "'{}' doesn't call itself, so nothing compares its measure '~'",
                    f.name
                ),
            ));
        }
    }
    Ok(())
}

/// Whether the function reads its parameter, in its body, a contract or its measure.
fn reads_param(node: &RawNode, index: u32) -> bool {
    let param = Operand::Param(index);
    let regions = [&node.body, &node.pre, &node.post, &node.dec];
    let mut blocks = regions.into_iter().flatten().flat_map(|r| &r.blocks);
    blocks.any(|b| {
        b.inv.as_ref() == Some(&param)
            || b.dec.as_ref() == Some(&param)
            || b.term.operands().contains(&&param)
            || b.insts.iter().any(|i| match &i.op {
                RawInstOp::Resolved(op) => op.operands().contains(&&param),
                RawInstOp::Call(_, args) => args.contains(&param),
            })
    })
}

/// A fold runs its step on the initial value unless the list is empty, so it requires "the list is
/// empty, or the step's precondition holds for the initial value". It gets no precondition if the
/// step has none, or has one about the element, which nothing here can promise for a whole list.
/// The first position that `foldi` hands to its step is 0.
/// `toolchain/compact.bfc` does the same, and both must build the same program ids.
fn fold_precondition(fold: &RawNode, nodes: &[RawNode]) -> Option<RawRegion> {
    let name = fold.bind.as_ref()?;
    let indexed = name.starts_with("__comb.foldi.");
    if !indexed && !name.starts_with("__comb.fold.") {
        return None;
    }
    let step = fold.body.as_ref()?.blocks.iter().find_map(|b| {
        b.insts.iter().find_map(|i| match &i.op {
            RawInstOp::Call(RawCallTarget::Alias(step), _) => Some(step),
            _ => None,
        })
    })?;
    let pre = nodes
        .iter()
        .find(|n| n.bind.as_ref() == Some(step))?
        .pre
        .as_ref()?;

    // The step takes `(acc, element, ...rest)` or `(acc, position, element, ...rest)`, and the fold
    // `(list, initial, ...rest)`. Two registers and one block come first.
    let about_element = std::cell::Cell::new(false);
    let operand = |op: &Operand| match op {
        Operand::Param(0) => Operand::Param(1),
        Operand::Param(1) if indexed => Operand::I64(0),
        Operand::Param(i) if *i == 1 + u32::from(indexed) => {
            about_element.set(true);
            Operand::Param(1)
        }
        Operand::Param(i) if indexed => Operand::Param(i - 1),
        Operand::Reg(r) => Operand::Reg(r + 2),
        other => other.clone(),
    };
    let to = |t: &BranchTarget| BranchTarget {
        block: t.block + 1,
        args: t.args.clone(),
    };
    let block = |insts, term| RawBlock {
        params: vec![],
        is_loop: false,
        inv: None,
        dec: None,
        insts,
        term,
    };
    let jump = |block: usize| BranchTarget {
        block: block as u32,
        args: vec![],
    };
    let empty = pre.blocks.len() + 1;
    let mut blocks = vec![block(
        vec![
            RawInst {
                dst: 0,
                op: RawInstOp::Resolved(sequence_length(&fold.params[0])),
            },
            RawInst {
                dst: 1,
                op: RawInstOp::Resolved(InstOp::Gt(Operand::Reg(0), Operand::I64(0))),
            },
        ],
        Terminator::Br {
            cond: Operand::Reg(1),
            then_target: jump(1),
            else_target: jump(empty),
        },
    )];
    for b in &pre.blocks {
        let mut insts = Vec::with_capacity(b.insts.len());
        for inst in &b.insts {
            let op = match &inst.op {
                RawInstOp::Resolved(op) => RawInstOp::Resolved(op.map_operands(&operand)),
                RawInstOp::Call(RawCallTarget::SelfNode | RawCallTarget::Scc(_), _) => return None,
                RawInstOp::Call(target, args) => {
                    RawInstOp::Call(target.clone(), args.iter().map(operand).collect())
                }
            };
            insts.push(RawInst {
                dst: inst.dst + 2,
                op,
            });
        }
        let term = match b.term.map_operands(&operand) {
            Terminator::Jmp(t) => Terminator::Jmp(to(&t)),
            Terminator::Br {
                cond,
                then_target,
                else_target,
            } => Terminator::Br {
                cond,
                then_target: to(&then_target),
                else_target: to(&else_target),
            },
            Terminator::Match { scrutinee, arms } => Terminator::Match {
                scrutinee,
                arms: arms.iter().map(to).collect(),
            },
            other => other,
        };
        blocks.push(RawBlock {
            params: b.params.clone(),
            is_loop: b.is_loop,
            inv: b.inv.as_ref().map(operand),
            dec: b.dec.as_ref().map(operand),
            insts,
            term,
        });
    }
    blocks.push(block(vec![], Terminator::Ret(Operand::Bool(true))));
    (!about_element.get()).then_some(RawRegion { blocks })
}

fn lower_fn_template(
    mb: &mut ModuleBuilder,
    tmpl: &FnTemplate,
    tparams: BTreeMap<String, CType>,
    bind_name: &str,
    mono_depth: usize,
) -> Result<RawNode, Diagnostic> {
    let mut params = Vec::with_capacity(tmpl.params.len());
    for p in &tmpl.params {
        params.push(mb.tenv.resolve(&p.subst(&tparams), tmpl.span, 0)?);
    }
    let ret_ty = mb.tenv.resolve(&tmpl.ret.subst(&tparams), tmpl.span, 0)?;

    mb.tparams = tparams;
    let mut lower = |form: &Form, ty: &Type| {
        RegionBuilder::new(mb, Some(bind_name), &params, ty, mono_depth).lower_region_form(form)
    };
    let dec = tmpl
        .dec
        .as_ref()
        .map(|f| lower(f, &Type::I64))
        .transpose()?;
    let pre = tmpl
        .pre
        .as_ref()
        .map(|f| lower(f, &Type::Bool))
        .transpose()?;
    let post = tmpl.post.as_ref().map(|f| lower(f, &ret_ty)).transpose()?;
    let body = lower(&tmpl.body, &ret_ty)?;
    mb.tparams.clear();

    Ok(RawNode {
        bind: if bind_name.starts_with("unaliased#") {
            None
        } else {
            Some(bind_name.to_owned())
        },
        kind: NodeKind::Fn,
        params,
        return_type: ret_ty,
        effects: tmpl.effects.clone(),
        dec,
        pre,
        post,
        body: Some(body),
        mocks: TestMocks::default(),
    })
}

fn parse_optional_tparams(r: &mut FormReader) -> Result<Vec<String>, Diagnostic> {
    if matches!(r.peek().map(|t| &t.kind), Some(TokKind::LBracket)) {
        let Form::Bracket(items, _) = r.next_form()? else {
            unreachable!()
        };
        let mut out = Vec::with_capacity(items.len());
        for f in items {
            let Some(s) = f.as_sym() else {
                return Err(syntax_err(f.span(), "type parameter must be an identifier"));
            };
            // A lower-case spelling of a built-in type is read as that type wherever it stands.
            if !matches!(parse_angle_type_str(s, f.span())?, CType::Name(_)) {
                return Err(coded_err(
                    "E_RESERVED_NAME",
                    f.span(),
                    format!("type '{s}' is built in"),
                ));
            }
            if out.iter().any(|other| other == s) {
                return Err(syntax_err(
                    f.span(),
                    format!("type parameter '{s}' stands twice"),
                ));
            }
            out.push(s.to_owned());
        }
        Ok(out)
    } else {
        Ok(vec![])
    }
}

fn parse_optional_effects(r: &mut FormReader) -> Result<Effects, Diagnostic> {
    if r.eat_sym("eff") {
        let f = r.next_form()?;
        let items = match f {
            Form::Paren(xs, _) | Form::Bracket(xs, _) => xs,
            other => return Err(syntax_err(other.span(), "'eff' expects '(e1 e2 ...)'")),
        };
        let mut effs = Effects::new();
        for it in items {
            let Some(es) = it.as_sym() else {
                return Err(syntax_err(it.span(), "effect name must be a symbol"));
            };
            let e = match es {
                "diverge" => Effect::Diverge,
                "io.out" => Effect::IoOut,
                "fs.read" => Effect::FsRead,
                "clock" => Effect::Clock,
                "rand" => Effect::Rand,
                "net" => Effect::Net,
                "fs.write" => Effect::FsWrite,
                other => return Err(syntax_err(it.span(), format!("unknown effect '{other}'"))),
            };
            effs.insert(e);
        }
        Ok(effs)
    } else {
        Ok(Effects::new())
    }
}

fn parse_optional_mocks(r: &mut FormReader) -> Result<TestMocks, Diagnostic> {
    if !r.eat_sym("mocks") {
        return Ok(TestMocks::default());
    }
    let form = r.next_form()?;
    let Form::Paren(entries, _) = form else {
        return Err(syntax_err(
            form.span(),
            "'mocks' expects '((clock ...) (rand ...) ...)'",
        ));
    };
    let mut mocks = TestMocks::default();
    for ent in entries {
        let (kv, esp) = match ent {
            Form::Paren(kv, esp) if !kv.is_empty() => (kv, esp),
            _ => return Err(syntax_err(ent.span(), "mock entry must be '(kind ...)'")),
        };
        let Some(kind) = kv[0].as_sym() else {
            return Err(syntax_err(esp, "mock kind must be a symbol"));
        };
        if (kind == "clock" && mocks.clock.is_some()) || (kind == "rand" && mocks.rand.is_some()) {
            return Err(syntax_err(
                esp,
                format!("'{kind}' stands twice in one 'mocks'"),
            ));
        }
        match kind {
            "clock" => {
                let mut vals = Vec::new();
                for v in &kv[1..] {
                    let n = v
                        .as_sym()
                        .and_then(parse_compact_i64_literal)
                        .ok_or_else(|| syntax_err(v.span(), "clock mock expects i64"))?;
                    vals.push(n);
                }
                mocks.clock = Some(vals);
            }
            "rand" => {
                let mut vals = Vec::new();
                for v in &kv[1..] {
                    let n = v
                        .as_sym()
                        .and_then(parse_compact_i64_literal)
                        .ok_or_else(|| syntax_err(v.span(), "rand mock expects i64"))?;
                    vals.push(n);
                }
                mocks.rand = Some(vals);
            }
            "fs" | "net" => {
                let (map, absent) = if kind == "fs" {
                    (&mut mocks.fs, "a file that doesn't exist")
                } else {
                    (&mut mocks.net, "an address that doesn't answer")
                };
                if kv.len() == 1 {
                    return Err(syntax_err(
                        esp,
                        format!("an empty '{kind}' mock counts as none: for {absent} name another one, ({kind} (\"other\" b\"\"))"),
                    ));
                }
                for pair in &kv[1..] {
                    let p = match pair {
                        Form::Paren(p, _) if p.len() == 2 => p,
                        _ => {
                            return Err(syntax_err(
                                pair.span(),
                                format!("{kind} mock expects '(key b\"...\")'"),
                            ))
                        }
                    };
                    let Form::Str(k, _) = &p[0] else {
                        return Err(syntax_err(
                            p[0].span(),
                            format!("{kind} mock key must be string"),
                        ));
                    };
                    let Form::Bytes(b, _) = &p[1] else {
                        return Err(syntax_err(
                            p[1].span(),
                            format!("{kind} mock value must be b\"...\""),
                        ));
                    };
                    if map.insert(k.clone(), b.clone()).is_some() {
                        return Err(syntax_err(
                            p[0].span(),
                            format!("{kind} mock has the key '{k}' twice"),
                        ));
                    }
                }
            }
            other => return Err(syntax_err(esp, format!("unknown mock kind '{other}'"))),
        }
    }
    Ok(mocks)
}

// ============================================================================
// 7. Lossless `.bf` -> `.bfc` Compact Disassembler (`module_to_compact_wire`)
// ============================================================================

pub fn format_compact_type(ty: &Type) -> String {
    match ty.canonicalize() {
        Type::Unit => "u".to_owned(),
        Type::Bool => "b".to_owned(),
        Type::I64 => "i".to_owned(),
        Type::Bytes => "y".to_owned(),
        Type::Str => "s".to_owned(),
        Type::Unknown => "u".to_owned(),
        Type::List(t) => format!("[{}]", format_compact_type(&t)),
        Type::Map(k, v) => format!(
            "{{{} {}}}",
            format_compact_type(&k),
            format_compact_type(&v)
        ),
        Type::Tuple(ts) => {
            let parts: Vec<String> = ts.iter().map(format_compact_type).collect();
            format!("(* {})", parts.join(" "))
        }
        Type::Sum(ts) => {
            let parts: Vec<String> = ts.iter().map(format_compact_type).collect();
            format!("(+ {})", parts.join(" "))
        }
    }
}

fn escape_compact_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for ch in s.chars() {
        match ch {
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\\' => out.push_str("\\\\"),
            '"' => out.push_str("\\\""),
            '\0' => out.push_str("\\0"),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn format_compact_operand(op: &Operand) -> String {
    match op {
        Operand::Unit => "()".to_owned(),
        Operand::Bool(b) => b.to_string(),
        Operand::I64(n) => n.to_string(),
        Operand::Param(i) => format!("${i}"),
        Operand::Ret => "$ret".to_owned(),
        Operand::BlockParam(i) => format!("^{i}"),
        Operand::Reg(i) => format!("%{i}"),
    }
}

fn compact_op_head(op: &InstOp) -> &'static str {
    match op {
        InstOp::Add(_, _) => "+",
        InstOp::Sub(_, _) => "-",
        InstOp::Mul(_, _) => "*",
        InstOp::Div(_, _) => "/",
        InstOp::Mod(_, _) => "%",
        InstOp::Neg(_) => "neg",
        InstOp::WAdd(_, _) => "w+",
        InstOp::WSub(_, _) => "w-",
        InstOp::WMul(_, _) => "w*",
        InstOp::BitAnd(_, _) => "band",
        InstOp::BitOr(_, _) => "bor",
        InstOp::BitXor(_, _) => "bxor",
        InstOp::Shl(_, _) => "<<",
        InstOp::Shr(_, _) => ">>",
        InstOp::UShr(_, _) => ">>>",
        InstOp::Eq(_, _) => "==",
        InstOp::Ne(_, _) => "!=",
        InstOp::Lt(_, _) => "<",
        InstOp::Le(_, _) => "<=",
        InstOp::Gt(_, _) => ">",
        InstOp::Ge(_, _) => ">=",
        InstOp::Not(_) => "!",
        InstOp::And(_, _) => "&",
        InstOp::Or(_, _) => "|",
        other => other.opcode_name(),
    }
}

fn format_inst_rhs(
    inst: &Inst,
    module: &Module,
    node: &Node,
    inline_map: &BTreeMap<u32, String>,
) -> String {
    let fmt_op = |o: &Operand| -> String {
        if let Operand::Reg(r) = o {
            if let Some(expr) = inline_map.get(r) {
                return expr.clone();
            }
        }
        format_compact_operand(o)
    };
    match &inst.op {
        InstOp::ConstStr(s) => {
            if !inline_map.is_empty() {
                escape_compact_str(s)
            } else {
                format!("const_str {}", escape_compact_str(s))
            }
        }
        InstOp::ConstBytes(b) => {
            if !inline_map.is_empty() {
                format!("b\"{}\"", bytes_to_hex(b))
            } else {
                format!("const_bytes b\"{}\"", bytes_to_hex(b))
            }
        }
        InstOp::Proj(idx, a) => format!("proj {idx} {}", fmt_op(a)),
        InstOp::Inj(idx, ty, a) => {
            format!("inj {idx} {} {}", format_compact_type(ty), fmt_op(a))
        }
        InstOp::ListNew(ty) => format!("list_new {}", format_compact_type(ty)),
        InstOp::ListOf(ty, ops) => {
            let mut parts = vec![format!("list {}", format_compact_type(ty))];
            for o in ops {
                parts.push(fmt_op(o));
            }
            parts.join(" ")
        }
        InstOp::MapNew(k, v) => {
            format!(
                "map_new {} {}",
                format_compact_type(k),
                format_compact_type(v)
            )
        }
        InstOp::Call(target, ops) => {
            let mut parts = Vec::with_capacity(2 + ops.len());
            match target {
                CallTarget::SelfNode => parts.push("call_self".to_owned()),
                CallTarget::Scc(idx) => {
                    let peer = node.scc_members.get(*idx as usize);
                    match peer.and_then(|id| module.primary_alias(id)) {
                        Some(name) => parts.push(format!("@{name}")),
                        None => parts.push(format!("call_scc {idx}")),
                    }
                }
                CallTarget::Node(id) => match module.primary_alias(id) {
                    Some(name) => parts.push(format!("@{name}")),
                    None => parts.push(format!("#{id}")),
                },
            }
            for o in ops {
                parts.push(fmt_op(o));
            }
            parts.join(" ")
        }
        InstOp::Hole { hole_id, ty, hints } => {
            let mut parts = vec![format!("hole {hole_id} {}", format_compact_type(ty))];
            for h in hints {
                parts.push(fmt_op(h));
            }
            parts.join(" ")
        }
        other => {
            let head = compact_op_head(other);
            let ops = other.operands();
            if ops.is_empty() {
                head.to_owned()
            } else {
                let mut parts = Vec::with_capacity(1 + ops.len());
                parts.push(head.to_owned());
                for o in ops {
                    parts.push(fmt_op(o));
                }
                parts.join(" ")
            }
        }
    }
}

/// Attempts to fold a single-block straight-line region into a zero-register algebraic `.bfc`
/// expression whenever doing so preserves exact left-to-right instruction evaluation order!
fn try_fold_single_block_expr(region: &Region, module: &Module, node: &Node) -> Option<String> {
    if region.blocks.len() != 1 {
        return None;
    }
    let b = &region.blocks[0];
    if !b.params.is_empty() || b.is_loop || b.inv.is_some() || b.dec.is_some() {
        return None;
    }
    let Terminator::Ret(ret_op) = &b.term else {
        return None;
    };
    if b.insts.is_empty() {
        return Some(format_compact_operand(ret_op));
    }

    // Count register uses across instructions and `Ret(ret_op)`
    let mut use_counts: BTreeMap<u32, usize> = BTreeMap::new();
    for inst in &b.insts {
        for o in inst.op.operands() {
            if let Operand::Reg(r) = o {
                *use_counts.entry(*r).or_insert(0) += 1;
            }
        }
    }
    if let Operand::Reg(r) = ret_op {
        *use_counts.entry(*r).or_insert(0) += 1;
    }

    // Stack-based post-order tree simulation: a stack of unconsumed evaluated registers/statements.
    // Every `inst` must consume the top `k` register operands on the stack in exact left-to-right order!
    let mut pending_stack: Vec<u32> = Vec::new();
    let mut top_stmts: Vec<String> = Vec::new();
    let mut drops_a_value = false;
    // Beside a function of this module with the name of the operator, an expression would have to say which of the two is meant.
    let is_own = |head: &str| {
        let own = module.aliases.get(head).and_then(|id| {
            let is_shown = module.primary_alias(id) == Some(head);
            module.nodes.get(id).filter(|_| is_shown)
        });
        own.is_some_and(|own| !std::ptr::eq(own, node))
    };
    let mut expr_map: BTreeMap<u32, String> = BTreeMap::new();
    expr_map.insert(u32::MAX, String::new()); // non-empty sentinel for `ConstStr`/`ConstBytes` literal mode

    for inst in &b.insts {
        let reg_operands: Vec<u32> = inst
            .op
            .operands()
            .into_iter()
            .filter_map(|o| match o {
                Operand::Reg(r) => Some(*r),
                _ => None,
            })
            .collect();
        for &r in &reg_operands {
            if use_counts.get(&r).copied() != Some(1) {
                return None;
            }
        }
        if pending_stack.len() < reg_operands.len() {
            return None;
        }
        let split_at = pending_stack.len() - reg_operands.len();
        if pending_stack[split_at..] != reg_operands[..] {
            return None;
        }
        pending_stack.truncate(split_at);

        let rendered = match &inst.op {
            InstOp::ConstStr(_) | InstOp::ConstBytes(_) => {
                format_inst_rhs(inst, module, node, &expr_map)
            }
            _ => format!("({})", format_inst_rhs(inst, module, node, &expr_map)),
        };
        let head = rendered.trim_start_matches('(').split([' ', ')']).next();
        if head.is_some_and(is_own) {
            return None;
        }

        let uses = use_counts.get(&inst.dst).copied().unwrap_or(0);
        if uses == 0 {
            // Only fold 0-use instructions into `(do ...)` if `pending_stack` is currently empty!
            if !pending_stack.is_empty() {
                return None;
            }
            drops_a_value |= !matches!(inst.op, InstOp::Emit(_) | InstOp::Assert(_));
            top_stmts.push(rendered);
        } else if uses == 1 {
            expr_map.insert(inst.dst, rendered);
            pending_stack.push(inst.dst);
        } else {
            return None;
        }
    }

    let final_expr = match ret_op {
        Operand::Reg(r) => {
            if pending_stack.as_slice() != [*r] {
                return None;
            }
            expr_map.remove(r)?
        }
        other => {
            if !pending_stack.is_empty() {
                return None;
            }
            format_compact_operand(other)
        }
    };

    if top_stmts.is_empty() {
        Some(final_expr)
    } else if drops_a_value {
        // `do` refuses to throw a value away, unless it is bound to `_`.
        let bound: Vec<String> = top_stmts.iter().map(|s| format!("(_ {s})")).collect();
        Some(format!("(let ({}) {final_expr})", bound.join(" ")))
    } else if is_own("do") {
        None
    } else {
        top_stmts.push(final_expr);
        Some(format!("(do {})", top_stmts.join(" ")))
    }
}

fn format_compact_branch_target(t: &BranchTarget) -> String {
    if t.args.is_empty() {
        format!("b{}", t.block)
    } else {
        let mut parts = vec![format!("b{}", t.block)];
        for a in &t.args {
            parts.push(format_compact_operand(a));
        }
        format!("({})", parts.join(" "))
    }
}

fn format_compact_region(region: &Region, module: &Module, node: &Node) -> String {
    if let Some(folded) = try_fold_single_block_expr(region, module, node) {
        return folded;
    }
    let empty_inline = BTreeMap::new();
    let mut b_strs = Vec::with_capacity(region.blocks.len());
    for (idx, b) in region.blocks.iter().enumerate() {
        let p_str: Vec<String> = b.params.iter().map(format_compact_type).collect();
        let mut header = format!("(b{idx} ({})", p_str.join(" "));
        if b.is_loop {
            header.push_str(" loop");
        }
        if let Some(inv) = &b.inv {
            header.push_str(&format!(" inv={}", format_compact_operand(inv)));
        }
        if let Some(dec) = &b.dec {
            header.push_str(&format!(" dec={}", format_compact_operand(dec)));
        }
        for inst in &b.insts {
            header.push_str(&format!(
                " (%{} {})",
                inst.dst,
                format_inst_rhs(inst, module, node, &empty_inline)
            ));
        }
        let term_s = match &b.term {
            Terminator::Ret(op) => format!("(ret {})", format_compact_operand(op)),
            Terminator::Jmp(t) => format!("(jmp {})", format_compact_branch_target(t)),
            Terminator::Br {
                cond,
                then_target,
                else_target,
            } => format!(
                "(br {} {} {})",
                format_compact_operand(cond),
                format_compact_branch_target(then_target),
                format_compact_branch_target(else_target)
            ),
            Terminator::Match { scrutinee, arms } => {
                let arm_s: Vec<String> = arms.iter().map(format_compact_branch_target).collect();
                format!(
                    "(match {} {})",
                    format_compact_operand(scrutinee),
                    arm_s.join(" ")
                )
            }
            Terminator::Trap(r) => format!("(trap {})", escape_compact_str(r)),
        };
        header.push(' ');
        header.push_str(&term_s);
        header.push(')');
        b_strs.push(header);
    }
    format!("(cfg {})", b_strs.join(" "))
}

/// `module_to_compact_wire`, read again: a text that is no `.bfc` or gives another program is refused.
pub fn module_to_compact_source(module: &Module) -> Result<String, Vec<Diagnostic>> {
    match module_to_compact_text(module)? {
        (text, None) => Ok(text),
        (_, Some(why)) => Err(vec![Diagnostic::error(
            "E_SOURCE_IDENTITY",
            format!("this program can't be written in .bfc: {why}"),
        )]),
    }
}

/// `module_to_compact_wire`, and why that text isn't a source of the module, if so.
pub fn module_to_compact_text(
    module: &Module,
) -> Result<(String, Option<String>), Vec<Diagnostic>> {
    let refuse = |why: String| vec![Diagnostic::error("E_SOURCE_IDENTITY", why)];
    let functions = module.aliases.keys().map(|name| (name, name == "self"));
    for (name, is_self) in std::iter::once((&module.name, false)).chain(functions) {
        let one_word = lex_compact(name).is_ok_and(|toks| {
            matches!(toks.as_slice(), [Tok { kind: TokKind::Sym(word), .. }] if word == name)
        });
        if !one_word || is_self || name.starts_with("unaliased#") {
            return Err(refuse(format!(
                "the name '{name}' can't be written in .bfc"
            )));
        }
    }
    let text = module_to_compact_wire(module);
    let lack = match decode_compact_wire(text.as_bytes()) {
        Err(errors) => errors.first().map(|e| e.message.clone()),
        Ok(again) => (again.program_id() != module.program_id() || again.name != module.name)
            .then(|| "its text gives another program".to_owned()),
    };
    Ok((text, lack))
}

/// Emits canonical, token-minimal `.bfc` compact wire representation of `module`
/// that re-assembles bit-for-bit identically back to `module` (`program_id` preserved).
pub fn module_to_compact_wire(module: &Module) -> String {
    let mut lines = Vec::new();
    lines.push(format!("module {}", module.name));
    let mut emitted_primary = BTreeSet::new();

    for (id, node) in &module.nodes {
        let primary = module.primary_alias(id);
        let bind_label = match primary {
            Some(a) => {
                emitted_primary.insert(a.to_owned());
                a.to_owned()
            }
            None => format!("unaliased#{id}"),
        };
        let eff_s = if node.effects.is_empty() {
            String::new()
        } else {
            format!(" eff({})", effect_names(&node.effects).join(" "))
        };
        match node.kind {
            NodeKind::Fn => {
                let ps: Vec<String> = node.params.iter().map(format_compact_type).collect();
                let mut decl = format!(
                    "fn {bind_label} ({}) -> {}{eff_s}",
                    ps.join(" "),
                    format_compact_type(&node.return_type)
                );
                if let Some(dec) = &node.dec {
                    decl.push_str(&format!(" ~ {}", format_compact_region(dec, module, node)));
                }
                if let Some(pre) = &node.pre {
                    decl.push_str(&format!(" ? {}", format_compact_region(pre, module, node)));
                }
                if let Some(post) = &node.post {
                    decl.push_str(&format!(" ! {}", format_compact_region(post, module, node)));
                }
                if let Some(body) = &node.body {
                    decl.push_str(&format!(" = {}", format_compact_region(body, module, node)));
                }
                lines.push(decl);
            }
            NodeKind::Test => {
                let mut mocks_s = String::new();
                if !node.mocks.is_empty() {
                    let mut parts = Vec::new();
                    if let Some(c) = &node.mocks.clock {
                        let ns: Vec<String> = c.iter().map(ToString::to_string).collect();
                        parts.push(format!("(clock {})", ns.join(" ")));
                    }
                    if let Some(r) = &node.mocks.rand {
                        let ns: Vec<String> = r.iter().map(ToString::to_string).collect();
                        parts.push(format!("(rand {})", ns.join(" ")));
                    }
                    if !node.mocks.fs.is_empty() {
                        let fs_p: Vec<String> = node
                            .mocks
                            .fs
                            .iter()
                            .map(|(k, v)| {
                                format!("({} b\"{}\")", escape_compact_str(k), bytes_to_hex(v))
                            })
                            .collect();
                        parts.push(format!("(fs {})", fs_p.join(" ")));
                    }
                    if !node.mocks.net.is_empty() {
                        let net_p: Vec<String> = node
                            .mocks
                            .net
                            .iter()
                            .map(|(k, v)| {
                                format!("({} b\"{}\")", escape_compact_str(k), bytes_to_hex(v))
                            })
                            .collect();
                        parts.push(format!("(net {})", net_p.join(" ")));
                    }
                    mocks_s = format!(" mocks({})", parts.join(" "));
                }
                let body_s = node
                    .body
                    .as_ref()
                    .map(|b| format_compact_region(b, module, node))
                    .unwrap_or_else(|| "()".to_owned());
                lines.push(format!("test {bind_label}{eff_s}{mocks_s} = {body_s}"));
            }
        }
    }

    for (alias, target_id) in &module.aliases {
        if !emitted_primary.contains(alias) {
            lines.push(format!("alias {alias} = #{target_id}"));
        }
    }

    lines.join("\n") + "\n"
}

/// Counts structural/lexical tokens using the manuscript's uniform tokenizer across V1 JSON,
/// V2 `.bf2.json`, and `.bfc` compact wire representations.
pub fn count_wire_tokens(text: &str) -> usize {
    let bytes = text.as_bytes();
    let mut pos = 0usize;
    let mut count = 0usize;
    while pos < bytes.len() {
        let b = bytes[pos];
        if is_space(b) {
            pos += 1;
            continue;
        }
        if b == b';' {
            while pos < bytes.len() && bytes[pos] != b'\n' {
                pos += 1;
            }
            continue;
        }
        if matches!(
            b,
            b'{' | b'}' | b'[' | b']' | b'(' | b')' | b':' | b',' | b'"'
        ) {
            count += 1;
            pos += 1;
            continue;
        }
        count += 1;
        while pos < bytes.len()
            && !is_space(bytes[pos])
            && !matches!(
                bytes[pos],
                b'{' | b'}' | b'[' | b']' | b'(' | b')' | b':' | b',' | b'"' | b';'
            )
        {
            pos += 1;
        }
    }
    count
}
