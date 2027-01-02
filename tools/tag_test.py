"""End-to-end tests of tag on PDFs built here: the structure that comes out, the marks in the content, the questions and the answers. What
comes out is read with the strict reader of the tests for editing."""

import json
import os
import re
import shlex
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).parent))
import edit_test  # noqa: E402
from edit_test import Maker  # noqa: E402
from pdf_reader import Pdf, Ref, Stream  # noqa: E402
from processes import BIN, ROOT  # noqa: E402

WORK = ROOT / "build" / "tag"
failures = []


def check(name, good, why=""):
    if not good:
        failures.append(name)
        print(f"FAIL {name}: {str(why)[:1500]}")


def run(*args, stdin=None, **env):
    return subprocess.run([BIN, *map(str, args)], capture_output=True, cwd=WORK, input=stdin, timeout=60,
                          env={k: v for k, v in os.environ.items() if not k.startswith("PDFBLOOD")} | env)


# ---- Content ----

PIECE = re.compile(rb"%[^\r\n]*|\((?:[^()\\]|\\.)*\)|<<|>>|<[0-9A-Fa-f\s]*>|\[|\]|/[^\s\0()<>\[\]{}/%]*|[^\s\0()<>\[\]{}/%]+")
DRAWS = {b"Tj", b"TJ", b"'", b'"', b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*", b"Do", b"sh", b"EI"}


def operators(data):
    """The operators of a content stream with their operands."""
    out, held = [], []
    for m in PIECE.finditer(data):
        t = m[0]
        if t[:1] == b"%":
            continue
        held.append(t)
        if t[:1] not in b"(<[/])>" and not re.fullmatch(rb"[-+.\d]+", t) and t not in (b"true", b"false"):
            out.append((t, held[:-1]))
            held = []
    assert not held, "operands without an operator"
    return out


def is_mark(op):
    return op[0] in (b"BDC", b"BMC", b"EMC")


def marked(data):
    """What each marked part draws: (tag, number or None, operators in it). Everything that draws has to stand in exactly one."""
    parts, stack, texts = [], [], 0
    for op in operators(data):
        if op[0] in (b"BDC", b"BMC"):
            tag = op[1][0].decode()
            number = None
            if b"/MCID" in op[1]:
                number = int(op[1][op[1].index(b"/MCID") + 1])
            if tag == "/Artifact" or number is not None:
                assert not any(s for s in stack if s[0] is not None), "a mark in a mark"
                parts.append((tag, number, []))
                stack.append((parts[-1], texts))
            else:
                stack.append((None, texts))
        elif op[0] == b"EMC":
            _, inside = stack.pop()
            assert inside == texts, "a mark crosses a text object"
        else:
            texts += (op[0] == b"BT") - (op[0] == b"ET")
            assert texts >= 0, "a text object has no start"
            open_ = [s[0] for s in stack if s[0] is not None]
            if op[0] in DRAWS:
                assert open_ or op[0] == b"Do", f"{op} stands in no mark"
            if open_:
                open_[0][2].append(op)
    assert not stack, "a mark has no end"
    assert texts == 0, "a text object has no end"
    return parts


def words(ops):
    out = ""
    for op, operands in ops:
        if op in (b"Tj", b"TJ", b"'", b'"'):
            out += "".join(re.sub(rb"\\(.)", rb"\1", t[1:-1]).decode("latin1") for t in operands if t[:1] == b"(")
        elif op in (b"Do", b"EI", b"sh"):
            out += "#"
        elif op in DRAWS and not out.endswith("~"):
            out += "~"
    return out


# ---- Structure ----

class Tagged:
    """A file with its structure: checks what every one has to keep to, and gives it as a line of text."""

    def __init__(self, data, untagged=()):
        """`untagged` are the pages, from 1, that `tag` says to have left without tags."""
        self.pdf = d = Pdf(data)
        d.reachable()
        root = d.root
        assert d[root["MarkInfo"]]["Marked"] is True
        self.tree = d[root["StructTreeRoot"]]
        self.parents = d.tree(self.tree["ParentTree"], "Nums")
        assert self.tree["ParentTreeNextKey"] > max(self.parents, default=-1)
        self.parts, self.decoration, self.keys = {}, [], {}
        for i, page in enumerate(d.pages):
            node = d[page]
            if page in d.pages[:i]:
                # listed twice
                continue
            if i + 1 in untagged:
                assert "StructParents" not in node, "a page without tags has a place among them"
                continue
            stream = d[node["Contents"]] if "Contents" in node else None
            # nothing is drawn there, so the content is as it was
            assert hasattr(stream, "data") or "StructParents" not in node or not stream, "content in parts has no numbers"
            content = stream.data() if hasattr(stream, "data") else b""
            self.stream(page, None, node, content, set())
            for note in d.get(page, "Annots") or []:
                if isinstance(d[note], dict) and "StructParent" in d[note]:
                    self.keys[d[note]["StructParent"]] = note
        self.used = set()
        kids = self.tree["K"]
        self.line = self.element(kids, Ref(d.root["StructTreeRoot"]), None)
        assert self.used == set(self.parts), f"no element has {set(self.parts) - self.used}"

    def stream(self, page, form, node, content, seen):
        found = marked(content)
        numbers = [n for _, n, _ in found if n is not None]
        assert sorted(numbers) == list(range(len(numbers))), numbers
        where = form or page
        if numbers:
            key = node["StructParents"]
            assert key not in self.keys
            self.keys[key] = where
            assert len(self.pdf[self.parents[key]]) == len(numbers)
        for tag, n, ops in found:
            if n is None:
                self.decoration.append(words(ops))
            else:
                self.parts[(where, n)] = (page, words(ops))
        self.inside(page, node, seen)

    def inside(self, page, node, seen):
        """The forms that a stream can draw. One without marks is marked from outside, or draws another that has some."""
        inner = self.pdf.get(node, "Resources", "XObject") or {}
        for ref in inner.values():
            one = self.pdf[ref]
            if ref in seen or not hasattr(one, "data") or one.get("Subtype") != "Form":
                continue
            if any(op == b"BDC" or op == b"BMC" for op, _ in operators(one.data())):
                self.stream(page, ref, one, one.data(), seen | {ref})
            else:
                self.inside(page, one, seen | {ref})

    def element(self, ref, parent, page):
        d, e = self.pdf, self.pdf[ref]
        assert e["P"] == parent, (e, parent)
        page = e.get("Pg", page)
        out, text = [], ""
        kids = e.get("K", [])
        kids = d[kids] if isinstance(d[kids], list) else kids
        for k in kids if isinstance(kids, list) else [kids]:
            one = d[k]
            if isinstance(k, Ref) and "S" in one:
                if text:
                    out.append(repr(text))
                    text = ""
                out.append(self.element(k, ref, page))
                continue
            if isinstance(one, dict) and one.get("Type") == "OBJR":
                assert self.parents[d[one["Obj"]]["StructParent"]] == ref
                assert self.keys[d[one["Obj"]]["StructParent"]] == one["Obj"]
                if text:
                    out.append(repr(text))
                    text = ""
                out.append("@")
                continue
            where, n = (one.get("Stm", one.get("Pg", page)), one["MCID"]) if isinstance(one, dict) else (page, one)
            of, said = self.parts[(where, n)]
            assert of == (one.get("Pg", page) if isinstance(one, dict) else page)
            assert (where, n) not in self.used
            self.used.add((where, n))
            key = d[where]["StructParents"]
            assert d[self.parents[key]][n] == ref
            text += ("|" if text else "") + said
        if text:
            out.append(repr(text))
        name = e["S"]
        for a in [d[e["A"]]] if "A" in e else []:
            name += "".join(f":{a[k]}" for k in ("Scope", "ColSpan", "RowSpan", "ListNumbering") if k in a)
        if "Alt" in e:
            name += f"[{e['Alt'].decode('latin1')}]"
        return name + (f"({' '.join(out)})" if out else "")


def looks_right(name, j):
    """`look` says once more, an entry for each place, what `open`, `doubts` and `unused` say; and who asks for a review has a reason."""
    first = [one for one in j["look"] if one["kind"] == "error"]
    asked = [("language" if one["kind"] == "lang" else one["kind"], one.get("number"), one.get("page")) for one in j["open"]]
    kinds = {"title", "language", "picture", "drawing", "field", "note"}
    check(f"{name}: look has each question", [(one["why"], one.get("number"), one["page"]) for one in j["look"] if one["why"] in kinds] == asked and all(one["kind"] == "error" for one in j["look"] if one["why"] in kinds), (j["look"], j["open"]))
    for doubt in j["doubts"]:
        found = {one["kind"] for one in j["look"] if one["why"] == doubt}
        check(f"{name}: look has the doubt {doubt}", found == {"warning" if doubt in j["accepted"] else "error"}, (found, j["look"]))
    others = {one["why"] for one in first} - kinds - set(j["doubts"])
    check(f"{name}: and nothing else that needs a look but what is said", others <= {"unused", "untagged", "wrong", "other"} and ("unused" in others) == bool(j["unused"]), (others, j["look"]))
    check(f"{name}: needs_review has a reason, and order is kept", j["needs_review"] == bool(first) and [one["kind"] for one in j["look"]] == sorted(one["kind"] for one in j["look"]), (j["needs_review"], j["look"]))
    check(f"{name}: what is from the file stands by itself", all(not ("\"" in one["text"]) for one in j["look"]), j["look"])


def tagged(name, *args, status=0, same_lines=True):
    """The file with tags, its structure, and what the program said. The operators that draw have to be the same as before."""
    r = run("tag", name, "-o", "out.pdf", "--force", "--json", *args)
    check(f"{name} {args}: status {status}", r.returncode == status, r)
    j = json.loads(r.stdout)
    looks_right(name, j)
    t = Tagged((WORK / "out.pdf").read_bytes())
    for command in ("text", "chars", "words"):
        a, b = run(command, name), run(command, "out.pdf")
        # characters come in the order of the content, which can be another
        same = sorted(without_blanks(a.stdout)) == sorted(without_blanks(b.stdout)) if command == "chars" else a.stdout == b.stdout or not same_lines and sorted(a.stdout.split()) == sorted(b.stdout.split())
        check(f"{name}: the same {command}", same and a.returncode == b.returncode, (a.stdout[:300], b.stdout[:300]))
    return t, j


# a hyphen that is there for the line only
LINE_HYPHEN = re.compile(rb"/Span<</ActualText<FEFF00AD>>>BDC(\[\(-\)[^\]]*\]TJ| \(-\) ?Tj) EMC")
BLANK = re.compile(rb"(\]TJ| )(?: 3 Tr)?/PbSp\d* -?[\d.]+ Tf\[[-\d. ]*<0[12]>[-\d. ]*\]TJ(?: \d Tr)?/\S+ [-\d.]+ Tf(\[| )")


def heard(t):
    """What a reader gets that takes the characters as they come and looks at no distance: the text in each mark, with the blanks that `tag` put in."""
    out = []
    for page in t.pdf.pages:
        for _, number, ops in marked(LINE_HYPHEN.sub(b"", t.pdf[t.pdf[page]["Contents"]].data())):
            if number is not None:
                blank, text = False, ""
                for op in ops:
                    if op[0] == b"Tf":
                        blank = op[1][0].startswith(b"/PbSp")
                    elif blank and op[0] == b"TJ":
                        assert sum(x[:1] == b"<" for x in op[1]) == 1, op
                        text += " "
                    else:
                        text += words([op])
                out.append(text)
    return out


def inside_of(t):
    return t.pdf[t.pdf[t.pdf.pages[0]]["Contents"]].data()


def operators_kept(before, after):
    """Nothing but blanks and marks is new; an array that was ended for a blank is one again without it."""
    after = BLANK.sub(lambda m: b"" if m[1] == b"]TJ" else b" ", after)
    return [op for op in operators(before) if not is_mark(op)] == [op for op in operators(after) if not is_mark(op)]


def without_blanks(rows):
    return [r for r in rows.split(b"\n") if not r.endswith(b"\t ")]


# ---- Files ----

# each that was made, for some names are used again
MADE = []

def file(name, *contents, page="", root="", more=None, resources="", info=None, box=(0, 0, 612, 792), fonts=""):
    """A PDF with these contents, each a page, set in Helvetica and its bold face."""
    edit_test.WORK = WORK
    m = Maker()
    m.add("root", "<</Type/Catalog/Pages{pages}%s>>" % root)
    m.add("pages", "<</Type/Pages/Kids[%s]/Count %d>>" % ("".join("{p%d}" % i for i in range(len(contents))), len(contents)))
    m.add("f", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
    m.add("b", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold/Encoding/WinAnsiEncoding>>")
    m.add("m", "<</Type/Font/Subtype/Type1/BaseFont/Courier/Encoding/WinAnsiEncoding>>")
    for i, content in enumerate(contents):
        m.add(f"p{i}", "<</Type/Page/Parent{pages}/MediaBox[%d %d %d %d]/Contents{c%d}/Resources<</Font<</F{f}/B{b}/C{m}%s>>%s>>%s>>" % (*box, i, fonts, resources, page.replace("#", str(i))))
        m.add(f"c{i}", "<<>>", content.encode("latin1"))
    for k, v in (more or {}).items():
        m.add(k, *v)
    if info:
        m.add("info", info)
    m.write(name, trailer="/Info{info}" if info else "")
    MADE.append((name, (WORK / name).read_bytes()))
    return m


def line(x, y, text, size=11, font="F"):
    return f"BT /{font} {size} Tf {x} {y} Td ({text}) Tj ET\n"


PROSE = [
    "The house by the river was built in the year of the flood and it is not to be",
    "sold. The owner has said that this is for the people of the town, and with that",
    "the matter is closed for now. What follows is what was said about it on the day.",
]


def prose(y, lines=PROSE, x=72):
    return "".join(line(x, y - 14 * i, t) for i, t in enumerate(lines)), y - 14 * len(lines) - 12


def article():
    """A title, prose, a heading, a list and prose."""
    out = line(72, 720, "The House by the River", 22, "B")
    text, y = prose(680)
    out += text + line(72, y - 6, "What Was Said", 15, "B")
    text, y = prose(y - 32)
    out += text
    for i, t in enumerate(["the first thing that was said about the house", "the second thing that was said about it", "the third and last thing"]):
        out += f"BT /F 11 Tf 90 {y - 16 * i} Td (\x95) Tj 14 0 Td ({t}) Tj ET\n"
    text, y = prose(y - 60)
    return out + text


def plain_text():
    file("article.pdf", article(), info="<</Title(The House)>>")
    t, j = tagged("article.pdf", status=6)
    p = "|".join(PROSE)
    items = " ".join(f"LI(Lbl({chr(149)!r}) LBody({s!r}))" for s in ["the first thing that was said about the house", "the second thing that was said about it", "the third and last thing"])
    want = f"Document(H1('The House by the River') P({p!r}) H2('What Was Said') P({p!r}) L:Disc({items}) P({p!r}))"
    check("headings, paragraphs and a list", t.line.replace("|", "") == want.replace("|", ""), t.line)
    check("the language is told from the words", j["lang"] == "en" and j["lang_from"] == "text" and t.pdf.root["Lang"] == b"en", j)
    check("the title is that of the file", j["title"] == "The House" and j["title_from"] == "file" and j["open"] == [], j)
    check("fonts that are not in the file are named", [f["rule"] for f in j["refused"]] == ["7.21.4.1"] * 2 and j["checker"] == "refused", j["refused"])
    odd = json.dumps({"input_sum": None, "title": "No \ufffe\uffff sign <&"}).encode()
    done = Pdf(run("tag", "article.pdf", "-o", "-", "--answers", "-", stdin=odd).stdout)
    told = done[done.root["Metadata"]].data()
    ElementTree.fromstring(told)
    check("what XML does not allow is not in it", b"No  sign &lt;&amp;" in told, told)
    about = t.pdf[t.pdf.root["Metadata"]].data()
    check("no claim while something is refused", b"pdfuaid" not in about and b">The House<" in about, about)
    check("the title is shown", t.pdf.get(t.pdf.trailer["Root"], "ViewerPreferences", "DisplayDocTitle") is True)
    before = (WORK / "article.pdf").read_bytes()
    first = t.pdf.get(t.pdf.pages[0], "Contents").data()
    check("no operator is changed", operators_kept(article().encode("latin1"), first))
    check("the file that was read is as it was", (WORK / "article.pdf").read_bytes() == before)
    r = run("tag", "article.pdf")
    check("without -o it only lists", r.returncode == 6 and b"2 headings" in r.stdout and b"out.pdf" not in r.stdout, r)
    r = run("tag", "article.pdf", "-o", "out.pdf")
    check("a file that is there is not replaced", r.returncode != 0 and b"--force" in r.stderr, r)


def questions():
    """What is open, how it is answered, and that numbers stay."""
    picture = ("<</Type/XObject/Subtype/Image/Width 2/Height 2/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\0\x80\xc0\xff")
    text, y = prose(700)
    content = text + "q 100 0 0 80 72 500 cm /I Do Q\n" + "q 60 0 0 60 300 500 cm /J Do Q\n" + prose(460)[0]
    file("pictures.pdf", content, resources="/XObject<</I{i}/J{j}>>", more={"i": picture, "j": picture})
    t, j = tagged("pictures.pdf", status=6)
    asks = j["open"]
    check("a title and two pictures are open", [a["kind"] for a in asks] == ["title", "picture", "picture"], asks)
    check("with number, page and box", [(a["number"], a["page"], a["box"]) for a in asks[1:]] == [(1, 1, [72, 212, 172, 292]), (2, 1, [300, 232, 360, 292])], asks)
    check("figures without words", t.line.count("Figure('#')") == 2, t.line)
    t, j = tagged("pictures.pdf", "--alt", "1=A grey square", "--alt", "2=", "--title", "Squares", status=6)
    check("answers from the command line", "Figure[A grey square]('#')" in t.line and t.line.count("Figure") == 1 and "#" in t.decoration and j["open"] == [], (t.line, j))
    check("the title is taken", j["title_from"] == "answer" and t.pdf[t.pdf.trailer["Info"]]["Title"] == b"Squares" if "Info" in t.pdf.trailer else j["title"] == "Squares", j)
    t, j = tagged("pictures.pdf", "--alt", "2=The second", status=6)
    check("numbers stay whatever is answered", [a.get("number") for a in j["open"]] == [None, 1], j["open"])
    listed = json.loads(run("tag", "pictures.pdf", "--json").stdout)
    for a in listed["open"]:
        a["answer"] = {"title": "From a file", "picture": f"picture {a.get('number')}"}[a["kind"]]
    (WORK / "answers.json").write_text(json.dumps(listed))
    t, j = tagged("pictures.pdf", "--answers", "answers.json", status=6)
    check("what --json printed comes back in", "Figure[picture 1]" in t.line and "Figure[picture 2]" in t.line and j["title"] == "From a file" and j["open"] == [], (t.line, j))
    by_hand = {"title": "T", "lang": "en-GB", "alt": {"1": "a", "2": ""}}
    r = run("tag", "pictures.pdf", "-o", "bad.pdf", "--answers", "-", stdin=json.dumps(by_hand).encode())
    check("answers by number have to say for which file they are", r.returncode == 2 and b"input_sum" in r.stderr and not (WORK / "bad.pdf").exists(), r)
    r = run("tag", "pictures.pdf", "-o", "out.pdf", "--force", "--json", "--answers", "-", stdin=json.dumps(by_hand | {"input_sum": listed["input_sum"]}).encode())
    j = json.loads(r.stdout)
    check("answers from standard input", j["title"] == "T" and j["lang"] == "en-GB" and j["open"] == [], j)
    for bad in (b"[]", b"{", b'{"alt": {"x": "y"}}', b'{"lang": "not a language"}'):
        r = run("tag", "pictures.pdf", "-o", "bad.pdf", "--answers", "-", stdin=bad)
        check(f"answers {bad} are refused", r.returncode == 2 and not (WORK / "bad.pdf").exists(), r)


def unnamed_font():
    """A font that a page names and does not have: that name is a word of the file, and what `tag` says of it can go into a log."""
    file("no-font.pdf", prose(700)[0] + line(72, 600, "Set in a font that is not there.", font="KANARI"), info="<</Title(Fonts)>>")
    r = run("tag", "no-font.pdf", "--json")
    j = json.loads(r.stdout)
    check("the name of a font that is missing is not told", b"a font is not in the page resources" in r.stderr and b"KANARI" not in r.stdout + r.stderr and any(x["why"] == "other" and "a font is not" in x["text"] for x in j["look"]), r)


def drafts():
    """A file with a question or a doubt goes to where --draft says, one that only a checker refuses to where it was to go; and answers come beside the file."""
    picture = ("<</Type/XObject/Subtype/Image/Width 2/Height 2/BitsPerComponent 8/ColorSpace/DeviceGray>>", b"\0\x80\xc0\xff")
    file("draft.pdf", prose(700)[0] + "q 100 0 0 80 72 500 cm /I Do Q\n", resources="/XObject<</I{i}>>", more={"i": picture}, info="<</Title(Draft)>>")
    paper, out, aside = (WORK / "draft.pdf").read_bytes(), WORK / "to.pdf", WORK / "aside.pdf"
    whole = run("tag", "draft.pdf", "-o", "-", "--lang", "en").stdout
    out.write_bytes(b"older")
    r = run("tag", "draft.pdf", "-o", "to.pdf", "--draft", "aside.pdf", "--lang", "en", "--json", "--force")
    j = json.loads(r.stdout)
    check("a file with a question is a draft", r.returncode == 6 and j["draft"] is True and j["output"] == "aside.pdf" and j["needs_review"] and j["bytes"] == len(whole) and aside.read_bytes() == whole and out.read_bytes() == b"older", r)
    r = run("tag", "draft.pdf", "-o", "to.pdf", "--draft", "aside.pdf", "--lang", "en")
    check("an older draft stays without --force", r.returncode != 0 and b"output_exists" in r.stderr and aside.read_bytes() == whole, r)
    r = run("tag", "draft.pdf", "-o", "to.pdf", "--draft", "-", "--lang", "en", "--json", "--force")
    check("a draft goes to standard output, and the report beside it", r.returncode == 6 and r.stdout == whole and b'"draft":true' in r.stderr and out.read_bytes() == b"older", r.stderr)
    r = run("tag", "draft.pdf", "-o", "-", "--draft", "aside.pdf", "--lang", "en", "--json", "--force")
    check("and the other way round", r.returncode == 6 and json.loads(r.stdout)["draft"] and aside.read_bytes() == whole, r)
    aside.unlink()
    # the font is not in the file, which nobody can answer
    done = run("tag", "draft.pdf", "-o", "-", "--lang", "en", "--alt", "1=A grey square").stdout
    r = run("tag", "draft.pdf", "-o", "to.pdf", "--draft", "aside.pdf", "--lang", "en", "--alt", "1=A grey square", "--json", "--force")
    j = json.loads(r.stdout)
    check("what only a checker refuses goes to its place, and says so", r.returncode == 6 and not j["needs_review"] and "draft" not in j and j["checker"] == "refused" and j["refused"][0]["pages"] == [1] and out.read_bytes() == done and not aside.exists(), r)
    # beside the file, through one pipe
    given = json.dumps({"input_sum": None, "lang": "en", "alt": {"1": "A grey square"}}).encode()
    both = f"{len(given)},{len(paper)}"
    r = run("--stdin-bytes", both, "tag", "-", "--answers", "-", "-o", "-", stdin=given + paper)
    check("answers and the file through standard input", r.returncode == 6 and r.stdout == done, r.stderr)
    for sizes, sent in ((both, given + paper[:-9]), (both, given + paper + b"x"), (f"{len(given) + len(paper)}", given + paper), (f"1,2,{len(paper)}", given + paper)):
        r = run("--stdin-bytes", sizes, "tag", "-", "--answers", "-", "-o", "bad.pdf", stdin=sent)
        check(f"not when they are not as long as was said: {sizes}", r.returncode not in (0, 6) and not (WORK / "bad.pdf").exists(), r)
    r = run("tag", "-", "--answers", "-", "-o", "bad.pdf", stdin=given + paper)
    check("nor without their lengths", r.returncode == 2 and b"--stdin-bytes" in r.stderr, r)
    r = run("tag", "draft.pdf", "-o", "bad.pdf", "--answers", "-", stdin=json.dumps({"input_sum": None, "alt": {"7": "x"}}).encode())
    check("a number that there is not is a mistake, whoever vouches", r.returncode == 2 and not (WORK / "bad.pdf").exists(), r)
    r = run("tag", "draft.pdf", "--answers", "-", "--json", stdin=json.dumps({"input_sum": None, "lang": "en", "alt": {"1": "x"}, "accept": ["order"]}).encode())
    check("and doubts are accepted so", r.returncode == 6 and not json.loads(r.stdout)["needs_review"], r)
    # tags that are there and are wrong
    r = run("tag", "to.pdf", "-o", "again.pdf", "--draft", "aside.pdf", "--json")
    check("a sound file is copied to its place", json.loads(r.stdout)["wrong"] == [] and (WORK / "again.pdf").exists() and not aside.exists() and json.loads(r.stdout)["look"] == [], r)
    run("tag", "draft.pdf", "-o", "wrong.pdf", "--force")
    r = run("tag", "wrong.pdf", "-o", "again.pdf", "--draft", "aside.pdf", "--json", "--force")
    j = json.loads(r.stdout)
    check("one with wrong tags is a draft", (not j["wrong"]) or r.returncode == 6 and j["draft"] and j["needs_review"] and aside.exists() and {one["why"] for one in j["look"]} == {"wrong"}, r)
    for args in (["-o", "a.pdf", "--draft", "a.pdf"], ["-o", "-", "--draft", "-"], ["--draft", "a.pdf"], ["--dry-run", "-o", "a.pdf"], ["-o", ".", "--draft", "a.pdf"], ["draft.pdf", "-o", ".", "--draft", "a.pdf"], ["-o", "b.pdf", "--draft", "a.pdf", "--draft", "c.pdf"]):
        r = run("tag", "draft.pdf", *args)
        check(f"not possible: {args}", r.returncode == 2 and not (WORK / "a.pdf").exists() and not (WORK / "b.pdf").exists(), r)
    check("--dry-run is the same as no output", run("tag", "draft.pdf", "--dry-run", "--json").stdout == run("tag", "draft.pdf", "--json").stdout)


# What `tag` can ask a person for, by `why`. Those of DOUBTS in src/tag_run.blood, the questions, and what stands by itself.
QUESTIONS = {"title", "language", "picture", "drawing", "field", "note"}
DOUBTS = set(re.findall(r'"(\w+)"', re.search(r"const DOUBTS: \[str; \d+\] = \[(.*?)\]", (ROOT / "src" / "tag_run.blood").read_text())[1]))
REASONS = QUESTIONS | DOUBTS | {"unused", "untagged", "wrong", "other"}


def older_file_stays():
    """Whatever it is that a person has to look at, the file goes to where --draft says and an older one at the output stays. Over every file that the tests
    made, whole and with its end cut off."""
    # some that no other test here gives: a row that is one string, a row apart from its table, and letters from right to left
    row = "".join(line(76, 686 - 20 * i, "".join(f"{t:<20}" for t in r), 10, "C") for i, r in enumerate(ROWS))
    file("strings.pdf", ruled(72, 700, [120, 120, 120], [[""] * 3] * 4) + row + prose(560)[0], info="<</Title(Sales)>>")
    later = lambda y, *r: "".join(line(x, y, t, 10) for x, t in zip((76, 196, 276), r))
    below = later(606, "East", "12", "15") + line(72, 586, "These came in the second week:", 10) + later(560, "Centre", "17", "18")
    file("later.pdf", prose(780)[0] + ruled(72, 700, [120, 80, 80], ROWS) + below + prose(400)[0], info="<</Title(Sales)>>", box=(0, 0, 612, 850))
    file("hebrew.pdf", prose(700)[0] + line(72, 600, "abc cba abc", font="T"), fonts="/T{t}", more={"t": ("<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding<</Differences[97/afii57664/afii57665/afii57666]>>>>",)}, info="<</Title(Letters)>>")
    (WORK / "numbered.json").write_text(json.dumps({"input_sum": None, "title": "Another title", "lang": "fr"}))
    papers = []
    for name, data in dict.fromkeys(MADE + [(f.name, f.read_bytes()) for f in [*sorted(WORK.glob("*.pdf")), *sorted((ROOT / "tests" / "cases").glob("*.pdf"))]]):
        papers += [(f"{name} {part}% {given}", data[:len(data) * part // 100], given) for part in (100, 97, 60) for given in ((), ("--replace", "--answers", "numbered.json"))]
        papers.append((f"{name} answered", data, ("--answers", "numbered.json")))
    def one(at):
        name, data, given = papers[at]
        paper, out, aside, answers = (WORK / f"older-{at}{end}" for end in (".in", ".out", ".aside", ".json"))
        paper.write_bytes(data)

        def goes(given):
            out.write_bytes(b"older")
            aside.unlink(missing_ok=True)
            r = run("tag", paper.name, "-o", out.name, "--draft", aside.name, "--force", "--json", *given)
            if r.returncode not in (0, 6):
                return out.read_bytes() == b"older" and not aside.exists() and not r.stdout, set(), r
            j = json.loads(r.stdout)
            errors = {x["why"] for x in j["look"] if x["kind"] == "error"}
            stays = (j["needs_review"], out.read_bytes() == b"older", aside.exists(), j.get("draft", False))
            # every message of an error is a reason, but for that of a checker, which nobody can answer
            named = {x["text"] for x in j["look"]}
            said = re.findall(r"(?m)^pdfblood: (?:.*: )?error(?:\[\w+\])?: (.*)$", r.stderr.decode())
            return stays == (bool(errors),) * 4 and all(any(x.endswith(n) for n in named) or "PDF/UA" in x for x in said), errors, r

        found = [(given, *goes(given))]
        if "--replace" in given and found[0][3].stdout:
            # and each reason by itself, with all else answered, and with all of it answered
            r = run("tag", paper.name, "--replace", "--json")
            j = json.loads(r.stdout)
            for left in ["nothing", *sorted(found[0][2] - {"unused"})]:
                said = {"input_sum": j["input_sum"], "accept": sorted(DOUBTS - {left}), "alt": {}}
                for a in j["open"]:
                    if left != {"lang": "language"}.get(a["kind"], a["kind"]):
                        said.update({a["kind"]: "en"} if a["kind"] in ("lang", "title") else {})
                        if "number" in a:
                            said["alt"][str(a["number"])] = "words"
                answers.write_text(json.dumps(said))
                found.append((left, *goes(["--replace", "--answers", answers.name])))
        for f in (paper, out, aside, answers):
            f.unlink(missing_ok=True)
        return name, found

    seen, alone = set(), set()
    with ThreadPoolExecutor(4) as pool:
        for name, found in pool.map(one, range(len(papers))):
            for how, good, whys, r in found:
                check(f"an older file stays when a person has to look, and only then: {name}, {how}", good, (sorted(whys), r))
                seen |= whys
                # a page is only without tags when something of it is missing
                alone |= whys if len(whys) == 1 or whys == {"untagged", "other"} else set()
    check("every reason for a look was there", seen == REASONS, (sorted(REASONS - seen), sorted(seen - REASONS)))
    check("and each was the only one", alone == REASONS, sorted(REASONS - alone))


def proposals():
    """What is proposed can be pasted into a shell, and is then what the file says; what cannot be written so is not given in other signs without a word."""
    def titled(name, text):
        file(f"{name}.pdf", line(72, 720, text, 22, "B") + prose(680)[0])
        listed = run("tag", f"{name}.pdf").stdout.decode()
        return next(one for one in listed.split("\n") if "needs a title" in one), json.loads(run("tag", f"{name}.pdf", "--json").stdout)["open"][0]["suggestion"]

    for name, text in (("plain", "Harbour: A Toolkit"), ("signs", "It's 100 % \x93new\x94 \x96 what? $HOME `x`; A & B * !"), ("foreign", "Caf\xe9 \xbfQu\xe9?"), ("one", "Harbour")):
        said, want = titled(name, text)
        if sys.platform == "win32" and name == "signs":
            continue
        words_ = shlex.split(said)
        check(f"the title that is proposed: {name}", words_[-3:-1] == ["perhaps", "--title"] and words_[-1] == want and "?" not in want.replace("what?", "").replace("Qu\xe9?", ""), (said, want))
        j = json.loads(run("tag", f"{name}.pdf", "--title", words_[-1], "--json").stdout)
        check(f"and it is taken: {name}", j["title"] == want, j["title"])
    said, want = titled("slash", "Of C:\\\\ and <b>")
    check("what a shell or a reader could take for something else is in --json", "--title '...', perhaps '" in said and "--json" in said and "<b>" in want and "<" not in said, (said, want))
    field = "<</Type/Annot/Subtype/Widget/FT/Tx/T(a)/Rect[140 595 300 612]/P{p0}>>"
    file("propose.pdf", prose(700)[0] + line(72, 600, "Owner's name"), page="/Annots[{w}]", root="/AcroForm<</Fields[{w}]>>", more={"w": (field,)}, info="<</Title(Form)>>")
    asks = [one for one in json.loads(run("tag", "propose.pdf", "--json").stdout)["open"] if one.get("suggestion")]
    said = [shlex.split(one) for one in run("tag", "propose.pdf").stdout.decode().split("\n") if "--alt" in one and "perhaps" in one]
    check("for a field too", asks and [one[-2:] for one in said] == [["--alt", f"{a['number']}={a['suggestion']}"] for a in asks], (said, asks))


def answers_for_one_file():
    """An answer goes to what it was given for and to nothing else, also when the file has changed."""
    def picture(grey, of=2):
        return ("<</Type/XObject/Subtype/Image/Width %d/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>" % of, bytes([grey] * of))

    def page(*names):
        return prose(700)[0] + "".join(f"q 100 0 0 80 72 {500 - 100 * i} cm /{n} Do Q\n" for i, n in enumerate(names))

    names = "/XObject<</R{r}/G{g}/B{b}>>"
    more = {"r": picture(10), "g": picture(100), "b": picture(200)}
    file("two.pdf", page("R", "G"), resources=names, more=more, info="<</Title(Two)>>")
    j = json.loads(run("tag", "two.pdf", "--json", "--lang", "en").stdout)
    for a, words_ in zip(j["open"], ("A red boat", "A green tree")):
        a["answer"] = words_
    (WORK / "boats.json").write_text(json.dumps(j))
    t, _ = tagged("two.pdf", "--answers", "boats.json", status=6)
    check("the answers fit their file", t.line.index("[A red boat]") < t.line.index("[A green tree]"), t.line)
    # a third one in front of them, and the first one gone
    file("three.pdf", page("B", "R", "G"), resources=names, more=more, info="<</Title(Three)>>")
    t, j = tagged("three.pdf", "--answers", "boats.json", status=6)
    check("no answer goes to another picture", "boat" not in t.line and "tree" not in t.line and len([a for a in j["open"] if a["kind"] == "picture"]) == 3, (t.line, j))
    check("and each is refused with the reason", [(a["number"], "another file" in a["reason"]) for a in j["unused"] if "number" in a] == [(1, True), (2, True)] and [a["kind"] for a in j["unused"] if "kind" in a] == ["title", "lang"], j["unused"])
    check("nor does the title", j["title"] == "Three", j["title"])
    file("later.pdf", page("R", "B"), resources=names, more=more, info="<</Title(Later)>>")
    t, j = tagged("later.pdf", "--answers", "boats.json", status=6)
    check("what is still there keeps its answer", "[A red boat]" in t.line and "tree" not in t.line and [a["number"] for a in j["open"] if "number" in a] == [2], (t.line, j))
    # the same picture data in other colours is another picture
    other = ("<</Type/XObject/Subtype/Image/Width 2/Height 1/BitsPerComponent 8/ColorSpace[/Indexed/DeviceGray 1<%s>]>>", b"\0\1")
    for name, table in (("red", "00FF"), ("blue", "FF00")):
        file(f"{name}.pdf", page("R"), resources="/XObject<</R{r}>>", more={"r": (other[0] % table, other[1])}, info="<</Title(One)>>")
    j = json.loads(run("tag", "red.pdf", "--json").stdout)
    for a in j["open"]:
        a["answer"] = "Red" if a["kind"] == "picture" else "en"
    (WORK / "red.json").write_text(json.dumps(j))
    t, _ = tagged("blue.pdf", "--answers", "red.json", status=6)
    check("the colours belong to a picture", "Red" not in t.line, t.line)
    old = {k: v for k, v in j.items() if k != "input_sum"}
    for name, given in (("old", old), ("list", {"alt": {"1": "x"}})):
        r = run("tag", "red.pdf", "-o", "bad.pdf", "--answers", "-", stdin=json.dumps(given).encode())
        check(f"an {name} file that does not name its PDF is refused", r.returncode == 2 and not (WORK / "bad.pdf").exists(), r)
    for args in (["--alt", "9=Nothing"], ["--alt", "1=One", "--alt", "2=Two"]):
        r = run("tag", "red.pdf", "-o", "bad.pdf", *args)
        check(f"{args}: a number that is not there is a mistake", r.returncode == 2 and b"from 1 to 1" in r.stderr and not (WORK / "bad.pdf").exists(), r)


def spoken(t):
    """What is heard, in the order of the tags: the text of each part with the blanks that `tag` put in."""
    out = []

    def go(ref, page):
        e = t.pdf[ref]
        if isinstance(e, int):
            out.append(parts[page, e])
        elif isinstance(e, list):
            for k in e:
                go(k, page)
        elif "MCID" in e:
            out.append(parts[e.get("Pg", page), e["MCID"]])
        elif "S" in e:
            go(e.get("K", []), e.get("Pg", page))

    parts = {}
    for page in t.pdf.pages:
        content = LINE_HYPHEN.sub(b"", t.pdf[t.pdf[page]["Contents"]].data())
        for _, number, ops in marked(content):
            text, blank = "", False
            for op in ops:
                if op[0] == b"Tf":
                    blank = op[1][0].startswith(b"/PbSp")
                elif blank and op[0] == b"TJ":
                    text += " "
                else:
                    text += words([op])
            parts[page, number] = text
    go(t.tree["K"], None)
    return "".join(out)


def in_order():
    """What is drawn in another order than it is read."""
    told = ["First, open the valve and wait until the lamp is green.", "Second, put the paper in and close the lid of the box.", "Third, press the button for as long as the lamp is on.", "Last, call the number on the back when it is done."]
    left = ["The harbour of the old town was built in the", "year in which the river changed its course.", "Before that, boats lay on the open beach, and", "every storm took some of them out to sea and", "none of these was ever seen again by the town."]
    right = ["The light at its end is older than the wall of", "the harbour, and has been electric since. The", "keeper lived in the round house beside it with", "his family and a goat. Children from the town", "went there to hear him tell of ships and fog."]
    cases = {
        "up": ("".join(line(72, 700 - 13 * i, x) for i, x in reversed(list(enumerate(told)))), told),
        "late": (line(72, 700, "Do not") + line(135, 700, "open the valve when the light is red, as it can burn you badly.") + line(108, 700, "ever", font="B"), ["Do not ever open the valve when the light is red, as it can burn you badly."]),
        "across": ("".join(line(72, 700 - 13 * i, x, 10) + line(330, 700 - 13 * i, y, 10) for i, (x, y) in enumerate(zip(left, right))), left + right),
        "array": ("BT /F 11 Tf 100 700 Td [(red, as it can burn you badly.)30000(Do not open the valve when the light is )]TJ ET\n", ["Do not open the valve when the light is red, as it can burn you badly."]),
    }
    for name, (content, texts) in cases.items():
        file(f"{name}.pdf", content, info="<</Title(In order)>>")
        t, j = tagged(f"{name}.pdf", "--lang", "en", status=6)
        said = " ".join(spoken(t).split())
        if name != "array":
            check(f"{name}: heard in the order of reading", said == " ".join(texts), said)
        before = BLANK.sub(lambda m: b"" if m[1] == b"]TJ" else b" ", inside_of(t))
        check(f"{name}: drawn as before", sorted(words(operators(content.encode()))) == sorted(words(operators(before))), before)
    # a path that is painted only after the text that follows it
    file("begun.pdf", line(72, 700, PROSE[0]) + "300 600 40 40 re\n" + line(72, 660, PROSE[1]) + "S\n" + line(72, 640, PROSE[2]), info="<</Title(Begun)>>")
    t, _ = tagged("begun.pdf", "--lang", "en", status=6)
    check("text between a path and its painting is read", all(x in spoken(t) for x in PROSE), spoken(t))
    # a table of which each row is one array has its cells
    rows = [("Name", "Town", "Age"), ("Anna", "Oslo", "31"), ("Boris", "Rome", "45"), ("Clara", "Kiev", "27")]
    grid = "".join(f"{72} {700 - 20 * i} 300 20 re S\n" for i in range(4)) + "172 640 m 172 720 l S 272 640 m 272 720 l S\n"
    drawn_ = "".join(f"BT /{'B' if i == 0 else 'F'} 10 Tf 76 {706 - 20 * i} Td [({a})-{round((100 - 5.5 * len(a)) * 100)}({b})-{round((100 - 5.5 * len(b)) * 100)}({c})]TJ ET\n" for i, (a, b, c) in enumerate(rows))
    file("rows.pdf", prose(780)[0] + grid + drawn_, info="<</Title(Rows)>>", box=(0, 0, 612, 850))
    t, j = tagged("rows.pdf", "--lang", "en", status=6)
    check("cells that are drawn row by row are cells", t.line.count("TR(") == 4 and "TD('Boris') TD('Rome') TD('45')" in t.line and t.line.count("TH:Column(") == 3, t.line)


def marks_of(t):
    """The text of each mark on the first page that has a number, in the order of the content."""
    out = []
    for _, number, ops in marked(LINE_HYPHEN.sub(b"", inside_of(t))):
        if number is not None:
            out.append(words([op for op in ops if op[0] in (b"Tj", b"TJ")]))
    return out


def state_at(data):
    """For each operator that paints, all that is set when it comes: what a viewer draws depends on nothing else but the order of what overlaps."""
    out, stack, now, text = [], [], {}, []
    for op, operands in operators(BLANK.sub(lambda m: b"" if m[1] == b"]TJ" else b" ", data)):
        if op == b"q":
            stack.append(dict(now))
        elif op == b"Q":
            now = stack.pop()
        elif op == b"BT":
            text = []
        elif op == b"Tm":
            text = [(op, tuple(operands))]
        elif op in (b"Td", b"TD", b"T*"):
            text = [*text, (op, tuple(operands))]
        elif op == b"cm":
            now["cm"] = (*now.get("cm", ()), tuple(operands))
        elif op in (b"g", b"rg", b"G", b"RG", b"w", b"Tf", b"Tc", b"Tw", b"Tz", b"TL", b"Tr"):
            now[{b"rg": "g", b"RG": "G"}.get(op, op.decode())] = (op, tuple(operands))
        elif op in DRAWS:
            place = tuple(text) if op in (b"Tj", b"TJ") else ()
            out.append((op, tuple(operands), place, tuple(sorted(now.items()))))
    return out


def looked_at(data):
    """For each line how wide the one was that was set last, in any `q`: some viewers lay a thin line on whole pixels by that."""
    out, stack, scale, width, seen = [], [], 1.0, 1.0, 1.0
    for op, operands in operators(data):
        if op == b"q":
            stack.append((scale, width))
        elif op == b"Q":
            scale, width = stack.pop()
        elif op in (b"cm", b"w"):
            scale, width = (scale * max(abs(float(operands[0]) + float(operands[2])), abs(float(operands[1]) + float(operands[3]))), width) if op == b"cm" else (scale, float(operands[0]))
            seen = scale * width
        elif op == b"S":
            out.append(round(seen, 6))
    return out


def beside():
    """Blocks side by side are read one after the other where the file draws them so; the values of labels and tables stay in their lines."""
    seller, buyer = ("Fish Ltd", "1 Quay Street", "Lima"), ("Mrs Ann Lee", "9 Hill Road", "Oslo")
    column = lambda x, y, texts, step=14: "".join(line(x, y - step * i, t) for i, t in enumerate(texts))
    after = prose(600)[0]
    days = (("Monday", "Soup, bread and an apple,", "from noon until two in", "the large room."), ("Tuesday", "Fish with rice, from", "noon until two in the", "small room."), ("Wednesday", "Eggs and beans, from", "one until three beside", "the kitchen."),
            ("Thursday", "Cheese and tomatoes,", "from noon until two in", "the garden."), ("Friday", "Fish soup, from noon", "until two in the large", "room."), ("Saturday", "Meat with potatoes,", "from noon until two in", "the hall."))
    cards = "".join(line(72 + 165 * (i % 3), 690 - 90 * (i // 3), d[0], 12, "B") + column(72 + 165 * (i % 3), 672 - 90 * (i // 3), d[1:], 12) for i, d in enumerate(days))
    foot = (("Fish Ltd", "1 Quay Street", "Lima", "Phone 555 0101"), ("Our bank", "Harbour Bank", "Account 12 34 56", "Lima"), ("Court", "Town court of Lima", "Number 77", "Director: Ann Lee"))
    drawn = {"addresses": (column(72, 740, seller) + column(360, 740, buyer) + after, [*seller, *buyer]), "cards": (cards, [t for d in days for t in d]),
             "foot": (after + "".join(column(72 + 170 * i, 100, f, 11) for i, f in enumerate(foot)), [t for f in foot for t in f]),
             "from-below": (after + "".join(line(72 + 170 * i, 100 - 11 * k, f[k]) for i, f in reversed(list(enumerate(foot))) for k in (3, 2, 1, 0)), [t for f in foot for t in f]),
             "numbered": (after + column(72, 100, ("Shop Ltd", "Tax no.: 32147382", "Reg.: NL820471616", "IBAN: NL27 0000 0265"), 10) + column(298, 100, ("Mr. Ben Odum", "Hill Road 409", "1216 JD Oslo"), 10), ["Shop Ltd", "Tax no.: 32147382", "Reg.: NL820471616", "IBAN: NL27 0000 0265", "Mr. Ben Odum", "Hill Road 409", "1216 JD Oslo"]),
             "letter": (line(72, 676, "Dear Mr. Odum,") + column(72, 740, ("Shop Ltd", "9 Quay Street", "Lima", "Phone 555 0101")) + column(360, 740, buyer) + after, ["Shop Ltd", "9 Quay Street", "Lima", "Phone 555 0101", *buyer, "Dear Mr. Odum,"]),
             "signatures": (after + column(72, 200, ("For the seller:", "Ann Lee, Lima", "1 May 2026")) + column(340, 200, ("For the buyer:", "Bob Ray, Oslo", "3 May 2026")), ["For the seller:", "Ann Lee, Lima", "1 May 2026", "For the buyer:", "Bob Ray, Oslo", "3 May 2026"])}
    for name, (content, texts) in drawn.items():
        file(f"{name}.pdf", content, info="<</Title(Beside)>>")
        t, j = tagged(f"{name}.pdf", "--lang", "en", status=6)
        check(f"{name}: one block after the other", " ".join(texts) in " ".join(spoken(t).split()) and "order" in j["doubts"] and any("rows are lost" in x for x in j["look_at"]), (spoken(t), j["doubts"], j["look_at"]))
    # a table of words without lines that is drawn by columns looks the same, so that is told
    pills = (("Aspirin", "Insulin", "Vitamin C"), ("in the morning", "before each meal", "in the evening"), ("one tablet", "ten units", "two tablets"))
    file("words.pdf", "".join(column(72 + 160 * i, 740, c, 20) for i, c in enumerate(pills)) + after, info="<</Title(Pills)>>")
    t, j = tagged("words.pdf", "--lang", "en", status=6)
    check("a table of words that is drawn by columns", "Aspirin in the morning one tablet" in " ".join(spoken(t).split()) or "order" in j["doubts"], (spoken(t), j["doubts"]))
    # drawn line by line it is read so, and labels keep their values whatever the file does
    labels, values = ("Date:", "Number:", "Customer:", "To pay:"), ("1 May 2026", "85873", "9501", "EUR 12.50")
    rows_ = "".join(line(72, 740 - 14 * i, a) + line(200, 740 - 14 * i, b) for i, (a, b) in enumerate(zip(labels, values)))
    for name, content, doubt in (("lines", rows_, False), ("labels", column(72, 740, labels) + column(200, 740, values), True)):
        file(f"{name}.pdf", content + after, info="<</Title(Labels)>>")
        t, j = tagged(f"{name}.pdf", "--lang", "en", status=6)
        check(f"{name}: each label with its value", " ".join(f"{a} {b}" for a, b in zip(labels, values)) in " ".join(spoken(t).split()) and ("order" in j["doubts"] or "Table" in t.line or not doubt), (spoken(t), j["doubts"], t.line))


def moved_with_forms():
    """The text of a page is brought together, and then that of the forms that it draws. In both the last words of a line are drawn first; the file has marks of its own that go."""
    old = lambda text: "/P<</MCID 0>>BDC\n" + text + "EMC\n"
    turned = lambda y, a, b, mark: mark(line(135, y, b)) + mark(line(72, y, a))
    for name, mark in (("plain", str), ("tagged", old)):
        inner = "".join(turned(y, "The boats of", "the harbour lie here.", mark) for y in (640, 600, 560))
        content = turned(500, "The gate of", "the town is shut here.", mark) + "".join(turned(y, "The wall of", "the town is old here.", mark) for y in (740, 700)) + "/X Do\n"
        form = {"x": ("<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<</Font<</F{f}>>>>>>", inner.encode())}
        root = "/MarkInfo<</Marked true>>/StructTreeRoot<</Type/StructTreeRoot>>" if name == "tagged" else ""
        file(f"forms-{name}.pdf", content, resources="/XObject<</X{x}>>", more=form, root=root, info="<</Title(Forms)>>")
        t, j = tagged(f"forms-{name}.pdf", "--lang", "en", "--replace", status=6, same_lines=False)
        heard = t.line.replace("\\040", "").replace("040", "").replace(" ", "")
        check(f"forms of a {name} page: all is brought together", j["borders"]["in_line"] == 0 and heard.count("Theboatsoftheharbourliehere.") == 3 and heard.count("Thewallofthetownisoldhere.") == 2 and heard.count("Thegateofthetownisshuthere.") == 1, (t.line, j["borders"]))


def drawn_signs():
    """What is drawn in a line and not written is listed with its place, and status 0 does not come; rules, frames and marks of lists are none."""
    after = prose(600)[0]
    box = lambda x, y, cross: f"{x} {y} 9 9 re S " + (f"{x} {y} m {x + 9} {y + 9} l S {x} {y + 9} m {x + 9} {y} l S " if cross else "")
    cases = {"boxes": (line(72, 700, "I am allergic to penicillin:") + line(230, 700, "yes") + line(290, 700, "no") + ".8 w " + box(216, 699, True) + box(276, 699, False), 2),
             "minus": (line(72, 700, "Keep it at") + line(133, 700, "18 degrees or colder, day and night.") + ".9 w 127 703.5 m 132 703.5 l S ", 1),
             "struck": (line(72, 700, "The buyer may give the boat back within thirty days.") + ".9 w 72 703.5 m 325 703.5 l S ", 1),
             "arrow": (line(72, 700, "The dose goes from") + line(170, 700, "5 mg") + line(222, 700, "50 mg on the third day.") + ".8 w 199 703 m 215 703 l S 211 706 m 215 703 l 211 700 l S ", 1),
             "point": (line(72, 700, "Give the child 1") + line(151, 700, "5 ml of the syrup, not more.") + "148 700 1.4 1.4 re f ", 1),
             "fraction": (line(72, 700, "Add") + line(98, 705, "1", 8) + line(98, 695, "2", 8) + line(108, 700, "cup of salt to the water.") + ".6 w 97 703 m 104 703 l S ", 1),
             "none": (line(72, 700, "Read this line, which is underlined.") + ".7 w 72 698 m 250 698 l S 60 690 400 30 re S 66 690 m 66 720 l S " + "".join(f"74 {660 - 14 * i} 3 3 re f " + line(90, 659 - 14 * i, t) for i, t in enumerate(("the first thing", "the second thing", "the third thing"))), 0)}
    for name, (content, count) in cases.items():
        file(f"sign-{name}.pdf", content + after, info="<</Title(Signs)>>")
        t, j = tagged(f"sign-{name}.pdf", "--lang", "en", status=6)
        found = [p for x in j["left_out"] if x["kind"] == "sign" for p in x["places"]]
        check(f"signs in {name}", len(found) == count and ("signs" in j["doubts"]) == bool(count) and all(p["page"] == 1 and len(p["box"]) == 4 for p in found), (j["left_out"], j["doubts"]))
    file("high.pdf", line(72, 700, "Take 10") + "BT /F 7 Tf 113.5 704 Td (2) Tj ET " + line(120, 700, "units a day.") + after, info="<</Title(High)>>")
    t, j = tagged("high.pdf", "--lang", "en", status=6)
    check("a figure that stands high is told", "raised" in j["doubts"] and any("10 and 2" in x for x in j["look_at"]), j)
    file("cut.pdf", after + "q 72 676 45 14 re W n " + line(72, 680, "EUR 12345678") + " Q " + line(72, 300, "This is whole."), info="<</Title(Cut)>>")
    t, j = tagged("cut.pdf", "--lang", "en", status=6)
    check("text of which a part is seen is told", "cut" in j["doubts"] and any("EUR 12345678" in x for x in j["look_at"]), j)
    # rows in the columns of a table that its grid does not reach
    x, texts = (72, 230, 320, 410, 500), ("Description", "Quantity", "Discount", "Price", "Amount")
    head = ".85 .93 .98 rg 66 690 480 18 re f 0 g " + "".join(line(a, 695, b, 9, "B") for a, b in zip(x, texts))
    items = [("Red boat", "1", "0%", "$10", "$10"), *((f"Blue boat {n}", "2", "5%", "$20", "$38") for n in range(2, 7))]
    file("below.pdf", head + "".join(line(a, 677 - 16 * i, b, 9) for i, r in enumerate(items) for a, b in zip(x, r)) + after.replace("600", "500"), info="<</Title(Below)>>")
    t, j = tagged("below.pdf", "--lang", "en", status=6)
    check("rows below a table are in it, or that is told", t.line.count("TR(") == 7 or "table" in j["doubts"], (t.line, j["doubts"]))
    # a description on two lines stays in its row, and rows behind something else are told
    row = lambda i, y: "".join(line(a, y, b, 9) for a, b in zip(x, items[i]))
    for name, content, told in (("wrapped", row(0, 677) + row(1, 661) + line(72, 651, "with a long oar", 9) + row(2, 635) + row(3, 619), False),
                                ("broken-off", row(0, 677) + row(1, 661) + line(72, 640, "Goods of the second delivery, which came in the week after, are these:", 9) + row(2, 619) + row(3, 603), True)):
        file(f"{name}.pdf", head + content + after.replace("600", "500"), info="<</Title(Below)>>")
        t, j = tagged(f"{name}.pdf", "--lang", "en", status=6)
        heard = " ".join(spoken(t).split())
        check(f"{name}: rows below a table", "Blue boat 2 with a long oar 2 5%" in heard if not told else "table" in j["doubts"] or t.line.count("TR(") >= 5, (heard[:400], t.line[:300], j["doubts"]))


def together():
    """Pieces of one element are one mark, as a reader can drop the blank between two; and nothing is moved that could change the picture."""
    said, x, under, boxed = "The old harbour wall fell in 10 days, after two very cold winters.", 72, "", ""
    for w in said.split():
        wide = 6 * len(w)
        under += line(x, 700, w) + f"{x} 698 {wide} .7 re f\n"
        boxed += f"q 1 0 0 1 {x} 700 cm 0 0 1 rg 0 0 {wide} 12 re f 1 g BT /B 10 Tf 1.5 Tc 0 2 Td ({w}) Tj ET Q\n"
        x += wide + 9
    late = "0 .5 0 rg " + line(72, 700, "Do not") + ".5 g 300 300 20 20 re f 0 g " + line(140, 700, "open the valve when the light is red, as it can burn you badly.") + "1 0 0 rg .5 w " + line(110, 700, "ever") + line(72, 600, "This is what comes after it, in the colour that was set last.")
    for name, content, texts in (("under", under, [said]), ("boxed", boxed, [said]), ("late2", late, ["Do not ever open the valve when the light is red, as it can burn you badly.", "This is what comes after it, in the colour that was set last."])):
        file(f"{name}.pdf", content, info="<</Title(Together)>>")
        t, j = tagged(f"{name}.pdf", "--lang", "en", status=6)
        check(f"{name}: one mark for each paragraph", len(marks_of(t)) == len(texts) and j["borders"]["in_line"] == 0, (marks_of(t), j["borders"], inside_of(t)))
        check(f"{name}: heard in order", " ".join(spoken(t).split()) == " ".join(texts), spoken(t))
        check(f"{name}: each piece has the state that it had", sorted(state_at(content.encode())) == sorted(state_at(inside_of(t))), (state_at(content.encode()), state_at(inside_of(t))))
    # the place moves on inside a mark that stays, for all that comes after it in the text object
    inner = "BT /F 12 Tf 1 0 0 1 72 700 Tm (The) Tj 27 0 Td (o) Tj /Span<</ActualText(ffi)>>BDC 7 0 Td (ffi) Tj EMC 21 0 Td (ce) Tj 80 0 Td (opens at ten.) Tj ET " + line(162, 700, "of the town")
    file("inner.pdf", inner, info="<</Title(Inner)>>")
    t, j = tagged("inner.pdf", "--lang", "en", status=6)
    check("inner: each piece is where it was", sorted(state_at(inner.encode())) == sorted(state_at(inside_of(t))), (state_at(inner.encode()), state_at(inside_of(t))))
    # thin lines, one after a width that is gone again
    thin = ".5 w 72 690 m 300 690 l S q 9 0 0 9 300 690 cm Q " + line(140, 700, "of the town closes at noon.") + "72 720 m 300 720 l S " + line(72, 700, "The office") + "72 680 m 300 680 l S .7 w " + line(72, 600, "It opens again at two.") + "72 590 m 300 590 l S\n"
    file("thin.pdf", thin, info="<</Title(Thin)>>")
    t, j = tagged("thin.pdf", "--lang", "en", status=6)
    check("thin lines are looked at as before", sorted(looked_at(thin.encode())) == sorted(looked_at(inside_of(t))) == [0.5, 0.7, 4.5, 4.5], (looked_at(inside_of(t)), inside_of(t)))
    # a ground that is painted and cuts what comes after it, one that does so later, and a section for old viewers
    cut = "1 g 60 590 480 140 re W f 0 g " + line(140, 700, "of the town closes at noon.") + "BX EX 0 1 1 rg 60 640 200 20 re W f 0 g " + line(72, 700, "The office") + line(72, 645, "It opens again.")
    file("cut.pdf", cut, info="<</Title(Cut)>>")
    t, j = tagged("cut.pdf", "--lang", "en", status=6)
    data = re.sub(rb"\s+", b" ", inside_of(t))
    check("what is cut is cut in its place", " ".join(spoken(t).split()) == "The office of the town closes at noon. It opens again." and j["borders"]["in_line"] == 0 and data.index(b"60 640 200 20 re W n") < data.index(b"(The office)") < data.index(b"(of the town"), data)
    # a glass over the line, and then a word on it: nothing can pass it
    glass = line(72, 700, "Do not") + line(140, 700, "open the valve when the light is red.") + "/G gs 0 .4 1 rg 60 690 480 24 re f 0 g " + line(110, 700, "ever")
    file("glass.pdf", glass, resources="/ExtGState<</G<</ca .5>>>>", info="<</Title(Glass)>>")
    t, j = tagged("glass.pdf", "--lang", "en", status=6)
    check("what cannot be brought together is told", j["borders"] == {"in_line": 2, "line_end": 0, "pages": [1]} and "borders" in j["doubts"] and any("as one" in x and "2 places in a line" in x for x in j["look_at"]) and " ".join(spoken(t).split()) == "Do not ever open the valve when the light is red.", (j, spoken(t)))
    order = [op[1][0] if op[1] and op[0] != b"f" else op[0] for op in state_at(inside_of(t))]
    check("and nothing passes the glass", order.index(b"(Do not)") < order.index(b"f") < order.index(b"(ever)") and order.index(b"(open the valve when the light is red.)") < order.index(b"f"), order)
    # a white sign that nobody sees, and a coloured one over it
    signs = line(140, 700, "of the town closes at noon.") + "1 g " + line(72, 700, "MMMMMM", 12, "B") + "0 0 1 rg " + line(72, 700, "The office") + "0 g " + line(72, 600, "It opens again at two.")
    file("signs.pdf", signs, info="<</Title(Signs)>>")
    t, j = tagged("signs.pdf", "--lang", "en", status=6)
    order = [op[1][0] for op in state_at(inside_of(t)) if op[1]]
    check("white letters stay under what lies on them", order.index(b"(MMMMMM)") < order.index(b"(The office)"), order)
    # drawn twice to look bold, the second time further to the left
    bold = "".join(line(72.3, y, w) + line(72, y, w) for y, w in ((700, "Read this once."), (660, "And this, which is a line of its own.")))
    file("bold2.pdf", bold, info="<</Title(Bold)>>")
    t, j = tagged("bold2.pdf", "--lang", "en", status=6)
    check("and that is told", j["left_out"] == [{"kind": "twice", "pages": [1]}], j["left_out"])
    check("what is drawn twice is read once", " ".join(spoken(t).split()) == "Read this once. And this, which is a line of its own.", spoken(t))
    check("and drawn in the order that it was", [op for op in state_at(bold.encode())] == [op for op in state_at(inside_of(t))], state_at(inside_of(t)))
    # white over it, then the word again: what lies over the other has to stay there
    over = line(72, 700, "Pay the sum of") + line(150, 700, "ten") + "1 g 148 697 22 12 re f 0 g " + line(172, 700, "euros before the end of the month, or call us.") + "1 0 0 rg " + line(150, 700, "six")
    file("over2.pdf", over, info="<</Title(Over)>>")
    t, j = tagged("over2.pdf", "--lang", "en", status=6, same_lines=False)
    order = [op[1][0] if op[1] else op[0] for op in state_at(inside_of(t))]
    check("what lies over something else stays there", order.index(b"(ten)") < order.index(b"f") < order.index(b"(six)"), order)


def words_of_the_maker():
    """What a file says in the place of its text goes on when its tags are made anew."""
    text = ("/P<</MCID 0>>BDC " + line(72, 700, "xqz vvt") + "EMC /P<</MCID 1>>BDC " + line(72, 660, "The") + "/Span<</E(World Health Organization)>>BDC " + line(95, 660, "WHO") + "EMC " + line(130, 660, "says that") + "/Span<</Lang(fr-FR)>>BDC " + line(190, 660, "le bateau ivre")
            + "EMC EMC /Span<</MCID 2>>BDC " + line(72, 620, "Das Boot") + "EMC /Span<</MCID 3>>BDC " + line(72, 600, "ist rot") + "EMC\n")
    tree = {"s": ("<</Type/StructTreeRoot/K{d}/ParentTree{n}/ParentTreeNextKey 1>>",), "n": ("<</Nums[0[{a}{b}{c}{c}]]>>",), "d": ("<</Type/StructElem/S/Document/P{s}/K[{a}{b}{c}{e}]>>",), "a": ("<</Type/StructElem/S/P/P{d}/Pg{p0}/K 0/ActualText(The real words)>>",),
            "b": ("<</Type/StructElem/S/P/P{d}/Pg{p0}/K 1>>",), "c": ("<</Type/StructElem/S/P/P{d}/Pg{p0}/K[2 3]/Lang(de-DE)/ActualText(The boat)>>",), "e": ("<</Type/StructElem/S/P/P{d}/Pg{p0}/ActualText(Nowhere)>>",)}
    file("said.pdf", text, page="/StructParents 0", root="/Lang(en)/MarkInfo<</Marked true>>/StructTreeRoot{s}", more=tree, info="<</Title(Said)>>")
    t, j = tagged("said.pdf", "--replace", status=6)
    data = inside_of(t)
    check("what was said in the place of text", data.count(b"/ActualText(The real words)") == 1 and data.count(b"/ActualText(The boat)") == 1 and data.count(b"/ActualText()") == 1, data)
    check("long forms and languages", b"/E(World Health Organization)" in data and b"/Lang(fr-FR)" in data and data.count(b"/Lang(de-DE)") == 2, data)
    check("one that has no place is told", j["texts_lost"] == 1, j)


def all_is_read():
    """Lines at the edge of a page that look like heads and numbers of pages, and are not."""
    def pages(*heads, size=20, font="B", foot=""):
        out = []
        for n, head in enumerate(heads):
            body = "".join(line(72, 650 - 14 * i, f"Line {'abcdef'[i]} of part {'abcdef'[n]}: the boats went out in the morning and came home late.") for i in range(5))
            out.append((line(72, 720, head, size, font) if head else "") + body + (line(72, 40, foot % (n + 1)) if foot else ""))
        return out

    file("letter.pdf", line(72, 730, "12 May 2026") + prose(690)[0] + line(480, 60, "EUR 1,250.00"), info="<</Title(A letter)>>")
    cases = {"letter.pdf": ["12 May 2026", "EUR 1,250.00"]}
    for name, heads, more in (("chapters", ["Chapter 1", "Chapter 2", "Chapter 3"], {}), ("years", ["Year 2024", "Year 2025", "Year 2026"], {}),
                              ("dose", [f"Patient {n}: dose {5 * n} mg" for n in (1, 2, 3)], {"size": 11, "font": "F"}), ("due", ["", "", ""], {"foot": "Total due: %d20 euros"}),
                              ("tablets", ["1 tablets a day, 5 mg each", "2 tablets a day, 50 mg each", "3 tablets a day, 500 mg each"], {"size": 11, "font": "F"}), ("ibid", ["1 Ibid., p. 23.", "2 Ibid., p. 7.", "3 Ibid., p. 12."], {"size": 9, "font": "F"}),
                              ("pay", ["", "", ""], {"foot": "Pay %d EUR"}), ("pills", ["Pills: 1", "Pills: 2", "Pills: 3"], {"size": 11, "font": "F"}), ("twice", ["The boats of the town", "The boats of the town", "Something else"], {})):
        file(f"{name}.pdf", *pages(*heads, **more), info="<</Title(Boats)>>")
        cases[f"{name}.pdf"] = [h for h in heads if h] or [more["foot"] % n for n in (1, 2, 3)]
    file("note1.pdf", prose(700)[0] + line(72, 40, "1 Do not take this medicine with alcohol.", 9), info="<</Title(A note)>>")
    cases["note1.pdf"] = ["1 Do not take this medicine with alcohol."]
    for name, texts in cases.items():
        t, j = tagged(name, "--lang", "en", status=6)
        check(f"{name}: all is read", all(t.line.count(x) == texts.count(x) for x in texts) and not j["left_out"], (t.line, j["left_out"]))
    # drawings and pictures at the same place, of which each is another
    for name, draw in (("charts", "q {} 0 0 rg 100 398 240 2 re f 100 400 40 50 re f 160 400 40 90 re f 220 400 40 70 re f 280 400 40 30 re f Q\n"), ("inline", "q 200 0 0 150 72 400 cm BI /W 1 /H 1 /BPC 8 /CS /G /F /AHx ID {}0> EI Q\n")):
        file(f"{name}.pdf", *[prose(700)[0].replace("house", f"house {n}") + draw.format(n) for n in (1, 2, 1)], info="<</Title(Pictures)>>")
        t, j = tagged(f"{name}.pdf", "--lang", "en", status=6)
        check(f"{name}: each that is another is asked for", [a["page"] for a in j["open"]] == [1, 2] and j["left_out"] == [{"kind": "picture_again", "pages": [3]}], (j["open"], j["left_out"]))
    file("spread.pdf", prose(700)[0] + "BT /F 12 Tf 40 Tc 72 300 Td (12) Tj ET BT 0 Tc /F 12 Tf 72 280 Td (is what they paid.) Tj ET\n", info="<</Title(Spread)>>")
    t, j = tagged("spread.pdf", "--lang", "en", status=6)
    check("two words in one string are told", "words" in j["doubts"] and any("two words in one string" in x and "'1'" in x for x in j["look_at"]), j)
    file("quotes.pdf", "BT /F 12 Tf 72 600 Td 14 TL (The boats went out) ' 1 .5 (before the sun was up,) \" T* (and came home late.) Tj ET\n", info="<</Title(Quotes)>>")
    t, j = tagged("quotes.pdf", "--lang", "en", status=6)
    check("the operators of the quotes end words too", " ".join(spoken(t).split()) == "The boats went out before the sun was up, and came home late.", spoken(t))
    file("ghost.pdf", prose(700)[0] + "3 Tr " + line(72, 300, "Nobody can see this line.") + "0 Tr\n", info="<</Title(Unseen)>>")
    t, j = tagged("ghost.pdf", "--lang", "en", status=6)
    check("text that nobody can see is told", j["left_out"] == [{"kind": "unseen", "texts": ["Nobody can see this line."], "pages": [1]}] and "Nobody" not in spoken(t), j["left_out"])
    file("apart.pdf", prose(700)[0] + "BT /F 12 Tf 72 300 Td [(Let us have elec) (tr) 0 ( ) 278 (icity) -300 (for all.)] TJ ET\n", info="<</Title(Apart)>>")
    t, j = tagged("apart.pdf", "--lang", "en", status=6)
    check("a word with a blank in it is told", "electricity" in run("text", "apart.pdf").stdout.decode() and "words" in j["doubts"] and any("electricity" in x for x in j["look_at"]), (j, run("text", "apart.pdf").stdout))
    file("shape.pdf", prose(700)[0] + "0 0 1 rg 100 400 80 50 re f\n", info="<</Title(A shape)>>")
    j = json.loads(run("tag", "shape.pdf", "--json").stdout)
    check("shapes that are taken for decoration are told", j["left_out"] == [{"kind": "shape", "pages": [1]}] and not [a for a in j["open"] if a["kind"] == "drawing"], j)
    check("and keep the status from being 0", run("tag", "shape.pdf", "--lang", "en").returncode == 6)
    heads_ = [line(72, 770, f"Report of the town {n}", 9) + prose(650)[0].replace("house", f"house {n}") + line(300, 30, f"Page {n} of 5", 9) for n in range(1, 6)]
    file("counted.pdf", *heads_, info="<</Title(Report)>>")
    t, j = tagged("counted.pdf", "--lang", "en", status=6)
    check("what is taken for the number of a page is shown", [x["texts"] for x in j["left_out"]] == [[x for n in range(1, 6) for x in ([f"Report of the town {n}"] if n > 1 else []) + [f"Page {n} of 5"]]] and any("read on an earlier page only" in x for x in j["look_at"]), (j["left_out"], j["look_at"]))


def ruled(x, y, widths, rows, height=20, bold=1, one_go=False):
    """A table with rules, its first `bold` rows in the bold face; with `one_go` each row is one array of strings."""
    out, right, low = "0.5 w\n", x + sum(widths), y - height * len(rows)
    for r in range(len(rows) + 1):
        out += f"{x} {y - r * height} m {right} {y - r * height} l S\n"
    at = x
    for w in [*widths, 0]:
        out += f"{at} {y} m {at} {low} l S\n"
        at += w
    for r, row in enumerate(rows):
        font, base = "B" if r < bold else "F", y - (r + 1) * height + 6
        if one_go:
            # every letter of Courier is 600 wide, so the gaps are known
            parts, at = [], 0
            for w, t in zip(widths, row):
                parts.append(f"({t})")
                parts.append(str(-round((w - len(t) * 6) * 100)))
            out += f"BT /C 10 Tf {x + 4} {base} Td [{''.join(parts[:-1])}] TJ ET\n"
            continue
        at = x
        for w, t in zip(widths, row):
            if t:
                out += line(at + 4, base, t, 10, font)
            at += w
    return out


ROWS = [["Region", "Sales", "Costs"], ["North", "120", "80"], ["South", "95", "60"], ["West", "210", "150"]]


def tables():
    text, y = prose(720)
    file("table.pdf", text + ruled(72, y, [120, 80, 80], ROWS) + prose(y - 120)[0], info="<</Title(Sales)>>")
    t, j = tagged("table.pdf", status=6)
    rows = " ".join("TR(" + " ".join(f"{'TH:Column' if r == 0 else 'TD'}({x!r})" for c, x in enumerate(row)) + ")" for r, row in enumerate(ROWS))
    # the parent of each mark is that of its number, also where a page is not drawn in the order of reading: every file here is checked for that
    file("upside.pdf", line(72, 600, "The second paragraph is drawn first of all.") + line(72, 700, "And this one stands at the top of the page."), info="<</Title(Order)>>")
    u, j = tagged("upside.pdf", status=6)
    check("the order of reading", u.line.index("And this one") < u.line.index("The second"), u.line)
    check("a table with its head cells", f"Table({rows})" in t.line, t.line)
    # the first column is one of heads where nothing stands over it
    cross = [[""] + ROWS[0][1:], *ROWS[1:]]
    file("cross.pdf", prose(720)[0] + ruled(72, y, [120, 80, 80], cross), info="<</Title(Sales)>>")
    u, j = tagged("cross.pdf", status=6)
    check("a table with heads at its side", "TH:Row('North') TD('120')" in u.line and "TH:Column('Sales')" in u.line, u.line)
    check("its rules are decoration", t.decoration and all(d == "~" for d in t.decoration), t.decoration)
    # a title over two columns, and a gap
    wide = [["", "First half", "", "Second half", ""], ["Region", "Sales", "Costs", "Sales", "Costs"], ["North", "1", "2", "3", "4"], ["South", "5", "6", "7", "8"]]
    text = ruled(72, 700, [100, 60, 60, 60, 60], wide, bold=2).replace("232 700 m 232 620 l S", "232 680 m 232 620 l S").replace("352 700 m 352 620 l S", "352 680 m 352 620 l S")
    file("wide.pdf", text, info="<</Title(Sales)>>")
    t, j = tagged("wide.pdf", status=6)
    check("cells over two columns", "TH:Column:2('First half')" in t.line and "TH:Column:2('Second half')" in t.line and "TH:Column('Region')" in t.line, t.line)
    # a row that is drawn by one array of strings is parted into cells between its strings
    text = ruled(72, 700, [120, 80, 80], ROWS, one_go=True) + prose(560)[0]
    file("onego.pdf", text, info="<</Title(Sales)>>")
    t, j = tagged("onego.pdf", status=6)
    check("each row has its cells", t.line.count("TR(") == 4 and all(f"TD('{c}')" in t.line for r in ROWS[1:] for c in r) and not any("row by row" in x for x in j["look_at"]), (t.line, j["look_at"]))
    check("the strings are the same", words(operators(text.encode())) == words(operators(BLANK.sub(lambda m: b"" if m[1] == b"]TJ" else b" ", inside_of(t)))))
    for args in (["read", "onego.pdf"], ["read", "onego.pdf", "--find", "North"], ["words", "onego.pdf"], ["tables", "onego.pdf"]):
        a, b = run(*args), run(*["out.pdf" if x == "onego.pdf" else x for x in args])
        check(f"{args[0]} gives the same", a.stdout.replace(b"onego.pdf", b"") == b.stdout.replace(b"out.pdf", b""), (a.stdout, b.stdout))


def links():
    text, y = prose(700)
    y = 600
    content = text + f"BT /F 11 Tf 72 {y} Td (See the ) Tj (page of the town) Tj ( for more of the same, which is long.) Tj ET\n"
    notes = "/Annots[{l}<</Type/Annot/Subtype/Link/Rect[72 690 200 712]/A<</S/URI/URI(https://example.org/a)>>>>]"
    file("links.pdf", content, page=notes, info="<</Title(Links)>>", more={"l": ("<</Type/Annot/Subtype/Link/Rect[113 597 199 612]/A<</S/URI/URI(https://example.org/town)>>/StructParent 77>>",)})
    t, j = tagged("links.pdf", status=6)
    check("a link in its sentence", "'See the ' Link('page of the town' @) ' for more of the same, which is long.'" in t.line, t.line)
    page = t.pdf[t.pdf.pages[0]]
    check("links say where they lead", [t.pdf[a]["Contents"] for a in page["Annots"]] == [b"https://example.org/town", b"https://example.org/a"], page)
    check("the keyboard follows the tags", page["Tabs"] == "S")
    check("both are counted", j["tags"]["links"] == 2, j["tags"])


def tex(x, y, *lines, size=10, set_as="1 0 0 1", gap=333, before=""):
    """Lines as TeX writes them: each an array in which only distance parts the words."""
    rows = "".join(f"{'' if i == 0 else f'0 -{size + 2} Td '}[{f'{-gap}'.join(f'({w})' for w in t.split())}]TJ\n" for i, t in enumerate(lines))
    return f"BT /F {size} Tf {before} {set_as} {x} {y} Tm\n{rows}ET\n"


TEX = ("Dynamic languages such as this one are more dif-", "ficult to com-", "pile than others. A well-known way is to look", "at what runs, as in the well-", "known work of that year.")
TEX_SAID = ("Dynamic languages such as this one are more difficult to compile than others. A well-known way is to look at what runs, as in the "
            "well-known work of that year.")


def blanks():
    # words that only distance parts, a word broken where a line ends, and a hyphen that belongs to its word
    for name, how in {"tex": {}, "tight": {"gap": 210}, "spaced": {"before": "1.5 Tc 2 Tw"}, "scaled": {"before": "80 Tz"}, "small": {"size": 1, "set_as": "10 0 0 10"},
                      "outlined": {"before": "1 Tr"}, "turned": {"set_as": "0 1 -1 0", "x": 300, "y": 90}, "mirrored": {"size": -10, "set_as": "-1 0 0 -1"}}.items():
        place = {"x": how.pop("x", 72), "y": how.pop("y", 700)}
        content = tex(*place.values(), *TEX, **how).replace("0 --8", "0 8").replace("0 -3 Td", "0 -1.2 Td")
        file(f"{name}.pdf", content, info="<</Title(A way)>>")
        t, _ = tagged(f"{name}.pdf", "--lang", "en", status=6)
        said = "".join(heard(t))
        check(f"{name}: words are heard as words", said.split() == TEX_SAID.split(), said)
        if name == "outlined":
            check("a blank among outlines is set to draw nothing", inside_of(t).count(b" 3 Tr/PbSp") == inside_of(t).count(b"/PbSp") > 20 and b"TJ 1 Tr/F" in inside_of(t), said)
        check(f"{name}: no blank is there twice", "  " not in said, said)
        # the hyphen of a broken word is an array of its own, so the letters are compared as one text
        inside = inside_of(t)
        after = BLANK.sub(lambda m: b"" if m[1] == b"]TJ" else b" ", inside)
        check(f"{name}: only blanks are new", words(operators(content.encode())) == words(operators(after)), after)
        check(f"{name}: the hyphens of broken words are there for the line only", len(LINE_HYPHEN.findall(inside)) == 2, inside)
    # an array that ends in a gap and a sign that is not seen: the blank stands at its word, not at the end of the gap
    file("gap.pdf", "BT /F 10 Tf 72 700 Td [(4,704)-3000( )]TJ 60 0 Td (147) Tj ET\n" + prose(660)[0], info="<</Title(Gap)>>")
    tagged("gap.pdf", "--lang", "en", status=6)
    after = [r.split(b"\t") for r in run("chars", "out.pdf").stdout.split(b"\n") if r.endswith(b"\t ")]
    check("a blank stands at its word", any(abs(float(r[1]) - 97) < 1 for r in after) or not any(110 < float(r[1]) < 131 and float(r[3]) - float(r[1]) < 2.6 for r in after), after[:4])
    # letters set far apart: the blank stands at the last one, not behind the room after it
    file("wide.pdf", "BT 18 Tc /F 10 Tf 72 700 Td [(4)1800(7)1800(0)]TJ 0 Tc 60 0 Td (147) Tj ET\n" + prose(660)[0], info="<</Title(Wide)>>")
    tagged("wide.pdf", "--lang", "en", status=6)
    rows = [r.split(b"\t") for r in run("chars", "out.pdf").stdout.split(b"\n")]
    ends = [float(rows[i][3]) - float(rows[i + 1][1]) for i in range(4) if rows[i][5] == b"0"]
    check("a blank stands at its letter, however far those are set apart", len(ends) == 1 and abs(ends[0]) < 0.1, rows[:6])
    # a word drawn letter by letter, and one in two fonts, have no blank inside
    file("parts.pdf", "BT /F 12 Tf 72 700 Td [(T)80(o)-5(day)]TJ /B 12 Tf (morn) Tj /F 12 Tf (ing) Tj 90 0 Td (is) Tj ET\n", info="<</Title(Parts)>>")
    t, _ = tagged("parts.pdf", "--lang", "en", status=6)
    check("no blank is inside a word", "".join(heard(t)).split() == ["Todaymorning", "is"], heard(t))
    # a file that has its blanks gets none, and its content no font
    file("has.pdf", prose(700)[0] + "BT /F 11 Tf 72 600 Td [(All )-20(words )-20(have )-20(one.)]TJ ET\n", info="<</Title(Has them)>>")
    t, _ = tagged("has.pdf", "--lang", "en", status=6)
    inside = inside_of(t)
    check("blanks that are there are enough inside a line", inside.count(b"/PbSp") == 4 and b"]TJ/PbSp" not in inside, inside)


def heads_and_feet():
    pages = [line(72, 760, "Report of the Town", 9) + prose(650)[0] + prose(450)[0] + line(300, 30, f"{n + 1}", 9) for n in range(4)]
    file("pages.pdf", *pages, info="<</Title(Report)>>")
    t, j = tagged("pages.pdf", status=6)
    check("running heads and feet are decoration", t.decoration == [x for n in range(4) for x in (("Report of the Town", f"{n + 1}") if n else ("1",))] and t.line.count("Report") == 1, (t.decoration, t.line))
    check("paragraphs of all pages", j["tags"]["paragraphs"] == 9, j["tags"])
    check("what is not read is told", j["left_out"] == [{"kind": "page_number", "texts": ["1", "2", "3", "4"], "pages": [1, 2, 3, 4]}, {"kind": "again", "text": "Report of the Town", "pages": [2, 3, 4]}] or sorted(x["kind"] for x in j["left_out"]) == ["again", "page_number"], j["left_out"])
    # a paragraph that goes on over the page
    open_ = PROSE[:2] + ["the matter is closed for now. What follows is what was said about the owner and by"]
    file("over.pdf", prose(200, open_)[0], prose(720, ["the people of the town, who had seen the house in the year of the flood."] + PROSE)[0], info="<</Title(Over)>>")
    t, _ = tagged("over.pdf", status=6)
    check("a paragraph over two pages is one", t.line.startswith("Document(P(") and "said about the owner and by" in t.line.split("P(")[1] and "the people of the town" in t.line.split("P(")[1], t.line)


def forms():
    """Fields of a form, and content in form XObjects."""
    text = line(72, 700, "Your name:") + line(72, 660, "Your town:") + line(72, 560, "Nothing is beside the last one")
    widget = "<</Type/Annot/Subtype/Widget/FT/Tx/T(%s)/Rect[%s]/F 4%s>>"
    more = {"n": (widget % ("name", "140 695 300 712", ""),), "t": (widget % ("town", "140 655 300 672", "/TU(The town you live in)"),), "x": (widget % ("extra", "400 300 500 320", ""),)}
    file("form.pdf", text, page="/Annots[{n}{t}{x}]", root="/AcroForm<</Fields[{n}{t}{x}]/DA(/F 10 Tf)/DR<</Font<</F{f}>>>>>>", more=more, info="<</Title(A form)>>")
    t, j = tagged("form.pdf", "--lang", "en", status=6)
    check("fields stand behind their words", "'Your name:' Form(@)" in t.line and "'Your town:' Form(@)" in t.line, t.line)
    names = [t.pdf[a].get("TU") for a in t.pdf[t.pdf.pages[0]]["Annots"]]
    # a scrap beside a field, and words that several boxes have, are no description
    boxes = "".join(line(90, 700 - 20 * i, t) for i, t in enumerate(("Single resident", "Married resident")))
    radio = "<</Type/Annot/Subtype/Widget/Parent{g}/Rect[72 %d 84 %d]/F 4/AS/Off/AP<</N<</Off{e}/%s{e}>>>>>>"
    more = {"g": ("<</FT/Btn/Ff 49152/T(status)/Kids[{a}{b}]>>",), "a": (radio % (698, 710, "one"),), "b": (radio % (678, 690, "two"),), "e": ("<</Type/XObject/Subtype/Form/BBox[0 0 12 12]>>", b""),
            "s": (widget % ("street", "140 595 300 612", ""),)}
    file("radio.pdf", boxes + line(100, 600, "See the back of"), page="/Annots[{a}{b}{s}]", root="/AcroForm<</Fields[{g}{s}]>>", more=more, info="<</Title(A form)>>")
    t, r_ = tagged("radio.pdf", "--lang", "en", status=6)
    said = [t.pdf[a].get("TU") for a in t.pdf[t.pdf.pages[0]]["Annots"]]
    check("a doubtful label is asked for and not made up", r_["taken"] == [] and sum(a["kind"] == "field" for a in r_["open"]) >= 2 and said == [None] * 3, (said, r_["taken"], r_["open"]))
    # one that is seen on paper only is asked for, one that is hidden is not
    for flag, count in ((36, 1), (6, 0)):
        file("unseen.pdf", prose(700)[0], page="/Annots[{x}]", root="/AcroForm<</Fields[{x}]>>", more={"x": ((widget % ("extra", "400 300 500 320", "")).replace("/F 4", f"/F {flag}"),)}, info="<</Title(A form)>>")
        check(f"a field with the flags {flag}", sum(a["kind"] == "field" for a in json.loads(run("tag", "unseen.pdf", "--json").stdout)["open"]) == count)
    clip = "<</Type/Annot/Subtype/Screen/Contents(A film)/F 4/Rect[72 640 84 652]/P{p0}/A<</S/Rendition/OP 0/R<</S/MR/C<</S/MCD/CT(video/mpeg)>>>>>>>>"
    file("film.pdf", prose(700)[0], page="/Annots[{x}]", more={"x": (clip,)}, info="<</Title(A film)>>")
    check("a film without words is told", any(x["rule"] == "7.18.6.2" for x in json.loads(run("tag", "film.pdf", "--json").stdout)["refused"]))
    check("what was taken is told", [(a["number"], a["name"]) for a in j["taken"]] == [(1, "name")], j["taken"])
    check("a field takes the words beside it", names[0] == b"Your name:" or names[0] == b"Your name", names)
    check("one that says something keeps it, one without words is open", names[1] == b"The town you live in" and [a["kind"] for a in j["open"]] == ["field"] and j["open"][0]["name"] == "extra", (names, j["open"]))
    t, j = tagged("form.pdf", "--lang", "en", "--alt", "2=Anything else", status=6)
    check("the answer for a field", t.pdf[t.pdf[t.pdf.pages[0]]["Annots"][2]]["TU"] == b"Anything else" and j["open"] == [], j)
    # the tick of a box that is not ticked is looked at by checkers too
    box = "<</Type/Annot/Subtype/Widget/FT/Btn/T(b)/TU(Yes)/AS/Off/F 4/Rect[72 640 84 652]/AP<</N<</Off{u}/On{v}>>>>>>"
    look = "<</Type/XObject/Subtype/Form/BBox[0 0 12 12]/Resources<</Font<</Z<</Type/Font/Subtype/Type1/BaseFont/ZapfDingbats>>>>>>>>"
    file("box.pdf", text, page="/Annots[{b}]", root="/AcroForm<</Fields[{b}]>>", more={"b": (box,), "u": (look, b"q Q"), "v": (look, b"BT /Z 10 Tf (4) Tj ET")}, info="<</Title(A box)>>")
    t, j = tagged("box.pdf", status=6)
    check("the font of a state that is not shown is told", any("ZapfDingbats" in x["reason"] for x in j["refused"]), j["refused"])
    # a file in a note, and metadata with a sign that is none
    note = "<</Type/Annot/Subtype/FileAttachment/Contents(A list)/F 4/Rect[72 640 84 652]/FS{s}>>"
    about = b'<?xpacket begin=""?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:creator><rdf:Seq><rdf:li>A &amp; B&C</rdf:li></rdf:Seq></dc:creator></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
    file("note.pdf", text, page="/Annots[{n}]", root="/Metadata{m}", more={"n": (note,), "s": ("<</Type/Filespec/UF(list.txt)/EF<</F{e}>>>>",), "e": ("<</Type/EmbeddedFile>>", b"a list"), "m": ("<</Type/Metadata/Subtype/XML>>", about)}, info="<</Title(A note)>>")
    t, j = tagged("note.pdf", status=6)
    spec = t.pdf[t.pdf[t.pdf[t.pdf.pages[0]]["Annots"][0]]["FS"]]
    check("a file in a note has its name for old programs too", spec["F"] == b"list.txt", spec)
    said = t.pdf[t.pdf.root["Metadata"]].data()
    check("metadata is XML again", b"A &amp; B&amp;C" in said and b"A note" in said, said)
    # a page that is drawn by a form, and one that comes on every page
    inner = article()
    form = ("<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<</Font<</F{f}/B{b}>>>>>>", inner.encode("latin1"))
    file("inside.pdf", "/X Do\n", "1 0 0 1 0 -30 cm /X Do\n", resources="/XObject<</X{x}>>", more={"x": form}, info="<</Title(Inside)>>")
    t, j = tagged("inside.pdf", status=6)
    check("what a form draws has its tags, on each page its own", t.line.count("H1('The House by the River')") == 2 and t.line.count("L:Disc(") == 2, t.line)
    head = ("<</Type/XObject/Subtype/Form/BBox[0 0 612 792]/Resources<</Font<</F{f}>>>>>>", line(72, 760, "Report of the Town", 9).encode())
    file("head.pdf", *[f"/X Do\n{prose(650)[0]}" for _ in range(3)], resources="/XObject<</X{x}>>", more={"x": head}, info="<</Title(Head)>>")
    t, j = tagged("head.pdf", status=6)
    check("a form that is decoration is marked from outside", t.decoration == ["#"] * 2 and t.line.count("P('#')") == 1, (t.decoration, t.line))
    # two drawings that call each other: each is read once, and a copy of one would call the other again
    font, call = "/Resources<</Font<</F{f}>>/XObject<</X{%s}>>>>", "\nq .5 0 0 .5 0 0 cm /X Do Q\n"
    more = {k: ("<</Type/XObject/Subtype/Form/BBox[0 0 612 792]" + font % other + ">>", (line(72, y, text) + "0 0 m\n" + line(72, y - 60, text + " again") + call).encode()) for k, other, y, text in (("x", "y", 700, "First"), ("y", "x", 500, "Second"))}
    file("ring.pdf", "/X Do\n", resources="/XObject<</X{x}>>", more=more, info="<</Title(Ring)>>")
    before = run("text", "ring.pdf").stdout
    t, j = tagged("ring.pdf", status=6)
    check("drawings that call each other are no longer than before", before.count(b"First") == 2 and run("text", "out.pdf").stdout == before, (before, run("text", "out.pdf").stdout))


def marks_there():
    """Marks that are in the content already."""
    text = "/OC /L BDC " + line(72, 700, PROSE[0]) + "EMC\n/P <</MCID 7>>BDC\n" + line(72, 686, PROSE[1]) + "EMC\n/Span<</ActualText(third)/MCID 9>>BDC " + line(72, 672, PROSE[2]) + "EMC\n"
    text += "BT /F 11 Tf 72 600 Td /Artifact BMC (Behind) Tj EMC ET\n"
    file("marks.pdf", text, resources="/Properties<</L{o}>>", root="/OCProperties<</OCGs[{o}]/D<<>>>>", more={"o": ("<</Type/OCG/Name(Layer)>>",)}, info="<</Title(Marks)>>")
    t, _ = tagged("marks.pdf", status=6)
    data = t.pdf.get(t.pdf.pages[0], "Contents").data()
    check("layers and what is said instead stay, numbers of lost tags go", b"/OC /L BDC" in data and b"/ActualText(third)" in data and b"/MCID 7" not in data and b"/MCID 9" not in data, data)
    check("one paragraph", t.line.startswith("Document(P(") and t.line.count("P(") == 1 or "Behind" in t.line, t.line)


def tags_there():
    """A file with tags is left as it is, unless new ones are asked for."""
    (WORK / "page.html").write_text("<!DOCTYPE html><html lang=en><title>Page</title><style>td,th{border:1px solid;padding:4px 20px}</style><h1>Title of it</h1><p>Some text for the page, which is as long as a line of it or longer, so that it is taken for a paragraph and not for anything else.</p><table><tr><th>Region<th>Sales<th>Costs<tr><td>North<td>120<td>80<tr><td>South<td>95<td>70</table><ul><li>the first of the things<li>the second of them</ul><p>Some text for the page, which is as long as a line of it or longer, so that it is taken for a paragraph.</p>")
    check("from-html", run("from-html", "page.html", "-o", "page.pdf", "--pdf-ua").returncode == 0)
    r = run("tag", "page.pdf", "-o", "same.pdf", "--json")
    j = json.loads(r.stdout)
    check("a sound file is copied", r.returncode == 0 and (WORK / "same.pdf").read_bytes() == (WORK / "page.pdf").read_bytes() and j["tagged"] and j["wrong"] == [] and j["tags"]["tables"] == 1, (r, j))
    t, j = tagged("page.pdf", "--replace")
    check("--replace makes new ones", j["checker"] == "passes" and [j["tags"][k] for k in ("headings", "paragraphs", "lists", "tables")] == [1, 2, 1, 1], (t.line, j))
    # no answer is dropped without a word
    (WORK / "same.pdf").write_bytes(b"older")
    r = run("tag", "page.pdf", "-o", "same.pdf", "--draft", "aside.pdf", "--force", "--json", "--title", "Another", "--lang", "en", "--alt", "7=x")
    j = json.loads(r.stdout)
    check("answers for a file that has tags are told", r.returncode == 6 and [(a.get("kind"), a.get("number"), a["answer"]) for a in j["unused"]] == [("title", None, "Another"), (None, 7, "x")] and [x["why"] for x in j["look"]] == ["unused"] * 2 and j["needs_review"] and j["draft"] and (WORK / "same.pdf").read_bytes() == b"older", r)
    r = run("tag", "page.pdf", "--json", "--title", "Page", "--lang", "en")
    check("but those that say what is there", r.returncode == 0 and json.loads(r.stdout)["unused"] == [], r)
    r = run("tag", "page.pdf", "--json", "--answers", "-", stdin=json.dumps({"input_sum": "0" * len(j["input_sum"]), "title": "Another"}).encode())
    check("and so are those of another file", r.returncode == 6 and [a["reason"] for a in json.loads(r.stdout)["unused"]] == ["it is for another file"], r)
    # what the maker said of the pictures stays with them
    (WORK / "alt.html").write_text("<!DOCTYPE html><html lang=en><title>Pictures</title><h1>Two of them</h1><p>Some text for the page, which is as long as a line of it or longer, so that it is taken for a paragraph.</p><img alt='A red boat' width=200 height=100 src='data:image/svg+xml,<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"200\" height=\"100\"><path d=\"M0 0C50 90 90 10 200 100L0 100Z\" fill=\"red\"/></svg>'><p>And some more of the text, which is as long as a line of it or longer, so that it is taken for a paragraph.</p>")
    check("from-html with a picture", run("from-html", "alt.html", "-o", "alt.pdf", "--pdf-ua").returncode == 0)
    r = run("tag", "alt.pdf")
    check("a sound file is not told to have its tags made anew", b"--replace" not in r.stdout + r.stderr, r)
    t, j = tagged("alt.pdf", "--replace")
    check("--replace keeps the description", "Figure[A red boat]" in t.line and (j["descriptions_kept"], j["descriptions_lost"]) == (1, 0) and j["open"] == [], (t.line, j))
    # what is not certain is not passed over, though a checker finds nothing
    (WORK / "merged.html").write_text("<!DOCTYPE html><html lang=en><title>Cells</title><style>td,th{border:1px solid;padding:4px 20px}</style><h1>Title of it</h1><p>Some text for the page, which is as long as a line of it or longer, so that it is taken for a paragraph.</p><table><tr><th>Region<th colspan=2>Sales in the year<tr><td>North<td>120<td>80<tr><td>South<td>95<td>70<tr><td>West<td>15<td>30</table>")
    check("from-html with merged cells", run("from-html", "merged.html", "-o", "merged.pdf", "--pdf-ua").returncode == 0)
    j = json.loads(run("tag", "merged.pdf", "--replace", "--json").stdout)
    took = {"input_sum": j["input_sum"], "accept": j["doubts"]}
    r = run("tag", "merged.pdf", "--replace", "-o", "out.pdf", "--force", "--json", "--answers", "-", stdin=json.dumps(took).encode())
    check("doubts that a person accepts do not count", j["doubts"] and j["accepted"] == [] and r.returncode == 0 and json.loads(r.stdout)["accepted"] == j["doubts"] == json.loads(r.stdout)["doubts"], (j["doubts"], r))
    r = run("tag", "merged.pdf", "--replace", "-o", "out.pdf", "--force", "--json", "--answers", "-", stdin=json.dumps(took | {"input_sum": "0" * len(j["input_sum"])}).encode())
    check("but not those of another file", r.returncode == 6 and json.loads(r.stdout)["accepted"] == [] and [x["kind"] for x in json.loads(r.stdout)["unused"]] == ["accept"], r)
    for bad in ({"accept": ["merged"]}, {"input_sum": j["input_sum"], "accept": ["everything"]}):
        r = run("tag", "merged.pdf", "--replace", "-o", "bad.pdf", "--answers", "-", stdin=json.dumps(bad).encode())
        check(f"{bad} is refused", r.returncode == 2 and not (WORK / "bad.pdf").exists(), r)
    _, j = tagged("merged.pdf", "--replace", status=6)
    check("merged cells are told and are no status 0", j["checker"] == "passes" and any("page 1: a table has cells over several" in x for x in j["look_at"]), j)
    t, j = tagged("page.pdf", "--replace")
    check("the claim is there", b"<pdfuaid:part>1</pdfuaid:part>" in t.pdf[t.pdf.root["Metadata"]].data())
    text = prose(700)[0]
    file("empty.pdf", text, root="/MarkInfo<</Marked true>>/StructTreeRoot{s}", more={"s": ("<</Type/StructTreeRoot>>",)})
    r = run("tag", "empty.pdf", "--json")
    j = json.loads(r.stdout)
    check("an empty structure is told", r.returncode == 6 and any("empty" in w for w in j["wrong"]), j)


def refused():
    file("signed.pdf", prose(700)[0], root="/AcroForm<</SigFlags 3/Fields[{s}]>>", more={"s": ("<</FT/Sig/T(s)/V{v}/Type/Annot/Subtype/Widget/Rect[0 0 0 0]/P{p0}>>",), "v": ("<</Type/Sig/Filter/Adobe.PPKLite/ByteRange[0 10 20 10]/Contents<00>>>",)})
    r = run("tag", "signed.pdf", "-o", "no.pdf")
    check("a signed file is refused", r.returncode == 2 and b"--break-signatures" in r.stderr and not (WORK / "no.pdf").exists(), r)
    check("but its questions are listed", run("tag", "signed.pdf").returncode == 6)
    (WORK / "word.txt").write_text("open sesame\n")
    file("open.pdf", prose(700)[0], info="<</Title(Locked)>>")
    check("encrypt", run("encrypt", "open.pdf", "-o", "locked.pdf", "--password-file", "word.txt").returncode == 0)
    r = run("tag", "locked.pdf", "-o", "no.pdf")
    check("a locked file needs its password", r.returncode == 5 and not (WORK / "no.pdf").exists(), r)
    r = run("tag", "locked.pdf", "-o", "still.pdf", "--password-file", "word.txt", "--json")
    check("and keeps it", r.returncode == 6 and json.loads(r.stdout)["encrypted"] and run("text", "still.pdf").returncode == 5 and run("text", "still.pdf", PDFBLOOD_PASSWORD="open sesame").returncode == 0, r)
    for args in (["--alt", "x"], ["--alt", "0=a"], ["--lang", "no language"], ["--title", ""], ["open.pdf", "--title", "a"]):
        r = run("tag", "open.pdf", "-o", "no.pdf", *args)
        check(f"{args} is a mistake", r.returncode == 2, r)
    # a page that can be read only in part has no tags, and a file with none but such pages stays as it is
    broken = {"resources": "/XObject<</X{x}>>", "more": {"x": ("<</Type/XObject/Subtype/Form/BBox[0 0 600 700]/Filter/FlateDecode>>", b"nothing that was ever packed")}, "info": "<</Title(Broken)>>"}
    file("broken.pdf", prose(700)[0] + "/X Do\n", **broken)
    r = run("tag", "broken.pdf", "-o", "no.pdf")
    check("a file of which no page can have tags is refused", r.returncode == 4 and b"none can have tags" in r.stderr and not (WORK / "no.pdf").exists(), r)
    file("half.pdf", prose(700)[0] + "/X Do\n", prose(700)[0], **broken)
    r = run("tag", "half.pdf", "-o", "half2.pdf", "--force", "--json")
    check("one with a sound page is not", r.returncode == 6 and [x["pages"] for x in json.loads(r.stdout)["refused"] if x["rule"] == "7.1"] == [[1]], r)
    # letters without names
    text = "BT /T 11 Tf 72 700 Td <000100020003000400050006> Tj ET\n"
    font = {"t": ("<</Type/Font/Subtype/Type0/BaseFont/Odd/Encoding/Identity-H/DescendantFonts[{d}]>>",), "d": ("<</Type/Font/Subtype/CIDFontType2/BaseFont/Odd/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/DW 500/FontDescriptor{e}>>",), "e": ("<</Type/FontDescriptor/FontName/Odd/Flags 4/FontBBox[0 0 1 1]/ItalicAngle 0/Ascent 1/Descent 0/CapHeight 1/StemV 1>>",)}
    file("odd.pdf", text, fonts="/T{t}", more=font)
    r = run("tag", "odd.pdf", "--json")
    j = json.loads(r.stdout)
    check("a font without letters is named", r.returncode == 6 and any(f["rule"] == "7.21.7" and "Odd" in f["reason"] for f in j["refused"]), j)


def archives():
    """The list of the glyphs of a font is what PDF/A-1 asks for, and what PDF/UA-1 only wants to be right where it is there."""
    font = {"t": ("<</Type/Font/Subtype/Type1/BaseFont/ABCDEF+Odd/FirstChar 65/LastChar 65/Widths[500]/FontDescriptor{d}>>",), "d": ("<</Type/FontDescriptor/FontName/ABCDEF+Odd/Flags 32/FontBBox[0 0 500 700]/ItalicAngle 0/Ascent 700/Descent 0/CapHeight 700/StemV 80/CharSet(/A)>>",)}
    for part, stays in ((1, True), (2, False)):
        about = f'<?xpacket begin=""?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/"><pdfaid:part>{part}</pdfaid:part><pdfaid:conformance>B</pdfaid:conformance></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
        file("archive.pdf", line(72, 700, "AAA", font="T") + prose(660)[0], root="/Metadata{m}", fonts="/T{t}", more=font | {"m": ("<</Type/Metadata/Subtype/XML>>", about.encode())}, info="<</Title(Kept)>>")
        t, _ = tagged("archive.pdf", "--lang", "en", status=6)
        has = "CharSet" in t.pdf.get(t.pdf.pages[0], "Resources", "Font", "T", "FontDescriptor")
        check(f"the glyphs of a font in PDF/A-{part}", has == stays, has)


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    for f in WORK.iterdir():
        f.unlink()
    for test in (plain_text, blanks, questions, proposals, unnamed_font, drafts, answers_for_one_file, in_order, together, beside, drawn_signs, moved_with_forms, words_of_the_maker, all_is_read, tables, links, heads_and_feet, forms, marks_there, tags_there, archives, refused, older_file_stays):
        try:
            test()
        except Exception as e:  # noqa: BLE001
            check(test.__name__, False, f"{type(e).__name__}: {e} at line {e.__traceback__.tb_next.tb_lineno if e.__traceback__.tb_next else 0}")
    print(f"tag tests: {len(failures)} failed" if failures else "tag tests: all good")
    sys.exit(bool(failures))


if __name__ == "__main__":
    main()
