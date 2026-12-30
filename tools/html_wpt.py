"""The reference tests of the web-platform tests that belong to layout and need no script.

  html_wpt.py --choose WPT            writes tests/html_layout/wpt.txt: the tests, chosen by the rules below, not by results
  html_wpt.py WPT [PART...] [--of N/M] [--show]
                                      runs them: a test passes when it paints the same pixels as its reference, on
                                      the pages that count
  html_wpt.py WPT --pixels TEST OUT   writes test and reference as PNG, to look at

WPT is a checkout of https://github.com/web-platform-tests/wpt. Both pages of a test go through our own parser, cascade and
layout; what layout gives to painting is drawn here with squares for characters, as in the font Ahem that these tests use.
Pages in XHTML are written as HTML first, and style sheets and pictures are put into the page, because their addresses begin at
the root of a server.
"""

import argparse
import base64
import collections
import io
import json
import mimetypes
import os
import pathlib
import re
import subprocess
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIST = ROOT / "tests" / "html_layout" / "wpt.txt"
DUMP = [os.environ.get("PDFBLOOD_PROBES", str(ROOT / "build" / "probes")), "layout"]

# Where the parts that layout has are tested.
FOLDERS = [
    "css/CSS2/normal-flow", "css/CSS2/margin-padding-clear", "css/CSS2/tables", "css/CSS2/floats", "css/CSS2/floats-clear",
    "css/CSS2/positioning", "css/css-tables", "css/css-flexbox", "css/css-grid",
]
# Of these only the tests that print, as pages are what we break into.
PRINT_FOLDERS = ["css/css-break", "css/css-page", "css/css-flexbox", "css/css-grid", "css/css-tables"]

# What HTML to PDF does not do, by its name in the page or one of its style sheets. A test that names one is not chosen.
OUTSIDE = re.compile(
    r"<script|<(input|button|select|textarea|fieldset|legend|iframe|object|embed|video|audio|canvas|meter|progress|details|"
    r"dialog|frameset|marquee|ruby|math)\b|reftest-wait|"
    r"writing-mode|text-orientation|column-(count|width|span|fill|rule)|\bcolumns\s*:|subgrid|grid-lanes|masonry|"
    r"\bcontain(er)?(-[a-z]+)*\s*:|content-visibility|\bzoom\s*:|shape-outside|::?first-(letter|line)|animation|transition|"
    r"overflow(-[xy])?\s*:\s*(scroll|auto)|scrollbar|scroll-|line-clamp|-webkit-box|anchor|sticky|\bmask|filter\s*:|"
    r"will-change|clip-path|text-box|initial-letter|::(backdrop|selection|placeholder|part|slotted)|interpolate-size|"
    r"calc-size|\battr\(|@(supports|layer|scope|container|property|starting-style|import|counter-style)|:has\(|"
    r"perspective|preserve-3d|backface|rotate[xy3]|\bcontent\s*:\s*[^;}]*(element|leader|target)|running\(|"
    r"box-decoration-break|margin-trim|reading-flow|stretch\b(?=[^;}]*\bsize)|-webkit-fill-available|line-break|ch\b(?<=\dch)|"
    r"\bic\b|\bbalance\b|page-orientation|bleed|marks\s*:|string-set|hyphens|text-emphasis|justify-self\s*:\s*anchor|clip\s*:\s*rect|"
    r"(min|max|)-?(inline|block)-size\s*:\s*stretch|(width|height)\s*:\s*stretch",
    re.I,
)
# Pages of a test that are none themselves, and tests of what is not agreed yet.
CRASH = re.compile(r"-(crash|manual|ref|notref)\b|\btentative\b|/(reference|support|resources|tools)/")
# What a print test gets when it says nothing: 5 by 3 inches, half an inch around.
SHEET = (480, 288, 48)


def head_of(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def link_of(text: str, kind: str) -> str | None:
    for tag in re.findall(r"<link\b[^>]*>", text, flags=re.I | re.S):
        if re.search(rf"rel\s*=\s*[\"']?{kind}\b", tag, re.I):
            m = re.search(r"href\s*=\s*(\"([^\"]*)\"|'([^']*)'|([^\s>]+))", tag, re.I)
            if m:
                return (m[2] or m[3] or m[4] or "").strip()
    return None


def style_sheets(wpt: pathlib.Path, path: pathlib.Path, text: str) -> str:
    out = ""
    for tag in re.findall(r"<link\b[^>]*>", text, flags=re.I | re.S):
        if re.search(r"rel\s*=\s*[\"']?stylesheet", tag, re.I):
            m = re.search(r"href\s*=\s*[\"']?([^\"'\s>]+)", tag, re.I)
            if m and (p := local(wpt, path, m[1])) and p.exists():
                out += p.read_text("utf-8", "replace")
    return out


def local(wpt: pathlib.Path, page: pathlib.Path, url: str) -> pathlib.Path | None:
    url = urllib.parse.unquote(url.split("#")[0].split("?")[0])
    if re.match(r"[a-z][a-z0-9+.-]*:", url, re.I) or not url:
        return None
    return wpt / url.lstrip("/") if url.startswith("/") else (page.parent / url)


def choose(wpt: pathlib.Path) -> None:
    chosen, skipped = [], collections.Counter()
    folders = [(f, False) for f in FOLDERS] + [(f, True) for f in PRINT_FOLDERS]
    for folder, printing in folders:
        for path in sorted((wpt / folder).rglob("*")):
            if path.suffix not in (".html", ".htm", ".xht", ".xhtml"):
                continue
            name = str(path.relative_to(wpt))
            if CRASH.search(name) or printing != bool(re.search(r"-print\b", path.name)):
                continue
            text = head_of(path.read_text("utf-8", "replace"))
            target = link_of(text, "match")
            if not target:
                skipped["no reference that must be the same"] += 1
                continue
            ref = local(wpt, path, target)
            if not ref or not ref.exists():
                skipped["reference in a folder that is not in the checkout"] += 1
                continue
            both = text + style_sheets(wpt, path, text)
            rtext = head_of(ref.read_text("utf-8", "replace"))
            found = OUTSIDE.search(both) or OUTSIDE.search(rtext + style_sheets(wpt, ref, rtext))
            if found:
                skipped["names " + found[0].strip().lower()[:24]] += 1
                continue
            chosen.append(name)
    chosen = sorted(set(chosen))
    commit = subprocess.run(["git", "-C", str(wpt), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    lines = [
        "# Reference tests of the web-platform tests for layout, chosen by the rules in tools/html_wpt.py before any was run.",
        f"# Checkout: {commit}",
    ]
    LIST.write_text("\n".join(lines + chosen) + "\n")
    print(f"{len(chosen)} chosen")
    for why, n in skipped.most_common(40):
        print(f"{n:6} {why}")


# ---------------------------------------------------------------- pages as we read them

EMPTY = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def as_html(path: pathlib.Path) -> str:
    raw = path.read_bytes()
    text = raw.decode("utf-8", "replace").lstrip("\ufeff")
    if path.suffix not in (".xht", ".xhtml"):
        return text
    source = re.sub(r"<!DOCTYPE[^>\[]*(\[.*?\])?[^>]*>", "", text, count=1, flags=re.S)
    source = re.sub(r"<\?xml[^>]*\?>", "", source)
    names = {"nbsp": "\u00a0", "lt": "&lt;", "gt": "&gt;", "amp": "&amp;", "quot": "&quot;", "apos": "&apos;"}
    import html as entities

    source = re.sub(r"&([a-zA-Z]+);", lambda m: names.get(m[1], entities.unescape(m[0])), source)
    root = ET.fromstring(source)
    out: list[str] = ["<!DOCTYPE html>"]

    def escape(s: str, quote: bool = False) -> str:
        s = s.replace("&", "&amp;").replace("<", "&lt;").replace("\u00a0", "&nbsp;")
        return s.replace('"', "&quot;") if quote else s

    def walk(e) -> None:
        if not isinstance(e.tag, str):
            return
        tag = e.tag.split("}")[-1]
        attrs = "".join(f' {k.split("}")[-1]}="{escape(v, True)}"' for k, v in e.attrib.items())
        out.append(f"<{tag}{attrs}>")
        if tag in EMPTY:
            return
        plain = tag in ("style", "script")
        if e.text:
            out.append(e.text if plain else ("\n" if tag == "pre" and e.text.startswith("\n") else "") + escape(e.text))
        for c in e:
            walk(c)
            if c.tail:
                out.append(escape(c.tail))
        out.append(f"</{tag}>")

    walk(root)
    return "".join(out)


def data_url(p: pathlib.Path) -> str:
    kind = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    return f"data:{kind};base64," + base64.b64encode(p.read_bytes()).decode()


def self_contained(wpt: pathlib.Path, path: pathlib.Path) -> str:
    text = as_html(path)

    def css(body: str, base: pathlib.Path) -> str:
        body = re.sub(r"@font-face\s*\{[^}]*\}", "", body)

        def one(m) -> str:
            p = local(wpt, base, m[2].strip())
            return f'url("{data_url(p)}")' if p and p.is_file() else m[0]

        return re.sub(r"url\(\s*([\"']?)(?!data:|#)([^\"')]+)\1\s*\)", one, body)

    def sheet(m) -> str:
        tag = m[0]
        if not re.search(r"rel\s*=\s*[\"']?stylesheet", tag, re.I):
            return "" if re.search(r"rel\s*=\s*[\"']?(help|author|match|mismatch|reviewer)", tag, re.I) else tag
        h = re.search(r"href\s*=\s*(\"([^\"]*)\"|'([^']*)'|([^\s>]+))", tag, re.I)
        p = local(wpt, path, h[2] or h[3] or h[4] or "") if h else None
        return f"<style>{css(p.read_text('utf-8', 'replace'), p)}</style>" if p and p.is_file() else ""

    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    # our default style sheet keeps rows of tables whole, which the standard leaves open; these tests count on rows that are cut
    text = re.sub(r"(<!DOCTYPE[^>]*>|^)", r"\1<style>tr{break-inside:auto}</style>", text, count=1, flags=re.I)
    text = css(text, path)
    text = re.sub(r"<link\b[^>]*>", sheet, text, flags=re.I | re.S)

    def source(m) -> str:
        p = local(wpt, path, m[3])
        return f'{m[1]}"{data_url(p)}"' if p and p.is_file() else m[0]

    return re.sub(r"(<img\b[^>]*?\bsrc\s*=\s*)([\"']?)(?!data:)([^\"'\s>]+)\2", source, text, flags=re.I | re.S)


# ---------------------------------------------------------------- drawing

PICTURES: dict[str, np.ndarray] = {}


def picture(data: str, w: int, h: int) -> np.ndarray | None:
    key = f"{hash(data)} {w} {h}"
    if key not in PICTURES:
        try:
            im = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGBA")
            PICTURES[key] = np.asarray(im.resize((w, h), Image.NEAREST)).astype(np.float32)
        except Exception:
            PICTURES[key] = None
    return PICTURES[key]


def edge(v: float) -> int:
    return int(np.floor(v + 0.5))


class Canvas:
    def __init__(self, w: int, h: int) -> None:
        self.w, self.h = w, h
        self.px = np.full((h, w, 3), 255, np.float32)
        self.stack: list = []
        self.clip = (0, 0, w, h)

    def fill(self, x0: float, y0: float, x1: float, y1: float, color: int) -> None:
        a = (color & 255) / 255
        c = self.clip
        l, t, r, b = max(edge(x0), c[0]), max(edge(y0), c[1]), min(edge(x1), c[2]), min(edge(y1), c[3])
        if a == 0 or r <= l or b <= t:
            return
        rgb = np.array([color >> 24 & 255, color >> 16 & 255, color >> 8 & 255], np.float32)
        area = self.px[t:b, l:r]
        area[:] = area * (1 - a) + rgb * a

    def stamp(self, x: float, y: float, w: float, h: float, data: str) -> None:
        l, t = edge(x), edge(y)
        iw, ih = edge(x + w) - l, edge(y + h) - t
        if iw <= 0 or ih <= 0 or iw > 4000 or ih > 4000:
            return
        im = picture(data, iw, ih)
        if im is None:
            return
        c = self.clip
        x0, y0, x1, y1 = max(l, c[0]), max(t, c[1]), min(l + iw, c[2]), min(t + ih, c[3])
        if x1 <= x0 or y1 <= y0:
            return
        part = im[y0 - t : y1 - t, x0 - l : x1 - l]
        a = part[..., 3:] / 255
        area = self.px[y0:y1, x0:x1]
        area[:] = area * (1 - a) + part[..., :3] * a


def draw_box(c: Canvas, i: dict) -> None:
    x, y, w, h = i["rect"]
    bw, cut = i["border"], i["open"]
    # 16: its borders collapse and are painted as lines of the table
    bw = [0 if cut & (16 | 1 << k) else v for k, v in enumerate(bw)]
    t, r, b, l = bw
    clip = i.get("clip", 0)
    p = i.get("padding", [0, 0, 0, 0])
    inner = [(x, y, x + w, y + h), (x + l, y + t, x + w - r, y + h - b)]
    inner.append((inner[1][0] + p[3], inner[1][1] + p[0], inner[1][2] - p[1], inner[1][3] - p[2]))
    c.fill(*inner[min(clip, 2)], i["color"])
    for layer in reversed(i.get("layers", [])):
        ground(c, layer, inner)
    cols = i["colors"]
    # the corners belong to both sides: a diagonal, drawn here row by row
    if t:
        side(c, x, y, x + w, y + t, cols[0], l, r, "top")
    if b:
        side(c, x, y + h - b, x + w, y + h, cols[2], l, r, "bottom")
    if l:
        c.fill(x, y + t, x + l, y + h - b, cols[3])
    if r:
        c.fill(x + w - r, y + t, x + w, y + h - b, cols[1])
    if (t or b) and (l or r):
        corners(c, x, y, w, h, bw, cols)
    ow, oc, off = i.get("outline", [0, 0, 0])
    if ow:
        a, z = x - off - ow, y - off - ow
        W, H = w + 2 * (off + ow), h + 2 * (off + ow)
        c.fill(a, z, a + W, z + ow, oc)
        c.fill(a, z + H - ow, a + W, z + H, oc)
        c.fill(a, z + ow, a + ow, z + H - ow, oc)
        c.fill(a + W - ow, z + ow, a + W, z + H - ow, oc)


def side(c, x0, y0, x1, y1, color, l, r, which) -> None:
    c.fill(x0 + l, y0, x1 - r, y1, color)


def corners(c: Canvas, x, y, w, h, bw, cols) -> None:
    t, r, b, l = bw
    for cx, cy, cw, ch, a, z, down in (
        (x, y, l, t, cols[0], cols[3], True), (x + w - r, y, r, t, cols[0], cols[1], True),
        (x, y + h - b, l, b, cols[2], cols[3], False), (x + w - r, y + h - b, r, b, cols[2], cols[1], False),
    ):
        if not cw or not ch:
            if cw or ch:
                c.fill(cx, cy, cx + cw, cy + ch, a if ch else z)
            continue
        if a == z:
            c.fill(cx, cy, cx + cw, cy + ch, a)
            continue
        n = max(int(ch), 1)
        for k in range(n):
            f = (k + 0.5) / n
            cut = cw * (f if down else 1 - f)
            y0, y1 = cy + ch * k / n, cy + ch * (k + 1) / n
            if cx == x:
                c.fill(cx, y0, cx + cut, y1, z)
                c.fill(cx + cut, y0, cx + cw, y1, a)
            else:
                c.fill(cx + cw - cut, y0, cx + cw, y1, z)
                c.fill(cx, y0, cx + cw - cut, y1, a)


def ground(c: Canvas, g: dict, boxes: list) -> None:
    ox0, oy0, ox1, oy1 = boxes[min(g["origin"], 2)]
    cx0, cy0, cx1, cy1 = boxes[min(g["clip"], 2)]
    old = c.clip
    c.clip = (max(old[0], edge(cx0)), max(old[1], edge(cy0)), min(old[2], edge(cx1)), min(old[3], edge(cy1)))
    if "data" in g:
        nw, nh = g["natural"]
        W, H = ox1 - ox0, oy1 - oy0
        if nw and nh and W > 0 and H > 0:
            w = part(g["w"], W)
            h = part(g["h"], H)
            if g["fit"] in ("Cover", "Contain"):
                s = (max if g["fit"] == "Cover" else min)(W / nw, H / nh)
                w, h = nw * s, nh * s
            elif w is None and h is None:
                w, h = nw, nh
            elif w is None:
                w = h * nw / nh
            elif h is None:
                h = w * nh / nw
            if w > 0.5 and h > 0.5:
                x = ox0 + g["x"][0] + g["x"][1] * (W - w)
                y = oy0 + g["y"][0] + g["y"][1] * (H - h)
                xs, ys = [x], [y]
                if g["rx"]:
                    x -= np.ceil((x - c.clip[0]) / w) * w
                    xs = list(np.arange(x, c.clip[2], w))
                if g["ry"]:
                    y -= np.ceil((y - c.clip[1]) / h) * h
                    ys = list(np.arange(y, c.clip[3], h))
                if len(xs) * len(ys) < 200_000:
                    for a in ys:
                        for b in xs:
                            c.stamp(b, a, w, h, g["data"])
    elif g.get("stops"):
        # no gradient is drawn, but two different ones must not look the same
        if g.get("angle") in (0, 90, 180, 270):
            bands(c, g, (ox0, oy0, ox1, oy1))
            c.clip = old
            return
        s = [k[0] for k in g["stops"]]
        c.fill(ox0, oy0, ox1, oy1, s[0])
        if len(set(s)) > 1:
            c.fill(ox0, (oy0 + oy1) / 2, ox1, oy1, s[-1])
    c.clip = old


def draw_svg(c: Canvas, i: dict) -> None:
    x, y, w, h = i["rect"]
    view = [float(v) for v in re.findall(r"-?[\d.]+", i["view"])]
    vx, vy, vw, vh = view if len(view) == 4 else (0, 0, w, h)
    s = min(w / vw, h / vh) if vw and vh else 1
    dx, dy = x + (w - vw * s) / 2, y + (h - vh * s) / 2
    old = c.clip
    c.clip = (max(old[0], edge(x)), max(old[1], edge(y)), min(old[2], edge(x + w)), min(old[3], edge(y + h)))
    for *box, color in i["rects"]:
        a = []
        for v, base in zip(box, (vw, vh, vw, vh)):
            m = re.match(r"\s*(-?[\d.]+)(%?)", v)
            a.append(0.0 if not m else float(m[1]) * (base / 100 if m[2] else 1))
        c.fill(dx + (a[0] - vx) * s, dy + (a[1] - vy) * s, dx + (a[0] + a[2] - vx) * s, dy + (a[1] + a[3] - vy) * s, color)
    c.clip = old


def bands(c: Canvas, g: dict, box: tuple) -> None:
    """A gradient along one axis, line by line."""
    x0, y0, x1, y1 = box
    across, back = g["angle"] in (90, 270), g["angle"] in (0, 270)
    size = x1 - x0 if across else y1 - y0
    stops = [[k, part(v, size)] for k, v in g["stops"]]
    stops[0][1] = stops[0][1] or 0.0
    if stops[-1][1] is None:
        stops[-1][1] = size
    known = [i for i, v in enumerate(stops) if v[1] is not None]
    for a, b in zip(known, known[1:]):
        for i in range(a + 1, b):
            stops[i][1] = stops[a][1] + (stops[b][1] - stops[a][1]) * (i - a) / (b - a)
    for i in range(1, len(stops)):
        stops[i][1] = max(stops[i][1], stops[i - 1][1])
    for n in range(min(int(np.ceil(size)), 3000)):
        at = n + 0.5
        color = stops[0][0] if at < stops[0][1] else stops[-1][0]
        for (k0, p0), (k1, p1) in zip(stops, stops[1:]):
            if p0 <= at < p1:
                f = (at - p0) / (p1 - p0)
                mix = [round((k0 >> s & 255) * (1 - f) + (k1 >> s & 255) * f) for s in (24, 16, 8, 0)]
                color = mix[0] << 24 | mix[1] << 16 | mix[2] << 8 | mix[3]
        k = size - n - 1 if back else n
        if across:
            c.fill(x0 + k, y0, x0 + k + 1, y1, color)
        else:
            c.fill(x0, y0 + k, x1, y0 + k + 1, color)


def part(v, base):
    return None if v is None else v[0] + v[1] * base


def draw(page: dict, pictures: dict) -> np.ndarray:
    c = Canvas(int(round(page["w"])), int(round(page["h"])))
    for i in page["items"]:
        k = i["k"]
        if k == "box":
            for g in i.get("layers", []):
                if "image" in g:
                    g["data"], g["natural"] = pictures[str(g["image"])]
            draw_box(c, i)
        elif k == "text":
            x, base, size = i["x"], i["y"], i["size"]
            wide = size if i["ahem"] else size / 2
            for g, adv in zip(i["glyphs"], i["advances"]):
                if g not in (32, 160) and size > 0:
                    # a square of the font size; a letter that Ahem draws otherwise is drawn otherwise here too
                    if g == ord("p"):
                        c.fill(x, base, x + size, base + 0.2 * size, i["color"])
                    elif g == 0xC9:
                        c.fill(x, base - 0.8 * size, x + size, base, i["color"])
                    else:
                        top, low = base - 0.8 * size, base + 0.2 * size
                        if i["ahem"]:
                            c.fill(x, top, x + size, low, i["color"])
                        else:
                            # other fonts: the letter matters, so each leaves a gap of its own
                            a, z = x + wide * (g % 7 + 1) / 9, x + wide * (g % 7 + 2) / 9
                            c.fill(x, top, a, low, i["color"])
                            c.fill(z, top, x + wide, low, i["color"])
                            c.fill(a, top, z, base - size * (g % 5) / 8, i["color"])
                x += adv
        elif k == "image":
            x, y, w, h = i["rect"]
            c.stamp(x, y, w, h, pictures[str(i["image"])][0])
        elif k == "svg":
            draw_svg(c, i)
        elif k == "line":
            h = i["width"] / 2
            if i["y0"] == i["y1"]:
                c.fill(i["x0"], i["y0"] - h, i["x1"], i["y0"] + h, i["color"])
            else:
                c.fill(i["x0"] - h, i["y0"], i["x0"] + h, i["y1"], i["color"])
        elif k == "bullet":
            x, y, w, h = i["rect"]
            c.fill(x, y, x + w, y + h, i["color"])
        elif k == "clip":
            x, y, w, h = i["rect"]
            c.stack.append(("clip", c.clip))
            o = c.clip
            c.clip = (max(o[0], edge(x)), max(o[1], edge(y)), min(o[2], edge(x + w)), min(o[3], edge(y + h)))
        elif k == "layer":
            dx, dy = i.get("move", [0, 0])
            c.stack.append(("layer", c.px, i["opacity"]))
            c.px = c.px.copy()
        elif k == "scale":
            # wide content on paper: test and reference are compared before they are made smaller
            c.stack.append(("clip", c.clip))
        elif k == "end" and c.stack:
            top = c.stack.pop()
            if top[0] == "clip":
                c.clip = top[1]
            else:
                c.px = top[1] * (1 - top[2]) + c.px * top[2]
    return np.clip(c.px + 0.5, 0, 255).astype(np.uint8)


def pages(html: str, printing: bool) -> list[np.ndarray] | str:
    args = ["items", "0", "0"] + [str(v) for v in SHEET] if printing else ["items", "800", "600"]
    try:
        p = subprocess.run([*DUMP, *args], input=html.encode(), capture_output=True, timeout=10)
    except subprocess.TimeoutExpired:
        return "no answer in 10 s"
    if p.returncode != 0:
        return "stopped: " + (p.stderr.decode("utf-8", "replace").strip()[-160:] or str(p.returncode))
    data = json.loads(p.stdout)
    return [draw(page, data["pictures"]) for page in data["pages"][:40]]


def fuzz(text: str) -> tuple[int, int]:
    m = re.search(r"<meta[^>]*name\s*=\s*[\"']?fuzzy[^>]*content\s*=\s*[\"']([^\"']*)", text, re.I)
    if not m:
        return 0, 0
    nums = [[int(v) for v in re.findall(r"\d+", part)] or [0] for part in m[1].split(":")[-1].split(";")]
    return max(nums[0]), max(nums[1]) if len(nums) > 1 else 0


def run(job: tuple[str, str]) -> tuple[str, str]:
    root, name = job
    wpt = pathlib.Path(root)
    path = wpt / name
    try:
        text = path.read_text("utf-8", "replace")
        ref = local(wpt, path, link_of(head_of(text), "match") or "")
        printing = "-print" in path.name
        a = pages(self_contained(wpt, path), printing)
        b = pages(self_contained(wpt, ref), printing)
    except Exception as e:
        return name, f"tool: {type(e).__name__} {e}"[:160]
    if isinstance(a, str) or isinstance(b, str):
        return name, a if isinstance(a, str) else f"reference {b}"
    only = re.search(r"<meta[^>]*name\s*=\s*[\"']?reftest-pages[^>]*content\s*=\s*[\"']?([\d,\s-]+)", text, re.I)
    if only:
        # some tests say which pages count
        chosen = set()
        for part in only[1].replace(" ", "").strip(",").split(","):
            low, _, high = part.partition("-")
            chosen |= set(range(int(low or 1), int(high or (low if not _ else 40)) + 1))
        a = [p for n, p in enumerate(a, 1) if n in chosen]
        b = [p for n, p in enumerate(b, 1) if n in chosen]
    if len(a) != len(b):
        return name, f"{len(a)} pages, not {len(b)}"
    worst, count = fuzz(text)
    for n, (x, y) in enumerate(zip(a, b)):
        if x.shape != y.shape:
            return name, f"page {n + 1} is {x.shape[1::-1]}, not {y.shape[1::-1]}"
        d = np.abs(x.astype(int) - y.astype(int)).max(axis=2)
        bad = int((d > 0).sum())
        if bad and not (bad <= count and d.max() <= worst):
            ys, xs = np.nonzero(d)
            return name, f"{bad} pixels differ on page {n + 1}, in {xs.min()},{ys.min()} to {xs.max()},{ys.max()}"
    return name, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--choose", action="store_true")
    ap.add_argument("--of", default="1/1")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--pixels", nargs=2)
    ap.add_argument("wpt", type=pathlib.Path)
    ap.add_argument("parts", nargs="*")
    args = ap.parse_args()
    if args.choose:
        choose(args.wpt)
        return 0
    if args.pixels:
        test, out = args.pixels
        path = args.wpt / test
        ref = local(args.wpt, path, link_of(head_of(path.read_text("utf-8", "replace")), "match") or "")
        for kind, p in (("test", path), ("ref", ref)):
            got = pages(self_contained(args.wpt, p), "-print" in path.name)
            if isinstance(got, str):
                print(kind, got)
                continue
            for n, px in enumerate(got):
                Image.fromarray(px).save(f"{out}-{kind}-{n + 1}.png")
        return 0
    n, m = (int(v) for v in args.of.split("/"))
    names = [x for x in LIST.read_text().splitlines() if x and not x.startswith("#")]
    names = [x for x in names if not args.parts or any(p in x for p in args.parts)][n - 1 :: m]
    good: collections.Counter = collections.Counter()
    total: collections.Counter = collections.Counter()
    with ProcessPoolExecutor(4) as pool:
        for name, why in pool.map(run, [(str(args.wpt), x) for x in names], chunksize=8):
            part = "print" if "-print" in name else "/".join(name.split("/")[1:3 if "CSS2" in name else 2])
            total[part] += 1
            good[part] += not why
            if why and args.show:
                print(f"{name}: {why}")
    for part in sorted(total):
        print(f"{part:32} {good[part]:5} of {total[part]:5}  {100 * good[part] / total[part]:5.1f} %")
    print(f"{'all':32} {sum(good.values()):5} of {sum(total.values()):5}  {100 * sum(good.values()) / max(sum(total.values()), 1):5.1f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
