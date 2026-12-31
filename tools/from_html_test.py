#!/usr/bin/env python3
"""Fonts, text and pictures in what `pdfblood from-html` writes: small pages made here, and what must be in the PDF.

  python3 -I tools/from_html_test.py [--binary ./pdfblood]
"""

import argparse
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import html_fuzz
from cff2_font import font_of, operand, tables_of, with_cff2

ROOT = pathlib.Path(__file__).resolve().parent.parent
FAILED = []


def plain(pdf: bytes) -> list[bytes]:
    """The streams of a PDF, unpacked."""
    out = []
    for m in re.finditer(rb"stream\r?\n", pdf):
        end = pdf.find(b"endstream", m.end())
        data = pdf[m.end() : end]
        try:
            out.append(zlib.decompressobj().decompress(data))
        except zlib.error:
            out.append(data)
    return out


def glyph_in(cmap: bytes, char: str) -> int:
    for k in range(struct.unpack(">H", cmap[2:4])[0]):
        sub = cmap[struct.unpack(">I", cmap[8 + 8 * k:12 + 8 * k])[0]:]
        if sub[:2] == b"\0\4":
            break
    count = struct.unpack(">H", sub[6:8])[0] // 2
    ends, starts, deltas, offsets = (struct.unpack(f">{count}H", sub[at:at + 2 * count]) for at in (14, 16 + 2 * count, 16 + 4 * count, 16 + 6 * count))
    k = next(k for k in range(count) if ends[k] >= ord(char))
    if not offsets[k]:
        return (ord(char) + deltas[k]) & 0xFFFF
    at = 16 + 6 * count + 2 * k + offsets[k] + 2 * (ord(char) - starts[k])
    return struct.unpack(">H", sub[at:at + 2])[0]


def layered(font: bytes) -> bytes:
    """A font whose W is two other glyphs in red and blue: the tables COLR and CPAL, added to one without colours."""
    tables = tables_of(font)
    W, e, i = (glyph_in(tables[b"cmap"], c) for c in "Wei")
    tables[b"COLR"] = struct.pack(">HHIIH", 0, 1, 14, 20, 2) + struct.pack(">HHH", W, 0, 2) + struct.pack(">HHHH", e, 0, i, 1)
    tables[b"CPAL"] = struct.pack(">HHHHIH", 0, 2, 1, 2, 14, 0) + bytes((0, 0, 255, 255, 255, 0, 0, 255))
    return font_of(tables)


def older(font: bytes) -> bytes:
    """A font as they were before OpenType: W and e are kerned by the table `kern`, and nothing says where marks go. The letter of a Thai
    word is its W, both marks are its e, and no width is a whole number of thousandths of the size."""
    tables = {name: data for name, data in tables_of(font).items() if name not in (b"GDEF", b"GPOS", b"GSUB")}
    W, e = (glyph_in(tables[b"cmap"], c) for c in "We")
    tables[b"kern"] = struct.pack(">HH", 0, 1) + struct.pack(">HHHHHHH", 0, 20, 1, 1, 6, 0, 0) + struct.pack(">HHh", W, e, -301)
    # a table of the format 12, one group for each character
    groups = b"".join(struct.pack(">III", c, c, g) for c, g in ((ord("W"), W), (ord("e"), e), (0x0E17, W), (0x0E35, e), (0x0E48, e)))
    tables[b"cmap"] = struct.pack(">HHHHI", 0, 1, 3, 10, 12) + struct.pack(">HHIII", 12, 0, 16 + len(groups), 0, len(groups) // 12) + groups
    tables[b"head"] = tables[b"head"][:18] + struct.pack(">H", 1023) + tables[b"head"][20:]
    return font_of(tables)


def joining(font: bytes, char: str, like: str, joins: bool) -> bytes:
    """The font with one more character, a letter that joins, drawn as another one; with `joins` it has a form for the start of a word."""
    tables = tables_of(font)
    glyph = glyph_in(tables[b"cmap"], like)
    tables[b"cmap"] = struct.pack(">HHHHI", 0, 1, 3, 10, 12) + struct.pack(">HHIIIIII", 12, 0, 28, 0, 1, ord(char), ord(char), glyph)
    del tables[b"GSUB"]
    if joins:
        scripts = struct.pack(">H4sHHHHHH", 1, b"arab", 8, 4, 0, 0, 0xFFFF, 1) + struct.pack(">H", 0)
        features = struct.pack(">H4sHHHH", 1, b"init", 8, 0, 1, 0)
        lookups = struct.pack(">HHHHHH", 1, 4, 1, 0, 1, 8) + struct.pack(">HHhHHH", 1, 6, 0, 1, 1, glyph)
        tables[b"GSUB"] = struct.pack(">HHHHH", 1, 0, 10, 10 + len(scripts), 10 + len(scripts) + len(features)) + scripts + features + lookups
    return font_of(tables)


def called(font: bytes, family: str, chars: str) -> bytes:
    """The font under another name, in which each of `chars` is drawn as an e."""
    tables = tables_of(font)
    glyph = glyph_in(tables[b"cmap"], "e")
    groups = b"".join(struct.pack(">III", ord(c), ord(c), glyph) for c in sorted(chars))
    tables[b"cmap"] = struct.pack(">HHHHI", 0, 1, 3, 10, 12) + struct.pack(">HHIII", 12, 0, 16 + len(groups), 0, len(chars)) + groups
    words = [family, "Regular", family, family.replace(" ", "")]
    texts = [w.encode("utf-16-be") for w in words]
    records = b"".join(struct.pack(">6H", 3, 1, 0x409, n, len(t), sum(map(len, texts[:i]))) for i, (n, t) in enumerate(zip((1, 2, 4, 6), texts)))
    tables[b"name"] = struct.pack(">HHH", 0, 4, 6 + len(records)) + records + b"".join(texts)
    return font_of(tables)


def large(font: bytes) -> bytes:
    """The font in a file so large that only the parts in use are read. Its variations stand far from all that is read when it is opened."""
    tables = tables_of(font)
    tables[b"glyf"] += b"\0" * 5_000_000
    tables[b"gvar"] += b"\0" * 200_000
    return font_of(tables)


class Page:
    def __init__(self, binary: str, folder: pathlib.Path, html: str, name: str, more: "dict | None" = None):
        self.name = name
        source, target = folder / "page.html", folder / "page.pdf"
        self.binary, self.target = binary, target
        source.write_text("<!doctype html><meta charset=utf-8><title>t</title>" + html, encoding="utf-8")
        run = subprocess.run([binary, "from-html", source, "-o", target, "--force"], capture_output=True, timeout=30, env={**os.environ, **(more or {})})
        self.status, self.said = run.returncode, run.stderr.decode()
        self.raw = target.read_bytes() if target.exists() else b""
        self.streams = plain(self.raw)
        read = subprocess.run([binary, "text", target], capture_output=True, timeout=30)
        self.text = " ".join(read.stdout.decode().split())
        joined = b"\n".join(self.streams)
        self.fonts = sorted({f.decode() for f in re.findall(rb"/Type/Font/Subtype/Type0/BaseFont/[A-Z]{6}\+([^/]+)", joined)})
        self.font_files = [s for s in self.streams if s[:4] in (b"\0\1\0\0", b"\1\0\4\4")]
        self.content = joined

    def places(self) -> list:
        """The characters of the first page, with where they begin and end."""
        read = subprocess.run([self.binary, "chars", "--json", self.target], capture_output=True, timeout=30)
        return [(c["text"], c["x0"], c["x1"]) for c in json.loads(read.stdout)["pages"][0]["chars"]]

    def check(self, what: str, good: bool) -> None:
        if not good:
            FAILED.append(self.name)
            print(f"FAIL {self.name}: {what}\n     text {self.text[:120]!r} fonts {self.fonts} said {self.said[-200:]!r}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", default="./pdfblood.exe" if sys.platform == "win32" else "./pdfblood")
    binary = str(pathlib.Path(parser.parse_args().binary).resolve())
    with tempfile.TemporaryDirectory() as name:
        folder = pathlib.Path(name)
        shutil.copy(ROOT / "tests/fonts/axis.ttf", folder)
        shutil.copy(ROOT / "tests/paint/tile.png", folder)
        face = "@font-face{font-family:'Page Font';src:url(axis.ttf);font-weight:400 700}"

        words = "Μια πρόταση που γεμίζει αρκετές γραμμές ώστε να στοιχιστεί και στις δύο πλευρές, " * 6
        p = Page(binary, folder, f"<style>p{{text-align:justify;width:320px}}</style><p>{words}</p>", "justified text")
        p.check("the text is that of the page", p.text == words.strip())
        rows = re.findall(rb"^<[0-9A-F]{4}><([0-9A-F]*)>$", p.content, re.M)
        p.check("a glyph stands for its own characters only", bool(rows) and max(map(len, rows)) <= 12)

        p = Page(binary, folder, f"<style>{face}body{{font-family:'Page Font'}}</style><p>Weight <b>Weight</b></p>", "axis of weight")
        p.check("regular and bold are two fonts", len(p.font_files) == 2 and p.font_files[0] != p.font_files[1])
        p.check("both from the font of the page", p.fonts == ["PdfbloodTest"])
        p.check("nothing is made bold by a line around it", b"2 Tr" not in p.content)

        (folder / "large.ttf").write_bytes(large((ROOT / "tests/fonts/axis.ttf").read_bytes()))
        small = p.font_files
        p = Page(binary, folder, f"<style>{face.replace('axis', 'large')}body{{font-family:'Page Font'}}</style><p>Weight <b>Weight</b></p>", "axis of weight in a large file")
        p.check("the outlines are those of the same font in a small one", len(small) == 2 and p.font_files == small)

        early = tables_of((ROOT / "tests/fonts/axis.ttf").read_bytes())
        at = early[b"fvar"].index(b"wght")
        early[b"fvar"] = early[b"fvar"][:at + 4] + struct.pack(">3i", 31456, 65536, 209713) + early[b"fvar"][at + 16:]
        (folder / "early.ttf").write_bytes(font_of(early))
        p = Page(binary, folder, "<style>@font-face{font-family:E;src:url(early.ttf)}body{font-family:E}</style><p>Weight", "an axis of weight from 0.48 to 3.2")
        (folder / "fixed.ttf").write_bytes(font_of({name: data for name, data in early.items() if name not in (b"fvar", b"gvar", b"HVAR")}))
        fixed = Page(binary, folder, "<style>@font-face{font-family:E;src:url(fixed.ttf)}body{font-family:E}</style><p>Weight", "the font without its axis")
        p.check("text is as in the font without its axis", len(p.font_files) == 1 and p.font_files == fixed.font_files)

        plain_font = (ROOT / "tests/fonts/axis.ttf").read_bytes()
        beh = "\u0628"
        for name, like, joins in (("apart", "W", False), ("joined", "e", True)):
            (folder / f"{name}.ttf").write_bytes(joining(plain_font, beh, like, joins))
        both = "".join(f"@font-face{{font-family:{name};src:url({name}.ttf)}}" for name in ("apart", "joined"))
        wide = {}
        for names in ("apart,joined", "joined"):
            p = Page(binary, folder, f"<style>{both}p{{font:40px {names}}}</style><p dir=rtl>{beh}{beh}", f"letters that join, in the fonts {names}")
            wide[names] = [round(x1 - x0, 1) for t, x0, x1 in p.places() if t == beh]
            p.check("nothing is said to be missing", p.status == 0 and not p.said)
        p.check("a font that cannot join them is passed over", len(wide["joined"]) == 2 and wide["apart,joined"] == wide["joined"])
        p = Page(binary, folder, f"<style>{both}p{{font:40px apart}}</style><p dir=rtl>{beh}{beh}", "letters that join, and no font for it", {"PDFBLOOD_FONTS": "/nonexistent"})
        p.check("they are written, and the message says so", p.status == 6 and p.text == beh * 2 and "joins the letters of the script Arab" in p.said)

        (folder / "second").mkdir()
        (folder / "second" / "second.ttf").write_bytes(with_cff2(plain_font))
        kind = "@font-face{font-family:Second;src:url(second/second.ttf);font-weight:400 700}body{font-family:Second}"
        for weight, wide in ((400, 300), (550, 400), (700, 500)):
            p = Page(binary, folder, f"<style>{kind}</style><p style='font-weight:{weight}'>Weight", f"outlines of CFF2, weight {weight}")
            box = b"".join(map(operand, (50, 0))) + b"\x15" + b"".join(map(operand, (wide, 0, 0, 500, -wide, 0))) + b"\x05\x0e"
            p.check("the outlines are those of the weight", p.status == 0 and p.text == "Weight" and p.fonts == ["PdfbloodTest"] and len(p.font_files) == 1 and p.font_files[0].count(box) >= 6)
        tables = tables_of(with_cff2(plain_font))
        # the place of the list of parts, behind that of the glyphs in the top dictionary
        tables[b"CFF2"] = tables[b"CFF2"][:12] + bytes(4) + tables[b"CFF2"][16:]
        (folder / "partless.ttf").write_bytes(font_of(tables))
        p = Page(binary, folder, "<style>@font-face{font-family:Partless;src:url(partless.ttf)}body{font-family:Partless}</style><p>Weight", "outlines of CFF2 without the list of parts")
        p.check("the message says that the text is lost", p.status == 6 and "cannot be embedded" in p.said)
        p = Page(binary, folder, "<style>body{font-family:PdfbloodTest}</style><p>Weight", "outlines of CFF2 in a font that is installed", {"PDFBLOOD_FONTS": str(folder / "second")})
        p.check("the font has the text", p.status == 0 and p.text == "Weight" and p.fonts == ["PdfbloodTest"] and len(p.font_files) == 1)

        # each of these has the ideograph; the one of the region of the text is taken
        (folder / "asia").mkdir()
        for file, family, chars in (("msyh", "Microsoft YaHei", "\u7528\u3002"), ("YuGothR", "Yu Gothic", "\u7528\u3002\u3042"), ("msjh", "Microsoft JhengHei", "\u7528\u3002"), ("malgun", "Malgun Gothic", "\u7528\u3002\uac00")):
            (folder / "asia" / f"{file}.ttf").write_bytes(called(plain_font, family, chars))
        for lang, text, font in ((" lang=ja", "\u7528\u3002", "YuGothic"), ("", "\u7528\u3042\u3002", "YuGothic"), (" lang=en", "\u7528\u3042\u3002", "YuGothic"), (" lang=zh-TW", "\u7528\u3002", "MicrosoftJhengHei"), (" lang=zh-Hant-HK", "\u7528\u3002", "MicrosoftJhengHei"),
                                 (" lang=zh", "\u7528\u3002", "MicrosoftYaHei"), ("", "\u7528\u3002", "MicrosoftYaHei"), (" lang=ko", "\u7528\uac00\u3002", "MalgunGothic")):
            p = Page(binary, folder, f"<p{lang}>{text}", f"ideographs{lang or ' and no language'}, {len(text)} signs", {"PDFBLOOD_FONTS": str(folder / "asia")})
            p.check(f"all in {font}", p.status == 0 and p.fonts == [font])

        (folder / "damaged.ttf").write_bytes(plain_font[:40] + bytes(400))
        p = Page(binary, folder, "<style>@font-face{font-family:Damaged;src:url(damaged.ttf)}body{font-family:Damaged}</style><p>Weight", "a damaged font of the page, and plain text")
        p.check("another font has the text, and that is said", p.status == 0 and p.text == "Weight" and "damaged.ttf" in p.said)
        p = Page(binary, folder, "<style>@font-face{font-family:Damaged;src:url(damaged.ttf)}body{font-family:Damaged}</style><p>Weight &#x10fffd;", "a damaged font of the page, and a character that no font has")
        p.check("both are said, and the character is lost", p.status == 6 and "damaged.ttf" in p.said and "no font has the character U+10FFFD" in p.said)

        # -apple-system is a font on macOS alone
        absent = "'No Such Font'" if sys.platform == "darwin" else "-apple-system,BlinkMacSystemFont"
        p = Page(binary, folder, f"<style>{face}:root{{--f:{absent},'Page Font',sans-serif}}body{{font-family:var(--f)}}</style><p>Weight", "family through a variable")
        p.check("names without a font are passed over", p.fonts == ["PdfbloodTest"])

        p = Page(binary, folder, f"<style>{face}body{{font:14px 'Page Font'}}p{{font-size:15px;width:20ch}}h1{{font-size:2ex}}</style><p>Weight</p><h1>Weight</h1>", "lengths that ask for the font")
        p.check("styles that the cascade tried out leave no trace", p.fonts == ["PdfbloodTest"])

        (folder / "older.ttf").write_bytes(older((ROOT / "tests/fonts/axis.ttf").read_bytes()))
        old = "@font-face{font-family:Older;src:url(older.ttf)}p{font:40px Older}"
        p = Page(binary, folder, f"<style>{old}</style><p>We</p><p>W<i style='font-style:normal'>e</i></p><p style='font-kerning:none'>We</p>", "a font with the older table of kerning")
        whole, apart, loose = (x1 for t, _, x1 in p.places() if t == "e")
        p.check("letters are kerned over the ends of elements as inside of one", abs(whole - apart) < 0.02 and loose - whole > 5)
        thai = "\u0e17\u0e35\u0e48" * 6
        p = Page(binary, folder, f"<style>{old}</style><p lang=th>{thai}</p>", "marks that begin at the same place")
        p.check("they are read in their order", p.text.replace(" ", "") == thai)
        p.check("none stands before the one that it follows", all(a[1] <= b[1] for a, b in zip(p.places(), p.places()[1:])))

        (folder / "layers.ttf").write_bytes(layered((ROOT / "tests/fonts/axis.ttf").read_bytes()))
        layers = "@font-face{font-family:Layers;src:url(layers.ttf)}p{font-family:Layers}"
        p = Page(binary, folder, f"<style>{layers}</style><p>e W i</p><p style='text-align:justify;width:90px;font-weight:bold'>W W eWi</p><p dir=rtl>W", "glyphs in layers, as emoji are")
        p.check("each layer has its colour", p.status == 0 and p.content.count(b"1 0 0 rg") >= 5 and p.content.count(b"0 0 1 rg") >= 5)
        p.check("their text is there once", p.text == "e W i W W eWi W")
        # by the operators, as a reader goes through them: where each colour begins, and no text object inside another
        depth, line, moved, colour, places = 0, None, False, None, {}
        for word in re.finditer(rb"\((?:\\.|[^\\)])*\)|/[^\s/\[(<]+|\[|\]TJ|[^\s\[\]()/]+", p.content, re.S):
            t = word[0]
            if t in (b"BT", b"ET"):
                depth += 1 if t == b"BT" else -1
                p.check("text objects do not lie in one another", depth in (0, 1))
            elif t in (b"rg", b"g"):
                colour = p.content[:word.start()].split()[-3:] if t == b"rg" else None
            elif t in (b"Tm", b"Td"):
                x, y = map(float, p.content[:word.start()].split()[-2:])
                line, moved = (x, y) if t == b"Tm" else (round(line[0] + x, 2), round(line[1] - y, 2)), False
            elif t in (b"]TJ", b"Tj"):
                if colour in ([b"1", b"0", b"0"], [b"0", b"0", b"1"]) and not moved:
                    places.setdefault(b" ".join(colour), set()).add(line)
                moved = True
        p.check(f"the layers of a glyph lie on one another: {places}", len(places) == 2 and len(places[b"1 0 0"]) == 5 and places[b"1 0 0"] == places[b"0 0 1"])

        (folder / "a.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10" width="40" height="40"><rect width="10" height="10" fill="#123456"/></svg>')
        p = Page(binary, folder, "<img src=a.svg><img src=a.svg><p>after</p>", "picture in SVG")
        p.check("it is painted, and written once", len(re.findall(rb"\.071 \.204 \.338 rg", p.content)) == 1 and p.status == 0)
        p = Page(binary, folder, "<div style='height:200px;background:url(a.svg)'></div>", "background in SVG")
        p.check("it is painted", b".071 .204 .338 rg" in p.content and b"/PatternType 1" in p.content)

        p = Page(binary, folder, "<svg width=90 height=40><defs><clipPath id=c><circle r=9 cx=9 cy=9 /></clipPath><linearGradient id=g><stop stop-color=#123 /></linearGradient></defs><rect width=20 height=20 fill=url(#g) /><rect width=20 height=20 clip-path=url(#c) /></svg>", "names in an SVG")
        p.check("the second name is found as well as the first", b"W n" in p.content and p.content.count(b" c\n") >= 4)

        p = Page(binary, folder, "<p dir=rtl>שָׁלוֹם 12</p><p>é ế x̂ ﬁ</p>", "marks and ligatures")
        p.check("marks stay with their letters", "x̂" in p.text and "ế" in p.text)

        p = Page(binary, folder, "<p>a <math><mi>t</mi><mo>=</mo><mfrac><mn>12</mn><mn>95</mn></mfrac><annotation>tex</annotation></math>", "formula")
        p.check("its parts are words of their own", all(w in p.text.split() for w in ("t", "=", "12", "95")) and "tex" not in p.text)

        p = Page(binary, folder, "<hr><div style='border:4px inset;color:red'>a</div>", "sunk borders without a colour")
        p.check("they are light grey", p.content.count(b".604 g") >= 2 and p.content.count(b".934 g") >= 2)

        p = Page(binary, folder, "<p dir=rtl lang=ar style='font-size:20px'>الآن نحلم بالتطوير والإذاعة</p>", "ligatures to the left")
        p.check("every letter is there in its order", p.text == "الآن نحلم بالتطوير والإذاعة")

        p = Page(binary, folder, "<style>h2::before{content:'Part '}h1{text-transform:uppercase}</style><h1>a title</h1><h2>of <i>two</i> words</h2>", "bookmarks")
        p.check("they have the words of the headings as shown, without what the style sheet adds", b"/Title(A TITLE)" in p.content and b"/Title(of two words)" in p.content)
        p = Page(binary, folder, "<div style='float:right'><h2>first</h2></div><div style='position:relative'><h2>second</h2></div><h2>third</h2>", "order of bookmarks")
        p.check("that of the document", [t for t in re.findall(rb"/Title\((first|second|third)\)", p.content)] == [b"first", b"second", b"third"])
        p = Page(binary, folder, "<style>@page{margin:20px}body{margin:0}</style><p style='outline:4px solid red'>a", "outline at the edge of the page area")
        p.check("it does not reach into the margin", bool(re.search(rb"20 20 [\d.]+ [\d.]+ re\s*W n", p.content)))

        # e with a dot below and an accent has no character of its own, so the accent is a glyph by itself; so are the marks of Thai
        p = Page(binary, folder, "<p lang=yo>Ẹ̀tọ́ ọmọ</p><p lang=th>ที่นี่ น้ำ</p><p dir=rtl lang=ar>فريقًا نفّذت</p>", "marks that are glyphs")
        empty = {int(c, 16) for c in re.findall(rb"^<([0-9A-F]{4})><>$", p.content, re.M)}
        shown = b"".join(re.findall(rb"/Span<</ActualText\(\)>>BDC\s*\((?:\\\\.|[^\\\\)])*\)", p.content, re.S))
        p.check("every letter and mark is there", all(w in p.text for w in ("Ẹ̀tọ́ ọmọ", "ที่นี่", "فريقًا", "نفّذت")))
        p.check("a glyph without text is marked so", not empty or bool(shown))

        shadows = "<p style='text-shadow:1px 1px 0 red'>plain</p><p style='text-shadow:0 0 3px #000'>blurred <b>bold</b></p><p style='text-shadow:20px 30px 2px #888'>far away</p>"
        p = Page(binary, folder, shadows, "shadows of text")
        readers = {"pdfblood": [binary, "text", "page.pdf"], "pdftotext": ["pdftotext", "-raw", "page.pdf", "-"], "ghostscript": ["gs", "-q", "-dSAFER", "-dNOPAUSE", "-dBATCH", "-sDEVICE=txtwrite", "-o", "-", "page.pdf"],
                   "mutool": ["mutool", "draw", "-q", "-F", "text", "page.pdf"]}
        for name, command in readers.items():
            if shutil.which(command[0]):
                read = subprocess.run(command, capture_output=True, timeout=30, cwd=folder).stdout.decode().split()
                p.check(f"every word is there once for {name}: {read[:12]}", read == ["plain", "blurred", "bold", "far", "away"])
        p.check("they are painted all the same", p.content.count(b" Do") >= 75)

        many = "".join(f"<div style='width:{200 - k}px;height:9px'></div>" for k in range(150))
        p = Page(binary, folder, f"<style>div{{background:conic-gradient(red,blue);border:2px groove}}</style>{many}", "gradients round a point in many boxes")
        p.check(f"their colours are written once: {len(p.raw)} bytes", len(p.raw) < 40_000 and p.status == 0)
        same = "<div style='width:90px;height:30px;box-shadow:0 2px 9px #888;border-radius:6px'></div>" * 20
        p = Page(binary, folder, same, "shadows of boxes that are alike")
        p.check("one picture serves for all", p.raw.count(b"/SMask") <= 1 and p.content.count(b" Do") == 20)

        box = "width:12px;height:12px;background:linear-gradient(45deg,transparent 45%,#000 45%,#000 55%,transparent 55%)"
        for border in ("1px solid #000", "1px dashed #000", "0"):
            p = Page(binary, folder, f"<style>@page{{margin:0}}body{{margin:0}}</style><div style='{box};border:{border}'></div>", f"a stroke in a small box, border {border}")
            p.check("it is no pattern", b"/PatternType 1" not in p.content + p.raw)
            if shutil.which("pdftoppm"):
                for dots in (36, 72, 150):
                    shot = subprocess.run(["pdftoppm", "-r", str(dots), "-gray", "-W", "60", "-H", "60", "page.pdf"], capture_output=True, timeout=30, cwd=folder).stdout
                    dots_seen = shot[-3600:]
                    # from 4 to 10 pixels of the page: inside the box, away from its border
                    first, last = round(4 * dots / 96), round(10 * dots / 96)
                    dark = min(dots_seen[y * 60 + x] for y in range(first, last) for x in range(first, last))
                    p.check(f"it is drawn at {dots} dots to the inch, not {dark}", dark < 190)

        sprite = "<svg{}><symbol id=a viewBox='0 0 9 9'><path fill='#010203' d='M0 0h9v9z'/></symbol><g id=g><path fill='#040506' d='M0 0h9v9z'/></g>" \
                 "<linearGradient id=l><stop stop-color='#070809'/></linearGradient><clipPath id=c><circle r=9 /></clipPath></svg>"
        uses = "<svg><use xlink:href='#a'/></svg><svg><use href='#g'/></svg><svg><rect width=20 height=20 fill='url(#l)'/></svg><svg><rect width=20 height=20 clip-path='url(#c)'/></svg>"
        for name, hidden in (("by style", sprite.format(" style='display:none'")), ("by a parent", "<div style='display:none'>unseen" + sprite.format("") + "</div>"), ("by a class", "<style>.h{display:none}</style>" + sprite.format(" class=h"))):
            p = Page(binary, folder, hidden + "<p>x</p>" + uses, f"symbols of an SVG that is hidden {name}")
            for part, sign in (("symbol", b".004 .008 .012 rg"), ("shape", b".016 .02 .024 rg"), ("gradient", b"/ShadingType|.028 .032 .036"), ("clip", b"W n")):
                p.check(f"its {part} is drawn", bool(re.search(sign.replace(b".", rb"\.") if part != "clip" else sign, p.content)))
            p.check("nothing else of it is", p.text == "x" and p.status == 0)

        (folder / "c.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="60" height="40"><image href="good.png" width="60" height="40"/></svg>')
        p = Page(binary, folder, "<svg width=90 height=40><image href=tile.png width=90 height=40 /></svg>", "picture in an SVG")
        p.check("it is painted", b"/Subtype/Image" in p.content + p.raw and p.status == 0)
        p = Page(binary, folder, "<svg width=90 height=40><image xlink:href=none.png width=90 height=40 /></svg>", "missing picture in an SVG")
        p.check("it is told as lost", p.status == 6 and "none.png" in p.said)
        p = Page(binary, folder, "<img src=c.svg>", "picture that a picture names")
        p.check("it is told as lost", p.status == 6 and "good.png" in p.said)
        p = Page(binary, folder, "<svg width=90 height=40><use href='icons.svg#tick'/></svg>", "drawing in another file")
        p.check("it is told as lost", p.status == 6 and "another file" in p.said and "'use'" in p.said)

        (folder / "d.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="500" height="400"><path d="M0 0h500v400z"/></svg>')
        for how in ("<img src=d.svg width=50 height=40>", "<img src=d.svg style='max-width:50px'>", "<div style='width:50px;height:40px;background:url(d.svg) 0 0/contain'></div>"):
            p = Page(binary, folder, "<hr style='border:1px solid #ccc'>" + how, "SVG without a view box: " + how[:20])
            p.check("it is scaled, not cropped", bool(re.search(rb"\.1 0 0 \.1 0 0 cm", p.content)))
            p.check("its black does not depend on what is before it", b"0 g 0 G" in p.content)

        p = Page(binary, folder, "<table style='border-collapse:collapse'><tr><td style='background:#123456;border-radius:8px;padding:9px'>x</table>", "round cell with collapsed borders")
        p.check("its corners are round", bool(re.search(rb" c\n[^f]*f", p.content)))
        p = Page(binary, folder, "<p>\ue123 \ue124 \U000f1234</p>", "characters of private use")
        p.check("they are told in one line, not drawn from another font", p.status == 6 and p.said.count("no font has") == 1)
        p = Page(binary, folder, "<p>ភាសាខ្មែរ</p>", "a script that is not shaped")
        p.check("it counts as lost", p.status == 6 and "Khmr" in p.said)

        p = Page(binary, folder, "<style>p{color:red}</style><p style='background:linear-gradient(red,blue),url(tile.png)'>x</p><p style='background:url(tile.png) no-repeat,url(none.png)'>y", "layers of a background in an attribute")
        p.check("both are painted, and the missing one told with its line", p.status == 6 and "none.png" in p.said and "(line 1)" in p.said and b"/Subtype/Image" in p.content + p.raw)

        p = Page(binary, folder, "<u>gyp gyp</u> <u style='text-decoration:underline double'>one</u>", "underlines")
        p.check("letters that reach through one make gaps", len(re.findall(rb" re", p.content)) >= 6)

        photo = (ROOT / "tests/paint/photo.jpg").read_bytes()
        tile = (ROOT / "tests/paint/tile.png").read_bytes()
        for name, data in (("jpg", photo), ("png", tile), ("gif", html_fuzz.files()["gif"][0]), *(("webp", d) for d in html_fuzz.files()["webp"])):
            (folder / f"good.{name}").write_bytes(data)
            # of so small a WebP the first row comes near the end
            (folder / f"cut.{name}").write_bytes(data[: len(data) * 19 // 20 if name == "webp" else len(data) * 2 // 3])
            (folder / f"broken.{name}").write_bytes(data[:40] + b"\0" * 40)
            p = Page(binary, folder, f"<img src=good.{name}>", f"good {name}")
            p.check("it goes in without a word", p.status == 0 and not p.said and b"/Subtype/Image" in p.content + p.raw)
            p = Page(binary, folder, f"<img src=cut.{name}>", f"cut {name}")
            p.check("what is left of it is shown, and it is said", p.status == 6 and "damaged; what can be read" in p.said and b"/Subtype/Image" in p.content + p.raw)
            p = Page(binary, folder, f"<img src=broken.{name}>", f"broken {name}")
            p.check("it is said to be lost", p.status == 6 and "is damaged" in p.said and b"/Subtype/Image" not in p.content + p.raw)

        p = Page(binary, folder, "<p style='font-family:\"No Such Font\"'>a &#x10F123;</p>", "a character no font has")
        p.check("it is said", "U+10F123" in p.said and p.status == 6)
    print("from-html: all good" if not FAILED else f"{len(FAILED)} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
