#!/usr/bin/env python3
"""Runs the Unicode test files for line breaking and bidirectional order against type_probe.

  python3 -I tools/type_test.py --probe build/type_probe --ucd DIR
"""

import argparse
import pathlib
import subprocess
import sys
import tempfile


def probe(binary: str, mode: str, lines: list[str]) -> list[str]:
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
        f.write("\n".join(lines) + "\n")
        f.flush()
        out = subprocess.run([binary, mode, f.name], capture_output=True, check=True, timeout=100)
    return out.stdout.decode().splitlines()


def breaks(binary: str, ucd: pathlib.Path) -> int:
    cases, wanted = [], []
    for line in (ucd / "LineBreakTest.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            parts = line.split()
            cases.append(" ".join(parts[1::2]))
            wanted.append("".join("1" if p == "÷" else "0" for p in parts[0::2]))
    got = [g.replace("2", "1") for g in probe(binary, "breaks", cases)]
    wrong = [(c, w, g) for c, w, g in zip(cases, wanted, got) if w != g]
    print(f"line breaking: {len(cases) - len(wrong)} of {len(cases)}")
    for c, w, g in wrong[:20]:
        print("  ", c, "want", w, "got", g)
    return len(wrong) + abs(len(got) - len(cases))


def compare_bidi(binary: str, name: str, cases: list[str], wanted: list[str]) -> int:
    got = probe(binary, "bidi", cases)
    wrong = [(c, w, g) for c, w, g in zip(cases, wanted, got) if w != g]
    print(f"{name}: {len(cases) - len(wrong)} of {len(cases)}")
    for c, w, g in wrong[:12]:
        print("  ", c, "want", w, "got", g)
    return len(wrong) + abs(len(got) - len(cases))


def spaced(values: list[str]) -> str:
    return "".join(v + " " for v in values)


def bidi_characters(binary: str, ucd: pathlib.Path) -> int:
    cases, wanted = [], []
    for line in (ucd / "BidiCharacterTest.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            text, base, level, levels, order = line.split(";")
            cases.append(f"{base} {text}")
            wanted.append(f"{level}|{spaced(levels.split())}|{spaced(order.split())}")
    return compare_bidi(binary, "bidirectional, characters", cases, wanted)


# one character of each class
SAMPLES = dict(L="41", R="5D0", AL="627", EN="30", ES="2B", ET="24", AN="661", CS="2C", NSM="300", BN="AD", B="2029",
               S="9", WS="20", ON="21", LRE="202A", LRO="202D", RLE="202B", RLO="202E", PDF="202C", LRI="2066",
               RLI="2067", FSI="2068", PDI="2069")


def bidi_classes(binary: str, ucd: pathlib.Path) -> int:
    cases, wanted = [], []
    levels = order = ""
    for line in (ucd / "BidiTest.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line.startswith("@Levels:"):
            levels = spaced(line[8:].split())
        elif line.startswith("@Reorder:"):
            order = spaced(line[9:].split())
        elif line and not line.startswith("@"):
            text, bits = line.split(";")
            for bit, base in ((1, 2), (2, 0), (4, 1)):
                if int(bits, 16) & bit:
                    cases.append(f"{base} " + " ".join(SAMPLES[t] for t in text.split()))
                    wanted.append(f"{levels}|{order}")
    got = [g.split("|", 1)[1] for g in probe(binary, "bidi", cases)]
    wrong = [(c, w, g) for c, w, g in zip(cases, wanted, got) if w != g]
    print(f"bidirectional, classes: {len(cases) - len(wrong)} of {len(cases)}")
    for c, w, g in wrong[:12]:
        print("  ", c, "want", w, "got", g)
    return len(wrong) + abs(len(got) - len(cases))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", default="build/type_probe")
    parser.add_argument("--ucd", required=True, type=pathlib.Path)
    a = parser.parse_args()
    wrong = breaks(a.probe, a.ucd) + bidi_characters(a.probe, a.ucd) + bidi_classes(a.probe, a.ucd)
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
