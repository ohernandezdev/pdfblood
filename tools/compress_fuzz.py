#!/usr/bin/env python3
"""Damaged files for `compress`, `encrypt` and `decrypt`: no crash, no hang, no more memory than allowed, and nothing invalid is written.

    python3 -I tools/compress_fuzz.py [--binary ./pdfblood] [--cases 2000] [--seed 1] [--jobs 4] [--qpdf PATH] [--keep DIR] FILE...

Every FILE is a seed; without any, those under tests/cases, tests/pictures and tests/locked are taken. A case changes a seed in one to six
ways, makes it smaller in one of the ways that there are, or locks it and opens it again. What is written has to open again with as many
pages as were told, and qpdf has to find nothing wrong with it that is not wrong with the input, when it is there.
"""
import argparse
import collections
import concurrent.futures
import json
import os
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from images_forms_fuzz import damage  # noqa: E402
from processes import BIN  # noqa: E402

LIMIT = 30
WORD = "four words for this"
WAYS = [[], [], [], ["--for", "screen"], ["--for", "screen"], ["--for", "print"], ["--for", "archive"], ["--max-size", "20KB"], ["--max-size", "3KB", "--for", "screen"]]


def one(job):
    binary, qpdf, seed_path, number, keep = job
    rng = random.Random(number)
    data = damage(pathlib.Path(seed_path).read_bytes(), rng)
    folder = tempfile.mkdtemp(prefix="pdfblood-fuzz-")
    path, out = os.path.join(folder, "in.pdf"), os.path.join(folder, "out.pdf")
    trouble, status, runs = None, None, []

    def run(*args, word=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PDFBLOOD")} | ({"PDFBLOOD_PASSWORD": word} if word else {})
        r = subprocess.run([binary, *args], capture_output=True, timeout=LIMIT, env=env, stdin=subprocess.DEVNULL)
        runs.append(r)
        return r

    try:
        pathlib.Path(path).write_bytes(data)
        started = time.monotonic()
        locks = rng.random() < 0.25
        word = {"ghostscript": "clave"}.get(pathlib.Path(seed_path).stem, "una clave ñ larga") if "locked" in seed_path else None
        common = ["--json", "--break-signatures", "--max-memory", "1G"]
        r = run("encrypt", path, "-o", out, *common, word=WORD) if locks else run("compress", path, "-o", out, *rng.choice(WAYS), *common, word=word)
        status = r.returncode
        if status in (0, 6):
            told = json.loads(r.stdout)
            if told["bytes"] != os.path.getsize(out):
                trouble = "the size is not the one that is told"
            if locks:
                again = run("decrypt", out, "-o", os.path.join(folder, "open.pdf"), *common, word=WORD)
                if again.returncode not in (0, 6) or json.loads(again.stdout)["pages"] != told["pages"]:
                    trouble = f"what was locked does not open: {again.returncode} {again.stderr[-200:]}"
                out = os.path.join(folder, "open.pdf")
            kept = word if told.get("encrypted") and not locks else None
            if kept and json.loads(run("info", out).stdout)["page_count"] is not None:
                trouble = "the output is said to need the password and opens without it"
            info = run("info", out, word=kept)
            if info.returncode not in (0, 6) or json.loads(info.stdout)["page_count"] != told["pages"]:
                trouble = trouble or f"the output has other pages: {told['pages']}, {info.stdout[:80]} {info.stderr[-200:]}"
            if qpdf and not trouble:
                c = subprocess.run([qpdf, "--check", *([f"--password={kept}"] if kept else []), out], capture_output=True, timeout=60)
                if c.returncode == 2:
                    b = subprocess.run([qpdf, "--check", *([f"--password={word}"] if word else []), path], capture_output=True, timeout=60)
                    # content that is damaged stays so, and compress says it
                    told_so = b"damaged" in runs[0].stderr or locks and b"content stream" in c.stderr
                    # and qpdf may call an error in the output what it warns of in the input
                    errors = [line.rsplit(b": ", 1)[-1] for line in c.stderr.splitlines() if line.startswith(b"ERROR")]
                    known = errors and all(e in b.stderr for e in errors)
                    if b.returncode != 2 and status == 0 and not told_so and not known:
                        trouble = "qpdf: " + c.stderr.decode(errors="replace")[-300:]
        elif os.path.exists(out):
            trouble = "a file is left after an error"
        if any(name.startswith(".pdfblood") for name in os.listdir(folder)):
            trouble = "a temporary file is left"
        for r in runs:
            if r.returncode not in (0, 1, 2, 4, 5, 6):
                trouble = f"exit {r.returncode}: {r.stderr.decode(errors='replace')[-300:]}"
            elif b"of memory" in r.stderr:
                trouble = "more than 1 GB of memory"
        if not trouble and time.monotonic() - started > LIMIT * 0.7:
            trouble = f"{time.monotonic() - started:.1f} s"
    except subprocess.TimeoutExpired as e:
        trouble = f"no end after {LIMIT} s: {e.cmd[1:]}"
    except Exception as e:  # what cannot be parsed is a fault of the output
        trouble = f"{type(e).__name__}: {e}"
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if trouble and keep:
        pathlib.Path(keep, f"{number}.pdf").write_bytes(data)
    return number, os.path.basename(seed_path), status, trouble


def main():
    here = pathlib.Path(__file__).resolve().parent.parent
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("files", nargs="*")
    p.add_argument("--binary", default=BIN)
    p.add_argument("--cases", type=int, default=2000)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--qpdf", default=shutil.which("qpdf"))
    p.add_argument("--keep")
    a = p.parse_args()
    seeds = a.files or sorted(str(f) for d in ("cases", "pictures", "locked") for f in (here / "tests" / d).glob("*.pdf"))
    if a.keep:
        os.makedirs(a.keep, exist_ok=True)
    rng = random.Random(a.seed)
    jobs = [(os.path.abspath(a.binary), a.qpdf, rng.choice(seeds), a.seed * 10_000_000 + i, a.keep) for i in range(a.cases)]
    counts, bad = collections.Counter(), []
    with concurrent.futures.ProcessPoolExecutor(a.jobs) as pool:
        for number, seed, status, trouble in pool.map(one, jobs, chunksize=8):
            counts[status] += 1
            if trouble:
                bad.append((number, seed, trouble))
    print(f"{a.cases} cases from {len(seeds)} files; statuses {dict(sorted(counts.items(), key=str))}; {len(bad)} faults")
    for number, seed, trouble in bad[:40]:
        print(f"  {number} {seed}: {trouble}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
