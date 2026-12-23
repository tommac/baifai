#!/usr/bin/env python3
"""Run the Pi 3B serial acceptance test or submit one byte to a running BAIFAI OS."""
import argparse
from contextlib import contextmanager
import glob
import os
import select
import sys
import termios
import time
import tty

BANNER = b"BAIFAI OS 3B\r\nSQ!WCAA-+QWCABN"


def frame(kind, seq, data):
    return bytes((0xba, kind, seq, data, kind ^ seq ^ data))


@contextmanager
def serial_port(path):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        original = termios.tcgetattr(fd)
        try:
            tty.setraw(fd, termios.TCSANOW)
            settings = termios.tcgetattr(fd)
            # Never inherit line translations, parity marking or XON/XOFF.
            settings[0:2] = [termios.IGNBRK, 0]
            settings[2] = termios.CLOCAL | termios.CREAD | termios.CS8
            settings[4:6] = [termios.B115200] * 2
            termios.tcsetattr(fd, termios.TCSAFLUSH, settings)
            yield fd
        finally:
            termios.tcsetattr(fd, termios.TCSANOW, original)
    finally:
        os.close(fd)


def receive(fd, count, timeout=2):
    deadline = time.monotonic() + timeout
    reply = bytearray()
    while len(reply) < count:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            raise TimeoutError(f"expected {count} bytes, got {reply.hex(' ') or 'none'}")
        chunk = os.read(fd, count - len(reply))
        if not chunk:
            raise OSError("serial device disconnected")
        reply.extend(chunk)
    return bytes(reply)


def check(fd, job=None, live=False, boot_timeout=90):
    def request(packet, prefix, extra=0):
        if os.write(fd, packet) != len(packet):
            raise OSError("short serial write")
        first = receive(fd, 1)
        if first != prefix[:1]:
            if first == b"?" and packet[1] == 4:
                raise ValueError("sequence query rejected, use the new Pi 3B SD image")
            raise ValueError(f"{packet.hex(' ')} returned {first!r}, expected {prefix[:1]!r}")
        answer = first + receive(fd, len(prefix) + extra - 1)
        if not answer.startswith(prefix):
            raise ValueError(f"{packet.hex(' ')} returned {answer.hex(' ')}, expected {prefix.hex(' ')}")
        return answer[-1]

    if live:
        # Let the receiver expire any prefix from an interrupted session.
        time.sleep(0.15)
        termios.tcflush(fd, termios.TCIFLUSH)
    else:
        print("Ready at 115200 8N1. Power on the Pi now.", file=sys.stderr, flush=True)
        first = receive(fd, 1, boot_timeout)
        if first == b"F":
            raise ValueError("Pi reported a failed kernel reassembly")
        if first != BANNER[:1] or first + receive(fd, len(BANNER) - 1) != BANNER:
            raise ValueError("unexpected startup bytes, check the image and serial wiring")
        print("Boot confirmed:", BANNER.decode().strip(), file=sys.stderr, flush=True)

    query = frame(4, 0, 0)
    seq = request(query, b"I", 1)
    if not live and seq != 3:
        raise ValueError(f"expected sequence 3 after boot, got {seq}")
    if job is None:
        request(b"\xba\x01\x03\x02\x01", b"?")  # bad checksum
        request(frame(3, 0, 8), b"N")             # denied transmit
        request(frame(3, 0, 1), b"Y", 1)          # timer byte
    data = 255 if job is None else job
    packet = frame(1, seq, data)
    result = request(packet, b"QWCA" + bytes([(data + 2) % 256]))
    if job is None:
        request(packet, b"D")                     # replay must not commit
    request(query, b"I" + bytes([(seq + 1) % 256]))
    return seq, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="serial device, e.g. /dev/cu.usbserial-1234")
    parser.add_argument("--live", action="store_true", help="test a Pi that is already running")
    parser.add_argument("--job", type=lambda n: int(n, 0), help="submit a byte to a running Pi")
    args = parser.parse_args()
    if args.job is not None and not 0 <= args.job <= 255:
        parser.error("--job expects 0 through 255")
    if not args.port:
        matches = sorted(glob.glob("/dev/cu.usbserial*"))
        if len(matches) != 1:
            parser.error("connect the serial cable or specify --port. Detected: " +
                         (", ".join(matches) or "none"))
        args.port = matches[0]
    print(f"Using {args.port}")
    try:
        with serial_port(args.port) as fd:
            seq, result = check(fd, args.job, args.live or args.job is not None)
    except (OSError, termios.error, ValueError) as error:
        sys.exit(f"Serial test failed: {error}. Check RX/TX and ground. Use --live if already on.")
    print(f"PASS  sequence {seq}, result {result}, next sequence {(seq + 1) % 256}")


if __name__ == "__main__":
    main()
