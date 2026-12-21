"""Replay fresh short-signature answers against the frozen BAIFAI baseline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true")
    check = parser.parse_args().check_only
    baseline = json.loads((replay.HERE / "results.json").read_text())
    original = replay.TASK + replay.LANGS["baifai"]
    prompt = original.replace("fn f(I I I I)->I:", "fn f 4:")
    replay.OUT = replay.OUT / "signature-trial"
    replay.OUT.mkdir(parents=True, exist_ok=True)
    guest = hashlib.sha256(replay.GUEST.read_bytes()).hexdigest()
    if baseline["compiler_sha256"] != guest:
        raise RuntimeError("re-run the original comparison before pairing different compiler versions")
    controls = replay.sha(json.dumps([baseline["controls_sha256"], replay.VECTORS, prompt,
                                      (replay.HERE / "signature-trial.md").read_text(),
                                      replay.sha(Path(__file__).read_text())], sort_keys=True))
    result = dict(controls_sha256=controls, meter="visible_text", models={})
    if not check:
        import tiktoken
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(replay.ROOT / "target/tokenizer-cache"))
        if tiktoken.__version__ != baseline["tokenizer_version"]:
            raise RuntimeError("tokenizer mismatch")
    for model, arms in baseline["models"].items():
        base = arms["baifai"]
        if base["prompt_sha256"] != replay.sha(original):
            raise RuntimeError("changed baseline prompt")
        source = (replay.HERE / model.split("-")[-1] / "short.bfc").read_text().removesuffix("\n")
        with tempfile.TemporaryDirectory(dir=replay.OUT) as folder:
            try:
                row = replay.evaluate(Path(folder), "baifai", source, check)
            except (ValueError, subprocess.SubprocessError) as err:
                row = dict(outcome="failed", reason=str(err))
        row.update(repairs=0, prompt_sha256=replay.sha(prompt), answer_sha256=replay.sha(source))
        result["models"][model] = row
        if not check:
            for encoding in ("o200k_base", "cl100k_base"):
                encode = tiktoken.get_encoding(encoding).encode_ordinary
                inp, out = len(encode(prompt)), len(encode(source))
                row[encoding] = dict(input=inp, output=out, suffix_delta=inp-len(encode(replay.TASK)),
                                     visible_total=inp+out, delta=inp+out-base[encoding]["visible_total"])
                replay.compare(model, {"baseline": base, "short": row}, encoding, controls)
    replay.write(replay.OUT / ("checks.json" if check else "results.json"), result)
    print(json.dumps(result))
    if any(row["outcome"] != "passed" for row in result["models"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
