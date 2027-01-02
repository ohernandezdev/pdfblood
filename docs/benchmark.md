# Benchmark

Two tests: the quality of what is read, and speed, memory and size. The best of each row or group is bold.

## Quality

The figures in brackets are 95 % intervals.

<!-- numbers: quality-full -->
| | pdfblood | OCRia-nano | Granite Docling | PyMuPDF4LLM | bloodparse | opendataloader | pdfplumber |
|---|---|---|---|---|---|---|---|
| Tables, `tables` command: every table of the page exact (97 pages) | **59 %** (48–68) | – | – | – | – | – | 25 % (15–34) |
| Tables, Markdown: every table of the page exact (97 pages) | **61 %** (51–70) | 48 % (39–59) | 47 % (37–58) | 41 % (31–52) | 39 % (29–49) | 37 % (27–49) | – |
| Whole page usable as it is (80 pages) | **78 %** (68–86) | – | – | 65 % (54–75) | – | 59 % (48–68) | – |
| Headings (F1) (80 pages) | 0.84 (0.74–0.91) | 0.85 (0.79–0.91) | **0.94** (0.91–0.97) | 0.92 (0.88–0.96) | – | – | – |
<!-- end -->

<!-- numbers: quality-source -->
pdfblood measured on 1 January 2027 at `e3afb929`. The others, with default settings: OCRia-nano 1.5, a model, on 29 December; Granite Docling V2 500M, a model, on 29 December; PyMuPDF4LLM 2.3, default layout mode, OCR off, on 27 December; bloodparse 0.2.0, OCR off, on 31 December; opendataloader 2.7.0, local mode, on 27 December; pdfplumber 0.11.11, on 27 December. On whole pages the difference to PyMuPDF4LLM may be chance; the one to opendataloader is not.
<!-- end -->

- **Tables**: 97 pages with tables from real business documents, one page per publisher, most of them in Spanish and
  English. A page counts when every table on it has the right rows, columns and text. Few of the pages are invoices.
- **Whole pages and headings**: 80 random pages. The examiner judged them without seeing the names of the tools.
- It is our own test. One AI examiner chose the reference answers and gave the verdicts. The pages are not published, so
  these figures cannot be repeated from this repository. The table pages have been scored for most versions since 27 December; Markdown went from
  57 % to 61 %. 0.8.0 was run on all of these pages again: its output is that of 0.7.0, byte for byte on the 80 whole pages, so the verdicts stand. The edits, forms and pictures below are figures of 0.7.0.
- The intervals of pdfblood and OCRia-nano overlap (51 to 70 % and 39 to 59 %): on 97 pages the difference between the two may be chance.
- **Table by table** Granite Docling is ahead: F1 0.95, against 0.87 of pdfblood, 0.86 of OCRia-nano and 0.84 of PyMuPDF4LLM. Both it and OCRia-nano are models, which
  read scans too. pdfblood reads no scans.

- **A public benchmark**, opendataloader-bench, compares tables with a score for their structure and text, from 0 to 1. pdfblood gets 0.67 on the 102 pages that we did not
  develop with, 24 of which have a table, and 0.73 on all 200. pdf-inspector is ahead there, with 0.79 and 0.80.

pdfplumber has no Markdown output, so it is compared by its tables alone, with the `tables` command.

### New files

Merging, splitting, turning and choosing pages:

<!-- numbers: making-edits -->
| | Of | pdfblood | qpdf | pypdf | pdf-lib |
|---|---|---|---|---|---|
| Edits that came out right | 268 | **268** | 240 | 230 | 166 |
| Pages and text | 268 | **268** | 262 | 262 | 232 |
| Links | 103 | **103** | 87 | 98 | 67 |
| Bookmarks | 57 | **57** | 34 | **57** | 16 |
| Page labels | 41 | **41** | **41** | 13 | 12 |
| Form fields | 25 | **25** | 24 | 24 | 6 |
| Damaged files: edits that came out right | 61 | **61** | 47 | 47 | 50 |
<!-- end -->

Forms:

<!-- numbers: making-forms -->
| | Of | pdfblood | pypdf | pdf-lib |
|---|---|---|---|---|
| Forms filled and flattened without a fault | 48 | **48** | 19 | 22 |
| Values shown in their box | 1,512 | **1,512** | 96.4 % | 63.6 % |
| Values still shown after flattening | 1,512 | **1,512** | 94.7 % | 57.6 % |
<!-- end -->

Pictures:

<!-- numbers: making-pictures -->
| | Of | pdfblood | pdfimages | PyMuPDF | pypdf |
|---|---|---|---|---|---|
| Kinds of picture with the right pixels | 55 | **55** | 48 | 47 | 41 |
<!-- end -->

HTML to PDF:

<!-- numbers: making-html -->
| | Of | pdfblood | blood-pdf | bloodpdf | WeasyPrint |
|---|---|---|---|---|---|
| New HTML documents that look as in Chromium | 20 | **19** | 14 | 10 | 4 |

Measured on 31 December 2026, pdfblood at `0b6d3e7`, against blood-pdf 0.2.15, bloodpdf 1.7.0, WeasyPrint 70.0.
<!-- end -->

These twenty are an earlier set of common papers, run first with 0.7.0. There is a newer test:

**On twenty papers written before the program had seen them, 16 look the same as in Chromium, and all have every word and the same number of pages.** Their CSS was drawn by lot from what web pages use, before a line of them was written.
They were run for the first time on 1 January 2027, with pdfblood at `64b565af`, on the way to 0.8.1; 0.8.0 gives the same 16. The share is 80 %, and with twenty papers it can be anything from 60 to 95 %. Of their 45 pages 40 look the
same. In 15 of the 18 papers whose words can be compared one by one they also come in the same order with none run together. One person wrote all twenty.

**Modern CSS**, new with 0.8.0: of twenty documents with modern CSS (gradients, shadows, filters, icons as masks), 19 print without a visible difference from Chromium. With 0.7.1 it was none, as 18 of them draw their icons as masks, which it did
not know. We wrote them ourselves and fixed them before any converter but Chromium ran. Seven were run for the first time with this version; for the other thirteen the authors knew totals from earlier builds. They are other documents than the twenty of common kinds
above, so the two figures say nothing about each other.

An older set, apart from both. It is no longer unseen: we have known its totals since 0.4.0, and faults of its kinds have been mended since. The first look, at `88a2cc7`, gave 36.

<!-- numbers: making-html-older -->
| | Of | pdfblood | blood-pdf | WeasyPrint |
|---|---|---|---|---|
| Older HTML documents that look as in Chromium | 44 | **39** | 18 | 3 |
<!-- end -->

Time and peak memory for one PDF, with a new process each time and its start included:

| | pdfblood | Chromium | WeasyPrint |
|---|---|---|---|
| The invoice of the README, 1 page | **5 ms**, 10 MB | 62 ms, 218 MB | 280 ms, 58 MB |
| Report with headings, tables and lists, 21 pages | **13 ms**, 16 MB | 131 ms, 244 MB | 713 ms, 81 MB |
| Text, 200 pages | **54 ms**, 34 MB | 394 ms, 287 MB | 3.3 s, 124 MB |
| Ledger of 9,000 rows, 265 pages | **155 ms**, 33 MB | 3.4 s, 1,979 MB | 18.2 s, 965 MB |

The headless shell of Chromium 153.0.8010.12 and pdfblood, a build with the same sources for HTML as 0.8.1, were measured on 2 January 2027 with `benchmark/html.py` on an AMD Ryzen 7 9800X3D, WeasyPrint 70.0 on 29 December on the same
computer. Medians of 9 rounds, for WeasyPrint of 3 to 24. WeasyPrint takes another font there and makes 235 pages of the text. A browser or a Python program that is
kept running does not start each time: [with an open browser](node.md) the difference is smaller.

<!-- numbers: making-source -->
pdfblood measured on 31 December 2026 at `0b6d3e7`, the others on 28 December 2026, in versions that were still the newest then: qpdf 12.4.4, pypdf 7.4.2, pdf-lib 1.17.1; pictures also against pdfimages (`-png`) and PyMuPDF.
<!-- end -->

- **Edits**: 93 PDF files. An edit counts when `qpdf --check` accepts the new file and all of this is right: the pages, to the pixel, their
  text, and their links, bookmarks, page labels and form fields. An edit without an output counts as wrong in every row. The rows from
  links down count only the edits whose pages have such a thing. qpdf merges with the first file as the base, the way that keeps most.
- **Pages and text alone** are no reason to choose between these tools: there the difference to qpdf and pypdf is small.
- **Damaged files**: 61 edits of 21 files. Right is a page that looks as before the damage, or as MuPDF shows the damaged file.
  The others were refused or came out wrong. pdfblood said that it had repaired something in 47 of 47 outputs where it had to.
- **Forms**: 48 public forms of 26 publishers, with 1,512 values. A form counts when each value is stored, shown in its box, and still
  there when the fields are made part of the page. pdfblood found all 2,803 fields of these forms, and refused wrong data by the name of the field
  in 101 of 101 trials.
- **HTML to PDF**: 20 documents of common kinds, such as invoices, letters, reports with long tables, CVs, contracts, newsletters and slides, in ten languages. They were written for this test and frozen before any converter but Chromium ran.
  Each stands beside Chromium's own print. A difference is visible when the colour of a dot is not
  found within 3 dots of its place on the other page, at 96 dots to the inch and after a slight blur, in both of two viewers; so a line, a box or a picture that is lost
  or moved counts, and a hair's breadth does not. The first four pages, the middle one and the last are looked at. All 20 have as many pages as in Chromium, and so have all 44 of the older set.
  The new documents are easier than the older ones: every program does better on them.
- **Pictures**: 55 ways to keep a picture in a PDF: depths, colours, masks and compressions. They were chosen to be hard, not drawn at
  random. On 32 real files the tools are level: pdfblood and `pdfimages` 32 of 32, pypdf 31 of 32, PyMuPDF 29 of 30.
- It is our own test, and its files are not published. The set was kept apart from development. The first run gave 266 of 268
  edits; the fault behind the two was mended, and this is the run after it.

## Speed, memory and size

<!-- numbers: speed-full -->
| | | 364 pages | Peak memory | On disk | Pages per second | Version |
|---|---|---|---|---|---|---|
| Plain text | pdfblood | **0.12 s** | 29 MB | **13 MB** | 3111 | 0.8.0 |
|  | PyMuPDF | 0.55 s | 64 MB | 263 MB | 661 | 2.3 |
|  | pdftotext | 0.69 s | **22 MB** | part of Poppler | 529 | 26.01.0 |
|  | pdfplumber | 13 s | 124 MB | 56 MB | 27 | 0.11.11 |
| Tables | pdfblood | **0.31 s** | **21 MB** | **13 MB** | 1159 | 0.8.0 |
|  | pdfplumber | 14 s | 140 MB | 56 MB | 27 | 0.11.11 |
| Markdown with tables | pdfblood | **0.21 s** | **35 MB** | **13 MB** | 1750 | 0.8.0 |
|  | opendataloader | 7.8 s | 715 MB | 25 MB and Java | 46 | 2.7.0 |
|  | MarkItDown | 15 s | 189 MB | 198 MB | 25 | 0.1.10 |
|  | PyMuPDF4LLM | 51 s | 431 MB | 257 MB | 7 | 2.3 |
<!-- end -->

<!-- numbers: load -->
In the rounds of 2026-12-30 and 2027-01-01 other programs kept 0.3 of the 16 threads busy in the median and 2.0 at most; the load of the system was 3.7 to 24.6. 42 rounds with more were repeated. Those of PyMuPDF4LLM (markdown), pdfplumber (tables), pdfplumber (text) are from 2026-12-27, from the same computer when it was idle.
<!-- end -->

<!-- numbers: conditions -->
17 public PDFs, 364 pages, one process per file, medians of 3 to 10 runs, AMD Ryzen 7 9800X3D 8-Core Processor, 2026-12-27, 2026-12-30 and 2027-01-01, pdfblood at `77fb2a79`.
<!-- end -->

Editing and pictures, on the same files:

<!-- numbers: written-full -->
| | | Time | Peak memory | Files written | Size of them | Version |
|---|---|---|---|---|---|---|
| Merge into one | pdfblood | **53 ms** | **19 MB** | 1 | 15 MB | 0.8.0 |
|  | qpdf | 255 ms | 93 MB | 1 | 16 MB | 12.4.4 |
|  | pdf-lib | 838 ms | 268 MB | 1 | 15 MB | 1.17.1 |
|  | pypdf | 1.05 s | 136 MB | 1 | 16 MB | 7.4.2 |
| Split into pages | pdfblood | **138 ms** | **18 MB** | 364 | 40 MB | 0.8.0 |
|  | qpdf | 334 ms | 32 MB | 364 | 43 MB | 12.4.4 |
|  | pdf-lib | 1.39 s | 155 MB | 364 | 43 MB | 1.17.1 |
|  | pypdf | 2.3 s | 57 MB | 364 | 48 MB | 7.4.2 |
| Turn all pages | pdfblood | **74 ms** | **15 MB** | 17 | 15 MB | 0.8.0 |
|  | qpdf | 324 ms | 27 MB | 17 | 16 MB | 12.4.4 |
|  | pdf-lib | 1.02 s | 158 MB | 17 | 16 MB | 1.17.1 |
|  | pypdf | 1.78 s | 71 MB | 17 | 18 MB | 7.4.2 |
| Pictures | pdfblood | **479 ms** | 59 MB | 106 | 11 MB | 0.8.0 |
|  | PyMuPDF | 992 ms | 114 MB | 134 | 9.5 MB | 2.3 |
|  | pdfimages | 3.1 s | **21 MB** | 579 | 7.8 MB | 26.01.0 |
<!-- end -->

- **Files**: `benchmark/files.txt` lists them with address and digest. They were picked by one rule, not by their results:
  documents of 15 to 60 pages from the test files of five PDF projects (not all there are), and five papers from arXiv.
- **Time**: the sum over all files of the median time of each. For the native programs (pdfblood, pdftotext, qpdf and
  pdfimages) it is the whole process, start included. For the others the clock starts after imports, models and a first
  small file. opendataloader starts Java for every file: the time of a file of one page is taken off. What is read is
  thrown away; new files are written to the disk.
- **Editing**: *merge* makes one file of all, in one run. *Split* writes a file for each page and *turn* rotates all pages by
  90 degrees, file by file. After each run the pages of the new files are counted, and too few make it a failure.
- **Pictures**: all that the pages of a file show, written to a folder: `pdfblood images`, `pdfimages -all`, and in PyMuPDF
  `extract_image`. They do not write the same number of files. pdfblood writes each picture once, with its mask in it;
  PyMuPDF each object once, without its mask; pdfimages a picture again each time it is drawn, and masks by themselves.
- **Memory**: the most that any of the files needed, all processes of the tool added up. pdfblood has two, and what both have loaded of the program itself, which they share, is counted in each.
- **On disk**: the pdfblood binary, at the version of the row (0.8.0 has 12.7 MB, 0.8.1 has 12.9); for the Python tools all that `pip install` brings, without Python itself. For
  opendataloader Java comes on top.
- **Settings**: defaults, one file at a time. OCR is off in PyMuPDF4LLM and picture output in opendataloader, which makes
  both faster. qpdf runs without options
  for the size of the output. A tool may use several threads for one file; pdfblood uses up to three for the text and Markdown of a
  file of 8 pages or more. That takes 1.6 to 1.7 times the memory of one thread; with `--jobs 1` it uses one.
- **Computer**: one process at a time, the tools by turns: in each round every tool goes over all files once, the native ones
  twice. A round in which other programs were too busy is repeated. `benchmark/results.json` notes for each round how
  many threads they used, and the load of the system. pdfplumber and PyMuPDF4LLM, which take
  longest, were measured on the first day only. The others that were measured on both days took 2 to 26 % less on the second, so those two would do a little better today
  than the tables say.
- **Java**: opendataloader takes as much memory as Java gives it, which goes by what there is: 8 GB on the last day.
- The numbers say nothing about scans, or about files of hundreds of pages.

To run it (Linux, with [uv](https://docs.astral.sh/uv/); Java for opendataloader, npm for pdf-lib, and qpdf and Poppler if you want them in it):

```sh
scripts/build.sh
python3 benchmark/run.py          # or only a part: --tasks edit
python3 benchmark/render.py
```

Every single time is in `benchmark/results.json`.
