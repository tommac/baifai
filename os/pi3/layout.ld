ENTRY(_start)
SECTIONS {
    . = 0x80000;
    .text : { KEEP(*(.text.boot)) *(.text.kernel) *(.text .text.*) }
    .rodata : { *(.rodata.ops) *(.rodata .rodata.*) }
    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
    ASSERT(_start == 0x80000, "bad firmware entry")
    ASSERT(. <= 0x100000, "image overlaps scratch space")
    kernel_size = kernel_end - kernel_begin;
    ASSERT(kernel_size == ops_end - ops_begin, "translation length mismatch")
    ASSERT(kernel_size > 0 && kernel_size <= 0x40000, "invalid kernel size")
    stage1 = 0x100000;
    stage2 = 0x140000;
    journal_ram = 0x180000;
}
