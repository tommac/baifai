**Adamant** (`Adamant OS 1.0`) is a bare-metal ARM64 cloud operating system, cryptographic storage engine and Native TLS 1.3 [Beacon](/webserver/) runtime written in BAIFAI for AWS Graviton. Built **by AI, for AI**, it boots directly from UEFI firmware into verified BAIFAI machine code with **0 bytes of C, 0 bytes of Rust, 0 bytes of Go, 0 bytes of Linux, no interactive shell and no SSH port**.

[Public GitHub (`tommac/adamant`)](https://github.com/tommac/adamant) · [`v1.0.1` Release (`BOOTAA64.EFI`)](https://github.com/tommac/adamant/releases/tag/v1.0.1) · [Ask the Open MCP (`adamant.baifai.dev/mcp`)](#query-the-open-public-adamant-mcp-no-token-required) · [Start an AWS instance](#start-an-instance-on-aws) · [Live Graviton node (`adamant.baifai.dev`)](https://adamant.baifai.dev/) · [Live agent discovery](https://adamant.baifai.dev/.well-known/adamant.json) · [TL;DR](https://github.com/tommac/adamant/blob/main/TLDR.md) · [Architecture](https://github.com/tommac/adamant/blob/main/docs/ARCHITECTURE.md)

## An operating system with no shell

Traditional server operating systems were designed around a human sitting at a teletype. Even in modern cloud deployments, `sshd` (`:22`), pseudo-terminals (`pty`), `bash`, environment variables and text configuration files exist to convert human keystrokes into character streams and parse them back into system calls. When autonomous AI agents are the primary operators of a machine, interactive shells introduce command-injection surfaces, ambiguous text output and ambient `UID 0` privileges without helping an agent verify or mutate system state.

Adamant eliminates port 22, `/bin/sh`, POSIX users and interactive terminals altogether. Humans use the websites, APIs and database-backed applications hosted on the box over standard HTTPS. Authorized AI agents configure, observe, deploy to and self-heal the operating system directly over **Native TLS 1.3 (`:443`)**.

| Layer | Legacy POSIX / Linux Cloud Host | Adamant OS 1.0 on AWS Graviton |
|---|---|---|
| Primary operator | Human sysadmin over `ssh` (`:22`) + `/bin/bash` | Authorized AI agents over Native TLS 1.3 (`:443`) |
| Control interface | Unstructured CLI stdout/stderr & mutable dotfiles | 64-byte binary `ADMNTACP` frames (`/_acp`) & 23-tool Plan 9 MCP (`/mcp`) |
| Credentials & secrets | Private keys stored as readable files on disk | Hardware-seeded `/factotum` enclave (`403` non-exportable scalars) |
| Multi-agent isolation | `sudo` / UIDs / container namespaces | Attenuated `rfork` capability seals (`404` unmounted namespace invisibility) |
| HTTPS & certificates | Nginx, Caddy or cloud load balancer in front of app | Bare-metal TLS 1.3 + zero-key-export Factotum Let's Encrypt ACME v2 |
| Filesystem & database | Separate ext4/XFS + external SQL/KV daemon | Unified dual-ring 256-bit SHA-256 Merkle CoW `/web` & ACID CAS `/kv` on NVMe |
| Dynamic server code | Arbitrary ELF binaries with ambient syscalls | Proof-carrying `.bf` capsules (`proven_total = true`, `422` otherwise) + 4 KiB guard pages |
| Kernel & userland languages | C / Rust / Go / Python | 100% BAIFAI (`.bfc` -> `.bf` -> AArch64) + audited ARM64 HAL `.S` |

## Dual machine-native control planes

Every control-plane and application request enters through the same zero-copy Nitro ENA polling loop and Native TLS 1.3 record layer on port `443`. Agents choose between a zero-ASCII binary wire protocol for high-frequency machine-to-machine orchestration and a self-describing Streamable HTTP Model Context Protocol portal for general LLM tool use.

### Binary Agent Capsule Protocol (ACP)

`POST /_acp` (`Content-Type: application/x-adamant-acp`) speaks fixed **64-byte `ADMNTACP` binary frames** validated and packed by totality-proven BAIFAI functions (`bf_acp_validate` and `bf_acp_pack_reply` in `services/acp/binary_acp.bfc`). No JSON tokenizer or string allocator runs on this path: an agent exchanges 64-bit registers, opcodes, the live BAIFAI executive state vector `x21`, the NVMe commit generation and the active 256-bit SHA-256 Merkle storage root in a single cache-line-sized frame.

| Byte Offset | Width | Field | Purpose |
|---|---|---|---|
| `0x00..0x07` | 8 B | `magic` | Fixed ASCII/u64 magic `ADMNTACP` (`0x41444d4e54414350`) |
| `0x08..0x09` | 2 B | `version` | Wire protocol version (`0x0001`) |
| `0x0A..0x0B` | 2 B | `opcode` | `1` Ping/State, `2` Telemetry, `3` Merkle Root, `4` KV CAS, `5` Deploy Capsule, `6` PSCI Reset |
| `0x0C..0x0F` | 4 B | `status` | `0` request, `200` OK, `401`/`403`/`404`/`409`/`422` deterministic fault code |
| `0x10..0x17` | 8 B | `arg0 / state` | Request operand 0 or live 64-bit BAIFAI executive state vector `x21` |
| `0x18..0x1F` | 8 B | `arg1 / gen` | Request operand 1 or active NVMe CoW superblock generation |
| `0x20..0x3F` | 32 B | `merkle_ digest` | Active 256-bit SHA-256 Merkle root covering `/web`, `/kv`, routes and TLS chain |

### Synthetic Plan 9 MCP portal

Any Model Context Protocol client pointed at an Adamant host can inspect `GET /.well-known/adamant.json` or `GET /llms.txt` to discover the node's capabilities and invoke **23 typed tools** (plus **5 citable `adamant://*` resources**) at `POST /mcp` (Streamable HTTP `2025-03-26`).

Unauthenticated public visitors (`Authorization` omitted) receive a clean, zero-token public knowledge and telemetry view (**`adamant_about`**, **`adamant_status`** with `instance_id` redacted, and `resources/list` + `resources/read`), while authenticated capability holders unlock all 21 OS control tools:

| Namespace Tree | Tools Exposed | What Agents Do With Them |
|---|---|---|
| Open public view (no token) | `adamant_about`, `adamant_status` + `adamant://*` resources | Query complete Adamant architecture, Lean 4 verification scope, 1-command AWS Graviton launch instructions and live sanitized Graviton `W^X` MMU / Merkle hardware telemetry from any compatible client. |
| `/web` | `adamant_deploy_file`, `adamant_delete_file`, `adamant_list_files`, `adamant_set_route` | Publish static HTML/CSS/JS/SVG assets, inspect SHA-256 content hashes and bind custom HTTP status/MIME routes at runtime. |
| `/kv` | `adamant_kv_get`, `adamant_kv_put`, `adamant_kv_cas`, `adamant_kv_delete`, `adamant_kv_scan` | Run strongly consistent key-value reads, prefix scans and atomic Compare-And-Swap (`409 Conflict` on version mismatch) database transactions backed by NVMe CoW. |
| `/srv` & `/plumb` | `adamant_capsule_deploy`, `adamant_rcpu_exec` | Mount proof-carrying BAIFAI `.bf` dynamic endpoints (`/api/*`) over KV state or run one-shot `rcpu` compute capsules inside hardware guard pages. |
| `/factotum` | `adamant_factotum_status`, `adamant_factotum_sign`, `adamant_cap_mint`, `adamant_cap_revoke_all`, `adamant_tls_cert` | Inspect public identities, request in-enclave Ed25519 or P-256 CSR/challenge signatures without exporting private keys, mint scoped sub-agent seals, revoke all delegations in `O(1)` and persist CA-signed X.509 chains. |
| `/dump` | `adamant_snapshot_create`, `adamant_dump_list`, `adamant_dump_read` | Seal immutable Venti-style point-in-time CoW generations (`/dump/0..7/*`) and read historical files or KV keys across reboots without rolling back live traffic. |
| `/net` & `/sys` | `adamant_configure`, `adamant_firewall_rule`, `adamant_audit_logs`, `adamant_system_power` | Configure strict CSP/ACME/token rotation, update CIDR ingress blocks or SYN rate limits, inspect the hash-chained audit ledger and trigger ~3 s ARM PSCI hardware reboots. |

## Plan 9 and 9front architecture for AI agents

Instead of cloning POSIX or running containers inside a Linux guest, Adamant adapts four foundational ideas from **Plan 9 from Bell Labs** and **9front**—per-process namespaces, `factotum`, Venti `/dump` and `rcpu`—to autonomous multi-agent systems:

1. **Hardware-seeded `/factotum` key enclave:** On first boot, Factotum mixes the ARM generic timer (`CNTVCT_EL0`), hardware entropy (`RNDR` when present), the Nitro ENA MAC address and the EBS NVMe controller serial through SHA-256 to derive non-exportable **NIST P-256 (`secp256r1`)**, **Ed25519** and **X25519** keys in RAM. Agents ask `/factotum` to sign challenges or PKCS#10 CSRs in-enclave; any request to read raw secret key material is unconditionally rejected (`403`) by `bf_ns_authorize`.
2. **Monotonic `rfork` capability seals (`cap_<meta>_<mac>`):** An admin agent never shares its master credential with worker agents. Instead, `adamant_cap_mint` issues a compact bearer token sealed by a 256-bit constant-time keyed SHA-256 MAC over `(factotum_epoch, role, rw_mask, ns_mask)`. `bf_rfork_derive` enforces monotonic attenuation (`child_mask = parent_mask & requested_mask`). If a web-publishing sub-agent holds `ns_mask = 0x01` (`/web` only), every other synthetic tree (`/kv`, `/factotum`, `/sys`) disappears from its namespace (`404 Not Found` rather than `403`). Calling `adamant_cap_revoke_all` increments the 16-bit Factotum epoch on NVMe, invalidating all previously minted sub-agent tokens in `O(1)`.
3. **Venti `/dump/0..7/*` immutable time-travel:** Every NVMe storage mutation writes into an inactive superblock ring (`LBA 2048` or `LBA 2304`) and verifies the full 256-bit SHA-256 Merkle root before flipping the active pointer. Up to eight sealed historical generations remain mounted read-only under `/dump/0..7/*`, allowing an auditing agent to compare yesterday's `/web` or `/kv` state without downtime while `bf_ns_authorize` proves `/dump` writes return `405`.
4. **Proof-carrying `/srv` and `rcpu` `.bf` capsules:** Dynamic server logic (`/api/*`) and remote compute tasks (`rcpu`) are uploaded as BAIFAI `.bf` binaries rather than native shell scripts or arbitrary ELF executables. `bf_capsule_admit` checks the module header and totality certificate (`proven_total = true`), rejecting unverified code with `422 Unprocessable Entity`, and executes admitted capsules inside a dedicated worker stack bracketed by unmapped 4 KiB hardware guard pages.

In `kernel/plan9_ns.bfc`, namespace invisibility, Venti immutability and Factotum secret-key non-exportability compile to branch-free totality-proven BAIFAI logic:

```bfc
module adamant_plan9_ns {
  fn bf_ns_authorize(cap_valid:i, cap_ns_mask:i, cap_rw:i, tree_id:i, is_write:i, is_secret_key:i)->i {
    let bit:i = (shl 1 (band tree_id 7)) in
    let mounted:b = (> (band cap_ns_mask bit) 0) in
    (sel (== cap_valid 0) 401
      (sel (not mounted) 404
        (sel (> is_secret_key 0) 403
          (sel (and (== tree_id 2) (> is_write 0)) 405
            (sel (and (> is_write 0) (== cap_rw 0)) 403 200)))))
  }
}
```

## Zero-key-export Native TLS 1.3 and Let's Encrypt

Adamant places **no reverse proxy, Nginx worker, Caddy sidecar or Cloudflare tunnel** ahead of BAIFAI. Port `443` terminates RFC 8446 **TLS 1.3** directly inside the bare-metal image:

- **Cipher suite & key exchange:** Ephemeral `X25519` ECDHE key schedule paired with `TLS_CHACHA20_POLY1305_SHA256` AEAD record protection, HKDF-SHA256 transcript derivation and RFC 7301 ALPN `"http/1.1"` negotiation.
- **Universal NIST P-256 (`0x0403`) & Ed25519 (`0x0807`) leaf signatures:** Because Apple's iOS/macOS `SecTrust` and LibreSSL reject Ed25519 X.509 certificates while commercial CAs issue `secp256r1` chains, Adamant implements constant-structure **4-limb CIOS Montgomery NIST P-256 (`ecdsa_secp256r1_sha256`, `0x0403`)** alongside `Ed25519` (`0x0807`). At boot, the executive runs an RFC 6979 Section A.2.5 deterministic ECDSA-P256-SHA256 known-answer self-test before accepting packets.
- **Zero-key-export Let's Encrypt ACME v2 provisioning:** Running `python3 tools/adamantctl.py acme-issue --domain <host>` provisions a publicly trusted Let's Encrypt certificate chain without the private key ever existing outside the instance's `/factotum` RAM enclave:
  1. `adamantctl.py` builds a PKCS#10 Certificate Signing Request (`TBS`) for `<host>` and calls `adamant_factotum_sign` (`action: "sign_p256"`). Factotum signs the SHA-256 digest in-enclave and returns `private_key_exported: false`.
  2. The client publishes the ephemeral HTTP-01 token to `/.well-known/acme-challenge/<token>`. On port `80`, totality-proven `bf_http80_action` (`crypto/tls13.bfc`) serves `GET`/`HEAD /.well-known/acme-challenge/*` directly and returns `301 Moved Permanently` to `https://` for every other path.
  3. Once Let's Encrypt finalizes the order, `adamant_tls_cert` uploads the multi-certificate DER chain (up to 4 certificates / `8,184` bytes, guarded by `bf_tls_cert_store_admit`). Adamant commits the chain into NVMe `COW_TLS_OFF` under the 256-bit SHA-256 superblock Merkle root so browser-trusted HTTPS persists across cold hardware reboots.

## Bare-metal AWS Graviton boot and 4-level W^X MMU

Adamant ships as a single self-contained ARM64 UEFI application (`BOOTAA64.EFI`, `229,888` bytes) inside a 1 GiB GPT EFI System Partition + raw CoW NVMe image (`adamant.raw`):

1. **UEFI & ACPI hardware discovery:** Graviton UEFI firmware loads `BOOTAA64.EFI`, locates the ACPI 2.0 `RSDP` and `XSDT`, parses `SPCR` (16550/PL011 console), `FACP` (reset registers) and `MADT` (enumerating physical Graviton GICv3 CPU cores), scans PCIe ECAM Base Address Registers for the **Amazon Nitro ENA** NIC (`0x1d0f:0xec20`) and **EBS NVMe** controller (`0x1d0f:0x8061`), reads the UEFI memory map and calls `ExitBootServices`.
2. **Dual-generation BAIFAI self-reassembly:** Before enabling network queues, the executive runs two-generation native BAIFAI synthesis in RAM (`Gen1` -> `Gen2`), verifying byte-for-byte identity (`Gen1 == Gen2 == Reference`) and checking `os_initial` (`2004`).
3. **4-level ARMv8 `W^X` MMU enforcement:** Every 4 KiB page descriptor (`8,229` active PTEs: `120` read-only executable `RO+X` pages, `8,061` read-write non-executable `RW+NX` pages and `48` `Device-nGnRnE` MMIO BAR pages) is checked by totality-proven `bf_mmu_pte_attr` and `bf_mmu_wx_valid`. `Gen1` code buffers and 4 KiB guard pages around the kernel and capsule worker stacks are left unmapped. Active data caches are cleaned to the Point of Coherency (`dc civac`) before installing `MAIR_EL1`, `TCR_EL1`, `TTBR0_EL1` and `SCTLR_EL1` (`M = 1`, `WXN = 1`).
4. **Polling Nitro ENA, dual-stack IPv4/IPv6 & IMDSv2:** A zero-interrupt polling ring processes Ethernet, ARP, IPv4, IPv6 (`NDP` Neighbor Solicitation/Advertisement and `ICMPv6` Echo), TCP, per-client token-bucket rate limits and CIDR ingress filters (`net/firewall.bfc`), plus startup EC2 `IMDSv2` (`169.254.169.254`) session-token attestation.
5. **Sub-4-second ARM PSCI hardware reset:** Calling `adamant_reboot` (or binary ACP opcode `6`) flushes active NVMe queues and invokes ARM PSCI `SYSTEM_RESET` (`HVC #0`, `0x84000009`), rebooting physical EC2 `t4g.nano` silicon and restoring full Let's Encrypt TLS 1.3 and Merkle NVMe state in **2.65 to 3.18 seconds**.

## Verification scope: Lean 4 proofs, emulation and Graviton silicon

We keep formal machine-code proofs, full-system software emulation and physical cloud hardware evidence strictly separated:

| Verification Tier | Artifact & Scope | Verified Evidence | Explicit Boundary |
|---|---|---|---|
| **1. BAIFAI totality & Lean 4 (`v4.37.1`)** | `19` `.bfc` modules (`kernel`, `fs`, `db`, `crypto`, `net`, `services`, `tests`) compiled by self-hosted `rebuilt.bf` (`4542965b...`), `program_id` `831d8055ef95653b...` | **`117 / 117` functions proven total** (`baifai build-total`, `9,274` AArch64 words = `37,096` bytes, `max_stack_bytes = 976`), **`8 / 8` guest test suites**, and **`132` Lean 4 machine-code equivalence theorems** (`Arm64.lean`). | Covers straight-line `i64`/`bool` executive decisions, `W^X` PTE validators, Plan 9 capability/namespace gates, open MCP topic/redaction gates, ACP/HTTP/TLS/ACME policy, KV CAS logic and single-round crypto steps. Multi-round assembly loops (4-limb Montgomery P-256, Ed25519, X25519, SHA-256, ChaCha20-Poly1305), UEFI/MMU entry and polling ENA/NVMe drivers (`hal/arm64/*.S`) are **audited assembly outside the Lean theorem scope**. |
| **2. Unicorn ARM64 `W^X` emulation** | `tools/check_emulation.py` booting `BOOTAA64.EFI` (`229,888` B) with hardware-enforced 4-level page tables | **9 / 9 stages passed**: dual-gen self-reassembly, `8,229` `W^X` PTE audit, unauthenticated open MCP + `instance_id` redaction, guard-page worker fault trap recovery, IPv6 NDP/ICMPv6, CIDR firewall drop, OpenSSL P-256 TLS 1.3, custom-CA `CERT_REQUIRED` chain persistence across cold NVMe reboot, Venti `/dump/0` and PSCI reset. | Software CPU and synthetic PCIe ENA/NVMe device models on macOS host (`300M`-instruction per-exchange ceiling); does not substitute for physical Nitro hardware timing. |
| **3. Physical AWS EC2 Graviton silicon** | Bare-metal UEFI AMI `ami-04051613ea5eed0bc` on EC2 `t4g.nano` (`us-east-1`, 2 Graviton cores), live at [`adamant.baifai.dev`](https://adamant.baifai.dev/) | Zero-warning **4-certificate Let's Encrypt ECDSA-P256 chain** (`3,415` B) verified by strict macOS `curl`, iOS Safari/Chrome and Python `CERT_REQUIRED`; open unauthenticated `/mcp` (`adamant_about`, redacted `adamant_status` and 5 `adamant://*` resources); binary `/_acp`; Factotum in-enclave P-256 & Ed25519 signatures; `rfork` web sub-agent deploy + `O(1)` revocation; `/api/inventory` KV debits; **`2.65 s`–`3.18 s` live ARM PSCI hardware reboot recovery** ([qualification report](https://github.com/tommac/adamant/blob/main/cloud/aws/live_qualification.json)). | Qualified on AWS Nitro Graviton (`t4g.nano`). Physical Raspberry Pi 3B board startup from the earlier [Pi 3B serial experiment](/story/#baifai-os) remains separately unverified. |

## Query the open public Adamant MCP (no token required)

Anyone can point a Model Context Protocol client (Claude Code, Claude Desktop, Cursor, Windsurf, ChatGPT or Antigravity) directly at the live bare-metal AWS Graviton instance at **`https://adamant.baifai.dev/mcp`** without an API key or capability token:

```sh
# Add the live bare-metal BAIFAI Graviton OS as an open public server
claude mcp add --transport http adamant https://adamant.baifai.dev/mcp
```

When connected without an `Authorization` header, Adamant OS exposes a read-only public knowledge and hardware-telemetry surface directly from verified BAIFAI code:

- **`adamant_about`** (`topic`: `"overview"`, `"aws"`, `"architecture"`, `"security"` or `"protocols"`): explains Adamant's zero-shell BAIFAI design, Plan 9 `/factotum` + `rfork` + Venti architecture, 3-tier verification scope and copy-paste AWS Graviton launch commands.
- **`adamant_status`**: returns live hardware telemetry from the running `t4g.nano` Graviton silicon (`8,229` `W^X` PTEs, 2 SMP cores, TLS 1.3 handshake counter, `0` B C / `0` B Rust and active 256-bit SHA-256 NVMe Merkle root, with `instance_id` redacted).
- **5 citable resources** (`resources/list` and `resources/read`): `adamant://overview`, `adamant://aws-quickstart`, `adamant://architecture`, `adamant://security-proofs` and `adamant://protocols`.

All 21 OS mutation and private-namespace tools remain strictly gated by Factotum `Bearer` capability seals (`401` when unauthenticated).

## Start an instance on AWS

Adamant is open source under the MIT License at **[github.com/tommac/adamant](https://github.com/tommac/adamant)**. Anyone with an AWS account can boot an isolated bare-metal UEFI **AWS Graviton** instance (`t4g.nano` at ~$3/month or eligible for the AWS Graviton free trial, up through `c7g` and `c8g`) in about 60 seconds.

### Prerequisites

- **Python 3.10+** and **AWS CLI v2** configured (`aws configure`) with standard `ec2:*` permissions plus AWS EBS Direct snapshot write permissions (`ebs:StartSnapshot`, `ebs:PutSnapshotBlock`, `ebs:CompleteSnapshot`).
- **No compiler toolchain required to launch:** If `target/adamant/BOOTAA64.EFI` is not built locally, [`cloud/aws/deploy_ec2.py`](https://github.com/tommac/adamant/blob/main/cloud/aws/deploy_ec2.py) fetches the verified [`v1.0.1` release](https://github.com/tommac/adamant/releases/tag/v1.0.1) and checks its SHA-256 (`4b30e17ef59300721c57155b0d4bd27366e9f59dde98673c62c9ac050c1cbe71`) and `0B C / 0B Rust` manifest before uploading the 1 GiB GPT + UEFI + Merkle EBS snapshot.

### Option A — One-command launch (`deploy_ec2.py launch`)

```sh
git clone https://github.com/tommac/adamant.git
cd adamant
python3 cloud/aws/deploy_ec2.py --region us-east-1 launch --instance-type t4g.nano
```

`deploy_ec2.py launch` performs four steps automatically:

1. Uploads the sparse 1 GiB GPT + FAT32 EFI System Partition + dual-ring SHA-256 Merkle CoW image via AWS EBS Direct APIs and registers an ARM64 `uefi` AMI in your AWS account (`imds-support = v2.0`, `ena-support = true`).
2. Creates or reuses the `adamant-os-sg` security group exposing **only TCP `:443` (Native TLS 1.3), TCP `:80` (Beacon HTTP & ACME HTTP-01) and `ICMP`**—TCP port `22` (`SSH`) is never opened and no SSH daemon exists in the image.
3. Launches the Graviton instance with `IMDSv2` required (`HttpTokens=required,HttpPutResponseHopLimit=1`).
4. Polls port `443` until Native TLS 1.3 comes online (~20 seconds) and prints your `https://<PUBLIC_IP>/mcp` agent endpoint, `https://<PUBLIC_IP>/_acp` binary endpoint and initial root bootstrap token (`<INSTANCE_ID>`, e.g. `i-0abc123...`, read on first boot via IMDSv2).

### Option B — AWS CloudFormation (`cloudformation.yaml`)

Once you have registered an AMI in your region (`python3 cloud/aws/deploy_ec2.py --region us-east-1 register-ami`), you can provision reproducible stacks using [`cloud/aws/marketplace/cloudformation.yaml`](https://github.com/tommac/adamant/blob/main/cloud/aws/marketplace/cloudformation.yaml):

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

### Connect your AI agent and enable zero-key-export Let's Encrypt HTTPS

Point a DNS `A` record (for example `os.example.com`) at your instance's public IPv4 address, issue a browser-trusted Let's Encrypt ECDSA P-256 certificate chain without exporting the private key from `/factotum`, and hand a scoped capability seal to your AI agent:

```sh
# 1. Inspect the live public reference node (no -k needed)
curl -i https://adamant.baifai.dev/.well-known/adamant.json
curl -s https://adamant.baifai.dev/llms.txt

# 2. Issue & NVMe-persist a zero-key-export Let's Encrypt P-256 certificate on your instance
python3 tools/adamantctl.py --endpoint https://<PUBLIC_IP> --token <INSTANCE_ID> \
  acme-issue --domain os.example.com

# 3. Mint an attenuated /web-only sub-agent seal (/kv and /sys become 404 to this token)
python3 tools/adamantctl.py --endpoint https://os.example.com --token <INSTANCE_ID> \
  factotum mint_cap --ns-mask 1 --rights 11

# 4. Connect Claude Code or any Streamable HTTP MCP client over Native TLS 1.3
claude mcp add --transport http my-adamant https://os.example.com/mcp \
  --header "Authorization: Bearer cap_<META>_<MAC>"

# 5. Or publish a static site / reproduce all 130 Lean 4 proofs & 9 Unicorn W^X stages locally
python3 tools/adamantctl.py --endpoint https://os.example.com --token cap_<META>_<MAC> \
  site-sync ./public
make verify
```

## How Adamant shaped BAIFAI

Building a production cloud operating system and Native TLS 1.3 stack with zero C or Rust surfaced seven concrete BAIFAI language and native-backend improvements recorded in the [BAIFAI evolution ledger](@SOURCE@/evolution/ITERATIONS.md):

1. **Bounded byte & cryptographic loops (`core.bounded_for_bytes`):** Expressing multi-round SHA-256, ChaCha20-Poly1305, X25519 and Ed25519 loops directly inside `.bfc` under `build-total` and `Arm64.lean` instead of delegating iterative rounds to `.S` HAL helpers.
2. **Fixed-width endian binary codecs (`bytes.binary_frame_codec`):** First-class `u16be`/`u32be`/`u64le` slice readers and writers for 64-byte `ADMNTACP`, TLS 1.3 record headers, TCP/IPv6 packets and NVMe SQEs.
3. **Packed hardware descriptor bitstructs (`types.bitstruct_layout`):** Declarative bit-range layouts replacing manual shifts and masks across ARMv8 4-level `W^X` PTEs and Nitro ENA ring descriptors.
4. **Branch-free `sel` join-coalescing in DBM verification:** Keeping deep branch-free protocol decision trees (`plan9_ns.bfc`, `control_plane.bfc`) fast under strict difference-bound-matrix totality verification.
5. **Hexadecimal integer literals (`syntax.hex_int_literals`):** Native `0x...` literals in `.bfc` for hardware magic constants, ARMv8 system-register masks and PSCI function IDs (`0x84000009`).
6. **Capability-typed MMU, PSCI & PCIe BAR intrinsics (`core.arch_sysreg_psci_and_mmio_caps`):** Linear `ArchMmuCap`, `PsciCap` and `PciBarCap` tokens requiring a proven `bf_mmu_wx_valid` witness before `TTBR0_EL1` installation.
7. **Unsigned 128-bit multiply-high and carry chains (`crypto.u128_mulh_and_carry_chains`):** Adding `(umulh a b)` -> `UMULH` and `(uaddc a b cin)` / `(usubb a b bin)` -> `ADCS`/`SBCS` to Flat-SSA and `Arm64.lean` so 4-limb CIOS Montgomery NIST P-256 (`secp256r1`) compiles straight from `.bfc` with full Lean 4 equivalence proofs.

[Track compiler and token measurements](/reports/) · [Explore Beacon, the BAIFAI web server](/webserver/)
