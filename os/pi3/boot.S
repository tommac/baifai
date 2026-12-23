// ARM64 Pi 3B. Only the board shim touches memory outside the shared stack.
// x19 PL011, x20 relocated code delta, x21 state, x22 journal address.
.section .text.boot,"ax"
.global _start
_start:
    msr daifset, #15
    mrs x9, mpidr_el1
    tst x9, #3
    b.ne park
    mov x9, #0x80000
    mov sp, x9
#include "uart.inc"

    // Generate all functions, including the emitter itself, into two banks.
    mov x20, #0
    ldr x23, =stage1
    bl rebuild
    ldr x23, =stage2
    bl rebuild
    adr x9, banner
print:
    ldrb w0, [x9], #1
    cbz w0, start
    bl putc
    b print

// Original and rebuilt text are position independent. Generated functions
// use only caller-saved registers. x20 is installed only after comparison.
.macro invoke symbol
    adr x12, bf_\symbol
    add x12, x12, x20
    blr x12
.endm

rebuild:
    stp x29, x30, [sp, #-16]!
    adr x24, ops_begin
    adr x25, kernel_begin
    ldr x26, =kernel_size
    mov x27, #0
encode:
    ldr w0, [x24, x27]
    lsr x1, x27, #2
    invoke emit
    cbz w0, fail
    str w0, [x23, x27]
    add x27, x27, #4
    cmp x27, x26
    b.lo encode
    dsb sy
    mov x27, #0
compare:
    ldr w10, [x23, x27]
    ldr w11, [x25, x27]
    cmp w10, w11
    b.ne fail
    add x27, x27, #4
    cmp x27, x26
    b.lo compare
    mov x27, #0
clean:
    add x10, x23, x27
    dc cvau, x10
    add x27, x27, #64
    cmp x27, x26
    b.lo clean
    dsb sy
    ic iallu
    dsb sy
    isb
    sub x20, x23, x25
    ldp x29, x30, [sp], #16
    ret
fail:
    mov w0, #'F'
    bl putc
park:
    wfe
    b park

start:
    ldr x22, =journal_ram
    str xzr, [x22]             // volatile storage, cold boot
    invoke initial
    mov x21, x0
    mov x23, #0                // boot event index
    ldr x24, =0x3f003004       // BCM2837 system timer CLO
    ldr w25, [x24]
    mov x26, #0                // BAIFAI receiver state
    mov w27, w25               // time of last byte, modulo 2^32
    mov w0, #'S'
    bl putc
tick:
    mov x28, #-1               // no input
    ubfx x9, x21, #46, #2
    cbnz x9, run
    cmp x23, #5
    b.hs poll
    mov x0, x23
    mov x1, x21
    invoke demo
    mov x28, x0
    add x23, x23, #1
    b run
poll:
    mov x29, #5                // bound reads even under continuous noise
read_uart:
    ldr w9, [x19, #0x18]
    tbnz w9, #4, idle
    ldr w1, [x19]              // include framing, break and overrun flags
    and w1, w1, #0xfff
    ldr w9, [x24]
    sub w2, w9, w27
    mov w27, w9
    mov x0, x26
    invoke receive
    mov x26, x0
    lsr x9, x26, #32
    cmp x9, #5
    b.eq complete
    subs x29, x29, #1
    b.ne read_uart
    b run
idle:
    // Expire partial frames even if the timer wraps during a long silence.
    cbz x26, run
    mov x0, x26
    mov w1, #4096
    ldr w9, [x24]
    sub w2, w9, w27
    invoke receive
    mov x26, x0
    b run
complete:
    mov w28, w26
    mov x26, #0
run:
    mov x3, #0
    and x9, x28, #255
    cmp x9, #2
    b.ne dispatch
    // Check replacement against the entire input domain, inside the kernel.
    mov x29, #0
trial:
    ubfx x0, x28, #16, #8
    mov x1, x29
    invoke trial
    mov x3, x0
    cbz x0, dispatch
    add x29, x29, #1
    cmp x29, #256
    b.lo trial
dispatch:
    mov x0, x21
    mov x1, x28
    ldr x2, [x22]
    invoke step
    mov x21, x0
    and w0, w0, #255
    cbz w0, wait
    cmp w0, #'C'
    b.ne publish
    mov x0, x21
    ldr x1, [x22]
    invoke pending
    mov x29, x0
    ldr x0, [x22]
    mov x1, x29
    mov x2, #0
    invoke journal
    str x0, [x22]
    dsb sy
    ldr x0, [x22]
    mov x1, x29
    mov x2, #1
    invoke journal
    str x0, [x22]
    dsb sy
    mov w0, #'C'
publish:
    cmp w0, #'Y'               // one-shot timer capability granted to ingress
    b.ne normal
    bl putc
    ldr w0, [x24]
    and w0, w0, #255
    bl putc
    b wait
normal:
    bl putc
    mov x0, #8
    mov x1, x21
    invoke transmit
    cmp x0, #256
    b.hs wait
    bl putc
wait:
    add w25, w25, #1000
1:  ldr w9, [x24]
    subs w9, w9, w25
    b.mi 1b
    b tick
putc:
    // A stalled UART cannot stall the scheduler indefinitely.
    mov w10, #65535
1:  ldr w11, [x19, #0x18]
    tbz w11, #5, 2f
    subs w10, w10, #1
    b.ne 1b
    ret
2:  str w0, [x19]
    dmb sy
    ret
banner:
    .asciz "BAIFAI OS 3B\r\n"
