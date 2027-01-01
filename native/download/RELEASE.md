# BAIFAI 2.3.1

Recheck short-form tests and pinned edits made with 2.3.0. A test could accept a wrong Boolean answer or exercise an old implementation after an edit. The [migration notes](https://github.com/tommac/baifai/blob/v2.3.1/docs/VERSIONING.md) explain the affected cases.

- Run both `baifai FILE.b` and `baifai check FILE.b` again. The checker refuses several cases it cannot model safely.
- Policy version 2 binds names reached by tests. For an old policy, enroll the original approved base using its externally retained digest. Never take a replacement pin from a candidate. Follow the [operator protocol](https://github.com/tommac/baifai/blob/v2.3.1/docs/AGENT_PROTOCOL.md#pin-a-requirement-outside-the-workspace).
- The guest VM handles self and mutual [tail calls](https://github.com/tommac/baifai/blob/v2.3.1/docs/LANGUAGE.md#tail-calls) in a loop. Every logical call still counts toward `--max-depth`. Traces and pending postconditions can retain data.
- Both native backends follow longer forwarding paths. A failing recursion measure must still trap. The source WebAssembly backend also handles cross-function transfers and refuses contracts by default.

These execution checks leave general compiler and VM refinement open. See the [verification plan](https://github.com/tommac/baifai/blob/v2.3.1/docs/VERIFICATION.md).

**Platforms**

The command in both downloads is written in BAIFAI. The Apple silicon download includes the native backend used to build from source. This release has no download for Intel Macs or Linux on ARM64. Before migrating from the older Rust command, review the [command differences](https://github.com/tommac/baifai/blob/v2.3.1/docs/SELF_HOSTING.md).

**Get it**

On macOS or Linux, this gets the right file for your system and runs a first program:

```sh
curl -fsSL "https://github.com/tommac/baifai/releases/latest/download/baifai-$(uname -sm | tr ' ' -).tar.gz" | tar xz
export PATH="$PWD/baifai/bin:$PATH"
baifai build-total baifai/hello.bfc hello.bf
baifai run hello.bf --allow-io
```

`baifai/README.md` says what is in the folder and how to keep the command. Give your agent `baifai/GUIDE.md` before it writes BAIFAI.

| System | File |
|---|---|
| Mac with an Apple chip | `baifai-Darwin-arm64.tar.gz` |
| Linux on x86-64, also in WSL on Windows | `baifai-Linux-x86_64.tar.gz` |

**What to expect**

- BAIFAI is experimental, and the language still changes between versions. The [charter](https://github.com/tommac/baifai/blob/main/docs/CHARTER.md) says what is shown and what is still missing.
- On a Mac, use the command above. macOS blocks the program if you download the file with a browser, because it isn't signed with an Apple certificate.
- `SHA256SUMS` has the checksums. `gh attestation verify FILE --repo tommac/baifai` shows that GitHub built a file from this repository.

[Report a problem](https://github.com/tommac/baifai/issues/new/choose), above all a proof that is wrong. Read the article: [Published in certXiv](https://certxiv.org/abs/certxiv:2612.00132v1).
