#!/usr/bin/env python3
"""Puts pictures into a PDF and compares how Poppler draws them with how Pillow decodes them, both on white.

  .venv/bin/python tools/image_test.py FILE...
"""

import pathlib
import subprocess
import sys
import tempfile

from PIL import Image, ImageOps


def shown(path: str):
    im = ImageOps.exif_transpose(Image.open(path))
    if im.mode in ("I;16", "I"):
        im = im.point(lambda v: v / 256).convert("L") if im.mode == "I" else Image.frombytes("L", im.size, im.tobytes()[1::2])
    im = im.convert("RGBA")
    white = Image.new("RGBA", im.size, "white")
    return Image.alpha_composite(white, im).convert("RGB")


def main() -> None:
    files = sys.argv[1:]
    bad = 0
    with tempfile.TemporaryDirectory() as folder:
        run = subprocess.run(["build/type_probe", "image", f"{folder}/a.pdf", *files], capture_output=True, timeout=60)
        if run.returncode:
            sys.exit(f"probe failed: {run.returncode} {run.stderr[-300:]!r}")
        print(run.stderr.decode(), end="")
        subprocess.run(["pdftoppm", "-r", "960", "-png", f"{folder}/a.pdf", f"{folder}/p"], check=True, capture_output=True, timeout=60)
        for path, page in zip(files, sorted(pathlib.Path(folder).glob("p-*.png"))):
            try:
                want = shown(path)
            except Exception as e:
                print(f"{pathlib.Path(path).name}: Pillow refuses it ({type(e).__name__})")
                continue
            # ten dots for a sample, of which the one in the middle counts: at that size Poppler does not blend samples
            large = Image.open(page).convert("RGB")
            got = large.resize((round(large.width / 10), round(large.height / 10)), Image.NEAREST)
            if got.size != want.size:
                bad += 1
                print(f"{pathlib.Path(path).name}: size {got.size}, not {want.size}")
                continue
            a, b = got.tobytes(), want.tobytes()
            off = max((abs(x - y) for x, y in zip(a, b)), default=0)
            # opacity in 8 bits and 16-bit samples round differently by a step or two
            if off > 3:
                bad += 1
                print(f"{pathlib.Path(path).name}: samples differ by up to {off}")
    print(f"{len(files) - bad} of {len(files)}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
