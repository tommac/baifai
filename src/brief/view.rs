//! Source views for language models: the part of a `!brief` file that a function depends on, and
//! edits that name only the functions that changed.
//!
//! Every call in BAIFAI is static: nothing can be patched, imported or looked up by name while a
//! program runs. So the definitions reachable from a function are all the code that can affect it.

use super::{err, Res};
use std::collections::BTreeSet;

/// One logical line: columns of indentation and the text without optional spaces.
#[derive(Clone, Debug)]
struct Line {
    depth: usize,
    text: String,
}
/// A definition or statement of the module level.
#[derive(Debug)]
struct Chunk {
    names: BTreeSet<String>,
    uses: BTreeSet<String>,
    lines: Vec<Line>,
    /// Bytes in the source.
    from: usize,
    to: usize,
}

const BLOCKS: [&str; 14] = [
    "if", "elif", "else", "for", "while", "try", "except", "finally", "with", "def", "class",
    "match", "case", "test",
];

fn word(c: char) -> bool {
    c.is_alphanumeric() || c == '_'
}
fn first(s: &str) -> &str {
    &s[..s.find(|c| !word(c)).unwrap_or(s.len())]
}
/// `name(…):` starts a function without `def`.
fn function(s: &str) -> Option<&str> {
    let s = s.strip_prefix("def ").unwrap_or(s);
    let n = first(s);
    if n.is_empty() || BLOCKS.contains(&n) || !s[n.len()..].starts_with('(') {
        return None;
    }
    let (mut open, mut quote) = (0, None);
    for (i, c) in s.char_indices().skip(n.chars().count()) {
        match (quote, c) {
            (Some(q), _) if q == c => quote = None,
            (Some(_), _) => {}
            (None, '"' | '\'') => quote = Some(c),
            (None, '(' | '[' | '{') => open += 1,
            (None, ')' | ']' | '}') => {
                open -= 1;
                if open == 0 {
                    let rest = &s[i + 1..];
                    return (rest.starts_with(':') && !rest.starts_with(":=")
                        || rest.starts_with("->"))
                    .then_some(n);
                }
            }
            _ => {}
        }
    }
    None
}
fn block(s: &str) -> bool {
    s.starts_with('@')
        || BLOCKS.contains(&first(s)) && !s[first(s).len()..].starts_with(['=', '.', ',', '['])
        || function(s).is_some()
}

/// Splits source into logical lines. Comments go; strings stay as they are.
fn lines(src: &str) -> Res<Vec<(Line, usize, usize, BTreeSet<String>)>> {
    let b: Vec<(usize, char)> = src.char_indices().collect();
    let (mut out, mut i, mut line) = (Vec::new(), 0, 1u32);
    while i < b.len() {
        let (from, at, mut column) = (b[i].0, line, 0);
        while i < b.len() && matches!(b[i].1, ' ' | '\t') {
            column += 1;
            i += 1;
        }
        let (mut text, mut open, mut gap, mut names) =
            (String::new(), 0i32, false, BTreeSet::new());
        while i < b.len() {
            let c = b[i].1;
            if c == '\n' {
                line += 1;
                i += 1;
                if open > 0 {
                    gap = true;
                    continue;
                }
                break;
            }
            if c == '\\' && b.get(i + 1).is_some_and(|x| x.1 == '\n') {
                line += 1;
                i += 2;
                gap = true;
                continue;
            }
            if c == '#' {
                while i < b.len() && b[i].1 != '\n' {
                    i += 1;
                }
                continue;
            }
            if c.is_whitespace() {
                gap = true;
                i += 1;
                continue;
            }
            let last = text.chars().last();
            let mut token = String::new();
            if word(c) {
                while i < b.len() && word(b[i].1) {
                    token.push(b[i].1);
                    i += 1;
                }
            }
            let quote = b.get(i).map(|x| x.1).filter(|q| matches!(q, '"' | '\''));
            let prefix = token.is_empty()
                || token.len() < 3 && token.chars().all(|c| "rbfuRBFU".contains(c));
            if let (Some(q), true) = (quote, prefix) {
                let formatted = token.to_lowercase().contains('f');
                let long = b.get(i + 1).is_some_and(|x| x.1 == q)
                    && b.get(i + 2).is_some_and(|x| x.1 == q);
                let n = if long { 3 } else { 1 };
                let start = i;
                i += n;
                loop {
                    let Some(&(_, c)) = b.get(i) else {
                        return err(at, "unclosed string");
                    };
                    if c == '\\' {
                        line += u32::from(b.get(i + 1).is_some_and(|x| x.1 == '\n'));
                        i += 2;
                        continue;
                    }
                    if c == q && (0..n).all(|k| b.get(i + k).is_some_and(|x| x.1 == q)) {
                        i += n;
                        break;
                    }
                    if c == '\n' {
                        if !long {
                            return err(at, "unclosed string");
                        }
                        line += 1;
                    }
                    i += 1;
                }
                let body: String = b[start..i].iter().map(|x| x.1).collect();
                if formatted {
                    names.extend(
                        body.split(|c| !word(c))
                            .filter(|w| !w.is_empty())
                            .map(str::to_owned),
                    );
                }
                token.push_str(&body);
            } else if token.is_empty() {
                token.push(c);
                i += 1;
                match c {
                    '(' | '[' | '{' => open += 1,
                    ')' | ']' | '}' => open -= 1,
                    _ => {}
                }
            } else {
                names.insert(token.clone());
            }
            let next = token.chars().next().unwrap();
            // A space stays between two words, and after a word or string before a string or word.
            let wordy = |c: char| word(c) || c == '"' || c == '\'';
            if gap && last.is_some_and(|l| wordy(l) && wordy(next)) {
                text.push(' ');
            }
            gap = false;
            text.push_str(&token);
        }
        let to = b.get(i).map_or(src.len(), |x| x.0);
        if !text.is_empty() {
            out.push((
                Line {
                    depth: column,
                    text,
                },
                from,
                to,
                names,
            ));
        }
    }
    Ok(out)
}

fn chunks(src: &str) -> Res<Vec<Chunk>> {
    let mut out: Vec<Chunk> = Vec::new();
    let mut hold = false;
    for (l, from, to, names) in lines(src)? {
        let goes_on =
            l.depth > 0 || hold || matches!(first(&l.text), "elif" | "else" | "except" | "finally");
        hold = l.depth == 0 && l.text.starts_with('@');
        if let (true, Some(c)) = (goes_on, out.last_mut()) {
            if c.names.is_empty() && l.depth == 0 {
                c.names.extend(defined(&l.text, &names));
            }
            c.uses.extend(names);
            c.lines.push(l);
            c.to = to;
        } else {
            out.push(Chunk {
                names: if hold {
                    BTreeSet::new()
                } else {
                    defined(&l.text, &names)
                },
                uses: names,
                lines: vec![l],
                from,
                to,
            });
        }
    }
    // A statement that is not a definition may change anything it mentions.
    for c in &mut out {
        let head = c
            .lines
            .iter()
            .find(|l| !l.text.starts_with('@'))
            .map_or("", |l| &l.text);
        if function(head).is_none()
            && block(head)
            && !matches!(first(head), "test" | "class" | "def")
        {
            c.names = c.uses.clone();
        }
    }
    Ok(out)
}

/// The names a line at module level defines or changes.
fn defined(s: &str, names: &BTreeSet<String>) -> BTreeSet<String> {
    let one = |n: &str| BTreeSet::from([n.to_owned()]);
    if let Some(n) = function(s) {
        return one(n);
    }
    match first(s) {
        "test" => return BTreeSet::new(),
        // Only a new name says more than the module it comes from.
        "import" | "from" => {
            let words: Vec<&str> = s.split(|c| !word(c)).collect();
            return words
                .windows(2)
                .filter(|w| w[0] == "as")
                .map(|w| w[1].to_owned())
                .collect();
        }
        "class" | "def" => return one(first(s[first(s).len()..].trim_start())),
        _ => {}
    }
    // `a=…`, `a,b=…`, `a:int=…`, `a[k]=…`, `a.append(…)`
    let mut open = 0;
    let mut end = None;
    for (i, c) in s.char_indices() {
        match c {
            '(' | '[' | '{' => open += 1,
            ')' | ']' | '}' => open -= 1,
            '=' if open == 0 => {
                end = Some(i);
                break;
            }
            _ => {}
        }
    }
    let left = &s[..end.unwrap_or(s.len())];
    left.split(|c| !word(c))
        .filter(|w| names.contains(*w))
        .map(str::to_owned)
        .collect()
}

/// Lays lines out with as few characters as the grammar allows.
fn dense(ls: &[Line]) -> String {
    // Depth of nesting instead of columns.
    let mut stack: Vec<usize> = vec![];
    let mut v: Vec<(usize, String, bool)> = Vec::new();
    for (i, l) in ls.iter().enumerate() {
        while stack.last().is_some_and(|d| *d > l.depth) {
            stack.pop();
        }
        if stack.last() != Some(&l.depth) {
            stack.push(l.depth);
        }
        let depth = stack.len() - 1;
        // A documentation string is a string on its own that is not the value of its block.
        let alone = l.text.starts_with(['"', '\'']) && string_only(&l.text);
        if alone && ls.get(i + 1).is_some_and(|n| n.depth == l.depth) {
            continue;
        }
        let compound = block(&l.text);
        match v.last_mut() {
            Some((d, t, false)) if *d == depth && !compound => {
                t.push(';');
                t.push_str(&l.text);
            }
            _ => v.push((depth, l.text.clone(), compound)),
        }
    }
    // A block of simple statements goes behind its head.
    let mut out = String::new();
    let mut i = 0;
    while i < v.len() {
        let (d, t, _) = &v[i];
        out.push_str(&" ".repeat(*d));
        out.push_str(t);
        let simple = v.get(i + 1).is_some_and(|n| n.0 == d + 1 && !n.2)
            && v.get(i + 2).is_none_or(|n| n.0 <= *d);
        if t.ends_with(':') && simple {
            out.push_str(&v[i + 1].1);
            i += 1;
        }
        out.push('\n');
        i += 1;
    }
    out
}
fn string_only(s: &str) -> bool {
    let q = s.chars().next().unwrap();
    let n = if s.starts_with(&q.to_string().repeat(3)) {
        3
    } else {
        1
    };
    let body = &s[n..];
    let mut escaped = false;
    for (i, c) in body.char_indices() {
        if escaped {
            escaped = false;
        } else if c == '\\' {
            escaped = true;
        } else if body[i..].starts_with(&q.to_string().repeat(n)) {
            return i + n == body.len();
        }
    }
    false
}

fn header(src: &str) -> usize {
    if super::is_brief(src) {
        src.find('\n').map_or(src.len(), |i| i + 1)
    } else {
        0
    }
}

/// The definitions that `names` can reach, in source order, laid out densely. No names: all of them.
/// The last line lists what the rest of the file still uses of them.
pub fn view(src: &str, names: &[String]) -> Res<String> {
    let cs = chunks(&src[header(src)..])?;
    let known: BTreeSet<&String> = cs.iter().flat_map(|c| &c.names).collect();
    let mut want: BTreeSet<String> = BTreeSet::new();
    let mut todo: Vec<String> = if names.is_empty() {
        known.iter().map(|n| (*n).clone()).collect()
    } else {
        names.to_vec()
    };
    for n in &todo {
        if !known.contains(n) {
            return err(
                0,
                format!(
                    "no definition of '{n}': there are {}",
                    known
                        .iter()
                        .map(|s| s.as_str())
                        .collect::<Vec<_>>()
                        .join(", ")
                ),
            );
        }
    }
    let mut taken = vec![false; cs.len()];
    while let Some(n) = todo.pop() {
        if !known.contains(&n) || !want.insert(n.clone()) {
            continue;
        }
        for (c, t) in cs
            .iter()
            .zip(&mut taken)
            .filter(|(c, _)| c.names.contains(&n))
        {
            *t = true;
            todo.extend(c.uses.iter().cloned());
        }
    }
    let mut out = String::new();
    for (c, _) in cs.iter().zip(&taken).filter(|(_, t)| **t) {
        out.push_str(&dense(&c.lines));
    }
    let mut shared: Vec<String> = Vec::new();
    for (c, _) in cs
        .iter()
        .zip(&taken)
        .filter(|(c, t)| **t && !c.names.iter().any(|n| names.contains(n)))
    {
        for n in &c.names {
            let by: Vec<&str> = cs
                .iter()
                .zip(&taken)
                .filter(|(o, t)| !**t && o.uses.contains(n))
                .filter_map(|(o, _)| o.names.first().map(String::as_str))
                .collect();
            if !by.is_empty() {
                shared.push(format!("{n} by {}", by.join(",")));
            }
        }
    }
    if !shared.is_empty() && !names.is_empty() {
        out.push_str(&format!("# also used: {}\n", shared.join("; ")));
    }
    Ok(out)
}

/// Puts `def f(self)` that stands alone into its class. Gives the new source and the rest of the change.
/// The class is the one that has the method already, or else the only one of the file.
fn methods(src: &str, change: &str) -> Res<(String, String)> {
    let mut src = src.to_owned();
    let text = &change[header(change)..];
    let mut rest = String::new();
    for n in chunks(text)? {
        let mine = &text[n.from..n.to];
        let h = head(&n);
        let name = h.strip_prefix("def ").map_or("", first);
        let own = h.get(4 + name.len()..).is_some_and(|x| {
            x.strip_prefix("(self")
                .is_some_and(|x| x.starts_with([',', ')']))
        });
        let base = header(&src);
        let cs = chunks(&src[base..])?;
        let top = cs.iter().any(|c| function(&head(c)) == Some(name));
        if name.is_empty() || !own || top {
            rest.push_str(mine);
            continue;
        }
        // Classes with a body of their own lines, and where the method is.
        let mut found = Vec::new();
        for c in cs.iter().filter(|c| first(&head(c)) == "class") {
            let ls = lines(&src[base + c.from..base + c.to])?;
            let Some(k) = ls.iter().position(|l| first(&l.0.text) == "class") else {
                continue;
            };
            let Some(depth) = ls.get(k + 1).map(|l| l.0.depth).filter(|d| *d > 0) else {
                continue;
            };
            let at = ls.iter().position(|l| {
                l.0.depth == depth
                    && l.0.text.starts_with("def ")
                    && function(&l.0.text) == Some(name)
            });
            let place = at.map(|at| {
                let mut a = at;
                while ls[a - 1].0.depth == depth && ls[a - 1].0.text.starts_with('@') {
                    a -= 1;
                }
                let z = (at + 1..ls.len()).find(|i| ls[*i].0.depth <= depth);
                (ls[a].1, ls[z.unwrap_or(ls.len()) - 1].2)
            });
            let end = ls[ls.len() - 1].2;
            found.push((base + c.from, depth, place, end));
        }
        if found.iter().any(|f| f.2.is_some()) {
            found.retain(|f| f.2.is_some());
        }
        let [(from, depth, place, end)] = found[..] else {
            rest.push_str(mine);
            continue;
        };
        // Only the starts of logical lines move: text in quotes stays as it is.
        let mut body = String::new();
        let mut done = 0;
        for l in lines(mine)? {
            // Comments between them move too.
            for x in mine[done..l.1].split_inclusive('\n') {
                if !x.trim().is_empty() {
                    body.push_str(&" ".repeat(depth));
                }
                body.push_str(x);
            }
            body.push_str(&" ".repeat(depth));
            body.push_str(&mine[l.1..l.2]);
            done = l.2;
        }
        body.push_str(&mine[done..]);
        let body = ended(body.trim_start_matches('\n'));
        let (a, z) = place.unwrap_or((end, end));
        let before = &src[..from + a];
        let line = if before.ends_with('\n') { "" } else { "\n" };
        let after = src[from + z..].trim_start_matches('\n');
        src = format!("{before}{line}{body}{after}");
    }
    Ok((src, rest))
}

/// Puts definitions into a file: one with a known name replaces the old one, others are added.
pub fn edit(src: &str, change: &str) -> Res<String> {
    let (src, change) = &methods(src, change)?;
    let base = header(src);
    let cs = chunks(&src[base..])?;
    let new = chunks(&change[header(change)..])?;
    let text = &change[header(change)..];
    let mut out = src[..base].to_owned();
    let mut used = vec![false; new.len()];
    // `del f, g` takes definitions away.
    let mut gone = BTreeSet::new();
    for (n, u) in new.iter().zip(&mut used) {
        let line = n.lines[0].text.trim().strip_prefix("del ");
        let names = |l: &str| {
            l.split(',')
                .map(|x| x.trim().to_owned())
                .collect::<Vec<_>>()
        };
        let known = |x: &String| cs.iter().any(|c| c.names.contains(x));
        if let Some(l) = line.map(names).filter(|l| l.iter().all(known)) {
            gone.extend(l);
            *u = true;
        }
    }
    let mut extra = String::new();
    let mut body: Vec<(bool, String)> = Vec::new();
    for c in &cs {
        let test = c.lines[0].text.starts_with("test ");
        let same = new.iter().position(|n| {
            !n.names.is_empty()
                && !c.names.is_empty()
                && n.names.iter().all(|x| c.names.contains(x))
                && function(&head(n)).is_some() == function(&head(c)).is_some()
        });
        match same {
            None if !c.names.is_empty() && c.names.iter().all(|x| gone.contains(x)) => {}
            Some(k) if !std::mem::replace(&mut used[k], true) => {
                body.push((test, ended(&text[new[k].from..new[k].to])))
            }
            Some(_) => {}
            None => body.push((test, ended(&src[base + c.from..base + c.to]))),
        }
    }
    for (n, _) in new.iter().zip(&used).filter(|(_, u)| !**u) {
        let import = matches!(first(&n.lines[0].text), "import" | "from");
        if !(import && src.contains(text[n.from..n.to].trim())) {
            extra.push_str(&ended(&text[n.from..n.to]));
        }
    }
    // New definitions go before the tests.
    let split = body.iter().position(|(t, _)| *t).unwrap_or(body.len());
    out.extend(body[..split].iter().map(|x| x.1.as_str()));
    out.push_str(&extra);
    out.extend(body[split..].iter().map(|x| x.1.as_str()));
    Ok(out)
}
fn head(c: &Chunk) -> String {
    c.lines
        .iter()
        .find(|l| !l.text.starts_with('@'))
        .map_or(String::new(), |l| l.text.clone())
}
fn ended(s: &str) -> String {
    format!("{}\n", s.trim_end())
}

#[cfg(test)]
mod tests {
    use super::*;
    const FILE: &str = "!brief m\nimport re\nRATE = 3  # percent\nTABLE = {'a': 1}\nTABLE['b'] = 2\n\ndef fee(x):\n    \"\"\"Doc.\"\"\"\n    return x * RATE // 100\n\ndef log(s):\n    return f\"{TABLE[s]}: {s}\"\n\ndef pay(x):\n    if x < 0:\n        return 'no  #1'\n    else:\n        y = fee(x)\n        z = y + 1\n    return z\n\ndef other(x):\n    return fee(x) if x else log(\n        'a')\ntest t: pay(5) == 1\n";
    fn names(ns: &[&str]) -> Vec<String> {
        ns.iter().map(|s| (*s).to_owned()).collect()
    }
    #[test]
    fn a_view_holds_everything_a_function_reaches() {
        let v = view(FILE, &names(&["pay"])).unwrap();
        assert_eq!(v, "RATE=3\ndef fee(x):return x*RATE//100\ndef pay(x):\n if x<0:return 'no  #1'\n else:y=fee(x);z=y+1\n return z\n# also used: fee by other\n");
        let v = view(FILE, &names(&["log"])).unwrap();
        assert!(v.contains("TABLE['b']=2") && !v.contains("fee"), "{v}");
        assert!(view(FILE, &names(&["nope"]))
            .unwrap_err()
            .msg
            .contains("there are"));
    }
    #[test]
    fn an_edit_replaces_by_name() {
        let e = edit(FILE, "def fee(x): return 0\ndef extra(): return 1\n").unwrap();
        assert!(
            e.contains("def fee(x): return 0\n") && !e.contains("x * RATE"),
            "{e}"
        );
        assert!(
            e.find("extra").unwrap() < e.find("test t").unwrap() && e.contains("'no  #1'"),
            "{e}"
        );
        assert_eq!(edit(&e, "").unwrap(), e);
    }
}
