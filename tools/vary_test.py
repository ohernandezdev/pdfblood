#!/usr/bin/env python3
"""Checks subsets of variable fonts at a weight: outlines and widths within a unit or so of what fontTools computes.

  .venv/bin/python tools/vary_test.py --weight 700 FILE...
"""

import argparse
import io
import pathlib
import random
import subprocess
import sys
import tempfile

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont


def outline(glyphs, name):
    pen = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(pen)
    return pen.value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--weight", type=int, default=700)
    parser.add_argument("fonts", nargs="+")
    a = parser.parse_args()
    chance, bad = random.Random(5), 0
    with tempfile.TemporaryDirectory() as folder:
        for path in a.fonts:
            font = TTFont(path)
            order = font.getGlyphOrder()
            chosen = [0] + chance.sample(range(1, len(order)), min(150, len(order) - 1))
            job, out = pathlib.Path(folder, "jobs"), pathlib.Path(folder, "out")
            job.write_text(f"{path}\t0\t{out}\t{' '.join(f'{g:x}' for g in chosen)}\n")
            subprocess.run(["build/type_probe", "subset", str(job), str(a.weight)], check=True, capture_output=True, timeout=60)
            place = {"wght": a.weight, "opsz": 16}
            limits = {x.axisTag: (x.minValue, x.maxValue) for x in font["fvar"].axes}
            place = {k: max(limits[k][0], min(limits[k][1], v)) for k, v in place.items() if k in limits}
            full, small = font.getGlyphSet(location=place), TTFont(io.BytesIO(out.read_bytes()))
            own, names = small.getGlyphSet(), small.getGlyphOrder()
            worst = points = 0
            for new, old in enumerate(chosen):
                x, y = outline(full, order[old]), outline(own, names[new])
                if [p[0] for p in x] != [p[0] for p in y]:
                    worst = 9999
                    continue
                worst = max(worst, abs(full[order[old]].width - small["hmtx"][names[new]][0]))
                for (_, p), (_, q) in zip(x, y):
                    for u, v in zip(p, q):
                        if u and v:
                            points += 1
                            worst = max(worst, abs(u[0] - v[0]), abs(u[1] - v[1]))
            # places of parts and points are rounded one after another
            bad += worst > 2
            print(f"{pathlib.Path(path).name}: {len(chosen)} glyphs, {points} points, at most {worst:.2f} units off")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
