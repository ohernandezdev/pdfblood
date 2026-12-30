# Reference

Every command, its output, and how pdfblood decides. The [README](../README.md) is the short version.

- [Installing](#installing)
- [Completions](#completions)
- [Commands](#commands)
- [On Windows](#on-windows)
- [read](#read)
- [Output](#output) and exit status
- [Behaviour, and `--compat pdfplumber`](#behaviour-and---compat-pdfplumber)
- [tables](#tables)
- [inspect](#inspect)
- [markdown](#markdown)
- [links](#links)
- [images](#images)
- [form](#form)
- [merge, split, rotate, pages](#merge-split-rotate-pages)
- [compress](#compress)
- [encrypt, decrypt](#encrypt-decrypt)
- [from-html](#from-html)

What pdfblood does with damaged and hostile files is in [robustness.md](robustness.md).

## Installing

Every way gives the same program, and none has to be run as administrator.

| | Install | Remove |
|---|---|---|
| Linux, macOS | `curl -fsSL https://github.com/ohernandezdev/pdfblood/releases/latest/download/install.sh \| sh` | `rm ~/.local/bin/pdfblood` |
| Windows | `irm https://github.com/ohernandezdev/pdfblood/releases/latest/download/install.ps1 \| iex` | the line that the installer prints; it takes the folder out of `PATH` too |
| Python | `pip install pdfblood` or `uv tool install pdfblood`; without installing, `uvx pdfblood read report.pdf` | `pip uninstall pdfblood`, `uv tool uninstall pdfblood` |
| Homebrew | `brew install ohernandezdev/tap/pdfblood` | `brew uninstall pdfblood` |
| Scoop | `scoop bucket add ohernandezdev https://github.com/ohernandezdev/scoop-bucket`, then `scoop install pdfblood` | `scoop uninstall pdfblood` |
| Nix | `nix profile install github:ohernandezdev/pdfblood`; without installing, `nix run github:ohernandezdev/pdfblood -- read report.pdf` | `nix profile remove pdfblood` |
| npm | `npm install -g pdfblood`; without installing, `npx -y pdfblood read report.pdf` | `npm uninstall -g pdfblood` |

- **The installers** take the archive for the computer from the release on GitHub, compare it with the release's `SHA256SUMS`, and put
  one file in `~/.local/bin` (on Windows in `%LOCALAPPDATA%\Programs\pdfblood`), or in the folder that `PDFBLOOD_INSTALL_DIR` names. Run
  them again to update. On Windows the folder goes into your own `PATH`, unless `PDFBLOOD_NO_PATH` is set; `install.sh` prints the line for it. `... | sh -s -- 0.2.0` takes that version. When something goes wrong, nothing is changed.
- **pip** also gives `import pdfblood`: see [python.md](python.md). It needs Python 3.9 or later.
- **npm** also gives a library with types, for Node.js 18 or later, Bun and Deno: see [node.md](node.md).
- **npm** downloads a small package and the one with the program for the computer. That one is an optional dependency, so with
  `--omit=optional` it is missing, and `pdfblood` says so. Where `npm install -g` asks for administrator rights,
  `npm install -g --prefix ~/.local pdfblood` puts it in `~/.local/bin`.
- **pip on Windows:** with a Python for all users, pip puts `pdfblood.exe` in a folder that is not in `PATH`, and may not say so; `python -m pdfblood` runs it all the same.
- **npm on Windows:** where PowerShell says that running scripts is disabled, which stops `npm` as well, write `npm.cmd`, `npx.cmd` and `pdfblood.cmd`, or use `cmd`.
- **Nix** needs flakes: where it says that they are disabled, put `--extra-experimental-features "nix-command flakes"` behind `nix`. It takes the program of the newest release, for Linux on x86-64 and arm64 and for macOS on Apple silicon.
- **By hand:** the archives are on the [releases page](https://github.com/ohernandezdev/pdfblood/releases). The program for Windows is not signed yet, so Windows warns when it is opened
  with a double click.

It runs on:

- Linux, x86-64 and arm64: static binaries that need no particular distribution or C library.
- macOS 15 or later on Apple silicon: the binary uses nothing but the system library. It is not notarized. All the ways above install
  it so that it runs, but Gatekeeper stops a copy that was downloaded with a browser, until
  `xattr -d com.apple.quarantine pdfblood` takes off the mark that the browser left.
- Windows 10 or later, x86-64, tested on Windows 10 and 11: the program needs nothing installed, but a Windows, a Python and a Node.js of 64 bits. It is not signed.
  All the ways above install it so that it runs. A copy that was downloaded with a browser and is opened with a double click stops at "Windows protected your PC":
  *More info*, then *Run anyway*. A window then says how to use it from a terminal, where it runs without that.

## Completions

`pdfblood completions SHELL` prints a script with which the Tab key completes commands, the options of each command, the values of options that have a fixed list, and file names: `.pdf` where a PDF
belongs, `.html` for `from-html`. Folders are always offered.

| | Install |
|---|---|
| bash | `mkdir -p ~/.local/share/bash-completion/completions && pdfblood completions bash > ~/.local/share/bash-completion/completions/pdfblood` |
| zsh | `mkdir -p ~/.zfunc && pdfblood completions zsh > ~/.zfunc/_pdfblood`, and in `~/.zshrc` the line `fpath=(~/.zfunc $fpath)` before `autoload -Uz compinit && compinit` |
| fish | `mkdir -p ~/.config/fish/completions && pdfblood completions fish > ~/.config/fish/completions/pdfblood.fish` |
| PowerShell | `if (!(Test-Path $PROFILE)) { New-Item -Force $PROFILE }`, then `Add-Content $PROFILE 'pdfblood completions powershell \| Out-String \| Invoke-Expression'` |

- They work in a new terminal. After an update of pdfblood write the file again, as a new version can have new options; the line for PowerShell asks the program each time.
- **bash** finds the file with the package `bash-completion`. Without it, as on macOS, put `eval "$(pdfblood completions bash)"` into `~/.bashrc` (on macOS `~/.bash_profile`).
- **To remove them**, delete the file, or the lines in the profile.

## Commands

```
pdfblood read     FILE [--pages SPEC] [--find WORDS] [--max-bytes N] [--links web|all|none]
pdfblood text     FILE... [--pages SPEC] [--json|--jsonl] [--layout] [--crop BOX] [--set name=value]...
pdfblood words    FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX] [--set name=value]...
pdfblood tables   FILE... [--pages SPEC] [--json|--jsonl|--csv] [--strategy NAME] [--crop BOX] [--set name=value]...
pdfblood chars    FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX]
pdfblood markdown FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX] [--set name=value]... [--links web|all|none]
pdfblood links    FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX]
pdfblood inspect  FILE... [--pages SPEC] [--json|--jsonl] [--look]
pdfblood info     FILE... [--jsonl]
pdfblood images   FILE... -o DIR [--pages SPEC] [--min-size N|WxH] [--force] [--json|--jsonl]
pdfblood form     FILE [--json]
pdfblood form     FILE [--set NAME=VALUE]... [--fill DATA.json] [--font FILE.ttf] [--flatten] -o OUT [--force] [--json]
pdfblood merge    FILE [--pages SPEC] FILE [--pages SPEC]... -o OUT [--force] [--json]
pdfblood split    FILE -o DIR [--every N|--ranges SPEC|--bookmarks] [--pages SPEC] [--force] [--json]
pdfblood rotate   FILE --by 90|180|270 [--pages SPEC] -o OUT [--force] [--json]
pdfblood pages    FILE --keep SPEC|--drop SPEC -o OUT [--force] [--json]
pdfblood compress FILE... -o OUT|DIR [--for screen|print|archive] [--max-size SIZE] [--dry-run] [--decrypt] [--break-signatures] [--password-file FILE] [--force] [--json]
pdfblood encrypt  FILE... -o OUT|DIR [--password-file FILE] [--owner-password-file FILE] [--allow LIST] [--break-signatures] [--force] [--json]
pdfblood decrypt  FILE... -o OUT|DIR [--password-file FILE] [--break-signatures] [--force] [--json]
pdfblood from-html FILE.html -o OUT.pdf [--paper SIZE] [--landscape] [--margin LENGTHS] [--base DIR] [--allow DIR]... [--tagged] [--pdf-ua] [--force] [--json]
pdfblood completions bash|zsh|fish|powershell
pdfblood --licenses | --version | --help
```

- `FILE` is a PDF, a directory (its `.pdf` files by name; `--recursive` goes further down) or `-` for standard input,
  which can be named once. In a directory, a `.pdf` name that is not a regular file is reported, not opened, and links
  to directories are not followed (which is said).
- **A pipe ends in the same way when all of a file was sent and when its sender was ended in the middle.** pdfblood cannot tell the two apart by itself: it takes the part for a damaged file, and with `--force` what
  it makes of it takes the place of an older file. Who sends a file can say what is to come, before the command: `pdfblood --stdin-bytes 10394130 rotate - --by 90 -o out.pdf` takes exactly so many bytes (lines with
  [passwords](#encrypt-decrypt) before them do not count). When the length is not known beforehand, `--stdin-end WORD` waits for a word behind the file, which is not part of it. Choose one that no PDF holds, and not `%%EOF`:
  `(curl -f https://example.com/a.pdf && echo all-of-it) | pdfblood --stdin-end all-of-it rotate - --by 90 -o out.pdf`. If less or more comes, or no such word, the status is 3 and nothing is written.
  The libraries for [Node.js](node.md) and [Python](python.md) always say the length. A version of pdfblood that does not know these options refuses the command.
- In output and messages, control characters and bytes that are not UTF-8 in a file name are written `\xHH`, and a
  backslash is doubled (not on Windows), so that two files never look alike.
- `--jobs N` reads several files at the same time (default: the CPU count, at most 8). The output is always in input
  order and does not depend on `N`.
- `--max-memory SIZE` ends the work on a file that takes more: status 6 when pages are read, and 4, with nothing written, when a file is made. It is looked at every few milliseconds, so what grows fast gets somewhat
  above it before it ends. With 64 MB, a page of 300,000 words got to 82 MB on several processors and to 113 MB on a single one. The limit of a container (`docker run --memory`) is not known to pdfblood: give a
  `--max-memory` that leaves some 50 MB below it. More in [robustness.md](robustness.md).
- `SPEC` is `1,3-5,8-`; `z` or `end` is the last page. `BOX` is `x0,top,x1,bottom` in output coordinates.
- `--set` takes pdfplumber's setting names (`x_tolerance`, `snap_tolerance`, `vertical_strategy`, `text_layout`, ...).
- A password is read from the environment variable `PDFBLOOD_PASSWORD`. `compress`, `encrypt` and `decrypt` also take
  `--password-file`, or ask for it on a terminal. No command takes one as an argument, which other programs can see.

## On Windows

Commands, output and exit statuses are the same as on the other systems, to the byte: UTF-8, and lines that end with a line feed.

- `cmd` and PowerShell hand patterns on as they are, so `FILE` can be one: `*` stands for any characters and `?` for one, in every
  part of the path (`reports\*\q?.pdf`). Large and small letters are the same.
- A path can have `\` or `/`, start with a drive, `\\server\share` or `\\?\`, and be longer than 260 characters. In output it is
  written as it was given; a backslash is not doubled, because no name can hold one.
- The names of devices (`CON`, `NUL`, `COM1`, ...) are reported, not read. A file that another program keeps for itself cannot be
  read: status 3.
- On a console text appears whole whatever its code page is. Windows PowerShell 5.1 decodes what it *captures* (`$x = pdfblood ...`,
  `pdfblood ... > file`) by the console's code page. For letters beyond ASCII say this first, once in a session:
  `[Console]::OutputEncoding = [Text.Encoding]::UTF8`. Even then its `>` writes UTF-16; `cmd` writes the bytes as they are.
- The commands that pdfblood offers give the same in `cmd`, PowerShell and the bash of Git. No command is given for a name with
  `%`, `$`, `!`, a backtick or typographic double quotes, which some of these take for their own.
- A new file cannot have a name that Windows does not take (`a:b.pdf`, `con.pdf`, one that ends with a dot), and one that another
  program has open is not replaced: both are said, and nothing is written.
- After Ctrl+C the status is that of Windows, 0xC000013A. A file that was being written is removed.

## read

`read` is made for a reader with little room, such as a coding agent. It prints one file as Markdown, with a mark before
each page, and at most 25,000 bytes (`--max-bytes` changes that; 0 is no limit). A file that does not fit gives an
outline by page, the first pages, and the exact command that prints the following ones.

`--find` looks for words, in any case and with or without accents; `'a|b'` finds either. It prints the lines that hold
them with their pages, and the pages that say most about them whole when they are short. It looks at the words that a reader sees, not at the
targets of links, and the lines are given without them; [links](#links) has these. When no line has the words as
given, the closest lines are shown and said to be that. Matches in text that cannot be seen on the page are counted, not shown.

Pages that need OCR are named in the first lines and where they stand. The pictures of the pages that are printed are
looked into, as with `inspect --look`; pages of a long file that are not printed, and all of them with `--find`, are judged
as by `inspect` alone. Those of them that hold pictures and no text are named too, whatever the pictures look like.

What pdfblood says itself in Markdown is always a whole line `<!-- ... -->`; the first one of `read` names the file and its
number of pages. Those that start with `next:` can be run as they are: they are pdfblood again, on the same file, and give the
same in sh, dash, bash and zsh ([on Windows](#on-windows) in the shells there). After an error standard error has such a command as a plain line, `next: ...`, or a suggestion,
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
| 1 | the output could not be written, or there is a file in its place and no `--force` |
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
| `capitals` | where the encoding of a font names a capital and its character map the small letter, as in text that was typed small and set in capitals, the capital counts: it is what the page shows. Only where all other letters of the font fit its encoding, and not in fonts whose glyphs are chosen by code (symbolic ones, Type 3, TrueType programs without a table by Unicode) |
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

Measured once on 265 pages from as many documents, none used for tuning, labelled by an AI that looked at them; 121 need OCR:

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
public documents of governments and to pages whose titles an AI marked (`tools/fit_weights.py`). The levels of headings follow size,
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

Where it falls short: raised and lowered figures lose their place, so 10²⁰ comes out as `1020` (in `text` and `tables` too).
Formulas are linearised, and the labels of charts and drawings are listed as they lie. The parts of a
dense form, a poster or an advertisement can come in another order than a person would read them, and slanted text comes in
the order it was drawn. Names and headings of letters in large or bold type can be taken for headings, and titles set like
the text around them, or in capitals or bold in a document that is all bold, are missed.

How often it is right depends on the page. With weights fitted to other documents, the headings of newsletters, manuals and
reports from chosen publishers score 0.88 (F1), and those of pages drawn at random from the public web, with many forms,
advertisements and slides, 0.74. Of 56 such random pages, read whole by an AI against the image of the page, 22 were right, 30 had a fault such as a
missed heading or a paragraph cut in two, and 4 were poor. That includes tables. Small changes were made afterwards, and the
count was not repeated.

Links to the web, mail addresses and telephones are written `[text](target)`, here and in `read`. `--links all` adds those to pages of the
same file, such as contents, notes and citations, as `[text](#page=12)`; `--links none` leaves all out, and then the page is the same but for
its links.

- A link covers whole words. It goes on over the end of a line, and two areas with one target side by side are one link. In a table each cell
  has its own.
- An address that the text writes out is left as it is and not said twice. One that is broken over lines is written whole, from its target. As
  soon as the target is another than the text says, both are shown.
- Links over a picture or a drawing stand at the end of the page as `[picture](target)`, once each, unless a text of the page has the same target; so do
  those over a few letters of a word. Those of a code block follow it.
- Other targets (scripts, programs, files, `data:`) are never links in Markdown; `links` lists them. So are those that are hidden, have nothing under them or
  are longer than 8,192 bytes.
- In a target every character that is not plain ASCII, and every one that has a meaning in Markdown, is written `%XX`. So no target can end its link
  early, look like a line of pdfblood, or pass for another computer by letters that look alike: one whose name has such letters is shown even where the text writes it out.

On 752 public files with such links they add 6 % to the tokens of the Markdown; to half of the files less than 0.5 %, to one in ten more than 13 %.

## links

```sh
pdfblood links report.pdf                            # page, source, kind, target and text, with tabs between them
pdfblood links report.pdf --json                     # the same with boxes and places
pdfblood links report.pdf --jsonl --pages 2-5      # one record for each of these pages
```

Every link of the pages, with the text it covers and where it leads, and the bookmarks of the file. Nothing is opened, run or looked up.

**Sources** (`from`): `link`; `button`, a field of a form that does something when it is pressed; `note`, another annotation with an action; and `bookmark`.
Bookmarks stand on no page: they come after the pages, with `-` for the page, under `bookmarks` in JSON and in a last record with `"page": null` in
JSON lines, and not at all with `--pages` or `--crop`. An action that sets off others gives one entry for each.

| `kind` | `target` |
|---|---|
| `web`, `mail`, `phone` | the address as the file has it; it can lack `https://` or `mailto:` |
| `page` | `#page=12`, a page of this file; `null` for a link that leads nowhere |
| `file` | another file: its name, a `file:` address, or an address that is no more than a path |
| `program` | the program or document that would be started, with its arguments |
| `script` | the start of the script, or a `javascript:` address |
| `data` | a `data:` address, which holds what it shows |
| `action` | the name of what is done: `Named NextPage`, `SubmitForm https://...` |
| `other` | an address of another kind |

**`--json`** gives for each: `from`, `kind`, `target` and

| Field | |
|---|---|
| `text` | the words under it, whole; the title of a bookmark. `text_cut` when there are more than about 2,000 bytes |
| `over` | `text`, `picture` (or a drawing), or `nothing` |
| `box`, `areas` | around the link (`x0, top, x1, bottom`), and one box for each line when the file gives them |
| `to_page`, `to_x`, `to_top` | the page it leads to, and the place there, as far as the file says; also the page of another file |
| `name` | the destination by its name, if it has one |
| `level` | how deep a bookmark stands |
| `hidden` | viewers do not show it |
| `target_cut` | the target was longer than 8,192 bytes |

A target is what somebody wrote into the file. In the plain form addresses are written in ASCII and other characters that show nothing as `\xHH`; JSON
has them as they are. Look at a target before you open it.

A character belongs to a link when its middle lies in the area. Of letters and figures that stand together all are taken or none, as most of them are, because
areas cut letters off; the number of a note beside a word is told from it.

Compared with pikepdf on 152,000 links of 2,552 public files, the kinds, targets and pages are the same but where pdfblood gives more (what buttons do when they are pressed) or reads
an address by the rules (a base address, old letters). The text under 21,000 links is that of MuPDF in 98.8 %, not counting blanks, dots and up to six letters of a word that the area cuts.

## images

```sh
pdfblood images report.pdf -o pictures               # pictures/p001-01.jpg, pictures/p003-01.png, ...
pdfblood images report.pdf -o pictures --pages 2-5 --min-size 100 --json
pdfblood images a.pdf b.pdf -o pictures              # pictures/a-p001-01.jpg, pictures/b-p001-01.png, ...
```

Writes every picture that the pages draw: also those inside the content of a page, in forms, patterns, soft masks and the
appearances of annotations. A picture in a layer that is switched off is left out. One that is drawn many times is written once.

**Names.** `p003-02` is the second picture of page 3, where it is drawn first. The number does not depend on `--pages`,
and with `--min-size` the others keep their names. Nothing in the file has a say in the names, and nothing is written outside the directory: a
link in it that has the name of a picture is not followed. Files that are there already are replaced only with `--force`, and
then a link is replaced itself.

**Format.** A JPEG or JPEG 2000 picture is written as it is in the file, byte for byte, when any program shows it right
that way (`"original": true`). Everything else becomes PNG without loss, with the number of bits it has: pictures of 1 to
16 bits, fax, JBIG2, palettes, and also JPEG with a mask or turned values. A JPEG of four inks (CMYK) stays one where its
numbers stand for light, as programs take them; if it lacks the marker of Adobe that says so, that is put in and the rest is as it was. Masks become the transparency of the picture;
a stencil is written in the colour that it is painted with. RGB profiles stay in the PNG.

Grey and RGB with exponents of their own (`CalGray`, `CalRGB`) are converted to sRGB. Colours for printing (CMYK, spot colours) are brought to RGB by formula, without the profile of the press. They can differ from
what a viewer shows, and `"approximate": true` says so.

**`--json`** gives one object with `images`; with several files one for each, with `file`:

| Field | |
|---|---|
| `path`, `format`, `bytes` | the file written; `format` is `png`, `jpeg` or `jpeg2000` |
| `width`, `height`, `color` | in pixels, and the kind of colour |
| `original` | the bytes are those in the PDF |
| `approximate` | colours for printing were brought to RGB by formula |
| `drawn` | how many times the pages that were read draw it |
| `places` | the page, `box` (`x0, top, x1, bottom`) and `dpi` across and down of each, at most 1,000 |
| `error` | why it was not written, or what is damaged in it |

A picture that cannot be read is listed with its error, and the status is 6. Brotli data is not read. The pictures of a file that needs a password are written without one, with a warning.

## form

```sh
pdfblood form form.pdf                               # the fields as a table, tabs between columns
pdfblood form form.pdf --json > data.json            # the same with boxes; "value" can be changed and given back
pdfblood form form.pdf --fill data.json -o out.pdf
pdfblood form form.pdf --set 'name=Ada Lovelace' --set agree=On -o out.pdf
pdfblood form form.pdf --set name=Ada --flatten -o out.pdf
```

**Listing** gives for each field its full name, `type` (`text`, `checkbox`, `radio`, `combo`, `list`, `button`, `signature`),
`value`, the values that it takes (`allowed`, and `shown_as` where the reader sees other words), `max_length`, `required`,
`read_only`, a `label` and its `places`: page and box. The label is the one the file gives. Where it gives none, the words
nearest to the field are taken, or the question over a group of radio buttons; then `label_guessed` is true. Where it is not clear
which words belong to a field, there is no label. The places of a radio group have the `value` that each button stands for, and
the `words` beside it.

**Filling** takes `--set 'NAME=VALUE'`, any number of times, and `--fill` with a JSON file or `-`: `{"name": "value"}`, or what
`--json` printed. The JSON can be UTF-8, or UTF-16 with its mark, which `>` writes in Windows PowerShell 5.1. A list that takes several values is given an array. The last value for a name counts. Either all values are accepted or nothing is written. A
field that is not there, is read-only, takes other values or fewer letters is named, with what it does take or the names that come close.

A check box takes its own value, or `yes`, `true` and `on`; `Off`, `no`, `false` and nothing leave it empty. A group of radio buttons, and
a check box with several choices, takes only what is `allowed`; `Off` or nothing leaves it empty. Required fields that are empty after filling are named.

pdfblood draws the fields itself, with the font, size, colour, alignment, border and cells that the form asks for. Letters which that font does not have
are drawn with one of the standard fonts. Otherwise the value is refused; `--font FILE.ttf` gives a TrueType font for them, and the
letters used are put into the output. Writing systems that need shaping, such as Arabic and Indic ones, are not drawn.

Fields that are not named keep their look. Some files ask viewers to draw all fields anew (`/NeedAppearances`), as their own
drawings may be old; that wish stays in the output.

`--flatten` makes the fields part of the page. Other annotations stay. Buttons that are for the screen, such as "Print" or "Clear form", are
left out, which is said; one that is printed and only shows something, or holds a picture, stays. Fields without a drawing, and all fields of a file that
asks for new ones, are drawn from their values and signs, much as viewers do; colours of lists and heights of a line can differ a little.

What is drawn for one file has a limit, far above what forms need: 20 MB and 200 bytes for each of the file's own. A file made to go
beyond that, by one long value in thousands of places for instance, is refused with status 4, and nothing is written.

**What is not done**, and is said when the file has it:

- scripts are not run: not those that calculate a field, nor those that check or format a value;
- XFA, a second description of a form, is not read or written. It is left out of the output, which would show old values
  otherwise. A form that is XFA alone is refused;
- the output of an encrypted file is not encrypted, which is a warning; `pdfblood encrypt` gives it a password.

**Signed files.** The new values are appended and the bytes that were signed stay as they are, so the signature can still be
checked; a note says whether its rules allow the change. `--flatten` rewrites the file, and its signatures are gone.

A file whose list of pages is damaged is listed but not filled; `pdfblood pages FILE --keep 1-z -o copy.pdf` makes a sound copy first.

## merge, split, rotate, pages

```sh
pdfblood merge cover.pdf report.pdf --pages 2-9 annex.pdf -o all.pdf
pdfblood split all.pdf -o parts                  # one file for each page: parts/all-01.pdf, parts/all-02.pdf, ...
pdfblood split all.pdf --bookmarks -o chapters   # one for each bookmark at the top: chapters/all-01-07.pdf, ...
pdfblood split all.pdf --ranges 1-3,4-9,10- -o parts
pdfblood rotate scan.pdf --by 90 --pages 2,5- -o upright.pdf
pdfblood pages all.pdf --keep 3,1-2 -o some.pdf  # these pages in this order; z-1 is all of them backwards
pdfblood pages all.pdf --drop 4 -o rest.pdf
```

These commands write new files and never change the ones they read. An output that is also an input, under any name or link,
is refused, also when it is the file behind standard input or standard output. A file that is there already is replaced only
with `--force`. The new file gets its name when it is complete: until then it is `.pdfblood-....tmp` beside it, and nothing
is left of it when something goes wrong. When `split` is stopped or fails on the way, the parts that are complete by then
stay. A link in the directory that has the name of a part is never followed; `--force` replaces the link itself. `--pages` of
`merge` is for the file named before it. `--by` adds to the turn a page has. The parts of `split` are named after the file
and their pages. `-o -` writes to standard output, once the file is complete: until then all of it is in memory.
`pdfblood merge --help` and the like tell the options of one command.

`--json` prints what was written, its size and all notes. `output` is the name of the file as it is, not as messages show it;
for a name that is not UTF-8 there is also `output_hex`, its bytes.

A file that is replaced keeps its permissions, and a link to it stays a link. Its owner, its extended attributes and access
lists, and other hard links to it are not carried over: the new file is another one with the same name. It is on the disk
before it takes the place of the old one, so that a power cut leaves one of the two.

Files over 1 GiB are refused, for editing as for reading. So is an output that would be more than 100 times as large as its input and
100 MB: that comes only of files that are made to fill a disk.

**What is kept.** Pages look the same and give the same text. They keep the size, turn and resources they take over from
the document. Links, bookmarks, named destinations, page labels, annotations, form fields and layers go along, and lead to
the same pages as before. When files are merged, or a page is taken twice, names that are in use already (destinations, form
fields, fonts of the form, attachments) get a `-2` in the second, and everything that uses
them follows, but for scripts, which are not changed. When one file asks viewers to draw all fields anew (`/NeedAppearances`), that
holds for the whole output; a note names the other files in which a field looks different from its value, as viewers show the value then. Title, author,
metadata, language and viewer settings are those of the first file. Tags for accessibility stay when all pages of a
document are there, in a merged file too.

The metadata may claim PDF/A or PDF/UA. When the claim no longer holds, because tags are left out or a file without that claim
is added, a note says so; the metadata is not changed.

Bookmarks and named destinations that lead to none of the pages taken are left out with those pages; a bookmark that stands
over one that stays is kept.

**What else is left out**, and always said on standard error:

- a link to a page that is not in the output keeps its place on the page and leads nowhere;
- tags, article threads, document scripts and the XFA description of a form, when only some pages are taken; XFA also when
  files are merged. The fields of the form stay;
- private data of programs, when only some pages are taken: `/PieceInfo`, keys that no page has by the standard, and those of
  notes, fields, bookmarks, destinations, layers and page labels that lead to other objects;
- alternative settings of the layers, unless the document is alone and whole;
- with `split`, attachments of the document and the colour profile for printing (a PDF/A keeps the profile). `pages` and
  `merge --pages` keep both; a note says so for attachments, since these can belong to other pages.

When a page is taken alone, fonts, images and layers whose names its content does not use stay behind, and so do the form fields of
other pages. That holds also where the file lists them for every page, or for a drawing, a pattern, a note, a font or a form on it: all
their content is searched for names. A name counts wherever it stands, so an image can come along because a font or a word on the page is
called the same. Where content cannot be read, or the lists would grow out of proportion, all that is listed there is kept, and a note
says so. Without a note, what a drawing or an action names under a key that is not in the standard also comes along.

What a page uses comes whole: a font with all its letters, a form field with the value it shares with its other places, a note with
the one that it answers. What describes the document as a whole also stays: title, author and metadata, and the titles of bookmarks over
one that is kept.

**Encryption and signatures.** An encrypted file opens with `PDFBLOOD_PASSWORD`; the output is not encrypted, and a warning says so.
One password serves all files of a `merge`. Signatures hold for the bytes of the original only: they are kept as they are, no
viewer will take them for valid, and that is said.

**Damaged files.** What can be read is written into a sound file, the damage is reported and the status is 6. A file whose
pages cannot be found is refused, and then nothing is written. The data of fonts and images is copied without being looked
into: damage inside it goes along unnoticed. That of the content of pages is noticed when only some of them are taken.
Wrong lengths of streams are corrected, with a note. `split` looks at all names first and writes nothing when one of them is
taken.

**Size and speed.** Streams that are compressed already are copied as they are; others are compressed when that makes them
smaller. Objects go into object streams (PDF 1.5), but for PDF/A-1, which does not allow them. The same input always gives the
same bytes. Only one document is held in memory at a time, and the data of large images goes from file to file.

Checked on 1,616 PDFs from public test collections, many of them odd or damaged: 82 were refused with a reason. The pages of
the others look the same to the pixel and give the same text after they were merged, split, turned and put in another order,
as far as Poppler can draw them (it cannot in 17), but for 28 damaged files.

## compress

```sh
pdfblood compress report.pdf -o small.pdf                      # nothing is lost
pdfblood compress report.pdf -o small.pdf --for screen         # pictures about 150 pixels an inch
pdfblood compress report.pdf -o small.pdf --max-size 5MB       # the best pictures with which it fits
pdfblood compress reports -o smaller                           # every PDF of a directory, under its own name
pdfblood compress report.pdf --dry-run                         # what would come of it; nothing is written
```

Nothing leaves the computer. The file that is read is never changed, and the new one is never larger: when nothing can be saved it is a copy.

**Without `--for` and `--max-size` nothing that is seen or read is lost.** Pages look the same to the pixel; text, links, bookmarks, form fields, tags,
layers, attachments and metadata stay. What makes the file smaller:

- objects that nothing leads to, and older versions of the file, are left out;
- objects that are equal are written once, whole fonts and pictures with all that belongs to them too. Pages, notes, fields, layers and tags
  are never taken for the same, though they may look alike;
- everything that is not a picture codec is compressed again, objects go into object streams (but not in PDF/A-1), and the rows of pictures are written
  as differences where that is shorter;
- JPEG pictures get codes of their own. No pixel changes, for the coefficients stay as they are. What the JPEG file says about the camera, its profile and
  its small preview go: PDF viewers do not look at them;
- pictures of one bit for each pixel (scans, fax) become JBIG2. Every pixel is coded by itself. The way to save more, one drawing for all letters that look alike,
  is not used, because it can turn one digit into another;
- TrueType and OpenType fonts lose the tables that nothing in a PDF uses: kerning, ligatures, signatures, names, metrics for old screens. Outlines and hints
  stay to the byte, and the glyphs that no page uses stay too;
- small pictures of pages (`/Thumb`) and private data of programs (`/PieceInfo`) are left out, which is said.

**With less detail.** `--for screen` brings pictures to 150 pixels an inch and JPEG quality 70, `--for print` to 300 and 82. How many pixels an inch a picture has
follows from the largest place where a page draws it, and one with less than half as many again as it needs keeps its size.

**Print keeps the pixels that it needs, and what cannot be told counts as print.** Only a picture that is clearly a photograph, soft all over, goes down to these
numbers. Lines of letters are looked for upright and turned by a quarter, also in soft masks, and where both seem to be there, as in a table of numbers, the smaller letters decide. The small letters among them keep 12 pixels for the height of an x and the smallest line of all 10,
however many pixels an inch that makes, and the quality is 8 higher. Everything else with thin strokes keeps what letters with such strokes would need: slanted print, handwriting, figures that touch,
letters that only their colour shows, a single number in a photograph, but also hair, grass and dirt. A mask with anything but soft shades in it stays as it is, and so does a picture less than 32 pixels wide or high. So a
soft photograph goes down to 150 pixels an inch, while many scans of print keep all their pixels and get smaller by the quality alone, if at all. A page that was scanned in strips or halves counts as one.

**This also holds for `--max-size`: no size that is asked for makes print smaller than that, and the quality of JPEG stays at 64 or more.** With less, a figure can
turn into another one without anybody noticing. Measured with 98,575 figures of known value on 69 made-up scans, with 15 fonts, blur and noise: a
program for reading scans takes 11 of them for others at the smallest size that is allowed, and 10 in the scans as they were; the figures that it reads differently look the same to the eye. In 20 real scans it reads 99 of a
hundred words again that it read with certainty before `--for screen`, and 96 when the same scan is only drawn anew; on 60 pages with words in soft masks it reads 99 of a hundred words with figures again at the smallest size.

What is not seen: ink that is less than about 20 of 255 levels darker or lighter than the paper, and as weak a colour on a ground of the same brightness. That can hardly be read, but where it
matters, as with a worn stamp or pencil, compare before you throw the scan away.

Pictures of text and drawings stay without loss when that is about as short. These always stay as they
are: pictures of one bit, those with a palette or with 16 bits, those with a colour that is not painted, and those that no page draws. When a layer is switched
off, all pictures keep their size. `--for archive` changes no pixel and takes about four times as long, for files some 4 %
smaller: it looks for the shortest packing, and writes JPEG pictures in passes (progressive), which take a viewer a little more time to open.

`--max-size` takes `5MB`, `800KB` or a number of bytes; a megabyte is a million bytes here, so that the limit is kept by either count. If the file fits without
loss, nothing is lost. Else the most detail that fits is looked for, not more than `--for` allows. Photographs go down to 72 pixels an inch and quality 36, all others only as far as
is said above. When that does not fit, the status is 4, the message says how small the file gets, and nothing is written.

**Output.** For each file its size before and after, and where the bytes were and are: pictures, fonts, content of pages, and all other objects. When the PDF goes to standard output, only `--json` tells this, as one line on standard error. `--json` gives one object, or
with several files `{"files":[...]}` with one for each:

| Field | |
|---|---|
| `input`, `output`, `pages` | the names of the files; `output` is missing with `--dry-run` |
| `bytes_before`, `bytes` | the size of the file |
| `bytes_before_by_kind`, `bytes_by_kind` | the same for `pictures`, `fonts`, `content` and `other` |
| `encrypted` | `true` when the output needs the password; missing otherwise |
| `replaced` | `true` when the output took the place of an older file; missing otherwise |
| `output_mark` | by what a program can know the output again: its number in the file system and the time when it was written, in nanoseconds |
| `pictures_with_less_detail` | `count`, and `pixels_per_inch` and `quality` as `[least, most]`; missing when nothing was lost |
| `notes` | what was left out or changed otherwise |
| `error` | instead of all these, for a file that could not be read |

**Signed files** are refused, because their signatures would not hold: `--break-signatures` goes on all the same.

**Encrypted files** stay encrypted: one that needed a password gets the same one again, now with AES-256, and keeps the permissions that it asked readers for. Only the
password that was given opens it afterwards; a second one, which pdfblood cannot know, is gone. Given the password of the owner, the output opens
with that one alone, and asks readers for no restrictions. `--decrypt` writes the file without encryption. One that opens without a password
has nothing to protect, and is written without encryption, with a warning. PDF/A stays PDF/A as far as compression goes: metadata stays in the open.

## encrypt, decrypt

```sh
pdfblood encrypt report.pdf -o locked.pdf                                # asks for the password twice
pdfblood encrypt report.pdf -o locked.pdf --password-file password.txt   # its first line; - is standard input
pdfblood encrypt report.pdf -o locked.pdf --allow print                  # asks readers to allow printing only
pdfblood decrypt locked.pdf -o open.pdf                                  # with the password that you have
```

`encrypt` writes AES-256 as PDF 2.0 has it (revision 6 of the standard security handler), for text, pictures, attachments, titles and metadata alike. The key is made
of random numbers of the system. Without the password the file does not open, in pdfblood either: keep it. One that is easy to guess can be found by trying.

**What encryption does not do.** It hides what is in the file and does not protect against changes: whoever can write to the file can damage or swap parts of it without the password, and PDF has no
seal that would show it. `decrypt` says which pages have data that no longer fits its checksum, with status 6; that finds accidents, not every change made on purpose.
Without the password these can still be seen: the size of the file, how many objects it has, the width and height of pictures, the kind of attachments
(such as `text/csv`), some names in the descriptions of streams, the names and the shape of the catalog (which features the file has, and names of
destinations where an old file has them written there), the first half of the file's old `/ID`, by which it can be known as made from the same document, and the kind of encryption.

**Passwords** are asked for on the terminal without showing them, or come from `--password-file` or the environment variable `PDFBLOOD_PASSWORD`, in this order of
rank: file, environment, terminal. No option takes one directly, because other programs can see the command line and shells keep it. They are in no message and in no
output. Standard input can hold them and the file together: with `--password-file -`, `--owner-password-file -` and `-` as `FILE`, or two of these, its first line is the password, the next one
that of the owner, and the PDF comes behind them. So that a password that was forgotten is noticed, no line may begin with `%PDF-` then and the PDF has to:
a password or a PDF for which that is not so goes into a file. One case cannot be told apart: a single line of something else before `%PDF-` looks like a password. With `--stdin-bytes` there is no doubt, and none of this
holds: bytes that were taken for a password are missing then. The lines are UTF-8; a file with a password alone can be UTF-16 with a mark as well, as PowerShell writes it. Do not send one with letters such as `ñ` through a pipe in Windows PowerShell or `cmd`, which put a `?` in their place: a note says so when there is one. A password can have up to 127 bytes in UTF-8, and any letters. One that is easy to guess is used, with a note: whoever has the file can try as many as they like.
Letters and blanks that can be written in several ways are stored in one of them, as the standard has it (SASLprep). Some programs do not do that and will not take such a password as it was typed; a note says so.
macOS takes letters such as `ñ`, `é`, `й` or `한` apart before it tries a password, against the standard, so Preview and Safari refuse the right one in files of most programs. With one password alone `encrypt` stores the form of macOS as that of the owner, and they open the file
(tried on macOS 27). The one difference: another program may treat who types such a password as a reader and not as the owner, though all is allowed. With `--owner-password-file`, with `--allow`, for emoji, and for a password that takes more than 127 bytes in that form (43 times `ñ`) there is no room for that, and a note says so.
When the program is ended while it asks, the terminal shows again what is typed. `PDFBLOOD_PASSWORD` can be read by other programs of the same user as long as the command runs; a file or the terminal is better.

**`--allow`** takes `none`, `all`, or some of `print`, `copy`, `change`, `notes`, `forms` and `pages`. **This is a request to readers and no protection.** Whoever can open the file can
do everything with it; some programs keep to the request, many do not, and `decrypt` takes it away. Reading aloud is always allowed. `--owner-password-file` names a second
password for who may change the permissions. Without it there is none: it is random and thrown away.

`decrypt` takes the password of the file, or none for a file that opens without one. It does not guess, and there is no way round a password that is missing: the status is 5. It opens what the reading commands
open: RC4 and AES, revisions 2 to 6. Others may read the output only if they may read the input, whatever is usual for new files. Usage rights that were signed for Adobe's Reader do not hold
for the output, which is said.

A file that is damaged already is written as far as it can be read, and what is damaged is said, with status 6, as `rotate` does: look at that before you throw the old file away.

Before the file that `compress` made gets its name, it is opened again and each page that can be read in the old file is compared: what it draws, and how many of its fonts and pictures are there. If a page is not the same,
the status is 4, the message names the page, and nothing is written; an older file under that name stays. This takes about a tenth of the time.

Both write the file anew as `rotate` does, take several files and directories, and refuse signed files without `--break-signatures`. When one of the three commands is ended (Ctrl+C) before it has said
that the new file is there, there is none. A new file that has taken the place of an older one by then (`--force`) stays, for a whole file is better than none, and so do those of several files that were
complete. `--json` gives `input`, `output`, `pages`, `bytes_before`, `bytes` and `notes`, `replaced` as below, and `output_mark`. A file that is encrypted already and needs a password has to be decrypted first:
`pdfblood decrypt a.pdf -o - | pdfblood encrypt - -o b.pdf --password-file new.txt`.

## from-html

`pdfblood from-html invoice.html -o invoice.pdf` makes a PDF from a page of HTML and CSS: invoices, reports, letters, tickets. There is no
browser in it and it runs no scripts. What a page shows only with scripts is not there; `<noscript>` is shown.

- `FILE` is a page, or `-` for standard input. `-o -` writes to standard output. An output that exists is replaced only with `--force`.
- `--paper` is `A3`, `A4`, `A5`, `A6`, `letter`, `legal` or a size such as `210mmx297mm`; `--landscape` turns it; `--margin` takes one to four
  lengths, as in CSS (`20mm`, `'20mm 15mm'`). They win over the `@page` rules of the page. Without them and without `@page`, the paper is A4 with
  margins of about a centimetre. As in browsers, the area for the text counts in whole points: paper that is not chosen in `@page` is rounded up and its
  margins down, so `--margin 1cm` leaves 28 points.
- `--json` prints one object: `output`, `pages`, `bytes` and `notes`.

**Files.** Style sheets, pictures and fonts are read from `data:` addresses and from the folder of the page or below it. A backslash in an address is a slash, as in browsers, so `img\logo.png`
works everywhere. `--allow DIR` lets in one
more folder, `--base DIR` says where relative addresses begin (for standard input: the folder in which the program runs). Everything else is
refused and named: other folders, links that lead out of the folder, and the network, which is never used. So are all files
of a page in a folder whose name is not UTF-8. The output never takes the
place of a file that the page uses, not even with `--force`.

**Encodings.** Pages, style sheets and SVG are read in every encoding that browsers read: UTF-8, UTF-16, the windows, ISO-8859, KOI8 and Macintosh ones,
IBM866, Shift_JIS, EUC-JP, ISO-2022-JP, GBK, gb18030, Big5 and EUC-KR. A byte order mark counts first, then `<meta charset>` or its older form with
`http-equiv`, for a style sheet `@charset` and else the encoding of the page, for SVG the XML declaration. A page that names none is UTF-8 when its
bytes are, else windows-1252, which is said. Chromium guesses from the letters instead, so it may show another text. When it does not look like that, as an old Japanese, Chinese, Korean or Russian page does not, a warning says that
the text may be wrong, and the exit status is 6: `<meta charset="shift_jis">` or the like in its head helps. It cannot tell one encoding with Latin letters from another, such as
windows-1250 for Polish. Bytes that mean nothing in the encoding become `�`; a warning counts them and names the line of the first, and the
exit status is 6 when they are in the text. A page in an encoding that browsers do not read either is refused with its name and status 4, and nothing is written. Where
the name is unknown and the bytes are UTF-8, it is read as that, with a note.

**What is supported.** HTML as browsers parse it, broken markup included. CSS for print: selectors, the cascade with layers, `var()`, `calc()`, nesting,
`@media`, `@supports`, `@import`, `@font-face`, `@page` with page numbers in its margin boxes, counters and generated content; block and inline
layout, floats, positions, tables, columns, flex and grid; page breaks, with the head and foot of a table repeated; gradients, shadows, rounded borders,
transforms; PNG, JPEG, GIF, WebP and SVG, with HTML inside it (`foreignObject`).

- Media queries see a printer: `print` holds, `screen` and `hover` do not, and their size is that of A4 or of `--paper`, less
  the usual margins or those of `--margin`. What `@page` says about the paper comes too late for them, as in browsers. `vw` and `vh` are parts of the area of the first page.
- Where a picture is missing, its `alt` stands, or its `title`, 16 pixels further to the right, where browsers draw a sign. So the rest of the page
  stands where it does there.
- Counters and markers of lists have all styles that CSS Counter Styles defines, from `lower-roman` to `trad-chinese-formal`, `ethiopic-numeric` and `thai`.
  The spelled ones of East Asia go to 9999; from there on the figures stand one by one. `@counter-style` and `symbols()` are not supported, which is said.
- A row of a table that fits on a page is not cut, and a heading stays with what follows it. `tr { break-inside: auto }` and
  `h1, h2, h3, h4, h5, h6 { break-after: auto }` allow it.
- Paper cannot scroll: text that a reader could only reach by scrolling a box with `overflow: auto` or `scroll` is not shown. A warning
  names the first such word and the line of the box, and the exit status is 6. `overflow: visible` in `@media print` helps, with
  `height: auto; max-height: none` where the box is too low, or a wider page. What `overflow: hidden` or `clip` cuts off is not said.
- After the pages are made, text that is seen without page breaks and is on no page is looked for. It is said in a warning, with exit status 6.
- A box with a `transform` that goes over several pages is turned page by page, each piece around a place in that piece, as in browsers. What then
  sticks out at the end of a page goes on at the top of the next one.
- Links are links in the PDF too, also those inside the page: to an `id`, to `<a name>`, and with `#` or `#top` to the start. Headings become bookmarks.
  What is not seen, such as a sign beside a heading with `visibility: hidden`, is in neither. A link that reaches several pages has an area on each.
  In an inline SVG the area of a link is the box around what it paints, and an `id` leads to the drawing. SVG files in `<img>` have no links, as in browsers.
- What a closed `<details>` holds is not printed.
- Vertical text (`writing-mode`) is set in simple blocks and in cells, such as narrow heads of columns, and not for a whole page.
- Formulas in MathML are set as plain letters in a row, so one half reads as 12. A warning says so, and the exit status is 6.
- `hyphens: auto` is the same as `manual`: a word is cut only at a soft hyphen. An `@import` counts only before all other rules, as in browsers.
- `<progress>` and `<meter>` are drawn as bars, with `accent-color`, `appearance: none` and the `::-webkit-` names of their parts.
- Fields and buttons of forms are printed with what stands in them, as browsers show them; they cannot be filled in in the PDF. Dates in fields are printed as the page writes them.
- Not supported: scripts, frames, filters, `background-blend-mode`, pictures as borders. The readings of
  `<ruby>` stand after their characters.

**Fonts.** TrueType and OpenType files, collections, variable fonts, WOFF and WOFF 2, from `@font-face` or installed on the computer. The PDF holds
only the letters it uses. A small font for Latin, Greek and Cyrillic, with some signs, is part of the program, for computers without fonts. The
installed fonts decide how a page without `@font-face` looks, so set `PDFBLOOD_FONTS` to a folder to use that one and nothing else: the output is then
the same on every computer.

`serif`, `sans-serif` and `monospace` are the fonts that Chrome takes: Times New Roman and Arial, or fonts of the same widths, and on Linux for
`monospace` the one that the rules of fontconfig name; on a Mac Times, Helvetica and Menlo; on Windows Times New Roman, Arial and Consolas.
Installed fonts are those of all users and those that you installed for yourself.

- Ligatures, kerning, marks and text to the left work as in browsers for Latin, Greek, Cyrillic, Armenian, Georgian, Hebrew, Arabic, Chinese,
  Japanese, Korean and a few more scripts. Thai and Lao break only at spaces. Text in another script, such as Devanagari or
  Khmer, is set with its letters perhaps in the wrong places; a warning says so, and the exit status is then 6.
- Arabic letters need a font that joins them the OpenType way. One that has only the tables of Apple, such as Geeza Pro of macOS, is passed
  over for the next font that can; where there is none, the letters stand alone and a message says so.
- Lines end where Chromium ends them. Chinese, Japanese and Korean text is justified between its signs, and full-width punctuation side by side is
  drawn together. `hyphens: auto` adds no hyphens; soft hyphens work.
- A character that no font has is said and shown as an empty box; the exit status is then 6.
- Underlines leave out the places where letters reach through them.
- Not supported: emoji drawn with gradients (COLR version 1), CFF2 outlines, `text-decoration-skip-ink`.

**Pictures.** PNG and JPEG go into the PDF without loss; SVG stays drawing and text, with the PNG, JPEG, GIF, WebP and SVG pictures inside it. Of a moving GIF or WebP the first frame is shown. A lossy WebP becomes larger in the PDF, which has no packing like it; a JPEG does not. A picture in SVG has to hold what it shows, in
`data:` addresses, as in browsers. A damaged file is said, and what can be read of it is shown. Not
supported: AVIF, and in SVG filters and `<use>` of another file.

**For screen readers.** `--tagged` writes the structure of the page into the PDF: headings, paragraphs, lists, tables with their head cells, links, quotations,
code, pictures with their `alt`, fields of forms with their names, and languages, in the order of the page. `role`, `aria-label`, `aria-labelledby`, `aria-level` and `aria-hidden` count. Margin boxes,
borders, heads of tables that come again and pictures with an empty `alt` are marked as decoration. A table that only places things side by side is read cell by
cell and not told as a table, by the rules that browsers use; `role=presentation` says so for sure.

`--pdf-ua` does the same and makes a PDF/UA-1 file, the standard that laws on accessibility ask for. The page has to have a `<title>`, a language
(`<html lang="en">`) and an `alt` for each picture. When something lacks, each thing is said with its line, nothing is written and the exit status is 4. Headings are
numbered by their depth, as the standard has no gaps between levels; one that is not on the paper, such as a heading for screens only, does not count. The words of an `alt` and the order of the page remain for a person to judge.

A tagged file is mostly 5 to 15 % larger, a long table without text around it up to five times. So tags are written only when they are asked for.

**Notes and exit status.** What a page asks for and cannot have is said on standard error, once for each thing, with the file and the line. A `note`
is about something that only looks different, such as an unknown property. A `warning` means that something is missing from the output, such as a
picture that cannot be read; the PDF is written all the same and the exit status is 6. When nothing can be made, no file is left behind.
