"""How much room things ask for: every kind of content with every kind of width in every kind of container, against Chromium.

    blood build pdfblood.layoutdump.main -o build/layout_dump
    python3 tools/html_widths.py --record CHROMIUM AHEM.TTF PLACES.json    # needs playwright; about a minute
    python3 tools/html_widths.py PLACES.json AHEM.TTF [--show N] [--only TEXT]

A combination differs when some box in it is more than half a pixel wider, narrower or further to the side than in the browser.
Words are lost when they lie outside of a box that cuts, here but not there. `--show N` prints the first N of each kind of
difference, `--only TEXT` takes the combinations whose name holds TEXT, `--page NAME` prints the page of one."""

import argparse
import base64
import collections
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from html_layout import CLOSE, DUMP, PLACES  # noqa: E402

AT_ONCE = 150
SVG = "data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 width=%22{0}%22 height=%22{1}%22 viewBox=%220 0 {0} {1}%22/%3E"
BIG, SMALL = SVG.format(600, 300), SVG.format(120, 60)
SHAPE = "data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 200 100%22/%3E"

# what is inside; @ is the place of its style
INSIDE = {
    "img": f"<img src='{BIG}' @>",
    "img-small": f"<img src='{SMALL}' @>",
    "img-attr": f"<img src='{BIG}' width=600 height=300 @>",
    "img-attr-width": f"<img src='{SMALL}' width=400 @>",
    "img-shape": f"<img src='{SHAPE}' @>",
    "svg": "<svg viewBox='0 0 200 100' @></svg>",
    "svg-attr": "<svg viewBox='0 0 200 100' width=400 height=200 @></svg>",
    "svg-bare": "<svg @></svg>",
    "input": "<input @>",
    "button": "<button @>aaaa aaaa aaaa</button>",
    "select": "<select @><option>aaaa aaaa aaaa</select>",
    "textarea": "<textarea @></textarea>",
    "progress": "<progress @></progress>",
    "long-word": "<div @>aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa</div>",
    "words": "<div @>aaaa aaaa aaaa aaaa aaaa aaaa aaaa aaaa aaaa aaaa</div>",
    "nowrap": "<div class=n @>aaaa aaaa aaaa aaaa aaaa aaaa aaaa aaaa</div>",
    "hides": "<div class=h @>aaaa aaaa aaaa aaaa aaaa aaaa aaaa aaaa</div>",
    "pre": "<pre @>aaaa aaaa aaaa aaaa aaaa aaaa aaaa aaaa\naa</pre>",
    "table": "<table @><tr><td>aaaaaaaa aaaa<td>aaaa aaaa</table>",
    "grid": "<div class=g @><div>aaaaaaaa aaaa</div><div>aaaa aaaa</div></div>",
    "flex": "<div class=f @><div>aaaaaaaa aaaa</div><div>aaaa aaaa</div></div>",
    "inline-block": "<div class=i @>aaaa aaaa aaaa aaaa</div>",
    "float": "<div class=l @>aaaa aaaa aaaa aaaa</div>",
    "placed": "<div class=p @>aaaa aaaa aaaa aaaa</div>",
    "part": "<div @><div style='width:50%'>aaaa aaaa aaaa</div></div>",
}

EDGES = ";padding:0 6px;border:2px solid"
WIDTHS = [
    "", "width:200px", "width:50%", "width:100%", "width:calc(100% - 20px)", "width:calc(10px + 5%)", "width:min-content", "width:max-content", "width:fit-content",
    "max-width:100%", "max-width:50%", "max-width:calc(100% - 10px)", "max-width:60px", "max-width:min-content", "max-width:max-content", "max-width:fit-content",
    "width:400px;max-width:100%", "width:400px;max-width:50%", "width:400px;max-width:60px", "width:100%;max-width:60px", "width:50%;max-width:100%",
    "min-width:0", "min-width:150px", "min-width:50%", "min-width:calc(20px + 10%)", "min-width:min-content", "min-width:max-content", "min-width:fit-content",
    "width:400px;min-width:0", "width:20px;min-width:min-content", "max-width:100%;min-width:150px", "width:50%;min-width:80px",
    "height:40px", "height:50%", "max-width:100%;height:auto", "max-width:100%;height:40px", "width:auto;height:40px", "max-height:24px", "max-height:24px;min-height:30px;width:auto",
    "aspect-ratio:2/1", "aspect-ratio:2/1;height:40px", "aspect-ratio:2/1;width:50%", "aspect-ratio:3;max-width:100%", "aspect-ratio:2/1;min-height:50px",
    "width:400px;max-width:100%" + EDGES, "width:400px;max-width:100%;box-sizing:border-box" + EDGES, "width:50%" + EDGES, "width:100%;box-sizing:border-box" + EDGES, "min-width:0" + EDGES,
    "max-width:100%;box-sizing:border-box" + EDGES, "max-width:100%;margin:0 5px", "width:100%;padding:0 5%",
]

ROW = "<div>bb bb</div><div>cc</div>"
CARD = "<div>{X}</div>" + ROW


def grid(columns: str, inner: str, more: str = "") -> str:
    return f"<div class=c style='display:grid;gap:4px;grid-template-columns:{columns};{more}'>{inner}</div>"


def flex(style: str, items: str, more: str = "") -> str:
    return f"<div class='c {style}' style='display:flex;gap:4px;{more}'>{items}</div>"


# {X} is what is inside
CONTAINERS = {
    "grid-fr": grid("1fr 1fr 1fr", CARD),
    "grid-fr-item": grid("1fr 1fr 1fr", "{X}" + ROW),
    "grid-px-fr": grid("50px 1fr", CARD),
    "grid-minmax-0": grid("minmax(0,1fr) 1fr", CARD),
    "grid-minmax-px": grid("minmax(40px,90px) 1fr", CARD),
    "grid-auto": grid("auto auto", CARD),
    "grid-auto-item": grid("auto auto", "{X}" + ROW),
    "grid-auto-fit": grid("repeat(auto-fit,minmax(80px,1fr))", CARD),
    "grid-over-two": grid("1fr 1fr 1fr", "<div style='grid-column:span 2'>{X}</div>" + ROW),
    "flex-1": flex("one", CARD),
    "flex-1-item": flex("one", "{X}" + ROW),
    "flex-plain": flex("", CARD),
    "flex-plain-item": flex("", "{X}" + ROW),
    "flex-no-shrink": flex("firm", CARD),
    "flex-basis": flex("basis", CARD),
    "flex-wrap": flex("", CARD, "flex-wrap:wrap"),
    "flex-wrap-item": flex("", "{X}" + ROW, "flex-wrap:wrap"),
    "flex-column": flex("", CARD, "flex-direction:column"),
    "flex-column-item": flex("", "{X}" + ROW, "flex-direction:column"),
    "table": "<div class=c><table><tr><td>{X}<td>bb bb<td>cc</table></div>",
    "table-wide": "<div class=c><table style='width:100%'><tr><td>{X}<td>bb bb<td>cc</table></div>",
    "table-fixed": "<div class=c><table style='width:100%;table-layout:fixed'><tr><td>{X}<td>bb bb<td>cc</table></div>",
    "block": "<div class=c><div>{X}</div>bb bb</div>",
    "shrinks": "<div class=c><div class=i>{X}</div> bb bb</div>",
    "float": "<div class=c><div class=l>{X}</div>bb bb</div>",
    "placed": "<div class=c style='position:relative'><div class=p>{X}</div>bb bb</div>",
    "columns": "<div class=c style='columns:2;column-gap:4px'><div style='break-inside:avoid'>{X}</div>bb bb cc cc</div>",
    "nested": grid("1fr 1fr", "<div>" + flex("one", CARD) + "</div><div>dd dd</div>"),
}

HEAD = """<!DOCTYPE html>
<style>html{font:10px/1 Ahem}body{margin:0}section{display:flow-root;width:300px;margin-bottom:9px}pre,input,button,select,textarea{font:10px/1 Ahem;margin:0}
table{border-spacing:0}td{padding:1px;vertical-align:top}.n,.h{white-space:nowrap}.h{overflow:hidden}.g{display:grid;grid-template-columns:1fr 1fr}.f{display:flex}
.i{display:inline-block}.l{float:left}.p{position:absolute}.one>*{flex:1}.firm>*{flex-shrink:0}.basis>*{flex:1 1 60px}.cut>.c{overflow:hidden}</style>
"""


def combinations(only: str = "") -> list[tuple[str, str]]:
    out = []
    for i, (c, around) in enumerate(CONTAINERS.items()):
        for j, (k, inside) in enumerate(INSIDE.items()):
            for n, style in enumerate(WIDTHS):
                name = f"{c} / {k} / {style or 'none'}"
                if only in name:
                    # every other one cuts what sticks out
                    cut = " class=cut" if (n + i + j) % 2 else ""
                    out.append((name, f"<section{cut}>{around.replace('{X}', inside.replace('@', f'style={chr(34)}{style}{chr(34)}'))}</section>"))
    return out


def pages(found: list[tuple[str, str]]) -> list[str]:
    return [HEAD + "\n".join(h for _, h in found[i : i + AT_ONCE]) for i in range(0, len(found), AT_ONCE)]


def sections(places: dict) -> list[dict]:
    """The boxes and texts of each section, from its own corner."""
    out: list[dict] = []
    tops = []
    for b in places["boxes"]:
        if b[0] == "section":
            out.append({"boxes": [], "texts": []})
            tops.append(b[2])
        elif out and b[0] != "option":
            out[-1]["boxes"].append([b[0]] if len(b) == 1 else [b[0], round(b[1], 2), round(b[2] - tops[-1], 2), round(b[3], 2), round(b[4], 2)])
    return out


def lost(boxes: list, cut: bool) -> int:
    """Boxes of the neighbours that lie outside of a container that cuts."""
    if not cut or not boxes or len(boxes[0]) == 1:
        return 0
    left, right = boxes[0][1], boxes[0][1] + boxes[0][3]
    return sum(1 for b in boxes[1:] if len(b) > 1 and b[3] > 0 and (b[1] >= right - 1 or b[1] + b[3] <= left + 1))


def record(chromium: str, font: str, to: str, only: str) -> None:
    from playwright.sync_api import sync_playwright

    ahem = base64.b64encode(pathlib.Path(font).read_bytes()).decode()
    face = f"@font-face{{font-family:Ahem;src:url(data:font/ttf;base64,{ahem})}}"
    found = combinations(only)
    result: list[dict] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chromium, args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 800, "height": 600})
        for html in pages(found):
            page.set_content(html.replace("<style>", "<style>" + face, 1))
            page.evaluate("document.fonts.ready.then(() => 0)")
            page.evaluate("document.body.style.display='none';document.body.offsetHeight;document.body.style.display=''")
            result += sections(page.evaluate(PLACES))
        browser.close()
    assert len(result) == len(found)
    pathlib.Path(to).write_text("{\n" + ",\n".join(f"{json.dumps(n)}: {json.dumps(r['boxes'], separators=(',', ':'))}" for (n, _), r in zip(found, result)) + "\n}\n")
    print(f"{len(found)} combinations recorded")


def ours(html: str, fonts: str) -> list[dict]:
    p = subprocess.run([DUMP, "800", "600"], input=html.encode(), capture_output=True, timeout=60, env=os.environ | {"PDFBLOOD_FONTS": fonts})
    if p.returncode != 0:
        raise SystemExit(f"status {p.returncode}: {p.stderr.decode(errors='replace')[:300]}")
    return sections(json.loads(p.stdout))


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("places", nargs="*")
    a.add_argument("--record", action="store_true")
    a.add_argument("--only", default="")
    a.add_argument("--page")
    a.add_argument("--show", type=int, default=0)
    a.add_argument("--jobs", type=int, default=4)
    args = a.parse_args()
    if args.page is not None:
        print(HEAD + "\n".join(h for n, h in combinations() if n == args.page))
        return 0
    if args.record:
        record(*args.places[:3], args.only)
        return 0
    want = json.loads(pathlib.Path(args.places[0]).read_text())
    found = [x for x in combinations(args.only) if x[0] in want]
    with ThreadPoolExecutor(args.jobs) as pool, tempfile.TemporaryDirectory() as fonts:
        # fields are as wide as so many letters of their font, so it has to be the same one
        shutil.copy(args.places[1], fonts)
        got = [s for part in pool.map(lambda html: ours(html, fonts), pages(found)) for s in part]
    wide: dict = collections.defaultdict(list)
    high = gone = 0
    for (name, html), g in zip(found, got):
        w, b = want[name], g["boxes"]
        cut = "class=cut" in html[:20]
        if lost(b, cut) > lost(w, cut):
            gone += 1
            wide["words lost"].append((name, w, b))
        off = [i for i, (x, y) in enumerate(zip(w, b)) if len(x) != len(y) or len(x) > 1 and (abs(x[1] - y[1]) > CLOSE or abs(x[3] - y[3]) > CLOSE)]
        if len(w) != len(b) or off:
            wide[name.split(" / ")[1]].append((name, w, b))
        elif any(len(x) > 1 and (abs(x[2] - y[2]) > CLOSE or abs(x[4] - y[4]) > CLOSE) for x, y in zip(w, b)):
            high += 1
            wide["height only"].append((name, w, b))
    for k, v in sorted(wide.items(), key=lambda x: -len(x[1])):
        print(f"{k}: {len(v)}")
        for name, w, b in v[: args.show]:
            print(f"   {name}\n      browser {json.dumps([x[1:] for x in w])}\n      here    {json.dumps([x[1:] for x in b])}")
    other = sum(len(v) for k, v in wide.items() if k not in ("height only", "words lost"))
    print(f"{len(found)} combinations: {other} with another width, {high} with another height only, {gone} lose words")
    return 1 if other else 0


if __name__ == "__main__":
    sys.exit(main())
