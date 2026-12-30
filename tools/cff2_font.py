"""A font with outlines of CFF2, made from one that has others, for tests."""

import struct


def tables_of(font: bytes) -> dict:
    tables = {font[12 + 16 * i:16 + 16 * i]: struct.unpack(">II", font[20 + 16 * i:28 + 16 * i]) for i in range(struct.unpack(">H", font[4:6])[0])}
    return {name: font[at:at + size] for name, (at, size) in tables.items()}


def font_of(tables: dict) -> bytes:
    at, head, body = 12 + 16 * len(tables), b"", b""
    for name, data in sorted(tables.items()):
        head += name + struct.pack(">III", 0, at + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    return b"\0\1\0\0" + struct.pack(">HHHH", len(tables), 0, 0, 0) + head + body


def operand(v: int) -> bytes:
    """A number in the program of a glyph."""
    if abs(v) <= 107:
        return bytes([v + 139])
    if abs(v) <= 1131:
        return bytes([(247 if v > 0 else 251) + (abs(v) - 108) // 256, (abs(v) - 108) % 256])
    return b"\x1c" + struct.pack(">h", v)


def list_of(items: list) -> bytes:
    """A list of byte strings as CFF2 has it."""
    ends = [1]
    for item in items:
        ends.append(ends[-1] + len(item))
    return struct.pack(">IB", len(items), 2) + struct.pack(f">{len(ends)}H", *ends) + b"".join(items) if items else bytes(4)


def with_cff2(font: bytes) -> bytes:
    """The font with a box for every glyph, in outlines of CFF2: 300 units wide, and 500 at the end of the first axis."""
    tables = tables_of(font)
    count = struct.unpack(">H", tables[b"maxp"][4:6])[0]
    axes = struct.unpack(">H", tables[b"fvar"][8:10])[0]
    for name in (b"glyf", b"loca", b"gvar"):
        tables.pop(name, None)
    n = operand
    # the way back is in a subroutine, whose number counts from -107
    back = n(-300) + n(-200) + n(1) + b"\x10\x06"
    glyph = n(50) + n(0) + b"\x15" + n(300) + n(200) + n(1) + b"\x10\x06" + n(500) + b"\x07" + n(-107) + b"\x1d"
    region = struct.pack(">HH", axes, 1) + struct.pack(">3h", 0, 16384, 16384) + bytes(6 * (axes - 1))
    store = struct.pack(">HIHI", 1, 12, 1, 12 + len(region)) + region + struct.pack(">4H", 0, 0, 1, 0)
    # zones for hints, with changes of their own
    private = n(0) + n(10) + n(1) + n(2) + n(2) + b"\x17\x06"
    subroutines, glyphs = list_of([back]), list_of([glyph] * count)
    whole = lambda v: b"\x1d" + struct.pack(">I", v)
    top_size = 5 + 1 + 5 + 2 + 5 + 1
    store_at = 5 + top_size + len(subroutines)
    glyphs_at = store_at + 2 + len(store)
    private_at = glyphs_at + len(glyphs)
    fonts_at = private_at + len(private)
    top = whole(glyphs_at) + b"\x11" + whole(fonts_at) + b"\x0c\x24" + whole(store_at) + b"\x18"
    fonts = list_of([whole(len(private)) + whole(private_at) + b"\x12"])
    tables[b"CFF2"] = struct.pack(">BBBH", 2, 0, 5, len(top)) + top + subroutines + struct.pack(">H", len(store)) + store + glyphs + private + fonts
    return font_of(tables)
