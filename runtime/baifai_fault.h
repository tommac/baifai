/* Test builds only (-DBF_FS_FAULT). BF_FS_FAULT="n mode" acts on the n-th file-system step of the process, counted from 1:
 * mode k kills it before the step, a kills it after, e fails the step with EIO and leaves the disk alone, x runs the shell
 * command in BF_FS_RUN before the step and waits for it: whatever that command does lands exactly between two steps of this process.
 * BF_FS_COUNT=path writes the number of steps at exit, so a test can visit every one. Never link this into a release. */
#ifndef BAIFAI_FAULT_H
#define BAIFAI_FAULT_H
static long fs_fault_n = 0;
static void fs_fault_report(void) {
    const char *p = getenv("BF_FS_COUNT");
    FILE *f = p ? fopen(p, "w") : NULL;
    if (f) { fprintf(f, "%ld", fs_fault_n); fclose(f); }
}
static int fs_fault_is(char mode) {
    const char *e = getenv("BF_FS_FAULT");
    char *m = NULL;
    long n = e ? strtol(e, &m, 10) : 0;
    return e && n == fs_fault_n && m[0] == ' ' && m[1] == mode;
}
static int fs_fault_before(void) {
    if (++fs_fault_n == 1) atexit(fs_fault_report);
    if (fs_fault_is('k')) raise(SIGKILL);
    if (fs_fault_is('x')) {
        const char *run = getenv("BF_FS_RUN");
        unsetenv("BF_FS_FAULT"); /* the command chooses its own fault */
        if (run && system(run) == -1) abort();
    }
    if (!fs_fault_is('e')) return 0;
    errno = EIO;
    return 1;
}
static long fs_fault_after(long r) { if (fs_fault_is('a')) raise(SIGKILL); return r; }
#define BF_FS_STEP(what, call) (fs_fault_before() ? -1 : fs_fault_after((long)(call)))
#endif
