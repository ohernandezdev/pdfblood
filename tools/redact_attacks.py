#!/usr/bin/env python3
"""The known ways to undo a redaction, each tried on what `redact` makes of a file with invented values.

    python3 -I tools/redact_attacks.py [--people 60] [--jobs 4] [--only WORD]

The first part has the places where text and pixels survive other tools: "The Illusion of Visual Erasure" (arXiv 2612.30426) and the
issues of the x-ray tool. The second has the hints: where the letters stand that stay ("Story Beyond the Eye", arXiv 2206.02285). A
line is made for each of many people, all of them are redacted, and those with the same bytes cannot be told apart. The bits that a
file tells are log2(people) less the mean of log2(people with the same file). 0 is what there has to be, but for the ways of which
`redact` itself says that they tell the width."""

import argparse
import concurrent.futures
import hashlib
import math
import pathlib
import random
import re
import shutil
import sys
import tempfile
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import redact_test as made  # noqa: E402
from processes import ROOT  # noqa: E402
from redact_test import helvetica, page_doc  # noqa: E402

NAME, NUMBER = made.A
FIRST = "Janet Marisol Theo Rosa Harold Anika Desmond Priya Cal Yolanda Bertrand Ximena Oswald Leticia Ruben Fiona Gus Ingrid Malik Noelle Percival Tobias Ursula Vikram Wilhelmina Zack Delphine Emmett Francesca Al".split()
LAST = "Vandermeer Brinkley Delgado Whitcombe Okonkwo Srinivasan Halloran Pemberton Quint Rasmussen Szymanski Thackeray Umansky Villareal Wojcik Yarborough Zimmerman Abernathy Castellanos Dunleavy Eriksson Fairbanks Gallardo Li Iverson Roe".split()
MONTHS = "January February March April May June July August September October November December".split()
problems = []


def note(name, good, why=""):
    print(f"{'ok  ' if good else 'LEAK'} {name}{': ' + str(why)[:300] if not good else ''}")
    if not good:
        problems.append(name)


def redact(m, name, *args, trailer="", after=b"", status=(0, 6)):
    m.write(f"{name}.pdf", trailer=trailer, after=after)
    r = made.run("redact", f"{name}.pdf", "-o", f"{name}.out.pdf", "--force", *args)
    if r.returncode not in status:
        note(name, False, (r.returncode, r.stderr[-200:]))
        return b""
    return made.bytes_of(f"{name}.out.pdf") if (made.WORK / f"{name}.out.pdf").exists() else b""


def gone(name, data, *texts):
    left = [t for t in texts for form in made.forms_of(t) if form in data]
    note(name, bool(data) and not left, left)


# ---- Text and pixels that others leave ----

def boxes_and_strokes():
    line = f"BT /H 12 Tf 72 700 Td (Client {NAME}, {NUMBER}) Tj ET\n"
    texts = ("--text", NAME, "--text", NUMBER)
    gone("text under a black box that somebody drew", redact(page_doc(line + "0 g 70 696 300 14 re f"), "box", *texts), NAME, NUMBER)
    gone("the same box as an area", redact(page_doc(line + "0 g 70 696 300 14 re f"), "boxarea", "--area", "1:70,80,372,98"), NAME, NUMBER)
    gone("text in white, and under a picture", redact(page_doc(f"1 g {line} q 300 0 0 20 70 640 cm /Im Do Q BT /H 12 Tf 72 645 Td ({NAME}) Tj ET q 300 0 0 20 70 640 cm /Im Do Q", resources="/XObject<</Im {im}>>").add("im", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\0"), "white", *texts), NAME, NUMBER)
    # pens of browsers and phones: strokes in an annotation, with a private copy of the drawing beside them
    ink = page_doc(line, more="/Annots[{ink}]")
    ink.add("ink", "<</Type/Annot/Subtype/Ink/Rect[70 694 372 712]/InkList[[70 700 372 700]]/BS<</W 14>>/C[0 0 0]/F 4/M(D:20261218101500+05'30')/NM(9f1c2d3e-0000-4000-8000-1234567890ab)/AP<</N {ap}>>>>")
    ink.add("ap", "<</Type/XObject/Subtype/Form/BBox[70 694 372 712]>>", b"14 w 70 700 m 372 700 l S")
    data = redact(ink, "ink", *texts)
    gone("text under the strokes of a pen (/Ink)", data, NAME, NUMBER)
    note("the time, zone and number of the stroke", b"20261218" not in data and b"9f1c2d3e" not in data)
    stamp = page_doc(line, more="/Annots[{stamp}]")
    stamp.add("stamp", f"<</Type/Annot/Subtype/Stamp/C[]/Rect[70 694 372 712]/F 4/AP<</N {{ap}}>>/AAPL:AKExtras<</PPK({NAME} drawn over)>>/Contents({NUMBER})>>")
    stamp.add("ap", "<</Type/XObject/Subtype/Form/BBox[70 694 372 712]/Resources<</Font<</H {helv}>>>>>>", f"0 g 70 694 302 18 re f BT /H 3 Tf 80 700 Td ({NAME}) Tj ET".encode())
    gone("text under a stamp without a colour, in its drawing and its private data (/Stamp, /AAPL)", redact(stamp, "stamp", *texts), NAME, NUMBER)
    layer = page_doc(f"/OC /L BDC {line} EMC BT /H 12 Tf 72 600 Td (seen) Tj ET", resources="/Properties<</L {l}>>", catalog="/OCProperties<</OCGs[{l}]/D<</OFF[{l}]>>>>").add("l", "<</Type/OCG/Name(x)>>")
    gone("text on a layer that is off", redact(layer, "layer", *texts), NAME, NUMBER)
    drawn = redact(page_doc("72 700 m 90 720 110 690 130 705 c 140 712 150 695 160 700 c S 300 100 m 320 100 l S"), "strokes", "--area", "1:70,70,170,110")
    note("a signature drawn with lines, under an area", b"110 690" not in drawn and b"300 100 m" in drawn, drawn[-300:])


def older_versions():
    """A later version that says nothing of the text, written behind the one that does."""
    page_doc(f"BT /H 12 Tf 72 700 Td (Then {NAME}) Tj ET").write("first.pdf")
    base = (made.WORK / "first.pdf").read_bytes()
    num = int(re.search(rb"/Contents\s+(\d+) 0 R", base)[1])
    start = int(re.findall(rb"startxref\n(\d+)", base)[-1])
    size = int(re.search(rb"/Size (\d+)", base)[1])
    new = b"%d 0 obj\n<</Length 40>>\nstream\nBT /H 12 Tf 72 700 Td (Now cleaned) Tj ET \nendstream\nendobj\n" % num
    data = base + new + b"xref\n%d 1\n%010d 00000 n \ntrailer\n<</Size %d/Root 1 0 R/Prev %d>>\nstartxref\n%d\n%%%%EOF\n" % (num, len(base), size, start, len(base) + len(new))
    (made.WORK / "versions.pdf").write_bytes(data)
    r = made.run("redact", "versions.pdf", "--text", NAME, "-o", "versions.out.pdf", "--force")
    gone("an older version of the file", made.bytes_of("versions.out.pdf") if r.returncode == 0 else b"", NAME)


def picture_page(entries, data, content="q 200 0 0 100 100 400 cm /Im Do Q"):
    return page_doc(content, resources="/XObject<</Im {im}>>").add("im", f"<</Type/XObject/Subtype/Image{entries}>>", data)


def pictures():
    hidden = bytes(random.Random(5).randrange(1, 255) for _ in range(64))
    rows = b"".join(bytes((x * 7 + y * 13) % 200 + 20 for x in range(100)) for y in range(50))
    gray = "/Width 100/Height 50/BitsPerComponent 8/ColorSpace/DeviceGray"
    box = ["--area", "1:140,312,200,352"]
    # what lies in the box is found nowhere, neither as pixels of the picture nor as a second copy of it
    data = redact(picture_page(gray, rows), "pixels", *box)
    inside = [rows[y * 100 + 21:y * 100 + 49] for y in range(11, 29)]
    note("pixels under an area", bool(data) and not any(r in data for r in inside))
    scan = redact(picture_page(gray, rows, f"BT 3 Tr /H 12 Tf 140 440 Td ({NAME}) Tj ET q 200 0 0 100 100 400 cm /Im Do Q"), "scan", "--text", NAME)
    # the text lies from 140 to 190 points, 52 to 63 from the top of the picture
    note("pixels under a text recognised in a scan", bool(scan) and not any(rows[y * 100 + 22:y * 100 + 42] in scan for y in range(25, 30)) and NAME.lower().encode() not in scan)
    for how, extra in (("untouched", []), ("under an area", box)):
        packed = zlib.compress(rows + hidden + bytes(36))
        data = redact(picture_page(gray + "/Filter/FlateDecode", packed), "rows", *(extra or ["--text", NAME]))
        note(f"rows below the last one of a picture, {how}", bool(data) and hidden not in data and hidden.lower() not in data)
        data = redact(picture_page(gray + "/Filter/FlateDecode", zlib.compress(rows) + hidden), "behind", *(extra or ["--text", NAME]))
        note(f"bytes behind the end of packed pixels, {how}", bool(data) and hidden.lower() not in data)
        d = re.search(rb"\xff\xd8\xff.*?\xff\xd9(?=\s*endstream)", (ROOT / "tests" / "pictures" / "jpeg.pdf").read_bytes(), re.S)
        if d:
            d = d[0]
            wide, high = (int.from_bytes(re.search(rb"\xff[\xc0-\xc2]..." + rb"(....)", d, re.S)[1][k:k + 2], "big") for k in (2, 0))
            parts = re.search(rb"\xff[\xc0-\xc2].......(.)", d, re.S)[1][0]
            d = d[:2] + b"\xff\xe1" + (len(hidden) + 8).to_bytes(2, "big") + b"Exif\0\0" + hidden + b"\xff\xfe" + (len(hidden) + 2).to_bytes(2, "big") + hidden + d[2:] + hidden
            space = {1: "Gray", 3: "RGB", 4: "CMYK"}[parts]
            data = raw_of(picture_page(f"/Width {wide}/Height {high}/BitsPerComponent 8/ColorSpace/Device{space}/Filter/DCTDecode", d), "jpeg", *(extra or ["--text", NAME]))
            note(f"thumbnail, remark and trailing bytes of a JPEG, {how}", b"\xff\xd8" in data and hidden not in data, len(data))
        else:
            note("a JPEG to try", False)
    thumb = page_doc("q 200 0 0 100 100 400 cm /Im Do Q", more="/Thumb {thumb}", resources="/XObject<</Im {im}>>")
    thumb.add("im", f"<</Type/XObject/Subtype/Image{gray}>>", rows).add("thumb", "<</Width 8/Height 8/BitsPerComponent 8/ColorSpace/DeviceGray>>", hidden)
    note("the thumbnail of a page", hidden.lower() not in redact(thumb, "thumb", *box))
    two = made.Maker()
    two.add("root", "<</Type/Catalog/Pages {tree}>>").add("tree", "<</Type/Pages/Count 2/Kids[{p1}{p2}]>>").add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
    for k in (1, 2):
        two.add(f"p{k}", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{c}}/Resources<</XObject<</Fm {{fm}}>>>>>>")
    two.add("c", "<<>>", b"/Fm Do").add("fm", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 72 700 Td (Shared {NAME}) Tj ET".encode())
    redact(two, "shared", "--area", "1:60,70,300,100")
    text = [made.run("text", "shared.out.pdf", "--pages", str(k)).stdout.decode() for k in (1, 2)]
    note("a drawing that two pages share, under an area of one", NAME not in text[0] and NAME in text[1], text)


def raw_of(m, name, *args):
    """The new file as it is, for streams that the strict reader does not unpack."""
    m.write(f"{name}.pdf")
    r = made.run("redact", f"{name}.pdf", "-o", f"{name}.out.pdf", "--force", *args)
    return (made.WORK / f"{name}.out.pdf").read_bytes() if r.returncode in (0, 6) else b""


# ---- Where the letters stand that stay ----

def shown(t):
    return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def put(x, y, t, size=12, font="H"):
    return f"BT /{font} {size} Tf 1 0 0 1 {x:.3f} {y} Tm ({shown(t)}) Tj ET\n"


def words_apart(v):
    """Each word placed by itself, behind the one before it."""
    out, x = "", 72
    for w in ["Dear", *v.split(), "was", "here", "today"]:
        out += put(x, 700, w)
        x += helvetica(w + " ", 12)
    return out


def carried_errors(v):
    """Word for Windows: the page has places of whole units, and what is lost by rounding is made up for later in the line."""
    out, error, total = [], 0.0, 0.0
    for c in f"We met {v} on that day in town":
        w = made.HELVETICA.get(c, 556)
        true = total + w * 0.97
        grid = round(true / 13) * 13
        out.append(f"({shown(c)}) {round(w - (grid - total) + error, 2)}")
        error, total = (true - grid) * 0.5, grid
    return f"BT /H 11 Tf 72 700 Td [{' '.join(out)}] TJ 0 -20 Td (the next line) Tj ET\n"


def justified(v, by_numbers=False):
    words = f"The account of {v} was closed by the bank in May".split()
    gap = (468 - sum(helvetica(w, 12) for w in words)) / (len(words) - 1)
    above = put(72, 720, "x") + put(540 - helvetica("x", 12), 720, "x")
    if by_numbers:
        return above + f"BT /H 12 Tf 72 700 Td [{f' {-gap / 12 * 1000:.3f} '.join(f'({shown(w)})' for w in words)}] TJ ET\n"
    return above + f"BT /H 12 Tf {gap - helvetica(' ', 12):.5f} Tw 72 700 Td ({shown(' '.join(words))}) Tj ET\n"


def squeezed(v):
    line = f"The account of {v} was closed by the bank in May, AV To, and that is all of it"
    return f"BT /H 12 Tf {(380 - helvetica(line, 12)) / len(line):.5f} Tc 72 700 Td ({shown(line)}) Tj ET\n"


def raised(v):
    out, x = "", 72
    for t, size, up in (("Paid to ", 12, 0), (v, 12, 0), ("12", 7, 5), (" by the bank", 12, 0)):
        out += put(x, 700 + up, t, size)
        x += helvetica(t, size)
    return out


def table(v):
    return "".join(put(x, y, t, 10) for y, row in ((700, ("Client", "Town", "Sum")), (684, (v, "Dayton", "12.50")), (668, ("Ann Other", "Tacoma", "7.10"))) for x, t in zip((60, 200, 300), row))


def leading_dots(v):
    end = 72 + helvetica(v, 12)
    n = int((520 - end) / helvetica(".", 12))
    return put(72, 700, v) + put(520 - n * helvetica(".", 12), 700, "." * n) + put(526, 700, "7") + put(72, 684, "Summary") + put(526, 684, "9")


def two_lines(v):
    words = f"The account of {v} was closed by the bank in May after the last letter came back from the town of Dayton".split()
    lines, now = [], []
    for w in words:
        if helvetica(" ".join([*now, w]), 12) > 400:
            lines.append(now)
            now = []
        now.append(w)
    lines.append(now)
    out = ""
    for k, line in enumerate(lines):
        gap = (400 - sum(helvetica(w, 12) for w in line)) / (len(line) - 1) if k + 1 < len(lines) else helvetica(" ", 12)
        x = 72
        for w in line:
            out += put(x, 700 - 14 * k, w)
            x += helvetica(w, 12) + gap
    return out


def in_a_group(v):
    m = page_doc("/G gs /Fm Do", resources="/XObject<</Fm {fm}>>/ExtGState<</G<</ca .5>>>>")
    m.add("fm", f"<</Type/XObject/Subtype/Form/BBox[72 696 {72 + helvetica(f'Seen {v} today', 12):.2f} 712]/Group<</S/Transparency>>/Resources<</Font<</H {{helv}}>>>>>>", put(72, 700, f"Seen {v} today").encode())
    return m


def link_behind(v):
    a = 72 + helvetica(f"Seen {v} and ", 12)
    m = page_doc(put(72, 700, f"Seen {v} and here"), more="/Annots[{link}]")
    m.add("link", f"<</Type/Annot/Subtype/Link/Rect[{a:.2f} 698 {a + helvetica('here', 12):.2f} 712]/Border[0 0 0]/A<</S/URI/URI(http://x.example/)>>>>")
    return m


def bookmark_of(v):
    m = page_doc(put(72, 700, v, 18), catalog="/Outlines {list}")
    m.add("list", "<</Type/Outlines/First {one}/Last {one}/Count 1>>")
    m.add("one", f"<</Title({shown(v)})/Parent {{list}}/Dest[{{page}}/XYZ {72 + ord(v[0]) % 7 / 10:.2f} 718 0]>>")
    return m


def wave(a, b):
    out, x, up = f"{a:.3f} 697 m\n", a, 1
    while x < b:
        out += f"{x + 1:.3f} {697 + up} {x + 2:.3f} {697 + up} {min(x + 3, b):.3f} 697 c\n"
        x, up = x + 3, -up
    return out + "S\n"


def rounded(a, b, c, d, r):
    return f"{a + r:.3f} {b} m {c - r:.3f} {b} l {c:.3f} {b} {c:.3f} {b} {c:.3f} {b + r} c {c:.3f} {d - r} l {c:.3f} {d} {c:.3f} {d} {c - r:.3f} {d} c {a + r:.3f} {d} l {a:.3f} {d} {a:.3f} {d} {a:.3f} {d - r} c {a:.3f} {b + r} l {a:.3f} {b} {a:.3f} {b} {a + r:.3f} {b} c h"


def centred_field(v):
    m = page_doc(put(72, 700, "Name"), more="/Annots[{f}]", catalog="/AcroForm<</Fields[{f}]/DA(/H 12 Tf 0 g)/DR<</Font<</H {helv}>>>>>>")
    m.add("f", f"<</Type/Annot/Subtype/Widget/FT/Tx/T(client)/V({shown(v)})/Q 1/DA(/H 12 Tf 0 g)/F 4/P {{page}}/Rect[120 692 320 714]/AP<</N {{ap}}>>>>")
    return m.add("ap", "<</Type/XObject/Subtype/Form/BBox[0 0 200 22]/Resources<</Font<</H {helv}>>>>>>", f"/Tx BMC q BT /H 12 Tf 0 g {100 - helvetica(v, 12) / 2:.3f} 7 Td ({shown(v)}) Tj ET Q EMC".encode())


LAYOUTS = {
    "a line": lambda v: put(72, 700, f"Dear {v}, thank you for coming"), "in the middle": lambda v: put(306 - helvetica(f"In re {v}", 14) / 2, 700, f"In re {v}", 14),
    "at the right edge": lambda v: put(540 - helvetica(v, 12), 700, v) + put(540 - helvetica("Dayton, Ohio", 12), 684, "Dayton, Ohio") + put(540 - helvetica("Page 3 of 7", 12), 668, "Page 3 of 7"), "word by word": words_apart, "justified by word spacing": justified,
    "justified by numbers in TJ": lambda v: justified(v, True), "squeezed letter by letter": squeezed, "errors carried along (Word)": carried_errors, "before a raised number": raised, "in a table": table,
    "underlined, with a shade": lambda v: put(72, 700, f"Signed {v} today") + f"{72 + helvetica('Signed ', 12):.3f} 698 {helvetica(v, 12):.3f} .6 re f {72 + helvetica(f'Signed {v} ', 12):.3f} 698 {helvetica('today', 12):.3f} .6 re f\n",
    "four blanks behind it": lambda v: put(72, 700, f"Name: {v}    DOB: 1980"),
    "a gap behind it": lambda v: put(72, 700, f"Name: {v}") + put(72 + helvetica(f"Name: {v}", 12) + 16, 700, "DOB: 1980"),
    "a highlight": lambda v: f"1 1 0 rg {72 + helvetica('Seen ', 12) - .1:.3f} 697 {helvetica(v, 12) - .05:.3f} 14 re f 0 g\n" + put(72, 700, f"Seen {v} today"),
    "a highlight of the line": lambda v: f"1 1 0 rg 72 697 {helvetica(f'Seen {v} today', 12):.3f} 14 re f 0 g\n" + put(72, 700, f"Seen {v} today"),
    "a shade with a margin": lambda v: f".9 g 68 694 {helvetica(v, 12) + 8:.3f} 20 re f 0 g\n" + put(72, 700, v),
    "a frame": lambda v: f"{72 + helvetica('Seen ', 12) - 4:.3f} 694 {helvetica(v, 12) + 8:.3f} 20 re S\n" + put(72, 700, f"Seen {v}") + put(72 + helvetica(f"Seen {v}", 12) + 9, 700, "today"),
    "a frame of four lines": lambda v: (lambda a, b: f"{a:.3f} 694 m {b:.3f} 694 l S {a:.3f} 714 m {b:.3f} 714 l S {a:.3f} 694 m {a:.3f} 714 l S {b:.3f} 694 m {b:.3f} 714 l S\n")(68, 76 + helvetica(v, 12)) + put(72, 700, v),
    "a rule behind it": lambda v: put(72, 700, f"Name: {v}") + f"{72 + helvetica(f'Name: {v}', 12) + 3:.3f} 699 m 540 699 l S\n",
    "leading dots": lambda v: leading_dots(v), "one line at the right edge": lambda v: put(540 - helvetica(v, 12), 700, v),
    "two lines, justified": lambda v: two_lines(v),
    "fitted by Tz": lambda v: (lambda t: f"BT /H 12 Tf {38000 / helvetica(t, 12):.4f} Tz 72 700 Td ({shown(t)}) Tj ET BT /H 12 Tf 72 660 Td (12) Tj ET\n")(f"The patient {v} was admitted on Monday night to the ward"),
    "Tw left over": lambda v: (lambda t: f"BT {(460 - helvetica(t, 12)) / 9:.4f} Tw /H 12 Tf 72 700 Td ({shown(t)}) Tj ET BT /H 12 Tf 300 30 Td (12) Tj ET\n")(f"The patient {v} was admitted on Monday night"),
    "Tw left over for a line with blanks": lambda v: (lambda t: f"BT {(460 - helvetica(t, 12)) / 9:.4f} Tw /H 12 Tf 72 700 Td ({shown(t)}) Tj ET BT /H 12 Tf 72 686 Td (in the morning of that day) Tj ET\n")(f"The patient {v} was admitted on Monday night"),
    "Tc left over": lambda v: (lambda t: f"BT {(460 - helvetica(t, 12)) / len(t):.4f} Tc /H 12 Tf 72 700 Td ({shown(t)}) Tj ET BT /H 12 Tf 72 686 Td (in the morning) Tj ET\n")(f"The patient {v} was admitted on Monday night"),
    "a tag in the middle": lambda v: f".9 g {306 - helvetica(v, 12) / 2 - 6:.3f} 694 {helvetica(v, 12) + 12:.3f} 20 re f 0 g\n" + put(306 - helvetica(v, 12) / 2, 700, v),
    "in the middle of a box": lambda v: "72 690 160 24 re S\n" + put(152 - helvetica(v, 12) / 2, 700, v),
    "a narrow box": lambda v: "72 690 150 24 re S\n" + put(76, 700, v) + "222 690 80 24 re S\n" + put(226, 700, "Dayton"),
    "a field with its text in the middle": lambda v: centred_field(v),
    "a dotted line under it": lambda v: put(72, 700, f"Seen {v} today") + "q .6 w [1 1] 0 d " + f"{72 + helvetica('Seen ', 12):.3f} 698 m {72 + helvetica(f'Seen {v}', 12):.3f} 698 l S Q\n",
    "a wave under it": lambda v: put(72, 700, f"Seen {v} today") + wave(72 + helvetica("Seen ", 12), 72 + helvetica(f"Seen {v}", 12)),
    "a clipped wave under it": lambda v: put(72, 700, f"Seen {v} today") + f"q {72 + helvetica('Seen ', 12):.3f} 694 {helvetica(v, 12):.3f} 6 re W n " + wave(72, 90 + helvetica(f"Seen {v}", 12)) + "Q\n",
    "a table without rules": lambda v: "".join(put(x, y, t, 10) for y, row in ((700, ("Client", "Town")), (684, (v, "Dayton")), (668, ("Al Ng", "Tacoma")), (652, ("Jo Poe", "Bend"))) for x, t in zip((60, 60 + max(helvetica(v, 10), 32) + 12), row)),
    "a tiny picture behind it": lambda v: put(72, 700, f"Seen {v} ok") + (lambda x: f"q {x:.3f} 701 1 1 re W n q 1 0 0 1 {x:.3f} 701 cm /Im Do Q Q\n")(72 + helvetica(f"Seen {v} ", 12) - 1),
    "a name fitted to a width": lambda v: (lambda z: put(72, 700, v, round(z, 4)) + put(72, 600, "Guest of the day"))(200 / helvetica(v, 1)),
    "one row of a table with rules": lambda v: (lambda a, b, c: put(76, 700, v) + put(b + 4, 700, "Dayton") + "".join(f"{x:.3f} 694 m {x:.3f} 716 l S\n" for x in (a, b, c)) + "".join(f"{a} {y} m {c:.3f} {y} l S\n" for y in (694, 716)))(72, 80 + helvetica(v, 12), 130 + helvetica(v, 12)),
    "a line through it": lambda v: put(72, 700, f"Seen {v} today") + f"{72 + helvetica('Seen ', 12):.3f} 703.5 {helvetica(v, 12):.3f} .7 re f\n",
    "a round tag": lambda v: ".9 g " + rounded(68, 694, 80 + helvetica(v, 12), 714, 6) + " f 0 g\n" + put(72, 700, v),
    "two marks of one line": lambda v: put(72, 700, f"Name: {v}") + put(72, 684, f"I, {v}, have read all of this."),
    "a label in small capitals": lambda v: "BT /H 12 Tf 72 700 Td " + "".join(f"/H {12 if c.isupper() else 9} Tf ({shown(c.upper())}) Tj " for c in f"Seen {v} today") + "ET\n",
    "a picture behind it": lambda v: put(72, 700, f"Seen {v}") + f"q 9 0 0 9 {72 + helvetica(f'Seen {v} ', 12):.3f} 700 cm /Im Do Q\n" + put(72 + helvetica(f"Seen {v} ", 12) + 12, 700, "ok"),
    "a short line behind it": lambda v: put(72, 700, f"Seen {v}") + f"{72 + helvetica(f'Seen {v}', 12) + 4:.3f} 702 m {72 + helvetica(f'Seen {v}', 12) + 16:.3f} 702 l S\n",
    "a clipping box": lambda v: f"q 70 690 {helvetica(f'Seen {v} today', 12) + 4:.3f} 24 re W n\n" + put(72, 700, f"Seen {v} today") + "Q\n",
    "a group": lambda v: in_a_group(v), "a link behind it": lambda v: link_behind(v), "a bookmark": lambda v: bookmark_of(v),
    "vertical": lambda v: f"BT /H 12 Tf 0 -1 1 0 300 700 Tm (Seen {shown(v)} today) Tj ET\n",
    "a line below begins at its end": lambda v: put(72, 700, f"Seen {v}") + put(72 + helvetica(f"Seen {v}", 12), 684, "today"),
    "two in a line": lambda v: put(72, 700, f"Between {v} and {v[::-1].title()} it was said"), "slanted": lambda v: f"BT /H 12 Tf .866 .5 -.5 .866 100 300 Tm (Seen {shown(v)} there) Tj ET\n",
    "on a scan": lambda v: "q 612 0 0 792 0 0 cm /Im Do Q 3 Tr " + put(72, 700, f"Seen {v} there"),
}


def people(kind, n):
    r = random.Random(11)
    out = {}
    while len(out) < n:
        if kind == "names":
            v = f"{r.choice(FIRST)} {r.choice(LAST)}"
        elif kind == "numbers":
            v = f"{r.randint(1, 665):03}-{r.randint(1, 99):02}-{r.randint(1, 9999):04}"
        else:
            v = f"{r.choice(MONTHS)} {r.randint(1, 28)}, {r.randint(1932, 2005)}"
        out[v] = True
    return list(out)


# a frame that moves along ends at one of two halves of a point: the reference says so, a message does not
BELOW_ONE_BIT = {"one row of a table with rules"}


def bits(kind, layout, n, pool, *args):
    """What the new files tell of who was in them."""
    def one(job):
        i, v = job
        name = f"w{abs(hash((kind, layout))) % 10**8}-{i}"
        made_page = LAYOUTS[layout](v)
        m = made_page if not isinstance(made_page, str) else page_doc(made_page, resources="/XObject<</Im {im}>>" if "scan" in layout or "picture" in layout else "")
        if "scan" in layout or "picture" in layout:
            m.add("im", "<</Type/XObject/Subtype/Image/Width 61/Height 79/BitsPerComponent 8/ColorSpace/DeviceGray>>", bytes(61 * 79))
        m.write(f"{name}.pdf")
        r = made.run("redact", f"{name}.pdf", "--text", v, *(["--text", v[::-1].title()] if "two" in layout else []), "-o", f"{name}.out.pdf", *args)
        digest = hashlib.sha256((made.WORK / f"{name}.out.pdf").read_bytes()).hexdigest() if r.returncode in (0, 6) else f"status {r.returncode} {i}"
        for end in (".pdf", ".out.pdf"):
            (made.WORK / f"{name}{end}").unlink(missing_ok=True)
        return digest, b"enough to guess" in r.stderr or b"tells roughly how long" in r.stderr
    classes, told_of = {}, {}
    for d, told in pool.map(one, enumerate(people(kind, n))):
        classes[d] = classes.get(d, 0) + 1
        told_of[d] = told_of.get(d, True) and told
    # each file that differs from what most of them become has to say so
    most = max(classes, key=classes.get)
    # one alone can be the one whose name sets no width, as the heading above it is longer
    silent = [d for d, told in told_of.items() if d != most and not told]
    said = len(silent) <= n // 100
    return math.log2(n) - sum(c / n * math.log2(c) for c in classes.values()), said


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--people", type=int, default=60)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--only", default="")
    p.add_argument("--layout", default="", help="only the layouts with these words in their names")
    o = p.parse_args()
    folder = pathlib.Path(tempfile.mkdtemp(prefix="pdfblood-attacks-"))
    made.WORK = folder
    for f in (boxes_and_strokes, older_versions, pictures):
        if not o.only or o.only in f.__name__:
            f()
    if not o.only or o.only == "bits":
        print(f"bits told of one of {o.people} (all of them would be {math.log2(o.people):.2f}):")
        with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
            for layout in (x for x in LAYOUTS if o.layout in x):
                line = []
                for kind in ("names", "numbers", "dates"):
                    b, said = bits(kind, layout, o.people, pool)
                    line.append(f"{kind} {b:.2f}{' said' if said and b > 0 else ''}")
                    if b > (1 if layout in BELOW_ONE_BIT else 0) and not said:
                        problems.append(f"bits {layout} {kind}")
                print(f"  {layout:32} {'   '.join(line)}")
            for args in (["--mark", "label"], ["--keep-places"]):
                b, _ = bits("names", "a line", o.people, pool, *args)
                print(f"  {'a line, ' + ' '.join(args) + (' (said)' if 'places' in args[0] else ''):32} names {b:.2f}")
                if b > 0 and "places" not in args[0]:
                    problems.append(f"bits {args}")
    shutil.rmtree(folder, ignore_errors=True)
    print(f"attacks: {len(problems)} that tell something" if problems else "attacks: none tells anything but where redact says so")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
