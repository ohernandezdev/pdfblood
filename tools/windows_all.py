"""All tests that are made for Windows, beside each other, with one answer for all.

    python -X utf8 tools/windows_all.py [NAME...] [--threads N] [--list]

Needs pdfblood.exe in the root of a copy of the repository, or PDFBLOOD_BIN, and beside it probes.exe, or PDFBLOOD_PROBES: `scripts/windows.sh`
builds both, and writes from which commit. Two of the tests ask only what comes out, and thousands of times; those ask one process for all of it.
A test that fails, that takes too long or that was not run is a failure of the whole."""

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from processes import BIN, PROBES  # noqa: E402

# name, command, seconds that it takes there, processors, and whether one process answers its calls
TESTS = [
    ("lock", "lock_test.py --jobs 4", 60, 4, False),
    ("anew", "windows_test.py anew", 58, 1, False),
    ("shells", "windows_test.py shells", 72, 1, False),
    ("named", "windows_test.py named", 71, 1, False),
    ("edit", "edit_test.py", 71, 2, False),
    ("redact", "redact_test.py --jobs 4", 45, 4, True),
    ("pii", "pii_test.py --jobs 4", 40, 4, False),
    ("cli", "cli_test.py --jobs 4", 30, 4, False),
    ("own", "html_own_test.py", 40, 1, False),
    ("completions", "completions_test.py", 34, 1, False),
    ("more", "windows_test.py apart many values window pages", 41, 1, False),
    ("few", "windows_test.py spellings depths patterns devices others held streams", 25, 1, False),
    ("links", "links_test.py", 21, 1, False),
    ("compress", "compress_test.py", 15, 2, False),
    ("fromhtml", "from_html_test.py", 15, 1, False),
    ("archive", "archive_test.py", 30, 1, False),
    ("emphasis", "emphasis_test.py", 14, 1, False),
    ("prompt", "windows_test.py prompt", 13, 1, False),
    ("writing", "windows_test.py writing", 10, 1, False),
    ("read", "read_test.py", 9, 1, False),
    ("cases", "cases.py --jobs 4", 4, 4, True),
    ("forms", "forms_test.py", 6, 1, False),
    ("memory", "windows_test.py memory", 3, 1, False),
    ("images", "images_test.py", 2, 1, False),
]


def commit_of(program: str) -> str:
    note = pathlib.Path(f"{program}.commit")
    return note.read_text().strip() if note.is_file() else ""


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("names", nargs="*", metavar="NAME", help="only these")
    p.add_argument("--threads", type=int, default=os.cpu_count() or 1)
    p.add_argument("--list", action="store_true", help="the names, with the time that each takes")
    a = p.parse_args()
    if a.list:
        print("\n".join(f"{name:12} {seconds:3} s  {command}" for name, command, seconds, _, _ in TESTS))
        return 0
    if unknown := set(a.names) - {t[0] for t in TESTS}:
        p.error(f"no test {', '.join(sorted(unknown))}; there are {', '.join(t[0] for t in TESTS)}")
    chosen = [t for t in TESTS if not a.names or t[0] in a.names]
    # a test that asks the other program has to ask one of the same sources
    if any(t[4] for t in chosen):
        if not pathlib.Path(PROBES).is_file():
            print(f"FAIL  there is no {PROBES}; scripts/windows.sh builds it")
            return 1
        if commit_of(BIN) != commit_of(PROBES):
            print(f"FAIL  {BIN} is of {commit_of(BIN) or 'nobody knows which commit'}, and {PROBES} of {commit_of(PROBES) or 'nobody knows which'}")
            return 1
    work = pathlib.Path(tempfile.mkdtemp(prefix="pdfblood-all-"))
    room, turn, results = [a.threads], threading.Condition(), {}

    def run(name: str, command: str, seconds: int, threads: int, calls: bool) -> None:
        own = work / name
        (own / "tmp").mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if k != "PDFBLOOD_CALLS"} | {"PDFBLOOD_TEST_WORK": str(own), "TMP": str(own / "tmp"), "TEMP": str(own / "tmp"), "TMPDIR": str(own / "tmp")}
        began, code = time.monotonic(), None
        try:
            with (work / f"{name}.log").open("wb") as log:
                script, *more = command.split()
                # a standard input that stays open and says nothing, as in a window
                process = subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "tools" / script), *more], cwd=ROOT, env=env | ({"PDFBLOOD_CALLS": "1"} if calls else {}),
                                           stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT)
                try:
                    code = process.wait(120 + 6 * seconds)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                process.stdin.close()
        finally:
            lines = [line for line in (work / f"{name}.log").read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
            with turn:
                results[name] = code
                print(f"{'ok   ' if code == 0 else 'FAIL '} {name:12} {time.monotonic() - began:4.0f} s  " + (lines[-1][:150] if lines else "") + ("" if code is not None else "  took too long"), flush=True)
                for line in lines if code != 0 else [line for line in lines if "NOT TRIED" in line]:
                    print(f"      {line[:300]}", flush=True)
                room[0] += min(threads, a.threads)
                turn.notify_all()

    began, running = time.monotonic(), []
    # first those that take all processors, one behind the other, as they would wait until the last of the others ends
    for name, command, seconds, threads, calls in sorted(chosen, key=lambda t: (-t[3], -t[2])):
        with turn:
            turn.wait_for(lambda: room[0] >= min(threads, a.threads))
            room[0] -= min(threads, a.threads)
        running.append(threading.Thread(target=run, args=(name, command, seconds, threads, calls)))
        running[-1].start()
    for one in running:
        one.join()
    bad = [t[0] for t in chosen if results.get(t[0]) != 0]
    if not bad:
        shutil.rmtree(work, ignore_errors=True)
    version = subprocess.run([BIN, "--version"], capture_output=True, text=True).stdout.strip()
    which = f"{version} of {commit_of(BIN)[:12] or 'nobody knows which commit'}, {time.monotonic() - began:.0f} s"
    print(f"tests FAILED: {', '.join(bad)}; {which}; logs in {work}" if bad else f"{'all ' if len(chosen) == len(TESTS) else ''}{len(chosen)} of {len(TESTS)} tests passed: {which}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
