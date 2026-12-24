# Functions of small standard modules, in plain Python. A program gets those that it calls.
# `module_name` stands for `module.name`. bench/complex/prelude_check.py compares them with CPython.
def html_escape(s, quote=True):
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if quote:
        s = s.replace('"', "&quot;").replace("'", "&#x27;")
    return s
def textwrap_chunks_(text):
    n = len(text)
    out = []
    i = 0
    while i < n:
        j = i
        if text[i] == " ":
            while j < n and text[j] == " ":
                j += 1
        else:
            while j < n and text[j] == "-":
                j += 1
            if not (j - i >= 2 and i > 0 and (text[i - 1].isalnum() or text[i - 1] in "_!\"'&.,?") and j < n and (text[j].isalnum() or text[j] == "_")):
                j = i + 1
                while j < n and text[j] != " ":
                    if text[j] == "-":
                        two = j >= 2 and text[j - 1].isalpha() and (text[j - 2].isalpha() or j >= 3 and text[j - 2] == "-" and text[j - 3].isalpha())
                        k = j + 3 if text[j + 2:j + 3] == "-" else j + 2
                        if two and text[j + 1:j + 2].isalpha() and text[k:k + 1].isalpha():
                            j += 1
                            break
                        k = j
                        while k < n and text[k] == "-":
                            k += 1
                        if k - j >= 2 and k < n and (text[k].isalnum() or text[k] == "_") and (text[j - 1].isalnum() or text[j - 1] in "_!\"'&.,?"):
                            break
                    j += 1
        out.append(text[i:j])
        i = j
    return out
def textwrap_wrap(text, width=70, initial_indent="", subsequent_indent=""):
    text = text.expandtabs(8)
    for c in "\n\x0b\x0c\r":
        text = text.replace(c, " ")
    chunks = textwrap_chunks_(text)[::-1]
    lines = []
    while chunks:
        indent = subsequent_indent if lines else initial_indent
        room = width - len(indent)
        now = []
        size = 0
        if chunks[-1].strip() == "" and lines:
            chunks.pop()
        while chunks and size + len(chunks[-1]) <= room:
            size += len(chunks[-1])
            now.append(chunks.pop())
        left = 1 if room < 1 else room - size
        if chunks and len(chunks[-1]) > room and left > 0:
            word = chunks.pop()
            end = left
            dash = word.rfind("-", 0, left)
            if len(word) > left and dash > 0 and word[:dash].strip("-") != "":
                end = dash + 1
            now.append(word[:end])
            chunks.append(word[end:])
        if now and now[-1].strip() == "":
            now.pop()
        if now:
            lines.append(indent + "".join(now))
    return lines
def textwrap_fill(text, width=70, initial_indent="", subsequent_indent=""):
    return "\n".join(textwrap_wrap(text, width, initial_indent, subsequent_indent))
def textwrap_lines_(text):
    out = []
    i = 0
    for j in range(len(text)):
        if text[j] in "\n\x0b\x0c" or text[j] == "\r" and text[j + 1:j + 2] != "\n":
            out.append(text[i:j + 1])
            i = j + 1
    if i < len(text):
        out.append(text[i:])
    return out
def textwrap_indent(text, prefix):
    return "".join([prefix + line if line.strip() else line for line in textwrap_lines_(text)])
def textwrap_shorten(text, width, placeholder=" [...]"):
    text = " ".join(text.split())
    if len(text) <= width:
        return text
    now = []
    size = 0
    for word in textwrap_chunks_(text):
        if size + len(word) > width:
            if len(word) > width and width > size:
                left = width - size
                dash = word.rfind("-", 0, left)
                if dash > 0 and word[:dash].strip("-") != "":
                    left = dash + 1
                now.append(word[:left])
                size += left
            break
        now.append(word)
        size += len(word)
    while now and not (now[-1].strip() and size + len(placeholder) <= width):
        size -= len(now.pop())
    return "".join(now) + placeholder if now else placeholder.lstrip()
