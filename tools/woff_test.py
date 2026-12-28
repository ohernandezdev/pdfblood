#!/usr/bin/env python3
"""Checks the readers of Brotli, WOFF and WOFF 2 against the packages brotli and fonttools.

  .venv/bin/python tools/woff_test.py --fonts FILE... [--data FILE...]
"""

import argparse
import io
import pathlib
import random
import subprocess
import sys
import tempfile
import uuid

import brotli
from concurrent.futures import ThreadPoolExecutor

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont


def run(mode: str, data: bytes, folder: str):
    name = uuid.uuid4().hex
    a, b = pathlib.Path(folder, name + ".in"), pathlib.Path(folder, name + ".out")
    a.write_bytes(data)
    done = subprocess.run(["build/type_probe", mode, a, b], capture_output=True, timeout=30)
    return b.read_bytes() if done.returncode == 0 else done.returncode


def shape(glyphs, name):
    pen = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(pen)
    return pen.value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fonts", nargs="+", required=True)
    parser.add_argument("--data", nargs="*", default=[])
    a = parser.parse_args()
    bad = streams = 0
    chance = random.Random(3)
    with tempfile.TemporaryDirectory() as folder:
        samples = [b"", b"a", b"The time of the information about this website and the following. " * 40, bytes(range(256)) * 30,
                   chance.randbytes(70000), bytes(200000), "Ελληνικά и русский текст, 中文 ".encode() * 300]
        samples += [pathlib.Path(f).read_bytes()[:150_000] for f in a.data]
        jobs = [(i, q, w, m) for i in range(len(samples)) for q in range(12) for w in (10, 16, 22, 24) for m in ((0, 1, 2) if q == 11 else (0,))]
        with ThreadPoolExecutor(4) as pool:
            def one(job):
                i, quality, window, mode = job
                return run("brotli", brotli.compress(samples[i], quality=quality, lgwin=window, mode=mode), folder) == samples[i]
            for job, good in zip(jobs, pool.map(one, jobs)):
                streams += 1
                if not good:
                    bad += 1
                    print("sample {}, quality {}, window {}, mode {}: differs".format(*job))
        print(f"brotli: {streams - bad} of {streams} streams")
        fonts = 0
        for path in a.fonts:
            for flavor in ("woff", "woff2"):
                fonts += 1
                font = TTFont(path)
                font.flavor = flavor
                packed = io.BytesIO()
                font.save(packed)
                got = run("woff", packed.getvalue(), folder)
                if isinstance(got, int):
                    bad += 1
                    print(f"{path}: {flavor} is refused ({got})")
                    continue
                x, y = TTFont(path), TTFont(io.BytesIO(got))
                order, names = x.getGlyphOrder(), y.getGlyphOrder()
                full, own = x.getGlyphSet(), y.getGlyphSet()
                step = max(1, len(order) // 400)
                off = [n for n in range(0, len(order), step)
                       if shape(full, order[n]) != shape(own, names[n]) or x["hmtx"][order[n]] != y["hmtx"][names[n]]]
                if off or x.getBestCmap().keys() != y.getBestCmap().keys():
                    bad += 1
                    print(f"{path}: {flavor}: {len(off)} glyphs differ, the first is {off[:1]}")
        print(f"{fonts} fonts packed and read")
    print("all good" if not bad else f"{bad} wrong")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
