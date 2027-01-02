"""New files from old ones: merge, split, rotate, select pages, take out images and the files inside, compress, encrypt, decrypt, read and fill forms; and from HTML.

Each function is one run of the program. A source is never changed. Without an output the result comes as bytes.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import tempfile
import time
import weakref
from typing import IO, Any, BinaryIO, Callable, Dict, Iterable, List, Literal, Mapping, Optional, Sequence, Tuple, Union, cast, overload

from ._document import MOST_RANGES, Source, read_source, spec_of
from ._messages import UNSAID, UNWRITTEN, Message, PdfbloodError, UsageError, cut_off, error_of_all, in_our_words, json_of, size_of, needs_answers, needs_mending, needs_review, raises_partial, refusal_of, parse, warn, without_figures
from ._program import Hidden, Running, Secret, Told
from ._types import AttachmentData, AttachmentFile, Compressed, CompressedData, CompressedFile, Form, ImageData, ImageFile, InvoicedData, InvoicedFile, InvoiceDraftData, InvoiceDraftFile, PartData, PartFile, PersonalData, RedactedData, RedactedFile, Redaction, DraftData, DraftFile, TaggedData, TaggedDraftData, TaggedDraftFile, TaggedFile, Tagging

StrPath = Union[str, "os.PathLike[str]"]
FileInside = Union[StrPath, Mapping[str, Any]]
"""A file that goes into a PDF: its path, or `{"data": b"...", "name": "items.csv"}` with `type` and `relation`, if you like, or `file` in the place of `data`."""
InvoiceXml = Union[StrPath, bytes, BinaryIO, Mapping[str, Any]]
"""The XML of an invoice: its path, its bytes or itself as a string, or a dict with `file` or `data` and `relation`."""
PageSpec = Union[int, str, Iterable[int]]
"""One page, numbers of pages from 1, or what the command takes, such as `"1-3,8-"`."""


def _pages(pages: PageSpec) -> str:
    if isinstance(pages, str):
        return pages
    numbers = [pages] if isinstance(pages, int) else list(pages)
    if not numbers:
        raise UsageError("pages takes the numbers of one or more pages, from 1", "bad_page_range")
    spec, held = spec_of(numbers)
    if len(held) != len(numbers):
        raise UsageError(f"more than {MOST_RANGES} separate ranges of pages in one call", "bad_page_range")
    return spec


class _Run:
    """One run: its sources as arguments, and a private folder, made when needed and gone afterwards."""

    def __init__(self, password: Optional[str]) -> None:
        self.password = password
        self.input: Optional[bytes] = None
        self.folder: Optional[str] = None
        self._remover: Optional[Any] = None
        # whether the warnings of a run that gave nothing are its reasons
        self.reasons = False
        self.secret: Optional[Secret] = None
        # gets what the program says on standard output, also when the call is interrupted
        self.told: Optional[Told] = None
        # lists that go through standard input before the file
        self.before: List[Hidden] = []
        # all that it said on standard error
        self.errors = b""
        self.status = 0

    def __enter__(self) -> "_Run":
        return self

    def __exit__(self, *_: object) -> None:
        if self.folder is not None and self._remover is not None:
            shutil.rmtree(self.folder, ignore_errors=True)
            self._remover.detach()

    def place(self, name: str) -> str:
        """A path in the folder, which nobody else can look into."""
        if self.folder is None:
            self.folder = tempfile.mkdtemp(prefix="pdfblood-")
            # when the removal is interrupted, it is done again later
            self._remover = weakref.finalize(self, shutil.rmtree, self.folder, True)
        return os.path.join(self.folder, name)

    def hold(self, data: bytes, name: str) -> str:
        path = self.place(name)
        with open(path, "wb") as file:
            file.write(data)
        return path

    def source(self, source: Source, number: int = 1) -> str:
        path, data, _ = read_source(source)
        if path is not None:
            return path
        assert data is not None
        # standard input can be named once; what comes after goes through a file
        if self.input is None:
            self.input = data
            return "-"
        return self.hold(data, f"bytes-{number}.pdf")

    def __call__(self, *arguments: str, lost: str = "error", each: Optional[Callable[[IO[bytes]], None]] = None) -> Tuple[bytes, List[Message]]:
        """`lost` is the kind of message with which the program says that something is missing. `each` takes the output as it comes."""
        running = Running(arguments, self.input, self.password, self.secret, self.told, self.before)
        try:
            if each is not None:
                each(running.output)
            out, errors, status = running.finish()
        except BaseException:
            _end(running)
            raise
        self.errors, self.status = errors, status
        messages = parse(errors, status, lost)
        if self.folder is not None:
            inside = self.folder + os.sep
            messages = [m._replace(text=m.text.replace(inside, "")) for m in messages]
        cut = cut_off(messages)
        if cut is not None:
            raise cut
        if any(m.kind == "error" and m.text.startswith(UNWRITTEN) for m in messages):
            # The caller makes exceptions of these warnings: then nothing takes the place of an older file when something is missing
            _tell([m for m in messages if not m.text.startswith(UNWRITTEN)], lost)
        # 6: something is missing, and the messages say what
        if status not in (0, 6) or not out and each is None:
            if arguments[0] in ("redact", "tag"):
                # why it made no file is said last; before that stands what it had found by then
                messages = [m for m in messages if m.kind == "error"][-1:]
            raise error_of_all(_with_reasons(messages) if self.reasons else messages, status)
        return out, messages


def _with_reasons(messages: List[Message]) -> List[Message]:
    """Why a page was refused, inside the error and not beside it."""
    reasons = "; ".join(m.text for m in messages if m.kind == "warning")
    if not reasons:
        return messages
    return [m._replace(text=m.text.replace("; nothing was written", f": {reasons}; nothing was written").replace("'--tagged'", "'tagged'")) if m.kind == "error" else m for m in messages]


def _end(running: Running) -> None:
    """Asks the program to end, so that it can take back what it has begun to write."""
    running.process.terminate()
    try:
        running.process.wait(5)
    except subprocess.TimeoutExpired:
        pass
    running.stop()


def _tell(messages: Iterable[Message], lost: str = "error", each_time: bool = False) -> None:
    for message in dict.fromkeys(messages):
        warn(message._replace(kind="error") if message.kind == lost else message, each_time)


def _write(run: _Run, arguments: Sequence[str], output: Optional[StrPath], overwrite: bool, lost: str = "error") -> Union[bytes, pathlib.Path]:
    """Runs a command that makes one PDF. `lost` is the kind of message with which it says that something is missing."""
    if output is None:
        out, messages = run(*arguments, "-o", "-", lost=lost)
        _tell(messages, lost)
        return out
    path = os.path.abspath(output)
    whole = ["--whole"] if arguments[0] in WHOLE and raises_partial() else []
    _, messages = run(*arguments, *whole, "-o", path, "--json", *(["--force"] if overwrite else []), lost=lost)
    _tell(messages, lost)
    return pathlib.Path(output)


# the commands that write nothing when something is missing, if they are asked to
WHOLE = ("compress", "encrypt", "decrypt", "from-html")


def _folder(directory: StrPath) -> str:
    return os.path.abspath(directory)


@overload
def merge(sources: Iterable[Union[Source, Tuple[Source, PageSpec]]], output: None = None, *, password: Optional[str] = None, overwrite: bool = False) -> bytes: ...


@overload
def merge(sources: Iterable[Union[Source, Tuple[Source, PageSpec]]], output: StrPath, *, password: Optional[str] = None, overwrite: bool = False) -> pathlib.Path: ...


def merge(sources: Iterable[Union[Source, Tuple[Source, PageSpec]]], output: Optional[StrPath] = None, *, password: Optional[str] = None, overwrite: bool = False) -> Union[bytes, pathlib.Path]:
    """One PDF of several. A source is a path, bytes or a file object, or a pair of one and its pages: `("a.pdf", "2-9")`."""
    if isinstance(sources, (str, bytes, bytearray, memoryview, os.PathLike)) or hasattr(sources, "read"):
        raise TypeError("merge takes a list of files")
    with _Run(password) as run:
        arguments = ["merge"]
        for number, one in enumerate(sources, 1):
            source, pages = one if isinstance(one, tuple) else (one, None)
            arguments.append(run.source(source, number))
            if pages is not None:
                arguments += ["--pages", _pages(pages)]
        return _write(run, arguments, output, overwrite)


@overload
def rotate(source: Source, by: int, output: None = None, *, pages: Optional[PageSpec] = None, password: Optional[str] = None, overwrite: bool = False) -> bytes: ...


@overload
def rotate(source: Source, by: int, output: StrPath, *, pages: Optional[PageSpec] = None, password: Optional[str] = None, overwrite: bool = False) -> pathlib.Path: ...


def rotate(source: Source, by: int, output: Optional[StrPath] = None, *, pages: Optional[PageSpec] = None, password: Optional[str] = None, overwrite: bool = False) -> Union[bytes, pathlib.Path]:
    """Turns pages clockwise by 90, 180 or 270 degrees, on top of the turn they have: all of them, or `pages`."""
    with _Run(password) as run:
        arguments = ["rotate", run.source(source), "--by", str(by)]
        if pages is not None:
            arguments += ["--pages", _pages(pages)]
        return _write(run, arguments, output, overwrite)


@overload
def select_pages(source: Source, output: None = None, *, keep: Optional[PageSpec] = None, drop: Optional[PageSpec] = None, password: Optional[str] = None, overwrite: bool = False) -> bytes: ...


@overload
def select_pages(source: Source, output: StrPath, *, keep: Optional[PageSpec] = None, drop: Optional[PageSpec] = None, password: Optional[str] = None, overwrite: bool = False) -> pathlib.Path: ...


def select_pages(
    source: Source, output: Optional[StrPath] = None, *, keep: Optional[PageSpec] = None, drop: Optional[PageSpec] = None, password: Optional[str] = None, overwrite: bool = False
) -> Union[bytes, pathlib.Path]:
    """A PDF with the pages of `keep`, in that order, or with all but those of `drop`."""
    if (keep is None) == (drop is None):
        raise UsageError("select_pages takes one of keep and drop", "usage")
    chosen = ["--keep", _pages(keep)] if keep is not None else ["--drop", _pages(cast(PageSpec, drop))]
    with _Run(password) as run:
        return _write(run, ["pages", run.source(source), *chosen], output, overwrite)


@overload
def split(
    source: Source, directory: None = None, *, every: Optional[int] = None, ranges: Optional[Iterable[Union[str, Tuple[int, int]]]] = None, bookmarks: bool = False,
    pages: Optional[PageSpec] = None, password: Optional[str] = None, overwrite: bool = False,
) -> List[PartData]: ...  # fmt: skip


@overload
def split(
    source: Source, directory: StrPath, *, every: Optional[int] = None, ranges: Optional[Iterable[Union[str, Tuple[int, int]]]] = None, bookmarks: bool = False,
    pages: Optional[PageSpec] = None, password: Optional[str] = None, overwrite: bool = False,
) -> List[PartFile]: ...  # fmt: skip


def split(
    source: Source,
    directory: Optional[StrPath] = None,
    *,
    every: Optional[int] = None,
    ranges: Optional[Iterable[Union[str, Tuple[int, int]]]] = None,
    bookmarks: bool = False,
    pages: Optional[PageSpec] = None,
    password: Optional[str] = None,
    overwrite: bool = False,
) -> Union[List[PartData], List[PartFile]]:
    """One PDF for each page, for `every` so many pages, for each of `ranges` (`["1-3", (4, 9)]`), or for each bookmark at the
    top. With a directory each part has the path of its file in `output`; without one its bytes are in `data`."""
    arguments: List[str] = []
    if every is not None:
        arguments += ["--every", str(every)]
    if ranges is not None:
        items = [ranges] if isinstance(ranges, str) else ranges
        arguments += ["--ranges", ",".join(one if isinstance(one, str) else f"{one[0]}-{one[1]}" for one in items)]
    if bookmarks:
        arguments.append("--bookmarks")
    if pages is not None:
        arguments += ["--pages", _pages(pages)]
    with _Run(password) as run:
        into = run.place("parts") if directory is None else _folder(directory)
        out, messages = run("split", run.source(source), *arguments, "-o", into, "--json", *(["--force"] if overwrite else []))
        parts = cast(List[Dict[str, Any]], json_of(out)["files"])
        _results(parts, "output", into, directory)
    _tell(messages)
    return cast(Union[List[PartData], List[PartFile]], parts)


@overload
def extract_images(source: Source, directory: None = None, *, pages: Optional[PageSpec] = None, min_size: Union[int, Tuple[int, int], None] = None, password: Optional[str] = None, overwrite: bool = False) -> List[ImageData]: ...


@overload
def extract_images(source: Source, directory: StrPath, *, pages: Optional[PageSpec] = None, min_size: Union[int, Tuple[int, int], None] = None, password: Optional[str] = None, overwrite: bool = False) -> List[ImageFile]: ...


def extract_images(
    source: Source,
    directory: Optional[StrPath] = None,
    *,
    pages: Optional[PageSpec] = None,
    min_size: Union[int, Tuple[int, int], None] = None,
    password: Optional[str] = None,
    overwrite: bool = False,
) -> Union[List[ImageData], List[ImageFile]]:
    """The pictures that the pages draw, each once, as PNG, JPEG or JPEG 2000. With a directory each has the path of its file in
    `path`; without one its bytes are in `data`. Either is None for a picture that could not be read: `error` says why."""
    arguments: List[str] = []
    if pages is not None:
        arguments += ["--pages", _pages(pages)]
    if min_size is not None:
        arguments += ["--min-size", str(min_size) if isinstance(min_size, int) else f"{min_size[0]}x{min_size[1]}"]
    with _Run(password) as run:
        into = run.place("images") if directory is None else _folder(directory)
        out, messages = run("images", run.source(source), *arguments, "-o", into, "--json", *(["--force"] if overwrite else []))
        images = cast(List[Dict[str, Any]], json_of(out)["images"])
        _results(images, "path", into, directory)
    _tell(messages)
    return cast(Union[List[ImageData], List[ImageFile]], images)


@overload
def attachments(source: Source, directory: None = None, *, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False) -> List[AttachmentData]: ...


@overload
def attachments(source: Source, directory: StrPath, *, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False) -> List[AttachmentFile]: ...


def attachments(
    source: Source, directory: Optional[StrPath] = None, *, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False
) -> Union[List[AttachmentData], List[AttachmentFile]]:
    """The files inside a PDF, such as the XML of an electronic invoice, with their bytes in `data`. Nothing is opened or run, and nothing is written to a disk.

    `name` is what whoever made the PDF wrote, and can be `../../x`: never write to it. `file_name` is a name for outside that is made of it, without a folder. With a
    directory the files are written into it under these names, and `path` says where.

    A small PDF can hold gigabytes. `max_memory`, such as `"512M"`, is the most that reading it may take, and the most that the files may have together."""
    found: List[Dict[str, Any]] = []
    most = [] if max_memory is None else ["--max-memory", str(max_memory)]
    limit = size_of(max_memory)
    # why it breaks off is said at its end, and `run` raises that
    broken = False

    def take(output: IO[bytes]) -> None:
        nonlocal broken
        # each as a line that says what it is, and its bytes behind it
        size = 0
        for line in iter(output.readline, b""):
            broken = not (line.startswith(b"{") and line.endswith(b"}\n"))
            if broken:
                return
            one = json_of(line)
            size += one["bytes"]
            if limit is not None and size > limit:
                raise PdfbloodError(f"the files inside take more than {limit >> 20} MB (max_memory allows more, and a directory needs none)", "limit_exceeded")
            data = output.read(one["bytes"])
            broken = len(data) < one["bytes"]
            if broken:
                return
            del one["path"]
            one["data"] = data if one["whole"] or data else None
            found.append(one)

    with _Run(password) as run:
        if directory is None:
            _, messages = run("attachments", run.source(source), *most, "-o", "-", "--json", each=take)
            if broken:
                raise PdfbloodError("what pdfblood gave is not whole")
        else:
            into = _folder(directory)
            out, messages = run("attachments", run.source(source), *most, "-o", into, "--json", *(["--force"] if overwrite else []))
            found = cast(List[Dict[str, Any]], json_of(out)["attachments"])
            _results(found, "path", into, directory)
    _tell(messages)
    return cast(Union[List[AttachmentData], List[AttachmentFile]], found)


def _anew(
    command: str, source: Source, output: Optional[StrPath], overwrite: bool, secret: Secret, arguments: Sequence[str], reports: bool = False,
    lists: Sequence[Tuple[str, Hidden]] = (), password: Optional[str] = None, draft: bool = False, draft_output: Optional[StrPath] = None,
    prepare: Optional[Callable[[_Run], None]] = None,
) -> Any:  # fmt: skip
    """compress, encrypt or decrypt: the path of the new file or its bytes, or with `reports` what the program tells, with these in it.
    When the call does not end well, whatever the reason, there is no new file where there was none before. So all is done in here, and who calls this only returns
    what it gives: an exception from outside, such as that of Ctrl+C, can come between any two calls."""
    told = Told()
    path = None if output is None else os.path.abspath(output)
    aside = None if draft_output is None else os.path.abspath(draft_output)
    report: Dict[str, Any] = {}
    try:
        if secret.problem is not None:
            raise secret.problem
        if path is not None and os.path.isdir(path):
            # the command would make a file of its own name in there
            raise UsageError(f"the output takes the name of a file; {output!s} is a directory", "usage")
        with _Run(password) as run:
            run.secret = secret
            run.before = [one for _, one in lists]
            if prepare is not None:
                # it puts more into the arguments
                prepare(run)
            words = [command, run.source(source), *(word for option, _ in lists for word in (option, "-")), *secret.options, *arguments, "--json"]
            if "--dry-run" not in words:
                words += ["-o", "-" if path is None else path]
                if path is not None and command in WHOLE and raises_partial():
                    words.append("--whole")
                if aside is not None:
                    words += ["--draft", aside]
                elif command in ("redact", "tag", "from-html") and path is not None:
                    # what a person has to look at first never comes to where the finished file was to be
                    words += ["--draft", "-"]
            run.told = told if path is not None or aside is not None else None
            out, messages = run(*words, *(["--force"] if overwrite else []), lost="warning" if command == "from-html" else "error")
            # a PDF takes standard output for itself, and what the program tells is a line beside its messages
            data = None if out.startswith(b"{") else out
            report = json_of(out if data is None else next((line for line in reversed(run.errors.split(b"\n")) if line.startswith(b"{")), b""))
        if command == "redact":
            _explain(report, messages, run.status, lists)
            if report["needs_review"] and "--dry-run" not in words and not draft and aside is None:
                problem = needs_review(report, path is not None and os.path.lexists(path))
                del data, out, report
                report = {}
                raise problem
        if command == "tag":
            # that a checker refuses it is told by the status too, and is no reason for a person to look
            messages = [m for m in messages if m.text != UNSAID]
            report = _tagging(report)
            if report["needs_review"] and "--dry-run" not in words and not draft and aside is None:
                problem = needs_answers(report, path is not None and os.path.lexists(path))
                del data, out, report
                report = {}
                raise problem
            if report["refused"] and "--dry-run" not in words:
                # the file is there, so whoever does not look at the result has to hear of it
                messages.append(Message("warning", "", refusal_of(report["refused"])))
        if command == "from-html":
            report = _invoiced(report)
            if report["needs_review"] and not draft and aside is None:
                problem = needs_mending(report, path is not None and os.path.lexists(path))
                del data, out, report
                report = {}
                raise problem
            # Nothing of the page is missing: it is that the two say different things. What they say is in `look`, and in no warning, for that can come into a log
            plain = {one["text"]: without_figures(one) for one in report["look"]}
            messages = [m._replace(text=plain[m.text]) if m.text in plain else m._replace(kind="error" if m.kind == "warning" else m.kind) for m in messages]
        _tell(messages, each_time=command in ("redact", "tag", "from-html"))
        result: Any = data if output is None else pathlib.Path(output)
        if reports:
            drafted = report.get("needs_review", False)
            for name in ("input", "output", "output_mark", "replaced", "draft"):
                report.pop(name, None)
            if "--dry-run" in words and command == "tag":
                pass
            elif "--dry-run" in words:
                # only the finished file is searched, so without one nobody knows whether something would be left
                report.pop("needs_review", None)
            elif drafted:
                report["draft" if draft_output is None else "draft_output"] = data if draft_output is None else pathlib.Path(draft_output)
            else:
                report["data" if output is None else "output"] = result
            result = report
        secret.forget()
        return result
    except BaseException:
        try:
            for one in (path, aside):
                if one is not None:
                    _take_back(one, told.text())
        finally:
            secret.forget()
        raise


def _explain(report: Dict[str, Any], messages: Sequence[Message], status: int, lists: Sequence[Tuple[str, Hidden]]) -> None:
    """What `redact` tells, in the words and places of this package: whether a person has to look, at what, and which texts are nowhere."""
    errors = [m for m in messages if m.kind == "error"]
    # the status is the judge, whatever is explained
    report["needs_review"] = status != 0 or bool(errors)
    report["notes"] = [in_our_words(one) for one in report["notes"]]
    for one in report["look"]:
        one["text"] = in_our_words(one["text"])
        for word in one.get("words", ()):
            blanks = lists[0][1].blanks[word["text"] - 1 : word["text"]]
            word["from"], word["to"] = word["from"] + sum(blanks), word["to"] + sum(blanks)
    # what the program said and has no entry for: no review without its reason
    named = {one["text"] for one in report["look"]}
    report["look"] += [{"why": "other", "kind": "error", "code": m.code or None, "page": None, "in": "file", "text": m.text} for m in errors if m.text not in named]
    given = any(option == "--text-file" for option, _ in lists)
    nowhere = [one for one in report["look"] if one["why"] == "missing" and not (given and "that pii was given" in one["text"])]
    # of a text with several names one can be missing by itself, and then the text is there
    report["not_found"] = sorted({number for one in nowhere if "names" not in one for number in one.get("texts", ())})


def _is_made(path: str, report: Dict[str, Any]) -> bool:
    """Whether a file is the one that the program made, by what it told of it: another one can stand there by now."""
    found = os.lstat(path)
    number, time_ns = map(int, report["output_mark"].split("-"))
    # some file systems have longer numbers, and some places know the time in milliseconds only
    return stat.S_ISREG(found.st_mode) and found.st_size == report["bytes"] and found.st_ino & (1 << 64) - 1 == number and found.st_mtime_ns // 1_000_000 == time_ns // 1_000_000


def _take_back(path: str, told: bytes) -> None:
    """Removes the new file of a call that did not end well, if the program has said that there is one: a whole line. One that took the
    place of an older file stays: a whole file is better than none."""
    # a draft that comes back as bytes is no report
    if not told.startswith(b"{") or not told.endswith(b"\n"):
        return
    report = json.loads(told)
    if report.get("replaced") or "output_mark" not in report:
        return
    # Between a look and a removal another file could come to stand there. So it loses its name first, and is looked at again.
    spare = os.path.join(os.path.dirname(path), f".pdfblood-{os.getpid()}-{time.time_ns()}.tmp")
    moved = False
    for tries in range(1, 11):
        try:
            if not moved:
                if not _is_made(path, report):
                    return
                os.rename(path, spare)
                moved = True
            if not _is_made(spare, report):
                # it is that of somebody else, and goes back, but not over one that is newer still
                try:
                    os.link(spare, path)
                except FileExistsError:
                    pass
                except OSError:
                    # a file system without links
                    with open(spare, "rb") as old, open(path, "xb") as new:
                        shutil.copyfileobj(old, new)
            os.unlink(spare)
            return
        except FileNotFoundError:
            return
        except OSError as error:
            # Windows does not move or remove what another program looks into
            if tries == 10:
                warn(Message("error", "io_error", f"the new file '{path}' could not be removed ({error.strerror})"))
            time.sleep(0.01 * tries)


@overload
def compress(
    source: Source, output: None = None, *, for_: Optional[str] = None, max_size: Union[int, str, None] = None, dry_run: Literal[False] = False,
    decrypt: bool = False, break_signatures: bool = False, password: Optional[str] = None, overwrite: bool = False,
) -> CompressedData: ...  # fmt: skip


@overload
def compress(
    source: Source, output: StrPath, *, for_: Optional[str] = None, max_size: Union[int, str, None] = None, dry_run: Literal[False] = False,
    decrypt: bool = False, break_signatures: bool = False, password: Optional[str] = None, overwrite: bool = False,
) -> CompressedFile: ...  # fmt: skip


@overload
def compress(
    source: Source, output: None = None, *, for_: Optional[str] = None, max_size: Union[int, str, None] = None, dry_run: Literal[True],
    decrypt: bool = False, break_signatures: bool = False, password: Optional[str] = None, overwrite: bool = False,
) -> Compressed: ...  # fmt: skip


def compress(
    source: Source,
    output: Optional[StrPath] = None,
    *,
    for_: Optional[str] = None,
    max_size: Union[int, str, None] = None,
    dry_run: bool = False,
    decrypt: bool = False,
    break_signatures: bool = False,
    password: Optional[str] = None,
    overwrite: bool = False,
) -> Union[Compressed, CompressedData, CompressedFile]:
    """A smaller PDF, never a larger one, and what was done. With an output its path is in `output`; without one the bytes are in
    `data`. `dry_run` writes nothing and tells what would come of it.

    Nothing that is seen or read is lost, unless `for_` lets pictures lose detail: `"screen"` keeps about 150 pixels an inch and
    `"print"` 300. `"archive"` changes no picture and packs everything as well as it can, which takes longer. `max_size` (`"5MB"`,
    `"800KB"` or bytes) looks for the best pictures with which the file is not larger; when it cannot be had safely the exception
    says how small the file gets.

    An encrypted file stays encrypted with the password that was given, unless `decrypt` says otherwise. `break_signatures` goes
    on with a signed file, whose signatures do not hold afterwards."""
    secret = Secret((password, "the password", "--password-file", False))
    del password
    if dry_run and output is not None:
        secret.problem = UsageError("dry_run writes nothing: leave out the output", "usage")
    if for_ == "archive" and max_size is not None:
        secret.problem = UsageError('for_="archive" changes no picture, so it cannot promise a size: leave out for_ or max_size', "usage")
    arguments: List[str] = []
    if for_ is not None:
        arguments += ["--for", str(for_)]
    if max_size is not None:
        arguments += ["--max-size", str(max_size)]
    if decrypt:
        arguments.append("--decrypt")
    if break_signatures:
        arguments.append("--break-signatures")
    if dry_run:
        arguments.append("--dry-run")
    report: Union[Compressed, CompressedData, CompressedFile] = _anew("compress", source, output, overwrite, secret, arguments, reports=True)
    return report


@overload
def encrypt(
    source: Source, output: None = None, *, password: str, owner_password: Optional[str] = None, allow: Union[str, Iterable[str], None] = None,
    break_signatures: bool = False, overwrite: bool = False,
) -> bytes: ...  # fmt: skip


@overload
def encrypt(
    source: Source, output: StrPath, *, password: str, owner_password: Optional[str] = None, allow: Union[str, Iterable[str], None] = None,
    break_signatures: bool = False, overwrite: bool = False,
) -> pathlib.Path: ...  # fmt: skip


def encrypt(
    source: Source,
    output: Optional[StrPath] = None,
    *,
    password: str,
    owner_password: Optional[str] = None,
    allow: Union[str, Iterable[str], None] = None,
    break_signatures: bool = False,
    overwrite: bool = False,
) -> Union[bytes, pathlib.Path]:
    """A PDF that opens only with `password`, encrypted with AES-256. Nobody gets in without it, so keep it.

    `allow` is what readers are asked to allow: `"all"`, `"none"`, or some of `["print", "copy", "change", "notes", "forms", "pages"]`.
    This is a request and no protection: who can open the file can do everything with it. `owner_password` is a second password, for
    who may change that. A file that needs a password already has to go through `decrypt` first."""
    secret = Secret((password if password is not None else "", "the password", "--password-file", True), (owner_password, "owner_password", "--owner-password-file", True))
    del password, owner_password
    arguments: List[str] = []
    if allow is not None:
        arguments += ["--allow", allow if isinstance(allow, str) else ",".join(allow) or "none"]
    if break_signatures:
        arguments.append("--break-signatures")
    made: Union[bytes, pathlib.Path] = _anew("encrypt", source, output, overwrite, secret, arguments)
    return made


@overload
def decrypt(source: Source, output: None = None, *, password: Optional[str] = None, break_signatures: bool = False, overwrite: bool = False) -> bytes: ...


@overload
def decrypt(source: Source, output: StrPath, *, password: Optional[str] = None, break_signatures: bool = False, overwrite: bool = False) -> pathlib.Path: ...


def decrypt(source: Source, output: Optional[StrPath] = None, *, password: Optional[str] = None, break_signatures: bool = False, overwrite: bool = False) -> Union[bytes, pathlib.Path]:
    """A PDF that opens without a password, of one whose password you have."""
    secret = Secret((password, "the password", "--password-file", False))
    del password
    made: Union[bytes, pathlib.Path] = _anew("decrypt", source, output, overwrite, secret, ["--break-signatures"] if break_signatures else [])
    return made


# ---- Personal data ----


# what the program takes for blanks at the ends of a line: `str.strip` leaves the mark for the order of bytes, and takes some signs that are none
BLANKS = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"


def _list_of(texts: Iterable[str]) -> Union[Hidden, Exception]:
    """Texts as the lines of a list, or what is wrong with them: no exception ever holds one, for they are what must not be seen. The program
    counts the characters of a line behind the blanks at its beginning, so how many these are goes with the list."""
    if isinstance(texts, (str, bytes, bytearray, memoryview, Mapping)):
        # of a mapping only the keys would be looked for
        return TypeError("texts is a list of strings")
    lines, blanks = [], []
    for number, text in enumerate([*texts]):
        if not isinstance(text, str):
            return TypeError(f"texts[{number}] is a string")
        if any("\ud800" <= one <= "\udfff" for one in text):
            return UsageError(f"texts[{number}] has half a letter", "usage")
        # what the program takes for the end of a line is a blank in a text
        line = "".join(" " if one in "\n\r\v\f\x85\u2028\u2029" else one for one in text)
        if not line.strip(BLANKS):
            # else the texts behind it would have other numbers in what is said
            return UsageError(f"texts[{number}] is empty", "usage")
        blanks.append(len(line) - len(line.lstrip(BLANKS)))
        lines.append(line.strip(BLANKS) + "\n")
    if not lines:
        return UsageError("texts is empty: there is nothing to look for", "usage")
    return Hidden("".join(lines).encode(), blanks)


def _wrong(**switches: Any) -> Optional[TypeError]:
    """What is wrong with values of the wrong kind that Python would take for true, such as "no"."""
    for name, value in switches.items():
        if not isinstance(value, bool):
            return TypeError(f"{name} is True or False")
    return None


def _search(profile: Optional[str], types: Union[str, Iterable[str], None], sure: Optional[str], unexplained: bool) -> List[str]:
    """The options that `pii` and `redact` share."""
    arguments: List[str] = []
    if profile is not None:
        arguments += ["--profile", profile]
    if types is not None:
        arguments += ["--types", types if isinstance(types, str) else ",".join(types)]
    if sure is not None:
        arguments += ["--sure", sure]
    if unexplained:
        arguments.append("--strict")
    return arguments


def pii(
    source: Source, *, texts: Optional[Iterable[str]] = None, profile: Optional[str] = None, types: Union[str, Iterable[str], None] = None, sure: Optional[str] = None,
    unexplained: bool = False, show: bool = False, pages: Optional[PageSpec] = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None,
) -> PersonalData:  # fmt: skip
    """Lists the personal data in a file, for a person who checks it: it misses things, and takes some for what they are not.

    `profile` is `"all"`, `"hipaa"` or `"court"`; the rules are made for papers of the United States in English. `texts` are names and other words
    to find as well, in all the forms in which papers write them. `types` takes only some, `sure` is the least that counts (`"low"`, `"medium"`
    or `"high"`), and `unexplained` takes everything of which nothing says that it is harmless. Values are half hidden unless you say `show`."""
    given = None if texts is None else _list_of(texts)
    del texts
    if isinstance(given, Exception):
        raise given
    problem = _wrong(unexplained=unexplained, show=show)
    if problem is not None:
        raise problem
    arguments = _search(profile, types, sure, unexplained)
    if show:
        arguments.append("--show")
    if pages is not None:
        arguments += ["--pages", _pages(pages)]
    if max_memory is not None:
        arguments += ["--max-memory", str(max_memory)]
    with _Run(password) as run:
        if given is not None:
            run.before = [given]
            arguments += ["--text-file", "-", "--no-heading"]
        out, messages = run("pii", run.source(source), *arguments, "--json")
    _tell(messages)
    return cast(PersonalData, json_of(out))


@overload
def redact(
    source: Source, output: None = None, *, texts: Optional[Iterable[str]] = None, finds: Optional[Mapping[str, Any]] = None, profile: Optional[str] = None,
    types: Union[str, Iterable[str], None] = None, sure: Optional[str] = None, unexplained: bool = False, everywhere: bool = False,
    areas: Iterable[Tuple[PageSpec, Sequence[float]]] = (), under_boxes: bool = False, mark: Optional[str] = None, keep_last: Optional[int] = None, keep_places: bool = False,
    dry_run: Literal[True], draft: Literal[False] = False, draft_output: None = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> Redaction: ...  # fmt: skip


@overload
def redact(
    source: Source, output: None = None, *, texts: Optional[Iterable[str]] = None, finds: Optional[Mapping[str, Any]] = None, profile: Optional[str] = None,
    types: Union[str, Iterable[str], None] = None, sure: Optional[str] = None, unexplained: bool = False, everywhere: bool = False,
    areas: Iterable[Tuple[PageSpec, Sequence[float]]] = (), under_boxes: bool = False, mark: Optional[str] = None, keep_last: Optional[int] = None, keep_places: bool = False,
    dry_run: Literal[False] = False, draft: Literal[False] = False, draft_output: None = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> RedactedData: ...  # fmt: skip


@overload
def redact(
    source: Source, output: StrPath, *, texts: Optional[Iterable[str]] = None, finds: Optional[Mapping[str, Any]] = None, profile: Optional[str] = None,
    types: Union[str, Iterable[str], None] = None, sure: Optional[str] = None, unexplained: bool = False, everywhere: bool = False,
    areas: Iterable[Tuple[PageSpec, Sequence[float]]] = (), under_boxes: bool = False, mark: Optional[str] = None, keep_last: Optional[int] = None, keep_places: bool = False,
    dry_run: Literal[False] = False, draft: Literal[False] = False, draft_output: None = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> RedactedFile: ...  # fmt: skip


@overload
def redact(
    source: Source, output: None = None, *, texts: Optional[Iterable[str]] = None, finds: Optional[Mapping[str, Any]] = None, profile: Optional[str] = None,
    types: Union[str, Iterable[str], None] = None, sure: Optional[str] = None, unexplained: bool = False, everywhere: bool = False,
    areas: Iterable[Tuple[PageSpec, Sequence[float]]] = (), under_boxes: bool = False, mark: Optional[str] = None, keep_last: Optional[int] = None, keep_places: bool = False,
    dry_run: Literal[False] = False, draft: bool, draft_output: None = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> Union[RedactedData, DraftData]: ...  # fmt: skip


@overload
def redact(
    source: Source, output: StrPath, *, texts: Optional[Iterable[str]] = None, finds: Optional[Mapping[str, Any]] = None, profile: Optional[str] = None,
    types: Union[str, Iterable[str], None] = None, sure: Optional[str] = None, unexplained: bool = False, everywhere: bool = False,
    areas: Iterable[Tuple[PageSpec, Sequence[float]]] = (), under_boxes: bool = False, mark: Optional[str] = None, keep_last: Optional[int] = None, keep_places: bool = False,
    dry_run: Literal[False] = False, draft: bool, draft_output: None = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> Union[RedactedFile, DraftData]: ...  # fmt: skip


@overload
def redact(
    source: Source, output: None = None, *, texts: Optional[Iterable[str]] = None, finds: Optional[Mapping[str, Any]] = None, profile: Optional[str] = None,
    types: Union[str, Iterable[str], None] = None, sure: Optional[str] = None, unexplained: bool = False, everywhere: bool = False,
    areas: Iterable[Tuple[PageSpec, Sequence[float]]] = (), under_boxes: bool = False, mark: Optional[str] = None, keep_last: Optional[int] = None, keep_places: bool = False,
    dry_run: Literal[False] = False, draft: Literal[False] = False, draft_output: StrPath, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> Union[RedactedData, DraftFile]: ...  # fmt: skip


@overload
def redact(
    source: Source, output: StrPath, *, texts: Optional[Iterable[str]] = None, finds: Optional[Mapping[str, Any]] = None, profile: Optional[str] = None,
    types: Union[str, Iterable[str], None] = None, sure: Optional[str] = None, unexplained: bool = False, everywhere: bool = False,
    areas: Iterable[Tuple[PageSpec, Sequence[float]]] = (), under_boxes: bool = False, mark: Optional[str] = None, keep_last: Optional[int] = None, keep_places: bool = False,
    dry_run: Literal[False] = False, draft: Literal[False] = False, draft_output: StrPath, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> Union[RedactedFile, DraftFile]: ...  # fmt: skip


def redact(
    source: Source,
    output: Optional[StrPath] = None,
    *,
    texts: Optional[Iterable[str]] = None,
    finds: Optional[Mapping[str, Any]] = None,
    profile: Optional[str] = None,
    types: Union[str, Iterable[str], None] = None,
    sure: Optional[str] = None,
    unexplained: bool = False,
    everywhere: bool = False,
    areas: Iterable[Tuple[PageSpec, Sequence[float]]] = (),
    under_boxes: bool = False,
    mark: Optional[str] = None,
    keep_last: Optional[int] = None,
    keep_places: bool = False,
    dry_run: bool = False,
    draft: bool = False,
    draft_output: Optional[StrPath] = None,
    password: Optional[str] = None,
    max_memory: Union[int, str, None] = None,
    overwrite: bool = False,
) -> Union[Redaction, RedactedData, RedactedFile, DraftData, DraftFile]:
    """A PDF without the texts, areas and personal data that are named: the text itself goes, not only its look. The new file is read again and
    searched before it is given back.

    When something may be left in it, and a person has to look first, there is no file: a `NeedsReviewError` says so, and its `look` says at what.
    Who wants the file all the same, for whoever looks, asks with `draft=True`, which gives its bytes as `draft`, or with `draft_output`, a path for
    drafts. Then `needs_review` is true in the result, and there is neither `data` nor `output`. `not_found` has the numbers of the texts that are nowhere.

    `texts` are names and other words, `finds` what `pii` gave for the same file or what you left of it, `areas` pairs of pages and a box in points
    from the upper left corner, `(1, (72, 90, 300, 110))`. `profile`, `types`, `sure` and `unexplained` are those of `pii`. `under_boxes` takes what lies
    under something opaque, and `everywhere` places where a value may mean something else. `mark` is `"black"`, `"label"` or a word."""
    secret = Secret()
    areas = [*areas]
    given = None if texts is None else _list_of(texts)
    listed = None
    nothing = isinstance(finds, Mapping) and not finds.get("findings")
    if finds is not None:
        try:
            listed = Hidden(json.dumps(finds).encode())
        except (TypeError, ValueError):
            secret.problem = TypeError("finds is what pii gave, or a part of it")
    del texts, finds
    lists: List[Tuple[str, Hidden]] = []
    if isinstance(given, Exception):
        secret.problem = given
    elif given is not None:
        lists.append(("--text-file", given))
    if listed is not None:
        lists.append(("--from", listed))
    if nothing and secret.problem is None and given is None and not (areas or under_boxes or profile or types or unexplained):
        secret.problem = UsageError("finds has no findings, so there is nothing to remove: the paper would come out as it is", "usage")
    secret.problem = secret.problem or _wrong(
        unexplained=unexplained, everywhere=everywhere, under_boxes=under_boxes, keep_places=keep_places, dry_run=dry_run, draft=draft, overwrite=overwrite
    )
    if dry_run and output is not None:
        secret.problem = UsageError("dry_run writes nothing: leave out the output", "usage")
    if dry_run and (draft or draft_output is not None):
        secret.problem = UsageError("dry_run writes nothing: leave out draft and draft_output", "usage")
    if draft and draft_output is not None:
        secret.problem = UsageError("draft gives the bytes back, and draft_output writes them: take one of them", "usage")
    arguments = _search(profile, types, sure, unexplained)
    if given is not None:
        # a list in a file can begin with what its columns hold; one of Python never does
        arguments.append("--no-heading")
    for pages, box in areas:
        if len(box) != 4:
            secret.problem = UsageError("the box of an area is (x0, top, x1, bottom)", "usage")
        arguments += ["--area", f"{_pages(pages)}:{','.join(map(str, box))}"]
    for option, wanted in (("--everywhere", everywhere), ("--under-boxes", under_boxes), ("--keep-places", keep_places), ("--dry-run", dry_run)):
        if wanted:
            arguments.append(option)
    if mark is not None:
        arguments += ["--mark", mark]
    if keep_last is not None:
        arguments += ["--keep-last", str(keep_last)]
    if max_memory is not None:
        arguments += ["--max-memory", str(max_memory)]
    result: Union[Redaction, RedactedData, RedactedFile, DraftData, DraftFile] = _anew(
        "redact", source, output, overwrite, secret, arguments, reports=True, lists=lists, password=password, draft=draft, draft_output=draft_output
    )
    return result


@overload
def tag(
    source: Source, output: None = None, *, lang: Optional[str] = None, title: Optional[str] = None, alt: Optional[Mapping[int, str]] = None, accept: Optional[Iterable[str]] = (),
    input_sum: Optional[str] = None, replace: bool = False, break_signatures: bool = False,
    dry_run: Literal[True], draft: Literal[False] = False, draft_output: None = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> Tagging: ...  # fmt: skip


@overload
def tag(
    source: Source, output: None = None, *, lang: Optional[str] = None, title: Optional[str] = None, alt: Optional[Mapping[int, str]] = None, accept: Optional[Iterable[str]] = (),
    input_sum: Optional[str] = None, replace: bool = False, break_signatures: bool = False,
    dry_run: Literal[False] = False, draft: Literal[False] = False, draft_output: None = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> TaggedData: ...  # fmt: skip


@overload
def tag(
    source: Source, output: StrPath, *, lang: Optional[str] = None, title: Optional[str] = None, alt: Optional[Mapping[int, str]] = None, accept: Optional[Iterable[str]] = (),
    input_sum: Optional[str] = None, replace: bool = False, break_signatures: bool = False,
    dry_run: Literal[False] = False, draft: Literal[False] = False, draft_output: None = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> TaggedFile: ...  # fmt: skip


@overload
def tag(
    source: Source, output: None = None, *, lang: Optional[str] = None, title: Optional[str] = None, alt: Optional[Mapping[int, str]] = None, accept: Optional[Iterable[str]] = (),
    input_sum: Optional[str] = None, replace: bool = False, break_signatures: bool = False,
    dry_run: Literal[False] = False, draft: bool, draft_output: None = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> Union[TaggedData, TaggedDraftData]: ...  # fmt: skip


@overload
def tag(
    source: Source, output: StrPath, *, lang: Optional[str] = None, title: Optional[str] = None, alt: Optional[Mapping[int, str]] = None, accept: Optional[Iterable[str]] = (),
    input_sum: Optional[str] = None, replace: bool = False, break_signatures: bool = False,
    dry_run: Literal[False] = False, draft: bool, draft_output: None = None, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> Union[TaggedFile, TaggedDraftData]: ...  # fmt: skip


@overload
def tag(
    source: Source, output: None = None, *, lang: Optional[str] = None, title: Optional[str] = None, alt: Optional[Mapping[int, str]] = None, accept: Optional[Iterable[str]] = (),
    input_sum: Optional[str] = None, replace: bool = False, break_signatures: bool = False,
    dry_run: Literal[False] = False, draft: Literal[False] = False, draft_output: StrPath, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> Union[TaggedData, TaggedDraftFile]: ...  # fmt: skip


@overload
def tag(
    source: Source, output: StrPath, *, lang: Optional[str] = None, title: Optional[str] = None, alt: Optional[Mapping[int, str]] = None, accept: Optional[Iterable[str]] = (),
    input_sum: Optional[str] = None, replace: bool = False, break_signatures: bool = False,
    dry_run: Literal[False] = False, draft: Literal[False] = False, draft_output: StrPath, password: Optional[str] = None, max_memory: Union[int, str, None] = None, overwrite: bool = False,
) -> Union[TaggedFile, TaggedDraftFile]: ...  # fmt: skip


def tag(
    source: Source,
    output: Optional[StrPath] = None,
    *,
    lang: Optional[str] = None,
    title: Optional[str] = None,
    alt: Optional[Mapping[int, str]] = None,
    accept: Optional[Iterable[str]] = (),
    input_sum: Optional[str] = None,
    replace: bool = False,
    break_signatures: bool = False,
    dry_run: bool = False,
    draft: bool = False,
    draft_output: Optional[StrPath] = None,
    password: Optional[str] = None,
    max_memory: Union[int, str, None] = None,
    overwrite: bool = False,
) -> Union[Tagging, TaggedData, TaggedFile, TaggedDraftData, TaggedDraftFile]:
    """Puts tags into a PDF that has none, so that a screen reader finds headings, lists, tables and the order. It does not make a PDF accessible: listen to it,
    and compare it with the original.

    While a question is open or a doubt not accepted there is no file: a `NeedsReviewError` says so, and its `look` has what it is. `draft=True` or `draft_output`
    give the file all the same, as with `redact`. `dry_run` writes nothing, does not fail, and gives the questions.

    A file that only a checker for PDF/UA refuses is given back, since no answer mends that: then `checker` is `"refused"`, `refused` says what and on which pages,
    and there is a warning.

    `lang` is such as `"en"` or `"pt-BR"`. `alt` has what is read out for a picture, a field or a note, by the numbers in `look`; an empty text says that a picture is
    only decoration. `accept` names the doubts that somebody has looked at in this file. With `input_sum`, that of the result with the questions, no answer is
    taken for another file. `replace` takes out tags that are there already and makes new ones; else such a file is copied, or the exception says what is wrong
    with them."""
    secret = Secret()
    secret.problem = _wrong(replace=replace, break_signatures=break_signatures, dry_run=dry_run, draft=draft, overwrite=overwrite)
    if dry_run and (output is not None or draft or draft_output is not None):
        secret.problem = UsageError("dry_run writes nothing: leave out the output, draft and draft_output", "usage")
    if draft and draft_output is not None:
        secret.problem = UsageError("draft gives the bytes back, and draft_output writes them: take one of them", "usage")
    kinds = [] if accept is None or isinstance(accept, str) or not isinstance(accept, Iterable) else [*accept]
    if accept is not None and (isinstance(accept, str) or not isinstance(accept, Iterable)) or not all(isinstance(one, str) for one in kinds):
        secret.problem = TypeError("accept is a list of strings")
    if alt is not None and not isinstance(alt, Mapping):
        alt, secret.problem = None, TypeError("alt is a dict with a text for each number, such as {1: 'The harbour'}")
    answers: Dict[str, Any] = {"input_sum": input_sum, "alt": {}, "accept": kinds}
    for name, value in (("lang", lang), ("title", title), ("input_sum", input_sum)):
        if value is not None and not isinstance(value, str):
            secret.problem = TypeError(f"{name} is a string")
        elif value is not None:
            answers[name] = value
    for number, words in (alt or {}).items():
        if isinstance(number, bool) or not isinstance(number, int) or not 0 < number < 1_000_000_000:
            secret.problem = UsageError("alt has its texts by the numbers of the questions, from 1", "usage")
        elif not isinstance(words, str):
            secret.problem = TypeError(f"alt[{number}] is a string; an empty one says that it is only decoration")
        else:
            answers["alt"][str(number)] = words
    lists: List[Tuple[str, Hidden]] = []
    if kinds or alt or lang is not None or title is not None:
        try:
            lists.append(("--answers", Hidden(json.dumps(answers, ensure_ascii=False, default=str).encode())))
        except UnicodeEncodeError:
            secret.problem = secret.problem or UsageError("an answer has half a letter", "usage")
    arguments = [option for option, wanted in (("--replace", replace), ("--break-signatures", break_signatures), ("--dry-run", dry_run)) if wanted]
    if max_memory is not None:
        arguments += ["--max-memory", str(max_memory)]
    result: Union[Tagging, TaggedData, TaggedFile, TaggedDraftData, TaggedDraftFile] = _anew(
        "tag", source, output, overwrite, secret, arguments, reports=True, lists=lists, password=password, draft=draft, draft_output=draft_output
    )
    return result


def _tagging(made: Dict[str, Any]) -> Dict[str, Any]:
    """What `tag` tells, with all its keys in any case."""
    # whether a person has to look only the program says, for it has put the file to its place by that
    report = {
        "needs_review": made["needs_review"], "checker": made.get("checker"), "refused": made.get("refused", []), "look": made["look"],
        "pages": made["pages"], "input_sum": made.get("input_sum"), "title": made["title"], "title_from": made.get("title_from"), "lang": made["lang"],
        "lang_from": made.get("lang_from"), "tags": made["tags"], "copied": made.get("tagged", False), "taken": made.get("taken", []), "left_out": made.get("left_out", []),
        "borders": made.get("borders", {"in_line": 0, "line_end": 0, "pages": []}), "doubts": made.get("doubts", []), "accepted": made.get("accepted", []),
        "texts_lost": made.get("texts_lost", 0), "descriptions_kept": made.get("descriptions_kept", 0), "descriptions_lost": made.get("descriptions_lost", 0),
        "notes": [in_our_words(one) for one in made["notes"]],
    }  # fmt: skip
    # those of the file that was made
    report.update({name: made[name] for name in ("bytes", "encrypted", "input", "output", "output_mark", "replaced", "draft") if name in made})
    return report


def _invoiced(made: Dict[str, Any]) -> Dict[str, Any]:
    """What `from-html` tells of a PDF with an invoice. What the XML does not have is nothing, and no empty text."""
    told = made["invoice"]
    made["invoice"] = {**told, **{name: told[name] or None for name in ("number", "date", "currency")}, "broken": [{**one, "line": one["line"] or None} for one in told["broken"]]}
    made["look"] = [{**one, "text": in_our_words(one["text"])} for one in made["look"]]
    made["notes"] = [in_our_words(one) for one in made["notes"]]
    return made


def _results(found: List[Dict[str, Any]], key: str, into: str, directory: Optional[StrPath]) -> None:
    """The files as the caller named their directory, or what is in them."""
    for one in found:
        path = one.pop(key)
        if path is not None:
            # in the JSON, odd characters of the caller's own directory are written as escapes
            path = os.path.join(into, os.path.basename(path))
        if directory is None:
            one["data"] = None if path is None else pathlib.Path(path).read_bytes()
        else:
            one[key] = None if path is None else pathlib.Path(directory, os.path.basename(path))


def read_form(source: Source, *, password: Optional[str] = None) -> Form:
    """The fields of a form with their values and what they take."""
    with _Run(password) as run:
        out, messages = run("form", run.source(source), "--json")
    _tell(messages)
    return cast(Form, json_of(out))


@overload
def fill_form(
    source: Source, values: Optional[Mapping[str, object]] = None, output: None = None, *, font: Optional[StrPath] = None, flatten: bool = False,
    password: Optional[str] = None, overwrite: bool = False,
) -> bytes: ...  # fmt: skip


@overload
def fill_form(
    source: Source, values: Optional[Mapping[str, object]], output: StrPath, *, font: Optional[StrPath] = None, flatten: bool = False,
    password: Optional[str] = None, overwrite: bool = False,
) -> pathlib.Path: ...  # fmt: skip


def fill_form(
    source: Source,
    values: Optional[Mapping[str, object]] = None,
    output: Optional[StrPath] = None,
    *,
    font: Optional[StrPath] = None,
    flatten: bool = False,
    password: Optional[str] = None,
    overwrite: bool = False,
) -> Union[bytes, pathlib.Path]:
    """Fills the fields of a form: `{"name": "Ada", "agree": True, "days": ["Mon", "Wed"]}`, or what `read_form` gave, with other
    values in it. All values are accepted or nothing is written. `font` is a TrueType file for letters that the form's fonts do
    not have. `flatten` makes the fields part of the page; it needs no values."""
    arguments: List[str] = []
    if flatten:
        arguments.append("--flatten")
    if font is not None:
        arguments += ["--font", os.path.abspath(font)]
    with _Run(password) as run:
        file = run.source(source)
        if values is not None:
            # not as arguments, which every user of the computer can read
            data = json.dumps(values).encode()
            if run.input is None:
                run.input = data
                arguments += ["--fill", "-"]
            else:
                arguments += ["--fill", run.hold(data, "values.json")]
        return _write(run, ["form", file, *arguments], output, overwrite)


@overload
def from_html(
    source: Source, output: None = None, *, paper: Optional[str] = None, landscape: bool = False, margin: Optional[str] = None,
    scale: Optional[float] = None, header: Optional[str] = None, footer: Optional[str] = None, tagged: bool = False, pdf_ua: bool = False, pdf_a: Optional[str] = None,
    attach: Optional[Iterable[FileInside]] = (), invoice: None = None, draft: Literal[False] = False, draft_output: None = None, base: Optional[StrPath] = None, allow: Union[StrPath, Iterable[StrPath]] = (), overwrite: bool = False,
) -> bytes: ...  # fmt: skip


@overload
def from_html(
    source: Source, output: StrPath, *, paper: Optional[str] = None, landscape: bool = False, margin: Optional[str] = None,
    scale: Optional[float] = None, header: Optional[str] = None, footer: Optional[str] = None, tagged: bool = False, pdf_ua: bool = False, pdf_a: Optional[str] = None,
    attach: Optional[Iterable[FileInside]] = (), invoice: None = None, draft: Literal[False] = False, draft_output: None = None, base: Optional[StrPath] = None, allow: Union[StrPath, Iterable[StrPath]] = (), overwrite: bool = False,
) -> pathlib.Path: ...  # fmt: skip


@overload
def from_html(
    source: Source, output: None = None, *, paper: Optional[str] = None, landscape: bool = False, margin: Optional[str] = None,
    scale: Optional[float] = None, header: Optional[str] = None, footer: Optional[str] = None, tagged: bool = False, pdf_ua: bool = False, pdf_a: Optional[str] = None,
    attach: Optional[Iterable[FileInside]] = (), invoice: InvoiceXml, draft: Literal[False] = False, draft_output: None = None, base: Optional[StrPath] = None, allow: Union[StrPath, Iterable[StrPath]] = (), overwrite: bool = False,
) -> InvoicedData: ...  # fmt: skip


@overload
def from_html(
    source: Source, output: StrPath, *, paper: Optional[str] = None, landscape: bool = False, margin: Optional[str] = None,
    scale: Optional[float] = None, header: Optional[str] = None, footer: Optional[str] = None, tagged: bool = False, pdf_ua: bool = False, pdf_a: Optional[str] = None,
    attach: Optional[Iterable[FileInside]] = (), invoice: InvoiceXml, draft: Literal[False] = False, draft_output: None = None, base: Optional[StrPath] = None, allow: Union[StrPath, Iterable[StrPath]] = (), overwrite: bool = False,
) -> InvoicedFile: ...  # fmt: skip


@overload
def from_html(
    source: Source, output: None = None, *, paper: Optional[str] = None, landscape: bool = False, margin: Optional[str] = None,
    scale: Optional[float] = None, header: Optional[str] = None, footer: Optional[str] = None, tagged: bool = False, pdf_ua: bool = False, pdf_a: Optional[str] = None,
    attach: Optional[Iterable[FileInside]] = (), invoice: InvoiceXml, draft: bool, draft_output: None = None, base: Optional[StrPath] = None, allow: Union[StrPath, Iterable[StrPath]] = (), overwrite: bool = False,
) -> Union[InvoicedData, InvoiceDraftData]: ...  # fmt: skip


@overload
def from_html(
    source: Source, output: StrPath, *, paper: Optional[str] = None, landscape: bool = False, margin: Optional[str] = None,
    scale: Optional[float] = None, header: Optional[str] = None, footer: Optional[str] = None, tagged: bool = False, pdf_ua: bool = False, pdf_a: Optional[str] = None,
    attach: Optional[Iterable[FileInside]] = (), invoice: InvoiceXml, draft: bool, draft_output: None = None, base: Optional[StrPath] = None, allow: Union[StrPath, Iterable[StrPath]] = (), overwrite: bool = False,
) -> Union[InvoicedFile, InvoiceDraftData]: ...  # fmt: skip


@overload
def from_html(
    source: Source, output: None = None, *, paper: Optional[str] = None, landscape: bool = False, margin: Optional[str] = None,
    scale: Optional[float] = None, header: Optional[str] = None, footer: Optional[str] = None, tagged: bool = False, pdf_ua: bool = False, pdf_a: Optional[str] = None,
    attach: Optional[Iterable[FileInside]] = (), invoice: InvoiceXml, draft: Literal[False] = False, draft_output: StrPath, base: Optional[StrPath] = None, allow: Union[StrPath, Iterable[StrPath]] = (), overwrite: bool = False,
) -> Union[InvoicedData, InvoiceDraftFile]: ...  # fmt: skip


@overload
def from_html(
    source: Source, output: StrPath, *, paper: Optional[str] = None, landscape: bool = False, margin: Optional[str] = None,
    scale: Optional[float] = None, header: Optional[str] = None, footer: Optional[str] = None, tagged: bool = False, pdf_ua: bool = False, pdf_a: Optional[str] = None,
    attach: Optional[Iterable[FileInside]] = (), invoice: InvoiceXml, draft: Literal[False] = False, draft_output: StrPath, base: Optional[StrPath] = None, allow: Union[StrPath, Iterable[StrPath]] = (), overwrite: bool = False,
) -> Union[InvoicedFile, InvoiceDraftFile]: ...  # fmt: skip


def from_html(
    source: Source,
    output: Optional[StrPath] = None,
    *,
    paper: Optional[str] = None,
    landscape: bool = False,
    margin: Optional[str] = None,
    scale: Optional[float] = None,
    header: Optional[str] = None,
    footer: Optional[str] = None,
    tagged: bool = False,
    pdf_ua: bool = False,
    pdf_a: Optional[str] = None,
    attach: Optional[Iterable[FileInside]] = (),
    invoice: Optional[InvoiceXml] = None,
    draft: bool = False,
    draft_output: Optional[StrPath] = None,
    base: Optional[StrPath] = None,
    allow: Union[StrPath, Iterable[StrPath]] = (),
    overwrite: bool = False,
) -> Union[bytes, pathlib.Path, InvoicedData, InvoicedFile, InvoiceDraftData, InvoiceDraftFile]:
    """A PDF from a page of HTML and CSS. A string is the path of the page; the page itself is given as bytes, `page.encode()`.

    `paper` is `"A4"`, `"letter"` or `"210mmx297mm"`, and `margin` one to four lengths as in CSS, `"20mm 15mm"`; both win over the
    `@page` rules of the page. Pictures, fonts and style sheets are read from the folder of the page and below it, or from `base`
    for a page given as bytes (without it, the current directory), and from the folders of `allow`. Nothing comes from the
    network, and scripts do not run.

    `scale` prints the content larger or smaller, from 0.1 to 2. `header` and `footer` are pieces of HTML for the top and the foot of
    every page, over its margins: elements with the class `pageNumber`, `totalPages`, `title` or `date` are filled in, and each text
    needs a `font-size`.

    `tagged` writes the structure of the page into the PDF, for screen readers. `pdf_ua` does the same and keeps to the standard
    PDF/UA-1: a page that lacks what this needs, such as a title, is refused, and the exception says why. `pdf_a` makes a file for archives: `"2b"`, `"2u"`, `"2a"`,
    `"3b"`, `"3u"` or `"3a"`; a page that has what this forbids is refused too.

    `attach` puts files into the PDF. Each is a path, or a dict with `file` or `data`, and `name`, `type` (`"text/csv"`) and `relation` (`"data"`, `"source"`,
    `"alternative"`, `"supplement"` or `"unspecified"`).

    `invoice` puts an electronic invoice into it, for Factur-X and ZUGFeRD, also with the XRechnung profile: XML in the syntax CII, as a path, as bytes, or as a string that
    begins with `<`. Then the result is a dict, with what was found in `invoice` beside the PDF. When the page and the XML do not agree, or the XML breaks a rule, there is no
    file: a `NeedsReviewError` says so, and `draft=True` or `draft_output` give it all the same, as with `redact`. This is no full check of an invoice."""
    if isinstance(source, str) and source.lstrip("\ufeff \t\r\n").startswith("<"):
        raise TypeError("from_html takes the path of a page; give the page itself as bytes: page.encode()")
    arguments: List[str] = []
    if paper is not None:
        arguments += ["--paper", paper]
    if landscape:
        arguments.append("--landscape")
    if margin is not None:
        arguments += ["--margin", margin]
    if scale is not None:
        arguments += ["--scale", str(scale)]
    if tagged:
        arguments.append("--tagged")
    if pdf_ua:
        arguments.append("--pdf-ua")
    if base is not None:
        arguments += ["--base", os.path.abspath(base)]
    for folder in [allow] if isinstance(allow, (str, os.PathLike)) else allow:
        arguments += ["--allow", os.path.abspath(folder)]
    if pdf_a is not None:
        if not isinstance(pdf_a, str):
            raise TypeError("pdf_a is one of '2b', '2u', '2a', '3b', '3u' and '3a'")
        arguments += ["--pdf-a", pdf_a]
    if isinstance(attach, (str, bytes, bytearray, memoryview, os.PathLike, Mapping)):
        raise TypeError("attach is a list of files")
    files = [_enclosed(one, f"attach[{number}]") for number, one in enumerate(attach or ())]
    for number, one in enumerate(files):
        if "data" in one and one.get("name") is None:
            raise UsageError(f"attach[{number}] needs a name, for it is no file that has one", "usage")
    xml = None if invoice is None else _enclosed(invoice, "the invoice")
    if xml is None and (draft or draft_output is not None):
        raise UsageError("draft and draft_output go with invoice: nothing else of a page waits for a person", "usage")
    if draft and draft_output is not None:
        raise UsageError("draft gives the bytes back, and draft_output writes them: take one of them", "usage")

    def prepare(run: _Run) -> None:
        run.reasons = pdf_ua or pdf_a is not None or xml is not None
        for name, piece in (("header", header), ("footer", footer)):
            if piece is not None:
                arguments.extend([f"--{name}", run.hold(piece.encode(), f"{name}.html")])
        for one in files if xml is None else [xml, *files]:
            if "file" in one:
                # the exception for a file that is not there is that of Python
                os.stat(one["file"])
        if xml is not None:
            arguments.extend(["--invoice", xml["file"] if "file" in xml else run.hold(xml["data"], "invoice.xml")])
            if xml.get("relation") is not None:
                arguments.extend(["--attach-relation", xml["relation"]])
        for number, one in enumerate(files):
            arguments.extend(["--attach", one["file"] if "file" in one else run.hold(one["data"], f"attach-{number}")])
            for key in ("name", "type", "relation"):
                if one.get(key) is not None:
                    arguments.extend([f"--attach-{key}", one[key]])

    if xml is not None:
        secret = Secret()
        secret.problem = _wrong(draft=draft, overwrite=overwrite)
        result: Union[InvoicedData, InvoicedFile, InvoiceDraftData, InvoiceDraftFile] = _anew(
            "from-html", source, output, overwrite, secret, arguments, reports=True, draft=draft, draft_output=draft_output, prepare=prepare
        )
        return result
    with _Run(None) as run:
        prepare(run)
        return _write(run, ["from-html", run.source(source), *arguments], output, overwrite, lost="warning")


def _enclosed(one: Any, what: str) -> Dict[str, Any]:
    """A file that goes into a PDF: `file` has its path, or `data` its bytes."""
    # a path begins with no `<`, and XML does
    itself = isinstance(one, str) and what == "the invoice" and one.lstrip("\ufeff \t\r\n").startswith("<")
    about: Dict[str, Any] = dict(one) if isinstance(one, Mapping) else {"file": one} if isinstance(one, (str, os.PathLike)) and not itself else {"data": one}
    known = ("file", "data", "relation") if what == "the invoice" else ("file", "data", "name", "type", "relation")
    strange = [name for name in about if name not in known]
    if strange:
        raise TypeError(f"{what} has no {strange[0]!r}; it has {', '.join(known)}")
    about = {name: value for name, value in about.items() if value is not None}
    if ("file" in about) == ("data" in about):
        raise TypeError(f"{what} has one of file and data")
    for name in ("name", "type", "relation"):
        text = about.get(name, "")
        if not isinstance(text, str):
            raise TypeError(f"the {name} of {what} is a string")
        if "\0" in text or any("\ud800" <= letter <= "\udfff" for letter in text):
            raise UsageError(f"the {name} of {what} has half a letter, or a character with the code 0", "usage")
    if "file" in about:
        about["file"] = os.path.abspath(os.fspath(about["file"]))
    elif isinstance(about["data"], str):
        try:
            about["data"] = about["data"].encode()
        except UnicodeEncodeError:
            raise UsageError(f"{what} has half a letter", "usage") from None
    elif hasattr(about["data"], "read"):
        about["data"] = about["data"].read()
    if "data" in about and not isinstance(about["data"], (bytes, bytearray, memoryview)):
        raise TypeError(f"{what} is given as bytes, as text or as a path")
    return about
