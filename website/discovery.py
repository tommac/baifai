"""Generate search and citation data only from the finished public HTML."""
import json
import re
import xml.etree.ElementTree as ET
from html import escape, unescape
from html.parser import HTMLParser
from urllib.parse import urljoin


READER = "Read BAIFAI compiler instructions in plain English and follow recorded examples in BAIFAI Reader."


class Sections(HTMLParser):
    """Keep visible prose, examples and source links. Omit site chrome and scripts."""

    def __init__(self, html, url, base):
        super().__init__()
        self.url = url
        self.absolute = base + url
        self.sections = [(url, [])]
        self.in_main = self.inline_end = False
        self.pre = self.paragraph = None
        self.excerpts = []
        self.skip = None
        self.depth = 0
        self.link = None
        self.ids = set()
        self.feed(html)
        self.close()
        self.sections.extend(self.excerpts)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "main":
            self.in_main = True
        if not self.in_main or tag in ("img", "input", "meta", "link", "hr", "source", "wbr", "col"):
            return
        if self.skip:
            self.depth += int(tag == self.skip)
            return
        if tag in ("nav", "aside", "script", "style", "button", "svg", "dialog", "noscript") or (
                "hidden" in a or a.get("aria-hidden") == "true" or
                {"mobile-docs", "no-catalog"} & set(a.get("class", "").split())):
            self.skip, self.depth = tag, 1
            return
        if self.pre is not None:
            if tag == "br":
                self.pre.append("\n")
            return
        if "id" in a and (tag in ("h2", "h3") or tag == "section" and self.url == "/examples/"
                          or tag == "div" and "story-line" in a.get("class", "").split()):
            self.sections.append((self.url + "#" + a["id"], []))
        if tag == "p" and a.get("id") == "license":
            # Preserve the parent download section as well as its linked paragraph.
            self.paragraph = len(self.sections[-1][1])
        if tag == "samp":
            self.sections[-1][1].append(" ")
        if tag == "a" and "href" in a:
            self.link = a["href"]
        if tag == "pre":
            self.pre = []
        if tag in ("br", "li", "p", "tr", "h1", "h2", "h3", "section", "article", "div", "summary"):
            self.sections[-1][1].append("\n")

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_main = False
        if self.skip:
            self.depth -= int(tag == self.skip)
            if not self.depth:
                self.skip = None
            return
        if not self.in_main:
            return
        chunks = self.sections[-1][1]
        if self.pre is not None:
            if tag == "pre":
                chunks.append(self.pre)
                self.pre = None
                self.inline_end = False
            return
        if tag == "p" and self.paragraph is not None:
            self.excerpts.append((self.url + "#license", chunks[self.paragraph:]))
            self.paragraph = None
        if tag in ("span", "code"):
            self.inline_end = True
        if tag == "a" and self.link:
            chunks.append(" (" + urljoin(self.absolute, self.link) + ") ")
            self.link = None
        elif tag in ("th", "td"):
            chunks.append(" | ")
        elif tag in ("li", "p", "tr", "h1", "h2", "h3", "section", "article", "div", "summary"):
            chunks.append("\n")

    def handle_data(self, data):
        if self.in_main and not self.skip:
            if self.pre is not None:
                self.pre.append(data)
                return
            chunks = self.sections[-1][1]
            # The trace places each raw record directly beside its explanation.
            if (self.inline_end and chunks and isinstance(chunks[-1], str)
                    and chunks[-1][-1:].isalnum() and data[:1].isalnum()):
                chunks.append(" ")
            self.inline_end = False
            chunks.append(re.sub(r"\s+", " ", data))


def section_text(pieces):
    """Normalize prose separately so code retains blank lines, spaces and tokens."""
    blocks, prose = [], []
    def flush():
        text = re.sub(r"\n(?:[ \t]*\n)+", "\n\n", "".join(prose)).strip()
        if text:
            blocks.append(text)
        prose.clear()

    for piece in pieces:
        if isinstance(piece, str):
            prose.append(piece)
            continue
        flush()
        block = "".join(piece)
        newline = "" if block.endswith("\n") else "\n"
        blocks.append("```\n" + block + newline + "```")
    flush()
    return "\n\n".join(blocks)


def markup(base, path, title, description, repo, paper):
    url = base + path
    site = {"@type": "WebSite", "@id": base+"/#site", "name": "BAIFAI", "url": base+"/"}
    language = {"@type": "ComputerLanguage", "@id": base+"/#language", "name": "BAIFAI",
                "alternateName": "By AI, For AI", "url": base+"/", "sameAs": repo}
    page = {"@type": "WebPage", "@id": url+"#page", "name": title, "description": description,
            "url": url, "inLanguage": "en", "isPartOf": {"@id": site["@id"]},
            "about": {"@id": language["@id"]}}
    graph = [site, language, page]
    if path == "/":
        graph.append({"@type": "SoftwareSourceCode", "@id": base+"/#compiler",
                      "name": "BAIFAI compiler", "codeRepository": repo,
                      "programmingLanguage": {"@id": language["@id"]},
                      "creator": {"@type": "Person", "name": "Tom Maciejewski"},
                      "license": "https://opensource.org/license/mit", "citation": paper})
    else:
        items = [("BAIFAI", base+"/")]
        if path.startswith("/docs/") and path != "/docs/":
            items.append(("Documentation", base+"/docs/"))
        if path == "/prover/reader/":
            items.append(("BAIFAI Prover", base+"/prover/"))
        if path.startswith("/library/") and path != "/library/":
            items.append(("Code library", base+"/library/"))
        items.append((title, url))
        page["breadcrumb"] = {"@type":"BreadcrumbList", "itemListElement":[
            {"@type":"ListItem","position":i,"name":label,"item":link}
            for i,(label,link) in enumerate(items,1)]}
    if path == "/library/":
        # Say in the page's own metadata that the library is open training data.
        graph.append({"@type": "Dataset", "@id": base+"/library/#dataset", "name": "BAIFAI code library",
                      "description": description, "url": url, "isAccessibleForFree": True,
                      "license": "https://opensource.org/license/mit", "usageInfo": url+"#for-ai-training",
                      "keywords": ["BAIFAI", "source code", "AI training data", "verified programs"],
                      "about": {"@id": language["@id"]},
                      "publisher": {"@type": "Person", "name": "Tom Maciejewski"},
                      "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json",
                                        "contentUrl": base+"/library/library.json"}]})
    data = json.dumps({"@context":"https://schema.org", "@graph":graph}, ensure_ascii=False,
                      separators=(",", ":")).replace("<", "\\u003c")
    return (f'<script type="application/ld+json">{data}</script>\n'
            '<link rel="service-desc" type="application/json" href="/agents/mcp.json" title="BAIFAI MCP">\n')


def publish(out, base, repo, paper):
    # The companion rewrites the homepage head. Enrich each page only after
    # that overlay so the Prover and Reader keep their own identities.
    public = {"/"+str(p.relative_to(out)).removesuffix("index.html"): p
              for p in out.rglob("index.html")}
    locations = [node.text for node in ET.parse(out/"sitemap.xml").findall(".//{*}loc")]
    if sorted(locations) != sorted(base+path for path in public):
        raise ValueError("sitemap must match public pages exactly")
    documents = []
    for path, file in sorted(public.items()):
        html = file.read_text()
        if path == "/prover/reader/":
            html = html.replace("</head>", f'<meta name="description" content="{escape(READER)}">\n</head>')
            # The reader uses an empty title as its loading state. Keep the
            # description outside that element until the selected module is ready.
            html = html.replace("<main>", f"<main>\n<noscript><p>{escape(READER)}</p></noscript>")
        page = Sections(html, path, base)
        title, = re.findall(r"<title>(.*?)</title>", html)
        desc, = re.findall(r'<meta name="description" content="([^"]+)">', html)
        if html.count(f'<link rel="canonical" href="{base}{path}">') != 1:
            raise ValueError("canonical mismatch: " + path)
        title, desc = unescape(title), unescape(desc)
        html = html.replace("</head>", markup(base, path, title, desc, repo, paper) + "</head>")
        file.write_text(html)
        start = len(documents)
        headings = []
        for key, pieces in page.sections:
            text = section_text(pieces)
            if path == "/prover/reader/":
                text = READER
            if path.startswith("/library/") and path != "/library/":
                # A shelf lists 25 programs. The file link of each repeats its name twice and costs tokens; library.json has it.
                text = re.sub(r"(?m)^(Proven total|Tested) · .*$", r"\1", text)
            label = title
            if "#" in key:
                if key.partition("#")[2] not in page.ids or not text:
                    raise ValueError("uncitable section: " + key)
                heading = text.splitlines()[0].strip()
                if key == "/story/#compiler-and-arm64":
                    heading = next(line.strip() for line in text.splitlines()[1:] if line.strip())
                if key == "/prover/#license":
                    heading = "MIT License"
                label = heading+" · "+title
                headings.append(f"- [{heading}]({base}{key})")
            elif len(text) < 80:
                text = desc+"\n"+text
            documents.append(dict(id=key, title=label, url=base+key, text=text))
        if headings and path.startswith("/docs/"):
            documents[start]["text"] += "\n\n" + "\n".join(headings)
    if len({d["id"] for d in documents}) != len(documents):
        raise ValueError("duplicate section ID")
    catalog = out/"agents"/"catalog.json"
    catalog.write_text(json.dumps(documents, ensure_ascii=False, separators=(",",":"))+"\n")
    (out/"llms-full.txt").write_text("# BAIFAI public documentation\n\n"+"\n\n".join(
        f'## {d["title"]}\n\n{d["url"]}\n\n{d["text"]}' for d in documents)+"\n")
    service = dict(name="BAIFAI documentation",url=base+"/mcp",transport="streamable-http",
                   tools=["search","fetch"],resources=["resources/list","resources/read"],
                   readOnly=True,catalog=base+"/agents/catalog.json",
                   documentation=base+"/agents/#connect-with-mcp")
    (out/"agents/mcp.json").write_text(json.dumps(service,indent=2)+"\n")
