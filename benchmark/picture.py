"""Draws docs/example.png: a part of a page of a public PDF, and beside it the Markdown that pdfblood makes of it.

Both halves come from a real run: pdftoppm renders the page, and the output of the command that README.md shows
is rendered as it is, in a style like GitHub's. The empty margins of the page are cut off.

  uv run --no-project --with markdown-it-py --with pillow benchmark/picture.py [--binary ./pdfblood] [--chrome PATH]

Needs pdftoppm and Chrome or Chromium.
"""

import argparse
import base64
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

from markdown_it import MarkdownIt
from PIL import Image, ImageOps

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILES = ROOT / ".cache" / "benchmark" / "files"
WIDTH, SCALE = 960, 2  # CSS pixels, and image pixels for each of them

STYLE = """
* { box-sizing: border-box; }
body { margin: 0; width: 960px; background: #fff; color: #1f2328; font: 11px/1.45 system-ui, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif; }
main { display: flex; gap: 16px; padding: 12px; align-items: stretch; }
section { flex: 1 1 0; min-width: 0; border: 1px solid #d1d9e0; border-radius: 8px; overflow: hidden; }
header { padding: 6px 12px; background: #f6f8fa; border-bottom: 1px solid #d1d9e0; font-weight: 600; font-size: 12px; }
img { display: block; width: 100%; }
article { padding: 10px 14px; }
p { margin: 0 0 8px; }
table { border-collapse: collapse; width: 100%; }
td, th { border: 1px solid #d1d9e0; padding: 0 7px; line-height: 14.5px; text-align: left; }
tr:nth-child(2n) td { background: #f6f8fa; }
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=pathlib.Path, default=ROOT / "pdfblood")
    parser.add_argument("--chrome", default=next((p for n in ("google-chrome", "chromium", "chrome-headless-shell") if (p := shutil.which(n))), None))
    args = parser.parse_args()
    if not args.chrome or not shutil.which("pdftoppm"):
        sys.exit("needs pdftoppm and Chrome (--chrome PATH)")

    # the command stands in README.md, where tools/readme_test.py checks it too
    command = re.search(r"^\$ pdfblood (markdown --crop (\S+) (\S+))$", (ROOT / "README.md").read_text(), flags=re.M)
    x0, top, x1, bottom = (float(v) for v in command[2].split(","))
    pdf = FILES / command[3]
    words = shlex.split(command[1])[:-1]
    markdown = subprocess.run([args.binary.resolve(), *words, pdf], capture_output=True, check=True).stdout.decode()

    with tempfile.TemporaryDirectory() as place:
        home = pathlib.Path(place)
        dots = 200
        box = [str(round(v * dots / 72)) for v in (x0, top, x1 - x0, bottom - top)]
        subprocess.run(["pdftoppm", "-r", str(dots), "-f", "1", "-l", "1", "-x", box[0], "-y", box[1], "-W", box[2], "-H", box[3], "-png", "-singlefile", pdf, home / "page"], check=True)
        # the empty margins of the page are cut off, a little white goes around
        page = Image.open(home / "page.png").convert("RGB")
        left, upper, right, lower = page.convert("L").point(lambda v: 255 if v < 200 else 0).getbbox()
        ImageOps.expand(page.crop((left, upper, right, lower)), border=40, fill="white").save(home / "page.png")
        image = base64.b64encode((home / "page.png").read_bytes()).decode()
        body = MarkdownIt("commonmark").enable("table").render(markdown)
        (home / "picture.html").write_text(
            f'<!doctype html><meta charset="utf-8"><style>{STYLE}</style><main>'
            f'<section><header>The top of a page of a PDF</header><img src="data:image/png;base64,{image}"></section>'
            f"<section><header>The Markdown that pdfblood makes of it, rendered</header><article>{body}</article></section></main>"
        )
        subprocess.run([args.chrome, "--headless", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={home / 'chrome'}", f"--force-device-scale-factor={SCALE}",
                        f"--window-size={WIDTH},1400", f"--screenshot={home / 'shot.png'}", f"file://{home / 'picture.html'}"], check=True, stderr=subprocess.DEVNULL, timeout=60)
        shot = Image.open(home / "shot.png").convert("RGB")
        ink = shot.convert("L").point(lambda v: 255 if v < 250 else 0).getbbox()
        shot = shot.crop((0, 0, shot.width, ink[3] + 12 * SCALE))
        out = ROOT / "docs" / "example.png"
        shot.quantize(64, dither=Image.Dither.NONE).save(out, optimize=True)
    print(f"{out.relative_to(ROOT)}: {shot.width} x {shot.height}, {out.stat().st_size // 1000} kB")


if __name__ == "__main__":
    main()
