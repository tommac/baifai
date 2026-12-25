"""Offline replay of reviewed, fixed one-shot answers. Never run untrusted code here."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BAIFAI = next((p for p in (ROOT / "target/cli/baifai",) if p.exists()), ROOT / "target/release/baifai")
OUT = ROOT / "target/bench"
PROMPTS = json.loads((HERE / "prompts.json").read_text())
EDITS = json.loads((HERE / "edits.json").read_text())
ARMS = ("baifai", "baifai-brief", "baifai-none", "python", "c", "rust", "go")
FILES = dict(baifai="baifai.bfc", python="python.py", c="c.c", rust="rust.rs", go="go.go")
ENCODINGS = ("o200k_base", "cl100k_base")
SEED = 20261220
MIN, MAX = -(1 << 63), (1 << 63) - 1


def sha(data):
    return hashlib.sha256(data.encode()).hexdigest()


def inputs(arm):
    lang = arm.split("-")[0]
    base = PROMPTS["task"] + "\n" + PROMPTS["languages"][lang]
    guide = PROMPTS["guides"].get(arm)
    prompt = base + ("\n" + guide if guide else "")
    # The full, brief and repaired submissions were byte-identical.
    file = "no-guide.txt" if arm == "baifai-none" else FILES[lang]
    answer = (HERE / "answers" / file).read_text().removesuffix("\n")
    return base, prompt, answer


def cases(seed):
    # The one-shot prompts omit all vectors. They are public replay fixtures now.
    rng = random.Random(seed)
    extremes = (MIN, MIN + 1, -1, 0, 1, MAX - 1, MAX)
    median = list(itertools.product(extremes, repeat=3))
    divide = [(a, b, f) for a, b in itertools.product(extremes, repeat=2)
              for f in (MIN, 42, MAX)]
    series = list(itertools.product((-1000, -100, 0, 100, 1000),
                                    (-1000, -1, 0, 1, 1000), (0, 1, 2, 256)))
    for _ in range(96):
        median.append(tuple(rng.randint(MIN, MAX) for _ in range(3)))
        divide.append((rng.randint(MIN, MAX), rng.randint(-1000, 1000), rng.randint(MIN, MAX)))
        series.append((rng.randint(-1000, 1000), rng.randint(-1000, 1000), rng.randint(0, 256)))
    return dict(median=median, divide=divide, series=series)


def expected(name, a, b, c, *, edited):
    if name == "median":
        return a + b + c - max(a, b, c) - min(a, b, c)
    if name == "divide":
        if not b or (a == MIN and b == -1):
            return c
        magnitude = abs(a) // abs(b)
        return -magnitude if (a < 0) != (b < 0) else magnitude
    assert name == "series"
    total = 0
    for i in range(c):
        if not edited or i % 2 == 0:
            total += -100 if a < -100 else 100 if a > 100 else a
        a += b
    return total


# Test scaffolding is supplied by the evaluator and excluded from the answer.
WRAPPERS = {
    "python": ("", """
if __name__ == "__main__":
    import sys
    for row in sys.stdin:
        i,a,b,c=map(int,row.split())
        print((median,divide,series)[i](a,b,c))
"""),
    "c": ("#include <stdint.h>\n#include <inttypes.h>\n#include <stdio.h>\n", """
int main(void){
    int i; int64_t a,b,c;
    while(scanf("%d%"SCNd64"%"SCNd64"%"SCNd64,&i,&a,&b,&c)==4)
        printf("%"PRId64"\\n",i==0?median(a,b,c):i==1?divide(a,b,c):series(a,b,c));
}
"""),
    "rust": ("", """
fn main(){
    for line in std::io::stdin().lines(){
        let v:Vec<i64>=line.unwrap().split_whitespace().map(|x|x.parse().unwrap()).collect();
        let f=[median,divide,series][v[0] as usize];
        println!("{}",f(v[1],v[2],v[3]));
    }
}
"""),
    "go": ('package main\nimport "fmt"\n', """
func main(){
    var i int
    var a,b,c int64
    for { if _,err:=fmt.Scan(&i,&a,&b,&c);err!=nil{return}
        fmt.Println([]func(int64,int64,int64)int64{median,divide,series}[i](a,b,c))
    }
}
""")
}


def run(cmd, folder, data=""):
    env = dict(os.environ, GOCACHE=str(OUT / "gocache"), GOENV="off", GOPROXY="off",
               GOTOOLCHAIN="local", GOWORK="off")
    return subprocess.run(cmd, cwd=folder, input=data, text=True, stdout=subprocess.PIPE,
                          env=env, check=True, timeout=90).stdout


def check_native(lang, source, vectors, folder, edited):
    filename = FILES[lang]
    before, after = WRAPPERS[lang]
    (folder / filename).write_text(before + source + "\n" + after)
    if lang == "python":
        command = [sys.executable, "-I", filename]
    else:
        compile_cmd = {"go": ["go", "build"], "rust": ["rustc", "--edition=2021"],
                       "c": ["cc", "-std=c17", "-Wall", "-Werror"]}[lang]
        run(compile_cmd + ["-o", "answer", filename], folder)
        command = ["./answer"]
    data = "".join(f"{i} {a} {b} {c}\n" for i, rows in enumerate(vectors.values())
                   for a, b, c in rows)
    actual = run(command, folder, data).splitlines()
    want = [str(expected(name, *args, edited=edited)) for name, rows in vectors.items() for args in rows]
    if actual != want:
        raise ValueError(f"{lang} failed the reference oracle")


def check_baifai(source, vectors, folder, edited):
    tests = []
    for name, rows in vectors.items():
        checks = [f"(assert (== (@{name} {a} {b} {c}) {expected(name, a, b, c, edited=edited)}))"
                  for a, b, c in rows]
        tests.append(f"test check_{name}:(do " + " ".join(checks) + ")")
    (folder / "pilot.bfc").write_text("!bf2 pilot\n" + source + "\n" + "\n".join(tests))
    run([BAIFAI, "self-build", "pilot.bfc", "pilot.bf", "--compiler",
         ROOT / "target/baifai/rebuilt.bf", "--cross-check"], folder)
    result = json.loads(run([BAIFAI, "run", "pilot.bf", "--no-cache", "--json",
                             "--max-steps", "10000000"], folder))
    if not result["success"] or len(result["tests"]) != len(vectors) or any(
            row["status"] != "passed" for row in result["tests"]):
        raise ValueError("BAIFAI failed the reference oracle")


def rejected_attempt(folder):
    (folder / "invalid.bfc").write_text("!bf2 pilot\n" + inputs("baifai-none")[2] + "\n")
    try:
        run([BAIFAI, "assemble", "invalid.bfc", "invalid.bf", "--no-cache", "--json"], folder)
    except subprocess.CalledProcessError as e:
        diagnostic = json.loads(e.stdout)["diagnostics"][0]
        if diagnostic["code"] == "E_COMPACT_SYNTAX":
            return f'{diagnostic["code"]}: {diagnostic["message"]}'
        raise
    raise ValueError("unexpected acceptance of the original no-guide submission")


def compare(report, encoding, vectors, context):
    """Write a replayable, explicitly retrospective matrix for the Rust scorer."""
    retained = context == "retained"
    folder = OUT / encoding / context
    folder.mkdir(parents=True, exist_ok=True)
    controls = [PROMPTS, EDITS["prompt"], sha(Path(__file__).read_text()),
                vectors, report["tokenizer_version"]]
    plan = dict(version=1, meter="visible_text", context=context,
                model="session-default-unpinned", tokenizer=encoding,
                controls_sha256=sha(json.dumps(controls, sort_keys=True)),
                arms=[dict(id=arm, revision=report["answers"][arm]["prompt_sha256"])
                      for arm in ARMS],
                tasks=["integer-bundle", "edit"] if retained else ["integer-bundle"],
                seeds=[report["seed"]], budget_tokens=4096)
    plan_text = json.dumps(plan, indent=2) + "\n"
    (folder / "plan.json").write_text(plan_text)
    trials = []
    for arm, row in report["answers"].items():
        tokens = row[encoding]
        common = dict(plan_sha256=sha(plan_text), seed=report["seed"], arm=arm)
        turns = [dict(phase="generation", input_tokens=tokens["input"],
                      output_tokens=tokens["output"], guide_tokens=tokens["guide_delta"])]
        if retained and not row["passed"]:
            repair = report["followup"][encoding]
            turns.append(dict(phase="repair", input_tokens=repair["repair_input"],
                              output_tokens=repair["repair_output"],
                              guide_tokens=repair["guide_delta"]))
        evidence = [row["prompt_sha256"], row["answer_sha256"]]
        if retained and not row["passed"]:
            evidence += [report["followup"][k] for k in ("prompt_sha256", "answer_sha256")]
        trials.append(dict(**common, task="integer-bundle", evidence_sha256=sha("".join(evidence)),
                           outcome="passed" if row["passed"] or retained else "failed", turns=turns))
        if retained:
            trials.append(dict(**common, task="edit", evidence_sha256=row["edit_sha256"],
                               outcome="passed", turns=[dict(phase="modification",
                               input_tokens=tokens["edit_input"], output_tokens=tokens["edit_output"])]))
    (folder / "results.json").write_text(json.dumps(trials, indent=2) + "\n")
    result = run([BAIFAI, "evolve", "compare", "plan.json", "results.json",
                  "--json", "--pretty"], folder)
    (folder / "report.json").write_text(result)
    measured = json.loads(result)["arms"]
    for arm, row in report["answers"].items():
        total = row[encoding]["retained_total" if retained else "visible_total"]
        passed = 2 if retained else int(row["passed"])
        if measured[arm]["total_tokens"] != total or measured[arm]["passed"] != passed:
            raise ValueError(f"replay mismatch for {arm}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", choices=ARMS, help="emit only the model-facing task")
    parser.add_argument("--check-only", action="store_true", help="skip tokenizers")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    if args.prompt:
        sys.stdout.write(inputs(args.prompt)[1])
        return
    OUT.mkdir(parents=True, exist_ok=True)
    vectors = cases(args.seed)
    with tempfile.TemporaryDirectory(dir=OUT) as work:
        diagnostic = rejected_attempt(Path(work))
        for lang in FILES:
            answer = inputs(lang)[2]
            replacement = EDITS["answers"][lang]
            prefix, separator, _ = answer.partition("\n" + replacement.split("(")[0] + "(")
            if not separator:
                raise ValueError(f"cannot locate series in {lang}")
            for edited, code in [(False, answer), (True, prefix + "\n" + replacement)]:
                if lang == "baifai":
                    check_baifai(code, vectors, Path(work), edited)
                else:
                    check_native(lang, code, vectors, Path(work), edited)
    counts = {name: len(rows) for name, rows in vectors.items()}
    if args.check_only:
        print(json.dumps({"passed": list(FILES), "expected_rejection": diagnostic,
                          "vectors_per_language": counts}))
        return
    try:
        import tiktoken
    except ImportError:
        parser.error("install bench/requirements.txt in target/bench-env as described in bench/README.md")
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(ROOT / "target/tokenizer-cache"))
    report = dict(meter="visible_text", seed=args.seed, vectors_per_language=counts,
                  tokenizer_version=tiktoken.__version__, answers={})
    for arm in ARMS:
        base, prompt, answer = inputs(arm)
        row = dict(prompt_sha256=sha(prompt), answer_sha256=sha(answer),
                   edit_sha256=sha(EDITS["answers"][arm.split("-")[0]]),
                   passed=arm != "baifai-none")
        for name in ENCODINGS:
            encode = tiktoken.get_encoding(name).encode_ordinary
            inp, out = len(encode(prompt)), len(encode(answer))
            row[name] = dict(input=inp, guide_delta=inp-len(encode(base)), output=out,
                             visible_total=inp+out)
        report["answers"][arm] = row
    # This follow-up was outside the one-shot matrix. Count visible message
    # contents again on the repair request, including the first failed answer.
    followup = PROMPTS["repair"] + "\n" + PROMPTS["guides"]["baifai-brief"]
    repair = dict(prompt_sha256=sha(followup),
                  answer_sha256=report["answers"]["baifai-brief"]["answer_sha256"], passed=True)
    for name in ENCODINGS:
        first = report["answers"]["baifai-none"][name]["visible_total"]
        repair_input = first + len(tiktoken.get_encoding(name).encode_ordinary(followup))
        output = report["answers"]["baifai-brief"][name]["output"]
        encode = tiktoken.get_encoding(name).encode_ordinary
        repair[name] = dict(first_attempt=first, repair_input=repair_input,
                            guide_delta=len(encode(followup))-len(encode(followup.split("\n")[0])),
                            repair_output=output, visible_total=first+repair_input+output)
        for arm, row in report["answers"].items():
            tokens = row[name]
            history = tokens["visible_total"] if row["passed"] else repair_input + output
            spent = tokens["visible_total"] if row["passed"] else repair[name]["visible_total"]
            edit_input = history + len(encode(EDITS["prompt"]))
            edit_output = len(encode(EDITS["answers"][arm.split("-")[0]]))
            tokens.update(edit_input=edit_input, edit_output=edit_output,
                          retained_total=spent+edit_input+edit_output)
    report["followup"] = repair
    for name in ENCODINGS:
        for context in ["fresh", "retained"]:
            compare(report, name, vectors, context)
    (OUT / "pilot.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
