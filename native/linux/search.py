"""Build the immutable documentation index for the freestanding MCP endpoint."""
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re

PUBLIC = "https://baifai.dev"
STOP = set("a an and are can do does for how i in is of on the to what where with".split())
ID = re.compile(r"/(?:[a-z0-9_-]+/)*(?:#[a-zA-Z0-9_-]+)?")
RESULT_MAX = (2 << 20) - 4096  # Reserve space for the JSON-RPC envelope.


def encode(x):
    # The Go SDK includes compact JSON in its text content using HTML escaping.
    text = json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    for ch in "<>&\u2028\u2029":
        text = text.replace(ch, f"\\u{ord(ch):04x}")
    return text


def tools():
    def obj(**props):
        return dict(type="object", properties=props, required=list(props), additionalProperties=False)

    string = dict(type="string")
    citation = dict(id=string, title=string, url=string)
    array = dict(type=["null", "array"], items=obj(**citation))
    flags = dict(destructiveHint=False, idempotentHint=True, openWorldHint=False, readOnlyHint=True)
    return [
        dict(name="fetch", title="Fetch a BAIFAI section", annotations=dict(flags, title="Fetch a BAIFAI section"),
             description="Fetch the complete public BAIFAI section matching one search result ID, "
                         "including its canonical URL.",
             inputSchema=obj(id=dict(type="string", description="Exact section ID returned by search")),
             outputSchema=obj(**citation, text=string)),
        dict(name="search", title="Search BAIFAI documentation", annotations=dict(flags, title="Search BAIFAI documentation"),
             description="Search public BAIFAI language, CLI, examples, benchmarks and Prover documentation. "
                         "Returns up to eight section IDs, titles and citation URLs.",
             inputSchema=obj(query=dict(type="string", description="Words or a phrase to find in the BAIFAI documentation")),
             outputSchema=obj(results=array)),
    ]


def terms(text):
    for word in re.findall(r"[^\W_]+", text):
        word = "".join(ch.lower()[0] for ch in word)
        if len(word.encode()) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        yield word


def alphabet():
    # Compress the build interpreter's Unicode letter/number ranges and simple
    # lowercase offsets. The running sidecar needs no locale or Unicode library.
    ranges = []
    for cp in range(0x110000):
        if not chr(cp).isalnum():
            continue
        delta = ord(chr(cp).lower()[0]) - cp
        if ranges and ranges[-1][1] + 1 == cp and ranges[-1][2] == delta:
            ranges[-1][1] = cp
        else:
            ranges.append([cp, cp, delta])
    return ranges


def validate(docs):
    if not isinstance(docs, list) or not 1 <= len(docs) <= 4096:
        raise ValueError("invalid document count")
    seen, total = set(), 1
    for d in docs:
        if (not isinstance(d, dict) or d.keys() != {"id", "title", "url", "text"}
                or not all(isinstance(s, str) for s in d.values())
                or len(d["id"]) > 512 or not ID.fullmatch(d["id"]) or d["id"] in seen
                or d["url"] != PUBLIC + d["id"] or not d["title"].strip()
                or len(d["title"].encode()) > 512 or not d["text"].strip()
                or len(d["text"].encode()) > 65536):
            raise ValueError("invalid public section")
        seen.add(d["id"])
        total += len(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode()) + 1
        if total > 4 << 20:
            raise ValueError("catalog too large")
    if "/" not in seen:
        raise ValueError("missing homepage")


def generate(docs: list[dict]) -> str:
    validate(docs)
    docs = sorted(docs, key=lambda d: d["id"])
    blob, rows, headings = bytearray(), [], []
    posts = defaultdict(list)

    def span(s):
        data = s.encode()
        if len(data) > RESULT_MAX:
            raise ValueError("MCP result too large")
        offset = len(blob)
        blob.extend(data)
        return "{%d,%d}" % (offset, len(data))

    def public(**fields):
        return span(encode(dict(ttlMs=0, cacheScope="public", **fields)))

    resources = [dict(uri=d["url"], mimeType="text/plain", name=d["id"], title=d["title"],
                      size=len(d["text"].encode())) for d in docs]
    tools_span = public(tools=tools())
    resources_span = public(resources=resources)
    for i, d in enumerate(docs):
        heading = d["title"].split(" · ", 1)[0].split(" — ", 1)[0]
        title = list(terms(heading))
        keys = [w for w in title if w not in STOP and w != "baifai"]
        headings.append(keys or (["baifai"] if "baifai" in title else []))
        counts = Counter(terms(d["text"]))
        counts.update(title * 6)
        counts.update(list(terms(d["id"])) * 2)
        for word, count in counts.items():
            posts[word].append((i, count))
        citation = encode({k: d[k] for k in ("id", "title", "url")})
        doc = encode(d)
        # Fetch emits one quoted and one unquoted copy. Search emits at most eight citations.
        for text, limit in ((doc, 1), (citation, 8)):
            if 128 + limit * (len(text.encode()) + len(encode(text).encode())) > RESULT_MAX:
                raise ValueError("tool output too large")
        read = public(contents=[dict(uri=d["url"], mimeType="text/plain", text=d["text"])])
        rows.append([span(d["id"]), span(d["url"]), span(doc), read, span(citation),
                     span(encode(citation)[1:-1])])

    word_ids = {w: i for i, w in enumerate(sorted(set(posts) | STOP | {"baifai"}))}
    chars, words, scores, titles = [], [], [], []
    for word in word_ids:
        hits = posts[word]
        words.append((len(chars), len(word), len(scores), len(hits), int(word in STOP)))
        chars.extend(map(ord, word))
        if hits:
            weight = math.log(1 + len(docs) / len(hits))
            scores.extend((i, (weight * n / (n + 2)).hex()) for i, n in hits)
    for row, keys in zip(rows, headings):
        row.append("{%d,%d}" % (len(titles), len(keys)))
        titles.extend(word_ids[w] for w in keys)

    def array(name, items, scalar=False):
        def entry(x):
            return str(x) if scalar else "{" + ",".join(map(str, x)) + "}"
        source = ",\n".join(",".join(map(entry, items[i:i+32])) for i in range(0, len(items), 32))
        return "static const " + name + "[] = {\n" + source + "\n};\n"

    return "".join([
        "/* Generated public catalog. Offsets only, no stored pointers. */\n",
        "typedef struct {unsigned off,n;} DocSpan;\n",
        "typedef struct {DocSpan id,uri,doc,read,cite,quoted,heading;} DocEntry;\n",
        "typedef struct {unsigned off,n,start,count,stop;} DocWord;\n",
        "typedef struct {unsigned index; double score;} DocHit;\n",
        "typedef struct {unsigned lo,hi; int delta;} DocRange;\n",
        f"enum {{ DOC_COUNT={len(docs)}, DOC_BRAND={word_ids['baifai']} }};\n",
        f"static const DocSpan doc_tools={tools_span}, doc_resources={resources_span};\n",
        array("u8 doc_data", blob, True),
        array("DocEntry doc_entries", rows),
        array("DocWord doc_words", words),
        array("DocHit doc_hits", scores or [(0, 0)]),
        array("unsigned doc_chars", chars, True),
        array("unsigned doc_titles", titles or [0], True),
        array("DocRange doc_alphabet", alphabet()),
        Path(__file__).with_name("search.h").read_text(encoding="utf-8"),
    ])
