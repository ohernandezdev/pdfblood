"""Runs the examples of README.md and compares what they print with what the README shows.

An example is a ```console block: lines that start with `$ ` are run in a shell, in a directory with the public
files of benchmark/files.txt, and the lines under them are what must come out, messages included, as a terminal shows
them. `[...]` stands for lines left out. A ```python block is run too, and the ```text block after it is what it prints.
Where a command asks for a password, one is typed on a terminal.
An ```html block is the page that the example beside it prints; how many bytes that takes depends on the fonts of the computer.
A ```ts block and what it prints have to stand in docs/node.md as well, whose examples are run by npm/tests/docs.mjs.

  readme_test.py [--binary ./pdfblood]
"""

import argparse
import os
import pathlib
import pty
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILES = ROOT / ".cache" / "benchmark" / "files"


def matches(shown: str, printed: str) -> bool:
    parts = [re.escape(part) for part in re.split(r"^\[\.\.\.\]\n", shown, flags=re.M)]
    return re.fullmatch(r"(?:.*\n)*?".join(parts), printed) is not None


def self_test() -> None:
    assert matches("a\nb\n", "a\nb\n") and not matches("a\n", "a\nb\n") and not matches("a.c\n", "abc\n")
    assert matches("[...]\nb\n[...]\n", "a\nb\nc\nd\n") and not matches("[...]\nb\nd\n[...]\n", "a\nb\nc\nd\n")


def typed(command: str, place: pathlib.Path, environment: dict[str, str]) -> tuple[int, str]:
    """Runs a command on a terminal, types a password each time that it asks for one, and gives its status and what the terminal shows."""
    ours, its = pty.openpty()
    run = subprocess.Popen(command, shell=True, cwd=place, env=environment, stdin=its, stdout=its, stderr=its)
    os.close(its)
    shown, answers = b"", 0
    while True:
        try:
            part = os.read(ours, 4096)
        except OSError:  # Linux says so when the other end is closed, macOS gives nothing
            break
        if not part:
            break
        shown += part
        if len(re.findall(rb"(?:password|again): ", shown)) > answers:
            answers += 1
            os.write(ours, b"correct horse battery staple\r")
    os.close(ours)
    # a line ends without the blank that stands before the answer
    return run.wait(60), re.sub(r": $", ":", shown.decode().replace("\r\n", "\n"), flags=re.M)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=pathlib.Path, default=ROOT / "pdfblood")
    args = parser.parse_args()
    self_test()
    if not FILES.is_dir():
        sys.exit("run python3 benchmark/files.py first")

    text = (ROOT / "README.md").read_text()
    blocks = re.findall(r"^```console\n(.*?)^```$", text, flags=re.S | re.M)
    scripts = re.findall(r"^```python\n(.*?)^```\n\n```text\n(.*?)^```$", text, flags=re.S | re.M)
    assert blocks and scripts and len(scripts) == text.count("```python\n"), "README.md has no examples, or one without its output"
    count, wrong = 0, []
    with tempfile.TemporaryDirectory() as place:
        home = pathlib.Path(place)
        shutil.copytree(FILES, home / "files")
        (home / "bin").mkdir()
        (home / "bin" / "pdfblood").symlink_to(args.binary.resolve())
        environment = {**os.environ, "PATH": f"{home / 'bin'}:{os.environ['PATH']}"}
        environment.pop("PDFBLOOD_COMMAND", None)
        environment |= {"PDFBLOOD_BINARY": str(args.binary.resolve()), "PYTHONPATH": str(ROOT / "python"), "PYTHONDONTWRITEBYTECODE": "1"}

        def check(command: str | list[str], shown: str) -> None:
            nonlocal count
            shell = isinstance(command, str)
            if "password:" in shown:
                status, printed = typed(command, home / "files", environment)
            else:
                run = subprocess.run(command, shell=shell, cwd=home / "files", env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
                status, printed = run.returncode, run.stdout.decode()
            count += 1
            if shell and " from-html " in command:
                shown, printed = (re.sub(r"\d+ bytes", "N bytes", one) for one in (shown, printed))
            if status != 0 or not matches(shown, printed):
                wrong.append(f"$ {command if shell else command[-1]}\nstatus {status}, prints:\n{printed[:2000]}")

        # the first page belongs to the first command that makes a PDF, and so on
        pages = re.findall(r"^```html\n(.*?)^```$", text, flags=re.S | re.M)
        names = re.findall(r"^\$ pdfblood from-html (\S+)", text, flags=re.M)
        assert len(pages) == len(names), "a page that no example prints, or a command without its page"
        for page, name in zip(pages, names):
            (home / "files" / name).write_text(page)
        node = (ROOT / "docs" / "node.md").read_text()
        for example in re.findall(r"^```ts\n.*?^```\n\n```text\n.*?^```$", text, flags=re.S | re.M):
            if example not in node:
                wrong.append(f"docs/node.md does not have this example:\n{example}")
        for block in blocks:
            for command, shown in re.findall(r"^\$ (.*)\n((?:(?!\$ ).*\n)*)", block, flags=re.M):
                check(command, shown)
        for script, shown in scripts:
            check([sys.executable, "-c", script], shown)
    if wrong:
        sys.exit("README.md shows something else than the program prints:\n" + "\n".join(wrong))
    print(f"README: {count} examples print what it shows")


if __name__ == "__main__":
    main()
