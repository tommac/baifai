"""Replay a single packed CAS rewrite. Count source only, including its layout."""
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
    parser.add_argument("--check-only", action="store_true", help="skip tokenization")
    check = parser.parse_args().check_only
    replay.OUT.mkdir(parents=True, exist_ok=True)
    baseline = json.loads((replay.HERE / "signature-results.json").read_text())["models"]
    if set(baseline) != {"gpt-6.2-astra", "gpt-6.2-sol"}:
        raise ValueError("expected both short-signature answers")
    if set(replay.VECTORS) != {"pick", "pages", "recover", "packet", "cas", "upgrade"} or sum(
        map(len, replay.VECTORS.values())
    ) != 896:
        raise ValueError("expected the complete six-primitive oracle")
    example = (replay.ROOT / "examples/packed.bfc").read_text().splitlines()
    layout, cas = [s for s in example if s.startswith(("packed Pair(", "fn cas "))]
    result = dict(experiment="retrospective_packed_cas", meter="visible_source_only",
                  compiler_sha256=hashlib.sha256(replay.GUEST.read_bytes()).hexdigest(),
                  cases={name: len(rows) for name, rows in replay.VECTORS.items()},
                  vectors_sha256=replay.sha(json.dumps(replay.VECTORS, sort_keys=True)),
                  models={})
    if not check:
        import tiktoken
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(replay.ROOT / "target/tokenizer-cache"))
        result["tokenizer_version"] = tiktoken.__version__
    passed = True
    for model, frozen in baseline.items():
        path = replay.HERE / model.split("-")[-1] / "short.bfc"
        src = path.read_text().removesuffix("\n")
        if replay.sha(src) != frozen["answer_sha256"]:
            raise ValueError(f"{path} no longer matches the recorded answer")
        original, = [s for s in src.splitlines() if s.startswith("fn cas ")]
        changed = src.replace(original, layout + "\n" + cas)
        rows = result["models"][model] = {}
        for arm, source in (("original", src), ("packed", changed)):
            with tempfile.TemporaryDirectory(dir=replay.OUT) as work:
                try:
                    row = replay.evaluate(Path(work), "baifai", source, check_only=True)
                except (subprocess.SubprocessError, ValueError) as err:
                    row = dict(outcome="failed", reason=str(err))
            passed &= row["outcome"] == "passed"
            row["source_sha256"] = replay.sha(source)
            rows[arm] = row
            if not check:
                for name in ("o200k_base", "cl100k_base"):
                    row[name] = len(tiktoken.get_encoding(name).encode_ordinary(source))
                    if arm == "original" and row[name] != frozen[name]["output"]:
                        raise ValueError(f"token count drift for {model} {name}")
    replay.write(replay.OUT / ("packed-checks.json" if check else "packed.json"), result)
    print(json.dumps(result))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
