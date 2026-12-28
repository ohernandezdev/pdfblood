#!/usr/bin/env python3
"""Draws glyphs from subset fonts and from the full fonts with PDFium (the engine of Chromium), Poppler and Ghostscript, and compares
the pictures dot by dot. Ghostscript is told not to fit outlines to dots, since subset fonts go without the instructions for that.
Needs pypdfium2, Pillow and fontTools.

  .venv/bin/python tools/subset_look.py --fonts FILE[#INDEX]... [--glyphs N] [--sheet OUT.png]
"""

import argparse
import io
import pathlib
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

import pypdfium2
from fontTools.ttLib import TTFont
from PIL import Image, ImageChops

ACROSS, CELL, SIZE = 10, 48, 30


def pdf(faces: list[tuple[bytes, bool, list[int]]]) -> bytes:
    """A page for each face: its file, whether that is CFF, and the CIDs to draw."""
    out, places = bytearray(b"%PDF-1.5\n"), {}

    def add(number: int, body: bytes, data: bytes | None = None) -> None:
        places[number] = len(out)
        out.extend(b"%d 0 obj\n" % number + body)
        if data is not None:
            out.extend(b"stream\n" + data + b"\nendstream")
        out.extend(b"\nendobj\n")

    pages = []
    for k, (file, compact, cids) in enumerate(faces):
        n = 3 + 6 * k
        pages.append(n)
        rows = (len(cids) + ACROSS - 1) // ACROSS
        height = rows * CELL + 20
        text = "BT/F %d Tf " % SIZE + "".join(f"1 0 0 1 {10 + i % ACROSS * CELL} {height - (i // ACROSS + 1) * CELL + 6} Tm<{c:04x}>Tj " for i, c in enumerate(cids)) + "ET"
        add(n, f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {ACROSS * CELL + 20} {height}]/Contents {n + 1} 0 R/Resources<</Font<</F {n + 2} 0 R>>>>>>".encode())
        add(n + 1, b"<</Length %d>>" % len(text), text.encode())
        add(n + 2, f"<</Type/Font/Subtype/Type0/BaseFont/AAAAAA+T{k}/Encoding/Identity-H/DescendantFonts[{n + 3} 0 R]>>".encode())
        add(n + 3, f"<</Type/Font/Subtype/CIDFontType{0 if compact else 2}/BaseFont/AAAAAA+T{k}/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/DW 1000/FontDescriptor {n + 4} 0 R{'' if compact else '/CIDToGIDMap/Identity'}>>".encode())
        add(n + 4, f"<</Type/FontDescriptor/FontName/AAAAAA+T{k}/Flags 4/FontBBox[-1000 -1000 3000 3000]/ItalicAngle 0/Ascent 900/Descent -200/CapHeight 700/StemV 80/FontFile{3 if compact else 2} {n + 5} 0 R>>".encode())
        add(n + 5, f"<</Length {len(file)}{'/Subtype/CIDFontType0C' if compact else f'/Length1 {len(file)}'}>>".encode(), file)
    add(1, b"<</Type/Catalog/Pages 2 0 R>>")
    add(2, f"<</Type/Pages/Count {len(pages)}/Kids[{' '.join(f'{n} 0 R' for n in pages)}]>>".encode())
    at, count = len(out), 3 + 6 * len(faces)
    out.extend(b"xref\n0 %d\n0000000000 65535 f \n" % count + b"".join(b"%010d 00000 n \n" % places[i] for i in range(1, count)))
    out.extend(b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (count, at))
    return bytes(out)


def drawn(path: pathlib.Path) -> dict[str, tuple[list[Image.Image], str]]:
    """The two pages from each renderer, and what it complained of."""
    out = {}
    run = subprocess.run(["pdftoppm", "-r", "144", "-png", path, path.with_suffix(".p")], capture_output=True, timeout=60)
    out["Poppler"] = ([Image.open(f).convert("L") for f in sorted(path.parent.glob(path.stem + ".p-*.png"))], run.stderr.decode())
    run = subprocess.run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-r144", "-sDEVICE=pnggray", "-dTextAlphaBits=4", "-dGridFitTT=0", f"-sOutputFile={path.with_suffix('.g')}-%d.png", path], capture_output=True, timeout=60)
    out["Ghostscript"] = ([Image.open(f).convert("L") for f in sorted(path.parent.glob(path.stem + ".g-*.png"))], (run.stdout + run.stderr).decode())
    return out


def pdfium(path: pathlib.Path) -> list[Image.Image]:
    with pypdfium2.PdfDocument(path) as doc:
        return [doc[i].render(scale=2).to_pil().convert("L") for i in range(len(doc))]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", default="build/type_probe")
    parser.add_argument("--fonts", nargs="+", required=True)
    parser.add_argument("--glyphs", type=int, default=60)
    parser.add_argument("--sheet")
    a = parser.parse_args()
    chance = random.Random(11)
    with tempfile.TemporaryDirectory() as name:
        folder = pathlib.Path(name)
        jobs, lines = [], []
        for i, font in enumerate(a.fonts):
            path, _, index = font.partition("#")
            face = TTFont(path, fontNumber=int(index or 0), lazy=True)
            # glyphs with ink, so that there is something to compare; the first one is always .notdef
            count = face["maxp"].numGlyphs
            chosen = [0] + sorted(chance.sample(range(1, count), min(a.glyphs, count - 1)))
            jobs.append((font, face, chosen, folder / f"{i}.font"))
            lines.append(f"{path}\t{int(index or 0)}\t{folder}/{i}.font\t{' '.join(f'{g:x}' for g in chosen)}")
        (folder / "jobs").write_text("\n".join(lines) + "\n")
        run = subprocess.run([a.probe, "subset", folder / "jobs"], capture_output=True, timeout=100)
        kinds = [line.split()[0] for line in run.stdout.decode().splitlines()]
        if run.returncode or len(kinds) != len(jobs):
            sys.exit(f"probe failed: {run.returncode} {run.stderr[-300:]!r}")
        made = []
        for i, ((font, face, chosen, small), kind) in enumerate(zip(jobs, kinds)):
            if kind not in ("glyf", "cff"):
                sys.exit(f"{font}: no subset")
            if kind == "cff":
                full, cids = face.getTableData("CFF "), list(chosen)
                top = face["CFF "].cff[0]
                if hasattr(top, "ROS"):
                    names = top.charset
                    cids = [0 if g == 0 else int(names[g][3:]) for g in chosen]
            else:
                whole = io.BytesIO()
                face.save(whole)
                full, cids = whole.getvalue(), list(chosen)
            path = folder / f"{i}.pdf"
            path.write_bytes(pdf([(small.read_bytes(), kind == "cff", list(range(len(chosen)))), (full, kind == "cff", cids)]))
            made.append((font, path))
        with ThreadPoolExecutor(4) as pool:
            looks = list(pool.map(lambda m: drawn(m[1]), made))
        bad, ink, sheet = 0, 0, []
        same = {"PDFium": 0, "Poppler": 0, "Ghostscript": 0}
        for (font, path), look in zip(made, looks):
            look["PDFium"] = (pdfium(path), "")
            for who, (pages, said) in look.items():
                if len(pages) != 2 or said.strip():
                    bad += 1
                    print(f"{font} {who}: {len(pages)} pages, {said.strip()[:200]!r}")
                    continue
                off = ImageChops.difference(*pages).getextrema()[1]
                dark = sum(pages[1].histogram()[:128])
                ink += dark
                if off > 2 or not dark:
                    bad += 1
                    print(f"{font} {who}: dots differ by up to {off} of 255, {dark} dark dots in the full font")
                    sheet.append(pages)
                else:
                    same[who] += 1
        if a.sheet and sheet:
            width, height = max(p[0].width for p in sheet) * 2, sum(p[0].height for p in sheet)
            out, y = Image.new("L", (width, height), 255), 0
            for left, right in sheet:
                out.paste(left, (0, y))
                out.paste(right, (width // 2, y))
                y += left.height
            out.save(a.sheet)
        print(f"{len(made)} fonts; the same picture from " + ", ".join(f"{who} for {n}" for who, n in same.items()) + f"; {ink} dark dots compared")
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
