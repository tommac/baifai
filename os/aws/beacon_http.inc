// ============================================================================
// Pure AArch64 HTTP/1.1, Beacon Static Router, REST Admin API & MCP JSON-RPC 2.0
// All routing, authentication, security-header, MIME, ETag, upload-bound, config,
// and two-bank NVMe commit decisions are executed by verified BAIFAI functions.
// Zero C, zero Rust, zero Go, zero Linux.
// ============================================================================

// --- Buffer & String Formatting Primitives ---

// buf_puts: copy NUL-terminated string from x1 to x0 -> returns updated x0
buf_puts:
1:  ldrb w9, [x1], #1
    cbz  w9, 2f
    strb w9, [x0], #1
    b    1b
2:  ret

// buf_putn: copy w2 bytes from x1 to x0 -> returns updated x0
buf_putn:
    cbz  w2, 2f
1:  ldrb w9, [x1], #1
    strb w9, [x0], #1
    subs w2, w2, #1
    b.ne 1b
2:  ret

// buf_put_u64: format unsigned 64-bit integer x1 in decimal at x0 -> returns updated x0
buf_put_u64:
    sub  sp, sp, #32
    mov  x9, sp
    mov  x10, #10
    mov  w11, #0
    cbnz x1, 1f
    mov  w12, #'0'
    strb w12, [x0], #1
    add  sp, sp, #32
    ret
1:  cbz  x1, 2f
    udiv x12, x1, x10
    msub x13, x12, x10, x1
    add  w13, w13, #'0'
    strb w13, [x9, x11]
    add  w11, w11, #1
    mov  x1, x12
    b    1b
2:  subs w11, w11, #1
    ldrb w12, [x9, x11]
    strb w12, [x0], #1
    b.ne 2b
    add  sp, sp, #32
    ret

// buf_put_hex64: format 64-bit integer x1 as 16 lowercase hex chars at x0 -> returns updated x0
buf_put_hex64:
    mov  w9, #60
1:  lsr  x10, x1, x9
    and  w10, w10, #15
    cmp  w10, #10
    add  w11, w10, #'0'
    add  w12, w10, #('a' - 10)
    csel w10, w11, w12, lo
    strb w10, [x0], #1
    subs w9, w9, #4
    b.pl 1b
    ret

// buf_put_json_escaped: write w2 bytes from x1 into JSON string body at x0 -> returns updated x0
buf_put_json_escaped:
    cbz  w2, 9f
1:  ldrb w9, [x1], #1
    cmp  w9, #'"'
    b.eq 2f
    cmp  w9, #'\\'
    b.eq 2f
    cmp  w9, #10
    b.eq 3f
    cmp  w9, #13
    b.eq 4f
    cmp  w9, #9
    b.eq 5f
    cmp  w9, #32
    b.lo 6f
    strb w9, [x0], #1
    b    8f
2:  mov  w10, #'\\'
    strb w10, [x0], #1
    strb w9, [x0], #1
    b    8f
3:  mov  w10, #'\\'
    strb w10, [x0], #1
    mov  w10, #'n'
    strb w10, [x0], #1
    b    8f
4:  mov  w10, #'\\'
    strb w10, [x0], #1
    mov  w10, #'r'
    strb w10, [x0], #1
    b    8f
5:  mov  w10, #'\\'
    strb w10, [x0], #1
    mov  w10, #'t'
    strb w10, [x0], #1
    b    8f
6:  mov  w10, #' '
    strb w10, [x0], #1
8:  subs w2, w2, #1
    b.ne 1b
9:  ret

// Locate "\r\n\r\n" in (x0 = buf, w1 = len) -> returns x0 = offset after "\r\n\r\n" or 0
find_header_end:
    cmp  w1, #4
    b.lo 8f
    sub  w9, w1, #3
    mov  w10, #0
1:  cmp  w10, w9
    b.hs 8f
    ldrb w11, [x0, x10]
    cmp  w11, #13
    b.ne 2f
    add  x12, x0, x10
    ldrb w13, [x12, #1]
    cmp  w13, #10
    b.ne 2f
    ldrb w13, [x12, #2]
    cmp  w13, #13
    b.ne 2f
    ldrb w13, [x12, #3]
    cmp  w13, #10
    b.ne 2f
    add  w0, w10, #4
    ret
2:  add  w10, w10, #1
    b    1b
8:  mov  x0, #0
    ret

// Exact byte substring search: x0=hay, w1=hay_len, x2=needle, w3=needle_len
// Returns x0 = pointer immediately AFTER needle in hay, or 0 if not found
find_substr:
    cbz  w3, 8f
    cmp  w1, w3
    b.lo 8f
    sub  w9, w1, w3
    mov  w10, #0
1:  cmp  w10, w9
    b.hi 8f
    mov  w11, #0
2:  cmp  w11, w3
    b.hs 3f
    add  w12, w10, w11
    ldrb w13, [x0, x12]
    ldrb w14, [x2, x11]
    cmp  w13, w14
    b.ne 4f
    add  w11, w11, #1
    b    2b
3:  add  x0, x0, x10
    add  x0, x0, x3
    ret
4:  add  w10, w10, #1
    b    1b
8:  mov  x0, #0
    ret

// Case-insensitive ASCII header search in (x0=hdr_buf, w1=hdr_len, x2=lower_needle, w3=needle_len)
// Returns x0 = pointer immediately after needle (skipping leading spaces/tabs), or 0
find_header_ci:
    cmp  w1, w3
    b.lo 8f
    sub  w9, w1, w3
    mov  w10, #0
1:  cmp  w10, w9
    b.hi 8f
    mov  w11, #0
2:  cmp  w11, w3
    b.hs 3f
    add  w12, w10, w11
    ldrb w13, [x0, x12]
    cmp  w13, #'A'
    b.lo 21f
    cmp  w13, #'Z'
    b.hi 21f
    add  w13, w13, #32
21: ldrb w14, [x2, x11]
    cmp  w13, w14
    b.ne 4f
    add  w11, w11, #1
    b    2b
3:  add  x15, x0, x10
    add  x15, x15, x3
    add  x16, x0, x1
31: cmp  x15, x16
    b.hs 32f
    ldrb w13, [x15]
    cmp  w13, #' '
    b.eq 33f
    cmp  w13, #9
    b.ne 32f
33: add  x15, x15, #1
    b    31b
32: mov  x0, x15
    ret
4:  add  w10, w10, #1
    b    1b
8:  mov  x0, #0
    ret

// Parse decimal unsigned integer at x0 (up to x1 end) -> returns x0 = value
parse_u64_dec:
    mov  x9, #0
    mov  x10, #10
1:  cmp  x0, x1
    b.hs 2f
    ldrb w11, [x0], #1
    cmp  w11, #'0'
    b.lo 2f
    cmp  w11, #'9'
    b.hi 2f
    sub  w11, w11, #'0'
    madd x9, x9, x10, x11
    b    1b
2:  mov  x0, x9
    ret

// Check whether complete HTTP/1.1 request (headers + Content-Length body) has arrived.
// Input: x0 = rx_buf, w1 = rx_len
// Output: x0 = 1 if complete (or oversized >= 65520), 0 if waiting for more TCP segments
http_check_complete:
    stp  x29, x30, [sp, #-32]!
    stp  x22, x23, [sp, #16]
    mov  x22, x0
    mov  w23, w1
    mov  w9, #65520
    cmp  w23, w9
    b.hs 7f
    bl   find_header_end
    cbz  x0, 8f
    mov  w9, w0                 // hdr_end_off
    sub  sp, sp, #16
    str  w9, [sp]
    mov  x0, x22
    mov  w1, w9
    addr x2, str_hdr_clen       // "\r\ncontent-length:"
    mov  w3, #17
    bl   find_header_ci
    cbz  x0, 6f                 // no Content-Length -> complete as soon as \r\n\r\n seen
    ldr  w9, [sp]
    add  x1, x22, x9
    bl   parse_u64_dec
    ldr  w9, [sp], #16
    add  x10, x0, x9            // required_total = hdr_end + content_len
    cmp  x23, x10
    b.lo 8f
    b    7f
6:  add  sp, sp, #16
7:  mov  x0, #1
    b    9f
8:  mov  x0, #0
9:  ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #32
    ret

// Infer MIME ID (1..15, 0 = octet-stream) from path (x0 = path_ptr, w1 = path_len)
infer_mime_id:
    // Find last '.'
    mov  w9, w1
1:  cbz  w9, 8f
    sub  w9, w9, #1
    ldrb w10, [x0, x9]
    cmp  w10, #'/'
    b.eq 8f
    cmp  w10, #'.'
    b.ne 1b
    add  w9, w9, #1
    sub  w11, w1, w9            // ext_len
    add  x12, x0, x9            // ext_ptr
    cmp  w11, #2
    b.eq 20f
    cmp  w11, #3
    b.eq 30f
    cmp  w11, #4
    b.eq 40f
    cmp  w11, #5
    b.eq 50f
    b    8f
20: ldrb w13, [x12, #0]
    orr  w13, w13, #0x20
    ldrb w14, [x12, #1]
    orr  w14, w14, #0x20
    cmp  w13, #'j'
    b.ne 8f
    cmp  w14, #'s'
    b.ne 8f
    mov  w0, #3                 // js
    ret
30: ldrb w13, [x12, #0]
    orr  w13, w13, #0x20
    ldrb w14, [x12, #1]
    orr  w14, w14, #0x20
    ldrb w15, [x12, #2]
    orr  w15, w15, #0x20
    lsl  w13, w13, #16
    orr  w13, w13, w14, lsl #8
    orr  w13, w13, w15
    // "htm"=0x68746d "css"=0x637373 "svg"=0x737667 "png"=0x706e67 "ico"=0x69636f
    // "txt"=0x747874 "bfc"=0x626663 "pdf"=0x706466 "zip"=0x7a6970 "xml"=0x786d6c "jpg"=0x6a7067 "mjs"=0x6d6a73
    movz w9, #0x746d
    movk w9, #0x0068, lsl #16
    cmp  w13, w9
    b.ne 31f
    mov  w0, #1
    ret
31: movz w9, #0x7373
    movk w9, #0x0063, lsl #16
    cmp  w13, w9
    b.ne 32f
    mov  w0, #2
    ret
32: movz w9, #0x7667
    movk w9, #0x0073, lsl #16
    cmp  w13, w9
    b.ne 33f
    mov  w0, #5
    ret
33: movz w9, #0x6e67
    movk w9, #0x0070, lsl #16
    cmp  w13, w9
    b.ne 34f
    mov  w0, #6
    ret
34: movz w9, #0x636f
    movk w9, #0x0069, lsl #16
    cmp  w13, w9
    b.ne 35f
    mov  w0, #7
    ret
35: movz w9, #0x7874
    movk w9, #0x0074, lsl #16
    cmp  w13, w9
    b.eq 351f
    movz w9, #0x6663
    movk w9, #0x0062, lsl #16
    cmp  w13, w9
    b.ne 36f
351:mov  w0, #9
    ret
36: movz w9, #0x6466
    movk w9, #0x0070, lsl #16
    cmp  w13, w9
    b.ne 37f
    mov  w0, #10
    ret
37: movz w9, #0x6970
    movk w9, #0x007a, lsl #16
    cmp  w13, w9
    b.ne 38f
    mov  w0, #11
    ret
38: movz w9, #0x6d6c
    movk w9, #0x0078, lsl #16
    cmp  w13, w9
    b.ne 39f
    mov  w0, #12
    ret
39: movz w9, #0x7067
    movk w9, #0x006a, lsl #16
    cmp  w13, w9
    b.ne 395f
    mov  w0, #15
    ret
395:movz w9, #0x6a73
    movk w9, #0x006d, lsl #16
    cmp  w13, w9
    b.ne 8f
    mov  w0, #3
    ret
40: ldrb w13, [x12, #0]
    orr  w13, w13, #0x20
    ldrb w14, [x12, #1]
    orr  w14, w14, #0x20
    ldrb w15, [x12, #2]
    orr  w15, w15, #0x20
    ldrb w16, [x12, #3]
    orr  w16, w16, #0x20
    lsl  w13, w13, #24
    orr  w13, w13, w14, lsl #16
    orr  w13, w13, w15, lsl #8
    orr  w13, w13, w16
    // "html"=0x68746d6c "json"=0x6a736f6e "webp"=0x77656270 "wasm"=0x7761736d "jpeg"=0x6a706567
    movz w9, #0x6d6c
    movk w9, #0x6874, lsl #16
    cmp  w13, w9
    b.ne 41f
    mov  w0, #1
    ret
41: movz w9, #0x6f6e
    movk w9, #0x6a73, lsl #16
    cmp  w13, w9
    b.ne 42f
    mov  w0, #4
    ret
42: movz w9, #0x6270
    movk w9, #0x7765, lsl #16
    cmp  w13, w9
    b.ne 43f
    mov  w0, #13
    ret
43: movz w9, #0x736d
    movk w9, #0x7761, lsl #16
    cmp  w13, w9
    b.ne 44f
    mov  w0, #14
    ret
44: movz w9, #0x6567
    movk w9, #0x6a70, lsl #16
    cmp  w13, w9
    b.ne 8f
    mov  w0, #15
    ret
50: // "woff2"
    ldrb w13, [x12, #0]
    orr  w13, w13, #0x20
    cmp  w13, #'w'
    b.ne 8f
    ldrb w13, [x12, #4]
    cmp  w13, #'2'
    b.ne 8f
    mov  w0, #8
    ret
8:  mov  w0, #0
    ret

// Map verified BAIFAI MIME ID (w0 = 0..15) to string pointer x0
mime_str_ptr:
    stp  x29, x30, [sp, #-16]!
    invoke beacon_mime
    ldp  x29, x30, [sp], #16
    cmp  w0, #1
    b.ne 2f
    addr x0, str_mime_html
    ret
2:  cmp  w0, #2
    b.ne 3f
    addr x0, str_mime_css
    ret
3:  cmp  w0, #3
    b.ne 4f
    addr x0, str_mime_js
    ret
4:  cmp  w0, #4
    b.ne 5f
    addr x0, str_mime_json
    ret
5:  cmp  w0, #5
    b.ne 6f
    addr x0, str_mime_svg
    ret
6:  cmp  w0, #6
    b.ne 7f
    addr x0, str_mime_png
    ret
7:  cmp  w0, #7
    b.ne 8f
    addr x0, str_mime_ico
    ret
8:  cmp  w0, #8
    b.ne 9f
    addr x0, str_mime_woff2
    ret
9:  cmp  w0, #9
    b.ne 10f
    addr x0, str_mime_txt
    ret
10: cmp  w0, #10
    b.ne 11f
    addr x0, str_mime_pdf
    ret
11: cmp  w0, #11
    b.ne 12f
    addr x0, str_mime_zip
    ret
12: cmp  w0, #12
    b.ne 13f
    addr x0, str_mime_xml
    ret
13: cmp  w0, #13
    b.ne 14f
    addr x0, str_mime_webp
    ret
14: cmp  w0, #14
    b.ne 15f
    addr x0, str_mime_wasm
    ret
15: cmp  w0, #15
    b.ne 16f
    addr x0, str_mime_jpg
    ret
16: addr x0, str_mime_bin
    ret

// Lookup exact path (x1 = path_ptr, w2 = path_len) in bank x0.
// Returns x0 = entry pointer (or 0 if absent), w1 = slot index
bank_find_path:
    mov  w9, #0
1:  mov  x10, #192
    mul  x11, x9, x10
    add  x11, x11, #0x0080
    add  x11, x0, x11
    ldr  w12, [x11, #0]         // active
    cbz  w12, 4f
    ldr  w13, [x11, #0x18]      // path_len
    cmp  w13, w2
    b.ne 4f
    add  x14, x11, #0x20
    mov  w15, #0
2:  cmp  w15, w2
    b.hs 3f
    ldrb w16, [x14, x15]
    ldrb w17, [x1, x15]
    cmp  w16, w17
    b.ne 4f
    add  w15, w15, #1
    b    2b
3:  mov  x0, x11
    mov  w1, w9
    ret
4:  add  w9, w9, #1
    cmp  w9, #64
    b.lo 1b
    mov  x0, #0
    mov  w1, #0
    ret

// Validate site upload path syntax:
// Starts with '/', len 2..127, no "//", no "..", no trailing '/', ASCII printable safe chars,
// and not "/mcp" or "/_baifai...". Returns w0 = 1 if valid, 0 if rejected.
validate_site_path:
    cmp  w1, #2
    b.lo 8f
    cmp  w1, #127
    b.hi 8f
    ldrb w9, [x0, #0]
    cmp  w9, #'/'
    b.ne 8f
    sub  w9, w1, #1
    ldrb w10, [x0, x9]
    cmp  w10, #'/'
    b.eq 8f

    // Reject reserved "/mcp" and "/_baifai"
    cmp  w1, #4
    b.lo 1f
    ldrb w9, [x0, #1]
    ldrb w10, [x0, #2]
    ldrb w11, [x0, #3]
    cmp  w9, #'m'
    b.ne 0f
    cmp  w10, #'c'
    b.ne 0f
    cmp  w11, #'p'
    b.ne 0f
    cmp  w1, #4
    b.eq 8f
    ldrb w12, [x0, #4]
    cmp  w12, #'/'
    b.eq 8f
0:  ldrb w9, [x0, #1]
    cmp  w9, #'_'
    b.ne 1f
    cmp  w1, #8
    b.lo 1f
    ldrb w10, [x0, #2]
    cmp  w10, #'b'
    b.eq 8f

1:  mov  w9, #0
    mov  w10, #0                // prev char
2:  cmp  w9, w1
    b.hs 7f
    ldrb w11, [x0, x9]
    cmp  w11, #33
    b.lo 8f
    cmp  w11, #126
    b.hi 8f
    cmp  w11, #'\\'
    b.eq 8f
    cmp  w11, #'?'
    b.eq 8f
    cmp  w11, #'#'
    b.eq 8f
    cmp  w11, #'"'
    b.eq 8f
    // Reject "//" and ".."
    cmp  w11, #'/'
    b.ne 21f
    cmp  w10, #'/'
    b.eq 8f
21: cmp  w11, #'.'
    b.ne 22f
    cmp  w10, #'.'
    b.eq 8f
22: mov  w10, w11
    add  w9, w9, #1
    b    2b
7:  mov  w0, #1
    ret
8:  mov  w0, #0
    ret

// Delete a file from Staged Bank with full payload arena compaction (zero fragmentation leak!).
// Input: x0 = path_ptr, w1 = path_len
// Output: w0 = 1 if deleted, 0 if not found
staged_delete_file:
    stp  x29, x30, [sp, #-48]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]

    mov  x2, x0
    mov  w3, w1
    ldr  x22, [x19, #ST_WS_BASE]
    add  x22, x22, #WS_STAGE_BANK_OFF
    mov  x0, x22
    mov  x1, x2
    mov  w2, w3
    bl   bank_find_path
    cbz  x0, 8f

    mov  x23, x0                // entry ptr
    ldr  w24, [x23, #0x08]      // removed data_offset
    ldr  w25, [x23, #0x0C]      // removed data_len
    add  w25, w25, #7
    bic  w25, w25, #7           // aligned_removed_len

    // Compute current max arena extent across all entries
    mov  w9, #0
    mov  w10, #0                // max_end
1:  mov  x11, #192
    mul  x12, x9, x11
    add  x12, x12, #0x0080
    add  x12, x22, x12
    ldr  w13, [x12, #0]
    cbz  w13, 11f
    ldr  w14, [x12, #0x08]
    ldr  w15, [x12, #0x0C]
    add  w15, w15, #7
    bic  w15, w15, #7
    add  w14, w14, w15
    cmp  w14, w10
    csel w10, w14, w10, hi
    // If entry's data_offset > removed data_offset, subtract aligned_removed_len
    ldr  w14, [x12, #0x08]
    cmp  w14, w24
    b.ls 11f
    sub  w14, w14, w25
    str  w14, [x12, #0x08]
11: add  w9, w9, #1
    cmp  w9, #64
    b.lo 1b

    // Clear removed directory entry
    mov  x9, #0
2:  str  xzr, [x23, x9]
    add  x9, x9, #8
    cmp  x9, #192
    b.lo 2b

    // Shift payload bytes [w24 + w25 .. w10] down to [w24 ..]
    cbz  w25, 4f
    add  x11, x22, #0x3000
    add  x11, x11, #0x80
    add  w12, w24, w25          // src_off
    mov  w13, w24               // dst_off
3:  cmp  w12, w10
    b.hs 4f
    ldr  x14, [x11, x12]
    str  x14, [x11, x13]
    add  w12, w12, #8
    add  w13, w13, #8
    b    3b

4:  mov  x9, #1
    bfi  x21, x9, #56, #1       // staged_dirty = 1
    mov  w0, #1
    b    9f
8:  mov  w0, #0
9:  ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

// Stage or replace a website file in Staged Bank (validated by BAIFAI bf_site_validate_put!).
// Input: x0 = path_ptr, w1 = path_len, x2 = content_ptr, w3 = content_len
// Output: w0 = HTTP status (200=updated, 201=created, 400=bad_path, 413=too_large, 507=full), x1 = etag_fnv
staged_put_file:
    stp  x29, x30, [sp, #-80]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    stp  x26, x27, [sp, #48]
    str  x28, [sp, #64]

    mov  x22, x0                // path_ptr
    mov  w23, w1                // path_len
    mov  x24, x2                // content_ptr
    mov  w25, w3                // content_len

    bl   validate_site_path
    mov  w26, w0                // valid_path (0/1)

    // Check if path already exists in Staged Bank & compute current used_bytes & file_count
    ldr  x27, [x19, #ST_WS_BASE]
    add  x27, x27, #WS_STAGE_BANK_OFF
    mov  x0, x27
    mov  x1, x22
    mov  w2, w23
    bl   bank_find_path
    mov  w28, #0                // is_replace
    mov  w9, #0                 // old_aligned_bytes
    cbz  x0, 1f
    mov  w28, #1
    ldr  w9, [x0, #0x0C]
    add  w9, w9, #7
    bic  w9, w9, #7
1:
    // Scan directory for active count & total used arena bytes
    mov  w10, #0                // idx
    mov  w11, #0                // file_count
    mov  w12, #0                // used_bytes
2:  mov  x13, #192
    mul  x14, x10, x13
    add  x14, x14, #0x0080
    add  x14, x27, x14
    ldr  w15, [x14, #0]
    cbz  w15, 21f
    add  w11, w11, #1
    ldr  w15, [x14, #0x08]
    ldr  w16, [x14, #0x0C]
    add  w16, w16, #7
    bic  w16, w16, #7
    add  w15, w15, w16
    cmp  w15, w12
    csel w12, w15, w12, hi
21: add  w10, w10, #1
    cmp  w10, #64
    b.lo 2b

    // Net used_bytes excluding any existing copy being replaced
    sub  w2, w12, w9
    orr  w0, w26, w28, lsl #1   // path_flags: bit0=valid, bit1=is_replace
    mov  w1, w25                // content_len
    mov  w3, w11                // current_file_count
    invoke site_validate_put
    mov  w26, w0                // HTTP status (200, 201, 400, 413, 507)
    cmp  w26, #200
    b.eq 3f
    cmp  w26, #201
    b.eq 3f
    mov  x1, #0
    b    9f

3:  // If replacing, remove old version cleanly first
    cbz  w28, 31f
    mov  x0, x22
    mov  w1, w23
    bl   staged_delete_file

31: // Find first free slot & current arena end
    mov  w10, #0
    mov  x28, #0                // free slot ptr
    mov  w12, #0                // arena_end
32: mov  x13, #192
    mul  x14, x10, x13
    add  x14, x14, #0x0080
    add  x14, x27, x14
    ldr  w15, [x14, #0]
    cbnz w15, 33f
    cbnz x28, 34f
    mov  x28, x14
    b    34f
33: ldr  w15, [x14, #0x08]
    ldr  w16, [x14, #0x0C]
    add  w16, w16, #7
    bic  w16, w16, #7
    add  w15, w15, w16
    cmp  w15, w12
    csel w12, w15, w12, hi
34: add  w10, w10, #1
    cmp  w10, #64
    b.lo 32b

    cbz  x28, 85f               // defensive slot guard

    // Copy content bytes into arena at x27 + 0x3080 + w12 (and zero 8B tail pad)
    add  x13, x27, #0x3000
    add  x13, x13, #0x80
    add  x13, x13, x12
    add  w14, w25, #7
    bic  w14, w14, #7
    cbz  w14, 36f
    sub  w15, w14, #8
    str  xzr, [x13, x15]
36: mov  w15, #0
37: cmp  w15, w25
    b.hs 38f
    ldrb w16, [x24, x15]
    strb w16, [x13, x15]
    add  w15, w15, #1
    b    37b

38: // Compute 64-bit BAIFAI fnv_step ETag over file bytes
    str  w12, [sp, #-16]!
    movz x14, #0x2325
    movk x14, #0x8422, lsl #16
    movk x14, #0x9ce4, lsl #32
    movk x14, #0xcbf2, lsl #48
    mov  w15, #0
39: cmp  w15, w25
    b.hs 40f
    str  w15, [sp, #8]
    ldrb w1, [x24, x15]
    mov  x0, x14
    invoke fnv_step
    mov  x14, x0
    ldr  w15, [sp, #8]
    add  w15, w15, #1
    b    39b
40: ldr  w12, [sp], #16         // restore data_offset w12, x14 = etag_fnv

    // Infer MIME ID & populate 192B directory entry x28
    str  x14, [sp, #-16]!
    str  w12, [sp, #8]
    mov  x0, x22
    mov  w1, w23
    bl   infer_mime_id
    mov  w15, w0                // mime_id
    ldr  w12, [sp, #8]
    ldr  x14, [sp], #16

    mov  x9, #0
41: str  xzr, [x28, x9]
    add  x9, x9, #8
    cmp  x9, #192
    b.lo 41b

    mov  w9, #1
    str  w9, [x28, #0x00]       // active = 1
    str  w15, [x28, #0x04]      // mime_id
    str  w12, [x28, #0x08]      // data_offset
    str  w25, [x28, #0x0C]      // data_len
    str  x14, [x28, #0x10]      // etag_fnv
    str  w23, [x28, #0x18]      // path_len
    add  x9, x28, #0x20
    mov  w10, #0
42: cmp  w10, w23
    b.hs 43f
    ldrb w11, [x22, x10]
    strb w11, [x9, x10]
    add  w10, w10, #1
    b    42b

43: mov  x9, #1
    bfi  x21, x9, #56, #1       // staged_dirty = 1
    mov  w0, w26
    mov  x1, x14
    b    9f

85: mov  w0, #507
    mov  x1, #0
9:  ldr  x28, [sp, #64]
    ldp  x26, x27, [sp, #48]
    ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #80
    ret

// Format HTTP response status line + verified BAIFAI Beacon headers + Content-Type + Content-Length.
// Input:
//   x0 = out_ptr
//   x1 = reply_word (from BAIFAI bf_beacon_dispatch)
//   x2 = mime_str_ptr
//   x3 = content_len
//   x4 = etag_fnv (0 = omit ETag)
//   x5 = redirect_loc_ptr (0 = omit, w6 = redirect_loc_len including trailing '/')
// Output: x0 = pointer to start of response body
write_http_headers:
    stp  x29, x30, [sp, #-64]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    stp  x26, x27, [sp, #48]

    mov  x22, x0                // cursor
    mov  x23, x1                // reply_word
    mov  x24, x2                // mime_str
    mov  x25, x3                // content_len
    mov  x26, x4                // etag_fnv
    mov  x27, x5                // redirect_loc_ptr
    mov  w17, w6                // redirect_loc_len
    str  w17, [sp, #-16]!

    // Invoke BAIFAI bf_beacon_headers(reply_word, os_state, is_tls=0)
    mov  x0, x23
    mov  x1, x21
    mov  x2, #0
    invoke beacon_headers
    str  w0, [sp, #4]           // hdr_flags

    // Status line
    ubfx x9, x23, #0, #16       // status
    addr x1, str_http_200
    cmp  w9, #200
    b.eq 1f
    addr x1, str_http_201
    cmp  w9, #201
    b.eq 1f
    addr x1, str_http_202
    cmp  w9, #202
    b.eq 1f
    addr x1, str_http_204
    cmp  w9, #204
    b.eq 1f
    addr x1, str_http_301
    cmp  w9, #301
    b.eq 1f
    addr x1, str_http_304
    cmp  w9, #304
    b.eq 1f
    addr x1, str_http_400
    cmp  w9, #400
    b.eq 1f
    addr x1, str_http_401
    cmp  w9, #401
    b.eq 1f
    addr x1, str_http_404
    cmp  w9, #404
    b.eq 1f
    addr x1, str_http_405
    cmp  w9, #405
    b.eq 1f
    addr x1, str_http_413
    cmp  w9, #413
    b.eq 1f
    addr x1, str_http_507
1:  mov  x0, x22
    bl   buf_puts
    mov  x22, x0

    // Server header
    addr x1, str_hdr_server
    mov  x0, x22
    bl   buf_puts
    mov  x22, x0

    // Content-Type (if mime_str != 0)
    cbz  x24, 2f
    addr x1, str_hdr_ctype
    mov  x0, x22
    bl   buf_puts
    mov  x1, x24
    bl   buf_puts
    addr x1, str_crlf
    bl   buf_puts
    mov  x22, x0

2:  // Content-Length
    addr x1, str_hdr_clen_out
    mov  x0, x22
    bl   buf_puts
    mov  x1, x25
    bl   buf_put_u64
    addr x1, str_crlf
    bl   buf_puts
    mov  x22, x0

    // Location header on 301 directory redirect
    cbz  x27, 3f
    addr x1, str_hdr_location
    mov  x0, x22
    bl   buf_puts
    mov  x1, x27
    ldr  w2, [sp, #0]
    bl   buf_putn
    addr x1, str_slash_crlf
    bl   buf_puts
    mov  x22, x0

3:  // ETag header if non-zero
    cbz  x26, 4f
    addr x1, str_hdr_etag_open
    mov  x0, x22
    bl   buf_puts
    mov  x1, x26
    bl   buf_put_hex64
    addr x1, str_quote_crlf
    bl   buf_puts
    mov  x22, x0

4:  // 401 WWW-Authenticate header
    ubfx x9, x23, #0, #16
    cmp  w9, #401
    b.ne 41f
    addr x1, str_hdr_www_auth
    mov  x0, x22
    bl   buf_puts
    mov  x22, x0

41: // 405 Allow header
    ubfx x9, x23, #0, #16
    cmp  w9, #405
    b.ne 5f
    addr x1, str_hdr_allow
    mov  x0, x22
    bl   buf_puts
    mov  x22, x0

5:  // Verified BAIFAI Beacon security & cache headers (hdr_flags in [sp+4])
    ldr  w14, [sp, #4]
    tbz  w14, #0, 51f
    addr x1, str_hdr_nosniff
    mov  x0, x22
    bl   buf_puts
    mov  x22, x0
51: ldr  w14, [sp, #4]
    tbz  w14, #1, 52f
    addr x1, str_hdr_referrer
    mov  x0, x22
    bl   buf_puts
    mov  x22, x0
52: ldr  w14, [sp, #4]
    tbz  w14, #2, 53f
    addr x1, str_hdr_csp
    mov  x0, x22
    bl   buf_puts
    mov  x22, x0
53: ldr  w14, [sp, #4]
    tbz  w14, #7, 54f
    addr x1, str_hdr_cors
    mov  x0, x22
    bl   buf_puts
    mov  x22, x0

54: // Cache-Control policy (bits 4..6 of hdr_flags)
    ldr  w14, [sp, #4]
    ubfx w9, w14, #4, #3
    addr x1, str_cc_300
    cmp  w9, #0
    b.eq 55f
    addr x1, str_cc_3600
    cmp  w9, #1
    b.eq 55f
    addr x1, str_cc_nocache
    cmp  w9, #2
    b.eq 55f
    addr x1, str_cc_immut
    cmp  w9, #3
    b.eq 55f
    addr x1, str_cc_nostore
55: mov  x0, x22
    bl   buf_puts
    addr x1, str_hdr_conn_close
    bl   buf_puts

    add  sp, sp, #16
    ldp  x26, x27, [sp, #48]
    ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #64
    ret

// Check If-None-Match header against 64-bit ETag x2 in header span (x0=hdr, w1=hdr_len).
// Returns w0 = 0 (no match), 1 (exact), 2 (weak W/), 3 (wildcard *)
check_if_none_match:
    stp  x29, x30, [sp, #-64]!
    stp  x22, x23, [sp, #16]
    mov  x22, x0
    mov  w23, w1
    cbz  x2, 8f

    // Format expected 16-char hex tag at [sp + 32 .. sp + 48]
    add  x0, sp, #32
    mov  x1, x2
    bl   buf_put_hex64

    mov  x0, x22
    mov  w1, w23
    addr x2, str_hdr_inm        // "\r\nif-none-match:"
    mov  w3, #16
    bl   find_header_ci
    cbz  x0, 8f

    ldrb w9, [x0, #0]
    cmp  w9, #'*'
    b.ne 1f
    mov  w0, #3
    b    9f
1:  mov  w10, #1                // 1 = exact
    cmp  w9, #'W'
    b.ne 2f
    ldrb w11, [x0, #1]
    cmp  w11, #'/'
    b.ne 8f
    add  x0, x0, #2
    mov  w10, #2                // 2 = weak
2:  ldrb w9, [x0], #1
    cmp  w9, #'"'
    b.ne 8f
    add  x12, sp, #32
    mov  w13, #0
3:  cmp  w13, #16
    b.hs 4f
    ldrb w14, [x0, x13]
    ldrb w15, [x12, x13]
    cmp  w14, w15
    b.ne 8f
    add  w13, w13, #1
    b    3b
4:  ldrb w14, [x0, #16]
    cmp  w14, #'"'
    b.ne 8f
    mov  w0, w10
    b    9f
8:  mov  w0, #0
9:  ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #64
    ret

// Verify Authorization: Bearer <token> header in (x0=hdr, w1=hdr_len) via BAIFAI bf_beacon_auth!
// Returns w0 = 1 if authorized, 0 otherwise.
check_http_bearer:
    stp  x29, x30, [sp, #-32]!
    stp  x22, x23, [sp, #16]
    mov  x22, x0
    mov  w23, w1
    addr x2, str_hdr_auth       // "\r\nauthorization:"
    mov  w3, #16
    bl   find_header_ci
    cbz  x0, 7f

    // Expect case-insensitive "Bearer " (7 bytes)
    add  x10, x22, x23
    add  x11, x0, #7
    cmp  x11, x10
    b.hi 7f
    ldrb w9, [x0, #0]
    orr  w9, w9, #0x20
    cmp  w9, #'b'
    b.ne 7f
    ldrb w9, [x0, #6]
    cmp  w9, #' '
    b.ne 7f
    add  x0, x0, #7
    // Skip any extra spaces
1:  cmp  x0, x10
    b.hs 7f
    ldrb w9, [x0]
    cmp  w9, #' '
    b.ne 2f
    add  x0, x0, #1
    b    1b
2:  mov  x11, x0
3:  cmp  x11, x10
    b.hs 4f
    ldrb w9, [x11]
    cmp  w9, #32
    b.ls 4f
    add  x11, x11, #1
    b    3b
4:  sub  w1, w11, w0
    cbz  w1, 7f
    bl   hash_token_128
    ldr  x9, [x19, #ST_TOK_LO]
    ldr  x10, [x19, #ST_TOK_HI]
    eor  x2, x1, x10            // xor_hi
    eor  x1, x0, x9             // xor_lo
    mov  x0, #1                 // has_bearer = 1
    ldr  w3, [x19, #ST_AUTH_READY]
    invoke beacon_auth
    b    9f
7:  mov  x0, #0                 // has_bearer = 0
    mov  x1, #1
    mov  x2, #1
    ldr  w3, [x19, #ST_AUTH_READY]
    invoke beacon_auth
9:  ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #32
    ret

// ============================================================================
// Minimal Pure-Assembly JSON Readers for MCP Streamable HTTP & /_baifai/config
// ============================================================================

// Extract JSON-RPC "id" literal (number, quoted string, or null) into 32B buffer x2
json_extract_id:
    stp  x29, x30, [sp, #-32]!
    str  x22, [sp, #16]
    mov  x22, x2
    add  x10, x0, x1            // end
    str  x10, [sp, #24]
    addr x2, str_jkey_id        // "\"id\""
    mov  w3, #4
    bl   find_substr
    ldr  x10, [sp, #24]
    cbz  x0, 7f
1:  cmp  x0, x10
    b.hs 7f
    ldrb w9, [x0], #1
    cmp  w9, #':'
    b.ne 1b
2:  cmp  x0, x10
    b.hs 7f
    ldrb w9, [x0]
    cmp  w9, #32
    b.hi 3f
    add  x0, x0, #1
    b    2b
3:  mov  w11, #0
    cmp  w9, #'"'
    b.eq 5f
4:  cmp  x0, x10
    b.hs 6f
    cmp  w11, #28
    b.hs 6f
    ldrb w9, [x0], #1
    cmp  w9, #','
    b.eq 6f
    cmp  w9, #'}'
    b.eq 6f
    cmp  w9, #32
    b.ls 6f
    strb w9, [x22, x11]
    add  w11, w11, #1
    b    4b
5:  // Quoted string ID
    strb w9, [x22], #1
    add  x0, x0, #1
51: cmp  x0, x10
    b.hs 52f
    cmp  w11, #26
    b.hs 52f
    ldrb w9, [x0], #1
    strb w9, [x22, x11]
    add  w11, w11, #1
    cmp  w9, #'"'
    b.ne 51b
52: strb wzr, [x22, x11]
    b    9f
6:  cbz  w11, 7f
    strb wzr, [x22, x11]
    b    9f
7:  mov  w9, #'n'
    strb w9, [x22, #0]
    mov  w9, #'u'
    strb w9, [x22, #1]
    mov  w9, #'l'
    strb w9, [x22, #2]
    strb w9, [x22, #3]
    strb wzr, [x22, #4]
9:  ldr  x22, [sp, #16]
    ldp  x29, x30, [sp], #32
    ret

// Extract & unescape JSON string value for key (x2, w3) from (x0=json, w1=len) into (x4=out, w5=cap).
// Returns x0 = decoded byte length, or -1 if key not present.
json_extract_str:
    stp  x29, x30, [sp, #-48]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    mov  x22, x4                // out
    mov  w23, w5                // cap
    add  x24, x0, x1            // end
    bl   find_substr
    cbz  x0, 8f
1:  cmp  x0, x24
    b.hs 8f
    ldrb w9, [x0], #1
    cmp  w9, #':'
    b.ne 1b
2:  cmp  x0, x24
    b.hs 8f
    ldrb w9, [x0], #1
    cmp  w9, #32
    b.ls 2b
    cmp  w9, #'"'
    b.ne 8f

    mov  w25, #0                // written
3:  cmp  x0, x24
    b.hs 8f
    ldrb w9, [x0], #1
    cmp  w9, #'"'
    b.eq 7f
    cmp  w9, #'\\'
    b.ne 6f
    cmp  x0, x24
    b.hs 8f
    ldrb w9, [x0], #1
    cmp  w9, #'n'
    b.ne 31f
    mov  w9, #10
    b    6f
31: cmp  w9, #'r'
    b.ne 32f
    mov  w9, #13
    b    6f
32: cmp  w9, #'t'
    b.ne 33f
    mov  w9, #9
    b    6f
33: cmp  w9, #'u'
    b.ne 6f
    // Decode \uXXXX BMP escape into 1-, 2-, or 3-byte UTF-8
    add  x11, x0, #4
    cmp  x11, x24
    b.hi 8f
    ldrb w12, [x0, #0]
    ldrb w13, [x0, #1]
    bl   hex_nibble_pair
    mov  w17, w12
    ldrb w12, [x0, #2]
    ldrb w13, [x0, #3]
    add  x0, x0, #4
    bl   hex_nibble_pair
    orr  w11, w12, w17, lsl #8
    cmp  w11, #0x7F
    b.hi 34f
    mov  w9, w11
    b    6f
34: cmp  w11, #0x7FF
    b.hi 35f
    add  w9, w25, #2
    cmp  w9, w23
    b.hi 8f
    lsr  w9, w11, #6
    orr  w9, w9, #0xC0
    strb w9, [x22, x25]
    add  w25, w25, #1
    and  w9, w11, #0x3F
    orr  w9, w9, #0x80
    b    6f
35: add  w9, w25, #3
    cmp  w9, w23
    b.hi 8f
    lsr  w9, w11, #12
    orr  w9, w9, #0xE0
    strb w9, [x22, x25]
    add  w25, w25, #1
    lsr  w9, w11, #6
    and  w9, w9, #0x3F
    orr  w9, w9, #0x80
    strb w9, [x22, x25]
    add  w25, w25, #1
    and  w9, w11, #0x3F
    orr  w9, w9, #0x80
6:  cmp  w25, w23
    b.hs 8f
    strb w9, [x22, x25]
    add  w25, w25, #1
    b    3b
7:  strb wzr, [x22, x25]
    mov  w0, w25
    b    9f
8:  mov  x0, #-1
9:  ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

hex_nibble_pair:
    // w12=hi char, w13=lo char -> w12 = byte
    orr  w14, w12, #0x20
    cmp  w12, #'9'
    sub  w15, w12, #'0'
    sub  w16, w14, #('a' - 10)
    csel w12, w15, w16, ls
    and  w12, w12, #15
    orr  w14, w13, #0x20
    cmp  w13, #'9'
    sub  w15, w13, #'0'
    sub  w16, w14, #('a' - 10)
    csel w13, w15, w16, ls
    and  w13, w13, #15
    orr  w12, w13, w12, lsl #4
    ret

// Extract JSON integer or boolean for key (x2, w3) from (x0=json, w1=len).
// Returns x0 = integer >= 0 (true=1, false=0), or -1 if absent.
json_extract_int:
    stp  x29, x30, [sp, #-32]!
    str  x22, [sp, #16]
    add  x22, x0, x1
    bl   find_substr
    cbz  x0, 8f
1:  cmp  x0, x22
    b.hs 8f
    ldrb w9, [x0], #1
    cmp  w9, #':'
    b.ne 1b
2:  cmp  x0, x22
    b.hs 8f
    ldrb w9, [x0]
    cmp  w9, #32
    b.hi 3f
    add  x0, x0, #1
    b    2b
3:  cmp  w9, #'t'
    b.ne 4f
    mov  x0, #1
    b    9f
4:  cmp  w9, #'f'
    b.ne 5f
    mov  x0, #0
    b    9f
5:  cmp  w9, #'0'
    b.lo 8f
    cmp  w9, #'9'
    b.hi 8f
    mov  x1, x22
    bl   parse_u64_dec
    b    9f
8:  mov  x0, #-1
9:  ldr  x22, [sp, #16]
    ldp  x29, x30, [sp], #32
    ret

// Equal NUL-terminated string check: x0=a, x1=b -> w0 = 1 if equal else 0
str_eq:
1:  ldrb w9, [x0], #1
    ldrb w10, [x1], #1
    cmp  w9, w10
    b.ne 8f
    cbnz w9, 1b
    mov  w0, #1
    ret
8:  mov  w0, #0
    ret

// Format status JSON into x0 (w1 = include_files 0/1) -> returns updated x0
format_status_json:
    stp  x29, x30, [sp, #-48]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    mov  x22, x0
    mov  w23, w1

    addr x1, str_st_p1          // {"os":"BAIFAI-OS","version":"2.0","server":"Beacon","arch":"arm64","boot":"uefi-bare-metal","c_bytes":0,"rust_bytes":0,"gen2_verified":true,"instance_id":"
    mov  x0, x22
    bl   buf_puts
    add  x1, x19, #ST_IID_STR
    ldr  w2, [x19, #ST_IID_LEN]
    bl   buf_putn
    addr x1, str_st_p2          // ","auth_mode":
    bl   buf_puts
    ubfx x1, x21, #28, #4
    bl   buf_put_u64
    addr x1, str_st_p3          // ,"nvme_ready":
    bl   buf_puts
    ldr  w9, [x19, #ST_NVME_READY]
    addr x1, str_true
    addr x10, str_false
    cmp  w9, #1
    csel x1, x1, x10, eq
    bl   buf_puts
    addr x1, str_st_p4          // ,"active_bank":
    bl   buf_puts
    ldr  w1, [x19, #ST_NVME_ACTIVE_BK]
    bl   buf_put_u64
    addr x1, str_st_p5          // ,"generation":
    bl   buf_puts
    ubfx x1, x21, #32, #15
    bl   buf_put_u64
    addr x1, str_st_p6          // ,"files":
    bl   buf_puts
    ubfx x1, x21, #48, #8
    bl   buf_put_u64
    addr x1, str_st_p7          // ,"staged_dirty":
    bl   buf_puts
    ubfx x9, x21, #56, #1
    addr x1, str_true
    addr x10, str_false
    cmp  x9, #1
    csel x1, x1, x10, eq
    bl   buf_puts
    addr x1, str_st_p8          // ,"csp_strict":
    bl   buf_puts
    ubfx x9, x21, #57, #1
    addr x1, str_true
    addr x10, str_false
    cmp  x9, #1
    csel x1, x1, x10, eq
    bl   buf_puts
    addr x1, str_st_p9          // ,"cache_mode":
    bl   buf_puts
    ubfx x1, x21, #58, #2
    bl   buf_put_u64
    addr x1, str_st_p10         // ,"nvme_commits":
    bl   buf_puts
    ldr  w1, [x19, #ST_NVME_COMMITS]
    bl   buf_put_u64
    addr x1, str_st_p11         // ,"http_requests":
    bl   buf_puts
    ldr  x1, [x19, #ST_HTTP_REQS]
    bl   buf_put_u64
    mov  x22, x0

    cbz  w23, 5f
    // Append ,"catalog":[...] from Live Bank
    addr x1, str_st_cat_open
    mov  x0, x22
    bl   buf_puts
    mov  x22, x0

    ldr  x24, [x19, #ST_WS_BASE]
    add  x24, x24, #WS_LIVE_BANK_OFF
    mov  w25, #0                // slot idx
    mov  w23, #0                // emitted count
1:  mov  x9, #192
    mul  x10, x25, x9
    add  x10, x10, #0x0080
    add  x10, x24, x10
    ldr  w11, [x10, #0]
    cbz  w11, 3f
    cbz  w23, 2f
    mov  w9, #','
    strb w9, [x22], #1
2:  add  w23, w23, #1
    str  x10, [sp, #-16]!
    addr x1, str_cat_item_p1    // {"path":"
    mov  x0, x22
    bl   buf_puts
    ldr  x10, [sp]
    add  x1, x10, #0x20
    ldr  w2, [x10, #0x18]
    bl   buf_put_json_escaped
    addr x1, str_cat_item_p2    // ","bytes":
    bl   buf_puts
    ldr  x10, [sp]
    ldr  w1, [x10, #0x0C]
    bl   buf_put_u64
    addr x1, str_cat_item_p3    // ,"etag":"
    bl   buf_puts
    ldr  x10, [sp]
    ldr  x1, [x10, #0x10]
    bl   buf_put_hex64
    addr x1, str_cat_item_p4    // "}
    bl   buf_puts
    mov  x22, x0
    add  sp, sp, #16
3:  add  w25, w25, #1
    cmp  w25, #64
    b.lo 1b

    mov  w9, #']'
    strb w9, [x22], #1

5:  mov  w9, #'}'
    strb w9, [x22], #1
    mov  x0, x22
    ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

// Apply JSON configuration body (x0=body, w1=len): csp_strict, cache_mode, rotate_token
apply_config_body:
    stp  x29, x30, [sp, #-160]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    mov  x22, x0
    mov  w23, w1
    mov  w24, #0                // cfg_mask
    mov  w25, #0                // cfg_values

    // Check "csp_strict"
    mov  x0, x22
    mov  w1, w23
    addr x2, str_jkey_csp
    mov  w3, #12
    bl   json_extract_int
    cmn  x0, #1
    b.eq 1f
    orr  w24, w24, #1
    and  w0, w0, #1
    orr  w25, w25, w0

1:  // Check "cache_mode"
    mov  x0, x22
    mov  w1, w23
    addr x2, str_jkey_cache
    mov  w3, #12
    bl   json_extract_int
    cmn  x0, #1
    b.eq 2f
    orr  w24, w24, #2
    and  w0, w0, #3
    orr  w25, w25, w0, lsl #1

2:  // Check "rotate_token"
    mov  x0, x22
    mov  w1, w23
    addr x2, str_jkey_rot
    mov  w3, #14
    add  x4, sp, #48
    mov  w5, #96
    bl   json_extract_str
    cmn  x0, #1
    b.eq 3f
    cmp  w0, #8                 // require >= 8-byte rotated token
    b.lo 3f
    mov  w1, w0
    add  x0, sp, #48
    bl   hash_token_128
    str  x0, [x19, #ST_TOK_LO]
    str  x1, [x19, #ST_TOK_HI]
    mov  w9, #1
    str  w9, [x19, #ST_AUTH_READY]
    orr  w24, w24, #4

3:  mov  x0, x21
    mov  w1, w24
    mov  w2, w25
    invoke site_apply_config
    mov  x21, x0
    mov  w0, w24
    ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #160
    ret

// ============================================================================
// Main Beacon + MCP + REST HTTP/1.1 Request Handler
// Input: x0 = req_ptr, w1 = req_len, x2 = out_ptr (512 KiB WS_HTTP_TX_OFF)
// Output: x0 = total HTTP response byte length written at out_ptr
// ============================================================================

beacon_handle_http:
    sub  sp, sp, #512
    stp  x29, x30, [sp, #0]
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    stp  x26, x27, [sp, #48]
    str  x28, [sp, #64]

    mov  x22, x0                // req_ptr
    mov  w23, w1                // req_len
    mov  x24, x2                // out_ptr

    ldr  x9, [x19, #ST_HTTP_REQS]
    add  x9, x9, #1
    str  x9, [x19, #ST_HTTP_REQS]

    // 1. Locate "\r\n\r\n"
    mov  x0, x22
    mov  w1, w23
    bl   find_header_end
    cbz  x0, 90f                // malformed HTTP -> endpoint_kind 0
    mov  w25, w0                // hdr_end_off
    add  x26, x22, x25          // body_ptr
    sub  w27, w23, w25          // available body bytes

    // Clamp body_len to Content-Length if specified
    mov  x0, x22
    mov  w1, w25
    addr x2, str_hdr_clen
    mov  w3, #17
    bl   find_header_ci
    cbz  x0, 1f
    add  x1, x22, x25
    bl   parse_u64_dec
    cmp  x0, x27
    csel w27, w0, w27, lo
1:
    // 2. Parse HTTP Method (1=GET 2=HEAD 3=POST 4=PUT 5=DELETE 6=OPTIONS 0=OTHER)
    mov  w28, #0                // method_code
    ldrb w9, [x22, #0]
    ldrb w10, [x22, #1]
    ldrb w11, [x22, #2]
    ldrb w12, [x22, #3]
    cmp  w9, #'G'
    b.ne 11f
    cmp  w10, #'E'
    b.ne 16f
    cmp  w11, #'T'
    b.ne 16f
    cmp  w12, #' '
    b.ne 16f
    mov  w28, #1
    add  x13, x22, #4
    b    17f
11: cmp  w9, #'H'
    b.ne 12f
    cmp  w10, #'E'
    b.ne 16f
    ldrb w13, [x22, #4]
    cmp  w13, #' '
    b.ne 16f
    mov  w28, #2
    add  x13, x22, #5
    b    17f
12: cmp  w9, #'P'
    b.ne 14f
    cmp  w10, #'O'
    b.ne 13f
    ldrb w13, [x22, #4]
    cmp  w13, #' '
    b.ne 16f
    mov  w28, #3                // POST
    add  x13, x22, #5
    b    17f
13: cmp  w10, #'U'
    b.ne 16f
    cmp  w11, #'T'
    b.ne 16f
    cmp  w12, #' '
    b.ne 16f
    mov  w28, #4                // PUT
    add  x13, x22, #4
    b    17f
14: cmp  w9, #'D'
    b.ne 15f
    ldrb w13, [x22, #6]
    cmp  w13, #' '
    b.ne 16f
    mov  w28, #5                // DELETE
    add  x13, x22, #7
    b    17f
15: cmp  w9, #'O'
    b.ne 16f
    ldrb w13, [x22, #7]
    cmp  w13, #' '
    b.ne 16f
    mov  w28, #6                // OPTIONS
    add  x13, x22, #8
    b    17f
16: // Unknown verb: scan past first space
    mov  x13, x22
161:add  x14, x22, x25
    cmp  x13, x14
    b.hs 90f
    ldrb w9, [x13], #1
    cmp  w9, #' '
    b.ne 161b

17: // Extract raw path (up to ' ', '?', '\r', max 140 chars) into [sp + 128 .. sp + 272]
    ldrb w9, [x13]
    cmp  w9, #'/'
    b.ne 90f
    add  x14, sp, #128
    mov  w15, #0
    add  x16, x22, x25
18: cmp  x13, x16
    b.hs 19f
    ldrb w9, [x13], #1
    cmp  w9, #' '
    b.eq 19f
    cmp  w9, #'?'
    b.eq 19f
    cmp  w9, #13
    b.ls 19f
    cmp  w15, #140
    b.hs 90f
    strb w9, [x14, x15]
    add  w15, w15, #1
    b    18b
19: strb wzr, [x14, x15]
    str  w15, [sp, #72]         // raw_path_len

    // 3. Evaluate Bearer Token Auth via BAIFAI bf_beacon_auth
    mov  x0, x22
    mov  w1, w25
    bl   check_http_bearer
    str  w0, [sp, #76]          // authed (0/1)

    // 4. Classify endpoint_kind:
    //   Check "/mcp"
    add  x0, sp, #128
    addr x1, str_path_mcp
    bl   str_eq
    cbnz w0, 50f

    //   Check "/_baifai/" prefix (9 chars)
    ldr  w15, [sp, #72]
    cmp  w15, #9
    b.lo 30f
    add  x0, sp, #128
    mov  w1, #9
    addr x2, str_prefix_admin   // "/_baifai/"
    mov  w3, #9
    bl   find_substr
    cbnz x0, 40f

30: // --- Static Website or AI Discovery Route (endpoint_kind = 1) ---
    str  xzr, [sp, #80]         // matched entry ptr
    str  wzr, [sp, #88]         // discovery_kind
    str  wzr, [sp, #92]         // is_dir_redirect

    // Check discovery paths
    add  x0, sp, #128
    addr x1, str_path_well_known
    bl   str_eq
    cbz  w0, 31f
    mov  w9, #1
    str  w9, [sp, #88]
    b    32f
31: add  x0, sp, #128
    addr x1, str_path_llms
    bl   str_eq
    cbz  w0, 32f
    mov  w9, #2
    str  w9, [sp, #88]

32: // Check if raw path == "/404.html"
    add  x0, sp, #128
    addr x1, str_path_404
    bl   str_eq
    mov  w9, w0                 // is_404_path (bit 2 of lookup_flags)
    lsl  w9, w9, #2
    str  w9, [sp, #96]          // lookup_flags

    // Build normalized lookup path at [sp + 288 .. sp + 448]:
    // If raw_path ends with '/', append "index.html"
    add  x0, sp, #288
    add  x1, sp, #128
    ldr  w2, [sp, #72]
    bl   buf_putn
    ldr  w15, [sp, #72]
    add  x14, sp, #128
    sub  w9, w15, #1
    ldrb w10, [x14, x9]
    cmp  w10, #'/'
    b.ne 33f
    addr x1, str_index_html     // "index.html"
    bl   buf_puts
33: strb wzr, [x0]
    add  x1, sp, #288
    sub  w2, w0, w1             // norm_len

    ldr  x0, [x19, #ST_WS_BASE]
    add  x0, x0, #WS_LIVE_BANK_OFF
    bl   bank_find_path
    cbz  x0, 34f
    str  x0, [sp, #80]          // matched entry!
    ldr  w9, [sp, #96]
    orr  w9, w9, #1             // bit0 = exact_hit
    str  w9, [sp, #96]
    b    36f

34: // No exact hit: if raw_path did NOT end in '/', check "<raw_path>/index.html" for 301 redirect!
    ldr  w15, [sp, #72]
    add  x14, sp, #128
    sub  w9, w15, #1
    ldrb w10, [x14, x9]
    cmp  w10, #'/'
    b.eq 36f
    add  x0, sp, #288
    mov  x1, x14
    mov  w2, w15
    bl   buf_putn
    addr x1, str_slash_index    // "/index.html"
    bl   buf_puts
    strb wzr, [x0]
    add  x1, sp, #288
    sub  w2, w0, w1
    ldr  x0, [x19, #ST_WS_BASE]
    add  x0, x0, #WS_LIVE_BANK_OFF
    bl   bank_find_path
    cbz  x0, 36f
    ldr  w9, [sp, #96]
    orr  w9, w9, #2             // bit1 = dir_index_hit
    str  w9, [sp, #96]

36: // Check If-None-Match if exact_hit
    mov  w0, #0
    ldr  x10, [sp, #80]
    cbz  x10, 37f
    ldr  x2, [x10, #0x10]       // etag_fnv
    mov  x0, x22
    mov  w1, w25
    bl   check_if_none_match
37: // Call BAIFAI bf_beacon_dispatch(1, method, lookup_flags | (etag_match<<4), discovery_kind)
    ldr  w2, [sp, #96]
    orr  w2, w2, w0, lsl #4
    mov  x0, #1
    mov  w1, w28
    ldr  w3, [sp, #88]
    invoke beacon_dispatch
    mov  x23, x0                // reply_word

    ubfx x9, x23, #16, #8       // action_code
    cmp  w9, #1                 // STATIC_ASSET
    b.eq 380f
    cmp  w9, #2                 // STATIC_REDIRECT (301)
    b.eq 385f
    cmp  w9, #4                 // DISCOVERY_JSON
    b.eq 390f
    cmp  w9, #5                 // DISCOVERY_LLMS
    b.eq 395f
    cmp  w9, #19                // CORS_OPTIONS (204)
    b.eq 398f
    cmp  w9, #30                // 405
    b.eq 398f

    // Action 3: STATIC_404 -> serve custom /404.html from Live Bank if present!
    ldr  x0, [x19, #ST_WS_BASE]
    add  x0, x0, #WS_LIVE_BANK_OFF
    addr x1, str_path_404
    mov  w2, #9
    bl   bank_find_path
    cbz  x0, 375f
    mov  x10, x0
    ldr  w3, [x10, #0x0C]       // data_len
    ldr  w11, [x10, #0x08]      // data_off
    str  x10, [sp, #80]
    mov  x0, x24
    mov  x1, x23
    addr x2, str_mime_html
    mov  x4, #0
    mov  x5, #0
    mov  w6, #0
    bl   write_http_headers
    ubfx x9, x23, #24, #1       // send_body
    cbz  w9, 99f
    ldr  x10, [sp, #80]
    ldr  x12, [x19, #ST_WS_BASE]
    add  x12, x12, #WS_LIVE_BANK_OFF
    add  x12, x12, #0x3000
    add  x12, x12, #0x80
    ldr  w11, [x10, #0x08]
    add  x1, x12, x11
    ldr  w2, [x10, #0x0C]
    bl   buf_putn
    b    99f
375:addr x1, str_fallback_404
    mov  x0, x24
    add  x0, x0, #0x40000
    bl   buf_puts
    add  x10, x24, #0x40000
    sub  x3, x0, x10
    str  x3, [sp, #80]
    mov  x0, x24
    mov  x1, x23
    addr x2, str_mime_txt
    mov  x4, #0
    mov  x5, #0
    mov  w6, #0
    bl   write_http_headers
    ubfx x9, x23, #24, #1
    cbz  w9, 99f
    add  x1, x24, #0x40000
    ldr  w2, [sp, #80]
    bl   buf_putn
    b    99f

380:// STATIC_ASSET (200 or 304)
    ldr  x10, [sp, #80]
    ldr  w0, [x10, #0x04]       // mime_id
    bl   mime_str_ptr
    mov  x2, x0
    ldr  x10, [sp, #80]
    ubfx x9, x23, #0, #16
    ldr  w3, [x10, #0x0C]       // content_len
    cmp  w9, #304
    csel w3, wzr, w3, eq        // Content-Length: 0 on 304
    ldr  x4, [x10, #0x10]       // etag_fnv
    mov  x0, x24
    mov  x1, x23
    mov  x5, #0
    mov  w6, #0
    bl   write_http_headers
    ubfx x9, x23, #24, #1       // send_body
    cbz  w9, 99f
    ldr  x10, [sp, #80]
    ldr  x12, [x19, #ST_WS_BASE]
    add  x12, x12, #WS_LIVE_BANK_OFF
    add  x12, x12, #0x3000
    add  x12, x12, #0x80
    ldr  w11, [x10, #0x08]
    add  x1, x12, x11
    ldr  w2, [x10, #0x0C]
    bl   buf_putn
    b    99f

385:// STATIC_REDIRECT (301 Location: <raw_path>/)
    mov  x0, x24
    mov  x1, x23
    mov  x2, #0
    mov  x3, #0
    mov  x4, #0
    add  x5, sp, #128
    ldr  w6, [sp, #72]
    bl   write_http_headers
    b    99f

390:// DISCOVERY_JSON (/.well-known/baifai.json)
    addr x1, str_disc_json
    b    396f
395:// DISCOVERY_LLMS (/llms.txt)
    addr x1, str_disc_llms
396:add  x10, x24, #0x40000
    mov  x0, x10
    bl   buf_puts
    add  x10, x24, #0x40000
    sub  x3, x0, x10
    str  x3, [sp, #80]
    ldr  w9, [sp, #88]
    addr x2, str_mime_json
    addr x11, str_mime_txt
    cmp  w9, #1
    csel x2, x2, x11, eq
    mov  x0, x24
    mov  x1, x23
    mov  x4, #0
    mov  x5, #0
    mov  w6, #0
    bl   write_http_headers
    ubfx x9, x23, #24, #1
    cbz  w9, 99f
    add  x1, x24, #0x40000
    ldr  w2, [sp, #80]
    bl   buf_putn
    b    99f

398:// Bodyless 204 / 405
    mov  x0, x24
    mov  x1, x23
    mov  x2, #0
    mov  x3, #0
    mov  x4, #0
    mov  x5, #0
    mov  w6, #0
    bl   write_http_headers
    b    99f

// ============================================================================
// REST AI Configuration API (`/_baifai/*`, endpoint_kind 3..9)
// ============================================================================
40: // x0 points right after "/_baifai/" in [sp+128]
    mov  x14, x0
    mov  w15, #3                // default endpoint_kind = 3 (unknown subpath 0)
    mov  x0, x14
    addr x1, str_sub_health
    bl   str_eq
    cbz  w0, 401f
    mov  w15, #4                // health
    b    410f
401:mov  x0, x14
    addr x1, str_sub_status
    bl   str_eq
    cbz  w0, 402f
    mov  w15, #5                // status
    b    410f
402:mov  x0, x14
    addr x1, str_sub_config
    bl   str_eq
    cbz  w0, 403f
    mov  w15, #7                // config
    b    410f
403:mov  x0, x14
    addr x1, str_sub_commit
    bl   str_eq
    cbz  w0, 404f
    mov  w15, #8                // commit
    b    410f
404:mov  x0, x14
    addr x1, str_sub_rollback
    bl   str_eq
    cbz  w0, 405f
    mov  w15, #9                // rollback
    b    410f
405:// Check "site/" prefix (5 chars -> site path starts at x14 + 4 including leading '/')
    ldrb w9, [x14, #0]
    cmp  w9, #'s'
    b.ne 410f
    ldrb w9, [x14, #1]
    cmp  w9, #'i'
    b.ne 410f
    ldrb w9, [x14, #2]
    cmp  w9, #'t'
    b.ne 410f
    ldrb w9, [x14, #3]
    cmp  w9, #'e'
    b.ne 410f
    ldrb w9, [x14, #4]
    cmp  w9, #'/'
    b.ne 410f
    mov  w15, #6                // site/<path>

410:mov  w0, w15
    mov  w1, w28                // method
    mov  x2, #0
    ldr  w3, [sp, #76]          // authed
    invoke beacon_dispatch
    mov  x23, x0                // reply_word
    ubfx x9, x23, #16, #8       // action_code

    cmp  w9, #10                // ADMIN_HEALTH
    b.eq 420f
    cmp  w9, #11                // ADMIN_UNAUTH (401)
    b.eq 425f
    cmp  w9, #12                // ADMIN_STATUS
    b.eq 430f
    cmp  w9, #13                // ADMIN_PUT_FILE
    b.eq 435f
    cmp  w9, #14                // ADMIN_DEL_FILE
    b.eq 440f
    cmp  w9, #15                // ADMIN_GET_FILE
    b.eq 445f
    cmp  w9, #16                // ADMIN_CONFIG
    b.eq 450f
    cmp  w9, #17                // ADMIN_COMMIT
    b.eq 455f
    cmp  w9, #18                // ADMIN_ROLLBACK
    b.eq 460f
    cmp  w9, #19                // 204 OPTIONS
    b.eq 398b
    // 404 or 405 JSON error
    addr x1, str_err_not_found
    b    490f

420:// ADMIN_HEALTH (public summary, include_files = 0)
    add  x0, x24, #0x40000
    mov  w1, #0
    bl   format_status_json
    b    492f

425:// ADMIN_UNAUTH (401)
    addr x1, str_err_unauth
    b    490f

430:// ADMIN_STATUS (authenticated full catalog, include_files = 1)
    add  x0, x24, #0x40000
    mov  w1, #1
    bl   format_status_json
    b    492f

435:// ADMIN_PUT_FILE: site path starts at [sp + 128 + 13] ("/_baifai/site" = 13 chars, so index 13 is '/')
    add  x0, sp, #(128 + 13)
    ldr  w1, [sp, #72]
    sub  w1, w1, #13
    mov  x2, x26                // body_ptr
    mov  w3, w27                // body_len
    bl   staged_put_file
    // w0 = status (200/201/400/413/507), x1 = etag
    bfi  x23, x0, #0, #16       // update HTTP status in reply_word!
    str  x1, [sp, #80]
    cmp  w0, #200
    b.eq 436f
    cmp  w0, #201
    b.eq 436f
    addr x1, str_err_bad_put
    b    490f
436:add  x0, x24, #0x40000
    addr x1, str_put_ok_p1      // {"ok":true,"staged":true,"bytes":
    bl   buf_puts
    mov  w1, w27
    bl   buf_put_u64
    addr x1, str_put_ok_p2      // ,"etag":"
    bl   buf_puts
    ldr  x1, [sp, #80]
    bl   buf_put_hex64
    addr x1, str_cat_item_p4    // "}
    bl   buf_puts
    b    492f

440:// ADMIN_DEL_FILE
    add  x0, sp, #(128 + 13)
    ldr  w1, [sp, #72]
    sub  w1, w1, #13
    bl   staged_delete_file
    cbz  w0, 441f
    addr x1, str_del_ok
    b    490f
441:mov  x9, #404
    bfi  x23, x9, #0, #16
    addr x1, str_err_not_found
    b    490f

445:// ADMIN_GET_FILE (from Staged Bank!)
    ldr  x0, [x19, #ST_WS_BASE]
    add  x0, x0, #WS_STAGE_BANK_OFF
    add  x1, sp, #(128 + 13)
    ldr  w2, [sp, #72]
    sub  w2, w2, #13
    bl   bank_find_path
    cbz  x0, 441b
    str  x0, [sp, #80]
    ldr  w0, [x0, #0x04]
    bl   mime_str_ptr
    mov  x2, x0
    ldr  x10, [sp, #80]
    ldr  w3, [x10, #0x0C]
    ldr  x4, [x10, #0x10]
    mov  x0, x24
    mov  x1, x23
    mov  x5, #0
    mov  w6, #0
    bl   write_http_headers
    ubfx x9, x23, #24, #1
    cbz  w9, 99f
    ldr  x10, [sp, #80]
    ldr  x12, [x19, #ST_WS_BASE]
    add  x12, x12, #WS_STAGE_BANK_OFF
    add  x12, x12, #0x3000
    add  x12, x12, #0x80
    ldr  w11, [x10, #0x08]
    add  x1, x12, x11
    ldr  w2, [x10, #0x0C]
    bl   buf_putn
    b    99f

450:// ADMIN_CONFIG
    mov  x0, x26
    mov  w1, w27
    bl   apply_config_body
    add  x0, x24, #0x40000
    mov  w1, #0
    bl   format_status_json
    b    492f

455:// ADMIN_COMMIT (atomic two-bank NVMe commit!)
    bl   storage_commit_staged
    cbz  x0, 456f
    add  x0, x24, #0x40000
    mov  w1, #1
    bl   format_status_json
    b    492f
456:mov  x9, #500
    bfi  x23, x9, #0, #16
    addr x1, str_err_commit
    b    490f

460:// ADMIN_ROLLBACK (restore Staged Bank = Live Bank, clear staged_dirty)
    ldr  x10, [x19, #ST_WS_BASE]
    add  x0, x10, #WS_STAGE_BANK_OFF
    add  x1, x10, #WS_LIVE_BANK_OFF
    bl   bank_copy
    bfi  x21, xzr, #56, #1
    addr x1, str_rollback_ok
    b    490f

490:add  x0, x24, #0x40000
    bl   buf_puts
492:add  x10, x24, #0x40000
    sub  x3, x0, x10            // json_len
    str  x3, [sp, #80]
    mov  x0, x24
    mov  x1, x23
    addr x2, str_mime_json
    mov  x4, #0
    mov  x5, #0
    mov  w6, #0
    bl   write_http_headers
    ubfx x9, x23, #24, #1
    cbz  w9, 99f
    add  x1, x24, #0x40000
    ldr  w2, [sp, #80]
    bl   buf_putn
    b    99f

// ============================================================================
// Streamable HTTP Model Context Protocol (`POST /mcp`, JSON-RPC 2.0)
// ============================================================================
50: // Extract JSON-RPC id into [sp + 288 .. sp + 320] & method into [sp + 320 .. sp + 384]
    mov  x0, x26
    mov  w1, w27
    add  x2, sp, #288
    bl   json_extract_id

    mov  w15, #0                // rpc_tool_id (0 = invalid)
    cmp  w28, #3                // only parse JSON body when POST
    b.ne 52f
    mov  x0, x26
    mov  w1, w27
    addr x2, str_jkey_method
    mov  w3, #8
    add  x4, sp, #320
    mov  w5, #60
    bl   json_extract_str
    cmn  x0, #1
    b.eq 52f

    add  x0, sp, #320
    addr x1, str_rpc_init
    bl   str_eq
    cbz  w0, 501f
    mov  w15, #1
    b    52f
501:add  x0, sp, #320
    addr x1, str_rpc_inited
    bl   str_eq
    cbz  w0, 502f
    mov  w15, #2
    b    52f
502:add  x0, sp, #320
    addr x1, str_rpc_ping
    bl   str_eq
    cbz  w0, 503f
    mov  w15, #3
    b    52f
503:add  x0, sp, #320
    addr x1, str_rpc_tlist
    bl   str_eq
    cbz  w0, 504f
    mov  w15, #4
    b    52f
504:add  x0, sp, #320
    addr x1, str_rpc_tcall
    bl   str_eq
    cbz  w0, 52f
    // Extract tool "name" into [sp + 384 .. sp + 448]
    mov  x0, x26
    mov  w1, w27
    addr x2, str_jkey_name
    mov  w3, #6
    add  x4, sp, #384
    mov  w5, #60
    bl   json_extract_str
    cmn  x0, #1
    b.eq 52f

    add  x0, sp, #384
    addr x1, str_tool_status
    bl   str_eq
    cbz  w0, 511f
    mov  w15, #5
    b    52f
511:add  x0, sp, #384
    addr x1, str_tool_list
    bl   str_eq
    cbz  w0, 512f
    mov  w15, #6
    b    52f
512:add  x0, sp, #384
    addr x1, str_tool_get
    bl   str_eq
    cbz  w0, 513f
    mov  w15, #7
    b    52f
513:add  x0, sp, #384
    addr x1, str_tool_put
    bl   str_eq
    cbz  w0, 514f
    mov  w15, #8
    b    52f
514:add  x0, sp, #384
    addr x1, str_tool_del
    bl   str_eq
    cbz  w0, 515f
    mov  w15, #9
    b    52f
515:add  x0, sp, #384
    addr x1, str_tool_cfg
    bl   str_eq
    cbz  w0, 516f
    mov  w15, #10
    b    52f
516:add  x0, sp, #384
    addr x1, str_tool_commit
    bl   str_eq
    cbz  w0, 517f
    mov  w15, #11
    b    52f
517:add  x0, sp, #384
    addr x1, str_tool_rollback
    bl   str_eq
    cbz  w0, 52f
    mov  w15, #12

52: str  w15, [sp, #84]         // save rpc_tool_id
    mov  x0, #2                 // endpoint_kind = 2 (/mcp)
    mov  w1, w28                // HTTP method
    mov  w2, w15                // rpc_tool_id
    ldr  w3, [sp, #76]          // authed
    invoke beacon_dispatch
    mov  x23, x0                // reply_word
    ubfx x9, x23, #16, #8       // action_code

    cmp  w9, #19                // 204 OPTIONS
    b.eq 398b
    cmp  w9, #20                // 405 MCP_METHOD_ERR
    b.eq 580f
    cmp  w9, #23                // 401 MCP_UNAUTH
    b.eq 582f
    cmp  w9, #24                // 400 MCP_BAD_REQ
    b.eq 584f

    ldr  w15, [sp, #84]
    cmp  w15, #2                // notifications/initialized -> 202 empty
    b.eq 398b

    // Build JSON-RPC 2.0 envelope at x24 + 0x40000: {"jsonrpc":"2.0","id":<id>,"result":...}
    add  x0, x24, #0x40000
    addr x1, str_rpc_open       // {"jsonrpc":"2.0","id":
    bl   buf_puts
    add  x1, sp, #288
    bl   buf_puts
    addr x1, str_rpc_res_key    // ,"result":
    bl   buf_puts
    mov  x12, x0

    ldr  w15, [sp, #84]
    cmp  w15, #1
    b.ne 531f
    addr x1, str_mcp_init_res
    mov  x0, x12
    bl   buf_puts
    mov  w9, #'}'
    strb w9, [x0], #1
    b    492b
531:cmp  w15, #3
    b.ne 532f
    addr x1, str_empty_obj      // {}}
    mov  x0, x12
    bl   buf_puts
    b    492b
532:cmp  w15, #4
    b.ne 540f
    addr x1, str_mcp_tools_res
    mov  x0, x12
    bl   buf_puts
    mov  w9, #'}'
    strb w9, [x0], #1
    b    492b

540:// Tool execution (rpc_tool_id 5..12): build inner payload at x24 + 0x60000 first,
    // then wrap in {"content":[{"type":"text","text":"<escaped>"}],"isError":false}}
    str  x12, [sp, #96]         // save outer cursor
    add  x13, x24, #0x60000     // inner result scratch
    str  wzr, [sp, #104]        // is_error = 0

    cmp  w15, #5                // baifai_status
    b.ne 542f
    mov  x0, x13
    ldr  w1, [sp, #76]          // include catalog if authed!
    bl   format_status_json
    b    570f

542:cmp  w15, #6                // baifai_list_files
    b.ne 544f
    mov  x0, x13
    mov  w1, #1
    bl   format_status_json
    b    570f

544:cmp  w15, #7                // baifai_get_file
    b.ne 546f
    mov  x0, x26
    mov  w1, w27
    addr x2, str_jkey_path
    mov  w3, #6
    add  x4, sp, #384
    mov  w5, #127
    bl   json_extract_str
    cmn  x0, #1
    b.eq 565f
    mov  w2, w0
    ldr  x0, [x19, #ST_WS_BASE]
    add  x0, x0, #WS_STAGE_BANK_OFF
    add  x1, sp, #384
    bl   bank_find_path
    cbz  x0, 566f
    mov  x10, x0
    ldr  x11, [x19, #ST_WS_BASE]
    add  x11, x11, #WS_STAGE_BANK_OFF
    add  x11, x11, #0x3000
    add  x11, x11, #0x80
    ldr  w12, [x10, #0x08]
    add  x1, x11, x12
    ldr  w2, [x10, #0x0C]
    add  x0, x24, #0x60000
    bl   buf_putn
    b    570f

546:cmp  w15, #8                // baifai_put_file
    b.ne 548f
    mov  x0, x26
    mov  w1, w27
    addr x2, str_jkey_path
    mov  w3, #6
    add  x4, sp, #384
    mov  w5, #127
    bl   json_extract_str
    cmn  x0, #1
    b.eq 565f
    str  w0, [sp, #108]         // path_len
    // Extract "content" into x24 + 0x20000 (up to 128 KiB per single MCP JSON call; REST PUT handles up to 512 KiB)
    mov  x0, x26
    mov  w1, w27
    addr x2, str_jkey_content
    mov  w3, #9
    add  x4, x24, #0x20000
    mov  w5, #0x1f000
    bl   json_extract_str
    cmn  x0, #1
    b.eq 565f
    mov  w3, w0                 // content_len
    str  w3, [sp, #112]
    add  x0, sp, #384
    ldr  w1, [sp, #108]
    add  x2, x24, #0x20000
    bl   staged_put_file
    cmp  w0, #200
    b.eq 547f
    cmp  w0, #201
    b.ne 565f
547:str  x1, [sp, #116]
    add  x0, x24, #0x60000
    addr x1, str_put_ok_p1
    bl   buf_puts
    ldr  w1, [sp, #112]
    bl   buf_put_u64
    addr x1, str_put_ok_p2
    bl   buf_puts
    ldr  x1, [sp, #116]
    bl   buf_put_hex64
    addr x1, str_cat_item_p4
    bl   buf_puts
    b    570f

548:cmp  w15, #9                // baifai_delete_file
    b.ne 550f
    mov  x0, x26
    mov  w1, w27
    addr x2, str_jkey_path
    mov  w3, #6
    add  x4, sp, #384
    mov  w5, #127
    bl   json_extract_str
    cmn  x0, #1
    b.eq 565f
    mov  w1, w0
    add  x0, sp, #384
    bl   staged_delete_file
    cbz  w0, 566f
    add  x0, x24, #0x60000
    addr x1, str_del_ok
    bl   buf_puts
    b    570f

550:cmp  w15, #10               // baifai_configure
    b.ne 552f
    mov  x0, x26
    mov  w1, w27
    bl   apply_config_body
    add  x0, x24, #0x60000
    mov  w1, #0
    bl   format_status_json
    b    570f

552:cmp  w15, #11               // baifai_commit
    b.ne 554f
    bl   storage_commit_staged
    cbz  x0, 567f
    add  x0, x24, #0x60000
    mov  w1, #1
    bl   format_status_json
    b    570f

554:// baifai_rollback (12)
    ldr  x10, [x19, #ST_WS_BASE]
    add  x0, x10, #WS_STAGE_BANK_OFF
    add  x1, x10, #WS_LIVE_BANK_OFF
    bl   bank_copy
    bfi  x21, xzr, #56, #1
    add  x0, x24, #0x60000
    addr x1, str_rollback_ok
    bl   buf_puts
    b    570f

565:mov  w9, #1
    str  w9, [sp, #104]
    add  x0, x24, #0x60000
    addr x1, str_err_bad_put
    bl   buf_puts
    b    570f
566:mov  w9, #1
    str  w9, [sp, #104]
    add  x0, x24, #0x60000
    addr x1, str_err_not_found
    bl   buf_puts
    b    570f
567:mov  w9, #1
    str  w9, [sp, #104]
    add  x0, x24, #0x60000
    addr x1, str_err_commit
    bl   buf_puts

570:// Wrap inner payload [x24+0x60000 .. x0] into MCP content envelope at [sp+96]
    add  x14, x24, #0x60000
    sub  w15, w0, w14           // inner_len
    str  w15, [sp, #108]
    ldr  x0, [sp, #96]
    addr x1, str_mcp_wrap_open  // {"content":[{"type":"text","text":"
    bl   buf_puts
    add  x1, x24, #0x60000
    ldr  w2, [sp, #108]
    bl   buf_put_json_escaped
    ldr  w9, [sp, #104]
    addr x1, str_mcp_wrap_ok    // "}],"isError":false}}
    addr x10, str_mcp_wrap_err  // "}],"isError":true}}
    cmp  w9, #1
    csel x1, x10, x1, eq
    bl   buf_puts
    b    492b

580:addr x1, str_err_mcp_method
    b    490b
582:addr x1, str_err_unauth
    b    490b
584:addr x1, str_err_mcp_bad
    b    490b

90: // Malformed HTTP (400)
    mov  x0, #0
    mov  x1, #0
    mov  x2, #0
    mov  x3, #0
    invoke beacon_dispatch
    mov  x23, x0
    addr x1, str_err_bad_http
    b    490b

99: // x0 = final end pointer in x24 (out_ptr) -> return total bytes = x0 - x24
    sub  x0, x0, x24
    ldr  x28, [sp, #64]
    ldp  x26, x27, [sp, #48]
    ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp, #0]
    add  sp, sp, #512
    ret

// ============================================================================
// Read-Only Protocol & Beacon Constants (.rodata.boot)
// ============================================================================
.section .rodata.boot,"a"
.balign 8

str_imds_put_tok:
    .asciz "PUT /latest/api/token HTTP/1.1\r\nHost: 169.254.169.254\r\nX-aws-ec2-metadata-token-ttl-seconds: 21600\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
str_imds_get_iid:
    .asciz "GET /latest/meta-data/instance-id HTTP/1.1\r\nHost: 169.254.169.254\r\nX-aws-ec2-metadata-token: "
str_imds_get_ud:
    .asciz "GET /latest/user-data HTTP/1.1\r\nHost: 169.254.169.254\r\nX-aws-ec2-metadata-token: "
str_imds_tail:
    .asciz "\r\nConnection: close\r\n\r\n"
str_baifai_tok_key:
    .asciz "BAIFAI_TOKEN="

str_http_200: .asciz "HTTP/1.1 200 OK\r\n"
str_http_201: .asciz "HTTP/1.1 201 Created\r\n"
str_http_202: .asciz "HTTP/1.1 202 Accepted\r\n"
str_http_204: .asciz "HTTP/1.1 204 No Content\r\n"
str_http_301: .asciz "HTTP/1.1 301 Moved Permanently\r\n"
str_http_304: .asciz "HTTP/1.1 304 Not Modified\r\n"
str_http_400: .asciz "HTTP/1.1 400 Bad Request\r\n"
str_http_401: .asciz "HTTP/1.1 401 Unauthorized\r\n"
str_http_404: .asciz "HTTP/1.1 404 Not Found\r\n"
str_http_405: .asciz "HTTP/1.1 405 Method Not Allowed\r\n"
str_http_413: .asciz "HTTP/1.1 413 Content Too Large\r\n"
str_http_507: .asciz "HTTP/1.1 507 Insufficient Storage\r\n"

str_hdr_server:     .asciz "Server: Beacon/2.0 (BAIFAI-OS; ARM64; Bare-Metal)\r\n"
str_hdr_ctype:      .asciz "Content-Type: "
str_hdr_clen_out:   .asciz "Content-Length: "
str_hdr_location:   .asciz "Location: "
str_slash_crlf:     .asciz "/\r\n"
str_hdr_etag_open:  .asciz "ETag: \""
str_quote_crlf:     .asciz "\"\r\n"
str_hdr_www_auth:   .asciz "WWW-Authenticate: Bearer realm=\"baifai-os\"\r\n"
str_hdr_allow:      .asciz "Allow: GET, HEAD, POST, PUT, DELETE, OPTIONS\r\n"
str_hdr_nosniff:    .asciz "X-Content-Type-Options: nosniff\r\n"
str_hdr_referrer:   .asciz "Referrer-Policy: strict-origin-when-cross-origin\r\n"
str_hdr_csp:        .asciz "Content-Security-Policy: default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'\r\n"
str_hdr_cors:       .asciz "Access-Control-Allow-Origin: *\r\nAccess-Control-Allow-Methods: GET, HEAD, POST, PUT, DELETE, OPTIONS\r\nAccess-Control-Allow-Headers: Authorization, Content-Type, If-None-Match, MCP-Protocol-Version\r\n"
str_cc_300:         .asciz "Cache-Control: public, max-age=300\r\n"
str_cc_3600:        .asciz "Cache-Control: public, max-age=3600\r\n"
str_cc_nocache:     .asciz "Cache-Control: no-cache\r\n"
str_cc_immut:       .asciz "Cache-Control: public, max-age=31536000, immutable\r\n"
str_cc_nostore:     .asciz "Cache-Control: no-store, no-transform\r\n"
str_hdr_conn_close: .asciz "Connection: close\r\n\r\n"
str_crlf:           .asciz "\r\n"

str_hdr_clen:       .asciz "\r\ncontent-length:"
str_hdr_inm:        .asciz "\r\nif-none-match:"
str_hdr_auth:       .asciz "\r\nauthorization:"

str_mime_html:      .asciz "text/html; charset=utf-8"
str_mime_css:       .asciz "text/css; charset=utf-8"
str_mime_js:        .asciz "application/javascript; charset=utf-8"
str_mime_json:      .asciz "application/json; charset=utf-8"
str_mime_svg:       .asciz "image/svg+xml"
str_mime_png:       .asciz "image/png"
str_mime_ico:       .asciz "image/x-icon"
str_mime_woff2:     .asciz "font/woff2"
str_mime_txt:       .asciz "text/plain; charset=utf-8"
str_mime_pdf:       .asciz "application/pdf"
str_mime_zip:       .asciz "application/zip"
str_mime_xml:       .asciz "application/xml; charset=utf-8"
str_mime_webp:      .asciz "image/webp"
str_mime_wasm:      .asciz "application/wasm"
str_mime_jpg:       .asciz "image/jpeg"
str_mime_bin:       .asciz "application/octet-stream"

str_path_mcp:        .asciz "/mcp"
str_prefix_admin:    .asciz "/_baifai/"
str_path_well_known: .asciz "/.well-known/baifai.json"
str_path_llms:       .asciz "/llms.txt"
str_path_404:        .asciz "/404.html"
str_index_html:      .asciz "index.html"
str_slash_index:     .asciz "/index.html"

str_sub_health:      .asciz "health"
str_sub_status:      .asciz "status"
str_sub_config:      .asciz "config"
str_sub_commit:      .asciz "commit"
str_sub_rollback:    .asciz "rollback"

str_fallback_404:    .asciz "404 Not Found - Beacon on BAIFAI OS\n"

str_disc_json:
    .asciz "{\"os\":\"BAIFAI-OS\",\"version\":\"2.0\",\"server\":\"Beacon\",\"arch\":\"arm64\",\"c_bytes\":0,\"rust_bytes\":0,\"mcp_endpoint\":\"/mcp\",\"rest_endpoint\":\"/_baifai\",\"auth\":{\"header\":\"Authorization: Bearer <token>\",\"bootstrap\":\"Use BAIFAI_TOKEN from EC2 User-Data or EC2 instance-id on first boot, then optionally rotate via baifai_configure + baifai_commit\"},\"tools\":[\"baifai_status\",\"baifai_list_files\",\"baifai_get_file\",\"baifai_put_file\",\"baifai_delete_file\",\"baifai_configure\",\"baifai_commit\",\"baifai_rollback\"]}\n"

str_disc_llms:
    .asciz "# BAIFAI OS + Beacon Webserver (Bare-Metal ARM64 on AWS)\n\nThis server runs pure BAIFAI OS and the Beacon webserver directly on ARM64 hardware (0 bytes of C, 0 bytes of Rust, no Linux).\n\n## AI Configuration Protocol\n- MCP Streamable HTTP: `POST /mcp` (JSON-RPC 2.0)\n- REST API: `GET /_baifai/health`, `GET /_baifai/status`, `PUT /_baifai/site/<path>`, `DELETE /_baifai/site/<path>`, `POST /_baifai/config`, `POST /_baifai/commit`, `POST /_baifai/rollback`\n- Authentication: `Authorization: Bearer <token>` (initial token is `BAIFAI_TOKEN` from EC2 User-Data, or the EC2 `instance-id` until rotated and committed to NVMe).\n"

str_st_p1:       .asciz "{\"os\":\"BAIFAI-OS\",\"version\":\"2.0\",\"server\":\"Beacon\",\"arch\":\"arm64\",\"boot\":\"uefi-bare-metal\",\"c_bytes\":0,\"rust_bytes\":0,\"gen2_verified\":true,\"instance_id\":\""
str_st_p2:       .asciz "\",\"auth_mode\":"
str_st_p3:       .asciz ",\"nvme_ready\":"
str_st_p4:       .asciz ",\"active_bank\":"
str_st_p5:       .asciz ",\"generation\":"
str_st_p6:       .asciz ",\"files\":"
str_st_p7:       .asciz ",\"staged_dirty\":"
str_st_p8:       .asciz ",\"csp_strict\":"
str_st_p9:       .asciz ",\"cache_mode\":"
str_st_p10:      .asciz ",\"nvme_commits\":"
str_st_p11:      .asciz ",\"http_requests\":"
str_st_cat_open: .asciz ",\"catalog\":["
str_true:        .asciz "true"
str_false:       .asciz "false"
str_cat_item_p1: .asciz "{\"path\":\""
str_cat_item_p2: .asciz "\",\"bytes\":"
str_cat_item_p3: .asciz ",\"etag\":\""
str_cat_item_p4: .asciz "\"}"

str_put_ok_p1:   .asciz "{\"ok\":true,\"staged\":true,\"bytes\":"
str_put_ok_p2:   .asciz ",\"etag\":\""
str_del_ok:      .asciz "{\"ok\":true,\"deleted\":true,\"staged\":true}"
str_rollback_ok: .asciz "{\"ok\":true,\"rolled_back\":true}"

str_err_unauth:     .asciz "{\"error\":\"unauthorized\",\"hint\":\"Supply Authorization: Bearer <BAIFAI_TOKEN or EC2 instance-id>\"}"
str_err_not_found:  .asciz "{\"error\":\"not_found\"}"
str_err_bad_put:    .asciz "{\"error\":\"invalid_path_or_quota\"}"
str_err_commit:     .asciz "{\"error\":\"nvme_commit_failed\"}"
str_err_bad_http:   .asciz "{\"error\":\"bad_http_request\"}"
str_err_mcp_method: .asciz "{\"jsonrpc\":\"2.0\",\"id\":null,\"error\":{\"code\":-32600,\"message\":\"Use POST /mcp for JSON-RPC 2.0\"}}"
str_err_mcp_bad:    .asciz "{\"jsonrpc\":\"2.0\",\"id\":null,\"error\":{\"code\":-32601,\"message\":\"Unknown or malformed MCP request\"}}"

str_jkey_id:      .asciz "\"id\""
str_jkey_method:  .asciz "\"method\""
str_jkey_name:    .asciz "\"name\""
str_jkey_path:    .asciz "\"path\""
str_jkey_content: .asciz "\"content\""
str_jkey_csp:     .asciz "\"csp_strict\""
str_jkey_cache:   .asciz "\"cache_mode\""
str_jkey_rot:     .asciz "\"rotate_token\""

str_rpc_init:     .asciz "initialize"
str_rpc_inited:   .asciz "notifications/initialized"
str_rpc_ping:     .asciz "ping"
str_rpc_tlist:    .asciz "tools/list"
str_rpc_tcall:    .asciz "tools/call"

str_tool_status:   .asciz "baifai_status"
str_tool_list:     .asciz "baifai_list_files"
str_tool_get:      .asciz "baifai_get_file"
str_tool_put:      .asciz "baifai_put_file"
str_tool_del:      .asciz "baifai_delete_file"
str_tool_cfg:      .asciz "baifai_configure"
str_tool_commit:   .asciz "baifai_commit"
str_tool_rollback: .asciz "baifai_rollback"

str_rpc_open:    .asciz "{\"jsonrpc\":\"2.0\",\"id\":"
str_rpc_res_key: .asciz ",\"result\":"
str_empty_obj:   .asciz "{}}"

str_mcp_init_res:
    .asciz "{\"protocolVersion\":\"2024-11-05\",\"capabilities\":{\"tools\":{}},\"serverInfo\":{\"name\":\"baifai-os-beacon\",\"version\":\"2.0.0\"},\"instructions\":\"Pure BAIFAI OS + Beacon server. Stage website files with baifai_put_file, adjust headers/tokens with baifai_configure, and persist atomically to NVMe with baifai_commit.\"}"

str_mcp_tools_res:
    .asciz "{\"tools\":[{\"name\":\"baifai_status\",\"description\":\"Inspect BAIFAI OS kernel health, generation, NVMe state, and Beacon settings\",\"inputSchema\":{\"type\":\"object\",\"properties\":{}}},{\"name\":\"baifai_list_files\",\"description\":\"List all website assets currently published on Beacon\",\"inputSchema\":{\"type\":\"object\",\"properties\":{}}},{\"name\":\"baifai_get_file\",\"description\":\"Read a staged website file by path\",\"inputSchema\":{\"type\":\"object\",\"properties\":{\"path\":{\"type\":\"string\"}},\"required\":[\"path\"]}},{\"name\":\"baifai_put_file\",\"description\":\"Create or update a website file in the staging bank (call baifai_commit to publish & persist to NVMe)\",\"inputSchema\":{\"type\":\"object\",\"properties\":{\"path\":{\"type\":\"string\"},\"content\":{\"type\":\"string\"}},\"required\":[\"path\",\"content\"]}},{\"name\":\"baifai_delete_file\",\"description\":\"Delete a website file from the staging bank\",\"inputSchema\":{\"type\":\"object\",\"properties\":{\"path\":{\"type\":\"string\"}},\"required\":[\"path\"]}},{\"name\":\"baifai_configure\",\"description\":\"Configure Beacon CSP (csp_strict: bool), Cache-Control (cache_mode: 0..3), or rotate bearer token (rotate_token: string)\",\"inputSchema\":{\"type\":\"object\",\"properties\":{\"csp_strict\":{\"type\":\"boolean\"},\"cache_mode\":{\"type\":\"integer\"},\"rotate_token\":{\"type\":\"string\"}}}},{\"name\":\"baifai_commit\",\"description\":\"Atomically validate, write to two-bank checksummed NVMe storage, verify readback, and publish staged website live\",\"inputSchema\":{\"type\":\"object\",\"properties\":{}}},{\"name\":\"baifai_rollback\",\"description\":\"Discard uncommitted staged edits and restore from live committed bank\",\"inputSchema\":{\"type\":\"object\",\"properties\":{}}}]}"

str_mcp_wrap_open: .asciz "{\"content\":[{\"type\":\"text\",\"text\":\""
str_mcp_wrap_ok:   .asciz "\"}],\"isError\":false}}"
str_mcp_wrap_err:  .asciz "\"}],\"isError\":true}}"

.section .text.boot,"ax"

