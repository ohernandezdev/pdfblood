# pdfblood

**Turns PDFs into clean Markdown, real tables and plain text, and tells you which pages are scans.** One small native
binary, written in [Blood](https://github.com/anomalyco/blood).

<!-- numbers: top -->
- **Tables:** on 58 % of business pages with tables, every table comes out exact. pdfplumber: 25 %.
- **Speed:** 364 pages to Markdown in 1.18 s, with 15 MB of memory.
- **Size:** one binary of 6.5 MB. No Python, no Java, no model files.
<!-- end -->

Made for AI agents. Paste this to yours:

```
Use pdfblood to read PDFs. Install it with: npx skills add ohernandezdev/pdfblood
```

Or install it yourself, on Linux (x86-64 or arm64):

```sh
npm install -g pdfblood          # or run it once: npx -y pdfblood read report.pdf
```

## What comes out

A page of a school survey. Its tables have no lines between the columns, and one heading stands over three of them:

```console
$ pdfblood read school-survey.pdf --pages 1
[...]
|  | Involvement of pupils in |  |  |
| --- | --- | --- | --- |
|  | Preperation and planing | Production of materials | Presentation and evaluation |
| Knowledge and awareness of different cultures | 0,2885 | 0,3974 | 0,3904 |
| Foreign language competence | 0,3057 | 0,4184 | 0,3899 |
| Social skills and abilities | 0,3416 | 0,3369 | 0,4303 |
| Acquaintance of special knowledge | 0,2569 | 0,2909 | 0,3557 |
| Self competence | 0,3791 | 0,3320 | 0,4617 |
[...]
```

The spelling is the document's own. The files of all examples here are public: `python3 benchmark/files.py` downloads them,
and a test compares every output on this page with what the program prints.

## Benchmark

**Quality.** The best of each row is bold.

<!-- numbers: quality -->
| | pdfblood | PyMuPDF4LLM | opendataloader | pdfplumber |
|---|---|---|---|---|
| Tables, `tables` command: every table of the page exact | **58 %** | – | – | 25 % |
| Tables, Markdown: every table of the page exact | **57 %** | 41 % | 37 % | – |
| Whole page usable as it is | **76 %** | 65 % | 59 % | – |
| Headings (F1) | 0.83 | **0.92** | – | – |
<!-- end -->

This is our own test, and its pages are not published. One AI examiner chose the reference answers and judged the
pages, without seeing which tool had made them where whole pages were judged.
<!-- numbers: quality-source -->
Measured on 27 December 2026 with pdfblood at `f10ff1b`, default settings, against pdfplumber 0.11.11; opendataloader 2.7.0, local mode; PyMuPDF4LLM 2.3, default layout mode, OCR off. On whole pages the difference to PyMuPDF4LLM may be chance; the one to opendataloader is not.
<!-- end -->

**Speed, memory and size.** This one you can run yourself: `python3 benchmark/run.py`. The start-up time of the Python and
Java tools is not counted; that of pdfblood is.

<!-- numbers: chart -->
![Time and peak memory to turn 364 pages into Markdown: pdfblood 1.18 s and 15 MB; opendataloader 33 s and 740 MB; MarkItDown 38 s and 188 MB; PyMuPDF4LLM 145 s and 428 MB](docs/speed.svg)
<!-- end -->

<!-- numbers: speed -->
| | | 364 pages | Peak memory | On disk |
|---|---|---|---|---|
| Plain text | pdfblood | **0.68 s** | **12 MB** | **6.5 MB** |
|  | PyMuPDF | 1.04 s | 162 MB | 257 MB |
|  | pdftotext | 1.61 s | 21 MB | part of Poppler |
|  | pdfplumber | 26 s | 123 MB | 56 MB |
| Tables | pdfblood | **0.84 s** | **12 MB** | **6.5 MB** |
|  | pdfplumber | 29 s | 139 MB | 56 MB |
| Markdown with tables | pdfblood | **1.18 s** | **15 MB** | **6.5 MB** |
|  | opendataloader | 33 s | 740 MB | 25 MB and Java |
|  | MarkItDown | 38 s | 188 MB | 192 MB |
|  | PyMuPDF4LLM | 145 s | 428 MB | 257 MB |
<!-- end -->

<!-- numbers: conditions -->
17 public PDFs, 364 pages, one process per file, medians of 1 to 5 runs, AMD Ryzen 7 9800X3D 8-Core Processor, 2026-12-27, pdfblood at `ea64f26`. **First figures, taken while the computer was busy with other work: they are to be measured again.**
<!-- end -->

[How it was measured, with error margins and versions](docs/benchmark.md)

## What it does

- **Tables** with all, some or none of their lines, as Markdown, CSV or JSON.
- **Markdown** in reading order: columns, headings, lists, footnotes, right-to-left and vertical text.
- **Scans**: says for each page whether it is text, a scan, mixed or empty, and which parts need OCR.
- **Long files**: an outline first, search with page numbers, and an output limit you set.
- **Many files**: folders, standard input, parallel jobs, one JSON record per page.
- **Damaged files**: reads what is there and says what is missing. It does not drop a page in silence.
- **pdfplumber's behaviour** when you need it: `--compat pdfplumber`.

## Three uses

**A 16-page report as one CSV**

```console
$ pdfblood tables --csv warn-report.pdf > notices.csv
$ head -4 notices.csv
Notice Date,Effective,Received,Company,City,No. Of,Layoff/Closure
06/22/2015,03/25/2016,07/01/2015,Maxim Integrated Product,San Jose,150,Closure Permanent
06/30/2015,08/29/2015,07/01/2015,McGraw-Hill Education,Monterey,137,Layoff Unknown at this time
06/30/2015,08/30/2015,07/01/2015,Long Beach Memorial Medical Center,Long Beach,90,Layoff Permanent
```

**The lines you need from a long file, with their pages**

```console
$ pdfblood read warn-report.pdf --find 'Motorola|NetApp'
<!-- warn-report.pdf, 16 pages -->
<!-- page 3, lines with matches -->
| 08/13/2015 | 10/23/2015 | 08/13/2015 | Motorola Mobility LLC | Sunnyvale | 213 | Layoff Permanent |
<!-- page 14, lines with matches -->
| 03/01/2016 | 04/30/2016 | 03/03/2016 | NetApp, Inc. | Sunnyvale | 376 | Layoff Permanent |

<!-- next: pdfblood read warn-report.pdf --pages 3,14 -->
```

**A folder sorted into text and scans**

```console
$ pdfblood inspect inbox/ | grep -v '^#' | cut -f 1-4
inbox/annual-report-scan.pdf	1	scan	needs_ocr
inbox/invoice.pdf	1	text	-
```

## Limits

- Tables come out exact on more than half of the pages, not on all. Check the figures that matter.
- Headings are its weak side: titles set like the text around them are missed.
- It does no OCR. It names the pages that need it; on 121 such pages, `inspect --look` missed 17.
- Raised and lowered figures lose their place: 10²⁰ comes out as `1020`. Formulas are written on one line.
- It does not render, write or edit PDFs.
- Version 0.1.0, and Blood itself is pre-alpha.

## Commands

| Command | What it gives |
|---|---|
| `pdfblood read FILE` | Markdown within an output limit: start here; `--find WORDS` searches |
| `pdfblood markdown FILE...` | headings, paragraphs, lists and tables |
| `pdfblood tables FILE...` | tables; `--csv`, `--json` |
| `pdfblood text FILE...` | text, page by page; `--layout` keeps the places |
| `pdfblood words`, `chars` | words or characters with their boxes |
| `pdfblood inspect FILE...` | text, scan, mixed or empty; what needs OCR |
| `pdfblood info FILE...` | encryption, page count and sizes |

`FILE` can be `-` for standard input, and `FILE...` also a folder. Everything else is in the [reference](docs/reference.md), and what
happens with damaged and hostile files in [robustness](docs/robustness.md).

## Build

Needs the Blood compiler named in `.blood-version` and Clang 16 or later:

```sh
scripts/build.sh          # writes ./pdfblood
```

Tests and packaging: [development](docs/development.md).

## Licence

MIT, see [LICENSE](LICENSE). The notices of the data and libraries inside the binary are in
[THIRD_PARTY.md](THIRD_PARTY.md) and `pdfblood --licenses`.
