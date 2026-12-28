#!/usr/bin/env python3
"""Puts damaged fonts and pictures into pages, many in one process, and looks for crashes, hangs and too much memory.

  .venv/bin/python tools/type_fuzz.py --fonts FILE... [--cases 20000] [--first 0] [--jobs 4]

The fonts are cut down to some letters first, so that a changed byte is likely to matter, and also packed as WOFF and WOFF 2. Case N
is the same as long as the fonts are.
"""

import argparse
import io
import pathlib
import resource
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
LETTERS = "Wort AVfi12/e\u0301\u0644\u0627\u0645\u062d\u0651\u062f\u05e9\u05c1\u05b8\u4e2d\u6587\U0001f600\U0001f468\u200d\U0001f469\u0e01\u0e33"
MOST = 1 << 30


def seeds(folder: pathlib.Path, fonts: list[str]) -> list[str]:
    out = [ROOT / "tests/fonts/axis.ttf"]
    for i, name in enumerate(fonts):
        options = subset.Options(layout_features=["*"], notdef_outline=True, drop_tables=["DSIG", "SVG ", "EBDT", "EBLC", "EBSC"])
        font = TTFont(name, fontNumber=0)
        cut = subset.Subsetter(options)
        cut.populate(text=LETTERS)
        cut.subset(font)
        for flavor in (None, "woff", "woff2")[: 3 if i % 3 == 0 else 1]:
            font.flavor = flavor
            path = folder / f"{i}{flavor or ''}.font"
            font.save(path)
            if path.stat().st_size < 60000:
                out.append(path)
            else:
                print(f"{name}: too large even with few letters, left out")
    photo = Image.open(ROOT / "tests/paint/photo.jpg").convert("RGB").resize((48, 32))
    for name, image, more in (("a.jpg", photo, {}), ("b.jpg", photo, {"progressive": True}), ("c.jpg", photo.convert("CMYK"), {"restart_marker_blocks": 2}), ("a.png", photo, {}),
                              ("b.png", photo.quantize(16), {}), ("c.png", photo.convert("RGBA"), {}), ("d.png", photo.convert("1"), {}), ("e.png", photo.convert("L"), {})):
        image.save(folder / name, **more)
        out.append(folder / name)
    # a palette with a clear colour
    photo.quantize(8).save(folder / "f.png", transparency=3)
    out.append(folder / "f.png")
    (folder / "a.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 90 60"><defs><pattern id="p" width="9" height="7" patternTransform="rotate(9)"><path d="M0 0h5v5z"/></pattern><linearGradient id="g" '
        'gradientUnits="userSpaceOnUse" x1="3"><stop offset="0" stop-color="red"/><stop offset=".7" stop-color="blue" stop-opacity=".4"/></linearGradient><radialGradient id="r" cx=".3" fx=".1" '
        'href="#g"/><clipPath id="c"><circle cx="20" cy="20" r="14"/></clipPath><mask id="m"><rect width="40" height="40" fill="#999"/></mask><marker id="k" markerWidth="4" markerHeight="4" orient="auto">'
        '<path d="M0 0L4 2L0 4z"/></marker><symbol id="s" viewBox="0 0 4 4"><rect width="3" height="3"/></symbol></defs><style>.a{stroke:#123;stroke-width:2;opacity:.5}</style><g clip-path="url(#c)">'
        '<rect width="50" height="40" fill="url(#p)" transform="rotate(3) scale(1.2)"/></g><use href="#s" x="9" y="4" width="20" height="9"/><path class="a" marker-end="url(#k)" fill="url(#g)" '
        'd="M1 1C2 2 30 3 40 4S50 50 6 6Q1 20 30 40T50 6A10 12 30 0 1 7 8Z" stroke-dasharray="3 2 1"/><ellipse cx="60" cy="30" rx="20" ry="9" fill="url(#r)" mask="url(#m)"/><text x="4 9" y="40" '
        'text-anchor="middle" font-size="9">ab<tspan dy="3" fill="red">c</tspan></text><polyline points="1,2 3,4 9,9" fill="none" stroke="red"/></svg>')
    out.append(folder / "a.svg")
    return [str(p) for p in out]


def limits() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (MOST, MOST))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", default="build/type_probe")
    parser.add_argument("--fonts", nargs="*", default=[])
    parser.add_argument("--cases", type=int, default=20000)
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--slow", type=float, default=2, help="seconds a case may take")
    a = parser.parse_args()
    bad, slow, effect = [], (0, 0), 0

    with tempfile.TemporaryDirectory() as name:
        files = seeds(pathlib.Path(name), a.fonts)

        def run(first: int, count: int) -> tuple[str, str]:
            try:
                done = subprocess.run([a.probe, "fuzz", str(first), str(count), *files], capture_output=True, timeout=max(a.slow * 2, count * 0.1), preexec_fn=limits)
            except subprocess.TimeoutExpired:
                return "hangs", ""
            return ("" if done.returncode == 0 else f"exit {done.returncode}: {done.stderr.decode(errors='replace')[:160]!r}"), done.stdout.decode()

        def part(first: int, count: int) -> list:
            wrong, said = run(first, count)
            if not wrong:
                return [(first, wrong, said)]
            if count == 1:
                return [(first, wrong, "")]
            half = count // 2
            return part(first, half) + part(first + half, count - half)

        step = 250
        with ThreadPoolExecutor(a.jobs) as pool:
            for answers in pool.map(lambda n: part(n, min(step, a.first + a.cases - n)), range(a.first, a.first + a.cases, step)):
                for first, wrong, said in answers:
                    if wrong:
                        bad.append(f"{first}: {wrong}")
                        continue
                    _, good, took, which, _ = map(int, said.split())
                    effect += good
                    slow = max(slow, (took, which))
        if bad:
            keep = ROOT / "build/type-fuzz"
            keep.mkdir(parents=True, exist_ok=True)
            for f in files:
                (keep / pathlib.Path(f).name).write_bytes(pathlib.Path(f).read_bytes())
    for line in bad[:15]:
        print(line)
    print(f"{a.cases} cases from {len(files)} files, {len(bad)} failures; {effect} fonts and pictures were used all the same; the slowest took {slow[0] / 1000:.0f} ms (case {slow[1]})")
    sys.exit(1 if bad or slow[0] > a.slow * 1e6 else 0)


if __name__ == "__main__":
    main()
