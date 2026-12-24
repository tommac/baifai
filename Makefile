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

# The baifai command itself, all BAIFAI: toolchain/driver.bfc joins the parts with `!use`, and BAIFAI's own backend turns the one module into a
# program. No Rust, C compiler, assembler or linker takes part once CLI_SEED, the baifai that starts the build, is a program made here. The first
# stage is built by the seed; it then builds everything again, and both stages must be the same bytes. macOS on ARM64 only.
CLI := target/cli
CLI_SEED ?= $(BAIFAI)
CLI_BACKEND ?= target/dripstone/native
CLI_RUNTIME ?= target/dripstone/native_rt.bf
CLI_PARTS := bf2p bindgen_app cli_core compact ed25519 evolve verifier vm_host
CLI_BUILD = $(1) self-build $< $@ --compiler $(OUT)/rebuilt.bf --max-steps 9000000000 --json
.PHONY: zero
zero: $(CLI)/baifai

$(CLI)/baifai: $(CLI)/2/baifai
	for f in $(CLI_PARTS:=.bf) driver.bf baifai; do cmp $(CLI)/1/$$f $(CLI)/2/$$f || exit 1; done
	cp $< $@.new && mv $@.new $@
	$@ --version

$(CLI)/1/driver.bfc $(CLI)/2/driver.bfc: toolchain/driver.bfc $(OUT)/rebuilt.bf
	mkdir -p $(@D)
	cp $(OUT)/rebuilt.bf $(@D)/compiler.bf
	sed "s/@COMPILER@/$$(shasum -a 256 $(OUT)/rebuilt.bf | cut -c1-64)/" $< > $@

$(CLI_PARTS:%=$(CLI)/1/%.bf): $(CLI)/1/%.bf: toolchain/%.bfc $(CLI)/1/driver.bfc $(CLI_SEED)
	$(call CLI_BUILD,$(CLI_SEED))
$(CLI_PARTS:%=$(CLI)/2/%.bf): $(CLI)/2/%.bf: toolchain/%.bfc $(CLI)/2/driver.bfc $(CLI)/1/baifai
	$(call CLI_BUILD,$(CLI)/1/baifai)
# the verifier runs its test inputs on the machine of vm_host
$(CLI)/1/verifier.bf: $(CLI)/1/vm_host.bf
$(CLI)/2/verifier.bf: $(CLI)/2/vm_host.bf
$(CLI)/1/driver.bf: $(CLI)/1/driver.bfc $(CLI_PARTS:%=$(CLI)/1/%.bf)
	$(call CLI_BUILD,$(CLI_SEED))
$(CLI)/2/driver.bf: $(CLI)/2/driver.bfc $(CLI_PARTS:%=$(CLI)/2/%.bf)
	$(call CLI_BUILD,$(CLI)/1/baifai)

$(CLI)/1/baifai $(CLI)/2/baifai: %/baifai: %/driver.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@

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

# Dripstone (dripstone/README.md): the guest compiles it, BAIFAI's own C11 backend lowers it, and BAIFAI's stock host runs it.
# Needs target/release/baifai and $(OUT)/rebuilt.bf from `make rebuild`. Any guest failure or mismatch stops the build.
comma := ,
DRIP := target/dripstone
DRIP_CC := $(CC) -O2 -std=gnu11 -Iruntime
DRIP_LD := $(if $(filter Darwin,$(shell uname)),-Wl$(comma)-U$(comma)_bf_bridge_dispatch -Wl$(comma)-stack_size$(comma)0x20000000)
DRIP_HOST := runtime/baifai_shim.c runtime/baifai_rt.h runtime/baifai_fs.h
GUEST_BUILD = $(BAIFAI) self-build $(1) $(2) --cross-check --compiler $(OUT)/rebuilt.bf --json
.PHONY: dripstone dripstone-check dripstone-grade files-check
dripstone: $(DRIP)/dripstone

dripstone-check: $(DRIP)/dripstone $(DRIP)/fault $(DRIP)/check
	$(DRIP)/check

# The saved answers of bench/dripstone, run and graded again: first answers with a known verdict, then what the agents wrote.
SQLITE ?= $(firstword $(wildcard /usr/bin/sqlite3) sqlite3)
dripstone-grade: $(DRIP)/dripstone $(DRIP)/grade
	$(DRIP)/grade $(DRIP)/dripstone $(SQLITE) bench/dripstone bench/dripstone/known.json
	$(DRIP)/grade $(DRIP)/dripstone $(SQLITE) bench/dripstone bench/dripstone/results.json

# The fs.write effect on a real disk: its whole contract, every step killed or failed, and two processes racing for 10,000 names.
files-check: $(DRIP)/files $(DRIP)/files_fault
	BAIFAI_FS_FLUSH=os $(DRIP)/files

$(DRIP)/dripstone $(DRIP)/check: $(DRIP)/%: dripstone/%.bfc $(DRIP)/aot $(DRIP_HOST)
	$(call GUEST_BUILD,$<,$@.bf)
	$(BAIFAI) run $@.bf --max-steps 50000000 --no-cache --json
	$(DRIP)/aot --lib $@.bf bf_driver $@.c
	$(DRIP_CC) -Wall -Wextra runtime/baifai_shim.c $@.c $(DRIP_LD) -o $@

$(DRIP)/grade: bench/dripstone/grade.bfc $(DRIP)/aot $(DRIP_HOST)
	$(call GUEST_BUILD,$<,$@.bf)
	$(DRIP)/aot --lib $@.bf bf_driver $@.c
	$(DRIP_CC) -Wall -Wextra runtime/baifai_shim.c $@.c $(DRIP_LD) -o $@

$(DRIP)/files: tests/files.bfc $(DRIP)/aot $(DRIP_HOST)
	$(call GUEST_BUILD,$<,$@.bf)
	$(DRIP)/aot --lib $@.bf bf_driver $@.c
	$(DRIP_CC) -Wall -Wextra runtime/baifai_shim.c $@.c $(DRIP_LD) -o $@

# The same programs on a disk that can be told to fail, or to kill the process, at any one step.
$(DRIP)/fault: $(DRIP)/dripstone runtime/baifai_fault.h
	$(DRIP_CC) -DBF_FS_FAULT runtime/baifai_shim.c $<.c $(DRIP_LD) -o $@

$(DRIP)/files_fault: $(DRIP)/files runtime/baifai_fault.h
	$(DRIP_CC) -DBF_FS_FAULT runtime/baifai_shim.c $<.c $(DRIP_LD) -o $@

# The backend is built from tracked source and must reproduce itself: stage 2 and stage 3 output have to match.
$(DRIP)/aot: toolchain/c11_aot.bfc runtime/c11_aot_cli.c runtime/baifai_rt.h $(OUT)/rebuilt.bf
	mkdir -p $@0
	$(call GUEST_BUILD,$<,$@.bf)
	{ cat $<; echo; echo 'fn selfhost.compile_wire_to_bf(Bytes)->(+ S Bytes):(ok (str_to_bytes (@compile_bf_to_c11_library $$0 "bf_aot")?))'; } > $@0.bfc
	$(call GUEST_BUILD,$@0.bfc,$@0.bf)
	$(BAIFAI) bindgen $@0.bf --targets aot-compiler --out $@0
	$(DRIP_CC) -w -I$@0 $@0/*.c -o $@1
	$@1 $@.bf $@1.c
	$(DRIP_CC) -w runtime/c11_aot_cli.c $@1.c -o $@2
	$@2 --lib $@.bf bf_aot $@2.c
	$(DRIP_CC) -w runtime/c11_aot_cli.c $@2.c -o $@3
	$@3 --lib $@.bf bf_aot $@3.c
	cmp $@2.c $@3.c
	mv $@3 $@
