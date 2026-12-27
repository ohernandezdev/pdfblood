"""Feeds damaged and hostile files to the binary.

A run passes when every command ends with a documented exit status (never a trap or a signal),
within 10 s and 256 MB of peak memory. Inputs: the `from-oss-fuzz` files of the corpus, seeded
truncations and mutations of the corpus, and hand-built bombs.

Also: every /Encrypt entry given wrong values, and a large file truncated while it is being read.

  hostile.py                 everything
  hostile.py --mutants 40    more mutations per file
  hostile.py --files 100     cut and mutate a seeded sample of that many files
"""

import argparse
import os
import pathlib
import random
import resource
import signal
import sys
import time
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
ALLOWED = {0, 2, 3, 4, 5, 6}
SECONDS = 10.0
RSS_KB = 256 << 10
COMMANDS = [
    ["text"],
    ["words", "--json"],
    ["tables", "--json"],
    ["tables", "--strategy", "text", "--json"],
    ["info", "--json"],
    ["inspect", "--look", "--json"],
    ["text", "--layout"],
    ["words", "--crop", "0,0,300,300", "--set", "x_tolerance_ratio=0.2", "--json"],
    ["tables", "--set", "vertical_strategy=text", "--set", "text_layout=true", "--set", "snap_tolerance=0", "--json"],
    ["tables", "--set", "intersection_tolerance=1000000", "--set", "join_tolerance=1000000", "--json"],
    ["text", "--layout", "--set", "x_density=0.02", "--set", "y_density=0.02"],
]


def pdf(objects: list[bytes], root: int = 1, xref: bool = True) -> bytes:
    out = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    if xref:
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        for o in offsets:
            out += b"%010d 00000 n \n" % o
        out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, root, start)
    return bytes(out)


def stream(data: bytes, extra: bytes = b"", flate: bool = True) -> bytes:
    if flate:
        data = zlib.compress(data, 9)
        extra += b" /Filter /FlateDecode"
    return b"<< /Length %d%s >>\nstream\n%s\nendstream" % (len(data), extra, data)


def one_page(content: bytes, resources: bytes = b"<< /Font << /F1 4 0 R >> >>", more: list[bytes] = [], **kw) -> bytes:
    return pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources %s >>" % resources,
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            stream(content),
            *more,
        ],
        **kw,
    )


def bombs() -> dict[str, bytes]:
    out = {}
    out["flate-bomb"] = one_page(b" " * (400 << 20))
    out["many-chars"] = one_page(b"BT /F1 12 Tf 72 700 Td " + b"(" + b"a" * 1000 + b") Tj " * 1 + b"(aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa) Tj " * 200_000 + b"ET")
    out["many-lines"] = one_page(b"".join(b"%d 0 m %d 800 l S 0 %d m 800 %d l S " % (i, i, i, i) for i in range(0, 20000)))
    out["grid"] = one_page(b"".join(b"%d 0 m %d 790 l S 0 %d m 600 %d l S " % (i, i, i, i) for i in range(0, 790, 4)))
    out["deep-arrays"] = one_page(b"[" * 2_000_000 + b"]" * 2_000_000 + b" TJ")
    out["deep-dicts"] = one_page(b"<< /a " * 1_000_000 + b">> " * 1_000_000 + b"BDC")
    out["many-operands"] = one_page(b"1 " * 3_000_000 + b"re f")
    out["many-q"] = one_page(b"q " * 3_000_000 + b"Q " * 3_000_000)
    out["huge-path"] = one_page(b"0 0 m " + b"1 1 l " * 3_000_000 + b"S")
    out["many-subpaths"] = one_page(b"0 0 m 1 1 l " * 1_000_000 + b"S")
    out["curves"] = one_page(b"0 0 m " + b"1 1 2 2 3 3 c " * 500_000 + b"S")
    out["self-form"] = one_page(b"/X Do", b"<< /XObject << /X 6 0 R >> >>", [stream(b"/X Do /X Do", b" /Type /XObject /Subtype /Form /BBox [0 0 1 1] /Resources << /XObject << /X 6 0 R >> >>")])
    chain = []
    for i in range(40):
        chain.append(stream(b"/X Do " * 8, b" /Type /XObject /Subtype /Form /BBox [0 0 1 1] /Resources << /XObject << /X %d 0 R >> >>" % (7 + i)))
    chain.append(stream(b"BT ET", b" /Type /XObject /Subtype /Form /BBox [0 0 1 1]"))
    out["form-fanout"] = one_page(b"/X Do", b"<< /XObject << /X 6 0 R >> >>", chain)
    out["page-cycle"] = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [2 0 R 3 0 R] /Count 9 >>", b"<< /Type /Pages /Kids [2 0 R 3 0 R] >>"])
    out["many-pages-one-object"] = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [%s] >>" % (b"3 0 R " * 200_000), b"<< /Type /Page >>"])
    out["ref-cycle"] = one_page(b"BT /F1 12 Tf (x) Tj ET", b"5 0 R", [b"6 0 R"])
    out["length-lies"] = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] >>", b"<< /Type /Page /Contents 4 0 R >>", b"<< /Length 99999999999 >>\nstream\nBT ET\nendstream"])
    cmap = b"begincmap\n" + b"100 beginbfrange\n" + b"<0000> <ffff> <0041>\n" * 100 + b"endbfrange\n" * 1 + b"endcmap"
    out["cmap-bomb"] = one_page(b"BT /F1 12 Tf (ab) Tj ET", b"<< /Font << /F1 6 0 R >> >>", [b"<< /Type /Font /Subtype /Type0 /BaseFont /A /Encoding /Identity-H /DescendantFonts [7 0 R] /ToUnicode 8 0 R >>", b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /A /W [%s] >>" % (b"0 65535 500 " * 5000), stream(cmap)])
    # many fonts, each with large tables: the budgets must hold across the whole document
    wide = b"begincmap\n100 beginbfrange\n" + b"".join(b"<%04x> <%04x> <0041>\n" % (i * 600, i * 600 + 599) for i in range(100)) + b"endbfrange\nendcmap"
    again = b"begincmap\n" + (b"100 beginbfrange\n" + b"<0000> <ffff> <0041>\n" * 100 + b"endbfrange\n") * 300 + b"endcmap"
    type0 = b"<< /Type /Font /Subtype /Type0 /Encoding /%s %s/DescendantFonts [<< /Subtype /CIDFontType0 /CIDSystemInfo << /Registry (Adobe) /Ordering (%s) >> /W [0 60000 500] >>] >>"
    simple = b"<< /Type /Font /Subtype /Type1 /BaseFont /A /ToUnicode 5 0 R >>"
    for name, font, count, cmap_stream in [
        ("fonts-shared-tounicode", type0 % (b"Identity-H", b"/ToUnicode 5 0 R ", b"Identity"), 1000, wide),
        ("fonts-collection", type0 % (b"UniCNS-UCS2-H", b"", b"CNS1"), 3000, wide),
        ("simple-fonts-shared-tounicode", simple, 3000, wide),
        ("tounicode-repeated-ranges", simple, 3, again),
    ]:
        content = b"BT " + b"".join(b"/F%d 9 Tf (ab) Tj " % i for i in range(count)) + b"ET"
        names = b" ".join(b"/F%d %d 0 R" % (i, 6 + i) for i in range(count))
        out[name] = pdf(
            [
                b"<< /Type /Catalog /Pages 2 0 R >>",
                b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                b"<< /Type /Page /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << %s >> >> >>" % names,
                stream(content),
                stream(cmap_stream),
                *[font] * count,
            ]
        )
    out["widths-bomb"] = one_page(b"BT /F1 12 Tf (ab) Tj ET", b"<< /Font << /F1 6 0 R >> >>", [b"<< /Type /Font /Subtype /TrueType /BaseFont /A /FirstChar -2000000000 /Widths [%s] >>" % (b"1 " * 500_000)])
    out["huge-numbers"] = one_page(b"BT /F1 " + b"9" * 400 + b" Tf " + b"-" + b"9" * 400 + b" 1e999 Td (abc) Tj ET " + b"9" * 500 + b" 0 m 1 1 l S")
    out["huge-mediabox"] = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] >>", b"<< /Type /Page /MediaBox [%s %s %s %s] /Rotate 99999999999999999999 >>" % (b"9" * 400, b"-" + b"9" * 400, b"9" * 400, b"9" * 400)])
    out["xref-size"] = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [] >>"], xref=False) + b"xref\n0 2000000000\ntrailer\n<< /Size 2000000000 /Root 1 0 R >>\nstartxref\n20\n%%EOF\n"
    out["objstm-lies"] = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", stream(b"9 0 10 5 " * 3, b" /Type /ObjStm /N 500000000 /First 4000000000")], xref=False)
    out["predictor"] = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] >>", b"<< /Type /Page /Contents 4 0 R >>", stream(b"x" * 1000, b" /DecodeParms << /Predictor 12 /Columns 999999999 /Colors 999999 /BitsPerComponent 77 >>")])
    out["lzw"] = one_page(b"", more=[]).replace(b"/FlateDecode", b"/LZWDecode  ")
    out["inline-image-unterminated"] = one_page(b"BI /W 1 /H 1 ID " + b"E" * 3_000_000)
    out["unterminated"] = one_page(b"(" * 3_000_000)
    # hostile encryption dictionaries
    base = one_page(b"BT /F1 12 Tf (x) Tj ET")
    for name, entry in {
        "r6-empty-strings": b"/V 5 /R 6 /CF << /StdCF << /CFM /AESV3 >> >> /StmF /StdCF /StrF /StdCF",
        "r6-short-strings": b"/V 5 /R 6 /CF << /StdCF << /CFM /AESV3 >> >> /StmF /StdCF /StrF /StdCF /O <00> /U <00> /OE <00> /UE <00>",
        "r3-huge-length": b"/V 2 /R 3 /Length 99999999999 /O <00> /U <00> /P 99999999999999999999",
        "r4-no-filters": b"/V 4 /R 4 /StmF /Missing /StrF /Missing",
    }.items():
        trailer = b"/Encrypt << /Filter /Standard %s >> /ID [<00>] /Root" % entry
        out[f"encrypt-{name}"] = base.replace(b"/Root", trailer, 1)
    # text placed far out, for layout padding
    out["far-text"] = one_page(b"".join(b"BT /F1 12 Tf %d %d Td (x) Tj ET " % (10 ** (i % 9), 10 ** (i % 7)) for i in range(5000)))
    deep = [stream(b"/X Do", b" /Type /XObject /Subtype /Form /BBox [0 0 1 1] /Resources << /XObject << /X %d 0 R >> >>" % (7 + i)) for i in range(20_000)]
    out["forms-20000-deep"] = one_page(b"/X Do", b"<< /XObject << /X 6 0 R >> >>", deep)
    nodes = [b"<< /Type /Pages /Kids [%d 0 R] >>" % (i + 3) for i in range(20_000)]
    out["page-tree-20000-deep"] = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", *nodes, b"<< /Type /Page >>"])
    # 2,000 pages sharing one stream that inflates to 60 MB: the work limit, not the page count, sets the time
    shared = stream(b" " * 60_000_000 + b"BT /F1 12 Tf 72 700 Td (x) Tj ET")
    pages = [b"<< /Type /Page /Parent 2 0 R /Contents 3 0 R >>"] * 2000
    kids = b" ".join(b"%d 0 R" % (4 + i) for i in range(len(pages)))
    out["shared-content-pages"] = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [%s] >>" % kids, shared, *pages])
    out["empty"] = b""
    out["header-only"] = b"%PDF-1.7\n"
    out["garbage"] = bytes(random.Random(7).randbytes(1 << 20))
    out["obj-lines"] = b"%PDF-1.4\n" + b"1 0 obj\n" * 300_000
    out["huge-obj-number"] = b"%PDF-1.4\n99999999999999999999 99999999999 obj\n<</Type/Catalog>>\nendobj\ntrailer<</Root 99999999999999999999 0 R>>\n"
    return out


def annotation_bombs(rng: random.Random, each: int) -> dict[str, bytes]:
    """The annotation cases with changed bytes, and pages whose annotations ask for far too much."""
    out = {}
    for path in sorted((ROOT / "tests" / "cases").glob("N*.pdf")):
        data = path.read_bytes()
        for i in range(each):
            damaged = bytearray(data)
            for _ in range(rng.choice([1, 2, 5, 20])):
                damaged[rng.randrange(len(data))] = rng.choice([0, 32, 47, 60, 62, 91, 93, 255, rng.randrange(256)])
            out[f"{path.stem}:{i}"] = bytes(damaged)

    def noted(annots: bytes, more: list[bytes]) -> bytes:
        page = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources << /Font << /F1 4 0 R >> >> /Annots %s >>" % annots
        return pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", page, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", stream(b"BT /F1 12 Tf 72 700 Td (x) Tj ET"), *more])

    form = b"/Subtype /Form /BBox [0 0 100 20] /Resources << /Font << /F1 4 0 R >> >>"
    note = b"<< /Subtype /Widget /FT /Tx /Rect [72 %d 172 %d] /V (value %d) %s >>"
    heavy = stream(b"BT /F1 1 Tf (0123456789012345678901234567890123456789) Tj ET " * 20000, form)
    out["a thousand boxes with one long appearance"] = noted(b"[" + b" ".join(note % (i % 700, i % 700 + 20, i, b"/AP << /N 6 0 R >>") for i in range(1000)) + b"]", [heavy])
    out["fifty thousand values in one place"] = noted(b"[" + b" ".join(note % (600, 620, i, b"/DA (/F1 0 Tf)") for i in range(50000)) + b"]", [])
    out["a value of a million letters"] = noted(b"[<< /Subtype /Widget /FT /Tx /Ff 4096 /DA (/F1 0 Tf) /Rect [72 72 100 100] /V 6 0 R >>]", [stream(b"word " * 200000)])
    out["parents in a ring"] = noted(b"[<< /Subtype /Widget /Rect [72 72 172 92] /Parent 6 0 R >>]", [b"<< /Parent 7 0 R >>", b"<< /Parent 6 0 R >>"])
    out["a choice of many"] = noted(b"[" + b"<< /Subtype /Widget /FT /Ch /Rect [72 72 172 92] /V (z) /Opt 6 0 R >> " * 3000 + b"]", [b"[" + b"[(a) (b)] " * 10000 + b"]"])
    return out


def picture_fuzz(rng: random.Random, each: int) -> dict[str, bytes]:
    """The picture cases with damaged pictures, and pictures that ask for far too much."""
    out = {}
    for path in sorted((ROOT / "tests" / "cases").glob("S*.pdf")):
        data = path.read_bytes()
        start = data.rfind(b"/Subtype /Image")
        if start < 0:
            continue
        start = data.index(b"stream\n", start) + 7
        end = data.index(b"\nendstream", start)
        for i in range(each):
            damaged = bytearray(data)
            reach = min(end - start, rng.choice([64, 400, end - start]))
            for _ in range(rng.choice([1, 3, 20, 200])):
                damaged[start + rng.randrange(reach)] = rng.choice([0, 255, 127, rng.randrange(256)])
            out[f"{path.stem}:{i}"] = bytes(damaged)
    image = b"/Type /XObject /Subtype /Image /ColorSpace /DeviceGray /BitsPerComponent %d /Width %d /Height %d"
    place = b"q 612 0 0 792 0 0 cm /I Do Q "
    use = b"<< /XObject << /I 6 0 R >> >>"
    out["thousands of whole-page pictures"] = one_page(place * 20000, use, [stream(b"\x80" * 10000, image % (8, 100, 100))])
    out["a picture of 65535 by 65535"] = one_page(place, use, [stream(bytes(1000), image % (1, 65535, 65535))])
    out["a picture of 120 million samples"] = one_page(place, use, [stream(bytes(15_000_000), image % (1, 12000, 10000))])
    many = b" ".join(b"/I%d %d 0 R" % (k, 6 + k) for k in range(300))
    out["many large pictures"] = one_page(b" ".join(b"q 612 0 0 792 0 0 cm /I%d Do Q" % k for k in range(300)), b"<< /XObject << %s >> >>" % many, [stream(bytes(4_000_000), image % (1, 8000, 4000))] * 300)
    return out


def encrypt_fuzz() -> dict[str, bytes]:
    """Every entry of an /Encrypt dictionary replaced by every kind of wrong value."""
    base = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
                stream(b"BT /F1 12 Tf 72 700 Td (x) Tj ET")])
    hex32 = b"<" + b"00112233445566778899aabbccddeeff" * 2 + b">"
    hex48 = b"<" + b"00112233445566778899aabbccddeeff" * 3 + b">"
    usual = {
        "V": b"4", "R": b"4", "Length": b"128", "P": b"-4", "O": hex32, "U": hex32, "OE": hex32, "UE": hex32,
        "CF": b"<< /StdCF << /CFM /AESV2 >> >>", "StmF": b"/StdCF", "StrF": b"/StdCF", "Filter": b"/Standard", "EncryptMetadata": b"true",
    }
    newest = {**usual, "V": b"5", "R": b"6", "Length": b"256", "O": hex48, "U": hex48, "CF": b"<< /StdCF << /CFM /AESV3 >> >>"}
    wrong = {
        "empty": b"", "zero": b"0", "minus": b"-1", "huge": b"99999999999999999999", "float": b"1.5e30", "nostring": b"()",
        "nul": b"<00>", "long": b"(" + b"a" * 4000 + b")", "array": b"[]", "dict": b"<<>>", "name": b"/Nothing", "dangling": b"999 0 R",
    }
    out = {}
    for label, entries in (("r4", usual), ("r6", newest)):
        for key in entries:
            for kind, value in wrong.items():
                body = b" ".join(b"/%s %s" % (k.encode(), value if k == key else v) for k, v in entries.items())
                trailer = b"/Encrypt << %s >> /ID [<00> <00>] /Root" % body
                out[f"{label}-{key}-{kind}"] = base.replace(b"/Root", trailer, 1)
    return out


def truncated_while_read(binary: str, work: pathlib.Path, check_one) -> None:
    """Shortens a large file 0 to 160 ms after the command starts on it."""
    big = work / "big.pdf"
    whole = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                 b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
                 stream(b"BT /F1 12 Tf 72 700 Td (x) Tj ET"), stream(os.urandom(200 << 20), flate=False)])
    for i, delay in enumerate(range(0, 170, 8)):
        big.write_bytes(whole)
        pid = os.fork()
        if pid == 0:
            time.sleep(delay / 1000)
            os.truncate(big, len(whole) // (2 + i % 5))
            os._exit(0)
        check_one(f"truncated-after-{delay}ms", big)
        os.waitpid(pid, 0)
    big.unlink()


def mutate(data: bytes, rng: random.Random) -> bytes:
    b = bytearray(data)
    for _ in range(rng.choice([1, 1, 2, 5, 20])):
        if not b:
            break
        kind = rng.randrange(6)
        at = rng.randrange(len(b))
        if kind == 0:
            b[at] ^= 1 << rng.randrange(8)
        elif kind == 1:
            del b[at : at + rng.choice([1, 4, 64, 1000])]
        elif kind == 2:
            b[at:at] = b[rng.randrange(len(b)) :][: rng.choice([4, 64, 500])]
        elif kind == 3:
            digits = [i for i in range(at, min(len(b), at + 3000)) if 48 <= b[i] <= 57]
            if digits:
                i = rng.choice(digits)
                b[i : i + 1] = rng.choice([b"0", b"-1", b"99999999999", b"18446744073709551616", b"2147483647", b"."])
        elif kind == 4:
            names = [b"/Length", b"/Kids", b"/Contents", b"/Font", b"/Filter", b"/Root", b"/W", b"/Widths", b"/N", b"/First"]
            old = rng.choice(names)
            i = b.find(old, at)
            if i >= 0:
                b[i : i + len(old)] = rng.choice(names)
        else:
            b[at:at] = rng.choice([b"<<", b"[", b"(", b" 0 R ", b"endobj\n", b"stream\n", b"\x00" * 50])
    return bytes(b)


def run(binary: str, args: list[str], path: str) -> tuple[int, float, int, bytes]:
    """Exit status (negative for a signal), seconds, peak RSS in KiB and stderr."""
    r, w = os.pipe()
    start = time.monotonic()
    pid = os.fork()
    if pid == 0:
        os.close(r)
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, 1)
        os.dup2(w, 2)
        resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))
        signal.alarm(int(SECONDS) + 5)
        os.execv(binary, [binary, *args, path])
    os.close(w)
    err = b""
    while chunk := os.read(r, 65536):
        err = (err + chunk)[:2000]
    os.close(r)
    _, status, usage = os.wait4(pid, 0)
    code = os.waitstatus_to_exitcode(status)
    return code, time.monotonic() - start, usage.ru_maxrss, err


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", default=str(ROOT / "pdfblood"))
    parser.add_argument("--corpus", default=str(ROOT / "corpus"))
    parser.add_argument("--work", default=str(ROOT / "build" / "hostile"))
    parser.add_argument("--mutants", type=int, default=8)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--files", type=int, default=0, help="how many corpus files to cut and mutate; 0 is all")
    args = parser.parse_args()

    corpus = pathlib.Path(args.corpus)
    work = pathlib.Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    fails = []
    count = 0
    worst_time = (0.0, "")
    worst_rss = (0, "")

    def check(name: str, path: pathlib.Path, commands=COMMANDS) -> None:
        nonlocal count, worst_time, worst_rss
        for command in commands:
            code, seconds, rss, err = run(args.binary, command, str(path))
            count += 1
            label = f"{name} [{' '.join(command)}]"
            worst_time = max(worst_time, (seconds, label))
            worst_rss = max(worst_rss, (rss, label))
            if code not in ALLOWED or seconds > SECONDS or rss > RSS_KB:
                first = err.decode("utf-8", "replace").strip().split("\n")[0][:300]
                fails.append(f"{label}: exit {code}, {seconds:.1f} s, {rss // 1024} MB: {first}")
                keep = work / f"fail-{len(fails)}.pdf"
                keep.write_bytes(path.read_bytes())

    for p in sorted(p for p in corpus.rglob("*.pdf") if "from-oss-fuzz" in p.parts):
        check(str(p.relative_to(corpus)), p)
    print(f"oss-fuzz done: {count} runs, {len(fails)} failures", flush=True)

    scratch = work / "input.pdf"
    for name, data in bombs().items():
        scratch.write_bytes(data)
        check(f"bomb:{name}", scratch)
    print(f"bombs done: {count} runs, {len(fails)} failures", flush=True)

    for name, data in picture_fuzz(random.Random(args.seed), 5 * args.mutants).items():
        scratch.write_bytes(data)
        check(f"picture:{name}", scratch, [["inspect", "--look", "--json"]])
    print(f"pictures done: {count} runs, {len(fails)} failures", flush=True)

    for name, data in annotation_bombs(random.Random(args.seed), 5 * args.mutants).items():
        scratch.write_bytes(data)
        check(f"annotations:{name}", scratch, [["text"], ["markdown"], ["inspect", "--json"]])
    print(f"annotations done: {count} runs, {len(fails)} failures", flush=True)

    for name, data in encrypt_fuzz().items():
        scratch.write_bytes(data)
        check(f"encrypt:{name}", scratch, [["text"]])
    truncated_while_read(args.binary, work, lambda name, path: check(name, path, [["text"]]))
    print(f"encryption entries and truncation while reading done: {count} runs, {len(fails)} failures", flush=True)

    chosen = sorted(corpus.rglob("*.pdf"))
    if args.files and args.files < len(chosen):
        chosen = sorted(random.Random(args.seed).sample(chosen, args.files))
    for p in chosen:
        data = p.read_bytes()
        rng = random.Random(f"{args.seed}:{p.name}")
        rel = str(p.relative_to(corpus))
        for cut in [len(data) // 100, len(data) // 10, len(data) // 3, len(data) // 2, len(data) * 9 // 10, max(0, len(data) - 20)]:
            scratch.write_bytes(data[:cut])
            check(f"cut:{rel}:{cut}", scratch, [["words", "--json"], ["tables", "--json"]])
        for i in range(args.mutants):
            scratch.write_bytes(mutate(data, rng))
            check(f"mutant:{rel}:{i}", scratch, [["words", "--json"], ["tables", "--json"]])

    print(f"{count} runs, {len(fails)} failures")
    print(f"worst time {worst_time[0]:.2f} s ({worst_time[1]})")
    print(f"worst peak RSS {worst_rss[0] // 1024} MB ({worst_rss[1]})")
    for f in fails[:60]:
        print("FAIL", f)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
