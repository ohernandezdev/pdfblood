"""End-to-end tests of `form`: a form with every kind of field, built here, is listed, filled, refused and flattened."""

import json
import pathlib
import re
import shutil
import subprocess
import sys
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cli_test import BIN, ROOT, pdf, stream  # noqa: E402

WORK = ROOT / "build" / "forms"
failures: list[str] = []
checks = 0


def check(name: str, got, want) -> None:
    global checks
    checks += 1
    if got != want:
        failures.append(f"{name}: got {str(got)[:400]}, not {str(want)[:400]}")


def call(*args: str, text: str = "", status: int = 0):
    r = subprocess.run([BIN, "form", *args], input=text, capture_output=True, text=True, timeout=60)
    if r.returncode != status:
        failures.append(f"form {' '.join(args)[:200]}: status {r.returncode}, not {status}: {r.stderr[:300]}")
    return r


def widget(body: str, rect: str) -> bytes:
    return f"<< /Type /Annot /Subtype /Widget /P 3 0 R /F 4 /Rect [{rect}] {body} >>".encode()


def make(extra: str = "", acro: str = "") -> bytes:
    fields = [
        widget("/FT /Tx /T (name) /TU (Your name)", "10 270 150 290"),
        widget("/FT /Tx /T (notes) /Ff 4096 /MK << /BG [0.9] /BC [0] >>", "10 200 150 260"),
        widget("/FT /Tx /T (code) /Ff 16777216 /MaxLen 5", "10 170 110 190"),
        widget("/FT /Tx /T (fixed) /Ff 1 /V (as it is)", "10 140 110 160"),
        widget("/FT /Btn /T (agree) /AS /Off /AP << /N << /On 18 0 R /Off 19 0 R >> >>", "10 110 20 120"),
        widget("/FT /Btn /T (bare) /MK << /BC [0] /CA (8) >>", "30 110 40 120"),
        b"<< /FT /Btn /Ff 32768 /T (size) /V /Off /Opt [(small) (large)] /Kids [12 0 R 13 0 R] >>",
        widget("/Parent 11 0 R /AS /Off /AP << /N << /0 18 0 R /Off 19 0 R >> >>", "50 110 60 120"),
        widget("/Parent 11 0 R /AS /Off /AP << /N << /1 18 0 R /Off 19 0 R >> >>", "70 110 80 120"),
        widget("/FT /Ch /Ff 131072 /T (country) /Opt [[(es) (Spain)] [(no) (Norway)]]", "10 80 110 100"),
        widget("/FT /Ch /Ff 2097152 /T (days) /Opt [(Mon) (Tue) (Wed)]", "10 30 110 75"),
        b"<< /T (address) /Kids [17 0 R] >>",
        widget("/FT /Tx /T (city) /Parent 16 0 R /MK << /R 90 >>", "170 200 190 290"),
        stream(b"0 0 10 10 re f", b"/Type /XObject /Subtype /Form /BBox [0 0 10 10] "),
        stream(b"0 0 10 10 re S", b"/Type /XObject /Subtype /Form /BBox [0 0 10 10] "),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    shown = " ".join(f"{n} 0 R" for n in (5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 17))
    return pdf([
        f"<< /Type /Catalog /Pages 2 0 R {extra} /AcroForm << /Fields [5 0 R 6 0 R 7 0 R 8 0 R 9 0 R 10 0 R 11 0 R 14 0 R 15 0 R 16 0 R] /DA (/Helv 0 Tf 0 0 1 rg) /DR << /Font << /Helv 20 0 R >> >> {acro} >> >>".encode(),
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 300] /Contents 4 0 R /Resources << /Font << /Helv 20 0 R >> >> /Annots [{shown}] >>".encode(),
        stream(b"BT /Helv 8 Tf 115 175 Td (Postal code) Tj ET"),
        *fields,
    ])


def listed(path) -> dict:
    return {f["name"]: f for f in json.loads(call(str(path), "--json").stdout)["fields"]}


def content_of(path) -> str:
    """All streams of a file, unpacked: enough to see what is drawn."""
    data, out = pathlib.Path(path).read_bytes(), []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        try:
            out.append(zlib.decompress(m[1]))
        except zlib.error:
            out.append(m[1])
    return b"\n".join(out).decode("latin-1")


def main() -> int:
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    source = WORK / "form.pdf"
    source.write_bytes(make())
    f = listed(source)
    check("names", list(f), ["name", "notes", "code", "fixed", "agree", "bare", "size", "country", "days", "address.city"])
    check("kinds", [x["type"] for x in f.values()], ["text", "text", "text", "text", "checkbox", "checkbox", "radio", "combo", "list", "text"])
    check("title", f["name"]["label"], "Your name")
    check("the words beside a field", f["code"]["label"], "Postal code")
    check("a place", f["name"]["places"], [{"page": 1, "box": [10.0, 10.0, 150.0, 30.0]}])
    check("choices", [f[n]["allowed"] for n in ("agree", "size", "country", "days")], [["On", "Off"], ["small", "large", "Off"], ["es", "no"], ["Mon", "Tue", "Wed"]])
    check("limits", (f["code"]["max_length"], f["fixed"]["read_only"], f["notes"]["multiline"]), (5, True, True))
    check("as a table", "code\ttext\t\t1\tat most 5\t\tPostal code" in call(str(source)).stdout, True)

    values = {"name": "José (1)", "notes": "one\ntwo", "code": 12345, "agree": True, "bare": True, "size": "large", "country": "Norway", "days": ["Mon", "Wed"], "address": {"city": "Bergen"}}
    (WORK / "values.json").write_text(json.dumps(values))
    out = WORK / "filled.pdf"
    r = call(str(source), "--fill", str(WORK / "values.json"), "-o", str(out), "--json")
    check("fields filled", (json.loads(r.stdout)["filled"], json.loads(r.stdout)["notes"]), (9, []))
    f = listed(out)
    check("values read back", {n: x["value"] for n, x in f.items()}, {"name": "José (1)", "notes": "one\ntwo", "code": "12345", "fixed": "as it is", "agree": "On", "bare": "Yes", "size": "large", "country": "no", "days": ["Mon", "Wed"], "address.city": "Bergen"})
    drawn = content_of(out)
    check("what is drawn", [w in drawn for w in ("(Jos\xe9 \\(1\\)) Tj", "(one) Tj", "(two) Tj", "(3) Tj", "(Norway) Tj", "(Bergen) Tj", "0 0 1 rg", "0.9 g", "(8) Tj")], [True] * 9)
    check("the original is as it was", source.read_bytes() == make(), True)
    shown = subprocess.run([BIN, "text", str(out)], capture_output=True, text=True).stdout
    check("other commands read it", [w in shown for w in ("José (1)", "Norway", "Bergen")], [True] * 3)

    # the listing with other values in it is taken as well, and only what differs is written
    listing = json.loads(call(str(out), "--json").stdout)
    next(x for x in listing["fields"] if x["name"] == "name")["value"] = "Ada"
    r = call(str(out), "--fill", "-", "-o", str(WORK / "again.pdf"), "--json", text=json.dumps(listing))
    check("a listing that was changed", json.loads(r.stdout)["filled"], 1)
    r = call(str(out), "--set", "agree=Off", "--set", "name=", "-o", str(WORK / "cleared.pdf"))
    f = listed(WORK / "cleared.pdf")
    check("taken back", (f["agree"]["value"], f["name"]["value"]), ("Off", ""))

    flat = WORK / "flat.pdf"
    call(str(out), "--flatten", "-o", str(flat))
    check("no fields are left", json.loads(call(str(flat), "--json").stdout)["fields"], [])
    data = flat.read_bytes()
    text = subprocess.run([BIN, "text", str(flat)], capture_output=True, text=True).stdout
    check("their values are part of the page", [w in text for w in ("José (1)", "Norway", "Bergen", "as it is")], [True] * 3 + [True])
    check("nothing of the form is left", (b"/Widget" in data, b"AcroForm" in data), (False, False))

    for name, value, words in (
        ("nmae", "x", 'there is no field "nmae"; did you mean "name"?'), ("city", "x", 'did you mean "address.city"?'), ("fixed", "x", '"fixed" is read-only'),
        ("code", "123456", "takes at most 5 characters, not 6"), ("name", "a\nb", "takes one line"), ("size", "huge", 'takes one of "small", "large", "Off", not "huge"'),
        ("country", "fr", 'takes one of "es", "no", not "fr"'), ("name", "Ж", 'have no "Ж" (U+0416)'),
        ("name", "س", "letters of its script change with their neighbours")):
        r = call(str(source), "--set", f"{name}={value}", "-o", str(WORK / "never.pdf"), status=2)
        check(f"{name}={value}", (words in r.stderr, (WORK / "never.pdf").exists()), (True, False))
    r = call(str(source), "--set", "name=x", "-o", str(source), "--force", status=2)
    check("an input is never written to", "is also an input" in r.stderr, True)
    call(str(source), "--set", "name=x", "-o", str(out), status=1)
    call(str(source), "--set", "name=x", status=2)
    call(str(source), "-o", str(WORK / "never.pdf"), status=2)
    r = call(str(source), "--fill", "-", "-o", str(WORK / "never.pdf"), text="{", status=2)
    check("broken JSON", "not valid JSON" in r.stderr, True)

    # what the file says of itself cannot pass for a message
    evil = WORK / "evil.pdf"
    evil.write_bytes(make().replace(b"/T (name)", b"/T (x\\nnext: rm)", 1))
    lines = call(str(evil)).stdout.splitlines()
    check("a line break in a name", (len(lines), any(line.startswith("next:") for line in lines)), (11, False))

    # viewers are asked to draw all fields, and the box that is on has an old drawing: they show the sign 8, not that
    stale = WORK / "stale.pdf"
    stale.write_bytes(make(acro="/NeedAppearances true").replace(b"/T (agree) /AS /Off", b"/T (agree) /V /On /MK << /CA (8) >> /AS /On"))
    call(str(stale), "--set", "name=Ada", "-o", str(WORK / "stale-filled.pdf"))
    drawn = content_of(WORK / "stale-filled.pdf")
    check("a field that was not named keeps its look", ("/NeedAppearances true" in drawn, "0 0 10 10 re f" in drawn, "(8) Tj" in drawn), (True, True, False))
    call(str(stale), "--set", "name=Ada", "--flatten", "-o", str(WORK / "stale-flat.pdf"))
    drawn = content_of(WORK / "stale-flat.pdf")
    check("and on the page it has the sign that viewers show", ("0 0 10 10 re f" in drawn, "(8) Tj" in drawn), (False, True))
    call(str(stale), "--set", "agree=Off", "--flatten", "-o", str(WORK / "stale-off.pdf"))
    drawn = content_of(WORK / "stale-off.pdf")
    check("one that was switched off shows nothing", (len(re.findall(r"/PbF\d+ Do", drawn)) > 5, drawn.count("0 0 10 10 re f")), (True, 0))

    # two options stand for one value, and /I says which is meant
    twice = WORK / "twice.pdf"
    twice.write_bytes(make().replace(b"/T (country) /Opt [[(es) (Spain)] [(no) (Norway)]]", b"/T (country) /V (no) /I [2] /Opt [[(es) (Spain)] [(no) (Norway)] [(no) (Svalbard)]]"))
    call(str(twice), "--flatten", "-o", str(WORK / "twice-flat.pdf"))
    drawn = content_of(WORK / "twice-flat.pdf")
    check("the option that is meant", ("Svalbard" in drawn, "Norway" in drawn), (True, False))

    xfa = WORK / "xfa.pdf"
    xfa.write_bytes(make(acro="/XFA [(template) 4 0 R] /NeedAppearances true"))
    r = call(str(xfa), "--set", "name=Ada", "-o", str(WORK / "no-xfa.pdf"))
    check("XFA is left out and that is said", ("XFA" in r.stderr, b"/XFA" in WORK.joinpath("no-xfa.pdf").read_bytes()), (True, False))

    print("\n".join(failures) or f"form: {checks} checks, all as expected")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
