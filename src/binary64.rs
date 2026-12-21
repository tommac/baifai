//! IEEE 754 binary64 operations on bits, independent of host NaN payloads,
//! rounding mode and flush-to-zero settings. Round once, ties to even.

const SIGN: u64 = 1 << 63;
const INF: u64 = 0x7ff0_0000_0000_0000;
const NAN: u64 = 0x7ff8_0000_0000_0000;
const FRAC: u64 = (1 << 52) - 1;

// Nonzero finite magnitudes only. Return normalized 53-bit mantissa and
// exponent such that the magnitude is exactly mantissa * 2^exponent.
fn unpack(bits: u64) -> (u128, i32) {
    let exponent = ((bits & INF) >> 52) as i32;
    let fraction = bits & FRAC;
    if exponent == 0 {
        let shift = fraction.leading_zeros() - 11;
        ((fraction << shift) as u128, -1074 - shift as i32)
    } else {
        (((1 << 52) | fraction) as u128, exponent - 1075)
    }
}

// The largest intermediate has 114 significant bits. For subnormals the
// least representable bit stays at 2^-1074, including across underflow.
fn pack(sign: u64, n: u128, power: i32) -> u64 {
    if n == 0 {
        return sign;
    }
    let e = (127 - n.leading_zeros() as i32 + power).max(-1022);
    if e > 1023 {
        return sign | INF;
    }
    let shift = e - 52 - power;
    let mantissa = match shift {
        ..=0 => n << -shift,
        128.. => 0,
        _ => {
            let q = n >> shift;
            let rest = n - (q << shift);
            let half = 1_u128 << (shift - 1);
            q + u128::from(rest > half || (rest == half && q & 1 != 0))
        }
    };
    // Add the implicit bit into the exponent field. A rounding carry can
    // promote a subnormal to normal, or the maximum finite value to infinity.
    sign | ((((e + 1022) as u64) << 52) + mantissa as u64)
}

pub(super) fn add(a: u64, b: u64) -> u64 {
    let (a, b) = if a & !SIGN >= b & !SIGN {
        (a, b)
    } else {
        (b, a)
    };
    let x = a & !SIGN;
    let y = b & !SIGN;
    if x > INF || (x == INF && y == INF && a != b) {
        return NAN;
    }
    if x == 0 {
        return a & b;
    }
    if x == INF || y == 0 {
        return a;
    }
    let (m, e) = unpack(a);
    let (n, f) = unpack(b);
    // Beyond 54 bits the smaller operand is strictly less than half
    // of the narrower adjacent spacing, even at a power of two.
    if e - f > 54 {
        return a;
    }
    let m = m << (e - f);
    if (a ^ b) & SIGN == 0 {
        pack(a & SIGN, m + n, f)
    } else if m == n {
        0
    } else {
        pack(a & SIGN, m - n, f)
    }
}

pub(super) fn mul(a: u64, b: u64) -> u64 {
    let (x, y) = (a & !SIGN, b & !SIGN);
    let sign = (a ^ b) & SIGN;
    if x > INF || y > INF || (x == INF && y == 0) || (x == 0 && y == INF) {
        return NAN;
    }
    if x == INF || y == INF {
        return sign | INF;
    }
    if x == 0 || y == 0 {
        return sign;
    }
    let (m, e) = unpack(a);
    let (n, f) = unpack(b);
    pack(sign, m * n, e + f)
}

pub(super) fn div(a: u64, b: u64) -> u64 {
    let (x, y) = (a & !SIGN, b & !SIGN);
    let sign = (a ^ b) & SIGN;
    if x > INF || y > INF || (x == INF && y == INF) || (x == 0 && y == 0) {
        return NAN;
    }
    if x == INF || y == 0 {
        return sign | INF;
    }
    if x == 0 || y == INF {
        return sign;
    }
    let (m, e) = unpack(a);
    let (n, f) = unpack(b);
    // The quotient has at least 64 significant bits. A sticky low bit
    // distinguishes exact ties from tails beyond the retained precision.
    let v = m << 64;
    let q = (v / n) | u128::from(v % n != 0);
    pack(sign, q, e - f - 64)
}

pub(super) fn sub(a: u64, b: u64) -> u64 {
    add(a, b ^ SIGN)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn compare(a: u64, b: u64) {
        let (x, y) = (f64::from_bits(a), f64::from_bits(b));
        for (op, result, want) in [
            ("+", add(a, b), x + y),
            ("-", sub(a, b), x - y),
            ("*", mul(a, b), x * y),
            ("/", div(a, b), x / y),
        ] {
            let bits = if want.is_nan() { NAN } else { want.to_bits() };
            assert_eq!(result, bits, "{a:x} {op} {b:x}");
        }
    }

    #[test]
    fn matches_binary64_reference() {
        let cases = [
            0,
            1,
            2,
            3,
            FRAC,
            FRAC + 1,
            FRAC + 2,
            0.5_f64.to_bits(),
            1_f64.to_bits() - 1,
            1_f64.to_bits(),
            1_f64.to_bits() + 1,
            2_f64.to_bits(),
            (2f64.powi(-53)).to_bits(),
            (2f64.powi(-54)).to_bits(),
            INF - 1,
            INF,
            INF + 1,
            NAN,
            NAN + 42,
        ];
        for x in cases {
            for y in cases {
                for a in [x, x | SIGN] {
                    for b in [y, y | SIGN] {
                        compare(a, b);
                    }
                }
            }
        }
        let mut s = 0xc0ffeef00d_u64;
        let mut next = || {
            s ^= s << 13;
            s ^= s >> 7;
            s ^= s << 17;
            s
        };
        for _ in 0..100_000 {
            compare(next(), next());
        }
    }
}
