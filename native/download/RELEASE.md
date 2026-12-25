The ready-made download of BAIFAI, the programming language made by AI for AI. You need no Rust, Python or Make.

**New in 2.0.1**

- `fold`, `map`, `filter` and `scan` take `Bytes` directly. Their function gets each byte as an integer from 0 to 255.
- `build-total` proves loops that halve a number or an interval, such as a binary search.
- `GUIDE.md` shows both. Version 2.0.0 refuses three programs of this guide, so update if you follow the guide on the web.
- **A small file can no longer take all the memory of your computer.** In 2.0.0, checking a type nested 16 or more levels deep could take over 100 GB. Now types and texts have size limits (`E_MODULE_SIZE`), and the command stops itself at 8 GB, or at half of the computer's memory if that is less (`E_RESOURCE`). `BAIFAI_MAX_MEMORY=4000` sets another limit, in MiB.

Programs written for 2.0.0 need no change, unless they are above one of the new [size limits](https://github.com/tommac/baifai/blob/main/docs/BINARY.md#size-limits). No program of the code library is.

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
| Mac with an Intel chip | `baifai-Darwin-x86_64.tar.gz` |
| Linux on x86-64, also in WSL on Windows | `baifai-Linux-x86_64.tar.gz` |
| Linux on ARM64 | `baifai-Linux-aarch64.tar.gz` |

**What to expect**

- BAIFAI is experimental, and the language still changes between versions. The [charter](https://github.com/tommac/baifai/blob/main/docs/CHARTER.md) says what is shown and what is still missing.
- On a Mac, use the command above. macOS blocks the program if you download the file with a browser, because it isn't signed with an Apple certificate.
- `SHA256SUMS` has the checksums. `gh attestation verify FILE --repo tommac/baifai` shows that GitHub built a file from this repository.

[Report a problem](https://github.com/tommac/baifai/issues/new/choose), above all a proof that is wrong. Read the article: [Published in certXiv](https://certxiv.org/abs/certxiv:2612.00132v1).
