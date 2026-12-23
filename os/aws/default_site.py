"""Generate the initial built-in Beacon website catalog as a pure AArch64 read-only assembly data blob.

Bank binary layout (2 MiB max, shared identically by embedded default, Live Bank, Staged Bank, and NVMe Banks A/B):
  Offset 0x0000: Bank Header (64 bytes)
    0x00: u64 magic          = 0x534f494146494142 ("BAIFAIOS" little-endian)
    0x08: u64 meta_word      = packed by BAIFAI nvme_meta_pack(gen, file_count, total_bytes, flags)
    0x10: u64 payload_fnv    = 64-bit BAIFAI fnv_step digest over directory + payload bytes
    0x18: u64 token_hash_lo  = 64-bit rotated admin token digest lo (0 if using IMDS/UserData)
    0x20: u64 token_hash_hi  = 64-bit rotated admin token digest hi
    0x28: u64 host_len       = custom canonical hostname length (0 = any host)
    0x30: 16B reserved       = 0
  Offset 0x0040: Custom Hostname (64 bytes, ASCII NUL-padded)
  Offset 0x0080: 64 File Directory Entries x 192 bytes = 12,288 bytes (0x0080 .. 0x3080)
    Each 192-byte entry:
      0x00: u32 active       (1 = active, 0 = empty)
      0x04: u32 mime_id      (1..15, mapped by BAIFAI beacon_mime)
      0x08: u32 data_offset  (offset relative to Payload Arena at 0x3080)
      0x0C: u32 data_len     (0 .. 524288)
      0x10: u64 etag_fnv     (64-bit FNV-1a hash rendered as 16-hex-char ETag)
      0x18: u32 path_len     (1 .. 127)
      0x1C: u32 reserved     (0)
      0x20: 160B path        (ASCII UTF-8 path starting with '/', NUL-padded, e.g. "/index.html")
  Offset 0x3080: File Payload Arena (up to 1,835,008 bytes)
"""
from pathlib import Path
import struct
import sys

MAGIC = 0x534F494146494142  # b"BAIFAIOS" little-endian
DIR_OFFSET = 0x0080
ENTRY_SIZE = 192
MAX_FILES = 64
DATA_BASE = DIR_OFFSET + MAX_FILES * ENTRY_SIZE  # 0x3080 (12,416)
FNV_OFFSET = 0xCBF29CE484222325  # unsigned 14695981039346656037
FNV_PRIME = 1099511628211
MASK64 = (1 << 64) - 1

EXT_MIME = {
    "html": 1, "htm": 1, "css": 2, "js": 3, "mjs": 3, "json": 4,
    "svg": 5, "png": 6, "ico": 7, "woff2": 8, "txt": 9, "bfc": 9,
    "pdf": 10, "zip": 11, "xml": 12, "webp": 13, "wasm": 14, "jpg": 15, "jpeg": 15,
}


def fnv64(data: bytes) -> int:
    h = FNV_OFFSET
    for b in data:
        h = ((h ^ b) * FNV_PRIME) & MASK64
    return h


def fnv64_words(data: bytes) -> int:
    """Match BAIFAI fnv_step over little-endian 64-bit words."""
    assert len(data) % 8 == 0
    h = FNV_OFFSET
    for (w,) in struct.iter_unpack("<Q", data):
        h = ((h ^ w) * FNV_PRIME) & MASK64
    return h


def nvme_meta_tag(raw: int) -> int:
    a = (raw >> 0) & 0xFFF
    b = (raw >> 12) & 0xFFF
    c = (raw >> 24) & 0xFFF
    d = (raw >> 36) & 0xFFF
    e = (raw >> 48) & 0xF
    return (2748 ^ a ^ b ^ c ^ d ^ (e << 4)) & 0xFFF


def nvme_meta_pack(gen15: int, file_count: int, total_bytes: int, flags: int) -> int:
    raw = (
        (gen15 & 0x7FFF)
        | ((flags & 1) << 15)
        | ((file_count & 0xFF) << 16)
        | ((total_bytes & 0xFFFFFF) << 24)
        | (((flags >> 1) & 0xF) << 48)
    )
    return raw | (nvme_meta_tag(raw) << 52)


DEFAULT_FILES = {
    "/index.html": """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>BAIFAI OS + Beacon on AWS Graviton</title>
  <link rel="stylesheet" href="/assets/beacon.css">
</head>
<body>
  <main class="shell">
    <p class="eyebrow">Bare-Metal BAIFAI Operating System &middot; Zero C &middot; Zero Rust &middot; Zero Linux</p>
    <h1>Beacon is live on BAIFAI OS.</h1>
    <p class="lede">This AWS Graviton server booted directly from UEFI into native AArch64 BAIFAI machine code, reassembled its own kernel twice at boot, and serves HTTP and Model Context Protocol (MCP) directly over bare-metal Nitro ENA and NVMe.</p>
    <section class="grid">
      <article class="card">
        <h2>Connect your AI</h2>
        <p>Point any MCP-compatible assistant or <code>os/aws/ai_configure.py</code> at <code>POST /mcp</code> or <code>/_baifai/*</code> using your EC2 <code>instance-id</code> (or User-Data bearer token) to upload pages, configure headers, and commit atomically to NVMe.</p>
      </article>
      <article class="card">
        <h2>Machine Discovery</h2>
        <p>Inspect <a href="/.well-known/baifai.json"><code>/.well-known/baifai.json</code></a>, <a href="/llms.txt"><code>/llms.txt</code></a>, <a href="/_baifai/health"><code>/_baifai/health</code></a>, or <a href="/docs/"><code>/docs/</code></a>.</p>
      </article>
    </section>
  </main>
</body>
</html>
""",
    "/assets/beacon.css": """:root {
  color-scheme: light dark;
  --bg: #0b1020;
  --panel: #131b33;
  --ink: #eef3ff;
  --muted: #9fb0d9;
  --accent: #5eead4;
  --border: #253259;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background: var(--bg);
  color: var(--ink);
  line-height: 1.6;
}
.shell { max-width: 54rem; margin: 0 auto; padding: 4rem 1.5rem; }
.eyebrow { color: var(--accent); font-size: 0.85rem; letter-spacing: 0.08em; text-transform: uppercase; font-weight: 600; }
h1 { font-size: 2.6rem; line-height: 1.15; margin: 0.4rem 0 1rem; }
.lede { color: var(--muted); font-size: 1.15rem; max-width: 46rem; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr)); gap: 1.25rem; margin-top: 2.25rem; }
.card { background: var(--panel); border: 1px solid var(--border); border-radius: 0.85rem; padding: 1.35rem; }
.card h2 { margin-top: 0; font-size: 1.15rem; }
code { background: rgba(94, 234, 212, 0.12); color: var(--accent); padding: 0.15rem 0.4rem; border-radius: 0.3rem; }
a { color: var(--accent); }
""",
    "/docs/index.html": """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>BAIFAI OS AI Configuration Guide</title>
  <link rel="stylesheet" href="/assets/beacon.css">
</head>
<body>
  <main class="shell">
    <p class="eyebrow">BAIFAI OS &middot; Beacon AI Configuration</p>
    <h1>Configure this server with your AI</h1>
    <p class="lede">Authenticate with <code>Authorization: Bearer &lt;token&gt;</code> where <code>&lt;token&gt;</code> is your EC2 <code>BAIFAI_TOKEN</code> User-Data secret or, on first boot without User-Data, your EC2 <code>instance-id</code>.</p>
    <div class="card">
      <h2>Endpoints</h2>
      <ul>
        <li><code>POST /mcp</code> &mdash; JSON-RPC 2.0 MCP tools: <code>baifai_status</code>, <code>baifai_list_files</code>, <code>baifai_get_file</code>, <code>baifai_put_file</code>, <code>baifai_delete_file</code>, <code>baifai_configure</code>, <code>baifai_commit</code>, <code>baifai_rollback</code></li>
        <li><code>PUT /_baifai/site/&lt;path&gt;</code> &mdash; Stage or update any static asset</li>
        <li><code>DELETE /_baifai/site/&lt;path&gt;</code> &mdash; Remove a staged asset</li>
        <li><code>POST /_baifai/config</code> &mdash; Update CSP, cache policy, or rotate bearer token</li>
        <li><code>POST /_baifai/commit</code> &mdash; Atomically persist staged site to two-bank NVMe storage</li>
      </ul>
    </div>
    <p><a href="/">Back to home</a></p>
  </main>
</body>
</html>
""",
    "/404.html": """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>404 Not Found &middot; Beacon on BAIFAI OS</title>
  <link rel="stylesheet" href="/assets/beacon.css">
</head>
<body>
  <main class="shell">
    <p class="eyebrow">HTTP 404</p>
    <h1>Page not found.</h1>
    <p class="lede">Beacon verified the catalog and found no matching resource.</p>
    <p><a href="/">Return to index</a></p>
  </main>
</body>
</html>
""",
}


def build_bank_bytes(files: dict[str, bytes]) -> bytes:
    entries = bytearray(MAX_FILES * ENTRY_SIZE)
    payload = bytearray()
    sorted_items = sorted(files.items())
    assert len(sorted_items) <= MAX_FILES
    for idx, (path, content) in enumerate(sorted_items):
        assert path.startswith("/") and 2 <= len(path) <= 127
        ext = Path(path).suffix.lstrip(".").lower()
        mime_id = EXT_MIME.get(ext, 0)
        off = len(payload)
        payload.extend(content)
        # Pad each file allocation to 8 bytes for clean aligned reads.
        while len(payload) % 8 != 0:
            payload.append(0)
        etag = fnv64(content)
        pbytes = path.encode("ascii")
        struct.pack_into(
            "<IIIIQII",
            entries,
            idx * ENTRY_SIZE,
            1,
            mime_id,
            off,
            len(content),
            etag,
            len(pbytes),
            0,
        )
        entries[idx * ENTRY_SIZE + 0x20 : idx * ENTRY_SIZE + 0x20 + len(pbytes)] = pbytes

    while len(payload) % 512 != 0:
        payload.append(0)

    body = bytes(entries) + bytes(payload)
    digest = fnv64_words(body)
    # flags: bit0=valid(1), bit1=csp_strict(1) => flags = 0b0011 = 3
    meta = nvme_meta_pack(0, len(sorted_items), len(payload), 3)
    header = bytearray(DIR_OFFSET)
    struct.pack_into("<QQQQQQ", header, 0, MAGIC, meta, digest, 0, 0, 0)
    return bytes(header) + body


def emit_assembly(bank: bytes, asm_path: Path, bin_path: Path) -> None:
    bin_path.write_bytes(bank)
    asm = (
        '.section .rodata.site,"a"\n'
        ".balign 16\n"
        ".global default_bank_begin, default_bank_end\n"
        "default_bank_begin:\n"
        f'.incbin "{bin_path.as_posix()}"\n'
        ".balign 16\n"
        "default_bank_end:\n"
    )
    asm_path.write_text(asm)


if __name__ == "__main__":
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_files = {k: v.encode("utf-8") for k, v in DEFAULT_FILES.items()}
    bank = build_bank_bytes(raw_files)
    emit_assembly(bank, out_dir / "site.S", out_dir / "default_bank.bin")
