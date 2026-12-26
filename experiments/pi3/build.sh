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
make rebuild
export BAIFAI_COMPILER="$PWD/target/baifai/rebuilt.bf"
# The command written in BAIFAI only counts what is proven without --full.
b=target/cli/baifai full=--full
[ -x "$b" ] || b=target/release/baifai full=
# Keep optional strain state and generated files outside the source tree.
root=$PWD
(cd "$out" && "$root/$b" build-total "$root/$src/kernel.bfc" kernel.bf --no-cache $full --json > proof.json)
"$b" inspect "$out/kernel.bf" --source --no-cache > "$out/kernel.json"
ir="$out/kernel.json"
python3 "$src/lower.py" "$ir" > "$out/kernel.S"
for name in boot kernel; do
    file="$src/boot.S"
    if [ "$name" = kernel ]; then file="$out/kernel.S"; fi
    clang --target=aarch64-none-elf -mcpu=cortex-a53 -c "$file" -o "$out/$name.o"
done
python3 -B native/elf_link.py -T "$src/layout.ld" --binary "$out/kernel8.img" -o "$out/kernel.elf" "$out/boot.o" "$out/kernel.o"
cp "$src/config.txt" "$out/"
python3 -B native/validate.py "$out" > "$out/translation.json"
wc -c "$out/kernel8.img"
