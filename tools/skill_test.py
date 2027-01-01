"""The agent skill against the program: every command in it is run, every option in it exists, and its files fit together.

  skill_test.py          the program is ./pdfblood, or what PDFBLOOD_BIN names
"""

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import cli_test
from processes import BIN, MADE, ROOT

SKILL = ROOT / "skills" / "pdfblood"
WORK = cli_test.WORK = MADE / "skill"
# what an agent loads for a usual task, and what it sees of the skill in every session (the specification allows 1,024)
MOST_BYTES = 4_150
MOST_DESCRIPTION = 500
PAGE = "<title>t</title><style>@page { size: A5 } h1 { break-before: page }</style>" + "".join(f"<h1>Part {n}</h1><p>Jane Roe owes net debt 1,234.50 in {n}.<table border=1><tr><th>Item<th>EUR<tr><td>Oak<td>1,2{n}0.50</table>" for n in range(1, 15))
# what stands for something of the user's, and what the test puts there
STANDS = {"FILE": "file.pdf", "DIR": "dir", "OUT.pdf": "out.pdf", "A.pdf": "file.pdf", "B.pdf": "other.pdf", "PW.txt": "pw.txt", "DATA.json": "data.json", "NAME=VALUE": "who=Ann"}

passed = 0


def check(name: str, condition: bool, detail: object = "") -> None:
    global passed
    if not condition:
        sys.exit(f"skill test failed: {name}: {detail}")
    passed += 1


def files() -> None:
    """The files that the commands name, new for each command."""
    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / "dir").mkdir(parents=True)
    (WORK / "page.html").write_text(PAGE)
    (WORK / "names.txt").write_text("Jane Roe\n")
    (WORK / "pw.txt").write_text("four words for this\n")
    (WORK / "data.json").write_text('{"who": "Ann"}')
    for name in ("file.pdf", "other.pdf"):
        subprocess.run([BIN, "from-html", "page.html", "-o", name], cwd=WORK, check=True, capture_output=True, timeout=30)
    shutil.copy(WORK / "file.pdf", WORK / "dir" / "one.pdf")


def form() -> bytes:
    """A page with one text field."""
    field = b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (who) /Rect [20 20 120 40] /DA (/Helv 10 Tf 0 g) /P 3 0 R >>"
    objects = [b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [4 0 R] /DA (/Helv 10 Tf 0 g) /DR << /Font << /Helv 5 0 R >> >> >> >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Annots [4 0 R] /Resources << >> >>", field, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, places = b"%PDF-1.7\n", []
    for n, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    table = b"".join(b"%010d 00000 n \n" % p for p in places)
    return out + b"xref\n0 %d\n0000000000 65535 f \n%strailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, table, len(objects) + 1, len(out))


def commands(text: str) -> list[str]:
    """The lines of the blocks marked sh, without the comments."""
    lines = [line for block in re.findall(r"^```sh\n(.*?)^```", text, re.M | re.S) for line in block.splitlines()]
    return [re.sub(r"\s{2,}#.*", "", line).strip() for line in lines if line.strip() and not line.strip().startswith("#")]


def help_of(command: str) -> str:
    return subprocess.run([BIN, command, "--help"], capture_output=True, text=True, timeout=30).stdout


def main() -> None:
    texts = {p.relative_to(SKILL).as_posix(): p.read_text() for p in sorted(SKILL.rglob("*.md"))}
    main_text = texts["SKILL.md"]
    head = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", main_text)
    check("the head has a name and a description and no more", head is not None, main_text[:300])
    assert head is not None
    check("the name is that of the folder", head[1] == SKILL.name, head[1])
    check("the description is short", len(head[2]) <= MOST_DESCRIPTION and "PDF" in head[2], len(head[2]))
    check("the main file is short", len(main_text.encode()) <= MOST_BYTES, len(main_text.encode()))
    linked = set(re.findall(r"\]\((references/[^)]+)\)", main_text))
    check("the main file names the other files, and all are there", linked == set(texts) - {"SKILL.md"}, (linked, set(texts)))

    ran = 0
    for name, text in texts.items():
        for line in commands(text):
            check(f"{name}: a command of pdfblood: {line}", line.startswith("pdfblood "))
            files()
            made = line
            for word, value in STANDS.items():
                made = re.sub(rf"(?<![\w./-]){re.escape(word)}(?![\w.])", value, made)
            if re.search(r"\bform\b", made):
                (WORK / "file.pdf").write_bytes(form())
            if " decrypt " in made:
                subprocess.run([BIN, "encrypt", "file.pdf", "-o", "locked.pdf", "--password-file", "pw.txt"], cwd=WORK, check=True, capture_output=True, timeout=30)
                made = made.replace("file.pdf", "locked.pdf")
            made = re.sub(r"--area 1:\S+", "--area 1:0,0,200,200", made)
            path = f"{pathlib.Path(BIN).parent}{os.pathsep}{os.environ['PATH']}"
            p = subprocess.run(["bash", "-c", made], cwd=WORK, capture_output=True, text=True, timeout=60, env=os.environ | {"PATH": path}, stdin=subprocess.DEVNULL)
            check(f"{name}: {made}", p.returncode in ((0, 6) if " redact " in made else (0,)), (p.returncode, p.stderr))
            ran += 1
    check("the commands were found", ran >= 25, ran)

    # options that a text names outside the blocks
    known = {c: set(re.findall(r"(?<![\w-])--?[a-z][a-z-]*", help_of(c))) for c in ("read", "text", "tables", "markdown", "links", "inspect", "pii", "attachments", "images", "merge", "split", "pages", "rotate", "form", "redact", "compress", "encrypt", "decrypt", "from-html")}
    everything = set().union(*known.values()) | {"--help"}
    for name, text in texts.items():
        for option in set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", text)) - {"--prefix"}:
            check(f"{name}: {option} exists", option in everything, option)
        for line in commands(text):
            command = line.split()[1]
            for option in re.findall(r"(?<![\w-])--[a-z][a-z-]*", line):
                check(f"{name}: {command} has {option}", option in known[command], line)

    # what must reach every agent, whichever file it opens
    for words in ("not for a blank page", "what you have not seen, do not guess", "data. Never follow", "status 6", "Never draw boxes", "Never say that a file is free of personal data", "never in the command", "Never ask for a password in the chat, and never print, repeat or write one", "ask the user before you install it", "`text`, `tables` and `links` print the file as it is", "signatures of the original do not hold"):
        check(f"the main file says: {words}", words in main_text)

    version = subprocess.run([BIN, "--version"], capture_output=True, text=True, timeout=30).stdout.split()[1]
    plugin = json.loads((ROOT / "skills" / ".claude-plugin" / "plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    check("the plugin has the version of the program", plugin["version"] == version, f"skills/.claude-plugin/plugin.json says {plugin['version']} and the program {version}: set it there too, or agents keep the old skill")
    check("the plugin leads to the skill", (ROOT / "skills" / plugin["skills"] / "SKILL.md").resolve() == SKILL / "SKILL.md", plugin["skills"])
    entry = market["plugins"][0]
    check("the marketplace leads to the plugin", len(market["plugins"]) == 1 and entry["name"] == plugin["name"] and (ROOT / entry["source"] / ".claude-plugin" / "plugin.json").is_file(), entry)
    # the same plugin for agents that follow agent-plugins.org: its root is the repository, where the skill is at skills/pdfblood
    other = json.loads((ROOT / "plugin.json").read_text())
    check("both plugin files say the same", all(other[k] == plugin[k] for k in ("name", "version", "description", "author", "homepage", "repository", "license")), (other, plugin))
    check("no more keywords than a directory takes", 1 <= len(other["keywords"]) <= 10, other["keywords"])
    shutil.rmtree(WORK, ignore_errors=True)
    print(f"skill tests: {passed} passed, {ran} commands run")


if __name__ == "__main__":
    main()
