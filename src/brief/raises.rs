//! `raise fail(text, i)`, where `fail` returns an exception.
//!
//! Exceptions are no values here. A function whose every `return` makes one, and whose every use is
//! a `raise`, raises it itself instead: `return Bad(i)` becomes `raise Bad(i)`, and the caller calls.

use super::{block_end, Tok};
use std::collections::BTreeSet;

type Toks = Vec<(Tok, u32)>;

fn word(t: &Toks, i: usize) -> &str {
    match t.get(i) {
        Some((Tok::Name(n), _)) => n,
        _ => "",
    }
}
fn op(t: &Toks, i: usize, o: &str) -> bool {
    matches!(t.get(i), Some((Tok::Op(p), _)) if *p == o)
}
fn ends(t: &Toks, i: usize) -> bool {
    matches!(
        t.get(i),
        None | Some((Tok::Newline | Tok::End | Tok::Op(";"), _))
    )
}
/// The position after the bracket that opens at `i`.
fn closed(t: &Toks, mut i: usize) -> usize {
    let mut depth = 0;
    while i < t.len() {
        match t[i].0 {
            Tok::Op("(" | "[" | "{") => depth += 1,
            Tok::Op(")" | "]" | "}") => depth -= 1,
            _ => {}
        }
        i += 1;
        if depth == 0 {
            break;
        }
    }
    i
}

/// `classes` are the classes of the program with their bases.
pub fn rewrite(t: Toks, classes: &[(String, String)]) -> Toks {
    let exception = |n: &str| {
        let mut n = n;
        for _ in 0..=classes.len() {
            match classes.iter().find(|c| c.0 == n) {
                Some(c) => n = &c.1,
                None => return n.ends_with("Error") || n.ends_with("Exception"),
            }
        }
        false
    };
    // Tokens to change to `raise`, to leave out, and to follow with `; raise AssertionError`.
    let (mut turn, mut drop, mut after) = (BTreeSet::new(), BTreeSet::new(), BTreeSet::new());
    'next: for i in 0..t.len() {
        if word(&t, i) != "def" || word(&t, i + 1).is_empty() {
            continue;
        }
        let (f, end) = (word(&t, i + 1), block_end(&t, i));
        let mut returns = Vec::new();
        for j in i + 2..end {
            match word(&t, j) {
                "def" | "lambda" | "yield" => continue 'next,
                "return" => {
                    let made = exception(word(&t, j + 1)) && op(&t, j + 2, "(");
                    if !made || !ends(&t, closed(&t, j + 2)) {
                        continue 'next;
                    }
                    returns.push(j);
                }
                _ => {}
            }
        }
        let (mut raise, mut tail, mut calls) = (Vec::new(), Vec::new(), Vec::new());
        for k in (0..t.len()).filter(|k| *k != i + 1 && word(&t, *k) == f) {
            let member = k > 1 && op(&t, k - 1, ".") && !word(&t, k - 2).is_empty();
            let start = if member { k - 2 } else { k };
            if start == 0 || word(&t, start - 1) != "raise" || !op(&t, k + 1, "(") {
                continue 'next;
            }
            let mut z = closed(&t, k + 1);
            calls.push(z - 1);
            if word(&t, z) == "from" && !word(&t, z + 1).is_empty() {
                tail.extend([z, z + 1]);
                z += 2;
            }
            if !ends(&t, z) {
                continue 'next;
            }
            raise.push(start - 1);
        }
        if !returns.is_empty() && !raise.is_empty() {
            turn.extend(returns);
            drop.extend(raise.into_iter().chain(tail));
            after.extend(calls);
        }
    }
    if turn.is_empty() {
        return t;
    }
    let mut out = Toks::new();
    for (i, (x, line)) in t.into_iter().enumerate() {
        if turn.contains(&i) {
            out.push((Tok::Name("raise".into()), line));
        } else if !drop.contains(&i) {
            out.push((x, line));
        }
        if after.contains(&i) {
            out.push((Tok::Op(";"), line));
            out.push((Tok::Name("raise".into()), line));
            out.push((Tok::Name("AssertionError".into()), line));
        }
    }
    out
}
