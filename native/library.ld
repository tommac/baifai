/* A freestanding PIC code library. No firmware entry, data or boot stub. */
ENTRY(kernel_begin)
SECTIONS {
    . = 0x80000;
    .text : { *(.text.kernel) }
    /DISCARD/ : { *(.rodata.ops) *(.comment) *(.note*) *(.eh_frame*) }
    ASSERT(kernel_begin == ADDR(.text), "unexpected section before code")
    ASSERT(kernel_end == ADDR(.text) + SIZEOF(.text), "unexpected trailing code")
}
