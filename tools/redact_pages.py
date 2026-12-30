#!/usr/bin/env python3
"""Pages that share forms, masks, patterns, pictures and states, made at random, with areas on some of them.

What `redact` makes of a page must not depend on the pages before it: each document is redacted whole, and each of its pages by itself as a
document of one page. Both have to come out the same, down to the last thing that a page leads to. What it once found out about something
shared and kept for the next page, though it held for this one alone, shows here.

    python3 -I tools/redact_pages.py [--cases 200] [--seed 0] [--jobs 4] [--show 3]
"""
import argparse, concurrent.futures, pathlib, random, shutil, sys, tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import redact_test as made
from pdf_reader import Pdf, Ref

NAME = "Jane Roe"
WORDS = ["Quillon", "Vexmoor", "seen there", "Dayton", NAME, "born 1981", "(x)"]


def line(r):
    word = r.choice(WORDS).replace("(", "\\(").replace(")", "\\)")
    return f"BT /H {r.choice([9, 12, 20])} Tf {r.randint(20, 400)} {r.randint(40, 740)} Td ({word}) Tj ET\n"


def shape(r):
    x, y = r.randint(20, 500), r.randint(40, 700)
    return r.choice([f"{x} {y} m {x + 30} {y + 50} {x + 60} {y - 20} {x + 90} {y} c S\n", f"{x} {y} 80 .7 re f\n", f"{x} {y} m {x + 20} {y + 31} l {x + 44} {y + 7} l h f\n"])


def content(r, names, depth):
    """Some drawing that uses the things in `names`, which are by kind."""
    out = ""
    for _ in range(r.randint(1, 4)):
        what = r.random()
        moved = f"1 0 0 1 {r.choice([0, 0, 40])} {r.choice([0, 0, -300, 25])} cm " if r.random() < .5 else ""
        if what < .3:
            out += line(r)
        elif what < .42:
            out += shape(r)
        elif what < .58 and names["F"]:
            out += f"q {moved}/{r.choice(names['F'])} Do Q\n"
        elif what < .72 and names["G"]:
            out += f"q {moved}/{r.choice(names['G'])} gs {r.choice(['', '0 0 612 792 re f ', line(r)])}Q\n"
        elif what < .86 and names["P"]:
            out += f"q /Pattern cs /{r.choice(names['P'])} scn {r.randint(0, 200)} {r.randint(0, 400)} {r.randint(200, 412)} {r.randint(200, 392)} re f Q\n"
        elif names["I"]:
            out += f"q {r.randint(150, 400)} 0 0 {r.randint(80, 300)} {r.randint(20, 150)} {r.randint(50, 450)} cm /{r.choice(names['I'])} Do Q\n"
    return out


def document(seed, only=None):
    """The document of a seed; `only` leaves one of its pages in the tree."""
    r = random.Random(seed)
    m = made.Maker()
    m.add("root", "<</Type/Catalog/Pages {tree}>>").add("helv", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
    names = {k: [] for k in "FGPI"}
    use = lambda: "/Resources {res}" if r.random() < .3 else "/Resources<</Font<</H {helv}>>" + "".join(f"/{key}<<" + "".join(f"/{n} {{{n}}}" for k in kinds for n in names[k]) + ">>" for key, kinds in (("XObject", "FI"), ("ExtGState", "G"), ("Pattern", "P"))) + ">>"
    for k in range(r.randint(1, 2)):
        m.add(f"I{k}", "<</Type/XObject/Subtype/Image/Width 40/Height 30/BitsPerComponent 8/ColorSpace/DeviceGray>>", bytes(r.randrange(1, 256) for _ in range(1200)))
        names["I"].append(f"I{k}")
    for k in range(r.randint(2, 6)):
        kind = r.choice("FGGP")
        n = f"{kind}{k}"
        if kind == "F":
            m.add(n, f"<</Type/XObject/Subtype/Form/BBox[0 0 612 792]{use()}>>", content(r, names, 1).encode())
        elif kind == "G":
            m.add(f"{n}g", f"<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Group<</S/Transparency/CS/DeviceGray>>{use()}>>", ("1 g " + content(r, names, 1)).encode())
            m.add(n, f"<</Type/ExtGState/SMask<</S/{r.choice(['Luminosity', 'Alpha'])}/G {{{n}g}}>>>>")
        else:
            wide, high = r.choice([(612, 792), (612, 792), (400, 300), (90, 60)])
            m.add(n, f"<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 {wide} {high}]/XStep {wide}/YStep {high}{use()}>>", content(r, names, 1).encode())
        names[kind].append(n)
    m.add("res", "<</Font<</H {helv}>>" + "".join(f"/{key}<<" + "".join(f"/{n} {{{n}}}" for k in kinds for n in names[k]) + ">>" for key, kinds in (("XObject", "FI"), ("ExtGState", "G"), ("Pattern", "P"))) + ">>")
    pages, areas = r.randint(2, 4), {}
    corner = (r.randint(20, 200), r.randint(40, 300))
    kids = []
    for k in range(pages):
        # the pictures are shown whole by each page: what is trimmed goes by all pages that show them
        body = content(r, names, 0) + content(r, names, 0) + "".join(f"q 40 0 0 30 {9 + 50 * i} 5 cm /I{i} Do Q\n" for i in range(len(names["I"])))
        high = r.choice([792, 792, 792, 842])
        turn = r.choice(["", "", "/Rotate 90"])
        m.add(f"c{k}", "<<>>", body.encode())
        if only in (None, k):
            m.add(f"p{k}", f"<</Type/Page/Parent {{tree}}/MediaBox[0 0 612 {high}]{turn}/Resources {{res}}/Contents {{c{k}}}>>")
            kids.append(f"p{k}")
        if r.random() < .7:
            x, y = corner if r.random() < .6 else (r.randint(20, 300), r.randint(40, 500))
            areas[k] = [(x, y, x + r.randint(40, 300), y + r.randint(15, 200))]
    m.add("tree", f"<</Type/Pages/Count {len(kids)}/Kids[{''.join('{' + n + '}' for n in kids)}]>>")
    return m, areas, pages


def dump(pdf, value, seen=()):
    """All that a value leads to, without the numbers of objects."""
    if isinstance(value, Ref):
        return "again" if value in seen or len(seen) > 40 else dump(pdf, pdf[value], seen + (value,))
    if isinstance(value, dict):
        out = {k: dump(pdf, v, seen) for k, v in value.items() if k not in ("Parent", "Length", "Filter", "DecodeParms")}
        return (out, value.data()) if hasattr(value, "data") else out
    return [dump(pdf, v, seen) for v in value] if isinstance(value, list) else value


def one(seed):
    m, areas, pages = document(seed)
    whole = f"d{seed}.pdf"
    m.write(whole)
    args = lambda ks: [x for i, k in enumerate(ks) for a in areas.get(k, []) for x in ("--area", f"{i + 1}:" + ",".join(map(str, a)))]
    r = made.run("redact", whole, "--text", NAME, *args(range(pages)), "-o", f"d{seed}.out.pdf")
    faults = []
    if r.returncode not in (0, 6):
        # two runs that are refused are the same
        return seed, [], "refused"
    together = made_pages(f"d{seed}.out.pdf")
    for k in range(pages):
        single, _, _ = document(seed, k)
        single.write(f"d{seed}-{k}.pdf")
        q = made.run("redact", f"d{seed}-{k}.pdf", "--text", NAME, *args([k]), "-o", f"d{seed}-{k}.out.pdf")
        if q.returncode in (0, 6):
            alone = made_pages(f"d{seed}-{k}.out.pdf")[0]
            if alone != together[k]:
                faults.append(f"page {k + 1} of {pages}, areas {areas}")
    for f in made.WORK.glob(f"d{seed}[-.]*"):
        if not faults:
            f.unlink()
    return seed, faults, "done"


def made_pages(name):
    pdf = Pdf((made.WORK / name).read_bytes())
    return [dump(pdf, p) for p in pages_of(pdf)]


def pages_of(pdf):
    out, todo = [], [pdf.get(pdf.trailer, "Root", "Pages")]
    while todo:
        node = todo.pop(0)
        if "Kids" in node:
            todo = [pdf[k] for k in pdf.get(node, "Kids")] + todo
        else:
            out.append(node)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cases", type=int, default=200)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--show", type=int, default=3)
    p.add_argument("--work", default="")
    o = p.parse_args()
    made.WORK = pathlib.Path(o.work or tempfile.mkdtemp(prefix="pdfblood-pages-"))
    made.WORK.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        results = list(pool.map(one, range(o.seed, o.seed + o.cases)))
    bad = [x for x in results if x[1]]
    for seed, faults, _ in bad[:o.show]:
        print(seed, faults)
    print(f"pages: {len(results)} documents, {sum(x[2] == 'refused' for x in results)} refused, {len(bad)} in which a page depends on the others")
    if not o.work:
        shutil.rmtree(made.WORK, ignore_errors=True)
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
