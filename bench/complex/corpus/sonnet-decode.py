def decode(s):
    stack = []
    text, num, depth = "", "", 0
    for c in s:
        if c in "0123456789":
            num += c
            continue
        if c == "[":
            if not num:
                return "", -1
            stack.append((text, int(num)))
            depth = max(depth, len(stack))
            text, num = "", ""
            continue
        num_left, num = num, ""
        if c == "]":
            if not stack:
                return "", -1
            prev, n = stack.pop()
            text = prev + text * n
        else:
            text += num_left + c
    return ("", -1) if stack else (text + num, depth)
