#!/usr/bin/env python3
"""Writes src/data/person_names.blood: the most frequent first names and surnames of the United States, from the files of the 1990
census. They are works of the federal government and free of copyright.

    python3 scripts/gen_name_data.py FOLDER     with dist.female.first, dist.male.first and dist.all.last from
                                                https://www2.census.gov/topics/genealogy/1990surnames/"""

import pathlib
import sys

folder = pathlib.Path(sys.argv[1])


def names(file: str, least: float) -> list[tuple[float, str]]:
    rows = [line.split() for line in (folder / file).read_text().splitlines()]
    return [(float(r[1]), r[0].lower()) for r in rows if float(r[1]) >= least and len(r[0]) > 2]


# rarer ones too, as they are what tells a name in a list; and surnames of half of all people
first = {n for f, n in names("dist.female.first", 0.002) + names("dist.male.first", 0.002)}
last = {n for f, n in names("dist.all.last", 0.008)}
out = f'''// Written by scripts/gen_name_data.py from the files of the 1990 census (census.gov, public domain). Do not edit.
namespace pdfblood

/// {len(first)} first names, and {len(last)} surnames.
pub const FIRST_NAMES: str = "{" ".join(sorted(first))}"

pub const SURNAMES: str = "{" ".join(sorted(last))}"
'''
pathlib.Path("src/data/person_names.blood").write_text(out)
print(len(first), len(last), len(out))
