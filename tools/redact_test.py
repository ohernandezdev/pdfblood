#!/usr/bin/env python3
"""End-to-end tests of redact on PDFs built here, with invented names and numbers.

A document hides a name and a number in every place that is known. After redact they are looked for in all objects, streams and
bytes, read with the strict reader of pdf_reader.py. Its twin has another name and number, longer and with other letters,
and has to give the same file to the last byte: then nothing in it tells anything of what was removed. Run from the root of
the repository after building ./pdfblood; words choose groups, such as `twins places`, and --jobs says how many run beside each other."""

import base64
import json
import math
import pathlib
import os
import random
import re
import struct
import subprocess
import sys
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from groups import main  # noqa: E402
from pdf_reader import Pdf, Ref  # noqa: E402
from processes import BIN, ROOT, MADE, ran, spent  # noqa: E402

WORK = MADE / "redact"
failures = []
checks = 0
LONG = ("test_many_covers", "test_too_many_covers", "test_exported_names", "test_covers", "test_broken_texts", "test_covers_together")
A = ("Jane Roe", "123-45-6789")
B = ("Maximilian Featherstonehaugh", "987-65-4321")
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 -.,:"


def check(name, good, why=""):
    global checks
    checks += 1
    if not good:
        failures.append(name)
        print(f"FAIL {name}: {why}")


def run(*args, stdin=None):
    return ran(args, stdin, folder=WORK)


class Maker:
    """Builds a PDF object by object; `{name}` in a body stands for a reference to the object of that name."""

    def __init__(self):
        self.names, self.bodies = {}, {}

    def ref(self, name):
        return self.names.setdefault(name, len(self.names) + 1)

    def add(self, name, body, data=None):
        self.ref(name)
        self.bodies[name] = (body, data)
        return self

    def write(self, file, trailer="", before=b"", after=b""):
        fill = lambda text: re.sub(r"\{(\w+)\}", lambda m: f" {self.ref(m[1])} 0 R ", text).encode("latin1")
        done, out, where = {}, bytearray(b"%PDF-1.7\n" + before), {}
        while len(done) < len(self.bodies):
            for name in list(self.bodies):
                if name not in done:
                    done[name] = fill(self.bodies[name][0])
        for name, body in done.items():
            data = self.bodies[name][1]
            where[self.names[name]] = len(out)
            out += b"%d 0 obj\n" % self.names[name]
            out += body if data is None else body[:-2] + b"/Length %d>>\nstream\n%s\nendstream" % (len(data), data)
            out += b"\nendobj\n"
        start, size = len(out), len(self.names) + 1
        out += b"xref\n0 %d\n0000000000 65535 f \n" % size
        for n in range(1, size):
            out += b"%010d 00000 n \n" % where[n] if n in where else b"0000000000 00000 f \n"
        out += b"trailer\n" + fill(f"<</Size {size}/Root {{root}}{trailer}>>") + b"\nstartxref\n%d\n%%%%EOF\n" % start + after
        (WORK / file).write_bytes(out)
        return file


def wide(text):
    return "<" + (b"\xfe\xff" + text.encode("utf-16-be")).hex() + ">"


def letter_width(c):
    """As in a face that everybody knows: redact does not believe a font whose widths do not go with its letters."""
    return HELVETICA.get(c, 556)


def widths(first, text):
    return " ".join(str(letter_width(c)) for c in text)


def truetype(glyphs, codes=None):
    """A TrueType file with a drawing of its own for each letter of `glyphs`, numbered from 1; `codes` is its map for (1,0)."""
    def drawing(c):
        n, points = ord(c), []
        for k in range(3 + n % 5):
            points.append(((n * 7 + 131 * k) % 600, (n * 13 + 97 * k * k) % 700))
        xs, ys = zip(*points)
        d = struct.pack(">hhhhh", 1, min(xs), min(ys), max(xs), max(ys)) + struct.pack(">HH", len(points) - 1, 0) + b"\1" * len(points)
        for v in (xs, ys):
            last = 0
            for p in v:
                d += struct.pack(">h", p - last)
                last = p
        return d + b"\0" * (-len(d) % 4)
    outlines = [b""] + [drawing(c) if c != " " else b"" for c in glyphs]
    places = [0]
    for o in outlines:
        places.append(places[-1] + len(o))
    n = len(outlines)
    points = max([3 + ord(c) % 5 for c in glyphs if c != " "] or [0])
    tables = {
        b"glyf": b"".join(outlines), b"loca": struct.pack(f">{n + 1}I", *places), b"hmtx": b"".join(struct.pack(">Hh", 500 if i == 0 else 300 + 37 * (ord(glyphs[i - 1]) % 11), 0) for i in range(n)),
        b"head": struct.pack(">IIIIHHQQhhhhHHhhh", 0x10000, 0, 0, 0x5F0F3CF5, 3, 1000, 0, 0, 0, 0, 700, 700, 0, 8, 2, 1, 0), b"hhea": struct.pack(">IhhhHhhhhhhhhhhhH", 0x10000, 800, -200, 0, 1000, 0, 0, 700, 1, 0, 0, 0, 0, 0, 0, 0, n),
        b"maxp": struct.pack(">IHHHHHHHHHHHHHH", 0x10000, n, points, 1, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0)}
    if codes:
        table = [0] * 256
        for code, glyph in codes.items():
            table[code] = glyph
        tables[b"cmap"] = struct.pack(">HHHHI", 0, 1, 1, 0, 12) + struct.pack(">HHHHH", 6, 522, 0, 0, 256) + struct.pack(">256H", *table)
    out, at = struct.pack(">IHHHH", 0x10000, len(tables), 0, 0, 0), 12 + 16 * len(tables)
    for name, d in sorted(tables.items()):
        out += name + struct.pack(">III", 0, at, len(d))
        at += len(d) + -len(d) % 4
    return out + b"".join(d + b"\0" * (-len(d) % 4) for _, d in sorted(tables.items()))


def to_unicode(pairs, digits):
    lines = "\n".join(f"<{code:0{digits}x}> <{c.encode('utf-16-be').hex()}>" for code, c in pairs)
    return f"/CIDInit/ProcSet findresource begin 12 dict begin begincmap /CMapName/X def /CMapType 2 def 1 begincodespacerange <{'0' * digits}> <{'f' * digits}> endcodespacerange\n{len(pairs)} beginbfchar\n{lines}\nendbfchar\nendcmap end end".encode()


class Subset:
    """A font as programs embed it: letters are numbered in the order in which the text uses them."""

    def __init__(self, m, name, composite):
        self.m, self.name, self.composite, self.letters = m, name, composite, []

    def show(self, text):
        for c in text:
            if c not in self.letters:
                self.letters.append(c)
        return "<" + "".join(f"{self.letters.index(c) + 1:0{4 if self.composite else 2}x}" for c in text) + ">"

    def width(self, text, size):
        return sum(letter_width(c) for c in text) * size / 1000

    def finish(self):
        m, n, text = self.m, self.name, "".join(self.letters)
        pairs = [(i + 1, c) for i, c in enumerate(text)]
        m.add(f"{n}file", f"<</Length1 1>>", truetype(text, None if self.composite else {i: i for i, _ in pairs}))
        m.add(f"{n}desc", f"<</Type/FontDescriptor/FontName/{'ABCDEF'[len(text) % 6] * 6}+Test/Flags 4/FontBBox[0 -200 700 {700 + len(text)}]/Ascent 800/Descent -200/CapHeight 700/StemV 80/ItalicAngle 0/MaxWidth {len(text)}/FontFile2 {{{n}file}}>>")
        m.add(f"{n}map", "<<>>", to_unicode(pairs, 4 if self.composite else 2))
        if self.composite:
            m.add(n, f"<</Type/Font/Subtype/Type0/BaseFont/ABCDEF+Test/Encoding/Identity-H/ToUnicode {{{n}map}}/DescendantFonts[<</Type/Font/Subtype/CIDFontType2/BaseFont/ABCDEF+Test/CIDToGIDMap/Identity/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/FontDescriptor {{{n}desc}}/W[1[{widths(1, text)}]]>>]>>")
        else:
            m.add(n, f"<</Type/Font/Subtype/TrueType/BaseFont/ABCDEF+Test/FirstChar 1/LastChar {len(text)}/Widths[{widths(1, text)}]/ToUnicode {{{n}map}}/FontDescriptor {{{n}desc}}>>")


HELVETICA = dict(zip(" ,-.:0123456789", [278, 278, 333, 278, 278] + [556] * 10))
for letters, w in {"abdeghnopqu": 556, "cksvxyz": 500, "fijlt": 222, "r": 333, "m": 833, "w": 722, "ABEKPSVXY": 667, "CDHNRU": 722, "FTZ": 611, "GOQ": 778, "I": 278, "J": 500, "L": 556, "M": 833, "W": 944}.items():
    HELVETICA.update(dict.fromkeys(letters, w))
HELVETICA["f"] = HELVETICA["t"] = HELVETICA["/"] = 278


def helvetica(text, size):
    return sum(HELVETICA[c] for c in text) * size / 1000


def page_doc(content, fonts="", more="", catalog="", resources=""):
    m = Maker()
    m.add("root", f"<</Type/Catalog/Pages {{tree}}{catalog}>>")
    m.add("tree", "<</Type/Pages/Count 1/Kids[{page}]>>")
    m.add("page", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{content}}/Resources<</Font<</H {{helv}}{fonts}>>{resources}>>{more}>>")
    m.add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
    m.add("content", "<<>>", content.encode("latin1"))
    return m


# ---- Documents, each from a name and a number ----

def plain_lines(name, number):
    """Lines as programs set them: what follows a name begins where that ends, on the left, in the middle and on the right."""
    size, out = 12, []
    def text(x, y, t):
        out.append(f"BT /H {size} Tf 1 0 0 1 {x:.3f} {y} Tm ({t}) Tj ET")
    text(72, 700, f"Dear {name}, thank you for your letter.")
    text(72, 680, "A line with nothing to hide begins at the margin.")
    text(306 - helvetica(f"In re {name}", size) / 2, 650, f"In re {name}")
    text(540 - helvetica(name, size), 620, name)
    text(540 - helvetica("a right edge", size), 600, "a right edge")
    # each word placed by itself
    x = 72
    for word in ["Ms.", *name.split(), "was", "here."]:
        text(x, 570, word)
        x += helvetica(word + " ", size)
    # justified: the blanks take up what is left of the line
    words = f"The account {number} of {name} was closed by the bank".split()
    gap = (468 - sum(helvetica(w, size) for w in words)) / (len(words) - 1) - helvetica(" ", size)
    out.append(f"BT /H {size} Tf {gap:.4f} Tw 72 540 Td ({' '.join(words)}) Tj ET 0 Tw")
    text(72, 525, "This line is as wide as the one above it, or nearly so it seems")
    # moved by numbers, as Word does it, with an error that is handed on from letter to letter
    pieces, error = [], 0
    for c in f"Paid by {name} in cash":
        error = (error * 7 + HELVETICA[c]) % 13
        pieces.append(f"({c}) {error - 6}")
    out.append(f"BT /H {size} Tf 72 500 Td [{' '.join(pieces)}] TJ 0 -20 Td (below it) Tj ET")
    # an underline and a shade as wide as the name, and a rule under what follows
    a, b = helvetica("Signed ", size), helvetica(name, size)
    text(72, 450, f"Signed {name} today")
    out.append(f"{72 + a:.3f} 448 {b:.3f} 0.6 re f 1 1 0 rg {72 + a:.3f} 446 {b:.3f} 14 re f 0 g")
    out.append(f"{72 + a + b + helvetica(' ', size):.3f} 448 m {72 + a + b + helvetica(' today', size):.3f} 448 l S")
    return page_doc("\n".join(out))


def subset_fonts(name, number, composite):
    m = page_doc("", fonts="/S {sub}")
    f, out, x = Subset(m, "sub", composite), [], 72
    out.append(f"BT /S 12 Tf 72 700 Td {f.show('Name: ')} Tj {f.show(name)} Tj {f.show(', born here.')} Tj ET")
    out.append(f"BT /S 12 Tf 72 680 Td {f.show(f'No. {number} is on file. Quick zebras vex.')} Tj ET")
    m.add("content", "<<>>", "\n".join(out).encode())
    f.finish()
    return m


def drawn_font(name, number):
    """A font whose letters are drawings, numbered as they come."""
    text, codes = f"To {name} we owe thanks. {number} end", []
    for c in text:
        if c not in codes:
            codes.append(c)
    shown = "".join(f"{codes.index(c) + 1:02x}" for c in text)
    m = page_doc(f"BT /D 1 Tf 12 0 0 12 72 700 Tm <{shown}> Tj ET", fonts="/D {drawn}")
    for i, c in enumerate(codes):
        w = letter_width(c)
        m.add(f"g{i}", "<<>>", (f"{w} 0 0 0 {w} 700 d1 " + ("" if c == " " else f"{ord(c) % 90} 0 {w // 2} {ord(c) * 5} re f")).encode())
    names = " ".join(f"/a{i}" for i in range(len(codes)))
    m.add("drawnmap", "<<>>", to_unicode([(i + 1, c) for i, c in enumerate(codes)], 2))
    m.add("drawn", f"<</Type/Font/Subtype/Type3/FontBBox[0 0 700 {700 + len(codes)}]/FontMatrix[0.001 0 0 0.001 0 0]/FirstChar 1/LastChar {len(codes)}/Widths[{' '.join(str(letter_width(c)) for c in codes)}]"
          f"/Encoding<</Type/Encoding/Differences[1 {names}]>>/CharProcs<<{' '.join(f'/a{i} {{g{i}}}' for i in range(len(codes)))}>>/Resources<<>>/ToUnicode {{drawnmap}}>>")
    return m


def everywhere(name, number):
    """The name and the number in every place of a file that is known."""
    first, last = name.split()
    under = name.replace(" ", "_")
    picture = bytes(range(256)) * 2
    icc = bytearray(400)
    icc[36:40] = b"acsp"
    icc[128:132] = struct.pack(">I", 1)
    icc[132:144] = b"desc" + struct.pack(">II", 144, 200)
    said = f"Made for {name}".encode()
    icc[144:156 + len(said)] = b"desc\0\0\0\0" + struct.pack(">I", 100) + said
    m = page_doc(
        f"% {name}\n/Span <</ActualText ({name})>> BDC BT /H 12 Tf 72 730 Td (Visible as this) Tj ET EMC\n"
        f"/P <</MCID 0/Who ({name})>> BDC BT /H 12 Tf 72 700 Td (Seen {name} there) Tj ET EMC /Tag <</Alt ({number})>> DP\n"
        f"BT /H 12 Tf 3 Tr 72 680 Td (Unseen {name} there) Tj ET\n"
        f"/OC /L BDC BT /H 12 Tf 0 Tr 72 660 Td (Layer {number} there) Tj ET EMC\n"
        f"q 0 0 1 1 re W n BT /H 12 Tf 72 640 Td (Clipped {name} there) Tj ET Q\n"
        f"BT /H 12 Tf 900 640 Td (Outside {name}) Tj ET\n"
        f"/Fm Do q 1 0 0 1 0 -20 cm /Fm Do Q\n/Pattern cs /Pt scn 0 0 60 60 re f\n/Gs gs 0 0 5 5 re f\n"
        f"q 90 0 0 40 300 700 cm /Im Do Q /Cs cs 0.5 scn 100 100 9 9 re f\n"
        f"BT /H 12 Tf 0 1 -1 0 500 100 Tm (Upright {name} there) Tj ET\n"
        f"BT /H 12 Tf 72 420 Td ({first}) Tj 0 -14 Td ({last} on two lines) Tj ET\n"
        f"BT /H 12 Tf 72 380 Td ({number[:6]}) Tj 0 -14 Td ({number[6:]} too) Tj ET\n"
        f"BT /H 12 Tf 72 340 Td ({' '.join(number)} apart) Tj ET\n"
        f"BT /H 12 Tf 72 320 Td ({name.upper()} IN CAPITALS) Tj ET\n"
        f"BT /H 12 Tf 72 300 Td (Twice {name} there) Tj ET BT /H 12 Tf 72.3 300 Td (Twice {name} there) Tj ET\n"
        f"BT /{under} 12 Tf 72 280 Td (In a hand) Tj ET\n",
        fonts="/" + under + " {hand}",
        more=f"/Annots[{{note}}{{pop}}{{link}}{{jump}}{{field1}}{{field2}}{{file}}{{mark}}{{sign}}]/PieceInfo<</App<</Private({name})>>>>/Metadata {{xmp}}/Thumb {{thumb}}/AA<</O<</S/JavaScript/JS(alert\\('{name}'\\))>>>>/Tabs/S/StructParents 0/{under} 1",
        catalog=f"/Outlines {{marks}}/Names<</Dests<</Names[({name}) [{{page}}/Fit]]>>/EmbeddedFiles<</Names[({name}.txt) {{spec}}]>>/JavaScript<</Names[(x) <</S/JavaScript/JS(var who='{name}')>>]>>>>/AcroForm {{form}}/Metadata {{xmp}}"
                f"/StructTreeRoot {{tags}}/MarkInfo<</Marked true>>/PageLabels<</Nums[0 <</P({name} )/S/D>>]>>/OCProperties<</OCGs[{{layer}}]/D<</OFF[{{layer}}]/Order[({name}) {{layer}}]>>>>"
                f"/OutputIntents[<</Type/OutputIntent/S/GTS_PDFA1/OutputConditionIdentifier({name})/Info({name})/DestOutputProfile {{icc}}>>]/Lang(en-US)/URI<</Base(http://x.org/{under})>>",
        resources="/XObject<</Fm {fm}/Im {im}>>/Pattern<</Pt {pt}>>/ExtGState<</Gs {gs}>>/Properties<</L {layer}>>/ColorSpace<</Cs [/Separation/Ink#20" + under + "/DeviceGray {fn}]>>")
    m.add("hand", f"<</Type/Font/Subtype/TrueType/BaseFont/{name.replace(' ', '')}-Bold/Encoding/WinAnsiEncoding/FontDescriptor {{handdesc}}/FirstChar 32/LastChar 122/Widths[{'500 ' * 91}]>>")
    m.add("handdesc", f"<</Type/FontDescriptor/FontName/{name.replace(' ', '')}-Bold/FontFamily({name})/Flags 32/FontBBox[0 -200 900 800]/Ascent 800/Descent -200/CapHeight 700/StemV 80/ItalicAngle 0>>")
    m.add("fn", "<</FunctionType 2/Domain[0 1]/C0[1]/C1[0]/N 1>>")
    m.add("layer", f"<</Type/OCG/Name({name} layer)/Usage<</CreatorInfo<</Creator({name})>>>>>>")
    m.add("fm", f"<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<</Font<</H {{helv}}>>>>/LastModified(D:20200101)/PieceInfo<</X<</Private({number})>>>>>>", f"BT /H 12 Tf 72 600 Td (Form {name} there) Tj ET".encode())
    m.add("pt", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 60 60]/XStep 60/YStep 60/Resources<</Font<</H {helv}>>>>>>", f"BT /H 6 Tf 0 20 Td ({name}) Tj ET 1 1 3 3 re f".encode())
    m.add("gs", "<</Type/ExtGState/SMask<</S/Luminosity/G {mask}>>>>")
    m.add("mask", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Group<</S/Transparency/CS/DeviceGray>>/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 10 10 Td ({name}) Tj ET 1 g 0 0 9 9 re f".encode())
    m.add("im", f"<</Type/XObject/Subtype/Image/Width 32/Height 16/BitsPerComponent 8/ColorSpace[/ICCBased {{icc}}]/Metadata {{xmp}}/Name/{under}/Alternates[<</Image {{thumb}}>>]>>", picture)
    m.add("icc", "<</N 1/Alternate/DeviceGray>>", bytes(icc))
    m.add("thumb", "<</Width 32/Height 16/BitsPerComponent 8/ColorSpace/DeviceGray>>", (name.encode() * 64)[:512])
    m.add("xmp", "<</Type/Metadata/Subtype/XML>>", f"<x:xmpmeta><dc:creator>{name}</dc:creator><id>{number}</id></x:xmpmeta>".encode())
    m.add("note", f"<</Type/Annot/Subtype/Text/Rect[500 500 520 520]/Contents{wide('Ask ' + name)}/T({name})/Subj(About {name})/RC(<p>{name}</p>)/NM({under})/M(D:20210101)/Popup {{pop}}>>")
    m.add("pop", f"<</Type/Annot/Subtype/Popup/Rect[0 0 9 9]/Parent {{note}}/Contents({name})>>")
    m.add("link", f"<</Type/Annot/Subtype/Link/Rect[300 300 320 320]/A<</S/URI/URI(https://x.org/?q={name.replace(' ', '%20')})>>>>")
    m.add("jump", f"<</Type/Annot/Subtype/Link/Rect[530 300 550 320]/Dest({name})>>")
    m.add("mark", f"<</Type/Annot/Subtype/FreeText/Rect[300 200 500 220]/DA(/H 12 Tf)/Contents(Free {name})/AP<</N {{free}}>>>>")
    m.add("free", "<</Type/XObject/Subtype/Form/BBox[0 0 200 20]/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 2 5 Td (Free {name}) Tj ET".encode())
    m.add("file", "<</Type/Annot/Subtype/FileAttachment/Rect[1 1 9 9]/FS {spec}>>")
    m.add("spec", f"<</Type/Filespec/F({name}.txt)/UF{wide(name)}/Desc({number})/EF<</F {{attached}}>>>>")
    m.add("attached", "<</Type/EmbeddedFile>>", f"{name} {number}".encode())
    m.add("sign", f"<</Type/Annot/Subtype/Widget/FT/Sig/T(signature)/Rect[400 50 500 70]/V<</Type/Sig/Name({name})/Contents<{name.encode().hex()}>/ByteRange[0 1 2 3]>>>>")
    m.add("form", f"<</Fields[{{field1}}{{parent}}{{hidden}}{{sign}}]/DA(/H 0 Tf)/DR<</Font<</H {{helv}}>>>>/XFA({name})/CO[{{field1}}]>>")
    m.add("field1", f"<</Type/Annot/Subtype/Widget/FT/Tx/T(who)/TU(Of {name})/V({name})/DV({name})/MaxLen 60/Rect[72 200 272 220]/AP<</N {{look}}>>/MK<</CA({name})>>/AA<</K<</S/JavaScript/JS(//{name})>>>>>>")
    m.add("look", "<</Type/XObject/Subtype/Form/BBox[0 0 200 20]/Resources<</Font<</H {helv}>>>>>>", f"/Tx BMC BT /H 12 Tf 2 5 Td ({name}) Tj ET EMC".encode())
    m.add("parent", "<</T(group)/FT/Tx/Kids[{field2}]>>")
    m.add("field2", f"<</Type/Annot/Subtype/Widget/Parent {{parent}}/T(ssn)/V({number.replace('-', '')})/Rect[72 160 272 180]/Ff 16777216/MaxLen 9/AP<</N {{comb}}>>>>")
    comb = " ".join(f"1 0 0 1 {4 + 22 * i} 5 Tm ({c}) Tj" for i, c in enumerate(number.replace("-", "")))
    m.add("comb", "<</Type/XObject/Subtype/Form/BBox[0 0 200 20]/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf {comb} ET".encode())
    m.add("hidden", f"<</T(kept)/FT/Ch/Ff 131072/Opt[({name}) [(x) ({number})] (other)]/V({name})>>")
    m.add("marks", "<</Type/Outlines/First {mark1}/Last {mark2}/Count 2>>")
    m.add("mark1", f"<</Title(Talk with {name})/Parent {{marks}}/Next {{mark2}}/Dest({name})>>")
    m.add("mark2", f"<</Title{wide(number)}/Parent {{marks}}/Prev {{mark1}}/A<</S/URI/URI(http://x.org/{under})>>>>")
    m.add("tags", f"<</Type/StructTreeRoot/K<</S/P/Alt({name})/E({number})/ActualText({name})/T({name})/ID({under})/Pg {{page}}/K 0>>/RoleMap<</{under}/P>>>>")
    m.add("unused", f"<</Lost({name})/Digits <{number.encode().hex()}>>>")
    return m


DOCUMENTS = {
    "lines": plain_lines, "simple": lambda *a: subset_fonts(*a, False), "composite": lambda *a: subset_fonts(*a, True), "drawn": drawn_font, "everywhere": everywhere,
}


def objects(pdf):
    return [(num, pdf[Ref(num)]) for num in sorted(pdf.where)]


def forms_of(text):
    """A text in the ways in which a file can hold it."""
    plain = re.sub(r"[^0-9A-Za-z]", "", text)
    for t in {text, plain, text.replace(" ", "_"), text.replace(" ", "%20")}:
        for raw in (t.encode(), t.encode("utf-16-be"), t.encode("utf-16-le")):
            for way in (raw, raw[::-1]):
                yield way.lower()
                yield way.hex().encode()
    yield base64.b64encode(text.encode()).rstrip(b"=")[:-1].lower()


def bytes_of(file):
    """All bytes of a file, packed and unpacked, with every string and name of its objects."""
    data = (WORK / file).read_bytes()
    parts = [data]
    pdf = Pdf(data)
    for ref, value in objects(pdf):
        parts.append(repr(value).encode("latin1", "replace"))
        if hasattr(value, "data"):
            d = value.data()
            parts += [d, d.replace(b"\0", b"")]
            parts.append(b" ".join(bytes.fromhex(h.decode()) for h in re.findall(rb"<((?:[0-9a-fA-F]{2})+)>", d)))
    return b"\n".join(parts).lower()


def hunt(name, file, texts):
    data = bytes_of(file)
    for text in texts:
        for form in forms_of(text):
            check(f"{name}: nothing of it left", form not in data, f"{text!r} as {form[:60]!r}")
    shown = re.sub(r"[^0-9a-z]", "", run("text", file).stdout.decode().lower())
    for text in texts:
        check(f"{name}: not to be read", re.sub(r"[^0-9a-z]", "", text.lower()) not in shown, text)


def same_as_data(name, r):
    """Whatever is an error or a warning on standard error is in `look` too and the other way round, and the status 6 is never without a reason there."""
    got = json.loads(r.stdout)
    said = {(m[1].decode(), m[2].decode() if m[2] else None, m[3].decode("utf-8", "replace")) for m in re.finditer(rb"^pdfblood: (error|warning)(?:\[(\w+)\])?: (.*)$", r.stderr, re.M)}
    look = {(e["kind"], e["code"], e["text"]) for e in got["look"]}
    check(f"{name}: what is said is in look", said == look, (said ^ look))
    check(f"{name}: notes", {t for _, _, t in said} <= set(got["notes"]), said)
    check(f"{name}: places are counted", all(e.get("count", 0) >= len(e.get("boxes", ())) for e in got["look"]), got["look"])
    check(f"{name}: a reason for the status", (r.returncode == 6) == any(e["kind"] == "error" for e in got["look"]), r.stderr[-300:])


def redact(name, source, out, *args, status=0):
    r = run("redact", source, "-o", out, "--force", *args, *(() if "--json" in args else ("--json",)))
    check(f"{name}: status", r.returncode == status, (r.returncode, r.stderr[-300:]))
    if r.returncode in (0, 6):
        same_as_data(name, r)
    if r.returncode in (0, 6) and (WORK / out).exists():
        wrong = odd_operators((WORK / out).read_bytes())
        check(f"{name}: operators", not wrong, wrong[:3])
    return r


# how many numbers stand before an operator: some readers give up a page at one that has too few
NUMBERS = {"cm": 6, "re": 4, "m": 2, "l": 2, "c": 6, "v": 4, "y": 4, "w": 1, "g": 1, "G": 1, "rg": 3, "RG": 3, "k": 4, "K": 4, "Td": 2, "TD": 2, "Tm": 6, "Tc": 1, "Tw": 1, "Tz": 1, "TL": 1, "Ts": 1, "Tr": 1, "h": 0, "f": 0, "S": 0, "n": 0, "W": 0, "q": 0, "Q": 0, "BT": 0, "ET": 0, "EMC": 0}


def odd_operators(data):
    """Operators of the content that have not the numbers they need, and levels that are not closed."""
    wrong = []
    for _, v in objects(Pdf(data)):
        if hasattr(v, "data") and ("Length1" in v or v.get("Subtype") in ("Type1C", "CIDFontType0C", "OpenType")) and not v.data():
            wrong.append(("an empty font", dict(v)))
        if not hasattr(v, "data") or v.get("Subtype") not in (None, "Form") or "Length1" in v or "FunctionType" in v or v.get("Type") in ("ObjStm", "XRef", "Metadata", "CMap"):
            continue
        d = v.data()
        if not re.search(rb"(^|\s)(q|BT|re|Do|cm)\s", d) or b"begincmap" in d:
            continue
        have, levels, texts = 0, 0, 0
        for t in re.finditer(rb"\((?:[^()\\]|\\.|\((?:[^()\\]|\\.)*\))*\)|<<.*?>>|<[0-9a-fA-F\s]*>|\[[^\]]*\]|/[^\s/<>\[\]()]*|[-+.\d]+|[A-Za-z'\"*]+[01*]?", d, re.S):
            t = t[0].decode("latin1")
            if re.fullmatch(r"[-+]?\d*\.?\d*", t):
                have += 1
            elif t[0] in "(</[":
                continue
            else:
                if NUMBERS.get(t, have) != have:
                    wrong.append((t, have, d[:60]))
                levels += (t == "q") - (t == "Q")
                texts += (t == "BT") - (t == "ET")
                if levels < 0 or texts not in (0, 1):
                    wrong.append((t, "level", d[:60]))
                have = 0
        if levels or texts:
            wrong.append(("end", levels, texts))
    return wrong


def test_places():
    for name, build in DOCUMENTS.items():
        build(*A).write(f"{name}.pdf")
        (WORK / "wanted.txt").write_text("\n".join(A))
        r = redact(name, f"{name}.pdf", f"{name}.out.pdf", "--text-file", "wanted.txt")
        hunt(name, f"{name}.out.pdf", A)
        for word in (*A, *A[0].split(), A[1].replace("-", "")):
            check(f"{name}: no value in a message", word.lower().encode() not in (r.stdout + r.stderr).lower(), word)


def test_twins():
    """Another name, longer and with other letters, and the same file."""
    for name, build in DOCUMENTS.items():
        for look in ([], ["--mark", "label"]):
            made = []
            for i, values in enumerate((A, B)):
                build(*values).write(f"twin{i}.pdf")
                redact(f"twins of {name}", f"twin{i}.pdf", f"twin{i}.out.pdf", "--text", values[0], "--text", values[1], *look)
                made.append((WORK / f"twin{i}.out.pdf").read_bytes())
            if made[0] != made[1]:
                a, b = (Pdf(d) for d in made)
                a, b = ({ref: (repr(v), v.data() if hasattr(v, "data") else b"") for ref, v in objects(p)} for p in (a, b))
                differs = []
                for k in sorted(set(a) | set(b)):
                    one, other = ([p.get(k, ("", b""))[0], *p.get(k, ("", b""))[1].decode("latin1").split("\n")] for p in (a, b))
                    differs += [(k, x, y) for x, y in zip(one, other) if x != y]
                check(f"twins of {name} {look}", False, str(differs[:6])[:700])


def test_beside():
    """What stands beside a name in a line, with names of eight widths: the new files are the same, or the width is said."""
    wide = lambda t, size=12: sum({**dict.fromkeys("ijl", 222), **dict.fromkeys(" ft.,", 278), "r": 333, **dict.fromkeys("cksvxyzJ", 500), **dict.fromkeys("mM", 833), "w": 722, "W": 944, **dict.fromkeys("ABEKPSVXY", 667), **dict.fromkeys("CDHNRU", 722), **dict.fromkeys("GOQ", 778), **dict.fromkeys("FTZ", 611), "I": 278, "L": 556}.get(c, 556) for c in t) * size / 1000
    front, behind = "Patient ", " was seen by the clinic."
    show = lambda x, t, y=700: f"BT /H 12 Tf 1 0 0 1 {x:.2f} {y} Tm ({t}) Tj ET "
    note = lambda kind, x, w: f"/Annots[<</Type/Annot/Subtype/{kind}/Rect[{x:.2f} 700 {x + w:.2f} 714]>>]"
    def line(name, kind):
        x0 = 306 - wide(front + name + behind) / 2 if "centred" in kind else 72
        a = x0 + wide(front)
        b = a + wide(name)
        end = b + wide(behind)
        text, more = show(x0, front) + show(a, name) + show(b, behind), ""
        if kind == "a blank by itself":
            text += show(end, " ")
        elif kind == "a field":
            more = note("Widget/FT/Tx/T(f)", end + 3, 60)
        elif kind == "a long field":
            more = note("Widget/FT/Tx/T(f)", end + 3, 160)
        elif kind == "a note":
            more = note("Text", end, 16)
        elif kind == "a clip":
            text = show(x0, front) + show(a, name) + f"q {b:.2f} 697 {end - b:.2f} 15 re W n {show(b, behind)}Q "
        elif "a frame" in kind:
            text += f".5 w {a - 1:.2f} 697 {b - a + 2:.2f} 16 re S "
            more = note("Widget/FT/Tx/T(f)", end + 3, 60) if "field" in kind else ""
        elif kind == "dots":
            n = int((500 - end) / 3.336)
            text += show(500 - n * 3.336, "." * n) + show(505, "7")
        elif kind == "a shade of its own origin":
            text = show(x0, front) + show(a, name) + f"q 1 0 0 1 {b:.2f} 700 cm .9 g 0 -3 {end - b:.2f} 15 re f Q 0 g " + show(b, behind)
        elif kind == "a mirrored shade":
            text = show(x0, front) + show(a, name) + f"q 1 0 0 -1 {b:.2f} 710 cm .9 g 0 0 {end - b:.2f} 13 re f Q 0 g " + show(b, behind)
        elif "rule under all" in kind:
            text += f".5 w 72 696 m {end + 2 * ('longer' in kind):.2f} 696 l S "
        elif kind == "stretched blanks":
            gap = (468 - wide(front + name + behind)) / (front + name + behind).count(" ")
            text = f"BT /H 12 Tf {gap:.4f} Tw 72 700 Td ({front}{name}{behind}) Tj ET 0 Tw " + show(72, "The clinic wrote to the family and asked for the forms that were missing, and", 714)
        elif kind == "cells as wide as it":
            text = show(72, name) + show(78 + wide(name), "Monday") + f".5 w 69 696 {wide(name) + 6:.2f} 18 re S {75 + wide(name):.2f} 696 60 18 re S "
        elif kind == "at the right margin":
            text = show(540 - wide(name), name)
        elif kind == "on its side":
            text = "q 0 1 -1 0 700 0 cm " + text + f"{end + 2:.2f} 700 8 8 re f Q "
        return page_doc(text + show(72, "Clinic record of the year, page one", 760) + show(72, "Closed in March.", 600), more=more)
    names = ("Ann Lee", "Jane Roe", "Mamie Wommack", "Quincy Fox", "Bill Till", "Gwendolyn Maxwell", "Oscar Zelaya", "Jim Ivy")
    # (what stands there, whether it has to go along so that nothing is to be said)
    for kind, clean in (("nothing", 1), ("a blank by itself", 1), ("a field", 1), ("a long field", 1), ("a note", 1), ("a clip", 1), ("a frame", 1), ("a frame, centred", 1), ("a frame and a field", 1), ("dots", 1), ("a shade of its own origin", 1), ("a mirrored shade", 1),
                        ("a rule under all, centred", 0), ("a longer rule under all, centred", 0), ("stretched blanks", 0), ("cells as wide as it", 0), ("at the right margin", 1), ("on its side", 0)):
        made, said = set(), []
        for name in names:
            line(name, kind).write("beside.pdf")
            r = redact(f"beside: {kind}", "beside.pdf", "beside.out.pdf", "--text", name)
            made.add((WORK / "beside.out.pdf").read_bytes())
            said.append(b"tells how wide" in r.stderr or b"lines still end" in r.stderr)
        check(f"beside: {kind}", len(made) == 1 or not clean and all(said), (len(made), said))


def test_older():
    """What an update left behind, and what stands between the objects."""
    m = page_doc(f"BT /H 12 Tf 72 700 Td (Now clean) Tj ET")
    m.write("older.pdf", before=f"% {A[0]}\n".encode(), after=f"\n% {A[0]}\n".encode())
    data = (WORK / "older.pdf").read_bytes()
    start = int(re.findall(rb"startxref\n(\d+)", data)[-1])
    old = page_doc(f"BT /H 12 Tf 72 700 Td (Then {A[0]}) Tj ET")
    old.write("old.pdf")
    base = (WORK / "old.pdf").read_bytes()
    num = old.names["content"]
    new = b"%d 0 obj\n<</Length 42>>\nstream\nBT /H 12 Tf 72 700 Td (Now quite clean) Tj ET\nendstream\nendobj\n" % num
    at = len(base)
    first = int(re.findall(rb"startxref\n(\d+)", base)[-1])
    base += new
    base += b"xref\n%d 1\n%010d 00000 n \ntrailer\n<</Size %d/Root 1 0 R/Prev %d>>\nstartxref\n%d\n%%%%EOF\n" % (num, at, len(old.names) + 1, first, at + len(new))
    (WORK / "updated.pdf").write_bytes(base)
    check("older: start", start > 0)
    for file in ("older.pdf", "updated.pdf"):
        redact(file, file, "x.out.pdf", "--text", A[0])
        hunt(file, "x.out.pdf", A[:1])


def test_area():
    """A box takes all that is in it: letters, drawings and pixels, and nothing beside it."""
    rows = b"".join(bytes(((x * 7 + y * 13) % 200 + 20) for x in range(100)) for y in range(50))
    m = page_doc("BT /H 12 Tf 72 700 Td (Keep this) Tj 100 0 Td (Secret) Tj 100 0 Td (and this) Tj ET\n"
                 "175 690 m 180 705 190 680 200 700 c S 10 10 m 20 20 30 5 40 10 c S q 200 0 0 100 100 400 cm /Im Do Q\n70 695 400 0.5 re f",
                 resources="/XObject<</Im {im}>>")
    m.add("im", "<</Type/XObject/Subtype/Image/Width 100/Height 50/BitsPerComponent 8/ColorSpace/DeviceGray>>", rows)
    m.write("area.pdf")
    # the picture lies from 292 to 392 down the page
    redact("area", "area.pdf", "area.out.pdf", "--area", "1:165,75,240,105", "--area", "1:140,312,200,352")
    text = run("text", "area.out.pdf").stdout.decode()
    check("area: text", "Keep this" in text and "and this" in text and "Secret" not in text, text)
    pdf = Pdf((WORK / "area.out.pdf").read_bytes())
    streams = [v for _, v in objects(pdf) if hasattr(v, "data")]
    content = next(v.data() for v in streams if b"Keep this" in v.data())
    check("area: the curve in it is gone, the other stays", b"180 705" not in content and b"20 20 30 5" in content, content)
    check("area: a rule that reaches past it stays", b"70 695 400 0.5 re" in content, content)
    image = next(v for v in streams if v.get("Subtype") == "Image")
    raw = image.data()
    pixels = [raw[y * 101 + 1:y * 101 + 101] for y in range(50)] if len(raw) == 50 * 101 else [raw[y * 100:y * 100 + 100] for y in range(50)]
    if len(raw) == 50 * 101:
        # rows are differences to those above and before
        above, plain = bytes(100), []
        for y in range(50):
            kind, row, out = raw[y * 101], pixels[y], bytearray()
            for x in range(100):
                left, up, corner = out[x - 1] if x else 0, above[x], above[x - 1] if x else 0
                p = left + up - corner
                paeth = min((abs(p - left), 0, left), (abs(p - up), 1, up), (abs(p - corner), 2, corner))[2]
                out.append((row[x] + {0: 0, 1: left, 2: up, 4: paeth}[kind]) & 255)
            above = bytes(out)
            plain.append(above)
        pixels = plain
    hole = {pixels[y][x] for y in range(10, 30) for x in range(20, 50)}
    check("area: the pixels are gone", len(hole) == 1, hole)
    same = all(pixels[y][x] == rows[y * 100 + x] for y in range(50) for x in range(100) if not (7 <= y <= 32 and 17 <= x <= 53))
    check("area: the others stay", same)
    r = run("redact", "area.pdf", "--area", "1:100,100,50,120", "-o", "y.pdf")
    check("area: corners the wrong way round", r.returncode == 2 and b"--area takes" in r.stderr, r.stderr)
    r = run("redact", "area.pdf", "--area", "9:1,1,50,120", "-o", "y.pdf")
    check("area: no such page", r.returncode == 2, r.stderr)


def box_field(m, name, x, y, w, text, size=12, more="", kind="Widget/FT/Tx", drawn=True, key="V"):
    """A field or note with a drawing of its own; `y` is its lower edge."""
    m.add(name, f"<</Type/Annot/Subtype/{kind}/{key}({text})/DA(/H {size} Tf)/Rect[{x} {y} {x + w} {y + 20}]{more}{f'/AP<</N {{look_{name}}}>>' if drawn else ''}>>")
    if drawn:
        m.add(f"look_{name}", f"<</Type/XObject/Subtype/Form/BBox[0 0 {w} 20]/Resources<</Font<</H {{helv}}>>>>>>", f"BT /H {size} Tf 2 5 Td ({text}) Tj ET".encode())


def test_spread():
    """A number of which each field or note holds a part: no part of it stays, neither drawn nor in a value."""
    parts = A[1].split("-")
    for kind, key in (("Widget/FT/Tx", "V"), ("FreeText", "Contents")):
        for drawn in (True, False):
            m = page_doc("BT /H 12 Tf 72 745 Td (Social Security Number) Tj ET", more="/Annots[{a}{b}{c}{d}]", catalog="/AcroForm<</Fields[{a}{b}{c}{d}]/DA(/H 0 Tf)/DR<</Font<</H {helv}>>>>>>" if key == "V" else "")
            x = 72
            for name, part in zip("abc", parts):
                box_field(m, name, x, 720, 12 + 8 * len(part), part, kind=kind, key=key, drawn=drawn, more=f"/T(part {name})" + (f"/DV({part})" if key == "V" else ""))
                x += 18 + 8 * len(part)
            box_field(m, "d", 72, 640, 200, "Stays here", kind=kind, key=key, drawn=drawn, more="/T(other)")
            m.write("spread.pdf")
            for how in (["--types", "ssn"], ["--text", A[1]]):
                name = f"spread {kind} {'drawn' if drawn else 'not drawn'} {how[0]}"
                r = redact(name, "spread.pdf", "spread.out.pdf", *how)
                data = bytes_of("spread.out.pdf") if (WORK / "spread.out.pdf").exists() else b""
                for part in parts:
                    check(name, data and f"({part})".encode() not in data, part)
                check(f"{name}: the other stays", b"(stays here)" in data)
                check(f"{name}: it was found", b"nowhere" not in r.stderr, r.stderr)
                (WORK / "spread.out.pdf").unlink(missing_ok=True)
    # a choice: the one that is missing among the others would tell which it was
    m = page_doc("", more="/Annots[{a}{b}]", catalog="/AcroForm<</Fields[{a}{b}]/DA(/H 0 Tf)/DR<</Font<</H {helv}>>>>>>")
    box_field(m, "a", 72, 720, 60, "Jane", kind="Widget/FT/Ch/Ff 131072/TI 1", more="/T(first)/Opt[(Anna)(Jane)(Zoe)]")
    box_field(m, "b", 134, 720, 60, "Roe", kind="Widget/FT/Ch/Ff 131072", more="/T(last)/Opt[(Doe)(Roe)]")
    m.write("choice.pdf")
    redact("choice", "choice.pdf", "choice.out.pdf", "--text", A[0])
    data = bytes_of("choice.out.pdf")
    check("choice", not any(w in data for w in (b"jane", b"anna", b"zoe", b"(roe)", b"/ti")), data[:900])


def test_slanted():
    """Letters on a slanted line are read along it, in whatever order they were drawn."""
    parts = [("Roe", 60), ("Dear", 0), ("Jane", 33)]
    m = page_doc("\n".join(f"BT /H 12 Tf .866 .5 -.5 .866 {100 + .866 * d:.3f} {300 + .5 * d:.3f} Tm ({t}) Tj ET" for t, d in parts))
    m.write("slanted.pdf")
    r = redact("slanted", "slanted.pdf", "slanted.out.pdf", "--text", A[0])
    data = bytes_of("slanted.out.pdf")
    check("slanted", b"jane" not in data and b"roe" not in data and b"dear" in data, data[:600])
    check("slanted: the mark tells nothing", b"enough to guess" not in r.stderr and b"roughly how long" not in r.stderr, r.stderr)


def test_slanted_letters():
    """Each letter a string of its own and no blank in the file: only the gaps along the slanted line say where a word ends."""
    wide = {"J": 0.5, "R": 0.722, "D": 0.722, "B": 0.667, "r": 0.333, "i": 0.222, "l": 0.222, "t": 0.278, "s": 0.5, "k": 0.5, "c": 0.5, "y": 0.5, "w": 0.722, "m": 0.833, " ": 0.278, ".": 0.278, "I": 0.278, "M": 0.833}

    def line(text, turn, size=14):
        cos, sin, at, out = math.cos(math.radians(turn)), math.sin(math.radians(turn)), 0.0, []
        for c in text:
            if c != " ":
                out.append(f"BT /H {size} Tf {cos:.5f} {sin:.5f} {-sin:.5f} {cos:.5f} {200 + at * cos:.3f} {400 + at * sin:.3f} Tm ({c}) Tj ET")
            at += size * wide.get(c, 0.556)
        return "\n".join(out)

    for turn in (*range(-60, 65, 5), 3, 8, 28, 100, 200):
        for before, after in (("Dear", "and others"), ("Report of", "for the board"), ("Signed by", "")):
            name = f"slanted letters {turn} {after}"
            page_doc(line(f"{before} {A[0]} {after}", turn)).write("letters.pdf")
            # a line that climbs a little is read in pieces, and a name at the end of one may be asked about; it has to go all the same
            r = run("redact", "letters.pdf", "-o", "letters.out.pdf", "--force", "--text", A[0])
            check(f"{name}: status", r.returncode == 0 or r.returncode == 6 and abs(turn) == 5 and b"beginning of a longer one" in r.stderr, (r.returncode, r.stderr[-300:]))
            left = run("chars", "letters.out.pdf", "--json").stdout
            left = "".join(sorted(c["text"] for page in json.loads(left)["pages"] for c in page["chars"] if c["text"].strip()))
            check(name, left == "".join(sorted((before + after).replace(" ", ""))), left)
        # a longer word is not the name
        page_doc(line("Dear Jane Roebuck and others", turn)).write("longer.pdf")
        r = run("redact", "longer.pdf", "-o", "longer.out.pdf", "--force", "--text", A[0])
        left = run("chars", "longer.pdf" if r.returncode == 6 or not (WORK / "longer.out.pdf").exists() else "longer.out.pdf", "--json").stdout
        check(f"slanted letters {turn}: a longer word stays", sum(len(page["chars"]) for page in json.loads(left)["pages"]) == 24, (r.returncode, r.stderr[-300:], left[:200]))
    # along a circle, each letter turned a little further
    for radius in (60, 300, -150):
        for begin in (0, 60, 200):
            at, out, text = 0.0, [], f"Report of {A[0]} and others"
            for c in text:
                w = 14 * wide.get(c, 0.556)
                a = math.radians(begin) - (at + w / 2) / radius
                x = 250 + radius * (math.cos(a + math.pi / 2) - math.cos(math.radians(begin) + math.pi / 2)) - w / 2 * math.cos(a)
                y = 400 + radius * (math.sin(a + math.pi / 2) - math.sin(math.radians(begin) + math.pi / 2)) - w / 2 * math.sin(a)
                if c != " ":
                    out.append(f"BT /H 14 Tf {math.cos(a):.5f} {math.sin(a):.5f} {-math.sin(a):.5f} {math.cos(a):.5f} {x:.3f} {y:.3f} Tm ({c}) Tj ET")
                at += w
            page_doc("\n".join(out)).write("curve.pdf")
            redact(f"on a curve {radius} {begin}", "curve.pdf", "curve.out.pdf", "--text", A[0])
            left = run("chars", "curve.out.pdf", "--json").stdout
            left = "".join(sorted(c["text"] for page in json.loads(left)["pages"] for c in page["chars"] if c["text"].strip()))
            check(f"on a curve {radius} {begin}", left == "".join(sorted("Reportofandothers")), left)



def test_page_end():
    """A name that begins on one page and ends on the next, with a number and a title between its parts."""
    made = []
    for i, (name, _) in enumerate((A, B)):
        first, last = name.split()
        m = Maker()
        m.add("root", "<</Type/Catalog/Pages {tree}>>").add("tree", "<</Type/Pages/Count 3/Kids[{p1}{p2}{p3}]>>")
        m.add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
        for k, (top, end) in enumerate((("It begins", f"we saw {first}"), (f"{last} left, and so on", "Page two"), ("it was so", "the end")), 1):
            m.add(f"p{k}", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{c{k}}}/Resources<</Font<</H {{helv}}>>>>>>")
            m.add(f"c{k}", "<<>>", f"BT /H 12 Tf 72 750 Td (A title) Tj 0 -30 Td ({top}) Tj 0 -600 Td ({end}) Tj 200 -60 Td ({k}) Tj ET".encode())
        m.write("ends.pdf")
        r = redact("page end", "ends.pdf", f"ends{i}.out.pdf", "--text", name)
        data = bytes_of(f"ends{i}.out.pdf")
        check("page end", first.lower().encode() not in data and last.lower().encode() not in data and b"we saw" in data and b"left, and" in data, data[:900])
        check("page end: it was found", b"nowhere" not in r.stderr, r.stderr)
        made.append((WORK / f"ends{i}.out.pdf").read_bytes())
    check("page end: twins", made[0] == made[1])


def test_cells():
    """A name on two lines of a narrow cell, with other cells close beside it."""
    m = page_doc("BT /H 9 Tf 72 700 Td (Mr. Jane) Tj 44 0 Td (Unit) Tj 24 0 Td (Rate) Tj -68 -11 Td (Roe) Tj 44 0 Td (per) Tj 24 0 Td (day) Tj ET")
    m.write("cells.pdf")
    redact("cells", "cells.pdf", "cells.out.pdf", "--text", A[0])
    data = bytes_of("cells.out.pdf")
    check("cells", b"jane" not in data and b"roe" not in data and b"rate" in data and b"day" in data, data[:700])


def test_list_of_names():
    """The surname at the end of a line and the first name on the next are two persons where a list has one name on each line."""
    page_doc("BT /H 9 Tf 72 700 Td (Jane Roe) Tj 0 -14 Td (Jane Hollow) Tj 0 -14 Td (Ann Roe) Tj 0 -14 Td (Jane Roe) Tj ET").write("list.pdf")
    redact("list of names", "list.pdf", "list.out.pdf", "--text", A[0], status=6)
    text = run("text", "list.out.pdf").stdout.decode().split()
    check("list of names", text == ["Jane", "Hollow", "Ann", "Roe"], text)
    page_doc("BT /H 9 Tf 72 700 Td (It was signed by Roe) Tj 0 -11 Td (Jane on that day) Tj ET").write("list.pdf")
    redact("list of names", "list.pdf", "list.out.pdf", "--text", A[0])
    data = bytes_of("list.out.pdf")
    check("list of names: turned over the end of a line", b"roe" not in data and b"jane" not in data, data[:600])


def test_settings_left():
    """What was set to make a line fit is not left in force for the next one, and a text in a box is set by the sides of the box."""
    for name, page in (
        ("words", lambda v, w: f"BT {(460 - w) / 9:.4f} Tw /H 12 Tf 72 700 Td (The patient {v} was admitted on Monday night) Tj ET BT /H 12 Tf 72 686 Td (in the morning of that day) Tj ET"),
        ("letters", lambda v, w: f"BT {(460 - w) / 60:.4f} Tc /H 12 Tf 72 700 Td (The patient {v} was admitted on Monday night) Tj ET BT /H 12 Tf 72 686 Td (in the morning) Tj ET"),
        ("box", lambda v, w: f"72 690 240 24 re S BT /H 12 Tf {192 - w / 2:.3f} 700 Td ({v}) Tj ET"),
        ("box, right", lambda v, w: f"72 690 240 24 re S BT /H 12 Tf {308 - w:.3f} 700 Td ({v}) Tj ET"),
    ):
        made = []
        for v in (A[0], B[0]):
            page_doc(page(v, helvetica(v, 12))).write("left.pdf")
            r = redact("settings left", "left.pdf", "left.out.pdf", "--text", v)
            check(f"settings left: {name}, no warning", b"enough to guess" not in r.stderr, r.stderr)
            made.append((WORK / "left.out.pdf").read_bytes())
        check(f"settings left: {name}, twins", made[0] == made[1])
    # a box that the text nearly fills can be drawn around it, or be there for any text
    page_doc(f"100 690 200 24 re S BT /H 12 Tf {200 - helvetica(B[0], 12) / 2:.3f} 700 Td ({B[0]}) Tj ET").write("full.pdf")
    r = redact("settings left", "full.pdf", "full.out.pdf", "--text", B[0])
    check("settings left: a box that is nearly full", b"enough to guess" in r.stderr and b"--area 1:" in r.stderr, r.stderr)
    # a spacing that somebody chose stays
    page_doc("BT 1.5 Tw /H 12 Tf 72 700 Td (Dear Jane Roe there) Tj 0 -14 Td (in the morning) Tj ET").write("chosen.pdf")
    redact("settings left", "chosen.pdf", "chosen.out.pdf", "--text", A[0])
    check("settings left: a chosen one", b"1.5 tw" in bytes_of("chosen.out.pdf"), bytes_of("chosen.out.pdf")[:600])


def test_right_to_left():
    """Hebrew and Arabic, drawn from the left as they are seen or from the right as they are read, also over the end of a line."""
    for name in ("\u05d3\u05e0\u05d4 \u05dc\u05d5\u05d9", "\u0645\u062d\u0645\u062f \u0639\u0644\u064a"):
        for seen in (False, True):
            for broken in (False, True):
                m = page_doc("", fonts="/S {sub}")
                f = Subset(m, "sub", True)
                turn = (lambda t: t[::-1]) if seen else (lambda t: t)
                word = "\u05e9\u05dc\u05d5\u05dd" if name[0] < "\u0600" else "\u0633\u0644\u0627\u0645"
                rows = [f"{word} {name.split()[0]}", f"{name.split()[1]} {word}"] if broken else [f"{word} {name} {word}"]
                m.add("content", "<<>>", "".join(f"BT /S 12 Tf 72 {700 - 14 * i} Td {f.show(turn(r))} Tj ET\n" for i, r in enumerate(rows)).encode())
                f.finish()
                m.write("rtl.pdf")
                (WORK / "rtl.txt").write_text(name, encoding="utf-8")
                r = redact("right to left", "rtl.pdf", "rtl.out.pdf", "--text-file", "rtl.txt")
                left = run("text", "rtl.out.pdf").stdout.decode()
                how = f"right to left: {name}, {'as seen' if seen else 'as read'}{', two lines' if broken else ''}"
                if seen or not broken:
                    check(how, b"nowhere" not in r.stderr and not any(p[::-1] in left or p in left for p in name.split()), (left, r.stderr))
                check(how + ": the rest", word[::-1] in left or word in left, left)


def test_numbered_lines():
    """The numbers of the lines, as papers for a court have them, stand between the halves of a name."""
    text = ["Q. Did you on that day see Jane", "Roe or the car with the number 123-45-", "6789 before it was", "driven away to the town?"]
    page_doc("".join(f"BT /H 12 Tf 60 {700 - 24 * i} Td ({i + 7:2}   {t}) Tj ET\n" for i, t in enumerate(text))).write("lines.pdf")
    redact("numbered lines", "lines.pdf", "lines.out.pdf", "--text", A[0], "--text", A[1])
    left = run("text", "lines.out.pdf").stdout.decode()
    check("numbered lines", not re.search("Jane|Roe|123|6789", left) and all(re.search(rf"(?m)^\s*{n}\b", left) for n in (7, 8, 9, 10)), left)


def test_no_finds():
    """Notes without a drawing: nothing is said of finds when no list of them was given."""
    m = page_doc("BT /H 12 Tf 72 700 Td (seen) Tj ET", more="/Annots[{n}]")
    m.add("n", f"<</Type/Annot/Subtype/FreeText/Rect[72 500 300 520]/DA(/Helv 12 Tf)/Contents({A[0]})>>").write("nofinds.pdf")
    r = redact("no finds", "nofinds.pdf", "nofinds.out.pdf", "--text", A[0])
    check("no finds", b"finds" not in r.stderr and b"jane" not in bytes_of("nofinds.out.pdf"), r.stderr)


def test_one_letter_beside():
    """The next column is a single letter that begins where the name ends; and a name whose first letter was placed by itself."""
    for gap in (0.3, -0.4):
        page_doc(f"BT /H 11 Tf 72 700 Td (Dear Jane Roe) Tj ET BT /H 11 Tf {72 + helvetica('Dear Jane Roe', 11) + gap:.2f} 700 Td (x) Tj ET").write("beside.pdf")
        redact("one letter beside", "beside.pdf", "beside.out.pdf", "--text", A[0])
        left = run("text", "beside.out.pdf").stdout.decode()
        check(f"one letter beside, {gap}", "Roe" not in left and "x" in left, left)
        page_doc(f"BT /H 11 Tf 72 700 Td (R) Tj ET BT /H 11 Tf {72 + helvetica('R', 11) + gap:.2f} 700 Td (oethlow here) Tj ET").write("beside.pdf")
        redact("one letter beside", "beside.pdf", "beside.out.pdf", "--text", "Roethlow")
        left = run("text", "beside.out.pdf").stdout.decode()
        check(f"a first letter by itself, {gap}", left.split() == ["here"], left)


def test_wrong_type():
    """A value that stands behind --types by mistake is not said again."""
    r = run("redact", "x.pdf", "--types", f"ssn,{A[1]}", "-o", "y.pdf")
    check("wrong type", r.returncode == 2 and A[1].encode() not in r.stderr and b"number 2" in r.stderr, (r.returncode, r.stderr))


def test_written_twice():
    """A pattern that is made and then not drawn with has the file written once more: with its fonts."""
    for composite in (False, True):
        m = page_doc("", fonts="/S {sub}", resources="/Pattern<</P {pat}>>")
        f = Subset(m, "sub", composite)
        m.add("content", "<<>>", f"BT /S 12 Tf 72 700 Td {f.show('Dear Jane')} Tj ET /Pattern cs /P scn 100 500 60 60 re f".encode())
        m.add("pat", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 100 100]/XStep 100/YStep 100/Resources<<>>>>", b"0 0 50 50 re f")
        f.finish()
        m.write("twice.pdf")
        redact("written twice", "twice.pdf", "twice.out.pdf", "--area", "1:90,220,300,400")
        text = run("text", "twice.out.pdf").stdout.decode()
        check("written twice", "Dear Jane" in text, text)


def test_moved_picture():
    """A small picture behind a name moves along with the line, and what is drawn after it stays where it was."""
    a = 72 + helvetica(f"Seen {A[0]} ", 12)
    m = page_doc(f"BT /H 12 Tf 72 700 Td (Seen {A[0]}) Tj ET q 9 0 0 9 {a:.3f} 700 cm /Im Do Q BT /H 12 Tf 72 660 Td (The next line) Tj ET", resources="/XObject<</Im {im}>>")
    m.add("im", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\x80").write("icon.pdf")
    redact("moved picture", "icon.pdf", "icon.out.pdf", "--text", A[0])
    check("moved picture: the rest", b"the next line" in bytes_of("icon.out.pdf"), bytes_of("icon.out.pdf")[:600])


def test_shared_mask():
    """A mask that one page only chooses, and another shows under an area; and two pages with areas of the same corner."""
    im = bytes(range(1, 241))
    for areas in ((None, "60,80,420,130"), ("60,80,70,84", "60,80,420,130"), ("60,80,420,130", None)):
        m = Maker().add("root", "<</Type/Catalog/Pages {tree}>>").add("tree", "<</Type/Pages/Count 2/Kids[{p1}{p2}]>>").add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
        for k in (1, 2):
            m.add(f"p{k}", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{c{k}}}/Resources<</ExtGState<</G {{g}}>>/Font<</H {{helv}}>>>>>>")
        m.add("c1", "<<>>", b"/G gs BT /H 12 Tf 72 300 Td (first) Tj ET").add("c2", "<<>>", b"/G gs 0 g 0 0 612 792 re f")
        m.add("g", "<</Type/ExtGState/SMask<</S/Luminosity/G {group}>>>>")
        m.add("group", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Group<</S/Transparency/CS/DeviceGray>>/Resources<</XObject<</Im {im}>>/Font<</H {helv}>>>>>>", b"1 g BT /H 12 Tf 72 700 Td (Shown by the mask) Tj ET 72 690 m 80 720 100 660 200 700 c S q 612 0 0 792 0 0 cm /Im Do Q")
        m.add("im", "<</Type/XObject/Subtype/Image/Width 12/Height 20/BitsPerComponent 8/ColorSpace/DeviceGray>>", im).write("masks.pdf")
        redact("shared mask", "masks.pdf", "masks.out.pdf", *[x for k, a in enumerate(areas) if a for x in ("--area", f"{k + 1}:{a}")], status=0 if all(areas) else 6)
        pdf = Pdf((WORK / "masks.out.pdf").read_bytes())
        for k in (0, 1):
            group = pdf.get(pdf.pages[k], "Resources", "ExtGState")
            group = pdf.get(pdf[list(group.values())[0]], "SMask", "G")
            drawn = group.data()
            large = areas[k] == "60,80,420,130"
            check(f"shared mask {areas}, page {k + 1}", (b"Shown" in drawn) != large and (b" c\n" in drawn) != large, drawn[:300])


SCAN = "q 612 0 0 792 0 0 cm /Im Do Q "


def scan_page(content, more="", resources="", extra=(), noise=None):
    """A page with a scan of 612 by 792 pixels, all of them different from their neighbours."""
    m = page_doc(content, more=more, resources="/XObject<</Im {im}/One {one}/Grey {grey}/Clear {clear}/Stencil {stencil}>>/ExtGState<</Half<</ca .5>>/Dark<</BM/Multiply>>/Off<</ca 1/BM/Normal>>>>/Shading<</S<</ShadingType 2/ColorSpace/DeviceGray/Coords[0 0 612 0]/Function<</FunctionType 2/Domain[0 1]/C0[0]/C1[.3]/N 1>>/Extend[true true]>>>>" + resources)
    m.add("im", "<</Type/XObject/Subtype/Image/Width 612/Height 792/BitsPerComponent 8/ColorSpace/DeviceGray>>", noise or NOISE)
    m.add("one", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\0")
    m.add("grey", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\x80")
    m.add("clear", "<</Type/XObject/Subtype/Image/Width 2/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray/SMask {soft}>>", b"\0\0")
    m.add("soft", "<</Type/XObject/Subtype/Image/Width 2/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\xff\0")
    m.add("stencil", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 1/ImageMask true>>", b"\0")
    for name, body, data in extra:
        m.add(name, body, data)
    return m


NOISE = (lambda r: bytes(r.randrange(40, 256) for _ in range(612 * 792)))(random.Random(9))


def test_covers():
    """What lies under something opaque, whatever that is: without the option it is said, with the page and the place; with it that goes, and all else stays."""
    # (what is drawn over the box 60,650 to 460,710, whether it hides)
    over = {
        "a black box": ("0 g 60 650 400 60 re f", 1), "a white box": ("1 g 60 650 400 60 re f", 1), "a yellow box": ("1 1 0 rg 60 650 400 60 re f", 1), "a high box": ("0 g 60 600 400 120 re f", 1),
        "round corners": ("0 g 64 650 m 456 650 l 460 650 460 654 460 654 c 460 706 l 460 710 456 710 456 710 c 64 710 l 60 710 60 706 60 706 c 60 654 l 60 650 64 650 64 650 c f", 1),
        "sides that are off by a point": ("0 g 60 650 m 460 651 l 461 710 l 59 709 l h f", 1), "a box that is not closed": ("0 g 60 650 m 460 650 l 460 710 l 60 710 l f", 1),
        "an ellipse": ("0 g 20 680 m 20 760 500 760 500 680 c 500 600 20 600 20 680 c f", 1), "a stroke of a pen": ("0 G 60 w 60 680 m 460 680 l S", 1), "a bent stroke": ("0 G 50 w 1 J 50 670 m 200 690 l 470 675 l S", 1),
        "a picture": ("q 400 0 0 60 60 650 cm /One Do Q", 1), "a stencil": ("q 0 g 400 0 0 60 60 650 cm /Stencil Do Q", 1), "a shading": ("q 60 650 400 60 re W n /S sh Q", 1), "a black picture that multiplies": ("q /Dark gs 400 0 0 60 60 650 cm /One Do Q", 1), "a grey picture that multiplies": ("q /Dark gs 400 0 0 60 60 650 cm /Grey Do Q", 0), "a stencil in the content": ("q 0 g 400 0 0 60 60 650 cm BI /W 1 /H 1 /IM true /BPC 1 /F /AHx ID 00> EI Q", 1), "a clear one": ("q 0 g 400 0 0 60 60 650 cm BI /W 1 /H 1 /IM true /BPC 1 /F /AHx ID 80> EI Q", 0), "black that multiplies": ("q /Dark gs 0 g 60 650 400 60 re f Q", 1),
        "two halves": ("0 g 60 650 200 60 re 260 650 200 60 re f", 1), "a form": ("/Box Do", 1), "blocks of ink": ("0 g BT /H 12 Tf 72 672 Td (x) Tj ET 60 650 400 60 re f", 1),
        "half clear": ("q /Half gs 0 g 60 650 400 60 re f Q", 0), "yellow that multiplies": ("q /Dark gs 1 1 0 rg 60 650 400 60 re f Q", 0), "a frame": ("0 g 60 650 400 60 re 62 652 396 56 re f*", 0), "a frame by its turns": ("0 g 60 650 400 60 re 62 652 m 62 708 l 458 708 l 458 652 l h f", 0),
        "clipped away": ("q 0 0 40 40 re W n 0 g 60 650 400 60 re f Q", 0), "beside it": ("0 g 60 500 400 60 re f", 0), "a thin line": ("60 676 400 2 re f", 0), "a hair line around it": ("0 G 0 w 60 650 400 60 re S", 0),
    }
    box = ("Box", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]>>", b"0 g 60 650 400 60 re f")
    for name, (drawn, hides) in over.items():
        text = f"BT /H 14 Tf 72 672 Td (Patient {A[0]}) Tj ET BT /H 12 Tf 72 300 Td (Witness here) Tj ET {drawn} 1 0 0 rg BT /H 9 Tf 80 690 Td (On top) Tj ET"
        page_doc(text, resources="/XObject<</Box {Box}/One {one}/Grey {grey}/Stencil {st}>>/ExtGState<</Half<</ca .5>>/Dark<</BM/Multiply>>>>/Shading<</S<</ShadingType 2/ColorSpace/DeviceGray/Coords[0 0 612 0]/Function<</FunctionType 2/Domain[0 1]/C0[0]/C1[.3]/N 1>>/Extend[true true]>>>>").add(*box).add("grey", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\x80").add("one", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\0").add("st", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 1/ImageMask true>>", b"\0").write("cover.pdf")
        r = redact(f"covers: {name}", "cover.pdf", "cover.out.pdf", "--under-boxes")
        left = run("text", "cover.out.pdf").stdout.decode()
        check(f"covers: {name}, text", ("Jane" not in left) == bool(hides) and "Witness here" in left and "On top" in left, (left, r.stderr))
        r = redact(f"covers: {name}, said", "cover.pdf", "cover.out.pdf", "--text", "Witness")
        check(f"covers: {name}, said", (b"under something opaque" in r.stderr and b"page 1 at " in r.stderr) == bool(hides), r.stderr)
        m = scan_page(SCAN + drawn, extra=[box])
        m.bodies["page"] = (m.bodies["page"][0].replace("/XObject<<", "/XObject<</Box {Box}"), None)
        m.write("cover.pdf")
        r = redact(f"covers: {name}, scan", "cover.pdf", "cover.out.pdf", "--under-boxes")
        after = scan_of("cover.out.pdf")
        inside = sum(after[y * 612 + x] == NOISE[y * 612 + x] for y in range(108, 128) for x in range(72, 240)) / (20 * 168)
        outside = sum(after[y * 612 + x] == NOISE[y * 612 + x] for y in range(400, 420) for x in range(72, 240)) / (20 * 168)
        check(f"covers: {name}, pixels", (inside < .05) == bool(hides) and outside == 1, (inside, outside, r.stderr))
    # what is seen in part stays: a round ground with a box on it, letters that a stroke of a pen only crosses, and what lies on a layer that is off hides nothing
    ring = "0 .5 0 rg 100 400 m 100 455 45 500 0 500 c -55 500 -100 455 -100 400 c -100 345 -55 300 0 300 c 55 300 100 345 100 400 c h f"
    page_doc(f"q 1 0 0 1 200 0 cm {ring} Q 1 g 140 340 120 120 re f 0 g BT /H 14 Tf 72 672 Td (Patient {A[0]}) Tj ET 5 w -20 600 m 180 740 l S /OC /L BDC 60 660 200 30 re f EMC",
             resources="/Properties<</L {l}>>", catalog="/OCProperties<</OCGs[{l}]/D<</OFF[{l}]>>>>").add("l", "<</Type/OCG/Name(x)>>").write("cover.pdf")
    r = redact("covers: seen in part", "cover.pdf", "cover.out.pdf", "--under-boxes", status=6)
    data = bytes_of("cover.out.pdf")
    check("covers: seen in part", data.count(b" c\n") >= 4 and A[0] in run("text", "cover.out.pdf").stdout.decode(), (data[:300], r.stderr))
    # a picture that is written inside the content loses what lies under a box as well
    row = "".join("%02x" % (37 * i % 200 + 20) for i in range(60))
    page_doc(f"q 400 0 0 60 60 650 cm BI /W 60 /H 10 /BPC 8 /CS /G /F /AHx ID {row * 10}> EI Q 60 650 200 60 re f").write("cover.pdf")
    r = redact("covers: a picture in the content", "cover.pdf", "cover.out.pdf", "--under-boxes")
    after = next(samples_of(v) for _, v in objects(Pdf((WORK / "cover.out.pdf").read_bytes())) if hasattr(v, "data") and v.get("Width") == 60)
    check("covers: a picture in the content", len(set(after[122:148])) == 1 and after[155:178] == bytes.fromhex(row)[35:58], (after[120:180].hex(), r.stderr))
    # a line that is drawn in strips: each time a part of it, and the ground of the next strip over the rest
    strip = lambda y, h: f"q 60 {y} 400 {h} re W n BT /H 14 Tf 72 672 Td (Patient {A[0]}) Tj ET Q "
    for top, copies in ((674, 2), (690, 1)):
        page_doc(strip(670, 14) + f".8 .9 1 rg 60 660 400 {top - 660} re f 0 g " + strip(660, 14)).write("cover.pdf")
        redact(f"covers: strips to {top}", "cover.pdf", "cover.out.pdf", "--under-boxes")
        data = b"".join(v.data() for _, v in objects(Pdf((WORK / "cover.out.pdf").read_bytes())) if hasattr(v, "data"))
        check(f"covers: strips to {top}", data.count(b"Tj") == copies and "Jane" in run("text", "cover.out.pdf").stdout.decode(), data[:900])
    # a dry run and the list for programs name the place
    page_doc(f"BT /H 14 Tf 72 672 Td ({A[0]}) Tj ET 60 650 400 60 re f").write("cover.pdf")
    r = run("redact", "cover.pdf", "--under-boxes", "--dry-run", "--json")
    got = json.loads(r.stdout)["covers"]
    check("covers: list", got == [{"page": 1, "box": [60, 82, 460, 142], "letters": 7, "picture": False}], got)


def test_covers_together():
    """What hides only together: strips, hatches, a scribble, small pictures, masks that are white and signs that are blocks. What nobody can tell is said."""
    lying = lambda step, high: "0 g " + "".join(f"60 {y / 10:.1f} 400 {high} re f " for y in range(6500, 7100, step))
    standing = lambda step, wide: "0 g " + "".join(f"{x} 650 {wide} 60 re f " for x in range(60, 460, step))
    strokes = "0 G 1.6 w " + "".join(f"60 {650 + 1.5 * k} m 460 {650 + 1.5 * k} l S " for k in range(41))
    scribble = "0 G 3 w 1 j 60 650 m " + "".join(f"{60 + 2 * k} {710 if k % 2 else 650} l " for k in range(1, 201)) + "S"
    pictures = "".join(f"q 400 0 0 2.1 60 {650 + 2 * k} cm /One Do Q " for k in range(30))
    # (what is drawn over the box 60,650 to 460,710; 1 when it hides, 0 when it does not, 2 when nobody can tell, 3 when it hides a part)
    cases = {
        "lying strips": (lying(20, 2.1), 1), "standing strips": (standing(3, 3.1), 1), "strokes": (strokes, 1), "a scribble": (scribble, 1), "strips of a picture": (pictures, 1), "strips with gaps": (lying(20, .9), 3), "few lines": (lying(150, .7), 0),
        "two layers": (lying(40, 2.1) + lying(40, 2.1).replace("0 g ", "0 g 1 0 0 1 0 2 cm ", 1), 1), "a white mask": ("q /White gs 0 g 60 650 400 60 re f Q", 1), "a white mask over a picture": ("q /White gs 400 0 0 60 60 650 cm /One Do Q", 1),
        "a mask beside it": ("q /Beside gs 0 g 60 650 400 60 re f Q", 0), "a grey mask": ("q /Soft gs 0 g 60 650 400 60 re f Q", 2), "a mixture": ("q /Mixed gs 0 g 60 650 400 60 re f Q", 2),
        "signs that are blocks": ("0 g BT /Z 24 Tf " + "".join(f"1 0 0 1 {60 + 17 * k} {y} Tm (n) Tj " for y in (656, 668, 680) for k in range(23)) + "ET", 1), "through signs that are blocks": ("q BT /Z 24 Tf 7 Tr " + "".join(f"1 0 0 1 {60 + 17 * k} {y} Tm (n) Tj " for y in (656, 668, 680) for k in range(23)) + "ET 0 g 60 650 400 60 re f Q", 1),
        "through letters": (f"q BT /H 60 Tf 7 Tr 60 655 Td (WWWWWWW) Tj ET 0 g 60 650 400 60 re f Q", 2),
    }
    states = "/White<</SMask<</S/Luminosity/G {white}>>>>/Beside<</SMask<</S/Luminosity/G {beside}>>>>/Soft<</SMask<</S/Luminosity/G {soft_one}>>>>/Mixed<</BM/Difference>>"
    group = lambda name, content: (name, "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Group<</S/Transparency/CS/DeviceGray>>>>", content)
    parts = [group("white", b"1 g 50 640 420 80 re f"), group("beside", b"1 g 50 400 420 80 re f"), group("soft_one", b".5 g 50 640 420 80 re f"), ("signs", "<</Type/Font/Subtype/Type1/BaseFont/ZapfDingbats>>", None)]
    for name, (drawn, kind) in cases.items():
        text = f"BT /H 14 Tf 72 672 Td (Patient {A[0]}) Tj ET BT /H 12 Tf 72 300 Td (Witness here) Tj ET {drawn}"
        for scan in (False, True):
            m = scan_page(SCAN + drawn if scan else text, extra=parts)
            page = m.bodies["page"][0].replace("/ExtGState<<", "/ExtGState<<" + states).replace("/Font<<", "/Font<</Z {signs}")
            m.bodies["page"] = (page, None)
            m.write("together.pdf")
            r = redact(f"together: {name}, scan {scan}", "together.pdf", "together.out.pdf", "--under-boxes", status=6 if kind == 2 or kind == 3 and not scan else 0)
            check(f"together: {name}, scan {scan}, words", (b"cannot tell whether it hides" in r.stderr) == (kind == 2) and (scan or (b"hides in part" in r.stderr) == (kind == 3)), r.stderr)
            if scan:
                after = scan_of("together.out.pdf")
                same = lambda rows: sum(after[y * 612 + x] == NOISE[y * 612 + x] for y in rows for x in range(80, 240)) / (len(rows) * 160)
                check(f"together: {name}, pixels", (same(range(108, 128)) < .1) == (kind == 1) and same(range(400, 420)) == 1, (same(range(108, 128)), r.stderr))
            else:
                left = run("text", "together.out.pdf").stdout.decode()
                check(f"together: {name}, text", ("Jane" not in left) == (kind == 1) and "Witness here" in left, (left, r.stderr))
                r = redact(f"together: {name}, said", "together.pdf", "together.out.pdf", "--text", "Witness")
                check(f"together: {name}, said", (b"lie under something opaque" in r.stderr) == (kind == 1) and (b"cannot tell whether it hides" in r.stderr) == (kind == 2), r.stderr)


def test_grounds():
    """Letters that nobody can tell from what lies under them, as black on black: they go with the option, and are told without it. On the bare paper they are told."""
    bar = "66 664 300 24 re f"
    states = "/ExtGState<</Half<</ca .5>>/Most<</ca .8>>/Faint<</ca .02>>/Dark<</BM/Multiply>>>>"
    spaces = "/ColorSpace<</Ink[/Separation/Black/DeviceGray<</FunctionType 2/Domain[0 1]/C0[1]/C1[0]/N 1>>]/Spot[/Separation/Rare#20Red/DeviceRGB<</FunctionType 2/Domain[0 1]/C0[1 1 1]/C1[.8 0 .1]/N 1>>]/Odd[/Separation/Odd/DeviceRGB<</FunctionType 9>>]/Table[/Indexed/DeviceRGB 1<0000000A0A0A>]/Lab[/Lab<</WhitePoint[.95 1 1.09]/Range[-100 100 -100 100]>>]>>"
    # (what is painted before the letters, their colour, what is painted after them; 1 when they go, 0 when they are seen, 2 on the bare paper)
    cases = {
        "black on black": (f"0 g {bar}", "0 g", "", 1), "red, green and blue": (f"0 0 0 rg {bar}", "0 g", "", 1), "inks on grey": (f"0 g {bar}", "0 0 0 1 k", "", 1), "nearly black": (f".1 .1 .12 rg {bar}", ".05 g", "", 1), "dark grey on black": (f"0 g {bar}", ".2 g", "", 1),
        "grey on black": (f"0 g {bar}", ".5 g", "", 0), "white on black": (f"0 g {bar}", "1 g", "", 0), "blue on black": (f"0 g {bar}", "0 0 1 rg", "", 0), "white on white": (f"1 g {bar}", "1 g", "", 1), "red on the same red": (f"1 0 0 rg {bar}", "1 0 0 rg", "", 1),
        "yellow marker": (f"1 1 0 rg {bar}", "0 g", "", 0), "light grey marker": (f".85 g {bar}", "0 g", "", 0), "light green marker": (f".7 1 .7 rg {bar}", ".2 g", "", 0), "yellow on white": ("", "1 1 0 rg", "", 0), "light grey on white": ("", ".8 g", "", 0), "white on yellow": (f"1 1 0 rg {bar}", "1 g", "", 0),
        "white on paper": ("", "1 g", "", 2), "nearly white on paper": ("", ".97 g", "", 2), "nearly clear": ("", "/Faint gs 0 g", "", 2), "white on a picture": ("q 300 0 0 24 66 664 cm /Many Do Q", "1 g", "", 0), "black on a black picture": ("q 300 0 0 24 66 664 cm /One Do Q", "0 g", "", 1), "white on a shading": ("q 66 664 300 24 re W n /S sh Q", "1 g", "", 0), "white on a sign": ("0 g BT /H 60 Tf 60 655 Td (WWWWWW) Tj ET", "1 g", "", 0),
        "an ink": (f"/Ink cs 1 scn {bar}", "0 g", "", 1), "the first colour of an ink": (f"/Ink cs {bar}", "0 g", "", 1), "a thin ink": (f"/Ink cs .2 scn {bar}", "0 g", "", 0), "a spot colour": (f"/Spot cs 1 scn {bar}", "/Spot cs 1 scn", "", 1), "black on a spot colour": (f"/Spot cs 1 scn {bar}", "0 g", "", 0), "an ink nobody knows": (f"/Odd cs 1 scn {bar}", "/Odd cs 1 scn", "", 1), "less of it": (f"/Odd cs 1 scn {bar}", "/Odd cs .3 scn", "", 0), "a table": (f"/Table cs 1 sc {bar}", "/Table cs 0 sc", "", 1), "by lightness": (f"/Lab cs 5 0 0 sc {bar}", "0 g", "", 1),
        "half clear on it": ("", "0 g", f"q /Half gs 0 g {bar} Q", 0), "three layers": ("", "0 g", f"q /Most gs 0 g {bar} {bar} {bar} Q", 1), "half clear under it": (f"q /Half gs 0 g {bar} Q", "0 g", "", 0), "yellow on it": ("", "0 g", f"q /Dark gs 1 1 0 rg {bar} Q", 0), "a box and a lighter one": (f"0 g {bar} .9 g {bar}", "0 g", "", 0), "a stroke": ("0 G 24 w 66 676 m 366 676 l S", "0 g", "", 1), "round corners": ("0 g 66 670 m 66 688 72 688 72 688 c 360 688 l 366 688 366 670 366 670 c 366 664 360 664 360 664 c 72 664 l 66 664 66 670 66 670 c f", "0 g", "", 1), "two halves": ("0 g 66 664 60 24 re 126 664 240 24 re f", "0 g", "", 1), "beside it": ("0 g 66 600 300 24 re f", "0 g", "", 0), "clipped away": (f"q 0 0 9 9 re W n 0 g {bar} Q", "0 g", "", 0), "letters in strokes": (f"0 g {bar}", "0 G 1 g 1 Tr", "", 1),
    }
    pictures = f"/XObject<</One {{one}}/Many {{many}}>>/Shading<</S<</ShadingType 2/ColorSpace/DeviceGray/Coords[0 0 612 0]/Function<</FunctionType 2/Domain[0 1]/C0[0]/C1[.3]/N 1>>/Extend[true true]>>>>"
    for name, (before, colour, after, kind) in cases.items():
        content = f"{before} q {colour} BT /H 14 Tf 72 672 Td ({A[0]}) Tj ET Q {after} 0 g BT /H 12 Tf 72 300 Td (Witness here) Tj ET"
        page_doc(content, resources=states + spaces + pictures).add("one", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\0").add("many", "<</Type/XObject/Subtype/Image/Width 4/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\0\x40\x80\xc0").write("ground.pdf")
        r = redact(f"grounds: {name}", "ground.pdf", "ground.out.pdf", "--under-boxes", status=6 if kind == 2 else 0)
        left = run("text", "ground.out.pdf").stdout.decode()
        check(f"grounds: {name}, text", (A[0] not in left) == (kind == 1) and "Witness here" in left and (b"bare paper" in r.stderr) == (kind == 2), (left, r.stderr))
        for way in (("--text", "Witness"), ("--profile", "hipaa"), ("--types", "email")):
            r = redact(f"grounds: {name}, {way}", "ground.pdf", "ground.out.pdf", *way)
            check(f"grounds: {name}, {way}, said", (b"like the ground under" in r.stderr) == (kind == 1) and (b"bare paper" in r.stderr) == (kind == 2) and (kind == 0 or b"page 1 at " in r.stderr), r.stderr)
    # what somebody sees all the same: a light copy under the letters; and a form that is filled in on a bar
    page_doc(f"1 g BT /H 14 Tf 72 672 Td ({A[0]}) Tj ET 0 g BT /H 14 Tf 72.4 672.4 Td ({A[0]}) Tj ET").write("ground.pdf")
    r = redact("grounds: a light copy", "ground.pdf", "ground.out.pdf", "--under-boxes")
    check("grounds: a light copy, text", A[0] in run("text", "ground.out.pdf").stdout.decode(), r.stderr)
    m = page_doc(f"0 g {bar}", more="/Annots[{f}]", catalog="/AcroForm<</Fields[{f}]/DR<</Font<</H {helv}>>>>>>")
    box_field(m, "f", 66, 664, 300, A[0])
    m.write("ground.pdf")
    r = redact("grounds: a field", "ground.pdf", "ground.out.pdf", "--under-boxes")
    hunt("grounds: a field", "ground.out.pdf", A[:1])


def test_clips_and_covers():
    """A clip in the shape of letters: what is painted through it is no cover of it, nor is what lies under it; a box that is painted later is one."""
    sign = "100 100 m 100 160 l 110 160 l 130 120 l 150 160 l 160 160 l 160 100 l 150 100 l 150 140 l 130 105 l 110 140 l 110 100 l h"
    picture, shading, box = "q 100 0 0 100 80 80 cm /One Do Q", "/S sh", "0 g 60 60 200 140 re f"
    for name, drawn, stays in (("a picture", f"q {sign} W n {picture} Q", 1), ("two pictures", f"q {sign} W n {picture} {picture} Q", 1), ("a shading", f"q {sign} W n {shading} Q", 1), ("on a box", f"1 g 60 60 200 140 re f q {sign} W n {picture} Q", 1),
                               ("a shading on a box", f"1 g 60 60 200 140 re f q {sign} W n {shading} Q", 1), ("a picture under a box", f"q {sign} W n {picture} Q {box}", 0), ("a shading under a box", f"q {sign} W n {shading} Q {box}", 0), ("a mark over a mask", f"{box} q /Soft gs {picture} Q", 2)):
        for form in (False, True):
            text = f"0 g BT /H 14 Tf 72 672 Td (Patient {A[0]}) Tj ET 60 650 400 60 re f " + ("/Sign Do" if form else drawn)
            things = "/XObject<</One {one}/Sign {sign}>>/Shading<</S<</ShadingType 2/ColorSpace/DeviceGray/Coords[0 0 612 0]/Function<</FunctionType 2/Domain[0 1]/C0[0]/C1[.3]/N 1>>/Extend[true true]>>>>/ExtGState<</Soft<</SMask<</S/Luminosity/G {soft}>>>>>>"
            page_doc(text, resources=things).add("one", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\x40").add("soft", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Group<</S/Transparency/CS/DeviceGray>>>>", f"1 g {sign} f".encode()).add("sign", f"<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<<{things.replace('/Sign {sign}', '')}>>>>", drawn.encode()).write("clip.pdf")
            r = redact(f"clips: {name}", "clip.pdf", "clip.out.pdf", "--under-boxes")
            check(f"clips: {name}, {form}", (b"130 120 l" in bytes_of("clip.out.pdf")) == bool(stays) and "Jane" not in run("text", "clip.out.pdf").stdout.decode(), r.stderr)


def test_many_covers():
    """More covers over one picture than are looked at one by one; and so many that it has to be said."""
    scan_page(SCAN + "0 g " + "".join(f"{20 + 28 * x} {20 + 30 * y} 14 15 re " for x in range(20) for y in range(24)) + "f").write("many.pdf")
    redact("many covers", "many.pdf", "many.out.pdf", "--under-boxes")
    after = scan_of("many.out.pdf")
    hidden = lambda x, y: (x - 20) % 28 < 14 and x < 20 + 28 * 20 and x >= 20 and (y - 20) % 30 < 15 and 20 <= y < 20 + 30 * 24
    rest = [(x, y) for y in range(0, 792, 3) for x in range(0, 612, 2)]
    same = lambda x, y: after[(791 - y) * 612 + x] == NOISE[(791 - y) * 612 + x]
    check("many covers, what is seen", all(same(x, y) for x, y in rest if not hidden(x, y)), sum(not same(x, y) for x, y in rest if not hidden(x, y)))
    under = [(x, y) for x, y in rest if hidden(x, y)]
    check("many covers, what is not", sum(same(x, y) for x, y in under) < len(under) / 20)


def test_too_many_covers():
    page_doc(f"BT /H 12 Tf 72 700 Td ({A[0]}) Tj ET " + "70 690 m 90 690 l 95 700 l 90 720 l 70 720 l 65 700 l h W n " * 20000 + "/S sh " * 20000, resources="/Shading<</S<</ShadingType 2/ColorSpace/DeviceGray/Coords[0 0 612 0]/Function<</FunctionType 2/Domain[0 1]/C0[0]/C1[.3]/N 1>>/Extend[true true]>>>>").write("many.pdf")
    r = run("redact", "many.pdf", "--under-boxes", "-o", "many.no.pdf")
    check("too many covers", r.returncode == 4 and b"so many things" in r.stderr and not (WORK / "many.no.pdf").exists(), r.stderr)
    r = redact("too many covers, without the option", "many.pdf", "many.out.pdf", "--text", A[0])
    check("too many covers, said", b"not all of them were looked at" in r.stderr, r.stderr)


def test_cut_short():
    """A search that does not come to its end is never passed off as one that did: nothing is written, or the status and a message say so."""
    plain = f"BT /H 12 Tf 72 700 Td (Patient {A[0]} was here) Tj ET"
    page_doc(plain).write("whole.pdf")
    finds = json.loads(run("pii", "whole.pdf", "--profile", "all", "--json").stdout)
    finds["error"] = {"code": "limit_exceeded", "message": "cut"}
    (WORK / "finds.json").write_text(json.dumps(finds))
    r = run("redact", "whole.pdf", "--from", "finds.json", "--text", A[0], "-o", "short.out.pdf", "--force")
    check("cut short: a list of finds", r.returncode == 6 and b"not complete" in r.stderr, (r.returncode, r.stderr))
    # tags deeper than they are followed, with a text that only they say
    deep = lambda n: page_doc("/Span <</MCID 0>> BDC BT /H 12 Tf 72 700 Td (xqzv) Tj ET EMC", catalog="/StructTreeRoot {tree}", more="/StructParents 0").add("tree", "<</Type/StructTreeRoot/K {t0}>>")
    for n, good in ((20, True), (700, False)):
        m = deep(n)
        for i in range(n):
            m.add(f"t{i}", f"<</Type/StructElem/S/Div/Pg {{page}}/K {{t{i + 1}}}>>")
        m.add(f"t{n}", f"<</Type/StructElem/S/Span/Pg {{page}}/ActualText({A[0]})/K 0>>").write("tags.pdf")
        r = run("redact", "tags.pdf", "--text", A[0], "-o", "short.out.pdf", "--force")
        check(f"cut short: tags {n} deep", (r.returncode in (0, 6)) == good and (not good or b"xqzv" not in bytes_of("short.out.pdf")), (r.returncode, r.stderr))
    # an object that is nested deeper than is read, in a note
    for n, good in ((20, True), (5000, False)):
        page_doc(plain, more="/Annots[{note}]").add("note", f"<</Type/Annot/Subtype/Text/Rect[10 10 30 30]/Contents(x)/Odd{'[' * n}{']' * n}/Subj({A[0]})>>").write("deep.pdf")
        r = run("redact", "deep.pdf", "--text", A[0], "-o", "short.out.pdf", "--force")
        check(f"cut short: a note {n} deep", (r.returncode == 0) == good and (r.returncode != 4 or b"limit_exceeded" in r.stderr), (r.returncode, r.stderr))


def drawn_letters(text, x, y, size, wide=1.0, lines=False):
    """Letters as outlines or as strokes, each of its own form: for each its box on the page and its corners."""
    out = []
    for i, c in enumerate(text):
        w = helvetica(c, size) * wide
        if c != " ":
            n = ord(c)
            form = [(.1, 0), (.12 + n % 7 * .01, .71), (.5, .4 + n % 5 * .03), (.86, .7), (.9, .01), (.55, .2 + n % 11 * .01)]
            points = [(x + w * a, y + size * b) for a, b in form]
            if lines:
                out.append((x, w, " ".join(f"{a:.3f} {b:.3f} m {c:.3f} {d:.3f} l" for (a, b), (c, d) in zip(points, points[1:]))))
            else:
                out.append((x, w, " ".join(f"{a:.3f} {b:.3f} {'l' if k else 'm'}" for k, (a, b) in enumerate(points)) + " h"))
        x += w
    return out


def test_drawn_letters():
    """Letters as drawings, with their text over them or under them that nobody sees: the drawing of a text that goes has to go, and all others stay."""
    line, first = f"Patient {A[0]} seen today", len("Patient")
    base = lambda **k: [d for _, _, d in drawn_letters(line, 72, 700, 14, **k)]
    unseen = f"BT 3 Tr /H 14 Tf 72 700 Td ({line}) Tj ET "
    shade = "/Shading<</S<</ShadingType 2/ColorSpace/DeviceGray/Coords[0 0 612 0]/Function<</FunctionType 2/Domain[0 1]/C0[0]/C1[.3]/N 1>>/Extend[true true]>>>>"
    things = "/XObject<</Fm {fm}/One {one}>>/Pattern<</P {pt}>>/ExtGState<</Clear<</ca 0>>>>" + shade
    cases = {
        "one path": (base(), "", " ", "f " + unseen), "a path for each": (base(), "", " f ", "f " + unseen), "stroked": (base(), ".5 w ", " ", "S " + unseen), "lines": (base(lines=True), "1 w ", " S ", "S " + unseen),
        "text first": (base(), unseen, " ", "f"), "in a form": (base(), "/Fm", " ", "f"), "as a pattern": (base(), "/P", " ", "f"), "clear text": (base(), "", " ", f"f /Clear gs BT /H 14 Tf 72 700 Td ({line}) Tj ET"),
        "white text under it": (base(), f"1 g BT /H 14 Tf 72 700 Td ({line}) Tj ET 0 g ", " f ", "f"), "text under a white box": (base(), f"BT /H 14 Tf 72 700 Td ({line}) Tj ET 1 g 60 690 400 30 re f 0 g ", " f ", "f"),
        "wider than the text": (base(wide=1.03), "", " f ", "f " + unseen), "narrower": (base(wide=.97), "", " f ", "f " + unseen),
        "a clip for a shading": (base(), "q ", " ", "W n /S sh Q " + unseen), "a clip for a picture": (base(), "q ", " ", "W n 400 0 0 40 60 690 cm /One Do Q " + unseen),
        "turned": (base(), "q 0 1 -1 0 800 0 cm ", " f ", "f " + unseen + "Q"),
    }
    letters = [c for c in line if c != " "]
    name = range(len("Patient"), len("Patient") + len(A[0].replace(" ", "")))
    for case, (drawn, head, between, tail) in cases.items():
        content = (head + between.join(drawn) + " " + tail) if head[:1] != "/" else between.join(drawn) + " f"
        text = content if head[:1] != "/" else ("/Fm Do " if head == "/Fm" else "/Pattern cs /P scn 0 0 612 792 re f 0 g ") + unseen
        for args in ((), ("--keep-places",)):
            m = page_doc(text, resources=things, more="/Rotate 0" if case != "turned" else "/Rotate 90")
            m.add("fm", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]>>", content.encode()).add("pt", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 612/YStep 792/Resources<<>>>>", content.encode())
            m.add("one", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\0").write("drawn.pdf")
            r = redact(f"drawn letters: {case}", "drawn.pdf", "drawn.out.pdf", "--text", A[0], *args)
            data = bytes_of("drawn.out.pdf")
            # by the second corner of each, whose height tells the letter
            numbers = [float(v) for v in re.findall(rb"-?\d+\.?\d*", b"\n".join(v.data() for _, v in objects(Pdf((WORK / "drawn.out.pdf").read_bytes())) if hasattr(v, "data")))]
            pairs = {(round(a * 5 + k), round(b * 5 + l)) for a, b in zip(numbers, numbers[1:]) for k in (-.3, .3) for l in (-.3, .3)}
            left = [i for i, d in enumerate(drawn) if (round(float(d.split()[3]) * 5), round(float(d.split()[4]) * 5)) in pairs]
            check(f"drawn letters: {case} {args}", not set(left) & set(name) and b"jane" not in data, (left, r.stderr))
            if "clip" not in case:
                check(f"drawn letters: {case} {args}, the others", len(left) >= len(letters) - len(name) - 1, (left, r.stderr))
            check(f"drawn letters: {case} {args}, said", b"roughly how long" in r.stderr or b"enough to guess" in r.stderr, r.stderr)
    # letters of a font that says something else, under the text that was recognised
    page_doc(f"BT /X 14 Tf 72 700 Td (Patient {A[0]} seen) Tj ET " + unseen.replace(" today", ""), fonts="/X {x}").add("x", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/ToUnicode {map}>>").add("map", "<<>>", to_unicode([(ord(c), chr(97 + (ord(c) * 7) % 26)) for c in set(line) if c != " "], 2)).write("drawn.pdf")
    r = redact("drawn letters: a font that says something else", "drawn.pdf", "drawn.out.pdf", "--text", A[0], status=6)
    data = bytes_of("drawn.out.pdf")
    check("drawn letters: a font that says something else", len(run("text", "drawn.out.pdf").stdout.decode().split()) <= 5 and data.count(b"tj") >= 1, run("text", "drawn.out.pdf").stdout)
    # an unseen text beside visible ones is set anew as before, and tells nothing
    twins = []
    for v in (A[0], B[0]):
        page_doc(f"BT /H 12 Tf 72 700 Td (Patient {v} came) Tj ET BT 3 Tr /H 12 Tf 72 640 Td (Patient {v} came) Tj ET 300 300 m 340 350 l 380 310 l 350 260 l 310 270 l h f").write("drawn.pdf")
        redact("drawn letters: none under it", "drawn.pdf", "drawn.out.pdf", "--text", v)
        twins.append((WORK / "drawn.out.pdf").read_bytes())
    check("drawn letters: none under it", twins[0] == twins[1])


def test_lists():
    """Lists as programs export them: the surname first, titles, degrees, counters, tabs, quotes, headings, old ends of lines."""
    page_doc(f"BT /H 12 Tf 72 700 Td (Patient {A[0]} came, and {B[0]} went.) Tj 0 -20 Td (Doe, John Q.) Tj 200 0 Td (Ana de la Cruz) Tj -200 -20 Td (Report of {A[1]}, for the First Name of all) Tj ET").write("list.pdf")
    clean = lambda t: " ".join(run("text", t).stdout.decode().split())
    (first, last), (one, two) = A[0].split(), B[0].split()
    for name, data, gone in (
        ("surname first", f"{last}, {first}\n{two}, {one}\n", (first, last, one, two)), ("tabs", f"{last}\t{first}\n{one}\t{two}\n", (first, last, one, two)), ("carriage returns", f"{last}, {first}\r{two}, {one}\r", (first, last, one, two)),
        ("titles and degrees", f"Mr. {first} {last}, MD\nDr. {two}, {one}, PhD\n", (first, last, one, two)), ("counters", f"1. {last}, {first}\n12) {one} {two}\n", (first, last, one, two)), ("quotes", f'"{last}","{first}"\n"{two}, {one}"\n', (first, last, one, two)),
        ("a heading", f"Last Name,First Name\n{last},{first}\n", (first, last)), ("a number beside it", f"{last},{first},{A[1]}\n", (first, last, A[1])), ("names of several words", "de la Cruz, Ana\nJohn Q. Doe\n", ("Cruz", "Doe")), ("without a comma", "de la Cruz Ana\n", ("Cruz",)),
        ("an ending", f"{last} Jr., {first}\n", (first, last)), ("a full list", "\n".join(f"Nobody{chr(97 + i)}, Some" for i in range(9)) + f"\n{last}, {first}\n", (first, last)),
    ):
        (WORK / "list.txt").write_bytes(data.encode())
        r = redact(f"lists: {name}", "list.pdf", "list.out.pdf", "--text-file", "list.txt")
        left = clean("list.out.pdf")
        check(f"lists: {name}", not any(g in left for g in gone), (left, r.stderr))
        check(f"lists: {name}, the rest", "First Name of all" in left and "Report of" in left, left)
        check(f"lists: {name}, no value is said", not any(g.encode() in r.stderr for g in gone), r.stderr)
        if name == "a full list":
            check("lists: most of it is not there", r.stderr.startswith(b"pdfblood: warning: only 1 of the 10 texts to remove was found"), r.stderr)
        if name == "surname first":
            check("lists: how it was read", b"2 texts were read as a name with the surname first" in r.stderr and b"nowhere" not in r.stderr, r.stderr)
    # with --everywhere the surname goes from where it stands alone, and the first name does not
    page_doc(f"BT /H 12 Tf 72 700 Td (Then {first} {last} came. Mr. {last} sat. {first} Smith stood.) Tj ET").write("list.pdf")
    redact("lists: everywhere", "list.pdf", "list.out.pdf", "--text", f"{last}, {first}", "--everywhere")
    check("lists: everywhere", last not in clean("list.out.pdf") and f"{first} Smith" in clean("list.out.pdf"), clean("list.out.pdf"))


def lines_of(rows, size=12):
    """Content with texts at places: (x, y, text)."""
    return "".join(f"BT /H {size} Tf {x} {y} Td ({t.replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj ET " for x, y, t in rows)


def test_exported_names():
    """One name as programs export it, against all the ways in which papers write it. What cannot be told from somebody else stays, and is told."""
    exports = {  # what the list says, and whether it has the middle name: 0 no, 1 its letter, 2 all of it
        "comma": ("{S}, {G}", 0), "comma and letter": ("{SU}, {GU} {m}", 1), "comma, letter and dot": ("{S}, {G} {m}.", 1), "comma and middle name": ("{S}, {G} {M}", 2), "plain": ("{G} {S}", 0), "letter between": ("{G} {m}. {S}", 1), "all three": ("{G} {M} {S}", 2),
        "no blank": ("{SU},{GU} {m}", 1), "tabs": ("{S}\t{G}\t{m}", 1), "tabs, first name first": ("{G}\t{m}\t{S}", 1), "columns": ("{SU}            {GU}        {m}", 1), "headings": ('"Last Name","First Name","MI"\n"{S}","{G}","{m}"', 1), "headings the other way": ("First,Middle,Last\n{G},{M},{S}", 2),
        "semicolons": ("ID;Nachname;Vorname;Geburtsdatum\n4711;{S};{G};14.03.1961", 0), "a number and a name": ('Patient ID,Patient Name\n00482917,"{S}, {G} {m}"', 1), "an ending": ("{S} Jr., {G} {m}", 1), "a degree": ("{S}, {G} {m}, MD", 1), "a title": ("Dr. {G} {m}. {S}, Ph.D.", 1), "short name": ("{S}, {G} ({N})", 0), "short name between": ('{G} "{N}" {S}', 0),
        "a number before it": ("00482917 {SU}, {GU} {m}", 1), "a number behind it": ("{S}, {G} {m} (00482917)", 1), "a date behind it": ("{SU}, {GU} {m}  03/14/1961  M", 1), "a counter": ("12. {S}, {G} {m}.", 1), "mail": ("{G} {S} <{mail}>", 0), "more mails": ("{G} {S} <{mail}>; Maren Oakley <maren@example.org>", 0), "mails with commas": ('"{S}, {G}" <{mail}>, "Oakley, Maren" <maren@example.org>', 0), "several people": ("{S}, {G} {m}; Oakley, Maren", 1),
    }
    goes = ("{G} {S}", "{GU} {SU}", "{G} {m}. {S}", "{G} {m} {S}", "{G} {M} {S}", "{S}, {G}", "{S}, {G} {m}.", "{S}, {G} {M}", "{S} {G}", "Mr. {G} {m}. {S}, Jr.", '{G} "{N}" {S}', "{G} ({N}) {S}")
    stays = ("{g}. {S}", "{S} {g}", "{g}. {m}. {S}", "{S}, {g}.", "{G} and {S}")
    stays_with_middle = ("{G} X. {S}", "{G} Xaver {S}", "{S}, {G} X", "{S}, {G} Xaver")
    others = ("{G} Ferngill", "Tomas {S}")
    for G, M, S, N in (("Quillon", "Arno", "Vexmoor", "Lonny"), ("Brisa", "Lou", "de la Cruz", "Bri"), ("Shea", "Tam", "Talmoor-Oakes", "Shay")):
        fill = lambda t: t.format(G=G, M=M, S=S, N=N, m=M[0], g=G[0], GU=G.upper(), SU=S.upper(), mail=f"{G.lower()}@example.org")
        page = lambda ways: page_doc(lines_of([(72, 740 - 50 * i, f"Record {i} of {fill(w)}, seen on Monday.") for i, w in enumerate(ways)]))
        page(goes).write("ways.pdf")
        for w in stays + stays_with_middle + others:
            page([w]).write(f"way{(stays + stays_with_middle + others).index(w)}.pdf")
        for name, (text, middle) in exports.items():
            (WORK / "export.txt").write_text(fill(text))
            r = redact(f"exports: {G}, {name}", "ways.pdf", "ways.out.pdf", "--text-file", "export.txt")
            left = run("text", "ways.out.pdf").stdout.decode()
            check(f"exports: {G}, {name}, text", not any(w.lower() in left.lower() for w in (G, S)) and left.count("seen on Monday") == len(goes), (left, r.stderr))
            if G != "Quillon" and name not in ("comma and letter", "plain"):
                continue
            for k, w in enumerate(stays + stays_with_middle + others):
                doubt = w in stays or w in stays_with_middle and middle
                gone = w in stays_with_middle and not middle
                # a surname with a hyphen is two as well: with both of them the first letter is enough, and somebody else who has both is told
                if "-" in S:
                    gone, doubt = gone or w in ("{g}. {S}", "{g}. {m}. {S}"), (doubt or w == "Tomas {S}") and w not in ("{g}. {S}", "{g}. {m}. {S}")
                r = redact(f"exports: {G}, {name}, {w}", f"way{k}.pdf", "way.out.pdf", "--text-file", "export.txt", status=6 if doubt else 0)
                left = run("text", "way.out.pdf").stdout.decode()
                check(f"exports: {G}, {name}, {w}, text", (S not in left) if gone else fill(w) in left and (not doubt or b"page 1" in r.stderr), (left, r.stderr))
    # the letter alone in the list, and somebody else's names before and behind a comma or a semicolon
    for text, given, status in (("Counsel: Adam Smith, John Roe, Mary Lee.", "John Smith", 6), ("Counsel: Adam Smith; John Roe", "John Smith", 6), ("Counsel: A. Smith, John Roe", "John Smith", 6), ("Seen: Rosalind Vexmoor, Quillon Ferngill", "Quillon Vexmoor", 6)):
        page_doc(lines_of([(72, 700, text)])).write("two.pdf")
        r = redact(f"two people: {text}", "two.pdf", "two.out.pdf", "--text", given, status=status)
        check(f"two people: {text}, text", text in run("text", "two.out.pdf").stdout.decode(), r.stderr)
    page_doc(lines_of([(72, 700, "By Quillon Vexmoor, Quillon Ferngill, Brisa Talmoor")])).write("two.pdf")
    for given in ("Quillon Vexmoor", "Vexmoor, Quillon"):
        redact(f"two people with one first name: {given}", "two.pdf", "two.out.pdf", "--text", given)
        left = run("text", "two.out.pdf").stdout.decode()
        check(f"two people with one first name: {given}, text", "Quillon Ferngill" in left and "Vexmoor" not in left, left)
    for text in ("Patient Smith, John Roe Hospital", "A. Smith, John", "Dr. Smith, John was here", "Counsel: Adam Roe; Smith, John"):
        page_doc(lines_of([(72, 700, text)])).write("two.pdf")
        redact(f"one person: {text}", "two.pdf", "two.out.pdf", "--text", "John Smith")
        check(f"one person: {text}, text", "Smith" not in run("text", "two.out.pdf").stdout.decode(), run("text", "two.out.pdf").stdout)


def test_first_letters():
    """`Q. Vexmoor` goes where the whole name stands in the paper too, on whatever page; where it does not, the short form stays and is told."""
    def pages(*texts):
        m = Maker()
        m.add("root", "<</Type/Catalog/Pages {tree}/Outlines {o}>>")
        m.add("o", "<</First {o1}/Last {o1}/Count 1>>")
        m.add("o1", f"<</Title(Report on {texts[-1][0]})/Parent {{o}}/Dest[{{p0}}/Fit]>>")
        m.add("tree", f"<</Type/Pages/Count {len(texts)}/Kids[{' '.join('{p%d}' % i for i in range(len(texts)))}]>>")
        m.add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
        for i, lines in enumerate(texts):
            m.add(f"p{i}", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{c{i}}}/Resources<</Font<</H {{helv}}>>>>>>")
            m.add(f"c{i}", "<<>>", lines_of([(72, 700 - 60 * k, f"{t} (line {k})") for k, t in enumerate(lines)]).encode())
        m.write("first.pdf")
    short = ("Q. Vexmoor", "Q Vexmoor", "Q. A. Vexmoor", "Vexmoor, Q.", "Vexmoor, Q. A.", "Vexmoor Q", "VEXMOOR, Q")
    others = ("Q. X. Vexmoor", "B. Q. Vexmoor", "Vexmoor, Q. X.")
    for given in ("Vexmoor, Quillon Arno", "Quillon A. Vexmoor"):
        for t in short + others:
            goes = t in short
            pages([f"Seen: {t}"], ["Seen: Quillon Vexmoor", "Nothing else"], [f"{t}"])
            r = redact(f"first letters: {given}, {t}", "first.pdf", "first.out.pdf", "--text", given, status=0 if goes else 6)
            left = run("text", "first.out.pdf").stdout.decode()
            check(f"first letters: {given}, {t}, text", (t not in left) == goes and not (goes and re.search(r"\bA\.", left)) and "Nothing else" in left and left.count("(line") == 4, (left, r.stderr))
            if goes:
                hunt(f"first letters: {given}, {t}", "first.out.pdf", ("Vexmoor",))
        pages(["Seen: Q. Vexmoor"], ["Mail quillon.vexmoor@example.org"], ["Nobody"])
        r = redact(f"first letters: {given}, no whole name", "first.pdf", "first.out.pdf", "--text", given, status=6)
        check(f"first letters: {given}, no whole name, text", "Q. Vexmoor" in run("text", "first.out.pdf").stdout.decode() and b"on page 1" in r.stderr, r.stderr)
    # two short forms with a comma between are no surname with a first name behind it
    for whole in (False, True):
        pages(["Q Vexmoor, Quillon V. was here"], ["Quillon Vexmoor" if whole else "Nobody"])
        redact(f"first letters: two short forms, {whole}", "first.pdf", "first.out.pdf", "--text", "Quillon Vexmoor", status=0 if whole else 6)
        left = run("text", "first.out.pdf").stdout.decode()
        check(f"first letters: two short forms, {whole}, text", ("Q Vexmoor, Quillon V. was" in left) != whole and ("Quillon" in left) != whole, left)
    # two people of the list with one letter and one surname; and what only looks like a short form
    pages(["Quillon Vexmoor and Q. Vexmoor"], ["Nobody"])
    (WORK / "first.txt").write_text("Vexmoor, Quillon\nVexmoor, Quentin\n")
    redact("first letters: two people", "first.pdf", "first.out.pdf", "--text-file", "first.txt")
    check("first letters: two people, text", "Vexmoor" not in run("text", "first.out.pdf").stdout.decode())
    pages(["Patient name: Quillon Vexmoor", "Q. Vexmoor sat"], ["Nobody"])
    redact("first letters: a profile", "first.pdf", "first.out.pdf", "--profile", "hipaa")
    check("first letters: a profile, text", "Vexmoor" not in run("text", "first.out.pdf").stdout.decode(), run("text", "first.out.pdf").stdout)
    pages(["By A. Vexmoor, Rosalind Talmoor and Anna Vexmoor"], ["Nobody"])
    redact("first letters: two authors", "first.pdf", "first.out.pdf", "--text", "Anna Vexmoor")
    left = run("text", "first.out.pdf").stdout.decode()
    check("first letters: two authors, text", "Vexmoor" not in left and "Rosalind Talmoor" in left, left)
    pages(["Anna Vexmoor came", "A. Vexmoor, Rosalind", "Vexmoor A4 paper"], ["Nobody"])
    redact("first letters: others", "first.pdf", "first.out.pdf", "--text", "Anna Vexmoor", status=6)
    left = run("text", "first.out.pdf").stdout.decode()
    check("first letters: others, text", "A. Vexmoor, Rosalind" in left and "Vexmoor A4" in left, left)


def paper(*pages, name="one.pdf", width=612):
    """Pages with lines at places, (x, y, size, text), in a font that says of each letter what it is, whatever its script."""
    m = Maker()
    m.add("root", "<</Type/Catalog/Pages {tree}>>")
    m.add("tree", f"<</Type/Pages/Count {len(pages)}/Kids[{' '.join('{p%d}' % i for i in range(len(pages)))}]>>")
    f = Subset(m, "sub", True)
    for i, lines in enumerate(pages):
        m.add(f"p{i}", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 {width} 792]/Contents {{c{i}}}/Resources<</Font<</S {{sub}}>>>>>>")
        m.add(f"c{i}", "<<>>", "\n".join(f"BT /S {z} Tf {x} {y} Td {f.show(t)} Tj ET" for x, y, z, t in lines).encode())
    f.finish()
    return m.write(name)


def both_ways(name, given, gone=(), stays=(), status=0, words=b"", way="--text-file"):
    """The list by itself, and `pii` with the list and `redact --from` behind it: both have to take and to tell the same."""
    (WORK / "one.txt").write_text("\n".join(given) + "\n")
    a = redact(name, "one.pdf", "one.out.pdf", "--text-file", "one.txt", status=status)
    left = run("text", "one.out.pdf").stdout.decode()
    check(f"{name}: text", not any(g in left for g in gone) and all(s in left for s in stays), (left[-600:], a.stderr))
    check(f"{name}: said", words in a.stderr, a.stderr)
    listed = run("pii", "one.pdf", "--text-file", "one.txt", "--types", "iban", "--json")
    (WORK / "one.json").write_bytes(listed.stdout)
    b = redact(f"{name}: by finds", "one.pdf", "one.from.pdf", "--from", "one.json", status=status)
    left = run("text", "one.from.pdf").stdout.decode()
    check(f"{name}: by finds, text", not any(g in left for g in gone) and all(s in left for s in stays), (left[-600:], b.stderr))


RUNNING = ["the court then heard the parties and went on with them", "and a paper was read to all who sat there on that day", "so that nobody could say later what had been said of it"]


def test_one_search():
    """One search for a person over lines, columns, notes and pages, whichever of them a name goes over and whatever part of it stands there."""
    name, others = ["Quillon Vexmoor"], ("Harbour Mills", "Letterhead")
    body = lambda n, y=700, x=72, size=11: [(x, y - 14 * i, size, RUNNING[i % 3]) for i in range(n)]
    feet = lambda page: [(72, 60, 9, f"Harbour Mills annual report, page {page}")]
    heads = [(72, 760, 9, "Letterhead of the Harbour Mills")]
    # over the end of a page: a middle letter, a middle name, a hyphen, a comma, with heads and feet that repeat
    for what, one, two in (("a letter", "and it was said by Quillon A.", "Vexmoor on the next day"), ("a middle name", "and it was said by Quillon Anselm", "Vexmoor on the next day"), ("a middle name behind the end", "and it was said by Quillon", "Anselm Vexmoor on the next day"),
                           ("a hyphen", "and it was said by Quillon Vex-", "moor on the next day"), ("a comma", "it was signed there by Vexmoor,", "Quillon on the next day")):
        paper(heads + body(20) + [(72, 420, 11, one)] + feet(1), heads + [(72, 700, 11, two)] + body(20, 686) + feet(2), heads + body(9) + feet(3))
        both_ways(f"one search: a page, {what}", name, ("Quillon", "Vexmoor", "moor on"), others)
    # notes go on in the notes, and the text in the text
    paper(body(20) + [(72, 420, 11, "and it was said by Quillon"), (72, 200, 8, "1 A note of the first page, by Brisa")], [(72, 700, 11, "Vexmoor on the next day")] + body(20, 686) + [(72, 200, 8, "Talmoor and by nobody else"), (72, 190, 8, "2 Another note")])
    both_ways("one search: notes", [*name, "Brisa Talmoor"], ("Quillon", "Vexmoor", "Brisa", "Talmoor"), ("Another note", "nobody else"))
    # columns that stand closer than wide blanks do, whose lines are not at one height, with a short paragraph and the raised numbers of notes
    left = [(57, 700 - 9.3 * i, 8, "so that the paper went to the clerk and was read again") for i in range(40)]
    right = [(310, 700 - 9.3 * i - (3 if shift else 0), 8, "and then a second one came which nobody had asked for") for shift in (0,) for i in range(40)]
    for shift in (0, 4):
        for what, one, two in (("a middle name", "and in the end there was only the word of Quillon Anselm", "Vexmoor as clerk of the harbour, who had not been there"), ("a letter", "and in the end there was only the word of Quillon A.", "Vexmoor as clerk of the harbour, who had not been there")):
            paper([(72, 760, 9, "Harbour Mills v. Doe")] + left + [(57, 700 - 9.3 * 40, 8, one), (57, 700 - 9.3 * 12, 8, "")][:1] + [(310, 709.3 - shift, 8, two)] + [(x, y - shift, z, t) for x, y, z, t in right if not 560 < y < 575])
            both_ways(f"one search: columns, {what}, {shift}", name, ("Quillon", "Vexmoor"), ("Harbour Mills", "nobody had asked"))
    paper(body(3) + [(72, 640, 11, "and it was said by Quillon Vexmoor"), (248, 644, 7, "12"), (260, 640, 11, "and Quillon"), (72, 626, 11, "Vexmoor again")])
    both_ways("one search: a raised number", name, ("Quillon", "Vexmoor"), ("again",))
    # what stands in the same line, the same column or the next cell without being the person
    paper([(72, 700, 9, "To: Talmoor, Brisa"), (72, 690, 9, "Cc: Zedwick, Ottavian; Vexmoor, Maren"), (72, 680, 9, "Subject: Lease"), (72, 660, 9, "Please see the draft and say what you think of it."), (72, 650, 9, "Best,"), (72, 640, 9, "Quillon"), (72, 600, 9, "From: Quillon Vexmoor")])
    both_ways("one search: names of a mail", ["Quillon Vexmoor", "Brisa Talmoor", "Ottavian Zedwick"], ("Quillon Vexmoor", "Talmoor", "Zedwick"), ("Vexmoor, Maren",))


def test_broken_texts():
    """A name that is broken by the end of a page or a column, or within one, with everything at the break that is no running text: the table of its kinds.
    Each by a list, by the finds of `pii` with the list, and by a profile that knows the name from another place."""
    size, step = 11, 14
    def lines(x, y, n, first=None, last=None):
        texts = [RUNNING[k % 3] for k in range(n)]
        if first:
            texts[0] = first + " " + " ".join(texts[0].split()[2:])
        if last:
            texts[-1] = " ".join(texts[-1].split()[2:]) + " " + last
        return [(x, y - step * k, size, t) for k, t in enumerate(texts)]
    table = lambda x, y: [(x + 130 * c, y - step * r, size, t) for r, row in enumerate((("Item", "Sum"), ("Boat", "12"), ("Rope", "7"))) for c, t in enumerate(row)]
    wide_table = lambda x, y: [(x + 90 * c, y - step * r, size, t) for r, row in enumerate((("Item", "Mast", "Sum"), ("Boat of oak", "one", "12"), ("Rope", "none", "7"), ("Sail", "two", "31"))) for c, t in enumerate(row)]
    note = lambda x, y: [(x + 6, y, size, "Note to the reader"), (x + 6, y - step, size, "All sums are in pounds.")]
    caption = lambda x, y: [(x, y, 9, "Figure 2. The harbour in the year of the flood")]
    small = lambda x, y: [(x, y, 8, "1 A note at the foot, which says where all of this was read"), (x, y - 10, 8, "and by whom it was printed.")]
    head = lambda x, y: [(x, y, size, "Mr. Tim Lee"), (x + 230, y, size, "Page 2")]
    person = [(72, 740, size, "Patient Name: Quillon Vexmoor"), (300, 740, size, "DOB 03/14/1962"), (400, 740, size, "SSN 536-22-8147")]
    end, top = 700 - step * 20, 700
    # what stands under the last line of a page, on pages between, and over the first line of the next one
    kinds = {
        "nothing": ([], [], []), "a table over it": ([], [], table), "a wide table over it": ([], [], wide_table), "a table under it": (table, [], []), "tables on both sides": (table, [], wide_table), "a note in a box under it": (note, [], []), "a note in a box over it": ([], [], note),
        "a caption": (caption, [], caption), "notes at the foot": (small, [], []), "a head from page 2 on": ([], [], head), "an empty page": ([], [[]], []), "a page with a table": ([], [table(72, 700)], []), "an empty page and a table": ([], [[]], table), "a table, a note and a caption": (table, [], lambda x, y: note(x, y) + caption(x, y - 40)),
    }
    at = lambda made, x, y: made(x, y) if callable(made) else []
    for kind, (under, between, over) in kinds.items():
        for first, second in (("Quillon", "Vexmoor"), ("Quillon A.", "Vexmoor"), ("Vexmoor,", "Quillon")):
            what = f"broken: a page, {kind}, {first}"
            paper(person + lines(72, 700, 20, last=first) + at(under, 72, end - 40), *between, at(over, 72, 740) + lines(72, 740 - 5 * step - 20 if callable(over) else top, 12, first=second))
            both_ways(what, ["Quillon Vexmoor"], ("Quillon", "Vexmoor"), ("the court then heard",))
            r = run("redact", "one.pdf", "-o", "one.out.pdf", "--force", "--profile", "hipaa")
            left = run("text", "one.out.pdf").stdout.decode()
            check(f"{what}: by a profile, text", r.returncode in (0, 6) and "Quillon" not in left and "Vexmoor" not in left, (r.returncode, left[-900:], r.stderr))
    # the same in columns: under the last line of the left one, over the first line of the right one, and within the left one
    for kind, (under, between, over) in kinds.items():
        if between or kind == "a head from page 2 on":
            continue
        for where in ("the end of a column", "within a column"):
            what = f"broken: {where}, {kind}"
            if where == "the end of a column":
                left = lines(40, 700, 20, last="Quillon") + at(under, 40, end - 40)
                right = at(over, 330, 700) + lines(330, 700 - 5 * step - 20 if callable(over) else 700, 22, first="Vexmoor")
            else:
                left = lines(40, 700, 12, last="Quillon") + at(under or over, 40, 700 - 12 * step - 26) + lines(40, 700 - 12 * step - 26 - 5 * step - 20 if callable(under or over) else 700 - 12 * step, 14, first="Vexmoor")
                right = lines(330, 700, 34)
            paper(person + left + right)
            both_ways(what, ["Quillon Vexmoor"], ("Quillon", "Vexmoor"), ("the court then heard",))
            r = run("redact", "one.pdf", "-o", "one.out.pdf", "--force", "--profile", "hipaa")
            left = run("text", "one.out.pdf").stdout.decode()
            check(f"{what}: by a profile, text", r.returncode in (0, 6) and "Quillon" not in left and "Vexmoor" not in left, (r.returncode, left[-900:], r.stderr))
    # where running text stands between them nobody can tell, and it is never said that the name is nowhere
    paper(lines(72, 700, 20, last="Quillon"), lines(72, 690, 8, first="Later") + lines(72, 690 - 11 * step, 10, first="Vexmoor"))
    both_ways("broken: running text between", ["Quillon Vexmoor"], (), ("Quillon", "Vexmoor"), 6, b"in two halves, one at the end of a text")
    check("broken: running text between, said", b"nowhere" not in redact("broken: said", "one.pdf", "one.out.pdf", "--text", "Quillon Vexmoor", status=6).stderr, "found nowhere")


# small pictures of bars: the whole one and its upper half, as fax (T.6), and the same half as large as JPEG and JPEG 2000
BARS = {
    "fax": "JqB4b/8vy/L8vy///////////////////////////xERH//80eXH5cf5cf+XH/5cf/5cf/+XH//5cf//////////////////////////iIiIiI/ABABA",
    "fax_top": "JqB4b/8vy/L8vy///////////////////////////xERH/gAgAg=",
    "jpeg": "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDACgcHiMeGSgjISMtKygwPGRBPDc3PHtYXUlkkYCZlo+AjIqgtObDoKrarYqMyP/L2u71////m8H////6/+b9//j/wAALCAAYACABAREA/8QAFwABAQEBAAAAAAAAAAAAAAAAAwQBAv/EACoQAAIBAwMBBwUBAAAAAAAAAAECAwAEERITITEUFSMyUVKBBSJhcZHR/9oACAEBAAA/AGku51vryMP9kcJdBgcHA/2pu8Lruve3fE3tGdI6ac+lU9rn787Nr8L24Htz1/dL9IuJbm1Z5m1MHIzgDjA9KZWtZJGIVC7MYmOjkkDkH4Fakdo8YREhZGJYAAEHHBNJsxbu7tpue/SM/wBrY444l0xoqDOcKMVHb28qSEsuB2p5Oo8pUgGihtJ1sVjZMOIZUIyOpIxXT29yLNliBWXZiQYYA5BOefmnkF0HzFnBnUnkeTSM9fzmv//Z",
    "jpx": "AAAADGpQICANCocKAAAAFGZ0eXBqcDIgAAAAAGpwMiAAAAAtanAyaAAAABZpaGRyAAAAGAAAACAAAQcHAAAAAAAPY29scgEAAAAAABEAAAKqanAyY/9P/1EAKQAAAAAAIAAAABgAAAAAAAAAAAAAACAAAAAYAAAAAAAAAAAAAQcBAf9SAAwAAAABAAQEBAAB/1wAEEBASEhQSEhQSEhQSEhQ/2QAJQABQ3JlYXRlZCBieSBPcGVuSlBFRyB2ZXJzaW9uIDIuNS40/5AACgAAAAACLAAB/5PPtBQE8/StqcfaCx9oJD7QMAZ3k5qfDC7/fwgmX8/AOn4B8fgHAB55zFkxDYzFN4JG5noxD+W86ZgwFBH4wpiKlorjHAcFqDs/PaeQHpQ1zL/fmbz8DKPwNhai9JxDxfeKWYYi161Ww9ZKtRv8lbZGEKA2/v36b9G0pMEySJC6a3z151dzCONHFER3w68L4Useda0daYneQwLHnWfyE4DZ+fHqpcSTmr2jfuIU/tqJxcjhNt+qH7mK8DjpSIGm4smq4xifBhBUys1TN9MJHOiwBEK8Uf2jyh9jylN9BfoSfBkzSTKQ+1c1HomOuTXsa7ShXeizwl95tt+dKT8EePwQgI7iz4Tbf2C/qykBKv0npcQryCjymSNEQU9VvDc5+Caq39KGsT3EL9LwZi/7iA4YXTmkxkgg+BFfO274NS5nfIY7GhITbtK4cXF6t/SpS70XX0dPnVwKDNEyLSj7eh9DjI6Fk02R+z+BEXWsn0mumn05OB3/B+Nw/wERdayfSa6afTk4JTGTh7P4ERdayfSa6afTk38nXkDZITvaeihGwvcGU61VrpJJU8R/O9kqdd26Mb5v2/jJ3hBVfsMHOOcLGyUS1Tu+6GwGbJBqilBT25lte4GntzIhyP8TsnCEcZEQzPawQJ1ZtG039Ghq3pIP8u7rxyQqs7O+2M01JzAn51xqZ66uAGLXHuRKnQYUrBYkrjw0z5/jA8Ms58lcX//Z",
    "jpx_top": "AAAADGpQICANCocKAAAAFGZ0eXBqcDIgAAAAAGpwMiAAAAAtanAyaAAAABZpaGRyAAAADAAAACAAAQcHAAAAAAAPY29scgEAAAAAABEAAAGDanAyY/9P/1EAKQAAAAAAIAAAAAwAAAAAAAAAAAAAACAAAAAMAAAAAAAAAAAAAQcBAf9SAAwAAAABAAMEBAAB/1wADUBASEhQSEhQSEhQ/2QAJQABQ3JlYXRlZCBieSBPcGVuSlBFRyB2ZXJzaW9uIDIuNS40/5AACgAAAAABCAAB/5PPtCgCCnjQeEZP9ZJ/z8AqfgDR+AKAF77xWFDW0zfjkwvxlEtR8w66oyEr35jU/AYn5jwR38xT/OcWU6cPxljhVzRxFpGXmR35xnftPxMKe2OZfGs8zi7m9LUtGQJuzQt85tFpFSA56eIGBhFbB8YvPoIBGO4Sf/TbAJCkne4wFWSwv8/BAn4DUPtFAAj6gMTWBILURCk8tB+MeGheB/8ijCxW4E2ut+cn4MOwGvmU28da9n8QslJ4Gk//FdSLyj8n/0rqRc6Gp/9K6kMnXkDcbLBKnjPuLWo1ik/jIJahtqBxekw27xJckzw5itnlqIqUFkDmP/8EWf9//9k=",
}


def test_picture_tails():
    """Rows of a picture that no page shows, and what stands behind its end, are not in the new file: of a fax, JBIG2, JPEG and JPEG 2000."""
    bars = {k: base64.b64decode(v) for k, v in BARS.items()}
    secret = b"412-55-7093 behind the end"
    def picture(name, data, head, height, width=64):
        m = page_doc("BT /H 12 Tf 60 700 Td (Patient Jane Roe) Tj ET q 200 0 0 75 60 500 cm /Im Do Q", resources="/XObject<</Im {im}>>")
        m.add("im", f"<</Type/XObject/Subtype/Image/Width {width}/Height {height}/ColorSpace/DeviceGray{head}>>", data).write("tail.pdf")
        redact(f"picture tails: {name}", "tail.pdf", "tail.out.pdf", "--text", "Jane Roe")
        got = [(v, v.raw if hasattr(v, "raw") else b"") for _, v in objects(Pdf((WORK / "tail.out.pdf").read_bytes())) if hasattr(v, "data") and str(v.get("Subtype", "")).endswith("Image")]
        out = (WORK / "tail.out.pdf").read_bytes()
        # one that has another page is no picture that a PDF can show, and goes whole
        check(f"picture tails: {name}, one picture", len(got) == (0 if "second page" in name else 1), len(got))
        return out
    g4 = "/BitsPerComponent 1/Filter/CCITTFaxDecode/DecodeParms<</K -1/Columns 64>>"
    # as it is, when it holds no more than it shows
    check("picture tails: a fax by itself stays packed", bars["fax_top"] in picture("a fax by itself", bars["fax_top"], g4, 24), "written anew")
    out = picture("a fax with more rows", bars["fax"], g4, 24)
    check("picture tails: a fax with more rows, gone", bars["fax"][-30:] not in out and b"FlateDecode" in out, "still there")
    for what, tail in (("a second fax", bars["fax"]), ("a text", secret)):
        out = picture(f"{what} behind a fax", bars["fax_top"] + tail, g4, 24)
        check(f"picture tails: {what} behind a fax, gone", tail[-20:] not in out, "still there")
    # JBIG2: a page, a region coded as a fax, and what can stand beside them
    word = lambda *v: struct.pack(f">{len(v)}I", *v)
    segment = lambda number, kind, body, page=1: word(number) + bytes((kind, 0, page)) + word(len(body)) + body
    page = lambda h: segment(0, 48, word(64, h, 0, 0) + b"\0\0\0")
    region = lambda h, fax: segment(1, 38, word(64, h, 0, 0) + b"\0\1" + fax)
    jbig2 = "/BitsPerComponent 1/Filter/JBIG2Decode"
    good = page(24) + region(24, bars["fax_top"])
    check("picture tails: JBIG2 by itself stays packed", good in picture("JBIG2 by itself", good, jbig2, 24), "written anew")
    for what, data, tail in (("more rows", page(48) + region(48, bars["fax"]), bars["fax"][-30:]), ("a remark", good + segment(2, 62, word(0x20000000) + secret), secret), ("a second page", good + segment(2, 49, b"") + segment(3, 48, word(64, 48, 0, 0) + b"\0\0\0", 2) + segment(4, 38, word(64, 48, 0, 0) + b"\0\1" + bars["fax"], 2), bars["fax"][-30:]), ("a text behind it", good + secret, secret)):
        check(f"picture tails: JBIG2 with {what}, gone", tail not in picture(f"JBIG2 with {what}", data, jbig2, 24), "still there")
    # the others say their size themselves: what the dictionary does not show some viewers show all the same
    for what, head, whole, top in (("JPEG", "/BitsPerComponent 8/Filter/DCTDecode", bars["jpeg"], None), ("JPEG 2000", "/Filter/JPXDecode", bars["jpx"], bars["jpx_top"])):
        out = picture(f"{what} with more rows", whole, head, 12, 32)
        check(f"picture tails: {what} with more rows, gone", whole[-40:-4] not in out and b"FlateDecode" in out, "still there")
        first = top or whole
        out = picture(f"a text behind {what}", first + secret, head, 12 if top else 24, 32)
        check(f"picture tails: a text behind {what}, gone", secret not in out, "still there")
    out = picture("a second JPEG 2000", bars["jpx_top"] + bars["jpx"], "/Filter/JPXDecode", 12, 32)
    check("picture tails: a second JPEG 2000, gone", bars["jpx"][-40:-4] not in out and b"JPXDecode" in out, "still there")


def test_pages_of_shapes():
    """A page whose letters are drawn as shapes was not searched: status 6 whenever something was looked for. A figure beside text is no such page."""
    # six letters of different width and height, by themselves and in words of five
    letter = lambda w, h: f"0 0 m 0 {h} l {w / 3:.2f} {h + 1} {w} {h + 1} {w} {h * .7:.2f} c {w} {h * .4:.2f} {w * .6:.2f} {h * .4:.2f} 1 {h * .4:.2f} c {w * .8:.2f} {h * .4:.2f} {w} {h * .2:.2f} {w} 0 c {w - 1} 0 l h f"
    kinds = [letter(w, h) for w, h in ((5, 5), (4, 8), (6, 5), (3, 5), (5, 8), (4.5, 5))]
    shapes = lambda x0, y0, rows, n: " ".join(f"q 1 0 0 1 {x0 + 7 * k} {y0 - 14 * r} cm {kinds[(5 * k + 3 * r + k * k) % 6]} Q" for r in range(rows) for k in range(n) if k % 6 != 5)
    def two(second):
        m = Maker().add("root", "<</Type/Catalog/Pages {tree}>>").add("tree", "<</Type/Pages/Count 2/Kids[{a}{b}]>>").add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
        for k, c in (("a", "BT /H 12 Tf 60 700 Td (Patient Jane Roe, SSN 412-55-7093) Tj ET"), ("b", second)):
            m.add(k, f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{c{k}}}/Resources<</Font<</H {{helv}}>>>>>>").add(f"c{k}", "<<>>", c.encode())
        m.write("shapes.pdf")
    two(shapes(60, 720, 40, 60))
    for args, status in ((("--text", "Jane Roe"), 6), (("--types", "ssn"), 6), (("--area", "1:0,0,100,100"), 0)):
        r = redact(f"shapes: {args[0]}", "shapes.pdf", "shapes.out.pdf", *args, status=status)
        check(f"shapes: {args[0]}, said", b"the letters on page 2 are drawn as shapes" in r.stderr, r.stderr)
    r = run("pii", "shapes.pdf")
    check("shapes: pii", r.returncode == 6 and b"the letters on page 2 are drawn as shapes" in r.stderr, (r.returncode, r.stderr))
    text = " ".join(f"BT /H 11 Tf 60 {380 - 14 * k} Td ({RUNNING[k % 3]}) Tj ET" for k in range(20))
    two(shapes(60, 720, 6, 60) + " " + text)
    r = redact("shapes: a figure beside text", "shapes.pdf", "shapes.out.pdf", "--text", "Jane Roe")
    check("shapes: a figure beside text, said", b"some letters on page 2 are drawn as shapes" in r.stderr, r.stderr)


def test_fields_on_two_pages():
    """A field object that two pages show is written once: an area on either page counts. And the caption of a button that no drawing shows goes under an area."""
    first, second, number = "1:55,165,300,195", "2:55,165,300,195", "412-55-7093"
    tick = '<</Type/Annot/Subtype/Widget/FT/Btn/T(t)/V/Positive/AS/Positive/Rect[60 600 260 620]/AP<</N<</Positive {on}/Off {off}>>>>>>'
    value = f"<</Type/Annot/Subtype/Widget/FT/Tx/T(t)/V({number})/DV({number})/Rect[60 600 260 620]/DA(/H 12 Tf 0 g)>>"
    button = f"<</Type/Annot/Subtype/Widget/FT/Btn/Ff 65536/T(b)/Rect[60 600 260 620]/MK<</CA({number})/RC({number})/AC({number})>>>>"
    def two(field, both):
        m = Maker().add("root", "<</Type/Catalog/Pages {tree}/AcroForm<</Fields[{f}]/DA(/H 12 Tf 0 g)/DR<</Font<</H {helv}>>>>>>>>").add("tree", "<</Type/Pages/Count 2/Kids[{a}{b}]>>").add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
        for k in "ab":
            m.add(k, f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{c}}/Resources<</Font<</H {{helv}}>>>>{'/Annots[{f}]' if both or k == 'a' else ''}>>")
        m.add("c", "<<>>", b"BT /H 12 Tf 60 740 Td (A form) Tj ET").add("f", field)
        form = "<</Type/XObject/Subtype/Form/BBox[0 0 200 20]>>"
        m.add("on", form, b"0 0 m 10 10 l S").add("off", form, b"").write("twice.pdf")
    for area in (first, second):
        two(tick, True)
        redact(f"two pages: a tick, {area[0]}", "twice.pdf", "twice.out.pdf", "--area", area)
        check(f"two pages: a tick, {area[0]}, gone", b"/v/positive" not in bytes_of("twice.out.pdf") and b"/as/positive" not in bytes_of("twice.out.pdf"))
        two(value, True)
        redact(f"two pages: a text, {area[0]}", "twice.pdf", "twice.out.pdf", "--area", area)
        check(f"two pages: a text, {area[0]}, gone", number.encode() not in bytes_of("twice.out.pdf"))
        two(button, True)
        redact(f"two pages: a button, {area[0]}", "twice.pdf", "twice.out.pdf", "--area", area)
        check(f"two pages: a button, {area[0]}, gone", number.encode() not in bytes_of("twice.out.pdf"))
    two(tick, True)
    redact("two pages: an area beside it", "twice.pdf", "twice.out.pdf", "--area", "2:300,300,400,400")
    check("two pages: an area beside it, it stays", b"positive" in bytes_of("twice.out.pdf"))
    two(button, False)
    redact("two pages: a caption stays without an area", "twice.pdf", "twice.out.pdf", "--area", "1:300,300,400,400")
    check("two pages: a caption stays without an area, text", number.encode() in bytes_of("twice.out.pdf"))


def test_figures_far_apart():
    """Several different letters without names in one line are no bullets, however far apart they stand; one that comes again is one."""
    for gap, signs, status in ((40, "412557093", 6), (90, "412557093", 6), (40, "111111", 0)):
        m = page_doc("BT /H 12 Tf 60 740 Td (Patient Jane Roe) Tj ET " + " ".join(f"BT /T3 12 Tf {60 + gap * k} 700 Td (\\{1 + int(c):03o}) Tj ET" for k, c in enumerate(signs) if 60 + gap * k < 600), fonts="/T3 {t3}")
        m.add("t3", "<</Type/Font/Subtype/Type3/FontBBox[0 0 600 700]/FontMatrix[.001 0 0 .001 0 0]/FirstChar 1/LastChar 10/Widths[" + "600 " * 10 + "]/Encoding<</Type/Encoding/Differences[1 " + "".join(f"/g{k}" for k in range(10)) + "]>>/CharProcs<<" + "".join(f"/g{k} {{g{k}}}" for k in range(10)) + ">>>>")
        for k in range(10):
            m.add(f"g{k}", "<<>>", f"600 0 0 0 600 700 d1 {50 * k} 0 m 500 {60 * k + 50} l {40 * k + 20} 700 l 80 {30 * k + 10} l h f".encode())
        m.write("comb.pdf")
        r = redact(f"far apart: {signs}, {gap}", "comb.pdf", "comb.out.pdf", "--text", "Jane Roe", status=status)
        check(f"far apart: {signs}, {gap}, said", (b"characters cannot be told" in r.stderr) == (status == 6), r.stderr)


def test_beside_and_between():
    """A letter in a cell beside a name; halves in fields with another between them; a title, a further first name and an address with a name; and what is parted
    over a page of other things."""
    # a letter in a cell of its own, near and far, with a rule between, and in the text of the name
    for name in ("Mark Stone", "Quillon Vexmoor", "Nuria Esteban Coll"):
        one = name[0]
        for gap in (9, 40):
            paper([(72, 700, 11, "Name"), (72, 680, 11, name), (72 + 6.4 * len(name) + gap, 680, 11, one), (400, 680, 11, "34"), (72, 660, 11, "Somebody"), (400, 660, 11, "31")])
            both_ways(f"a letter {gap} points beside {name.split()[0]}", [name], (name,), (one, "34", "31"))
    for x in (134.5, 0):
        # Helvetica: `Mark Stone` is 53.8 wide at 11 points, so that six points are left, with a rule in them or without
        rule = f"{x} 670 m {x} 695 l S" if x else ""
        page_doc(f"{rule} BT /H 11 Tf 77.7 680 Td (Mark Stone) Tj ET BT /H 11 Tf 138 680 Td (M) Tj ET BT /H 11 Tf 300 680 Td (34) Tj ET").write("one.pdf")
        redact("a letter behind a rule", "one.pdf", "one.out.pdf", "--text", "Mark Stone")
        left = run("text", "one.out.pdf").stdout.decode().split()
        check(f"a letter behind a rule, {x}", ("M" in left) == bool(x) and "Stone" not in left, left)
    # the halves of a name in two fields, with a date between them
    fields = [("Last name", "Vexmoor"), ("Date of birth", "03/14/1961"), ("First name", "Quillon")]
    for some in (fields, [fields[0], fields[2]]):
        m = Maker().add("root", "<</Type/Catalog/Pages {tree}/AcroForm<</Fields[%s]/DA(/H 11 Tf 0 g)/DR<</Font<</H {helv}>>>>>>>>" % "".join("{f%d}" % i for i in range(len(some))))
        m.add("tree", "<</Type/Pages/Count 1/Kids[{p}]>>").add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
        m.add("p", "<</Type/Page/Parent {tree}/MediaBox[0 0 612 792]/Contents {c}/Resources<</Font<</H {helv}>>>>/Annots[%s]>>" % "".join("{f%d}" % i for i in range(len(some))))
        m.add("c", "<<>>", "".join(f"BT /H 11 Tf 72 {704 - 30 * i} Td ({t}) Tj ET " for i, (t, _) in enumerate(some)).encode())
        for i, (t, v) in enumerate(some):
            m.add(f"f{i}", f"<</Type/Annot/Subtype/Widget/FT/Tx/T({t})/V({v})/Rect[170 {700 - 30 * i} 330 {718 - 30 * i}]/DA(/H 11 Tf 0 g)/P {{p}}/AP<</N {{look{i}}}>>>>")
            m.add(f"look{i}", "<</Type/XObject/Subtype/Form/BBox[0 0 160 18]/Resources<</Font<</H {helv}>>>>>>", f"/Tx BMC BT /H 11 Tf 2 5 Td ({v}) Tj ET EMC".encode())
        m.write("one.pdf")
        both_ways(f"{len(some)} fields", ["Quillon Vexmoor"], ("Quillon", "Vexmoor"), ("First name",) + (("03/14/1961",) if len(some) == 3 else ()))
    # what is told of a name that goes
    whole = (72, 700, 11, "Quillon Vexmoor came first.")
    paper([whole, (72, 670, 11, "Quillon Judge Vexmoor came.")])
    both_ways("a title for a middle name", ["Quillon Vexmoor"], ("Quillon", "Judge", "Vexmoor"), words=b"1 name went that has a further first name which the list does not give, on page 1")
    paper([(72, 700, 11, "Quillon Anselm Vexmoor came first."), (72, 670, 11, "Quillon Judge Vexmoor came.")])
    both_ways("a title and another middle name", ["Quillon Anselm Vexmoor"], ("Anselm",), ("Quillon Judge Vexmoor",), 6, b"another middle name")
    paper([(72, 700, 11, "Francisco Vexal vino."), (72, 670, 11, "Fco. Javier Vexal vino."), (72, 640, 11, "Vexal, Francisco Javier")])
    both_ways("further first names", ["Francisco Vexal"], ("Vexal", "Javier"), ("vino",), words=b"2 names went that have a further first name")
    paper([(72, 700, 11, "Quillon Vexmoor wrote from quillon.vexmoor@example.org to us.")])
    both_ways("an address with the name", ["Quillon Vexmoor", "quillon.vexmoor@example.org"], ("Vexmoor", "example.org"), ("to us",))
    check("an address with the name: nothing is missing", b"nowhere" not in redact("an address", "one.pdf", "one.out.pdf", "--text-file", "one.txt").stderr)
    # a surname that is a word: alone with a capital it is told with its line of the list, as a label and a count it is not
    paper([(72, 700, 11, "Mark Baker came."), (72, 670, 11, "Defendant Baker said so."), (72, 640, 11, "Baker v. Lee")])
    both_ways("a surname that is a word", ["Lena Vexal", "Mark Baker"], ("Mark",), ("Defendant Baker",), 6, b"alone in 2 places, on page 1: number 2 in the order given")
    paper([(72, 700, 11, "Lena Price came."), (72, 670, 11, "Price: 40 and the price"), (72, 640, 11, "Price 12")])
    both_ways("a label and a count", ["Lena Price"], ("Lena",), ("Price: 40",))
    # over a page of other things
    text = lambda last: [(72, 740 - 14 * i, 11, RUNNING[i % 3]) for i in range(20)] + [(72, 440, 11, "and on that day it was " + last)]
    form = [(x, 700 - 24 * i, 11, t) for i, r in enumerate((("Room:", "12"), ("Ward:", "North"), ("Diet:", "Plain"))) for x, t in zip((72, 400), r)]
    for between in ([form], [[(200, 500, 9, "Figure 1")], [(200, 500, 9, "Figure 2")]]):
        for given, one, two in (("536-22-8147", "536-22-", "8147"), ("4929 1234 5678 9010", "4929 1234", "5678 9010"), ("Quillon Vexmoor", "Quillon Vex-", "moor")):
            paper(text(one), *between, [(72, 740, 11, two + " was said there")] + [(72, 720 - 14 * i, 11, RUNNING[i % 3]) for i in range(20)])
            (WORK / "one.txt").write_text(given + "\n")
            r = run("redact", "one.pdf", "--text-file", "one.txt", "-o", "one.out.pdf", "--force")
            (WORK / "one.json").write_bytes(run("pii", "one.pdf", "--text-file", "one.txt", "--types", "iban", "--json").stdout)
            b = run("redact", "one.pdf", "--from", "one.json", "-o", "one.from.pdf", "--force")
            for way, x, f in (("list", r, "one.out.pdf"), ("finds", b, "one.from.pdf")):
                left = run("text", f).stdout.decode()
                check(f"over {len(between)} pages of other things: {given}, by {way}", x.returncode == 6 or x.returncode == 0 and one not in left and two + " was" not in left, (x.returncode, x.stderr))


def test_lines_stay():
    """A name goes from a cell of a table, from a field of a form or from a frame: no line of them goes, and none moves but a frame around the name alone, which stays whole."""
    name = "Ruben Abernathy"
    text = lambda x, y, s: f"BT /H 11 Tf {x} {y} Td ({s}) Tj ET\n"
    across = [(72, 130), (202, 90), (292, 120)]
    rows = [("Name", "Room", "Town"), (name, "12", "Dayton"), ("Al Ng", "14", "Tacoma"), (f"For {name}", "9", "Bend")]
    sides = {"boxes": lambda x, y, w: [f"{x} {y - 8} {w} 24 re S"], "four lines": lambda x, y, w: [f"{x} {y - 8} m {x + w} {y - 8} l S", f"{x} {y + 16} m {x + w} {y + 16} l S", f"{x} {y - 8} m {x} {y + 16} l S", f"{x + w} {y - 8} m {x + w} {y + 16} l S"]}
    papers = {}
    for how, side in sides.items():
        for clip in (False, True):
            drawn, body = [], ""
            for r, row in enumerate(rows):
                for (x, w), t in zip(across, row):
                    own = side(x, 700 - 24 * r, w)
                    drawn += own
                    body += "\n".join(own) + f"\nq {f'{x + 1} {693 - 24 * r} {w - 2} 22 re W n ' if clip else ''}" + text(x + 4, 700 - 24 * r, t) + "Q\n"
            papers[f"a table, {how}{', with clips' if clip else ''}"] = (drawn, body)
    boxes = ["120 692 200 20 re S", "120 662 200 20 re S", "300 632 9 9 re S"]
    papers["a form"] = (boxes, "\n".join(boxes) + "\n" + text(72, 700, "Name:") + text(124, 700, name) + text(72, 670, "Town:") + text(124, 670, "Dayton") + text(72, 634, f"{name} came") + text(313, 634, "No"))
    comb = [f"{120 + 16 * i} 692 16 20 re S" for i in range(16)]
    papers["a form of single letters"] = (comb, "\n".join(comb) + "\n" + "".join(text(124 + 16 * i, 698, c) for i, c in enumerate(name) if c != " ") + text(72, 698, "Name"))
    for what, (drawn, body) in papers.items():
        page_doc(body).write("lines.pdf")
        redact(f"lines: {what}", "lines.pdf", "lines.out.pdf", "--text", name)
        out = bytes_of("lines.out.pdf")
        missing = [d for d in drawn if b" ".join(d.lower().encode().split()) not in b" ".join(out.split())]
        check(f"lines: {what}", not missing, missing[:3])
        place = lambda f: {tuple(l.split("\t")[1:3] + l.split("\t")[5:]) for l in run("words", f).stdout.decode().splitlines() if l.count("\t") >= 5 and l.split("\t")[5] in ("Room", "Town", "12", "Dayton", "14", "Tacoma", "9", "Bend", "No")}
        check(f"lines: {what}, the other cells", place("lines.pdf") == place("lines.out.pdf"), place("lines.pdf") ^ place("lines.out.pdf"))
    # a frame of four lines around the name alone is as wide for everybody, and has four sides
    made = {}
    for who, gap, low, high in ((who, *one) for one in ((4, 694, 712), (2, 696, 710), (6, 690, 714), (1, 697, 709)) for who in (name, "Al Li")):
        a, b = 122 - gap, 122 + gap + helvetica(who, 11)
        page_doc(f"{a} {low} m {b:.2f} {low} l S {a} {high} m {b:.2f} {high} l S {a} {low} m {a} {high} l S {b:.2f} {low} m {b:.2f} {high} l S\n" + text(72, 700, "Name:") + text(122, 700, who)).write("lines.pdf")
        redact("lines: a frame", "lines.pdf", "lines.out.pdf", "--text", who)
        out = bytes_of("lines.out.pdf")
        ends = sorted({tuple(float(v) for v in m.groups()) for m in re.finditer(rb"([\d.]+) ([\d.]+) m\s+([\d.]+) ([\d.]+) l", out)})
        x0, x1 = min(e[0] for e in ends), max(e[2] for e in ends)
        check(f"lines: a frame {gap} points around {len(who)} letters", ends == sorted([(x0, low, x1, low), (x0, high, x1, high), (x0, low, x0, high), (x1, low, x1, high)]), ends)
        made.setdefault(gap, set()).add(tuple(ends))
    check("lines: a frame, the same for all", all(len(v) == 1 for v in made.values()), made)
    # the heads of a table by Word, each under a clip of its own and with less than five sizes between them: what moved would be cut off
    heads = [(178, 40, "Granted"), (249, 54, "Exercised"), (323, 56, "Cancelled"), (402, 42, "Lapsed")]
    page_doc("".join(f"q {x - 4} 690 {w + 8} 20 re W n {text(x, 700, t)} Q\n" for x, w, t in heads)).write("lines.pdf")
    redact("lines: heads with clips", "lines.pdf", "lines.out.pdf", "--text", "Granted")
    place = lambda f: [(round(float(l.split("\t")[1])), l.split("\t")[5]) for l in run("words", f).stdout.decode().splitlines() if l.count("\t") >= 5]
    check("lines: heads with clips", place("lines.out.pdf") == [(249, "Exercised"), (323, "Cancelled"), (402, "Lapsed")], place("lines.out.pdf"))


def test_terms():
    """A line of a list that is made of ordinary words is no name: it goes where it stands, and nothing is said of its words. A name of ordinary words is one all the same."""
    lines = [(72, 700, 11, "Natural Disaster Relief and Recovery"), (72, 670, 11, "The relief came late, and each disaster was another."), (72, 640, 11, "Relief Disaster"), (72, 610, 11, "Disaster Relief")]
    paper(lines)
    both_ways("a term", ["Disaster Relief"], ("Disaster Relief", "Relief Disaster"), ("Natural", "and Recovery", "The relief came late, and each disaster was another."))
    # a term is looked for in all the forms of a name, and one doubt makes it a name: no census has Al Sailors
    for what, given, lines, gone in (("cells", ["Al Sailors"], ["Last name|First name|Age", "Sailors|Al|44", "Vexmoor|Ann|31"], "Sailors"), ("surname first", ["Al Sailors"], ["Present:", "Sailors, Al    14"], "Sailors"),
                                     ("a title", ["Al Sailors"], ["We write to Al Sailors about it.", "Dear Mr. Sailors,"], "Sailors"), ("a middle letter", ["Al Sailors"], ["It was signed by Al J. Sailors there.", "Al Sailors came."], "Sailors"),
                                     ("two on a line", ["Jane Vexmoor and Chip Harbor"], ["Patient: Chip Harbor", "Jane Vexmoor came too."], "Chip Harbor"), ("a heading", ["Last Name,First Name", "Sailors,Al"], ["Patient: Al Sailors", "He came on Friday."], "Al Sailors")):
        paper([(72 + 150 * k, 700 - 30 * i, 11, t) for i, line in enumerate(lines) for k, t in enumerate(line.split("|"))])
        both_ways(f"a rare name, {what}", given, (gone,))
    for what, given, last in (("alone", ["Al Sailors"], "Dr. Lee saw Sailors again."), ("a list of names", ["Quillon Vexmoor", "Al Sailors"], "Sailors: 14 days")):
        paper([(72, 700, 11, "Al Sailors came with the other sailors."), (72, 670, 11, "Quillon Vexmoor came."), (72, 640, 11, last)])
        both_ways(f"a rare name, {what}", given, ("Al Sailors",), (last,), 6 if what == "alone" else 0)
    for given, gone, lines in (("Tomás Prado", "Tomás Prado", ["Se revisan las tomas de agua del garaje y las del patio.", "El prado de la entrada se riega de noche. El otro prado, por la tarde.", "Asiste don Tomás Prado, vecino del 3.º B.", "Prado pide que se cambien las tomas."]),
                               ("Mar Casas", "Mar Casas", ["El propietario alquila una de las dos casas que tiene frente al mar.", "Las casas se entregan limpias, y la fachada da al mar.", "Firmado por la inquilina, D.ª Mar Casas, y por el propietario.", "Entrega de llaves: Casas recoge las llaves el día 5."])):
        paper([(72, 700 - 30 * i, 11, t) for i, t in enumerate(lines)])
        both_ways(f"a name that the paper has small: {given}", [given], (gone,), (lines[3],), 6)
    # words that stand small many times, and once as a name does; and both words near each other, whatever they are
    for what, given, lines, last in (("once within a sentence", "Red Baker", ["Our bakery needs a second baker. The red ovens are old, and a baker has asked for red bricks.", "The lease of the bakery was signed by Red Baker in Boston.", "In May the bank wrote to Baker about the rent."], "to Baker"),
                                     ("at the head of a sentence", "Mar Casas", ["El propietario alquila una de las dos casas que tiene frente al mar.", "Las casas se entregan limpias, y la fachada da al mar.", "Firmado por la inquilina, Mar Casas, y por el propietario.", "Entrega de llaves: Casas recoge las llaves."], "Casas recoge"),
                                     ("a stroke", "Chip Harbor", ["The chip fell off in the harbor. Another harbor has a chip too.", "On Monday Harbor/Chip came."], "Harbor/Chip"), ("the family", "Red Baker", ["Our bakery needs a second baker. The red ovens are old, and a baker has asked for red bricks.", "The lease of the bakery was signed by Red Baker in Boston.", "We asked the Bakers about it."], "the Bakers"), ("in capitals", "Al Sailors", ["THE LEASE WAS SIGNED BY AL SAILORS IN BOSTON.", "THE BANK WROTE TO SAILORS ABOUT THE RENT."], "TO SAILORS")):
        paper([(72, 700 - 30 * i, 11, t) for i, t in enumerate(lines)])
        both_ways(f"a name of words, {what}", [given], (), (last,), 6)
    paper([(72, 740, 11, "Name"), (150, 740, 11, "Age"), (200, 740, 11, "Surname"), (72, 720, 11, "Chip"), (150, 720, 11, "44"), (200, 720, 11, "Harbor")])
    both_ways("a name of words, a row", ["Chip Harbor"], (), ("Harbor",), 6)
    paper([(72, 700, 11, "Mark Price came."), (72, 670, 11, "Defendant Price said so.")])
    both_ways("a name of ordinary words", ["Mark Price"], ("Mark",), ("Defendant Price",), 6, b"alone in 1 place")
    paper([(72, 700, 11, "Dr. Disaster Relief came."), (72, 670, 11, "I asked Relief on that day.")])
    both_ways("a term behind a title", ["Dr. Disaster Relief"], ("Disaster",), ("I asked Relief on that day.",), 6)
    # words of a language that no list here has: the paper itself uses them in small letters
    text = ["Il relativo trattamento economico viene pagato ogni mese.", "Per il trattamento di fine rapporto vale un altro ufficio.", "Il quadro economico viene allegato agli atti del primo ufficio.", "Il valore relativo viene letto dal secondo ufficio.", "Il Ministero e la Regione Veneto hanno firmato a Roma."]
    paper([(72, 700 - 30 * i, 11, t) for i, t in enumerate(text)])
    both_ways("a term of the paper", ["relativo trattamento economico"], ("relativo trattamento",), ("Per il trattamento di fine", "Il quadro economico viene", "Il valore relativo"))
    # and both of its words near each other are told, whatever they are
    paper([(72, 700 - 30 * i, 11, t) for i, t in enumerate([*text, "Il quadro economico del trattamento viene allegato."])])
    both_ways("words of a term near each other", ["trattamento economico"], (), ("economico del trattamento",), 6, b"near each other")
    # but not where a title says that it is somebody, where a word stands only with a capital, or where the paper has no capitals at all
    paper([(72, 700 - 30 * i, 11, t) for i, t in enumerate([*text[1:], "Dr. Trattamento Economico ha firmato.", "Economico non era presente."])])
    both_ways("a name of such words behind a title", ["Trattamento Economico"], ("Trattamento Economico",), ("Economico non era presente",), 6)
    paper([(72, 700 - 30 * i, 11, t) for i, t in enumerate([*text, "Quillon Vexmoor ha firmato.", "Vexmoor non era presente, e il quillon era rotto."])])
    both_ways("a name with one word that is used", ["Quillon Vexmoor"], ("Quillon Vexmoor",), ("Vexmoor non era presente",), 6)
    paper([(72, 700 - 30 * i, 11, t) for i, t in enumerate(["we saw quillon vexmoor on that day in the town", "later quillon came again and so did vexmoor", "and then vexmoor left while quillon stayed there"])])
    both_ways("a name in a paper without capitals", ["quillon vexmoor"], ("quillon vexmoor",), ("later quillon came",), 6)
    # a coordinate of the page is no number that was asked for
    page_doc("BT /H 11 Tf 72 700 Td (It is 111.111 long and 36.124 wide) Tj ET 111.111 36.124 m 300 36.124 l S").write("one.pdf")
    redact("a number that is a coordinate", "one.pdf", "one.out.pdf", "--text", "111.111", "--text", "36.124")
    left = run("text", "one.out.pdf").stdout.decode()
    check("a number that is a coordinate", "111" not in left and "36.1" not in left and "wide" in left, left)


def test_beside_a_name():
    """What stands beside a name and is none of it stays: the next word of a title in small capitals, and a blank that placing alone makes."""
    caps = lambda x, y, text: [one for k, w in enumerate(text.split()) for one in ((x + 190 * k, y, 30, w[0]), (x + 190 * k + 21.7, y, 24, w[1:]))]
    paper(caps(40, 500, "HAROLD VEXMOOR") + caps(120, 440, "REVENUES"), caps(40, 700, "DECEMBER") + [(40, 640, 11, "The next page")])
    both_ways("a title in small capitals", ["HAROLD VEXMOOR"], ("VEXMOOR",), ("REVENUES", "DECEMBER"))
    # but an initial that begins the next line is one
    paper([(72, 700, 11, "It was signed there by Vexmoor, Quillon"), (72, 686, 11, "A. and the paper went to the clerk on that day."), (72, 672, 11, "Nothing else was said of it before noon that day.")])
    both_ways("an initial on the next line", ["Quillon Vexmoor"], ("Vexmoor", "A. and"), ("the paper went",))
    page_doc(f"BT /H 11 Tf 72 700 Td (Quillon sat for a while in the) Tj ET BT /H 11 Tf {72 + helvetica('Quillon sat for a while in the', 11) + 3.05:.2f} 700 Td (sun) Tj ET").write("one.pdf")
    redact("a blank by placing", "one.pdf", "one.out.pdf", "--text", "Quillon")
    left = run("text", "one.out.pdf").stdout.decode()
    check("a blank by placing", "in the sun" in left, left)


def test_surnames_by_themselves():
    """A surname of the list that is still there is told, also when it is a word of the language: all but labels, counts, small words and other people."""
    says = ["Dear Mr. {S},", "Mr. {S} paid the rent.", "Patient: {S}", "Attn: {S}", "{S} paid the rent.", "He met {S} there.", "Mr. {S}: I agree.", "{S}: I agree.", "MR. {U}: I agree.", "{U}: I agree.", "{U}: 12 years ago I came.", "THE WITNESS {U}: I agree.", "Mr. {S} 12", "Mr. {S} 219-09-9999",
            "{S} 219-09-9999", "{S} 44172209 paid", "{S} (555) 010-0142", "{S} 03/14/1961", "Mr. {S}, 44, paid.", "Patient {S} 1960", "la testigo {S} 12", "Familia {S} 12", "dear mr {s},", "mr. {s} paid", "the witness {s} said so", "the {S}s paid.", "THE {U}S PAID.", "THE {U}S\\222 HOUSE", "NOTICE TO THE {U}S", "{S} & Co", "Lee, {S}, Ross", "Lady {S} 12"]
    for given in ("Anna Miller", "Mark Price", "Al Miller", "Quillon Vexmoor"):
        last = given.split()[1]
        for say in says:
            for whole in ("The lease ends soon.", f"It was signed by {given} in Boston."):
                line = say.format(S=last, U=last.upper(), s=last.lower())
                page_doc(f"BT /H 11 Tf 72 700 Td ({whole}) Tj 0 -30 Td ({line.replace('(', '%s(' % chr(92)).replace(')', '%s)' % chr(92))}) Tj 0 -30 Td (Please call us when it is late.) Tj ET").write("one.pdf")
                r = run("redact", "one.pdf", "-o", "one.out.pdf", "--force", "--text", given)
                left = run("text", "one.out.pdf").stdout.decode()
                check(f"a surname by itself: {line}", r.returncode == 6 or r.returncode == 0 and last.lower() not in left.lower(), (r.returncode, r.stderr, left))
    paper([(72, 700, 11, "Miller"), (240, 700, 11, "44"), (400, 700, 11, "Boston"), (72, 680, 11, "Carter"), (240, 680, 11, "31"), (400, 680, 11, "Dover")])
    both_ways("a surname by itself: a row of cells", ["Anna Miller"], (), ("Miller",), 6)
    for given, line in (("Mark Price", "Price: 12.50"), ("Mark Price", "PRICE: 12"), ("Mark Price", "Price: $1,250,000.00 net"), ("Mark Price", "The price is 12."), ("Mark Price", "Price: 03/14/2024"), ("Anna Page", "Page 3 of 12"), ("Anna May", "May 12, 2024"), ("Anna May", "It may be so."), ("Rose Field", "Field 3"), ("Rose Field", "the field is green")):
        paper([(72, 700, 11, "The lease ends soon."), (72, 670, 11, line)])
        r = redact(f"no surname: {line}", "one.pdf", "one.out.pdf", "--text", given)
        check(f"no surname: {line}", b"alone in" not in r.stderr, r.stderr)
    # the weak warning says which lines of the list it is about
    paper([(72, 700, 11, "The price is high. A field is green.")])
    r = redact("words of lines", "one.pdf", "one.out.pdf", "--text", "Ann Vexmoor", "--text", "Mark Price", "--text", "Rose Field")
    check("words of lines", b"single words of the removed texts still stand on page 1: number 2, 3 in the order given;" in r.stderr, r.stderr)


def test_surnames_beside_letters():
    """A letter is somebody else's initial only where it can be one, and a word before a surname a first name only when it is nothing else."""
    for line in ("VEXMOOR V. BOSTON", "LEE V. VEXMOOR", "Vexmoor v. Boston", "Roe vs. Vexmoor", "Vexmoor vs. Lee", "B. Vexmoor shall pay the rent.", "A.  Vexmoor was there.", "In June Vexmoor paid.", "Will Vexmoor pay?", "In May Vexmoor paid.", "cc: Vexmoor; Lee", "Vexmoor 3/14/61", "VEXMOOR SHALL PAY", "The Vexmoor file", "Page Vexmoor came"):
        paper([(72, 700, 11, "The lease ends soon."), (72, 670, 11, line)])
        redact(f"beside letters: {line}", "one.pdf", "one.out.pdf", "--text", "Quillon Vexmoor", status=6)
    paper([(72, 700, 11, "JAMES SHALL PAY THE RENT")])
    redact("beside letters: a surname that is a first name", "one.pdf", "one.out.pdf", "--text", "Anna James", status=6)
    for line in ("They met B. Vexmoor there.", "They met Ann Vexmoor there.", "Vexmoor, Ann", "They saw Vexmoor B. there."):
        paper([(72, 700, 11, "The lease ends soon."), (72, 670, 11, line)])
        redact(f"somebody else: {line}", "one.pdf", "one.out.pdf", "--text", "Quillon Vexmoor")


def takes_days():
    """Whether the program takes a day in other writings than that of the list, or only tells of them."""
    return "const TAKES_DAYS: bool = true" in (pathlib.Path(__file__).resolve().parent.parent / "src/redact_dates.blood").read_text()


def test_days_in_all_writings():
    """A day of the list goes in all its writings; where the month and the day can be exchanged only what is certain goes, and the rest is told."""
    if not takes_days():
        return check("days in other writings are only told", True)
    ways = ["03/14/1961", "3/14/1961", "3/14/61", "03-14-61", "14/03/1961", "14.03.1961", "14.3.61", "1961-03-14", "1961/03/14", "March 14, 1961", "MARCH 14, 1961", "Mar. 14, 1961", "Mar 14 1961", "March 14th, 1961", "14 March 1961", "14th of March, 1961", "14-Mar-1961", "14-Mar-61", "14 de marzo de 1961", "14 marzo 1961", "marzo 14 de 1961", "03 14 1961"]
    others = ["03/15/1961", "14/03/1962", "March 14, 1962", "March 4, 1961", "3/14/61/7", "13/14/1961", "14 March", "03/1961", "v3.14.6"]
    lines = [f"Line {k:02} has {t} here" for k, t in enumerate(ways + others)]
    paper([(72, 760 - 20 * k, 10, t) for k, t in enumerate(lines)])
    for given in ("03/14/1961", "March 14, 1961", "1961-03-14", "14 de marzo de 1961", "Quillon Vexmoor (DOB 03/14/1961)", "Vexmoor, Quillon, 03/14/1961", "the 14th day of March, 1961", "DOB: 14.03.1961"):
        (WORK / "one.txt").write_text(given + "\n")
        (WORK / "one.json").write_bytes(run("pii", "one.pdf", "--text-file", "one.txt", "--types", "iban", "--json").stdout)
        for way in ("--text-file", "one.txt"), ("--from", "one.json"):
            # a find says `3/14/1961`, and `13/14/1961` has that with a figure before it
            redact(f"days: {given}", "one.pdf", "one.out.pdf", *way, status=6 if way[0] == "--from" else 0)
            left = run("text", "one.out.pdf").stdout.decode()
            stay = [t for t in ways if re.search(rf"has {re.escape(t)} here", left)]
            # what the list or a find writes just so goes wherever it stands
            gone = [t for t in others if f"has {t} here" not in left and not (t == "3/14/61/7" and ("3/14/61" in given or way[0] == "--from"))]
            check(f"days: {given}, {way[0]}", not stay and not gone, (stay, gone))
    # the third of April or the fourth of March
    for given, lines, gone, told in (("03/04/1961", ["3/4/61", "03-04-1961", "March 4, 1961", "3 April 1961", "04/03/1961", "1961-03-04"], 2, True), ("March 4, 1961", ["4 March 1961", "1961-03-04", "Mar 4 1961", "03/04/1961", "04/03/1961"], 3, True),
                                     ("04/04/1961", ["April 4, 1961", "4.4.61", "1961-04-04"], 3, False), ("03/14/1961", ["03141961", "19610314"], 1, True)):
        paper([(72, 700 - 20 * k, 11, f"Seen {t} there") for k, t in enumerate(lines)])
        both_ways(f"days that can be exchanged: {given}", [given], [f"Seen {t} there" for t in lines[:gone]], [f"Seen {t} there" for t in lines[gone:]], 6 if told else 0, b"as a date that can be another day" if told else b"")


def test_days_in_doubt():
    """The sentence of a contract is a day; figures of a section are none, and a year of two figures in the list can be another one."""
    if not takes_days():
        return check("days in other writings are only told", True)
    for line in ("on the 14th day of March, 1961 it began", "a los 14 días del mes de marzo de 1961 se firma", "el 14 de marzo del año 1961 se firma", "in the year on the 14th of March in the year 1961", "on 14/Mar/1961 it began", "DOB 3-14-61 there", "dated 3-14-61 there", "see 3.14.61 there", "see Section 3/14/61 there"):
        paper([(72, 700, 11, line), (72, 660, 11, "The 15th day of March, 1961 is another one.")])
        both_ways(f"days: {line}", ["03/14/1961"], (" 14", "14th", "3.14", "3-14", "3/14"), ("The 15th day of March, 1961",))
    told = b"as a date that can be another day, or as figures that can be something else"
    for line in ("see Section 14.3.61 there", "see Chapter 3.14.61 there", "see version 3.14.61 there", "see v3.14.61 there", "see P/N 03-14-61 there", "see A-03-14-61 there", "the Sort code 14-03-61 there", "the code 03-14-61-B there", "3.14.61 Scope of the work", "see \u00a7 3.14.61 there"):
        paper([(72, 700, 11, line)])
        both_ways(f"no days: {line}", ["03/14/1961"], (), (line,), 6, told)
    for given, line, there, status in (("3/14/26", "The visit of March 14, 2026 was good", True, 6), ("3/14/61", "In March 14, 1861 it began", True, 6), ("3/14/61", "Born on March 14, 1961 there", False, 0), ("3/14/61", "Date of birth: 03/14/1961 there", False, 0), ("3/14/61", "On 03/14/61 there", False, 0), ("03/14/1926", "Visit date 3/14/26 there", True, 6), ("03/14/1926", "DOB 3/14/26 there", False, 0), ("03/14/1961", "Visit date 3/14/61 there", False, 0)):
        paper([(72, 700, 11, line)])
        both_ways(f"a short year: {line}", [given], () if there else ("14",), (line,) if there else (), status, told if there else b"")


def test_first_words():
    """At the head of a sentence, a line or a cell every word has a capital: only a first name that a list has is somebody else there."""
    for line, status in (("Hoy Vexmoor firma aquí", 6), ("Se acaba. Según Vexmoor es así", 6), ("Wenn Vexmoor kommt, gehen wir", 6), ("Tbe Vexmoor lease ends", 6), ("Brisa Vexmoor came", 6), ("ante el Notario Vexmoor se firma", 6), ("dass der Käufer Vexmoor zahlt", 6),
                         ("See Exhibit B Vexmoor there", 6), ("He is in Room C Vexmoor said", 6), ("Maren Vexmoor came", 0), ("It ended. Maren Vexmoor came", 0), ("We asked Brisa Vexmoor about it", 0), ("They met B. Vexmoor there", 0)):
        paper([(72, 700, 11, "The lease ends soon."), (72, 670, 11, line)])
        both_ways(f"a first word: {line}", ["Quillon Vexmoor"], (), ("Vexmoor",), status, b"alone in 1 place" if status else b"")


def test_two_entries():
    """A semicolon between two names with the surname first parts them: the surname of the next one stays."""
    for given, line, left in (("Laura Vexmoor", "Vexmoor, Laura; Vexmoor, Peter; Talmoor, Ann", "Vexmoor, Peter; Talmoor, Ann"), ("Laura Vexmoor", "Vexmoor, Peter; Vexmoor, Laura; Talmoor, Ann", "Vexmoor, Peter;"), ("Luis Thomas", "Brown, Luis; Thomas, Luis; Harbor, Ann", "Brown, Luis;")):
        paper([(72, 700, 11, line)])
        redact(f"two entries: {line}", "one.pdf", "one.out.pdf", "--text", given)
        text = run("text", "one.out.pdf").stdout.decode()
        check(f"two entries: {line}, text", left in text and text.count(given.split()[0]) == left.count(given.split()[0]) and text.count(given.split()[1]) == left.count(given.split()[1]), text)
    for line in ("Vexmoor; Laura; 1961", "Laura; Vexmoor; Boston, MA"):
        paper([(72, 700, 11, line)])
        both_ways(f"one entry: {line}", ["Laura Vexmoor"], ("Laura", "Vexmoor"))


def test_pictures_in_patterns():
    """A page that a pattern paints with one picture is told as one that has it directly; a small tile and a figure are none."""
    image = "<</Type/XObject/Subtype/Image/Width 200/Height 200/ColorSpace/DeviceGray/BitsPerComponent 8>>"
    for name, inside, content, status in (("a page", "q 612 0 0 792 0 0 cm /P Do Q", "/Pattern cs /A scn 0 0 612 792 re f", 6), ("a form", "/F Do", "/Pattern cs /A scn 0 0 612 792 re f", 6), ("a figure", "q 612 0 0 792 0 0 cm /P Do Q", "/Pattern cs /A scn 72 72 60 60 re f", 0), ("beside text", "q 612 0 0 792 0 0 cm /P Do Q", "/Pattern cs /A scn 72 72 60 60 re f BT /H 11 Tf 72 700 Td (Nothing is said) Tj ET", 0)):
        m = page_doc(content, resources="/Pattern<</A {pattern}>>")
        m.add("picture", image, b"\x80" * 40000)
        m.add("form", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<</XObject<</P {picture}>>>>>>", b"q 612 0 0 792 0 0 cm /P Do Q")
        m.add("pattern", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 612/YStep 792/Resources<</XObject<</P {picture}/F {form}>>>>>>", inside.encode())
        m.write("tiles.pdf")
        r = redact(f"a pattern: {name}", "tiles.pdf", "tiles.out.pdf", "--text", "Quillon Vexmoor", status=status)
        check(f"a pattern: {name}, what is said", (b"is a picture without text" in r.stderr) == (status == 6), r.stderr)


def test_pasted_lines():
    """A line of a list as people paste it: the name, and the number, the day or the address of mail beside it, each go by themselves, whatever stands between them."""
    n = "Quillon Vexmoor"
    shapes = ("{n} {x}", "{x} {n}", "1. {n} {x}", "{n}\u00a0{x}", "{n}\u2003{x}", "{n}\x07{x}", "{n} ........ {x}", "{n} = {x}", "{n} / {x}", "{n} -> {x}", "{n}-{x}", "{n}:{x}", "{n} [{x}]", "{n} #{x}", "{n} No. {x}", "{n} ID {x}", "{n} {x} 62", "12 {n} {x}", "{x} | {n}", "a) {n} {x}", "[x] {n} {x}", "Row 12 {n} {x}",
              "\u201c{n}\u201d {x}", "**{n}** {x}", "<tr><td>{n}</td><td>{x}</td></tr>", "name={n} id={x}", "{n} // {x}", "Patient {n} {x}", "{x}/{n}", "{n}, ID no. {x}")
    for x in ("219-09-9999", "44172209", "555-010-0142", "03/14/1961"):
        paper([(72, 700, 11, f"{n} came."), (72, 660, 11, "Then Vexmoor, Quillon left."), (72, 620, 11, f"The number {x} is here."), (72, 580, 11, "Quay Street is wet.")])
        for shape in (*shapes, "{u} {x}"):
            line = shape.format(n=n, x=x, u=n.upper())
            (WORK / "line.txt").write_text(line + "\n")
            r = redact(f"a pasted line: {line!a}", "one.pdf", "one.out.pdf", "--text-file", "line.txt")
            left = run("text", "one.out.pdf").stdout.decode()
            check(f"a pasted line: {line!a}, text", "moor" not in left and "Quillon" not in left and x not in left and "Quay Street" in left, left)
    paper([(72, 700, 11, f"{n} came."), (72, 660, 11, "Then Vexmoor, Quillon left."), (72, 620, 11, "Quay Street is wet.")])
    for line in (f"To: {n} <qv@example.org>", f"From: {n} [mailto:qv@example.org]", f"{n} qv@example.org", f"a) {n}", f"#1 {n}", f"No. 1 {n}", f"Mr. & Mrs. {n}", f"{n} // comment", f"name={n}", f"{n}, CEO", f"{n}, Tenant", f"{n}, Vexcorp Inc.", f"{n}, Boston, MA 02134", f"{n} 12 Quay Street", f"{n} et al.", f"Patient {n}", f"Estate of {n}",
                 f"the late {n}", f"D.\u00aa {n}, DNI 43768122F", f"D. {n}", f"{n} n\u00e9e Talmoor", f"Patient 1: {n}", f"{n} 62", f"Dear {n},", f"Sincerely, {n}"):
        (WORK / "line.txt").write_text(line + "\n")
        # of an address beside the name two words stand in the paper by themselves
        redact(f"a pasted line: {line!a}", "one.pdf", "one.out.pdf", "--text-file", "line.txt", status=6 if "Quay" in line else 0)
        left = run("text", "one.out.pdf").stdout.decode()
        check(f"a pasted line: {line!a}, text", "moor" not in left and "Quillon" not in left and "Quay Street" in left, left)
    for line, given in (("Ana Mar\u00eda de la Cruz 44172209", "Ana de la Cruz"), ("J. R. Vexmoor 4417", "J. R. Vexmoor"), ("Mary-Ann Smith-Jones 44172209", "Mary Ann Smith"), ("quillon vexmoor 44172209", n), ("Carlos Garc\u00eda L\u00f3pez 44172209 03/14/1961", "Carlos Garc\u00eda"), (f"Cc: {n}; Brisa Talmoor", n), (f"Cc: {n}; Brisa Talmoor", "Brisa Talmoor"), (f"{n} / Brisa Talmoor", "Brisa Talmoor"), ("Mark Price 44172209", "Mark Price"), ("Maria do Carmo de Oliveira Talmoor 44172209", "Maria do Carmo de Oliveira Talmoor"), ("44172209 Maria do Carmo de Oliveira Talmoor", "Maria do Carmo de Oliveira Talmoor")):
        paper([(72, 700, 11, f"Then {given} came.")])
        redact(f"a pasted line: {line!a}, {given!a}", "one.pdf", "one.out.pdf", "--text", line)
        check(f"a pasted line: {line!a}, {given!a}, text", given.split()[-1] not in run("text", "one.out.pdf").stdout.decode())
    # two people: the line is about the first one
    paper([(72, 700, 11, f"{n} came."), (72, 660, 11, "Otto Wendmark left.")])
    r = redact("a pasted line: two people", "one.pdf", "one.out.pdf", "--text", f"{n}, wife of Otto Wendmark", status=6)
    check("a pasted line: two people, text", b"1 name to remove can still stand" in r.stderr and run("text", "one.out.pdf").stdout.decode().split() == ["came.", "Otto", "Wendmark", "left."], r.stderr)
    # firms and terms with a figure are one text
    for line, text in (("Studio 54", "The Studio was full."), ("Boeing 747", "The Boeing landed."), ("Windows Server 2019", "A Windows Server crashed."), ("Form 1040 Schedule C", "See Schedule C there."), ("General Electric 441722", "We asked General Electric."), ("Quay Street 12", "We met on Quay Street there."),
                       ("Boston Medical Center 441722", "At Boston Medical Center we met."), ("Lease Agreement 44172209", "The Lease Agreement ends."), ("Wells Fargo 44172209", "He went to Wells Fargo there."), ("Telefon Nummer 555-010-0142", "Die Telefon Nummer steht da.")):
        paper([(72, 700, 11, text)])
        # a person is asked where two of its words stand together, unless they are words of the language
        redact(f"no name: {line}", "one.pdf", "one.out.pdf", "--text", line, status=6 if line.split()[0] in ("Quay", "Wells", "Telefon") else 0)
        check(f"no name: {line}, text", run("text", "one.out.pdf").stdout.decode().strip() == text, run("text", "one.out.pdf").stdout)


def test_lists_with_a_heading():
    """What stands over the names never hides them: a comma within a column, a bar before the first one, and lines that do not fit."""
    people = [("Karen", "", "Stone", "64771498"), ("Quillon", "B", "Talmoor", "55128890"), ("Al", "", "Johnson", "44172209"), ("Mar", "", "Ruiz Prado", "53604400"), ("Al", "S", "Ferngill", "90817265")]
    first = lambda p: " ".join(x for x in p[:3] if x)
    last = lambda p: p[2] + ", " + " ".join(x for x in p[:2] if x)
    lines = [t for p in people for t in (f"{p[0]} {p[2]} paid the rent.", f"Then {p[2]}, {p[0]} left.", f"The number {p[3]} is here.")] + ["We asked Mercedes Ruiz Prado about it.", "Los hermanos Ruiz Prado pagaron."]
    paper([(72, 760 - 24 * k, 10, t) for k, t in enumerate(lines)], name="names.pdf")
    shapes = [(h, f) for h in ("Name", "NAME", "Names", "Name:", "Full Name", "Patient", "Patient Name", "Client", "Employee", "Nombre", "Surname") for f in (first, last)]
    for head in ("Name", "Nombre", "Patient Name"):
        shapes += [(f"{head}\tMRN", lambda p: f"{last(p)}\t{p[3]}"), (f"{head}\tMRN", lambda p: f"{first(p)}\t{p[3]}"), (f"{head}   MRN", lambda p: f"{last(p)}   {p[3]}"), (f"| {head} | MRN |", lambda p: f"| {first(p)} | {p[3]} |"), (f"| {head} | MRN |", lambda p: f"| {last(p)} | {p[3]} |"),
                   (f",{head},MRN", lambda p: f",{first(p)},{p[3]}"), (f"{head},MRN", lambda p: f'"{last(p)}",{p[3]}'), (f"{head},MRN", lambda p: f"{last(p)}, {p[3]}")]
    for head in ("Last, First,MRN", "Last Name,First Name,MRN", None):
        shapes += [(head, lambda p: f'"{last(p)}",{p[3]}'), (head, lambda p: f"{last(p)} {p[3]}"), (head, lambda p: f"{last(p)},{p[3]}")]
    shapes += [("Apellidos\tNombre\tNHC", lambda p: f"{p[2]}\t{p[0]}\t{p[3]}"), ("First\tLast\tID", lambda p: f"{p[0]}\t{p[2]}\t{p[3]}"), (None, lambda p: f"{last(p)}; {p[3]}"), (None, lambda p: f"{last(p).upper()} {p[3]}"), (None, lambda p: f"{first(p)} {p[3]}"), (None, lambda p: f"{p[3]} {first(p)}")]
    for head, shape in shapes:
        (WORK / "list.txt").write_text("\n".join(([head] if head else []) + [shape(p) for p in people]) + "\n")
        r = redact(f"a heading: {head!r} over {shape(people[0])!r}", "names.pdf", "names.out.pdf", "--text-file", "list.txt", status=6)
        left = run("text", "names.out.pdf").stdout.decode()
        stay = [p for p in people if f"{p[0]} {p[2]}" in left or f"{p[2]}, {p[0]}" in left or p[3] in shape(p) and p[3] in left]
        check(f"a heading: {head!r} over {shape(people[0])!r}, text", not stay and "Mercedes Ruiz Prado" in left and "hermanos Ruiz Prado" in left, (stay, left, r.stderr))
        check(f"a heading: {head!r}, how it was read", head is None or b"The list was read as: " in r.stderr, r.stderr)
    # a net under all of it: a shape that nobody thought of ends with 6
    paper([(72, 700, 11, "Karen Stone paid the rent."), (72, 660, 11, "Quillon Talmoor left.")])
    for lines in (("Stone~~x~~Karen",), ("K@ren St0ne", "Stone 1 2 3 the 4 Karen"), ("Vexal Karen 12 Orrvik 14 Stone 16",)):
        (WORK / "list.txt").write_text("\n".join(lines) + "\n")
        r = redact(f"a net: {lines[-1]}", "one.pdf", "one.out.pdf", "--text-file", "list.txt", status=6)
        check(f"a net: {lines[-1]}, what is said", "Karen Stone" not in run("text", "one.out.pdf").stdout.decode() or b"still stand" in r.stderr, r.stderr)
    # and one word of a line is none
    for line in ("Karen Miller 44172209", "Quillon Vexmoor 44172209", "Name\nMiller, Karen\nVexmoor, Quillon\nBrown, Susan"):
        (WORK / "list.txt").write_text(line + "\n")
        redact(f"no net: {line!r}", "one.pdf", "one.out.pdf", "--text-file", "list.txt")


def test_words_in_pieces():
    """A word that is drawn in two strings, as kerning does it, is one: in the days, the telephones and the words beside a surname."""
    cases = (("07/31/2015", "met on July 31, 2015, in it", "31, 2015", 0), ("07/31/2015", "met on 31/07/2015 in it", "31/07/2015", 0), ("07/31/2015", "on the 31st day of July, 2015 it", "31st", 0), ("555-010-0142", "call +1 (555) 010-0142 now", "010-0142", 0), ("Quillon Vexmoor", "Then Vexmoor, Quillon left", "Vexmoor", 0),
             ("Quillon Vexmoor", "They met Maren Vexmoor there", "Maren Vexmoor", None), ("Quillon Vexmoor", "the Tenant Vexmoor paid", "Vexmoor", 6), ("Quillon Vexmoor", "See Exhibit B Vexmoor there", "Vexmoor", 6), ("Carlos Vexmoor", "Carlos Vexmoor, Carlos Harbor came", "Carlos Harbor", None), ("03/14/1961", "see Section 14.3.61 there", "14.3.61", 6))
    cell = lambda t: t.replace("(", "\\(").replace(")", "\\)")
    if not takes_days():
        cases = [c for c in cases if "/" not in c[0]]
    for given, line, what, status in cases:
        for k in range(1, len(line)):
            page_doc(f"BT /C 11 Tf 72 700 Td ({cell(line[:k])}) Tj ({cell(line[k:])}) Tj ET", fonts="/C <</Type/Font/Subtype/Type1/BaseFont/Courier/Encoding/WinAnsiEncoding>>").write("cut.pdf")
            r = redact(f"in pieces: {line[:k]}|{line[k:]}", "cut.pdf", "cut.out.pdf", "--text", given, status=status or 0)
            left = run("text", "cut.out.pdf").stdout.decode()
            check(f"in pieces: {line[:k]}|{line[k:]}, text", (what in left) == (status != 0), left)


def test_whole_days():
    """A day is read whole: the year of another day, a part of a longer one, a number of a section and a row of months are none."""
    if not takes_days():
        return check("days in other writings are only told", True)
    told = b"as a date that can be another day, or as figures that can be something else"
    for given, line, gone, stay in (("2021-05-08", "Deadline: May 3, 2021 May 8, 2021", "May 8, 2021", "Deadline: May 3, 2021"), ("2021-05-08", "So in 2021 May 8, 2021 came", "May 8, 2021", "So in 2021"), ("06/16/2020", "On 15-16 June 2020, we", "16 June 2020", "On 15-"), ("06/16/2020", "On 15/16.06.2020 we", "16.06.2020", "On 15/"),
                                    ("2018-07-06", "from 4-6th July 2018, in", "6th July 2018", "from 4-"), ("2020-05-11", "1938-May 11, 2020 and", "May 11, 2020", "1938-"), ("10/20/2020", "Seen on 20 Oct 20 there", "20 Oct 20", "Seen on"), ("03/14/1961", "3-14-61 Seen in the office", "3-14-61", "Seen in the office")):
        paper([(72, 700, 11, line)])
        both_ways(f"whole days: {given}, {line}", [given], (gone,), (stay,))
    for given, line in (("05/08/2021", "It ended in 2021. May 8 was a day, May 9, 2021 too"), ("2009-01-06", "on 14/05/2009 there"), ("06/02/2012", "IP 2.6.12.1 says"), ("12/31/2018", "It ends by December 31, 2030, and")):
        paper([(72, 700, 11, line)])
        both_ways(f"whole days, others: {given}, {line}", [given], (), (line,))
    for given, line in (("06/15/2020", "On 15-16 June 2020, we"), ("06/16/2020", "On June 15-16, 2020 we"), ("04/15/2010", "Sections 4-15-13 and 4-15-10 say"), ("04/15/2013", "4-15-13. Repealed."), ("2012-04-03", "4.3.12 Clock Mode"), ("2012-04-03", "4.3.12 requests for all"), ("10/20/2020", "Sep 20 Oct 20 Nov 20"), ("07/20/16", "Seen on 20/07/2016 there")):
        paper([(72, 700, 11, line)])
        both_ways(f"whole days, told: {given}, {line}", [given], (), (line,), 6, told)
    # figures of others that would make one together
    for given, lines, status in (("2008-09-30", ("of 2.1 million (2008/09: 3.0 million)",), 6), ("07/10/2002", ("071", "0.200"), 0), ("March 23, 2005", ("31 March 220 322",), 0), ("1973-06-12", ("14.02.1973", "06.12.1980"), 0), ("44-17-22", ("144 172 25",), 0), ("44-17-22", ("44", "17", "22"), 6)):
        paper([(72 + 60 * k * (given[0] == "0"), 700 - 14 * k * (given[0] != "0"), 11, t) for k, t in enumerate(lines)])
        redact(f"whole days, figures of others: {given}, {lines[0]}", "one.pdf", "one.out.pdf", "--text", given, status=status)
        check(f"whole days, figures of others: {given}, {lines[0]}, text", run("text", "one.out.pdf").stdout.decode().split() == " ".join(lines).split(), run("text", "one.out.pdf").stdout)
    paper([(72, 700, 11, "It began on 3/14/"), (72, 686, 11, "1961 in Boston")])
    both_ways("whole days: over two lines", ["03/14/1961"], ("3/14", "1961"), ("in Boston",))
    # over the end of a line
    paper([(72, 700, 11, "Deadline: May 3, 2021"), (72, 686, 11, "May 8, 2021 at noon"), (72, 640, 11, "from 14/05/2009"), (72, 626, 11, "01/06/2009")])
    both_ways("whole days: two lines", ["2021-05-08", "2009-01-06"], ("May 8, 2021",), ("May 3, 2021", "14/05/2009", "01/06/2009"), 6, told)


def test_very_writing():
    """What stands in the paper as the list writes it, with no letter or figure joined to it, goes, whatever stands beside it; and if it ever stays, the status is never 0."""
    lines = ("07/20/2016", "20.07.2016", "2016-07-20", "July 20, 2016", "07/20/16", "7/20/2016", "415-555-0134", "219-09-9999", "44172209", "Quillon Vexmoor", "Vexmoor, Quillon", "12 Quay Street", "q.vexmoor@example.org", "AB-1234-X")
    before = ("", "(", '"', "-", "\u2013", "/", ".", ":", "#", "*", "_", "=", "x-", "of ", "A/", "5-", "15/", "2016-", "No. ", "07/19/2016-", "07/19/2016 ", "July 19-", "Otto Lee/", "Otto Lee, ", "DOB:", "Room 12 ", "12. ", "$12 ", "(12) ", "Page 1 of 2 ")
    behind = ("", ")", '"', "-", "\u2013", "/", ".", ",", ";", ":", "*", "_", "=", "-x", " of", "/A", "-5", "/15", "-2017", "-07/21/2016", "\u201307/21/2016", "/07/21/2016", " 07/21/2016", "-21.07.2016", "-2016-07-21", "-July 21", "-present", "/Otto Lee", ", Otto Lee", "(2)", "-0135", " ext. 5", " 14", "&December 20, 2018")
    for given in lines:
        rows = [f"Seen {a}{given} there" for a in before] + [f"Seen {given}{b} there" for b in behind]
        for part in range(0, len(rows), 32):
            paper([(72, 770 - 23 * k, 10, t) for k, t in enumerate(rows[part:part + 32])])
            for only in (True, False):
                more = () if only else ("--text", "Orrvik")
                r = run("redact", "one.pdf", "-o", "one.out.pdf", "--force", "--text", given, *more)
                left = [t for t in run("text", "one.out.pdf").stdout.decode().splitlines() if re.search(r"(?<![^\W_])" + re.escape(given) + r"(?![^\W_])", t)]
                check(f"the very writing: {given}", not left and r.returncode in (0, 6), (r.returncode, left, r.stderr[-200:]))
    # a day behind the end of another line
    for upper, lower in (("It has number 12", "March 14, 1961 and more"), ("See # 4", "March 14, 1961 and more"), ("Page 1 of 2", "March 14, 1961")):
        paper([(72, 700, 11, upper), (72, 686, 11, lower)])
        both_ways(f"the very writing: below {upper}", ["March 14, 1961"], ("March 14",), (upper,))


def test_boxes():
    """A line whose letters stand by themselves, as in the boxes of a form, spaced, down the page or in cells, goes as if they stood together; and in another writing it is told."""
    at = lambda t, x, y: f"BT /H 11 Tf {x:g} {y:g} Td ({t}) Tj ET "
    bare = lambda t: re.sub(r"\W", "", t)
    draw = {"boxes": lambda t: "".join(at(c, 150 + 14 * k, 700) for k, c in enumerate(t)), "boxes without signs": lambda t: "".join(at(c, 150 + 14 * k, 700) for k, c in enumerate(bare(t))), "wide boxes": lambda t: "".join(at(c, 150 + 24 * k, 700) for k, c in enumerate(bare(t))),
            "groups of boxes": lambda t: "".join(at(c, 150 + 60 * g + 14 * k, 700) for g, part in enumerate(re.findall(r"\w+", t)) for k, c in enumerate(part)), "a character spacing": lambda t: f"3 Tc {at(t, 150, 700)} 0 Tc ", "a narrow one": lambda t: f"1 Tc {at(t, 150, 700)} 0 Tc ",
            "down the page": lambda t: "".join(at(c, 150, 720 - 13 * k) for k, c in enumerate(t)), "cells": lambda t: "".join(at(part, 150 + 80 * k, 700) for k, part in enumerate(re.findall(r"\w+", t))), "below each other": lambda t: "".join(at(part, 150, 720 - 14 * k) for k, part in enumerate(re.findall(r"\w+", t))),
            "blanks between": lambda t: at(" ".join(t), 150, 700), "a soft hyphen": lambda t: at(t[:-2] + "\\255" + t[-2:], 150, 700), "a year cut by a line": lambda t: at("It was " + t[:-2], 72, 700) + at(t[-2:] + " and more", 72, 686), "between letters": lambda t: at(f"from{t}to", 150, 700)}
    for given in ("03/14/1961", "3/14/1961", "14.03.1961", "1961-03-14", "07/20/16", "219-09-9999", "555-010-0142", "44172209", "4-15-13"):
        for how, content in draw.items():
            if "-" not in given and "/" not in given and "." not in given and how in ("a year cut by a line", "cells", "below each other"):
                continue
            page_doc(at("Date", 72, 740) + content(given) + at("We go on here", 72, 500)).write("box.pdf")
            r = run("redact", "box.pdf", "-o", "box.out.pdf", "--force", "--text", given)
            left = re.sub(r"\D", "", run("text", "box.out.pdf").stdout.decode())
            check(f"boxes: {given}, {how}", r.returncode == 6 or r.returncode == 0 and not left, (r.returncode, left, r.stderr[-200:]))
            if how == "a year cut by a line" and given.endswith("1961"):
                # `3/14/19` is a day by itself
                check(f"boxes: {given}, {how}, it is told and stays", r.returncode == 6 and left, (r.returncode, left, r.stderr[-200:]))
            elif given not in ("219-09-9999", "555-010-0142", "44172209", "4-15-13"):
                check(f"boxes: {given}, {how}, it goes", r.returncode == 0 and not left, (r.returncode, left, r.stderr[-200:]))
    for given, shown in (("03/14/1961", "031461"), ("03/14/1961", "14031961"), ("March 14, 1961", "03141961")):
        page_doc(at("Date of birth", 72, 740) + draw["boxes"](shown)).write("box.pdf")
        redact(f"boxes: {given} as {shown}", "box.pdf", "box.out.pdf", "--text", given, status=6)


def test_odd_lines():
    """No line of a list makes the program fail: other figures and letters, signs that turn the direction, very long numbers."""
    wide = lambda t: "".join(chr(ord(c) + 0xFEE0) if 33 <= ord(c) < 127 else "\u3000" if c == " " else c for c in t)
    arabic = lambda t: "".join(chr(0x660 + int(c)) if "0" <= c <= "9" else c for c in t)
    lines = ("03/14/1961", "1961-03-14", "March 14, 1961", "14 de marzo de 1961", "Quillon Vexmoor", "Quillon Vexmoor 44172209", "Quillon Vexmoor (DOB 03/14/1961)", "+1 (555) 010-0142", "1.250,00 \u20ac", "Name\tMRN", "15-16 June 2020", "Harborstra\xdfe 12")
    page_doc("BT /H 11 Tf 72 700 Td (It was on 03/14/1961 and on March 14, 1961.) Tj 0 -30 Td (See 1961-03-14 and Quillon Vexmoor.) Tj ET").write("odd.pdf")
    for given in ("03/14/1961", "1961-03-14", "March 14, 1961") if takes_days() else ():
        for change in (wide, arabic):
            redact(f"odd lines: {change(given)!a}", "odd.pdf", "odd.out.pdf", "--text", change(given))
            check(f"odd lines: {change(given)!a}, text", given not in run("text", "odd.out.pdf").stdout.decode())
    pick = random.Random(5)
    signs = ("\u200f", "\u202e", "\u2066", "\xad", "\ufeff", "\u0301", "\u2028", "\x07", "\ufffd", "\U0001f600", "\u0e33", "\u1100\u1161", "\ufb01", "\u0130", "\u3099", "\u2460", "\xbd", "<", ">", "&nbsp;", '"', "(", "|", "\t", ";", "@", "\u2026", "--", "\u2014", "//", "\\", "\u20ac")
    for part in range(12):
        some = []
        for _ in range(40):
            t = pick.choice(lines)
            for _ in range(pick.randrange(1, 4)):
                k, i = pick.randrange(6), pick.randrange(len(t) + 1)
                t = (wide(t), arabic(t), t[:i] + pick.choice(signs) * pick.choice((1, 2, 30)) + t[i:], t + pick.choice(("", " ", ", ")) + pick.choice(lines), t[:i] + str(pick.randrange(10**9)) * pick.choice((1, 20)) + t[i:], t[::-1])[k]
            # longer ones are refused before they are read
            some.append(t if len(t.encode()) < 1000 else t[:200])
        (WORK / "odd.txt").write_text("\n".join(some) + "\n", encoding="utf-8")
        for args in (("redact", "odd.pdf", "-o", "odd.out.pdf", "--force"), ("pii", "odd.pdf")):
            r = run(*args, "--text-file", "odd.txt")
            check(f"odd lines: part {part}, {args[0]}", r.returncode in (0, 4, 6), (r.returncode, r.stderr[:200]))


def test_order_of_columns():
    """A comma with a blank behind it has the surname first, and one line never turns the others round."""
    text = ("Signed by Lars Harbor in Boston.", "Dear Mr. Harbor,", "HARBOR: I agree.", "Harbor paid the rent.", "Harbor L, Smith B.", "L. Harbor", "Tenant: Harbor")
    paper([(72, 740 - 30 * k, 11, t) for k, t in enumerate(text)])
    for lines in (["Harbor, Lars"], ["Harbor, Lars", "Thomas, D. R."], ["Harbor, Lars", "Kent, P."], ["Harbor, Lars", "Grant, Di"], ["Harbor,Lars,44172209", "Thomas,D. R.,44172210"], ["Harbor,Lars,44172209", "Silva,Di,21902485"], ["Harbor\tLars", "Kent\tPaula"], ["Last name\tName\tRecord No.", "Harbor\tLars\t44172209", "Kent\tP.\t50089665"]):
        (WORK / "list.txt").write_text("\n".join(lines) + "\n")
        redact(f"the order of columns: {lines}", "one.pdf", "one.out.pdf", "--text-file", "list.txt", status=6)
        left = run("text", "one.out.pdf").stdout.decode().split("\n")
        check(f"the order of columns: {lines}, text", "Dear Mr. ," in left and "Signed by in Boston." in left and not any("L. Harbor" in t or "Harbor L" in t for t in left), left)
    for line, text, status in (("Li Na\tde la Vexa\t52684400", "Dear Mr. de la Vexa,", 6), ("James\tvan Harbor\t84629870", "We met Peter J. Harbor there", 6)):
        paper([(72, 700, 11, text)])
        (WORK / "list.txt").write_text(line + "\n")
        redact(f"the order of columns: {line!r}", "one.pdf", "one.out.pdf", "--text-file", "list.txt", status=status)
        check(f"the order of columns: {line!r}, text", run("text", "one.out.pdf").stdout.decode().strip() == text, run("text", "one.out.pdf").stdout)


def test_pieces_under_clips():
    """A line that is drawn in two or three pieces, each under a clip of its own, goes wherever it is cut."""
    for given in ("20/02/2018", "2018-02-20", "February 20, 2018", "20 Feb 2018", "219-09-9999", "44172209", "Quillon Vexmoor"):
        for cuts in [(k,) for k in range(1, len(given))] + [(k, k + 2) for k in range(1, len(given) - 2)]:
            parts = [given[a:b] for a, b in zip((0, *cuts), (*cuts, len(given)))]
            at, ops = 0, []
            for t in parts:
                ops.append(f"q {72 + 6.6 * at:g} 690 {6.6 * len(t):g} 24 re W n BT /C 11 Tf {72 + 6.6 * at:g} 700 Td ({t}) Tj ET Q")
                at += len(t)
            page_doc(" ".join(ops) + " BT /C 11 Tf 72 660 Td (We go on here) Tj ET", fonts="/C <</Type/Font/Subtype/Type1/BaseFont/Courier/Encoding/WinAnsiEncoding>>").write("clips.pdf")
            redact(f"pieces under clips: {'|'.join(parts)}", "clips.pdf", "clips.out.pdf", "--text", given)
            left = run("text", "clips.out.pdf").stdout.decode().strip()
            check(f"pieces under clips: {'|'.join(parts)}, text", left == "We go on here", left)


def test_no_figure_is_cut():
    """What is taken begins and ends where a figure does: the last `1` of a price before a telephone is no code of a country, and neither is a `1` that stands loose."""
    at = lambda t, x, y=700: f"BT /H 11 Tf {x:g} {y:g} Td ({t}) Tj ET "
    plain = lambda t: t.replace("(", "\\(").replace(")", "\\)")
    us, es, uk = "(910) 799-1411", "612 34 56 78", "+44 20 7946 0018"
    for given, before, number in ((us, "Paid 4,501", us), (us, "(910) 285-5711", us), (us, "Room 1", us), (us, "at 201", "910-799-1411"), (us, "Paid 4,501.", "910.799.1411"), (us, "(1)", us), (us, "1", us), (us, "1 -", us), (es, "Paid 40,034", es), (es, "Nr 5734", es), ("+34 " + es, "Nr 5734", es), (uk, "Nr 5744", "20 7946 0018"), ("+1 " + us, "Room 1", us)):
        for gap in (3, 6, 20, 60):
            page_doc(at(plain(before), 72) + at(plain(number), 72 + 0.333 * 11 * len(re.findall("[()]", before)) + helvetica(re.sub("[()]", "", before), 11) + gap)).write("one.pdf")
            redact(f"no figure is cut: {given}, {before}, {gap}", "one.pdf", "one.out.pdf", "--text", given)
            left = " ".join(run("text", "one.out.pdf").stdout.decode().split())
            check(f"no figure is cut: {given}, {before}, {gap}, text", left == before, left)
        for sign in ("  ", "; ", "/"):
            paper([(72, 700, 11, before + sign + number)])
            both_ways(f"no figure is cut: {given}, {before}{sign}", [given], (number[-4:],), (before,))
    for given, line in ((us, "Call +1 (910) 799-1411 now"), (us, "Call 1-910-799-1411 now"), (us, "Call 1.910.799.1411 now"), (us, "Tel 1 (910) 799-1411 now"), (us, "Call 001 910 799 1411 now"), (us, "Call 19107991411 now"), (es, "Llame +34 612 34 56 78 now"), (es, "Llame 0034 612 34 56 78 now"), (es, "Llame 34-612-34-56-78 now"), (uk, "Call 0044 20 7946 0018 now")):
        paper([(72, 700, 11, line)])
        redact(f"the code of a country: {line}", "one.pdf", "one.out.pdf", "--text", given)
        left = run("text", "one.out.pdf").stdout.decode()
        check(f"the code of a country: {line}, text", not re.search(r"\d", left) and "now" in left, left)
    # two cells that have the figures of an amount together
    page_doc(at("Over 200,000 +", 72) + "".join(at(t, 200 + 40 * k) for k, t in enumerate("0007"))).write("one.pdf")
    redact("no figure is cut: two cells", "one.pdf", "one.out.pdf", "--text", "2,000,000")
    # another number that has the figures of the list within it, in groups
    for given, line in ((us, "Paid 910 799 14115 now"), ("219-09-9999", "Nr 5219 09 9999 there"), ("219-09-9999", "Nr 219 09 99995 there"), ("44172209", "Nr 994417 2209 there"), ("555-010-0142", "Nr 7555 010 0142 there")):
        paper([(72, 700, 11, line)])
        both_ways(f"no figure is cut: {line}", [given], (), (line,), 6)
    # the writing of the list goes whatever figure touches it, and that stays
    for given in ("219-09-9999", "4111-1111-1111-1111", "2019-004417", "44172209", "910-799-1411", "ES91 2100 0418 4502 0005 1332", "43768122-F"):
        for before, after in (("", "5"), ("", "03/15/1961 Boston"), ("5", "")):
            paper([(72, 700, 11, f"And {before}{given}{after} there")])
            both_ways(f"a figure touches it: {before}, {given}, {after}", [given], (given,), (f"And {before}{after} there" if before or after else "And there",))
    for given, first, number in (("910-799-1411", "$7", "910.799.1411"), ("4111111111111111", "at 201", "4111 1111 1111 1111"), ("43768122-F", "Nr 5734", "43768122F"), ("00351 912 345 678", "at 201", "00351912345678"), ("+351912345678", "No. 12", "351912345678")):
        page_doc(at(first, 72) + at(number, 72 + helvetica(first.replace("$", "0"), 11))).write("one.pdf")
        redact(f"a string touches it: {given}, {first}", "one.pdf", "one.out.pdf", "--text", given)
        left = " ".join(run("text", "one.out.pdf").stdout.decode().split())
        check(f"a string touches it: {given}, {first}, text", left == first, left)
    # a day is another one with a figure more
    for given, line, status in (("1/02/1961", "On 11/02/1961 there", 0), ("03/04/19", "On 03/04/1961 there", 0), ("3/14/1961", "On 031419611 there", 6)):
        paper([(72, 700, 11, line)])
        both_ways(f"a figure touches a day: {line}", [given], (), (line,), status)
    for given, line, left in (("03/04/61", "On 03/04/61B7 there", "On B7 there"), ("03/14/1961", "On 219-09-999903/14/1961 there", "On 219-09-9999 there")):
        paper([(72, 700, 11, line)])
        both_ways(f"a figure touches a day: {line}", [given], (), (left,))
    # numbers that are made of a day, and a day with another sign beside a figure
    for given, line, left in (("03/14/1961", "Nr 03141961-001 there", "Nr -001 there"), ("03/14/1961", "Nr 03141961/2 there", "Nr /2 there"), ("03/14/1961", "Nr KV03141961-2 there", "Nr KV -2 there"), ("03/14/1961", "Nr 03141961.5 there", "Nr .5 there"), ("03/14/1961", "Nr 12-03141961 there", "Nr 12- there"), ("1961-03-14", "Nr 19610314-1234 there", "Nr -1234 there"), ("14/03/61", "Nr 140361-1234 there", "Nr -1234 there"), ("3/14/1961", "Nr 03141961-001 there", "-001 there"), ("03/14/1961", "Nr 001-03-14-1961 there", "Nr 001- there")):
        paper([(72, 700, 11, line)])
        redact(f"a number of a day: {given}, {line}", "one.pdf", "one.out.pdf", "--text", given)
        text = " ".join(run("text", "one.out.pdf").stdout.decode().split())
        check(f"a number of a day: {given}, {line}, text", left.replace(" ", "") in text.replace(" ", "") and "1961" not in text and "0361" not in text, text)
    page_doc(at("44172", 72) + at("14.05.1985", 72 + helvetica("44172", 11))).write("one.pdf")
    redact("a day beside a figure, two strings", "one.pdf", "one.out.pdf", "--text", "14/05/1985")
    check("a day beside a figure, two strings, text", run("text", "one.out.pdf").stdout.decode().strip() == "44172", run("text", "one.out.pdf").stdout)
    for given, line in (("14/05/1985", "Nr 4417214.05.1985 there"), ("14/03/61", "Nr 14036112345 there"), ("03/14/1961", "Nr 2016-03-14-1961 there"), ("07/20/2016", "Nr 2016-07-20-2016 there")):
        paper([(72, 700, 11, line)])
        r = run("redact", "one.pdf", "-o", "one.out.pdf", "--force", "--text", given)
        text = run("text", "one.out.pdf").stdout.decode().strip()
        check(f"a day in doubt: {given}, {line}, told or gone", r.returncode == (6 if text == line else 0), (r.returncode, text, r.stderr))
    # figures on both sides of a day with another sign than in the list
    paper([(72, 700, 11, "Nr 4417214.05.19857 there")])
    both_ways("a day between figures", ["14/05/1985"], (), ("4417214.05.19857",), 6)
    # telephones as other programs write them, in one piece
    for given, line, left in (("19107991411", "Call (910) 799-1411 now", "Call  now"), ("09876543210", "Call (+91) 98765 43210 now", ""), ("+74951234567", "Call 495 123 45 67 now", ""), ("9107991411", "Call 1910-799-1411 now", ""), ("05321234567", "Call 90 532 123 4567 now", "")):
        paper([(72, 700, 11, line)])
        both_ways(f"in one piece: {given}, {line}", [given], (re.sub(r"\D", "", given)[-4:],), ("now",))
    # a code that the list writes is one only where it is a word of its own
    for given in ("1-910-555-0134", "1 (910) 555-0134", "+1 910 555 0134", "001 910 555 0134"):
        for before in ("Paid 45.01", "Paid 45.001", "Nr 45-1", "x1", "A-1", "0.1"):
            for gap in (" ", "  ", ") Tj 40 0 Td ("):
                page_doc(f"BT /H 11 Tf 72 700 Td ({before}{gap}\\(910\\) 555-0134) Tj ET").write("one.pdf")
                redact(f"a word of its own: {given}, {before}", "one.pdf", "one.out.pdf", "--text", given)
                left = run("text", "one.out.pdf").stdout.decode().strip()
                check(f"a word of its own: {given}, {before}, text", left == before, left)
    # the figures of the line above are of somebody else, and what stays of a telephone behind another code is told
    paper([(72, 714, 11, "Room 1"), (72, 700, 11, us)])
    both_ways("the line above", ["19107991411"], ("1411",), ("Room 1",))
    paper([(72, 700, 11, "Call 8912 345-67-89 now")])
    both_ways("another head of a telephone", ["9123456789"], (), ("8912 345-67-89",), 6)


def test_held_back_where_no_page_shows_it():
    """What is held back is told also in the text that is said for some letters, in a drawing that no page draws and in the label of a page: with the status 6, never with 0."""
    helv = "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"
    word = "BT /H 11 Tf 72 620 Td (word) Tj ET"
    form = "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<</Font<</H {helv}>>>>%s>>"
    cell = "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 200 20]/XStep 200/YStep 20/Resources<</Font<</H {helv}>>>>>>"
    note = "/Annots[<</Type/Annot/Subtype/Stamp%s/Rect[72 600 200 620]/AP<</N %s>>>>]"
    for given, held in (("219-09-9999", "5219 09 9999"), ("44172209", "4417 22091"), ("03/14/1961", "031419611"), ("(910) 799-1411", "5910 799 1411"), ("Quillon Vexmoor", "Vexmoor"), ("Quillon Vexmoor", "nobody of the list")):
        text = f"BT /H 11 Tf 72 620 Td (See {held} there) Tj ET"
        # content, resources, entries of the page, the drawing, entries of the catalogue, and where the message says it is
        unseen, seen = b"in texts that no page shows", b"on page 1"
        places = {
            "ActualText": (f"/Span<</ActualText(See {held} there)>>BDC {word} EMC", "", "", form % "", "", unseen), "ActualText as on the page": (f"/Span<</ActualText(See {held} there)>>BDC {text} EMC", "", "", form % "", "", seen),
            "soft mask": ("q /G0 gs 72 600 50 10 re f Q", "/ExtGState<</G0<</SMask<</S/Luminosity/G {form}>>>>>>", "", form % "/Group<</S/Transparency/CS/DeviceGray>>", "", unseen), "pattern": ("/Pattern cs /P0 scn 72 600 50 10 re f", "/Pattern<</P0 {form}>>", "", cell, "", unseen),
            "hidden note": (word, "", note % ("/F 2", "{form}"), form % "", "", unseen), "note": (word, "", note % ("", "{form}"), form % "", "", seen), "form that is drawn": ("/X0 Do", "/XObject<</X0 {form}>>", "", form % "", "", seen),
            "form that is not drawn": (word, "/XObject<</X0 {form}>>", "", form % "", "", b""), "label": (word, "", "", form % "", f"/PageLabels<</Nums[0<</P(See {held} there)>>]>>", b"in other texts beside the pages"), "label with a number": (word, "", "", form % "", f"/PageLabels<</Nums[0<</S/r/P(See {held} there )>>]>>", b"in other texts beside the pages")}
        for place, (content, resources, more, drawing, catalog, where) in places.items():
            if held == "Vexmoor" and "label" in place:
                continue
            m = Maker()
            m.add("root", f"<</Type/Catalog/Pages {{tree}}{catalog}>>")
            m.add("tree", "<</Type/Pages/Count 1/Kids[{page}]>>")
            m.add("helv", helv)
            m.add("form", drawing, text.encode())
            m.add("page", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{content}}/Resources<</Font<</H {{helv}}>>{resources}>>{more}>>")
            m.add("content", "<<>>", ("BT /H 11 Tf 72 760 Td (We go on here.) Tj ET " + content).encode())
            m.write("unseen.pdf")
            # a drawing that nothing draws is not in the new file
            nobody = "nobody" in held or not where
            r = redact(f"no page shows it: {held}, {place}", "unseen.pdf", "unseen.out.pdf", "--text", given, status=0 if nobody else 6)
            check(f"no page shows it: {held}, {place}, where", nobody or where in r.stderr and (where != seen or unseen not in r.stderr), r.stderr)


def test_held_back_and_hidden():
    """What the search holds back refuses the file where the content still says it, whether it can be seen or not; the same in sight on another page changes nothing."""
    text = "BT /H 11 Tf 72 620 Td (Nr 125000A there) Tj ET"
    word = "BT /H 11 Tf 72 620 Td (word) Tj ET"
    form = "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<</Font<</H {helv}>>>>%s>>"
    places = {
        "in sight": (text, "", "", form % ""), "white": ("1 1 1 rg " + text, "", "", form % ""), "off the page": (text.replace("72 620", "72 -300"), "", "", form % ""), "clipped": ("q 0 0 5 5 re W n " + text + " Q", "", "", form % ""),
        "behind black": (text + " 0 g 60 610 200 25 re f", "", "", form % ""), "ActualText": ("/Span<</ActualText(Nr 125000A there)>>BDC " + word + " EMC", "", "", form % ""), "layer": ("/OC /L0 BDC " + text + " EMC", "/Properties<</L0 {layer}>>", "", form % ""),
        "soft mask": ("q /G0 gs 72 600 50 10 re f Q", "/ExtGState<</G0<</SMask<</S/Luminosity/G {form}>>>>>>", "", form % "/Group<</S/Transparency/CS/DeviceGray>>"), "hidden note": (word, "", "/Annots[<</Type/Annot/Subtype/Stamp/F 2/Rect[72 600 200 620]/AP<</N {form}>>>>]", form % "")}
    for place, (content, resources, more, drawing) in places.items():
        for sight in ("", text):
            m = Maker()
            m.add("root", "<</Type/Catalog/Pages {tree}/OCProperties<</OCGs[{layer}]/D<</OFF[{layer}]/Order[]>>>>>>")
            m.add("layer", "<</Type/OCG/Name(Layer)>>")
            m.add("tree", "<</Type/Pages/Count 2/Kids[{p0} {p1}]>>")
            m.add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
            m.add("form", drawing, text.encode())
            for k, (own, res, other) in enumerate(((content, resources, more), (sight, "", ""))):
                m.add(f"p{k}", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{c{k}}}/Resources<</Font<</H {{helv}}>>{res}>>{other}>>")
                m.add(f"c{k}", "<<>>", ("BT /H 11 Tf 72 760 Td (We go on here.) Tj ET " + own).encode())
            m.write("held.pdf")
            (WORK / "held.out.pdf").unlink(missing_ok=True)
            redact(f"held back, {place}, {'and in sight' if sight else 'alone'}", "held.pdf", "held.out.pdf", "--text", "1,250.00", status=4)
            check(f"held back, {place}: nothing is written", not (WORK / "held.out.pdf").exists())


def test_cut_by_a_string():
    """The end of a string is no end of a cell: a word that goes on in the next string is another one."""
    cell = lambda t: t.replace("(", "\\(").replace(")", "\\)")
    for given, line in (("Karen Vexmoor", "It was Karen Vexley who paid"), ("December 31, 2018", "It ends by December 31, 2030, and"), ("555-010-0142", "Call 555-010-0177 now"), ("12 Quay Street", "at 12 Quay Station now")):
        for k in range(8, len(line)):
            page_doc(f"BT /C 11 Tf 72 700 Td ({cell(line[:k])}) Tj ({cell(line[k:])}) Tj ET", fonts="/C <</Type/Font/Subtype/Type1/BaseFont/Courier/Encoding/WinAnsiEncoding>>").write("cut.pdf")
            redact(f"cut by a string: {line[:k]}|{line[k:]}", "cut.pdf", "cut.out.pdf", "--text", given)
            left = run("text", "cut.out.pdf").stdout.decode().strip()
            check(f"cut by a string: {line[:k]}|{line[k:]}, text", left == line, left)


def test_short_first_names():
    """`Di`, `Da` and `Van` are first names beside a number, and a list of two columns says itself which of them has the first names."""
    for line, text in (("Di Vexmoor 44172209", "Then Di Vexmoor came"), ("Da Vexmoor 44172209", "Then Vexmoor, Da came"), ("Van Vexmoor\t44172209", "Then Van Vexmoor came"), ("Li Na Vexmoor 44172209", "Then Li Na Vexmoor came"), ("Karen\tVexmoor\t44172209", "Karen Vexmoor came, then Vexmoor K"), ("Karen;Vexmoor;44172209", "Karen Vexmoor came, then K. Vexmoor"),
                       ("Vexmoor\tKaren\t44172209", "Karen Vexmoor came, then Vexmoor K"), ("Maria Elena Rosa Vexmoor Harbor Talmoor 44172209", "Then Maria Elena Rosa Vexmoor Harbor Talmoor came")):
        paper([(72, 700, 11, text)])
        (WORK / "line.txt").write_text(line + "\n")
        redact(f"a short first name: {line!r}", "one.pdf", "one.out.pdf", "--text-file", "line.txt")
        check(f"a short first name: {line!r}, text", "moor" not in run("text", "one.out.pdf").stdout.decode(), run("text", "one.out.pdf").stdout)


def test_telephones_with_a_country():
    """A telephone is the same with and without the code of its country."""
    america, spain = ["(555) 010-0142", "555-010-0142", "+1 555 010 0142", "1-555-010-0142", "+1 (555) 010-0142", "001 555 010 0142"], ["612 345 678", "+34 612 345 678", "+34 612 34 56 78", "0034 612 345 678"]
    for ways in (america, spain):
        paper([(72, 700 - 20 * k, 11, f"Call {t} now") for k, t in enumerate(ways)] + [(72, 400, 11, "Code 555-010-0143 and 219-09-9999 stay")])
        for given in ways:
            both_ways(f"telephones: {given}", [given], [t.lstrip("+0") for t in ways], ("555-010-0143", "219-09-9999"))


def test_telephones_of_the_world():
    """A telephone of any country is the same with its code, with what is dialled at home and with neither, in every writing of both."""
    lands = {"Spain": ("34", "", "612 34 56 78"), "India": ("91", "0", "98200 12345"), "Russia": ("7", "8", "912 345 67 89"), "Britain": ("44", "0", "20 7946 0018"), "Germany": ("49", "0", "151 2345 6789"), "Portugal": ("351", "", "912 345 678"), "Brazil": ("55", "0", "11 91234 5678"), "Turkey": ("90", "0", "532 123 4567"), "Ireland": ("353", "0", "1 677 8512"), "Norway": ("47", "", "22 86 43 17"), "Italy": ("39", "", "06 698 1234")}
    for land, (code, home, number) in lands.items():
        bare = number.replace(" ", "")
        ways = [f"+{code} {number}", f"+{code}{bare}", f"00{code} {number}", number.replace(" ", "-"), bare] + ([f"{home}{number}", f"{home}{bare}"] if home else []) + ([f"+{code} (0){number}", f"({home}{number.split()[0]}) {' '.join(number.split()[1:])}"] if home == "0" else [])
        for given in ways if len(bare) > 8 else [t for t in ways if t != home + bare]:
            # `8912 345 67 89` is one of Russia only for a list that has its code
            shown = [t for t in ways if land != "Russia" or t != home + number or given.startswith(("+7", "007", "8"))]
            paper([(72, 740 - 20 * k, 11, f"Call {t} now") for k, t in enumerate(shown)] + [(72, 400, 11, "Code 555-010-0143 and 219-09-9999 stay")])
            redact(f"telephones of the world: {land}, {given}", "one.pdf", "one.out.pdf", "--text", given)
            left = run("text", "one.out.pdf").stdout.decode()
            check(f"telephones of the world: {land}, {given}, text", number.split()[-1] not in left and bare[-5:] not in left and "555-010-0143 and 219-09-9999" in left, left)
    # what cannot be known is told: whose country a number in one piece is of
    for given, line in (("9123456789", "Call 8912 345-67-89 now"), ("044172209", "Nr 94417 2209 there")):
        paper([(72, 700, 11, line)])
        both_ways(f"telephones of the world: {given}, {line}", [given], (), (line,), 6)
    # a number that begins like a code is none for that
    for given, line in (("351.234.567-89", "Nr 234567890 there"), ("441722", "Nr 1722 there"), ("4111 1111 1111 1111", "Nr 11 1111 1111 1112 there")):
        paper([(72, 700, 11, line)])
        redact(f"telephones of the world: {given} is none", "one.pdf", "one.out.pdf", "--text", given)
        check(f"telephones of the world: {given} is none, text", line in " ".join(run("text", "one.out.pdf").stdout.decode().split()), line)


def test_half_a_surname():
    """A half of a surname with a hyphen goes with the first name, but never when another word is joined to it: that is somebody else, and is told."""
    dashes = ("-", "\\226", "\\227", " - ", " \\226 ", "-) Tj 0 -14 Td (")
    others = [t.format(d=d) for d in dashes for t in ("Smith{d}Brown A came", "A. Smith{d}Brown came", "Mr. Smith{d}Brown came", "A. Jones{d}Brown came", "Brown{d}Smith A came", "Anna Smith{d}Brown came", "Anna Jones{d}Brown came", "Smith{d}Brown, Anna", "Brown{d}Smith, Anna", "ANNA SMITH{d}BROWN CAME")] + [
        "Anna Smith Brown came", "Smith Vexmoor, Anna", "Anna Smith-Browning came", "Anna Smith-led work"]
    whole = "It was signed by Anna Smith-Jones in Boston."
    for given in ("Anna Smith-Jones", "Smith-Jones, Anna"):
        for line in others:
            for head in (whole, "The lease ends soon."):
                page_doc(f"BT /H 11 Tf 72 700 Td ({head}) Tj 0 -40 Td ({line}) Tj 0 -40 Td (Nothing else.) Tj ET").write("one.pdf")
                before = run("text", "one.pdf").stdout.decode().split("\n", 1)[1]
                r = redact(f"half a surname: {line}", "one.pdf", "one.out.pdf", "--text", given, status=6)
                left = run("text", "one.out.pdf").stdout.decode()
                check(f"half a surname: {line}, text", left.split() [-len(before.split()):] == before.split(), (left, before))
        for line, gone in (("Anna Smith came", "Smith"), ("Smith, Anna came", "Smith"), ("Anna Jones came", "Jones"), ("ANNA SMITH PAID THE RENT", "SMITH"), ("Anna Smith's house", "Smith"), ("Anna Smith - plaintiff", "Smith"), ("Anna Smith Jr. came", "Smith"), ("Anna Smith Jones came", "Smith"), ("Anna Jones-Smith came", "Smith")):
            paper([(72, 700, 11, whole), (72, 660, 11, line)])
            both_ways(f"half a surname, hers: {line}", [given], (gone,))
    # at the end of a line or a cell, where a name can be cut off
    for given, name in (("Anna Smith-Jones", "Brown-Jones A"), ("Anna Smith-Jones", "Brown-Jones An"), ("Anna Smith", "Brown-Smith A"), ("Anna Smith-Jones", "Brown\u2013Jones A")):
        for head in (whole, "It was signed by Anna Smith in Boston."):
            paper([(72, 700, 11, head), (72, 660, 11, name), (240, 660, 11, "44"), (72, 640, 11, name)])
            redact(f"half a surname: {name} at the end", "one.pdf", "one.out.pdf", "--text", given, status=6)
            check(f"half a surname: {name} at the end, text", run("text", "one.out.pdf").stdout.decode().count(name) == 2, run("text", "one.out.pdf").stdout)
    for line in ("Ana Prado Ruiz vino", "Prado Ruiz vino", "Ana Prado y Ruiz vino", "Ana Prado de Ruiz vino", "A. Prado Ruiz", "Sr. Prado Ruiz", "Ruiz Prado, Ana", "ANA PRADO RUIZ"):
        paper([(72, 700, 11, "Firma Ana Prado-Casas."), (72, 660, 11, line)])
        redact(f"half a surname: {line}", "one.pdf", "one.out.pdf", "--text", "Ana Prado-Casas", status=6)
        check(f"half a surname: {line}, text", line in run("text", "one.out.pdf").stdout.decode(), run("text", "one.out.pdf").stdout)
    paper([(72, 700, 11, "Firma Ana Prado-Casas."), (72, 660, 11, "Ana Prado y Luis Vexal vinieron")])
    both_ways("half a surname: two people", ["Ana Prado-Casas"], ("Prado",), ("Luis Vexal",))


def test_comma_between_people():
    """A comma behind a surname that has its first name before it stands between two people: the next first name is that of the next one."""
    for given, line, left in (("Carlos Vexmoor-Talmoor", "Carlos Vexmoor-Talmoor, Carlos Harbor y Ana Reis", "Carlos Harbor y Ana Reis"), ("Carlos Vexmoor-Talmoor", "C. Vexmoor-Talmoor, C. Harbor, A. Reis", "C. Harbor, A. Reis"), ("Gabriel Vexmoor-Santos", "Isaac Santos, G. Harbor", "Isaac Santos, G. Harbor"),
                              ("Carlos Vexmoor Talmoor", "Carlos Vexmoor Talmoor, Carlos Harbor y Ana Reis", "Carlos Harbor y Ana Reis"), ("Gabriel Vexmoor Santos", "Isaac Santos, G. Harbor", "Isaac Santos, G. Harbor"), ("Carlos Vexmoor", "Carlos Vexmoor, Carlos Harbor, Ana Reis", "Carlos Harbor, Ana Reis"),
                              ("Gabriel Santos", "Isaac Santos, Gabriel Harbor, Ana Reis", "Isaac Santos, Gabriel Harbor, Ana Reis"), ("Gabriel Santos", "I. Santos, G. Harbor and A. Reis", "I. Santos, G. Harbor and A. Reis"), ("Gabriel Santos", "Isaac Santos, G.", "Isaac Santos, G.")):
        paper([(72, 700, 11, f"It was signed by {given} there."), (72, 660, 11, line)])
        r = run("redact", "one.pdf", "-o", "one.out.pdf", "--force", "--text", given)
        text = run("text", "one.out.pdf").stdout.decode()
        check(f"a comma between people: {given}, {line}", r.returncode in (0, 6) and left in text and text.count(given.split()[-1].split("-")[-1]) == left.count(given.split()[-1].split("-")[-1]), (r.returncode, text, r.stderr))
    # and hers: the surname first, also behind a title, a word of the language, a letter of a list, and a double surname
    for given, line in (("Quillon Vexmoor", "Vexmoor, Quillon"), ("Quillon Vexmoor", "Seen: Vexmoor, Quillon and Ana Reis"), ("Quillon Vexmoor", "Mr. Vexmoor, Quillon"), ("Quillon Vexmoor", "Patient Vexmoor, Quillon"), ("Quillon Vexmoor", "A. Vexmoor, Quillon"), ("Quillon Vexmoor", "Ana Reis, Vexmoor, Quillon"),
                        ("Carlos Vexmoor-Talmoor", "Vexmoor-Talmoor, Carlos"), ("Carlos Vexmoor Talmoor", "Vexmoor Talmoor, Carlos")):
        paper([(72, 700, 11, f"It was signed by {given} there."), (72, 660, 11, line)])
        both_ways(f"a comma of hers: {line}", [given], ("moor", given.split()[0]))


def test_names_with_a_hyphen():
    """A surname with a hyphen is one and also two, with every kind of dash on the list, and a first name too."""
    for dash in ("-", "\u2010", "\u2011", "\u2013", "\u2212", "\u00ad"):
        for given in (f"Anna Smith{dash}Jones", f"Vexmoor{dash}Talmoor, Anna"):
            one, two = given.replace(", Anna", "").split()[-1].split(dash)
            for line in (f"Dear Ms. {one},", f"Dear Ms. {two},", f"{one} paid.", f"He met {two} there.", f"A. {one}", f"Patient: {two}", f"the {one}s", f"{one.upper()}: I agree."):
                paper([(72, 700, 11, f"It was signed by Anna {one}-{two} in Boston."), (72, 670, 11, line)])
                r = run("redact", "one.pdf", "-o", "one.out.pdf", "--force", "--text", given)
                left = run("text", "one.out.pdf").stdout.decode()
                check(f"a hyphen: {ascii(given)}, {line}", r.returncode == 6 or r.returncode == 0 and one not in left and two not in left, (r.returncode, r.stderr, left))
                check(f"a hyphen: {ascii(given)}, the whole", "signed by" in left and f"{one}-{two}" not in left, left)
    paper([(72, 700, 11, "Anne-Marie Vexmoor came."), (72, 670, 11, "Anne Marie Vexmoor came."), (72, 640, 11, "Anne Vexmoor came."), (72, 610, 11, "Quillon Al-Talmoor and Al Orrvik came.")])
    both_ways("a first name with a hyphen", ["Anne-Marie Vexmoor"], ("Vexmoor",), ("Talmoor",))
    both_ways("a short piece is no surname", ["Quillon Al-Talmoor"], ("Talmoor",), ("Al Orrvik",))


def test_long_runs():
    """A row of dashes in a column of codes is no number too large for the program."""
    for sign in ("-", " ", "#", "/", "."):
        rows = [(72, 700, 11, "Name"), (240, 700, 11, "ID number")] + [(x, 680 - 14 * k, 11, t) for k in range(8) for x, t in ((72, "Anna Berg"), (240, f"AB{sign * (18 + 7 * k)}1234{k}"))]
        paper(rows)
        check(f"long runs of {sign}", run("pii", "one.pdf").returncode == 0 and run("redact", "one.pdf", "--types", "name,id", "-o", "one.out.pdf", "--force").returncode in (0, 6))


def test_one_number_of_many():
    """A number goes only whole: its figures on both sides of the point stand in many others."""
    amounts = [f"{17 + 13 * i}.{37 * i % 100:02d}" for i in range(40)]
    amounts[7:11] = ["18.00", "257.00", "1,018.00", "18.005"]
    rows = [(x, 740 - 16 * i, 10, t) for i, a in enumerate(amounts) for x, t in ((72, str(i + 1)), (200, a), (330, a.split(".")[0]))]
    paper(rows, name="amounts.pdf")
    redact("one number", "amounts.pdf", "amounts.out.pdf", "--text", "18.00")
    left = run("text", "amounts.out.pdf").stdout.decode().split()
    before = run("text", "amounts.pdf").stdout.decode().split()
    before.remove("18.00")
    check("one number, all others stay", sorted(left) == sorted(before), set(before) ^ set(left))
    for given, gone, stays in (("0,49", ["0,49"], ["10,49", "0,4", "49", "0,495"]), ("11.1", ["11.1"], ["1.1", "1.11", "11", "1", "11.12"]), ("12,5", ["12,5"], ["1", "2", "5", "12", "112,5"]), ("555-0142", ["555-0142", "555 0142", "555.0142", "5550142"], ["Room 555", "Code 0142", "555-0199"]), ("4929 1234 5678 9010", ["4929-1234-5678-9010", "4929123456789010", "4929 1234 5678 9010"], ["1234", "9010"]), ("1,250.00", ["1,250.00", "1250.00"], ["11,250.00", "250.00"]), ("300,000", ["300,000"], ["30,000", "3,000", "1,300,000"]), ("7,12", ["7,12"], ["(1,3,7) 12", "7) 12"]), ("1545-0074", ["1545-0074"], ["15,450", "15450"]), ("1,500,000,000", ["1,500,000,000"], ["15,000,000", "500,000,000"]), ("5/31/2024", ["5/31/2024"], ["5/31/2026", "5/31/202"]),
                                ("0.33", ["0.33µF", "$0.33", "(0.33)", "0.33%", "-0.33"], ["10.33", "0.335", "0.33.1", "1,0.33"]), ("250.00", ["250.00"], ["1,250.00", "1'250.00"])):
        texts = [t for k in range(max(len(gone), len(stays))) for t in (stays[k:k + 1] + gone[k:k + 1])]
        paper([(72, 740 - 30 * i, 11, t + " here") for i, t in enumerate(texts)], name="amounts.pdf")
        redact(f"one number: {given}", "amounts.pdf", "amounts.out.pdf", "--text", given)
        left = [t.removesuffix(" here").strip() for t in run("text", "amounts.out.pdf").stdout.decode().splitlines() if t.strip()]
        # signs that only stand beside a number are no part of it
        left = [t for t in left if t.strip("µF$()%- ") and t != "here"]
        check(f"one number: {given}", left == stays, left)
    # an amount beside others, whose last figure is a string by itself, and one whose figures reach over each other
    for given, shown in (("7,723,293", "(7,723,29) Tj 41.6 0 Td (3) Tj 9 0 Td (102.6) Tj 40 0 Td (35,390,384) Tj"), ("2013", "[(2)(0)280(13)] TJ 60 0 Td (102.6) Tj 40 0 Td (35,390,384) Tj"), ("2013", "(2) Tj 6.1 0 Td (0) Tj 3.6 0 Td (1) Tj 5 0 Td (3) Tj 45 0 Td (102.6) Tj 40 0 Td (35,390,384) Tj")):
        page_doc(f"BT /H 11 Tf 72 700 Td {shown} ET").write("amounts.pdf")
        redact(f"one number in strings: {given}", "amounts.pdf", "amounts.out.pdf", "--text", given)
        left = run("text", "amounts.out.pdf").stdout.decode().split()
        check(f"one number in strings: {given}", left == ["102.6", "35,390,384"], left)
    # figures that reach over each other, across the page and down it: two strings of one number, with letters right behind; two cells; a number of one string that is
    # set tight and one with a string for each figure; and a font that names no true width for its figures
    wide = "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding/FirstChar 48/LastChar 57/Widths[" + "1000 " * 10 + "]>>"
    tight = "(Account ) Tj -2.2 Tc (2176634) Tj 0 Tc ( of the bank) Tj 200 0 Td (634) Tj"
    single = "(Account ) Tj 50 0 Td " + " 3.9 0 Td ".join(f"({c}) Tj" for c in "2176634") + " 180 0 Td (634) Tj"
    long = "/W 10 Tf -4.3 Tc (21) Tj 11.43 0 Td (7) Tj 5.71 0 Td (66) Tj 13.5 0 Td (3) Tj 5.71 0 Td (4) Tj 0 Tc /H 11 Tf 200 0 Td (634) Tj"
    cases = [("an amount over the end of a text", "(Sum 25) Tj 32.3 0 Td (0.00EUR due) Tj", "250.00", ("25", "0.00"), ("EUR due",)), ("a cell over the next one", "(5170) Tj 21.5 0 Td (3,660,854) Tj", "3,660,854", ("660",), ("5170",)),
             ("a cell under the next one", "(5170) Tj 21.5 0 Td (3,660,854) Tj", "5170", ("5170",), ("3,660,854",)), ("a part of an amount", "-2.2 Tc (1,234.56) Tj 0 Tc 100 0 Td (56) Tj", "56", (), ("1,234.56",)),
             ("an amount with the next number close behind", "(1,2) Tj 13.6 0 Td (50.00) Tj 29.2 0 Td (417.00) Tj", "1,250.00", ("1,2", "50.00"), ("417.00",)),
             ("an amount with another number close before", "(417.00) Tj 35.3 0 Td (1,2) Tj 13.6 0 Td (50.00) Tj", "1,250.00", ("1,2", "50.00"), ("417.00",)),
             ("a part of two strings", "(Sum 25) Tj 32.3 0 Td (0.00EUR due) Tj", "50.00", (), ("Sum25", "0.00EUR due"))]
    cases += [(f"a part of a tight number: {part}", tight, part, (), ("2176634",)) for part in ("634", "21", "21766", "76634", "766")]
    cases += [(f"a {how} number", body, "2176634", ("2176634", "217", "766"), ("634",)) for how, body in (("tight", tight), ("parted", single), ("wide", long))]
    for what, shown, given, gone, stays in cases:
        for turn in ("1 0 0 1 72 700", "0 -1 1 0 72 600"):
            page_doc(f"BT /H 11 Tf {turn} Tm {shown} ET", fonts="/W {wide}").add("wide", wide).write("amounts.pdf")
            redact(f"figures over each other: {what}", "amounts.pdf", "amounts.out.pdf", "--text", given)
            left = "".join(run("text", "amounts.out.pdf").stdout.decode().split(" "))
            check(f"figures over each other: {what}", not any(g in left for g in gone) and all(s.replace(" ", "") in left for s in stays), left)
    # two of a list with the same figures, each in its own way
    paper([(72, 740 - 30 * i, 11, t + " here") for i, t in enumerate(("1,250", "12,50", "125,0"))], name="amounts.pdf")
    redact("the same figures", "amounts.pdf", "amounts.out.pdf", "--text", "1,250", "--text", "12,50")
    left = run("text", "amounts.out.pdf").stdout.decode().split()
    check("the same figures", left == ["here", "here", "125,0", "here"], left)


def test_hidden_edge():
    """What of a JPEG 2000 picture lies outside the page goes, for which the picture is packed anew; where all of that is of one colour the picture stays as it is."""
    edges = {
        "plain": "AAAADGpQICANCocKAAAAFGZ0eXBqcDIgAAAAAGpwMiAAAAAtanAyaAAAABZpaGRyAAAAMAAAAEAAAQcHAAAAAAAPY29scgEAAAAAABEAAAGdanAyY/9P/1EAKQAAAAAAQAAAADAAAAAAAAAAAAAAAEAAAAAwAAAAAAAAAAAAAQcBAf9SAAwAAAABAAAEBAAB/1wABEBA/2QAJQABQ3JlYXRlZCBieSBPcGVuSlBFRyB2ZXJzaW9uIDIuNS40/5AACgAAAAABKwAB/5PPt0ZAFABcr/rx7Upj9XYdH/2zw/l2v98BNAAAAAABhIS7hlAAYSEvBJsAAMJCXgC0AAGEhLwBaAADCQl4AtAABhIS8AWgAAwkJeALQAAYSEvAFoAAMJCXgC0AAGEhLwBaAADCQl4AtAABhIS8AWgAAwkJeALQAAYSEvAFoAAMJCXgC0AAGEhL/oBKAAAAAMJCX/6lJAAAAAAAAMJCX/8sPgAAAAAAAADCQl/xzRAAAAAGEhLuvWABhIS8EmwAAwkJeALQAAYSEvAFoAAMJCXgC0AAGEhLwBaAADCQl4AtAABhIS8AWgAAwkJeALQAAYSEvAFoAAMJCXgC0AAGEhLwBaAADCQl4AtAABhIS8AWgAAwkJeALQAAYSEv/3//2Q==",
        "written": "AAAADGpQICANCocKAAAAFGZ0eXBqcDIgAAAAAGpwMiAAAAAtanAyaAAAABZpaGRyAAAAMAAAAEAAAQcHAAAAAAAPY29scgEAAAAAABEAAAGqanAyY/9P/1EAKQAAAAAAQAAAADAAAAAAAAAAAAAAAEAAAAAwAAAAAAAAAAAAAQcBAf9SAAwAAAABAAAEBAAB/1wABEBA/2QAJQABQ3JlYXRlZCBieSBPcGVuSlBFRyB2ZXJzaW9uIDIuNS40/5AACgAAAAABOAAB/5PPt0mAFABcr/rx7Upj9XYdH/2zw/l2v98BNAAAAAABhIS7hlAAYSEvBJsAAMJCXgC0AAGEhLwBaAADCQl4AtAABhIS8AWgAAwkJeALQAAYSEvAFoAAMJCXgC0AAGEhLwBaAADCQl4AtAABhIS8AWgAAwkJeALQAAYSEvAFoAAMJCXgC0AAGEhL/oBKAAAAAMJCX/6lJAAAAAAAAMJCX/8MiAAAAiyugRFiJAm1FdAm/yIEAAAAAAwkJf8OqwAAAAAwkJd16wAMJCXgk2AAGEhLwBaAADCQl4AtAABhIS8AWgAAwkJeALQAAYSEvAFoAAMJCXgC0AAGEhLwBaAADCQl4AtAABhIS8AWgAAwkJeALQAAYSEvAFoAAMJCXgC0AAGEhLwBaAADCQl//9k=",
    }
    for name, coded in edges.items():
        # eight of its 64 columns lie to the right of the page
        m = page_doc(f"q 480 0 0 360 192 300 cm /P Do Q BT /H 11 Tf 72 200 Td (Paid by {A[0]}) Tj ET", resources="/XObject<</P {p}>>")
        m.add("p", "<</Type/XObject/Subtype/Image/Width 64/Height 48/ColorSpace/DeviceGray/BitsPerComponent 8/Filter/JPXDecode>>", base64.b64decode(coded)).write("edge.pdf")
        redact(f"hidden edge: {name}", "edge.pdf", "edge.out.pdf", "--text", A[0])
        out = (WORK / "edge.out.pdf").read_bytes()
        check(f"hidden edge: {name}", (b"JPXDecode" in out) == (name == "plain") and base64.b64decode(coded)[-60:-4] not in (out if name == "written" else b""), len(out))


def test_names_of_a_line():
    """Of a line with several names each is told by itself when it is nowhere, by the list and by the finds; and other ways to write one name are not told."""
    page_doc("BT /H 11 Tf 72 700 Td (Signed by Zorina Quelbeth today) Tj 0 -20 Td (Vexmoor, Quillon A. came) Tj ET").write("one.pdf")
    for what, given, left in (("one is there", "Zorina Quelbeth; Ottokar Zzwim", [2]), ("the first is not", "Ottokar Zzwim; Zorina Quelbeth", [1]), ("one of three", "Zorina Quelbeth; Ottokar Zzwim; Anselm Orrvik", [2, 3]), ("both are there", "Zorina Quelbeth; Quillon Vexmoor", []),
                              ("a nickname", 'Quillon "Quill" Vexmoor', []), ("one name", "Zorina Quelbeth", [])):
        both_ways(f"names of a line, {what}", [given], ("Quelbeth",) if "Quelbeth" in given else ("Vexmoor",), words=b"another name of the same line" if left else b"")
        for way in (("--text-file", "one.txt"), ("--from", "one.json")):
            r = redact(f"names of a line, {what}", "one.pdf", "one.out.pdf", *way, "--json")
            got = [e for e in json.loads(r.stdout)["look"] if e["why"] == "missing"]
            check(f"names of a line, {what}: look", [(e["texts"], e["names"], e["count"]) for e in got] == ([([1], left, len(left))] if left else []), got)
    r = redact("names of a line, none is there", "one.pdf", "one.out.pdf", "--text", "Ottokar Zzwim; Anselm Orrvik", "--json")
    check("names of a line, none is there", ["names" in e for e in json.loads(r.stdout)["look"] if e["why"] == "missing"] == [False], r.stdout)


def test_one_picture_on_many_pages():
    """A picture that loses pixels on one page and keeps them on others: all of these are named, and it is an error, which makes the status 6."""
    m = Maker()
    m.add("root", "<</Type/Catalog/Pages {tree}>>").add("tree", "<</Type/Pages/Count 5/Kids[" + "".join(f"{{p{k}}}" for k in range(1, 6)) + "]>>")
    m.add("content", "<<>>", b"q 300 0 0 300 72 300 cm /P Do Q").add("other", "<<>>", b"72 300 9 9 re f").add("p", "<</Type/XObject/Subtype/Image/Width 30/Height 30/ColorSpace/DeviceGray/BitsPerComponent 8>>", bytes(range(200, 230)) * 30)
    for k in range(1, 6):
        m.add(f"p{k}", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{{'other' if k == 1 else 'content'}}}/Resources<</XObject<</P {{p}}>>>>>>")
    m.write("many.pdf")
    r = redact("one picture on many pages", "many.pdf", "many.out.pdf", "--area", "3:100,250,200,300", "--json", status=6)
    got = [(e["kind"], e["page"]) for e in json.loads(r.stdout)["look"] if e["why"] == "picture_kept"]
    check("one picture on many pages", got == [("error", 2), ("error", 4), ("error", 5)], r.stdout)


def test_seen_by_a_person_only():
    """Pictures in patterns and on layers that are off are counted by `inspect`; hardly any text and much that is drawn small is a note, on a page with text it is none."""
    picture = "<</Type/XObject/Subtype/Image/Width 30/Height 30/ColorSpace/DeviceGray/BitsPerComponent 8>>"
    for what, content, resources, catalog in (("a pattern", "/Pattern cs /T scn 72 300 200 200 re f", "/Pattern<</T {t}>>", ""), ("a layer that is off", "/OC /L BDC q 200 0 0 200 72 300 cm /P Do Q EMC", "/XObject<</P {p}>>/Properties<</L {l}>>", "/OCProperties<</OCGs[{l}]/D<</OFF[{l}]>>>>"),
                                             ("the page", "q 200 0 0 200 72 300 cm /P Do Q", "/XObject<</P {p}>>", "")):
        m = page_doc(content, resources=resources, catalog=catalog)
        m.add("p", picture, bytes(900)).add("l", "<</Type/OCG/Name(One)>>").add("t", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 200 200]/XStep 200/YStep 200/Resources<</XObject<</P {p}>>>>>>", b"q 200 0 0 200 0 0 cm /P Do Q").write("seen.pdf")
        page = json.loads(run("inspect", "seen.pdf", "--json").stdout)["pages"][0]
        check(f"inspect counts: {what}", (page["images"], page["images_not_counted"]) == ((1, 0) if what == "the page" else (0, 1)), page)
    dots = " ".join(f"{100 + 5 * (k % 40)} {600 - 9 * (k // 40)} 3 3 re f" for k in range(900) if k % 7)
    for what, text, told in (("alone", "", True), ("beside text", "BT /H 9 Tf 72 200 Td " + "".join(f"({RUNNING[k % 3]}) Tj 0 -12 Td " for k in range(6)) + "ET ", False)):
        page_doc(text + dots).write("dots.pdf")
        r = redact(f"small shapes {what}", "dots.pdf", "dots.out.pdf", "--text", A[0])
        listed = run("pii", "dots.pdf")
        check(f"small shapes {what}", (b"small shapes" in r.stderr, b"small shapes" in listed.stderr) == (told, told), (r.stderr, listed.stderr))


def test_samples_like_letters():
    """A picture whose first rows have the shade of a letter is no text: no word is read in it by chance, but a run of letters that says a removed text is found."""
    rnd = random.Random(3)
    noise = bytes(rnd.choice(b"\x05\x80\xc0 abk") for _ in range(120_000))
    for name, samples, status in (("by chance", b"7" * 4000 + noise + b" kkab " + noise, 0), ("a text", b"7" * 4000 + b"\x80" * 1000 + b"signed by Quillon Vexmoor on that day" + b"\x80" * 963, 4)):
        width = 1000
        samples = samples[:len(samples) // width * width]
        m = page_doc(f"q 200 0 0 200 72 300 cm /P Do Q BT /H 11 Tf 72 200 Td (Paid by {A[0]}) Tj ET", resources="/XObject<</P {p}>>")
        m.add("p", f"<</Type/XObject/Subtype/Image/Width {width}/Height {len(samples) // width}/ColorSpace/DeviceGray/BitsPerComponent 8>>", samples).write("shade.pdf")
        given = ("--text", "kkab") if status == 0 else ("--text", "Quillon Vexmoor")
        redact(f"samples like letters: {name}", "shade.pdf", "shade.out.pdf", *given, status=status)


def test_text_as_samples():
    """A picture whose samples are written as the text of a page is refused like one, however its strings are written."""
    octal = "".join(f"\\{ord(c):03o}" for c in "Quillon Vexmoor")
    ways = ["(Quillon Vexmoor) Tj", "(Quillon\\040Vexmoor) Tj", f"({octal}) Tj", "[(Quil)-10(lon Ve)5(xmoor)]TJ", "[(Quillon)-250(Vexmoor)]TJ", "<" + " ".join(f"{ord(c):02x}" for c in "Quillon Vexmoor") + "> Tj", "(Quillon) Tj 9 0 Td (Vexmoor) Tj", "(Quil\\\nlon Vexmoor) Tj", "(roomxeV nolliuQ) Tj", "/Quillon#20Vexmoor gs"]
    for way in ways:
        for head in (b"BT /F 11 Tf 72 700 Td\n", b"7" * 4000 + b"\x80" * 500):
            samples = (head + way.encode() + b"\nET\n" + (b"0 0 m 9 9 l S\n" * 2000 if head[:1] == b"B" else b"\x80" * 30000))[:20000]
            m = page_doc("q 200 0 0 100 72 400 cm /P Do Q BT /H 11 Tf 72 700 Td (Paid by Quillon Vexmoor) Tj ET", resources="/XObject<</P {p}>>")
            m.add("p", "<</Type/XObject/Subtype/Image/Width 200/Height 100/ColorSpace/DeviceGray/BitsPerComponent 8>>", samples).write("said.pdf")
            r = run("redact", "said.pdf", "-o", "said.out.pdf", "--force", "--text", "Quillon Vexmoor")
            check(f"text as samples: {way}", r.returncode == 4, (head[:9], r.returncode, r.stderr))


def test_everyday_figures():
    """An amount in another writing is one with a currency, with cents or in a place of its own; beside another word it is told. A number behind a label has no thousands."""
    for given in ("1,250.00", "$1,250.00"):
        for line in ("1,250 people came", "It has 1,250 square feet", "Page 1,250", "No. 1,250", "See lines 1,250-1,251 there"):
            paper([(72, 700, 11, line)])
            both_ways(f"everyday figures: {given}, {line}", [given], (), (line,), 6)
        for line, left in (("Paid $1,250 there", "Paid"), ("Paid 1,250 USD there", "Paid"), ("The total: 1,250, and more", "total"), ("Paid 1,250.- there", "Paid")):
            paper([(72, 700, 11, line)])
            both_ways(f"everyday figures: {given}, {line}", [given], ("1,250",), (left,))
        paper([(72, 700, 11, "Rent"), (240, 700, 11, "1,250"), (400, 700, 11, "3,480"), (72, 660, 11, "1,250")])
        both_ways(f"everyday figures: {given} in a cell", [given], ("1,250",), ("Rent", "3,480"))
    # the end of a string is no sign of thousands
    for given, parts, gone in (("$1,250.00", ("$1,2", "5", "0"), "1,2"), ("$84,000.00", ("$84,0", "00"), "84,"), ("$250,000.00", ("250,0", "0", "0 USD"), "250,"), ("0044172209", ("441", "72209"), "441")):
        at = 120.0
        text = "BT /H 11 Tf 72 700 Td (It is ) Tj ET "
        for part in parts:
            text += f"BT /H 11 Tf {at:g} 700 Td ({part}) Tj ET "
            at += helvetica(part.replace("$", "0"), 11)
        page_doc(text).write("one.pdf")
        redact(f"everyday figures: pieces of {given}", "one.pdf", "one.out.pdf", "--text", given)
        check(f"everyday figures: pieces of {given}, text", gone not in run("text", "one.out.pdf").stdout.decode(), run("text", "one.out.pdf").stdout)
    for given, goes, stays in (("MRN 44-17-22", "441722", "$441,722"), ("MRN 44-17-22", "44 17 22", "441,722"), ("Acct. 73905518", "7390 5518", "73,905,518"), ("Case No. 24-cv-01234", "24-cv-01234", "24-cv-012345"), ("Case No. 24-cv-01234", "2024-cv-1234", "24-cr-01234"), ("24-cv-01234", "24-cv-1234", "24-cv-12340"), ("Claim #AB-123456", "AB-123456", "AB-123457"), ("P\u00f3liza n.\u00ba VX-0044172", "VX-0044172", "VX-0044173"), ("Expediente 1234/2019-B", "1234/2019-B", "1235/2019-B"), ("Invoice INV-20417", "INV-20417", "INV-20418")):
        paper([(72, 700, 11, f"It says {goes} there"), (72, 660, 11, f"It says {stays} here")])
        redact(f"everyday figures: {given}, {goes}", "one.pdf", "one.out.pdf", "--text", given)
        left = " ".join(run("text", "one.out.pdf").stdout.decode().split())
        check(f"everyday figures: {given}, {goes}, text", f"says {goes} there" not in left and f"says {stays} here" in left, left)
    # a number with letters keeps them
    for given, goes, stays in (("VX-0044172", "VX-0044172", "44172"), ("AB-0441722", "AB 0441722", "44172"), ("MRN-441722", "441722", "441723")):
        paper([(72, 700, 11, f"It says {goes} there"), (72, 660, 11, f"It says {stays} here")])
        redact(f"everyday figures: letters of {given}", "one.pdf", "one.out.pdf", "--text", given)
        left = " ".join(run("text", "one.out.pdf").stdout.decode().split())
        check(f"everyday figures: letters of {given}, text", left == f"It says there It says {stays} here", left)
    paper([(72, 700, 11, "What we do here is known at www.we.do too")])
    both_ways("everyday figures: a short link", ["www.we.do"], ("www",), ("What we do here",))


def test_known_until_now():
    """Days behind a number and in a range, days whose pieces have a clip each, and names of initials or two particles beside a number."""
    for given, line, left, status in (("01/13/1961", "Section 4 January 13th, 1961", "Section 4", 0), ("01/13/1961", "Room 4 January 13th 1961", "Room 4", 0), ("12/16/2020", "from 1 October - 16 December 2020 with us", "from 1 October - with us", 0), ("10/01/2020", "from 1 October - 16 December 2020 with us", "from 1 October - 16 December 2020 with us", 6)):
        paper([(72, 700, 11, line)])
        redact(f"known until now: {given}, {line}", "one.pdf", "one.out.pdf", "--text", given, status=status)
        text = " ".join(run("text", "one.out.pdf").stdout.decode().split())
        check(f"known until now: {given}, {line}, text", text == left, text)
    for given in ("Di van Harbor 71386688", "71386688 Di van Harbor", "Di de la Harbor 71386688"):
        name = re.sub(r" ?\d+ ?", "", given)
        paper([(72, 700, 11, f"It was signed by {name} in Boston.")])
        both_ways(f"known until now: {given}", [given], ("Harbor",), ("signed by", "in Boston"))
    for given in ("D. R. Harbor 69686130", "D.R. Harbor 69686130"):
        for line, status in (("Seen by D. R. Harbor there", 0), ("Seen by Mr. Harbor there", 6)):
            paper([(72, 700, 11, line)])
            both_ways(f"known until now: {given}, {line}", [given], ("Harbor",) if not status else (), ("Seen by", "there"), status)
    # a line with a number beside a name finds all that the name alone finds
    for given in ("D. R. Harbor", "Di van Harbor", "Q. R. Vexmoor", "Jos\u00e9 de la Cruz M"):
        first, last = given.split()[0], " ".join(w for w in given.split()[1:] if len(w.strip(".")) > 1)
        lines = [f"{first} {last}", f"{last}, {first}", f"{last.upper()}, {first.upper()}", given]
        paper([(72, 700 - 20 * k, 11, f"Seen by {t} there") for k, t in enumerate(lines)])
        for form in ("{n}", "{n} 69686130", "69686130 {n}", "{n}, 69686130", "{n}\t69686130", "{n}   69686130", "{n} - 69686130", "{n} 03/14/1961", "{n}, DOB 03/14/1961", "{n} (910) 555-0134"):
            (WORK / "one.txt").write_text(form.format(n=given) + "\n")
            r = redact(f"known until now: {form.format(n=given)!r}", "one.pdf", "one.out.pdf", "--text-file", "one.txt")
            left = run("text", "one.out.pdf").stdout.decode()
            check(f"known until now: {form.format(n=given)!r}, text", last.split()[-1].lower() not in left.lower(), (left, r.stderr[-300:]))
    pieces = [("Seen on ", 72), ("1", 116.03), ("4.05.1985", 122.15), (" at the desk", 171.08)]
    page_doc("".join(f"q {x} 672 {helvetica(t, 11):.3f} 14 re W* n BT /H 11 Tf {x} 676 Td ({t}) Tj ET Q " for t, x in pieces)).write("one.pdf")
    redact("known until now: a clip for each piece", "one.pdf", "one.out.pdf", "--text", "1985-05-14", status=6)


def test_one_text_for_the_net():
    """An address of mail is one text: its words near each other in another address say nothing. What is set off as a name is one, also a trade in the plural."""
    mail = "p.schaefer@alisa-stiftung.de"
    for line, stays in (("See www.alisa-stiftung.com for more", "www.alisa-stiftung.com"), ("The Alisa Stiftung GmbH in Bonn", "Alisa Stiftung"), (f"Mail {mail} or see www.alisa-stiftung.de", "www.alisa-stiftung.de"), ("Mail info@alisa-stiftung.de", "info@alisa-stiftung.de")):
        paper([(72, 700, 11, line)])
        both_ways(f"one text for the net: {line}", [mail], (mail,), (stays,))
    for line in ("Signed: Sailors", "Name: Sailors", "Sailors (tenant)", "SAILORS V. BOSTON", "Mr. Sailors came"):
        paper([(72, 700, 11, line), (72, 660, 11, "All the sailors went home, and other sailors came.")])
        redact(f"set off as a name: {line}", "one.pdf", "one.out.pdf", "--text", "Al Sailors", status=6)
    for given in ('Grace "Pete" Hope 44172209', '44172209 Grace "Pete" Hope', "Grace (Pete) Hope 44172209"):
        paper([(72, 700, 11, "Grace Hope came"), (72, 660, 11, "Pete Hope came")])
        both_ways(f"what she is called: {given}", [given], ("Grace", "Pete", "Hope"), ("came",))
    paper([(72, 700, 11, "Ms. Hill came")])
    r = redact("two on a line", "one.pdf", "one.out.pdf", "--text", "Karen Vexmoor; Mary Hill", "--json", status=6)
    got = [e["words"] for e in json.loads(r.stdout)["look"] if e["why"] == "alone"]
    check("two on a line: whose surname it is", got == [[{"text": 1, "from": 20, "to": 24}]], got)


def test_two_people_with_a_comma():
    """Two first names that everybody knows, each with a surname behind it, are two people; two surnames and two first names are one."""
    for given in ("Karen Vexmoor, Mary Hill", "Karen B. Vexmoor, Mary Hill", "Karen Vexmoor, Mary Hill, Peter Talmoor"):
        for line, name in (("Seen by Mary Hill there", "Hill"), ("Seen by Hill, Mary there", "Hill"), ("Seen by Karen Vexmoor there", "Vexmoor")):
            paper([(72, 700, 11, line)])
            both_ways(f"two people with a comma: {given}, {line}", [given], (name,), ("Seen by", "there"))
        for line in ("Seen by Ms. Hill there", "Seen by M. Hill there", "Seen by Mr. Vexmoor there"):
            paper([(72, 700, 11, line)])
            both_ways(f"two people with a comma: {given}, {line}", [given], (), (line,), 6)
    # nobody knows these first names: the surnames alone are told
    for line in ("Seen by Ms. Talmoor there", "Seen by Mr. Vexmoor there"):
        paper([(72, 700, 11, line)])
        both_ways(f"two people with a comma: not sure, {line}", ["Quillon Vexmoor, Brisa Talmoor"], (), (line,), 6)
    # one person, and what stands beside a name
    for given, line, status in (("Prado Ruiz, Ana Mar\u00eda", "Seen by Mar\u00eda there", 0), ("Garc\u00eda L\u00f3pez, Jos\u00e9 Luis", "Seen by Luis there", 0), ("Karen Vexmoor, New York", "Seen in York there", 0), ("Karen Vexmoor, Quay Street", "Seen in the Street there", 0)):
        paper([(72, 700, 11, line)])
        redact(f"two people with a comma: {given} is one, {line}", "one.pdf", "one.out.pdf", "--text", given, status=status)
        check(f"two people with a comma: {given} is one, {line}, text", " ".join(run("text", "one.out.pdf").stdout.decode().split()) == line)
    paper([(72, 700, 11, "Seen by Ana Mar\u00eda Prado Ruiz there")])
    both_ways("two people with a comma: one of them", ["Prado Ruiz, Ana Mar\u00eda"], ("Ruiz", "Ana"), ("Seen by", "there"))


def test_table_of_writings():
    """The table of the reference that says what goes, what is told and what stays is true, cell by cell."""
    text = (pathlib.Path(ROOT) / "docs/reference.md").read_text()
    rows = [[re.findall(r"`([^`]+)`", c) for c in row.strip("|").split("|")] for row in text[text.index("| a line of the list | goes |"):].split("\n\n")[0].splitlines()[2:]]
    check("table of writings", len(rows) >= 14 and all(len(r) == 4 and len(r[0]) == 1 and r[1] for r in rows), rows)
    for (given,), goes, told, stays in rows:
        for kind, examples in (("goes", goes), ("told", told), ("stays", stays)):
            for t in examples:
                paper([(72, 720, 11, "The lease ends soon."), (72, 690, 11, f"Paid by {t} then")])
                r = redact(f"table: {given}, {t}, {kind}", "one.pdf", "one.out.pdf", "--text", given, status=6 if kind == "told" else 0)
                left = " ".join(run("text", "one.out.pdf").stdout.decode().split())
                check(f"table: {given}, {t}, {kind}, text", (t in left) == (kind != "goes") and "Paid by" in left and "then" in left, (left, r.stderr[-300:]))


def test_places_to_look_at():
    """What a person has to look at is there as data: page, part of the file, line of the list and box, with a reason that the reference names."""
    m = page_doc("BT /H 12 Tf 72 700 Td (Paid by Jane Roe today.) Tj 0 -60 Td (Then Roe came back.) Tj 0 -60 Td (Mark Hill and Jane Q. Roe) Tj ET", catalog="/Outlines {marks}")
    m.add("marks", "<</Type/Outlines/First {one}/Last {one}/Count 1>>").add("one", "<</Title(The Roe case)/Parent {marks}/Dest[{page}/Fit]>>")
    m.write("look.pdf")
    r = redact("look", "look.pdf", "look.out.pdf", "--text", "Nobody Here", "--text", "Jane Roe", "--json", status=6)
    got = json.loads(r.stdout)
    look = got["look"]
    alone = [e for e in look if e["why"] == "alone"]
    check("look: a surname on the page", [(e["page"], e["in"], e["texts"], e["count"], e["kind"], e["code"]) for e in alone if e["page"]] == [(1, "page", [2], 1, "error", "unsupported_feature")], look)
    boxes = [b for e in alone for b in e.get("boxes", [])]
    word = next(w for w in json.loads(run("words", "look.pdf", "--json").stdout)["pages"][0]["words"] if w["text"] == "Roe" and w["top"] > 130)
    check("look: its box", len(boxes) == 1 and all(abs(a - b) < 1.5 for a, b in zip(boxes[0], (word["x0"], word["top"], word["x1"], word["bottom"]))), (boxes, word))
    check("look: a bookmark", [(e["page"], e["in"], e["texts"]) for e in alone if e["page"] is None] == [(None, "bookmark", [2])], look)
    check("look: a line that is nowhere", [e["texts"] for e in look if e["why"] == "missing"] == [[1]], look)
    check("look: errors first", [e["kind"] for e in look] == sorted(e["kind"] for e in look), look)
    said = "\n".join(got["notes"])
    check("look: its sentences are those of the notes", all(e["text"] in said for e in look), look)
    check("look: no value", not any(v in json.dumps(look) for v in ("Roe", "Jane", "Nobody")), look)
    check("look: which word", [(e.get("places"), e["words"]) for e in alone] == [(None, [{"text": 2, "from": 5, "to": 8}]), ([1], [{"text": 2, "from": 5, "to": 8}])], look)
    # an entry for each line and each kind of place, with the words that stand there and the number of the bookmark, note or field
    given = ["Quelbeth, Zorina", "Tarn Osk, 219-09-9999", "P\u00e9rez, \u00c5sa", "Vexmoor, Ann"]
    note = "<</Type/Annot/Subtype/Text/Rect[9 9 20 20]/Contents(%s)>>"
    m = page_doc("BT /H 12 Tf 72 700 Td (Nothing of them is here.) Tj ET", catalog="/Outlines {marks}/AcroForm<</Fields[{f1} {f2}]/DR<</Font<</H {helv}>>>>/DA(/H 9 Tf)>>", more="/Annots[{f1} {n1} {n2} {f2}]")
    m.add("marks", "<</Type/Outlines/First {one}/Last {two}/Count 3>>").add("one", "<</Title(The first part)/Parent {marks}/Dest[{page}/Fit]/Next {two}/First {below}/Last {below}/Count 1>>").add("below", "<</Title(Statement of Quelbeth)/Parent {one}/Dest[{page}/Fit]>>").add("two", "<</Title(Quelbeth and 5219 09 9999)/Parent {marks}/Dest[{page}/Fit]>>")
    m.add("n1", note % "One word").add("n2", note % "for Mr. P\\351rez").add("f1", "<</Type/Annot/Subtype/Widget/FT/Tx/T(a)/V(none)/Rect[9 99 90 115]>>").add("f2", "<</Type/Annot/Subtype/Widget/FT/Tx/T(b)/V(Vexmoor)/Rect[9 129 90 145]>>")
    m.write("look.pdf")
    (WORK / "look.txt").write_text("\n".join(["", "  " + given[0] + " "] + given[1:]) + "\n")
    r = redact("look: each line and place", "look.pdf", "look.out.pdf", "--text-file", "look.txt", "--json", status=6)
    got = {(e["why"], e["in"], e["texts"][0]): ([given[w["text"] - 1][w["from"]:w["to"]] for w in e["words"]], e["places"], e["count"]) for e in json.loads(r.stdout)["look"] if e["why"] in ("alone", "form") and e["page"] is None}
    check("look: each line and place, all", got == {("alone", "bookmark", 1): (["Quelbeth"], [2, 3], 2), ("form", "bookmark", 2): (["219-09-9999"], [3], 1), ("alone", "note", 3): (["P\u00e9rez"], [2], 1), ("alone", "field", 4): (["Vexmoor"], [2], 1)}, (got, r.stdout))
    check("look: each line and place, no text of the file", not any(v in r.stdout.decode() for v in ("Quelbeth", "rez", "Statement", "5219")), r.stdout)
    # every reason of the program is one that the reference names
    root = pathlib.Path(ROOT)
    code = (root / "src/redact_run.blood").read_text()
    ways = {"other"} | set(re.findall(r'look_(?:at|on|beside|boxes|covers|areas)\("(\w+)"', code)) | set(re.findall(r'"(\w+)"', re.search(r"DOUBT_NAMES[^\n]*", (root / "src/pii_listed.blood").read_text())[0]))
    text = (root / "docs/reference.md").read_text()
    table = text[text.index("| `why` | What a person"):].split("\n\n")[0]
    named = {w for row in table.splitlines()[2:] for w in re.findall(r"`(\w+)`", row.split("|")[1])}
    check("look: reasons as in the reference", ways == named, ways ^ named)
    # nothing to look at
    paper([(72, 700, 12, "Paid by Jane Roe today.")], name="look.pdf")
    r = redact("look: nothing", "look.pdf", "look.out.pdf", "--text", "Jane Roe", "--json")
    check("look: nothing", json.loads(r.stdout)["look"] == [], r.stdout)


def test_limits():
    """A limit of the search is said, with the status 6; and forty thousand names of fonts take no longer than other fields. Of a pattern that is not read whole nothing is written."""
    for what, inside in (("numbers", "0 " * 2_000_001 + "n BT /H 6 Tf 0 20 Td (Jane Roe) Tj ET"), ("a list", "BT /H 6 Tf 0 20 Td [" + "0 " * 2_000_001 + "(Jane Roe)] TJ ET")):
        m = page_doc("/Pattern cs /pt scn 0 0 300 300 re f BT /H 12 Tf 50 700 Td (Jane Roe) Tj ET", resources="/Pattern<</pt {pat}>>")
        m.add("pat", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 300 300]/XStep 300/YStep 300/Resources<</Font<</H {helv}>>>>>>", inside.encode())
        m.write("limit.pdf")
        r = redact(f"limits: {what} in a pattern", "limit.pdf", "limit.out.pdf", "--text", "Jane Roe", status=4)
        check(f"limits: {what} in a pattern, said", b"limit_exceeded" in r.stderr, r.stderr)
    # the samples of a picture may be more than is read of anything else: they are no text that nobody has seen
    m = page_doc("q 200 0 0 200 300 300 cm /P Do Q BT /H 12 Tf 50 700 Td (Jane Roe) Tj ET", resources="/XObject<</P {pic}>>")
    m.add("pic", "<</Type/XObject/Subtype/Image/Width 8300/Height 8300/BitsPerComponent 8/ColorSpace/DeviceGray>>", bytes(8300 * 8300))
    m.write("limit.pdf")
    redact("limits: a picture of 69 MB", "limit.pdf", "limit.out.pdf", "--text", "Jane Roe")
    hunt("limits: a picture of 69 MB", "limit.out.pdf", ["Jane Roe"])
    count = 340
    m = page_doc("BT /H 12 Tf 60 740 Td (A form) Tj ET", catalog="/AcroForm<</Fields[" + "".join(f"{{f{k}}}" for k in range(2 * count)) + "]>>")
    for k in range(2 * count):
        m.add(f"f{k}", f"<</FT/Tx/T(a{k})/V({('Roe', 'Jane')[k % 2]})>>")
    m.write("limit.pdf")
    r = redact("limits: pairs of fields", "limit.pdf", "limit.out.pdf", "--text", "Jane Roe", status=6)
    check("limits: pairs of fields, said", b"than are compared" in r.stderr, r.stderr)

    def fonts(many):
        """The seconds for a form with so many fields and names of fonts."""
        m = page_doc("BT /H 12 Tf 60 740 Td (Patient Jane Roe) Tj ET", catalog="/AcroForm<</Fields[" + "".join(f"{{f{k}}}" for k in range(many)) + "]/DR<</Font<<" + "".join(f"/A{k} {{helv}}" for k in range(many)) + ">>>>>>")
        for k in range(many):
            m.add(f"f{k}", f"<</FT/Tx/T(a{k})/DA(/A{k} 1 Tf)>>")
        m.write("limit.pdf")
        began = spent()
        redact("limits: names of fonts", "limit.pdf", "limit.out.pdf", "--text", "Jane Roe")
        return spent() - began
    # by their square a fourth of them would take a sixteenth of the time; a busy computer makes a run slow, so the least of three counts then
    took = fonts(20_000)
    if took >= 5:
        took = min(took, fonts(20_000), fonts(20_000))
    check("limits: names of fonts, time", took < 5 or took < 8 * min(fonts(5_000) for _ in range(3)), took)


def test_same_name():
    """When two names are the same name: what goes, what is told, and what is somebody else. Each by a list and by finds."""
    both, sisters = ["Harold Vexmoor", "Ann Vexmoor"], ["Lucía Vexal Quiñones", "Ana Vexal Quiñones"]
    jose, maria, fran = ["José María Torrevexa de la Fuente"], ["María Ángeles Ruvexa Ortiz"], ["Francisco Javier Ibarvexa Goñi"]
    for given, lines in (
        # two people who share a surname
        (both, ["Harold and Ann Vexmoor signed"]), (both, ["VEXMOOR, HAROLD AND ANN"]), (both, ["VEXMOOR HAROLD & ANN"]), (both, ["Harold/Ann Vexmoor"]), (both, ["Harold J. & Ann M. Vexmoor"]), (both, ["Mr. Harold and Mrs. Ann Vexmoor"]), (both, ["paid by Harold", "and Ann Vexmoor"]),
        (sisters, ["Lucía y Ana Vexal Quiñones firman"]), (sisters, ["VEXAL QUIÑONES, LUCÍA Y ANA"]),
        # two surnames, the first of them before a particle, with letters
        (jose, ["TORREVEXA DE LA FUENTE, JOSE MARIA"]), (jose, ["Torrevexa de la Fuente, J. M."]), (jose, ["don José María Torrevexa"]), (jose, ["J.M.ª Torrevexa"]), (sisters[:1], ["VEXAL QUIÑONES, L."]), (["João Vexoeira da Silva"], ["VEXOEIRA DA SILVA, J."]),
        # short forms
        (maria, ["Apellidos: Ruvexa Ortiz Nombre: Mª Ángeles"]), (maria, ["D.ª M.ª Ángeles Ruvexa Ortiz"]), (maria, ["Mª de los Ángeles Ruvexa Ortiz"]), (maria, ["Ruvexa Ortiz, Mª de los Ángeles"]), (fran, ["Fco. Javier Ibarvexa"]), (fran, ["Fco. J. Ibarvexa Goñi"]), (["Mª Ángeles Ruvexa"], ["María Ángeles Ruvexa"]),
        # without the letters that a machine does not know
        (["Jürgen Vexmühle"], ["Juergen Vexmuehle", "JUERGEN A VEXMUEHLE"]), (["Jürgen Vexmühle"], ["J. Vexmuehle", "Herr Vexmuehle"]), (["Juergen Vexmuehle"], ["Jürgen Vexmühle"]),
        # a double name, and a title
        (both[:1], ["Harold Vexmoor-Lee", "Harold Vexmoor/Lee", "Vexmoor-Lee, Harold"]), (both[:1], ["Dear Mr. Vexmoor,", "Dr Vexmoor"]), (sisters[:1], ["Sra. Vexal"]),
        (["ES91 2100 0418 4502 0005 1332"], ["CCC 2100 0418 45 0200051332"]),
    ):
        whole = "; ".join(given)
        paper([(72, 740, 11, f"Seen: {whole}.")] + [(72, 700 - 14 * k, 11, t) for k, t in enumerate(lines)])
        stems = [w for g in given for w in re.findall(r"\w{3,}", g) if w not in ("los",)] + ["Lee", "LEE", "Mª", "Fco", "VEX", "uehle", "UEHLE", "0200051332"]
        both_ways(f"same name: {lines}", given, stems, ("Seen",))
    alone, near, ending, part = b"the surname of a name to remove still stands", b"in two words near each other", b"with another ending", b"with one part of it alone"
    for given, line, words in (
        (both[:1], "then Vexmoor said so", alone), (both[:1], "the Vexmoors came", alone), (["Gustav Vexnai"], "Vexnai K. came", None), (["Tadeusz Quilczyk"], "Rozmowa z Tadeuszem Quilczykiem", ending), (["Zofia Wexowska"], "Szanowna Pani Zofio Wexowska", ending),
        (["司徒飞岚"], "看见司徒来了", part), (["佐久間飛良"], "被告佐久間は来た", b"with one of its parts"), (["황보빅나"], "피고 황보는 왔다", b"with one of its parts"), (["王飞岚"], "王先生来了", b"a title only"),
    ):
        paper([(72, 740, 11, f"1 {given[0]} 2"), (72, 700, 11, line)])
        both_ways(f"same name, told: {line}", given, (f"1 {given[0]}",), (), 6 if words else 0, words or b"")
    paper([(72, 740 - 40 * k, 11, t) for k, t in enumerate(("Surname: Vexmoor", "Date of birth: 03/14/1961", "Address: 12 Larkspur Lane", "Sex: M", "Country: none", "Forename(s): Harold"))])
    both_ways("same name, told: rows between labels", both[:1], (), ("Vexmoor", "Harold"), 6, near)
    paper([(72, 740, 11, "Seen: Harold Vexmoor."), (72, 700, 11, "Mr. Vexmoor&Talmoor Ltd")])
    both_ways("same name: a firm of two", both[:1], ("Vexmoor",), ("Talmoor Ltd",))
    # what is joined to a name and is none of it stays, also where no word behind it says so
    for line, stay in (("Mr. Vexmoor&Talmoor came", "&Talmoor came"), ("Harold Vexmoor+Talmoor came", "+Talmoor came"), ("Harold Vexmoor-Term Residents", "-Term Residents")):
        paper([(72, 740, 11, "Seen: Harold Vexmoor."), (72, 700, 11, line)])
        both_ways(f"same name, joined: {line}", both[:1], ("Vexmoor",), (stay,))
    # somebody else, and words of the language
    for given, line in ((both[:1], "Ann Vexmoor came"), (both[:1], "We saw Brisa Vexmoor there"), (both[:1], "Vexmoor, Ann came"), (both[:1], "Vexmoor, Brisa came"), (both[:1], "It was Vexcorp Vexmoor there"), (both[:1], "They saw B. Vexmoor"), (["Will Grant"], "the clinic does grant this, and a grant is paid"), (["Jan Smith"], "Jane Smith came"), (both[1:], "Harold and Ann Talmoor")):
        paper([(72, 740, 11, f"1 {given[0]} 2"), (72, 700, 11, line)])
        both_ways(f"same name, others: {line}", given, (f"1 {given[0]}",), (line,))


def test_cases_of_letters():
    """A list in capitals, small letters or both, with a comma or without, and the paper in each of them; and a text that is the same word twice."""
    for given in ("Quillon Vexmoor", "QUILLON VEXMOOR", "quillon vexmoor", "Vexmoor, Quillon", "VEXMOOR, QUILLON"):
        for shown in ("Quillon Vexmoor", "QUILLON VEXMOOR", "quillon vexmoor"):
            paper([(72, 700, 11, f"it was said by {shown}, as nobody knew"), (72, 686, 11, "and that was all")])
            both_ways(f"cases of letters: {given}, {shown}", [given], (shown,), ("as nobody knew",))
    for given in ("San Francisco", "De Luca", "Santa Clara"):
        paper([(72, 700, 11, f"at the Hilton {given} Union Square, 78 Layoff"), (72, 686, 11, "and that was all")])
        both_ways(f"cases of letters: {given}", [given], (given.split()[-1],), ("Hilton", "Union Square"))
        paper([(72, 700, 11, f"at the Hilton {given} Union Square {given} 78")])
        both_ways(f"cases of letters: {given} twice", [given], (given.split()[-1],), ("Hilton", "Union Square"))
    for given in ("Al Vexmoor", "Ben Vexmoor", "Van Vexmoor"):
        first = given.split()[0]
        paper([(72, 700 - 14 * k, 11, t) for k, t in enumerate((f"then {given} came", f"Vexmoor, {first}", f"{first} Q. Vexmoor", "and that was all"))])
        both_ways(f"cases of letters: {given}", [given], ("Vexmoor", first), ("then", "came"))
    for twice in ("test test", "Quillon Quillon"):
        paper([(72, 700, 11, f"Hello, {twice}. Then he went")])
        both_ways(f"cases of letters: {twice}", [twice], (twice,), ("Then he went",))
    # behind a wide gap in a line of running text, over its end, and in centred lines
    paper([(56, 700, 10, "that the officials filed in their"), (260, 700, 10, "offices and nobody came. Quillon"), (56, 687, 10, "Vexmoor sat down, and the clerk went on to read the letter"), (56, 674, 10, "and so on until the noon of that day came")])
    both_ways("cases of letters: behind a wide gap", ["Quillon Vexmoor"], ("Quillon", "Vexmoor"), ("sat down",))
    paper([(180, 700, 11, "In the matter of the estate of Quillon"), (230, 686, 11, "Vexmoor, deceased"), (72, 600, 11, "and that was all")])
    both_ways("cases of letters: centred", ["Quillon Vexmoor"], ("Quillon", "Vexmoor"), ("deceased",))


def test_columns_under_a_figure():
    """Two columns that stand close, with the words of a figure over both of them a few lines above: a name goes on in the next line of its own column."""
    words = [(56, 712 - 11 * k, 9, t) for k, t in enumerate(("Figure 2. The error of the median for all that was asked of the clerks of the harbour in that year, by the month in", "which they were asked and by the size of the papers, as far as those were kept and could be read by anybody at", "all; the lines are those of the two offices, and what was lost is not shown here but in the table that follows it"))]
    left = [(56, 670 - 12 * k, 10, t) for k, t in enumerate(("and a paper was read to all who sat there so", "that nobody could say later what had been said", "of it by the clerk of the harbour on that same", "day, as far as it is known to those who were at"))]
    right = [(280, 670 - 12 * k, 10, t) for k, t in enumerate(("then, but for the word of the clerk called Quillon", "Vexmoor and of all the others who had been sent", "to see it, nothing was ever heard again from the", "people who had asked for the paper to be read"))]
    paper(words + left + right)
    both_ways("columns under a figure", ["Quillon Vexmoor"], ("Quillon", "Vexmoor"), ("Figure 2", "had been sent"))


def test_forms_side_by_side():
    """Forms of two people beside each other: the parts of one go, and those of two others stay and are told."""
    row = lambda y, *cells: [(56 + 244 * k, y, 10, t) for k, t in enumerate(cells)]
    paper(row(700, "Last name: Vexmoor", "Last name: Talmoor") + row(685, "First name: Quillon", "First name: Brisa"))
    both_ways("side by side: one of them", ["Quillon Vexmoor"], ("Vexmoor", "Quillon"), ("Talmoor", "Brisa"))
    paper(row(700, "Last name: Talmoor", "Last name: Vexmoor") + row(685, "First name: Quillon", "First name: Brisa"))
    both_ways("side by side: none of them", ["Quillon Vexmoor"], (), ("Talmoor", "Brisa", "Quillon", "Vexmoor"), 6, b"in two words near each other")


def test_forms_of_a_name():
    """How a name can stand in a paper beside the way it was given."""
    whole = "Seen: Quillon Vexmoor"
    for given, line, goes in (
        ("Quillon Vexmoor", "P<USAVEXMOOR<<QUILLON<ANSELM<<<<<<<<<<<<<<<<", True), ("Quillon Vexmoor", "PMUTOVEXMOOR<<QUILLON<<<<<<<<<<<<<<<<<<<<<<<", True), ("Quillon Vexmoor", "VEXMOOR<<QUILLON<ANSELM<<<<<<<", True),
        ("Quillon Vexmoor", "see quillon.a.vexmoor@example.org", True), ("Quillon Vexmoor", "see q.vexmoor@example.org", True), ("Quillon Vexmoor", "in chart-vexmoor-quillon.pdf", True), ("Quillon Vexmoor", "in Vexmoor_Q_chart.pdf", True), ("Quillon Vexmoor", "in VexmoorQuillon_scan.pdf", True),
        ("Quillon Vexmoor", "see quinn.vexmoor@example.org", False), ("Quillon Vexmoor", "Vexmoor's file, by Quillon Vexmoor's clerk", None), ("Quillon Vexmoor", "Акты Quillоn Vехmооr", True),
    ):
        paper([(72, 700, 11, whole), (72, 600, 11, line)])
        (WORK / "one.txt").write_text(given + "\n")
        r = redact(f"forms: {line}", "one.pdf", "one.out.pdf", "--text", given, status=6 if goes is None else 0)
        left = run("text", "one.out.pdf").stdout.decode()
        if goes is not None:
            check(f"forms: {line}, text", ("exmoor" not in left.lower() and "quillon" not in left.lower()) == goes, (left, r.stderr))
        check(f"forms: {line}, the whole name", "Quillon Vexmoor" not in left, left)
    # what a person has to judge: it stays, and that is said with the page and the number
    ending, near, title = b"with another ending or a small word stuck to it", b"in two words near each other", b"with one of its parts and a title only"
    for given, line, words in (
        ("Małgorzata Wexlińska", "Akta Małgorzaty Wexlińskiej leżą tutaj", ending), ("Krzysztof Vexmorski", "Rozmowa z Krzysztofem Vexmorskim", ending), ("Jana Vexnerová", "Spis Jany Vexnerové leží zde", ending), ("Анна Вексмурова", "Дело Анны Вексмуровой", ending), ("Иван Петрович Вексмуров", "Дело Вексмурова И.П.", ending),
        ("Γιώργος Βεξόπουλος", "του Γιώργου Βεξόπουλου", ending), ("Vexnai Gábor", "Vexnai Gábornak", ending), ("Matti Vexinen", "Matti Vexisen asiakirja", ending),
        ("山田 飛楠", "姓：山田　名：飛楠", near), ("山田 飛楠", "山田さんは来ました。", title), ("欧阳飞克", "欧阳先生来了。", title), ("김빅스", "성: 김  이름: 빅스", near), ("김빅스", "빅스 씨", title),
        ("Quillon Vexmoor", "Vexmoor and then Quillon", near),
    ):
        paper([(72, 700, 11, f"1 {given} 2"), (72, 600, 11, line)])
        both_ways(f"forms: {line}", [given], (f"1 {given}",), (), 6, words)
        left = run("text", "one.out.pdf").stdout.decode()
        check(f"forms: {line}, it stays", re.sub(r"\s", "", line)[-4:] in re.sub(r"\s", "", left), left)
    # from the right: drawn from the left as programs write them, letter by letter
    for given, line, words in (("شرة وكسمور", "ملف لشرة وكسمور", ending), ("שרה פקסמור", "מכתב לשרה פקסמור", ending)):
        paper([(72, 700, 11, given[::-1]), (72, 600, 11, line[::-1])])
        both_ways(f"forms: {line}", [given], (), (), 6, words)
    # neighbours are other people
    for given, line in (("Jan Smith", "Jane Smith came"), ("Paul Simon", "Paula Simon came"), ("山田 飛楠", "山川さんは来ました。"), ("Martin Vexmoor", "Martina Vexmoor came")):
        paper([(72, 700, 11, f"1 {given} 2"), (72, 600, 11, line)])
        both_ways(f"forms: {line}", [given], (), (line.split()[0],))


def test_words_beside():
    """A word of a name that stays beside another word of it that goes is told; one in the next sentence, or with a surname of its own, is not."""
    for lines, status, near in ((["Name: Vexmoor", "then all the others came, and Quillon"], 6, False), (["Quillon Vexmoor came. Quillon sat down."], 0, False), (["Anna Vexmoor, then Quillon", "Quillon Vexmoor"], 6, True)):
        paper([(72, 700 - 40 * k, 11, t) for k, t in enumerate(lines)])
        r = redact(f"words beside: {lines[0]}", "one.pdf", "one.out.pdf", "--text", "Quillon Vexmoor", status=status)
        check(f"words beside: {lines[0]}, said", (b"in two words near each other on page 1" in r.stderr) == near, r.stderr)


def test_signs_of_fonts():
    """Signs that nobody can name and that have no letter beside them, in a font without letters, are a warning; beside a letter they can be one."""
    for what, name, text, status in (("bullets", "ABCDEF+Test", "\ue001   ", 0), ("a formula", "ABCDEF+CMEX10", "\x01x", 0), ("in a word", "ABCDEF+Test", "R\x01e", 6)):
        m = page_doc("", fonts="/S {sub}/T {other}")
        f, g = Subset(m, "sub", True), Subset(m, "other", True)
        dark = [c for c in text if ord(c) < 32]
        shown = "".join(f"/{'T' if c in dark else 'S'} 12 Tf {(g if c in dark else f).show(c)} Tj " for c in text)
        m.add("content", "<<>>", f"BT 72 700 Td {shown} /S 12 Tf 0 -40 Td {f.show('Dear Jane Roe there')} Tj ET".encode())
        if not dark:
            g.show("x")
        f.finish()
        g.finish()
        m.bodies["other"] = (m.bodies["other"][0].replace("ABCDEF+Test", name).replace("/ToUnicode {othermap}", "" if dark else "/ToUnicode {othermap}"), None)
        m.write("signs.pdf")
        r = redact(f"signs of fonts: {what}", "signs.pdf", "signs.out.pdf", "--text", A[0], status=status)
        check(f"signs of fonts: {what}, said", (b"error[" in r.stderr) == (status == 6), r.stderr)


def test_names_in_forms():
    """The halves of a name with their labels between them, beside or above; and in two fields of a form. Both go; what cannot be told gives status 6."""
    papers = {
        "side": [(72, 700, "Last name"), (192, 700, "Vexmoor"), (72, 682, "First name"), (192, 682, "Quillon"), (72, 664, "Middle initial"), (192, 664, "A")], "side, first name first": [(72, 700, "First name"), (192, 700, "Quillon"), (72, 682, "Last name"), (192, 682, "Vexmoor")],
        "row": [(72, 700, "Last name: Vexmoor"), (232, 700, "First name: Quillon"), (392, 700, "MI: A")], "above": [(72, 700, "Last name"), (232, 700, "First name"), (392, 700, "MI"), (72, 682, "Vexmoor"), (232, 682, "Quillon"), (392, 682, "A")],
        "above, first name first": [(72, 700, "First name"), (232, 700, "MI"), (292, 700, "Last name"), (72, 682, "Quillon"), (232, 682, "A"), (292, 682, "Vexmoor")], "roster": [(72, 700, "MRN"), (132, 700, "Last name"), (252, 700, "First name"), (72, 682, "0417"), (132, 682, "Vexmoor"), (252, 682, "Quillon"), (72, 664, "0418"), (132, 664, "Talmoor"), (252, 664, "Brisa")],
        "in a line": [(72, 700, "Last name: Vexmoor First name: Quillon")], "other words": [(72, 700, "Family name"), (72, 682, "Vexmoor"), (72, 664, "Given name"), (72, 646, "Quillon")], "Spanish": [(72, 700, "Apellidos: Vexmoor"), (72, 682, "Nombre: Quillon")],
    }
    for name, rows in papers.items():
        page_doc(lines_of([(72, 740, "Harbour Clinic, registration"), *rows, (72, 300, "Witness here")])).write("intake.pdf")
        for way in (("--text", "Quillon Vexmoor"), ("--text", "Vexmoor, Quillon A"), ("--text", "VEXMOOR, QUILLON")):
            r = redact(f"forms: {name}, {way[1]}", "intake.pdf", "intake.out.pdf", *way)
            left = run("text", "intake.out.pdf").stdout.decode()
            check(f"forms: {name}, {way[1]}, text", "Vexmoor" not in left and "Quillon" not in left and "Witness here" in left and ("ame" in left or "ombre" in left) and ("Talmoor" in left or name != "roster"), (left, r.stderr))
    page_doc(lines_of([(72, 700, "Vexmoor"), (200, 700, "0417"), (300, 700, "Quillon"), (72, 300, "Witness here")])).write("intake.pdf")
    r = redact("forms: no labels", "intake.pdf", "intake.out.pdf", "--text", "Quillon Vexmoor", status=6)
    # (names of the fields, their titles, words beside them, how far they are from each other; whether both go)
    fields = {"names": (("LastName", "FirstName"), None, ("", ""), 40, 1), "longer names": (("patient_last_name", "patient_first_name"), None, ("", ""), 240, 1), "titles": (("f1", "f2"), ("Last name", "First name"), ("", ""), 240, 1), "words beside them": (("f1", "f2"), None, ("Last name:", "First name:"), 240, 1),
              "two people": (("spouse_last", "patient_first"), None, ("", ""), 240, 0), "nothing said": (("f1", "f2"), None, ("", ""), 240, 0)}
    for name, (names, titles, beside, far, both) in fields.items():
        m = page_doc(lines_of([(72, 605, beside[0]), (72, 605 - far, beside[1]), (72, 200, "Witness here")]), more="/Annots[{a} {b}]", catalog="/AcroForm<</Fields[{a} {b}]/DR<</Font<</H {helv}>>>>>>")
        for k, n in enumerate("ab"):
            box_field(m, n, 140, 600 - far * k, 200, ("Vexmoor", "Quillon")[k], more=f"/T({names[k]})" + (f"/TU({titles[k]})" if titles else ""))
        m.write("fields.pdf")
        r = redact(f"fields: {name}", "fields.pdf", "fields.out.pdf", "--text", "VEXMOOR, QUILLON A", status=0 if both else 6)
        if both:
            hunt(f"fields: {name}", "fields.out.pdf", ("Vexmoor", "Quillon"))
        else:
            check(f"fields: {name}, text", "Vexmoor" in run("text", "fields.out.pdf").stdout.decode(), r.stderr)


def test_names_in_addresses():
    """A name within an address, a link or the name of a file goes, but it is not the name itself that was found; and mail lines are names."""
    for text, rest in (("Mail quillon.vexmoor@example.org today", "today"), ("See https://example.org/people/quillon-vexmoor now", "now"), ("File Quillon_Vexmoor_2024.pdf was sent", "was sent"), ("In Vexmoor-Quillon.docx", "In")):
        for given in ("Quillon Vexmoor", "Vexmoor, Quillon A"):
            page_doc(lines_of([(72, 700, text)])).write("mail.pdf")
            r = redact(f"addresses: {text}, {given}", "mail.pdf", "mail.out.pdf", "--text", given)
            left = run("text", "mail.out.pdf").stdout.decode()
            check(f"addresses: {text}, {given}, text", "exmoor" not in left and rest in left and b"in addresses, links or names of files only" in r.stderr and b"found nowhere" not in r.stderr, (left, r.stderr))
    page_doc(lines_of([(72, 700, "Quillon Vexmoor wrote from quillon.vexmoor@example.org")])).write("mail.pdf")
    r = redact("addresses: and by itself", "mail.pdf", "mail.out.pdf", "--text", "Quillon Vexmoor")
    check("addresses: and by itself, text", b"only" not in r.stderr and "exmoor" not in run("text", "mail.out.pdf").stdout.decode(), r.stderr)
    page_doc(lines_of([(72, 700, "Quillon the Vexmoor"), (72, 640, "Nothing else")])).write("mail.pdf")
    redact("addresses: with a word between", "mail.pdf", "mail.out.pdf", "--text", "Quillon Vexmoor", status=6)
    page_doc(lines_of([(72, 700, "Nobody is here")])).write("mail.pdf")
    r = redact("addresses: not there at all", "mail.pdf", "mail.out.pdf", "--text", "Quillon Vexmoor")
    check("addresses: not there at all, said", b"found nowhere" in r.stderr, r.stderr)


def test_lines_of_lists():
    """Lines that say more than a name: labels, brackets, dates, numbers, what somebody is, two people, tags and braces."""
    page_doc(lines_of([(72, 700, "Seen today: Quillon Vexmoor, with Brisa Talmoor."), (72, 660, "No. 00482917 and more")])).write("lines.pdf")
    for line in ("Quillon Vexmoor (patient)", "Quillon Vexmoor: 00482917", "Quillon Vexmoor DOB 03/14/1961", "Quillon Vexmoor | 00482917 | F", "Quillon Vexmoor - plaintiff", "Name: Quillon Vexmoor", "Patient: Vexmoor, Quillon", "Patient Name: Vexmoor, Quillon A", "- Quillon Vexmoor", "* Vexmoor, Quillon", "Quillon Vexmoor, born 1961",
                 "Quillon Vexmoor (DOB 03/14/1961)", "Last,MI,First\nVexmoor,A,Quillon", "Last Name|First Name|MI\nVexmoor|Quillon|A", "<li>Quillon Vexmoor</li>", '{"name": "Quillon Vexmoor", "id": 7}', '{"last": "Vexmoor", "first": "Quillon"}'):
        (WORK / "lines.txt").write_text(line + "\n")
        r = redact(f"lines of lists: {line}", "lines.pdf", "lines.out.pdf", "--text-file", "lines.txt")
        left = run("text", "lines.out.pdf").stdout.decode()
        check(f"lines of lists: {line}, text", "Vexmoor" not in left and "Quillon" not in left and "Brisa Talmoor" in left and "and more" in left and ("00482917" in left) == ("0048" not in line), (left, r.stderr))
    (WORK / "lines.txt").write_text("Quillon Vexmoor and Brisa Talmoor\n")
    redact("lines of lists: two people", "lines.pdf", "lines.out.pdf", "--text-file", "lines.txt")
    left = run("text", "lines.out.pdf").stdout.decode()
    check("lines of lists: two people, text", not any(w in left for w in ("Vexmoor", "Quillon", "Brisa", "Talmoor")), left)
    # a text that is no name is not taken apart
    page_doc(lines_of([(72, 700, "Main Street is long. Main Street: 120400 is a number."), (72, 660, "12 and 12.5 and 12A and 12,000 and $12. The 12, 13 and 14, on 12/13. No 12")])).write("lines.pdf")
    redact("lines of lists: a street", "lines.pdf", "lines.out.pdf", "--text", "Main Street: 120400")
    check("lines of lists: a street, text", "Main Street is long" in run("text", "lines.out.pdf").stdout.decode())
    redact("lines of lists: a short number", "lines.pdf", "lines.out.pdf", "--text", "12")
    left = run("text", "lines.out.pdf").stdout.decode()
    check("lines of lists: a short number, text", left.count("12") == 3 and "12.5" in left and " A and 12,000" in left and "120400" in left and ", 13 and 14" in left, left)
    # a short first name is not the beginning of another one
    page_doc(lines_of([(72, 700, "Vexmoor, Quillon was here. Quil Vexmoor too, and Vexmoor, Quil.")])).write("lines.pdf")
    redact("lines of lists: a short first name", "lines.pdf", "lines.out.pdf", "--text", "Quil Vexmoor")
    left = run("text", "lines.out.pdf").stdout.decode()
    check("lines of lists: a short first name, text", "Vexmoor, Quillon was here" in left and "Quil " not in left and left.count("Vexmoor") == 1, left)


def test_long_lists():
    """Ten thousand names on a small file take a second or two, not minutes."""
    names = "\n".join(f"{chr(65 + i % 26)}{chr(97 + i // 26 % 26)}{chr(97 + i // 676 % 26)}moor, {chr(65 + i * 7 % 26)}{chr(97 + i // 5 % 26)}llon {chr(65 + i % 23)}" for i in range(9_990))
    (WORK / "long.txt").write_text(names + "\nVexmoor, Quillon A\n")
    page_doc(lines_of([(72, 700, "Seen today: Quillon Vexmoor, with Brisa Talmoor.")])).write("long.pdf")
    began = spent()
    r = redact("long lists", "long.pdf", "long.out.pdf", "--text-file", "long.txt")
    took = spent() - began
    check("long lists", took < 20 and "Vexmoor" not in run("text", "long.out.pdf").stdout.decode(), (took, r.stderr[:300]))


def test_long_lists_of_all_kinds():
    """Ten thousand lines take seconds and well under 2 GB: no line is a text for each way to write it. Of names with an address behind them, the longest, half as many."""
    word = lambda i, k=3: "".join("bdfgklmnprstvz"[(i // 7 ** j * (j + 3) + j) % 14] + "aeiou"[(i // 5 ** j + j) % 5] for j in range(k)).capitalize()  # noqa: E731
    kinds = {
        "addresses": (lambda i: f"{5000 + i} North {word(i)} Street, Suite {i % 900 + 100}, Boston, MA 02139", "5777 N. {} St., Ste. 877, Boston, MA 02139"),
        "names with an address": (lambda i: f"{word(i)} {word(i * 13 + 5)}, {100 + i} {word(i * 3)} Avenue, Apt. {i % 90}", None),
        "cases": (lambda i: f"Case No. 24-cv-{10000 + i:05}", "2024-cv-10777"), "numbers": (lambda i: f"{44170000 + i}", "4417 0777"), "mails": (lambda i: f"{word(i)}.{word(i * 7)}@example.org".lower(), None), "telephones": (lambda i: f"+44 20 {7000 + i // 10000} {i:04}", "020 7000 0777")}
    for kind, (line, shown) in kinds.items():
        lines = [line(i) for i in range(5_000 if kind == "names with an address" else 10_000)]
        text = shown.format(word(777)) if shown else lines[777]
        (WORK / "many.txt").write_text("\n".join(lines) + "\n")
        page_doc(lines_of([(72, 700, f"Seen: {text} here"), (72, 660, "Nothing else is on this page.")])).write("many.pdf")
        began = spent()
        with subprocess.Popen([*map(str, (BIN, "redact", "many.pdf", "--text-file", "many.txt", "-o", "many.out.pdf", "--force"))], cwd=WORK, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as p:
            said = p.stderr.read()
            if hasattr(os, "wait4"):
                _, status, used = os.wait4(p.pid, 0)
                p.returncode = os.waitstatus_to_exitcode(status)
                most = used.ru_maxrss / (1 << 20 if sys.platform == "darwin" else 1 << 10)
            else:
                p.wait()
                most = 0
        took = spent() - began
        # a busy computer takes longer for the same work: then a tenth of the list, at the same moment, says how much 30 seconds are there.
        # The whole takes some 42 times as long as the tenth
        tenth = 0.0
        if 30 <= took < 120:
            (WORK / "tenth.txt").write_text("\n".join(lines[: len(lines) // 10]) + "\n")
            runs = []
            for _ in range(3):
                began = spent()
                run("redact", "many.pdf", "--text-file", "tenth.txt", "-o", "tenth.out.pdf", "--force")
                runs.append(spent() - began)
            tenth = sorted(runs)[1]
        check(f"long lists: {kind}", p.returncode in (0, 6) and (took < 30 or took < 60 * tenth) and most < 1500, (p.returncode, took, tenth, most, said[-300:]))
        check(f"long lists: {kind}, text", text not in run("text", "many.out.pdf").stdout.decode(), text)
    (WORK / "one.txt").write_text("Jane Roe\n\n--\n44172209\n")
    r = run("redact", "many.pdf", "--text-file", "one.txt", "-o", "many.out.pdf", "--force")
    check("a line without letters is named", r.returncode == 2 and b"number 2 in the order given" in r.stderr, r)


def test_rows_of_names():
    """Two rows of a table begin with one first name: that of the second row is no part of the name in the first."""
    rows = [("Zimmerman, Ingrid", "106"), (f"{A[0]}", "96"), (f"{A[0].split()[0]} Theodore Wojcik", "97"), ("1,204.55", "")]
    page_doc("".join(f"BT /H 12 Tf {x} {700 - 22 * i} Td ({t}) Tj ET " for i, row in enumerate(rows) for x, t in zip((42, 176), row))).write("rows.pdf")
    # and the ages below each other are no part of a number
    text = "".join(f"BT /H 12 Tf {x} {700 - 22 * i} Td ({t}) Tj ET " for i, row in enumerate((("Al", "94"), ("Bo", "106"), ("Cy", "96"), ("5458-0941-0696-4025", "33"))) for x, t in zip((42, 276), row))
    page_doc(text).write("ages.pdf")
    redact("ages", "ages.pdf", "ages.out.pdf", "--text", "5458-0941-0696-4025")
    ages = run("text", "ages.out.pdf").stdout.decode()
    # when the row between them goes, the end of one row and the beginning of another are no name with the surname first
    first, last = A[0].split()
    page_doc("".join(f"BT /H 12 Tf {x} {700 - 18 * i} Td ({t}) Tj ET " for i, row in enumerate((("Closed", last), (first, last), (first, "Unknown"), ("Closed", last))) for x, t in zip((72, 104), row))).write("ends.pdf")
    redact("ends of rows", "ends.pdf", "ends.out.pdf", "--text", A[0], status=6)
    check("ends of rows", "Unknown" in run("text", "ends.out.pdf").stdout.decode() and A[0] not in run("text", "ends.out.pdf").stdout.decode())
    # a line that ends with a piece, and the next one goes on like the text by chance
    page_doc(f"BT /H 12 Tf 72 700 Td (536-22-81) Tj ET BT /H 12 Tf 72 680 Td (47 beds) Tj ET BT /H 12 Tf 72 500 Td (536-22-8147) Tj ET").write("goes.pdf")
    redact("goes on by chance", "goes.pdf", "goes.out.pdf", "--text", "536-22-8147")
    check("goes on by chance", "536" not in run("text", "goes.out.pdf").stdout.decode(), run("text", "goes.out.pdf").stdout)
    check("ages", all(a in ages for a in ("94", "106", "96", "33")) and "5458" not in ages, ages)
    for given in (A[0], ", ".join(reversed(A[0].split()))):
        redact("rows of names", "rows.pdf", "rows.out.pdf", "--text", given)
        left = run("text", "rows.out.pdf").stdout.decode()
        check(f"rows of names: {given}", f"{A[0].split()[0]} Theodore" in left and A[0] not in left, left)


def test_sets_of_layers():
    """Sets of layers that have themselves in them, by the list and by the rule, and one set in another two thousand deep."""
    for name, sets in (("in itself", ["/OCGs {s0}"]), ("in its list", ["/OCGs[{l}{s0}]"]), ("in its rule", ["/OCGs {l}/VE[/Not {s0}]"]), ("in turns", ["/OCGs[{s1}]", "/OCGs[{s0}{l}]"]), ("deep", [f"/OCGs {{s{i + 1}}}" for i in range(2000)] + ["/OCGs {l}"])):
        m = page_doc(f"/OC /L BDC BT /H 12 Tf 72 700 Td ({A[0]} came) Tj ET EMC", resources="/Properties<</L {s0}>>", catalog="/OCProperties<</OCGs[{l}]/D<<>>>>").add("l", "<</Type/OCG/Name(x)>>")
        for i, body in enumerate(sets):
            m.add(f"s{i}", f"<</Type/OCMD{body}>>")
        m.write("sets.pdf")
        redact(f"sets of layers: {name}", "sets.pdf", "sets.out.pdf", "--text", A[0])
        left = run("text", "sets.out.pdf").stdout.decode()
        check(f"sets of layers: {name}", A[0] not in left and "came" in left, left)


def test_listed_twice():
    """A note that a page lists twice is written once, and entries without a value are not written."""
    m = page_doc(f"BT /H 12 Tf 72 700 Td ({A[0]}) Tj ET q 72 500 99 99 re W n /S sh Q", more="/Annots[{n}{n}]", resources="/Shading<</S<</ShadingType 2/ColorSpace/DeviceGray/Coords[0 0 612 0]/AntiAlias null/Function<</FunctionType 2/Domain[0 1]/C0[0]/C1[.3]/N 1/Range null>>>>>>")
    m.add("n", "<</Type/Annot/Subtype/Text/Rect[500 500 520 520]/Contents(look)>>").write("twice.pdf")
    redact("listed twice", "twice.pdf", "twice.out.pdf", "--text", A[0])
    pdf = Pdf((WORK / "twice.out.pdf").read_bytes())
    check("listed twice", len(pdf.get(pdf.pages[0], "Annots")) == 1 and b"null" not in bytes_of("twice.out.pdf"), pdf.pages[0])


def test_headings():
    """The first line of a list that has others behind it can be a heading, and that is said; one that stands alone, or is given by itself, is a text."""
    page_doc(f"BT /H 12 Tf 72 700 Td (Client {A[0]} came) Tj ET").write("head.pdf")
    for name, listed, args, gone in (("alone", "client\n", (), True), ("by itself", None, ("--text", "client"), True), ("with a name", f"Client\n{A[0]}\n", (), False)):
        (WORK / "head.txt").write_text(listed or "")
        r = redact(f"headings: {name}", "head.pdf", "head.out.pdf", *(args or ("--text-file", "head.txt")))
        left = run("text", "head.out.pdf").stdout.decode()
        check(f"headings: {name}", ("Client" not in left) == gone and (b"heading of the list" in r.stderr) != gone, (left, r.stderr))
    # a list that a program wrote has none, and says so
    paper([(72, 700, 11, "The Client Name is on file 7."), (72, 670, 11, "Quillon Vexmoor came.")], name="heads.pdf")
    (WORK / "heads.txt").write_text("Client Name\nQuillon Vexmoor\n")
    for way in ((), ("--no-heading",)):
        r = redact("headings: said by an option", "heads.pdf", "heads.out.pdf", "--text-file", "heads.txt", *way)
        left = run("text", "heads.out.pdf").stdout.decode()
        listed = run("pii", "heads.pdf", "--text-file", "heads.txt", "--types", "iban", *way)
        check("headings: said by an option", "Vexmoor" not in left and all((v == bool(way)) for v in ("Client Name" not in left, b"heading of the list" not in r.stderr, b"heading of the list" not in listed.stderr)), (way, left, r.stderr, listed.stderr))
    check("headings: the option alone", run("redact", "heads.pdf", "--text", "Vexmoor", "--no-heading", "-o", "heads.out.pdf").returncode == 2 and run("pii", "heads.pdf", "--no-heading").returncode == 2)


def test_halves():
    """Texts that go on over a page or a column with footnotes, letterheads or a picture between their halves."""
    def book(*pages):
        m = page_doc("")
        m.add("tree", f"<</Type/Pages/Count {len(pages)}/Kids[{' '.join(f'{{q{i}}}' for i in range(len(pages)))}]/MediaBox[0 0 612 792]/Resources<</Font<</H {{helv}}>>>>>>")
        for i, lines in enumerate(pages):
            m.add(f"q{i}", f"<</Type/Page/Parent {{tree}}/Contents {{d{i}}}>>").add(f"d{i}", "<<>>", "".join(f"BT /H {z} Tf {x} {y} Td ({t}) Tj ET\n" for x, y, z, t in lines).encode())
        m.write("halves.pdf")
    (first, last), number, (two, three) = A[0].split(), A[1], B[0].split()
    left = lambda: " ".join(run("text", "halves.out.pdf").stdout.decode().split())
    text = [(72, 720 - 15 * i, 11, "the court then heard the parties and went on") for i in range(20)]
    foot = [(72, 200 - 12 * i, 8, f"{i + 1} A note at the foot of the page, longer than two lines.") for i in range(6)] + [(300, 60, 10, "17")]
    head = [(72, 770 - 11 * i, 9, f"Letterhead line {i}") for i in range(5)]
    for name, one, two, gone in (
        ("footnotes", f"and so it was said by {first}", f"{last} on the next day", (first, last)), ("a hyphen", f"and so it was said by {two} {three[:4]}-", f"{three[4:]} on the next day", (two, three[4:])),
        ("a number", f"with the number {number[:7]}", f"{number[7:]} on the card", (number[:6], number[7:])), ("the surname first", f"signed by {last},", f"{first} on the next day", (first, last)),
    ):
        book(text + [(72, 400, 11, one)] + foot, head + [(72, 690, 11, two)] + [(x, y - 60, z, t) for x, y, z, t in text])
        r = redact(f"halves: {name}", "halves.pdf", "halves.out.pdf", "--text", A[0], "--text", number, "--text", B[0])
        check(f"halves: {name}", not any(g in left() for g in gone) and "A note at the foot" in left() and "Letterhead line 4" in left(), (left(), r.stderr))
    # columns, and a box between two parts of one
    column = [(320, 720 - 15 * i, 11, "a second column of the page") for i in range(1, 12)]
    book([(72, 720 - 15 * i, 11, "a first column of it") for i in range(20)] + [(72, 400, 11, f"said by {first}"), (72, 300, 8, "1 A note."), (72, 290, 8, "2 Another."), (72, 280, 8, "3 A third.")] + [(320, 720, 11, f"{last} on that day")] + column)
    r = redact("halves: columns", "halves.pdf", "halves.out.pdf", "--text", A[0])
    check("halves: columns", first not in left() and last not in left() and "3 A third" in left(), (left(), r.stderr))
    book(text[:8] + [(72, 600, 11, f"and it was said by {first}"), (90, 560, 9, "Figure 3: a picture that stands here"), (90, 548, 9, "with more words under it"), (72, 500, 11, f"{last} on that very day")])
    r = redact("halves: a figure", "halves.pdf", "halves.out.pdf", "--text", A[0])
    check("halves: a figure", first not in left() and last not in left() and "Figure 3" in left(), (left(), r.stderr))
    # halves of a word that stand near each other in no order: they stay, and that is said before all else, with the page and the status; whole words so far
    # apart are none, and are said as single words
    book([(72, 700, 11, f"{three[4:]} on that day"), (300, 500, 11, f"then came {B[0].split()[0]} {three[:4]}-")])
    r = redact("halves: told", "halves.pdf", "halves.out.pdf", "--text", B[0], status=6)
    check("halves: told", r.stderr.startswith(b"pdfblood: error[unsupported_feature]: 1 removed text can still stand in two halves") and b"page 1" in r.stderr, r.stderr)
    book([(72, 700, 11, f"{last} on that day"), (300, 500, 11, f"then came {first}")])
    r = redact("halves: words apart", "halves.pdf", "halves.out.pdf", "--text", A[0], status=6)
    check("halves: words apart", b"the surname of a name to remove still stands alone in 1 place, on page 1" in r.stderr and b"1 single word of the removed texts still stands on page 1" in r.stderr, r.stderr)
    book(text + [(72, 400, 11, f"and so it was said by {first} Smith")] + foot, head + [(72, 690, 11, f"Anna {last} on the next day")])
    r = redact("halves: other names", "halves.pdf", "halves.out.pdf", "--text", A[0])
    check("halves: other names", first in left() and last in left() and b"halves" not in r.stderr, (left(), r.stderr))


def test_common_words():
    """Common words of a removed text that stand somewhere by chance: small letters at the end of a line, and a word that goes on behind two blanks of other lines."""
    lines = ["a lock of the kind that is made in one piece with the", "body of the nut.", "", "Boots are made with a spring, and with three slots for the", "threads that hold it", "", "Boots again"]
    page_doc("".join(f"BT /H 11 Tf 72 {700 - 14 * i} Td ({t}) Tj ET " for i, t in enumerate(lines))).write("common.pdf")
    # `Boots` at the head of a sentence can be somebody, and is told
    redact("common words", "common.pdf", "common.out.pdf", "--text", "The Boots", status=6)
    left = run("text", "common.out.pdf").stdout.decode()
    check("common words", left.count("the\n") == 2 and left.count("Boots") == 2, left)
    # letters that are written one by one, and strings that end within a word
    text = f"BT /H 11 Tf 72 700 Td (If you are married f) Tj ET "
    x = 72 + helvetica("If you are married f", 11)
    for part in ("iling s", "eparately and lived apart"):
        text += f"BT /H 11 Tf {x:.2f} 700 Td ({part}) Tj ET "
        x += helvetica(part, 11)
    page_doc(text + "BT /H 11 Tf 72 600 Td (Filing Status) Tj ET").write("common.pdf")
    redact("strings within words", "common.pdf", "common.out.pdf", "--text", "Filing Status")
    left = run("text", "common.out.pdf").stdout.decode()
    check("strings within words", "filing separately" in left and "Status" not in left, left)
    # the same on a page that is turned, where the text runs up
    turned = f"q 0 1 -1 0 700 0 cm BT /H 11 Tf 72 300 Td (A list of handgun permits since the per) Tj (mit check is done) Tj ET BT /H 11 Tf 72 200 Td (Handgun Permit) Tj ET Q"
    page_doc(turned, more="/Rotate 90").write("common.pdf")
    redact("turned page", "common.pdf", "common.out.pdf", "--text", "handgun permit")
    left = run("text", "common.out.pdf").stdout.decode()
    check("turned page", "handgun permits since" in left and "Handgun Permit" not in left, left)
    lines = ["Section 1103 says so.  The rest of it is on the next page.", "may, subject to the bankruptcy court's word, employ others.", "Section 330 says so.  Others do not.", "It is asked for in Bankruptcy Code 1103."]
    page_doc("".join(f"BT /H 11 Tf 72 {700 - 14 * i} Td ({t}) Tj ET " for i, t in enumerate(lines))).write("common.pdf")
    redact("a common beginning", "common.pdf", "common.out.pdf", "--text", "Bankruptcy Code")
    left = run("text", "common.out.pdf").stdout.decode()
    check("a common beginning", "bankruptcy court" in left and "Bankruptcy Code" not in left, left)


def test_halves_of_finds():
    """A name, a number and an address that were found on the first page and that go on over its end once more."""
    page = lambda lines: "".join(f"BT /H {size} Tf {x} {y} Td ({t}) Tj ET " for x, y, size, t in lines)
    for front, behind, halves in (("Name: Jane", "Roe, room 4", ("Jane", "Roe")), ("her SSN is 536-22-", "8147 as the file says", ("536-22", "8147")), ("write to jane.roe@", "example.com for it", ("jane.roe", "example.com"))):
        m = page_doc(page([(72, 740, 11, "Patient: Jane Roe, SSN 536-22-8147, jane.roe@example.com")] + [(72, 700 - 15 * i, 11, "and more words of the letter that name nobody") for i in range(30)] + [(72, 110, 11, front), (72, 60, 8, "1 See the report of the ward."), (300, 40, 8, "page 1 of 2")]))
        m.bodies["tree"] = ("<</Type/Pages/Count 2/Kids[{page}{next}]>>", None)
        m.add("next", "<</Type/Page/Parent {tree}/MediaBox[0 0 612 792]/Contents {more}/Resources<</Font<</H {helv}>>>>>>").add("more", "<<>>", page([(300, 770, 8, "Ward 7"), (72, 720, 11, behind), (72, 700, 11, "nothing else is on this page")]).encode())
        m.write("finds2.pdf")
        r = redact(f"halves of finds: {front}", "finds2.pdf", "finds2.out.pdf", "--profile", "all")
        left = run("text", "finds2.out.pdf").stdout.decode()
        check(f"halves of finds: {front}", not any(h in left for h in halves) and "Ward 7" in left, (left[-300:], r.stderr))


def test_pieces():
    """What cells, reports and stars leave of a name or a number; and words that only begin alike."""
    (one, two), number = B[0].split(), "536-22-8147"
    cells = lambda *t: "".join(f"BT /H 11 Tf {72 + 110 * i} 700 Td ({x}) Tj ET " for i, x in enumerate(t))
    middle, front, cap = f"{one[3:]} {two[:6]}", f"{one} {two[:6]}", f"{one} {two[:6]}".upper()
    report = lambda *lines: "".join(f"BT /H 11 Tf 72 {700 - 12 * i} Td ({x}) Tj ET " for i, x in enumerate(lines))
    width = len(front)
    for name, content, gone, stays in (
        ("cut on both sides", cells(middle, "male"), (middle, one[3:]), ("male",)), ("stars", cells("536-22-81**", "male"), ("536", "22-81"), ("male",)), ("crosses", cells("536-22-81##", "male"), ("536", "22-81"), ("male",)),
        ("dots", cells("536-22-81...", "male"), ("536", "22-81"), ("male",)), ("stars in front", cells("***-22-8147", "**6-22-8147"), ("6-22",), ()), ("capitals", cells(cap, "male"), (cap, cap[-2:]), ("male",)),
        ("too wide for its cell", f"BT /H 11 Tf 72 700 Td ({cap}) Tj ET BT /H 11 Tf {72 + helvetica(cap, 11) - 14:.0f} 700 Td (male) Tj ET", (cap, cap[-2:]), ("male",)),
        ("a report", report(f"{'Name':{width}}Sex   SSN", f"{front}male  536-22-81", f"{'Anna Smith':{width}}female536-22-99"), (front, two[:6], "536-22-81"), ("male", "Anna Smith", "Sex")),
        ("another name", report(f"{one} {two[:6]}orough was here", f"the {one[3:]} {two[:5]}ing"), (), (f"{one} {two[:6]}orough",)),
    ):
        page_doc(content).write("piece.pdf")
        r = redact(f"pieces: {name}", "piece.pdf", "piece.out.pdf", "--text", B[0], "--text", number)
        left = " ".join(run("text", "piece.out.pdf").stdout.decode().split())
        check(f"pieces: {name}", not any(g in left for g in gone) and all(s in left for s in stays), (left, r.stderr))
    page_doc(cells(f"Mr. {two[:7]}", "male")).write("piece.pdf")
    r = redact("pieces: told", "piece.pdf", "piece.out.pdf", "--text", B[0])
    check("pieces: told", b"cut off" in r.stderr and b"page 1" in r.stderr, r.stderr)


def test_other_ways_to_write():
    """Ideographs with old, new and simplified forms; names as passports spell them; short names inside rows of signs."""
    def page(text, given, *args, status=0):
        codes = sorted({c for c in text if c != "\n"})
        m = page_doc("".join(f"BT /X 12 Tf 72 {700 - 20 * i} Td <{''.join(f'{codes.index(c) + 1:04x}' for c in line)}> Tj ET " for i, line in enumerate(text.split("\n"))), fonts="/X {x}")
        m.add("x", "<</Type/Font/Subtype/Type0/BaseFont/Odd/Encoding/Identity-H/DescendantFonts[{d}]/ToUnicode {map}>>").add("d", "<</Type/Font/Subtype/CIDFontType0/BaseFont/Odd/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/DW 1000/FontDescriptor<</Type/FontDescriptor/FontName/Odd/Flags 4/FontBBox[0 0 1000 1000]/ItalicAngle 0/Ascent 800/Descent -200/CapHeight 700/StemV 80>>>>")
        m.add("map", "<<>>", to_unicode([(i + 1, c) for i, c in enumerate(codes)], 4)).write("ways.pdf")
        r = run("redact", "ways.pdf", "--text", given, "-o", "ways.out.pdf", "--force", *args)
        return " ".join(run("text", "ways.out.pdf").stdout.decode().split()), r.stderr
    for given, other in (("高橋一郎", "髙橋一郎"), ("斎藤花子", "齋藤花子"), ("渡辺桜", "渡邊櫻"), ("渡辺桜", "渡邉桜"), ("山崎国男", "山﨑國男"), ("张伟国", "張偉國"), ("吉田沢", "𠮷田澤")):
        for a, b in ((given, other), (other, given)):
            left, err = page(f"患者 {b} 来院", a)
            check(f"other ways: {a} {b}", b not in left and "患者" in left and "来院" in left, (left, err))
    left, err = page("MUELLER<<JOHANN<PETER<<<<<\nJohann Mueller went", "Johann Müller")
    check("other ways: a passport", "MUELLER" not in left and "Mueller" not in left and "went" in left, (left, err))
    for given, text in (("やまだ", "ヤマダ やまだ 来"), ("ヤマダ", "やまだ 来"), ("512487731", "512487731 ❺❶❷❹❽❼❼❸❶ 来"), ("512487731", "⑤①②④⑧⑦⑦③① 来")):
        left, err = page(text, given)
        check(f"other ways: {given} in {text}", left == "来", (left, err))
    left, err = page("5120487731 512O487731 x", "5120487731")
    check("other ways: a letter for a zero", "5120487731" not in left and b"another spelling" in err and b"page 1" in err, (left, err))
    left, err = page("李明 李明华 王李明", "李明")
    check("other ways: a short name", "李明" not in left and b"2 places of a name of one or two signs" in err, (left, err))


def test_joined():
    """Values that no string holds and that readers put together: names of fields, labels of pages, choices, notes, inks; and what stays beside the pages is told."""
    (first, last), number = A[0].split(), A[1]
    go = lambda name, m, *texts, status=0: (m.write("joined.pdf"), redact(f"joined: {name}", "joined.pdf", "joined.out.pdf", *[x for t in texts for x in ("--text", t)], status=status))[1]
    field = lambda m, name, more: m.add(name, f"<</FT/Tx/T{more}/V(x)/Type/Annot/Subtype/Widget/Rect[10 10 90 30]>>")
    for name, path in (("a name", (first, last)), ("levels", ("form1", first, last, "sign")), ("numbered", (f"{first}[0]", f"{last}[0]")), ("with words", (f"Patient {first}", f"{last} signature")), ("a number", tuple(number.split("-")))):
        for listed in (True, False):
            m = page_doc("BT /H 12 Tf 72 700 Td (Nobody here) Tj ET", more="/Annots[{p%d}]" % (len(path) - 1), catalog="/AcroForm<</Fields[%s]>>" % ("{p0}" if listed else ""))
            for i, part in enumerate(path):
                up = f"/Parent {{p{i - 1}}}" if i else ""
                if i + 1 < len(path):
                    m.add(f"p{i}", f"<</T({part}){up}/Kids[{{p{i + 1}}}]>>")
                else:
                    field(m, f"p{i}", f"({part}){up}")
            r = go(name, m, number if name == "a number" else A[0])
            data = bytes_of("joined.out.pdf")
            check(f"joined: {name} {listed}", not (first.lower().encode() in data and last.lower().encode() in data) and number[-4:].encode() not in data and b"nowhere" not in r.stderr, r.stderr)
            check(f"joined: {name} {listed}, the rest", ("form1" not in path or b"form1" in data) and b"nobody here" in data)
    for name, label in (("a label", f"/P({number[:-2]})/S/D/St {int(number[-2:])}"), ("a label in letters", f"/P({A[0][:-1]})/S/a/St {ord(A[0][-1]) - 96}")):
        go(name, page_doc("", catalog=f"/PageLabels<</Nums[0<<{label}>>]>>"), number if name == "a label" else A[0])
        check(f"joined: {name}", number[:-2].encode() not in bytes_of("joined.out.pdf") and A[0][:-1].lower().encode() not in bytes_of("joined.out.pdf"), bytes_of("joined.out.pdf")[-300:])
    m = page_doc("", more="/Annots[{f}]", catalog="/AcroForm<</Fields[{f}]>>").add("f", f"<</FT/Ch/T(choice)/Opt[[({first})({last})]]/Type/Annot/Subtype/Widget/Rect[10 10 90 30]>>")
    go("a choice", m, A[0])
    check("joined: a choice", last.lower().encode() not in bytes_of("joined.out.pdf"))
    m = page_doc("", more="/Annots[{n}]").add("n", f"<</Type/Annot/Subtype/Text/Rect[10 10 30 30]/T({first})/Contents({last} came)>>")
    go("a note", m, A[0])
    check("joined: a note", last.lower().encode() not in bytes_of("joined.out.pdf"))
    m = page_doc("/N cs 1 0 scn 0 0 9 9 re f", resources=f"/ColorSpace<</N[/DeviceN[/{first}/{last}]/DeviceCMYK<</FunctionType 4/Domain[0 1 0 1]/Range[0 1 0 1 0 1 0 1]/Length 0>>]>>")
    m = page_doc("", more="/Annots[{n}]").add("n", f"<</Type/Annot/Subtype/Text/Rect[10 10 30 30]/T({A[0]})/Contents(Ask {A[0]})/Subj({A[0]} went)>>")
    go("a note with whole names", m, A[0])
    check("joined: a note with whole names", first.lower().encode() not in bytes_of("joined.out.pdf") and last.lower().encode() not in bytes_of("joined.out.pdf"))
    # what stays in bookmarks and notes is told as on a page
    book = lambda *t: page_doc("", catalog="/Outlines {o}").add("o", f"<</First {{b0}}/Last {{b{len(t) - 1}}}/Count {len(t)}>>")
    def marks(*t):
        m = book(*t)
        for i, x in enumerate(t):
            m.add(f"b{i}", f"<</Title({x})/Parent {{o}}{f'/Next {{b{i + 1}}}' if i + 1 < len(t) else ''}{f'/Prev {{b{i - 1}}}' if i else ''}>>")
        return m
    r = go("told", marks(A[0], f"{first} M. {last}", f"The {first}s {last}"), A[0])
    check("joined: told", b"single word" in r.stderr and b"longer word" in r.stderr and b"bookmarks" in r.stderr, r.stderr)
    r = go("halves", marks(f"File of {first}", f"{last} and others"), A[0], status=6)
    check("joined: halves", b"two halves" in r.stderr and b"bookmarks" in r.stderr, r.stderr)


def scan_of(file):
    return next(samples_of(v) for _, v in objects(Pdf((WORK / file).read_bytes())) if hasattr(v, "data") and v.get("Width") == 612)


def test_cover_notes():
    """Annotations that hide: with a drawing or without one; one that is hidden itself, one in part clear; a note under a later one; and proposed redactions."""
    look = "<</Type/XObject/Subtype/Form/BBox[60 650 460 710]>>"
    for name, note, hides in (
        ("a square with its drawing", "/Subtype/Square/IC[0 0 0]/AP<</N {look}>>", 1), ("a square without", "/Subtype/Square/IC[1 1 1]", 1), ("a square without a ground", "/Subtype/Square/C[0 0 0]", 0), ("a hidden square", "/Subtype/Square/IC[0 0 0]/F 2", 0), ("a hidden square with its drawing", "/Subtype/Square/IC[0 0 0]/F 6/AP<</N {look}>>", 0),
        ("a clear square", "/Subtype/Square/IC[0 0 0]/CA .4", 0), ("a circle", "/Subtype/Circle/IC[0 0 0]", 1), ("a stroke", "/Subtype/Ink/C[0 0 0]/BS<</W 58>>/InkList[[60 680 200 681 460 680]]", 1), ("a black marker", "/Subtype/Highlight/C[0 0 0]/QuadPoints[60 710 460 710 60 650 460 650]", 1),
        ("a yellow marker", "/Subtype/Highlight/C[1 1 0]/QuadPoints[60 710 460 710 60 650 460 650]", 0), ("a proposed redaction", "/Subtype/Redact/QuadPoints[60 710 460 710 60 650 460 650]", 1),
    ):
        m = scan_page(SCAN + f"BT /H 14 Tf 72 672 Td (Patient {A[0]}) Tj ET", more="/Annots[{under}{over}{beside}]", extra=[("look", look, b"0 g 60 650 400 60 re f")])
        m.add("under", f"<</Type/Annot/Subtype/FreeText/Rect[80 655 300 668]/Contents({A[1]})/DA(/H 9 Tf 0 g)/AP<</N {{written}}>>>>").add("written", "<</Type/XObject/Subtype/Form/BBox[0 0 220 13]/Resources<</Font<</H {helv}>>>>>>", f"BT /H 9 Tf 2 3 Td ({A[1]}) Tj ET".encode())
        m.add("over", f"<</Type/Annot/Rect[60 650 460 710]{note}>>").add("beside", "<</Type/Annot/Subtype/Square/Rect[60 100 160 160]/Contents(stays)>>").write("notes.pdf")
        r = redact(f"cover notes: {name}", "notes.pdf", "notes.out.pdf", "--under-boxes")
        data, after = bytes_of("notes.out.pdf"), scan_of("notes.out.pdf")
        inside = sum(after[y * 612 + x] == NOISE[y * 612 + x] for y in range(108, 128) for x in range(230, 290)) / 1200
        check(f"cover notes: {name}", (b"jane" not in data) == bool(hides) and (A[1].encode() not in data) == bool(hides) and (inside < .05) == bool(hides) and b"stays" in data, (inside, b"jane" in data, A[1].encode() in data, r.stderr))
        r = redact(f"cover notes: {name}, said", "notes.pdf", "notes.out.pdf", "--text", "nowhere", status=6)
        check(f"cover notes: {name}, said", (b"--under-boxes" in r.stderr) == bool(hides), r.stderr)


def test_unseen_pixels():
    """A frame that is no rectangle, a part that a mask erases, and one that a range of colours leaves out."""
    scan_page("q 60 400 m 300 400 l 60 720 l h W n " + SCAN + "Q").write("slant.pdf")
    redact("unseen: slant", "slant.pdf", "slant.out.pdf", "--text", A[0], status=6)
    after = scan_of("slant.out.pdf")
    same = lambda x, y: after[y * 612 + x] == NOISE[y * 612 + x]
    check("unseen: slant, what is seen", all(same(x, y) for y in range(100, 390, 7) for x in range(62, 60 + int((y - 72) * .75) - 2, 3)))
    check("unseen: slant, what is not", sum(same(x, y) for y in range(80, 390, 5) for x in range(60 + int((y - 72) * .75) + 8, 300, 3)) < 60)
    soft = bytes(0 if 60 <= x < 460 and 82 <= y < 142 else 255 for y in range(792) for x in range(612))
    for name, more in (("a mask", "/SMask {alpha}"), ("a stencil", "/Mask {alpha}")):
        m = page_doc(SCAN, resources="/XObject<</Im {im}>>")
        m.add("im", f"<</Type/XObject/Subtype/Image/Width 612/Height 792/BitsPerComponent 8/ColorSpace/DeviceGray{more}>>", NOISE)
        bits = bytes(sum((soft[y * 612 + x + k] == 0) << (7 - k) for k in range(8) if x + k < 612) for y in range(792) for x in range(0, 612, 8))
        m.add("alpha", *(("<</Type/XObject/Subtype/Image/Width 612/Height 792/BitsPerComponent 8/ColorSpace/DeviceGray>>", soft) if "SMask" in more else ("<</Type/XObject/Subtype/Image/Width 612/Height 792/BitsPerComponent 1/ImageMask true>>", bits))).write("erased.pdf")
        redact(f"unseen: {name}", "erased.pdf", "erased.out.pdf", "--text", A[0], status=6)
        after = max((samples_of(v) for _, v in objects(Pdf((WORK / "erased.out.pdf").read_bytes())) if hasattr(v, "data") and v.get("Width") == 612 and v.get("BitsPerComponent") == 8), key=lambda d: sum(a == b for a, b in zip(d, NOISE)))
        check(f"unseen: {name}", sum(after[y * 612 + x] == NOISE[y * 612 + x] for y in range(84, 140) for x in range(62, 458)) < 400 and all(after[y * 612 + x] == NOISE[y * 612 + x] for y in range(200, 700, 9) for x in range(612)))
    two = bytes(255 if 60 <= x < 460 and 82 <= y < 142 and (x // 7 + y // 9) % 2 else 252 if 60 <= x < 460 and 82 <= y < 142 else min(v, 200) for y in range(792) for x, v in enumerate(NOISE[y * 612:y * 612 + 612]))
    page_doc(SCAN, resources="/XObject<</Im {im}>>").add("im", "<</Type/XObject/Subtype/Image/Width 612/Height 792/BitsPerComponent 8/ColorSpace/DeviceGray/Mask[250 255]>>", two).write("keyed.pdf")
    redact("unseen: a range", "keyed.pdf", "keyed.out.pdf", "--text", A[0], status=6)
    after = scan_of("keyed.out.pdf")
    check("unseen: a range", len({after[y * 612 + x] for y in range(84, 140) for x in range(62, 458)}) == 1)
    # a figure with a foot on a large picture: what is seen beside its stem stays
    scan_page(SCAN + "0 g 100 100 m 112 100 l 112 104 l 108 104 l 108 160 l 104 160 l 104 104 l 100 104 l h f").write("foot.pdf")
    redact("unseen: a foot", "foot.pdf", "foot.out.pdf", "--under-boxes")
    after = scan_of("foot.out.pdf")
    check("unseen: a foot", all(after[y * 612 + x] == NOISE[y * 612 + x] for y in range(634, 686) for x in (*range(90, 103), *range(109, 122))))
    # a shadow: a group is painted through a mask, and chooses none inside of it
    m = page_doc("q /Shade gs /Fm Do Q", resources="/XObject<</Fm {fm}>>/ExtGState<</Shade<</SMask<</S/Luminosity/G {g}>>>>>>")
    m.add("fm", "<</Type/XObject/Subtype/Form/BBox[100 100 200 200]/Group<</S/Transparency>>/Resources<</ExtGState<</Plain<</SMask/None>>>>>>>>", b"/Plain gs 0 g 100 100 100 100 re f")
    m.add("g", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Group<</S/Transparency/CS/DeviceGray>>/Resources<</XObject<</Im {im}>>>>>>", b"q 100 0 0 100 100 100 cm /Im Do Q").add("im", "<</Type/XObject/Subtype/Image/Width 64/Height 64/BitsPerComponent 8/ColorSpace/DeviceGray>>", bytes(i % 251 for i in range(4096))).write("shade.pdf")
    redact("unseen: the mask of a group", "shade.pdf", "shade.out.pdf", "--text", A[0])
    left = [samples_of(v) for _, v in objects(Pdf((WORK / "shade.out.pdf").read_bytes())) if hasattr(v, "data") and v.get("Width") == 64]
    check("unseen: the mask of a group", left == [bytes(i % 251 for i in range(4096))], [x[:80] for x in left])
    # a mask that is a JPEG loses whole blocks: none of which something is seen, though the picture itself goes by pixels
    mask = base64.b64decode("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//wAALCABAAEABAREA/8QAFwABAQEBAAAAAAAAAAAAAAAAAAYHBf/EACYQAQAAAQsFAQAAAAAAAAAAAAASBgcRFBdFZYOkwuIBFiQxQ2H/2gAIAQEAAD8AzAAAAAAHfkvJvuGteZV6vB844oqf3pR6d+zfF9NyLN8X03JAgC+muvTK3r0YIAL6a69MrevRggAAAAAAAAP/2Q==")
    page_doc("q 100 100 78 100 re W n 100 0 0 100 100 100 cm /Im Do Q", resources="/XObject<</Im {im}>>").add("im", "<</Type/XObject/Subtype/Image/Width 64/Height 64/BitsPerComponent 8/ColorSpace/DeviceGray/SMask {soft}>>", bytes(i % 251 for i in range(4096))).add("soft", "<</Type/XObject/Subtype/Image/Width 64/Height 64/BitsPerComponent 8/ColorSpace/DeviceGray/Filter/DCTDecode>>", mask).write("soft.pdf")
    redact("unseen: a mask in blocks", "soft.pdf", "soft.out.pdf", "--text", A[0])
    check("unseen: a mask in blocks", mask[-200:] in (WORK / "soft.out.pdf").read_bytes())


def test_other_spellings():
    """The same name as other programs and other countries write it, and a number with letters of another alphabet."""
    for given, stands in (
        ("Αλέξης Νικολάου", "ΑΛΕΞΗΣ ΝΙΚΟΛΑΟΥ"), ("長谷川太郎", "⻑谷川太郎"), ("محمد علي", "محمد على"), ("محمد علي", "محمد علی"), ("محمد علي", "مـحـمـد علي"), ("AB-12345", "АВ-12345"), ("សុខ វិបុល", "សខ វិបល"), ("Jane Roe", "Jane Roe😀"), ("Jane Roe", "Jane Roeª"), ("Jane Roe", "📞Jane Roe"),
    ):
        m = page_doc("", fonts="/S {sub}")
        f = Subset(m, "sub", True)
        m.add("content", "<<>>", f"BT /S 12 Tf 72 700 Td {f.show('x ' + stands + ' y')} Tj ET".encode())
        f.finish()
        m.write("spell.pdf")
        (WORK / "spell.txt").write_text(given, encoding="utf-8")
        r = redact(f"spelling: {stands}", "spell.pdf", "spell.out.pdf", "--text-file", "spell.txt")
        left = run("text", "spell.out.pdf").stdout.decode()
        kept = [c for c in stands if c.isalnum() and c != "ª" and c in left]
        check(f"spelling: {stands}", not kept and b"nowhere" not in r.stderr and "x" in left and "y" in left, (left, r.stderr))


def test_touching_cells():
    """What stands right behind a name in a string of its own is another text; a word that is shown in two pieces is one."""
    w = helvetica("Jane Roe", 11)
    page_doc(f"BT /H 11 Tf 72 700 Td (Jane Roe) Tj ET BT /H 11 Tf {72 + w:.3f} 700 Td (male) Tj ET BT /H 11 Tf 72 680 Td (Jane ) Tj {helvetica('Jane ', 11):.3f} 0 Td (R) Tj {helvetica('R', 11):.3f} 0 Td (oe) Tj {helvetica('oe', 11):.3f} 0 Td (new) Tj ET").write("touch.pdf")
    redact("touching cells", "touch.pdf", "touch.out.pdf", "--text", A[0])
    left = run("text", "touch.out.pdf").stdout.decode().split()
    check("touching cells", left == ["male", "new"], left)


def test_cut_cells():
    """A cell that is too narrow shows the beginning of a text: most of one goes, little of one is told, and a shorter name that stands by itself stays."""
    def page(*texts):
        page_doc("".join(f"BT /H 11 Tf {x} 700 Td ({t}) Tj ET " for x, t in texts)).write("cut.pdf")
    page((72, "Maximilian Featherst"), (190, "male"), (300, "987-65-43"), (400, "Dayton"))
    r = redact("cut cells", "cut.pdf", "cut.out.pdf", "--text", "Maximilian Featherston", "--text", B[1])
    left = run("text", "cut.out.pdf").stdout.decode().split()
    check("cut cells", left == ["male", "Dayton"], (left, r.stderr))
    page((72, "Featherston Maximi"), (200, "male"))
    r = redact("cut cells, surname first", "cut.pdf", "cut.out.pdf", "--text", "Maximilian Featherston")
    check("cut cells, surname first", run("text", "cut.out.pdf").stdout.decode().split() == ["male"], r.stderr)
    # what stands far below the surname begins another cell
    page_doc("BT /H 11 Tf 72 700 Td (Featherston) Tj 100 -30 Td (Maximil) Tj 0 -30 Td (Maximil) Tj ET").write("cut.pdf")
    redact("cut cells, apart", "cut.pdf", "cut.out.pdf", "--text", "Maximilian Featherston", status=6)
    page((72, "Maximil"), (180, "male"))
    r = redact("cut cells, short", "cut.pdf", "cut.out.pdf", "--text", B[0])
    check("cut cells: told", b"stands cut off" in r.stderr and b"on page 1" in r.stderr, r.stderr)
    page((72, "Maximilian"), (180, "male"), (300, "Maximilian Hollow"))
    r = redact("cut cells, a name", "cut.pdf", "cut.out.pdf", "--text", B[0])
    left = run("text", "cut.out.pdf").stdout.decode().split()
    check("cut cells: a whole word is none", left == ["Maximilian", "male", "Maximilian", "Hollow"] and b"cut off" not in r.stderr, (left, r.stderr))
    # a word that ends before a text that goes is not the beginning of another one
    page_doc("BT /H 12 Tf 72 700 Td (Each character rendered twice at once.) Tj 0 -20 Td (Doubled characters like these.) Tj ET").write("cut.pdf")
    redact("cut: a whole word", "cut.pdf", "cut.out.pdf", "--text", "characters like", "--text", "rendered")
    check("cut: a whole word", "Each character" in run("text", "cut.out.pdf").stdout.decode())
    # cells of a sheet: each text under the clip of its cell, and reaching up to the next one or over it
    def sheet(*texts, clips=True):
        page_doc("".join(f"q {f'{x - 1} 690 54 20 re W n ' if clips else ''}BT /H 11 Tf {x} 700 Td ({t}) Tj ET Q " for x, t in texts)).write("cut.pdf")
    for clips in (True, False):
        for x in (126.6, 124, 128):
            sheet((72, "1961-03-14"), (x, "536-22-81"), (180, "212-555-0"), clips=clips)
            redact("cut cells of a sheet", "cut.pdf", "cut.out.pdf", "--text", "536-22-8147")
            left = run("text", "cut.out.pdf").stdout.decode()
            check(f"cut cells of a sheet, {x}, clips {clips}", "536" not in left and "22-81" not in left and "212-555-0" in left, left)
    sheet((72, "Sum"), (126, "1,250.0"), (180, "seen"))
    r = redact("cut cells, an amount", "cut.pdf", "cut.out.pdf", "--text", "1,250.00", status=6)
    check("cut cells, an amount, told", b"on page 1 can be the beginning of an amount" in r.stderr and "1,250.0" in run("text", "cut.out.pdf").stdout.decode(), r.stderr)
    sheet((72, "Sum"), (126, "1,250.05"), (180, "12,500"))
    redact("cut cells, other amounts", "cut.pdf", "cut.out.pdf", "--text", "1,250.00")
    page((72, "consult"), (180, "male"), (300, "a consultant"))
    r = redact("cut: another word", "cut.pdf", "cut.out.pdf", "--text", "consultant")
    check("cut: another word", run("text", "cut.out.pdf").stdout.decode().split()[:2] == ["consult", "male"] and b"cut off" not in r.stderr, r.stderr)


def test_box_over_a_part_of_a_field():
    """A box that takes a letter of a field takes all that the field says, wherever it is shown; of one with several lines the words that are still seen stay."""
    long = "The key is with the neighbour, Perla Kwelmora"

    def field(value, look, high=24, kind="/FT/Tx/T(t)", box=False, note=False):
        lines = " 0 -14 Td ".join(f"({t}) Tj" for t in look)
        entries = f"/Type/Annot/Subtype/FreeText/Contents({value})/DA(/H 12 Tf 0 g)" if note else f"/Type/Annot/Subtype/Widget{kind}/V({value})/DA(/H 12 Tf 0 g)"
        m = page_doc("BT /H 11 Tf 60 740 Td (Name of the tenant:) Tj ET", more=f"/Annots[{{w}}{'{q}' if box else ''}]", catalog="" if note else "/AcroForm<</Fields[{w}]/DA(/H 12 Tf 0 g)/DR<</Font<</H {helv}>>>>>>")
        m.add("w", f"<<{entries}/F 4/Rect[60 600 240 {600 + high}]/AP<</N {{look}}>>>>")
        m.add("look", f"<</Type/XObject/Subtype/Form/BBox[0 0 180 {high}]/Resources<</Font<</H {{helv}}>>>>>>", f"q 0 0 180 {high} re W n BT /H 12 Tf 2 {high - 17} Td {lines} ET Q".encode())
        if box:
            m.add("q", f"<</Type/Annot/Subtype/Square/F 4/Rect[{box}]/IC[0 0 0]/C[0 0 0]>>")
        m.write("part.pdf")
        return 792 - 600 - high, 192

    def kept(name, *args, status=0):
        redact(name, "part.pdf", "part.out.pdf", *args, status=status)
        data = (WORK / "part.out.pdf").read_bytes()
        data += b"".join(zlib.decompressobj().decompress(m) for m in re.findall(rb"stream\r?\n(.*?)endstream", data, re.S) if m[:1] == b"x")
        return data
    for name, value, look, high in (("cut at the right", long, [long], 24), ("cut below", long + " and two more lines", ["The key is with the", "neighbour, Perla", "Kwelmora and two"], 24), ("in part", long, ["The key is with"], 24), ("another writing", "1961-03-14 Kwelmora", ["March 14, 1961"], 24)):
        top, low = field(value, look, high)
        for how, area in (("the whole field", f"1:60,{top},240,{low}"), ("a point inside", f"1:61,{top + 1},239,{low - 1}"), ("a point outside", f"1:59,{top - 1},241,{low + 1}"), ("five points inside", f"1:65,{top + 5},235,{low - 5}")):
            data = kept(f"a box over a field, {name}, {how}", "--area", area)
            check(f"a box over a field, {name}, {how}: nothing stays", not any(w in data for w in (b"Kwel", b"mora", b"key", b"1961", b"March", b"more")), data[-1500:])
        for how, area in (("left", f"1:59,{top - 1},100,{low + 1}"), ("right", f"1:100,{top - 1},241,{low + 1}")):
            data = kept(f"a box over a field, {name}, {how}", "--area", area)
            check(f"a box over a field, {name}, {how}: nothing stays", not any(w in data for w in (b"Kwel", b"mora", b"key", b"1961", b"March", b"more")), data[-1500:])
        field(value, look, high, box="59 599 241 625")
        data = kept(f"a square over a field, {name}", "--under-boxes")
        check(f"a square over a field, {name}: nothing stays", not any(w in data for w in (b"Kwel", b"mora", b"key", b"1961", b"March", b"more")), data[-1500:])
    # beside the field, and over its empty end, nothing goes
    top, low = field("Perla Kwelmora", ["Perla Kwelmora"])
    for how, area in (("below it", f"1:60,{low + 5},240,{low + 30}"), ("over its empty end", f"1:200,{top},240,{low}")):
        data = kept(f"a box beside a value, {how}", "--area", area)
        check(f"a box beside a value, {how}: nothing is told of fields", b"field" not in run("redact", "part.pdf", "--area", area, "-o", "part.out.pdf", "--force").stderr)
        check(f"a box beside a value, {how}: it stays", b"(Perla Kwelmora)" in data, data[-1500:])
    # a box on the frame that takes no letter is told where the field has more than is seen, and without any box that is a warning
    top, low = field(long, [long])
    data = kept("a box that grazes a field", "--area", f"1:55,{low - 2},240,{low + 12}", status=6)
    check("a box that grazes a field: it stays whole", long.encode() in data, data[-1500:])

    def whys(*args):
        r = run("redact", "part.pdf", *args, "-o", "part.out.pdf", "--force", "--json")
        return {(e["why"], e["kind"], e["page"], tuple(round(v) for v in e["boxes"][0])) for e in json.loads(r.stdout)["look"] if e["why"].startswith("field")}
    place = (60, top, 240, low)
    check("fields in the outcome: grazed", whys("--area", f"1:55,{low - 2},240,{low + 12}") == {("field_grazed", "error", 1, place)}, whys("--area", f"1:55,{low - 2},240,{low + 12}"))
    check("fields in the outcome: beyond the edge", whys("--text", "tenant") == {("field_beyond", "warning", 1, place)}, whys("--text", "tenant"))
    check("fields in the outcome: emptied", whys("--area", f"1:60,{top},100,{low}") == {("field_emptied", "warning", 1, place)}, whys("--area", f"1:60,{top},100,{low}"))
    # several lines: what is seen outside the box stays, by whole words, the same in value and drawing
    lines = ["The first line.", "Perla Kwelmora has it.", "The stairs are clean."]
    several = "/FT/Tx/T(t)/Ff 4096/DV(Perla Kwelmora)"
    text = "\\n".join(lines)
    row = 792 - 675 + 17 + 14

    def value(data):
        return " ".join(re.findall(rb"/V ?\(((?:[^()\\]|\\.)*)\)", data)[0].decode("latin1").replace("\\n", " ").replace("\\r", " ").split())
    for how, area, left in (("a line", f"1:58,{row - 9},242,{row + 3}", "The first line. The stairs are clean."), ("a part of a word", f"1:58,{row - 9},66,{row + 3}", "The first line. Kwelmora has it. The stairs are clean."), ("all of it", "1:58,110,242,200", "")):
        field(text, lines, 75, several)
        data = kept(f"a box over several lines, {how}", "--area", area)
        drawn = " ".join(run("text", "part.out.pdf").stdout.decode().replace("Name of the tenant:", "").split())
        got = value(data) if b"/V" in data else ""
        check(f"a box over several lines, {how}: value and drawing say the same", got == left == drawn, (got, drawn))
        check(f"a box over several lines, {how}: the default goes", b"/DV" not in data, data[-800:])
    for how, other in (("another text", ["The first line.", "Perla Kwelmora had it.", "The stairs are clean."]), ("the lines in another order", [lines[1], lines[0], lines[2]]), ("a part of it", lines[:2])):
        field(text, other, 75, several)
        data = kept(f"a box over several lines, the drawing says {how}", "--area", f"1:58,{row - 9},242,{row + 3}")
        check(f"a box over several lines, the drawing says {how}: all goes", not any(w in data for w in (b"Kwelmora", b"stairs", b"first")), data[-800:])
    # a field with several lines of which the last are below its edge
    field(text + "\\nand a word of Zorina", lines + ["and a word of Zorina"], 45, several)
    data = kept("several lines, one below the edge", "--area", f"1:58,{792 - 645 + 17 - 9},242,{792 - 645 + 17 + 3}")
    check("several lines, one below the edge: it goes", b"Zorina" not in data and b"first" not in data and b"stairs" in data, data[-800:])
    # one field at two places: an area over one takes both drawings
    m = page_doc("BT /H 11 Tf 60 740 Td (Name) Tj ET", more="/Annots[{a}{b}]", catalog="/AcroForm<</Fields[{f}]/DA(/H 12 Tf 0 g)/DR<</Font<</H {helv}>>>>>>")
    m.add("f", "<</FT/Tx/T(t)/V(Perla Kwelmora)/DA(/H 12 Tf 0 g)/Kids[{a}{b}]>>")
    for k, y in (("a", 600), ("b", 400)):
        m.add(k, f"<</Type/Annot/Subtype/Widget/Parent {{f}}/F 4/Rect[60 {y} 240 {y + 24}]/AP<</N {{look}}>>>>")
    m.add("look", "<</Type/XObject/Subtype/Form/BBox[0 0 180 24]/Resources<</Font<</H {helv}>>>>>>", b"BT /H 12 Tf 2 7 Td (Perla Kwelmora) Tj ET")
    m.write("part.pdf")
    for area in ("1:60,168,90,192", "1:60,368,90,392"):
        data = kept(f"a field at two places, {area}", "--area", area)
        check(f"a field at two places, {area}: both drawings go", b"Kwelmora" not in data and b"Perla" not in data, data[-800:])
    # a value that stands in the field above and in each place that shows it, and two fields of one name
    look = b"BT /H 12 Tf 2 7 Td (Perla Kwelmora) Tj ET"
    for how in ("above and in each", "in each", "two fields of one name", "two parents of one name", "one of them on no page"):
        kids = how in ("above and in each", "in each")
        roots = "{f}" if kids else "{f}{g}" if "parents" in how else "{a}{b}"
        m = Maker()
        m.add("root", f"<</Type/Catalog/Pages {{tree}}/AcroForm<</Fields[{roots}]/DA(/H 12 Tf 0 g)/DR<</Font<</H {{helv}}>>>>>>>>")
        m.add("tree", "<</Type/Pages/Count 2/Kids[{p}{q}]>>")
        m.add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
        for page, note in (("p", "a"), ("q", "" if "no page" in how else "b")):
            m.add(page, f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Resources<</Font<</H {{helv}}>>>>/Annots[{f'{{{note}}}' if note else ''}]>>")
        if kids:
            m.add("f", f"<</FT/Tx/T(t){'/V(Perla Kwelmora)/DV(Perla Kwelmora)' if 'above' in how else ''}/Kids[{{a}}{{b}}]>>")
        elif "parents" in how:
            m.add("f", "<</T(t)/Kids[{a}]>>")
            m.add("g", "<</T(t)/Kids[{b}]>>")
        for k in "ab":
            own = "/Parent {f}" if kids else f"/FT/Tx/T(name)/Parent {{{'f' if k == 'a' else 'g'}}}" if "parents" in how else "/FT/Tx/T(t)"
            m.add(k, f"<</Type/Annot/Subtype/Widget{own}/V(Perla Kwelmora)/DA(/H 12 Tf 0 g)/F 4/Rect[60 600 240 624]/AP<</N {{look}}>>>>")
        m.add("look", "<</Type/XObject/Subtype/Form/BBox[0 0 180 24]/Resources<</Font<</H {helv}>>>>>>", look)
        m.write("part.pdf")
        for page in (1,) if "no page" in how else (1, 2):
            data = kept(f"a value {how}, a box on page {page}", "--area", f"{page}:60,168,90,192")
            check(f"a value {how}, a box on page {page}: nothing stays", b"Kwelmora" not in data and b"Perla" not in data, data[-900:])
            r = run("redact", "part.pdf", "--area", f"{page}:60,168,90,192", "-o", "part.out.pdf", "--force", "--json")
            pages = sorted(e["page"] for e in json.loads(r.stdout)["look"] if e["why"] == "field_emptied")
            check(f"a value {how}, a box on page {page}: every page is named", pages == ([1] if "no page" in how else [1, 2]), pages)
    # a default value that says more than the value is named, and goes by a list
    field("nobody", ["nobody"], kind="/FT/Tx/T(t)/DV(Perla Kwelmora)")
    check("a default that nobody sees: named", {w[0] for w in whys("--text", "Zorina")} == {"field_beyond"}, whys("--text", "Zorina"))
    check("a default that nobody sees: by a list", whys("--text", "Perla Kwelmora") == set() and b"Kwelmora" not in kept("a default by a list", "--text", "Perla Kwelmora"), whys("--text", "Perla Kwelmora"))
    field("Perla Kwelmora", ["Perla Kwelmora"], kind="/FT/Tx/T(t)/DV(Perla Kwelmora)")
    check("a default that is the value: not named", whys("--text", "Zorina") == set(), whys("--text", "Zorina"))
    # the same for a note whose words stand on the page
    for value, look in ((long, [long]), (long, ["The key is with"])):
        top, low = field(value, look, note=True)
        for area in (f"1:60,{top},240,{low}", f"1:61,{top + 1},239,{low - 1}"):
            data = kept(f"a box over a note, {look}, {area}", "--area", area)
            check(f"a box over a note, {look}, {area}: nothing stays", b"Kwel" not in data and b"mora" not in data, data[-1500:])


def test_menus_under_a_box():
    """A menu says all its lines in the file, whichever is shown: a box over it takes them all, and they are told where nothing takes them."""
    names = ("Karen Vexmoor", "Quillon Lund", "Peter Stonebridge")
    flat = f"[{''.join(f'({n})' for n in names)}]"
    pairs = f"[{''.join(f'[({i})({n})]' for i, n in enumerate(names))}]"
    square = "/Type/Annot/Subtype/Square/F 4/Rect[90 682 310 717]/IC[0 0 0]/C[0 0 0]"

    def menu(flags, value, lines, drawn, above=False, second=False, box=False):
        entries = f"/FT/Ch/T(who)/Ff {flags}/Opt{lines}{value}/DA(/H 11 Tf 0 g)"
        look = "/AP<</N {look}>>" if drawn else ""
        kid = f"/Type/Annot/Subtype/Widget/Rect[100 690 300 710]/F 4{look}"
        m = page_doc("BT /H 11 Tf 72 740 Td (Who came today) Tj ET", more=f"/Annots[{{w}}{'{q}' if box else ''}{'{x}' if second else ''}]", catalog="/AcroForm<</Fields[{f}]/DA(/H 11 Tf 0 g)/DR<</Font<</H {helv}>>>>>>" if above else "/AcroForm<</Fields[{w}]/DA(/H 11 Tf 0 g)/DR<</Font<</H {helv}>>>>>>")
        if above:
            m.add("f", f"<<{entries}/Kids[{{w}}{'{x}' if second else ''}]>>")
            m.add("w", f"<<{kid}/Parent {{f}}>>")
            if second:
                m.add("x", "<</Type/Annot/Subtype/Widget/Rect[100 300 300 320]/F 4/Parent {f}>>")
        else:
            m.add("w", f"<<{entries}{kid}>>")
        if drawn:
            shown = "BT /H 11 Tf 2 5 Td (Quillon Lund) Tj ET" if "/V(Q" in value else ""
            m.add("look", "<</Type/XObject/Subtype/Form/BBox[0 0 200 20]/Resources<</Font<</H {helv}>>>>>>", f"/Tx BMC {shown} EMC".encode())
        if box:
            m.add("q", f"<<{square}>>")
        m.write("menu.pdf")

    def left():
        data = (WORK / "menu.out.pdf").read_bytes()
        data += b"".join(zlib.decompressobj().decompress(m) for m in re.findall(rb"stream\r?\n(.*?)endstream", data, re.S) if m[:1] == b"x")
        return [n for n in names if n.encode() in data]
    for flags in (131072, 393216, 0, 2097152):
        for value in ("", "/V()", "/DV(Quillon Lund)", "/I[1]", "/V(Quillon Lund)/DV(Karen Vexmoor)"):
            for lines, drawn, above in ((flat, False, False), (flat, True, False), (pairs, True, True)):
                name = f"menu {flags} {value or 'with nothing chosen'}{', drawn' if drawn else ''}{', a field above it' if above else ''}"
                menu(flags, value, lines, drawn, above)
                redact(f"{name}: an area", "menu.pdf", "menu.out.pdf", "--area", "1:90,75,310,110")
                check(f"{name}: an area takes all lines", left() == [], left())
                menu(flags, value, lines, drawn, above, box=True)
                redact(f"{name}: a box", "menu.pdf", "menu.out.pdf", "--under-boxes")
                check(f"{name}: a box takes all lines", left() == [], left())
    # a text that stands there when the form is cleared
    for value in ("/V(Quillon Lund)", ""):
        m = page_doc("BT /H 11 Tf 72 740 Td (Who came today) Tj ET", more="/Annots[{w}]", catalog="/AcroForm<</Fields[{w}]/DA(/H 11 Tf 0 g)/DR<</Font<</H {helv}>>>>>>")
        m.add("w", f"<</FT/Tx/T(who){value}/DV(Karen Vexmoor)/DA(/H 11 Tf 0 g)/Type/Annot/Subtype/Widget/Rect[100 690 300 710]/F 4>>").write("menu.pdf")
        redact(f"the default of a text field, {value or 'empty'}", "menu.pdf", "menu.out.pdf", "--area", "1:90,75,310,110")
        check(f"the default of a text field, {value or 'empty'}: goes", left() == [], left())
    # the same field at two places: an area over one of them is enough
    menu(131072, "", flat, True, above=True, second=True)
    redact("menu shown twice", "menu.pdf", "menu.out.pdf", "--area", "1:90,465,310,505")
    check("menu shown twice: all lines go", left() == [], left())
    # beside it nothing goes, and without --under-boxes the box is told
    menu(131072, "", flat, True)
    redact("menu beside an area", "menu.pdf", "menu.out.pdf", "--area", "1:90,300,310,340")
    check("menu beside an area: its lines stay", len(left()) == 3, left())
    menu(131072, "", flat, True, box=True)
    r = redact("menu under a box, not asked for", "menu.pdf", "menu.out.pdf", "--text", "Nobody Atall")
    check("menu under a box: told", b"lies over fields" in r.stderr and len(left()) == 3, r.stderr[-300:])


def test_initials_and_things():
    """A name with initials beside a number goes or is told, also where the surname counts something; what stands for a thing takes nothing from others; and a line above changes nothing."""
    def both(x, number):
        """What is left on two pages, one of them with a line above that ends in a small letter before a capital I."""
        out = []
        for above in ("", "BT /H 11 Tf 72 740 Td (List of today) Tj ET "):
            page_doc(f"{above}BT /H 11 Tf 72 700 Td (It says {x} there.) Tj ET").write("one.pdf")
            (WORK / "who.txt").write_text(f"{x} {number}\n")
            r = run("redact", "one.pdf", "--text-file", "who.txt", "-o", "one.out.pdf", "--force")
            out.append((r.returncode, f"It says {x} there." in run("text", "one.out.pdf").stdout.decode(), x.split()[-1] in run("text", "one.out.pdf").stdout.decode()))
        check(f"{x} {number}: a line above changes nothing", out[0] == out[1], out)
        return out[1]
    for x in ("S.D. Station", "P.C. Station", "S.D. Berry", "S. Ferry", "J. Ferry", "K.P. Room", "J.T. Code", "S. Ward", "Karen B. Ward", "Karen Ward", "Karen B. Page", "S. Vexmoor", "K.P. Vexmoor", "S. Prado", "Peter J. Hall"):
        for number in ("441", "A-441", "69686130"):
            status, whole, last = both(x, number)
            check(f"{x} {number}: goes or is told", status == 6 or status == 0 and not last, (status, whole, last))
    for x in ("N.Y. Times", "L.A. Times", "S.D. Card", "T.V. Channel", "C.D. Player", "C. Sol", "C. Mayor", "P.O. Box", "U.S. Route", "D.C. Circuit", "E. Market", "S.E. Asia"):
        for number in ("441", "69686130"):
            status, whole, last = both(x, number)
            check(f"{x} {number}: stays", whole and status in (0, 6), (status, whole, last))
    # Karen B. on ward 4 is no Karen B. Ward
    paper([(72, 700, 11, "Karen B. was here on Ward 4.")])
    (WORK / "who.txt").write_text("Karen B., Ward 4\n")
    run("redact", "one.pdf", "--text-file", "who.txt", "-o", "one.out.pdf", "--force")
    check("the ward of a patient stays", "Ward 4" in run("text", "one.out.pdf").stdout.decode(), run("text", "one.out.pdf").stdout)
    # an address of mail of others that is written in pieces and begins like one of the list
    for listed, other in (("contact@bank.example", "contact@bakery.example"), ("info@smith.example", "info@smithson.example"), ("anna.hill@example.org", "anna.hill@example.com")):
        for step in (1, 2, 3, 5, 7, 10, 12):
            x, ops = 72, []
            for k in range(0, len(other), step):
                piece = other[k:k + step]
                ops.append(f"BT /H 11 Tf {x:.3f} 700 Td ({piece}) Tj ET")
                x += sum({"@": 1015, ".": 278}.get(c) or HELVETICA[c] for c in piece) * 0.011
            page_doc(" ".join(ops)).write("one.pdf")
            r = run("redact", "one.pdf", "--text", listed, "-o", "one.out.pdf", "--force")
            check(f"mail in pieces of {step}: {other} beside {listed}", other in run("text", "one.out.pdf").stdout.decode().replace(" ", ""), (r.returncode, run("text", "one.out.pdf").stdout))


def test_short_words_drawn_twice():
    """Where each word is drawn twice a word of one or two letters goes with its copy as the words beside it do, and a true double stays."""
    def page(text, off, times, angle):
        c, z, x, ops = math.cos(math.radians(angle)), math.sin(math.radians(angle)), 0, []
        for w in text.split(" "):
            for d in [off * k for k in range(times)][::-1]:
                ops.append(f"BT /H 11 Tf {c:.5f} {z:.5f} {-z:.5f} {c:.5f} {72 + (x + d) * c + d * z:.3f} {300 + (x + d) * z - d * c:.3f} Tm ({w}) Tj ET")
            x += helvetica(w, 11) + 3.06
        page_doc(" ".join(ops)).write("one.pdf")

    for name in ("Karen Vexmoor II", "Luis de la O", "Al Vexmoor", "Li Harbor", "J. Vexmoor", "Bo Li"):
        for off in (0.4, 0.8, 1.2):
            for angle in (0, 30):
                page(f"Seen by {name} there today", off, 2, angle)
                redact(f"twice: {name}, {off}, {angle}", "one.pdf", "one.out.pdf", "--text", name)
                left = run("text", "one.out.pdf").stdout.decode().split()
                check(f"twice: {name}, {off}, {angle}: nothing of it stays", sorted(set(left)) == ["Seen", "by", "there", "today"], left)
    for text in ("Room 11 of II there", "Hall 1100 and 77 there", "Mimi Lala 1212 there"):
        for off in (0.4, 1.2):
            page(f"Seen by Karen Vexmoor in {text}", off, 2, 0)
            redact(f"twice: {text}, {off}", "one.pdf", "one.out.pdf", "--text", "Karen Vexmoor")
            before = sorted(w for w in re.findall(r"\w", run("text", "one.pdf").stdout.decode().replace("Karen", "").replace("Vexmoor", "")))
            check(f"twice: {text}, {off}: stays", sorted(re.findall(r"\w", run("text", "one.out.pdf").stdout.decode())) == before, (run("text", "one.pdf").stdout, run("text", "one.out.pdf").stdout))


def test_words_drawn_again_on_a_curve():
    """Along a curve the way from a letter to its copy turns with the line: no copy of a word that goes stays without a word."""
    def page(text, size, off, way, times, bend):
        x, ops = 0, []
        for w in text.split(" "):
            for k in range(times):
                u, v = (0, 0) if k == times - 1 else (off * size * math.cos(way + 2 * math.pi * k / max(times - 1, 1)), off * size * math.sin(way + 2 * math.pi * k / max(times - 1, 1)))
                at = x + u
                for c in w:
                    wide = HELVETICA.get(c, 278) * size / 1000
                    turn = (at + wide / 2 - 60) / bend
                    ops.append(f"BT /H {size} Tf {math.cos(turn):.5f} {-math.sin(turn):.5f} {math.sin(turn):.5f} {math.cos(turn):.5f} {300 + (bend + v) * math.sin(turn) - wide / 2 * math.cos(turn):.3f} {400 + (bend + v) * math.cos(turn) - bend + wide / 2 * math.sin(turn):.3f} Tm ({c}) Tj ET")
                    at += wide
            x += helvetica(w, size) + 0.278 * size
        page_doc(" ".join(ops)).write("one.pdf")
    for name in ("Luis de la O", "Al Vexmoor", "Karen Vexmoor", "Li Harbor"):
        for bend in (90, 200, -150):
            for off, way, times in ((0.08, math.pi, 2), (0.25, 0.8, 3), (0.2, math.pi, 4)):
                page(f"Seen by {name}", 14, off, way, times, bend)
                r = run("redact", "one.pdf", "--text", name, "-o", "one.out.pdf", "--force")
                left = re.sub(r"\s", "", run("text", "one.out.pdf").stdout.decode()) if r.returncode != 4 else ""
                check(f"drawn again on a curve: {name}, {bend}, {off}, {times}", r.returncode in (4, 6) or r.returncode == 0 and not set(left) - set("Seenby"), (r.returncode, left))


def test_amounts_on_each_other():
    """Two figures of one amount that lie on those of another by chance are no copy of it."""
    for given, other in (("107", "104"), ("967", "96"), ("558", "55"), ("44172209", "44179913"), ("7159875", "71598")):
        page_doc(f"BT /H 11 Tf 72 700 Td ({given}) Tj ET BT /H 11 Tf 73 699 Td ({other}) Tj ET BT /H 11 Tf 72 660 Td (Another line) Tj ET").write("one.pdf")
        r = run("redact", "one.pdf", "--text", given, "-o", "one.out.pdf", "--force")
        check(f"amounts on each other: {given} and {other}", r.returncode in (0, 6) and other in re.sub(r"\s", "", run("text", "one.out.pdf").stdout.decode()), (r.returncode, run("text", "one.out.pdf").stdout, r.stderr[-200:]))


def test_halo_on_a_curve():
    """A line along a curve whose letters have copies around them is read and found as one without."""
    for text, kind in (("SSN 219-11-9900", "ssn"), ("SSN 536-22-8147", "ssn")):
        for radius in (90, 200):
            for over in (False, True):
                places, along, whole, wide = [], 0, sum(HELVETICA.get(c, 556) for c in text) * 0.011, 0
                for c in text:
                    wide = HELVETICA.get(c, 278 if c == " " else 333 if c == "-" else 556) * 0.011
                    turn = (along + wide / 2 - whole / 2) / radius
                    places.append((c, 306 + radius * math.sin(turn) - wide / 2 * math.cos(turn), 300 + radius * math.cos(turn) + wide / 2 * math.sin(turn), -turn))
                    along += wide

                def put(c, x, y, q):
                    return f"BT /H 11 Tf {math.cos(q):.5f} {math.sin(q):.5f} {-math.sin(q):.5f} {math.cos(q):.5f} {x:.3f} {y:.3f} Tm ({c}) Tj ET"
                around = [(0.6, 0), (-0.6, 0), (0, 0.6), (0, -0.6)]
                ops = [put(c, x + u, y + v, q) for c, x, y, q in places for u, v in around + ([] if over else [(0, 0)])] + ([put(*p) for p in places] if over else [])
                page_doc(" ".join(ops)).write("one.pdf")
                found = [f["type"] for f in json.loads(run("pii", "one.pdf", "--json").stdout)["findings"]]
                check(f"halo on a curve: {text}, {radius}, {'the line over it' if over else 'by letters'}", kind in found, found)


def test_registers():
    """A register of many people over pages, some of them to go: nobody else goes, and what stands beside the places that were emptied is not read as somebody of the list."""
    def register(kind, pages, name="reg.pdf"):
        m = Maker()
        m.add("root", "<</Type/Catalog/Pages {tree}>>")
        m.add("tree", f"<</Type/Pages/Count {len(pages)}/Kids[{''.join(f'{{p{k}}}' for k in range(len(pages)))}]>>")
        m.add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
        for k, names in enumerate(pages):
            ops = []
            for i, n in enumerate(names):
                y, number = 750 - 13 * i, 10000019 + 7919 * (100 * k + i)
                cells = [(30, n), (160, str(number)), (230, "12 Quay Street"), (330, "active")] if kind == "cells" else [(30, f"{n}   {number}   12 Quay Street   active" if kind == "lines" else n)]
                ops += [f"BT /H 9 Tf {x} {y} Td ({t}) Tj ET" for x, t in cells]
            m.add(f"p{k}", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 792]/Contents {{c{k}}}/Resources<</Font<</H {{helv}}>>>>>>")
            m.add(f"c{k}", "<<>>", "\n".join(ops).encode())
        m.write(name)

    def words(name="reg.out.pdf"):
        return " ".join(run("text", name).stdout.decode().split())
    others = ["Grace Morifield", "Siobhan Wanenvik", "Peter Lumumere", "Yusra Yoremere"]
    # the last row of a page and the first of the next are two people, whether a row between them goes or not
    for kind in ("cells", "lines", "names"):
        for last, first in (("Karen Quinilgate", "Ana Selenfield"), ("Karen Quinilgate", "Selenfield, Ana"), ("Karen Ann", "Marie Selenfield")):
            for between in ([], ["Yusra Rasimere"]):
                register(kind, [others + [last], between + [first] + others])
                r = run("redact", "reg.pdf", "-o", "reg.out.pdf", "--force", "--text", "Karen Selenfield", "--text", "Yusra Rasimere")
                left = words()
                check(f"register, {kind}: {last} / {', '.join(between + [first])}", r.returncode in (0, 6) and last in left and first in left and "Rasimere" not in left, (r.returncode, left[:300], r.stderr[-300:]))
        for last, first in (("Karen Ann", "Selenfield"), ("Karen A.", "Selenfield")) if kind == "names" else ():
            register(kind, [others + [last], [first] + others])
            redact(f"register, {kind}: {last} / {first}", "reg.pdf", "reg.out.pdf", "--text", "Karen Selenfield")
            check(f"register, {kind}: {last} / {first}: one person with a middle name goes", "Selenfield" not in words() and "Karen" not in words(), words())
        register(kind, [others + ["Karen"], ["Selenfield"] + others])
        r = run("redact", "reg.pdf", "-o", "reg.out.pdf", "--force", "--text", "Karen Selenfield")
        check(f"register, {kind}: a name in two halves over the end of a page", r.returncode == 6 or r.returncode == 0 and "Selenfield" not in words(), r.stderr[-300:])
    # two people below each other are nobody of the list; a name that a cell or a sentence wraps is one
    for given, above, below in (("Garc\u00eda, Mar\u00eda", "Juan Garc\\355a", "Mar\\355a L\\363pez"), ("Rita Soren", "Sven Soren", "Rita Dorset"), ("Marta Lindholm", "Hartley, Marta", "Lindholm, Rita"), ("Mary Hill", "Baker, Mary", "Hill, Peter")):
        plain = [t.replace("\\355", "\u00ed").replace("\\363", "\u00f3") for t in (above, below)]
        for kind in ("cells", "names"):
            register(kind, [others[:2] + [above, below] + others[2:]])
            r = run("redact", "reg.pdf", "-o", "reg.out.pdf", "--force", "--text", given)
            check(f"rows, {kind}: {given} in {plain}", r.returncode in (0, 6) and all(t in words() for t in plain), (r.returncode, words()[:300], r.stderr[-200:]))
            register(kind, [others[:2] + [above], [below] + others[2:]])
            r = run("redact", "reg.pdf", "-o", "reg.out.pdf", "--force", "--text", given)
            check(f"rows, {kind}: {given} in {plain}, over the end of a page", r.returncode in (0, 6) and all(t in words() for t in plain), (r.returncode, words()[:300], r.stderr[-200:]))
    for lines in (["Rita", "Soren"], ["we met Rita", "Soren there and"], ["and then Dr. Rita", "Soren came to us"]):
        paper([(72, 700 - 13 * i, 11, t) for i, t in enumerate(lines)])
        redact(f"rows: one name in {lines}", "one.pdf", "one.out.pdf", "--text", "Rita Soren")
        left = run("text", "one.out.pdf").stdout.decode()
        check(f"rows: one name in {lines}, goes", "Rita" not in left and "Soren" not in left, left)
    # a list of people that a line or a cell wraps within a name: signs part whole names there, and the two halves are one
    for g, n in (("Karen", "Vexmoor"), ("Rita", "Soren"), ("Mary", "Hill")):
        for lines in ((f"Otto Lee, {g}", f"{n}, Anna Hart"), (f"Otto Lee, Anna Stone, {g}", f"{n}, Peter Brandt, Lars Holm"), (f"Lee, Otto; {n},", f"{g}; Holm, Lars"), (f"Otto Lee  {g}", f"{n}  Lars Holm"), (f"OTTO LEE, {g.upper()}", f"{n.upper()}, LARS HOLM"),
                      (f"Otto Lee / {g}", f"{n} / Lars Holm"), (f"Otto Lee [{g}", f"{n}] Lars Holm"), (f"Otto Lee, Mr. {g}", f"{n}, Boston"), (f"Mr. {g}", f"{n}, Anna Hart"), (f"Ana {g}", f"{n} Ruiz"), (f"Otto Lee, {g}", f"{n}")):
            paper([(72, 700 - 14 * i, 11, t) for i, t in enumerate(lines)])
            for given in (f"{g} {n}", f"{n}, {g}"):
                redact(f"a wrapped list, {lines}, {given}", "one.pdf", "one.out.pdf", "--text", given)
                left = run("text", "one.out.pdf").stdout.decode().lower().split()
                check(f"a wrapped list, {lines}, {given}: goes", not any(w.strip(",;[]") in (g.lower(), n.lower()) for w in left), left)
    for given, lines in (("Marta Lindholm", ("Hartley, Marta", "Lindholm, Rita")), ("Marta Lindholm", ("Castellano Prado, Marta", "Lindholm, Rita")), ("Lindholm, Marta", ("HARTLEY, MARTA", "LINDHOLM, RITA"))):
        paper([(72, 700 - 14 * i, 11, t) for i, t in enumerate(lines)])
        r = run("redact", "one.pdf", "--text", given, "-o", "one.out.pdf", "--force")
        check(f"two rows with the surname first, {lines}: whole", r.returncode in (0, 6) and all(t in run("text", "one.out.pdf").stdout.decode() for t in lines), run("text", "one.out.pdf").stdout)
    # the town at the end of a row is no first name of the surname that begins the next
    for towns in (("Salem", "Boston"), ("Boston", "Salem"), ("Girona", "Girona")):
        paper([(60, 740 - 12 * i, 10, f"{n} {7260042 + i} {t}") for i, (n, t) in enumerate(zip(("Wendmark, Emil", "Soren, Irene", "Harbor, Otto"), towns + ("Salem",)))])
        for given in ("Soren, Irene", "Irene Soren"):
            redact(f"rows that end with a town, {towns}, {given}", "one.pdf", "one.out.pdf", "--text", given)
            left = run("text", "one.out.pdf").stdout.decode()
            check(f"rows that end with a town, {towns}, {given}: goes alone", "Soren" not in left and "Irene" not in left and all(w in left for w in ("Wendmark, Emil", "Harbor, Otto", *towns)), left)
    # the rests of the lines that lost their names begin at one place: that is no column, and Mary Quinurkin is nobody of the list
    gone = ["Mary Torison", "Karen Braoson", "Bjarte Polaton", "Peter Rasarner", "Ngozi Zamodorf"]
    for kind in ("cells", "lines"):
        for shift in range(6):
            rows = []
            for k, n in enumerate(gone):
                rows += [n[:len(n) - shift % 3] + "nton"[:shift % 3], others[k % 4], "Mary Quinurkin", "Bjarte Ularlow", "Ngozi Zamiton"]
            register(kind, [rows])
            listed = [n[:len(n) - shift % 3] + "nton"[:shift % 3] for n in gone] + ["Mary Quinonkin", "Bjarte Ulendorf", "Ngozi Zamildorf"]
            r = run("redact", "reg.pdf", "-o", "reg.out.pdf", "--force", *[x for n in listed for x in ("--text", n)])
            left = words()
            check(f"register, {kind}: names that begin alike, {shift}", r.returncode in (0, 6) and all(left.count(n) == 5 for n in ("Mary Quinurkin", "Bjarte Ularlow", "Ngozi Zamiton")) and not any(n in left for n in listed), (r.returncode, r.stderr[-300:]))


def test_cut_before_the_next_column():
    """A report cuts its texts at the width of a column itself, without a clip: what is left of an entry goes, or is told with its page, however close the next column begins."""
    def row(cut, gap, behind="male"):
        page_doc(f"BT /H 11 Tf 72 700 Td ({cut}) Tj ET BT /H 11 Tf {72 + helvetica(cut, 11) + gap:.2f} 700 Td ({behind}) Tj ET BT /H 11 Tf 72 660 Td (Another line of it) Tj ET").write("cut.pdf")

    def ends(given, cut, gap, behind="male"):
        """Whether it goes, or is told as an error with its page."""
        row(cut, gap, behind)
        r = run("redact", "cut.pdf", "-o", "cut.out.pdf", "--force", "--text", given)
        left = run("text", "cut.out.pdf").stdout.decode()
        goes = cut.split()[-1] not in left and cut[:4] not in left
        told = r.returncode == 6 and b"on page 1" in r.stderr
        check(f"column: {cut!r} for {given!r}, {gap} points before {behind!r}", behind in left and (r.returncode == 0 if goes else told), (r.returncode, left[:80], r.stderr[-200:]))
        return goes
    for given in ("Maximilian Featherstone", "Peter Stonebridge", "Karen Hollowaydale", "Ana Martinez"):
        first = given.index(" ") + 1
        for n in range(max(first + 2, 7), len(given)):
            for gap in (1.5, 2, 5, 8, 15):
                ends(given, given[:n], gap, "male" if n % 2 else "1961-03-14")
    # what is no word and no name was cut off for sure
    for gap in (2, 5, 8, 15):
        check(f"column: a rest that is no word goes, {gap}", ends("Maximilian Featherstone", "Maximilian Feath", gap))
        check(f"column: a rest that is a name is told, {gap}", not ends("Maximilian Featherstone", "Maximilian Feather", gap))
    # the number of an account within a group: eight figures of it are nobody else's
    for cut in ("ES91 2100 041", "ES91 2100 0418 4502 0", "ES91 2100 0418 4502 00", "ES91 2100 0418 4502 0005 13"):
        for gap in (0, 1, 5, 10, 40):
            goes = ends("ES91 2100 0418 4502 0005 1332", cut, gap)
            check(f"column: an account, {cut!r}, {gap}", goes or len(cut) < 16)
    for gap in (1, 5, 15):
        ends("12 Quay Street", "12 Quay Stre", gap)
    # another person in a sentence, where the next word is a string of its own: with a blank before it, and set as TeX does, where every gap is a step
    for text in ("(Ana Mart\\355n) Tj ( came in.) Tj", "(Ana Mart\\355n ) Tj (came in.) Tj", "[(Ana) -333 (Mart\\355n)] TJ 3.5 0 Td [(came) -333 (in.)] TJ"):
        moved = text.replace("3.5 0 Td", f"{helvetica('AnaMartin', 11) + 0.666 * 11:.2f} 0 Td")
        page_doc(f"BT /H 11 Tf 72 700 Td {moved} ET").write("cut.pdf")
        r = redact(f"column: another person, {text}", "cut.pdf", "cut.out.pdf", "--text", "Ana Mart\u00ednez")
        check(f"column: another person stays, {text}", "Mart\u00edn" in run("text", "cut.out.pdf").stdout.decode(), r.stderr[-200:])
    # a column of amounts, telephones or marks begins with a sign, or with blanks that push it to the right
    for behind in ("$12.00", "$ 12.00", "\\(910\\) 555-0134", "-12.00", "\\20012", "\\24312", "#441", "\\225 paid", "*", '"x"', "+34 612", "/", "   12.00", ", x", ": x", ".5", "%"):
        for gap in (0.6, 1.5, 3, 8):
            for given, cut in (("Maximilian Featherstone", "Maximilian Feather"), ("Peter Stonebridge", "Peter Stone")):
                page_doc(f"BT /H 11 Tf 72 700 Td ({cut}) Tj ET BT /H 11 Tf {72 + helvetica(cut, 11) + gap:.2f} 700 Td ({behind}) Tj ET").write("cut.pdf")
                r = redact(f"column: {cut!r}, {gap} points before {behind!r}", "cut.pdf", "cut.out.pdf", "--text", given, status=6)
                check(f"column: {cut!r}, {gap} points before {behind!r}, told", b"on page 1 is the beginning" in r.stderr, r.stderr[-200:])
    for behind in (" came in.", ", and more", ". He came.", ")", "-Lopez"):
        page_doc(f"BT /H 11 Tf 72 700 Td (Ana Martin) Tj ({behind.replace(')', chr(92) + ')')}) Tj ET").write("cut.pdf")
        redact(f"column: a sentence goes on with {behind!r}", "cut.pdf", "cut.out.pdf", "--text", "Ana Martinez")
    # the surname first, and the first name is cut to another one
    for given, cut in (("Hill, Alexandra", "Hill, Alex"), ("Johnson, Elizabeth", "Johnson, Eliza"), ("Baker, Christopher", "Baker, Chris"), ("Maximilian Featherstone", "Featherstone, Maxim"), ("Elizabeth Johnson", "Johnson, Eliza")):
        for gap, behind in ((3, "male"), (3, "$12.00"), (20, "male"), (0, "")):
            page_doc(f"BT /H 11 Tf 72 700 Td ({cut}) Tj ET BT /H 11 Tf {72 + sum(HELVETICA.get(c, 278) for c in cut) * 0.011 + gap:.2f} 700 Td ({behind}) Tj ET").write("cut.pdf")
            r = redact(f"column: surname first, {cut!r} for {given!r}, {gap}, {behind!r}", "cut.pdf", "cut.out.pdf", "--text", given, status=6)
            check(f"column: surname first, {cut!r} for {given!r}, {gap}, {behind!r}, told", b"on page 1 is the beginning" in r.stderr, r.stderr[-200:])
    # an address of mail that is cut behind its @, also where a whole word or a point ends it
    for cut in ("q.vexmoor@example.or", "q.vexmoor@example.", "q.vexmoor@example", "q.vexmoor@exam"):
        for gap in (0, 1.5, 6):
            for behind in ("male", "42", "$40", ""):
                page_doc(f"BT /H 11 Tf 72 700 Td ({cut}) Tj ET BT /H 11 Tf {72 + sum({'@': 1015, '.': 278}.get(c) or HELVETICA[c] for c in cut) * 0.011 + gap:.2f} 700 Td ({behind}) Tj ET").write("cut.pdf")
                r = run("redact", "cut.pdf", "-o", "cut.out.pdf", "--force", "--text", "q.vexmoor@example.org")
                check(f"column: {cut!r}, {gap} points before {behind!r}", r.returncode == 6 or r.returncode == 0 and "vexmoor" not in run("text", "cut.out.pdf").stdout.decode(), r.stderr[-200:])
    paper([(72, 700, 11, "Write to q.vexmoor@example.com or to m.vexmoor@example.org soon.")])
    redact("column: other addresses of mail", "one.pdf", "one.out.pdf", "--text", "q.vexmoor@example.org")
    # the mark of a note behind a name is no column
    page_doc(f"BT /H 11 Tf 72 700 Td (Ana Martin) Tj /H 7 Tf {helvetica('Ana Martin', 11) + 1:.2f} 3 Td (1) Tj ET").write("cut.pdf")
    redact("column: the mark of a note", "cut.pdf", "cut.out.pdf", "--text", "Ana Martinez")


def test_lines_with_a_month():
    """Mar, May and June are first names and months: beside a name on a line a day is a day, and the name goes."""
    paper([(72, 700, 11, "Then Mary Wendmark came."), (72, 660, 11, "It was on May 2, 2018 there.")])
    for line in ("Mary Wendmark, May 2, 2018", "Mary Wendmark\tMay 2, 2018", "Mary Wendmark. May 2, 2018", "Mary Wendmark May 2, 2018", "Wendmark, Mary, May 2, 2018", "Mary Wendmark, May 2, 2018 44172209"):
        (WORK / "line.txt").write_text(line + "\n")
        redact(f"a month in a line: {line!r}", "one.pdf", "one.out.pdf", "--text-file", "line.txt")
        left = run("text", "one.out.pdf").stdout.decode()
        check(f"a month in a line: {line!r}, text", "Wendmark" not in left and "2018" not in left, left)


def test_holes_of_the_net():
    """The net asks for the words of a line whatever else of it was found, and a number of six figures counts in every line."""
    for given, text, what, status in (("Vexmoor Q 44172209", "Quillon Vexmoor has 44172209", "Quillon Vexmoor", 6), ("Vexmoor/Quillon", "Quillon Vexmoor came", "Quillon Vexmoor", 6), ("Vexmoor (Quillon)", "Quillon Vexmoor came", "Quillon Vexmoor", 6), ("Quillon Vexmoor's chart", "Quillon Vexmoor came", "", 0),
                                      ("chart 44172209", "the number 44172209 there", "", 0), ("MRN 44172209", "the number 44172209 there", "", 0), ("D. R. Harbor 69686130", "D. R. Harbor came", "", 0), ("para realizar este", "al volver a realizar este paso", "realizar este", 6)):
        paper([(72, 700, 11, text)])
        redact(f"holes of the net: {given}", "one.pdf", "one.out.pdf", "--text", given, status=status)
        left = run("text", "one.out.pdf").stdout.decode()
        check(f"holes of the net: {given}, text", what in left if what else not set(re.findall(r"\w{6,}", given)) & set(re.findall(r"\w{6,}", left)), left)
    for given, text in (("03/14/1961", "see v3.14.1961 there"), ("03/14/1961", "see version 3.14.1961 there"), ("03/14/1961", "on 14 March 61 men came"), ("04/15/2013", "see Title 4-15-13 of the Code")):
        paper([(72, 700, 11, text)])
        both_ways(f"no days: {text}", [given], (), (text,), 6, b"as figures that can be something else")
    # two sections below each other
    page_doc("BT /H 11 Tf 72 700 Td (\\247 55-8-12) Tj 0 -14 Td (\\247 45-38-22) Tj ET").write("one.pdf")
    r = run("redact", "one.pdf", "-o", "one.out.pdf", "--force", "--text", "Mary Okafor, 1/2/45")
    check("two sections", r.returncode in (0, 6) and "55-8-12" in run("text", "one.out.pdf").stdout.decode() and "45-38-22" in run("text", "one.out.pdf").stdout.decode(), run("text", "one.out.pdf").stdout)


def test_shorter_names():
    """`Ana Mart\u00edn` is not Ana Mart\u00ednez: with a string for each word and no blanks in the file, in a line, at its end and in a cell. What is really cut off goes."""
    def draw(text):
        ops, y = [], 700
        for line in text.split("^"):
            x = 72
            for word in re.split("([ ~])", line):
                if word and word not in " ~":
                    ops.append((x, y, 11, word))
                    x += helvetica(word.replace("\u00ed", "i").replace("\u00f3", "o"), 11)
                elif word:
                    x += 3.1
            y -= 14
        page_doc("".join(f"BT /H {z} Tf {x:.2f} {y} Td <{t.encode('cp1252').hex()}> Tj ET " for x, y, z, t in [*ops, (72, 500, 11, "The end")])).write("one.pdf")
    for given, text, what, status, stays in (
        ("Ana Mart\u00ednez", "Ana Mart\u00edn~pag\u00f3 la renta", "Mart\u00edn", 0, True), ("Ana Mart\u00ednez", "vino Ana Mart\u00edn^Pag\u00f3 la renta", "Mart\u00edn", 6, True), ("Ana Mart\u00ednez", "Ana Mart\u00edn~~~~~44", "Mart\u00edn", 6, True), ("Ana Mart\u00ednez", "Ana Mart\u00ednez~pag\u00f3", "Mart", 0, False),
        ("Will Robertson", "Will Roberts~paid the rent", "Roberts", 0, True), ("Will Robertson", "and Will Roberts^Paid the rent", "Roberts", 6, True), ("Peter Johnson", "Peter Johns~came", "Johns", 0, True), ("Anna Leeds", "Anna Lee~came", "Lee", 0, True), ("December 31, 2018", "On December 3~he came", "December 3", 0, True),
        ("December 31, 2018", "It was December 3^he came", "December 3", 0, True), ("Maximilian Featherston", "Maximilian Feathe~~~~~male", "Feathe", 0, False), ("Quillon Vexmoor", "Quillon Vexmo~~~~~44", "Vexmo", 0, False), ("Quillon Vexmoor", "Quillon Vexmo~Brisa Tal", "Vexmo", 0, False),
    ):
        draw(text)
        redact(f"shorter names: {text!a}", "one.pdf", "one.out.pdf", "--text", given, status=status)
        check(f"shorter names: {text!a}, text", (what in run("text", "one.out.pdf").stdout.decode()) == stays, run("text", "one.out.pdf").stdout)


def test_hanging_signs():
    """A sign that its font does not name goes with the letter it hangs on, in the scripts of India; one behind a Latin letter stays."""
    for name, gone in (("\u0915\u0930\u0923", True), ("Roe", False)):
        m = page_doc("", fonts="/S {sub}")
        f = Subset(m, "sub", True)
        shown = f.show("x " + name + "\u093e" + " y")
        m.add("content", "<<>>", f"BT /S 12 Tf 72 700 Td {shown} Tj ET".encode())
        f.finish()
        gap = f.letters.index("\u093e") + 1
        m.add("submap", "<<>>", to_unicode([(i + 1, c) for i, c in enumerate(f.letters) if i + 1 != gap], 4)).write("hang.pdf")
        (WORK / "hang.txt").write_text(name, encoding="utf-8")
        run("redact", "hang.pdf", "--text-file", "hang.txt", "-o", "hang.out.pdf", "--force")
        n = len(json.loads(run("chars", "hang.out.pdf", "--json").stdout)["pages"][0]["chars"])
        check(f"hanging signs: {name}", (n == len("x  y")) == gone, n)


def test_shadow():
    """A soft mask with a picture of the name, as browsers draw a blurred shadow."""
    m = page_doc(f"q /G gs 0 g 60 690 200 30 re f Q BT /H 12 Tf 72 700 Td ({A[0]}) Tj ET", resources="/ExtGState<</G<</SMask<</S/Luminosity/G {group}>>>>>>")
    m.add("group", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Group<</S/Transparency/CS/DeviceGray>>/Resources<</XObject<</Im {im}>>>>>>", SCAN.encode())
    m.add("im", "<</Type/XObject/Subtype/Image/Width 612/Height 792/BitsPerComponent 8/ColorSpace/DeviceGray>>", NOISE).write("shadow.pdf")
    redact("shadow", "shadow.pdf", "shadow.out.pdf", "--text", A[0])
    after = scan_of("shadow.out.pdf")
    check("shadow", sum(after[y * 612 + x] == NOISE[y * 612 + x] for y in range(80, 96) for x in range(70, 122)) < 40)


def test_ink_of_a_scan():
    """The text layer of a scan stands lower than its letters, or higher, and is not as high: all the ink of a removed text goes, and that of the lines around it stays."""
    wide, high, dark = 612, 792, random.Random(4)
    for turn in ("", "/Rotate 90"):
        for off in (-4, 0, 4):
            rows = [bytearray(255 - dark.randrange(6) for _ in range(wide)) for _ in range(high)]
            ink = {}
            # three lines of letters, each three points wide and eleven high, with a dot above every other one
            for n, top in enumerate((74, 91, 108)):
                ink[n] = []
                for k in range(16):
                    for y in [*range(top, top + 11), *([top - 3, top - 2] if k % 2 else [])]:
                        for x in range(72 + 7 * k, 75 + 7 * k):
                            rows[y][x] = 20 + dark.randrange(60)
                            ink[n].append((x, y))
            before = b"".join(map(bytes, rows))
            text = "".join(f"BT 3 Tr /H 9 Tf 72 {792 - (top + 10) + off} Td ({t}) Tj ET\n" for top, t in ((74, "The first line of it"), (91, A[1] + " " + A[1]), (108, "and the last line of it")))
            m = page_doc(text + "q 612 0 0 792 0 0 cm /Im Do Q", resources="/XObject<</Im {im}>>", more=turn)
            m.add("im", f"<</Type/XObject/Subtype/Image/Width {wide}/Height {high}/BitsPerComponent 8/ColorSpace/DeviceGray>>", before).write("inkscan.pdf")
            redact("ink of a scan", "inkscan.pdf", "inkscan.out.pdf", "--text", A[1], status=6)
            after = next(samples_of(v) for _, v in objects(Pdf((WORK / "inkscan.out.pdf").read_bytes())) if hasattr(v, "data") and v.get("Subtype") == "Image")
            end = 72 + helvetica(A[1] + " " + A[1], 9)
            left = [(x, y) for x, y in ink[1] if x < end - 1 and after[y * wide + x] == before[y * wide + x] != 0]
            kept = [sum(after[y * wide + x] == before[y * wide + x] for x, y in ink[n]) / len(ink[n]) for n in (0, 2)]
            check(f"ink of a scan {turn} {off}", not left, left[:5])
            check(f"ink of a scan {turn} {off}: the lines beside it", min(kept) > (.8 if off > -4 else .5), kept)


def test_cut_by_lines():
    """A number that stands whole in one place and is cut by the ends of lines in another goes there too where its parts lie over each other in one cell; anywhere else they can be two rows: they stay and are told."""
    def page(head, value, parts, more=(), shapes="", at=60, step=13, last="by the nurse"):
        rows = [(at, 607 - step * k, p) for k, p in enumerate(parts)]
        return page_doc(shapes + lines_of([(60, 760, f"{head}: {value}"), (60, 740, f"Patient name: {A[0]}"), (60, 620, "Seen on the ward"), *rows, (60, 607 - step * len(parts), last), *more]))

    def stays(parts):
        left = run("text", "cut.out.pdf").stdout.decode().split()
        return [w for p in parts for w in p.split() if w in left]

    sure = [("Date of birth", "11/27/1968", ("11/2", "7/1968")), ("Date of birth", "11/27/1968", ("11/2", "7/1", "968")), ("Date of birth", "3/4/1961", ("3/4/1", "961")), ("Date of birth", "1968-11-27", ("1968-1", "1-27")), ("Date of birth", "1968-11-27", ("1", "968-11-27")), ("SSN", A[1], (A[1][:8], A[1][8:])), ("SSN", A[1], (A[1][:1], A[1][1:]))]
    # a part that is a day by itself can be one, with the number of a page or of a row beside it, and two numbers over each other can be two
    doubtful = [("Date of birth", "11/27/1968", ("11/27/19", "68")), ("Date of birth", "3/4/1961", ("3/4/19", "61")), ("Date of birth", "11/27/1968", ("1", "1/27/1968")), ("Account number", "44171234", ("4417", "1234")), ("Account number", "44171234", ("44", "171", "234")), ("MRN", "00482913", ("004", "82913")), ("Medical record number", "4829137", ("48", "29137")), ("Account number", "44171234", ("4", "4171234"))]
    for head, value, parts in sure + doubtful:
        # `pii` itself calls the halves of an account a value that it found elsewhere
        for way in (["--profile", "hipaa"], ["--text", value])[(head[0] != "D" and "-" not in value):]:
            goes = (head, value, parts) in sure
            title = f"cut by lines: {' / '.join(parts)} {way[0]}"
            for name, more in (("", []), (", the first line of a row", [(300, 607, "the other ward")])):
                # below the first line of a row stands what found no room there
                page(head, value, parts, more).write("cut.pdf")
                redact(title + name, "cut.pdf", "cut.out.pdf", *way, status=0 if goes else 6)
                check(f"{title}{name}: {'no part of it left' if goes else 'a part is left'}", bool(stays(parts)) != goes, stays(parts))
    # the day and the number of the page, at the foot and at the head
    for name, rows in (("three lines", [(280, 60, "Ward sheet"), (280, 47, "11/27/19"), (280, 34, "68")]), ("two lines", [(280, 47, "11/27/19"), (280, 34, "68")]), ("a word below", [(280, 60, "11/27/19"), (280, 47, "68"), (280, 34, "Ward sheet")]), ("at the head", [(480, 780, "11/27/19"), (480, 767, "68")])):
        page_doc(lines_of([(60, 760, "Date of birth: 11/27/1968"), (60, 740, f"Patient name: {A[0]}"), *rows])).write("cut.pdf")
        for way in (["--profile", "hipaa"], ["--text", "11/27/1968"]):
            redact(f"cut by lines: a foot of {name} {way[0]}", "cut.pdf", "cut.out.pdf", *way, status=6)
            check(f"cut by lines: a foot of {name} {way[0]}: the number of the page stays", stays(("68",)) == ["68"], run("text", "cut.out.pdf").stdout)
    # a day that is cut in another writing than the list has, or than the one that was found, is told
    for given in ("7/18/1968", "1968-07-18", "July 18, 1968", "18.07.1968"):
        for parts in (("07/18/19", "68"), ("07/1", "8/1968"), ("7/18/19", "68"), ("1968-07-1", "8"), ("July 18, 19", "68"), ("Ju", "ly 18, 1968"), ("18 Jul 19", "68")):
            for name, rows in (("in a cell", [(60, 607, parts[0]), (60, 594, parts[1]), (60, 581, "by the nurse")]), ("at the end of a row", [(60, 607, "room"), (200, 607, "visit"), (300, 607, parts[0]), (60, 594, parts[1]), (200, 594, "visit"), (300, 594, "none")])):
                head = "Seen on the ward" if given != "7/18/1968" else f"Date of birth: {given}"
                page_doc(lines_of([(60, 760, f"Patient name: {A[0]}"), (60, 740, head), *rows])).write("cut.pdf")
                for way in (["--text", given],) if given != "7/18/1968" else (["--text", given], ["--profile", "hipaa"]):
                    r = run("redact", "cut.pdf", "-o", "cut.out.pdf", "--force", *way)
                    left = run("text", "cut.out.pdf").stdout.decode()
                    check(f"cut by lines: {given} as {' / '.join(parts)} {name} {way[0]}: told or gone", r.returncode == 6 or r.returncode == 0 and not any(re.search(rf"(?<!\w){re.escape(p)}(?!\w)", left) for p in parts), (r.returncode, left[-90:], r.stderr[-200:]))
    # the name of a month is no number of a row, wherever the line ends in it
    for parts in (("Novem", "ber 27, 1968"), ("No", "ve", "mber 27, 1968"), ("November 2", "7, 1968")):
        page("Date of birth", "November 27, 1968", parts).write("cut.pdf")
        for way in (["--profile", "hipaa"], ["--text", "November 27, 1968"]):
            redact(f"cut by lines: {' / '.join(parts)} {way[0]}", "cut.pdf", "cut.out.pdf", *way)
            check(f"cut by lines: {' / '.join(parts)} {way[0]}: no part of it left", not stays(parts), stays(parts))
    # two rows, or what can be: cells beside both, a rule between them, a column of figures, the end of one line and the beginning of the next, and words beside the lower one
    rows = {"cells beside both": dict(more=[(300, 607, "North"), (300, 594, "South")]), "a rule between": dict(shapes="0.5 w 50 604 m 400 604 l S "), "boxes around them": dict(shapes="0.5 w 50 604 100 14 re 50 590 100 14 re S "),
            "a column of figures": dict(last="22.5", more=[(60, 568, "31")]), "far apart": dict(step=40), "words behind": dict(more=[(90, 594, "beats a minute")])}
    for value, parts, head in (("11/27/1968", ("11/2", "7/1968"), "Date of birth"), ("11/27/1968", ("11/27/19", "68"), "Date of birth"), ("44171234", ("4417", "1234"), "Account number")):
        for name, how in rows.items():
            # `pii` itself calls the two halves of an account a value that it found elsewhere
            for way in (["--profile", "hipaa"], ["--text", value])[head[0] == "A":]:
                title = f"cut by lines: {' / '.join(parts)} {way[0]}, {name}"
                page(head, value, parts, **how).write("cut.pdf")
                redact(title, "cut.pdf", "cut.out.pdf", *way, status=6)
                check(f"{title}: the lower part stays", parts[1][-4:] in run("text", "cut.out.pdf").stdout.decode(), run("text", "cut.out.pdf").stdout)
        page_doc(lines_of([(60, 760, f"{head}: {value}"), (60, 740, f"Patient name: {A[0]}"), (60, 620, "62"), (120, 620, "came to the ward on"), (440, 620, parts[0]), (60, 607, parts[1]), (120, 607, "came to the ward on"), (440, 607, "2/3/20")])).write("cut.pdf")
        for way in (["--profile", "hipaa"], ["--text", value])[head[0] == "A":]:
            redact(f"cut by lines: the number of the next row {parts[1]} {way[0]}", "cut.pdf", "cut.out.pdf", *way, status=6)
            check(f"cut by lines: the number of the next row {parts[1]} {way[0]} stays", parts[1] in stays(parts), run("text", "cut.out.pdf").stdout)
    # the lines of a paragraph: words before and behind, one left edge, no gaps; but not lines that begin with numbers, nor a line that ends before the others do
    text = lambda *lines: page_doc(lines_of([(72, 760, "Date of birth: 11/27/1968"), (72, 740, f"Patient name: {A[0]}"), *((x if x else 72, 620 - 13 * k, line) for k, (x, line) in enumerate((w if isinstance(w, tuple) else (0, w)) for w in lines))]))  # noqa: E731
    whole = ["The patient whom we saw on that day was", "born here and not elsewhere on 11/27/1", "968 in Boston, as the papers of the town", "say, and nobody has doubted it since."]
    for name, lines, goes in (("a paragraph", whole, True), ("two lines", whole[1:3], True), ("numbered lines", ["61 was seen by the doctor of it on 2/3/20", "67 was seen by the doctor of it on 11/27/1", "968 was seen by the doctor of it on 2/3/20"], False), ("a day by itself", [whole[0], "born here and not elsewhere on 11/27/19", "68 in Boston, as the papers of the town"], False),
                              ("the next line has a number", [whole[0], whole[1], whole[2], "69 in another town, as others say of it"], False), ("a short line", ["He came on 11/27/1", "968 in Boston, as the papers of the town", "say, and nobody has doubted it since."], False), ("another edge", [whole[0], whole[1], (110, whole[2])], False)):
        text(*lines).write("cut.pdf")
        for way in (["--profile", "hipaa"], ["--text", "11/27/1968"]):
            redact(f"cut by lines: {name} {way[0]}", "cut.pdf", "cut.out.pdf", *way, status=0 if goes else 6)
            check(f"cut by lines: {name} {way[0]}: the year", any(w in run("text", "cut.out.pdf").stdout.decode().split() for w in ("68", "968")) != goes, run("text", "cut.out.pdf").stdout)
    # two cells of a row, by a gap or by a rule between them; a blank within a day that a reader of pictures put there is none
    for name, more, shapes, goes in (("a gap", (118, 607, "68"), "", False), ("a rule", (111.5, 607, "68"), "0.5 w 109 600 m 109 625 l S ", False), ("a narrow blank", (110, 607, "68"), "", True)):
        page("Date of birth", "11/27/1968", ("11/27/19",), [more], shapes).write("cut.pdf")
        for way in (["--profile", "hipaa"], ["--text", "11/27/1968"]):
            redact(f"cut by lines: two cells of a row with {name} {way[0]}", "cut.pdf", "cut.out.pdf", *way, status=0 if goes else 6)
            check(f"cut by lines: two cells of a row with {name} {way[0]}: the second", ("68" in run("text", "cut.out.pdf").stdout.decode().split()) != goes, run("text", "cut.out.pdf").stdout)
    # what is left of a telephone is a bracket
    page("Phone", "(212) 555-0142", ("(", "212) 555-0142")).write("cut.pdf")
    r = redact("cut by lines: a bracket alone", "cut.pdf", "cut.out.pdf", "--text", "(212) 555-0142", status=6)
    # rows of others: another sign, a part of a longer number, the sign of the list missing, and a number that is too short
    for value, parts in (("11/27/1968", ("11-27-19", "68")), ("44171234", ("94417", "1234")), ("44171234", ("4417", "12345")), ("44-17-22", ("44", "17", "22")), ("441712", ("441", "712"))):
        page("Number", "none", parts).write("cut.pdf")
        r = run("redact", "cut.pdf", "-o", "cut.out.pdf", "--force", "--text", value)
        check(f"cut by lines: {value} is not {' / '.join(parts)}", len(stays(parts)) == len(parts), (r.returncode, stays(parts)))
    page("Account number", "441712", ("441", "712")).write("cut.pdf")
    r = redact("cut by lines: six figures that were found", "cut.pdf", "cut.out.pdf", "--profile", "hipaa", status=6)
    places = [e for e in json.loads(r.stdout)["look"] if e["why"] == "cut"]
    check("cut by lines: six figures that were found: told with the place", len(places) == 1 and places[0]["page"] == 1 and len(places[0]["boxes"]) == 6, places)
    # the number of a row over a telephone is not its code
    page("Phone", "+1 212 555 0142", ("1", "212 555 0142")).write("cut.pdf")
    redact("cut by lines: the number of a row over a telephone", "cut.pdf", "cut.out.pdf", "--text", "+1 212 555 0142")
    # in a long list two rows make one of its numbers by chance
    page("Number", "none", ("4417", "1234")).write("cut.pdf")
    (WORK / "cut.txt").write_text("44171234\n" + "".join(f"{70000000 + 7919 * k}\n" for k in range(1200)))
    r = run("redact", "cut.pdf", "-o", "cut.out.pdf", "--force", "--text-file", WORK / "cut.txt")
    check("cut by lines: in a long list a short number is told and stays", r.returncode == 6 and "4417" in stays(("4417",)), (r.returncode, r.stderr[-300:]))


def scanned_file(name, newer, moved, lock=False):
    """Two pages with a note, a field, a bookmark and an attached file. The table leads to all of it but `moved`, whose place is wrong, so that the file is scanned
    when that is asked for; `newer` are later versions of objects, which only a scan finds."""
    stream = lambda text, more="": f"<<{more}/Length {len(text)}>>\nstream\n{text}\nendstream"  # noqa: E731
    line = lambda text, y=720: f"BT /H 12 Tf 72 {y} Td ({text}) Tj ET"  # noqa: E731
    drawn = lambda text: stream(f"BT /H 10 Tf 2 4 Td ({text}) Tj ET", "/Type/XObject/Subtype/Form/BBox[0 0 200 20]/Resources<</Font<</H 9 0 R>>>>")  # noqa: E731
    page = lambda body, more="": f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</H 9 0 R>>/XObject<</F 8 0 R>>>>/Contents {body} 0 R{more}>>"  # noqa: E731
    objects = {1: "<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[11 0 R]/DA(/H 10 Tf)>>/Outlines 14 0 R/Names<</EmbeddedFiles<</Names[(a.txt)16 0 R]>>>>>>", 2: "<</Type/Pages/Count 2/Kids[3 0 R 5 0 R]>>",
               3: page(4), 4: stream(line("The first page")), 5: page(6, "/Annots[10 0 R 11 0 R]"), 6: stream(line("The second page") + " q 1 0 0 1 72 600 cm /F Do Q"), 8: drawn("a form"), 9: "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
               10: "<</Type/Annot/Subtype/FreeText/Rect[72 500 272 520]/Contents(a note)/DA(/H 10 Tf)/AP<</N 12 0 R>>>>", 11: "<</Type/Annot/Subtype/Widget/FT/Tx/T(field)/V(value)/Rect[72 400 272 420]/P 5 0 R/AP<</N 13 0 R>>>>", 12: drawn("a note"), 13: drawn("value"),
               14: "<</Type/Outlines/First 15 0 R/Last 15 0 R/Count 1>>", 15: "<</Title(a bookmark)/Parent 14 0 R/Dest[5 0 R/Fit]>>", 16: "<</Type/Filespec/F(a.txt)/EF<</F 17 0 R>>>>", 17: stream("nothing of note", "/Type/EmbeddedFile")}
    change = {"first page": {4: stream(line(newer))}, "second page": {6: stream(line(newer))}, "form": {8: drawn(newer)}, "note": {10: objects[10].replace("a note", newer), 12: drawn(newer)}, "look of a note": {12: drawn(newer)},
              "field": {11: objects[11].replace("value", newer), 13: drawn(newer)}, "bookmark": {15: objects[15].replace("a bookmark", newer)}, "another page": {2: "<</Type/Pages/Count 3/Kids[3 0 R 5 0 R 20 0 R]>>", 20: page(21), 21: stream(line(newer))},
              "attached file": {17: stream(newer, "/Type/EmbeddedFile")}, "nothing": {}, "page before": {2: "<</Type/Pages/Count 3/Kids[20 0 R 3 0 R 5 0 R]>>", 20: page(21), 21: stream(line(newer))},
              "order": {2: "<</Type/Pages/Count 2/Kids[5 0 R 3 0 R]>>"}, "turn of a page": {3: page(4, "/Rotate 90")}, "size of a page": {3: page(4).replace("612 792", "792 612")}, "line that stands lower": {4: stream(line("The first page", 300))}}
    out, at = b"%PDF-1.7\n", {}
    for n, body in objects.items():
        at[n] = len(out)
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    for n, body in change[name].items():
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    table = b"".join(b"%010d 00000 n \n" % (at[n] + 3 * (n == moved)) if n in at else b"0000000000 00000 f \n" for n in range(1, 22))
    (WORK / "late.pdf").write_bytes(out + b"xref\n0 22\n0000000000 65535 f \n" + table + b"trailer\n<</Size 22/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % len(out))
    return change[name]


def test_scanned_on_the_way():
    """Damage that is found only on the way has the file scanned, and newer objects come up: all begins again with them, and nothing is written that was not searched."""
    mail = "karen.vexmoor@example.org"
    for where in ("first page", "second page", "form", "note", "look of a note", "field", "bookmark", "another page", "attached file", "nothing"):
        for moved in (8, 12, 13, 15, 17, 9):
            if moved in scanned_file(where, mail, moved):
                continue
            title = f"scanned on the way: newer {where}, {moved} moved"
            for way in (["--types", "email"], ["--profile", "all"], ["--text", mail], ["--area", "1:0,60,612,80", "--area", "2:0,60,612,80"]):
                (WORK / "late.out.pdf").unlink(missing_ok=True)
                r = run("redact", "late.pdf", "-o", "late.out.pdf", "--force", *way)
                written = (WORK / "late.out.pdf").exists()
                check(f"{title} {way[0]}: written or refused", written == (r.returncode in (0, 6)) and r.returncode in (0, 4, 6), (r.returncode, r.stderr[-300:]))
                if written and way[0] != "--area":
                    hunt(f"{title} {way[0]}", "late.out.pdf", [mail])
                elif written:
                    shown = run("text", "late.out.pdf").stdout.decode()
                    check(f"{title} {way[0]}: nothing under the areas", "page\n" not in shown.replace("\r", "") and (mail not in shown or where not in ("first page", "second page")), shown)
            # `pii` and `redact --from` go by one state of the file
            found = run("pii", "late.pdf", "--types", "email", "--json")
            (WORK / "late.json").write_bytes(found.stdout)
            (WORK / "late.out.pdf").unlink(missing_ok=True)
            r = run("redact", "late.pdf", "--from", "late.json", "-o", "late.out.pdf", "--force")
            written = (WORK / "late.out.pdf").exists()
            check(f"{title}: --from: written or refused", written == (r.returncode in (0, 6)) and r.returncode in (0, 4, 6), (r.returncode, r.stderr[-300:]))
            if written:
                hunt(f"{title}: --from", "late.out.pdf", [mail])
            if where in ("first page", "second page", "form") and json.loads(found.stdout).get("scanned"):
                check(f"{title}: pii finds it", len(json.loads(found.stdout)["findings"]) > 0 and written, found.stdout)
    # a place that was named on the file as readers show it: where the scan brings something else there, nobody can say what was meant
    for where, first, second in (("page before", 4, 4), ("order", 4, 4), ("another page", 4, 4), ("turn of a page", 4, 4), ("size of a page", 4, 4), ("first page", 4, 0), ("line that stands lower", 4, 0), ("second page", 0, 4), ("note", 0, 4), ("look of a note", 0, 4), ("field", 0, 4),
                                 ("bookmark", 0, 0), ("attached file", 0, 0), ("nothing", 0, 0)):
        scanned_file(where, mail, 8)
        for number, status in ((1, first), (2, second)):
            title = f"scanned on the way: newer {where}, page {number} named"
            (WORK / "late.out.pdf").unlink(missing_ok=True)
            r = run("redact", "late.pdf", "--area", f"{number}:0,60,612,80", "-o", "late.out.pdf")
            check(f"{title}: an area", r.returncode == status and (WORK / "late.out.pdf").exists() == (status == 0) and (status == 0 or b"--keep 1-z" in r.stderr), (r.returncode, r.stderr))
            if status == 0:
                check(f"{title}: an area: gone", ["The first page", "The second page"][number - 1] not in run("text", "late.out.pdf").stdout.decode(), run("text", "late.out.pdf").stdout)
            r = run("pii", "late.pdf", "--types", "email", "--pages", str(number), "--json")
            check(f"{title}: pii", r.returncode == status and (b"findings" in r.stdout) == (status == 0), (r.returncode, r.stdout, r.stderr))
    # a list that does not say of which state it is
    scanned_file("first page", mail, 8)
    found = json.loads(run("pii", "late.pdf", "--types", "email", "--json").stdout)
    found.pop("scanned", None)
    (WORK / "late.json").write_text(json.dumps(found))
    (WORK / "late.out.pdf").unlink(missing_ok=True)
    r = run("redact", "late.pdf", "--from", "late.json", "-o", "late.out.pdf")
    check("scanned on the way: a list of another state is refused", r.returncode == 4 and not (WORK / "late.out.pdf").exists() and b"--keep 1-z" in r.stderr, (r.returncode, r.stderr))


def test_far_places():
    """Letters, pictures and areas that stand or reach immensely far out: every sum and every walk ends, what was asked goes, and what could not be searched is told."""
    line = lines_of([(72, 700, f"Patient {A[0]} was seen, {A[1]} today.")])
    at = lambda x, y, text, m="1 0 0 1": f"BT /H 10 Tf {m} {x} {y} Tm ({text}) Tj ET "  # noqa: E731
    far, scan = "1" + 18 * "0", "q 612 0 0 792 0 0 cm /Im Do Q "
    wide = lambda n, body: f"q {f'{far} 0 0 1 232 488 cm ' * n}{body}Q "  # noqa: E731
    halo = at(40, 158, A[0]) + at(40.18, 157.09, A[0])
    pages = {"a halo to the right": (at(far, 500, A[0]) + at(far, 500.4, A[0]), 0), "a halo to the left": (at("-" + far, 500, A[0]) + at("-" + far, 500.4, A[0]), 0), "a halo below": (at(90, "-" + far, A[0]) + at(90.4, "-" + far, A[0]), 0),
             "beside a rule": ("0 g 300 490 1 30 re f " + wide(1, at(200, 500, "Roe") + at(230, 500, "J")), 6), "one matrix after the other": (wide(6, halo), 6), "without end": (wide(18, at(40, 158, "Name") + at(40, 140, "Roe") + at(40, 120, "Lee") + at(40, 100, "Smith")), 6)}
    for k in (10**6, 10**12):
        # the middle of a letter of ten points stands 2.93 above its base
        pages[f"letters on a scan {k} times as high"] = (scan + at(300, f"{396 - 2.93 * k:.3f}", A[0], f"1 0 0 {k}").replace("BT", "BT 3 Tr"), 6)
        pages[f"letters on a scan {k} times as large, and slanted"] = (scan + at(300 - 2.5 * k, f"{300 - 2.5 * (k // 3):.3f}", A[0], f"{k} {k // 3} 0 1").replace("BT", "BT 3 Tr"), 6)
    pages["a scan that stands far out itself"] = (f"q 1 0 0 1 {far} 0 cm {scan}{at(300, 396, A[0]).replace('BT', 'BT 3 Tr')}Q ", 6)
    for name, (content, status) in pages.items():
        m = page_doc(line + content, resources="/XObject<</Im {im}>>")
        m.add("im", "<</Type/XObject/Subtype/Image/Width 64/Height 64/BitsPerComponent 8/ColorSpace/DeviceGray>>", bytes(0 if x // 3 % 2 and 30 < y < 50 else 255 for y in range(64) for x in range(64))).write("far.pdf")
        for way in (["--text", A[0], "--text", A[1]], ["--profile", "all", "--sure", "low"]):
            r = run("redact", "far.pdf", "-o", "far.out.pdf", "--force", *way)
            check(f"far places: {name} {way[0]}: ends", r.returncode in (0, 4, 6), (r.returncode, r.stderr[-200:]))
            if way[0] == "--text":
                check(f"far places: {name}: status", r.returncode == status, (r.returncode, r.stderr[-300:]))
                if status == r.returncode == 0:
                    hunt(f"far places: {name}", "far.out.pdf", A)
    check("far places: what could not be searched is told", b"immensely far outside the page" in run("redact", page_doc(line + wide(6, halo)).write("far.pdf"), "-o", "far.out.pdf", "--force", "--text", A[0]).stderr)
    # an area larger than any page over a pattern
    m = page_doc(line + "/Pattern cs /P scn 0 0 612 792 re f ", resources="/Pattern<</P {pat}>>")
    m.add("pat", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 612/YStep 792/Resources<<>>>>", b"0.9 g 10 10 50 50 re f").write("far.pdf")
    redact("far places: an immense area", "far.pdf", "far.out.pdf", "--area", "1:-999999,-999999,999999,999999")
    hunt("far places: an immense area", "far.out.pdf", A)
    # the name stands in the pattern itself, low on the page: whatever is painted with it, the area takes it, and no more than it covers
    fill, stroke = "/Pattern cs /P scn ", "/Pattern CS /P SCN "
    paints = {"a fill": fill + "0 0 612 792 re f ", "a stroke": stroke + "900 w 0 396 m 612 396 l S ", "letters above the area": fill + "BT /H 90 Tf 20 700 Td (Word) Tj ET ", "the outlines of letters above it": stroke + "9 w BT 1 Tr /H 90 Tf 20 700 Td (Word) Tj ET "}
    for wide, high in ((612, 792), (400, 500), (306, 792)):
        for name, paint in paints.items():
            for area in ("1:0,494,612,792", "1:0,494,99999,99999", "1:-999999,494,999999,999999", "1:0,494,612,9999"):
                title = f"far places: {name} with a pattern of {wide} by {high} under {area[2:]}"
                m = page_doc(f"q {paint}Q ", resources="/Pattern<</P {pat}>>")
                m.add("pat", f"<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 {wide} {high}]/XStep {wide}/YStep {high}/Resources<</Font<</H {{helv}}>>>>>>", f"BT /H 12 Tf 20 100 Td ({A[0]}) Tj 0 {high - 130} Td (High words) Tj ET".encode()).write("far.pdf")
                redact(title, "far.pdf", "far.out.pdf", "--area", area)
                hunt(title, "far.out.pdf", A[:1])
                if high == 792:
                    check(f"{title}: what is above it stays", b"high words" in bytes_of("far.out.pdf"))
    # one of which the page shows nothing, but where an area meets it beside the page
    for name, paint in paints.items():
        m = page_doc(f"q {paint}Q ", resources="/Pattern<</P {pat}>>")
        m.add("pat", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 9999/YStep 9999/Matrix[1 0 0 1 0 -2000]/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 20 100 Td ({A[0]}) Tj ET".encode()).write("far.pdf")
        redact(f"far places: {name} with a pattern beside the page", "far.pdf", "far.out.pdf", "--area", "1:0,494,99999,99999")
        hunt(f"far places: {name} with a pattern beside the page", "far.out.pdf", A[:1])
    # a pattern in another one: its first tile lies beside the page, and another tile of the one around it shows it
    for name, paint in {"a fill": paints["a fill"], "a stroke": paints["a stroke"], "a form": "/Fm Do "}.items():
        for deep, shift in ((1, 400), (1, -400), (2, 400), (2, 1300)):
            title = f"far places: {name} with a pattern within {deep} others, moved by {shift}"
            m = page_doc(f"BT /H 12 Tf 300 770 Td (Title) Tj ET q {paint}Q ", resources="/Pattern<</P {p0}>>/XObject<</Fm {form}>>")
            m.add("form", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<</Pattern<</P {p0}>>>>>>", paints["a fill"].encode())
            # whatever the matrices are, the name is seen 158 points above the lower edge
            up = [shift] * deep + [(50 - shift * deep) % 792 + 792 * (shift // 400)]
            for k, e in enumerate(up):
                inner = f"BT /H 12 Tf 40 350 Td (High words) Tj ET {paints['a stroke' if k % 2 else 'a fill'].replace('900 w', '792 w')}" if k < deep else f"BT /H 12 Tf 40 108 Td ({A[0]}) Tj ET"
                m.add(f"p{k}", f"<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 612/YStep 792/Matrix[1 0 0 1 0 {e}]/Resources<</Font<</H {{helv}}>>" + (f"/Pattern<</P {{p{k + 1}}}>>" if k < deep else "") + ">>>>", inner.encode())
            m.write("far.pdf")
            redact(title, "far.pdf", "far.out.pdf", "--area", "1:0,560,612,720")
            hunt(title, "far.out.pdf", A[:1])
            redact(title, "far.pdf", "far.out.pdf", "--area", "1:0,20,612,60")
            check(f"{title}: an area beside it leaves it", A[0].lower().encode() in bytes_of("far.out.pdf"))
    # one that is drawn too often to be cut: a stroke goes as a fill does
    for name in ("a fill", "a stroke"):
        m = page_doc(f"q {paints[name]}Q ", resources="/Pattern<</P {pat}>>")
        m.add("pat", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 200 40]/XStep 200/YStep 40/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 20 10 Td ({A[0]}) Tj ET".encode()).write("far.pdf")
        redact(f"far places: {name} with a small pattern", "far.pdf", "far.out.pdf", "--area", "1:0,494,612,792")
        hunt(f"far places: {name} with a small pattern", "far.out.pdf", A[:1])
        # what else is painted with it keeps it, and that is told
        m.add("content", "<<>>", f"q {paints[name]}Q {fill}50 700 400 60 re f ".encode()).write("far.pdf")
        r = redact(f"far places: {name} with a small pattern that is used beside the area too", "far.pdf", "far.out.pdf", "--area", "1:0,494,612,792", status=6)
        check(f"far places: {name} with a small pattern that is used beside the area too: told", b"drawn too often to be cut" in r.stderr, r.stderr[-300:])
    # whatever paints with such a pattern beside the area keeps it, and the letters in it are told
    small = ("<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 200 40]/XStep 200/YStep 40/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 20 10 Td ({A[0]}) Tj ET".encode())
    ways = {"letters": fill + "BT /H 40 Tf 60 640 Td (Word) Tj ET ", "a form that takes the colour of the page": fill + "/Fm Do ", "a stencil": fill + "q 400 0 0 300 50 300 cm /St Do Q ",
            "nothing any more": fill + "50 300 400 300 re f BT /H 12 Tf 60 700 Td (behind it) Tj ET "}
    for name, paint in ways.items():
        m = page_doc(f"q {paint}Q ", resources="/Pattern<</P {pat}>>/XObject<</Fm {form}/St {stencil}>>")
        m.add("form", "<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<<>>>>", b"50 300 400 300 re f").add("stencil", "<</Type/XObject/Subtype/Image/ImageMask true/Width 8/Height 8/BitsPerComponent 1>>", bytes(8))
        m.add("pat", *small).write("far.pdf")
        r = redact(f"far places: {name} with a small pattern", "far.pdf", "far.out.pdf", "--area", "1:0,380,612,420", status=6)
        check(f"far places: {name} with a small pattern: told", b"drawn too often to be cut" in r.stderr, r.stderr[-300:])
        m.add("pat", small[0], b"0.5 g 3 3 9 9 re f").write("far.pdf")
        redact(f"far places: {name} with a small pattern without letters", "far.pdf", "far.out.pdf", "--area", "1:0,380,612,420")
    # a matrix can make a stroke wider one way than the other
    m = page_doc(f"q {stroke}1 0 0 30 0 0 cm 12 w 50 13 m 500 13 l S Q ", resources="/Pattern<</P {pat}>>")
    m.add("pat", *small).write("far.pdf")
    redact("far places: a stroke that a matrix makes wide, with a small pattern", "far.pdf", "far.out.pdf", "--area", "1:0,260,612,290")
    hunt("far places: a stroke that a matrix makes wide, with a small pattern", "far.out.pdf", A[:1])
    # a frame around an area does not reach into it
    for name, path in {"a box": "40 40 500 700 re S", "three sides": "40 40 m 540 40 l 540 740 l 40 740 l S", "four sides": "40 40 m 540 40 l 540 740 l 40 740 l s", "a fill and a frame": "1 g 40 40 500 700 re B"}.items():
        m = page_doc(f"q /Pattern CS /P SCN 6 w {path} Q ", resources="/Pattern<</P {pat}>>")
        m.add("pat", small[0], b"0.5 g 3 3 9 9 re f").write("far.pdf")
        redact(f"far places: {name} with a small pattern", "far.pdf", "far.out.pdf", "--area", "1:250,350,350,450")
        check(f"far places: {name} with a small pattern stays around an area", b"/pattern cs" in bytes_of("far.out.pdf"))
        redact(f"far places: {name} with a small pattern", "far.pdf", "far.out.pdf", "--area", "1:30,350,350,450")
        check(f"far places: {name} with a small pattern goes where it is reached", b"/pattern cs" not in bytes_of("far.out.pdf"))
    # a cell that is a little lower than the page: a strip of the next tile is seen at the edge, and what an area covers below the page is not on it
    for area, left in (("1:0,500,9999,9999", 0), ("1:0,793,9999,9999", 1), ("1:0,500,612,792", 0), ("1:0,10,612,60", 1)):
        m = page_doc("q /Pattern cs /P scn 0 0 612 792 re f Q ", resources="/Pattern<</P {pat}>>")
        m.add("pat", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 790.9]/XStep 612/YStep 790.9/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 20 100 Td ({A[0]}) Tj 0 500 Td (High words) Tj ET".encode()).write("far.pdf")
        redact(f"far places: a cell lower than the page, {area}", "far.pdf", "far.out.pdf", "--area", area)
        now = bytes_of("far.out.pdf")
        check(f"far places: a cell lower than the page, {area}: the words above it stay", b"high words" in now)
        check(f"far places: a cell lower than the page, {area}: the name", (A[0].lower().encode() in now) == bool(left))
    # what the page shows of no tile goes too, where an area meets it
    m = page_doc("q /Pattern cs /P scn 0 0 612 792 re f Q ", resources="/Pattern<</P {pat}>>")
    m.add("pat", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 -900 612 792]/XStep 612/YStep 1692/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 20 -300 Td ({A[0]}) Tj 0 900 Td (High words) Tj ET".encode()).write("far.pdf")
    redact("far places: a name below the page in a pattern", "far.pdf", "far.out.pdf", "--area", "1:0,500,9999,9999")
    hunt("far places: a name below the page in a pattern", "far.out.pdf", A[:1])
    check("far places: a name below the page in a pattern: the words on it stay", b"high words" in bytes_of("far.out.pdf"))
    # a pattern in another one, of which the area meets a tile that nobody sees: the word is seen far from it, and stays
    for name, inner, outer, band, where, area, status in (("a tile below the cell around it", (612, 396, 374), (612, 792, 138, -236), "0 396 612 237.6", (162, 89), "1:0,105,99999,305", 0), ("more tiles than can be cut", (300, 200, 0), (612, 396, 0, 662), "0 198 612 118.8", (28, 82), "1:0,4,612,64", 0)):
        title = f"far places: {name}"
        m = page_doc("q /Pattern cs /P scn 0 0 612 792 re f Q ", resources="/Pattern<</P {outer}>>")
        m.add("outer", f"<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 {outer[0]} {outer[1]}]/XStep {outer[0]}/YStep {outer[1]}/Matrix[1 0 0 1 {outer[2]} {outer[3]}]/Resources<</Pattern<</P {{inner}}>>>>>>", f"/Pattern cs /P scn {band} re f".encode())
        m.add("inner", f"<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 {inner[0]} {inner[1]}]/XStep {inner[0]}/YStep {inner[1]}/Matrix[1 0 0 1 0 {inner[2]}]/Resources<</Font<</H {{helv}}>>>>>>", f"BT /H 10 Tf {where[0]} {where[1]} Td (Vexmoor) Tj ET".encode()).write("far.pdf")
        redact(title, "far.pdf", "far.out.pdf", "--area", area, status=status)
        check(f"{title}: the word far from the area stays", b"vexmoor" in bytes_of("far.out.pdf"))
    # a letter whose ink reaches far beyond its width paints the tile under the area, and another tile shows the name too
    for name, paint in {"a letter": "BT /W 900 Tf 100 10 Td (M) Tj ET", "a stroke with a point": "60 w 306 300 m 290 395 l 274 300 l S"}.items():
        m = page_doc("/Pattern cs /P scn 0 0 612 792 re f ", resources="/Pattern<</P {outer}>>")
        m.add("outer", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 612/YStep 792/Resources<</Pattern<</I {inner}>>/Font<</W {wide}>>>>>>", f"/Pattern cs /I scn /Pattern CS /I SCN 0 0 612 380 re f {paint}".replace("0 0 612 380 re f ", "" if "W" in paint else "0 0 9 9 re f ").encode() + b" 0 400 612 300 re f")
        m.add("wide", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold/Encoding/WinAnsiEncoding/FirstChar 77/LastChar 77/Widths[80]>>")
        m.add("inner", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 396]/XStep 612/YStep 396/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 300 150 Td ({A[0]}) Tj ET".encode()).write("far.pdf")
        redact(f"far places: {name} paints the tile under an area", "far.pdf", "far.out.pdf", "--area", "1:200,612,612,662")
        hunt(f"far places: {name} paints the tile under an area", "far.out.pdf", A[:1])
    # hundreds of small areas over a pattern with words, and more patterns in a pattern than are cut
    words = "".join(f"BT /H 6 Tf 40 {780 - 12 * k} Td (Line {k} of the notes that nobody asked for) Tj 260 0 Td (and what they say on the right, nobody asked for) Tj ET " for k in range(60))
    m = page_doc("/Pattern cs /P scn 0 0 612 792 re f ", resources="/Pattern<</P {pat}>>")
    m.add("pat", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 612/YStep 792/Resources<</Font<</H {helv}>>>>>>", words.encode()).write("far.pdf")
    redact("far places: 900 areas", "far.pdf", "far.out.pdf", *(w for k in range(900) for w in ("--area", f"1:{300 + k % 30 * 9},{k // 30 * 12 + 14},{307 + k % 30 * 9},{k // 30 * 12 + 17}")))
    check("far places: 900 areas: the words beside them stay", bytes_of("far.out.pdf").count(b"nobody asked for") >= 120)
    # letters that are painted with such a pattern, all over the page
    m = page_doc("/Pattern cs /P scn " + "".join(f"BT /H 20 Tf {30 + k % 22 * 26} {760 - k // 22 * 46} Td (X) Tj ET " for k in range(352)), resources="/Pattern<</P {pat}>>")
    m.add("pat", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 612/YStep 792/Resources<</Font<</H {helv}>>>>>>", words.encode()).write("far.pdf")
    redact("far places: letters with a pattern under 100 areas", "far.pdf", "far.out.pdf", *(w for k in range(100) for w in ("--area", f"1:{300 + k % 10 * 20},{k // 10 * 24 + 14},{307 + k % 10 * 20},{k // 10 * 24 + 17}")))
    check("far places: letters with a pattern under 100 areas: the words beside them stay", bytes_of("far.out.pdf").count(b"nobody asked for") >= 120)
    many = 1100
    m = page_doc("/Pattern cs /P scn 0 0 612 792 re f ", resources="/Pattern<</P {outer}>>")
    m.add("outer", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 612/YStep 792/Resources<</Pattern<<" + "".join(f"/I{k} {{i{k}}}" for k in range(many)) + ">>>>>>", ("/Pattern cs " + "".join(f"/I{k} scn {k % 40 * 15} {k // 40 * 28} 14 27 re f " for k in range(many))).encode())
    for k in range(many):
        m.add(f"i{k}", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 612/YStep 792/Resources<</Font<</H {helv}>>>>>>", f"BT /H 5 Tf {k % 40 * 15} {k // 40 * 28 + 9} Td (w{k}) Tj ET".encode())
    m.write("far.pdf")
    r = redact("far places: more patterns in a pattern than are cut", "far.pdf", "far.out.pdf", "--area", "1:0,0,612,792", status=6)
    check("far places: more patterns in a pattern than are cut: told", b"patterns within patterns" in r.stderr, r.stderr[-300:])
    # tiles that touch each other are four, whatever the matrices make of their sides
    m = page_doc("q /Pattern cs /P scn 0 0 612 792 re f 0 g BT /H 9 Tf 20 20 Td (outside) Tj ET Q ", resources="/Pattern<</P {outer}>>")
    m.add("outer", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 400 500]/XStep 400/YStep 540/Matrix[1.5 0 0 1.5 48 224]/Resources<</Font<</H {helv}>>/Pattern<</P {middle}>>>>>>", b"/Pattern cs /P scn 0 0 400 500 re f 0 g BT /H 9 Tf 20 20 Td (further) Tj ET ")
    m.add("middle", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 396]/XStep 612/YStep 396/Resources<</Font<</H {helv}>>/Pattern<</P {inner}>>>>>>", b"/Pattern cs /P scn 0 0 612 396 re f 0 g BT /H 9 Tf 20 20 Td (within) Tj ET ")
    m.add("inner", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 396]/XStep 612/YStep 396/Matrix[0.5 0 0 0.5 0 0]/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 31 271 Td ({A[0]}) Tj ET".encode()).write("far.pdf")
    r = run("redact", "far.pdf", "-o", "far.out.pdf", "--force", "--area", "1:196,197,606,596")
    check("far places: three patterns in each other: the name goes or is told", r.returncode == 6 or r.returncode == 0 and A[0].lower().encode() not in bytes_of("far.out.pdf"), (r.returncode, r.stderr[-300:]))
    # twelve levels of four patterns that each paint with the four below them: no copy for each way down to the last
    m = page_doc("/Pattern cs /A scn 0 0 612 792 re f ", resources="/Pattern<</A {p0a}>>")
    for k in range(12):
        for v in "abcd":
            inner = f"BT /H 12 Tf 50 60 Td ({A[0]}) Tj ET" if k == 11 else "/Pattern cs /A scn 3 3 150 190 re f /B scn 160 3 150 190 re f /C scn 3 200 150 190 re f /D scn 160 200 150 190 re f "
            m.add(f"p{k}{v}", f"<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 316 396]/XStep 316/YStep 396/Matrix[1 0 0 1 {7 * k + ord(v) - 97} {5 * k}]/Resources<</Font<</H {{helv}}>>/Pattern<<" + ("" if k == 11 else "".join(f"/{u.upper()} {{p{k + 1}{u}}}" for u in "abcd")) + ">>>>>>", inner.encode())
    r = run("redact", m.write("far.pdf"), "-o", "far.out.pdf", "--force", "--area", "1:0,0,300,300", "--max-memory", "400M")
    check("far places: patterns that use each other: ends", r.returncode in (0, 4, 6), (r.returncode, r.stderr[-300:]))
    # the cell around it is much larger than the page, and holds many tiles of which the page shows one
    m = page_doc("/Pattern cs /P scn 0 0 612 792 re f ", resources="/Pattern<</P {outer}>>")
    m.add("outer", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 3000 3000]/XStep 3000/YStep 3000/Resources<</Pattern<</P {inner}>>>>>>", b"/Pattern cs /P scn 0 0 3000 3000 re f")
    m.add("inner", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 612 792]/XStep 612/YStep 792/Resources<</Font<</H {helv}>>>>>>", f"BT /H 12 Tf 60 150 Td ({A[0]}) Tj 0 560 Td (High words) Tj ET".encode()).write("far.pdf")
    redact("far places: a cell much larger than the page", "far.pdf", "far.out.pdf", "--area", "1:50,620,400,660")
    hunt("far places: a cell much larger than the page", "far.out.pdf", A[:1])
    check("far places: a cell much larger than the page: the words beside the area stay", b"high words" in bytes_of("far.out.pdf"))
    # where steps of the numbers are as large as what tells copies from each other
    for power, status in ((9, 0), (12, 0), (15, 6), (16, 6), (17, 6)):
        each = "".join(at(f"{x + d:.3f}", f"{y:.3f}", ch) for x, ch in zip(range(20, 400, 8), "Visit of the day") for d, y in ((0, 80.1), (0.41, 80.67)))
        m = page_doc(line + f"q 1000000000 0 0 1000000000 0 0 cm 1 0 0 1 {10 ** (power - 9)} 0 cm 0.000000001 0 0 0.000000001 0 0 cm {each}Q ")
        r = run("redact", m.write("far.pdf"), "-o", "far.out.pdf", "--force", "--text", A[0], "--text", A[1])
        check(f"far places: 10^{power} points to the right: status {status}", r.returncode == status and (status == 0 or b"immensely far outside the page" in r.stderr), (r.returncode, r.stderr[-300:]))
        hunt(f"far places: 10^{power} points to the right", "far.out.pdf", A)


def samples_of(v):
    """The samples of a picture whose rows are packed as differences."""
    d, w = v.data(), v["Width"]
    out, above = bytearray(), bytes(w)
    for i in range(0, len(d), w + 1):
        kind, row = d[i], bytearray(d[i + 1:i + 1 + w])
        for x in range(w):
            a, b, c = row[x - 1] if x else 0, above[x], above[x - 1] if x else 0
            p = a + b - c
            row[x] = (row[x] + (0, a, b, (a + b) // 2, min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2])[kind]) & 255
        out += row
        above = bytes(row)
    return bytes(out)


def test_names_of_parts():
    """The two names of a person as the names of two inks are told; and so is a new file that is called after somebody who was removed from it."""
    ink = lambda n: f"[/Separation/{n}/DeviceGray<</FunctionType 2/Domain[0 1]/C0[1]/C1[0]/N 1>>]"
    for one, two, status in (("Quillon", "Vexmoor", 6), ("Quillon", "Rare", 0)):
        page_doc("/A cs 1 scn 72 600 20 20 re f /B cs 1 scn 92 600 20 20 re f " + lines_of([(72, 700, "Seen: Quillon Vexmoor today")]), resources=f"/ColorSpace<</A {ink(one)}/B {ink(two)}>>").write("inks.pdf")
        redact(f"names of parts: {one} {two}", "inks.pdf", "inks.out.pdf", "--text", "Quillon Vexmoor", status=status)
    for out, said in (("letter to vexmoor.pdf", 1), ("Quillon_Vexmoor-clean.pdf", 1), ("letter 7.pdf", 0), ("quillon.pdf", 0)):
        r = redact(f"names of parts: {out}", "inks.pdf", out, "--text", "Quillon Vexmoor")
        check(f"names of parts: {out}, said", (b"the name of the new file" in r.stderr) == bool(said) and b"Vexmoor" not in r.stderr, r.stderr)


def test_aslant():
    """Letters that a matrix sets aslant keep their distances when their line is set anew."""
    word = "".join(f"({c})-20" for c in "Rural-Jane Roe Survey 2011")
    for name, matrix in (("upright", "10 0 0 10 300 56"), ("aslant", "10 0 2.1256 10 300 56")):
        page_doc(f"BT /H 1 Tf {matrix} Tm [{word}] TJ ET 80 70 400 .5 re f").write("aslant.pdf")
        redact(f"aslant: {name}", "aslant.pdf", "aslant.out.pdf", "--text", "Jane Roe")
        at = [float(l.split("\t")[1]) for l in run("chars", "aslant.out.pdf").stdout.decode().splitlines() if l.split("\t")[5] in "Survey"]
        check(f"aslant: {name}, distances", len(at) >= 8 and 24 < at[-1] - at[-6] < 27, at)


def test_page_shown_twice():
    """An area on one of two pages that are one object: the other keeps what is there, which is said."""
    m = page_doc(lines_of([(72, 700, "Quillon Vexmoor")]))
    m.bodies["tree"] = ("<</Type/Pages/Count 2/Kids[{page} {page}]>>", None)
    m.write("twice.pdf")
    r = redact("a page shown twice", "twice.pdf", "twice.out.pdf", "--area", "1:60,70,300,110")
    check("a page shown twice, said", b"page 2 shows the same as a page with an area" in r.stderr and run("text", "twice.out.pdf").stdout.count(b"Vexmoor") == 1, r.stderr)
    r = redact("a page shown twice, both", "twice.pdf", "twice.out.pdf", "--area", "1-2:60,70,300,110")
    check("a page shown twice, both, said", b"shows the same" not in r.stderr and b"Vexmoor" not in run("text", "twice.out.pdf").stdout, r.stderr)


def test_heads_of_columns():
    """Two heads that go as one text: the third, in the middle of its column, stays over it, though it shares no edge with what is below."""
    rows = [[(60.4, "Jane"), (91.2, "Roe"), (127.3, "Value")]] + [[(58.2, a), (89.5, b), (122.8, c)] for a, b, c in (("Rory", "NO", "0.0"), ("Sal", "SPX", "787.55"), ("Chi", "CH", "82.0"))]
    page_doc(lines_of([(x, 700 - 32 * k, t) for k, row in enumerate(rows) for x, t in row], 11)).write("heads.pdf")
    redact("heads of columns", "heads.pdf", "heads.out.pdf", "--text", "Jane Roe")
    at = [float(l.split("\t")[1]) for l in run("chars", "heads.out.pdf").stdout.decode().splitlines() if l.split("\t")[5] == "V"]
    check("heads of columns, the third", len(at) == 1 and abs(at[0] - 127.3) < 1, at)


def test_order_of_messages():
    """What asks for a deed stands first; the width of a number says nothing, and that of a name is told with the place and what to do."""
    page_doc(lines_of([(72, 700, "Name"), (72, 685, "Quillon Vexmoor"), (170, 685, "Ward 7"), (72, 640, "SSN"), (72, 625, "536-22-8147"), (140, 625, "Ward 9"), (72, 500, "Dr. Vexmoor saw Quillon.")])).write("order.pdf")
    r = redact("order of messages", "order.pdf", "order.out.pdf", "--text", "Quillon Vexmoor", status=6)
    kinds = [l.split(b": ", 1)[1].split(b"[")[0].split(b":")[0] for l in r.stderr.splitlines() if l.startswith(b"pdfblood: ")]
    check("order of messages", kinds == sorted(kinds, key=[b"error", b"warning", b"note"].index) and kinds[:2] == [b"error", b"warning"], r.stderr)


def test_running_text():
    """That lines of a paragraph still end where they did is said; in a list it is not."""
    words = "was seen on Monday by the doctor on duty who wrote a long letter about it"
    page_doc(f"BT /H 12 Tf 72 700 Td (The patient Jane Roe {words}) Tj 0 -14 Td (and all that came before it {words}) Tj 0 -14 Td (to the town.) Tj ET").write("run.pdf")
    r = redact("running text", "run.pdf", "run.out.pdf", "--text", A[0])
    check("running text: said", b"running text on page 1" in r.stderr, r.stderr)
    page_doc("BT /H 12 Tf 72 700 Td (Jane Roe) Tj 0 -14 Td (Ann Hollow) Tj 0 -14 Td (Carl Other) Tj ET").write("run.pdf")
    r = redact("running text", "run.pdf", "run.out.pdf", "--text", A[0])
    page_doc("".join(f"BT /H 12 Tf {x} {700 - 14 * i} Td ({t}) Tj ET\n" for i, row in enumerate((("Name", "Born", "Town", "Seen"), ("Jane Roe", "04/07/1981", "Dayton", "05/11/2021"), ("Ann Hollow", "05/08/1980", "Tacoma", "05/12/2021"))) for x, t in zip((72, 200, 320, 440), row))).write("run.pdf")
    t = redact("running text", "run.pdf", "run.out.pdf", "--text", A[0])
    check("running text: not for a table", b"in running text" not in t.stderr, t.stderr)
    check("running text: not for a list", b"in running text" not in r.stderr, r.stderr)


def test_overlap():
    """A text that begins inside the end of the one before it, as in a column that is too narrow, is a word by itself."""
    page_doc("BT /H 9 Tf 72 700 Td (BLANCO) Tj 32 0 Td (JANE) Tj 60 0 Td (30) Tj ET").write("over.pdf")
    redact("overlap", "over.pdf", "over.out.pdf", "--text", "Jane")
    data = bytes_of("over.out.pdf")
    check("overlap", b"jane" not in data and b"blanco" in data, data[:600])


def test_nameless():
    """A letter that its font does not name parts words like any other. When something is drawn for it that is said, and a blank is no letter."""
    for lost, status in ((" ", 0), ("D", 6)):
        m = page_doc("", fonts="/S {sub}")
        f = Subset(m, "sub", True)
        shown = f.show("Dear Jane Roe there")
        m.add("content", "<<>>", f"BT /S 12 Tf 72 700 Td {shown} Tj ET".encode())
        f.finish()
        gap = f.letters.index(lost) + 1
        m.add("submap", "<<>>", to_unicode([(i + 1, c) for i, c in enumerate(f.letters) if i + 1 != gap], 4))
        m.write("nameless.pdf")
        r = redact("nameless", "nameless.pdf", "nameless.out.pdf", "--text", A[0], status=status)
        text = run("text", "nameless.out.pdf").stdout.decode()
        check("nameless", "Jane" not in text and "Roe" not in text and "ear" in text and "there" in text, text)
        check("nameless: it is said", (b"cannot be told" in r.stderr) == (status == 6), r.stderr)


def test_ways_of_asking():
    """What cannot be read is told in the same words and with the same status, whatever was asked for: texts, a list, kinds, a profile, finds, or some of them."""
    printed = drawn_font("Maximilian Featherstonehaugh", "987-65-4321")
    names, body = printed.bodies["drawn"][0], printed.bodies["drawn"]
    printed.bodies["drawn"] = (names.replace("/ToUnicode {drawnmap}", ""), body[1])
    printed.write("way-printed.pdf")
    page_doc(f"BT /H 12 Tf 72 500 Td (Seen by nobody else at all, as far as this letter says) Tj ET", fonts="").write("way-plain.pdf")
    scan_page(SCAN).write("way-scan.pdf")
    scan_page(SCAN + "3 Tr BT /H 12 Tf 72 700 Td (Page one of the file) Tj ET").write("way-thin.pdf")
    scan_page(SCAN + "3 Tr " + "".join(f"BT /H 12 Tf 72 {760 - 40 * k} Td (Line {k} of the text under this scan) Tj ET " for k in range(19))).write("way-whole.pdf")
    scan_page("q 60 0 0 60 500 720 cm /Im Do Q BT /H 12 Tf 72 700 Td (A letter with the sign of its sender) Tj ET").write("way-sign.pdf")
    scan_page("q 40 0 0 40 500 720 cm /Im Do Q").write("way-little.pdf")
    # a hyphen at the end of a line that its font calls so
    m = page_doc("", fonts="/S {sub}")
    f = Subset(m, "sub", True)
    shown = f.show("The extra-ordinary paper")
    m.add("content", "<<>>", f"BT /S 12 Tf 72 700 Td {shown} Tj ET".encode())
    f.finish()
    m.add("submap", "<<>>", to_unicode([(i + 1, "\u00ad" if c == "-" else c) for i, c in enumerate(f.letters)], 4))
    m.write("way-hyphen.pdf")
    (WORK / "way.txt").write_text("Vexmoor, Quillon A\n")
    ways = {"a text": ("--text", "Quillon Vexmoor"), "a list": ("--text-file", "way.txt"), "kinds": ("--types", "ssn,name"), "a profile": ("--profile", "hipaa"), "all": ("--profile", "all"), "both": ("--profile", "hipaa", "--text", "Quillon Vexmoor"), "finds": ("--from", "way.json")}
    papers = {"printed": (6, (b"cannot be told", b"most letters on page 1")), "scan": (6, (b"page 1 is a picture without text",)), "thin": (6, (b"on page 1 the text says only a small part",)), "whole": (0, (b"text in pictures cannot be read",)), "sign": (0, (b"text in pictures cannot be read",)), "little": (0, ()), "hyphen": (0, ()), "plain": (0, ())}
    for name, (status, words) in papers.items():
        listed = run("pii", f"way-{name}.pdf", "--json")
        (WORK / "way.json").write_bytes(listed.stdout)
        check(f"ways: {name}, pii alone", listed.returncode == status and (status == 0 or all(w in listed.stderr for w in words)), (listed.returncode, listed.stderr))
        for way, args in ways.items():
            r = redact(f"ways: {name}, {way}", f"way-{name}.pdf", "way.out.pdf", *args, status=status)
            check(f"ways: {name}, {way}, said", all(w in r.stderr for w in words) and (status or b"error[" not in r.stderr), r.stderr)
    # by its place a scan can be redacted, and nothing was searched then
    for args in (("--area", "1:0,0,612,200"), ("--under-boxes",), ("--area", "1:0,0,612,200", "--text", "Nobody")):
        redact(f"ways: a scan, {args[0]}", "way-scan.pdf", "way.out.pdf", *args)


def test_texts_beside_rules():
    """A text that is a part of what a rule finds takes nothing away from it: both go, whatever is asked for together."""
    page_doc(lines_of([(72, 700, "Patient name: Maren Kwasby"), (72, 680, "SSN: 536-22-8147"), (72, 640, "Maren Kwasby came on Monday with Nobody."), (72, 600, "Then Maren Kwasby went, 536 of them.")])).write("mix.pdf")
    for args, gone in ((("--profile", "hipaa", "--text", "Maren"), ("Maren", "Kwasby", "22-8147")), (("--profile", "hipaa", "--text", "Kwasby"), ("Maren", "Kwasby", "22-8147")), (("--types", "name", "--text", "Maren"), ("Maren", "Kwasby")),
                       (("--types", "ssn", "--text", "536"), ("536", "22-8147")), (("--types", "ssn", "--text", "8147", "--everywhere"), ("536-", "22-8147")), (("--profile", "hipaa", "--text", "Maren", "--everywhere"), ("Maren", "Kwasby", "22-8147"))):
        r = redact(f"texts beside rules: {args}", "mix.pdf", "mix.out.pdf", *args)
        left = run("text", "mix.out.pdf").stdout.decode()
        check(f"texts beside rules: {args}, text", not any(g in left for g in gone) and "Nobody" in left, (left, r.stderr))


def test_lists_and_boxes():
    """A list and --under-boxes together, on a form whose fields stand side by side; and once more on what came out."""
    m = page_doc(lines_of([(72, 705, "Name"), (72, 300, "Witness here")]) + "0 g 60 400 200 20 re f", more="/Annots[{a} {b} {c}]", catalog="/AcroForm<</Fields[{a} {b} {c}]/DR<</Font<</H {helv}>>>>>>")
    for name, x, w, text in (("a", 130, 200, "Jane Vexmoor"), ("b", 332, 30, "Jane"), ("c", 364, 90, "Vexmoor")):
        box_field(m, name, x, 700, w, text, more=f"/T({name})/MK<</BG[.8 .8 1]>>")
        body = m.bodies[f"look_{name}"]
        m.bodies[f"look_{name}"] = (body[0], f".8 .8 1 rg 0 0 {w} 20 re f 0 g ".encode() + body[1])
    m.write("both.pdf")
    redact("a list and boxes", "both.pdf", "both.out.pdf", "--text", "Jane Vexmoor", "--under-boxes")
    hunt("a list and boxes", "both.out.pdf", ("Jane Vexmoor",))
    redact("a list and boxes, again", "both.out.pdf", "both.again.pdf", "--text", "Harold Hutchens", "--under-boxes")


def test_table():
    """A table with narrow gaps: a mark for each cell, and what stays stands where it stood, under its own head."""
    heads, places = ("Driver", "Born", "License", "State"), (40, 122, 178, 232)
    rows = (("Ann Bellweather", "05/11/1975", "M98495148", "MO"), ("Carl Ostrowick", "04/18/2001", "N82962714", "AL"))
    for n in (2, 1):
        used = rows[:n]
        content = "".join(f"BT /H 10 Tf {x} {700 - 20 * i} Td ({t}) Tj ET\n" for i, row in enumerate((heads, *used)) for x, t in zip(places, row))
        page_doc(content).write("table.pdf")
        for gone in ((0, 1, 2), (1, 2), (0,), (1,)):
            values = [row[i] for row in used for i in gone]
            (WORK / "values.txt").write_text("\n".join(values))
            redact("table", "table.pdf", "table.out.pdf", "--text-file", "values.txt")
            words = {w["text"]: w["x0"] for w in json.loads(run("words", "table.out.pdf", "--json").stdout)["pages"][0]["words"]}
            for row in (heads, *used):
                for i, t in enumerate(row):
                    if t not in values and " " not in t:
                        check(f"table {n} {gone}: {t} stays under its head", abs(words.get(t, 0) - places[i]) < 0.3, words)
            marks = {tuple(map(float, m)) for m in re.findall(rb"q 0 g ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) re", bytes_of("table.out.pdf"))}
            check(f"table {n} {gone}: a mark for each", len(marks) == len(values) and all(any(abs(m[0] - places[i]) < 0.3 for m in marks) for i in gone), marks)
    # amounts at the right edge of their column: their marks end there and do not say how long they were
    made = []
    for amounts in (("7.50", "12,450.00"), ("981,250.75", "3.10")):
        content = "BT /H 10 Tf 40 700 Td (Paid to) Tj ET\nBT /H 10 Tf %.3f 700 Td (Amount) Tj ET\n" % (300 - helvetica("Amount", 10))
        for i, a in enumerate(amounts):
            content += f"BT /H 10 Tf 40 {680 - 20 * i} Td (Grocer number {i} of the town of here) Tj ET\nBT /H 10 Tf {300 - helvetica(a, 10):.3f} {680 - 20 * i} Td ({a}) Tj ET\n"
        page_doc(content).write("right.pdf")
        redact("table, right", "right.pdf", "right.out.pdf", "--text", amounts[0], "--text", amounts[1])
        made.append((WORK / "right.out.pdf").read_bytes())
    check("table: twins at the right edge", made[0] == made[1])


def test_signs():
    """Signs that touch a value go with it: they would tell its form. Those around a word that has none of them stay."""
    for value, shown, left in (("(212) 555-0147", "(212) 555-0147", ""), ("212-555-0147", "(212) 555-0147", ""), ("+1 212 555 0147", "+1 212 555 0147", ""), ("$1,250.00", "$1,250.00", ""),
                               ("Roe, Jane Q.", "Roe, Jane Q.", ""), ("Jane Roe (deceased)", "Jane Roe (deceased)", ""), ("Jane Roe", "(Jane Roe)", "()"), ("Jane Roe", "Jane Roe.", "."), ("#A-4471", "#A-4471", "")):
        m = page_doc(f"BT /H 12 Tf 72 700 Td (Call: ) Tj ({shown.replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj ( today) Tj ET", catalog="/Outlines {marks}")
        m.add("marks", "<</Type/Outlines/First {mark}/Last {mark}/Count 1>>").add("mark", f"<</Title({'Call ' + shown.replace('(', chr(92) + '(').replace(')', chr(92) + ')')} now)/Parent {{marks}}/Dest[{{page}}/Fit]>>")
        m.write("signs.pdf")
        redact(f"signs {value}", "signs.pdf", "signs.out.pdf", "--text", value)
        text = "".join(run("text", "signs.out.pdf").stdout.decode().split())
        check(f"signs {value} in {shown}", text == f"Call:{left}today", text)
        check(f"signs {value} in a bookmark", f"(call {left[:1]}[redacted]{left[1:] if len(left) > 1 else left if left == '.' else ''} now)".replace(".[", "[").encode() in bytes_of("signs.out.pdf").replace(b"\\", b""), bytes_of("signs.out.pdf")[:1200])
    page_doc("BT /H 12 Tf 72 700 Td (Soc. Sec. #) Tj 0 -20 Td (123-45-6789) Tj ET").write("label.pdf")
    redact("signs: a label", "label.pdf", "label.out.pdf", "--text", A[1])
    check("signs: that of a label stays", "Soc. Sec. #" in run("text", "label.out.pdf").stdout.decode())


def test_other_writings():
    """What the list has in one writing goes from a paper that has it in another, or is told; and what is something else stays."""
    cases = (("1,250.00", ["$1,250", "1,250", "USD 1,250", "1250 USD", "$1250", "1,250.-", "1.250,00", "1 250,00", "1 250 EUR", "1'250.00", "$1,250."], ["11,250.00", "1,250.50", "1,250,000", "A1250", "555-1250", "12-1250-7"], ["1250", "1.250", "1250-1300", "1250.0"]),
             ("$1,250", ["1,250.00", "USD 1250.00", "1.250,00"], ["$12.50", "$1,250.75"], []),
             ("1.250,00 €", ["1250 €", "1.250", "$1,250.00"], ["1.250,50", "250 €"], ["1,250"]),
             ("USD 1,250.75", ["$1,250.75", "1.250,75 EUR"], ["$1,250.00", "1250"], []),
             ("$50.00", ["$50", "50.00", "50 USD"], ["50", "50%", "$50.50", "50 $60"], []),
             ("1250", ["1250"], ["$1,250.00"], []),
             ("MRN 44-17-22", ["441722", "44 17 22", "MRN: 441722"], ["44-17-23", "44-17"], []),
             ("0044172", ["0044172"], ["0144172"], ["44172"]),
             ("044172209", ["4417 2209", "4417-2209", "44172209"], ["4417 2208", "44 | 172209"], []),
             ("0441722", ["0441722"], ["441 722"], ["441722"]),
             ("0044172\n44172", ["0044172", "44172"], ["0144172"], []),
             ("910.5550134", ["910-5550134", "910 555 0134"], ["910.55501"], []),
             ("44172", ["0044172"], ["1044172"], []),
             ("24-cv-01234", ["24-CV-1234", "2024-cv-01234", "1:24-cv-01234"], ["23-cv-01234", "24-cr-01234"], []),
             ("2024-cv-1234", ["24-cv-01234"], ["2023-cv-1234"], []),
             ("12 Harbor Street", ["12 Harbor St.", "12 HARBOR ST"], ["14 Gull St."], []),
             ("44 Vexmoor Blvd., Apt 4", ["44 Vexmoor Boulevard, Apartment 4"], ["44 Gull Boulevard"], []),
             ("44 N Talmoor Dr, Ste. 7", ["44 North Talmoor Drive, Suite 7"], ["Dr. Miller"], []),
             ("Quillon Vexmoor, 12 Harbor Street, Talmoor", ["12 Harbor St., Talmoor"], ["14 Gull St."], []),
             ("Harborstraße 12", ["Harborstr. 12"], ["Gullstr. 12"], []),
             ("C/ Quillon 12", ["Calle Quillon 12"], ["Calle Gull 14"], []),
             ("P.O. Box 4417", ["POB 4417", "PO Box 4417"], ["Box 4418"], []),
             ("St. Peter", ["St. Peter"], ["Street Pete"], []),
             ("quillon@example.org", ["quillon(at)example.org", "quillon [at] example [dot] org"], ["gull(at)example.org"], []),
             ("https://www.example.org/quillon", ["example.org/quillon", "www.example.org/quillon"], ["example.org/gull"], []),
             ("example.org/quillon", ["https://www.example.org/quillon"], ["https://www.example.org/gull"], []))
    for given, gone, stays, told in cases:
        for some, status in ((gone + stays, 0), (told, 6)):
            if not some:
                continue
            paper([(72, 740 - 30 * i, 11, "see: " + t + " , here") for i, t in enumerate(some)], name="ways.pdf")
            r = redact(f"other writings: {given}", "ways.pdf", "ways.out.pdf", *(a for one in given.split("\n") for a in ("--text", one)), status=status)
            left = [t.removeprefix("see: ").removesuffix(" , here") for t in run("text", "ways.out.pdf").stdout.decode().splitlines() if t.strip()]
            for t in some:
                check(f"other writings: {given} and {t}", (t in left) == (t not in gone), left)
            if told:
                check(f"other writings: {given}, what is said", status == 0 or b"1 amount to remove can still stand" in r.stderr or b"1 day or number to remove can still stand" in r.stderr, r.stderr)
    # a naught in the cell before a number is no zero in front of it
    paper([(72, 700 - 20 * k, 11, t) for k, t in enumerate(("0", "44172 Cr."))] + [(300, 700, 11, "0"), (310, 700, 11, "44172"), (400, 700, 11, "0 44172 Cr.")])
    redact("other writings: a naught beside it", "one.pdf", "one.out.pdf", "--text", "44172")
    left = run("text", "one.out.pdf").stdout.decode()
    check("other writings: a naught beside it, text", "44172" not in left and left.split().count("0") == 3, left)
    # the sign that stays makes no amount of the next number
    paper([(72, 700, 11, "Paid $6.00 6 May, and $1,250 1300 there")])
    redact("other writings: a sign that stays", "one.pdf", "one.out.pdf", "--text", "6.00", "--text", "1,250.00")
    left = run("text", "one.out.pdf").stdout.decode()
    check("other writings: a sign that stays, text", "6 May" in left and "1300" in left and "1,250" not in left and "6.00" not in left, left)


def test_dates():
    """What was judged personal once goes from everywhere, in any spelling; where it may be something else that is said, and an option takes it."""
    lines = ["Date of birth: 04/07/1981", "The card says 04/07/1981.", "It was on April 7, 1981 then", "Statement date: 04/07/1981", "Account number: 63462151699", "Paid from 63462151699 in March"]
    page_doc("\n".join(f"BT /H 12 Tf 72 {740 - 20 * i} Td ({x}) Tj ET" for i, x in enumerate(lines))).write("dates.pdf")
    r = redact("dates", "dates.pdf", "dates.out.pdf", "--types", "birth_date,account")
    text = run("text", "dates.out.pdf").stdout.decode()
    check("dates", text.count("1981") == 1 and "Statement date: 04/07/1981" in text and "63462151699" not in text, text)
    check("dates: what is left is said", b"1 birth_date, on page 1; --everywhere" in r.stderr, r.stderr)
    r = redact("dates everywhere", "dates.pdf", "dates.out.pdf", "--types", "birth_date", "--everywhere")
    check("dates everywhere", "1981" not in run("text", "dates.out.pdf").stdout.decode() and b"--everywhere" not in r.stderr, r.stderr)
    page_doc("BT /H 12 Tf 72 700 Td (Patient: Jane Roethlow) Tj 0 -20 Td (Roethlow came late) Tj ET").write("alone.pdf")
    redact("a surname alone", "alone.pdf", "alone.out.pdf", "--text", "Jane Roethlow", "--everywhere")
    check("a surname alone", "Roethlow" not in run("text", "alone.out.pdf").stdout.decode())
    r = run("redact", "alone.pdf", "--area", "1:1,1,9,9", "--everywhere", "-o", "x.pdf")
    check("everywhere without a value", r.returncode == 2, r.stderr)


def test_long():
    """A text of any length comes along whole, and what stands far in it goes."""
    long = "Lorem ipsum dolor sit. " * 700
    m = page_doc("", more="/Annots[{a}]", catalog="/AcroForm<</Fields[{a}]/DA(/H 0 Tf)/DR<</Font<</H {helv}>>>>>>")
    m.add("a", f"<</Type/Annot/Subtype/Widget/FT/Tx/T(a)/F 2/V({long}{A[0]} at the end)/Rect[72 200 272 220]>>")
    m.write("long.pdf")
    redact("long", "long.pdf", "long.out.pdf", "--text", A[0])
    data = bytes_of("long.out.pdf")
    check("long", data.count(b"lorem ipsum") >= 700 and b"at the end" in data and b"jane" not in data, len(data))


def test_monospace():
    """In a face of one width a blank is as wide as a letter, and parts no columns; and a mark never lies over what stays."""
    lines = ["Age: 99", "Account # 63462151699", "MAC Address: 9D:FE:B6:81:5F:E5", "The end is here"]
    m = page_doc("\n".join(f"BT /C 12 Tf 45 {700 - 20 * i} Td ({t}) Tj ET" for i, t in enumerate(lines)), fonts="/C {cour}")
    m.add("cour", "<</Type/Font/Subtype/Type1/BaseFont/Courier/Encoding/WinAnsiEncoding>>")
    m.write("mono.pdf")
    redact("monospace", "mono.pdf", "mono.out.pdf", "--text", "99", "--text", "63462151699", "--text", "9D:FE:B6:81:5F:E5")
    marks = sorted({tuple(map(float, m)) for m in re.findall(rb"q 0 g ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) re", bytes_of("mono.out.pdf"))}, key=lambda m: -m[1])
    ends = [45 + 7.2 * len(t) for t in ("Age: ", "Account # ", "MAC Address: ")]
    check("monospace", len(marks) == 3 and all(abs(m[0] - e) < 0.5 for m, e in zip(marks, ends)), (marks, ends))
    page_doc("BT /H 36 Tf 50 700 Td [(ce)-139(va)-139(vous)-139(permettre)-139(de)] TJ ET").write("narrow.pdf")
    redact("narrow blanks", "narrow.pdf", "narrow.out.pdf", "--text", "permettre")
    check("narrow blanks", b"permettre" not in bytes_of("narrow.out.pdf"), "")


def test_mirrored():
    """Letters in a mirror, as on the back of a sheet: the mark lies where they stood."""
    for a, d in ((-12, 12), (12, -12), (-12, -12)):
        page_doc(f"BT /H 1 Tf {a} 0 0 {d} 300 500 Tm (We saw Jane Roe there) Tj ET").write("mirror.pdf")
        redact("mirrored", "mirror.pdf", "mirror.out.pdf", "--text", A[0])
        mark = re.search(rb"q 0 g ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) re", bytes_of("mirror.out.pdf"))
        low, high = (float(mark[2]), float(mark[2]) + float(mark[4])) if mark else (0, 0)
        check(f"mirrored {a} {d}", (high > 508 and low > 497) if d > 0 else (low < 492 and 499 < high < 503), (low, high))


def test_names():
    """A name in the other order goes too, and counts as found; of a surname alone the user is told."""
    page_doc("BT /H 12 Tf 72 700 Td (Roe, Jane) Tj 0 -40 Td (Mr. Roe and Janes Roe) Tj ET").write("names.pdf")
    r = redact("names", "names.pdf", "names.out.pdf", "--text", A[0])
    text = run("text", "names.out.pdf").stdout.decode()
    check("names", "Jane\n" not in text and "Roe," not in text and "Mr. and Janes Roe" in text, text)
    check("names: what is said", b"nowhere" not in r.stderr and b"1 single word" in r.stderr, r.stderr)


def test_area_fields():
    """A box over fields, notes and ticks takes what they hold, drawn or not."""
    m = page_doc("BT /H 12 Tf 72 745 Td (A form) Tj ET", more="/Annots[{a}{b}{c}{d}{e}]", catalog="/AcroForm<</Fields[{a}{b}{c}{e}]/DA(/H 0 Tf)/DR<</Font<</H {helv}>>>>>>")
    box_field(m, "a", 72, 700, 200, "Quentin Zappa", more="/T(a)/DV(Quentin Zappa)")
    box_field(m, "b", 72, 670, 200, "Yolanda Quist", more="/T(b)", drawn=False)
    m.add("c", "<</Type/Annot/Subtype/Widget/FT/Btn/T(c)/V/Yes/AS/Yes/Rect[72 640 92 660]/AP<</N<</Yes {tick}/Off {none}>>>>>>")
    m.add("tick", "<</Type/XObject/Subtype/Form/BBox[0 0 20 20]>>", b"2 2 16 16 re f")
    m.add("none", "<</Type/XObject/Subtype/Form/BBox[0 0 20 20]>>", b"2 2 16 16 re S")
    box_field(m, "d", 72, 610, 200, "Xenia Note", kind="FreeText", key="Contents")
    box_field(m, "e", 72, 500, 200, "Stays here", more="/T(e)")
    m.write("af.pdf")
    redact("area over fields", "af.pdf", "af.out.pdf", "--area", "1:60,60,300,190")
    data = bytes_of("af.out.pdf")
    for word in ("quentin", "zappa", "yolanda", "quist", "xenia", "/v/yes", "/as/yes"):
        check("area over fields", word.encode() not in data, word)
    check("area over fields: the other stays", b"(stays here)" in data)


def test_raised():
    """Raised and lowered letters go along with their line: beside a mark they would tell where the text ended."""
    made = []
    for i, (name, number) in enumerate((A, B)):
        out, x = [], 72
        def text(t, size=12, up=0):
            nonlocal x
            out.append(f"BT /H {size} Tf {x:.3f} {700 + up} Td ({t}) Tj ET")
            x += helvetica(t, size)
        for t, size, up in (("Paid to ", 12, 0), (name, 12, 0), ("12", 7, 5), (" by the bank", 12, 0), ("3", 7, 5), (" of H", 12, 0), ("2", 7, -2), ("O in full", 12, 0)):
            text(t, size, up)
        m = page_doc("\n".join(out))
        m.write("raised.pdf")
        redact("raised", "raised.pdf", f"raised{i}.out.pdf", "--text", name)
        made.append((WORK / f"raised{i}.out.pdf").read_bytes())
        chars = json.loads(run("chars", f"raised{i}.out.pdf", "--json").stdout)["pages"][0]["chars"]
        chars = sorted((c for c in chars if c["text"].strip()), key=lambda c: c["x0"])
        over = [(a["text"], b["text"]) for a, b in zip(chars, chars[1:]) if b["x0"] < a["x1"] - 0.5]
        check("raised: nothing lies over anything", not over, over)
        mark = re.search(rb"q 0 g ([\d.]+) [\d.]+ ([\d.]+) [\d.]+ re", bytes_of(f"raised{i}.out.pdf"))
        check("raised: a mark", mark)
        if mark:
            a, w = float(mark[1]), float(mark[2])
            under = [c["text"] for c in chars if a + 0.5 < (c["x0"] + c["x1"]) / 2 < a + w - 0.5]
            check("raised: nothing lies under the mark", not under, under)
    check("raised: twins", made[0] == made[1])


def test_rules():
    """A raised number that stands before a removed text, rules between cells that hardly leave a gap, and a rule below the row that is drawn in pieces: all stay in their places, and columns do too."""
    name = A[0]
    pieces = "".join(f"{a} 694 {b - a} .7 re f\n" for a, b in zip((40, 80, 130, 200, 300), (80, 130, 200, 300, 400)))
    upright = "".join(f"{x} 694 .7 20 re f\n" for x in (40, 199.6, 300, 400))
    content = f"BT /H 7 Tf 60 705 Td (53) Tj ET\nBT /H 10 Tf {60 + helvetica('53', 7):.3f} 700 Td ({name}) Tj ET\nBT /H 10 Tf 201 700 Td (Paid in May) Tj ET\nBT /H 10 Tf 302 700 Td (all) Tj ET\n"
    page_doc(pieces + upright + content).write("rules.pdf")
    redact("rules", "rules.pdf", "rules.out.pdf", "--text", name)
    out = json.loads(run("chars", "rules.out.pdf", "--json").stdout)["pages"][0]["chars"]
    at = {c["text"]: c["x0"] for c in reversed(out)}
    check("rules: the next cells stay", abs(at["P"] - 201) < 0.3 and abs(at["a"] - 201 - helvetica("P", 10)) < 0.3, at)
    mark = re.search(rb"q 0 g ([\d.]+) [\d.]+ ([\d.]+) [\d.]+ re", bytes_of("rules.out.pdf"))
    check("rules: the mark is not over the number", mark and float(mark[1]) >= at["3"] + helvetica("3", 7) - 0.3, (mark and mark[0], at))
    rules = {tuple(round(float(v), 1) for v in m) for m in re.findall(rb"([\d.]+) 694 ([\d.]+) 0?\.7 re", bytes_of("rules.out.pdf"))}
    check("rules: the pieces of the rule stay", {(40.0, 40.0), (80.0, 50.0), (130.0, 70.0), (200.0, 100.0), (300.0, 100.0)} <= rules, rules)


def test_copies():
    """Letters drawn two or four times to look bold go with all their copies, and the proof reads them between marks too."""
    name = A[0]
    for times in (2, 4):
        for order in ("letter by letter", "word by word"):
            places, x = [], 72
            for c in name + " x":
                places.append((x, c))
                x += helvetica(c, 12) + 0.8
            shifts = [(0.3 * k, 0.2 * (k % 2)) for k in range(times)]
            pairs = [(p, d) for p in places for d in shifts] if order == "letter by letter" else [(p, d) for d in shifts for p in places]
            page_doc("".join(f"BT /H 12 Tf {a + dx:.2f} {600 + dy:.2f} Td ({c}) Tj ET\n" for (a, c), (dx, dy) in pairs)).write("copies.pdf")
            redact(f"copies, {times}, {order}", "copies.pdf", "copies.out.pdf", "--text", name)
            left = [c["text"] for c in json.loads(run("chars", "copies.out.pdf", "--json").stdout)["pages"][0]["chars"] if c["text"].strip()]
            check(f"copies, {times}, {order}: only the rest stays", left == ["x"] * times, left)


def test_crowded_field():
    """A long value whose lines are drawn over each other: letters of other lines that lie over those of the name are no copies of it, and the rest of the value stays as it was."""
    name, line = A[0], "the last letter that reached the town of Dayton was not read"
    value = f"{name} wrote {line}. " * 12
    m = page_doc("", more="/Annots[{field}]", catalog="/AcroForm<</Fields[{field}]/DR<</Font<</H {helv}>>>>/DA(/H 9 Tf 0 g)>>")
    m.add("field", f"<</Type/Annot/Subtype/Widget/FT/Tx/T(notes)/Ff 4096/Rect[72 600 540 640]/P {{page}}/V({value})/DA(/H 9 Tf 0 g)/AP<</N {{look}}>>>>")
    look = "/Tx BMC q BT /H 9 Tf 2 30 Td " + " ".join(f"({name} wrote {line}. ) Tj {0.4 * (i % 3):.1f} -0.8 Td" for i in range(12)) + " ET Q EMC"
    m.add("look", "<</Type/XObject/Subtype/Form/BBox[0 0 468 40]/Resources<</Font<</H {helv}>>>>>>", look.encode())
    m.write("crowded.pdf")
    redact("crowded field", "crowded.pdf", "crowded.out.pdf", "--text", name)
    out = json.loads(run("form", "crowded.out.pdf", "--json").stdout)
    said = json.dumps(out)
    check("crowded field: the rest of the value stays", said.count(line) >= 12, said[:400])


def test_clipped():
    """Another edition of a page that a form's box or a clipping path leaves out: the name goes from it, and no mark lies over what is seen."""
    seen = "The clerk of the town read all of it"
    for how in ("box", "path"):
        for args in ((), ("--keep-places",)):
            m = page_doc(f"BT /H 12 Tf 72 700 Td ({seen}) Tj ET\nq {'72 100 200 50 re W n ' if how == 'path' else ''}/Old Do Q\n", resources="/XObject<</Old {old}>>")
            m.add("old", f"<</Type/XObject/Subtype/Form/BBox[{'72 100 272 150' if how == 'box' else '0 0 612 792'}]/Resources<</Font<</H {{helv}}>>>>>>", f"BT /H 12 Tf 90 700 Td (of {A[0]} and more) Tj ET BT /H 12 Tf 80 120 Td (Figure of {A[0]}) Tj ET".encode())
            m.write("clipped.pdf")
            redact(f"clipped by a {how} {args}", "clipped.pdf", "clipped.out.pdf", "--text", A[0], *args)
            marks = {float(y) for y in re.findall(rb"q 0 g [\d.]+ ([\d.]+) [\d.]+ [\d.]+ re", bytes_of("clipped.out.pdf"))}
            check(f"clipped by a {how} {args}: a mark only where it was seen", len(marks) == 1 and max(marks) < 200, marks)
            check(f"clipped by a {how} {args}: the rest stays", seen.lower().encode() in bytes_of("clipped.out.pdf").lower())


def test_overprint():
    """A text that is too long for its cell and goes on under the next one: each is a line of its own."""
    page_doc(f"BT /H 10 Tf 40 700 Td (Ackermann XXXXXXXXXXXXXXXXXXXXXXXXXXXX) Tj ET\nBT /H 10 Tf 150 700 Td (No. ) Tj ET\nBT /H 10 Tf 170 700 Td ({A[1]}) Tj ET\nBT /H 10 Tf 330 700 Td (55.55) Tj ET\n").write("over.pdf")
    redact("overprint", "over.pdf", "over.out.pdf", "--text", A[1])
    marks = set(re.findall(rb"q 0 g ([\d.]+) [\d.]+ ([\d.]+) [\d.]+ re", bytes_of("over.out.pdf")))
    check("overprint: one mark", len(marks) == 1 and abs(float(next(iter(marks))[0]) - 170) < 3, marks)
    chars = json.loads(run("chars", "over.out.pdf", "--json").stdout)["pages"][0]["chars"]
    check("overprint: the last cell stays", any(c["text"] == "5" and abs(c["x0"] - 330) < 0.3 for c in chars), chars)


def test_kerned():
    """A word that is a part of a longer one which stays, drawn in pieces, is no reason to refuse."""
    page_doc("BT /H 12 Tf 72 700 Td (Mr Rose met ) Tj [(Mr Rose)10(nberg)-250(and)] TJ ET").write("kerned.pdf")
    redact("kerned", "kerned.pdf", "kerned.out.pdf", "--text", "Rose")
    check("kerned: the longer name stays", b"Rosenberg" in run("text", "kerned.out.pdf").stdout, run("text", "kerned.out.pdf").stdout)
    # the same where strings have bytes in them that no text has
    page_doc("BT /H 12 Tf 72 700 Td (Mr Rose met " + "\\001\\002\\003\\004" * 40 + ") Tj [(Mr Rosenberg)-250(and)] TJ ET").write("kerned.pdf")
    redact("kerned, odd bytes", "kerned.pdf", "kerned.out.pdf", "--text", "Rose", status=6)
    check("kerned, odd bytes: the longer name stays", b"Rosenberg" in run("text", "kerned.out.pdf").stdout, run("text", "kerned.out.pdf").stdout)


def test_said():
    """What marks say of their letters (ActualText, Alt, E), in whatever pieces, nested, by name, by the tags, or where no letter is: the letters go, and nothing is said any more."""
    name = "Josefina Roe"
    def span(says, shows="x", key="ActualText"):
        return f"/Span <</{key} ({says})>> BDC ({shows}) Tj EMC "
    start = "BT /H 12 Tf 72 700 Td "
    cases = {
        "letter by letter": start + "".join(span(c) for c in name) + "ET",
        "a ligature": start + "(Jo) Tj " + span("sefi") + "(na Roe) Tj ET",
        "over several letters": start + "(On ) Tj " + span(name, "xyxyx") + "( here) Tj ET",
        "among others": start + span(f"Seen by {name} today", "xyxyxyxyxyxyx") + "ET",
        "nested, outside": start + "/Span <</ActualText (Josefina)>> BDC " + span("q") + span("r", "y") + "EMC ( Roe) Tj ET",
        "nested, inside": start + "/Span <</ActualText (qqqq)>> BDC " + span("Josefina ") + span("Roe", "y") + "EMC ET",
        "over two lines": start + "(Seen ) Tj " + span("Jose-") + "0 -14 Td " + span("fina", "y") + span(" Roe") + "ET",
        "no letters": start + "(See ) Tj /Span <</ActualText (Josefina)>> BDC EMC /Span <</ActualText ( Roe)>> BDC EMC (a) Tj ET",
        "a drawing": "/Span <</ActualText (Josefina Roe)>> BDC 72 700 41 9 re f EMC BT /H 12 Tf 130 700 Td (signed) Tj ET",
        "by name": start + "/Span /P1 BDC (xxx) Tj EMC /Span /P2 BDC (yyy) Tj EMC ET",
        "alternates": start + span("Josefina", "xy", "Alt") + span(" Roe", "y", "E") + "ET",
        "sixteen bits": start + "(Jose) Tj /Span <</ActualText <FEFF00660069>>> BDC (x) Tj EMC (na Roe) Tj ET",
        "by the tags": start + "/Span <</MCID 0>> BDC (xxx) Tj EMC /Span <</MCID 1>> BDC (yyy) Tj EMC ET",
    }
    for how, content in cases.items():
        m = page_doc(content, resources="/Properties<</P1<</ActualText(Josefina)>>/P2<</ActualText( Roe)>>>>", more="/StructParents 0", catalog="/MarkInfo<</Marked true>>/StructTreeRoot {tags}")
        kids = "/K<</S/P/Pg {page}/K[<</S/Span/Pg {page}/ActualText(Josefina)/K 0>><</S/Span/Pg {page}/ActualText( Roe)/K<</Type/MCR/MCID 1/Pg {page}>>>>]>>" if how == "by the tags" else ""
        m.add("tags", f"<</Type/StructTreeRoot{kids}>>")
        m.write("said.pdf")
        r = redact(f"said, {how}", "said.pdf", "said.out.pdf", "--text", name)
        shown = run("text", "said.out.pdf").stdout.decode()
        raw = bytes_of("said.out.pdf").lower()
        check(f"said, {how}: gone", not re.search(r"[xy]|Jo|na Roe", shown) and b"actualtext" not in raw and b"41 9 re" not in raw and b"nowhere" not in r.stderr, (shown, r.stderr))
    page_doc(start + "(SSN: ) Tj " + "".join(span(c) for c in "512-44-7781") + "ET").write("said.pdf")
    finds = json.loads(run("pii", "said.pdf", "--json", "--show").stdout)["findings"]
    check("said: pii reads it", any(f["type"] == "ssn" and f["value"] == "512-44-7781" for f in finds), finds)


def letters_along(text, place, copies=((0, 0),), size=10):
    """Text drawn letter by letter without its blanks, each letter once for each of `copies`; `place` gives the point and the angle for a way along the line."""
    out, way = [], 0
    for c in text:
        w = {"(": 0.333, ")": 0.333, "$": 0.556, "+": 0.584, "/": 0.278, ":": 0.278}[c] * size if c in "()$+/:" else helvetica(c, size)
        x, y, a = place(way + w / 2)
        x, y = x - w / 2 * math.cos(a), y - w / 2 * math.sin(a)
        if c != " ":
            shown = c.replace("(", "\\(").replace(")", "\\)")
            out += [f"BT /H {size} Tf {math.cos(a):.5f} {math.sin(a):.5f} {-math.sin(a):.5f} {math.cos(a):.5f} {x + dx:.3f} {y + dy:.3f} Tm ({shown}) Tj ET" for dx, dy in copies]
        way += w
    return "\n".join(out) + "\n"


def on_line(degrees, x=200, y=400):
    a = math.radians(degrees)
    return lambda way: (x + way * math.cos(a), y + way * math.sin(a), a)


def on_circle(radius):
    return lambda way: (306 - radius * math.cos(way / radius), 400 + radius * math.sin(way / radius), math.pi / 2 - way / radius)


def letters_left(name):
    pages = json.loads(run("chars", "--json", name).stdout)["pages"]
    return "".join(sorted(c["text"] for p in pages for c in p["chars"] if c["text"].strip()))


COPIES = {"halo": ((-0.6, 0), (0.6, 0), (0, -0.6), (0, 0.6), (0, 0)), "wide halo": ((-3, 0), (3, 0), (0, -3), (0, 3), (0, 0)), "halo without a middle": ((0.6, 0), (-0.6, 0)), "shadow": ((0, 0), (0.8, -0.8)),
          "wide shadow": ((2, -2), (0, 0)), "same spot": ((0, 0), (0, 0)), "three times": ((0, 0), (0.3, 0), (0.6, 0))}


def test_letters_drawn_again():
    """`JJaannee`: each letter with its copies, for a halo, a shadow or a bold face. With a letter all of its copies go, and true double letters and figures stay."""
    before, behind = "Room 11 of 100: Anna saw ", ", 1122 more"
    for what, copies in COPIES.items():
        for angle in (0, 20, 45, 90, -30):
            for given, shown in (("Quillon Vexmoor", "Quillon Vexmoor"), ("219-09-9999", "219-09-9999"), ("03/14/1961", "March 14, 1961"), ("910-799-1411", "(910) 799-1411")):
                page_doc(letters_along(before + shown + behind, on_line(angle), copies)).write("again.pdf")
                redact(f"drawn again: {what}, {angle} degrees, {shown}", "again.pdf", "again.out.pdf", "--text", given)
                left = letters_left("again.out.pdf")
                check(f"drawn again: {what}, {angle} degrees, {shown}: letters", left == "".join(sorted((before + behind).replace(" ", "") * len(copies))), left)
    for what in ("halo", "shadow", "same spot"):
        page_doc(letters_along("Sent to Quillon Vexmoor and paid", on_circle(150), COPIES[what])).write("again.pdf")
        redact(f"drawn again: {what}, on a circle", "again.pdf", "again.out.pdf", "--text", "Quillon Vexmoor")
        left = letters_left("again.out.pdf")
        check(f"drawn again: {what}, on a circle: letters", left == "".join(sorted("Senttoandpaid" * len(COPIES[what]))), left)
    # only one word of it, or a whole string over the letters
    for angle in (0, 30):
        line = on_line(angle)
        for word in ("Quillon ", "Vexmoor"):
            first = letters_along("Quillon ", line, COPIES["shadow"] if word == "Quillon " else ((0, 0),))
            page_doc(first + letters_along("Vexmoor", lambda way: line(way + helvetica("Quillon ", 10)), COPIES["shadow"] if word == "Vexmoor" else ((0, 0),))).write("again.pdf")
            redact(f"drawn again: {word}, {angle} degrees", "again.pdf", "again.out.pdf", "--text", "Quillon Vexmoor")
            check(f"drawn again: {word}, {angle} degrees: letters", letters_left("again.out.pdf") == "", letters_left("again.out.pdf"))
    page_doc(letters_along("Quillon Vexmoor", on_line(0), COPIES["halo"]) + "BT /H 10 Tf 200 400 Td (Quillon Vexmoor) Tj ET").write("again.pdf")
    redact("drawn again: a string over it", "again.pdf", "again.out.pdf", "--text", "Quillon Vexmoor")
    check("drawn again: a string over it: letters", letters_left("again.out.pdf") == "", letters_left("again.out.pdf"))
    # `pii` finds and `redact --from` takes the same
    page_doc(letters_along("Dear Quillon Vexmoor here", on_line(20), COPIES["halo"])).write("one.pdf")
    both_ways("drawn again: by a list", ["Quillon Vexmoor"], gone=("Quillon", "QQ"))
    check("drawn again: by finds", letters_left("one.from.pdf") == "".join(sorted("Dearhere" * 5)), letters_left("one.from.pdf"))
    # figures that are two each are no copies
    for angle in (0, 5, 20, 45, 90):
        for text in ("Nr 11223344 there", "Nr 11 22 33 44 there"):
            page_doc(letters_along(text, on_line(angle))).write("again.pdf")
            redact(f"drawn again: {text}, {angle} degrees", "again.pdf", "again.out.pdf", "--text", "1234")
            check(f"drawn again: {text}, {angle} degrees: letters", letters_left("again.out.pdf") == "".join(sorted(text.replace(" ", ""))), letters_left("again.out.pdf"))


def test_along_a_curve():
    """Other writings of a line, letter by letter on circles and slanted lines: letters that stand level among turned ones belong to the same word."""
    for kind, place in (("circle of 60", on_circle(60)), ("circle of 200", on_circle(200)), ("circle of 500", on_circle(500)), ("20 degrees", on_line(20)), ("90 degrees", on_line(90))):
        for given, shown in (("12 Quay Street", "12 Quay St"), ("44172209", "44172209"), ("VX 0044172", "VX 44172"), ("1,250.00", "$1,250.00"), ("03/14/1961", "March 14, 1961"), ("910-799-1411", "+1 910 799 1411")):
            page_doc(letters_along(f"Sent to {shown} and paid", place)).write("curve.pdf")
            redact(f"along a {kind}: {shown}", "curve.pdf", "curve.out.pdf", "--text", given)
            check(f"along a {kind}: {shown}: letters", letters_left("curve.out.pdf") == "".join(sorted("Senttoandpaid" + ("VX" if "VX" in shown else ""))), letters_left("curve.out.pdf"))


def test_climbing_a_little():
    """A line that leans by some degrees, word by word or letter by letter: the name is whole there, and nothing says that a longer one was."""
    for tenths in (*range(40, 60, 2), 946, 952, 1846, 1852, 2746, 2752):
        a = math.radians(tenths / 10)
        for text in ("Dear Quillon Vexmoor and others", "Dear Jane Roe and others"):
            for part in ("words", "letters"):
                out, way = [], 0
                for piece in (text.split(" ") if part == "words" else text):
                    if piece != " ":
                        out.append(f"BT /H 11 Tf {math.cos(a):.5f} {math.sin(a):.5f} {-math.sin(a):.5f} {math.cos(a):.5f} {300 + way * math.cos(a):.3f} {400 + way * math.sin(a):.3f} Tm ({piece}) Tj ET")
                    way += helvetica(piece + (" " if part == "words" else ""), 11)
                page_doc("\n".join(out)).write("climb.pdf")
                name = text[5:-11]
                redact(f"climbing by {tenths / 10} degrees, {part}, {name}", "climb.pdf", "climb.out.pdf", "--text", name)
                check(f"climbing by {tenths / 10} degrees, {part}, {name}: letters", letters_left("climb.out.pdf") == "".join(sorted("Dearandothers")), letters_left("climb.out.pdf"))


def test_zeros_behind_a_label():
    """`44172` for `VX 0044172` is the postal code of others too: without its zeros a number with a label goes only behind that."""
    for given, text, goes in (("Policy VX 0044172", "His VX 44172 there", "44172"), ("Policy VX 0044172", "His VX-44172 there", "44172"), ("Policy VX 0044172", "His VX44172 there", "44172"), ("Policy VX 0044172", "His Policy No. 44172 there", "44172"),
                              ("Policy VX 0044172", "Only 0044172 there", "0044172"), ("Karen Vexmoor, MRN 0044172", "See MRN 44172 there", "44172"), ("0044172\n44172", "Columbus OH 44172 is near", "44172"),
                              ("Policy VX 0044172\n0044172", "His VX 44172 there", "44172"), ("Karen Vexmoor 0441722\nBrisa Talmoor 441722", "Nr 441722 there", "441722"), ("Policy VX 0044172\nClaim 0044172", "See Claim 44172 there", "44172")):
        paper([(72, 700, 11, text)])
        (WORK / "one.txt").write_text(given + "\n")
        redact(f"zeros behind a label: {given!r}, {text}", "one.pdf", "one.out.pdf", "--text-file", "one.txt")
        left = run("text", "one.out.pdf").stdout.decode()
        plain = lambda s: "".join(c for c in s if c.isalnum())
        check(f"zeros behind a label: {given!r}, {text}: text", plain(left) == plain(text.replace(goes, "") if goes else text), left)
    # elsewhere nobody knows, and it is told
    for given in ("Policy VX 0044172", "Claim No. 0044172", "MRN: 0044172", "Karen Vexmoor, Policy VX 0044172", "Karen Vexmoor, MRN 0044172", "0044172", "Karen Vexmoor 0044172", "Karen Vexmoor, 0044172", "Policy VX 0044172\n0044172"):
        paper([(72, 700, 11, "Columbus OH 44172 is near"), (72, 680, 11, "It is $44,172.00 there")])
        both_ways(f"zeros without a label: {given!r}", given.split("\n"), (), ("44172", "$44,172.00"), 6, b"1 day or number to remove can still stand")


def test_what_is_left_refuses_nothing():
    """What the finder leaves by one of its rules is no reason to refuse the file: from seven figures on a number goes without its zeros too, and a longer word is none of the list."""
    for given in ("MRN 004417220", "Karen Vexmoor, MRN 004417220", "Account No. 0044172209", "Policy VX 0044172209", "0044172209"):
        bare = given.split("0", 1)[1].lstrip("0")
        for shown in (f"Chart {bare}", f"Patient {bare} came.", f"MRN of the patient: {bare}", f"Boston, MA {bare}"):
            paper([(72, 700, 11, shown)])
            both_ways(f"left and written: {given}, {shown}", [given], (bare,), (shown.split(bare)[0].strip(),))
            page_doc(f"BT /H 11 Tf 3 Tc 72 700 Td ({shown}) Tj ET").write("one.pdf")
            redact(f"left and written: {given}, {shown}, set apart", "one.pdf", "one.out.pdf", "--text", given)
            check(f"left and written: {given}, {shown}, set apart: text", not set(letters_left("one.out.pdf")) & set("0123456789"), letters_left("one.out.pdf"))
    for given, shown in (("MRN: 00441722", "MRN of the patient: 441722"), ("MRN 0044172", "Chart 44172")):
        paper([(72, 700, 11, shown)])
        both_ways(f"left and told: {given}, {shown}", [given], (), (shown,), 6, b"1 day or number to remove can still stand")
    for given, shown in (("Ana Mart\u00ednez", "Ana Mart\u00ednezes"), ("Ana Mart\u00ednez", "Ana Mart\u00ednezx"), ("Ana Mart\u00ednen", "Ana Mart\u00ednenx"), ("Quillon Vexmoor", "Quillon Vexmoor\u00e9s"), ("Quillon Vexmoor", "Quillon Vexmoor\u00eb")):
        m = page_doc(f"BT /H 11 Tf 72 700 Td ({shown}) Tj ET", more="/Annots[{note}]")
        m.add("note", f"<</Type/Annot/Subtype/Text/Rect[9 9 20 20]/Contents<{('FEFF' + shown.encode('utf-16-be').hex()).upper()}>>>")
        m.write("one.pdf")
        r = run("redact", "one.pdf", "--text", given, "-o", "one.out.pdf", "--force")
        check(f"left and written: {given}, {shown}", r.returncode in (0, 6) and shown in run("text", "one.out.pdf").stdout.decode(), (r.returncode, r.stderr))


def test_numbers_of_others_at_the_end():
    """`06348` at the end of a line is no beginning of `6348123`; and `63481` is it only where something cut it off or the rest stands below."""
    for given in ("6348123", "MRN 6348123", "Karen Vexmoor\t6348123"):
        for lines in ([(72, 700, 11, "Boston, MA 06348")], [(72, 700, 11, "Boston, MA 06348"), (72, 686, 11, "Call us on Monday.")], [(72, 700, 11, "MA 06348"), (300, 700, 11, "closed")], [(72, 700, 11, "Item 0006348")]):
            paper(lines)
            both_ways(f"numbers of others: {given!r}, {lines[0][3]}, {len(lines)}", [given], (), ("6348",))
        paper([(72, 700, 11, "Boston, MA 63481"), (300, 700, 11, "closed")])
        redact(f"numbers of others: {given!r}, five figures", "one.pdf", "one.out.pdf", "--text", given, status=6)
        check(f"numbers of others: {given!r}, five figures: text", "63481" in run("text", "one.out.pdf").stdout.decode())
        paper([(72, 700, 11, "Number 63481"), (72, 686, 11, "23 more")])
        # the beginning goes as a number that is cut, and what may be its end stays and is told
        redact(f"numbers of others: {given!r}, the rest below", "one.pdf", "one.out.pdf", "--text", given, status=6)
        check(f"numbers of others: {given!r}, the rest below: text", "63481" not in run("text", "one.out.pdf").stdout.decode())
    page_doc("q 71 697 32 14 re W n BT /H 11 Tf 72 700 Td (6348123) Tj ET Q").write("one.pdf")
    redact("numbers of others: cut by a clip", "one.pdf", "one.out.pdf", "--text", "6348123")
    check("numbers of others: cut by a clip: text", letters_left("one.out.pdf") == "", letters_left("one.out.pdf"))


def test_telephones_with_an_extension():
    """The number is found without its extension or the word behind it too, and the extension goes with it."""
    for given in ("+1 (910) 555-0134 ext 12", "910-555-0134 x12", "Tel. 910-555-0134 x12", "Karen Vexmoor, 910-555-0134 ext. 12", "910-555-0134 (home)", "910-555-0134 mobile"):
        for shown in ("(910) 555-0134", "910-555-0134", "+1 910 555 0134"):
            for more, stays in (("", ""), (" ext 12", ""), (" x12", ""), (" extension 12", ""), (" ext 13", " ext 13")):
                if more and "12" not in given:
                    continue
                paper([(72, 700, 11, f"Please call {shown}{more} before noon.")])
                redact(f"an extension: {given}, {shown}{more}", "one.pdf", "one.out.pdf", "--text", given)
                left = " ".join(run("text", "one.out.pdf").stdout.decode().split())
                check(f"an extension: {given}, {shown}{more}: text", left == f"Please call{stays} before noon.", left)
    paper([(72, 700, 11, "Llame al 612 34 56 78 hoy.")])
    redact("an extension: of Spain", "one.pdf", "one.out.pdf", "--text", "+34 612 34 56 78 ext. 4")
    check("an extension: of Spain: text", "612" not in run("text", "one.out.pdf").stdout.decode())


def test_groups_like_the_code_of_a_country():
    """`44 20 7946 0018` in cells: `44` can be the code of a country, and goes with the rest as the list has it."""
    for given in ("44 20 7946 0018", "49 151 2345 6789", "45 20 40 60 80", "47 12 34 56 78", "65 6123 4567", "351 21 234 5678", "20 40 60 80 100"):
        groups = given.split()
        for gap in (3, 8, 12, 40):
            at, line = 72.0, []
            for g in groups:
                line.append((at, 700, 10, g))
                at += helvetica(g, 10) + gap
            paper([(72, 740, 10, "Total")] + line)
            both_ways(f"groups like a code: {given}, {gap} points", [given], tuple(groups), ("Total",))
        paper([(72, 740, 10, "Total")] + [(72, 700 - 14 * k, 10, g) for k, g in enumerate(groups)])
        both_ways(f"groups like a code: {given}, below each other", [given], tuple(groups), ("Total",))


def test_initials_beside_a_short_number():
    """An initial with a point and a word are a name on a list, whatever stands beside it."""
    for name in ("S.P.K. Stone", "Dr. S.P.K. Stone", "S.P.K. van Harbor", "S.P.K. Stone Jr.", "J.R.R. Harbor", "D. R. Harbor", "S.P. Stone", "S. Stone", "S P Stone", "J. Church", "Mark Price"):
        plain = name.removeprefix("Dr. ").removesuffix(" Jr.")
        for line in (name, f"{name} 7", f"{name} 441", f"{name} 44172", f"{name} A-441", f"{name} No. 441", f"{name} #441", f"{name} 441-22", f"{name} 2.5", f"{name}, 441", f"441 {name}", f"A-441 {name}", f"#441 {name}", f"No. 441 {name}"):
            paper([(72, 700, 11, f"Signed by {plain} in Boston.")])
            (WORK / "one.txt").write_text(line + "\n")
            redact(f"initials: {line}", "one.pdf", "one.out.pdf", "--text-file", "one.txt")
            left = " ".join(run("text", "one.out.pdf").stdout.decode().split())
            check(f"initials: {line}: text", left == "Signed by in Boston.", left)
    # words that are no name
    for line in ("Grace Period 2015", "Main Street 441"):
        paper([(72, 700, 11, "The grace period ends in Main Street.")])
        (WORK / "one.txt").write_text(line + "\n")
        run("redact", "one.pdf", "--text-file", "one.txt", "-o", "one.out.pdf", "--force")
        check(f"initials: {line}: no name", "grace period" in run("text", "one.out.pdf").stdout.decode())


def test_initials_that_are_nobody():
    """`P.O. Box 4417` on a list is no person called P. O. Box: the same words with another number are of somebody else and stay."""
    others = ("P.O. Box", "PO Box", "P. O. Box", "U.S. Route", "U.S. Highway", "R.R. Box", "R.R.", "R.D. Box", "U.S. Bank", "U.S. Code", "U.S. Army", "U.S. Navy", "U.S. Hwy", "U.S. Census", "U.S. Treasury", "U.S. Patent",
              "U.K. Branch", "U.K. Office", "U.N. Resolution", "E.U. Regulation", "E.U. Directive", "N. Main", "S. Main", "W. Park", "E. Market", "N. Center", "A. Room", "B. Room", "C. Item", "C. Mayor", "C. Real",
              "E. Coli", "H. Pylori", "D. Floor", "A. Table", "B. Lot", "C. Block", "A. Unit", "B. Section", "A. Question", "C. Answer", "B. Step", "A. Total", "C. Page", "A. Form", "B. Chapter", "N. Lake", "S. River",
              "W. Broadway", "E. Front", "A. Class", "B. Grade", "C. Level", "A. Group", "B. Team", "V. Volume", "S. Series", "Apdo.", "Apdo. Correos", "Aptdo. Postal", "C. Postal", "A. Correos", "N. Registro", "P. Obra",
              "S. Social", "C. Calle", "U.S. Dollar", "U.S. Open", "G.I. Bill", "I.Q. Test", "A.B. Test", "X. Ray", "T. Shirt", "D.C. Circuit", "L.A. County", "N.Y. State", "B.C. Ferry", "J.D. Program", "I.D. Card",
              "V.A. File", "N.W. Highway", "E. Building", "S.S. Number", "C.P. Madrid")
    doc = lambda label, other: paper([(72, 700, 11, f"Send it to {label} {other}, Boston")])
    for label in others:
        for own, other in ((4417, 12), (441, 14417), (44172209, 66), (7, 4418)):
            doc(label, other)
            (WORK / "one.txt").write_text(f"{label} {own}\n")
            r = run("redact", "one.pdf", "--text-file", "one.txt", "-o", "one.out.pdf", "--force")
            left = " ".join(run("text", "one.out.pdf").stdout.decode().split())
            check(f"nobody: {label} {own} and {other}", r.returncode in (0, 6) and left == f"Send it to {label} {other}, Boston", (r.returncode, left))
    for line in ("P.O. Box 4417", "P.O. Box 4417, Boston, MA 02139", "Karen Vexmoor, P.O. Box 4417, Boston", "U.S. Route 12", "I.D. Card 4417"):
        words = re.search(r"[A-Z]\.[A-Z]\. \w+", line)[0]
        doc(words, 88)
        # with a town behind it the line can be more, and that is told
        both_ways(f"nobody: {line}", [line], (), (f"{words} 88",), 6 if "Boston" in line else 0)
    # a surname that is a word for a place or a part of something as well can be somebody: told
    for line in ("S. Prado 441", "S. Prado 45", "E. Torre 441", "N. Campo 441", "S. Fuente 441", "J. Ward 441", "D.C. Ward 441", "K.P. Atlanta 441", "D.C. Ward 44172209", "S.E. Day 44172209", "D. Ward 44172209"):
        name = line.rsplit(" ", 1)[0]
        paper([(72, 700, 11, f"Signed by {name} in Boston.")])
        both_ways(f"perhaps somebody: {line}", [line], (), (name,), 6)
    # two initials and a surname are somebody, whatever the word can count, and so is a name with a long number
    for line in ("K.P. Ward 441", "J.R.R. Ward 441", "S.P. Ferry 441", "K.P. Day 45", "K.P. Main 441", "K.P. Ward 44172209"):
        name = line.rsplit(" ", 1)[0]
        surname = name.split()[1]
        paper([(72, 700, 11, f"Signed by {name} in Boston.")])
        both_ways(f"somebody: {line}", [line], (surname,), ("Signed by",))
        paper([(72, 700, 11, f"Dear Mr. {surname}, hello")])
        both_ways(f"somebody: {line}, alone", [line], (), (surname,), 6)
    # and what is a name stays one: with the surname first too
    for line in ("Stone S.P.K. A-441", "Stone S.P.K. 441", "Harbor S.P.K. 441", "Vexmoor S.P. B-7"):
        surname, initials = line.split()[:2]
        paper([(72, 700, 11, f"Signed by {initials} {surname} in Boston.")])
        both_ways(f"surname first: {line}", [line], (surname,), ("Signed by",))
        paper([(72, 700, 11, f"Dear Mr. {surname}, hello")])
        both_ways(f"surname first: {line}, alone", [line], (), (surname,), 6)
    # the number with letters behind a label, as the list has it
    for line, shown in (("Ticket VX-0044172", "VX-0044172"), ("Policy VX-0044172", "VX-0044172"), ("Karen Vexmoor, Policy VX-0044172", "VX-0044172"), ("Karen Vexmoor, Policy VX-0044172", "0044172"), ("Ticket VX-0044172", "0044172")):
        paper([(72, 700, 11, f"see {shown} there")])
        both_ways(f"behind a label: {line}, {shown}", [line], ("0044172",), ("see", "there"))


def test_dense_pages():
    """A small file can hold thousands of names that stand beside, over or under each other and what is drawn: what that takes grows hardly faster than the
    page, or ends with a reason. Counted in the time of the processor; the first of these took nine seconds, with the third power of the letters."""
    name = "Quillon Vexmoor "

    def letters(n, a=1.0, b=0.0, size=1, step=1.0, width=600, lead=1.0):
        x = y = 0.0
        out = [f"BT /H {size} Tf"]
        for i in range(n):
            out.append(f"{a:.4f} {b:.4f} {-b:.4f} {a:.4f} {120 + x * a + y * b if b else 5 + x:.2f} {300 + x * b - y * a if b else 780 - y:.2f} Tm ({name[i % 16]}) Tj")
            x += step
            if x > width:
                x, y = 0.0, y + lead
        return " ".join(out) + " ET "

    def strings(n, beside="", text="Quillon Vexmoor", size=9, step=80, lead=11, width=500):
        x, y, out = 40.0, 750.0, []
        for i in range(n):
            out.append(f"BT /H {size} Tf {x:.2f} {y:.2f} Td ({text}) Tj ET {beside.format(a=x - 2, b=y - 3, c=x + 66, d=y + 4)}")
            x += step
            if x > 40 + width:
                x, y = 40.0, y - lead
                y = 750.0 if y < 30 else y
        return " ".join(out)

    pages = {"close": letters(12000), "slanted": letters(12000, 0.9397, 0.342, width=400), "words of one row": letters(12000, width=1e9), "boxes around": strings(2500, "{a:.2f} {b:.2f} 75 11 re S"), "boxes in one row": strings(2500, "{a:.2f} {b:.2f} 75 11 re S", width=1e9),
             "rules between": strings(2500, "{a:.2f} {b:.2f} m {a:.2f} {d:.2f} l S"), "raised figures in one row": strings(2500, "BT /H 4 Tf {c:.2f} {d:.2f} Td (12) Tj ET", width=1e9), "dots in one row": strings(1200, "", "nobody..........", width=1e9) + "BT /H 9 Tf 10 750 Td (Quillon Vexmoor) Tj ET",
             "tall rules": strings(1500) + " ".join(f"{40 + i * 0.1:.2f} 30 1 740 re f" for i in range(1500)), "small lines": strings(4000, size=1, step=8, lead=1), "in one spot": strings(3000, step=0.05, lead=0), "drawn over": strings(1200, "0 g") + " 30 20 560 760 re f" * 1200}
    for what, content in pages.items():
        page_doc(content).write("dense.pdf")
        (WORK / "dense.out.pdf").unlink(missing_ok=True)
        begun = spent()
        r = run("redact", "dense.pdf", "--text", "Quillon Vexmoor", "-o", "dense.out.pdf", "--force")
        took = spent() - begun
        check(f"dense pages: {what}: time", took < 4 * (4 if os.name == "nt" else 1), took)
        check(f"dense pages: {what}: status", r.returncode in (0, 6) or r.returncode == 4 and b"limit_exceeded" in r.stderr and not (WORK / "dense.out.pdf").exists(), (r.returncode, r.stderr[-300:]))
        if r.returncode in (0, 6):
            check(f"dense pages: {what}: gone", b"Vexmoor" not in run("text", "dense.out.pdf").stdout)
    # more than is spent on one page: it says so, and what needs none of that work goes on
    page_doc(strings(30000, "{a:.2f} {b:.2f} 75 11 re S", width=1e9)).write("dense.pdf")
    (WORK / "dense.out.pdf").unlink(missing_ok=True)
    begun = spent()
    r = run("redact", "dense.pdf", "--text", "Quillon Vexmoor", "-o", "dense.out.pdf", "--force")
    check("dense pages: the limit", r.returncode == 4 and b"limit_exceeded" in r.stderr and b"--keep-places" in r.stderr and not (WORK / "dense.out.pdf").exists(), (r.returncode, r.stderr[-300:]))
    check("dense pages: the limit: time", spent() - begun < 60 * (4 if os.name == "nt" else 1), spent() - begun)
    r = run("redact", "dense.pdf", "--text", "Quillon Vexmoor", "-o", "dense.out.pdf", "--force", "--keep-places")
    check("dense pages: the limit, all in its place", r.returncode in (0, 6) and b"Vexmoor" not in run("text", "dense.out.pdf").stdout, (r.returncode, r.stderr[-300:]))


def test_long_lists():
    """What people do with a list of patients: a table of many pages with a frame around each cell, some names in each row, and plans with thousands of strokes. None
    is refused, only the names go, and it takes some seconds of the processor."""
    name = "Karen Vexmoor"

    def table(rows, cols, names):
        w, h, out = 540 / cols, 720 / rows, []
        for i in range(rows):
            for j in range(cols):
                x, y = 30 + w * j, 40 + h * i
                out.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re S BT /H {min(7, h * .7, w / 7):.2f} Tf {x + 2:.2f} {y + 3:.2f} Td ({name if j < names else f'{i},{j * 7:03}.00'}) Tj ET")
        return " ".join(out)

    def plan(kind, shapes, finds):
        r = random.Random(8)
        at = lambda: f"{r.randrange(10, 600)} {r.randrange(10, 600)}"
        drawn = [f"{at()} m {at()} l {at()} l h S" if kind == "triangles" else f"{20 + 8 * (i % 70)} {20 + 4 * (i // 70 % 185)} 8 4 re S" for i in range(shapes)]
        return " ".join(drawn + [f"BT /H 5 Tf 40 {760 - 12 * i} Td ({(name + ' came with ') * 8}us) Tj ET" for i in range(finds // 8)])

    for what, pages, content, most in (("100 pages", 100, table(70, 12, 4), 12), ("40 pages of small cells", 40, table(120, 30, 2), 14), ("a plan of triangles", 1, plan("triangles", 30000, 480), 7), ("a plan of cells", 1, plan("cells", 30000, 480), 4)):
        m = Maker()
        m.add("root", "<</Type/Catalog/Pages {tree}>>")
        m.add("tree", f"<</Type/Pages/Count {pages}/Kids[{' '.join('{p%d}' % i for i in range(pages))}]>>")
        for i in range(pages):
            m.add(f"p{i}", "<</Type/Page/Parent {tree}/MediaBox[0 0 612 792]/Contents {content}/Resources<</Font<</H {helv}>>>>>>")
        m.add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
        m.add("content", "<<>>", content.encode())
        m.write("long.pdf")
        begun = spent()
        r = run("redact", "long.pdf", "--text", name, "-o", "long.out.pdf", "--force")
        took = spent() - begun
        check(f"long lists: {what}: status", r.returncode == 0, (r.returncode, r.stderr[-300:]))
        check(f"long lists: {what}: time", took < most * (4 if os.name == "nt" else 1), took)
        # all other letters stay, as often as they were
        old, new = (sorted("".join(run("text", f).stdout.decode().replace(name, " ").split())) for f in ("long.pdf", "long.out.pdf"))
        check(f"long lists: {what}: only the names", old == new, (len(old), len(new)))
    # three thousand telephones of one town begin alike, and each is looked for on each page
    phones = [f"(910) 555-{k:04}" for k in range(3000)]
    paper(*([(72 + 130 * (k % 4), 760 - 12 * (k // 4), 8, p) for k, p in enumerate(phones[a:a + 240])] for a in range(0, 3000, 240)))
    (WORK / "one.txt").write_text("\n".join(phones) + "\n")
    begun = spent()
    redact("long lists: telephones", "one.pdf", "one.out.pdf", "--text-file", "one.txt")
    took = spent() - begun
    check("long lists: telephones: time", took < 6 * (4 if os.name == "nt" else 1), took)
    check("long lists: telephones: text", "555" not in run("text", "one.out.pdf").stdout.decode())
    # the beginnings of many alike right at the end of a page
    for last in ("(910)", "(910) 5", "(910) 555", "(910) 555-0", "910555", "9105"):
        paper([(72, 700, 11, "Call us"), (72, 680, 11, last)])
        r = run("redact", "one.pdf", "--text-file", "one.txt", "-o", "one.out.pdf", "--force")
        check(f"long lists: ends with {last}", r.returncode in (0, 6), (r.returncode, r.stderr[-300:]))


def test_lying():
    """A font that says other letters than it shows: the name is found by what its letters look like."""
    rest = "".join(f"BT /H 12 Tf 72 {680 - i * 12} Td (This is a line of the rest of the letter) Tj ET\n" for i in range(40))
    for how, encoding, said, status in (("other letters", "/WinAnsiEncoding", lambda c: chr(33 + c * 7 % 90), 6), ("blanks", "/WinAnsiEncoding", lambda c: " ", 0), ("other glyphs", "<</Type/Encoding/Differences[74/X 97/x 110/y 101/z]>>", None, 4)):
        m = page_doc(f"BT /L 12 Tf 72 700 Td (Seen {A[0]} there) Tj ET\n{rest}", fonts="/L {lying}")
        m.add("lying", f"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding{encoding}{'/ToUnicode {said}' if said else ''}>>")
        if said:
            m.add("said", "<<>>", to_unicode([(c, said(c)) for c in range(32, 127)], 2))
        m.write("lying.pdf")
        (WORK / "lying.out.pdf").unlink(missing_ok=True)
        redact(f"a font that says {how}", "lying.pdf", "lying.out.pdf", "--text", A[0], status=status)
        check(f"a font that says {how}: the name goes", status == 4 or A[0].lower().encode() not in bytes_of("lying.out.pdf").lower())


def test_kept():
    """What has nothing to do with the texts stays: symbols by their names, and layers that begin in one level and end in another."""
    m = page_doc("q /OC /A BDC q 0 0 9 9 re f Q EMC /OC /B BDC Q q 20 0 9 9 re f EMC Q /Pattern cs /P1 scn 0 0 200 200 re f",
                 catalog="/OCProperties<</OCGs[{a}{b}]/D<</OFF[{b}]>>>>", resources="/Properties<</A {a}/B {b}>>/Pattern<</P1 {pat}>>")
    m.add("a", "<</Type/OCG/Name(One)/Usage<</Print<</PrintState/OFF>>>>>>").add("b", "<</Type/OCG/Name(Two)>>")
    m.add("pat", "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 2/BBox[0 0 100 100]/XStep 100/YStep 100/Resources<</Font<</Z <</Type/Font/Subtype/Type1/BaseFont/ZapfDingbats/Encoding<</Differences[1/a109/a110]>>>>>>>>>>",
          b"BT /Z 64 Tf 7 2 Td (\\001\\002) Tj ET")
    m.write("kept.pdf")
    redact("kept", "kept.pdf", "kept.out.pdf", "--text", A[0])
    data = bytes_of("kept.out.pdf")
    check("kept: names of symbols", b"a109" in data and b"a110" in data)
    check("kept: a layer that is not printed", b"printstate" in data, data[:900])
    check("kept: both layers", data.count(b" bdc") >= 2 and data.count(b" bdc") == data.count(b"emc"), re.findall(rb"/oc.{0,20}|emc", data))


def test_text_goes_on():
    """A line drawn inside a text object, which programs do though they may not, does not move the letters behind it."""
    page_doc("BT 1 0 0 1 72 700 Tm /H 20 Tf (Abc ) Tj 72 695 m 300 695 l S (goes on) Tj 0 0 1 rg ( and on) Tj ET").write("on.pdf")
    redact("goes on", "on.pdf", "on.out.pdf", "--text", A[0])
    a, b = (json.loads(run("words", f, "--json").stdout)["pages"][0]["words"] for f in ("on.pdf", "on.out.pdf"))
    check("goes on", len(a) == len(b) and all(abs(x["x0"] - y["x0"]) < 0.01 and abs(x["top"] - y["top"]) < 0.01 for x, y in zip(a, b)), (a, b))


def test_options():
    plain_lines(*A).write("o.pdf")
    redact("keep-last", "o.pdf", "o1.pdf", "--text", A[1], "--keep-last", "4")
    text = run("text", "o1.pdf").stdout.decode()
    check("keep-last", "6789" in text and "45-6789" not in text and "123" not in text, text)
    redact("label", "o.pdf", "o2.pdf", "--text", A[0], "--mark", "label", "--text", A[1])
    text = run("text", "o2.pdf").stdout.decode()
    check("label", text.count("[REDACTED]") >= 7, text)
    redact("word", "o.pdf", "o3.pdf", "--text", A[0], "--mark", "NAME")
    check("word", "Dear [NAME] , thank" in run("text", "o3.pdf").stdout.decode().replace("[NAME],", "[NAME] ,"), run("text", "o3.pdf").stdout)
    r = redact("places", "o.pdf", "o4.pdf", "--text", A[0], "--keep-places")
    check("places: it says what the gap tells", b"gaps tell how wide" in r.stderr, r.stderr)
    before, after = (json.loads(run("words", f, "--json").stdout) for f in ("o.pdf", "o4.pdf"))
    words = lambda d: [(w["text"], w["x0"], w["top"]) for p in d["pages"] for w in p["words"]]
    near = lambda w, others: any(w[0] == o[0] and abs(w[1] - o[1]) < 0.03 and abs(w[2] - o[2]) < 0.03 for o in others)
    moved = [w for w in words(after) if w[0] != "," and not near(w, words(before))]
    check("places: all else stays where it was", not moved, moved)
    r = run("redact", "o.pdf", "--text", A[0], "--dry-run")
    check("dry run", r.returncode == 0 and b"nothing was written" in r.stdout and b"page 1: " in r.stdout, r.stdout)
    r = run("redact", "o.pdf", "--text", A[0], "-o", "o5.pdf", "--json", "--force")
    d = json.loads(r.stdout)
    check("json", d["pages"] == 1 and d["marks"] == d["marked_pages"][0]["marks"] and d["output"] == "o5.pdf" and A[0].encode() not in r.stdout, r.stdout)
    r = redact("not there", "o.pdf", "o6.pdf", "--text", "Nobody Atall", "--text", A[0])
    check("not there", b"1 text of 2 to remove was found nowhere: number 1" in r.stderr and b"Nobody" not in r.stderr, r.stderr)
    r = redact("standard input", "o.pdf", "o7.pdf", "--text-file", "-") if False else run("redact", "o.pdf", "--text-file", "-", "-o", "o7.pdf", "--force", stdin="\n".join(A).encode())
    check("standard input", r.returncode == 0 and (WORK / "o7.pdf").exists(), r.stderr)
    for args, words in ([["o.pdf", "-o", "z.pdf"], b"nothing to remove"], [["o.pdf", "--text", "x"], b"-o FILE"], [["o.pdf", "--text", "--", "-o", "z.pdf"], b"needs"],
                        [["o.pdf", "--text", "...", "-o", "z.pdf"], b"no letters"], [["o.pdf", f"--txet={A[0]}", "-o", "z.pdf"], b"unknown option --txet"]):
        r = run("redact", *args)
        check(f"usage {args[1:3]}", r.returncode == 2 and not (WORK / "z.pdf").exists() and A[0].encode() not in r.stderr, r.stderr)
    before = (WORK / "o.pdf").read_bytes()
    r = run("redact", "o.pdf", "--text", A[0], "-o", "o.pdf", "--force")
    check("the original is never changed", r.returncode == 2 and (WORK / "o.pdf").read_bytes() == before, r.stderr)
    check("the same file twice", (WORK / "o5.pdf").read_bytes() == (redact("again", "o.pdf", "o8.pdf", "--text", A[0]) and (WORK / "o8.pdf").read_bytes()))


def test_finds():
    """Personal data by its kind, and from a list that `pii` made."""
    m = page_doc(f"BT /H 12 Tf 72 700 Td (Patient: {A[0]}   SSN: {A[1]}) Tj 0 -20 Td (Card 4111 1111 1111 1111, call \\(555\\) 867-5309.) Tj ET")
    m.write("f.pdf")
    redact("types", "f.pdf", "f1.pdf", "--types", "ssn,card", "--mark", "label")
    text = run("text", "f1.pdf").stdout.decode()
    check("types", "[SSN]" in text and "[CARD]" in text and "867-5309" in text and "6789" not in text and "1111" not in text, text)
    finds = run("pii", "f.pdf", "--json").stdout
    check("the list hides values", A[1].encode() not in finds)
    (WORK / "finds.json").write_bytes(finds)
    redact("from", "f.pdf", "f2.pdf", "--from", "finds.json")
    hunt("from", "f2.pdf", A)
    # one is left out by hand
    d = json.loads(finds)
    d["findings"] = [f for f in d["findings"] if f["type"] != "ssn"]
    (WORK / "finds.json").write_text(json.dumps(d))
    redact("from less", "f.pdf", "f3.pdf", "--from", "finds.json")
    text = run("text", "f3.pdf").stdout.decode()
    check("from less", A[1] in text and "1111" not in text, text)
    (WORK / "none.json").write_text(json.dumps({**d, "findings": []}))
    r = redact("from nothing", "f.pdf", "f6.pdf", "--from", "none.json")
    check("from nothing", b"names nothing" in r.stderr, r.stderr)
    (WORK / "none.json").write_text(json.dumps(d)[:-1] + ', "findings": []}')
    r = run("redact", "f.pdf", "--from", "none.json", "-o", "f6.pdf", "--force")
    check("from two lists", r.returncode == 2 and b"twice" in r.stderr, r.stderr)
    r = run("redact", "o.pdf", "--from", "finds.json", "-o", "f4.pdf")
    check("a list of another file", r.returncode == 2 and b"another file" in r.stderr, r.stderr)
    redact("court", "f.pdf", "f5.pdf", "--profile", "court")
    text = run("text", "f5.pdf").stdout.decode()
    check("court keeps four figures", "6789" in text and "45-6789" not in text, text)


def prepare():
    plain_lines(*A).write("o.pdf")


if __name__ == "__main__":
    groups = [name for name in globals() if name.startswith("test_")]
    # the longest first
    groups.sort(key=lambda g: g not in LONG)
    sys.exit(main("redact_test", "redact", groups, "test_"))
