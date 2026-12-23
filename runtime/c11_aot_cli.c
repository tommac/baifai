/* Minimal CLI driver for AOT-compiled toolchain/c11_aot.bfc (50 lines, zero Rust). */
#include "baifai_rt.h"

bf_rt_ctx_t g_bf_rt = {0};

extern bf_val_t bf_aot_export_compile_bf_to_c11_library(bf_val_t bf_bytes, bf_val_t prefix);
extern bf_val_t bf_aot_export_compile_bf_to_c11_compiler_exe(bf_val_t bf_bytes, bf_val_t sha);

static uint8_t *read_all(const char *path, uint32_t *out_len) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return NULL; }
    long sz = ftell(f);
    if (sz < 0 || (uint64_t)sz > 0x7fffffffULL || fseek(f, 0, SEEK_SET) != 0) { fclose(f); return NULL; }
    uint8_t *buf = (uint8_t *)malloc(sz ? (size_t)sz : 1u);
    if (!buf || (sz > 0 && fread(buf, 1u, (size_t)sz, f) != (size_t)sz)) { free(buf); fclose(f); return NULL; }
    fclose(f);
    *out_len = (uint32_t)sz;
    return buf;
}

int main(int argc, char **argv) {
    if (argc != 5 || (strcmp(argv[1], "--lib") != 0 && strcmp(argv[1], "--compiler") != 0)) {
        fputs("usage: baifai-c11-aot (--lib <in.bf> <prefix> | --compiler <in.bf> <sha256>) <out.c>\n", stderr);
        return 1;
    }
    uint32_t in_len = 0;
    uint8_t *in_buf = read_all(argv[2], &in_len);
    if (!in_buf) { fprintf(stderr, "E_IO: failed reading %s\n", argv[2]); return 1; }
    bf_val_t arg1 = bf_v_str(argv[3], (uint32_t)strlen(argv[3]));
    bf_val_t res = strcmp(argv[1], "--lib") == 0
        ? bf_aot_export_compile_bf_to_c11_library(bf_v_bytes(in_buf, in_len), arg1)
        : bf_aot_export_compile_bf_to_c11_compiler_exe(bf_v_bytes(in_buf, in_len), arg1);
    if (res.kind != BF_V_SUM || res.tag == 0u) {
        if (res.kind == BF_V_SUM) {
            bf_val_t err = bf_v_payload(res);
            if (err.ptr && err.len) { fwrite(err.ptr, 1u, err.len, stderr); fputc('\n', stderr); }
        }
        free(in_buf); bf_arena_free_all();
        return 2;
    }
    bf_val_t c_src = bf_v_payload(res);
    FILE *fo = fopen(argv[4], "wb");
    if (!fo || (c_src.len && fwrite(c_src.ptr, 1u, c_src.len, fo) != c_src.len) || fclose(fo) != 0) {
        if (fo) fclose(fo);
        free(in_buf); bf_arena_free_all();
        return 1;
    }
    free(in_buf); bf_arena_free_all();
    return 0;
}
