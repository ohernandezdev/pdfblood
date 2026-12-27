# pdfblood

One native command that inspects PDF files and extracts text, words and tables, made for pipelines and coding agents.
Linux on x86-64 and arm64, and macOS 15 or later on Apple silicon. Written in [Blood](https://github.com/anomalyco/blood); the only thing to install is one binary.

```sh
pdfblood read report.pdf                     # Markdown with tables, within an output limit: start here
pdfblood read report.pdf --find 'net debt'   # the lines with these words, and their pages
pdfblood text report.pdf                     # text, page by page
pdfblood tables --csv report.pdf             # tables as CSV
pdfblood markdown report.pdf                 # headings, paragraphs, lists, tables
pdfblood inspect inbox/ --recursive          # which pages are text, scans or empty
pdfblood text --jsonl --jobs 8 inbox/        # one JSON record per page
curl -s https://example.org/a.pdf | pdfblood words --json -
```

## Install

```sh
npx -y pdfblood read report.pdf              # run it without installing
npm install -g pdfblood                      # or install the command
```

The package holds the binaries; no install script runs and nothing else is downloaded. The Linux binaries are static:
they need no particular distribution or C library. The one for macOS uses
nothing but the system library. It is not notarized: npm installs it as it is, but one downloaded with a browser would be
stopped by Gatekeeper.

For coding agents there is a skill that says when and how to use pdfblood, and how to install it:

```sh
npx skills add ohernandezdev/pdfblood
```

## Build

Needs the Blood compiler named in `.blood-version` and Clang 16 or later.

```sh
scripts/build.sh          # writes ./pdfblood
scripts/package.sh        # writes the npm package, build/pdfblood-VERSION.tgz (see the script for what it needs)
```

## Commands

```
pdfblood read     FILE [--pages SPEC] [--find WORDS] [--max-bytes N]
pdfblood text     FILE... [--pages SPEC] [--json|--jsonl] [--layout] [--crop BOX] [--set name=value]...
pdfblood words    FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX] [--set name=value]...
pdfblood tables   FILE... [--pages SPEC] [--json|--jsonl|--csv] [--strategy NAME] [--crop BOX] [--set name=value]...
pdfblood chars    FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX]
pdfblood markdown FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX] [--set name=value]...
pdfblood inspect  FILE... [--pages SPEC] [--json|--jsonl] [--look]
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

## read

`read` is made for a reader with little room, such as a coding agent. It prints one file as Markdown, with a mark before
each page, and at most 25,000 bytes (`--max-bytes` changes that; 0 is no limit). A file that does not fit gives an
outline by page, the first pages, and the exact command that prints the following ones.

`--find` looks for words, in any case and with or without accents; `'a|b'` finds either. It prints the lines that hold
them with their pages, and the pages that say most about them whole when they are short. When no line has the words as
given, the closest lines are shown and said to be that. Matches in text that cannot be seen on the page are counted, not shown.

Pages that need OCR are named in the first lines and where they stand. The pictures of the pages that are printed are
looked into, as with `inspect --look`; pages of a long file that are not printed, and all of them with `--find`, are judged
as by `inspect` alone. Those of them that hold pictures and no text are named too, whatever the pictures look like.

What pdfblood says itself in Markdown is always a whole line `<!-- ... -->`; the first one of `read` names the file and its
number of pages. Those that start with `next:` can be run as they are: they are pdfblood again, on the same file, and give the
same in sh, dash, bash and zsh. After an error standard error has such a command as a plain line, `next: ...`, or a suggestion,
`try: ...`. For a file whose name cannot be quoted safely
in all of these (control or invisible characters, bytes that are not UTF-8, `\`, `<`, `>`), no command is given, and that is
said.

Nothing from the file can pass for such a line: in `read` and `markdown` every `<` of the text is written `&lt;`, which
Markdown shows as `<`. Characters that show nothing or change the direction of others are left out, other control characters
are written `\xHH`, and what was left out is said.

## Output

`--json` prints one object per file (`{"pages":[{"page":1,"text":"..."}]}`); with several files, one line each with a
`file` field. `--jsonl` prints one record per page, `{"file", "page", "result", "error"}`, as soon as it is ready. A file
that cannot be read gives a record with `"page": null` and does not stop the others.

In the plain forms, the lines that pdfblood adds (`==> FILE <==` between the texts of several files, `# page 1 table 1` over
a table) cannot come from the file either: a line of the file that starts so gets a backslash in front, and control
characters are written `\xHH`. The JSON forms give the text as it is, and so does CSV but for line breaks inside cells, which
become spaces (`--compat csv-lines` keeps them).

Nothing is dropped silently: a page that could not be read completely carries an `error` and the run ends with status 6.
That covers a page using anything that cannot be read (a font or a part of it, a form, an image, resources), a stream the
file ends in or whose checksum does not match, objects, character maps or content that no PDF writer would write that way,
fewer pages than the file says it has, and a file cut in the middle of an object or an update. A change that leaves the
file well formed, such as a letter lost inside a string, cannot be told from the original.

What is odd but complete is not reported as damage: an annotation that the file names and does not have, padding between
the parts of a page, or a character map with wrong counts whose characters are all there. Zeros in a string and operands to
spare are only damage where no checksum says that they were written so. Notes that a reader should know, such as text on
layers that are switched off, go to standard error and leave the status at 0. Each kind of note is said once for a file,
with its pages and how often. A name from the file, such as that of a font, stands in quotes there, short and without blanks.

| Status | Meaning |
|---|---|
| 0 | ok (a closed output pipe also ends quietly with 0) |
| 1 | the output could not be written |
| 2 | wrong usage |
| 3 | a file cannot be read |
| 4 | not a readable PDF, or too big |
| 5 | encrypted and not opened |
| 6 | the run finished but something is missing |
| 7 | pdfblood itself failed on a file: a fault to report; the other files were read |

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
| `right-to-left` | Hebrew and Arabic words are given in reading order, whichever way the file draws them |
| `baseline` | subscripts and superscripts join their line; a superscript over a subscript stays apart; a footnote mark is a word of its own |
| `fake-bold` | glyphs drawn twice almost in place count once |
| `empty-glyph` | glyphs without text make no empty words |
| `exact-gap` | a gap equal to the tolerance does not depend on rounding |
| `char-spacing`, `quote-line`, `form-state`, `vertical-metrics`, `string-escapes`, `odd-hex`, `fill-F`, `cmap4` | as ISO 32000 and OpenType say (`Tc` after every glyph, `"` moves to the next line, forms inherit the text state, ...) |
| `base14-widths`, `symbol-encoding`, `missing-widths`, `missing-font`, `embedded-cmap`, `winansi-bullet`, `cid-fallback` | widths and characters from the file (or a stated estimate) where pdfplumber ignores them or has none |
| `page-origin`, `box-order` | the top left corner of the page is (0, 0), whatever the MediaBox |
| `crop-box` | `text`, `words` and `markdown` leave out what lies outside the CropBox and say so on standard error; `chars` keeps it |
| `slanted-lines`, `thin-rects`, `invisible-shapes`, `open-border` | tables: no slanted rules, thick rules are one line, white shapes are not rules, rules without outer borders close |
| `auto-tables` | tables are found from rules, shading and the alignment of the text together (see [tables](#tables)); off, only ruled cells are, which is pdfplumber's `lines` |
| `prose-tables` | the text strategy does not cut words or turn prose into a table |
| `csv-lines` | with `--csv` a line break inside a cell is written as a space, so each row is one line; JSON keeps the breaks |
| `layout-rows` | `--layout` gives exactly as many lines as the page has |
| `annotations` | text that filled form fields, notes, stamps and signatures show is read in its place, once (see below) |
| `scan-trailer`, `offset-recovery`, `stream-length`, `untyped-page` | damaged files: the newest revision wins, wrong offsets and lengths are recovered, untyped pages are kept, and a page listed twice is read twice |
| `cmap-resync` | a byte that breaks a multibyte code starts the next one instead of being dropped with it |
| `one-byte-maps` | character maps that write one byte for a character, or the ends of a range in different lengths, are read |
| `inline-images` | an image inside the content ends where its size or its filter says, so what follows is not lost |
| `broken-flate` | of a page whose compressed content breaks off, the part before the break is read; it is still reported |
| `state-font` | a font set through a graphics state (`gs`) counts |
| `layers` | what is on a layer that is switched off when the file is opened is left out, and standard error says how much |

### Form fields and annotations

What a reader sees through an annotation is read as part of the page: its appearance is drawn like any other form, in the
state it is in (`/AS`), unless it is hidden or not for the screen. Pop-ups and the comments kept in them stay out, and
so do highlights and other marks over the page's own words. The borders of fields are not rules of tables. What the page
already reads in the same place, as in a flattened form, is not repeated.

- A field or note with a value and no text in its appearance (none at all, an empty one, or a picture) is laid out in
  Helvetica where a viewer would put it, and standard error says so. Values of password fields are left out.
- Characters that lie wholly outside the box of their annotation are hidden by it; they are left out, which is said.
- Where the appearance and the stored value differ (`1.460.289` for `1460289`), the appearance counts, and standard error
  says so when more than the way of writing differs. If the file asks viewers to draw its values anew (`/NeedAppearances`),
  the value is laid out and counts.
- A stamp, a note or a signature that lies over text of the page is read after that text, not mixed into its lines. A field,
  or a note in a gap, is part of the line it stands in.

### Known differences under `--compat pdfplumber`

- CID to Unicode for the Chinese, Japanese and Korean collections comes from the publisher's `cid2code.txt`. For a few
  rare CIDs it gives another radical or compatibility character than pdfplumber's tables, or a character where
  pdfplumber prints `(cid:N)`; the obsolete WP-Symbol CMaps differ too.
- A file with damaged cross-reference data is rebuilt by scanning it, and fonts that pdfplumber then fails to read
  (`(cid:N)`) may be decoded.
- With the text strategy for tables, rotated cells holding glyphs without text can differ.
- A form's own `cm` no longer moves what is drawn after the form, which can change which tables are found.
- A damaged page is reported (exit 6) even where the text is the same as pdfplumber's.

## tables

By default (`--strategy auto`) rules, shaded areas and the alignment of the text decide together where a table is and
what its columns and rows are:

- Tables with all, some or none of their rules are found. A ruled cell that holds several rows is cut where the labels
  and figures show them; lines of one text stay in one cell, joined by a line break.
- A heading over several columns fills the first of them; the others are `null` in JSON and empty in CSV. Rows with
  only a label are kept as rows.
- A currency sign goes with its amount, and the dots that lead from a label to its figure are left out.
- Paragraphs in columns, lists of contents, numbered lists set in columns, charts, frames around text and grids of one
  column are not tables. Blank rows and columns of a drawn form are not all kept.
- Tables on a page whose text runs up or down are read as the page is meant to be held.
- A table that goes on from the last one of the page before is a table of its own that says so: `(continues page 1
  table 1)` in plain output, `"continues_page"` in JSON, a note on standard error with `--csv`. Nothing is joined.
- What lies wholly beyond the edges of the page is not looked at; `text` still gives it.

`--strategy lines` finds only what rules enclose, and `lines_strict`, `text` and `explicit` work as in pdfplumber, as
do `vertical_strategy` and `horizontal_strategy` with `--set`. A page with more rules, words or cells than `auto` can
weigh in bounded time is read with `lines`.

Rules of thumb do not read meaning. On 56 pages with tables from price lists, accounts, policies, forms and public
fee schedules that were not used in writing the rules, every table of 36 pages had the right rows, columns and text; on
27 pages without one, 2 had something taken for a table. Most of the others were nearly right. The usual faults: a title or a banner joined to the
table under it, the first row joined to its headings, two tables with a small title between them given as one, items of
a price list with several figures at different heights, and forms made of loose boxes. Check what matters.

## inspect

Each page is one of:

- `text`: 10 or more readable characters (or any, with images covering under half the page), or only text that cannot
  be decoded;
- `mixed`: readable text and images over half the page or more;
- `scan`: no readable text and images over 5 % of the page or more, or text drawn as shapes;
- `empty`: none of these.

`needs_ocr` is true when a reader would lose a real part of the visible text without OCR. `ocr_areas` lists the parts to
send, each with a `box` (as `--crop` takes it) and a `reason`:

- `undecodable`: a font does not say what its letters are;
- `poor_layer`: the text layer of a scan is mostly noise;
- `drawn_text`: letters are drawn as shapes;
- `annotation_text`: only with the `annotations` rule off: a note, stamp or filled form field shows text;
- `damaged`: part of the page could not be read, and there is no text in the rest;
- `unread_picture`: a picture that looks like an unread page: black and white, grey or nearly as large as the page,
  covering a fifth of it or more, with fewer than one readable character per 1000 square points over it (so a fax header
  or a stamp does not hide a scan);
- `picture_text`: with `--look`, rows of writing in a picture that the text does not have.

`text_layer` is `usable` or `poor` when a scan carries hidden text, else `null`; `large_images` lists the large pictures.

Without `--look` no picture is decoded: charts, screenshots and captions in smaller colour pictures go unnoticed. `--look`
decodes them (JPEG, JPEG 2000, JBIG2, fax and plain samples), finds rows of letters in any script and drops those the
text already has. It takes about 10 ms a page, some 35 times as long as `inspect` alone. Pictures it cannot decode, and
those beyond a file's limit of work, are judged as without it.

Measured once on 265 pages from as many documents, none used for tuning, labelled by looking at them; 121 need OCR:

| | needs OCR and missed | false alarms |
|---|---|---|
| `inspect` | 43 of 121 (36 %) | 16 of 144 (11 %) |
| `inspect --look` | 17 of 121 (14 %) | 11 of 144 (8 %) |

Of the 93 pages that clearly need it, `--look` missed 5; no full-page scan of text was among them. Three of the five led
to corrections made after that measurement. The other misses lose little: a letterhead, the numbers on a map, a few
labels of a drawing. False alarms are logos, book covers and signs in photographs, and sheet music. Lowering the
thresholds by half still misses 4 % and doubles the false alarms.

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

No word of the page is left out, except text that nobody can see, a word drawn again as its own shadow, text outside the crop box, which is said on standard error, and the dots that lead across a table.

Files hide words in white on paper, without any paint, or too small to read. Such text is left out only when that is
certain, and how much is said. White letters are kept wherever anything but paper or white paint was put on their place, by a
fill, an outline, a gradient, a pattern, a picture or a larger letter; letters without paint over pictures (the text layer
of a scan), gradients, patterns and curves; and small letters on a page whose text is small. So now and then hidden words
come through. `text`, `words`, `chars` and `tables` give all of them.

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
file that changes while it is read gives a clean error. Files are read whole, up to 1 GiB. The work a file may take is
counted (512 MiB of content, or 100 times the file if that is more; a character counts as 16 bytes): one that asks for more
is read up to that point and each further page says it was not read. Putting text in the order of reading and looking for
tables have a budget apart (3 million words and shapes, and one more for each byte of the file): beyond it pages are given
line by line, which is said on standard error. No hostile input in `tools/hostile.py` takes more than
some seconds. Looking into pictures has a budget of its own, so it never costs the file any text: a file whose pictures
use it up has the rest of them judged by their size.

Memory: what is kept of one file is bounded by its size, 128 MB for a small one; the check fails if a hostile input takes
400 MB beyond the file itself. Should that ever not hold, the program has a ceiling of its own: 2 GB (more for files over
340 MB, never over three quarters of the machine's memory), or what `--max-memory` says. The file that reaches it ends
with an error and status 6, what was written of it stands and its JSON is closed, and the other files are read as usual.

The files are read by a second process whose output goes through the first. So a fault of pdfblood that ends it (status 7)
costs the file that caused it and no other, and no line is lost or written twice. With `--jobs N` the files share one limit: each has a small part of it, a file that needs
more waits for its turn and is then read alone, and at most 16 are worked on at once. All the hostile inputs together take
under 500 MB with 8 or with 16 jobs, and the check fails above 1 GB. On macOS, whose memory functions give less back to
the system, one takes up to 700 MB and all together 1.3 GB. The cryptography used to open encrypted files is
unaudited.

`tools/fuzz.py` builds PDFs from their objects, damages the objects and writes them out well formed; `tools/mutants.py`
damages bytes of good files and lists every run that loses text without saying so. `fuzz.py --drawn` makes pages crowded
with rules, shades and words, `fuzz.py --numbers` puts numbers of any size into content, matrices, boxes and fonts, and
`fuzz.py --pictures` damages pictures.

The picture decoders are tested sample by sample: `tests/pictures` holds small pictures in every codec beside the samples
they must give, which are the picture that went in or what libjpeg-turbo and OpenJPEG make of the file.
`tools/gen_decoder_cases.py` writes them, and with `--check` compares them with pdfium.

Not implemented: rendering, OCR, writing PDFs, the structure tree, certificate encryption.

## Speed

Every page of the 68 readable, unencrypted public test files (262 pages), one process per file, medians of 5 runs on an
AMD Ryzen 7 9800X3D that was doing other work too (`scripts/bench.sh` reproduces it):

| | text | words | tables | largest peak memory |
|---|---|---|---|---|
| pdfblood | 0.28 s | 0.29 s | 0.37 s | 9.9 MB |
| pdfplumber 0.11.11 | 14.6 s | 15.4 s | 15.1 s | 56.9 MB |
| pdfplumber, already imported (import time not counted) | 9.4 s | 9.4 s | 10.1 s | |
| pdftotext 26.01 | 0.91 s | | | 20.6 MB |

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
