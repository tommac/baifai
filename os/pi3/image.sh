#!/bin/sh
# Internal Makefile recipe. The guest and signed evolution checks run first.
set -eu
: "${BAIFAI_COMPILER:?use make os}"
out=target/os
src=os/pi3
mkdir -p "$out"
b="$PWD/target/release/baifai"
host=$(rustc -vV | awk '/^host:/ {print $2}')
llvm="$(rustc --print sysroot)/lib/rustlib/$host/bin"
cat os/kernel.bfc "$src/emitter.bfc" > "$out/kernel.bfc"
"$b" sync --channel stable --state-dir "$out" --json > "$out/strain.json"
(cd "$out" && "$b" build-total kernel.bfc kernel.bf --no-cache --json > proof.json)
"$b" inspect "$out/kernel.bf" --source --no-cache > "$out/kernel.json"
python3 "$src/backend.py" "$out/kernel.json" "$out"
clang --target=aarch64-none-elf -mcpu=cortex-a53 -Iexperiments/pi3 -c "$src/boot.S" -o "$out/boot.o"
clang --target=aarch64-none-elf -mcpu=cortex-a53 -c "$out/kernel.S" -o "$out/kernel.o"
"$llvm/rust-lld" -flavor gnu -Map="$out/kernel.map" -T "$src/layout.ld" "$out/boot.o" "$out/kernel.o" -o "$out/kernel.elf"
"$llvm/rust-objcopy" -O binary "$out/kernel.elf" "$out/kernel8.img"
cp experiments/pi3/config.txt "$out/"
python3 -B native/validate.py "$out" > "$out/translation.json"
wc -c "$out/kernel8.img"
