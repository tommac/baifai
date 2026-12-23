// ============================================================================
// Pure AArch64 Network Packet Marshaling Layer around Verified BAIFAI Functions
// Implements Ethernet, ARP, IPv4, RFC 1071 Checksums (via bf_csum_add/final),
// ICMP Ping, DHCPv4 Client, AWS Nitro IMDSv2 Client, and 8-Slot TCP :80 Server.
// Zero C, zero Rust, zero Linux.
// ============================================================================

// Unaligned-safe Big-Endian Readers & Writers
// read_be16: x0 = ptr -> w0 = u16
read_be16:
    ldrb w9, [x0, #0]
    ldrb w10, [x0, #1]
    orr  w0, w10, w9, lsl #8
    ret

// read_be32: x0 = ptr -> w0 = u32
read_be32:
    ldrb w9, [x0, #0]
    ldrb w10, [x0, #1]
    ldrb w11, [x0, #2]
    ldrb w12, [x0, #3]
    lsl  w9, w9, #24
    orr  w9, w9, w10, lsl #16
    orr  w9, w9, w11, lsl #8
    orr  w0, w9, w12
    ret

// write_be16: x0 = ptr, w1 = u16
write_be16:
    lsr  w9, w1, #8
    strb w9, [x0, #0]
    strb w1, [x0, #1]
    ret

// write_be32: x0 = ptr, w1 = u32
write_be32:
    lsr  w9, w1, #24
    strb w9, [x0, #0]
    lsr  w9, w1, #16
    strb w9, [x0, #1]
    lsr  w9, w1, #8
    strb w9, [x0, #2]
    strb w1, [x0, #3]
    ret

// Compute RFC 1071 Internet Checksum over a byte span using BAIFAI bf_csum_add & bf_csum_final.
// Input: x0 = initial accumulator (0 or pseudo-header sum), x1 = byte ptr, w2 = byte length
// Output: w0 = 16-bit checksum (host u16 == big-endian value)
net_checksum:
    stp  x29, x30, [sp, #-48]!
    stp  x22, x23, [sp, #16]
    str  x24, [sp, #32]
    mov  x22, x0                // acc
    mov  x23, x1                // ptr
    mov  w24, w2                // rem

1:  cmp  w24, #4
    b.lo 2f
    mov  x0, x23
    bl   read_be32
    mov  w1, w0
    mov  x0, x22
    invoke csum_add
    mov  x22, x0
    add  x23, x23, #4
    sub  w24, w24, #4
    b    1b

2:  cmp  w24, #2
    b.lo 3f
    mov  x0, x23
    bl   read_be16
    mov  w1, w0
    mov  x0, x22
    invoke csum_add
    mov  x22, x0
    add  x23, x23, #2
    sub  w24, w24, #2

3:  cbz  w24, 4f
    ldrb w1, [x23, #0]
    lsl  w1, w1, #8
    mov  x0, x22
    invoke csum_add
    mov  x22, x0

4:  mov  x0, x22
    invoke csum_final
    ldr  x24, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

// Write 14-byte Ethernet header at x0: x1 = dst_mac_6B_ptr (0 = broadcast), w2 = ethertype
write_eth_hdr:
    cbnz x1, 1f
    mov  w9, #-1
    str  w9, [x0, #0]
    strh w9, [x0, #4]
    b    2f
1:  ldr  w9, [x1, #0]
    str  w9, [x0, #0]
    ldrh w9, [x1, #4]
    strh w9, [x0, #4]
2:  add  x10, x19, #ST_OUR_MAC_BYTES
    ldr  w9, [x10, #0]
    str  w9, [x0, #6]
    ldrh w9, [x10, #4]
    strh w9, [x0, #10]
    lsr  w9, w2, #8
    strb w9, [x0, #12]
    strb w2, [x0, #13]
    ret

// Send ARP Request (w0 = target_ip) or ARP Reply (w0 = target_ip, x1 = dst_mac_ptr, w2 = oper 1 or 2)
send_arp:
    stp  x29, x30, [sp, #-96]!
    stp  x22, x23, [sp, #16]
    str  x24, [sp, #32]
    mov  w22, w0                // target_ip
    mov  x23, x1                // dst_mac (0 for broadcast request)
    mov  w24, w2                // oper (1=request, 2=reply)

    add  x0, sp, #48            // 42B frame buffer on stack [sp+48..90]
    stp  xzr, xzr, [x0, #0]
    stp  xzr, xzr, [x0, #16]
    stp  xzr, xzr, [x0, #32]
    mov  x1, x23
    mov  w2, #0x0806
    bl   write_eth_hdr

    add  x10, sp, #62           // ARP payload at +14
    mov  x0, x10
    mov  w1, #1                 // HTYPE = 1
    bl   write_be16
    add  x0, sp, #64
    mov  w1, #0x0800            // PTYPE = IPv4
    bl   write_be16
    add  x10, sp, #62
    mov  w9, #6
    strb w9, [x10, #4]          // HLEN = 6
    mov  w9, #4
    strb w9, [x10, #5]          // PLEN = 4
    add  x0, x10, #6
    mov  w1, w24
    bl   write_be16

    // Sender Hardware Address (our MAC) & Sender Protocol Address (our IP)
    add  x10, sp, #62
    add  x11, x19, #ST_OUR_MAC_BYTES
    ldr  w9, [x11, #0]
    str  w9, [x10, #8]
    ldrh w9, [x11, #4]
    strh w9, [x10, #12]
    add  x0, x10, #14
    ldr  w1, [x19, #ST_OUR_IP]
    bl   write_be32

    // Target Hardware Address (0 for request, x23 for reply) & Target Protocol Address
    add  x10, sp, #62
    cbz  x23, 1f
    ldr  w9, [x23, #0]
    str  w9, [x10, #18]
    ldrh w9, [x23, #4]
    strh w9, [x10, #22]
1:  add  x0, x10, #24
    mov  w1, w22
    bl   write_be32

    add  x0, sp, #48
    mov  w1, #42
    bl   ena_tx_frame

    ldr  x24, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #96
    ret

// Send DHCPv4 Discover (w0 = 1) or Request (w0 = 3)
send_dhcp:
    stp  x29, x30, [sp, #-368]!
    str  x22, [sp, #16]
    mov  w22, w0                // dhcp msg_type (1=DISCOVER, 3=REQUEST)

    // Zero 336B frame buffer at [sp + 32 .. sp + 368]
    add  x10, sp, #32
    mov  x11, #0
0:  str  xzr, [x10, x11]
    add  x11, x11, #8
    cmp  x11, #336
    b.lo 0b

    // Ethernet broadcast IPv4 header
    mov  x0, x10
    mov  x1, #0                 // broadcast ff:ff:ff:ff:ff:ff
    mov  w2, #0x0800
    bl   write_eth_hdr

    // BOOTP/DHCP payload starts at frame + 14 + 20 + 8 = frame + 42
    add  x12, sp, #(32 + 42)
    mov  w9, #1                 // BOOTREQUEST
    strb w9, [x12, #0]
    strb w9, [x12, #1]          // HTYPE = 1
    mov  w9, #6
    strb w9, [x12, #2]          // HLEN = 6
    add  x0, x12, #4
    ldr  w1, [x19, #ST_DHCP_XID]
    bl   write_be32
    add  x12, sp, #(32 + 42)
    mov  w9, #0x80              // Broadcast flag 0x8000 big-endian -> byte +10 = 0x80
    strb w9, [x12, #10]
    // chaddr at +28 (6 bytes)
    add  x11, x19, #ST_OUR_MAC_BYTES
    ldr  w9, [x11, #0]
    str  w9, [x12, #28]
    ldrh w9, [x11, #4]
    strh w9, [x12, #32]
    // Magic cookie 0x63825363 at +236
    add  x0, x12, #236
    movz w1, #0x5363
    movk w1, #0x6382, lsl #16
    bl   write_be32

    // Options at +240
    add  x13, sp, #(32 + 42 + 240)
    mov  w9, #53                // Option 53: DHCP Message Type
    strb w9, [x13], #1
    mov  w9, #1
    strb w9, [x13], #1
    strb w22, [x13], #1

    cmp  w22, #3
    b.ne 1f
    // Option 50: Requested IP
    mov  w9, #50
    strb w9, [x13], #1
    mov  w9, #4
    strb w9, [x13], #1
    mov  x0, x13
    ldr  w1, [x19, #ST_OFFER_IP]
    bl   write_be32
    add  x13, x0, #4

    // Option 54: Server Identifier (if non-zero)
    ldr  w1, [x19, #ST_DHCP_SERVER_IP]
    cbz  w1, 1f
    mov  w9, #54
    strb w9, [x13], #1
    mov  w9, #4
    strb w9, [x13], #1
    mov  x0, x13
    bl   write_be32
    add  x13, x0, #4

1:  // Option 55: Parameter Request List (1=Mask, 3=Router, 6=DNS)
    mov  w9, #55
    strb w9, [x13], #1
    mov  w9, #3
    strb w9, [x13], #1
    mov  w9, #1
    strb w9, [x13], #1
    mov  w9, #3
    strb w9, [x13], #1
    mov  w9, #6
    strb w9, [x13], #1
    mov  w9, #255               // END
    strb w9, [x13], #1

    // Compute UDP length & IPv4 total length (store frame_len in callee-saved w22)
    add  x10, sp, #32           // frame start
    sub  x22, x13, x10          // total frame bytes (callee-saved)

    // UDP header at frame + 34
    add  x0, x10, #34
    mov  w1, #68                // sport 68
    bl   write_be16
    add  x0, sp, #(32 + 36)
    mov  w1, #67                // dport 67
    bl   write_be16
    add  x0, sp, #(32 + 38)
    sub  w1, w22, #34           // UDP len = frame_len - 14 - 20
    bl   write_be16             // checksum at +40 left 0x0000 (RFC 768 valid)

    // IPv4 header at frame + 14
    add  x11, sp, #(32 + 14)
    mov  w9, #0x45
    strb w9, [x11, #0]
    add  x0, x11, #2
    sub  w1, w22, #14           // IPv4 total_len = frame_len - 14
    bl   write_be16
    ldr  w1, [x19, #ST_IP_ID]
    add  w1, w1, #1
    str  w1, [x19, #ST_IP_ID]
    add  x0, sp, #(32 + 14 + 4)
    bl   write_be16
    add  x11, sp, #(32 + 14)
    mov  w9, #64                // TTL = 64
    strb w9, [x11, #8]
    mov  w9, #17                // Proto = UDP (17)
    strb w9, [x11, #9]
    mov  w9, #-1                // dst = 255.255.255.255 (src = 0.0.0.0)
    str  w9, [x11, #16]

    // IPv4 header checksum via BAIFAI
    mov  x0, #0
    add  x1, sp, #(32 + 14)
    mov  w2, #20
    bl   net_checksum
    mov  w1, w0
    add  x0, sp, #(32 + 14 + 10)
    bl   write_be16

    // Transmit frame
    add  x0, sp, #32
    mov  w1, w22
    bl   ena_tx_frame

    ldr  x22, [sp, #16]
    ldp  x29, x30, [sp], #368
    ret

// Transmit one TCP IPv4 segment via ENA:
//   w0 = dst_ip (host order)
//   w1 = sport  (host u16)
//   w2 = dport  (host u16)
//   w3 = seq    (host u32)
//   w4 = ack    (host u32)
//   w5 = flags  (SYN=2, ACK=16, PSH=8, FIN=1, RST=4)
//   x6 = payload_ptr (0 if none)
//   w7 = payload_len (0 .. 1400)
send_tcp_segment:
    sub  sp, sp, #1600
    stp  x29, x30, [sp, #0]
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    stp  x26, x27, [sp, #48]
    str  x28, [sp, #64]

    mov  w22, w0                // dst_ip
    mov  w23, w1                // sport
    mov  w24, w2                // dport
    mov  w25, w3                // seq
    mov  w26, w4                // ack
    mov  w27, w5                // flags
    mov  x28, x6                // payload_ptr
    str  w7, [sp, #72]          // payload_len

    // Build packet in [sp + 80 .. sp + 1594]
    add  x10, sp, #80
    // Determine destination MAC: use GW MAC if valid, else broadcast
    ldr  w9, [x19, #ST_GW_MAC_VALID]
    add  x1, x19, #ST_GW_MAC_BYTES
    cbnz w9, 1f
    mov  x1, #0
1:  mov  x0, x10
    mov  w2, #0x0800
    bl   write_eth_hdr

    // TCP header length: 24B if SYN set (include 4B MSS=1460 option), else 20B
    tst  w27, #2
    mov  w9, #20
    mov  w10, #24
    csel w10, w10, w9, ne
    str  w10, [sp, #76]         // tcp_hdr_len

    // Zero IPv4 (20B) + TCP header (24B) at [sp + 94 .. sp + 138]
    add  x11, sp, #94
    stp  xzr, xzr, [x11, #0]
    stp  xzr, xzr, [x11, #16]
    stp  xzr, xzr, [x11, #32]

    // Fill TCP header at sp + 114 (frame + 34)
    add  x0, sp, #114
    mov  w1, w23
    bl   write_be16             // sport
    add  x0, sp, #116
    mov  w1, w24
    bl   write_be16             // dport
    add  x0, sp, #118
    mov  w1, w25
    bl   write_be32             // seq
    add  x0, sp, #122
    mov  w1, w26
    bl   write_be32             // ack

    ldr  w10, [sp, #76]         // tcp_hdr_len (20 or 24)
    lsr  w9, w10, #2
    lsl  w9, w9, #4             // data offset in upper nibble
    add  x11, sp, #114
    strb w9, [x11, #12]
    strb w27, [x11, #13]        // flags
    add  x0, x11, #14
    mov  w1, #65535             // window = 65535
    bl   write_be16

    ldr  w10, [sp, #76]
    cmp  w10, #24
    b.ne 2f
    // Write MSS = 1460 (0x02, 0x04, 0x05, 0xb4) at tcp + 20
    add  x11, sp, #134
    mov  w9, #2
    strb w9, [x11, #0]
    mov  w9, #4
    strb w9, [x11, #1]
    mov  w9, #5
    strb w9, [x11, #2]
    mov  w9, #0xb4
    strb w9, [x11, #3]

2:  // Copy TCP payload bytes after tcp_hdr_len
    ldr  w10, [sp, #76]         // tcp_hdr_len
    ldr  w12, [sp, #72]         // payload_len
    add  x11, sp, #114
    add  x11, x11, x10          // payload dst
    mov  w13, #0
3:  cmp  w13, w12
    b.hs 4f
    ldrb w14, [x28, x13]
    strb w14, [x11, x13]
    add  w13, w13, #1
    b    3b

4:  // Compute TCP pseudo-header + segment checksum via BAIFAI bf_csum_add / net_checksum
    add  w15, w10, w12          // tcp_total_len = tcp_hdr_len + payload_len
    str  w15, [sp, #72]         // save tcp_total_len
    mov  x0, #0
    ldr  w1, [x19, #ST_OUR_IP]
    invoke csum_add
    mov  w1, w22                // dst_ip
    invoke csum_add
    ldr  w15, [sp, #72]
    mov  w1, #6                 // IPPROTO_TCP
    orr  w1, w1, w15, lsl #16
    invoke csum_add
    // x0 = pseudo-header accumulator
    add  x1, sp, #114
    ldr  w2, [sp, #72]
    bl   net_checksum
    mov  w1, w0
    add  x0, sp, #(114 + 16)    // TCP checksum at tcp + 16
    bl   write_be16

    // Fill IPv4 header at sp + 94 (frame + 14)
    ldr  w15, [sp, #72]
    add  w15, w15, #20          // ip_total_len
    str  w15, [sp, #76]
    add  x11, sp, #94
    mov  w9, #0x45
    strb w9, [x11, #0]
    add  x0, x11, #2
    mov  w1, w15
    bl   write_be16
    ldr  w1, [x19, #ST_IP_ID]
    add  w1, w1, #1
    str  w1, [x19, #ST_IP_ID]
    add  x0, sp, #(94 + 4)
    bl   write_be16
    add  x11, sp, #94
    mov  w9, #0x40              // DF = 1 (0x4000)
    strb w9, [x11, #6]
    mov  w9, #64                // TTL = 64
    strb w9, [x11, #8]
    mov  w9, #6                 // Proto = TCP (6)
    strb w9, [x11, #9]
    add  x0, x11, #12
    ldr  w1, [x19, #ST_OUR_IP]
    bl   write_be32
    add  x0, sp, #(94 + 16)
    mov  w1, w22
    bl   write_be32

    mov  x0, #0
    add  x1, sp, #94
    mov  w2, #20
    bl   net_checksum
    mov  w1, w0
    add  x0, sp, #(94 + 10)
    bl   write_be16

    // Transmit Ethernet frame (14 + ip_total_len)
    add  x0, sp, #80
    ldr  w1, [sp, #76]
    add  w1, w1, #14
    bl   ena_tx_frame

    ldr  x28, [sp, #64]
    ldp  x26, x27, [sp, #48]
    ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp, #0]
    add  sp, sp, #1600
    ret

// Compute 128-bit double-FNV digest of a byte string via BAIFAI bf_fnv_step:
// Input: x0 = ptr, w1 = len
// Output: x0 = hash_lo, x1 = hash_hi
hash_token_128:
    stp  x29, x30, [sp, #-48]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    mov  x22, x0
    mov  w23, w1

    movz x24, #0x2325
    movk x24, #0x8422, lsl #16
    movk x24, #0x9ce4, lsl #32
    movk x24, #0xcbf2, lsl #48
    mov  x9, #0x5555
    eor  x25, x24, x9

    mov  w9, #0
1:  cmp  w9, w23
    b.hs 2f
    str  w9, [sp, #-16]!
    ldrb w1, [x22, x9]
    mov  x0, x24
    invoke fnv_step
    mov  x24, x0
    ldr  w9, [sp]
    ldrb w1, [x22, x9]
    mov  w10, #0xa5
    eor  w1, w1, w10
    mov  x0, x25
    invoke fnv_step
    mov  x25, x0
    ldr  w9, [sp], #16
    add  w9, w9, #1
    b    1b

2:  mov  x0, x24
    mov  x1, x25
    ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

// Process one received Ethernet frame (x0 = pkt_ptr, w1 = pkt_len) through BAIFAI network stack
net_rx_packet:
    sub  sp, sp, #1600
    stp  x29, x30, [sp, #0]
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    stp  x26, x27, [sp, #48]
    str  x28, [sp, #64]
    mov  x22, x0                // pkt_ptr
    mov  w23, w1                // pkt_len
    cmp  w23, #14
    b.lo 99f

    // Extract dst_mac48 and ethertype -> invoke BAIFAI bf_eth_classify
    mov  x1, #0
    mov  x9, #0
1:  ldrb w10, [x22, x9]
    lsl  x1, x1, #8
    orr  x1, x1, x10
    add  x9, x9, #1
    cmp  x9, #6
    b.lo 1b

    add  x0, x22, #12
    str  x1, [sp, #72]
    bl   read_be16
    ldr  x1, [sp, #72]
    ldr  x2, [x19, #ST_OUR_MAC48]
    invoke eth_classify
    cmp  x0, #1
    b.eq 10f                    // ARP
    cmp  x0, #2
    b.eq 20f                    // IPv4
    b    99f

// --- ARP Handler (verified by BAIFAI bf_arp_decide) ---
10: cmp  w23, #42
    b.lo 99f
    add  x0, x22, #14
    bl   read_be16
    mov  w24, w0                // htype
    add  x0, x22, #16
    bl   read_be16
    mov  w25, w0                // ptype
    ldrb w9, [x22, #18]         // hlen
    ldrb w10, [x22, #19]        // plen
    mov  w26, #0
    cmp  w24, #1
    b.ne 11f
    cmp  w25, #0x0800
    b.ne 11f
    cmp  w9, #6
    b.ne 11f
    cmp  w10, #4
    b.ne 11f
    mov  w26, #1
11: add  x0, x22, #20
    bl   read_be16
    orr  w24, w0, w26, lsl #16  // (valid_hdr << 16) | oper
    add  x0, x22, #28
    bl   read_be32
    mov  w25, w0                // sender_ip
    add  x0, x22, #38
    bl   read_be32
    mov  w26, w0                // target_ip

    ldr  w9, [x19, #ST_OUR_IP]
    ldr  w10, [x19, #ST_GW_IP]
    orr  x3, x9, x10, lsl #32
    mov  w0, w24
    mov  w1, w25
    mov  w2, w26
    invoke arp_decide
    mov  x27, x0

    tbz  x27, #1, 12f
    // Learn gateway MAC from ARP sender hardware address (pkt + 22)
    add  x9, x19, #ST_GW_MAC_BYTES
    ldr  w10, [x22, #22]
    str  w10, [x9, #0]
    ldrh w10, [x22, #26]
    strh w10, [x9, #4]
    mov  w10, #1
    str  w10, [x19, #ST_GW_MAC_VALID]

12: tbz  x27, #0, 99f
    // Send ARP Reply (oper = 2) back to sender
    mov  w0, w25
    add  x1, x22, #22
    mov  w2, #2
    bl   send_arp
    b    99f

// --- IPv4 Handler (verified by BAIFAI bf_ip4_classify) ---
20: cmp  w23, #34
    b.lo 99f
    add  x24, x22, #14          // IPv4 header
    ldrb w9, [x24, #0]
    lsr  w25, w9, #4            // ver
    and  w26, w9, #15           // ihl
    lsl  w27, w26, #2           // ip_hdr_bytes
    add  w9, w27, #14
    cmp  w23, w9
    b.lo 99f

    add  x0, x24, #2
    bl   read_be16
    mov  w28, w0                // ip_total_len
    add  w9, w28, #14
    cmp  w23, w9
    b.lo 99f

    // Verify IPv4 header checksum == 0
    mov  x0, #0
    mov  x1, x24
    mov  w2, w27
    bl   net_checksum
    cmp  w0, #0
    cset w9, eq
    ldrb w10, [x24, #9]         // proto
    orr  w10, w10, w9, lsl #8   // (csum_ok << 8) | proto
    str  w10, [sp, #72]

    add  x0, x24, #12
    bl   read_be32
    str  w0, [sp, #76]          // src_ip
    add  x0, x24, #16
    bl   read_be32
    mov  w2, w0                 // dst_ip

    lsl  w0, w25, #20
    orr  w0, w0, w26, lsl #16
    orr  w0, w0, w28
    ldr  w1, [sp, #72]
    ldr  w3, [x19, #ST_OUR_IP]
    invoke ip4_classify
    cmp  x0, #1
    b.eq 30f                    // ICMP
    cmp  x0, #17
    b.eq 40f                    // UDP (DHCP)
    cmp  x0, #6
    b.eq 50f                    // TCP (:80 or IMDSv2)
    b    99f

// --- ICMP Echo Handler (verified by BAIFAI bf_icmp_decide) ---
30: sub  w25, w28, w27          // icmp_len = ip_total_len - ip_hdr_bytes
    cmp  w25, #8
    b.lo 99f
    add  x26, x24, x27          // icmp_hdr
    mov  x0, x26
    bl   read_be16              // (type<<8) | code
    sub  w1, w25, #8            // payload_len
    invoke icmp_decide
    cbz  x0, 99f

    // Build ICMP Echo Reply in [sp + 80 ..] by copying incoming IPv4+ICMP packet
    add  x10, sp, #80
    add  w11, w28, #14          // total eth frame len
    cmp  w11, #1514
    b.hi 99f
    mov  w12, #0
31: cmp  w12, w11
    b.hs 32f
    ldrb w13, [x22, x12]
    strb w13, [x10, x12]
    add  w12, w12, #1
    b    31b
32: // Swap Ethernet MACs (reply to sender MAC at pkt + 6, or GW MAC if valid)
    mov  x0, x10
    add  x1, x22, #6
    mov  w2, #0x0800
    bl   write_eth_hdr
    // Swap IPv4 src/dst
    add  x0, sp, #(80 + 14 + 12)
    ldr  w1, [x19, #ST_OUR_IP]
    bl   write_be32
    add  x0, sp, #(80 + 14 + 16)
    ldr  w1, [sp, #76]          // peer src_ip
    bl   write_be32
    add  x11, sp, #(80 + 14)
    strh wzr, [x11, #10]
    mov  x0, #0
    mov  x1, x11
    mov  w2, w27
    bl   net_checksum
    mov  w1, w0
    add  x0, sp, #(80 + 14 + 10)
    bl   write_be16
    // ICMP type = 0 (Echo Reply), recompute ICMP checksum
    add  x12, sp, #(80 + 14)
    add  x12, x12, x27
    strb wzr, [x12, #0]
    strh wzr, [x12, #2]
    mov  x0, #0
    mov  x1, x12
    mov  w2, w25
    bl   net_checksum
    mov  w1, w0
    add  x12, sp, #(80 + 14)
    add  x12, x12, x27
    add  x0, x12, #2
    bl   write_be16

    add  x0, sp, #80
    add  w1, w28, #14
    bl   ena_tx_frame
    b    99f

// --- UDP / DHCPv4 Handler (verified by BAIFAI bf_dhcp_decide) ---
40: sub  w25, w28, w27          // udp_len
    cmp  w25, #248              // 8B UDP + 240B BOOTP minimum
    b.lo 99f
    add  x26, x24, x27          // UDP header
    add  x0, x26, #2
    bl   read_be16              // dport
    cmp  w0, #68
    b.ne 99f
    add  x26, x26, #8           // BOOTP start
    ldrb w9, [x26, #0]
    cmp  w9, #2                 // BOOTREPLY
    b.ne 99f
    add  x0, x26, #236
    bl   read_be32              // cookie
    movz w9, #0x5363
    movk w9, #0x6382, lsl #16
    cmp  w0, w9
    b.ne 99f

    add  x0, x26, #4
    bl   read_be32
    str  w0, [sp, #80]          // pkt_xid
    add  x0, x26, #16
    bl   read_be32
    str  w0, [sp, #84]          // yiaddr

    // Parse DHCP options at x26 + 240 .. x26 + (w25 - 8)
    str  wzr, [sp, #88]         // msg_type
    str  wzr, [sp, #92]         // opt_mask
    str  wzr, [sp, #96]         // opt_router
    str  wzr, [sp, #100]        // opt_server
    sub  w9, w25, #8            // max bootp len
    mov  w10, #240
41: cmp  w10, w9
    b.hs 45f
    ldrb w11, [x26, x10]        // code
    add  w10, w10, #1
    cbz  w11, 41b               // pad
    cmp  w11, #255              // end
    b.eq 45f
    cmp  w10, w9
    b.hs 45f
    ldrb w12, [x26, x10]        // opt_len
    add  w10, w10, #1
    add  w13, w10, w12
    cmp  w13, w9
    b.hi 45f

    cmp  w11, #53
    b.ne 42f
    cmp  w12, #1
    b.lo 44f
    ldrb w14, [x26, x10]
    str  w14, [sp, #88]
    b    44f
42: cmp  w11, #1
    b.ne 43f
    cmp  w12, #4
    b.lo 44f
    stp  x9, x10, [sp, #112]
    str  x13, [sp, #128]
    add  x0, x26, x10
    bl   read_be32
    str  w0, [sp, #92]
    ldp  x9, x10, [sp, #112]
    ldr  x13, [sp, #128]
    b    44f
43: cmp  w11, #3
    b.ne 435f
    cmp  w12, #4
    b.lo 44f
    stp  x9, x10, [sp, #112]
    str  x13, [sp, #128]
    add  x0, x26, x10
    bl   read_be32
    str  w0, [sp, #96]
    ldp  x9, x10, [sp, #112]
    ldr  x13, [sp, #128]
    b    44f
435:cmp  w11, #54
    b.ne 44f
    cmp  w12, #4
    b.lo 44f
    stp  x9, x10, [sp, #112]
    str  x13, [sp, #128]
    add  x0, x26, x10
    bl   read_be32
    str  w0, [sp, #100]
    ldp  x9, x10, [sp, #112]
    ldr  x13, [sp, #128]
44: mov  w10, w13
    b    41b

45: ldr  w0, [x19, #ST_DHCP_STATE]
    ldr  w1, [sp, #88]          // msg_type
    ldr  w2, [sp, #80]          // pkt_xid
    ldr  w3, [x19, #ST_DHCP_XID]
    invoke dhcp_decide
    cmp  x0, #2
    b.eq 46f                    // send DHCPREQUEST
    cmp  x0, #3
    b.eq 47f                    // commit lease (BOUND)
    b    99f

46: ldr  w9, [sp, #84]
    cbz  w9, 99f
    str  w9, [x19, #ST_OFFER_IP]
    ldr  w9, [sp, #100]
    cbz  w9, 461f
    str  w9, [x19, #ST_DHCP_SERVER_IP]
461:ldr  w9, [sp, #92]
    cbz  w9, 462f
    str  w9, [x19, #ST_SUBNET_MASK]
462:ldr  w9, [sp, #96]
    cbz  w9, 463f
    str  w9, [x19, #ST_GW_IP]
463:mov  w9, #2
    str  w9, [x19, #ST_DHCP_STATE]
    mov  w0, #3                 // DHCPREQUEST
    bl   send_dhcp
    b    99f

47: ldr  w9, [sp, #84]
    cbz  w9, 99f
    str  w9, [x19, #ST_OUR_IP]
    ldr  w9, [sp, #92]
    cbz  w9, 471f
    str  w9, [x19, #ST_SUBNET_MASK]
471:ldr  w9, [sp, #96]
    cbz  w9, 472f
    str  w9, [x19, #ST_GW_IP]
472:mov  w9, #3
    str  w9, [x19, #ST_DHCP_STATE]
    mov  x0, x21
    mov  x1, #3                 // dhcp ok event
    mov  x2, #1
    invoke os_boot_advance
    mov  x21, x0
    b    99f

// --- TCP Handler (:80 Server + IMDSv2 Client) ---
50: sub  w25, w28, w27          // tcp_seg_len
    cmp  w25, #20
    b.lo 99f
    add  x26, x24, x27          // TCP header
    ldrb w9, [x26, #12]
    lsr  w9, w9, #4
    lsl  w9, w9, #2             // tcp_hdr_bytes
    cmp  w9, #20
    b.lo 99f
    cmp  w25, w9
    b.lo 99f
    sub  w27, w25, w9           // tcp_payload_len
    add  x28, x26, x9           // tcp_payload_ptr
    str  w27, [sp, #80]

    mov  x0, x26
    bl   read_be16
    str  w0, [sp, #84]          // sport
    add  x0, x26, #2
    bl   read_be16
    str  w0, [sp, #88]          // dport
    add  x0, x26, #4
    bl   read_be32
    str  w0, [sp, #92]          // seg_seq
    add  x0, x26, #8
    bl   read_be32
    str  w0, [sp, #96]          // seg_ack
    ldrb w9, [x26, #13]
    str  w9, [sp, #100]         // tcp_flags

    // Check if this is an IMDSv2 client response (src_ip == 0xA9FEA9FE and dport == ST_IMDS_SPORT)
    ldr  w9, [sp, #76]          // src_ip
    movz w10, #0xa9fe
    movk w10, #0xa9fe, lsl #16
    cmp  w9, w10
    b.ne 60f
    ldr  w9, [x19, #ST_IMDS_SPORT]
    ldr  w10, [sp, #88]
    cmp  w9, w10
    b.ne 60f
    bl   imds_tcp_rx
    b    99f

// --- TCP Port 80 Beacon Server (8 concurrent slots, verified by BAIFAI bf_tcp_server_decide) ---
60: ldr  w9, [sp, #88]          // dport
    cmp  w9, #80
    cset w24, eq                // port_ok (0 or 1)
    cbnz w24, 61f
    // Non-80 port: send RST unless incoming already has RST
    ldr  w9, [sp, #100]
    tbnz w9, #2, 99f
    ldr  w0, [sp, #76]
    mov  w1, w9
    ldr  w1, [sp, #88]          // sport = our dport
    ldr  w2, [sp, #84]          // dport = peer sport
    ldr  w3, [sp, #96]          // seq = seg_ack
    ldr  w4, [sp, #92]
    add  w4, w4, #1
    mov  w5, #20                // RST | ACK
    mov  x6, #0
    mov  w7, #0
    bl   send_tcp_segment
    b    99f

61: // Lookup existing slot matching (src_ip, sport)
    ldr  w9, [sp, #76]          // peer_ip
    ldr  w10, [sp, #84]         // peer_port
    mov  x12, #ST_TCP_TABLE
    add  x11, x19, x12
    mov  x25, #0                // matched slot ptr
    mov  x26, #0                // matched slot idx
    mov  x12, #0
62: add  x13, x11, x12, lsl #6
    ldr  w14, [x13, #TCS_STATE]
    cbz  w14, 63f
    ldr  w15, [x13, #TCS_PEER_IP]
    cmp  w15, w9
    b.ne 63f
    ldr  w15, [x13, #TCS_PEER_PORT]
    cmp  w15, w10
    b.ne 63f
    mov  x25, x13
    mov  x26, x12
    b    65f
63: add  x12, x12, #1
    cmp  x12, #TCP_MAX_SLOTS
    b.lo 62b

    // No existing slot: if SYN, allocate free or oldest LRU slot!
    ldr  w14, [sp, #100]        // flags
    tbz  w14, #1, 64f           // not SYN -> let bf_tcp_server_decide emit RST from state 0
    mov  x12, #0
    mov  x25, x11               // fallback slot 0
    mov  x26, #0
    mov  x16, #-1               // oldest tick
631:add  x13, x11, x12, lsl #6
    ldr  w14, [x13, #TCS_STATE]
    cbnz w14, 632f
    mov  x25, x13
    mov  x26, x12
    b    633f
632:ldr  x17, [x13, #TCS_LAST_TICK]
    cmp  x17, x16
    b.hs 634f
    mov  x16, x17
    mov  x25, x13
    mov  x26, x12
634:add  x12, x12, #1
    cmp  x12, #TCP_MAX_SLOTS
    b.lo 631b
633:// Initialize fresh slot for incoming SYN
    stp  xzr, xzr, [x25, #0]
    stp  xzr, xzr, [x25, #16]
    stp  xzr, xzr, [x25, #32]
    stp  xzr, xzr, [x25, #48]
    str  w9, [x25, #TCS_PEER_IP]
    str  w10, [x25, #TCS_PEER_PORT]
    b    65f

64: // Unmatched non-SYN on port 80: send RST if !RST
    tbnz w14, #2, 99f
    ldr  w0, [sp, #76]
    mov  w1, #80
    ldr  w2, [sp, #84]
    ldr  w3, [sp, #96]
    ldr  w4, [sp, #92]
    mov  w5, #4                 // RST
    mov  x6, #0
    mov  w7, #0
    bl   send_tcp_segment
    b    99f

65: // Touch LRU timestamp and invoke verified BAIFAI bf_tcp_server_decide!
    mrs  x9, cntpct_el0
    str  x9, [x25, #TCS_LAST_TICK]

    ldr  w9, [x25, #TCS_STATE]
    ldr  w10, [sp, #100]        // flags
    orr  w0, w9, w10, lsl #8
    orr  w0, w0, #0x10000       // port_ok = 1
    ldr  w1, [sp, #92]          // seg_seq
    ldr  w2, [x25, #TCS_RCV_NXT]
    ldr  w3, [sp, #80]          // payload_len
    invoke tcp_server_decide

    and  w9, w0, #0xff          // next_state
    ubfx w10, w0, #8, #8        // tx_action (0=NONE 1=RST 2=SYN_ACK 3=ACK 4=HTTP_EVAL 5=FIN_ACK)
    str  w9, [x25, #TCS_STATE]

    cmp  w10, #2
    b.eq 70f                    // TX_SYN_ACK
    cmp  w10, #3
    b.eq 71f                    // TX_ACK_ONLY
    cmp  w10, #4
    b.eq 72f                    // TX_HTTP_EVAL
    cmp  w10, #5
    b.eq 75f                    // TX_FIN_ACK
    cmp  w10, #1
    b.ne 99f
    // TX_RST
    str  wzr, [x25, #TCS_STATE]
    ldr  w0, [x25, #TCS_PEER_IP]
    mov  w1, #80
    ldr  w2, [x25, #TCS_PEER_PORT]
    ldr  w3, [sp, #96]
    ldr  w4, [sp, #92]
    mov  w5, #4
    mov  x6, #0
    mov  w7, #0
    bl   send_tcp_segment
    b    99f

70: // SYN_ACK: generate ISS, set RCV_NXT = seg_seq + 1, SND_NXT = ISS + 1
    mrs  x9, cntpct_el0
    movz w10, #0x4941
    movk w10, #0x4241, lsl #16
    eor  w3, w10, w9            // iss
    add  w11, w3, #1
    str  w11, [x25, #TCS_SND_UNA]
    str  w11, [x25, #TCS_SND_NXT]
    ldr  w4, [sp, #92]
    add  w4, w4, #1
    str  w4, [x25, #TCS_RCV_NXT]
    str  wzr, [x25, #TCS_RX_LEN]
    str  wzr, [x25, #TCS_TX_LEN]

    ldr  w0, [x25, #TCS_PEER_IP]
    mov  w1, #80
    ldr  w2, [x25, #TCS_PEER_PORT]
    mov  w5, #18                // SYN | ACK
    mov  x6, #0
    mov  w7, #0
    bl   send_tcp_segment
    b    99f

71: // TX_ACK_ONLY (or retransmit check if peer sent dup-ACK while we are in CLOSING with TX data!)
    ldr  w0, [x25, #TCS_PEER_IP]
    mov  w1, #80
    ldr  w2, [x25, #TCS_PEER_PORT]
    ldr  w3, [x25, #TCS_SND_NXT]
    ldr  w4, [x25, #TCS_RCV_NXT]
    mov  w5, #16                // ACK
    mov  x6, #0
    mov  w7, #0
    bl   send_tcp_segment
    b    99f

72: // TX_HTTP_EVAL: append incoming TCP payload to slot's 64 KiB RX buffer
    ldr  x11, [x19, #ST_WS_BASE]
    add  x11, x11, #WS_HTTP_RX_OFF
    add  x11, x11, x26, lsl #16 // 64 KiB per slot
    ldr  w12, [x25, #TCS_RX_LEN]
    ldr  w13, [sp, #80]         // payload_len
    // Advance RCV_NXT by payload_len (+ 1 if FIN also set on request segment)
    ldr  w14, [x25, #TCS_RCV_NXT]
    add  w14, w14, w13
    ldr  w15, [sp, #100]
    and  w15, w15, #1           // FIN bit
    add  w14, w14, w15
    str  w14, [x25, #TCS_RCV_NXT]

    // Clamp copy to 65520B max buffer
    add  w15, w12, w13
    mov  w16, #65520
    cmp  w15, w16
    b.hi 725f
    mov  w16, #0
721:cmp  w16, w13
    b.hs 722f
    ldrb w17, [x28, x16]
    add  w0, w12, w16
    strb w17, [x11, x0]
    add  w16, w16, #1
    b    721b
722:strb wzr, [x11, x15]        // NUL-terminate for safe scanning
    str  w15, [x25, #TCS_RX_LEN]
    b    726f
725:mov  w15, #65521
    str  w15, [x25, #TCS_RX_LEN]

726:// Check if complete HTTP/1.1 request (headers + Content-Length body) has arrived!
    mov  x0, x11
    mov  w1, w15
    bl   http_check_complete
    cbnz x0, 73f
    // Incomplete multi-segment upload: keep state = ESTABLISHED (2), ACK received bytes so far!
    mov  w9, #2
    str  w9, [x25, #TCS_STATE]
    b    71b

73: // Complete HTTP/MCP request received! Invoke BAIFAI Beacon + AI Configurator!
    ldr  x11, [x19, #ST_WS_BASE]
    add  x0, x11, #WS_HTTP_RX_OFF
    add  x0, x0, x26, lsl #16   // req_ptr
    ldr  w1, [x25, #TCS_RX_LEN] // req_len
    add  x2, x11, #WS_HTTP_TX_OFF // out_ptr
    bl   beacon_handle_http
    // x0 = response total byte length in WS_HTTP_TX_OFF

    mov  w27, w0                // total response bytes
    ldr  x11, [x19, #ST_WS_BASE]
    add  x28, x11, #WS_HTTP_TX_OFF
    mov  w24, #0                // offset sent

731:sub  w9, w27, w24           // remaining
    mov  w10, #1360
    cmp  w9, w10
    csel w7, w9, w10, ls        // chunk_len = min(rem, 1360)
    add  w11, w24, w7
    cmp  w11, w27
    mov  w5, #24                // PSH | ACK
    mov  w12, #25               // FIN | PSH | ACK on final segment
    csel w5, w12, w5, hs

    ldr  w0, [x25, #TCS_PEER_IP]
    mov  w1, #80
    ldr  w2, [x25, #TCS_PEER_PORT]
    ldr  w3, [x25, #TCS_SND_NXT]
    ldr  w4, [x25, #TCS_RCV_NXT]
    add  x6, x28, x24
    str  w7, [sp, #104]
    str  w5, [sp, #108]
    bl   send_tcp_segment
    ldr  w7, [sp, #104]
    ldr  w5, [sp, #108]

    ldr  w3, [x25, #TCS_SND_NXT]
    add  w3, w3, w7
    and  w9, w5, #1             // +1 sequence space for FIN
    add  w3, w3, w9
    str  w3, [x25, #TCS_SND_NXT]
    add  w24, w24, w7
    cmp  w24, w27
    b.lo 731b

    // Reset RX buffer and mark slot free/closing
    str  wzr, [x25, #TCS_RX_LEN]
    str  wzr, [x25, #TCS_STATE]
    b    99f

75: // TX_FIN_ACK: peer closed cleanly
    ldr  w4, [x25, #TCS_RCV_NXT]
    add  w4, w4, #1
    str  w4, [x25, #TCS_RCV_NXT]
    ldr  w0, [x25, #TCS_PEER_IP]
    mov  w1, #80
    ldr  w2, [x25, #TCS_PEER_PORT]
    ldr  w3, [x25, #TCS_SND_NXT]
    mov  w5, #17                // FIN | ACK
    mov  x6, #0
    mov  w7, #0
    bl   send_tcp_segment
    str  wzr, [x25, #TCS_STATE]
    b    99f

99: ldr  x28, [sp, #64]
    ldp  x26, x27, [sp, #48]
    ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp, #0]
    add  sp, sp, #1600
    ret

// ============================================================================
// AWS Nitro IMDSv2 Boot Client (169.254.169.254:80, verified by bf_tcp_imds_decide)
// ============================================================================

imds_tcp_rx:
    stp  x29, x30, [sp, #-48]!
    stp  x22, x23, [sp, #16]

    ldr  w9, [x19, #ST_IMDS_CONN_ST]
    cbz  w9, 9f
    ldr  w10, [sp, #(48 + 100)] // tcp_flags from caller frame
    orr  w0, w9, w10, lsl #8
    ldr  w1, [sp, #(48 + 92)]   // seg_seq
    ldr  w2, [x19, #ST_IMDS_RCV_NXT]
    ldr  w3, [sp, #(48 + 80)]   // payload_len

    // On SYN|ACK in SYN_SENT (state 1), seed RCV_NXT = seg_seq + 1 first
    cmp  w9, #1
    b.ne 1f
    mov  w12, #18
    and  w11, w10, w12
    cmp  w11, #18
    b.ne 1f
    add  w12, w1, #1
    str  w12, [x19, #ST_IMDS_RCV_NXT]
    mov  w2, w1
1:  invoke tcp_imds_decide
    and  w9, w0, #0xff          // next_state
    ubfx w10, w0, #8, #8        // action: 1=SEND_REQ 2=CONSUME 3=DONE_CLOSE 4=ABORT
    str  w9, [x19, #ST_IMDS_CONN_ST]

    cmp  w10, #1
    b.eq 2f
    cmp  w10, #2
    b.eq 3f
    cmp  w10, #3
    b.eq 3f
    cmp  w10, #4
    b.ne 9f
    mov  w9, #3
    str  w9, [x19, #ST_IMDS_CONN_ST]
    b    9f

2:  // Complete 3-way handshake with bare ACK, then send HTTP request for ST_IMDS_STEP
    movz w0, #0xa9fe
    movk w0, #0xa9fe, lsl #16
    ldr  w1, [x19, #ST_IMDS_SPORT]
    mov  w2, #80
    ldr  w3, [x19, #ST_IMDS_SND_NXT]
    ldr  w4, [x19, #ST_IMDS_RCV_NXT]
    mov  w5, #16                // ACK
    mov  x6, #0
    mov  w7, #0
    bl   send_tcp_segment
    bl   imds_send_http_req
    b    9f

3:  // Append payload bytes into ST_IMDS_BUF (max 4080B)
    str  w10, [sp, #32]         // save action (2 or 3)
    ldr  w11, [sp, #(48 + 80)]  // payload_len
    ldr  w12, [x19, #ST_IMDS_RCV_NXT]
    add  w12, w12, w11
    ldr  w13, [sp, #(48 + 100)]
    and  w13, w13, #1           // FIN bit
    add  w12, w12, w13
    str  w12, [x19, #ST_IMDS_RCV_NXT]

    ldr  w14, [x19, #ST_IMDS_RX_LEN]
    add  x15, x19, #ST_IMDS_BUF
    mov  w16, #0
31: cmp  w16, w11
    b.hs 32f
    add  w17, w14, w16
    cmp  w17, #4080
    b.hs 32f
    ldrb w0, [x28, x16]
    strb w0, [x15, x17]
    add  w16, w16, #1
    b    31b
32: add  w14, w14, w16
    str  w14, [x19, #ST_IMDS_RX_LEN]
    strb wzr, [x15, x14]

    // ACK (and FIN|ACK when server FIN arrives: action == 3)
    ldr  w10, [sp, #32]
    movz w0, #0xa9fe
    movk w0, #0xa9fe, lsl #16
    ldr  w1, [x19, #ST_IMDS_SPORT]
    mov  w2, #80
    ldr  w3, [x19, #ST_IMDS_SND_NXT]
    ldr  w4, [x19, #ST_IMDS_RCV_NXT]
    mov  w5, #16
    mov  w11, #17
    cmp  w10, #3
    csel w5, w11, w5, eq
    mov  x6, #0
    mov  w7, #0
    bl   send_tcp_segment
    ldr  w10, [sp, #32]
    cmp  w10, #3
    b.ne 9f
    mov  w9, #3
    str  w9, [x19, #ST_IMDS_CONN_ST]

9:  ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

imds_send_http_req:
    sub  sp, sp, #544
    stp  x29, x30, [sp, #0]
    add  x10, sp, #32           // 512B request assembly buffer
    ldr  w9, [x19, #ST_IMDS_STEP]
    cmp  w9, #1
    b.ne 1f
    addr x1, str_imds_put_tok
    mov  x0, x10
    bl   buf_puts
    b    4f
1:  cmp  w9, #2
    b.ne 2f
    addr x1, str_imds_get_iid
    b    3f
2:  addr x1, str_imds_get_ud
3:  mov  x0, x10
    bl   buf_puts
    // Append IMDSv2 token + "\r\nConnection: close\r\n\r\n"
    add  x1, x19, #ST_IMDS_TOK_STR
    ldr  w2, [x19, #ST_IMDS_TOK_LEN]
    bl   buf_putn
    addr x1, str_imds_tail
    bl   buf_puts

4:  add  x6, sp, #32
    sub  x7, x0, x6             // req_len
    movz w0, #0xa9fe
    movk w0, #0xa9fe, lsl #16
    ldr  w1, [x19, #ST_IMDS_SPORT]
    mov  w2, #80
    ldr  w3, [x19, #ST_IMDS_SND_NXT]
    add  w9, w3, w7
    str  w9, [x19, #ST_IMDS_SND_NXT]
    ldr  w4, [x19, #ST_IMDS_RCV_NXT]
    mov  w5, #24                // PSH | ACK
    bl   send_tcp_segment
    ldp  x29, x30, [sp, #0]
    add  sp, sp, #544
    ret

// Execute one IMDSv2 HTTP transaction (w0 = step 1, 2, or 3) with bounded polling timeout.
// Output: x0 = HTTP status (e.g. 200, 404, or 0 on timeout), x1 = body_ptr, w2 = body_len
imds_run_step:
    stp  x29, x30, [sp, #-48]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]
    mov  w24, w0                // step (1, 2, or 3)
    mov  w25, #0                // attempt 0..4 (up to 5 attempts)

0:  str  w24, [x19, #ST_IMDS_STEP]
    mov  w10, #49151
    add  w9, w24, w10
    add  w9, w9, w25, lsl #3    // unique ephemeral port per retry
    str  w9, [x19, #ST_IMDS_SPORT]
    mov  w10, #1
    str  w10, [x19, #ST_IMDS_CONN_ST]
    str  wzr, [x19, #ST_IMDS_RX_LEN]
    mrs  x11, cntpct_el0
    mov  w10, #0x1357
    eor  w3, w11, w10
    add  w12, w3, #1
    str  w12, [x19, #ST_IMDS_SND_NXT]
    str  wzr, [x19, #ST_IMDS_RCV_NXT]

    // Send TCP SYN to 169.254.169.254:80
    movz w0, #0xa9fe
    movk w0, #0xa9fe, lsl #16
    mov  w1, w9
    mov  w2, #80
    mov  w4, #0
    mov  w5, #2                 // SYN
    mov  x6, #0
    mov  w7, #0
    bl   send_tcp_segment

    mov  w22, #1600             // up to ~800 ms per attempt
1:  bl   ena_poll_rx
    cbz  w1, 2f
    bl   net_rx_packet
    bl   ena_refill_rx
    ldr  w9, [x19, #ST_IMDS_CONN_ST]
    cmp  w9, #3
    b.eq 3f
    b    1b
2:  ldr  w9, [x19, #ST_IMDS_CONN_ST]
    cmp  w9, #3
    b.eq 3f
    mov  w0, #500
    bl   delay_us
    subs w22, w22, #1
    b.ne 1b
    b    8f

3:  str  wzr, [x19, #ST_IMDS_CONN_ST]
    // Parse HTTP status at ST_IMDS_BUF + 9 ("HTTP/1.1 200 ...") and locate "\r\n\r\n"
    add  x10, x19, #ST_IMDS_BUF
    ldr  w11, [x19, #ST_IMDS_RX_LEN]
    cmp  w11, #16
    b.lo 8f
    ldrb w12, [x10, #9]
    ldrb w13, [x10, #10]
    ldrb w14, [x10, #11]
    sub  w12, w12, #'0'
    sub  w13, w13, #'0'
    sub  w14, w14, #'0'
    mov  w15, #100
    mul  w12, w12, w15
    mov  w15, #10
    madd w12, w13, w15, w12
    add  w23, w12, w14          // status code

    // Retry with backoff if mandatory token (step 1) or instance-id (step 2) returned transient 503/non-200
    cmp  w23, #200
    b.eq 31f
    cmp  w24, #3
    b.ne 8f

31: mov  x0, x10
    mov  w1, w11
    bl   find_header_end
    cbz  x0, 8f
    add  x10, x19, #ST_IMDS_BUF
    ldr  w11, [x19, #ST_IMDS_RX_LEN]
    add  x1, x10, x0            // body_ptr
    sub  w2, w11, w0            // body_len
    cmp  w24, #3
    b.eq 32f
    cbz  w2, 8f                 // steps 1 & 2 require non-empty body!
32: mov  w0, w23
    b    9f
8:  str  wzr, [x19, #ST_IMDS_CONN_ST]
    add  w25, w25, #1
    cmp  w25, #24
    b.hs 81f
    movz w0, #0xd090            // 250,000 us = 250 ms backoff before retry (up to 6s total)
    movk w0, #0x0003, lsl #16
    bl   delay_us
    b    0b
81: mov  x0, #0
    mov  x1, #0
    mov  w2, #0
9:  ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

// Full boot-time network bring-up: DHCPv4 -> Gateway ARP -> AWS Nitro IMDSv2
net_boot_bringup:
    stp  x29, x30, [sp, #-64]!
    stp  x22, x23, [sp, #16]
    stp  x24, x25, [sp, #32]

    ldr  x9, [x19, #ST_ENA_REGS]
    cbz  x9, 9f

    // 1. DHCPv4 lease acquisition (retry DISCOVER up to 5 times)
    mrs  x9, cntpct_el0
    movz w10, #0x4649
    movk w10, #0x4241, lsl #16
    eor  w9, w9, w10
    str  w9, [x19, #ST_DHCP_XID]
    mov  w9, #1
    str  w9, [x19, #ST_DHCP_STATE]

    mov  w22, #5                // 5 attempts
1:  ldr  w9, [x19, #ST_DHCP_STATE]
    cmp  w9, #3
    b.eq 2f
    mov  w0, #1                 // DHCPDISCOVER
    cmp  w9, #2
    mov  w10, #3
    csel w0, w10, w0, eq
    bl   send_dhcp

    mov  w23, #1000             // 500 ms listen window per retry
11: bl   ena_poll_rx
    cbz  w1, 12f
    bl   net_rx_packet
    bl   ena_refill_rx
    ldr  w9, [x19, #ST_DHCP_STATE]
    cmp  w9, #3
    b.eq 2f
    b    11b
12: mov  w0, #500
    bl   delay_us
    subs w23, w23, #1
    b.ne 11b
    subs w22, w22, #1
    b.ne 1b
    b    9f

2:  // 2. Resolve VPC Gateway MAC via ARP
    mov  w22, #5
21: ldr  w9, [x19, #ST_GW_MAC_VALID]
    cbnz w9, 3f
    ldr  w0, [x19, #ST_GW_IP]
    cbz  w0, 3f
    mov  x1, #0                 // broadcast
    mov  w2, #1                 // ARP Request
    bl   send_arp

    mov  w23, #600
22: bl   ena_poll_rx
    cbz  w1, 23f
    bl   net_rx_packet
    bl   ena_refill_rx
    ldr  w9, [x19, #ST_GW_MAC_VALID]
    cbnz w9, 3f
    b    22b
23: mov  w0, #500
    bl   delay_us
    subs w23, w23, #1
    b.ne 22b
    subs w22, w22, #1
    b.ne 21b

3:  mov  x0, x21
    mov  x1, #4                 // ARP stage complete
    ldr  w2, [x19, #ST_GW_MAC_VALID]
    invoke os_boot_advance
    mov  x21, x0

    // 3. AWS Nitro IMDSv2: PUT /latest/api/token
    mov  w0, #1
    bl   imds_run_step
    cmp  w0, #200
    b.ne 8f
    cmp  w2, #1
    b.lo 8f
    cmp  w2, #120
    mov  w9, #120
    csel w2, w2, w9, ls
    str  w2, [x19, #ST_IMDS_TOK_LEN]
    add  x9, x19, #ST_IMDS_TOK_STR
    mov  w10, #0
31: cmp  w10, w2
    b.hs 32f
    ldrb w11, [x1, x10]
    strb w11, [x9, x10]
    add  w10, w10, #1
    b    31b
32: strb wzr, [x9, x2]
    mov  x0, x21
    mov  x1, #5                 // imds_tok ok
    mov  x2, #1
    invoke os_boot_advance
    mov  x21, x0

    // 4. IMDSv2: GET /latest/meta-data/instance-id
    mov  w0, #2
    bl   imds_run_step
    cmp  w0, #200
    b.ne 8f
    // Trim whitespace/newlines from instance-id
33: cbz  w2, 8f
    sub  w9, w2, #1
    ldrb w10, [x1, x9]
    cmp  w10, #32
    b.hi 34f
    mov  w2, w9
    b    33b
34: cmp  w2, #38
    mov  w9, #38
    csel w2, w2, w9, ls
    str  w2, [x19, #ST_IID_LEN]
    add  x9, x19, #ST_IID_STR
    mov  w10, #0
35: cmp  w10, w2
    b.hs 36f
    ldrb w11, [x1, x10]
    strb w11, [x9, x10]
    add  w10, w10, #1
    b    35b
36: strb wzr, [x9, x2]

    // Unless NVMe already restored a rotated token (auth_mode == 3), install instance-id hash!
    ubfx x9, x21, #28, #4
    cmp  x9, #3
    b.eq 37f
    add  x0, x19, #ST_IID_STR
    mov  w1, w2
    bl   hash_token_128
    str  x0, [x19, #ST_TOK_LO]
    str  x1, [x19, #ST_TOK_HI]
    mov  w9, #1
    str  w9, [x19, #ST_AUTH_READY]
37: mov  x0, x21
    mov  x1, #6                 // imds_iid ok
    mov  x2, #1
    invoke os_boot_advance
    mov  x21, x0

    // 5. IMDSv2: GET /latest/user-data (optional BAIFAI_TOKEN=... override)
    mov  w0, #3
    bl   imds_run_step
    mov  x24, #0                // udata token applied flag
    cmp  w0, #200
    b.ne 7f
    ubfx x9, x21, #28, #4
    cmp  x9, #3                 // NVMe rotated token takes precedence over initial user-data
    b.eq 7f
    mov  x0, x1
    mov  w1, w2
    bl   apply_userdata_token
    mov  x24, x0
7:  mov  x0, x21
    mov  x1, #7                 // imds_udata done -> LIVE
    mov  x2, x24
    invoke os_boot_advance
    mov  x21, x0
    b    9f

8:  // Mark boot stage LIVE even if IMDS unavailable
    mov  x0, x21
    mov  x1, #5
    mov  x2, #0
    invoke os_boot_advance
    mov  x21, x0

9:  ldp  x24, x25, [sp, #32]
    ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #64
    ret

// Scan User-Data buffer (x0 = ptr, w1 = len) for "BAIFAI_TOKEN=" and install token digest if found.
// Returns x0 = 1 if installed, 0 otherwise.
apply_userdata_token:
    stp  x29, x30, [sp, #-32]!
    stp  x22, x23, [sp, #16]
    mov  x22, x0
    mov  w23, w1
    addr x2, str_baifai_tok_key
    mov  w3, #13                // len("BAIFAI_TOKEN=")
    bl   find_substr
    cbz  x0, 8f
    // x0 points right after "BAIFAI_TOKEN="
    add  x10, x22, x23          // end of buffer
    mov  x11, x0
1:  cmp  x11, x10
    b.hs 2f
    ldrb w12, [x11]
    cmp  w12, #32
    b.ls 2f
    cmp  w12, #'"'
    b.eq 2f
    cmp  w12, #'\''
    b.eq 2f
    add  x11, x11, #1
    b    1b
2:  sub  x1, x11, x0
    cmp  x1, #4                 // require >= 4 char token
    b.lo 8f
    bl   hash_token_128
    str  x0, [x19, #ST_TOK_LO]
    str  x1, [x19, #ST_TOK_HI]
    mov  w9, #1
    str  w9, [x19, #ST_AUTH_READY]
    mov  x0, #1
    b    9f
8:  mov  x0, #0
9:  ldp  x22, x23, [sp, #16]
    ldp  x29, x30, [sp], #32
    ret
