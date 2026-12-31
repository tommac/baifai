BAIFAI 2.3.0 includes the command, compiler and guide for Apple silicon Macs and x86-64 Linux, including WSL on x86-64. The download needs no Rust, Python or Make. Intel Macs and ARM64 Linux can use the [previous 2.2.0 release](https://github.com/tommac/baifai/releases/tag/v2.2.0) with its own guide. The [public practice kit](/challenge/) requires 2.2.0.

<h2 id="1-build-the-cli">1. Install BAIFAI or build the compiler</h2>

Use Bash or Zsh with curl, tar and shasum. For Apple silicon Macs and x86-64 Linux, these commands verify the checksum list and the archive before extraction.

```sh
mkdir baifai-2.3.0 && cd baifai-2.3.0 && \
base=https://github.com/tommac/baifai/releases/download/v2.3.0 && \
pkg="baifai-$(uname -s)-$(uname -m).tar.gz" && \
curl -fsSL "$base/SHA256SUMS" -o sums && \
echo "65ccf85598bda0ab8e0d0b36c5fe4d527fd5c2b878102a4b79b8b30edb73b363  sums" | shasum -a 256 -c - && \
curl -fsSL "$base/$pkg" -o "$pkg" && \
grep -F "  $pkg" sums | shasum -a 256 -c - && \
tar xzf "$pkg" && export PATH="$PWD/baifai/bin:$PATH" && baifai --version
```

The shell is now in `baifai-2.3.0`. The unpacked program and guide are in `baifai/`. The PATH setting applies to this shell. To keep the command, move the folder where you want it and link `baifai/bin/baifai` from a folder on your PATH. Keep the folder intact.

The macOS download is unsigned. The [2.3.0 release](https://github.com/tommac/baifai/releases/tag/v2.3.0) contains the checksums.

Use the [2.3.0 build instructions](https://github.com/tommac/baifai/tree/v2.3.0#build-from-source) for the released sources. The Mac archive also includes the native backend used for rebuilding.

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

The first command requires a totality proof under the checker’s semantics and runs silent tests. It does not prove that arbitrary VM or native executions implement those semantics. The second grants permission to print the greeting. You should see **Hello, BAIFAI** in the test output.

Try changing the name in the test and rerunning both commands. The [language guide](/docs/guide/) explains the compact forms and operators. Next, [add a contract](/examples/#bounds) or [inspect the binary format](/docs/binary/).
