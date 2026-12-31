"""Long tables with random damage, laid out piece by piece and as a whole.

A page of more than 400 KB that is mostly one table is laid out some hundred rows at a time, but never when a selector has `:has()` in it. So every page is
printed in both ways, once with such a rule that holds for nothing: the exit status, the warnings, every word on every page and all that is painted there have to be the same. Some of the damage is what HTML moves to another place, or what makes a row
depend on others; then the program has to see that by itself and take the page as a whole. At least a fifth of the pages have to go by pieces, which their
memory shows, or this would test nothing.

  html_rows_fuzz.py --cases 200
  html_rows_fuzz.py --first 2045 --cases 1 --keep
"""
import argparse
import collections
import concurrent.futures
import json
import os
import pathlib
import random
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import pdf_reader  # noqa: E402

WORDS = "alpha beta house river stone amount of the in".split()
# what a row can hold as it is
MILD = ["<td rowspan=2>", "<td rowspan=7>", "<td colspan=3>", "<td colspan=2 rowspan=3>", "</td>", "</tr>", "<b>", "<b>x</b>", "<i><b>y</i></b>", "<p>para</p>", "<div>box</div>", "<br>", "&#x202e;abc",
        "&#x627;&#x628;", "&#x10fffd;", "text and more text", "<ul><li>one<li>two</ul>", "<img src=x alt=y>", '<tr style="display:none">', '<tr style="break-before:page">', '<tr style="break-after:avoid">',
        '<tr style="height:90px">', '<tr style="height:700px">', '<td style="float:left">f', '<td style="width:300px">w', '<td style="font-size:60px">big', '<td style="border:6px solid red">b',
        '<tr style="background:#fcc"><td>', '<td style="padding:30px">p', "<h2>head</h2>", '<td style="vertical-align:bottom">', "<td><table><tr><td>in<td>ner</table>", "<tr hidden>", "<tr class=x>", "<tr class=x>", '<td style="position:relative;top:-900px">up', '<td style="position:relative;top:700px;z-index:2">down', "<td><div style='height:5px'>" + "over " * 900 + "</div>",
        "<td><div style='margin-top:-400px'>pulled up</div>", "<td><q>quoted</q>", '<td style="transform:translateY(600px)">moved', '<td style="line-height:0">' + "flat " * 200, "<!---->", "<td title=''>", "<td colspan=2 width='40%'>", "<td width='70%'>", "<img alt='' src=x>", "<p></p>", "<b></b>",
        "<td nowrap>" + "long words " * 30, "<td>" + "W" * 90, "<!-- c -->", "<svg width=9 height=9><rect width=9 height=9></svg>", '<td style="overflow:auto;height:20px">' + "much text " * 30]
# what moves things, ends the table or counts for the whole page
WILD = ["<td rowspan=0>", "<td rowspan=70>", "<td colspan=0>", "<tbody>", "</tbody>", "</table>", "<table><tr><td>in", "</b>", "<p>", "</div>", "<div>", "<a href=x>", "</a>", "<a href=#x>to</a>", "<form>", "<select><option>", "<template>",
        "</template>", "<!--", "-->", "<style>td{color:red}</style>", "<script>", "</script>", "<caption>c</caption>", "<col>", "<thead><tr><th>h</thead>", "<tfoot><tr><td>f</tfoot>", "\0", "<body style='font-size:9px'>", "<html lang=de>",
        '<tr style="position:relative;height:90px">', '<td style="position:absolute">', '<tr style="display:block">', "<input>", "<textarea>", "<title>t</title>", '<td style="counter-increment:n">', "<frameset>", "<plaintext>"]
STYLES = ["tr:nth-child(3n) td{padding:9px 30px}", "tr:nth-child(even) td{font-size:17px}", "tr:nth-of-type(5n+1) td{letter-spacing:2px}", "tr:last-child td{font-size:30px;padding:20px}", "tr:nth-last-child(2) td{font-size:25px}",
          "tr:first-child td{font-size:24px}", ".x + tr td{padding-left:60px;color:#c00}", "tr + tr + tr td{padding-right:5px}", "td::before{content:open-quote}", ".x td{font-size:22px}", "td:empty{padding:20px}", "td:only-child{padding:30px}",
          "table{border-collapse:collapse}td{border:1px solid}", "tfoot td{border-top:5px solid green}", "thead th{border-bottom:3px solid}", "@page{margin:25mm 10mm;@top-center{content:'Report'}@bottom-right{content:counter(page) ' / ' counter(pages)}}", "td{padding:3px}", "tr:nth-child(even){background:#eee}", "tr{break-inside:auto}", "tr{break-inside:avoid}", "table{width:100%}", "table{table-layout:fixed;width:400px}",
          "@page{size:A5;margin:1cm;@bottom-center{content:counter(page)}}", "td:last-child{border-bottom:4px double red}", "tr:last-child td{border-bottom:6px solid}", "tbody{border:5px solid blue}", "table{margin:50px;border:9px solid}",
          "td{vertical-align:middle;height:30px}", "tr:first-child td{border-top:8px solid}", "thead{display:table-row-group}", "tfoot{display:table-row-group}", "td+td{direction:rtl}", "table{direction:rtl}", "p{margin:20px}",
          "td{overflow:hidden}", "html{font-size:20px}", "@page:left{margin:1cm 3cm 1cm 1cm}"]


# between two rows
BETWEEN = ["<!-- <tr><td>no -->", "<!-- a -- b -->", "<script>var row = '<tr><td>no</td></tr>';</script>", "<script>/* </tr> */</script>", "<template><tr><td>no</td></tr></template>", "<template>", "<noscript><tr><td>seen</noscript>", "\n\n   \n",
           "<form action=x>", "</form>", "<form><input type=hidden name=a value=b></form>", "<input type=hidden name=a>", "<input name=a value=shown>", "<caption>late caption</caption>", "<colgroup><col span=2 style='width:20px'></colgroup>",
           "<col style='width:200px'>", "</tbody><tbody>", "</tbody>", "<tbody style='background:#eef'>", "<thead><tr><th>late head</thead>", "<tfoot><tr><td>late foot</tfoot>", "<style>/* nothing */</style>", "<style media=screen>td{color:red}</style>", "<style>td{font-size:19px}</style>", "<link rel=stylesheet href=none.css>", "<meta name=author content=somebody>",
           "stray words", "&nbsp;", "<br>", "<p>stray</p>", "<tr></tr>", "<tr>", "</tr>", "<td>cell without a row", "</table><table>", "<hr>", "<a name=x></a>", "<select><option>one<option>two</select>"]
# in a cell, as people nest things
NESTED = ["<table><tr><td>in<td>side</table>", "<table border=1><tr><td>in<tr><td>side", "<table><tr><td><table><tr><td>deep</table></table>", "<table><caption>c</caption><tbody><tr><td>x</tbody></table>", "<form><input name=a value=typed><button>Go</button></form>",
          "<form><select><option>a<option selected>b</select><textarea>long\ntext</textarea>", "<div><div><div>unclosed", "<ul><li>one<ul><li>two", "<b><i><u>open", "<font color=red>old", "<nobr>no break at all here", "<bdo dir=rtl>turned round</bdo>",
          "<span dir=rtl>&#x5e9;&#x5dc;&#x5d5;&#x5dd; 12</span>", "<fieldset><legend>l</legend>f</fieldset>", "<details><summary>s</summary>hidden</details>", "<pre>  a\n  b\n</pre>", "<template><b>no</b></template>", "<script>document.write('</td>')</script>",
          "<object data=x>instead</object>", "<iframe src=x></iframe>", "<math><mi>x</mi></math>", "<svg width=20 height=9><text y=9>svg</text></svg>", "<svg width=20 height=9><defs><rect id=s width=9 height=9 /></defs></svg>", "<svg width=20 height=9><use href=#s /></svg>", "<center>mid</center>", "<dl><dt>t<dd>d</dl>",
          "<table width=100%><tr><td width=48%>in half<td width=48%>and half</table>", "<table><tr><td width=20%>a fifth<td>and the rest of it</table>", "<div style='white-space:nowrap'><img src=x align=left width=40 height=9>stays beside</div>",
          "<b style='-webkit-text-stroke:1px red'>edge</b>", "<span lang=ja>\u8acb\u6c42\u66f8\u306e\u7528</span>", "\u8acb\u6c42\u7528", "\u0915\u094d\u0937\u0947\u0924\u094d\u0930", "<div style='display:flex'><table><tr><td width=30%>flexible<td>two</table></div>"]
ARABIC = "\u0627\u0644\u0633\u0644\u0627\u0645 \u0639\u0644\u064a\u0643\u0645 \u0641\u0627\u062a\u0648\u0631\u0629 \u05e9\u05dc\u05d5\u05dd \u05d7\u05e9\u05d1\u05d5\u05e0\u05d9\u05ea \u0631\u0642\u0645 total 2027".split()


def page(number):
    r = random.Random(number)
    count, columns, wild = r.randint(9000, 13000), r.randint(3, 5), number % 4 == 0
    words = ARABIC + WORDS[:3] if r.random() < 0.2 else WORDS
    # rows as programs write them: all closed, none, or now and then
    closed = r.choice([0.0, 1.0, 1.0, 0.5])
    # cells over some rows all the way down, so that some of them lie where one piece ends and the next begins
    span = r.choice([0, 0, 0, 2, 3, 5, 9])
    gap = r.choice(["", "", "\n", "\n    "])
    rows = []
    for i in range(count):
        cells = [str(i)] + [" ".join(r.choice(words) for _ in range(r.randint(2, 6))) for _ in range(columns - 2)] + [str(r.randint(1, 99999))]
        end = "</td>" if r.random() < closed else ""
        row = [f"<td>{c}{end}" for c in cells]
        if span and i % (span + 2) == 0:
            row[1] = f"<td rowspan={span}>{cells[1]}{end}"
        elif span and i % (span + 2) < span:
            del row[1]
        rows.append("<tr>" + "".join(row) + ("</tr>" if end else ""))
    for _ in range(r.choice([0, 1, 1, 2, 3, 8, 40])):
        # all over the table, and more often at its two ends
        i = r.choice([r.randrange(count), r.randrange(count), r.randrange(60), count - 1 - r.randrange(60)])
        s, at = rows[i], r.randint(0, len(rows[i]))
        kind = r.random()
        if wild and kind < 0.15:
            rows[i] = s[:at] + s[at + r.randint(1, 9):]
        elif kind < 0.3:
            rows[i] = s + r.choice(BETWEEN if wild or r.random() < 0.1 else BETWEEN[:4] + BETWEEN[7:8])
        elif kind < 0.5:
            at = s.find("<td>", at) + 4 if s.find("<td>", at) >= 0 else 4 + s.find("<td>")
            rows[i] = s[:at] + r.choice(NESTED) + s[at:]
        else:
            at = at if wild else s.find(">", at) + 1 or len(s)
            rows[i] = s[:at] + r.choice(WILD + MILD if wild else MILD) + s[at:]
    # with a head that is wider than any row the columns stay the same when a row has a cell more
    head = "<thead><tr>" + "<th>h" * (columns + 5) + "</thead>" if not wild else r.choice(["", "<thead><tr>" + "<th>h" * columns + "</thead>", '<caption>cap</caption><colgroup><col style="width:90px"></colgroup>'])
    feet = "<tfoot><tr>" + "<td>foot" * columns + r.choice(["", "<tr>" + "<td>second" * columns]) + "</tfoot>"
    before, behind = r.choice([("", ""), ("", ""), ("", "</tbody>" + feet), (feet, "</tbody>")])
    behind += r.choice(["</table>", "</table><p>after", "", "</table>" + "<p>more words" * 200])
    table = r.choice(["<table>", "<table>", "<table border=1 cellpadding=3>", "<table dir=rtl>", '<table width="100%">'])
    return ("<!DOCTYPE html>" if r.random() < 0.9 else "") + "<html lang=en><meta charset=utf-8><title>T</title><style>" + "".join(r.sample(STYLES, r.randint(0, 5))) + "</style>" \
        + r.choice(["", "<h1>T</h1>", "before", '<div style="padding:9px;border:1px solid">', "<form action=x>", "<!-- c -->"]) + table + head + before + r.choice(["", "<tbody>"]) + gap.join(rows) + behind


def printed(binary, folder, name, text):
    """The status, the warnings, the words of each page, and the peak memory in KB."""
    out = folder / f"{name}.pdf"
    (folder / "page.html").write_text(text, encoding="utf-8", newline="")
    # the memory of a child counts from that of its parent on: a small program in between
    code = "import os,sys;p=os.posix_spawn(sys.argv[2],sys.argv[2:],os.environ);_,s,u=os.wait4(p,0);open(sys.argv[1],'w').write(str(u.ru_maxrss));sys.exit(os.waitstatus_to_exitcode(s)%256)"
    done = subprocess.run([sys.executable, "-I", "-S", "-c", code, folder / "memory", binary, "from-html", folder / "page.html", "-o", out, "--force"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=100)
    # macOS counts bytes
    memory = int((folder / "memory").read_text()) // (1024 if sys.platform == "darwin" else 1)
    words, drawings = [], []
    if done.returncode in (0, 6):
        found = json.loads(subprocess.run([binary, "words", "--json", out], capture_output=True, timeout=100).stdout)
        words = [[(w["text"], w["x0"], w["top"]) for w in p["words"]] for p in found["pages"]]
        drawings = drawn(out.read_bytes())
    return done.returncode, sorted(done.stderr.decode(errors="replace").replace(str(out), "").splitlines()), words, memory, drawings


def drawn(data):
    """What is painted on each page, colours and lines and all, line by line. With boxes in the margins a page laid out by pieces has several streams, each
    with a state of its own; and fonts and pictures have other numbers."""
    pdf = pdf_reader.Pdf(data)
    pages = []
    for ref in pdf.pages:
        contents = pdf.get(ref, "Contents")
        text = b"\n".join(pdf[c].data() for c in contents) if isinstance(contents, list) else contents.data()
        # letters have numbers in the order in which they come, and that is another one with boxes in the margins; the words are compared by themselves
        text = re.sub(rb"\((?:\\.|[^\\)])*\)", b"()", text, flags=re.S)
        lines = re.sub(rb"/[A-Z]\d+", b"/N", text).split(b"\n")
        seen = collections.Counter(line for line in lines if line and line not in (b"q", b"Q") and not line.startswith(b".75 0 0 -.75 0 "))
        # a stream of its own sets font, colour and pen anew: that they are set counts, not how often
        pages.append(collections.Counter({line: 1 if line.split(b" ")[-1] in (b"Tf", b"g", b"rg", b"G", b"RG", b"w", b"gs", b"J", b"j", b"d") else n for line, n in seen.items()}))
    return pages


def case(binary, number, keep):
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        text = page(number)
        a = printed(binary, folder, "pieces", text)
        b = printed(binary, folder, "whole", text.replace("<style>", "<style>x-none:has(x-none){color:red}", 1))
        if keep:
            pathlib.Path(f"build/rows-{number}.html").write_text(text, encoding="utf-8", newline="")
        wrong = ""
        if a[0] != b[0] or a[0] not in (0, 6):
            wrong = f"status {a[0]}, as a whole {b[0]}"
        elif a[1] != b[1]:
            wrong = f"says {a[1][:3]}, as a whole {b[1][:3]}"
        elif len(a[2]) != len(b[2]):
            wrong = f"{len(a[2])} pages, as a whole {len(b[2])}"
        else:
            wrong = next((f"other words on page {i + 1}" for i, (x, y) in enumerate(zip(a[2], b[2])) if sorted(x) != sorted(y)), "")
            if not wrong and a[4] != b[4]:
                k = next(i for i, (x, y) in enumerate(zip(a[4], b[4])) if x != y)
                wrong = f"painted otherwise on page {k + 1}: {list(a[4][k] - b[4][k])[:3]}, as a whole {list(b[4][k] - a[4][k])[:3]}"
        return number, wrong, a[3], b[3], len(text), len(a[2])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--binary", default="./pdfblood")
    parser.add_argument("--cases", type=int, default=60)
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--keep", action="store_true", help="keep the pages in build/")
    parser.add_argument("--show", action="store_true", help="tell the memory of every page")
    args = parser.parse_args()
    failures = by_pieces = 0
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for number, wrong, memory, whole, size, pages in pool.map(lambda n: case(args.binary, n, args.keep), range(args.first, args.first + args.cases)):
            small = memory < 55_000 and memory * 4 < whole * 3
            by_pieces += small
            if args.show:
                print(f"{number}: {size // 1000} KB, {pages} pages, {memory // 1024} MB, as a whole {whole // 1024} MB{', by pieces' if small else ''}")
            if wrong:
                failures += 1
                print(f"FAIL case {number}: {wrong}", flush=True)
    print(f"{args.cases} long tables, {failures} failures, {by_pieces} by pieces")
    return 1 if failures or args.cases >= 20 and by_pieces * 5 < args.cases else 0


if __name__ == "__main__":
    sys.exit(main())
