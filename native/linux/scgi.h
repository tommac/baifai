/* A single bodyless SCGI request. Input fields are length-delimited views.
   No request field ever selects a file, socket or response header name. */
typedef struct { const u8 *p; usize len; } ScInput;
typedef struct { usize used; u8 data[8704]; } ScHeaders;

static int bad_request(void) {
    static const char line[] = "Status: 400 Bad Request\r\nContent-Length: 0\r\n\r\n";
    return send_bytes(line, sizeof line - 1);
}

static int sc_is(V s, const char *literal) {
    if (s.tag != STR || s.n < 0) return 0;
    const u8 *p = s.ptr;
    for (i64 i = 0; i < s.n; ++i)
        if (!literal[i] || p[i] != (u8)literal[i]) return 0;
    return !literal[s.n];
}

static int sc_ascii(V s, i64 max, int spaces, int tabs) {
    if (s.tag != STR || s.n < 0 || s.n > max) return 0;
    const u8 *p = s.ptr;
    for (i64 i = 0; i < s.n; ++i)
        if ((p[i] < (spaces ? 32 : 33) || p[i] > 126) && !(tabs && p[i] == '\t')) return 0;
    return 1;
}

static int sc_field(ScInput *in, const char *name, V *value) {
    usize i = 0;
    while (name[i]) {
        if (i >= in->len || in->p[i] != (u8)name[i]) return 0;
        ++i;
    }
    if (i == in->len || in->p[i] != 0) return 0;
    usize start = ++i;
    while (i < in->len && in->p[i]) ++i;
    if (i == in->len) return 0;
    for (usize j = start; j < i; j++) if (in->p[j] > 127) return 0;
    *value = vstr(in->p + start, i - start);
    in->p += i + 1;
    in->len -= i + 1;
    return 1;
}

static int sc_flag(ScInput *in, const char *name, V *value) {
    V field;
    if (!sc_field(in, name, &field) || !(sc_is(field, "0") || sc_is(field, "1"))) return 0;
    *value = vbool(sc_is(field, "1"));
    return 1;
}

/* Build and validate the whole header block before committing any bytes.
   The largest redirect is an 8192-byte target plus one slash and headers. */
static void sc_put(ScHeaders *h, const void *bytes, usize n) {
    if (h->used > sizeof h->data || n > sizeof h->data - h->used) {
        h->used = sizeof h->data + 1;
        return;
    }
    if (n) memcpy(h->data + h->used, bytes, n);
    h->used += n;
}

static void sc_text(ScHeaders *h, const char *s) {
    usize n = 0;
    while (s[n]) ++n;
    sc_put(h, s, n);
}

static void sc_size(ScHeaders *h, usize n) {
    u8 buf[24];
    usize i = sizeof buf;
    do { buf[--i] = (u8)('0' + n % 10); n /= 10; } while (n);
    sc_put(h, buf + i, sizeof buf - i);
}

static int sc_finish(ScHeaders *h) {
    sc_text(h, "\r\n");
    return h->used <= sizeof h->data && send_bytes(h->data, h->used);
}

static int sc_edge(ScInput in, ScHeaders *h, V host, V method) {
    V tls, challenge, limited, mcp;
    if (!sc_flag(&in, "TLS", &tls) || !sc_flag(&in, "CHALLENGE", &challenge) ||
        !sc_flag(&in, "LIMITED", &limited) || !sc_flag(&in, "MCP", &mcp) || in.len)
        return bad_request();
    V policy = bf_policy(host, method, tls, challenge, limited, mcp);
    if (policy.tag != TUPLE || policy.n != 5) return 0;
    V action = vproj(policy, 0);
    if (!(sc_is(action, "static") || sc_is(action, "mcp") || sc_is(action, "mcp-method") ||
          sc_is(action, "book") || sc_is(action, "redirect-site") || sc_is(action, "redirect-book") ||
          sc_is(action, "acme-site") || sc_is(action, "acme-book") ||
          sc_is(action, "limited") || sc_is(action, "deny"))) return 0;
    sc_text(h, "Status: 204 No Content\r\nX-WB-Action: ");
    sc_put(h, action.ptr, (usize)action.n);
    sc_text(h, "\r\n");
    for (usize i = 0; i < 4; ++i) {
        V value = vproj(policy, i + 1);
        if (!sc_ascii(value, 1024, 1, 0)) return 0;
        if (!value.n) continue;
        if (i == 0) sc_text(h, "Strict-Transport-Security: ");
        if (i == 1) sc_text(h, "X-Content-Type-Options: ");
        if (i == 2) sc_text(h, "Referrer-Policy: ");
        if (i == 3) sc_text(h, "Content-Security-Policy: ");
        sc_put(h, value.ptr, (usize)value.n);
        sc_text(h, "\r\n");
    }
    return sc_finish(h);
}

static int sc_local_path(V path) {
    const u8 *p = path.ptr;
    if (path.n < 2 || path.n > 1025 || p[0] != '/') return 0;
    for (i64 i = 1; i < path.n; ++i) {
        u8 c = p[i];
        if (p[i - 1] == '/' && (c == '.' || c == '/')) return 0;
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
              c == '-' || c == '_' || c == '.' || c == '/')) return 0;
    }
    return p[path.n - 1] != '/';
}

static int sc_asset(ScHeaders *h, usize id, V status, int send, V validators, int direct, V gzip, V ranged) {
    V mime = asset_mime(id), tag = asset_tag(id), body = asset_body(id);
    if (!mime.n || !sc_ascii(mime, 128, 0, 0) || !tag.n || !sc_ascii(tag, 128, 0, 0) ||
        body.tag != BYTES || body.n < 0 || body.n > (32 << 20)) return 0;
    if (direct) {
        V mode = bf_representation(status, mime, vint(body.n), gzip, ranged);
        if (!(sc_is(mode, "identity") || sc_is(mode, "gzip") || sc_is(mode, "range"))) return 0;
        sc_text(h, "X-WB-Representation: ");
        sc_put(h, mode.ptr, (usize)mode.n);
        sc_text(h, "\r\n");
    }
    const u8 *s = validators.ptr;
    i64 pos = 0;
    int cached = 0;
    /* Empty comma-separated slots count toward the 32-item work cap. */
    for (int i = 0; i < 32 && pos < validators.n; ++i) {
        i64 start = pos;
        while (pos < validators.n && s[pos] != ',') ++pos;
        i64 end = pos++;
        if (end == start) continue;
        while (start < end && (s[start] == ' ' || s[start] == '\t')) ++start;
        while (end > start && (s[end - 1] == ' ' || s[end - 1] == '\t')) --end;
        V result = bf_conditional(status, vstr(s + start, (usize)(end - start)), tag);
        if (result.tag != INT) return 0;
        if (result.n == 304 && status.n == 200) { cached = 1; break; }
        if (result.n != status.n) return 0;
    }
    if (cached) {
        sc_text(h, "Status: 304 Not Modified\r\n");
    } else {
        sc_text(h, status.n == 200 ? "Status: 200 OK\r\n" : "Status: 404 Not Found\r\n");
        sc_text(h, "Content-Type: ");
        sc_put(h, mime.ptr, (usize)mime.n);
        sc_text(h, "\r\nContent-Length: ");
        sc_size(h, (usize)body.n);
        sc_text(h, "\r\n");
    }
    sc_text(h, "ETag: ");
    sc_put(h, tag.ptr, (usize)tag.n);
    sc_text(h, "\r\n");
    return sc_finish(h) && (cached || !send || !body.n || send_bytes(body.ptr, (usize)body.n));
}

static int scgi(const u8 *payload, usize len) {
    ScInput in = {payload, len};
    ScHeaders h;
    h.used = 0;
    V field, channel, host, method, target;
    if (!len || len > (12 << 10) || !sc_field(&in, "CONTENT_LENGTH", &field) || !sc_is(field, "0") ||
        !sc_field(&in, "SCGI", &field) || !sc_is(field, "1") || !sc_field(&in, "CHANNEL", &channel) ||
        !sc_field(&in, "HOST", &host) || !host.n || !sc_ascii(host, 255, 0, 0) ||
        !sc_field(&in, "METHOD", &method) || !method.n || !sc_ascii(method, 32, 0, 0))
        return bad_request();
    if (sc_is(channel, "edge")) return sc_edge(in, &h, host, method);
    int app = sc_is(channel, "app"), direct = sc_is(channel, "asset");
    V gzip = vbool(0), ranged = vbool(0), validators = vstr("", 0);
    if (!app && !direct && !sc_is(channel, "site")) return bad_request();
    if (direct && (!sc_flag(&in, "GZIP", &gzip) || !sc_flag(&in, "RANGE", &ranged))) return bad_request();
    if (!sc_field(&in, "TARGET", &target) || !target.n || !sc_ascii(target, 8192, 0, 0)) return bad_request();
    const u8 *uri = target.ptr;
    if (app) {
        if (!sc_is(target, "-")) return bad_request();
    } else if (uri[0] != '/' || !sc_field(&in, "VALIDATOR", &validators) ||
               !sc_ascii(validators, 12 << 10, 1, 1)) return bad_request();
    if (in.len) return bad_request();
    usize n = 0;
    while (n < (usize)target.n && uri[n] != '?') ++n;
    if (direct && n != (usize)target.n) return bad_request();
    V path = vstr(uri, n);
    V reply = bf_route(vbool(app), host, method, path, catalog);
    if (reply.tag != TUPLE || reply.n != 3) return 0;
    V status = vproj(reply, 0), index = vproj(reply, 1), emit = vproj(reply, 2);
    if (status.tag != INT || index.tag != INT || emit.tag != BOOL) return 0;
    int send = truth(emit);
    if (!app && (status.n == 200 || status.n == 404)) {
        i64 id = number(index);
        if (id < 0 || (usize)id >= asset_count || !sc_is(method, send ? "GET" : "HEAD")) return 0;
        return sc_asset(&h, (usize)id, status, send, validators, direct, gzip, ranged);
    }
    if (send) return 0;
    if (app && status.n == 204) {
        sc_text(&h, "Status: 204 No Content\r\nX-WB-Site: book\r\n");
        return sc_finish(&h);
    }
    if (status.n == 403) sc_text(&h, "Status: 403 Forbidden\r\n");
    else if (!app && status.n == 405) sc_text(&h, "Status: 405 Method Not Allowed\r\nAllow: GET, HEAD\r\n");
    else if (!app && status.n == 301 && sc_local_path(path)) {
        sc_text(&h, "Status: 301 Moved Permanently\r\nLocation: ");
        sc_put(&h, uri, n);
        sc_text(&h, "/");
        sc_put(&h, uri + n, (usize)target.n - n);
        sc_text(&h, "\r\n");
    } else return 0;
    sc_text(&h, "Content-Length: 0\r\n");
    return sc_finish(&h);
}
