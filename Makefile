# Source-only bootstrap is the default. No tracked .bf compiler is required.
BAIFAI := target/release/baifai
SOURCE := compiler/compiler.bf2.json
OUT := target/baifai
PYTHON ?= $(if $(wildcard target/bench-env/bin/python),target/bench-env/bin/python,python3)

.PHONY: all host bootstrap rebuild verify bench bench-check
all: bootstrap

host:
	cargo build --release --locked

bench-check: host
	$(PYTHON) bench/pilot.py --check-only

bench: host
	$(PYTHON) bench/pilot.py

bootstrap: host
	$(BAIFAI) bootstrap --wire $(SOURCE) --output-stage2 $(OUT)/compiler.bf --json

# Requires a previous bootstrap. Only the BAIFAI compiler assembles these stages.
rebuild:
	$(BAIFAI) self-build $(SOURCE) $(OUT)/next.bf --compiler $(OUT)/compiler.bf --json
	$(BAIFAI) self-build $(SOURCE) $(OUT)/rebuilt.bf --compiler $(OUT)/next.bf --json
	cmp $(OUT)/next.bf $(OUT)/rebuilt.bf
	$(BAIFAI) run $(OUT)/rebuilt.bf --max-steps 50000000 --no-cache --json

verify: host
	cargo fmt --check
	cargo clippy --locked --all-targets -- -D warnings
	cargo test --release --locked
	$(BAIFAI) evolve quarantine --json
	$(BAIFAI) bootstrap --seed examples/selfhost.bf --output-stage2 $(OUT)/compiler.bf --json
	$(MAKE) rebuild
	cmp $(OUT)/compiler.bf $(OUT)/rebuilt.bf
