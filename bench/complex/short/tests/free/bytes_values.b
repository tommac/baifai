import hashlib
def said(f):
    try:
        return repr(f())
    except Exception as x:
        return type(x).__name__ + ": " + str(x)
? said(lambda: b"abc") == "b'abc'"
? said(lambda: b'a\x00\xff\n\t\\"') == 'b\'a\\x00\\xff\\n\\t\\\\"\''
? said(lambda: b"it's") == 'b"it\'s"'
? said(lambda: b'say "hi"') == 'b\'say "hi"\''
? said(lambda: b'both \' and "') == 'b\'both \\\' and "\''
? said(lambda: rb"\d+\n") == "b'\\\\d+\\\\n'"
? said(lambda: br'\x') == "b'\\\\x'"
? said(lambda: len(b"abc\xff")) == '4'
? said(lambda: b"abc"[0]) == '97'
? said(lambda: b"abc"[-1]) == '99'
? said(lambda: b"abc"[1:]) == "b'bc'"
? said(lambda: b"abc"[::-1]) == "b'cba'"
? said(lambda: b"\xe9\xff\x80"[1:]) == "b'\\xff\\x80'"
? said(lambda: b"abc"[5]) == 'IndexError: index out of range'
? said(lambda: b"abc"["a"]) == 'TypeError: byte indices must be integers or slices, not str'
? said(lambda: list(b"abc\xff")) == '[97, 98, 99, 255]'
? said(lambda: [x for x in b"hey"]) == '[104, 101, 121]'
? said(lambda: bytes(3)) == "b'\\x00\\x00\\x00'"
? said(lambda: bytes([1, 2, 255])) == "b'\\x01\\x02\\xff'"
? said(lambda: bytes([256])) == 'ValueError: bytes must be in range(0, 256)'
? said(lambda: bytes([-1])) == 'ValueError: bytes must be in range(0, 256)'
? said(lambda: bytes("é", "utf-8")) == "b'\\xc3\\xa9'"
? said(lambda: bytes("abc")) == 'TypeError: string argument without an encoding'
? said(lambda: bytes(b"xy")) == "b'xy'"
? said(lambda: bytes()) == "b''"
? said(lambda: bytes(range(5))) == "b'\\x00\\x01\\x02\\x03\\x04'"
? said(lambda: bytes(-1)) == 'ValueError: negative count'
? said(lambda: bytes(["a"])) == "TypeError: 'str' object cannot be interpreted as an integer"
? said(lambda: bytes(1.5)) == "TypeError: cannot convert 'float' object to bytes"
? said(lambda: "héllo".encode()) == "b'h\\xc3\\xa9llo'"
? said(lambda: "héllo".encode("utf-8")) == "b'h\\xc3\\xa9llo'"
? said(lambda: "héllo".encode("latin-1")) == "b'h\\xe9llo'"
? said(lambda: "héllo".encode("ascii")) == "UnicodeEncodeError: 'ascii' codec can't encode character '\\xe9' in position 1: ordinal not in range(128)"
? said(lambda: "héé llo".encode("ascii")) == "UnicodeEncodeError: 'ascii' codec can't encode characters in position 1-2: ordinal not in range(128)"
? said(lambda: "héllo".encode("ascii", "ignore")) == "b'hllo'"
? said(lambda: "héllo".encode("ascii", errors="replace")) == "b'h?llo'"
? said(lambda: "h€llo".encode("ascii", "xmlcharrefreplace")) == "b'h&#8364;llo'"
? said(lambda: "h€llo".encode("ascii", "backslashreplace")) == "b'h\\\\u20acllo'"
? said(lambda: "h€llo".encode("latin-1")) == "UnicodeEncodeError: 'latin-1' codec can't encode character '\\u20ac' in position 1: ordinal not in range(256)"
? said(lambda: "a€".encode("cp1252")) == "b'a\\x80'"
? said(lambda: "a€😀".encode("utf-16")) == "b'\\xff\\xfea\\x00\\xac =\\xd8\\x00\\xde'"
? said(lambda: "a€😀".encode("utf-16-le")) == "b'a\\x00\\xac =\\xd8\\x00\\xde'"
? said(lambda: "a€😀".encode("utf-16-be")) == "b'\\x00a \\xac\\xd8=\\xde\\x00'"
? said(lambda: "a€😀".encode("utf-32")) == "b'\\xff\\xfe\\x00\\x00a\\x00\\x00\\x00\\xac \\x00\\x00\\x00\\xf6\\x01\\x00'"
? said(lambda: "a€".encode("utf-8-sig")) == "b'\\xef\\xbb\\xbfa\\xe2\\x82\\xac'"
? said(lambda: "a".encode("nope")) == 'LookupError: unknown encoding: nope'
? said(lambda: "日本".encode()) == "b'\\xe6\\x97\\xa5\\xe6\\x9c\\xac'"
? said(lambda: b"h\xc3\xa9".decode()) == "'hé'"
? said(lambda: b"h\xc3\xa9".decode("utf-8")) == "'hé'"
? said(lambda: b"h\xc3\xa9".decode("latin-1")) == "'hÃ©'"
? said(lambda: b"h\xc3\xa9".decode("ascii")) == "UnicodeDecodeError: 'ascii' codec can't decode byte 0xc3 in position 1: ordinal not in range(128)"
? said(lambda: b"h\xc3".decode()) == "UnicodeDecodeError: 'utf-8' codec can't decode byte 0xc3 in position 1: unexpected end of data"
? said(lambda: b"h\xff\xfe".decode()) == "UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 1: invalid start byte"
? said(lambda: b"h\xe2\x82x".decode()) == "UnicodeDecodeError: 'utf-8' codec can't decode bytes in position 1-2: invalid continuation byte"
? said(lambda: b"h\xe2\x82x\xff".decode("utf-8", "replace")) == "'h�x�'"
? said(lambda: b"h\xe2\x82x\xff".decode("utf-8", errors="ignore")) == "'hx'"
? said(lambda: b"h\xe2\x82x\xff".decode(errors="backslashreplace")) == "'h\\\\xe2\\\\x82x\\\\xff'"
? said(lambda: b"\xf0\x9f\x98\x80".decode()) == "'😀'"
? said(lambda: "a€😀".encode("utf-16").decode("utf-16")) == "'a€😀'"
? said(lambda: "a€😀".encode("utf-16-be").decode("utf-16-be")) == "'a€😀'"
? said(lambda: "a€".encode("cp1252").decode("cp1252")) == "'a€'"
? said(lambda: b"\xef\xbb\xbfab".decode("utf-8-sig")) == "'ab'"
? said(lambda: b"abc".hex()) == "'616263'"
? said(lambda: b"\x00\xff\x10".hex()) == "'00ff10'"
? said(lambda: b"abcde".hex(":")) == "'61:62:63:64:65'"
? said(lambda: b"abcde".hex(":", 2)) == "'61:6263:6465'"
? said(lambda: b"abcde".hex(":", -2)) == "'6162:6364:65'"
? said(lambda: bytes.fromhex("00 ff10")) == "b'\\x00\\xff\\x10'"
? said(lambda: bytes.fromhex("0g")) == 'ValueError: non-hexadecimal number found in fromhex() arg at position 1'
? said(lambda: bytes.fromhex("123")) == 'ValueError: non-hexadecimal number found in fromhex() arg at position 3'
? said(lambda: b"abc" + b"d") == "b'abcd'"
? said(lambda: b"abc" + "d") == "TypeError: can't concat str to bytes"
? said(lambda: "abc" + b"d") == 'TypeError: can only concatenate str (not "bytes") to str'
? said(lambda: b"ab" * 3) == "b'ababab'"
? said(lambda: 3 * b"ab") == "b'ababab'"
? said(lambda: b"abc" == b"abc") == 'True'
? said(lambda: b"abc" == "abc") == 'False'
? said(lambda: b"abc" != b"abd") == 'True'
? said(lambda: b"abc" < b"abd") == 'True'
? said(lambda: b"abc" < "abd") == "TypeError: '<' not supported between instances of 'bytes' and 'str'"
? said(lambda: b"b" in b"abc") == 'True'
? said(lambda: 98 in b"abc") == 'True'
? said(lambda: "b" in b"abc") == "TypeError: a bytes-like object is required, not 'str'"
? said(lambda: {b"a": 1}[b"a"]) == '1'
? said(lambda: {b"a", b"b", b"a"} == {b"b", b"a"}) == 'True'
? said(lambda: hash(b"a") == hash(b"a")) == 'True'
? said(lambda: sorted([b"b", b"a"])) == "[b'a', b'b']"
? said(lambda: b"a,b,c".split(b",")) == "[b'a', b'b', b'c']"
? said(lambda: b"a,b,c".split(b",", 1)) == "[b'a', b'b,c']"
? said(lambda: b" a  b ".split()) == "[b'a', b'b']"
? said(lambda: b" a  b ".strip()) == "b'a  b'"
? said(lambda: b"xxaxx".strip(b"x")) == "b'a'"
? said(lambda: b"a,b,c".rsplit(b",", 1)) == "[b'a,b', b'c']"
? said(lambda: b"a\nb\r\nc".splitlines()) == "[b'a', b'b', b'c']"
? said(lambda: b"a\x0bb\x85c".splitlines()) == "[b'a\\x0bb\\x85c']"
? said(lambda: b"a,b".split(",")) == "TypeError: a bytes-like object is required, not 'str'"
? said(lambda: b"-".join([b"a", b"b"])) == "b'a-b'"
? said(lambda: b"-".join(["a", "b"])) == 'TypeError: sequence item 0: expected a bytes-like object, str found'
? said(lambda: b"".join([b"a", b"bc"])) == "b'abc'"
? said(lambda: b"hello".find(b"l")) == '2'
? said(lambda: b"hello".find(108)) == '2'
? said(lambda: b"hello".index(b"z")) == 'ValueError: subsection not found'
? said(lambda: b"hello".count(b"l")) == '2'
? said(lambda: b"hello".count(108)) == '2'
? said(lambda: b"hello".replace(b"l", b"L")) == "b'heLLo'"
? said(lambda: b"hello".startswith(b"he")) == 'True'
? said(lambda: b"hello".startswith((b"x", b"he"))) == 'True'
? said(lambda: b"hello".startswith("he")) == 'TypeError: startswith first arg must be bytes or a tuple of bytes, not str'
? said(lambda: b"hello".endswith(b"lo")) == 'True'
? said(lambda: b"hello".find("l")) == "TypeError: argument should be integer or bytes-like object, not 'str'"
? said(lambda: b"h\xe9llo".upper()) == "b'H\\xe9LLO'"
? said(lambda: b"H\xc9LLO".lower()) == "b'h\\xc9llo'"
? said(lambda: b"h\xe9llo world".title()) == "b'H\\xe9Llo World'"
? said(lambda: b"h\xe9llo".capitalize()) == "b'H\\xe9llo'"
? said(lambda: b"abc".isalpha()) == 'True'
? said(lambda: b"a\xe9".isalpha()) == 'False'
? said(lambda: b"123".isdigit()) == 'True'
? said(lambda: b"a1".isalnum()) == 'True'
? said(lambda: b"abc".islower()) == 'True'
? said(lambda: b" \t".isspace()) == 'True'
? said(lambda: b"\x85".isspace()) == 'False'
? said(lambda: b"abc".isascii()) == 'True'
? said(lambda: b"\xff".isascii()) == 'False'
? said(lambda: b"a=b=c".partition(b"=")) == "(b'a', b'=', b'b=c')"
? said(lambda: b"a=b=c".rpartition(b"=")) == "(b'a=b', b'=', b'c')"
? said(lambda: b"abc".removeprefix(b"a")) == "b'bc'"
? said(lambda: b"ab".center(6)) == "b'  ab  '"
? said(lambda: b"ab".ljust(5, b".")) == "b'ab...'"
? said(lambda: b"7".zfill(3)) == "b'007'"
? said(lambda: b"abc".translate(bytes.maketrans(b"ab", b"xy"))) == "b'xyc'"
? said(lambda: b"abc".translate(None, b"b")) == "b'ac'"
? said(lambda: b"%d-%s" % (5, b"x")) == "b'5-x'"
? said(lambda: b"%05d" % 42) == "b'00042'"
? said(lambda: isinstance(b"a", bytes)) == 'True'
? said(lambda: isinstance(b"a", (str, bytes, bytearray))) == 'True'
? said(lambda: isinstance("a", bytes)) == 'False'
? said(lambda: type(b"a")) == "<class 'bytes'>"
? said(lambda: type(b"a").__name__) == "'bytes'"
? said(lambda: type(b"a") is bytes) == 'True'
? said(lambda: str(b"abc")) == '"b\'abc\'"'
? said(lambda: str(b"abc", "utf-8")) == "'abc'"
? said(lambda: f"{b'abc'}") == '"b\'abc\'"'
? said(lambda: f"{b'abc'!r}") == '"b\'abc\'"'
? said(lambda: repr([b"a", b'b'])) == '"[b\'a\', b\'b\']"'
? said(lambda: int(b"12")) == '12'
? said(lambda: int(b"ff", 16)) == '255'
? said(lambda: float(b"1.5")) == '1.5'
? said(lambda: ord(b"a")) == '97'
? said(lambda: max(b"abc")) == '99'
? said(lambda: sum(b"abc")) == '294'
? said(lambda: bool(b"")) == 'False'
? said(lambda: bool(b"a")) == 'True'
? said(lambda: not b"") == 'True'
? said(lambda: tuple(b"ab")) == '(97, 98)'
? said(lambda: list(reversed(b"abc"))) == '[99, 98, 97]'
? said(lambda: list(enumerate(b"ab"))) == '[(0, 97), (1, 98)]'
? said(lambda: list(zip(b"ab", b"cd"))) == '[(97, 99), (98, 100)]'
? said(lambda: [a ^ b for a, b in zip(b"abc", b"key")]) == '[10, 7, 26]'
? said(lambda: bytes(a ^ b for a, b in zip(b"abc", b"key"))) == "b'\\n\\x07\\x1a'"
? said(lambda: int.from_bytes(b"\x01\x02", "big")) == '258'
? said(lambda: int.from_bytes(b"\x01\x02", "little")) == '513'
? said(lambda: int.from_bytes(b"\xff\xfe", "big", signed=True)) == '-2'
? said(lambda: int.from_bytes(b"\xff\xfe", byteorder="little", signed=True)) == '-257'
? said(lambda: int.from_bytes(b"", "big")) == '0'
? said(lambda: int.from_bytes(b"\xff" * 12, "big")) == '79228162514264337593543950335'
? said(lambda: int.from_bytes([1, 2], "big")) == '258'
? said(lambda: (258).to_bytes(2, "big")) == "b'\\x01\\x02'"
? said(lambda: (258).to_bytes(4, "little")) == "b'\\x02\\x01\\x00\\x00'"
? said(lambda: (258).to_bytes(1, "big")) == 'OverflowError: int too big to convert'
? said(lambda: (-2).to_bytes(2, "big", signed=True)) == "b'\\xff\\xfe'"
? said(lambda: (-2).to_bytes(2, "big")) == "OverflowError: can't convert negative int to unsigned"
? said(lambda: (128).to_bytes(1, "big", signed=True)) == 'OverflowError: int too big to convert'
? said(lambda: (5).to_bytes()) == "b'\\x05'"
? said(lambda: (0).to_bytes(0, "big")) == "b''"
? said(lambda: (2**100).to_bytes(16, "big")) == "b'\\x00\\x00\\x00\\x10\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00'"
? said(lambda: (-2**70).to_bytes(10, "little", signed=True)) == "b'\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\xc0\\xff'"
? said(lambda: bytearray(b"abc")) == "bytearray(b'abc')"
? said(lambda: bytearray()) == "bytearray(b'')"
? said(lambda: bytearray(3)) == "bytearray(b'\\x00\\x00\\x00')"
? said(lambda: bytearray([1, 2])) == "bytearray(b'\\x01\\x02')"
? said(lambda: bytearray(b"abc")[0]) == '97'
? said(lambda: bytearray(b"abc")[1:]) == "bytearray(b'bc')"
? said(lambda: bytearray(b"abc") == b"abc") == 'True'
? said(lambda: b"abc" == bytearray(b"abc")) == 'True'
? said(lambda: bytearray(b"abc") + b"d") == "bytearray(b'abcd')"
? said(lambda: b"d" + bytearray(b"abc")) == "b'dabc'"
? said(lambda: bytes(bytearray(b"abc"))) == "b'abc'"
? said(lambda: bytearray(b"abc").decode()) == "'abc'"
? said(lambda: bytearray(b"abc").hex()) == "'616263'"
? said(lambda: bytearray(b"a,b").split(b",")) == "[bytearray(b'a'), bytearray(b'b')]"
? said(lambda: bytearray(b"abc").upper()) == "bytearray(b'ABC')"
? said(lambda: isinstance(bytearray(b"a"), bytes)) == 'False'
? said(lambda: isinstance(bytearray(b"a"), bytearray)) == 'True'
? said(lambda: isinstance(bytearray(b"a"), list)) == 'False'
? said(lambda: type(bytearray(b"a")).__name__) == "'bytearray'"
? said(lambda: len(bytearray(b"abc"))) == '3'
? said(lambda: b"b" in bytearray(b"abc")) == 'True'
? said(lambda: 98 in bytearray(b"abc")) == 'True'
? said(lambda: {bytearray(b"a"): 1}) == "TypeError: unhashable type: 'bytearray'"
? said(lambda: hash(bytearray(b"a"))) == "TypeError: unhashable type: 'bytearray'"
? said(lambda: bytearray(b"ab") * 2) == "bytearray(b'abab')"
? said(lambda: bytearray(b"abc")[7]) == 'IndexError: bytearray index out of range'
? said(lambda: "%s" % b"a") == '"b\'a\'"'
? said(lambda: "{}".format(b"a")) == '"b\'a\'"'
? said(lambda: print(b"abc\xff")) == 'None'
? said(lambda: "".join(chr(c) for c in b"abc")) == "'abc'"
? said(lambda: "".join(map(chr, b"abc"))) == "'abc'"
? said(lambda: b"abc".encode()) == "AttributeError: 'bytes' object has no attribute 'encode'"
? said(lambda: "abc".decode()) == "AttributeError: 'str' object has no attribute 'decode'"
? said(lambda: b"a" or b"b") == "b'a'"
? said(lambda: b"\x07\x08\x0c\x0b\x1b\x7f") == "b'\\x07\\x08\\x0c\\x0b\\x1b\\x7f'"
? said(lambda: b"\101\7\0") == "b'A\\x07\\x00'"
? said(lambda: "\033[1mhi\033[0m") == "'\\x1b[1mhi\\x1b[0m'"
? said(lambda: "\101\7\0") == "'A\\x07\\x00'"
? said(lambda: "a\\101") == "'a\\\\101'"
? said(lambda: len("\0")) == '1'
? said(lambda: r"\101") == "'\\\\101'"
? said(lambda: f"\033[{1}m") == "'\\x1b[1m'"
? said(lambda: [c for c in "\x1b[0m"]) == "['\\x1b', '[', '0', 'm']"
changed()
  b = bytearray(b"hello")
  b[0] = 72; b.append(33); b += b" you"; b.extend([1, 2]); b[1:3] = b"EY!"
  del b[0]; b.reverse()
  b, len(b), bool(bytearray())
refused(f)
  try
    f()
  except (TypeError, ValueError) as e
    return str(e)
  "ok"
colours() = "\033[1mx\033[0m \7 \101"
digest() = hashlib.sha256(b"abc").digest()[:4]
? str(changed()[0]) == "bytearray(b'\\x02\\x01uoy !ol!YE')"
? refused(() -> bytearray(b"a").append(256)) == "byte must be in range(0, 256)"
? refused(() -> re.findall(rb"\d", b"a1")) == "patterns work on text here, not on bytes: decode() both first"
? [ord(c) for c in colours()] == [27, 91, 49, 109, 120, 27, 91, 48, 109, 32, 7, 32, 65]
? digest() == b"\xbax\x16\xbf"
