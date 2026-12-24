/* fs_write, fs_rename and fs_remove on POSIX. A true result means the change is on the drive, not in its cache:
 * macOS needs F_FULLFSYNC for that, Linux fsync. BAIFAI_FS_FLUSH=os stops at the operating system instead, which
 * survives a killed process but not a power cut. Names are resolved when the file is named, so a write cannot land in
 * a directory that was moved away meanwhile. Include after baifai_rt.h and the definition of g_bf_rt. */
#ifndef BAIFAI_FS_H
#define BAIFAI_FS_H
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#ifdef __linux__
#include <sys/syscall.h>
extern long syscall(long number, ...);
#endif

/* A test build may stop or fail the process at any one step; see runtime/baifai_fault.h. */
#ifdef BF_FS_FAULT
#include "baifai_fault.h"
#else
#define BF_FS_STEP(what, call) (call)
#endif

static bf_val_t fs_err(const char *code, const char *what, int e) {
    char m[256];
    int n = e ? snprintf(m, sizeof(m), "%s: %s: %s", code, what, strerror(e)) : snprintf(m, sizeof(m), "%s: %s", code, what);
    return bf_v_inj(0u, bf_v_str_copy(m, (uint32_t)(n < (int)sizeof(m) ? n : (int)sizeof(m) - 1)));
}
static bf_val_t fs_yes(int b) { return bf_v_inj(1u, bf_v_bool(b)); }

/* Host keys such as @env: are not files. */
static int fs_path(bf_val_t v, char out[PATH_MAX]) {
    const char *p = (const char *)v.ptr;
    if (v.len == 0u || v.len >= PATH_MAX - 40u || p[0] == '@' || memchr(p, 0, v.len)) return -1;
    memcpy(out, p, v.len);
    out[v.len] = 0;
    return 0;
}
/* Directory that holds the last component; a trailing slash belongs to the name. */
static void fs_parent(const char *path, char out[PATH_MAX]) {
    size_t n = strlen(path);
    while (n > 1 && path[n - 1] == '/') n--;
    while (n > 0 && path[n - 1] != '/') n--;
    if (n == 0) { strcpy(out, "."); return; }
    while (n > 1 && path[n - 1] == '/') n--;
    memcpy(out, path, n);
    out[n] = 0;
}

static int fs_os_only(void) { const char *e = getenv("BAIFAI_FS_FLUSH"); return e && !strcmp(e, "os"); }
/* Everything written so far reaches the drive before this returns. */
static int fs_flush(int fd) {
#ifdef F_FULLFSYNC
    if (!fs_os_only() && fcntl(fd, F_FULLFSYNC) == 0) return 0;
    if (!fs_os_only() && errno != ENOTSUP && errno != EINVAL && errno != ENOTTY) return -1;
#endif
    return fsync(fd);
}
/* Contents reach the drive no later than anything flushed after them. */
static int fs_order(int fd) {
#ifdef F_BARRIERFSYNC
    if (!fs_os_only() && fcntl(fd, F_BARRIERFSYNC) == 0) return 0;
    return fs_flush(fd);
#else
    return fsync(fd);
#endif
}
static int fs_open_dir(const char *dir) { return open(dir, O_RDONLY | O_DIRECTORY | O_CLOEXEC); }
/* Flush the directory that was open before the change, and its successor if the path now leads elsewhere. */
static int fs_flush_dir(int fd, const char *dir) {
    struct stat a, b;
    if (BF_FS_STEP("flushdir", fs_flush(fd)) != 0) return -1;
    if (fstat(fd, &a) == 0 && stat(dir, &b) == 0 && (a.st_ino != b.st_ino || a.st_dev != b.st_dev)) {
        int f2 = fs_open_dir(dir);
        int r = f2 < 0 ? 0 : fs_flush(f2);
        if (f2 >= 0) close(f2);
        return r;
    }
    return 0;
}

/* Rename that fails with EEXIST instead of overwriting. */
static int fs_rename_new(const char *from, const char *to) {
    int r = -1;
#if defined(RENAME_EXCL)
    r = renamex_np(from, to, RENAME_EXCL);
#elif defined(SYS_renameat2)
    r = (int)syscall(SYS_renameat2, AT_FDCWD, from, AT_FDCWD, to, 1u);
#else
    errno = ENOSYS;
#endif
    if (r == 0 || (errno != ENOTSUP && errno != EINVAL && errno != ENOSYS)) return r;
    if ((r = link(from, to)) == 0) (void)unlink(from);
    return r;
}

static bf_val_t fs_host_write(bf_val_t path, bf_val_t data, int replace, void *ud) {
    (void)ud;
    static unsigned long long seq = 0;
    char p[PATH_MAX], dir[PATH_MAX], tmp[PATH_MAX + 64];
    int is_dir = path.len > 0u && ((const char *)path.ptr)[path.len - 1u] == '/';
    if (fs_path(path, p) != 0 || (is_dir && data.len > 0u)) return fs_err("E_PATH", "not a writable path", 0);
    fs_parent(p, dir);
    struct stat st;
    if (!replace && lstat(p, &st) == 0) return fs_yes(0);
    int dfd = fs_open_dir(dir);
    if (dfd < 0) return fs_err("E_IO", "parent directory", errno);
    if (is_dir) {
        if (BF_FS_STEP("mkdir", mkdir(p, 0777)) != 0) {
            int e = errno, there = stat(p, &st) == 0 && S_ISDIR(st.st_mode);
            close(dfd);
            return e == EEXIST && (there || !replace) ? fs_yes(replace) : fs_err("E_IO", "make directory", e);
        }
    } else {
        int fd = -1, e = 0;
        for (int tries = 0; fd < 0 && tries < 100; tries++) {
            snprintf(tmp, sizeof(tmp), "%s/.w%ld.%llu", dir, (long)getpid(), ++seq);
            fd = (int)BF_FS_STEP("open", open(tmp, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0666));
            if (fd < 0 && errno != EEXIST) break;
        }
        if (fd < 0) { e = errno; close(dfd); return fs_err("E_IO", "create", e); }
        const uint8_t *b = (const uint8_t *)data.ptr;
        for (size_t at = 0; at < data.len && !e;) {
            ssize_t k = (ssize_t)BF_FS_STEP("write", write(fd, b + at, data.len - at));
            if (k > 0) at += (size_t)k;
            else if (k == 0 || errno != EINTR) e = k == 0 ? ENOSPC : errno;
        }
        if (!e && BF_FS_STEP("flush", fs_order(fd)) != 0) e = errno;
        if (close(fd) != 0 && !e) e = errno;
        if (!e && BF_FS_STEP("name", replace ? rename(tmp, p) : fs_rename_new(tmp, p)) != 0) e = errno;
        if (e) {
            (void)unlink(tmp);
            close(dfd);
            return e == EEXIST && !replace ? fs_yes(0) : fs_err("E_IO", "write; the name is unchanged", e);
        }
    }
    int bad = fs_flush_dir(dfd, dir), e = errno;
    close(dfd);
    return bad ? fs_err("E_UNSURE", "named, but a power cut may undo it", e) : fs_yes(1);
}

static bf_val_t fs_host_rename(bf_val_t from, bf_val_t to, void *ud) {
    (void)ud;
    char a[PATH_MAX], b[PATH_MAX], da[PATH_MAX], db[PATH_MAX];
    if (fs_path(from, a) != 0 || fs_path(to, b) != 0) return fs_err("E_PATH", "not a writable path", 0);
    fs_parent(a, da);
    fs_parent(b, db);
    struct stat st;
    if (lstat(a, &st) != 0 && errno == ENOENT) return fs_yes(0);
    if (!strcmp(a, b)) return fs_err("E_EXISTS", "target name is taken", 0); /* macOS calls this a success */
    int fa = fs_open_dir(da), fb = fs_open_dir(db), e = errno;
    if (fa < 0 || fb < 0) {
        if (fa >= 0) close(fa);
        if (fb >= 0) close(fb);
        return fs_err("E_IO", "parent directory", e);
    }
    bf_val_t r = fs_yes(1);
    if (BF_FS_STEP("rename", fs_rename_new(a, b)) != 0) {
        e = errno;
        if (e == EEXIST || e == ENOTEMPTY) r = fs_err("E_EXISTS", "target name is taken", 0);
        else if (e == ENOENT && lstat(a, &st) != 0 && errno == ENOENT) r = fs_yes(0);
        else r = fs_err("E_IO", "rename", e);
    } else if (fs_flush_dir(fb, db) != 0 || (strcmp(da, db) != 0 && fs_flush_dir(fa, da) != 0)) {
        r = fs_err("E_UNSURE", "renamed, but a power cut may undo it", errno);
    }
    close(fa);
    close(fb);
    return r;
}

/* One file, link or empty directory. The removal is not flushed: a power cut may bring the name back. */
static bf_val_t fs_host_remove(bf_val_t path, void *ud) {
    (void)ud;
    char p[PATH_MAX];
    struct stat st;
    if (fs_path(path, p) != 0) return fs_err("E_PATH", "not a writable path", 0);
    if (lstat(p, &st) != 0) return errno == ENOENT || errno == ENOTDIR ? fs_yes(0) : fs_err("E_IO", "remove", errno);
    if (BF_FS_STEP("remove", S_ISDIR(st.st_mode) ? rmdir(p) : unlink(p)) == 0) return fs_yes(1);
    if (errno == ENOENT) return fs_yes(0);
    if (errno == ENOTEMPTY || errno == EEXIST) return fs_err("E_NOT_EMPTY", "directory has entries", 0);
    return fs_err("E_IO", "remove", errno);
}

static void fs_host_install(void) {
    signal(SIGXFSZ, SIG_IGN); /* a file size limit is an error to report, not a reason to die */
    g_bf_rt.on_fs_write = fs_host_write;
    g_bf_rt.on_fs_rename = fs_host_rename;
    g_bf_rt.on_fs_remove = fs_host_remove;
}
#endif /* BAIFAI_FS_H */
