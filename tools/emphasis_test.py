#!/usr/bin/env python3
"""Checks bold and italic in Markdown: `**bold**`, `*italic*`, `***both***`, where they come from and where they stay out."""

import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from processes import BIN, ROOT

WORK = ROOT / "build" / "emphasis"
passed = 0
FONTS = {"R": "/BaseFont /Helvetica", "B": "/BaseFont /Helvetica-Bold", "I": "/BaseFont /Helvetica-Oblique", "Z": "/BaseFont /Helvetica-BoldOblique",
         "W": "/BaseFont /Plain /FontDescriptor << /Type /FontDescriptor /FontName /Plain /Flags 32 /FontWeight 700 >>",
         "A": "/BaseFont /Leaning /FontDescriptor << /Type /FontDescriptor /FontName /Leaning /Flags 32 /ItalicAngle -12 >>",
         "M": "/BaseFont /CMMI10 /FontDescriptor << /Type /FontDescriptor /FontName /CMMI10 /Flags 68 /ItalicAngle -14 >>"}


def check(name: str, condition: bool, detail: object = "") -> None:
    global passed
    if not condition:
        sys.exit(f"emphasis test failed: {name}: {str(detail)[:1500]}")
    passed += 1


def drawn(*lines: str) -> bytes:
    """A page with a line for each text. `{B:words}` sets words in font B; with S they are stroked too, with T slanted, with D drawn twice."""
    content = ""
    for i, line in enumerate(lines):
        x, y = 60.0, 740 - 13 * i
        for part in line.replace("{", "\0{").replace("}", "}\0").split("\0"):
            how, words = (part[1], part[3:-1]) if part.startswith("{") else ("R", part)
            shown = words.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            font = how if how in FONTS else "R"
            slant, mode = (0.25 if how == "T" else 0), ("2 Tr" if how == "S" else "0 Tr")
            # letters of one width, so that places are simple
            for shift in (0, 0.3) if how == "D" else (0,):
                content += f"BT /{font} 10 Tf {mode} 1 0 {slant} 1 {x + shift:.2f} {y} Tm ({shown}) Tj ET\n"
            x += 5 * len(words)
    widths = "/FirstChar 32 /LastChar 126 /Widths [" + "500 " * 95 + "]"
    fonts = " ".join(f"/{k} << /Type /Font /Subtype /TrueType /Encoding /WinAnsiEncoding {v} {widths} >>" for k, v in FONTS.items())
    body = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [0 0 612 792] >>",
            f"<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Resources << /Font << {fonts} >> >> >>", f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"]
    out, places = bytearray(b"%PDF-1.7\n"), []
    for number, item in enumerate(body, 1):
        places.append(len(out))
        out += f"{number} 0 obj\n{item}\nendobj\n".encode("latin-1")
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(body) + 1) + b"".join(b"%010d 00000 n \n" % o for o in places)
    return bytes(out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(body) + 1, start))


def run(data: bytes, *args: str) -> str:
    path = WORK / "case.pdf"
    path.write_bytes(data)
    p = subprocess.run([BIN, *args, str(path)], capture_output=True, timeout=60)
    check(f"{args} status", p.returncode == 0, p)
    return p.stdout.decode()


def made(page: str) -> str:
    """The Markdown of a page of HTML."""
    (WORK / "page.html").write_text(f"<meta charset=utf-8><style>body {{ font: 11pt sans-serif }}</style>{page}", encoding="utf-8")
    p = subprocess.run([BIN, "from-html", str(WORK / "page.html"), "-o", str(WORK / "page.pdf"), "--force"], capture_output=True, timeout=60)
    check("from-html", p.returncode == 0, p)
    return subprocess.run([BIN, "markdown", str(WORK / "page.pdf")], capture_output=True, timeout=60).stdout.decode()


REST = "and the rest of this line is plain text as most of it is"


def test_sources() -> None:
    for how, name, want in (("B", "a bold font", "**two words**"), ("I", "an oblique font", "*two words*"), ("Z", "both", "***two words***"), ("W", "a weight in the descriptor", "**two words**"),
                            ("A", "an angle in the descriptor", "*two words*"), ("S", "filled and stroked", "**two words**"), ("T", "a slanted matrix", "*two words*"), ("D", "drawn twice", "**two words**")):
        data = drawn(f"Here are {{{how}:two words}} {REST},", "which goes on over a second line with nothing in it.")
        check(name, f"Here are {want} and the rest" in run(data, "markdown"), run(data, "markdown"))
        plain = run(data, "markdown", "--no-emphasis")
        check(f"{name}, switched off", "*" not in plain and "Here are two words and" in plain, plain)
        check(f"{name}, text", "*" not in run(data, "text") + run(data, "words") + run(data, "tables", "--csv"))
        check(f"{name}, read", want in run(data, "read") and "*" not in run(data, "read", "--no-emphasis"), run(data, "read"))
        check(f"{name}, found by its words", "no match" not in run(data, "read", "--find", "are two words and"), run(data, "read", "--find", "are two words and"))
    data = drawn(f"Where {{M:x}} and {{I:y}} are names in {{M:formulas}} {REST}.", "And this is a second line of it.")
    check("names in formulas", "*" not in run(data, "markdown"), run(data, "markdown"))


def test_places() -> None:
    for line, want in (
        ("the {B:first} {B:second} word", "the **first second** word"), ("a {B:label:} and more", "a **label:** and more"), ("a {B:label:}joined on", "a **label**:joined on"), ("so {B:(it)}s", "so **(it**)s"),
        ("un{B:believ}able things", "un**believ**able things"), ("wo{B:r}ds with one", "words with one"), ("{B:W}orld {B:H}ealth", "**W**orld **H**ealth"), ("a {B:, } sign", "a , sign"),
        ("a {B:b*c} star", "a **b\\*c** star"), ("5*3 is {B:more} than 2*7", "5\\*3 is **more** than 2\\*7"), ("a `tick` and {B:bold}", "a \\`tick\\` and **bold**"), ("a\\{B:back} slash", "a\\\\**back** slash"),
        ("{B:one}{I:two} joined", "**one***two* joined"), ("{B:one }{Z:two}{B: three} nested", "**one *two* three** nested"), ("{B:Smith}, {B:Jones} and others", "**Smith, Jones** and others"),
    ):
        got = run(drawn(f"Now {line} {REST},", "which goes on over a second line with nothing in it."), "markdown")
        check(line, f"Now {want} and the rest" in got, got)
    got = run(drawn("This is a line of plain text that ends with {B:words that are bold}", "{B:and go on} in the next one, and then it is plain for a while."), "markdown")
    check("over the end of a line", "**words that are bold and go on** in" in got, got)


def test_blocks() -> None:
    text = "<p>This is a paragraph of plain text that is long enough to be one, with nothing in it that stands out from the rest of its words, whatever they say.</p>"
    check("a heading", "# A title with words\n" in made(f"<h1>A title <i>with</i> words</h1>{text}{text}"))
    got = made(f"{text}<p><b>This paragraph is bold from its beginning to its end, over more than one line of the page, and so nothing in it stands out from the words beside it.</b></p>{text}")
    check("a whole paragraph", "*" not in got, got)
    got = made(f"{text}<ul><li><b>First</b> item</li><li>the <i>second one</i></li></ul><ol><li><b>One</b> more</li><li>Two</li></ol>{text}")
    check("lists", "**First** item" in got and "the *second one*" in got and "1. **One** more\n2. Two" in got, got)
    rows = "".join(f"<tr><td><b>{n}</b></td><td>{v}</td><td>{t}</td></tr>" for n, v, t in (("Alpha", 1, "fine"), ("Beta", 2, "<b>late</b>"), ("Gamma", 3, "in <i>good time</i>"), ("Total", "<b>6</b>", "")))
    got = made(f"{text}<table border=1><tr><th>Name</th><th>Sum</th><th>Note</th></tr>{rows}</table>{text}")
    check("a table", "| Name | Sum | Note |" in got and "| Alpha | 1 | fine |" in got and "| Beta | 2 | **late** |" in got and "| Gamma | 3 | in *good time* |" in got, got)
    got = made(f'{text}<p>See <a href="https://e.example/a">a link with <b>bold</b> words</a>, <b><a href="https://e.example/b">a bold link</a></b> and <b>bold before <a href="https://e.example/c">a link</a> and after</b>, and then some plain text.</p>{text}')
    check("links", "[a link with **bold** words](https://e.example/a), **[a bold link](https://e.example/b)** and **bold before [a link](https://e.example/c) and after**," in got, got)


def main() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    test_sources()
    test_places()
    test_blocks()
    p = subprocess.run([BIN, "text", "--no-emphasis", "x.pdf"], capture_output=True)
    check("only for markdown and read", p.returncode == 2 and b"--no-emphasis is for markdown and read" in p.stderr, p)
    print(f"emphasis: {passed} checks passed")


if __name__ == "__main__":
    main()
