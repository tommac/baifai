"""Render a separate, single-arm benchmark replay without altering the historical cohort."""
from html import escape
import json
from pathlib import Path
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
<p>We replayed the original arithmetic, systems, proof and larger-program submissions using the exact 2.3.2 release. Python, Rust, Go, C and Rattle were not rerun. The comparison below retains their original dated study, not a new simultaneous experiment. No new model calls were made.</p>
{table(["Workload", "Archived", "2.3.2 replay"], [["Arithmetic outputs", "12/12", "12/12"], ["Original arithmetic checks", "878/878", "878/878"], ["Edited arithmetic checks", "878/878", "878/878"], ["Systems checks", "1,792/1,792", "1,792/1,792"], ["Shared Lean byte-selector tasks", "2/2", "2/2"], ["Saved larger edits", "42/56", "56/56"], ["Saved new programs", "32/32", "32/32"]], "BAIFAI release replay results")}
<p>All 14 previously unsuccessful final edit submissions pass the archived oracles under the standalone untyped interpreter. This regrades saved code rather than recreating the agent experiment or its old execution selection. The original provider-token totals and failures remain historical. Neither these tests nor the shared selector proofs establish general VM correctness.</p>
<h3>Time and peak process memory</h3>
{table(["Workload", "Archived date", "Old ms", "2.3.2 ms", "Old MiB", "2.3.2 MiB"],runtime,"New BAIFAI timing and memory")}
<p>New values are medians of four batch medians on Apple silicon, macOS 26.7.3, with one warm-up and 15 arithmetic or five systems samples per batch. Compilation is excluded. Other work on the Mac was not controlled. The original figures used the older host, so these differences do not identify a regression introduced by 2.3.2.</p>
<h3>Paired diagnostic replay</h3>
{table(["Workload", "2.0 local host", "2.3.1 guest", "2.3.2 guest"],paired,"Paired process time and peak RSS")}
<p>We alternated all three local binaries on the same already-compiled inputs, with one warm-up and 11 measured executions per binary. All results passed. The 2.0 baseline is not the exact historical study binary. The systems memory increase is already present in 2.3.1. Arithmetic wall time does not show a comparable increase in this paired run. This is a diagnostic observation, not a proof of the source of the overhead.</p>
<p>An additional 2.3.2 control stopped the systems module after one VM step: median peak RSS was 30.63 MiB versus 30.89 MiB for the normal run. Both paths still validated the module. This places most measured memory overhead before meaningful execution; the exact allocation source remains open. A smaller explicit memory limit reduced peak RSS but is not a change to the default or a proposed fix.</p>
<p>Visible arithmetic counts remain 107 source tokens, 281 read-and-answer tokens and 736 brief-guide build/edit tokens (o200k_base). The guest arithmetic module is byte-identical at 1,920 bytes. Both original Lean first attempts still fail; the second attempts pass. All representation counts match except the compact ray tracer, which gains one token in both tokenizers.</p>
<p><a href="/benchmarks/{NAME}">BAIFAI-only results, provenance, raw samples and retained verdicts (JSON)</a>.</p>
<h2>Historical five-language study</h2>'''


def export(studies, destination):
    load(studies)
    (destination / NAME).write_bytes((studies / NAME).read_bytes())
