// ============================================================================
// BAIFAI OS + Beacon for AWS Graviton (ARM64 UEFI -> Bare-Metal Executive)
// Zero C, zero Rust, zero Go, zero Linux.
// Boots from \EFI\BOOT\BOOTAA64.EFI, discovers PL011 (ACPI SPCR), ENA, & NVMe
// via UEFI, calls ExitBootServices, reassembles the entire verified BAIFAI
// native kernel twice in RAM (Gen1 == Gen2 == Reference), recovers two-bank
// persistent NVMe website state, acquires VPC DHCPv4 + IMDSv2 identity, and
// serves HTTP/1.1 + MCP (/mcp) + AI Configuration (/_baifai/*) directly.
// ============================================================================

.section .text.boot,"ax"
.global _start

#include "state.inc"

// Entry point called by UEFI firmware: x0 = ImageHandle, x1 = EFI_SYSTEM_TABLE*
_start:
    stp  x29, x30, [sp, #-128]!
    stp  x19, x20, [sp, #16]
    stp  x21, x22, [sp, #32]
    stp  x23, x24, [sp, #48]
    stp  x25, x26, [sp, #64]
    stp  x27, x28, [sp, #80]

    mov  x22, x0                // ImageHandle
    mov  x23, x1                // SystemTable
    ldr  x24, [x23, #0x60]      // BootServices

    // 1. Disable 5-minute UEFI watchdog timer: BootServices->SetWatchdogTimer(0, 0, 0, 0)
    ldr  x9, [x24, #0x100]
    cbz  x9, 1f
    mov  x0, #0
    mov  x1, #0
    mov  x2, #0
    mov  x3, #0
    blr  x9
1:
    // 2. Print UEFI handoff message via ConOut->OutputString
    addr x0, u16_uefi_hello
    bl   uefi_puts

    // 3. Allocate 16 MiB (4096 pages) workspace below 4 GiB (fallback: any 64-bit address)
    mov  x9, #0xffffffff
    str  x9, [sp, #96]          // phys_addr inout
    ldr  x10, [x24, #0x28]      // BootServices->AllocatePages
    mov  x0, #1                 // AllocateMaxAddress
    mov  x1, #1                 // EfiLoaderCode (mapped RWX in EDK2 1:1 tables)
    mov  x2, #WS_PAGES
    add  x3, sp, #96
    blr  x10
    cbz  x0, 2f

    str  xzr, [sp, #96]
    ldr  x10, [x24, #0x28]
    mov  x0, #0                 // AllocateAnyPages
    mov  x1, #1                 // EfiLoaderCode
    mov  x2, #WS_PAGES
    add  x3, sp, #96
    blr  x10
    cbnz x0, uefi_abort

2:  ldr  x25, [sp, #96]         // x25 = 16 MiB Workspace physical base
    // Zero full 8 MiB workspace (Stack + Gen1 + Gen2 + State + NVMe + ENA + HTTP + Live/Staged/Scratch Banks)
    mov  x9, x25
    add  x10, x25, #0x800000
3:  stp  xzr, xzr, [x9], #16
    cmp  x9, x10
    b.lo 3b

    add  x19, x25, #WS_STATE_OFF
    str  x25, [x19, #ST_WS_BASE]

    // 4. Discover PL011 UART MMIO address from ACPI 2.0 XSDT -> SPCR
    bl   uefi_find_spcr_uart

    // 5. Discover Amazon ENA (0x1d0f:0xec20/0xec21) & EBS NVMe (class 0x010802) via EFI_PCI_IO_PROTOCOL
    bl   uefi_find_pci_devices

    addr x0, u16_uefi_exit
    bl   uefi_puts

    // 6. GetMemoryMap + ExitBootServices (retry once per UEFI spec if first call updates map key)
    mov  w26, #2
4:  mov  x9, #0x8000            // 32 KiB memory map buffer in WS_SCRATCH_BANK
    str  x9, [sp, #96]          // MemoryMapSize
    str  xzr, [sp, #104]        // MapKey
    str  xzr, [sp, #112]        // DescriptorSize
    str  wzr, [sp, #120]        // DescriptorVersion

    ldr  x10, [x24, #0x38]      // BootServices->GetMemoryMap
    add  x0, sp, #96
    add  x1, x25, #WS_SCRATCH_BANK
    add  x2, sp, #104
    add  x3, sp, #112
    add  x4, sp, #120
    blr  x10
    cbnz x0, 5f

    ldr  x10, [x24, #0xE8]      // BootServices->ExitBootServices
    mov  x0, x22                // ImageHandle
    ldr  x1, [sp, #104]         // MapKey
    blr  x10
    cbz  x0, bare_metal_entry
5:  subs w26, w26, #1
    b.ne 4b

uefi_abort:
    mov  x0, #-1
    ldp  x27, x28, [sp, #80]
    ldp  x25, x26, [sp, #64]
    ldp  x23, x24, [sp, #48]
    ldp  x21, x22, [sp, #32]
    ldp  x19, x20, [sp, #16]
    ldp  x29, x30, [sp], #128
    ret

// Print UTF-16LE string x0 via SystemTable->ConOut->OutputString
uefi_puts:
    stp  x29, x30, [sp, #-16]!
    ldr  x9, [x23, #0x40]       // ConOut
    cbz  x9, 1f
    ldr  x10, [x9, #0x08]       // OutputString
    cbz  x10, 1f
    mov  x1, x0
    mov  x0, x9
    blr  x10
1:  ldp  x29, x30, [sp], #16
    ret

// Scan SystemTable->ConfigurationTable for ACPI 2.0 RSDP -> XSDT -> SPCR (or FACP -> DSDT ARMH0011/PNP0501)
uefi_find_spcr_uart:
    ldr  x9, [x23, #0x68]       // NumberOfTableEntries
    ldr  x10, [x23, #0x70]      // ConfigurationTable (24B per entry: 16B GUID + 8B ptr)
    cbz  x9, 9f
    cbz  x10, 9f

    // EFI_ACPI_20_TABLE_GUID: 8868e871-e4f1-11d3-bc22-0080c73c8881
    movz x11, #0xe871
    movk x11, #0x8868, lsl #16
    movk x11, #0xe4f1, lsl #32
    movk x11, #0x11d3, lsl #48
    movz x12, #0x22bc
    movk x12, #0x8000, lsl #16
    movk x12, #0x3cc7, lsl #32
    movk x12, #0x8188, lsl #48

1:  ldp  x13, x14, [x10, #0]
    cmp  x13, x11
    b.ne 2f
    cmp  x14, x12
    b.eq 3f
2:  add  x10, x10, #24
    subs x9, x9, #1
    b.ne 1b
    b    8f

3:  ldr  x13, [x10, #16]        // RSDP pointer
    cbz  x13, 9f
    ldur x14, [x13, #24]        // XsdtAddress
    cbz  x14, 9f
    ldr  w15, [x14, #0]         // "XSDT" = 0x54445358
    movz w16, #0x5358
    movk w16, #0x5444, lsl #16
    cmp  w15, w16
    b.ne 9f
    ldr  w15, [x14, #4]         // XSDT Length
    cmp  w15, #44
    b.lo 9f
    sub  w15, w15, #36
    lsr  w15, w15, #3           // number of 64-bit table pointers
    add  x14, x14, #36
    mov  x7, #0                 // saved FACP pointer for DSDT fallback

    // "SPCR" = 0x52435053, "FACP" = 0x50434146
    movz w16, #0x5053
    movk w16, #0x5243, lsl #16
    movz w6,  #0x4146
    movk w6,  #0x5043, lsl #16
4:  cbz  w15, 5f
    ldur x17, [x14]             // XSDT entries sit at +36 (4-byte aligned)
    add  x14, x14, #8
    sub  w15, w15, #1
    cbz  x17, 4b
    ldr  w0, [x17, #0]
    cmp  w0, w6
    csel x7, x17, x7, eq
    cmp  w0, w16
    b.ne 4b
    ldur x0, [x17, #44]         // SPCR SerialPort.Address (unaligned +44)
    cbz  x0, 4b
    str  x0, [x19, #ST_UART_BASE]
    ldrb w1, [x17, #36]         // SPCR InterfaceType (3/13/14 = PL011/SBSA; 0/1/18/19 = 16550)
    mov  w2, #1                 // default PL011
    cmp  w1, #0
    b.eq 41f
    cmp  w1, #1
    b.eq 41f
    cmp  w1, #18
    b.eq 41f
    cmp  w1, #19
    b.ne 42f
41: mov  w2, #2                 // NS16550
42: str  w2, [x19, #ST_UART_KIND]
    ldrb w3, [x17, #41]         // BitWidth (8 -> stride 1, 32 -> stride 4)
    lsr  w3, w3, #3
    cmp  w3, #4
    mov  w4, #1
    csel w3, w3, w4, eq
    str  w3, [x19, #ST_UART_STRIDE]
    b    9f

5:  // Fallback when SPCR absent: scan FACP -> DSDT for "ARMH0011" (PL011) or "PNP0501" (16550)
    cbz  x7, 8f
    ldr  w9, [x7, #4]           // FACP Length
    mov  x10, #0
    cmp  w9, #148
    b.lo 51f
    ldur x10, [x7, #140]        // X_Dsdt (64-bit at +140)
51: cbnz x10, 52f
    ldr  w10, [x7, #40]         // Dsdt (32-bit at +40)
52: cbz  x10, 8f
    ldr  w11, [x10, #4]         // DSDT total byte length
    cmp  w11, #64
    b.lo 8f
    sub  w11, w11, #24
    add  x12, x10, #36          // AML start
    add  x13, x10, x11          // AML scan limit

    // "ARMH0011" = 0x31313030484d5241
    movz x14, #0x5241
    movk x14, #0x484d, lsl #16
    movk x14, #0x3030, lsl #32
    movk x14, #0x3131, lsl #48
53: cmp  x12, x13
    b.hs 8f
    ldur x15, [x12]
    add  x12, x12, #1
    cmp  x15, x14
    b.ne 53b
    // Found "ARMH0011"! Scan next 96 bytes for AML Memory32Fixed (0x86 0x09 0x00) or DWordMemory (0x87 0x17 0x00)
    mov  w16, #96
54: cbz  w16, 53b
    cmp  x12, x13
    b.hs 8f
    ldrb w0, [x12]
    ldurb w1, [x12, #1]
    ldurb w2, [x12, #2]
    orr  w1, w1, w2, lsl #8
    cmp  w0, #0x86
    b.ne 55f
    cmp  w1, #0x0009
    b.ne 56f
    ldur w0, [x12, #4]
    b    57f
55: cmp  w0, #0x87
    b.ne 56f
    cmp  w1, #0x0017
    b.ne 56f
    ldur w0, [x12, #10]
    b    57f
56: add  x12, x12, #1
    sub  w16, w16, #1
    b    54b
57: cbz  x0, 53b
    str  x0, [x19, #ST_UART_BASE]
    mov  w1, #1
    str  w1, [x19, #ST_UART_KIND]
    str  w1, [x19, #ST_UART_STRIDE]
    b    9f

8:  // Fallback 3: Flattened Device Tree (EFI_DTB_TABLE_GUID = b1b621d5-f19c-41a5-830b-d9152c69aae0)
    ldr  x9, [x23, #0x68]
    ldr  x10, [x23, #0x70]
    cbz  x9, 9f
    movz x11, #0x21d5
    movk x11, #0xb1b6, lsl #16
    movk x11, #0xf19c, lsl #32
    movk x11, #0x41a5, lsl #48
    movz x12, #0x0b83
    movk x12, #0x15d9, lsl #16
    movk x12, #0x692c, lsl #32
    movk x12, #0xe0aa, lsl #48
81: ldp  x13, x14, [x10, #0]
    cmp  x13, x11
    b.ne 82f
    cmp  x14, x12
    b.eq 83f
82: add  x10, x10, #24
    subs x9, x9, #1
    b.ne 81b
    b    9f
83: ldr  x13, [x10, #16]        // FDT base
    cbz  x13, 9f
    ldr  w14, [x13, #0]
    movz w15, #0x0dd0
    movk w15, #0xedfe, lsl #16  // 0xd00dfeed big-endian
    cmp  w14, w15
    b.ne 9f
    ldr  w14, [x13, #4]
    rev  w14, w14               // totalsize
    cmp  w14, #64
    b.lo 9f
    cmp  w14, #0x100000
    mov  w15, #0x100000
    csel w14, w14, w15, lo
    sub  w14, w14, #16
    add  x15, x13, x14          // end
84: cmp  x13, x15
    b.hs 9f
    ldur w0, [x13, #0]
    ldurh w1, [x13, #4]
    add  x13, x13, #1
    movz w2, #0x6c70            // "pl01"
    movk w2, #0x3130, lsl #16
    cmp  w0, w2
    b.ne 84b
    mov  w2, #0x4031            // "1@"
    cmp  w1, w2
    b.ne 84b
    add  x16, x13, #5           // first hex digit after "pl011@"
    mov  x0, #0
85: ldrb w1, [x16], #1
    cbz  w1, 87f
    cmp  w1, #'0'
    b.lo 87f
    cmp  w1, #'9'
    b.hi 86f
    sub  w1, w1, #'0'
    lsl  x0, x0, #4
    orr  x0, x0, x1
    b    85b
86: orr  w1, w1, #0x20
    cmp  w1, #'a'
    b.lo 87f
    cmp  w1, #'f'
    b.hi 87f
    sub  w1, w1, #('a' - 10)
    lsl  x0, x0, #4
    orr  x0, x0, x1
    b    85b
87: cbz  x0, 84b
    str  x0, [x19, #ST_UART_BASE]
    mov  w1, #1
    str  w1, [x19, #ST_UART_KIND]
    str  w1, [x19, #ST_UART_STRIDE]
9:  ret

// Enumerate EFI_PCI_IO_PROTOCOL handles to discover ENA & NVMe physical MMIO BARs
uefi_find_pci_devices:
    stp  x29, x30, [sp, #-144]!
    stp  x25, x26, [sp, #16]
    stp  x27, x28, [sp, #32]

    // LocateHandleBuffer(ByProtocol=2, &guid_pci_io, 0, &count [sp+48], &buf [sp+56])
    str  xzr, [sp, #48]
    str  xzr, [sp, #56]
    ldr  x9, [x24, #0x138]      // LocateHandleBuffer
    cbz  x9, 9f
    mov  x0, #2                 // ByProtocol
    addr x1, guid_pci_io
    mov  x2, #0
    add  x3, sp, #48
    add  x4, sp, #56
    blr  x9
    cbnz x0, 9f

    ldr  x25, [sp, #48]         // HandleCount
    ldr  x26, [sp, #56]         // HandleBuffer
    mov  x27, #0                // index

1:  cmp  x27, x25
    b.hs 9f
    ldr  x0, [x26, x27, lsl #3] // Handle
    str  xzr, [sp, #64]         // PciIo*
    ldr  x9, [x24, #0x98]       // BootServices->HandleProtocol
    addr x1, guid_pci_io
    add  x2, sp, #64
    blr  x9
    cbnz x0, 8f
    ldr  x28, [sp, #64]         // x28 = EFI_PCI_IO_PROTOCOL*
    cbz  x28, 8f

    // Read PCI config dwords 0..9 (40 bytes) into [sp + 72 .. sp + 112]
    ldr  x9, [x28, #0x30]       // PciIo->Pci.Read
    mov  x0, x28
    mov  x1, #2                 // EfiPciIoWidthUint32
    mov  x2, #0                 // Offset 0
    mov  x3, #10                // 10 dwords (0x00 .. 0x27)
    add  x4, sp, #72
    blr  x9
    cbnz x0, 8f

    ldr  w9, [sp, #72]          // Vendor (low 16) | Device (high 16)
    and  w10, w9, #0xffff       // Vendor
    lsr  w11, w9, #16           // Device
    ldr  w12, [sp, #80]         // Class/Rev
    lsr  w12, w12, #8           // 24-bit ClassCode

    // Check Amazon ENA: Vendor == 0x1d0f, Device in {0xec20, 0xec21, 0x0ec2}
    mov  w13, #0x1d0f
    cmp  w10, w13
    b.ne 3f
    mov  w13, #0xec20
    cmp  w11, w13
    b.eq 2f
    mov  w13, #0xec21
    cmp  w11, w13
    b.eq 2f
    mov  w13, #0x0ec2
    cmp  w11, w13
    b.ne 3f

2:  // Found Amazon ENA! Enable Memory + BusMaster, extract BDF, BAR0, and BAR2
    bl   pci_enable_device
    // GetLocation(PciIo, &Seg[sp+112], &Bus[sp+120], &Dev[sp+128], &Func[sp+136])
    ldr  x9, [x28, #0x70]
    cbz  x9, 21f
    mov  x0, x28
    add  x1, sp, #112
    add  x2, sp, #120
    add  x3, sp, #128
    add  x4, sp, #136
    blr  x9
    cbnz x0, 21f
    ldr  w9, [sp, #120]         // Bus
    ldr  w10, [sp, #128]        // Dev
    ldr  w11, [sp, #136]        // Func
    lsl  w9, w9, #8
    orr  w9, w9, w10, lsl #3
    orr  w9, w9, w11
    str  w9, [x19, #ST_ENA_BDF]
21: mov  w0, #0                 // BAR 0 (registers)
    bl   pci_get_bar_phys
    cbz  x0, 22f
    str  x0, [x19, #ST_ENA_REGS]
22: mov  w0, #2                 // BAR 2 (optional LLQ memory)
    bl   pci_get_bar_phys
    str  x0, [x19, #ST_ENA_MEM]
    b    8f

3:  // Check NVMe Controller: ClassCode == 0x010802
    movz w13, #0x0802
    movk w13, #0x0001, lsl #16
    cmp  w12, w13
    b.ne 8f
    ldr  x9, [x19, #ST_NVME_REGS]
    cbnz x9, 8f                 // keep first (boot EBS root) NVMe controller!
    bl   pci_enable_device
    mov  w0, #0                 // BAR 0
    bl   pci_get_bar_phys
    str  x0, [x19, #ST_NVME_REGS]

8:  add  x27, x27, #1
    b    1b

9:  ldp  x27, x28, [sp, #32]
    ldp  x25, x26, [sp, #16]
    ldp  x29, x30, [sp], #144
    ret

// Enable EFI_PCI_IO_ATTRIBUTE_MEMORY | BUS_MASTER on PciIo x28
pci_enable_device:
    stp  x29, x30, [sp, #-32]!
    ldr  x9, [x28, #0x78]       // PciIo->Attributes
    cbz  x9, 1f
    mov  x0, x28
    mov  x1, #1                 // EfiPciIoAttributeOperationEnable
    mov  x2, #0x06              // MEMORY(2) | BUS_MASTER(4)
    mov  x3, #0
    blr  x9
1:  // Also ensure PCI Command bits 1 & 2 are set in PCI config space offset 0x04
    str  wzr, [sp, #16]
    ldr  x9, [x28, #0x30]       // Pci.Read
    mov  x0, x28
    mov  x1, #2
    mov  x2, #4
    mov  x3, #1
    add  x4, sp, #16
    blr  x9
    ldr  w9, [sp, #16]
    orr  w9, w9, #0x06
    str  w9, [sp, #16]
    ldr  x9, [x28, #0x38]       // Pci.Write
    mov  x0, x28
    mov  x1, #2
    mov  x2, #4
    mov  x3, #1
    add  x4, sp, #16
    blr  x9
    ldp  x29, x30, [sp], #32
    ret

// Get translated 64-bit CPU physical MMIO address for BAR index w0 on PciIo x28
// Caller frame has raw PCI config dwords 0..9 at [caller_sp + 72] -> here [sp + 32 + 72] = [sp + 104]
pci_get_bar_phys:
    stp  x29, x30, [sp, #-32]!
    str  w0, [sp, #16]
    str  xzr, [sp, #24]
    ldr  x9, [x28, #0x80]       // PciIo->GetBarAttributes
    cbz  x9, 2f
    mov  w1, w0
    mov  x0, x28
    mov  x2, #0
    add  x3, sp, #24
    blr  x9
    cbnz x0, 2f
    ldr  x10, [sp, #24]         // ACPI QWORD Address Space Descriptor
    cbz  x10, 2f
    ldrb w11, [x10, #0]
    cmp  w11, #0x8a             // ACPI_QWORD_ADDRESS_SPACE_DESCRIPTOR
    b.ne 2f
    ldur x12, [x10, #38]        // AddrLen
    cbz  x12, 3f
    ldur x0, [x10, #14]         // AddrRangeMin (translated CPU physical address!)
    b    9f
2:  // Fallback: decode raw PCI BAR from config space at [sp + 104 + 16 + bar_idx*4]
    ldr  w9, [sp, #16]          // bar_idx
    add  x10, sp, #120          // BAR0 at caller_sp + 72 + 16
    ldr  w11, [x10, x9, lsl #2]
    tbz  w11, #0, 21f           // bit0 == 1 means I/O port BAR -> ignore
    b    3f
21: and  w12, w11, #0x6
    bic  w13, w11, #0xf
    mov  w0, w13
    cmp  w12, #0x4              // 64-bit memory BAR?
    b.ne 9f
    add  w9, w9, #1
    ldr  w14, [x10, x9, lsl #2]
    orr  x0, x0, x14, lsl #32
    b    9f
3:  mov  x0, #0
9:  ldp  x29, x30, [sp], #32
    ret

// ============================================================================
// Pure Bare-Metal Entry (UEFI Firmware Terminated via ExitBootServices)
// ============================================================================
bare_metal_entry:
    msr  daifset, #15           // mask all interrupts; deterministic cooperative OS

    // Clear SCTLR.WXN (bit 19) in current exception level (EL1 on Nitro VM, EL2 on .metal)
    mrs  x9, CurrentEL
    ubfx x9, x9, #2, #2
    cmp  x9, #2
    b.eq 1f
    cmp  x9, #1
    b.ne 2f
    mrs  x10, sctlr_el1
    bic  x10, x10, #(1 << 19)
    msr  sctlr_el1, x10
    isb
    b    2f
1:  mrs  x10, sctlr_el2
    bic  x10, x10, #(1 << 19)
    msr  sctlr_el2, x10
    isb
2:
    // Switch SP to dedicated 256 KiB BAIFAI OS bare-metal stack
    ldr  x25, [x19, #ST_WS_BASE]
    add  x9, x25, #WS_STACK_TOP
    mov  sp, x9

    // Record ARMv8 hardware counter frequency & boot timestamp
    mrs  x9, cntfrq_el0
    str  x9, [x19, #ST_TIMER_HZ]
    mrs  x9, cntpct_el0
    str  x9, [x19, #ST_BOOT_TICKS]

    // Two-Generation Native BAIFAI Self-Reassembly:
    // Generation 0 -> stage1, verify == reference; Generation 1 -> stage2, verify == reference!
    mov  x20, #0
    add  x23, x25, #WS_STAGE1_OFF
    bl   rebuild_kernel
    add  x23, x25, #WS_STAGE2_OFF
    bl   rebuild_kernel

    // Initialize BAIFAI OS 64-bit Executive State from Generation 2!
    invoke os_initial
    mov  x21, x0

    addr x0, str_boot_banner
    bl   uart_puts

    // Bring up bare-metal NVMe & recover committed two-bank website catalog
    bl   nvme_init
    mov  x2, x0
    mov  x0, x21
    mov  x1, #1                 // NVMe stage
    invoke os_boot_advance
    mov  x21, x0

    bl   storage_boot_recover
    addr x0, str_boot_nvme
    bl   uart_puts
    ldr  w0, [x19, #ST_NVME_ACTIVE_BK]
    bl   uart_put_dec
    addr x0, str_boot_gen
    bl   uart_puts
    ubfx x0, x21, #32, #15
    bl   uart_put_dec
    addr x0, str_crlf
    bl   uart_puts

    // Bring up bare-metal AWS Nitro ENA NIC
    bl   ena_init
    mov  x22, x0
    mov  x2, x0
    mov  x0, x21
    mov  x1, #2                 // ENA stage
    invoke os_boot_advance
    mov  x21, x0

    cbz  x22, 5f
    addr x0, str_boot_ena
    bl   uart_puts
    bl   uart_put_mac
    addr x0, str_crlf
    bl   uart_puts

    // Acquire VPC DHCPv4 lease, resolve Gateway ARP, & fetch AWS Nitro IMDSv2 identity
    bl   net_boot_bringup

    addr x0, str_boot_ip
    bl   uart_puts
    ldr  w0, [x19, #ST_OUR_IP]
    bl   uart_put_ipv4
    addr x0, str_boot_gw
    bl   uart_puts
    ldr  w0, [x19, #ST_GW_IP]
    bl   uart_put_ipv4
    addr x0, str_boot_iid
    bl   uart_puts
    add  x0, x19, #ST_IID_STR
    bl   uart_puts
    addr x0, str_crlf
    bl   uart_puts

5:  addr x0, str_boot_ready
    bl   uart_puts

// ============================================================================
// BAIFAI OS Cooperative Service Loop (Scheduler + Capability Enforcement)
// ============================================================================
os_main_loop:
    bl   ena_reap_tx
    bl   ena_poll_rx
    cbz  w1, 1f
    mov  x22, x0                // pkt_ptr
    mov  w23, w1                // pkt_len

    // Schedule ingress task through verified BAIFAI os_pick & os_grant
    mov  x0, #1                 // ready bit 0 = ENA_RX
    ubfx x1, x21, #16, #4       // cursor
    invoke os_pick
    mov  x1, #1
    invoke os_grant
    cbz  x0, 1f

    // Advance fairness cursor modulo 6
    ubfx x9, x21, #16, #4
    add  x9, x9, #1
    cmp  x9, #6
    csel x9, xzr, x9, hs
    bfi  x21, x9, #16, #4

    mov  x0, x22
    mov  w1, w23
    bl   net_rx_packet
    bl   ena_refill_rx
    b    os_main_loop

1:  // Brief 20 us cooperative pause when RX ring is idle
    mov  w0, #20
    bl   delay_us
    b    os_main_loop

// ============================================================================
// Two-Stage BAIFAI Native Instruction Reassembler (identical safety to Pi 3B)
// Encodes every word from ops_begin..ops_end via BAIFAI bf_emit into bank x23,
// requires nonzero encoding and 100% byte equality with kernel_begin..kernel_end,
// cleans D-cache & invalidates I-cache, then activates x20 = x23 - kernel_begin.
// ============================================================================
rebuild_kernel:
    stp  x29, x30, [sp, #-48]!
    stp  x24, x25, [sp, #16]
    stp  x26, x27, [sp, #32]

    addr x24, ops_begin
    addr x25, kernel_begin
    addr x9,  kernel_end
    sub  x26, x9, x25           // kernel_size in bytes
    mov  x27, #0

1:  ldr  w0, [x24, x27]
    lsr  x1, x27, #2
    invoke emit
    cbz  w0, rebuild_fail
    str  w0, [x23, x27]
    add  x27, x27, #4
    cmp  x27, x26
    b.lo 1b
    dsb  sy

    mov  x27, #0
2:  ldr  w10, [x23, x27]
    ldr  w11, [x25, x27]
    cmp  w10, w11
    b.ne rebuild_fail
    add  x27, x27, #4
    cmp  x27, x26
    b.lo 2b

    // Clean D-cache & invalidate I-cache across the newly assembled code bank
    // (Skip cache maintenance under user-mode Unicorn if CTR_EL0 line size is synthetic,
    //  Wait: ARM64 `dc cvau` and `ic iallu` are standard EL1/EL2 instructions on Graviton & Unicorn!)
    mov  x27, #0
3:  add  x10, x23, x27
    dc   cvau, x10
    add  x27, x27, #64
    cmp  x27, x26
    b.lo 3b
    dsb  sy
    ic   iallu
    dsb  sy
    isb

    sub  x20, x23, x25          // Switch all subsequent BAIFAI calls to this new bank!
    ldp  x26, x27, [sp, #32]
    ldp  x24, x25, [sp, #16]
    ldp  x29, x30, [sp], #48
    ret

rebuild_fail:
    mov  w0, #'F'
    bl   uart_putc
park:
    wfe
    b    park

// ============================================================================
// Bare-Metal PL011 / SBSA / NS16550 UART Serial Output (AWS EC2 Console Output)
// ============================================================================
uart_putc:
    ldr  x9, [x19, #ST_UART_BASE]
    cbz  x9, 9f
    and  w0, w0, #0xff
    ldr  w12, [x19, #ST_UART_KIND]
    cmp  w12, #2
    b.eq 5f
    // ARM PL011 / SBSA (UARTDR = +0x00, UARTFR = +0x18 bit 5 TXFF == 0)
    mov  w10, #4096
1:  ldr  w11, [x9, #0x18]
    tbz  w11, #5, 2f
    subs w10, w10, #1
    b.ne 1b
2:  str  w0, [x9, #0x00]
    dmb  sy
    b    9f
5:  // NS16550 MMIO8/MMIO32 (THR = +0, LSR = +5 * stride, bit 5 THRE == 1)
    ldr  w13, [x19, #ST_UART_STRIDE]
    mov  w14, #5
    mul  w14, w14, w13
    mov  w10, #4096
6:  cmp  w13, #4
    b.eq 61f
    ldrb w11, [x9, x14]
    b    62f
61: ldr  w11, [x9, x14]
62: tbnz w11, #5, 7f
    subs w10, w10, #1
    b.ne 6b
7:  cmp  w13, #4
    b.eq 71f
    strb w0, [x9, #0]
    dmb  sy
    b    9f
71: str  w0, [x9, #0]
    dmb  sy
9:  ret

uart_puts:
    stp  x29, x30, [sp, #-32]!
    str  x22, [sp, #16]
    mov  x22, x0
1:  ldrb w0, [x22], #1
    cbz  w0, 2f
    bl   uart_putc
    b    1b
2:  ldr  x22, [sp, #16]
    ldp  x29, x30, [sp], #32
    ret

uart_put_dec:
    stp  x29, x30, [sp, #-48]!
    add  x9, sp, #16
    mov  x1, x0
    mov  x0, x9
    bl   buf_put_u64
    strb wzr, [x0]
    add  x0, sp, #16
    bl   uart_puts
    ldp  x29, x30, [sp], #48
    ret

uart_put_ipv4:
    stp  x29, x30, [sp, #-32]!
    str  x22, [sp, #16]
    mov  w22, w0
    lsr  w0, w22, #24
    bl   uart_put_dec
    mov  w0, #'.'
    bl   uart_putc
    ubfx w0, w22, #16, #8
    bl   uart_put_dec
    mov  w0, #'.'
    bl   uart_putc
    ubfx w0, w22, #8, #8
    bl   uart_put_dec
    mov  w0, #'.'
    bl   uart_putc
    and  w0, w22, #0xff
    bl   uart_put_dec
    ldr  x22, [sp, #16]
    ldp  x29, x30, [sp], #32
    ret

uart_put_mac:
    stp  x29, x30, [sp, #-32]!
    str  x22, [sp, #16]
    mov  x22, #0
1:  add  x9, x19, #ST_OUR_MAC_BYTES
    ldrb w10, [x9, x22]
    lsr  w0, w10, #4
    cmp  w0, #10
    add  w11, w0, #'0'
    add  w12, w0, #('a' - 10)
    csel w0, w11, w12, lo
    bl   uart_putc
    add  x9, x19, #ST_OUR_MAC_BYTES
    ldrb w10, [x9, x22]
    and  w0, w10, #15
    cmp  w0, #10
    add  w11, w0, #'0'
    add  w12, w0, #('a' - 10)
    csel w0, w11, w12, lo
    bl   uart_putc
    add  x22, x22, #1
    cmp  x22, #6
    b.hs 2f
    mov  w0, #':'
    bl   uart_putc
    b    1b
2:  ldr  x22, [sp, #16]
    ldp  x29, x30, [sp], #32
    ret

#include "nvme.inc"
#include "ena.inc"
#include "net.inc"
#include "beacon_http.inc"

.section .rodata.boot,"a"
.balign 8
// EFI_PCI_IO_PROTOCOL_GUID = 4cf5b200-68b8-4ca5-9eec-b23e3f50029a
guid_pci_io:
    .quad 0x4ca568b84cf5b200
    .quad 0x9a02503f3eb2ec9e

// UTF-16LE UEFI Console Strings
.balign 4
u16_uefi_hello:
    .short '[','B','A','I','F','A','I','-','U','E','F','I',']',' ','B','o','o','t','i','n','g',' '
    .short 'B','A','I','F','A','I',' ','O','S',' ','+',' ','B','e','a','c','o','n',' ','('
    .short 'A','R','M','6','4',')',13,10,0
u16_uefi_exit:
    .short '[','B','A','I','F','A','I','-','U','E','F','I',']',' ','E','x','i','t','B','o','o','t'
    .short 'S','e','r','v','i','c','e','s',' ','-','>',' ','B','a','r','e','-','M','e','t','a','l'
    .short ' ','B','A','I','F','A','I',' ','O','S',13,10,0

str_boot_banner:
    .asciz "BAIFAI OS AWS-ARM64\r\nS[BOOT] Reassembled BAIFAI native kernel twice: GEN1=OK GEN2=OK (0B C, 0B Rust)\r\n"
str_boot_nvme:
    .asciz "[NVME] Persistent storage bank="
str_boot_gen:
    .asciz " gen="
str_boot_ena:
    .asciz "[ENA] Ready MAC="
str_boot_ip:
    .asciz "[NET] DHCP IP="
str_boot_gw:
    .asciz " GW="
str_boot_iid:
    .asciz " IMDS="
str_boot_ready:
    .asciz "[BEACON] Live on TCP :80 (HTTP/1.1 + MCP /mcp + AI Config /_baifai/*)\r\n"
