/* Zero-Rust guest pass capture binary (`target/release/examples/capture`) for Lean 4 / BAIFAIProver replay. */
#include "baifai_rt.h"
#include <ctype.h>
#include <sys/stat.h>

bf_rt_ctx_t g_bf_rt = {0};

#define REBUILT_SHA256 "4542965b0d9f24e64b836ee3ffa89f052a994f8381b8c882ae52fd8ca6906fe0"

extern int bf_compiler_call(const char *alias, const bf_val_t *args, uint32_t argc, bf_val_t *out);
extern bf_val_t bf_ed25519_export_sha256_hex(bf_val_t b);
extern bf_val_t bf_compact_export_lower_bfc(bf_val_t src);
extern bf_val_t bf_cli_core_export_inspect_source_json(bf_val_t bf, bf_val_t pretty);
extern bf_val_t bf_vm_host_export_check_bf_named_json(bf_val_t bf, bf_val_t label, bf_val_t strict);
extern bf_val_t bf_vm_host_export_capture_guest_passes(bf_val_t compiler_bf, bf_val_t wire_json);

static bf_val_t must_read_file(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f || fseek(f, 0, SEEK_END) != 0) { fprintf(stderr, "E_IO: cannot open %s\n", path); exit(1); }
    long sz = ftell(f);
    if (sz < 0 || fseek(f, 0, SEEK_SET) != 0) { fclose(f); exit(1); }
    uint8_t *buf = (uint8_t *)malloc(sz ? (size_t)sz : 1u);
    if (!buf || (sz > 0 && fread(buf, 1u, (size_t)sz, f) != (size_t)sz)) { fclose(f); exit(1); }
    fclose(f);
    return bf_v_bytes(buf, (uint32_t)sz);
}

static void must_write_file(const char *dir, const char *name, const void *data, size_t len) {
    char path[4096];
    snprintf(path, sizeof(path), "%s/%s", dir, name);
    FILE *f = fopen(path, "wb");
    if (!f || (len > 0u && fwrite(data, 1u, len, f) != len) || fclose(f) != 0) {
        fprintf(stderr, "E_IO: failed writing %s\n", path);
        exit(1);
    }
}

static void fput_json_str(FILE *f, const char *s, uint32_t len) {
    fputc('"', f);
    for (uint32_t i = 0; i < len; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c == '"') fputs("\\\"", f);
        else if (c == '\\') fputs("\\\\", f);
        else if (c == '\b') fputs("\\b", f);
        else if (c == '\f') fputs("\\f", f);
        else if (c == '\n') fputs("\\n", f);
        else if (c == '\r') fputs("\\r", f);
        else if (c == '\t') fputs("\\t", f);
        else if (c < 0x20u) fprintf(f, "\\u%04x", (unsigned)c);
        else fputc((int)c, f);
    }
    fputc('"', f);
}

static void write_val_json(FILE *f, bf_val_t v) {
    static const char hex[] = "0123456789abcdef";
    switch (v.kind) {
        case BF_V_UNIT: fputs("null", f); break;
        case BF_V_BOOL: fputs(v.i ? "true" : "false", f); break;
        case BF_V_I64:  fprintf(f, "%lld", (long long)v.i); break;
        case BF_V_BYTES: {
            fputs("{\"bytes\":\"", f);
            const uint8_t *p = (const uint8_t *)v.ptr;
            for (uint32_t i = 0; i < v.len; i++) {
                fputc(hex[p[i] >> 4], f);
                fputc(hex[p[i] & 15u], f);
            }
            fputs("\"}", f);
            break;
        }
        case BF_V_STR:
            fput_json_str(f, (const char *)v.ptr, v.len);
            break;
        case BF_V_TUP: {
            fputs("{\"tuple\":[", f);
            const bf_val_t *xs = (const bf_val_t *)v.ptr;
            for (uint32_t i = 0; i < v.len; i++) {
                if (i) fputc(',', f);
                write_val_json(f, xs[i]);
            }
            fputs("]}", f);
            break;
        }
        case BF_V_SUM:
            fprintf(f, "{\"tag\":%u,\"val\":", (unsigned)v.tag);
            write_val_json(f, bf_v_payload(v));
            fputc('}', f);
            break;
        case BF_V_LIST: {
            fputc('[', f);
            const bf_val_t *xs = (const bf_val_t *)v.ptr;
            for (uint32_t i = 0; i < v.len; i++) {
                if (i) fputc(',', f);
                write_val_json(f, xs[i]);
            }
            fputc(']', f);
            break;
        }
        case BF_V_MAP: {
            fputs("{\"map\":[", f);
            const bf_pair_t *ps = (const bf_pair_t *)v.ptr;
            for (uint32_t i = 0; i < v.len; i++) {
                if (i) fputc(',', f);
                fputc('[', f);
                write_val_json(f, ps[i].k);
                fputc(',', f);
                write_val_json(f, ps[i].v);
                fputc(']', f);
            }
            fputs("]}", f);
            break;
        }
        default: fputs("null", f); break;
    }
}

static void save_val_json(const char *dir, const char *name, bf_val_t v) {
    char path[4096];
    snprintf(path, sizeof(path), "%s/%s", dir, name);
    FILE *f = fopen(path, "wb");
    if (!f) { fprintf(stderr, "E_IO: cannot write %s\n", path); exit(1); }
    write_val_json(f, v);
    if (fclose(f) != 0) exit(1);
}

static bf_val_t call_linked_guest(const char *alias, bf_val_t arg, uint64_t *steps, uint64_t *csteps) {
    uint64_t s0 = g_bf_rt.steps, cs0 = g_bf_rt.contract_steps;
    bf_val_t out = bf_v_unit();
    if (!bf_compiler_call(alias, &arg, 1u, &out)) {
        fprintf(stderr, "E_CAPTURE: missing guest alias %s\n", alias);
        exit(1);
    }
    if (steps) *steps = g_bf_rt.steps - s0;
    if (csteps) *csteps = g_bf_rt.contract_steps - cs0;
    return out;
}

static void mkdirs(const char *dir) {
    char tmp[4096];
    snprintf(tmp, sizeof(tmp), "%s", dir);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/') { *p = '\0'; (void)mkdir(tmp, 0755); *p = '/'; }
    }
    (void)mkdir(tmp, 0755);
}

int main(int argc, char **argv) {
    if (argc != 4) {
        fputs("usage: capture <COMPILER.bf> <INPUT> <OUT_DIR>\n", stderr);
        return 1;
    }
    const char *out_dir = argv[3];
    mkdirs(out_dir);

    bf_val_t roots[8] = {0};
    bf_gc_frame_t gcf = { NULL, roots, NULL, NULL, NULL, 8u, 0u, 0u };
    g_bf_rt.gc_top = &gcf;
#define R_IMAGE    roots[0]
#define R_RAWSRC   roots[1]
#define R_COMPSHA  roots[2]
#define R_SRCSHA   roots[3]
#define R_WIRE     roots[4]
#define R_OUTBF    roots[5]
#define R_LINKED   roots[6]
#define R_PID      roots[7]

    R_IMAGE = must_read_file(argv[1]);
    R_RAWSRC = must_read_file(argv[2]);
    R_COMPSHA = bf_ed25519_export_sha256_hex(R_IMAGE);
    R_SRCSHA = bf_ed25519_export_sha256_hex(R_RAWSRC);

    int is_json = 0;
    const uint8_t *sp = (const uint8_t *)R_RAWSRC.ptr;
    for (uint32_t i = 0; i < R_RAWSRC.len; i++) {
        if (!isspace(sp[i])) { is_json = (sp[i] == '{'); break; }
    }

    int is_linked_rebuilt = (R_COMPSHA.len == 64u && memcmp(R_COMPSHA.ptr, REBUILT_SHA256, 64u) == 0);
    R_WIRE = R_RAWSRC;
    if (!is_json) {
        bf_val_t lres = bf_compact_export_lower_bfc(bf_v_str((const char *)R_RAWSRC.ptr, R_RAWSRC.len));
        if (lres.tag == 0u) {
            bf_val_t e = bf_v_payload(lres);
            fwrite(e.ptr, 1u, e.len, stderr); fputc('\n', stderr);
            return 1;
        }
        bf_val_t w0_str = bf_v_payload(lres);
        bf_val_t w0 = bf_v_bytes((const uint8_t *)w0_str.ptr, w0_str.len);
        bf_val_t tmp_bf_sum = call_linked_guest("selfhost.compile_wire_to_bf", w0, NULL, NULL);
        if (tmp_bf_sum.tag == 0u) { fputs("E_CAPTURE: compact bootstrap lower failed\n", stderr); return 1; }
        bf_val_t can_src = bf_cli_core_export_inspect_source_json(bf_v_payload(tmp_bf_sum), bf_v_bool(0));
        if (can_src.tag == 0u) { fputs("E_CAPTURE: inspect_source_json failed\n", stderr); return 1; }
        bf_val_t cs = bf_v_payload(can_src);
        R_WIRE = bf_v_bytes((const uint8_t *)cs.ptr, cs.len);
    }

    if (!is_linked_rebuilt) {
        bf_val_t files_res = bf_vm_host_export_capture_guest_passes(R_IMAGE, R_WIRE);
        if (files_res.tag == 0u) {
            bf_val_t e = bf_v_payload(files_res);
            fwrite(e.ptr, 1u, e.len, stderr); fputc('\n', stderr);
            return 1;
        }
        bf_val_t lst = bf_v_payload(files_res);
        const bf_val_t *arr = (const bf_val_t *)lst.ptr;
        for (uint32_t i = 0; i < lst.len; i++) {
            bf_val_t fn = bf_v_proj(arr[i], 0u), fb = bf_v_proj(arr[i], 1u);
            char fname[256];
            memcpy(fname, fn.ptr, fn.len); fname[fn.len] = '\0';
            if (!is_json && strcmp(fname, "build.json") == 0 && fb.len > 1u) {
                char *ext = (char *)malloc((size_t)fb.len + 256u);
                memcpy(ext, fb.ptr, fb.len - 1u);
                int n = snprintf(ext + fb.len - 1u, 256u, ",\"frontend\":\"compact\",\"source_sha256\":\"%.*s\"}",
                                 (int)R_SRCSHA.len, (const char *)R_SRCSHA.ptr);
                must_write_file(out_dir, fname, ext, (size_t)(fb.len - 1u) + (size_t)n);
                free(ext);
            } else {
                must_write_file(out_dir, fname, fb.ptr, fb.len);
            }
        }
        bf_arena_free_all();
        return 0;
    }

    uint64_t c_steps = 0, k_steps = 0;
    bf_val_t built_sum = call_linked_guest("selfhost.compile_wire_to_bf", R_WIRE, &c_steps, &k_steps);
    if (built_sum.tag == 0u) {
        bf_val_t e = bf_v_payload(built_sum);
        fwrite(e.ptr, 1u, e.len, stderr); fputc('\n', stderr);
        return 1;
    }
    R_OUTBF = bf_v_payload(built_sum);

    bf_val_t chk_res = bf_vm_host_export_check_bf_named_json(R_OUTBF, bf_v_str("guest output", 12u), bf_v_bool(0));
    if (chk_res.tag == 0u) {
        bf_val_t e = bf_v_payload(chk_res);
        fwrite(e.ptr, 1u, e.len, stderr); fputc('\n', stderr);
        return 1;
    }

    bf_val_t p1 = call_linked_guest("wire.parse_document", R_WIRE, NULL, NULL);
    save_val_json(out_dir, "parsed.json", p1);
    if (p1.tag != 1u) { fputs("E_CAPTURE: wire.parse_document rejected\n", stderr); return 1; }

    bf_val_t p2 = call_linked_guest("hash.integrate_wire_doc", bf_v_payload(p1), NULL, NULL);
    save_val_json(out_dir, "linked.json", p2);
    if (p2.tag != 1u) { fputs("E_CAPTURE: hash.integrate_wire_doc rejected\n", stderr); return 1; }

    R_LINKED = bf_v_payload(p2);
    bf_val_t p3 = call_linked_guest("check.check_module", R_LINKED, NULL, NULL);
    save_val_json(out_dir, "checked.json", p3);
    if (p3.tag != 1u) { fputs("E_CAPTURE: check.check_module rejected\n", stderr); return 1; }

    R_PID = bf_v_payload(p3);
    bf_val_t encoded = call_linked_guest("bf.encode_module", R_LINKED, NULL, NULL);
    if (encoded.kind != BF_V_BYTES || encoded.len != R_OUTBF.len ||
        (R_OUTBF.len > 0u && memcmp(encoded.ptr, R_OUTBF.ptr, R_OUTBF.len) != 0)) {
        fputs("E_CAPTURE: guest entry and individual passes disagree\n", stderr);
        return 1;
    }

    const bf_val_t *l_fields = (const bf_val_t *)R_LINKED.ptr;
    uint32_t node_count = (R_LINKED.kind == BF_V_TUP && R_LINKED.len >= 3u) ? l_fields[2].len : 0u;
    bf_val_t wire_sha = bf_ed25519_export_sha256_hex(R_WIRE);
    bf_val_t out_sha = bf_ed25519_export_sha256_hex(R_OUTBF);

    must_write_file(out_dir, "source.json", R_WIRE.ptr, R_WIRE.len);
    must_write_file(out_dir, "output.bf", R_OUTBF.ptr, R_OUTBF.len);

    char bpath[4096];
    snprintf(bpath, sizeof(bpath), "%s/build.json", out_dir);
    FILE *bf = fopen(bpath, "wb");
    if (!bf) return 1;
    fprintf(bf,
            "{\"bf_bytes\":%u,\"compile_steps\":%llu,\"compiler_sha256\":\"%.*s\","
            "\"contract_steps\":%llu,\"cross_checked\":true",
            R_OUTBF.len, (unsigned long long)c_steps,
            (int)R_COMPSHA.len, (const char *)R_COMPSHA.ptr,
            (unsigned long long)k_steps);
    if (!is_json) {
        fprintf(bf, ",\"frontend\":\"compact\"");
    }
    fprintf(bf,
            ",\"nodes\":%u,\"partial\":false,\"program_id\":\"%.*s\",\"sha256\":\"%.*s\"",
            node_count,
            (int)R_PID.len, (const char *)R_PID.ptr,
            (int)out_sha.len, (const char *)out_sha.ptr);
    if (!is_json) {
        fprintf(bf, ",\"source_sha256\":\"%.*s\"", (int)R_SRCSHA.len, (const char *)R_SRCSHA.ptr);
    }
    fprintf(bf, ",\"success\":true,\"wire_sha256\":\"%.*s\"}",
            (int)wire_sha.len, (const char *)wire_sha.ptr);
    fclose(bf);
    bf_arena_free_all();
    return 0;
}
