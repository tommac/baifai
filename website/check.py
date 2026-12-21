#!/usr/bin/env python3
"""Run with an optional path to the CLI built at REV to test the examples too."""
import argparse
import json
import hashlib
import statistics
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from build import CHECKS_REV, OS_REV, OUT, SAMPLES, build, published
from measurements import ENC, LANGS, STUDIES, archive
from studies.guest import compile_guest
from reports import EVOLUTION, kib, public_snapshot


class Document(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.links = []
        self.ids = set()
        self.titles = 0
        self.icons = []
        self.feed(path.read_text())
        assert self.titles == 1, path
        assert self.icons == [
            ("icon", "/favicon.ico", "16x16 32x32 48x48"),
            ("icon", "/favicon-192.png", "192x192"),
            ("icon", "/favicon.svg", "any"),
            ("apple-touch-icon", "/apple-touch-icon.png", "180x180"),
            ("mask-icon", "/safari-pinned-tab.svg", None),
        ], path

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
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


def check_studies():
    folder = OUT/"benchmarks"
    assert json.loads((folder/"index.json").read_text()) == archive()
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
    def png(data,size):
        assert data.startswith(b"\x89PNG\r\n\x1a\n")
        assert struct.unpack_from(">II",data,16) == (size,size)

    touch = (OUT/"apple-touch-icon.png").read_bytes()
    png(touch,180)
    assert touch[25] == 2 and b"tRNS" not in touch
    png((OUT/"favicon-192.png").read_bytes(),192)
    ico = (OUT/"favicon.ico").read_bytes()
    assert struct.unpack_from("<HHH",ico) == (0,1,3)
    for index,size in enumerate((16,32,48)):
        width,height,planes,bits,length,offset = struct.unpack_from("<BBxxHHII",ico,6+16*index)
        assert (width,height,planes,bits) == (size,size,1,32)
        assert offset + length <= len(ico)
        png(ico[offset:offset+length],size)
    print("Checked favicon sizes, ICO frames and opaque touch icon.")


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
    for p in OUT.rglob("*.json"):
        json.loads(p.read_text())
    for p in [*OUT.rglob("*.svg"), OUT/"sitemap.xml"]:
        ET.parse(p)
    pages[OUT/"index.html"].links.extend(row[1] for row in json.loads((OUT/"search.json").read_text()))
    for p,doc in pages.items():
        for link in doc.links:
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
        with tempfile.TemporaryDirectory() as tmp:
            def cli(*args):
                return subprocess.check_output([exe, *args], cwd=tmp)
            assert cli("schema", "--compact") == (OUT/"docs/discovery.json").read_bytes()
            assert cli("schema") == (OUT/"docs/language.json").read_bytes()
            for name,(_,output,_) in SAMPLES.items():
                src = OUT/"examples"/(name+".bfc")
                dst = Path(tmp)/(name+".bf")
                compile_guest(exe, src, dst, prove=True)
                cli("check", dst, "--strict-total")
                result = json.loads(cli("run",dst,"--allow-io","--json"))
                assert result["success"] and result["tests"][0]["output"].strip()==output
                print(name,output)


if __name__ == "__main__":
    check()
