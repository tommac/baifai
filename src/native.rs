//! Loops the VM runs natively.
//!
//! BAIFAI has no instruction that shortens, joins or reverses a list, so a library writes these as
//! loops, and `pop` costs as much as the list is long. The VM knows a few such loops by their whole
//! body: a function whose instructions differ in any way from the ones listed here is interpreted.
//! Names play no part. The result is the one the loop would compute; a case in which the loop would
//! stop with an error is left to the loop.
//!
//! The same holds for a few functions on text and on large integers, which are known by the hash
//! that names them: a position in a text counts characters, so finding one walks the text.

use crate::hash::canonical_node_bytes;
use crate::ir::{InstOp, Node, NodeId, NodeKind, Type};
use crate::native_text::{Exact, Texts};
use crate::vm::{PersistentList, RuntimeValue};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::fmt::Write;
use std::hash::{BuildHasherDefault, Hasher};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Native {
    /// `(xs, a, b, k)`: the elements of `xs` at `a`, `a + k`, … before `b`.
    Slice,
    /// `(xs, k)`: `xs` without the element at `k`.
    Delete,
    /// `(xs, k, v)`: `xs` with `v` before the element at `k`.
    Insert,
    /// `(xs, ys)`: both, one after the other.
    Join,
    /// `(xs)`: `xs` backwards.
    Reverse,
    /// One function of the library, whatever it does with its arguments.
    Exact(Exact),
}

/// SHA-256 of `shape` for the bodies that `src/brief/lib.brief` compiles to.
const SHAPES: [(Native, &str); 5] = [
    (
        Native::Slice,
        "1d0f291dab495f3907ba4ef559c1e23d91ac53fa26776f85d1273a2bb7f0ff0d",
    ),
    (
        Native::Delete,
        "f90890b9b6cb4786cac1579a3daf29b5408ea7dc5580582125f6fdb6b9288b13",
    ),
    (
        Native::Insert,
        "982c6e22157fb9c11b21bb1f5c495eb448383828efc05b3caff15bce502a7648",
    ),
    (
        Native::Join,
        "6ab013c43fe6e68f7eb6eae9fa2491d069652c06cce33b46bd135b5d16349055",
    ),
    (
        Native::Reverse,
        "7107d7cf78d87d693b27b7bb19c03ca6b2e71fa2dc2a7994545efb7d537481ba",
    ),
];

/// What has been found out about the functions of a module.
#[derive(Default)]
pub(crate) struct Known {
    names: HashMap<NodeId, Option<Native>, ByFirstBytes>,
    pub(crate) texts: Texts,
}

pub(crate) type ByFirstBytes = BuildHasherDefault<FirstBytes>;

/// The name of a node is a hash already.
#[derive(Default)]
pub(crate) struct FirstBytes(u64);

impl Hasher for FirstBytes {
    fn write(&mut self, bytes: &[u8]) {
        if let Some(b) = bytes.first_chunk() {
            self.0 = u64::from_le_bytes(*b);
        }
    }
    fn write_usize(&mut self, _: usize) {}
    fn finish(&self) -> u64 {
        self.0
    }
}

impl Known {
    pub(crate) fn find(&mut self, f: &Node) -> Option<Native> {
        *self.names.entry(f.id).or_insert_with(|| {
            if let Some(e) = Exact::find(&f.id) {
                return Some(Native::Exact(e));
            }
            if !matches!((f.params.first(), &f.return_type), (Some(a @ Type::List(_)), b) if a == b)
            {
                return None;
            }
            let shape = shape(f)?;
            SHAPES.iter().find(|s| s.1 == shape).map(|s| s.0)
        })
    }
}

/// The function with the type of its elements left out, as a hash. The checker has made sure that
/// the types fit, so two functions of one shape do the same.
fn shape(f: &Node) -> Option<String> {
    let Some(Type::List(of)) = f.params.first() else {
        return None;
    };
    let body = f.body.as_ref()?;
    if f.kind != NodeKind::Fn || body.blocks.len() > 16 || !f.scc_members.is_empty() {
        return None;
    }
    let of = (**of).clone();
    let bare = |t: &Type| -> Type {
        if *t == of || *t == Type::I64 {
            Type::Unit
        } else if matches!(t, Type::List(x) if **x == of) {
            Type::List(Box::new(Type::Unit))
        } else {
            t.clone()
        }
    };
    let mut f = f.clone();
    f.params = f.params.iter().map(bare).collect();
    f.return_type = bare(&f.return_type);
    for b in &mut f.body.as_mut()?.blocks {
        b.params = b.params.iter().map(bare).collect();
        for i in &mut b.insts {
            if let InstOp::ListNew(t) = &mut i.op {
                *t = bare(t);
            }
        }
    }
    let hash = Sha256::digest(canonical_node_bytes(&f));
    Some(hash.iter().fold(String::new(), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    }))
}

impl Native {
    /// The result and its price in steps, or nothing where the loop has to decide.
    pub(crate) fn run(
        self,
        args: &[RuntimeValue],
        texts: &mut Texts,
    ) -> Option<(RuntimeValue, usize)> {
        if let Native::Exact(e) = self {
            return e.run(args, texts);
        }
        let RuntimeValue::List(of, xs) = args.first()? else {
            return None;
        };
        let len = xs.len();
        let number = |i: usize| match args.get(i) {
            Some(RuntimeValue::I64(n)) => Some(*n),
            _ => None,
        };
        let r = match self {
            Native::Exact(_) => return None,
            Native::Slice => {
                let (a, b, k) = (number(1)?, number(2)?, number(3)?);
                if k == 1 && a == 0 && (0..=len as i64).contains(&b) {
                    let mut r = xs.clone();
                    r.truncate(b as usize);
                    r
                } else {
                    let (mut r, mut i) = (Vec::new(), a);
                    while k > 0 && i < b || k < 0 && i > b {
                        r.push(xs.get(usize::try_from(i).ok()?)?.clone());
                        i = i.checked_add(k)?;
                    }
                    if k == 0 {
                        return None;
                    }
                    PersistentList::from_vec(r)
                }
            }
            Native::Delete => {
                let k = number(1)?;
                match usize::try_from(k) {
                    Ok(k) if k + 1 == len => {
                        let mut r = xs.clone();
                        r.truncate(k);
                        r
                    }
                    Ok(k) if k < len => {
                        let mut v = xs.to_vec();
                        v.remove(k);
                        PersistentList::from_vec(v)
                    }
                    _ => xs.clone(),
                }
            }
            Native::Insert => {
                let (k, v) = (number(1)?, args.get(2)?.clone());
                let mut r = xs.to_vec();
                match usize::try_from(k) {
                    Ok(k) => r.insert(k.min(len), v),
                    Err(_) => return None,
                }
                PersistentList::from_vec(r)
            }
            Native::Join => {
                let RuntimeValue::List(_, ys) = args.get(1)? else {
                    return None;
                };
                let mut r = xs.clone();
                for y in ys.iter() {
                    r.push(y.clone());
                }
                r
            }
            Native::Reverse => {
                let mut v = xs.to_vec();
                v.reverse();
                PersistentList::from_vec(v)
            }
        };
        let steps = 1 + (len + r.len()) / 32;
        Some((RuntimeValue::List(of.clone(), r), steps))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::vm::{run_selected_tests, VmConfig};
    use std::collections::BTreeMap;

    // `KIND` is static or dynamic, `ONE` the text of an element.
    const PROGRAM: &str = r"!brief t KIND
def text(l): return '[' + ','.join([ONE for x in l]) + ']'
def ints(xs, ys, a, b, v):
 r = [text(xs[a:b]), text(xs[::-1]), text(xs[a::3]), text(xs + ys)]
 if 0 <= a < len(xs):
  z = xs[:]; w = z.pop(a); r.append(text(z)); r.append(text([w]))
 if xs:
  z = xs[:]; w = z.pop(); r.append(text(z)); r.append(text([w]))
 z = xs[:]; z.insert(a, v); r.append(text(z)); z.reverse(); r.append(text(z)); r.append(text(xs))
 return ' '.join(r)
def shown():
";

    fn program(kind: &str, value: &str, one: &str) -> String {
        let mut s = PROGRAM.replace("KIND", kind).replace("ONE", one);
        for (n, m) in [(0, 0), (1, 2), (5, 4), (255, 3), (256, 1), (257, 300)] {
            for (a, b) in [(0, 0), (1, 3), (0, n), (n - 1, n), (n, n + 2), (-2, 256)] {
                let list = |n: i32| format!("[{value} for i in range({n})]");
                s += &format!(
                    " print(ints({}, {}, {a}, {b}, {}[0]))\n",
                    list(n),
                    list(m),
                    list(1)
                );
            }
        }
        s + " return True\ntest shown_t:shown()\n"
    }

    #[test]
    fn native_loops_do_what_the_interpreted_ones_do() {
        let mut found = BTreeMap::new();
        let values = [
            ("i", "str(x)"),
            ("'v' + str(i)", "x"),
            ("(i, 'p')", "str(x[0]) + x[1]"),
            ("[i, i + 1]", "str(x[1])"),
        ];
        for (kind, (value, one)) in [
            ("static", values[0]),
            ("static", values[1]),
            ("static", values[2]),
            ("static", values[3]),
            ("dynamic", values[3]),
        ] {
            let src = program(kind, value, one);
            let module = crate::brief::compile(&src).unwrap();
            for f in module.nodes.values() {
                if let Some(s) = shape(f) {
                    let name = module.primary_alias(&f.id).unwrap_or("").to_owned();
                    found.entry(s).or_insert_with(Vec::new).push(name);
                }
            }
            let run = |interpret_all: bool| {
                let mut config = VmConfig::pure_default().with_io(true);
                config.max_steps = 2_000_000_000;
                config.interpret_all = interpret_all;
                let r = run_selected_tests(&module, &config, None).remove(0);
                assert!(r.diagnostic.is_none(), "{:?}", r.diagnostic);
                r.output
            };
            assert_eq!(run(true), run(false), "{kind} {value}");
        }
        for (what, shape) in SHAPES {
            assert!(found.contains_key(shape), "{what:?} is none of {found:#?}");
        }
    }
}
