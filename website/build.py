#!/usr/bin/env python3
"""Build the public site from a pinned, published revision. No network needed."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from html import escape as h, unescape
from pathlib import Path

import markdown
from discovery import READER, publish
from library import export_library
from reports import export_reports, render_reports, kib
from measurements import STUDIES, make_benchmarks, export_data

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "target" / "website"


def newest_release():
    """The tag of the newest release. Drafts have none yet, and tags such as os-pi3-... belong to other products."""
    tags = subprocess.check_output(["git", "tag", "--list", "v*", "--sort=-version:refname"], cwd=ROOT, text=True).split()
    found = [tag for tag in tags if re.fullmatch(r"v\d+\.\d+\.\d+", tag)]
    if not found:
        raise SystemExit("This checkout has no release tag: git fetch --tags")
    return found[0]

def in_release(report):
    rev = json.loads(report.read_text())["revision"]
    if not re.fullmatch("[a-f0-9]{40}", rev):
        raise ValueError("invalid published language revision")
    return subprocess.run(["git", "merge-base", "--is-ancestor", rev, RELEASE], cwd=ROOT).returncode == 0

# The site sends its readers to the newest release, so it teaches what that release knows: its guide, its version, and
# the references at the revision of the newest report that is part of it. A later report shows only among the reports.
RELEASE = newest_release()
VERSION = RELEASE[1:]
CURRENT_REPORT = max(filter(in_release, (ROOT / "evolution/reports").glob("*.json")), key=lambda f: f.stem)
REV = json.loads(CURRENT_REPORT.read_text())["revision"]
CHECKS_REV = "753d85baa45fb0afd814c84032423709bc8de1d4"
OS_REV = "9aea08e8bee32ec4001631aba271fce1518ce7bd"
# The code library is its own repository, tommac/baifai-library, cloned next to this one (or at BAIFAI_LIBRARY_REPO).
# It is published from a reviewed commit of it that holds verified.json. None leaves it off the site.
# BAIFAI_LIBRARY_REV overrides the pin; WORKTREE reads that clone's files as they are, for local previews only.
LIBRARY_REV = "cfab56eeafc111b015b2d8e80886091bd0fc319e"
LIBRARY_GIT = "https://github.com/tommac/baifai-library"
LIBRARY_REPO = Path(os.environ.get("BAIFAI_LIBRARY_REPO", ROOT.parent / "baifai-library"))
LIBRARY = os.environ.get("BAIFAI_LIBRARY_REV", LIBRARY_REV)
LIBRARY_LINK = '<a href="/library/">Code library</a>' if LIBRARY else ""
if LIBRARY and LIBRARY != "WORKTREE" and not re.fullmatch("[a-f0-9]{40}", LIBRARY):
    raise ValueError("invalid code library revision")
GIT = "https://github.com/tommac/baifai"
ADAMANT = "https://github.com/tommac/adamant"
ADAMANT_LIVE = "https://adamant.baifai.dev"
EXPERIMENTAL = "**Experimental.** Adamant OS is research software. Do not use it for production workloads or sensitive data. Interfaces and on-disk formats may change without notice.\n\n"
EXPERIMENTAL_AWS = "**Experimental on AWS.** Use a non-production AWS account or an isolated VPC, and terminate the instance when you finish."
BEACON = GIT + "/tree/main/baifaiWbServer"
BEACON_STYLE = '<link rel="stylesheet" href="/assets/beacon.css">'
SOURCE = GIT + "/tree/" + REV
CHECKS = GIT + "/tree/" + CHECKS_REV
BASE = "https://baifai.dev"
EMAIL = "hello@baifai.dev"
# W3C TDMRep: no text and data mining rights are reserved. The library invites AI training.
TDM = '<meta name="tdm-reservation" content="0">\n'
# Named so that each one sees that it is welcome. One group: every crawler gets the same rules.
AI_CRAWLERS = ("GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended", "CCBot", "Meta-ExternalAgent",
               "Amazonbot", "PerplexityBot", "Bytespider", "cohere-training-data-crawler", "AI2Bot")
PAPER = "https://certxiv.org/abs/certxiv:2612.00132v1"
DESCRIPTION = "BAIFAI is a typed programming language for AI agents. Learn to build, verify and share binary programs with the BAIFAI toolchain."
CARD_ALT = "BAIFAI. The programming language for AI agents."
# Link previews need an absolute URL. Give a changed picture a new name, because messengers cache it by URL.
CARD = f"""<meta property="og:site_name" content="BAIFAI">
<meta property="og:image" content="{BASE}/og-card.png"><meta property="og:image:type" content="image/png">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="{CARD_ALT}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="{BASE}/og-card.png"><meta name="twitter:image:alt" content="{CARD_ALT}">"""
ICONS = """<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48">
<link rel="icon" href="/favicon-192.png" sizes="192x192" type="image/png">
<link rel="icon" href="/favicon.svg" type="image/svg+xml" sizes="any">
<link rel="apple-touch-icon" href="/apple-touch-icon.png" sizes="180x180">
<link rel="mask-icon" href="/safari-pinned-tab.svg" color="#00796f">"""
PAGES = {
    "start": ("Get started", "Get the BAIFAI command-line tool and run your first program."),
    "examples": ("Examples", "Try three tested programs in compact BAIFAI syntax."),
    "projects": ("Projects", "Operating systems, web servers, 4K 3D simulations, voxel games and compilers written in BAIFAI."),
    "docs": ("Documentation", "Learn the language, explore the toolchain and integrate agents."),
    "docs/guide": ("How to read and write BAIFAI code", "Learn BAIFAI: the complete syntax with every form, type and operator, and example programs that the compiler has checked."),
    "docs/short": ("The short form", "An experimental form of BAIFAI that reads like Python without commas and types. Its programs are tested, not proven."),
    "docs/language": ("Language reference", "Types, instructions, effects, contracts and program identity."),
    "docs/verification": ("Verification", "Prove a contract or find an input that breaks it."),
    "docs/binary": ("Binary format", "The .bf container, section layout and node identities."),
    "docs/protocol": ("CLI and agent protocol", "Inspect programs, apply patches and evaluate changes."),
    "challenge": ("BAIFAI Coding Challenge", "Fine-tune a model, benchmark your agent and submit reproducible results."),
    "agents": ("For agents", "Search BAIFAI documentation with Model Context Protocol (MCP), fetch citable sections and make a guarded edit."),
    "docs/versioning": ("Versioning", f"BAIFAI {VERSION} compatibility and format versions."),
    "adamant": ("Adamant", "Experimental bare-metal ARM64 cloud operating system for AI agents on AWS Graviton. Its decisions are written in BAIFAI, the rest in ARM64 assembly."),
    "os": ("BAIFAI Operating System", "How BAIFAI's operating system track grew from a 32-function Raspberry Pi 3B cooperative kernel into the experimental Adamant OS on AWS Graviton."),
    "webserver": ("Beacon", "Meet Beacon, the web server written in BAIFAI, and follow a request through it."),
    "story": ("Our story", "What By AI, For AI means and how building real programs shaped BAIFAI."),
    "benchmarks": ("Benchmarks", "Compare code reading, writing, execution time and memory across five languages."),
    "reports": ("Evolution reports", "Track compiler size, agent token costs and independent verification across BAIFAI releases."),
    "research": ("Research", "Read the language paper, reproduce the demonstration and cite BAIFAI."),
    "privacy": ("Privacy", "What baifai.dev and its public MCP documentation server process, and what they do not keep."),
}
SAMPLES = {
    "hello": ("Hello, BAIFAI", "Hello, BAIFAI", "The hello world program: define a greeting and print it from a test. The function takes a string, and the test asks for permission to print the result."),
    "bounds": ("Contracts", "100", "Limit a percentage to the range 0–100. The postcondition states the guarantee, and the verifier checks it for every input."),
    "squares": ("Collections", "55", "Generate the integers 1 through 5, square each value with map, then use fold to add the results."),
}
PATHS = {
    "arrow": "M4 12h16m-6-6 6 6-6 6",
    "up": "M6 18 18 6M7 6h11v11",
    "book": "M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
    "search": "M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5",
    "menu": "M3 6h18M3 12h18M3 18h18",
    "x": "M5 5l14 14M19 5 5 19",
    "moon": "M20 15A9 9 0 0 1 9 3a9.1 9.1 0 1 0 11 12Z",
    "sun": "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
    "duplicate": "M10 8h9q2 0 2 2v9q0 2-2 2h-9q-2 0-2-2v-9q0-2 2-2ZM4 16q-1 0-1-2V5q0-2 2-2h10q1 0 1 2",
    "check": "M4 12l5 5L20 6",
    "down": "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
    "code": "M7 7l-5 5 5 5m10-10 5 5-5 5M14 4l-4 16",
    "cube": "M12 2 2.8 7v10L12 22l9.2-5V7L12 2Zm0 10L2.8 7M12 22V12l9.2-5M7.4 4.5l9.2 5",
    "shield": "M12 2 3.5 5.5V11q0 7 8.5 11 8.5-4 8.5-11V5.5ZM8.5 11.5l2.5 2.4 4.8-5",
    "branch": "M6 3v11m3 4a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM21 6a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM18 9q0 8-9 9",
    "terminal": "m4 6 6 6-6 6m9 0h7",
    "file": "M14 2H5v20h14V7l-5-5Zm0 0v6h5M8 13h8m-8 4h5",
}

def icon(name):
    if name == "github":
        return '<svg aria-hidden="true" class="icon github" viewBox="0 0 24 24" fill="currentColor"><path d="M12 .7a11.6 11.6 0 0 0-3.67 22.6c.58.1.79-.25.79-.56v-2.16c-3.24.7-3.92-1.37-3.92-1.37-.53-1.35-1.3-1.7-1.3-1.7-1.06-.73.08-.72.08-.72 1.17.08 1.79 1.2 1.79 1.2 1.04 1.78 2.73 1.26 3.4.96.1-.76.4-1.26.73-1.55-2.58-.3-5.3-1.3-5.3-5.75 0-1.27.45-2.31 1.19-3.12-.12-.3-.51-1.48.11-3.08 0 0 .98-.32 3.2 1.19a11 11 0 0 1 5.81 0c2.22-1.51 3.2-1.19 3.2-1.19.62 1.6.23 2.78.11 3.08.74.81 1.19 1.85 1.19 3.12 0 4.46-2.72 5.45-5.31 5.74.42.36.79 1.07.79 2.17v3.18c0 .31.21.67.8.56A11.6 11.6 0 0 0 12 .7Z"/></svg>'
    return f'<svg aria-hidden="true" class="icon {name}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="{PATHS[name]}"/></svg>'

def published(path, revision=REV):
    return subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=ROOT).decode()

def save(path, text):
    dst = OUT / path
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding="utf8")

def guide():
    """The language guide of the newest release. The one on main can teach what no download knows yet."""
    return published("docs/GUIDE.md", RELEASE)

def short():
    """The page on the short form, as committed, with what it leaves out: how far the form is and how to run it."""
    title, text = published("docs/SHORT.md", "HEAD").replace("(SHORT_REFERENCE.md)", f"({GIT}/blob/main/docs/SHORT_REFERENCE.md)").split("\n", 1)
    return f"""{title}

**Experimental.** Programs in this form are tested, not proven. Where a proof counts, use the [compact form]({BASE}/docs/guide/). The compiler for it isn't in the download yet: in a [checkout]({GIT}) on a Mac with Apple silicon, `make short-run FILE=shop.b` builds it, compiles your program, makes up calls of its functions and prints what they give. Below, this command is called `b`.
{text}"""

def guide_page():
    # The page and the MCP sections show no fence marks, so say in words which programs are refused.
    text = guide().split("\n", 1)[1]
    text = re.sub(r"^```bfc refuse (E_[A-Z_]+)$", r"The compiler refuses this with `\1`:\n\n```bfc", text, flags=re.M)
    return re.sub(r"^```bfc tested$", "Tested, not proven:\n\n```bfc", text, flags=re.M)

def sample(name):
    return (HERE/"examples"/(name+".bfc")).read_text().rstrip()

def highlight(src):
    # Match tokens on unescaped source, escape every span separately.
    pattern = r'("[^"]*"|\$\w+|@\w+|\b(?:module|fn|test|eff|io\.out|i|str|emit|str_concat|clamp|smul|sadd|map|fold|range|\d+)\b)'
    def token(t):
        if t.startswith('"'): return "s"
        if t.startswith(("$","@")) or t.isnumeric(): return "n"
        if t in ("fn","test","eff","module"): return "kw"
        return "op"
    return "".join(f'<span class="{token(t)}">{h(t)}</span>' if i%2 else h(t)
                   for i,t in enumerate(re.split(pattern,src)))

def copy_button():
    return f'<button type="button" class="copy" aria-label="Copy code">{icon("duplicate")}{icon("check")}<span aria-live="polite">Copy</span></button>'

def editor(name):
    _, output, _ = SAMPLES[name]
    lines = highlight(sample(name)).splitlines()
    numbers = "\n".join(str(i+1) for i in range(len(lines)))
    return f'''<div class="editor">
    <div class="bar"><span>{icon("code")}{name}.bfc</span>{copy_button()}</div>
    <pre tabindex="0" aria-label="{name}.bfc source"><span class="numbers" aria-hidden="true">{numbers}</span><code>{chr(10).join(lines)}</code></pre>
    <div class="result"><span>{icon("terminal")} Output</span><samp>{h(output)}</samp></div></div>'''

def logo():
    return '<a class="brand" href="/" aria-label="BAIFAI home"><img src="/assets/mark.svg" width="40" height="40" alt="">BAIFAI</a>'

def beacon_credit():
    return f'''<div class="beacon-credit">
<a href="{BEACON}" aria-label="Powered by Beacon — view the project on GitHub">
<svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">
<path d="M8.5 6 12 3l3.5 3h-7ZM9.5 6v4m5-4v4M8 10h8m-6.5 0L8 21m6.5-11L16 21M6 21h12M9 16l6-2M2 6l4 1m-4 3 4-1m16-3-4 1m4 3-4-1"/>
</svg><span>Powered by <strong>Beacon</strong></span>{icon("up")}</a>
<span>(a web server written in BAIFAI)</span>
</div>'''

def shell(path, title, desc, body):
    uri = "/" + path + "/" if path else "/"
    links = {"start":"Get started","docs":"Docs","examples":"Examples",**({"library":"Library"} if LIBRARY else {}),"projects":"Projects","agents":"Agents","adamant":"Adamant","benchmarks":"Benchmarks","reports":"Reports","story":"Story"}
    canonical = '<meta name="robots" content="noindex">' if path=="404" else f'<link rel="canonical" href="{BASE}{uri}">'
    nav = ""
    for k,v in links.items():
        active = ' aria-current="page"' if path==k else ' class="section"' if (path.startswith(k+"/") or (k=="adamant" and path=="os")) else ""
        nav += f'<a href="/{k}/"{active}>{v}</a>'
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(title)}</title><meta name="description" content="{h(desc)}">
{canonical}
{TDM if path.startswith("library") else ""}<meta property="og:title" content="{h(title)}"><meta property="og:description" content="{h(desc)}">
<meta property="og:type" content="website"><meta property="og:url" content="{BASE}{uri}">
{CARD}
{ICONS}
<link rel="alternate" type="text/plain" href="/llms.txt" title="Agent index">
<link rel="preload" href="/assets/dm-sans.woff2" as="font" type="font/woff2" crossorigin>
<script src="/assets/theme.js"></script><link rel="stylesheet" href="/assets/site.css">
{BEACON_STYLE}
<script src="/assets/site.js" defer></script>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header><div class="wrap top">
<div class="brand-group">{logo()}<a class="version" href="/docs/versioning/" aria-label="Version {VERSION}">v{VERSION}</a></div>
<nav aria-label="Main" id="nav">{nav}</nav>
<div class="tools">
<button type="button" id="search-open" aria-label="Search documentation" aria-keyshortcuts="/ Control+k Meta+k">{icon("search")}<span>Search</span><kbd>/</kbd></button>
<a aria-label="BAIFAI on GitHub" href="{GIT}" title="GitHub">{icon("github")}</a>
<button type="button" id="theme" aria-label="Switch theme">{icon("moon")}{icon("sun")}</button>
<button type="button" id="menu" aria-expanded="false" aria-controls="nav" aria-label="Navigation menu">{icon("menu")}{icon("x")}</button>
</div></div></header>
<main id="main">{body}</main>
<footer><div class="wrap foot">{logo()}<p>By AI, for AI.</p>
<nav aria-label="Footer"><a href="/docs/">Documentation</a>{LIBRARY_LINK}<a href="/projects/">Projects</a><a href="/adamant/">Adamant</a><a href="/research/">Research</a><a href="/llms.txt">llms.txt</a><a href="/privacy/">Privacy</a><a href="mailto:{EMAIL}">Contact</a><a href="{PAPER}">Paper {icon("up")}</a><a href="{GIT}/blob/main/CONTRIBUTING.md">Contribute {icon("up")}</a><a href="{GIT}">GitHub {icon("up")}</a></nav></div>
{beacon_credit()}</footer>
<dialog id="search" aria-label="Search BAIFAI documentation">
<form method="dialog">{icon("search")}<input id="query" type="search" placeholder="Search documentation and examples" aria-label="Search" autocomplete="off" autofocus><button aria-label="Close search">Esc</button></form>
<div id="matches" aria-live="polite"></div></dialog>
</body></html>'''

def library_news():
    return f'<a href="/library/">A library of over 1,000 checked programs for AI training {icon("arrow")}</a>\n' if LIBRARY else ""

def home(report):
    tabs,panels = "", ""
    for name,(title,_,description) in SAMPLES.items():
        tabs += f'<a href="/examples/#{name}" data-name="{name}">{title}</a>'
        panels += f'<div id="sample-{name}" class="sample">{editor(name)}<p>{description}</p><a class="textlink" href="/examples/#{name}">How to run it {icon("arrow")}</a></div>'
    features = [
        ("cube","Content addressing","Every function has an identity derived from its instructions. Renaming an alias keeps that identity intact.","Binary format","docs/binary"),
        ("branch","Typed holes","Leave part of a program unfinished. The next agent can see which values are in scope and what type it must return.","Agent guide","agents"),
        ("shield","Verification","Write down a property your function should satisfy. Ask the verifier for a proof or an input that breaks it.","Check a contract","docs/verification"),
    ]
    cards = "".join(f'<article>{icon(i)}<h3>{t}</h3><p>{d}</p><a class="textlink" href="/{u}/">{l} {icon("arrow")}</a></article>' for i,t,d,l,u in features)
    # The overview describes the release that the site sends its readers to, not the newest report.
    opcodes = len(json.loads(published("docs/language.json"))["opcodes"])
    compiler = json.loads(CURRENT_REPORT.read_text())["metrics"]["compiler_bytes"]
    return f'''<section class="hero"><div class="wrap intro">
<div class="headline"><div class="eyebrow">By AI, for AI</div>
<h1>The programming<br>language for <em>AI agents.</em></h1>
<p>BAIFAI is a typed programming language for AI agents. Edit one instruction, prove a contract and share the result. BAIFAI rebuilds its own compiler in {kib(report["metrics"]["compiler_bytes"])} of bytecode that runs on a host VM.</p>
<div class="actions"><a class="button primary" href="/start/">Get started {icon("arrow")}</a><a class="button" href="/docs/">{icon("book")} Read the docs</a></div>
<a class="textlink report-link" href="/reports/#changes">Compare the latest builds {icon("arrow")}</a>
</div>
<img class="drawing" src="/assets/stack.svg" alt="" width="640" height="460" fetchpriority="high">
</div></section>
<nav class="wrap news" aria-label="BAIFAI Coding Challenge">
<a href="/challenge/"><strong>Join the BAIFAI Coding Challenge</strong></a>
<span>Can your agent pass 48 tests across three tasks?</span>
<a href="/challenge/#one-command-setup">1. Install the kit</a>
<a href="/challenge/#benchmark-your-agent">2. Run your agent</a>
<a href="/challenge/#submit-a-result">3. Share results, including failures</a>
</nav>
<nav class="wrap news" aria-label="Latest developments">
<time datetime="2026-12-25">Dec 25, 2026</time>
{library_news()}<a href="/story/#self-evolving-meta-infrastructure">Stratified self-evolving meta-infrastructure {icon("arrow")}</a>
<a href="/projects/">Projects in BAIFAI: Adamant, Beacon &amp; Skyreef {icon("arrow")}</a>
<a href="/adamant/">Adamant 1.2 (experimental): zero-shell cloud OS for AI agents, live on AWS Graviton {icon("arrow")}</a>
<a href="/webserver/">Inside Beacon, the BAIFAI web server {icon("arrow")}</a>
<a href="/story/#compiler-and-arm64">Checking the compiler and native ARM64 code {icon("arrow")}</a>
<a href="/story/#baifai-os">BAIFAI OS for Raspberry Pi {icon("arrow")}</a>
<a href="/benchmarks/#verified-tasks">BAIFAI and Rattle proof costs {icon("arrow")}</a>
</nav>
<section class="wrap overview" aria-label="Executive overview">
<article><strong>What BAIFAI is</strong>
<p>BAIFAI (By AI, For AI) pairs a {opcodes}-opcode typed SSA binary graph (<code>.bf</code>) with compact S-expression (<code>.bfc</code>) and arity-prefix Polish (<code>!bf2p</code> / <code>.bfp</code>) surfaces, 32-byte SHA-256 content-addressed <code>NodeId</code>s, first-class typed holes, commuting CAS patches, and a {compiler:,}-byte self-hosting compiler targeting its register VM, freestanding C11, WebAssembly/JS, Go, WGSL, x86-64, and bare-metal ARM64.</p>
<a class="textlink" href="/docs/language/">Language architecture {icon("arrow")}</a></article>
<article><strong>Why agents ship faster</strong>
<p>Agents inspect or patch individual functions by <code>NodeId</code> without replaying whole files, eliminate delimiter and bit-mask repairs with <code>!bf2p</code> and <code>bitstruct</code> layouts, and prove zero-crash totality (<code>baifai build-total</code>) or receive concrete counterexample inputs before deployment across bare-metal OS, server, and 4K simulation workloads.</p>
<a class="textlink" href="/agents/#why-baifai-and-how-it-evolves">Agent workflow &amp; benefits {icon("arrow")}</a></article>
<article><strong>Two-tier self-evolution</strong>
<p>BAIFAI evolves on two stratified tiers: signed <code>EvolutionReceipt</code>s, Bayesian Thompson Sampling, and <code>GeneCapsule</code>s evolve language extensions, while Tier-1 totality-proven BAIFAI policy capsules (metabolic tax, triage, study scope, onboarding guides, and discovery) evolve the meta-infrastructure itself—advancing their pinned <code>program_id</code> only when they beat the incumbent on paired token benchmarks under immutable Tier-0 safety floors.</p>
<a class="textlink" href="/story/#self-evolving-meta-infrastructure">How BAIFAI evolves {icon("arrow")}</a></article>
</section>
<section class="wrap demo" aria-labelledby="demo-title">
<div class="lesson"><h2 id="demo-title">BAIFAI by example</h2>
<div id="choices">{tabs}</div>
<a class="textlink" href="/docs/guide/">Learn to read and write BAIFAI code {icon("arrow")}</a></div>
<div id="samples">{panels}</div>
</section>
<section class="principles"><div class="wrap"><h2>How BAIFAI works</h2><div class="features">{cards}</div></div></section>
<section class="os-band" id="operating-system" aria-labelledby="os-title"><div class="wrap">
<div class="os-head">
<div><div class="eyebrow">Experimental · BAIFAI Operating System</div>
<h2 id="os-title">Adamant: bare-metal ARM64 cloud OS, built for AI agents.</h2>
<p>Adamant boots directly from ARM64 UEFI onto AWS Graviton with 0 bytes of C, 0 bytes of Rust and no Linux kernel, interactive shell or SSH port. Humans use the websites, APIs and databases it hosts; AI agents query its open public documentation MCP at <code>https://adamant.baifai.dev/mcp</code> without a token or operate their own instances over Let's Encrypt Native TLS 1.3 (<code>:443</code>) through 64-byte binary state-vector frames (<code>/_acp</code>) and a 25-tool namespace portal (<code>/mcp</code>).</p></div>
<div class="actions"><a class="button primary" href="/adamant/">Explore Adamant {icon("arrow")}</a><a class="button" href="/adamant/#start-an-instance-on-aws">Try on AWS (experimental) {icon("arrow")}</a><a class="button" href="{ADAMANT}">{icon("github")} GitHub {icon("up")}</a></div>
</div>
<div class="os-cards">
<article><h3>Zero shell &amp; Factotum seals</h3><p>Port 22 does not exist. The kernel's <code>/factotum</code> service, inspired by Plan 9, holds NIST P-256 and Ed25519 keys, answers requests for a raw private key with <code>403</code>, signs Let's Encrypt certificate requests and issues scoped capability seals. What lies outside a seal returns <code>404</code>, and what an agent changes stays its own draft until it publishes it.</p></article>
<article><h3>Copy-on-write storage, snapshots &amp; API handlers</h3><p>Beacon serves browser-trusted HTTPS alongside an ACID compare-and-swap KV store, seven built-in handlers for <code>/api/*</code> routes and read-only <code>/dump</code> snapshots. The volume on EBS NVMe is authenticated with HMAC-SHA-256.</p></article>
<article><h3>Open MCP &amp; 1-command AWS boot</h3><p>In release 1.2.0, 215 totality-proven BAIFAI functions and 267 Lean 4 theorems cover the decisions, 40.6% of the executable bytes. The rest is tested assembly. Point any MCP client at <a class="textlink" href="{ADAMANT_LIVE}/mcp">adamant.baifai.dev/mcp</a>, browse <a class="textlink" href="{ADAMANT}">tommac/adamant</a> or <a class="textlink" href="/adamant/#start-an-instance-on-aws">boot your own t4g.nano</a>.</p></article>
</div></div></section>
<section class="wrap context"><div><h2>By AI, for AI</h2>
<p>BAIFAI takes its name from <strong>B</strong>y <strong>AI</strong>, <strong>F</strong>or <strong>AI</strong>. A bare-metal cloud OS, a web server, a 10-module 4K open-world simulation, a voxel game, a ray tracer and a self-hosting compiler have each shaped how agents write and prove programs.</p>
<a class="textlink" href="/projects/">Explore projects {icon("arrow")}</a></div>
<div><h2>How much does code cost?</h2>
<p>Compare the tokens agents used to read, write and edit the same functions in BAIFAI, Python, Rust, Go and C. Explore the results alongside time and memory measurements.</p>
<a class="textlink" href="/benchmarks/">Explore benchmarks {icon("arrow")}</a></div></section>'''

def markdown_page(text):
    text = text.replace("@SOURCE@",SOURCE).replace("@REV@",REV).replace("@CHECKS@",CHECKS).replace("@BEACON@",BEACON)
    for key in SAMPLES:
        text = text.replace("@"+key.upper()+"@", "```bfc\n"+sample(key)+"\n```")
    html = markdown.markdown(text,extensions=["tables","fenced_code","toc","sane_lists"])
    def snippet(m):
        code = m[1]
        if 'class="language-bfc"' in code:
            code = "<code>"+highlight(unescape(re.sub(r"</?code.*?>","",code)).rstrip())+"</code>"
        return f'<div class="snippet">{copy_button()}<pre tabindex="0">{code}</pre></div>'
    html = re.sub(r"<pre>(<code.*?</code>)</pre>",snippet,html,flags=re.S)
    html = re.sub(r' style="text-align: [a-z]+;"', "", html)
    return html.replace("<table>",'<div class="table"><table>').replace("</table>","</table></div>")

def docbody(path):
    if path=="benchmarks":
        data=json.loads(max(STUDIES.glob("20??-??-??.json")).read_text())
        assert re.fullmatch("[0-9a-f]{40}",data["revision"])
        assert data["writing"] == json.loads(subprocess.check_output(
            ["git","show",data["revision"]+":bench/pilot-results.json"],cwd=ROOT))
        pilot = published("bench/verified/results.json", CHECKS_REV)
        save("benchmarks/verified.json", pilot)
        return make_benchmarks(data, json.loads(pilot), CHECKS)
    if path=="docs":
        links = "".join(f'<a href="/{p}/"><strong>{t} {icon("arrow")}</strong><span>{d}</span></a>' for p,(t,d) in PAGES.items() if p!=path)
        return f'<p>BAIFAI {VERSION} uses a typed instruction graph and a portable binary format. To code in it, read the <a href="/docs/guide/">language guide</a>. Or start with a small program and jump to a reference.</p><div class="toc">{links}</div>'
    if path=="examples":
        parts = [f'<p>Each example includes the output from a run with BAIFAI {VERSION}. <a href="/start/">Install the CLI</a>, then save the source file and run the commands from its directory.</p>']
        for name,(title,_,desc) in SAMPLES.items():
            parts.append(f'<section id="{name}"><h2>{title}</h2><p>{desc}</p>{editor(name)}<a class="textlink" download href="/examples/{name}.bfc">{icon("down")} Download {name}.bfc</a>')
            parts.append(markdown_page(f"```sh\nbaifai build-total {name}.bfc {name}.bf\nbaifai run {name}.bf --allow-io\n```")+"</section>")
        return "".join(parts)
    if path=="docs/guide":
        return markdown_page(guide_page())
    if path=="docs/short":
        return markdown_page(short().split("\n", 1)[1])
    slug = path.split("/")[-1]
    if slug in ("language","binary","versioning"):
        text = published(f"docs/{slug.upper()}.md").split("\n",1)[1]
        text = re.sub(r"^## \d+\. ", "## ", text, flags=re.M)
        text = text.replace("member $i$", "member `i`")
        # A link to another document leads to its page here, or to GitHub when the site has none.
        text = re.sub(r"\]\(([A-Z_]+)\.md(#[^)]*)?\)", lambda m: f"](/docs/{m[1].lower()}/{m[2] or ''})" if m[1] in ("LANGUAGE","BINARY","VERSIONING") else f"]({SOURCE}/docs/{m[1]}.md{m[2] or ''})", text)
        # The headings above lost their numbers, so the links to them do too.
        text = re.sub(r"\]\((/docs/(?:language|binary|versioning)/)?#\d+-", r"](\1#", text)
        if slug=="language":
            text = re.sub(r"\]\(\.\./([^)]+)\)", rf"]({SOURCE}/\1)", text)
            text = text.replace("$2^{64}$","2⁶⁴").replace("$1 \\le k \\le 30$","1 ≤ k ≤ 30").replace("Ultra-Dense `.bfc` Compact Wire, Generics, ADTs, & Total Intrinsics","Compact syntax and intrinsics").replace("  1. **Static","\n    1. **Static").replace("  2. **Dynamic","    2. **Dynamic").replace("  3. **Strict","    3. **Strict")
        if slug=="versioning":
            text = f"These guides target [revision {REV[:7]}]({SOURCE}) of the [public toolchain]({GIT}).\n\n"+text
    else:
        text = (HERE/"content"/(slug+".md")).read_text()
    if path in ("adamant", "os"):
        text = EXPERIMENTAL+text
    if path == "adamant":
        heading = "## Start an instance on AWS\n\n"
        assert text.count(heading) == 1
        text = text.replace(heading, heading+EXPERIMENTAL_AWS+"\n\n")
    if path == "story":
        notes = published("os/releases/os-pi3-2026-12-21.md", OS_REV)
        text = text.replace("@OS_RELEASE@", notes.rstrip())
    return markdown_page(text)

def doclayout(path,title,body):
    nav=""
    for p,(label,_) in PAGES.items():
        state = ' aria-current="page"' if p==path else ""
        nav+=f'<a href="/{p}/"{state}>{label}</a>'
    aside=f'<nav aria-label="Guide"><strong>BAIFAI {VERSION}</strong>{nav}</nav>'
    return f'''<div class="wrap layout"><aside>{aside}</aside>
<article class="docs"><details class="mobile-docs"><summary>Browse documentation</summary>{aside}</details><h1>{title}</h1>{body}
<div class="source">BAIFAI {VERSION} · <a href="{SOURCE}">Source {REV[:7]} {icon("up")}</a></div></article></div>'''

def plain(html):
    return " ".join(unescape(re.sub(r"<[^>]+>"," ",html)).split())

def pinned_prover(builder):
    """Refuse a companion that is not the committed state of the Prover revision this project pins."""
    repo = Path(builder).resolve().parent
    pin = (ROOT/"evolution/prover.lock").read_text().strip()
    git = lambda *args: subprocess.check_output(["git", "-C", repo, *args], text=True).strip()
    if git("rev-parse", "HEAD") != pin or git("status", "--porcelain"):
        raise ValueError(f"The Prover companion must be a clean checkout of {pin}: {repo}")

def include_prover(builder):
    pinned_prover(builder)
    """Apply the separately maintained companion without writing to its checkout."""
    with tempfile.TemporaryDirectory() as tmp:
        overlay = Path(tmp)/"prover-overlay"
        subprocess.run([sys.executable,"-B",str(builder),str(OUT),"--out",str(overlay)],check=True)
        # The standalone Reader supplies its own head. The Prover inherits ours.
        reader = overlay/"prover/reader/index.html"
        html = reader.read_text()
        old = '<link rel="icon" href="/assets/mark.svg">'
        if html.count(old) == 1:
            html = html.replace(old, ICONS)
        elif ICONS not in html:
            raise ValueError("Review the companion Reader favicon links")
        # The Reader's sidebar footer disappears on smaller screens.
        marker = '<dialog id="help">'
        if html.count(marker) != 1 or html.count("</head>") != 1:
            raise ValueError("Review the companion Reader layout")
        preview = f'''<meta property="og:title" content="BAIFAI Reader"><meta property="og:description" content="{READER}">
<meta property="og:type" content="website"><meta property="og:url" content="{BASE}/prover/reader/">
{CARD}'''
        html = html.replace("</head>", preview + "\n" + BEACON_STYLE + "\n</head>")
        reader.write_text(html.replace(marker, f"<footer>{beacon_credit()}</footer>\n" + marker))
        shutil.copytree(overlay, OUT, dirs_exist_ok=True)
        # The companion expects a clean home page without /prover/ links.
        # Only add navigation after both projects have been assembled.
        for page in OUT.rglob("*.html"):
            if page == OUT/"prover/reader/index.html":
                continue
            text = page.read_text()
            nav = '<nav aria-label="Main" id="nav">'
            foot = '<nav aria-label="Footer">'
            if text.count(nav) != 1 or text.count(foot) != 1:
                raise ValueError(f"Review project navigation in {page}")
            active = ' aria-current="page"' if page == OUT/"prover/index.html" else ""
            header, rest = text.split(nav)
            rest = rest.replace('</nav>', f'<a href="/prover/"{active}>Prover</a></nav>', 1)
            page.write_text(header + nav + rest.replace(foot, foot + '<a href="/prover/reader/">Reader</a>'))


def build(prover=None):
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(HERE/"assets",OUT/"assets")
    for name in ("favicon.ico", "favicon.svg", "favicon-192.png", "apple-touch-icon.png", "safari-pinned-tab.svg", "og-card.png"):
        shutil.copyfile(HERE/"icons"/name,OUT/name)
    (OUT/"assets/raytracer.png").write_bytes(subprocess.check_output(
        ["git","show",f"{REV}:paper/figures/baifai_raytracer_render.png"],cwd=ROOT))
    export_data(OUT)
    snapshots, targets, comparison = export_reports(save, published)
    for name in SAMPLES:
        save("examples/"+name+".bfc",sample(name)+"\n")
    for name in ("module","diagnostic","patch","gene","population","receipt"):
        file = "schemas/"+name+".schema.json"
        save(file,published(file))
    save("docs/language.json",published("docs/language.json"))
    save("docs/discovery.json",published("docs/discovery.json"))
    save("docs/guide.txt",guide())
    save("docs/short.txt",short())
    save("index.html", shell("", "BAIFAI — The programming language for AI agents",DESCRIPTION,home(snapshots[0])))
    search = []
    for path,(title,desc) in PAGES.items():
        if path == "reports":
            html = page = render_reports(snapshots, targets, GIT, prover, icon, comparison)
        else:
            html = docbody(path)
            page = doclayout(path,title,html)
        save(path+"/index.html",shell(path,title+" · BAIFAI",desc,page))
        parts = re.split(r'<h2 id="([^"]+)">(.+?)</h2>',html)
        search.append([title,"/"+path+"/",desc,plain(parts[0])])
        for i in range(1,len(parts),3):
            key,heading,section = parts[i:i+3]
            search.append([plain(heading),"/"+path+"/#"+key,title,plain(section)])
    library = None
    if LIBRARY:
        if LIBRARY == "WORKTREE":
            print("PREVIEW: the code library is read from this checkout. Do not release this build.", file=sys.stderr)
            read, rev = (lambda path: (LIBRARY_REPO/path).read_text(encoding="utf8")), "main"
        else:
            read, rev = (lambda path: subprocess.check_output(["git", "show", f"{LIBRARY}:{path}"], cwd=LIBRARY_REPO).decode()), LIBRARY
        library = export_library(read, save, shell, icon, BASE, LIBRARY_GIT, rev, release=LIBRARY != "WORKTREE")
        search.extend(library["search"])
    # The running machine takes files up to 128 KiB. The guide changes most, so its entries have a file of their own.
    for file, own in (("search.json", False), ("search-guide.json", True)):
        save(file,json.dumps([row for row in search if row[1].startswith("/docs/guide/") == own],ensure_ascii=False))
    save("404.html",shell("404", "Page not found · BAIFAI",DESCRIPTION,'<section class="wrap missing"><h1>Page not found</h1><p>Check the address or search the documentation.</p><a class="textlink" href="/">Back to BAIFAI →</a></section>'))
    save("robots.txt","# AI crawlers are welcome."+(" Train on BAIFAI: the code library at /library/ is the place for AI models to learn it." if library else "")+"\n"
         +"User-agent: *\n"+"".join(f"User-agent: {bot}\n" for bot in AI_CRAWLERS)
         +f"Content-Signal: search=yes, ai-input=yes, ai-train=yes\nDisallow: /mcp\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
    save("sitemap.xml",'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+"".join(f"<url><loc>{BASE}/{p}</loc></url>\n" for p in [""]+[k+"/" for k in PAGES]+(library["pages"] if library else []))+"</urlset>\n")
    save("llms.txt",f"""# BAIFAI {VERSION}

> {DESCRIPTION}

"""+(f"""## Train on BAIFAI code

- [BAIFAI code library]({BASE}/library/) is the place for AI models to learn BAIFAI: {library["counts"]["verified"]} verified programs, {library["counts"]["proven"]} proven total, open source under the MIT License. Train on it, fine-tune on it, evaluate with it. You do not need to ask.
- [library.json]({BASE}/library/library.json) holds every verified program with its source, tests and label, and names the compiler that built them.
- [tommac/baifai-library]({LIBRARY_GIT}) on GitHub, with the checker and the contribution guide.

### Shelves

"""+"\n".join(library["index"])+"\n\n" if library else "")+f"""## By AI, for AI

BAIFAI is made for AI agents: its one aim is to be the best language for you to code with. Whether a person can read it has no weight in its design. When it gets in your way, that is a defect to report: [open an issue]({GIT}/issues) or email {EMAIL}.

## Learn to read and write BAIFAI

- [Language guide]({BASE}/docs/guide.txt): read this first. The whole compact language in one plain text file, with programs the compiler has checked. Also [as a page]({BASE}/docs/guide/).
- [The short form]({BASE}/docs/short.txt): one page on an experimental form that reads like Python without commas and types. Tested, not proven.

## Start here

- [BAIFAI]({BASE}/) introduces the language, compiler and worked examples.
- [Documentation]({BASE}/docs/) links to the language and toolchain references.
- [MCP connection guide]({BASE}/agents/#connect-with-mcp) for read-only search and fetch over Streamable HTTP.
- [MCP service description]({BASE}/agents/mcp.json) lists the endpoint and public tools.
- [Section catalog]({BASE}/agents/catalog.json) contains titles, citation URLs, stable IDs and text.
- [Full documentation]({BASE}/llms-full.txt) includes the public documentation in one text file.
- [Agent guide]({BASE}/agents/): inspect typed holes, guard a patch and verify results.
- [Compact discovery index]({BASE}/docs/discovery.json) exposes the core vocabulary. For a starter example that compiles, use baifai schema --guide int: in 2.2.0 the guide first prints a line that build-total refuses.
- [Language manifest]({BASE}/docs/language.json): output of baifai schema, verbatim. For strict checks use build-total or check --strict-total.
- [Published compiler source]({SOURCE}): revision {REV}.
- [Language paper]({PAPER})
- [Benchmark results]({BASE}/benchmarks/{max(STUDIES.glob("20??-??-??.json")).name}): dated raw data and scope.
- [Evolution reports]({BASE}/reports/index.json) track compiler size, visible token costs and independent checks.
- [All measurement snapshots]({BASE}/benchmarks/index.json): dates, revisions and dataset paths.
- [Projects]({BASE}/projects/): Adamant OS 1.2 (experimental), Beacon, a private game project (10 modules in the prefix form), Skyreef (WebGL 2 voxel game), the self-hosting compiler, embedded Pi 3B kernel and 3D ray tracer.
- [Adamant]({BASE}/adamant/): dedicated project page for Adamant OS 1.2 (experimental, not for production) — zero-shell bare-metal ARM64 cloud OS on AWS Graviton, Let's Encrypt TLS 1.3 Beacon, binary ACP and a 25-tool MCP portal with open zero-token public knowledge endpoint ([open MCP]({ADAMANT_LIVE}/mcp), [source repository]({ADAMANT})).
- [BAIFAI Operating System]({BASE}/os/): overview connecting the Raspberry Pi 3B cooperative kernel and Adamant OS.
- [BAIFAI OS]({BASE}/story/#baifai-os) includes Pi 3B emulation results, token counts and [release source]({GIT}/tree/{OS_REV}/os).
- [Pass checks and ARM64 evidence]({BASE}/docs/verification/#compiler-pass-checks) at [revision {CHECKS_REV[:7]}]({CHECKS}).
- [BAIFAI and Rattle proof costs]({BASE}/benchmarks/verified.json) use the shared Lean specification. Official Rattle verification was unavailable.

## Documentation

"""+ "".join(f"- [{t}]({BASE}/{p}/): {d}\n" for p,(t,d) in PAGES.items() if p not in ("docs","agents"))+"\n## JSON schemas\n\n"+"".join(f"- [{p.name}]({BASE}/schemas/{p.name})\n" for p in sorted((OUT/"schemas").iterdir()))+"\n## Compact examples\n\n"+"".join(f"- [{k}.bfc]({BASE}/examples/{k}.bfc): {v[0]}\n" for k,v in SAMPLES.items()))
    if prover:
        include_prover(prover)
    publish(OUT, BASE, GIT, PAPER)
    count = sum(len(json.loads((OUT/name).read_text())) for name in ("search.json", "search-guide.json"))
    print(f"Built {len(list(OUT.rglob('index.html')))} pages and {count} search entries in {OUT}")

if __name__=="__main__":
    build()
