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
