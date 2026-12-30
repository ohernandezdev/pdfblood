#!/usr/bin/env python3
"""Random papers in which one person is named in many ways: in one to three columns, with notes, heads and feet, hyphens and lines that stand at different heights, over
the ends of lines, columns and pages. After `redact` with the name, by a list and by finds, nothing of it may be left without a word; and other people who have
the first name or the surname too have to stay.

    python3 -I tools/redact_papers.py [--papers N] [--seed S] [--jobs J] [--show K]

Ends with 1 when something of the name was left with the status 0, a file was refused, or the list took somebody else."""
import argparse
import concurrent.futures
import pathlib
import random
import re
import shutil
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import redact_test as made  # noqa: E402

FILL = "the of and to in clerk harbour paper read said went about list ward noon quiet mill letter came before after when nobody could that this from with".split()
HEADS = ["Letterhead of the Harbour Mills", "Harbour Mills v. Doe", "Annual report 2026"]
FORMS = {"Quillon Vexmoor": 9, "Quillon A. Vexmoor": 4, "Quillon Anselm Vexmoor": 4, "Vexmoor, Quillon": 2, "Vexmoor, Quillon A.": 2, "VEXMOOR, QUILLON": 1, "Dr. Quillon Vexmoor": 1, "Quillon Vexmoor Jr.": 1, "Quillon Vexmoor's": 1, "Q. Vexmoor": 2, "Q. A. Vexmoor": 1}
OTHERS = ["Maren Vexmoor", "Quillon Talmoor", "Talmoor, Quillon,", "Vexmoor, Maren,", "Mr. Vexmoor", "Brisa Talmoor", "Dear Quillon,"]
OWN = re.compile(r".{0,25}(?:Quil|illon|Vexm|moor|VEXM|QUIL|Anselm|\bQ\.|\bA\.).{0,25}")


def long(text, size):
    return sum(made.letter_width(c) for c in text) * size / 1000


def words(r, n, others):
    out = []
    while len(out) < n:
        if others and r.random() < .05:
            # far enough from the next name to be nobody's
            out += r.choice(OTHERS).split() + r.choices(FILL, k=5)
        elif r.random() < .05:
            out += [*r.choices(list(FORMS), list(FORMS.values()))[0].split(), r.choice(FILL)]
        else:
            out.append(r.choice(FILL))
    return out


def set_lines(r, text, width, size, hyphens):
    lines, line = [], ""
    for w in text:
        if long(f"{line} {w}", size) <= width:
            line = f"{line} {w}".strip()
            continue
        k = r.randint(3, len(w) - 3) if hyphens and len(w) > 6 and r.random() < .5 else 0
        if k and w[:k].isalpha() and long(f"{line} {w[:k]}-", size) <= width:
            lines.append(f"{line} {w[:k]}-".strip())
            line = w[k:]
        else:
            lines.append(line)
            line = w
    return [*lines, line]


def paper(r, others):
    size, columns, gutter, lead = r.choice([8, 9, 10, 11]), r.choice([1, 1, 2, 2, 3]), r.choice([9, 12, 18, 30]), r.choice([1.15, 1.3, 1.5])
    notes, hyphens, head, foot, shift, count = not others and r.random() < .4, not others and r.random() < .4, r.random() < .6, r.random() < .6, r.choice([0, 0, 3]), r.choice([1, 2, 3])
    wide, small, where, step = (500 - gutter * (columns - 1)) / columns, round(size * .8, 2), r.choice([56, 280]), size * lead
    text = set_lines(r, words(r, 450 * count, others), wide, size, hyphens)
    below = set_lines(r, words(r, 160, others), wide, small, hyphens) if notes else []
    title, pages, blank = r.choice(HEADS), [], r.choice(["", " "])
    for p in range(count):
        lines = [(56, 765, 8.5, title)] * head + [(where, 30, 8.5, f"Page {p + 1} of {count}")] * foot
        for c in range(columns):
            x, y, low = round(56 + c * (wide + gutter), 2), 735 - (shift if c % 2 else 0), 60 + (8 * size if notes else 0)
            while y > low and text:
                lines.append((x, round(y, 2), size, text.pop(0) + blank))
                y -= step * (1.5 if r.random() < .04 else 1)
            y = low - size
            while notes and y > 45 and below:
                lines.append((x, round(y, 2), small, below.pop(0)))
                y -= size * .95
        pages.append(lines)
    return pages


def one(seed):
    """What went wrong, by the way of asking: (left without a word or refused, only told, others that went)."""
    r = random.Random(seed)
    others, name, out = r.random() < .4, f"p{seed}", {}
    pages = paper(r, others)
    made.paper(*pages, name=f"{name}.pdf")
    (made.WORK / f"{name}.txt").write_text("Quillon Vexmoor\n")
    listed = made.run("pii", f"{name}.pdf", "--text-file", f"{name}.txt", "--types", "iban", "--json")
    (made.WORK / f"{name}.json").write_bytes(listed.stdout)
    text = " ".join(t for lines in pages for *_, t in lines)
    for way, args in (("list", ("--text-file", f"{name}.txt")), ("finds", ("--from", f"{name}.json"))):
        p = made.run("redact", f"{name}.pdf", *args, "-o", f"{name}.out.pdf", "--force")
        left = made.run("text", f"{name}.out.pdf").stdout.decode() if p.returncode in (0, 6) else ""
        silent, gone = [] if p.returncode in (0, 6) else [f"status {p.returncode} {p.stderr[-200:]}"], []
        if others:
            # `Mr. Vexmoor` is the one who stands there with the whole name
            stay = len(re.findall(r"Maren Vexmoor|Vexmoor, Maren", text))
            gone = [w for w, n in (("Vexmoor", stay), *((w, text.count(w)) for w in ("Maren", "Talmoor", "Brisa"))) if left.count(w) < n]
        elif p.returncode == 0:
            silent += OWN.findall(left)
        out[way] = silent, p.returncode == 6, gone
    for file in made.WORK.glob(f"{name}.*"):
        file.unlink()
    return seed, out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--papers", type=int, default=600)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--show", type=int, default=10)
    o = p.parse_args()
    made.WORK = pathlib.Path(tempfile.mkdtemp(prefix="pdfblood-papers-"))
    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        results = list(pool.map(one, range(o.seed, o.seed + o.papers)))
    shutil.rmtree(made.WORK)
    bad = [(seed, way, *found) for seed, out in results for way, found in out.items() if found[0] or found[2]]
    for seed, way, silent, _, gone in bad[:o.show]:
        print(seed, way, silent[:3], gone)
    told = {way: sum(out[way][1] for _, out in results) for way in ("list", "finds")}
    print(f"papers: {len(results)}, of which something was left without a word or that were refused {sum(bool(b[2]) for b in bad)}, told only {told}, that lost somebody else: by a list {sum(bool(b[4]) for b in bad if b[1] == 'list')}, by finds {sum(bool(b[4]) for b in bad if b[1] == 'finds')}")
    sys.exit(any(b[2] or b[1] == "list" for b in bad))


if __name__ == "__main__":
    main()
