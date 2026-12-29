"""Finds the pdfblood program of this package and runs it."""

from __future__ import annotations

import errno
import os
import subprocess
import sys
import threading
from typing import IO, Dict, Iterator, List, Optional, Sequence, Tuple

from ._messages import PdfbloodError, UsageError

NAME = "pdfblood.exe" if os.name == "nt" else "pdfblood"
# without it, a program without a console would show one for a moment
FLAGS: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# how long the second process may take to end after the first, in seconds, when what it says is wanted
TELLS_WITHIN = 10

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
    env = dict(os.environ)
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


class Running:
    """The program at work on one file. Its output is read as it comes; what it says on standard error is kept.

    With `told` its whole output is read into that list, whatever happens here meanwhile, also when it is ended."""

    def __init__(self, arguments: Sequence[str], data: Optional[bytes], password: Optional[str], secret: Optional[Secret] = None, told: Optional[List[bytes]] = None) -> None:
        self._told = told
        self._teller: Optional[threading.Thread] = None
        if secret is not None and not secret.options:
            secret = None
        try:
            self.process = subprocess.Popen(
                [find_program(), *arguments],
                stdin=subprocess.DEVNULL if data is None and secret is None else subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=environment(password),
                creationflags=FLAGS,
            )
        except OSError as cause:
            # Windows has a number of its own for it
            if cause.errno != errno.E2BIG and getattr(cause, "winerror", None) != 206:
                raise
            raise UsageError("the options, the password and the names of files are longer together than this computer allows for a program", "usage") from cause
        # it did not take all of its input
        self.cut = False
        try:
            self._begin(data, secret)
        except BaseException:
            # nobody has it yet who could end it
            self.stop()
            raise

    def _begin(self, data: Optional[bytes], secret: Optional[Secret]) -> None:
        assert self.process.stdout is not None and self.process.stderr is not None
        self.output: IO[bytes] = self.process.stdout
        self._errors: List[bytes] = []
        # a pipe that nobody reads would stop the program once it is full
        self._reader = threading.Thread(target=_drain, args=(self.process.stderr, self._errors), daemon=True)
        self._reader.start()
        if self._told is not None:
            teller = threading.Thread(target=_drain, args=(self.process.stdout, self._told), daemon=True)
            teller.start()
            self._teller = teller
        if data is not None or secret is not None:
            assert self.process.stdin is not None
            # the program reads all of it before it writes anything
            try:
                if secret is not None:
                    secret.send(self.process.stdin.fileno())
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
        if self._teller is not None and self._told is not None:
            self._teller.join()
            rest = b"".join(self._told)
        else:
            rest = self.output.read()
            self.output.close()
        self._reader.join()
        status = self.process.wait()
        if self.cut and status in (0, 6):
            raise PdfbloodError("pdfblood did not take all of the bytes", "io_error")
        return rest, b"".join(self._errors), status

    def stop(self) -> None:
        """Ends it, whatever it is doing. Safe to call twice, and after `finish`."""
        if self.process.poll() is None:
            self.process.kill()
        for pipe in (self.process.stdin, self.process.stdout if self._teller is None else None):
            try:
                if pipe is not None:
                    pipe.close()
            except OSError:
                # what was still to be written has nowhere to go
                pass
        # its second process sees within milliseconds that the first is gone; then the thread that reads its errors ends too
        self.process.wait()
        if self._teller is not None:
            self._teller.join(TELLS_WITHIN)

    def __del__(self) -> None:
        # an exception can come between the start of the program and the line that keeps it
        process = getattr(self, "process", None)
        if process is not None and process.returncode is None:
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
