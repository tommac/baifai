BAIFAI 2.4.0 includes the command, compiler and guide for Apple silicon Macs and x86-64 Linux, including WSL on x86-64. The download needs no Rust, Python or Make. Intel Macs and ARM64 Linux can use the [previous 2.2.0 release](https://github.com/tommac/baifai/releases/tag/v2.2.0) with its own guide. The [public practice kit](/challenge/) requires 2.2.0.

**Recheck 2.3.0 results.** Short-form assertions could pass with a wrong answer. Pinned edits could test callers of old code. Rerun both checks with 2.4.0. If an old policy returns `E_POLICY_MISMATCH`, enroll again from the independently approved base and its external digest. Keep the new policy outside the workspace. See the [migration instructions](https://github.com/tommac/baifai/releases/tag/v2.3.1#migrating-pinned-edits).

<h2 id="1-build-the-cli">1. Install BAIFAI or build the compiler</h2>

Use Bash or Zsh with curl, tar and shasum. For Apple silicon Macs and x86-64 Linux, these commands verify the checksum list and the archive before extraction.

```sh
mkdir baifai-2.4.0 && cd baifai-2.4.0 && \
base=https://github.com/tommac/baifai/releases/download/v2.4.0 && \
pkg="baifai-$(uname -s)-$(uname -m).tar.gz" && \
curl -fsSL "$base/SHA256SUMS" -o sums && \
echo "37e43427b4f16fbda5704444a8d247ba518211e095eb376ea199226b7890022a  sums" | shasum -a 256 -c - && \
curl -fsSL "$base/$pkg" -o "$pkg" && \
grep -F "  $pkg" sums | shasum -a 256 -c - && \
tar xzf "$pkg" && export PATH="$PWD/baifai/bin:$PATH" && baifai --version
```

Expect `baifai 2.4.0`. This PATH lasts for the current shell. For permanent use, keep `baifai/` intact and link `baifai/bin/baifai` from your PATH.

The macOS download is unsigned. The [2.4.0 release](https://github.com/tommac/baifai/releases/tag/v2.4.0) contains the checksums.

Use the [2.4.0 build instructions](https://github.com/tommac/baifai/tree/v2.4.0#build-from-source) for the released sources. The Mac archive also includes the native backend used for rebuilding.

## 2. Give your agent the guide

`baifai/GUIDE.md` describes the compact language for this version. Your agent should read it before it writes BAIFAI.

## 3. Write a greeting

Save this as [hello.bfc](/examples/hello.bfc). The compact syntax uses prefix expressions. Inside `greet`, the first argument is `$0`. The test declares the output effect and calls the function by name.

@HELLO@

## 4. Compile and run

```sh
baifai build-total hello.bfc hello.bf
baifai run hello.bf --allow-io
```

The build requires totality under checker semantics and runs silent tests. VM and native equivalence remain open. The run grants permission to print **Hello, BAIFAI**.

Read the [guide](/docs/guide/), [add a contract](/examples/#bounds) or [inspect the binary](/docs/binary/). See [safe repeated execution](/docs/protocol/#in-memory-evaluation) before reusing a guest process.
