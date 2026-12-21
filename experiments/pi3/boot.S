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
#include "uart.inc"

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
