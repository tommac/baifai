#!/usr/bin/env python3
"""Token trials on complex tasks. Every attempt is kept, failures included.

  run.py write  --arm brief --model sonnet --tasks dev|held|a,b [--rep 0]

The table and statistics of stored trials: writescore.py. Reading and changing programs: large.py and agent.py.
New programs written by an agent with tools: create.py.
"""
import argparse, concurrent.futures as cf, copy, hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import oracle
# Agents with a shell run in this box: they can stop their own programs and no others. In runs/nh2 an agent's
# `pkill -f 'baifai edit x' -n` ended six other agents and helper processes of the user's applications.
BOX = ["sandbox-exec", "-p", "(version 1)(allow default)(deny signal)(allow signal (target same-sandbox))" + "".join(f'(deny file-read* (subpath "{d}"))' for d in {ROOT, ROOT.parents[2] if ROOT.parent.name == "worktrees" else ROOT})]
BAIFAI = os.environ.get("BAIFAI", str(ROOT / "target/release/baifai"))
def outside():
    """BAIFAI where an agent in the box can read it."""
    d = pathlib.Path(tempfile.gettempdir()) / f"baifai-{hashlib.sha256(pathlib.Path(BAIFAI).read_bytes()).hexdigest()[:12]}"; f = d / "baifai"; d.mkdir(exist_ok=True)
    if not f.exists(): t = d / f"new{os.getpid()}-{threading.get_ident()}"; shutil.copy(BAIFAI, t); subprocess.run([t, "--version"], capture_output=True); t.rename(f)
    return f
MODELS = {"sonnet": "claude-sonnet-5-6", "haiku": "claude-haiku-5-5", "opus": "claude-opus-5-6"}
TASKS = json.loads((HERE / "tasks.json").read_text())
SYSTEM = "You are a careful programmer."
COMMON = ("Reply with only the program source: no Markdown fence, no explanation, no tests, no main. "
          "Use as few tokens as you can while staying correct. Helpers are allowed. No input or output.\n")
TYPES = {  # signatures, needed to spell typed literals for the compact arm
 "bank": ("[S]", "(* [S] I)"), "calc": ("S {S I}", "S"), "sched": ("[(* S I I I)] I", "(* [S] [(* S I I)])"),
 "fifo": ("[(* S S I I)]", "(* [S] [(* S I I)])"), "route": ("[(* S S I)] S S I", "(* I [S])"), "markup": ("[S]", "[S]"),
 "vm": ("[S] I", "(* [I] S)"), "cache": ("I [(* I S S I I)]", "(* [I] I [S])"), "diff": ("[S] [S]", "[S]"),
 "rx": ("S S", "B"), "table": ("[S] S S", "[S]")}


def tolist(v):
    return [tolist(x) for x in v] if isinstance(v, (list, tuple)) else v


def parse_type(s):
    toks = re.findall(r"[\[\]{}()]|[^\s\[\]{}()]+", s); out = []
    def one():
        t = toks.pop(0)
        if t == "[": e = one(); toks.pop(0); return ("list", e)
        if t == "{": k = one(); v = one(); toks.pop(0); return ("map", k, v)
        if t == "(":
            toks.pop(0); xs = []
            while toks[0] != ")": xs.append(one())
            toks.pop(0); return ("tup", xs)
        return t
    while toks: out.append(one())
    return out


def tname(t):
    if isinstance(t, str): return t
    if t[0] == "list": return f"[{tname(t[1])}]"
    if t[0] == "map": return "{%s %s}" % (tname(t[1]), tname(t[2]))
    return "(* " + " ".join(map(tname, t[1])) + ")"


def lisp(v, t):
    if t == "S": return json.dumps(v)
    if t == "I": return str(v)
    if t == "B": return "true" if v else "false"
    if t[0] == "list": return f"(list_new {tname(t[1])})" if not v else f"(list {tname(t[1])} " + " ".join(lisp(x, t[1]) for x in v) + ")"
    if t[0] == "tup": return "(tup " + " ".join(lisp(x, u) for x, u in zip(v, t[1])) + ")"
    e = f"(map_new {tname(t[1])} {tname(t[2])})"
    for k, x in v.items(): e = f"(map_put {e} {lisp(k, t[1])} {lisp(x, t[2])})"
    return e


def lit(v):  # Python literal, which brief also accepts
    if isinstance(v, str): return json.dumps(v)
    if isinstance(v, bool): return str(v)
    if isinstance(v, list): return "[" + ",".join(map(lit, v)) + "]"
    if isinstance(v, tuple): return "(" + ",".join(map(lit, v)) + "," * (len(v) == 1) + ")"
    if isinstance(v, dict): return "{" + ",".join(lit(k) + ":" + lit(x) for k, x in v.items()) + "}"
    return str(v)


def strip(text):
    m = re.search(r"```[a-z]*\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip("\n") + "\n"


def grade(arm, task, answer, cases=None):
    """Return "" on success or a short message, the same text a repair prompt shows."""
    cases = cases or oracle.cases(task); fn = oracle.FN[task]; code = strip(answer)
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        if arm.startswith("python"):
            (d / "p.py").write_text(code + "\n_C=" + repr(cases) + "\nimport json as _j,traceback as _t,sys as _s,copy as _c\nfor _i,_a in enumerate(_C):\n"
                "  try:print(_i,_j.dumps(" + task + "(*_c.deepcopy(_a))))\n  except Exception as _e:print(_i,_j.dumps({'error':type(_e).__name__+': '+str(_e)}))\n")
            box = "(version 1)(allow default)(deny network*)(deny file-write*)"
            try: p = subprocess.run(["sandbox-exec", "-p", box, sys.executable, "-I", str(d / "p.py")], capture_output=True, text=True, timeout=30)
            except subprocess.TimeoutExpired: return "timeout"
            if p.returncode: return p.stderr.strip().splitlines()[-1][:300] if p.stderr.strip() else "crash"
            got = {int(l.split(" ", 1)[0]): json.loads(l.split(" ", 1)[1]) for l in p.stdout.splitlines()}
            for i, c in enumerate(cases):
                want = tolist(fn(*copy.deepcopy(c)))
                if got.get(i) != want: return fail(task, c, want, got.get(i))
            return ""
        if arm == "compact":
            ins, (res,) = map(parse_type, TYPES[task])
            tests = [f"test t{i} eff (diverge):(assert (== (@{task} {' '.join(lisp(v, t) for v, t in zip(c, ins))}) {lisp(fn(*copy.deepcopy(c)), res)}))" for i, c in enumerate(cases)]
            src = "!bf2 m\n" + code + "\n".join(tests) + "\n"
        else:
            src = "!brief m\n" + code + "\n".join(f"test t{i}:{task}({','.join(map(lit, c))})=={lit(fn(*copy.deepcopy(c)))}" for i, c in enumerate(cases)) + "\n"
        f, out = d / "a.bfc", d / "a.bf"
        f.write_text(src)
        env = {**os.environ, "BAIFAI_COMPILER": str(ROOT / "target/baifai/rebuilt.bf")}
        try: p = subprocess.run([BAIFAI, "--json", "--ai-brief", "assemble", str(f), str(out)], capture_output=True, text=True, env=env, timeout=60)
        except subprocess.TimeoutExpired: return "the compiler took longer than a minute"
        if p.returncode:
            try: return "; ".join(f"{x['code']}: {x['message']}" + (f" ({x['alias']})" if x.get("alias") else "") for x in json.loads(p.stdout)["diagnostics"][:3])[:400]
            except Exception: return (p.stdout + p.stderr)[:400] or f"compiler stopped with {p.returncode}"
        try: p = subprocess.run([BAIFAI, "--json", "--ai-brief", "run", str(out), "--no-cache", "--max-steps", "20000000", "--max-depth", "4000"], capture_output=True, text=True, env=env, timeout=120)
        except subprocess.TimeoutExpired: return "timeout"
        r = json.loads(p.stdout)
        bad = {t["name"]: t for t in r.get("tests", []) if t.get("status") != "passed"}
        if not r.get("tests"): return json.dumps(r)[:400]
        for i, c in enumerate(cases):
            if f"t{i}" in bad:
                t = bad[f"t{i}"]; got = None; m = json.dumps(t)
                dg = t.get("diagnostic") or {}
                if dg.get("code") not in (None, "E_ASSERT"): return f"{dg.get('code')}: {dg.get('message')} for {task}{lit(tuple(c))}"[:400]
                return fail(task, c, tolist(fn(*copy.deepcopy(c))), None)
        return "" if len(r["tests"]) >= len(cases) else "missing tests"


def fail(task, c, want, got):
    if isinstance(got, dict) and "error" in got: return f"{got['error']} for {task}{lit(tuple(c))}"[:600]
    return f"wrong result for {task}{lit(tuple(c))}: expected {lit(want)}"[:900]


def ask(model, prompt, effort, system=SYSTEM, think=True):
    d = tempfile.mkdtemp()
    cmd = ["claude", "-p", "--model", MODELS[model], "--safe-mode", "--tools", "", "--no-session-persistence", "--system-prompt", system, "--output-format", "json", "--effort", "low" if effort == "off" else effort] + ([] if think else ["--settings", '{"alwaysThinkingEnabled":false}'])
    env = {**os.environ, **({"MAX_THINKING_TOKENS": "0"} if effort == "off" else {})}
    for k in range(3):
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=d, env=env)
        try:
            r = json.loads(p.stdout[p.stdout.index("{"):])
            if not r.get("is_error"): break
        except ValueError: r = {}
        time.sleep(5)
    else: raise SystemExit("model call failed: " + (p.stdout + p.stderr)[:400])
    u = r["usage"]
    return r["result"], {"input": u["input_tokens"] + u["cache_creation_input_tokens"] + u["cache_read_input_tokens"], "output": u["output_tokens"],
                         "thinking": u.get("output_tokens_details", {}).get("thinking_tokens")}


NOW = "Start writing at once, without planning.\n"  # --now: the same extra line in every arm


def guide(arm): return json.loads((HERE / "guides.json").read_text())[arm]


def write(a, task):
    prompt = COMMON + (NOW if a.now else "") + guide(a.arm) + "\n" + TASKS[task]; turns = []; first = prompt
    for k in range(3):
        text, u = ask(a.model, prompt, a.effort, think=not a.nothink)
        err = grade(a.arm, task, text)
        turns.append({"answer": text, "usage": u, "error": err})
        if not err: break
        prompt += "\n\nYour previous reply:\n" + text + "\n\nIt fails: " + err + "\nReply with the whole corrected program only."
    return {"kind": "write", "arm": a.arm, "model": a.model, "effort": a.effort, "task": task, "rep": a.rep, "now": a.now, "nothink": a.nothink, "guide": guide(a.arm), "prompt_sha256": hashlib.sha256(first.encode()).hexdigest(), "passed": not err, "turns": turns}


def picks(a):
    return oracle.DEV if a.tasks == "dev" else oracle.HELD if a.tasks == "held" else a.tasks.split(",")


def save(a, r):
    d = HERE / "runs" / a.dir; d.mkdir(parents=True, exist_ok=True)
    f = d / f"{r['kind']}-{r['model']}-{r['arm']}-{r['task']}-{r['rep']}.json"
    if f.exists(): raise SystemExit(f"{f} exists; attempts are never overwritten")
    f.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n")
    t = [x["usage"] for x in r["turns"]]
    print(r["kind"], r["model"], r["arm"], r["task"], r["rep"], "PASS" if r["passed"] else "FAIL", "turns", len(t), "in", sum(x["input"] for x in t), "out", sum(x["output"] for x in t), "think", [x["thinking"] for x in t], [x["error"][:160] for x in r["turns"] if x.get("error")], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("--arm", default="python"); p.add_argument("--model", default="sonnet")
    p.add_argument("--tasks", default="dev"); p.add_argument("--rep", type=int, default=0); p.add_argument("--dir", default="dev"); p.add_argument("--effort", default="low"); p.add_argument("--jobs", type=int, default=4); p.add_argument("--now", action="store_true"); p.add_argument("--nothink", action="store_true", help="thinking switched off in the CLI settings, in every arm"); p.add_argument("--reps", default="0", help="e.g. 0-3")
    a = p.parse_args()
    lo, _, hi = a.reps.partition("-"); reps = range(int(lo), int(hi or lo) + 1)
    if a.cmd == "write":
        jobs = [(argparse.Namespace(**{**vars(a), "arm": arm, "rep": k}), t) for k in reps for t in picks(a) for arm in a.arm.split(",")]
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for f in cf.as_completed([ex.submit(lambda j: save(j[0], write(*j)), j) for j in jobs]): f.result()
