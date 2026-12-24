//! Short cuts for the functions on untyped values of `src/brief/dynamic.brief`.
//!
//! An untyped value is a tuple: what it is, a number (or the place of a list or dictionary) and a
//! text. Adding two of them, or looking one up, takes some twenty instructions. For the usual
//! arguments, such as small integers, the result is made here; for all others, and for whatever
//! ends in an error, the function runs as it is written. Tests compare both.
//!
//! Only sessions come here, with a program that `crate::brief` has just compiled. It keeps names
//! that begin with `_d_` for the library. `fast.txt` holds the hash of each function's body, with
//! the functions it calls by name, so a change to the library turns its short cut off.

use super::{NodeId, PersistentList, RuntimeValue as V};
use crate::hash::canonical_node_bytes;
use crate::ir::{CallTarget, InstOp, Module, Node, Type};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, HashMap};
use std::rc::Rc;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Fast {
    Add,
    Append,
    At,
    Div,
    Eq,
    Find,
    Get,
    Has,
    Idx,
    In,
    Int,
    Items,
    Key,
    Le,
    Len,
    Live,
    Lt,
    Mod,
    Mul,
    New,
    Nth,
    Put,
    Repr,
    Rows,
    Seq,
    SetItem,
    Str,
    Sub,
    Truth,
}

/// The names in `fast.txt`, which are those of the library, and how many arguments each takes.
const KINDS: [(&str, Fast, usize); 29] = [
    ("_d_add", Fast::Add, 2),
    ("_d_m_append", Fast::Append, 2),
    ("_d_at", Fast::At, 2),
    ("_d_div", Fast::Div, 2),
    ("_d_eq", Fast::Eq, 2),
    ("_d_find", Fast::Find, 3),
    ("_d_m_get", Fast::Get, 3),
    ("_d_has", Fast::Has, 2),
    ("_d_idx", Fast::Idx, 2),
    ("_d_in", Fast::In, 2),
    ("_d_i", Fast::Int, 1),
    ("_d_m_items", Fast::Items, 1),
    ("_d_key", Fast::Key, 1),
    ("_d_le", Fast::Le, 2),
    ("_d_len", Fast::Len, 1),
    ("_d_live", Fast::Live, 2),
    ("_d_lt", Fast::Lt, 2),
    ("_d_mod", Fast::Mod, 2),
    ("_d_mul", Fast::Mul, 2),
    ("_d_new", Fast::New, 2),
    ("_d_nth", Fast::Nth, 2),
    ("_d_put", Fast::Put, 3),
    ("_d_repr", Fast::Repr, 1),
    ("_d_rows", Fast::Rows, 1),
    ("_d_seq", Fast::Seq, 1),
    ("_d_setitem", Fast::SetItem, 3),
    ("_d_str", Fast::Str, 1),
    ("_d_sub", Fast::Sub, 2),
    ("_d_t", Fast::Truth, 1),
];

const TABLE: &str = include_str!("fast.txt");
/// Texts up to this length are looked through without asking.
const SHORT: usize = 256;
/// Lists in lists are followed this far.
const DEPTH: usize = 40;
const HALF: i64 = 1 << 62;

const BOOL: i64 = 1;
const INT: i64 = 2;
const STR: i64 = 3;
const LIST: i64 = 4;
const TUPLE: i64 = 5;
const DICT: i64 = 6;
const SET: i64 = 7;
const ITER: i64 = 12;
const OBJECT: i64 = 14;
const DAY: i64 = 15;
const DAYS: i64 = 16;
const FLOAT: i64 = 17;

/// How the short cut for one compiled function takes its arguments and gives its result.
#[derive(Debug)]
pub(super) struct Plan {
    kind: Fast,
    lists: usize,
    dicts: usize,
    /// The type of a result that may also be an exception.
    raises: Option<Rc<Type>>,
    /// Arguments that are returned as well, after the result; they carry the state.
    back: Option<Box<[usize]>>,
    /// The type of the elements if the result is a list.
    elem: Rc<Type>,
}

fn value_type() -> Type {
    Type::Tuple(vec![Type::I64, Type::I64, Type::Str])
}
fn list_of(t: Type) -> Type {
    Type::List(Box::new(t))
}

impl Fast {
    fn result(self) -> Type {
        match self {
            Self::Put | Self::SetItem => Type::Unit,
            Self::Eq | Self::Has | Self::In | Self::Le | Self::Live | Self::Lt | Self::Truth => {
                Type::Bool
            }
            Self::Find | Self::Int | Self::Len => Type::I64,
            Self::Repr | Self::Str => Type::Str,
            Self::Key | Self::Seq => list_of(value_type()),
            Self::Rows => list_of(Type::Tuple(vec![value_type(), value_type()])),
            _ => value_type(),
        }
    }
}

thread_local! {
    static MADE: Made = Made::default();
}

/// Values that are needed all the time.
struct Made {
    empty: V,
    none: V,
    /// The type of an untyped value.
    ty: Rc<Type>,
    chars: Vec<V>,
}
impl Default for Made {
    fn default() -> Self {
        let empty = V::str(String::new());
        let one = |b: u8| V::str(char::from(b).to_string());
        Self {
            none: V::Tuple(Rc::new([V::I64(0), V::I64(0), empty.clone()])),
            chars: (0..128)
                .map(|b| V::Tuple(Rc::new([V::I64(STR), V::I64(0), one(b)])))
                .collect(),
            ty: Rc::new(value_type()),
            empty,
        }
    }
}

type Text = Rc<String>;

/// The names of the library's functions.
#[derive(Default)]
pub(super) struct Names<'a>(HashMap<NodeId, &'a str>);

impl<'a> Names<'a> {
    pub(super) fn new(module: &'a Module) -> Self {
        let known = |n: &str| n.starts_with('_');
        let all = module.aliases.iter().filter(|a| known(a.0));
        Self(all.map(|(n, id)| (*id, n.as_str())).collect())
    }
    /// The hash of what the function does itself, if all it calls has a name.
    fn body(&self, f: &Node) -> Option<String> {
        let mut own = f.clone();
        for i in own
            .body
            .iter_mut()
            .flat_map(|b| &mut b.blocks)
            .flat_map(|b| &mut b.insts)
        {
            if let InstOp::Call(to, _) = &mut i.op {
                let id = match to {
                    CallTarget::SelfNode => f.id,
                    CallTarget::Scc(i) => f.scc_members[*i as usize],
                    CallTarget::Node(id) => *id,
                };
                *to = CallTarget::Node(NodeId(Sha256::digest(self.0.get(&id)?).into()));
            }
        }
        own.scc_members.clear();
        own.effects.clear();
        let hash = NodeId(Sha256::digest(canonical_node_bytes(&own)).into());
        Some(hash.to_hex())
    }
}

fn parts(v: &V) -> (i64, i64, &Text) {
    if let V::Tuple(v) = v {
        if let [V::I64(t), V::I64(i), V::Str(s)] = &v[..] {
            return (*t, *i, s);
        }
    }
    unreachable!("checked untyped value")
}
fn number(v: &V) -> i64 {
    match v {
        V::I64(n) => *n,
        _ => unreachable!("checked i64"),
    }
}
fn items(v: &V) -> &PersistentList {
    match v {
        V::List(_, xs) => xs,
        _ => unreachable!("checked list"),
    }
}
/// An integer or truth value of 64 bits.
fn small(v: &V) -> Option<i64> {
    let (t, i, s) = parts(v);
    ((t == INT || t == BOOL) && s.is_empty()).then_some(i)
}
fn whole(i: i64) -> V {
    V::Tuple(Rc::new([
        V::I64(INT),
        V::I64(i),
        MADE.with(|m| m.empty.clone()),
    ]))
}
fn text(s: V) -> V {
    V::Tuple(Rc::new([V::I64(STR), V::I64(0), s]))
}
fn made(t: i64, i: i64) -> V {
    V::Tuple(Rc::new([
        V::I64(t),
        V::I64(i),
        MADE.with(|m| m.empty.clone()),
    ]))
}
fn at(i: i64) -> Option<usize> {
    usize::try_from(i).ok()
}
fn list(lists: &V, i: i64) -> Option<&PersistentList> {
    items(lists).get(at(i)?).map(items)
}
/// A dictionary: places by key, rows of key, value and whether it is still there.
fn dict(dicts: &V, h: i64) -> Option<(&BTreeMap<V, V>, &PersistentList)> {
    let V::Tuple(d) = items(dicts).get(at(h)?)? else {
        return None;
    };
    match &d[..2] {
        [V::Map(_, _, places), V::List(_, rows)] => Some((places, rows)),
        _ => None,
    }
}
fn index(k: i64, n: usize) -> Option<usize> {
    at(if k < 0 { k + n as i64 } else { k }).filter(|k| *k < n)
}

fn equal(a: &V, b: &V, lists: &V, depth: usize, work: &mut usize) -> Option<bool> {
    let ((t, i, s), (u, j, z)) = (parts(a), parts(b));
    let int = |t| t == INT || t == BOOL;
    *work += 1;
    if int(t) && int(u) {
        return Some(i == j && s == z);
    }
    if t == FLOAT || u == FLOAT {
        return None;
    }
    if t != u {
        return Some(false);
    }
    if t == STR {
        return Some(s == z);
    }
    if t == 0 || i == j {
        return Some(true);
    }
    if t > SET && t != 10 {
        return Some(false);
    }
    if t != LIST && t != TUPLE || depth == 0 {
        return None;
    }
    let (x, y) = (list(lists, i)?, list(lists, j)?);
    if s != z || x.len() != y.len() {
        return Some(false);
    }
    for (x, y) in x.iter().zip(y.iter()) {
        if !equal(x, y, lists, depth - 1, work)? {
            return Some(false);
        }
    }
    Some(true)
}

fn less(a: &V, b: &V, lists: &V, depth: usize, work: &mut usize) -> Option<bool> {
    if let (Some(i), Some(j)) = (small(a), small(b)) {
        return Some(i < j);
    }
    let ((t, i, s), (u, j, z)) = (parts(a), parts(b));
    *work += 1;
    if t != u || depth == 0 {
        return None;
    }
    match t {
        STR => Some(s.as_bytes() < z.as_bytes()),
        DAY | DAYS => Some(i < j),
        LIST | TUPLE => {
            let (x, y) = (list(lists, i)?, list(lists, j)?);
            for (x, y) in x.iter().zip(y.iter()) {
                if !equal(x, y, lists, depth - 1, work)? {
                    return less(x, y, lists, depth - 1, work);
                }
            }
            Some(x.len() < y.len())
        }
        _ => None,
    }
}

/// The key a value has in a dictionary: the value, or the tuple's length and then its parts.
fn key(v: &V, lists: &V, depth: usize, out: &mut Vec<V>) -> Option<()> {
    let (t, i, s) = parts(v);
    match t {
        BOOL => out.push(V::Tuple(Rc::new([
            V::I64(INT),
            V::I64(i),
            V::Str(s.clone()),
        ]))),
        TUPLE => {
            let xs = list(lists, i).filter(|_| depth > 0)?;
            out.push(made(TUPLE, xs.len() as i64));
            for x in xs.iter() {
                key(x, lists, depth - 1, out)?;
            }
        }
        0 | INT | STR | 10 | 11 | OBJECT | DAY | DAYS => out.push(v.clone()),
        _ => return None,
    }
    Some(())
}

fn floor_div(a: i64, b: i64) -> Option<(i64, i64)> {
    if b == 0 || b == -1 {
        return None;
    }
    let (q, r) = (a / b, a % b);
    let off = r != 0 && (r < 0) != (b < 0);
    Some(if off { (q - 1, r + b) } else { (q, r) })
}

fn count(s: &Text) -> Option<i64> {
    (s.len() <= SHORT).then(|| s.chars().count() as i64)
}

fn shown(v: &V, quoted: bool) -> Option<V> {
    let (t, i, s) = parts(v);
    Some(match t {
        0 => V::str("None".into()),
        BOOL => V::str(if i != 0 { "True" } else { "False" }.into()),
        INT if s.is_empty() => V::str(i.to_string()),
        STR if !quoted => V::Str(s.clone()),
        STR => {
            let plain = |b: u8| (b' '..=b'~').contains(&b) && b != b'\'' && b != b'\\';
            if !s.bytes().all(plain) {
                return None;
            }
            V::str(format!("'{s}'"))
        }
        _ => return None,
    })
}

impl Plan {
    pub(super) fn find(f: &Node, names: &Names) -> Option<Self> {
        let name = names.0.get(&f.id)?;
        let (_, kind, own) = *KINDS.iter().find(|k| k.0 == *name)?;
        let body = names.body(f)?;
        let same = |l: &str| l.split_once(' ') == Some((*name, &*body));
        if !TABLE.lines().any(same) {
            return None;
        }
        let place = |t: &Type| (own..f.params.len()).find(|i| f.params[*i] == *t);
        let lists = place(&list_of(list_of(value_type())));
        let dicts = f.params[own..].iter().position(
            |t| matches!(t, Type::List(t) if matches!(&**t, Type::Tuple(t) if t.len() == 4)),
        );
        let result = kind.result();
        let either = Type::Sum(vec![Type::Unit, result.clone()]);
        let (first, rest) = match &f.return_type {
            Type::Tuple(ts) if f.return_type != result => (&ts[0], Some(&ts[1..])),
            t => (t, None),
        };
        if *first != result && *first != either {
            return None;
        }
        let back = match rest {
            None => None,
            Some(ts) => Some(ts.iter().map(place).collect::<Option<Box<[usize]>>>()?),
        };
        let elem = match &result {
            Type::List(t) => (**t).clone(),
            _ => value_type(),
        };
        Some(Self {
            kind,
            lists: lists.unwrap_or(usize::MAX),
            dicts: dicts.map_or(usize::MAX, |d| d + own),
            raises: (*first == either).then(|| Rc::new(either.clone())),
            back,
            elem: Rc::new(elem),
        })
    }

    /// The result and the steps it counts for. If it has parts, those after the first go to `out`.
    pub(super) fn run(&self, args: &mut [V], out: &mut Vec<V>) -> Option<(Option<V>, usize)> {
        let mut work = 4;
        let r = self.result(args, &mut work)?;
        #[cfg(test)]
        tests::TAKEN.with(|t| t.borrow_mut().push(self.kind));
        let r = match &self.raises {
            None => r,
            Some(ty) => V::Sum {
                tag: 1,
                ty: ty.clone(),
                payload: Rc::new(r),
            },
        };
        let Some(back) = &self.back else {
            return Some((Some(r), work));
        };
        out.push(r);
        for i in back {
            out.push(std::mem::replace(&mut args[*i], V::Unit));
        }
        Some((None, work))
    }

    fn list(&self, xs: Vec<V>) -> V {
        V::List(self.elem.clone(), PersistentList::from_vec(xs))
    }

    fn key(&self, v: &V, lists: &V, work: &mut usize) -> Option<V> {
        let mut out = Vec::with_capacity(1);
        key(v, lists, DEPTH, &mut out)?;
        *work += out.len();
        let ty = MADE.with(|m| m.ty.clone());
        Some(V::List(ty, PersistentList::from_vec(out)))
    }

    /// The row of a dictionary that holds a key.
    fn row(&self, args: &[V], h: i64, k: &V, work: &mut usize) -> Option<Option<V>> {
        let (places, rows) = dict(&args[self.dicts], h)?;
        *work += 2;
        let q = self.key(k, &args[self.lists], work)?;
        let Some(j) = places.get(&q) else {
            return Some(None);
        };
        match rows.get(at(number(j))?)? {
            V::Tuple(row) => Some(Some(row[1].clone())),
            _ => None,
        }
    }

    fn put(&self, args: &mut [V], h: i64, k: usize, v: usize, work: &mut usize) -> Option<V> {
        dict(&args[self.dicts], h)?;
        let q = self.key(&args[k], &args[self.lists], work)?;
        *work += 6;
        let (k, v) = (args[k].clone(), args[v].clone());
        let V::List(_, dicts) = &mut args[self.dicts] else {
            return None;
        };
        let Some(V::Tuple(d)) = dicts.get_mut(at(h)?) else {
            return None;
        };
        let [V::Map(_, _, places), V::List(_, rows), ..] = &mut Rc::make_mut(d)[..] else {
            return None;
        };
        if let Some(j) = places.get(&q) {
            let V::Tuple(row) = rows.get_mut(at(number(j))?)? else {
                return None;
            };
            let row = Rc::make_mut(row);
            row[1] = v;
            row[2] = V::Bool(true);
        } else {
            let next = V::I64(rows.len() as i64);
            Rc::make_mut(places).insert(q, next);
            rows.push(V::Tuple(Rc::new([k, v, V::Bool(true)])));
        }
        Some(V::Unit)
    }

    /// Puts a new list last and returns its place.
    fn keep(&self, args: &mut [V], xs: V) -> Option<i64> {
        let V::List(_, lists) = &mut args[self.lists] else {
            return None;
        };
        lists.push(xs);
        Some(lists.len() as i64 - 1)
    }
    fn change<'v>(&self, args: &'v mut [V], h: i64) -> Option<&'v mut PersistentList> {
        let V::List(_, lists) = &mut args[self.lists] else {
            return None;
        };
        match lists.get_mut(at(h)?)? {
            V::List(_, xs) => Some(xs),
            _ => None,
        }
    }

    fn result(&self, args: &mut [V], work: &mut usize) -> Option<V> {
        let ints = |args: &[V]| Some((small(&args[0])?, small(&args[1])?));
        Some(match self.kind {
            Fast::Add => {
                if let Some((i, j)) = ints(args) {
                    let fits = |n: i64| n < HALF && n > -HALF;
                    return (fits(i) && fits(j)).then(|| whole(i + j));
                }
                let ((t, i, s), (u, j, z)) = (parts(&args[0]), parts(&args[1]));
                if t != u {
                    return None;
                }
                if t == STR {
                    *work += (s.len() + z.len()) / 64;
                    return Some(text(V::str(format!("{s}{z}"))));
                }
                if t != LIST && t != TUPLE || s != z {
                    return None;
                }
                let (s, lists) = (V::Str(s.clone()), &args[self.lists]);
                let V::List(ty, x) = items(lists).get(at(i)?)? else {
                    return None;
                };
                let (ty, mut x, y) = (ty.clone(), x.clone(), list(lists, j)?.clone());
                *work += y.len();
                for v in y.iter() {
                    x.push(v.clone());
                }
                let h = self.keep(args, V::List(ty, x))?;
                V::Tuple(Rc::new([V::I64(t), V::I64(h), s]))
            }
            Fast::Sub => {
                let (i, j) = ints(args)?;
                let fits = |n: i64| n < HALF && n > -HALF;
                (fits(i) && fits(j)).then(|| whole(i - j))?
            }
            Fast::Mul => {
                let (i, j) = ints(args)?;
                let p = i.checked_mul(j)?;
                (i > i64::MIN && j > i64::MIN && p > i64::MIN).then(|| whole(p))?
            }
            Fast::Div => {
                let (i, j) = ints(args)?;
                whole(floor_div(i, j)?.0)
            }
            Fast::Mod => {
                let (i, j) = ints(args)?;
                whole(floor_div(i, j)?.1)
            }
            Fast::Eq => {
                if let Some((i, j)) = ints(args) {
                    return Some(V::Bool(i == j));
                }
                let lists = &args[self.lists];
                V::Bool(equal(&args[0], &args[1], lists, DEPTH, work)?)
            }
            Fast::Lt => V::Bool(less(&args[0], &args[1], &args[self.lists], DEPTH, work)?),
            Fast::Le => {
                if parts(&args[0]).0 == SET {
                    return None;
                }
                V::Bool(!less(&args[1], &args[0], &args[self.lists], DEPTH, work)?)
            }
            Fast::Truth => {
                let (t, i, s) = parts(&args[0]);
                V::Bool(match t {
                    0 | BOOL | INT | DAYS => i != 0,
                    STR => !s.is_empty(),
                    LIST | TUPLE => !list(&args[self.lists], i)?.is_empty(),
                    DICT | SET => !dict(&args[self.dicts], i)?.0.is_empty(),
                    _ => return None,
                })
            }
            Fast::Int => V::I64(small(&args[0])?),
            Fast::Len => {
                let (t, i, s) = parts(&args[0]);
                V::I64(match t {
                    STR => count(s)?,
                    LIST | TUPLE => list(&args[self.lists], i)?.len() as i64,
                    DICT | SET => dict(&args[self.dicts], i)?.0.len() as i64,
                    _ => return None,
                })
            }
            Fast::Str => shown(&args[0], false)?,
            Fast::Repr => shown(&args[0], true)?,
            Fast::New => {
                let (t, xs) = (number(&args[0]), std::mem::replace(&mut args[1], V::Unit));
                let h = self.keep(args, xs)?;
                made(t, h)
            }
            Fast::Nth => {
                let ((t, h, _), i) = (parts(&args[0]), number(&args[1]));
                if t == ITER {
                    let xs = self.change(args, h)?;
                    let last = xs.get(xs.len().checked_sub(1)?)?.clone();
                    xs.truncate(xs.len() - 1);
                    return Some(last);
                }
                list(&args[self.lists], h)?.get(at(i)?)?.clone()
            }
            Fast::Live => {
                let ((t, h, _), i) = (parts(&args[0]), number(&args[1]));
                let n = list(&args[self.lists], h)?.len() as i64;
                V::Bool(if t == ITER { n > 0 } else { i < n })
            }
            Fast::Idx => {
                let (t, i, s) = parts(&args[0]);
                match t {
                    LIST | TUPLE => {
                        let xs = list(&args[self.lists], i)?;
                        xs.get(index(small(&args[1])?, xs.len())?)?.clone()
                    }
                    DICT | OBJECT => self.row(args, i, &args[1], work)??,
                    STR if s.len() <= SHORT && s.is_ascii() => {
                        let c = s.as_bytes()[index(small(&args[1])?, s.len())?];
                        MADE.with(|m| m.chars[c as usize].clone())
                    }
                    _ => return None,
                }
            }
            Fast::At => self.row(args, number(&args[0]), &args[1], work)??,
            Fast::Has => {
                let r = self.row(args, number(&args[0]), &args[1], work)?;
                V::Bool(r.is_some())
            }
            Fast::Get => {
                let (t, h, _) = parts(&args[0]);
                if t != DICT {
                    return None;
                }
                let r = self.row(args, h, &args[1], work)?;
                r.unwrap_or_else(|| args[2].clone())
            }
            Fast::Key => self.key(&args[0], &args[self.lists], work)?,
            Fast::Put => {
                let h = number(&args[0]);
                self.put(args, h, 1, 2, work)?
            }
            Fast::SetItem => {
                let (t, h, _) = parts(&args[0]);
                if t == DICT || t == OBJECT {
                    return self.put(args, h, 1, 2, work);
                }
                if t != LIST {
                    return None;
                }
                let n = list(&args[self.lists], h)?.len();
                let (k, v) = (index(small(&args[1])?, n)?, args[2].clone());
                self.change(args, h)?.set(k, v).then_some(V::Unit)?
            }
            Fast::Append => {
                let (t, h, _) = parts(&args[0]);
                if t != LIST {
                    return None;
                }
                let v = args[1].clone();
                self.change(args, h)?.push(v);
                MADE.with(|m| m.none.clone())
            }
            Fast::In => {
                let ((t, h, s), (u, _, z)) = (parts(&args[1]), parts(&args[0]));
                V::Bool(match t {
                    STR if u == STR && s.len() <= SHORT => s.contains(z.as_str()),
                    LIST | TUPLE => {
                        let lists = &args[self.lists];
                        let mut found = false;
                        for y in list(lists, h)?.iter() {
                            if equal(&args[0], y, lists, DEPTH, work)? {
                                found = true;
                                break;
                            }
                        }
                        found
                    }
                    DICT | SET => self.row(args, h, &args[0], work)?.is_some(),
                    _ => return None,
                })
            }
            Fast::Find => {
                let ((_, h, _), from) = (parts(&args[0]), at(number(&args[2]))?);
                let lists = &args[self.lists];
                let xs = list(lists, h)?;
                let mut found = -1;
                for i in from..xs.len() {
                    if equal(xs.get(i)?, &args[1], lists, DEPTH, work)? {
                        found = i as i64;
                        break;
                    }
                }
                V::I64(found)
            }
            Fast::Rows => {
                let (_, rows) = dict(&args[self.dicts], number(&args[0]))?;
                *work += 2 * rows.len();
                let mut out = Vec::with_capacity(rows.len());
                for r in rows.iter() {
                    let V::Tuple(r) = r else {
                        return None;
                    };
                    if r[2] == V::Bool(true) {
                        out.push(V::Tuple(r[..2].into()));
                    }
                }
                self.list(out)
            }
            Fast::Items => {
                let (t, h, _) = parts(&args[0]);
                if t != DICT {
                    return None;
                }
                let rows = dict(&args[self.dicts], h)?.1.clone();
                *work += 4 * rows.len();
                let mut out = Vec::with_capacity(rows.len());
                let ty = MADE.with(|m| m.ty.clone());
                for r in rows.iter() {
                    let V::Tuple(r) = r else {
                        return None;
                    };
                    if r[2] == V::Bool(true) {
                        let pair = PersistentList::from_vec(r[..2].to_vec());
                        out.push(made(TUPLE, self.keep(args, V::List(ty.clone(), pair))?));
                    }
                }
                let h = self.keep(args, V::List(ty, PersistentList::from_vec(out)))?;
                made(LIST, h)
            }
            Fast::Seq => {
                let (t, i, s) = parts(&args[0]);
                match t {
                    LIST | TUPLE => items(&args[self.lists]).get(at(i)?)?.clone(),
                    STR if s.is_ascii() => {
                        *work += s.len();
                        let all =
                            |m: &Made| s.bytes().map(|b| m.chars[b as usize].clone()).collect();
                        self.list(MADE.with(all))
                    }
                    DICT | SET => {
                        let (_, rows) = dict(&args[self.dicts], i)?;
                        *work += 2 * rows.len();
                        let mut out = Vec::with_capacity(rows.len());
                        let mut ints = t == SET;
                        for r in rows.iter() {
                            let V::Tuple(r) = r else {
                                return None;
                            };
                            if r[2] == V::Bool(true) {
                                let (t, _, s) = parts(&r[0]);
                                ints &= t == INT && s.is_empty();
                                out.push(r[0].clone());
                            }
                        }
                        if ints {
                            out.sort_by_key(|v| parts(v).1);
                        }
                        self.list(out)
                    }
                    _ => return None,
                }
            }
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::vm::{run_selected_tests, VmConfig};
    use std::cell::RefCell;

    thread_local! {
        pub(super) static TAKEN: RefCell<Vec<Fast>> = const { RefCell::new(Vec::new()) };
    }

    const PLAIN: &str = r#"!brief t dynamic
def ints(a, b):
    r = [a + b, a - b, a * b, a < b, a <= b, a == b, a > b, a != b, bool(a), str(a), repr(b), [a, b][a == b]]
    if b: r += [a // b, a % b]
    return r
def same(a, b): return [a == b, a in [b, 1, "a"], b in (a, a), (a, 1) == (b, 1), [a] == [b, b], {a: 1} == {b: 1}, bool(a), repr(a), str(b)]
def order(a, b): return [a < b, a <= b, a > b, a >= b, a == b, a + b, (a, 1) < (b, 2), [a, b] <= [b, a], sorted([b, a, b]), max(a, b)]
def lists(n):
    x = []; y = [0] * 5; d = {}; s = set()
    for i in range(n):
        x.append((i * 7 % 5, str(i))); y[i % 5] += i; y[-1 - i % 5] -= 1
        d[i % 11] = i; d[str(i % 3), i % 2] = [i]; d[i % 11 == 3] = None; s.add(i * 13 % 17); s.add((i % 3, "t"))
    x[0] = y; z = x + [y]; y.append(z[1]); a, (b, c) = 1, (2, "c")
    r = [len(x), len(d), len(s), x[-1], x[n - 1], y, z[0], d[3], d["1", 1], d.get(99), d.get(("1", 1), 5), d.get(4, 5), a, b, c]
    r += [[k for k in d], [v for v in d.values()], [k for k in d.items()], list(d), 3 in d, 99 in d, ("0", 0) in d, True in d, 13 in s, (1, "t") in s]
    r += [[k for k in enumerate(y)], [p for p in zip(x, "abcdef")], x.index((1, "3")), sorted({5, 3, 9, 1}), [c for c in {4, 2, 3}], y is x[0], x == z, x[1:] == z[1:n]]
    for k, v in d.items(): r.append((k, v))
    del d[3]; d[3] = "again"; r.append(list(d.items())); s.discard(13)
    return r + [len(d), len(s), d]
def texts(s):
    r = [s, len(s), s + s, s == s + "x", s < "b", "b" in s, s * 2, s[1:]]
    for c in s: r.append(c)
    for i in range(-len(s), len(s)): r.append(s[i])
    return r + [s[0]] if s else r
def work():
    xs = [0, 1, True, False, -1, 7, -13, 2**31, 2**61, 2**62 - 1, 2**62, -2**62, 2**63 - 1, -2**63, 2**63, 3**50, -3**50]
    for a in xs: print([ints(a, b) for b in xs])
    vs = xs[:7] + [None, "", "a", "é", "it's", "a\\b", (), (1,), ("a", (2, None)), 2**64]
    for a in vs: print([same(a, b) for b in vs])
    ts = ["", "a", "ab", "b", "é", "zz", "\t"]
    for a in ts: print([order(a, b) for b in ts], [order([a, 1], [b, 1]) for b in ts], [order((1, a), (1, b)) for b in ts])
    print([texts(s) for s in ts + ["long" * 100]])
    print(lists(6), lists(40), lists(300)[:9])
"#;
    const TRY: &str = r#"
def risky(k, a, b):
    try:
        if k == 0: return a + b
        if k == 1: return a - b
        if k == 2: return a < b
        if k == 3: return a <= b
        if k == 4: return a // b
        if k == 5: return a % b
        if k == 6: return a[b]
        if k == 7: return a in b
        if k == 8: return len(a)
        if k == 9: return {a: b}
        if k == 10: return [x for x in a]
        if k == 11: return a == b
        if k == 12: return a.index(b)
        if k == 13: return {1: 2}[a]
        if k == 14:
            c = [1, 2, 3]; c[a] = b
            return c
        if k == 15: return a * b
        return a.get(b)
    except (TypeError, ValueError, KeyError, IndexError, ZeroDivisionError, OverflowError, AttributeError): return "no"
def all_risky():
    vs = [None, True, 0, 1, -1, 3, 2**62, -2**63, 2**70, "", "a", "é", [], [1, "a"], [[1], (2, 3)], (), (1,), ("a", 2), {}, {"a": 1, 2: "b", (1,): [3]}, {1, 2, 3}, {"x"}]
    for k in range(15): print(k, [[risky(k, a, b) for b in vs] for a in vs])
    print([[risky(15, a, b) for b in vs[:6]] for a in vs], [[risky(16, a, b) for b in vs] for a in vs[-4:-2]])
"#;
    const DAY: &str = "from datetime import date\ndef day(n):\n    return [date(2024, 2, n) < date(2024, 2, 9), str(date(2024, 2, n) - date(2023, 1, 1))]\n";

    /// Programs for which the library is compiled in different ways.
    fn programs() -> Vec<String> {
        let mut all = Vec::new();
        for wide in [false, true] {
            for (parts, calls) in [
                (vec![PLAIN], ""),
                (vec![PLAIN, TRY], "; all_risky()"),
                (
                    vec![PLAIN, TRY, DAY],
                    "; all_risky(); print(day(7), day(9))",
                ),
            ] {
                let test = format!("def go():\n    work(){calls}\n    return True\ntest t: go()\n");
                let p = parts.concat() + &test;
                all.push(if wide { p } else { p.replace('é', "e") });
            }
        }
        all
    }

    #[test]
    fn short_cuts_do_what_the_functions_do() {
        let run = |p: &String| {
            let module = crate::brief::compile(p).unwrap();
            let names = Names::new(&module);
            for (name, id) in &module.aliases {
                if KINDS.iter().any(|k| k.0 == name) {
                    let f = &module.nodes[id];
                    let new = names.body(f);
                    assert!(
                        Plan::find(f, &names).is_some(),
                        "add to fast.txt: {name} {new:?}"
                    );
                }
            }
            let run = |lean: bool, interpret_all: bool| {
                let mut config = VmConfig::pure_default().with_io(true);
                config.max_steps = 2_000_000_000;
                config.lean = lean;
                config.interpret_all = interpret_all;
                let r = run_selected_tests(&module, &config, None).remove(0);
                assert!(r.diagnostic.is_none(), "{:?}", r.diagnostic);
                (r.output, r.steps)
            };
            let (old, plain) = (run(false, true), run(true, true));
            assert!(old == plain, "the lean way differs: {} {}", old.1, plain.1);
            TAKEN.with(|t| t.borrow_mut().clear());
            let fast = run(true, false);
            for (a, b) in old.0.lines().zip(fast.0.lines()) {
                assert_eq!(a, b);
            }
            assert_eq!(old.0.len(), fast.0.len());
            let taken = TAKEN.with(|t| std::mem::take(&mut *t.borrow_mut()));
            for k in KINDS {
                assert!(taken.contains(&k.1), "{} never took its short cut", k.0);
            }
        };
        std::thread::scope(|s| {
            for p in programs() {
                let big = std::thread::Builder::new().stack_size(1 << 28);
                big.spawn_scoped(s, move || run(&p)).unwrap();
            }
        });
    }

    /// After a change to the library: `cargo test --release write_fast_txt -- --ignored`.
    #[test]
    #[ignore = "writes src/vm/fast.txt"]
    fn write_fast_txt() {
        let mut found = std::collections::BTreeSet::new();
        let runs = concat!(env!("CARGO_MANIFEST_DIR"), "/bench/complex/runs");
        let mut all = programs();
        for d in std::fs::read_dir(runs).unwrap() {
            for f in std::fs::read_dir(d.unwrap().path()).into_iter().flatten() {
                let text = std::fs::read_to_string(f.unwrap().path()).unwrap_or_default();
                let run: serde_json::Value = serde_json::from_str(&text).unwrap_or_default();
                let p = run["final"].as_str().unwrap_or_default();
                let p = p.trim_start();
                let p = p
                    .split_once('\n')
                    .filter(|_| p.starts_with("!brief"))
                    .map_or(p, |x| x.1);
                all.push(format!("!brief t dynamic\n{p}"));
            }
        }
        for p in all {
            let Ok(module) = crate::brief::compile(&p) else {
                continue;
            };
            let names = Names::new(&module);
            for (n, id) in module
                .aliases
                .iter()
                .filter(|a| KINDS.iter().any(|k| k.0 == a.0))
            {
                found.insert(format!("{n} {}\n", names.body(&module.nodes[id]).unwrap()));
            }
        }
        let to = concat!(env!("CARGO_MANIFEST_DIR"), "/src/vm/fast.txt");
        std::fs::write(to, found.into_iter().collect::<String>()).unwrap();
    }
}
