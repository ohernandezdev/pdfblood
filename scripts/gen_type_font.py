#!/usr/bin/env python3
"""Writes pdfdata/src/type_font.blood: the font inside the program, for computers without any.

Arimo Regular (the widths of Arial) with Latin, Greek and Cyrillic, without instructions, and a few signs of Noto Sans Symbols 2 put
in. Both are under the SIL Open Font License; the result has a name of its own. Needs the Python package fonttools.

  .venv/bin/python scripts/gen_type_font.py [--cache DIR]
"""

import argparse
import hashlib
import io
import pathlib
import sys
import urllib.request
import zlib

from fontTools import subset
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from gen_data import HEADER, byte_const  # noqa: E402

BASE = "https://raw.githubusercontent.com/google/fonts/main/ofl/"
FILES = {
    "Arimo-VF.ttf": ("arimo/Arimo%5Bwght%5D.ttf", "e43898b143ec826ac8cb4034816458a7047fbe0836558de2a1f8c6223ae3e0ca"),
    "NSS2.ttf": ("notosanssymbols2/NotoSansSymbols2-Regular.ttf", "7d5fb73b7ca67a6798101741f5d280a3d016a56a197afcd4199dbb57b4b82a21"),
}
NAME = "Pdfblood Fallback"
WANTED = [(0x20, 0x7E), (0xA0, 0x24F), (0x2B0, 0x2DD), (0x300, 0x328), (0x370, 0x3FF), (0x400, 0x4FF), (0x1E80, 0x1E85),
          (0x1EA0, 0x1EF9), (0x2000, 0x206F), (0x2070, 0x209C), (0x20A0, 0x20BF), (0x2100, 0x214F), (0x2190, 0x21FF),
          (0x2200, 0x22FF), (0x2300, 0x23FF), (0x2500, 0x25FF), (0x2600, 0x266F), (0xFB01, 0xFB02), (0xFFFD, 0xFFFD)]
SIGNS = [0x2605, 0x2606, 0x260E, 0x2610, 0x2611, 0x2612, 0x2709, 0x2713, 0x2714, 0x2717, 0x2718, 0x274F, 0x2794, 0x279C, 0x25B6, 0x25C0, 0x25CF, 0x25A0]


def fetch(cache: pathlib.Path, name: str) -> bytes:
    path = cache / name
    where, digest = FILES[name]
    if not path.exists():
        with urllib.request.urlopen(BASE + where, timeout=120) as response:
            path.write_bytes(response.read())
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        sys.exit(f"{name}: unexpected digest {hashlib.sha256(data).hexdigest()}")
    return data


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=pathlib.Path, default=ROOT / "build" / "data-cache")
    cache = parser.parse_args().cache
    cache.mkdir(parents=True, exist_ok=True)
    font = instancer.instantiateVariableFont(TTFont(io.BytesIO(fetch(cache, "Arimo-VF.ttf")), recalcTimestamp=False), {"wght": 400})
    options = subset.Options()
    options.hinting = False
    options.layout_features = ["kern", "mark", "mkmk", "ccmp", "liga", "locl"]
    options.name_IDs = []
    options.notdef_outline = True
    options.glyph_names = False
    options.drop_tables += ["STAT", "MVAR", "HVAR", "avar", "fvar", "gvar", "DSIG", "meta", "gasp"]
    cutter = subset.Subsetter(options)
    cutter.populate(unicodes=[c for a, b in WANTED for c in range(a, b + 1)])
    cutter.subset(font)
    signs = TTFont(io.BytesIO(fetch(cache, "NSS2.ttf")))
    have, theirs, outlines = font.getBestCmap(), signs.getBestCmap(), signs.getGlyphSet()
    scale = font["head"].unitsPerEm / signs["head"].unitsPerEm
    order = font.getGlyphOrder()
    added = {}
    for c in SIGNS:
        if c in have or c not in theirs:
            continue
        pen = TTGlyphPen(None)
        outlines[theirs[c]].draw(TransformPen(pen, (scale, 0, 0, scale, 0, 0)))
        name = f"uni{c:04X}"
        glyph = pen.glyph()
        order.append(name)
        font["glyf"].glyphs[name] = glyph
        glyph.recalcBounds(font["glyf"])
        font["hmtx"].metrics[name] = (round(signs["hmtx"][theirs[c]][0] * scale), getattr(glyph, "xMin", 0))
        added[c] = name
    font.setGlyphOrder(order)
    font["maxp"].numGlyphs = len(order)
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap.update(added)
    font["name"].names = []
    for number, text in ((1, NAME), (2, "Regular"), (4, NAME), (6, NAME.replace(" ", ""))):
        font["name"].setName(text, number, 3, 1, 0x409)
    out = io.BytesIO()
    font.save(out, reorderTables=True)
    data = out.getvalue()
    packed = zlib.compress(data, 9)
    source = HEADER + f"namespace pdfdata\n\n/// The length of the font when it is unpacked.\npub const TYPE_FONT_SIZE: u64 = {len(data)}\n"
    source += byte_const("TYPE_FONT", packed).replace("const ", "pub const ", 1)
    (ROOT / "pdfdata" / "src" / "type_font.blood").write_text(source)
    print(f"{len(order)} glyphs, {len(data)} bytes, {len(packed)} packed; signs added: {len(added)}")


if __name__ == "__main__":
    main()
