"""Retrospective syntax experiment. No new model turns or claims about learning."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import tiktoken

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "target/bench/os"
os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(ROOT / "target/tokenizer-cache"))
OUT.mkdir(parents=True, exist_ok=True)
results = {}
for model in ("astra", "sol"):
    original = (HERE / model / "answer.bfc").read_text().rstrip("\n")
    short = original.replace("(I I I I)->I:", " 4:")
    with tempfile.TemporaryDirectory(dir=OUT) as work:
        builds = []
        for source in [original, short]:
            Path(work, "source.bfc").write_text("!bf2 os_trial\n" + source)
            subprocess.run([ROOT / "target/release/baifai", "self-build", "source.bfc",
                            "output.bf", "--compiler", ROOT / "target/baifai/rebuilt.bf",
                            "--cross-check"], cwd=work, check=True, stdout=subprocess.PIPE)
            builds.append(Path(work, "output.bf").read_bytes())
        if builds[0] != builds[1]:
            raise ValueError("signature expansion changed guest output")
    results[model] = {}
    for name in ("o200k_base", "cl100k_base"):
        encode = tiktoken.get_encoding(name).encode_ordinary
        results[model][name] = dict(original=len(encode(original)), short=len(encode(short)))
print(json.dumps(results))
(OUT / "signatures.json").write_text(json.dumps(results, indent=2) + "\n")
