#!/usr/bin/env python3
"""Writes pdfdata/src/type_unicode.blood: the character properties that line breaking, bidirectional
order and shaping need, from the Unicode Character Database.

Run it only to refresh the table. Downloads are pinned by digest.

  python3 -I scripts/gen_type_data.py [--cache DIR]
"""

import argparse
import hashlib
import pathlib
import re
import struct
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from gen_data import HEADER, byte_const  # noqa: E402

VERSION = "17.0.0"
BASE = f"https://www.unicode.org/Public/{VERSION}/ucd/"
FILES = {
    "UnicodeData.txt": "",
    "LineBreak.txt": "",
    "EastAsianWidth.txt": "",
    "BidiBrackets.txt": "",
    "BidiMirroring.txt": "",
    "Scripts.txt": "",
    "ArabicShaping.txt": "",
    "DerivedCoreProperties.txt": "",
    "PropertyValueAliases.txt": "",
    "DerivedBidiClass.txt": "extracted/",
    "emoji-data.txt": "emoji/",
}
DIGESTS = {
    "UnicodeData.txt": "2e1efc1dcb59c575eedf5ccae60f95229f706ee6d031835247d843c11d96470c",
    "LineBreak.txt": "e6a18fa91f8f6a6f8e534b1d3f128c21ada45bfe152eb6b1bcc5e15fd8ac92e6",
    "EastAsianWidth.txt": "ea7ce50f3444a050333448dffef1cadd9325af55cbb764b4a2280faf52170a33",
    "BidiBrackets.txt": "dadbaf38a0d0246e5b805bf8725cb81b7c621f93d030595635f5ba2c2f179428",
    "BidiMirroring.txt": "a2f16fb873ab4fcdf3221cb1a8a85a134ddd6ed03603181823ff5206af3741ce",
    "Scripts.txt": "9f5e50d3abaee7d6ce09480f325c706f485ae3240912527e651954d2d6b035bf",
    "ArabicShaping.txt": "39afa01e680e27d0fd10b67a9b27be13fbaa3d0efecfb5be45991de9a0d267d0",
    "DerivedCoreProperties.txt": "24c7fed1195c482faaefd5c1e7eb821c5ee1fb6de07ecdbaa64b56a99da22c08",
    "PropertyValueAliases.txt": "64e9a5f76f7a1e8b5a47d6a1f9a26522a251208f5276bdfa1559dac7cf2e827a",
    "DerivedBidiClass.txt": "4867b4b7f0731ed1bfcd34cc6251211ff1542541fce0734b6fbda139ee80b3a4",
    "emoji-data.txt": "2cb2bb9455cda83e8481541ecf5b6dfda66a3bb89efa3fa7c5297eccf607b72b",
}

# The order is that of the constants in src/type_unicode.blood.
LINE = ("AL BK CR LF NL SP ZW ZWJ CM WJ GL BA HH HY BB B2 CB CL CP EX IS SY OP QU NS NU PR PO ID EB EM IN HL "
        "JL JV JT H2 H3 RI AK AP AS VF VI CJ SA").split()
BIDI = "L R AL EN ES ET AN CS NSM BN B S WS ON LRE LRO RLE RLO PDF LRI RLI FSI PDI".split()
CATEGORY = "Cn Lu Ll Lt Lm Lo Mn Mc Me Nd Nl No Pc Pd Ps Pe Pi Pf Po Sm Sc Sk So Zs Zl Zp Cc Cf Cs Co".split()
JOINING = "U R L D C T".split()

FLAG_EAST_ASIAN = 1
FLAG_PICTOGRAPHIC = 2
FLAG_IGNORABLE = 4
FLAG_EMOJI = 8
SIZE = 0x110000
# Characters in a block, and blocks in a group; with these the table is smallest.
BLOCK = 8
GROUP = 32


def fetch(cache: pathlib.Path, name: str) -> str:
    path = cache / name
    if not path.exists():
        with urllib.request.urlopen(BASE + FILES[name] + name, timeout=120) as response:
            path.write_bytes(response.read())
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if DIGESTS.get(name) != digest:
        sys.exit(f"{name}: unexpected digest {digest}")
    return data.decode("utf-8")


def ranges(text: str, missing: bool = False):
    """(first, last, value) of each line `XXXX..YYYY ; value`; with `missing`, the @missing lines come first."""
    if missing:
        for m in re.finditer(r"^# @missing: ([0-9A-F]+)\.\.([0-9A-F]+); *(\S+)", text, re.M):
            yield int(m[1], 16), int(m[2], 16), m[3]
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(";")]
        ends = parts[0].split("..")
        yield int(ends[0], 16), int(ends[-1], 16), " ".join(parts[1:])


def aliases(text: str, prop: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        parts = [p.strip() for p in line.split("#")[0].split(";")]
        if parts[0] == prop:
            for long in parts[2:]:
                out[long] = parts[1]
            out[parts[1]] = parts[1]
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", default=str(ROOT / ".cache" / "ucd"))
    cache = pathlib.Path(parser.parse_args().cache)
    cache.mkdir(parents=True, exist_ok=True)
    text = {name: fetch(cache, name) for name in FILES}
    names = text["PropertyValueAliases.txt"]

    category = [0] * SIZE
    combining = [0] * SIZE
    canonical: dict[int, list[int]] = {}
    first = None
    for line in text["UnicodeData.txt"].splitlines():
        f = line.split(";")
        c = int(f[0], 16)
        if f[1].endswith("First>"):
            first = c
            continue
        for k in range(first if first is not None else c, c + 1):
            category[k] = CATEGORY.index(f[2])
            combining[k] = int(f[3])
        first = None
        if f[5] and not f[5].startswith("<"):
            canonical[c] = [int(x, 16) for x in f[5].split()]

    line_names = aliases(names, "lb")
    line = [0] * SIZE
    for a, b, v in ranges(text["LineBreak.txt"], True):
        v = line_names.get(v, v)
        code = LINE.index("AL" if v in ("AI", "SG", "XX") else v)
        line[a : b + 1] = [code] * (b + 1 - a)
    bidi_names = aliases(names, "bc")
    bidi = [0] * SIZE
    for a, b, v in ranges(text["DerivedBidiClass.txt"], True):
        bidi[a : b + 1] = [BIDI.index(bidi_names[v])] * (b + 1 - a)
    flags = [0] * SIZE
    for a, b, v in ranges(text["EastAsianWidth.txt"], True):
        wide = v in ("F", "W", "H", "Wide")
        for k in range(a, b + 1):
            flags[k] = (flags[k] & ~FLAG_EAST_ASIAN) | (FLAG_EAST_ASIAN if wide else 0)
    for a, b, v in ranges(text["emoji-data.txt"]):
        if v == "Extended_Pictographic":
            for k in range(a, b + 1):
                flags[k] |= FLAG_PICTOGRAPHIC
        elif v == "Emoji_Presentation":
            for k in range(a, b + 1):
                flags[k] |= FLAG_EMOJI
    for a, b, v in ranges(text["DerivedCoreProperties.txt"]):
        if v == "Default_Ignorable_Code_Point":
            for k in range(a, b + 1):
                flags[k] |= FLAG_IGNORABLE
    script_names = aliases(names, "sc")
    tags = ["Zzzz", "Zyyy", "Zinh"]
    script = [0] * SIZE
    for a, b, v in ranges(text["Scripts.txt"]):
        tag = script_names[v]
        if tag not in tags:
            tags.append(tag)
        script[a : b + 1] = [tags.index(tag)] * (b + 1 - a)
    joining = [0] * SIZE
    for k in range(SIZE):
        # marks and format characters are transparent when the file does not list them
        if CATEGORY[category[k]] in ("Mn", "Me", "Cf"):
            joining[k] = JOINING.index("T")
    groups = {}
    for row in text["ArabicShaping.txt"].splitlines():
        parts = [p.strip() for p in row.split("#")[0].split(";")]
        if len(parts) == 4:
            joining[int(parts[0], 16)] = JOINING.index(parts[2])
            groups[int(parts[0], 16)] = parts[3]

    # One record per distinct combination; a three-step table finds the record of a character.
    records: dict[tuple, int] = {}
    cells = []
    for k in range(SIZE):
        record = (line[k], bidi[k], category[k], combining[k], script[k], joining[k], flags[k])
        cells.append(records.setdefault(record, len(records)))
    blocks: dict[tuple, int] = {}
    index = []
    for at in range(0, SIZE, BLOCK):
        block = tuple(cells[at : at + BLOCK])
        index.append(blocks.setdefault(block, len(blocks)))
    groups_of_blocks: dict[tuple, int] = {}
    top = bytes(groups_of_blocks.setdefault(tuple(index[at : at + GROUP]), len(groups_of_blocks)) for at in range(0, len(index), GROUP))
    out = bytearray()
    index_bytes = b"".join(struct.pack(">H", b) for group in groups_of_blocks for b in group)
    block_bytes = b"".join(struct.pack(">H", c) for block in blocks for c in block)
    record_bytes = b"".join(bytes(r) + b"\0" for r in records)
    out += top + index_bytes + block_bytes + record_bytes

    pairs = {}
    for c, parts in canonical.items():
        pairs[c] = (parts[0], parts[1] if len(parts) > 1 else 0)
    decompositions = b"".join(
        c.to_bytes(3, "big") + a.to_bytes(3, "big") + b.to_bytes(3, "big") for c, (a, b) in sorted(pairs.items()))
    mirrors = b"".join(
        a.to_bytes(3, "big") + int(v, 16).to_bytes(3, "big") for a, _, v in sorted(ranges(text["BidiMirroring.txt"])))
    brackets = b""
    for a, _, v in sorted(ranges(text["BidiBrackets.txt"])):
        other, kind = v.split()
        brackets += a.to_bytes(3, "big") + int(other, 16).to_bytes(3, "big") + (b"\1" if kind == "o" else b"\2")

    source = HEADER + f"// Unicode {VERSION}.\nnamespace pdfdata\n\n"
    source += f"/// Characters per block of the three-step table, and blocks per group.\npub const TYPE_BLOCK: u64 = {BLOCK}\npub const TYPE_GROUP: u64 = {GROUP}\n"
    source += f"pub const TYPE_GROUPS_AT: u64 = {len(top)}\n"
    source += f"pub const TYPE_BLOCKS_AT: u64 = {len(top) + len(index_bytes)}\n"
    source += f"pub const TYPE_RECORDS_AT: u64 = {len(top) + len(index_bytes) + len(block_bytes)}\n\n"
    source += byte_const("TYPE_PROPERTIES", bytes(out)).replace("const ", "pub const ", 1) + "\n"
    source += "/// Canonical decompositions: character, first part, second part or 0; three bytes each, sorted.\n"
    source += byte_const("TYPE_DECOMPOSITIONS", decompositions).replace("const ", "pub const ", 1) + "\n"
    source += "/// Character and its mirror image; three bytes each, sorted.\n"
    source += byte_const("TYPE_MIRRORS", mirrors).replace("const ", "pub const ", 1) + "\n"
    source += "/// Bracket, its pair, and 1 for an opening or 2 for a closing one, sorted.\n"
    source += byte_const("TYPE_BRACKETS", brackets).replace("const ", "pub const ", 1) + "\n"
    source += "/// The ISO 15924 tags of the scripts, four letters each, by the number in the records. Plain text, from Scripts.txt and PropertyValueAliases.txt.\n"
    source += byte_const("TYPE_SCRIPTS", "".join(tags).encode()).replace("const ", "pub const ", 1) + "\n"
    for tag in ("Latn Grek Cyrl Armn Geor Hebr Arab Hani Hira Kana Hang Bopo Thai Laoo Syrc Nkoo Mong Goth Copt Glag "
                "Cher Ethi Tfng Ogam Runr Vaii Yiii Lisu Deva Tibt Khmr Mymr").split():
        source += f"pub const SCRIPT_{tag.upper()}: u8 = {tags.index(tag)}\n"
    (ROOT / "pdfdata" / "src" / "type_unicode.blood").write_text(source)
    print(f"{len(records)} records, {len(blocks)} blocks, {len(out)} bytes, {len(decompositions)} decompositions, "
          f"{len(mirrors) + len(brackets)} mirrors, {len(tags)} scripts")


if __name__ == "__main__":
    main()
