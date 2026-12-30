"""What the tests do with processes besides starting them, on each system: watch, stop, end and measure them."""

import ctypes
import os
import pathlib
import signal
import subprocess
import sys
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == "win32"
# where a test writes; scripts/check.sh gives each a folder of its own
MADE = pathlib.Path(os.environ.get("PDFBLOOD_TEST_WORK", ROOT / "build"))
# the program of pdfblood.probes.main, which tells what the inside of pdfblood does
PROBES = os.environ.get("PDFBLOOD_PROBES", str(ROOT / "build" / ("probes.exe" if sys.platform == "win32" else "probes")))
BIN = os.environ.get("PDFBLOOD_BIN", str(ROOT / ("pdfblood.exe" if WINDOWS else "pdfblood")))

if WINDOWS:
    from ctypes import wintypes

    kernel32, ntdll = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("ntdll")
    kernel32.OpenProcess.restype = kernel32.CreateToolhelp32Snapshot.restype = kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    for name in ("CloseHandle", "TerminateProcess", "GetProcessTimes", "Process32FirstW", "Process32NextW", "AssignProcessToJobObject", "TerminateJobObject", "QueryInformationJobObject", "K32GetProcessMemoryInfo"):
        getattr(kernel32, name).argtypes = [wintypes.HANDLE, *{
            "TerminateProcess": [wintypes.UINT], "GetProcessTimes": [ctypes.c_void_p] * 4, "Process32FirstW": [ctypes.c_void_p], "Process32NextW": [ctypes.c_void_p],
            "AssignProcessToJobObject": [wintypes.HANDLE], "TerminateJobObject": [wintypes.UINT], "QueryInformationJobObject": [ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p], "K32GetProcessMemoryInfo": [ctypes.c_void_p, wintypes.DWORD]}.get(name, [])]
    for name in ("NtSuspendProcess", "NtResumeProcess"):
        getattr(ntdll, name).argtypes = [wintypes.HANDLE]
    ALL_ACCESS, CREATE_SUSPENDED = 0x1FFFFF, 4

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                    ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD), ("name", ctypes.c_wchar * 260)]


own_job = None


def spent() -> float:
    """Seconds of the processor that all programs started from here have used so far, with those that they started. A limit is set on this and not
    on the clock, which counts what else the computer does as well. A program that hangs uses none: for that a call has its `timeout`."""
    global own_job
    if not WINDOWS:
        import resource
        used = resource.getrusage(resource.RUSAGE_CHILDREN)
        return used.ru_utime + used.ru_stime
    if own_job is None:
        # this process and all that it starts from now on
        own_job = kernel32.CreateJobObjectW(None, None)
        if not kernel32.AssignProcessToJobObject(own_job, wintypes.HANDLE(-1)):
            raise ctypes.WinError(ctypes.get_last_error())
    account = (ctypes.c_uint64 * 6)()
    if not kernel32.QueryInformationJobObject(own_job, 1, account, 48, None):
        raise ctypes.WinError(ctypes.get_last_error())
    return (account[0] + account[1]) / 1e7 - time.process_time()


class Calls:
    """One process that answers many commands (src/calls.blood), started in `folder`."""

    def __init__(self, folder: str) -> None:
        self.process = subprocess.Popen([PROBES, "calls"], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={k: v for k, v in os.environ.items() if not k.startswith("PDFBLOOD")})

    def ask(self, args: list[bytes], password: bytes, given: bytes, seconds: float) -> tuple[int, bytes, bytes] | None:
        """Status and what was printed; None when the process ended instead."""
        part = lambda b: len(b).to_bytes(4, "little") + b  # noqa: E731
        whole = part(len(args).to_bytes(4, "little") + b"".join(map(part, args)) + part(password) + part(given))
        late = threading.Timer(seconds, self.process.kill)
        late.start()
        try:
            self.process.stdin.write(whole)
            self.process.stdin.flush()
            size = int.from_bytes(self.process.stdout.read(4), "little")
            answer = self.process.stdout.read(size)
        except OSError:
            return None
        finally:
            late.cancel()
        if not size or len(answer) < size:
            return None
        found, at = [], 0
        for _ in range(3):
            n = int.from_bytes(answer[at : at + 4], "little")
            found.append(answer[at + 4 : at + 4 + n])
            at += 4 + n
        return found[0][0], found[1], found[2]


# With PDFBLOOD_CALLS=1 tests of what comes out ask one process for all of it: on Windows starting the program costs fifty milliseconds each time.
CALLS = os.environ.get("PDFBLOOD_CALLS") == "1"
READY: dict[str, Calls] = {}
ANSWERED = {"text", "markdown", "words", "chars", "tables", "info", "inspect", "links", "images", "read", "pii", "redact", "merge", "split", "pages", "rotate", "form", "compress", "from-html"}


def ran(args: list, given: bytes | None = None, seconds: float = 60, folder: pathlib.Path | None = None, password: str | None = None) -> subprocess.CompletedProcess:
    """What a command gives, for tests that ask nothing else: whatever has to do with processes, memory or passwords that are set has to start
    the program itself. That does so too for what the other way does not know."""
    words = [os.fsencode(a if isinstance(a, (str, bytes, os.PathLike)) else str(a)) for a in args]
    if not CALLS or os.fsdecode(words[0]) not in ANSWERED or any(w in (b"--help", b"-h") or w.startswith(b"--max-memory") for w in words):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PDFBLOOD")} | ({"PDFBLOOD_PASSWORD": password} if password is not None else {})
        return subprocess.run([BIN, *map(os.fsdecode, words)], capture_output=True, input=given, timeout=seconds, cwd=folder, env=env)
    place = str(folder or os.getcwd())
    if place not in READY:
        READY[place] = Calls(place)
    answer = READY[place].ask(words, os.fsencode(password or ""), given or b"", seconds)
    if answer is None:
        code = READY.pop(place).process.wait()
        raise RuntimeError(f"the process of many calls ended with status {code} at {b' '.join(words)[:300]!r}")
    return subprocess.CompletedProcess(args, *answer)


def may_link(folder: pathlib.Path) -> bool:
    """Whether links can be made: Windows leaves that to administrators."""
    try:
        (folder / "try-link").symlink_to("nowhere")
        (folder / "try-link").unlink()
        return True
    except OSError:
        return False


def processes() -> dict[int, tuple[int, bool, float]]:
    """Of each process its parent, whether it runs still, and the seconds of work it has done."""
    out = {}
    if WINDOWS:
        shot, entry = kernel32.CreateToolhelp32Snapshot(2, 0), Entry(size=ctypes.sizeof(Entry))
        more = kernel32.Process32FirstW(shot, ctypes.byref(entry))
        while more:
            # the others are not ours to ask, and there are many
            if entry.name.lower().startswith(("pdfblood", "python")) and (process := kernel32.OpenProcess(ALL_ACCESS, False, entry.pid)):
                times = [ctypes.c_uint64() for _ in range(4)]
                kernel32.GetProcessTimes(process, *map(ctypes.byref, times))
                kernel32.CloseHandle(process)
                out[entry.pid] = (entry.parent, times[1].value == 0, (times[2].value + times[3].value) / 1e7)
            more = kernel32.Process32NextW(shot, ctypes.byref(entry))
        kernel32.CloseHandle(shot)
        return out
    if os.path.exists("/proc/self/stat"):
        for path in pathlib.Path("/proc").glob("[0-9]*/stat"):
            try:
                part = path.read_text().rsplit(")", 1)[1].split()
            except OSError:
                continue
            out[int(path.parent.name)] = (int(part[1]), part[0] != "Z", (int(part[11]) + int(part[12])) / os.sysconf("SC_CLK_TCK"))
        return out
    for line in subprocess.run(["ps", "-axo", "pid=,ppid=,stat=,time="], capture_output=True, text=True).stdout.splitlines():
        pid, parent, state, used = line.split()
        parts = [float(x) for x in used.replace(",", ".").split(":")]
        out[int(pid)] = (int(parent), "Z" not in state, sum(x * 60**i for i, x in enumerate(reversed(parts))))
    return out


def second_process(first: int, worked: float) -> int | None:
    """The process that reads for `first`, once it has worked for so many seconds."""
    for _ in range(4000):
        now = processes()
        if first not in now or not now[first][1]:
            return None
        for pid, (parent, runs, used) in now.items():
            if parent == first and runs and used >= worked:
                return pid
        time.sleep(0.002)
    return None


def with_process(pid: int, action) -> None:
    process = kernel32.OpenProcess(ALL_ACCESS, False, pid)
    if not process:
        raise ProcessLookupError(pid)
    action(process)
    kernel32.CloseHandle(process)


def pause(pid: int) -> None:
    with_process(pid, ntdll.NtSuspendProcess) if WINDOWS else os.kill(pid, signal.SIGSTOP)


def go_on(pid: int) -> None:
    with_process(pid, ntdll.NtResumeProcess) if WINDOWS else os.kill(pid, signal.SIGCONT)


def end(pid: int, by_fault: bool = False) -> None:
    """Ends a process from outside, or as a fault of its own would."""
    if WINDOWS:
        # the status of an access that is not allowed, or the one that Task Manager gives
        with_process(pid, lambda process: kernel32.TerminateProcess(process, 0xC0000005 if by_fault else 1))
    else:
        # macOS keeps a report of every process that ends by a fault
        os.kill(pid, (signal.SIGUSR1 if sys.platform == "darwin" else signal.SIGSEGV) if by_fault else signal.SIGKILL)


def end_softly(pid: int) -> None:
    """Asks a process to end, as `kill` and time limits do. Windows has no such request."""
    end(pid) if WINDOWS else os.kill(pid, signal.SIGTERM)


def interrupt(p: subprocess.Popen) -> None:
    """What Ctrl+C does; on Windows Ctrl+Break, which can be sent to one group of processes."""
    p.send_signal(signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGINT)


def measured(command: list[str], seconds: float, stdout, stderr, env: dict[str, str] | None = None) -> tuple[int, float, float, int]:
    """Windows only: exit status, seconds, seconds of work, and the most memory in KiB of any process of the program. -1 when it had
    to be ended, -2 when it left a process behind. A run too short to be looked at counts what it asked for, used or not."""
    job, began = kernel32.CreateJobObjectW(None, None), time.monotonic()
    p = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, env=env, creationflags=CREATE_SUSPENDED)
    kernel32.AssignProcessToJobObject(job, int(p._handle))
    ntdll.NtResumeProcess(int(p._handle))
    # the peak of a process can be asked for as long as somebody has a handle on it, also after its end
    known, listed = {}, (ctypes.c_uint64 * 64)()
    while True:
        kernel32.QueryInformationJobObject(job, 3, listed, 512, None)
        for pid in listed[1 : 1 + (listed[0] >> 32)]:
            if pid not in known:
                known[pid] = kernel32.OpenProcess(ALL_ACCESS, False, pid)
        try:
            code = p.wait(0.002)
            break
        except subprocess.TimeoutExpired:
            if time.monotonic() - began > seconds:
                kernel32.TerminateJobObject(job, 1)
                p.wait()
                code = -1
                break
    took = time.monotonic() - began
    account, limits = (ctypes.c_uint64 * 6)(), (ctypes.c_uint64 * 18)()
    for _ in range(100):
        kernel32.QueryInformationJobObject(job, 1, account, 48, None)
        left = account[5] & 0xFFFFFFFF
        if not left:
            break
        time.sleep(0.01)
    kernel32.QueryInformationJobObject(job, 9, limits, 144, None)
    if left:
        kernel32.TerminateJobObject(job, 1)
        code = -2
    kernel32.CloseHandle(job)
    peaks = []
    for process in filter(None, known.values()):
        counters = (ctypes.c_uint64 * 9)(72)
        if kernel32.K32GetProcessMemoryInfo(process, counters, 72):
            peaks.append(counters[1])
        kernel32.CloseHandle(process)
    # the program and the process that reads for it
    most = max(peaks) if len(peaks) > 1 else limits[17]
    return code, took, (account[0] + account[1]) / 1e7, most // 1024


def ended_when_named(command: list[str], out: pathlib.Path, env: dict[str, str]) -> tuple[bytes, bytes, bytes, bool]:
    """Ends the working process of a command by force as soon as `out` is no longer the file that is there now, or comes to be there. What
    stands there then, what was said on standard output and on standard error, and whether the process was ended on the way."""
    before = out.stat() if out.exists() else None
    p = subprocess.Popen(command, cwd=out.parent, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # under strace there is one more between
    first = second_process(p.pid, 0) if "strace" in command[0] else p.pid
    second = first and second_process(first, 0)
    until = time.time() + 20
    while p.poll() is None and time.time() < until:
        try:
            now = out.stat()
        except OSError:  # for an instant Windows may not let anybody look
            continue
        if before is None or (now.st_ino, now.st_mtime_ns) != (before.st_ino, before.st_mtime_ns):
            break
    if second:
        try:
            end(second)
        except OSError:
            pass  # it was done
    told, said = p.communicate(timeout=30)
    return out.read_bytes() if out.exists() else b"", told, said, p.returncode != 0


def named_check(folder: pathlib.Path, commands: list[tuple[list[str], bytes]], env: dict[str, str], turns: int) -> tuple[list[object], dict[str, int]]:
    """Each command, with the whole file that it makes, ended `turns` times in the instant in which its file gets the name, with an older file
    there and without. The new file is there whole or not at all, and what is said of it is true. The runs that were wrong, and how the others went."""
    wrong: list[object] = []
    seen: dict[str, int] = {}
    out = folder / "named.pdf"
    for n in range(turns):
        for command, whole in commands:
            for old in (b"", b"old"):
                if old:
                    out.write_bytes(old)
                there, told, said, stopped = ended_when_named([*command, "-o", out.name, "--json", *(["--force"] if old else [])], out, env)
                out.unlink(missing_ok=True)
                good = b"the new file is whole" in said
                none = b"nothing was written" in said
                right = there in (whole, old) and (there == whole if told or good or not stopped else there == old and none)
                state = ("told" if told else "said to be whole" if good else "taken back") if stopped else "done before"
                seen[state] = seen.get(state, 0) + 1
                if not right:
                    wrong.append((command[1], old, there[:12], len(there), told, said))
    return wrong, seen
