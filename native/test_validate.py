"""Hand-encoded A64 decoder vectors and negative tests. No assembler dependency."""
import copy
import struct
import unittest

if __package__:
    from .validate import linked_text, validate
else:
    from validate import linked_text, validate


def fn(name, argc, rows, result):
    return dict(bind=name, k="fn", eff=[], out="i64", **{"in": ["i64"] * argc},
                body={"b": [dict(p=[], i=rows, t=["ret", result])]})


def module(*functions):
    return dict(ir_version=2, declarations=list(functions))


def text(*words):
    return struct.pack(f"<{len(words)}I", *words)


# SUB SP,#32, save LR, X0, X1. Load the two arguments into x9 and x10.
ARGS = text(0xD10083FF, 0xF90003FE, 0xF90007E0, 0xF9000BE1, 0xF94007E9, 0xF9400BEA)
# Store x9 and return through x0, popping the frame and restoring LR.
RETURN = text(0xF9000FE9, 0xF9400FE0, 0xF94003FE, 0x910083FF, 0xD65F03C0)
ADD = ARGS + text(0x8B0A0129) + RETURN
PLUS = fn("plus", 2, [[0, "wadd", "$0", "$1"]], "%0")
# A separate wrapper calling plus with its own two arguments.
CALL = text(0xD10083FF, 0xF90003FE, 0xF90007E0, 0xF9000BE1, 0xF94007E0, 0xF9400BE1)
WRAP = fn("wrap", 2, [[0, "call", "@sum", "$0", "$1"]], "%0")


def flip(data, bit):
    changed = bytearray(data)
    changed[bit // 8] ^= 1 << (bit % 8)
    return bytes(changed)


class TranslationTests(unittest.TestCase):
    def test_all_word_operators(self):
        for op, word in (("wadd", 0x8B0A0129), ("wsub", 0xCB0A0129), ("wmul", 0x9B0A7D29),
                         ("bit_and", 0x8A0A0129), ("bit_or", 0xAA0A0129), ("bit_xor", 0xCA0A0129),
                         ("shl", 0x9ACA2129), ("shr", 0x9ACA2929), ("ushr", 0x9ACA2529)):
            with self.subTest(op=op):
                source = module(fn("f", 2, [[0, op, "$0", "$1"]], "%0"))
                code = ARGS + text(word) + RETURN
                proof = validate(source, code, {"f": 0})
                self.assertEqual(proof["max_stack_bytes"], 32)
                self.assertEqual(proof["words"], 12)

    def test_conditions_and_select(self):
        # Frame size 48. Store CSET in slot 3, then select x0 or x1.
        for op, cond in (("eq", 1), ("ne", 0), ("lt", 10), ("le", 12), ("gt", 13), ("ge", 11)):
            with self.subTest(op=op):
                source = module(fn("f", 2, [[0, op, "$0", "$1"],
                                           [1, "sel", "%0", "$0", "$1"]], "%1"))
                code = text(0xD100C3FF) + ARGS[4:] + text(
                    0xEB0A013F, 0x9A9F07E9 | cond << 12, 0xF9000FE9,
                    0xF9400FE9, 0xF94007EA, 0xF9400BEB, 0xF100013F, 0x9A8B1149,
                    0xF90013E9, 0xF94013E0, 0xF94003FE, 0x9100C3FF, 0xD65F03C0)
                validate(source, code, {"f": 0})
                # Reversing a signed condition or selecting on zero must fail.
                for bit in (7 * 32 + 12, 13 * 32 + 12):
                    with self.assertRaises(ValueError):
                        validate(source, flip(code, bit), {"f": 0})

    def test_negative_literal(self):
        source = module(fn("minus", 0, [], -1))
        code = text(0xD10043FF, 0xF90003FE, 0xD29FFFE0, 0xF2BFFFE0, 0xF2DFFFE0,
                    0xF2FFFFE0, 0xF94003FE, 0x910043FF, 0xD65F03C0)
        validate(source, code, {"minus": 0})
        for word in range(2, 6):
            with self.assertRaises(ValueError):
                validate(source, flip(code, word * 32 + 5), {"minus": 0})

    def test_boolean_literal(self):
        source = module(fn("f", 2, [[0, "sel", True, "$0", "$1"]], "%0"))
        code = ARGS[:16] + text(0xD2800029, 0xF94007EA, 0xF9400BEB,
                               0xF100013F, 0x9A8B1149) + RETURN
        validate(source, code, {"f": 0})
        with self.assertRaises(ValueError):
            validate(module(fn("f", 2, [[0, "sel", 1, "$0", "$1"]], "%0")), code, {"f": 0})

    def test_every_single_bit_of_add(self):
        source = module(PLUS)
        validate(source, ADD, {"plus": 0})
        for bit in range(len(ADD) * 8):
            with self.subTest(bit=bit), self.assertRaises(ValueError):
                validate(source, flip(ADD, bit), {"plus": 0})

    def test_both_bl_directions_and_aliases(self):
        source = dict(module(PLUS, WRAP), aliases={"sum": "@plus"})
        # BL uses the current instruction address. Delta +7 or -18 words.
        forward = CALL + text(0x94000007, 0xAA0003E9) + RETURN
        backward = CALL + text(0x97FFFFEE, 0xAA0003E9) + RETURN
        for code, a, b in [(forward + ADD, len(forward), 0), (ADD + backward, 0, len(ADD))]:
            entries = {"plus": a, "sum": a, "wrap": b}
            result = validate(source, code, entries)
            self.assertEqual(result["functions"]["wrap"]["stack_bytes"], 64)
            with self.assertRaises(ValueError):
                validate(source, flip(code, (b + 24) * 8), entries)
            with self.assertRaises(ValueError):
                validate(source, code, dict(entries, sum=b))

    def test_no_args_and_recursion(self):
        # BL +9 has the same low five bits as x9. It must decode as a call.
        source = module(fn("start", 0, [[0, "call", "@zero"]], "%0"), fn("zero", 0, [], 0))
        call = text(0xD10043FF, 0xF90003FE, 0x94000009, 0xAA0003E9, 0xF90007E9,
                    0xF94007E0, 0xF94003FE, 0x910043FF, 0xD65F03C0)
        zero = text(0xD10043FF, 0xF90003FE, 0xD2800000, 0xF94003FE, 0x910043FF, 0xD65F03C0)
        # To make the offset 9 instead of 7, materialize the returned 0 in
        # three halfwords after the dead call, keeping that call checked.
        source["declarations"][0]["body"]["b"][0]["t"] = ["ret", 0]
        call = call[:20] + text(0xD2800000, 0xF2A00000, 0xF2C00000) + call[24:]
        entries = {"start": 0, "zero": len(call)}
        validate(source, call + zero, entries)
        source["declarations"][0]["body"]["b"][0]["i"][0][2] = "@start"
        recursive = call[:8] + text(0x97FFFFFE) + call[12:]
        with self.assertRaisesRegex(ValueError, "recursive"):
            validate(source, recursive + zero, entries)

    def test_unsupported_source_and_unaccounted_text(self):
        for patch in (dict(eff=["io"]), dict(pre={}), dict(k="test"),
                      {"in": ["i64", "bool"]}, dict(out="bool")):
            with self.assertRaises(ValueError):
                validate(module(dict(PLUS, **patch)), ADD, {"plus": 0})
        for op in ("add", "wmul", "hole"):
            wrong = copy.deepcopy(PLUS)
            wrong["body"]["b"][0]["i"][0][1] = op
            with self.assertRaises(ValueError):
                validate(module(wrong), ADD, {"plus": 0})
        for code in (ADD[4:], ADD[:-1], ADD + text(0xD503201F), text(0xD503201F) + ADD):
            with self.assertRaises(ValueError):
                validate(module(PLUS), code, {"plus": 0})
        for entries in ({}, {"plus": 1}, {"plus": 4}, {"plus": 0, "extra": 4}):
            with self.assertRaises(ValueError):
                validate(module(PLUS), ADD, entries)

    def test_elf_and_image(self):
        # Minimal AArch64 ELF64 with text, symtab and strtab. Symbol values are
        # virtual addresses, independent of file and image offsets.
        ident = b"\x7fELF\x02\x01\x01"
        head = struct.pack("<16sHHIQQQIHHHHHH", ident, 2, 183, 1, 0x80000, 0, 64,
                           0, 64, 0, 0, 64, 4, 0)
        section = struct.Struct("<IIQQQQIIQQ").pack
        strings = b"\0bf_plus\0"
        symbols = bytes(24) + struct.pack("<IBBHQQ", 1, 16, 0, 1, 0x80000, 0)
        elf = (head + bytes(64) + section(0, 1, 6, 0x80000, 320, 48, 0, 0, 4, 0)
               + section(0, 2, 0, 0, 368, 48, 3, 1, 8, 24)
               + section(0, 3, 0, 0, 416, len(strings), 0, 0, 1, 0) + ADD + symbols + strings)
        code, offsets, address = linked_text(elf, ADD)
        self.assertEqual(address, 0x80000)
        validate(module(PLUS), code, offsets)
        for wrong_elf, image in ((elf[:400], ADD), (elf, flip(ADD, 2)), (elf, ADD + b"\0"),
                                 (flip(elf, 18 * 8), ADD), (flip(elf, 320 * 8), ADD)):
            with self.assertRaises(ValueError):
                linked_text(wrong_elf, image)


if __name__ == "__main__":
    unittest.main()
