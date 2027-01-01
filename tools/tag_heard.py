"""What a listener gets from a tagged file, over many files: the text that the tags give, in their order, held against the text and the order that `text` and
`markdown` find in the file as it was.

    .venv/bin/python -I tools/tag_heard.py [--corpus DIR] [--jobs N] [--show N] [--out FILE.json]

The tagged file is read with pdfplumber, which knows nothing of how `tag` works: mark by mark in the order of the structure, and by characters alone, as a screen
reader does, so that words without a blank between them are one word. The file as it was is read in the order of its content, with blanks where there is
distance, which is the best that a reader without tags can do.

Two rules hold for every file:
  told    what is out of order, glued or not read is told: where it is more than a few in a hundred, it stands among the `doubts`
  better  no file is heard worse with tags than without, but for one that says so itself. Where much would be worse, `tag` refuses
"""

import argparse
import collections
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pdfplumber
from pdfminer.pdfinterp import PDFPageInterpreter
from pdfminer.pdftypes import PDFObjRef, resolve1
from pdfminer.psparser import PSLiteral
from pdfplumber.page import PDFPageAggregatorWithMarkedContent as Marks

ROOT = Path(__file__).resolve().parent.parent
BIN = os.environ.get("PDFBLOOD_BIN", str(ROOT / "pdfblood"))
# pages of a file that are looked at
MOST = 8
# what stands apart from what is around it: a reader stops there
INLINE = {"Span", "Link", "Quote", "Reference", "Code", "NonStruct", "Annot", "Ruby", "Warichu", "Em", "Strong"}

# ---- pdfplumber, with the marks of forms and with the outer mark after an inner one ----

forms = []
begin, draw = Marks.begin_tag, PDFPageInterpreter.do_Do


def begin_tag(self, tag, props=None):
    if not hasattr(self, "outer"):
        self.outer = []
    self.outer.append((self.cur_tag, self.cur_mcid))
    before = self.cur_mcid
    begin(self, tag, props)
    self.cur_mcid = before if self.cur_mcid is None else (forms[-1] if forms else 0, self.cur_mcid)


def end_tag(self):
    self.cur_tag, self.cur_mcid = self.outer.pop() if getattr(self, "outer", None) else (None, None)


def do_do(self, name):
    form = self.xobjmap.get(name.name if isinstance(name, PSLiteral) else name)
    forms.append(getattr(form, "objid", 0) or 0)
    try:
        draw(self, name)
    finally:
        forms.pop()


Marks.begin_tag, Marks.end_tag, PDFPageInterpreter.do_Do = begin_tag, end_tag, do_do


def kind_of(e):
    return resolve1(e["S"]).name if isinstance(resolve1(e["S"]), PSLiteral) else ""


def heard(path):
    """The text of the tags in their order. Blocks are parted by a new line, marks by \\x1f."""
    with pdfplumber.open(path) as pdf:
        root = resolve1(pdf.doc.catalog.get("StructTreeRoot"))
        here, ids = collections.defaultdict(list), set()
        for page in pdf.pages[:MOST]:
            ids.add(page.page_obj.pageid)
            for c in page.chars:
                if c.get("mcid") is not None:
                    here[page.page_obj.pageid, c["mcid"]].append(c["text"])
        out, seen = [], set()

        def leaf(page, stream, number):
            if (page, (stream, number)) in here:
                out.append("".join(here[page, (stream, number)]) + "\x1f")

        def walk(ref, page, depth):
            e = resolve1(ref)
            if isinstance(ref, PDFObjRef):
                if ref.objid in seen:
                    return
                seen.add(ref.objid)
            if isinstance(e, int):
                leaf(page, 0, e)
            elif isinstance(e, list):
                for k in e:
                    walk(k, page, depth)
            elif isinstance(e, dict) and depth < 80:
                page = e["Pg"].objid if isinstance(e.get("Pg"), PDFObjRef) else page
                if "MCID" in e:
                    leaf(page, e["Stm"].objid if isinstance(e.get("Stm"), PDFObjRef) else 0, resolve1(e["MCID"]))
                elif "S" in e:
                    block = kind_of(e) not in INLINE
                    out.append("\n" if block else "")
                    walk(e.get("K"), page, depth + 1)
                    out.append("\n" if block else "")

        walk(root.get("K") if root else None, None, 0)
        return "".join(out)


def drawn(path):
    """The words of a file without tags in the order in which they are drawn."""
    with pdfplumber.open(path) as pdf:
        return "\n".join(" ".join(w["text"] for w in page.extract_words(use_text_flow=True)) for page in pdf.pages[:MOST])


# ---- The measure ----

SIGNS = re.compile(r"[\W_]+")
FROM_RIGHT = re.compile("[\u0590-\u08ff]")
# written without blanks between words, so that each sign counts as one
EAST = re.compile("([\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff])")


def words_of(text):
    """Words without signs and capitals. One that is broken at the end of a line is whole."""
    text = EAST.sub(r" \1 ", unicodedata.normalize("NFKC", text.replace("\u00ad", "-").replace("\x1f", "")))
    text = re.sub(r"(?<=\w)-\s+(?=\w)", "", text)
    return [w for w in (SIGNS.sub("", w).lower() for w in text.split()) if w]


def ask(command, path, *more):
    r = subprocess.run([BIN, command, path, "--pages", f"1-{MOST}", *more], capture_output=True, timeout=60)
    if r.returncode == 2:
        r = subprocess.run([BIN, command, path, *more], capture_output=True, timeout=60)
    return r.stdout.decode("utf-8", "replace")


def share(found, pairs, singles):
    """How many of the words follow the one that they follow in the file, and how many of its words are there."""
    have = collections.Counter(zip(found, found[1:]))
    good = sum(min(n, pairs[p]) for p, n in have.items())
    there = sum((collections.Counter(found) & singles).values())
    return good / max(len(found) - 1, 1), there / max(sum(singles.values()), 1)


def one(job):
    path, keep = job
    try:
        with tempfile.TemporaryDirectory() as folder:
            to = keep or os.path.join(folder, "out.pdf")
            r = subprocess.run([BIN, "tag", path, "-o", to, "--force", "--json", "--lang", "en", "--replace"], capture_output=True, timeout=120)
            if r.returncode not in (0, 6):
                return {"file": path, "status": r.returncode, "said": r.stderr.decode("utf-8", "replace")[:300]}
            said = json.loads(r.stdout)
            got = heard(to)
        lines, blocks = words_of(ask("text", path)), words_of(re.sub(r"[|*#>`]|\\(?=\W)|<[^<>\n]*>|\]\([^)\n]*\)", " ", ask("markdown", path)))
        singles = collections.Counter(lines) | collections.Counter()
        pairs = collections.Counter(zip(lines, lines[1:])) | collections.Counter(zip(blocks, blocks[1:]))
        # what is told to be left out is not missed, and what stands around it may follow on itself
        gone = {" ".join(words_of(text)) for left in said.get("left_out", []) for text in left.get("texts") or [left.get("text") or ""]}
        rest = [w for line in ask("text", path).split("\n") if " ".join(words_of(line)) not in gone for w in words_of(line)]
        pairs |= collections.Counter(zip(rest, rest[1:]))
        for left in said.get("left_out", []):
            for text in left.get("texts") or [left.get("text") or ""]:
                for w in words_of(text):
                    singles[w] -= len(left["pages"]) if "texts" not in left else 1
        singles = +singles
        mine, theirs = words_of(got), words_of(drawn(path))
        # as a reader hears it that drops the blank at the end of a mark
        seams = words_of(re.sub(r"[ \u00a0]+\x1f", "", got))
        # what neither has is no content of the page, but stands in a field or a note, or the other reader has other letters for it
        there = set(mine) | set(theirs) | {w[::-1] for w in mine} | {w[::-1] for w in theirs}
        many = collections.Counter(mine) | collections.Counter(theirs) | collections.Counter(w[::-1] for w in mine) | collections.Counter(w[::-1] for w in theirs)
        singles &= many
        for one in (lines, blocks, rest):
            some = [w for w in one if w in there]
            pairs |= collections.Counter(zip(some, some[1:]))
        # letters that are drawn from the end of a word to its beginning
        turned = sum(FROM_RIGHT.search(w) is not None and w not in singles and w[::-1] in singles for w in mine)
        mine, theirs, seams = ([w[::-1] if FROM_RIGHT.search(w) and w not in singles and w[::-1] in singles else w for w in one] for one in (mine, theirs, seams))
        return {"file": path, "status": r.returncode, "words": len(lines), "with": share(mine, pairs, singles), "without": share(theirs, pairs, singles), "seams": share(seams, pairs, singles), "turned": turned,
                "told": [d for d in said["doubts"] if d in ("rows", "joined", "place", "order", "words", "borders", "numbers", "unread")] + ["artifact"] * any(x["kind"] in ("artifact", "twice") for x in said["left_out"]) + ["pages"] * any(x["rule"] == "7.1" for x in said["refused"])}
    except Exception as e:  # noqa: BLE001
        return {"file": path, "error": f"{type(e).__name__}: {e}"[:200]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--corpus", default=str(ROOT / "tests/cases"))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--show", type=int, default=12)
    parser.add_argument("--out")
    parser.add_argument("--keep", help="a folder for the tagged files")
    parser.add_argument("--part", default="0/1")
    args = parser.parse_args()
    part, parts = map(int, args.part.split("/"))
    files = sorted(str(f) for f in Path(args.corpus).rglob("*.pdf"))[part::parts]
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(one, [(f, args.keep and os.path.join(args.keep, Path(f).name)) for f in files]))
    if args.out:
        Path(args.out).write_text(json.dumps(rows))
    # where not even a third of the words is found either way, the other reader sees other letters than `text`: those of fields, or Arabic from the left
    good = [r for r in rows if "with" in r and r["words"] >= 8 and max(r["with"][1], r["without"][1]) >= 0.35]
    print(f"{len(files)} files, {len(good)} with words; not tagged {sum('with' not in r and 'error' not in r for r in rows)}, not read by the test {sum('error' in r for r in rows)}")
    for k in ("without", "with", "seams"):
        print(f"{k:8} in order {sum(r[k][0] for r in good) / max(len(good), 1):.4f}  there {sum(r[k][1] for r in good) / max(len(good), 1):.4f}")
    worse = sorted((r for r in good if r["with"][0] < r["without"][0] - 0.02 or r["with"][1] < r["without"][1] - 0.02), key=lambda r: r["with"][0] - r["without"][0])
    silent = sorted((r for r in good if not r["told"] and (r["with"][0] < 0.9 or r["with"][1] < 0.97 or r["turned"] > 1)), key=lambda r: r["with"][0])
    for name, rows_ in (("worse with tags than without", worse), ("out of order, glued or not read, and not told", silent)):
        print(f"{len(rows_)} {name}")
        for r in rows_[: args.show]:
            print("  ", Path(r["file"]).name, "with", [round(x, 3) for x in r["with"]], "without", [round(x, 3) for x in r["without"]], "told", ",".join(r["told"]))
    sys.exit(bool(silent or any(not r["told"] for r in worse)))


if __name__ == "__main__":
    main()
