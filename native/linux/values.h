/* Immutable values for checked, single-request BAIFAI programs.
 * The caller supplies u8, usize, u64, i64, memcpy and a nonreturning fault().
 * Borrowed byte buffers must remain immutable for the lifetime of their views.
 * Reset only between requests, after releasing all arena-backed values. */
#ifndef BAIFAI_VALUES_H
#define BAIFAI_VALUES_H

typedef struct { u64 tag; i64 n; const void *ptr; } V;
enum { UNIT, BOOL, INT, BYTES, STR, TUPLE, SUM, LIST, MAP };

static _Alignas(16) u8 value_arena[4UL << 20];
static usize value_used;

static void reset_arena(void) { value_used = 0; }

static void *allocate(usize bytes) {
    if (bytes > sizeof value_arena - value_used) fault();
    void *out = value_arena + value_used;
    value_used += (bytes + 15) & ~15UL;
    return out;
}

static V *value_array(usize count) {
    if (count > sizeof value_arena / sizeof(V)) fault();
    return allocate(count * sizeof(V));
}

static void value_copy(void *dst, const void *src, usize n) {
    if (n) {
        if (!src) fault();
        __builtin_memcpy(dst, src, n);
    }
}

static V vint(i64 n) { return (V){INT, n, 0}; }
static V vbool(int b) { return (V){BOOL, !!b, 0}; }

static i64 number(V x) {
    if (x.tag != INT) fault();
    return x.n;
}

static int truth(V x) {
    if (x.tag != BOOL || (u64)x.n > 1) fault();
    return (int)x.n;
}

static usize value_len(V x, u64 tag) {
    if (x.tag != tag || x.n < 0 || (x.n && !x.ptr)) fault();
    /* Check external views too, before any index or pair offset calculation. */
    if ((tag == LIST || tag == TUPLE || tag == MAP) &&
        (usize)x.n > ~0UL / sizeof(V) / (tag == MAP ? 2 : 1)) fault();
    return (usize)x.n;
}

static int value_utf8(const u8 *s, usize n) {
    for (usize i = 0; i < n;) {
        u8 a = s[i++];
        if (a < 0x80) continue;
        if (a < 0xc2 || a > 0xf4) return 0;
        usize tail = a < 0xe0 ? 1 : a < 0xf0 ? 2 : 3;
        if (tail > n - i) return 0;
        u8 b = s[i];
        if ((a == 0xe0 && b < 0xa0) || (a == 0xed && b >= 0xa0) ||
            (a == 0xf0 && b < 0x90) || (a == 0xf4 && b >= 0x90)) return 0;
        for (usize k = 0; k < tail; k++)
            if ((s[i++] & 0xc0) != 0x80) return 0;
    }
    return 1;
}

static V vbytes(const void *data, usize n) {
    if ((n && !data) || n > 0x7fffffffffffffffULL) fault();
    return (V){BYTES, (i64)n, data};
}

static V vstr(const void *data, usize n) {
    V x = vbytes(data, n);
    if (!value_utf8(data, n)) fault();
    x.tag = STR;
    return x;
}

static V vlist(const V *items, usize n) {
    V *out = value_array(n);
    value_copy(out, items, n * sizeof(V));
    return (V){LIST, (i64)n, out};
}

static V vtuple(const V *items, usize n) {
    if (!n) return (V){0};
    V x = vlist(items, n);
    x.tag = TUPLE;
    return x;
}

static V vproj(V x, usize i) {
    if (i >= value_len(x, TUPLE)) fault();
    return ((const V *)x.ptr)[i];
}

static V vinj(usize tag, V payload) {
    if (tag > 254) fault();
    V *out = value_array(1);
    *out = payload;
    return (V){SUM, (i64)tag, out};
}

static V vpayload(V x) {
    if (x.tag != SUM || (u64)x.n > 254 || !x.ptr) fault();
    return *(const V *)x.ptr;
}

static V value_none(void) { return vinj(0, (V){0}); }
static V value_some(V v) { return vinj(1, v); }

static int value_compare(V a, V b, unsigned depth) {
    if (a.tag != b.tag || depth > 128) fault();
    if (a.tag == BOOL) return truth(a) - truth(b);
    if (a.tag == INT) return (a.n > b.n) - (a.n < b.n);
    if (a.tag == UNIT) return 0;
    if (a.tag == SUM) {
        if (a.n != b.n) return a.n < b.n ? -1 : 1;
        return value_compare(vpayload(a), vpayload(b), depth + 1);
    }
    usize n = value_len(a, a.tag), m = value_len(b, b.tag);
    if (a.tag > MAP) fault();
    if (n == m && a.ptr == b.ptr) return 0;
    usize common = n < m ? n : m;
    if (a.tag == STR || a.tag == BYTES) {
        const u8 *x = a.ptr, *y = b.ptr;
        for (usize i = 0; i < common; i++)
            if (x[i] != y[i]) return x[i] < y[i] ? -1 : 1;
    } else {
        if (a.tag != LIST && a.tag != MAP && a.tag != TUPLE) fault();
        const V *x = a.ptr, *y = b.ptr;
        if (a.tag == MAP) common *= 2;
        for (usize i = 0; i < common; i++) {
            int cmp = value_compare(x[i], y[i], depth + 1);
            if (cmp) return cmp;
        }
    }
    return (n > m) - (n < m);
}

static V prim_eq(V a, V b) { return vbool(value_compare(a, b, 0) == 0); }
static V prim_ne(V a, V b) { return vbool(value_compare(a, b, 0) != 0); }
static V prim_lt(V a, V b) { return vbool(number(a) < number(b)); }
static V prim_le(V a, V b) { return vbool(number(a) <= number(b)); }
static V prim_gt(V a, V b) { return vbool(number(a) > number(b)); }
static V prim_ge(V a, V b) { return vbool(number(a) >= number(b)); }
static V prim_not(V x) { return vbool(!truth(x)); }
static V prim_and(V a, V b) { return vbool(truth(a) & truth(b)); }
static V prim_or(V a, V b) { return vbool(truth(a) | truth(b)); }

static V prim_sel(V c, V a, V b) {
    if (a.tag != b.tag) fault();
    return truth(c) ? a : b;
}

static V prim_add(V a, V b) {
    i64 n;
    if (__builtin_add_overflow(number(a), number(b), &n)) fault();
    return vint(n);
}

static V prim_sub(V a, V b) {
    i64 n;
    if (__builtin_sub_overflow(number(a), number(b), &n)) fault();
    return vint(n);
}

static V prim_mul(V a, V b) {
    i64 n;
    if (__builtin_mul_overflow(number(a), number(b), &n)) fault();
    return vint(n);
}

static V prim_neg(V a) { return prim_sub(vint(0), a); }

static i64 value_divisor(V a, V b) {
    i64 d = number(b);
    if (!d || (d == -1 && number(a) == (-9223372036854775807LL - 1))) fault();
    return d;
}

static V prim_div(V a, V b) { return vint(number(a) / value_divisor(a, b)); }
static V prim_mod(V a, V b) { return vint(number(a) % value_divisor(a, b)); }
static V prim_wadd(V a, V b) { return vint((i64)((u64)number(a) + (u64)number(b))); }
static V prim_wsub(V a, V b) { return vint((i64)((u64)number(a) - (u64)number(b))); }
static V prim_wmul(V a, V b) { return vint((i64)((u64)number(a) * (u64)number(b))); }
static V prim_bit_and(V a, V b) { return vint(number(a) & number(b)); }
static V prim_bit_or(V a, V b) { return vint(number(a) | number(b)); }
static V prim_bit_xor(V a, V b) { return vint(number(a) ^ number(b)); }
static V prim_shl(V a, V b) { return vint((i64)((u64)number(a) << (number(b) & 63))); }
static V prim_shr(V a, V b) { return vint(number(a) >> (number(b) & 63)); }
static V prim_ushr(V a, V b) { return vint((i64)((u64)number(a) >> (number(b) & 63))); }

static V prim_str_len(V x) { return vint((i64)value_len(x, STR)); }
static V prim_bytes_len(V x) { return vint((i64)value_len(x, BYTES)); }

static V value_concat(V a, V b, u64 tag) {
    usize n = value_len(a, tag), m = value_len(b, tag);
    u8 *out = allocate(n + m); /* lengths are nonnegative signed 64-bit */
    value_copy(out, a.ptr, n);
    value_copy(out + n, b.ptr, m);
    return (V){tag, (i64)(n + m), out};
}

static V prim_str_concat(V a, V b) { return value_concat(a, b, STR); }
static V prim_bytes_concat(V a, V b) { return value_concat(a, b, BYTES); }

static V value_slice(V x, V low, V high, u64 tag) {
    usize n = value_len(x, tag);
    i64 i = number(low), j = number(high);
    if (i < 0 || j < i || (usize)j > n) return value_none();
    const u8 *s = x.ptr;
    if (tag == STR && (((usize)i < n && (s[i] & 0xc0) == 0x80) ||
                       ((usize)j < n && (s[j] & 0xc0) == 0x80))) return value_none();
    return value_some((V){tag, j - i, i ? s + i : s});
}

static V prim_str_slice(V x, V a, V b) { return value_slice(x, a, b, STR); }
static V prim_bytes_slice(V x, V a, V b) { return value_slice(x, a, b, BYTES); }

static V prim_byte_at(V x, V index) {
    i64 i = number(index);
    if ((u64)i >= value_len(x, BYTES)) return value_none();
    return value_some(vint(((const u8 *)x.ptr)[i]));
}

static V prim_str_to_bytes(V x) { return vbytes(x.ptr, value_len(x, STR)); }

static V prim_bytes_to_str(V x) {
    if (!value_utf8(x.ptr, value_len(x, BYTES))) return value_none();
    x.tag = STR;
    return value_some(x);
}

static V prim_list_len(V x) { return vint((i64)value_len(x, LIST)); }

static V prim_list_push(V x, V item) {
    usize n = value_len(x, LIST);
    V *out = value_array(n + 1);
    value_copy(out, x.ptr, n * sizeof(V));
    out[n] = item;
    return (V){LIST, (i64)(n + 1), out};
}

static V prim_list_get(V x, V index) {
    i64 i = number(index);
    if ((u64)i >= value_len(x, LIST)) return value_none();
    return value_some(((const V *)x.ptr)[i]);
}

static V prim_list_set(V x, V index, V item) {
    usize n = value_len(x, LIST);
    i64 i = number(index);
    if ((u64)i >= n) return value_none();
    V *out = value_array(n);
    value_copy(out, x.ptr, n * sizeof(V));
    out[i] = item;
    return value_some((V){LIST, (i64)n, out});
}

/* Flat maps contain sorted, unique key/value pairs. */
static V vmap(const V *pairs, usize count) {
    if (count > sizeof value_arena / (2 * sizeof(V))) fault();
    V x = vlist(pairs, 2 * count);
    for (usize i = 1; i < count; i++)
        if (value_compare(pairs[2*i - 2], pairs[2*i], 0) >= 0) fault();
    return (V){MAP, (i64)count, x.ptr};
}

static V prim_map_len(V x) { return vint((i64)value_len(x, MAP)); }

static usize value_find(V x, V k, int *found) {
    usize lo = 0, hi = value_len(x, MAP);
    const V *p = x.ptr;
    while (lo < hi) {
        usize mid = lo + (hi - lo) / 2;
        int cmp = value_compare(p[2*mid], k, 0);
        if (!cmp) { *found = 1; return mid; }
        if (cmp < 0) lo = mid + 1;
        else hi = mid;
    }
    *found = 0;
    return lo;
}

static V prim_map_get(V x, V k) {
    int found;
    usize i = value_find(x, k, &found);
    return found ? value_some(((const V *)x.ptr)[2*i + 1]) : value_none();
}

static V prim_map_put(V x, V k, V v) {
    int found;
    usize i = value_find(x, k, &found);
    usize n = (usize)x.n + !found;
    V *out = value_array(2 * n);
    const V *p = x.ptr;
    value_copy(out, p, 2 * i * sizeof(V));
    out[2*i] = k;
    out[2*i + 1] = v;
    usize tail = n - i - 1;
    if (tail) value_copy(out + 2*(i+1), p + 2*(i + found), 2 * tail * sizeof(V));
    return (V){MAP, (i64)n, out};
}

static V prim_map_keys(V x) {
    usize n = value_len(x, MAP);
    V *out = value_array(n);
    const V *p = x.ptr;
    for (usize i = 0; i < n; i++) out[i] = p[2*i];
    return (V){LIST, (i64)n, out};
}

#endif
