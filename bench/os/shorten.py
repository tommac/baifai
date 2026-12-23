"""Hold the function bodies fixed in both directions. No new model turns."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

import tiktoken

sys.dont_write_bytecode = True
import replay

LONG, SHORT = "(I I I I)->I:", " 4:"
NAMES = tuple(replay.VECTORS)
CODECS = ("o200k_base", "cl100k_base")
PROMPT = replay.TASK + replay.LANGS["baifai"]
SHORT_PROMPT = PROMPT.replace("fn f" + LONG, "fn f" + SHORT)


def rewrite(source, old, new):
    # These frozen answers have exactly one definition per line. Replace only
    # the declaration prefix, never a matching string inside an expression.
    lines = source.splitlines(keepends=True)
    if len(lines) != len(NAMES):
        raise ValueError("expected one definition per primitive")
    result = []
    for name, line in zip(NAMES, lines):
        prefix = f"fn {name}{old}"
        if not line.startswith(prefix):
            raise ValueError(f"unexpected declaration for {name}")
        result.append(f"fn {name}{new}" + line[len(prefix):])
    return "".join(result)


def checked_pair(model, filename, recorded, old, new):
    actual = (replay.HERE / model / filename).read_text().removesuffix("\n")
    if replay.sha(actual) != recorded["answer_sha256"]:
        raise ValueError(f"changed answer for {model}/{filename}")
    edited = rewrite(actual, old, new)
    if rewrite(edited, new, old) != actual:
        raise ValueError("signature rewrite did not round-trip")
    builds = []
    for source in (actual, edited):
        with tempfile.TemporaryDirectory(dir=replay.OUT) as tmp:
            work = Path(tmp)
            result = replay.evaluate(work, "baifai", source, check_only=True)
            if result["outcome"] != "passed":
                raise ValueError(f"{model}/{filename} failed: {result}")
            builds.append((work / "output.bf").read_bytes())
    if builds[0] != builds[1]:
        raise ValueError(f"signature change altered guest bytes for {model}/{filename}")
    return actual, edited, hashlib.sha256(builds[0]).hexdigest()


def breakdown(encode, original, shortened, followup, expanded, base, trial):
    def count(text):
        return len(encode(text))

    for prompt, answer, record in ((PROMPT, original, base), (SHORT_PROMPT, followup, trial)):
        if (count(prompt) != record["input"] or count(answer) != record["output"]
                or record["input"] + record["output"] != record["visible_total"]):
            raise ValueError("prompt or answer cost disagrees with recorded trial")
    fixed = count(original) - count(shortened)
    if fixed != count(expanded) - count(followup):
        raise ValueError("signature cost depends on which bodies were held fixed")
    # Tokenization need not be additive at line boundaries. Check each answer.
    def costs(source):
        rows = [encode(line) for line in source.splitlines(keepends=True)]
        if [token for row in rows for token in row] != encode(source):
            raise ValueError("cannot attribute cross-line tokens to individual functions")
        return map(len, rows)

    bodies = {name: a - b for name, a, b in zip(NAMES, costs(shortened), costs(followup))}
    prompt = base["input"] - trial["input"]
    observed = base["visible_total"] - trial["visible_total"]
    if prompt + fixed + sum(bodies.values()) != observed:
        raise ValueError("visible total does not reconcile")
    return dict(prompt=prompt, signatures=fixed, bodies=bodies, observed=observed)


def main():
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(replay.ROOT / "target/tokenizer-cache"))
    replay.OUT.mkdir(parents=True, exist_ok=True)
    output = replay.OUT / "signature-breakdown.json"
    output.unlink(missing_ok=True)
    baseline = json.loads((replay.HERE / "results.json").read_text())
    trial = json.loads((replay.HERE / "signature-results.json").read_text())
    guest = hashlib.sha256(replay.GUEST.read_bytes()).hexdigest()
    checks = sum(map(len, replay.VECTORS.values()))
    if (guest != baseline["compiler_sha256"] or checks != 896
            or tiktoken.__version__ != baseline["tokenizer_version"]):
        raise ValueError("changed guest, test count or tokenizer")
    report = dict(meter="visible_tokens_saved", provider_tokens=None, new_model_turns=0,
                  compiler_sha256=guest, assertions_per_build=checks,
                  tokenizer_version=tiktoken.__version__, models={})
    results = {}
    for model in ("astra", "sol"):
        key = "gpt-6.2-" + model
        base = baseline["models"][key]["baifai"]
        fresh = trial["models"][key]
        if (replay.sha(PROMPT) != base["prompt_sha256"]
                or replay.sha(SHORT_PROMPT) != fresh["prompt_sha256"]):
            raise ValueError(f"changed prompts for {model}")
        original, shortened, before = checked_pair(model, "answer.bfc", base, LONG, SHORT)
        followup, expanded, after = checked_pair(model, "short.bfc", fresh, SHORT, LONG)
        row = report["models"][key] = dict(
            baseline_binary_sha256=before, followup_binary_sha256=after,
            baseline_answer_sha256=base["answer_sha256"], followup_answer_sha256=fresh["answer_sha256"])
        results[model] = {}
        for codec in CODECS:
            encode = tiktoken.get_encoding(codec).encode_ordinary
            row[codec] = breakdown(encode, original, shortened, followup, expanded,
                                   base[codec], fresh[codec])
            results[model][codec] = dict(original=len(encode(original)), short=len(encode(shortened)))
    replay.write(replay.OUT / "signatures.json", results)
    replay.write(output, report)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
