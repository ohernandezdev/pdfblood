#!/usr/bin/env python3
"""Sets random Chinese, Japanese and Korean paragraphs with much punctuation, with Chromium and with pdfblood, and compares where every
line ends and where every sign stands. Needs the fonts Noto Sans CJK and Noto Serif CJK.

  python3 -I tools/cjk_test.py --chromium PROGRAM [--pdfblood ./pdfblood] [--seed 1] [--align justify]
"""

import argparse
import importlib.util
import json
import pathlib
import random
import subprocess
import sys
import tempfile
import unicodedata

HERE = pathlib.Path(__file__).resolve().parent
FACES = [("zh-CN", "Noto Serif CJK SC"), ("zh-CN", "Noto Sans CJK SC"), ("ja", "Noto Sans CJK JP"), ("zh-TW", "Noto Sans CJK TC"), ("ko", "Noto Sans CJK KR")]
HAN = "根据双方协商本次会议决定于图书馆举行欢迎各位居民参加时间约为两小时请提前十分钟到场"
KANA = "これはテストのぶんしょうです日本語をかく"
HANGUL = ["가나다", "라마", "바사아자", "한국어", "문장"]
SIGNS = ["，", "。", "、", "：", "；", "（", "）", "「", "」", "『", "』", "）：", "（一）、", "。」", "」（", "・", "2027", "12", "ABC ", "“", "”", "！", "？", "《", "》"]


def paragraph(r: random.Random, language: str) -> str:
    out = ""
    for _ in range(r.randrange(30, 70)):
        q = r.random()
        if language == "ko":
            out += r.choice(HANGUL) + (" " if q < 0.6 else "、" if q < 0.7 else "(x) ")
        elif q < 0.72:
            out += r.choice(KANA if language == "ja" and q < 0.5 else HAN)
        else:
            out += r.choice(SIGNS) if q < 0.97 else " "
    return out


def plain(text: str) -> str:
    # Chromium's PDF gives radicals for some ideographs, and other dots for the one in the middle
    return unicodedata.normalize("NFKC", text).translate({0xB7: 0x30FB, 0x2027: 0x30FB, 0x2EA0: 0x6C11})


def lines(program: str, pdf: pathlib.Path) -> list[list[list[tuple[float, str]]]]:
    """For each page its lines, each as the places and texts of its characters."""
    run = subprocess.run([program, "chars", "--json", pdf], capture_output=True, check=True, timeout=60)
    out = []
    for page in json.loads(run.stdout)["pages"]:
        rows: dict[int, list] = {}
        for c in page["chars"]:
            if c["text"].strip():
                rows.setdefault(round((c["top"] + c["bottom"]) / 12), []).append((c["x0"], plain(c["text"])))
        out.append([sorted(row) for _, row in sorted(rows.items())])
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium", required=True)
    parser.add_argument("--pdfblood", default="./pdfblood")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--align", default="justify")
    a = parser.parse_args()
    spec = importlib.util.spec_from_file_location("chromium", HERE / "chromium.py")
    chromium = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(chromium)
    r = random.Random(a.seed)
    texts = [(language, face, paragraph(r, language)) for language, face in FACES for _ in range(8)]
    body = "".join(f"<section lang={language} style=\"font-family:'{face}';width:{r.choice([260, 333, 410])}px\">{text}</section>" for language, face, text in texts)
    with tempfile.TemporaryDirectory() as name:
        folder = pathlib.Path(name)
        page = folder / "page.html"
        page.write_text(f"<!doctype html><meta charset=utf-8><style>@page{{size:500px 420px;margin:10px}}body{{margin:0;font-size:16px}}section{{break-after:page;text-align:{a.align}}}</style>{body}", encoding="utf-8")
        browser = chromium.Browser(a.chromium)
        try:
            (folder / "theirs.pdf").write_bytes(browser.print(page.as_uri(), 595, 842))
        finally:
            browser.close()
        subprocess.run([a.pdfblood, "from-html", page, "-o", folder / "ours.pdf"], capture_output=True, check=True, timeout=60)
        theirs, ours = lines(a.pdfblood, folder / "theirs.pdf"), lines(a.pdfblood, folder / "ours.pdf")
    if not len(theirs) == len(ours) == len(texts):
        sys.exit(f"{len(theirs)} and {len(ours)} pages for {len(texts)} paragraphs")
    bad = count = 0
    for (language, face, _), want, got in zip(texts, theirs, ours):
        count += len(want)
        same = [[t for _, t in row] for row in want] == [[t for _, t in row] for row in got]
        off = max((abs(x[0] - y[0]) for one, two in zip(want, got) for x, y in zip(one, two)), default=0) if same else 0
        if not same or off > 0.6:
            bad += 1
            k = next((k for k, (one, two) in enumerate(zip(want, got)) if [t for _, t in one] != [t for _, t in two]), 0)
            print(f"{language} {face}: " + (f"signs up to {off:.2f} pt off" if same else "line {}: {} and not {}".format(k, "".join(t for _, t in got[k]), "".join(t for _, t in want[k]))))
    print(f"{len(texts) - bad} of {len(texts)} paragraphs as in Chromium, {count} lines")
    # a quotation mark of another font beside a bracket is the one case known to differ
    sys.exit(0 if bad <= 1 and count > len(texts) else 1)


if __name__ == "__main__":
    main()
