# The command that starts a build: the one of the last release (`make start`), or BAIFAI=PROGRAM, an earlier build.
START := target/start
BAIFAI := $(START)/baifai/bin/baifai
# The command for agents (docs/GUIDE.md), written in BAIFAI. `make rebuild` builds it on a Mac with Apple silicon, `make zero` on Linux on x86-64.
HERE := $(shell uname -sm | tr ' ' -)
COMMAND := target/cli/baifai
SOURCE := compiler/compiler.bf2.json
OUT := target/baifai
PYTHON ?= $(if $(wildcard target/bench-env/bin/python),target/bench-env/bin/python,python3)
export BAIFAI_COMPILER := $(abspath $(OUT)/rebuilt.bf)

.PHONY: all bootstrap rebuild verify bench bench-check os-bench os-bench-check
all: rebuild

# The two programs that start a build without an earlier build: `baifai` and its backend `native`, from the download of a release.
# `make start` puts them into target/start. toolchain/start.txt has the name of the release and the digests of both. They are compared here, while
# make reads this file, before any other goal that would start from them: no rule has to remember it, and -i or -k doesn't skip it. macOS on ARM64 only.
START_PIN := toolchain/start.txt
START_FROM ?= https://github.com/tommac/baifai/releases/download
STARTS := baifai/bin/baifai baifai/baifai/native
START_LIST = { head -n 1 $(abspath $(START_PIN)); cd $(1) && shasum -a 256 $(STARTS) || echo "a program is missing"; }
ifeq ($(BAIFAI),$(START)/baifai/bin/baifai)
NATIVE_SEED ?= $(START)/baifai/baifai/native
endif
ifneq ($(filter $(abspath $(START))/%,$(abspath $(BAIFAI) $(NATIVE_SEED) $(CLI_SEED) $(CLI_BACKEND))),)
ifneq ($(filter-out start start-pin cross,$(or $(MAKECMDGOALS),all)),)
ifneq ($(shell $(call START_LIST,$(START)) 2>/dev/null | cmp -s - $(START_PIN) && echo recorded),recorded)
$(error $(START) does not have the two programs that $(START_PIN) records. Run `make start` first)
endif
endif
endif
.PHONY: start start-pin
start: $(START_PIN)
	mkdir -p $(START)/new $(START)/baifai/bin $(START)/baifai/baifai
	$(call START_LIST,$(START)) 2>/dev/null | cmp -s - $< || { \
		curl -fsSL -o $(START)/new.tar.gz "$(START_FROM)/$$(head -n 1 $<)/baifai-$(HERE).tar.gz" && \
		tar xzf $(START)/new.tar.gz -C $(START)/new $(STARTS) && \
		{ $(call START_LIST,$(START)/new) | cmp - $< || { echo "the download has other programs than $< records" >&2; exit 1; }; } && \
		for f in $(STARTS); do mv $(START)/new/$$f $(START)/$$f || exit 1; done; }
	@echo "$(START) has the programs of $$(head -n 1 $<)"

$(START_PIN):
	@echo "$@ records no release with starting programs yet: name an earlier build with BAIFAI= and NATIVE_SEED=" >&2; exit 1

# Records the two programs of the download made here (`make download`) for the release that will have them. Commit it before GitHub builds the release:
# `make download-check` refuses the programs built there if they are not the same bytes.
start-pin:
	@test -n "$(RELEASE)" || { echo "name the release: make start-pin RELEASE=v2.1.0" >&2; exit 1; }
	{ echo "$(RELEASE)"; cd $(DOWNLOAD)/Darwin-arm64 && shasum -a 256 $(STARTS); } > $(DOWNLOAD)/start.txt
	cp $(DOWNLOAD)/start.txt $(START_PIN)

# Share one replay per rebuild, even when several benchmark goals are requested.
BENCH_GOALS := bench-all bench bench-check os-bench os-bench-check verified-bench verified-bench-check targets
.PHONY: bench-all
bench-all bench os-bench os-bench-check verified-bench: rebuild

# The last command written in Rust, from the tag v2.2.0, built outside this repository: the second command of the checks that compare two
# (tests/gate.py, writers-check, silent-check), until BAIFAI has a checker of its own design. Rust takes part only there.
CROSS_TAG := v2.2.0
CROSS_DIR ?= $(HOME)/.cache/baifai-cross/$(CROSS_TAG)
CROSS := $(CROSS_DIR)/target/release/baifai
.PHONY: cross
cross: $(CROSS)
$(CROSS):
	git rev-parse -q --verify $(CROSS_TAG)^{commit} >/dev/null || git fetch -q --depth 1 origin tag $(CROSS_TAG)
	rm -rf $(CROSS_DIR) && mkdir -p $(CROSS_DIR)
	git archive $(CROSS_TAG) | tar x -C $(CROSS_DIR)
	cargo build --release --locked --manifest-path $(CROSS_DIR)/Cargo.toml

# Explicit source-only bootstrap for independent reproducibility checks.
bootstrap:
	$(BAIFAI) bootstrap --wire $(SOURCE) --output-stage2 $(OUT)/compiler.bf --json
	$(MAKE) rebuild

# The archived first compiler (examples/selfhost.bf) has to make the same bytes too: `make verify`.
$(OUT)/compiler.bf:
	mkdir -p $(@D)
	$(BAIFAI) bootstrap --output-stage2 $@ --json

# Where there is none yet; `rebuild` makes it anew.
$(OUT)/rebuilt.bf: | $(if $(wildcard $(OUT)/rebuilt.bf),,$(OUT)/compiler.bf)
	$(BAIFAI) self-build $(SOURCE) $(OUT)/next.bf --compiler $(OUT)/compiler.bf --cross-check --json
	$(BAIFAI) self-build $(SOURCE) $@.new --compiler $(OUT)/next.bf --cross-check --json
	cmp $(OUT)/next.bf $@.new
	mv $@.new $@

rebuild: $(OUT)/compiler.bf
	$(BAIFAI) self-build $(SOURCE) $(OUT)/next.bf --compiler $(OUT)/compiler.bf --cross-check --json
	$(BAIFAI) self-build $(SOURCE) $(OUT)/again.bf --compiler $(OUT)/next.bf --cross-check --json
	cmp $(OUT)/next.bf $(OUT)/again.bf
	cmp -s $(OUT)/again.bf $(OUT)/rebuilt.bf && rm $(OUT)/again.bf || mv $(OUT)/again.bf $(OUT)/rebuilt.bf # the same compiler keeps its date, and so all that it built
	$(BAIFAI) run $(OUT)/rebuilt.bf --max-steps 50000000 --no-cache --json
	$(MAKE) zero self-proof
	$(MAKE) demands-check
	$(PYTHON) evolution/check_build.py
	$(PYTHON) evolution/profiles.py
	$(PYTHON) -B evolution/products/run.py
	$(PYTHON) -B lineage/lineage.py tip $(OUT)/rebuilt.bf
	$(PYTHON) -B tests/guide.py
	$(PYTHON) -B bench/after_build.py $(filter $(BENCH_GOALS),$(MAKECMDGOALS))

# The language guide (docs/GUIDE.md) must be true and complete for this compiler. rebuild runs this too.
.PHONY: guide guide-live
guide: $(if $(wildcard $(OUT)/rebuilt.bf),$(COMMAND),rebuild)
	$(PYTHON) -B tests/guide.py

# Does baifai.dev serve the guide of the newest release?
guide-live:
	$(PYTHON) -B tests/guide.py --live

# The ready-made download for one system, named as `uname -sm` names it: target/download/baifai-Darwin-arm64.tar.gz. The other one is
# `make download SYSTEM=Linux-x86_64`, made on the same Mac. It holds the command, the compiler that BAIFAI compiled itself, the guide and a first
# program. For macOS on ARM64 the backend is there too: a build from source starts with these two (`make start`). BAIFAI has no backend for
# other systems.
SYSTEM ?= $(HERE)
SHIPPED_Darwin-arm64 := target/cli/baifai
SHIPPED_Linux-x86_64 := target/cli/linux-x86_64/baifai
SHIPPED = $(or $(SHIPPED_$(SYSTEM)),$(error no download for $(SYSTEM): BAIFAI has no backend for it))
DOWNLOAD := target/download
PACK = $(DOWNLOAD)/$(SYSTEM)/baifai
WITH_BACKEND := $(filter Darwin-arm64,$(SYSTEM))
PACKED := $(addprefix baifai/,README.md GUIDE.md hello.bfc LICENSE LICENSES.txt bin/baifai baifai/compiler.bf $(if $(WITH_BACKEND),baifai/native))
AS_ROOT := $(if $(findstring bsdtar,$(shell tar --version)),--uid 0 --gid 0,--owner=0 --group=0) --numeric-owner
.PHONY: download download-command download-check
download: $(if $(wildcard $(OUT)/rebuilt.bf),,rebuild) download-command
	mkdir -p $(PACK)/baifai
	$(BAIFAI) self-build $(SOURCE) $(PACK)/baifai/compiler.bf --compiler $(OUT)/rebuilt.bf --cross-check --json
	cmp $(OUT)/rebuilt.bf $(PACK)/baifai/compiler.bf
	install -m 644 native/download/README.md docs/GUIDE.md website/examples/hello.bfc LICENSE $(PACK)/
	echo "This folder holds only BAIFAI's own work, under the licence in LICENSE. It includes no other software." > $(PACK)/LICENSES.txt
	chmod 644 $(PACK)/LICENSES.txt $(PACK)/baifai/compiler.bf
	COPYFILE_DISABLE=1 tar --no-xattrs $(AS_ROOT) --format ustar -czf $(DOWNLOAD)/baifai-$(SYSTEM).tar.gz \
		-C $(DOWNLOAD)/$(SYSTEM) $(PACKED)

download-command: zero $(if $(WITH_BACKEND),target/dripstone/native,zero-linux)
	mkdir -p $(PACK)/bin $(PACK)/baifai
	install -m 755 $(SHIPPED) $(PACK)/bin/baifai
	$(if $(WITH_BACKEND),install -m 755 target/dripstone/native $(PACK)/baifai/native)

# Unpack the download outside this repository and follow its README with only the system's own commands.
download-check: target/cli/2/transcript
	$(PYTHON) -B tests/download.py --part $(CLI)/2/transcript $(DOWNLOAD)/baifai-$(SYSTEM).tar.gz

# Everything that needs no other checkout. The archived first compiler has to make the same bytes of today's source, whose types are written out for it.
verify: rebuild cli-check
	$(PYTHON) -B verification/capture.py examples/selfhost.bf $(SOURCE) $(OUT)/from-seed --expand --same $(OUT)/rebuilt.bf
	$(PYTHON) -B tests/assembler.py $(COMMAND) $(OUT)/rebuilt.bf
	$(PYTHON) os/verify.py

# The baifai command itself, all BAIFAI: toolchain/driver.bfc joins the parts with `!use`, and BAIFAI's own backend turns the one module into a
# program. No C compiler, assembler or linker takes part. The first stage is built by CLI_SEED, the baifai that starts the build; it then builds
# everything again, and both stages must be the same bytes. For macOS on ARM64 and Linux on x86-64.
CLI := target/cli
CLI_SEED ?= $(BAIFAI)
ifeq ($(HERE),Linux-x86_64)
CLI_BACKEND ?= target/linux/native
CLI_RUNTIME ?= target/linux/native_linux.bf
endif
CLI_BACKEND ?= target/dripstone/native
CLI_RUNTIME ?= target/dripstone/native_rt.bf
CLI_PARTS := assembler bf2p bindgen_app cli_core compact ed25519 evolve part verifier vm_host why guide
# the parts built from toolchain/X.bfc as it is; guide.bfc gets docs/GUIDE.md in place of @GUIDE@ first
CLI_PLAIN := $(filter-out guide,$(CLI_PARTS))
# A program may do only what the backend is told here (docs/LANGUAGE.md, section 4). "files" stores the files that it returns, "proc" starts programs.
CLI_MAY := --allow fs.read,rand,files
CHECK_MAY := --allow fs.read,fs.write,proc,files
CLI_BUILD = $(1) self-build $< $@ --compiler $(OUT)/rebuilt.bf --max-steps 9000000000 --json
.PHONY: zero
zero: $(CLI)/baifai

# Each stage builds the very same short form, including its embedded modules. Link through
# that stage's guest command, which understands selective imports of recursive functions.
$(CLI)/1/short.bf $(CLI)/2/short.bf: $(CLI)/%/short.bf: target/short/short.bfc $(CLI)/%/baifai
	$(call CLI_BUILD,$(@D)/baifai)
$(CLI)/1/standalone.bfc $(CLI)/2/standalone.bfc: toolchain/standalone.bfc toolchain/short_lib.bfc
	mkdir -p $(@D)
	cp $< $@
	{ printf '%s' 'fn short_library()->S:(match (bytes_to_str b"'; xxd -p toolchain/short_lib.bfc | tr -d '\n'; echo '") ((_) "") ((s) s))'; } >> $@
$(CLI)/1/standalone.bf $(CLI)/2/standalone.bf: $(CLI)/%/standalone.bf: $(CLI)/%/standalone.bfc $(CLI)/%/driver.bf $(CLI)/%/short.bf $(CLI)/%/baifai
	$(call CLI_BUILD,$(@D)/baifai)
$(CLI)/1/standalone $(CLI)/2/standalone: $(CLI)/%/standalone: $(CLI)/%/standalone.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) $(CLI_MAY) $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@

$(CLI)/baifai: $(CLI)/2/standalone $(CLI)/1/standalone
	for f in $(CLI_PARTS:=.bf) driver.bf baifai short.bf standalone.bf standalone; do cmp $(CLI)/1/$$f $(CLI)/2/$$f || exit 1; done
	cp $< $@.new && mv $@.new $@
	$@ --version

$(CLI)/1/driver.bfc $(CLI)/2/driver.bfc: toolchain/driver.bfc $(OUT)/rebuilt.bf
	mkdir -p $(@D)
	cp $(OUT)/rebuilt.bf $(@D)/compiler.bf
	sed "s/@COMPILER@/$$(shasum -a 256 $(OUT)/rebuilt.bf | cut -c1-64)/" $< > $@

$(CLI_PLAIN:%=$(CLI)/1/%.bf): $(CLI)/1/%.bf: toolchain/%.bfc $(CLI)/1/driver.bfc $(CLI_SEED)
	$(call CLI_BUILD,$(CLI_SEED))
$(CLI_PLAIN:%=$(CLI)/2/%.bf): $(CLI)/2/%.bf: toolchain/%.bfc $(CLI)/2/driver.bfc $(CLI)/1/baifai
	$(call CLI_BUILD,$(CLI)/1/baifai)
$(CLI)/1/guide.bfc $(CLI)/2/guide.bfc: toolchain/guide.bfc docs/GUIDE.md
	mkdir -p $(@D)
	sed "s/@GUIDE@/$$(xxd -p docs/GUIDE.md | tr -d '\n')/" $< > $@
$(CLI)/1/guide.bf: $(CLI)/1/guide.bfc $(CLI)/1/driver.bfc $(CLI_SEED)
	$(call CLI_BUILD,$(CLI_SEED))
$(CLI)/2/guide.bf: $(CLI)/2/guide.bfc $(CLI)/2/driver.bfc $(CLI)/1/baifai
	$(call CLI_BUILD,$(CLI)/1/baifai)
# the assembler takes SHA-256 from ed25519, the verifier runs its test inputs on the machine of vm_host, why asks the verifier again, and
# bf2p takes from compact what it says about code in a comment
$(CLI)/1/bf2p.bf: $(CLI)/1/compact.bf
$(CLI)/2/bf2p.bf: $(CLI)/2/compact.bf
$(CLI)/1/assembler.bf: $(CLI)/1/ed25519.bf
$(CLI)/2/assembler.bf: $(CLI)/2/ed25519.bf
$(CLI)/1/verifier.bf: $(CLI)/1/vm_host.bf
$(CLI)/2/verifier.bf: $(CLI)/2/vm_host.bf
$(CLI)/1/why.bf: $(CLI)/1/verifier.bf
$(CLI)/2/why.bf: $(CLI)/2/verifier.bf
$(CLI)/1/driver.bf: $(CLI)/1/driver.bfc $(CLI_PARTS:%=$(CLI)/1/%.bf)
	$(call CLI_BUILD,$(CLI_SEED))
$(CLI)/2/driver.bf: $(CLI)/2/driver.bfc $(CLI_PARTS:%=$(CLI)/2/%.bf)
	$(call CLI_BUILD,$(CLI)/1/baifai)

$(CLI)/1/baifai $(CLI)/2/baifai: %/baifai: %/driver.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) $(CLI_MAY) $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@

.PHONY: guarantees guarantees-replay guarantees-faults guarantees-coverage guarantees-model guarantees-trial wrong-provers
# Preserve named self-proofs on both systems. The independent kernel test also runs before release.
.PHONY: self-proof self-proof-lean
silent-check: self-proof guarantees guarantees-faults
self-proof self-proof-lean: $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/self_proof.py $(CLI)/baifai $(OUT)/rebuilt.bf $(if $(filter self-proof-lean,$@),--lean)
guarantees guarantees-replay: $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/guarantees.py $(CLI)/baifai $(OUT)/rebuilt.bf $(if $(filter guarantees-replay,$@),--replay)
	@$(PYTHON) -B tests/guarantee_continuity.py $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/guarantee_callers.py $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/guarantee_guards.py $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/guarantee_literal_branches.py $(CLI)/baifai $(OUT)/rebuilt.bf
guarantees-faults: $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/guarantee_faults.py $(CLI)/baifai $(OUT)/rebuilt.bf
# 20 provers with one rule broken, each built and shown the stored controls
wrong-provers: $(CLI)/baifai $(OUT)/rebuilt.bf $(NATIVE)
	@$(PYTHON) -B tests/wrong_provers.py $(CLI)/baifai $(OUT)/rebuilt.bf $(DRIP)/native $(DRIP)/native_rt.bf
guarantees-coverage: $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/guarantee_coverage.py $(CLI)/baifai $(OUT)/rebuilt.bf
guarantees-trial: $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/guarantee_trial.py $(CLI)/baifai $(OUT)/rebuilt.bf
# This development model has a separate source pin from the released Prover.
BAIFAI_MODEL ?= ../BAIFAIProver
# Opt-in, independently pinned VM from the tail-call branch. This never
# grants credit for the 2.3.1 invocation and control proofs below.
VM_TAIL_SOURCE ?= toolchain/vm_host.bfc
.PHONY: vm-tail-post vm-tail-loader
vm-tail-post: $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/vm_tail_post.py $(CLI)/baifai $(OUT)/rebuilt.bf "$(VM_TAIL_SOURCE)"
vm-tail-loader: $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/vm_loader.py $(CLI)/baifai $(OUT)/rebuilt.bf "$(BAIFAI_MODEL)" --vm-2.3.2 "$(VM_TAIL_SOURCE)"

.PHONY: proof-pilots vm-refinement vm-tail-refinement
vm-tail-refinement: $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/vm_refinement.py $(CLI)/baifai $(OUT)/rebuilt.bf "$(BAIFAI_MODEL)" "$(BAIFAI_PROVER)" --vm-2.3.2
vm-refinement: $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/vm_refinement.py $(CLI)/baifai $(OUT)/rebuilt.bf "$(BAIFAI_MODEL)" "$(BAIFAI_PROVER)"
proof-pilots: vm-tail-refinement
	@$(PYTHON) -B tests/guarantee_library_results.py $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/guest_division_results.py $(CLI)/baifai $(OUT)/rebuilt.bf "$(BAIFAI_PROVER)"
guarantees-model: $(CLI)/baifai $(OUT)/rebuilt.bf
	@$(PYTHON) -B tests/guarantee_model.py $(CLI)/baifai $(OUT)/rebuilt.bf "$(BAIFAI_MODEL)"

# What the command answers when something is wrong: the cases of tests/replies.txt, then random values and damaged files. The test program links the
# parts of the command that make its replies. Then faults planted in a copy of the repository, which `evolve quarantine` has to find,
# and programs that a build must not start from.
.PHONY: cli-check
cli-check: $(CLI)/2/replies $(CLI)/baifai
	BAIFAI_COMPILER=$(abspath $(OUT)/rebuilt.bf) $< $(abspath $(CLI)/baifai) tests/replies.txt
	$(PYTHON) -B tests/quarantine.py $(CLI)/baifai $(OUT)/rebuilt.bf
	$(PYTHON) -B tests/start.py
$(CLI)/2/replies.bf: tests/replies.bfc $(CLI)/2/driver.bf $(CLI)/2/baifai
	$(call CLI_BUILD,$(CLI)/2/baifai)
$(CLI)/2/replies: $(CLI)/2/replies.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) $(CHECK_MAY) $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@

# The tests inside the parts of the command. Building a part does not run them.
.PHONY: parts-check
cli-check: parts-check
parts-check: $(CLI)/baifai $(CLI_PARTS:%=$(CLI)/2/%.bf)
	for p in $(CLI_PARTS); do echo "$$p:"; BAIFAI_COMPILER=$(abspath $(OUT)/rebuilt.bf) $< run $(CLI)/2/$$p.bf --max-steps 3000000000 || exit 1; done

# No confirmed edit gets lost: 20 processes that change one module at a time, with both commands, for WRITERS rounds, and a disk that fails, a process
# that is killed or another writer at every single step. WRITERS=10 stands for 1,000 edits.
WRITERS ?= 3
.PHONY: writers-check
cli-check: writers-check
writers-check: $(CLI)/2/writers $(CLI)/2/fault $(CLI)/baifai $(CROSS)
	BAIFAI_COMPILER=$(abspath $(OUT)/rebuilt.bf) $< $(WRITERS) $(abspath $(CLI)/2/fault) $(CROSS) $(abspath $(CLI)/baifai)
$(CLI)/2/writers.bf: tests/writers.bfc $(CLI)/2/baifai
	$(call CLI_BUILD,$(CLI)/2/baifai)
$(CLI)/2/writers: $(CLI)/2/writers.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) $(CHECK_MAY) $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@
$(CLI)/2/fault: $(CLI)/2/driver.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) --fault $(CLI_MAY) $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@

# A native program does what it was granted when it was built, and nothing else: small programs, each built with several permissions and run.
.PHONY: grants-check
cli-check: grants-check
grants-check: $(CLI)/2/grants $(CLI)/baifai $(CLI_BACKEND) $(CLI_RUNTIME)
	BAIFAI_COMPILER=$(abspath $(OUT)/rebuilt.bf) $< $(abspath $(CLI_BACKEND)) $(abspath $(CLI_RUNTIME)) $(abspath $(CLI)/baifai)
$(CLI)/2/grants.bf: tests/grants.bfc $(CLI)/2/baifai
	$(call CLI_BUILD,$(CLI)/2/baifai)
$(CLI)/2/grants: $(CLI)/2/grants.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) --allow fs.read,fs.write,proc $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@

# Faults that once passed without a word: written-down sessions that both commands have to repeat, and native programs beside the interpreter.
.PHONY: silent-check
cli-check: silent-check
silent-check: tail-vm-check tail-native-check
.PHONY: tail-check tail-vm-check tail-native-check tail-wasm-check
tail-check: tail-vm-check tail-native-check tail-wasm-check
tail-vm-check: $(CLI)/baifai $(OUT)/rebuilt.bf
	$(PYTHON) -B tests/tail_vm.py $(CLI)/baifai
tail-native-check: $(CLI)/baifai $(CLI_BACKEND) $(CLI_RUNTIME)
	$(PYTHON) -B tests/tail_native.py --baifai $(CLI)/baifai --backend $(CLI_BACKEND) --runtime $(CLI_RUNTIME)
tail-wasm-check: $(CLI)/baifai $(OUT)/rebuilt.bf
	BAIFAI_BIN=$(abspath $(CLI)/baifai) node native/wasm/test_tail.mjs

silent-check: $(CLI)/2/transcript $(CLI)/baifai $(CROSS) $(CLI_BACKEND) $(CLI_RUNTIME)
	BAIFAI_COMPILER=$(abspath $(OUT)/rebuilt.bf) $< $(wildcard tests/silent*.txt) -- $(CROSS) $(abspath $(CLI)/baifai)
	BAIFAI_COMPILER=$(abspath $(OUT)/rebuilt.bf) N=$(abspath $(CLI_BACKEND)) R=$(abspath $(CLI_RUNTIME)) FROZEN=$(abspath $(CROSS)) $< tests/newer.txt tests/native.txt tests/part.txt $(if $(filter Darwin-arm64,$(HERE)),tests/native-mac.txt) -- $(abspath $(CLI)/baifai)
$(CLI)/2/transcript.bf: tests/transcript.bfc $(CLI)/2/baifai
	$(call CLI_BUILD,$(CLI)/2/baifai)
$(CLI)/2/transcript: $(CLI)/2/transcript.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) --allow fs.read,fs.write,proc $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@

# What agents ask of the language, each demand once: evolution/demands.bfc runs the small programs in evolution/demands, works out which demands are met and
# writes evolution/DEMANDS.md, with the one to build next at its top. `make demand NAME=loops` runs those of one demand. `make demands-count` counts again what
# each demand would have touched, in about ten minutes; it needs the code library in BAIFAI_LIBRARY_REPO.
.PHONY: demands demand demands-check demands-count
RUN_DEMANDS = BAIFAI=$(CLI)/baifai BAIFAI_BACKEND=$(CLI_BACKEND) BAIFAI_RUNTIME=$(CLI_RUNTIME) BAIFAI_COMPILER=$(OUT)/rebuilt.bf $(CLI)/2/demands
demands demand demands-check demands-count: $(CLI)/2/demands $(CLI)/baifai
demands:
	$(RUN_DEMANDS) write
demands-check:
	$(RUN_DEMANDS) check
demand:
	$(RUN_DEMANDS) run $(NAME)
demands-count:
	$(RUN_DEMANDS) count $(BAIFAI_LIBRARY_REPO)
$(CLI)/2/demands.bf: evolution/demands.bfc $(CLI)/2/driver.bf $(CLI)/2/transcript.bf $(CLI)/2/baifai
	$(call CLI_BUILD,$(CLI)/2/baifai)
$(CLI)/2/demands: $(CLI)/2/demands.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) --allow fs.read,fs.write,files,proc $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@

# Signs the population ledger once the promotion checks have passed (evolution/promote.bfc says how): make promote ARGS='score --receipts DIR --signing-key FILE'
.PHONY: promote promote-check meta-promote-check
promote: $(CLI)/2/promote $(CLI)/baifai
	$< $(ARGS)
$(CLI)/2/promote.bfc: evolution/promote.bfc evolution/gate.py evolution/prover.lock $(CLI)/2/driver.bf
	sed "s/@GATE@/$$(shasum -a 256 evolution/gate.py | cut -c1-64)/; s/@PROVER@/$$(cat evolution/prover.lock)/" $< > $@
$(CLI)/2/promote.bf: $(CLI)/2/promote.bfc $(CLI)/2/baifai
	$(call CLI_BUILD,$(CLI)/2/baifai)
$(CLI)/2/promote: $(CLI)/2/promote.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) --allow fs.read,files,proc $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@
cli-check: promote-check
promote-check: $(CLI)/baifai $(CLI_BACKEND) $(CLI_RUNTIME)
	$(PYTHON) -B tests/promote.py $(CLI)/2 $(CLI_BACKEND) $(CLI_RUNTIME)
# The real `evolve meta promote`, in a copy of what it reads: it refuses the language's 65 core opcodes and writes nothing.
cli-check: meta-promote-check
meta-promote-check: $(CLI)/baifai
	$(PYTHON) -B tests/meta_promote.py $(CLI)/baifai $(OUT)/rebuilt.bf

# May HEAD be released as VERSION? It may when the decisions in evolution/releases/VERSION.txt are complete and true (docs/EVOLUTION.md, "What gets
# built"). LAST is the commit of the newest release on GitHub. A tag in this checkout can be stale, so there is no default.
# `make release-numbers LAST=...` only shows the numbers, whenever you want to know where the work went.
.PHONY: release-check release-numbers steer-check
DEMANDS ?= $(OUT)/demands.txt
release-check: $(CLI)/2/steer $(DEMANDS)
	@test -n "$(VERSION)" -a -n "$(LAST)" || { echo "make release-check VERSION=2.4.0 LAST=the commit of the last release"; exit 1; }
	@$< release $(VERSION) $(LAST) $(DEMANDS)
release-numbers: $(CLI)/2/steer
	@$< numbers $(LAST)
# what the list of demands says now, with every program of it run again
.PHONY: $(OUT)/demands.txt
$(OUT)/demands.txt: $(CLI)/2/demands $(CLI)/baifai
	@$(RUN_DEMANDS) list > $@.new && mv $@.new $@
$(CLI)/2/steer.bf: evolution/steer.bfc $(CLI)/2/baifai
	$(call CLI_BUILD,$(CLI)/2/baifai)
$(CLI)/2/steer: $(CLI)/2/steer.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) --allow fs.read,proc $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@
cli-check: steer-check
steer-check: $(CLI)/2/steer $(CLI)/baifai
	$(CLI)/baifai run $(CLI)/2/steer.bf --max-steps 3000000
	$(PYTHON) -B tests/steer.py $<

# The same command for Linux on x86-64, a static program, from the same module. toolchain/native_x86.bfc writes it; it takes all but the
# instructions from toolchain/native.bfc (CLI_LOWERING, compiled). toolchain/native_linux.bfc is the runtime with the system calls of Linux.
CLI_LOWERING ?= target/dripstone/native.bf
CLI_X86 := $(CLI)/linux-x86_64
.PHONY: zero-linux
zero-linux: $(CLI_X86)/baifai $(CLI_X86)/transcript $(CLI_X86)/native
$(CLI_X86)/native_x86.bf: toolchain/native_x86.bfc $(CLI_LOWERING) $(CLI)/baifai
	mkdir -p $(@D) && cp $(CLI_LOWERING) $(@D)/native.bf && cp $< $(@D)/native_x86.bfc
	$(CLI)/baifai self-build $(@D)/native_x86.bfc $@ --compiler $(OUT)/rebuilt.bf --json
$(CLI_X86)/native_linux.bf: toolchain/native_linux.bfc $(CLI_RUNTIME) $(CLI)/baifai
	mkdir -p $(@D) && cp $(CLI_RUNTIME) $(@D)/native_rt.bf && cp $< $(@D)/native_linux.bfc
	$(CLI)/baifai self-build $(@D)/native_linux.bfc $@ --compiler $(OUT)/rebuilt.bf --json
$(CLI_X86)/native_x86: $(CLI_X86)/native_x86.bf $(CLI_BACKEND) $(CLI_RUNTIME)
	$(CLI_BACKEND) --allow fs.read,files $< $(CLI_RUNTIME) $@.new && chmod +x $@.new && mv $@.new $@
$(CLI_X86)/baifai: $(CLI)/2/standalone.bf $(CLI_X86)/native_x86 $(CLI_X86)/native_linux.bf
	$(CLI_X86)/native_x86 $(CLI_MAY) $< $(CLI_X86)/native_linux.bf $@.new && chmod +x $@.new && mv $@.new $@
# The backend as a program for Linux: the bytes that `make zero` makes there.
$(CLI_X86)/native: $(CLI_X86)/native_x86.bf $(CLI_X86)/native_x86 $(CLI_X86)/native_linux.bf
	$(CLI_X86)/native_x86 --allow fs.read,files $< $(CLI_X86)/native_linux.bf $@.new && chmod +x $@.new && mv $@.new $@
# It replays the stored sessions of silent-check there.
$(CLI_X86)/transcript: $(CLI)/2/transcript.bf $(CLI_X86)/native_x86 $(CLI_X86)/native_linux.bf
	$(CLI_X86)/native_x86 --allow fs.read,fs.write,proc $< $(CLI_X86)/native_linux.bf $@.new && chmod +x $@.new && mv $@.new $@

# Every check there is, before a commit goes to GitHub's main: `make gate` here, `make gate-linux` on GitHub's machines, from a test branch. After
# `make gate-on`, git refuses to push a commit to main that hasn't passed both. tests/gate.py has the parts.
.PHONY: gate gate-linux gate-on
gate:
	$(PYTHON) -B tests/gate.py
gate-linux:
	$(PYTHON) -B tests/gate.py --linux
gate-on:
	git config core.hooksPath .githooks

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

# Check every compiler version back to the first (lineage/README.md). STEP="2 3" checks only those.
# A rebuild refuses a compiler that isn't recorded. lineage-add NOTE="what changed and why" records it.
.PHONY: lineage lineage-add lineage-test
lineage: $(OUT)/rebuilt.bf $(COMMAND)
	$(PYTHON) -B lineage/lineage.py check $(STEP)

lineage-add: $(OUT)/rebuilt.bf $(COMMAND)
	$(PYTHON) -B lineage/lineage.py add "$$NOTE"

lineage-test: $(OUT)/rebuilt.bf $(COMMAND)
	$(PYTHON) -B lineage/test_lineage.py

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

promotion-gate: $(CLI)/2/promote $(CLI)/baifai
	$< gate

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

# Dripstone (dripstone/README.md): the guest compiles it, and BAIFAI's own backend (toolchain/native.bfc) turns the result and BAIFAI's own
# runtime (toolchain/native_rt.bfc) into a program. No C compiler, assembler or linker takes part. It writes programs for macOS on ARM64 only.
# Needs $(BAIFAI) and $(OUT)/rebuilt.bf from `make rebuild`. Any guest failure or mismatch stops the build.
DRIP := target/dripstone
NATIVE := $(DRIP)/native $(DRIP)/native_rt.bf
GUEST_BUILD = $(BAIFAI) self-build $(1) $(2) --cross-check --compiler $(OUT)/rebuilt.bf --max-steps 9000000000 --json
NATIVE_BUILD = $(DRIP)/native $(1) $(2) $(DRIP)/native_rt.bf $@.new && chmod +x $@.new && mv $@.new $@
# What each program may do. A program that isn't listed only computes and prints.
MAY_dripstone := --allow fs.read,fs.write,clock,proc
MAY_check := --allow fs.read,clock,proc
MAY_grade := --allow fs.read,proc,files
MAY_files := --allow fs.read,fs.write,proc,files
MAY_native_test := --allow fs.read,proc
MAY_short := --allow fs.read,files
.PHONY: dripstone dripstone-check dripstone-grade files-check backend-check
dripstone: $(DRIP)/dripstone

dripstone-check: $(DRIP)/dripstone $(DRIP)/fault $(DRIP)/check
	$(DRIP)/check

# The saved answers of bench/dripstone, run and graded again: first answers with a known verdict, then what the agents wrote.
SQLITE ?= $(firstword $(wildcard /usr/bin/sqlite3) sqlite3)
dripstone-grade: $(DRIP)/dripstone $(DRIP)/grade
	$(DRIP)/grade $(DRIP)/dripstone $(SQLITE) bench/dripstone bench/dripstone/known.json
	$(DRIP)/grade $(DRIP)/dripstone $(SQLITE) bench/dripstone bench/dripstone/results.json
	$(DRIP)/grade $(DRIP)/dripstone $(SQLITE) bench/dripstone bench/dripstone/results-2.json
	$(DRIP)/grade $(DRIP)/dripstone $(SQLITE) bench/dripstone bench/dripstone/results-3.json
	$(DRIP)/grade $(DRIP)/dripstone $(SQLITE) bench/dripstone bench/dripstone/results-4.json

# The fs.write effect on a real disk: its whole contract, every step killed or failed, and two processes racing for 10,000 names.
files-check: $(DRIP)/files $(DRIP)/files_fault
	BAIFAI_FS_FLUSH=os $(DRIP)/files

# The backend and runtime: the answers the virtual machine gives, every trap, deep recursion and memory collected many times over.
# The hand-tuned routines must give what the plain functions give in 8,000 random cases, every one of them must be in use in the database (one that no
# longer matches its function by content is left out), maps must agree with sorted lists, and old versions of lists must stay as they were, also when
# little memory makes the collector run all the time.
TUNED_PARTS := 0 2000 4000 6000
backend-check: $(DRIP)/native_test $(DRIP)/tuned $(DRIP)/tuned_plain $(DRIP)/maps $(DRIP)/versions $(DRIP)/dripstone
	$(DRIP)/native_test
	for i in $(TUNED_PARTS); do { $(DRIP)/tuned $$i $$((i+2000)) > $(DRIP)/tuned.$$i.out; $(DRIP)/tuned_plain $$i $$((i+2000)) > $(DRIP)/plain.$$i.out; } & done; wait
	for i in $(TUNED_PARTS); do test "$$(wc -l < $(DRIP)/plain.$$i.out)" -eq 2000 && cmp $(DRIP)/tuned.$$i.out $(DRIP)/plain.$$i.out || exit 1; done
	$(DRIP)/native --names $(DRIP)/dripstone.bf $(DRIP)/native_rt.bf $(DRIP)/dripstone.names
	@for f in $$(sed -n 's/^fn tuned\.\([A-Za-z0-9_]*\).*/\1/p' toolchain/native_rt.bfc); do ! grep -q " app\.$$f$$" $(DRIP)/dripstone.names || { echo "tuned.$$f no longer matches the function $$f"; exit 1; }; done
	$(DRIP)/maps 0 10
	$(DRIP)/versions 0 40 > $(DRIP)/versions.out
	BAIFAI_MAX_MEMORY=26 $(DRIP)/versions 0 40 > $(DRIP)/versions.26.out && cmp $(DRIP)/versions.out $(DRIP)/versions.26.out

$(DRIP)/dripstone.bf $(DRIP)/check.bf: $(DRIP)/%.bf: dripstone/%.bfc
$(DRIP)/grade.bf: bench/dripstone/grade.bfc
$(DRIP)/files.bf: tests/files.bfc
$(DRIP)/native_test.bf: tests/native.bfc
$(DRIP)/tuned.bf $(DRIP)/maps.bf $(DRIP)/versions.bf: $(DRIP)/%.bf: tests/%.bfc
$(DRIP)/native.bf $(DRIP)/native_rt.bf: $(DRIP)/%.bf: toolchain/%.bfc
$(DRIP)/dripstone.bf $(DRIP)/check.bf $(DRIP)/grade.bf $(DRIP)/files.bf $(DRIP)/native_test.bf $(DRIP)/tuned.bf $(DRIP)/maps.bf $(DRIP)/versions.bf $(DRIP)/native.bf $(DRIP)/native_rt.bf: $(OUT)/rebuilt.bf
	mkdir -p $(DRIP)
	$(call GUEST_BUILD,$(filter %.bfc,$^),$@.new)
	$(BAIFAI) run $@.new --max-steps 1000000000 --max-depth 1000 --no-cache --json
	mv $@.new $@

$(DRIP)/dripstone $(DRIP)/check $(DRIP)/grade $(DRIP)/files $(DRIP)/native_test $(DRIP)/tuned $(DRIP)/maps $(DRIP)/versions: $(DRIP)/%: $(DRIP)/%.bf $(NATIVE)
	$(call NATIVE_BUILD,$(MAY_$*),$<)

# The compiler for the short form (bench/complex/RESULTS-short.md), built by the guest like the programs above.
SHORT := target/short
.PHONY: short short-check short-run
short: $(SHORT)/short
# The compiler works out written patterns with the library's own functions, so the library stands behind it, without its header and tests.
# Behind that stands what runs a program whose types can't be found beforehand, and the modules that such a program may use as texts: they are written in the short form themselves.
MODULES := $(sort $(wildcard toolchain/python/*.b))
$(SHORT)/short.bfc: toolchain/short.bfc toolchain/short_lib.bfc toolchain/short_free.bfc $(MODULES)
	mkdir -p $(SHORT)
	{ cat toolchain/short.bfc; sed -e 1d -e '/^;;;/,$$d' toolchain/short_lib.bfc; sed 1d toolchain/short_free.bfc; } > $@.new
	printf '%s\n' 'fn p_text(S)->S:(case $$0' >> $@.new
	for m in $(MODULES); do printf '("%s" "\\n' $$(basename $$m .b) >> $@.new; sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' $$m >> $@.new; echo '")' >> $@.new; done
	echo '(_ ""))' >> $@.new
	mv $@.new $@
$(SHORT)/short_lib.bfc: toolchain/short_lib.bfc
	mkdir -p $(SHORT)
	cp $< $@
$(SHORT)/short.bf $(SHORT)/short_lib.bf: $(SHORT)/%.bf: $(SHORT)/%.bfc $(OUT)/rebuilt.bf
	$(call GUEST_BUILD,$<,$@.new)
	$(BAIFAI) run $@.new --max-steps 1000000000 --max-depth 1000 --no-cache --json
	mv $@.new $@
$(SHORT)/short: $(SHORT)/short.bf $(NATIVE)
	$(call NATIVE_BUILD,$(MAY_short),$<)
short-check: $(SHORT)/short $(SHORT)/short_lib.bf $(filter target/cli/baifai,$(COMMAND))
	BAIFAI=$(COMMAND) NATIVE=$(DRIP)/native NATIVE_RT=$(DRIP)/native_rt.bf BAIFAI_COMPILER=$(OUT)/rebuilt.bf $(PYTHON) -B bench/complex/short/check.py
	$(PYTHON) -B tests/short_standalone.py $(COMMAND) $(SHORT)/short
# Random programs and single calls whose answers Python itself gives. They speak of Python as 3.13 and 3.14 have it, and `python3` may be older.
CPYTHON ?= $(or $(firstword $(shell command -v python3.14 python3.13 /opt/homebrew/bin/python3.14 /opt/homebrew/bin/python3.13)),python3)
.PHONY: pythons-check
pythons-check: $(SHORT)/short $(SHORT)/short_lib.bf $(filter target/cli/baifai,$(COMMAND))
	$(CPYTHON) -B tests/pythons.py -n 200 --jobs 5
	$(CPYTHON) -B tests/python_calls.py -n 8 --jobs 5
# Compile one program in the short form, make up calls of its functions and print what they give, and what its `show` lines ask for, if it has any:
# make short-run FILE=shop.b
short-run: $(SHORT)/short $(SHORT)/short_lib.bf $(filter target/cli/baifai,$(COMMAND))
	@BAIFAI=$(COMMAND) SHORT=$(SHORT)/short SHORT_LIB=toolchain/short_lib.bfc NATIVE=$(DRIP)/native NATIVE_RT=$(DRIP)/native_rt.bf BAIFAI_COMPILER=$(OUT)/rebuilt.bf python3 -B bench/complex/short/b.py "$(FILE)"

# The same programs on a disk that can be told to fail, or to kill the process, at any one step.
$(DRIP)/fault: $(DRIP)/dripstone.bf $(NATIVE)
	$(call NATIVE_BUILD,--fault $(MAY_dripstone),$<)

$(DRIP)/tuned_plain: $(DRIP)/tuned.bf $(NATIVE)
	$(call NATIVE_BUILD,--plain,$<)

$(DRIP)/files_fault: $(DRIP)/files.bf $(NATIVE)
	$(call NATIVE_BUILD,--fault $(MAY_files),$<)

# How a backend comes about: the two modules in hexadecimal, for the text of native_boot.bfc; the machine that runs it, and the program it prints;
# and that this program writes itself again.
BOOT_HEX = { printf 's/@APP@/'; xxd -p $(1) | tr -d '\n'; printf '/\ns/@RUNTIME@/'; xxd -p $(2) | tr -d '\n'; printf '/\n'; } > $@0.sed
define BOOT
	ulimit -s 65520; $(call GUEST_BUILD,$@0.bfc,$@0.bf)
	ulimit -s 65520; $(BAIFAI) run $@0.bf --allow-io --max-depth 1000000 --max-steps 20000000000 --no-cache --json > $@0.json
	tr ',' '\n' < $@0.json | sed -n 's/^"output":"\([0-9a-f][0-9a-f]*\).*/\1/p' | fold -w 64 | xxd -r -p > $@1
endef
define BOOTED
	chmod +x $@1
	$@1 --allow fs.read,files $(1) $(2) $@2
	cmp $@1 $@2
	mv $@1 $@
endef
# The backend is built from tracked source: BAIFAI's virtual machine runs it on itself, and the program that comes out must write the same program.
# With NATIVE_SEED, an earlier backend, that one writes the first program: the machine of the command in BAIFAI needs more than 3 GB of memory here.
# The backend of release 2.1.0 does not know --allow yet, so it is asked again without.
$(DRIP)/native: $(DRIP)/native.bf $(DRIP)/native_rt.bf toolchain/native.bfc toolchain/native_boot.bfc
	@test "$$(uname -sm)" = "Darwin arm64" || { echo "toolchain/native.bfc writes programs for macOS on ARM64 only" >&2; exit 1; }
ifdef NATIVE_SEED
	$(NATIVE_SEED) --allow fs.read,files $(DRIP)/native.bf $(DRIP)/native_rt.bf $@0 || $(NATIVE_SEED) $(DRIP)/native.bf $(DRIP)/native_rt.bf $@0
	chmod +x $@0
	$@0 --allow fs.read,files $(DRIP)/native.bf $(DRIP)/native_rt.bf $@1
else
	$(call BOOT_HEX,$(DRIP)/native.bf,$(DRIP)/native_rt.bf)
	{ cat toolchain/native.bfc; sed -f $@0.sed toolchain/native_boot.bfc; } > $@0.bfc
	$(BOOT)
endif
	$(call BOOTED,$(DRIP)/native.bf,$(DRIP)/native_rt.bf)

# The same for Linux on x86-64 (toolchain/native_x86.bfc), on such a machine. `make zero` needs nothing else there: no Mac takes part.
LINUX := target/linux
$(LINUX)/native.bf $(LINUX)/native_rt.bf: $(LINUX)/%.bf: $(DRIP)/%.bf
	mkdir -p $(LINUX)
	cp $< $@
$(LINUX)/native_x86.bf $(LINUX)/native_linux.bf: $(LINUX)/%.bf: toolchain/%.bfc $(LINUX)/native.bf $(LINUX)/native_rt.bf
	cp $< $(LINUX)/$*.bfc
	$(call GUEST_BUILD,$(LINUX)/$*.bfc,$@)
$(LINUX)/native: $(LINUX)/native_x86.bf $(LINUX)/native_linux.bf toolchain/native_x86.bfc toolchain/native_boot.bfc
	@test "$(HERE)" = Linux-x86_64 || { echo "$@ is a program for Linux on x86-64 and has to run while it is made. For one made elsewhere: make zero-linux" >&2; exit 1; }
	$(call BOOT_HEX,$(LINUX)/native_x86.bf,$(LINUX)/native_linux.bf)
	{ sed '$$d' toolchain/native_x86.bfc; sed -e 's/(@native /(@x.native /' -f $@0.sed toolchain/native_boot.bfc; tail -n 1 toolchain/native_x86.bfc; } > $@0.bfc
	$(BOOT)
	$(call BOOTED,$(LINUX)/native_x86.bf,$(LINUX)/native_linux.bf)

# bfz (bfz/README.md): the code library's lossless compressor as a command. The codec is the library's file, unchanged; toolchain/native_lz.bfc has
# faster versions of its loops, which the backend puts in where a function is the same by content. A loop that no longer matches stops the build.
LIBRARY ?= $(firstword $(wildcard codeLibrary/16_codecs ../baifai-library/16_codecs) codeLibrary/16_codecs)
CODEC := $(LIBRARY)/1008_lz_huffman_codec.bfc
BFZ := target/bfz
.PHONY: bfz bfz-check bfz-race
bfz: $(BFZ)/bfz

# The kernels must give what the library's functions give: on 80,000 made-up arguments each, on 4,000 damaged files, short and long, and on 1,600 made-up
# texts, there and back. Every case runs with and without the kernels, and both must print the same.
BFZ_PARTS := 0 1 2 3
bfz-check: $(BFZ)/check $(BFZ)/check_plain $(BFZ)/bfz
	head -c 20000 $(CODEC) > $(BFZ)/short; cat $(CODEC) toolchain/native_lz.bfc > $(BFZ)/long
	for i in $(BFZ_PARTS); do for p in check check_plain; do $(BFZ)/$$p kernels $$((i * 20000)) 20000 > $(BFZ)/kernels.$$i.$$p & done; done; wait
	for i in $(BFZ_PARTS); do for p in check check_plain; do { f=short; test $$i -lt 2 || f=long; $(BFZ)/$$p damage $(BFZ)/$$f $${i}000 1000; echo $$?; } > $(BFZ)/damage.$$i.$$p & done; done; wait
	for i in $(BFZ_PARTS); do for p in check check_plain; do { $(BFZ)/$$p made $(BFZ)/long $$((i * 400)) 400; echo $$?; } > $(BFZ)/made.$$i.$$p & done; done; wait
	for i in $(BFZ_PARTS); do test "$$(wc -l < $(BFZ)/kernels.$$i.check)" -eq 19 && cmp $(BFZ)/kernels.$$i.check $(BFZ)/kernels.$$i.check_plain || exit 1; done
	for t in damage made; do for i in $(BFZ_PARTS); do cat $(BFZ)/$$t.$$i.check; test "$$(tail -1 $(BFZ)/$$t.$$i.check)" = 0 && cmp $(BFZ)/$$t.$$i.check $(BFZ)/$$t.$$i.check_plain || exit 1; done; done

# make bfz-race FILES="..." [ROUNDS=15]: size and speed against gzip
ROUNDS ?= 15
bfz-race: $(BFZ)/bfz
	$(PYTHON) -B bfz/race.py $(BFZ)/bfz --rounds $(ROUNDS) $(FILES)

$(BFZ)/bfz.bfc $(BFZ)/check.bfc: $(BFZ)/%.bfc: $(CODEC) bfz/%.bfc
$(BFZ)/runtime.bfc: toolchain/native_rt.bfc toolchain/native_lz.bfc
$(BFZ)/bfz.bfc $(BFZ)/check.bfc $(BFZ)/runtime.bfc:
	mkdir -p $(BFZ)
	cat $^ > $@

$(BFZ)/bfz.bf $(BFZ)/check.bf $(BFZ)/runtime.bf: $(BFZ)/%.bf: $(BFZ)/%.bfc $(OUT)/rebuilt.bf
	$(call GUEST_BUILD,$<,$@.new)
	$(BAIFAI) run $@.new --max-steps 1000000000 --max-depth 1000 --no-cache --json
	mv $@.new $@

$(BFZ)/bfz $(BFZ)/check: $(BFZ)/%: $(BFZ)/%.bf $(BFZ)/runtime.bf $(DRIP)/native
	$(DRIP)/native --names $< $(BFZ)/runtime.bf $@.names
	@for f in $$(sed -n 's/^fn \(tuned\.z_[a-z0-9_]*\).*/\1/p' toolchain/native_lz.bfc); do grep -q " $$f$$" $@.names || { echo "$$f no longer matches the library's function"; exit 1; }; done
	$(DRIP)/native --allow fs.read,files $< $(BFZ)/runtime.bf $@.new && chmod +x $@.new && mv $@.new $@

$(BFZ)/check_plain: $(BFZ)/check.bf $(NATIVE)
	$(call NATIVE_BUILD,--allow fs.read,$<)

# Preserve the corrected larger-program results of the 2.3.2 replay. This
# runs BAIFAI only; archived answers and oracle digests are frozen.
.PHONY: benchmark-short-regression
silent-check: benchmark-short-regression
benchmark-short-regression: $(CLI)/baifai
	@dir=$$(mktemp -d target/benchmark-short.XXXXXXXX); \
	$(PYTHON) -B tests/benchmark_short_replay.py $(CLI)/baifai "$$dir/replay" \
		--cli-sha256 "$$(shasum -a 256 $(CLI)/baifai | cut -d ' ' -f 1)"
