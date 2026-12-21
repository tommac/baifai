/* One private HTTP/1.1 exchange per Unix connection, serialized in each
   worker. Nginx terminates TLS, supplies the real peer and buffers the body.
   Request spans borrow http_input until the reply has been sent. */
enum { HTTP_HEAD_MAX = 12288, HTTP_BODY_MAX = 65536 };
enum { HH_HOST, HH_PEER, HH_LENGTH, HH_TYPE, HH_ACCEPT, HH_ORIGIN, HH_FETCH,
       HH_VERSION, HH_METHOD, HH_NAME, HH_CONNECTION, HH_AGENT, HH_ENCODING, HH_COUNT };
static u8 http_input[HTTP_HEAD_MAX + HTTP_BODY_MAX + 1];
static RjText http_fields[HH_COUNT];
static int http_status;

static int http_is(RjText a, const char *lower) {
    for (usize i = 0; i < a.n; ++i) {
        u8 c = a.p[i];
        if (c >= 'A' && c <= 'Z') c += 'a' - 'A';
        if (!lower[i] || c != (u8)lower[i]) return 0;
    }
    return !lower[a.n];
}

static int http_slot(RjText key) {
    if (http_is(key, "host")) return HH_HOST;
    if (http_is(key, "x-real-ip")) return HH_PEER;
    if (http_is(key, "content-length")) return HH_LENGTH;
    if (http_is(key, "content-type")) return HH_TYPE;
    if (http_is(key, "accept")) return HH_ACCEPT;
    if (http_is(key, "origin")) return HH_ORIGIN;
    if (http_is(key, "sec-fetch-site")) return HH_FETCH;
    if (http_is(key, "mcp-protocol-version")) return HH_VERSION;
    if (http_is(key, "mcp-method")) return HH_METHOD;
    if (http_is(key, "mcp-name")) return HH_NAME;
    if (http_is(key, "connection")) return HH_CONNECTION;
    if (http_is(key, "user-agent")) return HH_AGENT;
    if (http_is(key, "accept-encoding")) return HH_ENCODING;
    return -1;  /* No transfer coding, trailers, upgrades or forwarded credentials. */
}

static RjText http_cut(RjText *s, u8 sep) {
    usize n = 0;
    while (n < s->n && s->p[n] != sep) ++n;
    RjText out = {s->p, n};
    if (n < s->n) ++n;
    if (n) s->p += n;
    s->n -= n;
    return out;
}

static RjText http_trim(RjText s) {
    while (s.n && (*s.p == ' ' || *s.p == '\t')) { ++s.p; --s.n; }
    while (s.n && (s.p[s.n-1] == ' ' || s.p[s.n-1] == '\t')) --s.n;
    return s;
}

static int http_accept(RjText s) {
    int json = 0, events = 0;
    while (s.n) {
        RjText part = http_cut(&s, ',');
        RjText base = http_trim(http_cut(&part, ';'));
        if (http_is(base, "*/*")) return 1;
        json |= http_is(base, "application/json") || http_is(base, "application/*");
        events |= http_is(base, "text/event-stream") || http_is(base, "text/*");
    }
    return json && events;
}

static int http_ipv4(RjText s) {
    for (int k = 0; k < 4; ++k) {
        usize n = 0;
        unsigned x = 0;
        while (n < s.n && s.p[n] >= '0' && s.p[n] <= '9') {
            if (n == 3) return 0;
            x = x * 10 + s.p[n++] - '0';
        }
        if (!n || x > 255 || (n > 1 && s.p[0] == '0')) return 0;
        if (k == 3) return n == s.n;
        if (n == s.n || s.p[n] != '.') return 0;
        s.p += n + 1;
        s.n -= n + 1;
    }
    return 0;
}

/* IPv6 allows one compression marker, and an optional final IPv4 pair. */
static int http_ip(RjText s) {
    if (!s.n || s.n > 45) return 0;
    usize i = 0;
    int compressed = 0, groups = 0;
    if (s.p[0] == ':') {
        if (s.n < 2 || s.p[1] != ':') return 0;
        compressed = 1;
        i = 2;
    }
    while (i < s.n) {
        usize first = i;
        while (i < s.n && s.p[i] != ':') {
            u8 c = s.p[i++];
            if (c == '.') {
                if (!http_ipv4((RjText){s.p + first, s.n - first})) return 0;
                if (!first) return 1;
                groups += 2;
                return compressed ? groups < 8 : groups == 8;
            }
            if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') ||
                  (c >= 'A' && c <= 'F'))) return 0;
        }
        if (i == first || i - first > 4 || ++groups > 8) return 0;
        if (i == s.n) break;
        if (++i == s.n) return 0;
        if (s.p[i] == ':') {
            if (compressed) return 0;
            compressed = 1;
            ++i;
        }
    }
    return compressed ? groups < 8 : groups == 8;
}

/* The legacy SDK initializes without a version header. New calls carry
   matching HTTP and decoded JSON metadata. Notifications lack a call ID. */
static int mcp_headers(const u8 *method, usize ml, const u8 *name, usize nl,
                       const u8 *version, usize vl, int call) {
    RjText v = http_fields[HH_VERSION], m = http_fields[HH_METHOD], n = http_fields[HH_NAME];
    RjText op = {method, ml};
    int modern = rj_is(v, "2026-07-28");
    if (v.p && !modern && !rj_is(v, "2025-11-25") && !rj_is(v, "2025-06-18") &&
        !rj_is(v, "2025-03-26") && !rj_is(v, "2024-11-05")) return 0;
    if (version && (!modern || !rj_same(v, (RjText){version, vl}))) return 0;
    if (m.p && !rj_same(m, op)) return 0;
    if (n.p && (!name || !nl || !rj_same(n, (RjText){name, nl}))) return 0;
    if (modern && call) {
        if (!version || !m.p) return 0;
        if ((rj_is(op, "tools/call") || rj_is(op, "resources/read") ||
             rj_is(op, "prompts/get")) && !n.p) return 0;
    }
    return 1;
}

/* No folded lines or ambiguous framing. Empty fields have a non-null span
   and still count when checking for duplicates. */
static int http_line(RjText *s, RjText *out) {
    RjText row = http_cut(s, '\n');
    if (!row.n || row.p[--row.n] != '\r') return 0;
    for (usize i = 0; i < row.n; ++i) {
        u8 c = row.p[i];
        if ((c < 32 && c != '\t') || c > 126) return 0;
    }
    *out = row;
    return 1;
}

static int http_parse(usize end, usize *length) {
    RjText block = {http_input, end}, row;
    if (!http_line(&block, &row)) return 400;
    RjText method = http_cut(&row, ' '), path = http_cut(&row, ' ');
    if (!method.n || method.n > 32 || !path.n || !rj_is(row, "HTTP/1.1")) return 400;
    for (usize i = 0; i < method.n; ++i)
        if (method.p[i] < 'A' || method.p[i] > 'Z') return 400;
    for (;;) {
        if (!http_line(&block, &row)) return 400;
        if (!row.n) break;
        RjText key = http_cut(&row, ':');
        if (row.p == key.p + key.n) return 400;
        int slot = http_slot(key);
        if (slot < 0 || http_fields[slot].p) return 400;
        http_fields[slot] = http_trim(row);
    }
    RjText host = http_fields[HH_HOST], peer = http_fields[HH_PEER];
    if (block.n || !host.n || !http_ip(peer)) return 400;
    if (!rj_is(host, "baifai.dev") || !rj_is(path, "/mcp")) return 404;
    RjText origin = http_fields[HH_ORIGIN];
    if ((origin.p && !rj_is(origin, "https://baifai.dev")) ||
        http_is(http_fields[HH_FETCH], "cross-site")) return 403;

    int limited = peer_limited(peer.p, peer.n);
    V policy = bf_policy(vstr(host.p, host.n), vstr(method.p, method.n),
                         vbool(1), vbool(0), vbool(limited), vbool(1));
    if (policy.tag != TUPLE || policy.n != 5 ||
        !sc_is(vproj(policy, 1), "max-age=31536000") || !sc_is(vproj(policy, 2), "nosniff") ||
        !sc_is(vproj(policy, 3), "") || !sc_is(vproj(policy, 4), "")) return 502;
    V action = vproj(policy, 0);
    if (sc_is(action, "limited")) return 429;
    if (sc_is(action, "mcp-method")) return 405;
    if (!sc_is(action, "mcp") || !rj_is(method, "POST") || limited) return 403;

    RjText size = http_fields[HH_LENGTH], type = http_fields[HH_TYPE];
    if (!size.n || (size.n > 1 && *size.p == '0')) return 400;
    usize n = 0;
    for (usize i = 0; i < size.n; ++i) {
        if (size.p[i] < '0' || size.p[i] > '9') return 400;
        n = n * 10 + size.p[i] - '0';
        if (n > HTTP_BODY_MAX) return 413;
    }
    if (!http_is(http_trim(http_cut(&type, ';')), "application/json")) return 415;
    if (!n || !http_accept(http_fields[HH_ACCEPT])) return 400;
    *length = n;
    return 0;
}

static V http_read(void) {
    memset(http_fields, 0, sizeof http_fields);
    http_status = 400;
    usize n = 0, end = 0, at = 3, length = 0;
    while (!end) {
        long got = read_some(http_input + n, sizeof http_input - n);
        if (got <= 0) return vbytes(0, 0);
        n += (usize)got;
        for (; at < n && at < HTTP_HEAD_MAX; ++at) {
            if (http_input[at-3] == '\r' && http_input[at-2] == '\n' &&
                http_input[at-1] == '\r' && http_input[at] == '\n') {
                end = at + 1;
                break;
            }
        }
        if (!end && n >= HTTP_HEAD_MAX) return vbytes(0, 0);
    }
    int status = http_parse(end, &length);
    if (status) {
        http_status = status;
        return vbytes(0, 0);
    }
    if (n > end + length) return vbytes(0, 0);
    while (n < end + length) {
        long got = read_some(http_input + n, end + length - n);
        if (got <= 0) return vbytes(0, 0);
        n += (usize)got;
    }
    http_status = 0;
    return vbytes(http_input + end, length);
}

static V http_reply(V bytes) {
    rpc_reset();
    int status = http_status;
    if (!status) {
        if (bytes.tag != BYTES || !bytes.ptr || bytes.n <= 0 || bytes.n > HTTP_BODY_MAX) status = 400;
        else status = mcp_rpc(bytes.ptr, (usize)bytes.n);
    }
    if (rpc_overflow || rpc_used > sizeof rpc_storage - 512) status = 500;
    const char *reason = "500 Internal Server Error";
    if (status == 200) reason = "200 OK";
    else if (status == 202) reason = "202 Accepted";
    else if (status == 400) reason = "400 Bad Request";
    else if (status == 403) reason = "403 Forbidden";
    else if (status == 404) reason = "404 Not Found";
    else if (status == 405) reason = "405 Method Not Allowed";
    else if (status == 413) reason = "413 Content Too Large";
    else if (status == 415) reason = "415 Unsupported Media Type";
    else if (status == 429) reason = "429 Too Many Requests";
    else if (status == 502) reason = "502 Bad Gateway";
    usize body = status == 200 ? rpc_used : 0;
    ScHeaders h;
    h.used = 0;
    sc_text(&h, "HTTP/1.1 ");
    sc_text(&h, reason);
    sc_text(&h, "\r\nConnection: close\r\nX-BAIFAI-Engine: baifaiWbServer\r\n"
                "Strict-Transport-Security: max-age=31536000\r\nX-Content-Type-Options: nosniff\r\n"
                "Cache-Control: no-store, no-transform\r\nX-Robots-Tag: noindex\r\n");
    if (status == 200) sc_text(&h, "Content-Type: application/json\r\n");
    if (status == 405) sc_text(&h, "Allow: POST\r\n");
    if (status == 429) sc_text(&h, "Retry-After: 1\r\n");
    sc_text(&h, "Content-Length: ");
    sc_size(&h, body);
    sc_text(&h, "\r\n\r\n");
    if (h.used > 512) return vbytes(0, 0);
    u8 *start = rpc_storage + 512 - h.used;
    memcpy(start, h.data, h.used);
    return vbytes(start, h.used + body);
}
