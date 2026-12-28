#!/usr/bin/env python3
"""End-to-end tests of merge, split, rotate and pages on PDFs built here. What comes out is read with the strict reader of
pdf_reader.py. Run from the root of the repository after building ./pdfblood."""

import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from pdf_reader import Name, Pdf, Ref  # noqa: E402
from processes import BIN, ROOT, WINDOWS, end, interrupt, may_link, second_process  # noqa: E402

WORK = ROOT / "build" / "edit"
failures = []


def check(name, good, why=""):
    if not good:
        failures.append(name)
        print(f"FAIL {name}: {why}")


def run(*args, stdin=None, **env):
    return subprocess.run([BIN, *map(str, args)], capture_output=True, cwd=WORK, input=stdin, timeout=30,
                          env={k: v for k, v in os.environ.items() if not k.startswith("PDFBLOOD")} | env)


class Maker:
    """Builds a PDF object by object; `{name}` in a body stands for a reference to the object of that name."""

    def __init__(self):
        self.names, self.bodies = {}, {}

    def ref(self, name):
        return self.names.setdefault(name, len(self.names) + 1)

    def add(self, name, body, data=None):
        self.ref(name)
        self.bodies[name] = (body, data)
        return self

    def write(self, file, trailer="", version="1.7"):
        import re
        fill = lambda text: re.sub(r"\{(\w+)\}", lambda m: f" {self.ref(m[1])} 0 R ", text).encode("latin1")
        done, out, where = {}, bytearray(f"%PDF-{version}\n".encode()), {}
        while len(done) < len(self.bodies):
            for name in list(self.bodies):
                if name not in done:
                    done[name] = fill(self.bodies[name][0])
        for name, body in done.items():
            data = self.bodies[name][1]
            where[self.names[name]] = len(out)
            out += b"%d 0 obj\n" % self.names[name]
            if data is None:
                out += body
            else:
                out += body[:-2] + b"/Length %d>>\nstream\n%s\nendstream" % (len(data), data)
            out += b"\nendobj\n"
        start, size = len(out), len(self.names) + 1
        out += b"xref\n0 %d\n0000000000 65535 f \n" % size
        for n in range(1, size):
            out += b"%010d 00000 n \n" % where[n] if n in where else b"0000000000 00000 f \n"
        out += b"trailer\n" + fill(f"<</Size {size}/Root {{root}}{trailer}>>") + b"\nstartxref\n%d\n%%%%EOF\n" % start
        (WORK / file).write_bytes(out)
        return file


def book(pages=4, catalog="", page=lambda i: "", tag="A"):
    """Pages that share one dictionary of resources, each with a picture and a font of its own."""
    m = Maker()
    m.add("root", f"<</Type/Catalog/Pages {{tree}}{catalog}>>")
    m.add("tree", f"<</Type/Pages/Count {pages}/MediaBox[0 0 200 300]/Resources {{shared}}/Kids[{' '.join(f'{{p{i}}}' for i in range(1, pages + 1))}]>>")
    fonts = "".join(f"/F{i} {{f{i}}}" for i in range(1, pages + 1))
    pictures = "".join(f"/Im{i} {{x{i}}}" for i in range(1, pages + 1))
    m.add("shared", f"<</Font<<{fonts}>>/XObject<<{pictures}>>>>")
    for i in range(1, pages + 1):
        m.add(f"f{i}", f"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Name/{tag}{i}font>>")
        m.add(f"x{i}", "<</Type/XObject/Subtype/Image/Width 8/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", f"{tag}{i}secret"[:8].ljust(8).encode())
        m.add(f"p{i}", f"<</Type/Page/Parent {{tree}}/Contents {{c{i}}}{page(i)}>>")
        m.add(f"c{i}", "<<>>", f"BT /F{i} 12 Tf 20 200 Td ({tag} page {i}) Tj ET q 8 0 0 8 0 0 cm /Im{i} Do Q".encode())
    return m


def text_of(file):
    return [t.strip() for t in run("text", file).stdout.decode().split("\f")]


def out(file):
    return Pdf((WORK / file).read_bytes())


def good(name, r, status=0):
    check(name, r.returncode == status, (r.returncode, r.stdout[-200:], r.stderr[-400:]))
    return r


def test_pages():
    book().write("a.pdf")
    book(3, tag="B").write("b.pdf")
    before = (WORK / "a.pdf").read_bytes()
    r = good("merge", run("merge", "a.pdf", "b.pdf", "--pages", "3,1", "a.pdf", "--pages=2-", "-o", "m.pdf"))
    check("merge says what it wrote", r.stdout.startswith(b"m.pdf: 9 pages, ") and not r.stderr, (r.stdout, r.stderr))
    check("merge", text_of("m.pdf") == ["A page 1", "A page 2", "A page 3", "A page 4", "B page 3", "B page 1", "A page 2", "A page 3", "A page 4"], text_of("m.pdf"))
    good("pages", run("pages", "a.pdf", "--keep", "4,1-2,4", "-o", "p.pdf"))
    check("pages", text_of("p.pdf") == ["A page 4", "A page 1", "A page 2", "A page 4"], text_of("p.pdf"))
    good("backwards", run("pages", "a.pdf", "--keep", "z-1", "-o", "p2.pdf"))
    check("backwards", text_of("p2.pdf") == [f"A page {i}" for i in (4, 3, 2, 1)])
    good("drop", run("pages", "a.pdf", "--drop", "2-3", "-o", "p3.pdf"))
    check("drop", text_of("p3.pdf") == ["A page 1", "A page 4"])
    good("rotate", run("rotate", "a.pdf", "--by", "90", "--pages", "2", "-o", "r.pdf"))
    good("rotate again", run("rotate", "r.pdf", "--by", "-90", "--pages", "1-2", "-o", "r2.pdf"))
    turns = lambda f: [out(f)[p].get("Rotate", 0) for p in out(f).pages]
    check("rotate", turns("r.pdf") == [0, 90, 0, 0] and turns("r2.pdf") == [270, 0, 0, 0], (turns("r.pdf"), turns("r2.pdf")))
    check("the input is untouched", (WORK / "a.pdf").read_bytes() == before)
    big = book(100)
    big.write("big.pdf")
    good("many pages", run("merge", "big.pdf", *["big.pdf"] * 11, "-o", "big12.pdf"))
    d = out("big12.pdf")
    check("many pages", len(d.pages) == 1200 and len(d[d.root["Pages"]]["Kids"]) <= 32, len(d.pages))
    for f in ("m.pdf", "p.pdf", "r.pdf", "big12.pdf"):
        d = out(f)
        check(f"{f}: nothing superfluous", len(d.reachable()) + sum(1 for n in d.where if d[Ref(n)].get("Type") in ("ObjStm", "XRef")
              if isinstance(d[Ref(n)], dict)) == len(d.where), (len(d.reachable()), len(d.where)))
    good("the same again", run("merge", "a.pdf", "b.pdf", "--pages", "3,1", "a.pdf", "--pages=2-", "-o", "m2.pdf"))
    check("the same input gives the same bytes", (WORK / "m.pdf").read_bytes() == (WORK / "m2.pdf").read_bytes())


def test_split():
    catalog = ("/Outlines {marks}/Names<</Dests{names}/EmbeddedFiles<</Names[(plan){file}]>>>>/AcroForm<</Fields[{field}{own}]/DR<<>>>>"
               "/OCProperties<</OCGs[{l1}{l2}]/D<</Order[{l1}{l2}]/OFF[{l2}]>>>>/PageLabels<</Nums[0<</S/r>>2<</S/D/St 7>>]>>")
    notes = {1: "/Annots[{link}{w1}]/B[{bead}]", 2: "/Annots[{w2}]/Resources<</Font<</F2{f2}/F1{f1}>>/XObject<</Im2{x2}/Im3{x3}>>/Properties<</L{l2}>>>>",
             3: "/Annots[{w3}{back}]"}
    m = book(4, catalog, lambda i: notes.get(i, ""))
    m.add("marks", "<</First{m1}/Last{m2}/Count 2>>")
    m.add("m1", "<</Title(Mark one)/Parent{marks}/Next{m2}/Dest[{p1}/Fit]>>")
    m.add("m2", "<</Title(Mark two)/Parent{marks}/Prev{m1}/First{m3}/Last{m3}/Count -1/A<</S/GoTo/D(three)>>>>")
    m.add("m3", "<</Title(Mark three)/Parent{m2}/Dest(three)>>")
    m.add("names", "<</Names[(one)[{p1}/Fit](three)<</D[{p3}/XYZ 0 0 0]>>]>>")
    m.add("file", "<</Type/Filespec/F(plan.txt)/EF<</F{data}>>>>").add("data", "<<>>", b"attached words")
    m.add("link", "<</Type/Annot/Subtype/Link/Rect[0 0 9 9]/Dest(three)/P{p1}>>")
    m.add("back", "<</Type/Annot/Subtype/Link/Rect[0 0 9 9]/A<</S/GoTo/D[{p3}/Fit]>>/P{p3}>>")
    m.add("bead", "<</P{p1}/N{bead}/V{bead}/T{bead}>>")
    m.add("field", "<</FT/Tx/T(name)/V(shared value)/Kids[{w1}{w2}]>>")
    m.add("w1", "<</Type/Annot/Subtype/Widget/Parent{field}/Rect[0 0 9 9]/P{p1}>>")
    m.add("w2", "<</Type/Annot/Subtype/Widget/Parent{field}/Rect[0 0 9 9]/P{p2}/MK<</CA(second)>>>>")
    m.add("own", "<</FT/Tx/T(third)/V(third value)/Kids[{w3}]>>")
    m.add("w3", "<</Type/Annot/Subtype/Widget/Parent{own}/Rect[0 0 9 9]/P{p3}>>")
    m.add("l1", "<</Type/OCG/Name(layer one)>>").add("l2", "<</Type/OCG/Name(layer two)>>")
    m.add("c2", "<<>>", b"BT /F2 12 Tf 20 200 Td (A page 2) Tj ET /OC /L BDC /Im2 Do EMC")
    m.write("s.pdf")
    r = good("split", run("split", "s.pdf", "-o", "parts"))
    files = sorted(os.listdir(WORK / "parts"))
    check("split: names", files == [f"s-{i}.pdf" for i in range(1, 5)], files)
    parts = [out(f"parts/{f}") for f in files]
    said = r.stderr.decode()
    check("split: what is left out is said", "1 attachment" in said and "1 link to a page in another part" in said, said)
    for i, d in enumerate(parts, 1):
        all_of_it = d.everything()
        check(f"split {i}: its page", len(d.pages) == 1 and text_of(f"parts/s-{i}.pdf")[0].startswith(f"A page {i}"))
        for k in range(1, 5):
            if k != i:
                for secret in (f"A page {k}", f"A{k}secret"[:8], f"A{k}font"):
                    check(f"split {i}: nothing of page {k}", secret.encode() not in all_of_it, secret)
        for secret, owner in (("shared value", (1, 2)), ("third value", (3,)), ("second", (2,)), ("Mark one", (1,)), ("Mark three", (3,)),
                              ("layer two", (2,)), ("layer one", ()), ("attached words", ()), ("plan.txt", ())):
            check(f"split {i}: {secret}", (secret.encode() in all_of_it) == (i in owner), i in owner)
    one, two, three, four = parts
    link = one[one[one.pages[0]]["Annots"][0]]
    check("split: a link that lost its page", "Dest" not in link and link["P"] == one.pages[0], link)
    back = three[three[three.pages[0]]["Annots"][1]]
    check("split: a link that kept it", three.get(back, "A", "D")[0] == three.pages[0], back)
    check("split: bookmarks", [(d, t) for d, t, _ in three.bookmarks()] == [(0, b"Mark two"), (1, b"Mark three")])
    check("split: names", list(three.tree(three.root["Names"]["Dests"])) == [b"three"] and "Names" not in two.root)
    check("split: fields", [three[f]["T"] for f in three[three.root["AcroForm"]]["Fields"]] == [b"third"] and "AcroForm" not in four.root)
    check("split: layers", two.root["OCProperties"]["OCGs"] == two.root["OCProperties"]["D"]["OFF"] and "OCProperties" not in one.root, two.root)
    labels = [p.root["PageLabels"]["Nums"][1] for p in parts]
    check("split: labels", labels == [{"S": "r"}, {"S": "r", "St": 2}, {"S": "D", "St": 7}, {"S": "D", "St": 8}], labels)

    good("split by bookmarks", run("split", "s.pdf", "--bookmarks", "-o", "chapters", "--json"))
    j = json.loads(run("split", "s.pdf", "--bookmarks", "-o", "chapters", "--json", "--force").stdout)
    check("split by bookmarks", [(f["first_page"], f["last_page"], f["title"]) for f in j["files"]] == [(1, 2, "Mark one"), (3, 4, "Mark two")], j)
    good("split by ranges", run("split", "s.pdf", "--ranges", "2-3,1,4-", "-o", "ranges"))
    check("split by ranges", sorted(os.listdir(WORK / "ranges")) == ["s-1.pdf", "s-2-3.pdf", "s-4.pdf"], os.listdir(WORK / "ranges"))
    good("split every", run("split", "s.pdf", "--every", "3", "-o", "every"))
    check("split every", sorted(os.listdir(WORK / "every")) == ["s-1-3.pdf", "s-4.pdf"], os.listdir(WORK / "every"))
    r = run("split", "a.pdf", "--bookmarks", "-o", "none")
    check("no bookmarks", r.returncode == 2 and b"no bookmarks" in r.stderr, r.stderr)
    # together again
    good("merged again", run("merge", *[f"parts/{f}" for f in files], "-o", "again.pdf"))
    d = out("again.pdf")
    check("merged again: fields", [d[f]["T"] for f in d[d.root["AcroForm"]]["Fields"]] == [b"name", b"name-2", b"third"])


def test_merge_keeps():
    def one(tag, label):
        catalog = ("/Outlines{marks}/Names<</Dests{names}/EmbeddedFiles<</Names[(plan){file}]>>/JavaScript<</Names[(go){js}]>>>>/Dests<</old[{p2}/Fit]>>"
                   "/AcroForm<</Fields[{field}]/DA(/Helv 9 Tf)/DR<</Font<</Helv{helv}>>>>>>/StructTreeRoot{tags}/MarkInfo<</Marked true>>"
                   "/OCProperties<</OCGs[{l1}]/D<</Order[{l1}]/BaseState/" + ("OFF" if tag == "B" else "ON") + ">>>>/Metadata{meta}" + label)
        m = book(2, catalog, lambda i: f"/StructParents {i - 1}" + ("/Annots[{w}{link}{older}]" if i == 1 else ""), tag)
        m.add("marks", "<</First{m1}/Last{m1}>>").add("m1", f"<</Title(Mark {tag})/Parent{{marks}}/Dest(two)/SE{{t1}}>>")
        m.add("names", "<</Names[(two)[{p2}/Fit]]>>")
        m.add("file", f"<</Type/Filespec/F({tag}.txt)>>").add("js", f"<</S/JavaScript/JS(run {tag})>>")
        m.add("field", "<</FT/Tx/T(name)/V(v)/Kids[{w}]>>")
        m.add("w", "<</Type/Annot/Subtype/Widget/Parent{field}/Rect[0 0 9 9]/P{p1}/StructParent 2" + ("/DA(0 g /Helv 8 Tf)" if tag == "B" else "") + ">>")
        m.add("link", "<</Type/Annot/Subtype/Link/Rect[0 0 9 9]/Dest(two)>>").add("older", "<</Type/Annot/Subtype/Link/Rect[0 0 9 9]/Dest/old>>")
        m.add("helv", f"<</Type/Font/Subtype/Type1/BaseFont/{'Helvetica' if tag == 'A' else 'Courier'}>>")
        m.add("tags", "<</Type/StructTreeRoot/K[{t1}]/ParentTree{nums}/ParentTreeNextKey 3/RoleMap<</Head/" + ("H1" if tag == "A" else "H2") + "/Own" + tag + "/P>>>>")
        m.add("t1", "<</S/Head/P{tags}/Pg{p1}/K 0>>").add("nums", "<</Nums[0[{t1}]1[{t1}]2{t1}]>>")
        m.add("l1", f"<</Type/OCG/Name(layer {tag})>>")
        m.add("meta", "<</Type/Metadata/Subtype/XML>>", f"<x>about {tag}".encode() + b" " * 100)
        m.add("info", f"<</Title(Title {tag})>>")
        return m.write(f"k{tag}.pdf", "/Info{info}/ID[<" + tag.encode().hex() * 16 + "><00>]", "1.4" if tag == "A" else "2.0")
    one("A", "/Lang(es)")
    one("B", "/PageLabels<</Nums[0<</P(x)>>]>>")
    r = good("merge keeps", run("merge", "kA.pdf", "kB.pdf", "-o", "k.pdf"))
    d, said = out("k.pdf"), r.stderr.decode()
    check("merge: renamed", "form field was renamed" in said and "2 named destinations were renamed" in said, said)
    check("merge: version", d.bytes[:8] == b"%PDF-1.5" and d.root["Version"] == "2.0", d.bytes[:8])
    marks = d.bookmarks()
    check("merge: bookmarks", [t for _, t, _ in marks] == [b"Mark A", b"Mark B"])
    names = d.tree(d.root["Names"]["Dests"])
    where = {k: d.pages.index(d[v][0]) for k, v in names.items()}
    check("merge: destinations", where == {b"two": 1, b"old": 1, b"two-2": 3, b"old-2": 3}, where)
    check("merge: bookmarks lead to their page", [where[m["Dest"]] for _, _, m in marks] == [1, 3])
    links = [[d[a]["Dest"] for a in d[p].get("Annots", []) if d[a]["Subtype"] == "Link"] for p in d.pages]
    check("merge: links", [[where[x] for x in l] for l in links] == [[1, 1], [], [3, 3], []], links)
    form = d[d.root["AcroForm"]]
    check("merge: fields", [d[f]["T"] for f in form["Fields"]] == [b"name", b"name-2"], form)
    fonts = {k: d[v]["BaseFont"] for k, v in form["DR"]["Font"].items()}
    second = d[form["Fields"][1]]
    widget = d[second["Kids"][0]]
    check("merge: fonts of the form", fonts == {"Helv": "Helvetica", "Helv-2": "Courier"} and second["DA"] == b"/Helv-2 9 Tf" and widget["DA"] == b"0 g /Helv-2 8 Tf", (fonts, second, widget))
    check("merge: attachments", list(d.tree(d.root["Names"]["EmbeddedFiles"])) == [b"plan", b"plan-2"])
    check("merge: scripts", list(d.tree(d.root["Names"]["JavaScript"])) == [b"go", b"go-2"])
    layers = d.root["OCProperties"]
    check("merge: layers", [d[g]["Name"] for g in layers["OCGs"]] == [b"layer A", b"layer B"] and layers["D"]["OFF"] == layers["OCGs"][1:], layers)
    tags = d[d.root["StructTreeRoot"]]
    keys = d.tree(tags["ParentTree"], "Nums")
    check("merge: tags", [d[p]["StructParents"] for p in d.pages] == [0, 1, 3, 4] and list(keys) == list(range(6)) and tags["ParentTreeNextKey"] == 6, keys)
    check("merge: tags lead to their page", [d.pages.index(d[t]["Pg"]) for t in tags["K"]] == [0, 2] and all(d[t]["P"] == d.root["StructTreeRoot"] for t in tags["K"]))
    check("merge: a widget knows its tag", widget["StructParent"] == 5 and d[keys[5]]["Pg"] == d.pages[2])
    check("merge: roles", tags["RoleMap"] == {"Head": "H1", "OwnA": "P", "OwnB": "P"} and "different meanings" in said, tags["RoleMap"])
    check("merge: labels", d.root["PageLabels"]["Nums"] == [0, {"S": "D"}, 2, {"P": b"x"}], d.root["PageLabels"])
    check("merge: title and metadata of the first", d[d.trailer["Info"]]["Title"] == b"Title A" and b"about A" in d.everything() and b"about B" not in d.everything() and d.root["Lang"] == b"es")
    check("merge: identifier", d.trailer["ID"][0] == b"A" * 16 and d.trailer["ID"][1] != b"A" * 16, d.trailer["ID"])
    r = good("half of a tagged file", run("pages", "kA.pdf", "--keep", "1", "-o", "half.pdf"))
    d = out("half.pdf")
    check("half: tags go and it is said", "StructTreeRoot" not in d.root and "StructParents" not in d[d.pages[0]] and b"tags for accessibility" in r.stderr and b"Head" not in d.everything(), r.stderr)
    check("half: attachments stay", b"A.txt" in d.everything() and b"run A" not in d.everything() and b"scripts" in r.stderr, r.stderr)
    good("reordered", run("pages", "kA.pdf", "--keep", "2,1", "-o", "turned.pdf"))
    d = out("turned.pdf")
    check("reordered: all is kept", [t["S"] for t in map(d.__getitem__, d[d.root["StructTreeRoot"]]["K"])] == ["Head"] and b"run A" in d.everything())
    good("the same twice", run("merge", "kA.pdf", "kA.pdf", "-o", "twice.pdf"))
    d = out("twice.pdf")
    check("the same twice: pictures once", d.everything().count(b"A1secret"[:8]) <= 2 and len(d.tree(d.root["Names"]["Dests"])) == 4)


def test_odd_places():
    m = book(3, "/Names<</Dests{names}>>", lambda i: "/Annots[{a}{b}{c}]" if i == 2 else "")
    m.add("names", "<</Names[(count)[2/Fit]]>>")
    m.add("a", "<</Type/Annot/Subtype/Link/Rect[0 0 9 9]/Dest[0/Fit]>>").add("b", "<</Type/Annot/Subtype/Link/Rect[0 0 9 9]/Dest(count)>>")
    m.add("c", "<</Type/Annot/Subtype/Link/Rect[0 0 9 9]/A<</S/GoToR/F(other.pdf)/D[5/Fit]>>>>")
    m.write("counted.pdf")
    good("pages counted by number", run("pages", "counted.pdf", "--keep", "3,2,1", "-o", "counted2.pdf"))
    d = out("counted2.pdf")
    a, b, c = (d[x] for x in d[d.pages[1]]["Annots"])
    check("pages counted by number", a["Dest"][0] == d.pages[2] and d.tree(d.root["Names"]["Dests"])[b"count"][0] == d.pages[0] and c["A"]["D"][0] == 5, (a, b, c))


def test_resources():
    m = Maker()
    m.add("root", "<</Type/Catalog/Pages{tree}>>").add("tree", "<</Type/Pages/Count 2/Kids[{p1}{p2}]/MediaBox[0 0 99 99]/Resources{all}>>")
    m.add("all", "<</ProcSet[/PDF]/XObject<</Outer{outer}/Used{used}/Un#75sed{unused}/Two{two}>>/Font<</F{font}/G{other}>>/ColorSpace<</DefaultRGB{space}/Cs{cs}>>/ExtGState<</Odd#20name{gs}>>>>")
    m.add("p1", "<</Type/Page/Parent{tree}/Contents[{c1}{c1b}]>>").add("p2", "<</Type/Page/Parent{tree}>>")
    # a name cut in two streams is two names; the escaped one is the same as the plain one
    m.add("c1", "<<>>", b"/Outer Do /Odd#20name gs").add("c1b", "<<>>", b"0 g")
    # the form has no resources of its own for /Used, and that one none for /F
    m.add("outer", "<</Type/XObject/Subtype/Form/BBox[0 0 9 9]/Resources<</ExtGState<</Two{gs}>>/XObject<</Two{two}>>>>>>", b"/Two gs /Two Do")
    # its name is that of two things, and what it uses itself is only in the page
    m.add("two", "<</Type/XObject/Subtype/Form/BBox[0 0 9 9]>>", b"/Used Do")
    m.add("used", "<</Type/XObject/Subtype/Form/BBox[0 0 9 9]>>", b"BT /F 1 Tf (x) Tj ET /Outer Do")
    m.add("unused", "<</Type/XObject/Subtype/Form/BBox[0 0 9 9]>>", b"% unused form")
    m.add("font", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>").add("other", "<</Type/Font/Subtype/Type1/BaseFont/Unused-Font>>")
    m.add("space", "[/CalRGB<</WhitePoint[1 1 1]>>]").add("cs", "[/Separation/Unused-Space/DeviceGray<</FunctionType 2/N 1/Domain[0 1]/C0[0]/C1[1]>>]").add("gs", "<</CA 1>>")
    m.write("res.pdf")
    good("resources", run("pages", "res.pdf", "--keep", "1", "-o", "res1.pdf"))
    d = out("res1.pdf")
    res = d[d[d.pages[0]]["Resources"]]
    got = {k: sorted(v) if isinstance(v, dict) else v for k, v in res.items()}
    check("resources: only what is used, also by forms", got == {"ProcSet": ["PDF"], "XObject": ["Outer", "Used"], "Font": ["F"], "ColorSpace": ["DefaultRGB"], "ExtGState": ["Odd name"]}, got)
    check("resources: nothing else", b"nused" not in d.everything())
    good("resources", run("pages", "res.pdf", "--keep", "2", "-o", "res2.pdf"))
    check("resources of an empty page", b"/Subtype" not in out("res2.pdf").everything())


def test_refusals():
    book(2).write("in.pdf")
    before = (WORK / "in.pdf").read_bytes()
    links = may_link(WORK)
    if links:
        os.symlink("in.pdf", WORK / "link.pdf")
        os.symlink("nowhere.pdf", WORK / "dead.pdf")
    os.link(WORK / "in.pdf", WORK / "hard.pdf")
    (WORK / "sub").mkdir()
    for place in ("in.pdf", *(["link.pdf"] if links else []), "hard.pdf", "sub/../in.pdf", WORK / "in.pdf"):
        r = run("rotate", "in.pdf", "--by", "90", "-o", place, "--force")
        check(f"output is the input: {place}", r.returncode == 2 and b"also an input" in r.stderr, r.stderr)
    check("the input stays", (WORK / "in.pdf").read_bytes() == before)
    (WORK / "there.pdf").write_bytes(b"mine")
    r = run("rotate", "in.pdf", "--by", "90", "-o", "there.pdf")
    check("an output that exists", r.returncode == 1 and b"output_exists" in r.stderr and b"--force" in r.stderr and (WORK / "there.pdf").read_bytes() == b"mine", r.stderr)
    good("--force", run("rotate", "in.pdf", "--by", "90", "-o", "there.pdf", "--force"))
    check("--force", (WORK / "there.pdf").read_bytes()[:5] == b"%PDF-")
    if links:
        os.chmod(WORK / "there.pdf", 0o600)
        os.symlink("there.pdf", WORK / "to-there.pdf")
        good("through a link", run("rotate", "in.pdf", "--by", "90", "-o", "to-there.pdf", "--force"))
        check("a link stays a link, and permissions stay", os.path.islink(WORK / "to-there.pdf") and (WINDOWS or (WORK / "there.pdf").stat().st_mode & 0o777 == 0o600))
    (WORK / "garbage.pdf").write_bytes(b"this is no PDF at all")
    cases = [
        *([(["rotate", "in.pdf", "--by", "90", "-o", "dead.pdf"], 1, "leads nowhere")] if links else []),
        (["rotate", "in.pdf", "--by", "90", "-o", "sub"], 2, "is a directory"),
        (["rotate", "in.pdf", "--by", "90", "-o", "no/such/o.pdf"], 1, "no such directory"),
        (["rotate", "in.pdf", "--by", "45", "-o", "o.pdf"], 2, "90, 180 or 270"),
        (["rotate", "in.pdf", "-o", "o.pdf"], 2, "--by"),
        (["rotate", "in.pdf", "--by", "90"], 2, "-o FILE"),
        (["rotate", "in.pdf", "--by", "90", "--keep", "1", "-o", "o.pdf"], 2, "--keep is not for rotate"),
        (["pages", "in.pdf", "-o", "o.pdf"], 2, "--keep or --drop"),
        (["pages", "in.pdf", "1", "-o", "o.pdf"], 2, "--keep 1"),
        (["pages", "in.pdf", "--drop", "1-", "-o", "o.pdf"], 2, "leaves no page"),
        (["pages", "in.pdf", "--keep", "3", "-o", "o.pdf"], 2, "the document has 2 pages"),
        (["merge", "--pages", "1", "in.pdf", "-o", "o.pdf"], 2, "follows the file"),
        (["merge", "in.pdf", "missing.pdf", "-o", "o.pdf"], 3, "missing.pdf"),
        (["merge", "in.pdf", "garbage.pdf", "-o", "o.pdf"], 4, "garbage.pdf"),
        (["merge", "-o", "o.pdf"], 2, "no file given"),
        (["split", "in.pdf", "-o", "there.pdf"], 2, "is a file"),
        (["split", "in.pdf", "--every", "0", "-o", "d"], 2, "--every"),
        (["split", "in.pdf", "--every", "2", "--bookmarks", "-o", "d"], 2, "choose one"),
    ]
    for args, status, words in cases:
        r = run(*args)
        check(" ".join(args), r.returncode == status and words in r.stderr.decode() and not r.stdout, (r.returncode, r.stderr))
    check("nothing was left behind", not [f for f in os.listdir(WORK) if f in ("o.pdf", "nowhere.pdf") or f.startswith(".pdfblood")], os.listdir(WORK))
    good("split", run("split", "in.pdf", "-o", "taken"))
    os.remove(WORK / "taken/in-1.pdf")
    r = run("split", "in.pdf", "-o", "taken")
    check("split writes nothing when one name is taken", r.returncode == 1 and os.listdir(WORK / "taken") == ["in-2.pdf"], r.stderr)
    r = good("standard input and output", run("rotate", "-", "--by", "90", "-o", "-", stdin=before))
    check("standard input and output", len(Pdf(r.stdout).pages) == 2)
    j = json.loads(run("rotate", "in.pdf", "--by", "90", "-o", "j.pdf", "--json").stdout)
    check("--json", j == {"output": "j.pdf", "pages": 2, "bytes": (WORK / "j.pdf").stat().st_size, "notes": []}, j)
    if os.path.exists("/dev/full"):
        r = run("rotate", "in.pdf", "--by", "90", "-o", "/dev/full", "--force")
        check("a full disk", r.returncode == 1 and b"disk is full" in r.stderr, (r.returncode, r.stderr))


def test_damage():
    book(3).write("whole.pdf")
    data = (WORK / "whole.pdf").read_bytes()
    (WORK / "cut.pdf").write_bytes(data[:data.index(b"A page 3") - 30])
    r = run("rotate", "cut.pdf", "--by", "90", "-o", "cut1.pdf")
    check("a cut file", r.returncode in (4, 6) and r.stderr and ((r.returncode == 6) == (WORK / "cut1.pdf").exists()), (r.returncode, r.stderr))
    if r.returncode == 6:
        out("cut1.pdf")
    # one wrong offset, met only while copying: the file is read again by scanning
    at = data.index(b"xref\n")
    rows = data[at:].split(b"\n")
    late = max(range(3, len(rows)), key=lambda i: int(rows[i][:10]) if len(rows[i]) == 19 else -1)
    rows[late] = b"%010d 00000 n " % 12
    (WORK / "offset.pdf").write_bytes(data[:at] + b"\n".join(rows))
    good("a wrong offset", run("rotate", "offset.pdf", "--by", "90", "-o", "offset1.pdf"))
    check("a wrong offset", text_of("offset1.pdf") == ["A page 1", "A page 2", "A page 3"], text_of("offset1.pdf"))
    r = good("a wrong offset, split", run("split", "offset.pdf", "-o", "offsets"))
    check("a wrong offset, split", b"cross-reference data is damaged" in r.stderr and [text_of(f"offsets/offset-{i}.pdf") for i in (1, 2, 3)] == [["A page 1"], ["A page 2"], ["A page 3"]], r.stderr)
    m = book(1, "/Loop{ring}", lambda i: "/Annots[{a}{gone}null{a}]")
    m.add("a", "<</Type/Annot/Subtype/Text/Rect[0 0 9 9]/Twice 1/Twice 2/Nothing null/Real 0.00000012/Text(a\\)\\012\\\\\r\nb)/N#61me/A#20#23b>>")
    m.add("ring", "<</Next{ring}/Deep" + "[" * 50 + "7" + "]" * 50 + ">>")
    m.write("odd.pdf")
    good("odd values", run("rotate", "odd.pdf", "--by", "90", "-o", "odd1.pdf"))
    d = out("odd1.pdf")
    a = d[d[d.pages[0]]["Annots"][0]]
    check("odd values", len(d[d.pages[0]]["Annots"]) == 2 and a["Twice"] == 2 and "Nothing" not in a and a["Real"] == 0.00000012 and a["Text"] == b"a)\n\\\nb" and a["Name"] == "A #b", a)


def test_time():
    """What costs a little for each object must not be done again for each part."""
    m = book(300)
    m.add("root", "<</Type/Catalog/Pagez{tree}>>")
    m.write("lost-root.pdf")
    data = (WORK / "lost-root.pdf").read_bytes()
    (WORK / "lost-root.pdf").write_bytes(data[:data.rindex(b"xref\n0")] + b"1999999 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n")
    names = "".join(f"(n{i:05}.{k})[{{p{i}}}/Fit]" for i in range(1, 1501) for k in range(5))
    big = book(1500, "/Names<</Dests{names}>>/Outlines{marks}")
    big.add("names", f"<</Names[{names}]>>").add("marks", "<</First{m1}/Last{m1500}>>")
    for i in range(1, 1501):
        big.add(f"m{i}", f"<</Title({i})/Parent{{marks}}/Dest(n{i:05}.0)" + (f"/Next{{m{i + 1}}}" if i < 1500 else "") + ">>")
    big.write("names.pdf")
    for name, pages in (("lost-root.pdf", 300), ("names.pdf", 1500)):
        # a new file takes Windows some 2 ms, with somebody looking for viruses in it
        begun = time.monotonic()
        r = run("split", name, "-o", f"time-{name}")
        took = time.monotonic() - begun
        check(f"{name}: time", len(os.listdir(WORK / f"time-{name}")) == pages and took < (9 if WINDOWS else 3), (r.returncode, took, r.stderr[-300:]))


def test_standard_input():
    """Standard input can be read once, and some files have to be gone through twice: each command gives what it gives for
    the same file by its path. What goes to standard output is one file, whole, or nothing."""
    late = book(4, tag="L")
    for i in range(1, 5):
        late.add(f"x{i}", "<</Type/XObject/Subtype/Image/Width 1000/Height 500/BitsPerComponent 8/ColorSpace/DeviceRGB/Filter/DCTDecode>>",
                 hashlib.shake_128(b"late%d" % i).digest(400_000))
    # an object that is met late has a wrong offset: by then much of the output is made
    late.write("late.pdf")
    data = (WORK / "late.pdf").read_bytes()
    row = data.rindex(b"xref\n0") + len(f"xref\n0 {len(late.names) + 1}\n") + 20 * late.names["x4"]
    (WORK / "late.pdf").write_bytes(data[:row] + b"%010d" % 12 + data[row + 10:])
    m = book(2, "/AcroForm<</Fields[{w}]/DA(/Helv 9 Tf)/DR<</Font<</Helv{f1}>>>>>>", lambda i: "/Annots[{w}]" if i == 1 else "")
    m.add("w", "<</Type/Annot/Subtype/Widget/FT/Tx/T(name)/Rect[0 0 99 20]/P{p1}>>")
    m.write("form.pdf")
    data = (WORK / "form.pdf").read_bytes()
    row = data.rindex(b"xref\n0") + len(f"xref\n0 {len(m.names) + 1}\n") + 20 * m.names["x2"]
    (WORK / "form.pdf").write_bytes(data[:row] + b"%010d" % 12 + data[row + 10:])
    shutil.copy(ROOT / "tests/cases/X1-rescan-shrinks.pdf", WORK / "shrinks.pdf")
    book(2, tag="W").write("well.pdf")
    clean = lambda r, name: (r.returncode, r.stderr.replace(name.encode(), b"-"))
    for name in ("shrinks.pdf", "late.pdf", "form.pdf"):
        data = (WORK / name).read_bytes()
        for args in (["merge", "FILE", "well.pdf"], ["merge", "well.pdf", "FILE"], ["merge", "FILE", "late.pdf"], ["pages", "FILE", "--keep", "z-1"],
                     ["pages", "FILE", "--keep", "1,1"], ["rotate", "FILE", "--by", "90"], ["form", "FILE", "--set", "name=x"]):
            # one file named twice is opened once, which nobody can tell of standard input
            if (args[0] == "form" and name != "form.pdf") or (name in args):
                continue
            what = f"{name}: {' '.join(args)}"
            path = run(*[name if a == "FILE" else a for a in args], "-o", "path.pdf", "--force")
            check(f"{what}: by path", path.returncode in (0, 6), (path.returncode, path.stderr))
            want = (WORK / "path.pdf").read_bytes()
            piped = run(*["-" if a == "FILE" else a for a in args], "-o", "piped.pdf", "--force", stdin=data)
            check(f"{what}: standard input", clean(piped, "-") == clean(path, name) and (WORK / "piped.pdf").read_bytes() == want, (piped.returncode, piped.stderr, path.stderr))
            for given, stdin in ((name, None), ("-", data)):
                r = run(*[given if a == "FILE" else a for a in args], "-o", "-", stdin=stdin)
                check(f"{what}: {given} to standard output", r.returncode == path.returncode and r.stdout == want, (r.returncode, len(r.stdout), len(want), r.stderr))
        for args in (["split"], ["split", "--every", "2"], ["images"]):
            for given, stdin, place in ((name, None, "by-path"), ("-", data, "by-pipe")):
                shutil.rmtree(WORK / place, ignore_errors=True)
                r = run(args[0], given, *args[1:], "-o", place, stdin=stdin)
                got = [(WORK / place / f).read_bytes() for f in sorted(os.listdir(WORK / place))] if (WORK / place).is_dir() else None
                if stdin is None:
                    path, want = r, got
            check(f"{name}: {' '.join(args)}: standard input", clean(r, "-") == clean(path, name) and got == want, (r.returncode, r.stderr, path.returncode, path.stderr))
    # the values of a form come from standard input, and the form is read twice
    r = run("form", "form.pdf", "--fill", "-", "-o", "filled.pdf", stdin=b'{"name": "piped"}')
    check("values from standard input", r.returncode in (0, 6) and b"piped" in out("filled.pdf").everything(), (r.returncode, r.stderr))
    r = run("merge", "well.pdf", "missing.pdf", "-o", "-")
    check("nothing goes to standard output when there is no file", r.returncode == 3 and not r.stdout, (r.returncode, r.stdout[:50]))
    r = run("merge", "late.pdf", "missing.pdf", "-o", "-")
    check("nor a part of one", r.returncode == 3 and not r.stdout, (r.returncode, len(r.stdout)))


def test_streams():
    import base64
    import zlib
    plain = b"0 0 9 9 re f " * 200
    m = Maker().add("root", "<</Type/Catalog/Pages{tree}>>").add("tree", "<</Type/Pages/Count 1/Kids[{p}]/MediaBox[0 0 99 99]>>")
    kinds = {
        "plain": ("<<>>", plain), "short": ("<<>>", b"0 g"), "deflated": ("<</Filter/FlateDecode>>", zlib.compress(plain, 1)),
        "ascii": ("<</Filter/ASCII85Decode>>", base64.a85encode(plain) + b"~>"), "hex": ("<</Filter[/ASCIIHexDecode/FlateDecode]/DecodeParms[null<</Predictor 1>>]>>", zlib.compress(plain).hex().encode() + b">"),
        "picture": ("<</Filter[/ASCII85Decode/DCTDecode]>>", base64.a85encode(b"\xff\xd8jpeg") + b"~>"),
        "broken": ("<</Filter/ASCII85Decode>>", b"\x00\xff" + base64.a85encode(plain) + b"~>"), "own": ("<</Filter/Unknown>>", b"???"),
        "outside": ("<</F(data.bin)>>", b"kept as it is" * 10),
    }
    m.add("p", "<</Type/Page/Parent{tree}/Pieces[" + "".join(f"{{{k}}}" for k in kinds) + "]>>")
    for k, (d, data) in kinds.items():
        m.add(k, d, data)
    m.write("streams.pdf")
    good("streams", run("rotate", "streams.pdf", "--by", "90", "-o", "streams1.pdf"))
    d = out("streams1.pdf")
    got = {k: d[r] for k, r in zip(kinds, d[d.pages[0]]["Pieces"])}
    for k in ("plain", "ascii", "hex", "deflated"):
        check(f"stream {k}", got[k].data() == plain and "Filter" in got[k], dict(got[k]))
    check("a stream that is Flate already is not touched", got["deflated"].raw == kinds["deflated"][1])
    check("stream short", got["short"].raw == b"0 g" and "Filter" not in got["short"])
    check("stream picture", got["picture"].raw == b"\xff\xd8jpeg" and got["picture"]["Filter"] == ["DCTDecode"], dict(got["picture"]))
    check("streams that are left alone", all(got[k].raw == kinds[k][1] for k in ("broken", "own", "outside")))


def test_large():
    """The data of large images goes from file to file; what needs all of the file has it read whole."""
    picture = lambda i: hashlib.shake_128(b"%d" % i).digest(1_500_000)
    m = book(4)
    for i in range(1, 5):
        m.add(f"x{i}", "<</Type/XObject/Subtype/Image/Width 1000/Height 500/BitsPerComponent 8/ColorSpace/DeviceRGB/Filter/DCTDecode>>", picture(i))
    m.write("photos.pdf")
    data = (WORK / "photos.pdf").read_bytes()
    row = data.index(b" 00000 n", data.rindex(b"xref\n0"))
    (WORK / "photos-bad.pdf").write_bytes(data[:row - 10] + b"0000000001" + data[row:])
    for name in ("photos.pdf", "photos-bad.pdf"):
        good(name, run("pages", name, "--keep", "4,2,2", "-o", "photos1.pdf", "--force"))
        d = out("photos1.pdf")
        got = [d[d.get(p, "Resources", "XObject", f"Im{i}") and d[d[p]["Resources"]]["XObject"][f"Im{i}"]].raw == picture(i) for p, i in zip(d.pages, (4, 2, 2))]
        check(f"{name}: pictures", got == [True] * 3, got)
    # such a file attached to another without compression: it is compressed now, and nothing of it may be missing
    m = book(1, "/Names<</EmbeddedFiles<</Names[(a){file}]>>>>")
    m.add("file", "<</Type/Filespec/F(a)/EF<</F{data}>>>>").add("data", "<<>>", data)
    m.write("carrier.pdf")
    good("an attached file", run("rotate", "carrier.pdf", "--by", "90", "-o", "carrier1.pdf"))
    d = out("carrier1.pdf")
    file = d[d.tree(d.root["Names"]["EmbeddedFiles"])[b"a"]]
    check("an attached file is whole", d[file["EF"]["F"]].data() == data)


def test_killed():
    """However the program ends, nothing unfinished stays behind."""
    m = book(1)
    m.add("x1", "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>", os.urandom(30_000_000).replace(b"endstream", b""))
    m.write("heavy.pdf")
    for how, ends in (("ended", lambda p: p.terminate()), ("interrupted", interrupt), ("killed", lambda p: end(p.pid))):
        # there a process takes longer to start
        for wait in (0.015, 0.03, 0.06, 0.12) if WINDOWS else (0.004, 0.012):
            p = subprocess.Popen([BIN, "merge", "heavy.pdf", *["heavy.pdf"] * 3, "-o", "killed.pdf", "--force"], cwd=WORK, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0)
            time.sleep(wait)
            try:
                ends(p)
            except (ProcessLookupError, PermissionError):
                pass  # it was done already
            p.wait()
            time.sleep(0.3 if WINDOWS else 0.1)
            left = [f for f in os.listdir(WORK) if f.startswith(".pdfblood")]
            check(f"{how} after {wait} s", not left, left)
            if (WORK / "killed.pdf").exists():
                out("killed.pdf")
                os.remove(WORK / "killed.pdf")
    r = run("merge", "heavy.pdf", "-o", "large.pdf", "--max-memory", "64M")
    check("--max-memory", (r.returncode == 0 or (r.returncode == 4 and b"--max-memory" in r.stderr)) and not [f for f in os.listdir(WORK) if f.startswith(".pdfblood")], (r.returncode, r.stderr))


def test_pictures_killed():
    """The same for the pictures of a file: whichever process ends, and however, no half-made one stays."""
    m = Maker().add("root", "<</Type/Catalog/Pages{tree}>>").add("tree", "<</Type/Pages/Count 1/Kids[{p}]/MediaBox[0 0 99 99]>>")
    m.add("p", "<</Type/Page/Parent{tree}/Contents{c}/Resources<</XObject<<" + "".join(f"/I{i}{{x{i}}}" for i in range(30)) + ">>>>>>")
    m.add("c", "<<>>", b"".join(b"/I%d Do " % i for i in range(30)))
    for i in range(30):
        m.add(f"x{i}", "<</Type/XObject/Subtype/Image/Width 1400/Height 1400/BitsPerComponent 8/ColorSpace/DeviceRGB>>", hashlib.shake_128(b"p%d" % i).digest(1400 * 1400 * 3))
    m.write("pictures.pdf")
    seen = 0
    half = lambda: [f for f in os.listdir(WORK / "pictures") if f.startswith(".pdfblood")] if (WORK / "pictures").is_dir() else []
    for how in ("first", "second", "second by a fault", "interrupt"):
        for _ in range(4):
            shutil.rmtree(WORK / "pictures", ignore_errors=True)
            p = subprocess.Popen([BIN, "images", "pictures.pdf", "-o", "pictures"], cwd=WORK, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0)
            second = second_process(p.pid, 0)
            until = time.monotonic() + 20
            while not half() and p.poll() is None and time.monotonic() < until:
                pass
            try:
                if half() and second:
                    interrupt(p) if how == "interrupt" else end(p.pid if how == "first" else second, by_fault="fault" in how)
                    seen += 1
            except (ProcessLookupError, PermissionError):
                pass
            p.wait(30)
            until = time.monotonic() + 3
            while half() and time.monotonic() < until:
                time.sleep(0.01)
            check(f"pictures, {how} ended", not half(), half())
    check("some were ended while writing", seen >= 8, seen)


def test_other_inputs():
    """What is read besides the PDF is not replaced either."""
    form = book(1, "/AcroForm<</Fields[{f}]/DA(/Helv 0 Tf 0 g)>>")
    form.add("f", "<</FT/Tx/T(name)/Type/Annot/Subtype/Widget/Rect[10 10 90 30]/P{p1}>>")
    form.write("other.pdf")
    (WORK / "values.json").write_text('{"name": "x"}')
    r = run("form", "other.pdf", "--fill", "values.json", "-o", "values.json", "--force")
    check("the values are an input", r.returncode == 2 and b"also an input" in r.stderr and (WORK / "values.json").read_text() == '{"name": "x"}', (r.returncode, r.stderr))
    if sys.platform == "linux":
        before = (WORK / "other.pdf").read_bytes()
        with open(WORK / "other.pdf", "rb") as f:
            r = subprocess.run([BIN, "rotate", "-", "--by", "90", "-o", "other.pdf", "--force"], cwd=WORK, stdin=f, capture_output=True, timeout=30)
        check("and so is standard input", r.returncode == 2 and b"also an input" in r.stderr and (WORK / "other.pdf").read_bytes() == before, (r.returncode, r.stderr))
    good("split over parts that are there", run("split", "other.pdf", "-o", "over"))
    good("split over parts that are there", run("split", "other.pdf", "-o", "over", "--force"))


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    tests = [v for k, v in globals().items() if k.startswith("test_")]
    for t in tests:
        try:
            t()
        except Exception as e:
            import traceback
            failures.append(t.__name__)
            print(f"FAIL {t.__name__}: {type(e).__name__}: {e}\n{''.join(traceback.format_tb(e.__traceback__)[-2:])}")
    # the compiler refuses a directory that holds links
    for f in WORK.iterdir():
        if f.is_symlink():
            f.unlink()
    print(f"edit: {len(failures)} failures in {len(tests)} groups")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
