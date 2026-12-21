#!/bin/sh
set -eu
case "${1:-}" in
    ""|--self-hosted) ;;
    *) echo "usage: sh experiments/pi3/build.sh [--self-hosted]" >&2; exit 2 ;;
esac
cd "$(dirname "$0")/../.."
src=experiments/pi3
out=target/pi3
mkdir -p "$out"
cargo build --release --locked
host=$(rustc -vV | awk '/^host:/ {print $2}')
llvm="$(rustc --print sysroot)/lib/rustlib/$host/bin"
b=target/release/baifai
# Keep optional strain state and generated files outside the source tree.
root=$PWD
(cd "$out" && "$root/$b" build-total "$root/$src/kernel.bfc" kernel.bf --no-cache --json > proof.json)
"$b" inspect "$out/kernel.bf" --source --no-cache > "$out/kernel.json"
ir="$out/kernel.json"
if [ "${1:-}" = --self-hosted ]; then
    (cd "$out" && "$root/$b" self-build kernel.json self-compiled.bf \
        --compiler "$root/target/baifai/compiler.bf" --cross-check --json > self-build.json)
    "$b" inspect "$out/self-compiled.bf" --source --no-cache > "$out/self-compiled.json"
    cmp "$ir" "$out/self-compiled.json"
    ir="$out/self-compiled.json"
fi
python3 "$src/lower.py" "$ir" > "$out/kernel.S"
for name in boot kernel; do
    file="$src/boot.S"
    if [ "$name" = kernel ]; then file="$out/kernel.S"; fi
    clang --target=aarch64-none-elf -mcpu=cortex-a53 -c "$file" -o "$out/$name.o"
done
"$llvm/rust-lld" -flavor gnu -T "$src/layout.ld" "$out/boot.o" "$out/kernel.o" -o "$out/kernel.elf"
"$llvm/rust-objcopy" -O binary "$out/kernel.elf" "$out/kernel8.img"
cp "$src/config.txt" "$out/"
wc -c "$out/kernel8.img"
