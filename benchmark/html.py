"""Time and memory of making PDFs from HTML, beside Chromium and WeasyPrint: a new process for each PDF, its start included.

  python3 benchmark/html.py [--chromium PATH] [--weasyprint PATH] [--rounds 9] [--quiet 3] [--only invoice,text]

The four pages are made here, from invented words and figures: an invoice, a report with headings, tables and lists, a ledger of 9,000
rows, and text. The tools take turns. The time is the median of all rounds; the memory is the most that the process and those it started
held at one time, pages that they share counted once, looked at every few milliseconds in rounds of their own. Linux."""

import argparse
import pathlib
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

from run import Others

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORDS = """the of a to in is that for on with as by at from it an be this are or which was were not have has its their more between under over after before
 water harbour timber cost year report table figure season price island winter measure village market bridge account method result change number letter paper
 weather morning distance material question answer council history northern southern river station railway engine kitchen garden window careful several
 different possible important general public simple common recent early late small large open""".split()
STYLE = """@page { size: A4; margin: 20mm 18mm; @bottom-center { content: counter(page) " / " counter(pages); font-size: 8pt } }
body { font: 10.5pt/1.45 serif } h1, h2 { font-family: sans-serif; color: #234 } h1 { break-before: page } table { width: 100%; border-collapse: collapse; margin: 1em 0 }
th, td { border-bottom: 1px solid #ccc; padding: 3px 6px; text-align: right } th { background: #234; color: white } :is(th, td):first-child { text-align: left }"""


def sentences(r: random.Random, n: int) -> str:
    out = []
    while n > 0:
        k = min(n, r.randint(6, 22))
        out.append(" ".join(r.choice(WORDS) for _ in range(k)).capitalize() + ".")
        n -= k
    return " ".join(out)


def table(r: random.Random, rows: int) -> str:
    head = "<thead><tr><th>Account<th>Date<th>Debit<th>Credit<th>Balance</thead>"
    return f"<table>{head}" + "".join(f"<tr><td>{r.choice(WORDS).capitalize()} {r.randint(100, 999)}<td>2026-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}<td>{r.uniform(1, 9999):,.2f}<td>{r.uniform(1, 9999):,.2f}<td>{r.uniform(1, 99999):,.2f}" for _ in range(rows)) + "</table>"


def pages() -> dict[str, str]:
    r = random.Random(17)
    page = lambda title, body: f"<!doctype html><html lang=en><meta charset=utf-8><title>{title}</title><style>{STYLE}</style>{body}"
    invoice = re.search(r"^```html\n(.*?)^```$", (ROOT / "README.md").read_text(), flags=re.S | re.M)
    report = "".join(f"<h1>{i}. {sentences(r, 4)}</h1>" + "".join(f"<h2>{i}.{k} {sentences(r, 5)}</h2><p>{sentences(r, 130)}</p><ul>{''.join(f'<li>{sentences(r, 12)}' for _ in range(4))}</ul>{table(r, 9)}<p>{sentences(r, 90)}" for k in range(1, 4)) for i in range(1, 8))
    return {
        "invoice": invoice[1] if invoice else page("Invoice 17", f"<h2>Invoice 17</h2>{table(r, 6)}"),
        "report": page("Report", report),
        "ledger": page("Ledger", table(r, 9000)),
        "text": page("Text", "".join(f"<p>{sentences(r, r.randint(40, 160))}" for _ in range(1385))),
    }


def held(pid: int) -> int:
    """Kilobytes that a process and all below it hold."""
    try:
        found = re.search(r"^Pss:\s+(\d+)", pathlib.Path(f"/proc/{pid}/smaps_rollup").read_text(), flags=re.M)
        below = [c for t in pathlib.Path(f"/proc/{pid}/task").iterdir() for c in (t / "children").read_text().split()]
        return int(found[1] if found else 0) + sum(held(int(c)) for c in below)
    except OSError:
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--binary", default=ROOT / "pdfblood")
    parser.add_argument("--chromium")
    parser.add_argument("--weasyprint")
    parser.add_argument("--rounds", type=int, default=9)
    parser.add_argument("--quiet", type=float, default=3, help="a round is taken again when other programs keep more threads busy than this")
    parser.add_argument("--only", default="invoice,report,ledger,text")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as place:
        home = pathlib.Path(place)

        def command(tool: str, source: pathlib.Path, out: pathlib.Path) -> list[str]:
            if tool == "pdfblood":
                return [str(args.binary), "from-html", str(source), "-o", str(out), "--force"]
            if tool == "Chromium":
                return [args.chromium, "--headless", "--disable-gpu", "--no-sandbox", "--no-first-run", "--no-pdf-header-footer", f"--user-data-dir={home / 'profile'}", f"--print-to-pdf={out}", source.as_uri()]
            return [args.weasyprint, str(source), str(out)]

        tools = ["pdfblood", *(["Chromium"] if args.chromium else []), *(["WeasyPrint"] if args.weasyprint else [])]
        print(f"load {pathlib.Path('/proc/loadavg').read_text().split()[0]}, {args.rounds} rounds")
        for name, text in pages().items():
            if name not in args.only.split(","):
                continue
            source = home / f"{name}.html"
            source.write_text(text, encoding="utf-8")
            times: dict[str, list[float]] = {tool: [] for tool in tools}
            k, again = 0, 0
            while k < args.rounds:
                others, taken = Others(), {}
                for tool in tools:
                    # what takes longest is not asked so often
                    if times[tool] and times[tool][0] > 3 and k >= 3:
                        continue
                    out = home / f"{name}-{tool}.pdf"
                    began = time.perf_counter()
                    done = subprocess.run(command(tool, source, out), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=300)
                    taken[tool] = time.perf_counter() - began
                    if done.returncode not in (0, 6) or not out.is_file():
                        sys.exit(f"{tool} makes no PDF of {name}: {done.stderr.decode(errors='replace')[-500:]}")
                # when other programs kept the computer busy the round does not count
                if (threads := others.threads()) > args.quiet:
                    again += 1
                    if again > 60:
                        sys.exit(f"other programs keep {threads:.1f} threads busy")
                    time.sleep(2)
                    continue
                k += 1
                for tool, seconds in taken.items():
                    times[tool].append(seconds)
            print(f"{name}: {again} rounds taken again")
            for tool in tools:
                out = home / f"{name}-{tool}.pdf"
                run, most = subprocess.Popen(command(tool, source, out), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), 0
                while run.poll() is None:
                    most = max(most, held(run.pid))
                    time.sleep(0.002)
                info = subprocess.run([args.binary, "info", out], capture_output=True, text=True)
                count = re.search(r'"page_count":\s*(\d+)', info.stdout)
                print(f"{name:8} {tool:11} {1000 * statistics.median(times[tool]):8.1f} ms  best {1000 * min(times[tool]):8.1f}  {most / 1024:6.0f} MB  {count[1] if count else '?':>4} pages  {out.stat().st_size / 1024:7.0f} KB")
            shutil.rmtree(home / "profile", ignore_errors=True)


if __name__ == "__main__":
    main()
