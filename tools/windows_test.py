"""What is particular to Windows: names of files, patterns, devices, files that others hold, the console and its shells.

Run it on Windows, as a user without rights of an administrator: python -X utf8 tools/windows_test.py
"""

import base64
import ctypes
import hashlib
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import cli_test
from cli_test import check, document, pdf, text_page
from pdf_reader import Pdf
from processes import BIN, ROOT, end, interrupt, kernel32, measured, named_check, processes, second_process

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


def others(home: pathlib.Path) -> None:
    """A path that Windows takes for that of another file opens none, and why is said."""
    folder = home / "others"
    folder.mkdir()
    (folder / "a.pdf").write_bytes(ONE)
    for name, why in (("a.pdf.", "ends with a dot"), ("a.pdf ", "ends with a blank"), ("a.pdf::$DATA", "has a colon"), ("..\\others.\\a.pdf", "ends with a dot")):
        for command in ("text", "read"):
            code, out, err = call([command, name], folder, 10)
            check(f"another file by {name!r} {command}", (code, out) == (3, "") and "on Windows no file has such a name" in err and why in err, (code, out, err))
        code, _, err = call(["rotate", "a.pdf", "--by", "90", "-o", f"..\\others.\\{name.split(chr(92))[-1].strip('. ')}", "--force"], folder, 10)
        check(f"no new file there {name!r}", code == 2 and "on Windows" in err, (code, err))
    check("nothing was made beside it", os.listdir(folder) == ["a.pdf"], os.listdir(folder))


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


def left(folder: pathlib.Path) -> list[str]:
    return [f for f in os.listdir(long(folder)) if f.startswith(".pdfblood")]


def writing(home: pathlib.Path) -> None:
    """New files: names that Windows refuses, long paths, files that others have open, and several runs at a time."""
    folder = home / "writing"
    folder.mkdir()
    (folder / "in.pdf").write_bytes(document([text_page(b"one"), text_page(b"two")]))
    turn = ["rotate", "in.pdf", "--by", "90", "-o"]

    for name in ("ab:c.pdf", "a?.pdf", "a*.pdf", "a|b.pdf", 'a"b.pdf', "<a>.pdf", "dot.pdf.", "blank ", "CON", "con.pdf", "Aux.pdf", "COM1.pdf", "lpt9", "com\u00b2.pdf", "con .pdf", "nul.pdf", "sub\\prn.txt"):
        code, _, err = call([*turn, name], folder, 10)
        check(f"refused name {name!r}", code == 2 and "on Windows" in err and "\n" in err, (code, err))
        for command in (["split", "in.pdf", "-o", name], ["images", "in.pdf", "-o", name]):
            code, _, err = call(command, folder, 10)
            check(f"refused folder {name!r} {command[0]}", code == 2 and "on Windows" in err, (code, err))
    check("NUL takes everything", call([*turn, "NUL"], folder, 10)[0] == 0, call([*turn, "NUL"], folder, 10))
    check("nothing was made", os.listdir(folder) == ["in.pdf"], os.listdir(folder))
    code, _, err = call([*turn, "IN.PDF", "--force"], folder)
    check("the input by another case", code == 2 and "also an input" in err, (code, err))

    # places for new files
    for place in ("com0.pdf", " con.pdf", "out.pdf", ".\\o2.pdf", "./o3.pdf", str(folder / "o4.pdf"), long(folder / "o5.pdf"), f"{str(folder)[:2]}o6.pdf", "two words \u00e9 \u6f22.pdf"):
        code, out, err = call([*turn, place], folder)
        check(f"output {place!r}", code == 0 and out.startswith(place + ": 2 pages") and err == "", (code, out, err))
    check("all of them are there", len([f for f in os.listdir(folder) if f.endswith(".pdf")]) == 10, os.listdir(folder))
    deep = folder
    while len(str(deep)) < 400:
        deep = deep / ("w" * 60)
    os.makedirs(long(deep))
    inner = str(deep.relative_to(folder))
    for place in (str(deep / "a.pdf"), inner + "\\b.pdf", inner.replace("\\", "/") + "/c.pdf"):
        check("output with a long path", call([*turn, place], folder)[0] == 0, call([*turn, place], folder))
    check("a new folder with a long path", call(["split", "in.pdf", "-o", inner + "\\parts"], folder)[0] == 0 and sorted(os.listdir(long(deep / "parts"))) == ["in-1.pdf", "in-2.pdf"], os.listdir(long(deep)))
    check("they are whole", all(len(Pdf(pathlib.Path(long(deep / f)).read_bytes()).pages) == n for f, n in (("a.pdf", 2), ("b.pdf", 2), ("c.pdf", 2), ("parts/in-1.pdf".replace("/", "\\"), 1))) and not left(deep), os.listdir(long(deep)))
    code, out, err = call(["merge", "in.pdf", inner + "\\?.pdf", "-o", "all.pdf"], folder)
    check("merge takes a pattern", code == 0 and "8 pages" in out, (code, out, err))
    code, _, err = call(["split", "o?.pdf", "-o", "x"], folder)
    check("split takes no pattern for several", code == 2 and "several have a name like this" in err, (code, err))

    # a junction is a link to a folder that anybody may make
    (folder / "other").mkdir()
    (folder / "other" / "mine.txt").write_text("mine")
    grey = cli_test.stream(bytes(range(64)), b"/Type /XObject /Subtype /Image /Width 8 /Height 8 /BitsPerComponent 8 /ColorSpace /DeviceGray ")
    (folder / "picture.pdf").write_bytes(cli_test.pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [0 0 9 9] >>", b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Resources << /XObject << /I 5 0 R >> >> >>", cli_test.stream(b"9 0 0 9 0 0 cm /I Do"), grey]))
    (folder / "pictures").mkdir()
    for name in ("pictures\\p001-01.png", "to-other", "out-link.pdf"):
        subprocess.run(["cmd", "/c", "mklink", "/J", name, "other"], cwd=folder, check=True, capture_output=True)
    # over ssh Windows lets no program go through one that an ordinary user has made
    try:
        followed = os.listdir(folder / "to-other") == ["mine.txt"]
    except OSError:
        followed = False
        print("NOT TRIED: to go through a junction, which Windows does not allow in this session")
    for more in ([], ["--force"]):
        code, _, err = call(["images", "picture.pdf", "-o", "pictures", *more], folder)
        check(f"a junction with the name of a picture {more}", code in (0, 1) and (code == 1 or more == ["--force"]) and os.listdir(folder / "other") == ["mine.txt"] and not left(folder / "pictures"), (code, err, os.listdir(folder / "other")))
        print(f"junction in the place of a picture {more}: status {code}, {err.strip()[:100]}")
        code, _, err = call([*turn, "out-link.pdf", *more], folder)
        check(f"a junction with the name of the output {more}", (code == 2 and "is a directory" in err or not followed) and code != 0 and os.listdir(folder / "other") == ["mine.txt"], (code, err))
    code, _, err = call(["images", "picture.pdf", "-o", "to-other"], folder)
    check("pictures into a folder through a junction", not followed or code == 0 and sorted(os.listdir(folder / "other")) == ["mine.txt", "p001-01.png"], (code, err))
    for name in ("to-other", "out-link.pdf"):
        os.rmdir(folder / name)
    if os.path.isjunction(folder / "pictures" / "p001-01.png"):
        os.rmdir(folder / "pictures" / "p001-01.png")

    # a file that another program has open
    kernel32.CreateFileW.restype = ctypes.c_void_p
    for share, may in ((0, False), (1, False), (3, False), (7, True)):
        (folder / "held.pdf").write_bytes(b"mine")
        handle = kernel32.CreateFileW(str(folder / "held.pdf"), ctypes.c_uint32(0x80000000), share, None, 3, 0, None)
        code, _, err = call([*turn, "held.pdf", "--force"], folder)
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        now = (folder / "held.pdf").read_bytes()
        check(f"output open elsewhere, shared {share}", (code == 0 and now[:5] == b"%PDF-") if may else (code == 1 and "another program has it open" in err and now == b"mine"), (code, err, now[:10]))
        check("and nothing is left over", not left(folder), left(folder))
    # one that looks at each new file, as those against viruses do, lets go of it soon
    code, _, err = call(["images", "picture.pdf", "-o", "pictures", "--force"], folder)
    check("a picture to replace", code == 0 and (folder / "pictures" / "p001-01.png").is_file(), (code, err))
    for what, name in (("a PDF", "held.pdf"), ("a picture", "pictures\\p001-01.png")):
        handle = kernel32.CreateFileW(str(folder / name), ctypes.c_uint32(0x80000000), 3, None, 3, 0, None)
        letting_go = threading.Timer(0.3, kernel32.CloseHandle, (ctypes.c_void_p(handle),))
        letting_go.start()
        code, _, err = call([*turn, "held.pdf", "--force"] if name == "held.pdf" else ["images", "picture.pdf", "-o", "pictures", "--force"], folder)
        letting_go.join()
        check(f"held for a moment, {what}", code == 0 and not left(folder), (code, err))
    os.chmod(folder / "held.pdf", 0o444)
    code, _, err = call([*turn, "held.pdf", "--force"], folder)
    check("a file for reading only", (code == 0) == (len((folder / "held.pdf").read_bytes()) > 4) and code in (0, 1) and not left(folder), (code, err))
    os.chmod(folder / "held.pdf", 0o666)

    # several at once: without --force one of them makes the file, with it all do, or say why not
    for more in ([], ["--force"]):
        runs = [subprocess.Popen([BIN, *turn, "same.pdf", *more], cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=CLEAN) for _ in range(12)]
        ended = [(p.communicate(timeout=60)[1].decode(), p.returncode) for p in runs]
        good = [code for _, code in ended].count(0)
        check(f"twelve at once {more}", good == 1 if not more else good >= 1, ended)
        check(f"and what the others say {more}", all(code == 0 or (code == 1 and ("exists" in err or "another program" in err)) for err, code in ended), ended)
        check(f"one whole file {more}", len(Pdf((folder / "same.pdf").read_bytes()).pages) == 2 and not left(folder), left(folder))
        print(f"twelve runs onto one file {more}: {good} wrote it")

    # whoever is ended, and however, the half-made file goes
    heavy = cli_test.stream(hashlib.shake_128(b"30").digest(30_000_000).replace(b"endstream", b""), b"/Type /XObject /Subtype /Image /Width 1 /Height 1 /BitsPerComponent 8 /ColorSpace /DeviceGray ")
    (folder / "heavy.pdf").write_bytes(cli_test.pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [0 0 9 9] >>", b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Resources << /XObject << /I 5 0 R >> >> >>", cli_test.stream(b"/I Do"), heavy]))
    seen = 0
    for who in ("first", "second", "second by a fault", "keyboard"):
        for _ in range(4):
            p = subprocess.Popen([BIN, "merge", *["heavy.pdf"] * 12, "-o", "ended.pdf", "--force"], cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=CLEAN, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            until = time.time() + 10
            while not left(folder) and p.poll() is None and time.time() < until:
                time.sleep(0.001)
            second = second_process(p.pid, 0)
            if left(folder) and second:
                seen += 1
                interrupt(p) if who == "keyboard" else end(p.pid if who == "first" else second, by_fault="fault" in who)
            err = p.communicate(timeout=30)[1].decode()
            until = time.time() + 20
            while (left(folder) or second in processes()) and time.time() < until:
                time.sleep(0.01)
            check(f"{who} ended: nothing is left", not left(folder) and second not in processes(), (left(folder), second))
            check(f"{who} ended: the status", p.returncode == 0 or ("internal_error" in err and p.returncode == 7 if who.startswith("second") else p.returncode in (1, 0xC000013A)), (p.returncode, err))
    # the window of its console is closed
    closed = 0
    for _ in range(4):
        p = subprocess.Popen([BIN, "merge", *["heavy.pdf"] * 12, "-o", "ended.pdf", "--force"], cwd=folder, env=CLEAN, creationflags=subprocess.CREATE_NEW_CONSOLE)
        while not left(folder) and p.poll() is None:
            time.sleep(0.001)
        # of the processes of a console the newest is told first; this one joins it to find the window
        # another console brings its own handles, which end with it: ours come back after it
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        ours = {n: kernel32.GetStdHandle(ctypes.c_uint32(n)) for n in (-10 & 0xFFFFFFFF, -11 & 0xFFFFFFFF, -12 & 0xFFFFFFFF)}
        kernel32.FreeConsole()
        window = ctypes.c_void_p(0)
        if kernel32.AttachConsole(p.pid):
            kernel32.GetConsoleWindow.restype = ctypes.c_void_p
            window = ctypes.c_void_p(kernel32.GetConsoleWindow())
            kernel32.FreeConsole()
            for n, handle in ours.items():
                kernel32.SetStdHandle(ctypes.c_uint32(n), ctypes.c_void_p(handle))
        if window.value and left(folder):
            closed += bool(ctypes.windll.user32.PostMessageW(window, 0x10, 0, 0))
        p.wait(30)
        until = time.time() + 20
        while left(folder) and time.time() < until:
            time.sleep(0.01)
        check("the window closed: nothing is left", not left(folder), left(folder))
    print(f"windows closed while writing: {closed} of 4")
    print(f"ended while writing: {seen} of 16")
    check("some were ended while writing", seen >= 8, seen)


def named(home: pathlib.Path) -> None:
    """compress, encrypt and decrypt ended by force in the very instant in which the new file gets its name: what is said of it then is true."""
    folder = home / "named"
    folder.mkdir()
    word = {**CLEAN, "PDFBLOOD_PASSWORD": "correct horse battery"}
    (folder / "in.pdf").write_bytes(document([text_page(b"line %d" % n) for n in range(300)]))
    for args in (["encrypt", "in.pdf", "-o", "locked.pdf"], ["decrypt", "locked.pdf", "-o", "open.pdf"], ["compress", "in.pdf", "-o", "small.pdf"]):
        check(f"before {args[0]} is ended", subprocess.run([BIN, *args], cwd=folder, env=word, capture_output=True, timeout=30).returncode == 0)
    # what encrypt writes is another file each time: that it is whole is looked at in `anew`
    wrong, seen = named_check(folder, [([BIN, "decrypt", "locked.pdf"], (folder / "open.pdf").read_bytes()), ([BIN, "compress", "in.pdf"], (folder / "small.pdf").read_bytes())], word, 230)
    print(f"ended in the instant of the name: {seen}")
    check("ended when the file gets its name: it is whole or not there, and what is said is true", not wrong, (len(wrong), wrong[:3]))
    check("many were ended in that instant", seen.get("said to be whole", 0) + seen.get("taken back", 0) > 200, seen)
    check("and nothing else is left", not left(folder), left(folder))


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


def values(home: pathlib.Path) -> None:
    """JSON for a form as Windows PowerShell writes it with `>` and with the cmdlets that write files."""
    field = b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (t) /DA (/Helv 9 Tf) /Rect [10 10 90 22] /F 4 >>"
    (home / "form.pdf").write_bytes(pdf([b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [4 0 R] /DR << /Font << /Helv 5 0 R >> >> >> >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                                         b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Annots [4 0 R] >>", field, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]))
    said = "Zo\u00eb M\u00fcller"
    ways = {">": "echo '%s' > v.json", "Out-File": "'%s' | Out-File v.json", "UTF8": "Set-Content -Encoding UTF8 v.json '%s'", "Unicode": "Set-Content -Encoding Unicode v.json '%s'", "BigEndianUnicode": "Set-Content -Encoding BigEndianUnicode v.json '%s'"}
    marks = {">": b"\xff\xfe", "Out-File": b"\xff\xfe", "UTF8": b"\xef\xbb\xbf", "Unicode": b"\xff\xfe", "BigEndianUnicode": b"\xfe\xff"}
    for name, command in ways.items():
        line = command % json.dumps({"t": said}, ensure_ascii=False)
        p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(line.encode("utf-16-le")).decode()], cwd=home, capture_output=True, timeout=60)
        data = (home / "v.json").read_bytes()
        check(f"PowerShell writes with {name}", p.returncode == 0 and data.startswith(marks[name]), (p, data))
        code, _, err = call(["form", "form.pdf", "--fill", "v.json", "-o", "filled.pdf", "--force"], home)
        got = json.loads(call(["form", "filled.pdf", "--json"], home)[1])["fields"][0]["value"] if code == 0 else None
        check(f"values written with {name}", got == said, (code, err, got))


def unpacked(data: bytes) -> list[bytes]:
    out = [data]
    for m in re.finditer(rb"stream\r?\n", data):
        try:
            out.append(zlib.decompressobj().decompress(data[m.end():]))
        except zlib.error:
            pass
    return out


def pages(home: pathlib.Path) -> None:
    """from-html: where the files of a page are, what it may not read, and whether anybody outside is asked."""
    site, other = home / "site" / "sub dir", home / "other"
    site.mkdir(parents=True)
    other.mkdir()
    for folder in (site, other):
        (folder / "in.css").write_text("p::before{content:'styled '}")
    (site / "deep").mkdir()
    (site / "deep" / "in.css").write_text("p::before{content:'deep '}")
    made = home / "page.pdf"

    def shown(address: str, *more: str, folder: pathlib.Path = site, page: str = "") -> tuple[str, str]:
        (folder / "page.html").write_text(f"<!doctype html><link rel=stylesheet href='{address}'><p>x", encoding="utf-8")
        code, _, err = call(["from-html", page or str(folder / "page.html"), "-o", str(made), "--force", *more], folder)
        words = call(["text", str(made)], folder)[1].strip() if code in (0, 6) else ""
        return words, err

    drive, rest = str(site)[:2], str(site)[2:]
    for address in ("in.css", ".\\in.css", "deep\\..\\in.css", "IN.CSS", str(site / "in.css"), str(site / "in.css").replace("\\", "/"), (site / "in.css").as_uri(), f"file:\\\\\\{site}\\in.css", f"{rest}\\in.css",
                    f"{drive.lower()}{rest}\\in.css", "deep%5C..%5Cin.css", "in.css?v=1#x", f"file://localhost/{site.as_posix()}/in.css".replace(" ", "%20")):
        check(f"the page finds {address!r}", shown(address) == ("styled x", ""), shown(address))
    check("in a folder below", shown("deep\\in.css") == ("deep x", ""))
    for page in ("page.html", ".\\page.html", f"{drive}page.html", str(site / "page.html").upper()):
        check(f"the page named {page!r}", shown("in.css", page=page) == ("styled x", ""), shown("in.css", page=page))
    for address in ("..\\..\\other\\in.css", "../../other/in.css", str(other / "in.css"), (other / "in.css").as_uri(), "..%5C..%5Cother%5Cin.css", f"{str(other)[2:]}\\in.css", "C:\\Windows\\win.ini", f"{drive}..\\..\\other\\in.css"):
        words, err = shown(address)
        check(f"outside: {address!r}", words == "x" and "was not loaded: it is outside the folder" in err, (words, err))
        # a drive without a slash begins in a folder that the page cannot know
        check(f"let in: {address!r}", "Windows" in address or address.startswith(f"{drive}..") or shown(address, "--allow", str(other)) == ("styled x", ""), shown(address, "--allow", str(other)))
    # another computer would be asked with the name and a proof of the password of the user, and a pipe or a device can hold us up
    for address in ("\\\\localhost\\share\\in.css", "//localhost/share/in.css", "/\\localhost\\share\\in.css", "%5C%5Clocalhost%5Cshare%5Cin.css", "%2F%2Flocalhost%2Fshare%2Fin.css", "%2F%5Clocalhost/share/in.css", "file:////localhost/share/in.css",
                    "file://localhost//localhost/share/in.css", "file:\\\\localhost.\\share\\in.css", "file:%5C%5Clocalhost%5Cshare%5Cin.css", "\\\\.\\pipe\\x", "%5C%5C.%5Cpipe%5Cx", "%5C%5C?%5CUNC%5Clocalhost%5Cshare%5Cin.css", "\\\\?\\" + str(site / "in.css")):
        words, err = shown(address)
        check(f"not asked: {address!r}", words == "x" and "there is no access to the network" in err, (words, err))
    for base in ("\\\\localhost\\share\\", "file:////localhost/share/", "%5C%5Clocalhost%5Cshare/"):
        (site / "page.html").write_text(f"<base href='{base}'><link rel=stylesheet href=in.css><p>x")
        _, _, err = call(["from-html", "page.html", "-o", str(made), "--force"], site)
        check(f"a base on another computer: {base!r}", "there is no access to the network" in err, err)
    (site / "page.html").write_text(f"<base href='{(site / 'deep').as_uri()}/'><link rel=stylesheet href=in.css><p>x")
    check("a base in a folder", call(["from-html", "page.html", "-o", str(made), "--force"], site)[::2] == (0, ""))
    for address in ("con", "nul", "aux.css", "COM1", "deep", "in.css.", "in.css:other"):
        words, err = shown(address)
        check(f"no file: {address!r}", words in ("x", "styled x") and ("was not loaded" in err or words == "styled x"), (words, err))
    # a junction that leads out of the folder
    if subprocess.run(["cmd", "/c", "mklink", "/J", str(site / "way"), str(other)], capture_output=True).returncode == 0:
        words, err = shown("way\\in.css")
        check("a junction out of the folder", words == "x" and "was not loaded" in err, (words, err))
        (site / "way").rmdir()
    # letters that no code page has, and a path that is too long for old programs
    for name in ("Zoë 日本", "x" * 90 + "\\" + "y" * 90 + "\\" + "z" * 90):
        folder = site / name
        os.makedirs(long(folder))
        far = pathlib.Path(long(folder))
        (far / "in.css").write_text("p::before{content:'styled '}")
        (far / "page.html").write_text("<link rel=stylesheet href=in.css><p>x")
        code, _, err = call(["from-html", str(folder / "page.html"), "-o", str(folder / "page.pdf")], home)
        check(f"a page in {name[:9]!r}, {len(str(folder))} letters", (code, err) == (0, "") and call(["text", str(folder / "page.pdf")], home)[1].strip() == "styled x", (code, err))
    # the output is not a file of the page, whatever it is called
    for name in ("in.css", "IN.CSS", ".\\deep\\..\\in.css"):
        shown("in.css")
        code, _, err = call(["from-html", "page.html", "-o", name, "--force"], site)
        check(f"onto a style sheet as {name!r}", code == 2 and "that the page uses" in err and (site / "in.css").read_text().startswith("p::before"), (code, err))
    # fonts that somebody installed for themselves alone, a folder of fonts, and those of the system, which are not named like their files
    own = home / "local" / "Microsoft" / "Windows" / "Fonts"
    own.mkdir(parents=True)
    shutil.copy(ROOT / "tests" / "fonts" / "axis.ttf", own / "mine.ttf")
    for name, family, env, font in (("the user", "Pdfblood Test", {"LOCALAPPDATA": str(home / "local")}, "PdfbloodTest"), ("a folder", "Pdfblood Test", {"PDFBLOOD_FONTS": str(own)}, "PdfbloodTest"),
                                    ("the system", "Times New Roman", {}, "TimesNewRomanPSMT"), ("the system, by default", "serif", {}, "TimesNewRomanPSMT"), ("the system, for code", "monospace", {}, "Consolas")):
        for style in (f"p{{font-family:'{family}'}}" if family[0].isupper() else f"p{{font-family:{family}}}", *([""] if family == "serif" else [])):
            (site / "page.html").write_text(f"<style>{style}</style><p>Weight")
            p = subprocess.run([BIN, "from-html", "page.html", "-o", str(made), "--force"], cwd=site, env=CLEAN | env, capture_output=True, timeout=30)
            data = made.read_bytes()
            fonts = set(re.findall(rb"/BaseFont/[A-Z]{6}\+([^/]+)", b"".join(unpacked(data))))
            check(f"a font of {name}", p.returncode == 0 and fonts == {font.encode()}, (p, fonts))
    # from both shells, with letters beyond ASCII, a pipe and quotes
    (site / "Zoë.html").write_text("<meta charset=utf-8><p>Zoë €", encoding="utf-8")
    environment = CLEAN | {"PATH": f"{pathlib.Path(BIN).parent};{os.environ['PATH']}"}
    shell = lambda line: ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(line.encode("utf-16-le")).decode()]  # noqa: E731
    for name, command in (("cmd", 'cmd.exe /d /s /c "pdfblood from-html Zoë.html -o "from cmd.pdf" --margin "20mm 15mm""'), ("a pipe of cmd", 'cmd.exe /d /s /c "type Zoë.html | pdfblood from-html - -o "from cmd.pdf" --force"'),
                          ("PowerShell", shell("pdfblood from-html .\\Zoë.html -o 'from cmd.pdf' --force --margin '20mm 15mm'"))):
        p = subprocess.run(command, cwd=site, env=environment, capture_output=True, timeout=60)
        check(f"from {name}", p.returncode == 0 and call(["text", "from cmd.pdf"], site)[1].strip() == "Zoë €", p)
    p = subprocess.run([BIN, "from-html", "Zoë.html", "-o", "-"], cwd=site, env=CLEAN, capture_output=True, timeout=30)
    check("to standard output", p.returncode == 0 and p.stdout.startswith(b"%PDF-") and p.stdout.endswith(b"%%EOF\n") and p.stderr == b"", p.stderr)


def window(home: pathlib.Path) -> None:
    """Without arguments: only in a window that Windows opened for pdfblood alone does it wait for a key."""
    script = home / "window.cmd"
    script.write_text(f'@"{BIN}"\n')
    # as the Explorer starts a program: it says how the window is shown
    shown = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=1)
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
    new = subprocess.CREATE_NEW_CONSOLE
    for what, command, more, waits in (
        ("with pipes", [BIN], {"capture_output": True}, False),
        ("in the console of a shell", ["cmd.exe", "/d", "/c", BIN], {"creationflags": new, "startupinfo": shown}, False),
        ("in a script that was opened with a double click", ["cmd.exe", "/d", "/c", str(script)], {"creationflags": new, "startupinfo": shown}, False),
        ("started by a program that says nothing of a window", [BIN], {"creationflags": new}, False),
        ("in a hidden window", [BIN], {"creationflags": new, "startupinfo": hidden}, False),
        ("in its own window, with its output elsewhere", [BIN], {"creationflags": new, "startupinfo": shown, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}, False),
        ("in its own window with an argument", [BIN, "--version"], {"creationflags": new, "startupinfo": shown}, False),
        ("in its own window", [BIN], {"creationflags": new, "startupinfo": shown}, True),
    ):
        try:
            status = subprocess.run(command, env=CLEAN, timeout=6 if waits else 60, **more).returncode
        except subprocess.TimeoutExpired:
            status = None
        check(f"{what}: {'waits' if waits else 'ends'}", (status is None) == waits and (waits or status == (0 if "--version" in command else 2)), status)


def anew(home: pathlib.Path) -> None:
    """compress, encrypt and decrypt onto files that others have open, and ended on the way: a new file is there exactly when it was told."""
    folder = home / "anew"
    folder.mkdir()
    word = {**CLEAN, "PDFBLOOD_PASSWORD": "correct horse battery"}
    (folder / "in.pdf").write_bytes(document([text_page(b"line %d" % n) for n in range(300)]))

    def run(*args: str) -> tuple[int, str, str]:
        p = subprocess.run([BIN, *args], capture_output=True, timeout=30, cwd=folder, env=word)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    check("a locked file", run("encrypt", "in.pdf", "-o", "locked.pdf")[0] == 0, "encrypt")
    before = ["in.pdf", "locked.pdf"]
    commands = (("compress", "in.pdf"), ("encrypt", "in.pdf"), ("decrypt", "locked.pdf"), ("compress", "locked.pdf"))
    kernel32.CreateFileW.restype = ctypes.c_void_p
    for command, source in commands:
        for share, may in ((0, False), (1, False), (3, False), (7, True)):
            (folder / "held.pdf").write_bytes(b"mine")
            handle = kernel32.CreateFileW(str(folder / "held.pdf"), ctypes.c_uint32(0x80000000), share, None, 3, 0, None)
            code, out, err = run(command, source, "-o", "held.pdf", "--force")
            kernel32.CloseHandle(ctypes.c_void_p(handle))
            now = (folder / "held.pdf").read_bytes()
            check(f"{command} {source} onto a file open elsewhere, shared {share}", (code == 0 and now[:5] == b"%PDF-") if may else (code == 1 and "another program has it open" in err and now == b"mine" and not out), (code, out, err, now[:10]))
        handle = kernel32.CreateFileW(str(folder / "held.pdf"), ctypes.c_uint32(0x80000000), 3, None, 3, 0, None)
        letting_go = threading.Timer(0.3, kernel32.CloseHandle, (ctypes.c_void_p(handle),))
        letting_go.start()
        code, _, err = run(command, source, "-o", "held.pdf", "--force")
        letting_go.join()
        check(f"{command} {source} onto one that is held for a moment", code == 0, (code, err))
        # its own input is open to the program that reads it
        handle = kernel32.CreateFileW(str(folder / source), ctypes.c_uint32(0x80000000), 0, None, 3, 0, None)
        code, _, err = run(command, source, "-o", "none.pdf")
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        check(f"{command} {source} that another program keeps for itself", code == 3 and "another program keeps it open" in err, (code, err))
        (folder / "held.pdf").unlink()
        code, _, err = run(command, source, "-o", "con.pdf")
        check(f"{command} onto a device", code == 2 and "on Windows" in err, (code, err))
        code, out, _ = run(command, source, "-o", "marked.pdf", "--json")
        mark = (folder / "marked.pdf").stat()
        check(f"{command} says by what its file is known", code == 0 and json.loads(out)["output_mark"] == f"{mark.st_ino}-{mark.st_mtime_ns}", (out, mark.st_ino, mark.st_mtime_ns))
        (folder / "marked.pdf").unlink()
        check(f"{command} leaves nothing else", sorted(os.listdir(folder)) == before, os.listdir(folder))

    # as long as one takes, so that some are ended on the way and some are not
    began = time.time()
    run("encrypt", "in.pdf", "-o", "time.pdf")
    whole_run = time.time() - began
    (folder / "time.pdf").unlink()
    ended = 0
    for n in range(240):
        command, source = commands[n % 4]
        old = n % 8 > 3
        out = folder / "out.pdf"
        if old:
            out.write_bytes(b"old")
        p = subprocess.Popen([BIN, command, source, "-o", "out.pdf", "--json", *(["--force"] if old else [])], cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=word, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        time.sleep(n * 7919 % 240 / 240 * whole_run)
        who = ("first", "second", "keyboard")[n % 3]
        second = second_process(p.pid, 0)
        if p.poll() is None and (second or who != "second"):
            interrupt(p) if who == "keyboard" else end(p.pid if who == "first" else second)
        told, err = p.communicate(timeout=30)
        until = time.time() + 20
        while (left(folder) or second in processes()) and time.time() < until:
            time.sleep(0.01)
        ended += not told
        there = out.read_bytes() if out.exists() else b""
        whole = there[:5] == b"%PDF-" and there.rstrip().endswith(b"%%EOF")
        check(f"{command} ended, {who}, {'an older file' if old else 'none there'}", (whole if told else whole or there == b"old" if old else not there) and not left(folder), (p.returncode, told, err, there[:10], left(folder)))
        out.unlink(missing_ok=True)
    print(f"compress, encrypt and decrypt: {ended} of 240 ended before they told of a file")
    check("some were ended and some were not", 10 < ended < 230, ended)


# Runs in a console of its own, which nobody sees: starts the program there, types what is asked for, and says what stood on the screen.
TYPIST = r"""
import ctypes, json, subprocess, sys, time
from ctypes import wintypes
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.CreateFileW.restype = wintypes.HANDLE
keys, screen = (wintypes.HANDLE(k.CreateFileW(name, 0xC0000000, 3, None, 3, 0, None)) for name in ("CONIN$", "CONOUT$"))
class Key(ctypes.Structure):
    _fields_ = [("type", wintypes.WORD), ("down", wintypes.BOOL), ("times", wintypes.WORD), ("key", wintypes.WORD), ("scan", wintypes.WORD), ("letter", wintypes.WCHAR), ("control", wintypes.DWORD)]
def shown():
    text, got = ctypes.create_unicode_buffer(8001), wintypes.DWORD()
    k.ReadConsoleOutputCharacterW(screen, text, 8000, wintypes.DWORD(0), ctypes.byref(got))
    return text.value
def mode():
    m = wintypes.DWORD()
    k.GetConsoleMode(keys, ctypes.byref(m))
    return m.value
def type_(text):
    raw = text.encode("utf-16-le")
    for i in range(0, len(raw), 2):
        letter = raw[i:i + 2].decode("utf-16-le", "surrogatepass")
        for down in (1, 0):
            code, control = {"\r": (13, 0), "\b": (8, 0), "\x03": (0x43, 8)}.get(letter, (0, 0))
            k.WriteConsoleInputW(keys, ctypes.byref(Key(1, down, 1, code, 0, letter, control)), 1, ctypes.byref(wintypes.DWORD()))
job = json.loads(sys.argv[1])
before = mode()
p = subprocess.Popen(job["command"])
quiet = []
for n, answer in enumerate(job["answers"]):
    end = time.time() + 20
    while shown().count(": ") <= n and p.poll() is None and time.time() < end:
        time.sleep(0.02)
    time.sleep(0.1)
    quiet.append(not mode() & 4)
    if answer == "end":
        p.terminate()
    else:
        type_(answer)
try:
    status = p.wait(30)
except subprocess.TimeoutExpired:
    p.kill()
    status = None
time.sleep(0.2)
open(job["to"], "w", encoding="utf-8").write(json.dumps({"status": status, "shown": shown(), "quiet": quiet, "before": before, "after": mode()}))
"""


def prompt(home: pathlib.Path) -> None:
    """Passwords that are typed into a console: they are not shown, all letters count, and the console is afterwards as it was."""
    folder = home / "prompt"
    folder.mkdir()
    (folder / "in.pdf").write_bytes(ONE)
    (folder / "typist.py").write_text(TYPIST, encoding="utf-8")
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)

    def typed(args: list[str], *answers: str) -> dict:
        to = folder / "seen.json"
        to.unlink(missing_ok=True)
        job = json.dumps({"command": [BIN, *args], "answers": answers, "to": str(to)})
        subprocess.run([sys.executable, "-X", "utf8", "typist.py", job], cwd=folder, env=CLEAN, timeout=90, creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=hidden)
        seen = json.loads(to.read_text(encoding="utf-8"))
        check(f"typing for {args[0]}: nothing is shown, and the console is as before", all(seen["quiet"]) and seen["after"] == seen["before"] and not any(a.strip() in seen["shown"] for a in answers if len(a) > 5), seen)
        return seen

    def opens(name: str, word: str) -> bool:
        (folder / "word.txt").write_text(word, encoding="utf-8")
        code, _, _ = call(["decrypt", name, "-o", "open.pdf", "--force", "--password-file", "word.txt"], folder)
        return code == 0 and call(["text", "open.pdf"], folder)[1] == "the text of one page\n"

    for n, word in enumerate(("correct horse battery", "contrase\u00f1a con \u00e9 \u00fc \u00df \u20ac", "\u043f\u0430\u0440\u043e\u043b\u044c \u6587\u66f8 \u05e9\u05dc\u05d5\u05dd", "a key \U0001f511 and words", "x" * 127)):
        seen = typed(["encrypt", "in.pdf", "-o", f"e{n}.pdf"], word + "\r", word + "\r")
        check(f"typed twice {word[:12]!a}", seen["status"] == 0 and opens(f"e{n}.pdf", word) and not opens(f"e{n}.pdf", word[:-1]), seen)
        seen = typed(["decrypt", f"e{n}.pdf", "-o", f"d{n}.pdf"], word + "\r")
        check(f"typed to open {word[:12]!a}", seen["status"] == 0 and call(["text", f"d{n}.pdf"], folder)[1] == "the text of one page\n", seen)
    seen = typed(["encrypt", "in.pdf", "-o", "mended.pdf"], "correct horsy\be\r", "correct horse\r")
    check("a letter taken back", seen["status"] == 0 and opens("mended.pdf", "correct horse"), seen)
    seen = typed(["encrypt", "in.pdf", "-o", "again.pdf"], "one of them\r", "another one\r", "correct horse\r", "correct horse\r")
    check("not the same", seen["status"] == 0 and "not the same" in seen["shown"] and opens("again.pdf", "correct horse"), seen)
    seen = typed(["decrypt", "again.pdf", "-o", "third.pdf"], "wrong words\r", "correct horse\r")
    check("asked again", seen["status"] == 0 and "does not open" in seen["shown"] and (folder / "third.pdf").is_file(), seen)
    for what, args, answers in (("at the first question", ["encrypt", "in.pdf"], ["\x03"]), ("in the middle of a word", ["encrypt", "in.pdf"], ["half a\x03"]), ("at the second question", ["encrypt", "in.pdf"], ["correct horse\r", "\x03"]), ("while a file is opened", ["decrypt", "again.pdf"], ["\x03"]),
                                ("by its end", ["encrypt", "in.pdf"], ["end"])):
        seen = typed([*args, "-o", "none.pdf"], *answers)
        check(f"given up {what}", seen["status"] not in (0, None) and not (folder / "none.pdf").exists() and not left(folder), seen)
        print(f"given up {what}: status {seen['status']:#x}")


def main() -> None:
    home = pathlib.Path(tempfile.mkdtemp(prefix="pdfblood-windows-")).resolve()
    parts = {"spellings": spellings, "depths": depths, "patterns": patterns, "devices": devices, "others": others, "held": held, "streams": streams, "apart": apart, "many": many, "writing": writing, "anew": anew, "named": named, "memory": memory, "values": values, "window": window, "prompt": prompt, "pages": pages, "shells": shells}
    try:
        for name in sys.argv[1:] or parts:
            began = time.time()
            parts[name](home)
            print(f"{name}: {cli_test.passed} passed so far, {time.time() - began:.1f} s", flush=True)
    finally:
        shutil.rmtree(long(home), ignore_errors=True)


if __name__ == "__main__":
    main()
