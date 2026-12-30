BAIFAI 2.2.0 ships a command, compiler and guide for Apple silicon and Intel Macs, and for Linux on x86-64 and ARM64. The download requires no Rust, Python or Make.

<h2 id="1-build-the-cli">1. Install BAIFAI or build the compiler</h2>

```sh
curl -fsSL "https://github.com/tommac/baifai/releases/latest/download/baifai-$(uname -sm | tr ' ' -).tar.gz" | tar xz
export PATH="$PWD/baifai/bin:$PATH"
baifai --version
```

This unpacks a folder `baifai` where you are. The PATH setting applies to this shell. To keep the command, move the folder where you want it and link `baifai/bin/baifai` from a folder on your PATH. On Windows, use WSL.

The macOS download is unsigned. Check the archive against the [release checksums](https://github.com/tommac/baifai/releases/latest).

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
