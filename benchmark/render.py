"""Puts the numbers of results.json and quality.json where they are shown: README.md, docs/benchmark.md
and the chart docs/speed.svg. With --check nothing is written, and it fails if any of them is out of date.
"""

import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SPEED = json.loads((HERE / "results.json").read_text())
QUALITY = json.loads((HERE / "quality.json").read_text())
ENGINES = ["pdfblood", "PyMuPDF4LLM", "opendataloader", "pdfplumber", "PyMuPDF", "pdftotext", "MarkItDown"]
TASKS = {"text": "Plain text", "tables": "Tables", "markdown": "Markdown with tables"}


def rows(task: str) -> list[dict]:
    """The results of one task, fastest first; tools that failed on a file come last, whatever their time."""
    return sorted((r for r in SPEED["results"] if r["task"] == task), key=lambda r: (bool(r["failed"]), r["seconds"]))


def one(engine: str, task: str) -> dict:
    return next(r for r in SPEED["results"] if (r["engine"], r["task"]) == (engine, task))


def number(value: float) -> str:
    return f"{value:.0f}" if value >= 10 else f"{value:.1f}"


def seconds(value: float) -> str:
    return f"{value:.0f} s" if value >= 10 else f"{value:.1f} s" if value >= 2 else f"{value:.2f} s"


def bold(text: str, yes: bool) -> str:
    return f"**{text}**" if yes else text


def busy() -> bool:
    return max(r["load"] for r in SPEED["results"]) > SPEED["machine"]["threads"] / 4


def share(value: float, unit: str) -> str:
    return f"{value} {unit}" if unit else f"{value:.2f}"


def times(ratio: float) -> str:
    """A ratio in words, always rounded down."""
    whole = int(ratio)
    return "more than twice" if whole == 2 else f"{whole} times"


def top() -> str:
    """The three points at the top. Each measure is held against the best of the others, whichever tool that is."""
    ours = one("pdfblood", "markdown")
    others = [r for r in rows("markdown") if r["engine"] != "pdfblood" and not r["failed"]]
    fast, light = min(others, key=lambda r: r["seconds"]), min(others, key=lambda r: r["peak_mb"])
    tables = QUALITY["measures"][0]["values"]
    mine, theirs = tables["pdfblood"][0], tables["pdfplumber"][0]
    exact = times(mine / theirs)
    return "\n".join([
        f"- **{exact[0].upper()}{exact[1:]} as many pages with every table exact** as pdfplumber: {mine} % against {theirs} % of business pages with tables.",
        f"- **{times(fast['seconds'] / ours['seconds'])} faster and {times(light['peak_mb'] / ours['peak_mb'])} lighter** than the nearest tools that also write Markdown with tables: "
        f"{ours['pages']} pages in {seconds(ours['seconds'])} against {seconds(fast['seconds'])} ({fast['engine']}), "
        f"in {number(ours['peak_mb'])} MB of memory against {number(light['peak_mb'])} MB ({light['engine']})." + (" First figures, see below." if busy() else ""),
        f"- **One {number(ours['installed_mb'])} MB binary.** No Python, no Java, no models.",
    ])


def quality(intervals: bool) -> str:
    names = [e for e in ENGINES if any(e in m["values"] for m in QUALITY["measures"])]
    lines = ["| | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    measures = QUALITY["measures"]
    if not intervals:
        # The first two measures are the same pages and the same question, asked of two of our commands. In one row
        # our cell gives both figures, and the cell of pdfplumber says which of them it stands against.
        by_command, by_markdown = (m["values"] for m in measures[:2])
        cells = {name: f"{v[0]} %" for name, v in by_markdown.items()}
        cells["pdfblood"] = f"**{by_markdown['pdfblood'][0]} %** (`tables`: **{by_command['pdfblood'][0]} %**)"
        cells["pdfplumber"] = f"{by_command['pdfplumber'][0]} % (against `tables`)"
        lines.append("| Every table of the page exact | " + " | ".join(cells[name] for name in names) + " |")
        measures = measures[2:]
    for m in measures:
        best = max(v[0] for v in m["values"].values())
        cells = []
        for name in names:
            if name not in m["values"]:
                cells.append("–")
                continue
            value, low, high = m["values"][name]
            cell = bold(share(value, m["unit"]), value == best)
            cells.append(cell + (f" ({low}–{high})" if intervals else ""))
        lines.append(f"| {m['name']}{f' ({m['pages']} pages)' if intervals else ''} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def speed(full: bool) -> str:
    extra = " Pages per second | Version |" if full else ""
    lines = [f"| | | {SPEED['pages']} pages | Peak memory | On disk |{extra}", "|---|---|---|---|---|" + ("---|---|" if full else "")]
    for task, title in TASKS.items():
        group = rows(task)
        whole = [r for r in group if not r["failed"]]
        for i, r in enumerate(group):
            time = bold(seconds(r["seconds"]), r is whole[0]) if not r["failed"] else f"failed on {len(r['failed'])} files"
            memory = bold(f"{number(r['peak_mb'])} MB", r["peak_mb"] == min(x["peak_mb"] for x in whole))
            size = "part of Poppler" if r["installed_mb"] is None else f"{number(r['installed_mb'])} MB" + (" and Java" if r["engine"] == "opendataloader" else "")
            size = bold(size, r["installed_mb"] is not None and r["installed_mb"] == min(x["installed_mb"] for x in whole if x["installed_mb"]))
            more = f" {r['pages'] / r['seconds']:.0f} | {r['version']} |" if full else ""
            lines.append(f"| {title if i == 0 else ''} | {r['engine']} | {time} | {memory} | {size} |{more}")
    return "\n".join(lines)


def conditions() -> str:
    m = SPEED["machine"]
    runs = {r["runs"] for r in SPEED["results"]}
    many = f"medians of {runs.pop()} runs" if len(runs) == 1 else f"medians of {min(runs)} to {max(runs)} runs"
    text = f"{SPEED['files']} public PDFs, {SPEED['pages']} pages, one process per file, {many}, {m['cpu']}, {max(r['date'] for r in SPEED['results'])}, pdfblood at `{SPEED['commit']}`."
    if busy():
        text += " **First figures, taken while the computer was busy with other work: they are to be measured again.**"
    return text


def quality_source() -> str:
    versions = "; ".join(f"{name} {version}" for name, version in QUALITY["versions"].items())
    notes = " ".join(m["note"] for m in QUALITY["measures"] if m.get("note"))
    return f"Measured on {QUALITY['date']} with pdfblood at `{QUALITY['build']}`, default settings, against {versions}. {notes}"


def chart_words() -> str:
    parts = [f"{r['engine']} {seconds(r['seconds'])} and {number(r['peak_mb'])} MB" for r in rows("markdown")]
    return f"![Time and peak memory to turn {SPEED['pages']} pages into Markdown: {'; '.join(parts)}](docs/speed.svg)"


def chart() -> str:
    """Two panels of bars, one scale each: time and memory of the Markdown task."""
    ink, soft, surface, ours, others = "#191919", "#666666", "#ffffff", "#2a78d6", "#b9b9b9"
    group = [r for r in rows("markdown") if not r["failed"]]
    left, plot, step, top_y, bar = 128, 250, 34, 84, 18
    height = top_y + step * len(group) + 14
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 860 {height}" width="860" height="{height}" role="img" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
        f"<title>{SPEED['pages']} pages to Markdown: time and peak memory</title>",
        f'<rect width="860" height="{height}" rx="8" fill="{surface}"/>',
        f'<text x="20" y="30" font-size="17" font-weight="600" fill="{ink}">{SPEED["pages"]} pages to Markdown with tables</text>',
    ]
    panels = [(left, "Time, start-up of the others not counted", "seconds", seconds), (left + plot + 110, "Peak memory", "peak_mb", lambda v: f"{number(v)} MB")]
    for x, title, key, show in panels:
        out.append(f'<text x="{x}" y="{top_y - 20}" font-size="13" fill="{soft}">{title}</text>')
        most = max(r[key] for r in group)
        for i, r in enumerate(group):
            y, width = top_y + i * step, max(2.0, plot * r[key] / most)
            round_ = min(4.0, width)
            mine = r["engine"] == "pdfblood"
            weight = ' font-weight="600"' if mine else ""
            if x == left:
                out.append(f'<text x="{left - 10}" y="{y + 14}" font-size="13" text-anchor="end" fill="{ink}"{weight}>{r["engine"]}</text>')
            out.append(f'<path d="M{x} {y}h{width - round_:.1f}a{round_:.1f} {round_:.1f} 0 0 1 {round_:.1f} {round_:.1f}v{bar - 2 * round_:.1f}a{round_:.1f} {round_:.1f} 0 0 1 -{round_:.1f} {round_:.1f}h-{width - round_:.1f}z" fill="{ours if mine else others}"/>')
            out.append(f'<text x="{x + width + 7:.1f}" y="{y + 14}" font-size="13" fill="{ink}"{weight}>{show(r[key])}</text>')
        out.append(f'<path d="M{x - 0.5} {top_y - 6}V{height - 16}" stroke="#d0d0d0"/>')
    return "\n".join([*out, "</svg>", ""])


BLOCKS = {
    "top": top,
    "quality": lambda: quality(False),
    "quality-full": lambda: quality(True),
    "quality-source": quality_source,
    "speed": lambda: speed(False),
    "speed-full": lambda: speed(True),
    "conditions": conditions,
    "chart": chart_words,
}


def filled(text: str) -> str:
    def put(match: re.Match) -> str:
        return f"<!-- numbers: {match[1]} -->\n{BLOCKS[match[1]]()}\n<!-- end -->"

    return re.sub(r"<!-- numbers: ([a-z-]+) -->\n.*?<!-- end -->", put, text, flags=re.S)


def main() -> None:
    check = "--check" in sys.argv[1:]
    wanted = {ROOT / "docs" / "speed.svg": chart()}
    for name in ("README.md", "docs/benchmark.md"):
        wanted[ROOT / name] = filled((ROOT / name).read_text())
    for path, text in wanted.items():
        if not path.is_file() or path.read_text() != text:
            if check:
                sys.exit(f"{path.relative_to(ROOT)} does not show the numbers of benchmark/*.json: run python3 benchmark/render.py")
            path.write_text(text)
    print("numbers: README.md, docs/benchmark.md and docs/speed.svg are up to date")


if __name__ == "__main__":
    main()
