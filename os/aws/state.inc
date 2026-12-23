// ============================================================================
// Workspace (16 MiB) & Control Block Offsets for BAIFAI OS AWS-ARM64
// Global registers preserved across all BAIFAI generated calls:
//   x19 = STATE base (WS + WS_STATE_OFF)
//   x20 = Rebuilt BAIFAI code delta (stage2 - kernel_begin)
//   x21 = BAIFAI 64-bit OS Executive State word
// ============================================================================

.equ WS_PAGES,          4096            // 16 MiB (4096 * 4 KiB)
.equ WS_BYTES,          0x01000000
.equ WS_STACK_TOP,      0x00040000      // 256 KiB bare-metal stack
.equ WS_STAGE1_OFF,     0x00040000      // 256 KiB BAIFAI Gen-1 code bank
.equ WS_STAGE2_OFF,     0x00080000      // 256 KiB BAIFAI Gen-2 code bank
.equ WS_STATE_OFF,      0x000C0000      // 64 KiB OS Control Block (x19)
.equ WS_NVME_OFF,       0x000D0000      // 64 KiB NVMe DMA queues + page buf
.equ WS_ENA_OFF,        0x000E0000      // 128 KiB ENA DMA queues + pkt bufs
.equ WS_HTTP_RX_OFF,    0x00100000      // 8 * 64 KiB = 512 KiB per-conn RX bufs
.equ WS_HTTP_TX_OFF,    0x00180000      // 512 KiB HTTP/MCP response scratch
.equ WS_LIVE_BANK_OFF,  0x00200000      // 2 MiB Live Beacon Website Bank
.equ WS_STAGE_BANK_OFF, 0x00400000      // 2 MiB Staged AI Config Bank
.equ WS_SCRATCH_BANK,   0x00600000      // 2 MiB NVMe readback verification bank
.equ BANK_MAX_BYTES,    0x001C3080      // 12416B header/dir + 1,835,008B arena

// NVMe DMA Sub-Offsets (relative to WS + WS_NVME_OFF)
.equ NVME_ASQ_OFF,      0x0000
.equ NVME_ACQ_OFF,      0x1000
.equ NVME_IOSQ_OFF,     0x2000
.equ NVME_IOCQ_OFF,     0x3000
.equ NVME_DMA_OFF,      0x4000          // 4 KiB page-aligned PRP1 bounce page

// Persistent Disk Partition 2 LBAs (512-byte logical sectors on EBS root disk)
// Partition 1 (ESP FAT32): LBA 2048 .. 131071 (63 MiB, >126k clusters strict FAT32)
// Partition 2 (BAIFAI Persistent Store): LBA 131072 .. 204766 (36 MiB)
//   Bank A: LBA 0x20000 (131072, 2 MiB)
//   Bank B: LBA 0x30000 (196608, 2 MiB)
.equ NVME_BANK_A_LBA,   0x20000
.equ NVME_BANK_B_LBA,   0x30000

// ENA DMA Sub-Offsets (relative to WS + WS_ENA_OFF)
.equ ENA_AQ_OFF,        0x0000          // 16 * 64B = 1024B
.equ ENA_ACQ_OFF,       0x1000          // 16 * 64B = 1024B
.equ ENA_AENQ_OFF,      0x2000          // 16 * 64B = 1024B
.equ ENA_HOST_OFF,      0x3000          // 4 KiB host_info (+0xE00 LLQ bounce, +0xF00 MMIO resp)
.equ ENA_LLQ_BOUNCE,    0x3E00
.equ ENA_MMIO_RESP,     0x3F00
.equ ENA_TX_CQ_OFF,     0x4000          // 32 * 8B
.equ ENA_TX_SQ_OFF,     0x5000          // 32 * 16B
.equ ENA_RX_CQ_OFF,     0x6000          // 32 * 16B
.equ ENA_RX_SQ_OFF,     0x7000          // 32 * 16B
.equ ENA_RX_BUFS_OFF,   0x8000          // 32 * 2048B = 64 KiB
.equ ENA_TX_BUFS_OFF,   0x18000         // 16 * 2048B = 32 KiB
.equ ENA_Q_DEPTH,       32
.equ ENA_AQ_DEPTH,      16

// STATE Control Block Fields (offsets from x19)
.equ ST_WS_BASE,        0x0000          // u64 physical base of 16 MiB workspace
.equ ST_UART_BASE,      0x0008          // u64 PL011 MMIO base (from ACPI SPCR)
.equ ST_ENA_REGS,       0x0010          // u64 ENA BAR0 MMIO base
.equ ST_ENA_MEM,        0x0018          // u64 ENA BAR2 LLQ MMIO base (0 if none)
.equ ST_NVME_REGS,      0x0020          // u64 NVMe BAR0 MMIO base
.equ ST_TIMER_HZ,       0x0028          // u64 ARM generic timer cntfrq_el0
.equ ST_BOOT_TICKS,     0x0030          // u64 cntpct_el0 at bare-metal entry
.equ ST_ENA_BDF,        0x0038          // u32 PCI Bus:Dev.Fn
.equ ST_ENA_READLESS,   0x003C          // u32 1 if MMIO readless active
.equ ST_ENA_MMIO_SEQ,   0x0040          // u32 readless seq counter
.equ ST_ENA_AQ_PROD,    0x0044          // u32 Admin SQ producer
.equ ST_ENA_AQ_PHASE,   0x0048          // u32 Admin SQ phase (init 1)
.equ ST_ENA_ACQ_CONS,   0x004C          // u32 Admin CQ consumer
.equ ST_ENA_ACQ_PHASE,  0x0050          // u32 Admin CQ phase (init 1)
.equ ST_ENA_TX_DB,      0x0054          // u32 TX SQ doorbell BAR0 offset
.equ ST_ENA_RX_DB,      0x0058          // u32 RX SQ doorbell BAR0 offset
.equ ST_ENA_TX_LLQ_OFF, 0x005C          // u32 LLQ BAR2 offset
.equ ST_ENA_USE_LLQ,    0x0060          // u32 1 if TX uses LLQ BAR2
.equ ST_ENA_TX_PROD,    0x0064          // u32 TX SQ tail
.equ ST_ENA_TX_PHASE,   0x0068          // u32 TX SQ phase (init 1)
.equ ST_ENA_TX_CONS,    0x006C          // u32 TX CQ head
.equ ST_ENA_TX_CPHASE,  0x0070          // u32 TX CQ phase (init 1)
.equ ST_ENA_RX_PROD,    0x0074          // u32 RX SQ tail
.equ ST_ENA_RX_PHASE,   0x0078          // u32 RX SQ phase (init 1)
.equ ST_ENA_RX_CONS,    0x007C          // u32 RX CQ head
.equ ST_ENA_RX_CPHASE,  0x0080          // u32 RX CQ phase (init 1)
.equ ST_ENA_MTU,        0x0084          // u32 max frame size
.equ ST_UART_KIND,      0x0088          // u32 1=PL011/SBSA, 2=NS16550
.equ ST_UART_STRIDE,    0x008C          // u32 register stride in bytes (1 or 4)

.equ ST_NVME_DSTRD,     0x0090          // u32 doorbell stride bytes (4 << dstrd)
.equ ST_NVME_LBA_SHIFT, 0x0094          // u32 log2 sector bytes (9=512B, 12=4096B)
.equ ST_NVME_ASQ_TAIL,  0x0098          // u32
.equ ST_NVME_ACQ_HEAD,  0x009C          // u32
.equ ST_NVME_ACQ_PHASE, 0x00A0          // u32 (init 1)
.equ ST_NVME_SQ_TAIL,   0x00A4          // u32
.equ ST_NVME_CQ_HEAD,   0x00A8          // u32
.equ ST_NVME_CQ_PHASE,  0x00AC          // u32 (init 1)
.equ ST_NVME_CID,       0x00B0          // u32 command id counter
.equ ST_NVME_ACTIVE_BK, 0x00B4          // u32 0=default, 1=Bank A, 2=Bank B
.equ ST_NVME_READY,     0x00B8          // u32 1 if NVMe operational
.equ ST_NVME_COMMITS,   0x00BC          // u32 commit counter

// Network Identity & Protocol State (IPs stored in host u32 = big-endian IPv4 value!
// e.g. 169.254.169.254 = 0xA9FEA9FE, matching network order comparisons cleanly)
.equ ST_OUR_MAC48,      0x00C0          // u64 low 48 bits: mac[0]<<40 | ... | mac[5]
.equ ST_OUR_MAC_BYTES,  0x00C8          // 6 raw MAC bytes + 2 pad
.equ ST_GW_MAC_BYTES,   0x00D0          // 6 raw gateway MAC bytes + 2 pad
.equ ST_GW_MAC_VALID,   0x00D8          // u32 1 when gateway ARP resolved
.equ ST_DHCP_STATE,     0x00DC          // u32 1=SELECTING 2=REQUESTING 3=BOUND
.equ ST_OUR_IP,         0x00E0          // u32 host-order IPv4 (e.g. 0xAC1F000A)
.equ ST_SUBNET_MASK,    0x00E4          // u32 host-order mask
.equ ST_GW_IP,          0x00E8          // u32 host-order gateway IPv4
.equ ST_DHCP_SERVER_IP, 0x00EC          // u32 host-order DHCP server IPv4
.equ ST_OFFER_IP,       0x00F0          // u32 offered IPv4 during DHCP
.equ ST_DHCP_XID,       0x00F4          // u32 DHCP transaction ID
.equ ST_IP_ID,          0x00F8          // u32 IPv4 identification counter
.equ ST_RX_PKTS,        0x0100          // u64 total packets received
.equ ST_TX_PKTS,        0x0108          // u64 total packets transmitted
.equ ST_HTTP_REQS,      0x0110          // u64 total HTTP/MCP requests served

// Auth & IMDSv2 State
.equ ST_AUTH_READY,     0x0118          // u32 1 when bearer token digest initialized
.equ ST_TOK_LO,         0x0120          // u64 expected bearer token FNV hash1
.equ ST_TOK_HI,         0x0128          // u64 expected bearer token FNV hash2
.equ ST_IID_LEN,        0x0130          // u32 instance-id string length
.equ ST_IID_STR,        0x0138          // 40B ASCII instance-id (e.g. "i-0123456789abcdef0")
.equ ST_IMDS_TOK_LEN,   0x0160          // u32 IMDSv2 session token length
.equ ST_IMDS_TOK_STR,   0x0168          // 128B IMDSv2 token buffer

// Outbound IMDSv2 TCP Client Connection Slot (0x0200 .. 0x0240)
.equ ST_IMDS_CONN_ST,   0x0200          // u32 0=IDLE 1=SYN_SENT 2=ESTAB 3=DONE
.equ ST_IMDS_SPORT,     0x0204          // u32 local ephemeral port
.equ ST_IMDS_SND_NXT,   0x0208          // u32
.equ ST_IMDS_RCV_NXT,   0x020C          // u32
.equ ST_IMDS_RX_LEN,    0x0210          // u32 bytes accumulated in IMDS response buf
.equ ST_IMDS_STEP,      0x0214          // u32 1=PUT_TOKEN 2=GET_IID 3=GET_USERDATA 4=DONE
.equ ST_IMDS_BUF,       0x0400          // 4 KiB IMDS HTTP response buffer (0x0400..0x1400)

// 8 Concurrent Server TCP :80 Connection Slots at 0x1400 (each 64 bytes = 0x40)
// Slot i (0..7) base = x19 + 0x1400 + i*64, RX buffer = WS + WS_HTTP_RX_OFF + i*65536
.equ ST_TCP_TABLE,      0x1400
.equ TCP_SLOT_SIZE,     64
.equ TCP_MAX_SLOTS,     8
.equ TCS_STATE,         0x00            // u32 0=FREE 1=SYN_RCVD 2=ESTAB 3=CLOSING
.equ TCS_PEER_IP,       0x04            // u32 host-order peer IPv4
.equ TCS_PEER_PORT,     0x08            // u32 peer TCP port
.equ TCS_SND_UNA,       0x0C            // u32 sequence at start of TX response
.equ TCS_SND_NXT,       0x10            // u32 next sequence to send
.equ TCS_RCV_NXT,       0x14            // u32 next expected peer sequence
.equ TCS_RX_LEN,        0x18            // u32 accumulated HTTP request bytes (0..65535)
.equ TCS_TX_LEN,        0x1C            // u32 total HTTP response bytes to send
.equ TCS_TX_SENT,       0x20            // u32 HTTP response bytes transmitted so far
.equ TCS_LAST_TICK,     0x28            // u64 cntpct_el0 timestamp for LRU eviction
.equ TCS_TX_BUF_PTR,    0x30            // u64 pointer to response bytes for retransmit

// UEFI Scratch Area during efi_main (0x2000 .. 0x3000)
.equ ST_EFI_HANDLE,     0x2000
.equ ST_EFI_SYSTAB,     0x2008
.equ ST_EFI_BS,         0x2010

// PC-relative address helper (zero relocations at any 4 KiB-aligned UEFI load base)
.macro addr reg, sym
    adrp \reg, \sym
    add  \reg, \reg, :lo12:\sym
.endm

// Invoke a verified BAIFAI function (from Generation 2 once x20 delta is installed)
.macro invoke symbol
    adrp x12, bf_\symbol
    add  x12, x12, :lo12:bf_\symbol
    add  x12, x12, x20
    blr  x12
.endm
