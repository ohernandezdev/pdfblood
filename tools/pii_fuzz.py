"""Pages and strings made of pieces of labels, numbers, names and signs put together by chance: `pii` neither fails nor hangs on
any, its JSON is whole, what it says without --show has no value in it, and --strict lists all that --sure low does.

    blood build pdfblood.probes.main -o build/probes
    python3 -I tools/pii_fuzz.py [--cases 2000] [--seed 1] [--jobs 3]"""

import argparse
import collections
import concurrent.futures
import json
import pathlib
import random
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cli_test import pdf, stream  # noqa: E402
from processes import BIN, PROBES  # noqa: E402

PIECES = """Social Security No. SSN: # (mm/dd/yyyy) DOB Date of Birth MRN Account Number Acct. routing Card visa IBAN GB82 WEST DE89 Medicare 1EG4 TE5 MK73 NPI DEA License plate VIN
 Name Patient: Dear Mr. Mrs. Dr DR. /s/ Sincerely, Plaintiff, a minor Jane Roe ROE O'Brien Ro- Smith, John J. III Jr. the of is was P.O. Box 12 Main Street St. Apt # Springfield, IL 62701 62701-1234 New York
 Phone (212) 555-0134 +1 +44 ext. x12 1-800- 219-09-9999 219 09 219099999 12-3456789 900-70-1234 4111 1111 4111111111111111 5500-0000-0000-0004 021000021 1234567893 AB1234563 1M8GDM9AXKP042788
 P<USAROE<<JANE<<<<<<<<<<<<<<<<<<<<<<<<<<<<<< 1234567897USA6203146F3101012<<<<<<<<<<<<<<<4 << <<< January Feb. 3rd 1962 01/02/1962 1962-01-02 97 years old year-old 97-year-old y/o
 jane@example.com a@b @ www. www.example.com/ http:// https://e.org/x?y=1- example.com 10.20.30.40 1.2.3.4 1.2.3 :: 2001:db8::1 ::1 00:1A:2B:3C:4D:5E 0:0:0:0:0:0:0:1 : - -- . , ; ( ) () [ ] / A A098765432 EAC1234567890
 \xa0 \xad \u2013 \u2011 \u200b \u2019 \u00e9 \u00df \ufb01 \u00b2 \ufffd \u4e2d \u2446 _ ___ ____ .... 7 7 7 7 7 7 7 7 7""".split(" ")


def text(rng, n):
    out = []
    for _ in range(n):
        p = rng.choice(PIECES).strip("\n") or " "
        if rng.random() < 0.15 and len(p) > 1:
            p = p[rng.randrange(len(p)):] if rng.random() < 0.5 else p[:rng.randrange(1, len(p))]
        if rng.random() < 0.1:
            p = "".join(rng.choice("0123456789") for _ in range(rng.choice([1, 2, 3, 4, 7, 8, 9, 10, 11, 16, 17, 40])))
        out.append(p + rng.choice(["", " ", " ", " ", " ", "  ", "\n", "-", "\t"]))
    return "".join(out)


def cell(rng, kind):
    """What a column of a list holds: now and then something else, or cut."""
    digits = lambda n: "".join(rng.choice("0123456789") for _ in range(n))  # noqa: E731
    word = lambda: rng.choice(["Roe", "Tserendorj", "Smith", "de la", "O'Brien", "Zhvania", "MARIA", "Lee", "Grant", "Mr", "Jane"])  # noqa: E731
    value = [
        lambda: f"{word()}, {word()}", word, lambda: f"{word()} {word()}", lambda: rng.choice("ABKT") + digits(7), lambda: digits(rng.choice([5, 8, 9])),
        lambda: rng.choice(["19", "20"]) + digits(2) + rng.choice(["01", "0314", "1231", "1399"]), lambda: f"{digits(2)}/{digits(2)}/{digits(4)}", lambda: f"03/{digits(2)}/", lambda: digits(2) + "MAR" + digits(2),
        lambda: f"NM1*IL*1*{word()}*{word()}***34*{digits(9)}~", lambda: f"DMG*D8*{digits(8)}*F~", lambda: f"PID|1|{digits(5)}|||{word()}^{word()}||{digits(8)}", lambda: f"NAD+FL+++{word()}:{word()}'", lambda: f"DTM+329:{digits(6)}'",
        lambda: ",".join([word(), word(), digits(8), digits(9)]), lambda: digits(8) + "-", lambda: f"{digits(9)}{word():<12}{digits(8)}M", lambda: rng.choice(["NM103", "DMG02", "NM104"]),
    ][kind % 18]()
    if rng.random() < 0.06:
        value = value[: rng.randrange(len(value) + 1)] if rng.random() < 0.7 else text(rng, 1)
    return value


def table(rng):
    """Rows and columns of a list of people, with or without heads, some cells of two lines."""
    kinds = [rng.randrange(18) for _ in range(rng.choice([1, 2, 3, 5]))]
    wide, high = rng.choice([60, 110, 180]), rng.choice([9, 12, 20])
    rows = [[rng.choice(["Name", "DOB", "ID", "Cognome", "Surname", "First Initial", "Effective Date", "DL #", "Zzyx", "SSN", "Child", "Placas"]) for _ in kinds]] * (rng.random() < 0.7)
    rows += [[cell(rng, k) for k in kinds] for _ in range(rng.choice([2, 5, 9, 40]))]
    ops = [b"BT /F1 8 Tf"]
    for i, row in enumerate(rows):
        for j, words in enumerate(row):
            for part, words in enumerate(words.split(",", 1) if rng.random() < 0.05 else [words]):
                words = words.replace("\n", " ").encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
                ops.append(b"1 0 0 1 %d %d Tm (%s) Tj" % (30 + wide * j, 770 - high * i - 9 * part, words))
    ops.append(b"ET")
    return b"\n".join(ops)


def page(rng):
    """A page with its words at places by chance, or in rows and columns."""
    if rng.random() < 0.4:
        return table(rng)
    ops = [b"BT /F1 8 Tf"]
    way = rng.random()
    for i in range(rng.choice([1, 3, 30, 200])):
        words = text(rng, rng.choice([1, 1, 2, 5, 12])).replace("\n", " ").encode("cp1252", "replace")
        words = words.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        x, y = (rng.uniform(-20, 620), rng.uniform(-20, 800)) if way < 0.4 else (20 + 90 * (i % 6), 780 - 11 * (i // 6)) if way < 0.8 else (30, 780 - 9 * i)
        turn = rng.choice([b"1 0 0 1"] * 12 + [b"0 1 -1 0", b"0 -1 1 0", b"-1 0 0 -1", b".7 .7 -.7 .7", b"0 0 0 0", b"1e6 0 0 1"])
        ops.append(b"%d Tr %s %.2f %.2f Tm %.1f Tc (%s) Tj" % (rng.choice([0] * 9 + [3]), turn, x, y, rng.choice([0, 0, 0, 0, 6, 12]), words))
    ops.append(b"ET")
    return b"\n".join(ops)


def string(value):
    return b"<" + (b"\xfe\xff" + value.encode("utf-16-be")).hex().encode() + b">"


def document(seed):
    rng = random.Random(seed)
    say = lambda: string(text(rng, rng.choice([0, 1, 2, 4, 20])))  # noqa: E731
    pages = rng.choice([1, 1, 2, 3])
    first = 6
    kids = b" ".join(b"%d 0 R" % (first + 2 * i) for i in range(pages))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [4 0 R] >> /Metadata 5 0 R /Lang " + say() + b" /X [" + say() * 3 + b" [" + say() + b"]] >>",
        b"<< /Type /Pages /Kids [%s] /Count %d /MediaBox [0 0 612 792] >>" % (kids, pages),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Annot /Subtype /Widget /FT /Tx /Rect [100 100 300 120] /T " + say() + b" /TU " + say() + b" /V " + say() + b" >>",
        stream(b"<x:xmpmeta xmlns:x='a'><dc:creator" + rng.choice([b">", b" ", b"", b"/>"]) + text(rng, 9).encode() + b"</dc:creator>" + b"<a b=\"" * rng.randrange(3), b"/Type /Metadata "),
    ]
    for i in range(pages):
        objects.append(b"<< /Type /Page /Parent 2 0 R /Contents %d 0 R /Annots [4 0 R] /Resources << /Font << /F1 3 0 R >> >> >>" % (first + 2 * i + 1))
        objects.append(stream(b"/Span << /ActualText " + say() + b" >> BDC EMC\n" + page(rng)))
    return pdf(objects)


def one(seed):
    data = document(seed)
    rng = random.Random(-seed)
    with tempfile.TemporaryDirectory(prefix="pii-fuzz-") as folder:
        path = pathlib.Path(folder) / "in.pdf"
        path.write_bytes(data)
        names = pathlib.Path(folder) / "names.txt"
        names.write_text("\n".join(filter(str.strip, text(rng, 6).split("\n"))) or "x", encoding="utf-8")
        more = ["--profile", rng.choice(["hipaa", "court", "all"]), "--sure", rng.choice(["low", "low", "medium", "high"])] + (["--text-file", str(names)] if rng.random() < 0.5 else [])
        try:
            shown = subprocess.run([BIN, "pii", str(path), "--json", "--show", *more], capture_output=True, timeout=20)
            hidden = subprocess.run([BIN, "pii", str(path), "--json", *more], capture_output=True, timeout=20)
        except subprocess.TimeoutExpired:
            return seed, "more than 20 seconds"
        if shown.returncode not in (0, 6) or hidden.returncode != shown.returncode:
            where = re.search(rb"blood trap: .*", shown.stderr)
            return seed, f"status {shown.returncode} {hidden.returncode}: {(where.group() if where else shown.stderr[:200]).decode(errors='replace')}"
        try:
            a, b = json.loads(shown.stdout), json.loads(hidden.stdout)
        except ValueError as e:
            return seed, f"no JSON: {e}"
        if len(a["findings"]) != len(b["findings"]):
            return seed, "another number of finds when they are hidden"
        for f, g in zip(a["findings"], b["findings"]):
            value = re.sub(r"\W", "", f["value"])
            if f["type"] in ("ssn", "card", "account", "phone") and len(value) > 7 and value in re.sub(r"\W", "", json.dumps(g)):
                return seed, f"a hidden value is shown: {g}"
            if f["in"] == "page" and (not f["boxes"] or any(not (x[0] <= x[2] and x[1] <= x[3]) for x in f["boxes"] + f["remove"])):
                return seed, f"no box: {f}"
            if f["in"] != "page" and any(not 0 <= x[0] < x[1] for x in f["remove"]):
                return seed, f"no place: {f}"
        # --strict is --sure low and more
        plain = [m for m in more if m not in ("--sure", "low", "medium", "high")]
        try:
            low, strict = (subprocess.run([BIN, "pii", str(path), "--json", "--show", *plain, *way], capture_output=True, timeout=20) for way in (("--sure", "low"), ("--strict",)))
        except subprocess.TimeoutExpired:
            return seed, "more than 20 seconds with --strict"
        if strict.returncode not in (0, 6):
            return seed, f"status {strict.returncode} with --strict"
        mark = lambda f: json.dumps([f["type"], f["value"], f["in"], f["page"], f.get("boxes"), f.get("object"), f.get("path"), f["remove"]])  # noqa: E731
        have = {mark(f) for f in json.loads(strict.stdout)["findings"]}
        gone = [f for f in json.loads(low.stdout)["findings"] if mark(f) not in have]
        if gone:
            return seed, f"--strict leaves out what --sure low lists: {gone[0]['type']} {gone[0]['value']!r}, {gone[0]['why']}"
        # each number of five figures and more on a page about persons is in a find, a guess, explained or unexplained
        trace = subprocess.run([PROBES, "trace", str(path)], capture_output=True, timeout=20)
        if trace.returncode:
            return seed, f"status {trace.returncode} of the trace"
        lost = [line for line in trace.stdout.decode("utf-8", "replace").split("\n") if "\tstate\tnothing\t" in line]
        if lost:
            return seed, f"a number in no state: {lost[0]}"
    return seed, None


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--cases", type=int, default=2000)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=3)
    a = p.parse_args()
    if not pathlib.Path(PROBES).exists():
        sys.exit(f"there is no {PROBES}: blood build pdfblood.probes.main -o build/probes")
    bad, said = 0, collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as pool:
        for seed, trouble in pool.map(one, range(a.seed, a.seed + a.cases)):
            if trouble:
                bad += 1
                said[trouble] += 1
                if said[trouble] == 1 and len(said) <= 20:
                    print(f"seed {seed}: {trouble}")
    print(f"{a.cases} cases, {bad} with trouble")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
