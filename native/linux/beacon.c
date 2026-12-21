#include "abi.h"
#include "values.h"

static V checked(V x) { if (!truth(x)) fault(); return (V){0}; }
static void decrease(i64 *last,V x) {
    i64 n=number(x);
    if (n<0 || (*last>=0 && n>=*last)) fault();
    *last=n;
}
static V net_call(V,V);
static V fs_read(V);
#include "program.h"
#include "assets.h"

/* Compare a release one component at a time, without following symlinks.
 * File names are generated constants. Only embedded bytes are ever served. */
static int open_part(int dir,const char *name,int directory) {
#if defined(__aarch64__)
    int flag=040000;
#else
    int flag=0200000;
#endif
    return sys3(OPENAT,dir,name,04000 | (flag<<1) | (directory ? flag : 0));
}
static int open_path(int root,const char *path,int directory) {
    int fd=root;
    while (*path) {
        char part[256];
        usize n=0;
        while (*path && *path!='/') {
            if (n==255) { if (fd!=root) close_fd(fd); return -1; }
            part[n++]=*path++;
        }
        part[n]=0;
        int next=n && !is(part,"..") ? open_part(fd,part,directory || *path) : -1;
        if (fd!=root) close_fd(fd);
        if (next<0) return -1;
        fd=next;
        if (*path) ++path;
    }
    return fd;
}
static int matches(int root,const char *path,V data) {
    int fd=open_path(root,path,0);
    if (fd<0) return 0;
    const u8 *bytes=data.ptr;
    usize n=value_len(data,BYTES);
    u8 buf[16384];
    int ok=0;
    for (;;) {
        long k=sys3(READ,fd,buf,sizeof buf);
        if (k==-4) continue;
        if (!k) { ok=!n; break; }
        if (k<0 || (usize)k>n) break;
        for (long i=0;i<k;i++) if (*bytes++!=buf[i]) goto done;
        n-=k;
    }
done:
    close_fd(fd);
    return ok;
}
static int verify_release(void) {
    if (!bundle) return 1;
    int base=open_part(-100,*bundle=='/'?"/":".",1);
    if (base<0) return 0;
    int dir=open_path(base,bundle+(*bundle=='/'),1);
    if (dir!=base) close_fd(base);
    if (dir<0) return 0;
    int ok=matches(dir,"manifest.json",embedded_manifest()) && matches(dir,"server.bf",certificate());
    for (usize i=0;ok && i<asset_count;i++) ok=matches(dir,asset_path(i),asset_body(i));
    close_fd(dir);
    return ok;
}

static u8 request[12295], header[8704];
static usize received, header_size;
static V body;
static int send_bytes(const void *p,usize n) {
    if (header_size) {
        if (body.tag!=UNIT) return 0;
        body=vbytes(p,n);
    } else {
        if (!n || n>sizeof header) return 0;
        memcpy(header,p,n);
        header_size=n;
    }
    return 1;
}
#include "scgi.h"

enum { RPC_MAX = 2<<20 };
static u8 rpc_storage[512+RPC_MAX];
#define rpc_buffer (rpc_storage+512)
static usize rpc_used;
static int rpc_overflow;
static void rpc_reset(void) { rpc_used=0; rpc_overflow=0; }
static void rpc_put(const void *p,usize n) {
    if (rpc_overflow || n>RPC_MAX-rpc_used) { rpc_overflow=1; return; }
    memcpy(rpc_buffer+rpc_used,p,n);
    rpc_used+=n;
}
static void rpc_text(const char *s) { rpc_put(s,length(s)); }
static void rpc_string(const u8 *p,usize n) {
    const char *hex="0123456789abcdef";
    rpc_text("\"");
    usize start=0;
    for (usize i=0;i<n;i++) {
        u8 c=p[i];
        if (c>=32 && c!='"' && c!='\\') continue;
        rpc_put(p+start,i-start);
        if (c<32) {
            rpc_text("\\u00");
            rpc_put(hex+(c>>4),1);
            rpc_put(hex+(c&15),1);
        } else { rpc_text("\\"); rpc_put(p+i,1); }
        start=i+1;
    }
    if (n>start) rpc_put(p+start,n-start);
    rpc_text("\"");
}
static void rpc_object_begin(void);
static int mcp_headers(const u8*,usize,const u8*,usize,const u8*,usize,int);
#include "index.h"
#include "rpc.h"
#include "http.h"

static V fs_read(V name) {
    if (sc_is(name,"response.body")) return body.tag==BYTES ? value_some(body) : value_none();
    if (sc_is(name,"embedded.manifest") ||
        (sc_is(name,"release.manifest") && verify_release())) return value_some(embedded_manifest());
    return value_none();
}
static V io_result(int ok) {
    return ok ? value_some(vbytes("",0)) : vinj(0,vstr("io",2));
}
static V net_call(V name,V input) {
    usize n=value_len(input,BYTES);
    const u8 *data=input.ptr;
    if (sc_is(name,"unix.socket")) {
        if (!stdio_mode) listener=sys3(SOCKET,1,1,0); /* AF_UNIX, SOCK_STREAM */
        return io_result(stdio_mode || listener>=0);
    }
    if (sc_is(name,"unix.bind")) return io_result(stdio_mode || bind_socket());
    if (sc_is(name,"unix.listen"))
        return io_result(n==1 && data[0]==64 && (stdio_mode || !sys3(LISTEN,listener,data[0],0)));
    if (sc_is(name,"unix.workers")) return io_result(n==1 && (stdio_mode || workers(data[0])));
    if (sc_is(name,"unix.accept")) {
        /* Only constant guest strings and catalog entries span this boundary. */
        reset_arena();
        received=header_size=0; body=(V){0};
        if (stdio_mode) client=0;
        else {
            do client=kernel(ACCEPT4,listener,0,0,04000,0,0);
            while (client==-4 || client==-103);
            if (client<0) return io_result(0);
            deadline=now_ns()+3000000000LL;
        }
        return value_some(vbytes("m",mcp_mode));
    }
    if (sc_is(name,"unix.close")) {
        if (!stdio_mode) close_fd(client);
        client=-1;
        return value_some(vbytes("q",stdio_mode));
    }
    if (sc_is(name,"unix.write")) return io_result(write_all(data,n));
    if (mcp_mode) {
        if (sc_is(name,"http.read")) return value_some(http_read());
        if (sc_is(name,"http.reply")) return value_some(http_reply(input));
    } else {
        if (sc_is(name,"unix.read")) {
            long k=read_some(request+received,sizeof request-received);
            if (k<=0) return io_result(0);
            received+=(usize)k;
            return value_some(vbytes(request,received));
        }
        if (sc_is(name,"scgi.reply") && scgi(data,n) && header_size)
            return value_some(vbytes(header,header_size));
    }
    return io_result(0);
}

static int run(usize argc,const char **argv) {
    init_catalog();
    if (argc==2 && is(argv[1],"--self-test")) { self_test(); return 0; }
    if (argc!=3 && !(argc==4 && is(argv[2],"--mcp"))) return 64;
    bundle=is(argv[1],"--embedded") ? 0 : argv[1];
    mcp_mode=argc==4;
    socket_path=argv[argc-1];
    stdio_mode=!mcp_mode && is(socket_path,"--stdio");
    return truth(bf_serve()) ? 0 : 1;
}

__attribute__((no_stack_protector,noreturn)) void boot(usize *stack) {
    usize argc=*stack++;
    usize *aux=stack+argc+1;
    while (*aux++) {}
    for (;aux[0];aux+=2) {
        if (aux[0]==25) { /* Linux AT_RANDOM */
            const u8 *p=(const u8*)aux[1];
            for (int i=0;i<8;i++) {
                __stack_chk_guard=(__stack_chk_guard<<8)|p[i];
                bucket_seed=(bucket_seed<<8)|p[i+8];
            }
        }
    }
    if (!__stack_chk_guard) fault();
    finish(run(argc,(const char**)stack));
}
