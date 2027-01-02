"""The shapes of what comes out. All of them are plain dictionaries and lists, as the program's JSON has them."""

from __future__ import annotations

import builtins
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, TypedDict, Union

Table = List[List[Optional[str]]]
"""Rows of cells. `None` is a cell that is not there, such as those a heading over several columns covers."""


class Word(TypedDict):
    text: str
    x0: float
    x1: float
    top: float
    bottom: float


class Char(TypedDict):
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float
    upright: bool


class Problem(TypedDict):
    """Why a page, or a file, is not complete."""

    code: str
    message: str


class _PageInfo(TypedDict):
    page: int
    width: float
    height: float
    rotation: int
    has_text: bool


class PageInfo(_PageInfo, total=False):
    error: Problem


class _Info(TypedDict):
    encrypted: bool
    page_count: int
    pages: List[PageInfo]


class Info(_Info, total=False):
    error: Problem


_Link = TypedDict("_Link", {"from": str, "kind": str, "target": Optional[str], "text": str})


class Link(_Link, total=False):
    """Where a link leads. `from` is `link`, `button`, `note` or `bookmark`, and `kind` is `web`, `mail`, `phone`, `page`, `file`,
    `program`, `script`, `data`, `action` or `other`. The target comes from the file: look at it before you open it."""

    box: Optional[List[float]]
    areas: List[List[float]]
    over: str
    to_page: Optional[int]
    to_x: float
    to_top: float
    name: str
    level: int
    hidden: bool
    target_cut: bool
    text_cut: bool


class _PageLinks(TypedDict):
    page: int
    links: List[Link]


class PageLinks(_PageLinks, total=False):
    error: Problem


class _Links(TypedDict):
    pages: List[PageLinks]


class Links(_Links, total=False):
    """`bookmarks` is there when all pages of the file were asked for."""

    bookmarks: List[Link]
    error: Problem


class OcrArea(TypedDict):
    reason: str
    box: List[float]


class LargeImage(TypedDict):
    coverage: float
    characters: int
    type: str


class _PageInspection(TypedDict):
    page: int
    width: float
    height: float
    kind: str
    has_text: bool
    needs_ocr: bool
    ocr_areas: List[OcrArea]
    text_layer: Optional[str]
    characters: int
    unreadable_characters: int
    images: int
    images_not_counted: int
    image_coverage: float
    large_images: List[LargeImage]


class PageInspection(_PageInspection, total=False):
    error: Problem


class _Inspection(TypedDict):
    encrypted: bool
    page_count: int
    file_size: int
    producer: str
    pages: List[PageInspection]


class Inspection(_Inspection, total=False):
    error: Problem


class _Part(TypedDict):
    first_page: int
    last_page: int
    bytes: int


class _TitledPart(_Part, total=False):
    title: str


class PartFile(_TitledPart):
    """A part that `split` wrote. `title` is that of its bookmark."""

    output: Path


class PartData(_TitledPart):
    """A part that `split` made."""

    data: "bytes"


class _ImagePlace(TypedDict):
    page: int
    box: List[float]
    dpi: List[float]


class ImagePlace(_ImagePlace, total=False):
    tiled: bool
    mask: bool


class _Image(TypedDict):
    drawn: int
    places: List[ImagePlace]
    error: Optional[Problem]


class _MadeImage(_Image, total=False):
    """A picture that could not be read has none of these."""

    format: str
    width: int
    height: int
    bytes: int
    color: str
    original: bool
    approximate: bool


class ImageFile(_MadeImage):
    """A picture that `extract_images` wrote."""

    path: Optional[Path]


class ImageData(_MadeImage):
    """A picture that `extract_images` took out."""

    data: "Optional[bytes]"


class _Attachment(TypedDict):
    name: str
    type: Optional[str]
    relation: Optional[str]
    description: Optional[str]
    invoice: Optional[str]
    page: Optional[int]
    bytes: int
    whole: bool
    file_name: Optional[str]


class AttachmentData(_Attachment):
    """A file inside a PDF. `name`, `type`, `relation` and `description` are what whoever made the PDF wrote: a name can be `../../x`, and is no place to write
    to. `file_name` is one that is made of it for outside, without a folder, and another one for each file. `invoice` is the profile of an electronic invoice,
    which says nothing of whether it is right. `page` is None for the whole document, and `whole` is false when the file is damaged or its data is missing."""

    data: "Optional[builtins.bytes]"


class AttachmentFile(_Attachment):
    """The same, at `path`, in the directory that the caller named."""

    path: Optional[Path]


class BytesByKind(TypedDict):
    """`content` is that of the pages, and `other` all that is none of the rest."""

    pictures: int
    fonts: int
    content: int
    other: int


class LessDetail(TypedDict, total=False):
    """How many pictures lost detail, and the least and the most of their pixels an inch and of their JPEG quality."""

    count: int
    pixels_per_inch: List[int]
    quality: List[int]


class _Compressed(TypedDict):
    pages: int
    bytes_before: int
    bytes: int
    bytes_before_by_kind: BytesByKind
    bytes_by_kind: BytesByKind
    notes: List[str]


class Compressed(_Compressed, total=False):
    """What `compress` did. `encrypted` is there when the new file needs the password, as the old one does, and
    `pictures_with_less_detail` when a picture lost some. `notes` say what was left out, or is different otherwise."""

    encrypted: bool
    pictures_with_less_detail: LessDetail


class CompressedFile(Compressed):
    output: Path


class CompressedData(Compressed):
    data: "builtins.bytes"


class _Finding(TypedDict):
    id: int
    type: str
    value: str
    sure: str
    why: str
    page: Optional[int]


_Where = TypedDict("_Where", {"in": str})


class Finding(_Finding, _Where, total=False):
    """One find of `pii`. `value` is half hidden unless `show` was asked for. On a page it has `boxes`, and in `remove` what the profile wants gone;
    elsewhere the `object`, the `path` in it and from and to in its text."""

    boxes: List[List[float]]
    remove: List[Any]
    object: int
    path: str
    keeps: str
    same_as: int
    repeats: bool
    incomplete: bool
    unseen: bool
    may_be_asked_for: bool


class _Unexplained(TypedDict):
    page: int
    numbers: int
    words: int
    boxes: List[List[float]]


class Unexplained(_Unexplained, total=False):
    """A page with numbers and words that are in no find. `beyond_rules` says that the rules do not reach it: `language` or `many`."""

    beyond_rules: str


class Doubt(TypedDict):
    """A given name that may be meant at a place, which only a person can judge. `text` is its number among the texts, from 1."""

    text: int
    page: Optional[int]
    kind: str


class _PersonalData(TypedDict):
    profile: str
    sha256: str
    values: str
    findings: List[Finding]
    unread: List[Dict[str, Any]]
    look: List[Unexplained]
    look_few: List[Unexplained]
    columns: List[Dict[str, Any]]
    less_sure: int


class PersonalData(_PersonalData, total=False):
    """What `pii` found. It can be given to `redact` as `finds`, whole or with fewer `findings`. `not_found` has the numbers of the texts that are
    nowhere. With `error` something was not searched, and the list is not complete."""

    kept: List[Dict[str, Any]]
    not_found: List[int]
    further: List[Dict[str, Any]]
    doubts: List[Doubt]
    error: Problem
    errors: List[Problem]


class _Look(TypedDict):
    why: str
    kind: str
    code: Optional[str]
    page: Optional[int]
    text: str


LookWord = TypedDict("LookWord", {"text": int, "from": int, "to": int})


class Look(_Look, _Where, total=False):
    """Something for a person to look at, on one page or in one part of the file. With the `kind` `"error"` the file needs a review, a `"warning"` is
    good to know. `why` is a word from the list in the reference. `texts` has the numbers of the texts, from 1, never the texts, and
    `words` which words of them still stand there: `texts[one["text"] - 1][one["from"]:one["to"]]`, with the list that you gave. `names` are those that
    are meant of a text with several, and `places` the numbers of the bookmarks, notes or fields, all from 1. `boxes` are 200 at most, and `count` says
    how many places there are."""

    texts: List[int]
    names: List[int]
    words: List[LookWord]
    places: List[int]
    boxes: List[List[float]]
    count: int
    # of `tag`: by which `alt` answers it; and from the file itself what a field or a note is called, what could be the answer, and the words that it is about
    number: int
    name: str
    suggestion: str
    quotes: List[str]


class Redaction(TypedDict):
    """What `redact` tells. `look` says at what a person has to look, and `not_found` has the numbers of the texts that were found nowhere, from 1.
    This is all for `dry_run`: whether something would be left is known only of a finished file, which has `needs_review` beside it."""

    pages: int
    marks: int
    marked_pages: List[Dict[str, int]]
    types: Dict[str, int]
    covers: List[Dict[str, Any]]
    notes: List[str]
    look: List[Look]
    not_found: List[int]


class RedactedData(Redaction):
    """The new file is in `data`, and `bytes` is its size."""

    needs_review: bool
    bytes: int
    data: "builtins.bytes"


class RedactedFile(Redaction):
    """The new file is at `output`, and `bytes` is its size."""

    needs_review: bool
    bytes: int
    output: Path


class DraftData(Redaction):
    """A file that a person has to look at first, as `draft=True` asks for it: `needs_review` is true."""

    needs_review: bool
    bytes: int
    draft: "builtins.bytes"


class DraftFile(Redaction):
    """The same, at the path that `draft_output` gave."""

    needs_review: bool
    bytes: int
    draft_output: Path


class Refusal(TypedDict):
    """What a checker for PDF/UA refuses. `rule` is the clause of ISO 14289-1, or None when a checker lets it pass and a listener would not. `pages` is empty when
    it is about the whole file."""

    rule: Optional[str]
    reason: str
    pages: List[int]


class _Tagging(TypedDict):
    needs_review: bool
    checker: Optional[str]
    refused: List[Refusal]
    look: List[Look]
    pages: int
    input_sum: Optional[str]
    title: Optional[str]
    title_from: Optional[str]
    lang: Optional[str]
    lang_from: Optional[str]
    tags: Dict[str, int]
    copied: bool
    taken: List[Dict[str, Any]]
    left_out: List[Dict[str, Any]]
    borders: Dict[str, Any]
    doubts: List[str]
    accepted: List[str]
    texts_lost: int
    descriptions_kept: int
    descriptions_lost: int
    notes: List[str]


class Tagging(_Tagging, total=False):
    """What `tag` tells. `checker` is what a checker for PDF/UA will say: `"passes"`, `"open"` (once the questions are answered), `"unread"`, or `"refused"`: then the
    file does not pass, and `refused` says what and on which pages. It is None for a file that had tags and was copied, which `copied` says too. `tags` counts
    what there is now, `taken` has the fields that are described by the words beside them, and `left_out` what is not read out. `input_sum` is by what the file is
    known again."""

    encrypted: bool


class TaggedData(Tagging):
    """The new file is in `data`, and `bytes` is its size."""

    bytes: int
    data: "builtins.bytes"


class TaggedFile(Tagging):
    """The new file is at `output`, and `bytes` is its size."""

    bytes: int
    output: Path


class TaggedDraftData(Tagging):
    """A file with open questions or doubts, as `draft=True` asks for it: `needs_review` is true."""

    bytes: int
    draft: "builtins.bytes"


class TaggedDraftFile(Tagging):
    """The same, at the path that `draft_output` gave."""

    bytes: int
    draft_output: Path


class BrokenRule(TypedDict):
    """`line` is that of the XML, or None when it is about the whole."""

    rule: str
    text: str
    line: Optional[int]
    count: int


class InvoiceFindings(TypedDict):
    """What the XML of an invoice says, and what was found in it. `rules` is how many rules were looked at, `broken` has those that it breaks, and `differs` what
    the XML says and the page does not show. This is no full check: nothing here says that an invoice is right."""

    profile: str
    file: str
    number: Optional[str]
    date: Optional[str]
    currency: Optional[str]
    total: Optional[str]
    due: Optional[str]
    rules: int
    broken: List[BrokenRule]
    differs: List[str]


class _Invoiced(TypedDict):
    needs_review: bool
    invoice: InvoiceFindings
    look: List[Look]
    pages: int
    bytes: int
    notes: List[str]


class InvoicedData(_Invoiced):
    """A PDF with an invoice in it, in `data`."""

    data: "builtins.bytes"


class InvoicedFile(_Invoiced):
    """The same, at `output`."""

    output: Path


class InvoiceDraftData(_Invoiced):
    """One whose page and XML do not agree, or whose XML breaks a rule, as `draft=True` asks for it: `needs_review` is true."""

    draft: "builtins.bytes"


class InvoiceDraftFile(_Invoiced):
    """The same, at the path that `draft_output` gave."""

    draft_output: Path


class _FieldPlace(TypedDict):
    page: Optional[int]
    box: List[float]


class FieldPlace(_FieldPlace, total=False):
    """Of a radio button: the value that it stands for, and what the page says beside it."""

    value: str
    words: str


class _Field(TypedDict):
    name: str
    type: str
    value: Union[str, List[str], None]
    required: bool
    read_only: bool
    label: Optional[str]
    places: List[FieldPlace]


class Field(_Field, total=False):
    allowed: List[str]
    shown_as: List[str]
    other_values: bool
    multiline: bool
    max_length: int
    default: str
    hidden: bool
    scripts: bool
    label_guessed: bool


class Form(TypedDict):
    """`xfa`: there is a second description of the form, which was not read. `signed`: it has a signature."""

    fields: List[Field]
    xfa: bool
    signed: bool


class TableSettings(TypedDict, total=False):
    """pdfplumber's names. A strategy is `auto` (the default here), `lines`, `lines_strict`, `text` or `explicit`."""

    vertical_strategy: str
    horizontal_strategy: str
    explicit_vertical_lines: Sequence[float]
    explicit_horizontal_lines: Sequence[float]
    snap_tolerance: float
    snap_x_tolerance: float
    snap_y_tolerance: float
    join_tolerance: float
    join_x_tolerance: float
    join_y_tolerance: float
    edge_min_length: float
    edge_min_length_prefilter: float
    min_words_vertical: int
    min_words_horizontal: int
    intersection_tolerance: float
    intersection_x_tolerance: float
    intersection_y_tolerance: float
    text_tolerance: float
    text_x_tolerance: float
    text_y_tolerance: float
    text_x_tolerance_ratio: float
    text_keep_blank_chars: bool
    text_use_text_flow: bool
    text_split_at_punctuation: Union[bool, str]
    text_expand_ligatures: bool
