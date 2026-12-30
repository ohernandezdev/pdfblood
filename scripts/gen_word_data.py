#!/usr/bin/env python3
"""Writes pdfdata/src/safe_words.blood: words that name nobody. They are those that the Code of Federal Regulations writes in small
letters, which is the language of offices, banks, schools and medicine, and the names of medicines in the National Drug Code Directory
of the Food and Drug Administration. Both are works of the federal government of the United States and free of copyright there
(17 U.S.C. 105).

    python3 scripts/gen_word_data.py FOLDER NAMES DRUGS
                                    with the titles as CFR-2025-title-N.zip from
                                                https://www.govinfo.gov/bulkdata/CFR/2025/
                                    and the files of names that scripts/gen_name_data.py takes
                                    and ndctext.zip from
                                                https://www.accessdata.fda.gov/cder/ndctext.zip

A word counts when it stands three times in small letters in two titles or more. One that is a first name or a surname as well needs fifty times in four titles, and has to be small more often than not. Of the names of medicines
those words count that stand in three entries or more and are no name of a person."""

import collections
import csv
import html
import io
import pathlib
import re
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor

from word_table import literal, table

TITLES = (5, 7, 8, 10, 12, 16, 17, 20, 21, 24, 26, 27, 28, 29, 34, 38, 42, 45, 48, 49)
WORD = re.compile("[A-Za-z][A-Za-z']*")


def count(path: pathlib.Path) -> tuple[collections.Counter[str], collections.Counter[str]]:
    """How often each word stands in one title in small letters, and with a capital where no sentence begins."""
    small: collections.Counter[str] = collections.Counter()
    large: collections.Counter[str] = collections.Counter()
    with zipfile.ZipFile(path) as file:
        for name in file.namelist():
            if not name.endswith(".xml"):
                continue
            text = html.unescape(re.sub("<[^>]+>", " ", file.read(name).decode("utf-8", "replace")))
            for m in WORD.finditer(text):
                word = m.group().strip("'").replace("'", "")
                if word.islower():
                    small[word] += 1
                elif word[:1].isupper() and text[max(0, m.start() - 2) : m.start()].strip()[-1:] not in tuple(".:;\u2014("):
                    large[word.lower()] += 1
    return small, large


def main() -> None:
    folder, names, drugs = (pathlib.Path(a) for a in sys.argv[1:4])
    small: collections.Counter[str] = collections.Counter()
    large: collections.Counter[str] = collections.Counter()
    titles: collections.Counter[str] = collections.Counter()
    with ProcessPoolExecutor() as pool:
        for one, two in pool.map(count, [folder / f"CFR-2025-title-{n}.zip" for n in TITLES]):
            small += one
            large += two
            titles.update(one.keys())
    people = {line.split()[0].lower() for file in ("dist.female.first", "dist.male.first") for line in (names / file).read_text().splitlines()}
    people |= {re.sub("[^a-z]", "", row["nm"].lower()) for row in csv.DictReader((names / "newborns.csv").open())}
    people |= {row[0].lower() for row in list(csv.reader((names / "Names_2010Census.csv").open(encoding="latin-1")))[1:20_001]}
    words = set()
    for word, n in small.items():
        if len(word) < 2:
            continue
        if n >= 50 and titles[word] >= 4 and n >= large[word] if word in people else n >= 3 and titles[word] >= 2:
            words.add(word)
    medicines: collections.Counter[str] = collections.Counter()
    with zipfile.ZipFile(drugs) as file:
        rows = csv.DictReader(io.TextIOWrapper(file.open("product.txt"), "utf-8", "replace"), delimiter="\t", quoting=csv.QUOTE_NONE)
        for row in rows:
            medicines.update(w.lower() for key in ("PROPRIETARYNAME", "NONPROPRIETARYNAME") for w in re.findall("[A-Za-z]{4,}", row.get(key) or ""))
    words |= {word for word, n in medicines.items() if n >= 3 and word not in people}
    starts, steps = table(words, 1024, 27, 12)
    pathlib.Path("pdfdata/src/safe_words.blood").write_text(f'''// Written by scripts/gen_word_data.py from the Code of Federal Regulations (govinfo.gov) and the National Drug Code Directory (fda.gov).
// Do not edit.
namespace pdfdata

/// {len(words)} words that name nobody.
pub const SAFE_STARTS: [u8; {len(starts)}] = b"{literal(starts)}"
pub const SAFE_STEPS: [u8; {len(steps)}] = b"{literal(steps)}"
''')
    print(len(words), "words,", len(starts) + len(steps), "bytes")


if __name__ == "__main__":
    main()
