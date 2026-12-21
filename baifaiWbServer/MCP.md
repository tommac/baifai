# Public documentation over MCP

Connect a Streamable HTTP client to `https://baifai.dev/mcp` for read-only access to public documentation. No authentication is required. The production HTTPS host forwards this path to the built-in MCP service on a private Unix socket. Local stdio uses the same tools and documents without a public address. A build or a generated client entry does not register a remote server, enable a client or demonstrate public availability.

## Local use

Install the [site prerequisites](../website/README.md#build-and-check) and [server prerequisites](DIRECT.md#build-and-test). From the repository root run

```sh
python3 -B website/check.py --prover ../BAIFAIProver/website/build.py
make wb-mcp
```

The first command replaces the generated site. Omit the Prover argument only for a base-site test. For an actual release, run the full site check with the pinned CLI as described in the [website guide](../website/README.md#production-pages-and-icons).

The second command builds the guest and native executables, runs the transport checks and packages the verified site. To start Codex with BAIFAI enabled for just that session, run

```sh
target/baifai-mcp/codex-with-baifai
```

The launcher forwards CLI arguments. Use `target/baifai-mcp/codex-with-baifai mcp get baifai` to check the configuration. The bundle also includes `client.json` in the common `mcpServers` format and `codex.toml` as a Codex configuration fragment. Both contain absolute paths specific to this machine. They leave existing client settings alone. Each client starts the server on demand using the following command.

```sh
target/baifai-mcp/wb-direct -mcp-stdio "$PWD/target/baifai-mcp"
```

For another release set `MCP_OUTPUT` to a fresh directory. Set `WB_TEST_SITE` to test and package a checked site from a different directory. A local client keeps its snapshot until relaunched. Never publish the local directory, which contains platform-specific executables and client paths.

## Tools and scope

On the production Linux socket, [native Beacon](../native/linux/) handles stateless JSON-RPC and uses a precomputed public index. For the optional direct and stdio transports, the [official Go SDK](https://github.com/modelcontextprotocol/go-sdk) handles MCP negotiation, JSON-RPC, typed arguments and response schemas. Both tools provide structured content and JSON text with matching values, following the [search and fetch interface](https://developers.openai.com/api/docs/mcp).

| Tool | Example arguments | Result |
|---|---|---|
| `search` | `{"query":"typed holes"}` | Up to eight results with `id`, `title` and `url` |
| `fetch` | `{"id":"/agents/#inspect-a-typed-hole"}` | One result with its full section `text` and citation URL |

Clients can also use `resources/list` and `resources/read`. Each registered URI is the exact public citation URL, including its fragment where applicable. A read returns the same plain text as `fetch`. Unknown URLs are rejected without network access.

The Linux build embeds the public catalog and indexes words and headings at compile time. The direct listener builds its index at startup. Search weights rare words, exact heading matches and section identifiers. Fetch only accepts IDs already in that catalog. Client requests cannot select a filesystem path, initiate an outbound fetch, run code or modify the release. No AI provider account, key or external indexing service is needed.

The guest authorizes the MCP route on the canonical HTTPS host. The protocol implementation and ranking are native code outside the guest proof. The endpoint accepts stateless Streamable HTTP POST requests with a single JSON-RPC object per request, returns 405 for GET, checks Origin when present and rejects noncanonical paths. It limits bodies to 64 KiB and search queries to 512 bytes and 32 terms. There are four native workers (16 slots in the optional Go transport), with a per-peer allowance of 10 requests per second and a burst of 30. No Booksetter data, request headers containing credentials or customer content enter the documentation catalog.

## Release choices

Use exactly one public path for the same release ID.

- **Direct listener.** Follow [the direct deployment guide](DIRECT.md). The normal listener includes the MCP handler. Start the matching origin first. The listener requires a valid catalog on startup.
- **Current Nginx listener.** Keep the existing virtual hosts and follow the [origin rollout](README.md#deployment-and-recovery) for a new versioned guest, adapter and content bundle. Install [wb-mcp@.service](deploy/wb-mcp@.service) and the [native override](deploy/native-mcp.conf) in `/etc/systemd/system/wb-mcp@ID.service.d/native.conf` for this new instance only. Reload the systemd manager and start the matching instance. The override runs the same `wbserver` executable with `--mcp` and preserves the previous release for rollback. This mode binds a private Unix HTTP socket only. Define `limit_req_zone $binary_remote_addr zone=baifai_mcp:1m rate=10r/s;` once in the Nginx HTTP context. Replace `RELEASE` in [mcp.nginx](deploy/mcp.nginx) with the reviewed ID and include the resulting location only in the canonical baifai.dev HTTPS block. Keep the existing Booksetter configuration and its deployment interlock intact. Keep its origin instance enabled if the two sites use separate release IDs. Check the socket group, both guest socket paths, `systemd-analyze verify` and `nginx -t` on the host. Rehearse privately before the public reload.

For either choice, compare the site catalog with the release manifest. Verify both sites and the certificate names, initialize an MCP client, list the two read-only tools, search and fetch a real citation, read its resource and verify its anchor on the served page. Check a foreign Origin, oversized request, unknown ID and an ordinary static POST. Retain the prior guest and configuration until the checks pass. Roll back the site, guest and listener together. Public directory listings and client registration are separate from hosting.

## Discovery checks

The site builder runs [discovery.py](../website/discovery.py) after the optional Prover overlay. It generates page-specific JSON-LD and breadcrumbs, the [agent guide](../website/content/agents.md), a short index, full text and a public section catalog. The service description at `/agents/mcp.json` is a site-provided JSON file for clients and humans. It does not imply automatic MCP discovery by every crawler.

The [website check](../website/check.py) verifies site coverage and every citation target. The [transport tests](direct/mcp_test.go) use the SDK client over in-memory HTTPS, including the guest authorization path. The regression queries check local ranking only. External search engines control their own crawl schedules, inclusion, ranking and citations.
