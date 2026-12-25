"""Race bfz against gzip on files: size, full round trip and processor cycles. Test harness only.

  race.py BFZ [--rounds N] [--json OUT] FILE...

Every file is packed and unpacked by bfz, gzip -6 and gzip -9 through files on disk; bfz must give back the same bytes. Then
each command runs N times, by turns with the others, from file to /dev/null, so loading the program and reading the file count.
Decompression takes a few milliseconds and is the closer race, so it runs five times in each round. The fewest cycles of
all rounds are compared: other work on the computer only ever adds cycles. macOS only (/usr/bin/time -l).
"""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path


def cycles(command):
    done = subprocess.run(["/usr/bin/time", "-l", *command], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    for line in done.stderr.decode(errors="replace").splitlines():
        if "cycles elapsed" in line:
            return int(line.split()[0])
    sys.exit("/usr/bin/time -l gives no cycles on this computer")


def written(command, out):
    with open(out, "wb") as f:
        subprocess.run(command, stdout=f, check=True)
    return out.stat().st_size


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bfz")
    parser.add_argument("files", nargs="+")
    parser.add_argument("--rounds", type=int, default=15)
    parser.add_argument("--json")
    args = parser.parse_args()
    bfz = str(Path(args.bfz).resolve())
    rows, runs = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        for i, name in enumerate(args.files):
            own, six, nine, back = (Path(tmp, f"{i}.{end}") for end in ("bfz", "6.gz", "9.gz", "back"))
            data = Path(name).read_bytes()
            row = {"file": os.path.basename(name), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                   "bfz": written([bfz, "c", name], own), "gzip_6": written(["gzip", "-6", "-n", "-c", name], six),
                   "gzip_9": written(["gzip", "-9", "-n", "-c", name], nine)}
            written([bfz, "d", str(own)], back)
            if back.read_bytes() != data:
                sys.exit(f"{name}: bfz does not give back the same bytes")
            rows.append(row)
            runs[i] = {"bfz_compress": [bfz, "c", name], "gzip_compress": ["gzip", "-6", "-n", "-c", name],
                       "bfz_decompress": [bfz, "d", str(own)], "gzip_decompress": ["gzip", "-dc", str(six)]}
        best = {}
        for _ in range(args.rounds):
            for i, commands in runs.items():
                for what in ["bfz_compress", "gzip_compress"] + 5 * ["bfz_decompress", "gzip_decompress"]:
                    best[i, what] = min(best.get((i, what), 1 << 62), cycles(commands[what]))
    print(f"{'file':15}{'bytes':>10}{'gzip -6':>10}{'bfz':>10}{'size':>8}{'to -9':>8}   {'compress':>9}{'decompress':>12}")
    for i, row in enumerate(rows):
        row["megacycles"] = {what: round(best[i, what] / 1e6, 2) for what in runs[i]}
        row["compress_times_faster"] = round(best[i, "gzip_compress"] / best[i, "bfz_compress"], 2)
        row["decompress_times_faster"] = round(best[i, "gzip_decompress"] / best[i, "bfz_decompress"], 2)
        print(f"{row['file']:15}{row['bytes']:10}{row['gzip_6']:10}{row['bfz']:10}{100 * (row['bfz'] / row['gzip_6'] - 1):+7.1f}%"
              f"{100 * (row['bfz'] / row['gzip_9'] - 1):+7.1f}%   {row['compress_times_faster']:8.2f}x{row['decompress_times_faster']:11.2f}x")
    if args.json:
        version = subprocess.run(["gzip", "--version"], capture_output=True, text=True)
        result = {"processor": subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip(),
                  "system": f"macOS {platform.mac_ver()[0]}", "gzip": (version.stdout + version.stderr).strip().splitlines()[0],
                  "bfz_sha256": hashlib.sha256(Path(bfz).read_bytes()).hexdigest(), "rounds": args.rounds,
                  "load_average_after": [round(x) for x in os.getloadavg()], "files": rows}
        Path(args.json).write_text(json.dumps(result, indent=1) + "\n")
    lost = [r["file"] for r in rows if r["bfz"] > r["gzip_6"] or r["compress_times_faster"] <= 1 or r["decompress_times_faster"] <= 1]
    print("bfz is no bigger than gzip -6 and faster both ways on every file" if not lost else "gzip wins somewhere on: " + ", ".join(lost))
    sys.exit(1 if lost else 0)


if __name__ == "__main__":
    main()
