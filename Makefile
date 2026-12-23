BAIFAI := target/release/baifai
SOURCE := compiler/compiler.bf2.json
OUT := target/baifai
PYTHON ?= $(if $(wildcard target/bench-env/bin/python),target/bench-env/bin/python,python3)
export BAIFAI_COMPILER := $(abspath $(OUT)/rebuilt.bf)

.PHONY: all host bootstrap rebuild verify bench bench-check os-bench os-bench-check
all: rebuild

host:
	cargo build --release --locked

# Share one replay per rebuild, even when several benchmark goals are requested.
BENCH_GOALS := bench-all bench bench-check os-bench os-bench-check verified-bench verified-bench-check targets
.PHONY: bench-all
bench-all bench os-bench os-bench-check verified-bench: rebuild

# Explicit source-only bootstrap for independent reproducibility checks.
bootstrap: host
	$(BAIFAI) bootstrap --wire $(SOURCE) --output-stage2 $(OUT)/compiler.bf --json
	$(MAKE) rebuild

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
	$(PYTHON) -B evolution/products/run.py
	$(PYTHON) -B bench/after_build.py $(filter $(BENCH_GOALS),$(MAKECMDGOALS))

verify: rebuild
	cargo fmt --check
	cargo clippy --locked --all-targets -- -D warnings
	cargo test --release --locked
	$(BAIFAI) bootstrap --seed examples/selfhost.bf --output-stage2 $(OUT)/compiler.bf --json
	$(MAKE) rebuild
	cmp $(OUT)/compiler.bf $(OUT)/rebuilt.bf
	$(PYTHON) os/verify.py

ARM_PYTHON ?= python3
.PHONY: os os-vm os-check os-card
os: rebuild
	sh os/pi3/image.sh
	$(PYTHON) os/verify.py --image

os-vm: rebuild
	$(PYTHON) os/verify.py

os-check: os
	$(ARM_PYTHON) os/pi3/check.py

# Supply PI3_CARD_FLAGS=--fetch on the first build to cache pinned firmware.
os-card: os-check
	$(PYTHON) -B os/pi3/test_card.py
	$(PYTHON) -B os/pi3/card.py $(PI3_CARD_FLAGS)

OS_AWS_PYTHON ?= $(if $(wildcard target/os-env/bin/python),target/os-env/bin/python,$(ARM_PYTHON))
.PHONY: os-aws os-aws-disk os-aws-check os-aws-marketplace-check
os-aws: $(if $(wildcard $(OUT)/rebuilt.bf),,rebuild)
	PATH="$$HOME/.elan/bin:$$PATH" python3 -B os/aws/build.py

os-aws-disk: os-aws
	python3 -B os/aws/disk.py

os-aws-check: os-aws-disk
	$(OS_AWS_PYTHON) -B os/aws/check.py

os-aws-marketplace-check: os-aws-disk
	python3 -B os/aws/marketplace/publish.py --check-seller --render-changeset

# Additional gates need Lean and, for compiler replay, the BAIFAIProver checkout.
BAIFAI_PROVER ?= $(abspath $(if $(wildcard target/BAIFAIProver/.git),target/BAIFAIProver,../BAIFAIProver))
export BAIFAI_PROVER
NATIVE_SOURCE ?= experiments/pi3/kernel.bfc

.PHONY: semantics native native-check verified-bench verified-bench-check
semantics: rebuild
	$(PYTHON) -B verification/run.py
	PYTHONPATH="$(BAIFAI_PROVER)/tools" $(PYTHON) -B verification/test_passcheck.py
	$(PYTHON) -B verification/test_certificates.py

native: rebuild
	$(PYTHON) -B native/build.py "$(NATIVE_SOURCE)"

native-check: os
	sh experiments/pi3/build.sh
	$(PYTHON) -B native/test_validate.py
	$(PYTHON) -B native/prove.py target/pi3 --source experiments/pi3/kernel.bfc > target/pi3/native.json
	$(PYTHON) -B native/prove.py target/os --source target/os/kernel.bfc > target/os/native.json

verified-bench-check bench-check: rebuild
	$(PYTHON) -B bench/verified/test_replay.py


# Publication is a separate, reviewed step. Signing commands run this same
# pipeline themselves and never import a saved approval.
.PHONY: targets promotion-gate evolution-report
targets: rebuild
	$(PYTHON) -B evolution/metrics.py
	$(PYTHON) -B evolution/test_gate.py

promotion-gate: host
	$(BAIFAI) evolve gate --json

evolution-report: promotion-gate
	$(PYTHON) -B evolution/snapshot.py

# Evolve the OS, web server and database from measured needs (docs/EVOLUTION.md).
# Needs one earlier `make rebuild`. Builds each product, runs its checks and names its next step.
.PHONY: products
products:
	$(PYTHON) -B evolution/products/test_run.py
	$(PYTHON) -B evolution/products/run.py --full

.PHONY: standalone wbserver wb-linux wb-direct
standalone:
	$(PYTHON) -B native/standalone/test_compact.py
	$(PYTHON) -B native/standalone/build.py

wbserver: standalone
	$(PYTHON) -B baifaiWbServer/check.py

wb-linux:
	$(PYTHON) -B native/standalone/test_compact.py
	$(PYTHON) -B native/standalone/build.py --linux --race
	$(PYTHON) -B baifaiWbServer/check.py

# HTTP and TLS transport for the guest. No dependency on a running web server.
wb-direct: standalone
	cd baifaiWbServer/direct && go vet ./... && WB_TEST_SITE="$(abspath $(WB_TEST_SITE))" go test -count=1 ./...
	cd baifaiWbServer/direct && CGO_ENABLED=0 go build -trimpath -o ../../target/release/wb-direct .

.PHONY: wb-mcp
MCP_OUTPUT ?= target/baifai-mcp
wb-mcp: WB_TEST_SITE ?= target/website
wb-mcp: wb-direct
	$(PYTHON) -B baifaiWbServer/local_mcp.py --site "$(abspath $(WB_TEST_SITE))" "$(MCP_OUTPUT)"

# Checked BAIFAI policy and service loop, compiled ahead of time for Linux.
.PHONY: beacon-native
NATIVE_SITE ?= target/website
NATIVE_BUNDLE ?= target/native-bundle
beacon-native: standalone
	$(PYTHON) -B baifaiWbServer/package.py "$(NATIVE_SITE)" "$(NATIVE_BUNDLE)"
	$(PYTHON) -B native/linux/build.py "$(NATIVE_BUNDLE)"
