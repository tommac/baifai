# BAIFAI reading and process measurements

This bundle replays the recorded answers. It makes no model calls. The reading task used one fresh session per language, the same default model setting, no prior conversation, no syntax guide or tools, and one response. Substitute each language name and the corresponding original answer from `bench/answers` into `reading.txt`, excluding one final newline from the template and source. The 12 predictions are scored against an independent arithmetic calculation and checked by executing the original programs. These questions are public. Use new questions for independent trials.

On macOS with Rust, Clang, Go 1.21+ and Python 3.9+, run these commands from the unpacked bundle. Review the pinned fixtures before executing them. The script uses only the five known answer hashes from the published pilot.

```sh
git clone https://github.com/tommac/baifai.git source
git -C source switch --detach 363516fb5ff6571f5d364973f8d343dd33948c08
make -C source
make -C source rebuild
python3 -m venv env
env/bin/python -m pip install -r source/bench/requirements.txt
env/bin/python measure.py source > replay.json
```

The first token count fetches two public token vocabularies unless already cached. Tokenization uses tiktoken 0.12.0 on the visible prompt and reply separately. See `source/bench/README.md` for the original writing and editing pilot. The script replays that exact pilot with a different compilation step and requires its report to match the published `writing` data. Keep the checkout at the pinned revision. The script checks the pilot code hash, the five answer and edit hashes, and the rebuilt compiler hash. It runs trusted local build tools and the reviewed code from that checkout.

For the BAIFAI programs, `guest.py` uses the native host for compact lowering, exports editable core JSON, and calls the rebuilt BAIFAI guest compiler with `--cross-check`. It compares the program IDs and reconstructed JSON before executing the guest output. See `guest_builds` for the original, edit and reading module hashes. The rejected submission fails at compact lowering.

The primary reading score is the number of correct outputs. The program verifies 12 answers per process. It runs one warm-up then 15 fresh processes per language with a rotating order. The host clock spans process launch through exit. Peak RSS comes from macOS wait4. C uses Clang -O2, Rust uses -O, Go uses its defaults, Python runs with -I, and the release BAIFAI VM runs with the checking cache disabled. All inputs are constants. Results include process startup, shared runtime overhead, formatting and output, and may reflect constant folding. Compilation is excluded. Artifact sizes are bytes on disk for the unstripped default build outputs or a BAIFAI module. They exclude external runtimes. Timings and file sizes vary across machines. This is a launch-and-run test, not a sustained throughput benchmark.

Format comparisons read the same archived .bf modules through the pinned CLI. Each count omits the trailing line ending. The selfhost fixture predates the maintained compiler. The script reports observed values without changing any published result.

## Replay only BAIFAI on an approved release

The December 21 five-arm study remains immutable. A separate release-arm
replay is worth keeping because a new BAIFAI build need not run the other
four compilers or ask any model again. The harness is outside the measured
program; it does not grant execution authority or prove a result.

On macOS, install the pinned tokenizer and Lean used by the original
studies, cache the token vocabularies, and use a clean reviewed release
checkout with its guest CLI and rebuilt compiler. The following exact
pins reproduce the 2.3.2 run. Use a new output directory.

```sh
python3 -B website/studies/replay_arm.py --arm BAIFAI \
  --release-root /path/to/verified-release \
  --revision 40df4c391ed27baa7a20e80c75a889668169eeb2 \
  --cli-sha256 82d3cc47170503533b1a2d9b9a064f836599d967403fcc131dfec1c14ae51bfe \
  --compiler-sha256 e1ecab6985814e6b205fd3bec2028c1e03b266cdecf5625962798b85ef128beb \
  --fixture-manifest-sha256 eedfca208091d809dce71d48917948eab1dc4c25aead986e03a4ab745e8545d8 \
  --tokenizer-cache target/tokenizer-cache --output target/replay-232
```

Only BAIFAI is accepted by this mode. The release revision and artifact
digests are external inputs, not a pin minted from a candidate build.
Any altered fixture, executable, compiler or manifest is a refusal.
A future release may use the same trusted fixtures with independently
approved artifact pins; incompatible fixtures require a new reviewed
manifest and protocol. Every section retains its result or error and
the command exits nonzero on any failed section. The runtime stage uses
the original 15 arithmetic and five systems process samples; the JSON
records observed time and peak RSS. Recounting a saved transcript makes
no claim about new model cost. It is not a signed proof or release gate.

To preserve the larger-program correctness gains, run
`make benchmark-short-regression` with the guest CLI already built.
It checks all 56 saved edits and 32 saved new programs against pinned
archived oracles in the standalone untyped interpreter. It does not
replay agent actions or use another language's runtime.
