"""What is particular to Windows: names of files, patterns, devices, files that others hold, the console and its shells.

Run it on Windows, as a user without rights of an administrator: python -X utf8 tools/windows_test.py
"""

import base64
import ctypes
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import cli_test
from cli_test import check, document, text_page
from processes import BIN, kernel32, measured, processes, second_process

ONE = document([text_page(b"the text of one page")])
CLEAN = {k: v for k, v in os.environ.items() if not k.startswith("PDFBLOOD_")}


def call(args: list[str], cwd: pathlib.Path, seconds: float = 30, **more) -> tuple[int, str, str]:
    p = subprocess.run([BIN, *args], capture_output=True, timeout=seconds, cwd=cwd, env=CLEAN, **more)
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def long(path: pathlib.Path) -> str:
    """A path as Python has to say it when it is longer than 260 characters."""
    return "\\\\?\\" + str(path)


def spellings(home: pathlib.Path) -> None:
    """Every way to say where a file is gives the same text, and the name comes back as it was given."""
    folder = home / "two words" / "\u00e9t\u00e9 \u6f22\u5b57 \U0001f4c4"
    folder.mkdir(parents=True)
    file = folder / "a file.pdf"
    file.write_bytes(ONE)
    whole = str(file)
    ways = [whole, whole.replace("\\", "/"), long(file), "\\\\.\\" + whole, whole[2:], ".\\a file.pdf", "a file.pdf", "..\\" + folder.name + "\\a file.pdf", "./a file.pdf", whole[:2] + "a file.pdf", "A FILE.PDF",
            whole[0].lower() + whole[1:]]
    for way in ways:
        code, out, err = call(["text", "--jsonl", way], folder)
        check(f"path {way!r}", code == 0 and [(r["file"], r["result"]) for r in map(json.loads, out.splitlines())] == [(way, "the text of one page")] and err == "", (code, out, err))
    share = f"\\\\localhost\\{whole[0]}$" + whole[2:]
    if os.path.exists(share):
        check("a share", call(["text", share], home)[:2] == (0, "the text of one page\n"), call(["text", share], home))
    else:
        print("NOT TRIED: a path on a share, which this user may not open")
    code, out, _ = call(["text", "--jsonl", "--recursive", str(home / "two words")], home)
    check("names in folders", [json.loads(line)["file"] for line in out.splitlines()] == [whole], out)
    code, out, _ = call(["text", "--jsonl", "--recursive", str(home / "two words").replace("\\", "/")], home)
    check("names keep the sign that was given", [json.loads(line)["file"] for line in out.splitlines()] == [whole.replace("\\", "/")], out)
    for way, why in (("nowhere.pdf", 'no such file "nowhere.pdf" in this folder'), ("x\\nowhere.pdf", 'no such file "x\\nowhere.pdf"'), ("Q:\\nowhere.pdf", 'no such file "Q:\\nowhere.pdf"')):
        check(f"not there {way}", call(["text", way], home) == (3, "", f"pdfblood: error[io_error]: {why}\n"), call(["text", way], home))


def depths(home: pathlib.Path) -> None:
    """Paths longer than 260 characters, from the root of the disk, from here and found in folders."""
    top = home / "deep"
    folder = top
    while len(str(folder)) < 700:
        folder = folder / ("d" * 60)
    os.makedirs(long(folder))
    pathlib.Path(long(folder / "a.pdf")).write_bytes(ONE)
    inner = str((folder / "a.pdf").relative_to(home))
    for way in (str(folder / "a.pdf"), inner, ".\\" + inner, "deep\\..\\" + inner, inner.replace("\\", "/"), long(folder / "a.pdf")):
        check(f"long path {way[:20]}", call(["text", way], home) == (0, "the text of one page\n", ""), call(["text", way], home))
    for way in (str(top), "deep", ".\\deep"):
        code, out, err = call(["text", "--jsonl", "--recursive", way], home)
        check(f"long paths in {way[:20]}", code == 0 and len(out.splitlines()) == 1 and json.loads(out)["file"].endswith("d\\a.pdf"), (code, out, err))
    code, out, _ = call(["text", "deep" + "\\*" * (inner.count("\\") - 1) + "\\*.pdf"], home)
    check("long paths by a pattern", (code, out) == (0, "the text of one page\n"), (code, out))
    # one that is short itself, in a folder that is not
    near = home / "n"
    while len(str(near)) < 200:
        near = near / ("n" * 20)
    os.makedirs(near)
    leaf = "m" * 80 + ".pdf"
    pathlib.Path(long(near / leaf)).write_bytes(ONE)
    check("short name in a long folder", call(["text", leaf], near) == (0, "the text of one page\n", ""), call(["text", leaf], near))


def patterns(home: pathlib.Path) -> None:
    """`cmd` and PowerShell leave patterns to the program."""
    folder = home / "patterns"
    for name in ("b.pdf", "A.PDF", "\u00c9t\u00e9.pdf", "c.pdfx", "notes.txt", "sub1/x.pdf", "sub2/x.pdf", "sub2/y.pdf", "[1].pdf", "in/ab1.pdf", "in/s/-", "in/s/x.pdf"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(ONE)

    def names(*args: str) -> list[str]:
        return [json.loads(line)["file"] for line in call(["text", "--jsonl", *args], folder)[1].splitlines()]

    for args, wanted in ((["*.pdf"], ["A.PDF", "[1].pdf", "b.pdf", "\u00c9t\u00e9.pdf"]), (["?.pdf"], ["A.PDF", "b.pdf"]), (["\u00e9*"], ["\u00c9t\u00e9.pdf"]), ([".\\*.pdfx"], [".\\c.pdfx"]), (["sub*\\x.pdf"], ["sub1\\x.pdf", "sub2\\x.pdf"]),
                         (["*/*.pdf"], ["in/ab1.pdf", "sub1/x.pdf", "sub2/x.pdf", "sub2/y.pdf"]), (["sub2\\*", "b.pdf"], ["sub2\\x.pdf", "sub2\\y.pdf", "b.pdf"]), (["sub?"], ["sub1\\x.pdf", "sub2\\x.pdf", "sub2\\y.pdf"]), (["[1].pdf"], ["[1].pdf"]),
                         ([long(folder) + "\\b*"], [long(folder) + "\\b.pdf"]), (["in\\ab?.pdf"], ["in\\ab1.pdf"]), (["in\\?\\x.pdf"], ["in\\s\\x.pdf"]), (["su?2\\x.pdf"], ["sub2\\x.pdf"])):
        check(f"pattern {args}", names(*args) == wanted, names(*args))
    # `?` as the third character, and a file whose name would mean standard input
    check("third character", call(["text", "ab?.pdf"], folder / "in")[:2] == (0, "the text of one page\n"), call(["text", "ab?.pdf"], folder / "in"))
    code, out, _ = call(["text", "--jsonl", "*"], folder / "in" / "s", 10)
    check("a file named -", code == 0 and [json.loads(line)["file"] for line in out.splitlines()] == [".\\-", "x.pdf"], (code, out))
    # one name is as good as that name itself: nothing says which file it is
    check("one name", call(["text", "b*"], folder) == (0, "the text of one page\n", ""), call(["text", "b*"], folder))
    check("no name", call(["text", "z*.pdf"], folder) == (3, "", 'pdfblood: error[io_error]: no file has a name like "z*.pdf"\n'), call(["text", "z*.pdf"], folder))
    check("read one name", call(["read", "b*"], folder)[0] == 0, call(["read", "b*"], folder))
    code, out, err = call(["read", "*.pdf"], folder)
    check("read several names", (code, out) == (2, "") and "takes one file" in err and 'next: pdfblood inspect "*.pdf"' in err, (code, out, err))


def devices(home: pathlib.Path) -> None:
    """The names that Windows keeps for devices do not make the program wait."""
    for name in ("CON", "con", "NUL", "nul.pdf", "AUX", "PRN", "COM1", "LPT1", "CONIN$", "\\\\.\\NUL", str(home / "CON"), str(home / "con.pdf")):
        r, w = os.pipe()
        try:
            code, out, err = call(["text", name], home, 10, stdin=r)
        finally:
            os.close(r)
            os.close(w)
        check(f"device {name}", code == 3 and out == "" and "error[io_error]" in err, (code, out, err))


def held(home: pathlib.Path) -> None:
    """Files that other programs have open."""
    file = home / "held.pdf"
    file.write_bytes(ONE)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    for share, wanted in ((0, 3), (1, 0), (7, 0)):
        handle = kernel32.CreateFileW(str(file), ctypes.c_uint32(0xC0000000), share, None, 3, 0, None)
        code, out, err = call(["text", "held.pdf"], home)
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        check(f"open elsewhere, shared {share}", code == wanted and ("another program keeps it open" in err) == (wanted == 3), (code, out, err))
    # while it is read, others may do what they like with it
    big = home / "big.pdf"
    big.write_bytes(document([text_page(b"line")] * 20_000))
    p = subprocess.Popen([BIN, "text", str(big)], stdout=subprocess.PIPE, env=CLEAN)
    p.stdout.read(10)
    big.rename(home / "moved.pdf")
    p.stdout.read()
    check("renamed while it is read", p.wait(30) == 0, p.returncode)


def streams(home: pathlib.Path) -> None:
    """Nothing is added to what goes in and out, and nobody is left waiting."""
    file = home / "two pages.pdf"
    # a control-Z ends a text file for some programs
    file.write_bytes(document([text_page(b"one"), text_page(b"two")]) + b"\r\n%\x1a\r\n")
    for command in (["text"], ["words", "--jsonl"], ["markdown"], ["read"], ["tables", "--csv"], ["inspect"]):
        p = subprocess.run([BIN, *command, str(file)], capture_output=True, env=CLEAN, timeout=30)
        check(f"line ends of {command}", p.returncode == 0 and b"\r" not in p.stdout + p.stderr, p)
        with file.open("rb") as f:
            q = subprocess.run([BIN, *command, "-"], stdin=f, capture_output=True, env=CLEAN, timeout=30)
        check(f"standard input of {command}", q.returncode == 0 and (command[0] != "text" or q.stdout == p.stdout), q)
    check("line ends of errors", b"\r" not in subprocess.run([BIN, "read"], capture_output=True, env=CLEAN).stderr, "stderr")
    check("almost no environment", subprocess.run([BIN, "text", str(file)], capture_output=True, env={}, timeout=30).stdout == b"one\n\x0ctwo\n", "environment")
    # these are words between two processes of ours, and nobody else's
    for words in ([":reader", "4", "8"], [":reader", "0", "0"], [":reader", "99999999999", "x"], [":reader"]):
        code, out, err = call(words, home, 10)
        check(f"not a reader {words}", code == 2 and "error[usage]" in err, (code, out, err))

    slow = home / "slow.pdf"
    slow.write_bytes(document([text_page(b"line")] * 60_000))
    for closed in (False, True):
        p = subprocess.Popen([BIN, "chars", "--jsonl", str(slow)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=CLEAN, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        second = second_process(p.pid, 0.02)
        if closed:
            p.stdout.close()
        else:
            p.send_signal(signal.CTRL_BREAK_EVENT)
        code = p.wait(20)
        check(f"ended by the reader or the keyboard, {closed}", second is not None and code == (0 if closed else 0xC000013A) and p.stderr.read() == b"", code)
        time.sleep(0.2)
        check("and nothing is left", second not in processes(), second)


def apart(home: pathlib.Path) -> None:
    """Started by a program that has no console, as services and editors do: what goes in and out is still theirs."""
    file = home / "apart.pdf"
    file.write_bytes(ONE)
    for flags in (0x8, subprocess.CREATE_NO_WINDOW):
        for args, given in ((["text", "-"], ONE), (["text", str(file)], b""), (["read", str(file)], b""), (["read", "-"], ONE)):
            p = subprocess.run([BIN, *args], input=given, capture_output=True, env=CLEAN, timeout=20, creationflags=flags)
            check(f"without a console {flags} {args[0]} {args[1][-1]}", p.returncode == 0 and b"the text of one page" in p.stdout, p)


def many(home: pathlib.Path) -> None:
    """The list of the files goes from one process to the other whole, also when it is longer than 16 MB."""
    folder = home / "many"
    while len(str(folder)) < 1000:
        folder = folder / ("m" * 200)
    os.makedirs(long(folder))
    count = 9000
    for i in range(count):
        pathlib.Path(long(folder / f"{i:05d}.pdf")).touch()
    code, out, err = call(["info", "--jsonl", "--recursive", str(home / "many")], home, 120)
    lines = out.splitlines()
    check("a long list", code == 4 and len(lines) == count and json.loads(lines[-1])["file"].endswith(f"{count - 1:05d}.pdf") and "internal_error" not in out + err, (code, len(lines), err[:300]))


def memory(home: pathlib.Path) -> None:
    """The ceiling holds, counted by the system and with all that belongs to the program."""
    import zlib
    crowd = cli_test.stream(zlib.compress(b"BT /F1 2 Tf " + b"".join(b"1 0 0 1 %d %d Tm (%d) Tj " % (i * 7 % 200, i * 13 % 199, i % 97) for i in range(1_500_000)) + b"ET"), b"/Filter /FlateDecode ")
    file = home / "heavy.pdf"
    file.write_bytes(document([text_page(b"before"), crowd]))
    for most in (64, 128):
        with (home / "err").open("wb") as err:
            code, _, _, peak = measured([BIN, "text", "--max-memory", f"{most}M", str(file)], 60, subprocess.DEVNULL, err, CLEAN)
        said = (home / "err").read_text()
        print(f"--max-memory {most}M: {peak // 1024} MB at most")
        # the watch looks once in a tick of the system's clock, 16 ms; what is written in that time comes on top
        check(f"ceiling of {most} MB", code == 6 and f"more than {most} MB" in said and peak < (most + 64) * 1024, (code, peak, said))


NAMES = ["plain.pdf", "two words.pdf", "it's.pdf", "''.pdf", "'; mkdir PWNED; '.pdf", "$(mkdir PWNED).pdf", "`whoami`.pdf", "$HOME.pdf", "$env!USERNAME.pdf", "%USERNAME%.pdf", "%.pdf", "a;whoami;.pdf", "a&whoami&.pdf",
         "a&&mkdir PWNED&.pdf", "^&mkdir PWNED.pdf", "(mkdir PWNED).pdf", "@(mkdir PWNED).pdf", "@a.pdf", "a,b.pdf", "#.pdf", "~.pdf", "!!.pdf", "!PATH!.pdf", "-dash.pdf", "--help", "{mkdir PWNED}.pdf", "[a].pdf", "a=b.pdf", "caf\u00e9.pdf", "\u6f22\u5b57.pdf",
         "\u201c; mkdir PWNED; \u201d.pdf", "\u201e; mkdir PWNED.pdf", "\u2018; mkdir PWNED; \u2019.pdf", "\u200b.pdf", "a\u00a0b.pdf", "1.pdf", "+.pdf"]


def shells(home: pathlib.Path) -> None:
    """The commands that are offered work as they are in cmd, PowerShell and the bash of Git, and do nothing else."""
    programs = home / "bin"
    programs.mkdir()
    shutil.copy(BIN, programs / "pdfblood.exe")
    bash = pathlib.Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "Git" / "bin" / "bash.exe"
    # cmd reads the line as it stands, so it must not be quoted once more
    ways = {"cmd": lambda c: f'cmd.exe /d /s /c "{c}"', "powershell": lambda c: ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(c.encode("utf-16-le")).decode()]}
    if bash.exists():
        ways["bash"] = lambda c: [str(bash), "-c", c]
    else:
        print("NOT TRIED: the bash of Git, which is not here")
    environment = CLEAN | {"PATH": f"{programs};{os.environ['PATH']}"}
    pages = document([text_page(b"page %d of a file" % i + b" filler" * 30) for i in range(40)])
    ran, none = 0, []
    for name in NAMES:
        work = home / "work"
        work.mkdir()
        (work / name).write_bytes(pages)
        arg = ".\\" + name if name.startswith("-") else name
        code, out, err = call(["read", arg, "--max-bytes", "2000"], work)
        commands = re.findall("^<!-- next: (pdfblood read .*) -->$", out, re.M)
        code, _, err = call(["read", arg, "--pages", "99"], work)
        commands += re.findall("^next: (pdfblood read .*)$", err, re.M)
        (work / name).write_bytes(b"no PDF " * 20)
        tries = re.findall("^try: (dir .*)$", call(["read", arg], work)[2], re.M)
        (work / name).write_bytes(pages)
        risky = set(name) & set('"$%!`\u201c\u201d\u201e\u200b')
        check(f"a command, or none, for {name!r}", (len(commands) == 0 and not tries) if risky else (len(commands) >= 2 and len(tries) == 1), (commands, tries, out[-300:], err))
        if risky:
            none.append(name)
            check(f"and why {name!r}", "characters that are not safe" in out, out[-300:])
        for command in commands + tries:
            for shell, line in ways.items():
                p = subprocess.run(line(command), cwd=work, env=environment, capture_output=True, timeout=60)
                ran += 1
                check(f"{shell} runs {command!r}", p.returncode == 0 and (b"<!-- page " in p.stdout if command.startswith("pdfblood") else len(p.stdout) > 5), p)
                check(f"{shell} does nothing else with {command!r}", os.listdir(work) == [name], os.listdir(work))
        shutil.rmtree(work)
    # the folder of a file at the root of a disk is that root
    _, _, err = call(["read", f"{str(home)[:2]}\\nowhere.pdf"], home)
    command = re.findall("^try: (dir .*)$", err, re.M)[0]
    for shell, line in ways.items():
        p = subprocess.run(line(command), cwd=home, env=environment, capture_output=True, timeout=60)
        check(f"{shell} shows the root of the disk", p.returncode == 0 and b"Windows" in p.stdout, (command, p))
    # bash takes a word that starts with a slash for a path of its own
    (home / "find.pdf").write_bytes(document([text_page(b"a /slash and value here" + b" filler" * 40) for _ in range(60)]))
    for words, given in (("/slash", 0), ("value here", 1)):
        out = call(["read", "find.pdf", f"--find={words}", "--max-bytes", "2000"], home)[1]
        offered = [c for c in re.findall("^<!-- next: (.*) -->$", out, re.M) if "--find" in c]
        check(f"command to go on with {words!r}", len(offered) == given, (offered, out[-400:]))
        for command in offered:
            for shell, line in ways.items():
                p = subprocess.run(line(command), cwd=home, env=environment, capture_output=True, timeout=60)
                check(f"{shell} goes on with {words!r}", p.returncode == 0 and b"lines with matches" in p.stdout, p)
    check("no single quotes", "'" not in call(["read", "find.pdf"], home)[1] + call(["read"], home)[2], call(["read", "find.pdf"], home)[1][-500:])
    print(f"{ran} commands run in {', '.join(ways)}; no command for {len(none)} of {len(NAMES)} names")


def main() -> None:
    home = pathlib.Path(tempfile.mkdtemp(prefix="pdfblood-windows-")).resolve()
    parts = {"spellings": spellings, "depths": depths, "patterns": patterns, "devices": devices, "held": held, "streams": streams, "apart": apart, "many": many, "memory": memory, "shells": shells}
    try:
        for name in sys.argv[1:] or parts:
            began = time.time()
            parts[name](home)
            print(f"{name}: {cli_test.passed} passed so far, {time.time() - began:.1f} s", flush=True)
    finally:
        shutil.rmtree(long(home), ignore_errors=True)


if __name__ == "__main__":
    main()
