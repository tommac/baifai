/* Isolated checked-wire tests. Stand-ins for compiled guest entry points
   deliberately include impossible results to exercise fail-closed paths. */
typedef unsigned char u8;
typedef unsigned long usize;
typedef unsigned long long u64;
typedef long long i64;
typedef struct { u64 tag; i64 n; const void *ptr; } V;
enum { UNIT, BOOL, INT, BYTES, STR, TUPLE, SUM, LIST, MAP };
static V vint(i64 n) { return (V){INT, n, 0}; }
static V vbool(int n) { return (V){BOOL, n, 0}; }
static V vstr(const void *p, usize n) { return (V){STR, (i64)n, p}; }
static V vproj(V v, usize i) { return ((const V *)v.ptr)[i]; }
static int truth(V v) { return v.n != 0; }
static i64 number(V v) { return v.n; }
static V catalog = {MAP, 0, 0};
static const usize asset_count = 1;
static V asset_mime(usize i) { (void)i; return vstr("text/html", 9); }
static V asset_body(usize i) { (void)i; return (V){BYTES, 4, "BODY"}; }
static V asset_tag(usize i) { (void)i; return vstr("\"abc\"", 5); }
static V bf_route(V,V,V,V,V);
static V bf_policy(V,V,V,V,V,V);
static V bf_conditional(V,V,V);
static V bf_representation(V,V,V,V,V);
static int send_bytes(const void *,usize);
#if !__STDC_HOSTED__
void *memcpy(void *dst, const void *src, usize size) {
    for (usize i=0; i<size; ++i) ((u8 *)dst)[i] = ((const u8 *)src)[i];
    return dst;
}
#else
extern void *memcpy(void *,const void *,usize);
#endif
#include "scgi.h"

static int fault, calls;
static u8 out[9000];
static usize used;
static int send_bytes(const void *p, usize n) {
    if (fault == 4 || n > sizeof out - used) return 0;
    memcpy(out + used, p, n);
    used += n;
    return 1;
}

static V bf_route(V app, V host, V method, V path, V map) {
    static V values[3];
    if (host.tag != STR || map.tag != MAP) return vint(0);
    int status = truth(app) ? 204 : sc_is(method, "POST") ? 405 :
        sc_is(path, "/") ? 200 : sc_is(path, "/missing") ? 404 : 301;
    values[0] = vint(status);
    values[1] = vint(fault == 1 ? 1 : 0);
    values[2] = vbool(sc_is(method,"GET") && (status == 200 || status == 404));
    return (V){TUPLE, 3, values};
}
static V bf_policy(V host, V method, V tls, V challenge, V limited, V mcp) {
    static V fields[5];
    if (!(sc_is(host, "baifai.dev") && sc_is(method, "POST") &&
          truth(tls) && !truth(challenge) && !truth(limited) && truth(mcp))) return vint(0);
    fields[0] = vstr("mcp", 3);
    fields[1] = vstr("max-age=5", 9);
    fields[2] = fault == 2 ? vstr("bad\r\n", 5) : vstr("nosniff", 7);
    fields[3] = fields[4] = vstr("", 0);
    return (V){TUPLE, 5, fields};
}
static V bf_conditional(V status, V validator, V tag) {
    ++calls;
    if (status.n == 200 && sc_is(tag, "\"abc\"") && sc_is(validator, "*")) return vint(304);
    return status;
}
static V bf_representation(V code, V mime, V size, V gzip, V range) {
    if (fault == 3 || code.n != 200 || !sc_is(mime, "text/html") || size.n != 4 || !truth(gzip) || truth(range))
        return vstr("unexpected", 10);
    return vstr("identity", 8);
}
static int verify(const char *payload, usize n, const char *expected) {
    used = 0;
    int ok = scgi((const u8 *)payload, n);
    if (!expected) return !ok && !used;
    return ok && sc_is(vstr(out, used), expected);
}

#define CHECK(payload, result) do { if (!verify(payload, sizeof(payload)-1, result)) return __LINE__; } while (0)
#define START "CONTENT_LENGTH\0" "0\0SCGI\0" "1\0CHANNEL\0"
#define HOST "\0HOST\0baifai.dev\0METHOD\0"
#define SITE START "site" HOST
#define GET SITE "GET\0TARGET\0"
#define VALID "\0VALIDATOR\0"
#define APP START "app\0HOST\0booksetter.com\0METHOD\0POST\0TARGET\0"
#define ASSET START "asset" HOST "GET\0GZIP\0" "1\0RANGE\0" "0\0TARGET\0"
#define EDGE START "edge" HOST "POST\0TLS\0" "1\0CHALLENGE\0" "0\0LIMITED\0" "0\0MCP\0"
#define BAD "Status: 400 Bad Request\r\nContent-Length: 0\r\n\r\n"
#define EMPTY "Content-Length: 0\r\n\r\n"
#define TAG "ETag: \"abc\"\r\n\r\n"
#define TYPE "Content-Type: text/html\r\nContent-Length: 4\r\n"
#define OK "Status: 200 OK\r\n" TYPE TAG
#define SITE_ROOT GET "/" VALID "\0"
#define DIRECT_ROOT ASSET "/" VALID "\0"
#define EIGHT "x,x,x,x,x,x,x,x,"

int main(void) {
    CHECK(SITE_ROOT, OK "BODY");
    CHECK(SITE "HEAD\0TARGET\0/" VALID "\0", OK);
    CHECK(GET "/docs?arg=?x" VALID "\0", "Status: 301 Moved Permanently\r\nLocation: /docs/?arg=?x\r\n" EMPTY);
    CHECK(GET "/missing" VALID "*\0", "Status: 404 Not Found\r\n" TYPE TAG "BODY");
    CHECK(SITE "POST\0TARGET\0/" VALID "\0", "Status: 405 Method Not Allowed\r\nAllow: GET, HEAD\r\n" EMPTY);
    CHECK(GET "/" VALID "\"old\",\t * \0", "Status: 304 Not Modified\r\n" TAG);
    calls = 0;
    CHECK(GET "/" VALID EIGHT EIGHT EIGHT EIGHT "*\0", OK "BODY");
    if (calls != 32) return __LINE__;
    CHECK(APP "-\0", "Status: 204 No Content\r\nX-WB-Site: book\r\n\r\n");
    CHECK(DIRECT_ROOT, "X-WB-Representation: identity\r\n" OK "BODY");
    CHECK(EDGE "1\0", "Status: 204 No Content\r\nX-WB-Action: mcp\r\nStrict-Transport-Security: max-age=5\r\nX-Content-Type-Options: nosniff\r\n\r\n");
    CHECK(APP "/\0", BAD);
    CHECK(ASSET "/?q" VALID "\0", BAD);
    CHECK(EDGE "true\0", BAD);
    CHECK(SITE_ROOT "HOST\0other\0", BAD);
    CHECK(GET "/\r\n" VALID "\0", BAD);
    CHECK(GET "/" VALID "hi\n\0", BAD);
    CHECK(GET "/" VALID "\377\0", BAD);
    CHECK(GET "//other" VALID "\0", (void *)0);
    CHECK(GET "/../other" VALID "\0", (void *)0);
    for (usize n = 0; n < sizeof(SITE_ROOT)-1; ++n)
        if (!verify(SITE_ROOT, n, BAD)) return __LINE__;
    if (!verify(SITE_ROOT, 12289, BAD)) return __LINE__;
    fault = 1;
    CHECK(SITE_ROOT, (void *)0);
    fault = 2;
    CHECK(EDGE "1\0", (void *)0);
    fault = 3;
    CHECK(DIRECT_ROOT, (void *)0);
    fault = 4;
    CHECK(SITE_ROOT, (void *)0);
    return 0;
}
