#!/usr/bin/env python3
"""Full ARM64 Hardware Emulation of BOOTAA64.EFI (UEFI -> ExitBootServices -> Bare-Metal BAIFAI OS + Beacon).

Loads the actual PE32+ BOOTAA64.EFI image at dynamic non-zero UEFI base 0x40000000 and simulates:
  - UEFI SystemTable, ConOut, BootServices, ACPI 2.0 RSDP/XSDT/SPCR, and EFI_PCI_IO_PROTOCOL
  - Bare-metal two-generation BAIFAI native kernel self-reassembly (Gen1 == Gen2 == Reference)
    plus corruption tests (zeroed opcode & flipped operand rejected with 'F' before execution)
  - Simulated AWS Nitro NVMe controller (Admin + IO Queue 1, persistent virtual EBS disk)
  - Simulated AWS Nitro ENA controller (Admin + Host/LLQ IO TX/RX queues, MMIO readless & direct)
  - Simulated AWS VPC Router, DHCPv4 Server, ARP, ICMP Ping, and Nitro IMDSv2 (169.254.169.254:80)
  - End-to-end TCP :80 HTTP/1.1, Beacon static routing (200, 301, 304, 404, security headers),
    discovery (/.well-known/baifai.json, /llms.txt), REST (/_baifai/*), and Streamable HTTP MCP (POST /mcp)
  - Live AI website upload (multi-page HTML + multi-segment 3.2 KiB CSS), bearer token rotation,
    atomic two-bank NVMe commit, and cold hardware reboot persistence verification!
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import sys

from unicorn import (
    Uc, UC_ARCH_ARM64, UC_MODE_ARM,
    UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE,
)
from unicorn.arm64_const import (
    UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3, UC_ARM64_REG_X4,
    UC_ARM64_REG_SP, UC_ARM64_REG_LR, UC_ARM64_REG_PC,
)

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "target/os-aws"

# Simulated physical memory map (non-zero UEFI load base proves full PIC relocatability!)
EFI_LOAD_BASE = 0x40000000
UEFI_MEM_BASE = 0x30000000
UEFI_MEM_SIZE = 0x00100000
UEFI_STACK_TOP = 0x300F0000
WS_ALLOC_BASE = 0x20000000
WS_ALLOC_SIZE = 0x01000000  # 16 MiB

UART_MMIO = 0x09000000
NVME_MMIO = 0x50000000
ENA_MMIO = 0x51000000

OUR_MAC = bytes.fromhex("02ba1fa10042")
GW_MAC = bytes.fromhex("020000000001")
CLIENT_MAC = bytes.fromhex("020000000099")
OUR_IP = 0xAC1F102A      # 172.31.16.42
SUBNET_MASK = 0xFFFFF000 # 255.255.240.0
GW_IP = 0xAC1F1001       # 172.31.16.1
IMDS_IP = 0xA9FEA9FE     # 169.254.169.254
CLIENT_IP = 0xC6336407   # 198.51.100.7
INSTANCE_ID = "i-0ba1fa105beac0ef1"
IMDS_TOKEN = "AQAAABAIFAI_IMDSV2_SESSION_TOKEN_2026"


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError("ARM64 AWS OS emulation failed: " + msg)


def inet_checksum(data: bytes, init: int = 0) -> int:
    s = init
    if len(data) % 2 == 1:
        data = data + b"\x00"
    for (w,) in struct.iter_unpack(">H", data):
        s += w
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return (~s) & 0xFFFF


def build_ip4_pkt(src_mac: bytes, dst_mac: bytes, src_ip: int, dst_ip: int, proto: int, payload: bytes) -> bytes:
    eth = dst_mac + src_mac + struct.pack(">H", 0x0800)
    tot = 20 + len(payload)
    ip_hdr = struct.pack(">BBHHHBBHII", 0x45, 0, tot, 0x1234, 0x4000, 64, proto, 0, src_ip, dst_ip)
    csum = inet_checksum(ip_hdr)
    ip_hdr = ip_hdr[:10] + struct.pack(">H", csum) + ip_hdr[12:]
    return eth + ip_hdr + payload


def build_tcp_pkt(
    src_mac: bytes, dst_mac: bytes, src_ip: int, dst_ip: int,
    sport: int, dport: int, seq: int, ack: int, flags: int, payload: bytes = b"",
) -> bytes:
    tcp_hdr = struct.pack(">HHIIBBHHH", sport, dport, seq & 0xFFFFFFFF, ack & 0xFFFFFFFF, 5 << 4, flags, 65535, 0, 0)
    pseudo = struct.pack(">IIBBH", src_ip, dst_ip, 0, 6, len(tcp_hdr) + len(payload))
    csum = inet_checksum(pseudo + tcp_hdr + payload)
    tcp_hdr = tcp_hdr[:16] + struct.pack(">H", csum) + tcp_hdr[18:]
    return build_ip4_pkt(src_mac, dst_mac, src_ip, dst_ip, 6, tcp_hdr + payload)


class NitroHardwareSimulator:
    def __init__(self, efi_bytes: bytes, disk_bytes: bytearray, user_data: bytes | None = None, corrupt: str | None = None):
        self.efi_bytes = efi_bytes
        self.disk = disk_bytes  # Persistent backing store shared across simulated reboots!
        self.user_data = user_data
        self.corrupt = corrupt

        self.cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        self.uefi_out = []
        self.uart_out = bytearray()
        self.exited_boot_services = False
        self.stop_on_ready = True
        self.ready_reached = False
        self.client_rx_frames = []

        # NVMe controller state
        self.nvme_cc = 0
        self.nvme_csts = 0
        self.nvme_asq = 0
        self.nvme_acq = 0
        self.nvme_acq_tail = 0
        self.nvme_acq_phase = 1
        self.nvme_iosq = 0
        self.nvme_iocq = 0
        self.nvme_iocq_tail = 0
        self.nvme_iocq_phase = 1

        # ENA controller state
        self.ena_ctrl = 0
        self.ena_stat = 1  # READY
        self.ena_mmio_resp_lo = 0
        self.ena_mmio_resp_hi = 0
        self.ena_aq_base = 0
        self.ena_acq_base = 0
        self.ena_acq_tail = 0
        self.ena_acq_phase = 1
        self.ena_tx_cq_base = 0
        self.ena_tx_cq_tail = 0
        self.ena_tx_cq_phase = 1
        self.ena_tx_sq_base = 0
        self.ena_tx_sq_head = 0
        self.ena_rx_cq_base = 0
        self.ena_rx_cq_tail = 0
        self.ena_rx_cq_phase = 1
        self.ena_rx_sq_base = 0
        self.ena_rx_sq_head = 0
        self.ena_rx_sq_tail = 0
        self.pending_rx_frames = []

        # IMDSv2 server TCP state
        self.imds_seq = 90000
        self.imds_peer_seq = 0
        self.imds_sport = 0
        self.imds_fail_first_503 = False

        self._setup_memory_and_uefi()

    def _setup_memory_and_uefi(self) -> None:
        cpu = self.cpu
        # Map UEFI table/trampoline region, 16 MiB OS Workspace region, EFI image load region, and MMIO BARs
        cpu.mem_map(UEFI_MEM_BASE, UEFI_MEM_SIZE)
        cpu.mem_map(WS_ALLOC_BASE, WS_ALLOC_SIZE)
        efi_map_sz = (len(self.efi_bytes) + 0xFFFF) & ~0xFFFF
        cpu.mem_map(EFI_LOAD_BASE, efi_map_sz)
        cpu.mem_map(UART_MMIO, 0x1000)
        cpu.mem_map(NVME_MMIO, 0x4000)
        cpu.mem_map(ENA_MMIO, 0x4000)

        # Load PE32+ image into memory (headers at +0x0, .text at +0x1000 matching RVA == file offset!)
        cpu.mem_write(EFI_LOAD_BASE, self.efi_bytes)

        # Parse kernel.map for corruption & Gen1/Gen2 execution checks
        self.syms = {
            p[-1]: int(p[0], 16)
            for line in (OUT / "kernel.map").read_text().splitlines()
            if len(p := line.split()) == 5 and p[0] != "VMA"
        }
        if self.corrupt == "opcode":
            cpu.mem_write(EFI_LOAD_BASE + self.syms["ops_begin"], b"\x00\x00\x00\x00")
        elif self.corrupt == "operand":
            addr = EFI_LOAD_BASE + self.syms["ops_begin"]
            b0 = cpu.mem_read(addr, 1)[0]
            cpu.mem_write(addr, bytes([b0 ^ 0x10]))

        # Build UEFI Trampolines (each is a single `RET` 0xD65F03C0 instruction at 0x30000000 + id*4)
        self.trampolines = {}
        RET_INSN = struct.pack("<I", 0xD65F03C0)

        def make_tramp(name: str) -> int:
            addr = UEFI_MEM_BASE + len(self.trampolines) * 4
            self.trampolines[addr] = name
            cpu.mem_write(addr, RET_INSN)
            return addr

        t_conout_puts = make_tramp("ConOut.OutputString")
        t_alloc_pages = make_tramp("BS.AllocatePages")
        t_get_memmap = make_tramp("BS.GetMemoryMap")
        t_handle_proto = make_tramp("BS.HandleProtocol")
        t_exit_bs = make_tramp("BS.ExitBootServices")
        t_watchdog = make_tramp("BS.SetWatchdogTimer")
        t_locate_hbuf = make_tramp("BS.LocateHandleBuffer")
        t_pci_read = make_tramp("PciIo.Pci.Read")
        t_pci_write = make_tramp("PciIo.Pci.Write")
        t_pci_getloc = make_tramp("PciIo.GetLocation")
        t_pci_attr = make_tramp("PciIo.Attributes")
        t_pci_barattr = make_tramp("PciIo.GetBarAttributes")

        # Build UEFI Structs in UEFI_MEM_BASE + 0x1000..
        SYS_TAB = UEFI_MEM_BASE + 0x1000
        CON_OUT = UEFI_MEM_BASE + 0x1200
        BOOT_SVC = UEFI_MEM_BASE + 0x1400
        CFG_TAB = UEFI_MEM_BASE + 0x1800
        RSDP = UEFI_MEM_BASE + 0x1900
        XSDT = UEFI_MEM_BASE + 0x1A00
        SPCR = UEFI_MEM_BASE + 0x1B00
        HBUF = UEFI_MEM_BASE + 0x1C00
        PCIIO_ENA = UEFI_MEM_BASE + 0x1D00
        PCIIO_NVME = UEFI_MEM_BASE + 0x1E00
        BAR_DESC_ENA = UEFI_MEM_BASE + 0x1F00
        BAR_DESC_NVME = UEFI_MEM_BASE + 0x1F80
        self.pci_handles = {0xA001: ("ena", PCIIO_ENA, BAR_DESC_ENA), 0xA002: ("nvme", PCIIO_NVME, BAR_DESC_NVME)}
        self.pciio_owner = {PCIIO_ENA: "ena", PCIIO_NVME: "nvme"}
        self.bar_descs = {"ena": BAR_DESC_ENA, "nvme": BAR_DESC_NVME}

        # ConOut
        cpu.mem_write(CON_OUT + 0x08, struct.pack("<Q", t_conout_puts))

        # BootServices
        cpu.mem_write(BOOT_SVC + 0x28, struct.pack("<Q", t_alloc_pages))
        cpu.mem_write(BOOT_SVC + 0x38, struct.pack("<Q", t_get_memmap))
        cpu.mem_write(BOOT_SVC + 0x98, struct.pack("<Q", t_handle_proto))
        cpu.mem_write(BOOT_SVC + 0xE8, struct.pack("<Q", t_exit_bs))
        cpu.mem_write(BOOT_SVC + 0x100, struct.pack("<Q", t_watchdog))
        cpu.mem_write(BOOT_SVC + 0x138, struct.pack("<Q", t_locate_hbuf))

        # ACPI 2.0 RSDP -> XSDT -> SPCR (PL011 at UART_MMIO)
        spcr_bytes = bytearray(80)
        spcr_bytes[0:4] = b"SPCR"
        struct.pack_into("<I", spcr_bytes, 4, 80)
        spcr_bytes[36] = 3  # ARM PL011
        struct.pack_into("<Q", spcr_bytes, 44, UART_MMIO)
        cpu.mem_write(SPCR, bytes(spcr_bytes))

        xsdt_bytes = bytearray(44)
        xsdt_bytes[0:4] = b"XSDT"
        struct.pack_into("<I", xsdt_bytes, 4, 44)
        struct.pack_into("<Q", xsdt_bytes, 36, SPCR)
        cpu.mem_write(XSDT, bytes(xsdt_bytes))

        rsdp_bytes = bytearray(36)
        rsdp_bytes[0:8] = b"RSD PTR "
        struct.pack_into("<Q", rsdp_bytes, 24, XSDT)
        cpu.mem_write(RSDP, bytes(rsdp_bytes))

        # EFI_ACPI_20_TABLE_GUID = 8868e871-e4f1-11d3-bc22-0080c73c8881
        cpu.mem_write(CFG_TAB, struct.pack("<QQQ", 0x11D3E4F18868E871, 0x81883CC7800022BC, RSDP))

        # SystemTable
        cpu.mem_write(SYS_TAB + 0x40, struct.pack("<Q", CON_OUT))
        cpu.mem_write(SYS_TAB + 0x60, struct.pack("<Q", BOOT_SVC))
        cpu.mem_write(SYS_TAB + 0x68, struct.pack("<Q", 1))
        cpu.mem_write(SYS_TAB + 0x70, struct.pack("<Q", CFG_TAB))

        # HandleBuffer + PciIo protocols
        self.hbuf_addr = HBUF
        cpu.mem_write(HBUF, struct.pack("<QQ", 0xA001, 0xA002))
        for p_base in (PCIIO_ENA, PCIIO_NVME):
            cpu.mem_write(p_base + 0x30, struct.pack("<Q", t_pci_read))
            cpu.mem_write(p_base + 0x38, struct.pack("<Q", t_pci_write))
            cpu.mem_write(p_base + 0x70, struct.pack("<Q", t_pci_getloc))
            cpu.mem_write(p_base + 0x78, struct.pack("<Q", t_pci_attr))
            cpu.mem_write(p_base + 0x80, struct.pack("<Q", t_pci_barattr))

        # Hook UEFI trampolines, Gen1/Gen2 execution probes, and MMIO peripherals
        cpu.hook_add(UC_HOOK_CODE, self._on_uefi_call, begin=UEFI_MEM_BASE, end=UEFI_MEM_BASE + 0x200)
        cpu.hook_add(UC_HOOK_MEM_READ, self._on_uart_read, begin=UART_MMIO, end=UART_MMIO + 0xFFF)
        cpu.hook_add(UC_HOOK_MEM_WRITE, self._on_uart_write, begin=UART_MMIO, end=UART_MMIO + 0xFFF)
        cpu.hook_add(UC_HOOK_MEM_READ, self._on_nvme_read, begin=NVME_MMIO, end=NVME_MMIO + 0x3FFF)
        cpu.hook_add(UC_HOOK_MEM_WRITE, self._on_nvme_write, begin=NVME_MMIO, end=NVME_MMIO + 0x3FFF)
        cpu.hook_add(UC_HOOK_MEM_READ, self._on_ena_read, begin=ENA_MMIO, end=ENA_MMIO + 0x3FFF)
        cpu.hook_add(UC_HOOK_MEM_WRITE, self._on_ena_write, begin=ENA_MMIO, end=ENA_MMIO + 0x3FFF)

        self.gen_observed = set()
        gen1_emit = WS_ALLOC_BASE + 0x040000 + (self.syms["bf_emit"] - self.syms["kernel_begin"])
        gen2_init = WS_ALLOC_BASE + 0x080000 + (self.syms["bf_os_initial"] - self.syms["kernel_begin"])
        cpu.hook_add(UC_HOOK_CODE, lambda u, a, s, d: self.gen_observed.add(("gen1_emit", a)), begin=gen1_emit, end=gen1_emit)
        cpu.hook_add(UC_HOOK_CODE, lambda u, a, s, d: self.gen_observed.add(("gen2_init", a)), begin=gen2_init, end=gen2_init)

        # Initialize UEFI entry registers: x0 = ImageHandle, x1 = SystemTable, SP = UEFI_STACK_TOP
        cpu.reg_write(UC_ARM64_REG_X0, 0xBEEF0001)
        cpu.reg_write(UC_ARM64_REG_X1, SYS_TAB)
        cpu.reg_write(UC_ARM64_REG_SP, UEFI_STACK_TOP)
        cpu.reg_write(UC_ARM64_REG_LR, UEFI_MEM_BASE + 0xFF000)

    # --- UEFI Boot Services & PCI Protocol Simulation ---
    def _on_uefi_call(self, cpu: Uc, address: int, size: int, data) -> None:
        name = self.trampolines.get(address)
        if not name:
            return
        require(not self.exited_boot_services, f"UEFI call {name} invoked after ExitBootServices!")
        x0 = cpu.reg_read(UC_ARM64_REG_X0)
        x1 = cpu.reg_read(UC_ARM64_REG_X1)
        x2 = cpu.reg_read(UC_ARM64_REG_X2)
        x3 = cpu.reg_read(UC_ARM64_REG_X3)
        x4 = cpu.reg_read(UC_ARM64_REG_X4)

        if name == "ConOut.OutputString":
            chars = []
            off = 0
            while True:
                (ch,) = struct.unpack("<H", cpu.mem_read(x1 + off, 2))
                if ch == 0:
                    break
                chars.append(chr(ch))
                off += 2
            self.uefi_out.append("".join(chars))
            cpu.reg_write(UC_ARM64_REG_X0, 0)
        elif name == "BS.SetWatchdogTimer":
            cpu.reg_write(UC_ARM64_REG_X0, 0)
        elif name == "BS.AllocatePages":
            cpu.mem_write(x3, struct.pack("<Q", WS_ALLOC_BASE))
            cpu.reg_write(UC_ARM64_REG_X0, 0)
        elif name == "BS.LocateHandleBuffer":
            cpu.mem_write(x3, struct.pack("<Q", 2))
            cpu.mem_write(x4, struct.pack("<Q", self.hbuf_addr))
            cpu.reg_write(UC_ARM64_REG_X0, 0)
        elif name == "BS.HandleProtocol":
            _, proto_ptr, _ = self.pci_handles[x0]
            cpu.mem_write(x2, struct.pack("<Q", proto_ptr))
            cpu.reg_write(UC_ARM64_REG_X0, 0)
        elif name == "PciIo.Pci.Read":
            dev = self.pciio_owner[x0]
            dwords = [0] * 16
            if dev == "ena":
                dwords[0] = (0xEC20 << 16) | 0x1D0F
                dwords[1] = 0x00100006
                dwords[2] = 0x02000000
                dwords[4] = ENA_MMIO | 0x4  # 64-bit BAR0
            else:
                dwords[0] = (0x8061 << 16) | 0x1D0F
                dwords[1] = 0x00100006
                dwords[2] = 0x01080200
                dwords[4] = NVME_MMIO | 0x4
            start_dw = x2 // 4
            buf = b"".join(struct.pack("<I", dwords[start_dw + i]) for i in range(x3))
            cpu.mem_write(x4, buf)
            cpu.reg_write(UC_ARM64_REG_X0, 0)
        elif name in ("PciIo.Pci.Write", "PciIo.Attributes"):
            cpu.reg_write(UC_ARM64_REG_X0, 0)
        elif name == "PciIo.GetLocation":
            dev = self.pciio_owner[x0]
            bus, slot = (0, 5) if dev == "ena" else (0, 4)
            cpu.mem_write(x1, struct.pack("<Q", 0))
            cpu.mem_write(x2, struct.pack("<Q", bus))
            cpu.mem_write(x3, struct.pack("<Q", slot))
            cpu.mem_write(x4, struct.pack("<Q", 0))
            cpu.reg_write(UC_ARM64_REG_X0, 0)
        elif name == "PciIo.GetBarAttributes":
            dev = self.pciio_owner[x0]
            desc_addr = self.bar_descs[dev]
            bar_idx = x1
            mmio_base = (ENA_MMIO if dev == "ena" else NVME_MMIO) if bar_idx == 0 else 0
            mmio_len = 0x4000 if bar_idx == 0 else 0
            desc = bytearray(46)
            desc[0] = 0x8A  # ACPI QWORD Address Space Descriptor
            struct.pack_into("<H", desc, 1, 43)
            struct.pack_into("<Q", desc, 14, mmio_base)
            struct.pack_into("<Q", desc, 38, mmio_len)
            cpu.mem_write(desc_addr, bytes(desc))
            cpu.mem_write(x3, struct.pack("<Q", desc_addr))
            cpu.reg_write(UC_ARM64_REG_X0, 0)
        elif name == "BS.GetMemoryMap":
            cpu.mem_write(x2, struct.pack("<Q", 0x424149))  # MapKey
            cpu.mem_write(x3, struct.pack("<Q", 48))
            cpu.mem_write(x4, struct.pack("<I", 1))
            cpu.reg_write(UC_ARM64_REG_X0, 0)
        elif name == "BS.ExitBootServices":
            require(x1 == 0x424149, "wrong ExitBootServices MapKey")
            self.exited_boot_services = True
            cpu.reg_write(UC_ARM64_REG_X0, 0)

    # --- PL011 UART MMIO ---
    def _on_uart_read(self, cpu: Uc, access: int, addr: int, size: int, value: int, data) -> None:
        if addr == UART_MMIO + 0x18:
            cpu.mem_write(addr, struct.pack("<I", 0))  # TX FIFO always ready

    def _on_uart_write(self, cpu: Uc, access: int, addr: int, size: int, value: int, data) -> None:
        if addr == UART_MMIO:
            self.uart_out.append(value & 0xFF)
            if self.corrupt and self.uart_out == b"F":
                cpu.emu_stop()
            elif self.stop_on_ready and b"[BEACON] Live on TCP :80" in self.uart_out and self.uart_out.endswith(b"\n"):
                self.ready_reached = True
                cpu.emu_stop()

    # --- AWS Nitro NVMe MMIO & Queue Processing ---
    def _on_nvme_read(self, cpu: Uc, access: int, addr: int, size: int, value: int, data) -> None:
        off = addr - NVME_MMIO
        if off == 0x00:
            # CAP: DSTRD = 0 (4-byte stride), MQES = 63
            cpu.mem_write(addr, struct.pack("<Q", 63))
        elif off == 0x14:
            cpu.mem_write(addr, struct.pack("<I", self.nvme_cc))
        elif off == 0x1C:
            cpu.mem_write(addr, struct.pack("<I", self.nvme_csts))

    def _on_nvme_write(self, cpu: Uc, access: int, addr: int, size: int, value: int, data) -> None:
        off = addr - NVME_MMIO
        if off == 0x14:
            self.nvme_cc = value & 0xFFFFFFFF
            self.nvme_csts = 1 if (self.nvme_cc & 1) else 0
            if not (self.nvme_cc & 1):
                self.nvme_acq_tail = 0
                self.nvme_acq_phase = 1
                self.nvme_iocq_tail = 0
                self.nvme_iocq_phase = 1
        elif off == 0x28:
            self.nvme_asq = value
        elif off == 0x30:
            self.nvme_acq = value
        elif off == 0x1000:  # SQ0 (Admin) Tail Doorbell
            slot = (value - 1) & 15
            sqe = bytes(cpu.mem_read(self.nvme_asq + slot * 64, 64))
            cdw0, nsid = struct.unpack_from("<II", sqe, 0)
            prp1 = struct.unpack_from("<Q", sqe, 24)[0]
            opc = cdw0 & 0xFF
            cid = (cdw0 >> 16) & 0xFFFF
            if opc == 0x06:  # Identify Namespace (512B LBA: LBADS = 9)
                ident = bytearray(4096)
                ident[26] = 0
                struct.pack_into("<I", ident, 128, 9 << 16)
                cpu.mem_write(prp1, bytes(ident))
            elif opc == 0x05:  # Create IOCQ
                self.nvme_iocq = prp1
            elif opc == 0x01:  # Create IOSQ
                self.nvme_iosq = prp1
            cqe = struct.pack("<IIHHH", 0, 0, (slot + 1) & 15, 0, cid)
            # wait: NVMe CQE is 16 bytes: DW0(4), DW1(4), SQ_HEAD(2), SQ_ID(2), CID(2), STATUS(2)
            cqe16 = struct.pack("<IIHHHH", 0, 0, (slot + 1) & 15, 0, cid, self.nvme_acq_phase)
            cpu.mem_write(self.nvme_acq + self.nvme_acq_tail * 16, cqe16)
            self.nvme_acq_tail = (self.nvme_acq_tail + 1) & 15
            if self.nvme_acq_tail == 0:
                self.nvme_acq_phase ^= 1
        elif off == 0x1008:  # SQ1 (IO) Tail Doorbell (stride = 4 => 0x1000 + 2*4 = 0x1008)
            slot = (value - 1) & 15
            sqe = bytes(cpu.mem_read(self.nvme_iosq + slot * 64, 64))
            cdw0 = struct.unpack_from("<I", sqe, 0)[0]
            prp1 = struct.unpack_from("<Q", sqe, 24)[0]
            slba = struct.unpack_from("<Q", sqe, 40)[0]
            nlb = (struct.unpack_from("<I", sqe, 48)[0] & 0xFFFF) + 1
            opc = cdw0 & 0xFF
            cid = (cdw0 >> 16) & 0xFFFF
            byte_off = slba * 512
            byte_len = nlb * 512
            if opc == 0x02:  # Read
                chunk = bytes(self.disk[byte_off : byte_off + byte_len])
                cpu.mem_write(prp1, chunk)
            elif opc == 0x01:  # Write
                chunk = bytes(cpu.mem_read(prp1, byte_len))
                self.disk[byte_off : byte_off + byte_len] = chunk
            cqe16 = struct.pack("<IIHHHH", 0, 0, (slot + 1) & 15, 1, cid, self.nvme_iocq_phase)
            cpu.mem_write(self.nvme_iocq + self.nvme_iocq_tail * 16, cqe16)
            self.nvme_iocq_tail = (self.nvme_iocq_tail + 1) & 15
            if self.nvme_iocq_tail == 0:
                self.nvme_iocq_phase ^= 1

    # --- AWS Nitro ENA MMIO & Simulated VPC Network ---
    def _ena_reg_val(self, off: int) -> int:
        if off == 0x00:
            return 0x0200
        if off == 0x08:
            return (48 << 8) | (5 << 1)
        if off == 0x58:
            return self.ena_stat
        return 0

    def _on_ena_read(self, cpu: Uc, access: int, addr: int, size: int, value: int, data) -> None:
        off = addr - ENA_MMIO
        # Simulate Nitro MMIO-readless enforcement by returning 0xFFFFFFFF on direct BAR0 read!
        cpu.mem_write(addr, struct.pack("<I", 0xFFFFFFFF))

    def _on_ena_write(self, cpu: Uc, access: int, addr: int, size: int, value: int, data) -> None:
        off = addr - ENA_MMIO
        val = value & 0xFFFFFFFF
        if off == 0x60:
            self.ena_mmio_resp_lo = val
        elif off == 0x64:
            self.ena_mmio_resp_hi = val
        elif off == 0x5C:  # ENA_REGS_MMIO_REG_READ_OFF (Readless register read!)
            req_id = val & 0xFFFF
            reg_off = (val >> 16) & 0xFFFF
            resp_addr = (self.ena_mmio_resp_hi << 32) | self.ena_mmio_resp_lo
            cpu.mem_write(resp_addr, struct.pack("<HHI", req_id, reg_off, self._ena_reg_val(reg_off)))
        elif off == 0x54:  # DEV_CTL
            self.ena_ctrl = val
            self.ena_stat = 0x09 if (val & 1) else 0x01
            if val & 1:
                self.ena_acq_tail = 0
                self.ena_acq_phase = 1
                self.ena_tx_cq_tail = 0
                self.ena_tx_cq_phase = 1
                self.ena_tx_sq_head = 0
                self.ena_rx_cq_tail = 0
                self.ena_rx_cq_phase = 1
                self.ena_rx_sq_head = 0
                self.ena_rx_sq_tail = 0
        elif off == 0x10:
            self.ena_aq_base = (self.ena_aq_base & 0xFFFFFFFF00000000) | val
        elif off == 0x14:
            self.ena_aq_base = (self.ena_aq_base & 0xFFFFFFFF) | (val << 32)
        elif off == 0x20:
            self.ena_acq_base = (self.ena_acq_base & 0xFFFFFFFF00000000) | val
        elif off == 0x24:
            self.ena_acq_base = (self.ena_acq_base & 0xFFFFFFFF) | (val << 32)
        elif off == 0x2C:  # AQ Doorbell
            slot = (val - 1) & 15
            cmd = bytes(cpu.mem_read(self.ena_aq_base + slot * 64, 64))
            cmd_id = struct.unpack_from("<H", cmd, 0)[0] & 0x0FFF
            opcode = cmd[2]
            rsp = bytearray(64)
            struct.pack_into("<HBBHH", rsp, 0, cmd_id, 0, self.ena_acq_phase, 0, (slot + 1) & 15)
            if opcode == 8:  # GET_FEATURE
                feat_id = cmd[17]
                if feat_id == 1:  # DEVICE_ATTRIBUTES
                    struct.pack_into("<IIIIII", rsp, 8, 1, 2, 0, 0, 48, 48)
                    rsp[32:38] = OUR_MAC
                    struct.pack_into("<I", rsp, 40, 1500)
            elif opcode == 3:  # CREATE_CQ
                words = cmd[5]
                cq_addr = struct.unpack_from("<I", cmd, 12)[0] | (struct.unpack_from("<H", cmd, 16)[0] << 32)
                if words == 2:
                    self.ena_tx_cq_base = cq_addr
                    cq_id = 0
                else:
                    self.ena_rx_cq_base = cq_addr
                    cq_id = 1
                struct.pack_into("<HHIII", rsp, 8, cq_id, 32, 0, 0, 0)
            elif opcode == 1:  # CREATE_SQ
                direction = cmd[4] >> 5
                sq_addr = struct.unpack_from("<I", cmd, 12)[0] | (struct.unpack_from("<H", cmd, 16)[0] << 32)
                if direction == 1:  # TX
                    self.ena_tx_sq_base = sq_addr
                    struct.pack_into("<HHI", rsp, 8, 0, 0, 0x200)  # TX doorbell at +0x200
                else:  # RX
                    self.ena_rx_sq_base = sq_addr
                    struct.pack_into("<HHI", rsp, 8, 1, 0, 0x204)  # RX doorbell at +0x204
            cpu.mem_write(self.ena_acq_base + self.ena_acq_tail * 64, bytes(rsp))
            self.ena_acq_tail = (self.ena_acq_tail + 1) & 15
            if self.ena_acq_tail == 0:
                self.ena_acq_phase ^= 1
        elif off == 0x200:  # TX IO SQ Doorbell
            while self.ena_tx_sq_head != val:
                idx = self.ena_tx_sq_head & 31
                desc = bytes(cpu.mem_read(self.ena_tx_sq_base + idx * 16, 16))
                len_ctrl, meta_ctrl, addr_lo, addr_hi_hdr = struct.unpack("<IIII", desc)
                plen = len_ctrl & 0xFFFF
                req_id = ((meta_ctrl >> 22) & 0x3FF) | (((len_ctrl >> 16) & 0x3F) << 10)
                paddr = addr_lo | ((addr_hi_hdr & 0xFFFF) << 32)
                frame = bytes(cpu.mem_read(paddr, plen))
                self.ena_tx_sq_head += 1
                # Post 8-byte TX CQE
                cqe = struct.pack("<HBBHH", req_id, 0, self.ena_tx_cq_phase, 0, self.ena_tx_sq_head & 0xFFFF)
                cpu.mem_write(self.ena_tx_cq_base + self.ena_tx_cq_tail * 8, cqe)
                self.ena_tx_cq_tail = (self.ena_tx_cq_tail + 1) & 31
                if self.ena_tx_cq_tail == 0:
                    self.ena_tx_cq_phase ^= 1
                self._vpc_handle_egress(frame)
            self._deliver_pending_rx()
        elif off == 0x204:  # RX IO SQ Doorbell
            self.ena_rx_sq_tail = val
            self._deliver_pending_rx()

    def inject_rx_frame(self, frame: bytes) -> None:
        self.pending_rx_frames.append(frame)
        self._deliver_pending_rx()

    def _deliver_pending_rx(self) -> None:
        while self.pending_rx_frames and self.ena_rx_sq_head != self.ena_rx_sq_tail:
            frame = self.pending_rx_frames.pop(0)
            idx = self.ena_rx_sq_head & 31
            desc = bytes(self.cpu.mem_read(self.ena_rx_sq_base + idx * 16, 16))
            max_len, _, _, req_id, _, addr_lo, addr_hi, _ = struct.unpack("<HBBHHIIH", desc[:18] if False else desc + b"\x00\x00")[:8]
            # Exact struct ena_eth_io_rx_desc: u16 len, u8 rsvd, u8 ctrl, u16 req_id, u16 rsvd, u32 lo, u16 hi, u16 rsvd
            max_len, _, _, req_id, _, addr_lo, addr_hi, _ = struct.unpack("<HBBHHIHH", desc)
            paddr = addr_lo | (addr_hi << 32)
            data = frame[:max_len]
            self.cpu.mem_write(paddr, data)
            self.ena_rx_sq_head += 1
            # Post 16-byte RX CQE: status = FIRST(1<<26) | LAST(1<<27) | BUFFER(1<<30) | (phase<<24)
            status = (1 << 30) | (1 << 27) | (1 << 26) | (self.ena_rx_cq_phase << 24)
            cqe = struct.pack("<IHHIHBB", status, len(data), req_id, 0, 0, 0, 0)
            self.cpu.mem_write(self.ena_rx_cq_base + self.ena_rx_cq_tail * 16, cqe)
            self.ena_rx_cq_tail = (self.ena_rx_cq_tail + 1) & 31
            if self.ena_rx_cq_tail == 0:
                self.ena_rx_cq_phase ^= 1

    def _vpc_handle_egress(self, frame: bytes) -> None:
        if len(frame) < 14:
            return
        ethertype = struct.unpack_from(">H", frame, 12)[0]
        if ethertype == 0x0806 and len(frame) >= 42:  # ARP
            oper = struct.unpack_from(">H", frame, 20)[0]
            sip = struct.unpack_from(">I", frame, 28)[0]
            tip = struct.unpack_from(">I", frame, 38)[0]
            if oper == 1 and tip == GW_IP:
                reply = (
                    OUR_MAC + GW_MAC + struct.pack(">H", 0x0806)
                    + struct.pack(">HHBBH", 1, 0x0800, 6, 4, 2)
                    + GW_MAC + struct.pack(">I", GW_IP)
                    + OUR_MAC + struct.pack(">I", sip)
                )
                self.inject_rx_frame(reply)
            elif oper == 2:
                self.client_rx_frames.append(frame)
            return

        if ethertype != 0x0800 or len(frame) < 34:
            return
        ihl = (frame[14] & 0x0F) * 4
        tot_len = struct.unpack_from(">H", frame, 16)[0]
        proto = frame[23]
        src_ip, dst_ip = struct.unpack_from(">II", frame, 26)
        ip_payload = frame[14 + ihl : 14 + tot_len]

        # 1. DHCPv4 Server (UDP 68 -> 67)
        if proto == 17 and len(ip_payload) >= 248:
            sport, dport = struct.unpack_from(">HH", ip_payload, 0)
            if sport == 68 and dport == 67:
                bootp = ip_payload[8:]
                xid = struct.unpack_from(">I", bootp, 4)[0]
                opts = bootp[240:]
                mtype = 0
                i = 0
                while i < len(opts) and opts[i] != 255:
                    if opts[i] == 0:
                        i += 1
                        continue
                    code, olen = opts[i], opts[i + 1]
                    if code == 53:
                        mtype = opts[i + 2]
                    i += 2 + olen
                if mtype in (1, 3):
                    reply_type = 2 if mtype == 1 else 5
                    rep = bytearray(240)
                    rep[0], rep[1], rep[2] = 2, 1, 6
                    struct.pack_into(">I", rep, 4, xid)
                    struct.pack_into(">I", rep, 16, OUR_IP)
                    rep[28:34] = OUR_MAC
                    rep[236:240] = b"\x63\x82\x53\x63"
                    ropts = (
                        bytes([53, 1, reply_type])
                        + bytes([54, 4]) + struct.pack(">I", GW_IP)
                        + bytes([1, 4]) + struct.pack(">I", SUBNET_MASK)
                        + bytes([3, 4]) + struct.pack(">I", GW_IP)
                        + b"\xff"
                    )
                    udp_body = bytes(rep) + ropts
                    udp_hdr = struct.pack(">HHHH", 67, 68, 8 + len(udp_body), 0)
                    self.inject_rx_frame(build_ip4_pkt(GW_MAC, OUR_MAC, GW_IP, 0xFFFFFFFF, 17, udp_hdr + udp_body))
                return

        # 2. AWS Nitro IMDSv2 Server (169.254.169.254:80)
        if proto == 6 and dst_ip == IMDS_IP and len(ip_payload) >= 20:
            sport, dport, seq, ack, off_b, flags = struct.unpack_from(">HHIIBB", ip_payload, 0)
            thlen = (off_b >> 4) * 4
            tdata = ip_payload[thlen:]
            if flags & 0x02:  # SYN
                self.imds_sport = sport
                self.imds_peer_seq = (seq + 1) & 0xFFFFFFFF
                synack = build_tcp_pkt(GW_MAC, OUR_MAC, IMDS_IP, src_ip, 80, sport, self.imds_seq, self.imds_peer_seq, 0x12)
                self.imds_seq += 1
                self.inject_rx_frame(synack)
            elif len(tdata) > 0:
                self.imds_peer_seq = (seq + len(tdata)) & 0xFFFFFFFF
                req_text = tdata.decode("latin-1")
                if req_text.startswith("PUT /latest/api/token "):
                    if self.imds_fail_first_503:
                        self.imds_fail_first_503 = False
                        body = b"transient nitro attach"
                        status = "503 Service Unavailable"
                    else:
                        body = IMDS_TOKEN.encode("ascii")
                        status = "200 OK"
                elif req_text.startswith("GET /latest/meta-data/instance-id "):
                    require(f"X-aws-ec2-metadata-token: {IMDS_TOKEN}" in req_text, "missing IMDSv2 token header")
                    body = INSTANCE_ID.encode("ascii")
                    status = "200 OK"
                elif req_text.startswith("GET /latest/user-data "):
                    require(f"X-aws-ec2-metadata-token: {IMDS_TOKEN}" in req_text, "missing IMDSv2 token header")
                    if self.user_data is not None:
                        body = self.user_data
                        status = "200 OK"
                    else:
                        body = b"not found"
                        status = "404 Not Found"
                else:
                    body = b"bad"
                    status = "400 Bad Request"
                http_resp = f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii") + body
                pkt = build_tcp_pkt(GW_MAC, OUR_MAC, IMDS_IP, src_ip, 80, sport, self.imds_seq, self.imds_peer_seq, 0x19, http_resp)
                self.imds_seq += len(http_resp) + 1
                self.inject_rx_frame(pkt)
            return

        # 3. External Visitor / AI Client Traffic
        if dst_ip == CLIENT_IP:
            self.client_rx_frames.append(frame)

    def boot(self) -> str:
        entry = EFI_LOAD_BASE + 0x1000
        self.cpu.emu_start(entry, UEFI_MEM_BASE + 0xFF000, count=80_000_000)
        return self.uart_out.decode("latin-1")

    def step_os(self, instructions: int = 800_000) -> None:
        pc = self.cpu.reg_read(UC_ARM64_REG_PC)
        self.stop_on_ready = False
        self.cpu.emu_start(pc, UEFI_MEM_BASE + 0xFF000, count=instructions)

    def http_exchange(self, raw_request: bytes, sport: int, segment_size: int = 1400) -> tuple[int, dict[str, str], bytes]:
        """Run a real multi-segment TCP 3-way handshake + HTTP/1.1 request/response over simulated Nitro ENA!"""
        self.client_rx_frames.clear()
        c_seq = 0x100000 + sport * 17
        # 1. Send SYN
        self.inject_rx_frame(build_tcp_pkt(GW_MAC, OUR_MAC, CLIENT_IP, OUR_IP, sport, 80, c_seq, 0, 0x02))
        self.step_os(300_000)
        require(self.client_rx_frames, "missing SYN-ACK from BAIFAI OS TCP :80")
        synack = self.client_rx_frames.pop(0)
        ihl = (synack[14] & 0x0F) * 4
        s_seq = struct.unpack_from(">I", synack, 14 + ihl + 4)[0]
        s_flags = synack[14 + ihl + 13]
        require((s_flags & 0x12) == 0x12, f"expected SYN|ACK, got flags {s_flags:#x}")
        c_seq += 1
        s_next = (s_seq + 1) & 0xFFFFFFFF

        # 2. Send ACK + segmented HTTP request (tests real multi-segment TCP reassembly!)
        for off in range(0, len(raw_request), segment_size):
            chunk = raw_request[off : off + segment_size]
            self.inject_rx_frame(build_tcp_pkt(GW_MAC, OUR_MAC, CLIENT_IP, OUR_IP, sport, 80, c_seq, s_next, 0x18, chunk))
            c_seq += len(chunk)
            self.step_os(1_200_000)

        # 3. Reassemble TCP response segments from BAIFAI OS & verify every TCP checksum!
        resp_buf = bytearray()
        saw_fin = False
        for pkt in self.client_rx_frames:
            p_ihl = (pkt[14] & 0x0F) * 4
            p_tot = struct.unpack_from(">H", pkt, 16)[0]
            require(inet_checksum(pkt[14 : 14 + p_ihl]) == 0, "corrupt IPv4 header checksum from BAIFAI OS")
            tcp_seg = pkt[14 + p_ihl : 14 + p_tot]
            pseudo = struct.pack(">IIBBH", OUR_IP, CLIENT_IP, 0, 6, len(tcp_seg))
            require(inet_checksum(pseudo + tcp_seg) == 0, "corrupt TCP checksum from BAIFAI OS")
            t_off = (tcp_seg[12] >> 4) * 4
            t_flags = tcp_seg[13]
            payload = tcp_seg[t_off:]
            if payload:
                resp_buf.extend(payload)
            if t_flags & 0x01:
                saw_fin = True

        require(resp_buf and saw_fin, f"incomplete HTTP TCP response ({len(resp_buf)}B, fin={saw_fin})")
        head, body = bytes(resp_buf).split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        status = int(lines[0].split()[1])
        headers = {}
        for line in lines[1:]:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
        return status, headers, body


def main() -> None:
    efi_bytes = (OUT / "BOOTAA64.EFI").read_bytes()
    disk_bytes = bytearray((ROOT / "target/baifai-os-aws-arm64.raw").read_bytes())
    kernel_ref = efi_bytes[0x1000 + 0 : 0x1000]  # compute exact reference below

    # 1. Verify damaged instruction stream halts immediately with 'F' without running corrupted code
    for mode in ("opcode", "operand"):
        bad = NitroHardwareSimulator(efi_bytes, bytearray(4096), corrupt=mode)
        out = bad.boot()
        require(out == "F" and not bad.ready_reached, f"corrupted {mode} was not rejected: {out!r}")

    # 2. Full Cold Boot #1 on clean disk (no User-Data -> authenticates with IMDSv2 instance-id)
    sim1 = NitroHardwareSimulator(efi_bytes, disk_bytes)
    uart1 = sim1.boot()
    require(sim1.exited_boot_services and sim1.ready_reached, f"boot #1 did not reach live Beacon:\n{uart1}")
    require(len(sim1.gen_observed) == 2, f"expected both Gen1 and Gen2 BAIFAI code banks to execute, got {sim1.gen_observed}")

    # Verify byte-for-byte equality of both self-reassembled native banks in RAM
    k_begin = sim1.syms["kernel_begin"]
    k_size = sim1.syms["kernel_end"] - k_begin
    ref_code = bytes(sim1.cpu.mem_read(EFI_LOAD_BASE + k_begin, k_size))
    bank1 = bytes(sim1.cpu.mem_read(WS_ALLOC_BASE + 0x040000, k_size))
    bank2 = bytes(sim1.cpu.mem_read(WS_ALLOC_BASE + 0x080000, k_size))
    require(ref_code == bank1 == bank2 and len(ref_code) == 4762 * 4, "Gen1/Gen2 native reassembly mismatch")
    require(f"DHCP IP=172.31.16.42 GW=172.31.16.1 IMDS={INSTANCE_ID}" in uart1, f"unexpected boot banner:\n{uart1}")

    # 3. Test ARP Responder & ICMP Echo (ping) Responder
    sim1.client_rx_frames.clear()
    arp_req = (
        b"\xff\xff\xff\xff\xff\xff" + CLIENT_MAC + struct.pack(">H", 0x0806)
        + struct.pack(">HHBBH", 1, 0x0800, 6, 4, 1)
        + CLIENT_MAC + struct.pack(">I", CLIENT_IP)
        + b"\x00" * 6 + struct.pack(">I", OUR_IP)
    )
    sim1.inject_rx_frame(arp_req)
    sim1.step_os(200_000)
    require(len(sim1.client_rx_frames) == 1 and sim1.client_rx_frames[0][22:28] == OUR_MAC, "ARP reply failed")

    sim1.client_rx_frames.clear()
    icmp_echo = struct.pack(">BBHHH", 8, 0, 0, 0x42, 1) + b"BAIFAI-PING-PAYLOAD"
    icmp_echo = icmp_echo[:2] + struct.pack(">H", inet_checksum(icmp_echo)) + icmp_echo[4:]
    sim1.inject_rx_frame(build_ip4_pkt(GW_MAC, OUR_MAC, CLIENT_IP, OUR_IP, 1, icmp_echo))
    sim1.step_os(200_000)
    require(len(sim1.client_rx_frames) == 1, "ICMP echo reply missing")
    icmp_rep = sim1.client_rx_frames[0][34:]
    require(icmp_rep[0] == 0 and inet_checksum(icmp_rep) == 0 and b"BAIFAI-PING-PAYLOAD" in icmp_rep, "bad ICMP reply")

    # 4. Test Default Beacon Website, ETag 304, Directory 301 Redirect, /404.html Policy, & Discovery
    st, hdrs, body = sim1.http_exchange(b"GET / HTTP/1.1\r\nHost: example.com\r\n\r\n", 51001)
    require(st == 200 and b"Beacon is live on BAIFAI OS." in body, f"GET / failed: {st}")
    require(hdrs.get("x-content-type-options") == "nosniff" and "content-security-policy" in hdrs, "missing security headers")
    etag = hdrs["etag"]

    st304, _, body304 = sim1.http_exchange(f"GET / HTTP/1.1\r\nHost: example.com\r\nIf-None-Match: {etag}\r\n\r\n".encode(), 51002)
    require(st304 == 304 and body304 == b"", f"expected 304 empty body, got {st304} {len(body304)}B")

    st301, h301, _ = sim1.http_exchange(b"GET /docs HTTP/1.1\r\nHost: example.com\r\n\r\n", 51003)
    require(st301 == 301 and h301.get("location") == "/docs/", f"expected 301 /docs/, got {st301} {h301}")

    st404, _, _ = sim1.http_exchange(b"GET /404.html HTTP/1.1\r\nHost: example.com\r\n\r\n", 51004)
    require(st404 == 404, "direct /404.html must return 404 per Beacon policy")

    st_wk, _, wk_body = sim1.http_exchange(b"GET /.well-known/baifai.json HTTP/1.1\r\nHost: example.com\r\n\r\n", 51005)
    wk = json.loads(wk_body)
    require(st_wk == 200 and wk["c_bytes"] == 0 and wk["rust_bytes"] == 0 and wk["mcp_endpoint"] == "/mcp", "bad discovery JSON")

    # 5. Test Unauthenticated Rejection (401) on both MCP and REST
    unauth_rpc = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "baifai_put_file", "arguments": {"path": "/index.html", "content": "pwn"}}
    }).encode()
    st_u1, _, _ = sim1.http_exchange(
        f"POST /mcp HTTP/1.1\r\nHost: example.com\r\nContent-Length: {len(unauth_rpc)}\r\n\r\n".encode() + unauth_rpc,
        51006,
    )
    require(st_u1 == 401, f"expected 401 for unauthenticated MCP mutation, got {st_u1}")

    # 6. Authenticated AI MCP Session: initialize -> tools/list -> baifai_put_file -> multi-segment REST PUT -> baifai_configure (rotate token) -> baifai_commit!
    def mcp_call(payload: dict, token: str, port: int) -> tuple[int, dict]:
        raw = json.dumps(payload).encode("utf-8")
        req = (
            f"POST /mcp HTTP/1.1\r\nHost: example.com\r\nAuthorization: Bearer {token}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(raw)}\r\n\r\n"
        ).encode("ascii") + raw
        s, _, b = sim1.http_exchange(req, port)
        return s, json.loads(b)

    s_init, r_init = mcp_call({"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {}}, INSTANCE_ID, 51010)
    require(s_init == 200 and r_init["id"] == 10 and r_init["result"]["serverInfo"]["name"] == "baifai-os-beacon", "MCP init failed")

    s_tl, r_tl = mcp_call({"jsonrpc": "2.0", "id": 11, "method": "tools/list", "params": {}}, INSTANCE_ID, 51011)
    tool_names = {t["name"] for t in r_tl["result"]["tools"]}
    require(s_tl == 200 and "baifai_put_file" in tool_names and "baifai_commit" in tool_names, "MCP tools/list incomplete")

    custom_home = "<!doctype html><html><head><link rel=\"stylesheet\" href=\"/assets/theme.css\"></head><body><h1>Customer AI Website on Pure BAIFAI OS</h1><p>Configured via MCP!</p></body></html>\n"
    s_put1, r_put1 = mcp_call({
        "jsonrpc": "2.0", "id": 12, "method": "tools/call",
        "params": {"name": "baifai_put_file", "arguments": {"path": "/index.html", "content": custom_home}}
    }, INSTANCE_ID, 51012)
    require(s_put1 == 200 and not r_put1["result"]["isError"], f"MCP baifai_put_file /index.html failed: {r_put1}")

    custom_about = "<!doctype html><html><body><h1>About Our Pure-BAIFAI Server</h1></body></html>\n"
    s_put2, r_put2 = mcp_call({
        "jsonrpc": "2.0", "id": 13, "method": "tools/call",
        "params": {"name": "baifai_put_file", "arguments": {"path": "/about/index.html", "content": custom_about}}
    }, INSTANCE_ID, 51013)
    require(s_put2 == 200 and not r_put2["result"]["isError"], "MCP baifai_put_file /about/index.html failed")

    # Multi-segment 3,200-byte CSS upload (sent in 900-byte TCP segments!)
    big_css = ("/* BAIFAI OS Multi-Segment Asset */\n" + "body { background: #09111f; color: #f8fafc; }\n" * 70).encode("utf-8")
    put_css_req = (
        f"PUT /_baifai/site/assets/theme.css HTTP/1.1\r\nHost: example.com\r\n"
        f"Authorization: Bearer {INSTANCE_ID}\r\nContent-Length: {len(big_css)}\r\n\r\n"
    ).encode("ascii") + big_css
    st_css, _, _ = sim1.http_exchange(put_css_req, 51014, segment_size=900)
    require(st_css == 201, f"multi-segment PUT expected 201, got {st_css}")

    # Rotate admin bearer token + set cache_mode=1 (max-age=3600) via MCP baifai_configure
    ROTATED_TOKEN = "baifai-customer-rotated-secret-2026"
    s_cfg, r_cfg = mcp_call({
        "jsonrpc": "2.0", "id": 15, "method": "tools/call",
        "params": {"name": "baifai_configure", "arguments": {"cache_mode": 1, "rotate_token": ROTATED_TOKEN}}
    }, INSTANCE_ID, 51015)
    require(s_cfg == 200 and not r_cfg["result"]["isError"], "MCP baifai_configure failed")

    # Commit atomically to two-bank NVMe storage using the newly rotated token!
    s_com, r_com = mcp_call({
        "jsonrpc": "2.0", "id": 16, "method": "tools/call",
        "params": {"name": "baifai_commit", "arguments": {}}
    }, ROTATED_TOKEN, 51016)
    committed_info = json.loads(r_com["result"]["content"][0]["text"])
    require(
        s_com == 200 and committed_info["generation"] == 1 and committed_info["active_bank"] == 1 and committed_info["nvme_commits"] == 1,
        f"NVMe commit mismatch: {committed_info}",
    )

    # 7. Simulate Cold Hardware Reboot (brand new CPU + empty RAM + transient 503 on first IMDSv2 request!)
    sim2 = NitroHardwareSimulator(efi_bytes, disk_bytes)
    sim2.imds_fail_first_503 = True
    uart2 = sim2.boot()
    require(sim2.ready_reached and "[NVME] Persistent storage bank=1 gen=1" in uart2,
            f"cold reboot failed to recover NVMe Bank 1 gen 1:\n{uart2}")

    # Verify AI-published website + multi-segment CSS + 301 redirect + rotated token all survived cold reboot!
    st_r1, h_r1, b_r1 = sim2.http_exchange(b"GET / HTTP/1.1\r\nHost: example.com\r\n\r\n", 52001)
    require(st_r1 == 200 and b_r1 == custom_home.encode("utf-8") and "max-age=3600" in h_r1.get("cache-control", ""),
            "custom homepage or cache policy lost across cold reboot")

    st_r2, h_r2, _ = sim2.http_exchange(b"GET /about HTTP/1.1\r\nHost: example.com\r\n\r\n", 52002)
    require(st_r2 == 301 and h_r2.get("location") == "/about/", "directory redirect lost after reboot")

    st_r3, _, b_r3 = sim2.http_exchange(b"GET /assets/theme.css HTTP/1.1\r\nHost: example.com\r\n\r\n", 52003)
    require(st_r3 == 200 and b_r3 == big_css, f"multi-segment CSS mismatch after reboot ({len(b_r3)} vs {len(big_css)})")

    # Old initial EC2 instance-id token must now be rejected (401) because rotated NVMe token is active!
    st_old, _, _ = sim2.http_exchange(
        f"GET /_baifai/status HTTP/1.1\r\nHost: example.com\r\nAuthorization: Bearer {INSTANCE_ID}\r\n\r\n".encode(),
        52004,
    )
    st_new, _, b_new = sim2.http_exchange(
        f"GET /_baifai/status HTTP/1.1\r\nHost: example.com\r\nAuthorization: Bearer {ROTATED_TOKEN}\r\n\r\n".encode(),
        52005,
    )
    require(st_old == 401 and st_new == 200 and json.loads(b_new)["generation"] == 1, "rotated token persistence check failed")

    # 8. Simulate Torn Power-Loss Write on Bank B (Bank B written with valid=0 or corrupted payload -> Reboot must keep Bank A!)
    bank_b_off = 0x30000 * 512
    disk_bytes[bank_b_off : bank_b_off + 4096] = disk_bytes[0x20000 * 512 : 0x20000 * 512 + 4096]
    disk_bytes[bank_b_off + 0x80] ^= 0xFF  # Corrupt a directory byte in Bank B
    sim3 = NitroHardwareSimulator(efi_bytes, disk_bytes)
    uart3 = sim3.boot()
    require("[NVME] Persistent storage bank=1 gen=1" in uart3, f"failed to fall back from corrupted Bank B:\n{uart3}")

    report = {
        "efi_sha256": hashlib.sha256(efi_bytes).hexdigest(),
        "efi_load_base": hex(EFI_LOAD_BASE),
        "uefi_handoff_checked": True,
        "exit_boot_services_checked": True,
        "damaged_opcode_rejected": True,
        "damaged_operand_rejected": True,
        "equal_generations": 2,
        "rebuilt_a64_words": 4762,
        "ena_mmio_readless_checked": True,
        "dhcp_lease_checked": True,
        "arp_and_icmp_checked": True,
        "imdsv2_bootstrap_checked": True,
        "beacon_static_301_304_404_checked": True,
        "mcp_ai_website_deploy_checked": True,
        "multi_segment_tcp_upload_and_download_checked": True,
        "nvme_two_bank_cold_reboot_persistence_checked": True,
        "nvme_torn_write_recovery_checked": True,
        "boot1_uart": uart1,
        "reboot_uart": uart2,
    }
    (OUT / "emulation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
