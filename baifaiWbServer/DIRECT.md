# Direct HTTP and HTTPS

The direct configuration runs without Nginx. It is a release candidate. The shared production host still needs a private rehearsal, a Booksetter deployment change and a verified cutover.

```text
HTTP or HTTPS
    wb-direct (network and TLS)
        private Unix socket → wbserver (BAIFAI VM) → server.bf
        static decision     → verified bytes from the same VM service
        app decision        → fixed Booksetter backend at 127.0.0.1:8080
```

[server.bfc](server.bfc) selects the permitted action, canonical redirect, HTTP-01 challenge directory, rate-limit response, security headers and representation. It also selects pages, redirects directories, validates cache tags and chooses responses for missing pages and unsupported methods. The program has no network or filesystem privileges.

The production Nginx deployment uses [native Beacon](../native/linux/). This guide describes the optional direct listener. The [Go transport](direct/) uses the standard library for TCP, HTTP, TLS, compression, byte slicing and proxying. It owns concrete capabilities, certificate selection, rate counters, deadlines and upload bounds. It also hosts [read-only documentation tools](MCP.md) using the official MCP SDK. The [private origin](../native/standalone/origin.go) loads the verified catalog and validates the private protocol. The [BAIFAI interpreter](../native/standalone/) executes the guest. No fallback forwards requests if the guest is unavailable. The totality check covers guest functions only.

## Build and test

Use Make, Python 3.9+ and a supported, patched Go release at least 1.26. The MCP SDK dependencies are pinned in [go.mod](direct/go.mod) and [go.sum](direct/go.sum). From the repository root run

```sh
make wb-direct
make wbserver
(cd baifaiWbServer/direct && WB_SOCKET_TEST=1 go test -race -count=1 ./...)
```

The first target self-builds the compiler twice, checks identity with the guest and certificates from the independent proof build and builds both native adapters. The transport tests generate temporary certificates, negotiate HTTP/1.1 and HTTP/2 over in-memory TLS connections and run the real guest over framed standard I/O. An isolated receiver checks the app requests. The last two commands additionally require permission to bind Unix sockets. Use a short private temporary directory if the OS limits socket path length.

For [the complete site](../website/README.md#production-pages-and-icons), including Prover and Reader, check the built catalog before packaging. Use a new bundle directory for each release.

```sh
WB_TEST_SITE="$PWD/target/website" make wb-direct
python3 -B baifaiWbServer/package.py target/website target/direct-bundle
make wb-linux
cp target/standalone/wbserver-linux-amd64 target/direct-bundle/wbserver
(cd baifaiWbServer/direct && CGO_ENABLED=0 GOOS=linux GOARCH=amd64 \
  go build -trimpath -ldflags="-s -w" -o ../../target/direct-bundle/wb-direct .)
```

This cross-build targets x86-64 Linux and uses the Go toolchain with cgo disabled. The compiler flags omit local build paths from both executables. Check the archive for local paths, private keys, application data and host configuration. Verify the archive digest separately before extracting.

## Limits and behavior

- The listener accepts only the apex and www names of baifai.dev and booksetter.com. HTTPS requires matching SNI and Host. HTTP-01 uses one regular token file beneath the corresponding webroot. Redirects retain the original escaped path and query.
- The private decision frame contains host, method and four flags for TLS, challenge path, exhausted request budget and the MCP route. Only the static channel adds a path without query, validators and compression and range flags. The guest never receives application paths, queries, credentials, cookies or bodies.
- Static responses support GET, HEAD, ETags, gzip and a single byte range. Multiple ranges return the complete representation. The listener buffers at most six catalog responses concurrently. A slot wait expires after three seconds. A static write expires after 30 seconds.
- Booksetter receives the original path, query, host, scheme, cookies and body. A request target with a space, which only HTTP/2 can carry, is refused with 400. Forwarding headers come from the connection. Logs include the escaped path and omit queries, cookies, referrers and bodies. Known sizes are checked before forwarding. Unknown sizes are bounded and spooled to unlinked private temporary files first. Protocol upgrades are unsupported.
- The request budget counts one IPv4 address or one IPv6 /64 network as a peer.
- The example values for upload size, per-peer rate, burst and timeout are rehearsal settings. Verify the active limits, response headers, logging consumers, routes and application behaviors against both live virtual hosts. Review any other listeners or domains before taking over shared ports.

## Rehearse on the server

1. Retain the current Nginx configuration, renewal hooks and previous guest service. Save an independent rollback plan. Install a fresh immutable bundle under `/opt/baifai-wb/ID/` for a new 16-character lowercase hexadecimal ID. Use root ownership, mode 0755 for directories and executables and 0644 for data. Install [both](deploy/wbserver@.service) [unit templates](deploy/wb-direct@.service) and validate the concrete instances with `systemd-analyze verify`.
2. Use a dedicated unprivileged `wb-direct` user and group. The supplementary `www-data` group grants access to the private socket. The application listener must remain bound only to loopback. Give the listener read access to the two ACME webroots and only the two necessary key pairs. Under `/etc/baifai-wb/tls/{baifai.dev,booksetter.com}/` install `fullchain.pem` and `privkey.pem` as root-owned, group-readable files with restricted parent directories. The service cannot read the Certbot archive directly.
3. Start from [direct.env.example](deploy/direct.env.example) in `/etc/baifai-wb/direct.env`. Keep both rehearsal addresses on loopback. Confirm the actual Certbot webroots. Each root contains `.well-known/acme-challenge/`. Start the new origin first and check the guest program ID against the build report. The listener supports `-check` with the same arguments as the service to validate both key pairs, roots and guest decisions without taking ports.
4. Start the matching direct instance on the private ports. Test certificate chains, names and fingerprints, HTTP and www redirects, both HTTP-01 directories, every file hash, HEAD, the custom 404, conditional GET, gzip, PDF ranges and security headers. Compare both Booksetter hosts with the baseline for sitemap pages, release, health, robots, cache and content type. Use only an isolated receiver for writes. Confirm the configured limits and graceful draining under load.
5. Rehearse renewal for both certificates. Replace the relevant key pair atomically in the restricted copy, send SIGHUP via the service reload action, and check the log and served fingerprints. A failed reload retains the prior pair for both domains. Verify full trust chains separately. Validate HTTP-01 renewal and remove dependencies on Nginx from both renewal configurations and hooks at cutover.

## Shared-host cutover and rollback

Booksetter’s production deployment script stops and starts `nginx.service` around database snapshots, restore and health checks. It also installs a queryless Nginx log configuration. Before switching, update and rehearse those steps with the active direct unit, including the failure path. Confirm that all in-flight requests drain before database work and that the log consumers still work. Keep the application and database unchanged during the listener switch.

Arm a timed rollback before touching public ports. Stop the private rehearsal, configure the reviewed public binds and stop Nginx only during the coordinated switch. Start the new direct listener. Repeat the checks above from loopback and externally, including IPv6 wherever advertised. Verify the expected services are enabled across reboot, then cancel rollback. Keep the old configuration and guest available until recovery has been tested.

To roll back, stop the new listener, restore the previous deployment interlock and renewal hooks, verify the old guest, run `nginx -t` and restart the previous service. Restore its boot state and retest both sites. A static symlink change alone cannot restore either the listening process or the in-memory catalog.
