ENTRY(_start)
PHDRS {
    native PT_LOAD FLAGS(5);
    records PT_LOAD FLAGS(4);
    stack PT_GNU_STACK FLAGS(6);
}
SECTIONS {
    . = 0x80000;
    .text : {
        KEEP(*boot.o(.text.boot))
        boot_end = .;
        *kernel.o(.text.kernel)
    } :native
    .rodata : { *kernel.o(.rodata.ops) } :records
    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
    .unexpected : { *(.text .text.* .rodata .rodata.* .data .data.* .bss .bss.* .got .got.*) } :NONE
    ASSERT(SIZEOF(.unexpected) == 0, "unexpected runtime code or data")
    ASSERT(_start == 0x80000 && boot_end == kernel_begin, "bad firmware entry or boot extent")
    ASSERT(kernel_end == ops_begin && ops_end == ADDR(.rodata) + SIZEOF(.rodata), "unexpected kernel payload")
    ASSERT(. <= 0x100000, "image overlaps scratch space")
    kernel_size = kernel_end - kernel_begin;
    ASSERT(kernel_size == ops_end - ops_begin, "translation length mismatch")
    ASSERT(kernel_size > 0 && kernel_size <= 0x40000, "invalid kernel size")
    stage1 = 0x100000;
    stage2 = 0x140000;
    journal_ram = 0x180000;
}
