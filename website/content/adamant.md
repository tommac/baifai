**Adamant** (`Adamant OS 1.0`) is a bare-metal ARM64 cloud operating system for AWS Graviton with a copy-on-write store, a key-value database and a native TLS 1.3 [Beacon](/webserver/) server. Built **by AI, for AI**, it boots directly from UEFI firmware with **0 bytes of C, 0 bytes of Rust, 0 bytes of Go, no Linux kernel, no interactive shell and no SSH port**. Its policy code is BAIFAI. Drivers, protocol parsing and multi-round cryptography are AArch64 assembly.

[Public GitHub (`tommac/adamant`)](https://github.com/tommac/adamant) · [White paper in certXiv](https://certxiv.org/abs/certxiv:2612.00177v1) · [`v1.0.1` Release (`BOOTAA64.EFI`)](https://github.com/tommac/adamant/releases/tag/v1.0.1) · [Ask the Open MCP (`adamant.baifai.dev/mcp`)](#query-the-open-public-adamant-mcp-no-token-required) · [Start an AWS instance](#start-an-instance-on-aws) · [Live Graviton node (`adamant.baifai.dev`)](https://adamant.baifai.dev/) · [Live agent discovery](https://adamant.baifai.dev/.well-known/adamant.json) · [Architecture](https://github.com/tommac/adamant/blob/main/docs/ARCHITECTURE.md) · [Security model](https://github.com/tommac/adamant/blob/main/docs/SECURITY.md)

This page describes the `v1.0.1` release and names `main` where the two differ.

## An operating system with no shell

Server operating systems were designed around a person at a terminal. `sshd`, pseudo-terminals, `bash` and text configuration files turn keystrokes into system calls. When agents operate the machine, that layer adds command injection risk, ambiguous output and ambient root privileges.

Adamant has no port 22, no `/bin/sh`, no POSIX users and no terminals. People use the websites, APIs and database-backed services on the box over HTTPS. Authorized agents configure, observe and deploy to it over **native TLS 1.3 (`:443`)**.

| Layer | Typical Linux cloud host | Adamant OS 1.0 on AWS Graviton |
|---|---|---|
| Primary operator | Person over `ssh` and `bash` | Authorized agents over TLS 1.3 |
| Control interface | Command output and configuration files | 64-byte `ADMNTACP` frames (`/_acp`) and a 23-tool MCP portal (`/mcp`) |
| Private keys | Files readable by a privileged user | Held by the kernel, with no interface that returns them (`403`) |
| Agent isolation | `sudo`, UIDs, containers | Bearer seals that narrow visible namespaces (`404`) and rights (`403`) |
| HTTPS | Nginx, Caddy or a load balancer | TLS 1.3 in the image, with Let's Encrypt certificates |
| Storage | Filesystem plus a database daemon | Files and key-value records in one copy-on-write volume with a SHA-256 digest |
| Dynamic endpoints | Arbitrary executables | Seven built-in BAIFAI handlers bound to `/api/*` routes |
| Implementation | C, Rust, Go, Python | BAIFAI policy (`.bfc`) plus audited AArch64 assembly (`.S`) |

## Dual machine-native control planes

Requests arrive through one polling network loop. Agents can use a fixed binary protocol or the Model Context Protocol (MCP). Send credentials only to the `https://` endpoint. Port `80` serves plain HTTP and does not redirect.

### Binary Agent Capsule Protocol (ACP)

`POST /_acp` takes a **64-byte little-endian `ADMNTACP` header** followed by up to 16,384 bytes of payload. The BAIFAI function `acp_frame_decide` in `kernel/plan9_ns.bfc` admits or rejects each frame. Assembly in `hal/arm64/services_http_mcp.S` reads the fields and packs the reply.

| Request offset | Width | Field | Purpose |
|---|---|---|---|
| `0x00` | 8 B | `magic` | ASCII `ADMNTACP` (`0x504341544E4D4441` as a little-endian `u64`) |
| `0x08` | 4 B | `opcode` | `1` state vector, `2` KV get, `3` KV put or compare-and-swap, `4` evaluate a handler, `5` Ed25519 sign, `6` commit storage |
| `0x0C` | 4 B | `flags` | Bit 0 commits after a KV write. Bits 1–2 select the compare-and-swap mode |
| `0x10` | 8 B | `cap_meta` | Seal metadata, or `0` with an HTTP `Bearer` header |
| `0x18` | 8 B | `cap_mac` | 64-bit seal tag |
| `0x20` | 8 B | `arg0` | Key length (opcode `3`) or handler number (opcode `4`) |
| `0x28` | 8 B | `arg1` | Expected version (opcode `3`) or parameter (opcode `4`) |
| `0x30` | 8 B | `reserved0` | `0` |
| `0x38` | 8 B | `payload_len` | Payload bytes after the header |

| Response offset | Width | Field | Purpose |
|---|---|---|---|
| `0x00` | 8 B | `magic` | `ADMNTACP` |
| `0x08` | 4 B | `status` | `200`, `201`, `400`, `401`, `403`, `404`, `409`, `413` or `500` |
| `0x0C` | 4 B | `result_len` | Payload bytes after the header |
| `0x10` | 8 B | `exec_state` | The 64-bit executive state word (`x21`) |
| `0x18` | 8 B | `result_u64` | Record version, handler result, committed generation or audit chain head |
| `0x20` | 32 B | `merkle_root` | SHA-256 digest of the live volume |

Opcode `1` needs no token. The other opcodes need a valid seal or the root token.

### Synthetic namespace MCP portal

An MCP client can read `GET /.well-known/adamant.json` or `GET /llms.txt`, then call **23 typed tools** and read **5 `adamant://` resources** at `POST /mcp` (Streamable HTTP `2025-03-26`). Two tools and the resources are public. The other 21 need a seal or the root token.

| Namespace | Tools | What agents do with them |
|---|---|---|
| Public (no token) | `adamant_about`, `adamant_status` | Read project documentation and live hardware status. `instance_id` is redacted for anonymous callers. |
| `/web` | `adamant_list_files`, `adamant_get_file`, `adamant_put_file`, `adamant_delete_file` | Read, stage and remove website files. |
| `/kv` | `adamant_kv_get`, `adamant_kv_put`, `adamant_kv_scan` | Read records, scan by prefix and write with optional compare-and-swap (`409` on a version mismatch). |
| `/srv` | `adamant_service_deploy`, `adamant_rcpu_eval` | Bind a built-in handler to an `/api/*` route, or evaluate one once. |
| `/plumb` | `adamant_plumb` | Send an event to a service port. |
| `/factotum` | `adamant_factotum`, `adamant_tls_cert` | Read public keys, sign, mint or revoke seals and install a certificate chain. |
| `/dump` | `adamant_snapshot_create`, `adamant_snapshot_restore` | Save the volume in one of eight slots, or roll back to a slot. |
| `/net` | `adamant_firewall_rule` | Set the IPv4 deny rule and the SYN burst cap. |
| `/sys` | `adamant_configure`, `adamant_audit_logs`, `adamant_system_power` | Change the security policy, cache mode, ACME challenge or root token, read the audit ring, and reboot or shut down. |
| Several | `adamant_ns_walk`, `adamant_commit`, `adamant_rollback` | Read any mounted tree, including `/dump/<0..7>/*`. Commit or discard staged changes. |

The audit ring links entries with 64-bit FNV-1a. That detects accidental corruption and reordering. It is not cryptographic tamper evidence.

## Ideas adapted from Plan 9 and 9front

Adamant adapts four published ideas to agents: private namespaces, `factotum`, Venti-style `/dump` snapshots and `rcpu`. They share the originals' intent, not their interfaces.

1. **Keys stay behind `/factotum`.** At every boot the kernel derives P-256, Ed25519 and X25519 keys, plus the seal key, by hashing timer readings, the network card's MAC address and the workspace address with SHA-256. It adds `RNDR` output when the CPU provides that instruction. Without `RNDR`, the seed has no hardware random source. A P-256 key saved by an earlier commit then replaces the new one. The other keys change on every boot, including the Ed25519 signing identity. Callers can request signatures, and `factotum_decide` answers any request for a raw private key with `403`. Adamant calls this an enclave. It is ordinary kernel memory, not a separate hardware enclave.
2. **Seals narrow what an agent can see.** An administrator calls `adamant_factotum` with `op: "mint_cap"` to issue `cap_<meta16hex>_<mac16hex>`. The new seal's namespaces and rights are the caller's own, masked by the request. A `/web`-only seal gets `404` for `/kv` or `/sys`, and a missing right returns `403`. `op: "revoke_all"` increments an epoch counter and invalidates every delegated seal at once. The epoch and the seal key live in RAM, so delegated seals also stop working after a reboot.
3. **Snapshots are read-only.** Up to eight saved volumes appear under `/dump/<0..7>/web/*` and `/dump/<0..7>/kv/*`. Adamant checks a snapshot's SHA-256 digest before reading it, and writes to `/dump` return `405`.
4. **Handlers are built in.** `adamant_service_deploy` and `adamant_rcpu_eval` select one of seven operations in `app_exec_node`: add, counter, 64-bit mix, multiply, clamp, high watermark and debit with a floor. No `.bf` file is uploaded. `app_admit_module` returns `422` unless the request sets `proven_total`, but that flag comes from the caller, and Adamant does not check a proof at admission. The handlers themselves are among the functions proven total at build time. They run in the kernel at EL1. If one faults, the exception handler returns `500` and the system keeps running.

The seal tag comes from `cap_compute_mac` in `kernel/capabilities.bfc`. It is a 64-bit keyed mix: two xor-shift-multiply rounds under a 128-bit key held in RAM. `cap_verify` checks it in constant time. The tag is a fast structural guard, **not a cryptographic MAC**. The built-in `adamant_about` text in `v1.0.1` describes it more strongly than the code supports.

`kernel/plan9_ns.bfc` decides what a caller can reach. `rfork_namespace` takes the parent mask, the requested mask and a sandbox flag that removes `/net` and `/sys`. `ns_walk_decide` takes the tree number, the operation (`1` read, `2` write, `3` export a secret), the caller's mask and whether the caller is authenticated.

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

- **Cipher and key exchange:** X25519 with `TLS_CHACHA20_POLY1305_SHA256` and ALPN `http/1.1`. The server creates its X25519 key at boot and reuses it for every connection until the next boot. Anyone who obtains that key can decrypt recorded sessions from the same boot.
- **Certificates:** NIST P-256 (`ecdsa_secp256r1_sha256`, `0x0403`) by default, or Ed25519 (`0x0807`).
- **Boot self-test:** Adamant checks SHA-256 and ChaCha20-Poly1305 test vectors, rejects a tampered ciphertext and derives the RFC 6979 A.2.5 public key. It then signs a message with P-256 and checks the signature's length and leading byte, without verifying the signature.

`python3 tools/adamantctl.py ... acme-issue --domain <host>` gets a Let's Encrypt certificate:

1. The client builds a PKCS#10 request and calls `adamant_factotum` with `op: "sign_p256"`. The instance signs it. The client never receives the private key and reports `private_key_exported: false`.
2. The client publishes the HTTP-01 token through `adamant_configure`, and Adamant serves it on port `80` under `/.well-known/acme-challenge/`.
3. The client installs the issued chain with `adamant_tls_cert`. `tls13_cert_chain_admit` accepts one to four certificates totaling 128 to 6,144 bytes.

**The P-256 private key is stored on disk.** Each commit copies it, unencrypted, into the volume header so the certificate still works after a reboot. No Adamant interface returns it, but anyone who can read the EBS volume or a snapshot of it can recover it. Restrict access to both.

## Bare-metal AWS Graviton boot and 4-level W^X MMU

Release `v1.0.1` is one ARM64 UEFI application (`BOOTAA64.EFI`, `229,888` bytes) in a 1 GiB GPT disk image.

1. **Hardware discovery:** Adamant reads the ACPI `SPCR`, `FACP` and `MADT` tables for the console, the power interface and the CPU cores. It finds the Nitro ENA network card by PCI ID and the NVMe controller by PCI class through UEFI, then calls `ExitBootServices`.
2. **Self-reassembly:** The kernel re-encodes its BAIFAI machine code twice in RAM and compares each copy with the reference, byte for byte. A mismatch halts the boot.
3. **W^X page tables:** `mmu_pte_attr` chooses each page's attributes, and `mmu_wx_valid` rejects any page that is both writable and executable. In emulation `v1.0.1` maps `8,229` pages of 4 KiB: `120` read-only executable, `8,061` writable non-executable and `48` device pages. The first-generation code bank and the guard pages stay unmapped. On hardware Adamant also sets `SCTLR_EL1.WXN`.
4. **Networking:** One core polls the network card for ARP, IPv4, IPv6, ICMP and TCP traffic. `fw_ingress_decide` applies one IPv4 deny rule and a shared SYN token bucket. At boot, IMDSv2 supplies the instance ID, which becomes the first root token unless user data sets `ADAMANT_TOKEN=`.
5. **Storage:** A commit writes the whole volume to the inactive of two rings, marks it valid, reads it back and checks its SHA-256 digest before switching. At boot `cow_recover_root` picks the newest valid ring. The source calls this digest a Merkle root. It is one SHA-256 hash over the tables and data, not a hash tree.
6. **Reboot:** `adamant_system_power` with `action: "reboot"` commits storage and calls ARM PSCI `SYSTEM_RESET` (`0x84000009`). Recorded recoveries on EC2 `t4g.nano` took **2.65 to 3.18 seconds**.

## Verification scope: Lean 4 proofs, emulation and Graviton silicon

Proofs, emulation and cloud hardware are separate kinds of evidence. The counts depend on the edition:

| Edition | BAIFAI functions proven total | Lean 4 theorems |
|---|---|---|
| Release `v1.0.1` | `117 / 117` in `19` modules | `132` machine-code equivalence |
| [certXiv edition](https://certxiv.org/abs/certxiv:2612.00177v1) | `117 / 117` in `19` modules | `146`: `132` equivalence and `14` security and recovery |
| `main`, checked December 23, 2026 | `121 / 121` in `19` modules | `153`: `136` equivalence and `17` security and recovery |

The `main` counts are the output of `verify_adamant_paper.py`.

| Verification tier | Artifact | Evidence | Boundary |
|---|---|---|---|
| **1. BAIFAI totality and Lean 4 (`v4.37.1`)** | `v1.0.1`, compiled by the self-hosted guest compiler `rebuilt.bf` (`4542965b...`), `program_id` `831d8055ef95653b...` | **`117 / 117` functions proven total** (`9,274` AArch64 words, `max_stack_bytes = 976`), `8 / 8` guest test suites and **`132` machine-code equivalence theorems** | Covers `37,096` bytes of straight-line decision code in a `229,888`-byte image. UEFI and MMU entry, network and NVMe drivers, HTTP and JSON parsing, seal minting and multi-round cryptography are **audited assembly outside the Lean theorem scope**. |
| **2. Unicorn ARM64 emulation** | `tools/check_emulation.py` booting `BOOTAA64.EFI` | **9 of 9 stages passed**: tamper rejection, boot and page audit, IPv6, TLS 1.3 with ACP and MCP, signing and seals, storage and fault recovery, firewall and audit, cold reboot, and PSCI reset | Software CPU with simulated network and NVMe devices. It does not measure physical timing. |
| **3. Physical AWS EC2 Graviton silicon** | EC2 `t4g.nano` in `us-east-1`, live at [`adamant.baifai.dev`](https://adamant.baifai.dev/) | The [recorded qualification run](https://github.com/tommac/adamant/blob/main/cloud/aws/live_qualification.json) used `v1.0.0`: `8,222` mapped pages, seal isolation and revocation, a KV debit kept across a reboot, and recovery in `2.65` seconds. On December 23, 2026 the live node reported `8,229` mapped pages and served a four-certificate Let's Encrypt P-256 chain that macOS `curl` accepted. | Tested on `t4g.nano` only. Physical Raspberry Pi 3B board startup from the earlier [Pi 3B experiment](/story/#baifai-os) remains separately unverified. |

## Query the open public Adamant MCP (no token required)

Any Streamable HTTP MCP client can connect to the live instance at **`https://adamant.baifai.dev/mcp`** without a key:

```sh
claude mcp add --transport http adamant https://adamant.baifai.dev/mcp
```

Without an `Authorization` header the server offers a read-only view:

- **`adamant_about`** takes a `topic` of `overview`, `aws`, `architecture`, `security` or `protocols`.
- **`adamant_status`** returns live status: mapped pages, CPU cores, TLS handshakes, storage generation and the volume digest, with `instance_id` redacted.
- **Resources:** `adamant://overview`, `adamant://aws-quickstart`, `adamant://architecture`, `adamant://security-proofs` and `adamant://protocols`.

The other 21 tools return `401` without a token.

## Start an instance on AWS

Adamant is open source under the MIT License at **[github.com/tommac/adamant](https://github.com/tommac/adamant)**. The launcher starts an ARM64 UEFI instance in your AWS account, and AWS charges apply. Only `t4g.nano` has been tested on hardware. The CloudFormation template also lists larger `t4g`, `c7g` and `c8g` sizes.

### Prerequisites

- **Python 3.10+** and **AWS CLI v2**, configured with EC2 permissions and the EBS Direct permissions `ebs:StartSnapshot`, `ebs:PutSnapshotBlock` and `ebs:CompleteSnapshot`.
- **No compiler needed to launch.** Without a local build, [`cloud/aws/deploy_ec2.py`](https://github.com/tommac/adamant/blob/main/cloud/aws/deploy_ec2.py) downloads the [`v1.0.1` release](https://github.com/tommac/adamant/releases/tag/v1.0.1) and checks its SHA-256 (`4b30e17ef59300721c57155b0d4bd27366e9f59dde98673c62c9ac050c1cbe71`).

### Option A — One-command launch (`deploy_ec2.py launch`)

```sh
git clone https://github.com/tommac/adamant.git
cd adamant
python3 cloud/aws/deploy_ec2.py --region us-east-1 launch --instance-type t4g.nano
```

The command:

1. Uploads the disk image as an EBS snapshot and registers an ARM64 `uefi` AMI, unless it already registered one that is still available.
2. Creates or reuses the `adamant-os-sg` security group, which opens **only TCP `443`, TCP `80` and ICMP**.
3. Launches the instance with IMDSv2 required.
4. Waits for TLS on port `443`, then prints the endpoints and the first root token.

That token is the EC2 instance ID, which anyone with permission to list your instances can see. Replace it by calling `adamant_configure` with `rotate_token`, or set `ADAMANT_TOKEN=` in user data.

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
    ParameterKey=SubnetId,ParameterValue=subnet-xxxxxxxxxxxxxxxxx
```

### Connect your AI agent and enable Let's Encrypt HTTPS

Point a DNS `A` record (for example `os.example.com`) at the instance, issue a certificate and give your agent a scoped seal:

```sh
# 1. Inspect the live public reference node
curl -i https://adamant.baifai.dev/.well-known/adamant.json
curl -s https://adamant.baifai.dev/llms.txt

# 2. Issue a Let's Encrypt P-256 certificate and commit it to NVMe
python3 tools/adamantctl.py --endpoint https://<PUBLIC_IP> --token <INSTANCE_ID> \
  acme-issue --domain os.example.com

# 3. Mint a /web-only seal (/kv and /sys return 404 to this token)
python3 tools/adamantctl.py --endpoint https://os.example.com --token <INSTANCE_ID> \
  factotum mint_cap --ns-mask 1 --rights 11

# 4. Connect Claude Code or another Streamable HTTP MCP client
claude mcp add --transport http my-adamant https://os.example.com/mcp \
  --header "Authorization: Bearer cap_<META>_<MAC>"

# 5. Publish a static site with the scoped seal
python3 tools/adamantctl.py --endpoint https://os.example.com --token cap_<META>_<MAC> \
  site-sync ./public
```

Mint a new seal after each reboot. To rebuild the current `main` branch with its proofs and emulation stages, run `make verify`. `python3 verify_adamant_paper.py` checks the counts without a compiler.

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
| `crypto.siphash24_keyed_prf_node` | A proven SipHash-2-4 function to replace the current seal tag | Proposed |

[Track compiler and token measurements](/reports/) · [Explore Beacon, the BAIFAI web server](/webserver/)
