#!/usr/bin/env python3
"""Tables made at random, from which some cells go: what stays has to stand where it stood, and each cell has to get a mark of its own, in its column.

python3 tools/redact_tables.py --tables 300 --show 5
"""
import argparse, concurrent.futures, json, pathlib, random, re, shutil, sys, tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import redact_test as made
from redact_attacks import FIRST, LAST, MONTHS, shown

TOWNS = ["Dayton", "Tacoma", "Elmira", "Bend", "Provo", "Macon", "Salem", "Fargo"]
KINDS = {
    "Name": lambda r: f"{r.choice(FIRST)} {r.choice(LAST)}", "Account": lambda r: str(r.randint(10**7, 10**9)), "SSN": lambda r: f"{r.randint(1, 665):03}-{r.randint(1, 99):02}-{r.randint(1, 9999):04}",
    "Born": lambda r: f"{r.randint(1, 12):02}/{r.randint(1, 28):02}/{r.randint(1931, 2004)}", "Town": lambda r: r.choice(TOWNS), "Paid": lambda r: f"{r.randint(1, 99999) / 100:.2f}", "Code": lambda r: r.choice(["A", "B7", "C", "K12"]), "State": lambda r: r.choice(["OH", "WA", "MO", "UT"]),
}
GONE = ("Name", "Account", "SSN", "Born")


def table(seed):
    """A page with a table: its content, the cells, and which go."""
    r = random.Random(seed)
    size = r.choice([8, 9, 10, 11])
    heads = r.sample(list(KINDS), r.randint(3, 6))
    if not set(heads) & set(GONE):
        heads[0] = "Name"
    rows = [heads] + [[KINDS[h](r) for h in heads] for _ in range(r.randint(1, 12))]
    gap = size * r.choice([0.4, 0.6, 1.0, 1.6, 3.0])
    wide = [max(made.helvetica(row[i], size) for row in rows) + (r.choice([0, 0, 12, 30])) for i in range(len(heads))]
    ways = ["right" if h == "Paid" or h == "Account" and r.random() < .5 else r.choice(["left", "left", "left", "middle"]) for h in heads]
    left, starts = 50, []
    x = left
    for w in wide:
        starts.append(x)
        x += w + gap
    rules = r.choice(["none", "none", "all", "level"])
    line = size * r.choice([1.2, 1.5, 2.0])
    out, cells = [], []
    one = r.random() < .25
    for k, row in enumerate(rows):
        y = 720 - k * line
        shown_row, at = [], None
        for i, t in enumerate(row):
            w = made.helvetica(t, size)
            a = starts[i] + (0 if ways[i] == "left" else wide[i] - w if ways[i] == "right" else (wide[i] - w) / 2)
            cells.append((k, i, t, a, y, w))
            if one:
                # the whole row is one string, with numbers between
                shown_row.append(f"({shown(t)})" if at is None else f"{-(a - at) / size * 1000:.2f} ({shown(t)})")
                first = a if at is None else first
                at = a + w
            else:
                out.append(f"BT /H {size} Tf {a:.3f} {y:.3f} Td ({shown(t)}) Tj ET")
        if one:
            out.append(f"BT /H {size} Tf {first:.3f} {y:.3f} Td [{' '.join(shown_row)}] TJ ET")
    top, low, right = 720 + size, 720 - (len(rows) - 1) * line - .35 * size, x - gap
    if rules != "none":
        for k in range(len(rows) + 1):
            y = top - k * line if k < len(rows) else low
            out.append(f"{left - gap / 2:.2f} {720 + size * .95 - k * line:.2f} m {right + gap / 2:.2f} {720 + size * .95 - k * line:.2f} l .5 w S")
    if rules == "all":
        for s in [*starts, right + gap]:
            out.append(f"{s - gap / 2:.2f} {720 + size * .95:.2f} m {s - gap / 2:.2f} {720 + size * .95 - len(rows) * line:.2f} l S")
    going = [h for h in heads if h in GONE]
    pick = set(r.sample(going, r.randint(1, len(going))))
    some = r.random() < .3
    gone = {(k, i) for k, i, *_ in cells if k > 0 and heads[i] in pick and (not some or r.random() < .5)} or {next((k, i) for k, i, *_ in cells if k > 0 and heads[i] in pick)}
    texts = {rows[k][i] for k, i in gone}
    gone = {(k, i) for k, i, t, *_ in cells if k > 0 and t in texts}
    return "\n".join(out), cells, gone, texts, size, (wide, starts, ways, rules, gap / size, one)


def one(seed):
    content, cells, gone, texts, size, how = table(seed)
    f, o, l = f"t{seed}.pdf", f"t{seed}.out.pdf", f"t{seed}.txt"
    made.page_doc(content).write(f)
    (made.WORK / l).write_text("\n".join(texts))
    p = made.run("redact", f, "--text-file", l, "-o", o)
    faults = []
    if p.returncode:
        faults.append(f"status {p.returncode} {p.stderr[-120:]}")
    else:
        words = json.loads(made.run("chars", o, "--json").stdout)["pages"][0]["chars"]
        marks = {tuple(map(float, m)) for m in re.findall(rb"q 0 g ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) re", made.bytes_of(o))}
        for k, i, t, a, y, w in cells:
            if (k, i) in gone:
                # its mark lies in its column, and in no other
                low, high = how[1][i] - .3 * size, how[1][i] + how[0][i] + .3 * size
                mine = [m for m in marks if abs(m[1] - (y - .2 * size)) < .3 * size and m[0] < high and m[0] + m[2] > low]
                if len(mine) != 1 or not (mine[0][0] >= low - .6 * size and mine[0][0] + mine[0][2] <= high + 1.2 * size):
                    faults.append(f"mark of {t!r} in row {k}: {mine}, column {low:.0f}-{high:.0f}")
            elif not any(abs(c["x0"] - a) < .3 and abs((792 - y) - (c["bottom"] - .2 * size)) < .45 * size and c["text"] == t[0] for c in words):
                faults.append(f"moved: {t!r} in row {k} from {a:.1f}")
        if len(marks) != len(gone):
            faults.append(f"{len(marks)} marks for {len(gone)} cells")
    for n in (f, o, l):
        (made.WORK / n).unlink(missing_ok=True)
    return seed, faults, how[2:]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tables", type=int, default=300)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--show", type=int, default=0)
    o = p.parse_args()
    made.WORK = pathlib.Path(tempfile.mkdtemp(prefix="pdfblood-tables-"))
    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        results = list(pool.map(one, range(o.seed, o.seed + o.tables)))
    bad = [r for r in results if r[1]]
    for seed, faults, how in bad[:o.show]:
        print(seed, how, len(faults), faults[:3])
    print(f"tables: {len(results)} made, {len(bad)} with something out of its place; moved {sum(any(f.startswith('moved') for f in r[1]) for r in bad)}, marks {sum(any('mark' in f for f in r[1]) for r in bad)}, refused {sum(any(f.startswith('status') for f in r[1]) for r in bad)}")
    shutil.rmtree(made.WORK, ignore_errors=True)
    return len(bad) > o.tables // 100


if __name__ == "__main__":
    sys.exit(main())
