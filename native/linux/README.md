# Native Beacon for Linux

The production profile compiles the [Beacon policy](../../baifaiWbServer/server.bfc)
and [service loop](linux.bf2.json) to static position-independent executables
for x86-64 and ARM64. The public site and read-only MCP search index travel in
each executable. Running one needs a Linux kernel and a private socket directory.
It has no ELF interpreter, dynamic libraries, Rust or Go runtime, bytecode
interpreter, package manager or startup download.

## Build and exercise

Use Python 3.9+, Make, Go 1.26+ for the [bootstrap](../standalone/), Clang
with both Linux targets, and LLVM LLD. Set `CLANG` and `BAIFAI_LLD` to select
tools outside PATH. Use a new bundle directory each time.

```sh
python3 -B website/check.py --prover ../BAIFAIProver/website/build.py
make beacon-native
sh native/linux/test.sh target/native-bundle
```

See the [site prerequisites](../../website/README.md) for release data. A
base-site check without the Prover can be used for local tests. Override
`NATIVE_SITE` and `NATIVE_BUNDLE` for other paths. The build writes
`target/native-linux/{beacon-x86_64,beacon-aarch64,linux.bf,report.json}`.
The test script uses Linux, Clang sanitizers and qemu-user for the other
architecture. It checks the compiled guest tests, real sockets and standard
I/O, every asset, redirects, validators, host separation, malformed messages,
altered bundles, MCP discovery, search, fetch, resource reads and citations.
For ranking comparisons run `python3 -B native/linux/test_search.py PATH` on
the optional Go stdio bundle from `make wb-mcp`.

For a minimal execution check, copy only the matching executable to a machine
without language tools. Use a private directory and an unprivileged account.

```sh
umask 077
./beacon-x86_64 --self-test
dir=$(mktemp -d)
./beacon-x86_64 --embedded "$dir/origin.sock"
```

For managed installations use `EXE BUNDLE SOCKET` and, in a separate unit,
`EXE BUNDLE --mcp SOCKET`. These verify the deployed manifest, certified
module and each listed file against the embedded bytes before binding.
`--embedded` explicitly omits that external copy. A socket path must be
absolute and unused. `EXE BUNDLE --stdio` accepts one SCGI frame. Both socket
protocols are private to the trusted reverse proxy, which terminates TLS,
limits requests and sets trusted fields. See [deployment and rollback](../../baifaiWbServer/README.md#deployment-and-recovery)
and [MCP setup](../../baifaiWbServer/MCP.md#release-choices). The service never
unlinks an existing socket. systemd manages its runtime directory.

## Compilation and trust boundary

1. The self-built BAIFAI compiler compiles the core policy and service
   module, checks both and runs their tests. The build fails on a guest
   error. It requires the pinned policy bytes and reviewed service identity.
   A policy change needs fresh independent proof. A service change needs a
   review of effects, loop bounds and which values survive the next accept.
2. [emit.py](emit.py) takes the guest decoder's linked functions and emits
   freestanding C with direct calls, branches, simultaneous parameter moves,
   sum matches and checked loop measures. It rejects unsupported operations,
   recursion and dynamic effect names. This is a restricted profile for
   reviewed modules. There is no runtime module loader or general-purpose
   native compiler for arbitrary BAIFAI programs here.
3. [values.h](values.h) implements checked integer and byte operations, UTF-8
   strings, immutable tuples, sums, lists and sorted maps. The 4 MiB arena is
   reset on accept. Only immutable constants and the read-only catalog can
   remain live across that boundary. The program uses four worker processes.
   A fatal invariant failure terminates the group for supervised restart.
4. BAIFAI drives manifest comparison, socket setup, accept, bounded SCGI
   framing, dispatch, writes and close through fixed `net_call` and `fs_read`
   operations. [abi.h](abi.h) and [beacon.c](beacon.c) supply the Linux ABI,
   per-connection three-second deadline, startup file checks and worker
   supervision. C adapters validate SCGI fields and HTTP, handle bounded
   JSON-RPC and query a precomputed index. Hash collisions in the shared MCP
   budget can make the per-peer limit stricter. The build Python's Unicode
   tables and precomputed floating-point weights can affect close rankings.
5. Clang compiles the generated code and primitives. LLD links only those
   objects and the site data. [elf.py](elf.py) checks target, load permissions,
   NX stack, PIE, symbol tables and absence of loader dependencies and
   relocations. Metadata inspection supplements build provenance and runtime
   tests. It cannot prove the absence of disguised code.

The existing verification records cover 11 pure policy functions. They do
not establish correctness of this backend, service loop, C primitives,
protocol handling, TLS or the application behind the proxy. The independent
Rust development verifier, Go-hosted bootstrap and optional Go listener and
stdio tools remain separate from the production executable.
