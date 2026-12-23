"""Render dated results statically, with optional interactive comparisons."""
from datetime import date
from html import escape
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

STUDIES=Path(__file__).resolve().parent/"studies"
LANGS=["BAIFAI","Python","Rust","Go","C"]
ENC=["o200k_base","cl100k_base"]
NAMES={"core":"Core arithmetic","io":"I/O","holes":"Typed holes","raytracer":"Ray tracer","selfhost":"Archived compiler"}

def table(labels, rows, caption):
    header="".join(f'<th scope="col">{label}</th>' for label in labels)
    body=""
    for name,*values in rows:
        body+=f'<tr><th scope="row">{name}</th>'+''.join(f'<td>{v}</td>' for v in values)+'</tr>'
    return f'<div class="table data" tabindex="0" role="region" aria-label="{caption}"><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'

def token(pair):
    return f'<span data-enc="{pair[0]}|{pair[1]}">{pair[0]}</span>'

def fmt(values,key):
    return token([f'{values[e][key]:,}' for e in ENC])

def archive():
    entries=[]
    for file in sorted(STUDIES.glob("20??-??-??.json"),reverse=True):
        data=json.loads(file.read_text())
        if file.stem != date.fromisoformat(data["date"]).isoformat():
            raise ValueError(f"Snapshot filename and date disagree in {file}")
        entries.append(dict(date=file.stem,revision=data["revision"],data="/benchmarks/"+file.name))
    return entries

def verified_tasks(pilot, source):
    rows = [["Per verified task"], ["Verified tasks"], ["Initial code"], ["First proofs"],
            ["Repairs"], ["Total tokens"]]
    tasks = len(pilot["proof_attempts"])
    for lang in ("baifai", "rattle"):
        scores = [pilot["scores"][enc][lang] for enc in ENC]
        costs = [token([f'{s["tokens_by_phase"].get(phase, 0):,}' for s in scores])
                 for phase in ("generation", "proof", "repair")]
        total = token([f'{s["total_tokens"]:,}' for s in scores])
        ratio = token([f'{s["verification"]["tokens_per_verified_task"]:,g}' for s in scores])
        successes = scores[0]["verification"]["verified_tasks"]
        for row, value in zip(rows, [ratio, f"{successes}/{tasks}", *costs, total]):
            row.append(value)
    options = "".join(f"<option>{enc}</option>" for enc in ENC)
    return f'''<h2 id="verified-tasks">BAIFAI and Rattle · tokens per verified task</h2>
<p>In a separate pilot, the first task asked for the smaller and larger of two bytes. The second asked for the median of three. A shared Lean specification checked the answers for every possible byte input.</p>
<p><strong>Both languages passed both tasks.</strong> The initial BAIFAI proofs failed on a syntax error and an unsolved goal. Both Rattle proofs passed on the first attempt.</p>
<div class="chart-controls"><label>Tokenizer<select id="proof-encoding">{options}</select></label></div>
<div class="proof-costs" aria-live="polite">{table(["Visible tokens","BAIFAI","Rattle source"],rows,"Proof pilot costs in visible tokens")}</div>
<p>We divide total visible tokens across both tasks by the number verified. Each request and response counts, including failed attempts, diagnostic feedback, repeated context and proof generation. Hidden reasoning and provider totals are unavailable.</p>
<p>The rebuilt BAIFAI compiler produced the instructions checked for BAIFAI. A small parser translated the Rattle source into Lean. The official Rattle and AnTT tools require x86-64 Linux with AVX2 and were unavailable on this ARM64 host. There is no official Rattle score.</p>
<p>These two examples used a prompt with much of the syntax supplied and no pinned model revision. Proof choices account for much of the difference. The sample is too small to rank the languages.</p>
<p><a href="/benchmarks/verified.json">Scores and proof attempts (JSON)</a> · <a href="{source}/bench/verified/messages.json">Prompts and answers</a> · <a href="{source}/bench/verified">Replay the proof pilot</a></p>'''

def make_benchmarks(snapshot, pilot, checks):
    d=snapshot
    title=date.fromisoformat(d["date"]).strftime("%B %d, %Y")
    rev=d["revision"]
    src=f'https://github.com/tommac/baifai/tree/{rev}'
    task=d["writing"]
    writing=task["answers"]
    rows,reading,perf,formats=[],[],[],[]
    chart=[]
    choices=["Read and answer","Source only","Write code","Edit code","Build and edit","Process time (ms)","Peak RSS (MiB)"]
    n=len(d["expected"])
    snapshots="".join(f'<li><a href="{row["data"]}">{row["date"]} · {row["revision"][:7]} (JSON)</a></li>' for row in archive())
    features=[
        ["BAIFAI","Static","Register VM","Immutable collections managed by the VM"],
        ["Python","Dynamic","CPython interpreter","Reference counting and cyclic garbage collection"],
        ["Rust","Static","Native executable","Ownership, borrowing and automatic drop"],
        ["Go","Static","Native executable","Garbage-collected heap"],
        ["C","Static","Native executable","Automatic storage and explicit heap management"],
    ]
    successes=sum(row["correct"] for row in d["reading"].values())
    examples=""
    for lang in LANGS:
        wr=writing["baifai-brief" if lang=="BAIFAI" else lang.lower()]
        rd=d["reading"][lang]
        rt=d["runtime"][lang]
        ms=rt["median_ns"]/1e6
        rss=rt["median_rss_bytes"]/1048576
        rows.append([lang,*[fmt(wr,k) for k in ("input","output","edit_input","edit_output","retained_total")]])
        reading.append([lang,*[fmt(rd,k) for k in ("source","prompt","reply","total")],f'{rd["correct"]}/{n}'])
        size=rt["artifact_bytes"]
        perf.append([lang,rd["source_bytes"],rd["lines"],f"{ms:.2f}",f"{rss:.2f}",f"{size:,}" if size else "Source"])
        values=[[rd[e]["total"],rd[e]["source"],wr[e]["output"],wr[e]["edit_output"],wr[e]["retained_total"],round(ms,2),round(rss,2)] for e in ENC]
        chart.append((lang,values))
        examples+=f'<details><summary>{lang} · {fmt(rd,"source")} source tokens</summary><pre tabindex="0"><code>{escape(rd["source"])}</code></pre></details>'
    for key,name in NAMES.items():
        r=d["formats"][key]
        saving=token([format(1-r[e]["compact"]/r[e]["json"],".1%") for e in ENC])
        formats.append([name,fmt(r,"json"),fmt(r,"editable"),fmt(r,"compact"),saving])
    guided=[(title,writing[k]) for title,k in [("Brief guide","baifai-brief"),("Full guide","baifai"),("No initial guide","baifai-none")]]
    guide_rows=[[name,fmt(w,"guide_delta"),"Passed" if w["passed"] else "Failed",fmt(w,"retained_total")] for name,w in guided]
    bars=""
    for lang,values in chart:
        maxval=max(v[0][0] for _,v in chart)
        bars+=f'''<div class="metric" data-values="{json.dumps(values)}"><strong>{lang}</strong>
<svg width="100%" height="14" aria-hidden="true"><rect rx="3" y="0" height="14" width="{values[0][0]/maxval:.3%}"/></svg>
<span>{values[0][0]}</span></div>'''
    options="".join(f'<option value="{i}">{x}</option>' for i,x in enumerate(choices))
    heading = ("All five readers predicted every result correctly." if successes==len(LANGS)*n else f"Readers predicted {successes} of {len(LANGS)*n} results correctly.")
    return f'''<p>How much code must an agent read, how often does it get the answer right, and what does it cost to make a change?</p>
<p><a href="/reports/#changes">Compare BAIFAI’s two latest reviewed builds</a> for changes in compiler size and token costs.</p>
<div class="stamp"><time datetime="{d['date']}">{title}</time> · <a href="{src}">Revision {rev[:7]}</a> · {len(LANGS)} languages</div>
<section class="chart" aria-label="Compare five languages">
<div class="chart-controls"><label>Measure<select id="measure">{options}</select></label>
<label>Tokenizer<select id="encoding"><option>o200k_base</option><option>cl100k_base</option></select></label></div>
<div class="bars" aria-live="polite">{bars}</div>
<p id="legend">Visible tokens in the reading prompt and the answer. The prompt includes the source.</p></section>
<nav class="jump" aria-label="Benchmark sections"><a href="#reading">Reading</a><a href="#writing">Writing</a><a href="#verified-tasks">Rattle proof pilot</a><a href="#runtime">Runtime</a><a href="#language-design">Language design</a><a href="#formats">Formats</a><a href="#method">Data</a></nav>
<h2 id="reading">Token costs and prediction accuracy when reading code</h2>
<p><strong>{heading}</strong> We started one fresh agent session per language. Each received a program and had to predict {n} results without running the code. The questions include ties, signed overflow, division by zero and sums that hit a limit.</p>
{table(["Language","Source","Prompt","Reply","Total","Correct"],reading,"Reading tokens and predictions")}
<p>The prompt count includes the source, instructions and inputs. Total adds the reply. Identical answers can take different amounts of internal work. We can measure the text an agent received and its accuracy here. We cannot infer the minimum tokens needed for understanding or rank comprehension from this small test.</p>
<h3>Read the same programs</h3>
<div class="sources">{examples}
<details><summary>Prediction questions and answer key</summary>
<pre tabindex="0"><code>{escape(d['reading_task'])}\n\n{escape(json.dumps(d['expected']))}</code></pre></details></div>
<h2 id="writing">Writing and changing a program</h2>
<p>In a separate pilot, an agent wrote three functions for a median, safe division and a clamped sum. It then changed the sum to use only even indices. Each version faced {sum(task["vectors_per_language"].values()):,} checks per language. The table uses BAIFAI’s brief guide.</p>
{table(["Language","Prompt","Code","Edit input","Edit code","Total"],rows,"Writing and editing tokens")}
<p>The first two columns of counts cover the first prompt and its answer. Edit input includes the previous conversation and the change request. Edit code counts only the replacement function. Total counts all four, including repeated text. The original code is the source used in the reading test.</p>
<h3>The cost of learning the syntax</h3>
{table(["BAIFAI instructions","Guide tokens","First build","Build and edit"],guide_rows,"BAIFAI onboarding comparison")}
<p>All three approaches reached the same accepted program. Without a guide the first build failed. Its total includes the failed attempt, the compiler feedback, the repair and the edit. The brief guide saved {token([str(writing["baifai"][e]["retained_total"]-writing["baifai-brief"][e]["retained_total"]) for e in ENC])} visible tokens compared with the full guide. Python used the fewest total tokens in this pilot.</p>
<p>In a separate <a href="/story/#baifai-os">BAIFAI OS experiment</a>, two models wrote six systems functions in all five languages. Each submission faced 896 checks. Compare their token counts before and after a change to BAIFAI’s function signatures.</p>
{verified_tasks(pilot, checks)}
<h2 id="runtime">Time, memory and size</h2>
<p>We ran the same {n} calls in each language on one Apple silicon Mac. These are medians of {d["rounds"]} fresh processes per language with one warm-up, rotating the order. Every run had to return all {n} correct answers.</p>
{table(["Language","Source bytes","Lines","Time (ms)","Peak RSS (MiB)","Artifact bytes"],perf,"Process time, resident memory and sizes")}
<p>Time includes startup, the test harness, output and any interpreter or VM. These tiny runs mostly measure launch costs. Optimizers can precompute constant calls. Compilation is excluded. Peak RSS is the largest resident memory footprint of each process.</p>
<p>Source bytes and lines cover the three functions and any helpers, without the final newline. Artifact sizes include the test harness. C, Go and Rust produce native executables. BAIFAI’s module still needs the VM. Python ran directly from source. These sizes exclude separately installed runtimes.</p>
<h2 id="language-design">Language design</h2>
<p>These are the implementations used in the tests. Their approaches to checking types, running code and managing memory help explain what each program needs when it starts.</p>
{table(["Language","Typing","Execution","Memory management"],features,"Language and runtime characteristics")}
<p>Consider how an agent handles an invalid division. In the <a href="#reading">sample programs</a>, BAIFAI uses <code>sdiv_or</code> with a fallback. Rust uses <code>checked_div</code> and <code>unwrap_or</code>. The Python, Go and C submissions check for zero and the overflow case explicitly. All five functions must return the same fallback value for both inputs.</p>
<h2 id="formats">How much context does BAIFAI need?</h2>
<p>Each row starts from a single binary module. We count the tokens in the full instruction graph, the editable JSON representation with shared types and named calls, and compact source. Savings compare compact source with the full graph.</p>
{table(["Program","Full JSON","Editable JSON","Compact","Saved"],formats,"Input tokens by BAIFAI representation")}
<p>Compact syntax saves space on the ray tracer. For the archived compiler, editable JSON wins. An agent can use <code>inspect</code>, <code>inspect --source</code> or <code>compact</code> to choose a representation. Smaller input alone says nothing about the accuracy of an edit.</p>
<h2 id="method">Methods and data</h2>
<p>The reading test and writing pilot used fresh contexts without a pinned model revision. The reading test has one reply per language and the writing pilot has one task plus one edit. Both tokenizers recount the same visible text with tiktoken {d["environment"]["tokenizer"]}. Internal reasoning, system messages, platform overhead and billed usage are unavailable.</p>
<p>The longer-term measure is total input and output tokens across every attempt divided by successful tasks. It needs success rates and comparable budgets alongside it. One arithmetic exercise cannot establish a general language ranking.</p>
<p>For this replay, the host translated compact syntax to the compiler’s JSON input. The self-hosted BAIFAI compiler built the programs used in the reading, writing and edit tests. Its output had to match the host assembler before we ran it. The data includes compiler and binary hashes.</p>
<ul><li><a href="/benchmarks/replay.zip">Download the measurement scripts</a> for this study.</li>
<li><a href="{src}/bench/README.md">Writing pilot and replay instructions</a> · <a href="{src}/PLAN.md">Experiment plan</a></li></ul>
<h3 id="archive">Results by date</h3>
<p>Each snapshot records the source revision, reading prompt and replies, code samples, token counts, timings, memory measurements and tool versions. Agents can follow the <a href="/benchmarks/index.json">machine-readable index</a>.</p>
<ul>{snapshots}</ul>'''

def export_data(out):
    path=out/"benchmarks"
    path.mkdir(exist_ok=True,parents=True)
    (path/"index.json").write_text(json.dumps(archive(),indent=2)+"\n")
    for data in sorted(STUDIES.glob("20??-??-??.json")):
        (path/data.name).write_bytes(data.read_bytes())
    with ZipFile(path/"replay.zip","w") as zip_file:
        zip_file.writestr(ZipInfo("LICENSE"), (STUDIES.parents[1]/"LICENSE").read_bytes(), compress_type=ZIP_DEFLATED)
        for name in ("reading.txt","responses.json","measure.py","guest.py","README.md"):
            zip_file.writestr(ZipInfo(name),(STUDIES/name).read_bytes(),compress_type=ZIP_DEFLATED)
