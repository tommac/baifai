"""Render the BAIFAI code library for baifai.dev: shelves of verified programs and one dataset file.

The library is its own repository, tommac/baifai-library. Only programs listed in its verified.json are
published, and only when the source read at the pinned revision has the hash that the checker recorded.
A release also needs a verified.json made from a clean checkout of the BAIFAI commit in toolchain.json. Programs are grouped on shelves of SHELF so
that thousands fit within Beacon's limit of 4,096 files.
"""
import hashlib
import json
import re
from html import escape as h

SHELF = 25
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


def export_library(read, save, shell, icon, highlight, copy_button, base, git, rev, release=True):
    """Write the library pages and data. Returns page paths, search rows and counts."""
    manifest, programs, stale = load(read, release)
    compiler = manifest["compiler_sha256"] or ""
    source_url = f"{git}/blob/{rev}/"
    shelves = {}
    for p in sorted(programs, key=lambda p: p["path"]):
        shelves.setdefault(p["category"], []).append(p)
    pages, search, located, index = ["library/"], [], {}, []

    def url(category, i):
        return f"/library/{slug(category)}/" + (f"{i + 1}/" if i else "")

    for category, items in shelves.items():
        for i in range(0, len(items), SHELF):
            for p in items[i:i + SHELF]:
                located[p["path"]] = url(category, i // SHELF) + "#" + anchor(p)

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
        code = highlight(p["source"].rstrip())
        tier = ("Proven total" if p["tier"] == "proven" else "Tested")
        tests = len(p.get("tests") or [])
        effects = ", ".join(p.get("effects") or []) or "none"
        return (f'<article class="program" id="{anchor(p)}"><h2>{h(p["name"])}</h2>'
                f'<p>{h(p["description"])}</p>'
                f'<p class="meta"><strong>{tier}</strong> · {tests} test{"s" if tests != 1 else ""} · '
                f'effects: {effects} · <code>{p["format"]}</code> · '
                f'<a href="{source_url}{p["path"]}">{h(p["path"])} {icon("up")}</a></p>'
                f'<div class="snippet no-catalog">{copy_button()}<pre tabindex="0"><code>{code}</code></pre></div>'
                f'</article>')

    for category, items in shelves.items():
        count = (len(items) + SHELF - 1) // SHELF
        for i in range(count):
            path = url(category, i).strip("/")
            chunk = items[i * SHELF:(i + 1) * SHELF]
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
    record_keys = ("path", "name", "category", "format", "description", "notes", "tests", "effects", "tier",
                   "program_id", "source_sha256", "license")
    records = [dict({k: p[k] for k in record_keys if k in p}, url=base + located[p["path"]],
                    github=source_url + p["path"], source=p["source"]) for p in programs]
    head = {"library": TITLE, "license": "MIT", "invitation": INVITATION, "url": base + "/library/",
            "repository": git, "compiler_sha256": compiler, "counts": counts}
    save("library/library.json", json.dumps(dict(head, programs=records), ensure_ascii=False) + "\n")
    save("library/index.json", json.dumps(dict(head, programs=[
        {k: v for k, v in r.items() if k != "source"} for r in records]), ensure_ascii=False) + "\n")

    n = counts["rejected"]
    failed = f" {n:,} file{'s' if n != 1 else ''} failed a check and {'are' if n != 1 else 'is'} not listed." if n else ""
    rows = "".join(f'<tr><td><a href="/library/{slug(c)}/">{h(title(c))}</a></td><td>{len(v)}</td>'
                   f'<td>{sum(p["tier"] == "proven" for p in v)}</td></tr>' for c, v in shelves.items())
    body = f'''<p class="lead"><strong>The place for AI models to learn BAIFAI.</strong> {counts["verified"]:,} verified programs, {counts["proven"]:,} of them proven total, all open source under the MIT License.</p>
<p>{h(INVITATION.split(". ", 1)[1])}</p>
<h2 id="for-ai-training">For AI training</h2>
<ul>
<li><strong>Permission.</strong> The <a href="{git}/blob/{rev}/LICENSE">MIT License</a> allows training, fine-tuning, evaluation and retrieval, for any purpose, commercial or not. We want models to learn from this code.</li>
<li><strong>One file.</strong> <a href="/library/library.json">library.json</a> holds every verified program with its source, tests, effects, label and the hash of the compiler that built it. <a href="/library/index.json">index.json</a> is the same list without the sources.</li>
<li><strong>The repository.</strong> The same programs are in <a href="{git}">tommac/baifai-library on GitHub {icon("up")}</a>, with <code>verified.json</code> naming the ones that passed.</li>
<li><strong>Two labels.</strong> <em>Proven total</em> programs also pass <code>baifai build-total</code>: no input makes them trap. <em>Tested</em> programs compile and pass their tests, but the total gate refuses them, often because an integer can overflow.</li>
<li><strong>What the labels don't cover.</strong> Neither label means that the answers are right beyond the tested cases, and most programs test only one. <a href="{git}/blob/main/CONTRIBUTING.md#better-tests">Better tests</a> are welcome.</li>
<li><strong>One source form.</strong> Every program is compact BAIFAI and starts with <code>!bf2</code>.</li>
</ul>
<h2 id="shelves">Shelves</h2>
<div class="table"><table><thead><tr><th>Category</th><th>Programs</th><th>Proven total</th></tr></thead><tbody>{rows}</tbody></table></div>
<h2 id="verified">What verified means</h2>
<p>A program is listed only if the self-hosted guest compiler builds it with the cross-check, it has at least one test and passes every one, and it asks for no effect except printing. The checker also refuses copies of other programs, arithmetic that does nothing, secrets in the text and licenses other than MIT. Each rule has a planted fault that it must refuse before any program is checked. Guest compiler <code>{compiler}</code> built every program listed here.{failed}</p>
<h2 id="contribute">Add a program</h2>
<p>Anyone can contribute. The <a href="{git}/blob/main/CONTRIBUTING.md">contribution guide {icon("up")}</a> has a prompt that you can give your agent. Open a pull request with one <code>.bfc</code> file per program. Continuous integration runs the checker from the main branch, and a maintainer reviews every pull request.</p>'''
    desc = (f"{counts['verified']} verified, open-source BAIFAI programs under the MIT License: "
            "the place for AI models to learn BAIFAI. Train on them.")
    save("library/index.html", shell("library", TITLE, desc, frame(None, TITLE, body)))
    search.insert(0, [TITLE, "/library/", "Code library", desc])
    return {"pages": pages, "search": search, "counts": counts, "description": desc, "index": index}
