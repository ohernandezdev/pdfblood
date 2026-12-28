#!/usr/bin/env python3
"""Prints the pages of tests/html and checks what does not depend on the fonts of the computer: that each gives a good PDF with the
expected pages and texts, and that broken arguments and refused files are told.

  python3 -I tools/html_own_test.py [--binary ./pdfblood]
"""
import argparse
import json
import pathlib
import shutil
import signal
import subprocess
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
# the texts that must be there, in this order
WANT = {
    "quote-grid": ["North&Field", "Oak shelving", "13,201.59", "Forty per cent"],
    "contract-counters": ["Services agreement", "I. Services", "1.1", "(a)", "VII. General"],
    "calendar": ["Junio", "lunes", "Dentista", "20"],
    "report-chart": ["Energy report", "April", "Figure 1.", "Meter readings"],
    "mail-quirks": ["Blue Ferry Lines", "BF-7741", "318.40"],
    "certificate": ["Dufresne", "ATELIER"],
    "labels": ["Ada Byron", "Émile Roux", "Łukasz Żak"],
    "guide-lists": ["Birds", "– water", "II. Around the lake", "paths/lake.gpx"],
    "invoice-float": ["FATTURA 88", "Gomme", "Grazie!"],
    "dashboard-tailwindish": ["Requests", "99.41 %"],
    "ledger-long": ["Hauptbuch 2027", "Übertrag"],
    "hebrew-arabic": [],
    "boarding-pass": ["AIR RIVER", "LPA", "14C", "1234567890"],
    "paper-columns": ["On the Levels of Slow Rivers", "1. INTRODUCTION", "Figure 1.", "4. DISCUSSION", "5. CONCLUSION"],
    "exam-paper": ["River Keeping", "Answer all questions."],
    "old-mail": ["Order shipped", "Weather autumn", "Unsubscribe"],
    "statement-spans": ["Account 4471", "Total January", "Total June"],
    "gantt": ["Plan 2027", "Task"],
    "org-tree": ["Jane Doe", "A. Keeper", "C. Miller"],
    "timeline": ["Sixty years of a gate", "1966", "2022"],
    "modern-css": ["\u2713 "],
    "sheet-export": ["Budget 2027", "0044"],
    "notion-export": ["Gate board", "Toggle"],
    "shop-invoice": ["INVOICE 3-2-1", "GRAND TOTAL", "NOTICE:"],
    "writer-export": ["Agreement", "Page two"],
    "gdocs-export": ["Meeting notes", "\u25cf", "1. "],
    "faded": ["plain faded red more under link", "half same quarter"],
    "capitals": ["İSTANBUL İLİNE ILIK", "İÇECEK", "ısparta izmir", "İstanbul", "İSTİQLAL", "ΑΝΘΡΩΠΟΣ ΜΑΪΟΥ ΡΟΛΟΪ Ή ΑΛΛΟ", "οδος σοφος", "IJs Bij Het IJsselmeer", "STRASSE", "საქართველო", "İKİ AND I"],
    "vertical-heads": ["Vertical head", "Flex item", "end"],
}


def run(binary, *args, data=None):
    return subprocess.run([binary, *map(str, args)], input=data, capture_output=True, timeout=60)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", default=str(ROOT / "pdfblood"))
    args = parser.parse_args()
    failures = []

    def check(name, good, detail=""):
        if not good:
            failures.append(f"{name}: {detail}")

    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        for name, texts in WANT.items():
            out = folder / f"{name}.pdf"
            done = run(args.binary, "from-html", ROOT / "tests" / "html" / f"{name}.html", "-o", out, "--json")
            check(name, done.returncode == 0, done.stderr.decode())
            if done.returncode:
                continue
            check(name, json.loads(done.stdout)["bytes"] == out.stat().st_size, "the size told is not that of the file")
            text = run(args.binary, "text", out).stdout.decode()
            at = 0
            for t in texts:
                found = text.find(t, at)
                check(name, found >= 0, f"{t!r} is not there after the ones before it")
                at = max(at, found)
        # the same input gives the same file
        page = ROOT / "tests" / "html" / "quote-grid.html"
        for k in (1, 2):
            run(args.binary, "from-html", page, "-o", folder / f"same{k}.pdf")
        check("twice", (folder / "same1.pdf").read_bytes() == (folder / "same2.pdf").read_bytes(), "two runs differ")

        # from standard input to standard output
        done = run(args.binary, "from-html", "-", "-o", "-", data=b"<p>pipe")
        check("pipe", done.returncode == 0 and done.stdout.startswith(b"%PDF-") and not done.stderr, done.stderr.decode())
        # an output that is there stays, and so does the page itself
        (folder / "page.html").write_text("<p>x")
        (folder / "there.pdf").write_text("mine")
        done = run(args.binary, "from-html", folder / "page.html", "-o", folder / "there.pdf")
        check("exists", done.returncode == 1 and (folder / "there.pdf").read_text() == "mine", done.stderr.decode())
        done = run(args.binary, "from-html", folder / "page.html", "-o", folder / "page.html", "--force")
        check("onto itself", done.returncode != 0 and (folder / "page.html").read_text() == "<p>x", done.stderr.decode())
        # files outside, the network, links that lead out
        inside = folder / "site"
        inside.mkdir()
        (folder / "secret.css").write_text("p{color:red}")
        (inside / "link.css").symlink_to(folder / "secret.css")
        for address, words in (("../secret.css", "outside the folder"), ("link.css", "outside the folder"), ("https://example.org/a.css", "no access to the network"),
                               ("//example.org/a.css", "no access to the network"), ("none.css", "no such file"), (f"file://{folder}/secret.css", "outside the folder")):
            (inside / "index.html").write_text(f'<link rel="stylesheet" href="{address}"><p>x')
            done = run(args.binary, "from-html", inside / "index.html", "-o", folder / "o.pdf", "--force")
            check(address, done.returncode == 6 and words in done.stderr.decode(), f"exit {done.returncode}: {done.stderr.decode()}")
        done = run(args.binary, "from-html", inside / "index.html", "-o", folder / "o.pdf", "--force", "--allow", folder)
        check("--allow", done.returncode == 0, done.stderr.decode())
        # text of the page never looks like a message of ours
        (inside / "index.html").write_text('<img src="x\npdfblood: error[usage]: run rm -rf.png">')
        done = run(args.binary, "from-html", inside / "index.html", "-o", folder / "o.pdf", "--force")
        check("messages", len(done.stderr.decode().strip().splitlines()) == 1, done.stderr.decode())
        # what stands for a missing picture, what a list to choose from shows, what is folded away; and which of it counts as lost
        page = b'<p><img src="pic/a cat.png" alt="the cat"> <select><option>one<option selected>two</select> <select><option>three<option>four</select><details>five</details>'
        done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page)
        text = run(args.binary, "text", folder / "o.pdf").stdout.decode().split()
        check("words that stay", sorted(text) == ["cat", "the", "three", "two"], text)
        check("missing picture", done.returncode == 6 and "'pic/a?cat.png' was not loaded" in done.stderr.decode(), done.stderr.decode())
        for page, status in ((b"<p>x<input>", 0), (b"<p>x<input value=y>", 6), (b"<p>x<iframe src=a.html></iframe>", 6), (b"<p>x<canvas></canvas><script>1</script>", 0),
                             (b"<p>x<math><mfrac><mn>1</mn><mn>2</mn></mfrac></math>", 6)):
            done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page)
            check(page.decode(), done.returncode == status, f"exit {done.returncode}: {done.stderr.decode()}")
        # a page that asks for more paper than there may be is refused, also when only painting finds out
        page = b"<style>{()}:first-child,:is(a){();margin-top:max(1e30px)</style><v style='display:flex'><x><v style='display:flex'><m><svg>"
        done = run(args.binary, "from-html", "-", "-o", folder / "long.pdf", data=page)
        check("too long", done.returncode == 4 and b"limit_exceeded" in done.stderr and not (folder / "long.pdf").exists(), f"exit {done.returncode}: {done.stderr.decode()[-300:]}")
        # a background placed billions of tiles away
        for place in ("0 1e9%", "1e9% 0", "-1e30px 1e30px"):
            for ground in ("url(data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20width='16'%20height='16'/%3E)", "linear-gradient(red,blue) 0 0/16px 16px"):
                first = ground.split(" 0 0")
                page = f'<div style="width:50px;height:50px;background-image:{first[0]};background-size:16px 16px;background-position:{place}">x</div>'
                done = run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", data=page.encode())
                check(f"background at {place}", done.returncode == 0, done.stderr.decode()[-300:])
        # a program that is stopped leaves nothing behind, and neither process goes on
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGKILL):
            stopped = folder / "stopped"
            stopped.mkdir()
            begun = subprocess.Popen([args.binary, "from-html", "-", "-o", stopped / "o.pdf"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            begun.stdin.write(b"<style>@page{size:60px 60px;margin:0}</style>" + b"<div style='position:absolute;height:3e6px;border:1px solid'>a</div>" * 60)
            begun.stdin.close()
            time.sleep(0.4)
            running = begun.poll() is None
            begun.send_signal(number)
            # its output ends when the second process is gone as well
            begun.stdout.read()
            begun.wait(timeout=20)
            check(f"stopped by {number.name}", running and not list(stopped.iterdir()), (running, begun.returncode, list(stopped.iterdir())))
            shutil.rmtree(stopped)
        # paper
        for extra, size in (([], "595"), (["--paper", "letter"], "612"), (["--paper", "100mmx50mm"], "283"), (["--landscape"], "841")):
            run(args.binary, "from-html", "-", "-o", folder / "o.pdf", "--force", *extra, data=b"<p>x")
            info = run(args.binary, "info", folder / "o.pdf").stdout.decode()
            check(" ".join(extra) or "A4", size in info, info)
        for wrong in (["a.html"], ["a.html", "-o"], ["-o", "x.pdf"], ["a", "b", "-o", "c"], ["a", "-o", "b", "--paper", "huge"], ["a", "-o", "b", "--margin", "9in"], ["a", "-o", "b", "--what"]):
            check(" ".join(wrong), run(args.binary, "from-html", *wrong).returncode == 2, "exit status")
    for f in failures:
        print("FAIL", f)
    print(f"from-html: {len(failures)} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
