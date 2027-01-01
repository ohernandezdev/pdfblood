"""End-to-end tests of the command line on small PDFs built here: output, errors, exit statuses."""

import collections
import concurrent.futures
import contextlib
import hashlib
import json
import math
import os
import pathlib
import random
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from groups import NotHere, main
from processes import BIN, MADE, WINDOWS, end, end_softly, go_on, may_link, pause, processes, second_process

WORK = MADE / "cli"


def pdf(objects: list[bytes], trailer: bytes = b"") -> bytes:
    out = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R %s>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, trailer, start)
    return bytes(out)


def stream(data: bytes, filters: bytes = b"") -> bytes:
    return b"<< /Length %d %s>>\nstream\n%s\nendstream" % (len(data), filters, data)


def document(contents: list[bytes], trailer: bytes = b"") -> bytes:
    """One page per content stream object body, all with Helvetica as F1."""
    n = len(contents)
    kids = b" ".join(b"%d 0 R" % (4 + 2 * i) for i in range(n))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%s] /Count %d /MediaBox [0 0 200 200] >>" % (kids, n),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, content in enumerate(contents):
        objects.append(b"<< /Type /Page /Parent 2 0 R /Contents %d 0 R /Resources << /Font << /F1 3 0 R >> >> >>" % (5 + 2 * i))
        objects.append(content)
    return pdf(objects, trailer)


def text_page(words: bytes) -> bytes:
    return stream(b"BT /F1 10 Tf 20 100 Td (%s) Tj ET" % words)


GRID = stream(
    b"20 20 m 180 20 l S 20 60 m 180 60 l S 20 100 m 180 100 l S "
    b"20 20 m 20 100 l S 100 20 m 100 100 l S 180 20 m 180 100 l S "
    b'BT /F1 10 Tf 25 75 Td (a, "b") Tj 80 0 Td (c) Tj -80 -40 Td (d) Tj ET'
)

checks = 0
failures: list[str] = []


def check(name: str, condition: bool, detail: object = "") -> None:
    """The first that fails ends its group: what comes behind it often stands on it."""
    global checks
    checks += 1
    if not condition:
        sys.exit(f"{name}: {detail!r}")


def rc4(key: bytes, data: bytes) -> bytes:
    s, j, out = list(range(256)), 0, bytearray()
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    a = b = 0
    for c in data:
        a = (a + 1) % 256
        b = (b + s[a]) % 256
        s[a], s[b] = s[b], s[a]
        out.append(c ^ s[(s[a] + s[b]) % 256])
    return bytes(out)


def locked_document(password: bytes) -> bytes:
    """One page encrypted with the 40-bit standard handler (revision 2), `password` as user password."""
    pad = bytes.fromhex("28bf4e5e4e758a4164004e56fffa01082e2e00b6d0683e802f0ca9fe6453697a")
    file_id, owner, p = b"0123456789abcdef", bytes(32), -4
    key = hashlib.md5((password + pad)[:32] + owner + (p & 0xFFFFFFFF).to_bytes(4, "little") + file_id).digest()[:5]
    content = b"BT /F1 10 Tf 20 100 Td (opened) Tj ET"
    object_key = hashlib.md5(key + (5).to_bytes(3, "little") + (0).to_bytes(2, "little")).digest()[:10]
    encrypt = b"<< /Filter /Standard /V 1 /R 2 /P %d /O <%s> /U <%s> >>" % (p, owner.hex().encode(), rc4(key, pad).hex().encode())
    return pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [4 0 R] /Count 1 /MediaBox [0 0 200 200] >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Type /Page /Parent 2 0 R /Contents 5 0 R /Resources << /Font << /F1 3 0 R >> >> >>",
            stream(rc4(object_key, content)),
            encrypt,
        ],
        b"/Encrypt 6 0 R /ID [<%s> <%s>] " % (file_id.hex().encode(), file_id.hex().encode()),
    )


def run(*args: str, password: str | None = None) -> tuple[int, str, str]:
    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
    if password is not None:
        env["PDFBLOOD_PASSWORD"] = password
    p = subprocess.run([BIN, *args], capture_output=True, timeout=30, env=env)
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def write(name: str, data: bytes) -> str:
    path = WORK / name
    path.write_bytes(data)
    return str(path)


def takes_name(name: bytes) -> bool:
    """Whether the disk takes a file of this name: that of macOS wants names in UTF-8."""
    folder = os.fsencode(tempfile.mkdtemp(prefix="pdfblood-name-"))
    try:
        os.close(os.open(folder + b"/" + name, os.O_CREAT | os.O_WRONLY))
        # Windows makes a file of another name for some, and one in another folder where there is a backslash
        return os.listdir(folder) == [name]
    except (OSError, ValueError):
        return False
    finally:
        shutil.rmtree(folder)


def ceiling() -> None:
    """The program's own ceiling on memory: the file that reaches it ends with an error, and the others come out whole."""
    # 300,000 words take some 200 MB; the pages around them next to nothing
    crowd = stream(zlib.compress(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(300_000)) + b"ET"), b"/Filter /FlateDecode ")
    heavy = write("heavy.pdf", document([text_page(b"before"), crowd, text_page(b"after")]))
    first, last = write("light-1.pdf", document([text_page(b"first")])), write("light-2.pdf", document([text_page(b"last")]))
    small = ("--max-memory", "64M")

    code, out, _ = run("text", heavy)
    check("enough memory", code == 0 and "before" in out and "after" in out, (code, out[:200]))
    code, out, err = run("text", heavy, *small)
    check("ceiling alone", code == 6 and out.startswith("before") and "after" not in out and "limit_exceeded" in err and "more than 64 MB" in err, (code, out[:200], err))
    code, out, err = run("read", heavy, *small)
    check("ceiling in read", code == 6 and "limit_exceeded" in err, (code, out[:200], err))

    secret = write("password.pdf", locked_document(b"open sesame"))
    odd = os.fsencode(WORK / "name-") + next(name for name in (b"\xff.pdf", b"\x01.pdf", b"\xc3\xa9.pdf") if takes_name(name))
    shutil.copyfile(last, os.fsdecode(odd))
    files = [first, heavy, last, heavy, secret, os.fsdecode(odd)]
    for form in ("--json", "--jsonl", "--csv", ""):
        command = "tables" if form == "--csv" else "text"
        got = set()
        for jobs in ("1", "2", "4", "4", "8"):
            code, out, err = run(command, *files, *small, "--jobs", jobs, *([form] if form else []), password="open sesame")
            got.add((code, out, err))
        check(f"ceiling, the same with any number of jobs {form}", len(got) == 1, [(c, o[:300], e) for c, o, e in got])
        check(f"ceiling among others {form}", code == 6 and err.count("more than 64 MB") == 2, (code, err))
        if form == "--json":
            records = [json.loads(line) for line in out.splitlines()]
            check("ceiling closes its JSON", [len(r["pages"]) for r in records] == [1, 1, 1, 1, 1, 1] and [r.get("error", {}).get("code") for r in records] == [None, "limit_exceeded"] * 2 + [None] * 2, records)
            check("the password is kept", records[4]["pages"][0]["text"] == "opened", records[4])
        if form == "--jsonl":
            records = [json.loads(line) for line in out.splitlines()]
            check("ceiling says so in a record", [r["result"] for r in records] == ["first", "before", None, "last", "before", None, "opened", "last"] and records[2]["error"]["code"] == "limit_exceeded", records)

    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
    with open(heavy, "rb") as f:
        p = subprocess.run([BIN, "text", "--jsonl", "--jobs", "4", *small, first, "-", last], stdin=f, capture_output=True, timeout=30, env=env)
    records = [json.loads(line) for line in p.stdout.splitlines()]
    check("ceiling on standard input", p.returncode == 6 and [r["result"] for r in records] == ["first", "before", None, "last"], (p.returncode, records, p.stderr))
    # a reader that takes its time, and one that leaves
    p = subprocess.Popen([BIN, "text", "--jobs", "4", *small, first, heavy, last], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    time.sleep(1)
    out, err = p.communicate(timeout=30)
    check("ceiling and a slow reader", b"first" in out and b"last" in out and err.count(b"limit_exceeded") == 1, (out[:200], err))
    code, _, err = run("text", first, "--max-memory", "10M")
    check("ceiling too low", code == 2 and "from 64M" in err, (code, err))
    for size in ("0", "1G", "300000K", "100000000"):
        code, out, _ = run("text", first, "--max-memory", size)
        check(f"ceiling {size}", code == 0 and out.strip() == "first", (code, out))


def halves() -> None:
    """In the JSON forms a page is written whole or not at all, whenever the reading process ends."""
    crowd = stream(zlib.compress(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(60_000)) + b"ET"), b"/Filter /FlateDecode ")
    big = write("halves.pdf", document([text_page(b"before"), crowd, crowd, text_page(b"after")]))
    first, last = write("light-1.pdf", document([text_page(b"first")])), write("light-2.pdf", document([text_page(b"last")]))
    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}

    def cut(command: list[str]) -> tuple[int, bytes, bytes]:
        """Kills the reading process while a page of `big`, longer than a pipe holds, is on its way to the first one."""
        p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        pid = second_process(p.pid, 0.03)
        pause(p.pid)
        # the first process takes nothing now: once the other one no longer works, it waits in the middle of a page
        worked, since = -1.0, time.time()
        while time.time() - since < 0.4:
            now = processes()[pid][2]
            if now > worked + 0.015:
                worked, since = now, time.time()
        end(pid)
        go_on(p.pid)
        out, err = p.communicate(timeout=60)
        return p.returncode, out, err

    for form in ("--jsonl", "--json"):
        for jobs in ("1", "4"):
            command = [BIN, "words", form, "--jobs", jobs, first, big, last]
            whole = subprocess.run(command, capture_output=True, timeout=60, env=env)
            check(f"crowded file {form} {jobs}", whole.returncode == 0 and len(whole.stdout) > 500_000, (whole.returncode, whole.stderr))
            code, out, err = cut(command)
            if jobs == "4":
                # among others it is tried again, and goes on where the last whole page ended
                check(f"cut in a page and made good {form}", (code, out, err) == (0, whole.stdout, whole.stderr), (code, len(out), len(whole.stdout), err))
                continue
            check(f"cut in a page {form}", code == 7 and err.count(b"internal_error") == 1, (code, err))
            records, wanted = ([json.loads(line) for line in text.splitlines()] for text in (out, whole.stdout))
            if form == "--jsonl":
                mine = [r for r in records if r["file"] == big]
                check("the pages before it are whole", 1 <= len(mine) <= 3 and mine[:-1] == [r for r in wanted if r["file"] == big][: len(mine) - 1], len(mine))
                check("then its error", mine[-1]["page"] is None and mine[-1]["error"]["code"] == "internal_error", str(mine[-1])[:300])
                check("and the others", [r for r in records if r["file"] != big] == [r for r in wanted if r["file"] != big], str(records)[:300])
            else:
                check("the others are the same", [records[0], records[2]] == [wanted[0], wanted[2]], str(records)[:300])
                pages = records[1].get("pages", [])
                check("the pages before it are whole", len(pages) <= 2 and pages == wanted[1]["pages"][: len(pages)] and records[1]["error"]["code"] == "internal_error", str(records[1])[-300:])

    # the same by the ceiling, wherever it falls: from too little for the page to enough for it
    dense = stream(zlib.compress(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(200_000)) + b"ET"), b"/Filter /FlateDecode ")
    large = write("ceilings.pdf", document([text_page(b"before"), dense, text_page(b"after")]))

    def under(mb: int, form: str) -> tuple[int, bytes]:
        p = subprocess.run([BIN, "chars", form, "--jobs", "1", "--max-memory", f"{mb}M", large, last], capture_output=True, timeout=60, env=env)
        return p.returncode, p.stdout

    for form in ("--json", "--jsonl"):
        codes = []
        sizes = [*range(64, 256, 12), 1024]
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            for mb, (code, out) in zip(sizes, pool.map(under, sizes, [form] * len(sizes))):
                files = {json.loads(line)["file"] for line in out.splitlines()}
                check(f"JSON under a ceiling of {mb} MB {form}", code in (0, 6) and files == {large, last}, (code, len(out)))
                codes.append(code)
        check(f"the ceiling was reached and was not {form}", (codes[0], codes[-1]) == (6, 0), codes)

    # a page is out before the next ones are read
    many = write("many.pdf", document([text_page(b"before")] + [dense] * 4))
    for form in ("--jsonl", "--json"):
        began = time.time()
        p = subprocess.Popen([BIN, "words", form, many], stdout=subprocess.PIPE, env=env)
        got, came = b"", 0.0
        while part := os.read(p.stdout.fileno(), 65536):
            got += part
            if not came and b"before" in got:
                came = time.time() - began
        took = time.time() - began
        p.stdout.close()
        check(f"page by page {form}", p.wait() == 0 and 0 < came < took / 2, (came, took))


def blame() -> None:
    """Standard input cannot be read twice, so nothing else is read beside it: it pays for no other file."""
    # each fits well below the ceiling, eight at a time do not
    crowd = stream(zlib.compress(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(60_000)) + b"ET"), b"/Filter /FlateDecode ")
    medium, first = write("medium.pdf", document([crowd])), write("light-1.pdf", document([text_page(b"first")]))
    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
    for before in ([], [first], [first, first]):
        command = [BIN, "text", "--jsonl", "--jobs", "8", "--max-memory", "96M", *before, "-", *[medium] * 8]
        p = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        # long enough for the other files to reach the ceiling, were they read meanwhile
        time.sleep(0.8)
        out, err = p.communicate(document([text_page(b"piped")]), timeout=60)
        records = [json.loads(line) for line in out.splitlines()]
        check(f"standard input among large files, after {len(before)}", [(r["file"], r["result"]) for r in records[: len(before) + 1]] == [(f, "first") for f in before] + [("-", "piped")], (p.returncode, err))
        check(f"and those files, after {len(before)}", p.returncode == 0 and err == b"" and [r["file"] for r in records[len(before) + 1 :]] == [medium] * 8 and not any(r["error"] for r in records), (p.returncode, err))


def chart() -> None:
    """A chart draws its mark once for each point, and there can be tens of thousands: all are read, and so is what follows them."""
    mark = stream(b"0 0 m 1 0 1 1 0 1 c h f", b"/Type /XObject /Subtype /Form /BBox [0 0 1 1] ")
    for points, status in ((25_000, 0), (700_000, 6)):
        body = zlib.compress(b"q " + b".01 0 0 .01 0 0 cm /M Do " + b"/M Do " * (points - 1) + b"Q BT /F1 9 Tf 20 100 Td (after the chart) Tj ET")
        path = write("chart.pdf", pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [4 0 R] /Count 1 /MediaBox [0 0 200 200] >>",
                                       b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
                                       b"<< /Type /Page /Parent 2 0 R /Contents 5 0 R /Resources << /Font << /F1 3 0 R >> /XObject << /M 6 0 R >> >> >>",
                                       stream(body, b"/Filter /FlateDecode "), mark]))
        for command in ("text", "markdown"):
            code, out, err = run(command, path)
            check(f"{command} of a chart of {points} marks", code == status and "after the chart" in out and ("a limit was reached" in err) == (status == 6), (code, out[:200], err))


def drawn_again() -> None:
    """Text drawn twice, a little apart, to look bold: each letter counts once, in all sizes and also the narrow ones. True double letters stay."""
    words = "FILLING LIBRARY ill. 11.250 mm 1,111.11"
    for size in (3, 4, 4.95, 5, 6, 8, 10, 14):
        for shift in (0.2, 0.4, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2):
            for right, down in ((1, 0), (0.7, -0.7), (-1, 0)):
                again = b"".join(b"BT /F1 %g Tf %g %g Td (%s) Tj ET " % (size, 20 + k * right * shift, 100 + k * down * shift, words.encode()) for k in (0, 1))
                page = stream(b"BT /F1 9 Tf 20 150 Td (before) Tj ET " + again)
                code, out, err = run("text", write("twice.pdf", document([page])))
                check(f"drawn twice at {size} pt, {shift} pt apart {right, down}", code == 0 and out == f"before\n{words}\n", (code, out, err))
    # letter by letter, and word by word
    for parts in ((words.split(" ")), list("ill. 11.250")):
        page, x = b"", 20.0
        for part in parts:
            for k in (0, 1):
                page += b"BT /F1 5 Tf %g 100 Td (%s) Tj ET " % (x + 0.7 * k, part.encode())
            x += sum({"i": 0.222, "l": 0.222, ".": 0.278, ",": 0.278, " ": 0.278, "I": 0.278, "m": 0.833, "L": 0.556, "F": 0.611, "N": 0.722, "G": 0.778, "B": 0.667, "R": 0.722, "A": 0.667, "Y": 0.667}.get(c, 0.556) for c in part) * 5
            x += 1.39 if len(parts) < 9 else 0
        code, out, err = run("text", write("twice.pdf", document([stream(page)])))
        want = words if len(parts) < 9 else "ill. 11.250"
        check(f"drawn twice in {len(parts)} parts", code == 0 and out == want + "\n", (code, out, err))


def halo() -> None:
    """Each letter drawn some times around its place in white, and the whole string over it: one string, also slanted."""
    wide = {"M": 0.833, "e": 0.556, "a": 0.556, "d": 0.556, "o": 0.556, "w": 0.722, " ": 0.278, "P": 0.667, "l": 0.222, "i": 0.222, "t": 0.278}
    for turn in (0, 30, 45, -20, 90):
        cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        for around in (((0.6, 0), (-0.6, 0)), ((0.6, 0), (-0.6, 0), (0, 0.6)), ((0.6, 0), (-0.6, 0), (0, 0.6), (0, -0.6))):
            for over in (True, False):
                page, at = b"1 g ", -35.0
                for c in "Meadow Mall":
                    for right, up in around:
                        page += b"BT /F1 9 Tf %.5f %.5f %.5f %.5f %.3f %.3f Tm (%s) Tj ET " % (cos, sin, -sin, cos, 100 + at * cos + right, 100 + at * sin + up, c.encode())
                    at += 9 * wide[c]
                if over:
                    page += b"0 g BT /F1 9 Tf %.5f %.5f %.5f %.5f %.3f %.3f Tm (Meadow Mall) Tj ET " % (cos, sin, -sin, cos, 100 - 35 * cos, 100 - 35 * sin)
                code, out, err = run("text", write("halo.pdf", document([stream(page)])))
                check(f"a halo of {len(around)} at {turn}, {over}", code == 0 and out == "Meadow Mall\n", (code, out, err))


def not_twice() -> None:
    """Equal letters set close, rows of points and texts that begin alike are no copies."""
    for name, page, want in (
        ("figures", b"BT /F1 10 Tf 20 100 Td -1.6 Tc (page 11, 117 and 1111. and so on) Tj ET", "page 11, 117 and 1111. and so on"),
        ("points", b"BT /F1 10 Tf 20 100 Td (3...2...1...0) Tj ET", "3...2...1...0"),
        ("points one by one", b"BT /F1 10 Tf 20 100 Td " + b" ".join(b"(.) Tj" for _ in range(6)) + b" ET", "......"),
    ):
        code, out, err = run("text", write("close.pdf", document([stream(page)])))
        check(f"no copies: {name}", code == 0 and out == want + "\n", (code, out, err))
    # the same word in two rows, each with a tab of a much larger size in front
    page = b"".join(b"BT 1 0 0 1 95.6 %.1f Tm /F1 81 Tf 2000 Tz (\\t) Tj 1 0 0 1 103.3 %.1f Tm /F1 9.5 Tf 138 Tz (hauling ) Tj ET " % (y, y) for y in (111.7, 99.7))
    code, out, err = run("text", write("rows.pdf", document([stream(page)])))
    check("the same word in two rows", code == 0 and out.count("hauling") == 2, (code, out, err))
    # one text over another that begins alike; and one that goes on past the end of the other
    code, out, err = run("text", write("alike.pdf", document([stream(b"BT /F1 10 Tf 20 100 Td (option 8) Tj ET BT /F1 10 Tf 20 96 Td (option 2) Tj ET")])))
    check("two texts that begin alike", code == 0 and "8" in out and "2" in out and out.count("option") == 2, (code, out, err))
    code, out, err = run("text", write("longer.pdf", document([stream(b"BT /F1 10 Tf 20 100 Td (FURI) Tj ET BT /F1 10 Tf 22.2 100 Td (FURIC 80 TAB.) Tj ET")])))
    check("the longer one stays", code == 0 and out == "FURIC 80 TAB.\n", (code, out, err))


def double_letters() -> None:
    """`11` and `ll` stay two at every angle, in small print, narrow, wide or set tight, on curves, and beside a halo."""
    wide = {c: 0.222 for c in "il"} | {c: 0.278 for c in " It"} | {"A": 0.667, "M": 0.833, "c": 0.5, "w": 0.722} | {c: 0.556 for c in "0123456789abdnoe"}
    lines = ("Anna 11223344 ill", "aabbccdd 1100", "ll 1111 2222 3333")

    def draw(turn, size, stretch, spacing, how, radius, halo):
        content = b""
        for k, text in enumerate(lines):
            at, base = 0.0, 40.0 * (k - 1)
            cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
            start = b"BT /F1 %g Tf %g Tc %g Tz " % (size, spacing, stretch * 100)
            if how == "string":
                content += start + b"%.5f %.5f %.5f %.5f %.3f %.3f Tm (%s) Tj ET " % (cos, sin, -sin, cos, 306 + base * sin, 396 - base * cos, text.encode())
                continue
            for c in text:
                a = math.radians(turn) - (at / radius if radius else 0)
                x, y = (306 + (radius + base) * (math.cos(a + math.pi / 2)), 396 + (radius + base) * math.sin(a + math.pi / 2)) if radius else (306 + base * sin + at * cos, 396 - base * cos + at * sin)
                if c != " ":
                    content += start + b"%.5f %.5f %.5f %.5f %.3f %.3f Tm (%s) Tj ET " % (math.cos(a), math.sin(a), -math.sin(a), math.cos(a), x, y, c.encode())
                at += (wide[c] * size + spacing) * stretch
        if halo:
            at = 20.0
            for c in "Mall":
                for right, up in ((0.6, 0), (-0.6, 0), (0, 0.6)):
                    content += b"BT 0 Tc 100 Tz /F1 9 Tf %g %g Td (%s) Tj ET " % (at + right, 20 + up, c.encode())
                at += 9 * wide[c]
        return document([stream(content)])

    sorts = [(turn, size, 1, 0, how, 0, halo) for turn in (0, 5, 20, 45, 75, 90, 120, 200, 290, 340) for size, halo in ((3, False), (5, False), (11, True)) for how in ("string", "letters")]
    sorts += [(turn, 10, stretch, spacing, how, 0, False) for turn in (0, 20, 45, 90) for stretch, spacing in ((0.4, 0), (1.6, 0), (1, -1), (1, -1.5), (1, -2)) for how in ("string", "letters")]
    sorts += [(turn, 10, 1, 0, "letters", radius, False) for turn in (0, 45, 200) for radius in (100, 400, 1500)]
    for turn in (45, 90, 200, 330):
        for radius in (600, 1500, 3000):
            code, out, err = run("text", write("wide.pdf", draw(turn, 10, 1, 0, "letters", radius, False)))
            check(f"a wide curve of {radius} at {turn}", code == 0 and [line.replace(" ", "") for line in out.splitlines()] in (want := [line.replace(" ", "") for line in lines], want[::-1]), (code, out, err))
    want = collections.Counter("".join(lines).replace(" ", ""))
    for sort in sorts:
        code, out, err = run("text", write("double.pdf", draw(*sort)))
        check(f"double letters {sort}", code == 0 and collections.Counter("".join(out.split())) == want + collections.Counter("Mall" if sort[-1] else ""), (code, out, err))


def ligatures() -> None:
    """A font that does not say what its glyphs are, with `fi` or `fl` at place 192: its drawing tells which, or it stays a code."""
    f, i, l = (0, 0, 250, 720), ((60, 0, 160, 520), (60, 600, 160, 720)), ((60, 0, 160, 720),)
    moved = lambda boxes: tuple((a + 270, b, c + 270, d) for a, b, c, d in boxes)
    wide = {" ": 278, "a": 556, "b": 556, "c": 500, "e": 556, "f": 278, "i": 222, "l": 222, "m": 833, "n": 556, "o": 556, "r": 333, "s": 500, "t": 278, "u": 556, "w": 722}

    def glyph(boxes):
        if not boxes:
            return b""
        out = struct.pack(">hhhhh", len(boxes), min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        out += b"".join(struct.pack(">H", 4 * k + 3) for k in range(len(boxes))) + b"\0\0" + b"\1" * (4 * len(boxes))
        points = [p for a, b, c, d in boxes for p in ((a, b), (a, d), (c, d), (c, b))]
        for axis in (0, 1):
            last = 0
            for p in points:
                out += struct.pack(">h", p[axis] - last)
                last = p[axis]
        return out + b"\0" * (-len(out) % 4)

    def font(at_192):
        drawn = {73: (f,), 76: i, 79: l, 192: at_192}
        glyf, loca = b"", b""
        for g in range(200):
            loca += struct.pack(">I", len(glyf))
            glyf += glyph(drawn.get(g, ()))
        loca += struct.pack(">I", len(glyf))
        tables = {b"glyf": glyf, b"head": struct.pack(">IIIIHH16xhhhhHHhhh", 0x10000, 0, 0, 0x5F0F3CF5, 0, 1000, 0, 0, 1000, 1000, 0, 8, 2, 1, 0), b"hhea": struct.pack(">Ihhh24xH", 0x10000, 800, -200, 0, 1), b"hmtx": struct.pack(">Hh", 500, 0) + b"\0" * 398, b"loca": loca, b"maxp": struct.pack(">IH26x", 0x10000, 200)}
        at, rows, data = 12 + 16 * len(tables), b"", b""
        for name, table in sorted(tables.items()):
            rows += struct.pack(">4sIII", name, 0, at + len(data), len(table))
            data += table + b"\0" * (-len(table) % 4)
        return struct.pack(">IHHHH", 0x10000, len(tables), 64, 2, 32) + rows + data

    words = "\x01ow some more \x01 cent now a rule \x01 to us"
    places = [192 if c == "\x01" else ord(c) - 29 for c in words]
    widths = b" ".join(b"%d [%d]" % (ord(c) - 29, w) for c, w in wide.items()) + b" 192 [500]"
    for name, drawing, want in (
        ("fi", (f, *moved(i)), "fi"), ("fl", (f, *moved(l)), "fl"), ("in another order", (moved(i)[1], moved(i)[0], f), "fi"),
        ("one line", ((0, 0, 430, 720),), None), ("i before f", (*i, moved((f,))[0]), None), ("two bars without a dot", (f, *moved(l), *moved(l)), None),
        ("a dot elsewhere", (f, moved(i)[0], (330, 400, 430, 520)), None), ("blank", (), None),
    ):
        program = font(drawing)
        for cut in (len(program), 1500) if name == "fi" else (len(program),):
            page = stream(b"BT /F1 10 Tf 20 100 Td <%s> Tj ET" % "".join(f"{p:04x}" for p in places).encode())
            objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [0 0 400 200] >>", b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>", page,
                       b"<< /Type /Font /Subtype /Type0 /BaseFont /Some /Encoding /Identity-H /DescendantFonts [6 0 R] >>",
                       b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Some /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /CIDToGIDMap /Identity /FontDescriptor 7 0 R /W [%s] >>" % widths,
                       b"<< /Type /FontDescriptor /FontName /Some /Flags 32 /FontBBox [0 -200 1000 800] /ItalicAngle 0 /Ascent 800 /Descent -200 /CapHeight 700 /StemV 80 /FontFile2 8 0 R >>", stream(program[:cut])]
            code, out, err = run("text", write("ligature.pdf", pdf(objects)))
            check(f"a ligature by its drawing: {name}, {cut} bytes", code == 0 and out == words.replace("\x01", want if want and cut > 1500 else "(cid:192)") + "\n", (code, out, err))


def scan(name: str, texts: list[bytes], size: int, *, length: str = "said", data: bytes = b"\x81", names: bytes = b"/Subtype /Image /Width 8 /Height 8", trailer: bytes = b"", damage: bool = False) -> str:
    """A page with a picture of `size` bytes for each text. The insides of the pictures are not written, so the disk has only the rest."""
    path, n = WORK / name, len(texts)
    offsets: list[int] = []
    with open(path, "wb") as f:

        def add(body: bytes) -> None:
            offsets.append(f.tell())
            f.write(b"%d 0 obj\n%s\nendobj\n" % (len(offsets), body))

        f.write(b"%PDF-1.7\n")
        add(b"<< /Type /Catalog /Pages 2 0 R >>")
        add(b"<< /Type /Pages /Kids [%s] /Count %d /MediaBox [0 0 200 200] >>" % (b" ".join(b"%d 0 R" % (4 + 4 * i) for i in range(n)), n))
        add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        for i, text in enumerate(texts):
            add(b"<< /Type /Page /Parent 2 0 R /Contents %d 0 R /Resources << /Font << /F1 3 0 R >> /XObject << /P %d 0 R >> >> >>" % (5 + 4 * i, 6 + 4 * i))
            add(text)
            offsets.append(f.tell())
            said = {"said": b"%d" % size, "elsewhere": b"%d 0 R" % (7 + 4 * i), "short": b"%d" % (size // 2), "long": b"%d" % (size + 5000)}[length]
            f.write(b"%d 0 obj\n<< /Type /XObject %s /Length %s >>\nstream\n" % (6 + 4 * i, names, said))
            start = f.tell()
            f.write(data)
            f.seek(start + size - 1)
            f.write(b"\x82\nendstream\nendobj\n")
            add(b"%d" % size)
        start = 0 if damage else f.tell()
        f.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(offsets) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets))
        f.write(b"trailer\n<< /Size %d /Root 1 0 R %s>>\nstartxref\n%d\n%%%%EOF\n" % (len(offsets) + 1, trailer, start))
    return str(path)


def pictures_left_out() -> None:
    """A large file is read without the insides of its pictures, and nobody can tell but by the memory."""
    texts = [stream(b"BT /F1 10 Tf 20 100 Td (page %d) Tj ET /P Do" % i) for i in range(1, 4)]
    commands = (("text",), ("markdown",), ("words",), ("chars", "--json"), ("tables", "--csv"), ("info",), ("links", "--json"), ("inspect", "--json"), ("inspect", "--look"), ("text", "--jsonl"))
    large = 2_000_000
    inside = b"\x81 endstream\nendobj\n5 0 obj\n<< /Length 44 >>\nstream\nBT /F1 10 Tf 20 100 Td (not this one) Tj ET\nendstream\nendobj\n"
    ways: list[tuple[str, dict]] = [("said", {}), ("elsewhere", {"length": "elsewhere"}), ("short", {"length": "short"}), ("long", {"length": "long"}), ("damaged", {"damage": True}), ("inside", {"data": inside}),
                                    ("inside, elsewhere", {"data": inside, "length": "elsewhere"}), ("filter", {"names": b"/Subtype/Image/Width 8/Height 8/Filter[/ASCII85Decode/DCTDecode]"})]
    for name, how in ways:
        path = scan("pictures.pdf", texts, large, **how)
        # standard input is always read whole
        for command in commands:
            alone = run(*command, path)
            with open(path, "rb") as f:
                p = subprocess.run([BIN, *command, "-"], stdin=f, capture_output=True, timeout=30)
            shown = alone[1].replace("pictures.pdf", "standard input"), alone[2].replace("pictures.pdf", "standard input")
            piped = p.stdout.decode().replace("\r\n", "\n"), p.stderr.decode().replace("\r\n", "\n")
            if command[0] != "inspect" and command != ("text", "--jsonl"):
                check(f"pictures left out, {name}: {' '.join(command)}", (alone[0], *shown) == (p.returncode, *piped), (alone, p))
            else:
                check(f"pictures left out, {name}: {' '.join(command)}", alone[0] == p.returncode and len(alone[1]) > 20, (alone, p))
        check(f"the text beside pictures, {name}", run("text", path)[1].split() == "page 1 page 2 page 3".split(), run("text", path))

    # what a picture is by its names, and yet has the text of a page
    wide = b"BT /F1 10 Tf 20 100 Td (%s) Tj ET" % b" ".join(b"word%d" % i for i in range(9000))
    paged = [stream(wide), stream(wide), stream(wide.replace(b"word", b"last"), b"/Kind /Image ")]
    path = scan("paged.pdf", paged, large)
    whole = run("text", path, "--json")
    pages = [p["text"].split() for p in json.loads(whole[1])["pages"]]
    check("text in what is left out", whole[0] == 0 and [len(p) for p in pages] == [9000] * 3 and pages[2][-1] == "last8999", (whole[0], [p[-1:] for p in pages], whole[2]))
    several = [run("text", "--jsonl", "--jobs", jobs, path, path, path) for jobs in ("1", "4")]
    check("text in what is left out, some files at once", several[0] == several[1] and len(several[0][1].splitlines()) == 9, [(r[0], len(r[1]), r[2]) for r in several])

    if not WINDOWS:
        # there the memory is counted that is asked for, not what is in use
        path = scan("album.pdf", texts, 150_000_000)
        for command in (("text",), ("markdown",), ("text", "--jobs", "4", str(WORK / "pictures.pdf"))):
            code, out, err = run(*command, path, "--max-memory", "64M")
            check(f"memory without the pictures: {command[0]}", (code, err) == (0, "") and "page 3" in out, (code, out, err))
        os.remove(path)

        # the first pages wait for somebody who reads them; meanwhile the file is another one, and the last page needs what was left out
        env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
        for form in ("--json", "--jsonl"):
            for name, change in (("longer", lambda f: f.write(b"%")), ("cut", lambda f: f.truncate(3_000_000)), ("empty", lambda f: f.truncate(0)), ("the same", lambda f: None)):
                path = scan("paged.pdf", [stream(wide.replace(b"word", b"w%d" % i)) for i in range(12)] + paged[2:], 400_000)
                p = subprocess.Popen([BIN, "text", form, "--jobs", "1", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, bufsize=0)
                begun = p.stdout.read(1000)
                time.sleep(0.3)
                with open(path, "ab") as f:
                    change(f)
                out, err = p.communicate(timeout=30)
                records = json.loads(begun + out)["pages"] if form == "--json" else [json.loads(line) for line in (begun + out).splitlines()]
                if name == "the same":
                    check("a file that stays", p.returncode == 0 and len(records) == 13 and err == b"", (p.returncode, len(records), err))
                else:
                    check(f"a file that changes: {name}", p.returncode == 3 and err.count(b"error[io_error]") == 1 and b"the file changed while it was read" in err and len(records) == (12 if form == "--json" else 13), (p.returncode, len(records), err))


def named_pipes() -> None:
    """A pipe with a name is opened once: whoever writes into it gets no second reader. That holds for a damaged file as well, which is read a second time."""
    if WINDOWS:
        raise NotHere("there a pipe has no name in a folder")
    data = document([text_page(b"page %d" % i) for i in range(1, 13)])
    pipe = WORK / "once.pipe"

    def through(command: list[str], data: bytes) -> tuple[int, bytes, bytes]:
        """What a command says of a pipe that stands in the place of PIPE."""
        pipe.unlink(missing_ok=True)
        os.mkfifo(pipe)

        def feed() -> None:
            with contextlib.suppress(BrokenPipeError):
                # at once when somebody opens it, and then it is gone
                end = os.open(pipe, os.O_WRONLY)
                os.write(end, data)
                os.close(end)

        threading.Thread(target=feed, daemon=True).start()
        p = subprocess.Popen([BIN, *(str(pipe) if a == "PIPE" else a for a in command)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            out, err = p.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            p.kill()
            sys.exit(f"{command[0]} of a named pipe waits for ever")
        return p.returncode, out, err

    for command in (["text"], ["markdown"], ["info", "--json"], ["read"], ["rotate", "--by", "90", "-o", "-"]):
        for _ in range(10):
            code, out, err = through([*command, "PIPE"], data)
            check(f"{command[0]} of a named pipe", code == 0 and len(out) > 80, (code, out[:200], err))

    # a process that ends at the ceiling has read the pipe, so another one is not told to try again
    dense = b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(300_000)) + b"ET"
    code, out, err = through(["chars", "--json", "--max-memory", "64M", "PIPE", write("pipe-other.pdf", document([text_page(b"beside")]))], document([stream(zlib.compress(dense), b"/Filter /FlateDecode ")]))
    check("a named pipe at the ceiling of memory", code == 6 and b"takes more than 64 MB" in err and len(json.loads(out.splitlines()[-1])["pages"]) == 1, (code, out[-300:], err))

    secret, other, apart = write("pipe.password", b"word\n"), write("pipe-other.pdf", document([text_page(b"beside")])), WORK / "pipe-parts"
    damaged = data.replace(b"startxref", b"startxxxx")
    # sound to look at, and found out on the way: what a page draws is elsewhere than it says
    astray = re.sub(rb"(?<=\n)\d{10}(?= 00000 n \n(?:\d{10} 00000 n \n){2}trailer)", b"0000000099", data)
    for name, broken in (("damaged", damaged), ("astray", astray)):
        path = write("pipe-file.pdf", broken)
        for command in (["merge", "PIPE", other, "-o", "-"], ["merge", other, "PIPE", "-o", "-"], ["rotate", "PIPE", "--by", "90", "-o", "-"], ["pages", "PIPE", "--keep", "2-11", "-o", "-"], ["split", "PIPE", "-o", str(apart), "--force"],
                        ["compress", "PIPE", "-o", "-"], ["encrypt", "PIPE", "--password-file", secret, "-o", "-"], ["text", "PIPE", other], ["form", "PIPE"], ["pii", "PIPE"], ["images", "PIPE", "-o", str(apart), "--force"]):
            code, out, err = through(command, broken)
            again = subprocess.run([BIN, *(path if a == "PIPE" else a for a in command)], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            plain = lambda b: b.replace(str(pipe).encode(), b"NAME").replace(path.encode(), b"NAME").replace(b"once.pipe", b"pipe-file")  # noqa: E731
            # what is encrypted is another each time
            same = abs(len(out) - len(again.stdout)) < 100 if command[0] == "encrypt" else plain(out) == plain(again.stdout)
            check(f"{' '.join(command[:2])} of a {name} file from a named pipe", code == again.returncode and same and plain(err) == plain(again.stderr), (code, out[:200], err, again.returncode, again.stdout[:200], again.stderr))


def several_threads() -> None:
    """The pages of a long file are read by several threads, and what comes out is the same as with one."""
    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
    words = [b"BT /F1 %d Tf 20 180 Td (Page %d) Tj /F1 8 Tf 0 -20 Td (%s) Tj 0 -10 Td (and a second line) Tj ET" % (14 if i % 5 == 0 else 8, i, b" ".join(b"w%d" % (i * k % 97) for k in range(9))) for i in range(1, 41)]
    plain = [stream(w) for w in words]
    broken = stream(b"not a deflated stream at all", b"/Filter /FlateDecode ")
    lost = stream(b"BT /F9 8 Tf 20 100 Td (a font that is not there) Tj ET")
    files = {
        "plain": document(plain),
        "faults on some pages": document([broken if i in (3, 17, 30) else lost if i in (5, 6, 29) else c for i, c in enumerate(plain)]),
        "no table": document(plain).replace(b"startxref", b"startxxxx"),
        "bytes before the header": b"some bytes\n" + document(plain),
        "wrong lengths": document([c.replace(b"/Length ", b"/Length 9") if i % 7 == 2 else c for i, c in enumerate(plain)]),
        # found on the way: from there on the file is read by scanning
        "a wrong place": re.sub(rb"(?<=\n)\d{10}(?= 00000 n \n(?:\d{10} 00000 n \n){20}trailer)", b"0000000099", document(plain)),
        # each leads to the other, so what comes of them hangs on which was asked for first
        "a knot": document([b"<< /Length %d 0 R >>\nstream\n%s\nendstream" % (5 + 2 * (i ^ 1), w) if 10 <= i < 14 else stream(w) for i, w in enumerate(words)]),
        "more pages than words": document(plain[:8] + [stream(b"")] * 30 + plain[8:12]),
        "one large page": document(plain[:10] + [stream(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(20_000)) + b"ET")] + plain[10:]),
    }
    commands = (("text",), ("markdown",), ("text", "--json"), ("markdown", "--jsonl"), ("text", "--pages", "3,1-20,3,40"), ("markdown", "--pages", "30-40"), ("text", "--crop", "0,0,100,200"))
    for name, data in files.items():
        path = write("threads.pdf", data)
        for command in commands:
            alone = run(*command, "--jobs", "1", path)
            check(f"{name}: {' '.join(command)}", ("Page" in alone[1] or "w1" in alone[1]) and alone[0] in (0, 6), alone)
            for jobs in ("2", "4", "9"):
                got = run(*command, "--jobs", jobs, path)
                check(f"{name}, {jobs} threads: {' '.join(command)}", got == alone, [(r[0], len(r[1]), r[2]) for r in (alone, got)])
    path = scan("threads.pdf", plain, 300_000)
    for command in commands:
        alone = run(*command, "--jobs", "1", path)
        check(f"beside pictures: {' '.join(command)}", alone[0] == 0 and run(*command, "--jobs", "4", path) == alone, alone[2])

    # the limits hold for all pages together: a small file with a hundred pages of the same crowd
    crowd = zlib.compress(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(30_000)) + b"ET")
    shared = document([stream(crowd, b"/Filter /FlateDecode ")] + plain[:1] * 119)
    path = write("threads.pdf", re.sub(rb"/Contents \d+ 0 R", lambda m: b"/Contents 5 0 R".ljust(len(m[0])), shared))
    alone = subprocess.run([BIN, "text", "--jobs", "1", path], capture_output=True, timeout=60, env=env)
    several = subprocess.run([BIN, "text", "--jobs", "4", path], capture_output=True, timeout=60, env=env)
    check("a limit over all pages", (alone.returncode, alone.stdout, alone.stderr) == (several.returncode, several.stdout, several.stderr), (alone.returncode, several.returncode, alone.stderr, several.stderr))

    # the ceiling of memory: four such pages at a time reach it, and then they are read one by one
    dense = stream(zlib.compress(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(90_000)) + b"ET"), b"/Filter /FlateDecode ")
    path = write("threads.pdf", document(plain[:4] + [dense] * 8 + plain[4:8]))
    whole = subprocess.run([BIN, "text", "--jsonl", "--jobs", "1", path], capture_output=True, timeout=60, env=env)
    for mb in ("64M", "80M", "96M", "128M", "1G"):
        one, four = (subprocess.run([BIN, "text", "--jsonl", "--jobs", jobs, "--max-memory", mb, path], capture_output=True, timeout=60, env=env) for jobs in ("1", "4"))
        check(f"a ceiling of {mb}", (four.returncode, four.stdout) == (one.returncode, one.stdout) if one.returncode else four.stdout == whole.stdout, (one.returncode, len(one.stdout), four.returncode, len(four.stdout), four.stderr))

    # the reading process dies: the file is read again by one thread, and what is out is not written twice
    for form in ("--jsonl", "--json"):
        whole = subprocess.run([BIN, "text", form, "--jobs", "4", path], capture_output=True, timeout=60, env=env)
        p = subprocess.Popen([BIN, "text", form, "--jobs", "4", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, bufsize=0)
        begun = p.stdout.read(200)
        end(second_process(p.pid, 0.02))
        out, err = p.communicate(timeout=60)
        check(f"one death is made good {form}", (p.returncode, begun + out, err) == (0, whole.stdout, whole.stderr), (p.returncode, len(begun + out), len(whole.stdout), err[-300:]))

    # a reader that leaves
    path = write("threads.pdf", document([stream(w * 40) for w in words] * 10))
    p = subprocess.Popen([BIN, "text", "--jobs", "4", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    p.stdout.read(10)
    p.stdout.close()
    check("a reader that leaves", (p.wait(timeout=30), p.stderr.read()) == (0, b""), "pipe")


def read_once() -> None:
    """What gives its bytes only once, under whatever name, is read as the file itself is, also where threads would have to give up."""
    if WINDOWS:
        raise NotHere("there a pipe has no name in a folder")
    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
    plain = [stream(b"BT /F1 9 Tf 20 180 Td (Page %d) Tj 0 -20 Td (%s) Tj ET" % (i, b" ".join(b"w%d" % (i * k % 97) for k in range(9)))) for i in range(1, 41)]
    crowd = stream(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(25_000)) + b"ET")
    files = {
        "plain": document(plain),
        "a wrong place": re.sub(rb"(?<=\n)\d{10}(?= 00000 n \n(?:\d{10} 00000 n \n){20}trailer)", b"0000000099", document(plain)),
        # one thread's share of a page's limits is not enough for it
        "one crowded page": document(plain[:30] + [crowd] + plain[30:]),
    }
    path, pipe = WORK / "once.pdf", WORK / "once.pipe"
    pipe.unlink(missing_ok=True)
    os.mkfifo(pipe)

    def fed(command: list[str], name: str, data: bytes, how: str) -> tuple[int, bytes, bytes]:
        if how == "a file as standard input":
            with open(path, "rb") as f:
                p = subprocess.run([*command, name], stdin=f, capture_output=True, timeout=30, env=env)
            return p.returncode, p.stdout, p.stderr
        ends = os.pipe()
        # a named pipe is opened by whoever reads it; the others are there already
        p = subprocess.Popen([*command, name.replace("N", str(ends[0]))], stdin=ends[0], pass_fds=[ends[0]], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        os.close(ends[0])

        def feed() -> None:
            try:
                with open(pipe if how == "a named pipe" else ends[1], "wb") as f:
                    f.write(data)
            except BrokenPipeError:
                pass

        writer = threading.Thread(target=feed, daemon=True)
        writer.start()
        try:
            out, err = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            sys.exit(f"{how}: it waits for ever")
        if how == "a named pipe":
            os.close(ends[1])
        return p.returncode, out, err

    ways = {"-": "standard input", "/dev/stdin": "standard input by its name", "/dev/fd/N": "a pipe of the shell", str(pipe): "a named pipe"}
    for title, data in files.items():
        path.write_bytes(data)
        for command in (["text"], ["markdown"], ["text", "--json"]):
            wanted = subprocess.run([BIN, *command, "--jobs", "1", str(path)], capture_output=True, timeout=30, env=env)
            check(f"{title}: {' '.join(command)}", wanted.returncode == 0 and wanted.stdout.count(b"Page") == 40, (wanted.returncode, wanted.stderr))
            for jobs in ([], ["--jobs", "4"]):
                for name, how in [*ways.items(), ("-", "a file as standard input"), ("/dev/stdin", "a file as standard input")]:
                    got = fed([BIN, *command, *jobs], name, data, how)
                    check(f"{title}, {how} {name}: {' '.join(command + jobs)}", got == (wanted.returncode, wanted.stdout, wanted.stderr), (got[0], len(got[1]), len(wanted.stdout), got[2]))


def shuffled() -> None:
    """A page with thousands of letters is read the same in whatever order they were drawn: long lists are sorted in another way than short ones."""
    for lines, columns in ((20, 10), (190, 10), (190, 30)):
        size = 1 if columns == 30 else 2
        words = [(4 + 190 // columns * c, 197 - y - 0.25 * (c % 2), b"%c%03d" % (97 + (y * 7 + c) % 26, (y * 31 + c * 17) % 1000)) for y in range(lines) for c in range(columns)]
        # some of them once more, a little beside themselves
        words += [(x + 0.1, y, t) for x, y, t in words[::50]]
        page = lambda order: document([stream(b"BT /F1 %d Tf " % size + b"".join(b"1 0 0 1 %.2f %.2f Tm (%s) Tj " % w for w in order) + b"ET")])
        mixed = sorted(words, key=lambda w: hashlib.md5(repr(w).encode()).digest())
        # of a word and its copy the one that was drawn first stays, so their places may differ by that little
        for command in (("text",), ("markdown",)):
            straight, other = run(*command, write("shuffled.pdf", page(words))), run(*command, write("shuffled.pdf", page(mixed)))
            check(f"{len(words)} words in another order: {command[0]}", straight == other and straight[0] == 0 and b"%s" % words[-1][2] in straight[1].encode(), (straight[1][:200], other[1][:200]))
        got = run("text", write("shuffled.pdf", page(mixed)))[1].split()
        check(f"{len(words)} words, each once", len(got) == lines * columns, len(got))


def capitals() -> None:
    """Text typed small and set in capitals, in a font whose table of characters stands behind more than a share of the memory lets be read: with
    several threads, and with several files in one run, it is read as with all of it."""

    def made(size: int) -> bytes:
        table = struct.pack(">HHHHL", 0, 1, 3, 1, 12) + struct.pack(">7H", 4, 32, 0, 4, 4, 1, 0) + struct.pack(">9H", 0x5A, 0xFFFF, 0, 0x41, 0xFFFF, (1 - 0x41) & 0xFFFF, 1, 0, 0)
        table += bytes(-len(table) % 4)
        head = struct.pack(">LHHHH", 0x10000, 2, 0, 0, 0) + struct.pack(">4sLLL", b"cmap", 0, 44 + size, len(table)) + struct.pack(">4sLLL", b"glyf", 0, 44, size)
        program = zlib.compress(head + bytes(size) + table, 9)
        text = b"begincmap 1 begincodespacerange <00> <ff> endcodespacerange 1 beginbfrange <41> <5a> <0061> endbfrange endcmap"
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Count 12 /MediaBox [0 0 600 800] /Kids [%s] >>" % b" ".join(b"%d 0 R" % (7 + 2 * i) for i in range(12)),
            stream(program, b"/Filter /FlateDecode /Length1 %d " % (44 + size + len(table))),
            b"<< /Type /FontDescriptor /FontName /ABCDEF+Big /Flags 32 /FontFile2 3 0 R /ItalicAngle 0 /Ascent 800 /Descent -200 /FontBBox [0 0 1000 1000] >>",
            stream(text),
            b"<< /Type /Font /Subtype /TrueType /BaseFont /ABCDEF+Big /Encoding /WinAnsiEncoding /FirstChar 65 /LastChar 90 /Widths [%s] /FontDescriptor 4 0 R /ToUnicode 5 0 R >>" % (b"600 " * 26),
        ]
        for i in range(12):
            objects.append(b"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 6 0 R >> >> /Contents %d 0 R >>" % (8 + 2 * i))
            objects.append(stream(b"BT /F1 14 Tf 50 700 Td (HEADING) Tj 0 -30 Td (SECOND) Tj ET %% %d" % i))
        return pdf(objects)

    other = write("light-1.pdf", document([text_page(b"first")]))
    for size in (10_000_000, 20_000_000):
        path = write("capitals.pdf", made(size))
        for command in ("text", "markdown"):
            for files in ([path], [path, other], [other, path, other]):
                alone = run(command, "--jobs", "1", *files)
                check(f"capitals, {size} bytes, {command} of {len(files)}", alone[0] == 0 and alone[1].count("HEADING") == 12 and "heading" not in alone[1], (alone[0], alone[1][:200], alone[2]))
                for jobs in ("2", "4", "16"):
                    got = run(command, "--jobs", jobs, *files)
                    check(f"capitals, {size} bytes, {command} of {len(files)} with {jobs} jobs", got == alone, (got[0], got[1][:200], got[2]))


def crowded() -> None:
    """A page so crowded that not all strings near one are looked at reads the same with any number of threads, alone or with the others, and each time. Its
    fonts are met in another order then."""
    faces = (b"Helvetica", b"Times-Roman", b"Courier", b"Helvetica-Bold", b"Times-Bold", b"Times-Italic")
    resources = b"/Resources << /Font << %s >> >>" % b" ".join(b"/F%d %d 0 R" % (i, 3 + i) for i in range(len(faces)))

    def page(r: random.Random) -> bytes:
        fonts, out = r.sample(range(len(faces)), 4), []
        for _ in range(4000):
            word, x, y = bytes(r.choice(b"345 7") for _ in range(r.randrange(1, 9))), r.uniform(0, 60), r.uniform(0, 60)
            out.append(b"/F%d 9 Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj " % (r.choice(fonts), x, y, word))
            # and some of them again, a little beside
            while r.random() < 0.3:
                out.append(b"1 0 0 1 %.2f %.2f Tm (%s) Tj " % (x + r.uniform(-0.3, 0.3), y + r.uniform(-0.3, 0.3), word))
        return stream(zlib.compress(b"BT " + b"".join(out) + b"ET"), b"/Filter /FlateDecode ")

    r, n = random.Random(4), 9
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Count %d /MediaBox [0 0 200 200] /Kids [%s] >>" % (n, b" ".join(b"%d 0 R" % (3 + len(faces) + 2 * i) for i in range(n)))]
    objects += [b"<< /Type /Font /Subtype /Type1 /BaseFont /%s >>" % f for f in faces]
    for i in range(n):
        objects += [b"<< /Type /Page /Parent 2 0 R /Contents %d 0 R %s >>" % (len(objects) + 2, resources), page(r)]
    path = write("crowded.pdf", pdf(objects))
    for command in ("text", "markdown"):
        alone = run(command, "--jobs", "1", path)
        check(f"crowded pages: {command}", alone[0] == 0 and len(alone[1]) > 100_000, (alone[0], len(alone[1]), alone[2]))
        for jobs in ("1", "2", "3", "2", "3"):
            check(f"crowded pages: {command} with {jobs} jobs", run(command, "--jobs", jobs, path) == alone)
    whole = [json.loads(line)["result"] for line in run("text", "--jsonl", "--jobs", "1", path)[1].splitlines()]
    for i in range(n):
        check(f"crowded pages: page {i + 1} alone", json.loads(run("text", "--jsonl", "--pages", str(i + 1), path)[1])["result"] == whole[i])


def far_index() -> None:
    """Bytes before the header are told whether the file is read alone or beside others, though its cross-reference stream is larger than a share of the memory."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [0 0 200 200] >>", b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>", text_page(b"words"), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    body, places = bytearray(b"%PDF-1.7\n"), [0]
    for number, one in enumerate(objects, 1):
        places.append(len(body))
        body += b"%d 0 obj\n%s\nendobj\n" % (number, one)
    # behind its rows there is nothing but zeros
    places.append(len(body))
    packed = zlib.compress(b"".join(bytes([p > 0]) + p.to_bytes(4, "big") + b"\0" for p in places) + bytes(10_000_000), 9)
    body += b"6 0 obj\n<< /Type /XRef /Size 7 /W [1 4 1] /Root 1 0 R /Filter /FlateDecode /Length %d >>\nstream\n%s\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n" % (len(packed), packed, places[-1])
    path, other = write("far-index.pdf", b"\n" * 11 + bytes(body)), write("light-1.pdf", document([text_page(b"first")]))
    for files in ([path], [path, other], [other, path, other]):
        for jobs in ("1", "2", "4"):
            code, out, err = run("text", "--jobs", jobs, *files)
            check(f"11 bytes before the header, {len(files)} files with {jobs} jobs", code == 0 and "words" in out and err.count("11 bytes stand before the header") == 1, (code, out, err))


def drawn_cells() -> None:
    """A table with cells drawn as outlines keeps its lines, however many points of curves stand on its page: what no longer fits is said, and with a share of
    the memory the file is read again."""
    cells = b"".join(b"%d %d m %d %d l %d %d l %d %d l %d %d l h S " % (x, y, x + 25, y, x + 50, y, x + 50, y + 20, x, y + 20) for x in (20, 70, 120) for y in (100, 120, 140))
    words = b"BT /F1 9 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%s) Tj " % (23 + 50 * c, 146 - 20 * r, w) for r, row in enumerate([(b"Name", b"Town", b"Sum"), (b"Ada", b"Oslo", b"12"), (b"Bob", b"Bergen", b"79")]) for c, w in enumerate(row)) + b"ET"

    def outlines(points: int, each: int) -> bytes:
        return (b"20 20 m " + b"21 22 l 23 20 l " * (each // 2) + b"S ") * (points // each)

    def made(points: int) -> bytes:
        # ever smaller ones, so that the list is full to the last when the table comes
        full = outlines(points, 5000) + outlines(20_000, 500) + b"20 20 m 21 22 l 23 20 l 24 24 l S " * 400
        return document([stream(zlib.compress(full + cells + words), b"/Filter /FlateDecode "), stream(cells + words)])

    other = write("light-1.pdf", document([text_page(b"first")]))
    wanted = [[["Name", "Town", "Sum"], ["Ada", "Oslo", "12"], ["Bob", "Bergen", "79"]]]
    for points in (1000, 215_000, 900_000):
        path = write("cells.pdf", made(points))
        for command in (("tables", "--jsonl"), ("markdown",)):
            alone = run(*command, "--jobs", "1", path, other)
            if command[0] == "tables":
                records = [json.loads(line) for line in alone[1].splitlines()]
                rows = [[t["rows"] if isinstance(t, dict) and "rows" in t else t for t in r["result"]] for r in records[:2]]
                check(f"a table beside {points} points", alone[0] == 0 and rows == [wanted, wanted], (alone[0], rows, alone[2]))
            else:
                check(f"a table beside {points} points in Markdown", alone[0] == 0 and alone[1].count("| Ada | Oslo | 12 |") == 2, alone)
            for jobs in ("2", "4", "16"):
                got = run(*command, "--jobs", jobs, path, other)
                check(f"a table beside {points} points, {command[0]} with {jobs} jobs", got == alone, (got[0], got[1][:300], got[2]))
    # beside so many points a table of plain lines with curves in its cells is a figure or none, as it is without them
    grid = b"".join(b"20 %d m 170 %d l S " % (y, y) for y in (100, 120, 140, 160)) + b"".join(b"%d 100 m %d 160 l S " % (x, x) for x in (20, 70, 120, 170))
    curves = b"".join(b"%d %d m %d %d %d %d %d %d c S " % (x + 5, y + 3, x + 15, y + 17, x + 30, y + 2, x + 45, y + 16) for x in (20, 70, 120) for y in (100, 120, 140))
    full = b"20 20 m " + b"21 22 l 23 20 l " * 2500 + b"S "
    for name, drawn in (("curves", grid + curves + words), ("no curves", grid + words)):
        path = write("cells.pdf", document([stream(zlib.compress(full * 42 + drawn), b"/Filter /FlateDecode "), stream(drawn)]))
        for command in (("tables", "--jsonl"), ("markdown",), ("text",)):
            alone = run(*command, "--jobs", "1", path, other)
            check(f"a grid with {name}: {command[0]}", alone[0] == 0 and "Bergen" in alone[1] if command[0] != "tables" else alone[0] == 0, alone)
            for jobs in ("2", "4"):
                check(f"a grid with {name}, {command[0]} with {jobs} jobs", run(*command, "--jobs", jobs, path, other) == alone, alone)
    code, out, err = run("tables", "--jsonl", write("cells.pdf", made(2_000_000)))
    check("more points than are kept", code == 6 and "limit_exceeded" in err and "Bergen" in out.splitlines()[1], (code, out[:300], err))


def leaders() -> None:
    """A row of dots in another slant does not change where the words before it end."""
    for dots in (5, 20, 48, 90):
        for slant in (0, 0.21, 0.35):
            page = stream(b"BT /F1 6 Tf 10 100 Td (1.2 Foundations and walls) Tj ET BT /F1 5 Tf 1 0 %g 1 80 100 Tm (%s) Tj ET" % (slant, b"." * dots))
            code, out, err = run("text", write("dots.pdf", document([page])))
            check(f"{dots} dots, slant {slant}", code == 0 and re.fullmatch(r"1\.2 Foundations and walls ?\.+\n", out) is not None, (code, out[:200], err))


def bullets() -> None:
    """A list stays a list whichever dash or mark stands before its items, and is no table."""
    items = ("Capex +10%;", "Opex +10%;", "Non-aeronautical revenues -10%;", "Indexation +1%; and", "Full private sector contribution.")
    for sign in "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212\u2022\u2023\u2043\u25aa\u25ab\u25a0\u25a1\u25cf\u25cb\u25e6\u25c6\u25c7\u25fc\u25fe\u27a2\u27a4\u25ba\u00b7\u2219\u22c5":
        page = b"BT /F1 9 Tf 10 185 Td (These tests have been run for each of the schemes:) Tj ET "
        for k, item in enumerate(items):
            page += b"BT /F2 9 Tf 15 %d Td (A) Tj ET BT /F1 9 Tf 30 %d Td (%s) Tj ET " % (165 - 14 * k, 165 - 14 * k, item.encode())
        name = b"begincmap 1 begincodespacerange <00> <ff> endcodespacerange 1 beginbfchar <41> <%04x> endbfchar endcmap" % ord(sign)
        file = pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [4 0 R] /Count 1 /MediaBox [0 0 250 200] >>", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
                    b"<< /Type /Page /Parent 2 0 R /Contents 5 0 R /Resources << /Font << /F1 3 0 R /F2 6 0 R >> >> >>", stream(page), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 7 0 R >>", stream(name)], b"")
        code, out, err = run("markdown", write("bullets.pdf", file))
        # a formula that goes on with a minus sign is no list, and keeps it
        if sign == "\u2212":
            for formula in ("log(x) (5.11)", "G(0) + b", "2x + 1 = 0", "(a - b)"):
                page2 = stream(b"BT /F1 9 Tf 10 185 Td (These tests have been run for each of the schemes:) Tj ET BT /F2 9 Tf 40 160 Td (A) Tj /F1 9 Tf 9 0 Td (%s) Tj ET" % formula.replace("(", "\\(").replace(")", "\\)").encode())
                _, text, _ = run("markdown", write("minus.pdf", file.replace(stream(page), page2)))
                check(f"a formula with a minus sign, {formula}", "\u2212 " in text and "\n- " not in text, text)
        # the mark by itself, or with a blank or one letter behind it
        for rest in ("", " ", " x", "  "):
            alone = stream(b"BT /F1 9 Tf 10 185 Td (These tests have been run for each of the schemes:) Tj ET BT /F2 9 Tf 40 160 Td (A) Tj /F1 9 Tf (%s) Tj ET BT /F1 9 Tf 10 130 Td (after) Tj ET" % rest.encode())
            code2, text, err2 = run("markdown", write("alone.pdf", file.replace(stream(page), alone)))
            check(f"{sign!a} alone, {rest!r}", code2 == 0 and "after" in text, (code2, text, err2))
        check(f"a list with {sign!a}", code == 0 and [x for x in out.splitlines() if x.startswith("- ")] == [f"- {t}" for t in items] and "|" not in out, (code, out, err))


def slanted() -> None:
    """Labels turned by any angle, as on the plan of a building that does not stand square on the sheet, read as lines of their own."""
    labels = ("Bedroom 12.50 sqm", "Kitchen 8.20 sqm")
    for turn in range(0, 360, 5):
        cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        for size in (3, 14):
            for apart in (1.3, 4):
                lines = []
                for k, t in enumerate(labels):
                    along, below = -4.3 * size, (k - 0.5) * apart * size
                    lines.append(b"BT /F1 %g Tf %.5f %.5f %.5f %.5f %.3f %.3f Tm (%s) Tj ET " % (size, cos, sin, -sin, cos, 100 + along * cos + below * sin, 100 + along * sin - below * cos, t.encode()))
                name = write("slanted.pdf", document([stream(b"".join(lines))]))
                code, out, err = run("text", name)
                check(f"text turned by {turn}, {size} pt, {apart:g} apart", code == 0 and [x for x in out.split("\n") if x] == list(labels), (code, out, err))
                code, out, err = run("markdown", name)
                check(f"Markdown turned by {turn}, {size} pt, {apart:g} apart", code == 0 and all(t in out for t in labels), (code, out, err))
                code, out, err = run("words", name)
                check(f"words turned by {turn}, {size} pt, {apart:g} apart", code == 0 and [x.split("\t")[-1] for x in out.strip().split("\n")] == " ".join(labels).split(), (code, out, err))
        # letter by letter, without the blanks
        wide = {"B": 0.667, "r": 0.333, "m": 0.833, " ": 0.278, ".": 0.278, "s": 0.5}
        at, letters = -55.0, b""
        for c in labels[0]:
            if c != " ":
                letters += b"BT /F1 14 Tf %.5f %.5f %.5f %.5f %.3f %.3f Tm (%s) Tj ET " % (cos, sin, -sin, cos, 100 + at * cos, 100 + at * sin, c.encode())
            at += 14 * wide.get(c, 0.556)
        code, out, err = run("text", write("slanted.pdf", document([stream(letters)])))
        check(f"letters turned by {turn}", code == 0 and out == labels[0] + "\n", (code, out, err))


def bent() -> None:
    """Lettering in perspective, whose line climbs while its stems stay upright, and names along a curve, letter by letter."""
    for turn in (-60, -45, -30, -15, 15, 30, 45, 60):
        cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        page = b"BT /F1 12 Tf %.5f %.5f 0 1 %.2f %.2f Tm (Ethernet Data Cable) Tj ET" % (cos, sin, 100 - 50 * cos, 100 - 50 * sin)
        name = write("stems.pdf", document([stream(page)]))
        code, out, err = run("text", name)
        check(f"in perspective at {turn}", code == 0 and out == "Ethernet Data Cable\n", (code, out, err))
        code, out, err = run("markdown", name)
        check(f"in perspective at {turn}, Markdown", code == 0 and "Ethernet Data Cable" in out, (code, out, err))
    wide = {"N": 0.722, "o": 0.556, "r": 0.333, "t": 0.278, "h": 0.556, "F": 0.611, "k": 0.5, " ": 0.278, "R": 0.722, "i": 0.222, "v": 0.5, "e": 0.556}
    name = "North Fork River"
    for radius in (40, 60, 120, 400):
        for begin in (0, 45, 90, 160, 250):
            for apart in (0, 0.3):
                for blanks in (True, False):
                    # letters set that far apart and without blanks do not say where a word ends, on a straight line neither
                    if apart and not blanks:
                        continue
                    for way in (1, -1):
                        at, page = -4.0 * (1 + apart), b""
                        for c in name:
                            half = 5 * wide[c]
                            angle = math.radians(begin) - way * (at * 10 + half) / radius
                            # the middle of the foot of the letter lies on the circle
                            x, y = 100 + radius * (math.cos(angle + way * math.pi / 2) - math.cos(math.radians(begin) + way * math.pi / 2)), 100 + radius * (math.sin(angle + way * math.pi / 2) - math.sin(math.radians(begin) + way * math.pi / 2))
                            if c != " " or blanks:
                                page += b"BT /F1 10 Tf %.5f %.5f %.5f %.5f %.3f %.3f Tm (%s) Tj ET " % (math.cos(angle), math.sin(angle), -math.sin(angle), math.cos(angle), x - half * math.cos(angle), y - half * math.sin(angle), c.encode())
                            at += wide[c] + apart
                        code, out, err = run("text", write("curve.pdf", document([stream(page)])))
                        check(f"on a circle of {radius}, from {begin}, {apart} apart, {blanks}, {way}", code == 0 and out == name + "\n", (code, out, err))


def stamped() -> None:
    """A slanted stamp over a table that says the same in a cell, and a formula whose signs stand at three heights."""
    lines = b"".join(b"%d %d m %d %d l S " % l for l in ((20, 60, 180, 60), (20, 80, 180, 80), (20, 100, 180, 100), (20, 120, 180, 120), (20, 60, 20, 120), (100, 60, 100, 120), (180, 60, 180, 120)))
    cells = b"".join(b"BT /F1 8 Tf %d %d Td (%s) Tj ET " % c for c in ((24, 106, b"Bill"), (104, 106, b"State"), (24, 86, b"One"), (104, 86, b"Paid in full"), (24, 66, b"Two"), (104, 66, b"Open")))
    code, out, err = run("markdown", write("stamp.pdf", document([stream(lines + cells + b"BT /F1 30 Tf 0.7071 0.7071 -0.7071 0.7071 60 40 Tm (Paid in full) Tj ET")])))
    check("a stamp over a table", code == 0 and out.count("Paid in full") == 2, (code, out, err))
    code, out, err = run("markdown", write("formula.pdf", document([stream(b"BT /F1 10 Tf 20 100 Td (a) Tj 0 3 Td 7 0 Td (b) Tj 7 3 Td (c) Tj ET BT /F1 10 Tf 60 100 Td (and so on to the end) Tj ET")])))
    check("signs that climb are no slanted line", code == 0 and "and so on to the end" in out, (code, out, err))


def faults() -> None:
    """A process that dies while it reads takes nothing of the other files with it, and what is out is not written twice."""
    crowd = stream(zlib.compress(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(120_000)) + b"ET"), b"/Filter /FlateDecode ")
    slow = write("slow.pdf", document([text_page(b"before")] + [crowd] * 6 + [text_page(b"after")]))
    first, last = write("light-1.pdf", document([text_page(b"first")])), write("light-2.pdf", document([text_page(b"last")]))
    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
    for form in (["--jsonl"], ["--json"], []):
        for jobs in ("1", "4"):
            command = [BIN, "text", *form, "--jobs", jobs, first, slow, last]
            whole = subprocess.run(command, capture_output=True, timeout=60, env=env)
            check(f"slow file {form} {jobs}", whole.returncode == 0, whole.stderr)
            for times in (1, 5):
                p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
                killed = 0
                with concurrent.futures.ThreadPoolExecutor(1) as pool:
                    got = pool.submit(p.communicate, None, 60)
                    while killed < times:
                        pid = second_process(p.pid, 0.1)
                        if pid is None:
                            break
                        try:
                            end(pid, by_fault=killed % 2 == 1)
                        except ProcessLookupError:
                            break
                        killed += 1
                        while processes().get(pid, (0, False, 0))[:2] == (p.pid, True) and p.poll() is None:
                            time.sleep(0.001)
                    out, err = got.result()
                check(f"killed {form} {jobs} {times}", killed >= 1, killed)
                if times == 1 and jobs == "4":
                    # among others it is tried again
                    check(f"one death is made good {form}", p.returncode == 0 and out == whole.stdout and err == whole.stderr, (p.returncode, len(out), len(whole.stdout), err))
                else:
                    check(f"a file that kills is given up {form} {jobs}", p.returncode == 7 and err.count(b"internal_error") == 1, (p.returncode, err))
                    check(f"the others are whole {form} {jobs}", b"first" in out and b"last" in out and out.count(b"before") <= 1, out[:300])
                    if form == ["--jsonl"]:
                        records = [json.loads(line) for line in out.splitlines()]
                        pages = [(r["file"], r["page"]) for r in records]
                        check(f"each page once {jobs}", len(set(pages)) == len(pages) and [r["file"] for r in records if r["error"]] == [slow], pages)
                    if form == ["--json"]:
                        check(f"valid JSON {jobs}", [json.loads(line)["file"] for line in out.splitlines()] == [first, slow, last], out[:300])
    # when the first process is gone nobody waits for the second
    p = subprocess.Popen([BIN, "text", slow], stdout=subprocess.DEVNULL, env=env)
    pid = second_process(p.pid, 0.05)
    p.kill()
    p.wait()
    for _ in range(2000):
        if not processes().get(pid, (0, False, 0))[1]:
            break
        time.sleep(0.01)
    else:
        check("the second process ends with the first", False, pid)


def abandoned() -> None:
    """Whoever waits for the program may go in many ways; both processes end then, also in the middle of a long computation."""
    words = lambda n: stream(zlib.compress(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(n)) + b"ET"), b"/Filter /FlateDecode ")
    # neither writes anything before all of it is read
    long = write("abandoned.pdf", document([words(200_000)] * 60))
    fields = 4000
    kids = b" ".join(b"%d 0 R" % (5 + i) for i in range(fields))
    form = write("abandoned-form.pdf", pdf([b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [%s] /DA (/Helv 0 Tf 0 g) >> >>" % kids, b"<< /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [0 0 200 200] >>",
                                            b"<< /Type /Page /Parent 2 0 R /Annots [%s] >>" % kids, b"<< >>"]
                                           + [b"<< /FT /Tx /T (f%d) /Type /Annot /Subtype /Widget /Rect [1 1 9 9] /P 3 0 R >>" % i for i in range(fields)]))
    commands = {"read": ["read", long, "--find", "nowhere"], "merge": ["merge", *[long, form] * 150, "-o", "-"], "text": ["text", "--layout", "--jobs", "1", long]}
    # a program between, as `time` and shells are, is all that gets the signal
    between = [sys.executable, "-c", "import subprocess, sys; subprocess.call(sys.argv[1:])"]
    ways = {
        "a request": lambda p, first, second: end_softly(first), "a kill": lambda p, first, second: end(first),
        "a request to the second": lambda p, first, second: end_softly(second), "a closed pipe": lambda p, first, second: p.stdout.close(),
        "a kill of the program between": lambda p, first, second: (end(p.pid), p.stdout.close()),
    }
    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
    slowest = 0.0
    for name, command in commands.items():
        for way, stop in ways.items():
            p = subprocess.Popen([*(between if "between" in way else []), BIN, *command], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
            first = p.pid
            for _ in range(2000):
                now = processes()
                if "between" not in way:
                    break
                first = next((pid for pid, (parent, _, _) in now.items() if parent == p.pid), 0)
                if first:
                    break
                time.sleep(0.002)
            second = second_process(first, 0.05)
            check(f"{name} is still at work, {way}", second is not None, (first, processes().get(first)))
            before = processes()
            stop(p, first, second)
            if not p.stdout.closed:
                # on a busy computer the first pages are out by then, and the first process may wait for whoever reads them
                threading.Thread(target=p.stdout.read, daemon=True).start()
            began = time.time()
            runs = lambda pid: processes().get(pid, (0, False, 0))[1]
            # On a busy computer they may wait long for their turn. What counts is that they do not go on working: the work
            # that is left would take them several seconds of the processor.
            worked = 0.0
            while worked < 1.5 and time.time() - began < 60:
                now = processes()
                still = [pid for pid in (first, second) if now.get(pid, (0, False, 0))[1]]
                if not still:
                    break
                worked = sum(now[pid][2] - before.get(pid, (0, False, 0.0))[2] for pid in still)
                time.sleep(0.005)
            took = time.time() - began
            slowest = max(slowest, took)
            left = [pid for pid in (first, second) if runs(pid)]
            for pid in left:
                end(pid)
            p.wait(10)
            if not p.stdout.closed:
                p.stdout.close()
            check(f"{name} ends after {way}", not left, (left, took, worked))
    # what goes to a file is wanted, whoever listens to what is said about it
    out = WORK / "unheard.pdf"
    out.unlink(missing_ok=True)
    p = subprocess.Popen([BIN, "merge", *[long] * 40, "-o", str(out)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    p.stdout.close()
    p.wait(60)
    check("a file is made though nobody listens", out.exists(), p.returncode)
    print(f"abandoned: the slowest took {slowest:.2f} s to end")


def unreadable(folder: pathlib.Path) -> None:
    """Why a file cannot be read, with its name, and what to try as a plain line."""
    (folder / "closed.pdf").write_bytes(b"%PDF-1.4")
    links = may_link(folder)
    if links:
        (folder / "link.pdf").symlink_to("nowhere.pdf")
    (folder / "shut").mkdir()
    for name in ("closed.pdf", "shut"):
        if WINDOWS:
            subprocess.run(["icacls", str(folder / name), "/deny", "*S-1-1-0:(RD)"], check=True, capture_output=True)
        else:
            (folder / name).chmod(0)

    def told(*args: str) -> tuple[int, str]:
        p = subprocess.run([BIN, *args], capture_output=True, text=True, cwd=folder)
        return p.returncode, p.stderr

    start = "pdfblood: error[io_error]: "
    look = 'dir "."' if WINDOWS else "ls -la ."
    kept = ", or another program keeps it open" if WINDOWS else ""
    code, err = told("read", "archivo.pdf")
    check("no such file", (code, err) == (3, start + 'no such file "archivo.pdf" in this folder\ntry: ' + look + "\n"), (code, err))
    # Windows does not say which part of a path is wrong
    part = "" if WINDOWS else ": a part of its path is no directory"
    for name, why in (("a b.pdf", 'no such file "a b.pdf" in this folder'), ("sub/a.pdf", 'no such file "sub/a.pdf"'), ("closed.pdf/a.pdf", 'no such file "closed.pdf/a.pdf"' + part),
                      ("link.pdf", 'the link "link.pdf" leads to a file that does not exist')):
        if name == "link.pdf" and not links:
            continue
        check(f"why not {name}", told("text", name) == (3, f"{start}{why}\n"), told("text", name))
    # several files: the name stands before the reason
    check("no such file among others", told("text", "archivo.pdf", "otro.pdf") == (3, f"{start}archivo.pdf: no such file in this folder\n{start}otro.pdf: no such file in this folder\n"), told("text", "archivo.pdf", "otro.pdf"))
    code, err = told("read", ".")
    check("a directory", code == 2 and "read takes one file, not a directory\nnext: pdfblood inspect .\n" in err and "<" not in err, (code, err))
    # root may read everything
    if WINDOWS or os.geteuid() != 0:
        code, err = told("read", "closed.pdf")
        check("no permission", (code, err) == (3, start + 'no permission to read the file "closed.pdf"' + f"{kept}\ntry: {look}\n"), (code, err))
        code, err = told("text", "shut")
        check("closed directory", code == 3 and "shut: no permission to read the directory" in err, (code, err))


def two_pages() -> str:
    return write("two.pdf", document([text_page(b"first page"), text_page(b"second page")]))


def commands() -> None:
    """What each command prints, and its settings."""
    two = two_pages()
    check("text", run("text", two) == (0, "first page\n\x0csecond page\n", ""), run("text", two))
    code, out, _ = run("text", two, "--pages", "2", "--json")
    check("text json", code == 0 and json.loads(out) == {"pages": [{"page": 2, "text": "second page"}]}, out)
    code, out, _ = run("words", two, "--pages=1", "--json")
    words = json.loads(out)["pages"][0]["words"]
    check("words json", [w["text"] for w in words] == ["first", "page"] and words[0]["x0"] == 20.0, words)
    code, out, _ = run("words", two, "--pages", "1")
    check("words tsv", code == 0 and out.startswith("1\t20.0\t") and out.splitlines()[0].endswith("\tfirst"), out)
    code, out, _ = run("info", two, "--json")
    info = json.loads(out)
    check("info", info["page_count"] == 2 and info["pages"][0] == {"page": 1, "width": 200.0, "height": 200.0, "rotation": 0, "has_text": True}, info)

    grid = write("grid.pdf", document([GRID]))
    code, out, _ = run("tables", grid, "--json")
    check("tables json", json.loads(out)["pages"][0]["tables"] == [[['a, "b"', "c"], ["d", ""]]], out)
    split = write("split.html", b"<title>t</title><table border=1><tr><th>a<th>b<tr><td>Oak<td>1,234.50<tr><td>Elm<td>7.10</table>")
    run("from-html", split, "-o", str(WORK / "split.pdf"), "--force")
    code, out, err = run("tables", str(WORK / "split.pdf"), "--csv")
    check("a figure with a comma is told of", code == 0 and '"1,234.50"' in out and "note: page 1: figures with a comma" in err and "CSV reader" in err, (out, err))
    check("and not without --csv", "comma" not in run("tables", str(WORK / "split.pdf"))[2] + run("tables", str(WORK / "split.pdf"), "--json")[2])
    code, out, _ = run("tables", grid, "--csv")
    check("tables csv", (code, out) == (0, '"a, ""b""",c\nd,\n'), out)
    # a row is a line, though a cell has several
    several = write("cell-lines.pdf", document([stream(b"0.5 w 10 20 m 190 20 l S 10 50 m 190 50 l S 10 90 m 190 90 l S 10 20 m 10 90 l S 100 20 m 100 90 l S 190 20 m 190 90 l S "
                                                       b"BT /F1 10 Tf 15 75 Td (two) Tj 0 -12 Td (lines) Tj 90 12 Td (b) Tj -90 -40 Td (c) Tj 90 0 Td (d) Tj ET")]))
    kept = '"two\nlines",b\nc,d\n'
    for more, want in (([], "two lines,b\nc,d\n"), (["--compat", "csv-lines"], kept), (["--compat", "pdfplumber"], kept)):
        code, out, err = run("tables", several, "--csv", "--strategy", "lines", *more)
        check(f"line breaks in CSV {more}", (code, out) == (0, want), (out, err))
    code, out, _ = run("tables", several, "--json")
    check("line breaks in JSON", json.loads(out)["pages"][0]["tables"][0][0][0] == "two\nlines", out)
    code, out, _ = run("tables", grid)
    check("tables plain", out == '# page 1 table 1\na, "b" | c\nd | \n', out)
    code, out, _ = run("tables", grid, "--strategy", "text", "--json")
    check("tables text strategy", code == 0 and "tables" in json.loads(out)["pages"][0], out)

    # settings and crop, under pdfplumber's names
    code, out, _ = run("words", two, "--pages", "1", "--set", "x_tolerance=10", "--json")
    check("x_tolerance", [w["text"] for w in json.loads(out)["pages"][0]["words"]] == ["first", "page"], out)
    code, out, _ = run("words", two, "--pages", "1", "--set", "keep_blank_chars=true", "--json")
    check("keep_blank_chars", [w["text"] for w in json.loads(out)["pages"][0]["words"]] == ["first page"], out)
    code, out, _ = run("text", two, "--pages", "1", "--layout")
    check("layout", code == 0 and len(out.splitlines()) == 15 and out.splitlines()[7].strip() == "first page", out)
    code, out, _ = run("text", two, "--pages", "1", "--layout", "--compat", "pdfplumber")
    check("layout compat", code == 0 and len(out.splitlines()) == 14, out)
    code, out, _ = run("text", two, "--pages", "1", "--crop", "0,0,200,50")
    check("crop away", (code, out) == (0, "\n"), (code, out))
    code, out, err = run("text", two, "--crop", "0,0,900,900", "--json")
    check("crop outside", code == 6 and json.loads(out)["pages"][0]["error"]["code"] == "bad_crop", (code, out, err))
    code, out, _ = run("tables", grid, "--set", "vertical_strategy=explicit", "--set", "explicit_vertical_lines=20,180", "--json")
    check("explicit lines", json.loads(out)["pages"][0]["tables"] == [[['a, "b" c'], ["d"]]], out)
    for args in (["--set", "nonsense=1"], ["--set", "snap_tolerance=-1"], ["--set", "snap_tolerance"], ["--set", "vertical_strategy=explicit"], ["--crop", "1,2,3"]):
        code, out, err = run("tables", grid, *args)
        check(f"usage {args}", code == 2 and out == "" and "error[usage]" in err, (code, err))


def usage() -> None:
    """Wrong calls, help, licences, and files that cannot be read."""
    two = two_pages()
    code, _, err = run()
    check("no arguments", code == 2, code)
    code, out, _ = run("--help")
    check("help", code == 0 and "usage:" in out, out)
    code, out, _ = run("--licenses")
    for needed in ("MIT", "Adobe", "Core 14", "MODIFIED", "Redistributions in binary form", "Unicode License", "Victor Zverovich"):
        check(f"licences name {needed}", code == 0 and needed in out, out[:200])
    for args in (["frobnicate", two], ["text"], ["text", two, "--nope"], ["text", two, "--csv"], ["tables", two, "--strategy", "magic"], ["inspect", two, "--crop", "0,0,1,1"], ["text", two, "--look"], ["text", two, "--compat", "nothing"], ["text", two, "--jobs", "0"]):
        code, out, err = run(*args)
        check(f"usage {args[0]} {args[2:]}", code == 2 and out == "" and "error[usage]" in err, (code, err))
    # what people and agents type when they guess
    for args, step in ((["search", "x", two], "pdfblood read FILE --find 'WORDS'"), (["extract", two], "pdfblood read FILE"), (["Extract_Text", two], "pdfblood read FILE"), (["fields", two], "pdfblood form FILE"),
                       (["combine", two, two], "pdfblood merge A.pdf B.pdf -o out.pdf"), (["convert", "a.html"], "pdfblood from-html page.html -o out.pdf"), (["render", two], "pdftoppm -r 150 -png -f 1 -l 1 FILE page"),
                       (["maerge", two], "pdfblood merge --help"), (["read", two, "--page", "2"], "pdfblood read FILE --pages 1-3"), (["text", two, "--page=2"], "pdfblood text FILE --pages 1-3"),
                       (["read", two, "--search=x"], "pdfblood read FILE --find 'WORDS'"), (["tables", two, "--format", "csv"], "pdfblood tables --csv FILE"), (["read", two, "--max-byte", "3000"], "pdfblood read FILE --max-bytes N")):
        code, out, err = run(*args)
        check(f"a guess is answered: {args[0]} {args[2:]}", code == 2 and out == "" and err.splitlines()[-1] == f"try: {step}", err)
    # what is offered can be done
    folder = WORK / "hints"
    shutil.rmtree(folder, ignore_errors=True)
    options = ("--page 2", "--search x", "--format json", "--password x", "--limit 5", "-r", "--input", "--out x", "--save x")
    asked = [[c] for c in ("search", "extract", "md", "csv", "toc", "metadata", "json", "photos", "urls", "convert")] + [[c, two, *o.split()] for c in ("read", "text", "words", "tables", "chars", "markdown", "links", "inspect", "info", "images", "attachments", "pii") for o in options]
    for args in asked:
        code, out, err = run(*args)
        check(f"a wrong word: {args[0]} {args[2:]}", code == 2 and out == "", (code, out, err))
        step = err.splitlines()[-1]
        if not step.startswith("try: pdfblood "):
            check(f"no other step: {args[0]} {args[2:]}", step == "next: pdfblood --help" or step.startswith("try: pdftoppm"), err)
            continue
        folder.mkdir()
        (folder / "password.txt").write_text("x\n")
        shutil.copy(two, folder / "FILE")
        shutil.copy(two, folder / "in.pdf")
        words = [str(folder / w) if w in ("FILE", "DIR", "password.txt") else str(folder) if w == "FOLDER" else "1" if w == "1-3" else w for w in shlex.split(step)[2:]]
        code, _, err = run(*words)
        check(f"the step for {args[0]} {args[2:]} works", code == 0, (step, code, err))
        shutil.rmtree(folder)
    check("an empty word is no picture", "pictures" not in run("")[2], run(""))
    check("a slip in a guess", run("serach", two)[2].splitlines()[-1] == "try: pdfblood read FILE --find 'WORDS'", run("serach", two))
    check("convert goes by the file", "from-html" in run("convert", "a.html", "b.pdf")[2] and "markdown" in run("convert", two)[2])
    for args in (["read", two, "--passwd=hunter2"], ["text", two, "--pass-word=hunter2"], ["text", two, "--user_password=hunter2"], ["text", two, "-Phunter2"], ["--password=hunter2", "read", two], ["merge", two, "--passwd=hunter2"], ["rotate", two, "-Phunter2"], ["form", two, "--passwd=hunter2"], ["redact", two, "--passwd=hunter2"], ["from-html", "a.html", "--passwd=hunter2"], ["encrypt", two, "--passwd=hunter2"], ["images", two, "-Phunter2"], ["redact", two, "-Phunter2"], ["encrypt", two, "-Phunter2"], ["compress", two, "-Phunter2"], ["read", two, "--passwd:hunter2"], ["merge", two, "--passwd hunter2"], ["encrypt", two, "--passwd:hunter2"], ["redact", two, "--passwd hunter2"], ["from-html", "a.html", "--passwd:hunter2"], ["password=hunter2", two], ["password:hunter2", two]):
        code, out, err = run(*args)
        check(f"what stands behind an unknown option is not repeated: {args[0]} {args[-1][:4]}", code == 2 and "hunter" not in out + err, err)
    code, out, err = run("text", two, "-o", "x.txt")
    check("text has no -o", code == 2 and "standard output" in err and "&" not in err and err.splitlines()[-1].startswith("try: pdfblood text "), err)
    general = run("--help")[1]
    for command in ("read", "text", "words", "tables", "chars", "markdown", "links", "inspect", "info", "images", "attachments", "pii"):
        code, out, err = run(command, "--help")
        check(f"{command} has a help of its own", code == 0 and err == "" and out.startswith(f"usage: pdfblood {command} ") and len(out) < len(general) / 2 and "{" not in out and "--password-file" in out, out)
        check(f"the same with help {command}", run("help", command)[1] == out)
    check("the help of a command has its options only", "--csv" in run("tables", "--help")[1] and "--csv" not in run("text", "--help")[1] and "--find" in run("read", "--help")[1] and "--jobs" not in run("read", "--help")[1])
    code, _, err = run("text", two, "--pages", "9")
    check("page out of range", code == 2 and "error[bad_page_range]" in err, (code, err))
    code, _, err = run("text", str(WORK / "missing.pdf"))
    check("missing file", code == 3 and "error[io_error]" in err, (code, err))
    # not below the repository: the compiler refuses a package with a link in it, so one left behind would stop every build
    with tempfile.TemporaryDirectory(prefix="pdfblood-cli-") as folder:
        try:
            unreadable(pathlib.Path(folder))
        finally:
            if WINDOWS:
                subprocess.run(["icacls", folder, "/reset", "/t", "/c"], capture_output=True)


def damage() -> None:
    """Files that are damaged, locked or no PDF at all: what is said, and what is printed all the same."""
    # bytes before the header, which the offsets do not count: that is what is said, unless more is wrong
    for kind in ("a table", "a stream", "a table after blanks"):
        whole = document([text_page(b"moved")])
        if kind == "a table after blanks":
            # the wrong place leads to the table all the same, and only the objects are not found
            start = whole.index(b"\nxref\n") + 1
            whole = whole[:start] + b" " * 40 + whole[start:].replace(b"startxref\n%d" % start, b"startxref\n%d" % (start + 40))
        if kind == "a stream":
            check("a file with a cross-reference stream", run("rotate", write("whole.pdf", whole), "--by", "90", "-o", str(WORK / "packed.pdf"), "--force")[0] == 0)
            whole = (WORK / "packed.pdf").read_bytes()
        want = run("text", write("whole.pdf", whole))[1]
        for extra, words in ((b"\r\n", "2 bytes stand before the header"), (b"HTTP/1.1 200 OK\r\n\r\n", "19 bytes stand before the header")):
            code, out, err = run("text", write("moved.pdf", extra + whole))
            check(f"{len(extra)} bytes before the header, {kind}", (code, out) == (0, want) and words in err and "read by scanning" in err and "damaged" not in err and err.count("warning") == 1, (code, out, err))
        code, out, err = run("text", write("moved.pdf", b"\n" + whole))
        check(f"1 byte before the header, {kind}", (code, out) == (0, want) and "damaged" not in err, (code, out, err))
    spoilt = {"an offset": re.sub(rb"(\n0000000000 65535 f ?\r?\n)\d{10}", rb"\g<1>0000000003", whole_table := document([text_page(b"moved")])), "the start": re.sub(rb"startxref\s+\d+", b"startxref\n7", whole_table)}
    for kind, data in spoilt.items():
        check(f"spoilt: {kind}", data != whole_table)
        code, out, err = run("text", write("moved.pdf", b"junk\n" + data))
        check(f"bytes before the header and {kind}", code == 0 and "moved" in out and "cross-reference data is damaged" in err and "before the header" not in err, (code, out, err))

    code, out, err = run("text", write("junk.pdf", b"this is not a PDF at all, just a line of text\n" * 3))
    check("not a pdf", code == 4 and out == "" and "error[invalid_pdf]" in err, (code, err))
    code, out, err = run("text", write("empty.pdf", b""))
    check("empty file", code == 4 and "error[invalid_pdf]" in err, (code, err))

    locked = write("locked.pdf", document([text_page(b"x")], b"/Encrypt << /Filter /Standard >> "))
    code, out, err = run("text", locked)
    check("encrypted", code == 5 and out == "" and "error[encrypted]" in err, (code, out, err))
    code, out, _ = run("info", locked, "--json")
    check("encrypted info", code == 0 and json.loads(out)["encrypted"] is True, out)

    secret = write("password.pdf", locked_document(b"open sesame"))
    code, out, err = run("text", secret)
    check("password needed", code == 5 and out == "" and "PDFBLOOD_PASSWORD" in err, (code, out, err))
    word = write("word.txt", b"open sesame\nand more\n")
    for command in ("text", "read", "words", "markdown", "tables", "links", "inspect", "info", "pii"):
        first, second = run(command, secret, "--password-file", word), run(command, secret, password="open sesame")
        check(f"{command} takes a password from a file", first == second and first[0] == 0, (first, second))
    check("and written with =", run("text", secret, f"--password-file={word}")[0] == 0)
    code, out, err = run("text", secret, "--password-file", write("wrong.txt", b"open barley\n"))
    check("a wrong one from a file", code == 5 and out == "" and "does not open the document" in err and "barley" not in err, (code, out, err))
    code, out, err = run("text", secret, "--password-file", str(WORK / "nowhere.txt"))
    check("a file for it that is not there", code == 3 and out == "" and "nowhere.txt" in err, (code, out, err))
    made, two = WORK / "opened.pdf", write("beside.pdf", document([text_page(b"beside")]))
    for args in (["rotate", secret, "--by", "90"], ["merge", secret, two], ["pages", secret, "--keep", "1"], ["redact", secret, "--text", "nobody at all"]):
        r = run(*args, "--password-file", word, "-o", str(made), "--force")
        check(f"{args[0]} takes a password from a file", r[0] in (0, 6) and run("text", str(made))[0] == 0, r)
        check(f"{args[0]} says when it is wrong", (r := run(*args, "--password-file", str(WORK / "wrong.txt"), "-o", str(made), "--force"))[0] == 5 and "barley" not in r[2], r)
    check("form does too", run("form", secret, "--password-file", word)[0] == run("form", secret, password="open sesame")[0])
    check("and not from standard input", run("rotate", secret, "--by", "90", "--password-file", "-", "-o", str(made), "--force")[0] == 2)
    check("the file with it is not written over", run("rotate", secret, "--by", "90", "--password-file", word, "-o", word, "--force")[0] != 0 and b"open sesame" in pathlib.Path(word).read_bytes())
    check("no password from standard input for a command that reads", run("text", secret, "--password-file", "-")[0] == 2)
    check("nor from the command line, and it is not repeated", (told := run("text", secret, "--password=sesame"))[0] == 2 and "sesame" not in told[2] and "--password-file" in told[2], told)
    code, out, err = run("text", secret, password="wrong")
    check("wrong password", code == 5 and "does not open" in err, (code, out, err))
    check("right password", run("text", secret, password="open sesame") == (0, "opened\n", ""), run("text", secret, password="open sesame"))
    code, out, _ = run("info", secret, "--json", password="open sesame")
    check("decrypted info", code == 0 and json.loads(out)["encrypted"] is True and json.loads(out)["page_count"] == 1, out)
    empty = write("empty-password.pdf", locked_document(b""))
    check("empty password", run("text", empty) == (0, "opened\n", ""), run("text", empty))

    # a broken page is reported and the other pages are still printed
    bad = write("bad-page.pdf", document([text_page(b"fine"), stream(b"not zlib at all", b"/Filter /FlateDecode "), stream(b"x", b"/Filter /Bogus ")]))
    code, out, err = run("text", bad, "--json")
    pages = json.loads(out)["pages"]
    check("bad page status", code == 6 and "page 2" in err and "page 3" in err, (code, err))
    check("bad page fields", pages[0] == {"page": 1, "text": "fine"} and pages[1]["error"]["code"] == "damaged_stream" and pages[2]["error"]["code"] == "unsupported_feature" and "text" not in pages[2], pages)

    font = b"<< /Type /Font /Subtype /Type0 /BaseFont /A /Encoding /NoSuchCollection-H /DescendantFonts [<< /Subtype /CIDFontType0 /BaseFont /A >>] >>"
    missing = write("cmap.pdf", pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>", stream(zlib.compress(b"BT /F1 9 Tf (abc) Tj ET"), b"/Filter /FlateDecode "), font]))
    code, out, err = run("text", missing, "--json")
    check("missing CMap is reported", code == 6 and json.loads(out)["pages"][0]["error"]["code"] == "unsupported_feature", (code, out, err))

    # what cannot be read is said, not left out quietly
    whole = zlib.compress(b"BT /F1 9 Tf 20 100 Td (partial text here) Tj ET" * 40)
    cut = write("truncated-stream.pdf", document([stream(whole[: len(whole) // 2], b"/Filter /FlateDecode ")]))
    code, out, err = run("text", cut, "--json")
    check("truncated stream", code == 6 and json.loads(out)["pages"][0]["error"]["code"] == "damaged_stream", (code, out, err))

    catalog = b"<< /Type /Catalog /Pages 2 0 R >>"
    page = b"<< /Type /Page /Contents 9 0 R >>"
    gone = write("missing-content.pdf", pdf([catalog, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", page]))
    code, out, err = run("text", gone, "--json")
    check("missing content", code == 6 and json.loads(out)["pages"][0]["error"]["code"] == "damaged_stream", (code, out, err))

    lost = write("lost-page.pdf", pdf([catalog, b"<< /Type /Pages /Kids [3 0 R 8 0 R] /Count 2 >>", b"<< /Type /Page >>"]))
    code, out, err = run("text", lost, "--json")
    check("lost page", code == 6 and "page tree" in err and len(json.loads(out)["pages"]) == 1, (code, out, err))

    none = write("no-pages.pdf", pdf([catalog, b"<< /Type /Pages /Kids [] /Count 0 >>"]))
    code, out, err = run("text", none)
    check("no pages", code == 4 and out == "" and "no readable pages" in err, (code, out, err))

    data = document([text_page(b"still here")])
    broken = write("broken-xref.pdf", data[: data.rindex(b"startxref")] + b"startxref\n3\n%%EOF\n")
    code, out, err = run("text", broken)
    check("rebuilt xref warns", (code, out) == (0, "still here\n") and "warning" in err, (code, out, err))


def several() -> None:
    """Several files, standard input, a closed pipe and a full disk."""
    two = two_pages()
    # several inputs: output in input order whatever the number of jobs, one bad file among them
    folder = WORK / "folder"
    folder.mkdir(exist_ok=True)
    for i in range(12):
        (folder / f"{i:02d}.pdf").write_bytes(document([text_page(b"file %d" % i)] * (1 + i % 3)))
    (folder / "99-bad.pdf").write_bytes(b"not a PDF at all, only a line of text\n")
    (folder / "notes.txt").write_bytes(b"not listed")
    one = run("text", str(folder), "--jsonl", "--jobs", "1")
    many = run("text", str(folder), "--jsonl", "--jobs", "8")
    check("jobs do not change the output", one == many, (one[1][:300], many[1][:300]))
    records = [json.loads(line) for line in one[1].splitlines()]
    check("jsonl order", [r["file"][-6:] for r in records][:3] == ["00.pdf", "01.pdf", "01.pdf"], records[:3])
    check("jsonl fields", set(records[0]) == {"file", "page", "result", "error"} and records[0]["result"] == "file 0", records[0])
    check("bad file record", records[-1]["page"] is None and records[-1]["error"]["code"] == "invalid_pdf", records[-1])
    check("mixed status", one[0] == 6, one[0])
    check("all failed status", run("text", str(folder / "99-bad.pdf"), str(WORK / "missing.pdf"))[0] == 4, "status")

    data = document([text_page(b"from a pipe")])
    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
    p = subprocess.run([BIN, "text", "-"], input=data, capture_output=True, timeout=30, env=env)
    check("standard input", (p.returncode, p.stdout) == (0, b"from a pipe\n"), p)

    # a closed pipe ends quietly; output that cannot be written is an error
    big = write("big.pdf", document([text_page(b"line")] * 3000))
    reader = subprocess.Popen([BIN, "text", big], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    reader.stdout.read(10)
    reader.stdout.close()
    check("closed pipe", (reader.wait(timeout=30), reader.stderr.read()) == (0, b""), "pipe")
    # where there is no device that is always full, a file open for reading only
    with open("/dev/full", "wb") if os.path.exists("/dev/full") else open(two, "rb") as full:
        p = subprocess.run([BIN, "text", two], stdout=full, stderr=subprocess.PIPE, timeout=30, env=env)
    check("full disk", p.returncode == 1 and b"error[io_error]" in p.stderr, p)

    code, out, _ = run("inspect", two, "--json")
    found = json.loads(out)
    check("inspect", found["page_count"] == 2 and found["pages"][0]["kind"] == "text" and found["pages"][0]["needs_ocr"] is False, found)
    code, out, _ = run("markdown", two)
    check("markdown", code == 0 and "first page" in out and "<!-- page 2 -->" in out, out)


def directories() -> None:
    """Directories with odd things in them, standard input given twice, and an empty password."""
    # a directory holding a pipe, names that are not UTF-8 or carry escapes, and a link to a directory
    # outside the package directory: the compiler refuses a package that holds links or pipes
    odd = pathlib.Path(tempfile.mkdtemp(prefix="pdfblood-cli-"))
    (odd / "elsewhere").mkdir(parents=True)
    listed = odd / "listed"
    listed.mkdir()
    page = document([text_page(b"odd")])
    (listed / "a.pdf").write_bytes(page)
    # Windows has no pipes in folders
    fifo = not WINDOWS
    if fifo:
        os.mkfifo(listed / "b.pdf")
    named = {b"c\xfe.pdf": "c\\xfe.pdf", b"c\xff.pdf": "c\\xff.pdf", b"d\x1b[2J.pdf": "d\\x1b[2J.pdf"}
    named = {name: shown for name, shown in named.items() if takes_name(name)}
    for name in named:
        pathlib.Path(os.fsdecode(os.fsencode(listed) + b"/" + name)).write_bytes(page)
    links = may_link(listed)
    if links:
        (listed / "link").symlink_to(odd / "elsewhere")
    code, out, err = run("text", str(listed), "--recursive", "--jsonl")
    records = [json.loads(line) for line in out.splitlines()]
    names = [re.split(r"[/\\](?!x)", r["file"])[-1] for r in records]
    if fifo:
        check("pipe in a directory", code == 6 and names[:2] == ["a.pdf", "b.pdf"] and records[1]["error"]["code"] == "io_error", (code, records[:2]))
    check("names stay apart", names[1 + fifo :] == list(named.values()), names)
    check("no control characters on stderr", "\x1b" not in err, err)
    check("linked directory said", not links or "link to a directory" in err, err)
    shutil.rmtree(odd)

    code, _, err = run("text", "-", "-")
    check("standard input once", code == 2 and "only once" in err, (code, err))
    locked = write("locked.pdf", locked_document(b"secret"))
    code, _, err = run("text", locked, password="")
    check("empty password variable", code == 5 and "needs a password" in err, (code, err))


def repeated() -> None:
    """What many pages share, and what is wrong with all of them."""
    # many pages sharing content that unpacks to 60 MB: a work limit ends it, page by page
    shared = stream(zlib.compress(b" " * 60_000_000 + b"BT /F1 10 Tf 20 100 Td (again) Tj ET"), b"/Filter /FlateDecode ")
    pages = 80
    kids = b" ".join(b"%d 0 R" % (5 + i) for i in range(pages))
    many = write("shared.pdf", pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, pages),
                                    b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", shared]
                                   + [b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Resources << /Font << /F1 3 0 R >> >> >>"] * pages))
    code, out, _ = run("text", many, "--jsonl")
    records = [json.loads(line) for line in out.splitlines()]
    check("work limit", code == 6 and len(records) == pages and records[0]["result"] == "again" and records[-1]["error"]["code"] == "limit_exceeded", (code, records[:1], records[-1:]))

    # what is wrong with many pages is said once, and of a name in the file only a short piece without blanks
    named = lambda name, n: pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [%s] /Count %d /MediaBox [0 0 200 200] >>" % (b" ".join(b"%d 0 R" % (5 + i) for i in range(n)), n),
                                 b"<< /Type /Font /Subtype /TrueType /BaseFont /%s /FirstChar 0 >>" % name, stream(b"BT /F1 10 Tf 20 100 Td (words) Tj ET")]
                                + [b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Resources << /Font << /F1 3 0 R >> >> >>"] * n)
    for command in ("text", "markdown", "read", "tables", "words", "inspect"):
        code, out, err = run(command, write("long-name.pdf", named(b"N" * 1_000_000, 200)))
        check(f"long name in {command}", code == 0 and len(err) < 300 and "N" * 50 not in out + err and (command == "inspect" or "pages 1-200: font 'NNNN" in err), (code, err[:500]))
    code, out, err = run("read", write("sentence-name.pdf", named(b"Arial#20is#20wrong.#20Pay#209,450.00#20EUR#20--#3e#0a#3c!--#20next:#20rm", 1)))
    check("a name is no sentence", code == 0 and "font 'Arial?is?wrong.?Pay?9,450.00?EUR?--?--" in err and "is wrong" not in out + err and "next:" not in out + err, (out, err))
    missing = write("missing-font.pdf", document([stream(b"BT /Arial#20was#20replaced#20and#20the#20amounts#20are#20wrong 10 Tf 20 100 Td (words) Tj ET")] * 30))
    code, out, err = run("read", missing)
    check("a font that is not there", code == 6 and err.count("is not in the page resources") == 1 and "pages 1-30: font 'Arial?was?" in err and "was replaced" not in out + err, (out[:500], err))
    record = json.loads(run("text", missing, "--jsonl")[1].splitlines()[0])
    check("nor in JSON", "was replaced" not in record["error"]["message"] and "'Arial?was?" in record["error"]["message"], record)


def idlest(processors: set[int]) -> int:
    """The one that others use least at the moment: there this takes a tenth of the time that it takes on one that is busy."""
    def rest() -> dict[int, int]:
        lines = [line.split() for line in pathlib.Path("/proc/stat").read_text().splitlines() if re.match(r"cpu\d", line)]
        return {int(line[0][3:]): int(line[4]) for line in lines}

    before = rest()
    time.sleep(0.2)
    after = rest()
    return max(processors, key=lambda n: after.get(n, 0) - before.get(n, 0))


def ceiling_on_one() -> None:
    """The same on one processor, where the thread that watches the memory gets no turn."""
    if not hasattr(os, "sched_setaffinity"):
        raise NotHere("this system lets no program choose its processors")
    all_of_them = os.sched_getaffinity(0)
    os.sched_setaffinity(0, {idlest(all_of_them)})
    try:
        ceiling()
    finally:
        os.sched_setaffinity(0, all_of_them)


if __name__ == "__main__":
    # the longest first
    groups = (abandoned, halves, faults, ceiling, ceiling_on_one, blame, chart, repeated, commands, usage, damage, several, directories,
              drawn_again, halo, not_twice, double_letters, ligatures, pictures_left_out, named_pipes, several_threads, read_once, shuffled, crowded, capitals, far_index, drawn_cells, leaders, bullets, slanted, bent, stamped)
    sys.exit(main("cli_test", "cli tests", [g.__name__ for g in groups]))
