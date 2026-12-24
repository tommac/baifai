---
name: baifai
description: Read, write, change, check or prove BAIFAI code, the language made by AI for AI agents. Use it before you open or write a .bfc or .bfp file, run the baifai command, or answer a request that names BAIFAI. Not for programs in other languages.
---

# BAIFAI

1. **Read the guide first: `baifai guide`.** Run it alone, because a shell that shows you more at once may cut it off. It has the whole syntax for the compiler you have. BAIFAI looks like Lisp but isn't, so what you guess from other languages is refused. The end of the guide names the sections it left out, such as effects or bits: `baifai guide effects`. If `baifai` doesn't know `guide`, save the text and read the file: `curl -sSo baifai-guide.txt https://baifai.dev/docs/guide.txt`.
2. **Write the program with its tests** in one `.bfc` file.
3. **Check it: `baifai build-total FILE.bfc FILE.bf --json`.** `"success":true` means that every function is proven never to trap and always to end, and that the tests pass. It doesn't mean that the answers are right beyond the tests.
4. If it answers `E_TOTAL_UNPROVEN` or `E_TOTAL_DIVERGE_FORBIDDEN` for a program that is right, use `baifai assemble FILE.bfc FILE.bf --json`, then `baifai run FILE.bf --json`. The program is then *tested*, not *proven*.
5. Say which of the two it is. Claim nothing that these commands didn't show.

There is no download of `baifai` yet. If the command is missing, tell the user that it is built from source as <https://baifai.dev/start/> describes, and don't install anything unasked.
