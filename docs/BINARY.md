# BAIFAI 2.0 — Binary Container v2 and Content Identity

## 1. 48-Byte Container Header

| Offset | Size | Field |
|---:|---:|---|
| `0` | `7` | Magic prefix `BAIFAI\0` |
| `7` | `1` | Container format version `0x02` |
| `8` | `2` | Flags (`u16le`) include `0x0001 = PARTIAL`, `0x0002 = HAS_CERTS`, `0x0004 = TOTAL_PROVEN` |
| `10` | `2` | Reserved (`0x0000`) |
| `12` | `4` | Payload byte length (`u32le`) |
| `16` | `32` | SHA-256 digest of payload bytes |
| `48` | `payload_len` | Sectioned canonical binary SSA payload |

Maximum file size: `67,108,864` bytes (64 MiB). Header magic, version, flags, exact length, and SHA-256 digest are verified before payload decoding.

## 2. Sectioned Payload Layout

Integers inside sections use `uleb128` (unsigned counts/indices) and `sleb64` (signed `i64` inline literals).

1. **Header Metadata:** `ir_version: u32le` (`2`), `module_name` (`uleb128` byte length + UTF-8).
2. **Section 1 — Type Table:** Bottom-up topologically deduplicated structural types (`0x00..0x04` primitives; `0x10` `Tuple`, `0x11` `Sum`, `0x12` `List`, `0x13` `Map`), guaranteeing child `TypeIdx < parent_idx`.
3. **Section 2 — Constant Pools:** Deduplicated sorted UTF-8 String Pool (`StrIdx`) and Byte Blob Pool (`BlobIdx`).
4. **Section 3 — Sorted Node Table:** Entries strictly sorted by raw **32-byte `NodeId`**. Each entry prefixes `[NodeId: 32B][body_len: u32le]` followed by compact Flat-SSA regions. In each region the registers are numbered `0..R-1` in listed order. The `NodeId` covers them that way, so a decoder refuses any other numbering with `E_MODULE_DECODE`.
5. **Section 4 — Sorted Alias Directory:** Strictly ascending `(alias_str_idx, NodeId: 32B)` pairs.
6. **Section 5 — Optional Certificates:** Present iff `flags & 0x0002 != 0`; caches `VerificationCert` per `NodeId` without affecting semantic hashes.

The decoder checks the partial flag against the actual holes. A total flag requires no holes, no `diverge` effects and a `Proven` entry for every pure function. These are consistency checks on serialized claims. Anyone rebuilding a payload can recompute its digest. So `inspect`, `graph`, `query` and the daemon give a stored certificate the status `claimed`, with what it says as `verdict`, and `load` answers `total_claimed` instead of `total_proven`. Only a check in the same run makes either one proven. Use `check --strict-total` to repeat verification locally. The CLI re-verifies before eliding contracts with `--trust-verified-contracts`. Edits invalidate totality status.

### Size limits

A file names its types and texts by number, but in the program every use is a copy of its own. A small file could therefore fill the memory. The decoder counts each copy before it makes it, and the encoder counts the same way, so every file it writes can be read again. Source is counted while it is lowered. Above a limit the answer is `E_MODULE_SIZE`.

| Limit | Value |
|---|---:|
| Parts of one type: itself and every type written inside it | 16,384 |
| Parts of all types in a module, counted at every use | 4,194,304 |
| Parts of the types of all values in one region | 4,194,304 |
| Bytes of all texts and byte blocks in a module, counted at every use | 134,217,728 |
| Blocks in one region | 4,096 |

The largest type of the toolchain has 638 parts, its largest module writes out 794,635 and its largest region has 1,245 blocks.

The optional JSON `type_pool` is a source feature. Its indices disappear before binary encoding and do not change the binary type table or semantic hashes.

## 3. Cryptographic Content Identity Verification

- **Standalone Node:** `SHA256("BAIFAI2:NODE\0" || canonical_node_bytes)`.
- **Mutual-Recursion SCC:** `SccId = SHA256("BAIFAI2:SCC\0" || count || member_0 || ...)`; member $i$ receives `SHA256("BAIFAI2:SCC_MEMBER\0" || SccId || u32le(i))`. A node that lists `scc_members` must be one of them; a file where it is not is refused with `E_NODE_HASH_MISMATCH`, because only the listed members are hashed.
- **`program_id`:** `SHA256("BAIFAI2:PROGRAM\0" || sorted_node_ids || sorted_alias_bindings)`.
- On `decode_module`, every `NodeId` in Section 3 is recomputed and verified (`E_NODE_HASH_MISMATCH` on tampering). Because Section 3 and Section 4 are canonically sorted, declaration order in `.bf2.json` never alters `.bf` output bytes.
