"""Build the offline game from a guest compiler produced by make rebuild."""
import base64
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "target/skyreef"
CLI = ROOT / "target/release/baifai"
GUEST = ROOT / "target/baifai/rebuilt.bf"
RAY = ROOT / "examples/raytracer.wire.json"
IMPORTS = {
    "fp.mul", "fp.clamp", "fp.div_pos", "fp.sqrt", "math.isqrt", "vec3.in_bounds",
    "vec3.dot", "vec3.normalize", "vec3.scale", "vec3.add", "rt.sky_color", "rt.camera_ray_dir",
}


def cli(*args):
    proc = subprocess.run([CLI, *args], cwd=OUT, stdout=subprocess.PIPE, text=True)
    if proc.returncode:
        failure = OUT / "failure.json"
        failure.write_text(proc.stdout)
        raise SystemExit(f"BAIFAI failed at {args[0]}. See {failure}\n{proc.stdout[:900]}")
    return proc.stdout


def guest_build(source, destination):
    report = json.loads(cli("self-build", source, destination, "--compiler", GUEST, "--cross-check", "--json"))
    (OUT / (destination + ".build.json")).write_text(json.dumps(report, indent=2))
    if not report["success"] or report["partial"] or not report["cross_checked"]:
        raise SystemExit(f"Guest compilation incomplete: {source}")
    return report["program_id"]


def test(binary, program, filename, *flags):
    result = json.loads(cli("run", binary, "--no-cache", "--json", *flags))
    (OUT / filename).write_text(json.dumps(result, indent=2))
    if not (result["success"] and result["program_id"] == program and result["tests"]
            and all(t["status"] == "passed" for t in result["tests"])):
        raise SystemExit(f"Guest tests failed for {binary}")
    print(f"{binary}: {len(result['tests'])} guest tests passed.")


def compile_game():
    OUT.mkdir(parents=True, exist_ok=True)
    previous = GUEST.with_name("next.bf")
    if not previous.exists() or not GUEST.exists() or GUEST.read_bytes() != previous.read_bytes():
        raise SystemExit("Run make rebuild first. Need matching guest generations.")
    ray = guest_build(RAY, "ray.bf")
    test("ray.bf", ray, "ray-tests.json", "--allow-io", "--max-steps", "50000000")
    compact = cli("inspect", "ray.bf", "--compact", "--no-cache")
    lines = [s for s in compact.splitlines() if s.startswith("fn ") and s.split()[1] in IMPORTS]
    if len(lines) != len(IMPORTS):
        raise SystemExit("Missing ray tracer functions")
    game = (HERE / "game.bfc").read_text()
    (OUT / "linked.bfc").write_text(game.replace("; import raytracer", "\n".join(lines)))
    program = guest_build("linked.bfc", "skyreef.bf")
    module = json.loads(cli("inspect", "skyreef.bf", "--no-cache"))
    original = json.loads(RAY.read_text())["aliases"]
    for name in IMPORTS:
        if module["aliases"][name] != original[name]:
            raise SystemExit(f"Changed ray tracer function: {name}")
    test("skyreef.bf", program, "tests.json")
    print(f"Reused {len(IMPORTS)} ray tracer nodes.")
    return module


def main():
    import browser
    module = compile_game()
    runtime = browser.emit(module)
    html = (HERE / "index.html").read_text()
    for name, content in [
        ("guest", runtime), ("renderer", (HERE / "render.js").read_text()),
        ("world", (HERE / "world.js").read_text()), ("game", (HERE / "play.js").read_text()),
        ("font", base64.b64encode((ROOT / "website/assets/dm-sans.woff2").read_bytes()).decode()),
        ("license", (ROOT / "LICENSE").read_text() + "\n" +
         (ROOT / "website/assets/dm-sans-license.txt").read_text()),
    ]:
        html = html.replace("{{" + name + "}}", content)
    result = OUT / "Skyreef.html"
    result.write_text(html)
    print(result)


if __name__ == "__main__":
    main()
