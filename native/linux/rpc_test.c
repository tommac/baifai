/* Independent, freestanding adapter tests. The HTTP and catalog callbacks
   below are stand-ins. Check escaped IDs, resource errors, dispatch count
   and each side of the byte, node, key and depth budgets. */
typedef unsigned char u8;
typedef unsigned long usize;
#if __STDC_HOSTED__
extern void *memcpy(void *, const void *, usize);
#else
void *memcpy(void *dst, const void *src, usize n) {
    for (usize i = 0; i < n; ++i) ((u8 *)dst)[i] = ((const u8 *)src)[i];
    return dst;
}
#endif

static void rpc_text(const char *);
static void rpc_put(const void *, usize);
static void rpc_string(const u8 *, usize);
static void rpc_reset(void);
static int value_utf8(const u8 *, usize);
static int mcp_headers(const u8 *, usize, const u8 *, usize, const u8 *, usize, int);
static void mcp_tools(void);
static void mcp_resources(void);
static int mcp_search(const u8 *, usize);
static int mcp_fetch(const u8 *, usize);
static int mcp_read(const u8 *, usize);
#include "rpc.h"

static int value_utf8(const u8 *p, usize n) {
    for (usize i = 0; i < n;) {
        unsigned c = p[i++];
        if (c < 128) continue;
        if (c < 194 || c > 244) return 0;
        usize len = c < 224 ? 1 : c < 240 ? 2 : 3;
        if (n - i < len) return 0;
        c &= 63U >> len;
        for (usize j = 0; j < len; ++j) {
            if ((p[i] & 192) != 128) return 0;
            c = (c << 6) | (p[i++] & 63);
        }
        if ((len == 2 && c < 2048) || (len == 3 && c < 65536) ||
            (c >= 0xd800 && c <= 0xdfff) || c > 0x10ffff) return 0;
    }
    return 1;
}

static int calls, deny, over, header_ok;
static usize used;
static u8 out[8192];
static void rpc_reset(void) { used = over = 0; }
static void rpc_put(const void *p, usize n) {
    if (n > sizeof out - used) { over = 1; return; }
    memcpy(out + used, p, n);
    used += n;
}
static void rpc_text(const char *s) {
    usize n = 0;
    while (s[n]) ++n;
    rpc_put(s, n);
}
static void rpc_string(const u8 *p, usize n) {
    const char *hex = "0123456789abcdef";
    rpc_text("\"");
    for (usize i = 0; i < n; ++i) {
        if (p[i] < 32) {
            rpc_text("\\u00");
            rpc_put(hex + (p[i] >> 4), 1);
            rpc_put(hex + (p[i] & 15), 1);
        } else {
            if (p[i] == '\\' || p[i] == '"') rpc_text("\\");
            rpc_put(p + i, 1);
        }
    }
    rpc_text("\"");
}
static int mcp_headers(const u8 *m, usize ml, const u8 *n, usize nl,
                       const u8 *v, usize vl, int call) {
    header_ok = call && rj_is((RjText){m, ml}, "tools/call") &&
        rj_is((RjText){v, vl}, "2026-07-28") && rj_is((RjText){n, nl}, "fetch");
    return !deny;
}
static void mcp_tools(void) {
    ++calls;
    rpc_object_begin();
    rpc_text("\"tools\":[]}");
}
static void mcp_resources(void) {
    ++calls;
    rpc_object_begin();
    rpc_text("\"resources\":[]}");
}
static int mcp_search(const u8 *p, usize n) {
    ++calls;
    if (!rj_is((RjText){p, n}, "typed holes") && n != 512 &&
        !rj_is((RjText){p, n}, "\b\f\t\n\r\\\"/é€🚀")) return 0;
    rpc_object_begin();
    rpc_text("\"found\":true}");
    return 1;
}
static int mcp_fetch(const u8 *p, usize n) {
    ++calls;
    if (!rj_is((RjText){p, n}, "/docs/")) return 0;
    rpc_object_begin();
    rpc_text("\"fetched\":true}");
    return 1;
}
static int mcp_read(const u8 *p, usize n) {
    ++calls;
    if (!rj_is((RjText){p, n}, "https://baifai.dev/docs/")) return 0;
    rpc_object_begin();
    rpc_text("\"contents\":[]}");
    return 1;
}

static int contains(const char *s) {
    for (usize i = 0; i < used; ++i) {
        usize j = 0;
        while (i + j < used && s[j] && out[i+j] == (u8)s[j]) ++j;
        if (!s[j]) return 1;
    }
    return 0;
}

static int check(const void *p, usize n, int status, const char *fragment, int count) {
    calls = header_ok = 0;
    int code = mcp_rpc(p, n);
    if (code != status || calls != count || over) return 0;
    if (status != 200) return !used;
    if (!contains(fragment)) return 0;
    RjParser r;
    memcpy(r.data, out, used);
    r.pos = r.count = 0;
    r.len = used;
    return rj_parse(&r, (RjText){0, 0}, 1) && r.pos == used &&
        !!rj_get(r.nodes, "error")->kind != !!rj_get(r.nodes, "result")->kind;
}

#define EXPECT(v) do { if (!(v)) return __LINE__; } while (0)
#define TEST(s, code, part, count) EXPECT(check(s, sizeof(s)-1, code, part, count))
#define BAD(s) TEST(s, 400, "", 0)
#define PREFIX "{\"jsonrpc\":\"2.0\",\"id\":"
#define CALL PREFIX "1,\"method\":"
#define PING CALL "\"ping\""
#define START PING ",\"params\":{"
#define INIT CALL "\"initialize\",\"params\":{\"capabilities\":{},\"clientInfo\":{\"name\":\"probe\",\"version\":\"1\"},\"protocolVersion\":"
#define DISC CALL "\"server/discover\",\"params\":{"
#define META "\"_meta\":{\"io.modelcontextprotocol/protocolVersion\":\"2026-07-28\",\"io.modelcontextprotocol/clientCapabilities\":{}}"
#define TC CALL "\"tools/call\",\"params\":{"
#define SEARCH TC "\"name\":\"search\",\"arguments\":{\"query\":"
#define FETCH TC "\"name\":\"fetch\",\"arguments\":{\"id\":"
#define READ CALL "\"resources/read\",\"params\":{\"uri\":"
#define SEED(s) do { memcpy(buf, s, sizeof(s)-1); n = sizeof(s)-1; } while (0)
#define CHECK_BUF(s, code, part, count) do { memcpy(buf+n, s, sizeof(s)-1); EXPECT(check(buf, n+sizeof(s)-1, code, part, count)); } while (0)

int main(void) {
    TEST(INIT "\"2025-11-25\"}}", 200, "\"name\":\"baifai-docs\"", 0);
    TEST(INIT "\"2025-03-26\"}}", 200, "\"protocolVersion\":\"2025-03-26\"", 0);
    TEST(INIT "\"2026-07-28\"}}", 200, "\"protocolVersion\":\"2025-11-25\"", 0);
    TEST("{\"jsonrpc\":\"2.0\",\"method\":\"notifications/initialized\"}", 202, "", 0);
    TEST("{\"jsonrpc\":\"2.0\",\"method\":\"tools/list\"}", 202, "", 0);
    TEST(DISC META "}}", 200, "\"supportedVersions\":[\"2026-07-28\"", 0);
    TEST(START META "}}", 200, "\"resultType\":\"complete\"", 0);
    TEST(START "\"_meta\":{\"io.modelcontextprotocol/protocolVersion\":\"2026-07-28\"}}}", 200, "-32602", 0);
    TEST(CALL "\"tools/list\"}", 200, "\"tools\":[]", 1);
    TEST(CALL "\"resources/list\",\"params\":{}}", 200, "\"resources\":[]", 1);
    TEST(CALL "\"resources/templates/list\"}", 200, "\"resourceTemplates\":[]", 0);
    TEST(SEARCH "\"typed holes\"}}}", 200, "\"found\":true", 1);
    TEST(SEARCH "\"\\b\\f\\t\\n\\r\\\\\\\"\\/\\u00e9\\u20ac\\ud83D\\uDe80\"}}}", 200, "\"found\":true", 1);
    TEST(SEARCH "\"oops\"}}}", 200, "\"isError\":true", 1);
    TEST(SEARCH "\"typed holes\",\"extra\":true}}}", 200, "\"isError\":true", 0);
    TEST(SEARCH "123}}}", 200, "\"isError\":true", 0);
    TEST(FETCH "\"\\/docs\\/\"}}}", 200, "\"fetched\":true", 1);
    TEST(FETCH "\"/docs/\\u0000\"}}}", 200, "\"isError\":true", 1);
    TEST(TC META ",\"name\":\"f\\u0065tch\",\"arguments\":{\"id\":\"/docs/\"}}}", 200, "\"fetched\":true", 1);
    EXPECT(header_ok);
    TEST(READ "\"https://baifai.dev/docs/\"}}", 200, "\"contents\":[]", 1);
    TEST(READ "\"https://other.example/\"}}", 200, "-32002", 1);
    EXPECT(!contains("other.example"));
    TEST(CALL "\"user-supplied\"}", 200, "-32601", 0);
    EXPECT(!contains("user-supplied"));
    TEST(PREFIX "\"\\\"\\n\\u0000\\ud83d\\ude80\",\"method\":\"ping\"}", 200, "\"id\":\"\\\"\\u000a\\u0000🚀\"", 0);
    TEST(PREFIX "-9223372036854775808,\"method\":\"ping\"}", 200, "-9223372036854775808", 0);
    TEST(PREFIX "9223372036854775807,\"method\":\"ping\"}", 200, "9223372036854775807", 0);
    TEST(START "\"x\":[1,-0,2.4e-1,1E+02,false,true,null,{},[]]}}  \r\n", 200, "\"result\":{}", 0);
    deny = 1;
    BAD(CALL "\"tools/list\"}");
    deny = 0;
    BAD(""); BAD("[]"); BAD(" \"x\" "); BAD("null"); BAD("{}"); BAD("  \r\n[{}]");
    BAD(PING "}{}"); BAD(PING "}\0"); BAD(PING ",}"); BAD(PING ",\"result\":null}");
    BAD(PING ",\"meth\\u006fd\":\"ping\"}"); BAD(PING ",\"params\":null}");
    BAD(PREFIX "null,\"method\":\"ping\"}"); BAD(PREFIX "1e0,\"method\":\"ping\"}");
    BAD(PREFIX "-9223372036854775809,\"method\":\"ping\"}"); BAD(PREFIX "9223372036854775808,\"method\":\"ping\"}");
    BAD(START "\"x\":[1,]}}"); BAD(START "\"x\":00}}"); BAD(START "\"x\":1e-}}");
    BAD(START "\"x\":+1}}"); BAD(START "\"x\":1.}}"); BAD(START "\"x\":{} \"y\":2}}");
    BAD(START "\"x\":{\"k\":[],\"\\u006b\":0}}}"); BAD(START "\"x\":{\"\":0,\"\":1}}}");
    BAD(SEARCH "\"x\",\"qu\\u0065ry\":\"y\"}}}");
    BAD(SEARCH "\"\\ud800\"}}}"); BAD(SEARCH "\"\\udc00\"}}}"); BAD(SEARCH "\"\\ud800\\ud7ff\"}}}");
    BAD(SEARCH "\"\\u12zz\"}}}"); BAD(SEARCH "\"\\q\"}}}"); BAD(SEARCH "\"\n\"}}}"); BAD(SEARCH "\"\\");
    BAD(SEARCH "\"\xc0\xaf\"}}}"); BAD(SEARCH "\"\xed\xa0\x80\"}}}"); BAD(SEARCH "\"\xf4\x90\x80\x80\"}}}");
    static const char call[] = SEARCH "\"typed holes\"}}}";
    for (usize i = 0; i < sizeof call - 1; ++i) EXPECT(check(call, i, 400, "", 0));

    static u8 buf[65537];
    usize n;
    SEED(PING "}");
    while (n < sizeof buf) buf[n++] = ' ';
    EXPECT(check(buf, n-1, 200, "\"result\":{}", 0));
    EXPECT(check(buf, n, 413, "", 0));
    for (int extra = 0; extra <= 1; ++extra) {
        int status = extra ? 400 : 200;
        SEED(SEARCH "\"");
        for (int i = 0; i < 512 + extra; ++i) buf[n++] = 'x';
        CHECK_BUF("\"}}}", 200, extra ? "isError" : "found", !extra);
        SEED(START "\"x\":");
        for (int i = 0; i < 21 + extra; ++i) buf[n++] = '[';
        buf[n++] = '0';
        for (int i = 0; i < 21 + extra; ++i) buf[n++] = ']';
        CHECK_BUF("}}", status, "result", 0);
        SEED(START "\"x\":[0");
        for (int i = 1; i < 506 + extra; ++i) { buf[n++] = ','; buf[n++] = '0'; }
        CHECK_BUF("]}}", status, "result", 0);
        SEED(START);
        for (int i = 0; i < 64 + extra; ++i) {
            if (i) buf[n++] = ',';
            buf[n++] = '"'; buf[n++] = 'a' + i/26; buf[n++] = 'a' + i%26;
            buf[n++] = '"'; buf[n++] = ':'; buf[n++] = '0';
        }
        CHECK_BUF("}}", status, "result", 0);
    }
    return 0;
}
