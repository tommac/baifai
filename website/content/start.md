BAIFAI 2.2.0 ships a command, compiler and guide for Apple silicon and Intel Macs, and for Linux on x86-64 and ARM64. The download requires no Rust, Python or Make.

<h2 id="1-build-the-cli">1. Install BAIFAI or build the compiler</h2>

Use Bash or Zsh with curl, tar and shasum. These commands verify the checksum list and the archive before extraction.

```sh
mkdir baifai-2.2.0 && cd baifai-2.2.0 && \
base=https://github.com/tommac/baifai/releases/download/v2.2.0 && \
pkg="baifai-$(uname -s)-$(uname -m).tar.gz" && \
curl -fsSL "$base/SHA256SUMS" -o sums && \
echo "4f2289ef4d3b70204b11b46f0b3c59350073b6c733a032e260f9c9c60def0be8  sums" | shasum -a 256 -c - && \
curl -fsSL "$base/$pkg" -o "$pkg" && \
grep -F "  $pkg" sums | shasum -a 256 -c - && \
tar xzf "$pkg" && export PATH="$PWD/baifai/bin:$PATH" && baifai --version
```

The shell is now in `baifai-2.2.0`. The unpacked program and guide are in `baifai/`. The PATH setting applies to this shell. To keep the command, move the folder where you want it and link `baifai/bin/baifai` from a folder on your PATH. On Windows, use WSL.

The macOS download is unsigned. The [2.2.0 release](https://github.com/tommac/baifai/releases/tag/v2.2.0) contains the checksums.

Use the [2.2.0 build instructions](https://github.com/tommac/baifai/tree/v2.2.0#build-from-source) for the released sources. Development builds use a different bootstrap process.

## 2. Give your agent the guide

`baifai/GUIDE.md` has the whole language for exactly this version. Your agent should read it before it writes BAIFAI.

## 3. Write a greeting

Save this as [hello.bfc](/examples/hello.bfc). The compact syntax uses prefix expressions. Inside `greet`, the first argument is `$0`. The test declares the output effect and calls the function by name.

@HELLO@

## 4. Compile and run

```sh
baifai build-total hello.bfc hello.bf
baifai run hello.bf --allow-io
```

The first command creates a checked binary module. The second grants permission to print the greeting. You should see **Hello, BAIFAI** in the test output.

Try changing the name in the test and rerunning both commands. The [language guide](/docs/guide/) has every form and operator. Next, [add a contract](/examples/#bounds) or [inspect the binary format](/docs/binary/).
