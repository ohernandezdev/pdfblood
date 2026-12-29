"""Random pages for the net under page breaking: text that is seen without pages has to be on some page.

    blood build pdfblood.layoutdump.main -o build/layout_dump
    python3 tools/html_net.py --cases 10000 --first 0

No browser is needed: the program lays out each page a second time without page breaks and compares. Prints the pages that lose text
and ends with status 1 if there are any. `--show N` prints the page of that number."""
import argparse
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DUMP = Path(__file__).resolve().parent.parent / "build" / "layout_dump"
AT_ONCE = 100


def page(number: int, odd: bool = False) -> str:
    r = random.Random(number)
    count = 0
    inside = 0
    columns = r.random() < 0.3
    turns = r.random() < 0.4
    layers = r.random() < 0.3
    # what is moved out of a box that cuts is cut in browsers too, so such moves are for pages without such boxes
    moves = ["transform:translateY(20px)", "transform:translate(5px,10%)", "transform:scale(1.1);transform-origin:0 0", "transform:rotate(2deg);transform-origin:0 0", "transform:translateY(-20px)"]
    moves = moves if odd else moves[:4] if turns and r.random() < 0.5 else []
    cuts = odd or not moves

    def words(n: int) -> str:
        nonlocal count
        count += n
        out = [f"w{i}" for i in range(count - n, count)]
        if layers and r.random() < 0.2:
            at = r.randrange(n)
            style = r.choice(["mix-blend-mode:multiply", "isolation:isolate", "clip-path:inset(0)", "opacity:.5"])
            out[at] = f"<span style='{style}'>{out[at]}</span>"
        return " ".join(out)

    def rare(p: float, *styles: str) -> str:
        return r.choice(styles) if r.random() < p else ""

    def look() -> str:
        parts = [
            rare(0.3, "overflow:hidden", "overflow:hidden", "overflow:auto", "overflow:clip" if odd else "overflow:hidden", "overflow-x:hidden", "display:flow-root"),
            rare(0.3, "padding:8px", "margin:12px 0", "border:2px solid", "padding:5px 20px;border:1px solid", "margin:30px 10px 50px"),
            rare(0.15, "break-inside:avoid", "break-inside:avoid", "break-before:page", "break-after:avoid", "break-after:page"),
            rare(0.1, "width:50%", "width:90%", "max-width:200px", "min-height:150px"),
            rare(0.05, "position:relative", "line-height:1", "font-size:30px", "text-align:right", "direction:rtl", "border-radius:9px"),
            rare(0.1, "margin-top:-20px", "margin-bottom:-20px", "position:relative;top:-15px") if odd else "",
            rare(0.15, "mix-blend-mode:multiply", "isolation:isolate", "opacity:.5", "clip-path:inset(0)") if layers else "",
            rare(0.2, "transform:scale(.8)", "transform:scale(.75);transform-origin:0 0", "transform:scale(.6);transform-origin:100% 100%",
                 "transform:translateZ(0)", *moves) if turns else "",
        ]
        return ";".join(p for p in parts if p and (cuts or not p.startswith("overflow")))

    def many(depth: int, a: int, b: int) -> str:
        return "".join(box(depth - 1) for _ in range(r.randint(a, b)))

    def table(depth: int) -> str:
        cells = r.randint(1, 4)
        style = r.choice(["", "width:100%", "width:100%;table-layout:fixed", "border-collapse:collapse"])
        out = f"<table style='{style};{look()}'>"
        if r.random() < 0.2:
            out += f"<caption>{words(3)}</caption>"
        if r.random() < 0.4:
            out += "<thead><tr>" + "".join(f"<th>{words(1)}" for _ in range(cells)) + "</thead>"
        if r.random() < 0.2:
            out += "<tfoot><tr>" + "".join(f"<td>{words(1)}" for _ in range(cells)) + "</tfoot>"
        for _ in range(r.choice([2, 5, 12, 30])):
            out += "<tr>"
            for _ in range(cells):
                inner = box(depth - 2) if r.random() < 0.15 else words(r.choice([1, 2, 5, 12]))
                span = f" rowspan={r.randint(2, 4)}" if r.random() < 0.04 else ""
                out += f"<td{span}>{inner}"
        return out + "</table>"

    def box(depth: int) -> str:
        nonlocal inside
        t = r.random()
        if depth <= 0 or t < 0.22:
            return f"<p>{words(r.choice([2, 8, 20, 60, 150]))}</p>"
        if t < 0.38:
            return f"<div style='{look()}'>{many(depth, 1, 4)}</div>"
        if t < 0.52:
            side = r.choice(["left", "right"])
            wide = r.choice(["30%", "45%", "100px", "auto"])
            inner = words(2) if r.random() < 0.4 else many(depth, 1, 2)
            return f"<div style='float:{side};width:{wide};{look()}'>{inner}</div>"
        if t < 0.62:
            return table(depth)
        if t < 0.65:
            # rows and columns inside each other in a box that cuts
            kinds = ["display:flex", "display:flex;flex-wrap:wrap", "display:flex;flex-direction:column", "display:grid", "display:grid;grid-template-columns:1fr 1fr"]
            items = "".join(f"<div style='{r.choice(kinds)};{r.choice(['', 'width:50%', 'flex:1', 'min-width:0', 'flex:1;min-width:0;min-height:0'])};{look()}'>{many(depth, 1, 3)}</div>" for _ in range(r.randint(1, 3)))
            return f"<div style='overflow:{r.choice(['hidden', 'auto']) if cuts else 'visible'};{look()}'><div style='{r.choice(kinds)};{look()}'>{items}</div></div>"
        if t < 0.75:
            how = r.choice(["", "flex-wrap:wrap", "flex-wrap:wrap", "align-items:center", "flex-direction:column", "gap:9px"])
            wide = ["", "flex:1", "flex:1;min-width:0", "width:40%", "width:50%", r.choice(["height:60px", "height:60px;overflow:hidden"]) if odd else "min-width:80px"]
            items = "".join(f"<div style='{r.choice(wide)};{look()}'>{box(depth - 1)}</div>" for _ in range(r.randint(1, 4)))
            return f"<div style='display:{'inline-flex' if r.random() < 0.25 and (odd or not inside) else 'flex'};{how};{look()}'>{items}</div>"
        if t < 0.8:
            how = r.choice(["1fr 1fr", "100px 1fr", "repeat(3,1fr)", "minmax(0,1fr) auto"])
            least = r.choice(["", "", "min-width:0", "min-width:0;min-height:0", "min-width:30%"])
            items = "".join(f"<div style='{least}'>{box(depth - 1)}</div>" for _ in range(r.randint(2, 6)))
            return f"<div style='display:grid;grid-template-columns:{how};{look()}'>{items}</div>"
        if t < 0.89 and (odd or not inside):
            wide = r.choice(["48%", "90%", "auto", "200px"])
            return f"<div style='display:inline-block;width:{wide};{look()}'>{many(depth, 1, 3)}</div>"
        if t < 0.92:
            return f"<h2>{words(3)}</h2>"
        if t < 0.96:
            return "<ul>" + "".join(f"<li>{words(r.choice([2, 9, 30]))}" for _ in range(r.randint(2, 12))) + "</ul>"
        if columns:
            inside += 1
            out = f"<div style='columns:{r.choice([2, 3])};{rare(0.3, 'column-fill:auto', 'column-gap:0')};{look()}'>{many(depth, 1, 4)}</div>"
            inside -= 1
            return out
        return f"<div style='position:relative;{look()}'>{many(depth, 1, 2)}<div style='position:absolute;right:0;top:0;width:60px'>{words(1)}</div></div>"

    size = r.choice(["A5", "A4", "400px 300px", "600px 400px"])
    font = r.choice(["8px/1.4", "10px/1.2", "12px/1.5", "13px/18px"])
    body = "".join(box(4) for _ in range(r.randint(2, 6)))
    margin = rare(0.3, "@bottom-center{content:counter(page)}", "@top-left{content:'Report'}@bottom-right{content:counter(page) ' / ' counter(pages)}")
    return f"<!DOCTYPE html><style>@page{{size:{size};margin:{r.choice(['10mm', '30px', '40px 20px'])};{margin}}}body{{margin:0;font:{font} Ahem}}</style>{body}"


def run(first: int, count: int, odd: bool) -> list[str]:
    pages = [page(n, odd) for n in range(first, first + count)]
    try:
        p = subprocess.run([str(DUMP), "net"], input="\0".join(pages).encode(), capture_output=True, timeout=30 + count)
    except subprocess.TimeoutExpired:
        return [f"{first} to {first + count - 1}: no answer"]
    if p.returncode not in (0, 1):
        return [f"{first} to {first + count - 1}: status {p.returncode}: {p.stderr.decode(errors='replace')[:300]}"]
    out = []
    for line in p.stdout.decode().splitlines():
        at, _, rest = line.partition(": ")
        out.append(f"{first + int(at)}: {rest}")
    return out


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--cases", type=int, default=2000)
    a.add_argument("--first", type=int, default=0)
    a.add_argument("--jobs", type=int, default=4)
    a.add_argument("--show", type=int)
    a.add_argument("--odd", action="store_true", help="also what browsers lose as well: boxes in one piece in columns, set heights, margins below 0, `overflow: clip`")
    args = a.parse_args()
    if args.show is not None:
        print(page(args.show, args.odd))
        return 0
    starts = range(args.first, args.first + args.cases, AT_ONCE)
    bad: list[str] = []
    with ThreadPoolExecutor(args.jobs) as pool:
        for found in pool.map(lambda n: run(n, min(AT_ONCE, args.first + args.cases - n), args.odd), starts):
            bad += found
    for line in bad:
        print(line)
    print(f"{args.cases} pages, {len(bad)} lose text")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
