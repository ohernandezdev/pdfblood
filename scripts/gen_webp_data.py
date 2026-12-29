#!/usr/bin/env python3
"""Writes src/data/webp.blood: the probabilities and quantizer steps of VP8, the lossy half of WebP, from the text of RFC 6386.

  python3 -I scripts/gen_webp_data.py [--cache DIR]
"""

import argparse
import hashlib
import pathlib
import re
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from gen_data import HEADER, byte_const  # noqa: E402

URL = "https://www.rfc-editor.org/rfc/rfc6386.txt"
DIGEST = "c044997ae5e26f74dc28569f8866937412b2783e887c96e0c09372af78be411c"
# what the standard calls a table, ours, how many numbers it has, and what it is
TABLES = [
    ("coeff_update_probs", "WEBP_UPDATES", 4 * 8 * 3 * 11, "How likely a file changes each number of `WEBP_COEFFICIENTS` (13.4)."),
    ("default_coeff_probs", "WEBP_COEFFICIENTS", 4 * 8 * 3 * 11, "By kind of block, band, neighbours and branch: how likely the branch is not taken (13.5)."),
    ("kf_bmode_prob", "WEBP_MODES", 10 * 10 * 9, "By the modes above and to the left, and branch: the same for the mode of a small block (11.5)."),
]
STEPS = [("dc_qlookup", "WEBP_FIRST_STEPS", "The step of the first coefficient by the index of the quantizer, two bytes each (14.1)."),
         ("ac_qlookup", "WEBP_OTHER_STEPS", "And that of all others.")]


def numbers(text: str, name: str, count: int) -> list[int]:
    """The numbers of a table, past the lines between two pages of the standard."""
    # a table may be announced before it is written out
    for m in re.finditer(rf"const (?:Prob|int) {name}\s*(?:\[[^\]]*\]\s*)+=\s*\{{", text):
        body = text[m.end() : text.index("};", m.end())]
        body = re.sub(r"^(?:Bankoski, et al\..*|RFC 6386 .*)$", "", body, flags=re.M)
        body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
        found = [int(n) for n in re.findall(r"\d+", body)]
        if len(found) == count:
            return found
    sys.exit(f"{name}: not as expected")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=pathlib.Path, default=ROOT / "build" / "data-cache")
    cache = parser.parse_args().cache
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / "rfc6386.txt"
    if not path.exists():
        with urllib.request.urlopen(URL, timeout=120) as response:
            path.write_bytes(response.read())
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        sys.exit("rfc6386.txt: unexpected digest")
    text = data.decode("latin-1")
    source = HEADER.replace("gen_data", "gen_webp_data") + "namespace pdfblood.webp\n"
    for name, ours, count, about in TABLES:
        source += f"\n/// {about}\n" + byte_const(ours, bytes(numbers(text, name, count))).replace("const ", "pub const ", 1)
    for name, ours, about in STEPS:
        steps = b"".join(n.to_bytes(2, "big") for n in numbers(text, f"{name}", 128))
        source += f"\n/// {about}\n" + byte_const(ours, steps).replace("const ", "pub const ", 1)
    (ROOT / "src" / "data" / "webp.blood").write_text(source)
    print(f"{len(source)} characters")


if __name__ == "__main__":
    main()
