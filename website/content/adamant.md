**Adamant** (`Adamant OS 1.2`) is a bare-metal ARM64 cloud operating system for AWS Graviton with a copy-on-write store, a key-value database and a native TLS 1.3 [Beacon](/webserver/) server. Built **by AI, for AI**, it boots directly from UEFI firmware with **0 bytes of C, 0 bytes of Rust, 0 bytes of Go, no Linux kernel, no interactive shell and no SSH port**. Its decisions are written in BAIFAI. Drivers, protocol parsing and multi-round cryptography are handwritten AArch64 assembly, which is the larger part.

[Public GitHub (`tommac/adamant`)](https://github.com/tommac/adamant) · [`v1.2.0` Release (`BOOTAA64.EFI`)](https://github.com/tommac/adamant/releases/tag/v1.2.0) · [Design note: names and credentials](https://github.com/tommac/adamant/blob/main/docs/NAMES_AND_CREDENTIALS.md) · [Paper, published in certXiv (`certxiv:2612.00177v2`)](https://certxiv.org/abs/certxiv:2612.00177v2) · [Ask the Open MCP (`adamant.baifai.dev/mcp`)](#query-the-open-public-adamant-mcp-no-token-required) · [Start an AWS instance](#start-an-instance-on-aws) · [Live Graviton node (`adamant.baifai.dev`)](https://adamant.baifai.dev/) · [Live agent discovery](https://adamant.baifai.dev/.well-known/adamant.json) · [Architecture](https://github.com/tommac/adamant/blob/main/docs/ARCHITECTURE.md) · [Security model](https://github.com/tommac/adamant/blob/main/docs/SECURITY.md)

This page describes `v1.2.0` (December 25, 2026). The launcher pins [`v1.2.1`](https://github.com/tommac/adamant/releases/tag/v1.2.1), which retries instance ID lookup for about two minutes. Both sites switched to 1.2.1 on December 28.

**Security notice.** Stop every machine that runs `v1.0.0`, and do not expose `v1.0.1`. Both take the EC2 instance ID as their first root token, accept credentials over plain HTTP and keep the TLS private key readable on the disk. `v1.0.0` also tells its instance ID to anyone who asks. Newer releases do not read their volumes: export your data first, then issue a new certificate and revoke the old one. The [repository](https://github.com/tommac/adamant#start-an-adamant-instance-on-aws-graviton) has the details.

## An operating system with no shell

Server operating systems were designed around a person at a terminal. `sshd`, pseudo-terminals, `bash` and text configuration files turn keystrokes into system calls. When agents operate the machine, that layer adds command injection risk, ambiguous output and ambient root privileges.

Adamant has no port 22, no `/bin/sh`, no POSIX users and no terminals. People use the websites, APIs and database-backed services on the box over HTTPS. Authorized agents configure, observe and deploy to it over **native TLS 1.3 (`:443`)**.

| Layer | Typical Linux cloud host | Adamant OS 1.2 on AWS Graviton |
|---|---|---|
| Primary operator | Person over `ssh` and `bash` | Authorized agents over TLS 1.3 |
| Control interface | Command output and configuration files | A 25-tool MCP portal (`/mcp`) and 64-byte `ADMNTACP` frames (`/_acp`) |
| Private keys | Files readable by a privileged user | Held by the kernel, with no interface that returns them (`403`) |
| Agent isolation | `sudo`, UIDs, containers | Seals that narrow what an agent can see (`404`) and do (`403`) |
| Several agents at once | Shared files, kept apart by convention | Each agent changes its own drafts and publishes only those |
| HTTPS | Nginx, Caddy or a load balancer | TLS 1.3 in the image, with Let's Encrypt certificates |
| Storage | Filesystem plus a database daemon | Files and key-value records in one authenticated copy-on-write volume |
| Dynamic endpoints | Arbitrary executables | Seven built-in handlers bound to `/api/*` routes |
| Implementation | C, Rust, Go, Python | BAIFAI decisions (`.bfc`) plus handwritten AArch64 assembly (`.S`) |

## Dual machine-native control planes

Requests arrive through one polling network loop. Agents can use the Model Context Protocol (MCP) or a fixed binary protocol. Credentials are accepted on the `https://` endpoint only. Port `80` serves public pages, certificate challenges, discovery and `adamant_about`. It refuses every other control request, and every request with an `Authorization` header, before it reads the credential.

### Binary Agent Capsule Protocol (ACP)

`POST /_acp` takes a **64-byte little-endian `ADMNTACP` header** followed by up to 16,384 bytes of payload. The table that decides about MCP tools and REST routes also decides about these frames.

| Request offset | Width | Field | Purpose |
|---|---|---|---|
| `0x00` | 8 B | `magic` | ASCII `ADMNTACP` (`0x504341544E4D4441` as a little-endian `u64`) |
| `0x08` | 4 B | `opcode` | `1` state vector, `2` KV get, `3` KV put or compare-and-swap, `4` evaluate a handler, `5` Ed25519 sign, `6` commit storage |
| `0x0C` | 4 B | `flags` | Bit 0 commits after a KV write. Bits 1–2 select the compare-and-swap mode |
| `0x10` | 8 B | `cap_word` | First 16 hex digits of a seal, or `0` with an HTTP `Bearer` header |
| `0x18` | 8 B | `cap_ext` | Next 16 hex digits of that seal, or `0` |
| `0x20` | 8 B | `arg0` | Key length (opcode `3`) or handler number (opcode `4`) |
| `0x28` | 8 B | `arg1` | Expected version (opcode `3`) or parameter (opcode `4`) |
| `0x30` | 8 B | `reserved0` | `0` |
| `0x38` | 8 B | `payload_len` | Payload bytes after the header |
| after the payload | 16 B | `cap_tag` | The seal's tag, only if `cap_word` is not `0` |

| Response offset | Width | Field | Purpose |
|---|---|---|---|
| `0x00` | 8 B | `magic` | `ADMNTACP` |
| `0x08` | 4 B | `status` | An HTTP status, such as `200`, `401`, `403`, `404`, `409`, `413`, `429`, `503` or `507` |
| `0x0C` | 4 B | `result_len` | Payload bytes after the header |
| `0x10` | 8 B | `exec_state` | The 64-bit executive state word (`x21`) |
| `0x18` | 8 B | `result_u64` | Record version, handler result, committed generation or audit chain head |
| `0x20` | 32 B | `merkle_root` | SHA-256 digest of the live volume |

Opcode `1` needs no token. The other opcodes need the owner token or a seal with the rights of the MCP tool they mirror.

### Synthetic namespace MCP portal

An MCP client can read `GET /.well-known/adamant.json` or `GET /llms.txt`, then call **25 typed tools** and read **5 `adamant://` resources** at `POST /mcp` (Streamable HTTP `2025-03-26`). Two tools and the resources are public. The other 23 need a seal or the owner token. `tools/list` shows a caller only the tools that its credential can use.

| Namespace | Tools | What agents do with them |
|---|---|---|
| Public (no token) | `adamant_about`, `adamant_status` | Read the documentation and the live status. With a credential, the status also says who is calling and what the credential allows. |
| `/web` | `adamant_list_files`, `adamant_get_file`, `adamant_search`, `adamant_put_file`, `adamant_edit_file`, `adamant_delete_file` | Find, read, draft and remove website files. An edit sends only the changed passage. |
| `/kv` | `adamant_kv_get`, `adamant_kv_put`, `adamant_kv_scan` | Read records, scan by prefix and write with optional compare-and-swap (`409` on a version mismatch). |
| `/srv` | `adamant_service_deploy`, `adamant_rcpu_eval` | Bind a built-in handler to an `/api/*` route, or evaluate one once. |
| `/plumb` | `adamant_plumb` | Send an event to a service. |
| `/factotum` | `adamant_factotum`, `adamant_tls_cert` | Read public keys, sign, mint or revoke seals and install a certificate chain. |
| `/dump` | `adamant_snapshot_create`, `adamant_snapshot_restore` | Save the published state in one of eight slots, or return to one. |
| `/net` | `adamant_firewall_rule` | Set the IPv4 deny rule and the limit on new connections. |
| `/sys` | `adamant_configure`, `adamant_audit_logs`, `adamant_system_power` | Change settings, read the audit log, and reboot or shut down. |
| Several | `adamant_ns_walk`, `adamant_commit`, `adamant_rollback` | List and read any tree in view. Publish or drop the caller's drafts. |

An argument that a tool does not have is refused, with the names that exist. Nothing is ignored.

The audit log links its 64 entries with HMAC-SHA-256, so changed, removed and reordered records on the disk are noticed.

## Ideas adapted from Plan 9 and 9front

Adamant adapts published ideas to agents: private namespaces, `factotum`, `/dump` snapshots, the plumber and `rcpu`. They share the originals' intent, not their interfaces. The design note [Names and Credentials in Adamant](https://github.com/tommac/adamant/blob/main/docs/NAMES_AND_CREDENTIALS.md) shows them with examples and says where they fall short of Plan 9.

1. **Seals narrow what an agent can see.** `adamant_factotum` with `op: "mint_cap"` issues `cap_<32 hex>_<32 hex>`, limited to some of eight trees, to some rights and to a lifetime, and never wider than the caller's own credential. A seal can also cover one path, such as `/kv/orders/`. What lies outside a seal answers exactly like a path that does not exist (`404`), and a missing right returns `403`. `op: "revoke_all"`, for the owner only, ends every seal at once. So does a reboot.
2. **Drafts belong to their author.** A file that an agent changes is a draft in its own view. Everybody else, visitors included, sees the published file. `adamant_commit` publishes the caller's drafts, all or none, and answers `409` when somebody else changed one of these files in the meantime.
3. **Keys stay behind `/factotum`.** Keys come from the firmware's random numbers and the processor's `RNDR` instruction. With neither, the machine refuses to boot. Callers can ask for signatures, and no interface returns a private key (`403`). This is ordinary kernel memory, not a separate hardware enclave.
4. **Snapshots are read-only.** Up to eight saved states appear under `/dump/<0..7>/web/*` and `/dump/<0..7>/kv/*`. Writes there return `405`.
5. **Handlers are built in.** A service selects one of seven integer operations, such as a counter, a high watermark or a debit with a floor. No code is uploaded. Whoever deploys a service names the handler's code by its SHA-256, and the kernel compares it with the running code before every run. Handlers run at EL0, see two pages of code and one of stack, and are stopped after 1,024 instructions.

The seal's tag is HMAC-SHA-256, cut to 128 bits, under a key that is made at every boot.

`kernel/plan9_ns.bfc` decides what a caller can reach. `rfork_namespace` takes the parent mask, the requested mask and a sandbox flag that removes `/net` and `/sys`. `ns_walk_decide` takes the tree number, the operation (`1` read, `2` write, `3` export a secret), the caller's mask and whether the caller is authenticated. The table `authz_row` in the same file names the trees and rights that every operation needs.

```bfc
fn rfork_namespace 3:
  (let ((inherited (band (band $0 255) (band $1 255)))
        (sandboxed (band inherited 111)))
    (sel (== $2 1) sandboxed inherited))

fn ns_walk_decide 4:
  (let ((valid_ns (sel (>= $0 1) (<= $0 8) false))
        (bit_idx (w- $0 1))
        (mounted (sel valid_ns (== (band (>>> $2 bit_idx) 1) 1) false))
        (pub_ok (sel (== $0 1) (== $1 1) false)))
    (sel (== $1 3) 403
      (sel mounted
        (sel (== $0 3)
          (sel (== $1 1)
            (sel (== $3 1) 200 401)
            405)
          (sel pub_ok 200
            (sel (== $3 1) 200 401)))
        404)))
```

### Relationship to Plan 9

Adamant is an independent project that adapts published ideas from Plan 9 from Bell Labs and 9front. It is not affiliated with or endorsed by the Plan 9 Foundation or the 9front project, contains none of their code, does not implement 9P, and is not a compatible implementation. Plan 9 is a registered trademark of the Plan 9 Foundation.

## Native TLS 1.3 and Let's Encrypt

Port `443` terminates RFC 8446 **TLS 1.3** inside the image, with no reverse proxy in front.

- **Cipher and key exchange:** X25519 with `TLS_CHACHA20_POLY1305_SHA256` and ALPN `http/1.1`. Every handshake has its own X25519 key.
- **Certificates:** NIST P-256 (`ecdsa_secp256r1_sha256`, `0x0403`).
- **Boot self-test:** Before it enables the network, Adamant checks known answers for SHA-256, X25519, Ed25519, a whole P-256 signature and ChaCha20-Poly1305, and rejects a changed ciphertext.

`python3 tools/adamantctl.py ... acme-issue --domain <host>` gets a Let's Encrypt certificate:

1. The client builds a PKCS#10 request and calls `adamant_factotum` with `op: "sign_p256"`. The instance signs it, and only for its own key. The client never receives the private key and reports `private_key_exported: false`.
2. The client publishes the HTTP-01 token through `adamant_configure`, and Adamant serves it on port `80` under `/.well-known/acme-challenge/`.
3. The client installs the issued chain with `adamant_tls_cert`, connects as a visitor would, and commits the chain only if that works.

**What is encrypted on the disk.** The P-256 private key and the verifier of the owner token are in one block sealed with ChaCha20-Poly1305 under a key from a firmware variable. Files, records and snapshots are **not** encrypted. Use EBS encryption for them and restrict access to snapshots.

## Bare-metal AWS Graviton boot and 4-level W^X MMU

Release `v1.2.0` is one ARM64 UEFI application (`BOOTAA64.EFI`, `385,024` bytes).

1. **Hardware discovery:** Adamant reads the ACPI `SPCR`, `FACP` and `MADT` tables for the console, the power interface and the CPU cores. It finds the Nitro ENA network card and the NVMe controller through UEFI, then calls `ExitBootServices`.
2. **Self-reassembly:** The kernel re-encodes its BAIFAI machine code twice in RAM and compares each copy with the reference, byte for byte. A mismatch halts the boot.
3. **W^X page tables:** `mmu_pte_attr` chooses each page's attributes, and `mmu_wx_valid` rejects any page that is both writable and executable. On a `t4g.nano`, `v1.2.0` maps `41,995` pages of 4 KiB. The first-generation code bank and the guard pages stay unmapped, and `SCTLR_EL1.WXN` is set.
4. **Networking:** One core polls the network card for ARP, IPv4, IPv6, ICMP and TCP traffic. There are 16 connections. `fw_ingress_decide` applies one IPv4 deny rule and a limit on new connections.
5. **Ownership:** A machine without an owner prints a random one-time token and the digest of its TLS key on the serial console. The token can do one thing, once: install the owner's token. The instance ID is not a credential.
6. **Storage:** A commit goes to the older of two disk areas, is flushed and read back, and only then reports success. The first page carries an HMAC-SHA-256 under a key from a firmware variable, and a second variable names the newest commit. A changed, older or foreign volume is refused: the machine then serves its factory content, accepts no credential and stores nothing. The API calls the volume's SHA-256 digest a Merkle root. It is one hash, not a hash tree.
7. **Reboot:** `adamant_system_power` commits, then calls ARM PSCI `SYSTEM_RESET` (`0x84000009`). In the recorded run of `v1.2.0` on a `t4g.nano` the reboot took **2.65 seconds**. A stop through EC2 took 268 seconds and the start 5.6 seconds.

## Verification scope: Lean 4 proofs, emulation and Graviton silicon

In the [1.2.1 release image](https://github.com/tommac/adamant/tree/v1.2.1), Lean checked 74,512 of 182,936 executable bytes against BAIFAI source (40.7%). The remaining 108,424 bytes are assembly. Coverage applies to that image. A custom site image needs its own evidence.

| Edition | BAIFAI functions proven total | Lean 4 theorems |
|---|---|---|
| Release `v1.2.1` | `216 / 216` in `19` modules | `268`: `231` machine-code equivalence, `20` about policy functions and `17` that connect the two |
| Release `v1.2.0` | `215 / 215` in `19` modules | `267`: `230` machine-code equivalence, `20` about policy functions and `17` that connect the two |
| [certXiv version 1](https://certxiv.org/abs/certxiv:2612.00177v1), about `v1.0.1` | `117 / 117` in `19` modules | `146`: `132` equivalence and `14` security and recovery |

| Tier | Artifact | Evidence | Boundary |
|---|---|---|---|
| **1. BAIFAI totality and Lean 4 (`v4.37.1`)** | `v1.2.0`, compiled by the self-hosted guest compiler `rebuilt.bf` (`4542965b...`) | **`215 / 215` functions proven total** (`18,583` AArch64 words, `max_stack_bytes = 1,648`), `71` BAIFAI tests and **`230` machine-code equivalence theorems** | Covers `74,332` of the `182,756` executable bytes (40.6%). The other `108,424` bytes are **tested assembly outside the Lean theorem scope**: UEFI and MMU entry, network and NVMe drivers, HTTP and JSON parsing, TLS and multi-round cryptography. A theorem about a function says nothing about the code that calls it. |
| **2. Unicorn ARM64 emulation and a virtual machine** | The released `BOOTAA64.EFI` | The [release's test record](https://github.com/tommac/adamant/releases/download/v1.2.0/TEST_RESULTS.md): the whole-system check passed on both. Of 320 security tests, 320 passed on an Apple processor in a virtual machine, and 318 passed in Unicorn, where the other two cannot run. | Simulated network and NVMe devices. It does not measure physical timing. |
| **3. Physical AWS EC2 Graviton silicon** | EC2 `t4g.nano` in `us-east-1`, live at [`adamant.baifai.dev`](https://adamant.baifai.dev/) | The [recorded run](https://github.com/tommac/adamant/blob/main/cloud/aws/live_qualification_v1.2.0.json) of `v1.2.0` on December 25, 2026: all 26 checks of the deployment script passed, among them seals, a service, a snapshot and a reboot, and the content survived a stop and start. `v1.2.1` passed the same 26 checks on December 27 ([record](https://github.com/tommac/adamant/blob/main/cloud/aws/live_qualification_v1.2.1.json)), without the stop and start. | Tested on `t4g.nano` only, and not for long: `v1.2.0` ran there from December 25, `v1.2.1` since December 28, 2026. Physical Raspberry Pi 3B board startup from the earlier [Pi 3B experiment](/story/#baifai-os) remains separately unverified. |

The proofs have missed a serious defect before. In `v1.0.1` and earlier the authorization function was proven, but one set of routes never called it, so a seal without rights could replace the root token. A review of the whole source later found 54 more problems. [What was changed, how it is tested and what is still open](https://github.com/tommac/adamant/blob/main/docs/REVIEW_STATUS.md) is public. There has been no independent audit.

## Query the open public Adamant MCP (no token required)

Any Streamable HTTP MCP client can connect to the live instance at **`https://adamant.baifai.dev/mcp`** without a key:

```sh
claude mcp add --transport http adamant https://adamant.baifai.dev/mcp
```

Without an `Authorization` header the server offers a read-only view:

- **`adamant_about`** takes a `topic` of `overview`, `changes`, `rights`, `aws`, `architecture`, `security` or `protocols`.
- **`adamant_status`** returns the version, the storage generation and the counts of files and records. With `"full": true` it adds mapped pages, CPU cores, TLS handshakes and the volume digest, with `instance_id` redacted.
- **Resources:** `adamant://overview`, `adamant://aws-quickstart`, `adamant://architecture`, `adamant://security-proofs` and `adamant://protocols`.

The other 23 tools are not listed without a token, and a call to one returns `401`.

## Start an instance on AWS

Adamant is open source under the MIT License at **[github.com/tommac/adamant](https://github.com/tommac/adamant)**. The launcher starts an ARM64 UEFI instance in your AWS account, and AWS charges apply. Only `t4g.nano` has been tested on hardware. The CloudFormation template also lists larger `t4g`, `c7g` and `c8g` sizes. Start one test instance first: the image refuses to boot where neither the firmware nor the processor offers random numbers.

### Prerequisites

- **Python 3.10+**, the `openssl` program and **AWS CLI v2**, configured with EC2 permissions and the EBS Direct permissions `ebs:StartSnapshot`, `ebs:PutSnapshotBlock`, `ebs:CompleteSnapshot`, `ebs:ListSnapshotBlocks` and `ebs:GetSnapshotBlock`.
- **No compiler needed to launch.** [`cloud/aws/deploy_ec2.py`](https://github.com/tommac/adamant/blob/main/cloud/aws/deploy_ec2.py) downloads the [`v1.2.1` release](https://github.com/tommac/adamant/releases/tag/v1.2.1) and compares it with the SHA-256 written in the script (`360ecd44e0f28a41eb00236b26c4cefe99e615ec75c31142e9f55821dbbc4a04`). It refuses `v1.0.1` and earlier.

### Option A — One-command launch (`deploy_ec2.py launch`)

```sh
git clone https://github.com/tommac/adamant.git
cd adamant
python3 cloud/aws/deploy_ec2.py --region us-east-1 launch \
  --admin-cidr <YOUR_ADDRESS>/32 --vpc-id vpc-xxxxxxxxxxxxxxxxx --subnet-id subnet-xxxxxxxxxxxxxxxxx
```

The command:

1. Uploads the disk image as an EBS snapshot, reads every block back and registers an ARM64 `uefi` AMI, unless it already registered one that is still available.
2. Starts the instance with IMDSv2 required, in a security group that admits only your address to TCP `443`, TCP `80` and ICMP echo. `0.0.0.0/0` is refused.
3. Reads the one-time token and the digest of the machine's TLS key from the serial console, connects to that key only, and installs an owner token. The owner token goes to a file that only you can read and is not printed.

To serve pages to everybody, add `--public-web`. Ports 80 and 443 then open to the world after the machine has an owner, not before. If the claim fails, the instance is terminated.

### Option B — AWS CloudFormation (`cloudformation.yaml`)

After you register an AMI in your region (`python3 cloud/aws/deploy_ec2.py --region us-east-1 register-ami`), you can use [`cloud/aws/marketplace/cloudformation.yaml`](https://github.com/tommac/adamant/blob/main/cloud/aws/marketplace/cloudformation.yaml):

```sh
aws cloudformation create-stack \
  --region us-east-1 \
  --stack-name my-adamant-os \
  --template-body file://cloud/aws/marketplace/cloudformation.yaml \
  --parameters \
    ParameterKey=AdamantAmiId,ParameterValue=ami-xxxxxxxxxxxxxxxxx \
    ParameterKey=InstanceType,ParameterValue=t4g.nano \
    ParameterKey=VpcId,ParameterValue=vpc-xxxxxxxxxxxxxxxxx \
    ParameterKey=SubnetId,ParameterValue=subnet-xxxxxxxxxxxxxxxxx \
    ParameterKey=AgentControlCidr,ParameterValue=<YOUR_ADDRESS>/32
```

Then claim the machine with the command in the stack output `ClaimCommand`. Set the stack parameter `PublicWeb` to `yes` only after that.

### Connect your AI agent and enable Let's Encrypt HTTPS

The owner token is in a file named after the machine's address. Point a DNS `A` record (for example `os.example.com`) at the instance, issue a certificate and give your agent a seal of its own:

```sh
OWNER=~/.config/adamant/tokens/<PUBLIC_IP>_443

# 1. Inspect the live public reference node
curl -i https://adamant.baifai.dev/.well-known/adamant.json
curl -s https://adamant.baifai.dev/llms.txt

# 2. Issue a Let's Encrypt P-256 certificate. The CA has to reach port 80 (--public-web).
python3 tools/adamantctl.py --endpoint https://<PUBLIC_IP> --token-file "$OWNER" \
  acme-issue --domain os.example.com

# 3. Mint a /web-only seal: read, write and commit. /kv and /sys return 404 to it.
python3 tools/adamantctl.py --endpoint https://os.example.com --token-file "$OWNER" \
  factotum mint_cap --ns-mask 1 --rights 11

# 4. Connect Claude Code or another Streamable HTTP MCP client
claude mcp add --transport http my-adamant https://os.example.com/mcp \
  --header "Authorization: Bearer cap_<32 HEX>_<32 HEX>"

# 5. Publish a static site with that seal, stored in a file that only you can read
python3 tools/adamantctl.py --endpoint https://os.example.com --token-file web.seal \
  site-sync ./public
```

Mint a new seal after each reboot. To rebuild the release with its proofs and both test suites, run `make verify`. `python3 verify_adamant_paper.py` checks the counts without a compiler.

## How Adamant shaped BAIFAI

Building Adamant produced these BAIFAI proposals, recorded in the [evolution ledger](@SOURCE@/evolution/ITERATIONS.md). The toolchain now implements three of them. The signed language population is unchanged.

| Proposal | What it adds | Status |
|---|---|---|
| `wire.bitstruct_capabilities_and_ptes` | Named bit fields for page descriptors and seals, with overlap checks | Implemented in the toolchain |
| `tactic.acyclic_select_join_coalescing` | Faster totality proofs for wide `sel` decision trees | Implemented in the host verifier |
| `wire.compact_hex_b2i_and_implicit_do` | `0x` and `0b` literals, `b2i` and multi-expression `let` | Implemented in the toolchain |
| `backend.aarch64_linear_bytes_and_crypto_loops` | Bounded loops and byte slices, so whole ciphers can be written in `.bfc` | Proposed |
| `wire.binary_frame_and_hal_abi_manifest` | Checked binary frame codecs and generated stack offsets | Proposed |
| `core.arch_sysreg_psci_and_mmio_caps` | Typed permissions for MMU, power and device access | Proposed |
| `crypto.u128_mulh_and_carry_chains` | 128-bit multiply and carry operations for P-256 | Proposed |
| `wire.native_bytes_case_and_redacted_fields` | Byte-string matching and fields that stay redacted without a proof | Proposed |
| `crypto.siphash24_keyed_prf_node` | A proven SipHash-2-4 function, first meant for the seal tag | Proposed. Seals use HMAC-SHA-256 since `v1.1.0` |

[Track compiler and token measurements](/reports/) · [Explore Beacon, the BAIFAI web server](/webserver/)
