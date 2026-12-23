# BAIFAI OS 2.0 + Beacon for AWS Graviton (ARM64 Bare-Metal UEFI)

`os/aws/` builds, proves, emulates, boots on AWS EC2 Graviton, and packages for AWS Marketplace a standalone **BAIFAI Operating System + Beacon Webserver** appliance with **zero Linux, zero C, zero Rust, and zero Go** on the running server (`c_bytes: 0`, `rust_bytes: 0`).

Every policy, scheduler, capability grant, network classifier, RFC 1071 checksum step, Beacon static/redirect/ETag/404 decision, bearer-token check, MCP JSON-RPC dispatcher, and two-bank NVMe recovery rule is compiled from BAIFAI ([`os/aws/kernel.bfc`](kernel.bfc) + [`os/pi3/emitter.bfc`](../pi3/emitter.bfc)) by the self-hosted BAIFAI guest compiler (`target/baifai/rebuilt.bf`), deductively proven total (`43/43` functions `Proven`), and checked by **58 Lean 4 theorems** (`target/os-aws/Checked.lean`).

A minimal pure-AArch64 assembly hardware layer ([`boot.S`](boot.S), [`nvme.inc`](nvme.inc), [`ena.inc`](ena.inc), [`net.inc`](net.inc), [`beacon_http.inc`](beacon_http.inc)) handles UEFI boot handoff, `ExitBootServices`, two-generation native BAIFAI kernel self-reassembly in RAM (`Gen1 == Gen2 == Reference`), polling AWS Nitro NVMe & ENA DMA queues, and packet/HTTP buffer marshaling.

---

## Architecture

1. **UEFI Boot -> Pure Bare-Metal (`\EFI\BOOT\BOOTAA64.EFI`)**
   - Discovers the ARM PL011 UART from ACPI `XSDT -> SPCR` and locates the AWS Nitro ENA NIC (`0x1d0f:0xec20`/`0xec21`) and root EBS NVMe controller (`class 0x010802`) via `EFI_PCI_IO_PROTOCOL`.
   - Allocates a 16 MiB workspace, terminates UEFI firmware via `ExitBootServices`, masks interrupts, and runs exclusively on bare metal.
   - Reassembles all `4,762` native AArch64 words of the BAIFAI kernel twice in RAM using BAIFAI's own verified `bf_emit` function (`Gen 0 -> Gen 1 -> Gen 2`), requiring byte-for-byte equality with the linked reference before executing `bf_os_initial` from Generation 2.

2. **Bare-Metal AWS Nitro Networking + IMDSv2 Bootstrap Authentication**
   - Initializes AWS Nitro ENA Admin + TX/RX polling queues (supporting both MMIO-readless `0x5c/0x60/0x64` register access and direct BAR0/BAR2 LLQ modes).
   - Acquires a VPC IPv4 lease via DHCPv4, resolves the VPC gateway via ARP, answers ICMP Echo pings, and runs a session-oriented AWS Nitro **IMDSv2** TCP client (`169.254.169.254:80`) to bind the instance's unique EC2 `instance-id` (plus optional `BAIFAI_TOKEN=...` from EC2 User-Data) as the initial administrative Bearer token—eliminating hardcoded passwords while satisfying AWS Marketplace security requirements.

3. **Beacon HTTP/1.1 + Streamable HTTP MCP (`POST /mcp`) + Two-Bank EBS NVMe Persistence**
   - Serves static websites on TCP `:80` with automatic directory `301` redirects (`/docs` -> `/docs/`), `ETag` / `If-None-Match` `304 Not Modified`, custom `/404.html`, strict `Content-Security-Policy` & security headers, `/.well-known/baifai.json`, `/llms.txt`, and `/_baifai/health`.
   - Exposes a built-in **Streamable HTTP Model Context Protocol** server at `POST /mcp` (JSON-RPC 2.0) with 8 tools so an owner's agent can configure and publish websites remotely:
     - `baifai_status` — inspect OS health, language-purity counters, NVMe bank/generation, and hosted file catalog
     - `baifai_list_files` — list all hosted routes, byte sizes, and ETags
     - `baifai_get_file` — read any staged file
     - `baifai_put_file` — create or update any UTF-8 website file (`/index.html`, `/style.css`, `/app.js`, `/logo.svg`, etc.)
     - `baifai_delete_file` — remove a staged route (preserving `/index.html` and `/404.html` invariants)
     - `baifai_configure` — toggle strict CSP/security headers (`csp_strict`), set cache policy (`cache_mode` `0..3`), or rotate the administrative Bearer token (`rotate_token`)
     - `baifai_commit` — atomically persist staged files, headers, and rotated token hash to the alternate EBS NVMe bank (`LBA 0x20000` / `LBA 0x30000`) using two-phase `valid=0 -> full readback FNV-1a verify -> valid=1` commit
     - `baifai_rollback` — discard uncommitted staged edits
   - Binary assets (`.png`, `.ico`, `.woff2`, `.wasm`, up to 63.5 KiB per file, 64 files / 1.75 MiB catalog) can also be uploaded bit-for-bit via `PUT /_baifai/site/<path>`.

---

## Local Build, Formal Proof, Disk Image, and ARM64 Emulation

From the repository root:

```sh
# 1. Guest-compile os/aws/kernel.bfc (strict totality), link BOOTAA64.EFI, and check 58 Lean 4 theorems
make os-aws

# 2. Build deterministic 100 MiB GPT + FAT32 ESP + BAIFAI Persistent Store disk image
make os-aws-disk

# 3. Run full ARM64 hardware emulation (UEFI -> ExitBootServices -> Nitro ENA/NVMe -> DHCP/IMDSv2 -> MCP deploy -> cold reboot)
make os-aws-check
```

Key build outputs:
- `target/os-aws/BOOTAA64.EFI` — standalone ARM64 UEFI OS & Beacon executable (`c_bytes: 0`, `rust_bytes: 0`)
- `target/os-aws/Checked.lean` & `target/os-aws/native.json` — Lean 4 translation proof artifact
- `target/baifai-os-aws-arm64.raw` — verified GPT + FAT32 ESP + two-bank store image
- `target/os-aws/emulation.json` — Unicorn ARM64 full-stack hardware emulation report

---

## Booting on AWS EC2 Graviton & Configuring a Website

### 1. Register the Native ARM64 UEFI AMI (via AWS EBS Direct APIs)

```sh
python3 -B os/aws/deploy_ec2.py --region us-east-1 register-ami
```

Uploads the 5 non-zero 512 KiB sparse blocks of a 1 GiB GPT disk directly to an EBS snapshot with SHA-256 block verification and registers an `arm64` `uefi` AMI (`--ena-support --imds-support v2.0`).

### 2. Launch an Instance (CLI or 1-Click CloudFormation)

```sh
# Launch a t4g.nano instance and optionally sync a local website folder immediately on boot:
python3 -B os/aws/deploy_ec2.py --region us-east-1 launch \
  --instance-type t4g.nano \
  --sync-dir ./my-website
```

Or deploy [`os/aws/marketplace/cloudformation.yaml`](marketplace/cloudformation.yaml) in AWS CloudFormation.

### 3. Connect Any MCP Client or `ai_configure.py` to Configure Your Site

Point any Streamable HTTP MCP client at `http://<PublicIp>/mcp` with header `Authorization: Bearer <EC2-Instance-ID>` (or `BAIFAI_TOKEN` if set in User-Data), or use the zero-dependency CLI [`os/aws/ai_configure.py`](ai_configure.py):

```sh
# Discover public capabilities and health
python3 -B os/aws/ai_configure.py --url http://<PublicIp> discover

# List all 8 native BAIFAI OS MCP tools
python3 -B os/aws/ai_configure.py --url http://<PublicIp> tools

# Sync an entire local website directory (HTML/CSS/JS/SVG via MCP + binary assets via REST) and commit to EBS NVMe
python3 -B os/aws/ai_configure.py --url http://<PublicIp> --token <InstanceId> \
  sync ./my-website --csp-strict 1 --cache-mode 2

# Rotate the administrative Bearer token and persist to EBS NVMe
python3 -B os/aws/ai_configure.py --url http://<PublicIp> --token <InstanceId> \
  configure --rotate-token "<new-strong-secret>" --commit
```

---

## AWS Marketplace Commercial Packaging (`os/aws/marketplace/`)

[`os/aws/marketplace/`](marketplace/) contains everything required to list and sell BAIFAI OS + Beacon instances on AWS Marketplace:

- [`os/aws/marketplace/verify_ami.py`](marketplace/verify_ami.py) — automated AWS Marketplace AMI compliance scanner (verifies ARM64 HVM UEFI, ENA, IMDSv2 `v2.0`, single unencrypted completed root snapshot, private pre-listing visibility, zero static keys/passwords, zeroed factory Partition 2, MIT license notice, and `0` C/Rust bytes).
- [`os/aws/marketplace/cloudformation.yaml`](marketplace/cloudformation.yaml) — customer 1-Click CloudFormation template validated against `aws cloudformation validate-template`.
- [`os/aws/marketplace/iam-marketplace-scan-role.json`](marketplace/iam-marketplace-scan-role.json) — `AWSMarketplaceAMIScan` IAM role specification for self-service AMI scanning.
- [`os/aws/marketplace/product-changeset.json`](marketplace/product-changeset.json) & [`os/aws/marketplace/publish.py`](marketplace/publish.py) — AWS Marketplace Catalog API (`AmiProduct@1.0`) product definition and submission script:

```sh
# Audit seller account, CloudFormation template, and registered AMI compliance:
python3 -B os/aws/marketplace/publish.py --region us-east-1 --check-seller --render-changeset
```
