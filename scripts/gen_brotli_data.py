#!/usr/bin/env python3
"""Writes pdfdata/src/brotli.blood: the static dictionary and the word transformations of Brotli, from the text of RFC 7932.

  python3 -I scripts/gen_brotli_data.py [--cache DIR]
"""

import argparse
import ast
import hashlib
import pathlib
import re
import sys
import urllib.request
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from gen_data import HEADER, byte_const  # noqa: E402

URL = "https://www.rfc-editor.org/rfc/rfc7932.txt"
DIGEST = "394abd1879e016f4eac89512c2acaf92f7b2d67feb8ab58b6b118c213be07146"
KINDS = ["Identity", "FermentFirst", "FermentAll"] + [f"OmitFirst{i}" for i in range(1, 10)] + [f"OmitLast{i}" for i in range(1, 10)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=pathlib.Path, default=ROOT / "build" / "data-cache")
    cache = parser.parse_args().cache
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / "rfc7932.txt"
    if not path.exists():
        with urllib.request.urlopen(URL, timeout=120) as response:
            path.write_bytes(response.read())
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        sys.exit("rfc7932.txt: unexpected digest")
    text = data.decode("latin-1")
    first, second = text.rindex("Appendix A.  Static Dictionary Data"), text.rindex("Appendix B.  List of Word Transformations")
    words = bytes.fromhex("".join(re.findall(r"^ {6}([0-9a-f]{2,64})$", text[first:second], re.M)))
    if len(words) != 122784 or zlib.crc32(words) != 0x5136CB04:
        sys.exit(f"the dictionary is not that of the standard: {len(words)} bytes")
    rows = re.findall(r'^ +(\d+) +("(?:[^"\\]|\\.)*") +(\w+) +("(?:[^"\\]|\\.)*")$', text[second : text.rindex("Appendix C.")], re.M)
    out = bytearray()
    for i, (number, prefix, kind, suffix) in enumerate(rows):
        if int(number) != i:
            sys.exit(f"transformation {i} is missing")
        read = [ast.literal_eval(s).encode("latin-1") for s in (prefix, suffix)]
        out += read[0] + b"\0" + bytes([KINDS.index(kind)]) + read[1] + b"\0"
    if len(rows) != 121 or len(out) != 648 or zlib.crc32(out) != 0x3D965F81:
        sys.exit(f"the transformations are not those of the standard: {len(rows)}, {len(out)} bytes")
    packed = zlib.compress(words, 9)
    source = HEADER + "namespace pdfdata\n\n/// The dictionary of Brotli (RFC 7932, appendix A), deflated.\n"
    source += byte_const("BROTLI_WORDS", packed).replace("const ", "pub const ", 1)
    source += "\n/// The word transformations (appendix B): text before, a zero, the kind, text after, a zero.\n"
    source += byte_const("BROTLI_TRANSFORMS", bytes(out)).replace("const ", "pub const ", 1)
    (ROOT / "pdfdata" / "src" / "brotli.blood").write_text(source)
    print(f"{len(packed)} bytes of dictionary, {len(out)} of transformations")


if __name__ == "__main__":
    main()
