#!/bin/sh
# Run after native/linux/build.py on a Linux x86-64 or ARM64 host.
set -eu
bundle=${1:-target/native-bundle}
out=target/native-linux
for test in test_values scgi_test rpc_test; do
    clang -std=c11 -O2 -Wall -Wextra -Werror -Wno-unused-function \
        -fsanitize=address,undefined -fno-sanitize-recover=all \
        "native/linux/$test.c" -o "$out/$test"
    "$out/$test"
done
for arch in x86_64 aarch64; do
    BEACON_RUNNER=
    if test "$(uname -m)" != "$arch"; then BEACON_RUNNER=qemu-$arch; fi
    export BEACON_RUNNER
    python3 -B native/linux/probe.py "$out/beacon-$arch" "$bundle"
    python3 -B native/linux/mcp_probe.py "$out/beacon-$arch" "$bundle"
done
