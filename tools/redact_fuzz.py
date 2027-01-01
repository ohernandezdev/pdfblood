#!/usr/bin/env python3
"""Damaged files for `redact`: no crash, no hang, and a file that is written is whole and does not say what was removed.

    python3 -I tools/redact_fuzz.py [--binary ./pdfblood] [--cases 1500] [--seed 1] [--jobs 4] [--qpdf PATH] [--keep DIR] [FILE...]
    python3 -I tools/redact_fuzz.py --far [--cases 1500] [...]
    python3 -I tools/redact_fuzz.py --nested [--cases 1500] [...]
    python3 -I tools/redact_fuzz.py --rows [--cases 1500] [...]

With --far the files are whole, but letters, boxes, pictures, patterns, fields, matrices and pages have places and sizes that are
immensely large, or next to nothing: every sum and every walk over them has to end. `pii` reads each of them too.
With --nested a name stands in a pattern within others and in forms, each with a matrix of its own, and areas lie on the page. Where a tile
with the name is seen is worked out here, by trying the tiles one by one; where an area covers it, the name may not be in the new file. And every word that
is seen and has no tile under the area has to stay, or a note has to say that something went.
With --rows it makes registers, invoices, statements and price lists, with rows that end and begin with numbers, and takes persons and numbers
out of them: a number that belongs to nobody may not go without a word, the number of a row least of all.
Else every FILE is a seed; without any, the documents of redact_test.py are taken. A case changes a seed in one to six ways and
removes a name and a number, a box or all personal data from it. What is written is read with the strict reader of
pdf_reader.py, by pdfblood, and by qpdf when it is there."""

import argparse
import collections
import concurrent.futures
import os
import pathlib
import random
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import redact_test as made  # noqa: E402
from images_forms_fuzz import damage  # noqa: E402
from pdf_reader import Pdf  # noqa: E402
from processes import BIN  # noqa: E402

LIMIT = 20
WAYS = [["--text", made.A[0], "--text", made.A[1]]] * 5 + [["--area", "1:60,60,400,400"], ["--profile", "all", "--sure", "low", "--mark", "label"], ["--text", made.A[0], "--keep-places"]]

FAR = [2.0**k for k in (17, 20, 31, 32, 48, 52, 53, 59, 63, 64)] + [1e5, 999999.0, 1e6, 1e7, 1e9, 1e10, 1e12, 1e15, 1e16, 9e17, 1e18, 1e38]
NEAR = [1e-3, 1e-5, 1e-7, 1e-9, 1e-15, 1e-30]
FAR_WAYS = [["--text", made.A[0], "--text", made.A[1]]] * 4 + [["--text", "the"]] * 2 + [
    ["--text", made.A[0], "--text", made.A[1], "--under-boxes"], ["--text", made.A[0], "--text", made.A[1], "--keep-places"], ["--under-boxes"],
    ["--profile", "all", "--sure", "low"], ["--profile", "all", "--sure", "low", "--under-boxes", "--mark", "label"]]
# the page and far beyond it, and from its middle on
WHOLE_AREAS = [["--area", "1:0,0,99999,99999"], ["--area", "1:-999999,-9999,9999,999999"]]
FAR_AREAS = WHOLE_AREAS + [["--area", "1:0,300,9999,9999"], ["--area", "1:0,300,99999,99999"], ["--area", "1:-999999,300,999999,999999"], ["--area", "1:0,300,612,99999"]]


def far_file(rng, path, area=False, turned=True):
    """A whole file with things at places where nothing can be; about one number in `rare` is such a one. With `area` the name stands only in a
    pattern on the page, where the areas of FAR_AREAS cover it, and with `turned` the page can be a turned one."""
    rare = rng.choice([4, 10, 30])

    def n(low, high):
        v = rng.uniform(low, high)
        if rng.randrange(rare) == 0:
            v = rng.choice([1, -1]) * (rng.choice(FAR) * rng.choice([1, 1, rng.uniform(0.3, 3)]) if rng.random() < 0.8 else rng.choice(NEAR))
        return f"{v:.9f}".rstrip("0").rstrip(".") if abs(v) < 1e6 else f"{v:.0f}"

    def box(x=(0, 560), y=(0, 740), w=(1, 300), h=(1, 60)):
        return f"{n(*x)} {n(*y)} {n(*w)} {n(*h)}"

    def matrix():
        kind = rng.randrange(4)
        if kind == 0:
            return f"1 0 0 1 {n(0, 560)} {n(0, 740)}"
        if kind == 1:
            return f"{n(0.5, 2)} 0 0 {n(0.5, 2)} {n(0, 300)} {n(0, 500)}"
        return " ".join([n(-2, 2), n(-2, 2), n(-2, 2), n(-2, 2), n(0, 560), n(0, 740)])

    def words():
        if area:
            return rng.choice(["the", "the  end  of  it", "No.  441", ". . . . . . 12", "Name:", "Date of birth: 03/04/1962"])
        return rng.choice([made.A[0], made.A[1], made.A[0], "Patient " + made.A[0] + " of the clinic", "the", "the  end  of  it", "No.  441  Roe,  Jane  9", made.A[0][:5], made.A[0][5:], ". . . . . . 12", "Name:", "Date of birth: 03/04/1962"])

    def text():
        out = f"BT /H {n(6, 14)} Tf {rng.choice(['', '', '3 Tr ', f'{n(50, 150)} Tz ', f'{n(-1, 3)} Tc ', f'{n(-1, 3)} Tw ', f'{n(-4, 4)} Ts ', f'{n(8, 20)} TL '])}{matrix()} Tm "
        for _ in range(rng.randrange(1, 4)):
            t = words()
            cut = rng.randrange(len(t) + 1)
            out += rng.choice([f"({t}) Tj ", f"[({t[:cut]}) {n(-300, 300)} ({t[cut:]})] TJ ", f"({t}) Tj {n(-40, 40)} {n(-20, 20)} Td ", f"{n(-3, 3)} {n(-3, 3)} Td ({t}) Tj ", f"T* ({t}) ' "])
        return out + "ET "

    def copies():
        # the same word again and again, nearly in its place
        x, y, size, t = n(20, 400), n(20, 700), n(6, 14), words()
        return "".join(f"BT /H {size} Tf 1 0 0 1 {x} {y} Tm ({t}) Tj {rng.uniform(-1, 1):.3f} {rng.uniform(-1, 1):.3f} Td ({t}) Tj ET " for _ in range(rng.randrange(1, 4)))

    def drawing():
        ink = rng.choice(["0 g ", "1 g ", "0.5 g 0 G ", f"{n(0, 4)} w "])
        shape = rng.choice([f"{box()} re ", f"{n(0, 560)} {n(0, 740)} m {n(0, 560)} {n(0, 740)} l {n(0, 560)} {n(0, 740)} l h ", f"{n(0, 560)} {n(0, 740)} m " + " ".join(n(0, 560) for _ in range(6)) + " c "])
        return ink + shape * rng.choice([1, 1, 2]) + rng.choice(["f ", "S ", "B ", "f* ", "W n ", "W* n "])

    def scan():
        # a picture with a text over it that is not seen
        return f"q {n(300, 612)} 0 0 {n(300, 792)} {n(0, 10)} {n(0, 10)} cm /I Do Q BT 3 Tr /H {n(8, 20)} Tf {n(80, 120)} Tz 1 0 0 1 {n(20, 300)} {n(20, 700)} Tm ({words()}) Tj ET "

    def large():
        # letters that are immensely high, wide or slanted and whose middle lies on a scan
        k = rng.choice([1e3, 1e5, 1e7, 1e9, 1e12])
        a, b, d = rng.choice([(1, 0, k), (k, 0, 1), (k, k / 3, 1), (k, 0, k)])
        return f"q 612 0 0 792 0 0 cm /I Do Q BT 3 Tr /H 10 Tf {a:.0f} {b:.0f} 0 {d:.0f} {300 - 2.5 * a:.3f} {396 - 2.5 * b - 2.93 * d:.3f} Tm ({rng.choice(['of', 'J', 'the'] if area else [made.A[0], 'J', 'the'])}) Tj ET "

    def other():
        return rng.choice([f"{matrix()} cm /F Do ", f"{matrix()} cm /I Do ", f"/Pattern cs /P scn {box()} re f ", f"{box()} re W n /S sh ", f"{matrix()} cm {text()}", f"{matrix()} cm {matrix()} cm {drawing()}", steep() + text(), steep() + copies(), steep() + drawing()])

    def steep():
        # a number of a file is cut to what the reader takes: only one matrix after the other leads on to places without end
        return f"{rng.choice(['1000000000000000000', '-1000000000000000000', '0.000000001'])} 0 0 {rng.choice(['1000000000000000000', '1', '0.000000001'])} {n(0, 500)} {n(0, 500)} cm " * rng.choice([1, 2, 8, 17, 18, 36])

    def content(k):
        return "".join("q " + rng.choice([text, text, copies, drawing, drawing, scan, large, other, other])() + "Q " for _ in range(k))

    def patterned():
        # the same pattern for what is filled, stroked or written with it
        way = rng.choice(["/Pattern cs /N scn 0 0 612 792 re f ", "/Pattern CS /N SCN 900 w 0 396 m 612 396 l S ", "/Pattern cs /N scn BT /H 2400 Tf -60 -400 Td (I) Tj ET ", "/Pattern CS /N SCN 300 w BT 1 Tr /H 900 Tf 60 60 Td (M) Tj ET ", "/Pattern cs /N scn BT /H 90 Tf 20 700 Td (Word) Tj ET ", "/Pattern CS /N SCN 9 w BT 1 Tr /H 90 Tf 20 700 Td (Word) Tj ET "])
        return f"q {way}Q "

    m = made.Maker()
    sides = f"[{n(0, 1)} {n(0, 1)} {n(500, 700)} {n(700, 900)}]" if not area and rng.random() < 0.2 else "[0 0 612 792]"
    kinds = ["/Subtype/Widget/FT/Tx/T(a)/V(%s)/DA(/H 10 Tf 0 g)/AP<</N{F}>>", "/Subtype/FreeText/Contents(%s)/DA(/H 10 Tf 0 g)/AP<</N{F}>>", "/Subtype/Square/Contents(%s)/IC[0 0 0]/AP<</N{F}>>", "/Subtype/Link/A<</S/URI/URI(http://e.org/%s)>>", "/Subtype/Redact/Contents(%s)", "/Subtype/Highlight/Contents(%s)/QuadPoints[Q]"]
    notes = []
    for k in range(rng.choice([0, 0, 1, 3])):
        x0, y0, w, h = box().split()
        body = (rng.choice(kinds) % words()).replace("[Q]", "[" + " ".join(n(0, 600) for _ in range(8)) + "]")
        m.add(f"N{k}", f"<</Type/Annot/Rect[{x0} {y0} {n(100, 500)} {n(100, 700)}]/F 4{body}>>")
        notes.append(f"{{N{k}}}")
    fields = " ".join(notes)
    m.add("root", f"<</Type/Catalog/Pages{{pages}}/AcroForm<</Fields[{fields}]/DR<</Font<</H{{H}}>>>>/DA(/H 10 Tf 0 g)>>>>")
    m.add("pages", "<</Type/Pages/Kids[{page}]/Count 1>>")
    res = "<</Font<</H{H}>>/XObject<</I{I}>>>>"
    extra = f"/CropBox[{n(0, 50)} {n(0, 50)} {n(300, 612)} {n(300, 792)}]" if not area and rng.random() < 0.15 else ""
    m.add("page", f"<</Type/Page/Parent{{pages}}/MediaBox{sides}{extra}/Rotate {rng.choice([0, 0, 0, 90, 180, 270]) if turned else 0}/Annots[{fields}]/Contents{{C}}/Resources<</Font<</H{{H}}>>/XObject<</I{{I}}/F{{F}}>>/Pattern<</P{{P}}/N{{N}}>>/Shading<</S{{S}}>>>>>>")
    m.add("H", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
    ink = bytes(0 if 8 <= y < 24 and (x // 3) % 2 else 255 for y in range(64) for x in range(64))
    m.add("I", "<</Type/XObject/Subtype/Image/Width 64/Height 64/ColorSpace/DeviceGray/BitsPerComponent 8>>", ink)
    m.add("F", f"<</Type/XObject/Subtype/Form/BBox[{n(0, 5)} {n(0, 5)} {n(50, 600)} {n(10, 700)}]/Matrix[{matrix() if rng.random() < 0.3 else '1 0 0 1 0 0'}]/Resources{res}>>", content(2).replace("/F Do", "/I Do").replace("/P scn", "").replace("/Pattern cs", "").replace("/S sh", "n").encode("latin1"))
    m.add("P", f"<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[{n(0, 5)} {n(0, 5)} {n(50, 600)} {n(10, 700)}]/XStep {n(50, 600)}/YStep {n(50, 700)}/Matrix[{matrix()}]/Resources{res}>>", f"{text()}".encode("latin1"))
    wide, high = rng.choice([612, 612, 400, 306]), rng.choice([792, 792, 500, 396])
    m.add("N", f"<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 {wide} {high}]/XStep {wide}/YStep {high}/Resources{res}>>", f"BT /H 12 Tf {rng.uniform(10, 200):.2f} {rng.uniform(10, 380):.2f} Td ({made.A[0]}) Tj ET".encode("latin1"))
    m.add("S", f"<</ShadingType 2/ColorSpace/DeviceGray/Coords[{n(0, 100)} {n(0, 100)} {n(100, 600)} {n(100, 700)}]/Function<</FunctionType 2/Domain[0 1]/C0[0]/C1[1]/N 1>>>>")
    plain = f"BT /H 12 Tf 72 720 Td (Patient {made.A[0]} was seen by the clinic, {made.A[1]}.) Tj ET " if rng.random() < 0.7 else ""
    m.add("C", "<<>>", (patterned() + content(rng.choice([0, 1, 2, 4])) if area else plain + content(rng.choice([1, 2, 4, 8]))).encode("latin1"))
    m.write(path)


def then(m, n):
    """The matrix that does `m` and then `n`."""
    return (m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3], m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3], m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5])


def at(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def back(m, x, y):
    d = m[0] * m[3] - m[1] * m[2]
    x, y = x - m[4], y - m[5]
    return (m[3] * x - m[2] * y) / d, (m[0] * y - m[1] * x) / d


def nested_file(rng, path):
    """A page with patterns within patterns, one to four deep and some of them in forms, the innermost with a name. Gives back for the
    name and for the other words where the middle of each letter is seen, from the top of the page, tile by tile, where a tile has it, painted or not, and
    the middles of the lines that are stroked with the patterns around it: an area over that takes the line, however wide it is."""
    def matrix(far):
        a, b, c, d = rng.choice([(1, 0, 0, 1)] * 6 + [(0.5, 0, 0, 0.5), (1.5, 0, 0, 1.5), (1, 0, 0, -1), (0, 1, -1, 0), (-1, 0, 0, -1), (0.96, 0.28, -0.28, 0.96)])
        return a, b, c, d, rng.randint(-far, far), rng.randint(-far, far)

    put = lambda m: " ".join(f"{v:g}" for v in m)  # noqa: E731
    m = made.Maker()
    m.add("root", "<</Type/Catalog/Pages{pages}>>").add("pages", "<</Type/Pages/Kids[{page}]/Count 1>>")
    m.add("H", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
    depth = rng.choice([1, 2, 2, 2, 3, 3, 4])
    still = (1, 0, 0, 1, 0, 0)
    levels = []  # from the page inwards: where the pattern counts from, the box that is painted with it, its cell and steps
    place, holds = still, (0, 0, 612, 792)
    for k in range(depth):
        x, y = rng.choice([0, 0, rng.randint(-60, 60)]), rng.choice([0, 0, rng.randint(-60, 60)])
        w, h = rng.choice([612, 612, 400, 306, 900]), rng.choice([792, 792, 500, 396, 1200])
        # what is painted lies in the cell around it, all of it or a part
        if rng.random() < 0.5:
            paint = holds
        else:
            x0, y0 = rng.randint(holds[0], (holds[0] + holds[2]) // 2), rng.randint(holds[1], (holds[1] + holds[3]) // 2)
            paint = (x0, y0, rng.randint(x0 + 100, max(x0 + 101, holds[2])), rng.randint(y0 + 100, max(y0 + 101, holds[3])))
        inform = still
        if rng.random() < 0.4:
            inform = matrix(300)
        own = matrix(rng.choice([0, 300, 900, 2500]))
        levels.append({"own": own, "form": inform, "paint": paint, "cell": (x, y, x + w, y + h), "step": (w + rng.choice([0, 0, 40]), h + rng.choice([0, 0, 40])), "stroke": rng.random() < 0.4})
        holds = (x, y, x + w, y + h)
    x, y = rng.randint(holds[0], holds[2] - 70), rng.randint(holds[1], holds[3] - 20)
    inner = f"BT /H 12 Tf {x} {y} Td ({made.A[0]}) Tj ET "
    # each word with its letters in the pattern that has it, and how many patterns are around it
    words = {made.A[0]: ([(x + d, y + 4) for d in (3, 10, 17, 23, 32, 40, 46)], depth)}
    for word in ("Vexmoor", "Quillon"):
        x, y = rng.randint(holds[0], holds[2] - 70), rng.randint(holds[1], holds[3] - 20)
        inner += f"BT /H 12 Tf {x} {y} Td ({word}) Tj ET "
        words[word] = ([(x + 3 + 7 * n, y + 4) for n in range(6)], depth)
    for k in range(depth - 1, -1, -1):
        v = levels[k]
        c, s = v["cell"], v["step"]
        res = "<</Font<</H{H}>>" + (f"/Pattern<</P{{P{k + 1}}}>>/XObject<</F{{F{k + 1}}}>>" if k + 1 < depth else "") + ">>"
        m.add(f"P{k}", f"<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[{c[0]} {c[1]} {c[2]} {c[3]}]/XStep {s[0]}/YStep {s[1]}/Matrix[{put(v['own'])}]/Resources{res}>>", inner.encode())
        # the box is painted as it lies in the content around it, whatever matrix the form between them has
        x0, y0, x1, y1 = v["paint"]
        corners = [back(v["form"], *p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        if v["stroke"]:
            (ax, ay), (bx, by) = back(v["form"], x0, (y0 + y1) / 2), back(v["form"], x1, (y0 + y1) / 2)
            size = (abs(v["form"][0] * v["form"][3] - v["form"][1] * v["form"][2])) ** 0.5
            draw = f"/Pattern CS /P SCN {(y1 - y0) / size:.6f} w {ax:.6f} {ay:.6f} m {bx:.6f} {by:.6f} l S "
        else:
            draw = "/Pattern cs /P scn " + " ".join(f"{px:.6f} {py:.6f} {'m' if n == 0 else 'l'}" for n, (px, py) in enumerate(corners)) + " h f "
        if v["form"] != still:
            m.add(f"F{k}", f"<</Type/XObject/Subtype/Form/BBox[-9999 -9999 9999 9999]/Matrix[{put(v['form'])}]/Resources<</Pattern<</P{{P{k}}}>>>>>>", draw.encode())
            draw = "q /F Do Q "
        else:
            m.add(f"F{k}", "<</Type/XObject/Subtype/Form/BBox[0 0 1 1]/Resources<<>>>>", b"")
        inner = f"{draw}{rng.choice(['0 g ', '0 g ', '0 g ', ''])}BT /H 9 Tf {(v['paint'][0] + 20)} {(v['paint'][1] + 20)} Td ({BESIDE[k]}) Tj ET "
        words[BESIDE[k]] = ([(v["paint"][0] + 22 + 5 * n, v["paint"][1] + 23) for n in range(6)], k)
    m.add("C", "<<>>", inner.encode())
    m.add("page", "<</Type/Page/Parent{pages}/MediaBox[0 0 612 792]/Contents{C}/Resources<</Font<</H{H}>>/Pattern<</P{P0}>>/XObject<</F{F0}>>>>>>")
    m.write(path)
    lines = [tiled(levels, [((v["paint"][0] + v["paint"][2]) / 2, (v["paint"][1] + v["paint"][3]) / 2)], k, 0, 2500) if v["stroke"] else [] for k, v in enumerate(levels)]
    # a letter at an edge is seen in part, and its middle can lie where nobody sees it: of the other words only those count that are seen whole
    return {word: (tiled(levels, letters, deep, 1) if word == made.A[0] else tiled(levels, letters, deep, 9, 0, len(letters)), tiled(levels, letters, deep, 0, 20), sum(lines[:deep], [])) for word, (letters, deep) in words.items()}


BESIDE = ["outside", "further", "within", "deepest"]


def tiled(levels, spots, deep, inside=0, beyond=0, whole=0):
    """Where the page, or what lies so far around it, has some points of the pattern that is so deep, in any tile, from the letters
    outwards; with `inside` only where that pattern is painted, and so many points from the edges of that; with `whole` only the tiles that show so many of the points."""
    for k in range(deep - 1, -1, -1):
        v = levels[k]
        # a pattern in a form counts from where that form is drawn
        m1 = then(v["own"], v["form"])
        x0, y0, x1, y1 = levels[k - 1]["cell"] if k else (-beyond, -beyond, 612 + beyond, 792 + beyond)
        if inside:
            x0, y0, x1, y1 = max(x0, v["paint"][0]) + inside, max(y0, v["paint"][1]) + inside, min(x1, v["paint"][2]) - inside, min(y1, v["paint"][3]) - inside
        # of a letter at the edge of a cell a part is seen though its middle is not
        slack = 0 if inside else 9
        x0, y0, x1, y1 = x0 - slack, y0 - slack, x1 + slack, y1 + slack
        corners = [back(m1, *p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        found = []
        for px, py, *tiles in spots:
            if not (v["cell"][0] - slack <= px <= v["cell"][2] + slack and v["cell"][1] - slack <= py <= v["cell"][3] + slack):
                continue
            (w, h) = v["step"]
            for i in range(int((min(c[0] for c in corners) - px) // w), int((max(c[0] for c in corners) - px) // w) + 2):
                for j in range(int((min(c[1] for c in corners) - py) // h), int((max(c[1] for c in corners) - py) // h) + 2):
                    q = at(m1, px + i * w, py + j * h)
                    if x0 <= q[0] <= x1 and y0 <= q[1] <= y1:
                        found.append((*q, *tiles, i, j))
        spots = found
    spots = [(px, 792 - py, *tiles) for px, py, *tiles in spots if -beyond <= px <= 612 + beyond and -beyond <= py <= 792 + beyond]
    if whole:
        spots = [s for s in spots if sum(o[2:] == s[2:] for o in spots) == whole]
    return [s[:2] for s in spots]


def nested_way(rng, words):
    """An area, whether it covers a letter of the name, and the words that are seen and have no letter under it or beside it."""
    seen = words[made.A[0]][0]
    kind = rng.randrange(4)
    if kind == 0 and seen:
        x, y = rng.choice(seen)
        box = [round(x) - rng.randint(5, 90), round(y) - rng.randint(5, 60), round(x) + rng.randint(5, 90), round(y) + rng.randint(5, 60)]
    elif kind == 1:
        box = [rng.choice([0, -9999, -99999]), rng.randint(0, 700), rng.choice([612, 9999, 99999]), rng.choice([792, 9999, 99999])]
    else:
        x, y = rng.randint(0, 500), rng.randint(0, 700)
        box = [x, y, x + rng.randint(20, 600), y + rng.randint(20, 400)]
    return ["--area", "1:" + ",".join(map(str, box))], any(box[0] + 2 < x < box[2] - 2 and box[1] + 2 < y < box[3] - 2 for x, y in seen), [
        word.lower().encode() for word, (shown, laid, lines) in words.items() if word != made.A[0] and shown and not any(box[0] - 9 < x < box[2] + 9 and box[1] - 9 < y < box[3] + 9 for x, y in laid + lines)]


FIRST = "Ada Bruno Carla Dario Elsa Fabio Greta Hugo Irene Jonas Klara Lorenz Marta Nils Olga Pavel Rita Sven Tilda Ugo Vera Wanda Yves Zita".split()
LAST = "Abbot Brackwater Calloway Dunmore Elsworth Fenwick Garlock Hathersage Inglewood Jarrow Kettering Lindqvar Merriden Northcote Ollerton Pemberley Quillon Ravensworth Seldrake Thornbury Underhill Vexmoor Winslade Yarborough".split()


def wide_of(text, size):
    """How wide Helvetica sets some words, near enough for a blank between them."""
    return sum({" ": 278, "/": 278, "i": 222, "l": 222, "j": 222, "t": 278, "f": 278, "r": 333, "m": 833, "w": 722, "s": 500, "c": 500, "k": 500, "v": 500, "y": 500, "z": 500}.get(c, 667 if c.isupper() else 556) for c in text) * size / 1000


def rows_file(rng, path):
    """Pages with a table of persons or things. Gives back what is to go, as texts, and the words that are nobody's: the numbers of rows, counts, amounts and measures."""
    kind = rng.choice(["register", "register", "invoice", "statement", "prices", "measures", "lines"])
    nobody, lines, rules = [], [], []
    size, step = rng.choice([8, 9, 10]), rng.choice([11, 12.5, 14, 18])
    people = []
    for k in range(rng.randint(20, 99)):
        born = f"{rng.randint(1, 12)}/{rng.randint(1, 28)}/{rng.randint(1930, 2008)}"
        people.append((f"{rng.choice(FIRST)} {rng.choice(LAST)}", born, str(rng.randint(10**6, 10**8 - 1))))
    year = rng.choice([19, 20, 24])
    first = rng.choice([1, 1, rng.randint(2, 90)])
    day = lambda: f"{rng.randint(1, 12)}/{rng.randint(1, 28)}/{year}"  # noqa: E731
    money = lambda: f"{rng.randint(1, 4000)}.{rng.randint(0, 99):02}"  # noqa: E731
    table = []
    for k, (name, born, number) in enumerate(people):
        n = str(first + k)
        count = str(rng.randint(1, 99))
        if kind == "register":
            row = [(n, 1), (name, 0), (born, 0), (number, 0), (day(), 0)]
        elif kind == "invoice":
            row = [(n, 1), (rng.choice(["Bandage", "Syringe", "Gauze", "Gloves"]), 0), (count, 1), (money(), 1), (day(), 0)]
        elif kind == "statement":
            row = [(day(), 0), (rng.choice(["Transfer", "Card", "Cash", "Fee"]), 0), (number if rng.random() < 0.3 else "", 0), (money(), 1), (count, 1)]
        elif kind == "prices":
            row = [(n, 1), (str(rng.randint(100, 9999)), 1), (money(), 1), (str(rng.randint(1000, 9999)), 1)]
        elif kind == "lines":
            # no columns: words with blanks between, and the number of the line before them
            row = [(n, 1), (rng.choice([f"{name} came on", f"{name} was seen and went home on", "came on", f"Visit of {name} on"]), 0), (day(), 0)]
        else:
            row = [(name, 0), (str(rng.randint(40, 180)), 1), (str(rng.randint(35, 41)), 1), (count, 1), (day(), 0)]
        if rng.random() < 0.2 and kind not in ("prices", "lines"):
            row = row[::-1]
        table.append(row)
    if kind in ("register", "lines") and rng.random() < 0.7:
        # the day at the end of one row and the number of the next make the birth day of somebody: `3/6/19` and `63`
        for k in range(1, len(table)):
            for j in range(len(people)):
                if people[j][1][-4:] == f"19{first + k}" and rng.random() < 0.5:
                    born = people[j][1]
                    at = [i for i, (text, _) in enumerate(table[k - 1]) if re.fullmatch(r"\d+/\d+/\d\d", text)][0]
                    table[k - 1][at] = (born[:-2], 0)
                    break
    gap = rng.choice([14, 20, 30])
    wide = [max(len(row[c][0]) for row in table if c < len(row)) * 0.56 * size + gap for c in range(max(map(len, table)))]
    if kind == "measures" and rng.random() < 0.7:
        # and so do a day and the count beside it in the same row
        for row in table:
            at, count = [next(i for i, (text, _) in enumerate(row) if re.fullmatch(p, text)) for p in (r"\d+/\d+/\d\d", r"[1-9]\d?")] if any(re.fullmatch(r"[1-9]\d?", text) for text, _ in row) else (0, 0)
            born = [b for _, b, _ in people if b[-4:] == f"19{row[count][0]}"]
            if count and born and abs(at - count) == 1:
                row[at] = (born[0][:-2], 0)
    lined = rng.random() < 0.4
    pages, y = [[]], 700
    drawn = [""]
    for row in table:
        if y < 90:
            pages.append([])
            drawn.append("")
            y = 700
        x = 40
        for (text, own), w in zip(row, wide):
            if kind == "lines":
                w = wide_of(text, size) + 0.278 * size
            if text:
                pages[-1].append((x, y, text))
            if own:
                nobody.append(text)
            x += w
        if lined:
            drawn[-1] += f"0.5 w 36 {y - 3.5} m {x} {y - 3.5} l S "
        y -= step
    if rng.random() < 0.5:
        # a report goes on for many pages, each with the day and its number at the foot or at the head, over each other
        here, y = rng.choice([(280, 62), (500, 62), (40, 62), (480, 776)])
        head = [rng.choice(["Ward sheet", "Report", "Printed on"])] * rng.randint(0, 1)
        tail = [rng.choice(["Ward sheet", "of the clinic"])] * rng.randint(0, 1)
        when = day()
        late = [b for _, b, _ in people if b[-4:-2] == "19" and int(b[-2:]) >= 30]
        if late and rng.random() < 0.7:
            when = rng.choice(late)[:-2]
        while len(pages) < rng.choice([40, 80, 99]):
            pages.append([(40, 700, "Nothing of note.")])
            drawn.append("")
        for k, page in enumerate(pages):
            for n, text in enumerate([*head, when, str(k + 1), *tail]):
                page.append((here, y - n * 1.2 * size, text))
            nobody.append(str(k + 1))
    # who is looked for, whole, at the head of the first page
    some = rng.sample(people, min(len(people), rng.choice([1, 5, 20, 99])))
    pages[0][:0] = [(40, 770, f"Patient name: {people[0][0]}"), (40, 755, f"Date of birth: {people[0][1]}"), (300, 755, f"Account number: {people[0][2]}")]
    m = made.Maker()
    m.add("root", "<</Type/Catalog/Pages{pages}>>").add("pages", f"<</Type/Pages/Count {len(pages)}/Kids[{''.join('{q%d}' % k for k in range(len(pages)))}]>>")
    m.add("H", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
    for k, page in enumerate(pages):
        m.add(f"q{k}", f"<</Type/Page/Parent{{pages}}/MediaBox[0 0 612 792]/Contents{{t{k}}}/Resources<</Font<</H{{H}}>>>>>>")
        m.add(f"t{k}", "<<>>", (drawn[k] + "".join(f"BT /H {size} Tf 1 0 0 1 {x} {y} Tm ({text}) Tj ET " for x, y, text in page)).encode("latin1"))
    m.write(path)
    given = [v for name, born, number in some for v in (name, born, number)]
    way = rng.choice([["--profile", "hipaa"], ["--profile", "all"], ["--profile", "hipaa", "--strict"], ["--text-file", path.parent / "list.txt"]])
    if kind == "prices" and "--strict" in way:
        # a row of bare numbers can be anybody's, and --strict takes such
        way = way[:2]
    (path.parent / "list.txt").write_text("\n".join(given))
    return way, nobody


def one(job):
    binary, qpdf, seed_path, number, keep = job
    rng = random.Random(number)
    far, nested, rows = seed_path == "far", seed_path == "nested", seed_path == "rows"
    folder = pathlib.Path(tempfile.mkdtemp(prefix="pdfblood-fuzz-"))
    trouble, status = None, None
    way = rng.choice(FAR_WAYS + FAR_AREAS if far else WAYS)
    area = far and way[0] == "--area"
    try:
        if far:
            far_file(rng, folder / "in.pdf", area, not area or way in WHOLE_AREAS)
            r = subprocess.run([binary, "pii", folder / "in.pdf", "--sure", "low", "--max-memory", "400M"], capture_output=True, timeout=LIMIT)
            if r.returncode not in (0, 1, 3, 4, 5, 6):
                trouble = f"pii: status {r.returncode}: {r.stderr[-200:]}"
        elif nested:
            for _ in range(8):
                # with most matrices the name is seen nowhere
                words = nested_file(rng, folder / "in.pdf")
                if words[made.A[0]][0]:
                    break
            way, covered, stay = nested_way(rng, words)
        elif rows:
            way, nobody = rows_file(rng, folder / "in.pdf")
        else:
            (folder / "in.pdf").write_bytes(damage(pathlib.Path(seed_path).read_bytes(), rng))
        out = folder / "out.pdf"
        r = subprocess.run([binary, "redact", folder / "in.pdf", *way, "-o", out, "--max-memory", "400M"], capture_output=True, timeout=LIMIT)
        status = r.returncode
        said = (r.stdout + r.stderr).lower()
        if status not in (0, 2, 3, 4, 5, 6):
            trouble = f"status {status}: {r.stderr[-200:]}"
        elif status in (0, 6) and not out.exists():
            trouble = "no output and no error"
        elif status not in (0, 6) and out.exists():
            trouble = "an output in spite of an error"
        elif any(w.lower().encode() in said for w in made.A):
            trouble = "a message says the value"
        elif out.exists():
            new = out.read_bytes()
            pdf = Pdf(new)
            parts = [new]
            for _, value in made.objects(pdf):
                parts.append(repr(value).encode("latin1", "replace"))
                if hasattr(value, "data"):
                    parts.append(value.data())
            whole = b"\n".join(parts).lower()
            # of a far file what is held back may stay, when it is told
            if ("--text" in way and made.A[1] in way or area) and not (far and status == 6) and any(re.search(rb"(?<![a-z0-9])" + re.escape(w.lower().encode()) + rb"(?![a-z0-9])", whole) for w in made.A):
                trouble = "the value is still there"
            if rows:
                words = lambda f: collections.Counter(re.findall(r"\d+(?:[./]\d+)*", subprocess.run([binary, "text", f], capture_output=True, timeout=LIMIT).stdout.decode()))  # noqa: E731
                lost = collections.Counter(nobody) & (words(folder / "in.pdf") - words(out))
                if lost:
                    trouble = f"numbers of nobody are gone, status {status}: {dict(list(lost.items())[:5])}"
            if nested and covered and status == 0 and made.A[0].lower().encode() in whole:
                trouble = "the name is still there, and an area covers it"
            if nested and status == 0 and b"went whole" not in r.stderr and any(w not in whole for w in stay):
                trouble = f"gone far from the area, and not told: {[w.decode() for w in stay if w not in whole]}"
            again = subprocess.run([binary, "text", out, "--max-memory", "400M"], capture_output=True, timeout=LIMIT)
            if again.returncode not in (0, 6):
                trouble = f"not read again: {again.stderr[-200:]}"
            if far and status == 0 and "--text" in way and made.A[1] in way and any(w.lower().encode() in again.stdout.lower() for w in made.A):
                trouble = "the value can still be read"
            if qpdf:
                q = subprocess.run([qpdf, "--check", out], capture_output=True, timeout=LIMIT)
                # a form whose fields lead to each other or to something else does so in the new file too
                own = [w for w in q.stderr.splitlines() if b"WARNING" in w and b"while traversing /AcroForm" not in w and b"not reachable from /AcroForm" not in w]
                if q.returncode not in (0, 3) or own:
                    trouble = f"qpdf: {q.stderr[-200:]}"
    except subprocess.TimeoutExpired:
        trouble = "takes too long"
    except Exception as e:
        trouble = f"not whole: {e!r}"
    if trouble and keep:
        shutil.copy(folder / "in.pdf", pathlib.Path(keep) / f"{number}.pdf")
    shutil.rmtree(folder, ignore_errors=True)
    return number, seed_path, " ".join(map(str, way)), status, trouble


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--binary", default=str(BIN))
    p.add_argument("--cases", type=int, default=1500)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--qpdf", default=shutil.which("qpdf"))
    p.add_argument("--keep")
    p.add_argument("--far", action="store_true")
    p.add_argument("--nested", action="store_true")
    p.add_argument("--rows", action="store_true")
    p.add_argument("files", nargs="*")
    o = p.parse_args()
    if o.far:
        o.files = ["far"]
    elif o.nested:
        o.files = ["nested"]
    elif o.rows:
        o.files = ["rows"]
    elif not o.files:
        folder = made.MADE / "redact-fuzz"
        folder.mkdir(parents=True, exist_ok=True)
        made.WORK = folder
        for name, build in made.DOCUMENTS.items():
            build(*made.A).write(f"{name}.pdf")
            o.files.append(str(folder / f"{name}.pdf"))
    if o.keep:
        os.makedirs(o.keep, exist_ok=True)
    rng = random.Random(o.seed)
    jobs = [(o.binary, o.qpdf, rng.choice(o.files), o.seed * 1_000_000 + i, o.keep) for i in range(o.cases)]
    states, bad = collections.Counter(), 0
    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        for number, seed, way, status, trouble in pool.map(one, jobs):
            states[status] += 1
            if trouble:
                bad += 1
                if bad <= 20:
                    print(f"{number} {os.path.basename(seed)} {way}: {trouble}")
    print(f"redact on {o.cases} {'files with far places' if o.far else 'files with patterns in patterns' if o.nested else 'tables' if o.rows else 'damaged files'}: {bad} in trouble; by status {dict(sorted(states.items(), key=str))}")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
