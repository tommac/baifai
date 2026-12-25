"""Replay the fixed reviewed OS submissions. Never run untrusted code here."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import signal
from statistics import median
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from oracle import SEED, cases

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "target/bench/os"
CLI = next((p for p in (ROOT / "target/cli/baifai",) if p.exists()), ROOT / "target/release/baifai")
GUEST = ROOT / "target/baifai/rebuilt.bf"
LANGS = json.loads((HERE / "languages.json").read_text())
TASK = (HERE / "task.txt").read_text()
EXT = dict(baifai="bfc", c="c", rust="rs", python="py", go="go")
VECTORS = {}
for fn, args in cases():
    VECTORS.setdefault(fn.__name__, []).append((*args, fn(*args)))
NAMES = ",".join(VECTORS)

# Read the vectors at runtime so optimizing compilers cannot precompute the answers.
# The output has one count of successful checks per primitive.
WRAPPERS = {
    "python": ("", """
import sys
f = (NAMES)
counts = [0]*len(f)
for line in sys.stdin:
    i,a,b,c,d,want=map(int,line.split())
    counts[i] += f[i](a,b,c,d)==want
print(*counts)
"""),
    "c": ("#include <stdint.h>\n#include <inttypes.h>\n#include <stdio.h>\n", """
int main(void){
    int i, counts[6]={0};
    int64_t a,b,c,d,w;
    int64_t (*f[])(int64_t,int64_t,int64_t,int64_t)={NAMES};
    while(scanf("%d%"SCNd64"%"SCNd64"%"SCNd64"%"SCNd64"%"SCNd64,&i,&a,&b,&c,&d,&w)==6)
        counts[i]+=f[i](a,b,c,d)==w;
    for(i=0;i<6;i++)printf("%d ",counts[i]);
}
"""),
    "rust": ("", """
fn main(){
    let mut counts=[0;6];
    let f=[NAMES];
    for row in std::io::stdin().lines(){
        let v:Vec<i64>=row.unwrap().split_whitespace().map(|x|x.parse().unwrap()).collect();
        let i=v[0] as usize;
        counts[i]+=(f[i](v[1],v[2],v[3],v[4])==v[5]) as usize;
    }
    for n in counts {print!("{} ",n)}
}
"""),
    "go": ('package main\nimport "fmt"\n', """
func main(){
    var i int
    var a,b,c,d,w int64
    var counts [6]int
    f:=[]func(int64,int64,int64,int64)int64{NAMES}
    for {
        if _,err:=fmt.Scan(&i,&a,&b,&c,&d,&w);err!=nil{break}
        if f[i](a,b,c,d)==w{counts[i]++}
    }
    for _,n:=range counts{fmt.Print(n," ")}
}
""")
}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write(path, data):
    text = json.dumps(data, indent=2) + "\n"
    path.write_text(text)
    return sha(text)


def run(cmd, work):
    env = dict(os.environ, GOCACHE=str(OUT / "gocache"), GOPROXY="off", GOENV="off",
               GOTOOLCHAIN="local", GOWORK="off")
    return subprocess.run(cmd, cwd=work, env=env, text=True, check=True, timeout=120,
                          capture_output=True).stdout


def build(work, lang, source):
    if lang == "baifai":
        tests = []
        for name, rows in VECTORS.items():
            body = " ".join(f"(assert (== (@{name} {a} {b} {c} {d}) {w}))"
                            for a, b, c, d, w in rows)
            tests.append(f"test check_{name}:(do {body})")
        (work / "input.bfc").write_text("!bf2 os_trial\n" + source + "\n" + "\n".join(tests))
        result = json.loads(run([CLI, "self-build", "input.bfc", "output.bf", "--compiler",
                                 GUEST, "--cross-check", "--json"], work))
        if not (result["success"] and result["cross_checked"] and not result["partial"]
                and result["compiler_sha256"] == hashlib.sha256(GUEST.read_bytes()).hexdigest()):
            raise ValueError("missing complete cross-checked guest build")
        return [CLI, "run", "output.bf", "--max-steps", "10000000", "--no-cache", "--json"]
    before, after = WRAPPERS[lang]
    file = "input." + EXT[lang]
    (work / file).write_text(before + source + "\n" + after.replace("NAMES", NAMES))
    if lang == "python":
        return [sys.executable, "-I", file]
    prefix = {"c": ["cc", "-std=c17", "-O2"], "rust": ["rustc", "--edition=2021", "-O"],
              "go": ["go", "build"]}[lang]
    run(prefix + ["-o", "answer", file], work)
    return ["./answer"]


def execute(work, cmd):
    # wait4 returns only this child's resource usage. Avoid polling delays and
    # pipe backpressure in short runs by redirecting all streams to files.
    def timeout(*_):
        raise subprocess.TimeoutExpired(cmd, 30)

    with (work / "stdin").open() as inp, (work / "stdout").open("w+") as out:
        start = time.perf_counter_ns()
        with subprocess.Popen(cmd, cwd=work, stdin=inp, stdout=out) as proc:
            previous = signal.signal(signal.SIGALRM, timeout)
            signal.alarm(30)
            try:
                _, status, usage = os.wait4(proc.pid, 0)
                elapsed = time.perf_counter_ns() - start
                proc.returncode = os.waitstatus_to_exitcode(status)
            except BaseException:
                proc.kill()
                raise
            finally:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, previous)
        out.seek(0)
        text = out.read()
    return proc.returncode, text, elapsed, usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def evaluate(work, lang, source, check_only):
    cmd = build(work, lang, source)
    data = "" if lang == "baifai" else "".join(
        f"{i} " + " ".join(map(str, row)) + "\n"
        for i, rows in enumerate(VECTORS.values()) for row in rows)
    (work / "stdin").write_text(data)
    times, peaks = [], []
    for iteration in range(1 if check_only else 6):
        code, output, elapsed, rss = execute(work, cmd)
        if lang == "baifai":
            result = json.loads(output)
            tests = result.get("tests", [])
            passed = {t["name"].removeprefix("check_"): t["status"] == "passed" for t in tests}
            ok = result["success"] and len(tests) == len(VECTORS) and passed.keys() == VECTORS.keys()
        else:
            counts = list(map(int, output.split()))
            passed = {name: n == len(VECTORS[name]) for name, n in zip(VECTORS, counts)}
            ok = len(counts) == len(VECTORS)
        if code or not ok or not all(passed.values()):
            return dict(outcome="failed", exit_code=code, primitives=passed, iteration=iteration)
        if iteration:
            times.append(elapsed)
            peaks.append(rss)
    row = dict(outcome="passed", primitives=passed)
    if times:
        row.update(median_elapsed_ns=median(times), median_peak_rss_bytes=median(peaks))
    return row


def compare(model, answers, tokenizer, controls):
    folder = OUT / model / tokenizer
    folder.mkdir(parents=True, exist_ok=True)
    plan = dict(version=1, model=model, meter="visible_text", context="fresh", tokenizer=tokenizer,
                controls_sha256=controls, seeds=[SEED], tasks=["os-primitives"], budget_tokens=4096,
                arms=[dict(id=k, revision=v["prompt_sha256"]) for k, v in answers.items()])
    pin = write(folder / "plan.json", plan)
    trials = []
    for lang, row in answers.items():
        t = row[tokenizer]
        evidence = sha(row["prompt_sha256"] + row["answer_sha256"] + row["outcome"])
        trials.append(dict(plan_sha256=pin, arm=lang, seed=SEED, task="os-primitives",
                           outcome=row["outcome"], evidence_sha256=evidence,
                           turns=[dict(phase="generation", input_tokens=t["input"],
                                       output_tokens=t["output"], guide_tokens=t["suffix_delta"])]))
    write(folder / "results.json", trials)
    report = json.loads(run([CLI, "evolve", "compare", "plan.json", "results.json", "--json"], folder))
    write(folder / "report.json", report)
    for lang, row in answers.items():
        stats, tokens = report["arms"][lang], row[tokenizer]["visible_total"]
        success = row["outcome"] == "passed" and tokens <= plan["budget_tokens"]
        if stats["total_tokens"] != tokens or stats["passed"] != int(success):
            raise ValueError(f"scoring mismatch for {model}/{lang}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true", help="skip tokenizers and timing trials")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    report = dict(seed=SEED, cases={k: len(v) for k, v in VECTORS.items()}, models={},
                  compiler_sha256=hashlib.sha256(GUEST.read_bytes()).hexdigest(),
                  platform=platform.platform(), python=platform.python_version(), effort="medium",
                  tools={cmd[0]: run(cmd, OUT).splitlines()[0] for cmd in
                         (["go", "version"], ["cc", "--version"], ["rustc", "--version"])})
    for suffix in ("astra", "sol"):
        answers = report["models"]["gpt-6.2-" + suffix] = {}
        for lang in EXT:
            source = (HERE / suffix / ("answer." + EXT[lang])).read_text().removesuffix("\n")
            with tempfile.TemporaryDirectory(dir=OUT) as work:
                try:
                    row = evaluate(Path(work), lang, source, args.check_only)
                except subprocess.CalledProcessError as e:
                    row = dict(outcome="failed", build_error=(e.stderr or e.stdout)[:1000])
                except subprocess.TimeoutExpired:
                    row = dict(outcome="timeout")
                except ValueError as e:
                    row = dict(outcome="failed", reason=str(e))
            row.update(repairs=0, prompt_sha256=sha(TASK + LANGS[lang]), answer_sha256=sha(source))
            answers[lang] = row
    if not args.check_only:
        import tiktoken
        cache = os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(ROOT / "target/tokenizer-cache"))
        report.update(meter="visible_text", tokenizer_version=tiktoken.__version__, samples=5)
        controls = [TASK, LANGS, VECTORS, (HERE / "PROTOCOL.md").read_text(),
                    sha(Path(__file__).read_text()), report["compiler_sha256"], tiktoken.__version__]
        report["controls_sha256"] = sha(json.dumps(controls, sort_keys=True))
        # Require the two pinned local vocabularies before tiktoken can try a download.
        vocab = {
            "o200k_base": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
            "cl100k_base": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
        }
        for tokenizer, digest in vocab.items():
            url = f"https://openaipublic.blob.core.windows.net/encodings/{tokenizer}.tiktoken"
            path = Path(cache) / hashlib.sha1(url.encode()).hexdigest()
            if not cache or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                parser.error(f"cache {tokenizer} per bench/README.md or use --check-only")
            encode = tiktoken.get_encoding(tokenizer).encode_ordinary
            for model, answers in report["models"].items():
                for lang, row in answers.items():
                    path = HERE / model.split("-")[-1] / ("answer." + EXT[lang])
                    source = path.read_text().removesuffix("\n")
                    if sha(source) != row["answer_sha256"]:
                        raise ValueError(f"submission changed during evaluation: {path}")
                    inp, out = len(encode(TASK + LANGS[lang])), len(encode(source))
                    row[tokenizer] = dict(input=inp, output=out, suffix_delta=inp-len(encode(TASK)),
                                          visible_total=inp+out)
                compare(model, answers, tokenizer, report["controls_sha256"])
    write(OUT / ("checks.json" if args.check_only else "results.json"), report)
    print(json.dumps(report, indent=2))
    if any(row["outcome"] != "passed" for arms in report["models"].values() for row in arms.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
