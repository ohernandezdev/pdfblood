#!/usr/bin/env python3
"""Damages JPEG files of many kinds and checks what the program makes of them: a file it calls whole is good to libjpeg as well (in
qpdf --check), so is every mended one, and what was read before the damage looks the same as in the undamaged file.

  .venv/bin/python tools/jpeg_test.py [--probe build/type_probe] [--qpdf PATH] [--cases 600] [--first 0]
"""

import argparse
import collections
import io
import pathlib
import random
import re
import subprocess
import sys
import tempfile

from PIL import Image, ImageFile

ImageFile.LOAD_TRUNCATED_IMAGES = True


def picture(r: random.Random, size: tuple[int, int], mode: str) -> Image.Image:
    small = Image.new("RGB", (max(2, size[0] // 9), max(2, size[1] // 9)))
    small.putdata([tuple(r.randrange(256) for _ in range(3)) for _ in range(small.width * small.height)])
    return small.resize(size, Image.BICUBIC).convert(mode)


def originals() -> list[tuple[str, bytes]]:
    r = random.Random(5)
    out = []
    for size in ((64, 48), (131, 77), (9, 200)):
        for mode in ("RGB", "L", "CMYK"):
            for progressive in (False, True):
                for more in ({}, {"subsampling": 0}, {"subsampling": 2, "restart_marker_blocks": 5}, {"optimize": True, "restart_marker_rows": 1}):
                    data = io.BytesIO()
                    picture(r, size, mode).save(data, "JPEG", quality=r.choice([30, 75, 95]), progressive=progressive, **more)
                    out.append((f"{size[0]}x{size[1]} {mode}{' progressive' if progressive else ''} {more}", data.getvalue()))
    return out


def damage(r: random.Random, d: bytes) -> bytes:
    b = bytearray(d)
    kind = r.randrange(8)
    scan = d.find(b"\xff\xda")
    if kind == 0:
        return bytes(b[: r.randrange(2, len(b))])
    if kind == 1:
        at = r.randrange(scan, len(b))
        return bytes(b[:at] + b[at + r.randrange(1, 30) :])
    if kind == 2:
        return bytes(b[:-2])
    if kind == 3:
        return bytes(b + bytes(r.randrange(256) for _ in range(50)))
    if kind == 4:
        at = r.randrange(2, scan)
        b[at] = r.randrange(256)
    elif kind == 5:
        at = r.randrange(scan, len(b))
        b[at:at] = bytes(r.randrange(256) for _ in range(r.randrange(1, 9)))
    else:
        for _ in range(r.choice([1, 3])):
            b[r.randrange(scan, len(b))] = r.randrange(256)
    return bytes(b)


def complaints(qpdf: str, folder: pathlib.Path, files: dict[str, bytes]) -> set[str]:
    """The names of the files that libjpeg finds something wrong with."""
    out, places, number = bytearray(b"%PDF-1.5\n"), {}, 3
    kids = []
    names = {}
    for name, d in files.items():
        i, w, h, n = 2, 0, 0, 0
        while i + 9 < len(d) and not w:
            if d[i] == 0xFF and d[i + 1] in (0xC0, 0xC1, 0xC2):
                h, w, n = d[i + 5] * 256 + d[i + 6], d[i + 7] * 256 + d[i + 8], d[i + 9]
            elif d[i] == 0xFF and d[i + 1] not in (0, 1, 0xFF) and not 0xD0 <= d[i + 1] <= 0xD9:
                i += 2 + d[i + 2] * 256 + d[i + 3]
            else:
                i += 1
        space = {1: "/DeviceGray", 3: "/DeviceRGB"}.get(n, "/DeviceCMYK")
        names[number] = name
        places[number] = len(out)
        out += f"{number} 0 obj<</Type/XObject/Subtype/Image/Width {w}/Height {h}/ColorSpace{space}/BitsPerComponent 8/Filter/DCTDecode/Length {len(d)}>>stream\n".encode() + d + b"\nendstream endobj\n"
        number += 1
    objects = "".join(f"/I{k} {k} 0 R" for k in names)
    content = "".join(f"/I{k} Do " for k in names).encode()
    for body in (f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 9 9]/Contents {number + 1} 0 R/Resources<</XObject<<{objects}>>>>>>".encode(), b"<</Length %d>>stream\n%s\nendstream" % (len(content), content)):
        kids.append(number)
        places[number] = len(out)
        out += b"%d 0 obj" % number + body + b"\nendobj\n"
        number += 1
    for k, body in ((1, "<</Type/Catalog/Pages 2 0 R>>"), (2, f"<</Type/Pages/Count 1/Kids[{kids[0]} 0 R]>>")):
        places[k] = len(out)
        out += f"{k} 0 obj{body}\nendobj\n".encode()
    at = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % number + b"".join(b"%010d 00000 n \n" % places[k] for k in range(1, number)) + b"trailer<</Size %d/Root 1 0 R>>startxref\n%d\n%%%%EOF" % (number, at)
    path = folder / "all.pdf"
    path.write_bytes(out)
    run = subprocess.run([qpdf, "--check", path], capture_output=True, timeout=120)
    said = (run.stdout + run.stderr).decode("utf-8", "replace")
    bad = set()
    for line in said.splitlines():
        m = re.search(r"offset (\d+)", line)
        n = re.search(r"object (\d+) 0", line)
        if n and int(n[1]) in names:
            bad.add(names[int(n[1])])
        elif m:
            k = max((k for k in names if places[k] <= int(m[1])), default=None)
            if k:
                bad.add(names[k])
        elif "WARNING" in line or "ERROR" in line:
            sys.exit(f"cannot place: {line[:200]}")
    return bad


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--probe", default="build/type_probe")
    p.add_argument("--qpdf", default="qpdf")
    p.add_argument("--cases", type=int, default=600)
    p.add_argument("--first", type=int, default=0)
    a = p.parse_args()
    good = originals()
    files, source = {}, {}
    for k, (name, d) in enumerate(good):
        files[f"o{k}.jpg"], source[f"o{k}.jpg"] = d, (name, d)
    for k in range(a.first, a.first + a.cases):
        r = random.Random(k)
        name, d = r.choice(good)
        files[f"c{k}.jpg"], source[f"c{k}.jpg"] = damage(r, d), (name, d)
    failed = 0
    with tempfile.TemporaryDirectory() as t:
        folder = pathlib.Path(t)
        (folder / "in").mkdir()
        (folder / "out").mkdir()
        for name, d in files.items():
            (folder / "in" / name).write_bytes(d)
        run = subprocess.run([a.probe, "jpeg", folder / "out", *(folder / "in" / n for n in files)], capture_output=True, timeout=120)
        states = dict(line.split()[:2] for line in run.stdout.decode().splitlines())
        if run.returncode or set(states) != set(files):
            sys.exit(f"the probe failed: {run.returncode} {run.stderr[-300:]!r}")
        made = {n: (folder / "out" / n).read_bytes() for n, s in states.items() if s != "lost"}
        wrong_before = complaints(a.qpdf, folder, files)
        wrong_after = complaints(a.qpdf, folder, made)
        for n, s in states.items():
            what = None
            if n[0] == "o" and s != "whole":
                what = f"a good file is called {s}"
            elif n in wrong_after:
                what = f"{s}, but libjpeg finds something wrong"
            elif s == "whole" and n in wrong_before:
                what = "called whole, but libjpeg finds something wrong in the file"
            elif s == "partial" and files[n] == source[n][1][: len(files[n])]:
                # cut short: the rows that are there look the same
                x, y = (Image.open(io.BytesIO(v)).convert("RGB") for v in (made[n], source[n][1]))
                if x.size != y.size:
                    what = "another size"
                elif "progressive" not in source[n][0]:
                    rows = max(0, int(x.height * (len(files[n]) - files[n].find(b"\xff\xda")) / (len(source[n][1]) - files[n].find(b"\xff\xda"))) // 3 // 16 * 16 - 16)
                    if x.crop((0, 0, x.width, rows)).tobytes() != y.crop((0, 0, x.width, rows)).tobytes():
                        what = f"the first {rows} rows look different"
            if what:
                failed += 1
                if failed <= 12:
                    print(f"{n} ({source[n][0]}): {what}")
    count = collections.Counter(states.values())
    needless = sum(s in ("partial", "lost") and n not in wrong_before for n, s in states.items())
    print(f"{len(files)} files: {dict(count)}; libjpeg complains of {len(wrong_before)} as they were and of {len(wrong_after)} afterwards; {needless} called damaged only here; {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
