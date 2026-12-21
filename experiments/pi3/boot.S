// Raspberry Pi 3B firmware entry, AArch64, identity mapped with MMU off.
// The generated kernel is pure. Only this board layer accesses MMIO.
.section .text.boot,"ax"
.global _start
_start:
    b cold
    b bf_tick                 // callable verification entry at image + 4
cold:
    msr daifset, #15
    mrs x9, mpidr_el1
    tst x9, #3
    b.ne park
    mov x9, #0x80000
    mov sp, x9
    ldr x19, =0x3f201000      // PL011
    str wzr, [x19, #0x30]     // CR, disabled while configuring
    ldr x10, =0x3f200000      // GPIO 14 (TX), 15 (RX) to ALT0
    ldr w9, [x10, #4]
    mov w11, #0x3f000
    bic w9, w9, w11
    ldr w11, =0x24000
    orr w9, w9, w11
    str w9, [x10, #4]
    str wzr, [x10, #0x94]
    mov w9, #200
1:  subs w9, w9, #1
    b.ne 1b
    mov w9, #0xc000
    str w9, [x10, #0x98]
    mov w9, #200
2:  subs w9, w9, #1
    b.ne 2b
    str wzr, [x10, #0x98]
    dmb sy

    mov w9, #0x7ff
    str w9, [x19, #0x44]      // clear pending UART interrupts
    str wzr, [x19, #0x38]     // poll only
    mov w9, #26               // 48 MHz / (16 * 115200) = 26 + 3/64
    str w9, [x19, #0x24]
    mov w9, #3
    str w9, [x19, #0x28]
    mov w9, #0x70             // 8N1 + FIFO
    str w9, [x19, #0x2c]
    mov w9, #0x301
    str w9, [x19, #0x30]
    dmb sy

    adr x20, banner
3:  ldrb w0, [x20], #1
    cbz w0, start_tasks
    bl putc
    b 3b
start_tasks:
    ldr x20, =0x3f003004      // BCM2837 system timer CLO, microseconds
    mov x21, #0               // state
    mov x22, #0               // logical tick
    ldr w24, =250000          // 4 Hz
    ldr w23, [x20]
run:
    mov x0, x21
    mov x1, x22
    bl bf_tick
    mov x21, x0
    add x22, x22, #1
    and w0, w0, #255
    bl putc
    add w23, w23, w24
wait_tick:
    ldr w9, [x20]
    subs w9, w9, w23          // modular signed delta tolerates timer rollover
    b.mi wait_tick
    b run
putc:
    ldr w9, [x19, #0x18]
    tbnz w9, #5, putc         // TX FIFO full
    str w0, [x19]
    dmb sy
    ret
park:
    wfe
    b park
banner:
    .asciz "BAIFAI Pi 3\r\n"
