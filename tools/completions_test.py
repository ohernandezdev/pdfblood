"""The scripts of `pdfblood completions` against the help and the parser of the program, and in real shells.

  completions_test.py                        needs nothing but the program
  completions_test.py --shells [SHELL...]    presses Tab in bash 5 and 3.2, zsh, fish and PowerShell, each in a container of its
                                             own; needs Docker. Names: bash bash3 zsh fish powershell

The program is ./pdfblood, or what PDFBLOOD_BIN names.
"""

import concurrent.futures
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
BIN = str(pathlib.Path(os.environ.get("PDFBLOOD_BIN", ROOT / "pdfblood")).resolve())
PDF = str(ROOT / "tests" / "cases" / "A3-invoice.pdf")
SHELLS = ["bash", "zsh", "fish", "powershell"]
READING = ["read", "text", "words", "tables", "chars", "markdown", "links", "inspect", "info", "images", "attachments", "pii"]
# Taken by the parser and without any effect, so not offered.
NO_USE = {("info", "--pages"), ("images", "--jobs"), ("attachments", "--jobs")}
# Named in the general help, for commands that have their own.
ELSEWHERE = {"--stdin-bytes", "--stdin-end", "--licenses", "--version"}

passed = 0


def check(name: str, condition: bool, detail: object = "") -> None:
    global passed
    if not condition:
        sys.exit(f"completions test failed: {name}: {detail!r}")
    passed += 1


def run(*words: str, place: "str | None" = None) -> "subprocess.CompletedProcess[str]":
    """`place`: where it runs, for commands that may write something."""
    return subprocess.run([BIN, *words], capture_output=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, cwd=place)


def script(shell: str) -> str:
    made = run("completions", shell)
    check(f"the script for {shell}", made.returncode == 0 and made.stderr == "" and "@" not in re.sub(r'"[$({]?@|\$@|\$\{COMP_WORDS\[@\]|@\(|\w@|@page', "", made.stdout), made.stderr)
    return made.stdout


def offered(text: str) -> "dict[str, set[str]]":
    """The options of each command in the script for bash; those of the program itself under an empty name."""
    rows = re.findall(r"^            ('')?([a-z-]*)\) .*options='(.*)' ;;$", text, flags=re.M)
    return {name: set(options.split()) for _, name, options in rows}


def values(text: str) -> "dict[tuple[str, str], list[str]]":
    """The closed lists of values in the script for bash."""
    found = {}
    for whose, words in re.findall(r"^        ('.*)\) words='(.*?)'.* ;;$", text, flags=re.M):
        for one in re.findall(r"'(.*?)'", whose):
            command, option = one.split(" ")
            found[command, option] = words.split()
    return found


def named(text: str) -> "set[str]":
    return set(re.findall(r"(?<![\w-])--[a-z][a-z-]*[a-z]", text))


def against_the_program() -> "tuple[dict[str, set[str]], dict[tuple[str, str], list[str]]]":
    texts = {shell: script(shell) for shell in SHELLS}
    options, closed = offered(texts["bash"]), values(texts["bash"])
    general = run("--help").stdout
    check("no mark is printed", "{" not in general, general)

    # the commands: every one that the general help names
    listed = [m[1] for m in re.finditer(r"^  ([a-z][a-z-]*)  ", general.split("\n    FILE is")[0].split("\nFILE is")[0], flags=re.M)]
    check("commands", set(listed) | {"completions", ""} == set(options) and len(listed) > 15, (listed, sorted(options)))
    check("--help names no option that no command has", named(general) <= set().union(*options.values()), named(general) - set().union(*options.values()))

    # a command with a help of its own: what that names, and nothing else
    every = sorted(set().union(*options.values()) - {"--help"} - ELSEWHERE)
    for command in options:
        if command and command not in READING:
            text = run(command, "--help").stdout
            check(f"no mark in the help of {command}", "{" not in text, text)
            have = options[command] - {"-o", "--help"}
            # `--sure LEVEL as for pii`: also what a sentence names, but not what the usage of another command says
            check(f"{command}: help and script", named(text) - {"--help"} == have, (sorted(named(text)), sorted(have)))

    # every command with every option: what the parser takes is offered, and what it refuses is not
    refused = re.compile(r"unknown option|(is|are) (not )?for |takes only|takes no |has no |prints Markdown|takes one file at a time|pages takes --keep")
    samples = {"--set": ["x_tolerance=1", "snap_tolerance=1", "A=B"], "--pages": ["1"], "--crop": ["0,0,99,99"], "--max-memory": ["512M"], "--max-bytes": ["1000"], "--min-size": ["1"], "--jobs": ["1"]}
    with tempfile.TemporaryDirectory() as place:

        def taken(command: str, option: str) -> bool:
            words = closed.get((command, option)) or next((w for (_, o), w in closed.items() if o == option), None)
            tries = [[option, v] for v in samples.get(option, words[:1] if words else ["1"])] + [[option]]
            before = ["-o", str(pathlib.Path(place, command)), "--force"] if command in ("images", "attachments") and option not in ("-o", "--output") else []
            answers = [run(command, PDF, *before, *words, place=place) for words in tries]
            return any(a.returncode != 2 or not refused.search(a.stderr) and "needs a value" not in a.stderr for a in answers)

        pairs = [(command, option) for command in options if command not in ("", "completions") for option in every]
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            for (command, option), takes in zip(pairs, pool.map(lambda pair: taken(*pair), pairs)):
                wanted = takes and (command, option) not in NO_USE
                check(f"{command} {option}: the parser {'takes' if takes else 'refuses'} it", wanted == (option in options[command]), sorted(options[command]))

        # every value that is offered is taken, and another is not
        for (command, option), words in closed.items():
            # any other word is a mark too
            for word in words if option == "--mark" else [*words, "no-such-word"]:
                more = ["-o", str(pathlib.Path(place, "out.pdf")), "--force"] if command not in READING else []
                if command == "redact":
                    more += ["--area", "1:0,0,9,9"]
                # it speaks of the file that was attached before it
                before = ["--attach", PDF] if option == "--attach-relation" else []
                answer = run(command, PDF, *before, option, word, *more, place=place)
                wrong = answer.returncode == 2 and re.search(rf"{option}( takes|: unknown| does not know)", answer.stderr) is not None
                # `explicit` needs settings too, and says so
                check(f"{command} {option} {word}", wrong == (word == "no-such-word"), answer.stderr)

    # the other scripts have the same in their own words
    for command, names in options.items():
        for name in names:
            zsh = texts["zsh"].split("    _arguments -C")[1]
            part = zsh.split("case $state")[0] if not command else zsh.split(f"                {command}) _arguments")[1].split(" ;;")[0]
            check(f"zsh: {command} {name}", re.search(rf"'\*{name}[=\[:']", part) is not None, part)
            flag = f"-l {name[2:]}" if name.startswith("--") else f"-s {name[1:]}"
            on = [line for line in texts["fish"].splitlines() if re.search(rf" {flag}( |$)", line) and (command or '""') in line.split("__pdfblood_on ")[1].split("'")[0].split()]
            check(f"fish: {command} {name}", len(on) == 1, on)
            row = next(line for line in texts["powershell"].splitlines() if line.startswith(f"            '{command}' {{"))
            check(f"PowerShell: {command} {name}", f"'{name}|" in row.split("$options = ")[1], row)

    for words in ([], ["tcsh"], ["bash", "zsh"]):
        answer = run("completions", *words)
        check(f"completions {words}", answer.returncode == 2 and answer.stdout == "" and "error[usage]" in answer.stderr, answer.stderr)
    return options, closed


# ---- Real shells ----

ALL_FILES = ["a.pdf", "B C.PDF", "notes.txt", "page.html", "data.json", "font.ttf", "folder/"]
PDFS = ["a.pdf", "B C.PDF", "folder/"]


def cases(options: "dict[str, set[str]]", closed: "dict[tuple[str, str], list[str]]") -> "list[tuple[list[str], list[str]]]":
    """The words of a command line, the last one unfinished, and what Tab offers for it."""
    out = [([*command.split(), "-"], sorted(names)) for command, names in options.items()]
    out += [([command, option, ""], words) for (command, option), words in closed.items()]
    commands = sorted(set(options) - {""})
    return out + [
        ([""], commands),
        (["ta"], ["tables"]),
        (["--stdin-bytes", "5", "ta"], ["tables"]),
        (["completions", ""], ["bash", "zsh", "fish", "powershell"]),
        (["read", ""], PDFS),
        (["read", "a"], ["a.pdf"]),
        (["read", "folder/"], ["folder/inner.pdf"]),
        (["read", "--", ""], PDFS),
        (["merge", "a.pdf", "--pages", "1", "a"], ["a.pdf"]),
        (["from-html", ""], ["page.html", "folder/"]),
        (["form", "a.pdf", "--fill", ""], ["data.json", "folder/"]),
        (["form", "a.pdf", "--font", ""], ["font.ttf", "folder/"]),
        (["split", "a.pdf", "-o", ""], ["folder/"]),
        (["rotate", "a.pdf", "-o", ""], PDFS),
        (["encrypt", "--password-file", ""], ALL_FILES),
        (["encrypt", "--password-file", "n"], ["notes.txt"]),
        (["read", "a.pdf", "--links", "w"], ["web"]),
        (["read", "a.pdf", "--links=w"], ["web"]),
        (["rotate", "a.pdf", "--output=fo"], ["folder/"]),
        (["encrypt", "a.pdf", "--allow", "print,co"], ["print,copy"]),
    ]


def line_of(words: "list[str]") -> str:
    return " ".join(["pdfblood", *words])


# bash gives a function the words as it splits them, at `=` too
BASH = r"""
source /test/bash
cd /test/files
press() {
    local part
    COMP_WORDS=("$@") COMP_CWORD=$(($# - 1))
    _pdfblood
    echo "== $number"; number=$((number + 1))
    for part in "${COMPREPLY[@]}"; do if [ -d "$part" ]; then echo "$part/"; else echo "$part"; fi; done
}
number=0
"""

# what the completions add is written down on its way to the editor of zsh
ZSH = r"""
zmodload zsh/zpty
cd /test/files
cat > /tmp/zshrc <<'END'
PS1= PROMPT_EOL_MARK=
fpath=(/test/functions $fpath)
autoload -Uz compinit && compinit -u -d /tmp/zcompdump
zstyle ':completion:*' completer _complete
compadd() {
    local -a found shown
    zparseopts -E -a shown O: A: D:
    if (( $#shown )); then builtin compadd "$@"; return; fi
    builtin compadd -A found "$@"
    local before=
    zparseopts -E p:=shown W:=shown
    # the folder of a file stands apart
    (( ${shown[(I)-p]} )) && before=${shown[${shown[(I)-p]}+1]}
    local one
    for one in $found; do [[ -d $before$one ]] && one+=/; print -r -- "$IPREFIX$before$one" >> /tmp/found; done
    builtin compadd "$@"
}
show() { : > /tmp/found; zle list-choices; print -r -- done > /tmp/done; BUFFER=; }
zle -N show
bindkey '^X' show
print ready > /tmp/done
END
mkdir -p /tmp/home; mv /tmp/zshrc /tmp/home/.zshrc
rm -f /tmp/done
zpty shell "ZDOTDIR=/tmp/home TERM=dumb zsh -i"
wait_for() { local i; for i in {1..500}; do zpty -r -t shell line; [[ -s /tmp/done ]] && return; sleep 0.02; done; print "zsh does not answer"; exit 1; }
wait_for
number=0
press() {
    rm -f /tmp/done
    zpty -w -n shell "$1"$'\C-x'
    wait_for
    print "== $((number++))"
    cat /tmp/found
}
"""

FISH = r"""
source /test/fish
cd /test/files
"""

POWERSHELL = r"""
. /test/powershell.ps1
Set-Location /test/files
$number = 0
function press($line) {
    "== $number"; $script:number++
    $found = TabExpansion2 -inputScript $line -cursorColumn $line.Length
    # it may take the place of a part of the word only
    $from = $line.LastIndexOf(' ') + 1
    $found.CompletionMatches | ForEach-Object {
        $line.Substring($from, [Math]::Max(0, $found.ReplacementIndex - $from)) + $_.CompletionText + $(if ($_.ResultType -eq 'ProviderContainer') { '/' })
    }
}
"""


def in_shell(shell: str, wanted: "list[tuple[list[str], list[str]]]") -> str:
    """Runs all cases in one container; how many held."""
    kind = {"bash3": "bash"}.get(shell, shell)
    with tempfile.TemporaryDirectory(prefix="pdfblood-completions.") as name:
        place = pathlib.Path(name)
        (place / "files" / "folder").mkdir(parents=True)
        for file in ALL_FILES[:-1]:
            (place / "files" / file).write_text("")
        (place / "files" / "folder" / "inner.pdf").write_text("")
        (place / "functions").mkdir()
        text = run("completions", kind).stdout
        (place / ("powershell.ps1" if kind == "powershell" else kind)).write_text(text)
        (place / "functions" / "_pdfblood").write_text(text)
        test, start = "", ""
        lines = [line_of(words) for words, _ in wanted]
        if kind == "bash":
            test = BASH + "".join("press pdfblood " + " ".join(shlex.quote(part) for w in words for part in (re.split("(=)", w) if w.startswith("--") else [w])) + "\n" for words, _ in wanted)
            image, start = {"bash": "bash:5.3", "bash3": "bash:3.2"}[shell], "bash /test/run"
        elif kind == "zsh":
            test = ZSH + "".join(f"press {shlex.quote(line)}\n" for line in lines)
            image, start = "alpine:3", "apk add -q --no-cache zsh && zsh -f /test/run"
        elif kind == "fish":
            test = FISH + "".join(f"echo '== {n}'\ncomplete -C {shlex.quote(line)}\n" for n, line in enumerate(lines))
            image, start = "alpine:3", "apk add -q --no-cache fish && fish --no-config /test/run"
        else:
            test = POWERSHELL + "".join("press '" + line.replace("'", "''") + "'\n" for line in lines)
            image, start = "mcr.microsoft.com/powershell:latest", "pwsh -NoProfile -File /test/run.ps1"
        (place / ("run.ps1" if kind == "powershell" else "run")).write_text(test)
        subprocess.run(["chmod", "-R", "a+rX", name], check=True)
        ran = subprocess.run(["docker", "run", "--rm", "--memory", "1g", "-v", f"{name}:/test:ro", image, "sh", "-c", start], capture_output=True, encoding="utf-8", timeout=300)
    if ran.returncode or ran.stderr.strip():
        return f"{shell}: exit status {ran.returncode}: {ran.stderr[-2000:]}{ran.stdout[-300:]}"
    answers = re.split(r"^== \d+\n", ran.stdout, flags=re.M)[1:]
    if len(answers) != len(wanted):
        return f"{shell}: {len(answers)} answers for {len(wanted)} lines"
    wrong = []
    for (words, expected), answer in zip(wanted, answers):
        got = {one.split("\t")[0].strip().replace("\\ ", " ") for one in answer.splitlines()}
        # the whole word or what follows `=`, with or without quotes, `./` and `=` for a value
        begin = words[-1].split("=")[0] + "=" if words[-1].startswith("--") and "=" in words[-1] else ""
        got = {re.sub(r"^(\./|\.\\)", "", re.sub(r"^'(.*)'(/?)$", r"\1\2", one.removeprefix(begin))) for one in got if one}
        got = {one.removesuffix("=") for one in got}
        if got != set(expected):
            wrong.append(f"  {line_of(words)!r}: missing {sorted(set(expected) - got)}, not expected {sorted(got - set(expected))}")
    return f"{shell}: " + ("\n".join([f"{len(wrong)} of {len(wanted)} are wrong", *wrong]) if wrong else f"ok, {len(wanted)} lines")


if __name__ == "__main__":
    table = against_the_program()
    print(f"completions: {passed} checks passed")
    if "--shells" in sys.argv[1:]:
        shells = sys.argv[sys.argv.index("--shells") + 1 :] or ["bash", "bash3", "zsh", "fish", "powershell"]
        with concurrent.futures.ThreadPoolExecutor(len(shells)) as pool:
            answers = list(pool.map(lambda shell: in_shell(shell, cases(*table)), shells))
        print("\n".join(answers))
        sys.exit(any(": ok, " not in answer for answer in answers))
