#!/usr/bin/env python3
"""End-to-end tests of compress on PDFs built here and on the pictures under tests/pictures. What comes out is read with the strict
reader of pdf_reader.py. Run from the root of the repository after building ./pdfblood; words choose groups, such as `same fonts`."""

import base64
import json
import multiprocessing
import os
import pathlib
import random
import re
import shutil
import struct
import subprocess
import sys
import traceback
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import edit_test  # noqa: E402
from edit_test import Maker  # noqa: E402
from pdf_reader import Pdf, Ref, Stream  # noqa: E402
from processes import BIN, MADE, ROOT  # noqa: E402

# also for what `Maker` writes
WORK = edit_test.WORK = MADE / "compress"
PICTURES = ROOT / "tests" / "pictures"
failures = []


def check(name, good, why=""):
    if not good:
        failures.append(name)
        print(f"FAIL {name}: {str(why)[:1500]}")


def run(*args, stdin=None, **env):
    return subprocess.run([BIN, *map(str, args)], capture_output=True, cwd=WORK, input=stdin, timeout=60,
                          env={k: v for k, v in os.environ.items() if not k.startswith("PDFBLOOD")} | env)


def compressed(name, *args, status=0, quiet=True):
    """The file made smaller, read again."""
    r = run("compress", name, "-o", "out.pdf", "--force", *args)
    check(f"{name} {args}: status", r.returncode == status and (not quiet or not r.stderr), r)
    data = (WORK / "out.pdf").read_bytes()
    check(f"{name}: no larger", len(data) <= (WORK / name).stat().st_size, len(data))
    return Pdf(data), r


def maker(pages=1, page="", root=""):
    m = Maker()
    m.add("root", "<</Type/Catalog/Pages{pages}%s>>" % root)
    m.add("pages", "<</Type/Pages/Kids[%s]/Count %d>>" % ("".join("{p%d}" % i for i in range(pages)), pages))
    for i in range(pages):
        m.add(f"p{i}", "<</Type/Page/Parent{pages}/MediaBox[0 0 300 300]/Contents{c%d}%s>>" % (i, page.replace("#", str(i))))
        m.add(f"c{i}", "<<>>", text(i))
    return m


def text(i):
    return b"BT /F1 12 Tf 20 250 Td (page %d) Tj ET\n" % i + b"0.5 g 10 10 200 100 re f\n" * 30


def streams(d, **entries):
    out = []
    for num in d.where:
        v = d[Ref(num)]
        if hasattr(v, "raw") and all(v.get(k) == e for k, e in entries.items()):
            out.append(v)
    return out


def noise(n, seed=1):
    return random.Random(seed).randbytes(n)


def group_same():
    """What is equal is there once, but for what is something by itself."""
    m = maker(3, "/Resources<</Font<</F1{f#}>>/XObject<</I{i#}>>>>/Annots[{n#}]")
    for i in range(3):
        m.add(f"f{i}", "<</Type/Font/Subtype/TrueType/BaseFont/A/FirstChar 65/LastChar 66/Widths{w%d}/FontDescriptor{d%d}>>" % (i, i))
        m.add(f"w{i}", "[500 600]")
        m.add(f"d{i}", "<</Type/FontDescriptor/FontName/A/Flags 4/FontFile2{x%d}>>" % i)
        m.add(f"x{i}", "<</Length1 900>>", noise(900))
        # the third picture differs in one byte
        m.add(f"i{i}", "<</Type/XObject/Subtype/Image/Width 30/Height 30/BitsPerComponent 8/ColorSpace/DeviceGray>>", noise(899, 2) + (b"a" if i == 2 else b"b"))
        m.add(f"n{i}", "<</Type/Annot/Subtype/Text/Rect[1 1 9 9]/Contents(same)>>")
    m.write(WORK / "same.pdf")
    d, r = compressed("same.pdf")
    fonts = [d.get(p, "Resources", "Font")["F1"] for p in d.pages]
    check("one font with all that belongs to it", len(set(fonts)) == 1 and len(streams(d, Length1=900)) == 1, fonts)
    pictures = [d.get(p, "Resources", "XObject")["I"] for p in d.pages]
    check("two pictures", pictures[0] == pictures[1] != pictures[2] and d[pictures[2]].data().endswith(b"a"), pictures)
    notes = [d[p]["Annots"][0] for p in d.pages]
    check("three notes", len(set(notes)) == 3, notes)
    check("the content is the same", [d[d[p]["Contents"]].data() for p in d.pages] == [text(i) for i in range(3)])
    check("a second run finds nothing", b"copied as it is" in run("compress", "out.pdf", "-o", "again.pdf").stderr and (WORK / "again.pdf").read_bytes() == (WORK / "out.pdf").read_bytes())


def group_layers():
    """Layers that are named alike stay two."""
    m = maker(1, "/Resources<</Font<<>>/Properties<</A{a}/B{b}>>>>", "/OCProperties<</OCGs[{a}{b}]/D<</OFF[{b}]>>>>")
    m.add("a", "<</Type/OCG/Name(layer)>>").add("b", "<</Type/OCG/Name(layer)>>")
    m.write(WORK / "layers.pdf")
    d, _ = compressed("layers.pdf")
    check("two layers", len(set(d.root["OCProperties"]["OCGs"])) == 2 and d.root["OCProperties"]["D"]["OFF"] == d.root["OCProperties"]["OCGs"][1:], d.root)


def group_gone():
    """What nothing needs is left out, and what is private is told."""
    m = maker(2, "/Thumb{t}/PieceInfo<</Some<</Private(secret)/LastModified(D:2026)>>>>/Resources<</Font<<>>>>")
    m.add("t", "<</Width 10/Height 10/BitsPerComponent 8/ColorSpace/DeviceGray>>", noise(100))
    m.add("unused", "<<>>", noise(3000))
    m.write(WORK / "gone.pdf")
    d, r = compressed("gone.pdf", quiet=False)
    everything = d.everything()
    check("nothing of it is left", b"secret" not in everything and b"Thumb" not in everything and len(d.bytes) < 3000, len(d.bytes))
    check("it is told", b"2 small pictures of pages" in r.stderr and b"private data" in r.stderr, r.stderr)
    r = run("compress", "gone.pdf", "-o", "j.pdf", "--json")
    j = json.loads(r.stdout)
    check("--json", j["bytes_before"] == (WORK / "gone.pdf").stat().st_size and j["bytes"] == (WORK / "j.pdf").stat().st_size and len(j["notes"]) == 2, j)
    check("the kinds add up", sum(j["bytes_before_by_kind"].values()) == j["bytes_before"] and sum(j["bytes_by_kind"].values()) == j["bytes"], j)
    before = set(os.listdir(WORK))
    r = run("compress", "gone.pdf", "--dry-run", "--json")
    dry = json.loads(r.stdout)
    check("--dry-run", dry["bytes"] == j["bytes"] and "output" not in dry and set(os.listdir(WORK)) == before, dry)
    r = run("compress", "gone.pdf", "j.pdf", "gone.pdf", "--dry-run", "--json")
    check("--dry-run of several", r.returncode == 0 and [f["bytes"] for f in json.loads(r.stdout)["files"]][::2] == [j["bytes"]] * 2 and set(os.listdir(WORK)) == before, r)
    r = run("compress", "gone.pdf", "-o", "-")
    check("the same bytes every time", r.stdout == (WORK / "j.pdf").read_bytes(), len(r.stdout))
    r = run("compress", "-", "-o", "in.pdf", stdin=(WORK / "gone.pdf").read_bytes())
    check("standard input", (WORK / "in.pdf").read_bytes() == (WORK / "j.pdf").read_bytes(), r)


def sfnt(tables, tag=b"\0\1\0\0"):
    head, body = b"", b""
    for name, data in sorted(tables.items()):
        head += name + struct.pack(">III", 0, 12 + 16 * len(tables) + len(body), len(data))
        body += data + bytes(-len(data) % 4)
    return tag + struct.pack(">HHHH", len(tables), 0, 0, 0) + head + body


def unpacked(font):
    return {font[at:at + 4]: font[o:o + n] for at in range(12, 12 + 16 * struct.unpack(">H", font[4:6])[0], 16) for o, n in [struct.unpack(">II", font[at + 8:at + 16])]}


def group_fonts():
    """Tables that nothing in a PDF uses are left out of fonts; all others stay to the byte."""
    needed = {t: noise(200 + 7 * i, i) for i, t in enumerate((b"glyf", b"loca", b"head", b"hhea", b"hmtx", b"maxp", b"cvt ", b"fpgm", b"prep", b"cmap", b"post", b"OS/2", b"EBDT", b"abcd"))}
    idle = {t: noise(900, 50 + i) for i, t in enumerate((b"GPOS", b"GSUB", b"DSIG", b"kern", b"hdmx", b"name"))}
    font = sfnt(needed | idle)
    for name, encoding, tables in (("across", "/Identity-H", needed), ("down", "/Identity-V", needed | {b"GSUB": idle[b"GSUB"]})):
        m = maker(1, "/Resources<</Font<</F1{f}>>>>")
        m.add("f", "<</Type/Font/Subtype/Type0/BaseFont/A/Encoding%s/DescendantFonts[{g}]>>" % encoding)
        m.add("g", "<</Type/Font/Subtype/CIDFontType2/BaseFont/A/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/FontDescriptor{d}>>")
        m.add("d", "<</Type/FontDescriptor/FontName/A/Flags 4/FontFile2{x}>>")
        m.add("x", "<</Length1{n}>>", font).add("n", str(len(font)))
        m.write(WORK / f"{name}.pdf")
        d, _ = compressed(f"{name}.pdf")
        x = next(d[Ref(n)] for n in d.where if "Length1" in (d[Ref(n)] if isinstance(d[Ref(n)], dict) else {}))
        got = x.data()
        check(f"tables, {name}", unpacked(got) == tables, sorted(unpacked(got)))
        count, reach, steps, rest = struct.unpack(">HHHH", got[4:12])
        check("the head of the font", x["Length1"] == len(got) and count == len(tables) and reach == 16 << steps and reach + rest == 16 * count and reach <= 16 * count < 2 * reach, (x["Length1"], len(got), got[:12]))
    m = maker(1, "/Resources<</Font<</F1{f}>>>>")
    m.add("f", "<</Type/Font/Subtype/Type1/BaseFont/A/FontDescriptor{d}>>").add("d", "<</Type/FontDescriptor/FontName/A/Flags 4/FontFile{x}>>")
    m.add("x", "<</Length1 500/Length2 1400/Length3 100>>", b"%!PS " * 400)
    m.write(WORK / "type1.pdf")
    d, _ = compressed("type1.pdf")
    x = streams(d, Length2=1400)[0]
    check("the lengths of a Type 1 font", (x["Length1"], x["Length3"], x.data()) == (500, 100, b"%!PS " * 400), dict(x))


def rows_of(s):
    """The samples of a picture with one of PNG's filters for each row."""
    p = s.get("DecodeParms")
    data = s.data()
    if not p:
        return data
    assert p["Predictor"] == 15, p
    row, back = (p["Columns"] * p["Colors"] * p["BitsPerComponent"] + 7) // 8, max(1, p["Colors"] * p["BitsPerComponent"] // 8)
    above, out = bytearray(row), bytearray()
    for at in range(0, len(data), row + 1):
        kind, line = data[at], bytearray(data[at + 1:at + 1 + row])
        for i in range(row):
            a, b, c = line[i - back] if i >= back else 0, above[i], above[i - back] if i >= back else 0
            e = a + b - c
            near = min((abs(e - a), 0, a), (abs(e - b), 1, b), (abs(e - c), 2, c))[2]
            line[i] = line[i] + (0, a, b, (a + b) // 2, near)[kind] & 255
        above = line
        out += line
    return bytes(out)


def pixels(path):
    """A PNG file without the way in which its rows are packed; any other file as it is."""
    d = path.read_bytes()
    if d[:4] != b"\x89PNG":
        return d
    at, body, rest = 8, b"", []
    while at < len(d):
        n, name = struct.unpack(">I", d[at:at + 4])[0], d[at + 4:at + 8]
        part = d[at + 8:at + 8 + n]
        body += part if name == b"IDAT" else b""
        rest += [] if name == b"IDAT" else [(name, part)]
        at += 12 + n
    width, height, bits, kind = struct.unpack(">IIBB", rest[0][1][:10])
    s = Stream(DecodeParms={"Predictor": 15, "Columns": width, "Colors": {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[kind], "BitsPerComponent": bits})
    s.raw = zlib.decompress(body)
    return repr(rest).encode() + rows_of(s)


def group_pictures():
    """Pictures without loss."""
    smooth = bytes((x * 3 + y * 2 + k * 40) & 255 for y in range(120) for x in range(160) for k in range(3))
    m = maker(1, "/Resources<</XObject<</I{i}/J{j}>>>>")
    m.add("i", "<</Type/XObject/Subtype/Image/Width 160/Height 120/BitsPerComponent 8/ColorSpace/DeviceRGB/Filter/FlateDecode>>", zlib.compress(smooth))
    # samples that do not fit the size are left alone
    m.add("j", "<</Type/XObject/Subtype/Image/Width 161/Height 119/BitsPerComponent 8/ColorSpace/DeviceRGB>>", smooth[:-1])
    m.write(WORK / "smooth.pdf")
    d, _ = compressed("smooth.pdf")
    i, j = (d[d.get(d.pages[0], "Resources", "XObject")[k]] for k in "IJ")
    check("rows as differences", rows_of(i) == smooth and i["DecodeParms"]["Colors"] == 3 and len(i.raw) < len(zlib.compress(smooth, 9)) // 3, (len(i.raw), i))
    check("an odd size", j.data() == smooth[:-1] and (j["Width"], j["Height"]) == (161, 119), dict(j))
    for f in sorted(PICTURES.glob("*.pdf")):
        r = run("compress", f, "-o", f.name, "--force")
        check(f"{f.name}", r.returncode == 0, r)
        for name in ("before", "after"):
            shutil.rmtree(WORK / name, ignore_errors=True)
            r = run("images", f if name == "before" else f.name, "-o", name, "--json")
        one, two = ({pixels(p) for p in (WORK / n).iterdir() if not (f.name == "jpeg.pdf" and p.suffix == ".jpg")} for n in ("before", "after"))
        # some are there twice under two names, and once afterwards
        check(f"{f.name}: the same pictures", one == two, (len(one), len(two)))


def seen_bits(data, width, height):
    """What `pixels` gives, without the bits behind the end of each row, which nobody sees."""
    row = (width + 7) // 8
    at, last = len(data) - row * height, 255 << -width % 8 & 255
    return data[:at] + b"".join(data[i:i + row - 1] + bytes([data[i + row - 1] & last]) for i in range(at, len(data), row))


def group_bits():
    """Scans of one bit for each pixel."""
    rng, width, height = random.Random(3), 607, 400
    # blots with rough edges, as scanned letters have them
    dark = [[(x % 31 - 15) ** 2 + (y % 37 - 18) ** 2 + rng.randrange(40) < 120 for x in range(608)] for y in range(height)]
    rows = b"".join(bytes(255 - sum(row[x + k] << 7 - k for k in range(8)) for x in range(0, 608, 8)) for row in dark)
    for name, entries in (("grey", "/BitsPerComponent 1/ColorSpace/DeviceGray"), ("stencil", "/ImageMask true/Decode[1 0]"), ("table", "/BitsPerComponent 1/ColorSpace[/Indexed/DeviceRGB 1<ff0000 0000ff>]")):
        m = maker(1, "/Resources<</XObject<</I{i}>>>>")
        m.add("c0", "<<>>", b"q 280 0 0 200 10 10 cm /I Do Q").add("i", "<</Type/XObject/Subtype/Image/Width %d/Height %d%s>>" % (width, height, entries), rows)
        m.write(WORK / f"{name}.pdf")
        r = run("compress", f"{name}.pdf", "-o", "bits.pdf", "--force")
        check(f"{name}: JBIG2, by a generic region alone", r.returncode == 0 and b"/JBIG2Decode" in (WORK / "bits.pdf").read_bytes(), r)
        made = []
        for f in (f"{name}.pdf", "bits.pdf"):
            shutil.rmtree(WORK / "pics", ignore_errors=True)
            run("images", f, "-o", "pics")
            made.append([seen_bits(pixels(p), width, height) for p in sorted((WORK / "pics").iterdir())])
        check(f"{name}: the same pixels", made[0] == made[1] and len(made[0]) == 1, [len(x) for x in made])


def scan(width=1200, height=900):
    m = maker(1, "/Resources<</XObject<</I{i}>>>>")
    rng = random.Random(4)
    data = bytes(min(255, max(0, (x // 9 + y // 7) % 200 + 20 * k + rng.randrange(24))) for y in range(height) for x in range(width) for k in range(3))
    m.add("c0", "<<>>", b"q 144 0 0 108 10 10 cm /I Do Q")
    packed = zlib.compress(data)
    m.add("i", "<</Type/XObject/Subtype/Image/Width %d/Height %d/BitsPerComponent 8/ColorSpace/DeviceRGB/SMask{s}/Filter/FlateDecode>>" % (width, height), packed)
    m.add("s", "<</Type/XObject/Subtype/Image/Width %d/Height %d/BitsPerComponent 8/ColorSpace/DeviceGray>>" % (width, height), bytes(255 - (x // 5) % 256 for y in range(height) for x in range(width)))
    return m


def group_less():
    """Less detail, only when it is asked for."""
    scan().write(WORK / "scan.pdf")
    size = (WORK / "scan.pdf").stat().st_size
    d, _ = compressed("scan.pdf")
    check("no loss without being asked", "DCTDecode" not in {s.get("Filter") for s in streams(d, Subtype="Image")})
    d, _ = compressed("scan.pdf", "--for", "archive")
    check("nor for an archive", "DCTDecode" not in {s.get("Filter") for s in streams(d, Subtype="Image")})
    for purpose, wide in (("screen", 300), ("print", 600)):
        d, r = compressed("scan.pdf", "--for", purpose)
        got = {(s["Width"], s["Height"]) for s in streams(d, Subtype="Image")}
        # two inches across
        check(f"--for {purpose}", got == {(wide, wide * 3 // 4)} and b"2 pictures have less detail" in r.stdout, (got, r.stdout))
    lossless = len((WORK / "out.pdf").read_bytes())
    for most in ("300KB", "60000", "0.02MB"):
        r = run("compress", "scan.pdf", "-o", "fit.pdf", "--force", "--max-size", most, "--json")
        j = json.loads(r.stdout)
        limit = {"300KB": 300000, "60000": 60000, "0.02MB": 20000}[most]
        check(f"--max-size {most}", r.returncode == 0 and limit * 0.3 < j["bytes"] <= limit and (WORK / "fit.pdf").stat().st_size == j["bytes"], j)
    r = run("compress", "scan.pdf", "-o", "tiny.pdf", "--max-size", "900")
    check("what does not fit is not written", r.returncode == 4 and re.search(rb"cannot be brought to 900 bytes.* still has \d+", r.stderr) and not (WORK / "tiny.pdf").exists(), r)
    r = run("compress", "scan.pdf", "-o", "whole.pdf", "--max-size", str(size))
    check("no loss when it fits so", r.returncode == 0 and b"less detail" not in r.stdout, r)
    # colours that cut out have to be exact, and what is drawn nowhere has no size
    m = scan()
    body, data = m.bodies["i"]
    m.add("i", body.replace("/SMask{s}", "/Mask[1 1 1 1 1 1]"), data)
    m.write(WORK / "keyed.pdf")
    d, r = compressed("keyed.pdf", "--for", "screen")
    check("a picture with a colour that is not painted", {s["Width"] for s in streams(d, Subtype="Image")} == {1200}, r)
    check(f"sizes {lossless}", lossless < size)


# five by seven dots each
DOTS = {"a": "0e01 0f11 0f", "e": "0e11 1f10 0e", "h": "1010 1e11 11", "n": "1619 1111 11", "o": "0e11 1111 0e", "r": "1619 1010 10", "s": "0f10 0e01 1e", "t": "081c 0808 06", "3": "1e01 0e01 1e", "8": "0e11 0e11 0e", "5": "1f10 1e01 1e"}


def written(width, height, dot, gap):
    """A grey picture full of lines of letters, five dots high, in random order."""
    rng = random.Random(6)
    marks = {c: [int(x, 16) for x in re.findall("..", d.replace(" ", ""))] for c, d in DOTS.items()}
    page = [bytearray(b"\xe8" * width) for _ in range(height)]
    for top in range(4 * dot, height - 12 * dot, 12 * dot):
        left = 6 * dot
        while left < width - 12 * dot:
            for _ in range(rng.randrange(3, 9)):
                if left > width - 12 * dot:
                    break
                for y, bits in enumerate(marks[rng.choice("aehnorst358")]):
                    for x in range(5):
                        if bits >> 4 - x & 1:
                            for k in range(dot):
                                page[top + y * dot + k][left + x * dot:left + (x + 1) * dot] = b"\x20" * dot
                left += 6 * dot
            left += gap * dot
    return b"".join(page)


def group_letters():
    """Scans of small letters keep the pixels that these need, whatever is usual for a screen."""
    got = {}
    # letters of 10, 25 and 50 pixels at 300 an inch, and a picture without any
    for name, dot in (("small", 2), ("usual", 5), ("large", 10), ("none", 0)):
        width, height = 1500, 2100
        data = written(width, height, dot, 4) if dot else bytes(min(255, (x // 11 + y // 13) % 160 + 40) for y in range(height) for x in range(width))
        # the grain of a scan
        data = bytes(a + (b & 15) for a, b in zip(data, noise(len(data), dot)))
        m = maker(1, "/Resources<</XObject<</I{i}>>>>")
        m.add("c0", "<<>>", b"q 360 0 0 504 0 0 cm /I Do Q")
        m.add("p0", "<</Type/Page/Parent{pages}/MediaBox[0 0 360 504]/Contents{c0}/Resources<</XObject<</I{i}>>>>>>")
        m.add("i", "<</Type/XObject/Subtype/Image/Width %d/Height %d/BitsPerComponent 8/ColorSpace/DeviceGray/Filter/FlateDecode>>" % (width, height), zlib.compress(data, 1))
        m.write(WORK / f"{name}.pdf")
        d, r = compressed(f"{name}.pdf", "--for", "screen")
        got[name] = streams(d, Subtype="Image")[0]["Width"]
    check("the smaller the letters, the more pixels stay", got["small"] == 1500 and 750 < got["usual"] < 1300 and got["large"] == got["none"] == 750, got)
    # a size that would take figures below what can be told apart is refused, and the one that is named can be had
    r = run("compress", "usual.pdf", "-o", "less.pdf", "--max-size", "20KB")
    least = int((re.search(rb"it still has (\d+)", r.stderr) or [0, 0])[1])
    check("no size that makes figures look alike", r.returncode == 4 and b"taken for others" in r.stderr and not (WORK / "less.pdf").exists() and least > 20000, r)
    d, r = compressed("usual.pdf", "--max-size", str(least + 300))
    check("the smallest that is safe", len(d.bytes) <= least + 300 and streams(d, Subtype="Image")[0]["Width"] == got["usual"], (least, r))
    # the same page in strips, of which each has few letters
    data = written(1500, 2100, 5, 40)
    data = bytes(a + (b & 15) for a, b in zip(data, noise(len(data), 4)))
    names = "".join(f"/I{k}{{i{k}}}" for k in range(20))
    m = maker(1)
    m.add("c0", "<<>>", b"".join(b"q 360 0 0 25.2 0 %.1f cm /I%d Do Q " % (504 - 25.2 * (k + 1), k) for k in range(20)))
    m.add("p0", "<</Type/Page/Parent{pages}/MediaBox[0 0 360 504]/Contents{c0}/Resources<</XObject<<%s>>>>>>" % names)
    for k in range(20):
        m.add(f"i{k}", "<</Type/XObject/Subtype/Image/Width 1500/Height 105/BitsPerComponent 8/ColorSpace/DeviceGray/Filter/FlateDecode>>", zlib.compress(data[157500 * k:157500 * (k + 1)], 1))
    m.write(WORK / "strips.pdf")
    d, r = compressed("strips.pdf", "--for", "screen")
    wide = {s["Width"] for s in streams(d, Subtype="Image")}
    check("strips are one page", min(wide) > 800, wide)


# A 3, a 5 and an 8 in boxes that touch, 30 by 42 pixels each, side by side.
BOXES = (
    "c-rk(!HvWq3~VhWP=ZUK1WKR;N^l93KnaxK4)$yaN%m}VTIG10bUaoojXZH?218!2|8*`}w#u>v;O7gTpqrb+;2xoX)AvDmhL*VpkI`9dehb|nW}{~_HuFs_)!Ou_RxQ;-ze?6~dvUE+ZNV5gM<HgT"
    "ma;@lmPdn`i>1~FEDEKHz1BI8gZiwkC<&V}Q;FbOEyO~aIVQ{*BWylv=Hy(;6E#TCkaAAmL8@9w7D>V)9MxckJadpr*nl<U?!blp$?xvB9~5SqF<ZG}X6O4KZ!-7faL<628g08>%)hD;ogY0Xi<!qB"
    ">+B5|gn5JAd^<S-MP~@wBYAXa_8#C{Hir2YD#2oi;gIW`nNcF$Rg&bSz_5O!li5n_p$3?>)RI$kFkRri&{GHAQe!x1yRiSVD)Bqove6vO{%A|jtCpO5R59nh83_sGdF>v~514riVB1_h_G+roQEM>M"
    "of>0v**$lQ`tDY>1GODwHMXJirn+KAiB-#n_IIFm>ZDcY`$W?2v%G!&@@cFyc|pyc!f?;CIYqglHoTK{Y8<G&yZN1_lVA2iDYKdL1A2d283*hK=<Nx+@>Z|{U3EuVcCTA@7hQLMUU%nT_nq<=zuLY4"
    "I;zQ$"
)

# Two columns of numbers with figures eight pixels high, 110 by 250 pixels, as a screen shows them. The numbers below each other were once taken for
# lines of large letters.
NUMBERS = (
    "c-rlp-D_P{5XJuuA4I4=3WXLVm*$=}7=tE;#$J_*U=2#z)D*6!FO3yz+7!Q_K?o|w600O7(uZPDh+us2qwPaQB@m>AHrNW<R-v`#ntRT8_Fl91Ip=-m#m?_xvq|6%Cm;7N)|we2!!QiPxHDM2yI!v^"
    "f0`fnze*o>cTNx;OOh8;O2-Bo!~Y0ZTkhveHn4KJ_IJDg>^I%5_Vxw(`Z1#2bHdfWe~K^jWAx!T(eyaAh(=D*#pJge{bz)$EpG1H@<RUlY4STwyifGmaQ?*$wLghot91>vg{%GgWtu)eMYQl7(b2rx"
    ">Agfh)qfybdLpCIX@$R(*(TAR1)`ZlMDHD;bDbCRFHRmM`s5|yN~fAxIyghL@e<M1+O1ai`M)|=-8a5yWYqjXxZ2v@WZQu@rFZ4OJDTa}c$=m-<o^!u5RE^&V_(bOA`HVY3@Ltmq`?PGbUl=RSVL@O"
    "hm);)*2Jp~%{Ta1>ixIX^9zfu#m7^6`jq^`ooVp#ZZ5grnhIj8O;>u(D^~lecfI}OD^YCizVCHXtVUzWj**E%Y_08_)2x<r@C1vk+c$}hk1AGMeL1_f={k$8nO$i%C@v>2*Eio&Kje<dY=3RbX=1Up"
    "zCTG!av6qU7=l1(5sfs6-7ZC+i-i__zTJO%X9FvmJ{JqEKYGvlYV%{H>2tBrdiLDUu9|bZNYUql(3*XNd^P8GY5QCUPaNp$>$;cSE=`|{g%;u2oZF@8a|NO0t9iG}d@jQ<3_}BCi#RLUB70x5AX~&)"
    "$rj;#34?4AXC+%K92-H9E#j<ZiyGCCE#j<Xiz?L|E?abGC0kUfhHMdMC0kUfhHQ}&#&Wjk4X{aji!cnsFr<LOg4=~Vl$VOn1%(B-3wJ0l9iIydi`_1NXXT~hb3tK+Skc{s@>21+ps)}t`a3Hx9iJ;G"
    "EEg;KJ1Z|0p9=~LZWr!QUOGM(6c*erR$E?qna^byhGEFU4%c^EJBM1(Ttz3>h`6Z$hpXLjk=|T}=8BzM95+e=hwIy2h5ibiTp@0h1P<59!Do5~ZxcIQ=;Y$KQ4}~_A9bx$b1FJqu9GXojpEEU7l(-E"
    "MxnX5lPkoHqQK$0^}sb6J`T-QbaKf*8#`P}4?noC1<h4-a_Rge4Z|>uJCqP1<^qeYEzTA-G*^faoxp;%6|zMQ&Bala7g%g<aki+TxwskxR<O3b^3u>;s0M)*tSzs+lr)#C27$%a7Mw2?%@rfW{6S!C"
    "#cWaG*<ys~UfNq*p`Xh%mth!&Aqnd&?{l%|#bOH)qb$%_@VUa?2rsrcVw43s3qBX`jeywVh*21?v*2^_-Ux`T*xV%vbQXLrcwQ{FLUWfW&{^zrk@LJ*Y;nXW3v?EIuCO=4KO0Ak!XQHQJ{NmlEVeje"
    "Gz`Nq3=w!%v9vLQd%MCsqcqvTN@-&RPcnviMseJ%VrkC-db_y8OJ2YFS;e9ndb?tWmoS)BEbVYWZx?rXN#kb~s~aO+Z&y5JakGl$YUu5X^Nhm3HaDwS+8Du;jB%dPFbu;mM1Z#y8|I6R5sGt*p<%w*"
    "7@;}0$f;s^V}#<|BBzSgjS*^di*UQD8zc1Q7U6bPHbyAUEyjlVxG{nh=N4nbeB2mebBl&y7=|p|F<<t!Ahu%AD5^_*$9%=xg4l`+>P7J#^Hp!le`v=A^|H8*`Kq_&tAz#i;$mUvT-Dq1)xv^$QHtHC"
    "g|`*u&#ZJm7dqyv-j=TxgGNcvF<<t!SZu|h(J=lm{0G7r_8I"
)


def group_unseen():
    """Only what is clearly a photograph gets less detail than print needs: print that no row of letters shows counts too."""
    width, height = 1200, 1200
    shades = bytes(min(255, (x // 11 + y // 13) % 160 + 60) for y in range(height) for x in range(width))
    # small figures in a corner of soft shades, or in the middle of plain paper
    page = written(400, 300, 2, 4)

    def with_print(ground, place=lambda x, y: (x, y), at=(300, 300), ink=lambda v: 0):
        out = bytearray(ground)
        for y in range(300):
            for x in range(400):
                if page[y * 400 + x] == 0x20:
                    u, v = place(x, y)
                    k = (at[1] + v) * width + at[0] + u
                    out[k] = ink(out[k])
        return bytes(out)

    def small(picture, name, space="/DeviceGray", mask=None, size=(width, height)):
        m = maker(1)
        m.add("c0", "<<>>", b"q 144 0 0 144 10 10 cm /I Do Q")
        m.add("p0", "<</Type/Page/Parent{pages}/MediaBox[0 0 200 200]/Contents{c0}/Resources<</XObject<</I{i}>>>>>>")
        m.add("i", "<</Type/XObject/Subtype/Image/Width %d/Height %d/BitsPerComponent 8/ColorSpace%s%s/Filter/FlateDecode>>" % (*size, space, "/SMask{s}" if mask else ""), zlib.compress(picture, 1))
        if mask:
            m.add("s", "<</Type/XObject/Subtype/Image/Width %d/Height %d/BitsPerComponent 8/ColorSpace/DeviceGray/Filter/FlateDecode>>" % size, zlib.compress(mask, 1))
        m.write(WORK / f"{name}.pdf")
        d, r = compressed(f"{name}.pdf", "--for", "screen")
        return sorted(s["Width"] for s in streams(d, Subtype="Image")), r

    paper = b"\xe8" * (width * height)
    got, r = small(shades, "shades")
    check("soft shades alone get less", got == [300], (got, r))
    got, r = small(with_print(shades), "on_shades")
    check("small print on shades", got == [1200], (got, r))
    got, r = small(with_print(paper, lambda x, y: (y, 400 - x)), "turned")
    check("print on its side", got == [1200], (got, r))
    # one row up for every three across, about 18 degrees
    got, r = small(with_print(paper, lambda x, y: (x, y + x // 3)), "slanted")
    check("slanted print", got == [1200], (got, r))
    # large letters upright, small ones on their side below
    large = written(width, 500, 9, 4)
    got, r = small(with_print(large + paper[len(large):], lambda x, y: (y, 400 - x), (300, 600)), "beside")
    check("print on its side beside upright print", got == [1200], (got, r))
    # dark all over, and the letters are in the mask
    got, r = small(b"\x20" * (width * height), "in_mask", mask=with_print(b"\0" * (width * height), ink=lambda v: 255))
    check("letters in a soft mask", got == [1200, 1200], (got, r))
    got, r = small(shades, "soft_mask", mask=shades)
    check("soft shades in a mask get less", got == [300, 300], (got, r))
    # red on a green that is as bright
    dots = with_print(b"\0" * (width * height), ink=lambda v: 1)
    got, r = small(b"".join(b"\xd7\x5c\x5c" if v else b"\x5a\x96\x5a" for v in dots), "colours", "/DeviceRGB")
    check("letters that only their colour shows", got == [1200], (got, r))
    # nobody can tell for certain whether rows or columns are the lines, so the smaller letters decide
    m = maker(1)
    m.add("c0", "<<>>", b"q 40.8 0 0 92.8 10 10 cm /I Do Q")
    m.add("p0", "<</Type/Page/Parent{pages}/MediaBox[0 0 200 200]/Contents{c0}/Resources<</XObject<</I{i}>>>>>>")
    m.add("i", "<</Type/XObject/Subtype/Image/Width 110/Height 250/BitsPerComponent 8/ColorSpace/DeviceGray/Filter/FlateDecode>>", base64.b85decode(NUMBERS))
    m.write(WORK / "numbers.pdf")
    r = run("compress", "numbers.pdf", "--dry-run", "--max-size", "500")
    least = int((re.search(rb"it still has (\d+)", r.stderr) or [0, 0])[1])
    r = run("compress", "numbers.pdf", "--dry-run", "--json", "--max-size", str(least + 300))
    check("a table of small numbers", least > 0 and r.returncode == 0 and "pictures_with_less_detail" not in json.loads(r.stdout), r)
    # a form with a box for each figure: the figures are no holes in the light rooms of the boxes
    side, tall = 280, 600
    form, boxes, rng = bytearray(b"\xff" * (side * tall)), zlib.decompress(base64.b85decode(BOXES)), random.Random(0)
    for row in range(8):
        for column in range(8):
            which = rng.randrange(3)
            for y in range(42):
                at = (20 + 70 * row + y) * side + 20 + 30 * column
                form[at:at + 30] = boxes[y * 90 + 30 * which:y * 90 + 30 * which + 30]
    m = maker(1)
    m.add("c0", "<<>>", b"q 67.2 0 0 144 10 10 cm /I Do Q")
    m.add("p0", "<</Type/Page/Parent{pages}/MediaBox[0 0 200 200]/Contents{c0}/Resources<</XObject<</I{i}>>>>>>")
    m.add("i", "<</Type/XObject/Subtype/Image/Width 280/Height 600/BitsPerComponent 8/ColorSpace/DeviceGray/Filter/FlateDecode>>", zlib.compress(bytes(max(a - (b & 7), 0) for a, b in zip(form, noise(len(form), 9))), 1))
    m.write(WORK / "form.pdf")
    r = run("compress", "form.pdf", "--dry-run", "--json", "--for", "screen")
    dense = json.loads(r.stdout).get("pictures_with_less_detail", {"pixels_per_inch": [300]})["pixels_per_inch"]
    check("figures in boxes", dense == [300, 300] or dense == [300], r)
    # nothing else on the page: figures of ten pixels fill one of the squares that are looked at
    for word, count in (("one figure", 10), ("two figures", 22)):
        lone = bytearray(shades)
        for y in range(10):
            for x in range(count):
                if page[(8 + y) * 400 + 12 + x] == 0x20:
                    lone[(680 + y) * width + 611 + x] = 0
        got, r = small(bytes(lone), "lone")
        check(f"{word} alone in soft shades", got == [1200], (got, r))
    # one number is a whole picture
    tiny = bytearray(b"\xe8" * (48 * 40))
    for y in range(12):
        tiny[(10 + y) * 48 + 8:(10 + y) * 48 + 38] = page[(8 + y) * 400 + 12:(8 + y) * 400 + 42]
    m = maker(1)
    m.add("c0", "<<>>", b"q 6 0 0 5 10 10 cm /I Do Q")
    m.add("p0", "<</Type/Page/Parent{pages}/MediaBox[0 0 200 200]/Contents{c0}/Resources<</XObject<</I{i}>>>>>>")
    m.add("i", "<</Type/XObject/Subtype/Image/Width 48/Height 40/BitsPerComponent 8/ColorSpace/DeviceGray>>", bytes(tiny))
    m.write(WORK / "tiny_one.pdf")
    d, r = compressed("tiny_one.pdf", "--for", "screen")
    check("a picture of one number", [s["Width"] for s in streams(d, Subtype="Image")] == [48], r)


def group_archive():
    """PDF/A stays what it is."""
    claim = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:Description pdfaid:part="1" pdfaid:conformance="B"/></x:xmpmeta>' + b" " * 400
    m = maker(1, "/Resources<</Font<<>>>>", "/Metadata{x}")
    m.add("x", "<</Type/Metadata/Subtype/XML>>", claim)
    m.write(WORK / "a1.pdf", version="1.4")
    d, r = compressed("a1.pdf")
    check("no object streams, metadata in the open", b"/ObjStm" not in d.bytes and claim in d.bytes and d.bytes.startswith(b"%PDF-1.4"), d.bytes[:20])


def group_pages():
    """A page that can be read in the source is in the new file as well, whatever damage has made of its object."""
    def file(page):
        body = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R 6 0 R]/Count 2>>", page, b"<</Length 34>>\nstream\nBT /F1 12 Tf 9 50 Td (one) Tj ET   \nendstream", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
                b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 99 99]/Contents 7 0 R/Resources<</Font<</F1 5 0 R>>>>>>", b"<</Length 31>>\nstream\nBT /F1 12 Tf 9 50 Td (two) Tj ET\nendstream"]
        return b"%PDF-1.4\n" + b"".join(b"%d 0 obj\n%s\nendobj\n" % (i, b) for i, b in enumerate(body, 1)) + b"%" + b"x" * 3000 + b"\ntrailer\n<</Size 8/Root 1 0 R>>\n"

    word = {"PDFBLOOD_PASSWORD": "four words for this"}
    rest = b"/Parent 2 0 R/MediaBox[0 0 99 99]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>"
    # the data of a stream behind the dictionary of a page, with and without the word that says what it is
    for name, page in (("whole", b"<</Type/Page%s>>" % rest), ("without a type", b"<<%s>>" % rest), ("with data", b"<</Type/Page%s/Length 5>>\nstream\nhello\nendstream" % rest), ("with data, without a type", b"<<%s/Length 5>>\nstream\nhello\nendstream" % rest)):
        (WORK / "p.pdf").write_bytes(file(page))
        before = run("text", "p.pdf")
        r = run("compress", "p.pdf", "-o", "s.pdf", "--force")
        after = run("text", "s.pdf")
        check(f"a page {name}", r.returncode in (0, 6) and before.stdout == after.stdout == b"one\n\x0ctwo\n", (r, before.stdout, after))
        d = Pdf((WORK / "s.pdf").read_bytes())
        first = d[d.get(d.trailer["Root"], "Pages", "Kids")[0]]
        check(f"a page {name}: a dictionary that says so", isinstance(first, dict) and not isinstance(first, Stream) and first["Type"] == "Page", first)
        for command, source, env in (("encrypt", "p.pdf", word), ("decrypt", "e-encrypt.pdf", word), ("compress", "e-encrypt.pdf", word)):
            r = run(command, source, "-o", f"e-{command}.pdf", "--force", **env)
            check(f"a page {name}: {command}", r.returncode in (0, 6) and run("text", f"e-{command}.pdf", **env).stdout == before.stdout, r)


def group_files():
    """Several files, and what cannot be done."""
    (WORK / "in").mkdir()
    for i in range(3):
        maker(i + 1, "/Resources<</Font<<>>>>").write(WORK / "in" / f"{i}.pdf")
    (WORK / "in" / "bad.pdf").write_bytes(b"%PDF-1.4 and nothing else")
    r = run("compress", "in", "-o", "out", "--json")
    j = json.loads(r.stdout)["files"]
    check("a directory", r.returncode == 6 and [f.get("pages") for f in j] == [1, 2, 3, None] and sorted(os.listdir(WORK / "out")) == ["0.pdf", "1.pdf", "2.pdf"], (r, j))
    run("encrypt", "in/2.pdf", "-o", "e.pdf", PDFBLOOD_PASSWORD="four words that fit")
    r = run("compress", "e.pdf", "-o", "o.pdf", PDFBLOOD_PASSWORD="four words that fit")
    check("an encrypted file stays so", r.returncode == 0 and b"opens with the password" in r.stderr and run("text", "o.pdf").returncode == 5 and b"page 1" in run("text", "o.pdf", PDFBLOOD_PASSWORD="four words that fit").stdout, r)
    r = run("compress", "e.pdf", "-o", "open.pdf", "--decrypt", PDFBLOOD_PASSWORD="four words that fit")
    check("but when told otherwise", r.returncode == 0 and "Encrypt" not in Pdf((WORK / "open.pdf").read_bytes()).trailer, r)
    small = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 9 9]>>endobj\n"
    at = len(small)
    small += b"xref\n0 4\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % small.index(b"%d 0 obj" % i) for i in (1, 2, 3)) + b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % at
    (WORK / "small.pdf").write_bytes(small)
    r = run("compress", "small.pdf", "-o", "small2.pdf")
    check("never larger", r.returncode == 0 and len((WORK / "small2.pdf").read_bytes()) <= len(small), r)
    for args, why in ((("--for", "web"), b"screen, print or archive"), (("--max-size", "x"), b"5MB"), (("--for", "archive", "--max-size", "1MB"), b"changes no picture"), (("--allow", "print"), b"is for encrypt"), (("--dry-run",), b"writes nothing")):
        r = run("compress", "small.pdf", "-o", "x.pdf", *args)
        check(f"{args}", r.returncode == 2 and why in r.stderr and not (WORK / "x.pdf").exists(), r)


def one_group(name):
    global WORK
    WORK = WORK / name
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    try:
        globals()["group_" + name]()
    except Exception:
        failures.append(name)
        traceback.print_exc()
    shutil.rmtree(WORK, ignore_errors=True)
    return len(failures)


if __name__ == "__main__":
    with multiprocessing.Pool(4, maxtasksperchild=1) as pool:
        failed = sum(pool.map(one_group, sys.argv[1:] or [k[6:] for k in globals() if k.startswith("group_")], chunksize=1))
    print("compress tests: " + (f"{failed} failed" if failed else "all good"))
    sys.exit(1 if failed else 0)
