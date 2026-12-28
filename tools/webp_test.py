#!/usr/bin/env python3
"""Packs random pictures as WebP in many ways and compares how we read them with how Pillow does, byte for byte. Then damages the files:
the reader has to end in time, with a picture or without.

  blood build pdfblood.probe.main -o build/type_probe
  .venv/bin/python tools/webp_test.py [--first 0] [--cases 300] [--jobs 4]
"""

import argparse
import concurrent.futures
import io
import math
import pathlib
import random
import subprocess
import tempfile

from PIL import Image

PROBE = "build/type_probe"


def picture(r: random.Random) -> Image.Image:
    w, h = r.choice([(1, 1), (2, 3), (16, 16), (17, 33), (r.randrange(1, 90), r.randrange(1, 90)), (r.randrange(90, 260), r.randrange(90, 200))])
    kind, a, b, c = r.randrange(5), r.uniform(0.01, 0.3), r.uniform(0.01, 0.3), r.randrange(1, 40)
    colors = [tuple(r.randrange(256) for _ in range(3)) for _ in range(r.choice([1, 2, 4, 9, 16, 17, 200]))]

    def place(x: int, y: int) -> tuple:
        if kind == 0:
            return tuple(r.randrange(256) for _ in range(3))
        if kind == 1:
            return colors[(x // c + y // c * 3) % len(colors)]
        wave = 127 + 120 * math.sin(x * a) * math.cos(y * b)
        if kind == 2:
            return int(wave), int(255 * x / w), int(255 * y / h)
        noise = r.randrange(-c, c + 1)
        return tuple(max(0, min(255, int(wave * f + noise))) for f in (1, 0.8, 0.5))

    im = Image.new("RGB", (w, h))
    im.putdata([place(x, y) for y in range(h) for x in range(w)])
    if r.random() < 0.5:
        clear = r.choice([lambda x, y: (x * 3 + y) % 256, lambda x, y: 255 * ((x // 9 + y // 7) % 3 > 0), lambda x, y: r.randrange(256)])
        alpha = Image.new("L", (w, h))
        alpha.putdata([clear(x, y) for y in range(h) for x in range(w)])
        im.putalpha(alpha)
    return im


def packed(r: random.Random) -> bytes:
    out = io.BytesIO()
    im = picture(r)
    if r.random() < 0.45:
        im.save(out, "WEBP", lossless=True, method=r.randrange(7), quality=r.randrange(101), exact=r.random() < 0.5)
    else:
        im.save(out, "WEBP", method=r.randrange(7), quality=r.choice([0, 1, 20, 50, 80, 95, 100]), alpha_quality=r.choice([100, 100, 60, 5]))
    return out.getvalue()


def one(number: int) -> str | None:
    r = random.Random(number)
    data = packed(r)
    with tempfile.TemporaryDirectory() as name:
        source, target = pathlib.Path(name) / "a.webp", pathlib.Path(name) / "a.pam"
        source.write_bytes(data)
        run = subprocess.run([PROBE, "webp", source, target], capture_output=True, timeout=30)
        want = Image.open(io.BytesIO(data)).convert("RGBA")
        if run.returncode or target.read_bytes().split(b"ENDHDR\n", 1)[1] != want.tobytes():
            return f"case {number}: {want.size} is not read as Pillow does ({run.stderr.decode(errors='replace').strip()[:200]})"
        for _ in range(4):
            bad = bytearray(data)
            for _ in range(r.choice([1, 2, 6])):
                bad[r.choice([r.randrange(len(bad)), min(len(bad) - 1, r.randrange(12, 60))])] = r.randrange(256)
            source.write_bytes(bad[: r.randrange(12, len(bad))] if r.random() < 0.3 else bad)
            run = subprocess.run([PROBE, "webp", source], capture_output=True, timeout=30)
            if run.returncode not in (0, 1):
                return f"case {number}: a damaged file stops the program: {run.stderr.decode(errors='replace')[:300]}"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--cases", type=int, default=300)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        bad = [x for x in pool.map(one, range(args.first, args.first + args.cases)) if x]
    print("\n".join(bad[:10]))
    print(f"{args.cases} WebP pictures, {len(bad)} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
