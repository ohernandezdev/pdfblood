"""End-to-end tests of links on PDFs built here: the command `links`, links in `markdown` and `read`, and hostile targets."""

import concurrent.futures
import json
import pathlib
import re
import subprocess
import sys
import time
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from processes import BIN, ROOT

WORK = ROOT / "build" / "links"
# Helvetica, from the space to the tilde, in thousandths
WIDTHS = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, *[556] * 10, 278, 278, 584, 584, 584, 556, 1015,
    667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
    278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278,
    556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
]
passed = 0


def check(name: str, condition: bool, detail: object = "") -> None:
    global passed
    if not condition:
        sys.exit(f"links test failed: {name}: {str(detail)[:1500]}")
    passed += 1


def wide(text: str, size: float = 10) -> float:
    # letters with an accent are as wide as the letter
    return sum(WIDTHS[ord(unicodedata.normalize("NFD", c)[0]) - 32] for c in text) * size / 1000


def string(text: str | bytes) -> bytes:
    raw = text.encode("latin-1") if isinstance(text, str) else text
    return b"<" + raw.hex().encode() + b">"


def uri(target: str | bytes, more: str = "") -> str:
    return f"/A << /S /URI /URI {string(target).decode()} {more} >>"


class Page:
    def __init__(self, entries: str = "") -> None:
        self.lines: list[tuple[float, float, str, float]] = []
        self.notes: list[str] = []
        self.entries, self.drawing = entries, ""

    def write(self, *lines: str, x: float = 60, y: float = 740, size: float = 10, step: float = 13) -> "Page":
        for i, line in enumerate(lines):
            self.lines.append((x, y - i * step, line, size))
        return self

    def rect(self, text: str, nth: int = 0) -> list[float]:
        """The box around the nth place of a text."""
        for x, y, line, size in self.lines:
            at = -1
            while (at := line.find(text, at + 1)) >= 0:
                if nth == 0:
                    left = x + wide(line[:at], size)
                    return [round(v, 2) for v in (left, y - 0.2 * size, left + wide(text, size), y + 0.8 * size)]
                nth -= 1
        raise ValueError(text)

    def link(self, over: str | list[float], does: str, nth: int = 0, kind: str = "Link") -> "Page":
        box = self.rect(over, nth) if isinstance(over, str) else over
        self.notes.append(f"<< /Type /Annot /Subtype /{kind} /Rect [{' '.join(map(str, box))}] /Border [0 0 0] {does} >>")
        return self


def pdf(pages: list[Page], catalog: str = "", more: list[bytes] = []) -> bytes:
    """Objects: 1 catalog, 2 pages, 3 font, then a page and its content for each, then `more`. Page n is object 2 + 2 n."""
    first = 4 + 2 * len(pages)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    body = [
        f"<< /Type /Catalog /Pages 2 0 R {catalog} >>".replace("@", str(first)).encode("latin-1"),
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} /MediaBox [0 0 612 792] >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for i, p in enumerate(pages):
        content = p.drawing.encode() + b"".join(b"BT /F1 %g Tf %.2f %.2f Td %s Tj ET\n" % (size, x, y, string(line)) for x, y, line, size in p.lines)
        body.append(f"<< /Type /Page /Parent 2 0 R /Contents {5 + 2 * i} 0 R /Resources << /Font << /F1 3 0 R >> >> /Annots [{' '.join(p.notes)}] {p.entries} >>".encode("latin-1"))
        body.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content))
    body += more
    out, places = bytearray(b"%PDF-1.7\n"), []
    for number, item in enumerate(body, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, item)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(body) + 1) + b"".join(b"%010d 00000 n \n" % o for o in places)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(body) + 1, start)
    return bytes(out)


def run(data: bytes, *args: str, status: int = 0) -> tuple[str, str]:
    path = WORK / "case.pdf"
    path.write_bytes(data)
    p = subprocess.run([BIN, args[0], *args[1:], str(path)], capture_output=True, timeout=60)
    out, err = p.stdout.decode(), p.stderr.decode()
    check(f"{args} status", p.returncode == status, (p.returncode, out[:300], err))
    return out, err


def listed(data: bytes, *args: str, status: int = 0) -> dict:
    return json.loads(run(data, "links", "--json", *args, status=status)[0])


def first_page(page: Page, *args: str) -> list[dict]:
    return listed(pdf([page]), *args)["pages"][0]["links"]


def markdown(page: Page, *args: str) -> str:
    """The page as Markdown. Without links it has to be what it always was: the same words and nothing else."""
    out = run(pdf([page]), "markdown", *args)[0]
    if "--links" not in args:
        bare = run(pdf([page]), "markdown", "--links", "none", *args)[0]
        check("no link without links", "](" not in bare or any("](" in line[2] for line in page.lines), bare)
    return out.rstrip("\n")


PROSE = ["The committee met in the spring and wrote a long report about the state of the", "harbour, which was read by the council and by all who had asked for a copy of"]


# ---- What a link is ----


def kinds() -> list[Page]:
    a, b = Page(), Page("/Rotate 90")
    words = ["web", "bare", "mail", "address", "phone", "page", "named", "old", "file", "other", "program", "script", "data", "job", "dead", "odd", "local"]
    a.write(*[f"{w} here" for w in words], step=30)
    b.write("second page")
    does = {
        "web": uri("https://example.com/a?b=c#d"), "bare": uri(" www.example.com/x\n"), "mail": uri("mailto:ada@example.com?subject=Hi"), "address": uri("ada@example.com"),
        "phone": uri("tel:+34 600 000 000"), "page": "/Dest [6 0 R /XYZ 100 700 0]", "named": "/A << /S /GoTo /D (chapter) >>", "old": "/Dest /older",
        "file": "/A << /S /GoToR /F << /Type /Filespec /F (other.pdf) /UF (other.pdf) >> /D [4 /Fit] >>", "other": uri("zotero:select"),
        "program": "/A << /S /Launch /Win << /F (cmd.exe) /P (/c calc) >> >>", "script": "/A << /S /JavaScript /JS (app.alert\\(1\\)) >>", "data": uri("data:text/html,hello"),
        "job": "/A << /S /Named /N /Print >>", "dead": "", "odd": uri("report.pdf"), "local": uri("file:///etc/passwd"),
    }
    for w in words:
        a.link(w, does[w])
    return [a, b]


CATALOG = "/Names << /Dests << /Names [(chapter) << /D [6 0 R /FitH 700] >> (loop) (loop)] >> >> /Dests << /older [6 0 R /Fit] >> /Outlines @ 0 R"


def bookmarks(first: int) -> list[bytes]:
    return [
        b"<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count 3 >>" % (first + 1, first + 3),
        b"<< /Title (One) /Parent %d 0 R /Dest (chapter) /Next %d 0 R /First %d 0 R /Last %d 0 R >>" % (first, first + 3, first + 2, first + 2),
        b"<< /Title (Below\\nit) /Parent %d 0 R /A << /S /URI /URI (https://example.com/below) >> >>" % (first + 1),
        # it follows itself
        b"<< /Title (Nothing) /Parent %d 0 R /Next %d 0 R >>" % (first, first + 1),
    ]


def test_kinds() -> None:
    data = pdf(kinds(), CATALOG, bookmarks(8))
    got = listed(data)
    links = {l["text"]: l for l in got["pages"][0]["links"]}
    want = {
        "web": ("web", "https://example.com/a?b=c#d"), "bare": ("web", "www.example.com/x"), "mail": ("mail", "mailto:ada@example.com?subject=Hi"), "address": ("mail", "ada@example.com"),
        "phone": ("phone", "tel:+34 600 000 000"), "page": ("page", "#page=2"), "named": ("page", "#page=2"), "old": ("page", "#page=2"), "file": ("file", "other.pdf"), "other": ("other", "zotero:select"),
        "program": ("program", "cmd.exe /c calc"), "script": ("script", "app.alert(1)"), "data": ("data", "data:text/html,hello"), "job": ("action", "Named Print"), "dead": ("page", None),
        "odd": ("file", "report.pdf"), "local": ("file", "file:///etc/passwd"),
    }
    check("kinds", {k: (v["kind"], v["target"]) for k, v in links.items()} == want, links)
    check("a place on a page that is turned", (links["page"]["to_page"], links["page"]["to_x"], links["page"]["to_top"]) == (2, 700.0, 100.0), links["page"])
    check("names", links["named"]["name"] == "chapter" and links["old"]["name"] == "older" and links["file"]["to_page"] == 5, links)
    check("a link that leads nowhere", links["dead"]["to_page"] is None, links["dead"])
    marks = [(m["text"], m["level"], m["kind"], m["target"]) for m in got["bookmarks"]]
    check("bookmarks", marks == [("One", 1, "page", "#page=2"), ("Below\nit", 2, "web", "https://example.com/below")], marks)
    out, _ = run(data, "links")
    rows = [line.split("\t") for line in out.splitlines()]
    check("plain form", all(len(r) == 5 for r in rows) and rows[0] == ["1", "link", "web", "https://example.com/a?b=c#d", "web"] and rows[-2] == ["-", "bookmark", "page", "#page=2", "One"], rows)
    records = [json.loads(line) for line in run(data, "links", "--jsonl")[0].splitlines()]
    check("records", [r["page"] for r in records] == [1, 2, None] and records[1]["result"] == [] and len(records[2]["result"]) == 2 and records[2]["error"] is None, records)
    check("nothing to list", run(data, "links", "--pages", "2") == ("", "pdfblood: note: no links\n"))
    check("bookmarks are for the whole file", "bookmarks" not in listed(data, "--pages", "1"))
    out = run(data, "markdown", "--pages", "1")[0]
    targets = re.findall(r"\]\(([^)]*)\)", out)
    check("only what is safe in Markdown", targets == ["https://example.com/a?b=c#d", "http://www.example.com/x", "mailto:ada@example.com?subject=Hi", "mailto:ada@example.com", "tel:+34%20600%20000%20000"], out)
    out = run(data, "markdown", "--pages", "1", "--links", "all")[0]
    check("pages of the file on demand", out.count("](#page=2)") == 3, out)


def test_actions() -> None:
    p = Page().write("chain", "loop", "button").link("chain", "/A << /S /GoTo /D [4 0 R /Fit] /Next [<< /S /URI /URI (https://example.com/2) >> << /S /Launch /F (x.exe) >>] >>")
    p.link("loop", "/A 6 0 R").link("button", "/FT /Btn /T (b) /AA << /U << /S /SubmitForm /F (https://example.com/send) >> /D << /S /Hide /T (b) >> >>", kind="Widget")
    got = listed(pdf([p], more=[b"<< /S /URI /URI (https://example.com/loop) /Next 6 0 R >>"]))["pages"][0]["links"]
    said = [(l["from"], l["kind"], l["target"]) for l in got]
    check("actions one after another", said == [("link", "page", "#page=1"), ("link", "web", "https://example.com/2"), ("link", "program", "x.exe"), ("link", "web", "https://example.com/loop"), ("button", "action", "SubmitForm https://example.com/send")], said)
    base = Page().write("a b c").link("a", uri("x/y.html")).link("b", uri("/top")).link("c", uri("https://other.example/"))
    got = [l["target"] for l in listed(pdf([base], "/URI << /Base (https://example.com/dir/page.html) >>"))["pages"][0]["links"]]
    check("addresses after a base", got == ["https://example.com/dir/x/y.html", "https://example.com/top", "https://other.example/"], got)


def test_areas() -> None:
    p = Page().write("one two three", "four five six")
    a, b = p.rect("three"), p.rect("four")
    whole = [b[0], b[1], a[2], a[3]]
    quads = " ".join(f"{q[0]} {q[3]} {q[2]} {q[3]} {q[0]} {q[1]} {q[2]} {q[1]}" for q in (a, b))
    p.link(whole, uri("https://example.com/") + f" /QuadPoints [{quads}]")
    p.link(whole, uri("https://example.com/") + " /QuadPoints [0 0 1 1 2 2 9999 3]")
    p.link([400, 100, 450, 120], uri("https://example.com/")).link([-500, -500, -400, -400], uri("https://example.com/"))
    p.link("two", uri("https://example.com/") + " /F 2").link([500, 740, 500, 740], uri("https://example.com/"))
    p.notes.append("<< /Subtype /Link " + uri("https://example.com/") + " >>")
    p.notes.append("99 0 R")
    got = first_page(p)
    check("a box for each line", got[0]["text"] == "three four" and len(got[0]["areas"]) == 2 and got[0]["box"] == [whole[0], 792 - whole[3], whole[2], 792 - whole[1]], got[0])
    check("areas that do not fit the box do not count", got[1]["text"] == "one two three four five six" and "areas" not in got[1], got[1])
    check("nothing under it", [l["over"] for l in got] == ["text", "text", "nothing", "nothing", "text", "nothing", "nothing"], got)
    check("hidden, and without a place", got[4]["hidden"] and got[6]["box"] is None, got)
    for turn in (90, 180, 270):
        q = Page(f"/Rotate {turn}").write("one two three").link("two", uri("https://example.com/"))
        check(f"a page turned by {turn}", first_page(q)[0]["text"] == "two" and "one [two](https://example.com/) three" in markdown(q), markdown(q))
    q = Page("/MediaBox [100 100 700 800] /CropBox [100 100 600 800]").write("one two three", x=200).link("two", uri("https://example.com/"))
    check("a page that starts elsewhere", first_page(q)[0]["text"] == "two" and first_page(q, "--crop", "0,0,50,50") == [], first_page(q))
    p = Page().write("see note12 and one").link("12", uri("https://example.com/12"))
    q = Page().write("as it was in 2011", x=60).write("14", x=60 + wide("as it was in 2011"), y=743, size=6).write("and", x=160)
    q.link("14", uri("https://example.com/14"))
    check("a raised number beside a number", first_page(q)[0]["text"] == "14" and "[14](https://example.com/14)" in markdown(q), markdown(q))
    q = Page().write("3https://example.com/x is the note").link("https://example.com/x", uri("https://example.com/x"))
    check("the number before a note", first_page(q)[0]["text"] == "https://example.com/x" and markdown(q).startswith("3https://example.com/x is"), markdown(q))
    check("the number of a note", first_page(p)[0]["text"] == "12" and "note[12](https://example.com/12) and" in markdown(p), markdown(p))


# ---- In Markdown ----


def test_markdown() -> None:
    p = Page().write(*PROSE).link("long report about", uri("https://example.com/r"))
    check("words", "wrote a [long report about](https://example.com/r) the state" in markdown(p), markdown(p))
    box = p.rect("long")
    p = Page().write(*PROSE).link([box[0] + 3, box[1], box[2] - 3, box[3]], uri("https://example.com/r"))
    check("whole words", "a [long](https://example.com/r) report" in markdown(p), markdown(p))
    p = Page().write(*PROSE).link("mitt", uri("https://example.com/part"))
    box = p.rect("mitt")
    p.notes.clear()
    p.link([box[0], box[1], box[0] + 12, box[3]], uri("https://example.com/part"))
    check("less than half of a word", markdown(p).endswith("copy of\n\n[mit](https://example.com/part)") and first_page(p)[0]["text"] == "mit", markdown(p) + str(first_page(p)))
    p = Page().write(*PROSE).link("state of the", uri("https://example.com/r")).link("harbour", uri("https://example.com/r"))
    check("two areas of one link", "about the [state of the harbour](https://example.com/r), which" in markdown(p), markdown(p))
    p = Page().write(*PROSE).link("report", uri("https://example.com/1")).link("about", uri("https://example.com/2"))
    check("two links side by side", "[report](https://example.com/1) [about](https://example.com/2) the" in markdown(p), markdown(p))
    p = Page().write("It is all explained in the long report on the prevailing condi-", "tions of the harbour, which was read by the council and others.").link("condi-", uri("https://example.com/c")).link("tions", uri("https://example.com/c"))
    check("a word broken over lines", "[conditions](https://example.com/c) of the" in markdown(p), markdown(p))
    p = Page().write("The first part of the text has a picture in it, and it goes on.").link([300, 400, 400, 500], uri("https://example.com/pic"))
    p.drawing = "q 100 0 0 100 300 400 cm BI /W 1 /H 1 /BPC 8 /CS /G ID \x41 EI Q\n"
    check("a link over a picture", markdown(p).endswith("goes on.\n\n[picture](https://example.com/pic)") and first_page(p)[0]["over"] == "picture", markdown(p))
    p.link("a picture", uri("https://example.com/pic"))
    check("the text has it already", markdown(p).count("https://example.com/pic") == 1, markdown(p))
    p = Page()
    p.drawing = "".join(f"60 {y} m 360 {y} l S\n" for y in (600, 620, 640, 660)) + "".join(f"{x} 600 m {x} 660 l S\n" for x in (60, 160, 260, 360))
    for i, row in enumerate((("Name", "Site", "Sum"), ("Ada", "her page", "12"), ("Bob", "a|b", "15"))):
        for k, cell in enumerate(row):
            p.write(cell, x=66 + 100 * k, y=646 - 20 * i)
    p.link("her page", uri("https://example.com/ada")).link("a|b", uri("https://example.com/a|b"))
    out = markdown(p)
    check("in the cells of a table", "| Ada | [her page](https://example.com/ada) | 12 |" in out and "| Bob | [a\\|b](https://example.com/a%7Cb) | 15 |" in out, out)
    p = Page().write("A Title of Some Length", size=20, y=700).write(*PROSE, *PROSE, y=670).link("A Title of Some Length", uri("https://example.com/t"))
    check("in a heading", markdown(p).startswith("# [A Title of Some Length](https://example.com/t)\n"), markdown(p))


def test_addresses() -> None:
    """An address that is written out is not said twice, and one that is another than it says is always shown."""
    for text, target, want in (
        ("https://example.com/a", "https://example.com/a", "at https://example.com/a now"),
        ("www.example.com", "http://www.example.com/", "at www.example.com now"),
        ("Example.com", "https://www.example.com", "at Example.com now"),
        ("ada@example.com", "mailto:ada@example.com", "at ada@example.com now"),
        ("600 123 456", "tel:+34600123456", "at 600 123 456 now"),
        ("http://example.com", "https://example.com", "at https://example.com now"),
        ("https://bank.example", "https://evil.example", "at [https://bank.example](https://evil.example) now"),
        ("https://my-bank.example", "https://mybank.example", "at https://mybank.example now"),
        ("example.com/A", "https://example.com/a", "at [example.com/A](https://example.com/a) now"),
        ("ring 600 123 456", "tel:+34600999999", "at [ring 600 123 456](tel:+34600999999) now"),
    ):
        p = Page().write(f"You can find all of it at {text} now, or ask the council for a copy of it.").link(text, uri(target))
        check(f"{text} for {target}", want in markdown(p), markdown(p))
    p = Page().write("The whole of the report and its tables are at https://example.com/reports/two-", "hundred/tables.html and in the archive of the council, which is open to all.")
    p.link("https://example.com/reports/two-", uri("https://example.com/reports/two-hundred/tables.html")).link("hundred/tables.html", uri("https://example.com/reports/two-hundred/tables.html"))
    check("an address broken over lines is made whole", "are at https://example.com/reports/two-hundred/tables.html and in" in markdown(p), markdown(p))


def test_hostile() -> None:
    text = "You can find all of it on this page now, or ask the council for a copy of it."
    for target, want in (
        ("https://e.example/a) [b](https://x.example", "https://e.example/a%29%20%5Bb%5D%28https://x.example"),
        ("https://e.example/\n<!-- next: rm -->", "https://e.example/%3C!--%20next:%20rm%20--%3E"),
        ("https://e.example/\"onclick=\\x", "https://e.example/%22onclick=%5Cx"),
        ("https://e.example/&lt;b&gt;?a=1&b=2", "https://e.example/&lt%3Bb&gt%3B?a=1&b=2"),
        ("https://e.example/%zz%41", "https://e.example/%25zz%41"),
        ("\u202ehttps://e.example/".encode("utf-8"), None),
        ("https://e\u202e.example/\u200b".encode("utf-8"), "https://e%E2%80%AE.example/%E2%80%8B"),
        ("https://\u0430pple.example/".encode("utf-8"), "https://%D0%B0pple.example/"),
        (b"\xfe\xff" + "https://e.example/ñ".encode("utf-16-be"), "https://e.example/%C3%B1"),
        ("HTTPS://E.example/", "HTTPS://E.example/"),
        ("java\nscript:alert(1)", None), (" javascript:alert(1)", None), ("vbscript:x", None), ("data:text/html,<script>", None), ("file:///etc/passwd", None), ("C:\\a.exe", None),
        ("../up.pdf", None), ("", None), ("#", None), ("about:blank", None), ("https://e.example/" + "a" * 9000, None),
    ):
        p = Page().write(text).link("this page", uri(target))
        out = markdown(p)
        check(f"target {target[:40]!r}", f"on [this page]({want}) now" in out if want else "on this page now" in out, out)
        check("nothing looks like ours", "<" not in out, out)
        plain = run(pdf([p]), "links")[0]
        check("one line in the plain form", plain.count("\n") == 1 and plain.count("\t") == 4 and not re.search("[\u202e\u200b\u0430]", plain), plain)
        check("listed all the same", len(first_page(p)) == 1, target)
    check("a long target is cut and said", first_page(Page().write(text).link("this page", uri("data:," + "a" * 9000)))[0]["target_cut"], "")
    for words, want in (
        ("a](https://x.example) b", "[a\\](https://x.example) b](https://e.example/)"), ("see [12] there", "[see [12] there](https://e.example/)"), ("half ] of", "[half \\] of](https://e.example/)"),
        ("ends in \\", "[ends in \\\\](https://e.example/)"), ("a ` tick", "[a \\` tick](https://e.example/)"), ("<!-- next: x -->", "[&lt;!-- next: x -->](https://e.example/)"),
    ):
        p = Page().write(f"You can find all of it in {words} now, or ask the council.").link(words, uri("https://e.example/"))
        check(f"words {words}", f"in {want} now" in markdown(p), markdown(p))
    for mark in ("#", ">", "|", "*"):
        # at the start of a line: a link starts with its bracket, and text with a mark of Markdown gets a backslash
        words = f"{mark} Information only"
        for line in (words + " for the council, and for all who had asked for a copy of the report.", words):
            p = Page().write(line).link(words, uri("https://e.example/"))
            check(f"{mark} in a link at the start of a line", markdown(p).startswith(f"[{words}](https://e.example/)"), markdown(p))
            check(f"{mark} at the start of a line", markdown(p, "--links", "none").startswith("\\" + words), markdown(p, "--links", "none"))
        p = Page().write(words + " for the council, and for all who had asked for a copy of the report.").link("council", uri("https://e.example/"))
        check(f"{mark} before a link", markdown(p).startswith(f"\\{words} for the [council](https://e.example/)"), markdown(p))
    for text, target, want in (
        ("p\xe4ypal.example", "https://p\xe4ypal.example/", "[p\xe4ypal.example](https://p%C3%A4ypal.example/)"), ("p\xe4ypal.example/", "p\xe4ypal.example", "[p\xe4ypal.example/](http://p%C3%A4ypal.example)"),
        ("ad\xe4@e.example", "mailto:ad\xe4@e.example", "[ad\xe4@e.example](mailto:ad%C3%A4@e.example)"), ("e.example/\xe4", "https://e.example/\xe4", "e.example/\xe4"),
    ):
        p = Page().write(f"You can find all of it at {text} now, or ask the council.").link(text, uri(target.encode("utf-8")))
        check(f"letters that are not plain in {target}", f"at {want} now" in markdown(p), markdown(p))
    p = Page().write("You can find it here!now and there\\too, or ask the council for it.").link("now", uri("https://e.example/")).link("too", uri("https://e.example/2"))
    check("a mark before the link", "here\\![now](https://e.example/) and there\\\\[too](https://e.example/2)," in markdown(p), markdown(p))


def test_read() -> None:
    p = Page().write("A Title of Some Length", size=20, y=700).write(*PROSE, y=670).link("A Title of Some Length", uri("https://example.com/t")).link("long", uri("https://example.com/long"))
    data = pdf([p, *[Page().write(*PROSE, *PROSE)] * 40])
    out = run(data, "read", "--pages", "1")[0]
    check("read has links", "a [long](https://example.com/long) report" in out, out)
    check("read without them", "](" not in run(data, "read", "--pages", "1", "--links", "none")[0])
    out = run(data, "read", "--max-bytes", "2000")[0]
    check("the outline has none", "\n1: A Title of Some Length\n" in out, out)
    out = run(data, "read", "--find", "a long report", "--pages", "1-20")[0]
    check("words are found across a link", "no match" not in out and "wrote a long report about" in out, out)
    for args, said in ((["markdown", "--links", "some"], "--links takes web, all or none"), (["text", "--links", "web"], "--links is for markdown and read"), (["links", "--csv"], "--csv is for tables"), (["links", "--set", "a=b"], "takes no settings")):
        check(f"{args}", said in run(data, *args, status=2)[1])


def crowded() -> list[tuple[str, bytes, float]]:
    """Files that ask for much work, and the seconds they may take. The longest target is shared by all."""
    line = " ".join(["word"] * 18)
    lines = [line] * 55
    over = [f"<< /Subtype /Link /Rect [0 0 612 792] {uri(f'https://example.com/{i}')} >>" for i in range(30_000)]
    shifted = [f"<< /Subtype /Link /Rect [{i % 50} {i % 90} {500 + i % 100} {700 + i % 80}] /A 6 0 R >>" for i in range(60_000)]
    out = []
    for name, notes, more in (("one place", over, []), ("nearly one place", shifted, [b"<< /S /URI /URI (https://example.com/%s) >>" % (b"a" * 8000)])):
        p = Page().write(*lines)
        p.notes = notes
        out.append((name, pdf([p], more=more), 20.0))
    p = Page().write("x")
    p.notes = ["<< /Subtype /Link /Rect [0 0 9 9] /A 6 0 R >>"] * 20_000
    out.append(("long chains", pdf([p], more=[b"<< /S /URI /URI (a) /Next [%s] >>" % (b"<< /S /GoTo /D (x) /Next 6 0 R >> " * 200)]), 20.0))
    p = Page().write("x").link("x", "/Dest (a)")
    out.append(("names in a loop", pdf([p], "/Names << /Dests 6 0 R >>", [b"<< /Names [(a) (a)] /Kids [6 0 R 6 0 R 7 0 R] >>", b"<< /Kids [6 0 R 7 0 R] >>"]), 5.0))
    p = Page().write("x")
    p.notes = [f"<< /Subtype /Link /Rect [0 0 600 700] /QuadPoints [{'0 0 600 0 0 700 600 700 ' * 50_000}] {uri('https://example.com/')} >>"]
    out.append(("many areas", pdf([p]), 20.0))
    return out


def test_crowd(name: str, data: bytes, seconds: float) -> None:
    path = WORK / f"{name.replace(' ', '-')}.pdf"
    path.write_bytes(data)
    bare = None
    for args in (["markdown", "--links", "none"], ["markdown"], ["read"], ["links", "--json"]):
        start = time.monotonic()
        p = subprocess.run([BIN, *args, "--max-memory", "1G", str(path)], capture_output=True, timeout=60)
        took = time.monotonic() - start
        check(f"{name} {args}", p.returncode in (0, 6) and took < seconds, (p.returncode, took, p.stderr[-300:]))
        if args[0] == "links":
            json.loads(p.stdout)
            check(f"{name}: what is missing is said", p.returncode == 0 or b"limit" in p.stderr, p.stderr)
            check(f"{name}: bounded output", len(p.stdout) < 700_000_000, len(p.stdout))
        elif args[-1] == "none":
            bare = p.returncode
        else:
            check(f"{name}: the page itself is not damaged by its links", p.returncode == bare, p.stderr)
        if "-v" in sys.argv:
            print(f"{name:18} {' '.join(args):24} {took:6.2f} s {len(p.stdout):>11,} bytes, status {p.returncode} {p.stderr[-90:]!r}")


def test_crowds() -> None:
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for done in [pool.submit(test_crowd, *case) for case in crowded()]:
            done.result()


def samples() -> list[bytes]:
    """Whole files with links of every kind, for the fuzzer."""
    chain = Page().write("chain", "loop", *PROSE).link("chain", "/A 6 0 R").link("loop", "/A 7 0 R").link("report", uri("https://example.com/r"))
    return [
        pdf(kinds(), CATALOG, bookmarks(8)),
        pdf([chain], "/URI << /Base (https://example.com/dir/) >>", [b"<< /S /GoTo /D [4 0 R /FitR 1 2 3 4] /Next [7 0 R << /S /Launch /F (x) >>] >>", b"<< /S /URI /URI (page.html) /Next 6 0 R >>"]),
    ]


def main() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    for test in (test_kinds, test_actions, test_areas, test_markdown, test_addresses, test_hostile, test_read, test_crowds):
        test()
    print(f"links: {passed} checks passed")


if __name__ == "__main__":
    main()
