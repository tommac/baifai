# Test harness for the clean Linux job. A pinned command can start the second
# build early. Its answer must be the exact answer of the original first build.
# The usual Makefile, without this overlay, needs no extra download.
ifneq ($(origin CLI_SEED),undefined)
$(error the check takes its first builder from make cross)
endif
ifneq ($(findstring i,$(filter-out -%,$(firstword $(MAKEFLAGS)))),)
$(error this check cannot ignore errors)
endif
include Makefile
ifneq ($(abspath $(BAIFAI)),$(abspath $(CROSS)))
$(error use the frozen command built by make cross)
endif

# The Linux program in the 2.3.0 archive is byte-identical to the one built
# from source on Ubuntu in job 163708791773. Darwin is for local test runs.
ifeq ($(HERE),Linux-x86_64)
override archive_sha := b1df6df0ba9ae3909b42dfe3da4022bca2e8f0a4d0edc0c7ca2ebd8a607de262
override command_sha := 36ae10dab90ebd77147461b41c32d09f029804f572dbce2f7195cab340292d31
else ifeq ($(HERE),Darwin-arm64)
override archive_sha := 2d0c228f618fceb7b61d0ba00638037fb0cb0b68c96854cadf991ba233a4660e
override command_sha := 05a5f7a4cf939856be4207924b5630f917e13c7dd821f1e4ee111fb69ae70d23
else
$(error no recorded program for $(HERE))
endif
override early := target/check-driver
override package := baifai-$(HERE).tar.gz

.PHONY: check-command check-first-driver $(CLI)/1/from-source.bf
check-command:
	mkdir -p $(early)
	cd $(early) && curl -fsSL -o program.tgz "$(START_FROM)/v2.3.0/$(package)" && \
		echo "$(archive_sha)  program.tgz" | shasum -a 256 -c - && \
		tar xOzf program.tgz baifai/bin/baifai > command.tmp && \
		echo "$(command_sha)  command.tmp" | shasum -a 256 -c - && \
		chmod +x command.tmp && mv command.tmp command

# Only the join of the first driver uses the pinned program. All twelve
# modules, the boot compiler and the native backend keep their original rules.
override source_seed := $(BAIFAI)
override CLI_SEED = $(if $(filter $(CLI)/1/driver.bf,$@),$(early)/command,$(source_seed))
$(CLI)/1/driver.bf: check-command
$(CLI)/1/from-source.bf: $(CLI)/1/driver.bfc $(CLI_PARTS:%=$(CLI)/1/%.bf)
	$(call CLI_BUILD,$(source_seed))

# Only a match may reach target/cli/baifai. Build both from the same directory
# so each resolves the same modules. The original fixed-point checks still run.
check-first-driver: $(CLI)/1/from-source.bf $(CLI)/1/driver.bf
	cmp $^
$(CLI)/baifai: check-first-driver
