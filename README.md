![pdfblood turns 364 PDF pages into Markdown in 0.547 s, 94 times faster than PyMuPDF4LLM, in 14.7 MB of memory, 29 times less. Every table is exact on 59 % of the pages, against 41 %. One 6.5 MB binary](https://raw.githubusercontent.com/ohernandezdev/pdfblood/main/docs/demo.gif)

# pdfblood

[![npm version](https://img.shields.io/npm/v/pdfblood?style=for-the-badge&labelColor=1a1a1a&color=8a0303&logo=npm&logoColor=white)](https://www.npmjs.com/package/pdfblood)
[![Written in Blood](https://img.shields.io/badge/written_in-Blood-8a0303?style=for-the-badge&labelColor=1a1a1a&logo=data:image/svg%2bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0iI2U1MzgzYiI%2BPHBhdGggZD0iTTEyIDEuNVM0LjUgMTAgNC41IDE1LjJhNy41IDcuNSAwIDAgMCAxNSAwQzE5LjUwMCAxMCAxMiAxLjUwMCAxMiAxLjUwMHoiLz48L3N2Zz4%3D)](https://github.com/anomalyco/blood)
[![660 pages a second to Markdown](https://img.shields.io/badge/speed-660_pages%2Fs-c1121f?style=for-the-badge&labelColor=1a1a1a)](docs/benchmark.md)
[![One 6.5 MB binary](https://img.shields.io/badge/binary-6.5_MB-c1121f?style=for-the-badge&labelColor=1a1a1a)](docs/benchmark.md#speed-memory-and-size)
[![macOS and Linux](https://img.shields.io/badge/runs_on-macOS_%7C_Linux-444?style=for-the-badge&labelColor=1a1a1a&logo=apple&logoColor=white)](#limits)
[![Agent skill](https://img.shields.io/badge/AI_agents-skill_included-444?style=for-the-badge&labelColor=1a1a1a)](skills/pdfblood/SKILL.md)
[![MIT licence](https://img.shields.io/badge/licence-MIT-444?style=for-the-badge&labelColor=1a1a1a)](LICENSE)

**Fast, light PDF reading for people, pipelines and AI agents.**

Clean Markdown, real tables and plain text come out, and it tells you which pages are scans. One small native program,
written in [Blood](https://github.com/anomalyco/blood).

<!-- numbers: top -->
- **More than twice as many pages with every table exact** as pdfplumber: 58 % against 25 % of business pages with tables.
- **364 pages to Markdown in about half a second**, 17 times faster than the next tool measured, in 15 MB of memory, where the next lightest takes 192 MB.
- **One 6.5 MB binary.** No Python, no Java, no models.
<!-- end -->

## Install

**With your agent.** Copy this and paste it to Claude Code, Codex, Cursor or the one you use:

```
Install pdfblood and use it whenever you need to read a PDF:
1. npm install -g pdfblood
2. npx -y skills add ohernandezdev/pdfblood -g -y
Then check it with: pdfblood --version
```

**By hand.** One command, on Linux (x86-64 and arm64) and on macOS 15 or later on Apple silicon:

```sh
npm install -g pdfblood
pdfblood read report.pdf
```

To try it without installing: `npx -y pdfblood read report.pdf`. You can also [build it yourself](#build-it-yourself).

## What comes out

![On the left, a page of a PDF: a report to the US Congress with a table of the energy that servers use, in three scenarios over five years. On the right, a terminal with the command "pdfblood markdown server-energy.pdf" and the same table as Markdown, number by number](https://raw.githubusercontent.com/ohernandezdev/pdfblood/main/docs/example.png)

The page is from a public report to the US Congress. The output, as text:

```console
$ pdfblood markdown server-energy.pdf
[...]
| Improved operation scenario |  |  |  |  |  |
| --- | --- | --- | --- | --- | --- |
| Volume servers in: | 2007 | 2008 | 2009 | 2010 | 2011 |
| Server closets | 1,505 | 1,580 | 1,643 | 1,673 | 1,689 |
| Server rooms | 1,512 | 1,586 | 1,646 | 1,677 | 1,693 |
[...]
```

The files of all examples here are public: `python3 benchmark/files.py` downloads them, and a test compares every output on
this page with what the program prints.

## Benchmark

**Tables**, on 97 pages from real business documents:

<!-- numbers: exact-tables -->
| | pdfblood | PyMuPDF4LLM | opendataloader | pdfplumber |
|---|---|---|---|---|
| Pages with every table exact | **59 %** (`tables`: **58 %**) | 41 % | 37 % | 25 % (against `tables`) |
<!-- end -->

The quality test is our own: [how it was done, and the full comparison](docs/benchmark.md).

**Speed, memory and size.** This one you can run yourself: `python3 benchmark/run.py`. The start-up time of the Python and
Java tools is not counted; that of pdfblood is.

<!-- numbers: chart -->
![Time and peak memory to turn 364 pages into Markdown: pdfblood 0.55 s and 15 MB; opendataloader 9.6 s and 1298 MB; MarkItDown 15 s and 192 MB; PyMuPDF4LLM 51 s and 431 MB](https://raw.githubusercontent.com/ohernandezdev/pdfblood/main/docs/speed.svg)
<!-- end -->

<!-- numbers: speed -->
| | | 364 pages | Peak memory | On disk |
|---|---|---|---|---|
| Plain text | pdfblood | **0.33 s** | **12 MB** | **6.5 MB** |
|  | PyMuPDF | 0.55 s | 64 MB | 257 MB |
|  | pdftotext | 0.70 s | 22 MB | part of Poppler |
|  | pdfplumber | 13 s | 124 MB | 56 MB |
| Tables | pdfblood | **0.42 s** | **12 MB** | **6.5 MB** |
|  | pdfplumber | 14 s | 140 MB | 56 MB |
| Markdown with tables | pdfblood | **0.55 s** | **15 MB** | **6.5 MB** |
|  | opendataloader | 9.6 s | 1298 MB | 25 MB and Java |
|  | MarkItDown | 15 s | 192 MB | 192 MB |
|  | PyMuPDF4LLM | 51 s | 431 MB | 257 MB |
<!-- end -->

<!-- numbers: conditions -->
17 public PDFs, 364 pages, one process per file, medians of 3 to 7 runs, AMD Ryzen 7 9800X3D 8-Core Processor, 2026-12-27, pdfblood at `355973c`.
<!-- end -->

[How it was measured, with versions](docs/benchmark.md#speed-memory-and-size)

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

- It does no OCR: it names the pages that need it.
- It does not edit or write PDFs.
- It runs on Linux (x86-64, arm64) and on macOS 15 or later on Apple silicon.
- It is version 0.1.1, written in a language that is still pre-alpha.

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

`FILE` can be `-` for standard input, and `FILE...` also a folder. Everything else is in the
[reference](docs/reference.md), and what happens with damaged and hostile files in [robustness](docs/robustness.md).

## Build it yourself

You need git, curl and Clang 16 or later (`sudo apt install git curl clang`, or `xcode-select --install` on macOS). The rest
is the [Blood](https://github.com/anomalyco/blood) compiler, which goes in `~/.blood`:

```sh
git clone https://github.com/ohernandezdev/pdfblood
cd pdfblood
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version "$(cat .blood-version)"
scripts/build.sh
./pdfblood read report.pdf
```

The build takes some seconds and writes one file, `./pdfblood`. To have the command everywhere, copy it to a folder of your
`PATH`: `mkdir -p ~/.local/bin && cp pdfblood ~/.local/bin/`.

Tests, benchmark and packaging: [development](docs/development.md).

## Licence

MIT, see [LICENSE](LICENSE). The notices of the data and libraries inside the binary are in
[THIRD_PARTY.md](THIRD_PARTY.md) and `pdfblood --licenses`.
