"""Regression cases: small PDFs in tests/cases/, each with what it must give by default and, where it
differs, with `--compat pdfplumber`.

  cases.py            run all
  cases.py NAME       run the cases whose name contains NAME
"""

import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BIN = os.environ.get("PDFBLOOD_BIN", str(ROOT / "pdfblood"))
CASES = ROOT / "tests" / "cases"
COMPAT = ["--compat", "pdfplumber"]

failures: list[str] = []
passed = 0


def run(name: str, *args: str, password: str | None = None) -> tuple[int, str, str]:
    env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_PASSWORD"}
    if password is not None:
        env["PDFBLOOD_PASSWORD"] = password
    p = subprocess.run([BIN, *args, str(CASES / f"{name}.pdf")], capture_output=True, timeout=30, env=env)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def check(label: str, condition: bool, detail: object) -> None:
    global passed
    if condition:
        passed += 1
    else:
        failures.append(f"{label}: {str(detail)[:400]}")


def page(name: str, command: str, *args: str, password: str | None = None, status: int = 0) -> dict:
    code, out, err = run(name, command, "--json", *args, password=password)
    check(f"{name} {command} {' '.join(args)} status", code == status, (code, err))
    try:
        return json.loads(out)["pages"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        check(f"{name} {command} output", False, (code, out, err))
        return {}


def text(name: str, default: str, compat: str | None = None, *, status: int = 0, error: str | None = None) -> None:
    got = page(name, "text", status=status)
    check(f"{name} text", got.get("text") == default, got)
    if error:
        check(f"{name} error", got.get("error", {}).get("code") == error, got)
    if compat is not None:
        got = page(name, "text", *COMPAT, status=status)
        check(f"{name} compat text", got.get("text") == compat, got)


def chars(name: str, expected: list, compat: bool = False, status: int = 0) -> None:
    """`expected` holds (text, x0, x1) or (text, x0, x1, top) per character."""
    got = page(name, "chars", *(COMPAT if compat else []), status=status).get("chars", [])
    same = len(got) == len(expected) and all(
        c["text"] == e[0]
        and abs(c["x0"] - e[1]) < 0.01
        and abs(c["x1"] - e[2]) < 0.01
        and (len(e) < 4 or abs(c["top"] - e[3]) < 0.01)
        for c, e in zip(got, expected)
    )
    check(f"{name} {'compat ' if compat else ''}chars", same, got)


def tables(name: str, default: list, compat: list, *args: str) -> None:
    got = page(name, "tables", *args)
    check(f"{name} tables", got.get("tables") == default, got)
    got = page(name, "tables", *args, *COMPAT)
    check(f"{name} compat tables", got.get("tables") == compat, got)


def review_cases() -> None:
    got = page("D1-tie", "words", *COMPAT).get("words", [])
    check("D1 words", [(w["text"], w["x0"], w["x1"]) for w in got][:1] == [("sjpe", 104.64, 110.77199999999999)] and got[1]["x0"] == 113.772, got)
    code, out, _ = run("D1-tie", "info")
    check("D1 page size", code == 0 and '"width":595.32,"height":841.92' in out, out)
    text("D1-tie", "sjpe u", "sjpe u")
    text("D2-vertical-cmap", "安\n按", "安\n按")
    chars("D3-null-descendant", [("(cid:0)", 72, 72), ("⛳", 72, 72)])
    chars("D4-form-cm", [("s", 72, 78, 82.48), ("t", 78, 81.34, 82.48), ("a", 81.34, 88.01, 82.48), ("y", 88.01, 94.01, 82.48), ("s", 94.01, 100.01, 82.48)])
    chars("D4-form-cm", [("s", 72, 78), ("t", 78, 81.34), ("a", 81.34, 88.01), ("y", 88.01, 94.01), ("s", 94.01, 100.01)], compat=True)
    for depth, status, least in ((30, 0, 30), (600, 6, 512)):
        # characters, not text: some of these forms draw on the same spot
        got = page(f"D5-forms-{depth}", "chars", status=status)
        count = sum(c["text"] == "a" for c in got.get("chars", []))
        check(f"D5 {depth}", count >= least, count)
        check(f"D5 {depth} error", got.get("error", {}).get("code") == (None if status == 0 else "limit_exceeded"), got.get("error"))
    tables("D6-csv-empty-row", [[["top"], [""]]], [[["top"], [""]]], "--strategy", "lines")
    code, out, _ = run("D6-csv-empty-row", "tables", "--csv", "--strategy", "lines")
    check("D6 csv", (code, out) == (0, 'top\n""\n'), out)
    for name, password in (("D7-password-latin1", "contrase\u00f1a"), ("D7-password-pdfdoc", "pass\u20ac")):
        got = page(name, "text", password=password)
        check(name, got.get("text") == "opened with the password", got)
        code, out, err = run(name, "text")
        check(f"{name} without password", code == 5 and out == "" and "error[encrypted]" in err, (code, err))
        code, out, err = run(name, "text", password="\udcff\udcfe")
        check(f"{name} odd password", code == 5 and "does not open" in err, (code, err))
    for length in ("7", "-8"):
        code, out, err = run(f"D8-length-{length}", "text")
        check(f"D8 {length}", code == 4 and "error[invalid_pdf]" in err, (code, err))
    text("D9-broken-prev", "the newer section is enough", "the newer section is enough")
    _, _, err = run("D9-broken-prev", "text")
    check("D9 warning", "read by scanning" in err, err)


def working_cases() -> None:
    got = page("C1-resync", "chars").get("chars", [])
    check("C1", "".join(c["text"] for c in got) == "中A", got)
    got = page("C2-long-tj", "chars").get("chars", [])
    check("C2", len(got) == 30000, len(got))
    got = page("C3-deep-q", "chars").get("chars", [])
    check("C3", bool(got) and got[0]["x0"] == 72.0, got[:1])
    text("C4-unreadable-font", "x", status=6, error="damaged_stream")
    widths = {"a": 0.5, "b": 0.0012 * 1000, "c": 0.3}
    got = page("C5-odd-numbers", "chars", *COMPAT).get("chars", [])
    check("C5", [round(c["x1"] - c["x0"], 4) for c in got] == [6.0, 0.0144, 0.0036] * 2, [c["x1"] - c["x0"] for c in got])
    text("C6-double-spaces", "a a   z   a", "a a   z   a")
    text("C7-truncated-flate", "first line", "first line", status=6, error="damaged_stream")


def better_cases() -> None:
    text("R5-short-length", "first line\nsecond line")
    # pdfplumber cuts the content at the wrong length and says nothing; here the cut is said
    got = page("R5-short-length", "text", *COMPAT, status=6)
    check("R5 compat is not silent", got.get("text") == "" and got["error"]["code"] == "damaged_stream", got)
    text("R6-offsets-off-by-one", "first line\nsecond line")
    _, _, err = run("R6-offsets-off-by-one", "text")
    check("R6 warning", "read by scanning" in err, err)
    text("R7-damaged-update", "new revision", "old revision")
    code, out, _ = run("R9-untyped-page", "info")
    check("R9", code == 0 and json.loads(out)["page_count"] == 2, out)
    code, out, err = run("R9-untyped-page", "info", *COMPAT)
    check("R9 compat is not silent", code == 6 and "page tree" in err, (code, err))
    chars("F4-base14-widths", [("A", 72, 84), ("B", 84, 96)])
    chars("F4-base14-widths", [("A", 72, 80.004), ("B", 80.004, 88.008)], compat=True)
    chars("F5-no-widths", [("A", 72, 78), ("B", 78, 84), ("C", 84, 90)])
    chars("F5-no-widths", [("A", 72, 72), ("B", 72, 72), ("C", 72, 72)], compat=True)
    _, _, err = run("F5-no-widths", "chars")
    check("F5 flagged", "widths" in err, err)
    got = page("F6-missing-font", "chars", status=6)
    check("F6", [c["text"] for c in got.get("chars", [])] == ["A", "B"] and got["chars"][0]["x1"] > 72 and "Nope" in got["error"]["message"], got)
    text("F7-form-inherits-font", "inherited", "")
    text("F8-embedded-cmap", "XY")
    got = page("F8-embedded-cmap", "text", *COMPAT, status=6)
    check("F8 compat is not silent", got.get("text") == "" and got["error"]["code"] == "unsupported_feature", got)
    text("F9-unknown-escape", "aqb", "ab")
    text("F10-odd-hex", "AB@", "AB(cid:4)")
    text("F11-char-spacing", "A B C D", "A BC D")
    chars("F11-char-spacing", [("A", 72, 78.67), ("B", 83.67, 90.34), ("C", 95.34, 102.56), ("D", 107.56, 114.78)])
    chars("G1-offset-mediabox", [("A", 50, 56.67, 84.07)])
    chars("G1-offset-mediabox", [("A", 150, 156.67, -15.93)], compat=True)
    chars("G2-swapped-mediabox", [("A", 72, 78.67, 84.07)])
    chars("G2-swapped-mediabox", [("A", -540, -533.33, 876.07)], compat=True)
    text("G3-outside-cropbox", "cropped away", "cropped away")
    _, _, err = run("G3-outside-cropbox", "text")
    check("G3 flagged", "outside the crop box" in err, err)
    text("W1-empty-unicode", "a c", "a  c")
    got = page("W1-empty-unicode", "words").get("words", [])
    check("W1 words", [w["text"] for w in got] == ["a", "c"], got)
    text("W2-fake-bold", "Total", "TToottaall")
    text("W3-rotated-90", "Total", "latoT")
    text("W4-rotated-180", "Total", "latoT")
    text("W5-small-print", "hello world", "helloworld")
    text("W6-letter-spaced", "BIG", "B I G")
    text("W7-subscript", "H2O", "H O\n2")
    text("W8-columns", "left one\nleft two\nright one\nright two", "left one right one\nleft two right two")


def damaged_cases() -> None:
    # reading /Length has the file scanned again, which leaves fewer objects than the one being read
    text("X1-rescan-shrinks", "mid-line")
    # a ToUnicode map that does not inflate: both pages that use the font say so
    for number in ("1", "2"):
        got = page("X2-damaged-tounicode", "text", "--pages", number, status=6)
        check(f"X2 page {number}", got.get("error", {}).get("code") == "damaged_stream", got)


def layout_cases() -> None:
    # spaced dashes, tracked letters beside plain cells, a mark over a letter, small figures under a word,
    # justified Japanese, a tall bracket beside a line
    text("X3-word-gaps", "- 17 -\nNorway NO 1875.0 Tracked\nab~cd\nTotal\n12\n\u4e00\u4e01\u4e02\u4e03\u4e04\u4e05\u4e06\n{\n- small line")
    # rows of figures with a wide gap are rows, not two columns of prose
    got = page("X4-figure-columns", "text")
    check("X4", got.get("text", "").split("\n")[0] == "0.25 22.50 33.75 44.00 55.25 66.50 71.00 82.25 93.50 14.75 25.00 36.0", got)


def review_fix_cases() -> None:
    # a byte that cannot continue a code is read again, not dropped with the bytes before it
    text("V1-resync-utf8", "ABC\nAB", "ABC\nB")
    text("V2-resync-embedded", "AB\nCD")
    # whatever a page uses and cannot be read: what there is comes out, and the loss is said
    for name, kept in (
        ("V3-dangling-font", "(cid:0)+(cid:0)H(cid:0)D"),
        ("V4-dangling-xobject", "before\nafter"),
        ("V5-untyped-xobject", "before\nafter"),
        ("V6-checksum", "checked"),
        ("V8-garbled-page", ""),
        ("V9-zeroed-content", "keptgone"),
        ("V10-unclosed-text", "half"),
        ("V11-cut-stream", "first"),
    ):
        text(name, kept, status=6, error="damaged_stream")
    text("V7-checksum-good", "checked")
    # a superscript over a subscript stays on two lines
    text("V12-stacked-scripts", "A = w(k-1) + 1\n2m-2k")
    # a footnote marker is a word of its own; an exponent and a subscript are not
    text("V13-footnote-markers", "mus\u00e9e 387 here\nnear 12\nm2\nH2O")
    # marks of a chart's grid are not scripts of the label they run along
    text("V14-grid-marks", "RATE\nI I I")
    # two Japanese characters half a size apart are one label; a whole size apart they are two
    text("V15-cjk-label", "\u7dcf\u6570\n\u7dcf\u6570\n\u7dcf \u6570")


def inspect_cases() -> None:
    # a scan under a fax header and a stamp: enough characters to look like a text page, none of them on the picture
    got = page("V16-scan-fax-header", "inspect")
    check("V16 needs OCR", got.get("needs_ocr") is True and got.get("characters") == 137, got)
    check("V16 large image", got.get("large_images") == [{"coverage": 1.0, "characters": 137, "type": "grey"}], got)


def markdown_cases() -> None:
    code, out, err = run("V17-markdown", "markdown")
    check("V17 status", code == 0, (code, err))
    headings = [line for line in out.splitlines() if line.startswith("#")]
    check("V17 only the title is a heading", headings == ["# A Real Title"], headings)
    check("V17 section mark", "\n\n* * *\n\n" in out, out)
    check("V17 hidden text", "invisible" not in out and "white words" not in out, out)
    entry = "continued on an indented line that also reaches the right hand margin here, and ends."
    check("V17 references stay whole", sum(row.startswith(who) and row.endswith(entry) for row in out.splitlines() for who in ("Adams", "Brown", "Clark", "Davis", "Evans")) == 5, out)
    code, out, err = run("V18-dense-form", "markdown")
    check("V18 a dense form is laid out", code == 0 and out.startswith("```") and "Left box 00: name of the taxpayer and address Right box 00" in out, (code, out[:200], err))


def table_cases() -> None:
    tables("T1-diagonals", [], [[["", ""], ["x", ""]]])
    tables("T2-thick-rules", [[["a", "b"], ["c", "d"]]], [[["", "", "", "", ""], ["", "a", "", "b", ""], ["", "", "", "", ""], ["", "c", "", "d", ""], ["", "", "", "", ""]]])
    tables("T3-white-fills", [], [[["a", "b"]]])
    tables("T4-prose-text-strategy", [], [[["The quick", "brown"], ["Another lin", "e of o"], ["A third line", "ends"]]], "--strategy", "text")
    tables("T5-no-outer-border", [[["a", "b"], ["c", "d"]]], [])
    tables("T6-merged-cell", [[["title across", None], ["c", "d"]]], [[["title across", None], ["c", "d"]]])


def found_table_cases() -> None:
    """The default finder; the files come from make_table_cases.py."""

    def found(name: str, *expected: list) -> dict:
        code, out, err = run(name, "tables", "--json")
        pages = json.loads(out)["pages"] if code == 0 else []
        got = [t for p in pages for t in p.get("tables", [])]
        check(f"{name} tables", got == list(expected), (got, err))
        return pages[-1] if pages else {}

    found("A1-statement", [
        ["", "Year ended June 30,", None], ["", "2024", "2023"], ["Revenue:", "", ""], ["Products", "1,200", "1,100"], ["Services", "300", "250"],
        ["Income before taxes and other\ncharges", "(40)", "75"], ["Total", "$ 1,460", "$ 1,425"],
    ])
    found("A2-headings", [
        ["", "Men", None, "Women", None], ["Age", "Number", "Share", "Number", "Share"], ["0-14", "120", "30.0", "118", "29.1"],
        ["15-64", "210", "52.5", "215", "53.1"], ["65+", "70", "17.5", "72", "17.8"],
    ])
    found("A3-invoice", [
        ["Item", "Qty", "Price", "Amount"], ["Router\nwith two aerials", "2", "40.00", "80.00"], ["Cable", "10", "1.50", "15.00"], ["Support", "1", "99.00", "99.00"],
    ])
    found("A4-lists")
    found("A5-prose")
    ports = [["Port", "Ships", "Tons"], ["Vigo", "12", "340"], ["Bilbao", "31", "980"], ["Gijon", "7", "150"]]
    found("A6-group-rules", ports + [["Cadiz", "15", "410"]])
    found("A7-turned", ports)
    last = found("A8-two-pages", [["Ann", "10"], ["Bob", "20"], ["Cyd", "35"]], [["Dan", "41"], ["Eve", "57"], ["Fay", "60"]])
    check("A8 says that it continues", last.get("continues_page") == 1, last)
    _, out, _ = run("A8-two-pages", "tables")
    check("A8 plain", "# page 2 table 1 (continues page 1 table 1)" in out, out)
    _, _, err = run("A8-two-pages", "tables", "--csv")
    check("A8 csv", "continues table 1 of page 1" in err, err)
    code, out, _ = run("A8-two-pages", "tables", "--jsonl", *COMPAT)
    check("A8 compat says nothing", "continues" not in out, out)
    found("A9-separate", [["Lugo", "10", "12"], ["Soria", "14", "9"], ["Teruel", "3", "5"]], [["Lugo", "11", "13"], ["Soria", "15", "8"], ["Teruel", "4", "6"]])
    found("A10-one-column")
    found("A11-boxed-headings", [
        ["Income", "Number of children", None, None, None], ["", "0", "1", "2", "3"], ["$100", "85", "442", "731", "823"],
        ["$200", "81", "443", "732", "824"], ["$300", "78", "444", "733", "825"], ["$400", "74", "445", "734", "826"],
    ])
    found("A12-pairs", [
        ["Model", "First", None, "Second", None], ["", "MSE", "MAE", "MSE", "MAE"], ["24", ".09", ".24", ".10", ".25"],
        ["48", ".15", ".31", ".16", ".32"], ["96", ".18", ".34", ".20", ".37"],
    ])
    found("A13-parts", [
        ["", "2024", "2023"], ["Sales", "98", "91"], ["Services", "22", "19"], ["Gross margin", "40", "38"], ["Expenses:", "", ""],
        ["Research", "7", "6"], ["Rent", "6", "5"], ["Total", "13", "11"],
    ])
    found("A14-tariff", [
        ["Service", "Fee"], ["1. Statements", ""], ["Up to six months", "0.02 for each entry,\n7.50 at least"],
        ["Up to one year", "0.02 for each entry,\n10.00 at least"], ["Older ones", "0.03 for each entry,\n15.00 at least"], ["2. Cards", "20.00"],
    ])
    found("A15-repeated", [["Markets", "Last year", "This year"], ["Friday", "50.00", "52.00"], ["Saturday", "57.00", "59.00"]],
        [["Gardens", "Last year", "This year"], ["Key", "23.30", "24.50"], ["Water", "17.00", "17.90"]])
    found("A16-order-form", [["Item", "Quantity", "Price"]])
    # `lines` still finds only what is ruled, and turning the rule off gives it
    code, out, _ = run("A1-statement", "tables", "--json", "--strategy", "lines")
    check("A1 lines", json.loads(out)["pages"][0]["tables"] == [], out)
    code, out, _ = run("A6-group-rules", "tables", "--json", "--compat", "auto-tables")
    check("A6 rule off", [len(t) for t in json.loads(out)["pages"][0]["tables"]] == [2], out)


def main() -> None:
    for group in (review_cases, working_cases, better_cases, damaged_cases, layout_cases, review_fix_cases, inspect_cases, markdown_cases, table_cases, found_table_cases):
        group()
    for failure in failures:
        print("FAIL", failure)
    print(f"cases: {passed} checks passed, {len(failures)} failed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
