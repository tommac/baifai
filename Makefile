BAIFAI := target/release/baifai
SOURCE := compiler/compiler.bf2.json
OUT := target/baifai
PYTHON ?= $(if $(wildcard target/bench-env/bin/python),target/bench-env/bin/python,python3)
export BAIFAI_COMPILER := $(abspath $(OUT)/rebuilt.bf)

.PHONY: all host bootstrap rebuild verify safety bench bench-check os-bench os-bench-check
all: rebuild

host:
	cargo build --release --locked

bench-check: rebuild
	$(PYTHON) bench/pilot.py --check-only

bench: rebuild
	$(PYTHON) bench/pilot.py

os-bench-check: rebuild
	$(PYTHON) bench/os/replay.py --check-only
	$(PYTHON) bench/os/followup.py --check-only

os-bench: rebuild
	$(PYTHON) bench/os/replay.py
	$(PYTHON) bench/os/shorten.py
	$(PYTHON) bench/os/followup.py

# Explicit source-only bootstrap for independent reproducibility checks.
bootstrap: host
	$(BAIFAI) bootstrap --wire $(SOURCE) --output-stage2 $(OUT)/compiler.bf --json

# On a cold checkout the archived guest also has to agree with Stage 0.
$(OUT)/compiler.bf: | host
	$(BAIFAI) bootstrap --seed examples/selfhost.bf --output-stage2 $@ --json

rebuild: host $(OUT)/compiler.bf
	$(BAIFAI) self-build $(SOURCE) $(OUT)/next.bf --compiler $(OUT)/compiler.bf --cross-check --json
	$(BAIFAI) self-build $(SOURCE) $(OUT)/rebuilt.bf --compiler $(OUT)/next.bf --cross-check --json
	cmp $(OUT)/next.bf $(OUT)/rebuilt.bf
	$(BAIFAI) run $(OUT)/rebuilt.bf --max-steps 50000000 --no-cache --json
	$(BAIFAI) replay-failures $(OUT)/rebuilt.bf evolution/regressions/type-arena.json --json
	$(PYTHON) evolution/check_build.py
	$(PYTHON) evolution/profiles.py

# Check a fresh guest against the independently pinned source and evidence.
safety: rebuild
	$(BAIFAI) verify $(OUT)/rebuilt.bf --safe-cfg --require-proven --builtin-only --no-cache --max-cases 256 --json > $(OUT)/safety.json
	$(BAIFAI) check $(OUT)/rebuilt.bf --strict-total --no-cache --json
	$(BAIFAI) build-total $(SOURCE) $(OUT)/compiler-total.bf --no-cache --json > $(OUT)/build-total.json
	$(BAIFAI) check $(OUT)/compiler-total.bf --strict-total --no-cache --json
	cmp evolution/compiler-safety.json $(OUT)/safety.json
	$(PYTHON) -B tools/check_cfg.py $(OUT)/safety.json --guest $(OUT)/rebuilt.bf --certified $(OUT)/compiler-total.bf
	$(PYTHON) -B tests/check_cfg.py $(OUT)/safety.json $(OUT)/rebuilt.bf $(OUT)/compiler-total.bf
	$(PYTHON) -B bench/test_provider_usage.py

verify: host
	cargo fmt --check
	cargo clippy --locked --all-targets -- -D warnings
	$(BAIFAI) bootstrap --seed examples/selfhost.bf --output-stage2 $(OUT)/compiler.bf --json
	$(MAKE) safety
	cmp $(OUT)/compiler.bf $(OUT)/rebuilt.bf
	cargo test --release --locked
	$(PYTHON) os/verify.py

ARM_PYTHON ?= python3
.PHONY: os os-vm os-check
os: rebuild
	sh os/pi3/image.sh
	$(PYTHON) os/verify.py --image

os-vm: rebuild
	$(PYTHON) os/verify.py

os-check: os
	$(ARM_PYTHON) os/pi3/check.py
