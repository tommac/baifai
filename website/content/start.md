To install BAIFAI on macOS or Linux, build the command-line tool from source with `make rebuild`. The steps below use a POSIX shell and include a check of the installation and a first program.

<h2 id="1-build-the-cli">1. Install BAIFAI and build the compiler</h2>

Install Make, Python 3.9 or newer, [Rust with Cargo](https://www.rust-lang.org/tools/install) and [Git](https://git-scm.com/downloads). This guide uses the [source revision](@SOURCE@) that the examples were tested against.

```sh
git clone https://github.com/tommac/baifai.git
cd baifai
git switch --detach @REV@
make rebuild
export PATH="$PWD/target/release:$PATH"
baifai --version
```

The build produces the host CLI at `target/release/baifai` and the self-compiled guest at `target/baifai/rebuilt.bf`. The PATH setting applies to this shell. Keep the repository root as your working directory.

## 2. Check the installation

```sh
baifai run examples/core.bf --json
baifai verify examples/core.bf --json
```

Look for `"success":true` in the first response. Both `test.arithmetic` and `test.loop_sum` should pass. The verifier reports on four functions, including `math.clamp` and `math.factorial`. Read each certificate’s status to see what was proved.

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
