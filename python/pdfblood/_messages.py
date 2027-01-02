"""What the program says on standard error, as exceptions and warnings."""

from __future__ import annotations

import json
import re
import sys
import warnings
from typing import Any, Dict, Iterable, List, Mapping, NamedTuple, Optional, Sequence, Type, Union


class PdfbloodError(Exception):
    """A file or a page that cannot be read.

    `code` is the program's name for the reason: `invalid_pdf`, `limit_exceeded`, `unsupported_feature`, `damaged_stream`, `damaged_file`,
    `io_error`, `encrypted`, `usage`, `bad_page_range`, `bad_crop`, `bad_value`, `output_exists`, or `internal_error` for a fault
    of pdfblood itself.
    `page` is the number of the page, or None when it is about the whole file.
    """

    def __init__(self, message: str, code: str = "internal_error", page: Optional[int] = None) -> None:
        super().__init__(message if page is None else f"page {page}: {message}")
        self.message = message
        self.code = code
        self.page = page

    def __reduce__(self) -> "tuple[Type[PdfbloodError], tuple[str, str, Optional[int]]]":
        return type(self), (self.message, self.code, self.page)


class PasswordError(PdfbloodError):
    """The file is encrypted, and there is no password or not the right one."""


class UsageError(PdfbloodError, ValueError):
    """A setting, a page number, a crop box or the value of a field that does not fit."""


class OutputExistsError(PdfbloodError, FileExistsError):
    """There is a file already where the output is to go; `overwrite=True` replaces it."""


class NeedsReviewError(PdfbloodError):
    """`redact`, `tag`, or `from_html` with an invoice has made no file, since a person has to look first: `command` says which (`"from-html"` for the last).
    `code` is `needs_review`.

    `look` says at what, on which page and where; `marks`, `notes` and `not_found` are those of the result that there is not, and but for `redact` 0, what there is to
    say, and empty. Of `redact` nothing of the paper is in it. Of `tag` the message has nothing of it either, but `look` can: in `name`, `suggestion` and `quotes`.
    `input_sum` is by what the file of `tag` is known again: give it back with the answers. `invoice` is what was found in
    an invoice: the message has the names of the rules, and no figures. `draft=True` or `draft_output` give the file to whoever looks."""

    def __init__(self, message: str, look: Sequence[Any] = (), marks: int = 0, notes: Sequence[str] = (), not_found: Sequence[int] = (), command: str = "redact", input_sum: Optional[str] = None, invoice: Optional[Any] = None) -> None:
        super().__init__(message, "needs_review")
        self.look = list(look)
        self.marks = marks
        self.notes = list(notes)
        self.not_found = list(not_found)
        self.command = command
        self.input_sum = input_sum
        self.invoice = invoice

    def __reduce__(self) -> Any:
        return type(self), (self.message, self.look, self.marks, self.notes, self.not_found, self.command, self.input_sum, self.invoice)


def needs_review(result: Mapping[str, Any], older: bool) -> NeedsReviewError:
    """The exception for a result in which something may be left. `older`: a file is at the output that this call has not made."""
    left = [one for one in result["look"] if one["kind"] == "error"]
    places = sum(one.get("count") or len(one.get("boxes", ())) or 1 for one in left)
    pages = sorted({one["page"] for one in left if one["page"] is not None})
    where = ""
    if pages:
        where = f" on {_on_pages(pages)}"
        where += " and beside the pages" if any(one["page"] is None for one in left) else ""
    there = " The file that is at the output is an older one, and not of this call." if older else ""
    reasons = "; ".join(list(dict.fromkeys(one["text"] for one in left))[:3])
    return NeedsReviewError(
        f"{places} place{'' if places == 1 else 's'}{where} may still have what was to go, so there is no new file. Look at them, and add what has to go to `texts`: "
        f"{reasons}. `look` of this exception has the places.{there} A draft (`draft`, `draft_output`) is only for a person who looks at it, and is not to be sent",
        result["look"], result["marks"], result["notes"], result["not_found"],
    )  # fmt: skip


# what `tag` asks, as `why` has it
MISSING = ("other", "untagged")
QUESTIONS = ("title", "language", "picture", "drawing", "field", "note")
UNSAID = "something is missing, and pdfblood did not say what"
UNWRITTEN = "something is missing, so nothing was written"


def needs_answers(result: Mapping[str, Any], older: bool) -> NeedsReviewError:
    """The same for `tag`: what is open, and what is in doubt. No word of the message is from the file."""
    left = [one for one in result["look"] if one["kind"] == "error"]
    asked = sum(one["why"] in QUESTIONS for one in left)
    others = list(dict.fromkeys(one["why"] for one in left if one["why"] not in QUESTIONS))
    reasons = "; ".join(list(dict.fromkeys(one["text"] for one in left))[:3])
    if result["copied"]:
        why = f"the file has tags already, and a person has to look at this first, so there is no new file: {reasons}. `replace=True` makes new tags"
    else:
        said = [f"{asked} question{' is' if asked == 1 else 's are'} open"] if asked else []
        said += [f"a person has to look at this first: {', '.join(others)}"] if others else []
        ways = ["answer with `alt`, `title` and `lang`"] if asked else []
        ways += ["name in `accept` the doubts that somebody has looked at"] if any(one not in (*MISSING, "unused") for one in others) else []
        ways += ["leave out the answers that were not taken"] if "unused" in others else []
        ways += ["no answer brings back what is missing or damaged, so only a draft has the rest"] if any(one in MISSING for one in others) else []
        way = "; ".join(ways)
        why = f"{', and '.join(said)}; so there is no new file. {way[:1].upper()}{way[1:]}: {reasons}"
    there = " The file that is at the output is an older one, and not of this call." if older else ""
    return NeedsReviewError(
        f"{why}. `look` of this exception has the places.{there} A draft (`draft`, `draft_output`) is only for a person who looks at it, and is not to be sent",
        result["look"], 0, result["notes"], (), "tag", result["input_sum"],
    )  # fmt: skip


def needs_mending(result: Mapping[str, Any], older: bool) -> NeedsReviewError:
    """The same for an invoice: how much is wrong, and which rules. No word of the message is from the page or the XML."""
    differs = len(result["invoice"]["differs"])
    rules = list(dict.fromkeys(one["rule"] for one in result["invoice"]["broken"]))
    said = [f"the page and the XML of the invoice do not agree in {differs} place{'' if differs == 1 else 's'}"] if differs else []
    more = f" and {len(rules) - 8} more" if len(rules) > 8 else ""
    said += [f"the XML breaks {len(rules)} rule{'' if len(rules) == 1 else 's'}: {', '.join(rules[:8])}{more}"] if rules else []
    there = " The file that is at the output is an older one, and not of this call." if older else ""
    return NeedsReviewError(
        f"{', and '.join(said)}; so there is no new file. Mend the page or the XML. `look` of this exception has the places.{there} "
        "A draft (`draft`, `draft_output`) is only for a person who looks at it, and is not to be sent",
        result["look"], 0, result["notes"], (), "from-html", None, result["invoice"],
    )  # fmt: skip


def without_figures(one: Mapping[str, Any]) -> str:
    """What an entry of `look` says of an invoice, without what stands in it: that is behind the first colon."""
    text = str(one["text"])
    return text.split(": ")[0] if one["why"] in ("differs", "broken", "unsure") else text


def _on_pages(pages: Sequence[int]) -> str:
    """`page 1`, `pages 1 and 2`, `pages 1, 2, 5 and 7 more`"""
    shown = [str(page) for page in pages] if len(pages) < 10 else [*map(str, pages[:8]), f"{len(pages) - 8} more"]
    return f"page{'' if len(pages) == 1 else 's'} " + (", ".join(shown[:-1]) + " and " + shown[-1] if len(shown) > 1 else shown[0])


def refusal_of(refused: Sequence[Mapping[str, Any]]) -> str:
    """That a new file does not pass, why and where."""
    reasons = "; ".join(one["reason"] + (f" ({_on_pages(one['pages'])})" if one["pages"] else "") for one in refused[:3])
    more = f"; and {len(refused) - 3} more in `refused`" if len(refused) > 3 else ""
    return f"the new file does not pass PDF/UA: {reasons}{more}"


class PdfbloodWarning(UserWarning):
    """Something to know about a file that was read completely."""


class PartialWarning(PdfbloodWarning):
    """Something is missing from what was read."""


class Message(NamedTuple):
    """One thing the program said about a file. `kind` is `error`, `warning` or `note`; `code` is empty but for errors."""

    kind: str
    code: str
    text: str


# the program writes one line for each, and nothing from a file can start one
LINE = re.compile(r"pdfblood: (error|warning|note)(?:\[([a-z0-9_]+)\])?: (.*)")
ABOUT_PAGES = re.compile(r"pages? [0-9][^:]*: ")

PASSWORD_WORDS = {
    "the document needs a password (set PDFBLOOD_PASSWORD)": "the document needs a password",
    "the password in PDFBLOOD_PASSWORD does not open the document": "the password does not open the document",
    "the document needs a password: put it into a file for --password-file, or into the environment variable PDFBLOOD_PASSWORD": "the document needs a password",
    "the password that was given does not open the document": "the password does not open the document",
}


# what the command says to do, in the words of this package
OUR_WORDS = {
    "pdfblood form FILE lists them": "read_form lists them",
    "(--allow DIR lets a folder in)": "(`allow` lets a folder in)",
    "opens without one. pdfblood encrypt gives it one": "opens without one. `encrypt` gives it one",
    "'--pdf-a 3": "'pdf_a: 3",
    "'--pdf-a'": "'pdf_a'",
    "'--pdf-ua'": "'pdf_ua'",
    "--break-signatures goes on all the same": "break_signatures=True goes on all the same",
    "--decrypt writes it": "decrypt=True writes it",
    "--for takes": "for_ takes",
    "--max-size takes": "max_size takes",
    "--allow takes none, all, or": "allow takes none, all, or",
    "--text, --text-file": "--text",
    "--area takes PAGE:X0,TOP,X1,BOTTOM in points from the upper left corner, such as 1:72,90,300,110": "an area takes a page and a box, (x0, top, x1, bottom), in points from the upper left corner",
    "the file with answers accepts": "`accept` has",
    "the language in the file with answers is none": "`lang` is no language",
    "--draft and -o go to two places, and these are one": "draft_output and the output are one place, and have to be two",
    "--draft takes": "draft_output takes",
    "--max-memory": "max_memory",
    "which --json lists": "which `covers` lists",
    "look_few in --json says": "`look_few` says",
    "pdfblood pii --strict says what, and with --json where": "`pii` with unexplained says what and where",
    "add it to the list": "add it to the texts",
    "add what has to go to the list": "add what has to go to the texts",
    "make it anew with pii --json": "make it anew with `pii`",
    "; --sure low shows": '; sure="low" shows',
    "; --sure low does": '; sure="low" does',
    "pdfblood pii --sure low shows them, and redact --sure low removes them": '`pii` with sure="low" shows them, and `redact` with sure="low" removes them',
}


def in_our_words(text: str) -> str:
    for words, better in OUR_WORDS.items():
        text = text.replace(words, better)
    text = SEVERAL.sub(r"\1,", PLACE.sub(r"page \1 at \2", text))
    return OPTION.sub(lambda found: NAMES.get(found[1], found[1].replace("-", "_")) if found[1] else found[0], text)


# options of the command that have one name in here; what stands in quotes comes from a file
OPTION = re.compile(r'"[^"]*"|(?<![^ (])--(text-file|text|area|from|strict|profile|types|sure|everywhere|under-boxes|mark|keep-last|keep-places|pdf-a|invoice|attach-name|attach-type|attach-relation|attach)(?![\w-])')
NAMES = {"attach-name": "name", "attach-type": "type", "attach-relation": "relation", "text-file": "texts", "text": "texts", "area": "areas", "from": "finds", "strict": "unexplained"}
PLACE = re.compile(r"(?<![^ ])--area (\d+):([\d.,-]+)")
SEVERAL = re.compile(r"(page \d+ at [\d.,-]+)(?= page \d+ at )")


def parse(errors: bytes, status: int, lost: str = "error") -> List[Message]:
    """What was said. `lost` is the kind of message that says that something is missing; when the status says so and no message does,
    that is said."""
    found = []
    for line in errors.decode("utf-8", "replace").split("\n"):
        match = LINE.fullmatch(line.rstrip("\r"))
        if match:
            found.append(Message(match[1], match[2] or "", in_our_words(match[3])))
    if status == 6 and not any(m.kind in ("error", lost) for m in found):
        found.append(Message("error", "", UNSAID))
    return found


def cut_off(messages: Iterable[Message]) -> Optional[PdfbloodError]:
    """The exception for a file that was not read to its end since it takes more memory than it may: what came before is no result, however whole it looks.
    None when it was read, whatever else is missing."""
    for m in messages:
        if m.kind == "error" and m.code == "limit_exceeded" and m.text.startswith("reading this file takes more than "):
            return error_of(m.code, m.text)
    return None


def json_of(data: Union[bytes, str]) -> Any:
    """What is not whole, or no JSON at all, is a fault of the program and never a result."""
    try:
        return json.loads(data)
    except ValueError:
        # without the cause, which has all of the text
        raise PdfbloodError("what pdfblood gave is not whole") from None


def size_of(text: Union[int, str, None]) -> Optional[int]:
    """`512M` as a number of bytes; None for what the command refuses, or takes for no limit."""
    match = re.fullmatch(r"([0-9]{1,13})([kKmMgG]?)", "" if text is None else str(text))
    return (int(match[1]) << {"": 0, "k": 10, "m": 20, "g": 30}[match[2].lower()]) or None if match else None


def is_about_pages(message: Message) -> bool:
    return ABOUT_PAGES.match(message.text) is not None


def error_of(code: str, text: str, page: Optional[int] = None) -> PdfbloodError:
    if code == "encrypted":
        for words, better in PASSWORD_WORDS.items():
            text = text.replace(words, better)
        return PasswordError(text, code, page)
    # what stands in the JSON has the words of the command still
    text = in_our_words(text)
    if code == "output_exists":
        return OutputExistsError(text.replace("--force replaces it", "overwrite=True replaces it"), code, page)
    if code in ("usage", "bad_page_range", "bad_crop", "bad_value"):
        return UsageError(text, code, page)
    return PdfbloodError(text, code, page)


def error_of_all(messages: List[Message], status: int) -> PdfbloodError:
    """One exception for a run that gave nothing, with all its reasons, such as each value of a form that was not accepted."""
    if status < 0 or status >= 128:
        # whatever it had said by then is not why; 128 and more is how the program tells that its second process was ended
        return PdfbloodError(f"pdfblood was ended by signal {-status if status < 0 else status - 128} before it was done")
    errors = [m for m in messages if m.kind == "error"]
    if not errors:
        return PdfbloodError(f"pdfblood ended with status {status} and did not say why")
    return error_of(errors[0].code, "; ".join(m.text for m in errors))


def raises_partial() -> bool:
    """Whether the filters of the caller make an exception of a `PartialWarning`, as far as that can be known before there is one: a filter for a certain text or
    module is passed over."""
    filters = getattr(warnings, "_get_filters", lambda: warnings.filters)()
    for action, text, kind, module, line in filters:
        if text is None and module is None and line == 0 and issubclass(PartialWarning, kind):
            return bool(action == "error")
    return False


def warn(message: Message, each_time: bool = False) -> None:
    """A Python warning that names the line of the caller, not one of this package. Python shows a warning once for each line of code; with `each_time`
    it is shown for each call, as for many papers in a loop."""
    level = 1
    frame = sys._getframe()
    inside = __name__.rpartition(".")[0]
    while frame.f_back is not None and frame.f_globals.get("__name__", "").rpartition(".")[0] == inside:
        frame = frame.f_back
        level += 1
    kind = PartialWarning if message.kind == "error" else PdfbloodWarning
    if each_time:
        seen: Dict[Any, Any] = {}
        warnings.warn_explicit(message.text, kind, frame.f_code.co_filename, frame.f_lineno, frame.f_globals.get("__name__", "__main__"), seen)
    else:
        warnings.warn(message.text, kind, stacklevel=level)
