"""Compares what the Python package gives with what the command prints, on every PDF of some folders.

  PDFBLOOD_BINARY=./pdfblood PYTHONPATH=python python3 python/tests/compare.py [--part 1/4] FOLDER...

Text, words and tables of every page, asked for page by page and side by side as a program would, have to be the same as
those of `pdfblood COMMAND --json FILE`; so do the pages that go on with a table of the page before, the pages that
are reported as damaged, and the files that cannot be opened.
"""

import argparse
import json
import os
import pathlib
import subprocess
import sys
import warnings

import pdfblood


def command(what: str, path: pathlib.Path) -> "tuple[dict, int]":
    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
    run = subprocess.run([pdfblood.find_program(), what, "--json", str(path)], capture_output=True, env=env)
    return (json.loads(run.stdout) if run.stdout else {}), run.returncode


def get(call):
    try:
        return call()
    except pdfblood.PdfbloodError as error:
        return f"error {error.code}"


def differences(path: pathlib.Path) -> "tuple[int, list[str]]":
    want = {what: command(what, path) for what in ("text", "words", "tables")}
    try:
        pdf = pdfblood.open(path)
    except pdfblood.PdfbloodError as error:
        refused = all(status in (4, 5) for _, status in want.values())
        return 0, [] if refused else [f"open: {error}"]
    wrong = []
    with pdf:
        pages = {what: value.get("pages", []) for what, (value, _) in want.items()}
        if any(len(p) != len(pdf.pages) for p in pages.values()):
            return 0, ["the number of pages differs"]
        for n, page in enumerate(pdf.pages):
            for what, call in (("text", page.extract_text), ("words", page.extract_words), ("tables", page.extract_tables)):
                one = pages[what][n]
                expected = one[what] if what in one else f"error {one['error']['code']}"
                if get(call) != expected:
                    wrong.append(f"page {n + 1}: {what} differs")
            if get(lambda: page.continues_page) != pages["tables"][n].get("continues_page"):
                wrong.append(f"page {n + 1}: continues_page differs")
        broken = {f"page {p['page']}: {p['error']['message']}" for list_ in pages.values() for p in list_ if "error" in p and len(p) > 2}
        said = {m.text for m in pdf.messages if m.kind == "error"}
        if not broken <= said:
            wrong.append(f"not reported: {sorted(broken - said)[:3]}")
        if any(status == 6 for _, status in want.values()) and not said:
            wrong.append("the command ends with status 6 and nothing was said")
        return len(pdf.pages), wrong


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--part", default="1/1")
    parser.add_argument("folders", nargs="+", type=pathlib.Path)
    args = parser.parse_args()
    warnings.simplefilter("ignore")
    part, parts = map(int, args.part.split("/"))
    files = sorted(p for folder in args.folders for p in folder.rglob("*.pdf") if p.is_file())[part - 1 :: parts]
    pages = bad = opened = 0
    for path in files:
        count, wrong = differences(path)
        pages += count
        opened += count > 0
        bad += bool(wrong)
        for line in wrong[:5]:
            print(f"{path}: {line}")
    print(f"{len(files)} files, {opened} of them opened, {pages} pages; {bad} files differ")
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
