#!/usr/bin/env python3
"""Checks subset fonts with fontTools: they load, and every glyph has the outline and the width it has in the full font. Glyphs that
are none of the font, only so and so wide, are empty and have that width.

  .venv/bin/python tools/subset_test.py --fonts FILE[#INDEX]... [--glyphs N]
"""

import argparse
import io
import pathlib
import random
import subprocess
import sys
import tempfile

from fontTools.cffLib import CFFFontSet
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont


# an entry of the list with this bit is empty and as wide as the other bits say, in units of the font
BLANK = 0x80000000


def cff_font(data: bytes):
    fonts = CFFFontSet()
    fonts.decompile(io.BytesIO(data), None)
    return fonts[0]


def outline(glyphs, name):
    pen = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(pen)
    return pen.value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", default="build/type_probe")
    parser.add_argument("--fonts", nargs="+", required=True)
    parser.add_argument("--glyphs", type=int, default=60)
    a = parser.parse_args()
    chance = random.Random(7)
    with tempfile.TemporaryDirectory() as folder:
        jobs, lines = [], []
        for i, name in enumerate(a.fonts):
            path, _, index = name.partition("#")
            font = TTFont(path, fontNumber=int(index or 0), lazy=True)
            count = font["maxp"].numGlyphs
            chosen = [0] + chance.sample(range(1, count), min(a.glyphs, count - 1))
            # a number in CFF ends at 32,767
            for width in (0, 333, 1500, 30000):
                chosen.insert(chance.randrange(1, len(chosen) + 1), BLANK | width)
            out = f"{folder}/{i}"
            jobs.append((path, font, chosen, out))
            lines.append(f"{path}\t{int(index or 0)}\t{out}\t{' '.join(f'{g:x}' for g in chosen)}")
        pathlib.Path(folder, "jobs").write_text("\n".join(lines) + "\n")
        run = subprocess.run([a.probe, "subset", f"{folder}/jobs"], capture_output=True, timeout=100)
        states = run.stdout.decode().splitlines()
        if run.returncode or len(states) != len(jobs):
            sys.exit(f"probe failed: {run.returncode} {run.stderr[-300:]!r}")
        bad = glyphs_seen = checked = strokes = 0
        for (path, font, chosen, out), state in zip(jobs, states):
            data = pathlib.Path(out).read_bytes()
            kind = state.split()[0]
            order = font.getGlyphOrder()
            full = font.getGlyphSet()
            problem = ""
            if kind == "glyf":
                small = TTFont(io.BytesIO(data))
                for table in small.keys():
                    small[table]
                own = small.getGlyphSet()
                names = small.getGlyphOrder()
                for new, old in enumerate(chosen):
                    if old & BLANK:
                        if outline(own, names[new]) or small["hmtx"][names[new]] != (old ^ BLANK, 0):
                            problem = f"blank {old ^ BLANK}"
                        continue
                    strokes += len(outline(full, order[old]))
                    if outline(full, order[old]) != outline(own, names[new]) or small["hmtx"][names[new]][0] != font["hmtx"][order[old]][0]:
                        problem = f"glyph {old}"
            elif kind == "cff":
                top = cff_font(data)
                for new, old in enumerate(chosen):
                    pen = DecomposingRecordingPen(None)
                    name = ".notdef" if new == 0 else f"cid{new:05d}"
                    top.CharStrings[name].draw(pen)
                    strokes += len(pen.value)
                    if old & BLANK:
                        if pen.value or top.CharStrings[name].width != (old ^ BLANK):
                            problem = f"blank {old ^ BLANK}"
                        continue
                    if pen.value != outline(full, order[old]):
                        problem = f"glyph {old}"
            elif "glyf" in font or "CFF " in font:
                problem = "no subset"
            checked += 1
            glyphs_seen += len(chosen)
            if problem:
                bad += 1
                print(f"{path}: {kind} {problem}")
        print(f"{checked - bad} of {checked} fonts, {glyphs_seen} glyphs, {strokes} pen strokes")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
