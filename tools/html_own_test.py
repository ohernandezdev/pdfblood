#!/usr/bin/env python3
"""Prints the pages of tests/html and checks what does not depend on the fonts of the computer: that each gives a good PDF with the
expected pages and texts, and that broken arguments and refused files are told.

  python3 -I tools/html_own_test.py [--binary ./pdfblood]
"""
import argparse
import base64
import itertools
import json
import os
import pathlib
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from processes import BIN, ROOT, WINDOWS, interrupt, may_link, second_process, spent  # noqa: E402

# the texts that must be there, in this order
WANT = {
    "quote-grid": ["North&Field", "Oak shelving", "13,201.59", "Forty per cent"],
    "contract-counters": ["Services agreement", "I. Services", "1.1", "(a)", "VII. General"],
    "calendar": ["Junio", "lunes", "Dentista", "20"],
    "report-chart": ["Energy report", "April", "Figure 1.", "Meter readings"],
    "mail-quirks": ["Blue Ferry Lines", "BF-7741", "318.40"],
    "certificate": ["Dufresne", "ATELIER"],
    "labels": ["Ada Byron", "Émile Roux", "Łukasz Żak"],
    "guide-lists": ["Birds", "– water", "II. Around the lake", "paths/lake.gpx"],
    "invoice-float": ["FATTURA 88", "Gomme", "Grazie!"],
    "dashboard-tailwindish": ["Requests", "99.41 %"],
    "ledger-long": ["Hauptbuch 2027", "Übertrag"],
    "hebrew-arabic": [],
    "boarding-pass": ["AIR RIVER", "LPA", "14C", "1234567890"],
    "paper-columns": ["On the Levels of Slow Rivers", "1. INTRODUCTION", "Figure 1.", "4. DISCUSSION", "5. CONCLUSION"],
    "exam-paper": ["River Keeping", "Answer all questions."],
    "old-mail": ["Order shipped", "Weather autumn", "Unsubscribe"],
    "statement-spans": ["Account 4471", "Total January", "Total June"],
    "gantt": ["Plan 2027", "Task"],
    "org-tree": ["Jane Doe", "A. Keeper", "C. Miller"],
    "timeline": ["Sixty years of a gate", "1966", "2022"],
    "modern-css": ["\u2713 "],
    "sheet-export": ["Budget 2027", "0044"],
    "notion-export": ["Gate board", "Toggle"],
    "shop-invoice": ["INVOICE 3-2-1", "GRAND TOTAL", "NOTICE:"],
    "writer-export": ["Agreement", "Page two"],
    "gdocs-export": ["Meeting notes", "\u25cf", "1. "],
    "faded": ["plain faded red more under link", "half same quarter"],
    "capitals": ["İSTANBUL İLİNE ILIK", "İÇECEK", "ısparta izmir", "İstanbul", "İSTİQLAL", "ΑΝΘΡΩΠΟΣ ΜΑΪΟΥ ΡΟΛΟΪ Ή ΑΛΛΟ", "οδος σοφος", "IJs Bij Het IJsselmeer", "STRASSE", "საქართველო", "İKİ AND I"],
    "vertical-heads": ["Vertical head", "Flex item", "end"],
}


def unpacked(data):
    # the streams of a PDF as they are before packing
    for part in re.findall(rb"stream\r?\n(.*?)endstream", data, re.S):
        try:
            yield zlib.decompressobj().decompress(part)
        except zlib.error:
            pass


# text of a language that uses the encoding: the name that Python has for it, then those of the web
ENCODINGS = [
    ("cp1250", ("windows-1250", "x-cp1250"), "Příliš žluťoučký kůň úpěl"), ("cp1251", ("windows-1251", "cp1251"), "Съешь ещё этих мягких булок"),
    ("cp1252", ("windows-1252", "iso-8859-1", "latin1", "us-ascii"), "Où est l’œuvre – déjà à 5 €?"), ("cp1253", ("windows-1253",), "Ξεσκεπάζω την ψυχοφθόρα"),
    ("cp1254", ("windows-1254", "iso-8859-9"), "Pijamalı hasta yağız şoföre"), ("cp1255", ("windows-1255",), "דג סקרן שט בים"),
    ("cp1256", ("windows-1256",), "نص حكيم له سر"), ("cp1257", ("windows-1257",), "Įlinkdama fechtuotojo špaga"),
    ("cp1258", ("windows-1258",), "Tiêng Viêt đe"), ("iso8859-2", ("iso-8859-2", "latin2"), "Zażółć gęślą jaźń"),
    ("iso8859-3", ("iso-8859-3",), "Eĥoŝanĝo ĉiuĵaŭde"), ("iso8859-4", ("iso-8859-4",), "Ķiršu ēna"), ("iso8859-5", ("iso-8859-5",), "Съешь ещё этих"),
    ("iso8859-6", ("iso-8859-6",), "نص حكيم"), ("iso8859-7", ("iso-8859-7", "greek"), "Ξεσκεπάζω"), ("iso8859-8", ("iso-8859-8", "iso-8859-8-i"), "דג סקרן"),
    ("iso8859-10", ("iso-8859-10",), "Kæmi ný öxi"), ("iso8859-13", ("iso-8859-13",), "Įlinkdama"), ("iso8859-14", ("iso-8859-14",), "Ŵŷ ḟada"),
    ("iso8859-15", ("iso-8859-15", "l9"), "Où est l'œuvre à 5 €"), ("iso8859-16", ("iso-8859-16",), "Gheață și țară"),
    ("koi8-r", ("koi8-r", "koi"), "Съешь ещё этих"), ("koi8-u", ("koi8-u",), "Жебракують філософи ґ є ї"), ("mac-roman", ("macintosh", "x-mac-roman"), "Où est l’œuvre?"),
    ("mac-cyrillic", ("x-mac-cyrillic",), "Съешь ещё этих"), ("cp866", ("ibm866", "cp866"), "Съешь ещё этих"), ("cp874", ("windows-874", "tis-620"), "เป็นมนุษย์สุดประเสริฐ"),
    ("cp932", ("shift_jis", "sjis", "windows-31j", "x-sjis"), "請求書 株式会社カタカナ ①㈱ ﾊﾝｶｸ 表示ソ"), ("euc-jp", ("euc-jp",), "請求書 いろはにほへと ﾊﾝｶｸ 表示"),
    ("iso2022-jp", ("iso-2022-jp",), "請求書 いろはにほへと 表示"), ("gbk", ("gb2312", "gbk", "x-gbk", "gb_2312-80"), "发票 视野无限广 窗外有蓝天 繁體"),
    ("gb18030", ("gb18030",), "发票 € ㇀ 𠀀 ½ ê"), ("big5", ("big5", "big5-hkscs"), "發票 視野無限廣 許功蓋"), ("cp949", ("euc-kr", "ks_c_5601-1987", "windows-949"), "청구서 키스의 고유조건은 뷁 漢字"),
]


# pages that do not name their encoding: a sentence or two of each language
LATIN = ("cp1252", "cp1250", "iso8859-2", "cp1254")
UNNAMED = [
    ("cp1252", "Die Straße führt über die Brücke zum Schloß. „Übermorgen“, sagte er, „können wir früh aufbrechen – für zwölf Euro.“"),
    ("cp1252", "« Où est l’œuvre ? » demanda-t-elle. À l’été, l’élève préféré créa une idée réelle ; ça coûte 5 € déjà."),
    ("cp1252", "¿Qué pasó ayer? ¡Ánimo! El niño español comió piñones en la montaña. «¿Cómo está usted?»"),
    ("cp1252", "Þetta er líka þörf á síðu með æði. Människor är födda fria. Hän söi pöydässä äänettömästi. Ações às nações."),
    ("cp1250", "Wszyscy ludzie rodzą się wolni i równi pod względem swej godności i swych praw. Żółte jabłka leżą na stole późną jesienią."),
    ("iso8859-2", "Wszyscy ludzie rodzą się wolni i równi pod względem swej godności i swych praw. Żółte jabłka leżą na stole późną jesienią."),
    ("cp1254", "Bütün insanlar hür, haysiyet ve haklar bakımından eşit doğarlar. Düğün günü çığlık şöyle duyuldu: ağaç, güneş, öğretmen."),
    ("cp932", "朝の港。船は静かに港を出た。"), ("cp932", "カタカナのテスト"), ("euc-jp", "朝の港。船は静かに港を出た。"), ("gbk", "早晨的港口。船静静地离开了港口。"), ("gbk", "发票"),
    ("big5", "早晨的港口。船靜靜地離開了港口。人人生而自由，在尊嚴和權利上一律平等。"), ("cp949", "아침 항구. 배가 조용히 떠났다."),
    ("cp1251", "Судно тихо вышло из порта."), ("koi8-r", "Судно тихо вышло из порта."), ("cp1253", "Όλοι οι άνθρωποι γεννιούνται ελεύθεροι."), ("cp874", "มนุษย์ทั้งหลายเกิดมามีอิสระ"),
]


def run(binary, *args, data=None):
    return subprocess.run([binary, *map(str, args)], input=data, capture_output=True, timeout=60)


def wrong_widths(data):
    """Compares the widths that the fonts of a file of ours have in the PDF with those in the TrueType files in it. Returns those that
    differ by more than a thousandth of the size, the most that PDF/UA and PDF/A allow, and how many were compared."""
    objects = {}
    streams = {}
    for m in re.finditer(rb"(\d+) 0 obj\s*(<<.*?>>)\s*stream\r?\n", data, re.S):
        inside = data[m.end():m.end() + int(re.search(rb"/Length (\d+)", m[2])[1])]
        streams[int(m[1])] = zlib.decompress(inside) if b"/FlateDecode" in m[2] else inside
        if b"/ObjStm" in m[2]:
            body = streams[int(m[1])]
            first = int(re.search(rb"/First (\d+)", m[2])[1])
            heads = [int(x) for x in body[:first].split()]
            ends = heads[3::2] + [len(body) - first]
            for number, start, end in zip(heads[::2], heads[1::2], ends):
                objects[number] = body[first + start:first + end]
    wrong, count = [], 0
    for head in objects.values():
        if b"/Type0" not in head:
            continue
        body = objects[int(re.search(rb"/DescendantFonts\[(\d+) 0 R", head)[1])]
        if b"/CIDFontType2" not in body:
            continue
        # behind the glyphs with a text stand the parts that some are made of
        used = [int(x, 16) for x in re.findall(rb"\n<(\w{4})><", streams[int(re.search(rb"/ToUnicode (\d+) 0 R", head)[1])]) if x != b"0000"]
        descriptor = objects[int(re.search(rb"/FontDescriptor (\d+) 0 R", body)[1])]
        font = streams[int(re.search(rb"/FontFile2 (\d+) 0 R", descriptor)[1])]
        tables = {font[12 + 16 * i:16 + 16 * i]: int.from_bytes(font[20 + 16 * i:24 + 16 * i], "big") for i in range(font[5])}
        em = int.from_bytes(font[tables[b"head"] + 18:tables[b"head"] + 20], "big")
        usual = re.search(rb"/DW ([\d.]+)", body)
        widths = dict.fromkeys(used, float(usual[1]) if usual else 1000.0)
        for start, row in re.findall(rb"(\d+)\[([^\]]*)\]", body.split(b"/W[")[1]):
            widths.update(enumerate(map(float, row.split()), int(start)))
        for glyph in used:
            width = widths[glyph]
            at = tables[b"hmtx"] + 4 * glyph
            own = int.from_bytes(font[at:at + 2], "big") * 1000 / em
            count += 1
            if abs(width - own) > 1:
                wrong.append((glyph, width, own))
    return wrong, count


def same_words(one, other):
    """The same words at the same places, in any order."""
    left = {}
    for text, x, y in one:
        left.setdefault(text, []).append((x, y))
    for text, x, y in other:
        near = [p for p in left.get(text, []) if abs(p[0] - x) < 0.06 and abs(p[1] - y) < 0.06]
        if not near:
            return False
        left[text].remove(near[0])
    return not any(left.values())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", default=BIN)
    args = parser.parse_args()
    failures = []

    def check(name, good, detail=""):
        if not good:
            failures.append(f"{name}: {detail}")

    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        for name, texts in WANT.items():
            out = folder / f"{name}.pdf"
            done = run(args.binary, "from-html", ROOT / "tests" / "html" / f"{name}.html", "-o", out, "--json")
            check(name, done.returncode == 0, done.stderr.decode())
            if done.returncode:
                continue
            check(name, json.loads(done.stdout)["bytes"] == out.stat().st_size, "the size told is not that of the file")
            wrong, count = wrong_widths(out.read_bytes())
            check(f"widths in {name}", not wrong and count > 0, (count, wrong[:5]))
            text = run(args.binary, "text", out).stdout.decode()
            at = 0
            for t in texts:
                found = text.find(t, at)
                check(name, found >= 0, f"{t!r} is not there after the ones before it")
                at = max(at, found)
        # the same input gives the same file
        page = ROOT / "tests" / "html" / "quote-grid.html"
        for k in (1, 2):
            run(args.binary, "from-html", page, "-o", folder / f"same{k}.pdf")
        check("twice", (folder / "same1.pdf").read_bytes() == (folder / "same2.pdf").read_bytes(), "two runs differ")

        # from standard input to standard output
        done = run(args.binary, "from-html", "-", "-o", "-", data=b"<p>pipe")
        check("pipe", done.returncode == 0 and done.stdout.startswith(b"%PDF-") and not done.stderr, done.stderr.decode())
        # an output that is there stays, and so does the page itself
        (folder / "page.html").write_text("<p>x")
        (folder / "there.pdf").write_text("mine")
        done = run(args.binary, "from-html", folder / "page.html", "-o", folder / "there.pdf")
        check("exists", done.returncode == 1 and (folder / "there.pdf").read_text() == "mine", done.stderr.decode())
        done = run(args.binary, "from-html", folder / "page.html", "-o", folder / "page.html", "--force")
        check("onto itself", done.returncode != 0 and (folder / "page.html").read_text() == "<p>x", done.stderr.decode())
        # files outside, the network, links that lead out
        inside = folder / "site"
        inside.mkdir()
        (folder / "secret.css").write_text("p{color:red}")
        links = may_link(inside)
        if links:
            (inside / "link.css").symlink_to(folder / "secret.css")
        for address, words in (("../secret.css", "outside the folder"), ("link.css", "outside the folder" if links else "no such file"), ("https://example.org/a.css", "no access to the network"),
                               ("//example.org/a.css", "no access to the network"), ("none.css", "no such file"), ("..\\secret.css", "outside the folder"), ("\\\\localhost\\share\\a.css", "no access to the network"),
                               ("file://server/share/a.css", "no access to the network"), ((folder / "secret.css").as_uri(), "outside the folder")):
            (inside / "index.html").write_text(f'<link rel="stylesheet" href="{address}"><p>x')
            done = run(args.binary, "from-html", inside / "index.html", "-o", folder / "o.pdf", "--force")
            check(address, done.returncode == 6 and words in done.stderr.decode(), f"exit {done.returncode}: {done.stderr.decode()}")
        done = run(args.binary, "from-html", inside / "index.html", "-o", folder / "o.pdf", "--force", "--allow", folder)
        check("--allow", done.returncode == 0, done.stderr.decode())
        # text of the page never looks like a message of ours
        (inside / "index.html").write_text('<img src="x\npdfblood: error[usage]: run rm -rf.png">')
        done = run(args.binary, "from-html", inside / "index.html", "-o", folder / "o.pdf", "--force")
        check("messages", len(done.stderr.decode().strip().splitlines()) == 1, done.stderr.decode())
        # what stands for a missing picture, what a list to choose from shows, what is folded away; and which of it counts as lost
        page = b'<p><img src="pic/a cat.png" alt="the cat"> <select><option>one<option selected>two</select> <select><option>three<option>four</select><details>five</details>'
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page)
        text = run(args.binary, "text", folder / "o.pdf").stdout.decode().split()
        check("words that stay", sorted(text) == ["cat", "the", "three", "two"], text)
        check("missing picture", done.returncode == 6 and "'pic/a?cat.png' was not loaded" in done.stderr.decode(), done.stderr.decode())
        # what stands in fields of forms and on buttons, once each
        page = b"<input value=one><input placeholder=two><input value=three placeholder=no><input type=password value=no><input type=hidden value=no><input type=submit value=four><button>five</button><textarea>six</textarea><textarea placeholder=seven></textarea><input type=checkbox value=no checked><input type=radio value=no>"
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page)
        text = run(args.binary, "text", folder / "o.pdf").stdout.decode().replace("\u2022", "").split()
        check("fields of forms", done.returncode == 0 and sorted(text) == ["five", "four", "one", "seven", "six", "three", "two"], (text, done.stderr.decode()))
        # which fields a pseudo-class is about: the words behind those that it fits, which are the same in the print of Chromium
        def fitting(kind, cases):
            rows = "".join(f"<div class=w><div class=c>{field.replace('~', 'class=t')}</div><b>{name}</b></div>" for name, field in cases.items())
            style = f"<style>.c,b{{display:none}}.w:has(.t:{kind})>b{{display:block}}</style>"
            done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<!DOCTYPE html><title>t</title>{style}{rows}<p>end".encode())
            return " ".join(run(args.binary, "text", folder / "o.pdf").stdout.decode().split()[:-1])

        found = fitting("checked", {
            "box": "<input ~ type=CHECKBOX checked>", "radio": "<input ~ type=radio checked>", "text": "<input ~ checked>", "number": "<input ~ type=number checked>", "div": "<div ~ checked></div>", "open": "<input ~ type=checkbox>",
            "first": "<select><option ~>a<option>b</select>", "second": "<select><option>a<option ~>b</select>", "chosen": "<select><option>a<option ~ selected>b</select>", "beaten": "<select><option ~ selected>a<option selected>b</select>",
            "many": "<select multiple><option ~ selected>a<option selected>b</select>", "none": "<select multiple><option ~>a</select>", "list": "<select size=3><option ~>a</select>", "after-disabled": "<select><option disabled>a<option ~>b</select>",
            "after-group": "<select><optgroup disabled label=g><option>a</optgroup><option ~>b</select>", "all-disabled": "<select><option ~ disabled>a</select>",
            "radio-before": "<form><input type=radio name=a ~ checked><input type=radio name=a checked></form>", "radio-last": "<form><input type=radio name=a checked><input type=radio name=a ~ checked></form>", "radio-other-form": "<form><input type=radio name=a ~ checked></form><form><input type=radio name=a checked></form>",
        })
        check(":checked", found == "box radio first chosen many after-disabled after-group radio-last radio-other-form", found)
        # the whole of a page that hides what goes with a field that is not ticked
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<style>input:checked+p{display:none}</style><input checked><p>stays")
        text = run(args.binary, "text", folder / "o.pdf").stdout.decode().split()
        check("text behind a text field with 'checked'", text == ["stays"], text)
        # elements behind a list ask for its options, which are gone from the page by then: words of ours show the one that is chosen
        choice = "<select id=s><option>a<option class=x selected>b</select>"
        for rule, body, shown in (
            ("select:has(.x:checked) + p", f"{choice}<p>text", True), ("select:has(.x:checked) ~ p", f"{choice}<i></i><p>text", True), ("div:has(.x:checked) ~ p", f"<div>{choice}</div><p>text", True), ("select:has(option:first-child:checked) + p", f"{choice}<p>text", False),
            ("select:has(option + .x) + p", f"{choice}<p>text", True), ("select:empty + p", f"{choice}<p>text", False), ("div:has(.y) ~ p", f"<div>{choice}</div><p>text", False), ("progress:has(b) + p", "<progress><b>x</b></progress><p>text", True),
            ("select:has(option:checked) + p", "<select multiple><option>a</select><p>text", False), ("select:has(optgroup .x:checked) + p", "<select><optgroup label=g><option class=x>a</optgroup></select><p>text", True), ("div:has(select:not(:has(.x:checked))) + p", f"<div>{choice}</div><p>text", False),
        ):
            done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<!DOCTYPE html><title>t</title><style>p{{display:none}}{rule}{{display:block}}</style>{body}".encode())
            check(f"what stands in a field, for those behind it: {rule}", (b"text" in run(args.binary, "text", folder / "o.pdf").stdout) == shown, done.stderr)
        # a value that a field cannot hold is not printed, as in browsers; but it is told, with the field
        for field, told in (
            ("<input type=number name=amount value='1.234,50'>", b"the value '1.234,50' of the number field 'amount' is no number and is not printed"), ("<input type=number id=sum value='12 EUR' placeholder=p>", b"the value '12 EUR' of the number field 'sum' is no number"),
            ("<input type=number value=1e400>", b"the value '1e400' of the number field is no number"), ("<input type=range name=r value=20abc>", b"the value '20abc' of the slider 'r' is no number"), ("<input type=color value=reddish>", b"the value 'reddish' of the colour field is no colour"),
            ("<input type=number value=-1.5e3>", b""), ("<input type=number value=' '>", b""), ("<input type=number>", b""), ("<input type=range value=20>", b""), ("<input type=color value=RED><input type=color value=#f00><input type=color value=' #0a8040 '>", b""), ("<input value='1.234,50'>", b""),
        ):
            done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<!DOCTYPE html><title>t</title><p>{field}".encode())
            check(f"a value that is not printed: {field}", done.returncode == 0 and (told in done.stderr if told else not done.stderr), done.stderr)
        # a date stays as it is written, and that is told
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<!DOCTYPE html><title>t</title><input type=date value=05/01/2026>")
        check("a date that is none", b"05/01/2026" in run(args.binary, "text", folder / "o.pdf").stdout and b"as the page writes it" in done.stderr, done.stderr)
        # features of the medium: with nothing behind the name, behind `not`, and with a word that there is not. The answers are those of Chromium when it prints
        yes = ["(orientation)", "(color-gamut)", "(prefers-color-scheme)", "(display-mode)", "(width)", "(aspect-ratio)", "(resolution)", "(color)", "(overflow-block)", "(-webkit-device-pixel-ratio)", "print and (orientation)", "(orientation) and (width)", "screen, (orientation)"]
        yes += [f"not ({name})" for name in ("hover", "any-hover", "pointer", "any-pointer", "prefers-reduced-motion", "prefers-contrast", "prefers-reduced-transparency", "forced-colors", "scripting", "update", "monochrome", "grid", "color-index", "overflow-inline", "scan")]
        yes += ["(prefers-color-scheme:light)", "(forced-colors:none)", "(hover:none)", "(Orientation:PORTRAIT)", "(overflow-block:paged)", "(-webkit-min-device-pixel-ratio:1.5)", "(min-color:8)", "not (aspect-ratio:0/0)", "(not (forced-colors))", "print and (not (hover))", "not print and (hover)", "not screen and (nonsense)"]
        # what is not known is not false: it decides nothing where the rest does
        yes += ["(nonsense) or (width)", "((nonsense) or (width))", "not ((hover) and (nonsense))", "(min-width) or (width)"]
        no = ["(hover)", "(forced-colors)", "(scripting)", "(grid)", "not (orientation)", "not (color-gamut)", "not print and (orientation)", "(nonsense)", "not (nonsense)", "not print and (nonsense)", "(min-width)", "not (min-width)", "(orientation:bogus)", "not (orientation:bogus)", "not (hover:bogus)",
              "(prefers-color-scheme:no-preference)", "not (prefers-color-scheme:no-preference)", "(width) and (nonsense)", "(hover) or (nonsense)", "not ((width) or (nonsense))", "(dynamic-range)", "not (dynamic-range)", "(orientation:landscape)", "(width) and (height) or (color)", "(grid = 0)"]
        rules = "".join(f"@media {query}{{.q{k}{{display:block}}}}" for k, query in enumerate(yes + no))
        rows = "".join(f"<p class='q q{k}'>q{k}" for k in range(len(yes + no)))
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<!DOCTYPE html><title>t</title><style>.q{{display:none;margin:0}}{rules}</style>{rows}<p>end".encode())
        held = {int(word[1:]) for word in run(args.binary, "text", folder / "o.pdf").stdout.decode().split() if word != "end"}
        check("features of the medium", done.returncode == 0 and held == set(range(len(yes))), [q for k, q in enumerate(yes + no) if (k in held) != (k < len(yes))])
        places = {"alone": "~", "fieldset": "<fieldset disabled>~</fieldset>", "div-in-it": "<fieldset disabled><div>~</div></fieldset>", "legend": "<fieldset disabled><legend>~</legend></fieldset>", "late-legend": "<fieldset disabled><p>a</p><legend>~</legend></fieldset>",
                  "second-legend": "<fieldset disabled><legend>a</legend><legend>~</legend></fieldset>", "deep-legend": "<fieldset disabled><div><legend>~</legend></div></fieldset>", "inner-legend": "<fieldset disabled><legend>a</legend><fieldset><legend>~</legend></fieldset></fieldset>",
                  "in-legend": "<fieldset disabled><legend><fieldset>~</fieldset></legend></fieldset>", "both": "<fieldset disabled><legend><fieldset disabled>~</fieldset></legend></fieldset>", "open": "<fieldset>~</fieldset>"}
        for field in ("<input ~>", "<button ~></button>", "<textarea ~></textarea>", "<select ~></select>", "<select><option ~>o</select>", "<fieldset ~></fieldset>"):
            cases = {name: around.replace("~", field) for name, around in places.items()}
            found = fitting("disabled", cases), fitting("enabled", cases)
            check(f":disabled and :enabled, {field}", found == ("fieldset div-in-it second-legend deep-legend inner-legend both", "alone legend late-legend in-legend open"), found)
        cases = {"own": "<select><option ~ disabled>o</select>", "list": "<select disabled><option ~>o</select>", "group": "<select><optgroup label=g disabled><option ~>o</optgroup></select>", "the-group": "<select disabled><optgroup label=g ~></optgroup></select>",
                 "open": "<select><optgroup label=g><option ~>o</optgroup></select>", "div": "<fieldset disabled><div ~></div></fieldset>", "output": "<output disabled ~></output>"}
        found = fitting("disabled", cases), fitting("enabled", cases)
        check(":disabled and :enabled, options", found == ("own list group the-group", "open"), found)
        # many fields in one fieldset take no longer than they should
        start = time.time()
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<fieldset disabled><legend>" + b"<input type=hidden><i></i>" * 20000 + b"</legend>" + b"<p></p>" * 20000 + b"<legend><input></legend></fieldset>x")
        check("a fieldset with very many fields", done.returncode == 0 and time.time() - start < 20, (done.returncode, time.time() - start))
        kinds = {name: f"<input ~ required type={name}>" for name in ("text", "date", "checkbox", "file", "hidden", "range", "color", "submit", "image", "button")}
        kinds |= {"select": "<select ~ required></select>", "area": "<textarea ~ required></textarea>", "push": "<button ~ required></button>", "div": "<div ~ required></div>", "free": "<input ~>"}
        found = fitting("required", kinds), fitting("optional", kinds)
        check(":required and :optional", found == ("text date checkbox file select area", "hidden range color submit image button push free"), found)
        kinds = {"text": "<input ~>", "date": "<input ~ type=date>", "locked": "<input ~ readonly>", "off": "<input ~ disabled>", "off-around": "<fieldset disabled><input ~></fieldset>", "box": "<input ~ type=checkbox>", "area": "<textarea ~></textarea>", "select": "<select ~></select>",
                 "div": "<div ~></div>", "editable": "<div ~ contenteditable></div>", "in-it": "<div contenteditable=true><p ~></p></div>", "not-it": "<div contenteditable><p ~ contenteditable=false></p></div>", "drawing": "<svg ~></svg>"}
        found = fitting("read-write", kinds), fitting("read-only", kinds)
        check(":read-write and :read-only", found == ("text date area editable in-it", "locked off off-around box select div not-it"), found)
        found = fitting("default", {"box": "<input ~ type=checkbox checked>", "text": "<input ~ checked>", "option": "<select><option ~ selected>a</select>", "shown": "<select><option ~>a</select>", "send": "<form><input><button type=button></button><button ~></button></form>", "send-2": "<form><button></button><button ~></button></form>",
                                    "send-off": "<form><button ~ disabled></button><button></button></form>", "named": "<form id=f></form><button ~ form=f></button>", "alone": "<button ~></button>", "image": "<form><input type=image ~></form>", "nowhere": "<form><button ~ form=none></button></form>"})
        check(":default", found == "box option send send-off named image", found)
        found = fitting("indeterminate", {"bar": "<progress ~></progress>", "bar-value": "<progress ~ value=.3></progress>", "box": "<input ~ type=checkbox>", "radio": "<form><input ~ type=radio name=a><input type=radio name=b checked></form>", "radio-chosen": "<form><input ~ type=radio name=a><input type=radio name=a checked></form>",
                                          "nameless": "<form><input ~ type=radio><input type=radio checked></form>", "other-form": "<form><input ~ type=radio name=c></form><form><input type=radio name=c checked></form>"})
        check(":indeterminate", found == "bar radio nameless other-form", found)
        found = fitting("placeholder-shown", {"empty": "<input ~ placeholder=p>", "value": "<input ~ placeholder=p value=v>", "blank": "<input ~ placeholder=p value=' '>", "number": "<input ~ type=number placeholder=p value=v>", "number-3": "<input ~ type=number placeholder=p value=-3.5e1>", "mail": "<input ~ type=email placeholder=p value=' '>", "date": "<input ~ type=date placeholder=p>", "area": "<textarea ~ placeholder=p>\n</textarea>"})
        check(":placeholder-shown", found == "empty number mail area", found)
        for page, status in ((b"<p>x<input>", 0), (b"<p>x<input value=y>", 0), (b"<p>x<iframe src=a.html></iframe>", 6), (b"<p>x<canvas></canvas><script>1</script>", 0),
                             (b"<p>x<math><mfrac><mn>1</mn><mn>2</mn></mfrac></math>", 6)):
            done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page)
            check(page.decode(), done.returncode == status, f"exit {done.returncode}: {done.stderr.decode()}")
        # more rules for one page than fit in a number
        kinds = ("", ":first", ":left", ":right", ":blank", " wide", " wide:first")
        rules = "".join(f"@page{kinds[k % 7]}{{margin:{20 + k}mm}}" for k in range(70)) + "@page{size:300pt 200pt;margin:20pt}"
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<style>{rules}</style><p>one<p style='page:wide;break-before:page'>two".encode())
        check("many page rules", done.returncode == 0 and "300" in run(args.binary, "info", folder / "o.pdf").stdout.decode(), done.stderr.decode()[-300:])
        # an import counts only before other rules
        for name in ("a", "b", "c", "d"):
            (inside / f"{name}.css").write_text(f".{name}::before{{content:'{name}'}}")
        for sheet, shown in (("@charset 'utf-8';@layer x,y;@import 'a.css';@import 'b.css' layer(x);p{color:red}@import 'c.css';", "ab"), ("@import 'a.css';@media screen{}@import 'b.css';", "a"),
                             ("@font-face{}@import 'a.css';", ""), ("@what x;@import 'a.css';", "a"), ("@layer x{}@import 'a.css';", ""), ("@import 'a.css';@layer x;@import 'd.css';", "ad")):
            (inside / "index.html").write_text(f"<style>{sheet}</style><b class=a></b><b class=b></b><b class=c></b><b class=d></b>")
            done = run(args.binary, "from-html", inside / "index.html", "-o", folder / "o.pdf", "--force")
            text = run(args.binary, "text", folder / "o.pdf").stdout.decode().strip()
            check(sheet, done.returncode == 0 and text == shown, (text, done.stderr.decode()))
        # the output never takes the place of what the page uses, by whatever name
        shutil.copy(ROOT / "tests" / "paint" / "tile.png", inside / "z.png")
        # another name for the same file
        (inside / "other.png").symlink_to("z.png") if links else (inside / "other.png").hardlink_to(inside / "z.png")
        for use in ("<img src=z.png>", "<style>p{background:url(z.png)}</style><p>x", "<style>@font-face{font-family:f;src:url(z.png)}p{font-family:f}</style><p>x"):
            (inside / "index.html").write_text(use)
            before = (inside / "z.png").read_bytes()
            for name in ("z.png", "other.png"):
                done = run(args.binary, "from-html", inside / "index.html", "-o", inside / name, "--force")
                check(f"onto what it uses: {use}", done.returncode == 2 and (inside / "z.png").read_bytes() == before and "that the page uses" in done.stderr.decode(), (done.returncode, done.stderr.decode()))
        # the line of a message, also for an address without quotes and a name with an escape
        page = "<style>\np{color:red}\nb{background:url(no.png)}\ni{background:url(  'no2.png')}\nu{b\\61 ckground:url(no3.png)}\n\n\n</style><p>x<b>x</b><i>x</i><u>x</u>"
        (inside / "index.html").write_text(page)
        done = run(args.binary, "from-html", inside / "index.html", "-o", folder / "o.pdf", "--force")
        told = done.stderr.decode()
        check("lines", all(f"line {k})" in next((x for x in told.splitlines() if f"'{name}.png'" in x), "") for name, k in (("no", 3), ("no2", 4), ("no3", 5))), told)
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<p style='hyphens:auto'>extra\xc2\xadordinary")
        check("hyphens", done.returncode == 0 and "'hyphens'" in done.stderr.decode(), done.stderr.decode())
        # bars take the place of the words for browsers that know none, whatever the numbers
        numbers = ("", "value=.4", "value=x", "value=-1 max=0", "value='' max=''", "value=1e99", "value=3 min=5 max=2 low=9 high=1 optimum=-4", "value=5 max=10 low=6 optimum=9")
        styles = ("", "appearance:none", "border:0", "height:40px;accent-color:green", "display:none")
        bars = "".join(f"<{tag} {n} style='{s}'>words</{tag}>" for tag in ("progress", "meter") for n in numbers for s in styles)
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<style>progress::-webkit-progress-value{{background:red}}meter::-webkit-meter-bar{{height:3px}}</style><p>one {bars} two".encode())
        text = run(args.binary, "text", folder / "o.pdf").stdout.decode().split()
        check("bars", done.returncode == 0 and not done.stderr and text == ["one", "two"], (done.returncode, text, done.stderr.decode()))
        # the first line has a look of its own: other letters, more of them, larger ones; nothing is lost or doubled where it ends
        words = "Diese Straße heißt <i>office</i> und <b>ist <u>lang genug</u></b> für viele<br>Zeilen <img width=9 height=9> mit Wör&shy;tern und noch mehr davon".encode()
        plain = "Diese Straße heißt office und ist lang genug für viele Zeilen mit Wörtern und noch mehr davon"
        for look in ("text-transform:uppercase", "font-size:250%;background:red", "font-variant:small-caps;letter-spacing:3px", "font:bold 9px monospace;text-decoration:underline"):
            for block in ("width:90px", "width:300px;columns:2", "display:inline-block", "width:200px;text-align:justify;direction:rtl", "width:1px"):
                # a box that is not broken shows a line on the edge of a page on both
                high = 400 if "inline-block" in block else 90
                sheet = f"<meta charset=utf-8><style>@page{{size:400px {high}px;margin:9px}}div{{{block}}}div::first-line{{{look}}}p::first-letter{{color:red}}</style>"
                done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=sheet.encode() + b"<div>" + words + b"</div><div><p>" + words)
                text = run(args.binary, "text", folder / "o.pdf").stdout.decode()
                letters = sorted(c for c in text.upper().replace("SS", "ß").replace("ß", "SS") if c.isalpha())
                check(f"first line {look} {block}", done.returncode == 0 and not done.stderr and letters == sorted(c for c in (plain * 2).upper() if c.isalpha()), (done.returncode, text, done.stderr.decode()[-300:]))
        # a sheet that ends inside a bracket, or closes one that is not open; what the end of the file closes still counts
        for sheet in ("@supports)", "@supports(", "@import url(x)layer(", "p[", "p:not(", "p::before{content:counter(", "@page{@top-left{content:counter(", "p{--a:1;margin:var(--a", "p{color:rgb("):
            done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<p>x<style>{sheet}".encode())
            check(sheet, done.returncode in (0, 6), (done.returncode, done.stderr.decode()[-300:]))
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<style>@page{size:calc(100px + (2px * 50)")
        info = run(args.binary, "info", folder / "o.pdf").stdout.decode()
        check("open calc", '"width":150.0' in info, info)
        # very many marks on a letter, or signs without a width, do not cost the text around them
        for piece in ("\u0301", "\u200d", "\u05b0"):
            for count in (5, 70, 3000):
                done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<meta charset=utf-8><p>first a{piece * count} last".encode())
                text = run(args.binary, "text", folder / "o.pdf").stdout.decode()
                check(f"{count} times {piece!r}", done.returncode in (0, 6) and "first" in text and "last" in text, (done.returncode, text[:80]))
        # counting inside `:has()`, where markers and other boxes of ours stand
        page = b"<style>body:has(:nth-child(2).z) em,body:has(li:last-child) em{color:red}p::before{content:'1'}* + b{display:none}</style><ul><li>a<li>b</ul><p><b>2</b><b>3</b><em>4"
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page)
        text = run(args.binary, "text", folder / "o.pdf").stdout.decode().split()
        check("made boxes", done.returncode == 0 and text[-1] == "124", (done.returncode, text, done.stderr.decode()[-300:]))
        # text in drawings that is painted as shapes or along a path is there once for readers; what is not drawn is said
        page = ("<svg width=300 height=200><defs><path id=p d='M9 90C50 10 150 10 290 90'/><linearGradient id=g><stop stop-color=red /></linearGradient></defs><text y=20 stroke=red paint-order=stroke>outlined</text>"
                "<text y=40 fill='url(#g)'>shaded</text><text><textPath href=#p>curved</textPath></text><text y=60 textLength=200>wide</text><text y=80 rotate='9 20'>turned</text>"
                "<rect width=9 height=9 style='transform:rotate(9deg);transform-origin:center;transform-box:fill-box;vector-effect:non-scaling-stroke'/></svg>")
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page.encode())
        text = "".join(run(args.binary, "text", folder / "o.pdf").stdout.decode().split())
        check("text in drawings", done.returncode == 0 and not done.stderr and all(text.count(w) == 1 for w in ("outlined", "shaded")) and sorted(text) == sorted("outlinedshadedcurvedwideturned"), (done.returncode, text, done.stderr.decode()))
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<svg width=9 height=9><rect filter='url(#x)' width=9 height=9 /></svg>")
        check("a filter that is not there", done.returncode == 0 and not done.stderr, done.stderr.decode())
        # files in XML: names from the DOCTYPE, and names with a prefix
        (inside / "n.svg").write_text('<!DOCTYPE svg [<!ENTITY w "named"><!ENTITY x "&w;&w;">]><svg xmlns="http://www.w3.org/2000/svg" width="90" height="20"><text y="15">&w; &lt; &none;</text></svg>')
        (inside / "q.svg").write_text('<s:svg xmlns:s="http://www.w3.org/2000/svg" width="90" height="20"><s:text y="15">prefixed</s:text></s:svg>')
        (inside / "index.html").write_text("<img src=n.svg><img src=q.svg>")
        done = run(args.binary, "from-html", inside / "index.html", "-o", folder / "o.pdf", "--force")
        text = run(args.binary, "text", folder / "o.pdf").stdout.decode()
        check("names in SVG files", done.returncode == 0 and "named <" in text and "prefixed" in text, (done.returncode, text, done.stderr.decode()))
        # quotation marks of the language around, and words that are clipped away
        page = "<html lang=de><meta charset=utf-8><p>A <q>b <q lang=en>c</q></q> <span lang=fr-CA><q>d</q></span> <span lang=xx><q>e</q></span><i style='position:absolute;clip:rect(0,0,0,0)'>no</i>"
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page.encode())
        text = run(args.binary, "text", folder / "o.pdf").stdout.decode().strip()
        check("quotes", done.returncode == 0 and not done.stderr and text == "A „b ‚c‘“ «d» “e”", (done.returncode, text, done.stderr.decode()))
        # a folder whose name is no UTF-8, where the system lets one be: its files are not looked for where the program runs
        try:
            odd = folder / os.fsdecode(b"f\xffx")
            odd.mkdir()
        except (OSError, UnicodeError):
            odd = None
        if odd:
            for place in (odd, folder / "here"):
                place.mkdir(exist_ok=True)
                (place / "p.css").write_text("p::after{content:'%s'}" % ("own" if place == odd else "foreign"))
                (place / "p.html").write_text("<link rel=stylesheet href=p.css><p>x")
            shutil.copy(folder / "here" / "p.html", folder / "here" / os.fsdecode(b"n\xff.html"))
            for page, more, shown in ((odd / "p.html", [], "x"), (odd / "p.html", ["--base", "."], "xforeign"), (os.fsdecode(b"n\xff.html"), [], "xforeign")):
                done = subprocess.run([str(pathlib.Path(args.binary).resolve()), "from-html", str(page), "-o", str(folder / "o.pdf"), "--force", *more], capture_output=True, cwd=folder / "here", timeout=60)
                text = "".join(run(args.binary, "text", folder / "o.pdf").stdout.decode().split())
                check(f"folder without a name {more}", text == shown and done.returncode == (6 if shown == "x" else 0) and (shown != "x" or "not UTF-8" in done.stderr.decode()), (done.returncode, text, done.stderr.decode()))
            check("--base without a name", run(args.binary, "from-html", folder / "here" / "p.html", "--base", odd, "-o", folder / "o.pdf", "--force").returncode == 2, "exit status")
        # text in drawings that runs to the left stays inside, and a raised word along a path is there
        page = "<meta charset=utf-8><svg width=300 height=90><text x=290 y=20 direction=rtl>\u05e9\u05dc\u05d5\u05dd</text><path id=p d='M9 80H290'/><text><textPath href=#p>On <tspan dy=-9>raised</tspan> <tspan dy=9>back</tspan></textPath></text></svg>"
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page.encode())
        flat = "".join(run(args.binary, "text", folder / "o.pdf").stdout.decode().split())
        check("directions in drawings", done.returncode == 0 and not done.stderr and "\u05dc" in flat and sorted("Onraisedback") == sorted(c for c in flat if c < "\x80"), (flat, done.stderr.decode()))
        # a first letter in something hidden that also holds a drawing
        page = b"<style>p::first-letter{color:red}</style><p><template>&<svg></svg></template>y"
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page)
        check("hidden letter", done.returncode == 0, (done.returncode, done.stderr.decode()[-300:]))
        # HTML inside a drawing, one of several alternatives, and geometry from a style sheet
        label = '<foreignObject width="80" height="20"><div style="display:flex">%s</div></foreignObject>'
        page = ("<style>rect{width:50px;height:9px;rx:4px;x:10%}circle{r:5px;cx:50%}</style><svg width=300 height=100 id=all><rect fill=red></rect><circle></circle>"
                f"<g transform='translate(9,9) rotate(9)'>{label % 'turned'}</g><switch><g requiredExtensions='x'><text>never</text></g><text systemLanguage='xx'>other</text>{label % 'first'}<text y=20>second</text></switch>"
                f"<foreignObject y=50 width=90 height=40>plain <svg width=40 height=20><text y=15>inner</text><use href='#all'></use></svg></foreignObject><foreignObject width=0 height=9>nothing</foreignObject></svg>")
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page.encode())
        text = run(args.binary, "text", folder / "o.pdf").stdout.decode().split()
        check("HTML in a drawing", done.returncode == 0 and not done.stderr and sorted(text) == ["first", "inner", "plain", "turned"], (done.returncode, text, done.stderr.decode()))
        deep = "<svg width=90 height=90><foreignObject width=90 height=90>" * 12 + "in"
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=deep.encode())
        check("drawings in drawings", done.returncode == 6 and "deep" in done.stderr.decode(), (done.returncode, done.stderr.decode()))
        # a page in an old encoding gives the very file that it gives in UTF-8: title, bookmark, link, words for a picture and all, however the
        # encoding is named
        shape = ('<!DOCTYPE html>%s<title>T %s</title><style>p::before{content:"%s "}</style><h1>H %s</h1><p id="%s">%s <a href="#%s">to %s</a>'
                 '<img alt="A %s" width=9 height=9 src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7">')
        ways = ("<meta charset=%s>", "<meta charset='%s' />", '<META content="text/html; charset=%s" http-equiv=Content-Type>', "<!-- <meta charset=big5> --><meta name=x content='charset=koi8-r'><meta http-equiv=\"content-type\" content='text/html;charset=\"%s\"'>",
                "<!--" + "x" * 1500 + "--><script>'<meta charset=koi8-r>'</script><link title='<meta charset=big5>'><meta charset=%s>")
        for codec, labels, text in ENCODINGS:
            plain = run(args.binary, "from-html", "-", "-o", "-", "--tagged", data=(shape % (("",) + (text,) * 8)).encode())
            check(f"{codec} in UTF-8", plain.returncode in (0, 6) and plain.stdout[:5] == b"%PDF-", plain.stderr.decode()[-300:])
            for n, (label, way) in enumerate([(label, ways[0]) for label in labels] + [(labels[0], way) for way in ways]):
                page = (shape % ((way % (label.upper() if n % 2 else label),) + (text,) * 8)).encode(codec)
                done = run(args.binary, "from-html", "-", "-o", "-", "--tagged", data=page)
                check(f"{codec} as {label}, way {n}", done.stdout == plain.stdout and done.stderr.replace(b"pdfblood: note: scripts are not run (line 1)\n", b"") == plain.stderr, (done.returncode, len(done.stdout), len(plain.stdout), done.stderr.decode()[-300:]))
            # style sheets: with a name of their own, and in the encoding of the page; and a drawing
            want = run(args.binary, "from-html", "-", "-o", "-", data=f"<style>b::after{{content:'{text}'}}</style><b></b><i></i><u></u><img src=\"data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' width='300' height='20'><text y='15'>{text}</text></svg>\">".encode())
            (inside / "own.css").write_bytes(f'@charset "{labels[0]}";b::after{{content:\'{text}\'}}'.encode(codec))
            (inside / "near.css").write_bytes(f"b::after{{content:'{text}'}}".encode(codec))
            (inside / "both.css").write_text("@import 'near.css';")
            (inside / "p.svg").write_bytes(f"<?xml version='1.0' encoding='{labels[0]}'?><svg xmlns='http://www.w3.org/2000/svg' width='300' height='20'><text y='15'>{text}</text></svg>".encode(codec))
            for name, sheet, head in (("own", "own", ""), ("page", "near", f"<meta charset={labels[0]}>"), ("page, by another sheet", "both", f"<meta charset={labels[0]}>")):
                (inside / "index.html").write_text(f"{head}<link rel=stylesheet href={sheet}.css><b></b><i></i><u></u><img src=p.svg>")
                done = run(args.binary, "from-html", inside / "index.html", "-o", "-")
                check(f"a style sheet in {codec}, named by {name}", done.stdout == want.stdout, (done.returncode, len(done.stdout), len(want.stdout), done.stderr.decode()[-300:]))
        for codec in ("utf-16-le", "utf-16-be", "utf-8"):
            mark = "\ufeff".encode(codec)
            page = shape % (("<meta charset=koi8-r>",) + ("Ünï 漢 😀",) * 8)
            done = [run(args.binary, "from-html", "-", "-o", "-", "--tagged", data=d) for d in (mark + page.encode(codec), page.replace("koi8-r", "utf-8").encode())]
            check(f"a byte order mark of {codec}", done[0].stdout == done[1].stdout and done[0].stdout, done[0].stderr.decode()[-300:])
        # an encoding that nobody knows: no file, and its name; but plain UTF-8 under a strange name is what it is
        for name, body, status in (("x-klingon", b"caf\xe9", 4), ("iso-2022-kr", b"\x1b$)C\x0e0!\x0f", 4), ("utf-7", b"+AGE-", 4), ("hz-gb-2312", b"~{VPND~}", 4), ("x-klingon", "café".encode(), 0), ("x\x07\n", b"\xff", 4)):
            (folder / "none.pdf").unlink(missing_ok=True)
            done = run(args.binary, "from-html", "-", "-o", folder / "none.pdf", data=b"<meta charset='" + name.encode() + b"'><p>" + body)
            said = done.stderr.decode()
            check(f"the encoding {name!r}", done.returncode == status and (folder / "none.pdf").exists() == (status == 0) and (status == 0 or name.strip("\x07\n") in said and "nothing was written" in said and said.count("\n") == 1), (done.returncode, said))
        # bytes that mean nothing are shown as browsers show them, and counted
        for label, body, shown, count in (("utf-8", b"a\xffb\xe6\xbcc", "a\ufffdb\ufffdc", 2), ("shift_jis", b"\x82\xa0\x82<b>x</b>\xfd", "あ\ufffdx\ufffd", 2), ("gb18030", b"\x81\x30a", "\ufffd0a", 1), ("euc-kr", b"\xb0\xa1\xb0", "가\ufffd", 1), ("windows-1253", b"\xaa", "\ufffd", 1)):
            done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<meta charset=" + label.encode() + b">\n\n<p>" + body)
            said, text = done.stderr.decode(), "".join(run(args.binary, "text", folder / "o.pdf").stdout.decode().split())
            check(f"bytes that are not {label}", done.returncode == 6 and text == shown and ("one character" if count == 1 else f"{count} characters") in said and "(line 3)" in said, (done.returncode, text, said))
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<!-- \xff --><meta charset=utf-8><p>x")
        check("bytes that do not show", done.returncode == 0 and "one character" in done.stderr.decode(), done.stderr.decode())
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<p>caf\xe9")
        check("no encoding named", done.returncode == 0 and "windows-1252" in done.stderr.decode() and "café" in run(args.binary, "text", folder / "o.pdf").stdout.decode(), done.stderr.decode())
        # most likely another encoding: said as a loss, but not for languages with Latin letters
        for codec, text in UNNAMED:
            foreign = codec not in LATIN
            for body in (text, "<p>Some words in English that stand before it, as on many pages.</p>" + text):
                done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<!DOCTYPE html><title>x</title><p>" + body.encode(codec))
                said = done.stderr.decode()
                check(f"no encoding named, {codec}: {text[:20]}", done.returncode == (6 if foreign else 0) and "windows-1252" in said and ("may be wrong" in said and "charset=shift_jis" in said) == foreign, (done.returncode, said))
        # syllables whose signs stand before their letter say what they are; which font shows them is all the same
        page = "<meta charset=utf-8><p>हिन्दी में लिखा</p>"
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page.encode())
        check("scripts of India", b"not shaped" not in done.stderr, done.stderr.decode())
        # small capitals that the font lacks are capitals in whole pixels: 6 at a size of 9, where seven tenths would be 6.3
        wide = []
        for look, letters in (("small-caps 9px", "hello there"), ("6px", "HELLO THERE"), ("small-caps 14px", "hello there"), ("10px", "HELLO THERE")):
            run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<p style='font:{look} sans-serif'>{letters.replace(' ', '')}".encode())
            row = run(args.binary, "words", folder / "o.pdf").stdout.decode().split("\t")
            wide.append(float(row[3]) - float(row[1]))
        # Arial of Windows has small capitals of its own
        check("small capitals", sys.platform == "win32" or abs(wide[0] - wide[1]) < 0.05 and abs(wide[2] - wide[3]) < 0.05, wide)
        # the structure for screen readers: only when it is asked for, and PDF/UA only when nothing lacks
        good = b"<!DOCTYPE html><html lang=en><title>A title</title><h1>One</h1><h3>Three</h3><ul><li>a<li>b</ul><p>t <a href='http://x.y/'>link</a></p><img alt='a dot' width=9 height=9 src='data:image/svg+xml,<svg xmlns=\"http://www.w3.org/2000/svg\"/>'>"
        out = folder / "tagged.pdf"
        done = run(args.binary, "from-html", "-", "-o", out, "--force", data=good)
        check("no tags unless asked for", done.returncode == 0 and b"StructTreeRoot" not in out.read_bytes() and b"pdfuaid" not in out.read_bytes())
        done = run(args.binary, "from-html", "-", "-o", out, "--force", "--pdf-ua", data=good)
        said = done.stderr.decode()
        check("PDF/UA", done.returncode == 0 and b"<pdfuaid:part>1<" in out.read_bytes() and b"<rdf:li xml:lang=\"x-default\">A title<" in out.read_bytes() and "numbered by their depth" in said, said)
        out.unlink()
        done = run(args.binary, "from-html", "-", "-o", out, "--pdf-ua", data=b"<html lang='en, id'><p>x</p>\n<svg width=9 height=9></svg>")
        said = done.stderr.decode()
        check("what PDF/UA lacks", done.returncode == 4 and not out.exists() and "no title" in said and "language" in said and "(line 2)" in said and "nothing was written" in said, said)
        done = run(args.binary, "from-html", "-", "-o", out, "--tagged", data=b"<p>x</p><svg width=9 height=9></svg>")
        check("tags without all that", done.returncode == 0 and out.exists() and not done.stderr, done.stderr.decode())
        # what is not on the paper does not count, every link has words, and rows are equally long
        def tagged(body, *more):
            done = run(args.binary, "from-html", "-", "-o", out, "--force", "--pdf-ua", *more, data=b"<!DOCTYPE html><html lang=en><title>T</title>" + body)
            data = out.read_bytes() if done.returncode == 0 else b""
            return done, data + b"".join(unpacked(data))
        done, data = tagged(b"<style>.s{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)}</style><h1 class=s></h1><h1 hidden>Site</h1><h2>Bill</h2><p>x</p>")
        check("PDF/UA: a heading that is not on the paper", b"/S/H1" in data and b"/S/H2" not in data, done.stderr.decode())
        done, data = tagged(b"<style>.s::before{content:'#'}</style><p id=q><a class=s href='#q'></a>Text <a href='#q'><svg width=9 height=9 aria-hidden=true><path d='M0 0h9v9'/></svg></a></p>")
        check("PDF/UA: a link whose words the style sheet makes", b"/Contents(#)" in data and b"/Contents()" not in data, done.stderr.decode())
        done, data = tagged(b"<table border=1><tr><td colspan=2 rowspan=2>a<tr></tr><tr><td>c<td>d</table>")
        check("PDF/UA: a row without cells", data.count(b"/S/TR") == 2 and b"/RowSpan" not in data, done.stderr.decode())
        # what is turned over several pages: each page turns its own piece, and what sticks out of a page goes on the next one
        def by_page(body, *more):
            done = run(args.binary, "from-html", "-", "-o", out, "--force", *more, data=("<!DOCTYPE html><style>@page{size:400px 300px;margin:50px}body{margin:0;font:16px/20px sans-serif}p{margin:0}</style>" + body).encode())
            return done, [re.findall(r"\bq\d+z\b", x) for x in run(args.binary, "text", out).stdout.decode().split("\f")]
        lines = "".join(f"<p>q{i}z</p>" for i in range(24))
        for name, style, want in (
            ("smaller", "scale(.5);transform-origin:0 0", [(0, 7), (7, 17), (17, 24)]),
            ("smaller to the end", "scale(.5);transform-origin:100% 100%", [(0, 7), (7, 17), (17, 24)]),
            ("lower", "translateY(20px)", [(0, 6), (6, 16), (16, 24)]),
            ("higher", "translateY(-20px)", [(0, 8), (8, 18), (18, 24)]),
            ("moved to the side", "translateX(9px)", [(0, 7), (7, 17), (17, 24)]),
        ):
            done, got = by_page(f"<div style='height:60px'></div><div style='width:200px;transform:{style}'>{lines}</div>")
            check(f"turned over pages: {name}", done.returncode == 0 and got[:3] == [[f"q{i}z" for i in range(a, b)] for a, b in want], (got, done.stderr.decode()))
        done, got = by_page(f"<div style='height:60px'></div><div style='width:200px;transform:scale(1.5);transform-origin:0 0'>{lines}</div>")
        check("turned over pages: larger", done.returncode == 0 and {w for x in got for w in x} == {f"q{i}z" for i in range(24)}, (got, done.stderr.decode()))
        done, got = by_page("<p>q0z</p><p style='transform:translateY(-300px)'>q1z</p>")
        check("moved off the first page", done.returncode == 0 and got[0] == ["q0z"], (got, done.stderr.decode()))
        # text that the author made invisible is not missing, and layers in a line do not meet the text of margin boxes
        done, got = by_page(f"{lines}<p><b style='font-size:0'>q90z</b></p><div style='overflow:hidden;height:20px'><i style='font-size:0'>q91z</i></div>")
        check("text of size 0", done.returncode == 0 and not done.stderr, done.stderr.decode())
        for style in ("mix-blend-mode:multiply", "isolation:isolate", "clip-path:inset(0)"):
            done, got = by_page(f"<style>@page{{@bottom-center{{content:'page ' counter(page)}}}}</style><p>q1z <s style='{style}'>q2z</s></p>")
            check(f"margin boxes and {style}", done.returncode == 0 and got[0] == ["q1z", "q2z"], (done.returncode, got, done.stderr.decode()))
        # markers in the styles of the standard, what follows them, and a style that is not there
        done = run(args.binary, "from-html", "-", "-o", out, "--force", data="".join(f"<ol style='list-style:{s} inside'><li value=2>x</ol>" for s in ("cjk-ideographic", "korean-hangul-formal", "armenian", "georgian", "hiragana", "cjk-heavenly-stem", "ethiopic-numeric", "decimal")).encode())
        if b"no font has" not in done.stderr:
            text = "".join(run(args.binary, "text", out).stdout.decode().split())
            check("markers of lists", text == "二、x이,xԲ.xბ.xい、x乙、x፪/x2.x" and b"not supported" not in done.stderr, (text, done.stderr.decode()))
        for body in ("<ol style='list-style-type:wibble'><li>x</ol>", "<ul style='list-style-type:symbols(\"*\")'><li>x</ul>", "<style>p::before{counter-reset:c 2;content:counter(c,wibble)}</style><p>x"):
            done = run(args.binary, "from-html", "-", "-o", out, "--force", data=body.encode())
            check(f"a style of counters that is not there: {body}", done.returncode == 0 and b"not supported" in done.stderr, done.stderr.decode())

        def chars(body):
            done = run(args.binary, "from-html", "-", "-o", out, "--force", data=("<!DOCTYPE html><meta charset=utf-8><style>@page{size:600px 400px;margin:20px}body{margin:0;font-size:16px}ol,ul{margin:0}</style>" + body).encode())
            fonts = {x.split(b"+")[-1] for x in re.findall(rb"/BaseFont/([^/\s>]+)", b"".join(unpacked(out.read_bytes())))}
            return done, [c for page in json.loads(run(args.binary, "chars", "--json", out).stdout)["pages"] for c in page["chars"] if c["text"].strip()], fonts
        # a marker that reaches higher than the first line takes it down, and the lines after it
        for body, down in (("<ol><li>a<li>b</ol>c", 0), ("<ol><li><p style='margin:0'>a</p><li>b</ol>c", 0)):
            _, low, _ = chars(body)
            _, high, _ = chars("<style>li::marker{font-size:32px}</style>" + body)
            at = [[c["bottom"] for c in x if c["text"] == t][0] for t in "abc" for x in (low, high)]
            steps = [at[i + 1] - at[i] for i in (0, 2, 4)]
            check(f"a tall marker: {body}", steps[0] > 6 and abs(steps[1] - 2 * steps[0]) < 0.1 and abs(steps[2] - steps[1]) < 0.1, steps)
        # punctuation of East Asia: one font, whatever comes first and whatever font the page names, and narrow pairs
        line = "「船，出港。」（早晨）：港口"
        done, _, fonts = chars(f"<p lang=zh style='font-family:Noto Sans CJK SC'>{line}")
        if any(b"NotoSansCJK" in f for f in fonts):
            for lang in ("zh-CN", "zh-TW", "ja"):
                _, first, fonts = chars(f"<p lang={lang}>{line}")
                _, second, _ = chars(f"<p lang={lang}>船{line}")
                check(f"text that begins with a sign: {lang}", len(fonts) == 1 and [round(c["x0"] - first[0]["x0"], 1) for c in first] == [round(c["x0"] - second[1]["x0"], 1) for c in second[1:]], (fonts, [c["x0"] for c in first], [c["x0"] for c in second]))
                for name in ("Microsoft JhengHei", "SimSun", "PMingLiU", "MS Gothic"):
                    _, _, fonts = chars(f"<p lang={lang} style='font-family:{name}'>{line}")
                    check(f"one font for {name} in {lang}", len(fonts) == 1, fonts)
            # the full stop of Taiwan stands in the middle and keeps its width
            wide = [[b["x0"] - a["x0"] for a, b in zip(x, x[1:]) if a["text"] == "。"][0] for x in (chars(f"<p lang={lang}>{line}")[1] for lang in ("zh-CN", "zh-TW"))]
            check("the full stop before a bracket", abs(wide[1] - 2 * wide[0]) < 0.1, wide)
        done, got = by_page("<div style='display:block'><table style='display:block'><thead></thead><tr><td><div style='opacity:.5'>q1z</div></table></div>")
        check("rows after an empty head", got[0] == ["q1z"], got)
        # a column may be narrower than what is in it, and what stands beside it stays
        words = " ".join(f"q{i}z" for i in range(40))
        for cut in ("overflow:hidden", ""):
            done, got = by_page(f"<div style='display:grid;grid-template-columns:1fr 1fr;{cut}'><div style='min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis'>{words}</div><div style='min-width:0'>{words.replace('q', 'q1')}</div></div>")
            check(f"a grid with min-width 0 {cut}", done.returncode == 0 and {f"q1{i}z" for i in range(40)} <= {w for x in got for w in x}, (got, done.stderr.decode()))
        # a picture that is at most as wide as its column does not push the others away
        picture = "<img width=1200 height=300 style='max-width:100%;height:auto' src='data:image/svg+xml,<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"1200\" height=\"300\"/>'>"
        cards = f"<div>{picture}<p>q1z</p></div><div><p>q2z</p></div><div><p>q3z</p></div>"
        for name, body in (
            ("a grid", f"<div style='display:grid;grid-template-columns:repeat(3,1fr);overflow:hidden'>{cards}</div>"),
            ("a row", f"<style>.f>*{{flex:1}}</style><div class=f style='display:flex;overflow:hidden'>{cards}</div>"),
            ("a table", f"<div style='overflow:hidden'><table><tr><td>{picture}<td>q1z<td>q2z<td>q3z</table></div>"),
        ):
            done, got = by_page(body)
            check(f"a sized picture in {name}", done.returncode == 0 and sorted(got[0]) == ["q1z", "q2z", "q3z"], (got, done.stderr.decode()))
        # links and bookmarks: where they lead, their size on a page that is made smaller, and nothing that is not seen
        def links(body, *more):
            done = run(args.binary, "from-html", "-", "-o", out, "--force", *more, data=("<!DOCTYPE html><style>@page{size:600px 400px;margin:40px}body{margin:0;font:16px/20px sans-serif}p,h1,h2{margin:0;font-size:16px}</style>" + body).encode())
            data = b"".join(unpacked(out.read_bytes()))
            boxes = [[float(v) for v in m.split()] for m in re.findall(rb"/Subtype/Link[^>]*?/Rect\[([^\]]*)\]", data)]
            tops = [float(m) for m in re.findall(rb"/Dest\[\d+ 0 R/XYZ [-\d.]+ ([-\d.]+) 0\]", data)]
            return boxes, tops, re.findall(rb"/Title\(([^)]*)\)", data), done.stderr.decode()
        far = "<div style='height:100px'></div>"
        # 40 px of margin, a line of 20 and 100 more: 240 px or 180 points from below
        for name, href, there in (
            ("the name of an anchor", "#t", "<p><a name=t></a>x</p>"), ("in capitals", "#T1", "<p><A NAME=T1>x</A></p>"), ("before a heading", "#t", "<a name=t></a><h2>x</h2>"), ("an id first", "#t", "<p id=t>x</p><p><a name=t>y</a></p>"),
            ("written with %", "#caf%C3%A9", "<p id='caf\u00e9'>x</p>"), ("a name with a blank", "#a%20b", "<p><a name='a b'>x</a></p>"),
        ):
            got = links(f"<p><a href='{href}'>go</a></p>{far}{there}")
            check(f"a link to {name}", len(got[0]) == 1 and len(got[1]) >= 1 and abs(got[1][0] - 180) < 2.5, got)
        for href, count in (("#", 1), ("#top", 1), ("#TOP", 1), ("#nowhere", 0), ("#t1", 0)):
            got = links(f"<p><a href='{href}'>go</a></p>{far}<p id=T1>x</p>")
            check(f"a link to {href}", len(got[0]) == count and got[1] == [300.0] * count, got)
        # 1,040 px in the room for 520 is as small as a page gets: two thirds
        wide = "<div style='position:relative;width:1040px;height:40px'><a href='http://a.b/' style='position:absolute;left:120px;top:0;width:60px;height:30px'>x</a></div>"
        got = links(wide)
        check("a link on a smaller page", len(got[0]) == 1 and all(abs(a - b) < 0.6 for a, b in zip(got[0][0], [30 + 60, 270 - 15, 30 + 90, 270])), got)
        for style, there in (("visibility:hidden", False), ("opacity:0", False), ("font-size:0", False), ("clip-path:inset(100%)", False), ("display:none", False), ("position:absolute;width:1px;height:1px;overflow:hidden", False), ("color:transparent", True), ("opacity:.5", True)):
            got = links(f"<h1>One<a style='{style}' href='#x'>S</a></h1><h2 id=x>Two <span style='{style}'>more</span></h2><h2 style='{style}'>Three</h2>")
            check(f"bookmarks and {style}", got[2] == ([b"OneS", b"Two more", b"Three"] if there else [b"One", b"Two"]) and len(got[0]) == there, got)
        # a link has an area on each page that it reaches, also when something around it moves it, and a goal is where its box has come to
        def areas(body, *more):
            page = "<!DOCTYPE html><html lang=en><title>T</title><style>@page{size:400px 300px;margin:20px}body{margin:0;font:16px/20px sans-serif}p{margin:0}</style>"
            done = run(args.binary, "from-html", "-", "-o", out, "--force", *more, data=(page + body).encode())
            found = json.loads(run(args.binary, "links", "--json", out).stdout)["pages"] if done.returncode == 0 else []
            return [(p["page"], [round(v / 0.75) for v in x["box"]], x["target"]) for p in found for x in p["links"]], done.stderr.decode()

        def near(got, want):
            return len(got) == len(want) and all(a[0] == b[0] and all(v is None or abs(u - v) <= 2 for u, v in zip(a[1], b[1])) for a, b in zip(got, want))

        there = "https://e.org/"
        block = f"<a href='{there}' style='display:block;height:%dpx'>x</a>"
        # the area of the page goes from 20 to 280 and from 20 to 380
        for name, body, want in (
            ("a block", "<div style='height:200px'></div>" + block % 120, [(1, [20, 220, 380, 280]), (2, [20, 20, 380, 80])]),
            ("three pages", "<div style='height:200px'></div>" + block % 400, [(1, [20, 220, 380, 280]), (2, [20, 20, 380, 280]), (3, [20, 20, 380, 100])]),
            ("a box that stands anywhere", f"<div style='position:relative;height:400px'><a href='{there}' style='position:absolute;left:40px;top:250px;width:60px;height:30px'>x</a></div>", [(1, [60, 270, 120, 280]), (2, [60, 20, 120, 40])]),
            ("a line moved over the end", f"<div style='height:235px'></div><div style='transform:translateY(15px)'><p><a href='{there}'>link</a></p></div>", [(1, [20, None, None, 280]), (2, [20, 20, None, None])]),
            ("a line moved to a later page", f"<p><a href='{there}'>link</a></p><p>x</p>".join(("<div style='transform:translateY(300px)'>", "</div>")), [(2, [20, None, None, None])]),
        ):
            got = areas(body)
            check(f"the area of a link: {name}", near(got[0], want), got)
        for down, page in ((0, 1), (-30, 1), (300, 2)):
            got = areas(f"<p><a href='#t'>go</a></p><div style='height:100px'></div><div style='transform:translateY({down}px)'><p id=t>x</p></div>")
            check(f"a goal moved by {down}", [x[2] for x in got[0]] == [f"#page={page}"], got)
        got = links("<p><a href='#t'>go</a></p><div style='transform:translateY(400px)'><p id=t>x</p></div>")
        # 20 + 400 px less the 320 of the first page, and the margin of 40: 140 px of 400
        check("the height of a moved goal", len(got[1]) == 1 and abs(got[1][0] - 195) < 2, got)
        # links in a drawing: what they paint can be clicked, in the pixels of the page, and no more than the drawing shows
        drawing = "<svg width=200 height=100 style='display:block' %s>%s</svg>"
        shape = "<rect x=10 y=20 width=30 height=40 />"
        for name, more, inside, want in (
            ("a shape", "", f"<a href='{there}'>{shape}</a>", [(1, [30, 40, 60, 80])]),
            ("the older name", "", f"<a xlink:href='{there}'>{shape}</a>", [(1, [30, 40, 60, 80])]),
            ("another scale", "viewBox='0 0 100 50'", f"<a href='{there}'>{shape}</a>", [(1, [40, 60, 100, 120])]),
            ("moved in the drawing", "", f"<g transform='translate(50 10)'><a href='{there}'>{shape}</a></g>", [(1, [80, 50, 110, 90])]),
            ("over its edge", "", f"<a href='{there}'><rect x=180 y=80 width=90 height=90 /></a>", [(1, [200, 100, 220, 120])]),
            ("two shapes", "", f"<a href='{there}'>{shape}<circle cx=100 cy=50 r=10 /></a>", [(1, [30, 40, 130, 80])]),
            ("text", "", f"<a href='{there}'><text x=10 y=50 font-size=20>link</text></a>", [(1, [30, None, None, None])]),
            ("in text", "", f"<text x=10 y=50 font-size=20>a <a href='{there}'>link</a> b</text>", [(1, [None, None, None, None])]),
            ("HTML in it", "", f"<foreignObject x=10 y=10 width=150 height=60><p><a href='{there}'>link</a></p></foreignObject>", [(1, [30, None, None, None])]),
            ("nothing seen", "", f"<a href='{there}' opacity=0>{shape}</a><a href='{there}' visibility=hidden>{shape}</a><a href='{there}' display=none>{shape}</a>", []),
            ("no address", "", f"<a>{shape}</a>", []),
            ("a pattern", "", f"<defs><pattern id=p width=9 height=9 patternUnits=userSpaceOnUse><a href='{there}'>{shape}</a></pattern></defs><rect width=90 height=90 fill='url(#p)' />", []),
        ):
            for tags in ((), ("--pdf-ua",)):
                got = areas(drawing % (more + " role=img aria-label=d", inside), *tags)
                check(f"a link in a drawing: {name} {tags}", near(got[0], want) and all(x[2] == there for x in got[0]), got)
        got = areas("<p><a href='#t'>go</a></p><div style='height:300px'></div>" + drawing % ("", "<g id=t><rect width=9 height=9 /></g>"))
        check("a goal in a drawing", [x[2] for x in got[0]] == ["#page=2"], got)
        # small pictures that keep a place: a GIF may have no colours at all, and the only place of one no data
        for name, data in (
            ("no colours", "R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw=="), ("no colours and no end", "R0lGODlhAQABAAAAACwAAAAAAQABAAA="), ("one clear pixel", "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"),
        ):
            done, got = by_page(f"<p>q1z <img width=20 height=20 src='data:image/gif;base64,{data}'> q2z</p>")
            check(f"a GIF with {name}", done.returncode == 0 and not done.stderr and got[0] == ["q1z", "q2z"], done.stderr.decode())
        done, got = by_page("<p>q1z <img src='data:image/gif;base64,R0lGODlhCgAKAAAAACwAAAAACgAKAAA='></p>")
        check("a GIF without its data", done.returncode == 6 and b"damaged" in done.stderr, done.stderr.decode())
        # what is said of a page without an encoding holds for every browser
        for body in ("caf\u00e9".encode("latin-1"), "\u65e5\u672c\u8a9e\u306e\u30da\u30fc\u30b8".encode("shift_jis")):
            done = run(args.binary, "from-html", "-", "-o", out, "--force", data=b"<!DOCTYPE html><p>" + body)
            check("no encoding named", b"windows-1252" in done.stderr and b"as browsers do" not in done.stderr, done.stderr.decode())
        # one selector that is not known makes the whole rule for pages invalid
        for page, left in ((":nth(2)", True), (":first, :nth(2)", True), (":foo", True), (":first, .a", True), (":first", False), ("/**/ :FIRST", False)):
            done, got = by_page(f"<style>@page {page} {{margin:0}}</style><p>q1z</p>")
            check(f"@page {page}", ("not understood" in done.stderr.decode()) == left, done.stderr.decode())
        # a page that asks for more paper than there may be is refused, also when only painting finds out
        page = b"<style>{()}:first-child,:is(a){();margin-top:max(1e30px)</style><v style='display:flex'><x><v style='display:flex'><m><svg>"
        done = run(args.binary, "from-html", "-", "-o", folder / "long.pdf", data=page)
        check("too long", done.returncode == 4 and b"limit_exceeded" in done.stderr and not (folder / "long.pdf").exists(), f"exit {done.returncode}: {done.stderr.decode()[-300:]}")
        # a background placed billions of tiles away
        for place in ("0 1e9%", "1e9% 0", "-1e30px 1e30px"):
            for ground in ("url(data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20width='16'%20height='16'/%3E)", "linear-gradient(red,blue) 0 0/16px 16px"):
                first = ground.split(" 0 0")
                page = f'<div style="width:50px;height:50px;background-image:{first[0]};background-size:16px 16px;background-position:{place}">x</div>'
                done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page.encode())
                check(f"background at {place}", done.returncode == 0, done.stderr.decode()[-300:])
        # a program that is stopped leaves nothing behind, and neither process goes on
        for name, stop in (("SIGTERM", subprocess.Popen.terminate), ("SIGINT", interrupt), ("SIGKILL", subprocess.Popen.kill)):
            stopped = folder / "stopped"
            stopped.mkdir()
            begun = subprocess.Popen([args.binary, "from-html", "-", "-o", stopped / "o.pdf"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     # a job in the background of a shell is born deaf to it; on Windows it can be sent to a group only
                                     **({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"preexec_fn": lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)}))
            begun.stdin.write(b"<style>@page{size:60px 60px;margin:0}</style>" + b"<div style='position:absolute;height:3e6px;border:1px solid'>a</div>" * 60)
            begun.stdin.close()
            # it is at work, and has some more to do on any computer
            running = second_process(begun.pid, 0.05) is not None
            stop(begun)
            # its output ends when the second process is gone as well
            begun.stdout.read()
            begun.wait(timeout=20)
            check(f"stopped by {name}", running and not list(stopped.iterdir()), (running, begun.returncode, list(stopped.iterdir())))
            shutil.rmtree(stopped)
        # paper
        for extra, size in (([], "595"), (["--paper", "letter"], "612"), (["--paper", "100mmx50mm"], "283"), (["--landscape"], "841")):
            run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", *extra, data=b"<p>x")
            info = run(args.binary, "info", folder / "o.pdf").stdout.decode()
            check(" ".join(extra) or "A4", size in info, info)

        def places(html, *extra):
            run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", *extra, data=("<!DOCTYPE html><meta charset=utf-8>" + html).encode())
            pages = json.loads(run(args.binary, "words", "--json", folder / "o.pdf").stdout)["pages"]
            return {w["text"]: (w["x0"] / 0.75, w["bottom"] / 0.75) for p in pages for w in p["words"]}

        # paper that no rule names counts in whole points, as in browsers: A4 is 596 wide, and a margin of a centimetre 28; in rules it is as it is
        ends = "<style>%sbody{margin:0}p{margin:0;text-align:right}</style><p>%s</p><div style='position:fixed;right:0'>\u00e9</div>"
        flow = places(ends % ("", "e"))
        # the area is 720.01 pixels wide: text has 721, what stands against the page 720
        check("A4 as an option", abs(flow["e"][0] - flow["\u00e9"][0] - 1) < 0.02, flow)
        check("the usual margins", places("<style>body{margin:0}</style>e") == places("<style>body{margin:0}</style>e", "--margin", "1cm"))
        named = places(ends % ("@page{size:a4}", "e"))
        check("A4 in a rule", abs(flow["e"][0] - named["e"][0] - 1) < 0.02, (flow, named))
        # letters are kerned over the ends of elements, but not over an edge
        whole = places("To, Av. end")
        for apart in ("T<i style='font-style:normal'>o</i>, A<a>v</a>. end", "<b style='font-weight:400;color:red'>T</b>o, <a>Av</a>. end"):
            check("kerning over elements", abs(places(apart)["end"][0] - whole["end"][0]) < 0.02, (places(apart), whole))
        # a missing picture keeps 16 pixels for the sign of browsers; its words, or its title, are in a box of their own
        found = places("<style>body{margin:0}</style><img src=no.png alt=one width=300> two<br><img src=no.png title=three><br><img src=no.png alt=''>four<br><img src=no.png>five<br><img>six")
        begins = {k: round(v[0] - found["four"][0], 1) for k, v in found.items()}
        check("places of missing pictures", begins["one"] == begins["three"] == begins["five"] == 16 and begins["six"] == 0 and begins["two"] < 100, begins)
        # balanced lines inside of balanced lines are not tried again and again
        deep = "a word or two " * 9
        for _ in range(30):
            deep = f"<span style='display:inline-block;max-width:95%'>a word or two {deep}</span>"
        begun = spent()
        run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<div style='text-wrap:balance'>{deep}</div>".encode())
        check("balance in balance", spent() - begun < 5, spent() - begun)
        # words in the margins stand around the area in whole pixels
        page = places("<style>@page{size:400.5px 300.5px;margin:40.3px;@bottom-right-corner{content:'c';text-align:left}@bottom-left{content:'l'}}body{margin:0}</style>b")
        check("margin boxes", abs(page["c"][0] - page["l"][0] - 320) < 0.02, page)
        # media queries see the whole sheet, less the margins that the user names and never those of the page, over the scale
        steps = "<style>%s" + "".join(f"@media (min-width:{n}px){{b::after{{content:'w{n}'}}}}" for n in (300, 602, 603, 720, 721, 794, 796, 1122, 1588, 1592)) + "</style><b></b>"
        for how, rule, want in (([], "", 794), ([], "@page{margin:3cm;size:A5}", 794), (["--margin", "1in"], "", 602), (["--margin", "0.4in"], "@page{margin:1in}", 720), (["--landscape"], "", 1122), (["--scale", "0.5"], "", 1588), (["--margin", "1in", "--scale", "0.8"], "", 721)):
            check(f"the width that media queries see {how} {rule}", list(places(steps % rule, *how)) == [f"w{want}"], places(steps % rule, *how))
        # the content is printed larger or smaller, the margins stay
        half, full = (places("<style>body{margin:0}p{margin:0;height:100px}div{width:100%;text-align:right}</style><p>one</p><p>two</p><div>right</div>", "--margin", "1in", "--scale", n) for n in ("0.5", "1"))
        check("half as large", abs(half["one"][0] - full["one"][0]) < 0.02 and abs((half["two"][1] - half["one"][1]) * 2 - (full["two"][1] - full["one"][1])) < 0.1, (half, full))
        # a background that shows only through the letters: they are cut out of it, and can be read once
        title = "background:linear-gradient(90deg,red,blue);-webkit-background-clip:text;"
        for name, style in (("clear", "color:transparent"), ("clear fill", "-webkit-text-fill-color:transparent"), ("half", "color:rgba(0,0,0,.5)"), ("covered", "color:red")):
            run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<h1 style='{title}{style}'>Big title</h1>".encode())
            text = run(args.binary, "text", folder / "o.pdf").stdout.decode()
            check(f"letters over a gradient, {name}", text.split() == ["Big", "title"], text)
            content = b"".join(unpacked((folder / "o.pdf").read_bytes()))
            check(f"the gradient in the letters, {name}", (b" sh" in content) == (name != "covered") and (b"3 Tr" in content) == name.startswith("clear"), name)
        # also inside of a box that cuts off what looks out: its content is painted in two goes, the backgrounds and then the letters, each in a clip of its own
        inside = f"<h1 style='{title}color:transparent;margin:0'>Big title</h1>"
        for name, page in (
            ("hidden", f"<div style='overflow:hidden'>{inside}</div>"), ("auto, with round corners", f"<div style='overflow:auto;border-radius:9px'>{inside}</div>"), ("two of them", f"<div style='overflow:hidden'><div style='overflow:clip'>{inside}</div></div>"),
            ("turned", f"<div style='overflow:hidden;transform:rotate(3deg)'>{inside}</div>"), ("in something turned", f"<div style='transform:rotate(3deg)'><div style='overflow:hidden'>{inside}</div></div>"), ("faded", f"<div style='overflow:hidden;opacity:.5'>{inside}</div>"),
            ("a cell", f"<table><td style='overflow:hidden'>{inside}</table>"), ("a part of a line", f"<div style='overflow:hidden'><p>x <span style='{title}color:transparent'>Big title</span></div>"), ("over the end of a page", f"<style>@page{{size:200px 100px;margin:0}}h1{{width:90px}}</style><div style='overflow:hidden'><div style='height:60px'></div>{inside}</div>"),
        ):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"{page}<p>x".encode())
            text = run(args.binary, "text", folder / "o.pdf").stdout.decode()
            content = b"".join(unpacked((folder / "o.pdf").read_bytes()))
            check(f"letters over a gradient in a box with overflow: {name}", r.returncode == 0 and [w for w in text.split() if w != "x"] == ["Big", "title"] and b" sh" in content and b"3 Tr" in content, (r.returncode, r.stderr, text))
        # lines after the last one that is asked for are not there, and an ellipsis says so
        some = " ".join(f"w{n}" for n in range(40))
        cut = places(f"<div style='width:120px;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden'>{some}</div>after")
        rows = {round(at[1]) for w, at in cut.items() if w != "after"}
        check("clamped lines", len(rows) == 2 and any(w.endswith("\u2026") for w in cut) and "w39" not in cut and "after" in cut, cut)
        # it goes to the next page as a whole
        clamp = "display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden;width:120px"
        for extra, wanted in ((0, 1), (30, 2)):
            run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<style>@page{{size:300px 200px;margin:0}}body{{margin:0;font:16px/20px serif}}</style><div style='height:{140 + extra}px'></div><div style='{clamp}'>{some}</div>".encode())
            pages = json.loads(run(args.binary, "words", "--json", folder / "o.pdf").stdout)["pages"]
            check(f"clamped lines at the end of a page, {extra}", [bool(p["words"]) for p in pages] == [True] * (wanted == 1) + [False, True] * (wanted == 2), pages)
        # rules and lengths that go by the size of a container: styles are worked out until they fit the sizes that they lead to
        boxes = "<style>@page{size:800px 600px;margin:0}body{margin:0;font:10px serif}p{margin:0}.c{container-type:inline-size}%s</style>%s"
        for name, rules, inside, wanted in (
            ("its width", "@container (min-width:300px){p{margin-left:50px}}", "<div class=c style='width:300px'><p>a</div><div class=c style='width:299px'><p>b</div><p>c", {"a": 50, "b": 0, "c": 0}),
            ("names", ".n{container-name:x y}@container y (width>10px){p{margin-left:50px}}@container z (width>10px){p{margin-left:70px}}", "<div class='c n'><div class=c><p>a</div></div><div class=c><p>b</div>", {"a": 50, "b": 0}),
            ("one in the other", ".d{width:400px}@container (min-width:500px){.d{width:200px}}@container (max-width:200px){.e{width:100px}}@container (max-width:100px){p{margin-left:50cqw}}", "<div class=c><div class='c d'><div class='c e'><p>a</div></div></div>", {"a": 50}),
            ("nested rules", "@container (min-width:100px){div{& p{margin-left:10px}@container (min-width:300px){& p{margin-left:20px}}}}", "<div class=c style='width:200px'><p>a</div><div class=c style='width:400px'><p>b</div>", {"a": 10, "b": 20}),
            ("what stands before", ".c::before{content:'x'}@container (min-width:300px){.c::before{margin-left:30px}}", "<div class=c style='width:300px'></div><div style='position:absolute;top:50px;left:0' class=c>b</div>", {"x": 30, "xb": 0}),
            ("heights", ".s{container-type:size;height:80px}@container (min-height:80px){p{margin-left:10cqh}}", "<div class='c s'><p>a</div><div class=c style='height:90px'><p>b</div>", {"a": 8, "b": 0}),
            ("its content does not count", ".f{display:flex}@container (min-width:1px){p{margin-left:50px}}", "<div class=f><div class=c><p>a</div><i>b</i></div>", {"ab": 0}),
        ):
            found = places(boxes % (rules, inside))
            check(f"containers: {name}", all(abs(found.get(w, (-1,))[0] - x) < 0.1 for w, x in wanted.items()), found)
        deep = "<p>a"
        for _ in range(40):
            deep = f"<div class=c>{deep}</div>"
        check("containers forty deep", "a" in places(boxes % ("@container (min-width:1px){.c{margin-left:1px}}", deep)))
        # the containers are measured first; what there is to say about the text is said all the same, and once
        plain = "<div class=c><p>a\U0010fffd</p></div><p>\U0010fffd\u1c5a"
        told = []
        for rules in ("", "@container (min-width:1px){p{margin-left:9px}}", "@container (min-width:9000px){p{margin-left:9px}}"):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=("<!DOCTYPE html><meta charset=utf-8>" + boxes % (rules, plain)).encode())
            told.append((r.returncode, sorted(r.stderr.splitlines())))
        check("containers: characters that no font has", told[0][0] == 6 and len(told[0][1]) == 2 and told[0] == told[1] == told[2], told)
        def streams(data):
            # short ones are not packed
            for part in re.findall(rb"stream\r?\n(.*?)endstream", data, re.S):
                try:
                    yield zlib.decompressobj().decompress(part)
                except zlib.error:
                    yield part

        # filters change the colours that are written; text and pictures stay what they are
        def filtered(style, body, *extra):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", *extra, data=f"<!DOCTYPE html><html lang=en><meta charset=utf-8><title>T</title><div style='{style}'>{body}</div>".encode())
            data = (folder / "o.pdf").read_bytes() if r.returncode == 0 else b""
            return r, data, data + b"\n".join(unpacked(data))

        r, data, content = filtered("filter:grayscale(1)", "<p style='color:#f00'>word")
        check("filter: a colour", r.returncode == 0 and not r.stderr and re.search(rb"\.212 g\b", content) and b" rg" not in content, (r.returncode, r.stderr, content[-300:]))
        r, data, content = filtered("filter:grayscale(1)", "<p style='color:#f00;filter:invert(1)'>word")
        check("filter: one in the other", re.search(rb"\.78[89] g\b", content), content[-300:])
        # inside of something filtered or turned a fixed box stays with that, and not with the page
        for style, there in (("filter:grayscale(0)", True), ("transform:scale(1)", True), ("", False)):
            r, data, content = filtered(f"margin:100px;width:200px;height:100px;{style}", "<b style='position:fixed;left:0;top:0;width:40px;height:20px;background:#f00'></b>")
            at = re.search(rb"1 0 0 rg\n([\d.]+) ([\d.]+) 40 20 re", content)
            check(f"a fixed box in one with '{style}'", at and (float(at[1]) >= 100) == there, at)
        # the shadows of a page: where each picture is painted, x, y, width and height in pixels of the page, and its samples
        def shades(data, content):
            masks = {}
            for num, w, h, mask in re.findall(rb"(\d+) 0 obj\n?<<[^>]*/Width (\d+)/Height (\d+)[^>]*/SMask (\d+) 0 R", data):
                if (w, h) != (b"1", b"1"):
                    continue
                one = re.search(rb"(?:^|\n)" + mask + rb" 0 obj\n?<<([^>]*)>>\n?stream\r?\n(.*?)\r?\n?endstream", data, re.S)
                samples = zlib.decompressobj().decompress(one[2]) if b"FlateDecode" in one[1] else one[2]
                masks[num] = (int(re.search(rb"/Width (\d+)", one[1])[1]), samples)
            out = []
            for w, h, x, y, num in re.findall(rb"([\d.]+) 0 0 -([\d.]+) ([-\d.]+) ([-\d.]+) cm\n?/[A-Za-z]+(\d+) Do", content):
                if masks.get(num):
                    out.append((float(x), float(y) - float(h), float(w), float(h), *masks[num]))
            return out

        # a shadow holds no text that any reader finds: it is a picture
        for name, style, body in (
            ("letters", "color:#f00;filter:drop-shadow(2px 2px 3px rgb(0 0 0/.5)) drop-shadow(1px 1px #00f)", "<p>shadowed"), ("a card", "background:#fff;padding:9px;filter:drop-shadow(0 2px 3px #0008)", "<p>shadowed"),
            ("a card with a tail", "background:#fff;padding:9px;filter:drop-shadow(0 2px 3px #0008)", "<i style='position:absolute;margin:-20px'>x</i><p>shadowed"), ("a drawing", "filter:drop-shadow(0 2px 3px #0008)", "<svg width=90 height=20><text y=15>shadowed</text></svg>"),
            ("something faded", "opacity:.5;filter:drop-shadow(0 2px 3px #0008)", "<p>shadowed"), ("one in the other", "filter:drop-shadow(0 2px 3px #0008)", "<p style='filter:drop-shadow(1px 1px red)'>shadowed"),
            ("a drawing with a gradient", "filter:drop-shadow(0 2px 3px #0008)", "<svg width=90 height=20><linearGradient id=g><stop stop-color=red /><stop offset=1 stop-color=blue /></linearGradient><text y=15 fill='url(#g)'>shadowed</text></svg>"),
            ("a drawing with an outline", "filter:drop-shadow(0 2px 3px #0008)", "<svg width=90 height=20><text y=15 stroke=red fill=none>shadowed</text></svg>"), ("an outline", "filter:drop-shadow(0 2px 3px #0008);-webkit-text-stroke:1px red;color:transparent", "<p>shadowed"),
        ):
            r, data, content = filtered(style, body)
            shown = sum(bool(re.search(rb"[)\]>] ?T[jJ]", part)) for part in streams(data))
            found = [run(args.binary, "text", folder / "o.pdf").stdout.count(b"shadowed")]
            if shutil.which("pdftotext"):
                found.append(subprocess.run(["pdftotext", folder / "o.pdf", "-"], capture_output=True).stdout.count(b"shadowed"))
            check(f"filter: the words of {name} are there once", r.returncode == 0 and not r.stderr and shown == 1 and set(found) == {1} and len(shades(data, content)) >= 1, (r.returncode, r.stderr, shown, found, len(shades(data, content))))
        # what is kept for the next time it is painted knows the filter: signs that a font has as pictures, and drawings
        logo = "data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 width=%229%22 height=%229%22%3E%3Cpath fill=%22red%22 d=%22M0 0h9v9z%22/%3E%3C/svg%3E"
        for order in (("grayscale(1)", "none"), ("none", "grayscale(1)")):
            r, data, content = filtered("", "".join(f"<p style='filter:{f}'>\U0001f389<img src='{logo}'></p>" for f in order))
            signs = len(re.findall(rb"/Subtype/Image[^>]*/ColorSpace *(?:\d+ 0 R|\[ */Indexed *\d+ 0 R)", data)), len(re.findall(rb"/Subtype/Image[^>]*/ColorSpace *(?:/DeviceRGB|\[ */Indexed */DeviceRGB)", data))
            check(f"filter: {order[0]} and then {order[1]}", b"1 0 0 rg" in content and re.search(rb"\.21[23] g\b", content) and signs in ((1, 1), (0, 0)), (signs, r.stderr))
        # filters work one after the other, and the whole is faded and blended as one
        def rows(style):
            r, data, content = filtered("width:40px;height:30px;background:#f00;" + style, "")
            return r, data, content
        for name, style, want in (("one", "filter:drop-shadow(9px 0 .3px #00f)", [(49, 30)]), ("three, each from the ones before", "filter:drop-shadow(9px 0 .3px #00f) drop-shadow(0 9px .3px #0f0) drop-shadow(9px 9px .3px #ff0)", [(49, 30), (49, 39), (58, 48)])):
            r, data, content = rows(style)
            # the right and the lower edge of each, from the corner of the box, 8 px inside of the margins of 1 cm
            ends = sorted((round(x + w - 45.8), round(y + h - 45.8)) for x, y, w, h, *_ in shades(data, content))
            check(f"filter: shadows: {name}", len(ends) == len(want) and all(abs(p - q) <= 3 for e, f in zip(ends, sorted(want)) for p, q in zip(e, f)) and not r.stderr, (ends, r.stderr))
        for name, style, forms in (("faded", "opacity:.5;filter:drop-shadow(9px 0 #00f)", 2), ("faded by the last filter", "filter:drop-shadow(9px 0 #00f) opacity(.5)", 2), ("faded by the first", "filter:opacity(.5) drop-shadow(9px 0 #00f)", 1), ("blended", "mix-blend-mode:multiply;filter:drop-shadow(9px 0 #00f)", 2)):
            r, data, content = rows(style)
            check(f"filter: a shadow and what throws it, {name}", content.count(b"/Subtype/Form") == forms and not r.stderr, (content.count(b"/Subtype/Form"), r.stderr))
        r, data, content = filtered("", "<p>before <b style='filter:invert(1);color:#fff'>inline</b> <a style='filter:grayscale(1);color:#f00'>link</a> after")
        check("filter: inline elements", content.count(b"/Subtype/Form") == 2 and b"1 0 0 rg" not in content and re.search(rb"\.21[23] g\b", content) and not r.stderr, r.stderr)
        for value, said in (("blur(2px)", 0), ("blur(-2px)", 1), ("url(#a)", 0), ("url(other.svg#a)", 1), ("blur(0)", 0), ("none", 0), ("grayscale(-1)", 1), ("drop-shadow(1px)", 1), ("opacity(50%) sepia()", 0)):
            r, data, content = filtered(f"filter:{value}", "<p>x")
            check(f"filter: {value}", r.returncode == 0 and r.stderr.count(b"'filter' is not supported") == said, r.stderr)
        # things that look the same share a picture, and none is left out on a page as people write them
        r, data, content = filtered("", "<div style='width:80px;height:30px;background:#06c;border-radius:4px;filter:drop-shadow(0 2px 3px #0008)'>card</div>" * 88)
        check("filter: the shadows of boxes that are alike", r.returncode == 0 and not r.stderr and b"/SMask<<" not in content and len(shades(data, content)) >= 88 and 2 <= data.count(b"/Subtype/Image") <= 40, (r.stderr, data.count(b"/Subtype/Image")))
        icon = "<svg width=22 height=22 style='filter:drop-shadow(0 1px 1px #0006)'><circle cx=11 cy=11 r=9 fill='#06c'/></svg>"
        r, data, content = filtered("", f"<div style='width:220px;height:130px;background:#fff;float:left;margin:9px;filter:drop-shadow(0 2px 4px #0004)'>{icon} card</div>" * 200)
        check("filter: 200 cards with icons keep their shadows", r.returncode == 0 and not r.stderr and len(shades(data, content)) >= 400 and len(data) < 400_000, (r.returncode, r.stderr, len(shades(data, content)), len(data)))
        # the shadow has the shape of what is painted
        def png(width, height, clear=0):
            # the last `clear` columns are clear
            row = b"\0" + b"\xc0\x30\x30\xff" * (width - clear) + b"\0\0\0\0" * clear
            parts = [(b"IHDR", width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x06\0\0\0"), (b"IDAT", zlib.compress(row * height)), (b"IEND", b"")]
            return b"\x89PNG\r\n\x1a\n" + b"".join(len(d).to_bytes(4, "big") + kind + d + zlib.crc32(kind + d).to_bytes(4, "big") for kind, d in parts)

        wide = "data:image/png;base64," + base64.b64encode(png(40, 10)).decode()
        for fit, height in (("contain", 10), ("fill", 90)):
            r, data, content = filtered("", f"<img src='{wide}' style='width:40px;height:90px;object-fit:{fit};filter:drop-shadow(0 0 .3px #000)'>")
            seen = [round(h) for _, _, _, h, *_ in shades(data, content)]
            check(f"filter: the shadow of a picture with object-fit: {fit}", len(seen) == 1 and abs(seen[0] - height) <= 4 and not r.stderr, (seen, r.stderr))
        half = "data:image/png;base64," + base64.b64encode(png(80, 40, 50)).decode()
        r, data, content = filtered("", f"<img src='{half}' style='filter:drop-shadow(0 0 .3px #000)'>")
        seen = [(round(w), round(h)) for _, _, w, h, *_ in shades(data, content)]
        check("filter: the shadow of a picture with clear parts", len(seen) == 1 and abs(seen[0][0] - 30) <= 4 and abs(seen[0][1] - 40) <= 4 and not r.stderr, (seen, r.stderr))
        thin, thick = (sum(shades(*filtered(f"font:bold 40px sans-serif;color:{color};-webkit-text-stroke:{line} red;filter:drop-shadow(0 0 .3px #000)", "HH")[1:])[-1][5]) for color, line in (("#000", "0"), ("#000", "6px")))
        check("filter: the shadow of letters with a line around them", thick > 1.2 * thin, (thin, thick))
        r, data, content = filtered("filter:drop-shadow(0 0 20px #000)", "<p>much text of a page. " * 400)
        check("filter: a page of text in a shadow", r.returncode == 0 and not r.stderr and len(shades(data, content)) >= 1 and len(data) < 400_000, (r.stderr, len(shades(data, content)), len(data)))
        r, data, content = filtered("width:80px;filter:drop-shadow(0 2px 3px #0008)", "<p style='rotate:9deg'>turned")
        check("filter: a shadow of something turned", r.returncode == 0 and not r.stderr and len(shades(data, content)) == 1, r.stderr)
        r, data, content = filtered("filter:drop-shadow(0 1px 2px #0003) sepia(1)", "<h1>Head</h1><p>text <b style='filter:invert(1)'>bold</b>", "--pdf-ua")
        check("filter: in a tagged file", r.returncode == 0, r.stderr)
        # a shadow with sharp edges is the thing once more in one colour; its letters are shapes and no text
        r, data, content = filtered("width:200px;filter:drop-shadow(4px 4px 0 #00f)", "<h1>Sharp</h1>")
        check("filter: a sharp shadow", r.returncode == 0 and not r.stderr and b"/SMask" not in data and run(args.binary, "text", folder / "o.pdf").stdout.split() == [b"Sharp"] and b"0 0 1 rg" in content, r.stderr)
        # a long document needs about as long as without shadows when its boxes cover themselves, and a few times as long when letters throw them; none is missing
        page = "<section style='break-after:page;height:900px;overflow:hidden;%s'>" + "<p>many words on each of the pages of a long report. " * 40 + "</section>"
        spent_by = {}
        for name, style in (("none", ""), ("boxes", "background:#fff;filter:drop-shadow(0 1px 3px #0008)"), ("letters", "filter:drop-shadow(0 1px 3px #0008)")):
            start = spent()
            r, data, content = filtered("", (page % style) * 150)
            spent_by[name] = spent() - start
            check(f"filter: 150 pages, {name}", r.returncode == 0 and not r.stderr and len(data) < 4_000_000, (r.returncode, r.stderr, len(data)))
        check("filter: the time of 150 pages in shadows", spent_by["boxes"] < 4 * spent_by["none"] + 1 and spent_by["letters"] < 5, spent_by)
        # letters keep a shadow as fine as they are on every page that has one; beyond the bound it is left out, which is told, and headings after that have theirs
        report = "".join(f"<p>{' '.join(f'report{k * 7 % 89} {k * n % 997}' for k in range(40))}" for n in range(1, 1100))
        start = spent()
        r, data, content = filtered("", f"<div style='font:13px sans-serif;filter:drop-shadow(1px 1px 2px #000)'>{report}</div><div style='break-before:page'><h1 style='filter:drop-shadow(1px 1px 2px #000)'>Last</h1></div>")
        wide = [one[4] for one in shades(data, content)]
        found = run(args.binary, "text", folder / "o.pdf").stdout
        check("filter: letters in a long document", r.returncode == 0 and b"some are left out" in r.stderr and len(wide) > 30 and sum(w < 500 for w in wide) <= 1 and found.count(b"report") == 40 * 1099 and min(wide) < 300 and spent() - start < 12, (r.returncode, r.stderr, wide, found.count(b"report"), spent() - start))
        # work and room have a bound: shadows become coarse, and in the end are left out, which is told and is no loss of content
        r, data, content = filtered("", "<div style='position:absolute;inset:0;filter:drop-shadow(0 0 9px red) drop-shadow(1px 0 #000)'>x<p style='margin-top:900px'>y</div>" * 300)
        check("filter: many large shadows, all alike", r.returncode == 0 and not r.stderr and len(data) < 1_000_000, (r.returncode, r.stderr, len(data)))
        r, data, content = filtered("", "".join(f"<div style='position:absolute;inset:0;filter:drop-shadow(0 0 9px red) drop-shadow(1px 0 2px #000)'>x{k}<p style='margin-top:{900 - k}px'>y</div>" for k in range(1500)))
        check("filter: too many large shadows are told", r.returncode == 0 and b"some are left out" in r.stderr and len(data) < 6_000_000, (r.returncode, r.stderr, len(data)))
        for depth in (2, 100, 400):
            r, data, content = filtered("", "<div style='filter:drop-shadow(1px 1px 2px #000)'>" * depth + "deep words " * 5000)
            check(f"filter: {depth} shadows, one in the other", r.returncode == 0 and len(data) < 6_000_000 and (depth > 2 or not r.stderr), (r.returncode, r.stderr, len(data)))
        # what lies on top: boxes of one size in one place, each in a colour of its own; the last one that is painted is the one to be seen, as in Chromium's print
        def painted(body):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<!DOCTYPE html><title>T</title><style>.f{{display:flex}}.g{{display:grid}}.a{{position:absolute;inset:0}}.r{{position:relative}}.o{{margin-right:-40px}}i{{display:block;width:40px;height:40px}}</style><div style='position:relative;width:40px;height:40px'>{body}</div>".encode())
            content = (folder / "o.pdf").read_bytes() + b"\n".join(unpacked((folder / "o.pdf").read_bytes()))
            colors = {b"1 0 0": "red", b"0 1 0": "lime", b"0 0 1": "blue"}
            shown = lambda part: [colors.get(c, "group") for c in re.findall(rb"\n(1 0 0|0 1 0|0 0 1)(?= rg\n[-\d. ]+ re)|(?<= )Do\n", part)]
            # what is in a group is painted where that is put on the page
            parts = [shown(part) for part in streams((folder / "o.pdf").read_bytes())]
            page = max(parts, key=lambda part: ("group" in part, len(part)), default=[])
            apart = [c for part in parts if part is not page for c in part]
            return [apart[0] if c == "group" and apart else c for c in page]

        red, lime, blue = ("background:#f00", "background:#0f0", "background:#00f")
        for name, body, top in (
            ("a title behind its background, flex", f"<div class=f><i class=a style='{red}'></i><i class=r style='{lime}'></i></div>", "lime"), ("the same in a grid", f"<div class=g><i class=a style='{red}'></i><i class=r style='{lime}'></i></div>", "lime"),
            ("the same in a block", f"<div><i class=a style='{red}'></i><i class=r style='{lime}'></i></div>", "lime"), ("one in something behind it", f"<div class=f><i class=a style='{red}'></i><div><i class=r style='{lime}'></i></div></div>", "lime"),
            ("z-index 0 and auto", f"<div class=f><i class=a style='{red};z-index:0'></i><i class=r style='{lime}'></i></div>", "lime"), ("z-index 1", f"<div class=f><i class=a style='{red};z-index:1'></i><i class=r style='{lime}'></i></div>", "red"),
            ("opacity", f"<div class=f><i class=a style='{red}'></i><i style='{lime};opacity:.999'></i></div>", "lime"), ("transform", f"<div class=g><i class=a style='{red}'></i><i style='{lime};transform:translate(0,0)'></i></div>", "lime"), ("filter", f"<div class=f><i class=a style='{red}'></i><i style='{lime};filter:opacity(.999)'></i></div>", "lime"),
            ("nothing that lifts it", f"<div class=f><i class=a style='{red}'></i><i style='{lime}'></i></div>", "red"), ("order of items", f"<div class=f><i class=r style='{red};order:1;margin-left:-40px'></i><i class=r style='{lime}'></i></div>", "red"),
            ("order does not count out of the flow", f"<div class=f><i class=a style='{red};order:1'></i><i class=r style='{lime}'></i></div>", "lime"), ("but for what is in an item", f"<div class=f><div style='order:1'><i class=a style='{red}'></i></div><i class=r style='{lime}'></i></div>", "red"),
            ("a table", f"<table style='border-spacing:0' class=r><caption class=a style='{red}'></caption><td style='padding:0'><i class=r style='{lime}'></i></table>", "lime"), ("items one over the other, each as a whole", f"<div class=f><div class=o><i style='{red}'></i></div><i style='{lime}'></i></div>", "lime"),
            ("words in a layer", f"<i class=a style='{red}'></i><span class=r style='{lime}'>w</span>", "lime"), ("words in none", f"<i class=a style='{red}'></i><span style='{lime}'>w</span>", "red"), ("words before the box", f"<span class=r style='{lime}'>w</span><i class=a style='{red}'></i>", "red"),
            ("words with z-index 1 before the box", f"<span class=r style='{lime};z-index:1'>w</span><i class=a style='{red}'></i>", "lime"), ("words below", f"<div class=r style='z-index:0'><span class=r style='{lime};z-index:-1'>w</span><span style='{red}'>w</span></div>", "red"),
            ("words in a layer of another", f"<i class=a style='{red}'></i><b class=r>w<span class=r style='{lime}'>w</span></b>", "lime"), ("a box in words in a layer", f"<i class=a style='{red}'></i><span class=r style='z-index:1'>w<i style='{lime};display:inline-block'></i></span>", "lime"),
            ("a box out of the flow in words with z-index 1", f"<span class=r style='{red};z-index:1'>w<i class=a style='{lime}'></i></span>", "lime"), ("a box below in them", f"<span class=r style='{lime};z-index:1'>w<i class=a style='{red};z-index:-1'></i></span>", "lime"),
            ("a box in words with a filter", f"<div class=r style='{red};width:40px;height:40px'><span style='filter:sepia(0)'>w<i style='{lime};position:absolute;left:0;top:0'></i></span></div>", "lime"),
            ("words over what stands out of a box below them", f"<span style='{lime};position:relative;z-index:0'>wwww<b class=a style='z-index:-1;left:200px'><span style='{red};position:relative;left:-200px'>w</span></b></span>", "lime"),
            ("words with opacity", f"<i class=a style='{red}'></i><span style='{lime};opacity:.999'>w</span>", "lime"), ("words with opacity before the box", f"<span style='{lime};opacity:.999'>w</span><i class=a style='{red}'></i>", "red"),
            ("words with a blend mode", f"<i class=a style='{red}'></i><span style='{lime};mix-blend-mode:multiply'>w</span>", "lime"), ("words in order, when nothing covers them", f"<span class=r style='{lime}'>w</span><span style='{red}'>w</span>", "red"),
            ("will-change", f"<div style='will-change:transform;{red}'><i style='position:absolute;inset:0;z-index:-1;{lime}'></i></div>", "lime"), ("contain", f"<div style='contain:layout;{red}'><i style='position:absolute;inset:0;z-index:-1;{lime}'></i></div>", "lime"), ("neither", f"<div style='{red}'><i style='position:absolute;inset:0;z-index:-1;{lime}'></i><i></i></div>", "red"),
        ):
            seen = painted(body)
            check(f"on top: {name}", seen and seen[-1] == top, seen)
        # thousands of contexts, one in the other, take no more room than as many beside each other
        # Windows has neither sh nor such a limit: there it only has to end well
        limited = [] if sys.platform == "win32" else ["sh", "-c", 'ulimit -v 400000; exec "$0" "$@"']
        r = subprocess.run([*limited, str(args.binary), "from-html", "-", "-o", str(folder / "o.pdf"), "--force"], input=("<title>T</title><i style='position:absolute;inset:0'></i>" + "<span style='position:relative;z-index:1'>x " * 12000).encode(), capture_output=True)
        check("on top: 12,000 contexts, one in the other", r.returncode in (0, 6) and (folder / "o.pdf").stat().st_size > 1000, (r.returncode, r.stderr[-200:]))
        # a box out of the flow in an inline element: cut off by what is around that, and placed from where the element begins, also when that goes on in the next line
        for name, body, clips in (
            ("cut off", "<section style='overflow:hidden;width:90px'>a <span style='position:relative'>b <i style='position:absolute;left:0;top:0;width:200px;height:9px;background:#0f0'></i></span></section>", True),
            ("in a filter", "<section style='overflow:hidden;width:90px'>a <span style='filter:sepia(0)'>b <i style='position:absolute;left:0;top:0;width:200px;height:9px;background:#0f0'></i></span></section>", True),
            ("over two lines", "<section style='width:90px;font:20px monospace'>aaa <span style='position:relative'>bb cccccc<i style='position:absolute;left:0;top:0;width:30px;height:9px;background:#0f0'></i></span></section>", False),
        ):
            r, data, content = filtered("", body)
            at = [float(x) for x in re.findall(rb"0 1 0 rg\n([\d.]+) [\d.]+ (?:200|30) 9 re", content)]
            # one clip is that of the page
            check(f"a box in words, {name}", r.returncode == 0 and not r.stderr and len(at) == 1 and at[0] > 50 and (content.count(b"W n") > 1) == clips, (r.stderr, at, content.count(b"W n")))
        # a heading with a gradient in its letters throws the shadow of these, and goes through a mask: also in a box with overflow, and inside of something that has both
        heading = "<h1 style='margin:0;font:bold 30px sans-serif;background:linear-gradient(90deg,red,blue);-webkit-background-clip:text;color:transparent%s'>Title</h1>"
        fade, drop, clip = "mask-image:linear-gradient(#000,transparent)", "filter:drop-shadow(0 3px 2px #0008)", "overflow:hidden"
        for name, body, shadow, mask in (
            ("a shadow", heading % f";{drop}", 1, 0), ("a mask", heading % f";{fade}", 0, 1), ("both", heading % f";{drop};{fade}", 1, 1), ("a shadow on a box around it", f"<div style='{drop}'>{heading % ''}</div>", 1, 0),
            ("a shadow and overflow", f"<div style='{drop};{clip}'>{heading % ''}</div>", 1, 0), ("overflow and a shadow in it", f"<div style='{clip}'>{heading % f';{drop}'}</div>", 1, 0), ("a mask and overflow", f"<div style='{fade};{clip}'>{heading % ''}</div>", 0, 1),
            ("all of it", f"<div style='{drop}'><div style='{fade};{clip}'>{heading % ''}</div></div>", 1, 1), ("a sharp shadow", heading % ";filter:drop-shadow(2px 2px 0 #0f0)", 0, 0),
        ):
            r, data, content = filtered("width:200px", body)
            found = shades(data, content)
            high = [round(h) for _, _, _, h, *_ in found]
            words = [run(args.binary, "text", folder / "o.pdf").stdout.count(b"Title")]
            if shutil.which("pdftotext"):
                words.append(subprocess.run(["pdftotext", folder / "o.pdf", "-"], capture_output=True).stdout.count(b"Title"))
            # the shadow is as high as the letters with its softness, and not as the box
            check(f"letters over a gradient under {name}", r.returncode == 0 and not r.stderr and len(found) == shadow and all(h < 45 for h in high) and b" sh" in content and set(words) == {1}, (r.returncode, r.stderr, high, words))
        # boxes of one size and one class share their mask
        layers = ",".join(f"radial-gradient(#000 {k}px,transparent)" for k in range(20, 52))
        r, data, content = filtered("", f"<style>.m{{width:90px;height:20px;background:#06c;mask-image:{layers}}}</style>" + "<div class=m>x</div>" * 400)
        check("masks: 32 layers on 400 boxes", r.returncode == 0 and len(data) < 400_000 and content.count(b"/SMask<<") <= 40, (r.returncode, len(data), content.count(b"/SMask<<")))
        # a <mask> that counts by what it covers, as Figma writes it, in a drawing and for a box
        for name, attribute, light in (("alpha in a style", "style='mask-type:alpha'", 0), ("alpha", "mask-type=alpha", 0), ("light", "", 1), ("luminance", "mask-type=luminance", 1)):
            for where, body in (("a drawing", f"<svg width=90 height=40><mask id=m {attribute}><circle cx=20 cy=20 r=19 fill=black /></mask><g mask='url(#m)'><rect width=90 height=40 /></g></svg>"), ("a box", f"<svg width=0 height=0><mask id=m {attribute}><circle cx=20 cy=20 r=19 fill=black /></mask></svg><p style='mask:url(#m)'>seen")):
                r, data, content = filtered("", body)
                check(f"a mask by {name} on {where}", r.returncode == 0 and content.count(b"/S/Luminosity") == light and content.count(b"/S/Alpha") == 1 - light, (r.stderr, content.count(b"/S/Luminosity")))
        # filters of an SVG: shadows under a drawing leave it as it is, and its text; each is one picture
        shadow = "<filter id=f><feGaussianBlur in=SourceAlpha stdDeviation=2 /><feOffset dx=3 dy=3 result=o /><feMerge><feMergeNode in=o /><feMergeNode in=SourceGraphic /></feMerge></filter>"
        drop, soft, bent = ("<filter id=f><feDropShadow dx=3 dy=3 stdDeviation=2 /></filter>", "<filter id=f><feGaussianBlur stdDeviation=2 /></filter>", "<filter id=f><feDisplacementMap scale=5 /></filter>")
        for name, kind, words, pictures, said in (("a shadow", drop, 1, 1, 0), ("a shadow in steps", shadow, 1, 1, 0), ("blur", soft, 0, 1, 0), ("a step that is not drawn", bent, 1, 1, 1), ("no such filter", "", 1, 0, 0)):
            for where, body in (("a drawing", f"<svg width=90 height=40>{kind}<g filter='url(#f)'><circle cx=20 cy=20 r=9 /><text x=30 y=25>seen</text></g></svg>"), ("a box", f"<svg width=0 height=0>{kind}</svg><p style='filter:url(#f)'>seen")):
                r, data, content = filtered("", body)
                found = run(args.binary, "text", folder / "o.pdf").stdout.count(b"seen"), len(re.findall(rb"/SMask \d", data)), r.stderr.count(b"feDisplacementMap")
                check(f"a filter of an SVG, {name}, on {where}", r.returncode == 0 and found == (words, pictures, said), (r.returncode, r.stderr, found))
        # what is blurred is a picture and no text, for it may be meant not to be read; the links in it work, and a tagged file is as it should be
        r, data, content = filtered("", "<p>before <p style='filter:blur(3px)'>secret <a href='https://example.com/'>link</a><p>after")
        text = run(args.binary, "text", folder / "o.pdf").stdout.split()
        check("blur: text and links", r.returncode == 0 and r.stderr.count(b"\n") == 1 and b"words are blurred" in r.stderr and text == [b"before", b"after"] and content.count(b"/URI(https://example.com/)") == 1, (r.returncode, r.stderr, text))
        r, data, content = filtered("", "<h1>Head</h1><p style='filter:blur(3px)'>secret <a href='https://example.com/'>link</a><p>after", "--pdf-ua")
        check("blur: in a tagged file", r.returncode == 0, (r.returncode, r.stderr))
        # the lengths of userSpaceOnUse count from the corner of the box, wherever it stands on the page
        defs = "<svg aria-hidden=true width=0 height=0 style='position:absolute'>%s</svg><div style='height:300px'></div>"
        far = "<filter id=f filterUnits=userSpaceOnUse x=0 y=0 width=300 height=100>%s</filter>"
        outline = "<feMorphology in=SourceAlpha operator=dilate radius=2 result=d /><feMerge><feMergeNode in=d /><feMergeNode in=SourceGraphic /></feMerge>"
        for name, kind, pictures in (("grey", "<feColorMatrix type=saturate values=0 />", 0), ("an outline", outline, 1), ("an outline in a part", outline.replace("radius=2", "radius=2 x=0 y=0 width=300 height=90"), 1)):
            r, data, content = filtered("", defs % (far % kind) + "<p style='filter:url(#f);color:#c00;width:300px'>Due on 15 March")
            drawn = re.findall(rb"/SMask \d+ 0 R", data)
            check(f"userSpaceOnUse on a box: {name}", r.returncode == 0 and run(args.binary, "text", folder / "o.pdf").stdout.split() == [b"Due", b"on", b"15", b"March"] and len(drawn) == pictures, (r.returncode, r.stderr, len(drawn)))
        # colours that change point by point: words stay words, in the colour that browsers give them
        for name, kind, color in (
            ("grey in light", "<feColorMatrix type=saturate values=0 />", 127), ("grey in sRGB", "<feColorMatrix type=saturate values=0 color-interpolation-filters=sRGB />", 54),
            ("a power", "<g></g><feColorMatrix type=saturate values=0 color-interpolation-filters=sRGB /><feComponentTransfer color-interpolation-filters=sRGB><feFuncR type=gamma exponent=.5 /><feFuncG type=gamma exponent=.5 /><feFuncB type=gamma exponent=.5 /></feComponentTransfer>", 118),
            ("a table of three", "<feColorMatrix type=saturate values=0 color-interpolation-filters=sRGB /><feComponentTransfer color-interpolation-filters=sRGB><feFuncR type=table tableValues='1 0 1'/><feFuncG type=table tableValues='1 0 1'/><feFuncB type=table tableValues='1 0 1'/></feComponentTransfer>", 146),
            ("steps", "<feColorMatrix type=saturate values=0 color-interpolation-filters=sRGB /><feComponentTransfer color-interpolation-filters=sRGB><feFuncR type=discrete tableValues='.4 1'/><feFuncG type=discrete tableValues='.4 1'/><feFuncB type=discrete tableValues='.4 1'/></feComponentTransfer>", 102),
            ("one colour", "<feFlood flood-color='#808080'/><feComposite in2=SourceGraphic operator=in />", 128),
        ):
            photo = base64.b64encode(png(8, 8)).decode()
            r, data, content = filtered("", defs % f"<filter id=f>{kind}</filter>" + f"<div style='filter:url(#f);color:#f00'>words of a report <img src='data:image/png;base64,{photo}'></div>")
            grey = [float(v) * 255 for v in re.findall(rb"(?:^|\n)([\d.]+) g\n", content)]
            check(f"colours change and words stay: {name}", r.returncode == 0 and not r.stderr and b"/SMask" not in data and run(args.binary, "text", folder / "o.pdf").stdout.split() == [b"words", b"of", b"a", b"report"] and any(abs(v - color) < 2.1 for v in grey) and b"/FunctionType 4" in data, (r.returncode, r.stderr, grey, color))
        # dots to the inch of the pictures in colours
        def fineness(data, content):
            sizes = {num: int(w) for num, w in re.findall(rb"(\d+) 0 obj\s*<<[^>]*/Width (\d+)/Height \d+/ColorSpace/DeviceRGB", data)}
            return [sizes[num] / float(w) * 96 for w, num in re.findall(rb"([\d.]+) 0 0 -[\d.]+ [-\d.]+ [-\d.]+ cm\n?/[A-Za-z]+(\d+) Do", content) if num in sizes]
        # where that cannot be it is a picture of 150 dots to the inch or more, which is said, and its words are there once, in the structure too
        report = "".join(f"<p>row {k} of a page that is full of words, 1,234.{k}" for k in range(40))
        for name, body in (("a line", "<h2>Price list"), ("a page", report)):
            for extra in ([], ["--pdf-ua"]):
                r, data, content = filtered("", defs % f"<filter id=f>{outline}</filter>" + f"<div style='filter:url(#f)'>{body}</div>", *extra)
                text = run(args.binary, "text", folder / "o.pdf").stdout
                wide = fineness(data, content)
                once = text.count(b"Price list") == 1 if name == "a line" else all(text.count(b"row %d of" % k) == 1 for k in range(40))
                tags = not extra or b"/S/H1" in content if name == "a line" else not extra or content.count(b"/S/P/") >= 40 or content.count(b"/S/P") >= 40
                check(f"a picture of words, {name} {extra}", r.returncode == 0 and b"in a picture" in r.stderr and once and wide and min(wide) >= 149 and tags, (r.returncode, r.stderr, once, wide, tags))
        # words that are blurred or covered stand nowhere: not in the text, the bookmarks, the structure or what is said of links
        hides = defs % "<filter id=side><feGaussianBlur stdDeviation='8 0'/></filter><filter id=up><feGaussianBlur stdDeviation='0 6'/></filter><filter id=less><feComposite in=SourceGraphic in2=SourceGraphic operator=out /></filter><filter id=none><feComponentTransfer><feFuncA type=linear slope=0 /></feComponentTransfer></filter><filter id=bar><feFlood /></filter>"
        for style in ("filter:blur(3px)", "filter:url(#side)", "filter:url(#up)", "filter:url(#none)", "filter:url(#less)", "filter:url(#bar)", "filter:grayscale(1) blur(1px)"):
            for extra in ([], ["--pdf-ua"]):
                r, data, content = filtered("", hides + f"<h1>Open</h1><h2 style='{style}'>Zanzibar <a href='https://example.com/'>Quagga</a></h2><h2>Half <span style='{style}'>Zanzibar</span></h2><ul><li style='{style}'>Zanzibar<li>item</ul><table border=1><tr><th>a<th style='{style}'>Zanzibar<tr><td>b<td>c</table><p id=z style='{style}'>Zanzibar</p><p>end", *extra)
                text = run(args.binary, "text", folder / "o.pdf").stdout
                words = [w for w in (b"Zanzibar", b"Quagga") if w in text or w in content or w.decode().encode("utf-16-be") in content]
                figures = content.count(b"/S/Figure")
                check(f"hidden words stand nowhere: {style} {extra}", r.returncode == 0 and not words and b"(Open)" in content and b"(Half)" in content and b"stand in no text, bookmark or tag" in r.stderr and b"end" in text and (not extra or figures >= (0 if "none" in style or "less" in style else 4)), (r.returncode, r.stderr, words, figures))
        r, data, content = filtered("", defs % f"<filter id=f>{outline}</filter>" + "<div style='filter:url(#f)'>seen <b style='filter:blur(2px)'>Zanzibar</b><svg width=90 height=20><text y=15 style='filter:blur(2px)'>Zanzibar</text></svg></div>")
        check("hidden words in a picture of others", run(args.binary, "text", folder / "o.pdf").stdout.split() == [b"seen"] and b"in a picture" in r.stderr and b"words are blurred" in r.stderr and r.returncode == 0, (r.returncode, r.stderr))
        large = "<div style='width:700px;height:900px;background:linear-gradient(red,blue);filter:blur(5px)'>x%d</div>"
        # blur counts beside the size of the letters, whatever makes them larger, and some blurs one in the other count together
        small = "<filter id=s5><feGaussianBlur stdDeviation='.5'/></filter><filter id=s3><feGaussianBlur stdDeviation='.3'/></filter><filter id=s2><feGaussianBlur stdDeviation='.2'/></filter>"
        for name, body, hidden in (
            ("a view box", "<svg width=700 height=230 viewBox='0 0 100 33'><text x=2 y=11 font-size=3 filter='url(#s5)'>Zanzibar</text></svg>", 1), ("units of an icon", "<svg width=700 height=120 viewBox='0 0 24 4'><text y=2 font-size=1 filter='url(#s3)'>Zanzibar</text></svg>", 1),
            ("a width in the style", "<svg style='width:90%' viewBox='0 0 24 4'><g filter='url(#s3)'><text y=2 font-size=1>Zanzibar</text></g></svg>", 1), ("transform in CSS", "<div style='transform:scale(8);transform-origin:0 0;font-size:2px'><p style='filter:url(#s5)'>Zanzibar</p></div>", 1),
            ("transform inside of it", "<svg width=300 height=60><g filter='url(#s5)'><text y=40 font-size=40 transform='scale(.1)'>Zanzibar</text></g></svg>", 1), ("what use puts there", "<svg width=300 height=60><defs><text id=t y=20>Zanzibar</text></defs><g filter='url(#s3)'><use href='#t'/></g></svg>", 1),
            ("many small ones", "<div style='filter:url(#s2)'>" * 9 + "Zanzibar" + "</div>" * 9, 1), ("several in a list", "<p style='filter:url(#s2) url(#s2) url(#s2) url(#s2)'>Zanzibar", 1), ("zoom", "<div style='zoom:4;font-size:3px'><p style='filter:url(#s5)'>Zanzibar</p></div>", 1),
            ("next to nothing on large letters", "<h1 style='font-size:40px;filter:url(#s5)'>Zanzibar</h1>", 0), ("the same made larger", "<svg width=700 height=230 viewBox='0 0 100 33'><filter id=q><feGaussianBlur stdDeviation='.05'/></filter><text y=11 font-size=9 filter='url(#q)'>Zanzibar</text></svg>", 0),
        ):
            for more in ("", "".join(large % k for k in range(60))) if name in ("a view box", "many small ones", "next to nothing on large letters") else ("",):
                r, data, content = filtered("", defs % small + more + body, *([] if more else ["--tagged"]))
                text = run(args.binary, "text", folder / "o.pdf").stdout if r.returncode == 0 else b"" if hidden else b"Zanzibar"
                check(f"blur of {name}{' with no work left' if more else ''}", r.returncode in (0, 6 if more else 0) and text.count(b"Zanzibar") == 1 - hidden and (not hidden or b"Zanzibar" not in content) and (r.returncode or b"words are blurred" in r.stderr or not hidden or "use" in name), (r.returncode, r.stderr, text.count(b"Zanzibar")))
        # what lies outside of the area of a filter is cut off, words too; the area counts from all that is in the element
        half = "<filter id=f x=0 y=0 width=.5 height=1>%s</filter>"
        for name, kind in (("grey", "<feColorMatrix type=saturate values=0 />"), ("a power", "<feComponentTransfer><feFuncR type=gamma exponent=2 /></feComponentTransfer>"), ("a shadow", "<feDropShadow dx=2 dy=2 stdDeviation=1 />"), ("nothing", "<feOffset dx=0 />"), ("an outline", outline)):
            r, data, content = filtered("", defs % (half % kind) + "<h1 style='filter:url(#f);width:300px;font:16px monospace;background:#fd8'>half words 91,000 to Zanzibar</h1><h2>Open</h2>", "--tagged")
            text = run(args.binary, "text", folder / "o.pdf").stdout
            check(f"the area of a filter: {name}", r.returncode == 0 and text.split()[:2] == [b"half", b"words"] and b"Zanzibar" not in text and b"Zanzibar" not in content and b"are cut off" in r.stderr and re.search(rb"(?:^|\n)[-\d.]+ [-\d.]+ 150 [\d.]+ re\nW n", content) is not None, (r.returncode, r.stderr, text))
        plain = "<filter id=f><feColorMatrix type=saturate values=0 /></filter>"
        for name, body in (("lines of words", "<p style='width:90px'>a <span style='filter:url(#f)'>word and word and word and word and last</span>"), ("a low box", "<div style='filter:url(#f);height:9px'>one<br>two<br>three<br>last</div>"), ("a narrow box", "<div style='filter:url(#f);width:30px;white-space:nowrap'>one and two and three and last</div>"), ("a box out of the flow", "<div style='filter:url(#f);width:60px;height:20px'>one <i style='position:absolute;left:300px'>last</i></div>")):
            r, data, content = filtered("", defs % plain + body)
            check(f"the area of a filter holds {name}", r.returncode == 0 and not r.stderr and b"last" in run(args.binary, "text", folder / "o.pdf").stdout, (r.returncode, r.stderr))
        # a shift moves the words as words, however far
        for far in (40, 120, 200):
            r, data, content = filtered("", defs % f"<filter id=f x=0 y=0 width=3 height=1><feOffset dx={far} /></filter>" + "<div style='filter:url(#f);width:300px;height:44px'>moved words</div>")
            found = [w for page in json.loads(run(args.binary, "words", "--json", folder / "o.pdf").stdout)["pages"] for w in page["words"]]
            at = found[0]["x0"] / .75 if found and "x0" in found[0] else found[0]["box"][0] / .75 if found else 0
            check(f"a shift of {far}", r.returncode == 0 and not r.stderr and b"/SMask" not in data and len(found) == 2 and abs(at - 45.8 - far) < 2, (r.returncode, r.stderr, found[:1]))
        # a title inside of what is blurred is as secret as that, and one outside is kept
        for name, body, kept in (("inside", "<svg width=200 height=60><g style='filter:blur(5px)'><title>Zanzibar</title><text y=30>Zanzibar</text></g></svg>", 0), ("inside, without words", "<svg width=200 height=60><g style='filter:blur(5px)'><title>Zanzibar</title><rect width=9 height=9 /></g></svg>", 0), ("outside", "<svg width=200 height=60><title>Chart</title><g style='filter:blur(5px)'><text y=30>Zanzibar</text></g></svg>", 1)):
            r, data, content = filtered("", body, "--tagged")
            check(f"a title {name}", r.returncode == 0 and b"Zanzibar" not in content and (b"/Alt(Chart)" in content) == bool(kept) and (kept or b"/Alt(Content that is blurred or covered)" in content), (r.returncode, r.stderr))
        # filters one in the other leave the words where they are: all threes of nine, and some fours by lot, in a drawing and on boxes, all over the page
        nine = {
            "soft": "<feGaussianBlur stdDeviation='.1'/>", "grey": "<feColorMatrix type=saturate values=0 />", "label": "<feFlood flood-color=yellow /><feComposite in=SourceGraphic />",
            "outline": "<feMorphology in=SourceAlpha operator=dilate radius=1 result=d /><feFlood flood-color=red /><feComposite in2=d operator=in /><feMerge><feMergeNode /><feMergeNode in=SourceGraphic /></feMerge>",
            "drop": "<feDropShadow dx=2 dy=2 stdDeviation=1 />", "shift": "<feOffset dx=3 dy=1 />", "gamma": "<feComponentTransfer><feFuncR type=gamma exponent='.5'/></feComponentTransfer>",
            "tint": "<feFlood flood-color='#06c'/><feComposite in2=SourceGraphic operator=in />", "times": "<feFlood flood-color='#fec'/><feBlend in=SourceGraphic mode=multiply />",
        }
        pictured = {"soft", "label", "outline", "times"}
        # one colour over a ground and the letters on it: nobody can read these, in a browser neither
        plain = lambda filters: any(f == "tint" and {"label", "times"} & set(filters[k + 1 :]) for k, f in enumerate(filters))
        lot = random.Random(4)
        for name, deep, sets in (("three", 3, list(itertools.product(nine, repeat=3))), ("four", 4, [tuple(lot.choices(list(nine), k=4)) for _ in range(150)])):
            for where in ("a drawing", "boxes"):
                faults = []
                for first in range(0, len(sets), 27):
                    part = sets[first : first + 27]
                    body = ""
                    for k, filters in enumerate(part, first):
                        if where == "boxes":
                            body += "".join(f"<div style='display:inline-block;filter:url(#{f})'>" for f in filters) + f"Words{k}" + "</div>" * deep + " "
                        else:
                            body += "<svg width=160 height=40>" + "".join(f"<g filter='url(#{f})'>" for f in filters) + f"<text x=5 y=25>Words{k}</text>" + "</g>" * deep + "</svg>"
                    r, data, content = filtered("font-size:20px", defs % "".join(f"<filter id={f}>{kind}</filter>" for f, kind in nine.items()) + body)
                    text = run(args.binary, "text", folder / "o.pdf").stdout.decode() if r.returncode == 0 else ""
                    faults += [(filters, r.returncode) for k, filters in enumerate(part, first) if not plain(filters) and len(re.findall(rf"Words{k}(?!\d)", text)) != 1]
                    # letters need more bytes than a plain box, in the colours or in the opacity
                    masks = {num: len(samples) for num, samples in re.findall(rb"(\d+) 0 obj\s*<<[^>]*/ColorSpace/DeviceGray[^\n]*?>>\s*stream\r?\n(.*?)\r?\nendstream", data, re.S)}
                    sizes = [len(samples) + masks.get(mask, 0) for w, mask, samples in re.findall(rb"/Width (\d+)/Height \d+/ColorSpace/DeviceRGB[^>]*?/SMask (\d+) 0 R[^\n]*?>>\s*stream\r?\n(.*?)\r?\nendstream", data, re.S) if w != b"1"]
                    want = sum(bool(pictured & set(filters)) and not plain(filters) for filters in part)
                    if r.returncode != 0 or sum(size >= 300 for size in sizes) < want:
                        faults.append((first, want, sorted(sizes)[:12], r.returncode, r.stderr[-200:]))
                check(f"{name} filters one in the other, in {where}", not faults, faults[:4])
        # a picture without the words that it should have is told: here the difference of a drawing and itself
        r, data, content = filtered("", defs % "<filter id=f><feOffset dx=0 result=a /><feComposite in=SourceGraphic in2=a operator=arithmetic k2=1 k3=-1 /></filter>" + "<h1 style='filter:url(#f)'>Zanzibar</h1><h2>Open</h2>")
        check("words that vanish for no reason", r.returncode == 6 and b"words cannot be seen" in r.stderr and b"Zanzibar" not in run(args.binary, "text", folder / "o.pdf").stdout, (r.returncode, r.stderr))
        # the same when there is no work left for it: nothing is shown as it is with status 0
        r, data, content = filtered("", hides + "".join(large % k for k in range(120)) + "".join(f"<div style='filter:url(#{f});height:900px'>Zanzibar {k}</div>" for k in range(12) for f in ("side", "none", "bar")) + "<p>end")
        text = run(args.binary, "text", folder / "o.pdf").stdout
        check("hidden words with no work left", b"Zanzibar" not in text and b"end" in text and (r.returncode == 6) == (b"some are left out" in r.stderr), (r.returncode, r.stderr, text.count(b"Zanzibar")))
        # the samples of a picture in grey
        def unpredicted(part, width):
            rows = zlib.decompressobj().decompress(part)
            out = bytearray()
            above = bytes(width)
            for at in range(0, len(rows) - width, width + 1):
                kind, row = rows[at], bytearray(rows[at + 1:at + 1 + width])
                for i in range(width):
                    a, b, c = row[i - 1] if i else 0, above[i], above[i - 1] if i else 0
                    near = min((abs(b - c), 0, a), (abs(a - c), 1, b), (abs(a + b - 2 * c), 2, c))[2]
                    row[i] = (row[i] + (0, a, b, (a + b) // 2, near)[kind]) & 255
                out += row
                above = bytes(row)
            return bytes(out)

        # a flood is one colour up to its edges, which are sharp
        for name, kind, height in (("alone", "<feFlood flood-color='#000'/>", 48), ("under another one", "<feFlood flood-color='#000' result=f /><feFlood flood-color='#000' flood-opacity=.5 result=g /><feMerge><feMergeNode in=f /><feMergeNode in=g /></feMerge>", 48), ("with a part of its own", "<feFlood flood-color='#000' y='.5' height='.2'/>", None)):
            unit = " primitiveUnits=objectBoundingBox" if height is None else ""
            r, data, content = filtered("", defs % f"<filter id=f{unit}>{kind}</filter>" + "<div style='filter:url(#f);width:200px;height:40px;font-size:9px'>x</div>")
            found = re.search(rb"([-\d.]+) ([-\d.]+) ([\d.]+) ([\d.]+) re\nW n\nq\n(?:/\w+ gs\n)?([\d.]+) 0 0 -([\d.]+) ([-\d.]+) ([-\d.]+) cm", content)
            mask = [unpredicted(part, int(width)) for width, part in re.findall(rb"/Width (\d+)/Height \d+/ColorSpace/DeviceGray/BitsPerComponent 8(?:/Interpolate true)?/Filter/FlateDecode[^\n]*?>>\s*stream\r?\n(.*?)\r?\nendstream", data, re.S)]
            tall = float(found[4]) if found else 0
            # those that are not cut off
            across = [int(w) for w in re.findall(rb"/Width (\d+)/Height \d+/ColorSpace/DeviceGray", data)]
            inner = []
            if found and mask:
                left, top, wide, high, a, d, x, y = (float(v) for v in found.groups())
                n, count = across[-1], len(mask[-1]) // across[-1]
                inner = [v for i, v in enumerate(mask[-1]) if left <= x + (i % n + .5) * a / n <= left + wide and top <= y - d + (i // n + .5) * d / count <= top + high]
            dark = inner and sum(v > 250 for v in inner) / len(inner)
            check(f"a flood {name}", r.returncode == 0 and found and (abs(tall - 48) < .1) and dark and dark > (.999 if height else .5) and float(found[6]) < 70, (r.returncode, r.stderr, found and found.groups(), dark))
        for name, style, want in (("one colour", "filter:blur(4px)", (64, 54)), ("the width of a box is its own", "filter:blur(4px) drop-shadow(20px 0 #00f)", (84, 54)), ("nearly nothing", "filter:blur(.01px)", None)):
            r, data, content = rows(style)
            at = re.search(rb"([\d.]+) 0 0 -([\d.]+) [-\d.]+ [-\d.]+ cm\n?/[A-Za-z]+\d+ Do", content)
            check(f"blur: {name}", not r.stderr and ((at is None) if want is None else at and all(abs(float(at[1 + k]) - want[k]) <= 8 for k in (0, 1))), (at, r.stderr))
        r, data, content = filtered("", "<div style='position:absolute;inset:0;filter:blur(2px);background:linear-gradient(red,blue)'><p style='margin-top:900px'>y</div>" * 200)
        check("blur: many large things", r.returncode in (0, 6) and (r.returncode == 6) == (b"some are left out" in r.stderr) and len(data) < 6_000_000, (r.returncode, r.stderr, len(data)))
        # beyond the bound it is left out, and never shown sharp
        for name, body in (("one", f"<div style='font:13px sans-serif;filter:blur(3px)'>{report}{report}</div>"), ("each", "".join(f"<p style='filter:blur(2px)'>{x}" for x in report.split("<p>")))):
            start = spent()
            r, data, content = filtered("", body + "<p>end of it")
            text = run(args.binary, "text", folder / "o.pdf").stdout
            check(f"blur: a long document, {name}", r.returncode in (0, 6) and (r.returncode == 6) == (b"some are left out" in r.stderr) and b"report" not in text and b"end of it" in text and spent() - start < 12, (r.returncode, r.stderr, text[:80], spent() - start))
        # masks: the box is painted through a group, and text stays text
        icon = "url(\"data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 9 9%27%3E%3Cpath d=%27M0 0h9L4 9z%27/%3E%3C/svg%3E\")"
        for name, value, masks, light in (
            ("an icon", f"-webkit-mask:{icon} no-repeat center/contain", 1, 0), ("a gradient", "mask-image:linear-gradient(#000,transparent)", 2, 1), ("by light", "mask:linear-gradient(#fff,#000) luminance", 2, 1),
            ("nothing", "mask:none", 0, 0), ("a picture that is not there", "mask:url(no.png)", 0, 0), ("one that is no value", "mask:7", 0, 0), ("one of the page", "mask:url(#m)", 1, 1),
            ("a frame", "padding:3px;mask:linear-gradient(#000 0 0) content-box exclude,linear-gradient(#000 0 0)", 5, 2),
        ):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<!DOCTYPE html><title>T</title><svg width=0 height=0><mask id=m><rect width=9 height=9 fill=#fff /></mask></svg><div style='{value.replace(chr(39), '%27')}'>seen</div>".encode())
            data = (folder / "o.pdf").read_bytes()
            content = data + b"\n".join(unpacked(data))
            found = (content.count(b"/SMask<<"), content.count(b"/S/Luminosity"))
            check(f"a mask: {name}", r.returncode in (0, 6) and found == (masks, light) and run(args.binary, "text", folder / "o.pdf").stdout.strip() == b"seen", (r.returncode, r.stderr, found))
        # two colours that let different amounts through: the clearer one counts less in the middle; the numbers are those that Chromium prints
        r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=b"<!DOCTYPE html><title>T</title><div style='height:20px;background:linear-gradient(90deg,#ff000080,#0000ff)'>")
        content = b"\n".join(unpacked((folder / "o.pdf").read_bytes())) + (folder / "o.pdf").read_bytes()
        middle = re.search(rb"/C1\[\.33\d* 0 \.66\d*\]", content)
        check("a gradient between two clear colours", r.returncode == 0 and middle, re.findall(rb"/C1\[[^\]]*\]", content))
        # one colour made from another, and mixtures: the numbers are those of Chromium
        for value, want in (("oklch(from gray .65 .12 h)", b".808 .44 .42 rg"), ("color-mix(in srgb,red 0%,rgb(0 0 255 / none))", b"0 0 1 rg"), ("color-mix(in hsl,hsl(720deg 80% 40%),hsl(-90deg 80% 40%))", b".722 .079 .561 rg"),
                            ("color-mix(in srgb,red calc(1% * 40),blue)", b".4 0 .6 rg"), ("rgb(calc(NaN) 100 0)", b"0 .393 0 rg"), ("rgb(from #3b82f6 r g b / 50%)", b".232 .51 .965 rg"), ("oklch(from #3b82f6 calc(l + .1) c h)", b".353 .636 1 rg"), ("color-mix(in oklch,red,blue)", b".73 0 .761 rg"), ("hsl(from red calc(h + 120) s l)", b"0 1 0 rg")):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<!DOCTYPE html><title>T</title><div style='height:20px;background:{value}'>".encode())
            content = (folder / "o.pdf").read_bytes() + b"\n".join(unpacked((folder / "o.pdf").read_bytes()))
            check(f"a colour: {value}", r.returncode == 0 and not r.stderr and want in content, (r.stderr, re.findall(rb"[\d. ]+ rg", content)))
        # a long table is laid out piece by piece, but not with tags: both ways give the same pages
        row = "<tr class=r%d>%s<td>%s<td>%d.50"
        plain = [row % (i % 9, f"<td>{i}", "some words of it " * (i % 5 + 1), i * 37 % 9973) for i in range(9000)]
        spans = [row % (i % 9, f"<td rowspan=3>{i}" if i % 3 == 0 else "", "some words " * (i % 7 + 1), i) for i in range(9000)]
        late = plain[:8000] + ["<tr><td>8000<td>one_word_that_is_wider_than_all_before_it<td>1"] + plain[8000:]
        head = "<table><thead><tr><th>No<th>Text<th>Sum</thead><tbody>"
        lined = "table{width:100%;border-collapse:collapse}td{border:1px solid;padding:3px}tr:nth-child(even){background:#eee}.r8 td{border-bottom:3px solid red}"
        boxes_at = "@page{margin:2cm;@top-left{content:'Report'}@bottom-right{content:counter(page) '/' counter(pages)}}"
        for name, css, html in (
            ("lines", lined, head + "".join(plain) + "</tbody><tfoot><tr><td>F<td>foot<td>9</tfoot></table>"),
            ("cells over rows", lined, head + "".join(spans) + "</table>"),
            ("a wide word far down", "td{padding:2px}", head + "".join(late) + "</table>"),
            ("numbers of pages", lined + boxes_at, "<h1>Title</h1>" + head + "".join(plain) + "</table><h2>After</h2><p>end"),
            ("a style behind it", lined, head + "".join(plain) + "</table><style>td{padding:5px}</style>"),
        ):
            seen = []
            # with tags a word can stand a hundredth of a point elsewhere
            for extra in ([], ["--tagged"]):
                r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", *extra, data=("<!DOCTYPE html><html lang=en><meta charset=utf-8><title>T</title><style>" + css + "</style>" + html).encode())
                pages = json.loads(run(args.binary, "words", "--json", folder / "o.pdf").stdout)["pages"]
                seen.append((r.returncode, [[(w["text"], w["x0"], w["top"]) for w in p["words"]] for p in pages]))
            check(f"long table: {name}", seen[0][0] == seen[1][0] == 0 and len(seen[0][1]) == len(seen[1][1]) > 100 and all(same_words(a, b) for a, b in zip(seen[0][1], seen[1][1])), (seen[0][0], seen[1][0], len(seen[0][1]), len(seen[1][1])))
        # what is asked of the whole file is there for a long table too
        long = ("<!DOCTYPE html><html lang=en><meta charset=utf-8><title>T</title><style>" + lined + "</style>" + head + "".join(plain) + "</table>").encode()
        (folder / "note.txt").write_text("a note")
        for extra, mark in ((["--pdf-a", "3b"], b"pdfaid:part"), (["--attach", folder / "note.txt"], b"/EmbeddedFile")):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", *extra, data=long)
            data = (folder / "o.pdf").read_bytes() if r.returncode == 0 else b""
            check(f"a long table with {extra[0]}", r.returncode == 0 and any(mark in part for part in (data, *unpacked(data))), (r.returncode, r.stderr[-200:]))
        # what is wrong far down in a long table is said, and nothing is lost
        bare = [f"<tr><td>{i}<td>{'some words of it ' * (i % 5 + 1)}<td>{i * 37 % 9973}.50" for i in range(9000)]
        for name, odd in (("a picture that is not there", "<tr><td><img src=no.png alt=gone><td>x<td>y"), ("text outside of the cells", "<tr><td>1</td>ASTRAY<td>x<td>y"), ("text in no cell", "<tr><td>1<tr>ASTRAY"), ("text in a row with a style", "<tr><td>1<td><tr style='break-after:avoid'>ASTRAY<td>x"), ("a body with a style", "<tr><td>1<td>x<td><body style='font-size:9px'>y"),
                          ("a character without a font", "<tr><td>1<td>\U0010fffd<td>y"), ("a second body", "<tr><td>1<td>x<td>y</table><body class=late>")):
            for at in (40, 8990):
                seen = []
                for extra in ([], ["--tagged"]):
                    r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", *extra, data=("<!DOCTYPE html><html lang=en><meta charset=utf-8><title>T</title><style>td{padding:2px}.late{font-size:9px}</style>before" + head + "".join(bare[:at]) + odd + "".join(bare[at:])).encode())
                    text = run(args.binary, "text", folder / "o.pdf").stdout
                    seen.append((r.returncode, sorted(r.stderr.splitlines()), text.count(b"ASTRAY"), text.count(b"\f"), len(text.split())))
                check(f"long table: {name}, row {at}", seen[0] == seen[1], seen)
        # what depends on rows that are laid out at another time: `:has()` makes the program take the page as a whole
        wide = [f"<tr{' class=x' if i % 700 == 3 else ''}><td>{i}<td>{'some words of it ' * (i % 4 + 1)}<td>{i * 37 % 9973}.50" for i in range(9000)]
        for name, css, odd in (
            ("a style in a row", "", "<tr><td>1<td><style>td{font-size:20px}</style>x<td>y"), ("a sheet that is not there", "", "<tr><td>1<td><link rel=stylesheet href=no.css>x<td>y"), ("a script in a row", "", "<tr><td>1<td><script>x</script>x<td>y"),
            ("every other row wider", "tr:nth-child(even) td{padding:2px 30px;font-size:15px}", ""), ("the last row larger", "tr:last-child td{font-size:40px}tr:nth-last-child(2) td{font-size:34px}", ""),
            ("a row after another", ".x + tr td{padding:2px 60px;font-size:18px}", ""), ("two rows after another", ".x + tr + tr td{padding:2px 60px;font-size:18px}", ""), ("quotes left open", "td::before{content:open-quote}", ""),
            ("out of its row downwards", "", "<tr><td>1<td><div style='height:5px'>" + "over " * 3000 + "</div><td>y"), ("out of its row upwards", "", "<tr><td>1<td style='position:relative;top:-1500px'>up<td>y"),
            ("a drawing from another row", "", "<tr><td><svg width=9 height=9><use href=#s /></svg><td>x<td>y"),
        ):
            for at in (60, 4500, 8980):
                seen = []
                for whole in ("", "x-none:has(x-none){color:red}"):
                    r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=("<!DOCTYPE html><html lang=en><meta charset=utf-8><title>T</title><style>td{padding:2px}" + whole + css + "</style>" + head + "".join(wide[:20])
                            + "<tr><td><svg width=9 height=9><rect id=s width=9 height=9 /></svg><td>x<td>y" + "".join(wide[20:at]) + odd + "".join(wide[at:])).encode())
                    pages = json.loads(run(args.binary, "words", "--json", folder / "o.pdf").stdout)["pages"]
                    seen.append((r.returncode, sorted(r.stderr.splitlines()), [sorted((w["text"], w["x0"], w["top"]) for w in p["words"]) for p in pages]))
                check(f"long table: {name}, row {at}", seen[0] == seen[1], [(x[0], x[1], len(x[2])) for x in seen])
                if not odd:
                    break
        # a container of a given size is as high as it is without its content, which is there to be put in its middle all the same
        for how in ("center", "end"):
            pair = [places(f"<style>@page{{size:600px 800px;margin:0}}body{{margin:0}}p{{margin:0}}div{{height:400px;padding:10px;align-content:{how};{kind}}}</style><div><p>one<p>two</div>after") for kind in ("container-type:size", "")]
            check(f"align-content: {how} in a container", pair[0] == pair[1] and pair[0]["one"][1] > 150, pair)
        # a letter of several glyphs is not cut in two at the start of a line: the same words with a break by hand stand at the same places
        for text in ("\u0ba8\u0bbe\u0bb3\u0bcd \u0baa\u0bca\u0b99\u0bcd\u0b95\u0bb2\u0bcd \u0b95\u0bca\u0ba3\u0bcd\u0b9f\u0bbe\u0b9f\u0bcd\u0b9f\u0bae\u0bcd", "\u0e19\u0e49\u0e33 \u0e40\u0e01\u0e47\u0e1a \u0e17\u0e35\u0e48", "x\u0323\u0301 q\u0303\u0330w w\u0301"):
            one, two, three = text.split()
            pair = [places(f"<style>@page{{size:900px 800px;margin:0}}body{{margin:0;font:20px sans-serif}}p{{margin:0;width:190px}}</style><p>{one * 40}{gap}{two} {three}") for gap in (" ", "<br>")]
            pair = [{w: x for w, x in found.items() if w in (two, three)} for found in pair]
            check(f"glyphs of a letter stay together: {two}", pair[0] == pair[1], pair)
        # what `overflow` says on the body is about the page: its margins still meet those of its content
        pair = [places(f"<style>@page{{size:600px 800px;margin:0}}body{{margin:0;position:relative;{o}}}p{{margin:30px 0}}i{{position:absolute;top:100px}}</style><p>flow<i>placed</i>") for o in ("overflow:hidden", "")]
        check("overflow of the body", pair[0] == pair[1], pair)
        # letters with an outline are filled, then drawn along their edges, and are one text
        for style, mode in (("color:#fff;-webkit-text-stroke:2px #06c", b"2 Tr"), ("color:transparent;-webkit-text-stroke:thin red", b"1 Tr"), ("-webkit-text-stroke-width:3px", b"2 Tr"), ("-webkit-text-stroke:0 red", b""), ("-webkit-text-stroke:red", b"")):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=f"<!DOCTYPE html><title>T</title><p style='{style}'>Outline".encode())
            data = (folder / "o.pdf").read_bytes()
            data += b"".join(unpacked(data))
            text = run(args.binary, "text", folder / "o.pdf").stdout
            check(f"outlined letters: {style}", r.returncode == 0 and not r.stderr and (mode in data if mode else b" Tr" not in data) and text.count(b"Outline") == 1, (r.returncode, r.stderr, text))
        # the line over the first row of a page is on that page, and not at the end of the one before as well
        ruled = "<style>@page{size:400px;margin:20px}body{margin:0;font:12px sans-serif}table{border-collapse:collapse}td{height:%spx;padding:0 5px;border:%dpx solid}</style><table>" + "<tr><td>r<td>x" * 50 + "</table>"
        for height, width in ((18, 1), (17.5, 1), (18, 2)):
            run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=("<!DOCTYPE html>" + ruled % (height, width)).encode())
            contents = [part for part in unpacked((folder / "o.pdf").read_bytes()) if b" cm" in part[:40]]
            lines = [sorted({float(y) for y, w, h in re.findall(rb"^[\d.]+ ([\d.]+) ([\d.]+) ([\d.]+) re$", part, re.M) if float(h) == width < float(w)}) for part in contents]
            counts = [part.count(b"x") for part in run(args.binary, "text", folder / "o.pdf").stdout.split(b"\f")]
            check(f"lines of rows of {height}px at the end of a page", len(lines) == 3 and all(len(ys) == n + 1 for ys, n in zip(lines, counts)) and all(ys[0] <= 20 for ys in lines), (counts, [(len(ys), ys[:1], ys[-2:]) for ys in lines]))
        # a short page does not get a tower of paper full of the same things: that is said, and what comes but once is there with a longer one
        tower = "<!DOCTYPE html><title>t</title><style>@page{size:300px 340px;margin:30px%s}</style>%s<div style='height:2e7px'>x</div>"
        many = "word " * 4000
        for name, sheet, before, told in (
            ("boxes around", "", "<fieldset>" * 60, "too many pieces"), ("fixed text", "", f"<div style='position:fixed;top:0;font-size:2px'>{many}</div>", "too many pieces"),
            ("text in the margin", ";@top-left{content:'" + many[:4000] + "'}", "", "too many pieces"), ("a fixed drawing", "", "<div style='position:fixed'><svg width=9 height=9>" + "<path d='M0 0h9v9z'/>" * 500 + "</svg></div>", "too many elements"),
        ):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=(tower % (sheet, before)).encode())
            check(f"a tower of paper: {name}", r.returncode == 6 and told.encode() in r.stderr and (folder / "o.pdf").stat().st_size < 60_000_000, (r.returncode, r.stderr[-200:], (folder / "o.pdf").stat().st_size))
        r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=("<!DOCTYPE html><title>t</title><style>p{break-after:page}</style>" + "<div style='border:1px solid'>" * 40 + "<p>word" * 3000).encode())
        check("three thousand pages with forty boxes around", r.returncode == 0 and not r.stderr, (r.returncode, r.stderr[-200:]))
        # the background of a row, a group of rows or a column is behind its cells and not between them, unless borders collapse; the places are those of Chromium
        sheet = "<!DOCTYPE html><title>t</title><style>@page{size:400px 300px;margin:0}body{margin:0}table{border-spacing:%s}td{padding:0;width:40px;height:20px;font-size:1px}%s</style><table>%s</table>"
        two, red = "<tr><td>a<td>b<tr><td>c<td>d", "background:#f00"
        for name, gap, rule, rows, want in (
            ("a row", "4px", f"tr:first-child{{{red}}}", two, [(4, 4, 40, 20), (48, 4, 40, 20)]), ("a group of rows", "4px 0", f"tbody{{{red}}}", two, [(4, 0, 40, 20), (48, 0, 40, 20), (4, 20, 40, 20), (48, 20, 40, 20)]),
            ("a column", "4px", "", f"<col><col style='{red}'>{two}", [(48, 4, 40, 20), (48, 28, 40, 20)]), ("a group of columns", "4px", "", f"<colgroup span=2 style='{red}'></colgroup>{two}", [(4, 4, 40, 20), (48, 4, 40, 20), (4, 28, 40, 20), (48, 28, 40, 20)]),
            ("a cell over two rows", "4px", f"tr:first-child{{{red}}}", "<tr><td rowspan=2>a<td>b<tr><td>d", [(4, 4, 40, 44), (48, 4, 40, 20)]), ("a row with a cell less", "0", f"tr{{{red}}}", "<tr><td>a<td>b<tr><td>c", [(0, 0, 80, 20), (0, 20, 40, 20)]),
            ("a hidden cell", "4px", f"tr:first-child{{{red}}}td:first-child{{visibility:hidden}}", two, [(48, 4, 40, 20)]), ("cells without room between them", "0", f"tbody{{{red}}}", two, [(0, 0, 80, 40)]),
            ("borders that collapse", "4px", f"table{{border-collapse:collapse}}tr:first-child{{{red}}}", two, [(0, 0, 80, 20)]),
        ):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=(sheet % (gap, rule, rows)).encode())
            found = re.search(rb"1 0 0 rg\n((?:[\d.]+ [\d.]+ [\d.]+ [\d.]+ re\nf\n)*)", b"".join(unpacked((folder / "o.pdf").read_bytes())))
            got = [tuple(float(v) for v in line.split()[:4]) for line in found[1].splitlines()[::2]] if found else []
            check(f"the background of {name}", r.returncode == 0 and got == want, (r.returncode, r.stderr[-200:], got))
        run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=(sheet % ("4px", f"tr:first-child{{{red}}}td{{border-radius:5px}}", two)).encode())
        round_ones = re.search(rb"1 0 0 rg\n([^r]*?)0 g", b"".join(unpacked((folder / "o.pdf").read_bytes())))
        check("the background of a row has the corners of its cells", round_ones and round_ones[1].count(b" c\n") == 8 and round_ones[1].count(b"\nf\n") == 2, round_ones)
        # tables as mails have them; the places are those of Chromium
        table = "<style>@page{size:1600px 400px;margin:0}body{margin:0}td{padding:0}table{border-spacing:0}i{display:block;height:5px}</style><table width=%s>%s</table>"
        wide = "<i style='width:%dpx'></i>"
        inner = f"<table><tr><td width=48%>{wide % 100}<td>{wide % 60}</table>"
        for name, width, body, want in (
            ("a table with percentages in a cell asks for what its columns hold", 1500, f"<tr><td>{inner}<td>{wide % 1000}next", 206.89),
            ("also inside a float there", 1500, f"<tr><td><div style='float:left'>{inner}</div><td>{wide % 1000}next", 206.89),
            ("a cell over columns with percentages widens them by these", 500, f"<tr><td colspan=3>{wide % 600}<tr><td width=48%>{wide % 20}<td width=48%>{wide % 20}<td width=48%>{wide % 20}next", 398.31),
            ("and the one without gets the rest", 500, f"<tr><td colspan=3>{wide % 600}<tr><td width=20%>{wide % 20}<td width=30%>{wide % 50}<td>{wide % 20}next", 300),
        ):
            found = places(table % (width, body))
            check(name, abs(found["next"][0] - want) < 0.2, (found["next"][0], want))
        beside = "<style>@page{size:600px 400px;margin:0}body{margin:0}div{width:150px;white-space:%s}b{float:left;width:100px;height:20px}</style><div><b></b>unbreakableword</div>"
        for how, want in (("nowrap", 100), ("pre", 100), ("normal", 0)):
            found = places(beside % how)["unbreakableword"]
            check(f"a line beside a float with white-space:{how}", abs(found[0] - want) < 0.2, (found, want))
        # upright text needs the room of its lines and not of their length
        upright = "<style>@page{size:400px 600px;margin:0}body{margin:0}div{position:absolute;right:4px;top:20px;writing-mode:%s}</style><p>word<div>as long as the page is wide and a good deal longer than that, all in one line</div>"
        plain = places("<style>@page{size:400px 600px;margin:0}body{margin:0}</style><p>word")
        for mode in ("vertical-rl", "vertical-lr", "sideways-lr"):
            found = places(upright % mode)
            check(f"a page with {mode} keeps its size", found["word"] == plain["word"], (found["word"], plain["word"]))
        # a header and a footer from HTML: on every page, over what stands there, with its number and in its size
        (folder / "h.html").write_text("<div class='q' style='font-size:10px'>H <b class=pageNumber>x</b>/<b class='z totalPages'></b> <i class=title></i> <i class=date></i> <img src=no.png></div><div>")
        (folder / "f.html").write_text("<style>.q{color:red}</style><p style='font-size:12px;width:100%;text-align:right'>F<a href='https://example.com/a'>oot</a> &amp; <span class=pageNumber></span></p>")
        body = "<title>T&lt;1&gt;</title><style>p{margin:0;break-after:page}</style><p>one<p>two<div>three</div>"
        for extra in ([], ["--tagged"], ["--scale", "0.5"]):
            r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", "--margin", "1in", "--header", folder / "h.html", "--footer", folder / "f.html", *extra, data=body.encode())
            pages = json.loads(run(args.binary, "words", "--json", folder / "o.pdf").stdout)["pages"]
            for n, page in enumerate(pages, 1):
                found = [w["text"] for w in page["words"]]
                top = [w for w in page["words"] if w["text"] == f"{n}/3"]
                check(f"header and footer on page {n} {extra}", len(pages) == 3 and "T<1>" in found and str(n) in found and re.search(r"20\d\d-\d\d-\d\d", " ".join(found)) and len(top) == 1 and 15 < top[0]["top"] < 30, found)
            check(f"what a header lacks {extra}", r.returncode == 6 and r.stderr.count(b"no.png") == 1 and b"in the header or footer" in r.stderr, r.stderr)
            check(f"links of a footer {extra}", run(args.binary, "links", folder / "o.pdf").stdout.count(b"example.com/a") == (0 if "--tagged" in extra else 3), extra)
        # drawings in them: as a picture and in the HTML
        for name, logo in (("a picture", "<img src=\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 9 9'%3E%3Cpath fill='lime' d='M0 0h9v9z'/%3E%3C/svg%3E\" width=20>"), ("an element", "<svg width=20 height=20><path fill='lime' d='M0 0h9v9z'/></svg>")):
            (folder / "l.html").write_text(f"<div style='font-size:12px'>{logo} text</div>")
            for extra in ([], ["--tagged"]):
                r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", "--margin", "1in", "--header", folder / "l.html", "--footer", folder / "l.html", *extra, data=body.encode())
                # a picture is written once and put on each page
                count = sum(part.count(b"0 1 0 rg") + len(re.findall(rb"/\w+ Do\b", part)) for part in streams((folder / "o.pdf").read_bytes()))
                check(f"a drawing in a header as {name} {extra}", r.returncode == 0 and not r.stderr and count >= 2, (r.returncode, r.stderr, count))
        same = folder / "h.html"
        r = run(args.binary, "from-html", "-", "-o", same, "--force", "--header", same, data=b"a")
        check("the header is not written over", r.returncode == 2 and b"H <b" in same.read_bytes(), r.stderr)
        r = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", "--footer", folder / "none.html", data=b"a")
        check("a footer that is not there", r.returncode not in (0, 6), r.stderr)
        for wrong in (["a.html"], ["a.html", "-o"], ["-o", "x.pdf"], ["a", "b", "-o", "c"], ["a", "-o", "b", "--paper", "huge"], ["a", "-o", "b", "--margin", "9in"], ["a", "-o", "b", "--scale", "3"], ["a", "-o", "b", "--scale", "x"], ["a", "-o", "b", "--what"]):
            check(" ".join(wrong), run(args.binary, "from-html", *wrong).returncode == 2, "exit status")
    for f in failures:
        print("FAIL", f)
    print(f"from-html: {len(failures)} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
