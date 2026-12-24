/* Freestanding C11 value, arena, trap, and capability runtime for AOT-compiled BAIFAI v2 modules. */
#ifndef BAIFAI_RT_H
#define BAIFAI_RT_H

#include <setjmp.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if defined(__GNUC__) || defined(__clang__)
#define BF_UNUSED __attribute__((unused))
#define BF_NORETURN __attribute__((noreturn))
#define BF_UNLIKELY(x) __builtin_expect(!!(x), 0)
#else
#define BF_UNUSED
#define BF_NORETURN
#define BF_UNLIKELY(x) (x)
#endif

typedef enum {
    BF_V_UNIT  = 0,
    BF_V_BOOL  = 1,
    BF_V_I64   = 2,
    BF_V_BYTES = 3,
    BF_V_STR   = 4,
    BF_V_TUP   = 5,
    BF_V_SUM   = 6,
    BF_V_LIST  = 7,
    BF_V_MAP   = 8
} bf_vkind_t;

typedef struct bf_val {
    uint8_t  kind;
    uint8_t  tag;
    uint8_t  owned_cap;
    uint32_t len;
    int64_t  i;
    const void *ptr;
} bf_val_t;

typedef struct bf_cap_hdr {
    uint32_t cap;
    uint32_t claimed;
} bf_cap_hdr_t;

typedef struct bf_pair {
    bf_val_t k;
    bf_val_t v;
} bf_pair_t;

typedef struct bf_slab {
    struct bf_slab *prev;
    size_t cap;
    size_t used;
    uint8_t data[];
} bf_slab_t;

typedef struct bf_gc_frame {
    struct bf_gc_frame *prev;
    bf_val_t *a;
    bf_val_t *r;
    bf_val_t *bp;
    bf_val_t *res;
    uint32_t na;
    uint32_t nr;
    uint32_t nbp;
} bf_gc_frame_t;

typedef struct bf_rt_ctx {
    bf_slab_t *slab;
    size_t alloc_bytes;
    size_t gc_threshold;
    bf_gc_frame_t *gc_top;
    int trap_armed;
    jmp_buf trap_env;
    const char *trap_code;
    const char *trap_msg;
    uint64_t steps;
    uint64_t contract_steps;
    uint64_t max_steps;
    uint32_t depth;
    uint32_t max_depth;
    int allow_io;
    void (*on_emit)(const char *s, uint32_t len, void *ud);
    bf_val_t (*on_clock)(void *ud);
    bf_val_t (*on_rand)(void *ud);
    bf_val_t (*on_fs_read)(const char *path, uint32_t len, void *ud);
    bf_val_t (*on_net_call)(const char *url, uint32_t ulen, const uint8_t *body, uint32_t blen, void *ud);
    bf_val_t (*on_fs_write)(bf_val_t path, bf_val_t data, int replace, void *ud);
    bf_val_t (*on_fs_rename)(bf_val_t from, bf_val_t to, void *ud);
    bf_val_t (*on_fs_remove)(bf_val_t path, void *ud);
    void *ud;
} bf_rt_ctx_t;

#ifndef BF_RT_SINGLE_TU
extern bf_rt_ctx_t g_bf_rt;
#else
static bf_rt_ctx_t g_bf_rt = {0};
#endif

BF_NORETURN BF_UNUSED static void bf_trap(const char *code, const char *msg) {
    g_bf_rt.trap_code = code;
    g_bf_rt.trap_msg = msg;
    if (g_bf_rt.trap_armed) {
        longjmp(g_bf_rt.trap_env, 1);
    }
    fprintf(stderr, "%s: %s\n", code, msg);
    exit(3);
}

BF_UNUSED static void bf_arena_free_all(void) {
    bf_slab_t *cur = g_bf_rt.slab;
    g_bf_rt.slab = NULL;
    g_bf_rt.alloc_bytes = 0u;
    while (cur) {
        bf_slab_t *prev = cur->prev;
        free(cur);
        cur = prev;
    }
}

BF_UNUSED static void *bf_alloc(size_t n) {
    size_t aligned = (n + 7u) & ~((size_t)7u);
    if (aligned == 0u) aligned = 8u;
    if (!g_bf_rt.slab || aligned > g_bf_rt.slab->cap - g_bf_rt.slab->used) {
        size_t slab_cap = 64u * 1024u * 1024u;
        if (aligned > slab_cap) slab_cap = aligned;
        bf_slab_t *slab = (bf_slab_t *)malloc(sizeof(bf_slab_t) + slab_cap);
        if (!slab) bf_trap("E_HEAP_LIMIT", "arena slab allocation failed");
        slab->prev = g_bf_rt.slab;
        slab->cap = slab_cap;
        slab->used = 0u;
        g_bf_rt.slab = slab;
    }
    void *p = &g_bf_rt.slab->data[g_bf_rt.slab->used];
    g_bf_rt.slab->used += aligned;
    g_bf_rt.alloc_bytes += aligned;
    return p;
}

typedef struct bf_gc_ent {
    const void *old_ptr;
    const void *new_ptr;
    uint32_t aux;
    uint8_t kind;
    uint8_t used;
} bf_gc_ent_t;

typedef struct bf_gc_tab {
    bf_gc_ent_t *ents;
    size_t cap;
    size_t count;
    bf_slab_t *old_slabs;
} bf_gc_tab_t;

static inline int bf_in_slabs(const bf_slab_t *s, const void *p) {
    uintptr_t addr = (uintptr_t)p;
    for (; s; s = s->prev) {
        uintptr_t base = (uintptr_t)s->data;
        if (addr >= base && addr - base < s->used) return 1;
    }
    return 0;
}

static inline uint64_t bf_gc_hash(const void *p, uint32_t aux, uint8_t kind) {
    uint64_t x = (uint64_t)(uintptr_t)p ^ ((uint64_t)aux << 17) ^ ((uint64_t)kind << 49);
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
    x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
    return x ^ (x >> 31);
}

static const void *bf_gc_lookup(const bf_gc_tab_t *t, const void *old_p, uint32_t aux, uint8_t kind) {
    size_t mask = t->cap - 1u;
    size_t idx = (size_t)bf_gc_hash(old_p, aux, kind) & mask;
    while (t->ents[idx].used) {
        if (t->ents[idx].old_ptr == old_p && t->ents[idx].aux == aux && t->ents[idx].kind == kind) {
            return t->ents[idx].new_ptr;
        }
        idx = (idx + 1u) & mask;
    }
    return NULL;
}

static void bf_gc_insert(bf_gc_tab_t *t, const void *old_p, uint32_t aux, uint8_t kind, const void *new_p) {
    if ((t->count + 1u) * 10u >= t->cap * 7u) {
        size_t ncap = t->cap * 2u;
        bf_gc_ent_t *nents = (bf_gc_ent_t *)calloc(ncap, sizeof(bf_gc_ent_t));
        if (!nents) bf_trap("E_HEAP_LIMIT", "gc forwarding table allocation failed");
        size_t nmask = ncap - 1u;
        for (size_t i = 0; i < t->cap; i++) {
            if (t->ents[i].used) {
                size_t j = (size_t)bf_gc_hash(t->ents[i].old_ptr, t->ents[i].aux, t->ents[i].kind) & nmask;
                while (nents[j].used) j = (j + 1u) & nmask;
                nents[j] = t->ents[i];
            }
        }
        free(t->ents);
        t->ents = nents;
        t->cap = ncap;
    }
    size_t mask = t->cap - 1u;
    size_t idx = (size_t)bf_gc_hash(old_p, aux, kind) & mask;
    while (t->ents[idx].used) idx = (idx + 1u) & mask;
    t->ents[idx].old_ptr = old_p;
    t->ents[idx].new_ptr = new_p;
    t->ents[idx].aux = aux;
    t->ents[idx].kind = kind;
    t->ents[idx].used = 1u;
    t->count++;
}

static bf_val_t bf_gc_copy_val(bf_gc_tab_t *t, bf_val_t v) {
    switch (v.kind) {
        case BF_V_UNIT:
        case BF_V_BOOL:
        case BF_V_I64:
            return v;
        case BF_V_BYTES:
        case BF_V_STR: {
            if (!v.ptr || !bf_in_slabs(t->old_slabs, v.ptr)) return v;
            if (v.owned_cap) {
                const void *fwd = bf_gc_lookup(t, v.ptr, 0xffffffffu, BF_V_BYTES);
                if (!fwd) {
                    const bf_cap_hdr_t *ohdr = ((const bf_cap_hdr_t *)v.ptr) - 1;
                    uint32_t claimed = ohdr->claimed >= v.len ? ohdr->claimed : v.len;
                    uint32_t ncap = (ohdr->cap <= (uint64_t)claimed * 2ULL) ? ohdr->cap : (claimed < 32u ? 32u : claimed);
                    bf_cap_hdr_t *nhdr = (bf_cap_hdr_t *)bf_alloc(sizeof(bf_cap_hdr_t) + (size_t)ncap);
                    nhdr->cap = ncap;
                    nhdr->claimed = claimed;
                    uint8_t *nbuf = (uint8_t *)(nhdr + 1);
                    if (claimed) memcpy(nbuf, v.ptr, (size_t)claimed);
                    bf_gc_insert(t, v.ptr, 0xffffffffu, BF_V_BYTES, nbuf);
                    fwd = nbuf;
                }
                bf_val_t r = {v.kind, 0, 1, v.len, 0, fwd};
                return r;
            }
            if (v.len == 0u) {
                bf_val_t r = {v.kind, 0, 0, 0u, 0, ""};
                return r;
            }
            const void *fwd = bf_gc_lookup(t, v.ptr, v.len, BF_V_BYTES);
            if (!fwd) {
                char *dst = (char *)bf_alloc((size_t)v.len + 1u);
                memcpy(dst, v.ptr, (size_t)v.len);
                dst[v.len] = '\0';
                bf_gc_insert(t, v.ptr, v.len, BF_V_BYTES, dst);
                fwd = dst;
            }
            bf_val_t r = {v.kind, 0, 0, v.len, 0, fwd};
            return r;
        }
        case BF_V_TUP: {
            if (v.len == 0u || !v.ptr || !bf_in_slabs(t->old_slabs, v.ptr)) return v;
            const void *fwd = bf_gc_lookup(t, v.ptr, v.len, BF_V_TUP);
            if (!fwd) {
                bf_val_t *nbuf = (bf_val_t *)bf_alloc((size_t)v.len * sizeof(bf_val_t));
                bf_gc_insert(t, v.ptr, v.len, BF_V_TUP, nbuf);
                const bf_val_t *obuf = (const bf_val_t *)v.ptr;
                for (uint32_t i = 0; i < v.len; i++) nbuf[i] = bf_gc_copy_val(t, obuf[i]);
                fwd = nbuf;
            }
            bf_val_t r = {BF_V_TUP, 0, 0, v.len, 0, fwd};
            return r;
        }
        case BF_V_SUM: {
            if (!v.ptr || !bf_in_slabs(t->old_slabs, v.ptr)) return v;
            const void *fwd = bf_gc_lookup(t, v.ptr, 1u, BF_V_SUM);
            if (!fwd) {
                bf_val_t *slot = (bf_val_t *)bf_alloc(sizeof(bf_val_t));
                bf_gc_insert(t, v.ptr, 1u, BF_V_SUM, slot);
                *slot = bf_gc_copy_val(t, *((const bf_val_t *)v.ptr));
                fwd = slot;
            }
            bf_val_t r = {BF_V_SUM, v.tag, 0, 1u, 0, fwd};
            return r;
        }
        case BF_V_LIST: {
            if (!v.ptr || !bf_in_slabs(t->old_slabs, v.ptr)) return v;
            if (v.owned_cap) {
                const void *fwd = bf_gc_lookup(t, v.ptr, 0xffffffffu, BF_V_LIST);
                if (!fwd) {
                    const bf_cap_hdr_t *ohdr = ((const bf_cap_hdr_t *)v.ptr) - 1;
                    uint32_t claimed = ohdr->claimed >= v.len ? ohdr->claimed : v.len;
                    uint32_t ncap = (ohdr->cap <= (uint64_t)claimed * 2ULL) ? ohdr->cap : (claimed < 8u ? 8u : claimed);
                    bf_cap_hdr_t *nhdr = (bf_cap_hdr_t *)bf_alloc(sizeof(bf_cap_hdr_t) + (size_t)ncap * sizeof(bf_val_t));
                    nhdr->cap = ncap;
                    nhdr->claimed = claimed;
                    bf_val_t *nbuf = (bf_val_t *)(nhdr + 1);
                    bf_gc_insert(t, v.ptr, 0xffffffffu, BF_V_LIST, nbuf);
                    const bf_val_t *obuf = (const bf_val_t *)v.ptr;
                    for (uint32_t i = 0; i < claimed; i++) nbuf[i] = bf_gc_copy_val(t, obuf[i]);
                    fwd = nbuf;
                }
                bf_val_t r = {BF_V_LIST, 0, 1, v.len, 0, fwd};
                return r;
            }
            if (v.len == 0u) return v;
            const void *fwd = bf_gc_lookup(t, v.ptr, v.len, BF_V_LIST);
            if (!fwd) {
                bf_val_t *nbuf = (bf_val_t *)bf_alloc((size_t)v.len * sizeof(bf_val_t));
                bf_gc_insert(t, v.ptr, v.len, BF_V_LIST, nbuf);
                const bf_val_t *obuf = (const bf_val_t *)v.ptr;
                for (uint32_t i = 0; i < v.len; i++) nbuf[i] = bf_gc_copy_val(t, obuf[i]);
                fwd = nbuf;
            }
            bf_val_t r = {BF_V_LIST, 0, 0, v.len, 0, fwd};
            return r;
        }
        case BF_V_MAP: {
            if (v.len == 0u || !v.ptr || !bf_in_slabs(t->old_slabs, v.ptr)) return v;
            const void *fwd = bf_gc_lookup(t, v.ptr, v.len, BF_V_MAP);
            if (!fwd) {
                bf_pair_t *nbuf = (bf_pair_t *)bf_alloc((size_t)v.len * sizeof(bf_pair_t));
                bf_gc_insert(t, v.ptr, v.len, BF_V_MAP, nbuf);
                const bf_pair_t *obuf = (const bf_pair_t *)v.ptr;
                for (uint32_t i = 0; i < v.len; i++) {
                    nbuf[i].k = bf_gc_copy_val(t, obuf[i].k);
                    nbuf[i].v = bf_gc_copy_val(t, obuf[i].v);
                }
                fwd = nbuf;
            }
            bf_val_t r = {BF_V_MAP, 0, 0, v.len, 0, fwd};
            return r;
        }
        default:
            return v;
    }
}

BF_UNUSED static void bf_arena_gc(void) {
    if (!g_bf_rt.slab || !g_bf_rt.slab->prev) return;
    bf_gc_tab_t tab;
    tab.cap = 65536u;
    tab.count = 0u;
    tab.ents = (bf_gc_ent_t *)calloc(tab.cap, sizeof(bf_gc_ent_t));
    if (!tab.ents) return;
    tab.old_slabs = g_bf_rt.slab;
    g_bf_rt.slab = NULL;
    g_bf_rt.alloc_bytes = 0u;

    for (bf_gc_frame_t *f = g_bf_rt.gc_top; f; f = f->prev) {
        for (uint32_t i = 0; i < f->na; i++) f->a[i] = bf_gc_copy_val(&tab, f->a[i]);
        for (uint32_t i = 0; i < f->nr; i++) f->r[i] = bf_gc_copy_val(&tab, f->r[i]);
        for (uint32_t i = 0; i < f->nbp; i++) f->bp[i] = bf_gc_copy_val(&tab, f->bp[i]);
        if (f->res) *f->res = bf_gc_copy_val(&tab, *f->res);
    }

    bf_slab_t *cur = tab.old_slabs;
    while (cur) {
        bf_slab_t *prev = cur->prev;
        free(cur);
        cur = prev;
    }
    free(tab.ents);
    size_t live = g_bf_rt.alloc_bytes;
    size_t min_th = 256u * 1024u * 1024u;
    g_bf_rt.gc_threshold = (live * 2u > min_th) ? (live * 2u) : min_th;
}

BF_UNUSED static inline void bf_gc_check(void) {
    size_t th = g_bf_rt.gc_threshold ? g_bf_rt.gc_threshold : (256u * 1024u * 1024u);
    if (BF_UNLIKELY(g_bf_rt.alloc_bytes > th)) {
        bf_arena_gc();
    }
}

BF_UNUSED static inline bf_val_t bf_v_unit(void) { bf_val_t v = {BF_V_UNIT, 0, 0, 0, 0, NULL}; return v; }
BF_UNUSED static inline bf_val_t bf_v_bool(int b) { bf_val_t v = {BF_V_BOOL, 0, 0, 0, b ? 1 : 0, NULL}; return v; }
BF_UNUSED static inline bf_val_t bf_v_i64(int64_t x) { bf_val_t v = {BF_V_I64, 0, 0, 0, x, NULL}; return v; }
BF_UNUSED static inline bf_val_t bf_v_str(const char *s, uint32_t n) { bf_val_t v = {BF_V_STR, 0, 0, n, 0, s}; return v; }
BF_UNUSED static inline bf_val_t bf_v_bytes(const uint8_t *b, uint32_t n) { bf_val_t v = {BF_V_BYTES, 0, 0, n, 0, b}; return v; }

BF_UNUSED static bf_val_t bf_v_bytes_copy(const uint8_t *b, uint32_t n) {
    uint8_t *dst = (uint8_t *)bf_alloc(n ? (size_t)n : 1u);
    if (n > 0u) memcpy(dst, b, (size_t)n);
    bf_val_t v = {BF_V_BYTES, 0, 0, n, 0, dst};
    return v;
}

BF_UNUSED static bf_val_t bf_v_str_copy(const char *s, uint32_t n) {
    char *dst = (char *)bf_alloc((size_t)n + 1u);
    if (n > 0u) memcpy(dst, s, (size_t)n);
    dst[n] = '\0';
    bf_val_t v = {BF_V_STR, 0, 0, n, 0, dst};
    return v;
}

BF_UNUSED static bf_val_t bf_v_tup(const bf_val_t *xs, uint32_t n) {
    if (n == 0u) return bf_v_unit();
    bf_val_t *buf = (bf_val_t *)bf_alloc((size_t)n * sizeof(bf_val_t));
    memcpy(buf, xs, (size_t)n * sizeof(bf_val_t));
    bf_val_t v = {BF_V_TUP, 0, 0, n, 0, buf};
    return v;
}

BF_UNUSED static inline bf_val_t bf_v_proj(bf_val_t t, uint32_t idx) {
    if (idx >= t.len) bf_trap("E_RUNTIME", "tuple projection out of range");
    return ((const bf_val_t *)t.ptr)[idx];
}

BF_UNUSED static bf_val_t bf_v_inj(uint32_t tag, bf_val_t pay) {
    bf_val_t *slot = (bf_val_t *)bf_alloc(sizeof(bf_val_t));
    *slot = pay;
    bf_val_t v = {BF_V_SUM, (uint8_t)tag, 0, 1u, 0, slot};
    return v;
}

BF_UNUSED static inline bf_val_t bf_v_payload(bf_val_t s) {
    return *((const bf_val_t *)s.ptr);
}

BF_UNUSED static bf_val_t bf_v_list(const bf_val_t *xs, uint32_t n) {
    if (n == 0u) {
        bf_val_t v = {BF_V_LIST, 0, 0, 0u, 0, NULL};
        return v;
    }
    uint32_t cap = n < 8u ? 8u : n;
    bf_cap_hdr_t *hdr = (bf_cap_hdr_t *)bf_alloc(sizeof(bf_cap_hdr_t) + (size_t)cap * sizeof(bf_val_t));
    hdr->cap = cap;
    hdr->claimed = n;
    bf_val_t *buf = (bf_val_t *)(hdr + 1);
    memcpy(buf, xs, (size_t)n * sizeof(bf_val_t));
    bf_val_t v = {BF_V_LIST, 0, 1, n, 0, buf};
    return v;
}

BF_UNUSED static bf_val_t bf_v_map(const bf_pair_t *ps, uint32_t n) {
    bf_pair_t *buf = n ? (bf_pair_t *)bf_alloc((size_t)n * sizeof(bf_pair_t)) : NULL;
    if (n > 0u) memcpy(buf, ps, (size_t)n * sizeof(bf_pair_t));
    bf_val_t v = {BF_V_MAP, 0, 0, n, 0, buf};
    return v;
}

BF_UNUSED static inline bf_val_t bf_op_assert(bf_val_t ok) {
    if (!ok.i) bf_trap("E_TEST_ASSERT", "test assertion failed");
    return bf_v_unit();
}
BF_UNUSED static inline void bf_chk_pre(bf_val_t ok) {
    if (!ok.i) bf_trap("E_PRECONDITION", "precondition violated");
}
BF_UNUSED static inline void bf_chk_post(bf_val_t ok) {
    if (!ok.i) bf_trap("E_POSTCONDITION", "postcondition violated");
}
BF_UNUSED static inline void bf_chk_inv(bf_val_t ok) {
    if (!ok.i) bf_trap("E_LOOP_INVARIANT", "loop invariant violated");
}
BF_UNUSED static inline void bf_chk_fdec(int64_t cur, int64_t pdec, int has_pdec) {
    if (has_pdec) {
        if (cur < 0) bf_trap("E_DEC_NEGATIVE", "termination measure < 0");
        if (cur >= pdec) bf_trap("E_DEC_NOT_DECREASING", "termination measure did not decrease");
    }
}
BF_UNUSED static inline void bf_chk_ldec(int64_t *lprev, int *lhas, int lback, int64_t cur) {
    if (lback) {
        if (cur < 0) bf_trap("E_DEC_NEGATIVE", "loop termination measure < 0");
        if (*lhas && cur >= *lprev) bf_trap("E_DEC_NOT_DECREASING", "loop termination measure did not decrease");
    }
    *lprev = cur;
    *lhas = 1;
}

BF_UNUSED static inline bf_val_t bf_op_add(bf_val_t a, bf_val_t b) {
    int64_t r; if (__builtin_add_overflow(a.i, b.i, &r)) bf_trap("E_OVERFLOW", "i64 add overflow"); return bf_v_i64(r);
}
BF_UNUSED static inline bf_val_t bf_op_sub(bf_val_t a, bf_val_t b) {
    int64_t r; if (__builtin_sub_overflow(a.i, b.i, &r)) bf_trap("E_OVERFLOW", "i64 sub overflow"); return bf_v_i64(r);
}
BF_UNUSED static inline bf_val_t bf_op_mul(bf_val_t a, bf_val_t b) {
    int64_t r; if (__builtin_mul_overflow(a.i, b.i, &r)) bf_trap("E_OVERFLOW", "i64 mul overflow"); return bf_v_i64(r);
}
BF_UNUSED static inline bf_val_t bf_op_div(bf_val_t a, bf_val_t b) {
    if (b.i == 0) bf_trap("E_DIV_ZERO", "division by zero");
    if (a.i == (-9223372036854775807LL - 1LL) && b.i == -1) bf_trap("E_OVERFLOW", "MIN / -1 overflow");
    return bf_v_i64(a.i / b.i);
}
BF_UNUSED static inline bf_val_t bf_op_mod(bf_val_t a, bf_val_t b) {
    if (b.i == 0) bf_trap("E_DIV_ZERO", "modulo by zero");
    if (a.i == (-9223372036854775807LL - 1LL) && b.i == -1) bf_trap("E_OVERFLOW", "MIN % -1 overflow");
    return bf_v_i64(a.i % b.i);
}
BF_UNUSED static inline bf_val_t bf_op_neg(bf_val_t a) {
    if (a.i == (-9223372036854775807LL - 1LL)) bf_trap("E_OVERFLOW", "i64 neg overflow");
    return bf_v_i64(-a.i);
}
BF_UNUSED static inline bf_val_t bf_op_wadd(bf_val_t a, bf_val_t b) { return bf_v_i64((int64_t)((uint64_t)a.i + (uint64_t)b.i)); }
BF_UNUSED static inline bf_val_t bf_op_wsub(bf_val_t a, bf_val_t b) { return bf_v_i64((int64_t)((uint64_t)a.i - (uint64_t)b.i)); }
BF_UNUSED static inline bf_val_t bf_op_wmul(bf_val_t a, bf_val_t b) { return bf_v_i64((int64_t)((uint64_t)a.i * (uint64_t)b.i)); }
BF_UNUSED static inline bf_val_t bf_op_shl(bf_val_t a, bf_val_t b) { return bf_v_i64((int64_t)((uint64_t)a.i << ((uint64_t)b.i & 63u))); }
BF_UNUSED static inline bf_val_t bf_op_shr(bf_val_t a, bf_val_t b) { return bf_v_i64(a.i >> ((uint64_t)b.i & 63u)); }
BF_UNUSED static inline bf_val_t bf_op_ushr(bf_val_t a, bf_val_t b) { return bf_v_i64((int64_t)((uint64_t)a.i >> ((uint64_t)b.i & 63u))); }

BF_UNUSED static int bf_v_cmp(bf_val_t a, bf_val_t b) {
    if (a.kind != b.kind) return a.kind < b.kind ? -1 : 1;
    switch (a.kind) {
        case BF_V_UNIT: return 0;
        case BF_V_BOOL: case BF_V_I64: return a.i < b.i ? -1 : (a.i > b.i ? 1 : 0);
        case BF_V_BYTES: case BF_V_STR: {
            uint32_t n = a.len < b.len ? a.len : b.len;
            int c = n ? memcmp(a.ptr, b.ptr, (size_t)n) : 0;
            if (c != 0) return c < 0 ? -1 : 1;
            return a.len < b.len ? -1 : (a.len > b.len ? 1 : 0);
        }
        case BF_V_TUP: case BF_V_LIST: {
            uint32_t n = a.len < b.len ? a.len : b.len;
            const bf_val_t *pa = (const bf_val_t *)a.ptr, *pb = (const bf_val_t *)b.ptr;
            for (uint32_t i = 0; i < n; i++) { int c = bf_v_cmp(pa[i], pb[i]); if (c) return c; }
            return a.len < b.len ? -1 : (a.len > b.len ? 1 : 0);
        }
        case BF_V_SUM:
            return a.tag != b.tag ? (a.tag < b.tag ? -1 : 1) : bf_v_cmp(bf_v_payload(a), bf_v_payload(b));
        case BF_V_MAP: {
            uint32_t n = a.len < b.len ? a.len : b.len;
            const bf_pair_t *pa = (const bf_pair_t *)a.ptr, *pb = (const bf_pair_t *)b.ptr;
            for (uint32_t i = 0; i < n; i++) {
                int ck = bf_v_cmp(pa[i].k, pb[i].k); if (ck) return ck;
                int cv = bf_v_cmp(pa[i].v, pb[i].v); if (cv) return cv;
            }
            return a.len < b.len ? -1 : (a.len > b.len ? 1 : 0);
        }
        default: return 0;
    }
}

BF_UNUSED static bf_val_t bf_op_bcat(bf_val_t a, bf_val_t b) {
    if (b.len == 0u) return a;
    uint64_t total64 = (uint64_t)a.len + (uint64_t)b.len;
    if (total64 > 268435456ULL) bf_trap("E_HEAP_LIMIT", "byte sequence exceeds 256 MiB");
    uint32_t total = (uint32_t)total64;
    if (a.owned_cap && a.ptr) {
        bf_cap_hdr_t *hdr = ((bf_cap_hdr_t *)a.ptr) - 1;
        if (hdr->claimed == a.len && total <= hdr->cap) {
            hdr->claimed = total;
            uint8_t *dst = (uint8_t *)a.ptr;
            memcpy(dst + a.len, b.ptr, (size_t)b.len);
            bf_val_t r = {a.kind, 0, 1, total, 0, dst};
            return r;
        }
    }
    uint64_t cap64 = total64 < 32ULL ? 64ULL : (total64 * 2ULL);
    if (cap64 > 268435456ULL) cap64 = 268435456ULL;
    uint32_t cap = (uint32_t)cap64;
    bf_cap_hdr_t *hdr = (bf_cap_hdr_t *)bf_alloc(sizeof(bf_cap_hdr_t) + (size_t)cap);
    hdr->cap = cap;
    hdr->claimed = total;
    uint8_t *buf = (uint8_t *)(hdr + 1);
    if (a.len) memcpy(buf, a.ptr, (size_t)a.len);
    memcpy(buf + a.len, b.ptr, (size_t)b.len);
    bf_val_t r = {BF_V_BYTES, 0, 1, total, 0, buf};
    return r;
}
BF_UNUSED static bf_val_t bf_op_scat(bf_val_t a, bf_val_t b) {
    bf_val_t r = bf_op_bcat(a, b);
    r.kind = BF_V_STR;
    return r;
}
BF_UNUSED static bf_val_t bf_op_bslice(bf_val_t b, bf_val_t lo, bf_val_t hi) {
    if (lo.i < 0 || hi.i < lo.i || hi.i > (int64_t)b.len) return bf_v_inj(0u, bf_v_unit());
    return bf_v_inj(1u, bf_v_bytes(((const uint8_t *)b.ptr) + lo.i, (uint32_t)(hi.i - lo.i)));
}
BF_UNUSED static int bf_valid_utf8(const uint8_t *p, uint32_t n) {
    uint32_t i = 0u;
    while (i < n) {
        uint8_t c = p[i];
        if (c < 0x80u) { i += 1u; }
        else if ((c & 0xE0u) == 0xC0u && c >= 0xC2u && i + 1u < n && (p[i+1u] & 0xC0u) == 0x80u) { i += 2u; }
        else if ((c & 0xF0u) == 0xE0u && i + 2u < n && (p[i+1u] & 0xC0u) == 0x80u && (p[i+2u] & 0xC0u) == 0x80u) {
            if ((c == 0xE0u && p[i+1u] < 0xA0u) || (c == 0xEDu && p[i+1u] >= 0xA0u)) return 0;
            i += 3u;
        } else if ((c & 0xF8u) == 0xF0u && c <= 0xF4u && i + 3u < n && (p[i+1u] & 0xC0u) == 0x80u && (p[i+2u] & 0xC0u) == 0x80u && (p[i+3u] & 0xC0u) == 0x80u) {
            if ((c == 0xF0u && p[i+1u] < 0x90u) || (c == 0xF4u && p[i+1u] >= 0x90u)) return 0;
            i += 4u;
        } else return 0;
    }
    return 1;
}
BF_UNUSED static bf_val_t bf_op_b2s(bf_val_t b) {
    if (!bf_valid_utf8((const uint8_t *)b.ptr, b.len)) return bf_v_inj(0u, bf_v_unit());
    return bf_v_inj(1u, bf_v_str((const char *)b.ptr, b.len));
}
BF_UNUSED static bf_val_t bf_op_sslice(bf_val_t s, bf_val_t lo, bf_val_t hi) {
    if (lo.i < 0 || hi.i < lo.i || hi.i > (int64_t)s.len) return bf_v_inj(0u, bf_v_unit());
    const uint8_t *p = ((const uint8_t *)s.ptr) + lo.i;
    uint32_t len = (uint32_t)(hi.i - lo.i);
    if (!bf_valid_utf8(p, len)) return bf_v_inj(0u, bf_v_unit());
    return bf_v_inj(1u, bf_v_str((const char *)p, len));
}
BF_UNUSED static bf_val_t bf_op_bat(bf_val_t b, bf_val_t i) {
    if (i.i < 0 || i.i >= (int64_t)b.len) return bf_v_inj(0u, bf_v_unit());
    return bf_v_inj(1u, bf_v_i64((int64_t)((const uint8_t *)b.ptr)[i.i]));
}
BF_UNUSED static bf_val_t bf_op_lpush(bf_val_t xs, bf_val_t v) {
    uint32_t next_len = xs.len + 1u;
    if (xs.owned_cap && xs.ptr) {
        bf_cap_hdr_t *hdr = ((bf_cap_hdr_t *)xs.ptr) - 1;
        if (hdr->claimed == xs.len && next_len <= hdr->cap) {
            hdr->claimed = next_len;
            bf_val_t *dst = (bf_val_t *)xs.ptr;
            dst[xs.len] = v;
            bf_val_t r = {BF_V_LIST, 0, 1, next_len, 0, dst};
            return r;
        }
    }
    uint64_t cap64 = next_len < 8u ? 16ULL : ((uint64_t)next_len * 2ULL);
    if (cap64 > 0xffffffffULL) cap64 = 0xffffffffULL;
    uint32_t cap = (uint32_t)cap64;
    bf_cap_hdr_t *hdr = (bf_cap_hdr_t *)bf_alloc(sizeof(bf_cap_hdr_t) + (size_t)cap * sizeof(bf_val_t));
    hdr->cap = cap;
    hdr->claimed = next_len;
    bf_val_t *buf = (bf_val_t *)(hdr + 1);
    if (xs.len) memcpy(buf, xs.ptr, (size_t)xs.len * sizeof(bf_val_t));
    buf[xs.len] = v;
    bf_val_t r = {BF_V_LIST, 0, 1, next_len, 0, buf};
    return r;
}
BF_UNUSED static bf_val_t bf_op_lget(bf_val_t xs, bf_val_t i) {
    if (i.i < 0 || i.i >= (int64_t)xs.len) return bf_v_inj(0u, bf_v_unit());
    return bf_v_inj(1u, ((const bf_val_t *)xs.ptr)[i.i]);
}
BF_UNUSED static bf_val_t bf_op_lset(bf_val_t xs, bf_val_t i, bf_val_t v) {
    if (i.i < 0 || i.i >= (int64_t)xs.len) return bf_v_inj(0u, bf_v_unit());
    uint32_t cap = xs.len < 8u ? 8u : xs.len;
    bf_cap_hdr_t *hdr = (bf_cap_hdr_t *)bf_alloc(sizeof(bf_cap_hdr_t) + (size_t)cap * sizeof(bf_val_t));
    hdr->cap = cap;
    hdr->claimed = xs.len;
    bf_val_t *buf = (bf_val_t *)(hdr + 1);
    memcpy(buf, xs.ptr, (size_t)xs.len * sizeof(bf_val_t));
    buf[i.i] = v;
    bf_val_t r = {BF_V_LIST, 0, 1, xs.len, 0, buf};
    return bf_v_inj(1u, r);
}
BF_UNUSED static bf_val_t bf_op_mget(bf_val_t m, bf_val_t k) {
    const bf_pair_t *ps = (const bf_pair_t *)m.ptr;
    uint32_t lo = 0u, hi = m.len;
    while (lo < hi) {
        uint32_t mid = lo + ((hi - lo) >> 1);
        int c = bf_v_cmp(ps[mid].k, k);
        if (c == 0) return bf_v_inj(1u, ps[mid].v);
        if (c < 0) lo = mid + 1u;
        else hi = mid;
    }
    return bf_v_inj(0u, bf_v_unit());
}
BF_UNUSED static bf_val_t bf_op_mput(bf_val_t m, bf_val_t k, bf_val_t v) {
    const bf_pair_t *ps = (const bf_pair_t *)m.ptr;
    uint32_t lo = 0u, hi = m.len;
    while (lo < hi) {
        uint32_t mid = lo + ((hi - lo) >> 1);
        int c = bf_v_cmp(ps[mid].k, k);
        if (c == 0) {
            bf_pair_t *buf = (bf_pair_t *)bf_alloc((size_t)m.len * sizeof(bf_pair_t));
            memcpy(buf, ps, (size_t)m.len * sizeof(bf_pair_t));
            buf[mid].v = v;
            bf_val_t r = {BF_V_MAP, 0, 0, m.len, 0, buf};
            return r;
        }
        if (c < 0) lo = mid + 1u;
        else hi = mid;
    }
    bf_pair_t *buf = (bf_pair_t *)bf_alloc((size_t)(m.len + 1u) * sizeof(bf_pair_t));
    if (lo > 0u) memcpy(buf, ps, (size_t)lo * sizeof(bf_pair_t));
    buf[lo] = (bf_pair_t){k, v};
    if (lo < m.len) memcpy(buf + lo + 1u, ps + lo, (size_t)(m.len - lo) * sizeof(bf_pair_t));
    bf_val_t r = {BF_V_MAP, 0, 0, m.len + 1u, 0, buf};
    return r;
}
BF_UNUSED static bf_val_t bf_op_mdel(bf_val_t m, bf_val_t k) {
    const bf_pair_t *ps = (const bf_pair_t *)m.ptr;
    bf_pair_t *buf = m.len ? (bf_pair_t *)bf_alloc((size_t)m.len * sizeof(bf_pair_t)) : NULL;
    uint32_t out_n = 0u;
    for (uint32_t i = 0u; i < m.len; i++) if (bf_v_cmp(ps[i].k, k) != 0) buf[out_n++] = ps[i];
    bf_val_t r = {BF_V_MAP, 0, 0, out_n, 0, buf};
    return r;
}
BF_UNUSED static bf_val_t bf_op_mkeys(bf_val_t m) {
    const bf_pair_t *ps = (const bf_pair_t *)m.ptr;
    if (m.len == 0u) {
        bf_val_t r = {BF_V_LIST, 0, 0, 0u, 0, NULL};
        return r;
    }
    uint32_t cap = m.len < 8u ? 8u : m.len;
    bf_cap_hdr_t *hdr = (bf_cap_hdr_t *)bf_alloc(sizeof(bf_cap_hdr_t) + (size_t)cap * sizeof(bf_val_t));
    hdr->cap = cap;
    hdr->claimed = m.len;
    bf_val_t *buf = (bf_val_t *)(hdr + 1);
    for (uint32_t i = 0u; i < m.len; i++) buf[i] = ps[i].k;
    bf_val_t r = {BF_V_LIST, 0, 1, m.len, 0, buf};
    return r;
}

BF_UNUSED static bf_val_t bf_op_emit(bf_val_t s) {
    if (!g_bf_rt.allow_io && !g_bf_rt.on_emit) bf_trap("E_CAPABILITY", "io.out capability denied");
    if (g_bf_rt.on_emit) g_bf_rt.on_emit((const char *)s.ptr, s.len, g_bf_rt.ud);
    else if (s.len > 0u) { fwrite(s.ptr, 1u, (size_t)s.len, stdout); fputc('\n', stdout); }
    return bf_v_unit();
}
BF_UNUSED static bf_val_t bf_op_clock(void) {
    if (g_bf_rt.on_clock) return g_bf_rt.on_clock(g_bf_rt.ud);
    bf_trap("E_CAPABILITY", "clock capability denied");
}
BF_UNUSED static bf_val_t bf_op_rand(void) {
    if (g_bf_rt.on_rand) return g_bf_rt.on_rand(g_bf_rt.ud);
    bf_trap("E_CAPABILITY", "rand capability denied");
}
BF_UNUSED static bf_val_t bf_op_fs_read(bf_val_t path) {
    if (g_bf_rt.on_fs_read) return g_bf_rt.on_fs_read((const char *)path.ptr, path.len, g_bf_rt.ud);
    bf_trap("E_CAPABILITY", "fs.read capability denied");
}
BF_UNUSED static bf_val_t bf_op_net_call(bf_val_t url, bf_val_t body) {
    if (g_bf_rt.on_net_call) return g_bf_rt.on_net_call((const char *)url.ptr, url.len, (const uint8_t *)body.ptr, body.len, g_bf_rt.ud);
    bf_trap("E_CAPABILITY", "net capability denied");
}
BF_UNUSED static bf_val_t bf_op_fs_write(bf_val_t path, bf_val_t data, bf_val_t replace) {
    if (g_bf_rt.on_fs_write) return g_bf_rt.on_fs_write(path, data, replace.i != 0, g_bf_rt.ud);
    bf_trap("E_CAPABILITY", "fs.write capability denied");
}
BF_UNUSED static bf_val_t bf_op_fs_rename(bf_val_t from, bf_val_t to) {
    if (g_bf_rt.on_fs_rename) return g_bf_rt.on_fs_rename(from, to, g_bf_rt.ud);
    bf_trap("E_CAPABILITY", "fs.write capability denied");
}
BF_UNUSED static bf_val_t bf_op_fs_remove(bf_val_t path) {
    if (g_bf_rt.on_fs_remove) return g_bf_rt.on_fs_remove(path, g_bf_rt.ud);
    bf_trap("E_CAPABILITY", "fs.write capability denied");
}
BF_UNUSED static bf_val_t bf_op_hole(uint32_t hid) {
    (void)hid;
    bf_trap("E_HOLE_REACHED", "unfilled typed hole reached at runtime");
}

#endif /* BAIFAI_RT_H */
