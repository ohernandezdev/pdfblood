"""Layout of HTML against Chromium: every box of the cases in tests/html_layout/, and every word of those in tests/html_layout/paged/,
which are printed.

  html_layout.py [NAME...]                    compares ours with the recorded places; NAME is a part of FILE/CASE
  html_layout.py --record CHROMIUM AHEM.TTF [NAME]
                              records them again; needs playwright, Ahem of the web-platform tests and ./pdfblood

Positions are in CSS pixels, the boxes on a window of 800 by 600 with no pages. Text is in Ahem, whose characters are squares, so that
both sides measure the same without sharing a font. A difference of up to half a pixel is none.
"""

import base64
import json
import os
import pathlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
CASES = ROOT / "tests" / "html_layout"
EXPECTED = CASES / "expected.json"
DUMP = [os.environ.get("PDFBLOOD_PROBES", str(ROOT / "build" / "probes")), "layout"]
CLOSE = 0.5

PLACES = """() => {
  const out = []
  const r = v => Math.round(v * 1000) / 1000
  for (const e of document.querySelectorAll('*')) {
    if (e.closest('head')) continue
    const n = e.getClientRects().length
    const b = e.getBoundingClientRect()
    out.push(n ? [e.localName, r(b.x + scrollX), r(b.y + scrollY), r(b.width), r(b.height)] : [e.localName])
  }
  const texts = []
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  while (walk.nextNode()) {
    const t = walk.currentNode
    if (t.parentElement.closest('style')) continue
    const range = document.createRange()
    range.selectNodeContents(t)
    const lines = [...range.getClientRects()].filter(b => b.width > 0).map(b => [r(b.x + scrollX), r(b.y + scrollY), r(b.width), r(b.height)])
    if (lines.length) texts.push(lines)
  }
  return {boxes: out, texts}
}"""


# Where we differ on purpose, or know why. They count as differences all the same.
KNOWN = {
    "paged/high/grid-rows-none-maximum": "a row that is higher than its maximum: the browser adds an empty page at the end",
    "paged/high/grid-rows-zero-maximum": "a row that is higher than its maximum: the browser adds an empty page at the end",
    "paged/high/grid-rows-hides-maximum": "a row that is higher than its maximum: the browser adds an empty page at the end",
    "paged/high/grid-rows-margins-maximum": "a row that is higher than its maximum: the browser adds an empty page at the end",
    "paged/net/pulled-block": "a child pulled up over the end of the page: the browser places it and what follows 10 px, the padding of the box, elsewhere",
    "paged/net/columns-flex-foot": "a row in low columns: the browser leaves the first column empty",
    "paged/net/float-span-rows": "a cell over several rows that is higher than a page: its empty rows go to the next page as a whole, so there is one page more",
    "paged/whole/edge-low-line": "letters higher than their line: the browser shows their upper rim at the foot of the page before as well",
    "paged/whole/gap-10-180-columns": "columns that end with a table: the browser leaves the gap below its last row out when it balances them",
    "paged/whole/gap-10-190-columns": "columns that end with a table: the browser leaves the gap below its last row out when it balances them",
    "paged/whole/gap-10-198-columns": "columns that end with a table: the browser leaves the gap below its last row out when it balances them",
    "paged/whole/gap-10-200-columns": "columns that end with a table: the browser leaves the gap below its last row out when it balances them",
    "paged/edges/beside-grid-empty-80": "an empty item in the middle of a high grid row: the browser moves the row to the next page for it",
    "paged/edges/beside-grid-empty-100": "an empty item in the middle of a high grid row: the browser moves the row to the next page for it",
    "paged/beside/text-hidden": "text beside a float on the first page: the browser cuts off the last word of each line on the second",
    "paged/beside/right-hidden": "text beside a float on the first page: the browser cuts off the last word of each line on the second",
    "paged/columns/more-margins-inside": "columns that end with a margin near the end of the page: the browser moves what follows",
    "paged/edges/start-grid-pad": "a break before the first item of a grid or a flex column with padding: the browser breaks before the container and once more inside, and leaves a page empty",
    "paged/edges/start-grid-after": "a break before the first item of a grid or a flex column with padding: the browser breaks before the container and once more inside, and leaves a page empty",
    "paged/edges/start-column-pad": "a break before the first item of a grid or a flex column with padding: the browser breaks before the container and once more inside, and leaves a page empty",
    "paged/edges/start-column-after": "a break before the first item of a grid or a flex column with padding: the browser breaks before the container and once more inside, and leaves a page empty",
    "paged/edges/start-grid2-pad": "a break before the first item of a grid or a flex column with padding: the browser breaks before the container and once more inside, and leaves a page empty",
    "paged/edges/start-grid2-after": "a break before the first item of a grid or a flex column with padding: the browser breaks before the container and once more inside, and leaves a page empty",
    "paged/edges/tall-grid-flex-end": "an item at the lower end of a grid row that goes over the page: the browser moves the row to the next page first",
    "paged/edges/empty-forced-grid-first": "a break before an empty box at the start of a grid or a flex column: the browser makes one empty page more",
    "paged/edges/empty-forced-grid-after": "a break before an empty box at the start of a grid or a flex column: the browser makes one empty page more",
    "paged/edges/empty-forced-own-grid-first": "a break before an empty box at the start of a grid or a flex column: the browser makes one empty page more",
    "paged/edges/empty-forced-own-grid-after": "a break before an empty box at the start of a grid or a flex column: the browser makes one empty page more",
    "paged/edges/empty-forced-column-first": "a break before an empty box at the start of a grid or a flex column: the browser makes one empty page more",
    "paged/edges/empty-forced-column-after": "a break before an empty box at the start of a grid or a flex column: the browser makes one empty page more",
    "paged/edges/empty-forced-own-column-first": "a break before an empty box at the start of a grid or a flex column: the browser makes one empty page more",
    "paged/edges/empty-forced-own-column-after": "a break before an empty box at the start of a grid or a flex column: the browser makes one empty page more",
    "paged/columns/nested-text": "columns inside columns: the browser leaves a single line of a paragraph in a low column, against `orphans`",
    "paged/high/grid-row-top": "a grid whose first row does not fit: the browser parts it from the upper border of the grid, we do not",
    "paged/high/columns-row-top": "columns that fill the page: the browser carries the lower padding over to the next one",
    "paged/high/grid-block-top": "a grid whose first row does not fit: the browser parts it from the upper border of the grid, we do not",
    "paged/high/columns-block-top": "columns that fill the page: the browser carries the lower padding over to the next one",
    "paged/high/grid-lines-top": "a grid whose first row does not fit: the browser parts it from the upper border of the grid, we do not",
    "paged/high/columns-lines-top": "columns that fill the page: the browser carries the lower padding over to the next one",
    "paged/high/columns-row-mid": "columns that fill the page: the browser carries the lower padding over to the next one",
    "paged/high/columns-block-mid": "columns that fill the page: the browser carries the lower padding over to the next one",
    "paged/high/columns-lines-mid": "columns that fill the page: the browser carries the lower padding over to the next one",
    "paged/columns/inline-block-high": "a box in a line of a column that goes on over the page: what follows stands below its end here, beside it in the browser",
    "paged/floats/negative-margin": "a float that goes to the next page: the browser pulls it off that page by its negative margin, we do not",
    "inline/text-overflow": "the browser gives the room of the whole text, although an ellipsis stands for the end of it",
    "columns/ellipsis": "the browser gives the room of the whole text, although an ellipsis stands for the end of it",
    "inline/clamp-blocks": "blocks after the last line that `-webkit-line-clamp` leaves, which nobody sees: the browser gives them one line at most",
    "paged/breaks/forced-right": "the browser takes left and right for a plain page break; we leave a page empty, as the standard says",
    "paged/breaks/break-left": "the browser takes left and right for a plain page break; we leave a page empty, as the standard says",
    "paged/breaks/lower-edge-flex": "a row of a fixed height with its lower padding over the end of the page: the browser moves all of it, we only the padding",
}


def cases() -> list[tuple[str, str]]:
    found = []
    for path in sorted(CASES.glob("**/*.html")):
        head, *parts = path.read_text().split("\n== ")
        head = head[head.index("<!DOCTYPE") :] if "<!DOCTYPE" in head else head[head.index("<style") :]
        for part in parts:
            name, _, html = part.partition("\n")
            found.append((f"{'paged/' * (path.parent != CASES)}{path.stem}/{name}", head + "\n" + html.rstrip("\n")))
    return found


def record(chromium: str, font: str, only: str = "") -> None:
    from playwright.sync_api import sync_playwright

    ahem = base64.b64encode(pathlib.Path(font).read_bytes()).decode()
    face = f"@font-face{{font-family:Ahem;src:url(data:font/ttf;base64,{ahem})}}"
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chromium, args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 800, "height": 600})
        for name, html in cases():
            if only not in name:
                continue
            page.set_content(html.replace("<style>", "<style>" + face, 1))
            page.evaluate("document.fonts.ready.then(() => 0)")
            # fields keep the width that they had before the font came until they are laid out anew
            page.evaluate("document.body.style.display='none';document.body.offsetHeight;document.body.style.display=''")
            result[name] = printed(page) if name.startswith("paged/") else page.evaluate(PLACES)
        browser.close()
    if only and EXPECTED.exists():
        result = json.loads(EXPECTED.read_text()) | result
    order = [c[0] for c in cases()]
    result = {k: result[k] for k in order if k in result}
    lines = [f"{json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}" for k, v in result.items()]
    EXPECTED.write_text("{\n" + ",\n".join(lines) + "\n}\n")
    print(f"{len(result)} cases recorded")


def printed(page) -> dict:
    """The words of each page: text, left edge and baseline."""
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".pdf", dir=ROOT / "build") as f:
        page.pdf(path=f.name, prefer_css_page_size=True, print_background=True)
        p = subprocess.run([str(ROOT / "pdfblood"), "chars", "--json", f.name], capture_output=True, timeout=20)
        i = subprocess.run([str(ROOT / "pdfblood"), "info", f.name], capture_output=True, timeout=20)
    sizes = json.loads(i.stdout)
    out = []
    for n, q in enumerate(json.loads(p.stdout)["pages"]):
        height = sizes["pages"][n]["height"] / 0.75
        # measured in points; Ahem reaches 0.8 of its size above the baseline; the browser leaves some text beyond the edge
        chars = [[c["text"], c["x0"] / 0.75, (c["top"] + 0.8 * (c["bottom"] - c["top"])) / 0.75, (c["x1"] - c["x0"]) / 0.75] for c in q["chars"]]
        out.append(words([c for c in chars if 0 <= c[2] <= height + 1]))
    return {"pages": out}


def words(chars: list) -> list:
    """Characters that touch on a line, together."""
    out: list = []
    end = 0.0
    for t, x, y, w in sorted((c for c in chars if c[0].strip() and c[1] > -0.5), key=lambda c: (round(c[2]), c[1])):
        if out and abs(out[-1][2] - y) < 0.6 and abs(end - x) < 0.6:
            out[-1][0] += t
        else:
            out.append([t, round(x, 2), round(y, 2)])
        end = x + w
    return sorted(out)


def dumped(html: str, *args: str) -> tuple[object, str]:
    try:
        p = subprocess.run([*DUMP, *args], input=html.encode(), capture_output=True, timeout=3)
    except subprocess.TimeoutExpired:
        return None, "no answer in 3 s"
    if p.returncode != 0:
        return None, " ".join(p.stderr.decode("utf-8", "replace").split())[:300] or f"status {p.returncode}"
    return json.loads(p.stdout), ""


def ours_printed(html: str) -> dict:
    got, error = dumped(html, "words")
    return {"error": error} if error else {"pages": [words(q) for q in got]}


def page_differences(want: dict, got: dict) -> list[str]:
    if "error" in got:
        return [got["error"]]
    out = []
    if len(want["pages"]) != len(got["pages"]):
        out.append(f"{len(got['pages'])} pages, not {len(want['pages'])}")
    for n, (a, b) in enumerate(zip(want["pages"], got["pages"])):
        if [w[0] for w in a] != [w[0] for w in b]:
            out.append(f"page {n + 1} has {' '.join(w[0] for w in b)}, not {' '.join(w[0] for w in a)}")
            continue
        for u, v in zip(a, b):
            if abs(u[1] - v[1]) > CLOSE or abs(u[2] - v[2]) > CLOSE:
                out.append(f"page {n + 1} {v}, not {u}")
    return out


def ours(html: str) -> dict:
    got, error = dumped(html, "800", "600")
    return {"error": error} if error else got


def differences(want: dict, got: dict) -> list[str]:
    if "error" in got:
        return [got["error"]]
    out = []
    if len(want["boxes"]) != len(got["boxes"]):
        out.append(f"{len(got['boxes'])} elements, not {len(want['boxes'])}")
    for i, (a, b) in enumerate(zip(want["boxes"], got["boxes"])):
        if a[0] in ("br", "wbr", "col", "colgroup") or a[3:] == [0, 0] and not any(b[3:]):
            # a box without extent has no place that anyone sees
            continue
        if len(a) != len(b) or a[0] != b[0] or any(abs(x - y) > CLOSE for x, y in zip(a[1:], b[1:])):
            out.append(f"{i} {a[0]} {b[1:]}, not {a[1:]}")
    # one text can come in several pieces on a line: what counts is the room it takes on each line
    for i, (a, b) in enumerate(zip(want["texts"], got["texts"])):
        la, lb = joined(a), joined(b)
        if len(la) != len(lb) or any(abs(x - y) > CLOSE for u, v in zip(la, lb) for x, y in zip(u, v)):
            out.append(f"text {i} {lb}, not {la}")
    if len(want["texts"]) != len(got["texts"]):
        out.append(f"{len(got['texts'])} texts, not {len(want['texts'])}")
    return out


def joined(pieces: list) -> list:
    out: list = []
    for x, y, w, h in pieces:
        if out and abs(out[-1][1] - y) < 0.1:
            left = min(out[-1][0], x)
            out[-1] = [left, y, max(out[-1][0] + out[-1][2], x + w) - left, h]
        else:
            out.append([x, y, w, h])
    return [[round(v, 3) for v in p] for p in out]


def main() -> int:
    if sys.argv[1:2] == ["--record"]:
        record(*sys.argv[2:5])
        return 0
    want = json.loads(EXPECTED.read_text())
    chosen = [c for c in cases() if not sys.argv[1:] or any(a in c[0] for a in sys.argv[1:])]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda c: (ours_printed if c[0].startswith("paged/") else ours)(c[1]), chosen))
    good, by_file, explained = 0, {}, 0
    for (name, _), got in zip(chosen, results):
        bad = (page_differences if name.startswith("paged/") else differences)(want[name], got)
        total = by_file.setdefault(name.rsplit("/", 1)[0], [0, 0])
        total[1] += 1
        if bad:
            if name in KNOWN:
                explained += 1
                continue
            print(f"{name}: " + "; ".join(bad[:4]) + (f"; {len(bad) - 4} more" if len(bad) > 4 else ""))
        else:
            good += 1
            total[0] += 1
    print(" ".join(f"{k} {a}/{b}" for k, (a, b) in by_file.items()))
    print(f"{good} of {len(chosen)} cases as in Chromium, {explained} other for a reason given in the tool")
    return good + explained != len(chosen)


if __name__ == "__main__":
    sys.exit(main())
