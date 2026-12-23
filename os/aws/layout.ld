ENTRY(_start)

PHDRS {
    text   PT_LOAD FLAGS(5);
    rodata PT_LOAD FLAGS(4);
    stack  PT_GNU_STACK FLAGS(6);
}

SECTIONS {
    . = 0x1000;
    .text : ALIGN(16) {
        *(.text.boot)
        . = ALIGN(16);
        *(.text.kernel)
    } :text

    . = ALIGN(4096);
    .rodata : ALIGN(16) {
        *(.rodata.ops)
        . = ALIGN(16);
        *(.rodata.boot)
        . = ALIGN(16);
        *(.rodata.site)
    } :rodata

    /DISCARD/ : {
        *(.comment*)
        *(.note*)
        *(.eh_frame*)
    }
}
