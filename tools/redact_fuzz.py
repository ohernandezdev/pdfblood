#!/usr/bin/env python3
"""Damaged files for `redact`: no crash, no hang, and a file that is written is whole and does not say what was removed.

    python3 -I tools/redact_fuzz.py [--binary ./pdfblood] [--cases 1500] [--seed 1] [--jobs 4] [--qpdf PATH] [--keep DIR] [FILE...]

Every FILE is a seed; without any, the documents of redact_test.py are taken. A case changes a seed in one to six ways and
removes a name and a number, a box or all personal data from it. What is written is read with the strict reader of
pdf_reader.py, by pdfblood, and by qpdf when it is there."""

import argparse
import collections
import concurrent.futures
import os
import pathlib
import random
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import redact_test as made  # noqa: E402
from images_forms_fuzz import damage  # noqa: E402
from pdf_reader import Pdf  # noqa: E402
from processes import BIN  # noqa: E402

LIMIT = 20
WAYS = [["--text", made.A[0], "--text", made.A[1]]] * 5 + [["--area", "1:60,60,400,400"], ["--profile", "all", "--sure", "low", "--mark", "label"], ["--text", made.A[0], "--keep-places"]]


def one(job):
    binary, qpdf, seed_path, number, keep = job
    rng = random.Random(number)
    data = damage(pathlib.Path(seed_path).read_bytes(), rng)
    way = rng.choice(WAYS)
    folder = pathlib.Path(tempfile.mkdtemp(prefix="pdfblood-fuzz-"))
    trouble, status = None, None
    try:
        (folder / "in.pdf").write_bytes(data)
        out = folder / "out.pdf"
        r = subprocess.run([binary, "redact", folder / "in.pdf", *way, "-o", out, "--max-memory", "400M"], capture_output=True, timeout=LIMIT)
        status = r.returncode
        said = (r.stdout + r.stderr).lower()
        if status not in (0, 2, 3, 4, 5, 6):
            trouble = f"status {status}: {r.stderr[-200:]}"
        elif status in (0, 6) and not out.exists():
            trouble = "no output and no error"
        elif status not in (0, 6) and out.exists():
            trouble = "an output in spite of an error"
        elif any(w.lower().encode() in said for w in made.A):
            trouble = "a message says the value"
        elif out.exists():
            new = out.read_bytes()
            pdf = Pdf(new)
            parts = [new]
            for _, value in made.objects(pdf):
                parts.append(repr(value).encode("latin1", "replace"))
                if hasattr(value, "data"):
                    parts.append(value.data())
            whole = b"\n".join(parts).lower()
            if len(way) == 4 and any(re.search(rb"(?<![a-z0-9])" + re.escape(w.lower().encode()) + rb"(?![a-z0-9])", whole) for w in made.A):
                trouble = "the value is still there"
            again = subprocess.run([binary, "text", out, "--max-memory", "400M"], capture_output=True, timeout=LIMIT)
            if again.returncode not in (0, 6):
                trouble = f"not read again: {again.stderr[-200:]}"
            if qpdf:
                q = subprocess.run([qpdf, "--check", out], capture_output=True, timeout=LIMIT)
                # a form whose fields lead to each other or to something else does so in the new file too
                own = [w for w in q.stderr.splitlines() if b"WARNING" in w and b"while traversing /AcroForm" not in w and b"not reachable from /AcroForm" not in w]
                if q.returncode not in (0, 3) or own:
                    trouble = f"qpdf: {q.stderr[-200:]}"
    except subprocess.TimeoutExpired:
        trouble = "takes too long"
    except Exception as e:
        trouble = f"not whole: {e!r}"
    if trouble and keep:
        shutil.copy(folder / "in.pdf", pathlib.Path(keep) / f"{number}.pdf")
    shutil.rmtree(folder, ignore_errors=True)
    return number, seed_path, " ".join(way), status, trouble


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--binary", default=str(BIN))
    p.add_argument("--cases", type=int, default=1500)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--qpdf", default=shutil.which("qpdf"))
    p.add_argument("--keep")
    p.add_argument("files", nargs="*")
    o = p.parse_args()
    if not o.files:
        folder = made.ROOT / "build" / "redact-fuzz"
        folder.mkdir(parents=True, exist_ok=True)
        made.WORK = folder
        for name, build in made.DOCUMENTS.items():
            build(*made.A).write(f"{name}.pdf")
            o.files.append(str(folder / f"{name}.pdf"))
    if o.keep:
        os.makedirs(o.keep, exist_ok=True)
    rng = random.Random(o.seed)
    jobs = [(o.binary, o.qpdf, rng.choice(o.files), o.seed * 1_000_000 + i, o.keep) for i in range(o.cases)]
    states, bad = collections.Counter(), 0
    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        for number, seed, way, status, trouble in pool.map(one, jobs):
            states[status] += 1
            if trouble:
                bad += 1
                if bad <= 20:
                    print(f"{number} {os.path.basename(seed)} {way}: {trouble}")
    print(f"redact on {o.cases} damaged files: {bad} in trouble; by status {dict(sorted(states.items(), key=str))}")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
