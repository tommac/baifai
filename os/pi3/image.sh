#!/bin/sh
# Internal Makefile recipe. The guest and signed evolution checks run first.
set -eu
: "${BAIFAI_COMPILER:?use make os}"
out=target/os
src=os/pi3
mkdir -p "$out"
# The command written in BAIFAI only counts what is proven without --full.
b="$PWD/target/cli/baifai" full=--full
[ -x "$b" ] || b="$PWD/target/release/baifai" full=
cat os/kernel.bfc "$src/emitter.bfc" > "$out/kernel.bfc"
"$b" sync --channel stable --state-dir "$out" --json > "$out/strain.json"
(cd "$out" && "$b" build-total kernel.bfc kernel.bf --no-cache $full --json > proof.json)
"$b" inspect "$out/kernel.bf" --source --no-cache > "$out/kernel.json"
python3 "$src/backend.py" "$out/kernel.json" "$out"
clang --target=aarch64-none-elf -mcpu=cortex-a53 -Iexperiments/pi3 -c "$src/boot.S" -o "$out/boot.o"
clang --target=aarch64-none-elf -mcpu=cortex-a53 -c "$out/kernel.S" -o "$out/kernel.o"
# --pure: link the same way on every host, even where LLVM is installed. CI checks this linker.
python3 -B native/elf_link.py --pure -T "$src/layout.ld" --map "$out/kernel.map" --binary "$out/kernel8.img" -o "$out/kernel.elf" "$out/boot.o" "$out/kernel.o"
cp experiments/pi3/config.txt "$out/"
python3 -B native/validate.py "$out" > "$out/translation.json"
wc -c "$out/kernel8.img"
