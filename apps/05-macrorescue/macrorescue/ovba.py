"""The compression that Office uses for the text of macros (MS-OVBA 2.4.1)"""
from __future__ import annotations


def _split(position: int) -> int:
    """How many bits of a copy token hold the offset, for a place in the chunk"""
    bits = 4
    while 1 << bits < position:
        bits += 1
    return min(bits, 12)


def decompress(data: bytes) -> bytes:
    if not data or data[0] != 1:
        raise ValueError("not a compressed text")
    out, at = bytearray(), 1
    while at + 2 <= len(data):
        header = int.from_bytes(data[at:at + 2], "little")
        end = min(at + (header & 0x0FFF) + 3, len(data))
        at += 2
        if not header & 0x8000:         # stored as it is
            out += data[at:at + 4096]
            at += 4096
            continue
        start = len(out)
        while at < end:
            flags = data[at]
            at += 1
            for bit in range(8):
                if at >= end:
                    break
                if not flags >> bit & 1:
                    out.append(data[at])
                    at += 1
                    continue
                token = int.from_bytes(data[at:at + 2], "little")
                at += 2
                bits = _split(len(out) - start)
                back = (token >> (16 - bits)) + 1
                length = (token & (0xFFFF >> bits)) + 3
                if back > len(out) - start:
                    raise ValueError("damaged text")
                for _ in range(length):
                    out.append(out[-back])
    return bytes(out)


def compress(data: bytes) -> bytes:
    out = bytearray(b"\x01")
    for start in range(0, len(data), 4096):
        chunk = data[start:start + 4096]
        body, at = bytearray(), 0
        while at < len(chunk):
            flags, group = 0, bytearray()
            for bit in range(8):
                if at >= len(chunk):
                    break
                bits = _split(at)
                most = min((0xFFFF >> bits) + 3, len(chunk) - at)
                best = back = 0
                if most >= 3:
                    n, found = 3, chunk.rfind(chunk[at:at + 3], 0, at + 2)
                    while found >= 0 and n <= most:
                        best, back = n, at - found
                        n += 1
                        found = chunk.rfind(chunk[at:at + n], 0, at + n - 1)
                if best >= 3:
                    flags |= 1 << bit
                    group += ((back - 1) << (16 - bits) | best - 3).to_bytes(2, "little")
                    at += best
                else:
                    group.append(chunk[at])
                    at += 1
            body.append(flags)
            body += group
        if len(body) > 4096:
            out += (0x3FFF).to_bytes(2, "little") + chunk.ljust(4096, b"\0")
        else:
            out += (0xB000 | len(body) - 1).to_bytes(2, "little") + body
    return bytes(out)
