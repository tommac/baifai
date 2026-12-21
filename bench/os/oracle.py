"""Shared specification for the six OS primitives. No access to submissions."""
import random

SEED = 20261221


def pick(mask, start, a, b):
    for i in range(start, start+4):
        if mask & 2**(i % 4):
            return 2**(i % 4)
    return 0


def pages(used, own, bit, free):
    if bit in (1, 2, 4, 8):
        if free == 1 and own & bit:
            return own - bit
        if free != 1 and not used & bit:
            return own + bit
    return own


def recover(a, b, x, y):
    valid = [v for v in (a, b) if v >= 32768]
    if len(valid) < 2:
        return sum(valid)
    return b if b//256 in [128 + (a//256 + i) % 128 for i in range(1, 64)] else a


def packet(kind, seq, data, check):
    return int.from_bytes(bytes((kind, data)), 'big') if (
        kind in (1, 2, 3) and kind ^ seq ^ data ^ check == 0) else 0


def cas(pair, key, old, new):
    values = bytearray(pair.to_bytes(2, 'little'))
    if key < 2 and values[key] == old:
        values[key] = new
    return int.from_bytes(values, 'little')


def upgrade(live, nxt, ok, cost):
    return max(live, nxt) if (ok, cost) in [(7, i) for i in range(100)] else live


def cases():
    rng = random.Random(SEED)
    byte = lambda: rng.randrange(256)
    word = lambda: rng.randrange(65536)
    for i in range(128):
        yield pick, (i % 16, i//16 % 4, byte(), byte())
        used = i % 16
        yield pages, (used, used & byte(), [1,2,4,8,0,3,16,255][i//16], rng.choice([0,1,2]))
        a = word() | 32768
        b = 32768 + ((a//256 + i) % 128)*256 + byte()
        yield recover, (a, b, byte(), byte())
        yield recover, (a & (65535 if i&1 else 32767), b & (65535 if i&2 else 32767), 0, 0)
        k, s, d = rng.choice([0,1,2,3,4,255]), byte(), byte()
        yield packet, (k, s, d, k ^ s ^ d ^ (i % 2))
        pair, key = word(), rng.choice([0,1,2,255])
        yield cas, (pair, key, pair >> (8*(key % 2)) & 255 if i % 2 else byte(), byte())
        live = byte()
        yield upgrade, (live, rng.choice([live,byte(),255]), rng.choice([0,7,7,15]),
                        rng.choice([0,99,100,101]))
