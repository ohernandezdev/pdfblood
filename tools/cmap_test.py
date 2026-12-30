#!/usr/bin/env python3
"""Asks every predefined character map for every code of one to four bytes, and every map from CIDs to characters for every CID, and
compares the answers with tests/cmaps.txt: for each map how many codes it has, and a digest of what they stand for.

  blood build pdfblood.probes.main -o build/probes
  python3 -I tools/cmap_test.py build/probes [--record]

--record writes the file anew, for a new version of Adobe's data: look at the difference before you believe it.
"""

import concurrent.futures
import pathlib
import subprocess
import sys

KNOWN = pathlib.Path(__file__).resolve().parent.parent / "tests" / "cmaps.txt"
PARTS = 4


def part(k: int) -> list[str]:
    return subprocess.run([sys.argv[1], "cmaps", str(k), str(PARTS)], capture_output=True, text=True, check=True, timeout=300).stdout.splitlines()


def main() -> int:
    with concurrent.futures.ThreadPoolExecutor(PARTS) as pool:
        got = sorted(line for lines in pool.map(part, range(PARTS)) for line in lines)
    if "--record" in sys.argv:
        KNOWN.write_text("\n".join(got) + "\n")
    want = KNOWN.read_text().splitlines()
    for line in sorted(set(want) ^ set(got)):
        print("missing" if line in want else "instead", line)
    print(f"character maps: {len(got)} maps, {sum(int(line.split()[1]) for line in got):,} codes, {len(set(want) - set(got))} other than before")
    return got != want


if __name__ == "__main__":
    sys.exit(main())
