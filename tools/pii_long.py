"""Pages of one word of the lists of `pii` and one sign, again and again to 100,000 letters: "Mr-Mr-Mr-", "Account No.:Account No.:".
A rule that reads on from each place to the end of such a word takes a time that grows with the square of its length. None may take
more than two seconds of the processor. The same words stand in tables too, 50,000 letters of each: one under another, in two
columns with a value beside them, ten cells to a line, ten to a line with a value behind each, and as rows of heads over rows of values.

    python3 -I tools/pii_long.py [--all] [--strict] [--only lines|cells] [--part 1/4] [--jobs 3] [--letters 100000] [--most 2.0]
    python3 -I tools/pii_long.py --screen build/probes [--sample 500]    all of them at a fifth of the length, and at full length those that stand out

Without --all, in lines: each title, suffix and particle with every sign, and each label, and each such word in capitals and in small
letters, with three signs in turn; in tables: each word in each of the five, with a value in turn. With it: each word with every sign,
by itself and with a name, a letter or a figure behind it, and in tables with every value, some 180,000 pages.

--screen is for changes that are not in the search itself. A page that takes two seconds at 100,000 letters, by a time that grows with the
square, takes 80 milliseconds at 20,000, where an ordinary one takes 5 to 12, by its form. So every page is searched at that length, many in
one process, and those that take more than 4 times the middle one of their form are made at full length, together with a sample of all. What
grows faster than the square, or only from some length on, is left to the whole run: that is why a release needs it."""

import argparse
import concurrent.futures
import functools
import os
import pathlib
import random
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cli_test import pdf, stream  # noqa: E402
from processes import BIN, ROOT  # noqa: E402

PERSON = b"Patient Name: Marisol Vandermeer, DOB 03/14/1962, SSN 219-09-9998, MRN 5518204"
SIGNS = [*"-./,:;#*_&'\"+=|@%~^()[]{}<>!?$\\", "", " ", "--", " - ", "- ", ". ", ", ", ": ", ".-", "-/", "\u00a0", "\u2013"]
VALUES = ["Roe", "A", "1"]
TABLES = ["one column", "two columns", "ten cells", "ten cells with values", "heads over values"]
# how many times the middle time of its form a page has to take to be made at full length
MUCH = 4
CELLS = ["Roe", "219-09-9998", "03/14/1961", "7718204", "W844226117", "118 Larkspur Ln"]


def lists() -> tuple[list[str], list[str]]:
    """The words that stand beside a name, and the labels, out of the sources."""
    words = (ROOT / "src" / "pii_words.blood").read_text(encoding="utf-8")
    names = (ROOT / "src" / "pii_names.blood").read_text(encoding="utf-8")
    beside: dict[str, None] = {}
    for text, name, sign in ((words, "NAME_TITLES", " "), (words, "NAME_ENDINGS", " "), (words, "NAME_PARTICLES", " "), (names, "TITLE_PHRASES", "|"), (names, "LEAD_WORDS", " "), (names, "TAIL_WORDS", " ")):
        found = re.search(rf'const {name}: str = "([^"]+)"', text)
        assert found, f"no list {name}"
        beside.update(dict.fromkeys(found[1].split(sign)))
    rows = re.search(r"const LABEL_ROWS.*?\n\]", (ROOT / "src" / "pii_labels.blood").read_text(encoding="utf-8"), re.S)
    assert rows, "no list of labels"
    labels = dict.fromkeys(p for row in re.findall(r'\(\d+, \d+, "([^"]*)"\)', rows[0]) for p in row.split("|"))
    assert len(beside) > 80 and len(labels) > 1000, "the lists have another form"
    return list(beside), [w for w in labels if w not in beside]


def cases(everything: bool) -> list[str]:
    beside, labels = lists()
    other = [w for word in beside for w in (word.upper(), word)]
    out = [w.title() + s for w in beside for s in SIGNS]
    if everything:
        out += [w + s for w in other for s in SIGNS]
        out += [w.title() + s for w in labels for s in SIGNS]
        out += [w.title() + s + v + s for w in [*beside, *labels[::10]] for s in SIGNS for v in VALUES]
    else:
        out += [w + SIGNS[(3 * i + k) % len(SIGNS)] for i, w in enumerate([*other, *(w.title() for w in labels)]) for k in range(3)]
    return list(dict.fromkeys(out))


def tables(everything: bool) -> list[tuple[str, str, str]]:
    """The form of a table, what stands in it, and the value beside it."""
    beside, labels = lists()
    out = []
    for i, word in enumerate([*beside, *labels]):
        said = word.upper() if i % 2 else word.title()
        for j, form in enumerate(TABLES):
            values = [""] if form in ("one column", "ten cells") else CELLS if everything else [CELLS[(i + j) % len(CELLS)]]
            out += [(form, said, v) for v in values]
    return out


@functools.lru_cache(maxsize=4096)
def escaped(words: str) -> bytes:
    return words.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def in_line(piece: str, letters: int) -> tuple[bytes, bytes]:
    word = (piece * (letters // len(piece) + 1))[:letters]
    return b"0 0 612 792", b"BT /F1 8 Tf 30 740 Td (" + PERSON + b") Tj ET BT /F1 .01 Tf 30 700 Td (" + escaped(word) + b") Tj ET"


def in_table(form: str, word: str, value: str, letters: int) -> tuple[bytes, bytes]:
    columns = {"one column": 1, "two columns": 2}.get(form, 10)
    size = len(word) + len(value) + 2 if value else len(word) + 1
    if form == "heads over values":
        cells = ([word] * 10 + [value] * 10) * (letters // (10 * size))
    else:
        cells = ([word, value] if value else [word]) * (letters // size)
    high = 60 + 4 * ((len(cells) + columns - 1) // columns)
    ops = [b"BT /F1 5 Tf 1 0 0 1 5 %d Tm (%s) Tj /F1 3 Tf" % (high - 8, PERSON)]
    ops += [b"1 0 0 1 %d %d Tm (%s) Tj" % (20 + 60 * (i % columns), high - 40 - 4 * (i // columns), escaped(cell)) for i, cell in enumerate(cells)]
    return b"0 0 %d %d" % (40 + 60 * columns, high), b"\n".join([*ops, b"ET"])


def made(piece: str | tuple[str, str, str], letters: int) -> bytes:
    """The file with this page: so many letters in a line, or half of them in a table."""
    box, words = in_line(piece, letters) if isinstance(piece, str) else in_table(*piece, letters // 2)
    return pdf([
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [" + box + b"] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        stream(words),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ])


def screened(todo: list, probes: str, letters: int, strict: bool, jobs: int) -> tuple[list, dict[str, float]]:
    """Of these pages those that take long for their length, and the middle time of each form."""
    parts = [todo[i : i + 200] for i in range(0, len(todo), 200)]

    def times(part: list) -> list[float]:
        files = [made(piece, letters) for piece in part]
        r = subprocess.run([probes, "many", *(["strict"] if strict else [])], input=b"".join(len(f).to_bytes(8, "little") + f for f in files), capture_output=True, timeout=600)
        got = [line.split() for line in r.stdout.decode().splitlines()]
        if r.returncode or len(got) != len(part):
            # whichever ended it is found at full length
            print(f"status {r.returncode} after {len(got)} of {len(part)} pages: {r.stderr.decode(errors='replace')[:200]}")
            return [float("inf")] * len(part)
        return [int(ns) / 1e9 for ns, _ in got]

    form = lambda piece: "lines" if isinstance(piece, str) else piece[0]  # noqa: E731
    by_form: dict[str, list[float]] = {}
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        took = [t for part in pool.map(times, parts) for t in part]
    for piece, t in zip(todo, took, strict=True):
        by_form.setdefault(form(piece), []).append(t)
    middle = {f: statistics.median(ts) for f, ts in by_form.items()}
    return [piece for piece, t in zip(todo, took) if t > MUCH * middle[form(piece)]], middle


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--all", action="store_true")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--only", choices=["lines", "cells"])
    p.add_argument("--part", default="1/1")
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--letters", type=int, default=100_000)
    p.add_argument("--most", type=float, default=2.0)
    p.add_argument("--screen", metavar="PROBES", help="the program of pdfblood.probes.main")
    p.add_argument("--sample", type=int, default=500, help="with --screen, how many are made at full length in any case")
    p.add_argument("--seed", type=int, default=1, help="for the sample")
    a = p.parse_args()
    part, parts = map(int, a.part.split("/"))
    todo: list[str | tuple[str, str, str]] = [*(cases(a.all) if a.only != "cells" else []), *(tables(a.all) if a.only != "lines" else [])][part - 1 :: parts]
    here = threading.local()

    def one(piece: str | tuple[str, str, str]) -> tuple[float, str, int]:
        if not hasattr(here, "path"):
            here.path = pathlib.Path(folder) / f"{threading.get_ident()}.pdf"
        here.path.write_bytes(made(piece, a.letters))
        # the time of the processor: others may be at work here too
        run = subprocess.Popen([BIN, "pii", str(here.path), "--jobs", "1", *(["--strict"] if a.strict else [])], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        late = threading.Timer(20 * a.most, run.kill)
        late.start()
        _, status, used = os.wait4(run.pid, 0)
        late.cancel()
        run.returncode = os.waitstatus_to_exitcode(status)
        return used.ru_utime + used.ru_stime, repr(piece) if isinstance(piece, str) else f"{piece[1]!r} {piece[2]!r} in {piece[0]}", run.returncode

    start = time.monotonic()
    if a.screen:
        every = len(todo)
        slow, middle = screened(todo, a.screen, a.letters // 5, a.strict, a.jobs)
        todo = list(dict.fromkeys([*slow, *random.Random(a.seed).sample(todo, min(a.sample, every))]))
        print(f"{every} pages of {a.letters // 5:,} letters in {time.monotonic() - start:.0f} s, " + ", ".join(f"{f} {1000 * t:.0f} ms" for f, t in middle.items()) + f"; {len(slow)} took more than {MUCH} times that and are made at full length, with a sample")
    with tempfile.TemporaryDirectory(prefix="pii-long-") as folder, concurrent.futures.ThreadPoolExecutor(a.jobs) as pool:
        done = sorted(pool.map(one, todo), reverse=True)
    bad = [d for d in done if d[0] > a.most or d[2] not in (0, 6)]
    for used, piece, code in bad[:40]:
        print(f"{used:.2f} s, status {code}: {piece} again and again")
    print(f"{len(done)} pages of {a.letters:,} letters in a line or {a.letters // 2:,} in a table, {len(bad)} in trouble; slowest " + ", ".join(f"{u:.2f} s {w}" for u, w, _ in done[:6]) + f"; {time.monotonic() - start:.0f} s")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
