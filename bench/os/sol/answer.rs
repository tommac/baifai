pub fn pick(mask: i64, start: i64, _: i64, _: i64) -> i64 {
    for offset in 0..4 {
        let bit = 1 << ((start + offset) & 3);
        if mask & bit != 0 {
            return bit;
        }
    }
    0
}

pub fn pages(used: i64, own: i64, bit: i64, free: i64) -> i64 {
    if !matches!(bit, 1 | 2 | 4 | 8) {
        own
    } else if free == 1 {
        own & !bit
    } else {
        own | (bit & !used)
    }
}

pub fn recover(a: i64, b: i64, _: i64, _: i64) -> i64 {
    if a & 32768 == 0 {
        return if b & 32768 != 0 { b } else { 0 };
    }
    let delta = ((b >> 8) - (a >> 8)) & 127;
    if b & 32768 != 0 && matches!(delta, 1..=63) {
        b
    } else {
        a
    }
}

pub fn packet(kind: i64, seq: i64, data: i64, check: i64) -> i64 {
    if matches!(kind, 1..=3) && check == (kind ^ seq ^ data) {
        256 * kind + data
    } else {
        0
    }
}

pub fn cas(pair: i64, key: i64, old: i64, new: i64) -> i64 {
    if !matches!(key, 0 | 1) {
        return pair;
    }
    let shift = 8 * key;
    if (pair >> shift) & 255 == old {
        (pair & !(255 << shift)) | (new << shift)
    } else {
        pair
    }
}

pub fn upgrade(live: i64, next: i64, ok: i64, cost: i64) -> i64 {
    if next > live && ok == 7 && cost < 100 {
        next
    } else {
        live
    }
}
