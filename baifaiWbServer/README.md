# Beacon

Beacon is the web server written in BAIFAI that powers [baifai.dev](https://baifai.dev/). [Follow a request through Beacon](https://baifai.dev/webserver/) or use the build instructions below. The source directory remains `baifaiWbServer` so existing links and build commands continue to work.

**[Documentation search and MCP](MCP.md)** are built into the direct listener. The same tools run over local stdio or through a private socket behind the existing HTTPS host. Use `make wb-mcp` after checking the site to produce a local client bundle.

**Direct HTTP and HTTPS** are available for local testing with `make wb-direct`. The [direct listener guide](DIRECT.md) covers the BAIFAI policy, native TLS transport, private rehearsal and shared-host rollback. Production uses Nginx with the private [MCP socket](MCP.md#release-choices).

[baifai.dev](https://baifai.dev/webserver/) uses a BAIFAI application server behind Nginx. [server.bfc](server.bfc) owns host and method dispatch, site isolation, file lookup, index redirects, status, body suppression, media types, cache validation and the decision to forward to Booksetter. No visitor code runs.

## Build and test

Use a Unix host with the [BAIFAI prerequisites](../README.md#build-from-source). From the repository root run

```sh
make wbserver
```

The rebuild compiles the BAIFAI compiler twice with BAIFAI, compares bytes and uses the rebuilt guest to produce `target/baifai/features/server.bf`. The host lowers compact input, cross-checks guest bytes and attaches totality certificates. A guest failure stops the build. The proof applies to the guest functions. It assumes the host VM and excludes the transport, HTTP, TLS, operating system and application backend. The [adapter](../examples/wbserver.rs) uses only the existing crate set. It has no TCP listener or shell invocation.

`make wbserver` runs the compiler and evolution checks, Rust transport tests and [private socket tests](check.py). The latter start and stop a real origin, make concurrent requests and require a failed startup after changing one byte of the site or guest image. See [the engineering ledger](../evolution/ITERATIONS.md) and [build evidence rules](../docs/EVOLUTION.md#web-server-feedback).

## Package a release

Prepare a dedicated public directory containing only files intended for publication. Use [the complete site check](../website/README.md#production-pages-and-icons) for this site, including the separate Prover and Reader. Use a fresh bundle path for each build.

```sh
python3 -B baifaiWbServer/package.py target/website target/wb-release
target/release/examples/wbserver target/wb-release /path/to/private/origin.sock
```

The second argument must be a new Unix socket in a private directory accessible to the Nginx worker. The production [service template](deploy/wbserver@.service) supplies that directory. The Rust host can be cross-built on Apple Silicon for x86-64 Linux with the official musl target installed.

```sh
CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER=rust-lld \
CARGO_PROFILE_RELEASE_STRIP=symbols cargo build --locked --release \
    --target x86_64-unknown-linux-musl --example wbserver
```

## Request boundaries

* The [SCGI configuration](deploy/scgi.nginx) passes only declared fields. The static host supplies the host, method, request target and If-None-Match. The application channel supplies the host and original method with a fixed dummy target. The service rejects unexpected frames and channels.
* Each request gets a pure VM with a 2,048-step limit and a call-depth limit of 16 per entry. Each of four workers holds a read-only index. The adapter caps a frame at 12 KiB, a target at 8 KiB and cache comparisons at 32 comma-separated entries. It accepts exact, weak and wildcard validators. Nginx handles TLS, canonical redirects, ACME, gzip and byte ranges.
* The site is limited to 4,096 regular files and 32 MiB. Asset names use ASCII letters, digits, hyphens, underscores and dots. Hidden entries and symlinks are rejected. The adapter verifies every file before binding and serves in-memory bytes by index. It never opens a request-supplied path. The manifest is an integrity check. Its authenticity depends on the release channel and read-only root ownership.
* An Nginx internal subrequest asks the guest to select the application. Only an affirmative decision with the configured site key can route to the fixed loopback backend. The app retains authentication, access control, sessions, database and all application responses. No body, cookies, credentials or application query enter the VM. Existing upload limits, timeouts, logging and rate limits stay on the edge.
* The service runs under a dynamic unprivileged identity with an empty capability set, a private network, Unix-only sockets, a read-only system, restricted kernel interfaces, and CPU, memory, file and task limits. The guest program is trusted release code. The service does not accept replacement bytecode through SCGI.

## Deployment and recovery

Use a fresh 16-character lowercase hex ID for each immutable bundle. Verify the transferred archive digest before unpacking. Install the adapter as `wbserver` beside `server.bf`, `manifest.json` and `site/` under `/opt/baifai-wb/ID/`. Keep directories and executable mode 0755, data 0644 and ownership root. Install the template under `/etc/systemd/system/`, verify the concrete instance and start `wbserver@ID`. Check the logged guest program ID and compare it with the build report.

Keep both original Nginx virtual hosts and the old content link in a root-only backup. For initial setup run `python3 -B baifaiWbServer/deploy/config.py ID BASELINE STAGING` on the host with the two original configuration files in BASELINE. Never commit the application configuration. For subsequent releases change the socket paths for the sites being upgraded on a copy of the current config, retaining any later TLS, host or application changes. Keep the guest and MCP release IDs together for baifai.dev. Leave an independently deployed application on its own active origin. Diff both files and test via separate loopback listeners before activation.

Check all manifest hashes over HTTPS, GET and HEAD, MIME types, redirects, ETags, a PDF range and the error document. Compare both application sitemaps, page hashes, release and health routes. Test state-changing methods only with an isolated receiver. Preserve the application process and its database.

Arm a timed rollback to both backed-up configs and the old content link. Enable the tested service, atomically replace each config, run `nginx -t` and gracefully reload. Keep the static fallback link current. Repeat local and public checks and compare certificates. On any failure restore both configs and the old link, validate, reload and check the old sites before retrying. Cancel the rollback timer only after public checks pass. Keep the previous release until old workers have drained. A symlink change alone cannot replace the in-memory catalog.
