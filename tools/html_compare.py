#!/usr/bin/env python3
"""Prints pages of HTML with pdfblood and with Chromium, matches their words, measures how far they are apart, and puts both
renders side by side for looking.

  python3 -I tools/html_compare.py PDFBLOOD CHROMIUM PAGE.html... [-o DIR] [--pages 4] [--dpi 60]

Needs pdftotext, pdftoppm and pdfinfo (Poppler). In the pictures, left is pdfblood and right the browser. Rows of tables are kept whole
in both, and headings with what follows them: these are our rules, and the browser gets them as a style sheet before those of the page.
"""
import argparse
import html
import pathlib
import re
import statistics
import struct
import subprocess
import sys
import tempfile
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from chromium import Browser

ROW_RULE = b"<style>tr{break-inside:avoid}h1,h2,h3,h4,h5,h6{break-after:avoid}</style>"


def browser_print(browser, page, out, size):
    data = page.read_bytes()
    head = re.search(rb"<head[^>]*>", data, re.I) or re.search(rb"<html[^>]*>", data, re.I) or re.match(rb"\s*<!doctype[^>]*>", data, re.I)
    at = head.end() if head else 0
    with tempfile.TemporaryDirectory() as folder:
        # beside the page through a base address, so that its folder is not written to
        copy = pathlib.Path(folder) / "page.html"
        copy.write_bytes(data[:at] + f'<base href="file://{page.parent}/">'.encode() + ROW_RULE + data[at:])
        out.write_bytes(browser.print(f"file://{copy}", *size))


def paper(pdf):
    """The size of the first page, in points."""
    text = subprocess.run(["pdfinfo", pdf], capture_output=True, timeout=60).stdout.decode()
    return tuple(map(float, re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", text).groups()))


def words(pdf):
    text = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
    pages = []
    for page in text.split("<page ")[1:]:
        pages.append([(html.unescape(w[4]), float(w[0]), float(w[3])) for w in
                      re.findall(r'<word xMin="([^"]*)" yMin="([^"]*)" xMax="([^"]*)" yMax="([^"]*)">(.*?)</word>', page)])
    return pages


def distances(ours, theirs):
    """For each word of the browser, the distance to the same word of ours; words with the same text are paired in their order."""
    places = {}
    for number, page in enumerate(ours):
        for text, x, y in page:
            places.setdefault(text, []).append((number, x, y))
    used, out, lost = {}, [], []
    for number, page in enumerate(theirs):
        for text, x, y in page:
            k = used.get(text, 0)
            if k >= len(places.get(text, ())):
                lost.append(text)
                continue
            used[text] = k + 1
            p, a, b = places[text][k]
            out.append(((abs(a - x) ** 2 + abs(b - y) ** 2) ** 0.5 if p == number else 9999.0, text, number + 1))
    return out, lost


def render(pdf, page, dpi):
    done = subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(page), "-l", str(page), pdf], capture_output=True, timeout=60).stdout
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", done)
    if not m:
        return 1, 1, b"\xff\xff\xff"
    return int(m[1]), int(m[2]), done[m.end():]


def side_by_side(path, pairs):
    """Rows of pictures with a red line between them, as PNG."""
    width = max(a[0] + b[0] + 6 for a, b in pairs)
    rows = bytearray()
    for a, b in pairs:
        for y in range(max(a[1], b[1])):
            left = a[2][3 * a[0] * y: 3 * a[0] * (y + 1)] if y < a[1] else b"\xcc" * (3 * a[0])
            right = b[2][3 * b[0] * y: 3 * b[0] * (y + 1)] if y < b[1] else b"\xcc" * (3 * b[0])
            line = left + b"\xff\x00\x00" * 6 + right
            rows += b"\0" + line + b"\xcc" * (3 * width - len(line))
        rows += b"\0" + b"\xff\x00\x00" * width
    height = len(rows) // (3 * width + 1)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pdfblood")
    parser.add_argument("chromium")
    parser.add_argument("html", nargs="+", type=pathlib.Path)
    parser.add_argument("-o", "--output", type=pathlib.Path, default=pathlib.Path("build/html-compare"))
    parser.add_argument("--pages", type=int, default=4, help="pages to put in the picture")
    parser.add_argument("--from-page", type=int, default=1)
    parser.add_argument("--dpi", type=int, default=60)
    parser.add_argument("--reference", type=pathlib.Path, help="a print of the browser made before, instead of a new one")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    browser = None
    for page in args.html:
        page = page.resolve()
        name = page.parent.name if page.stem == "index" else page.stem
        ours, theirs = args.output / f"{name}.pdf", args.reference or args.output / f"{name}.browser.pdf"
        done = subprocess.run([args.pdfblood, "from-html", page, "-o", ours, "--force"], capture_output=True, timeout=90)
        if done.returncode not in (0, 6):
            print(f"{name}: exit {done.returncode}: {done.stderr.decode(errors='replace').strip()}")
            continue
        if not args.reference:
            browser = browser or Browser(args.chromium)
            browser_print(browser, page, theirs, paper(ours))
        a, b = words(ours), words(theirs)
        apart, lost = distances(a, b)
        far = [d for d in apart if d[0] > 4]
        middle = statistics.median(d[0] for d in apart) if apart else 0
        print(f"{name}: pages {len(a)} and {len(b)}, words {sum(map(len, a))} and {sum(map(len, b))}, median distance {middle:.2f} pt, "
              f"{100 * (1 - len(far) / max(len(apart), 1)):.1f} % within 4 pt, {len(lost)} not found {lost[:6]}")
        if far:
            print("   first far ones:", ", ".join(f"{t!r} on page {p} by {d:.0f} pt" for d, t, p in far[:5]))
        last = min(max(len(a), len(b)), args.from_page + args.pages - 1)
        side_by_side(args.output / f"{name}.png", [(render(ours, p, args.dpi), render(theirs, p, args.dpi)) for p in range(args.from_page, last + 1)])

    if browser:
        browser.close()


if __name__ == "__main__":
    main()
