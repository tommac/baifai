pub fn median(a:i64,b:i64,c:i64)->i64{a.clamp(b.min(c),b.max(c))}
pub fn divide(a:i64,b:i64,f:i64)->i64{a.checked_div(b).unwrap_or(f)}
pub fn series(a:i64,d:i64,n:i64)->i64{(0..n).map(|i|(a+i*d).clamp(-100,100)).sum()}
