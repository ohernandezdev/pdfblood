#!/usr/bin/env python3
"""Paints the small cases of tests/paint/cases.txt with pdfblood and with Chromium's print to PDF, and compares the pages.

  .venv/bin/python tools/paint_test.py [--only NAME...] [--sheets] [--chromium BINARY]

Every case is a page of 170 by 120 pixels. Both files are drawn by Poppler at 192 dots an inch. The number is the mean difference
of the samples, in per cent, after a slight blur, so that edges that lie a fraction of a dot apart do not count for much.
Numbers only sort the cases: with --sheets, both are written side by side to build/paint for looking at. The pages of
Chromium are kept in build/paint until a case changes.
"""

import argparse
import hashlib
import pathlib
import shutil
import subprocess
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "paint"
SMALL = 0.8


def document(cases) -> str:
    # identifiers of the cases differ, so all can stand in one document
    pages = "".join(f"<section>{body}</section>\n" for _, body in cases)
    return ("<!doctype html><meta charset=utf-8><style>@page{size:170px 120px;margin:0}body{margin:0}"
            "section{height:100px;padding:10px;break-after:page;overflow:hidden}p{margin:4px 0}</style>\n" + pages)


def pages_of(pdf: pathlib.Path, stem: str) -> list[pathlib.Path]:
    for old in OUT.glob(f"{stem}-*.png"):
        old.unlink()
    subprocess.run(["pdftoppm", "-r", "192", "-png", str(pdf), str(OUT / stem)], check=True, timeout=100)
    return sorted(OUT.glob(f"{stem}-*.png"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", default="build/type_probe")
    parser.add_argument("--print", dest="printer", required=True, help="a program that prints IN.html to OUT.pdf with Chromium")
    parser.add_argument("--only", nargs="*", default=[])
    parser.add_argument("--sheets", action="store_true")
    a = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    lines = (ROOT / "tests/paint/cases.txt").read_text(encoding="utf-8").splitlines()
    cases = [tuple(line.split("|", 1)) for line in lines if line and not line.startswith("#")]
    for f in (ROOT / "tests/paint").iterdir():
        if f.suffix in (".png", ".jpg"):
            shutil.copy(f, OUT / f.name)
    page = OUT / "cases.html"
    text = document(cases)
    page.write_text(text, encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()
    mark = OUT / "chromium.sha256"
    if not mark.exists() or mark.read_text() != digest:
        subprocess.run([a.printer, str(page), str(OUT / "chromium.pdf")], check=True, timeout=100, stdout=subprocess.DEVNULL)
        mark.write_text(digest)
    run = subprocess.run([a.probe, "html", str(page), str(OUT / "own.pdf")], capture_output=True, timeout=60)
    print(run.stderr.decode()[-1500:], end="")
    if run.returncode:
        sys.exit(f"probe failed: {run.returncode}")
    own, other = pages_of(OUT / "own.pdf", "own"), pages_of(OUT / "chromium.pdf", "chromium")
    if len(own) != len(cases) or len(other) != len(cases):
        print(f"{len(cases)} cases, {len(own)} own pages, {len(other)} pages of Chromium")
    rows, strips = [], []
    for (name, _), x, y in zip(cases, own, other):
        if a.only and name not in a.only:
            continue
        p, q = Image.open(x).convert("RGB"), Image.open(y).convert("RGB")
        if p.size != q.size:
            q = q.resize(p.size)
        soft = [i.filter(ImageFilter.GaussianBlur(2)) for i in (p, q)]
        off = sum(ImageStat.Stat(ImageChops.difference(*soft)).mean) / 3 / 2.55
        rows.append((off, name))
        strip = Image.new("RGB", (2 * p.width + 12, p.height + 18), "#888")
        strip.paste(p, (0, 18))
        strip.paste(q, (p.width + 12, 18))
        ImageDraw.Draw(strip).text((4, 3), f"{name}  {off:.2f}", fill="white")
        strips.append(strip)
    for off, name in sorted(rows, reverse=True):
        if off > SMALL / 4:
            print(f"{off:6.2f} %  {name}")
    print(f"{sum(off <= SMALL for off, _ in rows)} of {len(rows)} cases within {SMALL} %")
    if a.sheets:
        for old in OUT.glob("sheet*.png"):
            old.unlink()
        for i in range(0, len(strips), 12):
            part = strips[i : i + 12]
            w, h = part[0].size
            sheet = Image.new("RGB", (3 * w + 24, (len(part) + 2) // 3 * (h + 8)), "#444")
            for k, s in enumerate(part):
                sheet.paste(s, (k % 3 * (w + 12), k // 3 * (h + 8)))
            sheet.save(OUT / f"sheet{i // 12:02d}.png")


if __name__ == "__main__":
    main()
