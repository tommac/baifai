// ============================================================================
// Pure AArch64 Bare-Metal Polling NVMe Driver + BAIFAI Two-Bank Recovery
// Zero interrupts, zero C, zero Rust. Every transfer uses a single 4 KiB-aligned
// physical bounce page (PRP1 = page_phys, PRP2 = 0).
// ============================================================================

// Delay ~microseconds using ARMv8 generic timer (w0 = microseconds)
delay_us:
    ldr  x9, [x19, #ST_TIMER_HZ]
    cbz  x9, 2f
    mul  x9, x9, x0
    mov  x10, #1000
    udiv x9, x9, x10
    udiv x9, x9, x10
    cbnz x9, 1f
    mov  x9, #1
1:  mrs  x10, cntpct_el0
    add  x9, x10, x9
3:  mrs  x10, cntpct_el0
    cmp  x10, x9
    b.lo 3b
2:  ret

// Submit one 64-byte NVMe Admin SQE at NVME_ASQ and poll NVME_ACQ completion.
// Input: x0 = pointer to prepared 64-byte SQE in scratch or directly in current ASQ slot
// Output: x0 = 0 on success, -1 on error/timeout
nvme_admin_submit:
    stp  x29, x30, [sp, #-32]!
    stp  x22, x23, [sp, #16]
    ldr  x22, [x19, #ST_NVME_REGS]
    ldr  x23, [x19, #ST_WS_BASE]
    add  x23, x23, #WS_NVME_OFF

    // Increment command ID and stamp into SQE word 0 upper 16 bits
    ldr  w9, [x19, #ST_NVME_CID]
    add  w9, w9, #1
    and  w9, w9, #0x7fff
    str  w9, [x19, #ST_NVME_CID]
    ldrh w10, [x0]
    orr  w10, w10, w9, lsl #16
    str  w10, [x0]

    // Copy 64B SQE into ASQ[tail]
    ldr  w11, [x19, #ST_NVME_ASQ_TAIL]
    add  x12, x23, #NVME_ASQ_OFF
    add  x12, x12, x11, lsl #6
    ldp  x13, x14, [x0, #0]
    stp  x13, x14, [x12, #0]
    ldp  x13, x14, [x0, #16]
    stp  x13, x14, [x12, #16]
    ldp  x13, x14, [x0, #32]
    stp  x13, x14, [x12, #32]
    ldp  x13, x14, [x0, #48]
    stp  x13, x14, [x12, #48]
    dsb  sy

    // Advance ASQ tail modulo 16 and ring SQ0 Tail Doorbell (BAR0 + 0x1000)
    add  w11, w11, #1
    and  w11, w11, #15
    str  w11, [x19, #ST_NVME_ASQ_TAIL]
    str  w11, [x22, #0x1000]
    dsb  sy

    // Poll ACQ[head] phase bit (bit 0 of status u16 at offset +14)
    ldr  w11, [x19, #ST_NVME_ACQ_HEAD]
    ldr  w12, [x19, #ST_NVME_ACQ_PHASE]
    add  x13, x23, #NVME_ACQ_OFF
    add  x13, x13, x11, lsl #4
    mov  w14, #2000             // 2000 * 500 us = 1.0 s timeout
1:  dsb  sy
    ldrh w15, [x13, #14]
    and  w16, w15, #1
    cmp  w16, w12
    b.eq 2f
    sub  sp, sp, #32
    stp  x11, x12, [sp]
    stp  x13, x14, [sp, #16]
    mov  w0, #500
    bl   delay_us
    ldp  x11, x12, [sp]
    ldp  x13, x14, [sp, #16]
    add  sp, sp, #32
    subs w14, w14, #1
    b.ne 1b
    mov  x0, #-1
    b    9f

2:  // Advance ACQ head modulo 16, flip phase on wrap, ring CQ0 Head Doorbell
    add  w11, w11, #1
    and  w11, w11, #15
    str  w11, [x19, #ST_NVME_ACQ_HEAD]
    cbnz w11, 3f
    eor  w12, w12, #1
    str  w12, [x19, #ST_NVME_ACQ_PHASE]
3:  ldr  w16, [x19, #ST_NVME_DSTRD]
    mov  x17, #0x1000
    add  x17, x17, x16          // CQ0 Head DB = 0x1000 + 1*stride
    str  w11, [x22, x17]
    dsb  sy
    // Check status bits [15:1] == 0
    lsr  w15, w15, #1
    cbnz w15, 8f
    mov  x0, #0
    b    9f
8:  mov  x0, #-1
9:  ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #32
    ret

// Read or write one 4 KiB chunk (8 * 512B sectors, or 1 * 4096B sector) via NVMe IO Queue 1.
// Input: w0 = opcode (0x02 = Read, 0x01 = Write), x1 = 512B LBA, x2 = 4 KiB buffer address
// Output: x0 = 0 on success, -1 on failure
nvme_io_4k:
    stp  x29, x30, [sp, #-112]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    mov  w24, w0                // opcode
    mov  x25, x2                // caller buffer

    ldr  w9, [x19, #ST_NVME_READY]
    cbz  w9, 8f
    ldr  x22, [x19, #ST_NVME_REGS]
    ldr  x23, [x19, #ST_WS_BASE]
    add  x23, x23, #WS_NVME_OFF
    add  x10, x23, #NVME_DMA_OFF

    // If Write (0x01), copy 4 KiB from caller x25 into aligned PRP1 bounce page x10
    cmp  w24, #1
    b.ne 1f
    mov  x11, #0
0:  ldr  x12, [x25, x11]
    str  x12, [x10, x11]
    add  x11, x11, #8
    cmp  x11, #4096
    b.lo 0b
1:
    // Convert 512B LBA to device LBA based on ST_NVME_LBA_SHIFT (9 or 12)
    ldr  w11, [x19, #ST_NVME_LBA_SHIFT]
    mov  w12, #7                // default 8 sectors - 1 (512B LBA)
    cmp  w11, #12
    b.ne 2f
    lsr  x1, x1, #3             // 4 KiB native block LBA
    mov  w12, #0                // 1 block - 1
2:
    // Build 64B SQE on stack [sp + 48 .. sp + 112]
    add  x13, sp, #48
    stp  xzr, xzr, [x13, #0]
    stp  xzr, xzr, [x13, #16]
    stp  xzr, xzr, [x13, #32]
    stp  xzr, xzr, [x13, #48]

    ldr  w9, [x19, #ST_NVME_CID]
    add  w9, w9, #1
    and  w9, w9, #0x7fff
    str  w9, [x19, #ST_NVME_CID]
    orr  w14, w24, w9, lsl #16
    str  w14, [x13, #0]         // CDW0: opcode | (cid << 16)
    mov  w14, #1
    str  w14, [x13, #4]         // NSID = 1
    str  x10, [x13, #24]        // PRP1 = 4 KiB aligned bounce page (PRP2 = 0)
    str  w1, [x13, #40]         // CDW10 = SLBA low 32
    lsr  x14, x1, #32
    str  w14, [x13, #44]        // CDW11 = SLBA high 32
    str  w12, [x13, #48]        // CDW12 = NLB (0-based)

    // Write SQE to IOSQ[tail]
    ldr  w11, [x19, #ST_NVME_SQ_TAIL]
    add  x14, x23, #NVME_IOSQ_OFF
    add  x14, x14, x11, lsl #6
    ldp  x15, x16, [x13, #0]
    stp  x15, x16, [x14, #0]
    ldp  x15, x16, [x13, #16]
    stp  x15, x16, [x14, #16]
    ldp  x15, x16, [x13, #32]
    stp  x15, x16, [x14, #32]
    ldp  x15, x16, [x13, #48]
    stp  x15, x16, [x14, #48]
    dsb  sy

    // Ring SQ1 Tail Doorbell = BAR0 + 0x1000 + 2 * stride
    add  w11, w11, #1
    and  w11, w11, #15
    str  w11, [x19, #ST_NVME_SQ_TAIL]
    ldr  w15, [x19, #ST_NVME_DSTRD]
    mov  x16, #0x1000
    add  x16, x16, x15, lsl #1
    str  w11, [x22, x16]
    dsb  sy

    // Poll IOCQ[head]
    ldr  w11, [x19, #ST_NVME_CQ_HEAD]
    ldr  w12, [x19, #ST_NVME_CQ_PHASE]
    add  x14, x23, #NVME_IOCQ_OFF
    add  x14, x14, x11, lsl #4
    mov  w15, #2000
3:  dsb  sy
    ldrh w16, [x14, #14]
    and  w17, w16, #1
    cmp  w17, w12
    b.eq 4f
    sub  sp, sp, #32
    stp  x11, x12, [sp]
    stp  x14, x15, [sp, #16]
    mov  w0, #500
    bl   delay_us
    ldp  x11, x12, [sp]
    ldp  x14, x15, [sp, #16]
    add  sp, sp, #32
    subs w15, w15, #1
    b.ne 3b
    b    8f

4:  add  w11, w11, #1
    and  w11, w11, #15
    str  w11, [x19, #ST_NVME_CQ_HEAD]
    cbnz w11, 5f
    eor  w12, w12, #1
    str  w12, [x19, #ST_NVME_CQ_PHASE]
5:  // Ring CQ1 Head Doorbell = BAR0 + 0x1000 + 3 * stride
    ldr  w15, [x19, #ST_NVME_DSTRD]
    add  w17, w15, w15, lsl #1
    mov  x9, #0x1000
    add  x9, x9, x17
    str  w11, [x22, x9]
    dsb  sy
    lsr  w16, w16, #1
    cbnz w16, 8f

    // If Read (0x02), copy 4 KiB from PRP1 bounce page into caller x25
    cmp  w24, #2
    b.ne 7f
    add  x10, x23, #NVME_DMA_OFF
    mov  x11, #0
6:  ldr  x12, [x10, x11]
    str  x12, [x25, x11]
    add  x11, x11, #8
    cmp  x11, #4096
    b.lo 6b
7:  mov  x0, #0
    b    9f
8:  mov  x0, #-1
9:  ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #112
    ret

// Initialize bare-metal NVMe controller after UEFI ExitBootServices
nvme_init:
    stp  x29, x30, [sp, #-96]!
    stp  x22, x23, [sp, #16]
    ldr  x22, [x19, #ST_NVME_REGS]
    cbz  x22, 8f

    // Read CAP (64-bit at 0x00) -> doorbell stride = 4 << ((CAP >> 32) & 0xf)
    ldr  x9, [x22, #0x00]
    ubfx x10, x9, #32, #4
    mov  w11, #4
    lsl  w11, w11, w10
    str  w11, [x19, #ST_NVME_DSTRD]
    mov  w11, #9
    str  w11, [x19, #ST_NVME_LBA_SHIFT]

    // Disable controller (CC.EN = 0 at 0x14), wait CSTS.RDY == 0 (0x1C)
    ldr  w9, [x22, #0x14]
    bic  w9, w9, #1
    str  w9, [x22, #0x14]
    dsb  sy
    mov  w23, #2000
1:  ldr  w9, [x22, #0x1c]
    tbz  w9, #0, 2f
    mov  w0, #500
    bl   delay_us
    subs w23, w23, #1
    b.ne 1b
    b    8f

2:  // Zero NVMe queue memory (20 KiB)
    ldr  x10, [x19, #ST_WS_BASE]
    add  x10, x10, #WS_NVME_OFF
    mov  x11, #0
3:  str  xzr, [x10, x11]
    add  x11, x11, #8
    cmp  x11, #0x5000
    b.lo 3b

    mov  w9, #1
    str  w9, [x19, #ST_NVME_ACQ_PHASE]
    str  w9, [x19, #ST_NVME_CQ_PHASE]
    str  wzr, [x19, #ST_NVME_ASQ_TAIL]
    str  wzr, [x19, #ST_NVME_ACQ_HEAD]
    str  wzr, [x19, #ST_NVME_SQ_TAIL]
    str  wzr, [x19, #ST_NVME_CQ_HEAD]

    // Program AQA (16 entries each: 0x000f000f), ASQ (0x28), ACQ (0x30)
    mov  w9, #0x000f
    orr  w9, w9, w9, lsl #16
    str  w9, [x22, #0x24]
    add  x11, x10, #NVME_ASQ_OFF
    str  x11, [x22, #0x28]
    add  x11, x10, #NVME_ACQ_OFF
    str  x11, [x22, #0x30]
    dsb  sy

    // Enable controller: CC = (4 << 20) | (6 << 16) | 1 = 0x00460001
    movz w9, #0x0001
    movk w9, #0x0046, lsl #16
    str  w9, [x22, #0x14]
    dsb  sy
    mov  w23, #2000
4:  ldr  w9, [x22, #0x1c]
    tbnz w9, #1, 8f             // CSTS.CFS fatal error
    tbnz w9, #0, 5f             // CSTS.RDY == 1
    mov  w0, #500
    bl   delay_us
    subs w23, w23, #1
    b.ne 4b
    b    8f

5:  // Admin Identify Namespace 1 (opcode 0x06, NSID=1, CNS=0) to detect LBA shift
    add  x12, sp, #32
    stp  xzr, xzr, [x12, #0]
    stp  xzr, xzr, [x12, #16]
    stp  xzr, xzr, [x12, #32]
    stp  xzr, xzr, [x12, #48]
    mov  w9, #0x06
    str  w9, [x12, #0]
    mov  w9, #1
    str  w9, [x12, #4]          // NSID = 1
    ldr  x10, [x19, #ST_WS_BASE]
    add  x10, x10, #WS_NVME_OFF
    add  x11, x10, #NVME_DMA_OFF
    str  x11, [x12, #24]        // PRP1 = DMA bounce page
    mov  x0, x12
    bl   nvme_admin_submit
    cbnz x0, 6f
    ldr  x10, [x19, #ST_WS_BASE]
    add  x10, x10, #WS_NVME_OFF
    add  x11, x10, #NVME_DMA_OFF
    ldrb w9, [x11, #26]         // FLBAS
    and  w9, w9, #15
    add  x11, x11, #128         // LBAF0..15 table (4 bytes each)
    ldr  w10, [x11, x9, lsl #2]
    ubfx w10, w10, #16, #8      // LBADS (9 = 512B, 12 = 4096B)
    cmp  w10, #9
    b.eq 51f
    cmp  w10, #12
    b.ne 6f
51: str  w10, [x19, #ST_NVME_LBA_SHIFT]

6:  // Admin Create I/O Completion Queue (opcode 0x05, QID=1, QSIZE=15, PC=1)
    add  x12, sp, #32
    stp  xzr, xzr, [x12, #0]
    stp  xzr, xzr, [x12, #16]
    stp  xzr, xzr, [x12, #32]
    stp  xzr, xzr, [x12, #48]
    mov  w9, #0x05
    str  w9, [x12, #0]
    ldr  x10, [x19, #ST_WS_BASE]
    add  x10, x10, #WS_NVME_OFF
    add  x11, x10, #NVME_IOCQ_OFF
    str  x11, [x12, #24]        // PRP1 = IOCQ
    movz w9, #0x0001
    movk w9, #0x000f, lsl #16   // CDW10 = (QSIZE=15 << 16) | QID=1
    str  w9, [x12, #40]
    mov  w9, #1                 // CDW11 = PC (physically contiguous, polling/IEN=0)
    str  w9, [x12, #44]
    mov  x0, x12
    bl   nvme_admin_submit
    cbnz x0, 8f

    // Admin Create I/O Submission Queue (opcode 0x01, QID=1, QSIZE=15, CQID=1, PC=1)
    add  x12, sp, #32
    stp  xzr, xzr, [x12, #0]
    stp  xzr, xzr, [x12, #16]
    stp  xzr, xzr, [x12, #32]
    stp  xzr, xzr, [x12, #48]
    mov  w9, #0x01
    str  w9, [x12, #0]
    ldr  x10, [x19, #ST_WS_BASE]
    add  x10, x10, #WS_NVME_OFF
    add  x11, x10, #NVME_IOSQ_OFF
    str  x11, [x12, #24]        // PRP1 = IOSQ
    movz w9, #0x0001
    movk w9, #0x000f, lsl #16   // CDW10 = (15 << 16) | 1
    str  w9, [x12, #40]
    movz w9, #0x0001
    movk w9, #0x0001, lsl #16   // CDW11 = (CQID=1 << 16) | PC=1
    str  w9, [x12, #44]
    mov  x0, x12
    bl   nvme_admin_submit
    cbnz x0, 8f

    mov  w9, #1
    str  w9, [x19, #ST_NVME_READY]
    mov  x0, #1
    b    9f
8:  str  wzr, [x19, #ST_NVME_READY]
    mov  x0, #0
9:  ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #96
    ret

// Compute 64-bit BAIFAI fnv_step digest over a bank's directory + payload bytes.
// Input: x0 = bank base pointer
// Output: x0 = computed fnv64_words digest, x1 = 1 if magic & bounds & digest match else 0
bank_verify_digest:
    stp  x29, x30, [sp, #-48]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    mov  x22, x0

    // Check "BAIFAIOS" magic = 0x534f494146494142
    ldr  x9, [x22, #0x00]
    movz x10, #0x4142
    movk x10, #0x4649, lsl #16
    movk x10, #0x4941, lsl #32
    movk x10, #0x534f, lsl #48
    cmp  x9, x10
    b.ne 8f

    ldr  x9, [x22, #0x08]       // meta_word
    ubfx x23, x9, #24, #24      // total_bytes (512B aligned)
    cmp  x23, #0x1C0000
    b.hi 8f
    tst  x23, #7
    b.ne 8f
    add  x23, x23, #0x3000      // 12,288B directory + payload bytes
    add  x24, x22, #0x0080      // start of directory

    // FNV_OFFSET = 0xcbf29ce484222325
    movz x25, #0x2325
    movk x25, #0x8422, lsl #16
    movk x25, #0x9ce4, lsl #32
    movk x25, #0xcbf2, lsl #48

1:  cbz  x23, 2f
    ldr  x1, [x24], #8
    mov  x0, x25
    invoke fnv_step
    mov  x25, x0
    sub  x23, x23, #8
    b    1b

2:  ldr  x9, [x22, #0x10]       // stored payload_fnv
    mov  x0, x25
    cmp  x25, x9
    cset x1, eq
    b    9f
8:  mov  x0, #0
    mov  x1, #0
9:  ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

// Read an NVMe bank into memory buffer (first 4 KiB to inspect total_bytes, then remaining pages).
// Input: x0 = start 512B LBA, x1 = destination 2 MiB bank buffer
// Output: x0 = meta_word, x1 = csum_ok (0/1)
nvme_read_bank:
    stp  x29, x30, [sp, #-64]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    str  x26, [sp, #48]
    mov  x22, x0                // start LBA
    mov  x23, x1                // dest buffer

    mov  w0, #2                 // NVMe Read
    mov  x1, x22
    mov  x2, x23
    bl   nvme_io_4k
    cbnz x0, 8f

    // Inspect magic before reading further pages
    ldr  x9, [x23, #0x00]
    movz x10, #0x4142
    movk x10, #0x4649, lsl #16
    movk x10, #0x4941, lsl #32
    movk x10, #0x534f, lsl #48
    cmp  x9, x10
    b.ne 8f

    ldr  x24, [x23, #0x08]      // meta_word
    ubfx x25, x24, #24, #24     // payload bytes
    cmp  x25, #0x1C0000
    b.hi 8f
    add  x25, x25, #0x3000
    add  x25, x25, #0x80        // header + dir + payload
    add  x25, x25, #4095
    bic  x25, x25, #4095        // total bytes rounded to 4 KiB
    mov  x26, #4096

1:  cmp  x26, x25
    b.hs 2f
    mov  w0, #2
    lsr  x9, x26, #9            // byte_off / 512
    add  x1, x22, x9
    add  x2, x23, x26
    bl   nvme_io_4k
    cbnz x0, 8f
    add  x26, x26, #4096
    b    1b

2:  mov  x0, x23
    bl   bank_verify_digest
    mov  x9, x1                 // csum_ok
    mov  x0, x24                // meta_word
    mov  x1, x9
    b    9f
8:  mov  x0, #0
    mov  x1, #0
9:  ldr  x26, [sp, #48]
    ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #64
    ret

// Copy bank buffer (header + dir + aligned payload): x0 = dst, x1 = src
bank_copy:
    ldr  x9, [x1, #0x08]
    ubfx x10, x9, #24, #24
    cmp  x10, #0x1C0000
    b.ls 1f
    mov  x10, #0x10000
1:  add  x10, x10, #0x3000
    add  x10, x10, #0x80
    add  x10, x10, #4095
    bic  x10, x10, #4095
    mov  x11, #0
2:  ldr  x12, [x1, x11]
    str  x12, [x0, x11]
    add  x11, x11, #8
    cmp  x11, x10
    b.lo 2b
    ret

// Boot-time catalog initialization & verified BAIFAI two-bank NVMe recovery
storage_boot_recover:
    stp  x29, x30, [sp, #-64]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]

    // 1. Always install embedded default Beacon catalog into Live & Staged first
    ldr  x22, [x19, #ST_WS_BASE]
    add  x0, x22, #WS_LIVE_BANK_OFF
    addr x1, default_bank_begin
    bl   bank_copy
    add  x0, x22, #WS_STAGE_BANK_OFF
    add  x1, x22, #WS_LIVE_BANK_OFF
    bl   bank_copy
    str  wzr, [x19, #ST_NVME_ACTIVE_BK]

    ldr  w9, [x19, #ST_NVME_READY]
    cbz  w9, 9f

    // 2. Read Bank A into Scratch Bank and Bank B into Staged Bank temporarily
    mov  x0, #NVME_BANK_A_LBA
    add  x1, x22, #WS_SCRATCH_BANK
    bl   nvme_read_bank
    mov  x23, x0                // meta_a
    mov  x24, x1                // csum_ok_a

    mov  x0, #NVME_BANK_B_LBA
    add  x1, x22, #WS_STAGE_BANK_OFF
    bl   nvme_read_bank
    mov  x2, x0                 // meta_b
    mov  x3, x1                 // csum_ok_b
    mov  x0, x23
    mov  x1, x24
    invoke nvme_recover
    // x0 = 0 (clean -> keep default), 1 (Bank A), 2 (Bank B)
    str  w0, [x19, #ST_NVME_ACTIVE_BK]
    cbz  x0, 7f

    cmp  x0, #1
    b.ne 3f
    // Winner = Bank A (currently in WS_SCRATCH_BANK)
    add  x0, x22, #WS_LIVE_BANK_OFF
    add  x1, x22, #WS_SCRATCH_BANK
    bl   bank_copy
    b    4f
3:  // Winner = Bank B (currently in WS_STAGE_BANK_OFF)
    add  x0, x22, #WS_LIVE_BANK_OFF
    add  x1, x22, #WS_STAGE_BANK_OFF
    bl   bank_copy

4:  // Sync Staged Bank = Live Bank and restore BAIFAI OS state fields from meta_word
    add  x0, x22, #WS_STAGE_BANK_OFF
    add  x1, x22, #WS_LIVE_BANK_OFF
    bl   bank_copy

    add  x23, x22, #WS_LIVE_BANK_OFF
    ldr  x9, [x23, #0x08]       // meta_word
    ubfx x10, x9, #0, #15       // gen15
    bfi  x21, x10, #32, #16     // active_gen
    ubfx x10, x9, #16, #8       // file_count
    bfi  x21, x10, #48, #8
    ubfx x10, x9, #48, #1       // csp_strict
    bfi  x21, x10, #57, #1
    ubfx x10, x9, #49, #2       // cache_mode
    bfi  x21, x10, #58, #2
    ubfx x10, x9, #51, #1       // auth_rotated
    // Restore cached instance_id if recorded in superblock (+0x28 len, +0x30..0x58 str)
    ldr  w14, [x23, #0x28]
    cbz  w14, 5f
    cmp  w14, #38
    b.hi 5f
    str  w14, [x19, #ST_IID_LEN]
    add  x15, x19, #ST_IID_STR
    ldp  x11, x12, [x23, #0x30]
    stp  x11, x12, [x15, #0]
    ldp  x11, x12, [x23, #0x40]
    stp  x11, x12, [x15, #16]
    ldr  x11, [x23, #0x50]
    str  x11, [x15, #32]
5:  ldr  x11, [x23, #0x18]
    ldr  x12, [x23, #0x20]
    orr  x14, x11, x12
    cbz  x14, 9f
    str  x11, [x19, #ST_TOK_LO]
    str  x12, [x19, #ST_TOK_HI]
    mov  w13, #1
    str  w13, [x19, #ST_AUTH_READY]
    mov  x13, #1
    mov  x14, #3
    cmp  x10, #1
    csel x13, x14, x13, eq
    bfi  x21, x13, #28, #4      // auth_mode = 3 if rotated else 1 (IMDS_IID)
    b    9f

7:  // Restore Staged Bank from Live Bank (default catalog)
    add  x0, x22, #WS_STAGE_BANK_OFF
    add  x1, x22, #WS_LIVE_BANK_OFF
    bl   bank_copy

9:  ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #64
    ret

// Atomically commit Staged Bank to inactive NVMe bank with two-phase valid=0 -> verify -> valid=1,
// then activate in Live Bank!
// Output: x0 = 1 on committed, 0 on failure
storage_commit_staged:
    stp  x29, x30, [sp, #-80]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    stp  x26, x27, [sp, #48]
    str  x28, [sp, #64]

    ldr  x22, [x19, #ST_WS_BASE]
    add  x23, x22, #WS_STAGE_BANK_OFF

    // Count active files & max payload extent in Staged Bank
    mov  x24, #0                // active file count
    mov  x25, #0                // max payload end
    mov  x9, #0
1:  mov  x10, #192
    mul  x11, x9, x10
    add  x11, x11, #0x0080
    add  x11, x23, x11
    ldr  w12, [x11, #0]
    cbz  w12, 2f
    add  x24, x24, #1
    ldr  w13, [x11, #8]         // data_offset
    ldr  w14, [x11, #12]        // data_len
    add  x13, x13, x14
    cmp  x13, x25
    csel x25, x13, x25, hi
2:  add  x9, x9, #1
    cmp  x9, #64
    b.lo 1b

    // Align payload bytes to 512 bytes and zero padding bytes cleanly
    add  x25, x25, #511
    bic  x25, x25, #511

    // Compute next generation via BAIFAI bf_nvme_next_gen
    ubfx x0, x21, #32, #15
    invoke nvme_next_gen
    mov  x26, x0                // next_gen

    // Build cfg_flags: bit0=valid(0 first!), bit1=csp_strict, bit2..3=cache_mode, bit4=auth_rotated
    ubfx x9, x21, #57, #1       // csp
    ubfx x10, x21, #58, #2      // cache
    ubfx x11, x21, #28, #4      // auth_mode
    cmp  x11, #3
    cset x11, eq
    lsl  x9, x9, #1
    orr  x9, x9, x10, lsl #2
    orr  x27, x9, x11, lsl #4   // flags with valid=0

    // Store magic, rotated token hashes, staging meta (valid=0), then compute FNV digest
    movz x10, #0x4142
    movk x10, #0x4649, lsl #16
    movk x10, #0x4941, lsl #32
    movk x10, #0x534f, lsl #48
    str  x10, [x23, #0x00]
    ldr  x10, [x19, #ST_TOK_LO]
    ldr  x11, [x19, #ST_TOK_HI]
    str  x10, [x23, #0x18]
    str  x11, [x23, #0x20]
    ldr  w10, [x19, #ST_IID_LEN]
    str  w10, [x23, #0x28]
    add  x12, x19, #ST_IID_STR
    ldp  x10, x11, [x12, #0]
    stp  x10, x11, [x23, #0x30]
    ldp  x10, x11, [x12, #16]
    stp  x10, x11, [x23, #0x40]
    ldr  x10, [x12, #32]
    str  x10, [x23, #0x50]

    mov  x0, x26
    mov  x1, x24
    mov  x2, x25
    mov  x3, x27                // valid = 0
    invoke nvme_meta_pack
    str  x0, [x23, #0x08]

    mov  x0, x23
    bl   bank_verify_digest
    str  x0, [x23, #0x10]       // store computed payload_fnv

    // If NVMe is present, perform two-phase durable write + readback verification
    ldr  w9, [x19, #ST_NVME_READY]
    cbz  w9, 6f

    ldr  w0, [x19, #ST_NVME_ACTIVE_BK]
    invoke nvme_target_bank
    mov  x28, x0                // target bank (1 or 2)
    mov  x9, #NVME_BANK_A_LBA
    mov  x10, #NVME_BANK_B_LBA
    cmp  x28, #1
    csel x9, x9, x10, eq        // x9 = target start LBA

    // Phase 1: Write all 4 KiB pages with valid=0 in page 0
    add  x10, x25, #0x3000
    add  x10, x10, #0x80
    add  x10, x10, #4095
    bic  x10, x10, #4095        // total bytes to write
    mov  x11, #0
3:  cmp  x11, x10
    b.hs 4f
    sub  sp, sp, #32
    stp  x9, x10, [sp]
    str  x11, [sp, #16]
    mov  w0, #1                 // NVMe Write
    lsr  x12, x11, #9
    add  x1, x9, x12
    add  x2, x23, x11
    bl   nvme_io_4k
    ldp  x9, x10, [sp]
    ldr  x11, [sp, #16]
    add  sp, sp, #32
    cbnz x0, 8f
    add  x11, x11, #4096
    b    3b

4:  // Phase 2: Pack final meta_word with valid=1 and write superblock page 0
    sub  sp, sp, #16
    str  x9, [sp]
    mov  x0, x26
    mov  x1, x24
    mov  x2, x25
    orr  x3, x27, #1            // valid = 1
    invoke nvme_meta_pack
    str  x0, [x23, #0x08]
    ldr  x9, [sp]
    add  sp, sp, #16

    sub  sp, sp, #16
    str  x9, [sp]
    mov  w0, #1
    mov  x1, x9
    mov  x2, x23
    bl   nvme_io_4k
    ldr  x9, [sp]
    add  sp, sp, #16
    cbnz x0, 8f

    // Phase 3: Full NVMe readback into Scratch Bank & BAIFAI digest verification!
    mov  x0, x9
    add  x1, x22, #WS_SCRATCH_BANK
    bl   nvme_read_bank
    cbz  x1, 8f                 // csum_ok must be 1
    ldr  x10, [x23, #0x08]
    cmp  x0, x10
    b.ne 8f

    str  w28, [x19, #ST_NVME_ACTIVE_BK]
    b    7f

6:  // Memory-only commit (when running without NVMe block device)
    mov  x0, x26
    mov  x1, x24
    mov  x2, x25
    orr  x3, x27, #1
    invoke nvme_meta_pack
    str  x0, [x23, #0x08]

7:  // Copy committed Staged Bank -> Live Bank and update BAIFAI OS state via bf_site_commit_decide
    add  x0, x22, #WS_LIVE_BANK_OFF
    mov  x1, x23
    bl   bank_copy

    mov  x0, x21
    mov  x1, #3                 // write_ok=1, verify_ok=1
    mov  x2, x24                // file_count
    invoke site_commit_decide
    mov  x21, x0
    ldr  w9, [x19, #ST_NVME_COMMITS]
    add  w9, w9, #1
    str  w9, [x19, #ST_NVME_COMMITS]
    mov  x0, #1
    b    9f

8:  mov  x0, x21
    mov  x1, #0
    mov  x2, x24
    invoke site_commit_decide
    mov  x21, x0
    mov  x0, #0

9:  ldr  x28, [sp, #64]
    ldp  x26, x27, [sp, #48]
    ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #80
    ret
