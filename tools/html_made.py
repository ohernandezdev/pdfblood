#!/usr/bin/env python3
"""Selectors must not see the boxes that the cascade makes: `::before`, `::after`, markers, first letters and the box around vertical text.
Makes random pages and selectors, and looks at each page twice, with such boxes and without: the same elements have to be chosen.
A third time every element has an attribute of its own, so that none can share the rules found for another: all styles have to be the same.

  blood build pdfblood.htmlstyle.main -o build/style_dump
  python3 -I tools/html_made.py build/style_dump [--first 0] [--cases 2000] [--jobs 4]
"""
import argparse
import concurrent.futures
import json
import pathlib
import random
import re
import subprocess
import tempfile

NAMES = ["p", "div", "b", "i", "ul", "li", "s", "*", "img"]
MADE = """*::before{content:"q"}.a::before{content:url(data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20width='9'%20height='9'/%3E) "x"}
*::after{content:"z"}.b::after{content:none}div::first-letter,p::first-letter,li::first-letter{font-size:20px}.v{writing-mode:vertical-rl}.c{display:list-item}"""


def compound(r, depth):
    out = r.choice(NAMES + [""] * 6)
    for _ in range(r.choice([0, 1, 1, 2])):
        k = r.randrange(10)
        if k == 0:
            out += "." + r.choice("abcv")
        elif k < 4:
            list_ = f" of {complex_(r, depth - 1)}" if depth > 0 and r.random() < .4 else ""
            out += f":nth-{r.choice(['', 'last-'])}child({r.choice(['1', '2', '2n', '2n+1', '-n+2', 'n+2'])}{list_})"
        elif k == 4:
            out += r.choice([":first-child", ":last-child", ":only-child", ":first-of-type", ":last-of-type", ":nth-of-type(2)", ":nth-last-of-type(2)"])
        elif k == 5:
            out += ":empty"
        elif k == 9:
            out += r.choice(["[class]", "[class~=a]", "[class^=b]", "[class='']", "#x", ":root"])
        elif depth > 0:
            inner = ",".join(complex_(r, depth - 1) for _ in range(r.choice([1, 1, 2])))
            out += f":has({r.choice(['', '', '> ', '+ ', '~ '])}{inner})" if k > 6 else f":{r.choice(['not', 'is'])}({inner})"
    return out or "*"


def complex_(r, depth):
    out = compound(r, depth)
    for _ in range(r.choice([0, 0, 1, 1, 2])):
        out += r.choice([" ", " > ", " + ", " ~ "]) + compound(r, depth)
    return out


def tree(r, depth):
    out = ""
    for _ in range(r.randrange(1, 5)):
        tag = r.choice(["p", "div", "b", "i", "ul", "li", "s", "img"] if depth > 0 else ["b", "i", "s", ""])
        words = r.choice(["", "", "word", "“w", " "])
        # a paragraph ends where a block begins, which is as good as any other tree
        inside = tree(r, depth - 1) if depth > 0 and tag != "img" and r.random() < .7 else words
        names = " ".join(c for c in "abcv" if r.random() < .15)
        out += (words if not tag else f'<img class="{names}">' if tag == "img" else f'<{tag} class="{names}">{inside}</{tag}>') + r.choice(["", "", " ", "t"])
    return out


def chosen(binary, page):
    with tempfile.NamedTemporaryFile(suffix=".html") as file:
        file.write(page.encode())
        file.flush()
        done = subprocess.run([binary, file.name], capture_output=True, timeout=60)
    if done.returncode:
        return done.stderr.decode(errors="replace").strip().splitlines()[0][:200]
    return [json.loads(line) for line in done.stdout.splitlines()]


def grounds(styles):
    return styles if isinstance(styles, str) else [s["background-color"] for s in styles]


def one(binary, number):
    r = random.Random(number)
    rules = [complex_(r, 2) for _ in range(12)]
    body = tree(r, 3)
    # a color for each rule; the later one wins
    sheet = "".join(f"{s}{{background-color:rgb({i + 1},0,{i})!important}}" for i, s in enumerate(rules))
    pages = [f"<!doctype html><meta charset=utf-8><style>{sheet}{made}</style><body>{body}" for made in ("", MADE)]
    count = iter(range(10**6))
    pages.append(pages[1].split("<body>")[0] + "<body>" + re.sub(r"<(\w+)", lambda m: f"<{m[1]} data-n={next(count)}", body))
    plain, made, apart = (chosen(binary, p) for p in pages)
    if grounds(plain) != grounds(made):
        return number, pages[1], made if isinstance(made, str) else plain if isinstance(plain, str) else "other elements are chosen"
    if made != apart:
        return number, pages[2], apart if isinstance(apart, str) else "an element has other styles among its kin"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("binary")
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--cases", type=int, default=2000)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        bad = [x for x in pool.map(lambda n: one(args.binary, n), range(args.first, args.first + args.cases)) if x]
    for number, page, words in sorted(bad, key=lambda x: len(x[1]))[:3]:
        print(f"case {number}: {words}\n    {page}")
    print(f"{args.cases} pages with selectors beside made boxes, {len(bad)} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
