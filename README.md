# pdfblood

One native command that inspects PDF files and extracts text, words and tables, made for pipelines and coding agents.
Linux x86-64. Written in [Blood](https://github.com/anomalyco/blood); the only thing to install is the binary.

```sh
pdfblood text report.pdf                     # text, page by page
pdfblood tables --csv report.pdf             # ruled tables as CSV
pdfblood markdown report.pdf                 # headings, paragraphs, lists, tables
pdfblood inspect inbox/ --recursive          # which pages are text, scans or empty
pdfblood text --jsonl --jobs 8 inbox/        # one JSON record per page
curl -s https://example.org/a.pdf | pdfblood words --json -
```

## Build

Needs the Blood compiler named in `.blood-version` and Clang 16 or later.

```sh
scripts/build.sh          # writes ./pdfblood
```

## Commands

```
pdfblood text     FILE... [--pages SPEC] [--json|--jsonl] [--layout] [--crop BOX] [--set name=value]...
pdfblood words    FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX] [--set name=value]...
pdfblood tables   FILE... [--pages SPEC] [--json|--jsonl|--csv] [--strategy NAME] [--crop BOX] [--set name=value]...
pdfblood chars    FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX]
pdfblood markdown FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX] [--set name=value]...
pdfblood inspect  FILE... [--pages SPEC] [--json|--jsonl]
pdfblood info     FILE... [--jsonl]
pdfblood --licenses | --version | --help
```

- `FILE` is a PDF, a directory (its `.pdf` files by name; `--recursive` goes further down) or `-` for standard input,
  which can be named once. In a directory, a `.pdf` name that is not a regular file is reported, not opened, and links
  to directories are not followed (which is said).
- In output and messages, control characters and bytes that are not UTF-8 in a file name are written `\xHH`, and a
  backslash is doubled, so that two files never look alike.
- `--jobs N` reads several files at the same time (default: the CPU count, at most 8). The output is always in input
  order and does not depend on `N`.
- `SPEC` is `1,3-5,8-`; `z` or `end` is the last page. `BOX` is `x0,top,x1,bottom` in output coordinates.
- `--set` takes pdfplumber's setting names (`x_tolerance`, `snap_tolerance`, `vertical_strategy`, `text_layout`, ...).
- A password is read only from the environment variable `PDFBLOOD_PASSWORD`.

## Output

`--json` prints one object per file (`{"pages":[{"page":1,"text":"..."}]}`); with several files, one line each with a
`file` field. `--jsonl` prints one record per page, `{"file", "page", "result", "error"}`, as soon as it is ready. A file
that cannot be read gives a record with `"page": null` and does not stop the others.

Nothing is dropped silently: a page that could not be read completely carries an `error` and the run ends with status 6.
That covers a page using anything that cannot be read (a font or a part of it, a form, an image, resources), a stream the
file ends in or whose checksum does not match, and objects or content holding bytes no PDF writer puts there. A change
that leaves the file well formed, such as a letter lost inside a string, cannot be told from the original.

| Status | Meaning |
|---|---|
| 0 | ok (a closed output pipe also ends quietly with 0) |
| 1 | the output could not be written |
| 2 | wrong usage |
| 3 | a file cannot be read |
| 4 | not a readable PDF, or too big |
| 5 | encrypted and not opened |
| 6 | the run finished but something is missing |

With several files the status is 0 if all went well, 6 if something failed but something was produced, and the first
failure's status if nothing was.

## Behaviour, and `--compat pdfplumber`

`--compat pdfplumber` gives what pdfplumber 0.11.11 gives with default settings. Without it, the following rules apply
where pdfplumber differs from what a reader of the page would expect. `--compat NAME[,NAME]` turns single rules off.

| Rule | Default behaviour |
|---|---|
| `gap` | the gap that splits words follows the size and letter spacing of each line, not a fixed 3 pt; beside Chinese and Japanese characters it is wider, and labels set half a size apart stay whole |
| `columns` | `text` reads columns one after another |
| `direction` | rotated, upside-down and mirrored text reads in its own direction |
| `baseline` | subscripts and superscripts join their line; a superscript over a subscript stays apart; a footnote mark is a word of its own |
| `fake-bold` | glyphs drawn twice almost in place count once |
| `empty-glyph` | glyphs without text make no empty words |
| `exact-gap` | a gap equal to the tolerance does not depend on rounding |
| `char-spacing`, `quote-line`, `form-state`, `vertical-metrics`, `string-escapes`, `odd-hex`, `fill-F`, `cmap4` | as ISO 32000 and OpenType say (`Tc` after every glyph, `"` moves to the next line, forms inherit the text state, ...) |
| `base14-widths`, `symbol-encoding`, `missing-widths`, `missing-font`, `embedded-cmap`, `winansi-bullet`, `cid-fallback` | widths and characters from the file (or a stated estimate) where pdfplumber ignores them or has none |
| `page-origin`, `box-order` | the top left corner of the page is (0, 0), whatever the MediaBox |
| `crop-box` | text outside the CropBox is kept and said on standard error |
| `slanted-lines`, `thin-rects`, `invisible-shapes`, `open-border` | tables: no slanted rules, thick rules are one line, white shapes are not rules, rules without outer borders close |
| `prose-tables` | the text strategy does not cut words or turn prose into a table |
| `layout-rows` | `--layout` gives exactly as many lines as the page has |
| `scan-trailer`, `offset-recovery`, `stream-length`, `untyped-page` | damaged files: the newest revision wins, wrong offsets and lengths are recovered, untyped pages are kept |
| `cmap-resync` | a byte that breaks a multibyte code starts the next one instead of being dropped with it |

### Known differences under `--compat pdfplumber`

- CID to Unicode for the Chinese, Japanese and Korean collections comes from the publisher's `cid2code.txt`. For a few
  rare CIDs it gives another radical or compatibility character than pdfplumber's tables, or a character where
  pdfplumber prints `(cid:N)`; the obsolete WP-Symbol CMaps differ too.
- A file with damaged cross-reference data is rebuilt by scanning it, and fonts that pdfplumber then fails to read
  (`(cid:N)`) may be decoded.
- With the text strategy for tables, rotated cells holding glyphs without text can differ.
- A form's own `cm` no longer moves what is drawn after the form, which can change which tables are found.
- A damaged page is reported (exit 6) even where the text is the same as pdfplumber's.

## inspect

Each page is one of:

- `text`: 10 or more readable characters (or any, with images covering under half the page), or only text that cannot
  be decoded;
- `mixed`: readable text and images over half the page or more;
- `scan`: no readable text and images over 5 % of the page or more, or text drawn as shapes (200 filled curves);
- `empty`: none of these.

`needs_ocr` is true for scans, for pages whose text mostly cannot be decoded, for mixed pages with under 100 readable
characters, and for pages with a picture that looks like an unread page: black and white, grey or nearly as large as the
page, covering a fifth of it or more, with fewer than one readable character per 1000 square points over it (so a fax
header or a stamp does not hide a scan). JSON output lists the large pictures in `large_images`.

On pages labelled by hand, the kind was right on 98 of 108. `needs_ocr` was tuned on 65 pages and measured on 65 others:
right on 43; it missed 5 of 15 pages that needed OCR, all of them charts, screenshots or a captioned picture in colour
and none a scan, and raised 17 false alarms in 50, mostly drawings and pictures with no text at all. Missing a scan is
taken to be worse than a false alarm. Text in colour pictures smaller than the page is not detected.

## markdown

The page is taken apart into columns, framed boxes, tables, running headers and footers, and notes, and read in that
order. Three questions are answered by a score each instead of by rules: whether the text on both sides of a gutter is read
one side after the other or across, whether a line goes on in the paragraph above it, and whether a block is a title.
A score weighs 16 to 26 measures, such as how many lines stand level, how far apart they are, their size and weight against
what follows, and what the other blocks of the same style in the document look like. The weights were fitted to the tags of
public documents of governments and to pages marked by hand (`tools/fit_weights.py`). The levels of headings follow size,
weight, colour, capitals and section numbers over the whole document, of which up to 24 pages are read first, so a page
reads the same alone and with the others. Footnotes go to the end of the page, a paragraph goes on across columns, and text
in a typewriter face that is not prose is a code block. Right-to-left scripts, vertical writing and pages printed sideways
are read as written. Running headers and footers are kept, at the start and the end of the page.

No word of the page is left out, except text that cannot be seen (the text layer of a scan is kept), a word drawn again as
its own shadow, text outside the crop box, which is said on standard error, and the dots that lead across a table.

A page can hold text that runs across and text that runs down, as Japanese newsletters do: each is read by itself, whether
or not the font says it is for vertical writing, and the parts of one are put in their place among the other.

Where it falls short: formulas are linearised, and the labels of charts and drawings are listed as they lie. The parts of a
dense form, a poster or an advertisement can come in another order than a person would read them, and slanted text comes in
the order it was drawn. Names and headings of letters in large or bold type can be taken for headings, and titles set like
the text around them, or in capitals or bold in a document that is all bold, are missed.

How often it is right depends on the page. With weights fitted to other documents, the headings of newsletters, manuals and
reports from chosen publishers score 0.88 (F1), and those of pages drawn at random from the public web, with many forms,
advertisements and slides, 0.74. Of 56 such random pages, read whole by one person against the page, 22 were right, 30 had a fault such as a
missed heading or a paragraph cut in two, and 4 were poor. That includes tables. Small changes were made afterwards, and the
count was not repeated.

## Robustness

Input is treated as hostile: time, memory and recursion are bounded, a limit that leaves content out is reported, and a
file that changes while it is read gives a clean error. Files are read whole, up to 1 GiB. A file whose content unpacks
to far more than its size (2 GiB, or 100 times the file, of content to interpret) is read up to that point and each
further page says it was not read.

Memory: beyond its own size, the heaviest of the hostile inputs in `tools/hostile.py` takes under 190 MB, and that check
fails above 256 MB. With `--jobs N`, `N` files are worked on at once, so the bound is `N` times that; eight copies of the
heaviest input took 1.4 GB with `--jobs 8`. `--jobs 1` keeps it to one. The cryptography used to open
encrypted files is unaudited.

Not implemented: rendering, OCR, writing PDFs, the structure tree, annotations and form fields, certificate encryption.

## Speed

Every page of the 68 readable, unencrypted public test files (262 pages), one process per file, medians of 5 runs on an
AMD Ryzen 7 9800X3D (`scripts/bench.sh` reproduces it):

| | text | words | tables | largest peak memory |
|---|---|---|---|---|
| pdfblood | 0.18 s | 0.18 s | 0.16 s | 8.9 MB |
| pdfplumber 0.11.11 | 11.2 s | 11.2 s | 11.7 s | 58.0 MB |
| pdfplumber, already imported (import time not counted) | 7.2 s | 7.2 s | 7.9 s | |
| pdftotext 26.01 | 0.70 s | | | 20.5 MB |

Several files are read in parallel: with 8 jobs, 32 copies of a 300-page document took about 5 times less time than with one
job. A single file is read by one thread.

## Development

```sh
scripts/setup.sh          # Python packages for comparison and the public test files (pinned digests)
scripts/check.sh          # types, lints, tests, damaged input and parity with pdfplumber
scripts/bench.sh          # speed and peak memory
```

The scripts use the compiler in `PDFBLOOD_BLOOD_HOME` when that is set, and put `PDFBLOOD_RUN_PREFIX` (a memory or CPU
limiter) in front of heavy commands.

`scripts/gen_data.py` rewrites the tables under `src/data/` from their publishers' files.

## Licence

MIT, see `LICENSE`. Data and library notices that travel with the binary are in `THIRD_PARTY.md` and `pdfblood --licenses`.
