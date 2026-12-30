# BAIFAI 2.3.0

An operator can hold a requirement fixed while an agent changes a pure implementation. Start with an approved base and retain the pin outside the workspace.

- Use `commit --require-proven --edit-entry NAME --require-base SHA256` on the first edit. For later edits supply the retained policy digest with `--require-policy`. Compare the policy and output digests before using the result. The pinned workflow preserves the tests and their helpers. See the [protocol](https://github.com/tommac/baifai/blob/v2.3.0/docs/AGENT_PROTOCOL.md#pin-a-requirement-outside-the-workspace).
- Strict edits protect named requirements and their dependencies. A changed helper or a weaker contract can now cause a refusal. Ordinary edits cannot establish who approved the base.
- The verifier retains more arithmetic and comparison facts through result checks. A proof covers the written contract under the verifier's semantics. The [verification plan](https://github.com/tommac/baifai/blob/v2.3.0/docs/VERIFICATION.md) describes what still needs a proof, including full guest execution on the VM.
- Use `baifai guide FILE.bfc` for relevant syntax and operators. Both downloads support editing individual declarations with `part` and `put`.

**Platform changes**

The command in both downloads is written in BAIFAI. The Apple silicon download includes the native backend used to build from source. This release has no download for Intel Macs or Linux on ARM64. Before migrating from the older Rust command, review the [command differences](https://github.com/tommac/baifai/blob/v2.3.0/docs/SELF_HOSTING.md).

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
