"""Eleven kinds of values in 41 surroundings on a page about a person: each is in the list, or a guess with a reason, or counted by
the line of type `look`. None vanishes. Every name and number is made up.

    python3 -I tools/pii_ledger.py [--jobs 3] [--show]"""

import argparse
import collections
import concurrent.futures
import html
import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cli_test import BIN  # noqa: E402
from processes import MADE  # noqa: E402

WORK = MADE / "pii-ledger"
PERSON = "<p>Patient Harlan Pettibone, DOB 03/14/1961, MRN 5518204, SSN 219-09-9999.</p>"
VALUES = {
    "ssn": "219-09-9998", "nine figures": "219099998", "telephone": "312-555-0188", "day": "07/29/1999", "day in words": "July 29, 1999", "card": "4111 1111 1111 1111",
    "code": "QX40718822", "seven figures": "7731904", "name": "Tamsin Wetherby", "name of words": "Mark Price", "e-mail": "odessa.q@example.org",
}
PLACES = {
    "plain": "It was {} then.", "start of a line": "{} was there.", "end of a sentence": "It was {}.", "brackets": "It was so ({}).", "quotes": 'It was "{}" then.',
    "after a slash": "seen/{} then", "before a slash": "{}/seen then", "between slashes": "a/{}/b", "after a dash": "No-{} then", "before a dash": "{}-seen then",
    "after a low line": "x_{} then", "before a low line": "{}_x then", "letter before": "x{} then", "letter behind": "{}x then", "comma, no blank": "one,{},two",
    "colon, no blank": "ref:{} then", "equals": "id={}&b=2", "semicolon": "a;{};b", "stroke": "a|{}|b", "star": "*{}* then", "hash": "#{} then", "at": "@{} then", "plus": "+{} then",
    "per cent": "{}% then", "dollar": "${} then", "file name": "scan_{}.pdf", "path": "C:\\files\\{}\\a", "web address": "see example.org/p/{}/a", "after Lot No.": "Lot No. {}",
    "after Invoice No.": "Invoice No. {}", "after Section": "Section {}", "after Total": "Total: {}", "after Employer": "Employer: {}", "after Hospital name": "Hospital name: {}",
    "after Page": "Page {}", "after Room": "Room {}", "twice with a slash": "{}/{}",
}
MADE = {
    "under Model": "<table border=1><tr><th>Model</th></tr><tr><td>{}</td></tr></table>", "small print": '<p><span style="font-size:5pt">{}</span></p>', "struck out": "<p><s>{}</s></p>",
}


def letters(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


def seen(value: str, found: list[dict]) -> str:
    own = letters(value)
    for f in found:
        if f["in"] == "page" and own in letters(f["value"]):
            return "listed" if f["sure"] != "low" else "a guess"
    # in pieces: each part of it is in the list
    for part in sorted((letters(f["value"]) for f in found if f["in"] == "page"), key=len, reverse=True):
        if len(part) > 1:
            own = own.replace(part, " ")
    return "" if own.strip() else "a guess"


def one(case: tuple[int, str, str]) -> tuple[str, str, str]:
    number, place, kind = case
    value = VALUES[kind]
    if place == "on two lines":
        half = len(value) // 2
        body = f"<p>{value[:half]}<br>{value[half:]}</p>"
    elif place in MADE:
        body = MADE[place].replace("{}", value)
    else:
        body = f"<p>{html.escape(PLACES[place].replace('{}', value))}</p>"
    source, path = WORK / f"{number}.html", WORK / f"{number}.pdf"
    source.write_text(f'<html><body style="font:11pt Helvetica">{PERSON}{body}</body></html>', encoding="utf-8")
    subprocess.run([BIN, "from-html", str(source), "-o", str(path), "--force"], check=True, capture_output=True, timeout=60)
    out = json.loads(subprocess.run([BIN, "pii", str(path), "--json", "--show", "--sure", "low"], check=True, capture_output=True, timeout=60).stdout)
    return place, kind, seen(value, out["findings"]) or ("counted" if out["look"] or out["look_few"] else "LOST")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--show", action="store_true", help="also those that are only counted")
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    cases = [(i, place, kind) for i, (place, kind) in enumerate((p, k) for p in [*PLACES, *MADE, "on two lines"] for k in VALUES)]
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(one, cases))
    for place, kind, state in results:
        if state == "LOST" or args.show and state == "counted":
            print(f"{state}: {kind}, {place}")
    count = collections.Counter(state for _, _, state in results)
    print(f"{len(results)} cases: " + ", ".join(f"{n} {state}" for state, n in count.most_common()))
    sys.exit(1 if count["LOST"] else 0)


if __name__ == "__main__":
    main()
