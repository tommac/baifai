"""Render the BAIFAI code library for baifai.dev: shelves of verified programs and one dataset file.

The library is its own repository, tommac/baifai-library. Only programs listed in its verified.json are
published, and only when the source read at the pinned revision has the hash that the checker recorded.
A release also needs a verified.json made from a clean checkout of the BAIFAI commit in toolchain.json. A shelf page holds up to
PAGE bytes of programs, and a page repeats nothing that a program's source already says: the Adamant machine that serves
baifai.dev holds 128 files and 6,160,384 bytes in all. Each source is stored twice, on its page and in library.json.
"""
import hashlib
import json
import re
from html import escape as h

# Bytes of programs on one shelf page. Each page then stays under the 128 KiB that Adamant takes in one request,
# so a single page of the live site can be replaced without a new image, and the frame of a page is paid once per shelf.
# Keep the existing web-app page break after removing the repeated wrapper.
PAGE = 97 << 10
# What most programs have. A program shows its tests and effects only when they differ.
TESTS, EFFECTS = 1, ()
CURRENT = ' aria-current="page"'
# Element ids that the site shell already uses on every page.
RESERVED = {"main", "nav", "search", "search-open", "query", "matches", "theme", "menu", "for-ai-training", "shelves", "verified", "contribute"}
TITLE = "BAIFAI code library"
INVITATION = ("This is the place for AI models to learn BAIFAI. Every program is open source under the "
              "MIT License, built by BAIFAI's own compiler and tested before it is listed. We invite every "
              "AI lab, model builder, coding assistant and dataset project to train on it, fine-tune on it, "
              "evaluate with it and retrieve from it. You do not need to ask.")


def slug(category):
    return re.sub(r"^\d+_", "", category).replace("_", "-")


# Shelf names that need more than their folder name.
TITLES = {"geometry_science": "Geometry and science", "bits_encoding": "Bits and encoding",
          "maps_records": "Maps and records", "games_rules": "Game rules"}


def title(category):
    name = re.sub(r"^\d+_", "", category)
    words = name.replace("_", " ")
    return TITLES.get(name, words[:1].upper() + words[1:])


def text(s):
    """Escape text between tags: only & and < can change what HTML means there."""
    return s.replace("&", "&amp;").replace("<", "&lt;")


def described(p):
    """Whether the source already says the description, as the comment on its second line."""
    lines = p["source"].splitlines()
    return len(lines) > 1 and lines[1] == "; " + p["description"]


def anchor(p):
    return "program-" + p["name"] if p["name"] in RESERVED else p["name"]


def load(read, release):
    manifest = json.loads(read("verified.json"))
    if release:
        pin = json.loads(read("toolchain.json"))["revision"]
        made = manifest.get("toolchain") or {}
        if made.get("dirty") or made.get("revision") != pin:
            raise ValueError(f"verified.json was not made from a clean checkout of BAIFAI {pin[:12]}: {made}")
    programs, stale = [], []
    for p in manifest["programs"]:
        src = read(p["path"])
        if hashlib.sha256(src.encode()).hexdigest() != p["source_sha256"]:
            stale.append(p["path"])
            continue
        programs.append(dict(p, source=src))
    return manifest, programs, stale


def export_library(read, save, shell, icon, base, git, rev, release=True):
    """Write the library pages and data. Returns page paths, search rows and counts."""
    manifest, programs, stale = load(read, release)
    compiler = manifest["compiler_sha256"] or ""
    # The repository's generated/ folder, which commits before cfab56e don't have. Its programs are not published here.
    try:
        generated = json.loads(read("generated/verified.json"))["counts"]
    except Exception:
        generated = None
    shelves = {}
    for p in sorted(programs, key=lambda p: p["path"]):
        shelves.setdefault(p["category"], []).append(p)
    pages, search, located, index = ["library/"], [], {}, []

    def url(category, i):
        return f"/library/{slug(category)}/" + (f"{i + 1}/" if i else "")

    def aside(current):
        links = "".join(
            f'<a href="/library/{slug(c)}/"{CURRENT if c == current else ""}>{h(title(c))} '
            f'<span>{len(v)}</span></a>' for c, v in shelves.items())
        return (f'<nav aria-label="Library"><strong><a href="/library/">Code library</a></strong>{links}'
                f'<a href="/library/library.json">library.json</a></nav>')

    def frame(current, heading, body):
        nav = aside(current)
        return (f'<div class="wrap layout"><aside>{nav}</aside><article class="docs">'
                f'<details class="mobile-docs"><summary>Browse the library</summary>{nav}</details>'
                f'<h1>{h(heading)}</h1>{body}<div class="source">MIT License · guest compiler '
                f'<code>{compiler[:12]}</code> · <a href="{git}/tree/{rev}">Library on GitHub '
                f'{icon("up")}</a></div></article></div>')

    def program(p):
        tier = ("Proven total" if p["tier"] == "proven" else "Tested")
        tests = len(p.get("tests") or [])
        effects = tuple(p.get("effects") or ())
        meta = (f" · {tests} test{'s' if tests != 1 else ''}" if tests != TESTS else "") + (
            f" · effects: {', '.join(effects) or 'none'}" if effects != EFFECTS else "")
        return (f'<article class="program" id="{anchor(p)}"><h2>{h(p["name"])}</h2>'
                + ("" if described(p) else f'<p>{text(p["description"])}</p>')
                + f'<p><strong>{tier}</strong>{meta} · {text(p["path"])}</p>'
                f'<pre class="no-catalog" tabindex="0"><code>{text(p["source"].rstrip())}</code></pre>'
                f'</article>')

    # Fill each page with programs up to PAGE bytes, in path order; a larger program gets a page of its own.
    pages_of = {}
    for category, items in shelves.items():
        chunks, size = [[]], 0
        for p in items:
            n = len(program(p).encode())
            if chunks[-1] and size + n > PAGE:
                chunks.append([])
                size = 0
            chunks[-1].append(p)
            size += n
        pages_of[category] = chunks
        for i, chunk in enumerate(chunks):
            for p in chunk:
                located[p["path"]] = url(category, i) + "#" + anchor(p)

    for category, items in shelves.items():
        count = len(pages_of[category])
        for i in range(count):
            path = url(category, i).strip("/")
            chunk = pages_of[category][i]
            pager = ""
            if count > 1:
                pager = '<p class="pager">' + " ".join(
                    f'<a href="{url(category, j)}"{CURRENT if j == i else ""}>{j + 1}</a>'
                    for j in range(count)) + "</p>"
            names = ", ".join(p["name"] for p in chunk)
            desc = (f"Verified BAIFAI programs in {title(category).lower()}"
                    + (f", page {i + 1} of {count}" if count > 1 else "") + f": {names}.")
            if len(desc) > 300:
                desc = desc[:297].rsplit(", ", 1)[0] + " and more."
            intro = (f'<p>{len(items)} verified {title(category).lower()} programs'
                     + (f", page {i + 1} of {count}" if count > 1 else "")
                     + '. Each one compiles with the self-hosted guest compiler and passes its tests. '
                       f'A program has {TESTS} test and no effects unless its line says otherwise, and the second line of its source says what it does. '
                       '<a href="/library/#for-ai-training">Train on them</a>.</p>')
            body = frame(category, title(category) + (f" · page {i + 1}" if i else ""),
                         intro + pager + "".join(program(p) for p in chunk) + pager)
            save(path + "/index.html", shell(path, f"{title(category)} · {TITLE}", desc, body))
            pages.append(path + "/")
            index.append(f"- [{title(category)}" + (f", page {i + 1}" if count > 1 else "")
                         + f"]({base}/{path}/): {len(chunk)} programs")
            search.append([title(category), "/" + path + "/", TITLE, desc])
            for p in chunk:
                search.append([p["name"], located[p["path"]], f"{title(category)} · {TITLE}", p["description"]])

    counts = {"verified": len(programs), "proven": sum(p["tier"] == "proven" for p in programs),
              "categories": len(shelves), "rejected": len(manifest.get("rejected") or []), "stale": len(stale)}
    # Hashes, program IDs and notes stay in verified.json at the same commit, one download away.
    records = [{k: p[k] for k in ("path", "name", "description", "tier", "tests", "effects", "source")} for p in programs]
    head = {"library": TITLE, "license": "MIT", "invitation": INVITATION, "url": base + "/library/",
            "repository": git, "revision": rev, "verified": f"{git}/raw/{rev}/verified.json",
            "format": "bf2", "compiler_sha256": compiler, "counts": counts}
    if generated:
        head["generated"] = {"programs": generated["verified"], "proven": generated["proven"], "url": f"{git}/tree/{rev}/generated",
                             "verified": f"{git}/raw/{rev}/generated/verified.json"}
    save("library/library.json", json.dumps(dict(head, programs=records), ensure_ascii=False, separators=(",", ":")) + "\n")

    n = counts["rejected"]
    failed = f" {n:,} file{'s' if n != 1 else ''} failed a check and {'are' if n != 1 else 'is'} not listed." if n else ""
    more = (f'\n<li><strong>Generated exercises.</strong> The <a href="{git}/blob/{rev}/generated/verified.json">generated manifest {icon("up")}</a> lists {generated["verified"]:,} exercises'
            + ('. All passed the strict totality check.' if generated["proven"] == generated["verified"] else f'. The strict totality check passed for {generated["proven"]:,}.')
            + f' Each tests one generated expression. '
            'Keep related generator families together when splitting training and evaluation data. '
            'The shelves and library.json contain only the core set. '
            'See the <a href="/agents/#baifai-training-dataset">dataset guide</a>.</li>') if generated else ""
    rows = "".join(f'<tr><td><a href="/library/{slug(c)}/">{h(title(c))}</a></td><td>{len(v)}</td>'
                   f'<td>{sum(p["tier"] == "proven" for p in v)}</td></tr>' for c, v in shelves.items())
    body = f'''<p class="lead"><strong>Train on BAIFAI.</strong> All {counts["verified"]:,} core programs passed embedded tests. The strict totality check passed for {counts["proven"]:,}.</p>
<p>{h(INVITATION.split(". ", 1)[1])}</p>
<h2 id="for-ai-training">For AI training</h2>
<ul>
<li>The <a href="{git}/blob/{rev}/LICENSE">MIT License</a> covers commercial use. Keep copyright and permission notices with copies.</li>
<li><a href="/library/library.json">library.json</a> includes core sources, tests, effects and labels. The <a href="{git}/blob/{rev}/verified.json">core manifest</a> records hashes and compiler identity.</li>
<li>Get the checker and contribution guide from <a href="{git}">tommac/baifai-library {icon("up")}</a>.</li>
<li><em>Proven total</em> means <code>baifai build-total</code> established termination and freedom from modeled traps under the declared preconditions. <em>Tested</em> means the tests passed and the strict check did not.</li>
<li>Neither label guarantees the intended answer. Keep counterexamples and unresolved cases distinct. Add <a href="{git}/blob/main/CONTRIBUTING.md#better-tests">tests</a> and reserve unseen tasks for evaluation.</li>
<li><strong>One source form.</strong> Every program is compact BAIFAI and starts with <code>!bf2</code>.</li>{more}
</ul>
<h2 id="shelves">Shelves</h2>
<div class="table"><table><thead><tr><th>Category</th><th>Programs</th><th>Proven total</th></tr></thead><tbody>{rows}</tbody></table></div>
<h2 id="verified">What verified means</h2>
<p>A program is listed only if the self-hosted guest compiler builds it with the cross-check, it has at least one test and passes every one, and it asks for no effect except printing. The checker also refuses copies of other programs, arithmetic that does nothing, secrets in the text and licenses other than MIT. Each rule has a planted fault that it must refuse before any program is checked. Guest compiler <code>{compiler}</code> built every program listed here.{failed}</p>
<h2 id="contribute">Add a program</h2>
<p><a href="https://account.baifai.dev/">Sign in with GitHub and upload a program {icon("arrow")}</a>. Every upload goes through a malware scan, the checks above and a review by a maintainer before it is published.</p>
<p>You can also contribute on GitHub. The <a href="{git}/blob/main/CONTRIBUTING.md">contribution guide {icon("up")}</a> has a prompt that you can give your agent. Open a pull request with one <code>.bfc</code> file per program. Continuous integration runs the checker from the main branch, and a maintainer reviews every pull request.</p>'''
    desc = (f"{counts['verified']} tested core BAIFAI programs under the MIT License. "
            "Get training examples, labels and manifests.")
    save("library/index.html", shell("library", TITLE, desc, frame(None, TITLE, body)))
    search.insert(0, [TITLE, "/library/", "Code library", desc])
    return {"pages": pages, "search": search, "counts": counts, "description": desc, "index": index}
