#!/usr/bin/env python3
"""Writes src/data/person_names.blood: first names of the 1990 census and surnames of the 2010 census of the United States, works of
the federal government and free of copyright, and first names of children born in New York City since 2011, which the city gives without
restrictions on their use (Administrative Code, section 23-502).

    python3 scripts/gen_name_data.py FOLDER [SURNAMES]
                                    with dist.female.first and dist.male.first from
                                                https://www2.census.gov/topics/genealogy/1990surnames/
                                    and Names_2010Census.csv out of names.zip from
                                                https://www2.census.gov/topics/genealogy/2010surnames/
                                    and newborns.csv from
                                                https://data.cityofnewyork.us/resource/25th-nujf.csv?$limit=100000

A name is kept as some bits of its hash, and of these only the step from the one before: less than two bytes for each, and one word
in some thousands is taken for a name by chance."""

import csv
import pathlib
import re
import sys

folder = pathlib.Path(sys.argv[1])
most = int(sys.argv[2]) if len(sys.argv) > 2 else 20_000


def word_hash(word: str) -> int:
    """As `word_hash` of src/pii_labels.blood."""
    h = 0xCBF29CE484222325
    for b in word.encode():
        h = (h ^ b) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return h


def table(names: set[str], blocks: int, size: int, low: int) -> tuple[bytes, bytes]:
    """The lowest `size` bits of the folded hashes in their order, as steps from one to the next: how often 2^low goes into the
    step, as so many ones and a zero, then its lowest `low` bits. A block begins with each value of the highest bits, and
    `starts` says at which bit."""
    keys = sorted({(word_hash(n) ^ word_hash(n) >> 32) & ((1 << size) - 1) for n in names})
    bits: list[int] = []
    starts, i = b"", 0
    for block in range(blocks):
        starts += len(bits).to_bytes(3, "little")
        before = block * ((1 << size) // blocks)
        end = before + (1 << size) // blocks
        while i < len(keys) and keys[i] < end:
            step = keys[i] - before
            bits += [1] * (step >> low) + [0] + [step >> k & 1 for k in range(low)]
            before = keys[i]
            i += 1
    starts += len(bits).to_bytes(3, "little")
    bits += [0] * (-len(bits) % 8 + 32)
    return starts, bytes(sum(b << k for k, b in enumerate(bits[j : j + 8])) for j in range(0, len(bits), 8))


def literal(data: bytes) -> str:
    return "".join("\\x%02x" % b for b in data)


first = {line.split()[0].lower() for file in ("dist.female.first", "dist.male.first") for line in (folder / file).read_text().splitlines()}
newborn = {re.sub("[^a-z]", "", row["nm"].lower()) for row in csv.DictReader((folder / "newborns.csv").open())}
first |= newborn
rows = list(csv.reader((folder / "Names_2010Census.csv").open(encoding="latin-1")))[1:]
last = {row[0].lower() for row in rows[:most] if row[0] != "ALL OTHER NAMES"}
out = f'''// Written by scripts/gen_name_data.py from files of the census (census.gov) and of New York City (data.cityofnewyork.us). Do not edit.
namespace pdfblood

/// {len(first)} first names, and {len(last)} surnames.
'''
for name, names, blocks, size, low in (("FIRST", {n for n in first if len(n) > 2}, 256, 26, 13), ("LAST", {n for n in last if len(n) > 1}, 1024, 27, 12)):
    starts, rests = table(names, blocks, size, low)
    out += f'pub const {name}_STARTS: [u8; {len(starts)}] = b"{literal(starts)}"\n'
    out += f'pub const {name}_STEPS: [u8; {len(rests)}] = b"{literal(rests)}"\n'
    print(name, len(names), "names,", len(starts) + len(rests), "bytes")
pathlib.Path("src/data/person_names.blood").write_text(out)
