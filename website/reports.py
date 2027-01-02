"""Build BAIFAI's public report archive from reviewed evolution snapshots."""
from datetime import date
import json
import math
from pathlib import Path
import re
import statistics
import sys

EVOLUTION = Path(__file__).resolve().parents[1] / "evolution"
sys.path.insert(0, str(EVOLUTION.parent / "bench"))
from scorecard import COSTS, compare, reviewed

PROVER = "https://github.com/tommac/BAIFAIProver"
ENC = "o200k_base"
TARGET_KEYS = ("manifest", "onboarding", "os", "compiler_bytes", "instructions")


def require(ok, label):
    if not ok:
        raise ValueError(f"Invalid evolution report field: {label}")


def counts(data, names, minimum=1):
    for key in names:
        require(type(data[key]) is int and data[key] >= minimum, key)
    return {key: data[key] for key in names}


def public_snapshot(file, published):
    """Publish only aggregate fields. Never export local paths or trial transcripts."""
    data = json.loads(file.read_text())
    day = date.fromisoformat(data["date"]).isoformat()
    require(re.fullmatch(day + r"(?:-[0-9]{4})?\.json", file.name) and data["tokenizer"] == ENC, file)
    for key, length in (("revision", 40), ("prover_revision", 40), ("guest_sha256", 64)):
        require(re.fullmatch(f"[0-9a-f]{{{length}}}", data[key]), key)
    rev = data["revision"]
    require(data["prover_revision"] == published("evolution/prover.lock", rev).strip(), "Prover revision")
    targets = counts(json.loads(published("evolution/targets.json", rev)), TARGET_KEYS)
    if "targets" in data:
        require(data["targets"] == targets, "dated targets")
    metrics = data["metrics"]
    values = counts(metrics, ("manifest", "discovery", "guide", "onboarding", "compiler_bytes", "instructions"))
    gate = data["gate"]
    require(type(gate["eligible"]) is bool, "eligible")
    status = counts(gate, ("regions", "rows"), int(gate["eligible"]))
    population = json.loads(published("evolution/population.json", rev))
    require(gate["manifest_sha256"] == population["manifest_sha256"], "signed population digest")
    status.update(eligible=gate["eligible"], manifest_sha256=gate["manifest_sha256"])
    schema = json.loads(published("docs/language.json", rev))
    require(len(schema["opcodes"]) == values["instructions"], "instructions")
    # These are frozen trials. A new study design needs new labels and checks.
    pilot = json.loads(published("bench/pilot-results.json", rev))
    trial = json.loads(published("bench/os/signature-results.json", rev))
    models = trial["models"].values()
    require(pilot["meter"] == trial["meter"] == "visible_text", "meter")
    require(values["onboarding"] == pilot["answers"]["baifai-brief"][ENC]["guide_delta"], "onboarding")
    require(len(models) == 2 and all(m["outcome"] == "passed" and m["repairs"] == 0 for m in models), "OS trial")
    require(metrics["os"] == statistics.mean(m[ENC]["visible_total"] for m in models), "OS mean")
    values["os"] = metrics["os"]
    cold = counts(data["cold"], ("trials", "successes"), 0)
    require(cold["trials"] >= cold["successes"], "trials")
    for target, key, cost in ((values, "first_verified", metrics["first_verified"]),
                              (cold, "tokens_per_success", data["cold"]["tokens_per_success"])):
        if cold["successes"]:
            require(type(cost) in (int, float) and math.isfinite(cost) and cost > 0, key)
        else:
            require(cost is None, key)
        target[key] = cost
    if "total_tokens" in data["cold"]:
        cold.update(counts(data["cold"], ("total_tokens",), cold["trials"]))
        if cold["successes"]:
            require(cold["tokens_per_success"] == cold["total_tokens"] / cold["successes"], "tokens per success")
    first = json.loads(published("bench/first.json", rev))
    require(first["meter"] == ENC and first["version"] == 1, "cold trial protocol")
    library = counts(data["dictionary"], ("original", "shared", "standalone"))
    packed = json.loads(published("bench/os/packed-results.json", rev))
    require(packed["meter"] == "visible_source_only" and sum(packed["cases"].values()) == 896
            and packed["compiler_sha256"] == data["guest_sha256"], "packed guest")
    rewrites = []
    for model in sorted(trial["models"]):
        pair = packed["models"][model]
        require(pair["original"]["source_sha256"] == trial["models"][model]["answer_sha256"]
                and all(row["outcome"] == "passed" for row in pair.values()), "packed replay")
        rewrites.append([pair["original"][ENC], pair["packed"][ENC]])
    require(sum(a for a, b in rewrites) == library["original"], "follow-up cohort")
    return dict(date=day, record=file.stem, revision=rev, dictionary=library, packed=rewrites, prover_revision=data["prover_revision"], targets=targets,
                protocol=counts(first, ("attempts", "budget")), meter="visible_text",
                guest_sha256=data["guest_sha256"], tokenizer=ENC, metrics=values, cold=cold, gate=status)


def export_reports(save, published):
    targets = counts(json.loads((EVOLUTION/"targets.json").read_text()), TARGET_KEYS)
    snapshots = [public_snapshot(f, published) for f in sorted((EVOLUTION/"reports").glob("*.json"), key=lambda p: p.stem, reverse=True)]
    require(snapshots, "no dated snapshots")
    require(snapshots[0]["gate"]["manifest_sha256"] ==
            json.loads((EVOLUTION / "population.json").read_text())["manifest_sha256"],
            "publish a fresh report for the new signed population")
    require(snapshots[0]["targets"] == targets, "rerun the gate for changed targets")
    index = []
    for report in snapshots:
        path = "reports/" + report["record"] + ".json"
        save(path, json.dumps(report, separators=(",", ":")) + "\n")
        index.append(dict(date=report["date"], revision=report["revision"], data="/" + path))
    comparison = None
    if len(snapshots) >= 2:
        def card(snapshot):
            data = json.loads((EVOLUTION / "reports" / (snapshot["record"] + ".json")).read_text())
            return reviewed(data, lambda name: published(name, snapshot["revision"]))
        comparison = dict(previous=index[1], current=index[0], meter="visible_text",
                          tokenizer=ENC, changes=compare(card(snapshots[1]), card(snapshots[0])))
    save("reports/index.json", json.dumps(dict(targets=targets, snapshots=index, comparison=comparison),
                                         separators=(",", ":")) + "\n")
    return snapshots, targets, comparison


def kib(size):
    return f"{size / 1024:,.1f}".removesuffix(".0") + " KiB"


def render_changes(comparison):
    if not comparison:
        return '<section class="changes"><h2 id="changes">First benchmark baseline</h2><p>The next reviewed build will appear alongside this one.</p></section>'
    before, after = comparison["previous"], comparison["current"]
    changes = comparison["changes"]
    counts = {name: sum(r["status"] == name for r in changes.values())
              for name in ("improved", "regressed", "unchanged", "unpaired")}
    summary = " · ".join(f"{n} {name}" for name, n in counts.items() if n)
    if counts["unchanged"] == len(changes):
        summary = f"All {len(changes)} measurements stayed the same."

    def number(value):
        if value is None:
            return "—"
        return f"{value:,}".removesuffix(".0")

    rows = ""
    for key, row in changes.items():
        delta = row["delta"]
        label = "No match" if delta is None else "Unchanged"
        if delta:
            label = f'{delta:+,} ({delta / row["previous"]:+.1%})' if row["previous"] else f"{delta:+,}"
        rows += f'''<tr><th scope="row">{COSTS[key][0]}<span>{row["unit"]}</span></th>
<td>{number(row["previous"])}</td><td>{number(row["current"])}</td>
<td class="{row["status"]}">{label}</td></tr>'''
    return f'''<section class="changes" aria-labelledby="changes">
<div><div class="eyebrow">Build comparison</div>
<h2 id="changes">What changed?</h2>
<p><strong>{summary}</strong></p>
<p>We compared <a href="{before["data"]}">{before["revision"][:7]}</a> with
<a href="{after["data"]}">{after["revision"][:7]}</a> using the same saved submissions.
Lower values mean less bytecode or fewer visible tokens. If the inputs change, we mark the comparison “No match”.</p>
<p>Replaying answers checks whether they still work. It cannot tell us how many tokens a new attempt would take.</p>
<p><a href="/reports/index.json">Download comparison data</a></p></div>
<table aria-label="Costs across the two latest reviewed builds">
<thead><tr><th scope="col">Measure</th><th scope="col">Previous</th><th scope="col">Latest</th><th scope="col">Change</th></tr></thead>
<tbody>{rows}</tbody></table></section>'''


def render_reports(snapshots, targets, git, companion, icon, comparison):
    latest = snapshots[0]
    day, rev, prover = latest["date"], latest["revision"], latest["prover_revision"]
    source = git + "/tree/" + rev
    metrics, gate, cold = latest["metrics"], latest["gate"], latest["cold"]
    reader = (' · <a href="/prover/reader/">Step through a recorded program</a>' if companion else '')
    audit = "/prover/" if companion else PROVER
    status = "Checks passed" if gate["eligible"] else "Promotion blocked"
    # The full schema and the original pilot remain comparators. Only the
    # shorter current tools have release budgets for discovery and onboarding.
    results = ""
    for key, name, note in [
        ("manifest", "Language manifest", "Full machine-readable schema"),
        ("discovery", "Compact index", "Machine-readable entry point"),
        ("onboarding", "Onboarding pilot", "Extra prompt tokens in the first pilot"),
        ("guide", "First-task guide", "Current guide text alone"),
        ("os", "OS benchmark", "Mean prompt and answer across two models"),
        ("compiler_bytes", "Compiler bytecode", "Excludes the host virtual machine"),
        ("instructions", "Core instructions", "Growth requires a measured benefit"),
    ]:
        budget = {"discovery": "manifest", "guide": "onboarding"}.get(key, key)
        current, limit = metrics[key], targets[budget]
        label, threshold = f"{current:,} tokens", f"Under {limit:,}"
        verdict = "Met" if current < limit else "Open"
        if key == "compiler_bytes":
            label, threshold = kib(current), "Under " + kib(limit)
        elif key == "instructions":
            label, threshold = str(current), f"{limit} baseline"
            verdict = "Within baseline" if current <= limit else "Review benefit"
        color = "met" if verdict in ("Met", "Within baseline") else "open"
        results += f'''<tr><th scope="row">{name}<span>{note}</span></th>
<td>{label}</td><td>{threshold}</td><td class="{color}">{verdict}</td></tr>'''

    attempts = f'{cold["successes"]:,} of {cold["trials"]:,} trials succeeded.'
    if cold["successes"]:
        attempts += (f' The median was <strong>{metrics["first_verified"]:,} tokens</strong> among successes.'
                     f' Including failed trials, the cost was <strong>{cold["tokens_per_success"]:,} tokens per success</strong>.')
    elif cold["trials"]:
        attempts += " A cost per success is unavailable."
    else:
        attempts = "No trials recorded yet."
    library = latest["dictionary"]
    rewrites = " and ".join(f"{a} to {b}" for a, b in latest["packed"])
    first = latest["protocol"]
    history = ""
    for event in snapshots:
        stamp, ref, values = event["date"], event["revision"], event["metrics"]
        history += f'''<li><time datetime="{stamp}">{stamp}</time>
<a href="{git}/tree/{ref}">{ref[:7]}</a>
<span>{values["manifest"]:,} manifest tokens · {kib(values["compiler_bytes"])} compiler</span>
<a href="/reports/{event["record"]}.json">Report JSON {icon("down")}</a></li>'''

    return f'''<section class="hero report-hero"><div class="wrap">
<div class="eyebrow">Evolution reports</div>
<h1>Can agents write verified code<br> with <em>fewer tokens?</em></h1>
<p>BAIFAI already rebuilds its own compiler byte for byte. Now we’re measuring what it takes to learn the language, write a program and repair a failed proof.</p>
<div class="report-date"><time datetime="{day}">{date.fromisoformat(day).strftime("%B %d, %Y")}</time>
<a href="{source}">BAIFAI {rev[:7]} {icon("up")}</a>
<a href="/reports/{latest["record"]}.json">Latest JSON {icon("down")}</a></div>
</div></section>
<div class="wrap reports">
{render_changes(comparison)}
<section aria-labelledby="targets">
<h2 id="targets">Evolution targets</h2>
<p>The promotion gate enforces size limits on the compact index, first-task guide and compiler. We track the full schema and previous trials alongside them.</p>
<table aria-label="Current measurements and evolution targets">
<thead><tr><th scope="col">Measure</th><th scope="col">Measured</th><th scope="col">Target</th><th scope="col">Status</th></tr></thead>
<tbody>{results}</tbody></table>
<p>We count visible text with <code>{ENC}</code>. The pilots exclude hidden reasoning and provider overhead. The OS benchmark covers six functions.</p>
</section>
<section class="compiler-report">
<h2 id="compiler">A compiler that rebuilds itself</h2>
<strong>{kib(metrics["compiler_bytes"])}</strong>
<p>BAIFAI compiled its own source into {metrics["compiler_bytes"]:,} bytes. The next build produced identical bytes.</p>
<p>A host virtual machine executes those instructions. The size excludes the VM, the compact syntax frontend and the proof engine.</p>
<a href="{source}/docs/SELF_HOSTING.md">Reproduce the build {icon("up")}</a>
</section>
<section class="report-notes">
<div><h2 id="discovery">What an agent needs to read</h2>
<p>An agent can request a <a href="/docs/discovery.json">discovery index</a> of <strong>{metrics["discovery"]:,} tokens</strong> with <code>schema --compact</code> before asking for the full manifest. For a first task, <code>schema --guide first</code> returns a guide of <strong>{metrics["guide"]:,} tokens</strong>.</p>
<p>Those numbers measure text length. The task guide in the table records the extra tokens used in the original <a href="/benchmarks/#writing">writing pilot</a>. The first-program trial uses the new guide on a different task, so the two guide lengths alone cannot establish a learning advantage.</p></div>
<div><h2 id="first-program">The first verified program</h2>
<p>Can a model with a fresh context add two integers safely? The <a href="{source}/bench/first.json">trial</a> allows {first["attempts"]} attempts within {first["budget"]:,} visible tokens. A submission must compile with BAIFAI, pass the totality check and match <a href="{source}/bench/first.py">the boundary tests</a>.</p>
<p>{attempts}</p>
<p>We count repeated context, diagnostics and repairs. Failed trials count toward the total. A fresh session may still draw on BAIFAI in training data.</p></div>
</section>
<section class="report-notes">
<div><h2 id="packed">One operation, fewer tokens</h2>
<p>We rewrote the compare-and-swap function in two saved OS submissions using a <a href="{source}/examples/packed.bfc">packed record</a>. Counting the layout too, answer sizes fell from <strong>{rewrites} tokens</strong>. Each version passed 896 checks.</p>
<p>These are retrospective edits. The OS score above includes the original prompts and responses.</p></div>
<div><h2 id="reuse">When reuse pays off</h2>
<p>A <a href="{source}/docs/AGENT_FORMS.md">dictionary of recurring expressions</a> learned from earlier answers brought the same pair of follow-up responses from {library["original"]} to <strong>{library["shared"]} tokens</strong> when sent once. Sending it twice cost {library["standalone"]} tokens. We checked the expanded programs byte for byte.</p></div>
</section>
<section class="gate">
<h2 id="promotion">How changes earn promotion</h2>
<ol><li>Propose a change</li><li>Rebuild with BAIFAI</li><li>Check correctness and tokens</li><li>Verify with BAIFAI Prover</li></ol>
<p><strong>{status}.</strong> The recorded run checked the <a href="{source}/evolution/population.json">signed population</a>. Passing makes a candidate eligible for review. Signing and promotion are separate decisions.</p>
<p><a href="{audit}">BAIFAI Prover</a> is independently maintained. The run records {gate["rows"]:,} replayed trace rows and {gate["regions"]:,} regions checked in Lean. This evidence covers the recorded builds under <a href="/docs/verification/#compiler-pass-checks">specific assumptions</a>. General compiler correctness remains open.</p>
<p><a href="{PROVER}/tree/{prover}">Prover {prover[:7]}</a>{reader} · <a href="{source}/evolution/ITERATIONS.md">Language proposals and tests</a></p>
</section>
<section class="report-library">
<h2 id="evidence">Explore the evidence</h2>
<div class="toc">
<a href="/benchmarks/"><strong>Five languages {icon("arrow")}</strong><span>Compare reading, writing, edits, runtime and memory.</span></a>
<a href="/story/#baifai-os"><strong>BAIFAI OS {icon("arrow")}</strong><span>Follow two models through 896 checks each and see the Pi emulation results.</span></a>
<a href="/benchmarks/#verified-tasks"><strong>Proof costs {icon("arrow")}</strong><span>See how proof repairs changed the cost of two tasks checked in Lean.</span></a>
<a href="/docs/verification/#native-arm64-checks"><strong>ARM64 {icon("arrow")}</strong><span>Trace a scheduler from the virtual machine to native code.</span></a>
</div>
</section>
<section class="report-archive">
<h2 id="archive">Report history</h2>
<p>Each release keeps its own measurements and source revision. Use the <a href="/reports/index.json">JSON index</a> to follow new reports.</p>
<ul>{history}</ul>
</section>
</div>'''
