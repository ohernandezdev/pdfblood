"""Layout of HTML against Chromium: every box of the cases in tests/html_layout/.

  html_layout.py [NAME...]                    compares ours with the recorded places; NAME is a part of FILE/CASE
  html_layout.py --record CHROMIUM AHEM.TTF   records them again; needs playwright, and Ahem of the web-platform tests

Positions are in CSS pixels, on a window of 800 by 600 with no pages. Text is in Ahem, whose characters are squares, so that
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
DUMP = os.environ.get("PDFBLOOD_LAYOUT_DUMP", str(ROOT / "build" / "layout_dump"))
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


def cases() -> list[tuple[str, str]]:
    found = []
    for path in sorted(CASES.glob("*.html")):
        head, *parts = path.read_text().split("\n== ")
        head = head[head.index("<!DOCTYPE") :]
        for part in parts:
            name, _, html = part.partition("\n")
            found.append((f"{path.stem}/{name}", head + "\n" + html.rstrip("\n")))
    return found


def record(chromium: str, font: str) -> None:
    from playwright.sync_api import sync_playwright

    ahem = base64.b64encode(pathlib.Path(font).read_bytes()).decode()
    face = f"@font-face{{font-family:Ahem;src:url(data:font/ttf;base64,{ahem})}}"
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chromium)
        page = browser.new_page(viewport={"width": 800, "height": 600})
        for name, html in cases():
            page.set_content(html.replace("<style>", "<style>" + face, 1))
            page.evaluate("document.fonts.ready.then(() => 0)")
            result[name] = page.evaluate(PLACES)
        browser.close()
    lines = [f"{json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}" for k, v in result.items()]
    EXPECTED.write_text("{\n" + ",\n".join(lines) + "\n}\n")
    print(f"{len(result)} cases recorded")


def ours(html: str) -> dict:
    p = subprocess.run([DUMP, "800", "600"], input=html.encode(), capture_output=True, timeout=20)
    if p.returncode != 0:
        return {"error": p.stderr.decode("utf-8", "replace")[-300:] or f"status {p.returncode}"}
    return json.loads(p.stdout)


def differences(want: dict, got: dict) -> list[str]:
    if "error" in got:
        return [got["error"]]
    out = []
    if len(want["boxes"]) != len(got["boxes"]):
        out.append(f"{len(got['boxes'])} elements, not {len(want['boxes'])}")
    for i, (a, b) in enumerate(zip(want["boxes"], got["boxes"])):
        if a[0] in ("br", "wbr", "col", "colgroup"):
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
        if out and abs(out[-1][1] - y) < 0.1 and abs(out[-1][0] + out[-1][2] - x) < 0.6:
            out[-1] = [out[-1][0], y, x + w - out[-1][0], h]
        else:
            out.append([x, y, w, h])
    return [[round(v, 3) for v in p] for p in out]


def main() -> int:
    if sys.argv[1:2] == ["--record"]:
        record(sys.argv[2], sys.argv[3])
        return 0
    want = json.loads(EXPECTED.read_text())
    chosen = [c for c in cases() if not sys.argv[1:] or any(a in c[0] for a in sys.argv[1:])]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda c: ours(c[1]), chosen))
    good, by_file = 0, {}
    for (name, _), got in zip(chosen, results):
        bad = differences(want[name], got)
        total = by_file.setdefault(name.split("/")[0], [0, 0])
        total[1] += 1
        if bad:
            print(f"{name}: " + "; ".join(bad[:4]) + (f"; {len(bad) - 4} more" if len(bad) > 4 else ""))
        else:
            good += 1
            total[0] += 1
    print(" ".join(f"{k} {a}/{b}" for k, (a, b) in by_file.items()))
    print(f"{good} of {len(chosen)} cases as in Chromium")
    return good != len(chosen)


if __name__ == "__main__":
    sys.exit(main())
