"""Render a separate, single-arm benchmark replay without altering the historical cohort."""
from html import escape
import json
from statistics import median

NAME = "replay-2027-01-01-v2.3.2.json"


def load(studies):
    d = json.loads((studies / NAME).read_text())
    if d["arm"] != "BAIFAI" or d["version"] != "2.3.2" or d["date"] != "2027-01-01":
        raise ValueError("unexpected benchmark replay provenance")
    if d["reading"]["correct"] != 12 or not d["writing"]["original_and_edit_passed"]:
        raise ValueError("arithmetic replay failed")
    for name, r in d["runtime"].items():
        assert len(r["batches"]) == 4
        for b in r["batches"]:
            assert len(b["samples"]) == (15 if name == "reading" else 5)
            assert b["median_ns"] == median(s[0] for s in b["samples"])
            assert b["median_rss_bytes"] == median(s[1] for s in b["samples"])
        for k in ("median_ns", "median_rss_bytes"):
            assert r[k] == median(b[k] for b in r["batches"])
    for row in d["proofs"].values():
        assert row["attempts"] == [False, True] and row["passed"]
    assert d["large_replay"]["summary"] == {
        "v1-change": {"total": 56, "historically_passed": 42, "passed": 56},
        "v1-write": {"total": 32, "historically_passed": 32, "passed": 32}}
    for group in ("v1-change", "v1-write"):
        rows = d["large_replay"]["rows"][group]
        s = d["large_replay"]["summary"][group]
        assert len(rows) == s["total"] and len({r[0] for r in rows}) == s["total"]
        assert sum(r[1] for r in rows) == s["historically_passed"]
        assert sum(r[2] for r in rows) == s["passed"]
    return d


def render(studies, table):
    d = load(studies)
    runtime = []
    for name, label in (("reading", "Arithmetic"), ("astra", "Systems · Astra"), ("sol", "Systems · Sol")):
        r = d["runtime"][name]
        a = r["archived"]
        runtime.append([label, a["date"], f'{a["median_ns"]/1e6:.2f}', f'{r["median_ns"]/1e6:.2f}',
                        f'{a["median_rss_bytes"]/2**20:.2f}', f'{r["median_rss_bytes"]/2**20:.2f}'])
    paired = []
    for workload, label in (("arithmetic", "Arithmetic"), ("astra", "Systems · Astra"), ("sol", "Systems · Sol")):
        row = d["paired_diagnostic"]["results"][workload]
        paired.append([label, *[f'{row[v]["median_ns"]/1e6:.2f} ms / {row[v]["median_rss_bytes"]/2**20:.2f} MiB' for v in ("2.0 host", "2.3.1 guest", "2.3.2 guest")]])
    revision = escape(d["revision"])
    return f'''<h2 id="release-replay">BAIFAI 2.3.2 · release replay</h2>
<div class="stamp"><time datetime="{d['date']}">January 1, 2027</time> · <a href="https://github.com/tommac/baifai/commit/{revision}">Revision {revision[:7]}</a> · BAIFAI only</div>
<p>Exact release 2.3.2; saved submissions only. Python, Rust, Go, C and Rattle retain their original dated results. No new model calls.</p>
{table(["Workload", "Archived", "2.3.2 replay"], [["Arithmetic outputs", "12/12", "12/12"], ["Original arithmetic checks", "878/878", "878/878"], ["Edited arithmetic checks", "878/878", "878/878"], ["Systems checks", "1,792/1,792", "1,792/1,792"], ["Shared Lean byte-selector tasks", "2/2", "2/2"], ["Saved larger edits", "42/56", "56/56"], ["Saved new programs", "32/32", "32/32"]], "BAIFAI release replay results")}
<p>14 more saved edits pass their archived oracles in the standalone untyped interpreter. This is not a fresh agent trial or whole-VM proof; historical token costs and failures are unchanged.</p>
<h3>Time and peak process memory</h3>
{table(["Workload", "Archived date", "Old ms", "2.3.2 ms", "Old MiB", "2.3.2 MiB"],runtime,"New BAIFAI timing and memory")}
<p>Four batch medians: one warm-up, 15 arithmetic or five systems samples each; Apple silicon, macOS 26.7.3. No compilation. Other CPU load uncontrolled; archived figures used the older host.</p>
<h3>Paired diagnostic replay</h3>
{table(["Workload", "2.0 local host", "2.3.1 guest", "2.3.2 guest"],paired,"Paired process time and peak RSS")}
<p>Identical compiled inputs; alternating binaries, one warm-up and 11 measured runs each, all passing. Local 2.0 is not the exact archived binary. High systems RSS predates 2.3.2; arithmetic time does not show that increase.</p>
<p>One-step refusal: 30.63 MiB vs 30.89 MiB normal. Both paths validated the module; most RSS arises before meaningful execution. Allocation source remains open. No limits or verification changed.</p>
<p>Arithmetic: 107 source, 281 reading, 736 build/edit tokens (o200k_base); identical 1,920-byte module. Both Lean first attempts fail and second attempts pass. Only the compact ray tracer gains one token in both tokenizers.</p>
<p><a href="https://github.com/tommac/baifai/blob/6d2aa00f13131970994975f2532e9fef8ee752f3/website/studies/{NAME}">BAIFAI-only results, provenance, raw samples and retained verdicts (JSON)</a>.</p>
<h2>Historical five-language study</h2>'''
