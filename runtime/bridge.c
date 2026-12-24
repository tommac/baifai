/* Freestanding C11 in-memory module call router for separately AOT-compiled BAIFAI v2 modules. */
#include "baifai_rt.h"

#define DECL_WEAK_MOD(name) \
    __attribute__((weak)) int bf_##name##_call(const char *alias, const bf_val_t *args, uint32_t argc, bf_val_t *out)

DECL_WEAK_MOD(compiler);
DECL_WEAK_MOD(aot);
DECL_WEAK_MOD(cli_core);
DECL_WEAK_MOD(ed25519);
DECL_WEAK_MOD(bindgen);
DECL_WEAK_MOD(evolve);
DECL_WEAK_MOD(bf2p);
DECL_WEAK_MOD(compact);
DECL_WEAK_MOD(verify);
DECL_WEAK_MOD(vm_host);
DECL_WEAK_MOD(pol_guide_profiles);
DECL_WEAK_MOD(pol_mcp_discovery);
DECL_WEAK_MOD(pol_model_scope);
DECL_WEAK_MOD(pol_tax_and_triage);

typedef int (*bf_mod_fn_t)(const char *alias, const bf_val_t *args, uint32_t argc, bf_val_t *out);

static bf_mod_fn_t find_mod_fn(const char *name) {
    if (!strcmp(name, "compiler")) return bf_compiler_call;
    if (!strcmp(name, "aot")) return bf_aot_call;
    if (!strcmp(name, "cli_core")) return bf_cli_core_call;
    if (!strcmp(name, "ed25519")) return bf_ed25519_call;
    if (!strcmp(name, "bindgen")) return bf_bindgen_call;
    if (!strcmp(name, "evolve")) return bf_evolve_call;
    if (!strcmp(name, "bf2p")) return bf_bf2p_call;
    if (!strcmp(name, "compact")) return bf_compact_call;
    if (!strcmp(name, "verify")) return bf_verify_call;
    if (!strcmp(name, "vm_host")) return bf_vm_host_call;
    if (!strcmp(name, "pol_guide_profiles")) return bf_pol_guide_profiles_call;
    if (!strcmp(name, "pol_mcp_discovery")) return bf_pol_mcp_discovery_call;
    if (!strcmp(name, "pol_model_scope")) return bf_pol_model_scope_call;
    if (!strcmp(name, "pol_tax_and_triage")) return bf_pol_tax_and_triage_call;
    return NULL;
}

typedef struct { uint8_t *data; size_t len, cap; } bbuf_t;

static void bb_put(bbuf_t *b, const void *p, size_t n) {
    if (b->len + n > b->cap) {
        b->cap = (b->cap ? b->cap * 2u : 256u) + n;
        b->data = (uint8_t *)realloc(b->data, b->cap);
    }
    if (b->data && n) { memcpy(b->data + b->len, p, n); b->len += n; }
}
static void bb_u8(bbuf_t *b, uint8_t v) { bb_put(b, &v, 1u); }
static void bb_u32(bbuf_t *b, uint32_t v) {
    uint8_t w[4] = { (uint8_t)v, (uint8_t)(v >> 8), (uint8_t)(v >> 16), (uint8_t)(v >> 24) };
    bb_put(b, w, 4u);
}
static void bb_i64(bbuf_t *b, int64_t v) {
    uint64_t u = (uint64_t)v;
    uint8_t w[8];
    for (int i = 0; i < 8; i++) w[i] = (uint8_t)(u >> (i * 8));
    bb_put(b, w, 8u);
}

static void enc_val(bbuf_t *b, bf_val_t v) {
    bb_u8(b, v.kind);
    switch (v.kind) {
        case BF_V_UNIT: break;
        case BF_V_BOOL: bb_u8(b, v.i ? 1u : 0u); break;
        case BF_V_I64:  bb_i64(b, v.i); break;
        case BF_V_BYTES:
        case BF_V_STR:
            bb_u32(b, v.len);
            if (v.len) bb_put(b, v.ptr, v.len);
            break;
        case BF_V_TUP:
        case BF_V_LIST: {
            bb_u32(b, v.len);
            const bf_val_t *arr = (const bf_val_t *)v.ptr;
            for (uint32_t i = 0; i < v.len; i++) enc_val(b, arr[i]);
            break;
        }
        case BF_V_SUM:
            bb_u8(b, v.tag);
            enc_val(b, bf_v_payload(v));
            break;
        case BF_V_MAP: {
            bb_u32(b, v.len);
            const bf_pair_t *ps = (const bf_pair_t *)v.ptr;
            for (uint32_t i = 0; i < v.len; i++) { enc_val(b, ps[i].k); enc_val(b, ps[i].v); }
            break;
        }
        default: break;
    }
}

static int dec_u32(const uint8_t *p, uint32_t n, uint32_t *off, uint32_t *out) {
    if (*off + 4u > n) return 0;
    const uint8_t *q = p + *off;
    *out = (uint32_t)q[0] | ((uint32_t)q[1] << 8) | ((uint32_t)q[2] << 16) | ((uint32_t)q[3] << 24);
    *off += 4u;
    return 1;
}

static int dec_val(const uint8_t *p, uint32_t n, uint32_t *off, bf_val_t *out) {
    if (*off >= n) return 0;
    uint8_t k = p[(*off)++];
    switch (k) {
        case BF_V_UNIT: *out = bf_v_unit(); return 1;
        case BF_V_BOOL:
            if (*off >= n) return 0;
            *out = bf_v_bool(p[(*off)++] != 0u);
            return 1;
        case BF_V_I64: {
            if (*off + 8u > n) return 0;
            uint64_t u = 0;
            for (int i = 0; i < 8; i++) u |= ((uint64_t)p[*off + (uint32_t)i]) << (i * 8);
            *off += 8u;
            *out = bf_v_i64((int64_t)u);
            return 1;
        }
        case BF_V_BYTES: {
            uint32_t len = 0;
            if (!dec_u32(p, n, off, &len) || *off + len > n) return 0;
            *out = bf_v_bytes_copy(p + *off, len);
            *off += len;
            return 1;
        }
        case BF_V_STR: {
            uint32_t len = 0;
            if (!dec_u32(p, n, off, &len) || *off + len > n) return 0;
            *out = bf_v_str_copy((const char *)(p + *off), len);
            *off += len;
            return 1;
        }
        case BF_V_TUP: {
            uint32_t len = 0;
            if (!dec_u32(p, n, off, &len)) return 0;
            bf_val_t *arr = len ? (bf_val_t *)bf_alloc((size_t)len * sizeof(bf_val_t)) : NULL;
            for (uint32_t i = 0; i < len; i++) if (!dec_val(p, n, off, &arr[i])) return 0;
            *out = bf_v_tup(arr, len);
            return 1;
        }
        case BF_V_LIST: {
            uint32_t len = 0;
            if (!dec_u32(p, n, off, &len)) return 0;
            bf_val_t lst = bf_v_list(NULL, 0u);
            for (uint32_t i = 0; i < len; i++) {
                bf_val_t item;
                if (!dec_val(p, n, off, &item)) return 0;
                lst = bf_op_lpush(lst, item);
            }
            *out = lst;
            return 1;
        }
        case BF_V_SUM: {
            if (*off >= n) return 0;
            uint8_t tag = p[(*off)++];
            bf_val_t inner;
            if (!dec_val(p, n, off, &inner)) return 0;
            *out = bf_v_inj(tag, inner);
            return 1;
        }
        case BF_V_MAP: {
            uint32_t len = 0;
            if (!dec_u32(p, n, off, &len)) return 0;
            bf_val_t mp = bf_v_map(NULL, 0u);
            for (uint32_t i = 0; i < len; i++) {
                bf_val_t mk, mv;
                if (!dec_val(p, n, off, &mk) || !dec_val(p, n, off, &mv)) return 0;
                mp = bf_op_mput(mp, mk, mv);
            }
            *out = mp;
            return 1;
        }
        default: return 0;
    }
}

bf_val_t bf_bridge_dispatch(const char *ep, uint32_t elen, const uint8_t *pay, uint32_t plen) {
    if (elen < 7u || memcmp(ep, "@mod:", 5u) != 0) {
        return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE: bad endpoint", 22u));
    }
    const char *rest = ep + 5u;
    uint32_t rlen = elen - 5u;
    int counted = 0;
    if (rlen >= 8u && memcmp(rest, "counted:", 8u) == 0) {
        counted = 1;
        rest += 8u;
        rlen -= 8u;
    }
    const char *colon = (const char *)memchr(rest, ':', rlen);
    if (!colon) return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE: missing alias", 23u));
    size_t mlen = (size_t)(colon - rest);
    size_t alen = (size_t)rlen - mlen - 1u;
    if (mlen == 0u || mlen >= 64u || alen == 0u || alen >= 256u) {
        return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE: invalid module or alias length", 40u));
    }
    char mod_name[64], alias[256];
    memcpy(mod_name, rest, mlen); mod_name[mlen] = '\0';
    memcpy(alias, colon + 1, alen); alias[alen] = '\0';

    if (!strcmp(mod_name, "compiler_unchecked") && !strcmp(alias, "encode_wire")) {
        if (plen < 1u || pay[0] != 1u || !bf_compiler_call) {
            return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE: encode_wire args", 26u));
        }
        uint32_t off0 = 1u;
        bf_val_t wb;
        if (!dec_val(pay, plen, &off0, &wb)) return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE: decode", 16u));
        bf_val_t pd = bf_v_unit(), ld = bf_v_unit(), enc = bf_v_unit(), res_v;
        if (!bf_compiler_call("wire.parse_document", &wb, 1u, &pd) || pd.tag == 0u) res_v = pd;
        else {
            bf_val_t pp = bf_v_payload(pd);
            if (!bf_compiler_call("hash.integrate_wire_doc", &pp, 1u, &ld) || ld.tag == 0u) res_v = ld;
            else {
                bf_val_t lp = bf_v_payload(ld);
                if (!bf_compiler_call("bf.encode_module", &lp, 1u, &enc)) return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE", 8u));
                res_v = bf_v_inj(1u, enc);
            }
        }
        bbuf_t bb0 = {0};
        enc_val(&bb0, res_v);
        bf_val_t r0 = bf_v_inj(1u, bf_v_bytes_copy(bb0.data ? bb0.data : (const uint8_t *)"", (uint32_t)bb0.len));
        free(bb0.data);
        return r0;
    }

    bf_mod_fn_t fn = find_mod_fn(mod_name);
    if (!fn) return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE: module not linked", 27u));

    if (plen < 1u) return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE: empty payload", 23u));
    uint32_t argc = pay[0];
    if (argc > 16u) return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE: argc > 16", 19u));
    uint32_t off = 1u;
    bf_val_t args[16];
    for (uint32_t i = 0; i < argc; i++) {
        if (!dec_val(pay, plen, &off, &args[i])) {
            return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE: argument decode failed", 32u));
        }
    }

    bf_gc_frame_t *prev_gc = g_bf_rt.gc_top;
    int prev_armed = g_bf_rt.trap_armed;
    jmp_buf prev_env;
    if (prev_armed) memcpy(prev_env, g_bf_rt.trap_env, sizeof(jmp_buf));
    g_bf_rt.trap_armed = 1;
    if (setjmp(g_bf_rt.trap_env) != 0) {
        g_bf_rt.gc_top = prev_gc;
        g_bf_rt.trap_armed = prev_armed;
        if (prev_armed) memcpy(g_bf_rt.trap_env, prev_env, sizeof(jmp_buf));
        char tbuf[512];
        int tn = snprintf(tbuf, sizeof(tbuf), "%s: %s",
                          g_bf_rt.trap_code ? g_bf_rt.trap_code : "E_TRAP",
                          g_bf_rt.trap_msg ? g_bf_rt.trap_msg : "runtime trap");
        return bf_v_inj(0u, bf_v_str_copy(tbuf, tn > 0 ? (uint32_t)tn : 6u));
    }

    uint64_t s0 = g_bf_rt.steps, cs0 = g_bf_rt.contract_steps;
    bf_val_t out = bf_v_unit();
    int found = fn(alias, args, argc, &out);
    uint64_t ds = g_bf_rt.steps - s0, dcs = g_bf_rt.contract_steps - cs0;
    g_bf_rt.trap_armed = prev_armed;
    if (prev_armed) memcpy(g_bf_rt.trap_env, prev_env, sizeof(jmp_buf));

    if (!found) return bf_v_inj(0u, bf_v_str_copy("E_BRIDGE: export not found", 26u));

    if (counted) {
        bf_val_t xs[3] = { out, bf_v_i64((int64_t)ds), bf_v_i64((int64_t)dcs) };
        out = bf_v_tup(xs, 3u);
    }

    bbuf_t bb = {0};
    enc_val(&bb, out);
    bf_val_t res = bf_v_inj(1u, bf_v_bytes_copy(bb.data ? bb.data : (const uint8_t *)"", (uint32_t)bb.len));
    free(bb.data);
    return res;
}
