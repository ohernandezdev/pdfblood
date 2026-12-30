#!/usr/bin/env python3
"""Compares the glyphs and places of whole texts, word by word, with HarfBuzz.

  .venv/bin/python tools/shape_test.py --texts DIR [--fonts FILE...] [--show N]

DIR holds plain UTF-8 texts named udhr_LANGUAGE.txt (the Universal Declaration of Human Rights in many languages, from
https://efele.net/udhr). Needs the Python package uharfbuzz.
"""

import argparse
import collections
import pathlib
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

import uharfbuzz as hb

# file: script, language for HarfBuzz, language system of OpenType, right to left
LANGUAGES = {
    "eng": ("Latn", "en", "ENG"), "fra": ("Latn", "fr", "FRA"), "deu_1996": ("Latn", "de", "DEU"),
    "spa": ("Latn", "es", "ESP"), "por_PT": ("Latn", "pt", "PTG"), "ita": ("Latn", "it", "ITA"),
    "nld": ("Latn", "nl", "NLD"), "pol": ("Latn", "pl", "PLK"), "ces": ("Latn", "cs", "CSY"),
    "slk": ("Latn", "sk", "SKY"), "hun": ("Latn", "hu", "HUN"), "tur": ("Latn", "tr", "TRK"),
    "vie": ("Latn", "vi", "VIT"), "ron_2006": ("Latn", "ro", "ROM"), "dan": ("Latn", "da", "DAN"),
    "swe": ("Latn", "sv", "SVE"), "fin": ("Latn", "fi", "FIN"), "isl": ("Latn", "is", "ISL"),
    "lit": ("Latn", "lt", "LTH"), "cat": ("Latn", "ca", "CAT"), "mlt": ("Latn", "mt", "MTS"),
    "yor": ("Latn", "yo", "YBA"), "azj_latn": ("Latn", "az", "AZE"),
    "ell_monotonic": ("Grek", "el", "ELL"), "ell_polytonic": ("Grek", "el-polyton", "PGR"),
    "rus": ("Cyrl", "ru", "RUS"), "ukr": ("Cyrl", "uk", "UKR"), "bul": ("Cyrl", "bg", "BGR"),
    "srp_cyrl": ("Cyrl", "sr", "SRB"), "mkd": ("Cyrl", "mk", "MKD"), "kaz": ("Cyrl", "kk", "KAZ"),
    "hye": ("Armn", "hy", "HYE"), "kat": ("Geor", "ka", "KAT"), "heb": ("Hebr", "he", "IWR"),
    "arb": ("Arab", "ar", "ARA"), "pes_1": ("Arab", "fa", "FAR"), "urd": ("Arab", "ur", "URD"),
    "jpn": ("Hira", "ja", "JAN"), "cmn_hans": ("Hani", "zh-hans", "ZHS"), "cmn_hant": ("Hani", "zh-hant", "ZHT"),
    "kor": ("Hang", "ko", "KOR"), "tha": ("Thai", "th", "THA"), "lao": ("Laoo", "lo", "LAO"),
    "hin": ("Deva", "hi", "HIN"), "mar": ("Deva", "mr", "MAR"), "nep": ("Deva", "ne", "NEP"), "san": ("Deva", "sa", "SAN"),
    "ben": ("Beng", "bn", "BEN"), "pan": ("Guru", "pa", "PAN"), "guj": ("Gujr", "gu", "GUJ"), "tam": ("Taml", "ta", "TAM"),
    "tel": ("Telu", "te", "TEL"), "kan": ("Knda", "kn", "KAN"), "mal": ("Mlym", "ml", "MAL"), "mal_chillus": ("Mlym", "ml", "MAL"),
}
LEFTWARD = {"Hebr", "Arab"}
BLOCKS = {"Deva": 0x900, "Beng": 0x980, "Guru": 0xA00, "Gujr": 0xA80, "Orya": 0xB00, "Taml": 0xB80, "Telu": 0xC00, "Knda": 0xC80, "Mlym": 0xD00}


def words(path: pathlib.Path, most: int) -> list[str]:
    text = path.read_text(encoding="utf-8").split("-----", 1)[-1]
    found = dict.fromkeys(text.split())
    # and some lines, whose blanks take part in kerning
    for line in list(text.splitlines())[2:400:9]:
        found.setdefault(line.strip()[:60])
    return [w for w in found if w][:most]


def made(script: str, chars: list[int], count: int) -> list[str]:
    """Words of the scripts of India that nobody would write: letters, signs and joiners by chance, some in the order of real syllables."""
    r = random.Random(script)
    first = BLOCKS[script]
    own = [c for c in chars if first <= c < first + 0x80 or 0x1CD0 <= c < 0x1D00 or c in (0x200C, 0x200D, 0x25CC, 0xA0, 0x2D, 0x964)] + [0x200C, 0x200D]
    letters = [c for c in own if first + 0x15 <= c <= first + 0x39]
    signs = [c for c in own if first + 0x3E <= c <= first + 0x4C or first + 0x55 <= c <= first + 0x57 or c - first in (0x62, 0x63)]
    halant, ra = first + 0x4D, first + 0x30
    out = []
    for k in range(count):
        if k % 3 == 0:
            out.append("".join(chr(r.choice(own)) for _ in range(r.randrange(1, 8))))
            continue
        w = []
        for _ in range(r.choice([1, 1, 2])):
            if r.random() < 0.25:
                w += [ra, halant] + ([0x200D] if r.random() < 0.1 else [])
            for _ in range(r.choice([0, 0, 1, 1, 2, 3])):
                w += [r.choice(letters)] + ([first + 0x3C] if r.random() < 0.1 else []) + [halant] + ([r.choice([0x200C, 0x200D])] if r.random() < 0.15 else [])
            w += [r.choice(letters)] + ([first + 0x3C] if r.random() < 0.1 else [])
            w += [r.choice(signs) for _ in range(r.choice([0, 1, 1, 1, 2]))] + ([halant] if r.random() < 0.1 else [])
            w += [first + r.choice([1, 2, 3])] if r.random() < 0.3 else []
        out.append("".join(chr(c) for c in w if c in chars or c in (0x200C, 0x200D)))
    return [w for w in out if w]


def ours(probe: str, lines: list[str]) -> list[str]:
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
        f.write("\n".join(lines) + "\n")
        f.flush()
        run = subprocess.run([probe, "shape", f.name], capture_output=True, timeout=100)
    if run.returncode:
        sys.exit(f"probe failed: {run.returncode} {run.stderr[-300:]!r} {lines[0]}")
    return run.stdout.decode().splitlines()


def theirs(font, word: str, script: str, language: str, features: dict) -> str:
    buffer = hb.Buffer()
    buffer.add_codepoints([ord(c) for c in word])
    buffer.script = script
    buffer.language = language
    buffer.direction = "rtl" if script in LEFTWARD else "ltr"
    hb.shape(font, buffer, features)
    glyphs = list(zip(buffer.glyph_infos, buffer.glyph_positions))
    if script in LEFTWARD:
        glyphs.reverse()
    return "".join(f"{i.codepoint},{p.x_advance},{p.x_offset},{p.y_offset} " for i, p in glyphs)


def one_font(job):
    probe, path, index, texts, most, features, letters, weight, chance = job
    blob = hb.Blob.from_file_path(path)
    face = hb.Face(blob, index)
    font = hb.Font(face)
    if weight:
        font.set_variations({"wght": weight, "opsz": 16})
    known = set(face.unicodes)
    lines = [f"F\t{path}\t{index}".replace("F\t", "F \t")]
    if weight:
        lines[0] += f"\t{weight}"
    cases = []
    lacking = 0
    languages = {s: (s, "und", "dflt") for s in BLOCKS} if chance else LANGUAGES
    for name, (script, language, system) in languages.items():
        file = pathlib.Path(texts) / f"udhr_{name}.txt"
        if letters and script not in letters:
            continue
        if chance and BLOCKS[script] + 0x15 not in known:
            continue
        chosen = made(script, sorted(known), chance) if chance else words(file, most)
        # a font that lacks most of a language is not used for it
        chars = {c for w in chosen for c in w if c.isalpha()}
        if not chance and len([c for c in chars if ord(c) in known]) < 0.8 * len(chars):
            continue
        extra = " " + ",".join(f"{k}={int(v)}" for k, v in features.items()) if features else ""
        lines.append(f"S {script} {(system + '    ')[:4].replace(' ', '_')} {int(script in LEFTWARD)}{extra}")
        for w in chosen:
            want = theirs(font, w, script, language, features)
            if any(g.startswith("0,") for g in want.split()):
                # a character the font does not have: layout takes the word from another font
                lacking += 1
                continue
            lines.append(" ".join(f"{ord(c):X}" for c in w))
            cases.append((name, w, want))
    got = ours(probe, lines) if cases else []
    if len(got) != len(cases):
        sys.exit(f"{path}: {len(got)} answers to {len(cases)} words")
    bad = [(name, w, want, g) for (name, w, want), g in zip(cases, got) if want != g]
    return path, index, len(cases), bad, collections.Counter(c[0] for c in cases), lacking


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", default="build/type_probe")
    parser.add_argument("--texts", required=True)
    parser.add_argument("--fonts", nargs="+", required=True, help="FILE or FILE#INDEX")
    parser.add_argument("--most", type=int, default=600, help="words for each language")
    parser.add_argument("--features", default="", help="for example liga=0,smcp=1")
    parser.add_argument("--scripts", default="", help="only these, for example Latn,Arab")
    parser.add_argument("--weight", type=int, default=0, help="for variable fonts")
    parser.add_argument("--chance", type=int, default=0, help="so many words made by chance, instead of the texts, in the scripts of India")
    parser.add_argument("--show", type=int, default=3, help="differences to print for each font")
    a = parser.parse_args()
    features = {f.split("=")[0]: int(f.split("=")[1]) for f in a.features.split(",") if f}
    jobs = []
    for name in a.fonts:
        path, _, index = name.partition("#")
        jobs.append((a.probe, path, int(index or 0), a.texts, a.most, features, [s for s in a.scripts.split(",") if s], a.weight, a.chance))
    total = wrong = 0
    by_language, bad_by_language = collections.Counter(), collections.Counter()
    with ThreadPoolExecutor(4) as pool:
        for path, index, count, bad, langs, lacking in pool.map(one_font, jobs):
            total += count
            wrong += len(bad)
            by_language += langs
            bad_by_language += collections.Counter(b[0] for b in bad)
            print(f"{100 * (1 - len(bad) / max(count, 1)):7.2f} %  {count:6} words  {pathlib.Path(path).name}#{index}{f', and {lacking} with characters it lacks' if lacking else ''}")
            for name, w, want, g in bad[: a.show]:
                print(f"      {name} {w!r} {' '.join(f'{ord(c):X}' for c in w)}\n        want {want}\n        got  {g}")
    print("by language:", ", ".join(f"{k} {100 * (1 - bad_by_language[k] / n):.2f}" for k, n in by_language.items()))
    print(f"total: {total - wrong} of {total} words, {100 * (1 - wrong / max(total, 1)):.3f} %")
    sys.exit(0 if total and wrong / total <= 0.005 else 1)


if __name__ == "__main__":
    main()
