// Run with node native/wasm/test_tail.mjs after a guest build.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url));
const cli = resolve(process.env.BAIFAI_BIN || join(root, "target/cli/baifai"));
const work = mkdtempSync(join(root, "target/wasm-tail-"));
const src = join(work, "calls.bfc"), bf = join(work, "calls.bf"), wasm = join(work, "calls.wasm");

function run(command, args, refusal = false) {
  const result = spawnSync(command, args, {
    encoding: "utf8", env: { ...process.env, BAIFAI_BIN: cli }
  });
  if (result.error) throw result.error;
  if (refusal) {
    assert.equal(result.status, 1);
    assert.match(result.stderr, /E_CONTRACTS/);
    assert(!existsSync(wasm));
    return;
  }
  assert.equal(result.status, 0, result.stderr || result.stdout);
  return JSON.parse(result.stdout);
}

function compile(source, measures) {
  writeFileSync(src, "!bf2 calls\n" + source);
  const checked = run(cli, ["assemble", src, bf, "--json"]);
  assert(checked.success && checked.guest.success && checked.guest.cross_checked);
  const args = [join(root, "native/wasm/build.py"), bf, "-o", wasm, "--work", work];
  if (measures) {
    run("python3", args, true);
    args.push("--drop-contracts");
  }
  const report = run("python3", args);
  assert.equal(report.unsupported_instructions, 0);
  assert.equal(report.dropped_contracts, measures);
  const module = new WebAssembly.Module(readFileSync(wasm));
  assert.deepEqual(WebAssembly.Module.imports(module), []);
  return new WebAssembly.Instance(module).exports;
}

// Forward through more than 32 joins. Only one of the two columns is the result.
function chain(name, column) {
  const joins = Array.from({length: 40}, (_, i) =>
    `(b${i + 3} (I I) (jmp (b${i + 4} ^0 ^1)))`).join("\n");
  return `fn ${name}(I)->I ~ $0:
    (cfg
      (b0 () (%0 <= $0 0) (br %0 (b1) (b2)))
      (b1 () (ret 11))
      (b2 () (%1 w- $0 1) (%2 call @${name} %1) (%3 copy %2) (jmp (b3 %3 $0)))
      ${joins}
      (b43 (I I) (%4 copy ^0) (%5 copy %4) (jmp (b44 ^1 %5)))
      (b44 (I I) (ret ^${column})))\n`;
}

try {
  const n = 1_000_000n;
  const local = compile(chain("deep", 1) + chain("other", 0), 2);
  assert.equal(local.deep(n), 11n);
  assert.equal(local.other(30n), 30n);

  const e = compile(`
fn a(I I)->I ~ $0:(if (<= $0 0) $1 (@b (w- $0 1) (w+ $1 2) 5))
fn b(I I I)->I ~ $0:(if (<= $0 0) $1 (copy (@a (w- $0 1) (w+ $1 $2))))
fn entry(I)->I:(@a $0 3)
fn rotate(I I I)->I ~ $0:(if (<= $0 0) $1 (@rotate (w- $0 1) $2 $1))
fn nested(I)->I:(if (== (@rotate $0 0 1) 1) (@rotate $0 2 3) (@rotate $0 4 5))
fn after(I)->I:(let ((v (@rotate $0 0 1)) (_ (/ 1 v))) v)
fn via(I)->I:(match (byte_at b"00" $0) ((_) (@rotate $0 0 1)) ((v) (w+ v 9)))
fn non(I)->I ~ $0:(if (<= $0 0) 2 (w+ 1 (@non (w- $0 1))))
fn constant()->I:37
fn forward()->I:(@constant)
`, 4);
  assert.equal(e.entry(n), 3_500_003n);
  assert.equal(e.b(n, 7n, 8n), 3_500_010n);
  assert.equal(e.rotate(n + 1n, 5n, 6n), 6n);
  assert.equal(e.nested(n), 4n);
  assert.equal(e.nested(n - 1n), 3n);
  assert.equal(e.via(0n), 9n);
  assert.equal(e.via(n + 1n), 1n);
  assert.equal(e.forward(), 37n);
  assert.equal(e.non(40n), 42n);
  assert.throws(() => e.after(2n), WebAssembly.RuntimeError);
  assert.equal(e.after(3n), 1n);
  // Cycle through two local states and a different arity. Each step swaps
  // x and y. The final state contributes a distinct tag to the result.
  const mixed = compile(`
fn mix(I I I I)->I ~ (if (<= $0 0) 0 $0)
  ! (== $ret (if (<= $0 0) (w+ $1 (w* $3 100))
        (w+ (if (== (band $0 1) 0) $1 $2)
            (case (% (+ (% $0 3) (if (== $3 0) 0 1)) 3) (0 0) (1 100) (_ 17))))):
  (if (<= $0 0) (w+ $1 (w* $3 100))
    (if (== $3 0) (@mix (w- $0 1) $2 $1 1) (@bounce (w- $0 1) $2 $1)))
fn bounce(I I I)->I ~ (if (<= $0 0) 0 $0)
  ! (== $ret (if (<= $0 0) (w+ $1 17)
        (w+ (if (== (band $0 1) 0) $1 $2) (case (% $0 3) (0 17) (1 0) (_ 100))))):
  (if (<= $0 0) (w+ $1 17) (@mix (w- $0 1) $2 $1 0))
fn retain(I I I)->I ! (== $ret (w+ (w* 1000 $2) (@mix $0 $1 $2 0))):
  (let ((v (@mix $0 $1 $2 0))) (w+ (w* 1000 $2) v))
fn back(I)->I ~ (if (<= $0 0) 0 $0) ! (== $ret 7):
  (cfg
    (b0 () (jmp (b1 2)))
    (b1 (I) loop dec=%0 (%0 copy ^0) (%1 > %0 0) (br %1 (b2 %0) (b3)))
    (b2 (I) (%2 w- ^0 1) (jmp (b1 %2)))
    (b3 () (%3 <= $0 0) (br %3 (b4) (b5)))
    (b4 () (ret 7))
    (b5 () (%4 w- $0 1) (%5 call @back %4) (ret %5)))
`, 8);
  assert.equal(mixed.mix(n - 1n, 5n, 6n, 0n), 6n);
  assert.equal(mixed.mix(n, 5n, 6n, 0n), 105n);
  assert.equal(mixed.mix(n + 1n, 5n, 6n, 0n), 23n);
  assert.equal(mixed.retain(n, 5n, 6n), 6105n);
  // An ordinary back edge must keep its dispatcher even with self calls.
  assert.equal(mixed.back(n), 7n);

  console.log("Wasm tail calls passed with 1,000,000 transfers and non-tail controls");
} finally {
  rmSync(work, { recursive: true, force: true });
}
