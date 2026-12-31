"""End-to-end tests of `pii` on files built here: where values are found, what a profile lets stand, and what is shown. Every name
and number is made up."""

import collections
import concurrent.futures
import json
import math
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cli_test import pdf, stream  # noqa: E402
from groups import main  # noqa: E402
from processes import BIN, MADE, ROOT, ran, spent  # noqa: E402

WORK = MADE / "pii"
failures: list[str] = []
checks = 0
LONG = ("limits_of_fields", "limits_said", "limits", "long_words", "long_words_2", "long_words_3")


def check(name: str, got, want) -> None:
    global checks
    checks += 1
    if got != want:
        failures.append(name)
        print(f"FAIL {name}: got {str(got)[:600]}\n      not {str(want)[:600]}")


def run(*args, status: int = 0, given: bytes = b""):
    r = ran(["pii", *map(str, args)], given)
    check(f"status of {args[1:]}", r.returncode, status)
    return r.stdout.decode(), r.stderr.decode()


def finds(path, *args, **kw):
    return json.loads(run(path, "--json", "--show", *args, **kw)[0])


def brief(found) -> list[str]:
    return [f"{f['type']}:{f['value']}" for f in found["findings"]]


def save(name: str, data: bytes) -> pathlib.Path:
    WORK.mkdir(parents=True, exist_ok=True)
    path = WORK / name
    path.write_bytes(data)
    return path


def lines(*rows, size: int = 10) -> bytes:
    """Content with a text at each (x, y)."""
    return b"BT /F1 %d Tf " % size + b" ".join(b"1 0 0 1 %d %d Tm (%s) Tj" % (x, y, t.encode("cp1252").replace(b"(", b"\\(").replace(b")", b"\\)")) for x, y, t in rows) + b" ET"


def pages(*contents: bytes, extra: bytes = b"", more: list[bytes] = [], page: bytes = b"") -> bytes:
    n = len(contents)
    first = 4 + len(more)
    objects = [b"<< /Type /Catalog /Pages 2 0 R %s >>" % extra, b"<< /Type /Pages /Kids [%s] /Count %d /MediaBox [0 0 612 792] >>" % (b" ".join(b"%d 0 R" % (first + 2 * i) for i in range(n)), n), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>", *more]
    for i, content in enumerate(contents):
        objects += [b"<< /Type /Page /Parent 2 0 R /Contents %d 0 R /Resources << /Font << /F1 3 0 R >> >> %s >>" % (first + 2 * i + 1, page), stream(content)]
    return pdf(objects, b"/Info 4 0 R " if more and b"/Author" in more[0] else b"")


def utf16(value: str) -> bytes:
    return b"<" + (b"\xfe\xff" + value.encode("utf-16-be")).hex().encode() + b">"


def letters_in(path, found: dict, key: str) -> str:
    """The characters of the page of which more than half lies in the boxes of a find."""
    r = ran(["chars", str(path), "--json"])
    out = ""
    for c in json.loads(r.stdout)["pages"][found["page"] - 1]["chars"]:
        for x0, top, x1, bottom in found[key]:
            wide, high = min(c["x1"], x1) - max(c["x0"], x0), min(c["bottom"], bottom) - max(c["top"], top)
            if wide > 0 and high > 0 and 2 * wide * high > (c["x1"] - c["x0"]) * (c["bottom"] - c["top"]):
                out += c["text"]
                break
    return out


def layouts() -> None:
    """Labels before, above and at the head of a column; numbers in boxes, over lines and over pages."""
    path = save("layouts.pdf", pages(lines(
        (30, 750, "Social Security No."), (200, 750, "219-09-9998"),
        (30, 720, "Date of birth"), (200, 720, "Account number"), (30, 706, "03/14/1931"), (200, 706, "0048 2913 77"),
        (30, 680, "Name"), (200, 680, "MRN"), (30, 664, "Marisol Vandermeer"), (200, 664, "7710042"), (30, 648, "Theodore Brinkley"), (200, 648, "7710043"),
        *((30 + 18 * i, 600, d) for i, d in enumerate("321549876")), (30, 616, "SSN"),
        (30, 560, "Phone: (217) 555-"), (30, 548, "0134"),
        (30, 520, "The part 7710-0044 is in stock.")), lines((30, 750, "Second page, 7710043 again"))))
    found = finds(path)
    check("layouts", brief(found), ["ssn:219-09-9998", "birth_date:03/14/1931", "account:0048 2913 77", "name:Marisol Vandermeer", "mrn:7710042", "name:Theodore Brinkley", "mrn:7710043", "ssn:321549876", "phone:(217) 555- 0134", "mrn:7710043"])
    for f in found["findings"]:
        check(f"boxes of {f['value']}", letters_in(path, f, "boxes").replace(" ", ""), f["value"].replace(" ", ""))
    check("why", [found["findings"][i]["why"] for i in (0, 1, 4, 9)], ['after "social security"', 'under "date of birth"', 'under "mrn"', "a value found elsewhere"])


def profiles() -> None:
    path = save("court.pdf", pages(lines((30, 750, "SSN 219-09-9998, born on March 14, 1962. Account No. 1234567890. Phone (217) 555-0134."), (30, 730, "Minor child: Tobias Vandermeer. Discharged on March 3, 2024."))))
    court = finds(path, "--profile", "court")
    check("court", [(f["type"], f.get("keeps")) for f in court["findings"]], [("ssn", "9998"), ("birth_date", "1962"), ("account", "7890"), ("minor", "T. V.")])
    check("court removes", [letters_in(path, f, "remove") for f in court["findings"]], ["219-09-", "March 14,", "123456", "Tobias Vandermeer"])
    health = finds(path, "--profile", "hipaa")
    check("hipaa", [(f["type"], f.get("keeps")) for f in health["findings"]], [("ssn", None), ("birth_date", None), ("account", None), ("phone", None), ("minor", None), ("date", "2024")])
    check("types", brief(finds(path, "--types", "Phone,dob")), ["birth_date:March 14, 1962", "phone:(217) 555-0134"])


def elsewhere() -> None:
    """Fields, notes, bookmarks, metadata, attachments, tags, links and scripts."""
    xmp = b"<x:xmpmeta xmlns:x='adobe:ns:meta/'><rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'><dc:creator>\n <rdf:Seq>\n  <rdf:li>Oswald Pemberton</rdf:li></rdf:Seq></dc:creator></rdf:RDF></x:xmpmeta>"
    more = [
        b"<< /Author (Janet Holloway) /Producer (Tool 10.20.30.44) >>",
        b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (f1_12) /TU (Your social security number) /V (219099998) /DA (/F1 10 Tf) /Rect [30 600 200 620] >>",
        b"<< /Type /Annot /Subtype /Text /T (Janet Holloway) /Contents (Call M. Vandermeer) /Rect [400 600 420 620] >>",
        b"<< /First 8 0 R /Last 8 0 R /Count 1 >>",
        b"<< /Title %s /Parent 7 0 R >>" % utf16("Chart of Vandermeer, Marisol"),
        stream(xmp, b"/Type /Metadata /Subtype /XML "),
        b"<< /Type /Filespec /F (list.csv) /EF << /F 11 0 R >> >>",
        stream(b"name,ssn\nx,321-54-9876\n", b"/Type /EmbeddedFile "),
        b"<< /Type /Filespec /F (photo.bin) /EF << /F 13 0 R >> >>",
        stream(b"\0\1\2\3" * 9, b"/Type /EmbeddedFile "),
    ]
    extra = b"/Outlines 7 0 R /Metadata 9 0 R /AcroForm << /Fields [5 0 R] >> /Names << /EmbeddedFiles << /Names [(a) 10 0 R (b) 12 0 R] >> /JavaScript << /Names [(s) << /S /JavaScript /JS (mail 'jane@example.com') >>] >> >> /StructTreeRoot << /K [<< /S /Figure /Alt (Photo of Marisol Vandermeer) >>] >>"
    content = lines((30, 750, "Patient name: Marisol Vandermeer")) + b" /Span << /ActualText (VANDERMEER) >> BDC EMC"
    path = save("elsewhere.pdf", pages(content, extra=extra, more=more, page=b"/Annots [5 0 R 6 0 R << /Type /Annot /Subtype /Link /Rect [0 0 9 9] /A << /S /URI /URI (https://example.com/u/1) >> >>]"))
    found = finds(path)
    check("elsewhere", [(f["in"], f["page"], f["type"], f["value"], f["object"], f["path"], f["remove"]) for f in found["findings"] if f["in"] != "page"], [
        ("tags", 1, "name", "VANDERMEER", 14, "/Contents/ActualText/0", [[0, 10]]),
        ("field", 1, "ssn", "219099998", 5, "/V", [[0, 9]]),
        ("note", 1, "name", "Janet Holloway", 6, "/T", [[0, 14]]),
        ("note", 1, "name", "M. Vandermeer", 6, "/Contents", [[5, 18]]),
        ("link", 1, "url", "https://example.com/u/1", 14, "/Annots/2/A/URI", [[0, 23]]),
        ("metadata", None, "name", "Janet Holloway", 4, "/Author", [[0, 14]]),
        ("metadata", None, "name", "Oswald Pemberton", 9, "", [[xmp.index(b"Oswald"), xmp.index(b"Oswald") + 16]]),
        ("tags", None, "name", "Marisol Vandermeer", 1, "/StructTreeRoot/K/0/Alt", [[9, 27]]),
        ("bookmark", None, "name", "Vandermeer, Marisol", 8, "/Title", [[9, 28]]),
        ("attachment", None, "ssn", "321-54-9876", 11, "", [[11, 22]]),
        ("script", None, "email", "jane@example.com", 1, "/Names/JavaScript/Names/1/JS", [[6, 22]]),
    ])
    check("attachments nobody can read", [(u["in"], u["why"], u["object"]) for u in found["unread"]], [("attachment", "attachment", 13)])
    check("one page alone", {f["in"] for f in finds(path, "--pages", "1")["findings"]} >= {"page", "field", "note"}, True)


def names() -> None:
    """The same name in other forms, and what the user names."""
    path = save("names.pdf", pages(lines(
        (30, 750, "Patient Name: Marisol Q. Vandermeer"), (30, 730, "Ms. Vandermeer came with M. Vandermeer and VANDERMEER, MARISOL."), (30, 700, "It was Vander-"), (30, 688, "meer who said so. Marisol left."),
        (30, 660, "Vandermeer Street is a street."), (30, 640, "The Halloran file, ref. HX 77 - 12, is closed.")), lines((30, 700, "vandermeer in small letters"))))
    check("names", brief(finds(path)), ["name:Marisol Q. Vandermeer", "name:Vandermeer", "name:M. Vandermeer", "name:VANDERMEER, MARISOL", "name:Vander- meer", "name:Marisol"])
    low = [f["value"] for f in finds(path, "--sure", "low")["findings"] if f["sure"] == "low"]
    check("less sure names", low, ["Vandermeer", "Halloran"])
    same = finds(path)["findings"]
    check("same as the first", [f.get("same_as") for f in same], [None, None, 1, 1, 1, None])
    check("given", [b for b in brief(finds(path, "--text", "Halloran", "--text", "hx7712")) if b.startswith("text")], ["text:Halloran", "text:HX 77 - 12"])
    out, err = run(path, "--text-file", "-", "--json", given="Halloran\r\n\r\nNobody Here\r\n".encode("utf-16"))
    check("given in a file", [f["type"] for f in json.loads(out)["findings"] if f["type"] == "text"], ["text"])
    check("nothing given is repeated", "Halloran" in out + err, False)


def tables() -> None:
    """Heads as reports, claim forms and rolls have them."""
    people = [("Vandermeer, Marisol", "03/14/1931", "D1234567"), ("Van Houten, Pieter J", "11/02/1948", "K7654321"), ("Okonkwo, Ayodele", "07/29/1966", "P2468135")]
    def table(heads, rows, top=700, step=14):
        xs = (40, 200, 330)
        return [(x, top + up, t) for up, line in heads for x, t in zip(xs, line) if t] + [(x, top - step * (i + 1), t) for i, r in enumerate(rows) for x, t in zip(xs, r) if t]
    want = [f"{k}:{v}" for r in people for k, v in zip(("name", "birth_date", "driver_license"), r)]
    def page(*parts):
        return brief(finds(save("table.pdf", pages(*(lines(*p) for p in parts)))))
    check("heads in one line", page(table([(0, ("Name", "DOB", "Driver's License #/State"))], people)), want)
    check("heads in two lines", page(table([(11, ("", "Date of", "Driver")), (0, ("Name", "Birth", "License No."))], people)), want)
    check("a line of dashes", page([*table([(14, ("Name", "Birth date", "DL No."))], people), *((x, 700, "-" * 16) for x in (40, 200, 330))]), want)
    check("who gave it before it", page(table([(0, ("Name", "Sex/DOB", "DL State/No."))], [(a, "F " + b, "Ohio " + c) for a, b, c in people])), want)
    # a column goes on over the page, past what stands at its foot
    many = [(f"Roe, Jane {chr(65 + i)}", f"03/{i + 1:02}/1931", f"D12345{i:02}") for i in range(26)]
    more = [(a, b.replace("/1931", "/1932"), c.replace("D", "F")) for a, b, c in many[:9]]
    foot = [(40, 200, "Codes: A active, C closed, M moved to another county of the state"), (40, 186, "See the notes for the meaning of each column of this list")]
    two = page([*table([(0, ("Name", "DOB", "DL No."))], many), *foot], [(40, 750, "County Register"), (400, 750, "Page 2 of 2"), *table([], more)])
    check("a table over two pages", [sum(v.startswith(k) for v in two) for k in ("name:", "birth_date:", "driver_license:")], [35, 35, 35])
    # a value broken anywhere in a narrow cell is given whole
    check("narrow cells", page([(40, 700, "Name"), (110, 700, "Member ID"), (200, 700, "E-mail"), (40, 686, "Marisol"), (40, 675, "Vandermeer"), (110, 686, "XYZ1234567"), (110, 675, "89"), (200, 686, "mvandermeer"), (200, 675, "@example.com")]),
          ["name:Marisol Vandermeer", "health_plan:XYZ1234567 89", "email:mvandermeer @example.com"])
    check("months, days and years in their boxes", page([(40, 700, "Patient's birth date"), (40, 688, "MM"), (70, 688, "DD"), (100, 688, "YY"), (40, 676, "03"), (70, 676, "14"), (100, 676, "1931")]), ["birth_date:03 14 1931"])
    # heads for groups of columns, captions under their values, what stands before a birth date
    check("a head over a group", page([(200, 712, "PASSPORT"), *table([(0, ("Name", "Country", "Number"))], [(a, "MEX", "G1234567" + str(i)) for i, (a, b, c) in enumerate(people)])]), [v for i, r in enumerate(people) for v in (f"name:{r[0]}", f"passport:G1234567{i}")])
    check("born", page([(40, 700, "1. ROE, Jane - b. 02/20/1992, Canada. Passport: GA123456; visa 70054429")]), ["name:ROE, Jane", "birth_date:02/20/1992", "passport:GA123456", "visa:70054429"])
    check("no names", page([(40, 700, "font-family: Arial"), (40, 680, "Middle: Large")]), [])
    check("a long number in the box of the year", page([(40, 700, "Birth date"), (40, 688, "03"), (70, 688, "14"), (100, 688, "1" * 40)]), [])
    # columns with little more than a blank between them; surnames that are heads as well; words before a head
    path = save("close.pdf", pages(lines(*((x, y, t) for y, r in zip((700, 678, 656, 634, 612), (("Subject", "Patient name", "Birth date"), ("101-001", "B. Ashdown", "14MAR1961"), ("101-002", "T. Kilbride", "02NOV1975"), ("101-003", "R. Novotny", "30JUL1948"), ("101-004", "E. Yarborough", "09JAN1990"))) for x, t in zip((40, 83, 157), r))).replace(b"/F1 10 Tf", b"/F1 8.6 Tf")).replace(b"/BaseFont /Helvetica", b"/BaseFont /Courier"))
    check("close columns", brief(finds(path)), [v for n, d in (("B. Ashdown", "14MAR1961"), ("T. Kilbride", "02NOV1975"), ("R. Novotny", "30JUL1948"), ("E. Yarborough", "09JAN1990")) for v in (f"name:{n}", f"birth_date:{d}")])
    check("surnames that are heads", page([(40, 700, "Address: 77 Hill Race Way"), (40, 680, "Address: 4 Judge Page Lane, Akron, OH 44302"), (40, 660, "Patient name: Marisol Race"), (40, 640, "Patient name: Theodore Guest  Sex: M")]), ["address:77 Hill Race Way", "address:4 Judge Page Lane, Akron, OH 44302", "name:Marisol Race", "name:Theodore Guest"])
    check("words before a head", page([(40, 700, "Debit account no."), (200, 700, "295507714112"), (40, 680, "R03 No Account"), (200, 680, "017918010092430"), (40, 660, "Spouse phone"), (200, 660, "217 555 0134")]), ["account:295507714112", "phone:217 555 0134"])
    # a number ends with its line, whatever short thing stands under it, so that its other places are the same number
    for label, kind, value in (("MRN", "mrn", "MR5113020"), ("Account no.", "account", "295507714112"), ("License No.", "license", "MD0045512"), ("Member ID", "health_plan", "XYZ123456789")):
        for under in ("A", "Ward", "Room 4", "Female", "4"):
            check(f"{label} over {under}", page([(72, 700, f"{label}: {value}"), (72, 686, under), (72, 640, f"The file {value} was closed.")]), [f"{kind}:{value}"] * 2)
    # rows of a short table that stand closer to each other than to their head
    check("a short dense table", page([(40, 700, "Last Name"), (110, 700, "First Name"), (230, 700, "City"), *(r for i, (a, b) in enumerate((("Roethlow", "Ava"), ("Brinkley", "Liam"), ("Haverford", "Noah"))) for r in ((40, 684 - 12 * i, a), (110, 684 - 12 * i, b), (230, 684 - 12 * i, "Akron")))]),
          ["name:Roethlow", "name:Ava", "name:Brinkley", "name:Liam", "name:Haverford", "name:Noah"])
    check("a head over its first name", page([(40, 740, "Pediatric clinic schedule"), (40, 700, "Participant"), (220, 700, "Room"), *(r for i, n in enumerate(("Vandermeer, Marisol", "Okonkwo, Theodore", "Brinkley, Ayodele", "Haverford, Greta")) for r in ((40, 684 - 14 * i, n), (220, 684 - 14 * i, "open")))]),
          ["name:Vandermeer, Marisol", "name:Okonkwo, Theodore", "name:Brinkley, Ayodele", "name:Haverford, Greta"])
    # who is a minor
    check("pupils", page([(40, 700, "Name"), (200, 700, "Age"), (300, 700, "Guardian"), (40, 686, "Roe, Tobias"), (200, 686, "9"), (300, 686, "Jane Roe")]), ["minor:Roe, Tobias", "name:Jane Roe"])
    check("a birth date of a child", page([(40, 720, "Visit of 05/02/2026"), (40, 700, "Name"), (200, 700, "DOB"), (40, 686, "Roe, Tobias"), (200, 686, "03/14/2017")]), ["date:05/02/2026", "minor:Roe, Tobias", "birth_date:03/14/2017"])
    # a column of birth dates under a head that nobody knows, and one of days of this year
    people = ("Vandermeer, Marisol", "Okonkwo, Theodore", "Brinkley, Ayodele", "Haverford, Greta", "Saltzman, Bram")
    def listed(days):
        return brief(finds(save("column.pdf", pages(lines((40, 700, "Name"), (200, 700, "Qorl"), *(r for i, (n, d) in enumerate(zip(people, days)) for r in ((40, 684 - 14 * i, n), (200, 684 - 14 * i, d))))))))
    born = ("03/14/1962", "11/02/1975", "07/30/1948", "01/09/1990", "06/21/1983")
    check("birth dates without a known head", listed(born), [v for n, d in zip(people, born) for v in (f"name:{n}", f"birth_date:{d}")])
    check("days of this year", listed(("03/14/2026", "03/15/2026", "04/02/2026", "04/09/2026", "04/21/2026")), [f"name:{n}" for n in people])
    # what is nobody's
    check("sizes, sums and places", page([(40, 700, "Lowest"), (120, 700, "Middle"), (200, 700, "Highest"), (40, 686, "Fourth"), (120, 686, "Second"), (200, 686, "Third"), (40, 650, "Patient ID"), (120, 650, "Fee"), (40, 636, "158.00"), (120, 636, "88.40"),
          (40, 600, "Glucose 95.8 mg/dL 70-99"), (40, 580, "Figure 6P-13. Temporary Road"), (40, 560, "Hurricane Idalia hit Puerto Rico and Sebastian Inlet, FL")]), [])


def looks() -> None:
    """The pages on which a person has to look, and those on which nobody has to."""
    def look(*rows, **kw):
        found = finds(save("look.pdf", pages(lines(*rows))), **kw)
        found = found["look"] + found["look_few"]
        return [{k: v for k, v in one.items() if k != "boxes" and v} for one in found]
    person = [(40, 740, "Patient name: Marisol Vandermeer"), (40, 720, "Date of birth: 03/14/1962"), (40, 700, "SSN: 412-68-3075")]
    table = [(40, 660, "Qorl"), (200, 660, "Status")] + [(x, 646 - 14 * i, t) for i, v in enumerate(("88213047", "88213552", "88219901")) for x, t in ((40, v), (200, "open"))]
    check("a column without a known head", look(*person, *table), [{"page": 1, "numbers": 3, "words": 1}])
    check("a number that its label explains", look(*person, (40, 660, "Catalog no.: 88213047"), (40, 640, "Form 1040-ES (Rev. 2026), 42 CFR 482.13, page 3 of 9"), (40, 620, "$88213 and 1,204.50 and 35 % at 12:45 in 1998-2003, 300mm")), [])
    check("a number of a paper that can lead to somebody", look(*person, (40, 660, "Invoice no.: 88213047")), [{"page": 1, "numbers": 1}])
    check("words that nobody knows", look(*person, (40, 660, "The payment of Quillfeather was received by the department")), [{"page": 1, "words": 1}])
    check("words of the language, of forms and of a firm", look(*person, (40, 660, "The Department Received Your Payment. APPLICATION FOR BENEFITS"), (40, 640, "Quillfeather Mutual Insurance Company")), [])
    check("a name of two words of the language", look(*person, (40, 660, "It was Mark Price then.")), [{"page": 1, "words": 1}])
    more = [lines(*person, *[(40, 660 - 14 * i, f"Tray {6601482 + 7 * i + 100 * n} and {6701482 + 7 * i + 100 * n}") for i in range(n)]) for n in (2, 5, 3, 1)]
    found = finds(save("order.pdf", pages(*more)))
    check("the page with most to look at comes first, one with little is apart", ([one["page"] for one in found["look"]], [one["page"] for one in found["look_few"]]), ([2, 3, 1], [4]))
    check("nothing left", look(*person), [])
    check("no paper about persons", look(*table), [])
    check("the line of plain output", "page 1\tlook\t\t\t3 numbers and 1 word that may be personal data and are in no find" in run(save("look.pdf", pages(lines(*person, *table))))[0], True)


def columns() -> None:
    """Columns whose head no rule knows: what stands in them beside people says what it is."""
    people = ["Vandermeer, Marisol", "Okonkwo, Theodore", "Brinkley, Ayodele", "Haverford, Greta"]

    def table(head: str, values: list[str], other: str = "Name", beside: list[str] = people, third: str = "Born", days: list[str] = ["03/14/1962", "11/02/1975", "07/30/1988", "01/19/1951"]):
        rows = [(40, 740, "Register of applicants"), (40, 700, other), (220, 700, head), (400, 700, third)]
        for i, value in enumerate(values):
            rows += [(40, 684 - 14 * i, beside[i]), (220, 684 - 14 * i, value), (400, 684 - 14 * i, days[i])]
        found = finds(save("columns.pdf", pages(lines(*rows))))
        return [f["value"] for f in found["findings"] if f["type"] == "id"], [[{"head": c["head"], "values": c["values"]} for c in found["columns"]]] if found["columns"] else [], found

    codes = ["K4417093", "R8820561", "B3095718", "T6641207"]
    for head in ("Oper. Cred.", "Fnord", "Zzyx"):
        got = table(head, codes)
        check(f"codes under {head}", got[:2], (codes, [[{"head": head, "values": 4}]]))
    check("codes of several forms", table("Zzyx", ["K4417093", "TX 88205617", "309-57-1812B", "T664-1207-331"])[0], ["K4417093", "88205617", "309-57-1812B", "T664-1207-331"])
    check("figures under a head for a number", table("Holder no", ["441709382", "882056174", "309571824", "664120733"])[0], ["441709382", "882056174", "309571824", "664120733"])
    for head, values in (("Order", codes), ("Invoice no.", codes), ("Lot", codes), ("Case", ["26-18192", "26-19204", "26-15463", "26-17083"]), ("Paid", ["1,204.50", "88.20", "3,095.71", "664.12"]), ("Seq", ["1000201", "1000202", "1000203", "1000204"])):
        check(f"nothing of persons under {head}", table(head, values)[0], [])
    check("codes that say what they are", table("Zzyx", ["ICN 6845103416196", "ICN 3375331143627", "ICN 2883098907736", "ICN 8388070013722"])[0], [])
    # days under heads for days, in ways that nothing else tells
    for day in ("20260314", "031426", "03/2026", "March 14", "14MAR26", "14 de marzo de 2026"):
        rows = [(40, 740, "Patient: Marisol Vandermeer"), (300, 740, "DOB: 03/14/1962"), (40, 700, "Seen by"), (220, 700, "Termination Date"), (40, 686, "Greta Haverford"), (220, 686, day)]
        got = finds(save("days.pdf", pages(lines(*rows))), "--profile", "hipaa")["findings"]
        check(f"{day} under a head for a day", [f["value"] for f in got if f["type"] == "date"], [day])
    # a number that breaks off at the end of the page
    check("a day and a dash at the very end", brief(finds(save("end.pdf", pages(lines((40, 700, "SSN: 412-68-3075"), (40, 680, "20260314-")))))), ["ssn:412-68-3075", "date:20260314"])
    # the rest of a column of passports and of names
    rows = [(x, 700 - 14 * i, v) for i, row in enumerate([("Name", "Passport No."), ("Vandermeer, Marisol", "549803224"), ("Okonkwo, Theodore", "A87683257"), ("Grant, Will", "CFT2W0132"), ("Haverford, Greta", "T9000412"), ("Halloran, Bram", "G7385982")]) for x, v in zip((40, 220), row)]
    got = brief(finds(save("fill.pdf", pages(lines(*rows)))))
    check("a whole column of names and passports", sorted(got), sorted(f"{k}:{v}" for _, y, v in rows if y < 700 for k in ("passport" if any(c.isdigit() for c in v) else "name",)))
    # numbers of employees tell less
    staff = [(x, 700 - 14 * i, v) for i, row in enumerate([("Employee", "Empl ID"), ("Vandermeer, Marisol", "K241963"), ("Okonkwo, Theodore", "K631957"), ("Brinkley, Ayodele", "K304137"), ("Haverford, Greta", "K804374")]) for x, v in zip((40, 220), row)]
    check("numbers of employees", ([f for f in brief(finds(save("staff.pdf", pages(lines(*staff))))) if f.startswith("id")], sum(f["type"] == "id" and f["sure"] == "low" for f in finds(save("staff.pdf", pages(lines(*staff))), "--sure", "low")["findings"])), ([], 4))
    # heads that nobody knows and names that no list has: what the table looks like has to do
    strange = ["Tserendorj, Bolormaa", "Zhvania, Tamazi", "Qendrimi, Arbnesha", "Nguemaba, Ekanga", "Ouedraogo, Wendkuuni", "Wijesekara, Sanduni"]
    born = ["03/14/1962", "11/02/1975", "07/30/1988", "01/19/1951", "08/23/1969", "12/05/1993"]
    keys = ["K4417093", "R8820561", "B3095718", "T6641207", "M1188302", "H5609218"]
    for split in (False, True):
        for more in ((), ("--profile", "hipaa")):
            columns_ = ([n.split(", ")[0].upper() for n in strange], [n.split(", ")[1].upper() for n in strange]) if split else (strange,)
            shown = [*columns_, born, keys]
            rows = [(40 + 130 * j, 700, h) for j, h in enumerate(("Zzyx", "Qorl", "Blat", "Vim")[: len(shown)])] + [(40 + 130 * j, 686 - 14 * i, column[i]) for j, column in enumerate(shown) for i in range(6)]
            got = brief(finds(save("strange.pdf", pages(lines(*rows))), *more))
            want_ = [f"name:{v}" for c in columns_ for v in c] + [f"birth_date:{v}" for v in born] + [f"id:{v}" for v in keys]
            check(f"a table that nothing known supports, {'two columns' if split else 'one column'} {more[1:]}", sorted(got), sorted(want_))
    rows = [(40, 700, "Zzyx"), (200, 700, "Qorl")] + [(x, 686 - 14 * i, v) for i in range(6) for x, v in ((40, strange[i]), (200, keys[i]))]
    found = finds(save("strange.pdf", pages(lines(*rows))))
    check("the same without birth dates is a guess, and said", (brief(found), len(found["look"] + found["look_few"])), ([], 1))
    # an Italian register
    rows = [(x, y, v) for y, row in ((700, ("Cognome", "Nome", "Data Nascita", "Numero Documento")), (686, ("FABBRI", "EDOARDO", "26/06/1966", "CA21296PG"))) for x, v in zip((40, 160, 280, 400), row)]
    check("heads in Italian", brief(finds(save("register.pdf", pages(lines(*rows)))))[:3], ["name:FABBRI", "name:EDOARDO", "birth_date:26/06/1966"])
    check("codes beside nobody", table("Zzyx", codes, "Item", ["steel bolt", "copper pipe", "brass ring", "oak plank"], "Weight", ["12 kg", "40 kg", "7 kg", "31 kg"])[0], [])
    children = ["Marisol", "Theodore", "Kwabena", "Greta"]
    young = ["03/14/2015", "11/02/2017", "07/30/2014", "01/19/2019"]
    for head in ("Child 1", "Kids", "First"):
        found = table(head, children, "Last name", ["Vandermeer", "Okonkwo", "Brinkley", "Haverford"], "DOB", young)[2]["findings"]
        check(f"first names of children under {head}", sorted(f["value"] for f in found if f["type"] == "minor" and f["value"] in children), sorted(children))
    # an export: heads without blanks, days of eight figures, and a table without any head
    got = table("DRVLICNBR", codes, "LNAME", ["Vandermeer", "Okonkwo", "Brinkley", "Haverford"], "BIRTHDT", ["03141962", "11021975", "07301988", "01191951"])[2]
    check("heads without blanks", [v for v in brief(got) if v[:4] in ("driv", "birt")], [f"{k}:{v}" for pair in zip(codes, ("03141962", "11021975", "07301988", "01191951")) for k, v in zip(("driver_license", "birth_date"), pair)])
    check("packed days under no known head", [v for v in brief(table("Zzyx", ["03141962", "11021975", "07301988", "01191951"], third="Qorl", days=["open"] * 4)[2]) if v.startswith(("birth", "id"))], ["birth_date:03141962", "birth_date:11021975", "birth_date:07301988", "birth_date:01191951"])
    bare = [("Imogen", "Thornhill", "ithornhill@mail.example", "+12085550142", "UH796896U"), ("Khalil", "Bishop", "kbishop@mail.example", "+12085550117", "BY503923N"), ("Greta", "Underhill", "gunderhill@mail.example", "+17025550188", "X0581055"), ("Theodore", "Halloran", "thalloran@mail.example", "+17025550163", "K3871877")]
    found = brief(finds(save("bare.pdf", pages(lines(*[(x, 700 - 14 * i, v) for i, row in enumerate(bare) for x, v in zip((40, 120, 200, 340, 450), row)])))))
    check("a table without heads", sorted(found), sorted(f"{k}:{v}" for row in bare for k, v in zip(("name", "name", "email", "phone", "id"), row)))
    # narrow cells break their values, and the rows stand as close as the lines
    broken = [r for i, (n, d, c) in enumerate(zip(("Vandermeer,|Marisol", "Okonkwo,|Theodore", "Brinkley,|Ayodele", "Haverford,|Greta", "Saltzman,|Bram"), ("03/14/|1962", "11/02/|1975", "07/30/|1988", "01/19/|1951", "08/23/|1969"), ("XQW8821|90456", "XQW3107|74285", "XQW6450|12983", "XQW9074|31162", "XQW1188|30274"))) for x, v in ((40, n), (130, d), (220, c)) for r in ((x, 680 - 20 * i, v.split("|")[0]), (x, 670 - 20 * i, v.split("|")[1]))]
    got = brief(finds(save("broken.pdf", pages(lines((40, 700, "Zzyx"), (130, 700, "Qorl"), (220, 700, "Blat"), *broken, size=8)))))
    check("values broken in narrow cells", sorted(v.replace(" ", "") for v in got), sorted(["name:Vandermeer,Marisol", "name:Okonkwo,Theodore", "name:Brinkley,Ayodele", "name:Haverford,Greta", "name:Saltzman,Bram", "birth_date:03/14/1962", "birth_date:11/02/1975", "birth_date:07/30/1988", "birth_date:01/19/1951", "birth_date:08/23/1969", "id:XQW882190456", "id:XQW310774285", "id:XQW645012983", "id:XQW907431162", "id:XQW118830274"]))
    # exports as text: signs between the fields, the segments of insurers and of hospitals, JSON
    people2 = [("VANDERMEER", "MARISOL", "19620314", "XQW882190456"), ("OKONKWO", "THEODORE", "19751102", "XQW310774285"), ("BRINKLEY", "AYODELE", "19880730", "XQW645012983")]
    want = sorted(f"{k}:{v}" for row in people2 for k, v in zip(("name", "name", "birth_date", "health_plan"), row))
    down = lambda rows: brief(finds(save("signs.pdf", pages(lines(*[(40, 740 - 11 * i, v) for i, v in enumerate(rows)])))))
    for sign in ",|;":
        # "VANDERMEER,MARISOL" is one name as well as two
        got = ",".join(down([sign.join(row) for row in [("LNAME", "FNAME", "DOB", "MBRID"), *people2]])).replace("name:", "").split(",")
        check(f"fields with {sign} between them", sorted(got), sorted(v.replace("name:", "") for v in want))
    check("segments of X12", sorted(down([t for l, f, d, k in people2 for t in (f"NM1*IL*1*{l}*{f}****MI*{k}~", f"DMG*D8*{d}*F~")])), want)
    check("segments of X12 in columns", sorted(down([t for l, f, d, k in people2 for t in (f"NM1^IL^1^{l}^{f}^^^^MI^{k}~", f"DMG^D8^{d}^F~")])), want)
    cells2 = [(40 + 200 * j, 740 - 11 * i, v) for i, row in enumerate([row for l, f, d, k in people2 for row in (("NM103", "Name Last", l), ("NM104", "Name First", f), ("DMG02", "Date Time Period", d), ("NM109", "Identification Code", k))]) for j, v in enumerate(row)]
    check("a table of the elements of X12", sorted(brief(finds(save("elements.pdf", pages(lines(*cells2)))))), want)
    check("the list of an airline in EDIFACT", sorted(down([t for l, f, d, k in people2 for t in (f"NAD+FL+++{l}:{f}'", f"DTM+329:{d[2:]}'", f"DOC+P:110:111+P7944{d[4:]}'")])), sorted(f"{k}:{v}" for l, f, d, _ in people2 for k, v in (("name", l), ("name", f), ("birth_date", d[2:]), ("passport", f"P7944{d[4:]}"))))
    check("segments of HL7", sorted(down([t for l, f, d, k in people2 for t in (f"PID|1||||{l}^{f}^Q||{d}|F", "IN1|1|PPO" + "|" * 34 + k)])), want)
    # records whose fields have places and touch, in a typewriter face
    people3 = [*people2, ("HAVERFORD", "GRETA", "19510119", "XQW907431162"), ("SALTZMAN", "BRAM", "19690823", "XQW118830274")]
    data = pages(lines(*[(40, 740 - 10 * i, f"{k}{l:<16}{f:<12}{d}IL") for i, (l, f, d, k) in enumerate(people3)], size=8)).replace(b"/BaseFont /Helvetica", b"/BaseFont /Courier  ")
    check("records of fixed places", sorted(brief(finds(save("record.pdf", data)))), sorted(f"{k}:{v}" for row in people3 for k, v in zip(("name", "name", "birth_date", "id"), row)))
    check("JSON", sorted(down([t for l, f, d, k in people2 for t in ("{", f'  "lastName": "{l}",', f'  "firstName": "{f}",', f'  "birthDate": "{d}",', f'  "memberId": "{k}"', "},")])), want)
    found = brief(finds(save("docs.pdf", pages(lines((40, 720, "1.VANDERMEER/BRAM MR"), (40, 710, "2.VANDERMEER/GRETA MISS(CHD/16MAR19)"), (40, 700, "23 SSR DOCS DL HK1/P/PHL/P7944144R/PHL/13APR87/M/11APR30/VANDERMEER/BRAM/P1"), (40, 684, "24 SSR DOCO DL HK1//V/49574265/MANILA/10MAY22/USA/P1"))))))
    check("travel papers as airlines print them", found, ["name:VANDERMEER/BRAM", "minor:VANDERMEER/GRETA", "birth_date:16MAR19", "passport:P7944144R", "birth_date:13APR87", "name:VANDERMEER/BRAM", "visa:49574265"])
    found = finds(save("second.pdf", pages(lines((40, 700, "Patient"), (220, 700, "Subscriber ID / Grp"), (40, 684, "Vandermeer, Marisol"), (220, 684, "8274-27640-7 / 0069331")))))["findings"]
    check("the group beside the member", [f["value"] for f in found if f["type"] == "health_plan"], ["8274-27640-7", "0069331"])


def halves() -> None:
    """Names and addresses of which only one half had a label."""
    def page(*rows):
        return brief(finds(save("half.pdf", pages(lines(*rows)))))
    check("given names under surnames", page((40, 700, "Apellidos / Surnames: ZEPEDA"), (40, 686, "Nombre / Given: EFRAIN"), (40, 660, "DOB: 03/14/1962")), ["name:ZEPEDA", "name:EFRAIN", "birth_date:03/14/1962"])
    check("a surname left of a first name", page((40, 700, "DEFENDANT"), (160, 700, "FIRST NAME"), (280, 700, "MIDDLE NAME"), (40, 686, "LE"), (160, 686, "PATRICK"), (280, 686, "DESMOND")), ["name:LE", "name:PATRICK", "name:DESMOND"])
    check("a head is no surname", page((40, 700, "QORL"), (160, 700, "FIRST NAME"), (40, 686, "88213"), (160, 686, "PATRICK")), ["name:PATRICK"])
    check("a street of an unknown kind", page((40, 700, "Lives 3272 Copperfield Trace,"), (40, 686, "Kenosha, WI 53159")), ["address:3272 Copperfield Trace, Kenosha, WI 53159"])
    check("a firm before its city", page((40, 700, "Invoice 12345 Acme Partners, Topeka, KS 66679"),), ["address:Topeka, KS 66679"])
    row = lambda y, *cells: [(x, y, t) for x, t in zip((40, 230), cells)]
    column = [r for i, n in enumerate(("Garcia Marquez, Maria Fernanda", "van der Berg Pieter", "Di Marco, Peggy A", "RAMON DE LA CRUZ", "Oppenheimer-Vandermeer, Theodore James", "Nikolai El-Amin MD")) for r in row(684 - 14 * i, n, "03/14/1962")]
    check("whole names in a column", [v for v in page(*row(700, "Name", "DOB"), *column) if v.startswith("name")], ["name:Garcia Marquez, Maria Fernanda", "name:van der Berg Pieter", "name:Di Marco, Peggy A", "name:RAMON DE LA CRUZ", "name:Oppenheimer-Vandermeer, Theodore James", "name:Nikolai El-Amin MD"])
    check("a surname with its particle later", page((40, 700, "Patient name: Pieter Van Houten"), (40, 680, "DOB: 03/14/1962"), (40, 640, "Today Mr. Van Houten and the nurse talked.")), ["name:Pieter Van Houten", "birth_date:03/14/1962", "name:Van Houten"])
    check("people in a list", page((40, 700, "Present: Theodore Halloran, Marisol Vandermeer, Mei Ng and Bram Saltzman"),), ["name:Theodore Halloran", "name:Marisol Vandermeer", "name:Mei Ng", "name:Bram Saltzman"])
    def beside(line):
        found = finds(save("loose.pdf", pages(lines((40, 700, "Patient name: Theodore Halloran"), (40, 680, "DOB: 03/14/1962"), (40, 640, line)))))["findings"]
        return [(f["value"], f.get("incomplete", False)) for f in found if f["type"] == "name"][1:]
    check("an unknown word beside a surname in a short line", beside("Seen: Halloran Qendrimi today"), [("Halloran Qendrimi", False)])
    check("the same in running text", beside("The clerk of the county wrote down that the nurse had told Halloran Qendrimi about all of the results of last week, and that nobody else was there."), [("Halloran", True)])
    check("a double surname", page((40, 700, "Patient name: NOURA HARBI"), (40, 680, "DOB: 03/14/1962"), (40, 640, "Seen with ABDULAZIZ AL-HARBI today")), ["name:NOURA HARBI", "birth_date:03/14/1962", "name:ABDULAZIZ AL-HARBI"])


def sentences() -> None:
    """Names in sentences: both words known to be names and nothing else, and what is a street, a firm or a place."""
    def page(*rows):
        return brief(finds(save("prose.pdf", pages(lines(*((40, 700 - 20 * i, t) for i, t in enumerate(rows)))))))
    check("known names", page("We met Theodore Vandermeer at noon, and later Jennifer Halloran, MD, came too."), ["name:Theodore Vandermeer", "name:Jennifer Halloran, MD"])
    check("a line of capitals", page("TRANSFER TO JENNIFER HALLORAN CONFIRMATION 88213"), ["name:JENNIFER HALLORAN"])
    check("streets, firms, places", page("The Jennifer Halloran Foundation and Halloran Pharmaceuticals moved to Theodore Halloran Boulevard.", "Virginia Beach and Santa Monica were in the way of the storm."), [])


def again() -> None:
    """What was found with a label stands elsewhere without one: a birth date in another spelling, an address, a telephone number."""
    path = save("again.pdf", pages(lines((30, 750, "Patient name: Marisol Vandermeer"), (30, 730, "Date of birth: 04/07/1981"), (30, 710, "Admitted: 05/02/2024"), (30, 690, "Phone: (217) 555-0134"), (30, 670, "Address: 4100 Orchard Park Road")),
                                      lines((30, 750, "M. Vandermeer 4-7-81 came"), (30, 730, "seen April 7, 1981 and 1981-04-07"), (30, 710, "Statement date: 04/07/1981"), (30, 690, "on 5/2/24 again"), (30, 670, "2175550134 rang"))))
    second = [(f["type"], f["value"], f["sure"], f.get("repeats", False)) for f in finds(path, "--sure", "low")["findings"] if f["page"] == 2]
    check("again", second, [("name", "M. Vandermeer", "medium", True), ("birth_date", "4-7-81", "medium", True), ("date", "April 7, 1981", "high", False), ("birth_date", "1981-04-07", "medium", True), ("date", "04/07/1981", "medium", False), ("date", "5/2/24", "medium", False), ("phone", "2175550134", "medium", True)])
    court = [(f["value"], f["sure"], f.get("repeats", False)) for f in finds(path, "--sure", "low", "--profile", "court")["findings"] if f["page"] == 2]
    check("again, for a court", court, [("4-7-81", "medium", True), ("April 7, 1981", "medium", True), ("1981-04-07", "medium", True), ("04/07/1981", "low", True)])
    check("the first ones are no repeats", any(f.get("repeats") for f in finds(path)["findings"] if f["page"] == 1), False)


def output() -> None:
    path = save("output.pdf", pages(lines((30, 750, "SSN: 219-09-9998"), (30, 730, "Patient name: Marisol Vandermeer")), lines((30, 750, "Nothing here"))))
    plain = "page 1\tssn\t***-**-9998\thigh\tafter \"ssn\"\npage 1\tname\tM*** V***\thigh\tafter \"patient name\"\n"
    check("plain", run(path)[0], "# place\ttype\tvalue\tsure\twhy\n" + plain)
    check("two files", run(path, path)[0].count(f"{path}\tpage 1\tssn"), 2)
    records = [json.loads(line) for line in run(path, "--jsonl")[0].splitlines()]
    check("jsonl", [(r["page"], len(r["result"]["findings"]), r["error"]) for r in records], [(1, 2, None), (2, 0, None), (None, 0, None)])
    hidden = run(path, "--json")[0]
    check("hidden in JSON", ("219-09" in hidden, "Marisol" in hidden, json.loads(hidden)["values"]), (False, False, "hidden"))
    unseen = save("unseen.pdf", pages(b"3 Tr " + lines((30, 750, "SSN: 219-09-9998")) + b" 0 Tr " + lines((30, 700, "seen"))))
    check("unseen", [f.get("unseen") for f in finds(unseen)["findings"]], [True])
    picture = b"q %s 0 0 %s 40 500 cm BI /W 2 /H 2 /BPC 8 /CS /G ID \x00\xff\xff\x00 EI Q "
    small = finds(save("picture.pdf", pages(lines((30, 750, "SSN: 219-09-9998")) + b" " + picture % (b"150", b"20") + picture % (b"9", b"9"))))
    check("a small picture is named", [(u["why"], [[round(v) for v in b] for b in u["boxes"]]) for u in small["unread"]], [("picture", [[40, 272, 190, 292]])])
    broken = save("broken.pdf", pages(lines((30, 750, "SSN: 219-09-9998"))).replace(b" Tj ET", b" Tj (cut ")[:-40])
    check("damage is said", "error" in finds(broken, status=6), True)
    for args in (["--types", "nonsense"], ["--profile", "gdpr"], ["--sure", "very"], ["--text", " "], ["--csv"], ["--text-file", "nowhere.txt"]):
        r = ran(["pii", str(path), *args])
        check(f"refused {args}", (r.returncode in (2, 3), r.stdout, r.stderr.startswith(b"pdfblood: error[")), (True, b"", True))
    r = ran(["text", str(path), "--types", "ssn"])
    check("only for pii", r.returncode, 2)


def guesses() -> None:
    """On a page about people nothing is left without a word, and the hipaa profile takes it."""
    rows = [(30, 700, "Patient Name: Marisol Vandermeer"), (30, 680, "DOB: 03/14/1962"), (30, 660, "MRN: 00482213"), (30, 640, "Phone: (217) 555-0134"),
            (30, 600, "Tray 6601482 and 219099998 with Halloran were seen on 02/03/2026"), (30, 560, "Total 1,204.50 at 12:45, 35 %")]
    path = save("guesses.pdf", pages(lines(*rows), lines((30, 700, "Tray 6601482 and 219099998, Halloran"))))
    sure = finds(path)
    check("sure ones alone", [f["value"] for f in sure["findings"] if f["page"] == 1], ["Marisol Vandermeer", "03/14/1962", "00482213", "(217) 555-0134", "02/03/2026"])
    low = [f for f in finds(path, "--sure", "low")["findings"] if f["sure"] == "low"]
    check("what no rule knows", [f"{f['type']}:{f['value']}" for f in low if f["page"] == 1], ["id:6601482", "ssn:219099998", "name:Halloran"])
    check("why", {f["why"] for f in low if f["page"] == 1}, {"no rule knows it, on a page about people"})
    check("not on a page about nobody", [f["value"] for f in low if f["page"] == 2 and "no rule" in f["why"]], [])
    look = {l["page"]: l for l in sure["look"] + sure["look_few"]}[1]
    check("counted", (look["numbers"], look["words"], len(look["boxes"])), (2, 1, 3))
    taken = [f["value"] for f in finds(path, "--profile", "hipaa")["findings"] if f["page"] == 1 and f["sure"] == "low"]
    check("hipaa takes them", taken, ["6601482", "219099998", "Halloran"])
    check("but not when asked for more", [f["value"] for f in finds(path, "--profile", "hipaa", "--sure", "medium")["findings"] if f["sure"] == "low"], [])
    check("nor does another profile", [f["value"] for f in finds(path, "--profile", "court")["findings"] if f["sure"] == "low"], [])
    out = WORK / "guesses-out.pdf"
    for profile, left, words in (("hipaa", False, "1 page has one to three places that may be personal data"), ("all", True, "2 pages have one to three places each that may be personal data and are in no find")):
        r = ran(["redact", str(path), "--profile", profile, "-o", str(out), "--force"])
        text = ran(["text", str(out), "--pages", "1"]).stdout.decode()
        check(f"redact, {profile}", (r.returncode, "219099998" in text, "Halloran" in text, "1,204.50" in text), (0, left, left, True))
        check(f"redact says so, {profile}", words in r.stderr.decode(), True)
    row = lambda y, *cells: [(x, y, t) for x, t in zip((30, 200, 320, 450), cells)]
    path = save("nine.pdf", pages(lines(*row(700, "Zyta Quarrel", "03/14/1962", "219099998"), *row(680, "Oswin Tarrant", "07/21/1971", "219099997"), *row(660, "Ilka Brandreth", "11/02/1980", "219099996"), (30, 720, "Name"), (200, 720, "Date of Birth"), (320, 720, "Ref"))))
    check("nine figures beside a name and a birth date", [f["type"] in ("ssn", "id") and f["sure"] != "low" for v in ("219099998", "219099997", "219099996") for f in finds(path)["findings"] if f["value"] == v], [True] * 3)


def dumps() -> None:
    """Listings of systems, and what else a line's end divides."""
    def page(name: str, *rows):
        return brief(finds(save(f"{name}.pdf", pages(lines(*((30, 740 - 14 * i, t) for i, t in enumerate(rows)))))))
    hl7 = ["MSH|^~\\&|REG|SMCH|SHINE|OK|20261103071658||ADT^A04|Q1|P|2.5.1", "PID|1||9016155^^^SMCH^MR||VANDERMEER^MARISOL||19620314|F|||4100 ORCHARD PARK RD^^SPRINGFIELD^IL^62704||(217)555-0134|||||V861239973|", "219-09-9998|C461737359^OK", "PV1|1|O|LAB||||1234567893^HALLORAN^PIERS"]
    got = page("hl7wrap", *hl7, *(h.replace("VANDERMEER^MARISOL", "ROE^JANE") for h in hl7))
    check("a segment over two lines", [v in got for v in ("mrn:9016155", "name:VANDERMEER", "birth_date:19620314", "account:V861239973", "ssn:219-09-9998", "driver_license:C461737359", "npi:1234567893")], [True] * 7)
    record = ["PROP-OWNER-TYPE 8 P", "PROP-OWNER-NAME-LAST 10-49 QUARREL", "PROP-OWNER-NAME-FIRST 50-79 ZYTA", "PROP-OWNER-CITY 206-235 LIMA", "PROP-OWNER-TAXID 270-278 219099998", "PROP-OWNER-DOB-CCYY 281-284 1962", "PROP-OWNER-DOB-MM 285-286 03", "PROP-OWNER-DOB-DD 287-288 14", "PROP-ACCT-NUMBER 511-530 856926874122", "PROP-CHECK-NUMBER 531-550"]
    got = page("fields-listed", *record, *record)
    check("fields by their names", [v in got for v in ("name:QUARREL", "name:ZYTA", "ssn:219099998", "birth_date:1962", "birth_date:03", "birth_date:14", "account:856926874122")], [True] * 7)
    check("no name of a field is a name", [v for v in got if "PROP" in v or "-" in v], [])
    got = page("dicom", *["(0008,0090) PN [HALLORAN^PIERS]", "(0010,0010) PN [QUARREL^ZYTA ANN]", "(0010,0020) LO [00732780]", "(0010,0030) DA [19620314]", "(0010,0040) CS [F]", "(0010,2154) SH [217-555-0134]"] * 2)
    check("elements of DICOM", [v in got for v in ("name:QUARREL", "name:ZYTA ANN", "mrn:00732780", "birth_date:19620314", "phone:217-555-0134")], [True] * 5)
    csv = ['"C1","Zyta","Quarrel",219099998,1962-03-14,1,', '"C2","Oswin","Tarrant",219099997,1971-07-21,1,', '"C3","Ilka","Brandreth",219099996,1980-11-02,1,']
    got = page("csv-empty-end", "PersonalID,FirstName,LastName,SSN,DOB,Quality,", *csv)
    check("records that end with a sign", [v in got for v in ("name:Quarrel", "ssn:219099998", "birth_date:1962-03-14", "ssn:219099996", "birth_date:1980-11-02")], [True] * 5)
    check("a licence with dashes after DL", page("dl", "DL 41-585-5702 was shown, and flight DL 1837 was late."), ["driver_license:41-585-5702"])
    check("a passport after PP", page("pp", "PP: R9316966 and see pp 162-177"), ["passport:R9316966"])
    got = page("abroad", "Teilnehmer: Kiebitzheide 35, 59302 Oelde", "14 rue du Haras, 35310 Mordelles", "Dorpsstraat 12, 3511 AB Utrecht", "Jan 31, 2022 PO Number")
    check("addresses with the code first", [v for v in got if v.startswith("address")], ["address:Kiebitzheide 35, 59302 Oelde", "address:14 rue du Haras, 35310 Mordelles", "address:Dorpsstraat 12, 3511 AB Utrecht"])
    got = page("card-form", "Card: [x] Visa [ ] Amex", "Billing address: 5581 E Lincoln Hwy, Fort Wayne, IN 46856-1856")
    check("a ZIP code under Visa is no visa", got, ["address:5581 E Lincoln Hwy, Fort Wayne, IN 46856-1856"])
    check("names of a household", page("kin", "Quarrel, Zyta (Spouse) and Tarrant, Oswin (son) came"), ["name:Quarrel, Zyta", "name:Tarrant, Oswin"])


def rows_and_boxes() -> None:
    """What rows and boxes tell where no head does, and values that are not cut."""
    def page(name: str, *rows, low: bool = False):
        return brief(finds(save(f"{name}.pdf", pages(lines(*rows))), *(("--sure", "low") if low else ())))
    has = lambda got, *want: [v for v in want if v not in got]
    board = [("A01", "CHOI,TAE-YANG K", 84, "M", "25JUL42", "76-7768-7"), ("A02", "QUIMBY,WENDELL", 20, "M", "05AUG06", "44-5725-4"), ("A03", "LACSAMANA,JOSELITO S", 92, "M", "01MAY1934", "57-7600-6"), ("A04", "MONIZ,CONCEICAO L", 2, "F", "04SEP24", "57-0531-0"), ("A05", "IBEKWE,YETUNDE V", 82, "F", "07JUN44", "61-1069-2")]
    got = page("board", (30, 740, "ER STATUS BOARD 27-DEC-26 0658"), *((30, 710 - 20 * i, f"{a} {b}  {c} {d} {e} {f} CHEST PAIN") for i, (a, b, c, d, e, f) in enumerate(board)), low=True)
    check("births that an age tells", has(got, "birth_date:25JUL42", "birth_date:05AUG06", "birth_date:01MAY1934", "birth_date:04SEP24", "name:CHOI,TAE-YANG K", "minor:MONIZ,CONCEICAO L"), [])
    check("and the numbers beside them", [f"{b[5]}" for b in board if not any(b[5] in v for v in got)], [])
    check("an age and another day", [v for v in page("no-birth", (30, 740, "Report of 12/27/2026"), (30, 700, "Unit 12 M 03/04/2025 closed")) if v.startswith("birth")], [])
    person = [(30, 740, "Patient Name: Marisol Vandermeer"), (30, 725, "DOB: 03/14/1962"), (30, 710, "MRN: 00482213")]
    got = page("codes", *person, (30, 680, "Case No. CP-53-CR-0005823-2025"), (30, 665, "File 73-CR-25-6618"), (30, 650, "Chart SO-29292, seen since April 2014"), low=True)
    check("numbers in parts and of cases", has(got, "id:CP-53-CR-0005823-2025", "id:73-CR-25-6618", "id:SO-29292", "date:April 2014"), [])
    path = save("other-label.pdf", pages(lines(*person, (30, 680, "Confirmation No. 073152640348563"), (30, 664, "Asset tag 88120447"), (300, 560, "Tray 6601482"))))
    low = {f["value"]: f["why"] for f in finds(path, "--sure", "low")["findings"] if f["sure"] == "low"}
    check("what a label says to be something else", low, {"073152640348563": "a label (\"confirmation no\") says that it is something else, on a page about people", "88120447": "a label (\"asset tag\") says that it is something else, on a page about people", "6601482": "no rule knows it, on a page about people"})
    check("hipaa leaves that", [f["value"] for f in finds(path, "--profile", "hipaa")["findings"] if f["sure"] == "low"], ["6601482"])
    got = page("towns", (30, 700, "5438 S Ridgeline St, Albany 31705"), (30, 680, "4901 Mesquite Way, Zanesville"), (30, 660, "RR 5 Box 37, Erie, PA 16503"))
    check("towns without a state", has(got, "address:5438 S Ridgeline St, Albany 31705", "address:4901 Mesquite Way, Zanesville", "address:RR 5 Box 37, Erie, PA 16503"), [])
    heads = [(36, 740, "SSN: 219-09-9998  DOB: 03/14/1962"), (36, 700, "Employee First Name"), (250, 700, "MI"), (298, 700, "Employee Last Name"), (36, 670, "Street Number"), (150, 670, "Street Name"), (450, 670, "Unit/Apt"), (36, 640, "City"), (200, 640, "State"), (300, 640, "ZIP Code")]
    got = page("form-boxes", *heads, (36, 688, "Navpreet"), (250, 688, "S"), (298, 688, "Dhillon"), (36, 658, "2741"), (150, 658, "E Manning Ave"), (450, 658, "12"), (36, 628, "Reedley"), (200, 628, "CA"), (300, 628, "93654"))
    check("the short boxes between", [t for t in ("Navpreet", "S", "Dhillon", "2741", "E Manning Ave", "12", "Reedley", "CA", "93654") if not any(t in v.split(":", 1)[1] for v in got)], [])
    combs = [(300 + 16 * i, 660, d) for i, d in enumerate("673")] + [(352, 660, "-"), (362, 660, "28"), (384, 660, "-"), (394, 660, "5540")]
    got = page("combs", (30, 660, "Social Security number assigned"), *combs)
    check("a number in boxes", "".join(c for v in got if v.startswith("ssn") for c in v if c.isdigit()), "673285540")
    column = [(145, 700 - 14 * i, v) for i, v in enumerate(("9570839347", "8536631674", "1738150550", "", "6972784280", "6871997223"))]
    got = page("cut-column", (145, 714, "Acct Number"), (260, 714, "Customer Name"), *column, (100, 658, "DOB 07/06/1967 ADDR 2974 Ivy Crest Ave, Lorain, OH 44052"), *((260, y, "Okafor Chioma") for x, y, v in column if v))
    check("a column that a line parts", has(got, "account:9570839347", "account:6972784280", "account:6871997223"), [])
    got = page("kin", *person, (30, 690, "His wife Pa Houa Vang was there. A daughter, Mai See Vang, called."), (30, 675, "LM for Nou (sister, 217 555 0134)"), low=True)
    check("names beside relatives", has(got, "name:Pa Houa Vang", "name:Mai See Vang", "name:Nou"), [])
    pupils = [("Tafoya", "Citlali", "20120731", "3236714429", "5595550183"), ("Ngo", "Phuong", "20170729", "2055806197", "5595550170"), ("Truong", "Thinh", "20140711", "2264899276", "5595550166"), ("Yazzie", "Doli", "20170112", "4906530905", "5595550173"), ("Adebanjo", "Tunde", "20150221", "4658254526", "5595550130"), ("Boyajian", "Nare", "20111120", "7207089758", "5595550158")]
    got = page("pupils", (30, 740, "Extract of 10/06/2026"), *((30 + 100 * k, 700 - 14 * i, v) for i, row in enumerate(pupils) for k, v in enumerate(row)))
    check("births of pupils without a head", [r[2] for r in pupils if not any(r[2] in v and v.startswith("birth") for v in got)], [])
    check("telephones without a head", [r[4] for r in pupils if f"phone:{r[4]}" not in got], [])
    got = page("codes-in-rows", *(x for i, r in enumerate(pupils) for x in ((30, 700 - 30 * i, f"{r[1]} {r[0].upper()} F {2026 - 1940 - i}"), (30, 688 - 30 * i, f"3/24/{1940 + i} SO-29{292 + 7 * i} (559) 555-01{10 + i}"))), (30, 740, "Case list 12/29/2026"))
    check("numbers of one form in rows", [i for i in range(6) if f"id:SO-29{292 + 7 * i}" not in got], [])
    got = page("apostrophes", *((x, 700 - 14 * i, t) for i, r in enumerate(pupils) for x, t in ((30, f"{r[1]} {r[0]}"), (200, "5595'50183"), (300, "1'2 M 03/04/2014"), (430, "0' 1' 26"))))
    check("apostrophes among figures", [v for v in got if v.startswith("phone")], [])
    flat = save("no-height.pdf", pages(b"BT /F1 10 Tf 1 0 0 0 30 700 Tm (12) Tj 1 0 0 0 60 700 Tm (345) Tj 1 0 0 0 90 700 Tm (6789) Tj ET " + lines((30, 650, "SSN: 219-09-9998"))))
    check("letters without a height", has(brief(finds(flat)), "ssn:219-09-9998"), [])
    check("the last figures without a word between", has(page("ending-2", (30, 700, "drawn from the account ending 1202 on Sunday.")), "account:1202"), [])
    got = page("short-phones", (30, 714, "Customer Name"), (200, 714, "Phone"), *((x, 700 - 14 * i, t) for i, p in enumerate(("719-555-0182", "719-555-0160", "555-0140", "719-555-0116", "555-0120")) for x, t in ((30, ("Beauvais Marie", "Bitsilly Rolanda", "Chang Pahoua", "Daud Hassan", "Gillespie Odessa")[i]), (200, p))))
    check("telephones without an area in a column", has(got, "phone:555-0140", "phone:555-0120"), [])
    check("the last figures of an account", has(page("ending", (30, 700, "against your checking account ending in 5794. Orders ending in 2026 are late.")), "account:5794"), [])
    got = page("two-people", (30, 730, "KATARZYNA S UEDA"), (30, 718, "VIKRAM E UEDA"), (30, 706, "6894 STATE ROUTE 48 UNIT 156"), (30, 694, "YAKIMA, WA 98991"), (30, 660, "KATARZYNA UEDA VIKRAM UEDA"), low=True)
    check("two people in one line", [v for v in got if v.count("UEDA") > 1], [])
    check("a telephone over two lines", has(page("phone-cut", (30, 700, "Grandmother can be reached at any time of the day or in the evening at (651)"), (30, 688, "555-0168. She has a key.")), "phone:(651) 555-0168"), [])
    check("a unit number of a hospital", has(page("unit", (30, 700, "PT: BEGAY, HALOKE P   UNIT#: M137925019"), (30, 688, "DOB: 09/02/1960")), "mrn:M137925019"), [])


def exports_and_heads() -> None:
    """Parts of one value with signs between them, columns of first names, and what a head for a name has under it."""
    def page(name: str, *rows, low: bool = False):
        return brief(finds(save(f"{name}.pdf", pages(lines(*rows))), *(("--sure", "low") if low else ())))
    has = lambda got, *want: [v for v in want if v not in got]
    top = [(30, 750, "Patient Name: Marisol Vandermeer"), (30, 736, "DOB: 03/14/1962"), (30, 722, "MRN: 00482213")]
    rows = [f'"D","{n}","{name}","{d}","{a}","{c}","NJ","{z}"' for n, name, d, a, c, z in (("473759971", "OSEI,AFUA", "19630713", "760 FERRY ST", "KEARNY", "07032"), ("149227611", "PRUITT,LAMAR D", "19650401", "592 ELM RD", "UNION", "07083"), ("569894080", "RAMASWAMY,KARTHIK", "19600323", "953 ELM RD", "HARRISON", "07029"))]
    got = page("quoted", *((30, 700 - 14 * i, r) for i, r in enumerate(rows)))
    check("an address over quoted fields", [c for c in ("KEARNY", "UNION", "HARRISON") if not any(v.startswith("address") and c in v for v in got)], [])
    got = page("starred", *top, *((30, 690 - 14 * i, r) for i, r in enumerate(("06452063 9060 N HARRISON ST*EVANSVILLE*IN*47711 7655550168", "01562562 530 W FERRY LN #260*MUNCIE*IN*47302 7655550150"))))
    check("an address with stars", [c for c in ("EVANSVILLE", "MUNCIE") if not any(v.startswith("address") and c in v for v in got)], [])
    workers = [("Szczepaniak", "Ryszard", "T", "4471"), ("Lafleur", "Emmanuel", "", "9038"), ("Kingbird", "Raymond", "E", "1162"), ("Pham", "Hoang", "V", "7725"), ("Goodfriend", "Sterling", "A", "5590")]
    got = page("first-names", (68, 720, "Last Name"), *((x, 700 - 24 * i, v) for i, r in enumerate(workers) for x, v in zip((68, 150, 220, 250), r) if v))
    check("first names in a column of their own", [w[1] for w in workers if not any(w[1] in v and v.startswith("name") for v in got)], [])
    volunteers = [("COLDIRON, Boone", "12/25/1980", "Bogumila - Elm ES"), ("PETTIFORD, Nia", "12/07/1960", "Wideline (3rd gr) Elm ES"), ("MELKONIAN, Narek", "07/08/1992", "Nkauj - Oak MS"), ("HER, Pakou", "03/03/1993", "Santiago - Elm ES")]
    got = page("students", (30, 720, "Volunteer"), (200, 720, "DOB"), (320, 720, "Student(s) / Campus"), *((x, 700 - 14 * i, v) for i, r in enumerate(volunteers) for x, v in zip((30, 200, 320), r)), low=True)
    check("children under their head", [n for n in ("Bogumila", "Wideline", "Nkauj", "Santiago") if f"minor:{n}" not in got], [])
    got = page("halves", *top, (30, 690, "In honor of your daughter Min-ji and of Jeong, Do-yun."), low=True)
    check("the small half of a first name", [v for v in ("Min-ji", "Do-yun") if not any(v in g for g in got)], [])
    got = page("surname-words", *top, (30, 690, "Payee"), (30, 676, "LANE, GRANT"), (30, 662, "HAILE, GENET H"), (30, 648, "PRICE, IVY"), low=True)
    check("names that are words", has(got, "name:LANE, GRANT"), [])
    got = page("third-word", *top, (30, 690, "Payee"), (200, 690, "Total"), *((x, 676 - 14 * i, t) for i in range(4) for x, t in ((30, "HAILE, GENET"), (200, "138.46"))), (30, 610, "CP: HAILE, GENET HIRUT"))
    check("one strange word more at the end", has(got, "name:HAILE, GENET HIRUT"), [])
    check("a number of a house in the next line", page("roads", (30, 700, "3959 CANNERY RD"), (30, 688, "886 FAIRMONT PL"), low=True), ["address:3959 CANNERY RD", "address:886 FAIRMONT PL"])
    got = page("pawn", (30, 700, "SALCEDO, IGNACIO R DOB 10-26-1996 NVDL 5671928938 VEH NV 745-DGE"), (30, 686, "ITEM 1: RING S/N CD68L63VK"), (30, 672, "ITEM 2: PHONE S/N UFUDTCCTWETP"), (30, 658, "Case Number 2017 CRB 004418"), low=True)
    check("numbers after a short sign", has(got, "driver_license:5671928938", "plate:745-DGE", "device:CD68L63VK", "device:UFUDTCCTWETP", "id:2017 CRB 004418"), [])
    got = page("blanks", *top, (30, 690, "c/o Hollis Abernathy 393 89 1936"), (30, 676, "Lot 393 89 19360"))
    check("a Social Security number with blanks", [v for v in got if v.startswith("ssn")], ["ssn:393 89 1936"])
    applicants = [("Claw Sani", "2009-12-12"), ("Seumalo Leilani", "2008-07-15"), ("Pietrzak Kacper", "2008-05-24"), ("Vang Pheng", "2005-08-25"), ("Randhawa Amrit", "2006-05-26"), ("Hwang Yuna", "2004-03-16")]
    got = page("applicants", (30, 740, "Export of 01/15/2027"), *((x, 700 - 14 * i, v) for i, r in enumerate(applicants) for x, v in zip((30, 200), r)))
    check("births of applicants without a head", [d for _, d in applicants if f"birth_date:{d}" not in got], [])
    cited = [(30, 700 - 14 * i, f"[{i}] G. Zheng, Fethi Bougares, Zbigniew Wojna. arXiv preprint, Proceedings of the Workshop, Jun. 2014. doi") for i in range(6)]
    got = finds(save("cited.pdf", pages(lines((30, 750, "Name and address: Jane Roe, 4100 Orchard Park Road, Springfield, IL 62704"), *cited))), "--sure", "low")
    check("authors in a list of literature", [f["value"] for f in got["findings"] if f["why"].startswith("no rule")], [])


def types() -> None:
    """What kind a number, a day or a name is, where the label or the page tells it, and `id` where they do not."""
    def page(name: str, *rows, low: bool = False):
        return brief(finds(save(f"{name}.pdf", pages(lines(*rows))), *(("--sure", "low") if low else ())))
    def missing(got: list[str], *want: str) -> list[str]:
        return [w for w in want if w not in got]
    person = ((30, 740, "Name: Jane Roe"), (30, 726, "Date of birth: 03/14/1962"), (30, 712, "SSN: 219-09-9998"))
    got = page("own-numbers", *person, (30, 690, "Employee ID: 4471209"), (30, 676, "Student No. 88120455"), (30, 662, "Claim No. 77120934"), (30, 648, "Badge No. 5512098"), (30, 634, "Customer No. 33120987"))
    check("numbers of work, school and claims", missing(got, "id:4471209", "id:88120455", "id:77120934", "id:5512098", "account:33120987"), [])
    check("a CIN without Medicaid", missing(page("cin", (30, 740, "Name: Jane Roe"), (30, 726, "Date of birth: 03/14/1962"), (30, 712, "CIN: G7018842")), "id:G7018842"), [])
    check("a CIN of Medicaid", missing(page("cin2", (30, 740, "Medicaid recipient: Jane Roe"), (30, 726, "Date of birth: 03/14/1962"), (30, 712, "CIN: AB12345C")), "medicaid:AB12345C"), [])
    heads = ((30, 700, "Name"), (200, 700, "Lic #"), (330, 700, "DOB"))
    people = [("Roe, Jane", "M-45805", "03/14/1962"), ("Doe, John", "M-51277", "11/02/1975"), ("Lane, Ruth", "M-60913", "07/30/1988")]
    rows = [(x, 686 - 14 * i, v) for i, r in enumerate(people) for x, v in zip((30, 200, 330), r)]
    got = page("board", (30, 740, "State Board of Barbers: licensees due for renewal"), *heads, *rows)
    check("licences to work", missing(got, "license:M-45805", "license:M-51277", "license:M-60913"), [])
    got = page("drivers", (30, 740, "Drivers of the fleet"), *heads, *rows)
    check("licences to drive", missing(got, "driver_license:M-45805", "driver_license:M-51277", "driver_license:M-60913"), [])
    got = page("kits", *person, (30, 690, "Kit A98045319 was used"))
    check("a letter and figures on a kit", [v for v in got if "A98045319" in v], ["id:A98045319"])
    got = page("aliens", *person, (30, 690, "USCIS has A98045319 for this resident"))
    check("the same to an officer", [v for v in got if "A98045319" in v], ["green_card:A98045319"])
    got = page("same-number", *person, (30, 690, "Subscriber ID: 219099998"), (30, 676, "Group No. 7718204"))
    check("a member number that is a Social Security number", missing(got, "ssn:219099998", "health_plan:7718204"), [])
    # births
    born = [("SMITH, JANE", "03/14/62"), ("JOHNSON, MARY", "11/02/1975"), ("GARCIA, MARIA", "07/30/1988"), ("MILLER, ROBERT", "01/19/1951")]
    got = page("after-names", (30, 740, "Export of 01/15/2027, SSN 219-09-9998"), (30, 714, "Client Name"), *((30, 700 - 14 * i, f"{n} {d} {i + 3},120.00") for i, (n, d) in enumerate(born)))
    check("births right after names", missing(got, *(f"birth_date:{d}" for _, d in born)), [])
    hired = [("SMITH, JANE", "03/14/2025"), ("JOHNSON, MARY", "11/02/2026"), ("GARCIA, MARIA", "07/30/2026"), ("MILLER, ROBERT", "01/19/2024")]
    got = page("late-days", (30, 740, "Export of 01/15/2027, SSN 219-09-9998"), (30, 714, "Client Name"), *((30, 700 - 14 * i, f"{n} {d} {i + 3},120.00") for i, (n, d) in enumerate(hired)))
    check("days of the last years after names", [v for v in got if v.startswith("birth_date")], [])
    got = page("line-of-one", (30, 740, "Printed 01/15/2027"), (30, 700, "ROE, JANE 219-09-9998 03/12/1979 unit 07-214"))
    check("a birth in one line with name and number", missing(got, "birth_date:03/12/1979"), [])
    got = page("children-list", *person, (30, 690, "Printed 01/15/2027"), (30, 676, "Child(ren): Roe, Peter 02/21/15; Roe, Anna 03/10/14"))
    check("children in a row", missing(got, "minor:Roe, Peter", "minor:Roe, Anna", "birth_date:02/21/15", "birth_date:03/10/14"), [])
    served = [("SMITH, JANE", "03/14/1981"), ("JOHNSON, MARY", "11/02/1990"), ("GARCIA, MARIA", "07/30/2004"), ("MILLER, ROBERT", "01/19/1999")]
    got = page("seniority", (30, 740, "Seniority list of 01/15/2027, SSN 219-09-9998"), (30, 714, "Client Name"), *((30, 700 - 14 * i, f"{n} {d} {i + 3},120.00") for i, (n, d) in enumerate(served)))
    check("days since when people are there", [v for v in got if v.startswith("birth_date")], [])
    # names
    got = page("newborns", (30, 740, "Nursery, 12/28/2026"), (30, 700, "NB NAME"), (150, 700, "MRN"), (250, 700, "MOM NAME"), *((x, 686 - 14 * i, v) for i, r in enumerate([("ROE,BOY", "CR227811", "ROE,JANE"), ("LANE,GIRL", "CR041236", "LANE,RUTH")]) for x, v in zip((30, 150, 250), r)))
    check("children without a name yet, and their mothers", missing(got, "minor:ROE,BOY", "minor:LANE,GIRL", "name:ROE,JANE", "name:LANE,RUTH"), [])
    got = page("third", (30, 740, "Legal Name (Last, First, Middle)"), (300, 740, "Roe, Jane, Ann"), (30, 726, "SSN"), (300, 726, "219-09-9998"))
    check("a middle name after a second comma", missing(got, "name:Roe, Jane, Ann"), [])
    check("names in a list", [v for v in page("listed", *person, (30, 690, "Patient: Smith, Jane, Mark Johnson")) if "Jane, Mark" in v], [])
    got = page("former", (30, 740, "Client: Roe, Jane (fmly Ostrander)"), (30, 726, "SSN: 219-09-9998"), (30, 712, "Client: Emerson A. Doe (Nguyen)"))
    check("two names of one person", missing(got, "name:Roe, Jane", "name:Ostrander", "name:Emerson A. Doe", "name:Nguyen"), [])
    got = page("flyer", (30, 740, "Miles of the year"), (30, 726, "09/02/2026 flight 318 3315299860247 ROE/JANE 1,204"), (30, 712, "Record locator: K7RM2Q"), (30, 698, "Date of birth: 03/14/1962"), (30, 684, "Passport No. 123456789"))
    check("a paper of an airline", missing(got, "name:ROE/JANE", "id:K7RM2Q"), [])
    check("two words with a stroke elsewhere", [v for v in page("strokes", *person, (30, 690, "Dept ROSE/GRANT")) if "ROSE" in v], [])
    # numbers that their label names, on a page about a person
    got = page("cases", *person, (30, 690, "Case No. 26-CR-0519"), (30, 676, "Membership No. 542 047 396"))
    check("the number of a case", missing(got, "id:26-CR-0519"), [])
    # what a label hides
    ledger = [(30, 686 - 14 * i, v) for i, v in enumerate(("07/01/26", "08/01/26", "09/01/26"))]
    got = page("ledger", *person, (30, 700, "Lot 0101 Owner: ROE, JANE"), *ledger, low=True)
    check("a number of a lot before an owner is no head", missing(got, "date:07/01/26", "date:08/01/26", "date:09/01/26"), [])
    got = page("strokes-in-boxes", (30, 740, "Social Security Number"), (30, 726, "219-09-9998"), (30, 700, "04/08/25"), (90, 700, "105"))
    check("a day and an amount are no Social Security number", [v for v in got if v.startswith("ssn")], ["ssn:219-09-9998"])
    x12 = ["ISA*00* *00* *30*1234*30*5678*261030*0214*^*00501*1*0*P*:~", "ST*834*0001~", "N1*P5*ACME COOP*FI*741165209~", "INS*Y*18*030*XN*A***FT~", "REF*0F*219099998~", "NM1*IL*1*ROE*JANE*L***34*219099998~", "N3*4100 ORCHARD PARK RD~", "N4*SPRINGFIELD*IL*62704~", "DMG*D8*19620314*F~"]
    got = page("x12", *((30, 740 - 14 * i, v) for i, v in enumerate(x12)))
    check("the town of a member and the number", ("ssn:219099998" in got, any("SPRINGFIELD" in v for v in got), [v for v in got if v == "health_plan:219099998"]), (True, True, []))


def refused() -> None:
    """What a rule refuses is still said: a value with something behind it, one word of a page, a choice of types, a long file."""
    def page(name: str, *rows, args: tuple[str, ...] = ()):
        return brief(finds(save(f"{name}.pdf", pages(lines(*rows))), *args))
    low = ("--sure", "low")
    plain = (30, 700, "The rest of the page is plain.")
    for label, value, kind in (("SSN", "219-09-9998", "ssn"), ("DOB", "03/14/1961", "birth_date"), ("Phone", "(217) 555-0143", "phone"), ("Card No", "4111 1111 1111 1111", "card"), ("NPI", "1234567893", "npi"), ("Routing No", "071000013", "routing"), ("Account No", "77120345", "account")):
        for glue in ("-01", "A", "/active", "/11-02-1978", "_1", ",533", "%"):
            got = page("glued", (30, 740, f"{label}: {value}{glue}"), plain)
            whole = [v for v in got if v.startswith(f"{kind}:{value}") or value in v]
            check(f"{label} with {glue} behind it", len(whole) > 0, True)
        got = page("bracket", (30, 740, f"{label}: ({value})"), plain)
        check(f"{label} in brackets", f"{kind}:{value}" in got, True)
    got = page("joint", (30, 740, "SSN/DOB: 219-09-9998/03-14-1961"), plain)
    check("two values with a stroke", got, ["ssn:219-09-9998", "birth_date:03-14-1961"])
    people = [("Jane Roe", "219-09-9998", "03/14/1961"), ("John Doe", "219-09-9997", "11/02/1978"), ("Mary Lane", "219-09-9996", "07/29/1955")]
    for head, tail in (("Name,SSN,ZIP", ("62521", "61554", "62301")), ("Name,SSN,Address", ("533 Mill Rd", "534 Mill Rd", "535 Mill Rd")), ("Name,SSN,DOB", tuple(d for _, _, d in people)), ("", tuple(d for _, _, d in people))):
        got = page("commas", (30, 740, head or "Export"), *((30, 726 - 14 * i, f"{n},{number},{t}") for i, ((n, number, _), t) in enumerate(zip(people, tail))))
        check(f"lines with commas, {head or 'no head'}", [n for _, n, _ in people if f"ssn:{n}" not in got] + ([d for _, _, d in people if not any(d in v for v in got)] if tail[0].count("/") else []), [])
    check("a number that is none, after its label", [v for v in page("slip", (30, 740, "SSN: 912-45-6789"), plain, args=low) if "912" in v], ["ssn:912-45-6789"])
    check("a Social Security number behind a label for a file", page("file-no", (30, 740, "File No. 219-09-9998"), plain), ["ssn:219-09-9998"])
    check("the number of a part", page("part-no", (30, 740, "Service Bulletin 219-09-9998"), plain), [])
    # a name after its label, whatever its words mean
    for name in ("Pat Smith", "Odessa Church", "Mark Price", "April Day", "Will Lane", "Mary Court"):
        for label in ("Patient", "Name"):
            check(f"{label}: {name}", page("name-words", (30, 740, f"{label}: {name}"), plain), [f"name:{name}"])
    # one word of a page
    roll = [("SMITH, JANE", "03/14/1962"), ("JOHNSON, MARY", "11/02/1975"), ("GARCIA, MARIA", "07/30/1988"), ("MILLER, ROBERT", "01/19/1951")]
    for word in ("The mass begins at ten.", "The service starts at ten.", "She has since moved.", "He joined us."):
        got = page("roll", (30, 740, "Client Name"), *((30, 726 - 14 * i, f"{n} {d}") for i, (n, d) in enumerate(roll)), (30, 600, word), (30, 580, "Printed 01/15/2027"))
        check(f"births on a page that says: {word}", [d for _, d in roll if f"birth_date:{d}" not in got], [])
    got = page("since", (30, 755, "Seniority list"), (30, 740, "Client Name"), *((30, 726 - 14 * i, f"{n} {d}") for i, (n, d) in enumerate(roll)), (30, 580, "Printed 01/15/2027"), args=low)
    check("days under a title for service stay as guesses", [d for _, d in roll if not any(d in v for v in got)], [])
    # a choice of types
    path = save("choice.pdf", pages(lines((30, 740, "Owner"), (200, 740, "Item"), (330, 740, "Street"), *((x, 726 - 14 * i, v) for i, (n, number, _) in enumerate(people + [("Ruth Price", "219-09-9995", "")]) for x, v in ((30, n), (200, number.replace("-", "")), (330, f"{118 + i} Mill Rd"))))))
    both = [f["value"] for f in finds(path)["findings"] if f["type"] in ("ssn", "id")]
    chosen = finds(path, "--types", "ssn")["findings"]
    check("a choice of types has what may be one", ([f["value"] for f in chosen], all(f.get("may_be_asked_for") or f["type"] == "ssn" for f in chosen)), (both, True))
    check("and not what cannot be", [f for f in finds(path, "--types", "vin")["findings"]], [])
    # a long file with one page of people
    member = lines((30, 740, "Name"), (200, 740, "Member No"), (330, 740, "Telephone"), *((x, 726 - 14 * i, v) for i, (n, _, _) in enumerate(people * 2) for x, v in ((30, n), (200, f"W88412{i}77{i}"), (330, f"(217) 555-010{i}"))))
    short, long = (brief(finds(save("long.pdf", pages(*[lines((30, 740, "The rest of the page is plain."))] * k, member)))) for k in (5, 24))
    check("a list at the end of a long file", [v for v in short if v not in long], [])
    check("and a note says how it was read", b"many pages and no sure number" in ran(["pii", str(save("report.pdf", pages(*[lines((30, 740, "The rest of the page is plain."))] * 24)))]).stderr, True)
    # more bookmarks than an object has levels: each hangs on the one before
    count = 900
    marks = [b"<< /Type /Outlines /First 5 0 R /Last %d 0 R /Count %d >>" % (4 + count, count)] + [b"<< /Title (%s) /Parent 4 0 R%s >>" % (b"Phone 217-555-0143" if i == count - 1 else b"Part", b"" if i == count - 1 else b" /Next %d 0 R" % (6 + i)) for i in range(count)]
    path = save("marks.pdf", pages(lines((30, 740, "The rest of the page is plain.")), extra=b"/Outlines 4 0 R", more=marks))
    check("the last of many bookmarks", [f["value"] for f in finds(path)["findings"] if f["in"] == "bookmark"], ["217-555-0143"])
    # columns under a head for a thing
    got = page("things", (30, 740, "Name"), (200, 740, "Date of birth"), (330, 740, "Lot No"), *((x, 726 - 14 * i, v) for i, (n, _, d) in enumerate(people) for x, v in ((30, n), (200, d), (330, f"48219{i}7"))), args=low)
    check("numbers under a head for a thing", [i for i in range(3) if f"id:48219{i}7" not in got], [])


def small_letters() -> None:
    """A name that the paper has in small letters too stays a name behind a label or a title, and the small one goes with it; a word by itself speaks against it."""
    def names(*texts, args: tuple[str, ...] = ()):
        found = finds(save("small.pdf", pages(lines(*((30, 740 - 20 * k, t) for k, t in enumerate(texts))))), *args)["findings"]
        return [f["value"] for f in found if f["type"] == "name"]
    patient = "Patient: Quillon Vexmoor  DOB: 03/14/1961  SSN: 536-22-8147"
    hipaa = ("--profile", "hipaa")
    for args in ((), hipaa):
        check(f"the sender of a mail {args}", names(patient, "quillon vexmoor <qv@example.org>", args=args), ["Quillon Vexmoor", "quillon vexmoor"])
        check(f"small letters alone, behind a label {args}", names(patient, "please ask quillon, and then ask vexmoor again", args=args), ["Quillon Vexmoor"])
        check(f"behind a title {args}", names("Dear Mr. Vexmoor,", "please ask vexmoor.", "Quillon Vexmoor", args=args), ["Vexmoor", "Quillon Vexmoor"])
    # an address is no part of a name, and a salutation ends with its line
    def all_of(*texts, args: tuple[str, ...] = ()):
        return brief(finds(save("small.pdf", pages(lines(*((30, 740 - 20 * k, t) for k, t in enumerate(texts))))), *args))
    letter = ("Dear Mr. Okonjo,", "bill.okonjo@example.org wrote.", "bill okonjo", "Okonjo, Bill")
    for args in ((), hipaa):
        found = all_of(*letter, args=args)
        check(f"the address under a salutation {args}", [f for f in found if f.startswith("email")], ["email:bill.okonjo@example.org"])
        check(f"the names around it {args}", [f for f in ("name:Okonjo", "name:bill okonjo", "name:Okonjo, Bill") if f not in found], [])
    check("only addresses", all_of(*letter, args=("--types", "email")), ["email:bill.okonjo@example.org"])
    check("the next line of a salutation", names("Dear Mr. Field,", "Joy Stone", "Attorney: Joy Stone", "Patient: Joy Field", "joy field and a stone and a field"), ["Field", "Joy Stone", "Joy Stone", "Joy Field", "joy field"][:4])
    # what a label said once is a name in capitals, with an initial and the other way round, whatever stands small
    check("a name that a label said", names("Patient: Tamsin Banks", "TAMSIN BANKS", "Banks, Tamsin", "banks and tamsin", "tamsin q. banks"), ["Tamsin Banks", "TAMSIN BANKS", "Banks, Tamsin", "tamsin q. banks"])
    check("a surname that is small only beside its first name", names("Patient: Maria Talmoor", "talmoor, maria", "Talmoor", "SSN: 536-22-8147"), ["Maria Talmoor", "talmoor, maria", "Talmoor"])
    check("a name of two words of the language", names("Patient: Will Grant  DOB: 03/14/1961  SSN: 536-22-8147", "the clinic will grant this"), ["Will Grant"])
    check("what is no name", names("Name: Previous Page", "see the previous page, and the page after the previous one"), [])


def strict() -> None:
    """--strict takes all guesses and what nothing explains, on every page, in pii and in redact, and leaves what something explains."""
    def taken(*rows, args: tuple[str, ...] = ()):
        found = finds(save("strict.pdf", pages(lines(*person, *rows))), "--strict", *args)["findings"]
        return [f"{f['type']}:{f['value']}" for f in found[3:]]

    def added(*rows):
        low = [f"{f['type']}:{f['value']}" for f in finds(save("strict.pdf", pages(lines(*person, *rows))), "--sure", "low")["findings"][3:]]
        return [v for v in taken(*rows) if v not in low]
    person = ((30, 740, "Patient Name: Marisol Vandermeer"), (30, 720, "DOB: 03/14/1962"), (30, 700, "SSN: 219-09-9998"))
    for text in ("The Department received 1,204.50 and $88213 at 12:45, 35 % of 300 mg, page 3 of 9.", "Section 35-48-4 of Form 1040-ES (Rev. 2026), 42 CFR 482.13, in 1998-2003 and the 1970s.", "YOUR PAYMENT IS DUE. Please Return This Copy With Your Check.",
                 "Normal 60-140, result 0.76-1.27, dose 500MG of Metformin on Monday.", "Quillfeather Mutual Insurance Company", "Citizen of Germany, speaks Spanish.", "Catalog no.: 88213047", "VeteransSocialSecurityNumber"):
        check(f"explained: {text[:40]}", added((30, 660, text)), [])
    for text, want in (("The payment of Quillfeather came", ["unknown:Quillfeather"]), ("Tray 6601482 was seen", ["id:6601482"]), ("Code QX407 and H6010", ["id:QX407", "id:H6010"]), ("on 12/27 again", ["date:12/27"]), ("Share of 1/2", []),
                       ("It was Mark Price then.", ["name:Mark Price"]), ("Grand Total and Price List", []), ("We saw Marcus Bank there", ["name:Marcus"]), ("from maria lopez in small letters", ["name:maria lopez"]), ("3993 E Zedwick Ln Apt 303 was empty", ["address:3993 E Zedwick Ln Apt 303"]),
                       ("see zedwick.example/stay there", ["url:zedwick.example/stay"]), ("10 21 1951", ["id:10 21 1951"]), ("Invoice no.: 88213047", ["id:88213047"]),
                       # guesses that something would explain
                       ("Medicare Part D W844226117 pays", ["id:W844226117"]), ("He stays in room 7731904", ["id:7731904"]), ("Title no. 44178820 of his car", ["id:44178820"]), ("Prisoner 88204 in cell nine", ["id:88204"]), ("His card says 7731 904 482.", ["id:7731 904 482"]), ("Total 88204417 of his", ["id:88204417"]),
                       # first names that are months and states, names in small letters, and another script
                       ("He came with April Baker.", ["name:April Baker"]), ("He came with Virginia Hall.", ["name:Virginia Hall"]), ("In April the State of Virginia paid", []), ("sent from May June on", []), ("sent to Georgia, Virginia and others", []), ("he came with zbynka hroudova then", ["unknown:zbynka hroudova"])):
        check(f"not explained: {text}", taken((30, 660, text)), want)
    check("a court wants no words by themselves", brief(finds(save("court.pdf", pages(lines(*person, (30, 660, "The payment 6601482 of Quillfeather came")))), "--strict", "--profile", "court"))[-1:], ["id:6601482"])
    plain = save("nobody.pdf", pages(lines((30, 700, "Tray 6601482 of Zedwick was full"))))
    check("a page about nobody is searched too", brief(finds(plain, "--strict")), ["unknown:6601482", "unknown:Zedwick"])
    check("and not without the option", finds(plain, "--sure", "low")["findings"], [])
    # a file of many pages, and one whose second page names nobody
    page = lines((30, 740, "Badge of Zedwick"), (30, 720, "No. 6601482"))
    long = finds(save("strict-long.pdf", pages(*[page] * 25)), "--strict")["findings"]
    check("every page of a long file", [n for n in range(1, 26) if not {"6601482", "Zedwick"} <= {w for f in long if f["page"] == n for w in f["value"].split()}], [])
    # what stays, by reason, and nothing of it without the option
    path = save("strict-kept.pdf", pages(lines(*person, (30, 660, "Paid 1,204.50 and 88.40 at 12:45 in 1998 by Grace Quillfeather Insurance Company, UMA"))))
    kept = finds(path, "--strict")["kept"]
    check("what stays and why", [(k["page"], [(g.get("numbers"), g.get("words"), g["kept_as"]) for g in k["groups"]]) for k in kept], [(1, [(3, None, "amounts, measures or times"), (1, None, "years"), (None, 1, "short forms")])])
    check("each with its place", [g for k in kept for g in k["groups"] if len(g["boxes"]) != (g.get("numbers") or g.get("words"))], [])
    check("only with the option", "kept" in finds(path), False)
    rows = ran(["pii", str(path), "--strict"]).stdout.decode()
    pin = finds(save("strict-pin.pdf", pages(lines(*person, (30, 660, "The PIN is 4417.")))), "--strict")["kept"]
    check("a PIN is not said to be nobody's", [g["kept_as"] for k in pin for g in k["groups"] if g.get("numbers")], ["shorter than five figures"])
    check("a line of type kept", [r.split("\t")[0] for r in rows.split("\n") if "\tkept\t" in r], ["page 1"])
    # names that tags have for one another are no text
    tree = [b"<< /Type /StructTreeRoot /K 5 0 R >>", b"<< /Type /StructElem /S /TD /P 4 0 R /ID (node00000035) /A << /O /Table /Headers [(node00000017)] >> /Alt (Tray of Zedwick) >>"]
    found = finds(save("strict-tags.pdf", pages(lines(*person), extra=b"/StructTreeRoot 4 0 R", more=tree)), "--strict")["findings"]
    check("tags", [f["value"] for f in found if f["in"] == "tags"], ["Zedwick"])
    path = save("strict-in.pdf", pages(lines(*person, (30, 660, "Tray 6601482 of Zedwick, 1,204.50 due to the Department"))))
    check("as it is without the option", [f["value"] for f in finds(path)["findings"]], ["Marisol Vandermeer", "03/14/1962", "219-09-9998"])
    out = WORK / "strict-out.pdf"
    r = ran(["redact", str(path), "--profile", "hipaa", "--strict", "-o", str(out), "--force"])
    text = ran(["text", str(out)]).stdout.decode()
    check("redact takes the same", (r.returncode, [w for w in ("6601482", "Zedwick", "Vandermeer", "1,204.50", "Department", "Tray") if w in text]), (0, ["1,204.50", "Department", "Tray"]))


LONG_WORDS = (*((w, 400_000) for w in ("A-1", "AB-12", "DR.", "N.a.", "A#", "a/A/", "Dr. ", "N@a@", "aB.A.", "NV-", "A1-", "Mr-", "Mr - ", "Mr/A.", "Name: ", "Hello-", "Gr*", "To, ", "Date-", "H/")), ("Ms#Roe#", 390_000), ("Hello 1 ", 390_000))


def grows_slowly(work, letters: int, enough: float = 8) -> bool:
    """Whether `work` of so many letters is done soon, or takes less than twice as long for each letter as for a fourth of them: by their square it
    would be four times as long. A slow computer makes all of them slow, so that this holds there too, and the least of three runs counts."""
    took = work(letters)
    if took < enough:
        return True
    took = min(took, work(letters), work(letters))
    return took < enough or took < 8 * min(work(letters // 4) for _ in range(3))


def long_words(part: int = 0) -> None:
    """One word of many signs, or many short words in a row: the work grows with the letters and not with their square."""
    for word, letters in LONG_WORDS[part::3]:
        codes = []

        def work(many: int) -> float:
            path = save("long-word.pdf", pages(lines((30, 740, "Patient Name: Marisol Vandermeer"), (30, 720, "SSN: 219-09-9998")) + b" BT /F1 .01 Tf 30 700 Td (" + (word * (many // len(word))).encode() + b") Tj ET"))
            start = spent()
            codes.append(ran(["pii", str(path), "--strict"], seconds=120).returncode)
            return spent() - start
        check(f"{letters:,} letters of {word}", (grows_slowly(work, letters), all(c in (0, 6) for c in codes)), (True, True))


def long_words_2() -> None:
    long_words(1)


def long_words_3() -> None:
    long_words(2)


# of so many surnames with a stroke or a comma between them, how many the ordinary list and the guesses had when these tests were written
LISTS = {"/": {10: (0, 8), 24: (0, 22), 25: (0, 23), 26: (0, 24), 30: (0, 27), 60: (0, 56), 200: (0, 191)}, ",": {10: (2, 10), 24: (2, 24), 25: (2, 25), 26: (7, 26), 30: (4, 30), 60: (6, 60), 200: (16, 200)}}


def long_lists() -> None:
    """Names joined by a sign: however many they are, each is in a find, and a row that a title or a firm breaks goes on behind it."""
    family = "Johnson Davis Garcia Wilson Moore Taylor Lopez Pettibone Ibarra Rodriguez Martinez Hernandez Gonzalez Perez Sanchez Ramirez Torres Nguyen Flores Rivera Gomez Diaz Reyes Morales Ortiz".split()
    given = "Robert Linda James Patricia Michael Susan Karen Nancy Betty Helen Sandra Donna Carol Ruth Sharon".split()

    def seen(row: str, *args: str) -> int:
        width = b"/MediaBox [0 0 9000 792]"
        found = finds(save("long-list.pdf", pages(lines(*((30, 740, "Patient Name: Marisol Vandermeer"), (30, 720, "SSN: 219-09-9998"), (30, 680, row))), page=width)), *args)["findings"]
        have = collections.Counter(w for f in found for w in re.findall(r"[A-Za-z]+", f["value"]))
        return sum(min(n, have[w]) for w, n in collections.Counter(re.findall(r"[A-Z][a-z]+", row.split(": ")[-1])).items())
    for count in (10, 24, 25, 26, 30, 60, 200):
        names = [family[i % len(family)] for i in range(count)]
        pairs = [(given[i // 2 % len(given)] if i % 2 == 0 else family[i // 2 % len(family)]) for i in range(count)]
        for label in ("Witnesses: ", ""):
            check(f"{count} surnames with dashes, label {label!r}", seen(label + "-".join(names)), count)
        check(f"{count} first names and surnames with dashes", seen("-".join(pairs)), count)
        for sign in ("/", ","):
            have = [seen("Witnesses: " + sign.join(names), *way) for way in ((), ("--sure", "low"))]
            check(f"{count} surnames with {sign!r}, {have}", all(h >= least for h, least in zip(have, LISTS[sign][count])), True)
    broken = "-".join(["Mr", *family[:9], "Clinic", "Dr", *family[9:], *family, "Jr", "Linda", *family])
    check("a row with titles and a firm in it", seen(broken) >= 68, True)
    check("a row of titles is no name", seen("Mr-" * 60), 0)


CHECK_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"


def dni(number: int, head: str = "") -> str:
    """A made number of identity of Spain with the letter that belongs to it."""
    return f"{head}{number:0{7 if head else 8}d}{CHECK_LETTERS[('XYZ'.index(head) * 10**7 if head else 0) + number - ((('XYZ'.index(head) * 10**7 if head else 0) + number) // 23) * 23]}"


def affiliation(province: int, number: int) -> str:
    whole = number + province * (10**7 if number < 10**7 else 10**8)
    return f"{province:02d}/{number:08d}/{whole % 97:02d}"


def ordinary_papers() -> None:
    """What people write in letters, web forms and notes: names in small letters, days without a year, a number over the end of a line."""
    def page(*rows, args: tuple[str, ...] = ("--profile", "hipaa")):
        return brief(finds(save("ordinary.pdf", pages(lines(*((30, 740 - 14 * i, r) for i, r in enumerate(rows))))), *args))
    for row, want in (("Name: john smith", ["john smith"]), ("Name: quillon vexmoor", ["quillon vexmoor"]), ("Patient: maria lopez garcia", ["maria lopez garcia"]), ("name: John smith", ["John smith"]), ("Name: smith, john", ["smith, john"]), ("Patient name: j. r. vexmoor", ["j. r. vexmoor"]),
                      ("First name: quillon  Last name: vexmoor", ["quillon", "vexmoor"]), ("Nombre: juan p\u00e9rez garc\u00eda", ["juan p\u00e9rez garc\u00eda"]), ("Paciente: luc\u00eda hern\u00e1ndez", ["luc\u00eda hern\u00e1ndez"]), ("Name: maria de la cruz", ["maria de la cruz"]), ("Surname: vexmoor", ["vexmoor"])):
        for profile in ("hipaa", "all"):
            check(f"{row}, {profile}", page(row, args=("--profile", profile)), [f"name:{w}" for w in want])
    for row in ("Name: previous page", "Name: not applicable", "Name: see below", "First name: required", "Name: string value", "Patient: denies chest pain", "Name: page", "Patient: presented with fever", "Nombre: el mismo", "Last name: optional", "Name: file upload", "Paciente: refiere dolor"):
        check(f"no name: {row}", page(row), [])
    who = "Patient Marisol Vandermeer, DOB 03/14/1962, MRN 5518204."
    for row, want in (("On September 14 he walked.", "September 14"), ("Seen September 24 at 2:15 pm.", "September 24"), ("Seen Sept. 3rd and gone.", "Sept. 3rd"), ("Home from September 14-16 again.", "September 14-16"), ("The 14 September visit.", "14 September"), ("Visto el 14 de septiembre en casa.", "14 de septiembre"), ("Seen on May 5 again.", "May 5")):
        check(f"a day without a year: {row}", page(who, row)[3:], [f"date:{want}"])
        check(f"only with hipaa: {row}", [v for v in page(who, row, args=("--profile", "court")) if v.startswith("date:")] + [v for v in page(who, row, args=()) if v == f"date:{want}" and "Seen" not in row], [])
    for row in ("In March he left.", "In May 12 patients came.", "He may 5 times.", "March 5 miles daily.", "September 2025 was dry.", "Section May 7"):
        check(f"no day: {row}", [v for v in page(who, row) if v.startswith("date:")], [])
    check("a page about nobody has no such days", page("On September 14 the shop opens."), [])
    for rows, want in ((("Please pay to account 5527 1090", "34."), "5527 1090 34"), (("Please pay to account 5527 1090", "34 before Friday."), "5527 1090 34"), (("Account 5527 1090", "12 Main Street"), "5527 1090"), (("Water lien acct 40-2218-00", "508. Medicaid lien"), "40-2218-00")):
        check(f"an account over two lines: {rows[1]}", [v for v in page(*rows, args=()) if v.startswith("account:")], [f"account:{want}"])


def spain() -> None:
    """The closed list for papers of Spain."""
    def page(*rows, args: tuple[str, ...] = ()):
        return finds(save("spain.pdf", pages(lines(*((30, 740 - 14 * i, r) for i, r in enumerate(rows))))), *args)["findings"]
    one, two, foreign = dni(43768122), dni(12345678), dni(1234567, "X")
    for row, want in ((f"DNI {one}", f"national_id:{one}:high"), (f"con DNI {one}, representado", f"national_id:{one}:high"), (f"NIF: {one}", f"national_id:{one}:high"), (f"NIE {foreign}", f"national_id:{foreign}:high"), (f"D.N.I. n.\u00ba 12.345.678-{two[-1]}", f"national_id:12.345.678-{two[-1]}:high"), ("DNI 43768122A", "national_id:43768122A:medium"), ("DNI: 43768122", "national_id:43768122:medium"),
                      (f"Seguridad Social: {affiliation(28, 12345678)}", f"national_id:{affiliation(28, 12345678)}:high"), (f"N.\u00ba de afiliaci\u00f3n: {affiliation(35, 1284477)}", f"national_id:{affiliation(35, 1284477)}:high"),
                      ("Tel\u00e9fono: 611 204 873", "phone:611 204 873:high"), ("Tel. 922 31 45 67", "phone:922 31 45 67:high"), ("M\u00f3vil 611204873", "phone:611204873:high"), ("Tel\u00e9fono de contacto de la familia: 611 204 873.", "phone:611 204 873:high"),
                      ("N.\u00ba de historia cl\u00ednica 551980", "mrn:551980:medium"), ("Historia cl\u00ednica n.\u00ba 551980", "mrn:551980:high"), ("Tarjeta sanitaria: CANR520423901017", "health_plan:CANR520423901017:high"), ("P\u00f3liza n.\u00ba HS-2291-0045", "account:HS-2291-0045:high"), ("El n\u00famero de la p\u00f3liza es 700-448219.", "account:700-448219:high")):
        check(f"Spain: {row}", [f"{f['type']}:{f['value']}:{f['sure']}" for f in page(row)], [want])
    for row in ("Tel\u00e9fono 1234", "La Seguridad Social pag\u00f3 1200 euros", "sie war nie 12345678 hier", f"part {one} in stock", "Appendix D. General Provisions"):
        check(f"Spain, nothing: {row}", page(row), [])
    lease = page("Los tel\u00e9fonos son 628 450 917, del arrendador, y 659 731 204, de la arrendataria, para los avisos.", "De una parte, D. Francisco Su\u00e1rez Medina, y de la otra D.\u00aa I\u00f1aki Go\u00f1i Etxeberria, por la vivienda.")
    check("both telephones of a sentence, and names after D.", [v for v in brief({"findings": lease}) if v.startswith("phone:")], ["phone:628 450 917", "phone:659 731 204"])
    check("names after D. and D.\u00aa", [w for w in ("Su\u00e1rez Medina", "Go\u00f1i Etxeberria") if not any(w in f["value"] and f["type"] == "name" and f["sure"] != "low" for f in lease)], [])
    # set to both sides of the page, with wide blanks
    path = save("spain-wide.pdf", pages(b"6 Tw " + lines((30, 740, "Los tel\\351fonos son 628 450 917, del arrendador, y 659 731 204, para los avisos."))))
    check("telephones in a line with wide blanks", [v for v in brief(finds(path)) if v.startswith("phone:")], ["phone:628 450 917", "phone:659 731 204"])
    path = save("spain-court.pdf", pages(lines((30, 740, f"DNI {one}"), (30, 720, "Tel. 611 204 873"))))
    check("a court keeps the last four figures", [(f["type"], f.get("keeps")) for f in finds(path, "--profile", "court")["findings"]], [("national_id", one[-4:])])
    check("by its other names", [[f["type"] for f in finds(path, "--types", t)["findings"]] for t in ("dni", "nif", "national_id", "phone")], [["national_id"]] * 3 + [["phone"]])


SPANISH = ("Informe de alta del paciente Marisol Vandermeer, que nació el 14 de marzo de 1962 y vive con su hija.", "La paciente acude a urgencias por fiebre de tres días, con tos y dolor en el costado derecho.", "Se inicia tratamiento y la fiebre cede a las pocas horas; camina por la planta sin ayuda desde ayer.",
           "Firman el doctor Zubizarreta y la doctora Etxeberria, del hospital de San Telmo, y recibe copia Goikoetxea.", "Debe volver a la consulta de Arrizabalaga en una semana para una nueva radiografía de control.")


def beyond_the_rules() -> None:
    """A page that is not in English, or has very many numbers and names in no find: `pii` says so, and `redact` by a profile ends with 6."""
    def redact(path, *args) -> tuple[int, str]:
        r = ran(["redact", str(path), *args, "-o", str(WORK / "beyond-out.pdf"), "--force"])
        return r.returncode, r.stderr.decode()
    spanish = save("beyond.pdf", pages(lines(*((30, 740 - 14 * i, r) for i, r in enumerate(SPANISH)))))
    found = finds(spanish, "--profile", "hipaa")
    check("another language", [(x["page"], x.get("beyond_rules")) for x in found["look"]], [(1, "language")])
    for args in (("--profile", "hipaa"), ("--types", "name,phone")):
        code, said = redact(spanish, *args)
        check(f"redact {args[0]} on it", (code, "page 1 has numbers and names that the rules do not know" in said, "--text-file" in said and "--strict" in said), (6, True, True))
    check("not with --strict", redact(spanish, "--profile", "hipaa", "--strict")[0], 0)
    names = WORK / "beyond-names.txt"
    names.write_text("Marisol Vandermeer\n", encoding="utf-8")
    check("and not by a list", redact(spanish, "--text-file", str(names))[0], 0)
    english = save("beyond-not.pdf", pages(lines((30, 740, "Patient Marisol Vandermeer, born on March 14, 1962, lives with her daughter and came to the hospital."), (30, 726, "She had a fever for three days, with a cough and pain in the right side of the chest, and was given"), (30, 712, "medicine by vein. Doctor Zubizarreta and Doctor Etxeberria of Quillfeather signed, and Goikoetxea and"), (30, 698, "Arrizabalaga have a copy. She has to come back in a week for another picture of the chest."))))
    check("a page in English", ([x.get("beyond_rules") for x in finds(english, "--profile", "hipaa")["look"]], redact(english, "--profile", "hipaa")[0]), ([None], 0))
    roster = save("beyond-roster.pdf", pages(lines((30, 740, "STAFF ROSTER"), (30, 726, "SSN 219-09-9998"), *((30 + 180 * (i % 3), 700 - 14 * (i // 3), f"VEXMOOR{chr(65 + i)} QUILLON") for i in range(12)))))
    check("a list of strange names in English", [x.get("beyond_rules") for x in finds(roster, "--profile", "hipaa")["look"]], [None])
    register = save("beyond-register.pdf", pages(lines((30, 755, "SSN: 219-09-9998"), *((30, 740 - 14 * i, f"VEXMOOR{chr(65 + i)} {w} QUILLON et al fka TALMOOR{chr(65 + i)}") for i, w in enumerate(["van der", "von", "de la", "ter", "bin", "van", "del", "al"] * 3)))))
    check("a register that repeats small words of names", [x.get("beyond_rules") for x in finds(register, "--profile", "hipaa")["look"]], [None])
    many = save("beyond-many.pdf", pages(lines((30, 755, "Patient Name: Marisol Vandermeer"), (300, 755, "SSN: 219-09-9998"), (30, 742, "DOB: 03/14/1962"), *((30 + 95 * (i % 6), 720 - 14 * (i // 6), f"Q{chr(65 + i % 26)}{7731904 + 37 * i}-{i % 7}") for i in range(210)))))
    check("very many numbers", ([x.get("beyond_rules") for x in finds(many, "--profile", "court", "--sure", "high")["look"]], redact(many, "--types", "ssn")[0]), (["many"], 6))


# 4,500 patients on one page: more dates, days, cells and pieces than were compared once
rows = 4500
surnames = "Johnson Davis Garcia Wilson Moore Taylor Lopez Rodriguez Martinez Hernandez Gonzalez Perez Sanchez Ramirez Torres".split()
given = "Robert Linda James Patricia Michael Susan Karen Nancy Betty Helen Sandra Donna Carol".split()
born = [f"{1 + i % 12:02d}/{1 + i % 28:02d}/{1940 + i % 60}" for i in range(rows)]


def said(path, *args) -> tuple[int, str]:
    r = ran(["pii", str(path), "--json", *args], seconds=120)
    return r.returncode, r.stderr.decode()


def crowded(words: list[str], step: float = 0.01) -> bytes:
    return b"BT /F1 %.3f Tf 30 700 Td %.3f TL " % (step, 2 * step) + b" ".join(b"(%s) '" % w.encode() for w in words) + b" ET"


def limits() -> None:
    """No limit ends a rule in silence. What a long table can reach has none any more, and the rest is said with the page."""
    high = 10 * rows + 100
    cells = [(30, high - 30, "Name"), (200, high - 30, "Date of birth"), (330, high - 30, "Telephone"), (460, high - 30, "Member No")]
    for i in range(rows):
        cells += [(30, high - 45 - 10 * i, f"{surnames[i % 15]}, {given[i % 13]}"), (200, high - 45 - 10 * i, born[i]), (330, high - 45 - 10 * i, f"(217) 555-01{i % 100:02d}"), (460, high - 45 - 10 * i, f"W88{1000000 + 7 * i}")]
    path = save("limits-table.pdf", pages(lines(*cells), page=b"/MediaBox [0 0 612 %d]" % high))
    start = spent()
    found = finds(path)["findings"]
    kinds = collections.Counter(f["type"] for f in found)
    check("a table of 4,500 patients on one page", ([k for k in ("name", "birth_date", "phone", "health_plan") if kinds[k] < rows], spent() - start < 20, said(path)[0]), ([], True, 0))
    # the same without heads: dates beside names are told by the column alone
    path = save("limits-dates.pdf", pages(lines(*(c for c in cells[4:] if c[0] < 330)), page=b"/MediaBox [0 0 612 %d]" % high))
    kinds = collections.Counter(f["type"] for f in finds(path)["findings"])
    check("and without heads", kinds["birth_date"] + kinds["date"] >= rows, True)


def limits_said() -> None:
    # more letters on a page than are compared, more pieces in a row, a long listing, and more fields. The
    # memory for a file is tried in src/pii_tests.blood: a file that fills it has eight thousand pages
    plain = lines((30, 740, "Nothing is here."))
    letters = save("limits-letters.pdf", pages(plain, crowded(["the quick brown fox jumps over the lazy dog " * 200] * 70)))
    row = save("limits-row.pdf", pages(b"BT /F1 6 Tf " + b" ".join(b"1 0 0 1 %d 700 Tm (Ro) Tj" % (30 + 20 * i) for i in range(700)) + b" ET", page=b"/MediaBox [0 0 15000 792]"))
    listing = save("limits-listing.pdf", pages(crowded(["Name;SSN;DOB"] + [f"{surnames[i % 15]}, {given[i % 13]};219-09-{1000 + i % 9000};{born[i % rows]}" for i in range(6000)], 0.03)))
    for name, path, want in (("letters", letters, "page 2 has more text, cells or lines than are compared"), ("a row", row, "page 1 has more text, cells or lines than are compared")):
        start = spent()
        code, words = said(path)
        check(f"said: {name}", (code, want in words, words.count("than are compared"), spent() - start < 20), (6, True, 1, True))
    kinds = collections.Counter(f["type"] for f in finds(listing)["findings"])
    check("a listing of 6,000 lines is read to its end", (kinds["ssn"], kinds["birth_date"] + kinds["date"], said(listing)[0]), (6000, 6000, 0))
    for args in (("--profile", "hipaa"), ("--types", "ssn"), ("--strict", "--profile", "all")):
        r = ran(["redact", str(row), *args, "-o", str(WORK / "limits-out.pdf"), "--force"], seconds=120)
        check(f"redact {args[0]} and a limit", (r.returncode, b"page 1 has more text" in r.stderr), (6, True))


def limits_of_fields() -> None:
    fields = save("limits-fields.pdf", pages(b"", extra=b"/AcroForm << /Fields [4 0 R] >>", more=[b"<< /FT /Tx /T (list) /Kids [%s] >>" % b" ".join(b"%d 0 R" % (5 + i) for i in range(200_100))] + [b"<< /Parent 4 0 R /T (SSN) /V (219-09-%04d) /Subtype /Widget /Rect [1 1 9 9] /P 3 0 R >>" % (1000 + i % 9000) for i in range(200_100)], page=b"/Annots [%s]" % b" ".join(b"%d 0 R" % (5 + i) for i in range(200_100))))
    check("two hundred thousand fields", (said(fields)[0], "limit" in said(fields)[1]), (6, True))


def speakers() -> None:
    """Names that the form of a line tells: in chats and transcripts, in rosters, over the lines of a passport, and behind numbered labels."""
    def page(name: str, *rows):
        return [v for v in brief(finds(save(f"{name}.pdf", pages(lines(*((30, 740 - 14 * i, t) for i, t in enumerate(rows))))))) if v.startswith(("name:", "minor:"))]
    chat = page("chat", "[11/02/26, 10:19:38] Quillon Vexmoor: hi, this is quillon vexmoor", "[11/02/26, 11:11:20] Brisa: hello", "[11/02/26, 12:50:34] Quillon Vexmoor: yes", "[11/02/26, 13:17:23] Ottavian Zedwick: fine")
    check("who speaks in a chat", [chat.count(f"name:{n}") for n in ("Quillon Vexmoor", "Brisa", "Ottavian Zedwick")], [2, 1, 1])
    check("with a dash behind the time", page("chat2", "11/02/26, 10:19 AM - Quillon Vexmoor: hi", "11/02/26, 10:20 AM - Brisa: hello", "11/02/26, 10:22 AM - Quillon Vexmoor: yes"), ["name:Quillon Vexmoor", "name:Brisa", "name:Quillon Vexmoor"])
    check("what a system says at a time", page("log", "11/02/26, 10:19:01 Warning: disk full", "11/02/26, 10:20:01 Notice: disk empty", "11/02/26, 10:21:01 System Error: disk gone", "11/02/26, 10:22:01 Backup Complete: yes"), [])
    check("a hearing", [v for v in page("hearing", "THE WITNESS: I did.", "THE COURT: Sustained.", "Q. Did you?", "A. Yes.", "THE WITNESS: No.", "THE COURT: Go on.", "THE WITNESS: No.", "THE COURT: Good.") if "WITNESS" in v or "COURT" in v], [])
    check("minutes", page("minutes", "Mary Johnson: I move to adjourn.", "Robert Davis: Second.", "Mary Johnson: All in favor.", "Mary Johnson: Done.").count("name:Mary Johnson"), 3)
    check("a roster in two lines", page("roster", "Resident Room", "VEXMOOR 12A", "Quillon DOB 03/14/1961", "TALMOOR 12B", "Brisa DOB 09/02/1970"), ["name:VEXMOOR", "name:Quillon", "name:TALMOOR", "name:Brisa"])
    check("the bearer of a passport", page("bearer", "Surname", "VEXMOOR", "P<USAVEXMOOR<<QUILLON<ANSELM<<<<<<<<<<<<<<<<", "Given names", "X448129007USA6103144M3101015<<<<<<<<<<<<<<04", "QUILLON ANSELM"), ["name:VEXMOOR", "name:QUILLON ANSELM"])
    for label in ("Parent/Guardian 2", "Patient 2", "Witness #3", "Emergency contact 2"):
        check(f"{label} and a name", brief(finds(save("second.pdf", pages(lines((30, 740, label), (200, 740, "Ottavian Zedwick"), (30, 700, "The rest of the page is plain."))))))[:1], ["name:Ottavian Zedwick"])


def finish() -> None:
    """After each group: on every page that it made and that has three finds of a person: each day and each number of five figures and more
    stands in the list with --sure low."""
    form = re.compile(r"(?<![\w.$,])(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|[A-Z]{0,4}\d[\d-]{4,}[A-Z]{0,2})(?![\w%]|[.,]\d)")
    lost, missed = [], []
    for path in sorted(WORK.glob("*.pdf")):
        # "OWNER-TAXID 270-278" says where a field stands in its record
        if path.name == "fields-listed.pdf":
            continue
        out = ran(["pii", str(path), "--json", "--show", "--sure", "low"]).stdout.decode()
        if not out.startswith("{"):
            continue
        found = json.loads(out)["findings"]
        strict = json.loads(ran(["pii", str(path), "--json", "--show", "--strict"]).stdout.decode())["findings"]
        for page in {f["page"] for f in found if f["page"]}:
            own = [f for f in found if f["page"] == page]
            if sum(f["sure"] != "low" and f["type"] in ("ssn", "birth_date", "mrn", "health_plan", "driver_license", "medicaid", "medicare") for f in own) < 3:
                continue
            hard = " ".join("".join(c for c in f["value"] if c.isalnum()) for f in strict if f["page"] == page)
            missed += [(path.name, f["value"]) for f in own if f["in"] == "page" and "".join(c for c in f["value"] if c.isalnum()) not in hard]
            letters = " ".join("".join(c for c in f["value"] if c.isalnum()) for f in own)
            text = ran(["text", str(path), "--pages", str(page)]).stdout.decode()
            lost += [(path.name, v) for v in form.findall(text) if sum(c.isdigit() for c in v) >= 5 and "".join(c for c in v if c.isdigit()) not in letters and "".join(c for c in v if c.isalnum()) not in letters]
    check("nothing is thrown away without a word", lost, [])
    check("what is listed is listed with --strict too", missed, [])


def documents() -> None:
    """Pages as people have them, and text that does not run level."""
    def page(name: str, *rows, **kw):
        return brief(finds(save(f"{name}.pdf", pages(lines(*rows), **kw))))
    ssn = "ssn:219-09-9998"
    check("W-2", page("w2", (30, 750, "a Employee's social security number"), (60, 738, "219-09-9998"), (30, 720, "b Employer identification number (EIN)"), (60, 708, "12-3456789"), (30, 690, "e Employee's first name and initial"), (230, 690, "Last name"), (400, 690, "Suff."), (60, 678, "Marisol Q"), (240, 678, "Vandermeer"), (30, 650, "f Employee's address and ZIP code"), (60, 638, "4100 Orchard Park Road"), (60, 626, "Springfield, IL 62704")),
          [ssn, "ein:12-3456789", "name:Marisol Q", "name:Vandermeer", "address:4100 Orchard Park Road Springfield, IL 62704"])
    check("1099", page("f1099", (30, 750, "PAYER'S TIN"), (200, 750, "RECIPIENT'S TIN"), (30, 738, "12-3456789"), (200, 738, "219-09-9998"), (30, 700, "RECIPIENT'S name"), (30, 688, "Marisol Vandermeer"), (30, 660, "Street address (including apt. no.)"), (30, 648, "4100 Orchard Park Road Apt 12")),
          ["ein:12-3456789", ssn, "name:Marisol Vandermeer", "address:4100 Orchard Park Road Apt 12"])
    check("caption of a case", page("caption", (60, 700, "JANE ROE,"), (120, 685, "Plaintiff,"), (60, 670, "v."), (60, 655, "ACME TOOLS, INC. and JOHN Q. DOE,"), (120, 640, "Defendants."), (60, 600, "Jane Roe says that Doe struck her. Roe seeks relief.")),
          ["name:JANE ROE", "name:JOHN Q. DOE", "name:Jane Roe", "name:Doe", "name:Roe"])
    check("police report", page("police", (30, 700, "VICTIM: ROE, JANE MARIE   DOB: 01/02/1962   SEX: F"), (30, 680, "SUSPECT: DOE, JOHN    PHONE: 217/555-0134   PLATE: IL AB 12345")),
          ["name:ROE, JANE MARIE", "birth_date:01/02/1962", "name:DOE, JOHN", "phone:217/555-0134", "plate:IL AB 12345"])
    check("statement", page("statement", (30, 700, "MARISOL VANDERMEER"), (30, 688, "4100 ORCHARD PARK RD"), (30, 676, "SPRINGFIELD IL 62704-1234"), (350, 688, "Primary Account: 0000 1234 5678 9010")),
          ["name:MARISOL VANDERMEER", "address:4100 ORCHARD PARK RD SPRINGFIELD IL 62704-1234", "account:0000 1234 5678 9010"])
    check("resume", page("resume", (200, 740, "Marisol Vandermeer"), (120, 725, "(217) 555-0134 | mvandermeer@example.com")), ["name:Marisol Vandermeer", "phone:(217) 555-0134", "email:mvandermeer@example.com"])
    passport = "P<USAVANDERMEER<<MARISOL<<<<<<<<<<<<<<<<<<<<\n1234567897USA3103146F3101012<<<<<<<<<<<<<<<0".split("\n")
    check("passport", page("passport", (30, 700, "Passport No."), (30, 688, "123456789"), (30, 100, passport[0]), (30, 88, passport[1])), ["passport:123456789", "mrz:" + " ".join(passport)])
    check("turned page", page("turned", (30, 750, "SSN: 219-09-9998"), page=b"/Rotate 90"), [ssn])
    for name, matrix in (("up", b"0 1 -1 0 100 100"), ("upside down", b"-1 0 0 -1 400 400"), ("slanted", b".7 .7 -.7 .7 100 100")):
        path = save("way.pdf", pages(b"BT /F1 10 Tf " + matrix + b" Tm (SSN: 219-09-9998 and more) Tj ET"))
        found = finds(path)
        check(name, brief(found), [ssn])
        check(f"boxes, {name}", [letters_in(path, f, "boxes").strip() for f in found["findings"]], ["219-09-9998"])
    asked = (("SSN 219-09-9998", ssn), ("Call (217) 555-0134 now", "phone:(217) 555-0134"), ("Write to jane@example.org now", "email:jane@example.org"), ("born 03/14/1961 in Boston", "birth_date:03/14/1961"), ("Dear Marisol Vandermeer and others", "name:Marisol Vandermeer"), ("MRN 44172209 of today", "mrn:44172209"))
    for angle in (20, 55, 67.5, 72.5, 80, 82.5, 87, 100, 125, 200, 260, 277.5, 300, 340):
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        for room in (0, 2):
            shown = b"".join(b"BT /F1 10 Tf %d Tc %.5f %.5f %.5f %.5f %.2f %.2f Tm (%s) Tj ET\n" % (room, cos, sin, -sin, cos, 306 - 120 * cos + 40 * (k - 2.5) * sin, 396 - 120 * sin - 40 * (k - 2.5) * cos, text.replace("(", "\\(").replace(")", "\\)").encode()) for k, (text, _) in enumerate(asked))
            check(f"at {angle} degrees, {room} points between the letters", sorted(brief(finds(save("lean.pdf", pages(shown))))), sorted(value for _, value in asked))
    check("letters far apart", brief(finds(save("apart.pdf", pages(b"6 Tc " + lines((30, 700, "SSN: 219-09-9998"), (30, 680, "Patient Name: Jane Roe")))))), [ssn, "name:Jane Roe"])
    hidden = finds(save("cropped.pdf", pages(lines((30, 750, "SSN: 219-09-9998"), (30, 500, "What the page shows")), page=b"/CropBox [0 0 612 600]")))
    check("outside the page", [(f["value"], f.get("unseen")) for f in hidden["findings"]], [("219-09-9998", True)])
    fields = [b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (%s) /TU (%s) /V (%s) /DA (/F1 10 Tf) /Rect [%d 600 %d 620] >>" % (t, tu, v, x, x + 60) for t, tu, v, x in (
        (b"a", b"Social Security Number. Enter first three digits.", b"219", 30), (b"b", b"Social Security Number. Enter middle two digits.", b"09", 120), (b"c", b"Social Security Number. Enter last four digits.", b"9998", 200), (b"d", b"Enter the name of the first inventor", b"Marisol Vandermeer", 300))]
    path = save("fields.pdf", pages(b"", extra=b"/AcroForm << /Fields [4 0 R 5 0 R 6 0 R 7 0 R] >>", more=fields, page=b"/Annots [4 0 R 5 0 R 6 0 R 7 0 R]"))
    check("a number over three fields", [b["type"] + ":" + b["value"] for b in finds(path)["findings"] if b["in"] == "field"], ["ssn:219", "ssn:09", "ssn:9998", "name:Marisol Vandermeer"])


def every_case_ends() -> None:
    """Whatever stands in a file, such as text at places that are no numbers, the search comes to an end."""
    def one(path: pathlib.Path):
        try:
            return subprocess.run([BIN, "pii", "--sure", "low", "--strict", "--json", str(path)], capture_output=True, timeout=30).returncode in (0, 4, 5, 6)
        except subprocess.TimeoutExpired:
            return False
    files = sorted((ROOT / "tests" / "cases").glob("*.pdf"))
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        check("every case ends", [f.name for f, fine in zip(files, pool.map(one, files)) if not fine], [])


if __name__ == "__main__":
    # the longest first
    groups = sorted((every_case_ends, layouts, profiles, elsewhere, names, documents, tables, looks, columns, halves, sentences, again, output, guesses, dumps, rows_and_boxes, exports_and_heads, types, refused, small_letters, strict, long_words, long_words_2, long_words_3, long_lists, ordinary_papers, spain, beyond_the_rules, limits, limits_said, limits_of_fields, speakers), key=lambda g: g.__name__ not in LONG)
    sys.exit(main("pii_test", "pii", [g.__name__ for g in groups]))
