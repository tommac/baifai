/* Appended to the immutable tables by search.generate. No input selects a
 * path, executable or external URI. Validate before writing any result. */
static void doc_put(DocSpan s) { rpc_put(doc_data + s.off, s.n); }
static void doc_public(DocSpan s) {
    rpc_object_begin();
    rpc_put(doc_data + s.off + 1, s.n - 1); /* Opening brace already written. */
}
static void mcp_tools(void) { doc_public(doc_tools); }
static void mcp_resources(void) { doc_public(doc_resources); }

static int doc_lookup(const u8 *key, usize n, int uri) {
    for (int i = 0; i < DOC_COUNT; i++) {
        DocSpan s = uri ? doc_entries[i].uri : doc_entries[i].id;
        if (s.n != n) continue;
        usize j = 0;
        while (j < n && doc_data[s.off + j] == key[j]) j++;
        if (j == n) return i;
    }
    return -1;
}

static int mcp_fetch(const u8 *key, usize n) {
    int i = doc_lookup(key, n, 0);
    if (i < 0) return 0;
    DocSpan d = doc_entries[i].doc;
    rpc_object_begin();
    rpc_text("\"content\":[{\"type\":\"text\",\"text\":");
    rpc_string(doc_data + d.off, d.n);
    rpc_text("}],\"structuredContent\":");
    doc_put(d);
    rpc_text("}");
    return 1;
}

static int mcp_read(const u8 *key, usize n) {
    int i = doc_lookup(key, n, 1);
    if (i < 0) return 0;
    doc_public(doc_entries[i].read);
    return 1;
}

/* -1 malformed UTF-8, 0 separator, positive lowercase letter or number. */
static int doc_letter(const u8 *s, usize n, usize *i) {
    unsigned cp = s[(*i)++];
    if (cp >= 128) {
        if (cp < 0xc2 || cp > 0xf4) return -1;
        unsigned tails = cp < 0xe0 ? 1 : cp < 0xf0 ? 2 : 3;
        if (tails > n - *i) return -1;
        cp &= 0x3fU >> tails;
        for (unsigned k = 0; k < tails; k++) {
            unsigned b = s[(*i)++];
            if ((b & 0xc0) != 0x80) return -1;
            cp = (cp << 6) | (b & 63);
        }
        if ((tails == 2 && cp < 0x800) || (tails == 3 && cp < 0x10000) ||
            (cp >= 0xd800 && cp <= 0xdfff) || cp > 0x10ffff) return -1;
    }
    usize lo = 0, hi = sizeof doc_alphabet / sizeof *doc_alphabet;
    while (lo < hi) {
        usize mid = lo + (hi - lo) / 2;
        DocRange r = doc_alphabet[mid];
        if (cp < r.lo) hi = mid;
        else if (cp > r.hi) lo = mid + 1;
        else return (int)cp + r.delta;
    }
    return 0;
}

static int doc_word(const unsigned *s, unsigned n) {
    usize lo = 0, hi = sizeof doc_words / sizeof *doc_words;
    while (lo < hi) {
        usize mid = lo + (hi - lo) / 2;
        const DocWord *w = &doc_words[mid];
        unsigned j = 0;
        while (j < n && j < w->n && s[j] == doc_chars[w->off+j]) j++;
        if (j == n && j == w->n) return (int)mid;
        if (j == n || (j < w->n && s[j] < doc_chars[w->off+j])) hi = mid;
        else lo = mid + 1;
    }
    return -1;
}

static int doc_query(const u8 *s, usize n, int ids[32]) {
    unsigned buf[512], used = 0, bytes = 0, count = 0;
    int kept = 0, brand = 0;
    if (!n || n > 512) return -1;
    for (usize i = 0; i <= n;) {
        int c = i < n ? doc_letter(s, n, &i) : 0;
        if (c < 0) return -1;
        if (c) {
            buf[used++] = (unsigned)c;
            bytes += c < 128 ? 1 : c < 2048 ? 2 : c < 65536 ? 3 : 4;
            continue;
        }
        if (used) {
            if (++count > 32) return -1;
            if (bytes > 4 && used > 1 && buf[used-1] == 's' && buf[used-2] != 's') used--;
            int w = doc_word(buf, used);
            if (w == DOC_BRAND) brand = 1;
            else if (w < 0 || !doc_words[w].stop) ids[kept++] = w;
            used = bytes = 0;
        }
        if (i == n) break;
    }
    if (!count) return -1;
    if (!kept && brand) ids[kept++] = DOC_BRAND;
    return kept;
}

static int doc_bonus(DocSpan heading, const int *query, unsigned count) {
    for (unsigned i = 0; i + count <= heading.n; i++) {
        unsigned j = 0;
        while (j < count && doc_titles[heading.off+i+j] == (unsigned)query[j]) j++;
        if (j == count) return heading.n == count ? 6 : 4;
    }
    return 0;
}

static int mcp_search(const u8 *s, usize n) {
    int ids[32], words = doc_query(s, n, ids);
    if (words < 0) return 0;
    double score[DOC_COUNT];
    for (unsigned d = 0; d < DOC_COUNT; d++) score[d] = 0;
    for (int i = 0; i < words; i++) {
        if (ids[i] < 0) continue;
        const DocWord *w = &doc_words[ids[i]];
        for (unsigned j = 0; j < w->count; j++) {
            const DocHit *hit = &doc_hits[w->start + j];
            score[hit->index] += hit->score;
        }
    }
    /* Entries are already sorted by ID. Preserve that order on ties. */
    unsigned top[8], used = 0;
    for (unsigned d = 0; d < DOC_COUNT; d++) {
        if (!score[d]) continue;
        score[d] += doc_bonus(doc_entries[d].heading, ids, (unsigned)words);
        if (d == 0 && words == 1 && ids[0] == DOC_BRAND) score[d] += 10;
        unsigned at = 0;
        while (at < used && score[top[at]] >= score[d]) at++;
        if (at == 8) continue;
        if (used < 8) used++;
        for (unsigned k = used-1; k > at; k--) top[k] = top[k-1];
        top[at] = d;
    }
    rpc_object_begin();
    rpc_text("\"content\":[{\"type\":\"text\",\"text\":\"{\\\"results\\\":[");
    for (unsigned k = 0; k < used; k++) {
        if (k) rpc_text(",");
        doc_put(doc_entries[top[k]].quoted);
    }
    rpc_text("]}\"}],\"structuredContent\":{\"results\":[");
    for (unsigned k = 0; k < used; k++) {
        if (k) rpc_text(",");
        doc_put(doc_entries[top[k]].cite);
    }
    rpc_text("]}}");
    return 1;
}
