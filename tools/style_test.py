#!/usr/bin/env python3
"""Compares computed styles with those of Chromium, element by element.

  python3 -I tools/style_test.py DUMP CHROMIUM PAGE.html... [--show N]

DUMP is the program of `blood build pdfblood.probes.main`, CHROMIUM a headless shell.
"""
import argparse
import collections
import json
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from chromium import Browser

WORDS = {"FlowRoot": "flow-root", "RowGroup": "table-row-group", "HeaderGroup": "table-header-group", "FooterGroup": "table-footer-group",
         "Row": "table-row", "Cell": "table-cell", "Column": "table-column", "ColumnGroup": "table-column-group", "Caption": "table-caption",
         "PreWrap": "pre-wrap", "PreLine": "pre-line", "NoWrap": "nowrap", "BreakSpaces": "break-spaces", "TextTop": "text-top",
         "TextBottom": "text-bottom", "BlockLeft": "-webkit-left", "BlockRight": "-webkit-right", "BlockCenter": "-webkit-center",
         "Between": "space-between", "Around": "space-around", "Evenly": "space-evenly"}

COLLECT = """(P=>{const o=[],x=new OffscreenCanvas(1,1).getContext('2d',{willReadFrequently:true}),known={};
const plain=c=>{if(c.startsWith('rgb'))return c;if(!(c in known)){x.clearRect(0,0,1,1);x.fillStyle=c;x.fillRect(0,0,1,1);const [r,g,b,a]=x.getImageData(0,0,1,1).data;
known[c]=a==255?`rgb(${r}, ${g}, ${b})`:`rgba(${r}, ${g}, ${b}, ${+(a/255).toFixed(3)})`}return known[c]};
for(const e of document.querySelectorAll('*')){const s=getComputedStyle(e),r={tag:e.localName};
for(const p of P)r[p]=p.endsWith('color')?plain(s.getPropertyValue(p)):s.getPropertyValue(p);o.push(r)}return JSON.stringify(o)})(%s)"""


def word(value):
    value = re.sub(r"^[A-Z][A-Za-z]*\.(?=[A-Z])", "", value)
    if value in WORDS:
        return WORDS[value]
    if re.fullmatch(r"[A-Z][A-Za-z]*", value):
        return re.sub(r"(?<!^)([A-Z])", r"-\1", value).lower()
    return value


def close(a, b):
    """Numbers may differ by rounding."""
    na, nb = (re.findall(r"-?\d+\.?\d*(?:e-?\d+)?", x) for x in (a, b))
    if re.sub(r"-?\d+\.?\d*(?:e-?\d+)?", "#", a) != re.sub(r"-?\d+\.?\d*(?:e-?\d+)?", "#", b):
        return False
    return all(abs(float(x) - float(y)) <= max(0.02, abs(float(y)) * 0.0005) for x, y in zip(na, nb))


def same(name, ours, theirs, element):
    ours, theirs = word(ours), theirs.replace('"', "")
    if ours == theirs or close(ours, theirs):
        return True
    if name.endswith("color"):
        a, b = (list(map(float, re.findall(r"[\d.]+", x))) + [1.0] for x in (ours, theirs))
        # one step of rounding; and what is nearly transparent has no exact colour
        return abs(a[3] - b[3]) < 0.006 and (all(abs(x - y) <= 1 + 1.5 * (b[3] < 1) / max(b[3], 0.01) for x, y in zip(a[:3], b[:3])) or b[3] == 0)
    if name == "letter-spacing" and "%" in theirs or name == "font-style" and theirs.startswith("oblique"):
        return True
    if name == "float" and theirs.startswith("inline-"):
        return True
    if name == "border-spacing" and ours.split()[0] == theirs:
        return True
    if name == "break-inside" and element["tag"] == "tr":
        return True  # rows are kept whole by our default sheet
    if name.startswith(("margin", "padding", "text-indent", "max-width")) and ("%" in ours or ours == "auto" or "math" in ours):
        return True  # a browser gives the used value
    if name == "display" and theirs in ("block", "inline-block") and element["tag"] in ("summary", "button", "input", "select", "textarea"):
        return True
    if name == "text-align" and {ours, theirs} <= {"start", "left"}:
        return True
    if name == "font-family" and (theirs == "Times New Roman" and ours == "" or ours.lower() == theirs.lower()):
        return True
    if name == "justify-content" and ours == "normal":
        return theirs == "normal"
    if name in ("break-before",) and ours == "page" and theirs in ("page", "always"):
        return True
    return ours == "math"


def one(dump, browser, path):
    path = pathlib.Path(path).resolve()
    done = subprocess.run([dump, "style", path], capture_output=True, timeout=60)
    if done.returncode:
        return path, None, done.stderr.decode(errors="replace")
    ours = [json.loads(line) for line in done.stdout.decode("utf-8", "replace").splitlines()]
    properties = [k for k in ours[0] if k not in ("tag", "line", "n")]
    # a sheet of A4
    browser.call("Emulation.setDeviceMetricsOverride", width=794, height=1123, deviceScaleFactor=3.125, mobile=False)
    browser.open(f"file://{path}")
    answer = browser.call("Runtime.evaluate", expression=COLLECT % json.dumps(properties), returnByValue=True)
    return path, compare(ours, json.loads(answer["result"]["value"])), ""


def compare(ours, theirs):
    differences, counted = [], 0
    for o in ours:
        # none where the browser made another tree, which the tests of the parser would show
        k = int(o["n"]) - 1
        if k >= len(theirs) or theirs[k]["tag"].lower() != o["tag"].lower():
            continue
        t = theirs[k]
        if word(o["display"]) == "none" and t["display"] == "none":
            continue
        for name, value in t.items():
            if name == "tag":
                continue
            counted += 1
            side = re.fullmatch(r"border-(\w+)-color", name)
            # sunk and raised borders without a colour get the shades that browsers paint, which their style does not tell
            if side and (o[f"border-{side[1]}-width"] == "0px" or word(o[f"border-{side[1]}-style"]) in ("inset", "outset", "groove", "ridge")):
                continue
            if not same(name, o[name], value, o):
                differences.append((name, o["tag"], o["line"], word(o[name]), value))
    return counted, differences


def ask(chromium, expression):
    """What a browser says to a line of script, for looking things up."""
    browser = Browser(chromium)
    try:
        return browser.call("Runtime.evaluate", expression=expression, returnByValue=True)["result"].get("value")
    finally:
        browser.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dump")
    parser.add_argument("chromium")
    parser.add_argument("pages", nargs="+")
    parser.add_argument("--show", type=int, default=12)
    parser.add_argument("--part", default="1/1", help="one of several independent parts, such as 2/3")
    args = parser.parse_args()
    part, parts = map(int, args.part.split("/"))
    args.pages = args.pages[part - 1 :: parts]
    browser = Browser(args.chromium)
    try:
        results = [one(args.dump, browser, p) for p in args.pages]
    finally:
        browser.close()
    total = wrong = 0
    kinds = collections.Counter()
    samples = {}
    for path, result, error in results:
        if result is None:
            print(f"{path.parent.name}: {error}")
            continue
        total += result[0]
        wrong += len(result[1])
        for name, tag, line, a, b in result[1]:
            kinds[name, tag] += 1
            samples.setdefault((name, tag), f"{path.parent.name}:{line} ours {a!r}, browser {b!r}")
    for key, n in kinds.most_common(args.show):
        print(f"{n:6} {key[0]} of <{key[1]}>: {samples[key]}")
    print(f"{total - wrong} of {total} values equal ({100 * (total - wrong) / max(total, 1):.3f} %) on {len(results)} pages")


if __name__ == "__main__":
    main()
