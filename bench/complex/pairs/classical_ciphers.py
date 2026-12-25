"""Classical text ciphers and integer-only letter frequency analysis."""

import string

ALPHABET = string.ascii_uppercase
ENGLISH_PER_MILLE = (
    82, 15, 28, 43, 127, 22, 20, 61, 70, 2, 8, 40, 24,
    67, 75, 19, 1, 60, 63, 91, 28, 10, 24, 2, 20, 1,
)


def normalize(text, keep_spaces=False):
    """Uppercase letters, optionally retaining word-separating spaces."""
    text = text.upper()
    output = []
    previous_space = False
    for char in text:
        if char in ALPHABET:
            output.append(char)
            previous_space = False
        elif keep_spaces and char.isspace() and output and not previous_space:
            output.append(" ")
            previous_space = True
    return "".join(output).strip()


def shift_letter(char, amount):
    """Shift one uppercase letter within the alphabet."""
    if char not in ALPHABET:
        raise ValueError("expected an uppercase ASCII letter")
    return ALPHABET[(ALPHABET.index(char) + amount) % 26]


def caesar(text, shift):
    """Apply a Caesar shift while preserving nonletters."""
    amount = shift % 26
    return "".join(
        shift_letter(char, amount) if char in ALPHABET else char
        for char in text.upper()
    )


def atbash(text):
    """Reverse the alphabet so A maps to Z and B maps to Y."""
    return "".join(
        ALPHABET[25 - ALPHABET.index(char)] if char in ALPHABET else char
        for char in text.upper()
    )


def key_shifts(key):
    """Convert a keyword into zero-based Caesar shifts."""
    key = normalize(key)
    if not key:
        raise ValueError("cipher key must contain letters")
    return tuple(ALPHABET.index(char) for char in key)


def vigenere_encrypt(text, key):
    """Encrypt normalized letters with a repeating keyword."""
    text = normalize(text, keep_spaces=True)
    shifts = key_shifts(key)
    output = []
    position = 0
    for char in text:
        if char in ALPHABET:
            output.append(shift_letter(char, shifts[position % len(shifts)]))
            position += 1
        else:
            output.append(char)
    return "".join(output)


def vigenere_decrypt(text, key):
    """Reverse Vigenere encryption with the same keyword."""
    text = normalize(text, keep_spaces=True)
    shifts = key_shifts(key)
    output = []
    position = 0
    for char in text:
        if char in ALPHABET:
            output.append(shift_letter(char, -shifts[position % len(shifts)]))
            position += 1
        else:
            output.append(char)
    return "".join(output)


def rail_fence_encrypt(text, rails):
    """Write normalized text in a zigzag and read it rail by rail."""
    if rails < 2:
        raise ValueError("rail fence needs at least two rails")
    text = normalize(text)
    if rails >= len(text):
        return text
    rows = [[] for _ in range(rails)]
    rail = 0
    direction = 1
    for char in text:
        rows[rail].append(char)
        if rail == 0:
            direction = 1
        elif rail == rails - 1:
            direction = -1
        rail += direction
    return "".join("".join(row) for row in rows)


def rail_pattern(length, rails):
    """Return the rail index assigned to every character position."""
    if rails < 2:
        raise ValueError("rail fence needs at least two rails")
    pattern = []
    rail = 0
    direction = 1
    for _ in range(length):
        pattern.append(rail)
        if rail == 0:
            direction = 1
        elif rail == rails - 1:
            direction = -1
        rail += direction
    return tuple(pattern)


def rail_fence_decrypt(text, rails):
    """Invert rail-fence encryption by reconstructing the zigzag positions."""
    text = normalize(text)
    pattern = rail_pattern(len(text), rails)
    counts = [pattern.count(rail) for rail in range(rails)]
    rows = []
    position = 0
    for count in counts:
        rows.append(list(text[position:position + count]))
        position += count
    offsets = [0] * rails
    output = []
    for rail in pattern:
        output.append(rows[rail][offsets[rail]])
        offsets[rail] += 1
    return "".join(output)


def letter_counts(text):
    """Count letters A through Z and return one immutable tuple."""
    text = normalize(text)
    return tuple(text.count(letter) for letter in ALPHABET)


def frequency_distance(text):
    """Compare observed and expected letter frequencies using integer units."""
    counts = letter_counts(text)
    total = sum(counts)
    if total == 0:
        return None
    return sum(
        abs(counts[index] * 1000 - ENGLISH_PER_MILLE[index] * total)
        for index in range(26)
    )


def crack_caesar(ciphertext):
    """Rank all Caesar shifts by a simple whole-number frequency distance."""
    candidates = []
    for shift in range(26):
        candidate = caesar(normalize(ciphertext), -shift)
        candidates.append((frequency_distance(candidate), shift, candidate))
    return min(candidates)


# >>> caesar("Attack at dawn!", 3)
# >>> atbash("ABC XYZ")
# >>> vigenere_encrypt("Meet me at noon", "LEMON")
# >>> vigenere_decrypt(vigenere_encrypt("Meet me at noon", "LEMON"), "LEMON")
# >>> rail_fence_encrypt("WE ARE DISCOVERED FLEE AT ONCE", 3)
# >>> rail_fence_decrypt(rail_fence_encrypt("WE ARE DISCOVERED", 4), 4)
# >>> letter_counts("ABBA")
# >>> crack_caesar(caesar("THE QUICK BROWN FOX JUMPS OVER THE LAZY DOG", 7))
