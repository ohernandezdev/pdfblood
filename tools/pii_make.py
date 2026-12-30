"""Makes documents with invented personal data and says how much of it `pii` finds, type by type.

Every value is made up here: numbers from a random generator with right check digits, names from lists of first and last names
put together by chance. Labels and layouts are those of charts, court papers, tax forms, statements and applications."""

import argparse
import collections
import concurrent.futures
import html
import json
import pathlib
import random
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cli_test import BIN  # noqa: E402
from processes import MADE  # noqa: E402

WORK = MADE / "pii-make"
FIRST = """Janet Marisol Theodore Rosa Harold Anika Desmond Priya Callum Yolanda Bertrand Ximena Oswald Leticia Ruben Fiona Gustavo Ingrid Malik
 Noelle Percival Saoirse Tobias Ursula Vikram Wilhelmina Zachary Delphine Emmett Francesca José Zoë""".split()
LAST = """Vandermeer Brinkley Delgado Whitcombe Okonkwo Srinivasan Halloran Pemberton Quintanilla Rasmussen Szymanski Thackeray Umansky Villareal
 Wojcik Yarborough Zimmerman Abernathy Castellanos Dunleavy Eriksson Fairbanks Gallardo Hutchens Iverson Jankowski Kowalczyk Lindqvist McAllister
 O'Donnell Navarro-Reyes Núñez""".split()
STREETS = "Orchard Willow Creek|Maple|Old Mill|Cedar Hollow|Jefferson|Birchwood|Lakeshore|Prospect|Sycamore|42nd|Martin Luther King Jr.|North Elm".split("|")
SUFFIX = "Street St. Avenue Ave Road Rd. Boulevard Blvd Lane Ln Drive Dr. Court Circle Way Place Parkway".split()
CITIES = [("Springfield", "IL", "627"), ("Fort Collins", "CO", "805"), ("Baton Rouge", "LA", "708"), ("Tacoma", "WA", "984"), ("Dayton", "OH", "454"), ("St. Paul", "MN", "551"), ("Winston-Salem", "NC", "271"), ("Santa Fe", "New Mexico", "875")]
MONTHS = "January February March April May June July August September October November December".split()


def digits(r, n):
    return "".join(r.choice("0123456789") for _ in range(n))


def luhn(body, before=0):
    for c in "0123456789":
        total = before
        for i, d in enumerate(reversed(body + c)):
            v = int(d) * (2 if i % 2 else 1)
            total += v - 9 if v > 9 else v
        if total % 10 == 0:
            return body + c


def ssn(r):
    a = r.choice([x for x in range(1, 900) if x != 666])
    d = f"{a:03}{r.randint(1, 99):02}{r.randint(1, 9999):04}"
    return r.choice([f"{d[:3]}-{d[3:5]}-{d[5:]}"] * 5 + [d, f"{d[:3]} {d[3:5]} {d[5:]}", f"{d[:3]}\u2013{d[3:5]}\u2013{d[5:]}"])


def card(r):
    head, n = r.choice([("4", 16), ("5" + str(r.randint(1, 5)), 16), ("37", 15), ("6011", 16)])
    d = luhn(head + digits(r, n - 1 - len(head)))
    if n == 15:
        return r.choice([d, f"{d[:4]} {d[4:10]} {d[10:]}"])
    return r.choice([d, " ".join(d[i:i + 4] for i in range(0, 16, 4)), "-".join(d[i:i + 4] for i in range(0, 16, 4))])


def routing(r):
    head = f"{r.choice(list(range(1, 13)) + list(range(21, 33))):02}"
    b = head + digits(r, 6)
    s = 3 * (int(b[0]) + int(b[3]) + int(b[6])) + 7 * (int(b[1]) + int(b[4]) + int(b[7])) + int(b[2]) + int(b[5])
    return b + str(-s % 10)


def dea(r):
    d = digits(r, 6)
    return r.choice("ABFGM") + r.choice("ABCDEFGHJKLMNPRSTW") + d + str((int(d[0]) + int(d[2]) + int(d[4]) + 2 * (int(d[1]) + int(d[3]) + int(d[5]))) % 10)


def vin(r):
    keys = dict(zip("ABCDEFGHJKLMNPRSTUVWXYZ", [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9]))
    s = r.choice(["1HG", "2T1", "5YJ", "WBA", "JN8"]) + "".join(r.choice("ABCDEFGHJKLMNPRSTUVWXYZ0123456789") for _ in range(5)) + "0" + r.choice("ABCDEFGHJKLMNPRSTVWXY123456789") + r.choice("ABCDEFGHJKLMNPRSTUVWXYZ") + digits(r, 6)
    c = sum((int(x) if x.isdigit() else keys[x]) * w for x, w in zip(s, [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2])) % 11
    return s[:8] + ("X" if c == 10 else str(c)) + s[9:]


def iban(r):
    country, bank = r.choice([("DE", digits(r, 18)), ("GB", "WEST" + digits(r, 14)), ("FR", digits(r, 23)), ("ES", digits(r, 20))])
    n = int("".join(str(int(c, 36)) for c in bank + country + "00"))
    s = f"{country}{98 - n % 97:02}{bank}"
    return r.choice([s, " ".join(s[i:i + 4] for i in range(0, len(s), 4))])


def mbi(r):
    a = "ACDEFGHJKMNPQRTUVWXY"
    s = r.choice("123456789") + r.choice(a) + r.choice(a + "0123456789") + digits(r, 1) + r.choice(a) + r.choice(a + "0123456789") + digits(r, 1) + r.choice(a) + r.choice(a) + digits(r, 2)
    return r.choice([s, f"{s[:4]}-{s[4:7]}-{s[7:]}"])


def mrz(r):
    def check(t):
        return str(sum(int(c, 36) * [7, 3, 1][i % 3] if c != "<" else 0 for i, c in enumerate(t)) % 10)
    last, first = r.choice(LAST[:20]).upper(), r.choice(FIRST[:20]).upper()
    one = f"P<USA{last}<<{first}".ljust(44, "<")
    number, birth, expiry, extra = digits(r, 9), "620314", "310101", "<" * 14
    two = number + check(number) + "USA" + birth + check(birth) + r.choice("MF") + expiry + check(expiry) + extra + "<"
    return one + "\n" + two + check(two[:10] + two[13:20] + two[21:43])


def date(r, first=1932, last=2005):
    y, m, d = r.randint(first, last), r.randint(1, 12), r.randint(1, 28)
    return r.choice([f"{m:02}/{d:02}/{y}", f"{m}/{d}/{y}", f"{m:02}-{d:02}-{y}", f"{MONTHS[m - 1]} {d}, {y}", f"{MONTHS[m - 1][:3]} {d}, {y}", f"{y}-{m:02}-{d:02}", f"{d} {MONTHS[m - 1]} {y}", f"{m:02}/{d:02}/{y % 100:02}"])


def phone(r):
    a, b, c = f"{r.randint(201, 989)}", f"{r.randint(200, 999)}", digits(r, 4)
    return r.choice([f"({a}) {b}-{c}", f"{a}-{b}-{c}", f"{a}.{b}.{c}", f"+1 {a} {b} {c}", f"1-{a}-{b}-{c}", f"({a}){b}-{c}", f"{a} {b} {c}", f"({a}) {b}-{c} ext. {r.randint(10, 999)}"])


def name(r):
    f, l = r.choice(FIRST), r.choice(LAST)
    return r.choice([f"{f} {l}", f"{f} {r.choice('ABCDEFGHJKLMRSTW')}. {l}", f"{l}, {f}", f"{f} {l}".upper(), f"{f} {r.choice(FIRST)} {l}", f"{f} {l} Jr."])


def street(r):
    s = f"{r.randint(1, 9999)} {r.choice(STREETS)} {r.choice(SUFFIX)}"
    return s + r.choice(["", "", "", f", Apt. {r.randint(1, 40)}", f", Suite {r.randint(100, 900)}", f" #{r.randint(1, 40)}"])


def address(r):
    c, s, z = r.choice(CITIES)
    return r.choice([street(r)] * 6 + [f"P.O. Box {r.randint(10, 9999)}"]) + r.choice([", ", "\n"]) + f"{c}, {s} {z}{digits(r, 2)}{r.choice(['', '-' + digits(r, 4)])}"


# type: labels, maker, and whether a value without a label counts
KINDS = {
    "ssn": (["Social Security No.", "SSN", "Social Security Number", "SS#", "Employee's social security number", "Soc. Sec. No.", "Your social security number"], ssn),
    "itin": (["ITIN", "Individual Taxpayer Identification Number"], lambda r: f"9{digits(r, 2)}-{r.choice([50, 60, 65, 70, 77, 88, 90, 94, 99])}-{digits(r, 4)}"),
    "ein": (["EIN", "Employer identification number (EIN)", "Federal Tax ID", "Employer's FEIN"], lambda r: f"{r.choice([12, 20, 27, 36, 45, 58, 82, 94])}-{digits(r, 7)}"),
    "card": (["Card Number", "Credit Card No.", "Visa", "Card #", ""], card),
    "account": (["Account Number", "Acct. No.", "Account #", "Checking Account No.", "Loan Number", "Bank account number"], lambda r: r.choice([digits(r, r.randint(8, 13)), f"{digits(r, 4)}-{digits(r, 6)}", f"{digits(r, 3)} {digits(r, 5)} {digits(r, 2)}"])),
    "routing": (["Routing Number", "ABA No.", "Routing transit number", "RTN"], routing),
    "iban": (["IBAN", ""], iban),
    "medicare": (["Medicare Number", "MBI", "Medicare Beneficiary Identifier", "Medicare ID"], mbi),
    "medicaid": (["Medicaid ID", "Medicaid No.", "Medicaid Number"], lambda r: r.choice([digits(r, 10), "".join(r.choice("ABCDXYZ") for _ in range(2)) + digits(r, 5) + "K"])),
    "health_plan": (["Member ID", "Subscriber ID", "Insurance ID No.", "Group Number", "Policy ID"], lambda r: r.choice(["XYZ" + digits(r, 9), "W" + digits(r, 8) + "01", digits(r, 9), "H" + digits(r, 7)])),
    "mrn": (["MRN", "Medical Record No.", "Medical Record Number", "Patient ID", "Chart No.", "MR#"], lambda r: r.choice([digits(r, 8), digits(r, 6), "E" + digits(r, 7), f"{digits(r, 2)}-{digits(r, 2)}-{digits(r, 2)}"])),
    "npi": (["NPI", "Provider NPI", "National Provider Identifier"], lambda r: luhn("1" + digits(r, 8), 24)),
    "dea": (["DEA No.", "DEA Registration Number", "DEA #", ""], dea),
    "license": (["License No.", "Certificate Number", "Medical License #", "State Bar No.", "Professional License Number"], lambda r: r.choice([digits(r, 6), "MD" + digits(r, 5), "RN-" + digits(r, 6), "G" + digits(r, 5)])),
    "driver_license": (["Driver's License No.", "DL #", "Driver License Number", "DLN", "State ID No.", "Driver’s License"], lambda r: r.choice(["D" + digits(r, 7), digits(r, 8), digits(r, 9), f"V{digits(r, 3)}-{digits(r, 4)}-{digits(r, 4)}", f"S{digits(r, 3)} {digits(r, 3)} {digits(r, 3)} {digits(r, 3)}", "A" + digits(r, 8)])),
    "passport": (["Passport No.", "U.S. Passport Number", "Passport Number"], lambda r: r.choice([digits(r, 9), "A" + digits(r, 8)])),
    "green_card": (["A-Number", "Alien Registration Number", "USCIS No.", "USCIS Receipt Number", "Alien Number"], lambda r: r.choice(["A" + digits(r, 9), f"A{digits(r, 3)}-{digits(r, 3)}-{digits(r, 3)}", "A" + digits(r, 8), r.choice(["IOE", "EAC", "WAC"]) + digits(r, 10)])),
    "visa": (["Visa Number", "I-94 Number", "SEVIS ID", "Visa Control No."], lambda r: r.choice([digits(r, 8), digits(r, 11), "N00" + digits(r, 8)])),
    "vin": (["VIN", "Vehicle Identification Number", ""], vin),
    "plate": (["License Plate", "Plate No.", "License Plate No.", "Tag No."], lambda r: r.choice([f"{digits(r, 1)}ABC{digits(r, 3)}", f"KLM-{digits(r, 4)}", f"RX {digits(r, 4)}", f"{digits(r, 3)} QRT"])),
    "device": (["Serial Number", "Device Serial No.", "Implant Serial #", "Device ID"], lambda r: r.choice(["PX" + digits(r, 7), f"SN-{digits(r, 6)}", f"{digits(r, 4)}-{digits(r, 4)}A", digits(r, 9)])),
    "birth_date": (["Date of Birth", "DOB", "Birth Date", "D.O.B.", "Born"], date),
    "date": (["Date of Admission", "Discharge Date", "Date of Death", "Date of Service", "Admitted"], lambda r: date(r, 2015, 2026)),
    "age": (["Age"], lambda r: str(r.randint(90, 107))),
    "name": (["Patient Name", "Name", "Patient", "Employee's name", "Applicant", "Plaintiff", "Name of Insured", "Borrower", "Full legal name", "Tenant", "Emergency Contact", "Attending Physician"], name),
    "address": (["Address", "Home Address", "Mailing Address", "Property Address", "Residence", ""], address),
    "phone": (["Phone", "Telephone", "Cell", "Home Phone", "Daytime phone", "Tel.", ""], phone),
    "fax": (["Fax", "Fax No.", "Facsimile"], phone),
    "email": (["E-mail", "Email Address", ""], lambda r: f"{r.choice(FIRST[:20]).lower()}.{r.choice(LAST[:20]).lower()}{r.choice(['', '42'])}@{r.choice(['example.com', 'mail.example.org', 'example.net'])}"),
    "url": (["Website", ""], lambda r: r.choice(["https://www.example.com/", "http://portal.example.org/u/", "www.example.net/"]) + digits(r, 5)),
    "ip": (["IP Address", ""], lambda r: r.choice([f"{r.randint(11, 220)}.{r.randint(0, 255)}.{r.randint(10, 255)}.{r.randint(10, 255)}", "2001:db8:85a3::8a2e:370:7334"])),
    "mac": (["MAC Address", ""], lambda r: ":".join(f"{r.randint(0, 255):02X}" for _ in range(6))),
    "mrz": ([""], mrz),
}
FILL = ["The statement below was prepared from the records of the office and is kept for seven years.", "Please read the instructions on the back before you sign.", "The balance of 1,204.55 was carried forward from the previous period.",
        "Section 4.2.1 of the agreement applies to all of the parties.", "The committee met twice in 2023 and approved the budget.", "Quantities are given in units of 1,000 and rounded to the nearest 10."]


def shown(value):
    return html.escape(value).replace("\n", "<br>")


def document(seed):
    """HTML of one document, and its values as (type, value, layout)."""
    r = random.Random(seed)
    truth, body = [], []
    kinds = list(KINDS)
    r.shuffle(kinds)

    def take(kind, bare=False):
        labels, make = KINDS[kind]
        label = r.choice(labels)
        if not bare:
            label = r.choice([x for x in labels if x] or [""])
        return label, make(r)

    while kinds:
        layout = r.choice(["inline", "inline", "row", "rows", "above", "comb", "prose", "narrow", "pair"])
        some = [kinds.pop() for _ in range(min(len(kinds), r.choice([2, 3, 4])))]
        body.append(f"<p>{r.choice(FILL)}</p>")
        if layout == "comb":
            for kind in some:
                label, value = take(kind)
                if kind in ("ssn", "account", "npi", "routing", "medicare", "medicaid", "mrn", "passport", "birth_date", "ein", "itin") and " " not in value and "\u2013" not in value and "," not in value:
                    cells = "".join(f"<td style='width:14pt;height:16pt;text-align:center'>{c}</td>" if c.isalnum() else "<td style='border:0;width:6pt'></td>" for c in value)
                    body.append(f"<p>{label}</p><table class=c><tr>{cells}</tr></table>")
                    truth.append((kind, value, "comb"))
                else:
                    body.append(f"<p>{label}{':' if label else ''} {shown(value)}</p>")
                    truth.append((kind, value, "inline"))
            continue
        items = [(kind, *take(kind, layout in ("inline", "prose"))) for kind in some]
        truth += [(k, v, layout) for k, _, v in items]
        if layout == "inline":
            for _, label, value in items:
                body.append(f"<p>{label}{r.choice([':', ':', '']) if label else ''} {shown(value)}</p>")
        elif layout == "pair":
            body.append("<p>" + " &nbsp;&nbsp;&nbsp; ".join(f"<b>{label}{':' if label else ''}</b> {shown(v)}" for _, label, v in items) + "</p>")
        elif layout == "row":
            body.append("<table>" + "".join(f"<tr><td>{label}</td><td>{shown(v)}</td></tr>" for _, label, v in items) + "</table>")
        elif layout == "rows":
            rows = [items] + [[(k, l, KINDS[k][1](r)) for k, l, _ in items] for _ in range(3)]
            truth += [(k, v, layout) for row in rows[1:] for k, _, v in row]
            body.append("<table><tr>" + "".join(f"<th>{label}</th>" for _, label, _ in items) + "</tr>" + "".join("<tr>" + "".join(f"<td>{shown(v)}</td>" for _, _, v in row) + "</tr>" for row in rows) + "</table>")
        elif layout == "above":
            body.append("<table><tr>" + "".join(f"<td style='vertical-align:top'><span style='font-size:7pt'>{label}</span><br>{shown(v)}</td>" for _, label, v in items) + "</tr></table>")
        elif layout == "prose":
            body.append("<p>" + " ".join(f"According to the file, {'the ' + label + ' is' if label else 'we have'} {shown(v)}, as stated by the office on the form." for _, label, v in items) + "</p>")
        else:
            body.append("<div style='width:150pt;border:1px solid #999;padding:4pt'>" + "".join(f"<p>{label}{':' if label else ''} {shown(v)}</p>" for _, label, v in items) + "</div>")
    font = r.choice(["Arial", "Times New Roman", "Courier New"])
    return f"<style>body{{font:10pt '{font}'}}td,th{{border:1px solid #777;padding:3pt 6pt}}.c td{{padding:0}}</style>{''.join(body)}", truth


def packed(s):
    return re.sub(r"[\W_]", "", s).lower()


SAME = {"fax": {"phone"}, "phone": {"fax"}, "minor": {"name"}}


def run(seed):
    folder = WORK / "made"
    folder.mkdir(parents=True, exist_ok=True)
    page, truth = document(seed)
    (folder / f"{seed}.html").write_text(page, encoding="utf-8")
    subprocess.run([BIN, "from-html", folder / f"{seed}.html", "-o", folder / f"{seed}.pdf", "--force"], capture_output=True, timeout=60)
    out = subprocess.run([BIN, "pii", folder / f"{seed}.pdf", "--json", "--show"], capture_output=True, timeout=60)
    found = json.loads(out.stdout)["findings"]
    left = list(found)
    rows = []
    for kind, value, layout in truth:
        want = packed(value)
        best = "missed"
        for f in found:
            have = packed(f["value"])
            if want in have or (kind in ("name", "address") and have and have in want and len(have) >= 0.8 * len(want)):
                same = f["type"] == kind or f["type"] in SAME.get(kind, ())
                if f in left:
                    left.remove(f)
                if same:
                    best = "found"
                    break
                best = f"as {f['type']}"
        rows.append((kind, layout, best, value))
    every = [packed(v) for _, v, _ in truth]
    extra = [(f["type"], f["value"], f["why"]) for f in left if not any(packed(f["value"]) in v or v in packed(f["value"]) for v in every)]
    return seed, rows, extra


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--documents", type=int, default=150)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--show", type=int, default=0, help="misses to print")
    p.add_argument("--least", type=float, default=0.0, help="fail when a type is found less often")
    a = p.parse_args()
    total, good, other = collections.Counter(), collections.Counter(), collections.Counter()
    by_layout, layout_good = collections.Counter(), collections.Counter()
    misses, extras = [], []
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for seed, rows, extra in pool.map(run, range(a.seed, a.seed + a.documents)):
            extras += [(seed, *e) for e in extra]
            for kind, layout, how, value in rows:
                total[kind] += 1
                by_layout[layout] += 1
                if how == "found":
                    good[kind] += 1
                    layout_good[layout] += 1
                else:
                    other[kind] += how != "missed"
                    misses.append((seed, kind, layout, how, value))
    for kind in KINDS:
        print(f"{kind:15} {good[kind]:5} of {total[kind]:5}  {100 * good[kind] / max(total[kind], 1):6.1f} %   {other[kind]} as another type")
    print("  ".join(f"{k} {100 * layout_good[k] / v:.1f} %" for k, v in by_layout.items()))
    print(f"all {sum(good.values())} of {sum(total.values())}; {len(extras)} finds that nothing was made for")
    random.Random(1).shuffle(misses)
    for m in misses[:a.show]:
        print("  missed", m)
    for e in extras[:a.show]:
        print("  extra", e)
    low = [k for k in KINDS if total[k] and good[k] / total[k] < a.least]
    return 1 if low else 0


if __name__ == "__main__":
    sys.exit(main())
