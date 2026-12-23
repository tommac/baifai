/* Stateless, read-only documentation RPC. Accept one complete JSON object
   per budget slot. Scratch storage belongs to this call and no user-supplied
   data is reflected by the dispatcher except a checked request ID. */
enum { RJ_BYTES = 65536, RJ_NODES = 512, RJ_KEYS = 64, RJ_DEPTH = 24 };
typedef struct { const u8 *p; usize n; } RjText;
typedef struct RjNode {
    RjText key, text;
    struct RjNode *after; /* Next sibling, skipping the entire subtree. */
    int kind;
} RjNode;
typedef struct {
    u8 data[RJ_BYTES];
    RjNode nodes[RJ_NODES];
    usize pos, len, count;
} RjParser;

static int rj_is(RjText a, const char *s) {
    for (usize i = 0; i < a.n; ++i)
        if (!s[i] || a.p[i] != (u8)s[i]) return 0;
    return !s[a.n];
}

static int rj_same(RjText a, RjText b) {
    if (a.n != b.n) return 0;
    for (usize i = 0; i < a.n; ++i)
        if (a.p[i] != b.p[i]) return 0;
    return 1;
}

static int rj_peek(RjParser *r) {
    return r->pos < r->len ? r->data[r->pos] : -1;
}

static int rj_take(RjParser *r, int c) {
    if (rj_peek(r) != c) return 0;
    ++r->pos;
    return 1;
}

static void rj_ws(RjParser *r) {
    while (rj_take(r, ' ') || rj_take(r, '\t') || rj_take(r, '\r') || rj_take(r, '\n')) {}
}

static int rj_hex4(RjParser *r) {
    int n = 0;
    if (r->len - r->pos < 4) return -1;
    for (int i = 0; i < 4; ++i) {
        int c = r->data[r->pos++];
        if (c >= '0' && c <= '9') n = n * 16 + c - '0';
        else if (c >= 'a' && c <= 'f') n = n * 16 + c - 'a' + 10;
        else if (c >= 'A' && c <= 'F') n = n * 16 + c - 'A' + 10;
        else return -1;
    }
    return n;
}

/* Decode in place. Every escape writes fewer bytes than it consumes. Raw
   UTF-8 has already been checked. Escaped UTF-16 must encode whole scalars. */
static int rj_string(RjParser *r, RjText *s) {
    if (!rj_take(r, '"')) return 0;
    usize start = r->pos, out = start;
    while (r->pos < r->len) {
        int c = r->data[r->pos++];
        if (c == '"') {
            *s = (RjText){r->data + start, out - start};
            return 1;
        }
        if (c < 32) return 0;
        if (c != '\\') {
            r->data[out++] = (u8)c;
            continue;
        }
        if (r->pos == r->len) return 0;
        c = r->data[r->pos++];
        switch (c) {
        case '\\': case '"': case '/': break;
        case 'b': c = '\b'; break;
        case 'f': c = '\f'; break;
        case 'n': c = '\n'; break;
        case 'r': c = '\r'; break;
        case 't': c = '\t'; break;
        case 'u':
            c = rj_hex4(r);
            if (c < 0 || (c >= 0xdc00 && c <= 0xdfff)) return 0;
            if (c >= 0xd800 && c <= 0xdbff) {
                if (!rj_take(r, '\\') || !rj_take(r, 'u')) return 0;
                int lo = rj_hex4(r);
                if (lo < 0xdc00 || lo > 0xdfff) return 0;
                c = 0x10000 + ((c - 0xd800) << 10) + lo - 0xdc00;
            }
            break;
        default: return 0;
        }
        if (c < 128) r->data[out++] = (u8)c;
        else {
            if (c < 0x800) r->data[out++] = (u8)(0xc0 | (c >> 6));
            else {
                if (c < 0x10000) r->data[out++] = (u8)(0xe0 | (c >> 12));
                else {
                    r->data[out++] = (u8)(0xf0 | (c >> 18));
                    r->data[out++] = (u8)(0x80 | ((c >> 12) & 63));
                }
                r->data[out++] = (u8)(0x80 | ((c >> 6) & 63));
            }
            r->data[out++] = (u8)(0x80 | (c & 63));
        }
    }
    return 0;
}

static int rj_digits(RjParser *r) {
    usize start = r->pos;
    while (rj_peek(r) >= '0' && rj_peek(r) <= '9') ++r->pos;
    return start != r->pos;
}

static int rj_number(RjParser *r, RjNode *n) {
    usize start = r->pos;
    n->kind = 'i';
    rj_take(r, '-');
    if (!rj_take(r, '0') && !rj_digits(r)) return 0;
    if (rj_take(r, '.')) {
        n->kind = 'f';
        if (!rj_digits(r)) return 0;
    }
    if (rj_take(r, 'e') || rj_take(r, 'E')) {
        n->kind = 'f';
        if (!rj_take(r, '-')) rj_take(r, '+');
        if (!rj_digits(r)) return 0;
    }
    n->text = (RjText){r->data + start, r->pos - start};
    return 1;
}

static int rj_parse(RjParser *r, RjText key, int depth) {
    if (depth > RJ_DEPTH || r->count == RJ_NODES) return 0;
    rj_ws(r);
    RjNode *n = &r->nodes[r->count++];
    *n = (RjNode){key, {0, 0}, n + 1, rj_peek(r)};
    if (n->kind == '"') return rj_string(r, &n->text);
    if (n->kind == 'n' || n->kind == 't' || n->kind == 'f') {
        const char *s = n->kind == 'n' ? "null" : n->kind == 't' ? "true" : "false";
        while (*s) if (!rj_take(r, *s++)) return 0;
        return 1;
    }
    if (n->kind != '{' && n->kind != '[') return rj_number(r, n);
    ++r->pos;
    int close = n->kind == '{' ? '}' : ']';
    rj_ws(r);
    if (rj_take(r, close)) return 1;
    int keys = 0;
    do {
        RjText child = {0, 0};
        if (n->kind == '{') {
            rj_ws(r);
            if (++keys > RJ_KEYS || !rj_string(r, &child)) return 0;
            for (RjNode *it = n + 1; it < n->after; it = it->after)
                if (rj_same(it->key, child)) return 0;
            rj_ws(r);
            if (!rj_take(r, ':')) return 0;
        }
        if (!rj_parse(r, child, depth + 1)) return 0;
        n->after = r->nodes + r->count;
        rj_ws(r);
    } while (rj_take(r, ','));
    return rj_take(r, close);
}

static const RjNode *rj_get(const RjNode *obj, const char *key) {
    static const RjNode absent = {0};
    if (obj->kind == '{')
        for (const RjNode *it = obj + 1; it < obj->after; it = it->after)
            if (rj_is(it->key, key)) return it;
    return &absent;
}

static RjText rj_field(const RjNode *obj, const char *key) {
    const RjNode *n = rj_get(obj, key);
    return n->kind == '"' ? n->text : (RjText){0, 0};
}

static int rj_valid_id(const RjNode *id) {
    if (id->kind == '"') return id->text.n <= 1024;
    if (id->kind != 'i') return 0;
    RjText s = id->text;
    int neg = s.p[0] == '-';
    const char *max = neg ? "9223372036854775808" : "9223372036854775807";
    if (s.n - neg != 19) return s.n - neg < 19;
    for (usize i = 0; i < 19; ++i)
        if (s.p[i + neg] != (u8)max[i]) return s.p[i + neg] < (u8)max[i];
    return 1;
}

static void rj_begin(const RjNode *id) {
    rpc_text("{\"jsonrpc\":\"2.0\",\"id\":");
    if (id->kind == '"') rpc_string(id->text.p, id->text.n);
    else rpc_put(id->text.p, id->text.n);
}

static int rj_error(const RjNode *id, const char *error) {
    rpc_reset();
    rj_begin(id);
    rpc_text(",\"error\":{\"code\":");
    rpc_text(error);
    rpc_text("}}");
    return 200;
}

static const char rj_info[] = "{\"name\":\"baifai-docs\",\"title\":\"BAIFAI documentation\","
    "\"version\":\"1.0.0\",\"websiteUrl\":\"https://baifai.dev/agents/\"}";
static const char rj_invalid[] = "-32602,\"message\":\"Invalid params\"";

/* Serialized like the response buffer. Start each nonempty result object
   here so the stateless protocol's metadata is consistent across methods. */
static int mcp_modern;
static void rj_open(int fields) {
    rpc_text("{");
    if (mcp_modern) {
        rpc_text("\"resultType\":\"complete\",\"_meta\":{\"io.modelcontextprotocol/serverInfo\":");
        rpc_text(rj_info);
        rpc_text(fields ? "}," : "}");
    }
}
static void rpc_object_begin(void) { rj_open(1); }

static void rj_handshake(int discover, RjText requested) {
    rpc_object_begin();
    if (discover) {
        rpc_text("\"supportedVersions\":[\"2026-07-28\",\"2025-11-25\",\"2025-06-18\",\"2025-03-26\",\"2024-11-05\"]");
    } else {
        /* The initialize handshake negotiates only pre-discovery versions. */
        rpc_text("\"protocolVersion\":");
        rpc_text(rj_is(requested, "2024-11-05") ? "\"2024-11-05\"" :
                 rj_is(requested, "2025-03-26") ? "\"2025-03-26\"" :
                 rj_is(requested, "2025-06-18") ? "\"2025-06-18\"" : "\"2025-11-25\"");
        rpc_text(",\"serverInfo\":");
        rpc_text(rj_info);
    }
    rpc_text(",\"capabilities\":{\"tools\":{},\"resources\":{}},\"instructions\":"
             "\"BAIFAI (By AI, For AI) is a typed, content-addressed, proof-carrying programming language and self-hosting compiler built for AI agents. Fetch id \\\"/\\\" for the executive overview, \\\"/agents/#why-baifai-and-how-it-evolves\\\" for why BAIFAI cuts agent token costs and how both the language and its Tier-1 BAIFAI meta-policies self-evolve under paired benchmarks, or call search and fetch any section ID and cite its returned https://baifai.dev/ URL.\"}");
}

static void rj_tool_error(int search) {
    rpc_object_begin();
    rpc_text("\"content\":[{\"type\":\"text\",\"text\":");
    rpc_text(search ? "\"Invalid BAIFAI search query\"" : "\"Unknown BAIFAI section ID\"");
    rpc_text("}],\"isError\":true}");
}

static int mcp_rpc(const u8 *body, usize len) {
    rpc_reset();
    mcp_modern = 0;
    if (len > RJ_BYTES) return 413;
    if (!body || !len || !value_utf8(body, len)) return 400;
    RjParser r;
    r.pos = r.count = 0;
    r.len = len;
    memcpy(r.data, body, len);
    if (!rj_parse(&r, (RjText){0, 0}, 1)) return 400;
    rj_ws(&r);
    const RjNode *req = r.nodes;
    if (r.pos != len || req->kind != '{' || !rj_is(rj_field(req, "jsonrpc"), "2.0")) return 400;
    for (const RjNode *n = req + 1; n < req->after; n = n->after)
        if (!rj_is(n->key, "jsonrpc") && !rj_is(n->key, "id") &&
            !rj_is(n->key, "method") && !rj_is(n->key, "params")) return 400;

    const RjNode *id = rj_get(req, "id"), *params = rj_get(req, "params");
    RjText method = rj_field(req, "method");
    if (!method.n || method.n > 128 || (id->kind && !rj_valid_id(id)) ||
        (params->kind && params->kind != '{')) return 400;
    for (usize i = 0; i < method.n; ++i)
        if (method.p[i] < 33 || method.p[i] > 126) return 400;
    const RjNode *meta = rj_get(params, "_meta");
    const char *vkey = "io.modelcontextprotocol/protocolVersion";
    RjText version = rj_field(meta, vkey);
    if ((meta->kind && meta->kind != '{') || (rj_get(meta, vkey)->kind && !version.n)) return 400;
    int tool = rj_is(method, "tools/call"), read = rj_is(method, "resources/read");
    RjText name = tool ? rj_field(params, "name") : read ? rj_field(params, "uri") : (RjText){0, 0};
    if (!mcp_headers(method.p, method.n, name.p, name.n, version.p, version.n, id->kind != 0)) return 400;
    if (!id->kind) return 202; /* Never run a tool on a notification. */

    mcp_modern = rj_is(version, "2026-07-28");
    if (mcp_modern) {
        const RjNode *info = rj_get(meta, "io.modelcontextprotocol/clientInfo");
        if ((info->kind && info->kind != '{') ||
            rj_get(meta, "io.modelcontextprotocol/clientCapabilities")->kind != '{')
            return rj_error(id, rj_invalid);
    }
    rj_begin(id);
    rpc_text(",\"result\":");
    if (rj_is(method, "initialize")) {
        RjText requested = rj_field(params, "protocolVersion");
        if (!requested.n || rj_get(params, "capabilities")->kind != '{' ||
            rj_get(params, "clientInfo")->kind != '{') return rj_error(id, rj_invalid);
        rj_handshake(0, requested);
    } else if (rj_is(method, "server/discover")) {
        rj_handshake(1, version);
    } else if (rj_is(method, "ping")) {
        rj_open(0);
        rpc_text("}");
    } else if (tool) {
        int search = rj_is(name, "search");
        if (!search && !rj_is(name, "fetch")) return rj_error(id, rj_invalid);
        const RjNode *args = rj_get(params, "arguments");
        RjText arg = rj_field(args, search ? "query" : "id");
        if (!arg.n || args->after != args + 2 ||
            !(search ? arg.n <= 512 && mcp_search(arg.p, arg.n) : mcp_fetch(arg.p, arg.n)))
            rj_tool_error(search);
    } else if (read) {
        if (!name.n) return rj_error(id, rj_invalid);
        if (!mcp_read(name.p, name.n))
            return rj_error(id, "-32002,\"message\":\"Resource not found\"");
    } else {
        const RjNode *cursor = rj_get(params, "cursor");
        if (cursor->kind && (cursor->kind != '"' || cursor->text.n)) return rj_error(id, rj_invalid);
        if (rj_is(method, "tools/list")) mcp_tools();
        else if (rj_is(method, "resources/list")) mcp_resources();
        else if (rj_is(method, "resources/templates/list")) {
            rpc_object_begin();
            rpc_text("\"resourceTemplates\":[]}");
        } else return rj_error(id, "-32601,\"message\":\"Method not found\"");
    }
    rpc_text("}");
    return 200;
}
