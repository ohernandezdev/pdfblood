# Benchmark

Two tests: the quality of the output, and speed, memory and size. The best of each row or group is bold.

## Quality

The figures in brackets are 95 % intervals.

<!-- numbers: quality-full -->
| | pdfblood | PyMuPDF4LLM | opendataloader | pdfplumber |
|---|---|---|---|---|
| Tables, `tables` command: every table of the page exact (97 pages) | **58 %** (47–67) | – | – | 25 % (15–34) |
| Tables, Markdown: every table of the page exact (97 pages) | **57 %** (46–66) | 41 % (31–52) | 37 % (27–49) | – |
| Whole page usable as it is (80 pages) | **76 %** (66–85) | 65 % (54–75) | 59 % (48–68) | – |
| Headings (F1) (80 pages) | 0.83 (0.73–0.91) | **0.92** (0.88–0.96) | – | – |
<!-- end -->

<!-- numbers: quality-source -->
Measured on 27 December 2026 with pdfblood at `f10ff1b`, default settings, against pdfplumber 0.11.11; opendataloader 2.7.0, local mode; PyMuPDF4LLM 2.3, default layout mode, OCR off. On whole pages the difference to PyMuPDF4LLM may be chance; the one to opendataloader is not.
<!-- end -->

- **Tables**: 97 pages with tables from real business documents, one page per publisher, most of them in Spanish and
  English. A page counts when every table on it has the right rows, columns and text. Few of the pages are invoices.
- **Whole pages and headings**: 80 random pages. The examiner judged them without seeing the names of the tools.
- It is our own test, made once. One AI examiner chose the reference answers and gave the verdicts. The pages are not
  published, so these figures cannot be repeated from this repository.

pdfplumber has no Markdown output, so it is compared by its tables alone, with the `tables` command.

## Speed, memory and size

<!-- numbers: speed-full -->
| | | 364 pages | Peak memory | On disk | Pages per second | Version |
|---|---|---|---|---|---|---|
| Plain text | pdfblood | **0.68 s** | **12 MB** | **6.5 MB** | 533 | 0.1.0 |
|  | PyMuPDF | 1.04 s | 162 MB | 257 MB | 349 | 2.3 |
|  | pdftotext | 1.61 s | 21 MB | part of Poppler | 226 | 26.01.0 |
|  | pdfplumber | 26 s | 123 MB | 56 MB | 14 | 0.11.11 |
| Tables | pdfblood | **0.84 s** | **12 MB** | **6.5 MB** | 433 | 0.1.0 |
|  | pdfplumber | 29 s | 139 MB | 56 MB | 13 | 0.11.11 |
| Markdown with tables | pdfblood | **1.18 s** | **15 MB** | **6.5 MB** | 308 | 0.1.0 |
|  | opendataloader | 33 s | 740 MB | 25 MB and Java | 11 | 2.7.0 |
|  | MarkItDown | 38 s | 188 MB | 192 MB | 10 | 0.1.10 |
|  | PyMuPDF4LLM | 145 s | 428 MB | 257 MB | 3 | 2.3 |
<!-- end -->

<!-- numbers: conditions -->
17 public PDFs, 364 pages, one process per file, medians of 1 to 5 runs, AMD Ryzen 7 9800X3D 8-Core Processor, 2026-12-27, pdfblood at `ea64f26`. **First figures, taken while the computer was busy with other work: they are to be measured again.**
<!-- end -->

- **Files**: `benchmark/files.txt` lists them with address and digest. They were picked by one rule, not by their results:
  documents of 15 to 60 pages from the test files of five PDF projects (not all there are), and five papers from arXiv.
- **Time**: the sum over all files of the median time of each. For pdfblood and pdftotext it is the whole process, start
  included. For the others the clock starts after imports, models and a first small file. opendataloader starts Java for
  every file: the time of a file of one page is taken off. The output is read and thrown away.
- **Memory**: the most that any of the files needed, all processes of the tool added up.
- **On disk**: the pdfblood binary; for the Python tools all that `pip install` brings, without Python itself. For
  opendataloader Java comes on top.
- **Settings**: defaults, one file at a time. OCR is off in PyMuPDF4LLM and picture output in opendataloader, which makes
  both faster. A tool may use several threads for one file; pdfblood uses one.
- The numbers say nothing about scans, or about files of hundreds of pages.

To run it (Linux, with [uv](https://docs.astral.sh/uv/), and Java for opendataloader):

```sh
scripts/build.sh
python3 benchmark/run.py
python3 benchmark/render.py
```

Every single time is in `benchmark/results.json`.
