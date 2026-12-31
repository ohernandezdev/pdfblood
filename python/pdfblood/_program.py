"""Finds the pdfblood program of this package and runs it."""

from __future__ import annotations

import errno
import io
import os
import re
import subprocess
import sys
import threading
from typing import IO, Any, Dict, Iterator, List, Optional, Sequence, Tuple, cast

from ._messages import PdfbloodError, UsageError

NAME = "pdfblood.exe" if os.name == "nt" else "pdfblood"
# without it, a program without a console would show one for a moment
FLAGS: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_found: Optional[str] = None


def _candidates() -> Iterator[str]:
    here = os.path.dirname(os.path.abspath(__file__))
    site = os.path.dirname(here)
    # the installer wrote down where it put each file, whatever the kind of installation
    from . import __version__

    try:
        with open(os.path.join(site, f"pdfblood-{__version__}.dist-info", "RECORD"), encoding="utf-8") as record:
            for line in record:
                path = line.split(",")[0].strip('"')
                if path.replace("\\", "/").rpartition("/")[2] == NAME:
                    yield os.path.normpath(os.path.join(site, path))
    except OSError:
        pass
    # pip install --target
    yield os.path.join(site, "bin", NAME)
    import sysconfig

    yield os.path.join(sysconfig.get_path("scripts"), NAME)


def find_program() -> str:
    """The path of the program. `PDFBLOOD_BINARY` in the environment names another one."""
    global _found
    named = os.environ.get("PDFBLOOD_BINARY")
    if named:
        return named
    if _found is None:
        looked = []
        for path in _candidates():
            looked.append(path)
            if os.path.isfile(path):
                _found = path
                break
        else:
            raise FileNotFoundError(
                "the pdfblood program is not where pip puts it (looked for " + ", ".join(dict.fromkeys(looked)) + "); "
                "install the package again: python -m pip install --force-reinstall pdfblood"
            )
    return _found


def environment(password: Optional[str]) -> Dict[str, str]:
    """The password goes through the environment: the arguments of a process can be read by every user."""
    # that somebody waits: else the program would go on, and write its file, after this process has been ended
    env = {**os.environ, "PDFBLOOD_ATTENDED": "1"}
    env.pop("PDFBLOOD_PASSWORD", None)
    if password:
        env["PDFBLOOD_PASSWORD"] = password
    return env


class Secret:
    """Passwords on their way to standard input, where nobody else can see them: each a line, before the file if that goes there too.

    No exception holds them, not even through the variables of its frames: what is wrong with one is kept in `problem`, and whoever
    has this raises it."""

    def __init__(self, *passwords: "Tuple[Optional[str], str, str, bool]") -> None:
        """Each with what it is called, its option of the command, and whether a file gets it."""
        self.lines = bytearray()
        self.options: List[str] = []
        self.problem: Optional[Exception] = None
        for password, what, option, new in passwords:
            if password is None or (password == "" and not new):
                continue
            self.problem = self.problem or self._add(password, what, new)
            self.options += [option, "-"]

    def _add(self, password: str, what: str, new: bool) -> Optional[Exception]:
        if not isinstance(password, str):
            return TypeError(f"{what} is a string")
        if not password:
            return UsageError(f"{what} is empty", "usage")
        if "\n" in password or "\r" in password:
            return UsageError(f"{what} has a line break, which no password can have here", "usage")
        try:
            # as in the environment: bytes that are no UTF-8 can only be those of an old file
            line = password.encode("utf-8", "strict" if new else "surrogateescape")
        except UnicodeEncodeError:
            return UsageError(f"{what} has a character that UTF-8 does not have", "usage")
        # behind the mark that the program takes off, so that it takes off no other
        self.lines += b"\xef\xbb\xbf" + line + b"\n"
        return None

    def __repr__(self) -> str:
        return "<passwords>"

    def send(self, pipe: int) -> None:
        with memoryview(self.lines) as left:
            sent = 0
            while sent < len(left):
                sent += os.write(pipe, left[sent:])

    def forget(self) -> None:
        self.lines[:] = bytes(len(self.lines))


class Hidden:
    """A list of names on its way to standard input. No exception shows it, not even through the variables of its frames."""

    def __init__(self, data: bytes, blanks: Sequence[int] = ()) -> None:
        self.data = data
        # how many stood at the beginning of each line
        self.blanks = blanks

    def __repr__(self) -> str:
        return "<a list>"


class Told:
    """What a program says on standard output, none of it lost when an exception comes from outside, such as that of Ctrl+C.

    It is read straight into memory that is there already: what has come is in it, whether or not the next line of Python is reached.
    The end is where the zeros begin, which JSON does not have. A PDF does, but when one comes this way no file was made, and nothing has to be known
    after an exception."""

    def __init__(self) -> None:
        self._memory = bytearray(65536)
        self._pdf: Optional[bytes] = None

    def read(self, pipe: IO[bytes]) -> None:
        """Reads until nobody can write any more."""
        # not through the buffer of the pipe, where a part could stay
        raw = cast(io.FileIO, cast(io.BufferedReader, pipe).raw)
        while True:
            start = self._memory.find(0)
            if start < 0:
                self._memory.extend(bytes(65536))
                continue
            with memoryview(self._memory) as whole, whole[start:] as room:
                count = raw.readinto(room)
            if not count:
                return
            if self._memory.startswith(b"%PDF-"):
                self._pdf = bytes(self._memory[: start + count]) + raw.readall()
                return

    def text(self) -> bytes:
        return bytes(self._memory).partition(b"\0")[0] if self._pdf is None else self._pdf


class _Process(subprocess.Popen):  # type: ignore[type-arg]
    """Known to who starts it before it runs, so that an exception on the way leaves nothing that nobody can end."""

    def __init__(self, owner: "Running", arguments: List[str], **options: Any) -> None:
        owner.process = self
        super().__init__(arguments, **options)


class Running:
    """The program at work on one file. Its output is read as it comes; what it says on standard error is kept.

    `told` gets its whole output, also when it is ended."""

    process: "subprocess.Popen[bytes]"

    def __init__(self, arguments: Sequence[str], data: Optional[bytes], password: Optional[str], secret: Optional[Secret] = None, told: Optional[Told] = None, before: Sequence[Hidden] = ()) -> None:
        self._told = told
        sizes = [str(len(one.data)) for one in before] + ([] if data is None else [str(len(data))])
        if secret is not None and not secret.options:
            secret = None
        # it did not take all of its input
        self.cut = False
        try:
            _Process(
                self,
                # A pipe ends in the same way when all of the bytes were sent and when this process was ended in the middle. The program is
                # to know the difference: it must not take a part for the whole, and put that in the place of a file.
                [find_program(), *(["--stdin-bytes", ",".join(sizes)] if sizes else []), *arguments],
                stdin=subprocess.DEVNULL if not sizes and secret is None else subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=environment(password),
                creationflags=FLAGS,
            )
        except OSError as cause:
            # a time limit of the caller is one too
            self.stop()
            # Windows has a number of its own for it
            if cause.errno != errno.E2BIG and getattr(cause, "winerror", None) != 206:
                raise
            raise UsageError("the options, the password and the names of files are longer together than this computer allows for a program", "usage") from cause
        except BaseException:
            self.stop()
            raise
        try:
            self._begin(data, secret, before)
        except BaseException:
            # nobody has it yet who could end it
            self.stop()
            raise

    def _begin(self, data: Optional[bytes], secret: Optional[Secret], before: Sequence[Hidden]) -> None:
        assert self.process.stdout is not None and self.process.stderr is not None
        self.output: IO[bytes] = self.process.stdout
        self._errors: List[bytes] = []
        # a pipe that nobody reads would stop the program once it is full
        self._reader = threading.Thread(target=_drain, args=(self.process.stderr, self._errors), daemon=True)
        self._reader.start()
        if data is not None or secret is not None or before:
            assert self.process.stdin is not None
            # the program reads all of it before it writes anything
            try:
                if secret is not None:
                    secret.send(self.process.stdin.fileno())
                for one in before:
                    self.process.stdin.write(one.data)
                if data is not None:
                    self.process.stdin.write(data)
                self.process.stdin.close()
            except OSError as error:
                # Only a broken pipe, for which Windows has another number. A time limit of the caller is an `OSError` too: `TimeoutError`.
                if not isinstance(error, (BrokenPipeError, ConnectionResetError)) and error.errno != errno.EINVAL:
                    raise
                # it ended early, and says why; closing again would raise again
                self.cut = True
                try:
                    self.process.stdin.close()
                except OSError:
                    pass

    def finish(self) -> Tuple[bytes, bytes, int]:
        """The rest of the output, what was said on standard error, and the exit status."""
        if self._told is not None:
            self._told.read(self.output)
            rest = self._told.text()
        else:
            rest = self.output.read()
        self.output.close()
        self._reader.join()
        status = self.process.wait()
        errors = b"".join(self._errors)
        if status == 2 and re.search(rb"^pdfblood: error\[usage\]: unknown command ", errors, re.M):
            raise PdfbloodError("the pdfblood program is older than this package: install the package again, or look at PDFBLOOD_BINARY", "cannot_start")
        if self.cut and status in (0, 6):
            raise PdfbloodError("pdfblood did not take all of the bytes", "io_error")
        return rest, errors, status

    def stop(self) -> None:
        """Ends it, whatever it is doing. Safe to call twice, and after `finish`."""
        process = getattr(self, "process", None)
        if getattr(process, "pid", None) is None:
            return
        if self.process.poll() is None:
            self.process.kill()
        for pipe in (self.process.stdin, self.process.stdout):
            try:
                if pipe is None or pipe.closed:
                    continue
                # what it has said is wanted, and its second process may just be saying it
                if pipe is self.process.stdout and self._told is not None:
                    self._told.read(pipe)
                pipe.close()
            except OSError:
                # what was still to be written has nowhere to go
                pass
        # its second process sees within milliseconds that the first is gone; then the thread that reads its errors ends too
        self.process.wait()

    def __del__(self) -> None:
        # an exception can come between the start of the program and the line that keeps it
        process = getattr(self, "process", None)
        if getattr(process, "returncode", 0) is None:
            self.stop()


def _drain(pipe: IO[bytes], into: List[bytes]) -> None:
    with pipe:
        for part in iter(lambda: pipe.read(65536), b""):
            into.append(part)


def main() -> int:
    """`python -m pdfblood`: the command itself."""
    arguments = [find_program(), *sys.argv[1:]]
    env = dict(os.environ)
    # the commands it offers have to start it the same way
    env.setdefault("PDFBLOOD_COMMAND", "python3 -m pdfblood")
    if os.name != "nt":
        sys.stdout.flush()
        os.execve(arguments[0], arguments, env)
    return subprocess.call(arguments, env=env)
