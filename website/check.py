#!/usr/bin/env python3
"""Run with an optional path to the CLI built at REV to test the examples too."""
import argparse
import json
import re
import hashlib
import os
import statistics
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from zipfile import ZipFile

from build import ADAMANT, ADAMANT_LIVE, BASE, BEACON, CHECKS_REV, CURRENT_REPORT, EMAIL, OS_REV, OUT, RELEASE, ROOT, SAMPLES, build, published
from discovery import Sections, section_text
from library import EFFECTS, TESTS
from measurements import ENC, LANGS, STUDIES, archive
from benchmark_replay import NAME as REPLAY_NAME, load as load_replay
from studies import guest
from reports import EVOLUTION, kib, public_snapshot


class Document(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.links = []
        self.ids = set()
        self.titles = 0
        self.icons = []
        self.preview = []
        self.feed(path.read_text())
        assert self.titles == 1, path
        assert self.icons == [
            ("icon", "/favicon.ico", "16x16 32x32 48x48"),
            ("icon", "/favicon-192.png", "192x192"),
            ("icon", "/favicon.svg", "any"),
            ("apple-touch-icon", "/apple-touch-icon.png", "180x180"),
            ("mask-icon", "/safari-pinned-tab.svg", None),
        ], path
        # A shared link shows no picture without these. Previews need absolute URLs.
        preview = dict(self.preview)
        assert len(preview) == len(self.preview), path
        assert preview["og:image"] == preview["twitter:image"] == BASE+"/og-card.png", path
        assert (preview["og:image:width"], preview["og:image:height"]) == ("1200","630"), path
        assert preview["twitter:card"] == "summary_large_image", path
        assert all(preview[k] for k in ("og:title","og:description","og:url","og:image:alt")), path

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        key = attrs.get("property") or attrs.get("name") or ""
        if tag == "meta" and key.startswith(("og:","twitter:")):
            self.preview.append((key,attrs["content"]))
        if tag == "link" and "icon" in attrs.get("rel", ""):
            self.icons.append((attrs["rel"],attrs["href"],attrs.get("sizes")))
        if tag == "h1":
            self.titles += 1
        if "id" in attrs:
            assert attrs["id"] not in self.ids, attrs
            self.ids.add(attrs["id"])
        for k in ("href", "src"):
            if k in attrs:
                self.links.append(attrs[k])


# What one Adamant machine holds: COW_INODE_MAX and COW_ARENA_CAP in tools/default_fs.py of tommac/adamant. Each file
# takes a multiple of 8 bytes. The site also grows on the running machine between two images: by 4 files and 158,005 bytes in
# one afternoon of 24 December 2026. So a site has to leave some free.
MACHINE_FILES, MACHINE_BYTES, FREE_FILES, FREE_BYTES = 128, 0x5E0000, 10, 512*1024
# The Prover pages come from another repository and are absent without --prover, as on GitHub. Count them anyway.
PROVER_FILES, PROVER_BYTES = 13, 1_800_000


def check_size(companion):
    sizes = [(p.stat().st_size+7) & ~7 for p in OUT.rglob("*") if p.is_file()]
    files, total = len(sizes), sum(sizes)
    if not companion:
        files, total = files+PROVER_FILES, total+PROVER_BYTES
    assert files <= MACHINE_FILES-FREE_FILES, f"{files} files, the machine holds {MACHINE_FILES} and needs {FREE_FILES} free"
    assert total <= MACHINE_BYTES-FREE_BYTES, f"{total} bytes, the machine holds {MACHINE_BYTES} and needs {FREE_BYTES} free"
    print(f"Checked the size: {files} files and {total:,} bytes of the {MACHINE_FILES} and {MACHINE_BYTES:,} that the machine holds.")


def check_library():
    if not (OUT/"library").exists():
        return
    data = json.loads((OUT/"library/library.json").read_text())
    programs = {p["name"]: p for p in data["programs"]}
    shown, said, largest = {}, {}, 0
    for page in (OUT/"library").rglob("index.html"):
        html = page.read_text()
        # Adamant takes a request in 128 KiB, so one shelf of the live site can be replaced on its own.
        largest = max(largest, len(html.encode()))
        assert len(html.encode()) <= 128 << 10, page
        for article in re.findall(r'<article class="program" id="[^"]+">.*?</article>', html, re.S):
            name, tier, source = re.fullmatch(
                r'<article class="program" id="[^"]+"><h2>([^<]+)</h2>.*?<strong>([^<]+)</strong>.*?<code>(.*?)</code></pre>.*',
                article, re.S).groups()
            assert name not in shown, name
            shown[name] = (tier, unescape(source))
            said[name] = unescape(re.sub(r"<[^>]+>", "", article))
    assert len(programs) == len(data["programs"]) == data["counts"]["verified"] == len(shown) > 0
    for name, p in programs.items():
        assert shown[name] == ({"proven": "Proven total", "tested": "Tested"}[p["tier"]], p["source"].rstrip()), name
        # The page leaves out only what is said once already: each program still shows its description and path,
        # and its tests and effects where they differ from what the shelf says most programs have.
        assert p["description"] in said[name] and p["path"] in said[name], name
        tests, effects = len(p["tests"]), tuple(p["effects"])
        assert tests == TESTS or f"{tests} test" in said[name], name
        assert effects == EFFECTS or "effects: " + (", ".join(effects) or "none") in said[name], name
    print(f"Checked that all {len(shown):,} library programs are on one page each, with the same source, label, description, "
          f"tests and effects as in library.json, and no page over {largest:,} bytes.")


def check_studies():
    folder = OUT/"benchmarks"
    assert json.loads((folder/"index.json").read_text()) == archive()
    replay = load_replay(STUDIES)
    assert replay["version"] == "2.3.2"
    page = (folder/"index.html").read_text()
    for value in ("BAIFAI 2.3.2 · release replay", "Historical five-language study", REPLAY_NAME, "56/56"):
        assert value in page
    assert all(lang in page for lang in LANGS)
    assert 'December 21, 2026' in page and 'January 1, 2027' in page
    with ZipFile(folder/"replay.zip") as replay:
        assert replay.testzip() is None
        assert replay.read("LICENSE") == (STUDIES.parents[1]/"LICENSE").read_bytes()
        for name in ("reading.txt","responses.json","measure.py","guest.py","README.md"):
            assert replay.read(name) == (STUDIES/name).read_bytes()
    for item in archive():
        study = json.loads((OUT/item["data"].lstrip("/")).read_text())
        assert study["revision"] == item["revision"]
        assert set(study["reading"]) == set(study["runtime"]) == set(LANGS)
        assert set(study["guest_builds"]) == {"original","edited","reading"}
        assert all(b["cross_checked"] for b in study["guest_builds"].values())
        for lang in LANGS:
            row = study["reading"][lang]
            reply = json.loads(study["responses"][lang])
            expected = study["expected"]
            assert len(reply) == len(expected)
            assert row["correct"] == sum(a == b for a,b in zip(reply,expected))
            prompt = study["reading_task"].format(language=lang,source=row["source"])
            assert hashlib.sha256(prompt.encode()).hexdigest() == row["prompt_sha256"]
            assert row["source_bytes"] == len(row["source"].encode())
            assert row["lines"] == len(row["source"].splitlines())
            wr = study["writing"]["answers"]["baifai-brief" if lang=="BAIFAI" else lang.lower()]
            assert hashlib.sha256(row["source"].encode()).hexdigest() == wr["answer_sha256"]
            for enc in ENC:
                assert row[enc]["total"] == row[enc]["prompt"] + row[enc]["reply"]
                assert row[enc]["source"] == wr[enc]["output"]
                assert wr[enc]["retained_total"] == sum(wr[enc][k] for k in
                                                        ("input","output","edit_input","edit_output"))
            rt = study["runtime"][lang]
            for samples,median in (("samples_ns","median_ns"),("peak_rss_bytes","median_rss_bytes")):
                assert len(rt[samples]) == study["rounds"]
                assert rt[median] == statistics.median(rt[samples])
    print("Checked dated studies, prompts, source and answer hashes, scores, totals, medians and replay bundle.")


def check_proof_results():
    data = (OUT/"benchmarks/verified.json").read_text()
    assert data == published("bench/verified/results.json", CHECKS_REV)
    pilot = json.loads(data)
    assert pilot["meter"] == "visible_text"
    assert pilot["rattle_bazel"] == "not run"
    assert pilot["official_rattle_tokens_per_verified_task"] is None
    assert set(pilot["proof_attempts"]) == {"byte-extrema", "byte-median"}
    for task in pilot["proof_attempts"].values():
        assert task == {"baifai": [False, True], "rattle": [True]}
    page = (OUT/"benchmarks/index.html").read_text()
    for lang in ("baifai", "rattle"):
        ratios = []
        for enc in ENC:
            score = pilot["scores"][enc][lang]
            total = score["input_tokens"] + score["output_tokens"]
            assert total == score["total_tokens"] == sum(score["tokens_by_phase"].values())
            verified = score["verification"]["verified_tasks"]
            assert verified == len(pilot["proof_attempts"])
            assert score["verification"]["tokens_per_verified_task"] == total / verified
            ratios.append(format(total / verified, ",g"))
        assert f'data-enc="{"|".join(ratios)}"' in page
    builds = json.loads(published("verification/results.json", CHECKS_REV))
    assert len(builds) == 7 and sum(b["lean_regions"] for b in builds) == 270
    assert sum(b["replay_rows"] for b in builds) == 152252152
    native = json.loads(published("native/results.json", CHECKS_REV))
    assert native["hardware"]["transitions"] == 256
    assert native["hardware"]["text_sha256"] == native["images"]["pi3"]["text_sha256"]
    for key, expected in [("pi3", (6, 476, 400)), ("os", (32, 2670, 1136))]:
        image = native["images"][key]
        assert (image["proof"]["functions"], image["words"], image["max_stack_bytes"]) == expected
    print("Checked proof scope, compiler and ARM64 counts, proof repairs and both token ratios.")


def check_os_release():
    link = "/story/#baifai-os"
    for name in ("index.html", "benchmarks/index.html", "llms.txt"):
        assert link in (OUT/name).read_text(), name
    search = json.loads((OUT/"search.json").read_text())
    assert sum(row[:2] == ["BAIFAI OS", link] for row in search) == 1
    story = (OUT/"story/index.html").read_text().split('<h2 id="baifai-os">')[1].split("<h2")[0]
    assert "https://github.com/tommac/baifai/releases/tag/os-pi3-2026-12-21" in story
    assert "ARM64 emulator" in story and "Physical Raspberry Pi startup remains unverified" in story
    trial = json.loads(published("bench/os/results.json", OS_REV))
    follow = json.loads(published("bench/os/signature-results.json", OS_REV))
    assert sum(trial["cases"].values()) == 896
    for label in ("BAIFAI", "BAIFAI with shorter signatures", "Python", "C", "Go", "Rust"):
        values = []
        for model in ("gpt-6.2-astra", "gpt-6.2-sol"):
            row = follow["models"][model] if "shorter" in label else trial["models"][model][label.lower()]
            assert row["outcome"] == "passed" and row["repairs"] == 0
            assert row["primitives"] == dict.fromkeys(trial["cases"], True)
            values.append(row["o200k_base"]["visible_total"])
        assert f"<td>{label}</td> <td>{values[0]}</td> <td>{values[1]}</td>" in " ".join(story.split())
    print("Checked the OS release links and both models’ visible token counts against all 12 submissions.")


def check_adamant_os():
    home = (OUT/"index.html").read_text()
    assert 'id="operating-system"' in home and 'href="/adamant/"' in home
    assert 'href="/adamant/#start-an-instance-on-aws"' in home
    assert ADAMANT in home and ADAMANT_LIVE in home
    assert "0 bytes of C, 0 bytes of Rust" in home
    adamant_page = (OUT/"adamant/index.html").read_text()
    assert '<div class="eyebrow">Experimental · BAIFAI Operating System</div>' in home
    for expected in (
        "<strong>Experimental.</strong> Adamant OS is research software",
        "<strong>Experimental on AWS.</strong>",
        ADAMANT,
        f"{ADAMANT}/releases/tag/v1.2.0",
        f"{ADAMANT}/blob/main/cloud/aws/marketplace/cloudformation.yaml",
        ADAMANT_LIVE,
        f"{ADAMANT_LIVE}/mcp",
        "/.well-known/adamant.json",
        'href="/webserver/"',
        "deploy_ec2.py --region us-east-1 launch",
        "adamant_about",
        "ADMNTACP",
        "25 typed tools",
        "ecdsa_secp256r1_sha256",
        "private_key_exported: false",
        "215 / 215",
        "267",
        "41,995",
        "Stop every machine that runs <code>v1.0.0</code>, and do not expose <code>v1.0.1</code>",
        f"{ADAMANT}/blob/main/docs/NAMES_AND_CREDENTIALS.md",
        "Unicorn ARM64",
        "Physical AWS EC2 Graviton silicon",
        "tested assembly outside the Lean theorem scope",
        "Physical Raspberry Pi 3B board startup",
        "not affiliated with or endorsed by the Plan 9 Foundation",
    ):
        assert expected in adamant_page, expected
    os_page = (OUT/"os/index.html").read_text()
    for expected in (
        "<strong>Experimental.</strong> Adamant OS is research software",
        'href="/adamant/"',
        'href="/webserver/"',
        'href="/story/#baifai-os"',
        ADAMANT,
        ADAMANT_LIVE,
        "215",
        "267",
        "Unicorn ARM64 software emulation",
        "Physical AWS Graviton hardware",
        "tested assembly outside the Lean theorem scope",
    ):
        assert expected in os_page, expected
    story = (OUT/"story/index.html").read_text()
    assert 'id="adamant-os"' in story and 'href="/adamant/"' in story and ADAMANT_LIVE in story
    llms = (OUT/"llms.txt").read_text()
    assert f"{BASE}/adamant/" in llms and f"{BASE}/os/" in llms
    projects = (OUT/"projects/index.html").read_text()
    for text in (home, adamant_page, os_page, story, projects, llms):
        assert "zero-key-export" not in text and "proof-carrying" not in text
    catalog_ids = {d["id"] for d in json.loads((OUT/"agents/catalog.json").read_text())}
    assert {
        "/#os-title",
        "/adamant/",
        "/adamant/#an-operating-system-with-no-shell",
        "/adamant/#dual-machine-native-control-planes",
        "/adamant/#binary-agent-capsule-protocol-acp",
        "/adamant/#synthetic-namespace-mcp-portal",
        "/adamant/#ideas-adapted-from-plan-9-and-9front",
        "/adamant/#native-tls-13-and-lets-encrypt",
        "/adamant/#bare-metal-aws-graviton-boot-and-4-level-wx-mmu",
        "/adamant/#verification-scope-lean-4-proofs-emulation-and-graviton-silicon",
        "/adamant/#query-the-open-public-adamant-mcp-no-token-required",
        "/adamant/#start-an-instance-on-aws",
        "/adamant/#how-adamant-shaped-baifai",
        "/os/",
        "/os/#two-operating-system-milestones",
        "/os/#why-an-operating-system-has-no-shell",
        "/os/#what-the-proofs-and-checks-cover",
    } <= catalog_ids
    print("Checked dedicated /adamant/ project page, homepage band, /os/ overview, proof/hardware scopes and catalog IDs.")


def check_projects_and_toolchain():
    home = (OUT/"index.html").read_text()
    assert 'href="/projects/"' in home
    projects_page = (OUT/"projects/index.html").read_text()
    for expected in (
        'href="/adamant/"',
        'href="/webserver/"',
        "66,393",
        "127 / 127",
        "b43d5c492b510f070951b316d0d6f05fa0e70d4e80bd5aa74b9762dcdd9179b6",
        "URGENT_LANGUAGE_PROPOSALS.md",
        "games/skyreef",
        "4,081",
        "5,760",
        "18,273",
        "compiler/compiler.bf2.json",
        "examples/raytracer.wire.json",
    ):
        assert expected in projects_page, expected
    protocol_page = (OUT/"docs/protocol/index.html").read_text()
    for expected in ("!bf2p", "bindgen", "app-build", "--ai-brief", "schema"):
        assert expected in protocol_page, expected
    story = (OUT/"story/index.html").read_text()
    assert 'id="skyreef-and-beacon"' in story and 'id="prefix-form-in-a-game"' in story
    assert 'href="/projects/"' in story and 'href="/projects/#skyreef"' in story
    llms = (OUT/"llms.txt").read_text()
    assert f"{BASE}/projects/" in llms
    catalog_ids = {d["id"] for d in json.loads((OUT/"agents/catalog.json").read_text())}
    assert {
        "/projects/",
        "/projects/#cloud-os-and-web-infrastructure",
        "/projects/#private-game-project",
        "/projects/#skyreef",
        "/projects/#compiler-kernels-and-ray-tracer",
        "/story/#skyreef-and-beacon",
        "/story/#prefix-form-in-a-game",
    } <= catalog_ids
    print("Checked /projects/ showcase, toolchain protocol docs, story entries and project catalog IDs.")


def check_reports(companion):
    root = OUT/"reports"
    index = json.loads((root/"index.json").read_text())
    assert index["targets"] == json.loads((EVOLUTION/"targets.json").read_text())
    files = sorted((EVOLUTION/"reports").glob("*.json"), key=lambda p: p.stem, reverse=True)
    snapshots = index["snapshots"]
    assert len(files) == len(snapshots) > 0
    page = (root/"index.html").read_text()
    for file, row in zip(files, snapshots):
        assert row["date"] == file.stem[:10] and row["data"] == "/reports/" + file.name
        report = json.loads((root/file.name).read_text())
        assert report == public_snapshot(file, published)
        assert row["revision"] == report["revision"] and row["data"] in page
    latest = json.loads((root/files[0].name).read_text())
    metrics = latest["metrics"]
    home = (OUT/"index.html").read_text()
    assert '/reports/#changes' in home and '/reports/#changes' in (OUT/"benchmarks/index.html").read_text()
    assert 'id="changes"' in page
    comparison = index["comparison"]
    if len(files) == 1:
        assert comparison is None
    else:
        assert comparison["previous"] == snapshots[1] and comparison["current"] == snapshots[0]
        assert comparison["meter"] == "visible_text" and comparison["tokenizer"] == "o200k_base"
        previous = json.loads((root/files[1].name).read_text())
        def values(report):
            return {**report["metrics"], "first_cost": report["cold"]["tokens_per_success"],
                    **report["dictionary"]}
        assert set(comparison["changes"]) == {"compiler_bytes", "discovery", "manifest", "guide",
                                              "first_cost", "os", "shared", "standalone"}
        for key, row in comparison["changes"].items():
            assert row["current"] == values(latest)[key]
            if row["delta"] is None:
                assert row["previous"] is None and row["status"] == "unpaired"
            else:
                assert row["previous"] == values(previous)[key]
                assert row["delta"] == row["current"] - row["previous"]
                assert row["status"] == ("improved" if row["delta"] < 0 else
                                         "regressed" if row["delta"] > 0 else "unchanged")
            assert f'<td class="{row["status"]}">' in page
    assert kib(metrics["compiler_bytes"]) in home and '/reports/' in home
    assert snapshots[0]["data"] in page and '/reports/index.json' in (OUT/"llms.txt").read_text()
    for key in ("manifest", "discovery", "onboarding", "guide", "os"):
        assert f'>{metrics[key]:,} tokens</td>' in page, key
    assert f'{metrics["compiler_bytes"]:,} bytes' in page
    assert ("Checks passed." in page) == latest["gate"]["eligible"]
    assert ("No trials recorded yet." in page) == (latest["cold"]["trials"] == 0)
    if companion:
        assert '/reports/' in (OUT/"prover/index.html").read_text()
        assert '/prover/reader/' in page and '/prover/' in home
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/files[0].name
        for section, key, bad in (("gate", "manifest_sha256", "invalid"),
                                  ("metrics", "os", 0), ("metrics", "onboarding", 0),
                                  ("cold", "successes", latest["cold"]["trials"] + 1)):
            changed = json.loads(files[0].read_text())
            changed[section][key] = bad
            path.write_text(json.dumps(changed))
            try:
                public_snapshot(path, published)
            except ValueError:
                continue
            raise AssertionError(f"Accepted altered {section}.{key}")
    print("Checked dated evolution targets, compiler and trial reports, navigation and drift rejection.")


def check_icons():
    def png(data,width,height=None):
        assert data.startswith(b"\x89PNG\r\n\x1a\n")
        assert struct.unpack_from(">II",data,16) == (width,height or width)

    touch = (OUT/"apple-touch-icon.png").read_bytes()
    png(touch,180)
    assert touch[25] == 2 and b"tRNS" not in touch
    png((OUT/"favicon-192.png").read_bytes(),192)
    card = (OUT/"og-card.png").read_bytes()
    png(card,1200,630)
    # Adamant receives a request in 128 KiB, and a preview should load quickly.
    assert len(card) <= 100_000
    ico = (OUT/"favicon.ico").read_bytes()
    assert struct.unpack_from("<HHH",ico) == (0,1,3)
    for index,size in enumerate((16,32,48)):
        width,height,planes,bits,length,offset = struct.unpack_from("<BBxxHHII",ico,6+16*index)
        assert (width,height,planes,bits) == (size,size,1,32)
        assert offset + length <= len(ico)
        png(ico[offset:offset+length],size)
    print("Checked favicon sizes, ICO frames, opaque touch icon and link preview picture.")


def check_published_setup():
    """Keep the release installer independent from the public practice kit."""
    start = (OUT/"start/index.html").read_text()
    release_sums = "37e43427b4f16fbda5704444a8d247ba518211e095eb376ea199226b7890022a"
    assert re.fullmatch(r"[a-f0-9]{64}", release_sums), "Missing published SHA256SUMS digest"
    assert RELEASE == "v2.4.0", "Installer must follow the published release tag"
    assert (OUT/"docs/guide.txt").read_text() == published("docs/GUIDE.md", RELEASE)
    for item in ("releases/download/v2.4.0", "Apple silicon", "x86-64 Linux",
                 release_sums + "  sums"):
        assert item in start, item
    assert "releases/download/v2.2.0" not in start
    assert "releases/download/v2.3.0" not in start
    assert "releases/download/v2.3.1" not in start
    assert "releases/download/v2.3.2" not in start
    assert "releases/download/v2.3.3" not in start
    assert re.findall(r"releases/download/(v[0-9.]+)", start) == [RELEASE]
    protocol = (OUT/"docs/protocol/index.html").read_text()
    for item in ("require_artifact", "E_STALE", "result.success", "program_id", "baifai part",
                 "Never queue work across a replacement", "Start over on a failed load",
                 "v2.4.0/docs/AGENT_PROTOCOL.md#repeated-execution"):
        assert item in protocol, item
    evidence = (OUT/"docs/verification/index.html").read_text()
    assert "162 of 181" in evidence and "29 stronger requirements still open" in evidence
    assert "v2.4.0/verification/guarded-result-review.md" in evidence
    assert "182 external result equations" in evidence and "two built-in postconditions" in evidence
    assert "Recheck 2.3.0 results" in start and "E_POLICY_MISMATCH" in start
    assert "2.4.0 download" in (OUT/"docs/short.txt").read_text()
    assert "2.4.0 download" in (OUT/"llms.txt").read_text()
    assert "2.4.0 compiler module" in (OUT/"agents/index.html").read_text()
    assert "Its checker rejects 2.3.0" in (OUT/"challenge/index.html").read_text()
    assert "baifai check shop.b --json" in (OUT/"docs/short.txt").read_text()
    assert "2.2.0 checkout" not in (OUT/"llms.txt").read_text()
    assert "2.2.0 short form requires" not in (OUT/"agents/catalog.json").read_text()


def check_challenge(pages, by_id):
    route = "/challenge/"
    path = OUT/"challenge/index.html"
    assert path in pages, "missing challenge page"
    doc = pages[path]
    for section in ("one-command-setup", "benchmark-your-agent", "fine-tune-a-model",
                    "leaderboard", "independently-trained-models", "submit-a-result"):
        assert section in doc.ids and route+"#"+section in by_id, section
    assert route in by_id and "BAIFAI Coding Challenge" in by_id[route]
    for source in ("index.html", "agents/index.html", "docs/index.html"):
        assert any(url in (route, BASE+route) for url in pages[OUT/source].links), source
    for source in ("llms.txt", "llms-full.txt"):
        assert BASE+route in (OUT/source).read_text(), source
    assert BASE+route in {el.text for el in ET.parse(OUT/"sitemap.xml").iterfind(".//{*}loc")}
    assert any(row[1] == route for row in json.loads((OUT/"search.json").read_text()))
    # Reviewing these pins is part of replacing a practice release.
    revision = "021a5fb3bd29fa3c3caf4f52081e21e20f48d1d2"
    dataset = "https://huggingface.co/datasets/Baifai/baifai-code-library"
    files = dataset+"/resolve/"+revision+"/"
    assert {dataset, files+"BAIFAI-LoRA.ipynb?download=true", files+"BAIFAI-Challenge-Kit.zip?download=true",
            "https://github.com/tommac/baifai/issues/new?template=agent-trial.yml"} <= set(doc.links)
    content = unescape(path.read_text())
    for item in (files+"BAIFAI-Challenge-Kit.zip -o kit.zip", "releases/download/v2.2.0",
                 "4f2289ef4d3b70204b11b46f0b3c59350073b6c733a032e260f9c9c60def0be8  sums",
                 "03e49801cfcd4d4a37f915fcc9d87a27bb9ea7f2a6551ffa2f6073e9910ab26b  kit.zip",
                 "f703ab59306b376bb2ac77df6dd0e02f6f19fbdc", "python3 -I check.py reference",
                 "Practice runs are unranked", "An independent rerun is required"):
        assert item in content, item
    print("Checked challenge discovery, release pins, practice boundaries and submission links.")


def check_discovery(pages):
    # Match the loader in baifaiWbServer/direct/catalog.go, including byte limits.
    raw = (OUT/"agents/catalog.json").read_bytes()
    assert len(raw) <= 4 << 20
    catalog = json.loads(raw)
    assert 1 <= len(catalog) <= 4096
    service = json.loads((OUT/"agents/mcp.json").read_text())
    assert service["url"] == BASE+"/mcp" and service["transport"] == "streamable-http"
    assert service["resources"] == ["resources/list","resources/read"]
    assert service["tools"] == ["search","fetch"] and service["readOnly"] is True
    assert service["catalog"] == BASE+"/agents/catalog.json"
    ids = {d["id"] for d in catalog}
    assert len(ids) == len(catalog) and {"/","/agents/#connect-with-mcp","/agents/#inspect-a-typed-hole",
                                          "/agents/#why-baifai-and-how-it-evolves",
                                          "/story/#self-evolving-meta-infrastructure",
                                          "/examples/#hello","/docs/language/"} <= ids
    assert service["documentation"] == BASE+"/agents/#connect-with-mcp"
    by_id = {d["id"]: d["text"] for d in catalog}
    check_challenge(pages, by_id)
    check_published_setup()
    assert len(by_id["/"].encode()) >= 1500
    # The opcode count is that of the published manifest, which is the release's.
    opcodes = len(json.loads((OUT/"docs/language.json").read_text())["opcodes"])
    for phrase in (f"{opcodes}-opcode typed SSA binary graph", "baifai build-total",
                   "Tier-1 totality-proven BAIFAI policy capsules"):
        assert phrase in by_id["/"], phrase
    assert "Beacon" in by_id["/webserver/"] and BEACON in by_id["/webserver/"]
    assert not any("Powered by Beacon" in doc["text"] for doc in catalog)
    assert "/story/#compiler-and-arm64" in ids
    if "/prover/" in ids:
        assert {"/prover/#license", "/prover/#together"} <= ids
        reader = (OUT/"prover/reader/index.html").read_text()
        assert '<h1 id="title"></h1>' in reader and '<p id="summary"></p>' in reader
        assert "<noscript><p>"+by_id["/prover/reader/"]+"</p></noscript>" in reader
        trace = by_id["/prover/#trace"]
        assert "Rows 1–5 Start with 300" in trace and "%0=300 300 AND" in trace
    # An inline annotation must not join numbers or change highlighted code.
    sample = ('<main><details class="mobile-docs">Ignore</details>'
              '<code>300</code><span>300</span><a href="#item">Item</a>'
              '<pre><span>$</span>0\n\n\n  x &lt; y\n</pre></main>')
    pieces = Sections(sample, "/docs/", BASE).sections[0][1]
    result = section_text(pieces)
    assert "Ignore" not in result and "300 300" in result
    assert BASE+"/docs/#item" in result and "```\n$0\n\n\n  x < y\n```" in result
    for name in SAMPLES:
        src = (OUT/"examples"/(name+".bfc")).read_text()
        assert "```\n"+src+"```" in by_id["/examples/#"+name]
    full = (OUT/"llms-full.txt").read_text()
    for entry in catalog:
        uri = urlsplit(entry["id"])
        assert re.fullmatch(r"/([a-z0-9_-]+/)*(#[a-zA-Z0-9_-]+)?", entry["id"]), entry["id"]
        assert len(entry["id"].encode()) <= 512 and len(entry["title"].encode()) <= 512
        assert len(entry["text"].encode()) <= 64 << 10
        assert entry["url"] == BASE + entry["id"] and entry["title"].strip()
        assert not (uri.netloc or uri.query or uri.scheme) and uri.path.endswith("/")
        page = pages[OUT/uri.path.lstrip("/")/"index.html"]
        assert not uri.fragment or uri.fragment in page.ids
        if uri.fragment and uri.path.startswith("/docs/"):
            assert entry["url"] in by_id[uri.path]
        assert entry["text"].strip() and entry["text"] in full and entry["url"] in full
    short = (OUT/"llms.txt").read_text()
    links = set(re.findall(r"\]\((https://[^)\s]+)\)", short))
    paths = {urlsplit(key).path for key in ids} | {"/agents/catalog.json", "/agents/mcp.json", "/llms-full.txt"}
    for path in paths:
        assert BASE+path in links, path
    assert service["documentation"] in links
    robots = RobotFileParser()
    robots.parse((OUT/"robots.txt").read_text().splitlines())
    assert robots.site_maps() == [BASE+"/sitemap.xml"]
    # Its comments are not links, so the link check above does not see a page they name.
    for path in re.findall(r"\s/([\w/-]+)/(?=\s)", (OUT/"robots.txt").read_text()):
        assert (OUT/path/"index.html").is_file(), ("robots.txt", path)
    for bot in ("OAI-SearchBot", "ChatGPT-User", "Googlebot", "bingbot", "Claude-SearchBot", "PerplexityBot"):
        assert not robots.can_fetch(bot, service["url"]), bot
        for path in paths | {"/llms.txt", "/sitemap.xml"}:
            assert robots.can_fetch(bot, BASE+path), (bot, path)
    for file in pages:
        html = file.read_text()
        assert html.count('href="/assets/beacon.css"') == 1, file
        credit, = re.findall(r'<div class="beacon-credit">(.*?)</div></footer>', html, re.S)
        assert credit.count(f'<a href="{BEACON}"') == 1, file
        assert "Powered by <strong>Beacon</strong>" in credit
        assert "(a web server written in BAIFAI)" in credit
        # The Reader has its own layout, without the footer menu.
        assert file == OUT/"prover/reader/index.html" or f'<a href="mailto:{EMAIL}">Contact</a>' in html, file
        if file == OUT/"404.html":
            assert "noindex" in html and "application/ld+json" not in html
            continue
        path = "/"+str(file.relative_to(OUT)).removesuffix("index.html")
        assert path in ids
        assert not re.search(r'<meta\b[^>]*content="[^"]*noindex', html, re.I), path
        assert 'rel="service-desc" type="application/json" href="/agents/mcp.json"' in html
        data, = re.findall(r'<script type="application/ld\+json">(.*?)</script>',html)
        page, = (x for x in json.loads(data)["@graph"] if x["@type"] == "WebPage")
        assert page["url"] == BASE+path and page["description"] and page["name"]
        if path != "/":
            assert page["breadcrumb"]["itemListElement"][-1]["item"] == page["url"]
    print(f"Checked {len(pages)-1} canonical pages and {len(catalog)} public citation targets.")


def check():
    parser = argparse.ArgumentParser()
    parser.add_argument("exe",nargs="?",type=Path)
    parser.add_argument("--prover",type=Path,help="Path to the reviewed companion website/build.py")
    args = parser.parse_args()
    build(args.prover)
    check_icons()
    check_studies()
    check_proof_results()
    check_os_release()
    check_reports(args.prover)
    pages = {p:Document(p) for p in OUT.rglob("*.html")}
    check_discovery(pages)
    check_adamant_os()
    check_projects_and_toolchain()
    check_library()
    check_size(args.prover)
    for p in OUT.rglob("*.json"):
        json.loads(p.read_text())
    for p in [*OUT.rglob("*.svg"), OUT/"sitemap.xml"]:
        ET.parse(p)
    guide = json.loads((OUT/"search-guide.json").read_text())
    # The sequential Adamant uploader reserves space for headers in each 128 KiB request.
    for asset in ("docs/guide/index.html", "docs/guide.txt", "search-guide.json"):
        size = (OUT/asset).stat().st_size
        assert size < 129008, (asset, size, "too large for a guide update")
    assert len(guide) > 10 and all(row[1].startswith("/docs/guide/") for row in guide), "the site's search must find the language guide"
    pages[OUT/"index.html"].links.extend(row[1] for row in json.loads((OUT/"search.json").read_text())+guide)
    for p,doc in pages.items():
        for link in doc.links:
            if link == "mailto:"+EMAIL:
                continue
            u = urlsplit(link)
            if u.scheme == "https" and u.hostname != "baifai.dev":
                continue
            assert not u.scheme or u.scheme=="https", link
            dst = OUT/u.path.lstrip("/") if u.path else p
            if dst.is_dir():
                dst /= "index.html"
            assert dst.is_file() and OUT in dst.resolve().parents, (p,link)
            assert not u.fragment or u.fragment in pages[dst].ids, (p,link)
    print("Checked internal links, anchors, JSON, SVG, sitemap and search index.")
    if args.exe:
        exe = args.exe.resolve()
        # The examples need the compiler of the published revision. The pin in guest.py belongs to the
        # published study, which replays at an older revision, so that file stays as it is.
        guest.COMPILER = json.loads(CURRENT_REPORT.read_text())["guest_sha256"]
        lineage = json.loads((ROOT/"lineage/lineage.json").read_text())["versions"]
        assert guest.COMPILER in {v["binary_sha256"] for v in lineage}, guest.COMPILER
        os.environ["BAIFAI_COMPILER"] = str(exe.parents[1]/"baifai/rebuilt.bf")
        with tempfile.TemporaryDirectory() as tmp:
            def cli(*args):
                return subprocess.check_output([exe, *args], cwd=tmp)
            assert cli("--version").decode().strip() == "baifai " + RELEASE[1:]
            assert cli("schema", "--compact") == (OUT/"docs/discovery.json").read_bytes()
            assert cli("schema") == (OUT/"docs/language.json").read_bytes()
            for name,(_,output,_) in SAMPLES.items():
                src = OUT/"examples"/(name+".bfc")
                dst = Path(tmp)/(name+".bf")
                guest.compile_guest(exe, src, dst, prove=True)
                cli("check", dst, "--strict-total")
                result = json.loads(cli("run",dst,"--allow-io","--json"))
                assert result["success"] and result["tests"][0]["output"].strip()==output
                print(name,output)


if __name__ == "__main__":
    check()
