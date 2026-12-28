BAIFAI's operating system work asks what system software looks like when AI agents write, verify and operate the machine directly. Across two generations, the project grew from an emulated 32-function cooperative embedded kernel into **[Adamant](/adamant/)**, a bare-metal ARM64 cloud operating system running live on AWS Graviton with zero C, zero Rust and no human shell.

[Explore the full Adamant project page](/adamant/) · [Start an instance on AWS](/adamant/#start-an-instance-on-aws) · [Public GitHub (`tommac/adamant`)](https://github.com/tommac/adamant) · [Visit the live Graviton instance](https://adamant.baifai.dev/) · [Read the embedded kernel study](/story/#baifai-os)

## Two operating system milestones

| Milestone | Target & Runtime | Totality & Lean 4 Scope | Verification Venue |
|---|---|---|---|
| **[BAIFAI OS Pi 3B](/story/#baifai-os)** (`os-pi3-2026-12-21`) | Cooperative 5-bit mailbox scheduler & UART image (`2,670` ARM64 words) | `32` totality-proven BAIFAI functions (`max_stack_bytes = 1,136`), `896` six-language benchmark test cases | ARM64 software emulator & Apple Silicon transition replay (`256/256`); physical board startup remains unverified ([full Pi 3B notes](/story/#baifai-os)). |
| **[Adamant OS 1.2.0](/adamant/)** (experimental, `2026-12-25`) | Bare-metal UEFI AWS Graviton OS, authenticated copy-on-write files and KV store & Native TLS 1.3 [Beacon](/webserver/) (`BOOTAA64.EFI`, `385,024` B) | **`215` totality-proven BAIFAI functions** across `19` `.bfc` modules (`18,583` ARM64 words, `max_stack_bytes = 1,648`), `71` BAIFAI tests, **`267` Lean 4 theorems** | Unicorn ARM64 emulation, a virtual machine on an Apple processor **and** physical AWS EC2 `t4g.nano` silicon (`41,995` pages of 4 KiB). The recorded reboot took `2.65 s`. Release 1.2.1 runs [`adamant.baifai.dev`](https://adamant.baifai.dev/) since `2026-12-28`, with Let's Encrypt ECDSA P-256 TLS 1.3 and an open public `/mcp`. |

## Why an operating system has no shell

In **[Adamant](/adamant/#an-operating-system-with-no-shell)**, port `22`, `sshd`, pseudo-terminals and `/bin/sh` do not exist. Humans interact with the web pages, APIs and database-backed services hosted by [Beacon](/webserver/), while authorized AI agents manage the server over Native TLS 1.3 (`:443`) using two machine-native transports:

- **Binary Agent Capsule Protocol (`POST /_acp`):** Fixed 64-byte `ADMNTACP` binary frames carrying 64-bit registers, opcodes, executive state vector `x21` and the active 256-bit SHA-256 Merkle storage root with zero text parsing ([frame specification](/adamant/#binary-agent-capsule-protocol-acp)).
- **Synthetic namespace MCP portal (`POST /mcp`):** **25 typed tools** and 5 `adamant://*` resources, discovered through `/.well-known/adamant.json` and `/llms.txt`. Two tools and the resources are [open without a token](/adamant/#query-the-open-public-adamant-mcp-no-token-required) at `https://adamant.baifai.dev/mcp`. The design adapts ideas from Plan 9: a `/factotum` service that signs without returning private keys (`403`), per-agent seals that hide what lies outside them (`404`) and can all be revoked at once, drafts that belong to the agent that made them, and read-only `/dump/0..7/*` snapshots (`405`) ([full description](/adamant/#ideas-adapted-from-plan-9-and-9front)).

## What the proofs and checks cover

Every operating system claim on baifai.dev separates formal proofs, software emulation and physical silicon:

- **BAIFAI totality & Lean 4 translation proofs:** In Adamant OS 1.2.0, all `215` BAIFAI functions compile via the self-hosted BAIFAI guest compiler (`4542965b...`), pass `baifai build-total` and pass `230` `Lean 4` (`v4.37.1`) machine-code equivalence theorems against `Arm64.lean`. They are 40.6% of the executable bytes. Multi-round cryptographic loops (P-256, Ed25519, X25519, SHA-256, ChaCha20-Poly1305), TCP/IP, TLS and HTTP parsing, UEFI/MMU bring-up and the Nitro ENA/NVMe drivers (`hal/arm64/*.S`) are tested assembly outside the Lean theorem scope.
- **Unicorn ARM64 software emulation:** Enforces the 4-level ARMv8 `W^X` page tables (guard pages unmapped) in software across TLS 1.3 P-256 handshakes, unauthenticated open MCP + `instance_id` redaction, handler faults, IPv6 NDP/ICMPv6, CIDR firewall drops, power cuts during commits and cold NVMe reboot persistence. The same tests run in a virtual machine on an Apple processor.
- **Physical AWS Graviton hardware:** Release `v1.2.0` passed its [recorded checks](https://github.com/tommac/adamant/blob/main/cloud/aws/live_qualification_v1.2.0.json) on an EC2 `t4g.nano`, kept its content over a reboot of `2.65` seconds and over a stop and start. Since December 28, 2026, `v1.2.1` serves a Let's Encrypt ECDSA-P256 chain and an open public `/mcp` at [`https://adamant.baifai.dev/`](https://adamant.baifai.dev/). The certificate's private key is encrypted on the volume, files and records are not ([details](/adamant/#native-tls-13-and-lets-encrypt)).

[Read the complete Adamant deep dive, wire format and step-by-step AWS launch guide](/adamant/#start-an-instance-on-aws) · [Clone `tommac/adamant` on GitHub](https://github.com/tommac/adamant)
