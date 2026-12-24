BAIFAI's operating system work asks what system software looks like when AI agents write, verify and operate the machine directly. Across two generations, the project grew from an emulated 32-function cooperative embedded kernel into **[Adamant](/adamant/)**, a bare-metal ARM64 cloud operating system running live on AWS Graviton with zero C, zero Rust and no human shell.

[Explore the full Adamant project page](/adamant/) · [Start an instance on AWS](/adamant/#start-an-instance-on-aws) · [Public GitHub (`tommac/adamant`)](https://github.com/tommac/adamant) · [Visit the live Graviton instance](https://adamant.baifai.dev/) · [Read the embedded kernel study](/story/#baifai-os)

## Two operating system milestones

| Milestone | Target & Runtime | Totality & Lean 4 Scope | Verification Venue |
|---|---|---|---|
| **[BAIFAI OS Pi 3B](/story/#baifai-os)** (`os-pi3-2026-12-21`) | Cooperative 5-bit mailbox scheduler & UART image (`2,670` ARM64 words) | `32` totality-proven BAIFAI functions (`max_stack_bytes = 1,136`), `896` six-language benchmark test cases | ARM64 software emulator & Apple Silicon transition replay (`256/256`); physical board startup remains unverified ([full Pi 3B notes](/story/#baifai-os)). |
| **[Adamant OS 1.0](/adamant/)** (experimental, `2026-12-22`) | Bare-metal UEFI AWS Graviton OS, Merkle NVMe CoW FS/KV DB & Native TLS 1.3 [Beacon](/webserver/) (`BOOTAA64.EFI`, `229,888` B) | **`117` totality-proven BAIFAI functions** across `19` `.bfc` modules (`9,274` ARM64 words, `max_stack_bytes = 976`), `8/8` test suites, **`132` Lean 4 theorems** | 9-stage Unicorn ARM64 `W^X` MMU emulation (`8,229` 4 KiB PTEs) **and** physical AWS EC2 `t4g.nano` silicon live at [`adamant.baifai.dev`](https://adamant.baifai.dev/) with Let's Encrypt ECDSA P-256 TLS 1.3, open public `/mcp` docs/telemetry and `2.65 s`–`3.18 s` ARM PSCI reboot recovery. |

## Why an operating system has no shell

In **[Adamant](/adamant/#an-operating-system-with-no-shell)**, port `22`, `sshd`, pseudo-terminals and `/bin/sh` do not exist. Humans interact with the web pages, APIs and database-backed services hosted by [Beacon](/webserver/), while authorized AI agents manage the server over Native TLS 1.3 (`:443`) using two machine-native transports:

- **Binary Agent Capsule Protocol (`POST /_acp`):** Fixed 64-byte `ADMNTACP` binary frames carrying 64-bit registers, opcodes, executive state vector `x21` and the active 256-bit SHA-256 Merkle storage root with zero text parsing ([frame specification](/adamant/#binary-agent-capsule-protocol-acp)).
- **Synthetic namespace MCP portal (`POST /mcp`):** **23 typed tools** and 5 `adamant://*` resources, discovered through `/.well-known/adamant.json` and `/llms.txt`. Two tools and the resources are [open without a token](/adamant/#query-the-open-public-adamant-mcp-no-token-required) at `https://adamant.baifai.dev/mcp`. The design adapts ideas from Plan 9: a `/factotum` service that signs without returning private keys (`403`), per-agent seals that hide unmounted namespaces (`404`) and can all be revoked at once, and read-only `/dump/0..7/*` snapshots (`405`) ([full description](/adamant/#ideas-adapted-from-plan-9-and-9front)).

## What the proofs and checks cover

Every operating system claim on baifai.dev separates formal proofs, software emulation and physical silicon:

- **BAIFAI totality & Lean 4 translation proofs:** In Adamant OS 1.0, all `117` BAIFAI functions compile via the self-hosted BAIFAI guest compiler (`4542965b...`), pass `baifai build-total` and pass `132` `Lean 4` (`v4.37.1`) machine-code equivalence theorems against `Arm64.lean`. Multi-round cryptographic loops (4-limb CIOS Montgomery P-256, Ed25519, X25519, SHA-256, ChaCha20-Poly1305), UEFI/MMU bring-up and polling Nitro ENA/NVMe drivers (`hal/arm64/*.S`) are audited assembly outside the Lean theorem scope.
- **Unicorn ARM64 software emulation:** Enforces the 4-level ARMv8 `W^X` page tables (`8,229` 4 KiB pages, guard pages unmapped) in software across TLS 1.3 P-256 handshakes, unauthenticated open MCP + `instance_id` redaction, worker fault traps, IPv6 NDP/ICMPv6, CIDR firewall drops and cold NVMe reboot persistence.
- **Physical AWS Graviton hardware:** Qualified on bare-metal UEFI EC2 `t4g.nano` (`ami-04051613ea5eed0bc`), serving a 4-certificate Let's Encrypt ECDSA-P256 chain and open public `/mcp` at [`https://adamant.baifai.dev/`](https://adamant.baifai.dev/) while surviving live ARM PSCI (`HVC #0`) hardware reboots in `2.65` to `3.18` seconds. The certificate's private key is stored unencrypted on the instance's volume ([details](/adamant/#native-tls-13-and-lets-encrypt)).

[Read the complete Adamant deep dive, wire format and step-by-step AWS launch guide](/adamant/#start-an-instance-on-aws) · [Clone `tommac/adamant` on GitHub](https://github.com/tommac/adamant)
