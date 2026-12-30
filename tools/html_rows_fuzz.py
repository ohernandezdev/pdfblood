"""Long tables with random damage, laid out piece by piece and as a whole.

A page of more than 400 KB that is mostly one table is laid out some hundred rows at a time, but never with `--tagged`. So every page is printed in both ways:
the exit status, the warnings and the words of every page have to be the same. Some of the damage is what HTML moves to another place, or what makes a row
depend on others; then the program has to see that by itself and take the page as a whole. At least a fifth of the pages have to go by pieces, which their
memory shows, or this would test nothing.

  html_rows_fuzz.py --cases 200
  html_rows_fuzz.py --first 2045 --cases 1 --keep
"""
import argparse
import concurrent.futures
import json
import os
import pathlib
import random
import subprocess
import sys
import tempfile

WORDS = "alpha beta house river stone amount of the in".split()
# what a row can hold as it is
MILD = ["<td rowspan=2>", "<td rowspan=7>", "<td colspan=3>", "<td colspan=2 rowspan=3>", "</td>", "</tr>", "<b>", "<b>x</b>", "<i><b>y</i></b>", "<p>para</p>", "<div>box</div>", "<br>", "&#x202e;abc",
        "&#x627;&#x628;", "&#x10fffd;", "text and more text", "<ul><li>one<li>two</ul>", "<img src=x alt=y>", '<tr style="display:none">', '<tr style="break-before:page">', '<tr style="break-after:avoid">',
        '<tr style="height:90px">', '<tr style="height:700px">', '<td style="float:left">f', '<td style="width:300px">w', '<td style="font-size:60px">big', '<td style="border:6px solid red">b',
        '<tr style="background:#fcc"><td>', '<td style="padding:30px">p', "<h2>head</h2>", '<td style="vertical-align:bottom">', "<td><table><tr><td>in<td>ner</table>", "<tr hidden>",
        "<td nowrap>" + "long words " * 30, "<td>" + "W" * 90, "<!-- c -->", "<svg width=9 height=9><rect width=9 height=9></svg>", '<td style="overflow:auto;height:20px">' + "much text " * 30]
# what moves things, ends the table or counts for the whole page
WILD = ["<td rowspan=0>", "<td rowspan=70>", "<td colspan=0>", "<tbody>", "</tbody>", "</table>", "<table><tr><td>in", "</b>", "<p>", "</div>", "<div>", "<a href=x>", "</a>", "<a href=#x>to</a>", "<form>", "<select><option>", "<template>",
        "</template>", "<!--", "-->", "<style>td{color:red}</style>", "<script>", "</script>", "<caption>c</caption>", "<col>", "<thead><tr><th>h</thead>", "<tfoot><tr><td>f</tfoot>", "\0", "<body style='font-size:9px'>", "<html lang=de>",
        '<tr style="position:relative;height:90px">', '<td style="position:absolute">', '<tr style="display:block">', "<input>", "<textarea>", "<title>t</title>", '<td style="counter-increment:n">', "<frameset>", "<plaintext>"]
STYLES = ["table{border-collapse:collapse}td{border:1px solid}", "td{padding:3px}", "tr:nth-child(even){background:#eee}", "tr{break-inside:auto}", "tr{break-inside:avoid}", "table{width:100%}", "table{table-layout:fixed;width:400px}",
          "@page{size:A5;margin:1cm;@bottom-center{content:counter(page)}}", "td:last-child{border-bottom:4px double red}", "tr:last-child td{border-bottom:6px solid}", "tbody{border:5px solid blue}", "table{margin:50px;border:9px solid}",
          "td{vertical-align:middle;height:30px}", "tr:first-child td{border-top:8px solid}", "thead{display:table-row-group}", "tfoot{display:table-row-group}", "td+td{direction:rtl}", "table{direction:rtl}", "p{margin:20px}",
          "td{overflow:hidden}", "html{font-size:20px}", "@page:left{margin:1cm 3cm 1cm 1cm}"]


def page(number):
    r = random.Random(number)
    count, columns, wild = r.randint(9000, 13000), r.randint(3, 5), number % 4 == 0
    rows = []
    for i in range(count):
        cells = [str(i)] + [" ".join(r.choice(WORDS) for _ in range(r.randint(2, 6))) for _ in range(columns - 2)] + [str(r.randint(1, 99999))]
        rows.append("<tr>" + "".join(f"<td>{c}" for c in cells))
    for _ in range(r.choice([0, 1, 1, 2, 3, 8, 40])):
        # all over the table, and more often at its two ends
        i = r.choice([r.randrange(count), r.randrange(count), r.randrange(60), count - 1 - r.randrange(60)])
        s, at = rows[i], r.randint(0, len(rows[i]))
        if wild and r.random() < 0.2:
            rows[i] = s[:at] + s[at + r.randint(1, 9):]
            continue
        at = at if wild else s.find(">", at) + 1 or len(s)
        rows[i] = s[:at] + r.choice(WILD + MILD if wild else MILD) + s[at:]
    # with a head that is wider than any row the columns stay the same when a row has a cell more
    head = "<thead><tr>" + "<th>h" * (columns + 5) + "</thead>" if not wild else r.choice(["", "<thead><tr>" + "<th>h" * columns + "</thead>", '<caption>cap</caption><colgroup><col style="width:90px"></colgroup>'])
    foot = r.choice(["", "</tbody><tfoot><tr>" + "<td>foot" * columns + "</tfoot>"]) + r.choice(["</table>", "</table><p>after", "", "</table>" + "<p>more words" * 200])
    return ("<!DOCTYPE html>" if r.random() < 0.9 else "") + "<html lang=en><meta charset=utf-8><title>T</title><style>" + "".join(r.sample(STYLES, r.randint(0, 5))) + "</style>" \
        + r.choice(["", "<h1>T</h1>", "before", '<div style="padding:9px;border:1px solid">']) + "<table>" + head + r.choice(["", "<tbody>"]) + "".join(rows) + foot


def printed(binary, folder, name, *extra):
    """The status, the warnings, the words of each page, and the peak memory in KB."""
    out = folder / f"{name}.pdf"
    # the memory of a child counts from that of its parent on: a small program in between
    code = "import os,sys;p=os.posix_spawn(sys.argv[1],sys.argv[1:],os.environ);_,s,u=os.wait4(p,0);print(u.ru_maxrss,file=open(3,'w'));sys.exit(os.waitstatus_to_exitcode(s)%256)"
    read, write = os.pipe()
    done = subprocess.run([sys.executable, "-I", "-S", "-c", "import os;os.dup2(int(__import__('sys').argv.pop(1)),3);" + code, str(write), binary, "from-html", folder / "page.html", "-o", out, "--force", *extra],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, pass_fds=(write, 3) if write != 3 else (3,), timeout=100)
    os.close(write)
    with os.fdopen(read) as f:
        # macOS counts bytes
        memory = int(f.read() or 0) // (1024 if sys.platform == "darwin" else 1)
    words = []
    if done.returncode in (0, 6):
        found = json.loads(subprocess.run([binary, "words", "--json", out], capture_output=True, timeout=100).stdout)
        words = [[(w["text"], w["x0"], w["top"]) for w in p["words"]] for p in found["pages"]]
    return done.returncode, sorted(done.stderr.decode(errors="replace").replace(str(out), "").splitlines()), words, memory


def same_words(one, other):
    """With tags a word can stand a few hundredths of a point elsewhere."""
    left = {}
    for text, x, y in one:
        left.setdefault(text, []).append((x, y))
    for text, x, y in other:
        near = [p for p in left.get(text, []) if abs(p[0] - x) < 0.06 and abs(p[1] - y) < 0.06]
        if not near:
            return False
        left[text].remove(near[0])
    return not any(left.values())


def case(binary, number, keep):
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        text = page(number)
        (folder / "page.html").write_text(text, encoding="utf-8", newline="")
        a, b = printed(binary, folder, "pieces"), printed(binary, folder, "whole", "--tagged")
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
            wrong = next((f"other words on page {i + 1}" for i, (x, y) in enumerate(zip(a[2], b[2])) if not same_words(x, y)), "")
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
            # as a whole a page takes about as much as with tags, by pieces less than half of it
            small = memory < 55_000 and memory * 3 < whole * 2
            by_pieces += small
            if args.show:
                print(f"{number}: {size // 1000} KB, {pages} pages, {memory // 1024} MB, as a whole with tags {whole // 1024} MB{', by pieces' if small else ''}")
            if wrong:
                failures += 1
                print(f"FAIL case {number}: {wrong}", flush=True)
    print(f"{args.cases} long tables, {failures} failures, {by_pieces} by pieces")
    return 1 if failures or args.cases >= 20 and by_pieces * 5 < args.cases else 0


if __name__ == "__main__":
    sys.exit(main())
