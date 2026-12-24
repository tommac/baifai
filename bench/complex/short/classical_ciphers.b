!b classical_ciphers
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ENGLISH = [82 15 28 43 127 22 20 61 70 2 8 40 24 67 75 19 1 60 63 91 28 10 24 2 20 1]

normalize(text spaces=false)
  join(words(join(keep(upper(text) it in ALPHABET or it <= " "))) " " if spaces else "")

shift_letter(c n) = ALPHABET[(find(ALPHABET c) + n) % 26] if c in ALPHABET else c
caesar(text shift) = join(map(upper(text) shift_letter(it shift)))
atbash(text) = join(map(upper(text) ALPHABET[25 - find(ALPHABET it)] if it in ALPHABET else it))

key_shifts(key)
  key = normalize(key)
  need key "cipher key must contain letters"
  map(key find(ALPHABET it))

vigenere(text key sign)
  shifts = key_shifts(key)
  out = ""
  i = 0
  for c in normalize(text true)
    out += shift_letter(c sign * shifts[i % len(shifts)])
    if c != " ": i += 1
  out

vigenere_encrypt(text key) = vigenere(text key 1)
vigenere_decrypt(text key) = vigenere(text key -1)

rail_pattern(length rails)
  need rails > 1 "rail fence needs at least two rails"
  map(0..<length rails - 1 - abs(rails - 1 - it % (2 * rails - 2)))

rail_order(text rails)
  pattern = rail_pattern(len(text) rails)
  sort(0..<len(text) pattern[it])

rail_fence_encrypt(text rails)
  text = normalize(text)
  join(map(rail_order(text rails) text[it]))

rail_fence_decrypt(text rails)
  text = normalize(text)
  join(map(sort(zip(rail_order(text rails) text)) .1))

letter_counts(text)
  text = normalize(text)
  map(ALPHABET c: count(text it == c))

frequency_distance(text)
  counts = letter_counts(text)
  total = sum(counts)
  sum(zip(counts ENGLISH) abs(.0 * 1000 - .1 * total)) if total else none

crack_caesar(text)
  text = normalize(text)
  min(0..25 (frequency_distance(caesar(text -it)) it caesar(text -it)))
