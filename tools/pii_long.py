"""Pages of one word of the lists of `pii` and one sign, again and again to 100,000 letters: "Mr-Mr-Mr-", "Account No.:Account No.:".
A rule that reads on from each place to the end of such a word takes a time that grows with the square of its length. None may take
more than two seconds of the processor.

    python3 -I tools/pii_long.py [--all] [--strict] [--part 1/4] [--jobs 3] [--letters 100000] [--most 2.0]

Without --all: each title, suffix and particle with every sign, and each label, and each such word in capitals and in small letters, with
three signs in turn. With it: each word with every sign, by itself and with a name, a letter or a figure behind it, some 140,000 pages."""

import argparse
import concurrent.futures
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cli_test import BIN, ROOT, pdf, stream  # noqa: E402

PERSON = b"Patient Name: Marisol Vandermeer, DOB 03/14/1962, SSN 219-09-9998, MRN 5518204"
SIGNS = [*"-./,:;#*_&'\"+=|@%~^()[]{}<>!?$\\", "", " ", "--", " - ", "- ", ". ", ", ", ": ", ".-", "-/", "\u00a0", "\u2013"]
VALUES = ["Roe", "A", "1"]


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


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--all", action="store_true")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--part", default="1/1")
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--letters", type=int, default=100_000)
    p.add_argument("--most", type=float, default=2.0)
    a = p.parse_args()
    part, parts = map(int, a.part.split("/"))
    todo = cases(a.all)[part - 1 :: parts]
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    here = threading.local()

    def one(piece: str) -> tuple[float, str, int]:
        if not hasattr(here, "path"):
            here.path = pathlib.Path(folder) / f"{threading.get_ident()}.pdf"
        word = (piece * (a.letters // len(piece) + 1))[: a.letters].encode("cp1252")
        word = word.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        here.path.write_bytes(pdf([
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            stream(b"BT /F1 8 Tf 30 740 Td (" + PERSON + b") Tj ET BT /F1 .01 Tf 30 700 Td (" + word + b") Tj ET"),
            font,
        ]))
        # the time of the processor: others may be at work here too
        run = subprocess.Popen([BIN, "pii", str(here.path), "--jobs", "1", *(["--strict"] if a.strict else [])], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        late = threading.Timer(20 * a.most, run.kill)
        late.start()
        _, status, used = os.wait4(run.pid, 0)
        late.cancel()
        run.returncode = os.waitstatus_to_exitcode(status)
        return used.ru_utime + used.ru_stime, piece, run.returncode

    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="pii-long-") as folder, concurrent.futures.ThreadPoolExecutor(a.jobs) as pool:
        done = sorted(pool.map(one, todo), reverse=True)
    bad = [d for d in done if d[0] > a.most or d[2] not in (0, 6)]
    for used, piece, code in bad[:40]:
        print(f"{used:.2f} s, status {code}: {piece!r} again and again")
    print(f"{len(done)} words of {a.letters:,} letters, {len(bad)} in trouble; slowest " + ", ".join(f"{u:.2f} s {w!r}" for u, w, _ in done[:6]) + f"; {time.monotonic() - start:.0f} s")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
