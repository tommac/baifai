//! `raise fail(text, i)`, where `fail` returns an exception.
//!
//! Exceptions are no values here. A function whose every `return` makes one, and whose every use is
//! a `raise`, raises it itself instead: `return Bad(i)` becomes `raise Bad(i)`, and the caller calls.
//!
//! A function that only ever gets a caught exception for one of its parameters, as in
//! `except ValueError as e: return report(e)`, takes the three parts of one instead.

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

/// The parts of a caught exception: its kind, whether the runtime made it, and what it holds.
pub const PARTS: [&str; 3] = ["$k", "$i", "$m"];

/// The arguments or parameters between the bracket that opens at `i` and the one that closes it.
fn items(t: &Toks, i: usize) -> Vec<(usize, usize)> {
    let (end, mut r, mut from, mut k) = (closed(t, i) - 1, Vec::new(), i + 1, i + 1);
    while k < end {
        if matches!(t[k].0, Tok::Op("(" | "[" | "{")) {
            k = closed(t, k);
            continue;
        }
        if op(t, k, ",") {
            r.push((from, k));
            from = k + 1;
        }
        k += 1;
    }
    if from < end {
        r.push((from, end));
    }
    r
}

/// Is the name at `at` the exception of the handler around it?
fn is_caught(t: &Toks, at: usize) -> bool {
    (0..at).any(|i| {
        let mut k = i;
        while word(t, i) == "except" && k < at && !op(t, k, ":") {
            k += 1;
        }
        k > i + 1 && word(t, k - 2) == "as" && word(t, k - 1) == word(t, at) && at < block_end(t, i)
    })
}

/// A parameter that may stand for a caught exception.
struct Given {
    /// The `def`, the end of its block, and the parameter.
    from: usize,
    end: usize,
    at: usize,
    /// What the calls hand over for it.
    args: Vec<usize>,
}

/// Every parameter whose arguments are names, in functions that are only ever called.
fn candidates(t: &Toks) -> Vec<Given> {
    let mut all = Vec::new();
    for i in 0..t.len() {
        if word(t, i) != "def" || !op(t, i + 2, "(") {
            continue;
        }
        let (f, end) = (word(t, i + 1), block_end(t, i));
        let params = items(t, i + 2);
        let uses = (0..t.len()).filter(|k| *k != i + 1 && word(t, *k) == f);
        let calls: Option<Vec<_>> = uses
            .map(|k| {
                let call = op(t, k + 1, "(") && !op(t, k - 1, ".");
                let args = call.then(|| items(t, k + 1))?;
                (args.len() == params.len()).then_some(args)
            })
            .collect();
        let Some(calls) = calls.filter(|c| !c.is_empty()) else {
            continue;
        };
        for (j, p) in params.iter().enumerate() {
            let n = word(t, p.0);
            let changed = (p.1..end)
                .any(|k| word(t, k) == n && (op(t, k + 1, "=") || word(t, k - 1) == "for"));
            let single = |a: &(usize, usize)| a.1 == a.0 + 1 && !word(t, a.0).is_empty();
            if !changed && single(p) && calls.iter().all(|c| single(&c[j])) {
                all.push(Given {
                    from: i,
                    end,
                    at: p.0,
                    args: calls.iter().map(|c| c[j].0).collect(),
                });
            }
        }
    }
    all
}

/// Functions that only get caught exceptions for a parameter take the parts of one.
pub fn pass_parts(t: Toks) -> Toks {
    if !t
        .iter()
        .any(|x| matches!(&x.0, Tok::Name(n) if n == "except"))
    {
        return t;
    }
    let mut all = candidates(&t);
    loop {
        // Handed over by a handler, or by a function that was given it.
        let fits = |a: &usize| {
            let inside = |g: &Given| g.from < *a && *a < g.end && word(&t, g.at) == word(&t, *a);
            is_caught(&t, *a) || all.iter().any(inside)
        };
        let keep: Vec<bool> = all.iter().map(|g| g.args.iter().all(fits)).collect();
        if keep.iter().all(|k| *k) {
            break;
        }
        let mut keep = keep.into_iter();
        all.retain(|_| keep.next() == Some(true));
    }
    let split: BTreeSet<usize> = all
        .iter()
        .flat_map(|g| g.args.iter().copied().chain([g.at]))
        .collect();
    let mut out = Toks::new();
    for (k, (x, line)) in t.into_iter().enumerate() {
        match &x {
            Tok::Name(n) if split.contains(&k) => {
                for (z, part) in PARTS.iter().enumerate() {
                    if z > 0 {
                        out.push((Tok::Op(","), line));
                    }
                    out.push((Tok::Name(format!("{n}{part}")), line));
                }
            }
            _ => out.push((x, line)),
        }
    }
    out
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
