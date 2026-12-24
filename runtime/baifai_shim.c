/* Tier-0 Constitutional OS Syscall Shim for Zero-Rust BAIFAI (strictly <= 250 physical lines). */
#define _POSIX_C_SOURCE 200809L
#define _DARWIN_C_SOURCE 1
#include "baifai_rt.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

bf_rt_ctx_t g_bf_rt = {0};
#include "baifai_fs.h"
static const char *g_argv0 = "baifai";
static uint64_t g_tmp_seq = 0;

extern bf_val_t bf_driver_export_cli_main(bf_val_t argv_list);
extern bf_val_t bf_driver_export_serve_init(void);
extern bf_val_t bf_driver_export_serve_line(bf_val_t state, bf_val_t line);
BF_UNUSED __attribute__((weak)) bf_val_t bf_bridge_dispatch(const char *ep, uint32_t elen, const uint8_t *pay, uint32_t plen);

typedef struct { char *data; size_t len, cap; } sbuf_t;
static void sb_add(sbuf_t *b, const void *p, size_t n) {
    if (b->len + n + 1 > b->cap) {
        b->cap = (b->cap ? b->cap * 2 : 1024) + n;
        b->data = (char *)realloc(b->data, b->cap);
    }
    if (b->data && n) { memcpy(b->data + b->len, p, n); b->len += n; b->data[b->len] = 0; }
}

static int cmp_cstr(const void *a, const void *b) { return strcmp(*(const char *const *)a, *(const char *const *)b); }

static void walk_tree(const char *root, const char *rel, sbuf_t *out) {
    char full[PATH_MAX];
    snprintf(full, sizeof(full), rel[0] ? "%s/%s" : "%s", root, rel);
    DIR *d = opendir(full);
    if (!d) return;
    char **names = NULL; size_t cnt = 0, cap = 0;
    struct dirent *e;
    while ((e = readdir(d)) != NULL) {
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..") || !strcmp(e->d_name, ".git") || !strcmp(e->d_name, ".claude") || !strcmp(e->d_name, "target")) continue;
        if (cnt == cap) { cap = cap ? cap * 2 : 32; names = (char **)realloc(names, cap * sizeof(char *)); }
        names[cnt++] = strdup(e->d_name);
    }
    closedir(d);
    if (cnt > 1) qsort(names, cnt, sizeof(char *), cmp_cstr);
    for (size_t i = 0; i < cnt; i++) {
        char sub[PATH_MAX], sfull[PATH_MAX];
        snprintf(sub, sizeof(sub), rel[0] ? "%s/%s" : "%s", rel, names[i]);
        snprintf(sfull, sizeof(sfull), "%s/%s", root, sub);
        struct stat st;
        if (lstat(sfull, &st) == 0) {
            if (S_ISDIR(st.st_mode)) walk_tree(root, sub, out);
            else if (S_ISREG(st.st_mode)) { sb_add(out, sub, strlen(sub)); sb_add(out, "\n", 1); }
        }
        free(names[i]);
    }
    free(names);
}

static bf_val_t shim_fs_read(const char *raw, uint32_t len, void *ud) {
    (void)ud;
    char key[PATH_MAX];
    if (len >= sizeof(key)) return bf_v_inj(0u, bf_v_unit());
    memcpy(key, raw, len); key[len] = 0;
    if (!strncmp(key, "@env:", 5)) {
        const char *v = getenv(key + 5);
        return v ? bf_v_inj(1u, bf_v_bytes_copy((const uint8_t *)v, (uint32_t)strlen(v))) : bf_v_inj(0u, bf_v_unit());
    }
    if (!strcmp(key, "@exe:")) {
        char rp[PATH_MAX];
        const char *r = realpath(g_argv0, rp) ? rp : g_argv0;
        return bf_v_inj(1u, bf_v_bytes_copy((const uint8_t *)r, (uint32_t)strlen(r)));
    }
    if (!strcmp(key, "@cwd:")) {
        char cw[PATH_MAX];
        return getcwd(cw, sizeof(cw)) ? bf_v_inj(1u, bf_v_bytes_copy((const uint8_t *)cw, (uint32_t)strlen(cw))) : bf_v_inj(0u, bf_v_unit());
    }
    if (!strcmp(key, "@rand:32")) {
        uint8_t rb[32]; int fd = open("/dev/urandom", O_RDONLY);
        if (fd < 0 || read(fd, rb, 32) != 32) { if (fd >= 0) close(fd); return bf_v_inj(0u, bf_v_unit()); }
        close(fd);
        return bf_v_inj(1u, bf_v_bytes_copy(rb, 32u));
    }
    if (!strncmp(key, "@dir:", 5)) {
        DIR *d = opendir(key + 5);
        if (!d) return bf_v_inj(0u, bf_v_unit());
        char **ns = NULL; size_t cnt = 0, cap = 0; struct dirent *e;
        while ((e = readdir(d)) != NULL) {
            if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
            if (cnt == cap) { cap = cap ? cap * 2 : 32; ns = (char **)realloc(ns, cap * sizeof(char *)); }
            ns[cnt++] = strdup(e->d_name);
        }
        closedir(d);
        if (cnt > 1) qsort(ns, cnt, sizeof(char *), cmp_cstr);
        sbuf_t sb = {0};
        for (size_t i = 0; i < cnt; i++) { sb_add(&sb, ns[i], strlen(ns[i])); sb_add(&sb, "\n", 1); free(ns[i]); }
        free(ns);
        bf_val_t r = bf_v_inj(1u, bf_v_bytes_copy((const uint8_t *)(sb.data ? sb.data : ""), (uint32_t)sb.len));
        free(sb.data); return r;
    }
    if (!strncmp(key, "@tree:", 6)) {
        sbuf_t sb = {0}; walk_tree(key + 6, "", &sb);
        bf_val_t r = bf_v_inj(1u, bf_v_bytes_copy((const uint8_t *)(sb.data ? sb.data : ""), (uint32_t)sb.len));
        free(sb.data); return r;
    }
    FILE *f = !strcmp(key, "-") ? stdin : fopen(key, "rb");
    if (!f) return bf_v_inj(0u, bf_v_unit());
    sbuf_t sb = {0}; char chunk[16384]; size_t n;
    while ((n = fread(chunk, 1, sizeof(chunk), f)) > 0) sb_add(&sb, chunk, n);
    int ferr = ferror(f);
    if (f != stdin) fclose(f);
    if (ferr) { free(sb.data); return bf_v_inj(0u, bf_v_unit()); }
    bf_val_t r = bf_v_inj(1u, bf_v_bytes_copy((const uint8_t *)(sb.data ? sb.data : ""), (uint32_t)sb.len));
    free(sb.data); return r;
}

static bf_val_t shim_clock(void *ud) {
    (void)ud; struct timespec ts; clock_gettime(CLOCK_REALTIME, &ts);
    return bf_v_i64((int64_t)ts.tv_sec * 1000LL + (int64_t)(ts.tv_nsec / 1000000L));
}
static bf_val_t shim_rand(void *ud) {
    (void)ud; int64_t x = 0; int fd = open("/dev/urandom", O_RDONLY);
    if (fd >= 0) { (void)read(fd, &x, sizeof(x)); close(fd); }
    return bf_v_i64(x);
}

static bf_val_t shim_net_call(const char *ep, uint32_t elen, const uint8_t *pay, uint32_t plen, void *ud) {
    (void)ud;
    if (elen >= 5 && !memcmp(ep, "@mod:", 5) && bf_bridge_dispatch) return bf_bridge_dispatch(ep, elen, pay, plen);
    if (elen < 6 || memcmp(ep, "@proc:", 6)) return bf_v_inj(0u, bf_v_str_copy("E_CAPABILITY: unsupported endpoint", 34u));
    int clean_env = (elen >= 11 && !memcmp(ep, "@proc:gate:", 11));
    uint32_t off = clean_env ? 11u : 6u;
    char *spec = (char *)malloc((size_t)(elen - off) + 1u);
    memcpy(spec, ep + off, elen - off); spec[elen - off] = 0;
    char *av[64]; int ac = 0;
    for (char *tok = strtok(spec, "\t"); tok && ac < 63; tok = strtok(NULL, "\t")) av[ac++] = tok;
    av[ac] = NULL;
    if (ac == 0) { free(spec); return bf_v_inj(0u, bf_v_str_copy("E_IO: empty command", 19u)); }
    int pin[2], pout[2];
    if (pipe(pin) != 0 || pipe(pout) != 0) { free(spec); return bf_v_inj(0u, bf_v_str_copy("E_IO: pipe failed", 17u)); }
    pid_t pid = fork();
    if (pid == 0) {
        if (clean_env) { unsetenv("BAIFAI_ROOT_KEY_JSON"); unsetenv("BAIFAI_ROOT_SIGNING_KEY"); unsetenv("GITHUB_TOKEN"); unsetenv("GH_TOKEN"); unsetenv("PYTHONPATH"); }
        dup2(pin[0], STDIN_FILENO); dup2(pout[1], STDOUT_FILENO);
        close(pin[0]); close(pin[1]); close(pout[0]); close(pout[1]);
        execvp(av[0], av); _exit(127);
    }
    close(pin[0]); close(pout[1]); free(spec);
    size_t wr = 0;
    while (wr < plen) { ssize_t k = write(pin[1], pay + wr, plen - wr); if (k <= 0) break; wr += (size_t)k; }
    close(pin[1]);
    sbuf_t sb = {0}; char buf[8192]; ssize_t nr;
    while ((nr = read(pout[0], buf, sizeof(buf))) > 0) sb_add(&sb, buf, (size_t)nr);
    close(pout[0]);
    int st = 0; waitpid(pid, &st, 0);
    bf_val_t res = (WIFEXITED(st) && WEXITSTATUS(st) == 0)
        ? bf_v_inj(1u, bf_v_bytes_copy((const uint8_t *)(sb.data ? sb.data : ""), (uint32_t)sb.len))
        : bf_v_inj(0u, bf_v_str_copy(sb.data ? sb.data : "E_PROC", (uint32_t)(sb.data ? sb.len : 6u)));
    free(sb.data); return res;
}

static int ensure_parents(const char *path) {
    char tmp[PATH_MAX]; snprintf(tmp, sizeof(tmp), "%s", path);
    for (char *p = tmp + 1; *p; p++) if (*p == '/') { *p = 0; (void)mkdir(tmp, 0755); *p = '/'; }
    return 0;
}
static int atomic_write(const char *path, const uint8_t *data, uint32_t len) {
    ensure_parents(path);
    char tmp[PATH_MAX]; snprintf(tmp, sizeof(tmp), "%s.tmp.%d.%llu", path, (int)getpid(), (unsigned long long)(++g_tmp_seq));
    int fd = open(tmp, O_WRONLY | O_CREAT | O_EXCL, 0644);
    if (fd < 0) return -1;
    uint32_t wr = 0;
    while (wr < len) { ssize_t k = write(fd, data + wr, len - wr); if (k <= 0) { close(fd); unlink(tmp); return -1; } wr += (uint32_t)k; }
    if (fsync(fd) != 0 || close(fd) != 0 || rename(tmp, path) != 0) { unlink(tmp); return -1; }
    return 0;
}

static int apply_writes(bf_val_t files) {
    const bf_val_t *arr = (const bf_val_t *)files.ptr;
    for (uint32_t i = 0; i < files.len; i++) {
        bf_val_t p = bf_v_proj(arr[i], 0u), b = bf_v_proj(arr[i], 1u);
        char path[PATH_MAX]; if (p.len >= sizeof(path)) return -1;
        memcpy(path, p.ptr, p.len); path[p.len] = 0;
        if (atomic_write(path, (const uint8_t *)b.ptr, b.len) != 0) return -1;
    }
    return 0;
}

int main(int argc, char **argv) {
    struct rlimit rl;
    if (getrlimit(RLIMIT_STACK, &rl) == 0 && rl.rlim_cur < (64u << 20)) {
        rl.rlim_cur = rl.rlim_max < (64u << 20) ? rl.rlim_max : (64u << 20);
        (void)setrlimit(RLIMIT_STACK, &rl);
    }
    g_argv0 = argc > 0 ? argv[0] : "baifai";
    g_bf_rt.on_fs_read = shim_fs_read; g_bf_rt.on_clock = shim_clock;
    g_bf_rt.on_rand = shim_rand; g_bf_rt.on_net_call = shim_net_call; fs_host_install();
    if (argc >= 2 && !strcmp(argv[1], "serve")) {
        bf_val_t st = bf_driver_export_serve_init();
        char *line = NULL; size_t cap = 0; ssize_t n;
        while ((n = getline(&line, &cap, stdin)) > 0) {
            bf_val_t r = bf_driver_export_serve_line(st, bf_v_str_copy(line, (uint32_t)n));
            st = bf_v_proj(r, 0u);
            if (apply_writes(bf_v_proj(r, 1u)) != 0) break;
            bf_val_t out = bf_v_proj(r, 2u);
            if (out.len) { fwrite(out.ptr, 1, out.len, stdout); fflush(stdout); }
        }
        free(line); bf_arena_free_all(); return 0;
    }
    bf_val_t args = bf_v_list(NULL, 0u);
    for (int i = 0; i < argc; i++) args = bf_op_lpush(args, bf_v_str(argv[i], (uint32_t)strlen(argv[i])));
    bf_val_t res = bf_driver_export_cli_main(args);
    int code = (int)bf_v_proj(res, 0u).i;
    if (apply_writes(bf_v_proj(res, 1u)) != 0) { fputs("E_IO: atomic write failed\n", stderr); code = 1; }
    bf_val_t out = bf_v_proj(res, 2u), err = bf_v_proj(res, 3u);
    if (out.len) fwrite(out.ptr, 1, out.len, stdout);
    if (err.len) fwrite(err.ptr, 1, err.len, stderr);
    bf_arena_free_all();
    return code;
}
