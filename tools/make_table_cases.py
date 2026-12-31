"""Writes the small PDFs of tests/cases/A*.pdf, which cases.py checks for the default table finder.

Text is set in Courier 10, six points a character, so that every position can be read off this file.
"""

import pathlib

OUT = pathlib.Path(__file__).resolve().parent.parent / "tests" / "cases"


class Page:
    def __init__(self) -> None:
        self.ops: list[str] = []
        self.wide = 612

    def text(self, x: float, y: float, s: str, size: int = 10) -> None:
        s = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").replace("\u2022", "\\267")
        self.ops.append(f"BT /F1 {size} Tf {x} {y} Td ({s}) Tj ET")

    def right(self, x: float, y: float, s: str) -> None:
        self.text(x - 6 * len(s), y, s)

    def rule(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.ops.append(f"{x0} {y0} m {x1} {y1} l S")

    def shade(self, x: float, y: float, w: float, h: float) -> None:
        self.ops.append(f"0.9 0.9 1 rg {x} {y} {w} {h} re f 0 g")


def write(name: str, *pages: Page) -> None:
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
    ]
    for i, page in enumerate(pages):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page.wide} 792] /Contents {5 + 2 * i} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>"
        )
        body = "\n".join(page.ops)
        objects.append(f"<< /Length {len(body)} >>\nstream\n{body}\nendstream")
    data = b"%PDF-1.7\n"
    offsets = []
    for n, o in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{n} 0 obj\n{o}\nendobj\n".encode("latin-1")
    start = len(data)
    data += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    data += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    data += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    (OUT / f"{name}.pdf").write_bytes(data)


def statement() -> None:
    """Figures without rules: leaders, currency signs apart, a wrapped label, a title of a group."""
    p = Page()
    p.text(358, 700, "Year ended June 30,")
    p.right(380, 685, "2024")
    p.right(480, 685, "2023")
    rows = [
        ("Revenue:", "", ""),
        ("Products ..............", "1,200", "1,100"),
        ("Services ..............", "300", "250"),
        ("Income before taxes and other", "", ""),
        ("  charges .............", "(40)", "75"),
    ]
    y = 665
    for label, a, b in rows:
        p.text(72, y, label)
        if a:
            p.right(380, y, a)
            p.right(480, y, b)
        y -= 12
    p.text(72, y, "Total")
    p.text(326, y, "$")
    p.right(380, y, "1,460")
    p.text(426, y, "$")
    p.right(480, y, "1,425")
    write("A1-statement", p)


def headings() -> None:
    """Rules across the page and under groups of headings only."""
    p = Page()
    p.rule(72, 700, 500, 700)
    p.text(230, 688, "Men")
    p.text(400, 688, "Women")
    p.rule(180, 684, 310, 684)
    p.rule(350, 684, 480, 684)
    p.text(72, 672, "Age")
    for x, s in ((230, "Number"), (310, "Share"), (400, "Number"), (480, "Share")):
        p.right(x, 672, s)
    p.rule(72, 667, 500, 667)
    for y, row in ((655, ("0-14", "120", "30.0", "118", "29.1")), (643, ("15-64", "210", "52.5", "215", "53.1")), (631, ("65+", "70", "17.5", "72", "17.8"))):
        p.text(72, y, row[0])
        for x, s in zip((230, 310, 400, 480), row[1:]):
            p.right(x, y, s)
    p.rule(72, 626, 500, 626)
    write("A2-headings", p)


def invoice() -> None:
    """A description of several lines, and totals that stand apart."""
    p = Page()
    p.shade(72, 696, 440, 16)
    for x, s in ((76, "Item"), (360, "Qty"), (440, "Price"), (508, "Amount")):
        if x == 76:
            p.text(x, 700, s)
        else:
            p.right(x, 700, s)
    y = 680
    for name, more, qty, price, amount in (("Router", ["with two aerials"], "2", "40.00", "80.00"), ("Cable", [], "10", "1.50", "15.00"), ("Support", [], "1", "99.00", "99.00")):
        p.text(76, y, name)
        p.right(360, y, qty)
        p.right(440, y, price)
        p.right(508, y, amount)
        y -= 12
        for line in more:
            p.text(76, y, line)
            y -= 12
        y -= 6
    y -= 14
    p.text(380, y, "Total")
    p.right(508, y, "194.00")
    write("A3-invoice", p)


def lists() -> None:
    """What lines up without being a table: contents, a numbered list, bullets."""
    p = Page()
    for y, (a, b) in zip(range(700, 600, -14), (("Preface", "1"), ("Methods", "3"), ("Results", "12"), ("Discussion", "20"), ("Notes", "31"), ("Index", "40"))):
        p.text(72, y, a + " " + "." * 20)
        p.right(400, y, b)
    for y, (a, b) in zip(range(560, 500, -14), (("1.", "Open the lid."), ("2.", "Pour the water."), ("3.", "Close the lid."), ("4.", "Wait."))):
        p.text(72, y, a)
        p.text(110, y, b)
    for y, b in zip(range(460, 400, -14), ("red paint", "blue paint", "a brush")):
        p.text(72, y, "*")
        p.text(110, y, b)
    write("A4-lists", p)


LEFT = ["The first column holds a text that", "fills its lines, so that the word", "which starts a line would not have", "fitted at the end of the one above", "it, and a reader goes down it."]
RIGHT = ["The second column stands beside the", "first and is read after it, for the", "gap between them runs from the top", "to the bottom of the page and there", "is nothing that ties their lines."]


def prose() -> None:
    """Two columns of text between two rules are not a table."""
    p = Page()
    p.rule(72, 720, 540, 720)
    for i in range(10):
        p.text(72, 700 - 12 * i, LEFT[i % 5])
        p.text(320, 700 - 12 * i, RIGHT[i % 5])
    p.rule(72, 570, 540, 570)
    write("A5-prose", p)


def group_rules() -> None:
    """A grid ruled only around its heading and its body."""
    p = Page()
    for y in (700, 684, 620):
        p.rule(72, y, 372, y)
    for x in (72, 172, 272, 372):
        p.rule(x, 700, x, 620)
    for y, row in ((688, ("Port", "Ships", "Tons")), (670, ("Vigo", "12", "340")), (655, ("Bilbao", "31", "980")), (640, ("Gijon", "7", "150")), (625, ("Cadiz", "15", "410"))):
        for x, s in zip((76, 176, 276), row):
            p.text(x, y, s)
    write("A6-group-rules", p)


def turned() -> None:
    """The same grid on a page to be held sideways."""
    p = Page()
    p.ops.append("0 1 -1 0 500 100 cm")
    p.rule(0, 200, 300, 200)
    p.rule(0, 184, 300, 184)
    p.rule(0, 130, 300, 130)
    for y, row in ((188, ("Port", "Ships", "Tons")), (170, ("Vigo", "12", "340")), (155, ("Bilbao", "31", "980")), (140, ("Gijon", "7", "150"))):
        p.text(4, y, row[0])
        p.right(180, y, row[1])
        p.right(290, y, row[2])
    write("A7-turned", p)


def two_pages() -> None:
    pages = []
    for n, rows in enumerate(([("Ann", "10"), ("Bob", "20"), ("Cyd", "35")], [("Dan", "41"), ("Eve", "57"), ("Fay", "60")])):
        p = Page()
        p.text(72, 750, "Members and points")
        top = 100 if n == 0 else 700
        for x in (72, 200, 300):
            p.rule(x, top, x, top - 45)
        for i in range(4):
            p.rule(72, top - 15 * i, 300, top - 15 * i)
        for i, (a, b) in enumerate(rows):
            p.text(76, top - 12 - 15 * i, a)
            p.right(290, top - 12 - 15 * i, b)
        p.text(300, 30, str(n + 1))
        pages.append(p)
    write("A8-two-pages", *pages)


def separate() -> None:
    """Two tables with the same columns, parted by a sentence."""
    p = Page()
    y = 700
    for part in (("Paid in 2023 by each of the towns:", (("Lugo", "10", "12"), ("Soria", "14", "9"), ("Teruel", "3", "5"))), ("Paid in 2024 by each of the towns:", (("Lugo", "11", "13"), ("Soria", "15", "8"), ("Teruel", "4", "6")))):
        p.text(72, y, part[0])
        y -= 16
        for a, b, c in part[1]:
            p.text(72, y, a)
            p.right(200, y, b)
            p.right(260, y, c)
            y -= 12
        y -= 4
    write("A9-separate", p)


def one_column() -> None:
    """Several texts on a line of a region with one column; this once read past its only column."""
    p = Page()
    p.text(192, 704, "question:  Rents are low.  true, false, or both?")
    p.text(192, 692, "answer:")
    p.rule(72, 687, 540, 687)
    p.text(72, 674, "Target completion")
    p.text(192, 674, "false")
    write("A10-one-column", p)


def boxed_headings() -> None:
    """A ruled heading with a line of its own for each column, and a corner that no rule closes."""
    p = Page()
    p.rule(172, 720, 412, 720)
    p.rule(172, 720, 172, 600)
    p.rule(412, 720, 412, 600)
    p.text(82, 704, "Income")
    p.text(222, 708, "Number of children")
    for i, n in enumerate(("0", "1", "2", "3")):
        p.text(199 + 60 * i, 692, n)
    p.rule(72, 684, 412, 684)
    p.rule(72, 684, 72, 600)
    for i, row in enumerate((("$100", "85", "442", "731", "823"), ("$200", "81", "443", "732", "824"), ("$300", "78", "444", "733", "825"), ("$400", "74", "445", "734", "826"))):
        y = 670 - 18 * i
        p.text(82, y, row[0])
        for k, v in enumerate(row[1:]):
            p.right(214 + 60 * k, y, v)
    p.rule(72, 600, 412, 600)
    write("A11-boxed-headings", p)


def pairs() -> None:
    """Two headings a space apart, each over its own column of figures."""
    p = Page()
    p.rule(72, 716, 420, 716)
    p.text(76, 704, "Model")
    p.text(200, 704, "First")
    p.text(320, 704, "Second")
    p.text(191, 690, "MSE MAE")
    p.text(311, 690, "MSE MAE")
    p.rule(72, 685, 420, 685)
    for i, row in enumerate((("24", ".09", ".24", ".10", ".25"), ("48", ".15", ".31", ".16", ".32"), ("96", ".18", ".34", ".20", ".37"))):
        y = 672 - 14 * i
        for x, v in zip((76, 191, 215, 311, 335), row):
            p.text(x, y, v)
    p.rule(72, 638, 420, 638)
    write("A12-pairs", p)


def parts() -> None:
    """A statement ruled in two parts, cut at the title of its second group."""
    p = Page()
    y = 700
    for part in ((("", "2024", "2023"), ("Sales", "98", "91"), ("Services", "22", "19"), ("Gross margin", "40", "38")), "Expenses:", (("Research", "7", "6"), ("Rent", "6", "5"), ("Total", "13", "11"))):
        if isinstance(part, str):
            p.text(76, y - 12, part)
            y -= 16
            continue
        for x in (72, 200, 260, 320):
            p.rule(x, y, x, y - 16 * len(part))
        for i in range(len(part) + 1):
            p.rule(72, y - 16 * i, 320, y - 16 * i)
        for a, b, c in part:
            p.text(76, y - 12, a)
            p.right(250, y - 12, b)
            p.right(310, y - 12, c)
            y -= 16
    write("A13-parts", p)


def tariff() -> None:
    """Items set apart inside one ruled cell, their prices of several lines at mid-height."""
    p = Page()
    for x in (72, 320, 520):
        p.rule(x, 720, x, 560)
    for y in (720, 700, 580, 560):
        p.rule(72, y, 520, y)
    p.text(80, 706, "Service")
    p.text(330, 706, "Fee")
    p.text(80, 686, "1. Statements")
    p.text(92, 662, "Up to six months")
    p.text(330, 668, "0.02 for each entry,")
    p.text(330, 656, "7.50 at least")
    p.text(92, 630, "Up to one year")
    p.text(330, 636, "0.02 for each entry,")
    p.text(330, 624, "10.00 at least")
    p.text(92, 598, "Older ones")
    p.text(330, 604, "0.03 for each entry,")
    p.text(330, 592, "15.00 at least")
    p.text(80, 566, "2. Cards")
    p.text(330, 566, "20.00")
    write("A14-tariff", p)


def repeated() -> None:
    """The headings come again under the title of another part: two tables."""
    p = Page()
    y = 700
    for title, rows in (("Markets", (("Friday", "50.00", "52.00"), ("Saturday", "57.00", "59.00"))), ("Gardens", (("Key", "23.30", "24.50"), ("Water", "17.00", "17.90")))):
        for x, t in zip((72, 250, 350), (title, "Last year", "This year")):
            p.text(x, y, t)
        for a, b, c in rows:
            y -= 14
            p.text(72, y, a)
            p.text(250, y, b)
            p.text(350, y, c)
            p.rule(72, y - 4, 420, y - 4)
        y -= 14
    write("A15-repeated", p)


def order_form() -> None:
    """A blank form, and a table beyond the edge of the page that nobody sees."""
    p = Page()
    for i in range(4):
        p.rule(72, 700 - 20 * i, 372, 700 - 20 * i)
    for x in (72, 172, 272, 372):
        p.rule(x, 700, x, 640)
    for x, t in ((76, "Item"), (176, "Quantity"), (276, "Price")):
        p.text(x, 686, t)
    for i, row in enumerate((("Hidden", "1", "2"), ("Rows", "3", "4"), ("Here", "5", "6"))):
        for x, t in zip((72, 200, 300), row):
            p.text(x, -100 - 14 * i, t)
    write("A16-order-form", p)


def side_bar() -> None:
    """A letter beside a shaded bar of names, on a page that is painted from edge to edge."""
    p = Page()
    p.shade(0, 0, 440, 792)
    p.shade(440, 0, 172, 792)
    y = 700
    names = iter(("PRESIDENT", "ANN LEE", "", "TRUSTEES", "BOB HILL", "CYD MOON", "DAN FORD", "", "CLERK", "EVE KING", "", "Meetings are", "held the first", "Thursday of", "the month", "", "Office hours", "Monday to", "Friday"))
    for part in range(5):
        for k in range(4 + part % 2):
            p.text(50, y, ("We are glad to tell you that the bridge will be open again in", "the spring, and that the works in the park went on all winter", "without a day of rest for those who had to do them in the snow")[k % 3])
            name = next(names, "")
            if name:
                p.text(526 - 3 * len(name), y - 5, name)
            y -= 13
        y -= 13
    write("A17-side-bar", p)


def framed_list() -> None:
    """The items of one list, set in two columns inside a frame."""
    p = Page()
    p.rule(60, 720, 480, 720)
    p.rule(60, 520, 480, 520)
    p.rule(60, 720, 60, 520)
    p.rule(480, 720, 480, 520)
    words = "Attempt Amphibian Aim Not To Scorch Nonsense Crocodiles Game Educated Wolf Mangers Tug Den Conger Negative Oath Gamble Own City Dish How Legal Traders Tongue Close Allow Scraps".split()
    for i, w in enumerate(words):
        p.text(70 + 210 * (i // 14), 704 - 13 * (i % 14), f"{i + 1}. {w}")
    write("A18-framed-list", p)


def frame(p: Page, xs: tuple, ys: tuple) -> None:
    for x in xs:
        p.rule(x, ys[0], x, ys[-1])
    for y in ys:
        p.rule(xs[0], y, xs[-1], y)


def rows(p: Page, xs: tuple, top: float, step: float, lines: list) -> None:
    for i, line in enumerate(lines):
        for x, t in zip(xs, line):
            if t:
                p.text(x, top - step * i, t)


def plain() -> None:
    """Plain tables that were missed or cut wrongly, one a page."""
    # a figure and what stands in brackets after it, little more than a space apart
    brackets = Page()
    for y in (716, 696, 640):
        brackets.rule(72, y, 420, y)
    rows(brackets, (72, 200, 320), 702, 0, [("Group", "Cases", "Ratio")])
    rows(brackets, (72, 200, 320), 682, 14, [("Never", "76", "2.01"), ("Once", "28", "1.13"), ("Often", "34", "3.63")])
    rows(brackets, (72, 218.6, 350.6), 682, 14, [("", "(48.5)", "[1.28,"), ("", "(16.1)", "[0.62,"), ("", "(14.0)", "[1.82,")])
    rows(brackets, (72, 218.6, 393.2), 682, 14, [("", "", "3.15]"), ("", "", "2.07]"), ("", "", "7.24]")])
    # cells whose outer sides are not drawn, one of them with a text of three lines under a rule of its own
    sided = Page()
    for y in (720, 700, 610, 590):
        sided.rule(72, y, 420, y)
    for y in (680, 634):
        sided.rule(180, y, 420, y)
    sided.rule(180, 720, 180, 590)
    rows(sided, (76, 184), 706, 0, [("Country", "Kinds")])
    rows(sided, (76, 184), 686, 0, [("India", "Bombai")])
    rows(sided, (184,), 668, 12, [("Early large red, early Bedana,",), ("late large red, rose scented,",), ("Gulabi and Dehra Dun",)])
    rows(sided, (184,), 618, 0, [("Local ones",)])
    rows(sided, (76, 184), 596, 0, [("Nepal", "Raja Saheb")])
    # rows with a number each within one drawn row, among bullets
    numbered = Page()
    frame(numbered, (72, 110, 420), (720, 700, 680, 660, 640, 580, 560, 540))
    rows(numbered, (80, 116), 706, 20, [("No", "Item"), ("1", "Tie rod"), ("2", "Flywheel"), ("3", "Liner")])
    rows(numbered, (116,), 628, 0, [("Plans of the engine:",)])
    rows(numbered, (80, 116, 130), 614, 14, [("4", "\u2022", "Fuel"), ("5", "\u2022", "Oil"), ("6", "\u2022", "Water")])
    rows(numbered, (80, 116), 566, 20, [("7", "Pump"), ("8", "Valve")])
    # what the figures count is no column of its own
    units = Page()
    frame(units, (72, 200, 300), (720, 700, 680, 660, 640))
    rows(units, (76, 210), 706, 20, [("Age", "Number"), ("27", "145"), ("28", "72"), ("29", "828")])
    rows(units, (100,), 686, 20, [("years",), ("years",), ("years",)])
    # the second line of the last row, under the rules
    last = Page()
    for y in (720, 696):
        last.rule(72, y, 420, y)
    rows(last, (72, 220, 340), 702, 0, [("Effect", "Many", "One")])
    rows(last, (72, 220, 340), 684, 24, [("Training", "6.98", "23.11"), ("Family", "5.82", "18.74"), ("Both", "16.33", "13.70")])
    rows(last, (208, 328), 673, 24, [("df = 1", "df = 1"), ("df = 1", "df = 1"), ("df = 2", "df = 2")])
    write("A24-plain", brackets, sided, numbered, units, last)


def no_tables() -> None:
    """What looks like a table and is none, one a page."""
    code = Page()
    frame(code, (72, 420), (720, 660))
    rows(code, (76, 100, 180), 706, 14, [("let", "add(a,", "b) {"), ("", "return a + b;"), ("}",)])
    code.text(76, 664, "log(add(3,")
    code.text(190, 664, "5));")
    titles = Page()
    rows(titles, (72, 130), 700, 24, [("2.3", "Parasites"), ("2.3.1", "Toxoplasma"), ("2.3.1.1", "History")])
    boxes = Page()
    for y in (700, 640):
        frame(boxes, (72, 192), (y, y - 24))
    boxes.rule(132, 676, 132, 640)
    boxes.text(82, 684, "TA > 16  mmol/L")
    boxes.text(82, 624, "Lactic   acid")
    marks = Page()
    frame(marks, tuple(range(72, 253, 30)), tuple(range(700, 519, -30)))
    for i in range(36):
        marks.text(84 + 30 * (i % 6), 681 - 30 * (i // 6), "*")
    bars = Page()
    frame(bars, tuple(range(72, 253, 20)), (700, 680, 660, 640))
    for x, y, t in ((94, 686, "83"), (134, 686, "81"), (74, 666, "57"), (114, 666, "66"), (154, 686, "73"), (174, 686, "78"), (214, 686, "72"), (234, 686, "84")):
        bars.text(x, y, t)
    write("A25-no-tables", code, titles, boxes, marks, bars)


def accounts() -> None:
    """Accounts and reports: numbers, bars and frames that were cut wrongly, one a page."""
    # thousands set apart by a space: `986,00` begins where `200,00` does
    groups = Page()
    frame(groups, (72, 200, 320, 440), (720, 700, 680, 660, 640, 620, 600, 580))
    rows(groups, (76, 210, 330), 706, 20, [("Account", "In", "By"), ("Water", "8", "4"), ("Heating", "", ""), ("Paper", "1", "1"), ("Power", "2", "3"), ("Rent", "6", "5"), ("Total", "", "")])
    rows(groups, (222, 342), 686, 20, [("986,00", "368,01"), ("200,00", "907,89"), ("604,00", "353,47"), ("115,40", "720,15"), ("310,25", "418,60"), ("790,00", "628,37")])
    # names on a coloured bar with no rule under them
    bar = Page()
    bar.shade(72, 696, 348, 18)
    rows(bar, (76, 200, 320), 701, 0, [("Kind", "Band", "Loss")])
    for y in (714, 676, 656, 636):
        bar.rule(72, y, 420, y)
    rows(bar, (76, 200, 320), 682, 20, [("Housing", "Low", "845 million"), ("Grants", "Middle", "1.4 billion"), ("Tax", "High", "14 billion")])
    # two framed tables with the columns of the page between them
    framed = Page()
    for top in (740, 480):
        frame(framed, (72, 520), (top, top - 80))
        for y in (top - 22, top - 74):
            framed.rule(80, y, 512, y)
        rows(framed, (84, 260, 400), top - 16, 0, [("Cause", "Men", "Women")])
        rows(framed, (84, 260, 400), top - 36, 14, [("Falls", "11.1", "17.3"), ("Fires", "19.9", "19.0"), ("Floods", "15.1", "14.7")])
    for i in range(12):
        framed.text(76, 640 - 13 * i, ("several large studies gave proof", "for the work done in this field", "and the first of them was made", "in the years before the war by")[i % 4])
        framed.text(310, 640 - 13 * i, ("compared with those who had been", "asked in the second round, where", "the answers were given much more", "slowly than in any other of the")[i % 4])
    write("A26-accounts", groups, bar, framed)


def bills() -> None:
    """Bills whose table begins with names on a coloured bar, under a rule as wide as the table, one a page."""
    pages = []
    for above in (
        [(72, 668, "For: Nora Lind, 29 December 2026")],
        [(72, 684, "Nora Lind"), (320, 684, "Bill 2026-017"), (72, 670, "12 Quay Street"), (320, 670, "29 December")],
        # names over groups of columns, right above the bar, are part of the head
        [(220, 645, "Stock"), (290, 645, "Net"), (370, 645, "Gross")],
    ):
        p = Page()
        p.rule(72, 700, 440, 700)
        p.shade(72, 620, 368, 22)
        for x, y, t in above:
            p.text(x, y, t)
        rows(p, (76, 220, 290, 370), 628, 24, [("Item", "Number", "Price", "Amount"), ("Oak shelf", "2", "129.50", "259.00"), ("Brackets", "4", "12.00", "48.00"), ("Total", "", "", "307.00")])
        for y in (620, 596, 572, 548):
            p.rule(72, y, 440, y)
        pages.append(p)
    # a bar that leaves the labels out, its cells painted twice: the line above it is the first of the head
    part = Page()
    for y in (700, 620, 596, 572, 548):
        part.rule(72, y, 440, y)
    for x, w in ((210, 76), (286, 80), (366, 74)):
        part.shade(x, 620, w, 22)
        part.shade(x, 620, w, 22)
    rows(part, (76, 220, 370), 684, 0, [("Question", "Included", "Left out")])
    rows(part, (220, 290, 370), 628, 0, [("People", "Place", "Study")])
    rows(part, (76, 220, 290, 370), 604, 24, [("Is it safe", "adults", "clinic", "trial"), ("Is it used", "all", "home", "survey"), ("Does it last", "all", "clinic", "cohort")])
    # no rules between the rows, the bar painted cell by cell: it parts the name from the table by itself
    bare = Page()
    bare.rule(72, 684, 440, 684)
    bare.text(72, 658, "For: Nora Lind, 29 December 2026")
    # plain names, and such a bar behind the first row: they are the head all the same
    second = Page()
    for y in (676, 594, 570, 546):
        second.rule(72, y, 440, y)
    for p, top in ((bare, 628), (second, 658)):
        for x, w in ((72, 140), (212, 70), (282, 80), (362, 78)):
            p.shade(x, 618, w, 24)
        rows(p, (76, 220, 290, 370), top, 0, [("Item", "Number", "Price", "Amount")])
        rows(p, (76, 220, 290, 370), 604 if p is bare else 626, 24, [("Oak shelf", "2", "129.50", "259.00"), ("Brackets", "4", "12.00", "48.00"), ("Fitting", "3", "65.00", "195.00"), ("Total", "", "", "502.00")])
    write("A27-bills", *pages, part, bare, second)


def bare() -> None:
    """Tables without a rule, whose amounts have a currency or whose only figures are one column under a row of names, one a page."""
    goods = [("W-01", "Alpha", "North", "42"), ("W-02", "Beta one", "South", "65"), ("W-03", "Sensor", "East", "19"), ("W-04", "Power", "West", "11"), ("TOTAL", "All of it", "Global", "137")]
    amounts = ("27,300.00", "39,000.00", "26,600.00", "15,400.00", "108,300.00")
    names = ("Code", "Product", "Region", "Units", "Revenue")
    pages = []
    for form in ("USD {}", "(CHF {})", "US${}", "Rs. {}", "{} kr", ""):
        p = Page()
        words = ("Harbour road", "Old mill", "Bridge", "Long lane", "Everywhere")
        last = [form.format(a) for a in amounts] if form else list(words)
        for i, row in enumerate([names, *(g + (a,) for g, a in zip(goods, last))]):
            y = 700 - 24 * i
            for x, t in zip((72, 132, 222), row):
                p.text(x, y, t)
            p.right(330, y, row[3])
            if form:
                p.right(500, y, row[4])
            else:
                p.text(400, y, row[4])
        pages.append(p)
    # numbers of sections and their pages, and a list: none is a table
    contents = Page()
    rows(contents, (72, 440), 700, 20, [("9- 2 Stocks of makers", "98"), ("9- 3 Capacity of makers", ""), ("and its use", "99"), ("10- 7 Orders of public", ""), ("bodies by kind", "115"), ("10- 8 Orders by purpose", "116")])
    points = Page()
    rows(points, (72, 110), 700, 20, [("\u2022", "6 700 births"), ("\u2022", "240 000 visits"), ("\u2022", "4 400 workers"), ("\u2022", "17 clinics")])
    # prose in two columns: the text strategy finds none in it either
    prose = Page()
    line = ("The harbour was built when the", "town had grown beyond its walls", "and the old quay could no more", "hold the ships that came in with")
    for i in range(24):
        prose.text(60, 720 - 12 * i, line[i % 4])
        prose.text(320, 720 - 12 * i, line[(i + 1) % 4])
    # columns with little more than a space between them, and numbered lines set to both margins, each a page of the text strategy
    close = Page()
    rows(close, (72, 114, 138), 700, 20, [("German", "Ae:", "A"), ("German", "Oe:", "O"), ("German", "Ue:", "U"), ("French", "Ce:", "C"), ("Danish", "Aa:", "E")])
    numbered = Page()
    said = "earning capacity or income or receipt of an ongoing source of income from a pension gift lottery winnings sports wagering winnings or cash device winnings and an order under this section must be reviewed after one year if the court has not found that the previous review was final".split()
    numbered.text(63, 760, "HB 12")
    numbered.right(538, 760, "41 LC")
    n = 0
    for i in range(24):
        # paragraphs of four lines: the first goes in, the last ends early, and the others reach both margins with drawn out spaces
        x, end, line = 127.0 if i % 4 == 0 else 99.0, 428 if i % 4 == 3 else 538, []
        while x + sum(6 * len(w) + 7 for w in line) + 6 * len(said[n % len(said)]) <= end:
            line.append(said[n % len(said)])
            n += 1
        gap = 7 if i % 4 == 3 else (end - x - sum(6 * len(w) for w in line)) / (len(line) - 1)
        numbered.right(81, 720 - 22 * i, str(i + 1))
        for w in line:
            numbered.text(round(x, 2), 720 - 22 * i, w)
            x += 6 * len(w) + gap
    write("A28-bare", *pages, contents, points, prose, close, numbered)


def notes() -> None:
    """A price list with a note in smaller print under each name: a note is no part of the next name, however wide it is."""
    p = Page()
    goods = (("White ale 33 cl", "", "45,00 kr."), ("Dry beer 33 cl", "Light, a classic of its kind", "45,00 kr."), ("Rice beer 33 cl", "Rice beer brewed with green the", "45,00 kr."), ("Malt beer 33 cl", "Cold beer after an old recipe, on malt", "45,00 kr."), ("Red ale 33 cl", "Japanese beer with a fresh and most obliging scent of hop and lime", "45,00 kr."), ("Black beer 65 cl", "", "65,00 kr."))
    y = 700
    for name, note, price in goods:
        p.text(72, y, name)
        p.right(480, y, price)
        if note:
            p.text(72, y - 13, note, 8)
            y -= 13
        y -= 17
    write("A29-notes", p)


def words() -> None:
    """Tables of words alone, one a page: a column of each says the same again and again. Then what is none: names, bullets, a form."""
    pages = []
    for xs, lines in WORDS:
        p = Page()
        rows(p, xs, 700, 18, lines)
        pages.append(p)
    names = Page()
    rows(names, (72, 232, 392), 700, 14, [("Abraham", "Foil", "Mizell"), ("Allain", "Harris", "Morris"), ("Barrow", "Henry", "Peacock"), ("Bernard", "Hewitt", "Peterson"), ("Bouie", "Jackson", "Price"), ("Carter", "Johns", "Smith"), ("Cloud", "Lambert", "Talbot"), ("Connick", "Milligan", "Ward")])
    bullets = Page()
    rows(bullets, (72, 90), 700, 18, [("\u2022", t) for t in ("Free entry", "Free entry", "Open late", "Open late", "Open late", "Free entry", "Open late", "Free entry", "Open late")])
    form = Page()
    rows(form, (72, 192, 292, 392), 700, 22, [("Reading", "_____", "_____", "_____"), ("Spelling", "_____", "_____", "_____"), ("Writing", "_____", "_____", "_____"), ("Drawing", "_____", "_____", "_____"), ("Singing", "_____", "_____", "_____"), ("Sports", "_____", "_____", "_____")])
    notes = Page()
    rows(notes, (72, 102, 142, 212), 700, 14, [(f"{84 + i}.", "Id.", f"art. {i + 1},", f"par. {9 - i}") for i in range(7)])
    captions = Page()
    rows(captions, (72, 232, 392), 700, 30, [("Name", "Relation", "Telephone")] * 3)
    # ratios are no names of a form
    ratios = Page()
    rows(ratios, (72, 232, 342), 700, 16, [("Streets", "Least", "Most"), ("Mews", "1: 1.15", "1: 1"), ("Usual ones", "1: 3", "1: 1.5"), ("Squares", "1: 6", "1: 4")])
    # a list of figures: its numbers are names, however they end
    figures = Page()
    for i, (name, title, page) in enumerate((("Figure 13:", "Study areas: the river basins", "22"), ("Figure 14:", "Mean discharge at the border", "23"), ("Figure 15:", "Mean discharge at the lake", "23"), ("Figure 16:", "Yield of maize in the shade", "31"))):
        figures.text(72, 700 - 20 * i, name)
        figures.text(152, 700 - 20 * i, title)
        figures.right(480, 700 - 20 * i, page)
    write("A30-words", *pages, names, bullets, form, notes, captions, ratios, figures)


WORDS = [
    ((72, 232, 342), [("Material", "Landfill", "Recycling"), ("Green waste", "Yes", "Yes"), ("Scrap metal", "No", "Yes"), ("Old tires", "No", "Yes"), ("Manure", "Yes", "No"), ("Batteries", "No", "Yes")]),
    ((72, 252, 402), [("", "Appointed", "Ends"), ("David North (chair)", "01 May 2008", "30 April 2011"), ("Terry East", "01 September 2008", "31 August 2011"), ("Rose South", "01 September 2008", "31 August 2011"), ("Will West", "01 September 2008", "31 August 2011"), ("Chris Hill", "01 January 2009", "31 August 2011")]),
    ((72, 252), [("Odor", "Not available."), ("Form", "Liquid."), ("Color", "Pale."), ("Flash point", "Not available."), ("Vapor pressure", "Not available."), ("Density", "Not available."), ("Viscosity", "Not available."), ("Solubility", "Not available.")]),
]

def drawn() -> None:
    """A page of prose in two columns between the rule under its running head and the one over its foot is no table."""
    p = Page()
    p.text(72, 752, "North and others")
    p.right(540, 752, "On harbours")
    p.rule(72, 745, 540, 745)
    for i in range(40):
        # the lower half in lines that end early, which nothing tells for prose
        end = 36 if i < 12 else 14 + 5 * (i % 4)
        p.text(72, 728 - 14 * i, LEFT[i % 5][:end].strip())
        p.text(320, 728 - 14 * i, RIGHT[(i + 2) % 5][:end].strip())
    p.rule(72, 160, 540, 160)
    p.text(72, 145, "Notes on Building, May 2014")
    p.right(540, 145, "6")
    write("A31-drawn", p)


def parts_in_grid() -> None:
    """The headings come again in a grid: one table where its sides run on, two where a title stands between two boxes."""
    pages = []
    for apart in (0, 24):
        p = Page()
        y = 700
        for title, lines in (("Usual work", (("Closets", "1,505", "1,580"), ("Rooms", "1,512", "1,586"))), ("Best practice", (("Closets", "1,456", "1,439"), ("Rooms", "1,465", "1,472")))):
            if apart:
                p.text(72, y - 11, title)
                y -= apart
            else:
                p.rule(72, y, 372, y)
                p.text(180, y - 11, title)
                for x in (72, 372):
                    p.rule(x, y, x, y - 15)
                y -= 15
            for line in (("Servers in", "2007", "2008"), *lines):
                p.rule(72, y, 372, y)
                for x in (72, 192, 282, 372):
                    p.rule(x, y, x, y - 15)
                for x, t in zip((76, 200, 290), line):
                    p.text(x, y - 11, t)
                y -= 15
            p.rule(72, y, 372, y)
            y -= apart
        pages.append(p)
    write("A32-parts-in-grid", *pages)


def halves() -> None:
    """A counted table set in two halves beside each other is two; one with numbers that do not go on is one."""
    beside, whole = Page(), Page()
    for i in range(9):
        y = 700 - 16 * i
        for x, t in zip((90, 150, 210), (i + 1, 100 + i, 200 + i)):
            beside.right(x, y, str(t))
        if i < 7:
            for x, t in zip((330, 390, 450), (i + 10, 109 + i, 209 + i)):
                beside.right(x, y, str(t))
        for x, t in zip((90, 150, 210, 270), (i + 1, 40 + 3 * i, 11 + i, 95 - 7 * i)):
            whole.right(x, y, str(t))
    write("A33-halves", beside, whole)


def skewed() -> None:
    """A grid whose letters are drawn with a rounding error in their matrix: they stand as upright as any."""
    p = Page()
    for y in (700, 684, 668, 652):
        p.rule(72, y, 372, y)
    for x in (72, 172, 272, 372):
        p.rule(x, 700, x, 652)
    for y, row in ((688, ("Month", "Paid", "Seen")), (672, ("June", "222", "16")), (656, ("July", "518", "48"))):
        for x, t in zip((76, 180, 280), row):
            p.ops.append(f"BT /F1 10 Tf 0.9 0.000000003 0.000000002 1 {x} {y} Tm ({t}) Tj ET")
    write("A34-skewed", p)


def half_drawn() -> None:
    """Figures in a grid whose labels stand in one tall cell, a line beside each row; then a passage in such a cell, which is one text."""
    pages = []
    labels = ("Work of all ages", "Work, women", "Work, men", "Farms", "Building", "Trade", "Services")
    passage = ("These rates were asked", "for in all the towns of", "the coast in the summer", "and do not hold for the", "islands, where they are", "taken once a year only.", "See the notes at the end")
    # the fourth label takes two lines, and the row of its second has no figures
    wrapped = ("All ages", "Women", "Men", "Farms, gardens and the", "forests", "Trade", "Services")
    for texts in (labels, passage, wrapped):
        p = Page()
        p.rule(72, 700, 432, 700)
        p.rule(72, 574, 432, 574)
        for x in (72, 222, 292, 362, 432):
            p.rule(x, 700, x, 574)
        for i, t in enumerate(texts):
            y = 700 - 18 * i
            p.rule(222, y, 432, y)
            p.text(76, y - 13, t)
            if texts is not wrapped or i != 4:
                for x, n in zip((286, 356, 426), (50 + 3 * i, 48 + 4 * i, 61 - 2 * i)):
                    p.right(x, y - 13, f"{n}.{i}")
        pages.append(p)
    write("A35-half-drawn", *pages)


def flat() -> None:
    """Rows in a font that gives its letters no height; one has a raised letter, so it seems near the next. Those two are no table."""
    p = Page()
    for i, line in enumerate((("127.6", "Feb 14", "22.30", "21.70", "Loma"), ("128.6", "Feb 15", "22.27", "21.86", "Loma"), ("132.1", "Feb 19", "22.46", "21.91", "Cima"), ("134.6", "Feb 21", "22.66", "21.99", "Loma"), ("135.5", "Feb 22", "22.68", "22.09", "Loma"), ("138.7", "Feb 25", "23.04", "22.29", "Cima"))):
        y = 700 - 10.4 * i
        for x, t in zip((72, 132, 212, 292, 372), line):
            p.ops.append(f"BT /F1 0.24 Tf 41.6667 0 0 1 {x} {y:.1f} Tm ({t}) Tj ET")
        if i == 2:
            p.text(243, y + 3, "R", 7)
    write("A36-flat", p)


def spaced() -> None:
    """Rows drawn as boxes with a little room between them are one table; with a title or an empty line between them they are two. Then a
    row with a passage in one of its four drawn cells."""
    pages = []
    for gap, title in ((4, ""), (30, "Others")):
        p = Page()
        y = 700
        for i, line in enumerate((("Name", "Rate", "Fields"), ("Ana North", "$350", "Trade"), ("Ben South", "$300", "Farms"), ("Cy West", "$450", "Ships"), ("Di East", "$275", "Trade"))):
            y -= (gap if i == 3 else 4) + 16
            for x, t in zip((72, 192, 262), line):
                for a, b in (((x, y), (x + {72: 120, 192: 70, 262: 120}[x], y)), ((x, y + 16), (x + {72: 120, 192: 70, 262: 120}[x], y + 16)), ((x, y), (x, y + 16)), ((x + {72: 120, 192: 70, 262: 120}[x], y), (x + {72: 120, 192: 70, 262: 120}[x], y + 16))):
                    p.rule(*a, *b)
                p.text(x + 4, y + 4, t)
            if i == 2 and title:
                p.text(72, y - 18, title)
        pages.append(p)
    # two boxes near each other, the second with heads of its own over the figures: two tables
    p = Page()
    y = 700
    for box in ((("", "2022", "2021"), ("Farms", "298", "320"), ("Ships", "280", "297")), (("", "Net 2022", "Net 2021"), ("Levy", "26", "28"))):
        for line in box:
            y -= 16
            for x, wide, t in zip((72, 192, 262), (120, 70, 120), line):
                for a, b in (((x, y), (x + wide, y)), ((x, y + 16), (x + wide, y + 16)), ((x, y), (x, y + 16)), ((x + wide, y), (x + wide, y + 16))):
                    p.rule(*a, *b)
                if t:
                    p.text(x + 4, y + 4, t)
        y -= 8
    write("A37-spaced", *pages, p)


def passages() -> None:
    """Four columns between rules under a strip, a long passage in some: a table where a row has a text in each, a page's layout where none has."""
    pages = []
    for strip, xs, cells in ((("Focus: new ways", 120), (72, 112, 332, 442, 540), ("T4", LEFT, ["Trials", "Platforms"], "People")), (("35", 520), (72, 82, 292, 512, 540), ("", LEFT, RIGHT, ""))):
        p = Page()
        for y in (740, 720, 160):
            p.rule(72, y, 540, y)
        for x in (72, 540):
            p.rule(x, 740, x, 160)
        for x in xs[1:-1]:
            p.rule(x, 720, x, 160)
        p.text(strip[1], 726, strip[0])
        for x, cell in zip(xs, cells):
            lines = [cell] if isinstance(cell, str) else cell
            for i in range(38 if len(lines) == 5 else len(lines)):
                if lines[i % len(lines)]:
                    p.text(x + 4, 706 - 14 * i, lines[i % len(lines)][:33])
        pages.append(p)
    write("A38-passages", *pages)


def signs() -> None:
    """A row of drawn boxes with nothing but a sign in each, over an empty one: a line of a form, and no table."""
    p = Page()
    for y in (700, 676):
        for x in (200, 276, 352, 428):
            for a, b in (((x, y), (x + 76, y)), ((x, y + 20), (x + 76, y + 20)), ((x, y), (x, y + 20)), ((x + 76, y), (x + 76, y + 20))):
                p.rule(*a, *b)
            if y == 700:
                p.text(x + 4, y + 6, "=")
    write("A39-signs", p)


def titled() -> None:
    """A grid with a title over all of its columns: names under it, then years, then figures at once, which are no names. A year
    is a title too, another figure is none, and a row that begins with its number names nothing. A
    question with its answer is no title either."""
    pages = []
    names = (("Code", "ALL", "BI"), ("Y", "0.11", "0.05"), ("N", "0.00", "0.00"))
    for title, lines in zip(["Surcharge of the year"] * 3 + ["2016", "174.572", "Versions of the text", "Will it be looked at? It will be."], ((("Code", "ALL", "BI"), ("Y", "0.11", "0.05"), ("N", "0.00", "0.00")), (("Servers", "2007", "2008"), ("Closets", "1,505", "1,580"), ("Rooms", "1,512", "1,586")), (("Widget", "3.10", "4.50"), ("Gadget", "10.20", "0.99"), ("Lever", "7.00", "9.90")), names, names, (("1", "March", "First"), ("2", "April", "Second"), ("3", "June", "Third")), names)):
        p = Page()
        p.rule(72, 700, 372, 700)
        p.text(160, 688, title)
        for x in (72, 372):
            p.rule(x, 700, x, 684)
        for i, line in enumerate(lines):
            y = 684 - 16 * i
            p.rule(72, y, 372, y)
            for x in (72, 172, 272, 372):
                p.rule(x, y, x, y - 16)
            for x, t in zip((76, 180, 280), line):
                p.text(x, y - 12, t)
        p.rule(72, 636, 372, 636)
        pages.append(p)
    write("A40-titled", *pages)


def box_rows(p: Page, y: float, edges: tuple, rows: list, high: int = 16) -> float:
    """Rows of drawn cells from `y` down; gives the height where they end."""
    for line in rows:
        for x in edges:
            p.rule(x, y, x, y - high)
        p.rule(edges[0], y, edges[-1], y)
        for x, t in zip(edges, line):
            if t:
                p.text(x + 4, y - high + 4, t)
        y -= high
    p.rule(edges[0], y, edges[-1], y)
    return y


GLOSSARY = [("Range", 1), ("Reading", 3), ("Recovery", 2), ("Result", 3), ("Sample", 2), ("Scale", 3), ("Series", 2), ("Signal", 3), ("Span", 2), ("Step", 3), ("Stock", 2), ("Trial", 3), ("Unit", 2), ("Value", 3), ("Weight", 2), ("Yield", 3), ("Zero", 2)]


def whole() -> None:
    """A glossary as long as its page; boxes with heads of their own in the frame of a page and by themselves; a list of code; labels that
    cannot be cut at the rows drawn beside them."""
    p = Page()
    p.rule(72, 745, 540, 745)
    p.text(76, 731, "Term")
    p.text(200, 731, "Definition")
    p.rule(72, 725, 540, 725)
    y = 711
    for name, lines in GLOSSARY:
        p.text(76, y, name)
        for i in range(lines):
            p.text(200, y - 12 * i, f"{RIGHT[i]} {LEFT[i]}"[:54 if i + 1 < lines else 30].strip())
        y -= 12 * lines + 6
    p.rule(72, y + 8, 540, y + 8)
    pages = [p]
    # three tables in the frame of the page, their columns not quite below each other
    p = Page()
    for a, b in (((24, 24), (588, 24)), ((24, 768), (588, 768)), ((24, 24), (24, 768)), ((588, 24), (588, 768))):
        p.rule(*a, *b)
    y = 700
    for k, (names, letter) in enumerate(((("Trade", "Ships", "Farms", "Roads"), "A"), (("Mines", "Mills", "Banks"), "B"), (("Towns", "Ports", "Woods", "Lakes"), "C"))):
        x = 300 + 5 * (k % 2)
        p.rule(72, y, 480, y)
        p.rule(72, y - 16, 480, y - 16)
        low = y - 16 * (len(names) + 1)
        p.rule(72, low, 480, low)
        for v in (72, 480):
            p.rule(v, y, v, low)
        for v in (x, 400):
            p.rule(v, y - 16, v, low)
        for i, line in enumerate((("Kind of work", "Group", "Factor"), *((n, letter, f"{k}.{70 + i}") for i, n in enumerate(names)))):
            for v, t in zip((76, 330, 420), line):
                p.text(v, y - 12 - 16 * i, t)
        y = low - 11
    pages.append(p)
    # two boxes near each other, each with heads of its own, a text over the labels too
    p = Page()
    y = box_rows(p, 700, (72, 252, 342, 412), [("Place", "Votes", "Share"), ("Cast", "5,911", "22.01%")])
    box_rows(p, y - 8, (72, 252, 342, 412), [("Name", "Votes", "Part"), ("For the tax", "2,686", "45.44%"), ("Against", "3,221", "54.49%")])
    pages.append(p)
    # the same heads over two columns
    p = Page()
    y = box_rows(p, 700, (72, 252, 412), [("Name", "Place"), ("Ana North", "Vigo"), ("Ben South", "Gijon")])
    box_rows(p, y - 8, (72, 252, 412), [("Name", "Place"), ("Cy West", "Bilbao"), ("Di East", "Cadiz")])
    pages.append(p)
    p = Page()
    for i, line in enumerate((("(0)", "st", "#1,[A]"), ("(1)", "st", "#1,[B]"), ("(2)", "ld", "[B],%r1"), ("(3)", "st", "%r1,[C]"), ("(4)", "ld", "[C],%r1"), ("(5)", "ld", "[A],%r2"), ("Assertions:",), ("A1: !(r1", "= 1 &&", "r2 = 0)"))):
        for x, t in zip((72, 172, 252), line):
            p.text(x, 700 - 13 * i - (12 if i == 6 else 24 if i == 7 else 0), t)
    pages.append(p)
    p = Page()
    for i, line in enumerate((("(0)", "st", "#1,[A]"), ("(1)", "st", "#1,[B]"), ("(2)", "ld", "[B],%r1"), ("(3)", "st", "%r1,[C]"), ("(4)", "ld", "[C],%r1"), ("(5)", "ld", "[A],%r2"))):
        for x, t in zip((72, 172, 252), line):
            p.text(x, 700 - 13 * i, t)
    pages.append(p)
    # the rows of one column shaded one by one, by paths whose left side is not drawn; the labels have titles between them
    p = Page()
    for y in (720, 700, 591):
        for x0, x1 in ((72, 222), (222, 292), (292, 362)):
            p.rule(x0, y, x1, y)
    p.shade(222, 687, 70, 13)
    for i in range(1, 9):
        y, low = 700 - 13 * i, 687 - 13 * i if i < 8 else 590
        p.ops.append(f"0.9 0.9 1 rg 222 {y} m 292 {y} l 292 {low} l 222 {low} l f 0 g")
    for x, t in zip((76, 226, 296), ("Name", "2022", "2021")):
        p.text(x, 706, t)
    for i, line in enumerate((("Work",), ("of women", "50.0", "48.0"), ("of men", "53.1", "52.1"), ("of others", "56.2", "56.2"), ("Land",), ("in farms", "59.3", "60.3"), ("in woods", "62.4", "64.4"), ("in towns", "65.5", "68.5"))):
        y = 690 - 13 * i - (2 if i > 3 else 0)
        p.text(76, y, line[0])
        for x, t in zip((286, 356), line[1:]):
            p.right(x, y, t)
    pages.append(p)
    # a stamp in taller letters over the line of a form, a little higher than its number
    p = Page()
    for i, (t, n) in enumerate((("Other credits, see the notes", 12), ("Care of children, half of it", 13), ("Credit for income that was earned, for which all papers asked", 14), ("Sum of the lines 11 to 14", 15), ("Rest, line 9 less line 15", 16), ("Paid before", 17))):
        y = 700 - 13 * i
        p.text(72, y, f"{n}.")
        p.text(110, y, t[:62])
        if n in (12, 13, 17):
            p.text(440, y, "00")
        if n == 14:
            p.text(486, y + 4, "ADD", 14)
        p.text(520, y - (1 if n == 14 else 0), str(n))
    pages.append(p)
    write("A42-whole", *pages)


def bars() -> None:
    """Tables in the frame of a page: rows shaded cell by cell with a bar beside their figure, labels of several lines."""
    p = Page()
    for a, b in (((60, 40), (560, 40)), ((60, 720), (560, 720)), ((60, 40), (60, 720)), ((560, 40), (560, 720))):
        p.rule(*a, *b)
    y = 700
    for rows in (((["LACK OF", "MONEY"], 6, 60), (["LACK OF", "TIME FOR", "ANY OF IT"], 3, 30), (["NONE"], 2, 20), (["BAD", "LUCK"], 1, 10)), ((["TOO FAR", "FROM HOME"], 4, 40), (["ILL"], 4, 40), (["NO WISH", "TO GO"], 2, 20))):
        p.text(66, y, "What kept the people from it")
        y -= 10
        for i, (label, cases, share) in enumerate(((["Value"], "Cases", 0), *rows)):
            high = 10 * len(label) + 6
            for x, wide in ((66, 98), (166, 58), (226, 318)):
                p.shade(x, y - high, wide, high - 1)
            for k, line in enumerate(label):
                p.text(70, y - 10 - 10 * k, line)
            p.text(180, y - 10, str(cases))
            if i:
                p.ops.append(f"0.7 g 229 {y - 11} {4 * share} 8 re f 0 g")
                p.text(235 + 4 * share, y - 10, f"{share}.0%")
            else:
                p.text(300, y - 10, "Share")
            y -= high
        y -= 40
    # two charts beside each other: their bars have borders, the names stand at the left and the figures at the right
    q = Page()
    q.wide = 842
    left = ("Alpha Land", "New Homes", "Small Towns", "Old Farms", "High Streets", "Low Moors", "Far Coasts", "Wide Plains")
    right = ("Quick Buyers", "Slow Readers", "Late Callers", "Early Birds", "Card Payers", "Web Friends", "Cash Lovers", "Home Cooks")
    for x, names in ((62, left), (398, right)):
        for i, name in enumerate(names):
            y = 640 - 11 * i
            q.text(x, y - 9, name)
            long = 10 + 7 * ((5 * i) % 8)
            q.ops.append(f"0.8 0.9 1 rg {x + 156} {y - 11} 105 11 re f 0 g")
            for op in ("0.75 g", "f"), ("0 G", "S"):
                q.ops.append(f"{op[0]} {x + 216 - long} {y - 11} {long} 11 re {op[1]} 0 g")
            q.text(x + 264, y - 9, f"{3 * i + 1}%")
        for v in (156, 186, 216, 261):
            q.rule(x + v, 640, x + v, 552)
    write("A43-bars", p, q)


def boxes() -> None:
    """Boxes near each other: with a title of their own, with a passage between, a total after an empty line, dates to fill in."""
    edges = (72, 252, 342, 412)
    pages = []
    p = Page()
    y = 700
    for title, rows in (("New awards", (("Big fund", "5,388", "1,030"), ("All towns", "7,930", "54"))), ("Grants at the end", (("Big fund", "8,410", "1,095"), ("All towns", "10,815", "3")))):
        p.rule(72, y, 412, y)
        for x in (72, 412):
            p.rule(x, y, x, y - 16)
        p.text(76, y - 12, title)
        y = box_rows(p, y - 16, edges, [("", "Number", "Value"), *rows]) - 8
    pages.append(p)
    # one grid drawn through, with prose from side to side between two tables with the same heads
    p = Page()
    y = 700
    for k, name in enumerate(("Costs", "Benefits")):
        y = box_rows(p, y, edges, [(name, "Total", "Yearly"), ("Low", f"{k}.2", "0.1"), ("High", f"{k}.9", "0.3")])
        if k == 0:
            for i in range(5):
                p.text(76, y - 12 - 12 * i, f"{LEFT[i]} and"[:52])
            for x in (72, 412):
                p.rule(x, y, x, y - 70)
            y -= 70
    pages.append(p)
    p = Page()
    y = box_rows(p, 700, edges, [("Taxes", "185", "194"), ("Rents", "33", "32"), ("Spent", "218", "226")])
    y -= 11
    p.rule(72, y, 412, y)
    p.rule(72, y - 18, 412, y - 18)
    for x in (72, 342, 412):
        p.rule(x, y, x, y - 18)
    p.text(76, y - 13, "All in all of it", 12)
    p.text(346, y - 13, "226", 12)
    pages.append(p)
    write("A44-boxes", *pages)


def spread() -> None:
    """Two pages on one sheet with their numbers, a table on each, their rows at the same heights; then two lists whose repeating column says nothing."""
    p = Page()
    p.wide = 1190
    for x, names, k in ((60, ("Wood", "Stone", "Glass", "Sand", "Clay", "Iron", "Wool", "Salt"), 100), (660, ("Fees", "Fines", "Gifts", "Rents", "Loans", "Sales", "Tolls", "Dues"), 500)):
        for c, t in enumerate(("Item", "2023", "2024", "Change")):
            p.text(x + 120 * c + (0 if c == 0 else 30), 700, t)
        for i, t in enumerate(names):
            p.text(x, 680 - 14 * i, t)
            for c, n in enumerate((k + 7 * i, k + 9 * i, 2 * i)):
                p.right(x + 174 + 120 * c, 680 - 14 * i, str(n))
    p.text(60, 60, "38")
    p.text(1118, 60, "39")
    contents = Page()
    for i, t in enumerate(("Assets that are fixed", "Goods in store", "Money at the bank", "Shares held", "Debts to others", "Taxes to pay", "Later events", "People in charge")):
        contents.text(72, 700 - 14 * i, f"3.{i + 1}.")
        contents.text(122, 700 - 14 * i, t)
        contents.text(322, 700 - 14 * i, "Error! Mark not defined.")
    signs = Page()
    for i, line in enumerate((("LAMP OFF", "LAMP ON", "START", "ROS ON", "BRAKE", "OPEN", "LOCKED"), ("LICHT AUS", "LICHT AN", "ANLASSEN", "ROS AN", "BREMSE", "FREI", "FEST"), ("ETEINT", "ALLUME", "MARCHE", "ROS ON", "FREIN", "OUVERT", "FERME"), ("APAGADO", "ENCENDIDO", "INICIO", "ROS ON", "FRENO", "ABIERTO", "CERRADO"), ("SPENTO", "ACCESO", "AVVIO", "ROS ON", "FRENI", "APERTO", "CHIUSO"), ("UIT", "AAN", "BEGIN", "ROS ON", "REM", "LOS", "VAST"))):
        for c, t in enumerate(line):
            signs.text(40 + 78 * c, 700 - 12 * i, t)
    write("A45-spread", p, contents, signs)


def framed_page() -> None:
    """A frame around the paper with two statements in it whose heads alone are drawn; a label with its figures set lower; a list of
    contents in two columns, of which the first is longer."""
    p = Page()
    for x0, y0, x1, y1 in ((7, 7, 605, 7), (7, 785, 605, 785), (7, 7, 7, 785), (605, 7, 605, 785)):
        p.rule(x0, y0, x1, y1)
    edges = (72, 252, 332, 412, 492)
    y = 700
    for k, (title, names) in enumerate((("What the town owns", ("Money", "Goods", "Land", "Roads", "Boats", "Debts")), ("What came in and went out", ("Fees", "Rents", "Wages", "Repairs", "Lamps", "Taxes")))):
        p.text(72, y, title)
        y = box_rows(p, y - 16, edges, [("On 31 March", "2023", "2024", "2025")])
        for i, t in enumerate(names):
            p.text(76, y - 12, t)
            for c in range(3):
                p.text(edges[c + 1] + 4, y - 12, f"{k + 1},{100 + 37 * i + 11 * c}")
            y -= 16
        p.rule(72, y, 492, y)
        if k == 1:
            # a band of its own with one row, whose label has four lines
            for i, t in enumerate(("Money held at the end", "of the year, with all", "that can be turned into", "money within a month")):
                p.text(76, y - 12 - 11 * i, t)
            for c in range(3):
                p.text(edges[c + 1] + 4, y - 45, f"3,{100 + c}")
            y -= 50
            p.rule(72, y, 492, y)
        y -= 40
    p.text(300, 30, "Plan of the town in short    48")
    hung = Page()
    y = 700
    for c, t in enumerate(("Outturn", "Estimate", "Change")):
        hung.right(330 + 90 * c, y, t)
    for t, down, *figures in (("Wear of the houses", 0, 595, 605, 10), ("Other things", 0, 102, 79, 23), ("Rise in what is owed to us", 0, 451, 400, 51), ("Rise in what we owe", 0, 568, 500, 68), ("rise in what we lent", 6, 335, 433, 98), ("In all", 0, 2051, 2017, 34)):
        y -= 14 if not down else 11
        hung.text(72, y, t)
        for c, n in enumerate(figures):
            hung.right(330 + 90 * c, y - down, str(n))
        y -= down + 2 if down else 0
    contents = Page()
    for x, lines in ((72, (("About the town", 4), ("What we did", 6), ("The year in brief", 6), ("Roads and lamps", 9), ("Schools", 14), ("Water", 15), ("Trees", 17), ("Thanks", 20))), (322, (("Money", 22), ("What came in", 22), ("What went out", 27), ("Debts", 31), ("Later events", 38), ("Names", 40)))):
        for i, (t, n) in enumerate(lines):
            contents.text(x, 700 - 16 * i, t)
            contents.right(x + 200, 700 - 16 * i, str(n))
    # rules that begin only right of where the labels do
    late = Page()
    for y in (700, 660, 560, 530):
        late.rule(130, y, 540, y)
    for c, t in enumerate(("Staff", "Other", "Grants", "In all")):
        late.right(300 + 78 * c, 668, t)
    for i, t in enumerate(("Central Department", "Supplies and stores", "Extra care housing", "Learning at home", "Mental health", "Roads", "The sum of them")):
        y = 645 - 14 * i if i < 6 else 542
        late.text(72, y, t)
        for c in range(4):
            late.right(300 + 78 * c, y, str(110 + 13 * i + 7 * c))
    # a list whose items open with a dash set apart
    dashes = Page()
    for i, t in enumerate(("bending stiffness", "shear stiffness", "bending strength", "compression", "buckling", "tension")):
        dashes.text(90, 700 - 16 * i, "-")
        dashes.text(110, 700 - 16 * i, t)
    write("A46-framed-page", p, hung, contents, late, dashes)


for case in (statement, headings, invoice, lists, prose, group_rules, turned, two_pages, separate, one_column, boxed_headings, pairs, parts, tariff, repeated, order_form, side_bar, framed_list, plain, no_tables, accounts, bills, bare, notes, words, drawn, parts_in_grid, halves, skewed, half_drawn, flat, spaced, passages, signs, titled, whole, bars, boxes, spread, framed_page):
    case()
