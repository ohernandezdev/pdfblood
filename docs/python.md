# Python

`pip install pdfblood` gives the command `pdfblood` and a small package to use it from Python 3.9 or later. It has no
dependencies.

```python
import pdfblood

with pdfblood.open("warn-report.pdf") as pdf:
    for page in pdf.pages[:2]:
        for table in page.extract_tables():
            print(page.page_number, len(table), "rows, the first:", table[0][:4])
```

```text
1 37 rows, the first: ['Notice Date', 'Effective', 'Received', 'Company']
2 43 rows, the first: ['07/17/2015', '09/18/2015', '07/21/2015', 'Boeing Company']
```

- [Opening](#opening)
- [Pages](#pages), and large files
- [Text, words and characters](#text-words-and-characters)
- [Tables](#tables)
- [Markdown](#markdown)
- [Links](#links)
- [What needs OCR](#what-needs-ocr)
- [New files: merge, split, rotate, select pages](#new-files)
- [Smaller files](#smaller-files), [files with a password](#files-with-a-password)
- [Personal data](#personal-data): find it, and take it out
- [Tags for screen readers](#tags-for-screen-readers)
- [Images](#images)
- [Forms](#forms)
- [HTML to PDF](#html-to-pdf)
- [Errors and warnings](#errors-and-warnings)
- [Coming from pdfplumber](#coming-from-pdfplumber)
- [How it works](#how-it-works)

What each result holds, and how pdfblood decides, is in the [reference](reference.md): the package gives what the command
gives.

## Opening

`pdfblood.open` takes a path, the bytes of a file, or a file object opened in binary mode.

```python
import pathlib
import pdfblood

data = pathlib.Path("server-energy.pdf").read_bytes()
with pdfblood.open(data) as pdf:
    print(pdf.page_count, pdf.encrypted)
```

```text
1 False
```

| Argument | |
|---|---|
| `pages=[1, 5]` | only these pages, numbered from 1 |
| `password="..."` | for an encrypted file; the command's `PDFBLOOD_PASSWORD` is not looked at |
| `compat="pdfplumber"` | what pdfplumber gives, where pdfblood by default gives [something better](reference.md#behaviour-and---compat-pdfplumber) |
| `max_memory="512M"` | the most memory that reading this file may take |
| `jobs=1` | how many threads may read text and Markdown of a long file |

Use it in a `with` statement, or call `pdf.close()`.

A long file, from 8 pages on, is read by up to 3 threads when its text or Markdown is asked for and it is given as a path: that is two to three times as fast and takes 1.6 to 1.7 times the memory.
`jobs=1` keeps it to one thread. A file given as bytes, and a named pipe, are always read by one.

## Pages

`pdf.pages` has a length, takes indices and slices, and gives a `Page` for each. A `Page` is only a number until something is
asked of it: then its content is read, and only the last result of each kind is kept. So a file of thousands of pages takes no
more memory than a short one.

```python
import pdfblood

with pdfblood.open("warn-report.pdf") as pdf:
    last = pdf.pages[-1]
    print(last.page_number, last.width, last.height, last.rotation)
    words = sum(len(page.extract_words()) for page in pdf.pages)
    print(words, "words")
```

```text
16 792.0 612.0 0
7240 words
```

Going through the pages in order is fastest: one run of the program reads them all, some pages ahead of you.

`page.crop((x0, top, x1, bottom))` is the part of a page inside a box, and has the same methods. Coordinates are in points from
the top left corner.

```python
import pdfblood

with pdfblood.open("warn-report.pdf") as pdf:
    page = pdf.pages[0]
    print(page.crop((0, 0, page.width, 50)).extract_text())
```

```text
WARN Report*
Summary by Received Date
```

## Text, words and characters

```python
import pdfblood

with pdfblood.open("server-energy.pdf") as pdf:
    page = pdf.pages[0]
    print(page.extract_text()[:42])
    word = page.extract_words()[0]
    print(word["text"], round(word["x0"]), round(word["top"]), round(word["x1"]), round(word["bottom"]))
    print(len(page.chars), "characters")
```

```text
Table A4-12. Projected Average Volume Serv
Table 88 108 116 119
1726 characters
```

`extract_text(layout=True)` keeps the places of the words on the page. Both `extract_text` and `extract_words` take
`x_tolerance`, `y_tolerance`, `x_tolerance_ratio`, `keep_blank_chars`, `use_text_flow`, `split_at_punctuation` and
`expand_ligatures`, which mean what they mean in pdfplumber.

## Tables

`page.extract_tables()` gives the tables of a page, each a list of rows, each a list of cells. A cell is a string, or `None` where
there is none, such as under a heading that spans several columns. `page.extract_table()` gives the largest one, or `None`.

`page.continues_page` says that the first table of a page goes on from the last one of the page before. It raises when the tables of
the page cannot be read, and warns when those of the page before cannot. Nothing is joined for you:

```python
import csv
import sys
from typing import List

import pdfblood

with pdfblood.open("warn-report.pdf") as pdf:
    joined: List[pdfblood.Table] = []
    for page in pdf.pages:
        tables = page.extract_tables()
        if tables and page.continues_page:
            joined[-1] += tables.pop(0)
        joined += tables

print(len(joined), "tables, the first with", len(joined[0]), "rows")
csv.writer(sys.stdout, lineterminator="\n").writerows(joined[0][:3])
```

```text
2 tables, the first with 634 rows
Notice Date,Effective,Received,Company,City,No. Of,Layoff/Closure
06/22/2015,03/25/2016,07/01/2015,Maxim Integrated Product,San Jose,150,Closure Permanent
06/30/2015,08/29/2015,07/01/2015,McGraw-Hill Education,Monterey,137,Layoff Unknown at this time
```

Settings are given as in pdfplumber, in a dictionary:

```python
import pdfblood

with pdfblood.open("warn-report.pdf") as pdf:
    table = pdf.pages[0].extract_table({"vertical_strategy": "lines", "horizontal_strategy": "lines", "snap_tolerance": 4})
    print(len(table) if table else "no table")
```

```text
37
```

## Markdown

`pdf.extract_markdown()` gives the whole file, with a line `<!-- page 2 -->` before each page after the first;
`page.extract_markdown()` gives one page.

```python
import pdfblood

with pdfblood.open("server-energy.pdf") as pdf:
    print("\n".join(pdf.extract_markdown().splitlines()[2:7]))
```

```text
Improved operation scenario

| Volume servers in: | 2007 | 2008 | 2009 | 2010 | 2011 |
| --- | --- | --- | --- | --- | --- |
| Server closets | 1,505 | 1,580 | 1,643 | 1,673 | 1,689 |
```

Links to the web, mail addresses and telephones are in it; `links="all"` adds those to pages of the file, `links="none"` leaves all out.
Bold and italic text has its stars; `emphasis=False` leaves them out.

## Links

`page.links` lists where the links and buttons of a page lead, with the text under them and their boxes; `pdf.links()` has all
pages and the bookmarks. Nothing is opened, and a target is what somebody wrote into the file: look at it before you use it.

```python
import pdfblood

with pdfblood.open("bert-paper.pdf") as pdf:
    for link in pdf.pages[4].links + pdf.pages[5].links:
        if link["kind"] == "web":
            print(link["text"], "->", link["target"])
```

```text
https://gluebenchmark.com/faq -> https://gluebenchmark.com/faq
https://gluebenchmark.com/leaderboard -> https://gluebenchmark.com/leaderboard
```

The fields and kinds are in the [reference](reference.md#links).

## What needs OCR

pdfblood does no OCR; it says which pages need it. `pdf.inspect()` looks at every page, `page.inspect()` at one, and with `look=True`
also inside the pictures. `pdf.info()` has the sizes and rotations of all pages.

```python
import pdfblood

for name in ("inbox/invoice.pdf", "inbox/annual-report-scan.pdf"):
    with pdfblood.open(name) as pdf:
        for page in pdf.inspect()["pages"]:
            print(name, page["page"], page["kind"], [area["reason"] for area in page["ocr_areas"]])
```

```text
inbox/invoice.pdf 1 text []
inbox/annual-report-scan.pdf 1 scan ['unread_picture']
```

## New files

`merge`, `split`, `rotate` and `select_pages` make new PDFs. A source is a path, bytes or a file object, as for `open`, and is never
changed.

```python
import pdfblood

both = pdfblood.merge(["server-energy.pdf", ("warn-report.pdf", "1-2")], "both.pdf")
print(both)

turned = pdfblood.rotate(both, 90, pages=1)
last_first = pdfblood.select_pages(turned, keep=[3, 1])
with pdfblood.open(last_first) as pdf:
    print([page.rotation for page in pdf.pages])
```

```text
both.pdf
[0, 90]
```

With an output the file is written and its path comes back; without one the PDF comes back as bytes. A file that is there already
raises `FileExistsError` unless you say `overwrite=True`. Pages are a number, a list of numbers, or a string as the command takes it:
`"1-3,8-"`, and `"z-1"` for all of them backwards.

| Function | |
|---|---|
| `merge(sources, output)` | one PDF of several; a source with only some of its pages is a pair, `(source, pages)` |
| `rotate(source, by, output, pages=...)` | turns pages clockwise by 90, 180 or 270 degrees |
| `select_pages(source, output, keep=...)` | these pages, in this order; or `drop=...`, all but these |
| `split(source, directory)` | one file for each page; `every=4`, `ranges=["1-3", (4, 9)]` or `bookmarks=True` for other parts |

```python
import pdfblood

for part in pdfblood.split("attention-paper.pdf", "chapters", bookmarks=True)[1:4]:
    print(part["output"].name, part["first_page"], part["last_page"], part.get("title"))

pages = pdfblood.split("attention-paper.pdf")
print(len(pages), pages[0]["data"][:5])
```

```text
attention-paper-02-05.pdf 2 5 Introduction
attention-paper-06.pdf 6 6 Why Self-Attention
attention-paper-07.pdf 7 7 Training
15 b'%PDF-'
```

What goes along and what is left out, such as bookmarks to pages that are not taken, is in the
[reference](reference.md#merge-split-rotate-pages). What is left out is said with a warning: here, that tags for accessibility
were, and that links to pages in other parts lead nowhere now.

## Smaller files

`compress(source, output)` writes a smaller PDF, never a larger one, and says what was done.

```python
import pdfblood

small = pdfblood.compress("attention-paper.pdf", "small.pdf")
print(small["output"], f"{small['bytes'] / small['bytes_before']:.0%}", "pictures_with_less_detail" in small)

screen = pdfblood.compress("bert-paper.pdf", for_="screen")
print(screen["data"][:5], "pictures_with_less_detail" in screen)

try:
    pdfblood.compress("attention-paper.pdf", "tiny.pdf", max_size="100KB")
except pdfblood.PdfbloodError as error:
    print(error.code)
```

```text
small.pdf 72% False
b'%PDF-' True
limit_exceeded
```

Without `for_` and `max_size` nothing that is seen or read is lost. The result has `bytes_before` and `bytes`, the same by kind (`pictures`, `fonts`, `content`, `other`), `notes` on what was
left out, and `pictures_with_less_detail` with their `count`, `pixels_per_inch` and `quality`. The path is in `output`, or the bytes in `data`.

| Argument | |
|---|---|
| `for_` | `"screen"` brings pictures to about 150 pixels an inch, `"print"` to 300; print in them keeps the pixels that it needs. `"archive"` changes no picture, takes longer and saves a little more |
| `max_size` | `"5MB"`, `"800KB"` or bytes: the best pictures with which the file is not larger. When it cannot be had safely, nothing is written and the exception says how small the file gets |
| `dry_run` | `True` writes nothing and only tells what would come of it |
| `password` | that of an encrypted file, which the new one keeps |
| `decrypt` | `True` writes an encrypted file without its encryption |
| `break_signatures` | `True` goes on with a signed file, whose signatures do not hold afterwards; else it is refused |

What makes a file smaller, and what is never touched, is in the [reference](reference.md#compress).

## Files with a password

```python
import pdfblood

password = "correct horse battery staple"
print(pdfblood.encrypt("inbox/invoice.pdf", "locked.pdf", password=password))

try:
    pdfblood.open("locked.pdf")
except pdfblood.PasswordError as error:
    print(error)

with pdfblood.open("locked.pdf", password=password) as pdf:
    print(pdf.pages[0].extract_text().splitlines()[0])

print(pdfblood.decrypt("locked.pdf", password=password)[:5])
```

```text
locked.pdf
the document needs a password
Kraxi Systems, Inc.
b'%PDF-'
```

`encrypt` writes AES-256 as PDF 2.0 has it. Without the password the file does not open, in pdfblood either. A password has 1 to 127 bytes of UTF-8 and no line break or other control
character. What is good to know, such as that a password is easy to guess, is a `PdfbloodWarning`. A file that needs a password already is refused: `decrypt` it first. Signed files are refused too, unless you say `break_signatures=True`.

- `allow` is what readers are asked to let people do: `"none"`, `"all"`, or some of `["print", "copy", "change", "notes", "forms", "pages"]`. **This is a request and no protection**: who can
  open the file can do everything with it.
- `owner_password` is a second password, for who may change that. It opens the file as well.
- What encryption hides and what it does not is in the [reference](reference.md#encrypt-decrypt).

**Where the password goes.** These functions, and `compress`, hand it to the program through its standard input: it is not among the arguments or in the environment of the process, where others could see it,
and in no message or exception, nor in the variables of its frames that belong to this package. The memory in which it was sent is overwritten when the call ends; the string is yours, and Python
cannot overwrite it. When you give the PDF as bytes, both go the same way, and nothing of either is written to a disk but the output. `open`, `merge` and the
others take `password` too, and hand it over in the environment of the program, which other programs of the same user can read as long as it runs.

**No new file after an exception.** When one of these three functions raises, whatever the reason, there is nothing at the output that was not there before: also after Ctrl+C, and when you turn
warnings into exceptions. With `overwrite=True` the old file stays when something is missing and your filter for warnings makes an exception of each `PartialWarning`. Else either the old file is there or, when the new one had taken its place, that one, whole: after an exception from `decrypt` this can
be the file without its password. A file that somebody else has put there meanwhile is never removed.

## Personal data

```python
import pdfblood

clean = pdfblood.redact("inbox/invoice.pdf", "clean.pdf", texts=["John Q. Doe", "Lucy Irwin"], mark="label")
print(clean["output"], clean["marks"], clean["not_found"])
```

```text
clean.pdf 2 []
```

`redact` writes a new file without what you name: the text itself goes, not only its look. The new file is read again and searched before you get it. **When something may be left in it, the call fails**, with a
`NeedsReviewError`, and nothing is written: neither at the output nor anywhere else. That is so when a surname still stands alone, for example, since only a person can tell whether it is the same one:

```python
import pdfblood

try:
    pdfblood.redact("inbox/invoice.pdf", "clean-2.pdf", texts=["Peter Kraxi"])
except pdfblood.NeedsReviewError as error:
    for one in error.look:
        print(one["kind"], one["why"], "on page", one["page"], one["count"])
```

```text
error alone on page 1 3
warning words on page 1 2
warning missing on page None 1
```

`look` says at what a person has to look, for each page: the reason (`why`, a word from a [list](reference.md#redact)), the boxes, the numbers of the texts, and which of their `words` still stand there,
`texts[word["text"] - 1][word["from"]:word["to"]]`. What has the `kind` `"error"` made the call fail; a `"warning"` is good to know. Name what has to go as well, and call again.

- **For whoever looks**, ask for the file as a draft. `draft_output="drafts/clean-2.pdf"` writes it there, best into a folder of its own, and `draft=True` gives its bytes back as `draft`. Then the call does not
  fail when something may be left: `needs_review` is true in the result, which has neither `output` nor `data`.
- **An older file at the output is yours and stays** when the call fails, also with `overwrite=True`. So take the `output` that the result gives, and a new name for each paper.
- **Texts that are found nowhere** are no failure, since one list can be for many papers. They are a warning, for each call, and `not_found` has their numbers, from 1. With a list for one paper add a line:
  `if clean["not_found"]: raise ValueError(f"not found: {clean['not_found']}")`.
- **A result is no promise** that nothing personal is left. `notes` says more, such as on which pages there are pictures, whose text cannot be read.
- Without an output the new file is in `data`. The exception has no bytes, no path and no text of the paper, so it can go into a log, with its traceback, and it comes whole out of a pool of processes.
- The command `pdfblood redact` differs on purpose: it writes the file that needs a look at `-o`, with the status 6, unless `--draft` names another place.

| Option of `redact` | |
|---|---|
| `texts` | names and other texts, in all the [forms](reference.md#redact) in which papers write them |
| `finds` | what `pii` gave for the same file, whole or with only some of its `findings` |
| `areas` | `[(1, (72, 90, 300, 110))]`: all in a box, in points from the upper left corner, the pixels of pictures too |
| `profile`, `types`, `sure`, `unexplained` | what `pii` would find with them. `unexplained` takes everything of which nothing says that it is harmless, as `--strict` of the command does |
| `under_boxes` | all that lies under something opaque, in files that were blacked out by drawing |
| `everywhere` | also places where a value may mean something else, and longer words that hold a text |
| `mark` | `"black"`, `"label"` for the kind, such as `[SSN]`, or a word of your own |
| `keep_last`, `keep_places`, `dry_run` | 1 to 4 letters at the end stay; nothing else on the page moves; nothing is written and you only hear what would go. Whether something would be left is not known then, for that takes the finished file |
| `draft_output`, `draft` | where a file goes that a person has to look at first; see above |

**To find what there is** in a paper, take `pii`:

```python
import pdfblood

found = pdfblood.pii("inbox/invoice.pdf")
for one in found["findings"][1:3]:
    print(one["type"], one["value"], "on page", one["page"], one["sure"])
```

```text
name J*** Q***. D*** on page 1 medium
address *** C*** L*** S*** B*** on page 1 medium
```

It lists what it takes for personal data, for a person who checks it. It misses things, and takes some for what they are not; its rules are made for papers of the United States in English. `pii` takes `texts`,
`profile`, `types`, `sure`, `unexplained` and `pages`, and with `show=True` gives the values whole. Both take `max_memory`, such as `"512M"`, for papers from strangers;
for a limit of time run them in a process of their own, with which the program ends. The [reference](reference.md#pii) says what each find holds. What is left of the list after you have gone through it
goes to `redact` as `finds`.

**Where the texts go.** They are handed to the program through its standard input, and stand in no argument, no environment, no message and no exception, nor in the variables of its frames that belong to
this package: what is said of one gives its number in your list, from 1. The paper itself, when you give it as bytes, and `mark` are in these frames; `mark` is
an argument too, which other users of the computer can see: put no initials into it.

## Tags for screen readers

`tag` puts a structure into a PDF that has none, so that a screen reader finds headings, lists, tables and the order. **It does not make a PDF accessible.** Listen to the new file, and compare it with the original, before you give it to
somebody: a file can be heard worse than before. What it finds, and what it does not, is in the [reference](reference.md#tag).

What a program cannot know it asks, and what it is not certain of it says. While a question is open or a doubt not accepted, **the call fails**, with a `NeedsReviewError`, and nothing is written:

```python
import pdfblood

try:
    pdfblood.tag("server-energy.pdf", "tagged.pdf")
except pdfblood.NeedsReviewError as error:
    for one in error.look:
        if one["kind"] == "error":
            print(one["why"], "on page", one["page"])
```

```text
title on page None
merged on page 1
```

Here the file has no title, and a table has cells over several columns, of which a person has to see whether they are read with the right heads. Answer, name what you have looked at, and call again, with the `input_sum` of the exception, which says for which file the answers are:

```python
import pdfblood

try:
    pdfblood.tag("server-energy.pdf", "tagged.pdf")
except pdfblood.NeedsReviewError as error:
    # a person sees `error.look`, and answers
    done = pdfblood.tag("server-energy.pdf", "tagged.pdf", title="Projected energy use of servers", accept=["merged"], input_sum=error.input_sum)
    print(done["output"], done["checker"], done["tags"]["tables"])
```

```text
tagged.pdf passes 2
```

- **A question about a picture, a field or a note has a `number`**, a page and `boxes` in `look`. `alt={1: "The harbour in 1911", 2: ""}` answers by it; an empty text says that a picture is only decoration. The numbers stay the same as long as the file does. Give `input_sum` back with the
  answers: then none is taken for another file. Without it they go by their numbers, also to other pictures when the file has changed. `dry_run=True` gives the questions and `input_sum` too; it writes nothing and does not fail.
- **`accept` is for doubts that somebody has looked at in this file.** A program that accepts all of them for all files throws away what they are for.
- **A file that a checker refuses comes back all the same**, when that is all: a font is not in the file, for example, and nobody can answer that. **It does not pass PDF/UA.** Then `checker` is `"refused"`, `refused` says what and on which pages, and there is a warning. Where PDF/UA has to hold,
  look at `checker`: only `"passes"` is good, and a checker has the last word.
- `draft=True` and `draft_output` give the file to whoever looks or listens, as with [`redact`](#personal-data): `needs_review` is then `True` in the result. An older file at the output stays when the call fails or the file is a draft. When something is damaged or missing (`why` is `other` or `untagged`), no answer mends that, and only a draft gives the rest.
- **A file that has tags** is copied, and `copied` says so; when something is wrong with them the call fails. It does so too with answers that say something else than the file, as none is taken: `look` has them as `unused`. `replace=True` takes them out and makes new ones.
- The message of the error has no word of the file and can go into a log. `look` can have some: in `name`, `suggestion` and `quotes`. `command` of the error is `"tag"` here and `"redact"` there; `marks` and `not_found` are for `redact`, and 0 and empty here.
- The command `pdfblood tag` differs on purpose: it writes the file with its questions and doubts to `-o`, unless `--draft` names another place, and ends with the status 6, also when only a checker refuses the file.

## Images

`extract_images(source, directory)` writes the pictures that the pages draw, each once, and tells where they stand. Without a directory
their bytes are in `data`. `pages` and `min_size` (`100`, or `(200, 50)`) leave some out.

```python
import pdfblood

for image in pdfblood.extract_images("attention-paper.pdf", "pictures"):
    if image["path"]:
        print(image["path"].name, image["format"], image["width"], image["height"], "on page", image["places"][0]["page"])
```

```text
p003-01.png png 1520 2239 on page 3
p004-01.png png 445 884 on page 4
p004-02.png png 835 1282 on page 4
```

A picture that cannot be read has `None` for its path or data, and its `error` says why; it is a `PartialWarning` too.

## Forms

`read_form` gives the fields of a form, and `fill_form` a copy with values in them.

```python
import pdfblood

form = pdfblood.read_form("medicare-forms.pdf")
for field in form["fields"][7:11]:
    print(field["name"], "|", field["type"], "|", field["value"], "|", field["label"])

answers = {"RadioButton6": "Off", "RadioButton7": "Female", "City 1": "Bergen"}
filled = pdfblood.fill_form("medicare-forms.pdf", answers, "filled.pdf")
print([field["value"] for field in pdfblood.read_form(filled)["fields"][7:11]])

try:
    pdfblood.fill_form("medicare-forms.pdf", {"City": "Bergen"})
except pdfblood.UsageError as error:
    print(error)
```

```text
RadioButton6 | radio | Male | Male
RadioButton7 | radio | Off | Female
Street Address 1 | text | None | Street address (or P.O. Box - include apartment number)
City 1 | text | None | City
['Off', 'Female', None, 'Bergen']
there is no field "City"; did you mean "City 1" or "City 2" or "City 3"?; nothing was written: a value was not accepted
```

- A checkbox takes `True` and `False` too, a list of several values a list. The form that `read_form` gave, with other values in it,
  is taken as well.
- All values are accepted, or nothing is written and the exception names each field whose value was not. A value that was refused is not in it, as it can be something about a person; a letter that no font has is, by itself.
- `flatten=True` makes the fields part of the page, with or without values. `font="font.ttf"` helps where the fonts of the form do not
  have a letter.
- Scripts of the form are not run, and signed files are only appended to: [reference](reference.md#form).

## HTML to PDF

`from_html(source, output)` makes a PDF from a page of HTML and CSS: an invoice, a report, a letter. There is no browser in it.

```python
import pdfblood

rows = "".join(f"<tr><td>{name}<td>{price:.2f}" for name, price in [("Oak shelf", 129.5), ("Brackets", 12)])
page = f"""<!doctype html><title>Invoice 17</title>
<style>@page {{ size: A5; margin: 15mm }} td {{ border: 1px solid; padding: 4px }}</style>
<h1>Invoice 17</h1><table>{rows}</table>"""

invoice = pdfblood.from_html(page.encode(), "invoice.pdf")
with pdfblood.open(invoice) as pdf:
    print(invoice, len(pdf.pages), pdf.pages[0].extract_table())
```

```text
invoice.pdf 1 [['Oak shelf', '129.50'], ['Brackets', '12.00']]
```

- A string is the path of a page; the page itself is given as bytes. Escape what you put into it: `html.escape(name)`.
- `paper="letter"`, `landscape=True` and `margin="20mm"` win over the `@page` rules of the page.
- `scale=0.8` prints the content smaller, from 0.1 to 2. `header` and `footer` are pieces of HTML for the top and the foot of every page, over its margins: elements with the class
  `pageNumber`, `totalPages`, `title` or `date` are filled in, and each text needs a `font-size`.
- `tagged=True` writes the structure of the page into the PDF, for screen readers. `pdf_ua=True` also keeps to PDF/UA-1, the standard that laws on
  accessibility ask for; a page that lacks what this needs, such as a `<title>`, is refused, and the exception says what.
- `pdf_a="3b"` makes a file for archives, `attach` puts files into it, and `invoice` the XML of an electronic invoice: [see below](#archives-electronic-invoices-and-files-inside-a-pdf).
- Pictures, fonts and style sheets are read from the folder of the page and below it, and from the folders of `allow`. For a page given as
  bytes that folder is `base`, or the current directory: name an empty one when the page comes from somebody you do not trust.
- Nothing comes from the network, and scripts do not run. What is missing from the PDF is a `PartialWarning`, what only looks different a
  `PdfbloodWarning`: [what is supported](reference.md#from-html).

## Archives, electronic invoices and files inside a PDF

**For archives.** `from_html(page, pdf_a="3b")` makes a PDF/A, which holds all that it needs to look the same later: `"2b"`, `"2u"`, `"2a"`, `"3b"`, `"3u"` or `"3a"`, as the [reference](reference.md#from-html) says. A page that has what this forbids,
such as a character that no font has, is refused with a `PdfbloodError` whose message says what and where. Ask the archive or the office which kind it takes.

**Files go in** with `attach`, a list: each is a path, or a dict such as `{"name": "items.csv", "data": b"..."}`. `type` (`"text/csv"`) is taken from the ending of the name without one, and `relation` says what the file is to the page: `"data"`, `"source"`, `"alternative"`, `"supplement"` or `"unspecified"`.

**An electronic invoice** is the page for people and the same invoice as XML for programs, in one PDF, for Factur-X and ZUGFeRD, also with the XRechnung profile. The XML comes from the program that writes your invoices, in the syntax CII; pdfblood does not make it.
`invoice` takes it as a path, as bytes, or as a string that begins with `<`:

```python
import pdfblood

xml = """<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
    xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
    xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocumentContext><ram:GuidelineSpecifiedDocumentContextParameter>
    <ram:ID>urn:factur-x.eu:1p0:minimum</ram:ID>
  </ram:GuidelineSpecifiedDocumentContextParameter></rsm:ExchangedDocumentContext>
  <rsm:ExchangedDocument><ram:ID>17</ram:ID><ram:TypeCode>380</ram:TypeCode>
    <ram:IssueDateTime><udt:DateTimeString format="102">20270105</udt:DateTimeString></ram:IssueDateTime>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>
    <ram:ApplicableHeaderTradeAgreement>
      <ram:SellerTradeParty><ram:Name>Oak and Sons</ram:Name>
        <ram:PostalTradeAddress><ram:CountryID>FR</ram:CountryID></ram:PostalTradeAddress>
        <ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">FR11123456782</ram:ID></ram:SpecifiedTaxRegistration>
      </ram:SellerTradeParty>
      <ram:BuyerTradeParty><ram:Name>Ada Lovelace</ram:Name></ram:BuyerTradeParty>
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeDelivery/>
    <ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:TaxBasisTotalAmount>120.00</ram:TaxBasisTotalAmount>
        <ram:TaxTotalAmount currencyID="EUR">24.00</ram:TaxTotalAmount>
        <ram:GrandTotalAmount>144.00</ram:GrandTotalAmount><ram:DuePayableAmount>144.00</ram:DuePayableAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>"""
page = """<!doctype html><html lang="en"><title>Invoice 17</title><h1>Invoice 17</h1><p>5 January 2027, Oak and Sons, FR11123456782
<table><tr><td>Oak shelf<td>120.00<tr><td>Tax<td>24.00<tr><td>To pay<td>144.00 EUR</table>"""

done = pdfblood.from_html(page.encode(), "invoice-17.pdf", invoice=xml)
found = done["invoice"]
print(done["output"], found["profile"], found["rules"], "rules looked at,", len(found["broken"]), "broken")

for file in pdfblood.attachments("invoice-17.pdf"):
    print(file["file_name"], file["bytes"], "bytes,", file["invoice"])

# somebody has changed the page, and not the XML
try:
    pdfblood.from_html(page.replace("144.00", "141.00").encode(), "invoice-18.pdf", invoice=xml)
except pdfblood.NeedsReviewError as error:
    print(str(error).split(". ")[0])
    for one in error.look:
        print(one["why"], "|", one["text"])
```

```text
invoice-17.pdf MINIMUM 18 rules looked at, 0 broken
factur-x.xml 1850 bytes, MINIMUM
the page and the XML of the invoice do not agree in 1 place; so there is no new file
differs | the page and the invoice do not agree: the total with tax is 144.00 in the XML, and does not stand on the page
```

- **The result is a dict** when there is an `invoice`: the PDF in `data`, or its path in `output`, and what was found beside it. `invoice` of it has the `profile`, the `number`, `date`, `currency`, `total` and `due` of the XML, how many `rules` were looked at, those that are `broken` (`rule`, `text`, `line`), and
  in `differs` what the XML says and the page does not show.
- **When the page and the XML do not agree, or the XML breaks a rule, the call fails** with a `NeedsReviewError`, and nothing is written; an older file at the output stays. `look` and `invoice` of the exception say what it is. Its message and its traceback have the names of the rules and no figure of the invoice, so they can go into a log. `look` and `invoice` cannot.
  XML that is no invoice, or of an unknown profile, is a `PdfbloodError`, whose message can name an element or the profile.
- **`draft=True` and `draft_output`** give the PDF all the same, as with [`redact`](#personal-data), for whoever looks at it: `needs_review` is then `True`, and there is a `PdfbloodWarning`, which has no figure either: `look` of the result has all. What may be right is there with the `kind` `warning`, such as a date that can be read both ways. Words in pictures and drawings are not read, for example, so a page can be right that seems to lack a total.
- **This is no full check.** The standards have more rules, lists of codes and an order of the elements that are not looked at, and nothing that comes back says that an invoice is valid. A validator of the network or the office that takes it has the last word.

**Files come out** with `attachments(source)`: each with its bytes in `data`, its `type`, `relation` and `description`, the `page` that it is pinned to (`None` for the whole document), and the profile under `invoice` when it is one. Nothing is opened or run, and nothing is written to a disk.

- **`name` is what a stranger wrote**, and can be `../../.bashrc`: never make a path of it. `file_name` is a name that every system takes, made of letters, figures, `-`, `_` and `.` of it, without a folder, and another one for each file.
- `attachments(source, "files")` writes them into that directory, under their `file_name`, and gives their `path` in the place of `data`.
- **A small PDF can hold gigabytes**, and without a directory they are all in your memory at once. On a server name the most that they may have together: `max_memory="200M"`. Else what one PDF may unpack is the limit, some two gigabytes.
- A file that is damaged or missing has `whole` false, and what can be read of it in `data`, or `None`; there is a `PartialWarning`.

## Errors and warnings

A file or a page that cannot be read raises an exception.

| Exception | When |
|---|---|
| `pdfblood.PdfbloodError` | the file is not a PDF, too damaged or too big; `code` says which, `page` where |
| `pdfblood.PasswordError` | it is encrypted, and the password is missing or wrong |
| `pdfblood.UsageError` | a setting, a page number, a crop box or the value of a field does not fit; it is a `ValueError` too |
| `pdfblood.OutputExistsError` | there is a file already where the output is to go; it is a `FileExistsError` too |
| `pdfblood.NeedsReviewError` | `redact`, `tag` or `from_html` with an `invoice` made no file: something may be left in it, is open or in doubt, or does not agree, and a person has to look first. `command` says which of them |
| `FileNotFoundError`, `PermissionError`, ... | as for any file |

All but the last are `PdfbloodError`. What can be read of a damaged file is given, and what is missing is said with a Python
warning, once for each file and trouble: `pdfblood.PartialWarning` when something is missing, and its parent
`pdfblood.PdfbloodWarning` for what is good to know. `pdf.messages` lists them too.
When you turn warnings into exceptions, a file that was being written is there all the same, but for [`compress`, `encrypt`, `decrypt`](#files-with-a-password), [`redact`](#personal-data),
`from_html` with an [`invoice`](#archives-electronic-invoices-and-files-inside-a-pdf), and [`tag`](#tags-for-screen-readers), where that a checker refuses the file is such a warning.

```python
import warnings

import pdfblood

# half a file should stop this program instead of passing for a whole one
warnings.simplefilter("error", pdfblood.PartialWarning)

try:
    pdfblood.open(b"this is not a PDF")
except pdfblood.PdfbloodError as error:
    print(error.code, "-", error)

with pdfblood.open("warn-report.pdf") as pdf:
    text = "\n".join(page.extract_text() for page in pdf.pages)
    print(len(text), "characters,", len(pdf.messages), "messages")
```

```text
invalid_pdf - not a PDF: it has no objects
56674 characters, 0 messages
```

A call gives its whole result or an exception, never a part as if that were all. A path is read again when more is asked for; when there is another file by
then, that is a `PdfbloodError` with the code `io_error`, and never a mixture of both.

What is wrong with a page is said when the page is read. What is good to know about the pages read in one run comes with the last
of them, so it can be missed by who stops halfway.

## Coming from pdfplumber

Change the import, and these work as you know them:

```python
import pdfblood as pdfplumber

with pdfplumber.open("warn-report.pdf") as pdf:
    first = pdf.pages[0]
    print(first.page_number, first.width, first.bbox)
    print(first.extract_table({"vertical_strategy": "lines"})[1][3])  # type: ignore[index]
    print(first.crop((300, 0, 500, 60)).extract_words()[0]["text"])
```

```text
1 792.0 (0.0, 0.0, 792.0, 612.0)
Maxim Integrated Product
WARN
```

`open` (with `pages` and `password`), `pdf.pages`, `page.page_number`, `width`, `height`, `bbox`, `rotation`, `crop`, `chars`, `extract_text`,
`extract_words`, `extract_table`, `extract_tables`, `flush_cache` and `close`. What is different:

- Tables, columns, rotated text and more are read by [other rules](reference.md#behaviour-and---compat-pdfplumber) unless you say
  `compat="pdfplumber"`. Tables without lines are found by default.
- A word has `text`, `x0`, `x1`, `top` and `bottom`; a character has `size` and `upright` too. There is no `doctop`, `fontname` or colour.
- There are no lines, rectangles, curves, images, annotations or links, no `metadata`, no `find_tables`, `search`, `filter`, `within_bbox` or
  `to_image`.
- A setting that is not known is an error. `explicit_vertical_lines` takes numbers only.
- `open(pages=...)` with a page that the file does not have is an error; pdfplumber leaves it out.
- A crop box that is not inside the page is noticed when its content is read, not by `crop`.
- What is missing from a damaged file is said, as above.

## How it works

The package holds the pdfblood program and runs it for each file. That costs about a millisecond, and what a file does to the
program stays there: memory, time and faults are its own, and your process gets an exception. Bytes go through a pipe. Only `merge`
with several of them, `fill_form` with bytes, `from_html` with a `header`, a `footer`, or what you give as text or bytes in `attach` and `invoice`, and `split` and `extract_images` without a directory use a private temporary folder, which only your user can open and
which is gone when they return; after SIGTERM or KILL in the middle of such a call it stays. The program is told how many bytes will come: when your process is ended while it sends them, nothing is written,
and an older file at the output stays. Reading in several threads works, and threads do run side by side, because the work is done outside Python.

`pdfblood.find_program()` gives the path of the program, `python -m pdfblood` runs it, and the environment variable
`PDFBLOOD_BINARY` names another one to use.

The package is typed (`py.typed`): `pdfblood.Word`, `Char`, `Table`, `TableSettings`, `Info`, `Inspection`, `Form` and the others name what goes in
and comes out.
