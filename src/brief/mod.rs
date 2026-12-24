//! `!brief`: BAIFAI in the spelling language models already know.
//!
//! The surface accepts everyday Python (functions, closures, comprehensions, f-strings, `try`) and
//! drops what a static compiler can work out: `def`, a final `return`, imports, `nonlocal`, type
//! annotations and termination effects. It lowers to the existing v2 instructions, so the guest
//! compiler, checker and VM need nothing new. See docs/BRIEF.md.

#![allow(clippy::type_complexity, clippy::boxed_local)]

mod alias;
mod apply;
mod dynamic;
mod infer;
mod lower;
mod parse;
mod regex;
mod split;
mod sugar;
mod values;
pub mod view;

use crate::diagnostic::Diagnostic;
use crate::ir::Module;
use crate::wire::{integrate_raw_nodes, RawNode};
use infer::{Infer, Ty};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug)]
pub struct Fail {
    pub line: u32,
    pub msg: String,
}
pub type Res<T> = Result<T, Fail>;

pub(crate) fn err<T>(line: u32, msg: impl Into<String>) -> Res<T> {
    Err(Fail {
        line,
        msg: msg.into(),
    })
}

/// All that a writer of `!brief` programs needs to know.
pub const GUIDE: &str = "\
Programs are ordinary Python: FILE.bfc holds functions, classes, constants and imports from the
standard library. No floats. These two commands are all you need:
  baifai edit FILE.bfc       saves the functions on standard input, creating the file if there is
                             none, and prints the results of `>>> f(1)` lines that follow them
  baifai view FILE.bfc NAME  prints a function and everything it needs
Everything else here is for other formats";

/// The first line decides: `!brief NAME`.
pub fn is_brief(src: &str) -> bool {
    src.trim_start().starts_with("!brief")
}

struct Unit {
    /// Text beyond ASCII can occur, so positions in strings count characters.
    wide: bool,
    defaults: BTreeMap<String, bool>,
    funs: Vec<parse::Fun>,
    info: Vec<sugar::Info>,
}

/// How a program is compiled: with static types, with types at run time, and then with functions
/// as values too.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Mode {
    Static,
    Dynamic,
    Values,
}

fn front(src: &str, first_line: u32, mode: Mode) -> Res<Unit> {
    let dynamic = mode != Mode::Static;
    let mut p = parse::Parser::new(src, first_line)?;
    p.values = mode == Mode::Values;
    let wide = p.wide();
    if let Some((c, l)) = p.odd_space() {
        return err(
            l,
            format!("the space U+{:04X} is not supported in text", c as u32),
        );
    }
    p.reserved()?;
    p.module()?;
    let mut funs = p.funs;
    prelude(&mut funs, &mut p.ids)?;
    if mode == Mode::Values {
        for f in &mut funs {
            apply::getters(&mut f.body, &mut p.ids);
        }
        values::convert(&mut funs, &mut p.ids)?;
    }
    apply::apply(&mut funs, &mut p.ids, &p.tables)?;
    let mut s = sugar::Sugar::new(p.ids, &mut funs, p.tables, dynamic)?;
    for f in &mut funs {
        s.body(f)?;
    }
    let kinds = p.kinds;
    let mut globals = if dynamic {
        dynamic::rewrite(&mut funs, s.ids())?
    } else {
        sugar::Names::new()
    };
    if kinds {
        globals.extend(["$k", "$i", "$m"].map(str::to_owned));
    }
    let info = sugar::resolve(&mut funs, &globals)?;
    let mut shared: BTreeMap<usize, BTreeSet<String>> = BTreeMap::new();
    for i in &info {
        shared
            .entry(i.root)
            .or_default()
            .extend(i.captures.iter().cloned());
    }
    for (f, i) in funs.iter_mut().zip(&info) {
        split::split(f, &shared[&i.root]);
    }
    Ok(Unit {
        wide,
        funs,
        info,
        defaults: s.defaults,
    })
}

/// Adds the functions of small standard modules that a program calls.
fn prelude(funs: &mut Vec<parse::Fun>, ids: &mut usize) -> Res<()> {
    let calls = |f: &parse::Fun| {
        let mut names = BTreeSet::new();
        sugar::visit(&f.body, &mut |e| {
            if let parse::K::Call(n, ..) = &e.k {
                names.insert(n.clone());
            }
        });
        names
    };
    let of = |n: &str| {
        ["html_", "textwrap_"].iter().find_map(|m| {
            n.strip_prefix(m)
                .map(|r| format!("{}.{r}", m.trim_end_matches('_')))
        })
    };
    // `s.splitlines(True)` keeps the ends.
    for f in funs.iter_mut() {
        sugar::walk_stmts_mut(&mut f.body, &mut |e| {
            if let parse::K::Meth(s, m, xs, ks) = &mut e.k {
                let keep = xs
                    .first()
                    .or(ks.first().map(|k| &k.1))
                    .is_some_and(|x| matches!(x.k, parse::K::Bool(true)));
                if m == "splitlines" && keep {
                    e.k = parse::K::Call("textwrap.lines_".into(), vec![(**s).clone()], vec![]);
                }
            }
        });
    }
    let mut need: Vec<String> = funs
        .iter()
        .flat_map(calls)
        .filter(|n| n.starts_with("html.") || n.starts_with("textwrap."))
        .collect();
    if need.is_empty() {
        return Ok(());
    }
    let mut p = parse::Parser::new(include_str!("prelude.py"), 1)?;
    p.ids = *ids;
    p.module()?;
    *ids = p.ids;
    for f in &mut p.funs {
        f.name = of(&f.name).unwrap_or(std::mem::take(&mut f.name));
        sugar::walk_stmts_mut(&mut f.body, &mut |e| {
            if let parse::K::Call(n, ..) = &mut e.k {
                if let Some(m) = of(n) {
                    *n = m;
                }
            }
        });
    }
    let mut done = BTreeSet::new();
    while let Some(n) = need.pop() {
        if !done.insert(n.clone()) {
            continue;
        }
        let Some(k) = p.funs.iter().position(|f| f.name == n) else {
            return err(0, format!("'{n}' is not available"));
        };
        let f = p.funs.swap_remove(k);
        need.extend(
            calls(&f)
                .into_iter()
                .filter(|c| c.starts_with("html.") || c.starts_with("textwrap.")),
        );
        funs.push(f);
    }
    Ok(())
}

/// Library functions, compiled once per set of argument types that a module uses.
pub(crate) struct Library {
    unit: std::rc::Rc<Unit>,
    pub(crate) wide: bool,
    done: BTreeMap<String, Ty>,
    nodes: Vec<(RawNode, bool, BTreeSet<String>)>,
}

impl Library {
    fn new(wide: bool) -> Res<Self> {
        let mut text = include_str!("lib.brief").to_owned();
        if wide {
            // Functions of the second file replace those of the first.
            let new = include_str!("lib_wide.brief");
            let name = |l: &str| l.split('(').next().unwrap_or("").to_owned();
            let top = |l: &&str| !l.starts_with([' ', '#']) && !l.is_empty();
            let names: BTreeSet<String> = new.lines().filter(top).map(name).collect();
            let mut keep = true;
            text = text
                .lines()
                .filter(|l| {
                    if top(l) {
                        keep = !names.contains(&name(l));
                    }
                    keep
                })
                .fold(String::new(), |a, l| a + l + "\n")
                + new;
        }
        Ok(Self {
            wide,
            unit: std::rc::Rc::new(front(&text, 1, Mode::Static)?),
            done: BTreeMap::new(),
            nodes: Vec::new(),
        })
    }
    pub(crate) fn instance(
        &mut self,
        name: &str,
        args: &[Ty],
        ret: Option<&Ty>,
    ) -> Res<(String, Ty)> {
        let alias = format!(
            "__brief.{}.{}",
            &name[1..],
            args.iter()
                .chain(ret)
                .map(mangle)
                .collect::<Vec<_>>()
                .join(".")
        );
        if let Some(t) = self.done.get(&alias) {
            return Ok((alias, t.clone()));
        }
        let unit = self.unit.clone();
        let i = unit
            .funs
            .iter()
            .position(|f| f.name == name)
            .expect("library function");
        let mut inf = Infer::new(&unit.funs, &unit.info);
        inf.one(i, args, ret)?;
        let ret = inf.full(&inf.rets[i]);
        self.done.insert(alias.clone(), ret.clone());
        let mut names: Vec<String> = unit.funs.iter().map(|f| f.name.clone()).collect();
        names[i].clone_from(&alias);
        let node = lower::Lower::new(&unit.funs, &unit.info, &inf, self, &names, i).node()?;
        self.nodes.push(node);
        Ok((alias, ret))
    }
}

fn mangle(t: &Ty) -> String {
    match t {
        Ty::Int | Ty::V(_) => "i".into(),
        Ty::Bool => "b".into(),
        Ty::Str => "s".into(),
        Ty::Bytes => "y".into(),
        Ty::Unit => "u".into(),
        Ty::Tup(ts) => format!("t{}{}", ts.len(), ts.iter().map(mangle).collect::<String>()),
        Ty::List(t) => format!("l{}", mangle(t)),
        Ty::Set(t) => format!("e{}", mangle(t)),
        Ty::Map(k, v, f) => format!(
            "{}{}{}",
            if *f == infer::YES { "d" } else { "m" },
            mangle(k),
            mangle(v)
        ),
        Ty::Q(f, t) => format!("{}{}", if *f == infer::YES { "o" } else { "" }, mangle(t)),
        Ty::Match => "r".into(),
    }
}

/// Compiles a `!brief` source file to a linked module.
pub fn compile(src: &str) -> Result<Module, Diagnostic> {
    build(src)
        .map_err(|e| {
            let at = if e.line > 0 {
                format!("line {}: ", e.line)
            } else {
                String::new()
            };
            Diagnostic::error("E_BRIEF", format!("{at}{}", e.msg)).detail("line", e.line)
        })?
        .map_err(|mut d| d.remove(0))
}

/// Splits lines such as `>>> f(1)` with their `...` lines from the definitions around them.
pub fn prompts(text: &str) -> (String, Vec<String>) {
    let (mut code, mut calls) = (String::new(), Vec::<String>::new());
    let mut open = false;
    for l in text.lines() {
        let rest = |p: &str| l.strip_prefix(p).map(|r| r.strip_prefix(' ').unwrap_or(r));
        if let Some(r) = rest(">>>") {
            calls.push(r.to_owned());
            open = true;
        } else if let (true, Some(r)) = (open, rest("...")) {
            let last = calls.last_mut().unwrap();
            last.push('\n');
            last.push_str(r);
        } else {
            open = false;
            code.push_str(l);
            code.push('\n');
        }
    }
    (code, calls)
}

/// Runs statements after the definitions of a source file, as Python's prompt would: every
/// expression prints its value or the exception it ends with. A step that does not compile says
/// so in its place, and the others still run.
pub fn session(src: &str, steps: &[String], max_steps: usize) -> Result<String, Diagnostic> {
    session_wide(src, steps, max_steps).map(|r| r.0)
}
type Wide = (String, Option<String>);
/// As `session`. Where the steps left 64 bits, also the source that computes beyond them.
pub fn session_wide(src: &str, steps: &[String], max_steps: usize) -> Result<Wide, Diagnostic> {
    // Deep recursion of the program is recursion of the VM. It must reach the VM's own limit, which
    // reports an error, before it reaches the end of the stack, which ends the process.
    const STACK: usize = 1 << 30;
    std::thread::scope(|scope| {
        std::thread::Builder::new()
            .stack_size(STACK)
            .spawn_scoped(scope, || run_session(src, steps, max_steps))
            .expect("a thread for the session")
            .join()
            .unwrap_or_else(|panic| std::panic::resume_unwind(panic))
    })
}

fn run_session(src: &str, steps: &[String], max_steps: usize) -> Result<Wide, Diagnostic> {
    let out = session_once(src, steps, max_steps)?;
    // Static types stop at 64 bits. Types at run time go on as Python does.
    let head = src.trim_start().lines().next().unwrap_or("");
    if out.contains("error: E_OVERFLOW") && head.split_whitespace().count() < 3 {
        let wide = src.replacen(head, &format!("{head} dynamic"), 1);
        if let Ok(out) = session_once(&wide, steps, max_steps) {
            return Ok((out, Some(wide)));
        }
    }
    Ok((out, None))
}
fn session_once(src: &str, steps: &[String], max_steps: usize) -> Result<String, Diagnostic> {
    use crate::vm::{run_selected_tests, VmConfig};
    use std::fmt::Write;
    let program = |lines: &[String]| {
        format!(
            "{}\ndef shown_():\n{} return True\ntest shown_t:shown_()\n",
            src.trim_end(),
            lines.concat()
        )
    };
    // A mark before every step tells which one ended the run.
    const MARK: &str = "\u{1}";
    // Written as it is: an escape would say that the program may hold text beyond ASCII.
    let marked = |text: String| format!(" print(\"{MARK}\")\n{text}");
    let mut lines: Vec<String> = steps.iter().map(|s| marked(step(s))).collect();
    let mut module = match compile(&program(&lines)) {
        Ok(m) => m,
        Err(all) => {
            compile(src)?;
            for k in 0..lines.len() {
                if let Err(d) = compile(&program(&lines[..=k])) {
                    let why = d
                        .message
                        .split_once(": ")
                        .filter(|x| x.0.starts_with("line "))
                        .map_or(d.message.as_str(), |x| x.1);
                    lines[k] = marked(format!(" print({:?})\n", format!("error: {why}")));
                }
            }
            compile(&program(&lines)).map_err(|_| all)?
        }
    };
    let mut config = VmConfig::pure_default().with_io(true);
    config.max_steps = max_steps;
    config.max_depth = 4000;
    config.lean = true;
    loop {
        let node = module.resolve_node("shown_t").expect("the test just added");
        let only = BTreeSet::from([node.id]);
        let result = run_selected_tests(&module, &config, Some(&only)).remove(0);
        let mut out: String = result
            .output
            .lines()
            .filter(|l| !l.is_empty() && *l != MARK)
            .fold(String::new(), |a, l| a + l + "\n");
        let Some(d) = result.diagnostic else {
            return Ok(out);
        };
        let why = match d.message.rsplit_once("trap: ") {
            Some((_, "E_UNSUPPORTED_CHARACTER")) => {
                "this value or character is not supported here".into()
            }
            Some((_, "E_FLOAT")) => "no floats: scale to integers".into(),
            Some((_, why)) => why.to_owned(),
            None if d.message.starts_with("call depth") => {
                format!("RecursionError: {}", d.message)
            }
            None => format!("{}: {}", d.code, d.message),
        };
        // Run again without the step that ended the run, so that the ones after it count too.
        let at = result.output.lines().filter(|l| *l == MARK).count();
        if at > 0 && at < lines.len() {
            lines[at - 1] = marked(format!(" print({:?})\n", format!("error: {why}")));
            if let Ok(m) = compile(&program(&lines)) {
                module = m;
                continue;
            }
        }
        writeln!(out, "error: {why}").unwrap();
        return Ok(out);
    }
}
fn step(s: &str) -> String {
    let s = s.trim_end();
    let word = s
        .split(|c: char| !(c.is_alphanumeric() || c == '_'))
        .next()
        .unwrap_or("");
    let left = s.split(['=', '(', '"', '\'']).next().unwrap_or("");
    let sets = !word.is_empty()
        && s[left.len()..].starts_with('=')
        && !s[left.len()..].starts_with("==")
        && !left.ends_with(['<', '>', '!']);
    if sets
        || matches!(
            word,
            "for" | "while" | "if" | "del" | "assert" | "import" | "from" | "print" | "try"
        )
    {
        s.lines().fold(String::new(), |a, l| a + " " + l + "\n")
    } else {
        let s = s.replace('\n', " ");
        format!(" try:print(repr(({s})))\n except Exception as shown_e:print(shown_e.__str__)\n")
    }
}

fn untyped(body: &str, line: u32) -> Res<Vec<RawNode>> {
    lowered(body, line, Mode::Dynamic).or_else(|_| lowered(body, line, Mode::Values))
}

fn build(src: &str) -> Res<Result<Module, Vec<Diagnostic>>> {
    let skipped = src.len() - src.trim_start().len();
    let first = 1 + src[..skipped].matches('\n').count() as u32;
    let src = &src[skipped..];
    let (head, body) = src.split_once('\n').unwrap_or((src, ""));
    // `!brief NAME dynamic` skips static types, and `!brief NAME static` says why they do not fit.
    let mut words = head["!brief".len()..].split_whitespace();
    let (name, mode) = (words.next().unwrap_or("m"), words.next().unwrap_or(""));
    // Static types first. What they cannot describe runs on values that carry their types.
    let nodes = if mode == "dynamic" {
        untyped(body, first + 1)?
    } else {
        match lowered(body, first + 1, Mode::Static) {
            Ok(nodes) => {
                let mut module = Module::new(name.to_owned());
                if integrate_raw_nodes(&mut module, nodes).is_ok()
                    && crate::check::check_module(&module, &mut crate::cache::CheckCache::new(None))
                        .is_empty()
                {
                    return Ok(Ok(module));
                }
                untyped(body, first + 1)?
            }
            Err(why) if mode == "static" => return Err(why),
            Err(_) => untyped(body, first + 1)?,
        }
    };
    let mut module = Module::new(name.to_owned());
    Ok(integrate_raw_nodes(&mut module, nodes).map(|_| module))
}

fn lowered(body: &str, line: u32, mode: Mode) -> Res<Vec<RawNode>> {
    let dynamic = mode != Mode::Static;
    let unit = front(body, line, mode)?;
    let mut inf = Infer::new(&unit.funs, &unit.info);
    inf.defaults.clone_from(&unit.defaults);
    inf.all()?;
    if let (false, Some(l)) = (dynamic, alias::clash(&unit.funs, &unit.info, &inf)) {
        return err(l, "two names share an object that changes here");
    }
    // Nested functions are named after their parents.
    let mut names: Vec<String> = Vec::new();
    for f in &unit.funs {
        let n = f
            .parent
            .map_or(f.name.clone(), |p| format!("{}.{}", names[p], f.name));
        let n = if names.contains(&n) {
            format!("{n}.{}", names.len())
        } else {
            n
        };
        names.push(n);
    }
    let mut lib = Library::new(unit.wide)?;
    let mut nodes = Vec::new();
    for i in 0..unit.funs.len() {
        nodes.push(lower::Lower::new(&unit.funs, &unit.info, &inf, &mut lib, &names, i).node()?);
    }
    nodes.append(&mut lib.nodes);
    // An effect of a callee is an effect of its callers.
    loop {
        let known: BTreeMap<String, crate::ir::Effects> = nodes
            .iter()
            .map(|n| (n.0.bind.clone().unwrap(), n.0.effects.clone()))
            .collect();
        let mut moved = false;
        for (n, _, calls) in &mut nodes {
            for c in calls.iter() {
                for e in known.get(c).into_iter().flatten() {
                    moved |= n.effects.insert(*e);
                }
            }
        }
        if !moved {
            break;
        }
    }
    Ok(nodes.into_iter().map(|n| n.0).collect())
}
