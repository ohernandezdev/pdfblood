#!/usr/bin/env python3
"""The encodings of web pages against the files of the Encoding standard, every character of every index; and against the TextDecoder of
a browser, bytes by chance and damaged text.

  blood build pdfblood.probe.main -o build/type_probe
  python3 -I tools/encoding_test.py [--indexes build/data-cache] [--chromium BINARY] [--first 0] [--cases 300]

The indexes are those that scripts/gen_html_data.py fetches.
"""

import argparse
import base64
import json
import pathlib
import random
import re
import subprocess
import sys
import tempfile

PROBE = pathlib.Path(__file__).resolve().parent.parent / "build" / "type_probe"
WIDE = ["shift_jis", "euc-jp", "iso-2022-jp", "gbk", "gb18030", "big5", "euc-kr"]


def index(folder: pathlib.Path, name: str) -> dict[int, int]:
    rows = re.findall(r"^\s*(\d+)\t0x([0-9A-F]+)", (folder / f"index-{name}.txt").read_text(encoding="utf-8"), re.M)
    return {int(p): int(c, 16) for p, c in rows}


def ours(folder: pathlib.Path, label: str, data: bytes) -> tuple[str, int]:
    (folder / "in").write_bytes(data)
    run = subprocess.run([PROBE, "decode", label, folder / "in", folder / "out"], capture_output=True, timeout=60)
    if run.returncode:
        sys.exit(f"{label}: the probe failed: {run.stderr[-300:]!r}")
    return (folder / "out").read_text(encoding="utf-8", newline=""), int(run.stdout)


def pairs(folder: pathlib.Path):
    """(label, bytes, text) for every character of the standard's files."""
    jis = index(folder, "jis0208")
    for pointer, c in jis.items():
        lead, trail = divmod(pointer, 188)
        # the rows for private use stand in no index
        yield "shift_jis", bytes([lead + (0x81 if lead < 0x1F else 0xC1), trail + (0x40 if trail < 0x3F else 0x41)]), chr(c)
        row, cell = divmod(pointer, 94)
        if row < 94:
            yield "euc-jp", bytes([row + 0xA1, cell + 0xA1]), chr(c)
            yield "iso-2022-jp", b"\x1b$B" + bytes([row + 0x21, cell + 0x21]) + b"\x1b(B", chr(c)
    for k in range(8836, 10716):
        lead, trail = divmod(k, 188)
        yield "shift_jis", bytes([lead + (0x81 if lead < 0x1F else 0xC1), trail + (0x40 if trail < 0x3F else 0x41)]), chr(0xE000 + k - 8836)
    for k in range(0xA1, 0xE0):
        yield "shift_jis", bytes([k]), chr(0xFF61 + k - 0xA1)
        yield "euc-jp", bytes([0x8E, k]), chr(0xFF61 + k - 0xA1)
        yield "iso-2022-jp", b"\x1b(I" + bytes([k - 0x80]) + b"\x1b(B", chr(0xFF61 + k - 0xA1)
    for pointer, c in index(folder, "jis0212").items():
        row, cell = divmod(pointer, 94)
        yield "euc-jp", bytes([0x8F, row + 0xA1, cell + 0xA1]), chr(c)
    for pointer, c in index(folder, "gb18030").items():
        lead, trail = divmod(pointer, 190)
        for label in ("gbk", "gb18030"):
            yield label, bytes([lead + 0x81, trail + (0x40 if trail < 0x3F else 0x41)]), chr(c)
    ranges = sorted(index(folder, "gb18030-ranges").items())
    for (at, c), (after, _) in zip(ranges, ranges[1:] + [(0, 0)]):
        # all beyond 16 bits is one range: some of it is enough
        for pointer in range(at, min(after, 39420)) if at < 39420 else [*range(at, 1237576, 997), 1237575]:
            a, b, x, y = pointer // 12600, pointer // 1260 % 10, pointer // 10 % 126, pointer % 10
            yield "gb18030", bytes([a + 0x81, b + 0x30, x + 0x81, y + 0x30]), "\ue7c7" if pointer == 7457 else chr(c + pointer - at)
    two = {1133: "\xca\u0304", 1135: "\xca\u030c", 1164: "\xea\u0304", 1166: "\xea\u030c"}
    for pointer, c in {**index(folder, "big5"), **two}.items():
        lead, trail = divmod(pointer, 157)
        yield "big5", bytes([lead + 0x81, trail + (0x40 if trail < 0x3F else 0x62)]), c if isinstance(c, str) else chr(c)
    for pointer, c in index(folder, "euc-kr").items():
        lead, trail = divmod(pointer, 190)
        yield "euc-kr", bytes([lead + 0x81, trail + 0x41]), chr(c)


def chance(r: random.Random, label: str, good: list[bytes]) -> bytes:
    kind = r.random()
    if kind < 0.3:
        return bytes(r.randrange(256) for _ in range(r.randrange(1, 60)))
    text = b"".join(r.choice(good) if r.random() < 0.85 else r.choice([b"a", b"<", b" ", b"~", b"\\", b"9"]) for _ in range(r.randrange(1, 40)))
    data = bytearray(text)
    for _ in range(r.choice([0, 1, 1, 2, 5])):
        at = r.randrange(len(data))
        if r.random() < 0.3:
            del data[at]
        else:
            data[at] = r.choice([r.randrange(256), 0x1B, 0x80, 0xFF, 0x30, 0x7F])
        if not data:
            return b"x"
    return bytes(data[: r.randrange(1, len(data) + 1)]) if r.random() < 0.3 else bytes(data)


def by_the_standard(folder: pathlib.Path, label: str, data: bytes) -> str:
    """The two decoders in which Chromium departs from the standard on damaged text, written step by step as they stand there: it keeps
    the mark for the second set of EUC-JP after a mistake, and shows the rest of a switch that the end of ISO-2022-JP cuts off."""
    first, second = index(folder, "jis0208"), index(folder, "jis0212")
    queue, out = list(data), []
    if label == "euc-jp":
        lead, far = 0, False
        while queue or lead:
            if not queue:
                out.append(0xFFFD)
                break
            b = queue.pop(0)
            if lead == 0x8E and 0xA1 <= b <= 0xDF:
                lead = 0
                out.append(0xFF61 - 0xA1 + b)
            elif lead == 0x8F and 0xA1 <= b <= 0xFE:
                lead, far = b, True
            elif lead:
                c = (second if far else first).get((lead - 0xA1) * 94 + b - 0xA1) if 0xA1 <= lead <= 0xFE and 0xA1 <= b <= 0xFE else None
                lead, far = 0, False
                out.append(c or 0xFFFD)
                if not c and b < 0x80:
                    queue.insert(0, b)
            elif b < 0x80:
                out.append(b)
            elif b in (0x8E, 0x8F) or 0xA1 <= b <= 0xFE:
                lead = b
            else:
                out.append(0xFFFD)
        return "".join(map(chr, out))
    state = output = "ascii"
    lead, shown = 0, False
    while True:
        b = queue.pop(0) if queue else None
        if state in ("ascii", "roman", "katakana", "lead"):
            if b is None:
                break
            if b == 0x1B:
                state = "escape start"
                continue
            shown = False
            if state == "lead":
                if 0x21 <= b <= 0x7E:
                    lead, state = b, "trail"
                else:
                    out.append(0xFFFD)
            elif state == "katakana":
                out.append(0xFF61 - 0x21 + b if 0x21 <= b <= 0x5F else 0xFFFD)
            else:
                out.append(0xFFFD if b > 0x7F or b in (0x0E, 0x0F) else {0x5C: 0xA5, 0x7E: 0x203E}.get(b, b) if state == "roman" else b)
        elif state == "trail":
            state = "lead"
            if b == 0x1B:
                state = "escape start"
                out.append(0xFFFD)
            else:
                out.append(first.get((lead - 0x21) * 94 + b - 0x21, 0xFFFD) if b is not None and 0x21 <= b <= 0x7E else 0xFFFD)
        elif state == "escape start":
            if b in (0x24, 0x28):
                lead, state = b, "escape"
                continue
            queue[:0] = [] if b is None else [b]
            shown, state = False, output
            out.append(0xFFFD)
        else:
            to = {(0x28, 0x42): "ascii", (0x28, 0x4A): "roman", (0x28, 0x49): "katakana", (0x24, 0x40): "lead", (0x24, 0x42): "lead"}.get((lead, b))
            if to:
                state = output = to
                if shown:
                    out.append(0xFFFD)
                shown = True
                continue
            queue[:0] = [lead] if b is None else [lead, b]
            shown, state = False, output
            out.append(0xFFFD)
    return "".join(map(chr, out))


def browser(binary: str, folder: pathlib.Path, cases: list[tuple[str, bytes]]) -> list[str]:
    page = folder / "page.html"
    rows = json.dumps([[label, base64.b64encode(data).decode()] for label, data in cases])
    page.write_text(f"""<pre id=o></pre><script>o.textContent = JSON.stringify({rows}.map(([l, d]) =>
      [...new TextDecoder(l, {{ignoreBOM: true}}).decode(Uint8Array.from(atob(d), c => c.charCodeAt(0)))].map(c => c.codePointAt(0).toString(16)).join(" ")))</script>""")
    run = subprocess.run([binary, "--headless", "--no-sandbox", "--disable-gpu", f"--user-data-dir={folder}/profile", "--dump-dom", page.as_uri()],
                         capture_output=True, timeout=100)
    found = re.search(r"<pre[^>]*>(.*?)</pre>", run.stdout.decode(), re.S)
    return ["".join(chr(int(c, 16)) for c in row.split()) for row in json.loads(found[1])]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--indexes", type=pathlib.Path, default=pathlib.Path("build/data-cache"))
    parser.add_argument("--chromium")
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--cases", type=int, default=300, help="for each encoding")
    a = parser.parse_args()
    failures = 0
    good: dict[str, list] = {}
    for label, data, text in pairs(a.indexes):
        good.setdefault(label, []).append((data, text))
    with tempfile.TemporaryDirectory() as name:
        folder = pathlib.Path(name)
        for label, rows in good.items():
            # one in each line: a mistake does not reach the next one
            got, bad = ours(folder, label, b"\n".join(d for d, _ in rows))
            lines = got.split("\n")
            wrong = [(d.hex(" "), t, g) for (d, t), g in zip(rows, lines) if t != g]
            failures += len(wrong) + abs(len(lines) - len(rows)) + bad
            print(f"{label}: {len(rows) - len(wrong)} of {len(rows)} characters", *wrong[:5])
        singles = [g for g in json.loads((a.indexes / "encodings.json").read_text()) if "single-byte" in g["heading"].lower()][0]["encodings"]
        labels = [e["name"].lower() for e in singles]
        for label in labels:
            table = index(a.indexes, "iso-8859-8" if label == "iso-8859-8-i" else label)
            want = "".join(chr(k) for k in range(128) if k != 13) + "".join(chr(table.get(k, 0xFFFD)) for k in range(128))
            got, bad = ours(folder, label, bytes(k for k in range(256) if k != 13))
            if got != want or bad != 128 - len(table):
                failures += 1
                print("FAIL", label)
        print(f"{len(labels)} encodings of one byte")
        if a.chromium:
            r = random.Random(a.first)
            cases = []
            for label in [*WIDE, "utf-8", "utf-16le", "utf-16be", "x-user-defined", *labels]:
                some = [d for d, _ in good[label]] if label in good else [c.encode("utf-8") for c in "aäßŁ€漢字😀\u05d0"] if label == "utf-8" else [c.encode("utf-16-le") for c in "aä€漢😀"] if label == "utf-16le" else [c.encode("utf-16-be") for c in "aä€漢😀"] if label == "utf-16be" else [bytes([k]) for k in range(256)]
                cases += [(label, chance(r, label, some)) for _ in range(a.cases if label in good or label[:3] == "utf" else a.cases // 20)]
            same = apart = 0
            for (label, data), want in zip(cases, browser(a.chromium, folder, cases)):
                # a byte order mark wins over what we are told, and line ends become one
                if data[:2] in (b"\xff\xfe", b"\xfe\xff") or data[:3] == b"\xef\xbb\xbf":
                    same += 1
                    continue
                got, bad = ours(folder, label, data)
                want = want.replace("\r\n", "\n").replace("\r", "\n")
                if got == want:
                    same += 1
                elif label in ("euc-jp", "iso-2022-jp") and got == by_the_standard(a.indexes, label, data).replace("\r\n", "\n").replace("\r", "\n"):
                    apart += 1
                elif label == "big5" and re.sub("[\xca\xea][\u0304\u030c]", "", got) == re.sub("[\x80-\uffff][\udc00-\udfff]", "", want):
                    # four numbers stand for two characters each, which Chromium shows as something else
                    apart += 1
                else:
                    failures += 1
                    if failures < 20:
                        print("FAIL", label, data.hex(" "), ascii(want), ascii(got))
            print(f"{same} of {len(cases)} as in the browser, {apart} as the standard has it and the browser has not")
    print(f"encodings: {failures} failures")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
