BAIFAI := target/release/baifai
SOURCE := compiler/compiler.bf2.json
OUT := target/baifai
PYTHON ?= $(if $(wildcard target/bench-env/bin/python),target/bench-env/bin/python,python3)
export BAIFAI_COMPILER := $(abspath $(OUT)/rebuilt.bf)

.PHONY: all host bootstrap rebuild verify bench bench-check os-bench os-bench-check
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
	$(PYTHON) evolution/check_build.py
	$(PYTHON) evolution/profiles.py

verify: host
	cargo fmt --check
	cargo clippy --locked --all-targets -- -D warnings
	cargo test --release --locked
	$(BAIFAI) bootstrap --seed examples/selfhost.bf --output-stage2 $(OUT)/compiler.bf --json
	$(MAKE) rebuild
	cmp $(OUT)/compiler.bf $(OUT)/rebuilt.bf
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
