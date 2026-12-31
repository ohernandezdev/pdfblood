#!/usr/bin/env python3
"""Makes pages of broken and hostile HTML and CSS, and checks that from-html neither crashes, hangs nor takes too much memory, and
that what it writes is a good PDF.

  python3 -I tools/html_fuzz.py [--binary ./pdfblood] [--cases 2000] [--first 0] [--jobs 4] [--qpdf PATH]

Case N is the same on every run. Files of failures stay in build/html-fuzz.
"""
import argparse
import base64
import collections
import concurrent.futures
import pathlib
import random
import re
import struct
import subprocess
import sys
import time
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cff2_font import with_cff2

TAGS = """html head body div p span a b i u em strong font table tr td th tbody thead tfoot caption col colgroup ul ol li dl dt dd h1 h2 h3 h6 pre
code br hr img svg g path rect circle text tspan use defs linearGradient stop clipPath mask pattern marker symbol foreignObject title desc math mi
select option optgroup input button textarea form fieldset legend details summary template script style noscript iframe object ruby rt rp
center nobr marquee plaintext xmp x-y section header footer figure sup sub q blockquote picture source label progress meter foreignObject foreignObject switch image textPath textPath text tspan""".split()
ATTRIBUTES = """class id style align valign width height colspan rowspan span border cellpadding cellspacing bgcolor color face size dir lang type
start value reversed href src nowrap hidden viewBox d x y r cx cy points transform fill stroke xlink:href alt background media rel max min low high optimum systemLanguage textLength lengthAdjust startOffset rotate transform-origin paint-order filter vector-effect""".split()
PROPERTIES = """display position float clear width height min-width max-width min-height max-height margin margin-left margin-top padding border
border-width border-radius border-collapse border-spacing font font-size font-family font-weight line-height letter-spacing word-spacing
text-align text-indent text-transform text-decoration white-space vertical-align color background background-image background-size
background-position background-repeat box-shadow text-shadow opacity transform transform-origin overflow z-index top left right bottom inset
flex flex-direction flex-wrap flex-basis flex-grow flex-shrink justify-content align-items align-self align-content order gap grid grid-area
grid-template grid-template-columns grid-template-rows grid-template-areas grid-column grid-row grid-auto-flow grid-auto-rows content
counter-reset counter-increment counter-set quotes list-style list-style-type break-before break-after break-inside page widows orphans
box-sizing object-fit aspect-ratio direction unicode-bidi writing-mode table-layout caption-side empty-cells tab-size word-break
overflow-wrap hyphens visibility columns column-span column-fill column-gap column-rule text-align-last min-inline-size grid-column-start all --a --b fill stroke stroke-dasharray stroke-width clip-path mix-blend-mode isolation box-decoration-break mask rotate scale translate appearance accent-color paint-order vector-effect transform-box x y cx cy r rx ry""".split()
VALUES = """0 1 -1 auto none normal inherit initial unset revert 1px -5px 1e9px 1e38px -1e38px 0.001px 100% -50% 1000% 1e9% 2em 1e6em 50vw 3ch 1fr
0fr 1e9fr block inline inline-block flex inline-flex grid inline-grid table inline-table table-row table-cell table-row-group table-caption
table-column list-item contents flow-root absolute relative fixed sticky left right both center justify hidden scroll page avoid always
nowrap pre pre-wrap break-all anywhere red transparent currentColor #123 #12345678 rgb(1,2,3) hsl(1e9,50%,50%) oklch(.5_.2_1e9)
url(x.png) url(data:image/png;base64,iVBORw0KGgo=) circle(40%) inset(1px_2px_round_3px) polygon(0_0,1e9px_0,50%_90%) ellipse(closest-side_9px_at_top) path("M0_0L9_9") multiply luminosity isolate clone slice linear-gradient(red,blue) radial-gradient(circle_at_1e9px_0,red,blue_0%)
conic-gradient(red,blue) repeating-linear-gradient(red_0,blue_0.0001px) var(--a) var(--b) var(--a,var(--b)) calc(1px_+_1e30%) calc(1/0)
min(1px,50%) clamp(1px,50%,3px) max(1e30px,1%) repeat(9999,1px) repeat(auto-fill,1px) repeat(auto-fill,minmax(0,1fr)) minmax(1px,1fr)
minmax(100px,auto) span_9999 1/-1 -9999 9999999 "a_b"_"c_a" "a_a"_"b_c" counter(c) counters(c,".") "q" "q" open-quote close-quote attr(class) "x"
c_1 c_99999999999 rotate(1rad) scale(0) scale(1e20) matrix(0,0,0,0,0,0) translate(1e30px,1e30%) solid dashed double 1px_solid 5px_double_red
serif monospace "No_Such_Font",serif bold 1 999 1000 decimal lower-roman upper-alpha hebrew all_small-caps 0_0_1e9px_red ltr rtl
isolate-override plaintext stretch space-between baseline dense column subgrid vertical-rl sideways-lr disclosure-open all windowtext .5 .01 100vh 297mm min-content max-content
fit-content non-scaling-stroke fill-box stroke url(#a) spacingAndGlyphs balance 2 super sub ellipsis collapse separate decimal-leading-zero subgrid cover contain fill 1/0 16/9""".split()
SELECTORS = """* div p .a .b #a td tr:nth-child(2n+1) :not(p) :is(a,b,.a) p>span p~p p+p div_div_div ::before ::after ::marker li::marker
:has(p) :root [class] [class~=a] :first-child :last-child :empty :nth-last-of-type(3n-1) :nth-child(-n+3_of_.a) a:hover .a::first-line &
*::first-line p::first-line div::first-line ::first-letter ::-webkit-progress-bar ::-webkit-progress-value ::-webkit-meter-bar foreignObject
:has(:nth-child(2)) body:has(:first-child.a)_em :has(~_:last-child) *:has(>_:nth-last-child(2_of_:not(.b))) *_+_*::before :empty_+_* li:has(+_li:last-of-type)::marker
*::before *::after li::before p::first-letter""".split()
WORDS = ["text ", "a", "\u05d0\u05d1 ", "\u0645\u0631 ", "\u4e2d\u6587", "\U0001f600", "e\u0301", "\u00ad", "\u200b", "\u202e", " ", "\n", "&amp;", "&#0;",
         "&#x10FFFF;", "&nope", "\u0915\u094d\u0937\u093f ", "\u0930\u094d", "\u09cb", "\u0d4e\u200d", "\u0c30\u0c4d\u0c15\u0c48", "\0", "Wort " * 30, "x" * 300, "\t", "\u2028", "12.50 "]


def value(r):
    return " ".join(r.choice(VALUES).replace("_", " ") for _ in range(r.choice([1, 1, 1, 2, 3, 4])))


def declarations(r, most=6):
    return ";".join(f"{r.choice(PROPERTIES)}:{value(r)}{'!important' if r.random() < .05 else ''}" for _ in range(r.randrange(most + 1)))


def rule(r, depth=0):
    k = r.random()
    if k < .75 or depth > 3:
        inner = declarations(r) + (";" + rule(r, depth + 1) if r.random() < .1 else "")
        return f"{','.join(r.choice(SELECTORS).replace('_', ' ') for _ in range(r.choice([1, 1, 2])))}{{{inner}}}"
    if k < .85:
        return f"@page {r.choice(['', ':first', 'a', ':left', 'a:right'])}{{size:{r.choice(['A4', 'A5 landscape', '1px 1px', '10mm 5000mm', '0 0', '50px'])};" \
               f"margin:{value(r)};@bottom-center{{content:counter(page) '/' counter(pages);{declarations(r, 3)}}}}}"
    head = r.choice(["@media print", "@media (min-width:1px)", "@media not all", "@supports (display:grid)", "@layer a", "@layer b, a", "@font-face", "@media ((("])
    return f"{head}{{{rule(r, depth + 1)}}}"


def element(r, depth):
    if depth <= 0 or r.random() < .3:
        return "".join(r.choice(WORDS) for _ in range(r.randrange(6)))
    tag = r.choice(TAGS)
    attributes = ""
    for _ in range(r.choice([0, 0, 1, 2, 3])):
        name = r.choice(ATTRIBUTES)
        text = declarations(r, 4) if name == "style" else r.choice(["a", "b", "a b", "#a", "0", "1", "3", "1000", "65535", "-1", "50%", "auto", "center", "M0 0L9 9Z", "0 0 1e9 1e-9", "url(#a)"])
        attributes += f' {name}="{text}"'
    inside = "".join(element(r, depth - 1) for _ in range(r.randrange(4)))
    return f"<{tag}{attributes}>{inside}" + (f"</{r.choice(TAGS) if r.random() < .1 else tag}>" if r.random() < .85 else "")


def table(r):
    rows = "".join("<tr>" + "".join(f"<td rowspan={r.choice([0, 1, 1, 2, 5, 65534])} colspan={r.choice([1, 1, 2, 7, 1000])} style='{declarations(r, 2)}'>{element(r, 1)}"
                                    for _ in range(r.randrange(6))) for _ in range(r.randrange(40)))
    return f"<table style='{declarations(r, 3)}'><thead><tr><th>{element(r, 1)}</thead>{rows}</table>"


def files():
    """Pictures and fonts of the tests, to be broken and put into pages."""
    root = pathlib.Path(__file__).resolve().parent.parent
    out = {"font": [p.read_bytes() for p in sorted((root / "tests" / "fonts").glob("*.ttf"))]}
    out["font"].append(with_cff2((root / "tests" / "fonts" / "axis.ttf").read_bytes()))
    grey = b"".join(b"\0" + bytes((x * 16 + y) % 256 for x in range(16)) for y in range(16))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(grey)) + chunk(b"IEND", b"")
    out["png"] = [png]
    # a frame with a clear colour that is a part of the whole, its rows in four passes: codes of four bits, begun anew before they grow
    codes = [c for y in range(12) for x in range(0, 12, 4) for c in (8, *((x + y + i) % 8 for i in range(4)))] + [9]
    bits = sum(c << 4 * i for i, c in enumerate(codes)).to_bytes(len(codes) // 2 + 1, "little")
    blocks = b"".join(bytes([len(bits[i:i + 50])]) + bits[i:i + 50] for i in range(0, len(bits), 50))
    out["gif"] = [b"GIF89a" + struct.pack("<HHBBB", 16, 16, 0xa2, 0, 0) + bytes(range(0, 240, 10)) + b"!\xf9\4\1\0\0\3\0" + b"," + struct.pack("<HHHHB", 2, 3, 12, 12, 0x40)
                  + b"\3" + blocks + b"\0;"]
    # 18 by 17 places with opacity, lossy and lossless
    out["webp"] = [base64.b64decode("UklGRqoAAABXRUJQVlA4WAoAAAAQAAAAEQAAEAAAQUxQSBsAAAABD/Ct/4iIQJBts+QA87c8xRgi+h+ewDoLTyAAVlA4IGgAAACQBACdASoSABEAPu1kq02pr6SiMBgMAfAdi"
                                    "WoAsR7jfjDgGAN/JCkCMvMEgNAA/vERAZvBX58Oc5i6WYaFZOrpeVk+5KzQxqubRhKa8IHQsjpNelrRZjt2WsF4KSFKoosoL0IRujcAAA=="),
                   base64.b64decode("UklGRmIAAABXRUJQVlA4TFYAAAAvEQAEELkyRPQ/BmLBZP7Q3SHUP/ofwYOCtm0kMyh/vtvuBTAOE0CQbVPP8Z3zatu2YeQpvZyBzMyzKldqI1rrDnENRkT8jnGTRQURe+aO9Yph3Df/JA==")]
    # the first picture inside a PDF of the tests
    for pdf in sorted((root / "tests").rglob("*jpeg.pdf")):
        data = pdf.read_bytes()
        at = data.find(b"\xff\xd8\xff")
        if at >= 0:
            out["jpeg"] = [data[at:data.find(b"endstream", at)][:60000]]
    out["svg+xml"] = [b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><defs><pattern id="p" width="2" height="2"><path d="M0 0h1v1z"/></pattern>'
                      b'<linearGradient id="g"><stop offset="0" stop-color="red"/></linearGradient></defs><use href="#u"/><g id="u" clip-path="url(#c)"><rect width="9"'
                      b' height="9" fill="url(#p)" transform="rotate(3) scale(2)"/><text x="1 2" dy="1em">ab<tspan fill="url(#g)">c</tspan></text></g><clipPath id="c">'
                      b'<circle r="4"/></clipPath><path d="M1 1C2 2 3 3 4 4S5 5 6 6Q1 2 3 4T5 6A1 2 3 0 1 7 8Z" stroke-dasharray="1 2" stroke="#123"/></svg>']
    return out


FILES = None


def broken(r, kind):
    global FILES
    FILES = FILES or files()
    if not FILES.get(kind):
        return "data:,"
    data = bytearray(r.choice(FILES[kind]))
    for _ in range(r.choice([0, 1, 3, 20])):
        k = r.randrange(len(data))
        if r.random() < .7:
            data[k] = r.choice([0, 1, 127, 128, 255, r.randrange(256)])
        else:
            del data[k:k + r.randrange(1, 9)]
    if r.random() < .15:
        data = data[:r.randrange(len(data))]
    return f"data:{'font/ttf' if kind == 'font' else 'image/' + kind};base64,{base64.b64encode(bytes(data)).decode()}"


def resources(r):
    text = "".join(f"<img src='{broken(r, r.choice(['png', 'jpeg', 'gif', 'webp', 'svg+xml']))}' style='{declarations(r, 2)}'>" for _ in range(r.randrange(1, 4)))
    if r.random() < .6:
        text += f"<style>@font-face{{font-family:F;src:url({broken(r, 'font')})}}</style><p style='font:20px F'>Wort AV fi 123 {element(r, 1)}</p>"
    return text + f"<div style=\"width:50px;height:50px;background:url({broken(r, 'png')}) {value(r)}\">x</div>"


def many(r):
    one = r.choice(["<div>", "<b>", "<table><tr><td>", "<ul><li>", "<span style='display:inline-block'>", "<div style='display:flex'>", "<div style='display:grid'>",
                    "<div style='float:left'>", "<div style='position:absolute'>", "<p>x", "<a href=x><p>y", "<svg><g>", "<div style='columns:2'>", "<div style='position:fixed'>a", "<q>",
                    "<div style='padding:1px 1%'>", "<fieldset>", "<sup>", "<div style='page-break-after:always'>z</div>", "<br>", "<hr>", "<svg><foreignObject width=50 height=50>",
                    "<svg id=a><use href=#a /><foreignObject width=9 height=9>x", "<progress value=1>", "<style>@page{margin:1px}@page:first{margin:2px}</style>"])
    return one * r.choice([10, 100, 600, 3000]) + "x"


OLD = [("shift_jis", 0x3041, 0x30ff), ("euc-jp", 0x4e00, 0x5fff), ("iso-2022-jp", 0x3041, 0x30ff), ("gbk", 0x4e00, 0x9fa5), ("gb18030", 0x3400, 0xffff), ("big5", 0x4e00, 0x9fa5),
       ("euc-kr", 0xac00, 0xd7a3), ("koi8-r", 0x410, 0x44f), ("windows-1256", 0x621, 0x64a), ("utf-16", 0x20, 0xd7ff)]


def page(number):
    r = random.Random(number)
    css = "\n".join(rule(r) for _ in range(r.randrange(12)))
    body = "".join(r.choice([lambda: element(r, 5), lambda: element(r, 3), lambda: table(r), lambda: many(r), lambda: resources(r)])() for _ in range(r.randrange(1, 5)))
    text = f"{r.choice(['<!doctype html>', '', '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN" "http://www.w3.org/TR/html4/loose.dtd">'])}<style>{css}</style>{body}"
    data = bytearray(text.encode("utf-8", "surrogatepass"))
    if number % 6 == 0:
        # an old encoding, with letters that it has, and here and there with bytes that it has not
        codec, first, last = r.choice(OLD)
        words = ["".join(chr(r.randrange(first, last)) for _ in range(r.randrange(1, 9))) for _ in range(20)]
        text = re.sub("x+|word", lambda m: r.choice(words) if r.random() < .3 else m[0], text)
        name = r.choice([codec] * 8 + ["x-unknown", "iso-2022-kr", "utf-16", ""])
        head = r.choice([f"<meta charset={name}>", f"<meta http-equiv=content-type content='text/html; charset={name}'>", f"<?xml version='1.0' encoding='{name}'?>"])
        data = bytearray((head + text).encode(codec, "ignore"))
        for _ in range(r.choice([0, 0, 1, 20])):
            k = r.randrange(len(data))
            data[k:k] = r.randbytes(r.randrange(1, 4))
    if r.random() < .4:
        for _ in range(r.randrange(1, 30)):
            k = r.randrange(len(data))
            how = r.random()
            if how < .4:
                data[k] = r.randrange(256)
            elif how < .7:
                del data[k:k + r.randrange(1, 20)]
                data = data or bytearray(b"x")
            else:
                a = r.randrange(len(data))
                data[k:k] = data[a:a + r.randrange(1, 60)]
    if r.random() < .1:
        data = data[:r.randrange(len(data) + 1)]
    return bytes(data)


def limits():
    import resource
    most = resource.getrlimit(resource.RLIMIT_AS)[1]
    most = 8 << 30 if most == resource.RLIM_INFINITY else min(most, 8 << 30)
    resource.setrlimit(resource.RLIMIT_AS, (most, most))


def one(args, number):
    folder = args.folder
    out = folder / f"{number}.pdf"
    data = page(number)
    start = time.monotonic()
    try:
        done = subprocess.run([args.binary, "from-html", "-", "-o", out, "--force", "--max-memory", "1G"], input=data, capture_output=True, timeout=args.seconds,
                              preexec_fn=None if sys.platform == "win32" else limits)
    except subprocess.TimeoutExpired:
        (folder / f"{number}.html").write_bytes(data)
        return number, "hang", ""
    seconds = time.monotonic() - start
    problem = ""
    if done.returncode == 4 and (b"limit_exceeded" in done.stderr or b"the page is in the encoding" in done.stderr):
        # refused in good order: a page that asks for more than there is, or in an encoding that nobody knows
        return number, "", f"-{seconds:.2f}"
    if done.returncode not in (0, 6):
        problem = f"exit {done.returncode}"
    elif args.qpdf and number % args.every == 0:
        checked = subprocess.run([args.qpdf, "--check", out], capture_output=True, timeout=60)
        if checked.returncode:
            problem = "bad PDF"
            done = checked
    if problem:
        (folder / f"{number}.html").write_bytes(data)
    out.unlink(missing_ok=True)
    return number, problem, done.stderr.decode(errors="replace").strip().splitlines()[-1][:200] if problem and done.stderr else f"{seconds:.2f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--binary", default="./pdfblood")
    parser.add_argument("--cases", type=int, default=2000)
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--seconds", type=float, default=20)
    parser.add_argument("--qpdf")
    parser.add_argument("--every", type=int, default=20, help="check every so manieth output with qpdf")
    parser.add_argument("--folder", type=pathlib.Path, default=pathlib.Path("build/html-fuzz"))
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    problems, slowest, refused = collections.defaultdict(list), (0.0, 0), 0
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for number, problem, text in pool.map(lambda n: one(args, n), range(args.first, args.first + args.cases)):
            if problem:
                problems[problem, text].append(number)
            else:
                refused += text.startswith("-")
                slowest = max(slowest, (abs(float(text)), number))
    for (problem, text), numbers in sorted(problems.items(), key=lambda p: -len(p[1])):
        print(f"{problem}: {len(numbers)} cases, such as {numbers[:6]}: {text}")
    print(f"{args.cases} cases, {sum(map(len, problems.values()))} failures, {refused} refused for their size or encoding, slowest {slowest[0]:.2f} s (case {slowest[1]})")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
