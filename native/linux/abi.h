/* Minimal Linux userspace ABI. No CRT, libc, loader or general syscall
 * operation exposed to the guest. LP64, little-endian, 64-bit time. */
typedef unsigned char u8;
typedef unsigned long usize;
typedef unsigned long long u64;
typedef long long i64;
_Static_assert(sizeof(long)==8 && sizeof(void*)==8, "LP64 required");

#if defined(__x86_64__)
__asm__(".text\n.global _start\n_start: mov %rsp,%rdi; and $-16,%rsp; call boot; ud2");
enum { READ=0, WRITE=1, CLOSE=3, MMAP=9, GETPID=39, SOCKET=41, SENDTO=44,
    BIND=49, LISTEN=50, CLONE=56, EXIT=60, WAIT4=61, GETPPID=110, PRCTL=157,
    CLOCK=228, OPENAT=257, PPOLL=271, ACCEPT4=288 };
static inline long kernel(long n,long a,long b,long c,long d,long e,long f) {
    register long r10 __asm__("r10")=d, r8 __asm__("r8")=e, r9 __asm__("r9")=f;
    __asm__ volatile("syscall" : "+a"(n) : "D"(a),"S"(b),"d"(c),
                     "r"(r10),"r"(r8),"r"(r9) : "rcx","r11","memory","cc");
    return n;
}
#elif defined(__aarch64__)
__asm__(".text\n.global _start\n_start: mov x0,sp; bl boot; brk #0");
enum { READ=63, WRITE=64, CLOSE=57, MMAP=222, GETPID=172, SOCKET=198, SENDTO=206,
    BIND=200, LISTEN=201, CLONE=220, EXIT=93, WAIT4=260, GETPPID=173, PRCTL=167,
    CLOCK=113, OPENAT=56, PPOLL=73, ACCEPT4=242 };
static inline long kernel(long n,long a,long b,long c,long d,long e,long f) {
    register long x8 __asm__("x8")=n, x0 __asm__("x0")=a, x1 __asm__("x1")=b,
        x2 __asm__("x2")=c, x3 __asm__("x3")=d, x4 __asm__("x4")=e, x5 __asm__("x5")=f;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8),"r"(x1),"r"(x2),"r"(x3),
                     "r"(x4),"r"(x5) : "memory","cc");
    return x0;
}
#else
#error Unsupported Linux architecture
#endif

#define sys3(n,a,b,c) kernel(n,(long)(a),(long)(b),(long)(c),0,0,0)
static _Noreturn void finish(long rc) { sys3(EXIT,rc,0,0); __builtin_trap(); }
static _Noreturn void fault(void) { finish(111); }
usize __stack_chk_guard;
_Noreturn void __stack_chk_fail(void) { fault(); }

void *memcpy(void *dst,const void *src,usize n) {
    for (usize i=0;i<n;i++) ((u8*)dst)[i]=((const u8*)src)[i];
    return dst;
}
void *memset(void *dst,int c,usize n) {
    for (usize i=0;i<n;i++) ((u8*)dst)[i]=(u8)c;
    return dst;
}
void *memmove(void *dst,const void *src,usize n) {
    if ((usize)dst <= (usize)src) return memcpy(dst,src,n);
    while (n) { n--; ((u8*)dst)[n]=((const u8*)src)[n]; }
    return dst;
}
static usize length(const char *s) { usize i=0; while(s[i]) ++i; return i; }
static int is(const char *s,const char *t) {
    while(*s && *s==*t) { s++; t++; }
    return *s==*t;
}
static void close_fd(int fd) { sys3(CLOSE,fd,0,0); }
static i64 now_ns(void) {
    long ts[2];
    if (sys3(CLOCK,1,ts,0)) fault(); /* CLOCK_MONOTONIC */
    return ts[0]*1000000000LL+ts[1];
}
static int listener=-1, client=-1, stdio_mode, mcp_mode;
static const char *socket_path, *bundle;
static i64 deadline;

/* One absolute timeout across every fragment and partial write. */
static int ready(short events) {
    struct { int fd; short events, revents; } p={client,events,0};
    for (;;) {
        i64 ns=deadline-now_ns();
        if (ns<=0) return 0;
        long timeout[2]={ns/1000000000,ns%1000000000};
        long rc=sys3(PPOLL,&p,1,timeout);
        if (rc!=-4) return rc==1 && (p.revents & events);
    }
}
static long read_some(void *p,usize n) {
    while (stdio_mode || ready(1)) {
        long rc=sys3(READ,client,p,n);
        if (rc!=-4 && (stdio_mode || rc!=-11)) return rc;
    }
    return -1;
}
static int write_all(const u8 *p,usize n) {
    while (n) {
        if (!stdio_mode && !ready(4)) return 0;
        long rc=stdio_mode ? sys3(WRITE,1,p,n) :
            kernel(SENDTO,client,(long)p,n,0x4000,0,0); /* MSG_NOSIGNAL */
        if (rc==-4 || (!stdio_mode && rc==-11)) continue;
        if (rc<=0) return 0;
        p+=rc; n-=(usize)rc;
    }
    return 1;
}

/* Shared monotonic token budget, 10/s burst 30. Hash collisions share the
 * stricter budget. Fixed storage, no per-peer allocations or external state. */
static i64 *buckets;
static u64 bucket_seed;
static int peer_limited(const u8 *ip,usize n) {
    if (!n || n>45 || !buckets) return 1;
    u64 h=bucket_seed;
    for (usize i=0;i<n;i++) h=(h^ip[i])*1099511628211ULL;
    i64 *slot=buckets+(h>>48);
    i64 now=now_ns(), old=__atomic_load_n(slot,__ATOMIC_RELAXED);
    for (;;) {
        if (old>now+2900000000LL) return 1;
        i64 next=(old>now?old:now)+100000000;
        if (__atomic_compare_exchange_n(slot,&old,next,0,__ATOMIC_RELAXED,__ATOMIC_RELAXED)) return 0;
    }
}
static int workers(int count) {
    if (count!=4) return 0;
    if (mcp_mode) {
        long p=kernel(MMAP,0,65536*sizeof(i64),3,0x21,-1,0); /* shared, anonymous */
        if (p<0) return 0;
        buckets=(i64*)p;
    }
    long parent=sys3(GETPID,0,0,0);
    for (int i=0;i<count;i++) {
        long pid=sys3(CLONE,17,0,0); /* fork semantics, SIGCHLD */
        if (pid<0) fault();
        if (!pid) {
            if (sys3(PRCTL,1,9,0) || sys3(GETPPID,0,0,0)!=parent) fault();
            return 1;
        }
    }
    close_fd(listener);
    while (sys3(WAIT4,-1,0,0)==-4) {}
    /* Losing a worker invalidates the group. systemd restarts the unit. */
    fault();
}
static int bind_socket(void) {
    struct { unsigned short family; char path[108]; } address={1,{0}};
    usize n=length(socket_path);
    if (!n || n>=sizeof address.path || socket_path[0]!='/') return 0;
    memcpy(address.path,socket_path,n);
    /* Never unlink an existing path. Parent directory is service-private. */
    return !sys3(BIND,listener,&address,3+n);
}
