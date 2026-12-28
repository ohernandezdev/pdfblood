#!/usr/bin/env python3
"""Paints texts in many languages and compares what pdftotext and pdfblood read back with the source.

  python3 -I tools/extract_test.py --texts DIR [--family NAME]

Blanks and line ends do not count, for they depend on where lines end. Marks of direction that pdftotext adds do not either.
"""

import argparse
import pathlib
import re
import subprocess
import sys
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor


def plain(text: str) -> str:
    # soft hyphens are not drawn; directional marks are put in by pdftotext
    text = re.sub(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]", "", text)
    return "".join(unicodedata.normalize("NFC", text).split())


def one(job):
    probe, pdfblood, path, family = job
    source = path.read_text(encoding="utf-8").split("-----", 1)[-1]
    lines = [line.strip() for line in source.splitlines() if line.strip()][:120]
    with tempfile.TemporaryDirectory() as folder:
        text, pdf = f"{folder}/in.txt", f"{folder}/out.pdf"
        pathlib.Path(text).write_text("\n".join(lines) + "\n", encoding="utf-8")
        made = subprocess.run([probe, "page", text, pdf, family], capture_output=True, timeout=60)
        if made.returncode:
            return path.stem, "not painted", "not painted"
        want = plain("\n".join(lines))
        answers = []
        for command in (["pdftotext", pdf, "-"], [pdfblood, "text", pdf]):
            run = subprocess.run(command, capture_output=True, timeout=60)
            got = plain(run.stdout.decode("utf-8", "replace"))
            if command[0] == "pdftotext" and got != want and got.replace("-", "") == want.replace("-", ""):
                # it joins words at a hyphen that ends a line, also at one that belongs to the word
                got = want
            if got == want:
                answers.append("")
            else:
                at = next((i for i, (a, b) in enumerate(zip(want, got)) if a != b), min(len(want), len(got)))
                answers.append(f"at {at} of {len(want)}: want {want[at:at + 24]!r} got {got[at:at + 24]!r}; same characters: {sorted(want) == sorted(got)}")
        return path.stem, *answers


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", default="build/type_probe")
    parser.add_argument("--pdfblood", default="./pdfblood")
    parser.add_argument("--texts", required=True, type=pathlib.Path)
    parser.add_argument("--family", default="sans-serif")
    parser.add_argument("--languages", nargs="+", required=True)
    a = parser.parse_args()
    jobs = [(a.probe, a.pdfblood, a.texts / f"udhr_{name}.txt", a.family) for name in a.languages]
    good = [0, 0]
    with ThreadPoolExecutor(4) as pool:
        for name, poppler, own in pool.map(one, jobs):
            good[0] += not poppler
            good[1] += not own
            for who, answer in (("pdftotext", poppler), ("pdfblood", own)):
                if answer:
                    print(f"{name} {who}: {answer}")
    print(f"pdftotext {good[0]} of {len(jobs)}, pdfblood {good[1]} of {len(jobs)}")
    sys.exit(0 if good == [len(jobs)] * 2 else 1)


if __name__ == "__main__":
    main()
