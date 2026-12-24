//! `datetime.date`, `timedelta` in days, `calendar.monthrange` and `calendar.isleap`.
//!
//! They exist where values carry their types. `find` lists the names that a program imports for
//! them, and `date_call` and `date_part` read their uses. The rest of both modules is an error.

use super::{Parser, Tok, E, K};
use crate::brief::{err, Res};
use std::collections::BTreeMap;

const PARTS: [&str; 6] = [
    "datetime",
    "calendar",
    "date",
    "timedelta",
    "monthrange",
    "isleap",
];

/// What an imported name stands for.
pub type Dates = BTreeMap<String, &'static str>;

pub fn find(toks: &[(Tok, u32)]) -> Dates {
    let word = |i: usize| match toks.get(i) {
        Some((Tok::Name(n), _)) => n.as_str(),
        _ => "",
    };
    let of = |n: &str| PARTS.iter().find(|p| **p == n).copied();
    let mut out = Dates::new();
    for i in 0..toks.len() {
        let from = word(i) == "from" && matches!(word(i + 1), "datetime" | "calendar");
        let whole = word(i) == "import" && (i < 2 || word(i - 2) != "from");
        if !(from && word(i + 2) == "import" || whole) {
            continue;
        }
        let mut k = if from { i + 3 } else { i + 1 };
        while !matches!(
            toks.get(k),
            None | Some((Tok::Newline | Tok::End | Tok::Op(";"), _))
        ) {
            let module = matches!(word(k), "datetime" | "calendar");
            if let (Some(p), true) = (of(word(k)), from != module) {
                let named = word(k + 1) == "as";
                out.insert(word(if named { k + 2 } else { k }).to_owned(), p);
                k += if named { 2 } else { 0 };
            }
            k += 1;
        }
    }
    out
}

impl Parser {
    /// `from datetime import date`, at `import`. Other names of the module may not be used.
    pub(super) fn date_import(&mut self, module: &str) -> Res<()> {
        let mut names = Vec::new();
        while !matches!(self.at(0), Tok::Newline | Tok::Op(";") | Tok::End) {
            match self.at(0) {
                Tok::Name(n) if n != "import" && !self.dates.contains_key(n) => {
                    names.push(n.clone());
                }
                Tok::Op("*") => return err(self.line(), "import the names that are used"),
                _ => {}
            }
            self.pos += 1;
        }
        match self.used(&names) {
            Some((line, n)) => err(line, format!("'{module}.{n}' is not available")),
            None => Ok(()),
        }
    }

    fn date_make(&mut self, line: u32, f: &str, xs: Vec<E>) -> E {
        self.mk(line, K::Call(f.into(), xs, vec![]))
    }

    /// `date(...)`, `date.fromordinal(...)`, `calendar.monthrange(...)`: `n` was just read.
    pub(super) fn date_call(&mut self, line: u32, n: &str) -> Res<Option<E>> {
        let Some(mut p) = self.dates.get(n).copied() else {
            return Ok(None);
        };
        let start = self.pos;
        if matches!(p, "datetime" | "calendar") {
            if !self.eat(".") {
                return Ok(None);
            }
            let m = self.name()?;
            match PARTS.iter().find(|x| **x == m) {
                Some(x) if *x != "calendar" && *x != "datetime" => p = x,
                _ => return err(line, format!("'{n}.{m}' is not available")),
            }
        }
        if self.eat("(") {
            let (mut xs, ks) = self.args()?;
            let days = |s: &mut Self, w: E, by: i64| {
                let k = s.mk(line, K::Int(by));
                s.mk(line, K::Bin("*", Box::new(w), Box::new(k)))
            };
            return Ok(Some(match p {
                "timedelta" if xs.len() < 2 => {
                    let mut sum = xs.pop();
                    for (k, v) in ks {
                        let v = match k.as_str() {
                            "days" => v,
                            "weeks" => days(self, v, 7),
                            _ => return err(line, "timedelta() counts days and weeks only"),
                        };
                        sum = Some(match sum {
                            Some(s) => self.mk(line, K::Bin("+", Box::new(s), Box::new(v))),
                            None => v,
                        });
                    }
                    let d = sum.unwrap_or_else(|| self.mk(line, K::Int(0)));
                    self.date_make(line, "$delta", vec![d])
                }
                "date" if ks.is_empty() && matches!(&xs[..], [E { k: K::Star(_), .. }]) => {
                    let Some(E { k: K::Star(v), .. }) = xs.pop() else {
                        unreachable!()
                    };
                    self.date_make(line, "$dateof", vec![*v])
                }
                "date" if xs.len() + ks.len() == 3 => {
                    for want in ["year", "month", "day"].iter().skip(xs.len()) {
                        match ks.iter().find(|k| k.0 == *want) {
                            Some(k) => xs.push(k.1.clone()),
                            None => return err(line, format!("date() needs '{want}'")),
                        }
                    }
                    self.date_make(line, "$date", xs)
                }
                "monthrange" if xs.len() == 2 && ks.is_empty() => {
                    self.date_make(line, "$monthrange", xs)
                }
                "isleap" if xs.len() == 1 && ks.is_empty() => self.date_make(line, "$isleap", xs),
                _ => return err(line, format!("{p}() does not take these arguments")),
            }));
        }
        if p == "date" && self.is(".") {
            if let Tok::Name(m) = self.at(1).clone() {
                let f = match m.as_str() {
                    "fromisoformat" => "$dateiso",
                    "fromordinal" => "$dateord",
                    "today" => return err(line, "'date.today' is not available: no clock"),
                    "min" | "max" => {
                        self.pos += 2;
                        let k = self.mk(line, K::Int(if m == "min" { 1 } else { 3_652_059 }));
                        return Ok(Some(self.date_make(line, "$dateord", vec![k])));
                    }
                    _ => "",
                };
                if !f.is_empty() && !matches!(self.at(2), Tok::Op("(")) {
                    // `map(date.fromisoformat, days)`
                    self.pos += 2;
                    let x = self.mk(line, K::Name("$x".into()));
                    let b = self.date_make(line, f, vec![x]);
                    let k = K::Lambda(vec!["$x".into()], Box::new(b));
                    return Ok(Some(self.mk(line, k)));
                }
                if !f.is_empty() {
                    self.pos += 3;
                    let (xs, ks) = self.args()?;
                    if xs.len() != 1 || !ks.is_empty() {
                        return err(line, format!("date.{m}() takes one argument"));
                    }
                    return Ok(Some(self.date_make(line, f, xs)));
                }
            }
        }
        if matches!(p, "monthrange" | "isleap") {
            return err(line, format!("'{p}' has to be called"));
        }
        if self.pos > start {
            // `isinstance(x, datetime.date)`
            return Ok(Some(self.mk(line, K::Name(p.into()))));
        }
        Ok(None)
    }

    /// `x.year` and `x.replace(month=1)`, at what follows the name.
    pub(super) fn date_part(&mut self, line: u32, e: E, m: &str) -> Res<Result<E, E>> {
        if self.dates.is_empty() {
            return Ok(Err(e));
        }
        if matches!(m, "year" | "month" | "day" | "days") && !self.is("(") {
            let m = self.mk(line, K::Str(m.into()));
            return Ok(Ok(self.date_make(line, "$datepart", vec![e, m])));
        }
        let named = matches!(self.at(1), Tok::Name(n) if matches!(n.as_str(), "year" | "month" | "day"))
            && matches!(self.at(2), Tok::Op("="));
        if m == "replace" && self.is("(") && named {
            self.pos += 1;
            let (xs, ks) = self.args()?;
            if !xs.is_empty() {
                return err(line, "date.replace() takes year, month and day by name");
            }
            let mut v = vec![e];
            for want in ["year", "month", "day"] {
                let k = ks.iter().find(|k| k.0 == want).map(|k| k.1.clone());
                v.push(k.unwrap_or_else(|| self.mk(line, K::None)));
            }
            return Ok(Ok(self.date_make(line, "$datereplace", v)));
        }
        Ok(Err(e))
    }
}
