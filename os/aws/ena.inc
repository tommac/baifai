// ============================================================================
// Pure AArch64 Bare-Metal Polling AWS Nitro ENA Driver (0x1d0f : 0xec20 / 0xec21)
// Supports MMIO readless + direct BAR0, Host Memory SQ + BAR2 LLQ TX, zero C/Rust.
// ============================================================================

// Read 32-bit ENA BAR0 register at offset w0 -> returns w0
ena_read32:
    stp  x29, x30, [sp, #-32]!
    str  x22, [sp, #16]
    ldr  x22, [x19, #ST_ENA_REGS]
    ldr  w9, [x19, #ST_ENA_READLESS]
    cbz  w9, 5f

    // MMIO Readless protocol via ENA_REGS_MMIO_REG_READ_OFF (0x5c)
    ldr  x10, [x19, #ST_WS_BASE]
    add  x10, x10, #WS_ENA_OFF
    mov  x12, #ENA_MMIO_RESP
    add  x10, x10, x12
    ldr  w11, [x19, #ST_ENA_MMIO_SEQ]
    add  w11, w11, #1
    and  w11, w11, #0xffff
    cbnz w11, 1f
    mov  w11, #1
1:  str  w11, [x19, #ST_ENA_MMIO_SEQ]
    mov  w13, #0x5a5a
    eor  w12, w11, w13
    strh w12, [x10, #0]         // poison req_id before issuing read
    dsb  sy
    orr  w12, w11, w0, lsl #16
    str  w12, [x22, #0x5c]
    dsb  sy

    mov  w13, #2000
2:  dsb  sy
    ldrh w14, [x10, #0]
    cmp  w14, w11
    b.eq 3f
    sub  sp, sp, #32
    stp  x0, x10, [sp]
    stp  x11, x13, [sp, #16]
    mov  w0, #5
    bl   delay_us
    ldp  x0, x10, [sp]
    ldp  x11, x13, [sp, #16]
    add  sp, sp, #32
    subs w13, w13, #1
    b.ne 2b
    // Fallback to direct MMIO read if readless unsupported
    str  wzr, [x19, #ST_ENA_READLESS]
    b    5f
3:  ldr  w0, [x10, #4]
    b    9f

5:  ldr  w0, [x22, x0]
9:  ldr  x22, [sp, #16]
    ldp  x29, x30, [sp], #32
    ret

// Submit one 64-byte ENA Admin Queue command and poll ACQ completion.
// Input: x0 = 64B command buffer, x1 = 64B response buffer
// Output: x0 = 0 on success, -1 on error/timeout
ena_admin_cmd:
    stp  x29, x30, [sp, #-48]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    mov  x24, x0                // cmd
    mov  x25, x1                // rsp
    ldr  x22, [x19, #ST_ENA_REGS]
    ldr  x23, [x19, #ST_WS_BASE]
    add  x23, x23, #WS_ENA_OFF

    ldr  w9, [x19, #ST_ENA_AQ_PROD]
    ldr  w10, [x19, #ST_ENA_AQ_PHASE]
    and  w11, w9, #(ENA_AQ_DEPTH - 1)

    // Set command_id (low 12 bits of prod) and phase bit in flags (byte +3)
    and  w12, w9, #0x0fff
    strh w12, [x24, #0]
    ldrb w13, [x24, #3]
    bic  w13, w13, #1
    orr  w13, w13, w10
    strb w13, [x24, #3]

    // Copy 64B command into AQ[index]
    add  x14, x23, #ENA_AQ_OFF
    add  x14, x14, x11, lsl #6
    ldp  x15, x16, [x24, #0]
    stp  x15, x16, [x14, #0]
    ldp  x15, x16, [x24, #16]
    stp  x15, x16, [x14, #16]
    ldp  x15, x16, [x24, #32]
    stp  x15, x16, [x14, #32]
    ldp  x15, x16, [x24, #48]
    stp  x15, x16, [x14, #48]
    dsb  sy

    add  w9, w9, #1
    str  w9, [x19, #ST_ENA_AQ_PROD]
    tst  w9, #(ENA_AQ_DEPTH - 1)
    b.ne 1f
    eor  w10, w10, #1
    str  w10, [x19, #ST_ENA_AQ_PHASE]
1:  // Ring AQ Doorbell (0x2C)
    str  w9, [x22, #0x2c]
    dsb  sy

    // Poll ACQ[cons % 16]
    ldr  w9, [x19, #ST_ENA_ACQ_CONS]
    ldr  w10, [x19, #ST_ENA_ACQ_PHASE]
    and  w11, w9, #(ENA_AQ_DEPTH - 1)
    add  x14, x23, #ENA_ACQ_OFF
    add  x14, x14, x11, lsl #6
    mov  w15, #4000             // 2.0 s max wait
2:  dsb  sy
    ldrb w16, [x14, #3]
    and  w16, w16, #1
    cmp  w16, w10
    b.eq 3f
    sub  sp, sp, #32
    stp  x9, x10, [sp]
    stp  x14, x15, [sp, #16]
    mov  w0, #500
    bl   delay_us
    ldp  x9, x10, [sp]
    ldp  x14, x15, [sp, #16]
    add  sp, sp, #32
    subs w15, w15, #1
    b.ne 2b
    mov  x0, #-1
    b    9f

3:  dsb  sy
    // Copy 64B response to caller x25
    ldp  x15, x16, [x14, #0]
    stp  x15, x16, [x25, #0]
    ldp  x15, x16, [x14, #16]
    stp  x15, x16, [x25, #16]
    ldp  x15, x16, [x14, #32]
    stp  x15, x16, [x25, #32]
    ldp  x15, x16, [x14, #48]
    stp  x15, x16, [x25, #48]

    add  w9, w9, #1
    str  w9, [x19, #ST_ENA_ACQ_CONS]
    tst  w9, #(ENA_AQ_DEPTH - 1)
    b.ne 4f
    eor  w10, w10, #1
    str  w10, [x19, #ST_ENA_ACQ_PHASE]
4:  ldrb w16, [x25, #2]         // status == 0 (ENA_ADMIN_SUCCESS)
    cbnz w16, 8f
    mov  x0, #0
    b    9f
8:  mov  x0, #-1
9:  ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

// Refill ENA RX SQ up to 32 buffers
ena_refill_rx:
    ldr  x9, [x19, #ST_ENA_REGS]
    cbz  x9, 9f
    ldr  x10, [x19, #ST_WS_BASE]
    add  x10, x10, #WS_ENA_OFF
    ldr  w11, [x19, #ST_ENA_RX_PROD]
    ldr  w12, [x19, #ST_ENA_RX_CONS]
    ldr  w13, [x19, #ST_ENA_RX_PHASE]
    mov  w14, #0                // refilled count

1:  sub  w15, w11, w12
    cmp  w15, #ENA_Q_DEPTH
    b.hs 2f

    and  w15, w11, #(ENA_Q_DEPTH - 1)
    // RX descriptor at ENA_RX_SQ_OFF + index * 16
    add  x16, x10, #ENA_RX_SQ_OFF
    add  x16, x16, x15, lsl #4
    // Buffer address = ENA_RX_BUFS_OFF + index * 2048
    add  x17, x10, #ENA_RX_BUFS_OFF
    add  x17, x17, x15, lsl #11

    mov  w0, #1600              // 1600B max Ethernet packet buffer
    strh w0, [x16, #0]          // length
    strb wzr, [x16, #2]         // reserved2 = 0
    strh w15, [x16, #4]         // req_id = index
    strh wzr, [x16, #6]         // reserved6 = 0
    str  w17, [x16, #8]         // buff_addr_lo
    lsr  x0, x17, #32
    strh w0, [x16, #12]         // buff_addr_hi
    strh wzr, [x16, #14]
    dsb  sy
    // ctrl = FIRST(4) | LAST(8) | COMP_REQ(16) | phase = 0x1C | phase
    orr  w0, w13, #0x1c
    strb w0, [x16, #3]

    add  w11, w11, #1
    add  w14, w14, #1
    tst  w11, #(ENA_Q_DEPTH - 1)
    b.ne 1b
    eor  w13, w13, #1
    b    1b

2:  cbz  w14, 9f
    str  w11, [x19, #ST_ENA_RX_PROD]
    str  w13, [x19, #ST_ENA_RX_PHASE]
    dsb  sy
    ldr  w15, [x19, #ST_ENA_RX_DB]
    str  w11, [x9, x15]
    dsb  sy
9:  ret

// Initialize AWS Nitro ENA controller, Admin Queues, MAC address, and IO TX/RX Queues
ena_init:
    stp  x29, x30, [sp, #-176]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]

    ldr  x22, [x19, #ST_ENA_REGS]
    cbz  x22, 8f
    ldr  x23, [x19, #ST_WS_BASE]
    add  x23, x23, #WS_ENA_OFF

    // Zero all 128 KiB of ENA queue & buffer RAM
    mov  x9, #0
    mov  x10, #0x20000
0:  str  xzr, [x23, x9]
    add  x9, x9, #8
    cmp  x9, x10
    b.lo 0b

    // Configure MMIO Readless response address (0x60 / 0x64)
    // Check first whether direct BAR0 read of VERSION (0x00) returns valid != 0xffffffff
    mov  x12, #ENA_MMIO_RESP
    add  x10, x23, x12
    str  w10, [x22, #0x60]
    lsr  x11, x10, #32
    str  w11, [x22, #0x64]
    dsb  sy
    ldr  w9, [x22, #0x58]
    cmn  w9, #1                 // 0xffffffff -> use readless
    cset w10, eq
    str  w10, [x19, #ST_ENA_READLESS]

    // Reset ENA: write 1 to DEV_CTL (0x54), re-program MMIO_RESP, wait RESET_IN_PROGRESS (0x8),
    // write 0 to DEV_CTL (0x54), wait (DEV_STS & 0x9) == 0x1 (READY & !RESET)
    mov  w9, #1
    str  w9, [x22, #0x54]
    mov  x12, #ENA_MMIO_RESP
    add  x10, x23, x12
    str  w10, [x22, #0x60]
    lsr  x11, x10, #32
    str  w11, [x22, #0x64]
    dsb  sy

    mov  w24, #1000
1:  mov  w0, #0x58
    bl   ena_read32
    tbnz w0, #3, 2f
    mov  w0, #500
    bl   delay_us
    subs w24, w24, #1
    b.ne 1b
2:  str  wzr, [x22, #0x54]
    dsb  sy
    mov  w24, #2000
3:  mov  w0, #0x58
    bl   ena_read32
    mov  w10, #9
    and  w9, w0, w10
    cmp  w9, #1
    b.eq 4f
    mov  w0, #500
    bl   delay_us
    subs w24, w24, #1
    b.ne 3b
    b    8f

4:  // Initialize Admin Queue & Admin Completion Queue & AENQ (depth 16, entry size 64)
    mov  w9, #1
    str  wzr, [x19, #ST_ENA_AQ_PROD]
    str  w9,  [x19, #ST_ENA_AQ_PHASE]
    str  wzr, [x19, #ST_ENA_ACQ_CONS]
    str  w9,  [x19, #ST_ENA_ACQ_PHASE]
    str  wzr, [x19, #ST_ENA_TX_PROD]
    str  w9,  [x19, #ST_ENA_TX_PHASE]
    str  wzr, [x19, #ST_ENA_TX_CONS]
    str  w9,  [x19, #ST_ENA_TX_CPHASE]
    str  wzr, [x19, #ST_ENA_RX_PROD]
    str  w9,  [x19, #ST_ENA_RX_PHASE]
    str  wzr, [x19, #ST_ENA_RX_CONS]
    str  w9,  [x19, #ST_ENA_RX_CPHASE]
    str  wzr, [x19, #ST_ENA_USE_LLQ]

    // ACQ base (0x20/0x24) & caps (0x28), AQ base (0x10/0x14) & caps (0x18), AENQ (0x38/0x3c/0x34)
    movz w12, #ENA_AQ_DEPTH
    movk w12, #64, lsl #16      // (64 << 16) | 16
    add  x10, x23, #ENA_ACQ_OFF
    str  w10, [x22, #0x20]
    lsr  x11, x10, #32
    str  w11, [x22, #0x24]
    str  w12, [x22, #0x28]

    add  x10, x23, #ENA_AQ_OFF
    str  w10, [x22, #0x10]
    lsr  x11, x10, #32
    str  w11, [x22, #0x14]
    str  w12, [x22, #0x18]

    add  x10, x23, #ENA_AENQ_OFF
    str  w10, [x22, #0x38]
    lsr  x11, x10, #32
    str  w11, [x22, #0x3c]
    str  w12, [x22, #0x34]
    dsb  sy

    // Stack scratch: cmd = [sp+48..112], rsp = [sp+112..176]
    // 1. SET_FEATURE (opcode 9) AENQ_CONFIG (id 26) -> enabled = 0
    add  x0, sp, #48
    add  x1, sp, #112
    bl   zero_128
    mov  w9, #9                 // ENA_ADMIN_SET_FEATURE
    strb w9, [x0, #2]
    mov  w9, #26                // ENA_ADMIN_AENQ_CONFIG
    strb w9, [x0, #17]
    bl   ena_admin_cmd
    // Continue even if AENQ config optional

    // 2. SET_FEATURE (opcode 9) HOST_ATTR_CONFIG (id 28)
    add  x10, x23, #ENA_HOST_OFF
    mov  w9, #1                 // os_type = 1 (accepted by all ENA firmware revisions)
    str  w9, [x10, #0]
    // Write "BAIFAI OS 2.0" into os_dist_str (+4)
    movz x9, #0x4142
    movk x9, #0x4649, lsl #16
    movk x9, #0x4941, lsl #32
    movk x9, #0x4f20, lsl #48
    str  x9, [x10, #4]
    mov  w9, #0x00003253        // "S2\0\0"
    str  w9, [x10, #12]
    mov  w9, #2
    str  w9, [x10, #168]        // driver_version = 2
    mov  w9, #0x0200
    strh w9, [x10, #180]        // ena_spec_version = 2.0
    ldr  w9, [x19, #ST_ENA_BDF]
    strh w9, [x10, #182]
    mov  w9, #1
    strh w9, [x10, #184]        // num_cpus = 1

    add  x0, sp, #48
    add  x1, sp, #112
    bl   zero_128
    add  x10, x23, #ENA_HOST_OFF
    mov  w9, #9
    strb w9, [x0, #2]
    mov  w9, #28                // ENA_ADMIN_HOST_ATTR_CONFIG
    strb w9, [x0, #17]
    str  w10, [x0, #20]         // os_info_ba.mem_addr_low
    lsr  x11, x10, #32
    strh w11, [x0, #24]         // os_info_ba.mem_addr_high
    bl   ena_admin_cmd

    // 3. GET_FEATURE (opcode 8) DEVICE_ATTRIBUTES (id 1) -> MAC address & features!
    add  x0, sp, #48
    add  x1, sp, #112
    bl   zero_128
    mov  w9, #8                 // ENA_ADMIN_GET_FEATURE
    strb w9, [x0, #2]
    mov  w9, #1                 // select = current
    strb w9, [x0, #16]
    strb w9, [x0, #17]          // feature_id = 1 (DEVICE_ATTRIBUTES)
    bl   ena_admin_cmd
    cbnz x0, 8f

    // Parse MAC at rsp + 8 + 24 = rsp + 32 (6 bytes) and features at rsp + 8 + 8 = rsp + 16
    add  x1, sp, #112
    ldr  w24, [x1, #16]         // supported_features
    ldr  w9, [x1, #40]          // max_mtu
    str  w9, [x19, #ST_ENA_MTU]
    mov  x10, #0
    mov  x11, #0
41: ldrb w12, [x1, #32]
    add  x1, x1, #1
    add  x13, x19, #ST_OUR_MAC_BYTES
    strb w12, [x13, x11]
    lsl  x10, x10, #8
    orr  x10, x10, x12
    add  x11, x11, #1
    cmp  x11, #6
    b.lo 41b
    str  x10, [x19, #ST_OUR_MAC48]

    // 4. If BAR2 (ST_ENA_MEM) != 0 and ENA_FEATURE_LLQ (bit 4 of supported_features), configure LLQ
    ldr  x9, [x19, #ST_ENA_MEM]
    cbz  x9, 5f
    tbz  w24, #4, 5f
    add  x0, sp, #48
    add  x1, sp, #112
    bl   zero_128
    mov  w9, #8
    strb w9, [x0, #2]
    mov  w9, #1
    strb w9, [x0, #16]
    mov  w9, #4                 // ENA_ADMIN_LLQ
    strb w9, [x0, #17]
    bl   ena_admin_cmd
    cbnz x0, 5f
    add  x1, sp, #112
    ldr  w9, [x1, #8]           // max_llq_num
    cbz  w9, 5f
    ldrh w10, [x1, #16]         // header_location_ctrl_supported (need bit 0 = INLINE)
    tbz  w10, #0, 5f
    ldrh w11, [x1, #20]         // entry_size_ctrl_supported (need bit 0 = 128B)
    tbz  w11, #0, 5f
    ldrh w12, [x1, #24]         // desc_num_before_header_supported (need bit 1 = 2 descs)
    tbz  w12, #1, 5f
    ldrh w13, [x1, #28]         // stride supported -> isolate lowest set bit
    neg  w14, w13
    and  w25, w13, w14
    cbz  w25, 5f
    ldrh w15, [x1, #36]         // accel_mode supported_flags

    // SET_FEATURE(LLQ)
    add  x0, sp, #48
    add  x1, sp, #112
    str  w15, [sp, #40]
    bl   zero_128
    ldr  w15, [sp, #40]
    mov  w9, #9
    strb w9, [x0, #2]
    mov  w9, #4
    strb w9, [x0, #17]
    mov  w9, #1
    strh w9, [x0, #30]          // header_location_ctrl_enabled = 1 (INLINE)
    strh w9, [x0, #34]          // entry_size_ctrl_enabled = 1 (128B)
    mov  w9, #2
    strh w9, [x0, #38]          // desc_num_before_header_enabled = 2
    strh w25, [x0, #42]         // descriptors_stride_ctrl_enabled
    and  w15, w15, #3
    strh w15, [x0, #48]         // accel_mode
    bl   ena_admin_cmd
    cbnz x0, 5f
    mov  w9, #1
    str  w9, [x19, #ST_ENA_USE_LLQ]

5:  // 5. Create TX IO CQ (opcode 3, size = 2 words = 8B, count = 32, vector = 0xffffffff)
    add  x0, sp, #48
    add  x1, sp, #112
    bl   zero_128
    mov  w9, #3                 // ENA_ADMIN_CREATE_CQ
    strb w9, [x0, #2]
    mov  w9, #2                 // 2 words (8B ena_eth_io_tx_cdesc)
    strb w9, [x0, #5]
    mov  w9, #ENA_Q_DEPTH
    strh w9, [x0, #6]
    mov  w9, #-1                // ENA_MSIX_NONE = 0xffffffff
    str  w9, [x0, #8]
    add  x10, x23, #ENA_TX_CQ_OFF
    str  w10, [x0, #12]
    lsr  x11, x10, #32
    strh w11, [x0, #16]
    bl   ena_admin_cmd
    cbnz x0, 8f
    add  x1, sp, #112
    ldrh w24, [x1, #8]          // tx_cq_idx

    // 6. Create TX IO SQ (opcode 1, direction = TX (0x20), policy = HOST(1)|CONTIG(0x100) or DEV(3)|CONTIG(0x100))
    add  x0, sp, #48
    add  x1, sp, #112
    bl   zero_128
    mov  w9, #1                 // ENA_ADMIN_CREATE_SQ
    strb w9, [x0, #2]
    mov  w9, #0x20              // ENA_SQ_TX (1 << 5)
    strb w9, [x0, #4]
    ldr  w10, [x19, #ST_ENA_USE_LLQ]
    mov  w9, #0x0101            // HOST(1) | CONTIGUOUS(0x0100)
    mov  w11, #0x0103           // DEV(3)  | CONTIGUOUS(0x0100)
    cmp  w10, #1
    csel w9, w11, w9, eq
    strh w9, [x0, #6]
    strh w24, [x0, #8]          // cq_idx
    mov  w9, #ENA_Q_DEPTH
    strh w9, [x0, #10]
    cbnz w10, 61f
    add  x12, x23, #ENA_TX_SQ_OFF
    str  w12, [x0, #12]
    lsr  x13, x12, #32
    strh w13, [x0, #16]
61: bl   ena_admin_cmd
    cbnz x0, 8f
    add  x1, sp, #112
    ldr  w9, [x1, #12]          // sq_doorbell_offset
    str  w9, [x19, #ST_ENA_TX_DB]
    ldr  w9, [x1, #16]          // llq_descriptors_offset
    str  w9, [x19, #ST_ENA_TX_LLQ_OFF]

    // 7. Create RX IO CQ (opcode 3, size = 4 words = 16B, count = 32, vector = 0xffffffff)
    add  x0, sp, #48
    add  x1, sp, #112
    bl   zero_128
    mov  w9, #3
    strb w9, [x0, #2]
    mov  w9, #4                 // 4 words (16B ena_eth_io_rx_cdesc_base)
    strb w9, [x0, #5]
    mov  w9, #ENA_Q_DEPTH
    strh w9, [x0, #6]
    mov  w9, #-1
    str  w9, [x0, #8]
    add  x10, x23, #ENA_RX_CQ_OFF
    str  w10, [x0, #12]
    lsr  x11, x10, #32
    strh w11, [x0, #16]
    bl   ena_admin_cmd
    cbnz x0, 8f
    add  x1, sp, #112
    ldrh w24, [x1, #8]          // rx_cq_idx

    // 8. Create RX IO SQ (opcode 1, direction = RX (0x40), policy = HOST(1) | CONTIG(0x100))
    add  x0, sp, #48
    add  x1, sp, #112
    bl   zero_128
    mov  w9, #1
    strb w9, [x0, #2]
    mov  w9, #0x40              // ENA_SQ_RX (2 << 5)
    strb w9, [x0, #4]
    mov  w9, #0x0101
    strh w9, [x0, #6]
    strh w24, [x0, #8]
    mov  w9, #ENA_Q_DEPTH
    strh w9, [x0, #10]
    add  x10, x23, #ENA_RX_SQ_OFF
    str  w10, [x0, #12]
    lsr  x11, x10, #32
    strh w11, [x0, #16]
    bl   ena_admin_cmd
    cbnz x0, 8f
    add  x1, sp, #112
    ldr  w9, [x1, #12]
    str  w9, [x19, #ST_ENA_RX_DB]

    // 9. Post initial 32 RX buffers
    bl   ena_refill_rx
    mov  x0, #1
    b    9f

8:  mov  x0, #0
9:  ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #176
    ret

zero_128:
    stp  xzr, xzr, [x0, #0]
    stp  xzr, xzr, [x0, #16]
    stp  xzr, xzr, [x0, #32]
    stp  xzr, xzr, [x0, #48]
    stp  xzr, xzr, [x1, #0]
    stp  xzr, xzr, [x1, #16]
    stp  xzr, xzr, [x1, #32]
    stp  xzr, xzr, [x1, #48]
    ret

// Drain completed TX CQ entries
ena_reap_tx:
    ldr  x10, [x19, #ST_WS_BASE]
    add  x10, x10, #WS_ENA_OFF
    ldr  w11, [x19, #ST_ENA_TX_CONS]
    ldr  w12, [x19, #ST_ENA_TX_PROD]
    ldr  w13, [x19, #ST_ENA_TX_CPHASE]
1:  cmp  w11, w12
    b.eq 2f
    and  w14, w11, #(ENA_Q_DEPTH - 1)
    add  x15, x10, #ENA_TX_CQ_OFF
    add  x15, x15, x14, lsl #3  // 8B per TX CQE
    dsb  sy
    ldrb w16, [x15, #3]         // flags bit 0 = phase
    and  w16, w16, #1
    cmp  w16, w13
    b.ne 2f
    add  w11, w11, #1
    tst  w11, #(ENA_Q_DEPTH - 1)
    b.ne 1b
    eor  w13, w13, #1
    b    1b
2:  str  w11, [x19, #ST_ENA_TX_CONS]
    str  w13, [x19, #ST_ENA_TX_CPHASE]
    ret

.equ ST_ENA_WS_TMP, 0x0000

// Transmit one Ethernet frame via ENA (Host Memory SQ or BAR2 LLQ).
// Input: x0 = frame pointer, w1 = frame byte length (14 .. 1514)
// Output: x0 = 0 on queued, -1 if ring busy
ena_tx_frame:
    stp  x29, x30, [sp, #-48]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    mov  x24, x0                // src frame
    mov  w25, w1                // len
    cmp  w25, #60
    b.hs 1f
    mov  w25, #60               // pad Ethernet minimum 60B before FCS
1:
    bl   ena_reap_tx
    ldr  x22, [x19, #ST_ENA_REGS]
    cbz  x22, 8f
    ldr  x23, [x19, #ST_WS_BASE]
    add  x23, x23, #WS_ENA_OFF

    ldr  w9, [x19, #ST_ENA_TX_PROD]
    ldr  w10, [x19, #ST_ENA_TX_CONS]
    sub  w11, w9, w10
    cmp  w11, #(ENA_Q_DEPTH - 2)
    b.hs 8f

    and  w11, w9, #15           // 16 TX DMA buffers (2048B each)
    add  x12, x23, #ENA_TX_BUFS_OFF
    add  x12, x12, x11, lsl #11
    // Zero first 64B (for short padded frames) and copy w25 bytes into TX DMA buffer x12
    stp  xzr, xzr, [x12, #0]
    stp  xzr, xzr, [x12, #16]
    stp  xzr, xzr, [x12, #32]
    stp  xzr, xzr, [x12, #48]
    mov  w13, #0
2:  cmp  w13, w25
    b.hs 3f
    ldrb w14, [x24, x13]
    strb w14, [x12, x13]
    add  w13, w13, #1
    b    2b
3:
    ldr  w13, [x19, #ST_ENA_TX_PHASE]
    and  w14, w9, #(ENA_Q_DEPTH - 1)
    ldr  w15, [x19, #ST_ENA_USE_LLQ]
    cbnz w15, 5f

    // --- Host Memory TX SQ (16-byte ena_eth_io_tx_desc) ---
    add  x16, x23, #ENA_TX_SQ_OFF
    add  x16, x16, x14, lsl #4
    stp  xzr, xzr, [x16, #0]
    lsl  w17, w14, #22          // meta_ctrl: req_id_lo in bits [31:22]
    str  w17, [x16, #4]
    str  w12, [x16, #8]         // buff_addr_lo
    lsr  x17, x12, #32
    and  w17, w17, #0xffff
    str  w17, [x16, #12]        // buff_addr_hi_hdr_sz (header_len = 0)
    dsb  sy
    // len_ctrl: len | (phase << 24) | FIRST(1<<26) | LAST(1<<27) | COMP_REQ(1<<28) = 0x1c000000
    movz w17, #0
    movk w17, #0x1c00, lsl #16
    orr  w17, w17, w13, lsl #24
    orr  w17, w17, w25
    str  w17, [x16, #0]
    dsb  sy
    b    6f

5:  // --- BAR2 LLQ TX SQ (128-byte inline bounce entry: 16B meta + 16B sqe + 96B inline header) ---
    mov  x17, #ENA_LLQ_BOUNCE
    add  x16, x23, x17
    mov  x17, #0
51: str  xzr, [x16, x17]
    add  x17, x17, #8
    cmp  x17, #128
    b.lo 51b

    mov  w17, #96
    cmp  w25, w17
    csel w17, w25, w17, lo      // w17 = inlined bytes (min(len, 96))
    // Copy inlined header bytes to bounce + 32
    add  x0, x16, #32
    mov  w1, #0
52: cmp  w1, w17
    b.hs 53f
    ldrb w2, [x12, x1]
    strb w2, [x0, x1]
    add  w1, w1, #1
    b    52b
53: // Meta descriptor at bounce + 0: META_DESC(1<<23) | FIRST(1<<26) | (phase<<24)
    movz w0, #0
    movk w0, #0x0480, lsl #16
    orr  w0, w0, w13, lsl #24
    str  w0, [x16, #0]

    // Buffer descriptor at bounce + 16: rem_len | (phase<<24) | LAST(1<<27) | COMP_REQ(1<<28)
    sub  w1, w25, w17           // remaining external DMA bytes
    add  x2, x12, x17           // remaining external DMA addr
    lsl  w3, w14, #22
    str  w3, [x16, #20]
    str  w2, [x16, #24]
    lsr  x3, x2, #32
    and  w3, w3, #0xffff
    orr  w3, w3, w17, lsl #24   // header_length in [31:24]
    str  w3, [x16, #28]
    movz w0, #0
    movk w0, #0x1800, lsl #16
    orr  w0, w0, w13, lsl #24
    orr  w0, w0, w1
    str  w0, [x16, #16]
    dsb  sy

    // Copy 128B bounce line to BAR2 + llq_off + index * 128 via 64-bit stores
    ldr  x0, [x19, #ST_ENA_MEM]
    ldr  w1, [x19, #ST_ENA_TX_LLQ_OFF]
    add  x0, x0, x1
    add  x0, x0, x14, lsl #7
    mov  x1, #0
54: ldr  x2, [x16, x1]
    str  x2, [x0, x1]
    add  x1, x1, #8
    cmp  x1, #128
    b.lo 54b
    dsb  sy

6:  add  w9, w9, #1
    str  w9, [x19, #ST_ENA_TX_PROD]
    tst  w9, #(ENA_Q_DEPTH - 1)
    b.ne 7f
    eor  w13, w13, #1
    str  w13, [x19, #ST_ENA_TX_PHASE]
7:  ldr  w15, [x19, #ST_ENA_TX_DB]
    str  w9, [x22, x15]
    dsb  sy
    ldr  x9, [x19, #ST_TX_PKTS]
    add  x9, x9, #1
    str  x9, [x19, #ST_TX_PKTS]
    mov  x0, #0
    b    9f
8:  mov  x0, #-1
9:  ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

// Poll one received Ethernet packet from ENA RX CQ.
// Output: x0 = packet pointer (valid until next ena_refill_rx), w1 = packet length (0 if empty)
ena_poll_rx:
    ldr  x9, [x19, #ST_ENA_REGS]
    cbz  x9, 8f
    ldr  x10, [x19, #ST_WS_BASE]
    add  x10, x10, #WS_ENA_OFF
    ldr  w11, [x19, #ST_ENA_RX_CONS]
    ldr  w12, [x19, #ST_ENA_RX_PROD]
    cmp  w11, w12
    b.eq 8f
    ldr  w13, [x19, #ST_ENA_RX_CPHASE]
    and  w14, w11, #(ENA_Q_DEPTH - 1)
    add  x15, x10, #ENA_RX_CQ_OFF
    add  x15, x15, x14, lsl #4  // 16B per RX CQE
    dsb  sy
    ldr  w16, [x15, #0]         // status word: bit 24 = phase
    ubfx w17, w16, #24, #1
    cmp  w17, w13
    b.ne 8f

    ldrh w1, [x15, #4]          // length
    ldrh w16, [x15, #6]         // req_id
    ldrb w17, [x15, #14]        // pkt offset (if rx_offset active)
    and  w16, w16, #(ENA_Q_DEPTH - 1)

    add  w11, w11, #1
    str  w11, [x19, #ST_ENA_RX_CONS]
    tst  w11, #(ENA_Q_DEPTH - 1)
    b.ne 1f
    eor  w13, w13, #1
    str  w13, [x19, #ST_ENA_RX_CPHASE]
1:  add  x0, x10, #ENA_RX_BUFS_OFF
    add  x0, x0, x16, lsl #11
    add  x0, x0, x17
    ldr  x9, [x19, #ST_RX_PKTS]
    add  x9, x9, #1
    str  x9, [x19, #ST_RX_PKTS]
    ret
8:  mov  x0, #0
    mov  w1, #0
    ret
